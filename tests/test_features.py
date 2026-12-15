"""End-to-end tests for the v0.2 features."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.room_heating_schedule.const import DOMAIN

from .conftest import CLIMATE, FakeClimate


def local(day: int, hour: int, minute: int = 0) -> datetime:
    """Local time on Monday 14 Dec 2026 + ``day`` days."""
    base = datetime(2026, 12, 14, hour, minute, tzinfo=dt_util.get_default_time_zone())
    return base + timedelta(days=day)


async def _setup(hass: HomeAssistant, room: dict[str, Any], house: dict | None = None):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Heizung",
        unique_id=DOMAIN,
        data=house or {},
        subentries_data=[
            ConfigSubentryData(data=room, subentry_type="room", title="Bad", unique_id=None)
        ],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.heizung_dry_run"}, blocking=True
    )
    await hass.async_block_till_done()
    return entry


async def _goto(hass: HomeAssistant, freezer: FrozenDateTimeFactory, when: datetime) -> None:
    freezer.move_to(when)
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


def _status(hass: HomeAssistant, room: str = "bad") -> str:
    return hass.states.get(f"sensor.{room}_status").state


BATH = {
    "climate_entity": CLIMATE,
    "room_type": "bathroom",
    "plan_weekdays": "06:00-07:00",
    "plan_weekend": "",
    "preheat": True,
    "start_boost_minutes": 10,
    "comfort_needs_presence": False,
    "occupancy_sensors": ["binary_sensor.bad_presence"],
}


async def test_builtin_plan_preheat_and_warmup_boost(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(local(0, 4, 0))
    hass.states.async_set("binary_sensor.bad_presence", "off")
    freezer.move_to(local(0, 5, 0))
    await _setup(hass, BATH)
    assert _status(hass) == "eco_time"
    assert hass.states.get("sensor.bad_next_change").state == dt_util.as_utc(
        local(0, 5, 30)
    ).isoformat()

    await _goto(hass, freezer, local(0, 5, 31))
    assert _status(hass) == "start_boost"
    assert fake_climate.state.attributes["preset_mode"] == "boost"

    await _goto(hass, freezer, local(0, 5, 45))
    assert _status(hass) == "preheat"
    assert fake_climate.state.attributes["preset_mode"] == "comfort"

    # Nobody in the bathroom, but it must stay warm (presence not required).
    await _goto(hass, freezer, local(0, 6, 15))
    assert _status(hass) == "comfort_time"

    await _goto(hass, freezer, local(0, 7, 1))
    assert _status(hass) == "eco_time"
    assert fake_climate.state.attributes["preset_mode"] == "eco"

    attrs = hass.states.get("sensor.bad_status").attributes
    assert attrs["plan_today"] == [[360, 420]]
    assert attrs["suggested_temperatures"]["comfort"] == 22.5


async def test_sleep_detection(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    room = {
        "climate_entity": CLIMATE,
        "room_type": "bedroom",
        "plan_weekdays": "",
        "plan_weekend": "",
        "occupancy_sensors": ["binary_sensor.bed_presence"],
        "activity_entities": ["light.bedroom"],
        "sleep_detection": True,
        "comfort_needs_presence": False,
    }
    hass.states.async_set("binary_sensor.bed_presence", "on")
    hass.states.async_set("light.bedroom", "on")
    freezer.move_to(local(0, 22, 0))
    await _setup(hass, room)
    assert hass.states.get("switch.bad_sleep_detection").state == "on"
    assert hass.states.get("binary_sensor.bad_asleep").state == "off"

    hass.states.async_set("light.bedroom", "off")
    await hass.async_block_till_done()
    await _goto(hass, freezer, local(0, 22, 10))
    assert hass.states.get("binary_sensor.bad_asleep").state == "off"
    await _goto(hass, freezer, local(0, 22, 25))
    assert hass.states.get("binary_sensor.bad_asleep").state == "on"
    assert _status(hass) == "asleep"
    assert fake_climate.state.attributes["preset_mode"] == "sleep"

    # Light on in the morning: awake.
    await _goto(hass, freezer, local(1, 6, 30))
    hass.states.async_set("light.bedroom", "on")
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.bad_asleep").state == "off"
    # Awake and in the room, outside comfort times: Better Thermostat's
    # "activity" preset (falls back to comfort on thermostats without it).
    assert _status(hass) == "activity"

    # Switching detection off falls back to the (empty) fixed times.
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.bad_sleep_detection"}, blocking=True
    )
    assert hass.states.get("switch.bad_sleep_detection").state == "off"


async def test_learning_auto_and_adopt(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(local(0, 17, 0))
    hass.states.async_set("binary_sensor.bad_presence", "off")
    freezer.move_to(local(0, 18, 30))
    entry = await _setup(hass, {**BATH, "preheat": False, "start_boost_minutes": 0})
    assert hass.states.get("select.bad_learning").state == "off"
    assert _status(hass) == "eco_time"

    room = next(iter(entry.runtime_data.rooms.values()))
    for slot in range(72, 80):  # 18:00-20:00
        room.model.probs[0][slot] = 0.9
    room.model.days_seen = [2] * 7

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.bad_learning", "option": "auto"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert _status(hass) == "learned_comfort"
    assert fake_climate.state.attributes["preset_mode"] == "comfort"

    await hass.services.async_call(
        "button", "press", {"entity_id": "button.bad_adopt_learned_schedule"}, blocking=True
    )
    await hass.async_block_till_done()
    subentry = next(iter(entry.subentries.values()))
    assert subentry.data["plan_days"]["mon"] == "18:00-20:00"
    # The learning data survives the reload.
    room = next(iter(entry.runtime_data.rooms.values()))
    assert room.model.probs[0][72] == 0.9
    assert hass.states.get("select.bad_learning").state == "auto"


async def test_learning_records_occupancy(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    hass.states.async_set("binary_sensor.bad_presence", "on")
    freezer.move_to(local(0, 6, 0))
    entry = await _setup(hass, BATH)
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.bad_learning", "option": "suggest"},
        blocking=True,
    )
    for minute in range(1, 17):
        await _goto(hass, freezer, local(0, 6, minute))
    room = next(iter(entry.runtime_data.rooms.values()))
    assert room.model.probs[0][24] > 0.2  # 06:00 slot learned
    assert room.model.probs[0][23] == 0.0


async def test_window_drop(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(local(0, 6, 10))
    await _setup(hass, {**BATH, "window_drop": True, "occupancy_sensors": []})
    assert _status(hass) == "comfort_time"

    def temp(value: float) -> None:
        st = fake_climate.state
        hass.states.async_set(CLIMATE, st.state, {**st.attributes, "current_temperature": value})

    temp(21.0)
    await _goto(hass, freezer, local(0, 6, 11))
    temp(20.8)
    await _goto(hass, freezer, local(0, 6, 12))
    temp(20.2)
    await _goto(hass, freezer, local(0, 6, 13))
    await _goto(hass, freezer, local(0, 6, 14))
    assert _status(hass) == "window_drop"
    assert fake_climate.state.state == "off"

    await _goto(hass, freezer, local(0, 6, 30))
    assert _status(hass) == "comfort_time"
    assert fake_climate.state.state == "heat"


async def test_vacation_return_and_heat_demand(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(local(0, 6, 10))
    await _setup(hass, {**BATH, "occupancy_sensors": []})
    assert hass.states.get("sensor.heizung_heat_demand").state == "1"

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.heizung_heating_mode", "option": "vacation"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("sensor.heizung_heat_demand").state == "0"
    await hass.services.async_call(
        "datetime",
        "set_value",
        {
            "entity_id": "datetime.heizung_back_from_vacation",
            "datetime": local(2, 12, 0).isoformat(),
        },
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get("select.heizung_heating_mode").state == "vacation"

    await _goto(hass, freezer, local(2, 8, 30))
    assert hass.states.get("select.heizung_heating_mode").state == "vacation"
    await _goto(hass, freezer, local(2, 9, 1))
    assert hass.states.get("select.heizung_heating_mode").state == "auto"
    assert hass.states.get("datetime.heizung_back_from_vacation").state == "unknown"


async def test_set_schedule_service(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(local(0, 9, 0))
    entry = await _setup(hass, BATH)
    assert _status(hass) == "eco_time"
    await hass.services.async_call(
        DOMAIN,
        "set_schedule",
        {"entity_id": "sensor.bad_status", "weekdays": "8:30-10:00", "sat": "09:00-11:00"},
        blocking=True,
    )
    await hass.async_block_till_done()
    data = next(iter(entry.subentries.values())).data
    assert data["plan_weekdays"] == "08:30-10:00"
    assert data["plan_days"] == {"sat": "09:00-11:00"}
    assert _status(hass) == "comfort_time"


async def test_sleep_helper(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    """A helper set by the user's own automation switches the room to sleep."""
    room = {
        "climate_entity": CLIMATE,
        "room_type": "bedroom",
        "plan_weekdays": "06:00-23:00",
        "plan_weekend": "",
        "sleep_entity": "input_select.thimo_modus",
        "sleep_states": ["Schlafen"],
        "bedtime": "23:30:00",
        "wakeup": "06:00:00",
    }
    hass.states.async_set("input_select.thimo_modus", "Wach")
    freezer.move_to(local(0, 21, 0))
    await _setup(hass, room)
    assert _status(hass) == "comfort_time"
    assert hass.states.get("binary_sensor.bad_asleep").state == "off"
    # No presence sensor: no detection switch, but the asleep sensor exists.
    assert hass.states.get("switch.bad_sleep_detection") is None

    hass.states.async_set("input_select.thimo_modus", "schlafen")
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.bad_asleep").state == "on"
    assert _status(hass) == "asleep"
    assert fake_climate.state.attributes["preset_mode"] == "sleep"

    # The fixed bedtime is ignored while a sleep sensor is configured.
    hass.states.async_set("input_select.thimo_modus", "Wach")
    await hass.async_block_till_done()
    await _goto(hass, freezer, local(0, 23, 45))
    assert _status(hass) == "eco_time"
