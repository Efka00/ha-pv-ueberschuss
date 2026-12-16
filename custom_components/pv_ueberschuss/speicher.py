"""Nachladung des Hausakkus aus dem Netz – rein, ohne Home Assistant.

Version 0.2.0

Changelog:
    0.2.0  2026-12-16  soc_prognose: SOC zum Fensterbeginn aus gelerntem
                       Verbrauch und PV, damit der Ladestart schon tagsüber
                       eine Uhrzeit hat (vorher "unbekannt", solange der Akku
                       über der unteren Bandgrenze lag).
    0.1.0  2026-12-15  Ersatz der Automation "Speicher Netzladung (00-05 Uhr)"
                       und ihrer Template-Helfer (Ziel-SOC, Band, Ladestart,
                       Morgenpuffer). Ansteuerung unverändert, Ziel neu als
                       Stundenrechnung mit gelerntem Verbrauch und gelernt
                       korrigierter PV.

ANSTEUERUNG (unverändert gegenüber der Automation, bestätigt 15.12.2026)
    Kostal Plenticore per modbus.write_register, Register 1034 = DC-Lade-
    leistung absolut, Float32, Wortfolge CDAB (niederwertiges Wort zuerst),
    NEGATIV = laden. Beispiel −2500 W -> [16384, 50460] (gegengerechnet mit
    dem Template der Automation in HA). Alle 60 s neu senden – der Wechsel-
    richter fällt nach 180 s auf seine eigene Regelung zurück. Stopp: EINMAL
    [0, 0], nur wenn wirklich geladen wurde; danach nichts mehr, der Kostal
    regelt wieder selbst. Nur bei externem Batteriemodus (Sensor = "2").

ZIEL-SOC (neu)
    Früher: Tagesverbrauch × Sicherheitsfaktor − PV-Prognose × Vertrauens-
    faktor, dazu ein Morgenpuffer bis zum geschätzten PV-Start. Jetzt Stunde
    für Stunde für den Tag nach dem Ladeende:

        Akku(t+1) = min(Kapazität, Akku(t) + PV(h) − Verbrauch(h) × SF)

    Ziel ist der KLEINSTE Akkustand zum Ladeende, mit dem der Akku bis
    Mitternacht nie unter die Reserve fällt (Min-SOC des Wechselrichters).
    Der Morgenpuffer steckt darin (die Stunden bis zur PV), ebenso, dass
    der Akku sich mittags wieder füllt. Verbrauch = gelerntes Profil der
    Tagesbilanz (ohne die Lasten des Brains – Auto, Pool, Klimas, Entfeuchter),
    PV = gelernt korrigierte Prognose (pvlernen.py). Begrenzt auf Max-SOC.

    Fehlwerte: Kein Profil -> Max-SOC (lieber zu voll). Keine PV-Prognose ->
    PV 0 (ebenso). Beides steht in der Herleitung.

BAND UND START (unverändert)
    Hysterese-Band Ziel ± Hysterese. Laden beginnt unter der unteren Grenze
    und geht bis zur oberen (kein Sägezahn am Ziel). Start so spät, dass der
    Akku zum Ladeende (04:30) fertig ist; der Rest bis 05:00 ist Puffer.
    Läuft das Laden, zählt die Startzeit nicht mehr (die schrumpfende
    Fehlmenge schöbe sie sonst nach hinten).

SOC-PROGNOSE (seit 0.2.0)
    Bis zum Fensterbeginn (00:05) Stunde für Stunde: PV lädt bis 100 %,
    der Verbrauch entlädt bis zur Reserve – darunter deckt der Wechsel-
    richter aus dem Netz, der Akku fällt nicht weiter. OHNE Sicherheits-
    faktor: Das ist nur die Anzeige des voraussichtlichen Starts. Ob und
    wann geladen wird, entscheidet im Fenster weiter der ECHTE SOC.

WINTER-VOLLLADUNG (neu, entschieden 15.12.2026)
    September bis März alle VOLLLADUNG_TAGE Tage (Regler, Standard 14) eine
    Nacht auf 100 % – der BYD kalibriert seinen SOC nur bei voll. Der Zähler
    beginnt neu, sobald der Akku 100 % erreicht, auch durch PV.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
import math
import struct

WINTERMONATE = (9, 10, 11, 12, 1, 2, 3)
VOLL_SOC = 100.0
LADEN, WEITER, STOPP = "laden", "weiter", "stopp"


# ---- Modbus-Wörter -----------------------------------------------------------------

def woerter(leistung_w: float) -> list[int]:
    """Ladeleistung (positiv, W) -> zwei Register für 1034: Float32 des
    NEGATIVEN Werts, CDAB (wie das Template der alten Automation)."""
    roh = struct.pack(">f", -float(leistung_w))
    hoch, tief = struct.unpack(">HH", roh)
    return [tief, hoch]


STOPP_WOERTER = [0, 0]


# ---- Ziel-SOC -------------------------------------------------------------------------

@dataclass(frozen=True)
class Ziel:
    soc: float                 # Ziel-SOC in %
    herleitung: str            # Klartext fürs Dashboard
    grund: str                 # "bilanz" | "reserve" | "max" | "voll" | "ohne_profil"


def _simulieren(start_kwh: float, stunden: list[tuple[float, float]],
                kap: float) -> float:
    """Tiefster Akkustand über die Stunden [(pv, verbrauch)], Laden bis voll."""
    akku = tiefst = start_kwh
    for pv, last in stunden:
        akku = min(kap, akku + pv - last)
        tiefst = min(tiefst, akku)
    return tiefst


def ziel_soc(pv: dict[int, float] | None, verbrauch: dict[int, float] | None,
             ladeende_h: float, kapazitaet_kwh: float, reserve_soc: float,
             max_soc: float, sf: float) -> Ziel:
    """Ziel-SOC zum Ladeende (siehe Kopf). ``pv``/``verbrauch``: kWh je
    Stunde des Tags (0..23); ``ladeende_h`` z. B. 4.5 für 04:30."""
    if not verbrauch:
        return Ziel(max_soc, f"Verbrauch noch nicht gelernt → Max-SOC {max_soc:.0f} %",
                    "ohne_profil")
    stunden: list[tuple[float, float]] = []
    pv_summe = last_summe = 0.0
    for h in range(int(math.floor(ladeende_h)), 24):
        anteil = 1.0 - max(0.0, ladeende_h - h)       # erste Stunde nur anteilig
        if anteil <= 0:
            continue
        p = (pv or {}).get(h, 0.0) * anteil
        v = (verbrauch.get(h) or 0.0) * sf * anteil
        stunden.append((p, v))
        pv_summe += p
        last_summe += v
    reserve = kapazitaet_kwh * reserve_soc / 100
    deckel = kapazitaet_kwh * max_soc / 100
    # Kleinster Start, bei dem der Akku nie unter die Reserve fällt.
    # Monoton im Start -> Halbierung reicht (0,01 kWh genau).
    unten, oben = reserve, kapazitaet_kwh
    if _simulieren(oben, stunden, kapazitaet_kwh) < reserve:
        start = kapazitaet_kwh                       # reicht nicht einmal voll
    else:
        for _ in range(40):
            mitte = (unten + oben) / 2
            if _simulieren(mitte, stunden, kapazitaet_kwh) >= reserve:
                oben = mitte
            else:
                unten = mitte
        start = oben
    # Runden vor dem Aufrunden: die Halbierung endet knapp ÜBER dem Wert
    soc = math.ceil(round(start / kapazitaet_kwh * 100, 3))
    if soc <= reserve_soc:
        grund = "reserve"
    elif start > deckel:
        grund = "max"
    else:
        grund = "bilanz"
    soc = min(max(soc, reserve_soc), max_soc)
    pv_txt = "PV-Prognose fehlt (0)" if pv is None else f"PV {pv_summe:.1f} kWh"
    herleitung = (f"Verbrauch {last_summe:.1f} kWh (×{sf:.2f}) − {pv_txt} ab "
                  f"{int(ladeende_h):02d}:{int(round(ladeende_h % 1 * 60)):02d} → "
                  f"{start:.1f} kWh nötig → {soc:.0f} %"
                  + {"reserve": " (Reserve)", "max": " (Max-SOC)"}.get(grund, ""))
    return Ziel(float(soc), herleitung, grund)


def band(ziel: float, hysterese: float, max_soc: float,
         voll: bool = False) -> tuple[float, float]:
    """(untere, obere) Grenze. Vollladung: bis 100 %, Start unter 100 %."""
    if voll:
        return VOLL_SOC, VOLL_SOC
    return max(ziel - hysterese, 0.0), min(ziel + hysterese, max_soc)


# ---- Startzeit und Entscheidung ------------------------------------------------------

def startzeit(soc: float, oben: float, kapazitaet_kwh: float, leistung_w: float,
              ende: datetime, fenster_beginn: datetime) -> datetime:
    """So spät, dass der Akku zum ``ende`` die obere Grenze erreicht; nie
    vor dem Fensterbeginn."""
    fehl = max(oben - soc, 0.0) / 100 * kapazitaet_kwh
    dauer = timedelta(hours=fehl / max(leistung_w / 1000, 0.1))
    return max(ende - dauer, fenster_beginn)


def soc_prognose(soc: float, scheiben: list[tuple[float, float]],
                 kapazitaet_kwh: float, reserve_soc: float) -> float:
    """SOC nach den Zeitscheiben ``(pv_kwh, verbrauch_kwh)``.

    Unter der Reserve entlädt der Akku nicht weiter. Steht er schon
    darunter (Reserve gerade erhöht), bleibt er, wo er ist."""
    kap = max(kapazitaet_kwh, 0.1)
    kwh = soc / 100 * kap
    reserve = reserve_soc / 100 * kap
    for pv, verbrauch in scheiben:
        boden = min(kwh, reserve)
        kwh = min(kap, max(boden, kwh + pv - verbrauch))
    return round(kwh / kap * 100, 1)


def entscheiden(*, aktiv: bool, im_fenster: bool, modus_ok: bool, laedt: bool,
                soc: float | None, unten: float, oben: float,
                startzeit_erreicht: bool) -> str | None:
    """Wie die alte Automation: LADEN (starten), WEITER (neu senden),
    STOPP (einmal 0), None = nichts tun."""
    if laedt:
        voll = oben >= VOLL_SOC and soc is not None and soc >= VOLL_SOC
        if (not aktiv or not im_fenster or not modus_ok or soc is None
                or soc > oben or voll):
            return STOPP
        return WEITER
    if (aktiv and im_fenster and modus_ok and soc is not None and soc < unten
            and startzeit_erreicht):
        return LADEN
    return None


# ---- Winter-Vollladung -----------------------------------------------------------------

def vollladung_faellig(letzte: date | None, heute: date, tage: float,
                       an: bool) -> bool:
    """Fällig im Winterhalbjahr, wenn die letzte Vollladung ``tage`` her ist."""
    if not an or heute.month not in WINTERMONATE:
        return False
    return letzte is None or (heute - letzte).days >= tage
