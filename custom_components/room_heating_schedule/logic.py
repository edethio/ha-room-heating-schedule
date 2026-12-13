"""Pure decision logic for Room Heating Schedule.

Nothing in this module touches Home Assistant, so every rule can be unit
tested in isolation. The controllers in ``controller.py`` collect
the inputs from Home Assistant and feed them into these functions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from enum import StrEnum


class Preset(StrEnum):
    """Logical presets the room brain can ask for."""

    COMFORT = "comfort"
    ECO = "eco"
    SLEEP = "sleep"
    AWAY = "away"
    BOOST = "boost"
    OFF = "off"


class Reason(StrEnum):
    """Why a room ended up with its current decision."""

    DISABLED = "disabled"
    WINDOW_OPEN = "window_open"
    WINDOW_DROP = "window_drop"
    HEATING_OFF = "heating_off"
    VALVE_EXERCISE = "valve_exercise"
    SUMMER = "summer"
    VACATION = "vacation"
    BOOST = "boost"
    MANUAL = "manual"
    HOUSE_AWAY = "house_away"
    HOUSE_NIGHT = "house_night"
    BEDTIME = "bedtime"
    ASLEEP = "asleep"
    WAKE_PREHEAT = "wake_preheat"
    START_BOOST = "start_boost"
    PREHEAT = "preheat"
    COMFORT_TIME = "comfort_time"
    LEARNED_COMFORT = "learned_comfort"
    ROOM_EMPTY = "room_empty"
    ECO_TIME = "eco_time"


class HouseState(StrEnum):
    """Overall state of the house."""

    HOME = "home"
    AWAY = "away"
    NIGHT = "night"


class HeatingMode(StrEnum):
    """Global heating mode chosen by the family."""

    AUTO = "auto"
    VACATION = "vacation"
    OFF = "off"


@dataclass(frozen=True, slots=True)
class RoomInputs:
    """Everything the room brain needs for one decision."""

    enabled: bool
    window_open: bool
    heating_mode: HeatingMode
    heating_season: bool
    house_state: HouseState
    boost_active: bool
    hold_active: bool
    in_sleep_window: bool
    comfort_time: bool
    has_occupancy: bool
    occupied: bool
    # v0.2 additions, all with neutral defaults
    asleep: bool = False
    wake_preheat: bool = False
    preheating: bool = False
    start_boost: bool = False
    learned_plan: bool = False
    comfort_needs_presence: bool = True
    window_drop: bool = False
    valve_exercise: bool = False


@dataclass(frozen=True, slots=True)
class Decision:
    """Result of the room brain.

    ``preset`` is ``None`` when the room must be left alone (disabled, window
    open, manual hold).
    """

    preset: Preset | None
    reason: Reason


def decide(i: RoomInputs) -> Decision:
    """Pick exactly one preset for a room. The first matching rule wins."""
    if not i.enabled:
        return Decision(None, Reason.DISABLED)
    if i.window_open:
        # Better Thermostat pauses the room on its own while a window is open.
        return Decision(None, Reason.WINDOW_OPEN)
    if i.window_drop:
        # Window detected by a temperature drop: Better Thermostat does not
        # know about it, so we switch the thermostat off ourselves.
        return Decision(Preset.OFF, Reason.WINDOW_DROP)
    if i.heating_mode is HeatingMode.OFF:
        return Decision(Preset.OFF, Reason.HEATING_OFF)
    if not i.heating_season:
        if i.valve_exercise:
            return Decision(Preset.BOOST, Reason.VALVE_EXERCISE)
        return Decision(Preset.OFF, Reason.SUMMER)
    if i.heating_mode is HeatingMode.VACATION:
        return Decision(Preset.AWAY, Reason.VACATION)
    if i.boost_active:
        return Decision(Preset.BOOST, Reason.BOOST)
    if i.hold_active:
        return Decision(None, Reason.MANUAL)
    if i.house_state is HouseState.AWAY:
        return Decision(Preset.AWAY, Reason.HOUSE_AWAY)
    if i.house_state is HouseState.NIGHT:
        return Decision(Preset.SLEEP, Reason.HOUSE_NIGHT)
    if i.asleep:
        if i.wake_preheat:
            return Decision(Preset.COMFORT, Reason.WAKE_PREHEAT)
        return Decision(Preset.SLEEP, Reason.ASLEEP)
    if i.in_sleep_window:
        return Decision(Preset.SLEEP, Reason.BEDTIME)
    if i.comfort_time:
        empty = i.has_occupancy and i.comfort_needs_presence and not i.occupied
        if empty and not i.preheating:
            return Decision(Preset.ECO, Reason.ROOM_EMPTY)
        if i.start_boost:
            return Decision(Preset.BOOST, Reason.START_BOOST)
        if i.preheating:
            return Decision(Preset.COMFORT, Reason.PREHEAT)
        if i.learned_plan:
            return Decision(Preset.COMFORT, Reason.LEARNED_COMFORT)
        return Decision(Preset.COMFORT, Reason.COMFORT_TIME)
    return Decision(Preset.ECO, Reason.ECO_TIME)


def house_state(
    alarm_state: str | None,
    away_states: list[str],
    night_states: list[str],
    anyone_home: bool,
) -> HouseState:
    """Combine the alarm panel and presence into one house state.

    The alarm wins: night mode means everybody is in bed, armed away means
    nobody is home, whatever the phones say.
    """
    if alarm_state is not None:
        state = alarm_state.lower()
        if state in {s.lower() for s in night_states}:
            return HouseState.NIGHT
        if state in {s.lower() for s in away_states}:
            return HouseState.AWAY
    if not anyone_home:
        return HouseState.AWAY
    return HouseState.HOME


def heating_season(
    outdoor_mean: float | None,
    currently_on: bool,
    threshold: float,
    hysteresis: float,
) -> bool:
    """Decide whether we are in heating season, with hysteresis.

    Heating switches off when the 24 h mean reaches ``threshold`` and only
    comes back once it falls below ``threshold - hysteresis``. Without data the
    current state is kept.
    """
    if outdoor_mean is None:
        return currently_on
    if currently_on:
        return outdoor_mean < threshold
    return outdoor_mean < threshold - hysteresis


def in_time_window(now: time, start: time | None, end: time | None) -> bool:
    """Return True if ``now`` lies in [start, end), wrapping past midnight."""
    if start is None or end is None or start == end:
        return False
    if start < end:
        return start <= now < end
    return now >= start or now < end


def next_occurrence(now: datetime, at: time) -> datetime:
    """Next datetime (strictly after ``now``) with the given local time."""
    candidate = now.replace(hour=at.hour, minute=at.minute, second=at.second, microsecond=0)
    if candidate <= now:
        candidate += timedelta(days=1)
    return candidate


def hold_until(
    now: datetime,
    max_hold: timedelta,
    boundaries: list[datetime | None],
) -> datetime:
    """End of a manual hold: the next schedule boundary, but at most max_hold."""
    limit = now + max_hold
    upcoming = [b for b in boundaries if b is not None and now < b < limit]
    return min(upcoming, default=limit)


def parse_time(value: str | None) -> time | None:
    """Parse "HH:MM" or "HH:MM:SS" into a time, None for empty input."""
    if not value:
        return None
    parts = [int(p) for p in str(value).split(":")]
    while len(parts) < 3:
        parts.append(0)
    return time(parts[0], parts[1], parts[2])


def rolling_mean(
    samples: list[tuple[float, float]], now_ts: float, window_s: float
) -> float | None:
    """Mean of the samples ``(timestamp, value)`` within the last window."""
    recent = [v for ts, v in samples if now_ts - ts <= window_s]
    if not recent:
        return None
    return sum(recent) / len(recent)
