"""Shared base for Airbolt entities that change tracker settings."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .airbolt_api.client import AirboltClientError
from .hub import SettingLockedError

if TYPE_CHECKING:
    from collections.abc import Awaitable

    from homeassistant.helpers.device_registry import DeviceInfo

    from .hub import Hub, Tracker


class AirboltSettingEntity(CoordinatorEntity):
    """
    A tracker setting that can be changed from Home Assistant.

    Changes are sent to the Airbolt cloud; the new value is shown straight away and
    confirmed by the live update the server pushes afterwards. Changes made in the
    Airbolt app or dashboard arrive the same way.
    """

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _locked_by_auto_mode = False

    def __init__(self, hub: Hub, tracker: Tracker, key: str, name: str) -> None:
        """Initialize the setting entity."""
        super().__init__(hub.coordinator, context=tracker.id)
        self._hub = hub
        self._tracker = tracker
        self._attr_unique_id = f"{tracker.id}_{key}"
        self._attr_name = name

    @property
    def device_info(self) -> DeviceInfo:
        """Link this entity to its tracker device."""
        return self._tracker.build_device_info(parent=False)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Explain when Auto Mode is managing this setting."""
        if not self._locked_by_auto_mode:
            return None
        return {"managed_by_auto_mode": self._tracker.auto_mode}

    @callback
    def _handle_coordinator_update(self) -> None:
        """Write new state only when this entity's tracker changed."""
        data: dict[str, dict[str, bool]] = self.coordinator.data or {}
        if any(data.get(self._tracker.id, {}).values()):
            self.async_write_ha_state()

    async def _apply(self, change: Awaitable[None]) -> None:
        """Run a settings change and report failures in the Home Assistant UI."""
        try:
            await change
        except SettingLockedError as err:
            raise HomeAssistantError(str(err)) from err
        except AirboltClientError as err:
            msg = f"Could not change {self.name} for {self._tracker.name}: {err}"
            raise HomeAssistantError(msg) from err
