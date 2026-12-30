"""The Airbolt API client class."""

import asyncio
import json
import logging
from typing import Self
from urllib.parse import urljoin

from aiohttp import ClientSession

from .classes import (
    FOUND_DEVICE_LIST_ADAPTER,
    DeviceHistoryPage,
    FoundDevice,
    LoginResult,
    UserInfo,
)

logger: logging.Logger = logging.getLogger("airbolt.client")

HTTP_OK = 200
HTTP_UNAUTHORIZED = 401


class AirboltClientError(Exception):
    """Base class for exceptions raised by the Airbolt API client."""


class AirboltClient:
    """Client for interacting with the Airbolt API."""

    BASE_URL = "https://airboltapiconnect.com/api/"

    _session: ClientSession
    _login_result: LoginResult
    _username: str
    _password: str

    def __init__(self) -> None:
        """
        Create an uninitialized instance of the Airbolt API client.

        The next call should be login().
        """
        self._session = ClientSession()
        self._session.headers.update(
            {
                "Accept": "application/json",
                "Authorization": "",
                "Content-Type": "application/json; charset=utf-8",
            }
        )

    async def __aenter__(self) -> Self:
        """
        Allow this client instance to be used as a context manager.

        Handles the lifecycle of the underlying aiohttp session.
        """
        return self

    async def __aexit__(
        self,
        *args: object,
    ) -> None:
        """
        Allow this client instance to be used as a context manager.

        Handles the lifecycle of the underlying aiohttp session.
        """
        await self.close()

    async def close(self) -> None:
        """Close the current aiohttp session."""
        await self._session.close()

    async def _get(self, path: str) -> str:
        """Execute a HTTP GET request for the given path relative to the API root."""
        retry = True
        while retry:
            response = await self._session.get(urljoin(AirboltClient.BASE_URL, path))

            if response.status == HTTP_OK:
                return await response.text()

            if response.status == HTTP_UNAUTHORIZED:
                logger.warning(
                    "Failed to GET %s: %i: %s", path, response.status, response.reason
                )
                await asyncio.sleep(500)
                await self._reauthenticate()
            else:
                retry = False

        response.raise_for_status()
        return ""  # should never happen since raise_for_status raises an exception

    async def _put(self, path: str, body: dict) -> dict:
        """Execute a HTTP PUT request and return the decoded JSON response."""
        return await self._send_json("PUT", path, body)

    async def _send_json(self, method: str, path: str, body: dict) -> dict:
        """
        Send a JSON request that changes something and return the JSON response.

        ``path`` is relative to the API root; a leading slash makes it relative to
        the host instead (the tracking-mode endpoint lives under ``/v3/api/``).
        On 401 the client logs in again once and retries.
        """
        url = urljoin(AirboltClient.BASE_URL, path)
        response = await self._session.request(method, url, json=body)
        if response.status == HTTP_UNAUTHORIZED:
            logger.warning("%s %s returned 401; logging in again", method, path)
            await self._reauthenticate()
            response = await self._session.request(method, url, json=body)
        if response.status != HTTP_OK:
            text = (await response.text())[:300]
            msg = f"Airbolt rejected the change ({response.status}): {text}"
            raise AirboltClientError(msg)
        return json.loads(await response.text() or "{}")

    async def request_location(self, device_uuid: str, mode: str = "once") -> None:
        """
        Ask a tracker to report its location now (the dashboard's Locate button).

        The new location arrives later as a ``location-history-insert`` live update.
        """
        await self._send_json(
            "POST", f"devices/locate/{device_uuid}", {"locationReportMode": mode}
        )

    async def update_tracking_mode(self, device_uuid: str, mode: str) -> dict:
        """
        Switch a tracker between ``auto`` and ``custom`` tracking mode.

        Returns the updated device document (auto mode also changes the interval).
        """
        result = await self._put(
            f"/v3/api/devices/tracking-mode/{device_uuid}", {"tracking_mode": mode}
        )
        return result.get("device") or {}

    async def update_operating_mode(self, device_id: str, mode: str) -> None:
        """Set ``responsiveness`` or ``batteryLife`` (``device_id`` is the _id)."""
        await self._put(f"devices/operating-mode/{device_id}", {"operatingMode": mode})

    async def update_device_settings(self, device_id: str, **fields: object) -> dict:
        """
        Update device fields such as scheduleReportInterval or scheduleReport.

        ``device_id`` is the device's ``_id`` (not its UUID). Returns the device.
        """
        return await self._put(f"devices/{device_id}", {"_id": device_id, **fields})

    async def _post(self, path: str, body: dict) -> str:
        """Execute a HTTP POST request for the given path relative to the API root."""
        retry = True
        while retry:
            response = await self._session.post(
                urljoin(AirboltClient.BASE_URL, path), json=body
            )

            if response.status == HTTP_OK:
                return await response.text()

            if response.status == HTTP_UNAUTHORIZED:
                await asyncio.sleep(500)
                await self._reauthenticate()
            else:
                retry = False

        response.raise_for_status()
        return ""  # should never happen since raise_for_status raises an exception

    async def login(self, username: str, password: str) -> LoginResult:
        """Authenticate to the remote API using the given credentials."""
        self._username = username
        self._password = password

        return await self._reauthenticate()

    @property
    def session(self) -> ClientSession:
        """The aiohttp session used for API calls (shared with live updates)."""
        return self._session

    @property
    def auth_header(self) -> str:
        """The current authorization header, or an empty string before login."""
        login_result = getattr(self, "_login_result", None)
        return login_result.auth_header if login_result else ""

    async def reauthenticate(self) -> LoginResult:
        """Log in again with the stored credentials to obtain a fresh token."""
        return await self._reauthenticate()

    async def _reauthenticate(self) -> LoginResult:
        raw_response = await self._post(
            "login",
            {
                "username": self._username,
                "password": self._password,
                "twoFactorCode": "",
            },
        )
        self._login_result = LoginResult.model_validate_json(raw_response)

        self._session.headers.update(
            {
                "Accept": "application/json",
                "Authorization": self._login_result.auth_header,
            }
        )

        logger.debug("Authenticated as %s", self._login_result.username)

        return self._login_result

    async def get_user_info(self) -> UserInfo:
        """Obtain information about the logged in user."""
        raw_data = await self._get("users/me")
        return UserInfo.model_validate_json(raw_data)

    async def find_devices(self) -> list[FoundDevice]:
        """Fetch a list of devices registered with this account."""
        raw_data = await self._get(
            f"devices/find/{self._login_result.id}?page=0&perPage=999"
        )
        result = FOUND_DEVICE_LIST_ADAPTER.validate_json(raw_data)
        return result.data

    async def get_device_history_page(
        self, device_uuid: str, page: int = 1, page_size: int = 10
    ) -> DeviceHistoryPage:
        """Fetch a list of past check-ins for the given device."""
        raw_data = await self._get(
            f"history/find/device/{device_uuid}?page={page}&perPage={page_size}"
        )
        return DeviceHistoryPage.model_validate_json(raw_data)
