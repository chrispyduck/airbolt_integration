"""
Shared fixtures: a fake Airbolt server and a minimal Home Assistant instance.

Nothing here talks to the network. The fake replaces the aiohttp session, so the
real API client, hub, coordinator and entities all run unchanged.
"""

import asyncio
import copy
import json
from collections.abc import AsyncIterator
from pathlib import Path
from types import MappingProxyType
from typing import Any
from unittest.mock import MagicMock
from urllib.parse import urlsplit

import pytest
from aiohttp import ClientResponseError
from homeassistant import loader
from homeassistant.config_entries import SOURCE_USER, ConfigEntries, ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry,
    category_registry,
    device_registry,
    entity,
    entity_registry,
    floor_registry,
    frame,
    issue_registry,
    label_registry,
    translation,
)

from custom_components.airbolt.airbolt_api import client as client_module
from custom_components.airbolt.airbolt_api import realtime as realtime_module
from custom_components.airbolt.const import DOMAIN

DEVICE_UUID = "uuid-1"
DEVICE_ID = "device-doc-1"
IMEI = "imei-1"
TIMESTAMP = "2026-01-02T03:04:05+00:00"


def user_payload() -> dict[str, Any]:
    """Return a user document as returned by the API."""
    return {
        "_id": "user-1",
        "username": "tester",
        "timeCreated": TIMESTAMP,
        "name": "Test User",
        "email": "tester@example.invalid",
        "roles": [],
        "failedLoginAttempts": 0,
        "twoFactorEnabled": False,
        "profilePicture": "",
        "blockedUntil": None,
        "country": "US",
        "currency": "USD",
        "timezone": "UTC",
        "deleted": False,
        "cellScanLimit": 10,
        "isSharedAccountAccepted": False,
    }


def login_payload() -> dict[str, Any]:
    """Return a login response."""
    return {
        **user_payload(),
        "authHeader": "Basic test-token",
        "session": {
            "_id": "session-1",
            "userId": "user-1",
            "key": "key",
            "time": TIMESTAMP,
            "createdAt": TIMESTAMP,
            "updatedAt": TIMESTAMP,
            "__v": 0,
        },
    }


def device_payload(**overrides: object) -> dict[str, Any]:
    """Return a tracker document; keyword arguments replace API fields."""
    payload = {
        "accelerometer": {
            "enable": True,
            "ultraPowerMode": False,
            "sendLocation": True,
            "sensitivity": 5,
            "duration": 30,
        },
        "alarm": False,
        "alertLevel": 0,
        "color": None,
        "deleted": False,
        "deviceType": "shield_gps",
        "_id": DEVICE_ID,
        "lastHistoryTime": TIMESTAMP,
        "latitude": 0.0,
        "longitude": 0.0,
        "markAsLost": 0,
        "modem_state": 1,
        "modem_temperature_f": 70,
        "modem_voltage": 3850,
        "operatingMode": "batteryLife",
        "scheduleReport": ["gps", "wifi"],
        "scheduleReportInterval": 3600,
        "temperature": {
            "enable": False,
            "sendLocation": False,
            "reAlertDuration": 0,
            "condition": "lessOrEqual",
            "level": 0,
            "unit": "f",
        },
        "tone": 0,
        "tsaAccessible": False,
        "waterAlarm": {
            "enable": False,
            "sendLocation": False,
            "reAlertDuration": 0,
        },
        "locationReportMode": "once",
        "ledFlash": False,
        "pushNotification": False,
        "emailAlerts": False,
        "locationUpdateNotification": False,
        "sosAlertNotification": False,
        "notificationEmails": [],
        "emergencyMode": False,
        "proximity": "medium",
        "deviceUUID": DEVICE_UUID,
        "devicePicture": "",
        "name": "Backpack",
        "timeCreated": TIMESTAMP,
        "lastSeenTime": TIMESTAMP,
        "esim": {
            "_id": "esim-1",
            "iccid": "esim-iccid",
            "eid": "esim-eid",
            "status": "active",
            "createdAt": TIMESTAMP,
            "updatedAt": TIMESTAMP,
        },
        "imei": IMEI,
        "iccid": "iccid-1",
        "isTrialAvailed": False,
        "listenToLock": False,
        "subscriptionRemindOn": None,
        "userId": "user-1",
        "passcode": "",
        "markedByUsername": "",
        "markedByEmail": "",
        "masterKey": "",
        "outOfRangeTimeout": None,
        "subscriptionRemindCount": None,
        "privilege": 0,
        "sharedUserCount": 0,
        "subscription": {"status": "active"},
        "cellScanLimit": 10,
        "tracking_mode": "custom",
    }
    payload.update(overrides)
    return copy.deepcopy(payload)


def history_payload(**overrides: object) -> dict[str, Any]:
    """Return a history entry; keyword arguments replace API fields."""
    payload = {
        "_id": "history-1",
        "deviceUUID": DEVICE_UUID,
        "modem_voltage": 3850,
        "modem_temperature": 72,
        "type": "gps",
        "timeCreated": TIMESTAMP,
        "latitude": 40.0,
        "longitude": -75.0,
        "accuracy": 12.0,
        "locationChanged": True,
        "duration": 0,
        "alertType": "Schedule",
        "address": "1 Example Street",
        "lastSeenOn": TIMESTAMP,
    }
    payload.update(overrides)
    return payload


def history_page(*entries: dict[str, Any]) -> dict[str, Any]:
    """Wrap history entries in a page response."""
    return {
        "success": True,
        "data": list(entries),
        "pagination": {
            "total": len(entries),
            "totalPages": 1,
            "next": 1,
            "hasNext": False,
            "prev": 1,
            "hasPrev": False,
            "perPage": 1,
            "current": 1,
        },
    }


class FakeResponse:
    """The parts of aiohttp.ClientResponse that the client uses."""

    def __init__(self, status: int, body: object) -> None:
        """Store the status and JSON body."""
        self.status = status
        self.reason = "reason"
        self._body = body

    async def text(self) -> str:
        """Return the body as JSON text."""
        return json.dumps(self._body)

    def raise_for_status(self) -> None:
        """Raise like aiohttp does for an error status."""
        if self.status >= 400:  # noqa: PLR2004
            raise ClientResponseError(MagicMock(), (), status=self.status)


class FakeAirbolt:
    """An in-memory Airbolt API, standing in for aiohttp.ClientSession."""

    def __init__(self) -> None:
        """Start with one tracker that has one location."""
        self.headers: dict[str, str] = {}
        self.devices = [device_payload()]
        self.history = [history_payload()]
        self.requests: list[tuple[str, str, Any]] = []
        self.queued: list[FakeResponse] = []
        self.closed = False

    async def get(self, url: str) -> FakeResponse:
        """Handle a GET."""
        return self._handle("GET", url, None)

    async def post(self, url: str, json: object = None) -> FakeResponse:
        """Handle a POST."""
        return self._handle("POST", url, json)

    async def request(self, method: str, url: str, json: object = None) -> FakeResponse:
        """Handle any other method."""
        return self._handle(method, url, json)

    async def close(self) -> None:
        """Record that the session was closed."""
        self.closed = True

    def _handle(self, method: str, url: str, body: object) -> FakeResponse:
        path = urlsplit(url).path
        self.requests.append((method, path, body))
        if self.queued:
            return self.queued.pop(0)
        if path == "/api/login":
            return FakeResponse(200, login_payload())
        if path == "/api/users/me":
            return FakeResponse(200, user_payload())
        if path.startswith("/api/devices/find/"):
            pagination = history_page()["pagination"]
            return FakeResponse(200, {"data": self.devices, "pagination": pagination})
        if path.startswith("/api/history/find/device/"):
            return FakeResponse(200, history_page(*self.history[:1]))
        return FakeResponse(200, {})


@pytest.fixture
def airbolt(monkeypatch: pytest.MonkeyPatch) -> FakeAirbolt:
    """Route every API client to a fake server and keep live updates offline."""
    fake = FakeAirbolt()
    monkeypatch.setattr(client_module, "ClientSession", lambda: fake)

    async def _idle(_self: object) -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(realtime_module.AirboltRealtime, "run", _idle)
    return fake


@pytest.fixture
async def hass(tmp_path: Path) -> AsyncIterator[HomeAssistant]:
    """Return a bare Home Assistant instance with the registries loaded."""
    hass = HomeAssistant(str(tmp_path))
    frame.async_setup(hass)
    loader.async_setup(hass)
    entity.async_setup(hass)
    device_registry.async_setup(hass)
    translation.async_setup(hass)
    hass.config_entries = ConfigEntries(hass, {})
    # The entity registry waits for config entries, so they are initialized first.
    await hass.config_entries.async_initialize()
    for registry in (
        area_registry,
        category_registry,
        device_registry,
        entity_registry,
        floor_registry,
        issue_registry,
        label_registry,
    ):
        await registry.async_load(hass)
    yield hass
    await hass.async_stop(force=True)


@pytest.fixture
async def entry(hass: HomeAssistant, airbolt: FakeAirbolt) -> ConfigEntry:
    """Set up the integration from a config entry."""
    config_entry = ConfigEntry(
        data={"username": "tester", "password": "test-password"},
        discovery_keys=MappingProxyType({}),
        domain=DOMAIN,
        minor_version=1,
        options={},
        source=SOURCE_USER,
        subentries_data=None,
        title="Test",
        unique_id="tester",
        version=1,
    )
    await hass.config_entries.async_add(config_entry)
    await hass.async_block_till_done()
    return config_entry
