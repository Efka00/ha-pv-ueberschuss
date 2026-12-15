"""Diagnose: fehlen Eingänge?

Version 0.7.0

Changelog:
    0.1.0  2026-12-04  binary_sensor.brain_eingaenge_fehlen.
    0.2.0  2026-12-04  Quota-Fallback der Pool-Pumpe (ersetzt
                       binary_sensor.poolpumpe_quota_fallback).
    0.3.0  2026-12-05  Wallbox: Spätschicht heute (ersetzt das vom Planer
                       geschaltete input_boolean.ev1_spatschichtmodus).
    0.4.0  2026-12-05  Wallbox: SOC geschätzt (ersetzt binary_sensor.ev1_soc_
                       geschaetzt).
    0.5.0  2026-12-12  Wallbox: Einstecken nötig (Erinnerung, wenn das Auto
                       nicht steckt, die nächste Nacht aber laden würde).
    0.6.0  2026-12-14  Hauptgerät: MinSOC dynamisch frei (Tagesbilanz).
    0.7.0  2026-12-15  Hausakku: Vollladung fällig, Netzladung läuft.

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
    async_add_entities(nur_freie(hass, [EingaengeFehlen(brain), MinsocDynFrei(brain)]))
    if brain.hausakku_last is not None:
        h = brain.hausakku_last
        async_add_entities(nur_freie(hass, [HausakkuBinaer(brain, h, "vollladung_faellig"),
                                            HausakkuBinaer(brain, h, "laedt")]),
                           config_subentry_id=h.subentry_id)
    for last in brain.lasten:
        if last.typ.quota:
            async_add_entities(nur_freie(hass, [QuotaFallback(brain, last)]),
                               config_subentry_id=last.subentry_id)
        if last.typ.aktor == "wallbox":
            async_add_entities(nur_freie(hass, [Spaetschicht(brain, last),
                                                SocGeschaetzt(brain, last),
                                                EinsteckenNoetig(brain, last)]),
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


class Spaetschicht(LastEntity, BinarySensorEntity):
    """An = heute darf PV-Laden den Hausakku mitnutzen (PVmitSpeicher):
    Master "Speicher-Support" an, Spät-Fahrtag, genug Nachmittags-PV."""

    _attr_icon = "mdi:weather-sunset"

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "spaetschicht")

    @property
    def is_on(self) -> bool | None:
        planer = getattr(self.brain.aktoren[self.last.kennung], "planer", None)
        return None if planer is None else planer.spaetschicht()


class SocGeschaetzt(LastEntity, BinarySensorEntity):
    """An = das Auto ist offline, der SOC wird fortgeschrieben."""

    _attr_icon = "mdi:battery-unknown"

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "soc_geschaetzt")

    @property
    def is_on(self) -> bool | None:
        return getattr(self.brain.aktoren[self.last.kennung], "soc_geschaetzt", None)


class EinsteckenNoetig(LastEntity, BinarySensorEntity):
    """An = das Auto steckt nicht, die nächste Nacht würde aber laden (SOC
    unter dem Ziel). Für eine Erinnerung aufs Handy – die Nachricht selbst
    schickt eine Automation, die Integration verschickt nichts."""

    _attr_icon = "mdi:ev-plug-type2"

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "einstecken")

    @property
    def is_on(self) -> bool | None:
        return getattr(self.brain.aktoren[self.last.kennung], "einstecken_noetig", None)


class MinsocDynFrei(BrainEntity, BinarySensorEntity):
    """An = Lasten dürfen gerade unter ihrem MinSOC laufen: Der Akku wird
    laut Tagesbilanz bis PV-Ende trotzdem voll (prognose.minsoc_frei)."""

    _attr_icon = "mdi:battery-check-outline"

    def __init__(self, brain: Brain) -> None:
        super().__init__(brain, "minsoc_dyn_frei", HAUPT_IDS["minsoc_dyn_frei"])

    @property
    def is_on(self) -> bool:
        return self.brain.minsoc_dyn_frei


class HausakkuBinaer(LastEntity, BinarySensorEntity):
    """Hausakku: Vollladung fällig / Netzladung läuft."""

    def __init__(self, brain: Brain, last: Last, schluessel: str) -> None:
        super().__init__(brain, last, schluessel)
        self._attr_icon = ("mdi:battery-sync" if schluessel == "vollladung_faellig"
                           else "mdi:battery-charging-high")

    @property
    def is_on(self) -> bool | None:
        h = self.brain.hausakku
        if h is None:
            return None
        return h.faellig if self._schluessel == "vollladung_faellig" else h.laedt

    @property
    def _schluessel(self) -> str:
        return self._attr_translation_key or ""

