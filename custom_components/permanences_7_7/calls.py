"""Observed doctor calls, used to derive the minutes per call.

Home Assistant is not imported here. Times are timezone-aware datetimes given
by the caller.
"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta
from typing import Any

from .api import Centre

WINDOW = timedelta(minutes=60)
MIN_CALLS = 3


class CallTracker:
    """Records each time a doctor calls a new ticket."""

    def __init__(self) -> None:
        self._started_at: datetime | None = None
        self._last_ticket: dict[str, str] = {}
        self._calls: deque[tuple[datetime, str, str]] = deque()

    def observe(self, centre: Centre, now: datetime) -> None:
        """Record the calls seen in this snapshot of the centre."""
        if not centre.queues:
            # Closed centre: what was recorded belongs to the previous session.
            self._started_at = None
            self._last_ticket.clear()
            self._calls.clear()
            return
        if self._started_at is None:
            self._started_at = now
        present = {queue.doctor for queue in centre.queues}
        for doctor in set(self._last_ticket) - present:
            del self._last_ticket[doctor]
        for queue in centre.queues:
            ticket = queue.in_consultation
            if ticket is None:
                continue
            previous = self._last_ticket.get(queue.doctor)
            if previous is not None and previous != ticket:
                self._calls.append((now, queue.doctor, ticket))
            self._last_ticket[queue.doctor] = ticket
        while self._calls and now - self._calls[0][0] > WINDOW:
            self._calls.popleft()

    def minutes_per_call(self, doctors: frozenset[str], now: datetime) -> float | None:
        """Minutes per call over the window for these doctors, None if unknown."""
        if self._started_at is None:
            return None
        calls = sum(
            1
            for at, doctor, _ in self._calls
            if doctor in doctors and now - at <= WINDOW
        )
        if calls < MIN_CALLS:
            return None
        window = min(WINDOW.total_seconds(), (now - self._started_at).total_seconds())
        return window / 60 / calls

    def as_dict(self) -> dict[str, Any]:
        """JSON-serialisable state, for diagnostics."""
        return {
            "started_at": self._started_at.isoformat() if self._started_at else None,
            "calls": [
                {"doctor": doctor, "ticket": ticket, "at": at.isoformat()}
                for at, doctor, ticket in self._calls
            ],
        }
