"""Airbolt API client."""

from .classes import (
    AccelerometerConfiguration,
    DeviceHistoryPage,
    FoundDevice,
    HistoryEntry,
    LoginResult,
    Pagination,
    SessionInfo,
    TemperatureConfiguration,
    UserInfo,
    WaterAlarmConfiguration,
)
from .client import AirboltClient
from .realtime import (
    EVENT_DEVICE_INFO_UPDATE,
    EVENT_LOCATION_HISTORY_INSERT,
    AirboltRealtime,
)

__all__ = [
    "EVENT_DEVICE_INFO_UPDATE",
    "EVENT_LOCATION_HISTORY_INSERT",
    "AccelerometerConfiguration",
    "AirboltClient",
    "AirboltRealtime",
    "DeviceHistoryPage",
    "FoundDevice",
    "HistoryEntry",
    "LoginResult",
    "Pagination",
    "SessionInfo",
    "TemperatureConfiguration",
    "UserInfo",
    "WaterAlarmConfiguration",
]
