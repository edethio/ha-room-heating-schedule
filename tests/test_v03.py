"""End-to-end tests for the v0.3 features."""

from __future__ import annotations

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant

from custom_components.room_heating_schedule.const import DOMAIN
from custom_components.room_heating_schedule.logic import (
    Decision,
    Preset,
    Reason,
    dew_point,
    surface_preset,
)

from .conftest import CLIMATE, FakeClimate
from .test_features import BATH, _goto, _setup, _status, local

FLOOR = "climate.bad_fussboden"


def test_surface_preset_rules() -> None:
    boost = Decision(Preset.BOOST, Reason.START_BOOST)
    assert surface_preset(boost, slow=False, preheating=False) is Preset.BOOST
    assert surface_preset(boost, slow=True, preheating=False) is Preset.COMFORT
    eco = Decision(Preset.ECO, Reason.ECO_TIME)
    assert surface_preset(eco, slow=True, preheating=True) is Preset.COMFORT
    assert surface_preset(eco, slow=False, preheating=True) is Preset.ECO
    drop = Decision(Preset.OFF, Reason.WINDOW_DROP)
    assert surface_preset(drop, slow=True, preheating=False) is None
    night = Decision(Preset.SLEEP, Reason.ASLEEP)
    assert surface_preset(night, slow=True, preheating=True) is Preset.SLEEP


def test_dew_point() -> None:
    assert round(dew_point(20.0, 50.0), 1) == 9.3
    assert round(dew_point(20.0, 100.0), 1) == 20.0


async def test_floor_and_radiator(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    floor = FakeClimate(hass, FLOOR)
    freezer.move_to(local(0, 3, 50))
    await _setup(
        hass, {**BATH, "occupancy_sensors": [], "floor_climates": [FLOOR], "floor_lead": 120}
    )
    # 04:00: the floor starts two hours early, the radiator still waits.
    await _goto(hass, freezer, local(0, 4, 1))
    assert floor.state.attributes["preset_mode"] == "comfort"
    assert fake_climate.state.attributes["preset_mode"] == "eco"
    # 05:31: warm-up boost on the radiator only.
    await _goto(hass, freezer, local(0, 5, 31))
    assert fake_climate.state.attributes["preset_mode"] == "boost"
    assert floor.state.attributes["preset_mode"] == "comfort"
    attrs = hass.states.get("sensor.bad_status").attributes
    assert attrs["surfaces"] == [CLIMATE, FLOOR]


async def test_heat_pump_skips_start_boost(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(local(0, 5, 0))
    await _setup(hass, {**BATH, "occupancy_sensors": []}, {"heat_source": "heat_pump"})
    # Lead 30 min x 1.5 = 45 min: comfort from 05:15, never boost.
    await _goto(hass, freezer, local(0, 5, 16))
    assert _status(hass) == "preheat"
    assert fake_climate.state.attributes["preset_mode"] == "comfort"
    assert hass.states.get("sensor.heizung_heat_source").state == "demand"


async def test_frost_protection(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    keller = {
        "climate_entity": CLIMATE,
        "room_type": "basement",
        "plan_weekdays": "",
        "plan_weekend": "",
        "frost_temp": 5,
        "frost_when_off": True,
    }
    freezer.move_to(local(0, 12, 0))
    await _setup(hass, keller)
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.heizung_heating_mode", "option": "off"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert fake_climate.state.state == "off"

    fake_climate.set_current(4.2)
    await hass.async_block_till_done()
    assert _status(hass) == "frost"
    assert fake_climate.state.state == "heat"
    assert fake_climate.state.attributes["temperature"] == 6.0

    fake_climate.set_current(6.5)
    await hass.async_block_till_done()
    assert _status(hass) == "heating_off"
    assert fake_climate.state.state == "off"


async def test_frost_not_when_off(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(local(0, 12, 0))
    await _setup(
        hass,
        {
            "climate_entity": CLIMATE,
            "room_type": "garage",
            "plan_weekdays": "",
            "plan_weekend": "",
            "frost_temp": 3,
            "frost_when_off": False,
        },
    )
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.heizung_heating_mode", "option": "off"},
        blocking=True,
    )
    fake_climate.set_current(1.0)
    await hass.async_block_till_done()
    assert _status(hass) == "heating_off"
    # In auto mode frost protection still works.
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.heizung_heating_mode", "option": "auto"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert _status(hass) == "frost"


async def test_owner_party_guests(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    hass.states.async_set("person.thimo", "not_home")
    freezer.move_to(local(0, 18, 0))
    await _setup(
        hass,
        {
            "climate_entity": CLIMATE,
            "room_type": "guest",
            "plan_weekdays": "06:00-08:00",
            "plan_weekend": "",
            "owners": ["person.thimo"],
            "party_room": True,
        },
    )
    assert _status(hass) == "eco_time"
    await _goto(hass, freezer, local(0, 18, 20))
    assert _status(hass) == "owner_away"

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.bad_guests"}, blocking=True
    )
    await hass.async_block_till_done()
    assert _status(hass) == "guests"
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.bad_guests"}, blocking=True
    )

    hass.states.async_set("person.thimo", "home")
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.heizung_party"}, blocking=True
    )
    await hass.async_block_till_done()
    assert _status(hass) == "party"
    until = hass.states.get("switch.heizung_party").attributes["until"]
    assert until.startswith("2026-12-15T")
    await _goto(hass, freezer, local(1, 2, 1))
    assert hass.states.get("switch.heizung_party").state == "off"


async def test_mould_protection(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    hass.states.async_set("sensor.bad_feuchte", "85")
    freezer.move_to(local(0, 12, 0))
    await _setup(hass, {**BATH, "occupancy_sensors": [], "humidity_sensor": "sensor.bad_feuchte"})
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.heizung_heating_mode", "option": "vacation"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert _status(hass) == "mould"
    assert fake_climate.state.attributes["preset_mode"] == "eco"
    assert hass.states.get("binary_sensor.bad_ventilate").state == "on"
    assert hass.states.get("sensor.bad_dew_point").state != "unknown"


async def test_set_temperature_for_two_hours(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(local(0, 12, 0))
    await _setup(hass, {**BATH, "occupancy_sensors": []})
    await hass.services.async_call(
        DOMAIN,
        "set_temperature",
        {"entity_id": "sensor.bad_status", "temperature": 22.5},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert fake_climate.state.attributes["temperature"] == 22.5
    assert _status(hass) == "manual"
    await _goto(hass, freezer, local(0, 13, 59))
    assert _status(hass) == "manual"
    await _goto(hass, freezer, local(0, 14, 1))
    assert _status(hass) == "eco_time"
    assert fake_climate.state.attributes["preset_mode"] == "eco"


async def test_notifications_and_source(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    from homeassistant.components import persistent_notification

    hass.states.async_set("binary_sensor.fenster", "off")
    hass.states.async_set("binary_sensor.therme_stoerung", "off")
    freezer.move_to(local(0, 12, 0))
    await _setup(
        hass,
        {**BATH, "occupancy_sensors": [], "window_sensors": ["binary_sensor.fenster"]},
        {
            "heat_source": "gas",
            "source_fault": "binary_sensor.therme_stoerung",
            "window_alert_minutes": 10,
        },
    )
    notes = persistent_notification._async_get_or_create_notifications(hass)
    assert not notes
    hass.states.async_set("binary_sensor.therme_stoerung", "on")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.heizung_heat_source").state == "fault"
    assert any("source_fault" in key for key in notes)

    hass.states.async_set("binary_sensor.fenster", "on")
    await hass.async_block_till_done()
    await _goto(hass, freezer, local(0, 12, 5))
    assert not any("window_open" in key for key in notes)
    await _goto(hass, freezer, local(0, 12, 16))
    assert any("window_open" in key for key in notes)
    hass.states.async_set("binary_sensor.fenster", "off")
    await hass.async_block_till_done()
    await _goto(hass, freezer, local(0, 12, 17))
    assert not any("window_open" in key for key in notes)


async def test_schedule_day_without_comfort(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(local(0, 6, 30))
    entry = await _setup(hass, {**BATH, "occupancy_sensors": []})
    assert _status(hass) == "comfort_time"
    await hass.services.async_call(
        DOMAIN,
        "set_schedule",
        {"entity_id": "sensor.bad_status", "mon": "-"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert next(iter(entry.subentries.values())).data["plan_days"]["mon"] == "-"
    assert _status(hass) == "eco_time"


async def test_bt_presets_and_threshold(
    hass: HomeAssistant, fake_climate: FakeClimate, freezer: FrozenDateTimeFactory
) -> None:
    """Better Thermostat's home/activity presets and outdoor threshold are used."""
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    bt_entry = MockConfigEntry(domain="better_thermostat")
    bt_entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=bt_entry.entry_id, identifiers={("better_thermostat", "bad")}
    )
    reg = er.async_get(hass)
    hass.states.async_remove(CLIMATE)  # registry would pick climate.thimo_2
    climate_entry = reg.async_get_or_create(
        "climate", "better_thermostat", "bad_climate",
        suggested_object_id=CLIMATE.split(".", 1)[1], device_id=device.id,
        config_entry=bt_entry,
    )
    number = reg.async_get_or_create(
        "number", "better_thermostat", "bad_threshold",
        suggested_object_id="bad_outdoor_temperature_threshold",
        original_name="Outdoor Temperature Threshold", device_id=device.id,
        config_entry=bt_entry,
    )
    assert climate_entry.entity_id == CLIMATE, climate_entry.entity_id
    hass.states.async_set(number.entity_id, "20")
    # This thermostat offers Better Thermostat's extra presets.
    import custom_components.room_heating_schedule  # noqa: F401

    from . import conftest

    conftest.PRESETS.extend(["home", "activity"])
    try:
        fake_climate.set("heat", "eco", 18.0)
        hass.states.async_set("sensor.aussen", "18")
        freezer.move_to(local(0, 12, 0))
        await _setup(
            hass,
            {**BATH, "occupancy_sensors": []},
            {"outdoor_sensor": "sensor.aussen", "summer_threshold": 16},
        )
        # House threshold 16 °C would already mean summer; BT's 20 °C does not.
        attrs = hass.states.get("sensor.bad_status").attributes
        assert attrs["summer_threshold"] == 20.0
        assert _status(hass) == "eco_time"
        assert fake_climate.state.attributes["preset_mode"] == "home"

        # BT threshold lowered below the outdoor mean: the room switches off.
        hass.states.async_set(number.entity_id, "15")
        await hass.async_block_till_done()
        assert _status(hass) == "summer"
    finally:
        del conftest.PRESETS[-2:]
