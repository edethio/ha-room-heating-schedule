"""Unit tests for the built-in schedule, learning and sleep detection."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from custom_components.room_heating_schedule.plan import (
    OccupancyModel,
    SleepDetector,
    build_week,
    format_blocks,
    parse_blocks,
    plan_state,
    shift_night,
    temperature_drop,
    unshift_night,
)

MONDAY = datetime(2026, 12, 14)  # a Monday


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return MONDAY + timedelta(days=day, hours=hour, minutes=minute)


def test_parse_and_format() -> None:
    assert parse_blocks("06:00-08:00, 18:30-22:00") == [(360, 480), (1110, 1320)]
    assert parse_blocks("18:00-20:00; 6:00-7:00\n19:00-21:00") == [(360, 420), (1080, 1260)]
    assert parse_blocks("22:00-24:00") == [(1320, 1440)]
    assert parse_blocks("23:00-01:00") == [(0, 60), (1380, 1440)]
    assert parse_blocks("") == []
    assert parse_blocks(None) == []
    assert format_blocks(parse_blocks("6:00-8:00")) == "06:00-08:00"


@pytest.mark.parametrize("bad", ["morgens", "06:00", "25:00-26:00", "06:70-07:00", "07:00-07:00"])
def test_parse_rejects(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_blocks(bad)


def test_build_week_overrides() -> None:
    week = build_week("06:00-08:00", "09:00-10:00", {4: "05:00-06:00", 6: ""})
    assert week[0] == [(360, 480)]
    assert week[4] == [(300, 360)]
    assert week[5] == [(540, 600)]
    assert week[6] == [(540, 600)]


def test_plan_state_preheat_and_boost() -> None:
    week = build_week("06:00-07:00", "")
    st = plan_state(week, at(0, 5, 20), lead=30, start_boost=10)
    assert not st.comfort
    assert st.next_change == at(0, 5, 30)
    st = plan_state(week, at(0, 5, 32), lead=30, start_boost=10)
    assert st.comfort and st.preheating and st.start_boost
    st = plan_state(week, at(0, 5, 45), lead=30, start_boost=10)
    assert st.comfort and st.preheating and not st.start_boost
    st = plan_state(week, at(0, 6, 30), lead=30, start_boost=10)
    assert st.comfort and not st.preheating
    assert st.next_change == at(0, 7, 0)
    st = plan_state(week, at(0, 7, 0), lead=30)
    assert not st.comfort
    assert st.next_change == at(1, 5, 30)


def test_plan_state_preheat_over_midnight() -> None:
    week = build_week("00:15-01:00", "")
    st = plan_state(week, at(0, 23, 50), lead=30)
    assert st.comfort and st.preheating
    st = plan_state(week, at(0, 23, 40), lead=30)
    assert not st.comfort
    assert st.next_change == at(0, 23, 45)


def test_occupancy_model() -> None:
    model = OccupancyModel()
    for _ in range(6):
        for slot in range(24, 28):  # 06:00-07:00
            model.update(0, slot, 1.0)
        model.update(0, 30, 0.2)
    assert model.blocks(0) == [(360, 420)]
    assert not model.trained(0)
    model.count_day(0)
    model.count_day(0)
    assert model.trained(0)
    again = OccupancyModel.from_dict(model.as_dict())
    assert again.blocks(0) == [(360, 420)]
    assert OccupancyModel.from_dict({"probs": "junk"}).blocks(0) == []


def test_sleep_detector() -> None:
    det = SleepDetector()
    t0 = at(0, 22)
    delay = timedelta(minutes=20)
    assert not det.update(t0, True, False, True, delay)
    assert not det.update(t0 + timedelta(minutes=10), True, False, True, delay)
    assert det.update(t0 + timedelta(minutes=21), True, False, True, delay)
    # Light on: awake immediately.
    assert not det.update(t0 + timedelta(minutes=30), True, True, True, delay)
    # Outside the plausible window nobody sleeps.
    assert not det.update(t0 + timedelta(hours=2), True, False, False, delay)


def test_night_shift_roundtrip() -> None:
    for minute in (23 * 60 + 30, 30, 22 * 60):
        assert unshift_night(shift_night(minute)) == minute
    # 23:30 and 00:30 average to midnight, not to noon.
    avg = (shift_night(23 * 60 + 30) + shift_night(30)) / 2
    assert unshift_night(avg) == 0


def test_temperature_drop() -> None:
    samples = [(0, 20.5), (60, 20.4), (120, 19.8)]
    assert temperature_drop(samples, 120, 600, 0.6)
    assert not temperature_drop(samples, 120, 600, 1.0)
    assert not temperature_drop([(0, 20.0)], 0, 600, 0.6)
