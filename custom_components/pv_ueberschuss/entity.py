"""Gemeinsame Basis der Entities und Schutz der alten entity_ids.

Version 0.1.0

Changelog:
    0.1.0  2026-12-04  Grundgerüst: Haupt-/Last-Entity, feste entity_ids,
                       ID-Schutz mit Reparaturmeldung.

FESTE ENTITY_IDS
    Die Entities bekommen ihre entity_id vorgegeben (sensor.brain_<kennung>),
    nicht aus dem Namen erzeugt. Nur so bleiben Dashboard und
    Hands-Automationen beim Umstieg unverändert.

ID-SCHUTZ (WARUM)
    Die AppDaemon-Sensoren stehen nicht in der Registry, ihr Zustand liegt
    aber in der State-Machine, bis HA neu startet. Ist eine ID dort belegt,
    hängt HA der neuen Entity "_2" an – und das bleibt dauerhaft in der
    Registry. Deshalb wird eine Entity, deren Ziel-ID fremd belegt ist, gar
    nicht erst angelegt, sondern als Reparatur gemeldet. Nach dem Abschalten
    der App und einem Neustart ist die ID frei. Ablauf: docs/migration.md.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .brain import Brain, Last
from .const import DOMAIN

HERSTELLER = "ha-pv-ueberschuss"


def id_frei(hass: HomeAssistant, entity_id: str) -> bool:
    """Darf diese Integration die entity_id belegen?

    Frei, wenn sie schon uns gehört (Registry, Plattform = DOMAIN) oder
    weder in der Registry noch in der State-Machine steht.
    """
    eintrag = er.async_get(hass).async_get(entity_id)
    if eintrag is not None:
        return eintrag.platform == DOMAIN
    return hass.states.get(entity_id) is None


def nur_freie(hass: HomeAssistant, entities: list[Entity]) -> list[Entity]:
    """Entities mit fremd belegter Ziel-ID aussortieren und melden."""
    frei: list[Entity] = []
    for entity in entities:
        eid = entity.entity_id
        issue_id = f"id_belegt_{eid}"
        if id_frei(hass, eid):
            ir.async_delete_issue(hass, DOMAIN, issue_id)
            frei.append(entity)
        else:
            ir.async_create_issue(
                hass, DOMAIN, issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key="id_belegt",
                translation_placeholders={"entity_id": eid},
            )
    return frei


class BrainEntity(Entity):
    """Entity am Hauptgerät „PV-Brain“."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, brain: Brain, schluessel: str, entity_id: str) -> None:
        self.brain = brain
        entry_id = brain.entry.entry_id
        self.entity_id = entity_id
        self._attr_unique_id = f"{entry_id}_{schluessel}"
        self._attr_translation_key = schluessel
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="PV-Brain",
            manufacturer=HERSTELLER,
            model="Brain",
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            self.brain.async_add_listener(self.async_write_ha_state))


class LastEntity(BrainEntity):
    """Entity am Gerät einer Last (ein Gerät je Subentry)."""

    def __init__(self, brain: Brain, last: Last, schluessel: str) -> None:
        super().__init__(brain, schluessel, last.ids[schluessel])
        self.last = last
        # unique_id an der Subentry-ID, nicht an der Kennung: stabil, auch
        # wenn eine Last gelöscht und gleichnamig neu angelegt wird.
        self._attr_unique_id = f"{last.subentry_id}_{schluessel}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, last.subentry_id)},
            name=last.name,
            manufacturer=HERSTELLER,
            model=last.typ.schluessel,
            # via_device (Identifier-Tupel) ist ab 2027.8 entfernt.
            via_device_id=brain.geraet_id,
        )
