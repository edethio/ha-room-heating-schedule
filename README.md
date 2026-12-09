# Room Heating Schedule

A Home Assistant integration that gives every room one "brain". The brain looks at presence, the alarm system, time of day, room occupancy and the outdoor temperature, and picks exactly **one preset** for the room's thermostat (made for [Better Thermostat](https://github.com/KartoffelToby/better_thermostat)). The temperatures themselves stay in the thermostat's presets.

Manual changes always win for a while: if someone turns a thermostat up, the room is left alone until its next schedule change (at most a few hours), then returns to automatic.

## How a room decides

The first matching rule wins:

| # | Condition | Result |
|---|-----------|--------|
| 1 | Room automation switched off | leave alone |
| 2 | Window open (window contact or Better Thermostat's own detection) | leave alone, Better Thermostat pauses |
| 3 | Heating mode **Off** | thermostat off |
| 4 | Summer: 24 h mean outdoor temperature ≥ threshold | thermostat off |
| 5 | Heating mode **Vacation** | Away |
| 6 | Boost button pressed | Boost (for the boost time) |
| 7 | Manual change active | leave alone |
| 8 | Alarm armed away, or nobody home | Away |
| 9 | Alarm in night mode | Sleep |
| 10 | Between the room's bedtime and wake-up time | Sleep |
| 11 | Comfort schedule on, room occupied (or no presence sensor) | Comfort |
| 12 | Comfort schedule on, room empty | Eco |
| 13 | Otherwise | Eco |

**Someone is home** when any selected person is `home`, or a selected motion sensor saw motion recently. The house only switches to away after nobody has been home for the away delay (default 15 min). Leaving, arriving, going to bed, and changing the heating mode end all manual holds.

## Installation (HACS)

1. HACS → ⋮ → **Custom repositories** → add `https://github.com/edethio/ha-room-heating-schedule`, category **Integration**.
2. Download **Room Heating Schedule** and restart Home Assistant.
3. Settings → Devices & services → **Add integration** → *Room Heating Schedule*.

Manual install: copy `custom_components/room_heating_schedule` into your `/config/custom_components/` and restart.

## Setup

1. **House** (first screen, editable later under *Configure*): alarm entity and which of its states mean away/night, people, motion sensors, outdoor temperature sensor, summer threshold.
2. **Rooms**: on the integration page press **Add room** for each room. Pick:
   - the Better Thermostat entity (required),
   - a comfort schedule (a `schedule` helper works best: on = comfort, off = eco),
   - bedtime and wake-up time (optional),
   - presence sensors and window contacts (optional),
   - preset names, only if your thermostat calls them differently.
3. The integration starts in **Dry run** (`switch.<house>_dry_run` on): it calculates everything but never touches a thermostat. Watch each room's *Status* sensor for a day or two, then switch Dry run off.

## Entities

**House:** Heating mode (Automatic / Vacation / Off), Dry run, House state (home / away / night), Heating season, Outdoor temperature 24 h mean, *All rooms back to auto* button.

**Each room:** Status (why the room is where it is), Preset (what the brain wants), Back to auto at (end of a manual change or boost), Manual change, Occupied (with presence sensors), Automatic switch, *Back to auto* and *Boost* buttons.

## Dashboard example (Mushroom)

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

- Jeder Raum bekommt ein Gehirn, das genau **ein Preset** von Better Thermostat wählt. Die Temperaturen pflegst du weiter in den Presets.
- Manuelle Änderungen (am Thermostat oder auf dem Dashboard) gelten bis zum nächsten Wechsel im Zeitplan, höchstens die eingestellte Zeit. *Zurück auf Automatik* beendet sie sofort.
- Startet im **Testmodus**: erst beobachten, dann ausschalten.
- Abwesenheit: Personen + Bewegungsmelder, Alarmanlage hat Vorrang (Abwesend → Abwesend, Nacht → Schlafen).

## Development

```bash
pip install pytest-homeassistant-custom-component ruff
ruff check custom_components tests
pytest
```
