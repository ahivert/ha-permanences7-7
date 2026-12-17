# Centres Médicaux 7/7 for Home Assistant (unofficial)

Home Assistant integration that shows the live waiting queue of a
[Centres Médicaux 7/7](https://permanences7-7.fr) walk-in medical centre. Take a paper ticket at
the kiosk, type its number in Home Assistant, go home, and get told when to come back.

> **Unofficial.** This project is not affiliated with, endorsed by or supported by Centres Médicaux
> 7/7. It uses the public JSON API behind the centre's website, which is private and may change or
> break at any time.

## What you get

- The number of patients waiting at a centre (handy before taking a ticket).
- Once you enter your ticket: your status, how many people are ahead of you, and an estimated
  time at which your ticket will be called.
- All of it as entities, so you can use them in dashboards and automations.

Data comes from the site's API and is refreshed every 2 minutes (one request per centre).
Several centres can be added, each with its own device.

## Installation

### HACS (custom repository)

1. In HACS, open the menu (three dots) and choose **Custom repositories**.
2. Add `https://github.com/ahivert/ha-permanences7-7` with category **Integration**.
3. Search for "Centres Médicaux 7/7", download it, and restart Home Assistant.

### Manual

1. Copy the `custom_components/permanences_7_7` folder of this repository into the
   `custom_components` folder of your Home Assistant configuration.
2. Restart Home Assistant.

## Setup

1. Go to **Settings > Devices & services > Add integration** and search for
   "Centres Médicaux 7/7".
2. Pick your centre in the list (the list is loaded from the site and can take a few seconds).
3. Repeat to follow another centre. A centre can be added only once.

There is no other setting. A device named "Centre médical <name>" is created, with the entities
below. The examples use the Chantepie centre.

## Entities

Entity IDs are built from the entity names in your Home Assistant language at setup time. The IDs
below are the ones you get with Home Assistant in English; in French, for example, the waiting-count
sensor becomes `sensor.centre_medical_chantepie_patients_en_attente`. Check the device page for
yours, and adapt the example automation below.

| Entity | Description |
|---|---|
| `sensor.centre_medical_chantepie_patients_waiting` | Number of distinct tickets waiting. |
| `sensor.centre_medical_chantepie_doctors` | Number of doctors currently working. |
| `sensor.centre_medical_chantepie_in_consultation` | Tickets in consultation, e.g. `S23, S24, S26`. |
| `text.centre_medical_chantepie_my_ticket` | Your ticket number. You type it here. |
| `sensor.centre_medical_chantepie_ticket_status` | `none`, `waiting`, `in_consultation` or `not_found`. |
| `sensor.centre_medical_chantepie_people_ahead` | People ahead of you (unknown without a ticket). |
| `sensor.centre_medical_chantepie_estimated_call_time` | Estimated time your ticket is called. |
| `sensor.centre_medical_chantepie_site_estimated_time` | The site's own estimated time. Disabled by default. |

If the service cannot be reached when Home Assistant starts, the integration keeps retrying its
setup, and the entities (including My ticket) appear once the service answers.

All sensors become unavailable while the service cannot be reached. The "My ticket" entity stays
available, since it holds your own input.

## Using "My ticket"

Type your ticket in the **My ticket** text entity. Spaces are ignored and case does not matter.

- **Type the full ticket (e.g. `S45`).** Digits only (e.g. `45`) also works, like on the site, but
  if two tickets share the same digits (e.g. `S19` and `SLM19`) the one with the fewest people ahead
  is used. The full ticket avoids that ambiguity.
- The ticket is kept across Home Assistant restarts. If it was called while Home Assistant was
  down, it is no longer in the queue and will not clear itself: clear **My ticket** by hand.
- `ticket_status` is `waiting` while you are in a queue, `in_consultation` once a doctor calls you,
  and `not_found` if the ticket is in no queue (typo, or not registered yet).
- **Automatic clear.** The ticket is cleared on its own once you have been seen in the queue and
  then disappear from it. It is never cleared on an API error, when the centre returns an empty
  queue, when a doctor drops out of the list, or if the number was never found in the first
  place (a typo stays `not_found` until you fix it).

### People ahead

Some tickets are shared and appear in every doctor's queue (e.g. `S45`); others are specific to one
doctor (e.g. `SLM19`) and appear only in that doctor's queue. People ahead is counted in each queue
that holds your ticket, and the smallest number is kept. Ticket numbers wrap around, so only the
order in the queue is used, never the numbers.

## How the estimated call time works

The estimate is `(people ahead + 1) x minutes per call`. Minutes per call is **observed**: the
integration records each time a doctor starts with a new ticket, and looks at the last 60 minutes
(counting only the doctors whose queue holds your ticket).

Limits:

- **The estimate is unknown until 3 calls have been seen.** This happens right after a Home
  Assistant restart or at the centre's opening, and usually lasts a few minutes.
- It is unknown once you are in consultation.
- It assumes the pace of the last hour continues. A doctor taking a break or a long consultation
  will shift your real call time.
- It is only an estimate: do not arrive at the last minute.

## Example automation

Notify when 5 or fewer people are ahead of you. Replace `notify.notify` with your mobile app
notify service (for example `notify.mobile_app_my_phone`).

```yaml
alias: Medical centre, my turn is close
mode: single
triggers:
  - trigger: numeric_state
    entity_id: sensor.centre_medical_chantepie_people_ahead
    below: 6
conditions:
  - condition: state
    entity_id: sensor.centre_medical_chantepie_ticket_status
    state: waiting
actions:
  - action: notify.notify
    data:
      title: Medical centre
      message: "5 people or fewer ahead of you. Time to head back."
```

## Troubleshooting

- **Download diagnostics:** Settings > Devices & services > Centres Médicaux 7/7 > the three dots
  next to the centre > **Download diagnostics**. It contains the last API response, the recorded
  calls and the ticket state. It contains no personal data beyond the ticket number you typed.
- **Debug logs:** add this to `configuration.yaml` and restart, or enable debug logging from the
  integration page.

  ```yaml
  logger:
    logs:
      custom_components.permanences_7_7: debug
  ```
- **Everything is unavailable:** the service may be down or its API may have changed. The error is
  logged once; polling retries every 2 minutes. Open an issue if it lasts.
- **Estimated call time is unknown:** see the limits above.

## Removal

1. Go to **Settings > Devices & services**, open Centres Médicaux 7/7, and delete the centre entry
   (three dots > **Delete**). Repeat for each centre.
2. Remove the integration through HACS (or delete the `custom_components/permanences_7_7` folder),
   then restart Home Assistant.

## Licence

MIT, see [LICENSE](LICENSE).
