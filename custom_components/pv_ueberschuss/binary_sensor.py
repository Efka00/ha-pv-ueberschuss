"""Diagnose: fehlen Eingänge?

Version 0.2.0

Changelog:
    0.1.0  2026-12-04  binary_sensor.brain_eingaenge_fehlen.
    0.2.0  2026-12-04  Quota-Fallback der Pool-Pumpe (ersetzt
                       binary_sensor.poolpumpe_quota_fallback).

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
from .brain import Brain, Last
from .entity import BrainEntity, LastEntity, nur_freie
from .lasttypen import HAUPT_IDS


async def async_setup_entry(hass: HomeAssistant, entry: PVConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    brain = entry.runtime_data
    async_add_entities(nur_freie(hass, [EingaengeFehlen(brain)]))
    for last in brain.lasten:
        if last.typ.quota:
            async_add_entities(nur_freie(hass, [QuotaFallback(brain, last)]),
                               config_subentry_id=last.subentry_id)


class QuotaFallback(LastEntity, BinarySensorEntity):
    """An = die Pumpe läuft ohne Überschuss, um die Quota bis zur
    Abschaltzeit zu schaffen (Netz-Garantie der Filterung)."""

    _attr_icon = "mdi:water-sync"

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "quota_fallback")

    @property
    def is_on(self) -> bool | None:
        f = getattr(self.brain.aktoren[self.last.kennung], "quota_fallback", None)
        return None if f is None else f()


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
