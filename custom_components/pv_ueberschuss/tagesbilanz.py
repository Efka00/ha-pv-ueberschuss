"""Tagesbilanz in Home Assistant: messen, lernen, kalibrieren.

Version 0.11.0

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
    0.7.0  2026-12-16  PV-Prognose aus einer LISTE von Anlagen, jede mit
                       eigener Tagesform (pvprognose.py, Open-Meteo statt
                       Solcast). Lernstand hängt an den Prognose-Quellen:
                       wechseln sie, fängt das Archiv neu an. Startwerte
                       direkt aus den aufgezeichneten Stundenwerten
                       (wh_period) statt aus Stunden-Sensoren rekonstruiert.
                       Prognose-Treffer je Tag (ersetzt die Automation
                       "Prognose-Treffer erfassen"), Tagessummen roh/
                       korrigiert für heute und morgen.
    0.8.0  2026-12-16  prognose_spaeter(offset): rohe Tagessumme für Tag 3
                       bis 7 aus den Folge-Sensoren der Anlagen
                       (pvprognose.tages_id).
    0.9.0  2026-12-16  "Voll um" für die Anzeige: Der Zeitpunkt, an dem der
                       Akku voll wurde, wird gemerkt (auch über einen Neustart)
                       statt jede Minute "jetzt"; voll_stand in Worten
                       (prognose.voll_seit/voll_stand).
                       Stand der Korrektur und des Prognosefehlers in Worten
                       (pvlernen.stand_korrektur/stand_fehler).
    0.10.0 2026-12-16  Lernstand hängt auch an den PV-Ist-Quellen (Dach +
                       Nebenanlagen), gemerkt unter "lern_quellen" statt
                       "prognose_quellen". Anlass: Bis 1.0.1 zählten
                       Carport und Spielhaus im Ist doppelt; nach dem
                       Umstellen des Feldes baut das Archiv sich mit dem
                       richtigen Sensor neu aus dem Recorder auf.
    0.11.0 2026-12-18  Tag 3 bis 7 korrigiert (1.1.1): prognose_spaeter
                       rechnet mit dem Faktor für morgen (pvlernen.
                       faktor_spaeter), prognose_spaeter_roh bleibt fürs
                       Attribut "roh", stand_spaeter in Worten.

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
    der Statistik PV-Ist, Prognosen aus dem Verlauf der Prognose-Sensoren
    samt Stundenwerten (Attribut wh_period, Open-Meteo zeichnet es auf) –
    zu jeder vollen Stunde der Stand, der damals galt. Solcast schließt
    seine Stundenwerte vom Recorder aus: mit Solcast lernt die Integration
    nur live. Fehlt der Recorder oder liefert er nichts, ebenso.

LERNSTAND JE QUELLE (seit 0.7.0, PV-Ist seit 0.10.0)
    Das Archiv gehört zu genau den Prognose-Sensoren UND den PV-Ist-
    Sensoren (Dach + Nebenanlagen), mit denen es gefüllt wurde (gemerkt
    unter "lern_quellen"). Ändert sich eins davon (Zahnrad -> Anlage
    einstellen), passt der gelernte Faktor nicht mehr – Open-Meteo lag
    z. B. ganz anders daneben als Solcast, und ein Ist mit doppelt
    gezählten Nebenanlagen (bis 1.0.1) machte die Korrektur zu
    optimistisch. Dann wird das Archiv einmal verworfen und neu aus dem
    Recorder gefüllt – mit den neuen Sensoren, also auch für die Tage
    davor richtig. Das Verbrauchsprofil bleibt.

PROGNOSE-TREFFER (seit 0.7.0)
    Basis ist die Prognose zum Tagesbeginn (erste volle Stunde bis
    TREFFER_BIS_STUNDE) – darauf beruhen Nachladung des Hausakkus und
    Nachtziel des Autos. Roh (Open-Meteo) und korrigiert (Lernschicht)
    werden gemerkt. Am nächsten Tag: Ist / Basis in %, aber nur, wenn jede
    Stunde mit Prognose auch ein Ist hat (eine Lücke würde den Treffer
    kleinrechnen). Schnitt über TREFFER_TAGE Tage als Summe Ist / Summe
    Prognose – im Winter wären Quoten kleiner Tage reiner Zufall.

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

from . import prognose as pg
from . import pvlernen as pl
from . import pvprognose as pp
from .const import (
    AKKU_KAPAZITAET_STANDARD,
    BILANZ_QUELLEN,
    CONF_AKKU_KAPAZITAET,
    CONF_PROGNOSE_HEUTE,
    CONF_PROGNOSE_MORGEN,
    CONF_HAUSVERBRAUCH,
    CONF_VERBRAUCH,
    PV_NEUSTART,
    prognose_ids,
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
TREFFER_BIS_STUNDE = 4        # Basis des Treffers: erste Prognose des Tags bis 04:xx
TREFFER_TAGE = 14             # Schnitt über so viele ausgewertete Tage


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
        return (d[schluessel] if schluessel in d else BILANZ_QUELLEN[schluessel]) or None

    def prognose_ids(self, tag_offset: int) -> list[str]:
        """Prognose-Sensoren für heute (0) oder morgen (1), je Anlage einer."""
        return prognose_ids(dict(self.brain.entry.data),
                            CONF_PROGNOSE_HEUTE if tag_offset == 0 else CONF_PROGNOSE_MORGEN)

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
        # Lernstand je Prognose- und PV-Ist-Quelle (siehe Kopf). Ersetzt
        # "prognose_quellen" (1.0.0) und die Marke lernstand_v4 (0.15.0):
        # Der erste Start von 1.0.2 findet keine "lern_quellen" und fängt
        # deshalb einmal neu an – gewollt, das Ist bis dahin war zu hoch.
        quellen = {"prognose": sorted(set(self.prognose_ids(0)) | set(self.prognose_ids(1))),
                   "ist": sorted(self.brain.pv_quellen())}
        if self._daten.get("lern_quellen") != quellen:
            for alt in ("archiv", "startwerte_v3", "startwerte_v5", "lernstand_v4",
                        "treffer", "prognose_quellen"):
                self._daten.pop(alt, None)
            self._daten["lern_quellen"] = quellen
        self._abmelden.append(async_track_time_interval(self.hass, self._takt, TAKT))
        if not self._daten.get("startwerte_v5"):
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
            self._treffer(jetzt)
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
        """Rohe kWh je Stunde für heute (0) oder morgen (1), alle Anlagen
        (pvprognose.anlagen_stunden). Fehlt eine Anlage: None."""
        anlagen = []
        for eid in self.prognose_ids(tag_offset):
            z = self.hass.states.get(eid)
            if z is None:
                return None
            anlagen.append((z.state, z.attributes))
        tag = dt_util.now().date() + timedelta(days=tag_offset)
        return pp.anlagen_stunden(anlagen, tag)

    def prognose_roh(self, tag_offset: int) -> float | None:
        """Rohe Tagessumme aller Anlagen (Anzeige)."""
        werte = self._tageswerte(tag_offset)
        return None if werte is None else sum(werte.values())

    def _summe_korrigiert(self, tag_offset: int, jetzt: datetime) -> float | None:
        """Korrigierte Tagessumme, Vorlauf je Stunde ab ``jetzt`` (vergangene
        Stunden heute mit Vorlauf 0)."""
        werte = self._tageswerte(tag_offset)
        if werte is None:
            return None
        beginn = jetzt.replace(minute=0, second=0, microsecond=0)
        tag = dt_util.start_of_local_day(beginn) + timedelta(days=tag_offset)
        summe = 0.0
        for h, roh in werte.items():
            vorlauf = int(max(0.0, (tag + timedelta(hours=h) - beginn).total_seconds()) // 3600)
            summe += self.wirksam(roh, vorlauf)
        return summe

    @property
    def prognose_heute(self) -> float | None:
        """Korrigierte Tagessumme heute (ganzer Tag)."""
        return self._summe_korrigiert(0, dt_util.now())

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
    def stand_korrektur(self) -> str:
        """Korrekturfaktor der nächsten Stunde in Worten (Attribut "stand")."""
        return pl.stand_korrektur(self.pruefung, self.archiv.tage_mit_ist,
                                  self.faktor_naechste_stunde)

    @property
    def stand_fehler(self) -> str:
        """Prognosefehler je Stunde in Worten (Attribut "stand")."""
        return pl.stand_fehler(self.pruefung)

    @property
    def prognose_morgen(self) -> float | None:
        """Korrigierte Tagessumme für morgen (ohne Nowcast, zu weit weg)."""
        return self._summe_korrigiert(1, dt_util.now())

    def prognose_spaeter_roh(self, tag_offset: int) -> float | None:
        """Rohe Tagessumme für einen späteren Tag (2 = übermorgen = "Tag 3"
        bis 6 = "Tag 7"). Die Sensoren kommen aus den Anlagen von "heute"
        (pvprognose.tages_id). Passt eine Anlage nicht oder fehlt ihr Wert:
        None."""
        anlagen = []
        for heute_id in self.prognose_ids(0):
            eid = pp.tages_id(heute_id, tag_offset)
            z = self.hass.states.get(eid) if eid else None
            if z is None:
                return None
            anlagen.append((z.state, z.attributes))
        return pp.tagessumme(anlagen)

    @property
    def faktor_spaeter(self) -> float | None:
        """Faktor für Tag 3 bis 7 (None = roh), siehe pvlernen SPÄTERE TAGE."""
        return pl.faktor_spaeter(self.pruefung, self.faktoren)

    def prognose_spaeter(self, tag_offset: int) -> float | None:
        """Tagessumme für Tag 3 bis 7, korrigiert mit dem Faktor für morgen
        (seit 0.11.0). Bis der gelernt ist: roh."""
        roh = self.prognose_spaeter_roh(tag_offset)
        f = self.faktor_spaeter
        return roh if roh is None or f is None else roh * f

    @property
    def stand_spaeter(self) -> str:
        """Tag 3 bis 7 roh oder korrigiert, in Worten (Attribut "stand")."""
        return pl.stand_spaeter(self.faktor_spaeter)

    @property
    def verbleibend(self) -> float | None:
        """Energie, die heute noch da ist: Hausakku jetzt + PV-Rest heute
        (korrigiert). Ersetzt den Template-Helfer "Verbleibende Energie"."""
        soc = self.brain.quelle_wert("soc")
        e = self.ergebnis
        if soc is None or e is None or e.pv_rest is None:
            return None
        return soc / 100 * self.kapazitaet + e.pv_rest

    # -- "Voll um" für die Anzeige -----------------------------------------------------

    @property
    def voll_seit(self) -> datetime | None:
        """Seit wann der Hausakku voll ist (gemerkt, siehe prognose.voll_seit)."""
        wert = self._daten.get("voll_seit")
        return dt_util.parse_datetime(wert) if wert else None

    @property
    def voll_um(self) -> datetime | None:
        """Für den Sensor: voll seit … oder wird voll um …, sonst None."""
        seit = self.voll_seit
        if seit is not None:
            return seit
        return self.ergebnis.voll_um if self.ergebnis else None

    @property
    def voll_stand(self) -> str:
        """Warum "voll um" gerade so aussieht, in Worten."""
        return pg.voll_stand(self.ergebnis, self.voll_seit, dt_util.now())

    # -- Prognose-Treffer ------------------------------------------------------------

    @property
    def _treffer_daten(self) -> dict[str, Any]:
        return self._daten.setdefault("treffer", {"basis": {}, "tage": []})

    def _treffer(self, jetzt: datetime) -> None:
        """Basis für heute merken, abgelaufene Tage auswerten (siehe Kopf)."""
        d = self._treffer_daten
        heute = jetzt.date().isoformat()
        for tag in sorted(t for t in d["basis"] if t < heute):
            basis = d["basis"].pop(tag)
            ist = self._ist_tag(tag, basis.get("stunden", []))
            if ist is None or not basis.get("roh"):
                continue
            d["tage"].append({"tag": tag, "ist": round(ist, 3),
                              "roh": basis["roh"], "korrigiert": basis["korrigiert"]})
        d["tage"] = d["tage"][-TREFFER_TAGE:]
        if heute not in d["basis"] and jetzt.hour <= TREFFER_BIS_STUNDE:
            werte = self._tageswerte(0)
            korrigiert = self._summe_korrigiert(0, jetzt)
            if werte and korrigiert is not None:
                d["basis"][heute] = {
                    "roh": round(sum(werte.values()), 3), "korrigiert": round(korrigiert, 3),
                    "stunden": sorted(h for h, k in werte.items() if k >= pl.MIN_KWH)}

    def _ist_tag(self, tag: str, stunden: list[int]) -> float | None:
        """PV-Ist eines Tags aus dem Archiv; None, wenn eine Stunde mit
        Prognose kein Ist hat."""
        ist = self.archiv.ist
        if any(f"{tag}T{h:02d}:00:00" not in ist for h in stunden):
            return None
        return sum(k for z, k in ist.items() if z.startswith(tag))

    @property
    def treffer_gestern(self) -> dict[str, Any] | None:
        """Auswertung von gestern (None, wenn gestern nicht auswertbar war)."""
        tage = self._treffer_daten["tage"]
        gestern = (dt_util.now().date() - timedelta(days=1)).isoformat()
        if not tage or tage[-1]["tag"] != gestern:
            return None
        t = tage[-1]
        return {**t, "quote_roh": _quote(t["ist"], t["roh"]),
                "quote_korrigiert": _quote(t["ist"], t["korrigiert"])}

    @property
    def treffer_schnitt(self) -> dict[str, Any] | None:
        tage = self._treffer_daten["tage"]
        if not tage:
            return None
        ist = sum(t["ist"] for t in tage)
        return {"tage": len(tage), "ist": round(ist, 2),
                "quote_roh": _quote(ist, sum(t["roh"] for t in tage)),
                "quote_korrigiert": _quote(ist, sum(t["korrigiert"] for t in tage))}

    # -- Bilanz ------------------------------------------------------------------------

    @callback
    def _rechnen(self, jetzt: datetime) -> None:
        werte = self._tageswerte(0)
        pv = None
        if werte is not None:
            anteil = 1.0 - (jetzt.minute * 60 + jetzt.second) / 3600.0
            pv = [(h, self.wirksam(roh, h - jetzt.hour) * (anteil if h == jetzt.hour else 1.0))
                  for h, roh in sorted(werte.items()) if h >= jetzt.hour]
        soc = self.brain.quelle_wert("soc")
        self.ergebnis = pg.bilanz(pv, self.profil, soc, self.kapazitaet, jetzt)
        seit = pg.voll_seit(self.voll_seit, soc, jetzt)
        self._daten["voll_seit"] = None if seit is None else seit.isoformat()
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
        self._daten["startwerte_v5"] = True
        jetzt = dt_util.now()
        self._lernen(jetzt)
        _LOGGER.info("Tagesbilanz: Startwerte aus %d Stunden Verbrauch, %d Stunden PV, "
                     "%d Prognose-Ausgaben; Faktoren je Vorlauf %s",
                     len(verbrauch), len(pv_ist), len(ausgaben),
                     {k: round(v, 2) for k, v in self.faktoren.items()})
        self._rechnen(jetzt)
        self.brain.speichern()
        self.brain.anstossen()

    async def _verlauf_laden(self) -> tuple[
            list[tuple[datetime, float]], list[tuple[datetime, float]],
            list[tuple[datetime, dict[date, dict[int, float]]]]]:
        """(Verbrauch je Stunde, PV-Ist je Stunde, Prognose-Ausgaben je volle
        Stunde). Getrennt, damit Tests ihn ersetzen können.

        Prognose-Ausgaben: zu jeder vollen Stunde ab PV_NEUSTART der Stand
        aller Prognose-Sensoren samt Stundenwerten, wie er damals galt
        (pvprognose.anlagen_stunden). Seit 1.0.0 direkt aus den Attributen
        – Open-Meteo zeichnet wh_period auf. Die Rekonstruktion aus
        Stunden-Sensoren (0.11.1, für Solcast) entfällt."""
        from homeassistant.components.recorder import get_instance, history, statistics

        ende = dt_util.now().replace(minute=0, second=0, microsecond=0)
        start = dt_util.start_of_local_day() - timedelta(days=TAGE_VERLAUF)
        pv_ids = self.brain.pv_quellen()
        ids = {i for i in (self._quelle(CONF_VERBRAUCH), *pv_ids) if i}
        recorder = get_instance(self.hass)
        stat = await recorder.async_add_executor_job(
            lambda: statistics.statistics_during_period(
                self.hass, start, ende, ids, period="hour", units=None, types={"mean"}))

        # Prognosen nur ab dem Neustart (älteres wird ohnehin verworfen) –
        # die Attribute sind groß, das spart Recorder-Arbeit.
        ab = max(start, dt_util.as_local(datetime.fromisoformat(PV_NEUSTART).replace(
            tzinfo=dt_util.get_default_time_zone())))
        je_tag = {0: self.prognose_ids(0), 1: self.prognose_ids(1)}
        eids = sorted({e for liste in je_tag.values() for e in liste})
        verlauf = await recorder.async_add_executor_job(
            lambda: history.get_significant_states(
                self.hass, ab, end_time=ende, entity_ids=eids,
                significant_changes_only=False)) if eids else {}

        def stunden(eid: str | None) -> list[tuple[datetime, float]]:
            aus = []
            for zeile in stat.get(eid, []) if eid else []:
                beginn = zeile["start"]
                if not isinstance(beginn, datetime):
                    beginn = dt_util.utc_from_timestamp(beginn)
                if zeile.get("mean") is not None:
                    aus.append((dt_util.as_local(beginn), max(zeile["mean"], 0.0) / 1000))
            return aus

        # Je Sensor die Zustände nach Zeit (last_updated: auch eine reine
        # Änderung der Stundenwerte zählt, der Zustand bleibt dann gleich)
        reihen: dict[str, tuple[list[datetime], list[State]]] = {}
        for eid in eids:
            liste = sorted((z for z in verlauf.get(eid, []) if isinstance(z, State)),
                           key=lambda z: z.last_updated)
            reihen[eid] = ([z.last_updated for z in liste], liste)

        def stand(eid: str, t: datetime) -> State | None:
            zeiten, liste = reihen.get(eid, ([], []))
            i = bisect_right(zeiten, dt_util.as_utc(t))
            return liste[i - 1] if i else None

        ausgaben: list[tuple[datetime, dict[date, dict[int, float]]]] = []
        t = dt_util.as_local(ab)
        etwas = timedelta(seconds=30)        # Quellen springen kurz nach hh:00
        while t < ende:
            tage: dict[date, dict[int, float]] = {}
            for offset, liste in je_tag.items():
                zustaende = [stand(e, t + etwas) for e in liste]
                if not liste or any(z is None for z in zustaende):
                    continue
                tag = (t + timedelta(days=offset)).date()
                werte = pp.anlagen_stunden(
                    [(z.state, z.attributes) for z in zustaende if z is not None], tag)
                if werte:
                    tage[tag] = werte
            if tage:
                ausgaben.append((t, tage))
            t = dt_util.as_local(dt_util.as_utc(t) + timedelta(hours=1))

        def pv_summe() -> list[tuple[datetime, float]]:
            """PV aller Anlagen je Stunde – nur Stunden, die JEDE Quelle hat
            (eine fehlende Anlage würde das Ist zu klein machen)."""
            je = [dict(stunden(eid)) for eid in pv_ids]
            if not je:
                return []
            gemeinsam = set(je[0]).intersection(*je[1:])
            return [(b, sum(d[b] for d in je)) for b in sorted(gemeinsam)]

        return stunden(self._quelle(CONF_VERBRAUCH)), pv_summe(), ausgaben


def _quote(ist: float, prognose: float) -> float | None:
    """Treffer in % (Ist / Prognose)."""
    return None if prognose <= 0 else round(ist / prognose * 100)
