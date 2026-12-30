"""Datatypes used in Airbolt API responses."""

from datetime import datetime  # noqa: TC003
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, Field, TypeAdapter

UpdateType = Literal["Motion", "SOS", "Schedule", "Location", "CMD", "Modem info"]


class UserInfo(BaseModel, extra="allow"):
    """Information about a user."""

    id: str = Field(alias="_id")
    username: str
    time_created: datetime = Field(alias="timeCreated")
    name: str
    email: str
    roles: list[str]
    failed_login_attempts: int = Field(alias="failedLoginAttempts")
    two_factor_enabled: bool = Field(alias="twoFactorEnabled")
    profile_picture: str = Field(alias="profilePicture")
    blocked_until: str | None = Field(alias="blockedUntil")
    country: str
    currency: str
    timezone: str
    deleted: bool
    cell_scan_limit: int = Field(alias="cellScanLimit")
    is_shared_account_accepted: bool = Field(alias="isSharedAccountAccepted")


class SessionInfo(BaseModel):
    """Information about the current API session."""

    id: str = Field(alias="_id")
    user_id: str = Field(alias="userId")
    key: str
    time: datetime
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")
    v: int = Field(alias="__v")


class LoginResult(UserInfo):
    """The result of a login call."""

    session: SessionInfo
    auth_header: str = Field(alias="authHeader")


class TemperatureConfiguration(BaseModel):
    """Configuration of a tracker's temperature reporting and alerting."""

    enable: bool
    send_location: bool = Field(alias="sendLocation")
    realert_duration: int = Field(alias="reAlertDuration")
    condition: Literal["lessOrEqual"]
    level: int
    unit: Literal["f", "c"]


class AccelerometerConfiguration(BaseModel):
    """Configuration of a tracker's accelerometer reporting and alerting."""

    enable: bool
    ultra_power_mode: bool = Field(alias="ultraPowerMode")
    send_location: bool = Field(alias="sendLocation")
    sensitivity: int
    """Sensitivity value from 1-10, where 1 is the most sensitive and 10 is the least"""
    duration: int


class WaterAlarmConfiguration(BaseModel):
    """Configuration of a tracker's water alarm reporting and alerting."""

    enable: bool
    send_location: bool = Field(alias="sendLocation")
    realert_duration: int = Field(alias="reAlertDuration")


class ESIM(BaseModel):
    """Read-only information about the tracker's eSIM."""

    id: str = Field(alias="_id")
    iccid: str
    eid: str
    status: str
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")


class DeviceSubscription(BaseModel):
    """Subscription information for a tracker."""

    status: str
    start_time: datetime | None = Field(alias="subscriptionStartTime", default=None)
    end_time: datetime | None = Field(alias="subscriptionEndTime", default=None)


class FoundDevice(BaseModel):
    """A device reported by the API."""

    accelerometer: AccelerometerConfiguration
    alarm: bool
    alert_level: int = Field(alias="alertLevel")
    color: str | None
    deleted: bool
    device_type: Literal["shield_gps"] = Field(alias="deviceType")
    id: str = Field(alias="_id")
    last_history_time: datetime = Field(alias="lastHistoryTime")
    latitude: float  # unused?
    longitude: float  # unused?
    mark_as_lost: int = Field(alias="markAsLost")
    modem_state: int
    modem_temperature_f: int
    modem_voltage: int
    operating_mode: Literal["batteryLife", "responsiveness"] = Field(
        alias="operatingMode"
    )
    schedule_report: list[Literal["gps", "temp", "cell", "wifi"]] = Field(
        alias="scheduleReport"
    )
    schedule_report_interval: int = Field(alias="scheduleReportInterval")
    temperature: TemperatureConfiguration
    tone: int
    tsa_accessible: bool = Field(alias="tsaAccessible")
    water_alarm: WaterAlarmConfiguration = Field(alias="waterAlarm")

    location_report_mode: str = Field(
        alias="locationReportMode"
    )  # should be enum? found 'once'
    led_flash: bool = Field(alias="ledFlash")
    push_notification: bool = Field(alias="pushNotification")
    email_alerts: bool = Field(alias="emailAlerts")
    location_update_notification: bool = Field(alias="locationUpdateNotification")
    sos_alert_notification: bool = Field(alias="sosAlertNotification")

    notification_emails: list[str] = Field(alias="notificationEmails")
    emergency_mode: bool = Field(alias="emergencyMode")
    proximity: str  # found: 'medium'
    device_uuid: str = Field(alias="deviceUUID")
    device_picture: str = Field(alias="devicePicture")
    name: str
    time_created: datetime = Field(alias="timeCreated")
    last_seen_time: datetime = Field(alias="lastSeenTime")
    last_report_type: UpdateType | None = Field(alias="lastReportType", default=None)
    esim: ESIM
    imei: str
    iccid: str
    psm_active_time: int | None = None
    """Power Save Mode active time in seconds(?)"""
    psm_tau: int | None = None
    """Power Save Mode Tracking Area Update"""
    edrx_ptw: int | None = None
    """eDRX (extended discontinuous reception) Paging Time Window"""
    edrx_value: int | None = None
    """eDRX offline time multiplier?"""
    # unused fields from API response
    is_trial_availed: bool = Field(alias="isTrialAvailed")
    listen_to_lock: bool = Field(alias="listenToLock")
    subscription_remind_on: datetime | None = Field(alias="subscriptionRemindOn")
    user_id: str = Field(alias="userId")
    passcode: str
    marked_by_username: str = Field(alias="markedByUsername")
    marked_by_email: str = Field(alias="markedByEmail")
    master_key: str = Field(alias="masterKey")
    out_of_range_timeout: int | None = Field(alias="outOfRangeTimeout")
    subscription_remind_count: int | None = Field(alias="subscriptionRemindCount")
    cell_requests_count: int | None = Field(alias="cellRequestsCount", default=None)
    cell_requests_reset_on: datetime | None = Field(
        alias="cellRequestsResetOn", default=None
    )
    continuous_report_reset: datetime | None = Field(
        alias="continuousReportReset", default=None
    )
    privilege: int
    shared_user_count: int = Field(alias="sharedUserCount")
    subscription: DeviceSubscription
    cell_scan_limit: int = Field(alias="cellScanLimit")
    tracking_mode: str | None = None
    """``auto`` (Airbolt manages tracking settings) or ``custom``."""


class PaginationInfo(BaseModel):
    """Pagination information for paged API responses."""

    total: int
    total_pages: int = Field(alias="totalPages")
    next: int
    has_next: bool = Field(alias="hasNext")
    prev: int
    has_prev: bool = Field(alias="hasPrev")
    per_page: int = Field(alias="perPage")
    current: int


T = TypeVar("T")


class PaginatedData(BaseModel, Generic[T]):  # noqa: UP046
    """A generic wrapper for paginated API responses."""

    data: list[T]
    pagination: PaginationInfo


FOUND_DEVICE_LIST_ADAPTER = TypeAdapter(PaginatedData[FoundDevice])


class HistoryEntry(BaseModel):
    """A data point representing a single update from a GPS tracker."""

    id: str = Field(alias="_id")
    device_uuid: str = Field(alias="deviceUUID")
    modem_voltage: int | None
    modem_temperature: int | None
    type: Literal["gps", "mcell", "scell"]
    time_created: datetime = Field(alias="timeCreated")
    latitude: float
    longitude: float
    accuracy: float
    location_changed: bool = Field(alias="locationChanged")
    duration: int
    alert_type: UpdateType = Field(alias="alertType")
    address: str
    last_seen_on: datetime = Field(alias="lastSeenOn")


class Pagination(BaseModel):
    """Pagination information for paged endpoints."""

    total: int
    """Total number of records"""

    total_pages: int = Field(alias="totalPages")
    """Total number of pages"""

    next: int
    """Next page number"""
    has_next: bool = Field(alias="hasNext")
    """Whether there's a next page"""

    prev: int
    """Previous page number"""
    has_prev: bool = Field(alias="hasPrev")
    """Whether there's a previous page"""

    per_page: int = Field(alias="perPage")
    """Page size"""

    current: int
    """Current page number"""


class DeviceHistoryPage(BaseModel):
    """A single page of the request history endpoint."""

    success: bool
    data: list[HistoryEntry]
    pagination: Pagination
