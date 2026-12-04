"""Laufzeit des Brains: Takt, Eingaben, Zuteilung, Aktoren.

Version 0.2.0

Changelog:
    0.1.0  2026-12-04  Grundgerüst: Lasten aus den Subentries, Aktoren,
                       30-s-Takt + Listener auf die Quellen, ohne Logik.
    0.2.0  2026-12-04  Verdrahtet: liest alle Eingaben mit Karenz
                       (eingaben.Haltewert), ruft logik.zuteilen(), setzt
                       bei "Brain aktiv" die Freigaben, meldet fehlende
                       Eingänge (Diagnose-Sensor + Reparatur).

AUFGABE
    Verbindet Home Assistant mit der reinen Logik. Entschieden wird hier
    NICHTS – nur gelesen, übergeben, umgesetzt.

MASTER-SCHALTER
    switch.brain_aktiv (Standard: aus). Aus = rechnen und anzeigen, aber die
    Aktoren schreiben nichts. So lässt sich nach dem Umstieg erst ansehen,
    was der Brain entscheiden würde.

ZYKLUS SYNCHRON
    Ein Zyklus läuft als @callback ohne await durch. Dadurch können sich
    zwei Zyklen (Takt + Zustandsänderung) nie überlappen – die Timer im
    Zustand bleiben konsistent. Die Aktoren laufen danach als Tasks.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from .aktor import AKTOREN, Aktor
from .const import (
    CONF_BEZUG,
    CONF_DISENGAGE_DELAY,
    CONF_EINSPEISE_FREI,
    CONF_EINSPEISUNG,
    CONF_ENGAGE_CONFIRM,
    CONF_ENGAGE_DELAY,
    CONF_EV_HEADROOM,
    CONF_EV_LAEDT_AB,
    CONF_GREEDY,
    CONF_KENNUNG,
    CONF_RIDE_THROUGH,
    CONF_SOC,
    CONF_TAGESMAX,
    CONF_TYP,
    CONF_UEBERSCHUSS,
    DOMAIN,
    KARENZ_S,
    QUELLEN_STANDARD,
    REGLER_ERSATZ,
    REGLER_STANDARD,
    SUBENTRY_LAST,
    TAKT_S,
)
from .eingaben import Haltewert, Lesung, schalter, text, zahl
from .lasttypen import LASTTYPEN, LastTyp, entity_ids
from .logik import Ergebnis, Global, LastKonfig, LastWerte, Zustand, zuteilen

_LOGGER = logging.getLogger(__name__)

ISSUE_EINGAENGE = "eingaenge_fehlen"


@dataclass
class Last:
    """Eine Last aus einem Subentry."""

    subentry_id: str
    name: str
    kennung: str
    typ: LastTyp
    daten: dict[str, Any]
    ids: dict[str, str] = field(default_factory=dict)

    def konfig(self) -> LastKonfig:
        d = self.daten
        verz = d.get("abwurf_verzoegerung")
        return LastKonfig(
            kennung=self.kennung,
            nominal_w=float(d.get("nominal_w", 0)),
            modus_an=d.get("modus_an", "Automatik"),
            gierig=bool(d.get("gierig", False)),
            ev_budget=self.typ.ev_budget,
            voraussetzung=d.get("voraussetzung"),
            abwurf_verzoegerung=None if verz is None else float(verz),
            leistungssensor=d.get("leistung"),
            hat_steck_sensor=bool(d.get("steckt")),
            lademerker_speicher=d.get("lademerker_speicher", "PVmitSpeicher"),
        )


class Brain:
    """Laufzeitobjekt, hängt als runtime_data am Config Entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.aktiv = False
        # Device-ID des Hauptgeräts, setzt __init__.py (via_device_id der Lasten)
        self.geraet_id: str | None = None
        self.lasten: list[Last] = []
        for sub_id, sub in entry.subentries.items():
            if sub.subentry_type != SUBENTRY_LAST:
                continue
            typ = LASTTYPEN.get(sub.data.get(CONF_TYP, ""))
            if typ is None:
                # Typ aus einer neueren Version entfernt? Last überspringen,
                # nicht die ganze Integration scheitern lassen.
                _LOGGER.error("Last %s: unbekannter Typ %s",
                              sub.title, sub.data.get(CONF_TYP))
                continue
            kennung = sub.data[CONF_KENNUNG]
            self.lasten.append(Last(sub_id, sub.title, kennung, typ,
                                    dict(sub.data), entity_ids(kennung, typ)))
        self.konfigs = [last.konfig() for last in self.lasten]
        self.aktoren: dict[str, Aktor] = {
            last.kennung: AKTOREN[last.typ.aktor](hass, last)
            for last in self.lasten
        }
        self.zustand = Zustand()
        self.ergebnis: Ergebnis | None = None
        self.stand: str | None = None           # HH:MM:SS des letzten Zyklus
        self.fehlend: list[str] = []            # fehlende Eingänge (nach Karenz)
        self._fehlend_gemeldet: tuple[str, ...] = ()
        self._halte: dict[tuple[str, float, Callable], Haltewert] = {}
        self._listener: list[Callable[[], None]] = []
        self._abmelden: list[CALLBACK_TYPE] = []

    # -- Entities melden sich hier an -----------------------------------------

    @callback
    def async_add_listener(self, cb: Callable[[], None]) -> CALLBACK_TYPE:
        self._listener.append(cb)

        @callback
        def entfernen() -> None:
            self._listener.remove(cb)

        return entfernen

    # -- Start/Stopp ------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        self._abmelden.append(async_track_time_interval(
            self.hass, self._takt, timedelta(seconds=TAKT_S)))
        # Wie im Altsystem: zusätzlich bei Änderung der Messquellen und der
        # Steck-Sensoren rechnen, damit nichts bis zu 30 s wartet.
        d = self.entry.data
        quellen = [d.get(k, QUELLEN_STANDARD[k])
                   for k in (CONF_UEBERSCHUSS, CONF_BEZUG, CONF_EINSPEISUNG)]
        steckt = [last.daten["steckt"] for last in self.lasten
                  if last.daten.get("steckt")]
        self._abmelden.append(async_track_state_change_event(
            self.hass, quellen + steckt, self._zustand_geaendert))
        self._zyklus()

    @callback
    def async_stop(self) -> None:
        while self._abmelden:
            self._abmelden.pop()()

    @callback
    def _takt(self, _jetzt: Any) -> None:
        self._zyklus()

    @callback
    def _zustand_geaendert(self, _event: Any) -> None:
        self._zyklus()

    # -- Lesen ------------------------------------------------------------------

    def _lies(self, entity_id: str | None, jetzt: float,
              umwandeln: Callable = zahl, karenz: float = KARENZ_S) -> Lesung:
        if not entity_id:
            return Lesung(None, False, None)
        schluessel = (entity_id, karenz, umwandeln)
        halte = self._halte.get(schluessel)
        if halte is None:
            halte = self._halte[schluessel] = Haltewert(karenz, umwandeln)
        zustand = self.hass.states.get(entity_id)
        return halte.lesen(zustand.state if zustand else None, jetzt)

    def _global(self, jetzt: float, fehlend: list[str]) -> Global:
        d = self.entry.data

        def quelle(schluessel: str) -> Lesung:
            return self._lies(d.get(schluessel, QUELLEN_STANDARD[schluessel]), jetzt)

        def regler(schluessel: str, umwandeln: Callable = zahl) -> Any:
            lesung = self._lies(d.get(schluessel, REGLER_STANDARD[schluessel]),
                                jetzt, umwandeln)
            if lesung.wert is None:
                # Fehlt ein Regler dauerhaft: Ersatzwert = Helferstand vom
                # 04.12.2026 (const.REGLER_ERSATZ), und melden.
                fehlend.append(f"Regler {schluessel}")
                return REGLER_ERSATZ[schluessel]
            return lesung.wert

        ue, soc, bezug = quelle(CONF_UEBERSCHUSS), quelle(CONF_SOC), quelle(CONF_BEZUG)
        einsp, tmax = quelle(CONF_EINSPEISUNG), quelle(CONF_TAGESMAX)
        jetzt_lokal = dt_util.now()
        return Global(
            ueberschuss=ue.wert,
            soc=soc.wert,
            bezug=bezug.wert,
            einspeisung=einsp.wert,
            tagesmax=tmax.wert,
            ueberschuss_frisch=ue.wert is not None and not ue.ueberbrueckt,
            bezug_frisch=bezug.wert is not None and not bezug.ueberbrueckt,
            engage_delay=regler(CONF_ENGAGE_DELAY),
            disengage_delay=regler(CONF_DISENGAGE_DELAY),
            ev_headroom=regler(CONF_EV_HEADROOM),
            ev_laedt_ab=regler(CONF_EV_LAEDT_AB),
            ride_through=regler(CONF_RIDE_THROUGH),
            engage_confirm=regler(CONF_ENGAGE_CONFIRM),
            einspeise_minsoc_frei=regler(CONF_EINSPEISE_FREI),
            greedy=bool(regler(CONF_GREEDY, schalter)),
            jetzt=jetzt,
            uhrzeit=jetzt_lokal.strftime("%H:%M"),
        )

    def _last_werte(self, last: Last, jetzt: float, fehlend: list[str]) -> LastWerte:
        d = last.daten

        def lies(feld: str, umwandeln: Callable = zahl) -> Lesung:
            lesung = self._lies(d.get(feld), jetzt, umwandeln)
            if d.get(feld) and lesung.wert is None:
                fehlend.append(f"{last.kennung}: {feld}")
            return lesung

        leistung = lies("leistung")
        return LastWerte(
            # Fehlt das Freigabe-Boolean, gilt die Last als nicht laufend.
            frei_ist=bool(lies("freigabe", schalter).wert),
            prio=lies("prio").wert,
            modus=lies("modus", text).wert,
            ein=lies("ein").wert,
            aus=lies("aus").wert,
            minsoc=lies("minsoc").wert,
            leistung=leistung.wert,
            leistung_frisch=leistung.wert is not None and not leistung.ueberbrueckt,
            startzeit=lies("startzeit", text).wert,
            min_tagesmax=lies("min_tagesmax").wert,
            steckt=lies("steckt", schalter).wert,
            lademerker=lies("lademerker", text).wert,
            speicher_offset=lies("speicher_offset").wert,
        )

    # -- Zyklus -----------------------------------------------------------------

    @callback
    def _zyklus(self) -> None:
        jetzt = time.monotonic()
        fehlend: list[str] = []
        g = self._global(jetzt, fehlend)
        werte = {last.kennung: self._last_werte(last, jetzt, fehlend)
                 for last in self.lasten}
        ergebnis = zuteilen(self.konfigs, werte, g, self.zustand)
        fehlend = [f"Quelle {n}" for n in ergebnis.fehlend] + fehlend

        self.ergebnis = ergebnis
        self.stand = dt_util.now().strftime("%H:%M:%S")
        self.fehlend = fehlend
        self._fehlend_melden(fehlend)

        if self.aktiv:
            for last in self.lasten:
                frei = ergebnis.lasten[last.kennung].frei
                if frei != werte[last.kennung].frei_ist:
                    self.hass.async_create_task(
                        self.aktoren[last.kennung].async_umsetzen(frei),
                        f"{DOMAIN} {last.kennung}")

        for cb in list(self._listener):
            cb()

    @callback
    def _fehlend_melden(self, fehlend: list[str]) -> None:
        """Reparatur nur bei Änderung anlegen/löschen, nicht je Zyklus."""
        jetzt = tuple(fehlend)
        if jetzt == self._fehlend_gemeldet:
            return
        self._fehlend_gemeldet = jetzt
        if not fehlend:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_EINGAENGE)
            return
        _LOGGER.warning("Eingänge fehlen: %s", ", ".join(fehlend))
        ir.async_create_issue(
            self.hass, DOMAIN, ISSUE_EINGAENGE,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_EINGAENGE,
            translation_placeholders={"liste": ", ".join(fehlend)},
        )
