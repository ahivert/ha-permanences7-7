"""Coordinator polling one centre."""

from __future__ import annotations

import logging
from datetime import datetime

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import Centre, PermanencesClient, PermanencesError
from .calls import CallTracker
from .const import CONF_CENTRE_ID, DOMAIN, UPDATE_INTERVAL
from .ticket import (
    TicketPosition,
    TicketStatus,
    estimate_call_time,
    locate_ticket,
    normalize_ticket,
    should_clear,
)

_LOGGER = logging.getLogger(__name__)

type PermanencesConfigEntry = ConfigEntry[PermanencesCoordinator]


class PermanencesCoordinator(DataUpdateCoordinator[Centre]):
    """Fetch the centre every few minutes and record the doctors' calls."""

    config_entry: PermanencesConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: PermanencesConfigEntry,
        client: PermanencesClient,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client
        self.centre_id: str = entry.data[CONF_CENTRE_ID]
        self.calls = CallTracker()
        self.ticket = ""
        self._seen_doctors: frozenset[str] | None = None

    def set_ticket(self, value: str) -> None:
        """Track a new ticket ("" to stop) and refresh the entities."""
        self.ticket = normalize_ticket(value)
        self._seen_doctors = None
        if self.data is not None:
            self._remember_if_seen(locate_ticket(self.data, self.ticket))
        self.async_update_listeners()

    @property
    def position(self) -> TicketPosition:
        """Where the ticket stands in the last fetched centre."""
        if self.data is None:
            return TicketPosition(TicketStatus.NONE, None, frozenset())
        return locate_ticket(self.data, self.ticket)

    @property
    def estimated_call_time(self) -> datetime | None:
        """When the ticket should be called, if enough calls were observed."""
        now = dt_util.utcnow()
        position = self.position
        return estimate_call_time(
            position, self.calls.minutes_per_call(position.doctors, now), now
        )

    async def _async_update_data(self) -> Centre:
        try:
            centre = await self.client.get_centre(self.centre_id)
        except PermanencesError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="update_failed"
            ) from err
        self.calls.observe(centre, dt_util.utcnow())
        self._track_ticket(centre)
        return centre

    def _track_ticket(self, centre: Centre) -> None:
        """Forget a ticket that was called and left, remember where it is seen.

        Only reached after a successful fetch, so an API failure never clears it.
        """
        position = locate_ticket(centre, self.ticket)
        if should_clear(self._seen_doctors, centre, position):
            self.ticket = ""
            self._seen_doctors = None
        else:
            self._remember_if_seen(position)

    def _remember_if_seen(self, position: TicketPosition) -> None:
        """Note the doctors whose queue holds the ticket right now."""
        if position.status in (TicketStatus.WAITING, TicketStatus.IN_CONSULTATION):
            self._seen_doctors = position.doctors
