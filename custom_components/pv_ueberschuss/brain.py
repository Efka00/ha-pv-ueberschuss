"""Laufzeit des Brains: Takt, Eingaben, Zuteilung, Aktoren.

Version 0.13.1

Changelog:
    0.1.0  2026-12-04  Grundgerüst: Lasten aus den Subentries, Aktoren,
                       30-s-Takt + Listener auf die Quellen, ohne Logik.
    0.2.0  2026-12-04  Verdrahtet: liest alle Eingaben mit Karenz
                       (eingaben.Haltewert), ruft logik.zuteilen(), setzt
                       bei "Brain aktiv" die Freigaben, meldet fehlende
                       Eingänge (Diagnose-Sensor + Reparatur).
    0.3.0  2026-12-04  Phase 2 Entfeuchter: eigener Speicher (Rangliste der
                       Prioritäten, eigene Regler). Startwerte einmalig aus
                       den alten Helfern. Aktoren mit Zugriff auf den Brain,
                       Start/Stopp und Abgleich in jedem Zyklus.
    0.4.0  2026-12-04  Phase 2 Pool und Klimas: Aktordaten im Speicher
                       (Pool-Laufzeit, letzter Pumpenzustand), gemeinsame
                       Klima-Betriebsart, Zusatz-Regler (Boost), Aktoren
                       können einen Zyklus anstoßen. Geräteschutz der
                       Aktoren läuft auch bei "Brain aktiv" aus.
    0.4.1  2026-12-04  Startzeit und Mindest-Tagesmax als feste Werte;
                       alte Helfer-Verweise werden übergangsweise gelesen.
    0.5.0  2026-12-05  Wallbox: eigene Regler je Typ (nur einzelne Werte aus
                       dem Speicher, Rest aus Helfern), Lademerker kommt vom
                       Aktor, Startwert eines Reglers auch aus festem Helfer.
    0.5.1  2026-12-05  Startwert eines Auswahl-Reglers über alt_zuordnung;
                       Typen mit eigenem Modus teilen bei "Automatik" zu.
    0.6.0  2026-12-05  Startwert von Schalter-Reglern aus input_boolean
                       (Vollladen, Master des Ladeplans). MinSOC einer Last
                       kann der Aktor bestimmen (Hausakku-Gate der Wallbox,
                       abgesenkt an sonnigen Spättagen).
    0.7.0  2026-12-10  Tagesbilanz (tagesbilanz.py) gehört zum Brain:
                       Start/Stopp, Speicher unter global_werte["bilanz"].
    0.8.0  2026-12-12  "Eingänge fehlen" erst nach der Anlaufzeit melden:
                       Uhr startet, wenn HA fertig gestartet ist, dann
                       noch KARENZ_S warten (siehe ANLAUF). Entschieden wird
                       weiter sofort in die sichere Richtung.
    0.9.0  2026-12-14  Lernende Einschaltschwelle (siehe LEISTUNG LERNEN):
                       Proben je Zyklus, Schwelle und Reservierung an die
                       Zuteilung, Proben im Speicher (aktordaten).
                       Dynamischer MinSOC: Tagesbilanz -> Global.minsoc_dyn_
                       frei, Hauptschalter global_werte["minsoc_dynamisch"].
    0.10.0 2026-12-15  Hausakku (hausakku.py) als eigenes Gerät: kein Teil der
                       Zuteilung (self.lasten), aber Regler und Aktordaten im
                       Speicher wie eine Last (self.geraete).
    0.11.0 2026-12-16  Grundverbrauch selbst gerechnet (self.grundverbrauch):
                       Hausverbrauch minus alle Lasten (prognose.grund-
                       verbrauch). Die Tagesbilanz lernt daraus ihr Profil.
                       Überschuss und Bezug aus der Akku-Leistung selbst
                       gerechnet, Tagesmax aus der Wettervorhersage
                       (wetter.py) – die alten Quellen nur noch als Rückfall.
                       Globale Regler im Speicher (global_werte["regler"])
                       statt Helfer; Startwert einmal aus dem Helfer.
                       PV-Leistung = Dach + Nebenanlagen (self.pv_leistung),
                       Hausverbrauch selbst gerechnet (self.hausverbrauch).
    0.11.1 2026-12-16  Tagesmax über Neustarts: gemerkter Wetterwert aus dem
                       Speicher (global_werte["wetter"]); bis zur ersten
                       Abfrage kein "Quelle tagesmax" fehlt (Wetter.wartet).
    0.12.0 2026-12-17  Zweite Wallbox vorbereitet: ``wallboxen`` (Vorrang-
                       Reihenfolge), gemeinsame Leitung (leitung_grenze,
                       leitung_freimachen, wallbox.py) und Entladesperre über
                       alle Wallboxen (akku_soll_andere). Mit einer Wallbox
                       ändert sich nichts. Regler greedy_verdraengung entfällt.
                       Geteilt wird nach Ladebedarf bis MaxSOC (LastWerte.
                       bedarf, LeitungsBox.gewicht): wer mehr braucht, mehr.
    0.13.0 2026-12-18  Kosten (kostenrechnung.py): in jedem Zyklus gebucht,
                       nachdem PV-Leistung und Hausverbrauch stehen; Speicher
                       unter global_werte["kosten"].
    0.13.1 2026-12-23  pv_fuer_kosten: PV-Summe, in der eine ausgefallene
                       Nebenanlage als 0 W zählt. WARUM: Die Steckdose am
                       Spielhaus war immer wieder offline, und jedes Mal
                       hielt die ganze Kostenrechnung an (23.12.: 2,7 h ohne
                       Buchung). self.pv_leistung bleibt dann unbekannt, denn
                       daraus lernt die Prognose.

ZWEI WALLBOXEN (seit 0.12.0)
    Jede Wallbox hat ihren Aktor; was sie gemeinsam haben, liegt hier, weil
    nur der Brain alle kennt: die Leitung (wer wie viel Strom darf) und die
    Entladesperre des Hausakkus (gesperrt, sobald eine es verlangt).

AUFGABE
    Verbindet Home Assistant mit der reinen Logik. Entschieden wird hier
    NICHTS – nur gelesen, übergeben, umgesetzt.

MASTER-SCHALTER
    switch.brain_aktiv (Standard: aus). Aus = rechnen und anzeigen, aber die
    Aktoren schreiben nichts. So lässt sich nach dem Umstieg erst ansehen,
    was der Brain entscheiden würde.

SPEICHER (seit 0.3.0)
    Was über Entities eingestellt wird – Prioritäts-Rangliste aller Lasten,
    eigene Regler der Typen mit ``eigene_regler`` – liegt in einem Store
    (.storage/pv_ueberschuss.<entry_id>), geschlüsselt nach Subentry-ID.
    Warum nicht RestoreEntity: Die Rangliste betrifft ALLE Lasten zugleich
    und muss beim ersten Zyklus vollständig sein, unabhängig davon, in
    welcher Reihenfolge die Entities hochkommen.

    Beim ersten Start einer Last (kein Eintrag im Store) übernimmt jeder
    Wert den Stand des Helfers, den der alte Subentry nennt ("prio",
    "ein", ...). So geht beim Umstieg nichts verloren und nichts muss
    abgetippt werden. Fehlt der Helfer, gilt der Standard des Lasttyps,
    bei der Priorität: ans Ende.

ANLAUF (seit 0.8.0)
    Beim HA-Start kommen die Quellen nacheinander hoch (Kostal, Solcast,
    go-e ...). Der Haltewert hat dann noch keinen letzten Wert, jeder
    Eingang galt sofort als fehlend – die Reparatur "Eingänge fehlen" kam
    bei jedem Neustart und verschwand Sekunden später wieder (Fehlalarm,
    Hinweis Martin 10.12.2026).
    Jetzt: Melden (Reparatur + Warnung im Log) erst, wenn HA fertig
    gestartet ist UND danach KARENZ_S vergangen sind. Wird die Integration
    bei laufendem HA neu geladen, zählt die Uhr ab sofort. Was danach noch
    fehlt, fehlt wirklich.
    Die ENTSCHEIDUNG ändert sich dadurch nicht: Ein fehlender Wert geht
    vom ersten Zyklus an in die sichere Richtung (logik.py). Der
    Diagnose-Sensor zeigt weiter den echten Stand.

LEISTUNG LERNEN (seit 0.9.0, lastlernen.py)
    Lasttypen mit ``lernt`` (Pool, Pool-WP, Klima, Entfeuchter) haben
    keinen Regler "Einschalten ab" mehr. Je Zyklus:
    * Probe nehmen, wenn die Last im Modus Automatik vom Brain freigegeben
      ist, die Anlaufzeit des Typs vorbei ist, der Leistungssensor frisch
      ist und keine andere Last mit DEMSELBEN Sensor gerade läuft
      (Ankleide + Bad an einem Shelly). Höchstens eine Probe je 30 s –
      der Brain rechnet auch bei jeder Änderung des Überschusses.
    * Klimas lernen je Betriebsart (Kühlen/Heizen ziehen verschieden).
    * Schwelle = gelernte Leistung + 10 %, bis genug gelernt ist:
      eingetragene Leistung + 10 %. Dieselbe Leistung reserviert die
      Zuteilung beim Einschalten (statt der Nennleistung).
    Proben liegen in aktordaten[<subentry>]["leistung_proben"]; geschrieben
    wird höchstens alle 10 Minuten (und beim Beenden), nicht je Probe.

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
from homeassistant.helpers.storage import Store
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from .aktor import AKTOREN, Aktor, FreigabeAktor
from .const import (
    ALT_KLIMA_BETRIEBSART,
    ERSTE_WALLBOX,
    CONF_AKKU_LEISTUNG,
    CONF_HAUSVERBRAUCH,
    CONF_PV_IST,
    CONF_PV_ZUSATZ,
    CONF_BEZUG,
    CONF_DISENGAGE_DELAY,
    CONF_EINSPEISE_FREI,
    CONF_EINSPEISUNG,
    CONF_ENGAGE_CONFIRM,
    CONF_ENGAGE_DELAY,
    CONF_EV_HEADROOM,
    CONF_EV_LAEDT_AB,
    CONF_KENNUNG,
    CONF_LEITUNG,
    CONF_NETZ_BEZUG,
    CONF_RIDE_THROUGH,
    CONF_SOC,
    CONF_TAGESMAX,
    CONF_TYP,
    CONF_UEBERSCHUSS,
    CONF_WETTER,
    DOMAIN,
    KARENZ_S,
    LEITUNG_STANDARD,
    OPTIONALE_QUELLEN,
    PV_ZUSATZ_STANDARD,
    QUELLEN_STANDARD,
    UEBERSCHUSS_FAKTOR,
    SUBENTRY_LAST,
    TAKT_S,
)
from .eingaben import Haltewert, Lesung, schalter, text, zahl
from .hausakku import Hausakku
from .kostenrechnung import Kostenrechnung
from .lastlernen import PROBE_ABSTAND_S, Lerner, schwelle
from . import wallbox as wb
from .lasttypen import (
    BETRIEBSARTEN,
    HAUPT_REGLER,
    LASTTYPEN,
    REGLER_AUSWAHL,
    REGLER_SCHALTER,
    LastTyp,
    alle_regler,
    entity_ids,
    regler_standard,
)
from .logik import (Ergebnis, Global, LastKonfig, LastWerte, Zustand, bedarf_gewichte,
                    zuteilen)
from .rangliste import einsortieren, normalisieren
from .prognose import grundverbrauch
from .tagesbilanz import Tagesbilanz
from .wetter import Wetter

_LOGGER = logging.getLogger(__name__)

ISSUE_EINGAENGE = "eingaenge_fehlen"

SPEICHER_VERSION = 1
# Schreiben gebündelt: mehrere Änderungen kurz hintereinander = ein Schreiben
SPEICHER_VERZOEGERUNG_S = 5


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
            # Eigener Modus (Entity) -> immer "Automatik"; sonst wie im
            # Subentry (Helfer-Modus, z. B. alte Ladeeinstellung "PV").
            modus_an=("Automatik" if any(r.schluessel == "modus" for r in alle_regler(self.typ))
                      else d.get("modus_an", "Automatik")),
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
        # Hausakku: eigenes Gerät, nicht in der Zuteilung (LastTyp.zuteilung)
        self.hausakku_last: Last | None = None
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
            last = Last(sub_id, sub.title, kennung, typ, dict(sub.data),
                        entity_ids(kennung, typ))
            if typ.zuteilung:
                self.lasten.append(last)
            else:
                self.hausakku_last = last
        # Alles mit Reglern/Aktordaten im Speicher: Lasten + Hausakku
        self.geraete: list[Last] = self.lasten + (
            [self.hausakku_last] if self.hausakku_last else [])
        self.konfigs = [last.konfig() for last in self.lasten]
        self.aktoren: dict[str, Aktor] = {
            last.kennung: self._aktor_waehlen(last) for last in self.lasten}
        # Gespeichert (siehe SPEICHER): Rangliste {subentry_id: Platz} und
        # eigene Regler {subentry_id: {schluessel: wert}}
        self.raenge: dict[str, int] = {}
        self.regler: dict[str, dict[str, Any]] = {}
        # Was Aktoren über Neustarts behalten (Pool-Laufzeit, ...)
        self.aktordaten: dict[str, dict[str, Any]] = {}
        # Werte für mehrere Lasten zugleich (Klima-Betriebsart)
        self.global_werte: dict[str, Any] = {}
        self._store: Store[dict[str, Any]] = Store(
            hass, SPEICHER_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self.zustand = Zustand()
        self.ergebnis: Ergebnis | None = None
        self.stand: str | None = None           # HH:MM:SS des letzten Zyklus
        self.fehlend: list[str] = []            # fehlende Eingänge (nach Karenz)
        self._fehlend_gemeldet: tuple[str, ...] = ()
        # Monotone Sekunden, ab denen gemeldet wird (ANLAUF); None = HA
        # startet noch.
        self._melden_ab: float | None = None
        self._halte: dict[tuple[str, float, Callable], Haltewert] = {}
        self._listener: list[Callable[[], None]] = []
        self._abmelden: list[CALLBACK_TYPE] = []
        # Tagesbilanz: wird der Hausakku heute noch voll? (nur Anzeige)
        self.bilanz = Tagesbilanz(hass, self)
        # Je Zyklus in W (None = Quelle fehlt): PV aller Anlagen,
        # Hausverbrauch und Grundverbrauch (Hausverbrauch ohne Lasten)
        self.pv_leistung: float | None = None
        self.hausverbrauch: float | None = None
        self.grundverbrauch: float | None = None
        # Tagesmax aus der Wettervorhersage (None = Quelle leer)
        wetter = self.quelle_id(CONF_WETTER)
        self.wetter: Wetter | None = Wetter(hass, self, wetter) if wetter else None
        # Eingänge des letzten Zyklus (Sensoren Überschuss, Bezug, Tagesmax)
        self.global_stand: Global | None = None
        self.hausakku: Hausakku | None = (
            Hausakku(hass, self, self.hausakku_last) if self.hausakku_last else None)
        # Leistung lernen (LEISTUNG LERNEN): seit wann frei in Automatik,
        # letzte Probe, Stand für die Sensoren {kennung: (gelernt, schwelle)}
        self._an_seit: dict[str, float] = {}
        self._probe_zuletzt: dict[str, float] = {}
        self.lernstand: dict[str, tuple[float | None, float]] = {}
        self._lern_offen = False
        self._lern_gespeichert = 0.0
        # Stromkosten (seit 1.2.0, kosten.py)
        self.kosten = Kostenrechnung(hass, self)

    def _aktor_waehlen(self, last: Last) -> Aktor:
        """Aktor laut Lasttyp – mit Übergang für umgestellte Typen.

        Ein Typ, der neu selbst schaltet (Entfeuchter ab 0.3.0, Pool und
        Klimas ab 0.4.0), hat in einem alten Subentry noch kein Gerät, aber
        eine Freigabe. Bis das Gerät eingetragen ist, schreibt der Brain wie
        bisher die Freigabe – die alte Hands-Automation schaltet weiter. Das
        fehlende Gerät steht als fehlender Eingang in der Reparatur.
        """
        d = last.daten
        feld = last.typ.geraet_feld
        if feld and not d.get(feld) and d.get("freigabe"):
            return FreigabeAktor(self.hass, self, last)
        return AKTOREN[last.typ.aktor](self.hass, self, last)

    # -- Speicher ---------------------------------------------------------------

    async def async_laden(self) -> None:
        """Store lesen, neue Lasten aus den alten Helfern vorbelegen."""
        gespeichert = await self._store.async_load() or {}
        raenge: dict[str, int | None] = dict(gespeichert.get("raenge", {}))
        regler: dict[str, dict[str, Any]] = {
            k: dict(v) for k, v in gespeichert.get("regler", {}).items()}

        for last in self.geraete:
            sid = last.subentry_id
            if not last.typ.zuteilung:
                # Hausakku: nur Regler, keine Rangliste
                werte = regler.setdefault(sid, {})
                for r in alle_regler(last.typ):
                    if r.schluessel not in werte:
                        werte[r.schluessel] = self._regler_startwert(last, r)
                continue
            if last.typ.lernt:
                # Seit 0.9.0 kein Regler mehr (gelernt), alten Wert entfernen
                regler.get(sid, {}).pop("einschalten_ab", None)
            if raenge.get(sid) is None:
                raenge[sid] = self._helfer_zahl(last.daten.get("prio"))
            if alle_regler(last.typ):
                werte = regler.setdefault(sid, {})
                for r in alle_regler(last.typ):
                    if r.schluessel not in werte:
                        werte[r.schluessel] = self._regler_startwert(last, r)

        # Nur aktuelle Lasten behalten; gelöschte hinterlassen keine Lücke.
        self.raenge = normalisieren(raenge, [last.subentry_id for last in self.lasten])
        self.regler = {last.subentry_id: regler[last.subentry_id]
                       for last in self.geraete if last.subentry_id in regler}
        aktordaten = gespeichert.get("aktordaten", {})
        self.aktordaten = {last.subentry_id: dict(aktordaten[last.subentry_id])
                           for last in self.geraete if last.subentry_id in aktordaten}
        self.global_werte = dict(gespeichert.get("global", {}))
        werte = self.global_werte.setdefault("regler", {})
        for r in HAUPT_REGLER:
            if r.schluessel not in werte:
                werte[r.schluessel] = self._haupt_startwert(r)
        # Seit 1.1.0 kein Regler mehr (gezielte Verdrängung, logik.py)
        werte.pop("greedy_verdraengung", None)
        # Tagesmax vom letzten Lauf (wetter.py, ÜBER NEUSTARTS)
        if self.wetter is not None:
            self.wetter.wiederherstellen(self.global_werte.get("wetter"))
        self.kosten.wiederherstellen(self.global_werte)
        if self.hat_klima and "klima_betriebsart" not in self.global_werte:
            alt = self.hass.states.get(ALT_KLIMA_BETRIEBSART)
            self.global_werte["klima_betriebsart"] = (
                alt.state if alt is not None and alt.state in BETRIEBSARTEN
                else next(iter(BETRIEBSARTEN)))
        if gespeichert != self._daten():
            await self._store.async_save(self._daten())

    def _daten(self) -> dict[str, Any]:
        return {"raenge": self.raenge, "regler": self.regler,
                "aktordaten": self.aktordaten, "global": self.global_werte}

    async def async_sichern(self) -> None:
        """Sofort schreiben – beim Entladen. Ein neu geladener Brain hat
        einen eigenen Store und sähe ein noch ausstehendes verzögertes
        Schreiben sonst nicht."""
        await self._store.async_save(self._daten())

    @callback
    def speichern(self) -> None:
        """Verzögert schreiben (gebündelt)."""
        self._store.async_delay_save(self._daten, SPEICHER_VERZOEGERUNG_S)

    def _helfer_zahl(self, entity_id: str | None) -> int | None:
        if not entity_id:
            return None
        zustand = self.hass.states.get(entity_id)
        wert = zahl(zustand.state if zustand else None)
        return None if wert is None else int(round(wert))

    def _haupt_startwert(self, r: Any) -> Any:
        """Startwert eines globalen Reglers: der Helfer, auf den der
        Hauptentry bisher verwies (Phase 1), sonst der Standard."""
        eid = self.entry.data.get(r.alt_feld) or r.alt_entity
        zustand = self.hass.states.get(eid) if eid else None
        if zustand is not None:
            if r.art == REGLER_SCHALTER:
                if zustand.state in ("on", "off"):
                    return zustand.state == "on"
            else:
                wert = zahl(zustand.state)
                if wert is not None:
                    return min(r.maximum, max(r.minimum, wert))
        return r.standard

    # -- Mehrere Wallboxen (seit 0.12.0) -----------------------------------------

    @property
    def wallboxen(self) -> list[Any]:
        """Wallbox-Aktoren in der Reihenfolge des Vorrangs (Rangliste)."""
        boxen = [(self.raenge.get(last.subentry_id, 99), i, self.aktoren[last.kennung])
                 for i, last in enumerate(self.lasten)
                 if last.typ.aktor == "wallbox" and last.kennung in self.aktoren]
        return [a for _, _, a in sorted(boxen, key=lambda t: (t[0], t[1]))]

    def _leitung_limit(self) -> int:
        """Gemeinsame Leitung in A je Phase (Anlage, Standard 16)."""
        return int(self.entry.data.get(CONF_LEITUNG, LEITUNG_STANDARD))

    def _leitung_boxen(self, aktor: Any, phasen: int | None,
                       wunsch: int) -> list[wb.LeitungsBox]:
        boxen = self.wallboxen
        gew = bedarf_gewichte([a.bedarf_bis_max for a in boxen])
        return [a.leitung_box(phasen, wunsch, g) if a is aktor else a.leitung_box(gewicht=g)
                for a, g in zip(boxen, gew)]

    def leitung_grenze(self, aktor: Any, phasen: int | None, wunsch: int) -> int | None:
        """Höchster Strom für ``aktor`` an der gemeinsamen Leitung, wenn er
        ``wunsch`` A mit ``phasen`` Phasen laden will. None = nur eine
        Wallbox (dann gilt nichts Neues)."""
        if len(self.wallboxen) < 2:
            return None
        return wb.leitung_grenze(self._leitung_limit(),
                                 self._leitung_boxen(aktor, phasen, wunsch),
                                 aktor.last.kennung)

    async def leitung_freimachen(self, aktor: Any, phasen: int | None, wunsch: int) -> None:
        """Bevor ``aktor`` startet oder hochregelt: andere Wallboxen, die
        über ihrem fairen Anteil liegen, SOFORT herunter (nicht erst in
        ihrem nächsten Takt) – so wird die Leitung nie überlastet."""
        boxen = self.wallboxen
        if len(boxen) < 2:
            return
        liste = self._leitung_boxen(aktor, phasen, wunsch)
        anteile = wb.leitung_verteilen(self._leitung_limit(), liste)
        for andere, box in zip(boxen, liste):
            if andere is aktor or box.ist <= anteile[box.kennung]:
                continue
            await andere.leitung_herunter(max(wb.AMPERE_MIN, anteile[box.kennung]))

    def akku_soll_andere(self, aktor: Any) -> list[str | None]:
        """Was die ANDEREN Wallboxen für die Entladesperre verlangen."""
        return [a.akku_soll_eigen() for a in self.wallboxen if a is not aktor]

    def haupt_regler(self, schluessel: str) -> Any:
        return self.global_werte["regler"][schluessel]

    @callback
    def haupt_regler_setzen(self, schluessel: str, wert: Any) -> None:
        self.global_werte["regler"][schluessel] = wert
        self.speichern()
        self._zyklus()

    def quelle_id(self, schluessel: str) -> str | None:
        """Entity einer Quelle des Hauptentry. Fehlt der Schlüssel (Entry
        älter als die Quelle): Standard; "" = bewusst leer."""
        d = self.entry.data
        if schluessel in d:
            return d[schluessel] or None
        return {**QUELLEN_STANDARD, **OPTIONALE_QUELLEN}.get(schluessel) or None

    def _regler_startwert(self, last: Last, r: Any) -> Any:
        alt = last.daten.get(r.alt_feld) if r.alt_feld else None
        alt_entity = r.alt_entity
        if last.typ.aktor == "wallbox" and last.kennung != ERSTE_WALLBOX:
            # Die ev1_*-Helfer gehören zum ersten Auto – eine zweite Wallbox
            # startet mit den Standardwerten (seit 0.12.0)
            alt_entity = None
        zustand = self.hass.states.get(alt or alt_entity) if (alt or alt_entity) else None
        if zustand is not None:
            if r.art == REGLER_AUSWAHL:
                wert = (r.alt_zuordnung or {}).get(zustand.state, zustand.state)
                if wert in r.optionen:
                    return wert
            elif r.art == REGLER_SCHALTER:
                if zustand.state in ("on", "off"):
                    return zustand.state == "on"
            else:
                wert = zahl(zustand.state)
                if wert is not None:
                    return min(r.maximum, max(r.minimum, wert))
        return regler_standard(last.typ, r)

    # -- Einstellen über Entities -------------------------------------------------

    def last_von(self, kennung: str) -> Last:
        return next(last for last in self.geraete if last.kennung == kennung)

    @callback
    def prio_setzen(self, last: Last, wert: float) -> None:
        """Platz in der Rangliste setzen, die anderen rücken nach."""
        self.raenge = einsortieren(self.raenge, last.subentry_id, wert)
        self.speichern()
        self._zyklus()

    @callback
    def regler_setzen(self, last: Last, schluessel: str, wert: Any) -> None:
        alt = self.regler[last.subentry_id].get(schluessel)
        self.regler[last.subentry_id][schluessel] = wert
        self.speichern()
        if schluessel == "modus" and alt != wert and last.kennung in self.aktoren:
            self.aktoren[last.kennung].modus_geaendert(alt, wert)
        if self.hausakku is not None and last is self.hausakku_last:
            self.hausakku.rechnen()
        self._zyklus()

    @callback
    def melden(self) -> None:
        """Entities neu schreiben lassen (z. B. nach einem Hausakku-Takt)."""
        for cb in list(self._listener):
            cb()

    def modus(self, last: Last) -> str | None:
        """Aktueller Modus einer Last mit eigenen Reglern."""
        return self.regler.get(last.subentry_id, {}).get("modus")

    @property
    def hat_klima(self) -> bool:
        return any(last.typ.aktor == "klima" for last in self.lasten)

    @property
    def minsoc_dynamisch(self) -> bool:
        """Hauptschalter "MinSOC dynamisch" (Standard an)."""
        return bool(self.global_werte.get("minsoc_dynamisch", True))

    @property
    def minsoc_dyn_frei(self) -> bool:
        """MinSOC-Gate offen, weil der Akku laut Bilanz trotzdem voll wird."""
        return self.minsoc_dynamisch and self.bilanz.minsoc_frei

    def klima_betriebsart(self) -> str | None:
        return self.global_werte.get("klima_betriebsart")

    @callback
    def global_setzen(self, schluessel: str, wert: Any) -> None:
        self.global_werte[schluessel] = wert
        self.speichern()
        self._zyklus()

    def quelle_wert(self, schluessel: str) -> float | None:
        """Aktueller Wert einer Quelle des Hauptentry (für Aktoren).
        Überschuss, Bezug, Tagesmax: der selbst gerechnete Wert des letzten
        Zyklus (mit Rückfall), nicht mehr der alte Helfer."""
        g = self.global_stand
        if g is not None and schluessel in (CONF_UEBERSCHUSS, CONF_BEZUG, CONF_TAGESMAX):
            return getattr(g, schluessel)
        eid = self.quelle_id(schluessel)
        z = self.hass.states.get(eid) if eid else None
        return zahl(z.state if z else None)

    @callback
    def anstossen_spaeter(self) -> None:
        """Zyklus nach dem laufenden Task (aus einem Aktor heraus)."""
        self.hass.loop.call_soon(self._zyklus)

    @callback
    def anstossen(self) -> None:
        """Sofort einen Zyklus rechnen (Aktor sieht eine wichtige Änderung,
        z. B. Wärmepumpe an -> Pumpe muss nachziehen)."""
        self._zyklus()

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
        # ANLAUF: läuft HA schon, sofort; sonst sobald HA gestartet ist.
        self._melden_ab = None
        self._abmelden.append(async_at_started(self.hass, self._ha_gestartet))
        self._abmelden.append(async_track_time_interval(
            self.hass, self._takt, timedelta(seconds=TAKT_S)))
        # Wie im Altsystem: zusätzlich bei Änderung der Messquellen und der
        # Steck-Sensoren rechnen, damit nichts bis zu 30 s wartet.
        quellen = [eid for k in (CONF_UEBERSCHUSS, CONF_BEZUG, CONF_EINSPEISUNG,
                                 CONF_AKKU_LEISTUNG, CONF_NETZ_BEZUG)
                   if (eid := self.quelle_id(k))]
        steckt = [last.daten["steckt"] for last in self.lasten
                  if last.daten.get("steckt")]
        self._abmelden.append(async_track_state_change_event(
            self.hass, quellen + steckt, self._zustand_geaendert))
        for aktor in self.aktoren.values():
            aktor.async_start()
        self.bilanz.async_start()
        if self.hausakku is not None:
            self.hausakku.async_start()
        if self.wetter is not None:
            self.wetter.async_start()
        self.kosten.async_start()
        self._zyklus()

    @callback
    def _ha_gestartet(self, _hass: HomeAssistant) -> None:
        self._melden_ab = time.monotonic() + KARENZ_S

    @callback
    def async_stop(self) -> None:
        if self._lern_offen:
            self._lern_offen = False
            self.speichern()
        while self._abmelden:
            self._abmelden.pop()()
        # Aktoren lassen ihr Gerät, wie es ist (entschieden 04.12.2026):
        # Ein Neustart soll nicht jedes Mal einen Aus/Ein-Zyklus erzeugen.
        for aktor in self.aktoren.values():
            aktor.async_stop()
        self.bilanz.async_stop()
        if self.hausakku is not None:
            self.hausakku.async_stop()
        if self.wetter is not None:
            self.wetter.async_stop()
        self.kosten.async_stop()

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
        def quelle(schluessel: str) -> Lesung:
            return self._lies(self.quelle_id(schluessel), jetzt)

        def regler(schluessel: str) -> Any:
            return self.haupt_regler(schluessel)

        soc, einsp = quelle(CONF_SOC), quelle(CONF_EINSPEISUNG)
        ue, bezug = self._ueberschuss_bezug(einsp, quelle)
        tmax = self._tagesmax(quelle)
        jetzt_lokal = dt_util.now()
        return Global(
            ueberschuss=ue.wert,
            soc=soc.wert,
            bezug=bezug.wert,
            einspeisung=einsp.wert,
            tagesmax=tmax,
            ueberschuss_frisch=ue.wert is not None and not ue.ueberbrueckt,
            bezug_frisch=bezug.wert is not None and not bezug.ueberbrueckt,
            engage_delay=regler(CONF_ENGAGE_DELAY),
            disengage_delay=regler(CONF_DISENGAGE_DELAY),
            ev_headroom=regler(CONF_EV_HEADROOM),
            ev_laedt_ab=regler(CONF_EV_LAEDT_AB),
            ride_through=regler(CONF_RIDE_THROUGH),
            engage_confirm=regler(CONF_ENGAGE_CONFIRM),
            einspeise_minsoc_frei=regler(CONF_EINSPEISE_FREI),
            minsoc_dyn_frei=self.minsoc_dyn_frei,
            jetzt=jetzt,
            uhrzeit=jetzt_lokal.strftime("%H:%M"),
        )

    def _ueberschuss_bezug(self, einsp: Lesung,
                           quelle: Callable[[str], Lesung]) -> tuple[Lesung, Lesung]:
        """Überschuss und Bezug aus Akku-Leistung (negativ = laden),
        Einspeisung und Netzbezug am Zähler – wie die alten Helfer
        sensor.pv_reserve_total und sensor.plenticore_bezug. Fehlt ein
        Baustein (nach Karenz), gilt die alte Quelle als Rückfall.
        Überbrückt ist das Ergebnis, sobald ein Baustein überbrückt ist."""
        akku = quelle(CONF_AKKU_LEISTUNG)
        netz = quelle(CONF_NETZ_BEZUG)
        if akku.wert is not None and einsp.wert is not None:
            ladung = max(-akku.wert, 0.0)
            ue = Lesung(round((max(einsp.wert, 0.0) + ladung) * UEBERSCHUSS_FAKTOR, 1),
                        akku.ueberbrueckt or einsp.ueberbrueckt, None)
        else:
            ue = quelle(CONF_UEBERSCHUSS)
        if akku.wert is not None and netz.wert is not None:
            entladung = max(akku.wert, 0.0)
            bezug = Lesung(round(max(netz.wert, 0.0) + entladung, 1),
                           akku.ueberbrueckt or netz.ueberbrueckt, None)
        else:
            bezug = quelle(CONF_BEZUG)
        return ue, bezug

    def _tagesmax(self, quelle: Callable[[str], Lesung]) -> float | None:
        """Wettervorhersage, sonst die alte Quelle (Helfer der Automation)."""
        if self.wetter is not None and self.wetter.wert is not None:
            return self.wetter.wert
        return quelle(CONF_TAGESMAX).wert

    def _last_werte(self, last: Last, jetzt: float, fehlend: list[str]) -> LastWerte:
        d = last.daten

        def lies(feld: str, umwandeln: Callable = zahl) -> Lesung:
            lesung = self._lies(d.get(feld), jetzt, umwandeln)
            if d.get(feld) and lesung.wert is None:
                fehlend.append(f"{last.kennung}: {feld}")
            return lesung

        def fest(feld: str, umwandeln: Callable) -> Any:
            """Fester Wert aus dem Subentry. Übergang: steht dort noch eine
            Helfer-ID (vor 0.4.1), deren Zustand lesen."""
            wert = d.get(feld)
            if isinstance(wert, str) and "." in wert and ":" not in wert:
                return lies(feld, umwandeln).wert
            return umwandeln(wert) if wert not in (None, "") else None

        leistung = lies("leistung")
        aktor = self.aktoren[last.kennung]
        if aktor.frei_ist is not None:
            # Selbst schaltende Last: die Freigabe hält der Aktor.
            frei_ist = aktor.frei_ist
        else:
            # Fehlt das Freigabe-Boolean, gilt die Last als nicht laufend.
            frei_ist = bool(lies("freigabe", schalter).wert)
        feld = last.typ.geraet_feld
        if feld and not d.get(feld):
            fehlend.append(f"{last.kennung}: {feld}")
        # Je Wert: eigener Regler (Speicher) oder Helfer aus dem Subentry.
        # Die Wallbox hat z. B. nur die Schwellen als eigene Regler.
        r = self.regler.get(last.subentry_id, {})

        def wert(regler: str, helfer: str, umwandeln: Callable = zahl) -> Any:
            if regler in r:
                return r[regler]
            return lies(helfer, umwandeln).wert

        modus = wert("modus", "modus", text)
        ein, aus = wert("einschalten_ab", "ein"), wert("abwerfen_ab", "aus")
        reserve_w = None
        if last.typ.lernt:
            ein, reserve_w = self._lernen(last, frei_ist, modus, leistung, jetzt)
        # Wirksames MinSOC vom Aktor (Wallbox: Gate abgesenkt an sonnigen
        # Spättagen), sonst Regler bzw. Helfer.
        minsoc = getattr(aktor, "minsoc_wirksam", None)
        if minsoc is None:
            minsoc = wert("minsoc", "minsoc")
        # Lademerker (Spätschicht-Offset im EV-Budget): hält der Wallbox-Aktor
        lademerker = getattr(aktor, "lademerker", None)
        if lademerker is None:
            lademerker = lies("lademerker", text).wert
        return LastWerte(
            frei_ist=frei_ist,
            prio=self.raenge[last.subentry_id],
            modus=modus,
            ein=ein,
            aus=aus,
            minsoc=minsoc,
            leistung=leistung.wert,
            leistung_frisch=leistung.wert is not None and not leistung.ueberbrueckt,
            startzeit=fest("startzeit", text),
            min_tagesmax=fest("min_tagesmax", zahl),
            steckt=lies("steckt", schalter).wert,
            lademerker=lademerker,
            speicher_offset=wert("speicher_offset", "speicher_offset"),
            reserve_w=reserve_w,
            bedarf=getattr(aktor, "bedarf_bis_max", None),
        )

    # -- Leistung lernen (LEISTUNG LERNEN) --------------------------------------

    def _lern_schluessel(self, last: Last) -> str:
        """Klimas je Betriebsart, alle anderen ein Wert."""
        if last.typ.aktor != "klima":
            return "betrieb"
        if last.daten.get("nur_kuehlen"):
            return "cool"
        return BETRIEBSARTEN.get(self.klima_betriebsart() or "", "cool")

    def _sensor_geteilt_laeuft(self, last: Last) -> bool:
        """Läuft eine ANDERE Last mit demselben Leistungssensor?"""
        sensor = last.daten.get("leistung")
        return any(
            andere is not last and andere.daten.get("leistung") == sensor
            and bool(self.aktoren[andere.kennung].frei_ist)
            for andere in self.lasten)

    def _lernen(self, last: Last, frei_ist: bool, modus: str | None,
                leistung: Lesung, jetzt: float) -> tuple[float, float]:
        """(Einschalten ab, Reservierung in W) einer lernenden Last; nimmt
        dabei eine Probe, wenn alle Bedingungen erfüllt sind."""
        k = last.kennung
        nominal = float(last.daten.get("nominal_w") or 0)
        proben = self.aktordaten.setdefault(last.subentry_id, {}).setdefault(
            "leistung_proben", {})
        lerner = Lerner(proben)
        schluessel = self._lern_schluessel(last)
        if frei_ist and modus == "Automatik":
            seit = self._an_seit.setdefault(k, jetzt)
            if (last.daten.get("leistung") and leistung.wert is not None
                    and not leistung.ueberbrueckt
                    and jetzt - seit >= last.typ.anlauf_s
                    and jetzt - self._probe_zuletzt.get(k, -1e12) >= PROBE_ABSTAND_S
                    and not self._sensor_geteilt_laeuft(last)):
                self._probe_zuletzt[k] = jetzt
                bezug = lerner.gelernt(schluessel) or nominal
                if lerner.probe(schluessel, leistung.wert, bezug):
                    self._lern_offen = True
        else:
            self._an_seit.pop(k, None)
        gelernt = lerner.gelernt(schluessel)
        leistung_w = gelernt if gelernt is not None else nominal
        ein = schwelle(leistung_w)
        self.lernstand[k] = (gelernt, ein)
        return ein, leistung_w

    # -- Zyklus -----------------------------------------------------------------

    @callback
    def _zyklus(self) -> None:
        jetzt = time.monotonic()
        fehlend: list[str] = []
        g = self._global(jetzt, fehlend)
        self.global_stand = g
        werte = {last.kennung: self._last_werte(last, jetzt, fehlend)
                 for last in self.lasten}
        ergebnis = zuteilen(self.konfigs, werte, g, self.zustand)
        quellen_fehlend = ergebnis.fehlend
        if self.wetter is not None and self.wetter.wartet:
            # Erste Wetterabfrage steht noch aus: noch kein fehlender
            # Eingang (wetter.py, ÜBER NEUSTARTS)
            quellen_fehlend = [n for n in quellen_fehlend if n != "tagesmax"]
        fehlend = [f"Quelle {n}" for n in quellen_fehlend] + fehlend

        self.ergebnis = ergebnis
        self.pv_leistung, self.hausverbrauch = self._pv_und_haus(g, jetzt)
        self.grundverbrauch = self._grundverbrauch(werte)
        self.kosten.takt(jetzt, g, werte)
        # Gelernte Proben gebündelt speichern (höchstens alle 10 min)
        if self._lern_offen and jetzt - self._lern_gespeichert >= 600:
            self._lern_offen = False
            self._lern_gespeichert = jetzt
            self.speichern()
        self.stand = dt_util.now().strftime("%H:%M:%S")
        self.fehlend = fehlend
        self._fehlend_melden(fehlend)

        if self.aktiv:
            for last in self.lasten:
                frei = ergebnis.lasten[last.kennung].frei
                aktor = self.aktoren[last.kennung]
                # Der Schalter-Aktor gleicht in JEDEM Zyklus ab: Eine
                # Mindestpause kann das Umsetzen verzögern, dann muss er
                # es später nachholen.
                if aktor.immer_abgleichen or frei != werte[last.kennung].frei_ist:
                    self.hass.async_create_task(
                        aktor.async_umsetzen(frei), f"{DOMAIN} {last.kennung}")
        else:
            # Geräteschutz (Zwangslauf der Pumpe, Trockenlauf der WP) gilt
            # immer – er hing früher nicht am Brain.
            for last in self.lasten:
                self.hass.async_create_task(
                    self.aktoren[last.kennung].async_schuetzen(),
                    f"{DOMAIN} {last.kennung} Schutz")

        for cb in list(self._listener):
            cb()

    def pv_quellen(self) -> list[str]:
        """Alle PV-Leistungssensoren: Dach (Wechselrichter) + Nebenanlagen."""
        zusatz = self.entry.data.get(CONF_PV_ZUSATZ, PV_ZUSATZ_STANDARD) or []
        if isinstance(zusatz, str):
            zusatz = [zusatz]
        dach = self.quelle_id(CONF_PV_IST)
        return [e for e in (dach, *zusatz) if e]

    def _pv_und_haus(self, g: Global, jetzt: float) -> tuple[float | None, float | None]:
        """PV-Leistung aller Anlagen und Hausverbrauch in W.

        PV: Summe, jede Quelle nie negativ (nachts zeigt der Wechselrichter
        ein paar W Eigenverbrauch). Fehlt EINE Quelle (nach Karenz), ist die
        Summe unbekannt – eine zu kleine Summe würde die Kalibrierung der
        Prognose verfälschen, eine Lücke lernt sie einfach nicht.

        Haus = PV + Netzbezug − Einspeisung + Akku-Leistung (negativ =
        laden), wie das alte Template sensor.haus_eigenbedarf, aber mit den
        Nebenanlagen. Fehlt ein Baustein: Rückfall-Sensor (Feld Hausverbrauch)."""
        quellen = self.pv_quellen()
        teile = [self._lies(eid, jetzt).wert for eid in quellen]
        pv = (round(sum(max(t, 0.0) for t in teile), 1)
              if quellen and all(t is not None for t in teile) else None)
        netz = self._lies(self.quelle_id(CONF_NETZ_BEZUG), jetzt).wert
        akku = self._lies(self.quelle_id(CONF_AKKU_LEISTUNG), jetzt).wert
        if None not in (pv, netz, akku, g.einspeisung):
            haus = round(max(pv + max(netz, 0.0) - max(g.einspeisung, 0.0) + akku, 0.0), 1)
        else:
            haus = self._lies(self.quelle_id(CONF_HAUSVERBRAUCH), jetzt).wert
        return pv, haus

    def pv_fuer_kosten(self, jetzt: float) -> tuple[float | None, list[str]]:
        """PV-Leistung in W für die Kosten und die ausgefallenen Nebenanlagen.

        Anders als self.pv_leistung (siehe _pv_und_haus) zählt eine Neben-
        anlage, die nach der Karenz fehlt, als 0 W. WARUM: Nachts stimmt das
        genau, tagsüber fehlt nur ihr kleiner Anteil. Gar nicht zu buchen
        ließe dagegen den ganzen Netzbezug weg. Fehlt die erste Quelle (das
        Dach), bleibt die Summe unbekannt: Das wäre der größte Teil."""
        quellen = self.pv_quellen()
        teile = {eid: self._lies(eid, jetzt).wert for eid in quellen}
        if not quellen or teile[quellen[0]] is None:
            return None, []
        fehlt = [eid for eid, w in teile.items() if w is None]
        return round(sum(max(w or 0.0, 0.0) for w in teile.values()), 1), fehlt

    def _grundverbrauch(self, werte: dict[str, LastWerte]) -> float | None:
        """Hausverbrauch minus alle Lasten mit Leistungssensor (prognose.py)."""
        return grundverbrauch(self.hausverbrauch, [
            (last.daten["leistung"], werte[last.kennung].leistung)
            for last in self.lasten if last.daten.get("leistung")])

    @callback
    def _fehlend_melden(self, fehlend: list[str]) -> None:
        """Reparatur nur bei Änderung anlegen/löschen, nicht je Zyklus.

        In der Anlaufzeit (ANLAUF) gar nicht: Der erste Zyklus danach
        vergleicht mit dem letzten GEMELDETEN Stand und meldet, was dann
        noch fehlt."""
        if self._melden_ab is None or time.monotonic() < self._melden_ab:
            return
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
