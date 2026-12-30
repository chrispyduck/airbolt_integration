"""A demonstration 'hub' that connects several devices."""

from __future__ import annotations

# In a real implementation, this would be in an external library that's on PyPI.
# The PyPI package needs to be included in the `requirements` section of manifest.json
# See https://developers.home-assistant.io/docs/creating_integration_manifest
# for more information.
# This dummy hub always returns 3 rollers.
import collections
import logging
from datetime import datetime
from typing import TYPE_CHECKING, Any

from aiohttp import ClientResponseError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from pydantic import TypeAdapter, ValidationError

from . import airbolt_api as api
from .const import (
    BACKUP_REFRESH_INTERVAL,
    DOMAIN,
    FALLBACK_POLL_INTERVAL,
    LOCATION_SOURCE_CELL,
    LOCATION_SOURCE_GPS,
    TRACKING_MODE_AUTO,
    TRACKING_MODE_CUSTOM,
)

if TYPE_CHECKING:
    import asyncio

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

_DATETIME_ADAPTER = TypeAdapter(datetime)
# Statuses from the login endpoint that mean the credentials were refused.
_REFUSED_LOGIN_STATUSES = (400, 401, 403)


_LOGGER = logging.getLogger(f"{DOMAIN}.hub")


class Tracker:
    """Maintains state for a GPS tracker."""

    # pylint: disable=too-many-instance-attributes,too-many-public-methods

    _id: str
    _name: str
    _model: str
    _hass_device: DeviceInfo
    _hass_device_pointer: DeviceInfo
    _last_report: api.HistoryEntry | None
    _last_seen: datetime
    _imei: str
    _iccid: str
    _esim_iccid: str
    _esim_eid: str
    _esim_status: str
    _modem_state: int
    _modem_temperature: int
    _modem_voltage: int
    _device_type: str
    _operating_mode: str
    _reporting_interval: int
    _accelerometer: api.AccelerometerConfiguration
    _subscription_status: api.DeviceSubscription
    _last_report_type: str | None
    _cell_requests_count: int | None
    _cell_requests_reset_on: datetime | None
    _cell_scan_limit: int
    _esim_updated_at: datetime
    _device_id: str
    _tracking_mode: str
    _schedule_report: list[str]

    def __init__(self, discovered_info: api.FoundDevice) -> None:
        """
        Create an instance of a Tracker.

        Represents a single Airbolt GPS device.
        """
        self._id = discovered_info.device_uuid
        self._name = ""
        self._model = ""
        self._last_report = None
        self._device_type = discovered_info.device_type
        self._operating_mode = discovered_info.operating_mode
        self._accelerometer = discovered_info.accelerometer
        self._subscription_status = discovered_info.subscription
        self._last_report_type = discovered_info.last_report_type
        self._cell_requests_count = discovered_info.cell_requests_count
        self._cell_requests_reset_on = discovered_info.cell_requests_reset_on
        self._cell_scan_limit = discovered_info.cell_scan_limit
        self._esim_updated_at = discovered_info.esim.updated_at
        self._device_id = discovered_info.id
        self._tracking_mode = discovered_info.tracking_mode or TRACKING_MODE_CUSTOM
        self._schedule_report = list(discovered_info.schedule_report)
        self.update_device(discovered_info)

    def update_device(self, discovered_info: api.FoundDevice) -> bool:
        """Update properties of this device."""
        # pylint: disable=too-many-boolean-expressions
        if (
            self._name == discovered_info.name
            and self._model == discovered_info.device_type
            and self._last_seen == discovered_info.last_seen_time
            and self._imei == discovered_info.imei
            and self._iccid == discovered_info.iccid
            and self._esim_iccid == discovered_info.esim.iccid
            and self._esim_eid == discovered_info.esim.eid
            and self._esim_status == discovered_info.esim.status
            and self._modem_temperature == discovered_info.modem_temperature_f
            and self._modem_state == discovered_info.modem_state
            and self._modem_voltage == discovered_info.modem_voltage
            and self._device_type == discovered_info.device_type
            and self._operating_mode == discovered_info.operating_mode
            and self._reporting_interval == discovered_info.schedule_report_interval
            and self._accelerometer == discovered_info.accelerometer
            and self._subscription_status == discovered_info.subscription
            and self._last_report_type == discovered_info.last_report_type
            and self._cell_requests_count == discovered_info.cell_requests_count
            and self._cell_requests_reset_on == discovered_info.cell_requests_reset_on
            and self._cell_scan_limit == discovered_info.cell_scan_limit
            and self._esim_updated_at == discovered_info.esim.updated_at
            and self._tracking_mode
            == (discovered_info.tracking_mode or TRACKING_MODE_CUSTOM)
            and self._schedule_report == list(discovered_info.schedule_report)
        ):
            return False

        self._name = discovered_info.name
        self._model = discovered_info.device_type
        self._last_seen = discovered_info.last_seen_time
        self._imei = discovered_info.imei
        self._iccid = discovered_info.iccid
        self._esim_iccid = discovered_info.esim.iccid
        self._esim_eid = discovered_info.esim.eid
        self._esim_status = discovered_info.esim.status
        self._modem_temperature = discovered_info.modem_temperature_f
        self._modem_state = discovered_info.modem_state
        self._modem_voltage = discovered_info.modem_voltage
        self._device_type = discovered_info.device_type
        self._operating_mode = discovered_info.operating_mode
        self._reporting_interval = discovered_info.schedule_report_interval
        self._accelerometer = discovered_info.accelerometer
        self._subscription_status = discovered_info.subscription
        self._last_report_type = discovered_info.last_report_type
        self._cell_requests_count = discovered_info.cell_requests_count
        self._cell_requests_reset_on = discovered_info.cell_requests_reset_on
        self._cell_scan_limit = discovered_info.cell_scan_limit
        self._esim_updated_at = discovered_info.esim.updated_at
        self._device_id = discovered_info.id
        self._tracking_mode = discovered_info.tracking_mode or TRACKING_MODE_CUSTOM
        self._schedule_report = list(discovered_info.schedule_report)
        return True

    def update_location(self, history_entry: api.HistoryEntry) -> bool:
        """
        Update the tracker data from the given history entry.

        Returns a boolean indicating whether anything changed.
        """
        if (
            self._last_report
            and self._last_report.time_created == history_entry.time_created
        ):
            return False

        self._last_report = history_entry
        self._last_seen = history_entry.time_created
        _LOGGER.debug(
            "Updated last location for %s: %s (%f, %f)",
            self.id,
            self.name,
            self.latitude,
            self.longitude,
        )
        if history_entry.modem_voltage:
            self._modem_voltage = history_entry.modem_voltage
        if history_entry.modem_temperature:
            self._modem_temperature = history_entry.modem_temperature
        return True

    def apply_info_update(self, data: dict[str, Any]) -> bool:
        """
        Apply a pushed ``device-info-update`` payload (or a settings response).

        Modem reports carry only modem fields; when a setting is changed anywhere
        (dashboard, app or Home Assistant) the server pushes the whole device
        document, so settings are applied too. Returns whether anything changed.
        """
        changed = False

        def _set(attr: str, value: object) -> None:
            nonlocal changed
            if value is not None and getattr(self, attr, None) != value:
                setattr(self, attr, value)
                changed = True

        if data.get("lastSeenTime"):
            try:
                last_seen = _DATETIME_ADAPTER.validate_python(data["lastSeenTime"])
                _set("_last_seen", last_seen)
            except ValidationError:
                _LOGGER.debug("Ignoring bad lastSeenTime %r", data["lastSeenTime"])
        _set("_modem_state", data.get("modem_state"))
        _set("_modem_temperature", data.get("modem_temperature_f"))
        _set("_modem_voltage", data.get("modem_voltage"))
        _set("_operating_mode", data.get("operatingMode"))
        _set("_reporting_interval", data.get("scheduleReportInterval"))
        _set("_tracking_mode", data.get("tracking_mode"))
        if isinstance(data.get("scheduleReport"), list):
            _set("_schedule_report", list(data["scheduleReport"]))
        if isinstance(data.get("name"), str) and data["name"]:
            _set("_name", data["name"])
        if isinstance(data.get("accelerometer"), dict):
            try:
                accel = api.AccelerometerConfiguration.model_validate(
                    data["accelerometer"]
                )
                _set("_accelerometer", accel)
            except ValidationError:
                _LOGGER.debug("Ignoring bad accelerometer %r", data["accelerometer"])
        return changed

    @property
    def id(self) -> str:
        """Unique identifier of this tracker."""
        return self._id

    @property
    def device_id(self) -> str:
        """Server-side document id (``_id``), used by most settings endpoints."""
        return self._device_id

    @property
    def tracking_mode(self) -> str:
        """``auto`` (Airbolt manages tracking) or ``custom``."""
        return self._tracking_mode

    @property
    def auto_mode(self) -> bool:
        """Whether Auto Mode is on (manual tracking settings are then locked)."""
        return self._tracking_mode == TRACKING_MODE_AUTO

    @property
    def schedule_report(self) -> list[str]:
        """Location sources used for scheduled reports: gps, wifi, cell."""
        return list(self._schedule_report)

    @property
    def imei(self) -> str:
        """IMEI of the tracker; used to address its live update room."""
        return self._imei

    @property
    def name(self) -> str:
        """Friendly name of this tracker."""
        return self._name

    @property
    def latitude(self) -> float:
        """Last reported latitude of this tracker."""
        if not self._last_report:
            raise MissingDataError
        return self._last_report.latitude

    @property
    def longitude(self) -> float:
        """Last reported longitude of this tracker."""
        if not self._last_report:
            raise MissingDataError
        return self._last_report.longitude

    @property
    def accuracy(self) -> int:
        """Accuracy (in meters) of the last reported location of this tracker."""
        if not self._last_report:
            raise MissingDataError
        return int(self._last_report.accuracy or 10000)

    @property
    def address(self) -> str:
        """Geocoded address of the last location of this tracker."""
        if not self._last_report:
            raise MissingDataError
        return self._last_report.address

    @property
    def alert_type(self) -> str:
        """Type of last report sent by this tracker: SOS, Motion, Schedule, Water(?)."""
        if not self._last_report:
            raise MissingDataError
        return self._last_report.alert_type

    @property
    def last_report_time(self) -> datetime:
        """The timestamp of the last report from this tracker."""
        if not self._last_report:
            raise MissingDataError
        return self._last_report.time_created

    @property
    def last_seen(self) -> datetime:
        """
        The timestamp of when this tracker was last seen.

        I'm not sure why this is different from the last report time.
        """
        return self._last_seen

    @property
    def modem_temperature(self) -> int | None:
        """Temperature of the modem when the tracker last reported."""
        return self._modem_temperature

    @property
    def modem_voltage(self) -> int | None:
        """Voltage of the modem when the tracker last reported."""
        return self._modem_voltage

    @property
    def device_type(self) -> str:
        """Type of the device."""
        return self._device_type

    @property
    def operating_mode(self) -> str:
        """The operating mode of the device."""
        return self._operating_mode

    @property
    def reporting_interval(self) -> int:
        """The reporting interval of the device."""
        return self._reporting_interval

    @property
    def accelerometer(self) -> api.AccelerometerConfiguration:
        """The accelerometer configuration of the device."""
        return self._accelerometer

    @property
    def subscription_status(self) -> str:
        """The subscription status of the device."""
        if (
            self._subscription_status.end_time
            and self._subscription_status.end_time
            >= datetime.now(tz=self._subscription_status.end_time.tzinfo)
        ):
            return "Active until " + self._subscription_status.end_time.strftime(
                "%Y-%m-%d"
            )
        return self._subscription_status.status

    @property
    def last_report_type(self) -> str | None:
        """The type of the last report from this device."""
        return self._last_report_type

    @property
    def cell_requests_count(self) -> int | None:
        """The count of cell requests."""
        return self._cell_requests_count

    @property
    def cell_requests_reset_on(self) -> datetime | None:
        """When the cell requests count resets."""
        return self._cell_requests_reset_on

    @property
    def cell_scan_limit(self) -> int:
        """The cell scan limit."""
        return self._cell_scan_limit

    @property
    def esim_iccid(self) -> str:
        """The eSIM ICCID."""
        return self._esim_iccid

    @property
    def esim_eid(self) -> str:
        """The eSIM EID."""
        return self._esim_eid

    @property
    def esim_status(self) -> str:
        """The eSIM status."""
        return self._esim_status

    @property
    def esim_updated_at(self) -> datetime:
        """When the eSIM information was last updated."""
        return self._esim_updated_at

    def build_device_info(self, *, parent: bool = False) -> DeviceInfo:
        """
        Return a DeviceInfo instance.

        Used to relate entities under a single device.
        """
        if parent:
            return DeviceInfo(
                identifiers={(DOMAIN, self._id)},
                manufacturer="Airbolt",
                name=self.name,
                model=self._model,
            )

        return DeviceInfo(
            identifiers={(DOMAIN, self._id)},
            manufacturer="Airbolt",
        )


class AirboltCoordinator(DataUpdateCoordinator):
    """Centralize fetches from Airbolt API to reduce traffic."""

    def __init__(self, hass: HomeAssistant, hub: Hub) -> None:
        """Create an instance of AirboltCoordinator."""
        super().__init__(
            hass,
            _LOGGER,
            # Name of the data. For logging purposes.
            name=self.__class__.__name__,
            # Poll at the original rate until the push connection is up; then
            # Hub switches to the slow backup refresh (see _handle_realtime_connect).
            update_interval=FALLBACK_POLL_INTERVAL,
        )
        self._hub = hub

    async def _async_update_data(self) -> dict[str, dict[str, bool]]:
        """
        Fetch data from API endpoint.

        This is the place to pre-process the data to lookup tables
        so entities can quickly look up their data.
        """
        try:
            # Note: asyncio.TimeoutError and aiohttp.ClientError are already
            # handled by the data update coordinator.
            _LOGGER.debug("Beginning background update")
            # async with async_timeout.timeout(10):
            # Grab active context variables to limit data required to be
            # fetched from API
            # Note: using context is not required if there is no need or
            # ability to limit data retrieved from API.
            listening_tracker_ids: set[str] = set(self.async_contexts())
            coordinator_data: dict[str, dict[str, bool]] = collections.defaultdict(dict)

            # discover devices
            for discovered_device in await self._hub.client.find_devices():
                tracker_id = discovered_device.device_uuid
                if tracker_id in self._hub.devices:
                    coordinator_data[tracker_id]["device"] = self._hub.devices[
                        tracker_id
                    ].update_device(discovered_device)
                else:
                    # for later: notify hass of newly discovered item
                    _LOGGER.debug(
                        "Discovered new device %s: %s",
                        tracker_id,
                        discovered_device.name,
                    )
                    self._hub.devices[tracker_id] = Tracker(discovered_device)

            # make sure live updates are subscribed for every known device
            await self._hub.sync_realtime_rooms()

            # update trackers that are listening for updates
            for tracker_id in listening_tracker_ids:
                tracker = self._hub.devices[tracker_id]
                page = await self._hub.client.get_device_history_page(
                    tracker.id, page=1, page_size=1
                )
                if page.success and page.data:
                    coordinator_data[tracker_id]["location"] = tracker.update_location(
                        page.data[0]
                    )

        except Exception as exc:
            msg = "Error communicating with API"
            raise UpdateFailed(msg) from exc

        return coordinator_data


class Hub:
    """Dummy hub for Hello World example."""

    # pylint: disable=too-many-instance-attributes

    manufacturer = "Airbolt"

    _coordinator: AirboltCoordinator
    _hass: HomeAssistant
    _client: api.AirboltClient
    _user: api.UserInfo
    _devices: dict[str, Tracker]
    _realtime: api.AirboltRealtime | None
    _realtime_task: asyncio.Task | None

    def __init__(self, hass: HomeAssistant) -> None:
        """Init dummy hub."""
        self._hass = hass
        self._client = api.AirboltClient()
        self._coordinator = AirboltCoordinator(hass, self)
        self._devices = {}
        self._realtime = None
        self._realtime_task = None
        self._realtime_connected_before = False

    async def close(self) -> None:
        """Clean up this hub instance."""
        if self._realtime is not None:
            await self._realtime.stop()
        if self._realtime_task is not None and not self._realtime_task.done():
            self._realtime_task.cancel()
        self._realtime = None
        self._realtime_task = None
        await self._client.close()

    def start_realtime(self, entry: ConfigEntry) -> None:
        """Open the push connection used by the Airbolt dashboard for live updates."""
        self._realtime = api.AirboltRealtime(
            self._client.session,
            token_provider=lambda: self._client.auth_header,
            token_refresher=self._client.reauthenticate,
            device_rooms=lambda: [t.imei for t in self._devices.values() if t.imei],
            on_event=self._handle_realtime_event,
            on_connect=self._handle_realtime_connect,
            on_disconnect=self._handle_realtime_disconnect,
        )
        self._realtime_task = entry.async_create_background_task(
            self._hass, self._realtime.run(), name=f"{DOMAIN} live updates"
        )

    async def sync_realtime_rooms(self) -> None:
        """Subscribe to live updates for any newly discovered devices."""
        if self._realtime is not None:
            await self._realtime.sync_rooms()

    async def _handle_realtime_connect(self) -> None:
        """Switch to the slow backup refresh and catch up on anything missed."""
        self._coordinator.update_interval = BACKUP_REFRESH_INTERVAL
        if self._realtime_connected_before:
            await self._coordinator.async_request_refresh()
        self._realtime_connected_before = True

    def _handle_realtime_disconnect(self) -> None:
        """Go back to regular polling until the push connection returns."""
        self._coordinator.update_interval = FALLBACK_POLL_INTERVAL

    def _tracker_by_imei(self, imei: object) -> Tracker | None:
        if not imei:
            return None
        for tracker in self._devices.values():
            if tracker.imei == imei:
                return tracker
        return None

    async def _handle_realtime_event(self, name: str, payload: dict[str, Any]) -> None:
        """Apply a pushed event to the matching tracker and notify entities."""
        data = payload.get("data")
        if not isinstance(data, dict):
            return
        tracker = self._tracker_by_imei(data.get("imei")) or self._devices.get(
            str(data.get("deviceUUID") or "")
        )
        if tracker is None:
            _LOGGER.debug("Live update %s for unknown imei %s", name, data.get("imei"))
            return

        changes: dict[str, bool] = {}
        if name == api.EVENT_DEVICE_INFO_UPDATE:
            changes["device"] = tracker.apply_info_update(data)
        elif name == api.EVENT_LOCATION_HISTORY_INSERT:
            changes["location"] = await self._apply_location_event(tracker, data)
        else:
            return

        if any(changes.values()):
            self._coordinator.async_set_updated_data({tracker.id: changes})

    # ---- settings -------------------------------------------------------------

    def _notify_device_changed(self, tracker: Tracker) -> None:
        self._coordinator.async_set_updated_data({tracker.id: {"device": True}})

    def _require_custom_mode(self, tracker: Tracker) -> None:
        if tracker.auto_mode:
            msg = (
                f"Auto Mode is on for {tracker.name}; set Tracking Mode to Custom "
                "to change this setting"
            )
            raise SettingLockedError(msg)

    async def request_location(self, tracker: Tracker) -> None:
        """
        Ask the tracker to report its location now.

        The answer arrives through the live connection (``location-history-insert``)
        and updates the tracker's position and sensors when it comes in.
        """
        await self._client.request_location(tracker.id)
        _LOGGER.debug("Requested a location update from %s", tracker.name)

    async def set_tracking_mode(self, tracker: Tracker, mode: str) -> None:
        """Turn Auto Mode on (``auto``) or off (``custom``)."""
        device = await self._client.update_tracking_mode(tracker.id, mode)
        tracker.apply_info_update({"tracking_mode": mode, **device})
        self._notify_device_changed(tracker)

    async def set_operating_mode(self, tracker: Tracker, mode: str) -> None:
        """Choose ``responsiveness`` or ``batteryLife``."""
        await self._client.update_operating_mode(tracker.device_id, mode)
        tracker.apply_info_update({"operatingMode": mode})
        self._notify_device_changed(tracker)

    async def set_reporting_interval(self, tracker: Tracker, seconds: int) -> None:
        """Set how often the tracker sends a scheduled location update."""
        self._require_custom_mode(tracker)
        await self._client.update_device_settings(
            tracker.device_id, scheduleReportInterval=seconds
        )
        tracker.apply_info_update({"scheduleReportInterval": seconds})
        self._notify_device_changed(tracker)

    async def set_location_source(
        self, tracker: Tracker, source: str, *, enabled: bool
    ) -> None:
        """
        Turn a location source (gps, wifi, cell) on or off.

        Same rules as the dashboard: backup location (cell) needs GPS, so turning
        cell on also turns GPS on, and turning GPS off also turns cell off.
        """
        self._require_custom_mode(tracker)
        sources = tracker.schedule_report
        if enabled:
            if source == LOCATION_SOURCE_CELL and LOCATION_SOURCE_GPS not in sources:
                sources.append(LOCATION_SOURCE_GPS)
            if source not in sources:
                sources.append(source)
        else:
            sources = [s for s in sources if s != source]
            if source == LOCATION_SOURCE_GPS:
                sources = [s for s in sources if s != LOCATION_SOURCE_CELL]
        await self._client.update_device_settings(
            tracker.device_id, scheduleReport=sources
        )
        tracker.apply_info_update({"scheduleReport": sources})
        self._notify_device_changed(tracker)

    async def _apply_location_event(
        self, tracker: Tracker, data: dict[str, Any]
    ) -> bool:
        """
        Update a tracker's location from a pushed history entry.

        If the pushed entry lacks fields the integration needs (for example the
        accuracy), the newest history entry is fetched once from the REST API.
        """
        try:
            entry = api.HistoryEntry.model_validate({"deviceUUID": tracker.id, **data})
        except ValidationError:
            _LOGGER.debug(
                "Pushed location for %s is incomplete; fetching latest entry",
                tracker.id,
            )
            page = await self._client.get_device_history_page(
                tracker.id, page=1, page_size=1
            )
            if not page.success or not page.data:
                return False
            entry = page.data[0]
        return tracker.update_location(entry)

    async def _login(self, username: str, password: str) -> None:
        try:
            user = await self._client.login(username, password)
            self._user = user
        except ClientResponseError as error:
            if error.status not in _REFUSED_LOGIN_STATUSES:
                raise
            _LOGGER.warning("Login refused for %s: %s", username, error.status)
            raise InvalidCredentialsError from error

    async def verify_credentials(self, username: str, password: str) -> None:
        """Verify that the user's credentials are valid."""
        await self._login(username, password)

    async def start(self, username: str, password: str) -> None:
        """Authenticate and fetches information required to start this integration."""
        _LOGGER.debug("Authenticating to Airbolt API as %s", username)
        await self._login(username, password)
        for discovered_device in await self._client.find_devices():
            _LOGGER.debug(
                "Found device %s: %s",
                discovered_device.device_uuid,
                discovered_device.name,
            )
            device_history = await self._client.get_device_history_page(
                discovered_device.device_uuid, page=1, page_size=1
            )
            last_position = (
                device_history.data[0]
                if device_history.success and device_history.data
                else None
            )
            known_device = Tracker(discovered_device)
            if last_position:
                known_device.update_location(last_position)
            self._devices[known_device.id] = known_device

    @property
    def client(self) -> api.AirboltClient:
        """Return the Airbolt API client instance."""
        return self._client

    @property
    def coordinator(self) -> DataUpdateCoordinator:
        """Fetches the coordinator instance used to coordinate updates."""
        return self._coordinator

    @property
    def hub_id(self) -> str:
        """Unique ID for this hub instance."""
        return self._user.id

    @property
    def name(self) -> str:
        """Friendly name for this account."""
        return f"{self._user.name} ({self._user.username})"

    @property
    def devices(self) -> dict[str, Tracker]:
        """Returns a list of known devices."""
        return self._devices


class SettingLockedError(Exception):
    """A setting can't be changed while Auto Mode manages it."""


class InvalidCredentialsError(Exception):
    """Invalid username or password."""


class MissingDataError(Exception):
    """Data required for the plugin to function is missing."""
