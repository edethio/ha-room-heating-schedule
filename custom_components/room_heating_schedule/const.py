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
    Platform.DATETIME,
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

CONF_VALVE_EXERCISE: Final = "valve_exercise"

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

# ---------------------------------------------------------------- v0.2
# Room type and built-in schedule
CONF_ROOM_TYPE: Final = "room_type"
CONF_PLAN: Final = "plan"  # section in the flow
CONF_PLAN_WEEKDAYS: Final = "plan_weekdays"
CONF_PLAN_WEEKEND: Final = "plan_weekend"
CONF_PLAN_DAYS: Final = "plan_days"  # section with one field per weekday
DAY_KEYS: Final = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
CONF_PREHEAT: Final = "preheat"
CONF_START_BOOST: Final = "start_boost_minutes"
CONF_COMFORT_NEEDS_PRESENCE: Final = "comfort_needs_presence"

# Presence and sleep
CONF_PRESENCE: Final = "presence"  # section
CONF_SLEEP_DETECTION: Final = "sleep_detection"
CONF_SLEEP_ENTITY: Final = "sleep_entity"
CONF_SLEEP_STATES: Final = "sleep_states"
DEFAULT_SLEEP_STATES: Final = ["on"]
CONF_ACTIVITY_ENTITIES: Final = "activity_entities"
CONF_SLEEP_DELAY: Final = "sleep_delay"
CONF_SLEEP_EARLIEST: Final = "sleep_earliest"
CONF_SLEEP_LATEST: Final = "sleep_latest"

# Window and climate
CONF_CLIMATE_SECTION: Final = "climate_extras"  # section
CONF_WINDOW_DROP: Final = "window_drop"
CONF_HUMIDITY_SENSOR: Final = "humidity_sensor"
CONF_HUMIDITY_LIMIT: Final = "humidity_limit"

# Advanced section
CONF_ADVANCED: Final = "advanced"

DEFAULT_SLEEP_DELAY: Final = 20  # minutes
DEFAULT_SLEEP_EARLIEST: Final = "19:00:00"
DEFAULT_SLEEP_LATEST: Final = "11:00:00"
DEFAULT_HUMIDITY_LIMIT: Final = 65  # %
DEFAULT_PREHEAT_MINUTES: Final = 30
PREHEAT_MIN: Final = 5
PREHEAT_MAX: Final = 120
# Leave vacation this long before the return date so the house is warm.
VACATION_RETURN_LEAD: Final = timedelta(hours=3)
# Window detection by temperature drop.
WINDOW_DROP_KELVIN: Final = 0.6
WINDOW_DROP_WINDOW: Final = timedelta(minutes=10)
WINDOW_DROP_HOLD: Final = timedelta(minutes=15)
# Weekly valve exercise outside the heating season (Monday 11:00).
VALVE_EXERCISE_WEEKDAY: Final = 0
VALVE_EXERCISE_HOUR: Final = 11
VALVE_EXERCISE_MINUTES: Final = 5

LEARN_OFF: Final = "off"
LEARN_SUGGEST: Final = "suggest"
LEARN_AUTO: Final = "auto"
LEARN_MODES: Final = [LEARN_OFF, LEARN_SUGGEST, LEARN_AUTO]

ROOM_TYPES: Final = [
    "living",
    "kitchen",
    "bathroom",
    "bedroom",
    "kids",
    "office",
    "hallway",
    "guest",
    "other",
]

# Defaults per room type. "temps" are suggestions for the Better Thermostat
# presets (comfort, eco, sleep, away, boost); the integration never writes
# temperatures itself.
ROOM_TEMPLATES: Final[dict[str, dict]] = {
    "living": {
        "temps": (21.0, 18.0, 17.0, 16.0, 23.0),
        CONF_PLAN_WEEKDAYS: "06:00-08:00, 16:30-22:30",
        CONF_PLAN_WEEKEND: "07:30-23:00",
        CONF_PREHEAT: True,
        CONF_START_BOOST: 0,
        CONF_COMFORT_NEEDS_PRESENCE: True,
        CONF_SLEEP_DETECTION: False,
    },
    "kitchen": {
        "temps": (20.0, 18.0, 16.0, 16.0, 22.0),
        CONF_PLAN_WEEKDAYS: "06:00-08:00, 11:30-13:30, 17:00-20:00",
        CONF_PLAN_WEEKEND: "08:00-20:00",
        CONF_PREHEAT: True,
        CONF_START_BOOST: 0,
        CONF_COMFORT_NEEDS_PRESENCE: True,
        CONF_SLEEP_DETECTION: False,
    },
    "bathroom": {
        "temps": (22.5, 19.0, 19.0, 17.0, 24.0),
        CONF_PLAN_WEEKDAYS: "05:45-07:30, 20:00-22:00",
        CONF_PLAN_WEEKEND: "07:30-10:00, 19:30-22:00",
        CONF_PREHEAT: True,
        CONF_START_BOOST: 20,
        CONF_COMFORT_NEEDS_PRESENCE: False,
        CONF_SLEEP_DETECTION: False,
        CONF_HUMIDITY_LIMIT: 70,
    },
    "bedroom": {
        "temps": (18.0, 17.0, 17.0, 16.0, 21.0),
        CONF_PLAN_WEEKDAYS: "06:00-07:00, 21:30-22:30",
        CONF_PLAN_WEEKEND: "07:30-09:00, 22:00-23:00",
        CONF_PREHEAT: True,
        CONF_START_BOOST: 0,
        CONF_COMFORT_NEEDS_PRESENCE: False,
        CONF_SLEEP_DETECTION: True,
    },
    "kids": {
        "temps": (20.0, 18.0, 18.0, 16.0, 22.0),
        CONF_PLAN_WEEKDAYS: "06:30-07:30, 14:00-20:30",
        CONF_PLAN_WEEKEND: "08:00-20:30",
        CONF_PREHEAT: True,
        CONF_START_BOOST: 0,
        CONF_COMFORT_NEEDS_PRESENCE: True,
        CONF_SLEEP_DETECTION: True,
    },
    "office": {
        "temps": (21.0, 18.0, 16.0, 16.0, 23.0),
        CONF_PLAN_WEEKDAYS: "08:00-17:00",
        CONF_PLAN_WEEKEND: "",
        CONF_PREHEAT: True,
        CONF_START_BOOST: 0,
        CONF_COMFORT_NEEDS_PRESENCE: True,
        CONF_SLEEP_DETECTION: False,
    },
    "hallway": {
        "temps": (18.0, 17.0, 16.0, 15.0, 20.0),
        CONF_PLAN_WEEKDAYS: "06:00-08:00, 16:00-22:00",
        CONF_PLAN_WEEKEND: "07:30-22:00",
        CONF_PREHEAT: False,
        CONF_START_BOOST: 0,
        CONF_COMFORT_NEEDS_PRESENCE: False,
        CONF_SLEEP_DETECTION: False,
    },
    "guest": {
        "temps": (20.0, 16.0, 18.0, 15.0, 22.0),
        CONF_PLAN_WEEKDAYS: "",
        CONF_PLAN_WEEKEND: "",
        CONF_PREHEAT: True,
        CONF_START_BOOST: 0,
        CONF_COMFORT_NEEDS_PRESENCE: True,
        CONF_SLEEP_DETECTION: True,
    },
    "other": {
        "temps": (20.0, 17.0, 17.0, 16.0, 22.0),
        CONF_PLAN_WEEKDAYS: "06:00-22:00",
        CONF_PLAN_WEEKEND: "07:00-23:00",
        CONF_PREHEAT: False,
        CONF_START_BOOST: 0,
        CONF_COMFORT_NEEDS_PRESENCE: True,
        CONF_SLEEP_DETECTION: False,
    },
}

CARD_URL: Final = "/room_heating_schedule/room-heating-card.js"
SERVICE_SET_SCHEDULE: Final = "set_schedule"
