"""Shared test fixtures."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)
from yarl import URL

from custom_components.permanences_7_7.api import Centre, _parse_centre
from custom_components.permanences_7_7.const import CONF_CENTRE_ID, DOMAIN

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> Any:
    """Load a recorded JSON response from tests/fixtures."""
    return json.loads((FIXTURES / name).read_text())


def script_responses(
    mocker: AiohttpClientMocker,
    method: str,
    url: str,
    *responses: tuple[int, dict[str, Any] | None] | Exception,
) -> None:
    """Answer successive calls to `url` with the given responses, in order.

    Each response is `(status, json_body)` or an exception to raise. The mocker
    itself always returns the first registered match, hence this helper.
    """
    queue = [
        AiohttpClientMockResponse(method, URL(url), exc=r)
        if isinstance(r, Exception)
        else AiohttpClientMockResponse(method, URL(url), status=r[0], json=r[1])
        for r in responses
    ]

    async def side_effect(
        _method: str, _url: URL, _data: Any
    ) -> AiohttpClientMockResponse:
        return queue.pop(0)

    mocker.request(method, url, side_effect=side_effect)


@pytest.fixture
def mock_setup_entry() -> Iterator[AsyncMock]:
    """Stop config flow tests from setting the entry up."""
    with patch(
        "custom_components.permanences_7_7.async_setup_entry",
        return_value=True,
    ) as mock:
        yield mock


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let the test Home Assistant load custom_components/permanences_7_7."""


def centre_from_fixture(name: str) -> Centre:
    """Build a Centre from a recorded `/centres/{id}` fixture."""
    return _parse_centre(load_fixture(name)["data"])


def centre_payload(**doctors: tuple[str, str]) -> dict[str, Any]:
    """A `/centres/31` response with the given doctors: name -> (en_cours, attente)."""
    payload = load_fixture("centre_31.json")
    payload["data"]["listeattente"] = [
        {"nom_medecin": name, "en_cours": en_cours, "attente": attente}
        for name, (en_cours, attente) in doctors.items()
    ]
    return payload


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """A config entry for the Chantepie centre, already added to hass."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Centre médical Chantepie",
        unique_id="31",
        data={CONF_CENTRE_ID: "31"},
    )
    entry.add_to_hass(hass)
    return entry
