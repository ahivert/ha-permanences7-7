"""Sensors for a centre."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.util import dt as dt_util

from .coordinator import PermanencesConfigEntry, PermanencesCoordinator
from .entity import PermanencesEntity
from .ticket import TicketStatus, parse_site_estimate

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class PermanencesSensorDescription(SensorEntityDescription):
    """A sensor whose value is computed from the coordinator."""

    value_fn: Callable[[PermanencesCoordinator], StateType | datetime]


def _in_consultation(coordinator: PermanencesCoordinator) -> str | None:
    tickets = [
        q.in_consultation
        for q in coordinator.data.queues
        if q.in_consultation is not None
    ]
    return ", ".join(tickets) or None


SENSORS: tuple[PermanencesSensorDescription, ...] = (
    PermanencesSensorDescription(
        key="waiting",
        translation_key="waiting",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: c.data.waiting_count,
    ),
    PermanencesSensorDescription(
        key="doctors",
        translation_key="doctors",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: len(c.data.queues),
    ),
    PermanencesSensorDescription(
        key="in_consultation",
        translation_key="in_consultation",
        value_fn=_in_consultation,
    ),
    PermanencesSensorDescription(
        key="site_estimated_time",
        translation_key="site_estimated_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_registry_enabled_default=False,
        value_fn=lambda c: parse_site_estimate(c.data.site_estimate, dt_util.utcnow()),
    ),
    PermanencesSensorDescription(
        key="ticket_status",
        translation_key="ticket_status",
        device_class=SensorDeviceClass.ENUM,
        options=[status.value for status in TicketStatus],
        value_fn=lambda c: c.position.status.value,
    ),
    PermanencesSensorDescription(
        key="people_ahead",
        translation_key="people_ahead",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: c.position.people_ahead,
    ),
    PermanencesSensorDescription(
        key="estimated_call_time",
        translation_key="estimated_call_time",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda c: c.estimated_call_time,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PermanencesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors for this centre."""
    coordinator = entry.runtime_data
    async_add_entities(PermanencesSensor(coordinator, d) for d in SENSORS)


class PermanencesSensor(PermanencesEntity, SensorEntity):
    """A sensor described by a PermanencesSensorDescription."""

    entity_description: PermanencesSensorDescription

    def __init__(
        self,
        coordinator: PermanencesCoordinator,
        description: PermanencesSensorDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> StateType | datetime:
        return self.entity_description.value_fn(self.coordinator)
