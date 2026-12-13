# Room Heating Schedule

A Home Assistant integration that gives every room one "brain". The brain looks at presence, the alarm system, time of day, room occupancy and the outdoor temperature, and picks exactly **one preset** for the room's thermostat (made for [Better Thermostat](https://github.com/KartoffelToby/better_thermostat)). The temperatures themselves stay in the thermostat's presets.

Manual changes always win for a while: if someone turns a thermostat up, the room is left alone until its next schedule change (at most a few hours), then returns to automatic.

## How a room decides

The first matching rule wins:

| # | Condition | Result |
|---|-----------|--------|
| 1 | Room automation switched off | leave alone |
| 2 | Window open (window contact or Better Thermostat's own detection) | leave alone, Better Thermostat pauses |
| 3 | Window open, detected by a temperature drop (optional) | thermostat off for 15 min |
| 4 | Heating mode **Off** | thermostat off |
| 5 | Summer: 24 h mean outdoor temperature ≥ threshold | thermostat off (weekly valve exercise optional) |
| 6 | Heating mode **Vacation** | Away (ends automatically before the return date) |
| 7 | Boost button pressed | Boost (for the boost time) |
| 8 | Manual change active | leave alone |
| 9 | Alarm armed away, or nobody home | Away |
| 10 | Alarm in night mode | Sleep |
| 11 | Somebody asleep in the room (sleep detection) | Sleep, Comfort shortly before the learned wake-up time |
| 12 | Between the fixed bedtime and wake-up time (without sleep detection) | Sleep |
| 13 | Comfort time, room empty and "comfort only with presence" | Eco |
| 14 | First minutes of a comfort time with a warm-up boost | Boost |
| 15 | Pre-heat phase before a comfort time | Comfort |
| 16 | Comfort time (fixed or learned plan) | Comfort |
| 17 | Otherwise | Eco |

**Someone is home** when any selected person is `home`, or a selected motion sensor saw motion recently. The house only switches to away after nobody has been home for the away delay (default 15 min). Leaving, arriving, going to bed, and changing the heating mode end all manual holds.

## Installation (HACS)

1. HACS → ⋮ → **Custom repositories** → add `https://github.com/edethio/ha-room-heating-schedule`, category **Integration**.
2. Download **Room Heating Schedule** and restart Home Assistant.
3. Settings → Devices & services → **Add integration** → *Room Heating Schedule*.

Manual install: copy `custom_components/room_heating_schedule` into your `/config/custom_components/` and restart.

## Setup

1. **House** (first screen, editable later under *Configure*): alarm entity and which of its states mean away/night, people, motion sensors, outdoor temperature sensor, summer threshold, weekly valve exercise.
2. **Rooms**: on the integration page press **Add room**. Two pages:
   - **Basics:** name, **room type** (living room, kitchen, bathroom, bedroom, kids' room, office, hallway, guest room, other) and the Better Thermostat entity.
   - **Details**, pre-filled for the room type: the comfort times (*Mon–Fri* and *Sat–Sun*, optionally single days), pre-heating, warm-up boost, presence sensors, sleep detection, window and humidity, preset names. The page also shows suggested temperatures for the room type's presets.
   No helpers are needed. An existing `schedule` helper can still be used instead of the built-in times.
3. The integration starts in **Dry run** (`switch.<house>_dry_run` on): it calculates everything but never touches a thermostat. Watch each room's *Status* sensor for a day or two, then switch Dry run off.

Schedules are written as `06:00-08:00, 18:30-22:00`. A block past midnight (`23:00-01:00`) is allowed.

### Pre-heating and warm-up boost

With **pre-heat** on, the room learns how long it needs from eco to comfort (sensor *Warm-up time*) and starts that much earlier, so it is warm when the comfort time begins. A **warm-up boost** uses the boost preset for the first minutes, ideal for the bathroom in the morning and after the evening shower.

### Learning (per room, needs a presence sensor)

Select *Learning*: **Off**, **Suggest only** or **Automatic**. The room records per weekday and quarter hour how likely it is used. After two weeks of a weekday the learned plan is shown (suggest) or used instead of the fixed times (automatic). *Adopt learned schedule* copies it into the room's settings. Learning also records typical bedtimes and wake-up times for sleep detection.

### Sleep sensor or helper (per room)

Already know when someone sleeps, e.g. from your own automation that sets a helper? Pick it as **Sleep sensor or helper** in the room's *Presence and sleep* section. While it shows one of the *states that mean "asleep"* (default `on`; for a dropdown helper e.g. `Schlafen`) the room uses its sleep preset. Fixed bedtimes are then ignored. It can be combined with the automatic detection below: the room sleeps if either says so.

### Sleep detection (per room, needs a presence sensor)

*Asleep* turns on when someone is in the room, none of the activity entities (lights, TV, …) is on for 20 minutes, and the time lies within the plausible sleep hours (19:00–11:00 by default). The room then uses its sleep preset; the first light or leaving the room ends it. Switch it with *Sleep detection*. With learning on, the room warms up shortly before the learned wake-up time.

## Dashboard card

The integration ships its own card, no extra download needed. Edit a dashboard → **Add card** → search for **Room Heating**. Without options it shows the heating mode and all rooms:

```yaml
type: custom:room-heating-card
title: Heizung       # optional
rooms:               # optional: status sensors in the wanted order
  - sensor.bad_status
  - sensor.wohnzimmer_status
columns: 2           # optional
show_house: true     # optional
```

Each room shows the current and target temperature, why it is where it is, today's plan as a timeline (hatched = pre-heating, dashed = learned suggestion), and buttons for Boost, Back to auto and editing the schedule. It follows your theme's colours. If the card does not appear after updating, reload the browser once (cache).

The `room_heating_schedule.set_schedule` action changes a room's times from automations too.

## Dashboard example with Mushroom cards

```yaml
type: vertical-stack
cards:
  - type: custom:mushroom-select-card
    entity: select.heizung_heating_mode
  - type: thermostat
    entity: climate.thimo
  - type: custom:mushroom-template-card
    primary: "{{ states('sensor.thimo_status') | replace('_', ' ') }}"
    secondary: >-
      {% set t = states('sensor.thimo_back_to_auto_at') %}
      {{ 'Automatic again at ' ~ as_timestamp(t) | timestamp_custom('%H:%M') if t not in ['unknown', 'unavailable'] else '' }}
    icon: mdi:radiator
  - type: horizontal-stack
    cards:
      - type: custom:mushroom-entity-card
        entity: button.thimo_boost
        tap_action: { action: toggle }
      - type: custom:mushroom-entity-card
        entity: button.thimo_back_to_auto
        tap_action: { action: toggle }
```

Tip: put the *Status* sensor on the card with its translated name (it follows your Home Assistant language, German and English included).

## Kurz auf Deutsch

- Jeder Raum bekommt ein Gehirn, das genau **ein Preset** von Better Thermostat wählt. Die Temperaturen pflegst du weiter in den Presets, die Integration schlägt pro Raumtyp passende Werte vor.
- **Raum anlegen:** Name, Raumtyp, Thermostat. Auf der zweiten Seite sind Zeitplan und Einstellungen für den Raumtyp vorausgefüllt (z. B. Bad: Wärmeschub morgens und abends). Keine Helfer nötig.
- **Vorheizen:** Der Raum lernt seine Aufheizzeit und ist zu Beginn der Komfortzeit warm.
- **Lernmodus** (Aus / Nur vorschlagen / Automatisch): lernt über den Präsenzmelder, wann der Raum genutzt wird.
- **Eigener Schlafsensor:** Ein Helfer (z. B. von deiner Automation gesetzt) schaltet den Raum auf Schlafen, auch ein Auswahl-Helfer mit Option „Schlafen“.
- **Schlaferkennung:** Präsenz + keine Aktivität (Licht, TV) + Schlafzeitfenster = schläft. Ersetzt feste Schlafenszeiten und ist pro Raum schaltbar.
- **Extras:** Fenster-offen über Temperatursturz, Lüften-Hinweis über Luftfeuchte, Urlaub mit Rückkehrdatum, Ventilschutz im Sommer, Wärmebedarf fürs Haus.
- **Dashboard:** Karte „Room Heating“ direkt im Kartendialog auswählen.
- Manuelle Änderungen gelten bis zum nächsten Wechsel im Zeitplan, höchstens die eingestellte Zeit. *Zurück auf Automatik* beendet sie sofort.
- Startet im **Testmodus**: erst beobachten, dann ausschalten.

## Development

```bash
pip install pytest-homeassistant-custom-component ruff
ruff check custom_components tests
pytest
```
