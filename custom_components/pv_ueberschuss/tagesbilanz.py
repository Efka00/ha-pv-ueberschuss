"""Tagesbilanz in Home Assistant: messen, lernen, kalibrieren.

Version 0.6.0

Changelog:
    0.1.0  2026-12-10  Erste Fassung. Rechnet in prognose.py (rein,
                       getestet); hier nur Messen, Merken, Zeitsteuerung
                       und die Startwerte aus dem Recorder. Nur Anzeige –
                       noch keine Wirkung auf die Zuteilung.
    0.2.0  2026-12-10  Lernende PV-Korrektur (pvlernen.py) statt eines
                       Tagesfaktors: Archiv der ausgegebenen Prognosen je
                       Stunde, Ist je Stunde, Faktor je Vorlaufzeit,
                       Nowcast, Schattenbetrieb. Startwerte des Archivs
                       aus dem Verlauf von Solcast und Forecast.Solar.
    0.2.1  2026-12-10  Startwerte aus den Stunden-Sensoren rekonstruiert:
                       Solcast schließt detailedHourly vom Recorder aus, das
                       Archiv blieb nach 0.11.0 leer. Neue Markierung
                       startwerte_v3, damit es einmal nachgeholt wird.
    0.3.0  2026-12-14  Dynamischer MinSOC (prognose.reserve/minsoc_frei):
                       Reserve, Budget und Freigabe nach jeder Rechnung.
                       Die Bilanz wirkt damit auf die Zuteilung.
    0.4.0  2026-12-15  stunden(tag): korrigierte PV und gelernter Verbrauch je
                       Stunde eines Tags – für das Ziel der Nachladung
                       (speicher.py).
    0.6.0  2026-12-16  PV-Ist = Dach + Nebenanlagen (Brain.pv_leistung), auch in
                       den Startwerten. Lernstand v4: Das PV-Archiv wird einmal
                       verworfen und ab PV_NEUSTART (15.12.2026) neu aus dem
                       Recorder gefüllt – vorher stand dort nur das Dach.
    0.5.0  2026-12-16  Profil lernt aus dem Grundverbrauch, den das Brain selbst
                       rechnet (Quelle Hausverbrauch). Der alte Grundverbrauch-
                       Sensor gilt nur noch, wenn Hausverbrauch leer ist.

TAKT (jede Minute)
    * Grundverbrauch (W) und PV-Ist (W) werden zur Energie der laufenden
      Stunde aufsummiert. Ist die Stunde um und zu mindestens ABDECKUNG
      gemessen, lernt das Verbrauchsprofil diese Stunde und das Archiv
      bekommt ihr PV-Ist. Lücken (HA aus, Sensor weg) zählen nicht – lieber
      eine Stunde weniger lernen als eine falsche.
    * Zur vollen Stunde: Faktoren und Verfahren neu bestimmen, dann die
      aktuelle Prognose für alle kommenden Stunden (heute, morgen) ins
      Archiv – roh und mit den gerade gültigen Korrekturen eingefroren.
    * Bilanz neu rechnen (Sensoren lesen das Ergebnis).

STARTWERTE (einmalig, aus dem Recorder)
    Ohne sie wäre die Bilanz drei Wochen lang ungenau. Verbrauchsprofil aus
    den Stunden-Statistiken des Grundverbrauchs. Archiv: Ist je Stunde aus
    der Statistik PV-Ist, Prognosen aus dem Verlauf von Solcast (Summe und
    Stundenwerte) und Forecast.Solar – zu jeder vollen Stunde der Stand,
    der damals galt. Fehlt der Recorder oder liefert er nichts, lernt die
    Integration einfach live.

SPEICHER
    Alles unter global_werte["bilanz"] im Store des Brains – übersteht
    Neustarts, ein Neustart mitten in der Stunde verliert nur die Lücke.
"""

from __future__ import annotations

from bisect import bisect_right
from datetime import date, datetime, timedelta
import logging
import time
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, State, callback
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.util import dt as dt_util

from . import ladeplan as lp
from . import prognose as pg
from . import pvlernen as pl
from .const import (
    AKKU_KAPAZITAET_STANDARD,
    BILANZ_QUELLEN,
    CONF_AKKU_KAPAZITAET,
    CONF_PROGNOSE2_HEUTE,
    CONF_PROGNOSE2_MORGEN,
    CONF_PROGNOSE_HEUTE,
    CONF_PROGNOSE_MORGEN,
    CONF_HAUSVERBRAUCH,
    CONF_VERBRAUCH,
    PROGNOSE_STANDARD,
    PV_NEUSTART,
)
from .eingaben import zahl

if TYPE_CHECKING:
    from .brain import Brain

_LOGGER = logging.getLogger(__name__)

TAKT = timedelta(minutes=1)
MAX_LUECKE_S = 300            # länger ohne Messung = Lücke, nicht überbrücken
ABDECKUNG = 0.8               # so viel der Stunde muss gemessen sein
TAGE_VERLAUF = 21             # Startwerte aus so vielen Tagen
START_VERZOEGERUNG_S = 60     # Recorder ist beim HA-Start evtl. noch nicht bereit
SPEICHERN_MIN = 10            # Zwischenstand höchstens so oft schreiben


class Tagesbilanz:
    """Gehört zum Brain (Hauptgerät), eine je Anlage."""

    def __init__(self, hass: HomeAssistant, brain: Brain) -> None:
        self.hass = hass
        self.brain = brain
        self.ergebnis: pg.Bilanz | None = None
        self.faktoren: dict[int, float] = {}
        self.pruefung = pl.Pruefung(pl.ROH, 0, None)
        self._quote: float | None = None              # Nowcast-Quote jetzt
        self._abmelden: list[CALLBACK_TYPE] = []
        self._letzte_messung: float | None = None     # monotone Sekunden
        # Dynamischer MinSOC (prognose.py): Reserve, Budget, Freigabe
        self.reserve: float | None = None
        self.budget: float | None = None
        self.minsoc_frei = False

    # -- Konfiguration --------------------------------------------------------------

    def _quelle(self, schluessel: str) -> str | None:
        d = self.brain.entry.data
        standard = {**PROGNOSE_STANDARD, **BILANZ_QUELLEN}[schluessel]
        return (d[schluessel] if schluessel in d else standard) or None

    @property
    def hausverbrauch_quelle(self) -> str | None:
        return self._quelle(CONF_HAUSVERBRAUCH)

    def grundverbrauch_w(self) -> float | None:
        """Grundverbrauch jetzt in W: vom Brain gerechnet, sonst der alte
        Sensor (Feld "Grundverbrauch (alt)", leer = keiner)."""
        if self.brain.grundverbrauch is not None:
            return self.brain.grundverbrauch
        return self._wert(self._quelle(CONF_VERBRAUCH))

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
    def archiv(self) -> pl.Archiv:
        return pl.Archiv.aus_dict(self._daten.get("archiv"))

    def _archiv_merken(self, a: pl.Archiv) -> None:
        self._daten["archiv"] = a.als_dict()

    # -- Start/Stopp --------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        # Reste von 0.10.0 (Tagesfaktor gegen den Morgenwert) entfernen
        # v2 lief mit leerem Archiv (detailedHourly fehlt im Recorder) -> nachholen
        for alt in ("tag", "kalibrierung", "startwerte", "startwerte_v2"):
            self._daten.pop(alt, None)
        # Lernstand v4 (0.15.0): Das Archiv kannte als Ist nur das Dach, die
        # Prognose enthielt den Carport – der Faktor (0,44) war deshalb
        # falsch. Einmal verwerfen und ab PV_NEUSTART neu aus dem Recorder
        # füllen. Das Verbrauchsprofil bleibt (es gleicht sich selbst an).
        if not self._daten.get("lernstand_v4"):
            self._daten.pop("archiv", None)
            self._daten.pop("startwerte_v3", None)
            self._daten["lernstand_v4"] = True
        self._abmelden.append(async_track_time_interval(self.hass, self._takt, TAKT))
        if not self._daten.get("startwerte_v3"):
            self._abmelden.append(async_call_later(
                self.hass, START_VERZOEGERUNG_S, self._startwerte))
        jetzt = dt_util.now()
        self._lernen(jetzt)
        self._rechnen(jetzt)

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
        neue_stunde = self._stunde(jetzt, dt)
        if neue_stunde:
            self._lernen(jetzt)
            self._ausgeben(jetzt)
        self._rechnen(jetzt)
        # Nicht jede Minute schreiben: Das Archiv ist ~100 KB groß, auf einer
        # SD-Karte wäre das unnötiger Verschleiß. Geht bei einem Neustart die
        # angebrochene Stunde verloren, zählt sie einfach nicht (Abdeckung).
        if neue_stunde or jetzt.minute % SPEICHERN_MIN == 0:
            self.brain.speichern()

    def _stunde(self, jetzt: datetime, dt: float | None) -> bool:
        """Energie der laufenden Stunde aufsummieren. Erst die abgelaufene
        Minute der bisherigen Stunde zuschlagen, dann ggf. abschließen –
        sonst fehlt jeder Stunde ihre letzte Minute (gefunden im Test).
        True = eine neue Stunde hat begonnen."""
        beginn = jetzt.replace(minute=0, second=0, microsecond=0)
        s = self._daten.get("stunde")
        if s and dt is not None:
            for feld, leistung in (("wh", self.grundverbrauch_w()),
                                   ("pv_wh", self.brain.pv_leistung)):
                if leistung is not None:
                    s[feld] = s.get(feld, 0.0) + max(leistung, 0.0) * dt / 3600
                    s[feld + "_s"] = s.get(feld + "_s", 0.0) + dt
        if s and s.get("beginn") == beginn.isoformat():
            return False
        if s:
            alt = datetime.fromisoformat(s["beginn"])
            if s.get("wh_s", 0) >= ABDECKUNG * 3600:
                p = self.profil
                p.lernen(pg.tagart(alt.date()), alt.hour, s["wh"] / 1000)
                self._profil_merken(p)
            if s.get("pv_wh_s", 0) >= ABDECKUNG * 3600:
                a = self.archiv
                a.ist_merken(alt, s["pv_wh"] / 1000)
                self._archiv_merken(a)
        self._daten["stunde"] = {"beginn": beginn.isoformat()}
        return True

    # -- Prognose: lernen, ausgeben, korrigieren ----------------------------------

    def _tageswerte(self, tag_offset: int) -> dict[int, float] | None:
        """Rohe kWh je Stunde für heute (0) oder morgen (1): Form × Summe."""
        haupt, zusatz = ((CONF_PROGNOSE_HEUTE, CONF_PROGNOSE2_HEUTE) if tag_offset == 0
                         else (CONF_PROGNOSE_MORGEN, CONF_PROGNOSE2_MORGEN))
        eid = self._quelle(haupt)
        z = self.hass.states.get(eid) if eid else None
        if z is None:
            return None
        return pl.stundenwerte(lp.stunden_aus_solcast(z.attributes.get("detailedHourly")),
                               zahl(z.state), self._wert(self._quelle(zusatz)))

    @callback
    def _lernen(self, jetzt: datetime) -> None:
        a = self.archiv
        a.aufraeumen(jetzt.date())
        self._archiv_merken(a)
        self.faktoren = pl.faktoren(a)
        self.pruefung = pl.auswaehlen(a, self.faktoren, jetzt.date())
        self._quote = pl.nowcast(a, jetzt)

    def _ausgeben(self, jetzt: datetime) -> None:
        """Aktuelle Prognose für alle kommenden Stunden ins Archiv, roh und
        mit den gerade gültigen Korrekturen eingefroren."""
        beginn = jetzt.replace(minute=0, second=0, microsecond=0)
        a = self.archiv
        for offset in (0, 1):
            werte = self._tageswerte(offset)
            if not werte:
                continue
            tag = beginn + timedelta(days=offset)
            for h, roh in werte.items():
                ziel = tag.replace(hour=h)
                if ziel < beginn:
                    continue
                vorlauf = int((ziel - beginn).total_seconds() // 3600)
                a.merken(ziel, vorlauf, pl.korrigiert(roh, vorlauf, self.faktoren, self._quote))
        self._archiv_merken(a)

    def stunden(self, tag: date) -> tuple[dict[int, float] | None, dict[int, float] | None]:
        """(PV korrigiert, Verbrauch gelernt) je Stunde des Tags in kWh.
        PV None = keine Prognose für diesen Tag (nur heute/morgen bekannt),
        Verbrauch None = Profil noch nicht vollständig gelernt."""
        jetzt = dt_util.now()
        offset = (tag - jetzt.date()).days
        pv: dict[int, float] | None = None
        werte = self._tageswerte(offset) if offset in (0, 1) else None
        if werte is not None:
            beginn = dt_util.start_of_local_day(tag)
            pv = {}
            for h, roh in werte.items():
                vorlauf = int(max(0.0, (beginn + timedelta(hours=h) - jetzt).total_seconds())
                              // 3600)
                pv[h] = self.wirksam(roh, vorlauf)
        art = pg.tagart(tag)
        verbrauch = {h: self.profil.wert(art, h) for h in range(24)}
        if any(v is None for v in verbrauch.values()):
            return pv, None
        return pv, verbrauch  # type: ignore[return-value]

    def wirksam(self, roh: float, vorlauf_h: int) -> float:
        """Korrigierte kWh nach dem gewählten Verfahren."""
        wert = pl.korrigiert(roh, vorlauf_h, self.faktoren, self._quote)[
            self.pruefung.verfahren]
        return roh if wert is None else wert

    @property
    def faktor_naechste_stunde(self) -> float | None:
        """Wirksamer Faktor für die nächste Stunde (Anzeige)."""
        if self.pruefung.verfahren == pl.ROH:
            return None
        return self.wirksam(1.0, 1)

    @property
    def prognose_morgen(self) -> float | None:
        """Korrigierte Tagessumme für morgen (ohne Nowcast, zu weit weg)."""
        werte = self._tageswerte(1)
        if werte is None:
            return None
        jetzt = dt_util.now().replace(minute=0, second=0, microsecond=0)
        summe = 0.0
        for h, roh in werte.items():
            ziel = (jetzt + timedelta(days=1)).replace(hour=h)
            vorlauf = int((ziel - jetzt).total_seconds() // 3600)
            summe += self.wirksam(roh, vorlauf)
        return summe

    # -- Bilanz ------------------------------------------------------------------------

    @callback
    def _rechnen(self, jetzt: datetime) -> None:
        werte = self._tageswerte(0)
        pv = None
        if werte is not None:
            anteil = 1.0 - (jetzt.minute * 60 + jetzt.second) / 3600.0
            pv = [(h, self.wirksam(roh, h - jetzt.hour) * (anteil if h == jetzt.hour else 1.0))
                  for h, roh in sorted(werte.items()) if h >= jetzt.hour]
        self.ergebnis = pg.bilanz(pv, self.profil, self.brain.quelle_wert("soc"),
                                  self.kapazitaet, jetzt)
        e = self.ergebnis
        if e.spielraum is None:
            self.reserve = self.budget = None
            self.minsoc_frei = False
            return
        self.reserve = pg.reserve(self.pruefung.fehler, e.pv_rest, e.pv_ende, jetzt)
        self.budget = e.spielraum - self.reserve
        frei = pg.minsoc_frei(e.spielraum, self.reserve, self.minsoc_frei)
        if frei != self.minsoc_frei:
            _LOGGER.info("MinSOC dynamisch %s: Spielraum %.1f kWh, Reserve %.1f kWh",
                         "frei" if frei else "gesperrt", e.spielraum, self.reserve)
        self.minsoc_frei = frei

    # -- Startwerte aus dem Recorder ------------------------------------------------

    async def _startwerte(self, _jetzt: Any = None) -> None:
        try:
            verbrauch, pv_ist, ausgaben = await self._verlauf_laden()
        except Exception:  # noqa: BLE001 – ohne Recorder: live lernen
            _LOGGER.debug("Tagesbilanz: keine Startwerte aus dem Recorder", exc_info=True)
            return
        if verbrauch and self.profil.gelernt == 0:
            self._profil_merken(pg.profil_aus_verlauf(verbrauch))
        # Nur ab dem Umbau der PV-Messung: davor passen Ist und Prognose
        # nicht zusammen (const.PV_NEUSTART)
        ab = dt_util.as_local(datetime.fromisoformat(PV_NEUSTART).replace(
            tzinfo=dt_util.get_default_time_zone()))
        pv_ist = [(b, k) for b, k in pv_ist if b >= ab]
        ausgaben = [(t, w) for t, w in ausgaben if t >= ab]
        a = self.archiv
        for beginn, kwh in pv_ist:
            if a.ist.get(pl.schluessel(beginn)) is None:
                a.ist_merken(beginn, kwh)
        pl.aus_ausgaben(a, ausgaben)
        self._archiv_merken(a)
        self._daten["startwerte_v3"] = True
        jetzt = dt_util.now()
        self._lernen(jetzt)
        _LOGGER.info("Tagesbilanz: Startwerte aus %d Stunden Verbrauch, %d Stunden PV, "
                     "%d Prognose-Ausgaben; Faktoren je Vorlauf %s",
                     len(verbrauch), len(pv_ist), len(ausgaben),
                     {k: round(v, 2) for k, v in self.faktoren.items()})
        self._rechnen(jetzt)
        self.brain.speichern()
        self.brain.anstossen()

    def _geschwister(self, eid: str | None, schluessel: str) -> str | None:
        """Sensor mit ``translation_key`` am selben Gerät wie ``eid`` –
        die Stunden-Sensoren von Solcast/Forecast.Solar, ohne ihre Namen
        fest einzutragen."""
        from homeassistant.helpers import entity_registry as er
        if not eid:
            return None
        reg = er.async_get(self.hass)
        eintrag = reg.async_get(eid)
        if eintrag is None or eintrag.device_id is None:
            return None
        for e in er.async_entries_for_device(reg, eintrag.device_id):
            if e.translation_key == schluessel:
                return e.entity_id
        return None

    async def _verlauf_laden(self) -> tuple[
            list[tuple[datetime, float]], list[tuple[datetime, float]],
            list[tuple[datetime, dict[date, dict[int, float]]]]]:
        """(Verbrauch je Stunde, PV-Ist je Stunde, Prognose-Ausgaben je volle
        Stunde). Getrennt, damit Tests ihn ersetzen können.

        Solcast schließt seine Stundenwerte (detailedHourly) vom Recorder aus.
        Die Ausgaben werden deshalb aus den Stunden-Sensoren ("diese/nächste
        Stunde", mit Verlauf) und den Tagessummen rekonstruiert
        (pvlernen.rekonstruieren)."""
        from homeassistant.components.recorder import get_instance, history, statistics

        ende = dt_util.now().replace(minute=0, second=0, microsecond=0)
        start = dt_util.start_of_local_day() - timedelta(days=TAGE_VERLAUF)
        pv_ids = self.brain.pv_quellen()
        ids = {i for i in (self._quelle(CONF_VERBRAUCH), *pv_ids) if i}
        recorder = get_instance(self.hass)
        stat = await recorder.async_add_executor_job(
            lambda: statistics.statistics_during_period(
                self.hass, start, ende, ids, period="hour", units=None, types={"mean"}))

        dach, carport = self._quelle(CONF_PROGNOSE_HEUTE), self._quelle(CONF_PROGNOSE2_HEUTE)
        quellen = {
            "heute": dach, "morgen": self._quelle(CONF_PROGNOSE_MORGEN),
            "heute2": carport, "morgen2": self._quelle(CONF_PROGNOSE2_MORGEN),
            "diese": self._geschwister(dach, "forecast_this_hour"),
            "naechste": self._geschwister(dach, "forecast_next_hour"),
            "diese2": self._geschwister(carport, "energy_current_hour"),
            "naechste2": self._geschwister(carport, "energy_next_hour"),
        }
        eids = [e for e in quellen.values() if e]
        verlauf = await recorder.async_add_executor_job(
            lambda: history.get_significant_states(
                self.hass, start, end_time=ende, entity_ids=eids,
                significant_changes_only=False))

        def stunden(eid: str | None) -> list[tuple[datetime, float]]:
            aus = []
            for zeile in stat.get(eid, []) if eid else []:
                beginn = zeile["start"]
                if not isinstance(beginn, datetime):
                    beginn = dt_util.utc_from_timestamp(beginn)
                if zeile.get("mean") is not None:
                    aus.append((dt_util.as_local(beginn), max(zeile["mean"], 0.0) / 1000))
            return aus

        def reihe(name: str) -> tuple[list[datetime], list[State]]:
            eid = quellen[name]
            liste = [z for z in verlauf.get(eid, []) if isinstance(z, State)] if eid else []
            liste.sort(key=lambda z: z.last_changed)
            return [z.last_changed for z in liste], liste

        reihen = {name: reihe(name) for name in quellen}
        einheit = {name: next((z.attributes.get("unit_of_measurement")
                               for z in r[1] if z.attributes.get("unit_of_measurement")), None)
                    for name, r in reihen.items()}

        def kwh(name: str, t: datetime, gleicher_tag: bool = False) -> float | None:
            """Wert von ``name`` zur Zeit ``t`` in kWh."""
            zeiten, liste = reihen[name]
            i = bisect_right(zeiten, dt_util.as_utc(t))
            if not i:
                return None
            z = liste[i - 1]
            # "heute"/"morgen" wechseln um 00:00 – kein Stand vom Vortag
            if gleicher_tag and dt_util.as_local(z.last_changed).date() != t.date():
                return None
            wert = zahl(z.state)
            if wert is None:
                return None
            return wert / 1000 if einheit[name] == "Wh" else wert

        # Volle Stunden des Zeitraums (lokal); Stundenwerte je Tag
        zeiten = []
        t = dt_util.as_local(start)
        while t < ende:
            zeiten.append(t)
            t = dt_util.as_local(dt_util.as_utc(t) + timedelta(hours=1))
        diese: dict[date, dict[int, float]] = {}
        naechste: dict[date, dict[int, float]] = {}
        etwas = timedelta(seconds=30)        # Stunden-Sensoren springen kurz nach hh:00
        for t in zeiten:
            for ziel, a, b in ((diese, "diese", "diese2"), (naechste, "naechste", "naechste2")):
                wert = kwh(a, t + etwas)
                if wert is not None:
                    h = t.hour if ziel is diese else t.hour + 1
                    if h < 24:
                        ziel.setdefault(t.date(), {})[h] = wert + (kwh(b, t + etwas) or 0.0)

        def summe(t: datetime, offset: int) -> float | None:
            haupt = kwh("heute" if offset == 0 else "morgen", t, gleicher_tag=True)
            if haupt is None:
                return None
            return haupt + (kwh("heute2" if offset == 0 else "morgen2", t) or 0.0)

        ausgaben = pl.rekonstruieren(zeiten, summe, diese, naechste)
        def pv_summe() -> list[tuple[datetime, float]]:
            """PV aller Anlagen je Stunde – nur Stunden, die JEDE Quelle hat
            (eine fehlende Anlage würde das Ist zu klein machen)."""
            je = [dict(stunden(eid)) for eid in pv_ids]
            if not je:
                return []
            gemeinsam = set(je[0]).intersection(*je[1:])
            return [(b, sum(d[b] for d in je)) for b in sorted(gemeinsam)]

        return stunden(self._quelle(CONF_VERBRAUCH)), pv_summe(), ausgaben
