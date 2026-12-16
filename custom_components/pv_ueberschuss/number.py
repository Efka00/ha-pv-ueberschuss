"""Zahlen-Entities: Priorität je Last und eigene Regler.

Version 0.5.0

Changelog:
    0.1.0  2026-12-04  Phase 2: Priorität (Rangliste) für jede Last,
                       Einschalten ab / Abwerfen ab / MinSOC für Typen mit
                       eigenen Reglern (zuerst Entfeuchter).
    0.1.1  2026-12-04  Regler über lasttypen.alle_regler (Pool, Klimas).
    0.2.0  2026-12-05  Icon und Kategorie "Konfiguration" je Regler (Planwerte
                       der Wallbox liegen gesammelt auf der Geräteseite).
    0.3.0  2026-12-14  Lernende Lasten haben keinen Regler "Einschalten ab"
                       mehr (jetzt ein Sensor); die alte Number-Entity wird
                       aus der Registry entfernt, statt verwaist liegen zu
                       bleiben.
    0.4.0  2026-12-15  Regler des Hausakkus (Max-SOC, Ladeleistung, Hysterese,
                       Sicherheitsfaktor, Vollladung alle … Tage).
    0.5.0  2026-12-16  Globale Regler am Brain (Engage-/Disengage-Delay, Engage-
                       Bestätigung, Ride-through, EV-Headroom, EV lädt ab,
                       Einspeisung MinSOC frei) statt input_number-Helfer.

PRIORITÄT
    Jede Last hat number.brain_<kennung>_prioritaet, 1..Anzahl Lasten.
    Setzt man einen Platz, rücken die anderen nach (rangliste.py) – wie
    bisher der priority_normalizer in AppDaemon. Alle Prioritäts-Entities
    zeigen danach ihren neuen Platz.

WERTE
    liegen im Brain (Speicher, siehe brain.py), nicht in der Entity. Die
    Entity zeigt und ändert sie nur.
"""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PVConfigEntry
from .brain import Brain, Last
from .const import DOMAIN
from .entity import BrainEntity, LastEntity, nur_freie
from .lasttypen import HAUPT_IDS, HAUPT_REGLER, REGLER_ZAHL, Regler, alle_regler


async def async_setup_entry(hass: HomeAssistant, entry: PVConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    brain = entry.runtime_data
    registry = er.async_get(hass)
    async_add_entities(nur_freie(hass, [HauptReglerNumber(brain, r) for r in HAUPT_REGLER
                                        if r.art == REGLER_ZAHL]))
    for last in brain.lasten:
        if last.typ.lernt:
            # Seit 0.13.0 gelernt: alte Number "Einschalten ab" entfernen
            alt = registry.async_get_entity_id(
                "number", DOMAIN, f"{last.subentry_id}_einschalten_ab")
            if alt is not None:
                registry.async_remove(alt)
        entities: list[NumberEntity] = [PrioritaetNumber(brain, last)]
        entities += [ReglerNumber(brain, last, r) for r in alle_regler(last.typ)
                     if r.art == REGLER_ZAHL]
        async_add_entities(nur_freie(hass, entities),
                           config_subentry_id=last.subentry_id)
    if brain.hausakku_last is not None:
        h = brain.hausakku_last
        async_add_entities(nur_freie(hass, [ReglerNumber(brain, h, r)
                                            for r in alle_regler(h.typ)
                                            if r.art == REGLER_ZAHL]),
                           config_subentry_id=h.subentry_id)


class PrioritaetNumber(LastEntity, NumberEntity):
    """Platz in der Rangliste, 1 = wird zuletzt abgeworfen."""

    _attr_icon = "mdi:sort-numeric-ascending"
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 1
    _attr_native_step = 1

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "prioritaet")

    @property
    def native_max_value(self) -> float:
        return max(1, len(self.brain.lasten))

    @property
    def native_value(self) -> float:
        return self.brain.raenge[self.last.subentry_id]

    async def async_set_native_value(self, value: float) -> None:
        self.brain.prio_setzen(self.last, value)


class ReglerNumber(LastEntity, NumberEntity):
    """Eigener Regler (Schwelle, MinSOC) statt input_number-Helfer."""

    _attr_mode = NumberMode.BOX

    def __init__(self, brain: Brain, last: Last, regler: Regler) -> None:
        super().__init__(brain, last, regler.schluessel)
        self._regler = regler
        self._attr_native_min_value = regler.minimum
        self._attr_native_max_value = regler.maximum
        self._attr_native_step = regler.schritt
        self._attr_native_unit_of_measurement = regler.einheit
        self._attr_icon = regler.icon
        if regler.konfig:
            self._attr_entity_category = EntityCategory.CONFIG

    @property
    def native_value(self) -> float:
        return self.brain.regler[self.last.subentry_id][self._regler.schluessel]

    async def async_set_native_value(self, value: float) -> None:
        self.brain.regler_setzen(self.last, self._regler.schluessel, value)


class HauptReglerNumber(BrainEntity, NumberEntity):
    """Globaler Regler des Brains (seit 0.5.0) statt input_number-Helfer.
    Wert im Speicher des Brains (global_werte["regler"])."""

    _attr_mode = NumberMode.BOX

    def __init__(self, brain: Brain, regler: Regler) -> None:
        super().__init__(brain, regler.schluessel, HAUPT_IDS[regler.schluessel])
        self._regler = regler
        self._attr_native_min_value = regler.minimum
        self._attr_native_max_value = regler.maximum
        self._attr_native_step = regler.schritt
        self._attr_native_unit_of_measurement = regler.einheit
        self._attr_icon = regler.icon
        if regler.konfig:
            self._attr_entity_category = EntityCategory.CONFIG

    @property
    def native_value(self) -> float:
        return self.brain.haupt_regler(self._regler.schluessel)

    async def async_set_native_value(self, value: float) -> None:
        self.brain.haupt_regler_setzen(self._regler.schluessel, value)
