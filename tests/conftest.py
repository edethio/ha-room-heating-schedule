"""Shared fixtures."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.core import HomeAssistant, ServiceCall

CLIMATE = "climate.thimo"
PRESETS = ["comfort", "eco", "sleep", "away", "boost", "none"]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: Any) -> None:
    """Load integrations from custom_components."""


class FakeClimate:
    """A minimal stand-in for a Better Thermostat entity.

    Several fakes can exist at once; the climate services dispatch on
    ``entity_id``.
    """

    _registry: dict[str, FakeClimate] = {}

    def __init__(self, hass: HomeAssistant, entity_id: str = CLIMATE) -> None:
        self.hass = hass
        self.entity_id = entity_id
        self.calls: list[tuple[str, Any]] = []
        self.current = 19.5
        if not hass.services.has_service("climate", "set_preset_mode"):
            FakeClimate._registry = {}
            hass.services.async_register("climate", "set_preset_mode", _dispatch("_preset"))
            hass.services.async_register("climate", "set_hvac_mode", _dispatch("_hvac"))
            hass.services.async_register("climate", "set_temperature", _dispatch("_temp"))
        FakeClimate._registry[entity_id] = self
        self.set("heat", "eco", 18.0)

    def set(self, hvac: str, preset: str, temp: float, context: Any = None) -> None:
        self.hass.states.async_set(
            self.entity_id,
            hvac,
            {
                "preset_mode": preset,
                "preset_modes": PRESETS,
                "temperature": temp,
                "current_temperature": self.current,
                "min_temp": 5,
                "max_temp": 30,
            },
            context=context,
        )

    def set_current(self, value: float) -> None:
        self.current = value
        st = self.state
        self.set(st.state, st.attributes["preset_mode"], st.attributes["temperature"])

    @property
    def state(self):
        return self.hass.states.get(self.entity_id)

    async def _preset(self, call: ServiceCall) -> None:
        preset = call.data["preset_mode"]
        self.calls.append(("preset", preset))
        temps = {"comfort": 21.0, "eco": 18.0, "sleep": 17.0, "away": 15.0, "boost": 24.0}
        self.set(self.state.state, preset, temps.get(preset, 20.0), call.context)

    async def _hvac(self, call: ServiceCall) -> None:
        mode = call.data["hvac_mode"]
        self.calls.append(("hvac", mode))
        st = self.state
        self.set(mode, st.attributes["preset_mode"], st.attributes["temperature"], call.context)

    async def _temp(self, call: ServiceCall) -> None:
        temp = float(call.data["temperature"])
        self.calls.append(("temp", temp))
        self.set(self.state.state, "none", temp, call.context)


def _dispatch(method: str):
    async def handler(call: ServiceCall) -> None:
        ids = call.data["entity_id"]
        for entity_id in [ids] if isinstance(ids, str) else ids:
            fake = FakeClimate._registry.get(entity_id)
            if fake is not None:
                await getattr(fake, method)(call)

    return handler


@pytest.fixture
def fake_climate(hass: HomeAssistant) -> FakeClimate:
    return FakeClimate(hass)
