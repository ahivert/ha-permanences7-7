"""The "My ticket" text entity."""

from __future__ import annotations

import re

from homeassistant.components.text import TextEntity, TextMode
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .coordinator import PermanencesConfigEntry, PermanencesCoordinator
from .entity import PermanencesEntity
from .ticket import TICKET_PATTERN, normalize_ticket

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PermanencesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the ticket entity for this centre."""
    async_add_entities([MyTicketText(entry.runtime_data)])


class MyTicketText(PermanencesEntity, TextEntity, RestoreEntity):
    """The paper ticket number the user is waiting with."""

    _attr_pattern = TICKET_PATTERN
    _attr_native_max = 12
    _attr_mode = TextMode.TEXT

    def __init__(self, coordinator: PermanencesCoordinator) -> None:
        super().__init__(coordinator, "my_ticket")

    @property
    def available(self) -> bool:
        """The ticket is local state: it stays usable while the API is down."""
        return True

    @property
    def native_value(self) -> str:
        return self.coordinator.ticket

    async def async_set_value(self, value: str) -> None:
        self.coordinator.set_ticket(value)

    async def async_added_to_hass(self) -> None:
        """Restore the ticket typed before a restart."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if (
            last is not None
            and last.state not in (STATE_UNKNOWN, STATE_UNAVAILABLE)
            and re.fullmatch(TICKET_PATTERN, last.state)
        ):
            self.coordinator.set_ticket(normalize_ticket(last.state))
