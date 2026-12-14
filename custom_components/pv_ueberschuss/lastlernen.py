"""Leistung einer Last lernen – rein, ohne Home Assistant.

Version 0.1.0

Changelog:
    0.1.0  2026-12-14  Erste Fassung. Die Einschaltschwelle einer Last ist
                       nicht mehr ein Handwert, sondern gelernte Leistung
                       plus 10 % (Wunsch Martin 14.12.2026).

WARUM
    "Einschalten ab" war eine Krücke: ein Handwert, der mit der Leistung,
    die man beim Anlegen einträgt (Nennleistung), nichts zu tun hatte.
    Beim Entfeuchter standen 300 W Nennleistung und 350 W Schwelle – im
    Betrieb zieht er 320–345 W. Wer die Leistung kennt, kennt auch die
    Schwelle: so viel Überschuss, wie das Gerät zieht, plus Aufschlag.

WAS GELERNT WIRD
    Messwerte des Leistungssensors, solange die Last läuft – aber nur:
    * im Modus Automatik und vom Brain freigegeben. Handbetrieb zählt nie
      (Martin heizt im Winter von Hand mit hohem Sollwert, das zieht mehr).
    * nach der Anlaufzeit des Gerätetyps (Klima: Kompressor zieht erst nach
      einigen Minuten; Pumpe: Anlaufspitze bis 490 W).
    * Werte über einem Drittel des Bezugswerts (gelernte oder eingetragene
      Leistung). Darunter läuft nur der Lüfter bzw. der Kompressor steht.
    * bei gemeinsamem Sensor (Ankleide + Bad an einem Shelly) nur, wenn
      die andere Last nicht läuft – sonst misst man die Summe.
    Das entscheidet brain.py; hier liegt nur, was mit den Werten passiert.

WELCHER WERT
    Das 80-%-Quantil der letzten Messwerte, nicht der Mittelwert. Klimas
    und die Pool-Wärmepumpe regeln herunter: direkt nach dem Start ziehen
    sie am meisten, später weniger. Die Schwelle muss den Start tragen.
    Bei gleichmäßigen Geräten (Entfeuchter, Pumpe) sind Quantil und
    Mittelwert ohnehin fast gleich.

    Gelernt gilt erst ab MIN_PROBEN (30 Minuten Laufzeit im 30-s-Takt).
    Bis dahin gilt die eingetragene Leistung.

SCHWELLE
    Einschalten ab = Leistung × (1 + AUFSCHLAG), auf 10 W gerundet.
    Kein Mindestaufschlag in Watt (entschieden 14.12.2026).
"""

from __future__ import annotations

from collections.abc import Iterable
import math

AUFSCHLAG = 0.10
QUANTIL = 0.8
MIN_PROBEN = 60          # 30 min Laufzeit bei einer Probe je 30 s
MAX_PROBEN = 720         # ~6 h Laufzeit; ältere Werte fallen heraus
PROBE_ABSTAND_S = 30     # höchstens eine Probe je Last und Schlüssel so oft
LEERLAUF_ANTEIL = 1 / 3  # darunter: Lüfter/Leerlauf, zählt nicht


def quantil(werte: Iterable[float], q: float = QUANTIL) -> float | None:
    """q-Quantil mit linearer Interpolation; None ohne Werte."""
    s = sorted(werte)
    if not s:
        return None
    pos = (len(s) - 1) * q
    unten = math.floor(pos)
    oben = min(unten + 1, len(s) - 1)
    return s[unten] + (s[oben] - s[unten]) * (pos - unten)


def schwelle(leistung: float) -> float:
    """Einschalten ab: Leistung plus Aufschlag, auf 10 W gerundet."""
    return round(leistung * (1 + AUFSCHLAG) / 10) * 10


def zaehlt(wert: float, bezug: float) -> bool:
    """Gehört der Messwert zum Betrieb (nicht Leerlauf/Lüfter)?"""
    return wert > 0 and wert >= bezug * LEERLAUF_ANTEIL


class Lerner:
    """Messwerte je Schlüssel (Last, bei Klimas Last + Betriebsart).

    ``daten`` ist das Dict im Speicher des Brains ({schluessel: [W, ...]});
    es wird direkt verändert, damit der Brain es nur noch speichern muss.
    """

    def __init__(self, daten: dict[str, list[int]]) -> None:
        self.daten = daten

    def probe(self, schluessel: str, wert: float, bezug: float) -> bool:
        """Messwert aufnehmen, wenn er zum Betrieb gehört. True = aufgenommen."""
        if not zaehlt(wert, bezug):
            return False
        liste = self.daten.setdefault(schluessel, [])
        liste.append(int(round(wert)))
        if len(liste) > MAX_PROBEN:
            del liste[: len(liste) - MAX_PROBEN]
        return True

    def anzahl(self, schluessel: str) -> int:
        return len(self.daten.get(schluessel, ()))

    def gelernt(self, schluessel: str) -> float | None:
        """Gelernte Leistung (80-%-Quantil) oder None, solange zu wenig da ist."""
        liste = self.daten.get(schluessel, ())
        if len(liste) < MIN_PROBEN:
            return None
        wert = quantil(liste)
        return None if wert is None else round(wert, 1)
