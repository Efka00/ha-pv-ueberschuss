"""Tagesbilanz: Wird der Hausakku heute noch voll? – rein, ohne HA.

Version 0.1.0

Changelog:
    0.1.0  2026-12-10  Erste Fassung (Idee aus Akkudoktor-EOS, entschieden
                       10.12.2026): gelerntes Verbrauchsprofil, kalibrierte
                       PV-Prognose, Spielraum bis PV-Ende, "voll um".
                       Erst nur Anzeige – noch keine Wirkung auf die Zuteilung.

DIE FRAGE
    Ein fester MinSOC (Wallbox 70 %, Entfeuchter 80 %) ist ein Ersatz für
    die eigentliche Frage: Wird der Hausakku bis zum Ende der PV trotzdem
    voll, wenn diese Last jetzt läuft? EOS beantwortet das mit einer
    Simulation über 24 h. Uns reicht eine Bilanz bis zum PV-Ende:

        Spielraum = PV, die heute noch kommt (kalibriert)
                  − Verbrauch bis zum PV-Ende (gelernt)
                  − was dem Akku bis voll fehlt

    Positiv: so viel kWh können steuerbare Lasten heute noch bekommen, und
    der Akku wird trotzdem voll. Negativ: der Akku wird nicht voll.
    "Verbrauch" ist der Grundverbrauch OHNE die Lasten des Brains
    (sensor.hausleistung_basis: ohne Auto, Pool-WP, Klimas) – der Spielraum
    ist genau das, was diese Lasten unter sich aufteilen.

VERBRAUCHSPROFIL (gelernt, wie EOS LoadAkkudoktorAdjusted)
    kWh je Stunde, getrennt nach Werktag und Wochenende. Der Tagesschnitt
    allein reicht nicht: Um 14 Uhr zählt, was bis zum Abend noch kommt.
    Lernen als gleitender Mittelwert (ALPHA): neue Stunden zählen mehr,
    ein Ausreißer (Sauna, Gäste) verschwindet nach ein paar Tagen.
    Startwert aus dem Recorder (Mittel der letzten Tage).

KALIBRIERUNG DER PV-PROGNOSE
    Ist-Ertrag des Tages geteilt durch die Prognose für den Tag, wie sie
    MORGENS stand (Referenzzeit), nicht wie sie abends nachgezogen ist –
    Fallstrick aus der Speicher-Nachladung (13.10.2026): Die Prognose wird
    tagsüber nachgezogen und liegt abends schon nah an der Wirklichkeit;
    gegen sie gemessen wirkt sie zu gut. Faktor = Median der letzten
    Tage (robust gegen einen Nebeltag), begrenzt auf GRENZEN.
    Tage mit Prognose unter MIN_PROGNOSE_KWH zählen nicht (Division durch
    fast nichts).

FORM × SUMME
    Solcast liefert Stundenwerte nur für ~ein Array (Fallstrick: absolut
    unbrauchbar). Verlässlich ist die Form: Anteil der Reststunden an der
    Tagessumme, mal die Tagessumme beider Prognosen (Dach + Carport).

FEHLWERTE
    Fehlt eine Zutat (Prognose, Akku-SOC, Verbrauchsprofil), gibt es keinen
    Spielraum (None) – nie eine geschätzte Zahl, auf die später eine
    Entscheidung baut.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any, Iterable, Mapping

WERKTAG, WOCHENENDE = "werktag", "wochenende"
TAGARTEN = (WERKTAG, WOCHENENDE)

ALPHA = 0.2                 # Gewicht einer neuen Stunde im Profil
MIN_PROGNOSE_KWH = 1.0      # darunter zählt ein Tag nicht für die Kalibrierung
GRENZEN = (0.3, 3.0)        # Vertrauensfaktor höchstens so weit daneben
TAGE_KALIBRIERUNG = 14      # so viele Tage gehen in den Median ein
MIN_TAGE = 3                # vorher kein Faktor (1.0 als Rückfall)


def tagart(tag: date) -> str:
    return WOCHENENDE if tag.weekday() >= 5 else WERKTAG


# ---- Verbrauchsprofil ------------------------------------------------------------

@dataclass
class Profil:
    """kWh je Stunde und Tagart; None = noch nicht gelernt."""

    werte: dict[str, list[float | None]] = field(
        default_factory=lambda: {t: [None] * 24 for t in TAGARTEN})

    def wert(self, art: str, stunde: int) -> float | None:
        """Gelernter Wert; sonst dieselbe Stunde der anderen Tagart (der
        Tagesverlauf ähnelt sich mehr als zwei Stunden desselben Tags)."""
        eigen = self.werte[art][stunde]
        if eigen is not None:
            return eigen
        anders = WOCHENENDE if art == WERKTAG else WERKTAG
        return self.werte[anders][stunde]

    def lernen(self, art: str, stunde: int, kwh: float, alpha: float = ALPHA) -> None:
        alt = self.werte[art][stunde]
        self.werte[art][stunde] = kwh if alt is None else alt + alpha * (kwh - alt)

    @property
    def gelernt(self) -> int:
        """Anzahl gelernter Stunden (0..48) – Fortschritt fürs Dashboard."""
        return sum(v is not None for t in TAGARTEN for v in self.werte[t])

    def als_dict(self) -> dict[str, list[float | None]]:
        return {t: list(self.werte[t]) for t in TAGARTEN}

    @staticmethod
    def aus_dict(d: Mapping[str, Any] | None) -> Profil:
        p = Profil()
        for t in TAGARTEN:
            liste = (d or {}).get(t)
            if isinstance(liste, list) and len(liste) == 24:
                p.werte[t] = [None if v is None else float(v) for v in liste]
        return p


def profil_aus_verlauf(stunden: Iterable[tuple[datetime, float]]) -> Profil:
    """Startwert aus dem Recorder: Mittel je Tagart und Stunde.
    ``stunden``: (Beginn der Stunde, lokal; kWh in dieser Stunde)."""
    summe: dict[tuple[str, int], list[float]] = {}
    for beginn, kwh in stunden:
        if kwh is None or kwh < 0:
            continue
        summe.setdefault((tagart(beginn.date()), beginn.hour), []).append(kwh)
    p = Profil()
    for (art, stunde), liste in summe.items():
        p.werte[art][stunde] = sum(liste) / len(liste)
    return p


# ---- Kalibrierung ------------------------------------------------------------------

def vertrauen(tage: Iterable[tuple[float | None, float | None]]) -> float | None:
    """Median von Ist / Prognose über die übergebenen Tage (Prognose zur
    Referenzzeit). None, solange zu wenige brauchbare Tage vorliegen."""
    quoten = [ist / prog for prog, ist in tage
              if prog is not None and ist is not None and prog >= MIN_PROGNOSE_KWH]
    if len(quoten) < MIN_TAGE:
        return None
    return min(GRENZEN[1], max(GRENZEN[0], median(quoten[-TAGE_KALIBRIERUNG:])))


# ---- Reststunden -----------------------------------------------------------------

def _anteil_rest(jetzt: datetime) -> float:
    """Welcher Anteil der laufenden Stunde noch kommt."""
    return 1.0 - (jetzt.minute * 60 + jetzt.second) / 3600.0


def pv_reststunden(stunden: list[tuple[int, float]], gesamt: float | None,
                   zusatz: float | None, jetzt: datetime) -> list[tuple[int, float]] | None:
    """PV je Reststunde heute (kWh, unkalibriert): Form × Tagessumme.
    ``stunden``: (Stunde, Schätzwert) aus detailedHourly. None ohne Prognose."""
    if gesamt is None or not stunden:
        return None
    alle = sum(k for _, k in stunden)
    if alle <= 0:
        return []
    summe = gesamt + (zusatz or 0.0)
    rest: list[tuple[int, float]] = []
    for h, k in sorted(stunden):
        if h < jetzt.hour or k <= 0:
            continue
        anteil = _anteil_rest(jetzt) if h == jetzt.hour else 1.0
        rest.append((h, k / alle * summe * anteil))
    return rest


def verbrauch_reststunden(profil: Profil, jetzt: datetime,
                          bis_stunde: int) -> list[tuple[int, float]] | None:
    """Verbrauch je Stunde von jetzt bis zum Ende von ``bis_stunde``.
    None, wenn für eine dieser Stunden nichts gelernt ist."""
    art = tagart(jetzt.date())
    rest: list[tuple[int, float]] = []
    for h in range(jetzt.hour, bis_stunde + 1):
        wert = profil.wert(art, h)
        if wert is None:
            return None
        anteil = _anteil_rest(jetzt) if h == jetzt.hour else 1.0
        rest.append((h, wert * anteil))
    return rest


# ---- Bilanz ------------------------------------------------------------------------

@dataclass(frozen=True)
class Bilanz:
    pv_rest: float | None          # kWh, kalibriert
    verbrauch_rest: float | None   # kWh bis PV-Ende
    akku_fehlt: float | None       # kWh bis voll
    spielraum: float | None        # kWh
    voll_um: datetime | None       # wann der Akku voll wäre (ohne Lasten des Brains)
    pv_ende: datetime | None       # Ende der letzten Stunde mit PV


def bilanz(pv: list[tuple[int, float]] | None, profil: Profil, soc: float | None,
           kapazitaet_kwh: float, faktor: float, jetzt: datetime) -> Bilanz:
    """Spielraum bis zum PV-Ende (siehe Kopf)."""
    akku_fehlt = (None if soc is None
                  else max(0.0, (100.0 - soc) / 100.0 * kapazitaet_kwh))
    if pv is None:
        return Bilanz(None, None, akku_fehlt, None, None, None)
    tag_beginn = jetzt.replace(minute=0, second=0, microsecond=0)
    if not pv:
        # PV für heute vorbei: kein Verbrauch mehr "bis PV-Ende"
        voll = jetzt if akku_fehlt == 0 else None
        return Bilanz(0.0, 0.0, akku_fehlt,
                      None if akku_fehlt is None else -akku_fehlt, voll, None)
    letzte = max(h for h, _ in pv)
    pv_ende = tag_beginn.replace(hour=letzte) + timedelta(hours=1)
    last = verbrauch_reststunden(profil, jetzt, letzte)
    pv_kal = [(h, k * faktor) for h, k in pv]
    pv_rest = sum(k for _, k in pv_kal)
    if last is None:
        return Bilanz(pv_rest, None, akku_fehlt, None, None, pv_ende)
    verbrauch = sum(k for _, k in last)
    spielraum = None if akku_fehlt is None else pv_rest - verbrauch - akku_fehlt
    return Bilanz(pv_rest, verbrauch, akku_fehlt, spielraum,
                  _voll_um(pv_kal, last, akku_fehlt, kapazitaet_kwh, jetzt), pv_ende)


def _voll_um(pv: list[tuple[int, float]], last: list[tuple[int, float]],
             fehlt: float | None, kapazitaet_kwh: float,
             jetzt: datetime) -> datetime | None:
    """Stunde für Stunde: Überschuss füllt den Akku, Unterdeckung leert
    ihn (höchstens bis leer). Innerhalb der Stunde linear verteilt.
    None = wird heute nicht voll (oder SOC unbekannt)."""
    if fehlt is None:
        return None
    if fehlt <= 0:
        return jetzt
    pv_je = dict(pv)
    beginn_tag = jetzt.replace(minute=0, second=0, microsecond=0)
    for h, verbrauch in last:
        netto = pv_je.get(h, 0.0) - verbrauch
        if netto <= 0:
            fehlt = min(kapazitaet_kwh, fehlt - netto)   # Akku deckt den Verbrauch
            continue
        start = jetzt if h == jetzt.hour else beginn_tag.replace(hour=h)
        dauer = (beginn_tag.replace(hour=h) + timedelta(hours=1)) - start
        if netto >= fehlt:
            return start + dauer * (fehlt / netto)
        fehlt -= netto
    return None
