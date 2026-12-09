"""End-to-end tests with a fake Better Thermostat."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.core import Context, HomeAssistant
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.room_heating_schedule.const import (
    CONF_ALARM_ENTITY,
    CONF_AWAY_DELAY,
    CONF_CLIMATE,
    CONF_MOTION_SENSORS,
    CONF_OUTDOOR_SENSOR,
    CONF_PERSONS,
    CONF_SCHEDULE,
    CONF_WINDOW_SENSORS,
    DOMAIN,
)

from .conftest import CLIMATE, FakeClimate

HOUSE = {
    CONF_ALARM_ENTITY: "alarm_control_panel.house",
    CONF_PERSONS: ["person.mama", "person.papa"],
    CONF_MOTION_SENSORS: ["binary_sensor.hall_motion"],
    CONF_AWAY_DELAY: 15,
    CONF_OUTDOOR_SENSOR: "sensor.outdoor",
}
ROOM = {
    CONF_CLIMATE: CLIMATE,
    CONF_SCHEDULE: "schedule.thimo",
    CONF_WINDOW_SENSORS: ["binary_sensor.thimo_window"],
}


def _base_states(hass: HomeAssistant) -> None:
    hass.states.async_set("alarm_control_panel.house", "disarmed")
    hass.states.async_set("person.mama", "home")
    hass.states.async_set("person.papa", "not_home")
    hass.states.async_set("binary_sensor.hall_motion", "off")
    hass.states.async_set("sensor.outdoor", "4.5")
    hass.states.async_set("schedule.thimo", "on")
    hass.states.async_set("binary_sensor.thimo_window", "off")


async def _setup(
    hass: HomeAssistant, house: dict[str, Any] = HOUSE, room: dict[str, Any] = ROOM
) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Heizung",
        unique_id=DOMAIN,
        data=house,
        subentries_data=[
            ConfigSubentryData(
                data=room, subentry_type="room", title="Thimo", unique_id=None
            )
        ],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _go_live(hass: HomeAssistant) -> None:
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.heizung_dry_run"}, blocking=True
    )
    await hass.async_block_till_done()


async def test_dry_run_then_live(hass: HomeAssistant, fake_climate: FakeClimate) -> None:
    _base_states(hass)
    await _setup(hass)

    assert hass.states.get("switch.heizung_dry_run").state == "on"
    assert hass.states.get("sensor.thimo_status").state == "comfort_time"
    assert hass.states.get("sensor.thimo_preset").state == "comfort"
    assert fake_climate.calls == []  # dry run: nothing sent

    await _go_live(hass)
    assert fake_climate.calls == [("preset", "comfort")]
    assert fake_climate.state.attributes["preset_mode"] == "comfort"
    # Our own change must not count as a manual change.
    assert hass.states.get("binary_sensor.thimo_manual_change").state == "off"


async def test_schedule_and_alarm(hass: HomeAssistant, fake_climate: FakeClimate) -> None:
    _base_states(hass)
    await _setup(hass)
    await _go_live(hass)

    hass.states.async_set("schedule.thimo", "off")
    await hass.async_block_till_done()
    assert fake_climate.state.attributes["preset_mode"] == "eco"

    hass.states.async_set("alarm_control_panel.house", "armed_night")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.heizung_house_state").state == "night"
    assert fake_climate.state.attributes["preset_mode"] == "sleep"

    hass.states.async_set("alarm_control_panel.house", "armed_away")
    await hass.async_block_till_done()
    assert fake_climate.state.attributes["preset_mode"] == "away"


async def test_away_after_delay(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    _base_states(hass)
    await _setup(hass)
    await _go_live(hass)

    hass.states.async_set("person.mama", "not_home")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.heizung_house_state").state == "home"

    freezer.tick(timedelta(minutes=16))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.heizung_house_state").state == "away"
    assert fake_climate.state.attributes["preset_mode"] == "away"

    # Motion (e.g. a guest without the app) brings the house back home.
    hass.states.async_set("binary_sensor.hall_motion", "on")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.heizung_house_state").state == "home"
    assert fake_climate.state.attributes["preset_mode"] == "comfort"


async def test_manual_change_holds_then_back_to_auto(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    _base_states(hass)
    await _setup(hass)
    await _go_live(hass)
    freezer.tick(timedelta(minutes=1))

    # A parent turns the thermostat up (a context that is not ours).
    fake_climate.set("heat", "none", 23.0, Context())
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.thimo_manual_change").state == "on"
    assert hass.states.get("sensor.thimo_status").state == "manual"
    assert hass.states.get("sensor.thimo_back_to_auto_at").state != "unknown"

    # The schedule changes: hold ends at the next boundary, but the brain
    # must not override the manual temperature while the hold lasts.
    fake_climate.calls.clear()
    freezer.tick(timedelta(minutes=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert fake_climate.calls == []

    await hass.services.async_call(
        "button", "press", {"entity_id": "button.thimo_back_to_auto"}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.thimo_manual_change").state == "off"
    assert fake_climate.state.attributes["preset_mode"] == "comfort"


async def test_hold_expires_after_max(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    _base_states(hass)
    await _setup(hass)
    await _go_live(hass)
    freezer.tick(timedelta(minutes=1))

    fake_climate.set("heat", "none", 23.0, Context())
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.thimo_manual_change").state == "on"

    freezer.tick(timedelta(hours=4, minutes=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.thimo_manual_change").state == "off"
    assert fake_climate.state.attributes["preset_mode"] == "comfort"


async def test_window_open_leaves_room_alone(
    hass: HomeAssistant, fake_climate: FakeClimate
) -> None:
    _base_states(hass)
    await _setup(hass)
    await _go_live(hass)
    fake_climate.calls.clear()

    hass.states.async_set("binary_sensor.thimo_window", "on")
    hass.states.async_set("schedule.thimo", "off")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.thimo_status").state == "window_open"
    assert fake_climate.calls == []


async def test_summer_turns_heating_off_and_mode_select(
    hass: HomeAssistant, fake_climate: FakeClimate
) -> None:
    _base_states(hass)
    hass.states.async_set("sensor.outdoor", "21")
    await _setup(hass)
    await _go_live(hass)
    assert hass.states.get("binary_sensor.heizung_heating_season").state == "off"
    assert fake_climate.state.state == "off"


async def test_vacation_and_off_modes(hass: HomeAssistant, fake_climate: FakeClimate) -> None:
    _base_states(hass)
    await _setup(hass)
    await _go_live(hass)

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.heizung_heating_mode", "option": "vacation"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert fake_climate.state.attributes["preset_mode"] == "away"

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.heizung_heating_mode", "option": "off"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert fake_climate.state.state == "off"

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.heizung_heating_mode", "option": "auto"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert fake_climate.state.state == "heat"
    assert fake_climate.state.attributes["preset_mode"] == "comfort"


async def test_boost(hass: HomeAssistant, fake_climate: FakeClimate, freezer) -> None:
    _base_states(hass)
    await _setup(hass)
    await _go_live(hass)

    await hass.services.async_call(
        "button", "press", {"entity_id": "button.thimo_boost"}, blocking=True
    )
    await hass.async_block_till_done()
    assert fake_climate.state.attributes["preset_mode"] == "boost"

    freezer.tick(timedelta(minutes=31))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert fake_climate.state.attributes["preset_mode"] == "comfort"


async def test_room_automatic_switch(hass: HomeAssistant, fake_climate: FakeClimate) -> None:
    _base_states(hass)
    await _setup(hass)
    await _go_live(hass)
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.thimo_automatic"}, blocking=True
    )
    await hass.async_block_till_done()
    fake_climate.calls.clear()
    hass.states.async_set("schedule.thimo", "off")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.thimo_status").state == "disabled"
    assert fake_climate.calls == []


async def test_unload(hass: HomeAssistant, fake_climate: FakeClimate) -> None:
    _base_states(hass)
    entry = await _setup(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
