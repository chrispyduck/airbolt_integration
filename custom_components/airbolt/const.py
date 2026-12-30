"""Constants for airbolt integration."""

from datetime import timedelta

DOMAIN = "airbolt"

CONFIG_USERNAME = "username"
CONFIG_PASSWORD = "password"  # noqa: S105

# Live updates are pushed over a websocket; while it is connected this slow refresh
# is only a safety net (and picks up device settings such as names and subscriptions).
BACKUP_REFRESH_INTERVAL = timedelta(hours=1)
# While the websocket is down, fall back to the original polling rate.
FALLBACK_POLL_INTERVAL = timedelta(minutes=5)

# Tracker settings, as offered by the Airbolt dashboard.
TRACKING_MODE_AUTO = "auto"
TRACKING_MODE_CUSTOM = "custom"

OPERATING_MODE_RESPONSIVENESS = "responsiveness"
OPERATING_MODE_BATTERY_LIFE = "batteryLife"

LOCATION_SOURCE_GPS = "gps"
LOCATION_SOURCE_WIFI = "wifi"
LOCATION_SOURCE_CELL = "cell"

# Location update interval choices (seconds -> label), same list as the dashboard.
REPORTING_INTERVAL_OPTIONS: dict[int, str] = {
    60: "1 minute",
    120: "2 minutes",
    300: "5 minutes",
    600: "10 minutes",
    900: "15 minutes",
    1200: "20 minutes",
    1500: "25 minutes",
    1800: "30 minutes",
    3600: "1 hour",
    7200: "2 hours",
    21600: "6 hours",
    43200: "12 hours",
    86400: "Once a day",
}
