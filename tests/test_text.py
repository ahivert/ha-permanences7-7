"""Tests for the "My ticket" text entity and its lifecycle."""

from datetime import timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache,
)
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.permanences_7_7.api import BASE_URL
from custom_components.permanences_7_7.const import UPDATE_INTERVAL

from .conftest import centre_payload, load_fixture, script_responses

CENTRE_URL = f"{BASE_URL}/centres/31"
TEXT = "text.centre_medical_chantepie_my_ticket"
SENSOR = "sensor.centre_medical_chantepie_"

OK = (200, load_fixture("centre_31.json"))
CLOSED = (200, load_fixture("centre_closed.json"))
# Same three doctors, the queue has moved on and S30 is gone.
S30_GONE = (
    200,
    centre_payload(
        **{
            "DOCTOR A": ("S27", "S31;S32;"),
            "DOCTOR B": ("S29", "S31;S32;"),
            "DOCTOR C": ("S28", "S31;S32;"),
        }
    ),
)


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


async def poll(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Let one polling interval go by."""
    freezer.tick(UPDATE_INTERVAL + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def set_ticket(hass: HomeAssistant, value: str) -> None:
    await hass.services.async_call(
        "text", "set_value", {"entity_id": TEXT, "value": value}, blocking=True
    )


def state_of(hass: HomeAssistant, entity_id: str) -> str:
    state = hass.states.get(entity_id)
    assert state is not None
    return state.state


async def test_set_ticket_normalizes(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    aioclient_mock.get(CENTRE_URL, json=load_fixture("centre_31.json"))
    await setup(hass, entry)
    assert state_of(hass, TEXT) == ""

    await set_ticket(hass, " s 45 ")
    assert state_of(hass, TEXT) == "S45"

    with pytest.raises(ServiceValidationError):
        await set_ticket(hass, "S45X")
    assert state_of(hass, TEXT) == "S45"


async def test_ticket_sensors_waiting(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    aioclient_mock.get(CENTRE_URL, json=load_fixture("centre_31.json"))
    await setup(hass, entry)
    assert state_of(hass, f"{SENSOR}ticket_status") == "none"

    await set_ticket(hass, "S30")

    assert state_of(hass, f"{SENSOR}ticket_status") == "waiting"
    assert state_of(hass, f"{SENSOR}people_ahead") == "3"
    assert state_of(hass, f"{SENSOR}estimated_call_time") == "unknown"


async def test_eta_after_calls(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to("2026-12-16 15:00:00+00:00")
    queue = "S27;S28;S29;S30;S31;"
    steps = [
        (
            200,
            centre_payload(
                **{
                    "DOCTOR A": (f"X{n}", queue),
                    "DOCTOR B": (f"Y{n}", queue),
                    "DOCTOR C": (f"Z{n}", queue),
                }
            ),
        )
        for n in range(5)
    ]
    script_responses(aioclient_mock, "GET", CENTRE_URL, *steps)
    await setup(hass, entry)
    await set_ticket(hass, "S30")

    for _ in range(4):
        freezer.tick(timedelta(minutes=5))
        await entry.runtime_data.async_refresh()
        await hass.async_block_till_done()

    # 12 calls over the 20 minutes observed: 20 / 12 minutes per call.
    assert state_of(hass, f"{SENSOR}people_ahead") == "3"
    now = dt_util.utcnow()
    assert dt_util.parse_datetime(
        state_of(hass, f"{SENSOR}estimated_call_time")
    ) == now + timedelta(minutes=4 * 20 / 12)


async def test_ticket_in_consultation(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    aioclient_mock.get(CENTRE_URL, json=load_fixture("centre_31.json"))
    await setup(hass, entry)

    await set_ticket(hass, "S24")

    assert state_of(hass, f"{SENSOR}ticket_status") == "in_consultation"
    assert state_of(hass, f"{SENSOR}people_ahead") == "0"
    assert state_of(hass, f"{SENSOR}estimated_call_time") == "unknown"


async def test_ticket_auto_cleared(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    script_responses(aioclient_mock, "GET", CENTRE_URL, OK, OK, S30_GONE)
    await setup(hass, entry)
    await set_ticket(hass, "S30")
    await poll(hass, freezer)  # seen waiting
    assert state_of(hass, TEXT) == "S30"

    await poll(hass, freezer)  # called and gone, all its doctors still listed

    assert state_of(hass, TEXT) == ""
    assert state_of(hass, f"{SENSOR}ticket_status") == "none"


async def test_ticket_kept_on_failed_update(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    script_responses(aioclient_mock, "GET", CENTRE_URL, OK, OK, (500, None), S30_GONE)
    await setup(hass, entry)
    await set_ticket(hass, "S30")
    await poll(hass, freezer)  # seen waiting

    await poll(hass, freezer)  # HTTP 500

    assert state_of(hass, f"{SENSOR}patients_waiting") == STATE_UNAVAILABLE
    assert state_of(hass, TEXT) == "S30"

    await poll(hass, freezer)  # good update, ticket gone

    assert state_of(hass, TEXT) == ""


async def test_ticket_kept_on_empty_queue(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    script_responses(aioclient_mock, "GET", CENTRE_URL, OK, OK, CLOSED)
    await setup(hass, entry)
    await set_ticket(hass, "S30")
    await poll(hass, freezer)  # seen waiting

    assert entry.runtime_data._seen_doctors is not None

    await poll(hass, freezer)  # listeattente: []

    assert state_of(hass, TEXT) == "S30"


async def test_ticket_kept_when_doctor_leaves(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    only_b = (
        200,
        centre_payload(
            **{"DOCTOR A": ("S23", "S31;"), "DOCTOR B": ("S24", "S30;S31;")}
        ),
    )
    no_b = (200, centre_payload(**{"DOCTOR A": ("S25", "S31;")}))
    script_responses(aioclient_mock, "GET", CENTRE_URL, only_b, only_b, no_b)
    await setup(hass, entry)
    await set_ticket(hass, "S30")
    await poll(hass, freezer)  # seen, in DOCTOR B's list only
    assert entry.runtime_data._seen_doctors == frozenset({"DOCTOR B"})

    await poll(hass, freezer)  # DOCTOR B is gone

    assert state_of(hass, TEXT) == "S30"


async def test_not_found_never_cleared(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    aioclient_mock.get(CENTRE_URL, json=load_fixture("centre_31.json"))
    await setup(hass, entry)
    await set_ticket(hass, "Z99")

    for _ in range(3):
        await poll(hass, freezer)
        assert state_of(hass, TEXT) == "Z99"
        assert state_of(hass, f"{SENSOR}ticket_status") == "not_found"


async def test_ticket_restored_after_restart(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    mock_restore_cache(hass, [State(TEXT, "S30")])
    script_responses(aioclient_mock, "GET", CENTRE_URL, OK, S30_GONE)
    await setup(hass, entry)
    assert entry.runtime_data.ticket == "S30"
    assert state_of(hass, TEXT) == "S30"
    assert state_of(hass, f"{SENSOR}estimated_call_time") == "unknown"
    # Present in the very first data: seen at once, no extra poll needed.
    assert entry.runtime_data._seen_doctors is not None

    await poll(hass, freezer)  # called and gone

    assert state_of(hass, TEXT) == ""


async def test_restored_ticket_never_seen_is_kept(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    mock_restore_cache(hass, [State(TEXT, "S30")])
    script_responses(aioclient_mock, "GET", CENTRE_URL, S30_GONE, S30_GONE)
    await setup(hass, entry)
    assert entry.runtime_data._seen_doctors is None

    await poll(hass, freezer)

    assert entry.runtime_data.ticket == "S30"


@pytest.mark.parametrize("last", ["unknown", "S45X"])
async def test_restore_ignores_invalid_state(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    last: str,
) -> None:
    mock_restore_cache(hass, [State(TEXT, last)])
    aioclient_mock.get(CENTRE_URL, json=load_fixture("centre_31.json"))
    await setup(hass, entry)
    assert entry.runtime_data.ticket == ""
    assert state_of(hass, TEXT) == ""


async def test_clear_ticket_with_empty_value(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, entry: MockConfigEntry
) -> None:
    aioclient_mock.get(CENTRE_URL, json=load_fixture("centre_31.json"))
    await setup(hass, entry)
    await set_ticket(hass, "S30")
    assert state_of(hass, f"{SENSOR}ticket_status") == "waiting"

    await set_ticket(hass, "")

    assert state_of(hass, TEXT) == ""
    assert state_of(hass, f"{SENSOR}ticket_status") == "none"
    assert state_of(hass, f"{SENSOR}people_ahead") == "unknown"
