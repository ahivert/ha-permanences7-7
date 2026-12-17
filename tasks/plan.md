# Centres Médicaux 7/7 queue for Home Assistant: Implementation Plan

**Goal:** A HACS-installable custom integration that shows a Centres Médicaux 7/7 centre's live queue and, for a ticket the user types, the people ahead and an estimated call time.

**Architecture:** Three HA-free modules hold all the logic and are unit-tested on their own: `api.py` (HTTP client and typed models), `ticket.py` (ticket input, status, position, ETA, auto-clear rule) and `calls.py` (observed call rate). One `DataUpdateCoordinator` per config entry (one centre) polls every 2 minutes and owns the user's ticket state. The `sensor` and `text` platforms read from it.

**Tech Stack:** Python 3.14, Home Assistant 2026.12 custom integration, aiohttp (HA's session), `probatio` schemas, uv, ruff, mypy --strict, pytest + `pytest-homeassistant==2026.12.1` + pytest-cov.

**Spec:** [../SPEC.md](../SPEC.md). Read it first. Conventions are copied from `~/Projects/ha-swile` (look there for `pyproject.toml`, `docker-compose.yaml`, `tests/conftest.py` and the config flow style).

## Global Constraints

- Project root `~/Projects/ha-permanences7-7`. Domain `permanences_7_7`. Package `custom_components/permanences_7_7/`.
- **No `git commit` / `git push` unless the author explicitly asks.** The "Checkpoint" step of each task means: everything green, then stop. Do not commit.
- `requires-python = ">=3.14.2"`. Pin `pytest-homeassistant==2026.12.1`. `hacs.json`: `{"name": "Centres Médicaux 7/7", "homeassistant": "2026.12.0"}`.
- `manifest.json`: keys `domain`, `name` first, the rest sorted. Values: `"domain": "permanences_7_7"`, `"name": "Centres Médicaux 7/7 (unofficial)"`, `"codeowners": ["@ahivert"]`, `"config_flow": true`, `"documentation": "https://github.com/ahivert/ha-permanences7-7"`, `"integration_type": "service"`, `"iot_class": "cloud_polling"`, `"issue_tracker": "https://github.com/ahivert/ha-permanences7-7/issues"`, `"loggers": ["custom_components.permanences_7_7"]`, `"requirements": []`, `"version": "0.1.0"`.
- `api.py`, `ticket.py` and `calls.py` must not import `homeassistant`.
- API base `https://api-mobile.permanences7-7.fr/api`. Timeouts: 45 s for `/centres`, 15 s for `/centres/{id}`. Poll every 2 minutes. Call window 60 minutes, minimum 3 calls.
- Automated tests never call the real API. Fixtures are real responses from 2026-12-16 with doctor names replaced by `DOCTOR A`, `DOCTOR B`, `DOCTOR C`.
- Translations live in `translations/en.json` and `translations/fr.json` (no `strings.json`). Every user-visible string goes through them, exceptions included.
- No branding of any AI tool anywhere (README, comments, commits).
- Every task leaves `uv run ruff check . && uv run ruff format --check . && uv run mypy custom_components/permanences_7_7 && uv run pytest -q` green.

## Review Focus

1. **Ticket typed loosely** (`s45`, ` S 45 `, `45`): it is accepted, stored as `S45` / `45` and matched. Owner: Task 3 (`test_normalize_*`) and Task 7 (`test_set_ticket_normalizes`).
2. **API hiccup while the user waits** (HTTP 500, `{"error": …}`, or `listeattente: []` mid-day): the ticket is kept and entities go unavailable or stay put. It is never cleared. Owner: Task 7 (`test_ticket_kept_on_failed_update`, `test_ticket_kept_on_empty_queue`).
3. **Ticket numbers wrap around** (`…;S79;S80;S1;`): the position comes from list order, never from numbers. Owner: Task 3 (`test_position_uses_list_order_after_wrap`).
4. **HA restarts while the user waits:** the ticket is restored, the ETA is unknown until 3 calls are seen, and nothing is cleared before the ticket is seen again. Owner: Task 7 (`test_ticket_restored_after_restart`).
5. **The API changes shape** (missing `listeattente`, non-numeric `enAttente`, `data` missing): this raises `PermanencesError` → `UpdateFailed` and never an uncaught exception. Owner: Task 2 (`test_get_centre_bad_shape`).

---

### Task 1: Project scaffold

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `LICENSE` (MIT, "Anthony Hivert", 2026), `hacs.json`, `docker-compose.yaml`, `dev/configuration.yaml`
- Create: `custom_components/permanences_7_7/__init__.py` (docstring only), `const.py`, `manifest.json`
- Test: `tests/__init__.py`, `tests/conftest.py`, `tests/test_smoke.py`

**Interfaces:**
- Produces: `const.DOMAIN = "permanences_7_7"`, `const.CONF_CENTRE_ID = "centre_id"`, `const.UPDATE_INTERVAL = timedelta(minutes=2)`, `const.MANUFACTURER = "Centres Médicaux 7/7"`. In `tests/conftest.py`: `load_fixture(name: str) -> Any`, the autouse `auto_enable_custom_integrations` fixture, and `script_responses(...)` (copied from ha-swile).

- [ ] **Step 1:** `git init`. Copy `pyproject.toml`, `.gitignore`, `docker-compose.yaml` and `dev/configuration.yaml` from ha-swile, replacing `swile` with `permanences_7_7` and `ha-swile` with `ha-permanences7-7`. Set the container name to `homeassistant-permanences-dev` and the description to "Home Assistant integration showing Centres Médicaux 7/7 waiting queues (unofficial)". Add `[tool.coverage.report] fail_under = 95`.
- [ ] **Step 2: Write `tests/test_smoke.py`**, copied from ha-swile's (`test_integration_loads`, `test_manifest_key_order`) with the new domain and path.
- [ ] **Step 3:** Run `uv sync && uv run pytest -q`. Expected: FAIL (no manifest).
- [ ] **Step 4:** Write `manifest.json` (values in Global Constraints), `const.py`, `hacs.json`, `LICENSE`, `tests/conftest.py` (from ha-swile minus `fake_jwt`; `mock_setup_entry` patches `custom_components.permanences_7_7.async_setup_entry`).
- [ ] **Step 5:** Run the full check line from Global Constraints. Expected: all green, 2 tests pass. `docker compose up -d && docker compose logs | grep -i permanences` shows no error, then `docker compose down`.
- [ ] **Step 6: Checkpoint** (no commit).

### Task 2: API client

**Files:**
- Create: `custom_components/permanences_7_7/api.py`
- Already present (do not regenerate: the test values in this plan were checked against them): `tests/fixtures/centres.json` (Chantepie `31`, Rennes Champeaux `45`, La Destrousse `1`, fake `"CENTRE TEST Dév"` id `99`), `centre_31.json`, `centre_45.json` (wrap-around queue), `centre_1.json` (doctor-specific tickets, `tempsAttenteEstime: "19h36"`), `centre_closed.json` (`enAttente: "0"`, `listeattente: []`), `error.json`. Tests derive variants (missing keys, `"en_cours": "0"`, …) from these in code.
- Test: `tests/test_api.py`

**Interfaces:**
- Produces:
  ```python
  BASE_URL = "https://api-mobile.permanences7-7.fr/api"
  class PermanencesError(Exception): ...          # any network / HTTP / shape problem
  @dataclass(frozen=True, slots=True)
  class CentreSummary: id: str; name: str; postal_code: str; city: str   # name = display_name(nom)
  @dataclass(frozen=True, slots=True)
  class DoctorQueue: doctor: str; in_consultation: str | None; waiting: tuple[str, ...]
  @dataclass(frozen=True, slots=True)
  class Centre: id: str; name: str; waiting_count: int; site_estimate: str | None; queues: tuple[DoctorQueue, ...]
  def display_name(nom: str) -> str
  class PermanencesClient:
      def __init__(self, session: aiohttp.ClientSession) -> None
      async def list_centres(self) -> list[CentreSummary]   # sorted by name, test centres removed
      async def get_centre(self, centre_id: str) -> Centre
  ```

- [ ] **Step 1: Write the failing tests** (use HA's `aioclient_mock`):
  - `test_get_centre_parses_chantepie`: `waiting_count == 27`, `site_estimate is None` (`"N/A"`), `len(queues) == 3`, `queues[0].in_consultation == "S23"`, `queues[0].waiting[0] == "S27"`, `queues[0].waiting[-1] == "R53"`, and no empty string in `waiting` (trailing `;`).
  - `test_get_centre_en_cours_zero_is_none`: a queue with `"en_cours": "0"` gives `None`. The same for `""`.
  - `test_get_centre_site_estimate`: `"19h36"` is kept as `"19h36"`.
  - `test_list_centres_filters_and_sorts`: the test centre (`^centre\s+test\b`, case- and accent-insensitive) is absent. Results are sorted by `name`. `postal_code == "35135"` (trimmed).
  - `test_display_name`: `"CHANTEPIE"` → `"Chantepie"`, `"RENNES - CHAMPEAUX"` → `"Rennes - Champeaux"`, `"SALON DE PROVENCE"` → `"Salon de Provence"`, `"FOS SUR MER"` → `"Fos sur Mer"`, `"LA DESTROUSSE"` → `"La Destrousse"`.
  - `test_get_centre_http_error` (500), `test_get_centre_network_error` (`aiohttp.ClientError`), `test_get_centre_error_body` (`error.json` with HTTP 200): each raises `PermanencesError`.
  - `test_get_centre_bad_shape`: `data` missing, `listeattente` missing and `enAttente: "abc"` each raise `PermanencesError`.
- [ ] **Step 2:** Run `uv run pytest tests/test_api.py -q`. Expected: FAIL (import error).
- [ ] **Step 3: Implement `api.py`.** Small words lowercased by `display_name` when not first: `de du des sur en et le la les`. Wrap `aiohttp.ClientError`, `TimeoutError`, non-2xx responses and `KeyError/TypeError/ValueError` during parsing into `PermanencesError`. Error messages contain no response bodies.
- [ ] **Step 4:** Run `uv run pytest tests/test_api.py -q`. Expected: PASS. Then run the full check line.
- [ ] **Step 5: Checkpoint** (no commit).

### Task 3: Ticket logic

**Files:**
- Create: `custom_components/permanences_7_7/ticket.py`
- Test: `tests/test_ticket.py`

**Interfaces:**
- Consumes: `Centre`, `DoctorQueue` (Task 2).
- Produces:
  ```python
  PARIS = ZoneInfo("Europe/Paris")
  TICKET_PATTERN = r"^\s*(?:[A-Za-z]{1,4}\s*[0-9]{1,4}|[0-9]{1,4})?\s*$"   # used by the text entity too
  class TicketStatus(StrEnum): NONE = "none"; WAITING = "waiting"; IN_CONSULTATION = "in_consultation"; NOT_FOUND = "not_found"
  @dataclass(frozen=True, slots=True)
  class TicketPosition: status: TicketStatus; people_ahead: int | None; doctors: frozenset[str]
  def normalize_ticket(raw: str) -> str                       # remove all whitespace, uppercase
  def ticket_matches(candidate: str, ticket: str) -> bool
  def locate_ticket(centre: Centre, ticket: str) -> TicketPosition
  def should_clear(seen_doctors: frozenset[str] | None, centre: Centre, position: TicketPosition) -> bool
  def estimate_call_time(position: TicketPosition, minutes_per_call: float | None, now: datetime) -> datetime | None
  def parse_site_estimate(value: str | None, now: datetime) -> datetime | None
  ```

- [ ] **Step 1: Write the failing tests** (build `Centre` objects inline, or from fixtures via the Task 2 parsing):
  - `test_normalize_ticket`: `" s 45 "` → `"S45"`, `"45"` → `"45"`, `""` → `""`. Pattern: `re.fullmatch(TICKET_PATTERN, x)` accepts `"s45"`, `" S 45 "`, `"45"`, `""`, `"SLM19"`; rejects `"S45X"`, `"ABCDE1"`, `"12345"`.
  - `test_ticket_matches`: `("S45","S45")` and `("S45","45")` and `("S045","45")` are True. `("S45","S4")` and `("S45","SLM45")` are False. Letters in the input mean an exact match only.
  - `test_locate_waiting_shared_queue` (Chantepie): `"S30"` gives `WAITING`, `people_ahead == 3`, `doctors == {"DOCTOR A","DOCTOR B","DOCTOR C"}`.
  - `test_locate_doctor_specific` (La Destrousse): `"GF16"` is in one doctor's list only, so `doctors` has that doctor alone and `people_ahead` is its index there (`6`).
  - `test_locate_takes_min_over_doctors`: a ticket at index 4 in one list and 2 in another gives `people_ahead == 2`.
  - `test_locate_in_consultation`: `"S24"` gives `IN_CONSULTATION`, `people_ahead == 0`, and `doctors` is the doctor seeing it.
  - `test_locate_not_found_and_none`: `"Z99"` gives `NOT_FOUND`, `None`, empty set. `""` gives `NONE`, `None`, empty set.
  - `test_locate_digits_ambiguous_picks_fewest_ahead` (La Destrousse): `"19"` matches `SLM19` (index 1); the result has `people_ahead == 1`.
  - `test_position_uses_list_order_after_wrap` (Rennes): `"S1"` has `people_ahead == 17` (last in DOCTOR A's list; 18 in DOCTOR B's), not 0.
  - `test_should_clear`: True only when `seen_doctors` is not None, the centre has queues, `position.status == NOT_FOUND`, and `seen_doctors ⊆ {q.doctor for q in centre.queues}`. False for each of: never seen, empty queues, still waiting, a seen doctor no longer listed.
  - `test_estimate_call_time`: `people_ahead=3`, `5.0` min/call gives `now + 20 min`. `None` rate gives `None`. `IN_CONSULTATION` gives `None`. `NOT_FOUND` gives `None`.
  - `test_parse_site_estimate`: `"19h36"` with `now = 2026-12-16 16:00 Europe/Paris` gives `2026-12-16 19:36 Europe/Paris`. `"N/A"`, `None` and `"garbage"` give `None`.
- [ ] **Step 2:** Run `uv run pytest tests/test_ticket.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement `ticket.py`.** Digit matching compares `int()` of the digits so leading zeros don't matter. `locate_ticket` checks `in_consultation` first (any doctor), then waiting lists. For a matched candidate it uses `index` in each list containing it. With several distinct candidates, it keeps the smallest `people_ahead`.
- [ ] **Step 4:** Run `uv run pytest tests/test_ticket.py -q`. Expected: PASS. Then run the full check line.
- [ ] **Step 5: Checkpoint** (no commit).

### Task 4: Call tracker

**Files:**
- Create: `custom_components/permanences_7_7/calls.py`
- Test: `tests/test_calls.py`

**Interfaces:**
- Consumes: `Centre` (Task 2).
- Produces:
  ```python
  WINDOW = timedelta(minutes=60); MIN_CALLS = 3
  class CallTracker:
      def observe(self, centre: Centre, now: datetime) -> None
      def minutes_per_call(self, doctors: frozenset[str], now: datetime) -> float | None
      def as_dict(self) -> dict[str, Any]   # for diagnostics: started_at, calls [(doctor, ticket, iso time)]
  ```

- [ ] **Step 1: Write the failing tests:**
  - `test_first_observation_is_not_a_call`: one `observe`, then `as_dict()["calls"] == []`.
  - `test_change_is_a_call`: `S23` → `S27` for DOCTOR A records 1 call. The same value again records nothing.
  - `test_none_is_ignored`: `S23` → `None` → `S27` records 1 call (S27). `S23` → `None` → `S23` records 0.
  - `test_minutes_per_call_full_window`: `started_at` is 90 min ago and there are 6 calls in the last 60 min across the requested doctors → `10.0`. Calls older than 60 min are pruned and don't count.
  - `test_minutes_per_call_short_window`: started 20 min ago, 4 calls → `5.0`.
  - `test_minutes_per_call_too_few`: 2 calls → `None`.
  - `test_minutes_per_call_filters_doctors`: calls by DOCTOR C are ignored when `doctors == {"DOCTOR A"}`.
- [ ] **Step 2:** Run `uv run pytest tests/test_calls.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement `calls.py`.** Keep the last non-`None` ticket per doctor. Store calls as `deque[(datetime, doctor, ticket)]` and prune entries older than `WINDOW` in `observe`. `window_minutes = min(60, (now - started_at).total_seconds() / 60)`.
- [ ] **Step 4:** Run `uv run pytest tests/test_calls.py -q`. Expected: PASS. Then run the full check line.
- [ ] **Step 5: Checkpoint** (no commit).

### Task 5: Config flow

**Files:**
- Create: `custom_components/permanences_7_7/config_flow.py`, `translations/en.json` (the `config` section only for now)
- Test: `tests/test_config_flow.py`

**Interfaces:**
- Consumes: `PermanencesClient`, `PermanencesError` (Task 2); `DOMAIN`, `CONF_CENTRE_ID` (Task 1).
- Produces: entry `title = f"Centre médical {centre.name}"`, `data = {CONF_CENTRE_ID: "<id>"}`, `unique_id = "<id>"`.

- [ ] **Step 1: Write the failing tests** (`mock_setup_entry` fixture, `aioclient_mock`):
  - `test_happy_path`: the form shows a select whose options include `{"value": "31", "label": "Chantepie (35135 Chantepie)"}`. Submitting `{"centre_id": "31"}` creates an entry with title `"Centre médical Chantepie"`, `data == {"centre_id": "31"}` and `unique_id == "31"`.
  - `test_list_unavailable`: `/centres` 500 aborts with reason `cannot_connect`.
  - `test_centre_unavailable_then_recovers`: `/centres/31` fails, so the form comes back with `errors == {"base": "cannot_connect"}`. The second submit succeeds (`script_responses`).
  - `test_already_configured`: an existing `MockConfigEntry(unique_id="31")` aborts with `already_configured`.
- [ ] **Step 2:** Run `uv run pytest tests/test_config_flow.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement `config_flow.py`.** Use a `probatio` schema with a `SelectSelector` (dropdown mode), with options built from `list_centres()`. Errors and abort reasons go in `translations/en.json` (`cannot_connect`, `already_configured` from `common` keys if available).
- [ ] **Step 4:** Run `uv run pytest tests/test_config_flow.py -q`. Expected: PASS. Then run the full check line.
- [ ] **Step 5: Checkpoint** (no commit).

### Task 6: Coordinator, setup and centre sensors (first working slice)

**Files:**
- Create: `coordinator.py`, `entity.py`, `sensor.py`. Modify `__init__.py` and `translations/en.json` (the `entity.sensor` and `exceptions` sections).
- Test: `tests/test_init.py`, `tests/test_sensor.py`

**Interfaces:**
- Consumes: Tasks 2–5.
- Produces:
  ```python
  type PermanencesConfigEntry = ConfigEntry[PermanencesCoordinator]
  class PermanencesCoordinator(DataUpdateCoordinator[Centre]):
      def __init__(self, hass: HomeAssistant, entry: PermanencesConfigEntry, client: PermanencesClient) -> None
      centre_id: str; calls: CallTracker
  class PermanencesEntity(CoordinatorEntity[PermanencesCoordinator]):   # entity.py
      def __init__(self, coordinator: PermanencesCoordinator, key: str) -> None   # unique_id f"{centre_id}_{key}", translation_key = key
  @dataclass(frozen=True, kw_only=True)
  class PermanencesSensorDescription(SensorEntityDescription):
      value_fn: Callable[[PermanencesCoordinator], StateType | datetime]
  ```
  Device: `identifiers={(DOMAIN, centre_id)}`, `name=entry.title`, `manufacturer=MANUFACTURER`, `entry_type=DeviceEntryType.SERVICE`, `configuration_url=f"https://permanences7-7.fr/centres/{centre_id}"`.

- [ ] **Step 1: Write the failing tests:**
  - `test_setup_and_unload`: with `/centres/31` mocked, the entry gets `LOADED`, then `async_unload` gives `NOT_LOADED`.
  - `test_setup_retry_on_error`: `/centres/31` 500 gives `SETUP_RETRY`.
  - `test_centre_sensors` (Chantepie): `sensor.centre_medical_chantepie_patients_waiting == "27"`, the `doctors` sensor `== "3"`, the `in_consultation` sensor `== "S23, S24, S26"`. The `site_estimated_time` sensor is disabled in the entity registry (`disabled_by == INTEGRATION`).
  - `test_site_estimated_time_when_enabled`: enable it, reload with `centre_31.json` modified in code to `tempsAttenteEstime: "19h36"` (freezer at 2026-12-16 16:00 Paris), and the state is the ISO time of 19:36 Paris.
  - `test_entities_unavailable_on_failed_update`: the next refresh returns 500, so the sensors are `unavailable`. The refresh after that succeeds and they are available again.
  - `test_closed_centre`: `centre_closed.json` gives waiting `"0"`, doctors `"0"` and in_consultation `unknown`.
- [ ] **Step 2:** Run `uv run pytest tests/test_init.py tests/test_sensor.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `_async_update_data` calls `client.get_centre`, then `calls.observe(centre, dt_util.utcnow())`, and returns the centre.
  - `PermanencesError` becomes `UpdateFailed(translation_domain=DOMAIN, translation_key="update_failed")`.
  - `async_setup_entry` uses `async_get_clientsession(hass)` and `await coordinator.async_config_entry_first_refresh()`, sets `entry.runtime_data`, and forwards `[Platform.SENSOR]`.
  - `sensor.py`: `PARALLEL_UPDATES = 0`. Keys and classes follow the SPEC entities table: `waiting` and `doctors` are `MEASUREMENT`; `site_estimated_time` is `TIMESTAMP` with `entity_registry_enabled_default=False`. Entity names in en: "Patients waiting", "Doctors", "In consultation", "Site estimated time".
- [ ] **Step 4:** Run `uv run pytest -q`. Expected: PASS. Then run the full check line.
- [ ] **Step 5: Real run.** Run `docker compose up -d`, add "Chantepie" at http://localhost:8123, and compare against https://permanences7-7.fr/centres/31. The waiting count and the tickets in consultation must match. Report what you saw.
- [ ] **Step 6: Checkpoint** (no commit).

### Task 7: My ticket, status, people ahead, ETA

**Files:**
- Create: `text.py`. Modify `coordinator.py`, `sensor.py`, `__init__.py` (add `Platform.TEXT`) and `translations/en.json`.
- Test: `tests/test_text.py`, plus new tests in `tests/test_sensor.py`.

**Interfaces:**
- Consumes: `ticket.py` (Task 3), `CallTracker.minutes_per_call` (Task 4).
- Produces, on `PermanencesCoordinator`:
  ```python
  ticket: str                                  # normalized, "" = none
  def set_ticket(self, value: str) -> None     # normalize, reset seen state, async_update_listeners()
  @property
  def position(self) -> TicketPosition         # locate_ticket(self.data, self.ticket); NONE if no data
  @property
  def estimated_call_time(self) -> datetime | None
  ```
  Internal `_seen_doctors: frozenset[str] | None`, updated in `_async_update_data` after `observe`. If `should_clear(...)`, then set `ticket = ""` and `_seen_doctors = None`. Otherwise, when the status is `WAITING` or `IN_CONSULTATION`, set `_seen_doctors = position.doctors`.

- [ ] **Step 1: Write the failing tests:**
  - `test_set_ticket_normalizes`: `text.set_value` with `" s 45 "` gives the text state `"S45"`. An invalid value (`"S45X"`) raises `ServiceValidationError` and leaves the state unchanged.
  - `test_ticket_sensors_waiting` (Chantepie, ticket `S30`): `ticket_status == "waiting"`, `people_ahead == "3"`, `estimated_call_time` is `unknown` (no calls yet).
  - `test_eta_after_calls`: feed 4 successive centre updates where each doctor's `en_cours` advances, with the freezer moving 5 min each time. Then `estimated_call_time` equals `now + (people_ahead + 1) * minutes_per_call`, computed from the same tracker formula.
  - `test_ticket_in_consultation`: the ticket equals an `en_cours`, so the status is `in_consultation`, people ahead `"0"` and the ETA `unknown`.
  - `test_ticket_auto_cleared`: the ticket is seen as waiting; the next update has it in no list, with the same doctors listed. The text state becomes `""` and the status `none`.
  - `test_ticket_kept_on_failed_update`: the ticket is seen; the next update returns 500. The text state is still the ticket (and the text entity stays **available**). The next good update without the ticket clears it.
  - `test_ticket_kept_on_empty_queue`: the ticket is seen; the next update is `centre_closed.json`. The ticket is kept.
  - `test_ticket_kept_when_doctor_leaves`: the ticket is only in DOCTOR B's list; the next update has no DOCTOR B. The ticket is kept.
  - `test_not_found_never_cleared`: `Z99` stays `Z99` with status `not_found` across 3 updates.
  - `test_ticket_restored_after_restart`: `mock_restore_cache` with the text state `"S30"` restores `coordinator.ticket == "S30"`. An update without `S30` does not clear it (never seen since the restart).
- [ ] **Step 2:** Run `uv run pytest tests/test_text.py tests/test_sensor.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `text.py`: `MyTicketText(PermanencesEntity, TextEntity, RestoreEntity)`, key `my_ticket`, `_attr_pattern = TICKET_PATTERN`, `_attr_native_max = 12`, `_attr_mode = TextMode.TEXT`. `available` always returns `True`. `native_value` returns `coordinator.ticket`. `async_set_value` calls `coordinator.set_ticket`. The restore happens in `async_added_to_hass`, ignoring `unknown`/`unavailable`/non-matching states. `PARALLEL_UPDATES = 0`.
  - Sensors added:
    - `ticket_status`: `ENUM`, options are the `TicketStatus` values, with translated states.
    - `people_ahead`: `MEASUREMENT`.
    - `estimated_call_time`: `TIMESTAMP`.
  - en names: "My ticket", "Ticket status", "People ahead", "Estimated call time".
- [ ] **Step 4:** Run `uv run pytest -q`. Expected: PASS. Then run the full check line.
- [ ] **Step 5: Real run.** Restart the dev HA, type a ticket currently in Chantepie's queue, and check that the people-ahead count matches its place in the site's list. Report what you saw.
- [ ] **Step 6: Checkpoint** (no commit).

### Task 8: Gold polish: diagnostics, icons, French, quality scale, brand

**Files:**
- Create: `diagnostics.py`, `icons.json`, `translations/fr.json`, `quality_scale.yaml`, `brand/icon.png` (256×256), `brand/icon@2x.png` (512×512)
- Test: `tests/test_diagnostics.py`, `tests/test_translations.py`

**Interfaces:**
- Consumes: the coordinator (Tasks 6–7).

- [ ] **Step 1: Write the failing tests:**
  - `test_diagnostics`: the result has the keys `centre` (`dataclasses.asdict(coordinator.data)`), `calls` (`CallTracker.as_dict()`), `ticket`, `position` and `minutes_per_call`. Use `get_diagnostics_for_config_entry` from `pytest_homeassistant`.
  - `test_translations_same_keys`: the flattened key sets of `en.json` and `fr.json` are equal. Every `translation_key` used by the entities exists under `entity.<platform>` in both files. Every key in `icons.json` exists in `en.json`.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - **Icons (`icons.json`):**
    - waiting: `mdi:account-group`;
    - doctors: `mdi:doctor`;
    - in_consultation: `mdi:stethoscope`;
    - my_ticket: `mdi:ticket-confirmation`;
    - ticket_status: `mdi:list-status`;
    - people_ahead: `mdi:account-multiple-outline`;
    - estimated_call_time: `mdi:clock-outline`;
    - site_estimated_time: `mdi:clock-alert-outline`.
  - **French names:**
    - "Patients en attente", "Médecins", "En consultation", "Passage estimé (site)", "Mon ticket", "Statut du ticket", "Personnes devant moi", "Passage estimé";
    - states: "Aucun", "En attente", "En consultation", "Introuvable".
  - **`quality_scale.yaml`:** every rule from https://contributors.home-assistant.io/core/quality-scale/rules/ marked `done` or `exempt` with the comment from the SPEC "Quality scale target" section.
  - **Brand icon:** generated with a one-off script (`uv run --with pillow python <script>`, script not kept in the repo). It's a generic ticket shape on a transparent background, with no centre logo.
- [ ] **Step 4:** Run `uv run pytest -q` and the full check line. Expected: PASS.
- [ ] **Step 5: Checkpoint** (no commit).

### Task 9: README, CI, release readiness

**Files:**
- Create: `README.md`, `.github/workflows/validate.yml`, `.github/workflows/tests.yml`

- [ ] **Step 1:** `validate.yml` runs on push, pull_request, daily cron and workflow_dispatch: `home-assistant/actions/hassfest@master` and `hacs/action@main` with `category: integration`. `tests.yml` installs uv, runs `uv sync`, then the full check line and `uv run pytest --cov=custom_components/permanences_7_7 --cov-fail-under=95`. Copy the job layout from ha-swile if it exists there, otherwise use these lines.
- [ ] **Step 2:** `README.md` covers the SPEC "Documentation" section in English:
  - unofficial disclaimer;
  - install via HACS custom repository, and manual install;
  - setup and entities table;
  - "type the full ticket (e.g. `S45`)";
  - how the ETA works and its limits (unknown until 3 calls seen; shared vs doctor-specific queues);
  - example automation: notify when `people_ahead` ≤ 5 while `ticket_status` is `waiting`, written with native `numeric_state`/`state` triggers, no templates;
  - troubleshooting (diagnostics download, `logger` debug for `custom_components.permanences_7_7`);
  - removal.
- [ ] **Step 3:** Run `uv run pytest --cov=custom_components/permanences_7_7 --cov-report=term-missing -q`. Expected: ≥ 95% total, `config_flow.py` at 100%. Run the full check line.
- [ ] **Step 4:** Check the action pinning on GitHub after the author pushes (out of scope here). List for the author what's needed to publish: create the GitHub repo, push, create release `v0.1.0`, add it in HACS as a custom repository.
- [ ] **Step 5: Checkpoint** (no commit). Hand back to the author.
