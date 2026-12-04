"""Master-Schalter „Brain aktiv“.

Version 0.1.0

Changelog:
    0.1.0  2026-12-04  Grundgerüst.

WARUM
    Konvention: Neue Funktionen bekommen einen Master-Schalter. Außerdem
    der sichere Umstieg: Nach dem Einrichten rechnet und zeigt der Brain,
    setzt aber nichts um, bis der Schalter an ist. Standard aus; der letzte
    Zustand übersteht Neustarts (RestoreEntity).
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import PVConfigEntry
from .brain import Brain
from .entity import BrainEntity, nur_freie
from .lasttypen import HAUPT_IDS


async def async_setup_entry(hass: HomeAssistant, entry: PVConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(nur_freie(hass, [BrainAktivSwitch(entry.runtime_data)]))


class BrainAktivSwitch(BrainEntity, SwitchEntity, RestoreEntity):
    """Aus = rechnen und anzeigen, aber keine Freigaben setzen."""

    _attr_icon = "mdi:brain"

    def __init__(self, brain: Brain) -> None:
        super().__init__(brain, "aktiv", HAUPT_IDS["aktiv"])

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        letzter = await self.async_get_last_state()
        self.brain.aktiv = letzter is not None and letzter.state == STATE_ON

    @property
    def is_on(self) -> bool:
        return self.brain.aktiv

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.brain.aktiv = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.brain.aktiv = False
        self.async_write_ha_state()
