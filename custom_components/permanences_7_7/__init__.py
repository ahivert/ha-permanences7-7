"""Centres Médicaux 7/7 (unofficial) integration."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import PermanencesClient
from .coordinator import PermanencesConfigEntry, PermanencesCoordinator

PLATFORMS = [Platform.SENSOR, Platform.TEXT]


async def async_setup_entry(hass: HomeAssistant, entry: PermanencesConfigEntry) -> bool:
    """Set up a centre from a config entry."""
    client = PermanencesClient(async_get_clientsession(hass))
    coordinator = PermanencesCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: PermanencesConfigEntry
) -> bool:
    """Unload a centre."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
