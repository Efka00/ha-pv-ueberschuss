"""Tagesbilanz: Wird der Hausakku heute noch voll? – rein, ohne HA.

Version 0.5.0

Changelog:
    0.1.0  2026-12-10  Erste Fassung (Idee aus Akkudoktor-EOS, entschieden
                       10.12.2026): gelerntes Verbrauchsprofil, kalibrierte
                       PV-Prognose, Spielraum bis PV-Ende, "voll um".
                       Erst nur Anzeige – noch keine Wirkung auf die Zuteilung.
    0.2.0  2026-12-10  Kalibrierung zieht nach pvlernen.py um (Faktor je
                       Vorlaufzeit statt eines Tagesfaktors gegen den
                       Morgenwert – der wertete nachmittags doppelt ab).
                       bilanz() bekommt die PV schon korrigiert.
    0.3.0  2026-12-14  Dynamischer MinSOC: reserve() und minsoc_frei() (siehe
                       DYNAMISCHER MINSOC). Die Bilanz wirkt jetzt auf die
                       Zuteilung.
    0.4.0  2026-12-16  grundverbrauch(): Hausverbrauch minus alle Lasten des
                       Brains (ersetzt den Template-Helfer
                       sensor.hausleistung_basis).
    0.5.0  2026-12-16  "Voll um" für die Anzeige (1.0.1): voll_seit() hält
                       den Zeitpunkt fest, an dem der Akku voll wurde (statt
                       jede Minute "jetzt"), voll_stand() sagt in Worten,
                       warum keine Uhrzeit dasteht.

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

PV-PROGNOSE
    Kommt schon korrigiert herein (pvlernen.py: Archiv der ausgegebenen
    Prognosen, Faktor je Vorlaufzeit, Nowcast, Schattenbetrieb).

FEHLWERTE
    Fehlt eine Zutat (Prognose, Akku-SOC, Verbrauchsprofil), gibt es keinen
    Spielraum (None) – nie eine geschätzte Zahl, auf die später eine
    Entscheidung baut.

DYNAMISCHER MINSOC (seit 0.3.0, entschieden 14.12.2026)
    Liegt der Hausakku unter dem MinSOC einer Last, darf sie trotzdem
    einschalten, wenn der Spielraum über einer Reserve liegt: Der Akku wird
    bis PV-Ende auch dann voll. Gilt für alle Lasten, auch die Wallbox.

    Reserve = gelernter Prognosefehler (kWh je Stunde, pvlernen.py) × Stunden
    bis PV-Ende, mindestens RESERVE_MIN_KWH. Solange der Fehler nicht gelernt
    ist: RESERVE_OHNE_FEHLER des PV-Rests. Wieder gesperrt wird erst, wenn der
    Spielraum unter die Hälfte der Reserve fällt (kein Pendeln).

    WARUM DAS AUTO DEM AKKU NICHT ALLES NIMMT (Frage Martin 14.12.2026)
    Der Spielraum wird jede Minute neu gerechnet. Lädt das Auto, sinkt der
    PV-Rest, während der Akku nicht voller wird – der Spielraum sinkt genau
    um das, was ins Auto ging. Ist das Budget (Spielraum − Reserve) weg,
    schließt das Gate wieder; der Rest geht in den Akku. Doppelt gezählt
    wird nichts, weil der gelernte Verbrauch die Lasten des Brains nicht
    enthält (sensor.hausleistung_basis).

"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Iterable, Mapping

WERKTAG, WOCHENENDE = "werktag", "wochenende"
TAGARTEN = (WERKTAG, WOCHENENDE)

ALPHA = 0.2                 # Gewicht einer neuen Stunde im Profil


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


# ---- Reststunden -----------------------------------------------------------------

def _anteil_rest(jetzt: datetime) -> float:
    """Welcher Anteil der laufenden Stunde noch kommt."""
    return 1.0 - (jetzt.minute * 60 + jetzt.second) / 3600.0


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
           kapazitaet_kwh: float, jetzt: datetime) -> Bilanz:
    """Spielraum bis zum PV-Ende (siehe Kopf). ``pv``: korrigierte kWh je
    Reststunde heute, die laufende Stunde schon anteilig; None = keine
    Prognose."""
    akku_fehlt = (None if soc is None
                  else max(0.0, (100.0 - soc) / 100.0 * kapazitaet_kwh))
    if pv is None:
        return Bilanz(None, None, akku_fehlt, None, None, None)
    tag_beginn = jetzt.replace(minute=0, second=0, microsecond=0)
    if not any(k > 0 for _, k in pv):
        # PV für heute vorbei: kein Verbrauch mehr "bis PV-Ende"
        voll = jetzt if akku_fehlt == 0 else None
        return Bilanz(0.0, 0.0, akku_fehlt,
                      None if akku_fehlt is None else -akku_fehlt, voll, None)
    letzte = max(h for h, k in pv if k > 0)
    pv_ende = tag_beginn.replace(hour=letzte) + timedelta(hours=1)
    last = verbrauch_reststunden(profil, jetzt, letzte)
    pv_kal = [(h, k) for h, k in pv if k > 0]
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


# ---- "Voll um" für die Anzeige (seit 0.5.0) -------------------------------------
#
# WARUM: bilanz().voll_um ist bei vollem Akku "jetzt" – der Sensor schrieb
# dann jede Minute einen neuen Zeitstempel in den Verlauf. Und "unbekannt"
# hieß mal "wird heute nicht voll", mal "Wert fehlt". Ein Zeitstempel-
# Sensor kann keinen Text zeigen, daher das Attribut "stand".

# Erst unter 99 % SOC gilt der Akku wieder als "nicht voll": Der Kostal
# pendelt nach der Vollladung zwischen 99 und 100 % – ohne diese Schwelle
# finge "voll seit" bei jedem Pendeln neu an.
VOLL_TOLERANZ_SOC = 1.0


def voll_seit(bisher: datetime | None, soc: float | None,
              jetzt: datetime) -> datetime | None:
    """Seit wann der Akku voll ist. ``bisher``: der gemerkte Zeitpunkt.

    SOC unbekannt: nichts ändern (ein fehlender Wert heißt nicht "leer")."""
    if soc is None:
        return bisher
    if soc >= 100.0:
        return bisher or jetzt
    if bisher is not None and soc >= 100.0 - VOLL_TOLERANZ_SOC:
        return bisher
    return None


def _kwh_text(kwh: float) -> str:
    return f"{kwh:.1f}".replace(".", ",")


def _uhr_text(zeit: datetime, jetzt: datetime) -> str:
    if zeit.date() == jetzt.date():
        return zeit.strftime("%H:%M")
    return zeit.strftime("%d.%m. %H:%M")


def voll_stand(b: Bilanz | None, seit: datetime | None, jetzt: datetime) -> str:
    """Der Stand von "Hausakku voll um" in Worten (Attribut ``stand``)."""
    if seit is not None:
        return f"voll seit {_uhr_text(seit, jetzt)}"
    if b is None:
        return "noch nicht gerechnet"
    if b.akku_fehlt is None:
        return "Wert fehlt: Ladestand (SOC)"
    if b.voll_um is not None:
        return f"wird voll um {_uhr_text(b.voll_um, jetzt)}"
    if b.pv_rest is None:
        return "Wert fehlt: PV-Prognose"
    if b.verbrauch_rest is None:
        return "Wert fehlt: Verbrauchsprofil"
    return f"wird heute nicht voll (es fehlen {_kwh_text(b.akku_fehlt)} kWh)"


# ---- Dynamischer MinSOC (seit 0.3.0) ------------------------------------------

RESERVE_MIN_KWH = 1.0
RESERVE_OHNE_FEHLER = 0.3      # Anteil des PV-Rests, solange kein Fehler gelernt ist


def reserve(fehler_kwh_h: float | None, pv_rest: float | None,
            pv_ende: datetime | None, jetzt: datetime) -> float:
    """Sicherheitsabstand in kWh (siehe DYNAMISCHER MINSOC)."""
    if fehler_kwh_h is None:
        return max(RESERVE_MIN_KWH, RESERVE_OHNE_FEHLER * (pv_rest or 0.0))
    stunden = 0.0 if pv_ende is None else max(0.0, (pv_ende - jetzt).total_seconds() / 3600)
    return max(RESERVE_MIN_KWH, fehler_kwh_h * stunden)


def minsoc_frei(spielraum: float | None, reserve_kwh: float, war_frei: bool) -> bool:
    """Darf eine Last unter ihrem MinSOC einschalten bzw. weiterlaufen?
    Öffnen ab der Reserve, schließen erst unter der halben Reserve."""
    if spielraum is None:
        return False
    return spielraum >= (reserve_kwh / 2 if war_frei else reserve_kwh)


# ---- Grundverbrauch (seit 0.4.0) ---------------------------------------------------
#
# Alle Lasten des Brains fallen IMMER heraus, egal ob auf Überschuss oder
# von Hand (entschieden 16.12.2026): Auto, Pool-WP und Klimas sind so groß,
# dass sie das gelernte Profil verzerren würden – einmal von Hand geheizt,
# und die Nachladung rechnete wochenlang mit zu viel Verbrauch. Das Profil
# ist der Verbrauch des Hauses OHNE die steuerbaren Lasten.
# Vorher (Template-Helfer): Auto, Pool-WP und Klimas abgezogen, Pool-Pumpe
# und Entfeuchter nicht – jetzt einheitlich alle.

def grundverbrauch(haus_w: float | None,
                   lasten: list[tuple[str, float | None]]) -> float | None:
    """Hausverbrauch minus die Lasten ``(sensor, leistung_w)``.

    Teilen sich Lasten einen Sensor (Klima Ankleide und Bad an einem
    Shelly), zählt er einmal. Fehlt die Leistung einer Last, zählt sie 0.
    Nie unter 0 (Messzeitpunkte der Sensoren laufen leicht auseinander)."""
    if haus_w is None:
        return None
    abzug: dict[str, float] = {}
    for sensor, leistung in lasten:
        if leistung is not None:
            abzug[sensor] = max(leistung, 0.0)
    return max(haus_w - sum(abzug.values()), 0.0)
