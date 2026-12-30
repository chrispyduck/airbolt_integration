"""On/off settings for Airbolt GPS trackers: which location sources to use."""

# Home Assistant calls the async_* methods; the sync variants are never used.
# pylint: disable=abstract-method

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import SwitchEntity

from .const import (
    DOMAIN,
    LOCATION_SOURCE_CELL,
    LOCATION_SOURCE_GPS,
    LOCATION_SOURCE_WIFI,
)
from .entity import AirboltSettingEntity

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .hub import Hub, Tracker

# (source, unique id key, name, icon) in dashboard order
LOCATION_SOURCES = (
    (LOCATION_SOURCE_GPS, "location_source_gps", "GPS", "mdi:crosshairs-gps"),
    (LOCATION_SOURCE_WIFI, "location_source_wifi", "WiFi Location", "mdi:wifi-marker"),
    (
        LOCATION_SOURCE_CELL,
        "location_source_cell",
        "Backup Location",
        "mdi:radio-tower",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add location source switches for each tracker."""
    hub: Hub = hass.data[DOMAIN][config_entry.entry_id]
    entities = [
        LocationSourceSwitch(hub, tracker, *source)
        for tracker in hub.devices.values()
        for source in LOCATION_SOURCES
    ]
    if entities:
        async_add_entities(entities)


class LocationSourceSwitch(AirboltSettingEntity, SwitchEntity):
    """
    Use a location source (GPS, WiFi or cell backup) for scheduled reports.

    Backup location needs GPS: turning it on also turns GPS on, and turning GPS off
    also turns backup location off (the dashboard behaves the same way).
    """

    _locked_by_auto_mode = True

    def __init__(  # noqa: PLR0913, PLR0917
        self, hub: Hub, tracker: Tracker, source: str, key: str, name: str, icon: str
    ) -> None:
        """Initialize the switch."""
        # pylint: disable=too-many-arguments,too-many-positional-arguments
        super().__init__(hub, tracker, key, name)
        self._source = source
        self._attr_icon = icon

    @property
    def is_on(self) -> bool:
        """Return whether this source is used."""
        return self._source in self._tracker.schedule_report

    async def async_turn_on(self, **_kwargs: Any) -> None:
        """Start using this source."""
        await self._apply(
            self._hub.set_location_source(self._tracker, self._source, enabled=True)
        )

    async def async_turn_off(self, **_kwargs: Any) -> None:
        """Stop using this source."""
        await self._apply(
            self._hub.set_location_source(self._tracker, self._source, enabled=False)
        )
