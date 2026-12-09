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
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TimeSelector,
)

from .const import (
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
    SUBENTRY_ROOM,
)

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


def _house_schema() -> vol.Schema:
    return vol.Schema(
        {
            vol.Optional(CONF_ALARM_ENTITY): EntitySelector(
                EntitySelectorConfig(
                    domain=["alarm_control_panel", "input_select", "select", "sensor"]
                )
            ),
            vol.Optional(
                CONF_ALARM_AWAY_STATES, default=DEFAULT_ALARM_AWAY_STATES
            ): TextSelector(TextSelectorConfig(multiple=True)),
            vol.Optional(
                CONF_ALARM_NIGHT_STATES, default=DEFAULT_ALARM_NIGHT_STATES
            ): TextSelector(TextSelectorConfig(multiple=True)),
            vol.Optional(CONF_PERSONS): EntitySelector(
                EntitySelectorConfig(domain="person", multiple=True)
            ),
            vol.Optional(CONF_MOTION_SENSORS): EntitySelector(
                EntitySelectorConfig(domain="binary_sensor", multiple=True)
            ),
            vol.Optional(CONF_MOTION_WINDOW, default=DEFAULT_MOTION_WINDOW): _number(
                5, 240, 5, "min"
            ),
            vol.Optional(CONF_AWAY_DELAY, default=DEFAULT_AWAY_DELAY): _number(
                0, 120, 1, "min"
            ),
            vol.Optional(CONF_OUTDOOR_SENSOR): EntitySelector(
                EntitySelectorConfig(domain="sensor", device_class="temperature")
            ),
            vol.Optional(
                CONF_SUMMER_THRESHOLD, default=DEFAULT_SUMMER_THRESHOLD
            ): _number(5, 25, 0.5, "°C"),
            vol.Optional(
                CONF_SUMMER_HYSTERESIS, default=DEFAULT_SUMMER_HYSTERESIS
            ): _number(0, 5, 0.5, "K"),
        }
    )


def _room_schema() -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_NAME): TextSelector(),
            vol.Required(CONF_CLIMATE): EntitySelector(
                EntitySelectorConfig(domain="climate")
            ),
            vol.Optional(CONF_SCHEDULE): EntitySelector(
                EntitySelectorConfig(
                    domain=["schedule", "input_boolean", "binary_sensor"]
                )
            ),
            vol.Optional(CONF_BEDTIME): TimeSelector(),
            vol.Optional(CONF_WAKEUP): TimeSelector(),
            vol.Optional(CONF_OCCUPANCY_SENSORS): EntitySelector(
                EntitySelectorConfig(domain="binary_sensor", multiple=True)
            ),
            vol.Optional(
                CONF_OCCUPANCY_TIMEOUT, default=DEFAULT_OCCUPANCY_TIMEOUT
            ): _number(5, 240, 5, "min"),
            vol.Optional(CONF_WINDOW_SENSORS): EntitySelector(
                EntitySelectorConfig(domain="binary_sensor", multiple=True)
            ),
            vol.Optional(CONF_MAX_HOLD, default=DEFAULT_MAX_HOLD): _number(
                0.5, 12, 0.5, "h"
            ),
            vol.Optional(CONF_BOOST_MINUTES, default=DEFAULT_BOOST_MINUTES): _number(
                5, 180, 5, "min"
            ),
            vol.Required(CONF_PRESETS): section(
                vol.Schema(
                    {
                        vol.Required(key, default=DEFAULT_PRESETS[key]): TextSelector()
                        for key in (
                            CONF_PRESET_COMFORT,
                            CONF_PRESET_ECO,
                            CONF_PRESET_SLEEP,
                            CONF_PRESET_AWAY,
                            CONF_PRESET_BOOST,
                        )
                    }
                ),
                {"collapsed": True},
            ),
        }
    )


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
            return self.async_create_entry(title=title, data=user_input)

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
            return self.async_create_entry(data=user_input)
        current = dict(self.config_entry.options or self.config_entry.data)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(_house_schema(), current),
        )


class RoomSubentryFlow(ConfigSubentryFlow):
    """Add or change a room."""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._validate(user_input, own_id=None)
            if not errors:
                data = dict(user_input)
                title = data.pop(CONF_NAME)
                return self.async_create_entry(title=title, data=data)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                _room_schema(), user_input or {}
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._validate(user_input, own_id=subentry.subentry_id)
            if not errors:
                data = dict(user_input)
                title = data.pop(CONF_NAME)
                return self.async_update_and_abort(
                    self._get_entry(), subentry, title=title, data=data
                )
        current = {CONF_NAME: subentry.title, **subentry.data}
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                _room_schema(), user_input or current
            ),
            errors=errors,
        )

    def _validate(self, user_input: dict[str, Any], own_id: str | None) -> dict[str, str]:
        errors: dict[str, str] = {}
        if bool(user_input.get(CONF_BEDTIME)) != bool(user_input.get(CONF_WAKEUP)):
            errors["base"] = "sleep_window_incomplete"
        climate = user_input.get(CONF_CLIMATE)
        for other in self._get_entry().subentries.values():
            if (
                other.subentry_type == SUBENTRY_ROOM
                and other.subentry_id != own_id
                and other.data.get(CONF_CLIMATE) == climate
            ):
                errors[CONF_CLIMATE] = "climate_in_use"
        return errors
