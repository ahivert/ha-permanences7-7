# Spec: Centres Médicaux 7/7 waiting queue for Home Assistant (v1)

Status: draft for review (2026-12-16).

## Objective

A Home Assistant custom integration (installable through HACS, published on the author's GitHub) that
shows the live waiting queue of a "Centres Médicaux 7/7" walk-in medical centre.

- **Why:** the author goes to the Chantepie centre, takes a paper ticket at the kiosk, and goes back
  home. They want HA to tell them when to come back, instead of reloading the centre's web page.
- **What, per centre:**
  - how many patients are waiting right now (useful before taking a ticket, too);
  - after the user types their ticket number (e.g. `S45`): how many people are ahead of them, and an
    estimated time their ticket will be called.
- **Users:** first the author (Chantepie), then anyone using one of the 43 centres of the network,
  via a public GitHub repo.
- **Unofficial:** uses the JSON API behind https://permanences7-7.fr. Not affiliated with
  Centres Médicaux 7/7. Stated in the README and the manifest name.

### Goals
1. Set up from the HA UI: pick a centre from the list; several centres can be added.
2. Waiting count, ticket position and estimated call time as entities usable in automations.
3. Follows the Home Assistant integration quality scale (rules listed below), so it is clean enough
   to share and could go to the HACS default list later.

### Non-goals (v1)
- Notifications: the user writes their own automation (an example goes in the README).
- One entity per doctor, doctor schedules (`/agenda`, `/medecins`), Doctolib, historical affluence
  charts.
- Several tickets per centre (one "my ticket" per centre).
- Inclusion in Home Assistant core, a custom Lovelace card.

### Anti-goals (a failure even if it "works")
- Clearing the user's ticket when it is still in the queue (e.g. on an API glitch).
- Hammering the API, or noisy logs when the API is down.
- Looking like an official product of the medical centre (no logo of theirs, clear disclaimer).

## API (observed 2026-12-16 from the site's JS bundle; private, may change)

Base URL `https://api-mobile.permanences7-7.fr/api`. No auth. JSON. Rate limit headers:
`ratelimit-policy: 600;w=900` (600 requests per 15 min, per IP). Responses are wrapped:
`{"code": "200", "data": ...}`; invalid input gives `{"error": "Paramètres invalides"}` (HTTP 200
or 4xx: the builder checks and treats both as errors). All values are strings.

| Purpose | Request | Notes |
|---|---|---|
| List centres | `GET /centres` | `data[]`: `id`, `nom`, `adresse`, `code_postal` (may have trailing space), `ville`, `telephone`, `latitude`, `longitude`, `enAttente`, `tempsAttenteEstime`, `fermetures`, `nb_medecin_co`, `doctolib`. The site hides centres whose name matches `^centre\s+test\b` (case/accent-insensitive); we do the same. Slow (site uses a 45 s timeout). |
| One centre | `GET /centres/{id}` | same fields + `listeattente[]`: `{nom_medecin, en_cours, attente}` |
| Historical affluence (**not used in v1**) | `GET /centres/{id}/affluence/{weekday}` | `weekday` 1 = Monday … 7 = Sunday. `data.par_heure[]`: `{heure, nb_moyen, attente_min, nb_tickets}`. `attente_min` = average wait of a ticket taken in that hour over the last 30 days (`-1` = no data); `nb_moyen` = average number of tickets **taken** in that hour (an arrival rate, not a queue length). |

Example, Chantepie (`id` 31), 2026-12-16 ~16:30:

```json
"enAttente": "27", "tempsAttenteEstime": "N/A", "nb_medecin_co": "0",
"listeattente": [
  {"nom_medecin": "GROSEIL",    "en_cours": "S23", "attente": "S27;S28;…;S49;C50;J51;J52;R53;"},
  {"nom_medecin": "BELLETANTE", "en_cours": "S24", "attente": "S27;S28;…;S49;C50;J51;J52;R53;"},
  {"nom_medecin": "POURCEL",    "en_cours": "S26", "attente": "S27;S28;…;S49;C50;J51;J52;R53;"}
]
```

What the data means (checked on 3 centres):
- `listeattente` has one item per doctor currently working. `en_cours` is the ticket in consultation
  with that doctor. `attente` is that doctor's queue, **in call order**, `;`-separated with a trailing
  `;`.
- Shared tickets (here `S…`) appear in every doctor's queue. Doctor-specific tickets (e.g. `SLM19`,
  `GF15` at La Destrousse) appear only in that doctor's queue.
- Ticket numbers wrap around (`…;S79;S80;S1;` at Rennes Champeaux): **only list order is meaningful**,
  never compare ticket numbers.
- `enAttente` = number of distinct tickets across all queues (checked: 27 at Chantepie, 17 at
  La Destrousse).
- Unreliable fields: `nb_medecin_co` was `0` while 3 doctors were consulting; `tempsAttenteEstime`
  is often `N/A`. When set (e.g. `"19h36"`), it looks like the site's estimated call time for a
  ticket taken now.
- `en_cours` = `"0"` (or empty) means "no patient with this doctor": not a ticket, not a call.
- Prefixes `C`, `J`, `R` meaning is unknown (the site's own form uses `C77` as an example).
  Tickets are opaque strings.
- `fermetures` holds a closing time like `"HhMM"` (`0` seems to mean closed all day). Unused in v1.
- The site's own "my ticket" form matches either the exact ticket or, when the input is digits
  only, any ticket with the same digits (`45` → `S45`). Its extra time field is the Doctolib slot
  time, unrelated to walk-in tickets.

## Behaviour

### Config flow
1. `user` step: fetch `GET /centres`, show a dropdown sorted by name, label
   `"<Nom> (<code postal> <Ville>)"` (trimmed, title-case for display).
2. On submit, fetch `GET /centres/{id}` (test-before-configure). Error `cannot_connect` on failure.
3. `unique_id` = centre `id`; adding the same centre twice aborts (`already_configured`).
4. Entry title `"Centre médical <Nom>"`; `data = {"centre_id": id}`. No options flow.

### Polling
- One `DataUpdateCoordinator` per entry, every **2 minutes**, one `GET /centres/{id}` per update.
  (43 centres × 1 req / 2 min is far below the rate limit; one user typically has 1 entry.)
- Times use the `Europe/Paris` zone (all centres are in France), not the HA instance's zone.
- API/network error → `UpdateFailed`: entities unavailable, logged once (HA coordinator behaviour),
  retry at the next interval.

### "My ticket" and its lifecycle
- A `text` entity per centre. Input normalised: spaces removed, uppercase. Accepted: empty,
  `^[A-Z]{1,4}[0-9]{1,4}$` (e.g. `S45`), or digits only `^[0-9]{1,4}$` (e.g. `45`). Restored after
  an HA restart.
- Matching, like the site: a ticket in the API matches if it equals the input, or, when the input is
  digits only, if its digits equal the input (leading zeros ignored). If several distinct tickets
  match (e.g. `S19` and `SLM19`), use the one with the fewest people ahead; the README tells users
  to type the full ticket to avoid this.
- Ticket status, computed on every update:
  - `none`: no ticket entered;
  - `waiting`: ticket is in at least one doctor's `attente`;
  - `in_consultation`: ticket equals a doctor's `en_cours`;
  - `not_found`: ticket entered but in no queue (typo, or not yet registered).
- **Auto-clear:** the ticket is cleared only when it was seen (`waiting` or `in_consultation`) in an
  earlier update **and** the current update is a successful response with a non-empty
  `listeattente` in which the ticket no longer appears **and** every doctor whose queue (or
  `en_cours`) held the ticket last time is still listed. A failed update, an empty `listeattente`
  (closed centre, glitch) or a doctor dropping out of the list never clears it. A ticket that was never seen stays `not_found` and is
  never cleared automatically.
- Seen-state is kept in memory; after a restart the ticket is restored but "seen" starts false (so it
  can't be cleared until seen again). Acceptable.

### People ahead
- For each doctor whose `attente` contains the ticket, the ticket's index in that list (0-based) is
  the number of people ahead in that queue. **People ahead = the minimum over those doctors.**
- `in_consultation` → 0. `none`/`not_found` → unknown.

### Estimated call time (ETA)
Time until called ≈ `(people_ahead + 1) × minutes_per_call`, where `people_ahead + 1` is the number
of calls that must happen before (and including) ours. Published as a timestamp.

`minutes_per_call` is **observed**: the coordinator records a "call" each time a doctor's
`en_cours` changes to a different ticket (not `"0"`/empty), timestamped, in memory. Over the last
60 minutes, counting only the doctors whose queue contains the ticket:
`minutes_per_call = window_minutes / calls`, with `window_minutes = min(60, minutes since first
observation)`. Used only if there were **≥ 3 calls** in the window; otherwise the ETA is unknown.

No historical fallback in v1: the affluence data gives arrival rates, not call rates, so it can't
give a sound estimate. Since HA polls all day, the ETA is only unknown for the first calls after an
HA restart or the centre's opening (a few minutes with 3 doctors). The site's own heuristic
(`clamp(5, 25, …)` around `tempsAttenteEstime`, default 12 min) was also considered and rejected:
it relies on fields that are often `N/A` or wrong (`nb_medecin_co`).

`in_consultation` → ETA unknown (already called). The ETA is recomputed on each update and when the
ticket changes.

### Entities
One device per entry: name = entry title, `entry_type = DeviceEntryType.SERVICE`,
manufacturer "Centres Médicaux 7/7" (as a data source label). `has_entity_name = True`, names from
`translation_key`, icons from `icons.json`. `unique_id = "<centre_id>_<key>"`.

| Key | Platform | Value | Class / notes |
|---|---|---|---|
| `waiting` | sensor | `enAttente` (int) | `state_class: measurement`, no unit |
| `doctors` | sensor | `len(listeattente)` (more reliable than `nb_medecin_co`) | `measurement` |
| `in_consultation` | sensor | `en_cours` values, `", "`-joined (e.g. `S23, S24, S26`) | text |
| `my_ticket` | text | user input | see lifecycle; stays available when the API is down |
| `ticket_status` | sensor | `none` / `waiting` / `in_consultation` / `not_found` | `device_class: enum`, translated states |
| `people_ahead` | sensor | int or unknown | `measurement` |
| `estimated_call_time` | sensor | datetime or unknown | `device_class: timestamp` |
| `site_estimated_time` | sensor | `tempsAttenteEstime` as today's time in Europe/Paris, unknown if `N/A` | `timestamp`, **disabled by default** |

Translations: `en` and `fr`.

### Diagnostics
Config entry diagnostics: last `GET /centres/{id}` payload, recorded calls in the window, ticket
state, `minutes_per_call` (or why it is unknown). No redaction needed (no personal data; doctor names are public).

## Tech stack

Same as `~/Projects/ha-swile` (the author's other integration):
- Python 3.14, HA custom integration: `config_flow`, `DataUpdateCoordinator` (with `config_entry`),
  `entry.runtime_data`, `aiohttp` via `async_get_clientsession(hass)` injected into the client.
  `requirements: []`.
- `api.py` has no `homeassistant` imports (so it can become a PyPI library later if needed).
- Dev: `uv`, `ruff`, `mypy --strict`, `pytest`, `pytest-homeassistant` pinned to the dev HA version
  (https://contributors.home-assistant.io/marketplace/guides/testing/), `pytest-cov`.
- Dev HA: `docker compose up` like ha-swile.
- CI (GitHub Actions on push/PR/nightly): `home-assistant/actions/hassfest`, `hacs/action`
  (category `integration`), ruff + mypy + pytest.

## Project structure

```
ha-permanences7-7/
  custom_components/permanences_7_7/
    __init__.py         setup/unload entry, runtime_data
    manifest.json       domain, name, codeowners @ahivert, config_flow, documentation,
                        integration_type "service", iot_class "cloud_polling", issue_tracker,
                        requirements [], version
    api.py              client + typed models + errors (no HA imports)
    coordinator.py      polling, call history
    ticket.py           pure functions: ticket input, status, people ahead, ETA (no HA imports)
    calls.py            call tracker: observed calls, minutes per call (no HA imports)
    entity.py           base entity (device info, unique id)
    sensor.py, text.py
    config_flow.py
    diagnostics.py
    const.py
    translations/en.json, translations/fr.json, icons.json   (no strings.json: core only)
    quality_scale.yaml  status of every rule (done / exempt + reason)
    brand/icon.png, icon@2x.png   generic icon (not the centre's logo)
  tests/                fixtures = real responses captured 2026-12-16 (doctor names replaced)
  .github/workflows/    validate.yml (hassfest + HACS), tests.yml
  hacs.json             name, homeassistant min version
  README.md, LICENSE (MIT), pyproject.toml, docker-compose.yaml, dev/configuration.yaml, SPEC.md
```

## Quality scale target

All rules that apply, up to Gold, plus Platinum's `inject-websession`, `strict-typing`,
`async-dependency` (rules: https://contributors.home-assistant.io/core/quality-scale/rules/).
Exempt, with the reason recorded in `quality_scale.yaml`:
- `reauthentication-flow`: no authentication.
- `discovery`, `discovery-update-info`: cloud service, nothing to discover.
- `reconfiguration-flow`: the only setting is the centre, which is the entry's identity; another
  centre = another entry.
- `dynamic-devices`, `stale-devices`: one fixed device per entry.
- `action-setup`, `action-exceptions`, `docs-actions`: no service actions.
- `repair-issues`: nothing the user can fix.
- `dependency-transparency`: no external dependency (client lives in the package).

Test coverage ≥ 95% (Silver `test-coverage`), config flow fully covered.

## Documentation (README)

Description and disclaimer, install via HACS (custom repository, then default list later) and
manually, setup, entities table, how the ETA is computed and its limits, example automation
("notify when 5 or fewer people ahead"), troubleshooting (diagnostics, debug logs), removal.

## Publication

GitHub repo `ahivert/ha-permanences7-7`, MIT. GitHub **releases** (not only tags) drive HACS
versions. Submitting to the HACS default list (PR to `hacs/default`) is a later, separate step.
No commit or push without the author's explicit request.

## Approaches considered

- **A. Custom integration, API client inside the package (chosen by the author).** One repo, simplest
  to maintain, HACS-installable now. Moving to core later would need the client split into a PyPI
  library: a small refactor, made easy by `api.py` / `queue.py` having no HA imports.
- B. Client published on PyPI from the start: core-ready, but two repos and a release process for an
  unofficial API that may change. Rejected as premature.
- C. Start from `ludeeus/integration_blueprint`: fast start, but lots of sample code to remove;
  ha-swile already gives the author's own skeleton. Rejected.

## Calls made by the builder (author to check)

- Domain `permanences_7_7`, repo `ha-permanences7-7` (same name as the website; the domain keeps
  underscores because HA domains cannot contain `-`, and `77` alone reads like the Seine-et-Marne
  département).
- Polling every 2 minutes; ETA window 60 minutes, minimum 3 calls; **no fallback** (ETA unknown
  until 3 calls were seen). This replaces the "historical averages" fallback mentioned earlier in
  the discussion: that data turned out to be arrival rates, unusable for an ETA.
- Digits-only ticket input accepted, matched like the site does.
- Auto-clear rule for the ticket (above).
- Generic brand icon instead of the centre's logo; doctor names replaced in test fixtures.
- `site_estimated_time` exposed but disabled by default.
