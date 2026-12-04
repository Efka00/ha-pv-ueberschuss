"""Diagnose: fehlen Eingänge?

Version 0.1.0

Changelog:
    0.1.0  2026-12-04  binary_sensor.brain_eingaenge_fehlen.

WARUM
    Im Altsystem fiel ein fehlender Eingang nirgends auf – der Default griff
    still. Dieselbe Fehlerklasse wie der unbemerkte AppDaemon-Importfehler.
    Jetzt: an = mindestens ein Eingang fehlt länger als die Karenz; welche,
    steht im Attribut ``fehlend`` (nur Diagnose, keine Schnittstelle).
    Zusätzlich legt brain.py eine Reparaturmeldung an.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PVConfigEntry
from .brain import Brain
from .entity import BrainEntity, nur_freie
from .lasttypen import HAUPT_IDS


async def async_setup_entry(hass: HomeAssistant, entry: PVConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(nur_freie(hass, [EingaengeFehlen(entry.runtime_data)]))


class EingaengeFehlen(BrainEntity, BinarySensorEntity):

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, brain: Brain) -> None:
        super().__init__(brain, "eingaenge", HAUPT_IDS["eingaenge"])

    @property
    def is_on(self) -> bool | None:
        if self.brain.ergebnis is None:
            return None
        return bool(self.brain.fehlend)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"fehlend": list(self.brain.fehlend)}
