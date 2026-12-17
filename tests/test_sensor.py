"""Tests for the centre sensors."""

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.permanences_7_7.api import BASE_URL
from custom_components.permanences_7_7.const import (
    UPDATE_INTERVAL,
)

from .conftest import load_fixture, script_responses

CENTRE_URL = f"{BASE_URL}/centres/31"
PREFIX = "sensor.centre_medical_chantepie_"


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


def state_of(hass: HomeAssistant, key: str) -> str:
    state = hass.states.get(f"{PREFIX}{key}")
    assert state is not None
    return state.state


async def test_centre_sensors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    aioclient_mock.get(CENTRE_URL, json=load_fixture("centre_31.json"))
    await setup(hass, entry)

    assert state_of(hass, "patients_waiting") == "27"
    assert state_of(hass, "doctors") == "3"
    assert state_of(hass, "in_consultation") == "S23, S24, S26"

    reg = entity_registry.async_get(f"{PREFIX}site_estimated_time")
    assert reg is not None
    assert reg.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert hass.states.get(f"{PREFIX}site_estimated_time") is None


async def test_site_estimated_time_when_enabled(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to("2026-12-16 15:00:00+00:00")  # 16:00 in Paris
    payload = load_fixture("centre_31.json")
    payload["data"]["tempsAttenteEstime"] = "19h36"
    aioclient_mock.get(CENTRE_URL, json=payload)
    await setup(hass, entry)

    entity_id = f"{PREFIX}site_estimated_time"
    entity_registry.async_update_entity(entity_id, disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    assert state_of(hass, "site_estimated_time") == "2026-12-16T18:36:00+00:00"


async def test_entities_unavailable_on_failed_update(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    ok = (200, load_fixture("centre_31.json"))
    script_responses(aioclient_mock, "GET", CENTRE_URL, ok, (500, None), ok)
    await setup(hass, entry)
    assert state_of(hass, "patients_waiting") == "27"

    freezer.tick(UPDATE_INTERVAL + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert state_of(hass, "patients_waiting") == STATE_UNAVAILABLE

    freezer.tick(UPDATE_INTERVAL + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert state_of(hass, "patients_waiting") == "27"


async def test_closed_centre(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    aioclient_mock.get(CENTRE_URL, json=load_fixture("centre_closed.json"))
    await setup(hass, entry)

    assert state_of(hass, "patients_waiting") == "0"
    assert state_of(hass, "doctors") == "0"
    assert state_of(hass, "in_consultation") == STATE_UNKNOWN
