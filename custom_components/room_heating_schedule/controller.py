"""Runtime controllers: one for the house, one per room."""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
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

from .const import (
    COMMAND_GRACE,
    COMMAND_REPEAT,
    CONF_ALARM_AWAY_STATES,
    CONF_ALARM_ENTITY,
    CONF_ALARM_NIGHT_STATES,
    CONF_AWAY_DELAY,
    CONF_BEDTIME,
    CONF_BOOST_MINUTES,
    CONF_CLIMATE,
    CONF_MAX_HOLD,
    CONF_MOTION_SENSORS,
    CONF_MOTION_WINDOW,
    CONF_OCCUPANCY_SENSORS,
    CONF_OCCUPANCY_TIMEOUT,
    CONF_OUTDOOR_SENSOR,
    CONF_PERSONS,
    CONF_PRESET_AWAY,
    CONF_PRESET_BOOST,
    CONF_PRESET_COMFORT,
    CONF_PRESET_ECO,
    CONF_PRESET_SLEEP,
    CONF_PRESETS,
    CONF_SCHEDULE,
    CONF_SUMMER_HYSTERESIS,
    CONF_SUMMER_THRESHOLD,
    CONF_WAKEUP,
    CONF_WINDOW_SENSORS,
    DEFAULT_ALARM_AWAY_STATES,
    DEFAULT_ALARM_NIGHT_STATES,
    DEFAULT_AWAY_DELAY,
    DEFAULT_BOOST_MINUTES,
    DEFAULT_MAX_HOLD,
    DEFAULT_MOTION_WINDOW,
    DEFAULT_OCCUPANCY_TIMEOUT,
    DEFAULT_PRESETS,
    DEFAULT_SUMMER_HYSTERESIS,
    DEFAULT_SUMMER_THRESHOLD,
    DOMAIN,
    MEAN_WINDOW,
    SAMPLE_INTERVAL,
    STORAGE_VERSION,
    SUBENTRY_ROOM,
    TICK_INTERVAL,
)
from .logic import (
    Decision,
    HeatingMode,
    HouseState,
    Preset,
    Reason,
    RoomInputs,
    decide,
    heating_season,
    hold_until,
    house_state,
    in_time_window,
    next_occurrence,
    parse_time,
    rolling_mean,
)

_LOGGER = logging.getLogger(__name__)

# After a window closes, Better Thermostat restores the thermostat. Changes in
# that period must not be mistaken for a manual change.
WINDOW_GRACE = timedelta(seconds=90)

_BAD_STATES = {STATE_UNAVAILABLE, STATE_UNKNOWN}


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
            )
        }
        self.bedtime = parse_time(self.config.get(CONF_BEDTIME))
        self.wakeup = parse_time(self.config.get(CONF_WAKEUP))
        self.occupancy_sensors = _as_list(self.config.get(CONF_OCCUPANCY_SENSORS))
        self.window_sensors = _as_list(self.config.get(CONF_WINDOW_SENSORS))

        stored = house.room_data(self.room_id)
        self.enabled: bool = bool(stored.get("enabled", True))
        self.hold_until: datetime | None = _parse_dt(stored.get("hold_until"))
        self.boost_until: datetime | None = _parse_dt(stored.get("boost_until"))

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
        }

    # ----------------------------------------------------------- lifecycle
    @callback
    def async_start(self) -> None:
        self._unsubs.append(
            async_track_state_change_event(
                self.hass, [self.climate], self._on_climate_change
            )
        )
        others = [
            *self.occupancy_sensors,
            *self.window_sensors,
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

    def _comfort_time(self) -> bool:
        schedule = self.config.get(CONF_SCHEDULE)
        if not schedule:
            return True
        st = self.hass.states.get(schedule)
        return st is not None and st.state == STATE_ON

    def _schedule_boundaries(self, now_local: datetime) -> list[datetime | None]:
        boundaries: list[datetime | None] = []
        schedule = self.config.get(CONF_SCHEDULE)
        if schedule and (st := self.hass.states.get(schedule)) is not None:
            boundaries.append(_parse_dt(st.attributes.get("next_event")))
        if self.bedtime and self.wakeup:
            boundaries.append(next_occurrence(now_local, self.bedtime))
            boundaries.append(next_occurrence(now_local, self.wakeup))
        return boundaries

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

        inputs = RoomInputs(
            enabled=self.enabled,
            window_open=self.window_open,
            heating_mode=self.house.heating_mode,
            heating_season=self.house.season_on,
            house_state=self.house.state,
            boost_active=self.boost_until is not None,
            hold_active=self.hold_until is not None,
            in_sleep_window=in_time_window(
                now_local.time(), self.bedtime, self.wakeup
            ),
            comfort_time=self._comfort_time(),
            has_occupancy=bool(self.occupancy_sensors),
            occupied=bool(self.occupied),
        )
        self.decision = decide(inputs)
        self._notify()

        if self.house.started and not self.house.dry_run:
            self.hass.async_create_task(
                self._async_apply(), f"{DOMAIN} apply {self.name}"
            )

    async def _async_apply(self) -> None:
        async with self._apply_lock:
            decision = self.decision
            if decision is None or decision.preset is None:
                return
            state = self.hass.states.get(self.climate)
            if state is None or state.state in _BAD_STATES:
                return

            if decision.preset is Preset.OFF:
                if state.state != "off":
                    await self._command("set_hvac_mode", {"hvac_mode": "off"})
                return

            if state.state == "off":
                await self._command("set_hvac_mode", {"hvac_mode": "heat"})
                state = self.hass.states.get(self.climate) or state

            target = self.presets[decision.preset]
            available = state.attributes.get("preset_modes") or []
            if available and target not in available:
                if target not in self._warned:
                    self._warned.add(target)
                    _LOGGER.warning(
                        "%s: preset '%s' is not offered by %s (it has %s). "
                        "Set the preset names in the room settings",
                        self.name,
                        target,
                        self.climate,
                        ", ".join(available),
                    )
                return
            if state.attributes.get("preset_mode") != target:
                await self._command("set_preset_mode", {"preset_mode": target})

    async def _command(self, service: str, data: dict[str, Any]) -> None:
        key = (service, tuple(sorted(data.items())))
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
                {"entity_id": self.climate, **data},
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

    @callback
    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self._last_command = None
        self.house.async_save()
        self.evaluate()
