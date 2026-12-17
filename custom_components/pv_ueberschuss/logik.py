"""Zuteilungslogik (Allokator) – rein, ohne Home Assistant.

Version 0.5.0

Changelog:
    0.1.0  2026-12-04  Platzhalter.
    0.2.0  2026-12-04  Port von pv_allocator.py v2.0. Im Normalbetrieb
                       identisch. Abweichungen nur bei fehlenden Werten
                       (Fehlwert-Politik vom 04.12.2026, siehe unten) und
                       strukturell:
                       * Spätschicht-Offset je Wallbox statt global.
                       * EV-Budget je Wallbox (Kennung), nicht ein globales.
                       * Ohne Leistungssensor zählt eine Wallbox im EV-Budget
                         mit 0 W, nicht mit der Nennleistung (sonst bläht die
                         Nennleistung das Budget auf).
    0.3.0  2026-12-06  Netzbezug aus dem Überschuss herausrechnen, bevor er
                       in den Netto-Topf geht (ueberschuss_bereinigt).
                       Anlass: Nacht 05./06.12., Netzladung des Hausakkus
                       (3 kW) erschien in pv_reserve_total als 2700 W
                       Überschuss, die Wallbox startete viermal PV-Laden.
    0.3.1  2026-12-14  Reservierung beim Einschalten = LastWerte.reserve_w
                       (gelernte Leistung, lastlernen.py), sonst Nennleistung.
    0.4.0  2026-12-14  Dynamischer MinSOC: Global.minsoc_dyn_frei hebt das
                       MinSOC-Gate auf wie die Einspeisung – der Akku wird
                       laut Tagesbilanz trotzdem voll (prognose.py).
                       Gab es schon im Altsystem. Idee Martin: was aus dem
                       Netz kommt, ist kein Überschuss.
    0.5.0  2026-12-17  Vorbereitet für eine zweite Wallbox (entschieden mit
                       Martin 17.12.2026):
                       * Gezielte Verdrängung statt Greedy-Schalter: Ein
                         ladendes Auto wirft laufende niedrigere Lasten nur
                         ab, soweit der Überschuss über seinem Headroom sie
                         nicht trägt – die niedrigste zuerst. Vorher flogen
                         ALLE, auch bei 14 kW PV (3 kW gingen ins Netz).
                       * Headroom gilt für alle Autos zusammen (EV-Topf).
                         Eine zweite Wallbox darf mitladen, wenn der Topf für
                         beide mindestens 6 A einphasig hergibt.
                       * EV-Budget geteilt: Laden zwei Autos mit PV, bekommt
                         jedes die Hälfte. Vorher sah jede Box den ganzen
                         Überschuss – zusammen hätten sie ihn doppelt
                         genommen. Mit einer Wallbox rechnet alles wie bisher.
                       * Grund zeigt das Teilen ("teilt PV mit ...") und bei
                         Verdrängung, welches Auto wie viel W braucht.
                       * Nach Bedarf gewichtet (Martin 17.12.: "der weniger
                         hat, bekommt entsprechend mehr"): Über dem
                         Mindestanteil teilen die Autos nach ihrem Ladebedarf
                         bis MaxSOC (LastWerte.bedarf, bedarf_gewichte).

ABLAUF EINES ZYKLUS (wie v2.0)
    1. Netto-Topf = Überschuss (ohne Netzbezug, seit 0.3.0) + Aufnahme der
       bereits freigegebenen Lasten.
       Ein Leistungssensor, den mehrere Lasten teilen (Multisplit Ankleide/
       Bad), zählt nur einmal.
    2. ON-Pass, Priorität aufsteigend (1 = wird zuletzt abgeworfen):
       harte Gates (Startzeit, Tagesmax, fehlende Eingänge, Auto gesteckt,
       Modus, Voraussetzung), dann "läuft schon" (mit Bypass-Rückweg),
       dann MinSOC, dann Überschuss mit Einschalt-Bestätigung und
       Engage-Delay. Höchstens EINE Last schaltet pro Zyklus zu.
    2b. Gezielte Verdrängung (seit 0.5.0): lädt ein Auto (gierige Last)
       und reicht der Topf nach seinem Headroom nicht für die laufenden
       Lasten dahinter, fliegen sie, die niedrigste zuerst – nur so viele
       wie nötig.
    3. Abwurf-Pass, Priorität absteigend: bei Bezug über der Abwurfschwelle
       die niedrigste freigegebene Last – nach Ride-through und Disengage-
       Delay, höchstens EINE pro Zyklus.
    4. EV-Budget je Wallbox: ev_ist + Überschuss − ROHER Bezug (+ Offset).
       Laden zwei Autos mit PV, wird die Summe geteilt (siehe EV-TOPF).

EV-TOPF (seit 0.5.0, zweite Wallbox)
    Der Headroom ist die Reservierung ALLER Autos zusammen, nicht je Auto –
    an einer gemeinsamen 11-kW-Leitung können zwei Autos ohnehin nicht mehr
    als 11 kW ziehen. Die erste freigegebene Wallbox (höchste Priorität)
    öffnet den Topf: Sie reserviert max(Ist, Headroom). Eine weitere
    Wallbox reserviert nichts zusätzlich (nur, was beide zusammen über die
    Reservierung hinaus wirklich ziehen) und darf einschalten, wenn der Topf
    nach dem Mindestanteil der schon ladenden Autos (6 A einphasig =
    1380 W je Auto) noch ihre Einschaltschwelle hergibt – oder der
    Überschuss über dem Topf reicht, wie bei jeder anderen Last.
    Das Budget teilen sie so (Martin 17.12.: "dass beide was abbekommen",
    "der weniger hat, bekommt entsprechend mehr"): jedes Auto erst seinen
    Mindestanteil (1380 W), der Rest nach Ladebedarf bis MaxSOC in kWh.
    Beispiel 8 kW, Auto A braucht 30 kWh, Auto B 5 kWh: A 1380 + 6/7 des
    Rests ≈ 5,9 kW, B ≈ 2,1 kW. Bedarf unbekannt -> zählt wie der Schnitt
    der anderen; alle unbekannt -> gleich. Reicht es nicht für beide je
    1380 W, bekommt die Wallbox mit Vorrang alles; die andere lädt dann
    mit 6 A und fliegt bei Bezug über den normalen Abwurf.

ZEIT
    Keine Uhr hier. ``Global.jetzt`` (monotone Sekunden) und
    ``Global.uhrzeit`` ("HH:MM") kommen von außen. Ride-through, Bestätigung
    und Delays laufen über ``Zustand`` – so sind sie im Test steuerbar.

FEHLWERT-POLITIK (beschlossen 04.12.2026)
    Ein Wert ist hier None, wenn er nach der Karenz (eingaben.py) noch
    fehlt. Dann gilt je Wert:

        Überschuss, Einspeisung -> 0      (wie v2.0, sichere Richtung)
        SOC                     -> 0      (wie v2.0: sperrt, Bypass-Rückweg)
        Tagesmax                -> 99 °C  (wie v2.0: fail-open, gewollt)
        Prio                    -> 99     (Last rutscht ans Ende)
        Abwurfschwelle (aus)    -> 0      (wirft eher zu früh ab)
        Einschaltschwelle, MinSOC -> Last GESPERRT, auch wenn sie läuft
                                   (v2.0: 0 -> schaltet ohne Überschuss ein /
                                   kein Akkuschutz)
        Bezug                   -> nichts neu einschalten; laufende Lasten
                                   werden über den normalen Abwurf-Pass
                                   abgeworfen, als läge Bezug an
                                   (v2.0: 0 -> Abwurf lief nie)
        EV-Budget               -> None, sobald ein Eingang des Budgets nicht
                                   FRISCH ist (auch in der Karenz). Ein
                                   gehaltenes Budget lässt die Wallbox mit
                                   16 A weiterladen; bei None fällt die
                                   Hands-Automation auf 6 A.

GRUND-TEXTE
    Wortgleich zu v2.0 (inkl. ASCII-Umschreibung), damit das Dashboard
    dieselben Texte zeigt. Neu sind nur die Texte der Fehlwert-Politik.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math

# Phasen-Vorschau: unter 1-ph 6 A (230 V · 6 A) lohnt Laden nicht,
# ab 3-ph 6 A (690 V · 6 A) reicht es für 3-phasig.
PHASE1_MIN_W = 1380
PHASE3_MIN_W = 4140
AMPERE_MIN = 6
AMPERE_MAX = 16

# Ab dieser Leistung gilt ein gesperrtes Gerät als "läuft extern".
EXTERN_SCHWELLE_W = 50

PRIO_FEHLT = 99.0

# Lademerker des Netz-Pflichtladens (wallbox.MINSOC). Ein Auto, das gerade
# aus dem Netz lädt, teilt nicht am PV-Budget mit – seine Leistung ist kein
# Überschuss, den die andere Wallbox bekommen könnte.
MERKER_NETZ = "MinSOC"
TAGESMAX_FEHLT = 99.0     # fail-open


# ---- Eingang ----------------------------------------------------------------

@dataclass(frozen=True)
class LastKonfig:
    """Struktur einer Last (aus dem Subentry), ändert sich nicht je Zyklus."""

    kennung: str
    nominal_w: float
    modus_an: str = "Automatik"
    gierig: bool = False
    ev_budget: bool = False
    voraussetzung: str | None = None
    # None = globaler Ride-through; 0 = sofort abwerfen (wie v2.0)
    abwurf_verzoegerung: float | None = None
    # entity_id des Leistungssensors; None = Nennleistung, solange frei
    leistungssensor: str | None = None
    hat_steck_sensor: bool = False
    lademerker_speicher: str = "PVmitSpeicher"


@dataclass(frozen=True)
class LastWerte:
    """Messwerte einer Last in diesem Zyklus. None = fehlt (nach Karenz)."""

    frei_ist: bool = False          # Freigabe-Boolean steht gerade auf an
    prio: float | None = None
    modus: str | None = None
    ein: float | None = None
    aus: float | None = None
    minsoc: float | None = None
    leistung: float | None = None
    leistung_frisch: bool = True    # False = fehlt oder nur überbrückt
    startzeit: str | None = None    # "HH:MM[:SS]"; None = keine Sperre
    min_tagesmax: float | None = None
    steckt: bool | None = None
    lademerker: str | None = None
    speicher_offset: float | None = None
    # Reservierung beim Einschalten (gelernte Leistung, lastlernen.py);
    # None = Nennleistung aus dem Subentry
    reserve_w: float | None = None
    # Wallbox: Ladebedarf bis MaxSOC in kWh (Gewicht beim Teilen, seit
    # 0.5.0); None = unbekannt
    bedarf: float | None = None


@dataclass(frozen=True)
class Global:
    """Globale Messwerte und Regler. Regler sind schon aufgelöst (Ersatzwerte
    setzt brain.py), Messwerte können None sein."""

    ueberschuss: float | None = 0.0
    soc: float | None = 0.0
    bezug: float | None = 0.0
    einspeisung: float | None = 0.0
    tagesmax: float | None = None
    ueberschuss_frisch: bool = True
    bezug_frisch: bool = True
    engage_delay: float = 120.0
    disengage_delay: float = 90.0
    ev_headroom: float = 11000.0
    ev_laedt_ab: float = 300.0
    ride_through: float = 60.0
    engage_confirm: float = 60.0
    einspeise_minsoc_frei: float = 300.0
    # Tagesbilanz: Akku wird trotz Last bis PV-Ende voll (prognose.minsoc_frei)
    minsoc_dyn_frei: bool = False
    jetzt: float = 0.0              # monotone Sekunden
    uhrzeit: str = "12:00"          # "HH:MM"


@dataclass
class Zustand:
    """Was zwischen Zyklen erhalten bleibt (Timer). Lebt im Brain."""

    shed_since: dict[str, float | None] = field(default_factory=dict)
    engage_since: dict[str, float | None] = field(default_factory=dict)
    bypass_since: dict[str, float | None] = field(default_factory=dict)
    # None = noch nie: Delay sofort erfüllt (v2.0: 0.0 gegen monotonic)
    last_engage: float | None = None
    last_disengage: float | None = None


# ---- Ausgang ----------------------------------------------------------------

@dataclass(frozen=True)
class LastErgebnis:
    frei: bool
    grund: str
    prioritaet: int
    modus: str | None
    ist_w: float
    schwelle_w: float
    abwurf_bei_w: float
    min_soc: float


@dataclass(frozen=True)
class EvErgebnis:
    budget: float | None            # None = nicht verlässlich -> unavailable
    phasen: int | None
    ampere: int | None
    offset: float
    # Zwei Autos teilen den PV-Überschuss (seit 0.5.0, nur Anzeige):
    # mit wem, und der eigene Ladebedarf bis MaxSOC in kWh
    geteilt_mit: tuple[str, ...] = ()
    bedarf: float | None = None


@dataclass(frozen=True)
class Ergebnis:
    lasten: dict[str, LastErgebnis]
    ev: dict[str, EvErgebnis]
    rest: float
    topf: float
    ueberschuss: float
    soc: float
    bezug: float | None             # abwurf-reduzierter Bezug; None = fehlt
    einspeisung: float
    einspeise_frei: bool
    tagesmax: float
    freigegeben: list[str]
    fehlend: list[str]              # fehlende globale Messwerte


# ---- Hilfen -----------------------------------------------------------------

# Der Überschuss-Sensor ist (Einspeisung + Akkuladung) · 0,9 – mit diesem
# Faktor geht auch der Netzanteil einer Akkuladung ein.
FAKTOR_RESERVE = 0.9


def ueberschuss_bereinigt(ueberschuss: float, bezug: float) -> float:
    """Überschuss ohne das, was gerade aus dem Netz kommt.

    WARUM: pv_reserve_total zählt die Akkuladung als Überschuss – auch
    wenn der Akku nachts aus dem NETZ lädt (Speicher-Nachladung 00–05 Uhr,
    Nacht 05./06.12.: 2700 W "Überschuss" bei −9 W PV, Bezug 3567 W).
    Was aus dem Netz kommt, ist kein Überschuss: der Netzbezug wird mit
    demselben Faktor abgezogen, mit dem die Akkuladung eingeht.

    Im Normalbetrieb ändert sich nichts: Bei Einspeisung oder PV-Ladung
    des Akkus ist der Bezug 0. Es greift nur, wenn Überschuss und Bezug
    zugleich anliegen – genau der Fall Netzladung.

    ``bezug`` ist der Bezug OHNE gewollte Akku-Entladung (PVmitSpeicher),
    sonst würde die Spätschicht sich selbst den Überschuss wegnehmen.
    Fehlt der Bezug (unendlich), bleibt kein Überschuss (sichere Richtung).
    """
    return max(0.0, ueberschuss - FAKTOR_RESERVE * max(bezug, 0.0))


def _oder(wert: float | None, ersatz: float) -> float:
    return ersatz if wert is None else wert


def vorschau(budget: float) -> tuple[int, int]:
    """Phasen/Ampere-Vorschau OHNE Hysterese (die liegt in den Hands).

    Ampere hier für die ZIEL-Phase. Die Hands rechnen für die AKTUELLE
    Phase selbst (Fallstrick "Ampere immer für die aktuelle Phase").
    """
    if budget < PHASE1_MIN_W:
        return 0, 0
    if budget < PHASE3_MIN_W:
        return 1, max(AMPERE_MIN, min(AMPERE_MAX, int(budget / 230)))
    return 3, max(AMPERE_MIN, min(AMPERE_MAX, int(budget / 690)))


# ---- Zyklus -----------------------------------------------------------------

def _kwh(bedarf: float | None) -> str:
    """Ladebedarf für den Grund-Text ("30 kWh", unbekannt "?")."""
    return "?" if bedarf is None else "%.0f kWh" % bedarf


def bedarf_gewichte(bedarfe: list[float | None]) -> list[float]:
    """Gewichte zum Teilen zwischen Autos aus dem Ladebedarf (kWh bis
    MaxSOC). Unbekannt -> Schnitt der bekannten; alle unbekannt oder alle 0
    -> gleich. Ein volles Auto (0 kWh) bekommt nur seinen Mindestanteil.
    Summe immer > 0."""
    bekannt = [max(0.0, b) for b in bedarfe if b is not None]
    if not bekannt or sum(bekannt) <= 0:
        return [1.0] * len(bedarfe)
    schnitt = sum(bekannt) / len(bekannt)
    return [max(0.0, b) if b is not None else schnitt for b in bedarfe]


def zuteilen(lasten: list[LastKonfig], werte: dict[str, LastWerte],
             g: Global, z: Zustand) -> Ergebnis:
    """Ein Zuteilungszyklus. Verändert ``z`` (Timer)."""
    jetzt = g.jetzt
    surplus = _oder(g.ueberschuss, 0.0)
    soc = _oder(g.soc, 0.0)
    export = _oder(g.einspeisung, 0.0)
    tagesmax = _oder(g.tagesmax, TAGESMAX_FEHLT)
    bezug_fehlt = g.bezug is None
    fehlend = [name for name, wert in (
        ("ueberschuss", g.ueberschuss), ("soc", g.soc), ("bezug", g.bezug),
        ("einspeisung", g.einspeisung), ("tagesmax", g.tagesmax),
    ) if wert is None]

    # MinSOC-Bypass: wird wirklich eingespeist, darf eine Last trotz
    # SOC < MinSOC laufen – sie frisst Export statt den Akku zu leeren.
    einspeise_frei = export > g.einspeise_minsoc_frei
    # MinSOC-Gate offen: Einspeisung ODER Bilanz sagt "wird trotzdem voll"
    minsoc_offen = einspeise_frei or g.minsoc_dyn_frei

    def w(last: LastKonfig) -> LastWerte:
        return werte[last.kennung]

    def prio(last: LastKonfig) -> float:
        return _oder(w(last).prio, PRIO_FEHLT)

    def leistung(last: LastKonfig) -> float:
        if last.leistungssensor:
            return _oder(w(last).leistung, 0.0)
        return last.nominal_w if w(last).frei_ist else 0.0

    reihe = sorted(lasten, key=prio)   # stabil: Gleichstand -> Reihenfolge

    # Bezug: roh fürs EV-Budget, abwurf-reduziert für den Abwurf-Pass.
    # Gewollte Akku-Entladung fürs Auto (PVmitSpeicher) ist kein Abwurfgrund.
    offsets: dict[str, float] = {}
    for last in reihe:
        if (last.ev_budget and w(last).lademerker is not None
                and w(last).lademerker == last.lademerker_speicher):
            offsets[last.kennung] = _oder(w(last).speicher_offset, 0.0)
    bezug_roh = _oder(g.bezug, 0.0)
    if bezug_fehlt:
        bezug = math.inf     # Fehlwert: so tun, als läge Bezug an
    elif offsets:
        bezug = max(0.0, bezug_roh - sum(offsets.values()))
    else:
        bezug = bezug_roh

    # 1) Netto-Topf (nach dem Bezug, seit 0.3.0): Überschuss ohne Netzbezug
    # (ueberschuss_bereinigt), plus Aufnahme der schon freigegebenen Lasten.
    # Das EV-Budget unten bleibt beim ROHEN Überschuss – es zieht den Bezug
    # selbst schon ab, eine zweite Bereinigung zöge ihn doppelt ab.
    topf = ueberschuss_bereinigt(surplus, bezug)
    gezaehlt: set[str] = set()
    for last in reihe:
        if not w(last).frei_ist:
            continue
        if last.leistungssensor:
            if last.leistungssensor in gezaehlt:
                continue
            gezaehlt.add(last.leistungssensor)
            topf += _oder(w(last).leistung, 0.0)
        else:
            topf += last.nominal_w

    # 2) ON-Pass
    remaining = topf
    granted: dict[str, bool] = {}
    grund: dict[str, str] = {}
    engaged_this_cycle = False
    # EV-Topf (siehe Kopf): geöffnet von der ersten freigegebenen gierigen
    # Last. pool_cap = was den Autos zur Verfügung stand, pool_res = was
    # schon reserviert ist, pool_ist = was die Autos im Topf ziehen,
    # pool_n = Autos im Topf (je ein Mindestanteil).
    pool_offen = False
    pool_cap = pool_res = pool_ist = 0.0
    pool_n = 0

    for last in reihe:
        k = last.kennung
        lw = w(last)
        currently = lw.frei_ist
        mode = lw.modus
        on_thr = lw.ein
        minsoc = lw.minsoc

        prev_engage_t0 = z.engage_since.get(k)
        z.engage_since[k] = None
        prev_bypass_t0 = z.bypass_since.get(k)
        if not currently:
            z.bypass_since[k] = None

        # Startzeit-Sperre: hartes Gate, greift auch auf laufende Lasten.
        # Fehlt der Wert, keine Sperre (wie v2.0).
        gate_hm = lw.startzeit[:5] if lw.startzeit else None
        time_blocked = gate_hm is not None and g.uhrzeit < gate_hm

        # Tagesmax-Sperre: Prognose fehlt -> 99 °C -> keine Sperre (fail-open).
        tmax_thr = lw.min_tagesmax
        temp_blocked = tmax_thr is not None and tagesmax < tmax_thr

        fehlt = [name for name, wert in (("Einschalt-Schwelle", on_thr),
                                         ("MinSOC", minsoc)) if wert is None]

        # Was zum Einschalten zur Verfügung steht. Ein weiteres Auto darf
        # zusätzlich aus dem EV-Topf schöpfen: was den Autos zustand
        # (höchstens der Headroom), abzüglich je 1380 W Mindestanteil der
        # Autos, die schon drin sind.
        verfuegbar = remaining
        if last.gierig and pool_offen:
            verfuegbar = max(remaining,
                             min(pool_cap, g.ev_headroom) - pool_n * PHASE1_MIN_W)

        if time_blocked:
            ok, gr = False, "Startzeit noch nicht erreicht (ab %s)" % gate_hm
        elif temp_blocked:
            ok, gr = False, ("zu kuehl: Tagesmax %.1f C < %.1f C"
                             % (tagesmax, tmax_thr))
        elif fehlt:
            # Fehlwert-Politik: lieber gesperrt als ohne Schwelle/Akkuschutz.
            ok, gr = False, "Eingang fehlt: %s" % ", ".join(fehlt)
        elif last.hat_steck_sensor and not lw.steckt:
            ok, gr = False, "Auto abgesteckt"
        elif mode != last.modus_an:
            ok, gr = False, "Modus = %s (nicht %s)" % (mode, last.modus_an)
        elif last.voraussetzung and not granted.get(last.voraussetzung, False):
            ok, gr = False, "Vorbedingung '%s' nicht erfuellt" % last.voraussetzung
        elif currently:
            assert minsoc is not None
            # Läuft. Rückweg zum MinSOC-Bypass (v1.9): SOC unter MinSOC und
            # keine ausreichende Einspeisung -> nach Ride-through raus.
            # Jede Ausnahme braucht einen Rückweg.
            if soc < minsoc and not minsoc_offen:
                t0 = prev_bypass_t0 if prev_bypass_t0 is not None else jetzt
                z.bypass_since[k] = t0
                held = jetzt - t0
                if held < g.ride_through:
                    rest = (g.ride_through - held) / 60
                    ok, gr = True, ("SOC %.0f%% < MinSOC %.0f%% ohne Einspeisung - "
                                    "Ride-through, noch %.1f min" % (soc, minsoc, rest))
                else:
                    ok, gr = False, ("Abwurf: Einspeisung weg (%.0f W) und "
                                     "SOC %.0f%% < MinSOC %.0f%%" % (export, soc, minsoc))
            else:
                z.bypass_since[k] = None
                ok, gr = True, "laeuft (Abwurf nur ueber Netzbezug)"
        elif bezug_fehlt:
            # Fehlwert-Politik: ohne Bezug kein Abwurfsignal -> nichts Neues.
            ok, gr = False, "Bezug fehlt - kein Einschalten"
        elif soc < minsoc and not minsoc_offen:  # type: ignore[operator]
            ok, gr = False, "SOC %.0f%% < MinSOC %.0f%% (Einschalten)" % (soc, minsoc)
        elif verfuegbar >= on_thr:  # type: ignore[operator]
            # Einschalt-Bestätigung: der Überschuss muss DURCHGEHEND reichen.
            # Ein einzelner Messwert darf nie eine Last schalten (01:23-Fall).
            t0 = prev_engage_t0 if prev_engage_t0 is not None else jetzt
            z.engage_since[k] = t0
            held = jetzt - t0
            if held < g.engage_confirm:
                ok, gr = False, ("Einschalten bestaetigt sich (noch %.0f s Ueberschuss)"
                                 % (g.engage_confirm - held))
            else:
                seit = math.inf if z.last_engage is None else jetzt - z.last_engage
                wait = g.engage_delay - seit
                if engaged_this_cycle or wait > 0:
                    ok, gr = False, ("Einschalten verzoegert (Engage-Delay, noch %.1f min)"
                                     % (max(wait, 0) / 60))
                else:
                    ok, gr = True, ("Einschalten: Ueberschuss %.0f W >= %.0f W"
                                    % (verfuegbar, on_thr))
                    z.last_engage = jetzt
                    engaged_this_cycle = True
        else:
            ok, gr = False, ("Ueberschuss zu klein (%.0f W < %.0f W)"
                             % (verfuegbar, on_thr))

        granted[k] = ok
        grund[k] = gr
        if ok:
            ist = leistung(last) if currently else 0.0
            if last.gierig:
                # EV-Topf: Die erste gierige Last reserviert den Headroom
                # (neu) bzw. max(Ist, Headroom), wenn das Auto lädt. Jede
                # weitere nur, was alle Autos zusammen darüber hinaus ziehen.
                laedt = not currently or ist > g.ev_laedt_ab
                if not pool_offen:
                    pool_offen, pool_cap = True, max(remaining, 0.0)
                    res = max(ist, g.ev_headroom) if laedt else ist
                else:
                    res = max(0.0, pool_ist + ist - pool_res)
                pool_ist += ist
                pool_res += res
                pool_n += 1
                remaining -= res
            elif not currently:
                remaining -= _oder(lw.reserve_w, last.nominal_w)
            else:
                remaining -= ist

    # 2b) Gezielte Verdrängung (seit 0.5.0, ersetzt den Greedy-Schalter):
    # Die Reservierung des Autos blockiert nur NEUE Lasten dahinter; schon
    # laufende blieben sonst an und äßen dem Auto den Überschuss weg (die
    # Wallbox regelt nach dem, was am Zähler übrig ist – Bezug entsteht nie,
    # also griffe auch kein Abwurf). Darum: Lädt ein Auto und trägt der Topf
    # die laufenden Lasten dahinter nicht mehr, fliegen sie – die niedrigste
    # zuerst, nur so viele wie nötig. Bei 14 kW PV bleibt eine 3-kW-Klima
    # hinter einem 11-kW-Auto also an (Martin 17.12.2026).
    ladend = [last for last in reihe if last.gierig and granted[last.kennung]
              and leistung(last) > g.ev_laedt_ab]
    if ladend and remaining < 0:
        auto = ladend[0]
        auto_prio = prio(auto)
        for last in reversed(reihe):
            if remaining >= 0:
                break
            k = last.kennung
            if (not granted[k] or last.gierig or not w(last).frei_ist
                    or prio(last) <= auto_prio):
                continue
            # Fehlbetrag VOR dem Abwurf: so viel fehlte dem Auto, als diese
            # Last flog (seit 1.1.0 mit Namen des Autos)
            fehlt = -remaining
            granted[k] = False
            remaining += leistung(last)
            grund[k] = ("Verdraengt: Auto %s (Prio %d) braucht den Ueberschuss (fehlen %.0f W)"
                        % (auto.kennung, int(auto_prio), fehlt))

    # 3) Abwurf-Pass: niedrigste Priorität zuerst, eine Last pro Zyklus.
    # Ride-through statt Hysterese: bei Wolkenzug ist die DAUER das Problem.
    def aus(last: LastKonfig) -> float:
        return _oder(w(last).aus, 0.0)

    for last in reihe:
        if not (granted[last.kennung] and bezug > aus(last)):
            z.shed_since[last.kennung] = None

    if bezug > 0:
        for last in reversed(reihe):
            k = last.kennung
            if not granted[k]:
                continue
            off_thr = aus(last)
            if bezug <= off_thr:
                continue
            delay = (g.ride_through if last.abwurf_verzoegerung is None
                     else last.abwurf_verzoegerung)
            if delay > 0:
                t0 = z.shed_since.get(k)
                if t0 is None:
                    z.shed_since[k] = jetzt
                    grund[k] = (
                        "Bezug fehlt - Ride-through %.0f min laeuft" % (delay / 60)
                        if bezug_fehlt else
                        "Bezug %.0f W > %.0f W - Ride-through %.0f min laeuft"
                        % (bezug, off_thr, delay / 60))
                    break
                if jetzt - t0 < delay:
                    rest = (delay - (jetzt - t0)) / 60
                    grund[k] = (
                        "Bezug fehlt - Ride-through, noch %.1f min" % rest
                        if bezug_fehlt else
                        "Bezug > %.0f W - Ride-through, noch %.1f min" % (off_thr, rest))
                    break
            seit = math.inf if z.last_disengage is None else jetzt - z.last_disengage
            wait = g.disengage_delay - seit
            if wait > 0:
                grund[k] = ("Abwurf verzoegert (Disengage-Delay, noch %.1f min)"
                            % (max(wait, 0) / 60))
                break
            granted[k] = False
            z.shed_since[k] = None
            z.last_disengage = jetzt
            grund[k] = ("Abwurf: Bezug fehlt" if bezug_fehlt else
                        "Abwurf: Netzbezug %.0f W > %.0f W" % (bezug, off_thr))
            break

    # 4) EV-Budget je Wallbox (nach der Zuteilung: geteilt wird nur unter
    # Autos, die der Brain gerade freigibt). NICHT der Topf-Rest: der
    # addiert die Leistung des Autos wieder hinzu und regelt nie runter
    # (Fallstrick). Selbstkorrigierend über den ROHEN Bezug: zieht das Auto
    # aus Akku oder Netz, fällt das Budget sofort.
    def ev_frisch(last: LastKonfig) -> bool:
        return (g.ueberschuss is not None and g.ueberschuss_frisch
                and g.bezug is not None and g.bezug_frisch
                and (not last.leistungssensor
                     or (w(last).leistung is not None and w(last).leistung_frisch)))

    def ev_ist(last: LastKonfig) -> float:
        return _oder(w(last).leistung, 0.0) if last.leistungssensor else 0.0

    # Autos, die sich den PV-Überschuss teilen: freigegeben, gesteckt, nicht
    # im Netz-Pflichtladen. Reihenfolge = Priorität (Vorrang vorne).
    teilen = [last for last in reihe if last.ev_budget and granted[last.kennung]
              and (not last.hat_steck_sensor or w(last).steckt)
              and w(last).lademerker != MERKER_NETZ]
    anteil: dict[str, float | None] = {}
    if len(teilen) >= 2:
        if all(ev_frisch(last) for last in teilen):
            summe = max(0.0, surplus - bezug_roh + sum(
                ev_ist(last) + offsets.get(last.kennung, 0.0) for last in teilen))
            if summe >= len(teilen) * PHASE1_MIN_W:
                # Mindestanteil für jedes, den Rest nach Ladebedarf
                rest = summe - len(teilen) * PHASE1_MIN_W
                gew = bedarf_gewichte([w(last).bedarf for last in teilen])
                anteil = {last.kennung: PHASE1_MIN_W + rest * g_i / sum(gew)
                          for last, g_i in zip(teilen, gew)}
            else:
                # Reicht nicht für alle: Vorrang bekommt alles
                anteil = {last.kennung: (summe if i == 0 else 0.0)
                          for i, last in enumerate(teilen)}
        else:
            anteil = {last.kennung: None for last in teilen}

    ev: dict[str, EvErgebnis] = {}
    for last in reihe:
        if not last.ev_budget:
            continue
        offset = offsets.get(last.kennung, 0.0)
        if last.kennung in anteil:
            budget = anteil[last.kennung]
        elif ev_frisch(last):
            budget = max(0.0, ev_ist(last) + surplus - bezug_roh + offset)
        else:
            budget = None
        andere = tuple(o.kennung for o in teilen if o is not last) if last.kennung in anteil else ()
        if budget is None:
            ev[last.kennung] = EvErgebnis(None, None, None, offset, andere, w(last).bedarf)
            continue
        phasen, ampere = vorschau(budget)
        ev[last.kennung] = EvErgebnis(budget, phasen, ampere, offset, andere, w(last).bedarf)
        if andere:
            # Im Grund sichtbar, warum dieses Auto gerade so viel bekommt
            grund[last.kennung] += " | teilt PV mit %s: %.0f W (Bedarf %s)" % (
                ", ".join(andere), budget,
                " zu ".join(_kwh(w(o).bedarf) for o in [last, *(t for t in teilen if t is not last)]))

    # Ergebnis je Last
    ergebnisse: dict[str, LastErgebnis] = {}
    for last in reihe:
        k = last.kennung
        lw = w(last)
        ok = granted[k]
        ist_w = leistung(last)
        gr = grund[k]
        # Nur Anzeige: Brain sperrt, Gerät zieht aber Leistung (Boost,
        # Handeingriff, Nachlauf der Hands) -> Realität voranstellen.
        if not ok and ist_w > EXTERN_SCHWELLE_W:
            gr = "laeuft extern (Boost/Hand/Nachlauf) - Brain wuerde sperren: %s" % gr
        ergebnisse[k] = LastErgebnis(
            frei=ok,
            grund=gr,
            prioritaet=int(prio(last)),
            modus=lw.modus,
            ist_w=round(ist_w, 1),
            schwelle_w=round(_oder(lw.aus if lw.frei_ist else lw.ein, 0.0), 1),
            abwurf_bei_w=round(aus(last), 1),
            min_soc=_oder(lw.minsoc, 0.0),
        )

    return Ergebnis(
        lasten=ergebnisse,
        ev=ev,
        rest=remaining,
        topf=topf,
        ueberschuss=surplus,
        soc=soc,
        bezug=None if bezug_fehlt else bezug,
        einspeisung=export,
        einspeise_frei=einspeise_frei,
        tagesmax=tagesmax,
        freigegeben=[k for k, ok in granted.items() if ok],
        fehlend=fehlend,
    )
