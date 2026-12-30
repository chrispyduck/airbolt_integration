"""
Push updates from the Airbolt cloud over Socket.IO.

The Airbolt web dashboard (manage.theairbolt.com) receives live updates through a
Socket.IO v4 connection to the API host. This module speaks the same protocol
(Engine.IO v4 over a WebSocket) using aiohttp, so no extra dependency is needed.

Observed dashboard behaviour that this client mirrors:

* Connects to ``https://airboltapiconnect.com`` with path ``/socket.io`` and the
  WebSocket transport, sending the login ``authHeader`` (``Basic ...``) both as the
  Socket.IO ``auth`` payload (``{"authorization": token}``) and as an
  ``authorization`` header.
* The server authenticates the ``authorization`` HTTP header of the handshake
  request; the ``auth`` payload alone and the dashboard's ``auth_session`` cookie
  are refused with ``44{"message":"Authentication required"}`` (verified against
  the live service, Dec 2026). Browsers cannot set headers on a WebSocket, so the
  dashboard itself only connects over HTTP long-polling; aiohttp can set the
  header on the WebSocket upgrade, which is what this client relies on.
* On connect, emits ``join-room`` with ``{"id": "", "type": "user"}`` and then
  ``join-room`` with ``{"id": <imei>, "type": "device"}`` for every GPS device.
  The server answers each with ``room-connect`` (``"room joined."``).
* Listens for ``device-info-update`` and ``location-history-insert``. Each carries
  ``{"eventType": ..., "data": {"imei": ..., ...}}``.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import random
from typing import TYPE_CHECKING, Any

from aiohttp import ClientSession, ClientWebSocketResponse, WSMsgType

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable

logger: logging.Logger = logging.getLogger("airbolt.realtime")

SOCKET_URL = "wss://airboltapiconnect.com/socket.io/?EIO=4&transport=websocket"

EVENT_DEVICE_INFO_UPDATE = "device-info-update"
EVENT_LOCATION_HISTORY_INSERT = "location-history-insert"
EVENT_JOIN_ROOM = "join-room"
EVENT_LEAVE_ROOM = "leave-room"
ROOM_EVENTS = (
    "room-connect",
    "room-connect_error",
    "room-disconnect",
    "room-disconnect_error",
)

# Engine.IO v4 packet types
_EIO_OPEN = "0"
_EIO_CLOSE = "1"
_EIO_PING = "2"
_EIO_PONG = "3"
_EIO_MESSAGE = "4"
# Socket.IO v5 packet types (follow an Engine.IO "message" packet)
_SIO_CONNECT = "0"
_SIO_DISCONNECT = "1"
_SIO_EVENT = "2"
_SIO_CONNECT_ERROR = "4"

_DEFAULT_PING_INTERVAL = 25.0
_DEFAULT_PING_TIMEOUT = 20.0
_HANDSHAKE_TIMEOUT = 30.0
_MIN_BACKOFF = 2.0
_MAX_BACKOFF = 300.0
# When the server keeps refusing the token, slow down and re-login only now and then
# so a server-side change can't turn into a login every few minutes.
_MAX_AUTH_BACKOFF = 1800.0
_RELOGIN_EVERY_N_REFUSALS = 6


class RealtimeAuthError(Exception):
    """The server refused the Socket.IO connection (likely an expired token)."""


class RealtimeProtocolError(Exception):
    """The server sent something this client does not understand."""


def encode_event(name: str, payload: Any) -> str:
    """Encode a Socket.IO event for the default namespace."""
    return (
        _EIO_MESSAGE + _SIO_EVENT + json.dumps([name, payload], separators=(",", ":"))
    )


def decode_event(packet: str) -> tuple[str, Any] | None:
    """
    Decode a Socket.IO event packet (``42[...]`` or ``42<ack>[...]``).

    Returns ``(event_name, first_argument)`` or None if this is not an event.
    """
    if not packet.startswith(_EIO_MESSAGE + _SIO_EVENT):
        return None
    body = packet[2:]
    # Skip an optional namespace ("/nsp,") and ack id (digits) before the array.
    if body.startswith("/"):
        _, _, body = body.partition(",")
    start = body.find("[")
    if start < 0:
        return None
    try:
        decoded = json.loads(body[start:])
    except json.JSONDecodeError as err:
        msg = f"Invalid event payload: {packet[:200]}"
        raise RealtimeProtocolError(msg) from err
    if not isinstance(decoded, list) or not decoded or not isinstance(decoded[0], str):
        return None
    return decoded[0], decoded[1] if len(decoded) > 1 else None


class AirboltRealtime:
    """
    Keeps a Socket.IO connection open to the Airbolt cloud and reports events.

    Reconnects automatically with exponential backoff. ``token_provider`` returns the
    current auth header; when the server rejects it, ``token_refresher`` is awaited
    so the next attempt uses a fresh token.
    """

    # pylint: disable=too-many-instance-attributes

    def __init__(  # noqa: PLR0913
        self,
        session: ClientSession,
        *,
        token_provider: Callable[[], str],
        token_refresher: Callable[[], Awaitable[Any]],
        device_rooms: Callable[[], Iterable[str]],
        on_event: Callable[[str, dict[str, Any]], Awaitable[None]],
        on_connect: Callable[[], Awaitable[None]] | None = None,
        on_disconnect: Callable[[], None] | None = None,
        url: str = SOCKET_URL,
    ) -> None:
        """Create the realtime client; call run() to start it."""
        # pylint: disable=too-many-arguments
        self._session = session
        self._token_provider = token_provider
        self._token_refresher = token_refresher
        self._device_rooms = device_rooms
        self._on_event = on_event
        self._on_connect = on_connect
        self._on_disconnect = on_disconnect
        self._url = url
        self._ws: ClientWebSocketResponse | None = None
        self._joined: set[str] = set()
        self._stopping = False
        self._connected = asyncio.Event()

    @property
    def connected(self) -> bool:
        """Whether the Socket.IO session is currently established."""
        return self._connected.is_set()

    async def run(self) -> None:
        """Connect and keep reconnecting until stop() is called."""
        backoff = _MIN_BACKOFF
        refusals = 0
        while not self._stopping:
            max_backoff = _MAX_BACKOFF
            try:
                await self._run_once()
            except RealtimeAuthError as err:
                refusals += 1
                max_backoff = _MAX_AUTH_BACKOFF
                if refusals == 1 or refusals % _RELOGIN_EVERY_N_REFUSALS == 0:
                    logger.warning(
                        "Live updates rejected the session (%s); logging in again", err
                    )
                    try:
                        await self._token_refresher()
                    except Exception:  # pylint: disable=broad-except
                        logger.exception("Re-login for live updates failed")
                else:
                    logger.debug("Live updates still rejected (%s)", err)
            except Exception as err:  # pylint: disable=broad-except  # noqa: BLE001
                logger.warning("Live update connection lost: %r", err)
            finally:
                was_connected = self._connected.is_set()
                self._connected.clear()
                self._joined.clear()
                self._ws = None
                if was_connected:
                    backoff = _MIN_BACKOFF
                    refusals = 0
                    if self._on_disconnect is not None:
                        self._on_disconnect()

            if self._stopping:
                break
            delay = backoff * (0.8 + 0.4 * random.random())  # noqa: S311
            logger.debug("Reconnecting live updates in %.0f s", delay)
            await asyncio.sleep(delay)
            backoff = min(backoff * 2, max_backoff)

    async def stop(self) -> None:
        """Close the connection and stop reconnecting."""
        self._stopping = True
        ws = self._ws
        if ws is not None and not ws.closed:
            with contextlib.suppress(Exception):
                await ws.close()

    async def join_device(self, imei: str) -> None:
        """Join a device room so its updates are delivered (no-op if offline)."""
        if not imei or imei in self._joined or not self.connected:
            return
        await self._send(encode_event(EVENT_JOIN_ROOM, {"id": imei, "type": "device"}))
        self._joined.add(imei)
        logger.debug("Joined live update room for device %s", imei)

    async def sync_rooms(self) -> None:
        """Join rooms for any devices not yet joined."""
        for imei in self._device_rooms():
            await self.join_device(imei)

    async def _send(self, packet: str) -> None:
        if self._ws is None or self._ws.closed:
            return
        await self._ws.send_str(packet)

    async def _run_once(self) -> None:
        token = self._token_provider()
        headers = {"authorization": token} if token else {}
        async with self._session.ws_connect(
            self._url, headers=headers, heartbeat=None, autoping=True
        ) as ws:
            self._ws = ws
            ping_interval, ping_timeout = await self._handshake(ws, token)
            self._connected.set()
            logger.info("Live updates connected")

            await self._send(encode_event(EVENT_JOIN_ROOM, {"id": "", "type": "user"}))
            await self.sync_rooms()
            if self._on_connect is not None:
                try:
                    await self._on_connect()
                except Exception:  # pylint: disable=broad-except
                    logger.exception("Error while resynchronising after connect")

            await self._read_loop(ws, ping_interval + ping_timeout)

    async def _receive_text(
        self, ws: ClientWebSocketResponse, wait_seconds: float
    ) -> str:
        msg = await ws.receive(timeout=wait_seconds)
        if msg.type == WSMsgType.TEXT:
            return msg.data
        if msg.type in (WSMsgType.CLOSE, WSMsgType.CLOSING, WSMsgType.CLOSED):
            msg_text = "WebSocket closed by server"
            raise ConnectionError(msg_text)
        if msg.type == WSMsgType.ERROR:
            raise ConnectionError(str(ws.exception()))
        return ""  # binary frames are not used by this API

    async def _handshake(
        self, ws: ClientWebSocketResponse, token: str
    ) -> tuple[float, float]:
        """Complete the Engine.IO open and Socket.IO connect handshakes."""
        packet = await self._receive_text(ws, _HANDSHAKE_TIMEOUT)
        if not packet.startswith(_EIO_OPEN):
            msg = f"Expected Engine.IO open packet, got {packet[:50]!r}"
            raise RealtimeProtocolError(msg)
        info = json.loads(packet[1:] or "{}")
        ping_interval = float(info.get("pingInterval", 25000)) / 1000
        ping_timeout = float(info.get("pingTimeout", 20000)) / 1000

        auth = {"authorization": token} if token else {}
        await ws.send_str(_EIO_MESSAGE + _SIO_CONNECT + json.dumps(auth))

        while True:
            packet = await self._receive_text(ws, _HANDSHAKE_TIMEOUT)
            if packet == _EIO_PING:
                await ws.send_str(_EIO_PONG)
            elif packet.startswith(_EIO_MESSAGE + _SIO_CONNECT):
                return (
                    ping_interval or _DEFAULT_PING_INTERVAL,
                    ping_timeout or _DEFAULT_PING_TIMEOUT,
                )
            elif packet.startswith(_EIO_MESSAGE + _SIO_CONNECT_ERROR):
                raise RealtimeAuthError(packet[2:][:200])
            elif packet.startswith(_EIO_CLOSE):
                msg = "Server closed during handshake"
                raise ConnectionError(msg)

    async def _read_loop(
        self, ws: ClientWebSocketResponse, idle_timeout: float
    ) -> None:
        while not self._stopping:
            try:
                packet = await self._receive_text(ws, idle_timeout)
            except TimeoutError as err:
                msg = "No heartbeat from server"
                raise ConnectionError(msg) from err

            if not packet:
                continue
            if packet == _EIO_PING:
                await ws.send_str(_EIO_PONG)
            elif packet.startswith((_EIO_CLOSE, _EIO_MESSAGE + _SIO_DISCONNECT)):
                msg = "Server ended the live update session"
                raise ConnectionError(msg)
            elif packet.startswith(_EIO_MESSAGE + _SIO_CONNECT_ERROR):
                raise RealtimeAuthError(packet[2:][:200])
            else:
                await self._dispatch(packet)

    async def _dispatch(self, packet: str) -> None:
        try:
            event = decode_event(packet)
        except RealtimeProtocolError:
            logger.warning("Ignoring malformed live update packet", exc_info=True)
            return
        if event is None:
            return
        name, payload = event
        if name in ROOM_EVENTS:
            logger.debug("Live update room message %s: %s", name, payload)
            return
        logger.debug("Live update %s: %s", name, payload)
        if not isinstance(payload, dict):
            return
        try:
            await self._on_event(name, payload)
        except Exception:  # pylint: disable=broad-except
            logger.exception("Error handling live update %s", name)
