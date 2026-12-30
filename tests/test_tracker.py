"""Tracker state: API documents, history entries and pushed updates."""

import pytest

from custom_components.airbolt.airbolt_api import FoundDevice, HistoryEntry
from custom_components.airbolt.hub import MissingDataError, Tracker

from .conftest import device_payload, history_payload


def make_tracker(**overrides: object) -> Tracker:
    """Build a tracker from an API document."""
    return Tracker(FoundDevice.model_validate(device_payload(**overrides)))


def entry(**overrides: object) -> HistoryEntry:
    """Build a history entry."""
    return HistoryEntry.model_validate(history_payload(**overrides))


def test_location_requires_a_report() -> None:
    """A tracker that never reported has no location."""
    with pytest.raises(MissingDataError):
        _ = make_tracker().latitude


def test_update_location_applies_new_reports_only() -> None:
    """The same report is not applied twice."""
    tracker = make_tracker()
    assert tracker.update_location(entry())
    assert not tracker.update_location(entry())
    assert (tracker.latitude, tracker.longitude, tracker.accuracy) == (40.0, -75.0, 12)
    assert tracker.modem_temperature == 72  # noqa: PLR2004


def test_zero_accuracy_is_treated_as_unknown() -> None:
    """An accuracy of zero becomes a very coarse one."""
    tracker = make_tracker()
    tracker.update_location(entry(accuracy=0))
    assert tracker.accuracy == 10000  # noqa: PLR2004


def test_update_device_reports_changes() -> None:
    """Only a different document counts as a change."""
    tracker = make_tracker()
    same = FoundDevice.model_validate(device_payload())
    renamed = FoundDevice.model_validate(device_payload(name="Suitcase"))
    assert not tracker.update_device(same)
    assert tracker.update_device(renamed)
    assert tracker.name == "Suitcase"


def test_missing_tracking_mode_means_custom() -> None:
    """Older documents have no tracking mode."""
    assert make_tracker(tracking_mode=None).tracking_mode == "custom"


def test_apply_info_update() -> None:
    """Pushed settings are applied once."""
    tracker = make_tracker()
    update = {
        "modem_voltage": 3900,
        "operatingMode": "responsiveness",
        "scheduleReport": ["gps"],
        "tracking_mode": "auto",
        "name": "Suitcase",
    }
    assert tracker.apply_info_update(update)
    assert not tracker.apply_info_update(update)
    assert tracker.modem_voltage == 3900  # noqa: PLR2004
    assert tracker.operating_mode == "responsiveness"
    assert tracker.schedule_report == ["gps"]
    assert tracker.auto_mode
    assert tracker.name == "Suitcase"


@pytest.mark.parametrize(
    "update",
    [
        {},
        {"lastSeenTime": "not a date"},
        {"accelerometer": {"enable": "?"}},
        {"name": ""},
        {"modem_voltage": None},
    ],
)
def test_apply_info_update_ignores_unusable_data(update: dict) -> None:
    """Bad or empty fields leave the tracker unchanged."""
    tracker = make_tracker()
    assert not tracker.apply_info_update(update)
    assert tracker.name == "Backpack"


def test_subscription_status() -> None:
    """A future end date is shown; a past one falls back to the status."""
    future = make_tracker(
        subscription={"status": "active", "subscriptionEndTime": "2999-01-01T00:00:00Z"}
    )
    past = make_tracker(
        subscription={
            "status": "expired",
            "subscriptionEndTime": "2000-01-01T00:00:00Z",
        }
    )
    assert future.subscription_status == "Active until 2999-01-01"
    assert past.subscription_status == "expired"
