"""Tests for the config entry diagnostics."""

import dataclasses
import json

from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.permanences_7_7.api import BASE_URL

from .conftest import load_fixture

CENTRE_URL = f"{BASE_URL}/centres/31"


async def test_diagnostics(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
) -> None:
    aioclient_mock.get(CENTRE_URL, json=load_fixture("centre_31.json"))
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    coordinator.set_ticket("S45")

    result = await get_diagnostics_for_config_entry(hass, hass_client, entry)

    assert set(result) == {
        "centre",
        "calls",
        "ticket",
        "position",
        "minutes_per_call",
    }
    assert result["centre"]["id"] == "31"
    assert result["calls"] == coordinator.calls.as_dict()
    assert result["ticket"] == "S45"
    assert result["position"]["status"] == "waiting"
    assert result["position"]["doctors"] == ["DOCTOR A", "DOCTOR B", "DOCTOR C"]
    assert result["minutes_per_call"] is None
    json.dumps(result)


async def test_diagnostics_centre_matches_data(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
) -> None:
    aioclient_mock.get(CENTRE_URL, json=load_fixture("centre_31.json"))
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await get_diagnostics_for_config_entry(hass, hass_client, entry)

    expected = json.loads(json.dumps(dataclasses.asdict(entry.runtime_data.data)))
    assert result["centre"] == expected
    assert result["ticket"] == ""
    assert result["position"]["status"] == "none"
