"""Diagnostics for a centre."""

from __future__ import annotations

import dataclasses
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .coordinator import PermanencesConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: PermanencesConfigEntry
) -> dict[str, Any]:
    """Return the last centre payload, recorded calls and ticket state."""
    coordinator = entry.runtime_data
    position = coordinator.position
    return {
        "centre": dataclasses.asdict(coordinator.data),
        "calls": coordinator.calls.as_dict(),
        "ticket": coordinator.ticket,
        "position": {
            **dataclasses.asdict(position),
            "status": position.status.value,
            "doctors": sorted(position.doctors),
        },
        "minutes_per_call": coordinator.calls.minutes_per_call(
            position.doctors, dt_util.utcnow()
        ),
    }
