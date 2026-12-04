"""Auswahl-Entities: Modus von Lasten mit eigenen Reglern.

Version 0.1.0

Changelog:
    0.1.0  2026-12-04  Phase 2: select.brain_<kennung>_modus (Automatik,
                       Manuell, Aus) ersetzt das input_select der Last.

MODI
    Automatik = der Brain teilt zu, der Aktor schaltet.
    Manuell   = Handbetrieb, nichts wird geschaltet. Setzt auch der Aktor,
                wenn jemand das Gerät von Hand schaltet; täglicher Reset
                zurück auf Automatik.
    Aus       = Gerät bleibt aus.
"""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PVConfigEntry
from .brain import Brain, Last
from .entity import LastEntity, nur_freie
from .lasttypen import EIGENE_REGLER, REGLER_AUSWAHL, Regler


async def async_setup_entry(hass: HomeAssistant, entry: PVConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    brain = entry.runtime_data
    for last in brain.lasten:
        if not last.typ.eigene_regler:
            continue
        entities = [ReglerSelect(brain, last, r) for r in EIGENE_REGLER
                    if r.art == REGLER_AUSWAHL]
        async_add_entities(nur_freie(hass, entities),
                           config_subentry_id=last.subentry_id)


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
