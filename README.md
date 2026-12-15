<p align="center"><img src="images/logo.png" alt="Room Heating Schedule" width="420"></p>

# Room Heating Schedule

A Home Assistant integration that gives every room one "brain". It looks at presence, the alarm system, time of day, room occupancy, sleep, the weather and the outdoor temperature, and picks exactly **one preset** for the room's thermostats (made for [Better Thermostat](https://github.com/KartoffelToby/better_thermostat), which keeps doing calibration and the external room sensor). The temperatures themselves stay in the thermostat's presets.

Everything is optional. A room needs only a name, a room type and a thermostat; every other feature is switched on by filling in its field.

<p align="center"><img src="images/card.png" alt="Dashboard card" width="640"></p>

## Features

- **Room types** (living room, kitchen, bathroom, bedroom, kids' room, office, hallway, guest room, basement, attic, garage, other) pre-fill the schedule and settings and suggest preset temperatures.
- **Built-in weekly schedule**, no helpers: Mon–Fri, Sat–Sun, single days. A graphical editor in the sidebar panel paints it with the mouse or finger.
- **Several heating surfaces per room:** radiator, wall heating or floor heating, also combined. A floor carries the base load and starts early; a radiator covers peaks and boosts.
- **Pre-heating** with a learned warm-up time, adjusted to the heat source and the weather forecast. **Warm-up boost** at the start of a comfort time (bathroom).
- **Learning** from presence sensors: off, suggest only, or automatic.
- **Sleep:** your own sleep helper or sensor, automatic sleep detection (presence + no activity), or fixed times.
- **Room belongs to a person:** only that room goes to eco when its owner is away.
- **Frost protection** for basement, attic and garage (optionally also with the heating off and in summer), **mould protection** from the dew point.
- **Heat source integration (read only):** gas, oil, pellet, wood with buffer tank, heat pump, district heating, electric. Heat pumps get gentler pre-heating and no boost peaks, a cold buffer stops pre-heating, faults are reported.
- **Party, guests, vacation** with return date, **child lock** switch for all thermostats of a room.
- **Notifications:** window open too long, room not getting warm, thermostat offline, battery low, heat source fault, frost protection.
- **Statistics:** heating hours per room (for long-term statistics), comfort share today, heat demand of the house.
- **Dashboard card** for the whole family and a **sidebar panel**, both shipped with the integration.

## How a room decides

The first matching rule wins:

| # | Condition | Result |
|---|-----------|--------|
| 1 | Room automation switched off | leave alone |
| 2 | Window open (contact or Better Thermostat's own detection) | leave alone, Better Thermostat pauses |
| 3 | Room below its frost temperature | heat to frost temperature + 1 K (with the heating off only if allowed) |
| 4 | Window open, detected by a temperature drop (optional) | radiators off for 15 min, floor heating unchanged |
| 5 | Heating mode **Off** | thermostat off |
| 6 | Summer: 24 h mean outdoor temperature ≥ threshold | thermostat off (weekly valve exercise optional) |
| 7 | Heating mode **Vacation** | Away (ends automatically before the return date) |
| 8 | Boost button | Boost |
| 9 | Manual change or − / + on the card | leave alone (card: 2 hours) |
| 10 | Alarm armed away, or nobody home | Away |
| 11 | The room's owner is away (and no guests) | Eco |
| 12 | Alarm in night mode | Sleep |
| 13 | Asleep (sleep helper or detection) | Sleep, Comfort shortly before the learned wake-up time |
| 14 | Guests in the room / party in a party room | Comfort |
| 15 | Between fixed bedtime and wake-up time | Sleep |
| 16 | Comfort time, room empty and "comfort only with presence" | Eco |
| 17 | First minutes of a comfort time with warm-up boost | Boost (radiators), Comfort (floor) |
| 18 | Pre-heat phase / comfort time | Comfort |
| 19 | Someone in the room outside comfort times | Activity |
| 20 | Otherwise | Home (floor heating starts comfort earlier) |

With mould risk, Away and Sleep are raised to Eco.

### Presets (roles)

The integration uses Better Thermostat's presets as they are meant:

| Role | Better Thermostat preset | Used for |
|---|---|---|
| Comfort | `comfort` | comfort times, pre-heating, guests, party |
| Home | `home` | base temperature while people are home |
| Activity | `activity` | someone in the room outside comfort times |
| Eco | `eco` | room empty during a comfort time, owner away, mould minimum |
| Sleep | `sleep` | asleep, bedtime, alarm night mode |
| Away | `away` | nobody home, vacation |
| Boost | `boost` | Boost button, warm-up boost |

Thermostats without `home` / `activity` use `eco` / `comfort` instead. The names can be changed per room.

### Summer switch-off

By default each room uses the **Outdoor Temperature Threshold** of its Better Thermostat (compared with the 24 h outdoor mean). Rooms whose thermostat has no threshold use the house threshold.

## Installation (HACS)

1. HACS → ⋮ → **Custom repositories** → add `https://github.com/edethio/ha-room-heating-schedule`, category **Integration**.
2. Download **Room Heating Schedule** and restart Home Assistant.
3. Settings → Devices & services → **Add integration** → *Room Heating Schedule*.

The icon shows from Home Assistant 2026.3 on (it ships in the integration's `brand/` folder).

## Setup

1. **House** (editable later under *Configure*): alarm entity, people, motion sensors, outdoor temperature, weather forecast, summer threshold, valve exercise, sidebar panel. Collapsed sections: **Heat source** (type and optional entities for burner, flow, fault, buffer tank, hot water) and **Notifications**.
2. **Rooms:** press **Add room**.
   - Page 1: name, room type, Better Thermostat entity, heated by (radiator, wall heating, floor heating).
   - Page 2, pre-filled for the room type: schedule, pre-heating, warm-up boost; presence, sleep helper, sleep detection; additional floor heating, child locks, owner, sunny room, party room; frost and mould protection; windows and humidity; preset names.
3. The integration starts in **Dry run**: it calculates everything but touches no thermostat. Watch each room's *Status* for a day, then switch Dry run off.

Schedules are written as `06:00-08:00, 18:30-22:00`; a single `-` for a day means no comfort time that day.

## Dashboard card and panel

**Card:** edit a dashboard → **Add card** → **Room Heating**. Each room shows the temperature, a short status, one hint icon and **− / +**. A change holds for two hours, then the schedule takes over again. Tapping a room opens details (today's plan, Boost, Back to auto, Guests, week schedule).

```yaml
type: custom:room-heating-card
title: Heizung       # optional
rooms:               # optional: status sensors in the wanted order
  - sensor.bad_status
columns: 3           # optional
show_house: true     # optional: heating mode on top
```

**Panel:** *Heating* in the sidebar: all rooms, house status (party, heat source, heat demand, vacation) and the graphical week schedule.

<p align="center"><img src="images/panel.png" alt="Sidebar panel" width="640"></p>

## Actions

- `room_heating_schedule.set_temperature`: target for all heating surfaces of a room, for a while (default 120 min).
- `room_heating_schedule.set_schedule`: comfort times of a room (`weekdays`, `weekend`, `mon` … `sun`).

## Kurz auf Deutsch

- Rollen = BT-Presets: Komfort (Komfortzeit), Zu Hause (Grundtemperatur), Aktivität (jemand im Raum außerhalb der Komfortzeit), Eco (Raum leer / Bewohner weg), Schlafen, Abwesend, Boost.
- Die Sommerabschaltung nutzt pro Raum die **Outdoor Temperature Threshold** aus Better Thermostat.
- Jeder Raum wählt genau **ein Preset** von Better Thermostat; Kalibrierung und externer Sensor bleiben in BT. Alles außer Name, Raumtyp und Thermostat ist optional.
- **Raumtypen** inkl. Keller, Dachboden, Garage füllen Zeitplan und Einstellungen vor und schlagen Temperaturen vor.
- **Heizflächen:** Heizkörper, Wandheizung, Fußbodenheizung, auch gemischt. Der Boden trägt die Grundlast und startet früher, der Heizkörper übernimmt Spitzen.
- **Wärmeerzeuger** (nur lesen): Gas, Öl, Pellet, Scheitholz mit Puffer, Wärmepumpe, Fernwärme, Strom. Verhalten passt sich an, Störungen werden gemeldet.
- **Frostschutz** (wahlweise auch bei Heizung aus und im Sommer), **Schimmelschutz** über den Taupunkt, **Benachrichtigungen**.
- **Schlaf** über eigenen Helfer, automatische Erkennung oder feste Zeiten; **Zimmer gehört Person**; **Party**, **Gäste**, **Urlaub** mit Rückkehrdatum, **Kindersicherung**.
- **Karte** für die Familie mit − / + (gilt 2 Stunden) und **Seitenleisten-Panel** mit grafischem Wochenplan.
- Startet im **Testmodus**: erst beobachten, dann ausschalten.

## Development

```bash
pip install pytest-homeassistant-custom-component ruff
ruff check custom_components tests
pytest
```
