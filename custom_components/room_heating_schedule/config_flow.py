"""Config flow: the house is the entry, every room is a subentry."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TimeSelector,
)

from .const import (
    CONF_ACTIVITY_ENTITIES,
    CONF_ADVANCED,
    CONF_ALARM_AWAY_STATES,
    CONF_ALARM_ENTITY,
    CONF_ALARM_NIGHT_STATES,
    CONF_AWAY_DELAY,
    CONF_BEDTIME,
    CONF_BOOST_MINUTES,
    CONF_CHILD_LOCKS,
    CONF_CLIMATE,
    CONF_CLIMATE_SECTION,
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
    CONF_NOTIFY_EVENTS,
    CONF_NOTIFY_PERSISTENT,
    CONF_NOTIFY_SECTION,
    CONF_NOTIFY_TARGETS,
    CONF_OCCUPANCY_SENSORS,
    CONF_OCCUPANCY_TIMEOUT,
    CONF_OUTDOOR_SENSOR,
    CONF_OWNERS,
    CONF_PARTY_ROOM,
    CONF_PERSONS,
    CONF_PLAN,
    CONF_PLAN_DAYS,
    CONF_PLAN_WEEKDAYS,
    CONF_PLAN_WEEKEND,
    CONF_PREHEAT,
    CONF_PRESENCE,
    CONF_PRESET_ACTIVITY,
    CONF_PRESET_AWAY,
    CONF_PRESET_BOOST,
    CONF_PRESET_COMFORT,
    CONF_PRESET_ECO,
    CONF_PRESET_HOME,
    CONF_PRESET_SLEEP,
    CONF_PRESETS,
    CONF_PROTECTION_SECTION,
    CONF_ROOM_TYPE,
    CONF_SCHEDULE,
    CONF_SHOW_PANEL,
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
    CONF_SOURCE_SECTION,
    CONF_START_BOOST,
    CONF_SUMMER_FROM_BT,
    CONF_SUMMER_HYSTERESIS,
    CONF_SUMMER_THRESHOLD,
    CONF_SUN_EXPOSED,
    CONF_SURFACES_SECTION,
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
    DEFAULT_PRESETS,
    DEFAULT_SLEEP_DELAY,
    DEFAULT_SLEEP_EARLIEST,
    DEFAULT_SLEEP_LATEST,
    DEFAULT_SUMMER_HYSTERESIS,
    DEFAULT_SUMMER_THRESHOLD,
    DEFAULT_WINDOW_ALERT,
    DOMAIN,
    HEAT_SOURCES,
    HEATING_TYPES,
    NOTIFY_EVENTS,
    ROOM_TEMPLATES,
    ROOM_TYPES,
    SUBENTRY_ROOM,
)
from .plan import parse_blocks

DEFAULT_TITLE = "Heizung"


def _number(
    minimum: float, maximum: float, step: float, unit: str
) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=minimum,
            max=maximum,
            step=step,
            unit_of_measurement=unit,
            mode=NumberSelectorMode.BOX,
        )
    )


_HOUSE_SECTIONS: dict[str, tuple[str, ...]] = {
    CONF_SOURCE_SECTION: (
        CONF_HEAT_SOURCE,
        CONF_SOURCE_ACTIVE,
        CONF_SOURCE_FLOW,
        CONF_SOURCE_FAULT,
        CONF_SOURCE_BUFFER,
        CONF_SOURCE_BUFFER_MIN,
        CONF_SOURCE_DHW,
    ),
    CONF_NOTIFY_SECTION: (
        CONF_NOTIFY_TARGETS,
        CONF_NOTIFY_EVENTS,
        CONF_NOTIFY_PERSISTENT,
        CONF_WINDOW_ALERT,
    ),
}


def _house_schema(v: dict[str, Any] | None = None) -> vol.Schema:
    """House settings; ``v`` holds the current values for pre-filling."""
    v = v or {}
    source = vol.Schema(
        {
            vol.Optional(CONF_HEAT_SOURCE, default=v.get(CONF_HEAT_SOURCE, "none")): (
                SelectSelector(
                    SelectSelectorConfig(
                        options=HEAT_SOURCES,
                        translation_key="heat_source",
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                )
            ),
            _opt(CONF_SOURCE_ACTIVE, v): EntitySelector(
                EntitySelectorConfig(domain=["binary_sensor", "sensor", "switch"])
            ),
            _opt(CONF_SOURCE_FLOW, v): EntitySelector(
                EntitySelectorConfig(domain="sensor", device_class="temperature")
            ),
            _opt(CONF_SOURCE_FAULT, v): EntitySelector(
                EntitySelectorConfig(domain=["binary_sensor", "sensor"])
            ),
            _opt(CONF_SOURCE_BUFFER, v): EntitySelector(
                EntitySelectorConfig(domain="sensor", device_class="temperature")
            ),
            vol.Optional(
                CONF_SOURCE_BUFFER_MIN,
                default=v.get(CONF_SOURCE_BUFFER_MIN, DEFAULT_BUFFER_MIN),
            ): _number(20, 80, 1, "°C"),
            _opt(CONF_SOURCE_DHW, v): EntitySelector(
                EntitySelectorConfig(domain="sensor", device_class="temperature")
            ),
        }
    )
    notify = vol.Schema(
        {
            _opt(CONF_NOTIFY_TARGETS, v): EntitySelector(
                EntitySelectorConfig(domain="notify", multiple=True)
            ),
            vol.Optional(
                CONF_NOTIFY_EVENTS, default=list(v.get(CONF_NOTIFY_EVENTS, NOTIFY_EVENTS))
            ): SelectSelector(
                SelectSelectorConfig(
                    options=NOTIFY_EVENTS,
                    multiple=True,
                    translation_key="notify_event",
                    mode=SelectSelectorMode.LIST,
                )
            ),
            vol.Optional(
                CONF_NOTIFY_PERSISTENT, default=bool(v.get(CONF_NOTIFY_PERSISTENT, True))
            ): BooleanSelector(),
            vol.Optional(
                CONF_WINDOW_ALERT, default=v.get(CONF_WINDOW_ALERT, DEFAULT_WINDOW_ALERT)
            ): _number(5, 240, 5, "min"),
        }
    )
    return vol.Schema(
        {
            _opt(CONF_ALARM_ENTITY, v): EntitySelector(
                EntitySelectorConfig(
                    domain=["alarm_control_panel", "input_select", "select", "sensor"]
                )
            ),
            vol.Optional(
                CONF_ALARM_AWAY_STATES,
                default=list(v.get(CONF_ALARM_AWAY_STATES, DEFAULT_ALARM_AWAY_STATES)),
            ): TextSelector(TextSelectorConfig(multiple=True)),
            vol.Optional(
                CONF_ALARM_NIGHT_STATES,
                default=list(v.get(CONF_ALARM_NIGHT_STATES, DEFAULT_ALARM_NIGHT_STATES)),
            ): TextSelector(TextSelectorConfig(multiple=True)),
            _opt(CONF_PERSONS, v): EntitySelector(
                EntitySelectorConfig(domain="person", multiple=True)
            ),
            _opt(CONF_MOTION_SENSORS, v): EntitySelector(
                EntitySelectorConfig(domain="binary_sensor", multiple=True)
            ),
            vol.Optional(
                CONF_MOTION_WINDOW, default=v.get(CONF_MOTION_WINDOW, DEFAULT_MOTION_WINDOW)
            ): _number(5, 240, 5, "min"),
            vol.Optional(
                CONF_AWAY_DELAY, default=v.get(CONF_AWAY_DELAY, DEFAULT_AWAY_DELAY)
            ): _number(0, 120, 1, "min"),
            _opt(CONF_OUTDOOR_SENSOR, v): EntitySelector(
                EntitySelectorConfig(domain="sensor", device_class="temperature")
            ),
            _opt(CONF_WEATHER, v): EntitySelector(EntitySelectorConfig(domain="weather")),
            vol.Optional(
                CONF_SUMMER_THRESHOLD,
                default=v.get(CONF_SUMMER_THRESHOLD, DEFAULT_SUMMER_THRESHOLD),
            ): _number(5, 25, 0.5, "°C"),
            vol.Optional(
                CONF_SUMMER_HYSTERESIS,
                default=v.get(CONF_SUMMER_HYSTERESIS, DEFAULT_SUMMER_HYSTERESIS),
            ): _number(0, 5, 0.5, "K"),
            vol.Optional(
                CONF_SUMMER_FROM_BT, default=bool(v.get(CONF_SUMMER_FROM_BT, True))
            ): BooleanSelector(),
            vol.Optional(
                CONF_VALVE_EXERCISE, default=bool(v.get(CONF_VALVE_EXERCISE, False))
            ): BooleanSelector(),
            vol.Optional(
                CONF_SHOW_PANEL, default=bool(v.get(CONF_SHOW_PANEL, True))
            ): BooleanSelector(),
            vol.Required(CONF_SOURCE_SECTION): section(source, {"collapsed": True}),
            vol.Required(CONF_NOTIFY_SECTION): section(notify, {"collapsed": True}),
        }
    )


def _flatten_house(user_input: dict[str, Any]) -> dict[str, Any]:
    data = {k: v for k, v in user_input.items() if k not in _HOUSE_SECTIONS}
    for sec, fields in _HOUSE_SECTIONS.items():
        values = user_input.get(sec) or {}
        for key in fields:
            if key in values and values[key] not in (None, "", []):
                data[key] = values[key]
            elif key == CONF_NOTIFY_EVENTS and key in values:
                data[key] = []  # every notification switched off
    return data


# Which section each room field lives in. Everything is stored flat in the
# subentry, except the preset names and the per-day plan (nested dicts).
_SECTION_FIELDS: dict[str, tuple[str, ...]] = {
    CONF_PLAN: (
        CONF_PLAN_WEEKDAYS,
        CONF_PLAN_WEEKEND,
        CONF_PREHEAT,
        CONF_START_BOOST,
        CONF_SCHEDULE,
    ),
    CONF_PRESENCE: (
        CONF_OCCUPANCY_SENSORS,
        CONF_OCCUPANCY_TIMEOUT,
        CONF_COMFORT_NEEDS_PRESENCE,
        CONF_SLEEP_ENTITY,
        CONF_SLEEP_STATES,
        CONF_SLEEP_DETECTION,
        CONF_ACTIVITY_ENTITIES,
        CONF_SLEEP_DELAY,
        CONF_SLEEP_EARLIEST,
        CONF_SLEEP_LATEST,
        CONF_BEDTIME,
        CONF_WAKEUP,
    ),
    CONF_SURFACES_SECTION: (
        CONF_FLOOR_CLIMATES,
        CONF_FLOOR_LEAD,
        CONF_CHILD_LOCKS,
        CONF_OWNERS,
        CONF_SUN_EXPOSED,
        CONF_PARTY_ROOM,
    ),
    CONF_PROTECTION_SECTION: (
        CONF_FROST_TEMP,
        CONF_FROST_WHEN_OFF,
        CONF_MOULD_PROTECTION,
    ),
    CONF_CLIMATE_SECTION: (
        CONF_WINDOW_SENSORS,
        CONF_WINDOW_DROP,
        CONF_HUMIDITY_SENSOR,
        CONF_HUMIDITY_LIMIT,
    ),
    CONF_ADVANCED: (CONF_MAX_HOLD, CONF_BOOST_MINUTES),
}
_PRESET_KEYS = (
    CONF_PRESET_COMFORT,
    CONF_PRESET_HOME,
    CONF_PRESET_ACTIVITY,
    CONF_PRESET_ECO,
    CONF_PRESET_SLEEP,
    CONF_PRESET_AWAY,
    CONF_PRESET_BOOST,
)
_PLAN_TEXT_FIELDS = (CONF_PLAN_WEEKDAYS, CONF_PLAN_WEEKEND)


def _basics_schema() -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_NAME): TextSelector(),
            vol.Required(CONF_ROOM_TYPE, default="living"): SelectSelector(
                SelectSelectorConfig(
                    options=ROOM_TYPES,
                    translation_key="room_type",
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Required(CONF_CLIMATE): EntitySelector(
                EntitySelectorConfig(domain="climate")
            ),
            vol.Required(CONF_HEATING_TYPE, default="radiator"): SelectSelector(
                SelectSelectorConfig(
                    options=HEATING_TYPES,
                    translation_key="heating_type",
                    mode=SelectSelectorMode.LIST,
                )
            ),
        }
    )


def template_values(room_type: str) -> dict[str, Any]:
    """Default room settings for a room type."""
    tpl = ROOM_TEMPLATES.get(room_type, ROOM_TEMPLATES["other"])
    return {
        CONF_PLAN_WEEKDAYS: tpl[CONF_PLAN_WEEKDAYS],
        CONF_PLAN_WEEKEND: tpl[CONF_PLAN_WEEKEND],
        CONF_PREHEAT: tpl[CONF_PREHEAT],
        CONF_START_BOOST: tpl[CONF_START_BOOST],
        CONF_COMFORT_NEEDS_PRESENCE: tpl[CONF_COMFORT_NEEDS_PRESENCE],
        CONF_SLEEP_DETECTION: tpl[CONF_SLEEP_DETECTION],
        CONF_HUMIDITY_LIMIT: tpl.get(CONF_HUMIDITY_LIMIT, DEFAULT_HUMIDITY_LIMIT),
        CONF_OCCUPANCY_TIMEOUT: DEFAULT_OCCUPANCY_TIMEOUT,
        CONF_SLEEP_DELAY: DEFAULT_SLEEP_DELAY,
        CONF_SLEEP_EARLIEST: DEFAULT_SLEEP_EARLIEST,
        CONF_SLEEP_LATEST: DEFAULT_SLEEP_LATEST,
        CONF_WINDOW_DROP: False,
        CONF_MAX_HOLD: DEFAULT_MAX_HOLD,
        CONF_BOOST_MINUTES: DEFAULT_BOOST_MINUTES,
        CONF_FLOOR_LEAD: DEFAULT_FLOOR_LEAD,
        CONF_FROST_TEMP: tpl.get("frost", 0.0),
        CONF_FROST_WHEN_OFF: True,
        CONF_MOULD_PROTECTION: True,
        CONF_PARTY_ROOM: room_type in ("living", "kitchen"),
        CONF_SUN_EXPOSED: False,
        CONF_PRESETS: dict(DEFAULT_PRESETS),
        CONF_PLAN_DAYS: {},
    }


def _opt(key: str, values: dict[str, Any]) -> vol.Optional:
    """Optional field pre-filled with the current value (and clearable)."""
    value = values.get(key)
    if value is None or value == [] or value == "":
        return vol.Optional(key)
    return vol.Optional(key, description={"suggested_value": value})


def _details_schema(v: dict[str, Any]) -> vol.Schema:
    binary = EntitySelector(EntitySelectorConfig(domain="binary_sensor", multiple=True))
    presence_entities = EntitySelector(
        EntitySelectorConfig(domain=["binary_sensor", "input_boolean"], multiple=True)
    )
    plan = vol.Schema(
        {
            _opt(CONF_PLAN_WEEKDAYS, v): TextSelector(),
            _opt(CONF_PLAN_WEEKEND, v): TextSelector(),
            vol.Optional(CONF_PREHEAT, default=bool(v.get(CONF_PREHEAT))): BooleanSelector(),
            vol.Optional(
                CONF_START_BOOST, default=int(v.get(CONF_START_BOOST) or 0)
            ): _number(0, 60, 5, "min"),
            _opt(CONF_SCHEDULE, v): EntitySelector(
                EntitySelectorConfig(domain=["schedule", "input_boolean", "binary_sensor"])
            ),
        }
    )
    days_values = v.get(CONF_PLAN_DAYS) or {}
    days = vol.Schema({_opt(key, days_values): TextSelector() for key in DAY_KEYS})
    presence = vol.Schema(
        {
            _opt(CONF_OCCUPANCY_SENSORS, v): presence_entities,
            vol.Optional(
                CONF_OCCUPANCY_TIMEOUT,
                default=v.get(CONF_OCCUPANCY_TIMEOUT, DEFAULT_OCCUPANCY_TIMEOUT),
            ): _number(5, 240, 5, "min"),
            vol.Optional(
                CONF_COMFORT_NEEDS_PRESENCE,
                default=bool(v.get(CONF_COMFORT_NEEDS_PRESENCE, True)),
            ): BooleanSelector(),
            _opt(CONF_SLEEP_ENTITY, v): EntitySelector(
                EntitySelectorConfig(
                    domain=["input_boolean", "binary_sensor", "input_select", "select", "sensor", "switch"]
                )
            ),
            vol.Optional(
                CONF_SLEEP_STATES, default=list(v.get(CONF_SLEEP_STATES) or ["on"])
            ): TextSelector(TextSelectorConfig(multiple=True)),
            vol.Optional(
                CONF_SLEEP_DETECTION, default=bool(v.get(CONF_SLEEP_DETECTION))
            ): BooleanSelector(),
            _opt(CONF_ACTIVITY_ENTITIES, v): EntitySelector(
                EntitySelectorConfig(
                    domain=["light", "media_player", "switch", "binary_sensor", "fan"],
                    multiple=True,
                )
            ),
            vol.Optional(
                CONF_SLEEP_DELAY, default=v.get(CONF_SLEEP_DELAY, DEFAULT_SLEEP_DELAY)
            ): _number(5, 90, 5, "min"),
            vol.Optional(
                CONF_SLEEP_EARLIEST, default=v.get(CONF_SLEEP_EARLIEST, DEFAULT_SLEEP_EARLIEST)
            ): TimeSelector(),
            vol.Optional(
                CONF_SLEEP_LATEST, default=v.get(CONF_SLEEP_LATEST, DEFAULT_SLEEP_LATEST)
            ): TimeSelector(),
            _opt(CONF_BEDTIME, v): TimeSelector(),
            _opt(CONF_WAKEUP, v): TimeSelector(),
        }
    )
    surfaces = vol.Schema(
        {
            _opt(CONF_FLOOR_CLIMATES, v): EntitySelector(
                EntitySelectorConfig(domain="climate", multiple=True)
            ),
            vol.Optional(
                CONF_FLOOR_LEAD, default=v.get(CONF_FLOOR_LEAD, DEFAULT_FLOOR_LEAD)
            ): _number(15, 360, 15, "min"),
            _opt(CONF_CHILD_LOCKS, v): EntitySelector(
                EntitySelectorConfig(domain=["switch", "lock"], multiple=True)
            ),
            _opt(CONF_OWNERS, v): EntitySelector(
                EntitySelectorConfig(domain=["person", "device_tracker"], multiple=True)
            ),
            vol.Optional(CONF_SUN_EXPOSED, default=bool(v.get(CONF_SUN_EXPOSED))): (
                BooleanSelector()
            ),
            vol.Optional(CONF_PARTY_ROOM, default=bool(v.get(CONF_PARTY_ROOM))): (
                BooleanSelector()
            ),
        }
    )
    protection = vol.Schema(
        {
            vol.Optional(
                CONF_FROST_TEMP, default=float(v.get(CONF_FROST_TEMP, 0) or 0)
            ): _number(0, 15, 0.5, "°C"),
            vol.Optional(
                CONF_FROST_WHEN_OFF, default=bool(v.get(CONF_FROST_WHEN_OFF, True))
            ): BooleanSelector(),
            vol.Optional(
                CONF_MOULD_PROTECTION, default=bool(v.get(CONF_MOULD_PROTECTION, True))
            ): BooleanSelector(),
        }
    )
    extras = vol.Schema(
        {
            _opt(CONF_WINDOW_SENSORS, v): binary,
            vol.Optional(CONF_WINDOW_DROP, default=bool(v.get(CONF_WINDOW_DROP))): (
                BooleanSelector()
            ),
            _opt(CONF_HUMIDITY_SENSOR, v): EntitySelector(
                EntitySelectorConfig(domain="sensor", device_class="humidity")
            ),
            vol.Optional(
                CONF_HUMIDITY_LIMIT,
                default=v.get(CONF_HUMIDITY_LIMIT, DEFAULT_HUMIDITY_LIMIT),
            ): _number(40, 90, 1, "%"),
        }
    )
    advanced = vol.Schema(
        {
            vol.Optional(CONF_MAX_HOLD, default=v.get(CONF_MAX_HOLD, DEFAULT_MAX_HOLD)): (
                _number(0.5, 12, 0.5, "h")
            ),
            vol.Optional(
                CONF_BOOST_MINUTES, default=v.get(CONF_BOOST_MINUTES, DEFAULT_BOOST_MINUTES)
            ): _number(5, 180, 5, "min"),
        }
    )
    names = v.get(CONF_PRESETS) or {}
    presets = vol.Schema(
        {
            vol.Required(key, default=names.get(key) or DEFAULT_PRESETS[key]): TextSelector()
            for key in _PRESET_KEYS
        }
    )
    return vol.Schema(
        {
            vol.Required(CONF_PLAN): section(plan, {"collapsed": False}),
            vol.Required(CONF_PLAN_DAYS): section(days, {"collapsed": True}),
            vol.Required(CONF_PRESENCE): section(presence, {"collapsed": False}),
            vol.Required(CONF_SURFACES_SECTION): section(surfaces, {"collapsed": True}),
            vol.Required(CONF_PROTECTION_SECTION): section(protection, {"collapsed": True}),
            vol.Required(CONF_CLIMATE_SECTION): section(extras, {"collapsed": True}),
            vol.Required(CONF_ADVANCED): section(advanced, {"collapsed": True}),
            vol.Required(CONF_PRESETS): section(presets, {"collapsed": True}),
        }
    )


def _flatten(user_input: dict[str, Any]) -> dict[str, Any]:
    """Turn the sectioned form result into the flat stored room settings."""
    data: dict[str, Any] = {}
    for sec, fields in _SECTION_FIELDS.items():
        values = user_input.get(sec) or {}
        for key in fields:
            if key in values and values[key] not in (None, "", []):
                data[key] = values[key]
    for key in _PLAN_TEXT_FIELDS:
        data[key] = ((user_input.get(CONF_PLAN) or {}).get(key) or "").strip()
    days = user_input.get(CONF_PLAN_DAYS) or {}
    data[CONF_PLAN_DAYS] = {k: str(days[k]).strip() for k in DAY_KEYS if days.get(k)}
    data[CONF_PRESETS] = dict(user_input.get(CONF_PRESETS) or DEFAULT_PRESETS)
    return data


def _validate_plan(data: dict[str, Any]) -> bool:
    try:
        for key in _PLAN_TEXT_FIELDS:
            parse_blocks(data.get(key))
        for text in (data.get(CONF_PLAN_DAYS) or {}).values():
            parse_blocks(text)
    except ValueError:
        return False
    return True


def _temps_placeholders(room_type: str) -> dict[str, str]:
    tpl = ROOM_TEMPLATES.get(room_type, ROOM_TEMPLATES["other"])
    keys = ("comfort", "eco", "sleep", "away", "boost")
    return {k: f"{t:g}" for k, t in zip(keys, tpl["temps"], strict=True)}


class RoomHeatingConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up the house (one per Home Assistant)."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            title = user_input.pop(CONF_NAME, DEFAULT_TITLE) or DEFAULT_TITLE
            return self.async_create_entry(title=title, data=_flatten_house(user_input))

        schema = vol.Schema(
            {vol.Required(CONF_NAME, default=DEFAULT_TITLE): TextSelector()}
        ).extend(_house_schema().schema)
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return HouseOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_ROOM: RoomSubentryFlow}


class HouseOptionsFlow(OptionsFlow):
    """Change the house settings."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=_flatten_house(user_input))
        current = dict(self.config_entry.options or self.config_entry.data)
        return self.async_show_form(step_id="init", data_schema=_house_schema(current))


class RoomSubentryFlow(ConfigSubentryFlow):
    """Add or change a room in two steps: basics, then details."""

    def __init__(self) -> None:
        self._basics: dict[str, Any] = {}
        self._values: dict[str, Any] = {}
        self._subentry_id: str | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._validate_basics(user_input, own_id=None)
            if not errors:
                self._basics = dict(user_input)
                self._values = template_values(user_input[CONF_ROOM_TYPE])
                return await self.async_step_details()
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                _basics_schema(), user_input or {}
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        self._subentry_id = subentry.subentry_id
        current = dict(subentry.data)
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._validate_basics(user_input, own_id=subentry.subentry_id)
            if not errors:
                self._basics = dict(user_input)
                old_type = current.get(CONF_ROOM_TYPE)
                if old_type and old_type == user_input[CONF_ROOM_TYPE]:
                    self._values = {**template_values(old_type), **current}
                else:
                    # New room type: offer its defaults, keep the sensors.
                    keep = {
                        k: current[k]
                        for k in (
                            CONF_OCCUPANCY_SENSORS,
                            CONF_WINDOW_SENSORS,
                            CONF_ACTIVITY_ENTITIES,
                            CONF_SLEEP_ENTITY,
                            CONF_SLEEP_STATES,
                            CONF_FLOOR_CLIMATES,
                            CONF_CHILD_LOCKS,
                            CONF_OWNERS,
                            CONF_HUMIDITY_SENSOR,
                            CONF_SCHEDULE,
                            CONF_BEDTIME,
                            CONF_WAKEUP,
                            CONF_PRESETS,
                        )
                        if k in current
                    }
                    self._values = {**template_values(user_input[CONF_ROOM_TYPE]), **keep}
                return await self.async_step_details()
        shown = {
            CONF_NAME: subentry.title,
            CONF_ROOM_TYPE: current.get(CONF_ROOM_TYPE, "other"),
            CONF_CLIMATE: current.get(CONF_CLIMATE),
            CONF_HEATING_TYPE: current.get(CONF_HEATING_TYPE, "radiator"),
        }
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                _basics_schema(), user_input or shown
            ),
            errors=errors,
        )

    async def async_step_details(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = _flatten(user_input)
            if bool(data.get(CONF_BEDTIME)) != bool(data.get(CONF_WAKEUP)):
                errors["base"] = "sleep_window_incomplete"
            elif not _validate_plan(data):
                errors["base"] = "invalid_plan"
            else:
                data[CONF_ROOM_TYPE] = self._basics[CONF_ROOM_TYPE]
                data[CONF_CLIMATE] = self._basics[CONF_CLIMATE]
                data[CONF_HEATING_TYPE] = self._basics.get(CONF_HEATING_TYPE, "radiator")
                title = self._basics[CONF_NAME]
                if self._subentry_id is not None:
                    return self.async_update_and_abort(
                        self._get_entry(),
                        self._get_reconfigure_subentry(),
                        title=title,
                        data=data,
                    )
                return self.async_create_entry(title=title, data=data)
            self._values = {**self._values, **data}
        return self.async_show_form(
            step_id="details",
            data_schema=_details_schema(self._values),
            errors=errors,
            description_placeholders={
                "name": self._basics.get(CONF_NAME, ""),
                **_temps_placeholders(self._basics.get(CONF_ROOM_TYPE, "other")),
            },
        )

    def _validate_basics(
        self, user_input: dict[str, Any], own_id: str | None
    ) -> dict[str, str]:
        errors: dict[str, str] = {}
        climate = user_input.get(CONF_CLIMATE)
        for other in self._get_entry().subentries.values():
            if (
                other.subentry_type == SUBENTRY_ROOM
                and other.subentry_id != own_id
                and other.data.get(CONF_CLIMATE) == climate
            ):
                errors[CONF_CLIMATE] = "climate_in_use"
        return errors
