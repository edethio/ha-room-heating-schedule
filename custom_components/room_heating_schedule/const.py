"""Constants for Room Heating Schedule."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

from homeassistant.const import Platform

DOMAIN: Final = "room_heating_schedule"
SUBENTRY_ROOM: Final = "room"

PLATFORMS: Final = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

# House settings
CONF_ALARM_ENTITY: Final = "alarm_entity"
CONF_ALARM_AWAY_STATES: Final = "alarm_away_states"
CONF_ALARM_NIGHT_STATES: Final = "alarm_night_states"
CONF_PERSONS: Final = "persons"
CONF_MOTION_SENSORS: Final = "motion_sensors"
CONF_MOTION_WINDOW: Final = "motion_window"
CONF_AWAY_DELAY: Final = "away_delay"
CONF_OUTDOOR_SENSOR: Final = "outdoor_sensor"
CONF_SUMMER_THRESHOLD: Final = "summer_threshold"
CONF_SUMMER_HYSTERESIS: Final = "summer_hysteresis"

DEFAULT_ALARM_AWAY_STATES: Final = ["armed_away", "armed_vacation", "away"]
DEFAULT_ALARM_NIGHT_STATES: Final = ["armed_night", "night"]
DEFAULT_MOTION_WINDOW: Final = 30  # minutes
DEFAULT_AWAY_DELAY: Final = 15  # minutes
DEFAULT_SUMMER_THRESHOLD: Final = 16.0  # °C, 24 h mean
DEFAULT_SUMMER_HYSTERESIS: Final = 2.0  # K

# Room settings
CONF_CLIMATE: Final = "climate_entity"
CONF_SCHEDULE: Final = "schedule_entity"
CONF_BEDTIME: Final = "bedtime"
CONF_WAKEUP: Final = "wakeup"
CONF_OCCUPANCY_SENSORS: Final = "occupancy_sensors"
CONF_OCCUPANCY_TIMEOUT: Final = "occupancy_timeout"
CONF_WINDOW_SENSORS: Final = "window_sensors"
CONF_MAX_HOLD: Final = "max_hold"
CONF_BOOST_MINUTES: Final = "boost_minutes"
CONF_PRESETS: Final = "presets"
CONF_PRESET_COMFORT: Final = "preset_comfort"
CONF_PRESET_ECO: Final = "preset_eco"
CONF_PRESET_SLEEP: Final = "preset_sleep"
CONF_PRESET_AWAY: Final = "preset_away"
CONF_PRESET_BOOST: Final = "preset_boost"

DEFAULT_OCCUPANCY_TIMEOUT: Final = 30  # minutes
DEFAULT_MAX_HOLD: Final = 4  # hours
DEFAULT_BOOST_MINUTES: Final = 30
DEFAULT_PRESETS: Final = {
    CONF_PRESET_COMFORT: "comfort",
    CONF_PRESET_ECO: "eco",
    CONF_PRESET_SLEEP: "sleep",
    CONF_PRESET_AWAY: "away",
    CONF_PRESET_BOOST: "boost",
}

# Runtime
TICK_INTERVAL: Final = timedelta(minutes=1)
SAMPLE_INTERVAL: Final = timedelta(minutes=15)
MEAN_WINDOW: Final = timedelta(hours=24)
# Changes on the thermostat within this time after we sent a command are
# treated as the echo of our own command, never as a manual change.
COMMAND_GRACE: Final = timedelta(seconds=20)
# Do not resend the same command more often than this.
COMMAND_REPEAT: Final = timedelta(minutes=2)

STORAGE_VERSION: Final = 1
