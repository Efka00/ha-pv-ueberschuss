"""Hausakku in Home Assistant: Nachladung, Vollladung, Entladesperre.

Version 0.2.0

Changelog:
    0.2.0  2026-12-16  Ladestart auch tagsüber: SOC zum Fensterbeginn wird
                       aus gelerntem Verbrauch und PV vorhergesagt (eigener
                       Sensor), daraus die Startzeit. Läuft/lief das Laden in
                       diesem Fenster, steht dort die ECHTE Startzeit und
                       wandert nicht mehr mit dem steigenden SOC. Lade-Status
                       sagt außerhalb des Fensters "Kein Laden nötig", wenn
                       die Prognose über der unteren Bandgrenze liegt.
    0.1.0  2026-12-15  Ersatz der Automationen "Speicher Netzladung (00-05 Uhr)"
                       und "Speicher Watchdog Batteriemodus" samt Template-
                       Helfern. Entscheidungen in speicher.py (rein, getestet),
                       hier nur Lesen, Schreiben, Zeitsteuerung, Merken.

TAKT (alle 60 s, wie die Automation)
    Ziel rechnen (speicher.ziel_soc mit Stunden aus der Tagesbilanz), Band,
    Startzeit, dann speicher.entscheiden: starten, neu senden (der Kostal
    fällt nach 180 s zurück) oder einmal stoppen. Zusätzlich ein Takt genau
    zum Fensterende (05:00), damit der Stopp nicht bis zu 60 s zu spät kommt.

WELCHER TAG
    Vor dem Fensterende gehört das Ladeende zu HEUTE, danach zu MORGEN
    (Vorschau auf die nächste Nacht) – wie die alte Umschaltung um 05:00.

SCHUTZ
    * Brain aktiv aus -> nicht laden (ein laufendes Laden wird gestoppt).
    * Externer Batteriemodus fehlt -> nicht laden; länger als 10 min ->
      Reparatur-Meldung (ersetzt den Watchdog).
    * Läuft die alte Automation noch (an), lädt die Integration nicht –
      zwei Schreiber auf demselben Register wären gefährlich.

ENTLADESPERRE
    Kostal "min home consumption" gehört dem Hausakku. Die Wallbox ent-
    scheidet nach ihrer Regel (wallbox.akku_soll), geschrieben wird hier.

LADESTART (seit 0.2.0)
    * Laden läuft oder lief in diesem Fenster: die echte Startzeit.
    * Vor dem Fenster: aus der SOC-Prognose zum Fensterbeginn
      (speicher.soc_prognose). Ohne gelerntes Profil: aus dem SOC von jetzt.
    * Im Fenster: aus dem echten SOC (wie bisher).
    Leer = kein Laden nötig. Die Prognose ist nur Anzeige – die Entscheidung
    fällt im Fenster mit dem echten SOC.

SPEICHER (aktordaten des Subentry)
    laedt, nacht {datum, start, start_soc, ziel_soc, kwh}, letzte_voll (Datum).
"""

from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_call_later,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from . import speicher as sp
from .const import (
    AKKU_KAPAZITAET_STANDARD,
    CONF_AKKU_KAPAZITAET,
    CONF_SOC,
    DOMAIN,
    QUELLEN_STANDARD,
)
from .eingaben import text, zahl

if TYPE_CHECKING:
    from .brain import Brain, Last

_LOGGER = logging.getLogger(__name__)

TAKT = timedelta(seconds=60)
MODUS_KARENZ = timedelta(minutes=10)
BERICHT_NACH = timedelta(minutes=15)     # Kostal-Tageszähler hinkt ~5 min nach
VOLL_AB = 99.5                            # ab hier zählt der Akku als voll
ALT_AUTOMATION = "automation.speicher_netzladung_00_05_uhr"
START_VERZOEGERUNG_S = 30
ERSTER_TAKT_S = 5


def _uhrzeit(wert: Any, standard: str) -> dtime:
    teile = [int(x) for x in str(wert or standard).split(":")[:3]]
    while len(teile) < 3:
        teile.append(0)
    return dtime(*teile)


class Hausakku:
    """Gehört zum Brain; höchstens einer je Anlage."""

    def __init__(self, hass: HomeAssistant, brain: Brain, last: Last) -> None:
        self.hass = hass
        self.brain = brain
        self.last = last
        self._abmelden: list[CALLBACK_TYPE] = []
        self._modus_weg_seit: datetime | None = None
        # Stand für die Sensoren
        self.ziel: sp.Ziel | None = None
        self.unten: float | None = None
        self.oben: float | None = None
        self.start: datetime | None = None
        self.soc_prognose: float | None = None    # SOC zum Fensterbeginn
        self.status: str | None = None
        self.faellig = False

    # -- Zugriff ------------------------------------------------------------------------

    @property
    def _daten(self) -> dict[str, Any]:
        return self.brain.aktordaten.setdefault(self.last.subentry_id, {})

    def _regler(self, schluessel: str) -> Any:
        return self.brain.regler.get(self.last.subentry_id, {}).get(schluessel)

    def _zahl(self, schluessel: str, standard: float) -> float:
        wert = self._regler(schluessel)
        return float(wert) if wert is not None else standard

    def _wert(self, feld: str, umwandeln: Any = zahl) -> Any:
        eid = self.last.daten.get(feld)
        z = self.hass.states.get(eid) if eid else None
        return umwandeln(z.state if z else None)

    def _zeit(self, feld: str, standard: str) -> dtime:
        return _uhrzeit(self.last.daten.get(feld), standard)

    @property
    def kapazitaet(self) -> float:
        wert = self.brain.entry.data.get(CONF_AKKU_KAPAZITAET)
        return float(wert) if wert else AKKU_KAPAZITAET_STANDARD

    @property
    def laedt(self) -> bool:
        return bool(self._daten.get("laedt"))

    @property
    def nacht(self) -> dict[str, Any]:
        return self._daten.get("nacht") or {}

    @property
    def letzte_voll(self) -> date | None:
        wert = self._daten.get("letzte_voll")
        return date.fromisoformat(wert) if wert else None

    # -- Zeiten ---------------------------------------------------------------------

    def _fenster(self, jetzt: datetime) -> tuple[datetime, datetime, datetime]:
        """(Beginn, Ladeende, Ende) des Fensters, zu dem das NÄCHSTE Laden
        gehört: vor dem Fensterende heute, danach morgen."""
        ende_t = self._zeit("nachtladung_ende", "05:00:00")
        tag = jetzt.date()
        if jetzt.timetz().replace(tzinfo=None) >= ende_t:
            tag += timedelta(days=1)
        basis = dt_util.start_of_local_day(tag)

        def um(t: dtime) -> datetime:
            return basis + timedelta(hours=t.hour, minutes=t.minute, seconds=t.second)

        return (um(self._zeit("nachtladung_beginn", "00:05:00")),
                um(self._zeit("ladeende", "04:30:00")), um(ende_t))

    # -- Rechnen ----------------------------------------------------------------------

    @callback
    def rechnen(self, jetzt: datetime | None = None) -> None:
        """Ziel, Band, Startzeit und Vollladung neu bestimmen."""
        jetzt = jetzt or dt_util.now()
        beginn, ladeende, ende = self._fenster(jetzt)
        pv, verbrauch = self.brain.bilanz.stunden(ladeende.date())
        reserve = self._wert("min_soc_wr")
        max_soc = self._zahl("max_soc", 90)
        self.ziel = sp.ziel_soc(
            pv, verbrauch, ladeende.hour + ladeende.minute / 60, self.kapazitaet,
            reserve if reserve is not None else 10.0, max_soc,
            self._zahl("sicherheitsfaktor", 1.15))
        self.faellig = sp.vollladung_faellig(
            self.letzte_voll, ladeende.date(), self._zahl("vollladung_tage", 14),
            bool(self._regler("vollladung")))
        self.unten, self.oben = sp.band(self.ziel.soc, self._zahl("hysterese", 5),
                                        max_soc, self.faellig)
        soc = self.brain.quelle_wert("soc")
        # Vor dem Fenster: SOC zum Fensterbeginn vorhersagen, sonst hätte der
        # Ladestart tagsüber (Akku über der Bandgrenze) keinen Wert.
        self.soc_prognose = None
        basis = soc
        if soc is not None and jetzt < beginn:
            scheiben = self._scheiben(jetzt, beginn)
            if scheiben is not None:
                self.soc_prognose = sp.soc_prognose(
                    soc, scheiben, self.kapazitaet,
                    reserve if reserve is not None else 10.0)
                basis = self.soc_prognose
        gestartet = self._gestartet(beginn, ende)
        if gestartet is not None:
            # Echte Startzeit: rechnete man sie weiter aus dem steigenden
            # SOC, wanderte sie alle paar Minuten nach hinten (15./16.12.).
            self.start = gestartet
        else:
            self.start = (None if basis is None or basis >= self.unten else
                          sp.startzeit(basis, self.oben, self.kapazitaet,
                                       self._zahl("ladeleistung", 2500), ladeende, beginn))

    def _scheiben(self, von: datetime, bis: datetime) -> list[tuple[float, float]] | None:
        """(PV, Verbrauch) in kWh je angebrochener Stunde von ``von`` bis
        ``bis``. None = Verbrauchsprofil noch nicht gelernt. Fehlt die PV
        eines Tages, zählt sie 0 (vorsichtig: Start eher früher)."""
        tage: dict[date, tuple[Any, Any]] = {}
        aus: list[tuple[float, float]] = []
        t = von
        while t < bis:
            naechste = min(t.replace(minute=0, second=0, microsecond=0)
                           + timedelta(hours=1), bis)
            anteil = (naechste - t).total_seconds() / 3600
            if t.date() not in tage:
                tage[t.date()] = self.brain.bilanz.stunden(t.date())
            pv, verbrauch = tage[t.date()]
            if verbrauch is None:
                return None
            aus.append(((pv or {}).get(t.hour, 0.0) * anteil, verbrauch[t.hour] * anteil))
            t = naechste
        return aus

    def _gestartet(self, beginn: datetime, ende: datetime) -> datetime | None:
        """Startzeit des Ladens in DIESEM Fenster, sonst None."""
        wert = self.nacht.get("start")
        t = dt_util.parse_datetime(wert) if wert else None
        return t if t is not None and beginn <= t < ende else None

    # -- Takt -----------------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        self._abmelden.append(async_track_time_interval(self.hass, self._takt, TAKT))
        t = self._zeit("nachtladung_ende", "05:00:00")
        self._abmelden.append(async_track_time_change(
            self.hass, self._takt, hour=t.hour, minute=t.minute, second=t.second))
        if "letzte_voll" not in self._daten:
            self._abmelden.append(async_call_later(
                self.hass, START_VERZOEGERUNG_S, self._letzte_voll_laden))
        # Erster Takt bald nach dem Start (Status, ein laufendes Laden weiter
        # senden), nicht erst nach 60 s
        self._abmelden.append(async_call_later(self.hass, ERSTER_TAKT_S, self._takt))
        self.rechnen()

    @callback
    def async_stop(self) -> None:
        while self._abmelden:
            self._abmelden.pop()()

    async def _takt(self, _jetzt: Any = None) -> None:
        jetzt = dt_util.now()
        soc = self.brain.quelle_wert("soc")
        self._voll_merken(soc, jetzt)        # vor dem Rechnen: Vollladung erledigt?
        self.rechnen(jetzt)
        modus_ok = self._modus_pruefen(jetzt)
        beginn, _ladeende, ende = self._fenster(jetzt)
        im_fenster = beginn <= jetzt < ende
        alt_laeuft = self._alt_laeuft()
        aktiv = bool(self._regler("netzladung")) and self.brain.aktiv and not alt_laeuft
        startzeit_da = self.start is not None and jetzt >= self.start
        assert self.unten is not None and self.oben is not None
        was = sp.entscheiden(aktiv=aktiv, im_fenster=im_fenster, modus_ok=modus_ok,
                             laedt=self.laedt, soc=soc, unten=self.unten, oben=self.oben,
                             startzeit_erreicht=startzeit_da)
        if was == sp.LADEN:
            _LOGGER.info("Hausakku: Netzladung startet bei %.0f %%, bis %.0f %%%s",
                         soc, self.oben, " (Vollladung)" if self.faellig else "")
            self._daten["laedt"] = True
            # Bericht der Nacht: Start-SOC nur beim ERSTEN Start dieser Nacht
            if self.nacht.get("datum") != jetzt.date().isoformat():
                self._daten["nacht"] = {"datum": jetzt.date().isoformat(),
                                        "start": jetzt.isoformat(), "start_soc": soc,
                                        "ziel_soc": self.oben, "kwh": None}
                self.start = jetzt
            else:
                self._daten["nacht"]["ziel_soc"] = self.oben
            self.brain.speichern()
            await self._schreiben(sp.woerter(self._zahl("ladeleistung", 2500)))
        elif was == sp.WEITER:
            await self._schreiben(sp.woerter(self._zahl("ladeleistung", 2500)))
        elif was == sp.STOPP:
            _LOGGER.info("Hausakku: Netzladung endet bei %s %%", soc)
            self._daten["laedt"] = False
            self.brain.speichern()
            # Bei verlorenem externem Modus nimmt der Kostal ohnehin nichts an
            if modus_ok:
                await self._schreiben(sp.STOPP_WOERTER)
        self._bericht(jetzt, ende)
        self.status = self._status(aktiv, alt_laeuft, modus_ok, im_fenster, soc, jetzt)
        self.brain.melden()

    async def _schreiben(self, woerter: list[int]) -> None:
        d = self.last.daten
        try:
            await self.hass.services.async_call(
                "modbus", "write_register",
                {"hub": d.get("hub", "kostal_wr"), "slave": int(d.get("slave", 71)),
                 "address": int(d.get("register", 1034)), "value": woerter},
                blocking=True)
        except Exception as err:  # noqa: BLE001 – Modbus weg: nächster Takt
            _LOGGER.warning("Hausakku: Modbus-Schreiben fehlgeschlagen: %s", err)

    # -- Schutz, Bericht, Vollladung ---------------------------------------------

    def _alt_laeuft(self) -> bool:
        z = self.hass.states.get(ALT_AUTOMATION)
        return z is not None and z.state == "on"

    def _modus_pruefen(self, jetzt: datetime) -> bool:
        """Externer Batteriemodus da? Länger als 10 min weg -> Reparatur."""
        modus = self._wert("modus_sensor", text)
        ok = modus == str(self.last.daten.get("modus_extern", "2"))
        issue = f"hausakku_modus_{self.last.kennung}"
        if ok:
            self._modus_weg_seit = None
            ir.async_delete_issue(self.hass, DOMAIN, issue)
        else:
            self._modus_weg_seit = self._modus_weg_seit or jetzt
            if jetzt - self._modus_weg_seit >= MODUS_KARENZ:
                ir.async_create_issue(
                    self.hass, DOMAIN, issue, is_fixable=False,
                    severity=ir.IssueSeverity.WARNING, translation_key="hausakku_modus",
                    translation_placeholders={"modus": str(modus),
                                              "erwartet": str(self.last.daten.get(
                                                  "modus_extern", "2"))})
        return ok

    def _voll_merken(self, soc: float | None, jetzt: datetime) -> None:
        if soc is not None and soc >= VOLL_AB:
            heute = jetzt.date().isoformat()
            if self._daten.get("letzte_voll") != heute:
                self._daten["letzte_voll"] = heute
                self.brain.speichern()

    def _bericht(self, jetzt: datetime, ende: datetime) -> None:
        """kWh der letzten Nacht aus dem Kostal-Tageszähler, 15 min nach
        Fensterende (der Zähler aktualisiert etwa alle 5 min)."""
        nacht = self._daten.get("nacht")
        if not nacht or nacht.get("kwh") is not None or self.laedt:
            return
        heutiges_ende = ende - timedelta(days=1) if ende.date() > jetzt.date() else ende
        if jetzt < heutiges_ende + BERICHT_NACH:
            return
        kwh = self._wert("netzladung_zaehler")
        nacht["kwh"] = round(kwh, 2) if kwh is not None else 0.0
        self.brain.speichern()

    async def _letzte_voll_laden(self, _jetzt: Any = None) -> None:
        """Startwert: letzter Tag mit vollem Akku aus der Statistik (30 Tage).
        Ohne Recorder: heute – lieber zwei Wochen warten als sofort voll."""
        datum = dt_util.now().date()
        try:
            from homeassistant.components.recorder import get_instance, statistics

            eid = self.brain.entry.data.get(CONF_SOC, QUELLEN_STANDARD[CONF_SOC])
            start = dt_util.start_of_local_day() - timedelta(days=30)
            stat = await get_instance(self.hass).async_add_executor_job(
                lambda: statistics.statistics_during_period(
                    self.hass, start, dt_util.now(), {eid}, period="day", units=None,
                    types={"max"}))
            tage = [dt_util.as_local(dt_util.utc_from_timestamp(r["start"])).date()
                    for r in stat.get(eid, []) if (r.get("max") or 0) >= VOLL_AB]
            if tage:
                datum = max(tage)
        except Exception as err:  # noqa: BLE001 – Recorder fehlt
            _LOGGER.debug("Hausakku: letzte Vollladung nicht lesbar: %s", err)
        self._daten.setdefault("letzte_voll", datum.isoformat())
        self.brain.speichern()

    # -- Anzeige ---------------------------------------------------------------------

    def _status(self, aktiv: bool, alt_laeuft: bool, modus_ok: bool, im_fenster: bool,
                soc: float | None, jetzt: datetime) -> str:
        if alt_laeuft:
            return "Alte Automation aktiv"
        if not self._regler("netzladung"):
            return "Gesperrt (Schalter aus)"
        if not self.brain.aktiv:
            return "Brain aus"
        if not modus_ok:
            return "Modus fehlt (nicht extern)"
        if self.laedt:
            return f"Lädt mit {self._zahl('ladeleistung', 2500):.0f} W bis {self.oben:.0f} %"
        if not im_fenster:
            if (self.start is None and self.soc_prognose is not None
                    and self.unten is not None and self.soc_prognose >= self.unten):
                return (f"Kein Laden nötig (Prognose {self.soc_prognose:.0f} % ≥ "
                        f"{self.unten:.0f} %)")
            return "Außerhalb Fenster"
        if soc is not None and self.unten is not None and soc >= self.unten:
            return f"Im Band ({self.unten:.0f}–{self.oben:.0f} %)"
        if self.start is not None and jetzt < self.start:
            return f"Wartet auf Startzeit ({dt_util.as_local(self.start):%H:%M})"
        return "Startbereit"

    # -- Entladesperre --------------------------------------------------------------

    def hat_sperre(self) -> bool:
        return bool(self.last.daten.get("akku_sperre"))

    async def async_sperre(self, soll: str, nur_abweichung: bool = True) -> None:
        """Kostal "min home consumption" auf den Wert für ``soll`` ("laden" =
        gesperrt, "normal" = frei). Abgleich (nur_abweichung): nur schreiben,
        wenn der Kostal lesbar ist und abweicht – wie bisher. Befehl aus einem
        Wallbox-Plan: immer schreiben."""
        d = self.last.daten
        eid = d.get("akku_sperre")
        if not eid:
            return
        watt = float(d.get("akku_sperre_laden" if soll == "laden" else "akku_sperre_normal")
                     or (15000 if soll == "laden" else 50))
        ist = self._wert("akku_sperre")
        if nur_abweichung and (ist is None or abs(ist - watt) < 1):
            return          # Kostal nicht lesbar -> nichts tun (wie bisher)
        _LOGGER.info("Hausakku: Entladesperre %s (%s -> %.0f W)", soll, ist, watt)
        await self.hass.services.async_call("number", "set_value",
                                            {"entity_id": eid, "value": watt}, blocking=True)
