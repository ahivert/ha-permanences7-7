"""Tests for the API client."""

import copy
from typing import Any

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.permanences_7_7.api import (
    BASE_URL,
    PermanencesClient,
    PermanencesError,
    display_name,
)

from .conftest import load_fixture

CENTRE_31 = f"{BASE_URL}/centres/31"


def client(hass: HomeAssistant) -> PermanencesClient:
    return PermanencesClient(async_get_clientsession(hass))


async def test_get_centre_parses_chantepie(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(CENTRE_31, json=load_fixture("centre_31.json"))
    centre = await client(hass).get_centre("31")
    assert centre.id == "31"
    assert centre.name == "Chantepie"
    assert centre.waiting_count == 27
    assert centre.site_estimate is None
    assert len(centre.queues) == 3
    assert centre.queues[0].in_consultation == "S23"
    assert centre.queues[0].waiting[0] == "S27"
    assert centre.queues[0].waiting[-1] == "R53"
    assert all(t for q in centre.queues for t in q.waiting)


@pytest.mark.parametrize("value", ["0", ""])
async def test_get_centre_en_cours_zero_is_none(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, value: str
) -> None:
    body = load_fixture("centre_31.json")
    body["data"]["listeattente"][0]["en_cours"] = value
    aioclient_mock.get(CENTRE_31, json=body)
    centre = await client(hass).get_centre("31")
    assert centre.queues[0].in_consultation is None
    assert centre.queues[1].in_consultation == "S24"


async def test_get_centre_site_estimate(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(f"{BASE_URL}/centres/1", json=load_fixture("centre_1.json"))
    assert (await client(hass).get_centre("1")).site_estimate == "19h36"


async def test_get_centre_closed(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(CENTRE_31, json=load_fixture("centre_closed.json"))
    centre = await client(hass).get_centre("31")
    assert centre.waiting_count == 0
    assert centre.queues == ()


async def test_list_centres_filters_and_sorts(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    body = load_fixture("centres.json")
    aioclient_mock.get(f"{BASE_URL}/centres", json=body)
    centres = await client(hass).list_centres()
    names = [c.name for c in centres]
    assert not any("test" in n.lower() for n in names)
    assert len(centres) == len(body["data"]) - 1
    assert names == sorted(names)
    chantepie = next(c for c in centres if c.id == "31")
    assert chantepie.name == "Chantepie"
    assert chantepie.postal_code == "35135"
    assert chantepie.city == "Chantepie"


@pytest.mark.parametrize(
    ("nom", "expected"),
    [
        ("CHANTEPIE", "Chantepie"),
        ("RENNES - CHAMPEAUX", "Rennes - Champeaux"),
        ("SALON DE PROVENCE", "Salon de Provence"),
        ("FOS SUR MER", "Fos sur Mer"),
        ("LA DESTROUSSE", "La Destrousse"),
    ],
)
def test_display_name(nom: str, expected: str) -> None:
    assert display_name(nom) == expected


async def test_get_centre_http_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(CENTRE_31, status=500)
    with pytest.raises(PermanencesError):
        await client(hass).get_centre("31")


async def test_get_centre_network_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(CENTRE_31, exc=aiohttp.ClientError)
    with pytest.raises(PermanencesError):
        await client(hass).get_centre("31")


async def test_get_centre_timeout(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(CENTRE_31, exc=TimeoutError)
    with pytest.raises(PermanencesError):
        await client(hass).get_centre("31")


async def test_get_centre_error_body(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(CENTRE_31, json=load_fixture("error.json"))
    with pytest.raises(PermanencesError):
        await client(hass).get_centre("31")


def _without(body: dict[str, Any], *path: str) -> dict[str, Any]:
    body = copy.deepcopy(body)
    node = body
    for key in path[:-1]:
        node = node[key]
    del node[path[-1]]
    return body


def _en_attente_abc() -> dict[str, Any]:
    body = copy.deepcopy(load_fixture("centre_31.json"))
    body["data"]["enAttente"] = "abc"
    return body


async def test_get_centre_bad_shape(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    fixture = load_fixture("centre_31.json")
    for body in (
        _without(fixture, "data"),
        _without(fixture, "data", "listeattente"),
        _en_attente_abc(),
    ):
        aioclient_mock.clear_requests()
        aioclient_mock.get(CENTRE_31, json=body)
        with pytest.raises(PermanencesError):
            await client(hass).get_centre("31")


async def test_get_centre_nulls_are_absent(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    body = copy.deepcopy(load_fixture("centre_31.json"))
    body["data"]["tempsAttenteEstime"] = None
    body["data"]["listeattente"][0]["en_cours"] = None
    body["data"]["listeattente"][0]["attente"] = None
    aioclient_mock.get(CENTRE_31, json=body)
    centre = await client(hass).get_centre("31")
    assert centre.site_estimate is None
    assert centre.queues[0].in_consultation is None
    assert centre.queues[0].waiting == ()
    assert centre.queues[1].in_consultation == "S24"
