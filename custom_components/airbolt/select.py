"""Drop-down settings for Airbolt GPS trackers."""

# Home Assistant calls the async_* methods; the sync variants are never used.
# pylint: disable=abstract-method

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.select import SelectEntity

from .const import (
    DOMAIN,
    OPERATING_MODE_BATTERY_LIFE,
    OPERATING_MODE_RESPONSIVENESS,
    REPORTING_INTERVAL_OPTIONS,
    TRACKING_MODE_AUTO,
    TRACKING_MODE_CUSTOM,
)
from .entity import AirboltSettingEntity

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .hub import Hub, Tracker

TRACKING_MODE_LABELS = {TRACKING_MODE_AUTO: "Auto", TRACKING_MODE_CUSTOM: "Custom"}
OPERATING_MODE_LABELS = {
    OPERATING_MODE_RESPONSIVENESS: "Responsiveness",
    OPERATING_MODE_BATTERY_LIFE: "Battery Life",
}


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add setting selects for each tracker."""
    hub: Hub = hass.data[DOMAIN][config_entry.entry_id]
    entities: list[SelectEntity] = []
    for tracker in hub.devices.values():
        entities.append(TrackingModeSelect(hub, tracker))
        entities.append(OperatingModeSelect(hub, tracker))
        entities.append(ReportingIntervalSelect(hub, tracker))
    if entities:
        async_add_entities(entities)


def _label_for_seconds(seconds: int) -> str:
    if seconds in REPORTING_INTERVAL_OPTIONS:
        return REPORTING_INTERVAL_OPTIONS[seconds]
    if seconds % 3600 == 0:
        hours = seconds // 3600
        return f"{hours} hours" if hours != 1 else "1 hour"
    minutes = round(seconds / 60)
    return f"{minutes} minutes" if minutes != 1 else "1 minute"


class TrackingModeSelect(AirboltSettingEntity, SelectEntity):
    """Auto Mode lets Airbolt manage location and motion tracking settings."""

    _attr_icon = "mdi:auto-mode"

    def __init__(self, hub: Hub, tracker: Tracker) -> None:
        """Initialize the select."""
        super().__init__(hub, tracker, "tracking_mode_setting", "Tracking Mode")
        self._attr_options = list(TRACKING_MODE_LABELS.values())

    @property
    def current_option(self) -> str | None:
        """Return the current tracking mode."""
        return TRACKING_MODE_LABELS.get(self._tracker.tracking_mode)

    async def async_select_option(self, option: str) -> None:
        """Change the tracking mode."""
        mode = next(k for k, v in TRACKING_MODE_LABELS.items() if v == option)
        await self._apply(self._hub.set_tracking_mode(self._tracker, mode))


class OperatingModeSelect(AirboltSettingEntity, SelectEntity):
    """Responsiveness (faster setting updates) or Battery Life."""

    _attr_icon = "mdi:speedometer"

    def __init__(self, hub: Hub, tracker: Tracker) -> None:
        """Initialize the select."""
        super().__init__(hub, tracker, "operating_mode_setting", "Operating Mode")
        self._attr_options = list(OPERATING_MODE_LABELS.values())

    @property
    def current_option(self) -> str | None:
        """Return the current operating mode."""
        return OPERATING_MODE_LABELS.get(self._tracker.operating_mode)

    async def async_select_option(self, option: str) -> None:
        """Change the operating mode."""
        mode = next(k for k, v in OPERATING_MODE_LABELS.items() if v == option)
        await self._apply(self._hub.set_operating_mode(self._tracker, mode))


class ReportingIntervalSelect(AirboltSettingEntity, SelectEntity):
    """How often the tracker sends a scheduled location update."""

    _attr_icon = "mdi:timer-cog"
    _locked_by_auto_mode = True

    def __init__(self, hub: Hub, tracker: Tracker) -> None:
        """Initialize the select."""
        super().__init__(
            hub, tracker, "reporting_interval_setting", "Location Update Interval"
        )

    @property
    def options(self) -> list[str]:
        """Return the dashboard's choices, plus the current value if it differs."""
        seconds = list(REPORTING_INTERVAL_OPTIONS)
        current = self._tracker.reporting_interval
        if current and current not in REPORTING_INTERVAL_OPTIONS:
            seconds = sorted([*seconds, current])
        return [_label_for_seconds(s) for s in seconds]

    @property
    def current_option(self) -> str | None:
        """Return the current interval."""
        current = self._tracker.reporting_interval
        return _label_for_seconds(current) if current else None

    async def async_select_option(self, option: str) -> None:
        """Change the interval."""
        seconds = next(
            (s for s, label in REPORTING_INTERVAL_OPTIONS.items() if label == option),
            self._tracker.reporting_interval,
        )
        await self._apply(self._hub.set_reporting_interval(self._tracker, seconds))
