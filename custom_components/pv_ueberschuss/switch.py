"""Master-Schalter „Brain aktiv“.

Version 0.6.0

Changelog:
    0.1.0  2026-12-04  Grundgerüst.
    0.2.0  2026-12-04  Boost-Schalter der Pool-Wärmepumpe (Zusatz-Regler),
                       ersetzen input_boolean.pool_hand_schalter(_2).
    0.3.0  2026-12-05  Wallbox: Vollladen, Octopus-Nacht und die Master des
                       Ladeplans als Schalter-Regler (Icon je Regler).
    0.4.0  2026-12-14  Hauptschalter "MinSOC dynamisch" (Tagesbilanz darf das
                       MinSOC-Gate öffnen), Standard an.
    0.5.0  2026-12-15  Hausakku: Netzladung, Winter-Vollladung.
    0.6.0  2026-12-17  Schalter "Greedy-Verdrängung" entfernt (auch aus der
                       Entity-Registry): Das Auto verdrängt seit 1.1.0
                       gezielt, ein Schalter dafür ergibt keinen Sinn mehr.

WARUM
    Konvention: Neue Funktionen bekommen einen Master-Schalter. Außerdem
    der sichere Umstieg: Nach dem Einrichten rechnet und zeigt der Brain,
    setzt aber nichts um, bis der Schalter an ist. Standard aus; der letzte
    Zustand übersteht Neustarts (RestoreEntity).
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_ON, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import PVConfigEntry
from .brain import Brain, Last
from .const import DOMAIN
from .entity import BrainEntity, LastEntity, nur_freie
from .lasttypen import HAUPT_IDS, HAUPT_REGLER, REGLER_SCHALTER, Regler, alle_regler


async def async_setup_entry(hass: HomeAssistant, entry: PVConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    brain = entry.runtime_data
    # Seit 1.1.0 kein Regler mehr: alte Entity aus der Registry nehmen,
    # sonst bliebe sie als "nicht verfügbar" stehen.
    registry = er.async_get(hass)
    alt = registry.async_get_entity_id("switch", DOMAIN,
                                       f"{entry.entry_id}_greedy_verdraengung")
    if alt is not None:
        registry.async_remove(alt)
    async_add_entities(nur_freie(hass, [BrainAktivSwitch(brain),
                                        MinsocDynamischSwitch(brain)]
                                 + [HauptReglerSwitch(brain, r) for r in HAUPT_REGLER
                                    if r.art == REGLER_SCHALTER]))
    for last in brain.geraete:
        entities = [ReglerSwitch(brain, last, r) for r in alle_regler(last.typ)
                    if r.art == REGLER_SCHALTER]
        if entities:
            async_add_entities(nur_freie(hass, entities),
                               config_subentry_id=last.subentry_id)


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


class ReglerSwitch(LastEntity, SwitchEntity):
    """Schalter-Regler einer Last (Boost, Vollladen, Master des Ladeplans).
    Wert im Speicher des Brains."""

    def __init__(self, brain: Brain, last: Last, regler: Regler) -> None:
        super().__init__(brain, last, regler.schluessel)
        self._regler = regler
        self._attr_icon = regler.icon or "mdi:rocket-launch"
        if regler.konfig:
            self._attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self) -> bool:
        return bool(self.brain.regler[self.last.subentry_id].get(self._regler.schluessel))

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.brain.regler_setzen(self.last, self._regler.schluessel, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.brain.regler_setzen(self.last, self._regler.schluessel, False)


class MinsocDynamischSwitch(BrainEntity, SwitchEntity):
    """Hauptschalter "MinSOC dynamisch": Lasten dürfen unter ihrem MinSOC
    laufen, wenn der Akku laut Tagesbilanz trotzdem voll wird (prognose.py).
    Wert im Speicher des Brains (global_werte), Standard an."""

    _attr_icon = "mdi:battery-sync-outline"

    def __init__(self, brain: Brain) -> None:
        super().__init__(brain, "minsoc_dynamisch", HAUPT_IDS["minsoc_dynamisch"])

    @property
    def is_on(self) -> bool:
        return self.brain.minsoc_dynamisch

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.brain.global_setzen("minsoc_dynamisch", True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.brain.global_setzen("minsoc_dynamisch", False)


class HauptReglerSwitch(BrainEntity, SwitchEntity):
    """Globaler Schalter des Brains statt input_boolean-Helfer. Wert im
    Speicher des Brains. Seit 1.1.0 ohne Regler (Greedy-Verdrängung ist
    weg) – bleibt für künftige globale Schalter."""

    def __init__(self, brain: Brain, regler: Regler) -> None:
        super().__init__(brain, regler.schluessel, HAUPT_IDS[regler.schluessel])
        self._regler = regler
        self._attr_icon = regler.icon
        if regler.konfig:
            self._attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self) -> bool:
        return bool(self.brain.haupt_regler(self._regler.schluessel))

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.brain.haupt_regler_setzen(self._regler.schluessel, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.brain.haupt_regler_setzen(self._regler.schluessel, False)
