"""The Socket.IO live update client."""

import asyncio
from typing import Any, Self
from unittest.mock import AsyncMock

import pytest
from aiohttp import WSMessage, WSMsgType

from custom_components.airbolt.airbolt_api.realtime import (
    AirboltRealtime,
    decode_event,
    encode_event,
)

OPEN = '0{"pingInterval":25000,"pingTimeout":20000}'
CONNECTED = "40"


class FakeSocket:
    """A websocket that replays packets, then closes."""

    def __init__(self, *packets: str) -> None:
        """Queue the packets the server will send."""
        self.incoming = list(packets)
        self.sent: list[str] = []
        self.closed = False

    async def __aenter__(self) -> Self:
        """Enter the connection."""
        return self

    async def __aexit__(self, *args: object) -> None:
        """Leave the connection."""
        self.closed = True

    async def receive(self, timeout: float) -> WSMessage:  # noqa: ARG002, ASYNC109
        """Return the next packet, or a close message."""
        if self.incoming:
            return WSMessage(WSMsgType.TEXT, self.incoming.pop(0), None)
        return WSMessage(WSMsgType.CLOSED, None, None)

    async def send_str(self, data: str) -> None:
        """Record an outgoing packet."""
        self.sent.append(data)

    async def close(self) -> None:
        """Close the socket."""
        self.closed = True


class FakeSession:
    """Hands out sockets in order."""

    def __init__(self, *sockets: FakeSocket) -> None:
        """Queue the sockets."""
        self.sockets = list(sockets)
        self.headers: list[dict[str, str]] = []

    def ws_connect(self, _url: str, **kwargs: Any) -> FakeSocket:
        """Open the next socket."""
        self.headers.append(kwargs["headers"])
        return self.sockets.pop(0)


async def run(session: FakeSession, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Run the client until every socket has been used."""
    mocks = {
        "on_event": AsyncMock(),
        "on_connect": AsyncMock(),
        "token_refresher": AsyncMock(),
    }
    disconnects: list[bool] = []
    client = AirboltRealtime(
        session,
        token_provider=lambda: "token",
        device_rooms=lambda: ["imei-1", ""],
        on_disconnect=lambda: disconnects.append(True),
        **mocks,
    )
    real_sleep = asyncio.sleep

    async def fake_sleep(_delay: float) -> None:
        if not session.sockets:
            await client.stop()
        await real_sleep(0)

    monkeypatch.setattr("asyncio.sleep", fake_sleep)
    async with asyncio.timeout(5):
        await client.run()
    return {**mocks, "disconnects": disconnects}


def test_event_round_trip() -> None:
    """An encoded event decodes to the same name and payload."""
    assert decode_event(encode_event("name", {"a": 1})) == ("name", {"a": 1})


@pytest.mark.parametrize(
    ("packet", "expected"),
    [
        ('4217["name",1]', ("name", 1)),
        ('42/nsp,["name"]', ("name", None)),
        ("2", None),
        ("42[]", None),
        ("42[1]", None),
    ],
)
def test_decode_event(packet: str, expected: tuple | None) -> None:
    """Acks and namespaces are skipped; non-events are ignored."""
    assert decode_event(packet) == expected


async def test_connect_join_and_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    """The client authenticates, joins rooms, answers pings and reports events."""
    socket = FakeSocket(
        OPEN,
        CONNECTED,
        "2",
        '42["room-connect","room joined."]',
        "42[broken",
        '42["device-info-update",{"data":{}}]',
    )
    session = FakeSession(socket)
    result = await run(session, monkeypatch)
    assert session.headers == [{"authorization": "token"}]
    assert socket.sent == [
        '40{"authorization": "token"}',
        '42["join-room",{"id":"","type":"user"}]',
        '42["join-room",{"id":"imei-1","type":"device"}]',
        "3",
    ]
    result["on_connect"].assert_awaited_once()
    result["on_event"].assert_awaited_once_with("device-info-update", {"data": {}})
    assert result["disconnects"] == [True]


async def test_reconnects(monkeypatch: pytest.MonkeyPatch) -> None:
    """A dropped connection is reopened."""
    session = FakeSession(FakeSocket(OPEN, CONNECTED), FakeSocket(OPEN, CONNECTED))
    result = await run(session, monkeypatch)
    assert result["on_connect"].await_count == 2  # noqa: PLR2004


async def test_rejected_token_is_refreshed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A refused connection triggers one login, not one per attempt."""
    refused = '44{"message":"Authentication required"}'
    session = FakeSession(FakeSocket(OPEN, refused), FakeSocket(OPEN, refused))
    result = await run(session, monkeypatch)
    result["token_refresher"].assert_awaited_once()
    result["on_connect"].assert_not_awaited()
