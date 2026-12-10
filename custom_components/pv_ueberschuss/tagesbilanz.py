"""Tagesbilanz in Home Assistant: messen, lernen, kalibrieren.

Version 0.1.0

Changelog:
    0.1.0  2026-12-10  Erste Fassung. Rechnet in prognose.py (rein,
                       getestet); hier nur Messen, Merken, Zeitsteuerung
                       und die Startwerte aus dem Recorder. Nur Anzeige –
                       noch keine Wirkung auf die Zuteilung.

TAKT (jede Minute)
    * Grundverbrauch (W) wird zur Energie der laufenden Stunde aufsummiert.
      Ist die Stunde um und zu mindestens ABDECKUNG gemessen, lernt das
      Verbrauchsprofil diese Stunde. Lücken (HA aus, Sensor weg) zählen
      nicht – lieber eine Stunde weniger lernen als eine falsche.
    * PV-Ist (W) wird zum Tagesertrag aufsummiert (für die Kalibrierung).
    * Bilanz neu rechnen (Sensoren lesen das Ergebnis).

KALIBRIERUNG
    * Referenz: Die Prognose für HEUTE (Dach + Carport) wird zwischen
      REFERENZ_VON und REFERENZ_BIS festgehalten – das ist der Stand, mit
      dem morgens entschieden wird. Startet HA später, zählt der Tag nicht
      (lieber kein Messpunkt als einer gegen die nachgezogene Prognose;
      Fallstrick aus der Speicher-Nachladung vom 13.10.2026).
    * Beim Tageswechsel: Ist-Ertrag und Referenz gehen in die Liste, wenn
      der Tag zu mindestens ABDECKUNG gemessen ist.

STARTWERTE (einmalig, aus dem Recorder)
    Ohne sie wäre die Bilanz zwei Wochen lang leer. Verbrauchsprofil aus
    den Stunden-Statistiken des Grundverbrauchs, Kalibrierung aus Tages-
    ertrag (Statistik PV-Ist) und Prognose um 05 Uhr (Verlauf). Fehlt der
    Recorder oder liefert er nichts, lernt die Integration einfach live.

SPEICHER
    Alles unter global_werte["bilanz"] im Store des Brains – übersteht
    Neustarts, ein Neustart mitten in der Stunde verliert nur die Lücke.
"""

from __future__ import annotations

from datetime import date, datetime, time as dtime, timedelta
import logging
import time
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.util import dt as dt_util

from . import ladeplan as lp
from . import prognose as pg
from .const import (
    AKKU_KAPAZITAET_STANDARD,
    BILANZ_QUELLEN,
    CONF_AKKU_KAPAZITAET,
    CONF_PROGNOSE2_HEUTE,
    CONF_PROGNOSE_HEUTE,
    CONF_PV_IST,
    CONF_VERBRAUCH,
    PROGNOSE_STANDARD,
)
from .eingaben import zahl

if TYPE_CHECKING:
    from .brain import Brain

_LOGGER = logging.getLogger(__name__)

TAKT = timedelta(minutes=1)
MAX_LUECKE_S = 300            # länger ohne Messung = Lücke, nicht überbrücken
ABDECKUNG = 0.8               # so viel der Stunde/des Tages muss gemessen sein
REFERENZ_VON, REFERENZ_BIS = dtime(5, 0), dtime(7, 0)
TAGE_VERLAUF = 21             # Startwerte aus so vielen Tagen
START_VERZOEGERUNG_S = 60     # Recorder ist beim HA-Start evtl. noch nicht bereit
MAX_KALIBRIERTAGE = 30


class Tagesbilanz:
    """Gehört zum Brain (Hauptgerät), eine je Anlage."""

    def __init__(self, hass: HomeAssistant, brain: Brain) -> None:
        self.hass = hass
        self.brain = brain
        self.ergebnis: pg.Bilanz | None = None
        self._abmelden: list[CALLBACK_TYPE] = []
        self._letzte_messung: float | None = None   # monotone Sekunden

    # -- Konfiguration --------------------------------------------------------------

    def _quelle(self, schluessel: str) -> str | None:
        d = self.brain.entry.data
        standard = {**PROGNOSE_STANDARD, **BILANZ_QUELLEN}[schluessel]
        return (d[schluessel] if schluessel in d else standard) or None

    @property
    def kapazitaet(self) -> float:
        wert = self.brain.entry.data.get(CONF_AKKU_KAPAZITAET)
        return float(wert) if wert else AKKU_KAPAZITAET_STANDARD

    def _wert(self, eid: str | None) -> float | None:
        z = self.hass.states.get(eid) if eid else None
        return zahl(z.state if z else None)

    # -- Gespeicherter Stand ------------------------------------------------------

    @property
    def _daten(self) -> dict[str, Any]:
        return self.brain.global_werte.setdefault("bilanz", {})

    @property
    def profil(self) -> pg.Profil:
        return pg.Profil.aus_dict(self._daten.get("profil"))

    def _profil_merken(self, p: pg.Profil) -> None:
        self._daten["profil"] = p.als_dict()

    @property
    def kalibriertage(self) -> list[list[Any]]:
        return self._daten.setdefault("kalibrierung", [])

    @property
    def faktor(self) -> float | None:
        """Gelernter Vertrauensfaktor; None, solange zu wenige Tage."""
        return pg.vertrauen((t[1], t[2]) for t in self.kalibriertage)

    # -- Start/Stopp --------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        self._abmelden.append(async_track_time_interval(self.hass, self._takt, TAKT))
        if not self._daten.get("startwerte"):
            self._abmelden.append(async_call_later(
                self.hass, START_VERZOEGERUNG_S, self._startwerte))
        self._rechnen(dt_util.now())

    @callback
    def async_stop(self) -> None:
        while self._abmelden:
            self._abmelden.pop()()

    # -- Takt -----------------------------------------------------------------------

    @callback
    def _takt(self, _jetzt: Any) -> None:
        self.messen(dt_util.now(), time.monotonic())

    @callback
    def messen(self, jetzt: datetime, mono: float) -> None:
        """Ein Messschritt (öffentlich für Tests)."""
        dt = None if self._letzte_messung is None else mono - self._letzte_messung
        self._letzte_messung = mono
        if dt is not None and (dt <= 0 or dt > MAX_LUECKE_S):
            dt = None
        self._stunde(jetzt, dt)
        self._tag(jetzt, dt)
        self._rechnen(jetzt)
        self.brain.speichern()

    def _stunde(self, jetzt: datetime, dt: float | None) -> None:
        """Erst die abgelaufene Minute der bisherigen Stunde zuschlagen, dann
        ggf. die Stunde abschließen – sonst fehlt jeder Stunde ihre letzte
        Minute (Profil systematisch ~2 % zu niedrig, gefunden im Test)."""
        beginn = jetzt.replace(minute=0, second=0, microsecond=0)
        s = self._daten.get("stunde")
        leistung = self._wert(self._quelle(CONF_VERBRAUCH))
        if s and dt is not None and leistung is not None:
            s["wh"] += max(leistung, 0.0) * dt / 3600
            s["abgedeckt"] += dt
        if s and s.get("beginn") != beginn.isoformat():
            alt = datetime.fromisoformat(s["beginn"])
            if s.get("abgedeckt", 0) >= ABDECKUNG * 3600:
                p = self.profil
                p.lernen(pg.tagart(alt.date()), alt.hour, s["wh"] / 1000)
                self._profil_merken(p)
            s = None
        if not s:
            self._daten["stunde"] = {"beginn": beginn.isoformat(), "wh": 0.0,
                                     "abgedeckt": 0.0}

    def _tag(self, jetzt: datetime, dt: float | None) -> None:
        heute = jetzt.date().isoformat()
        t = self._daten.get("tag")
        leistung = self._wert(self._quelle(CONF_PV_IST))
        if t and dt is not None and leistung is not None:
            t["wh"] += max(leistung, 0.0) * dt / 3600
            t["abgedeckt"] += dt
        if t and t.get("datum") != heute:
            if t.get("prognose") is not None and t.get("abgedeckt", 0) >= ABDECKUNG * 86400:
                self._kalibrieren(t["datum"], t["prognose"], t["wh"] / 1000)
            t = None
        if not t:
            t = self._daten["tag"] = {"datum": heute, "wh": 0.0, "abgedeckt": 0.0,
                                      "prognose": None}
        if t.get("prognose") is None and REFERENZ_VON <= jetzt.time() < REFERENZ_BIS:
            t["prognose"] = self._prognose_heute()

    def _kalibrieren(self, datum: str, prognose: float, ist: float) -> None:
        tage = [t for t in self.kalibriertage if t[0] != datum]
        tage.append([datum, round(prognose, 3), round(ist, 3)])
        self._daten["kalibrierung"] = sorted(tage)[-MAX_KALIBRIERTAGE:]
        _LOGGER.info("Kalibrierung %s: Prognose %.1f kWh, Ist %.1f kWh",
                     datum, prognose, ist)

    def _prognose_heute(self) -> float | None:
        """Tagessumme Dach + Carport (fehlt das Dach: None)."""
        dach = self._wert(self._quelle(CONF_PROGNOSE_HEUTE))
        if dach is None:
            return None
        return dach + (self._wert(self._quelle(CONF_PROGNOSE2_HEUTE)) or 0.0)

    # -- Bilanz ------------------------------------------------------------------------

    @callback
    def _rechnen(self, jetzt: datetime) -> None:
        eid = self._quelle(CONF_PROGNOSE_HEUTE)
        z = self.hass.states.get(eid) if eid else None
        pv = None
        if z is not None:
            stunden = lp.stunden_aus_solcast(z.attributes.get("detailedHourly"))
            pv = pg.pv_reststunden(stunden, zahl(z.state),
                                   self._wert(self._quelle(CONF_PROGNOSE2_HEUTE)), jetzt)
        self.ergebnis = pg.bilanz(pv, self.profil, self.brain.quelle_wert("soc"),
                                  self.kapazitaet, self.faktor or 1.0, jetzt)

    # -- Startwerte aus dem Recorder ------------------------------------------------

    async def _startwerte(self, _jetzt: Any = None) -> None:
        try:
            verbrauch, pv_tage, prognosen = await self._verlauf_laden()
        except Exception:  # noqa: BLE001 – ohne Recorder: live lernen
            _LOGGER.debug("Tagesbilanz: keine Startwerte aus dem Recorder", exc_info=True)
            return
        if verbrauch and self.profil.gelernt == 0:
            self._profil_merken(pg.profil_aus_verlauf(verbrauch))
        for datum, prognose in prognosen.items():
            ist = pv_tage.get(datum)
            if ist is not None and prognose is not None:
                self._kalibrieren(datum.isoformat(), prognose, ist)
        self._daten["startwerte"] = True
        _LOGGER.info("Tagesbilanz: Startwerte aus %d Stunden Verbrauch und %d Tagen "
                     "Kalibrierung", len(verbrauch), len(self.kalibriertage))
        self._rechnen(dt_util.now())
        self.brain.speichern()
        self.brain.anstossen()

    async def _verlauf_laden(self) -> tuple[list[tuple[datetime, float]],
                                            dict[date, float], dict[date, float | None]]:
        """(Verbrauch je Stunde, PV-Ertrag je Tag, Prognose um 05 Uhr je Tag).
        Getrennt, damit Tests ihn ersetzen können."""
        from homeassistant.components.recorder import get_instance, history, statistics

        ende = dt_util.start_of_local_day()
        start = ende - timedelta(days=TAGE_VERLAUF)
        ids = {i for i in (self._quelle(CONF_VERBRAUCH), self._quelle(CONF_PV_IST)) if i}
        recorder = get_instance(self.hass)
        stat = await recorder.async_add_executor_job(
            lambda: statistics.statistics_during_period(
                self.hass, start, ende, ids, period="hour", units=None, types={"mean"}))
        prog_ids = [i for i in (self._quelle(CONF_PROGNOSE_HEUTE),
                                self._quelle(CONF_PROGNOSE2_HEUTE)) if i]
        verlauf = await recorder.async_add_executor_job(
            lambda: history.get_significant_states(
                self.hass, start, end_time=ende, entity_ids=prog_ids,
                significant_changes_only=False, no_attributes=True))

        def stunden(eid: str | None) -> list[tuple[datetime, float]]:
            aus = []
            for zeile in stat.get(eid, []) if eid else []:
                beginn = zeile["start"]
                if not isinstance(beginn, datetime):
                    beginn = dt_util.utc_from_timestamp(beginn)
                if zeile.get("mean") is not None:
                    aus.append((dt_util.as_local(beginn), zeile["mean"] / 1000))
            return aus

        verbrauch = stunden(self._quelle(CONF_VERBRAUCH))
        # PV-Ertrag je Tag: nur Tage mit (fast) allen 24 Stunden
        je_tag: dict[date, list[float]] = {}
        for beginn, kwh in stunden(self._quelle(CONF_PV_IST)):
            je_tag.setdefault(beginn.date(), []).append(max(kwh, 0.0))
        pv_tage = {d: sum(w) for d, w in je_tag.items() if len(w) >= 22}

        def um_fuenf(eid: str) -> dict[date, float]:
            """Letzter Wert vor 05:00 je Tag, gesetzt nach Mitternacht."""
            aus: dict[date, float] = {}
            for z in verlauf.get(eid, []):
                if not hasattr(z, "last_changed"):
                    continue                      # nur volle State-Objekte
                lokal = dt_util.as_local(z.last_changed)
                wert = zahl(z.state)
                if wert is not None and lokal.time() < REFERENZ_VON:
                    aus[lokal.date()] = wert
            return aus

        dach = um_fuenf(prog_ids[0]) if prog_ids else {}
        carport = um_fuenf(prog_ids[1]) if len(prog_ids) > 1 else {}
        prognosen = {d: dach[d] + carport.get(d, 0.0) for d in dach}
        return verbrauch, pv_tage, prognosen
