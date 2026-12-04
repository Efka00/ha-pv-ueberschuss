"""Aktoren: setzen eine Entscheidung des Brains in Home Assistant um.

Version 0.2.0

Changelog:
    0.1.0  2026-12-04  Grundgerüst: FreigabeAktor (Phase 1).
    0.1.1  2026-12-04  Fehlende Freigabe-Entity nur noch debug (Meldung
                       übernimmt brain.py).
    0.2.0  2026-12-04  SchalterAktor (Phase 2, Entfeuchter): schaltet das
                       Gerät selbst und ersetzt die Hands-Automation.
                       Aktoren kennen den Brain, haben Start/Stopp.

WARUM EINE EIGENE SCHICHT
    Heute entscheidet der Brain und die HA-Automationen ("Hands") schalten.
    Langfristig soll die Integration selbst schalten – inklusive Geräteschutz
    und der Phasenumschaltung der Wallbox. Damit das pro Gerät umgestellt
    werden kann, ohne Logik, Subentries oder Entities anzufassen, steckt das
    "Umsetzen" hinter dieser Schnittstelle. Welcher Aktor gilt, sagt der
    Lasttyp (lasttypen.LastTyp.aktor).

    FreigabeAktor: schreibt nur das Freigabe-Boolean, wie pv_allocator.py
    v2.0. Die Hands-Automation schaltet.

    SchalterAktor: schaltet das Gerät selbst. Definierter Zustand beim
    Entladen der Integration: Gerät bleibt, wie es ist (entschieden
    04.12.2026) – ein HA-Neustart soll keinen Aus/Ein-Zyklus erzeugen.
"""

from __future__ import annotations

from collections import deque
from datetime import timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import (
    CALLBACK_TYPE,
    Context,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.util import dt as dt_util

if TYPE_CHECKING:
    from .brain import Brain, Last

_LOGGER = logging.getLogger(__name__)

_UNGUELTIG = (STATE_UNAVAILABLE, STATE_UNKNOWN)


class Aktor:
    """Setzt die Entscheidung frei/gesperrt für eine Last um."""

    # True = async_umsetzen in jedem Zyklus aufrufen, nicht nur bei Änderung
    immer_abgleichen = False

    def __init__(self, hass: HomeAssistant, brain: Brain, last: Last) -> None:
        self.hass = hass
        self.brain = brain
        self.last = last

    @property
    def frei_ist(self) -> bool | None:
        """Aktuelle Freigabe, falls der Aktor sie hält. None = der Brain
        liest das Freigabe-Boolean."""
        return None

    @callback
    def async_start(self) -> None:
        """Listener anmelden (Brain-Start)."""

    @callback
    def async_stop(self) -> None:
        """Listener abmelden. Das Gerät NICHT schalten."""

    @callback
    def modus_geaendert(self, alt: str | None, neu: str) -> None:
        """Hinweis vom Brain: Modus über die Entity geändert."""

    async def async_umsetzen(self, frei: bool) -> None:
        """Entscheidung umsetzen."""
        raise NotImplementedError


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


class SchalterAktor(Aktor):
    """Schaltet ein switch-Gerät selbst – Ersatz der Hands-Automation.

    Übernommen aus automation.luftentfeuchter01_steuerung_brain_hands:

    * Modus Automatik: Gerät folgt der Freigabe, mit Mindestlaufzeit und
      Mindestpause (Anti-Takt). Gemessen am last_changed des Schalters –
      übersteht also Neustarts.
    * Modus Manuell: Handbetrieb, der Aktor schaltet nichts.
    * Modus Aus: Gerät aus (nach Mindestlaufzeit).
    * Hand-Erkennung: Schaltet jemand das Gerät in Automatik von Hand, geht
      der Modus auf Manuell. Erkannt am Context: Eigene Schaltbefehle tragen
      einen Context, den der Aktor sich merkt; HA übernimmt ihn für den
      folgenden Zustandswechsel. Übergänge von/zu unavailable/unknown zählen
      nicht (Gerät weg und wieder da ist kein Handeingriff, Fix 26.06.2026).
    * Täglicher Reset: zur Reset-Zeit Manuell -> Automatik.
    * Seed: Wechselt der Modus auf Automatik, während das Gerät läuft, gilt
      es als freigegeben – sonst schaltete der Brain es sofort ab.

    DIE FREIGABE
        hält der Aktor selbst (früher das input_boolean). Sie ist die letzte
        Entscheidung des Brains; der Brain liest sie als "läuft schon".
        Startwert: Gerät an und Modus Automatik.
    """

    immer_abgleichen = True

    def __init__(self, hass: HomeAssistant, brain: Brain, last: Last) -> None:
        super().__init__(hass, brain, last)
        self._freigabe = False
        self._eigene: deque[str] = deque(maxlen=20)   # Context-IDs eigener Befehle
        self._abmelden: list[CALLBACK_TYPE] = []

    # -- Konfiguration --------------------------------------------------------

    @property
    def _schalter(self) -> str | None:
        return self.last.daten.get("schalter")

    def _minuten(self, feld: str) -> timedelta:
        return timedelta(minutes=float(self.last.daten.get(feld, 5)))

    @property
    def frei_ist(self) -> bool | None:
        return self._freigabe

    def _an(self) -> bool:
        zustand = self.hass.states.get(self._schalter) if self._schalter else None
        return zustand is not None and zustand.state == STATE_ON

    # -- Start/Stopp ------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        self._freigabe = self._an() and self.brain.modus(self.last) == "Automatik"
        if self._schalter:
            self._abmelden.append(async_track_state_change_event(
                self.hass, [self._schalter], self._schalter_geaendert))
        h, m, s = (int(x) for x in str(
            self.last.daten.get("reset_zeit", "00:06:00")).split(":")[:3])
        self._abmelden.append(async_track_time_change(
            self.hass, self._reset, hour=h, minute=m, second=s))

    @callback
    def async_stop(self) -> None:
        while self._abmelden:
            self._abmelden.pop()()

    # -- Modus ------------------------------------------------------------------

    @callback
    def modus_geaendert(self, alt: str | None, neu: str) -> None:
        if neu == "Automatik":
            # Seed: läuft das Gerät schon, bleibt es an.
            self._freigabe = self._an()
        else:
            # Manuell/Aus: keine Brain-Freigabe mehr
            self._freigabe = False

    @callback
    def _reset(self, _jetzt: Any) -> None:
        if self.brain.modus(self.last) == "Manuell":
            _LOGGER.info("%s: täglicher Reset Manuell -> Automatik", self.last.kennung)
            self.brain.regler_setzen(self.last, "modus", "Automatik")

    @callback
    def _schalter_geaendert(self, event: Event[EventStateChangedData]) -> None:
        alt, neu = event.data["old_state"], event.data["new_state"]
        if alt is None or neu is None or alt.state == neu.state:
            return
        if alt.state in _UNGUELTIG or neu.state in _UNGUELTIG:
            return
        if neu.context.id in self._eigene:
            return
        if self.brain.modus(self.last) == "Automatik":
            _LOGGER.info("%s: Handeingriff (%s -> %s), Modus -> Manuell",
                         self.last.kennung, alt.state, neu.state)
            self.brain.regler_setzen(self.last, "modus", "Manuell")

    # -- Umsetzen ---------------------------------------------------------------

    async def async_umsetzen(self, frei: bool) -> None:
        modus = self.brain.modus(self.last)
        if modus == "Automatik":
            self._freigabe = frei
        if not self._schalter or modus == "Manuell":
            return
        zustand = self.hass.states.get(self._schalter)
        if zustand is None or zustand.state in _UNGUELTIG:
            return
        an = zustand.state == STATE_ON
        soll = modus == "Automatik" and self._freigabe
        if soll == an:
            return
        seit = dt_util.utcnow() - zustand.last_changed
        if an and seit < self._minuten("min_laufzeit"):
            return      # Mindestlaufzeit, nächster Zyklus versucht es wieder
        if not an and seit < self._minuten("min_pause"):
            return      # Mindestpause
        ctx = Context()
        self._eigene.append(ctx.id)
        await self.hass.services.async_call(
            "switch", "turn_on" if soll else "turn_off",
            {"entity_id": self._schalter}, blocking=True, context=ctx)
        _LOGGER.info("%s: %s -> %s", self.last.kennung, self._schalter,
                     "an" if soll else "aus")


# Schlüssel aus lasttypen.LastTyp.aktor -> Klasse
AKTOREN: dict[str, type[Aktor]] = {
    "freigabe": FreigabeAktor,
    "schalter": SchalterAktor,
}
