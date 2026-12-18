"""Aktoren: setzen eine Entscheidung des Brains in Home Assistant um.

Version 0.11.0

Changelog:
    0.1.0  2026-12-04  Grundgerüst: FreigabeAktor (Phase 1).
    0.1.1  2026-12-04  Fehlende Freigabe-Entity nur noch debug (Meldung
                       übernimmt brain.py).
    0.2.0  2026-12-04  SchalterAktor (Phase 2, Entfeuchter): schaltet das
                       Gerät selbst und ersetzt die Hands-Automation.
                       Aktoren kennen den Brain, haben Start/Stopp.
    0.3.0  2026-12-04  Gemeinsame Basis GeraeteAktor (Zielzustand statt
                       an/aus). Neu: PoolPumpeAktor (Quota, Zwangslauf,
                       Abschaltzeit), WaermepumpeAktor (Pumpen-Schutz,
                       Turbo, Boost), KlimaAktor (hvac_mode aus gemeinsamer
                       Betriebsart, Hand-Erkennung über Soll/Ist).
                       Schutzfunktionen laufen auch bei "Brain aktiv" aus.
    0.3.1  2026-12-04  Modus "Deaktiviert": Aktor fasst das Gerät nicht an –
                       auch kein Zwangslauf, Quota, Boost, Trockenlauf-Schutz.
    0.4.0  2026-12-05  WallboxAktor (go-e): einziger Besitzer der Wallbox,
                       Zustandsautomat aus wallbox.py, Ampere und Phasen im
                       20-s-Takt, Hausakku-Sperre beim Netz-Pflichtladen.
    0.4.1  2026-12-05  Wallbox mit einheitlichem Modus (Manuell/Deaktiviert
                       fassen nichts an, Aus stoppt), täglicher Reset
                       Manuell -> Automatik, Vollladen-Reset beim Ausstecken
                       und wenn das Auto voll ist.
    0.5.0  2026-12-05  Wallbox mit Ladeplaner (planer.py): MinSOC/MaxSOC,
                       Hausakku-Gate, Vollladen, Spätschicht kommen aus
                       eigenen Reglern und Vorrängen statt aus Helfern.
    0.5.1  2026-12-05  Wallbox: Akku-Sperre als Regel in jedem Zyklus (auch
                       Manuell/Aus und "Brain aktiv" aus), Hand-Erkennung an
                       der go-e (frc von außen -> Modus Manuell). Anlass:
                       Laden per App am 05.12. zog den Hausakku leer.
    0.6.0  2026-12-05  Wallbox: SOC-Schätzung bei Auto offline (soc.py),
                       Puffer und Schätzfehler im Speicher, Abgleich bei
                       jeder echten SOC-Meldung.
    0.7.0  2026-12-12  Wallbox: ziel_naechste_nacht und einstecken_noetig
                       (Erinnerung "Auto einstecken", wallbox.py).
    0.8.0  2026-12-14  Wallbox: Netz-Limit im 20-s-Takt (auch beim Netz-
                       Pflichtladen), dynamischer MinSOC öffnet das Hausakku-
                       Gate fürs PV-Laden, Ablaufzeiten (Octopus-Nacht endet
                       mit der Nacht, Vollladen nach 24 h).
    0.9.0  2026-12-15  Wallbox: Die Entladesperre gehört dem Hausakku
                       (hausakku.py). Die Wallbox entscheidet weiter nach
                       wallbox.akku_soll, geschrieben wird über den Hausakku.
                       Ohne Hausakku-Gerät gelten die alten Wallbox-Felder.
    0.10.0 2026-12-17  Wallbox: vorbereitet für eine zweite Box an derselben
                       Leitung. Ampere werden auf den fairen Anteil der
                       Leitung begrenzt (brain.leitung_grenze), vor einem
                       Start regeln die anderen Boxen sofort herunter
                       (leitung_freimachen). Entladesperre über alle
                       Wallboxen (wallbox.akku_soll_gesamt). Ladebedarf bis
                       MaxSOC (bedarf_bis_max) gewichtet das Teilen;
                       leitung_hinweis zeigt es in Grund und Attributen. Mit
                       einer Wallbox ändert sich nichts.
    0.11.0 2026-12-18  Wallbox: go-e MQTT alt (0.26, "Charge") UND neu (ab
                       1.0, "charge"). Status, frc und psm werden über
                       wallbox.goe_wert gelesen (_goe), Selects mit der
                       Option geschrieben, die die Entity gerade anbietet
                       (_goe_waehlen, wallbox.goe_option) – passt keine,
                       Warnung und kein Befehl. Hand-Erkennung vergleicht
                       normalisiert: Ein Echo des eigenen Befehls in der
                       anderen Schreibweise ist kein Handeingriff.

WARUM EINE EIGENE SCHICHT
    Der Brain entscheidet frei/gesperrt. WIE das umgesetzt wird – nur ein
    Freigabe-Boolean schreiben oder ein Gerät mit Geräteschutz schalten –
    steckt hier, je Gerätetyp eine Klasse (lasttypen.LastTyp.aktor).

DIE FREIGABE
    Selbst schaltende Aktoren halten die letzte Entscheidung des Brains
    selbst (früher das input_boolean). Der Brain liest sie als "läuft schon".

DEFINIERTER ZUSTAND BEIM ENTLADEN
    Das Gerät bleibt, wie es ist (entschieden 04.12.2026) – ein HA-Neustart
    soll keinen Aus/Ein-Zyklus erzeugen.

HAND-ERKENNUNG
    Eigene Befehle tragen einen Context, den der Aktor sich merkt; HA
    übernimmt ihn für den folgenden Zustandswechsel. Manche Integrationen
    verlieren ihn (MELCloud setzt den Zustand ~4 s später über den Poll-
    Coordinator, Fall vom 20.08.2026). Deshalb zählt ein Wechsel nur dann
    als Handeingriff, wenn er auch NICHT dem Zielzustand entspricht.
    Übergänge von/zu unavailable/unknown zählen nie.
"""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import replace
from datetime import datetime, time as dtime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import (
    CALLBACK_TYPE,
    Context,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from . import ladeplan as lp
from . import soc as sc
from . import wallbox as wb
from .const import CONF_NETZ_BEZUG, CONF_NETZ_LIMIT, NETZ_LIMIT_STANDARD, NETZ_QUELLEN
from .eingaben import schalter, text, zahl
from .lasttypen import BETRIEBSARTEN
from .planer import Ladeplaner
from .pool import fallback, soll_stunden

if TYPE_CHECKING:
    from .brain import Brain, Last

_LOGGER = logging.getLogger(__name__)

_UNGUELTIG = (STATE_UNAVAILABLE, STATE_UNKNOWN)
AUTOMATIK, MANUELL, AUS, DEAKTIVIERT = "Automatik", "Manuell", "Aus", "Deaktiviert"


def _uhrzeit(text: Any, standard: str) -> dtime:
    teile = [int(x) for x in str(text or standard).split(":")[:3]]
    while len(teile) < 3:
        teile.append(0)
    return dtime(*teile)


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
        """Entscheidung umsetzen (nur bei "Brain aktiv")."""
        raise NotImplementedError

    async def async_schuetzen(self) -> None:
        """Geräteschutz, der auch bei "Brain aktiv" aus gilt."""


class FreigabeAktor(Aktor):
    """Phase 1: schreibt nur das Freigabe-Boolean (input_boolean/switch)."""

    async def async_umsetzen(self, frei: bool) -> None:
        entity_id = self.last.daten["freigabe"]
        zustand = self.hass.states.get(entity_id)
        if zustand is None:
            # Sichtbar über Diagnose-Sensor und Reparatur (brain.py).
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


# ---- Selbst schaltende Geräte ----------------------------------------------


class GeraeteAktor(Aktor):
    """Gemeinsame Basis: Gerät auf einen Zielzustand bringen.

    Ablauf je Zyklus: Ziel bestimmen (``_ziel``), mit dem Ist vergleichen,
    Mindestlaufzeit/-pause prüfen (``_darf``), dann ``_schalten``. Was eine
    Klasse anders macht, überschreibt sie – der Rest (Freigabe, Modus,
    Hand-Erkennung, Reset, Seed) ist für alle gleich.
    """

    immer_abgleichen = True
    # Hand-Erkennung und täglicher Reset Manuell -> Automatik
    hand_erkennung = True

    def __init__(self, hass: HomeAssistant, brain: Brain, last: Last) -> None:
        super().__init__(hass, brain, last)
        self._freigabe = False
        self._eigene: deque[str] = deque(maxlen=20)   # Context-IDs eigener Befehle
        self._abmelden: list[CALLBACK_TYPE] = []

    # -- Konfiguration --------------------------------------------------------

    @property
    def geraet(self) -> str | None:
        feld = self.last.typ.geraet_feld
        return self.last.daten.get(feld) if feld else None

    def _minuten(self, feld: str) -> timedelta:
        return timedelta(minutes=float(self.last.daten.get(feld, 5)))

    @property
    def frei_ist(self) -> bool | None:
        return self._freigabe

    @property
    def modus(self) -> str | None:
        return self.brain.modus(self.last)

    def _zustand(self, entity_id: str | None) -> State | None:
        return self.hass.states.get(entity_id) if entity_id else None

    def _an(self, zustand: State | None = None) -> bool:
        zustand = zustand or self._zustand(self.geraet)
        return zustand is not None and zustand.state not in (STATE_OFF, *_UNGUELTIG)

    # -- Was Unterklassen anpassen --------------------------------------------

    def _ziel(self) -> str | None:
        """Zielzustand des Geräts, None = nicht anfassen (Manuell, Deaktiviert)."""
        if self.modus == AUTOMATIK:
            return STATE_ON if self._freigabe else STATE_OFF
        if self.modus == AUS:
            return STATE_OFF
        return None

    def _darf(self, an: bool, ziel: str, seit: timedelta) -> bool:
        """Mindestlaufzeit/-pause."""
        if an and ziel == STATE_OFF:
            return seit >= self._minuten("min_laufzeit")
        if not an and ziel != STATE_OFF:
            return seit >= self._minuten("min_pause")
        return True

    async def _schalten(self, ziel: str, ctx: Context) -> None:
        await self.hass.services.async_call(
            "switch", "turn_on" if ziel == STATE_ON else "turn_off",
            {"entity_id": self.geraet}, blocking=True, context=ctx)

    def _ausloeser(self) -> list[str]:
        """Weitere Entities, deren Änderung sofort einen Zyklus auslöst."""
        return []

    # -- Start/Stopp ------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        self._freigabe = self._an() and self.modus == AUTOMATIK
        if self.geraet:
            self._abmelden.append(async_track_state_change_event(
                self.hass, [self.geraet], self._geraet_geaendert))
        if self._ausloeser():
            self._abmelden.append(async_track_state_change_event(
                self.hass, self._ausloeser(), self._anstossen))
        if self.hand_erkennung:
            t = _uhrzeit(self.last.daten.get("reset_zeit"), "00:06:00")
            self._abmelden.append(async_track_time_change(
                self.hass, self._reset, hour=t.hour, minute=t.minute, second=t.second))

    @callback
    def async_stop(self) -> None:
        while self._abmelden:
            self._abmelden.pop()()

    @callback
    def _anstossen(self, _event: Any) -> None:
        self.brain.anstossen()

    # -- Modus ------------------------------------------------------------------

    @callback
    def modus_geaendert(self, alt: str | None, neu: str) -> None:
        # Seed: läuft das Gerät beim Wechsel auf Automatik, bleibt es an.
        self._freigabe = self._an() if neu == AUTOMATIK else False

    @callback
    def _reset(self, _jetzt: Any) -> None:
        if self.modus == MANUELL:
            _LOGGER.info("%s: täglicher Reset Manuell -> Automatik", self.last.kennung)
            self.brain.regler_setzen(self.last, "modus", AUTOMATIK)

    @callback
    def _geraet_geaendert(self, event: Event[EventStateChangedData]) -> None:
        alt, neu = event.data["old_state"], event.data["new_state"]
        self._geraet_gemeldet(alt, neu)
        if not self.hand_erkennung or alt is None or neu is None:
            return
        if alt.state == neu.state or alt.state in _UNGUELTIG or neu.state in _UNGUELTIG:
            return
        if neu.context.id in self._eigene:
            return
        # Trifft das Gerät das Ziel, war es der Aktor selbst (Context verloren).
        if neu.state == self._ziel():
            return
        if self.modus == AUTOMATIK:
            _LOGGER.info("%s: Handeingriff (%s -> %s), Modus -> Manuell",
                         self.last.kennung, alt.state, neu.state)
            self.brain.regler_setzen(self.last, "modus", MANUELL)

    def _geraet_gemeldet(self, alt: State | None, neu: State | None) -> None:
        """Hook für Unterklassen (Laufzeit zählen)."""

    # -- Umsetzen ---------------------------------------------------------------

    async def async_umsetzen(self, frei: bool) -> None:
        if self.modus == AUTOMATIK:
            self._freigabe = frei
        await self._abgleichen()

    async def _abgleichen(self) -> None:
        zustand = self._zustand(self.geraet)
        if zustand is None or zustand.state in _UNGUELTIG:
            return
        ziel = self._ziel()
        if ziel is None or zustand.state == ziel:
            return
        an = self._an(zustand)
        if not an and ziel == STATE_OFF:
            return
        if not self._darf(an, ziel, dt_util.utcnow() - zustand.last_changed):
            return      # nächster Zyklus versucht es wieder
        ctx = Context()
        self._eigene.append(ctx.id)
        await self._schalten(ziel, ctx)
        _LOGGER.info("%s: %s -> %s", self.last.kennung, self.geraet, ziel)


class SchalterAktor(GeraeteAktor):
    """switch-Gerät (Entfeuchter) – Ersatz von
    automation.luftentfeuchter01_steuerung_brain_hands."""


class PoolPumpeAktor(SchalterAktor):
    """Pool-Pumpe – Ersatz von automation.pool_pumpen_steuerung und der
    Quota-Helfer.

    Bedarf = Freigabe des Brains ODER Quota-Fallback (pool.py).
    Zwangslauf: läuft die Wärmepumpe, MUSS die Pumpe laufen – in jedem
    Modus, auch in der Mindestpause (Durchfluss). Gilt auch bei "Brain
    aktiv" aus (Geräteschutz).
    Abschaltzeit (22 Uhr): danach in Automatik aus, sofort, außer Zwangslauf.
    Modus Aus: sofort aus (Umwälzpumpe verträgt häufiges Schalten).
    Mindestlaufzeit nur in Automatik.

    LAUFZEIT HEUTE
        zählt der Aktor selbst (Zeit, in der der Schalter "on" war), im
        Speicher des Brains. Startwert beim ersten Mal: der alte Helfer
        sensor.poolpumpe_laufzeit_heute (const.ALT_POOL_LAUFZEIT).
    """

    def _uhr(self, feld: str, standard: str) -> datetime:
        t = _uhrzeit(self.last.daten.get(feld), standard)
        return dt_util.now().replace(hour=t.hour, minute=t.minute, second=t.second,
                                     microsecond=0)

    @property
    def _zwang(self) -> bool:
        z = self._zustand(self.last.daten.get("zwangslauf"))
        return z is not None and z.state == STATE_ON

    @property
    def _nach_abschaltung(self) -> bool:
        return dt_util.now() >= self._uhr("abschaltzeit", "22:00:00")

    def _ausloeser(self) -> list[str]:
        z = self.last.daten.get("zwangslauf")
        return [z] if z else []

    # -- Laufzeit und Quota ----------------------------------------------------

    @property
    def _daten(self) -> dict[str, Any]:
        return self.brain.aktordaten.setdefault(self.last.subentry_id, {})

    def _tag_pruefen(self) -> None:
        d = self._daten
        heute = dt_util.now().date().isoformat()
        if d.get("datum") == heute:
            return
        mitternacht = dt_util.start_of_local_day()
        d["datum"], d["sekunden"] = heute, 0.0
        if d.get("an_seit"):
            d["an_seit"] = max(dt_util.parse_datetime(d["an_seit"]), mitternacht).isoformat()

    def laufzeit_h(self) -> float:
        self._tag_pruefen()
        d = self._daten
        sek = float(d.get("sekunden", 0.0))
        if d.get("an_seit"):
            sek += (dt_util.utcnow() - dt_util.parse_datetime(d["an_seit"])).total_seconds()
        return sek / 3600

    def quota_soll_h(self) -> float | None:
        t = self._zustand(self.last.daten.get("temperatur"))
        temp = zahl(t.state if t else None)
        if temp is None:
            return None
        d = self.last.daten
        return soll_stunden(temp, float(d.get("volumen_l", 7800)),
                            float(d.get("foerderleistung_lh", 3500)),
                            float(d.get("grad_je_umwaelzung", 7)),
                            float(d.get("umwaelz_min", 3)),
                            float(d.get("umwaelz_max", 5)))

    def quota_fallback(self) -> bool | None:
        soll = self.quota_soll_h()
        if soll is None or self.modus == DEAKTIVIERT:
            return None
        bis = (self._uhr("abschaltzeit", "22:00:00") - dt_util.now()).total_seconds() / 3600
        return fallback(soll, self.laufzeit_h(), bis)

    @callback
    def async_start(self) -> None:
        super().async_start()
        d = self._daten
        if not d.get("initialisiert"):
            # Erster Start: Laufzeit aus dem alten Helfer übernehmen. Eigene
            # Markierung, weil die Sensoren schon vor dem Start lesen (und
            # dabei "datum" anlegen).
            d["initialisiert"] = True
            from .const import ALT_POOL_LAUFZEIT
            alt = self._zustand(ALT_POOL_LAUFZEIT)
            stunden = zahl(alt.state if alt else None) or 0.0
            d["datum"] = dt_util.now().date().isoformat()
            d["sekunden"] = stunden * 3600
            d["an_seit"] = None
            if self._an():
                # Laufzeit bis jetzt steckt schon im Helfer
                d["an_seit"] = dt_util.utcnow().isoformat()
        elif self._an() and not d.get("an_seit"):
            z = self._zustand(self.geraet)
            assert z is not None
            d["an_seit"] = max(z.last_changed, dt_util.start_of_local_day()).isoformat()
        elif not self._an() and d.get("an_seit"):
            # Während HA aus war, ging die Pumpe aus: bis zu ihrem letzten
            # Zustandswechsel zählen, nicht bis jetzt.
            z = self._zustand(self.geraet)
            ende = z.last_changed if z else dt_util.utcnow()
            d["sekunden"] = float(d.get("sekunden", 0.0)) + max(
                0.0, (ende - dt_util.parse_datetime(d["an_seit"])).total_seconds())
            d["an_seit"] = None
        self.brain.speichern()

    def _geraet_gemeldet(self, alt: State | None, neu: State | None) -> None:
        self._tag_pruefen()
        d = self._daten
        if neu is not None and neu.state == STATE_ON and not d.get("an_seit"):
            d["an_seit"] = dt_util.utcnow().isoformat()
        elif (neu is None or neu.state != STATE_ON) and d.get("an_seit"):
            if neu is not None and neu.state in _UNGUELTIG:
                return      # Verbindung weg: Relais hält, weiterzählen
            d["sekunden"] = float(d.get("sekunden", 0.0)) + (
                dt_util.utcnow() - dt_util.parse_datetime(d["an_seit"])).total_seconds()
            d["an_seit"] = None
        self.brain.speichern()

    # -- Ziel und Schutz ----------------------------------------------------------

    def _ziel(self) -> str | None:
        if self.modus == DEAKTIVIERT:
            return None
        if self._zwang:
            return STATE_ON
        if self.modus == AUTOMATIK:
            if self._nach_abschaltung:
                return STATE_OFF
            return STATE_ON if (self._freigabe or self.quota_fallback()) else STATE_OFF
        if self.modus == AUS:
            return STATE_OFF
        return None

    def _darf(self, an: bool, ziel: str, seit: timedelta) -> bool:
        if ziel == STATE_ON:
            return self._zwang or seit >= self._minuten("min_pause")
        # Aus: in Modus Aus und nach der Abschaltzeit sofort
        if self.modus == AUS or self._nach_abschaltung:
            return True
        return seit >= self._minuten("min_laufzeit")

    async def async_schuetzen(self) -> None:
        if self.modus != DEAKTIVIERT and self._zwang and not self._an():
            await self._abgleichen()


class WaermepumpeAktor(SchalterAktor):
    """Pool-Wärmepumpe – Ersatz von automation.pool_warmepumpe_steuerung.

    Boost (zwei Schalter): heizt unabhängig von Modus und Freigabe bis zur
    Endzeit, dann schalten sie sich selbst aus.
    Turbo: 30 s nach dem Einschalten localtuya.set_dp (wenn eingetragen).
    Trockenlauf-Schutz: WP nur mit laufender Pumpe. Der Aktor merkt sich den
    letzten ECHTEN Pumpenzustand (ersetzt input_boolean.poolpumpe_lief_
    zuletzt_bekannt): Verliert der Pumpen-Shelly die Verbindung, während die
    Pumpe lief, läuft die WP weiter (Relais hält). Ist die Pumpe zuletzt
    bestätigt aus und das seit 2 min, geht die WP sofort aus – auch ohne
    Mindestlaufzeit und auch bei "Brain aktiv" aus.
    Keine Hand-Erkennung (gab es in der Automation nicht).
    """

    hand_erkennung = False
    SCHUTZ_NACH = timedelta(minutes=2)
    TURBO_NACH_S = 30

    @property
    def _pumpe(self) -> str | None:
        return self.last.daten.get("pumpe")

    @property
    def _daten(self) -> dict[str, Any]:
        return self.brain.aktordaten.setdefault(self.last.subentry_id, {})

    @property
    def _boost(self) -> bool:
        r = self.brain.regler.get(self.last.subentry_id, {})
        return bool(r.get("boost_abend") or r.get("boost_morgen"))

    def _ausloeser(self) -> list[str]:
        return [self._pumpe] if self._pumpe else []

    @callback
    def async_start(self) -> None:
        super().async_start()
        if self._pumpe:
            z = self._zustand(self._pumpe)
            if z is not None and z.state in (STATE_ON, STATE_OFF):
                self._daten["pumpe_lief"] = z.state == STATE_ON
            self._daten.setdefault("pumpe_lief", True)
            self._abmelden.append(async_track_state_change_event(
                self.hass, [self._pumpe], self._pumpe_geaendert))
        for regler, feld, standard in (("boost_abend", "boost_abend_ende", "19:00:00"),
                                       ("boost_morgen", "boost_morgen_ende", "08:00:00")):
            t = _uhrzeit(self.last.daten.get(feld), standard)
            self._abmelden.append(async_track_time_change(
                self.hass, self._boost_ende(regler),
                hour=t.hour, minute=t.minute, second=t.second))

    def _boost_ende(self, regler: str):
        @callback
        def ende(_jetzt: Any) -> None:
            if self.brain.regler.get(self.last.subentry_id, {}).get(regler):
                _LOGGER.info("%s: %s beendet", self.last.kennung, regler)
                self.brain.regler_setzen(self.last, regler, False)
        return ende

    @callback
    def _pumpe_geaendert(self, event: Event[EventStateChangedData]) -> None:
        neu = event.data["new_state"]
        if neu is not None and neu.state in (STATE_ON, STATE_OFF):
            self._daten["pumpe_lief"] = neu.state == STATE_ON
            self.brain.speichern()

    def _pumpe_kann(self) -> bool:
        """Darf die WP einschalten? Nicht, wenn die Pumpe weg und zuletzt aus."""
        if not self._pumpe:
            return True
        z = self._zustand(self._pumpe)
        unklar = z is None or z.state in _UNGUELTIG
        return not (unklar and not self._daten.get("pumpe_lief", True))

    def _trockenlauf(self) -> bool:
        """WP seit 2 min an, Pumpe zuletzt bestätigt aus und seit 2 min nicht
        an. Die 2 min geben dem Zwangslauf der Pumpe Zeit nachzuziehen."""
        if not self._pumpe or self._daten.get("pumpe_lief", True):
            return False
        z = self._zustand(self._pumpe)
        if z is not None and z.state == STATE_ON:
            return False
        jetzt = dt_util.utcnow()
        pumpe_seit = jetzt - (z.last_changed if z else jetzt)
        wp = self._zustand(self.geraet)
        wp_seit = jetzt - (wp.last_changed if wp else jetzt)
        return pumpe_seit >= self.SCHUTZ_NACH and wp_seit >= self.SCHUTZ_NACH

    def _ziel(self) -> str | None:
        if self.modus == DEAKTIVIERT:
            return None
        if self._boost:
            return STATE_ON
        return super()._ziel()

    def _darf(self, an: bool, ziel: str, seit: timedelta) -> bool:
        if ziel == STATE_ON and not self._pumpe_kann():
            return False
        return super()._darf(an, ziel, seit)

    async def _schalten(self, ziel: str, ctx: Context) -> None:
        await super()._schalten(ziel, ctx)
        d = self.last.daten
        if ziel == STATE_ON and d.get("turbo_geraet") and d.get("turbo_dp"):
            async_call_later(self.hass, self.TURBO_NACH_S, self._turbo)

    async def _turbo(self, _jetzt: Any) -> None:
        if not self._an():
            return
        d = self.last.daten
        await self.hass.services.async_call(
            "localtuya", "set_dp",
            {"device_id": d["turbo_geraet"], "dp": int(d["turbo_dp"]),
             "value": d.get("turbo_wert", "turbo")}, blocking=False)

    async def async_umsetzen(self, frei: bool) -> None:
        if await self._schutz_aus():
            return
        await super().async_umsetzen(frei)

    async def async_schuetzen(self) -> None:
        await self._schutz_aus()

    async def _schutz_aus(self) -> bool:
        if self.modus == DEAKTIVIERT or not (self._an() and self._trockenlauf()):
            return False
        _LOGGER.warning("%s: Pumpe läuft nicht – WP aus (Trockenlauf-Schutz)",
                        self.last.kennung)
        ctx = Context()
        self._eigene.append(ctx.id)
        await super()._schalten(STATE_OFF, ctx)
        return True


class KlimaAktor(GeraeteAktor):
    """Klimaanlage – Ersatz von
    automation.klimaanlagen_ausfuhrung_freigabe_vorwahl_hand.

    Ziel in Automatik: Freigabe -> hvac_mode aus der gemeinsamen Betriebsart
    (select.brain_klima_betriebsart), bei "nur kühlen" immer cool; keine
    Freigabe -> off. Modus Aus schaltet ab (entschieden 04.12.2026, früher
    unangetastet). Solltemperatur wird bewusst nicht gesetzt.
    """

    def _hvac(self) -> str:
        if self.last.daten.get("nur_kuehlen"):
            return "cool"
        return BETRIEBSARTEN.get(self.brain.klima_betriebsart(), "cool")

    def _ziel(self) -> str | None:
        if self.modus == AUTOMATIK:
            return self._hvac() if self._freigabe else STATE_OFF
        if self.modus == AUS:
            return STATE_OFF
        return None

    async def _schalten(self, ziel: str, ctx: Context) -> None:
        await self.hass.services.async_call(
            "climate", "set_hvac_mode",
            {"entity_id": self.geraet, "hvac_mode": ziel}, blocking=True, context=ctx)


class WallboxAktor(Aktor):
    """go-e Wallbox – Ersatz von automation.ev1_charging,
    ev1_pv_laden_1_phasig_dynamisch und ev_phasenumschaltung_1_3_timer.

    Die Integration ist EINZIGER Besitzer der go-e (frc, psm, amp, acs) und
    der Hausakku-Sperre (entschieden 05.12.2026). Zwei Stellen, die dieselbe
    Wallbox schalten, hätten sich über den Lademerker abstimmen müssen.

    Was entschieden wird, steht in wallbox.py (rein, getestet). Hier nur:
    Eingänge lesen, Befehle ausführen, Zustand halten.

    ZUSTAND (über Neustarts im Speicher des Brains)
        merker  – Lademerker, veröffentlicht als sensor.brain_<kennung>_
                  lademerker (liest automation.ev_ladekosten)
        pv_frei – gehaltene PV-Freigabe (früher input_boolean.pv_vorhanden_ev1)
        Startwerte beim ersten Mal aus den alten Helfern.

    LADEPLAN (seit 0.5.0)
        Der Ladeplaner (planer.py) liefert Nachtziel, Spätschicht und
        sonniges Gate für heute. Wirksam werden sie hier als Vorränge über
        den eingestellten Werten (ladeplan.grenzen): Die Regler MinSOC/
        MaxSOC des Autos und MinSOC Hausakku werden nie umgeschrieben.

    TAKT
        Zustandsautomat in jedem Brain-Zyklus (30 s + bei Änderung von
        Steckdose, Ladestatus und jedem Regler).
        Ampere und Phasen im eigenen 20-s-Takt, wie die Automation.
        Beides nur bei "Brain aktiv".

    BEFEHLE
        Je 1 s Abstand, wie in der Automation (go-e über MQTT verschluckt
        sonst Befehle). Ein Lock verhindert, dass sich zwei Läufe mischen.

    ZWEITE WALLBOX (seit 0.10.0)
        Hängen zwei Wallboxen an einer Leitung, meldet jede dem Brain, was
        sie gerade will und eingestellt hat (leitung_box), dazu ihren
        Ladebedarf bis MaxSOC (bedarf_bis_max): Wer mehr braucht, bekommt
        mehr von den Ampere über 6 A. Ihr Ladestrom
        wird auf den fairen Anteil begrenzt (_mit_leitung); bevor sie
        startet, regeln die anderen sofort herunter. Die Entladesperre
        richtet sich nach ALLEN Wallboxen (eine sperrt -> gesperrt).

    AKKU-SCHUTZ (seit 0.5.1)
        Nach jedem Zyklus wird die Sperre mit wallbox.akku_soll abgeglichen
        – auch wenn kein Zweig passt (Manuell, Laden per App) und bei
        "Brain aktiv" aus (async_schuetzen). Geschrieben wird nur bei
        Abweichung.

    SOC-SCHÄTZUNG (seit 0.6.0)
        Ist das Feld "zaehler" (eto) gesetzt, ist soc_auto der ROHE SOC des
        Autos, und die Integration schreibt ihn fort, solange das Auto
        offline ist (soc.py). Puffer und Schätzfehler liegen in den
        Aktordaten (Store), Startwerte einmalig aus den alten Helfern.
        Abgleich bei jeder Änderung des rohen SOC auf einen gültigen Wert –
        wie die frühere Automation (Trigger mit not_to unavailable).

    HAND-ERKENNUNG (seit 0.5.1)
        Wechselt frc auf einen Wert, den die Integration nicht befohlen hat,
        während das Auto steckt (App, Karte), geht der Modus auf Manuell –
        wie bei den anderen Lasten. Dann funkt die Integration nicht
        dazwischen, der Akku bleibt über den Akku-Schutz gesperrt, und um
        die Reset-Zeit geht es zurück auf Automatik.
        Erkannt über Soll/Ist statt Context: Die go-e meldet ihren Zustand
        über MQTT zurück, der Context eines eigenen Befehls geht dabei
        verloren. Steckt das Auto nicht, zählt ein Wechsel nicht (falls die
        go-e frc beim Abstecken selbst zurücksetzt).
    """

    immer_abgleichen = True
    TAKT = timedelta(seconds=20)
    PAUSE_S = 1.0

    def __init__(self, hass: HomeAssistant, brain: Brain, last: Last) -> None:
        super().__init__(hass, brain, last)
        self._freigabe = False
        self._lock = asyncio.Lock()
        self._abmelden: list[CALLBACK_TYPE] = []
        self._phase_seit: dict[int, datetime | None] = {1: None, 3: None}
        self.planer = Ladeplaner(hass, brain, last)
        # Zuletzt befohlener frc-Wert (Hand-Erkennung über Soll/Ist)
        self._frc_soll: str | None = None
        # Netz-Limit greift gerade (nur fürs Log: Beginn und Ende melden)
        self._limit_aktiv = False
        # Gemeinsame Leitung (seit 0.10.0): gewünschter Strom und Beginn des
        # letzten Starts (bis das Auto "charging" meldet, belegt die Box die
        # Leitung schon – sonst regelte die andere in der Zeit wieder hoch).
        self._wunsch = 0
        self._start_seit: datetime | None = None
        self._leitung_aktiv = False
        # Anzeige (sensor.py): "Leitung geteilt: 10 von 16 A (...)", sonst None
        self.leitung_hinweis: str | None = None

    # -- Zustand ----------------------------------------------------------------

    @property
    def _daten(self) -> dict[str, Any]:
        return self.brain.aktordaten.setdefault(self.last.subentry_id, {})

    @property
    def frei_ist(self) -> bool | None:
        return self._freigabe

    @property
    def lademerker(self) -> str:
        return self._daten.get("merker", wb.AUTOAUS)

    def _regler(self, schluessel: str) -> Any:
        return self.brain.regler.get(self.last.subentry_id, {}).get(schluessel)

    @property
    def minsoc_wirksam(self) -> float | None:
        """Hausakku-Gate fürs PV-Laden: an sonnigen Spät-Fahrtagen der
        abgesenkte Wert (Auto nimmt PV sofort mit), sonst der eingestellte.
        Gilt auch für die Zuteilung des Brains (brain._last_werte)."""
        if self.planer.gate_sonnig():
            return self._regler("minsoc_sonnig")
        return self._regler("minsoc")

    def grenzen(self) -> tuple[float | None, float | None]:
        """Wirksame MinSOC/MaxSOC des Autos (Vorränge, ohne Vollladen)."""
        return lp.grenzen(self._regler("minsoc_ev"), self._regler("maxsoc_ev"),
                          self.planer.im_fenster(), self.planer.nachtziel_heute(),
                          bool(self._regler("nacht_voll")))

    @property
    def minsoc_ev_wirksam(self) -> float | None:
        """Bis wohin gerade aus dem Netz geladen würde: Vollladen 100 %,
        sonst MinSOC mit Nachtziel/Octopus. Für Auswertungen wie den
        Ladebedarf (früher lasen sie den umgeschriebenen Helfer)."""
        if self._regler("vollladen"):
            return wb.VOLL_MINSOC
        return self.grenzen()[0]

    def ziel_naechste_nacht(self) -> float | None:
        """MinSOC, den das NÄCHSTE Nachtfenster hätte: dieselben Vorränge
        wie im Fenster (lp.grenzen), mit dem Nachtziel des nächsten
        Fensters. Vollladen zählt wie im Zustandsautomaten als 100 %."""
        if self._regler("vollladen"):
            return wb.VOLL_MINSOC
        return lp.grenzen(self._regler("minsoc_ev"), self._regler("maxsoc_ev"), True,
                          self.planer.nachtziel_naechstes(),
                          bool(self._regler("nacht_voll")))[0]

    @property
    def einstecken_noetig(self) -> bool | None:
        """Auto steckt nicht, die nächste Nacht würde aber laden."""
        return wb.einstecken_noetig(self._wert("steckt", schalter), self.soc_effektiv,
                                    self.ziel_naechste_nacht(),
                                    self.brain.modus(self.last), self.brain.aktiv)

    # -- SOC (mit Schätzung) ----------------------------------------------------

    @property
    def _schaetzt(self) -> bool:
        return bool(self.last.daten.get("zaehler"))

    def _faktor(self) -> float:
        wert = self._regler("kwh_pro_prozent")
        return float(wert) if wert else 0.854

    def _puffer(self) -> sc.Puffer:
        d = self._daten
        return sc.Puffer(d.get("soc_puffer"), d.get("soc_zaehler"))

    def soc(self) -> tuple[float | None, bool]:
        """(SOC, geschätzt?) – ohne Zähler der Wert von soc_auto."""
        echt = self._wert("soc_auto")
        if not self._schaetzt:
            return echt, False
        return sc.effektiv(echt, self._puffer(), self._wert("zaehler"), self._faktor())

    @property
    def soc_effektiv(self) -> float | None:
        return self.soc()[0]

    @property
    def soc_geschaetzt(self) -> bool | None:
        wert, geschaetzt = self.soc()
        return None if wert is None else geschaetzt

    @property
    def soc_schaetzfehler(self) -> float | None:
        return self._daten.get("soc_fehler")

    @property
    def bedarf_bis_max(self) -> float | None:
        """kWh bis MaxSOC (Vollladen: 100 %) – Gewicht, wenn zwei Autos
        sich Überschuss oder Leitung teilen (seit 0.10.0)."""
        ziel = wb.VOLL_MINSOC if self._regler("vollladen") else self.grenzen()[1]
        return sc.ladebedarf(self.soc_effektiv, ziel, self._faktor())

    @property
    def ladebedarf(self) -> float | None:
        """kWh am Zähler bis zum wirksamen Netz-Boden (sensor.ev1_ladebedarf)."""
        return sc.ladebedarf(self.soc_effektiv, self.minsoc_ev_wirksam, self._faktor())

    def _abgleich(self, echt: float) -> None:
        zaehler = self._wert("zaehler")
        if zaehler is None or zaehler <= 0:
            return
        neu, fehler = sc.abgleich(echt, self._puffer(), zaehler, self._faktor())
        d = self._daten
        d["soc_puffer"], d["soc_zaehler"] = neu.soc, neu.zaehler
        if fehler is not None:
            d["soc_fehler"] = fehler
            _LOGGER.info("%s: SOC-Schätzfehler %+.1f %%", self.last.kennung, fehler)
        self.brain.speichern()

    @callback
    def _soc_gemeldet(self, event: Event[EventStateChangedData]) -> None:
        alt, neu = event.data["old_state"], event.data["new_state"]
        echt = zahl(neu.state) if neu is not None else None
        if echt is None or echt < 0 or (alt is not None and alt.state == neu.state):
            return
        self._abgleich(echt)

    def _soc_starten(self) -> None:
        """Startwerte einmalig aus den Helfern der alten Automation, sonst
        mit dem aktuellen echten SOC füllen."""
        from .const import ALT_SCHAETZFEHLER, ALT_SOC_PUFFER, ALT_ZAEHLER_PUFFER
        d = self._daten
        if not d.get("soc_init"):
            d["soc_init"] = True
            for schluessel, eid in (("soc_puffer", ALT_SOC_PUFFER),
                                    ("soc_zaehler", ALT_ZAEHLER_PUFFER),
                                    ("soc_fehler", ALT_SCHAETZFEHLER)):
                z = self.hass.states.get(eid)
                wert = zahl(z.state if z else None)
                if wert is not None:
                    d[schluessel] = wert
            self.brain.speichern()
        echt = self._wert("soc_auto")
        if not self._puffer().gefuellt and echt is not None and echt >= 0:
            self._abgleich(echt)
        self._abmelden.append(async_track_state_change_event(
            self.hass, [self.last.daten["soc_auto"]], self._soc_gemeldet))

    def _wert(self, feld: str, umwandeln: Any = zahl) -> Any:
        eid = self.last.daten.get(feld)
        z = self.hass.states.get(eid) if eid else None
        return umwandeln(z.state if z else None)

    # -- Gemeinsame Leitung und Entladesperre (seit 0.10.0) -------------------------

    START_FENSTER = timedelta(minutes=2)

    def _goe(self, feld: str) -> str | None:
        """Wert einer go-e-Entity (Status, frc, psm) als interne Kennung –
        gleich, ob die go-e-Integration alt ("Charging") oder neu
        ("charging") schreibt (wallbox.goe_wert, seit 0.11.0)."""
        return wb.goe_wert(self._wert(feld, text))

    def _laedt(self) -> bool:
        return self._goe("auto_status") == wb.STATUS_LAEDT

    def akku_soll_eigen(self) -> str | None:
        """Was DIESE Wallbox für die Entladesperre verlangt (wallbox.akku_soll)."""
        return wb.akku_soll(self._daten.get("merker", wb.AUTOAUS), self._laedt(),
                            self.brain.modus(self.last) or wb.AUTOMATIK)

    def _phasen_ist(self) -> int | None:
        psm = self._goe("psm")
        return 1 if psm == wb.EINPHASIG else (3 if psm == wb.DREIPHASIG else None)

    def _belegt_leitung(self) -> bool:
        """Lädt das Auto, oder läuft gerade ein Start (bis 2 min)?"""
        if self._laedt():
            return True
        return (self._start_seit is not None
                and dt_util.utcnow() - self._start_seit < self.START_FENSTER)

    def leitung_box(self, phasen: int | None = None, wunsch: int | None = None,
                    gewicht: float = 1.0) -> wb.LeitungsBox:
        """Diese Wallbox an der gemeinsamen Leitung (wallbox.LeitungsBox).
        ``phasen``/``wunsch`` gesetzt = so, wie sie gleich laden will."""
        belegt = self._belegt_leitung() or wunsch is not None
        ph = phasen if phasen is not None else self._phasen_ist()
        return wb.LeitungsBox(
            self.last.kennung,
            wb.belegte_phasen(ph, self.last.daten.get("phase_einphasig")),
            (self._wunsch if wunsch is None else wunsch) if belegt else 0,
            int(self._wert("amp") or 0) if self._belegt_leitung() else 0, gewicht)

    def _hinweis(self, ampere: int) -> str:
        """Text für Grund/Attribut: wie viel der Leitung, mit wem, warum."""
        andere = [a for a in self.brain.wallboxen if a is not self]
        bedarf = " zu ".join("?" if b is None else "%.0f kWh" % b
                             for b in [self.bedarf_bis_max, *(a.bedarf_bis_max for a in andere)])
        return "Leitung geteilt mit %s: %d von %d A (Bedarf %s)" % (
            ", ".join(a.last.kennung for a in andere), ampere,
            self.brain._leitung_limit(), bedarf)

    async def leitung_herunter(self, ampere: int) -> None:
        """Eine andere Wallbox braucht ihren Anteil: sofort herunter."""
        self.leitung_hinweis = self._hinweis(ampere)
        _LOGGER.info("%s: Leitung geteilt, Ladestrom -> %d A", self.last.kennung, ampere)
        await self._dienst("number", "set_value", self.last.daten["amp"], value=ampere)

    def _mit_leitung(self, ziel: int, phasen: int | None, wunsch: int | None = None) -> int:
        """Ladestrom auf den Anteil an der gemeinsamen Leitung begrenzen
        (brain.leitung_grenze). Mit einer Wallbox: ``ziel`` unverändert.
        Nie unter 6 A – reicht die Leitung gerade nicht, regelt die andere
        Box im selben Moment herunter (leitung_freimachen)."""
        self._wunsch = ziel if wunsch is None else wunsch
        grenze = self.brain.leitung_grenze(self, phasen, self._wunsch)
        if grenze is None or grenze >= ziel:
            self.leitung_hinweis = None
            if self._leitung_aktiv:
                self._leitung_aktiv = False
                _LOGGER.info("%s: Leitung wieder frei", self.last.kennung)
            return ziel
        ergebnis = max(wb.AMPERE_MIN, grenze)
        self.leitung_hinweis = self._hinweis(ergebnis)
        if not self._leitung_aktiv:
            self._leitung_aktiv = True
            _LOGGER.info("%s: Leitung geteilt, Ladestrom %d -> %d A", self.last.kennung,
                         ziel, ergebnis)
        return ergebnis

    # -- Start/Stopp ------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        from .const import ALT_EV_FREIGABE, ALT_EV_LADEMERKER, ALT_EV_PV_FREI, ERSTE_WALLBOX
        d = self._daten
        # Die ev1_*-Helfer gehören zum ersten Auto; eine zweite Wallbox
        # beginnt leer (sonst übernähme sie z. B. dessen "MinSOC")
        erste = self.last.kennung == ERSTE_WALLBOX
        if not d.get("initialisiert"):
            d["initialisiert"] = True
            alt = self.hass.states.get(ALT_EV_LADEMERKER) if erste else None
            d["merker"] = alt.state if alt and alt.state in wb.MERKER else wb.AUTOAUS
            alt = self.hass.states.get(ALT_EV_PV_FREI) if erste else None
            d["pv_frei"] = bool(alt and alt.state == STATE_ON)
            self.brain.speichern()
        alt = self.hass.states.get(ALT_EV_FREIGABE) if erste else None
        self._freigabe = bool(alt and alt.state == STATE_ON) or bool(d.get("pv_frei"))
        frc = self.last.daten.get("frc")
        z = self.hass.states.get(frc) if frc else None
        # Was beim Start an der go-e steht, gilt als gewollt (als Kennung,
        # damit alte und neue Schreibweise gleich zählen, seit 0.11.0)
        self._frc_soll = wb.goe_wert(z.state) if z is not None else None
        if frc:
            self._abmelden.append(async_track_state_change_event(
                self.hass, [frc], self._frc_geaendert))
        ausloeser = [self.last.daten.get(f) for f in ("steckt", "auto_status")]
        ausloeser = [e for e in ausloeser if e]
        if ausloeser:
            self._abmelden.append(async_track_state_change_event(
                self.hass, ausloeser, self._anstossen))
        self._abmelden.append(async_track_time_interval(
            self.hass, self._takt, self.TAKT))
        t = _uhrzeit(self.last.daten.get("reset_zeit"), "00:06:00")
        self._abmelden.append(async_track_time_change(
            self.hass, self._reset, hour=t.hour, minute=t.minute, second=t.second))
        self.planer.async_start()
        if self._schaetzt and self.last.daten.get("soc_auto"):
            self._soc_starten()

    @callback
    def async_stop(self) -> None:
        while self._abmelden:
            self._abmelden.pop()()
        self.planer.async_stop()

    @callback
    def _anstossen(self, _event: Any) -> None:
        self.brain.anstossen()

    @callback
    def _frc_geaendert(self, event: Event[EventStateChangedData]) -> None:
        alt, neu = event.data["old_state"], event.data["new_state"]
        if (alt is None or neu is None or alt.state in _UNGUELTIG
                or neu.state in _UNGUELTIG or alt.state == neu.state):
            return
        if wb.goe_wert(neu.state) == self._frc_soll:
            return                      # eigener Befehl (auch in der anderen Schreibweise)
        if wb.goe_wert(alt.state) == wb.goe_wert(neu.state):
            return                      # nur die Schreibweise gewechselt (go-e-Update)
        if self._wert("steckt", schalter) is not True:
            return
        modus = self.brain.modus(self.last)
        if modus in (wb.AUTOMATIK, wb.AUS):
            _LOGGER.warning("%s: Handeingriff an der go-e (frc %s -> %s), Modus -> Manuell",
                            self.last.kennung, alt.state, neu.state)
            self._frc_soll = wb.goe_wert(neu.state)
            self.brain.regler_setzen(self.last, "modus", wb.MANUELL)

    @callback
    def _reset(self, _jetzt: Any) -> None:
        if self.brain.modus(self.last) == wb.MANUELL:
            _LOGGER.info("%s: täglicher Reset Manuell -> Automatik", self.last.kennung)
            self.brain.regler_setzen(self.last, "modus", wb.AUTOMATIK)

    # -- Eingänge ---------------------------------------------------------------

    def _eingang(self) -> wb.Eingang:
        d = self._daten
        r = self.brain.regler.get(self.last.subentry_id, {})
        status = self._goe("auto_status")
        vollladen = bool(r.get("vollladen"))
        # Merken, ob in diesem Vollladen schon geladen wurde: erst dann
        # heißt "complete" (alt "Complete"), dass das Auto voll ist.
        if not vollladen:
            d.pop("voll_hat_geladen", None)
        elif status == wb.STATUS_LAEDT and not d.get("voll_hat_geladen"):
            d["voll_hat_geladen"] = True
            self.brain.speichern()
        minsoc_ev, maxsoc_ev = self.grenzen()
        return wb.Eingang(
            merker=d.get("merker", wb.AUTOAUS),
            pv_frei=bool(d.get("pv_frei")),
            brain_frei=self._freigabe,
            gesteckt=self._wert("steckt", schalter),
            laedt=status == wb.STATUS_LAEDT,
            soc=self.soc_effektiv,
            minsoc_ev=minsoc_ev,
            maxsoc_ev=maxsoc_ev,
            vollladen=vollladen,
            modus=self.brain.modus(self.last) or wb.AUTOMATIK,
            akku_soc=self.brain.quelle_wert("soc"),
            # Dynamischer MinSOC: Akku wird laut Bilanz trotzdem voll
            minsoc_akku=0.0 if self.brain.minsoc_dyn_frei else self.minsoc_wirksam,
            minsoc_akku_speicher=r.get("minsoc_speicher"),
            spaetschicht=self.planer.spaetschicht(),
            restenergie=self._wert("restenergie"),
            ueberschuss=self.brain.quelle_wert("ueberschuss"),
            einschalten_ab=r.get("einschalten_ab"),
            voll_fertig=bool(vollladen and d.get("voll_hat_geladen")
                             and status == wb.STATUS_FERTIG),
        )

    # -- Zustandsautomat --------------------------------------------------------

    async def async_umsetzen(self, frei: bool) -> None:
        self._freigabe = frei
        if self._lock.locked():
            return      # läuft noch (Befehle mit Pausen), nächster Zyklus
        async with self._lock:
            e = self._eingang()
            pv = wb.pv_freigabe(e)
            if pv != e.pv_frei:
                self._daten["pv_frei"] = pv
                self.brain.speichern()
            plan = wb.entscheiden(replace(e, pv_frei=pv))
            if plan is not None:
                _LOGGER.info("%s: %s (%s -> %s)", self.last.kennung, plan.zweig,
                             e.merker, plan.merker)
                if plan.merker != e.merker:
                    self._daten["merker"] = plan.merker
                    self.brain.speichern()
                    self.brain.anstossen_spaeter()
                await self._ausfuehren(plan.befehle)
            await self._akku_pruefen()

    async def async_schuetzen(self) -> None:
        """Bei "Brain aktiv" aus: nur der Akku-Schutz (Geräteschutz)."""
        if self._lock.locked():
            return
        async with self._lock:
            await self._akku_pruefen()

    def _hausakku_sperrt(self) -> bool:
        """Entladesperre über das Gerät Hausakku (seit 0.9.0)?"""
        h = self.brain.hausakku
        return h is not None and h.hat_sperre()

    async def _akku_pruefen(self) -> None:
        """Sperre mit der Regel abgleichen (wallbox.akku_soll), nur bei
        Abweichung schreiben. Kostal nicht lesbar -> nichts tun."""
        d = self.last.daten
        if not d.get("akku_sperre") and not self._hausakku_sperrt():
            return
        # Über alle Wallboxen: sperrt eine, bleibt gesperrt (seit 0.10.0)
        soll = wb.akku_soll_gesamt(self.akku_soll_eigen(), self.brain.akku_soll_andere(self))
        if soll is None:
            return
        if self._hausakku_sperrt():
            assert self.brain.hausakku is not None
            await self.brain.hausakku.async_sperre(soll)
            return
        watt = float(d.get("akku_sperre_laden" if soll == "laden" else "akku_sperre_normal")
                     or (15000 if soll == "laden" else 50))
        ist = self._wert("akku_sperre")
        if ist is None or abs(ist - watt) < 1:
            return
        _LOGGER.info("%s: Akku-Sperre %s (%.0f -> %.0f W)", self.last.kennung,
                     soll, ist, watt)
        await self._dienst("number", "set_value", d["akku_sperre"], value=watt)

    async def _ausfuehren(self, befehle: list[tuple[str, object]]) -> None:
        d = self.last.daten
        # Gemeinsame Leitung (seit 0.10.0): Startet dieser Plan das Laden,
        # erst die anderen Wallboxen auf ihren Anteil herunter, dann den
        # eigenen Strom VOR "Laden" auf den Anteil setzen (die go-e startet
        # sonst mit dem zuletzt eingestellten Strom). Nur mit mehreren Boxen.
        startet = ("frc", wb.LADEN) in befehle
        phasen = self._phasen_ist()
        for was, wert in befehle:
            if was == "psm":
                phasen = 1 if wert == wb.EINPHASIG else 3
        ampere = next((int(w) for was, w in befehle if was == "amp"),  # type: ignore[call-overload]
                      wb.AMPERE_MAX)
        geteilt = startet and len(self.brain.wallboxen) > 1
        if startet:
            self._start_seit = dt_util.utcnow()
        if geteilt:
            await self.brain.leitung_freimachen(self, phasen, ampere)
            await self._dienst("number", "set_value", d["amp"],
                               value=self._mit_leitung(ampere, phasen))
        for i, (was, wert) in enumerate(befehle):
            if i:
                await asyncio.sleep(self.PAUSE_S)
            if was in ("frc", "psm"):
                if was == "frc":
                    self._frc_soll = str(wert)   # vor dem Befehl: Echo ist "eigen"
                await self._goe_waehlen(was, str(wert))
            elif was == "amp":
                if geteilt:
                    wert = self._mit_leitung(int(wert), phasen)  # type: ignore[call-overload]
                await self._dienst("number", "set_value", d["amp"], value=wert)
            elif was == "acs":
                await self._dienst("switch", "turn_on" if wert else "turn_off", d["acs"])
            elif was == "vollladen":
                # Eigener Regler: ausschalten = Vorrang endet
                self.brain.regler_setzen(self.last, "vollladen", bool(wert))
            elif was == "akku" and self._hausakku_sperrt():
                assert self.brain.hausakku is not None
                # Eine andere Wallbox lädt aus dem Netz: gesperrt lassen
                wert = wb.akku_soll_gesamt(str(wert), self.brain.akku_soll_andere(self))
                await self.brain.hausakku.async_sperre(str(wert), nur_abweichung=False)
            elif was == "akku" and d.get("akku_sperre"):
                wert = wb.akku_soll_gesamt(str(wert), self.brain.akku_soll_andere(self))
                watt = d.get("akku_sperre_laden" if wert == "laden" else "akku_sperre_normal")
                await self._dienst("number", "set_value", d["akku_sperre"],
                                   value=float(watt if watt is not None else 50))

    async def _goe_waehlen(self, feld: str, kennung: str) -> None:
        """Select der go-e (frc, psm) auf eine interne Kennung stellen.

        Geschrieben wird die Option, die die Entity GERADE anbietet (Attribut
        ``options``): "Charge" bei der alten go-e-Integration, "charge" bei
        der neuen (wallbox.goe_option). Passt keine – Entity fehlt, ist
        unavailable oder kennt den Wert nicht –, geht kein Befehl raus: Ein
        falscher Optionstext würde nur eine Fehlermeldung von HA bringen,
        und was die go-e dann täte, wäre offen."""
        eid = self.last.daten.get(feld)
        z = self.hass.states.get(eid) if eid else None
        option = wb.goe_option(kennung, z.attributes.get("options") if z else None)
        if option is None:
            _LOGGER.warning("%s: go-e %s bietet keine Option für '%s' an (Optionen: %s) "
                            "– Befehl nicht gesendet", self.last.kennung, eid, kennung,
                            z.attributes.get("options") if z else "Entity fehlt")
            return
        await self._dienst("select", "select_option", eid, option=option)

    async def _dienst(self, domain: str, dienst: str, entity_id: str, **daten: Any) -> None:
        try:
            await self.hass.services.async_call(
                domain, dienst, {"entity_id": entity_id, **daten}, blocking=True)
        except Exception:  # noqa: BLE001 – ein Befehl darf die Kette nicht abbrechen
            _LOGGER.exception("%s: %s.%s für %s fehlgeschlagen",
                              self.last.kennung, domain, dienst, entity_id)

    # -- Ampere und Phasen (20-s-Takt) --------------------------------------------

    # -- Ablaufzeiten (seit 0.8.0) ------------------------------------------------

    VOLLLADEN_MAX = timedelta(hours=24)

    def _ablauf_pruefen(self) -> None:
        """Schalter, die sonst stehen blieben, bis jemand sie ausschaltet:

        * Octopus-Nacht gilt für EINE Nacht: aus, sobald das Nachtfenster
          nach dem Einschalten vorbei ist (05:00). Sonst lädt das Auto
          jede Nacht voll, wenn man das Ausschalten vergisst.
        * Vollladen höchstens 24 h. Es endet sonst nur beim Ausstecken oder
          wenn das Auto voll ist – begrenzt das Auto selbst (z. B. 80 %)
          und bleibt eingesteckt, stünde Vollladen tagelang an.
        Der Zeitpunkt des Einschaltens liegt in den Aktordaten (übersteht
        Neustarts).
        """
        d = self._daten
        jetzt = dt_util.now()
        for schluessel, ende in (("nacht_voll", self._nacht_ende_nach),
                                 ("vollladen", lambda seit: seit + self.VOLLLADEN_MAX)):
            merker = f"{schluessel}_seit"
            if not self._regler(schluessel):
                if d.pop(merker, None) is not None:
                    self.brain.speichern()
                continue
            seit = dt_util.parse_datetime(d[merker]) if d.get(merker) else None
            if seit is None:
                d[merker] = jetzt.isoformat()
                self.brain.speichern()
                continue
            if jetzt >= ende(dt_util.as_local(seit)):
                _LOGGER.info("%s: %s abgelaufen, aus", self.last.kennung, schluessel)
                d.pop(merker, None)
                self.brain.regler_setzen(self.last, schluessel, False)

    def _nacht_ende_nach(self, seit: datetime) -> datetime:
        """Ende des ersten Nachtfensters nach ``seit`` (lokal)."""
        t = _uhrzeit(self.last.daten.get("nacht_ende"), "05:00:00")
        ende = seit.replace(hour=t.hour, minute=t.minute, second=t.second, microsecond=0)
        return ende if ende > seit else ende + timedelta(days=1)

    def _netzlimit_ampere(self, phasen: int | None) -> int | None:
        """Höchster Ladestrom wegen des Netz-Limits (wallbox.ampere_netzlimit)."""
        d = self.brain.entry.data
        quelle = d.get(CONF_NETZ_BEZUG, NETZ_QUELLEN[CONF_NETZ_BEZUG])
        if not quelle:
            return None
        z = self.hass.states.get(quelle)
        return wb.ampere_netzlimit(float(d.get(CONF_NETZ_LIMIT, NETZ_LIMIT_STANDARD)),
                                   zahl(z.state if z else None), self._wert("leistung"),
                                   phasen)

    def _ampere_mit_limit(self, ziel: int, phasen: int | None) -> int:
        """Ladestrom auf das Netz-Limit und die gemeinsame Leitung begrenzen,
        nie unter 6 A. Das Netz-Limit ist mit zwei Autos an EINER 11-kW-
        Leitung praktisch nicht erreichbar (11 kW + Kochfeld + Haus); es
        rechnet trotzdem richtig: Was die andere Box zieht, steckt im Bezug.
        Die Leitung (16 A je Phase für beide) teilt der Brain fair auf."""
        wunsch = ziel
        grenze = self._netzlimit_ampere(phasen)
        if grenze is None or grenze >= ziel:
            if self._limit_aktiv:
                self._limit_aktiv = False
                _LOGGER.info("%s: Netz-Limit wieder frei", self.last.kennung)
        else:
            if not self._limit_aktiv:
                self._limit_aktiv = True
                _LOGGER.warning("%s: Netz-Limit erreicht, Ladestrom %d -> %d A",
                                self.last.kennung, ziel, max(wb.AMPERE_MIN, grenze))
            ziel = max(wb.AMPERE_MIN, grenze)
        return self._mit_leitung(ziel, phasen, wunsch)

    async def _takt(self, _jetzt: Any) -> None:
        if not self.brain.aktiv:
            return
        # Ablaufzeiten unabhängig davon, ob gerade Befehle laufen
        self._ablauf_pruefen()
        if self._lock.locked():
            return
        e = self._eingang()
        ist = self._phasen_ist()
        if not (e.modus == wb.AUTOMATIK and e.laedt and e.merker in wb.PV_MERKER):
            self._phase_seit = {1: None, 3: None}
            # Netz-Pflichtladen/Vollladen laufen mit 16 A – auch hier das
            # Netz-Limit einhalten (und danach wieder auf 16 A).
            if e.modus == wb.AUTOMATIK and e.laedt:
                ziel = self._ampere_mit_limit(wb.AMPERE_MAX, ist)
                if ziel != self._wert("amp"):
                    async with self._lock:
                        await self._dienst("number", "set_value", self.last.daten["amp"],
                                           value=ziel)
            elif e.laedt:
                # Laden von Hand (Manuell): belegt die Leitung mit dem, was
                # eingestellt ist – die andere Box richtet sich danach.
                self._wunsch = int(self._wert("amp") or 0)
            return
        ev = (self.brain.ergebnis.ev.get(self.last.kennung)
              if self.brain.ergebnis else None)
        async with self._lock:
            if await self._phasen(ev, ist):
                return
            ziel = self._ampere_mit_limit(wb.ziel_ampere(ev.budget if ev else None, ist), ist)
            if ziel != self._wert("amp"):
                await self._dienst("number", "set_value", self.last.daten["amp"], value=ziel)

    async def _phasen(self, ev: Any, ist: int | None) -> bool:
        """Umschalten, wenn die Vorschau die Hysterese lang steht. True =
        umgeschaltet (Ampere sind dann schon gesetzt)."""
        jetzt = dt_util.utcnow()
        hysterese = timedelta(seconds=float(self.last.daten.get("phasen_hysterese", 120)))
        for ziel, von in ((3, 1), (1, 3)):
            if ev is not None and ev.phasen == ziel and ist == von:
                seit = self._phase_seit[ziel] = self._phase_seit[ziel] or jetzt
                if jetzt - seit >= hysterese:
                    self._phase_seit = {1: None, 3: None}
                    _LOGGER.info("%s: %d- -> %d-phasig", self.last.kennung, von, ziel)
                    await self._goe_waehlen("psm", wb.DREIPHASIG if ziel == 3 else wb.EINPHASIG)
                    await asyncio.sleep(self.PAUSE_S)
                    await self._dienst("number", "set_value", self.last.daten["amp"],
                                       value=self._mit_leitung(wb.begrenzt(ev.ampere), ziel))
                    return True
            else:
                self._phase_seit[ziel] = None
        return False


# Schlüssel aus lasttypen.LastTyp.aktor -> Klasse
AKTOREN: dict[str, type[Aktor]] = {
    "freigabe": FreigabeAktor,
    "schalter": SchalterAktor,
    "pool_pumpe": PoolPumpeAktor,
    "waermepumpe": WaermepumpeAktor,
    "klima": KlimaAktor,
    "wallbox": WallboxAktor,
}
