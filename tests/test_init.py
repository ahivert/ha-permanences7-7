"""Tests for setting up and unloading the entry."""

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.permanences_7_7.api import BASE_URL
from custom_components.permanences_7_7.const import DOMAIN, MANUFACTURER

from .conftest import load_fixture

CENTRE_URL = f"{BASE_URL}/centres/31"


async def test_setup_and_unload(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    aioclient_mock.get(CENTRE_URL, json=load_fixture("centre_31.json"))

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_setup_retry_on_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    aioclient_mock.get(CENTRE_URL, status=500)

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_device_and_unique_ids(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    aioclient_mock.get(CENTRE_URL, json=load_fixture("centre_31.json"))
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, "31"), entry.entry_id
    )
    assert device is not None
    assert device.entry_type is dr.DeviceEntryType.SERVICE
    assert device.manufacturer == MANUFACTURER
    assert device.configuration_url == "https://permanences7-7.fr/centres/31"

    entities = er.async_entries_for_config_entry(entity_registry, entry.entry_id)
    assert {e.unique_id for e in entities} == {
        f"31_{key}"
        for key in (
            "waiting",
            "doctors",
            "in_consultation",
            "site_estimated_time",
            "ticket_status",
            "people_ahead",
            "estimated_call_time",
            "my_ticket",
        )
    }
    assert {e.device_id for e in entities} == {device.id}
