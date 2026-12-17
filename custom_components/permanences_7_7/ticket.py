"""Ticket logic: where the user's ticket stands in a centre's queues."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from .api import Centre

PARIS = ZoneInfo("Europe/Paris")
TICKET_PATTERN = r"^\s*(?:[A-Za-z]{1,4}\s*[0-9]{1,4}|[0-9]{1,4})?\s*$"

_SITE_ESTIMATE = re.compile(r"(\d{1,2})h(\d{2})")


class TicketStatus(StrEnum):
    """Where the typed ticket stands."""

    NONE = "none"
    WAITING = "waiting"
    IN_CONSULTATION = "in_consultation"
    NOT_FOUND = "not_found"


@dataclass(frozen=True, slots=True)
class TicketPosition:
    """Status of the ticket, people ahead and the doctors whose queue holds it."""

    status: TicketStatus
    people_ahead: int | None
    doctors: frozenset[str]


def normalize_ticket(raw: str) -> str:
    """Remove all whitespace and uppercase."""
    return "".join(raw.split()).upper()


def ticket_matches(candidate: str, ticket: str) -> bool:
    """Match an API ticket against the typed one, like the site does.

    A digits-only input matches any ticket with the same number (leading zeros
    ignored); an input with letters must match exactly.
    """
    if ticket.isdigit():
        digits = "".join(c for c in candidate if c.isdigit())
        return digits != "" and int(digits) == int(ticket)
    return candidate == ticket


def locate_ticket(centre: Centre, ticket: str) -> TicketPosition:
    """Find the ticket in the centre's queues (position comes from list order)."""
    if not ticket:
        return TicketPosition(TicketStatus.NONE, None, frozenset())

    consulting = frozenset(
        q.doctor
        for q in centre.queues
        if q.in_consultation and ticket_matches(q.in_consultation, ticket)
    )
    if consulting:
        return TicketPosition(TicketStatus.IN_CONSULTATION, 0, consulting)

    # candidate -> smallest index over the doctors listing it
    best: dict[str, int] = {}
    for q in centre.queues:
        for index, candidate in enumerate(q.waiting):
            if ticket_matches(candidate, ticket):
                best[candidate] = min(index, best.get(candidate, index))
    if not best:
        return TicketPosition(TicketStatus.NOT_FOUND, None, frozenset())

    # Several distinct candidates (e.g. S19, SLM19): keep the fewest ahead.
    candidate = min(best, key=lambda c: best[c])
    doctors = frozenset(q.doctor for q in centre.queues if candidate in q.waiting)
    return TicketPosition(TicketStatus.WAITING, best[candidate], doctors)


def should_clear(
    seen_doctors: frozenset[str] | None, centre: Centre, position: TicketPosition
) -> bool:
    """Whether a seen ticket is gone while all its doctors are still listed."""
    return (
        seen_doctors is not None
        and bool(centre.queues)
        and position.status is TicketStatus.NOT_FOUND
        and seen_doctors <= {q.doctor for q in centre.queues}
    )


def estimate_call_time(
    position: TicketPosition, minutes_per_call: float | None, now: datetime
) -> datetime | None:
    """`(people_ahead + 1) x minutes_per_call` from now, if waiting and known."""
    if (
        position.status is not TicketStatus.WAITING
        or position.people_ahead is None
        or minutes_per_call is None
    ):
        return None
    return now + timedelta(minutes=(position.people_ahead + 1) * minutes_per_call)


def parse_site_estimate(value: str | None, now: datetime) -> datetime | None:
    """Turn the site's `19h36` into today's datetime in Paris time."""
    if value is None or not (match := _SITE_ESTIMATE.fullmatch(value.strip())):
        return None
    hour, minute = int(match[1]), int(match[2])
    if hour > 23 or minute > 59:
        return None
    return now.astimezone(PARIS).replace(
        hour=hour, minute=minute, second=0, microsecond=0
    )
