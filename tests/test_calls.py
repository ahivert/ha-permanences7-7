"""Tests for the call tracker."""

import json
from datetime import UTC, datetime, timedelta

from custom_components.permanences_7_7.api import Centre, DoctorQueue
from custom_components.permanences_7_7.calls import CallTracker

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
A = frozenset({"DOCTOR A"})


def centre(**in_consultation: str | None) -> Centre:
    """Centre whose doctors (keyed DOCTOR_A...) are in consultation with a ticket."""
    queues = tuple(
        DoctorQueue(name.replace("_", " "), ticket, ())
        for name, ticket in in_consultation.items()
    )
    return Centre("1", "Centre", 0, None, queues)


def feed(tracker: CallTracker, start: datetime, step: timedelta, count: int) -> None:
    """Observe `count` successive new tickets for DOCTOR A, one per step after start."""
    tracker.observe(centre(DOCTOR_A="S0"), start)
    for i in range(1, count + 1):
        tracker.observe(centre(DOCTOR_A=f"S{i}"), start + step * i)


def test_first_observation_is_not_a_call() -> None:
    tracker = CallTracker()
    tracker.observe(centre(DOCTOR_A="S23"), NOW)
    assert tracker.as_dict()["calls"] == []
    assert tracker.as_dict()["started_at"] == NOW.isoformat()


def test_not_started_before_observe() -> None:
    tracker = CallTracker()
    assert tracker.as_dict()["started_at"] is None
    assert tracker.minutes_per_call(A, NOW) is None


def test_change_is_a_call() -> None:
    tracker = CallTracker()
    tracker.observe(centre(DOCTOR_A="S23"), NOW)
    tracker.observe(centre(DOCTOR_A="S27"), NOW + timedelta(minutes=2))
    tracker.observe(centre(DOCTOR_A="S27"), NOW + timedelta(minutes=4))
    assert tracker.as_dict()["calls"] == [
        {
            "doctor": "DOCTOR A",
            "ticket": "S27",
            "at": (NOW + timedelta(minutes=2)).isoformat(),
        }
    ]


def test_none_is_ignored() -> None:
    tracker = CallTracker()
    tracker.observe(centre(DOCTOR_A="S23"), NOW)
    tracker.observe(centre(DOCTOR_A=None), NOW + timedelta(minutes=2))
    tracker.observe(centre(DOCTOR_A="S27"), NOW + timedelta(minutes=4))
    assert [c["ticket"] for c in tracker.as_dict()["calls"]] == ["S27"]

    other = CallTracker()
    other.observe(centre(DOCTOR_A="S23"), NOW)
    other.observe(centre(DOCTOR_A=None), NOW + timedelta(minutes=2))
    other.observe(centre(DOCTOR_A="S23"), NOW + timedelta(minutes=4))
    assert other.as_dict()["calls"] == []


def test_minutes_per_call_full_window() -> None:
    tracker = CallTracker()
    # 2 calls fall out of the window, 6 stay.
    feed(tracker, NOW - timedelta(minutes=90), timedelta(minutes=10), 8)
    tracker.observe(centre(DOCTOR_A="S8"), NOW)
    assert len(tracker.as_dict()["calls"]) == 6
    assert tracker.minutes_per_call(A, NOW) == 10.0


def test_minutes_per_call_short_window() -> None:
    tracker = CallTracker()
    feed(tracker, NOW - timedelta(minutes=20), timedelta(minutes=4), 4)
    assert tracker.minutes_per_call(A, NOW) == 5.0


def test_minutes_per_call_too_few() -> None:
    tracker = CallTracker()
    feed(tracker, NOW - timedelta(minutes=20), timedelta(minutes=4), 2)
    assert tracker.minutes_per_call(A, NOW) is None


def test_minutes_per_call_filters_doctors() -> None:
    tracker = CallTracker()
    start = NOW - timedelta(minutes=20)
    tracker.observe(centre(DOCTOR_A="S0", DOCTOR_C="S100"), start)
    for i in range(1, 5):
        at = start + timedelta(minutes=4 * i)
        tracker.observe(centre(DOCTOR_A=f"S{i}", DOCTOR_C=f"S{100 + i}"), at)
    assert tracker.minutes_per_call(A, NOW) == 5.0
    only_c = tracker.as_dict()["calls"]
    assert {c["doctor"] for c in only_c} == {"DOCTOR A", "DOCTOR C"}
    assert tracker.minutes_per_call(frozenset({"DOCTOR B"}), NOW) is None
    assert tracker.minutes_per_call(frozenset({"DOCTOR A", "DOCTOR C"}), NOW) == 2.5


def test_as_dict_is_json_serialisable() -> None:
    tracker = CallTracker()
    feed(tracker, NOW - timedelta(minutes=20), timedelta(minutes=4), 3)
    json.dumps(tracker.as_dict())


def test_reset_when_centre_empty() -> None:
    tracker = CallTracker()
    feed(tracker, NOW - timedelta(hours=10), timedelta(minutes=4), 4)
    tracker.observe(Centre("1", "Centre", 0, None, ()), NOW - timedelta(hours=9))
    assert tracker.as_dict() == {"started_at": None, "calls": []}

    # After reopening the window restarts: 3 calls in 6 minutes.
    feed(tracker, NOW - timedelta(minutes=6), timedelta(minutes=2), 3)
    assert tracker.minutes_per_call(A, NOW) == 2.0


def test_doctor_absent_then_back_is_not_a_call() -> None:
    tracker = CallTracker()
    tracker.observe(centre(DOCTOR_A="S23", DOCTOR_B="S24"), NOW)
    tracker.observe(centre(DOCTOR_B="S25"), NOW + timedelta(minutes=2))
    tracker.observe(centre(DOCTOR_A="S30", DOCTOR_B="S25"), NOW + timedelta(minutes=4))
    assert [(c["doctor"], c["ticket"]) for c in tracker.as_dict()["calls"]] == [
        ("DOCTOR B", "S25")
    ]
