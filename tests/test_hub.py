"""Hub behaviour: polling, pushed events and settings changes."""

from collections.abc import AsyncIterator

import pytest
from homeassistant.core import HomeAssistant

from custom_components.airbolt.airbolt_api import (
    EVENT_DEVICE_INFO_UPDATE,
    EVENT_LOCATION_HISTORY_INSERT,
)
from custom_components.airbolt.const import (
    BACKUP_REFRESH_INTERVAL,
    FALLBACK_POLL_INTERVAL,
)
from custom_components.airbolt.hub import Hub, SettingLockedError

from .conftest import (
    DEVICE_UUID,
    IMEI,
    FakeAirbolt,
    FakeResponse,
    device_payload,
    history_payload,
)

LATER = "2026-01-02T04:00:00+00:00"


@pytest.fixture
async def hub(hass: HomeAssistant, airbolt: FakeAirbolt) -> AsyncIterator[Hub]:
    """Return a started hub with the request log cleared."""
    instance = Hub(hass)
    await instance.start("tester", "test-password")
    airbolt.requests.clear()
    yield instance
    await instance.coordinator.async_shutdown()
    await instance.close()


def test_start_loads_devices(hub: Hub) -> None:
    """Trackers and their latest positions are loaded."""
    assert hub.devices[DEVICE_UUID].latitude == 40.0  # noqa: PLR2004
    assert hub.name == "Test User (tester)"
    assert hub.hub_id == "user-1"


async def test_start_without_history(hass: HomeAssistant, airbolt: FakeAirbolt) -> None:
    """A tracker that never reported still loads."""
    airbolt.history = []
    instance = Hub(hass)
    await instance.start("tester", "test-password")
    assert DEVICE_UUID in instance.devices
    await instance.close()


async def test_refresh_picks_up_changes(hub: Hub, airbolt: FakeAirbolt) -> None:
    """Polling updates known trackers and adds new ones."""
    airbolt.devices = [
        device_payload(name="Suitcase"),
        device_payload(deviceUUID="uuid-2", imei="imei-2"),
    ]
    await hub.coordinator.async_refresh()
    assert hub.coordinator.last_update_success
    assert hub.devices[DEVICE_UUID].name == "Suitcase"
    assert "uuid-2" in hub.devices


async def test_refresh_failure_is_reported(hub: Hub, airbolt: FakeAirbolt) -> None:
    """An API error marks the update as failed."""
    airbolt.queued = [FakeResponse(500, {})]
    await hub.coordinator.async_refresh()
    assert not hub.coordinator.last_update_success


async def test_pushed_device_update(hub: Hub) -> None:
    """A device update is matched by IMEI and published."""
    await hub._handle_realtime_event(  # noqa: SLF001
        EVENT_DEVICE_INFO_UPDATE, {"data": {"imei": IMEI, "modem_voltage": 4000}}
    )
    assert hub.devices[DEVICE_UUID].modem_voltage == 4000  # noqa: PLR2004
    assert hub.coordinator.data == {DEVICE_UUID: {"device": True}}


async def test_pushed_location(hub: Hub, airbolt: FakeAirbolt) -> None:
    """A complete history entry is applied without another request."""
    data = {**history_payload(timeCreated=LATER, latitude=41.0), "imei": IMEI}
    await hub._handle_realtime_event(EVENT_LOCATION_HISTORY_INSERT, {"data": data})  # noqa: SLF001
    assert hub.devices[DEVICE_UUID].latitude == 41.0  # noqa: PLR2004
    assert airbolt.requests == []


async def test_incomplete_pushed_location_is_fetched(
    hub: Hub, airbolt: FakeAirbolt
) -> None:
    """A partial entry triggers a read of the newest history."""
    airbolt.history = [history_payload(timeCreated=LATER, latitude=42.0)]
    await hub._handle_realtime_event(  # noqa: SLF001
        EVENT_LOCATION_HISTORY_INSERT, {"data": {"imei": IMEI}}
    )
    assert hub.devices[DEVICE_UUID].latitude == 42.0  # noqa: PLR2004


@pytest.mark.parametrize(
    ("name", "payload"),
    [
        (EVENT_DEVICE_INFO_UPDATE, {}),
        (EVENT_DEVICE_INFO_UPDATE, {"data": {"imei": "unknown"}}),
        ("something-else", {"data": {"imei": IMEI}}),
    ],
)
async def test_irrelevant_events_are_ignored(
    hub: Hub, name: str, payload: dict
) -> None:
    """Nothing is published for events that do not apply."""
    await hub._handle_realtime_event(name, payload)  # noqa: SLF001
    assert hub.coordinator.data is None


async def test_poll_interval_follows_connection(hub: Hub) -> None:
    """Polling slows while connected and resumes on disconnect."""
    await hub._handle_realtime_connect()  # noqa: SLF001
    assert hub.coordinator.update_interval == BACKUP_REFRESH_INTERVAL
    hub._handle_realtime_disconnect()  # noqa: SLF001
    assert hub.coordinator.update_interval == FALLBACK_POLL_INTERVAL


@pytest.mark.parametrize(
    ("start", "source", "enabled", "expected"),
    [
        (["wifi"], "cell", True, ["wifi", "gps", "cell"]),
        (["gps", "cell", "wifi"], "gps", False, ["wifi"]),
        (["gps"], "gps", True, ["gps"]),
        (["gps", "wifi"], "wifi", False, ["gps"]),
    ],
)
async def test_location_source_rules(
    hub: Hub,
    airbolt: FakeAirbolt,
    start: list[str],
    source: str,
    enabled: bool,  # noqa: FBT001
    expected: list[str],
) -> None:
    """Cell backup depends on GPS, as in the dashboard."""
    tracker = hub.devices[DEVICE_UUID]
    tracker.apply_info_update({"scheduleReport": start})
    await hub.set_location_source(tracker, source, enabled=enabled)
    assert tracker.schedule_report == expected
    assert airbolt.requests[-1][2]["scheduleReport"] == expected


async def test_auto_mode_locks_settings(hub: Hub, airbolt: FakeAirbolt) -> None:
    """Managed settings cannot be changed, and nothing is sent."""
    tracker = hub.devices[DEVICE_UUID]
    tracker.apply_info_update({"tracking_mode": "auto"})
    with pytest.raises(SettingLockedError):
        await hub.set_reporting_interval(tracker, 60)
    with pytest.raises(SettingLockedError):
        await hub.set_location_source(tracker, "gps", enabled=False)
    assert airbolt.requests == []


async def test_tracking_mode_applies_server_response(
    hub: Hub, airbolt: FakeAirbolt
) -> None:
    """Auto mode can also change the interval."""
    tracker = hub.devices[DEVICE_UUID]
    airbolt.queued = [FakeResponse(200, {"device": {"scheduleReportInterval": 900}})]
    await hub.set_tracking_mode(tracker, "auto")
    assert tracker.auto_mode
    assert tracker.reporting_interval == 900  # noqa: PLR2004
