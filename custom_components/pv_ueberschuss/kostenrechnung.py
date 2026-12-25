"""Kostenrechnung im Brain-Zyklus: liest, bucht, merkt (Rechnung: kosten.py).

Version 0.2.1

Changelog:
    0.1.0  2026-12-18  Erste Fassung. Netzkosten und Realkosten je Gruppe
                       (Tag/Monat/Jahr), Realkosten seit Beginn,
                       Akku-Einkaufspreis, Ladekosten je Wallbox mit
                       Meldung am Ende der Ladung. Startwerte einmal aus den
                       drei Altsystemen.
    0.2.0  2026-12-21  Autarkie (kosten.py AUTARKIE): PV-Anteil im Akku wird
                       mit dem Einkaufspreis nachgeführt und geht in den
                       Moment; "autarkie_seit" merkt den ersten Tag der
                       Autarkie-Zählung. WARUM: Kostal zählt Akkustrom immer
                       als autark, auch nach Netzladung.
    0.2.1  2026-12-23  Eine ausgefallene Nebenanlage hält die Buchung nicht
                       mehr an, sie zählt als 0 W (Brain.pv_fuer_kosten).
                       "stand" nennt sie. WARUM: siehe FEHLWERTE.

ABLAUF JE ZYKLUS (Brain._zyklus, alle 30 s und bei Änderung der Quellen)
    1. Den Moment des LETZTEN Zyklus für die Zeit seitdem buchen (höchstens
       kosten.MAX_SCHRITT_S). WARUM der letzte: Die Leistung galt bis jetzt –
       wie ein Integral-Helfer mit Methode "left".
    2. Akku-Einkaufspreis und PV-Anteil im Akku mit der Ladung dieses
       Schritts nachführen.
    3. Ladungen: Einstecken beginnt eine, Ausstecken beendet sie (Meldung).
    4. Neuen Moment rechnen: Strommix, Aufteilung, Preise, Tarif.

FEHLWERTE
    Es gilt die Karenz des Brains (60 s letzter gültiger Wert). Fehlt danach
    PV, Netzbezug, Einspeisung, Akku-Leistung oder der Strompreis, wird für
    diese Zeit NICHTS gebucht (Attribut "stand" am Sensor Kostenrate
    gesamt nennt den Grund). Lieber eine Lücke als erfundene Kosten. Fehlt
    nur die Leistung einer Last, landet ihr Verbrauch im Haus.
    "PV" heißt hier das Dach. Fehlt nur eine Nebenanlage (Carport,
    Spielhaus), zählt sie als 0 W und es wird weiter gebucht (seit 0.2.1).
    WARUM: Bis dahin genügte eine Steckdose mit schlechtem WLAN, damit
    Netzbezug und Verbrauch des ganzen Hauses fehlten (23.12.2026: 2,7 h).

SPEICHER (global_werte["kosten"])
    {"buch": Kostenbuch, "akku_preis": €/kWh, "akku_pv": 0–1 (seit 0.2.0),
    "autarkie_seit": "JJJJ-MM-TT" (seit 0.2.0), "ladungen": {kennung: Ladung
    oder None}, "letzte": {kennung: Ladung}, "start": True}. Geschrieben
    alle 5 min und beim Stoppen von HA – nicht in jedem Zyklus (SD-Karte).
    Ein Absturz verliert höchstens 5 min.

STARTWERTE (einmal, sobald HA gestartet ist)
    Die alten Zähler müssen dann ihren Stand wiederhergestellt haben:
    * Netzkosten und kWh nacht/tag je Zeitraum aus sensor.stromkosten_* und
      sensor.netzbezug_* (Gruppen gesamt, auto, klima, haus).
    * Realkosten je Zeitraum: Änderung von sensor.realpreis_kosten_* seit
      Beginn des Zeitraums (Langzeitstatistik); seit Beginn: deren Stand.
    * Akku-Einkaufspreis aus dem Helfer (ct/kWh), letzte Ladung der ersten
      Wallbox aus dem Text-Helfer.
    Fehlt ein alter Zähler, beginnt der Wert bei 0. Bis die Startwerte
    stehen, wird nicht gebucht.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components import persistent_notification
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from . import kosten as k
from .const import (
    ALT_AKKU_PREIS,
    ALT_KOSTEN_ZEITRAUM,
    ALT_LETZTE_LADUNG,
    ALT_NETZ_GRUPPEN,
    ALT_NETZBEZUG,
    ALT_NETZKOSTEN,
    ALT_REAL_GRUPPEN,
    ALT_REALKOSTEN,
    CONF_AKKU_ETA,
    CONF_AKKU_KAPAZITAET,
    CONF_AKKU_LEISTUNG,
    CONF_AKKU_SOH,
    CONF_NETZ_BEZUG,
    CONF_STROMPREIS,
    AKKU_KAPAZITAET_STANDARD,
    DOMAIN,
    ERSTE_WALLBOX,
)
from .eingaben import zahl

if TYPE_CHECKING:
    from .brain import Brain
    from .logik import Global, LastWerte

_LOGGER = logging.getLogger(__name__)

SPEICHERN_S = 300
# Startwert des PV-Anteils im Akku (seit 0.2.0). WARUM 0 statt einer
# Schätzung: Beim Umstieg (Dezember) war der Akku nachts aus dem Netz voll
# (21.12.: 8,8 kWh Netz, 0,1 kWh PV). Die erste PV-Ladung mischt sich ein;
# nach einem vollen Zyklus spielt der Startwert keine Rolle mehr. Lieber
# anfangs etwas zu wenig Autarkie als geschönt (Martin 21.12.: ab jetzt
# neu zählen, nichts aus Kostal übernehmen).
AKKU_PV_START = 0.0
# Startwert des Akku-Einkaufspreises ohne Helfer (€/kWh)
AKKU_PREIS_STANDARD = 0.20


class Kostenrechnung:
    """Hängt am Brain (brain.kosten)."""

    def __init__(self, hass: HomeAssistant, brain: Brain) -> None:
        self.hass = hass
        self.brain = brain
        self._daten: dict[str, Any] = {}
        self.buch = k.Kostenbuch()
        # Moment des letzten Zyklus und wann (monotone Sekunden)
        self._moment: k.Moment | None = None
        self._zuletzt: float | None = None
        # Raten des letzten Moments {gruppe: (real €/h, netz €/h)}
        self.raten: dict[str, tuple[float, float]] = {}
        self.stand: str | None = None
        self.tarif: str | None = None
        self.gruppen = k.gruppen_aus_typen(last.typ.schluessel for last in brain.lasten)
        self._abmelden: list[CALLBACK_TYPE] = []

    # -- Speicher ---------------------------------------------------------------

    def wiederherstellen(self, global_werte: dict[str, Any]) -> None:
        """Nach dem Laden des Speichers (Brain.async_laden)."""
        self._daten = global_werte.setdefault("kosten", {})
        self.buch = k.Kostenbuch(self._daten.setdefault("buch", {}))
        self._daten.setdefault("ladungen", {})
        self._daten.setdefault("letzte", {})

    @property
    def bereit(self) -> bool:
        return bool(self._daten.get("start"))

    @property
    def akku_preis(self) -> float | None:
        return self._daten.get("akku_preis")

    @property
    def akku_pv(self) -> float:
        """PV-Anteil im Akku, 0–1 (kosten.py AUTARKIE)."""
        return self._daten.get("akku_pv", AKKU_PV_START)

    @property
    def autarkie_seit(self) -> str | None:
        """Erster Tag mit Autarkie-Zählung (JJJJ-MM-TT) oder None."""
        return self._daten.get("autarkie_seit")

    def ladung(self, kennung: str) -> dict[str, Any] | None:
        return self._daten.get("ladungen", {}).get(kennung)

    def letzte(self, kennung: str) -> dict[str, Any] | None:
        return self._daten.get("letzte", {}).get(kennung)

    # -- Start/Stopp ------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        self._abmelden.append(async_at_started(self.hass, self._ha_gestartet))
        self._abmelden.append(async_track_time_interval(
            self.hass, self._speichern, timedelta(seconds=SPEICHERN_S)))
        self._abmelden.append(self.hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STOP, self._speichern))

    @callback
    def async_stop(self) -> None:
        while self._abmelden:
            self._abmelden.pop()()

    @callback
    def _speichern(self, _arg: Any = None) -> None:
        if self.bereit:
            self.brain.speichern()

    @callback
    def _ha_gestartet(self, _hass: HomeAssistant) -> None:
        if not self.bereit:
            self.hass.async_create_task(self.async_startwerte(), f"{DOMAIN} Kosten Startwerte")

    # -- Startwerte -------------------------------------------------------------

    def _alt(self, entity_id: str) -> float | None:
        z = self.hass.states.get(entity_id)
        return zahl(z.state if z else None)

    async def async_startwerte(self) -> None:
        """Einmal: Stand der Altsysteme übernehmen (STARTWERTE)."""
        if self.bereit:
            return
        jetzt = dt_util.now()
        buch = self.buch
        buch.rollen(jetzt.date())
        for z, alt_z in ALT_KOSTEN_ZEITRAUM.items():
            for g in ALT_NETZ_GRUPPEN:
                werte = {
                    "netz_eur": self._alt(ALT_NETZKOSTEN.format(gruppe=g, zeitraum=alt_z)),
                    "kwh_nacht": self._alt(ALT_NETZBEZUG.format(
                        gruppe=g, zeitraum=alt_z, tarif=k.NACHT)),
                    "kwh_tag": self._alt(ALT_NETZBEZUG.format(
                        gruppe=g, zeitraum=alt_z, tarif=k.TAG)),
                }
                buch.setzen(z, g, **{n: w for n, w in werte.items() if w is not None})
        aenderung = await self._real_aenderung(jetzt)
        for z in k.ZEITRAEUME:
            summe = 0.0
            for g in ALT_REAL_GRUPPEN:
                wert = aenderung.get((z, g))
                if wert is not None:
                    buch.setzen(z, g, real_eur=wert)
                    summe += wert
            buch.setzen(z, k.GESAMT, real_eur=summe)
        gesamt = 0.0
        for g in ALT_REAL_GRUPPEN:
            wert = self._alt(ALT_REALKOSTEN.format(gruppe=g))
            if wert is not None:
                buch.daten["summe"][g] = wert
                gesamt += wert
        buch.daten["summe"][k.GESAMT] = gesamt
        ct = self._alt(ALT_AKKU_PREIS)
        self._daten.setdefault("akku_preis", ct / 100 if ct is not None else AKKU_PREIS_STANDARD)
        if any(w.kennung == ERSTE_WALLBOX for w in self._wallboxen()):
            z = self.hass.states.get(ALT_LETZTE_LADUNG)
            letzte = k.ladung_aus_text(z.state if z else None)
            if letzte is not None:
                self._daten["letzte"].setdefault(ERSTE_WALLBOX, letzte)
        self._daten["start"] = True
        _LOGGER.info("Kosten: Startwerte übernommen (Netzkosten heute %.2f €, "
                     "Realkosten seit Beginn %.2f €, Akku-Einkaufspreis %.1f ct/kWh)",
                     buch.wert("tag", k.GESAMT, "netz_eur"), gesamt,
                     self._daten["akku_preis"] * 100)
        self.brain.speichern()
        self.brain.anstossen()

    async def _real_aenderung(self, jetzt: datetime) -> dict[tuple[str, str], float]:
        """Änderung der alten Realpreis-Zähler seit Beginn von Tag, Monat,
        Jahr (Langzeitstatistik). Ohne Recorder: leer (Wert beginnt bei 0)."""
        try:
            from homeassistant.components.recorder import get_instance, statistics
        except ImportError:  # pragma: no cover
            return {}
        if "recorder" not in self.hass.config.components:
            return {}
        aus: dict[tuple[str, str], float] = {}
        recorder = get_instance(self.hass)
        for z in k.ZEITRAEUME:
            beginn = dt_util.start_of_local_day(k.periode_beginn(k.periode(jetzt.date(), z)))
            for g in ALT_REAL_GRUPPEN:
                eid = ALT_REALKOSTEN.format(gruppe=g)
                try:
                    ergebnis = await recorder.async_add_executor_job(
                        statistics.statistic_during_period,
                        self.hass, beginn, None, eid, {"change"}, None)
                except Exception:  # noqa: BLE001 – dann ohne Startwert
                    _LOGGER.debug("Kosten: keine Statistik für %s", eid, exc_info=True)
                    continue
                if (wert := ergebnis.get("change")) is not None:
                    aus[(z, g)] = float(wert)
        return aus

    # -- Zyklus -----------------------------------------------------------------

    def _wallboxen(self) -> list[Any]:
        return [last for last in self.brain.lasten if last.typ.aktor == "wallbox"]

    @callback
    def takt(self, jetzt: float, g: Global, werte: dict[str, LastWerte]) -> None:
        """Aus Brain._zyklus (siehe ABLAUF JE ZYKLUS)."""
        if not self.bereit:
            self.stand = "wartet auf die Startwerte (HA startet)"
            return
        if not self.brain.quelle_id(CONF_STROMPREIS):
            self.stand = "keine Quelle Strompreis eingetragen"
            self._moment = None
            return
        heute = dt_util.now()
        self.buch.rollen(heute.date())
        buchung = None
        if self._moment is not None and self._zuletzt is not None:
            buchung = k.buchen(self._moment, jetzt - self._zuletzt)
            self.buch.buchen(heute.date(), buchung.gruppen)
            # Ab hier zählt die Autarkie (Monat/Jahr davor ohne Autarkie-Werte)
            self._daten.setdefault("autarkie_seit", heute.date().isoformat())
            self._akku_nachfuehren(jetzt - self._zuletzt, jetzt)
        self._ladungen(buchung, werte, heute)
        self._moment = self._moment_rechnen(jetzt, g, werte)
        self._zuletzt = jetzt
        self.raten = self._moment.raten() if self._moment else {}

    def _akku_nachfuehren(self, dt_s: float, jetzt: float) -> None:
        m = self._moment
        if m is None or m.fluss.netz_akku + m.fluss.pv_akku <= 0:
            return
        dt_s = min(max(dt_s, 0.0), k.MAX_SCHRITT_S)
        e_netz = m.fluss.netz_akku * dt_s / 3_600_000
        e_pv = m.fluss.pv_akku * dt_s / 3_600_000
        kap = float(self.brain.entry.data.get(CONF_AKKU_KAPAZITAET, AKKU_KAPAZITAET_STANDARD))
        soh = self._quelle(CONF_AKKU_SOH, jetzt)
        eta = self._quelle(CONF_AKKU_ETA, jetzt)
        soc = self.brain.global_stand.soc if self.brain.global_stand else None
        if soc is None:
            return
        inhalt = soc / 100 * kap * (soh / 100 if soh else 1.0)
        p_alt = self.akku_preis if self.akku_preis is not None else AKKU_PREIS_STANDARD
        eta_anteil = eta / 100 if eta is not None else None
        self._daten["akku_preis"] = k.akku_preis(
            p_alt, inhalt, e_netz, e_pv, m.preise.netz, m.preise.pv, eta_anteil)
        # Gleiche Mischung für die Herkunft (AUTARKIE)
        self._daten["akku_pv"] = k.akku_pv_anteil(self.akku_pv, inhalt, e_netz, e_pv,
                                                  eta_anteil)

    def _quelle(self, schluessel: str, jetzt: float) -> float | None:
        return self.brain._lies(self.brain.quelle_id(schluessel), jetzt).wert

    def _preis_und_tarif(self, jetzt: float) -> tuple[float | None, str]:
        eid = self.brain.quelle_id(CONF_STROMPREIS)
        z = self.hass.states.get(eid) if eid else None
        wert = self.brain._lies(eid, jetzt).wert
        preis = k.preis_eur(wert, z.attributes.get("unit_of_measurement") if z else None)
        slots: list[tuple[str, float]] = []
        for slot in (z.attributes.get("timeslots") or []) if z else []:
            try:
                slots.append((str(slot["name"]), float(slot["rate"])))
            except (KeyError, TypeError, ValueError):
                continue
        return preis, k.tarif(z.attributes.get("active_timeslot") if z else None, slots)

    def _moment_rechnen(self, jetzt: float, g: Global,
                        werte: dict[str, LastWerte]) -> k.Moment | None:
        b = self.brain
        netz = b._lies(b.quelle_id(CONF_NETZ_BEZUG), jetzt).wert
        akku = b._lies(b.quelle_id(CONF_AKKU_LEISTUNG), jetzt).wert
        preis, tarif = self._preis_und_tarif(jetzt)
        pv, pv_offline = b.pv_fuer_kosten(jetzt)
        fehlt = [n for n, w in (("PV", pv), ("Netzbezug", netz),
                                ("Einspeisung", g.einspeisung), ("Akku-Leistung", akku),
                                ("Strompreis", preis)) if w is None]
        if fehlt:
            self.stand = f"keine Buchung: {', '.join(fehlt)} fehlt"
            return None
        # Ausfall sichtbar lassen, auch wenn weiter gebucht wird
        self.stand = (f"rechnet ohne {', '.join(pv_offline)} (zählt als 0 W)"
                      if pv_offline else None)
        self.tarif = tarif
        f = k.fluss(pv, netz, g.einspeisung, akku)
        # Jeder Leistungssensor nur einmal (Ankleide und Bad teilen einen Shelly)
        gesehen: set[str] = set()
        lasten: list[tuple[str, str, float | None]] = []
        for last in b.lasten:
            gruppe = k.gruppe(last.typ.schluessel)
            sensor = last.daten.get("leistung")
            if gruppe is None or not sensor or sensor in gesehen:
                continue
            gesehen.add(sensor)
            w = werte.get(last.kennung)
            lasten.append((last.kennung, gruppe, w.leistung if w else None))
        anteile, haus = k.aufteilen(f, lasten)
        pv_preis = b.haupt_regler("einspeiseverguetung") / 100
        p_akku = self.akku_preis if self.akku_preis is not None else AKKU_PREIS_STANDARD
        return k.Moment(f, {s: (gr, anteile[s]) for s, gr, _ in lasten}, haus,
                        k.Preise(netz=preis, pv=pv_preis, akku=p_akku), tarif,
                        self.akku_pv)

    # -- Ladungen ---------------------------------------------------------------

    def _ladungen(self, buchung: k.Buchung | None, werte: dict[str, LastWerte],
                  jetzt: datetime) -> None:
        ladungen = self._daten["ladungen"]
        for last in self._wallboxen():
            kennung = last.kennung
            laufend = ladungen.get(kennung)
            if laufend is not None and buchung is not None and kennung in buchung.lasten:
                k.ladung_buchen(laufend, buchung.lasten[kennung])
            w = werte.get(kennung)
            steckt = w.steckt if w else None
            if steckt is None:
                continue                       # unbekannt: nichts ändern
            if steckt and laufend is None:
                ladungen[kennung] = k.ladung_neu(jetzt.isoformat())
                self.brain.speichern()
            elif not steckt and laufend is not None:
                laufend["ende"] = jetzt.isoformat()
                self._daten["letzte"][kennung] = laufend
                ladungen[kennung] = None
                self._melden(last.name, kennung, laufend)
                self.brain.speichern()

    def _melden(self, name: str, kennung: str, l: dict[str, Any]) -> None:
        """Meldung am Ende einer Ladung (wie die alte Automation)."""
        if k.ladung_kwh(l) < 0.01:
            return                              # nur ein- und ausgesteckt
        text = (f"⚡ Gesamt: {k.ladung_kwh(l):.2f} kWh · ☀️ PV: {l['kwh_pv']:.2f} kWh · "
                f"🔋 Akku: {l['kwh_akku']:.2f} kWh · 🌙 Netz nachts: {l['kwh_nacht']:.2f} kWh · "
                f"🏠 Netz tags: {l['kwh_tag']:.2f} kWh\n💰 Kosten: {l['eur']:.2f} €")
        persistent_notification.async_create(
            self.hass, text, title=f"🚗 {name}: Ladung beendet",
            notification_id=f"{DOMAIN}_ladekosten_{kennung}")
