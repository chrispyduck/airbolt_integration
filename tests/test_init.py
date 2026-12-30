"""Setup and unload of the integration inside Home Assistant."""

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .conftest import DEVICE_UUID, FakeAirbolt


async def test_setup_creates_entities(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Every platform registers its entities for the tracker."""
    assert entry.state is ConfigEntryState.LOADED
    entries = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    counts: dict[str, int] = {}
    for item in entries:
        counts[item.domain] = counts.get(item.domain, 0) + 1
        assert item.unique_id.startswith(DEVICE_UUID)
    assert counts == {
        "button": 1,
        "device_tracker": 1,
        "select": 3,
        "sensor": 19,
        "switch": 3,
    }


async def test_unload_closes_session(
    hass: HomeAssistant, entry: ConfigEntry, airbolt: FakeAirbolt
) -> None:
    """Unloading the entry releases the API session."""
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert airbolt.closed
