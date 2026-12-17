"""Tests for the config flow."""

from unittest.mock import AsyncMock

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.permanences_7_7.api import BASE_URL
from custom_components.permanences_7_7.const import CONF_CENTRE_ID, DOMAIN

from .conftest import load_fixture, script_responses

CENTRES_URL = f"{BASE_URL}/centres"
CENTRE_URL = f"{BASE_URL}/centres/31"

pytestmark = pytest.mark.usefixtures("mock_setup_entry")


async def start(hass: HomeAssistant):  # noqa: ANN201
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )


async def test_happy_path(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_setup_entry: AsyncMock,
) -> None:
    aioclient_mock.get(CENTRES_URL, json=load_fixture("centres.json"))
    aioclient_mock.get(CENTRE_URL, json=load_fixture("centre_31.json"))

    result = await start(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    options = result["data_schema"].schema[CONF_CENTRE_ID].config["options"]
    assert {"value": "31", "label": "Chantepie (35135 Chantepie)"} in options

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CENTRE_ID: "31"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Centre médical Chantepie"
    assert result["data"] == {CONF_CENTRE_ID: "31"}
    assert result["result"].unique_id == "31"
    mock_setup_entry.assert_called_once()


async def test_list_unavailable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(CENTRES_URL, status=500)

    result = await start(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_connect"


async def test_centre_unavailable_then_recovers(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(CENTRES_URL, json=load_fixture("centres.json"))
    script_responses(
        aioclient_mock,
        "get",
        CENTRE_URL,
        (500, None),
        (200, load_fixture("centre_31.json")),
    )

    result = await start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CENTRE_ID: "31"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CENTRE_ID: "31"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_CENTRE_ID: "31"}


async def test_already_configured(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    MockConfigEntry(
        domain=DOMAIN, unique_id="31", data={CONF_CENTRE_ID: "31"}
    ).add_to_hass(hass)
    aioclient_mock.get(CENTRES_URL, json=load_fixture("centres.json"))

    result = await start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CENTRE_ID: "31"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
