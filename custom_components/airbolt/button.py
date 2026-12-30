"""Buttons for Airbolt GPS trackers."""

# Home Assistant calls async_press; the sync variant is never used.
# pylint: disable=abstract-method

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError

from .airbolt_api.client import AirboltClientError
from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.device_registry import DeviceInfo
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .hub import Hub, Tracker


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add a location request button for each tracker."""
    hub: Hub = hass.data[DOMAIN][config_entry.entry_id]
    entities = [RequestLocationButton(hub, tracker) for tracker in hub.devices.values()]
    if entities:
        async_add_entities(entities)


class RequestLocationButton(ButtonEntity):
    """
    Ask the tracker to report its location now.

    The tracker answers when it next reaches the network (sooner in Responsiveness
    mode); the new position is pushed over the live connection and updates the
    tracker and its sensors as soon as it arrives.
    """

    _attr_has_entity_name = True
    _attr_icon = "mdi:crosshairs-question"

    def __init__(self, hub: Hub, tracker: Tracker) -> None:
        """Initialize the button."""
        self._hub = hub
        self._tracker = tracker
        self._attr_unique_id = f"{tracker.id}_request_location"
        self._attr_name = "Request Location Update"

    @property
    def device_info(self) -> DeviceInfo:
        """Link this button to its tracker device."""
        return self._tracker.build_device_info(parent=False)

    async def async_press(self) -> None:
        """Send the location request."""
        try:
            await self._hub.request_location(self._tracker)
        except AirboltClientError as err:
            msg = f"Could not request a location from {self._tracker.name}: {err}"
            raise HomeAssistantError(msg) from err
