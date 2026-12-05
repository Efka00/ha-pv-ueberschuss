"""Ladeplanung des Autos – rein, ohne Home Assistant.

Version 0.1.0

Changelog:
    0.1.0  2026-12-05  Port der AppDaemon-App ev_minsoc_planer 1.7 und der
                       Automation ev1_soc_einstellen in die Integration.
                       Statt zwei Läufen (01:00 / 23:00) und Helfern, die
                       hin- und hergeschrieben werden: eine Tagesgrundlage
                       je Tag und Vorränge, die die Tageswerte nie anfassen.

WAS DER PLANER ENTSCHEIDET (unverändert gegenüber der App)
    Schicht aus dem Kalender, führender Code gewinnt: U > SRB > S > F > Frei.
        U    Urlaub          -> wie Frei
        SRB  Spät + Rufber.  -> hoher Puffer, PV-gekoppelt (srb_max..srb_min)
                                Sa/So nur Bereitschaft: fest srb_we
        S    Spätschicht     -> PV-gekoppelt (spaet_max..spaet_min)
        F    Frühschicht     -> fest (PV hilft vor der Abfahrt nicht)
        Frei                 -> fest
    PV-Kopplung: Es zählt nur die PV vor dem Fensterende (13 Uhr), denn
    nur bis dahin kann das Auto vor der Spätschicht laden. Viel Sonne ->
    unterer Wert, wenig Sonne -> oberer Wert, linear dazwischen.
    Wintermodus (Sep–März, eigener Master): Nachtziel mindestens
    Winter-Untergrenze – eine UNTERGRENZE, höhere Schichtwerte bleiben.
    Spätschicht (Speicher-Support) und Hausakku-Gate "sonnig": nur an
    echten Spät-Fahrtagen (S, SRB werktags) und nur, wenn nachmittags
    genug PV kommt, damit der Hausakku trotzdem voll wird.

TAGESGRUNDLAGE (neu, WARUM)
    Die App rechnete in zwei Läufen und schrieb Helfer; die Automation
    kopierte um 00:00 den Plan in MinSOC_EV und schrieb um 05:00 zurück.
    Jede dieser Kopien konnte vergessen werden oder den falschen Tag
    treffen (Fallstrick Mitternachts-Rollover beim Speicher).
    Jetzt gibt es je Tag eine Grundlage: Schicht, Wochenende, PV vor und
    nach dem Fensterende. Daraus werden die Prozentwerte bei JEDEM Lesen
    aus den aktuellen Reglern gerechnet – ein verstellter Regler wirkt
    sofort, ohne neuen Planlauf.
    * Für morgen wird die Grundlage laufend nachgeführt (Vorschau).
    * Ab 00:00 gilt sie für heute und bleibt stehen. Das entspricht dem
      Abendlauf der App: entschieden wird mit der letzten Prognose des
      Vortags, nicht mit einer, die um Mitternacht den Tag wechselt.
    * Ausnahme Vormittags-Abgleich (10:00): Die Nachmittags-PV wird gegen
      die Prognose für heute nachgezogen (App 1.5 tat das fürs Gate, hier
      gilt es für Gate und Spätschicht gleich – eine Grundlage, eine
      Wahrheit).

VORRÄNGE STATT UMSCHREIBEN (entschieden 05.12.2026, wie Vollladen)
    Die eingestellten Tageswerte (MinSOC/MaxSOC des Autos, Hausakku-Gate)
    werden nie verändert. Im Nachtfenster gilt der HÖHERE Wert aus
    Tages-MinSOC und Nachtziel; Octopus-Nacht wirkt im Fenster wie
    Vollladen (100/110). Außerhalb des Fensters gelten wieder die
    Tageswerte – es gibt nichts zurückzuschreiben.

FEHLWERTE
    Fehlt die Prognose, gibt es keinen PV-Rabatt (oberer Wert, sicher)
    und keine Spätschicht / kein sonniges Gate (beides braucht SICHER
    genug PV). Fehlt der Kalender, gilt Frei – wie in der App.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Iterable, Mapping

URLAUB, SRB, SPAET, FRUEH, FREI = "U", "SRB", "S", "F", "FREI"
RANG = {URLAUB: 4, SRB: 3, SPAET: 2, FRUEH: 1, FREI: 0}

# Zustände des Schicht-Sensors (Übersetzungsschlüssel: klein, hassfest)
ANZEIGE = ("urlaub", "srb", "srb_we", "spaet", "frueh", "frei")

# Sep–März: PV reicht fürs Auto kaum (App 1.7)
WINTERMONATE = (9, 10, 11, 12, 1, 2, 3)

VOLL_MINSOC, VOLL_MAXSOC = 100.0, 110.0


# ---- Schicht -------------------------------------------------------------------

def code_aus_titel(titel: str | None) -> str:
    """Führender Code des Kalendereintrags. SRB VOR S prüfen!"""
    t = (titel or "").strip().upper()
    for code in (URLAUB, SRB, SPAET, FRUEH):
        if t.startswith(code):
            return code
    return FREI


def schicht(titel: Iterable[str | None]) -> str:
    """Höchster Rang aller Einträge eines Tages; keiner = Frei.

    WARUM nicht die Kalender-Entity: Die zeigt bei mehreren gleichzeitigen
    Einträgen nur einen (z. B. "S", obwohl parallel "SRB" läuft).
    """
    best = FREI
    for t in titel:
        code = code_aus_titel(t)
        if RANG[code] > RANG[best]:
            best = code
    return best


def ist_wochenende(tag: date) -> bool:
    return tag.weekday() >= 5


def spaet_fahrt(code: str, wochenende: bool) -> bool:
    """Echte Spät-Fahrt: S, oder SRB an einem Werktag (Sa/So nur Bereitschaft)."""
    return code == SPAET or (code == SRB and not wochenende)


def anzeige(code: str, wochenende: bool) -> str:
    """Zustand des Schicht-Sensors."""
    if code == SRB and wochenende:
        return "srb_we"
    return {URLAUB: "urlaub", SRB: "srb", SPAET: "spaet", FRUEH: "frueh"}.get(code, "frei")


# ---- PV im Fenster ---------------------------------------------------------------

def _zahl(wert: Any) -> float | None:
    try:
        if wert in (None, "", "unknown", "unavailable"):
            return None
        return float(wert)
    except (TypeError, ValueError):
        return None


def _stunde(beginn: Any) -> int | None:
    if isinstance(beginn, datetime):
        return beginn.hour
    try:
        return datetime.fromisoformat(str(beginn)).hour
    except ValueError:
        return None


def stunden_aus_solcast(detail: Any) -> list[tuple[int, float]]:
    """detailedHourly (Solcast) -> [(Stunde, kWh)].

    Fremde Quelle mit Attribut – unsere Schnittstelle bleibt attributfrei.
    Nur die FORM wird genutzt (App 0.1: das Attribut enthält nur ~ein
    Array der Anlage, der Absolutwert ist unbrauchbar).
    """
    if not isinstance(detail, list):
        return []
    aus: list[tuple[int, float]] = []
    for eintrag in detail:
        if not isinstance(eintrag, Mapping):
            continue
        kwh, h = _zahl(eintrag.get("pv_estimate")), _stunde(eintrag.get("period_start"))
        if kwh is not None and h is not None:
            aus.append((h, kwh))
    return aus


def pv_fenster(stunden: list[tuple[int, float]], gesamt: float | None,
               zusatz: float | None, fenster_ende: int) -> tuple[float | None, float | None]:
    """(kWh vor, kWh ab Fensterende) des Tages.

    Anteil aus der Form (Stundenwerte) mal Tagessumme. Der Zusatz (Carport,
    Forecast.Solar, nur Tageswert) wird mit derselben Form aufgeteilt –
    Näherung, die Südausrichtung weicht leicht ab.
    Fehlt Tagessumme oder Form: (None, None).
    """
    if gesamt is None or not stunden:
        return None, None
    summe = gesamt + (zusatz or 0.0)
    alle = sum(k for _, k in stunden)
    if alle <= 0:
        return 0.0, 0.0
    vor = sum(k for h, k in stunden if h < fenster_ende) / alle * summe
    return vor, summe - vor


# ---- Werte -------------------------------------------------------------------------

@dataclass(frozen=True)
class Einstellungen:
    """Die Regler des Planers (Entities der Wallbox)."""

    frei: float = 35
    frueh: float = 50
    spaet_min: float = 40         # viel Sonne
    spaet_max: float = 55         # wenig Sonne
    srb_min: float = 60
    srb_max: float = 70
    srb_we: float = 40
    pv_wenig: float = 8           # kWh vormittags: darunter kein Rabatt
    pv_viel: float = 25           # kWh vormittags: darüber voller Rabatt
    pv_nachmittag: float = 20     # kWh nachmittags: Spätschicht / Gate sonnig
    wintermodus: bool = True
    winter_boden: float = 50


@dataclass(frozen=True)
class Grundlage:
    """Was für einen Tag feststeht (siehe TAGESGRUNDLAGE)."""

    datum: str                    # ISO
    schicht: str
    pv_vormittag: float | None
    pv_nachmittag: float | None

    @property
    def tag(self) -> date:
        return date.fromisoformat(self.datum)

    @property
    def wochenende(self) -> bool:
        return ist_wochenende(self.tag)

    def als_dict(self) -> dict[str, Any]:
        return {"datum": self.datum, "schicht": self.schicht,
                "pv_vormittag": self.pv_vormittag, "pv_nachmittag": self.pv_nachmittag}

    @staticmethod
    def aus_dict(d: Mapping[str, Any] | None) -> Grundlage | None:
        if not d or "datum" not in d:
            return None
        return Grundlage(d["datum"], d.get("schicht", FREI),
                         _zahl(d.get("pv_vormittag")), _zahl(d.get("pv_nachmittag")))


def runde5(x: float) -> int:
    """Auf 5er-Schritte (wie der alte Plan-Helfer)."""
    return int(round(x / 5.0) * 5)


def pv_abbilden(pv: float | None, bei_viel: float, bei_wenig: float,
                e: Einstellungen) -> float:
    """Linear: viel PV -> bei_viel, wenig PV -> bei_wenig. Ohne Prognose
    kein Rabatt (sichere Seite)."""
    if pv is None:
        return bei_wenig
    anteil = (pv - e.pv_wenig) / max(e.pv_viel - e.pv_wenig, 0.001)
    anteil = min(max(anteil, 0.0), 1.0)
    return bei_wenig - anteil * (bei_wenig - bei_viel)


def nachtziel(g: Grundlage, e: Einstellungen) -> tuple[int, str]:
    """Nachtziel in % und kurze Herleitung."""
    code, we = g.schicht, g.wochenende
    if code == FRUEH:
        wert, wie = e.frueh, "Frühschicht"
    elif code in (URLAUB, FREI):
        wert, wie = e.frei, "Urlaub" if code == URLAUB else "frei"
    elif code == SRB and we:
        wert, wie = e.srb_we, "Rufbereitschaft am Wochenende"
    elif code == SRB:
        wert = pv_abbilden(g.pv_vormittag, e.srb_min, e.srb_max, e)
        wie = f"Spät + Rufbereitschaft, PV bis Fensterende {_kwh(g.pv_vormittag)}"
    else:
        wert = pv_abbilden(g.pv_vormittag, e.spaet_min, e.spaet_max, e)
        wie = f"Spätschicht, PV bis Fensterende {_kwh(g.pv_vormittag)}"
    wert = runde5(wert)
    if e.wintermodus and g.tag.month in WINTERMONATE:
        boden = runde5(e.winter_boden)
        if wert < boden:
            return boden, f"{wie}: {wert} %, Winter-Untergrenze {boden} %"
    return wert, f"{wie}: {wert} %"


def nachmittag_reicht(g: Grundlage, e: Einstellungen) -> bool:
    """Spät-Fahrtag mit genug Nachmittags-PV – Grundlage für Spätschicht
    (Speicher-Support) und sonniges Hausakku-Gate.

    Nur an Spät-Fahrtagen: Bei Früh ist das Auto weg, bevor die Sonne
    liefert; an freien Tagen stünde es den ganzen Tag da und nähme dem
    Hausakku dauerhaft die PV (App 1.4).
    """
    return (spaet_fahrt(g.schicht, g.wochenende) and g.pv_nachmittag is not None
            and g.pv_nachmittag >= e.pv_nachmittag)


def _kwh(x: float | None) -> str:
    return "unbekannt" if x is None else f"{x:.1f} kWh"


# ---- Vorränge für die Wallbox --------------------------------------------------------

def grenzen(minsoc_ev: float | None, maxsoc_ev: float | None, im_fenster: bool,
            ziel: float | None, nacht_voll: bool) -> tuple[float | None, float | None]:
    """Wirksame MinSOC/MaxSOC des Autos (siehe VORRÄNGE).

    Im Nachtfenster: Octopus-Nacht -> 100/110 (lädt voll, bis das Auto
    aufhört), sonst der höhere Wert aus Tages-MinSOC und Nachtziel. Die
    Decke wird mitgezogen, falls das Nachtziel darüber läge.
    """
    if not im_fenster:
        return minsoc_ev, maxsoc_ev
    if nacht_voll:
        return VOLL_MINSOC, VOLL_MAXSOC
    if ziel is None:
        return minsoc_ev, maxsoc_ev
    neu_min = ziel if minsoc_ev is None else max(minsoc_ev, ziel)
    neu_max = maxsoc_ev if maxsoc_ev is None else max(maxsoc_ev, neu_min)
    return neu_min, neu_max


def im_fenster(uhrzeit: str, beginn: str, ende: str) -> bool:
    """Uhrzeit "HH:MM:SS" im Nachtfenster [beginn, ende) – beide nach
    Mitternacht, beginn < ende (das Fenster gehört zu EINEM Kalendertag)."""
    return beginn <= uhrzeit < ende
