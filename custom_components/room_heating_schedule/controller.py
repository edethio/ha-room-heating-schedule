"""Runtime controllers: one for the house, one per room."""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import STATE_HOME, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import (
    CALLBACK_TYPE,
    Context,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .alerts import Notifier
from .const import (
    BATTERY_LOW,
    COMMAND_GRACE,
    COMMAND_REPEAT,
    CONF_ACTIVITY_ENTITIES,
    CONF_ALARM_AWAY_STATES,
    CONF_ALARM_ENTITY,
    CONF_ALARM_NIGHT_STATES,
    CONF_AWAY_DELAY,
    CONF_BEDTIME,
    CONF_BOOST_MINUTES,
    CONF_CHILD_LOCKS,
    CONF_CLIMATE,
    CONF_COMFORT_NEEDS_PRESENCE,
    CONF_FLOOR_CLIMATES,
    CONF_FLOOR_LEAD,
    CONF_FROST_TEMP,
    CONF_FROST_WHEN_OFF,
    CONF_HEAT_SOURCE,
    CONF_HEATING_TYPE,
    CONF_HUMIDITY_LIMIT,
    CONF_HUMIDITY_SENSOR,
    CONF_MAX_HOLD,
    CONF_MOTION_SENSORS,
    CONF_MOTION_WINDOW,
    CONF_MOULD_PROTECTION,
    CONF_OCCUPANCY_SENSORS,
    CONF_OCCUPANCY_TIMEOUT,
    CONF_OUTDOOR_SENSOR,
    CONF_OWNERS,
    CONF_PARTY_ROOM,
    CONF_PERSONS,
    CONF_PLAN_DAYS,
    CONF_PLAN_WEEKDAYS,
    CONF_PLAN_WEEKEND,
    CONF_PREHEAT,
    CONF_PRESET_ACTIVITY,
    CONF_PRESET_AWAY,
    CONF_PRESET_BOOST,
    CONF_PRESET_COMFORT,
    CONF_PRESET_ECO,
    CONF_PRESET_HOME,
    CONF_PRESET_SLEEP,
    CONF_PRESETS,
    CONF_ROOM_TYPE,
    CONF_SCHEDULE,
    CONF_SLEEP_DELAY,
    CONF_SLEEP_DETECTION,
    CONF_SLEEP_EARLIEST,
    CONF_SLEEP_ENTITY,
    CONF_SLEEP_LATEST,
    CONF_SLEEP_STATES,
    CONF_SOURCE_ACTIVE,
    CONF_SOURCE_BUFFER,
    CONF_SOURCE_BUFFER_MIN,
    CONF_SOURCE_DHW,
    CONF_SOURCE_FAULT,
    CONF_SOURCE_FLOW,
    CONF_START_BOOST,
    CONF_SUMMER_FROM_BT,
    CONF_SUMMER_HYSTERESIS,
    CONF_SUMMER_THRESHOLD,
    CONF_SUN_EXPOSED,
    CONF_VALVE_EXERCISE,
    CONF_WAKEUP,
    CONF_WEATHER,
    CONF_WINDOW_ALERT,
    CONF_WINDOW_DROP,
    CONF_WINDOW_SENSORS,
    DAY_KEYS,
    DEFAULT_ALARM_AWAY_STATES,
    DEFAULT_ALARM_NIGHT_STATES,
    DEFAULT_AWAY_DELAY,
    DEFAULT_BOOST_MINUTES,
    DEFAULT_BUFFER_MIN,
    DEFAULT_FLOOR_LEAD,
    DEFAULT_HUMIDITY_LIMIT,
    DEFAULT_MAX_HOLD,
    DEFAULT_MOTION_WINDOW,
    DEFAULT_OCCUPANCY_TIMEOUT,
    DEFAULT_PREHEAT_MINUTES,
    DEFAULT_PRESETS,
    DEFAULT_SLEEP_DELAY,
    DEFAULT_SLEEP_EARLIEST,
    DEFAULT_SLEEP_LATEST,
    DEFAULT_SLEEP_STATES,
    DEFAULT_SUMMER_HYSTERESIS,
    DEFAULT_SUMMER_THRESHOLD,
    DEFAULT_TEMP_HOLD,
    DEFAULT_WINDOW_ALERT,
    DOMAIN,
    FORECAST_INTERVAL,
    FROST_HYSTERESIS,
    LEARN_AUTO,
    LEARN_MODES,
    LEARN_OFF,
    MEAN_WINDOW,
    MOULD_MARGIN,
    NOT_WARMING_AFTER,
    OFFLINE_AFTER,
    OWNER_AWAY_DELAY,
    PARTY_END_HOUR,
    PREHEAT_MAX,
    PREHEAT_MIN,
    ROOM_TEMPLATES,
    SAMPLE_INTERVAL,
    SOURCE_LEAD_FACTOR,
    SOURCE_NO_START_BOOST,
    STORAGE_VERSION,
    SUBENTRY_ROOM,
    TICK_INTERVAL,
    VACATION_RETURN_LEAD,
    VALVE_EXERCISE_HOUR,
    VALVE_EXERCISE_MINUTES,
    VALVE_EXERCISE_WEEKDAY,
    WINDOW_DROP_HOLD,
    WINDOW_DROP_KELVIN,
    WINDOW_DROP_WINDOW,
)
from .logic import (
    Decision,
    HeatingMode,
    HouseState,
    Preset,
    Reason,
    RoomInputs,
    decide,
    dew_point,
    heating_season,
    hold_until,
    house_state,
    in_time_window,
    next_occurrence,
    parse_time,
    rolling_mean,
    surface_preset,
)
from .plan import (
    Block,
    OccupancyModel,
    PlanState,
    SleepDetector,
    build_week,
    ema,
    format_blocks,
    plan_state,
    shift_night,
    temperature_drop,
    unshift_night,
)

_LOGGER = logging.getLogger(__name__)

# After a window closes, Better Thermostat restores the thermostat. Changes in
# that period must not be mistaken for a manual change.
WINDOW_GRACE = timedelta(seconds=90)

_BAD_STATES = {STATE_UNAVAILABLE, STATE_UNKNOWN}
# States of activity entities (lights, media players, switches) that mean
# somebody is awake in the room.
_ACTIVE_STATES = {STATE_ON, "playing", "buffering"}

PLAN_ENTITY = "entity"
PLAN_FIXED = "fixed"
PLAN_ALWAYS = "always"


def _as_list(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)


def _parse_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return dt_util.parse_datetime(str(value))
    except ValueError:
        return None


def _seven(value: Any) -> list[float | None]:
    if isinstance(value, list) and len(value) == 7:
        return [None if v is None else float(v) for v in value]
    return [None] * 7


def _hhmm(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


class _Listeners:
    """Tiny observer helper so entities can follow a controller."""

    def __init__(self) -> None:
        self._listeners: list[Callable[[], None]] = []

    @callback
    def async_add_listener(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        self._listeners.append(update)

        @callback
        def remove() -> None:
            if update in self._listeners:
                self._listeners.remove(update)

        return remove

    @callback
    def _notify(self) -> None:
        for update in list(self._listeners):
            update()

    @callback
    def async_notify(self) -> None:
        self._notify()


class HouseController(_Listeners):
    """Global inputs: heating mode, presence, alarm, heating season."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__()
        self.hass = hass
        self.entry = entry
        # The options flow always stores the complete house settings, so once
        # options exist they replace the initial setup data entirely.
        self.config: dict[str, Any] = dict(entry.options or entry.data)
        self.rooms: dict[str, RoomController] = {}
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self._room_data: dict[str, dict[str, Any]] = {}
        self._unsubs: list[CALLBACK_TYPE] = []

        self.heating_mode = HeatingMode.AUTO
        self.dry_run = True
        self.season_on = True
        self.outdoor_mean: float | None = None
        self._samples: list[tuple[float, float]] = []

        self.state = HouseState.HOME
        self.anyone_home = True
        self.alarm_state: str | None = None
        self._raw_home_false_since: datetime | None = None
        self._last_motion: datetime | None = None
        self.started = False
        self.vacation_until: datetime | None = None
        self.valve_exercise_now = False
        self.party_until: datetime | None = None
        self.forecast: list[tuple[datetime, float | None, str]] = []
        self._forecast_at: datetime | None = None
        self.notifier = Notifier(hass, self.config)

    # ------------------------------------------------------------ storage
    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        try:
            self.heating_mode = HeatingMode(data.get("mode", HeatingMode.AUTO))
        except ValueError:
            self.heating_mode = HeatingMode.AUTO
        self.dry_run = bool(data.get("dry_run", True))
        self.season_on = bool(data.get("season_on", True))
        self._samples = [
            (float(ts), float(v)) for ts, v in data.get("samples", [])
        ]
        self._room_data = dict(data.get("rooms", {}))
        self.vacation_until = _parse_dt(data.get("vacation_until"))
        self.party_until = _parse_dt(data.get("party_until"))

    async def async_flush(self) -> None:
        await self._store.async_save(self._data_to_save())

    def room_data(self, room_id: str) -> dict[str, Any]:
        return self._room_data.setdefault(room_id, {})

    @callback
    def async_save(self) -> None:
        self._store.async_delay_save(self._data_to_save, 2)

    def _data_to_save(self) -> dict[str, Any]:
        for room_id, room in self.rooms.items():
            self._room_data[room_id] = room.as_storage()
        # Forget rooms that were deleted.
        self._room_data = {
            k: v for k, v in self._room_data.items() if k in self.rooms
        }
        return {
            "mode": self.heating_mode.value,
            "dry_run": self.dry_run,
            "season_on": self.season_on,
            "samples": [list(s) for s in self._samples],
            "rooms": self._room_data,
            "vacation_until": (
                self.vacation_until.isoformat() if self.vacation_until else None
            ),
            "party_until": self.party_until.isoformat() if self.party_until else None,
        }

    # ----------------------------------------------------------- lifecycle
    @callback
    def async_setup_rooms(self) -> None:
        for subentry in self.entry.subentries.values():
            if subentry.subentry_type == SUBENTRY_ROOM:
                self.rooms[subentry.subentry_id] = RoomController(
                    self.hass, self, subentry
                )

    @callback
    def async_start(self) -> None:
        tracked = [
            *_as_list(self.config.get(CONF_ALARM_ENTITY)),
            *_as_list(self.config.get(CONF_PERSONS)),
            *_as_list(self.config.get(CONF_MOTION_SENSORS)),
            *_as_list(self.config.get(CONF_OUTDOOR_SENSOR)),
            *self._source_entities(),
        ]
        if tracked:
            self._unsubs.append(
                async_track_state_change_event(self.hass, tracked, self._on_input)
            )
        self._unsubs.append(
            async_track_time_interval(self.hass, self._on_tick, TICK_INTERVAL)
        )

        self._take_sample(force=True)
        self._update(initial=True)
        for room in self.rooms.values():
            room.async_start()
        self._unsubs.append(async_at_started(self.hass, self._on_started))

    @callback
    def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        for room in self.rooms.values():
            room.async_stop()

    @callback
    def _on_started(self, _hass: HomeAssistant) -> None:
        self.started = True
        self._evaluate_rooms()

    # ------------------------------------------------------------- inputs
    @callback
    def _on_input(self, event: Event[EventStateChangedData]) -> None:
        new_state = event.data["new_state"]
        if (
            new_state is not None
            and new_state.entity_id in _as_list(self.config.get(CONF_MOTION_SENSORS))
            and new_state.state == STATE_ON
        ):
            self._last_motion = dt_util.utcnow()
        self._update()

    @callback
    def _on_tick(self, _now: datetime) -> None:
        self._take_sample()
        now = dt_util.utcnow()
        if self.config.get(CONF_WEATHER) and (
            self._forecast_at is None or now - self._forecast_at >= FORECAST_INTERVAL
        ):
            self._forecast_at = now
            self.hass.async_create_task(
                self.async_update_forecast(), f"{DOMAIN} forecast"
            )
        if self.party_until is not None and now >= self.party_until:
            self.party_until = None
            self.async_save()
        for room in self.rooms.values():
            room.tick(now)
        self._update()

    def _float_state(self, entity_id: str | None) -> float | None:
        if not entity_id or (st := self.hass.states.get(entity_id)) is None:
            return None
        try:
            return float(st.state)
        except ValueError:
            return None

    @callback
    def _take_sample(self, force: bool = False) -> None:
        sensor = self.config.get(CONF_OUTDOOR_SENSOR)
        if not sensor:
            return
        now_ts = dt_util.utcnow().timestamp()
        if (
            not force
            and self._samples
            and now_ts - self._samples[-1][0] < SAMPLE_INTERVAL.total_seconds()
        ):
            return
        value = self._float_state(sensor)
        if value is None:
            return
        self._samples.append((now_ts, value))
        keep = MEAN_WINDOW.total_seconds() + SAMPLE_INTERVAL.total_seconds()
        self._samples = [s for s in self._samples if now_ts - s[0] <= keep]
        self.async_save()

    def _compute_anyone_home(self, now: datetime) -> bool:
        persons = _as_list(self.config.get(CONF_PERSONS))
        motion = _as_list(self.config.get(CONF_MOTION_SENSORS))
        if not persons and not motion:
            return True

        person_home = any(
            (st := self.hass.states.get(p)) is not None and st.state == "home"
            for p in persons
        )
        motion_recent = False
        if motion:
            if any(
                (st := self.hass.states.get(m)) is not None and st.state == STATE_ON
                for m in motion
            ):
                self._last_motion = now
            window = timedelta(
                minutes=self.config.get(CONF_MOTION_WINDOW, DEFAULT_MOTION_WINDOW)
            )
            motion_recent = (
                self._last_motion is not None and now - self._last_motion <= window
            )

        if person_home or motion_recent:
            self._raw_home_false_since = None
            return True
        if self._raw_home_false_since is None:
            self._raw_home_false_since = now
        delay = timedelta(minutes=self.config.get(CONF_AWAY_DELAY, DEFAULT_AWAY_DELAY))
        return now - self._raw_home_false_since < delay

    @callback
    def _update(self, initial: bool = False) -> None:
        now = dt_util.utcnow()

        alarm_entity = self.config.get(CONF_ALARM_ENTITY)
        self.alarm_state = None
        if alarm_entity and (st := self.hass.states.get(alarm_entity)) is not None:
            if st.state not in _BAD_STATES:
                self.alarm_state = st.state

        self.anyone_home = self._compute_anyone_home(now)
        new_state = house_state(
            self.alarm_state,
            _as_list(
                self.config.get(CONF_ALARM_AWAY_STATES, DEFAULT_ALARM_AWAY_STATES)
            ),
            _as_list(
                self.config.get(CONF_ALARM_NIGHT_STATES, DEFAULT_ALARM_NIGHT_STATES)
            ),
            self.anyone_home,
        )

        if self.config.get(CONF_OUTDOOR_SENSOR):
            self.outdoor_mean = rolling_mean(
                self._samples, now.timestamp(), MEAN_WINDOW.total_seconds()
            )
            season = heating_season(
                self.outdoor_mean,
                self.season_on,
                float(self.config.get(CONF_SUMMER_THRESHOLD, DEFAULT_SUMMER_THRESHOLD)),
                float(
                    self.config.get(CONF_SUMMER_HYSTERESIS, DEFAULT_SUMMER_HYSTERESIS)
                ),
            )
        else:
            self.outdoor_mean = None
            season = True
        if season != self.season_on:
            self.season_on = season
            self.async_save()

        local = dt_util.as_local(now)
        self.valve_exercise_now = bool(
            self.config.get(CONF_VALVE_EXERCISE)
            and not self.season_on
            and local.weekday() == VALVE_EXERCISE_WEEKDAY
            and local.hour == VALVE_EXERCISE_HOUR
            and local.minute < VALVE_EXERCISE_MINUTES
        )

        fault = self.source_fault
        self.notifier.update("source_fault", "source_fault", fault is not None, state=fault)

        if (
            self.heating_mode is HeatingMode.VACATION
            and self.vacation_until is not None
            and now >= self.vacation_until - VACATION_RETURN_LEAD
        ):
            _LOGGER.debug("Vacation ends, heating up for the return")
            self.vacation_until = None
            self.heating_mode = HeatingMode.AUTO
            for room in self.rooms.values():
                room.clear_hold(evaluate=False)
                room.clear_boost(evaluate=False)
            self.async_save()

        if new_state != self.state:
            old = self.state
            self.state = new_state
            if not initial:
                _LOGGER.debug("House state %s -> %s", old, new_state)
                # Leaving, coming home or going to bed ends all manual holds.
                for room in self.rooms.values():
                    room.clear_hold(evaluate=False)

        self._notify()
        self._evaluate_rooms()

    @callback
    def _evaluate_rooms(self) -> None:
        for room in self.rooms.values():
            room.evaluate()

    # ------------------------------------------------------------ actions
    @callback
    def set_heating_mode(self, mode: HeatingMode) -> None:
        if mode == self.heating_mode:
            return
        self.heating_mode = mode
        for room in self.rooms.values():
            room.clear_hold(evaluate=False)
            room.clear_boost(evaluate=False)
        self.async_save()
        self._notify()
        self._evaluate_rooms()

    @callback
    def set_dry_run(self, dry_run: bool) -> None:
        self.dry_run = dry_run
        self.async_save()
        self._notify()
        self._evaluate_rooms()

    @callback
    def all_back_to_auto(self) -> None:
        for room in self.rooms.values():
            room.back_to_auto()

    @callback
    def set_vacation_until(self, until: datetime | None) -> None:
        self.vacation_until = until
        self.async_save()
        self._notify()
        self._update()

    @property
    def heat_demand(self) -> list[str]:
        """Names of the rooms that currently ask for comfort or boost."""
        return [
            room.name
            for room in self.rooms.values()
            if room.decision is not None
            and room.decision.preset in (Preset.COMFORT, Preset.BOOST, Preset.ACTIVITY)
        ]

    # -------------------------------------------------------- heat source
    @property
    def heat_source(self) -> str:
        return self.config.get(CONF_HEAT_SOURCE) or "none"

    def _source_entities(self) -> list[str]:
        return [
            e
            for key in (
                CONF_SOURCE_ACTIVE,
                CONF_SOURCE_FLOW,
                CONF_SOURCE_FAULT,
                CONF_SOURCE_BUFFER,
                CONF_SOURCE_DHW,
            )
            if (e := self.config.get(key))
        ]

    @property
    def buffer_cold(self) -> bool:
        """A buffer tank (wood, pellet, solar) has no usable heat."""
        temp = self._float_state(self.config.get(CONF_SOURCE_BUFFER))
        if temp is None:
            return False
        return temp < float(self.config.get(CONF_SOURCE_BUFFER_MIN, DEFAULT_BUFFER_MIN))

    @property
    def source_fault(self) -> str | None:
        """State text of the fault entity while it reports a fault."""
        entity = self.config.get(CONF_SOURCE_FAULT)
        if not entity or (st := self.hass.states.get(entity)) is None:
            return None
        value = st.state.strip().casefold()
        if value in ("", "off", "ok", "0", "none", "no", "false", "kein", "keine", "unknown", "unavailable"):
            return None
        return st.state

    def source_status(self) -> dict[str, Any]:
        active_entity = self.config.get(CONF_SOURCE_ACTIVE)
        active = None
        if active_entity and (st := self.hass.states.get(active_entity)):
            active = st.state in (STATE_ON, "heating", "running", "on")
            try:
                active = active or float(st.state) > 0
            except ValueError:
                pass
        fault = self.source_fault
        if fault:
            state = "fault"
        elif self.buffer_cold:
            state = "buffer_cold"
        elif active is True:
            state = "heating"
        elif active is False:
            state = "idle"
        else:
            state = "demand" if self.heat_demand else "idle"
        return {
            "state": state,
            "type": self.heat_source,
            "flow_temperature": self._float_state(self.config.get(CONF_SOURCE_FLOW)),
            "buffer_temperature": self._float_state(self.config.get(CONF_SOURCE_BUFFER)),
            "dhw_temperature": self._float_state(self.config.get(CONF_SOURCE_DHW)),
            "fault": fault,
        }

    # ----------------------------------------------------------- forecast
    async def async_update_forecast(self) -> None:
        weather = self.config.get(CONF_WEATHER)
        if not weather:
            return
        items: list[dict[str, Any]] = []
        for kind in ("hourly", "twice_daily", "daily"):
            try:
                resp = await self.hass.services.async_call(
                    "weather",
                    "get_forecasts",
                    {"entity_id": weather, "type": kind},
                    blocking=True,
                    return_response=True,
                )
            except (HomeAssistantError, ValueError) as err:
                _LOGGER.debug("Forecast %s from %s failed: %s", kind, weather, err)
                continue
            items = ((resp or {}).get(weather) or {}).get("forecast") or []
            if items:
                break
        forecast: list[tuple[datetime, float | None, str]] = []
        for item in items:
            when = _parse_dt(item.get("datetime"))
            if when is None:
                continue
            try:
                temp = float(item.get("temperature"))
            except (TypeError, ValueError):
                temp = None
            forecast.append((when, temp, str(item.get("condition") or "")))
        self.forecast = forecast
        self._evaluate_rooms()

    def _forecast_window(self, hours: float) -> list[tuple[datetime, float | None, str]]:
        now = dt_util.utcnow()
        end = now + timedelta(hours=hours)
        return [f for f in self.forecast if now - timedelta(hours=1) <= f[0] <= end]

    def lead_factor(self) -> float:
        """Longer pre-heating for slow heat sources and cold weather."""
        factor = SOURCE_LEAD_FACTOR.get(self.heat_source, 1.0)
        temps = [t for _w, t, _c in self._forecast_window(6) if t is not None]
        coldest = min(temps) if temps else self._float_state(
            self.config.get(CONF_OUTDOOR_SENSOR)
        )
        if coldest is not None:
            if coldest < -5:
                factor *= 1.5
            elif coldest < 0:
                factor *= 1.25
        return factor

    def sunny_soon(self) -> bool:
        """Sun in the next three hours during the day: sunny rooms need less."""
        local = dt_util.now()
        if not 8 <= local.hour < 15:
            return False
        window = self._forecast_window(3)
        return bool(window) and all(c in ("sunny", "partlycloudy") for _w, _t, c in window)

    @property
    def start_boost_allowed(self) -> bool:
        return self.heat_source not in SOURCE_NO_START_BOOST and not self.buffer_cold

    # -------------------------------------------------------------- party
    @property
    def party_active(self) -> bool:
        return self.party_until is not None and dt_util.utcnow() < self.party_until

    @callback
    def set_party(self, on: bool) -> None:
        if on:
            local = dt_util.now()
            end = local.replace(hour=PARTY_END_HOUR, minute=0, second=0, microsecond=0)
            while end <= local + timedelta(hours=2):
                end += timedelta(days=1)
            self.party_until = dt_util.as_utc(end)
        else:
            self.party_until = None
        self.async_save()
        self._notify()
        self._evaluate_rooms()

    @callback
    def update_room(self, room_id: str, changes: dict[str, Any]) -> None:
        """Write new settings into a room's subentry (this reloads the entry)."""
        subentry = self.entry.subentries.get(room_id)
        if subentry is None:
            raise HomeAssistantError(f"Unknown room {room_id}")
        data = dict(subentry.data)
        for key, value in changes.items():
            if isinstance(value, dict) and isinstance(data.get(key), dict):
                merged = dict(data[key])
                merged.update(value)
                data[key] = merged
            else:
                data[key] = value
        self.hass.config_entries.async_update_subentry(self.entry, subentry, data=data)


class RoomController(_Listeners):
    """The brain of one room."""

    def __init__(
        self, hass: HomeAssistant, house: HouseController, subentry: ConfigSubentry
    ) -> None:
        super().__init__()
        self.hass = hass
        self.house = house
        self.room_id = subentry.subentry_id
        self.name = subentry.title
        self.config: dict[str, Any] = dict(subentry.data)
        self.climate: str = self.config[CONF_CLIMATE]
        names = self.config.get(CONF_PRESETS) or {}
        self.presets: dict[Preset, str] = {
            preset: names.get(key) or DEFAULT_PRESETS[key]
            for preset, key in (
                (Preset.COMFORT, CONF_PRESET_COMFORT),
                (Preset.ECO, CONF_PRESET_ECO),
                (Preset.SLEEP, CONF_PRESET_SLEEP),
                (Preset.AWAY, CONF_PRESET_AWAY),
                (Preset.BOOST, CONF_PRESET_BOOST),
                (Preset.HOME, CONF_PRESET_HOME),
                (Preset.ACTIVITY, CONF_PRESET_ACTIVITY),
            )
        }
        self.bedtime = parse_time(self.config.get(CONF_BEDTIME))
        self.wakeup = parse_time(self.config.get(CONF_WAKEUP))
        self.occupancy_sensors = _as_list(self.config.get(CONF_OCCUPANCY_SENSORS))
        self.window_sensors = _as_list(self.config.get(CONF_WINDOW_SENSORS))
        self.activity_entities = _as_list(self.config.get(CONF_ACTIVITY_ENTITIES))
        self.sleep_entity: str | None = self.config.get(CONF_SLEEP_ENTITY) or None
        self.sleep_states = {
            str(v).strip().casefold()
            for v in _as_list(self.config.get(CONF_SLEEP_STATES) or DEFAULT_SLEEP_STATES)
            if str(v).strip()
        } or {"on"}
        self.heating_type: str = self.config.get(CONF_HEATING_TYPE) or "radiator"
        self.floor_climates = [
            c for c in _as_list(self.config.get(CONF_FLOOR_CLIMATES)) if c != self.climate
        ]
        self.floor_lead = int(self.config.get(CONF_FLOOR_LEAD, DEFAULT_FLOOR_LEAD))
        # (entity, slow) for every heating surface; slow = floor heating.
        self.surfaces: list[tuple[str, bool]] = [
            (self.climate, self.heating_type == "floor"),
            *((c, True) for c in self.floor_climates),
        ]
        self.child_locks = _as_list(self.config.get(CONF_CHILD_LOCKS))
        self.owners = _as_list(self.config.get(CONF_OWNERS))
        self.sun_exposed = bool(self.config.get(CONF_SUN_EXPOSED, False))
        self.frost_temp = float(self.config.get(CONF_FROST_TEMP, 0) or 0)
        self.frost_when_off = bool(self.config.get(CONF_FROST_WHEN_OFF, True))
        self.humidity_sensor: str | None = self.config.get(CONF_HUMIDITY_SENSOR) or None
        self.room_type: str = self.config.get(CONF_ROOM_TYPE) or "other"
        self.template = ROOM_TEMPLATES.get(self.room_type, ROOM_TEMPLATES["other"])
        self.party_room = bool(
            self.config.get(CONF_PARTY_ROOM, self.room_type in ("living", "kitchen"))
        )
        self.mould_protection = bool(self.config.get(CONF_MOULD_PROTECTION, True))

        # Where comfort times come from: an external schedule entity, the
        # built-in weekly plan, or (rooms from v0.1 without either) all day.
        if self.config.get(CONF_SCHEDULE):
            self.plan_source = PLAN_ENTITY
        elif CONF_PLAN_WEEKDAYS in self.config or CONF_PLAN_WEEKEND in self.config:
            self.plan_source = PLAN_FIXED
        else:
            self.plan_source = PLAN_ALWAYS
        days = self.config.get(CONF_PLAN_DAYS) or {}
        try:
            self.fixed_week: list[list[Block]] = build_week(
                self.config.get(CONF_PLAN_WEEKDAYS),
                self.config.get(CONF_PLAN_WEEKEND),
                {i: days.get(key) for i, key in enumerate(DAY_KEYS)},
            )
        except ValueError:
            _LOGGER.warning("%s: invalid schedule, using no comfort times", self.name)
            self.fixed_week = [[] for _ in range(7)]
        self.preheat_enabled = bool(self.config.get(CONF_PREHEAT, False))
        self.start_boost_minutes = int(self.config.get(CONF_START_BOOST, 0) or 0)
        self.comfort_needs_presence = bool(
            self.config.get(CONF_COMFORT_NEEDS_PRESENCE, True)
        )
        self.sleep_earliest = parse_time(
            self.config.get(CONF_SLEEP_EARLIEST, DEFAULT_SLEEP_EARLIEST)
        )
        self.sleep_latest = parse_time(
            self.config.get(CONF_SLEEP_LATEST, DEFAULT_SLEEP_LATEST)
        )

        stored = house.room_data(self.room_id)
        self.enabled: bool = bool(stored.get("enabled", True))
        self.hold_until: datetime | None = _parse_dt(stored.get("hold_until"))
        self.boost_until: datetime | None = _parse_dt(stored.get("boost_until"))
        mode = stored.get("learn_mode", LEARN_OFF)
        self.learn_mode: str = mode if mode in LEARN_MODES else LEARN_OFF
        self.model = OccupancyModel.from_dict(stored.get("model"))
        self.sleep_enabled: bool = bool(
            stored.get("sleep_enabled", self.config.get(CONF_SLEEP_DETECTION, False))
        )
        self.preheat_minutes: float = float(
            stored.get("preheat_minutes", DEFAULT_PREHEAT_MINUTES)
        )
        self.bedtimes: list[float | None] = _seven(stored.get("bedtimes"))
        self.wakeups: list[float | None] = _seven(stored.get("wakeups"))
        self.guests: bool = bool(stored.get("guests", False))
        self.heat_minutes: float = float(stored.get("heat_minutes", 0.0))
        self.stats_date: str | None = stored.get("stats_date")
        self.comfort_minutes_today: int = int(stored.get("comfort_minutes_today", 0))
        self.minutes_today: int = int(stored.get("minutes_today", 0))
        self.frost_active = False
        self.mould_risk = False
        self.dew_point: float | None = None
        self.owner_away = False
        self._owner_away_since: datetime | None = None
        self.floor_preheating = False
        self.bt_threshold_entity: str | None = None
        self.bt_threshold: float | None = None
        self.season_on: bool = house.season_on
        self._own_season = False
        self._since: dict[str, datetime] = {}
        self._battery_entities: list[str] = []

        self.plan: PlanState | None = None
        self.learned_today = False
        self.asleep = False
        self.humidity: float | None = None
        self.ventilate = False
        self.window_drop_until: datetime | None = None
        self._sleep = SleepDetector()
        self._asleep_since: datetime | None = None
        self._temps: deque[tuple[float, float]] = deque(maxlen=30)
        self._slot_key: tuple[str, int] | None = None
        self._slot_seen = 0
        self._slot_occupied = 0
        self._day_slots: dict[str, int] = {}
        self._warmup_start: datetime | None = None
        self._last_preset: Preset | None = None

        self.decision: Decision | None = None
        self.occupied: bool | None = None
        self.window_open = False
        self._last_seen: datetime | None = None
        self._our_contexts: deque[str] = deque(maxlen=30)
        self._grace_until: datetime | None = None
        self._window_grace_until: datetime | None = None
        self._last_command: tuple[str, tuple[tuple[str, Any], ...]] | None = None
        self._last_command_at: datetime | None = None
        self._warned: set[str] = set()
        self._apply_lock = asyncio.Lock()
        self._unsubs: list[CALLBACK_TYPE] = []

    def as_storage(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "hold_until": self.hold_until.isoformat() if self.hold_until else None,
            "boost_until": self.boost_until.isoformat() if self.boost_until else None,
            "learn_mode": self.learn_mode,
            "model": self.model.as_dict(),
            "sleep_enabled": self.sleep_enabled,
            "preheat_minutes": round(self.preheat_minutes, 1),
            "bedtimes": self.bedtimes,
            "wakeups": self.wakeups,
            "guests": self.guests,
            "heat_minutes": round(self.heat_minutes, 1),
            "stats_date": self.stats_date,
            "comfort_minutes_today": self.comfort_minutes_today,
            "minutes_today": self.minutes_today,
        }

    # --------------------------------------------------------- properties
    @property
    def can_learn(self) -> bool:
        return bool(self.occupancy_sensors)

    @property
    def can_detect_sleep(self) -> bool:
        return bool(self.occupancy_sensors)

    @property
    def lead(self) -> int:
        """Pre-heat minutes in use (0 when pre-heating is off).

        The learned warm-up time grows for slow heat sources and cold
        weather. Sunny rooms skip pre-heating when sun is forecast, and an
        empty buffer tank has no heat to pre-heat with.
        """
        if not self.preheat_enabled or self.house.buffer_cold:
            return 0
        if self.sun_exposed and self.house.sunny_soon():
            return 0
        return min(240, round(self.preheat_minutes * self.house.lead_factor()))

    @property
    def floor_lead_now(self) -> int:
        if self.house.buffer_cold:
            return 0
        return min(360, round(self.floor_lead * self.house.lead_factor()))

    @property
    def start_boost_now(self) -> int:
        if self.heating_type == "floor" or not self.house.start_boost_allowed:
            return 0
        return self.start_boost_minutes

    def learned_week(self) -> list[list[Block]]:
        return [self.model.blocks(day) for day in range(7)]

    def active_week(self) -> list[list[Block]]:
        """The plan in use: learned days replace fixed ones in auto mode."""
        if self.learn_mode != LEARN_AUTO or not self.can_learn:
            return self.fixed_week
        return [
            self.model.blocks(day) if self.model.trained(day) else self.fixed_week[day]
            for day in range(7)
        ]

    def suggested_temperatures(self) -> dict[str, float]:
        comfort, eco, sleep, away, boost = self.template["temps"]
        return {"comfort": comfort, "eco": eco, "sleep": sleep, "away": away, "boost": boost}

    def learned_bedtime(self, day: int) -> str | None:
        value = self.bedtimes[day]
        return None if value is None else _hhmm(unshift_night(value))

    def learned_wakeup(self, day: int) -> str | None:
        value = self.wakeups[day]
        return None if value is None else _hhmm(round(value))

    # ----------------------------------------------------------- lifecycle
    @callback
    def _find_bt_threshold(self) -> str | None:
        """Better Thermostat's "Outdoor Temperature Threshold" number entity."""
        from homeassistant.helpers import entity_registry as er

        reg = er.async_get(self.hass)
        entry = reg.async_get(self.climate)
        if entry is None or entry.device_id is None:
            return None
        for other in er.async_entries_for_device(reg, entry.device_id):
            if other.domain != "number":
                continue
            text = " ".join(
                str(v).casefold()
                for v in (other.entity_id, other.original_name, other.translation_key)
                if v
            )
            if "outdoor" in text and "threshold" in text:
                return other.entity_id
        return None

    def _compute_season(self) -> bool:
        """Per room summer switch-off, from Better Thermostat's threshold."""
        house = self.house
        self.bt_threshold = None
        if house.config.get(CONF_SUMMER_FROM_BT, True) and self.bt_threshold_entity:
            st = self.hass.states.get(self.bt_threshold_entity)
            try:
                self.bt_threshold = float(st.state) if st is not None else None
            except ValueError:
                self.bt_threshold = None
        if self.bt_threshold is None:
            self.season_on = house.season_on
            self._own_season = False
            return self.season_on
        if not self._own_season and house.outdoor_mean is not None:
            # First evaluation with the room's own threshold: no hysteresis.
            self._own_season = True
            self.season_on = house.outdoor_mean < self.bt_threshold
            return self.season_on
        self.season_on = heating_season(
            house.outdoor_mean,
            self.season_on,
            self.bt_threshold,
            float(house.config.get(CONF_SUMMER_HYSTERESIS, DEFAULT_SUMMER_HYSTERESIS)),
        )
        return self.season_on

    def _find_battery_entities(self) -> list[str]:
        """Battery sensors on the same devices as the room's thermostats."""
        from homeassistant.helpers import entity_registry as er

        reg = er.async_get(self.hass)
        found: list[str] = []
        for entity, _slow in self.surfaces:
            entry = reg.async_get(entity)
            if entry is None or entry.device_id is None:
                continue
            for other in er.async_entries_for_device(reg, entry.device_id):
                if other.domain == "sensor" and (
                    other.original_device_class == "battery"
                    or other.device_class == "battery"
                ):
                    found.append(other.entity_id)
        return found

    def async_start(self) -> None:
        self._unsubs.append(
            async_track_state_change_event(
                self.hass, [self.climate], self._on_climate_change
            )
        )
        self._battery_entities = self._find_battery_entities()
        self.bt_threshold_entity = self._find_bt_threshold()
        others = [
            *self.occupancy_sensors,
            *self.window_sensors,
            *self.activity_entities,
            *_as_list(self.sleep_entity),
            *self.owners,
            *self.child_locks,
            *_as_list(self.bt_threshold_entity),
            *_as_list(self.humidity_sensor),
            *_as_list(self.config.get(CONF_SCHEDULE)),
        ]
        if others:
            self._unsubs.append(
                async_track_state_change_event(self.hass, others, self._on_input)
            )
        now = dt_util.utcnow()
        for entity_id in self.occupancy_sensors:
            if (st := self.hass.states.get(entity_id)) is not None:
                seen = now if st.state == STATE_ON else st.last_changed
                if self._last_seen is None or seen > self._last_seen:
                    self._last_seen = seen
        self.evaluate()

    @callback
    def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()

    # ------------------------------------------------------------- inputs
    @callback
    def _on_input(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        new_state = event.data["new_state"]
        if entity_id in self.window_sensors:
            self._window_grace_until = dt_util.utcnow() + WINDOW_GRACE
        if (
            entity_id in self.occupancy_sensors
            and new_state is not None
            and new_state.state == STATE_ON
        ):
            self._last_seen = dt_util.utcnow()
        self.evaluate()

    @callback
    def _on_climate_change(self, event: Event[EventStateChangedData]) -> None:
        old: State | None = event.data["old_state"]
        new: State | None = event.data["new_state"]
        if (
            old is None
            or new is None
            or old.state in _BAD_STATES
            or new.state in _BAD_STATES
        ):
            self.evaluate()
            return

        if bool(old.attributes.get("window_open")) != bool(
            new.attributes.get("window_open")
        ):
            self._window_grace_until = dt_util.utcnow() + WINDOW_GRACE
            self.evaluate()
            return

        changed = (
            old.state != new.state
            or old.attributes.get("temperature") != new.attributes.get("temperature")
            or old.attributes.get("preset_mode") != new.attributes.get("preset_mode")
        )
        if not changed:
            if old.attributes.get("current_temperature") != new.attributes.get(
                "current_temperature"
            ) and (self.frost_temp > 0 or self.humidity_sensor):
                # Room temperature matters for frost and mould protection.
                self.evaluate()
            return

        if self._is_own_change(new):
            self.evaluate()
            return

        decision = self.decision
        if (
            self.enabled
            and decision is not None
            and decision.reason not in (Reason.WINDOW_OPEN, Reason.DISABLED)
        ):
            _LOGGER.debug("%s: manual change detected, starting hold", self.name)
            self.start_hold()
        else:
            self.evaluate()

    def _is_own_change(self, state: State) -> bool:
        ctx = state.context
        if ctx.id in self._our_contexts or (
            ctx.parent_id is not None and ctx.parent_id in self._our_contexts
        ):
            return True
        now = dt_util.utcnow()
        if self._grace_until is not None and now < self._grace_until:
            return True
        if self._window_grace_until is not None and now < self._window_grace_until:
            return True
        return False

    def _compute_occupied(self, now: datetime) -> bool | None:
        if not self.occupancy_sensors:
            return None
        if any(
            (st := self.hass.states.get(s)) is not None and st.state == STATE_ON
            for s in self.occupancy_sensors
        ):
            self._last_seen = now
            return True
        timeout = timedelta(
            minutes=self.config.get(CONF_OCCUPANCY_TIMEOUT, DEFAULT_OCCUPANCY_TIMEOUT)
        )
        return self._last_seen is not None and now - self._last_seen <= timeout

    def _compute_window_open(self) -> bool:
        if any(
            (st := self.hass.states.get(s)) is not None and st.state == STATE_ON
            for s in self.window_sensors
        ):
            return True
        climate = self.hass.states.get(self.climate)
        return climate is not None and bool(climate.attributes.get("window_open"))

    def _entity_plan(self, now: datetime) -> PlanState:
        """Plan from an external schedule entity (on = comfort)."""
        schedule = self.config[CONF_SCHEDULE]
        st = self.hass.states.get(schedule)
        on = st is not None and st.state == STATE_ON
        nxt = _parse_dt(st.attributes.get("next_event")) if st is not None else None
        preheating = False
        if not on and nxt is not None and self.lead:
            preheating = nxt - now <= timedelta(minutes=self.lead)
        return PlanState(on or preheating, preheating, False, nxt)

    def _compute_plan(self, now: datetime) -> PlanState:
        if self.plan_source == PLAN_ENTITY:
            self.learned_today = False
            return self._entity_plan(now)
        now_local = dt_util.as_local(now)
        if self.plan_source == PLAN_ALWAYS and self.learn_mode != LEARN_AUTO:
            self.learned_today = False
            return PlanState(True, False, False, None)
        day = now_local.weekday()
        self.learned_today = (
            self.learn_mode == LEARN_AUTO and self.can_learn and self.model.trained(day)
        )
        week = self.active_week()
        if self.plan_source == PLAN_ALWAYS and not self.learned_today:
            return PlanState(True, False, False, None)
        if self.floor_climates or self.heating_type == "floor":
            self.floor_preheating = plan_state(
                week, now_local, self.floor_lead_now
            ).preheating
        return plan_state(week, now_local, self.lead, self.start_boost_now)

    def _schedule_boundaries(self, now_local: datetime) -> list[datetime | None]:
        boundaries: list[datetime | None] = []
        if self.plan is not None:
            boundaries.append(self.plan.next_change)
        if self.bedtime and self.wakeup:
            boundaries.append(next_occurrence(now_local, self.bedtime))
            boundaries.append(next_occurrence(now_local, self.wakeup))
        return boundaries

    def _activity(self) -> bool:
        return any(
            (st := self.hass.states.get(e)) is not None and st.state in _ACTIVE_STATES
            for e in self.activity_entities
        )

    @property
    def has_sleep_source(self) -> bool:
        """Sleep comes from a sensor or the detection, not from fixed times."""
        return bool(self.sleep_entity) or (self.sleep_enabled and self.can_detect_sleep)

    def _sleep_entity_on(self) -> bool:
        if not self.sleep_entity:
            return False
        st = self.hass.states.get(self.sleep_entity)
        return st is not None and st.state.casefold() in self.sleep_states

    def _compute_sleep(self, now: datetime, now_local: datetime) -> bool:
        was = self.asleep
        detected = False
        if self.sleep_enabled and self.can_detect_sleep:
            in_window = in_time_window(
                now_local.time(), self.sleep_earliest, self.sleep_latest
            )
            delay = timedelta(
                minutes=self.config.get(CONF_SLEEP_DELAY, DEFAULT_SLEEP_DELAY)
            )
            detected = self._sleep.update(
                now, bool(self.occupied), self._activity(), in_window, delay
            )
        else:
            self._sleep = SleepDetector()
        # Your own sleep helper (e.g. set by an automation) or the detection.
        asleep = self._sleep_entity_on() or detected
        if asleep and not was:
            self._asleep_since = now
            if self.learn_mode != LEARN_OFF:
                # The evening a night belongs to: before noon counts as the
                # previous day.
                evening = (now_local - timedelta(hours=12)).weekday()
                minute = now_local.hour * 60 + now_local.minute
                self.bedtimes[evening] = round(
                    ema(self.bedtimes[evening], shift_night(minute), 0.3), 1
                )
                self.house.async_save()
        elif was and not asleep:
            slept = now - self._asleep_since if self._asleep_since else timedelta()
            minute = now_local.hour * 60 + now_local.minute
            if (
                self.learn_mode != LEARN_OFF
                and slept >= timedelta(hours=3)
                and 4 * 60 <= minute <= 12 * 60
            ):
                day = now_local.weekday()
                self.wakeups[day] = round(ema(self.wakeups[day], minute, 0.3), 1)
                self.house.async_save()
            self._asleep_since = None
        return asleep

    def _wake_preheat(self, now_local: datetime) -> bool:
        if not self.asleep or self.learn_mode == LEARN_OFF:
            return False
        wake = self.wakeups[now_local.weekday()]
        if wake is None:
            return False
        minute = now_local.hour * 60 + now_local.minute
        lead = max(self.lead, 15)
        return wake - lead <= minute < wake

    def _compute_humidity(self) -> None:
        self.humidity = None
        if self.humidity_sensor and (st := self.hass.states.get(self.humidity_sensor)):
            try:
                self.humidity = float(st.state)
            except ValueError:
                self.humidity = None
        limit = float(self.config.get(CONF_HUMIDITY_LIMIT, DEFAULT_HUMIDITY_LIMIT))
        self.ventilate = self.humidity is not None and self.humidity >= limit

    def _current_temperature(self) -> float | None:
        st = self.hass.states.get(self.climate)
        if st is None:
            return None
        try:
            return float(st.attributes.get("current_temperature"))
        except (TypeError, ValueError):
            return None

    def _compute_protection(self) -> None:
        """Frost protection with hysteresis, and mould risk from the dew point."""
        temp = self._current_temperature()
        if self.frost_temp > 0 and temp is not None:
            if temp < self.frost_temp:
                self.frost_active = True
            elif temp >= self.frost_temp + FROST_HYSTERESIS:
                self.frost_active = False
        elif self.frost_temp <= 0:
            self.frost_active = False
        self.dew_point = None
        self.mould_risk = False
        if temp is not None and self.humidity is not None:
            self.dew_point = round(dew_point(temp, self.humidity), 1)
            # Outer walls are a few kelvin colder than the air; when the air is
            # less than MOULD_MARGIN above the dew point they can get damp.
            self.mould_risk = self.mould_protection and temp - self.dew_point < MOULD_MARGIN
        if self.mould_risk:
            self.ventilate = True

    def _compute_owner(self, now: datetime) -> None:
        if not self.owners:
            self.owner_away = False
            return
        home = any(
            (st := self.hass.states.get(e)) is not None and st.state == STATE_HOME
            for e in self.owners
        )
        known = any(
            (st := self.hass.states.get(e)) is not None and st.state not in _BAD_STATES
            for e in self.owners
        )
        if home or not known:
            self._owner_away_since = None
            self.owner_away = False
            return
        if self._owner_away_since is None:
            self._owner_away_since = now
        self.owner_away = now - self._owner_away_since >= OWNER_AWAY_DELAY

    def _since_flag(self, key: str, active: bool, now: datetime) -> timedelta:
        """How long a condition has been true (0 when it is not)."""
        if not active:
            self._since.pop(key, None)
            return timedelta()
        start = self._since.setdefault(key, now)
        return now - start

    def _check_alerts(self, now: datetime) -> None:
        notifier = self.house.notifier
        if not notifier.enabled:
            return
        key = self.room_id
        limit = timedelta(
            minutes=self.house.config.get(CONF_WINDOW_ALERT, DEFAULT_WINDOW_ALERT)
        )
        open_for = self._since_flag(
            "window", bool(self.window_open or self.window_drop_until), now
        )
        notifier.update(
            f"window_open:{key}",
            "window_open",
            open_for >= limit,
            room=self.name,
            minutes=int(open_for.total_seconds() // 60),
        )

        st = self.hass.states.get(self.climate)
        current = self._current_temperature()
        target = None
        if st is not None:
            try:
                target = float(st.attributes.get("temperature"))
            except (TypeError, ValueError):
                target = None
        comfort = self.decision is not None and self.decision.preset is Preset.COMFORT
        comfort_for = self._since_flag("comfort", comfort, now)
        cold = (
            comfort
            and current is not None
            and target is not None
            and current < target - 1.5
            and comfort_for >= NOT_WARMING_AFTER
        )
        notifier.update(
            f"not_warming:{key}", "not_warming", cold,
            room=self.name, current=current, target=target,
        )

        for entity, _slow in self.surfaces:
            cst = self.hass.states.get(entity)
            off = cst is None or cst.state in _BAD_STATES
            notifier.update(
                f"offline:{entity}",
                "offline",
                self._since_flag(f"offline:{entity}", off, now) >= OFFLINE_AFTER,
                room=self.name,
                entity=entity,
            )
        for entity in self._battery_entities:
            bst = self.hass.states.get(entity)
            try:
                value = float(bst.state) if bst is not None else None
            except ValueError:
                value = None
            notifier.update(
                f"battery:{entity}",
                "battery",
                value is not None and value <= BATTERY_LOW,
                room=self.name,
                entity=entity,
                value=value,
            )
        notifier.update(
            f"frost:{key}", "frost", self.frost_active, room=self.name, current=current
        )

    def _count_stats(self, now_local: datetime) -> None:
        today = now_local.date().isoformat()
        if self.stats_date != today:
            self.stats_date = today
            self.comfort_minutes_today = 0
            self.minutes_today = 0
        self.minutes_today += 1
        if self.decision is not None and self.decision.preset in (
            Preset.COMFORT,
            Preset.BOOST,
            Preset.ACTIVITY,
        ):
            self.comfort_minutes_today += 1
        heating = False
        for entity, _slow in self.surfaces:
            st = self.hass.states.get(entity)
            if st is not None and st.attributes.get("hvac_action") == "heating":
                heating = True
        if heating:
            self.heat_minutes += 1
        if self.minutes_today % 15 == 0:
            self.house.async_save()

    @property
    def comfort_share_today(self) -> float | None:
        if not self.minutes_today:
            return None
        return round(100 * self.comfort_minutes_today / self.minutes_today, 1)

    # --------------------------------------------------------------- tick
    @callback
    def tick(self, now: datetime) -> None:
        """Called once a minute by the house: learning, statistics, alerts."""
        now_local = dt_util.as_local(now)
        self._count_stats(now_local)
        self._check_alerts(now)
        if self.can_learn and self.learn_mode != LEARN_OFF:
            self._record_occupancy(now, now_local)
        if self.config.get(CONF_WINDOW_DROP):
            temp = self._current_temperature()
            if temp is not None:
                self._temps.append((now.timestamp(), temp))
                if (
                    self.window_drop_until is None
                    and self.decision is not None
                    and self.decision.preset not in (None, Preset.OFF)
                    and temperature_drop(
                        list(self._temps),
                        now.timestamp(),
                        WINDOW_DROP_WINDOW.total_seconds(),
                        WINDOW_DROP_KELVIN,
                    )
                ):
                    _LOGGER.debug("%s: temperature drop, window open?", self.name)
                    self.window_drop_until = now + WINDOW_DROP_HOLD
                    self._temps.clear()

    def _record_occupancy(self, now: datetime, now_local: datetime) -> None:
        slot = (now_local.hour * 60 + now_local.minute) // 15
        key = (now_local.date().isoformat(), slot)
        if self._slot_key is not None and key != self._slot_key and self._slot_seen:
            date_str, old_slot = self._slot_key
            day = datetime.fromisoformat(date_str).weekday()
            self.model.update(day, old_slot, self._slot_occupied / self._slot_seen)
            seen = self._day_slots.get(date_str, 0) + 1
            self._day_slots = {date_str: seen}
            if seen == 48:  # half a day observed: the day counts
                self.model.count_day(day)
            self.house.async_save()
            self._slot_seen = 0
            self._slot_occupied = 0
        self._slot_key = key
        self._slot_seen += 1
        if self._compute_occupied(now):
            self._slot_occupied += 1

    def _track_warmup(self, now: datetime, preset: Preset | None) -> None:
        """Learn how long the room needs from eco to comfort temperature."""
        warm = preset in (Preset.COMFORT, Preset.BOOST)
        was_warm = self._last_preset in (Preset.COMFORT, Preset.BOOST)
        if warm and not was_warm and self._last_preset is not None:
            self._warmup_start = now
        elif not warm:
            self._warmup_start = None
        self._last_preset = preset
        if self._warmup_start is None or preset is not Preset.COMFORT:
            return
        st = self.hass.states.get(self.climate)
        current = self._current_temperature()
        target = st.attributes.get("temperature") if st is not None else None
        if current is None or target is None:
            return
        try:
            target = float(target)
        except (TypeError, ValueError):
            return
        if current >= target - 0.3:
            minutes = (now - self._warmup_start).total_seconds() / 60
            if PREHEAT_MIN <= minutes <= 4 * 60:
                learned = ema(self.preheat_minutes, minutes, 0.3)
                self.preheat_minutes = max(PREHEAT_MIN, min(PREHEAT_MAX, learned))
                self.house.async_save()
            self._warmup_start = None

    # ------------------------------------------------------------- brain
    @callback
    def evaluate(self) -> None:
        now = dt_util.utcnow()
        now_local = dt_util.as_local(now)
        changed_storage = False
        if self.hold_until is not None and self.hold_until <= now:
            self.hold_until = None
            changed_storage = True
        if self.boost_until is not None and self.boost_until <= now:
            self.boost_until = None
            changed_storage = True
        if changed_storage:
            self.house.async_save()

        self.occupied = self._compute_occupied(now)
        self.window_open = self._compute_window_open()
        if self.window_drop_until is not None and self.window_drop_until <= now:
            self.window_drop_until = None
        self._compute_humidity()
        self._compute_protection()
        self._compute_owner(now)
        self.plan = self._compute_plan(now)
        self.asleep = self._compute_sleep(now, now_local)
        sleep_by_detection = self.has_sleep_source

        inputs = RoomInputs(
            enabled=self.enabled,
            window_open=self.window_open,
            heating_mode=self.house.heating_mode,
            heating_season=self._compute_season(),
            house_state=self.house.state,
            boost_active=self.boost_until is not None,
            hold_active=self.hold_until is not None,
            in_sleep_window=(
                not sleep_by_detection
                and in_time_window(now_local.time(), self.bedtime, self.wakeup)
            ),
            comfort_time=self.plan.comfort,
            has_occupancy=bool(self.occupancy_sensors),
            occupied=bool(self.occupied),
            asleep=self.asleep,
            wake_preheat=self._wake_preheat(now_local),
            preheating=self.plan.preheating,
            start_boost=self.plan.start_boost,
            learned_plan=self.learned_today,
            comfort_needs_presence=self.comfort_needs_presence,
            window_drop=self.window_drop_until is not None,
            valve_exercise=self.house.valve_exercise_now,
            frost_active=self.frost_active,
            frost_when_off=self.frost_when_off,
            mould_risk=self.mould_risk,
            owner_away=self.owner_away,
            party=self.party_room and self.house.party_active,
            guests=self.guests,
        )
        old_preset = self.decision.preset if self.decision else None
        self.decision = decide(inputs)
        self._track_warmup(now, self.decision.preset)
        self._notify()
        if self.decision.preset != old_preset:
            self.house.async_notify()

        if self.house.started and not self.house.dry_run:
            self.hass.async_create_task(
                self._async_apply(), f"{DOMAIN} apply {self.name}"
            )

    async def _async_apply(self) -> None:
        async with self._apply_lock:
            decision = self.decision
            if decision is None or decision.preset is None:
                return
            for entity, slow in self.surfaces:
                preset = surface_preset(decision, slow, self.floor_preheating)
                if preset is not None:
                    await self._apply_surface(entity, preset)

    async def _apply_surface(self, entity: str, preset: Preset) -> None:
        state = self.hass.states.get(entity)
        if state is None or state.state in _BAD_STATES:
            return

        if preset is Preset.OFF:
            if state.state != "off":
                await self._command("set_hvac_mode", {"hvac_mode": "off"}, entity)
            return

        if state.state == "off":
            await self._command("set_hvac_mode", {"hvac_mode": "heat"}, entity)
            state = self.hass.states.get(entity) or state

        if preset is Preset.FROST:
            target_temp = self.frost_temp + FROST_HYSTERESIS
            if state.attributes.get("temperature") != target_temp:
                await self._command("set_temperature", {"temperature": target_temp}, entity)
            return

        available = state.attributes.get("preset_modes") or []
        target = self.preset_name(preset, available)
        if available and target not in available:
            if target not in self._warned:
                self._warned.add(target)
                _LOGGER.warning(
                    "%s: preset '%s' is not offered by %s (it has %s). "
                    "Set the preset names in the room settings",
                    self.name,
                    target,
                    entity,
                    ", ".join(available),
                )
            return
        if state.attributes.get("preset_mode") != target:
            await self._command("set_preset_mode", {"preset_mode": target}, entity)

    def preset_name(self, preset: Preset, available: list[str] | None = None) -> str:
        """Thermostat preset for a role, falling back when it is missing.

        "home" falls back to eco and "activity" to comfort, so thermostats
        without Better Thermostat's extra presets keep working.
        """
        if available is None:
            st = self.hass.states.get(self.climate)
            available = (st.attributes.get("preset_modes") if st else None) or []
        name = self.presets[preset]
        fallback = {Preset.HOME: Preset.ECO, Preset.ACTIVITY: Preset.COMFORT}
        if available and name not in available and preset in fallback:
            return self.presets[fallback[preset]]
        return name

    async def _command(
        self, service: str, data: dict[str, Any], entity: str | None = None
    ) -> None:
        entity = entity or self.climate
        key = (entity, service, tuple(sorted(data.items())))
        now = dt_util.utcnow()
        if (
            self._last_command == key
            and self._last_command_at is not None
            and now - self._last_command_at < COMMAND_REPEAT
        ):
            return
        context = Context()
        self._our_contexts.append(context.id)
        self._grace_until = now + COMMAND_GRACE
        self._last_command = key
        self._last_command_at = now
        _LOGGER.debug("%s: %s %s", self.name, service, data)
        try:
            await self.hass.services.async_call(
                "climate",
                service,
                {"entity_id": entity, **data},
                blocking=True,
                context=context,
            )
        except HomeAssistantError as err:
            _LOGGER.warning("%s: %s failed: %s", self.name, service, err)
        self._grace_until = dt_util.utcnow() + COMMAND_GRACE

    # ------------------------------------------------------------ actions
    @callback
    def start_hold(self) -> None:
        now = dt_util.utcnow()
        max_hold = timedelta(hours=self.config.get(CONF_MAX_HOLD, DEFAULT_MAX_HOLD))
        self.hold_until = hold_until(
            now, max_hold, self._schedule_boundaries(dt_util.as_local(now))
        )
        self.boost_until = None
        self.house.async_save()
        self.evaluate()

    @callback
    def clear_hold(self, evaluate: bool = True) -> None:
        if self.hold_until is None:
            return
        self.hold_until = None
        self.house.async_save()
        if evaluate:
            self.evaluate()

    @callback
    def clear_boost(self, evaluate: bool = True) -> None:
        if self.boost_until is None:
            return
        self.boost_until = None
        self.house.async_save()
        if evaluate:
            self.evaluate()

    @callback
    def start_boost(self) -> None:
        minutes = self.config.get(CONF_BOOST_MINUTES, DEFAULT_BOOST_MINUTES)
        self.boost_until = dt_util.utcnow() + timedelta(minutes=minutes)
        self.hold_until = None
        self.house.async_save()
        self.evaluate()

    @callback
    def back_to_auto(self) -> None:
        self.hold_until = None
        self.boost_until = None
        self._last_command = None
        self.house.async_save()
        self.evaluate()

    async def async_set_temperature(
        self, temperature: float, minutes: float = DEFAULT_TEMP_HOLD
    ) -> None:
        """Change the target for a fixed time (the -/+ on the card)."""
        self.hold_until = dt_util.utcnow() + timedelta(minutes=minutes)
        self.boost_until = None
        self.house.async_save()
        self.evaluate()
        if self.house.dry_run:
            return
        async with self._apply_lock:
            for entity, _slow in self.surfaces:
                st = self.hass.states.get(entity)
                if st is None or st.state in _BAD_STATES:
                    continue
                if st.state == "off":
                    await self._command("set_hvac_mode", {"hvac_mode": "heat"}, entity)
                await self._command(
                    "set_temperature", {"temperature": float(temperature)}, entity
                )

    @callback
    def set_guests(self, on: bool) -> None:
        self.guests = on
        self.house.async_save()
        self.evaluate()

    @property
    def child_lock_on(self) -> bool | None:
        states = [self.hass.states.get(e) for e in self.child_locks]
        known = [st for st in states if st is not None and st.state not in _BAD_STATES]
        if not known:
            return None
        return all(st.state in (STATE_ON, "locked") for st in known)

    async def async_set_child_lock(self, on: bool) -> None:
        for entity in self.child_locks:
            domain = entity.split(".", 1)[0]
            if domain == "lock":
                service = "lock" if on else "unlock"
            else:
                domain, service = "homeassistant", "turn_on" if on else "turn_off"
            await self.hass.services.async_call(
                domain, service, {"entity_id": entity}, blocking=True
            )

    @callback
    def set_learn_mode(self, mode: str) -> None:
        if mode not in LEARN_MODES:
            raise HomeAssistantError(f"Unknown learning mode {mode}")
        self.learn_mode = mode
        self._slot_key = None
        self._slot_seen = 0
        self._slot_occupied = 0
        self.house.async_save()
        self.evaluate()

    @callback
    def set_sleep_enabled(self, enabled: bool) -> None:
        self.sleep_enabled = enabled
        self.house.async_save()
        self.evaluate()

    @callback
    def adopt_learned(self) -> None:
        """Copy the learned plan of every trained weekday into the settings."""
        days = {
            key: format_blocks(self.model.blocks(i))
            for i, key in enumerate(DAY_KEYS)
            if self.model.trained(i)
        }
        if not days:
            raise HomeAssistantError(
                f"{self.name}: not enough learning data yet (two weeks per weekday)"
            )
        changes: dict[str, Any] = {CONF_PLAN_DAYS: days}
        if self.plan_source == PLAN_ALWAYS:
            changes[CONF_PLAN_WEEKDAYS] = ""
            changes[CONF_PLAN_WEEKEND] = ""
        self.house.update_room(self.room_id, changes)

    @callback
    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self._last_command = None
        self.house.async_save()
        self.evaluate()
