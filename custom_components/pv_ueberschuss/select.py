"""Auswahl-Entities: Modus von Lasten mit eigenen Reglern.

Version 0.2.0

Changelog:
    0.1.0  2026-12-04  Phase 2: select.brain_<kennung>_modus (Automatik,
                       Manuell, Aus) ersetzt das input_select der Last.
    0.2.0  2026-12-04  Gemeinsame Klima-Betriebsart am Hauptgerät
                       (select.brain_klima_betriebsart), ersetzt
                       input_select.klimaanlagen_vorwahl.

MODI
    Automatik = der Brain teilt zu, der Aktor schaltet.
    Manuell   = Handbetrieb, nichts wird geschaltet. Setzt auch der Aktor,
                wenn jemand das Gerät von Hand schaltet; täglicher Reset
                zurück auf Automatik.
    Aus       = Gerät bleibt aus.

KLIMA-BETRIEBSART
    Eine Auswahl für alle Klimas (entschieden 04.12.2026: Saisonwechsel mit
    einem Klick). Klimas mit "nur kühlen" (Schlafzimmer) folgen ihr nicht.
"""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PVConfigEntry
from .brain import Brain, Last
from .entity import BrainEntity, LastEntity, nur_freie
from .lasttypen import BETRIEBSARTEN, HAUPT_IDS, REGLER_AUSWAHL, Regler, alle_regler


async def async_setup_entry(hass: HomeAssistant, entry: PVConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    brain = entry.runtime_data
    if brain.hat_klima:
        async_add_entities(nur_freie(hass, [KlimaBetriebsart(brain)]))
    for last in brain.lasten:
        entities = [ReglerSelect(brain, last, r) for r in alle_regler(last.typ)
                    if r.art == REGLER_AUSWAHL]
        if entities:
            async_add_entities(nur_freie(hass, entities),
                               config_subentry_id=last.subentry_id)


class KlimaBetriebsart(BrainEntity, SelectEntity):
    """Kühlbetrieb / Heizbetrieb / Heizen/Kühlen für alle Klimas."""

    _attr_icon = "mdi:sun-snowflake-variant"
    _attr_options = list(BETRIEBSARTEN)

    def __init__(self, brain: Brain) -> None:
        super().__init__(brain, "klima_betriebsart", HAUPT_IDS["klima_betriebsart"])

    @property
    def current_option(self) -> str | None:
        return self.brain.klima_betriebsart()

    async def async_select_option(self, option: str) -> None:
        self.brain.global_setzen("klima_betriebsart", option)


class ReglerSelect(LastEntity, SelectEntity):
    """Modus einer Last. Optionen bleiben deutsch: Sie stehen so auch in
    den Grund-Texten ("Modus = Aus (nicht Automatik)")."""

    _attr_icon = "mdi:tune-variant"

    def __init__(self, brain: Brain, last: Last, regler: Regler) -> None:
        super().__init__(brain, last, regler.schluessel)
        self._regler = regler
        self._attr_options = list(regler.optionen)

    @property
    def current_option(self) -> str | None:
        return self.brain.regler[self.last.subentry_id][self._regler.schluessel]

    async def async_select_option(self, option: str) -> None:
        self.brain.regler_setzen(self.last, self._regler.schluessel, option)
