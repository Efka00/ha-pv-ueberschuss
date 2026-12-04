"""Aktoren: setzen eine Entscheidung des Brains in Home Assistant um.

Version 0.1.1

Changelog:
    0.1.0  2026-12-04  Grundgerüst: FreigabeAktor (Phase 1).
    0.1.1  2026-12-04  Fehlende Freigabe-Entity nur noch debug (Meldung
                       übernimmt brain.py).

WARUM EINE EIGENE SCHICHT
    Heute entscheidet der Brain und die HA-Automationen ("Hands") schalten.
    Langfristig soll die Integration selbst schalten – inklusive Geräteschutz
    und der Phasenumschaltung der Wallbox. Damit das pro Gerät umgestellt
    werden kann, ohne Logik, Subentries oder Entities anzufassen, steckt das
    "Umsetzen" hinter dieser Schnittstelle. Welcher Aktor gilt, sagt der
    Lasttyp (lasttypen.LastTyp.aktor).

    Phase 1: Alle Typen nutzen den FreigabeAktor – er schreibt nur das
    Freigabe-Boolean, wie pv_allocator.py v2.0.

    Später je Gerätetyp ein eigener Aktor (Schalter mit Mindestlaufzeit,
    Klima, Wallbox mit Ampere/Phasen). Offen und pro Gerät zu entscheiden:
    der definierte Zustand, wenn die Integration entladen wird oder ausfällt.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import logging
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant

if TYPE_CHECKING:
    from .brain import Last

_LOGGER = logging.getLogger(__name__)


class Aktor(ABC):
    """Setzt die Entscheidung frei/gesperrt für eine Last um."""

    def __init__(self, hass: HomeAssistant, last: Last) -> None:
        self.hass = hass
        self.last = last

    @abstractmethod
    async def async_umsetzen(self, frei: bool) -> None:
        """Entscheidung umsetzen. Nur bei Änderung schalten."""


class FreigabeAktor(Aktor):
    """Phase 1: schreibt nur das Freigabe-Boolean (input_boolean/switch)."""

    async def async_umsetzen(self, frei: bool) -> None:
        entity_id = self.last.daten["freigabe"]
        zustand = self.hass.states.get(entity_id)
        if zustand is None:
            # Fehlt die Freigabe-Entity, gibt es nichts umzusetzen. Sichtbar
            # wird das über Diagnose-Sensor und Reparatur (brain.py), hier
            # nur debug – sonst stünde es jeden Zyklus im Log.
            _LOGGER.debug("%s: Freigabe-Entity %s fehlt",
                          self.last.kennung, entity_id)
            return
        ziel = "on" if frei else "off"
        if zustand.state == ziel:
            return
        await self.hass.services.async_call(
            entity_id.split(".", 1)[0],
            "turn_on" if frei else "turn_off",
            {"entity_id": entity_id},
            blocking=True,
        )
        _LOGGER.info("%s -> %s", entity_id, ziel)


# Schlüssel aus lasttypen.LastTyp.aktor -> Klasse
AKTOREN: dict[str, type[Aktor]] = {
    "freigabe": FreigabeAktor,
}
