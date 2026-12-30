"""Entity states and actions, through Home Assistant."""

import pytest
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from custom_components.airbolt.airbolt_api import EVENT_DEVICE_INFO_UPDATE
from custom_components.airbolt.const import DOMAIN

from .conftest import DEVICE_UUID, IMEI, FakeAirbolt, FakeResponse


def entity_id(hass: HomeAssistant, platform: str, key: str = "") -> str:
    """Look up an entity by the suffix of its unique id."""
    unique_id = f"{DEVICE_UUID}_{key}" if key else DEVICE_UUID
    found = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    assert found, unique_id
    return found


def state(hass: HomeAssistant, platform: str, key: str = "") -> str:
    """Return the state of an entity."""
    return hass.states.get(entity_id(hass, platform, key)).state


async def call(
    hass: HomeAssistant, platform: str, service: str, key: str, **data: object
) -> None:
    """Call a service on an entity."""
    await hass.services.async_call(
        platform,
        service,
        {"entity_id": entity_id(hass, platform, key), **data},
        blocking=True,
    )


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("last_seen", "2026-01-02T03:04:05+00:00"),
        ("modem_temperature", "72"),
        ("modem_voltage", "3.85"),
        ("device_type", "Shield Gps"),
        ("reporting_interval", "3600"),
        ("reported_address", "1 Example Street"),
    ],
)
async def test_sensor_states(
    hass: HomeAssistant, entry: ConfigEntry, key: str, expected: str
) -> None:
    """Sensors show the tracker's values."""
    assert state(hass, "sensor", key) == expected


async def test_location(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """The device tracker reports coordinates."""
    attributes = hass.states.get(entity_id(hass, "device_tracker")).attributes
    assert (attributes["latitude"], attributes["longitude"]) == (40.0, -75.0)
    assert attributes["gps_accuracy"] == 12  # noqa: PLR2004


async def test_pushed_update_refreshes_state(
    hass: HomeAssistant, entry: ConfigEntry
) -> None:
    """A live update shows up without polling."""
    hub = hass.data[DOMAIN][entry.entry_id]
    await hub._handle_realtime_event(  # noqa: SLF001
        EVENT_DEVICE_INFO_UPDATE, {"data": {"imei": IMEI, "modem_voltage": 4000}}
    )
    await hass.async_block_till_done()
    assert state(hass, "sensor", "modem_voltage") == "4.0"


async def test_select_interval(
    hass: HomeAssistant, entry: ConfigEntry, airbolt: FakeAirbolt
) -> None:
    """Choosing an interval sends the number of seconds."""
    key = "reporting_interval_setting"
    await call(hass, "select", "select_option", key, option="5 minutes")
    assert airbolt.requests[-1][2]["scheduleReportInterval"] == 300  # noqa: PLR2004
    assert state(hass, "select", key) == "5 minutes"


async def test_switch_turns_source_off(
    hass: HomeAssistant, entry: ConfigEntry, airbolt: FakeAirbolt
) -> None:
    """Turning a source off removes it."""
    await call(hass, "switch", "turn_off", "location_source_wifi")
    assert airbolt.requests[-1][2]["scheduleReport"] == ["gps"]
    assert state(hass, "switch", "location_source_wifi") == "off"


async def test_locked_setting_raises(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Auto mode is explained to the user."""
    hub = hass.data[DOMAIN][entry.entry_id]
    hub.devices[DEVICE_UUID].apply_info_update({"tracking_mode": "auto"})
    with pytest.raises(HomeAssistantError, match="Auto Mode"):
        await call(hass, "switch", "turn_off", "location_source_wifi")


async def test_button_requests_location(
    hass: HomeAssistant, entry: ConfigEntry, airbolt: FakeAirbolt
) -> None:
    """Pressing the button asks the tracker to report."""
    await call(hass, "button", "press", "request_location")
    assert airbolt.requests[-1][1] == f"/api/devices/locate/{DEVICE_UUID}"


async def test_button_failure_raises(
    hass: HomeAssistant, entry: ConfigEntry, airbolt: FakeAirbolt
) -> None:
    """A refused request surfaces as a Home Assistant error."""
    airbolt.queued = [FakeResponse(400, {})]
    with pytest.raises(HomeAssistantError, match="Could not request"):
        await call(hass, "button", "press", "request_location")
