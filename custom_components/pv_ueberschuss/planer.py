"""Ladeplaner der Wallbox: Kalender und Prognose lesen, Tagesgrundlage halten.

Version 0.1.2

Changelog:
    0.1.0  2026-12-05  Ersatz der AppDaemon-App ev_minsoc_planer und von
                       automation.ev1_soc_einstellen. Entscheidungen in
                       ladeplan.py (rein, getestet), hier nur Lesen,
                       Merken, Zeitsteuerung.
    0.1.1  2026-12-05  Kalender nicht lesbar -> nach 60 s erneut versuchen
                       (bis zu 5-mal), statt erst im 10-Minuten-Takt. Beim
                       HA-Start war der Kalender einmal noch nicht bereit.
    0.1.2  2026-12-12  "Kalender nicht lesbar" nur noch als debug, solange
                       Nachlese-Versuche offen sind; Warnung erst, wenn der
                       letzte gescheitert ist – und nur einmal, bis der
                       Kalender wieder lesbar ist. Beim HA-Start war die
                       Warnung ein Fehlalarm (Kalender lädt später).

WAS HIER PASSIERT
    * Alle 10 Minuten, bei jeder Kalenderänderung und beim Start: Kalender
      für heute und morgen lesen, die Prognose für morgen lesen.
    * Grundlage MORGEN wird jedes Mal neu geschrieben (Vorschau).
    * Grundlage HEUTE entsteht um 00:00 von selbst – es ist die Vorschau
      von gestern Abend. Danach bleibt ihre PV stehen (siehe ladeplan.py,
      TAGESGRUNDLAGE). Die Schicht von heute wird weiter aus dem Kalender
      nachgeführt: Ein Kalender fragt nach einem DATUM, er kennt keinen
      Mitternachts-Rollover wie die heute/morgen-Sensoren.
    * Fehlt die Grundlage für heute (erster Start, HA lief um Mitternacht
      nicht) oder fehlt ihre PV, wird sie mit der Prognose für HEUTE
      gebildet – das ist dann der richtige Tag.
    * Ist der Kalender nicht lesbar (z. B. kurz nach dem HA-Start noch
      nicht geladen), bleibt die letzte Schicht stehen und der Planer
      versucht es nach 60 s erneut, bis zu 5-mal; danach wieder im Takt.
      Gewarnt wird erst nach dem letzten Versuch (einmal je Störung).
    * Zur Abgleich-Zeit (10:00): Nachmittags-PV von heute gegen die
      aktuelle Prognose für heute nachziehen.

    Grundlagen liegen in den Aktordaten (Store) – sie überstehen Neustarts,
    sonst plante ein Neustart um 01:00 mit der Prognose des falschen Tags.

WIRKUNG
    Die Wallbox fragt nur: Nachtziel heute, Spätschicht heute, Hausakku-
    Gate sonnig heute. Die Master und alle Prozentwerte werden dabei live
    aus den Reglern gelesen.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from . import ladeplan as lp
from .const import (
    CONF_PROGNOSE2_HEUTE,
    CONF_PROGNOSE2_MORGEN,
    CONF_PROGNOSE_HEUTE,
    CONF_PROGNOSE_MORGEN,
    PROGNOSE_STANDARD,
)
from .eingaben import zahl

if TYPE_CHECKING:
    from .brain import Brain, Last

_LOGGER = logging.getLogger(__name__)

TAKT = timedelta(minutes=10)
START_VERZOEGERUNG_S = 20      # Kalender/Solcast sind beim HA-Start evtl. noch nicht da
NACHLESEN_S = 60               # Kalender gestört: so schnell erneut versuchen ...
NACHLESEN_MAX = 5              # ... höchstens so oft, dann wieder im Takt
SCHLUESSEL = "plaene"          # in den Aktordaten: {datum: Grundlage-Dict}


class Ladeplaner:
    """Gehört zum WallboxAktor; ohne Kalender untätig."""

    def __init__(self, hass: HomeAssistant, brain: Brain, last: Last) -> None:
        self.hass = hass
        self.brain = brain
        self.last = last
        self._abmelden: list[CALLBACK_TYPE] = []
        self._nachlesen_ab: CALLBACK_TYPE | None = None
        self._nachlesen_rest = NACHLESEN_MAX
        # Störung schon gewarnt? (einmal je Störung, nicht alle 10 min)
        self._gestoert_gemeldet = False

    # -- Konfiguration ------------------------------------------------------------

    @property
    def kalender(self) -> str | None:
        return self.last.daten.get("kalender") or None

    @property
    def aktiv(self) -> bool:
        return self.kalender is not None

    def _zeit(self, feld: str, standard: str) -> str:
        wert = self.last.daten.get(feld) or standard
        return wert if len(wert) == 8 else f"{wert}:00"[:8]

    @property
    def fenster_ende(self) -> int:
        return int(self.last.daten.get("fenster_ende") or 13)

    def _prognose_id(self, schluessel: str) -> str | None:
        d = self.brain.entry.data
        return (d[schluessel] if schluessel in d else PROGNOSE_STANDARD[schluessel]) or None

    def einstellungen(self) -> lp.Einstellungen:
        r = self.brain.regler.get(self.last.subentry_id, {})
        s = lp.Einstellungen()

        def w(schluessel: str, standard: float) -> float:
            wert = r.get(schluessel)
            return standard if wert is None else float(wert)

        return lp.Einstellungen(
            frei=w("plan_frei", s.frei), frueh=w("plan_frueh", s.frueh),
            spaet_min=w("plan_spaet_min", s.spaet_min),
            spaet_max=w("plan_spaet_max", s.spaet_max),
            srb_min=w("plan_srb_min", s.srb_min), srb_max=w("plan_srb_max", s.srb_max),
            srb_we=w("plan_srb_we", s.srb_we),
            pv_wenig=w("pv_wenig", s.pv_wenig), pv_viel=w("pv_viel", s.pv_viel),
            pv_nachmittag=w("pv_nachmittag", s.pv_nachmittag),
            wintermodus=bool(r.get("wintermodus")),
            winter_boden=w("winter_boden", s.winter_boden),
        )

    def _regler(self, schluessel: str) -> Any:
        return self.brain.regler.get(self.last.subentry_id, {}).get(schluessel)

    # -- Grundlagen ---------------------------------------------------------------

    @property
    def _plaene(self) -> dict[str, dict[str, Any]]:
        return self.brain.aktordaten.setdefault(self.last.subentry_id, {}).setdefault(
            SCHLUESSEL, {})

    def grundlage(self, tag: date) -> lp.Grundlage | None:
        if not self.aktiv:
            return None
        return lp.Grundlage.aus_dict(self._plaene.get(tag.isoformat()))

    def heute(self) -> lp.Grundlage | None:
        return self.grundlage(dt_util.now().date())

    def morgen(self) -> lp.Grundlage | None:
        return self.grundlage(dt_util.now().date() + timedelta(days=1))

    def _merken(self, g: lp.Grundlage) -> None:
        plaene = self._plaene
        if plaene.get(g.datum) == g.als_dict():
            return
        plaene[g.datum] = g.als_dict()
        # Nur heute und morgen behalten
        heute = dt_util.now().date().isoformat()
        for datum in [d for d in plaene if d < heute]:
            del plaene[datum]
        self.brain.speichern()

    # -- Fragen der Wallbox ---------------------------------------------------------

    def im_fenster(self, jetzt: datetime | None = None) -> bool:
        uhr = (jetzt or dt_util.now()).strftime("%H:%M:%S")
        return lp.im_fenster(uhr, self._zeit("nacht_beginn", "00:00:00"),
                             self._zeit("nacht_ende", "05:00:00"))

    def nachtziel(self, g: lp.Grundlage | None) -> int | None:
        return None if g is None else lp.nachtziel(g, self.einstellungen())[0]

    def nachtziel_heute(self) -> int | None:
        return self.nachtziel(self.heute())

    def nachtziel_naechstes(self) -> int | None:
        """Für die Anzeige: das Nachtziel des NÄCHSTEN Fensters – bis zum
        Fensterende das von heute, danach das von morgen."""
        jetzt = dt_util.now()
        if jetzt.strftime("%H:%M:%S") < self._zeit("nacht_ende", "05:00:00"):
            return self.nachtziel_heute()
        return self.nachtziel(self.morgen())

    def herleitung_naechste(self) -> str | None:
        jetzt = dt_util.now()
        g = (self.heute() if jetzt.strftime("%H:%M:%S") < self._zeit("nacht_ende", "05:00:00")
             else self.morgen())
        return None if g is None else lp.nachtziel(g, self.einstellungen())[1]

    def _nachmittag_reicht(self) -> bool:
        g = self.heute()
        return g is not None and lp.nachmittag_reicht(g, self.einstellungen())

    def spaetschicht(self) -> bool:
        """Speicher-Support heute: Master an UND Spät-Fahrtag mit Sonne."""
        return bool(self._regler("speicher_support")) and self._nachmittag_reicht()

    def gate_sonnig(self) -> bool:
        """Hausakku-Gate heute abgesenkt: Master an UND Spät-Fahrtag mit Sonne."""
        return bool(self._regler("gate_dynamik")) and self._nachmittag_reicht()

    def anzeige(self, g: lp.Grundlage | None) -> str | None:
        return None if g is None else lp.anzeige(g.schicht, g.wochenende)

    # -- Start/Stopp ----------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        if not self.aktiv:
            return
        self._abmelden.append(async_track_time_interval(self.hass, self._takt, TAKT))
        self._abmelden.append(async_track_state_change_event(
            self.hass, [self.kalender], self._kalender_geaendert))
        h, m, s = (int(x) for x in self._zeit("abgleich_zeit", "10:00:00").split(":"))
        self._abmelden.append(async_track_time_change(
            self.hass, self._abgleich, hour=h, minute=m, second=s))
        self._abmelden.append(async_call_later(
            self.hass, START_VERZOEGERUNG_S, self._takt))

    @callback
    def async_stop(self) -> None:
        while self._abmelden:
            self._abmelden.pop()()
        if self._nachlesen_ab is not None:
            self._nachlesen_ab()
            self._nachlesen_ab = None

    @callback
    def _kalender_geaendert(self, _event: Any) -> None:
        self.hass.async_create_task(self.async_planen(), "pv_ueberschuss Ladeplan")

    async def _takt(self, _jetzt: Any) -> None:
        await self.async_planen()

    async def _abgleich(self, _jetzt: Any) -> None:
        await self.async_planen(abgleich=True)

    # -- Planen -----------------------------------------------------------------------

    async def async_planen(self, abgleich: bool = False) -> None:
        """Grundlagen für heute und morgen auffrischen (siehe Kopf)."""
        if not self.aktiv:
            return
        heute = dt_util.now().date()
        morgen = heute + timedelta(days=1)

        # MORGEN: Vorschau, immer neu
        schicht_m = schicht_m_roh = await self._schicht(morgen)
        alt_m = self.morgen()
        if schicht_m is None:
            schicht_m = alt_m.schicht if alt_m else lp.FREI
        vor, nach = self._pv(CONF_PROGNOSE_MORGEN, CONF_PROGNOSE2_MORGEN)
        self._merken(lp.Grundlage(morgen.isoformat(), schicht_m, vor, nach))

        # HEUTE: Schicht nachführen, PV nur ergänzen bzw. abgleichen
        schicht_h = schicht_h_roh = await self._schicht(heute)
        alt_h = self.heute()
        if schicht_h is None:
            schicht_h = alt_h.schicht if alt_h else lp.FREI
        vor_h = alt_h.pv_vormittag if alt_h else None
        nach_h = alt_h.pv_nachmittag if alt_h else None
        if alt_h is None or vor_h is None or nach_h is None or abgleich:
            neu_vor, neu_nach = self._pv(CONF_PROGNOSE_HEUTE, CONF_PROGNOSE2_HEUTE)
            if vor_h is None:
                vor_h = neu_vor
            if (nach_h is None or abgleich) and neu_nach is not None:
                nach_h = neu_nach
        self._merken(lp.Grundlage(heute.isoformat(), schicht_h, vor_h, nach_h))
        self._nachlesen_planen(gestoert=schicht_m_roh is None or schicht_h_roh is None)
        # Anzeige und Wallbox sofort auf den neuen Stand
        self.brain.anstossen()

    @callback
    def _nachlesen_planen(self, gestoert: bool) -> None:
        """Kalender gestört: bald erneut lesen (begrenzt), sonst zurücksetzen."""
        if not gestoert:
            if self._gestoert_gemeldet:
                _LOGGER.info("%s: Kalender %s wieder lesbar",
                             self.last.kennung, self.kalender)
            self._gestoert_gemeldet = False
            self._nachlesen_rest = NACHLESEN_MAX
            return
        if self._nachlesen_ab is not None:
            return
        if self._nachlesen_rest > 0:
            self._nachlesen_rest -= 1
            self._nachlesen_ab = async_call_later(self.hass, NACHLESEN_S, self._nachlesen)
            return
        # Alle Nachlese-Versuche gescheitert: jetzt ist es eine echte Störung.
        if not self._gestoert_gemeldet:
            self._gestoert_gemeldet = True
            _LOGGER.warning("%s: Kalender %s nicht lesbar (auch nach %d Versuchen) – "
                            "es gilt die zuletzt bekannte Schicht",
                            self.last.kennung, self.kalender, NACHLESEN_MAX)

    async def _nachlesen(self, _jetzt: Any) -> None:
        self._nachlesen_ab = None
        await self.async_planen()

    async def _schicht(self, tag: date) -> str | None:
        """Schicht des Tages laut Kalender; None = Kalender nicht lesbar
        (dann bleibt der letzte Stand, statt fälschlich "frei" zu planen –
        App 0.6: ein falscher Parser plante Spät als Frei)."""
        beginn = dt_util.start_of_local_day(tag)
        try:
            antwort = await self.hass.services.async_call(
                "calendar", "get_events",
                {"entity_id": self.kalender, "start_date_time": beginn,
                 "end_date_time": beginn + timedelta(days=1)},
                blocking=True, return_response=True)
        except Exception as err:  # noqa: BLE001 – Kalender fehlt / Dienst gestört
            # Nur debug: Die Warnung kommt aus _nachlesen_planen, wenn auch
            # die Nachlese-Versuche scheitern (beim HA-Start normal).
            _LOGGER.debug("%s: Kalender %s nicht lesbar: %s",
                          self.last.kennung, self.kalender, err)
            return None
        termine = _termine(antwort)
        return lp.schicht(t.get("summary") for t in termine)

    def _pv(self, haupt: str, zusatz: str) -> tuple[float | None, float | None]:
        eid = self._prognose_id(haupt)
        z = self.hass.states.get(eid) if eid else None
        if z is None:
            return None, None
        stunden = lp.stunden_aus_solcast(z.attributes.get("detailedHourly"))
        eid2 = self._prognose_id(zusatz)
        z2 = self.hass.states.get(eid2) if eid2 else None
        return lp.pv_fenster(stunden, zahl(z.state), zahl(z2.state) if z2 else None,
                             self.fenster_ende)


def _termine(antwort: Any) -> list[dict[str, Any]]:
    """Erste 'events'-Liste in der Antwort, egal wie tief (App 0.6)."""
    if isinstance(antwort, dict):
        ev = antwort.get("events")
        if isinstance(ev, list):
            return [e for e in ev if isinstance(e, dict)]
        for wert in antwort.values():
            gefunden = _termine(wert)
            if gefunden:
                return gefunden
    return []
