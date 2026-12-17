"""Tests for the ticket logic."""

import re
from datetime import datetime, timedelta

import pytest

from custom_components.permanences_7_7.api import Centre, DoctorQueue
from custom_components.permanences_7_7.ticket import (
    PARIS,
    TICKET_PATTERN,
    TicketPosition,
    TicketStatus,
    estimate_call_time,
    locate_ticket,
    normalize_ticket,
    parse_site_estimate,
    should_clear,
    ticket_matches,
)

from .conftest import centre_from_fixture

ABC = frozenset({"DOCTOR A", "DOCTOR B", "DOCTOR C"})


def make_centre(*queues: DoctorQueue) -> Centre:
    return Centre(id="1", name="X", waiting_count=0, site_estimate=None, queues=queues)


def test_normalize_ticket() -> None:
    assert normalize_ticket(" s 45 ") == "S45"
    assert normalize_ticket("45") == "45"
    assert normalize_ticket("") == ""


@pytest.mark.parametrize("value", ["s45", " S 45 ", "45", "", "SLM19"])
def test_pattern_accepts(value: str) -> None:
    assert re.fullmatch(TICKET_PATTERN, value)


@pytest.mark.parametrize("value", ["S45X", "ABCDE1", "12345"])
def test_pattern_rejects(value: str) -> None:
    assert not re.fullmatch(TICKET_PATTERN, value)


@pytest.mark.parametrize(
    ("candidate", "ticket", "expected"),
    [
        ("S45", "S45", True),
        ("S45", "45", True),
        ("S045", "45", True),
        ("S45", "S4", False),
        ("S45", "SLM45", False),
        ("SLM45", "S45", False),
    ],
)
def test_ticket_matches(candidate: str, ticket: str, expected: bool) -> None:
    assert ticket_matches(candidate, ticket) is expected


def test_locate_waiting_shared_queue() -> None:
    pos = locate_ticket(centre_from_fixture("centre_31.json"), "S30")
    assert pos.status is TicketStatus.WAITING
    assert pos.people_ahead == 3
    assert pos.doctors == ABC


def test_locate_doctor_specific() -> None:
    pos = locate_ticket(centre_from_fixture("centre_1.json"), "GF16")
    assert pos.status is TicketStatus.WAITING
    assert pos.doctors == {"DOCTOR B"}
    assert pos.people_ahead == 6


def test_locate_takes_min_over_doctors() -> None:
    centre = make_centre(
        DoctorQueue("A", None, ("S1", "S2", "S3", "S4", "S50")),
        DoctorQueue("B", None, ("S1", "S2", "S50")),
    )
    pos = locate_ticket(centre, "S50")
    assert pos.people_ahead == 2
    assert pos.doctors == {"A", "B"}


def test_locate_in_consultation() -> None:
    pos = locate_ticket(centre_from_fixture("centre_31.json"), "S24")
    assert pos == TicketPosition(
        TicketStatus.IN_CONSULTATION, 0, frozenset({"DOCTOR B"})
    )


def test_locate_not_found_and_none() -> None:
    centre = centre_from_fixture("centre_31.json")
    assert locate_ticket(centre, "Z99") == TicketPosition(
        TicketStatus.NOT_FOUND, None, frozenset()
    )
    assert locate_ticket(centre, "") == TicketPosition(
        TicketStatus.NONE, None, frozenset()
    )


def test_locate_digits_ambiguous_picks_fewest_ahead() -> None:
    pos = locate_ticket(centre_from_fixture("centre_1.json"), "19")
    assert pos.status is TicketStatus.WAITING
    assert pos.people_ahead == 1


def test_position_uses_list_order_after_wrap() -> None:
    pos = locate_ticket(centre_from_fixture("centre_45.json"), "S1")
    assert pos.status is TicketStatus.WAITING
    assert pos.people_ahead == 17


def test_should_clear() -> None:
    centre = centre_from_fixture("centre_31.json")
    gone = TicketPosition(TicketStatus.NOT_FOUND, None, frozenset())
    waiting = TicketPosition(TicketStatus.WAITING, 3, ABC)
    assert should_clear(ABC, centre, gone)
    assert should_clear(frozenset({"DOCTOR A"}), centre, gone)
    assert not should_clear(None, centre, gone)
    assert not should_clear(ABC, make_centre(), gone)
    assert not should_clear(ABC, centre, waiting)
    assert not should_clear(frozenset({"DOCTOR Z"}), centre, gone)


def test_estimate_call_time() -> None:
    now = datetime(2026, 12, 16, 16, 0, tzinfo=PARIS)
    waiting = TicketPosition(TicketStatus.WAITING, 3, ABC)
    assert estimate_call_time(waiting, 5.0, now) == now + timedelta(minutes=20)
    assert estimate_call_time(waiting, None, now) is None
    consult = TicketPosition(TicketStatus.IN_CONSULTATION, 0, frozenset({"A"}))
    assert estimate_call_time(consult, 5.0, now) is None
    missing = TicketPosition(TicketStatus.NOT_FOUND, None, frozenset())
    assert estimate_call_time(missing, 5.0, now) is None


def test_parse_site_estimate() -> None:
    now = datetime(2026, 12, 16, 16, 0, tzinfo=PARIS)
    assert parse_site_estimate("19h36", now) == datetime(
        2026, 12, 16, 19, 36, tzinfo=PARIS
    )
    assert parse_site_estimate("N/A", now) is None
    assert parse_site_estimate(None, now) is None
    assert parse_site_estimate("garbage", now) is None
