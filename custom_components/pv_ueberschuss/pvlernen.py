"""Lernende Korrektur der PV-Prognose – rein, ohne Home Assistant.

Version 0.4.0

Changelog:
    0.1.0  2026-12-10  Erste Fassung, Prinzipien aus Akkudoktor-EOS
                       (PVForecastAdaptiveAkkudoktor, Apache-2.0) auf unsere
                       Prognosen (Solcast + Forecast.Solar) übertragen:
                       Archiv tatsächlich ausgegebener Prognosen, Faktor je
                       Vorlaufzeit, Nowcast für die nächsten zwei Stunden,
                       Schattenbetrieb. Eigene Umsetzung, kein EOS-Code.
    0.2.0  2026-12-16  stundenwerte -> pvprognose.anlagen_stunden; die
                       Rekonstruktion aus Stunden-Sensoren (rekonstruieren,
                       nur für Solcast nötig) entfällt – Open-Meteo zeichnet
                       seine Stundenwerte auf.
    0.3.0  2026-12-16  stand_korrektur/stand_fehler (1.0.1): in Worten, warum
                       Korrekturfaktor und Prognosefehler leer sind (Verfahren
                       "roh", noch kein Tag geprüft) – "unbekannt" allein sah
                       aus wie ein Fehler.
    0.3.1  2026-12-17  tage_mit_ist zählt nur Tage mit Ertrag (Ist ab
                       MIN_KWH). Vorher zählte die Nachtstunde 00:00 mit
                       0 kWh: Ab 01:00 stand schon der neue Tag in "PV-
                       Lerntage" (17.12.: 3 statt 2). Nur Anzeige – die
                       Faktoren zählen ihre Tage ohnehin über die Paare.
    0.4.0  2026-12-18  faktor_spaeter/stand_spaeter (1.1.1): Tag 3 bis 7
                       bekommen den Faktor der weitesten Vorlaufstufe
                       (16–48 h, "morgen"), siehe SPÄTERE TAGE.

WARUM (gefunden 10.12.2026)
    Solcast lag im Dezember morgens beim 3- bis 6-Fachen des Ist und zieht
    die Tagesprognose im Lauf des Tages kräftig nach (05.12.: 10,9 -> 5,6
    kWh, Ist 2,7). Ein einziger Tagesfaktor, gegen den Morgenwert gelernt,
    passt daher nur morgens; auf den nachgezogenen Nachmittagswert
    angewandt, wertet er doppelt ab. Die Regel aus der Speicher-Doku gilt:
    Kalibrieren gegen den Wert, auf dem die Entscheidung beruht.

ARCHIV TATSÄCHLICH AUSGEGEBENER PROGNOSEN
    Jede volle Stunde wird für jede kommende Stunde (heute und morgen)
    gemerkt, was die Prognose JETZT dafür sagt – samt Vorlaufzeit (Stunden
    zwischen Ausgabe und Zielstunde). Je Zielstunde und Vorlaufstufe eine
    Stimme, egal wie oft die Prognose sich ändert (spätere Ausgabe in
    derselben Stufe ersetzt die frühere). Dazu werden die korrigierten
    Werte EINGEFROREN gemerkt, wie sie zur Ausgabe benutzt wurden – nur so
    lässt sich später ehrlich prüfen, ob eine Korrektur geholfen hätte
    (ein nachträglich auf alte Daten gefittetes Modell prüft sich sonst
    selbst).

FAKTOR JE VORLAUFZEIT
    Summe Ist / Summe Prognose über die letzten LERNTAGE, je Stufe
    (VORLAUF_STUFEN). Summen statt Median einzelner Quoten: Im Winter sind
    die Stundenwerte klein, eine Quote aus 0,01 kWh wäre reiner Zufall.
    Erst ab MIN_PAARE Stunden und MIN_TAGE Tagen je Stufe; vorher keiner.

NOWCAST (nächste zwei Stunden)
    Was die letzten zwei vollen Stunden im Verhältnis zur kurzfristigen
    Prognose geliefert haben, gilt wahrscheinlich auch gleich: Nebel löst
    sich nicht in fünf Minuten auf. Gewicht 1 für die laufende Stunde,
    0,5 für die nächste, danach 0 – reicht nie in den nächsten Tag.

SCHATTENBETRIEB (Auswahl des Verfahrens)
    roh        – ohne Korrektur (nur solange nichts gelernt ist)
    kalibriert – Faktor je Vorlaufzeit (Grundstufe, sobald gelernt)
    nowcast    – kalibriert + Nowcast; wird erst benutzt, wenn er an
                 abgeschlossenen Tagen besser war: mindestens MIN_TAGE_PRUEF
                 Tage und MIN_PAARE_PRUEF Stunden, mittlerer Fehler um
                 MIN_VERBESSERUNG kleiner, an MIN_SIEGQUOTE der Tage besser.
    Jeder Tag zählt gleich, egal wie viele Stunden er hat.

SPÄTERE TAGE (Tag 3 bis 7, seit 0.4.0, entschieden 18.12.2026)
    Für mehr als 48 h Vorlauf lernt das Archiv nichts – es merkt nur heute
    und morgen. Bis 1.1.0 blieben Tag 3 bis 7 deshalb roh. Seit die
    Korrektur greift (17.12.: Open-Meteo im Winter gut doppelt zu hoch,
    Faktor um 0,44), stand dann "morgen 3 kWh" neben "übermorgen 11 kWh" –
    ein Sonnentag, der keiner war. Der Fehler von Open-Meteo ist vor allem
    systematisch (tiefe Sonne, Dunst, Schnee auf den Modulen), kaum eine
    Frage des Vorlaufs. Der Faktor der weitesten Stufe (16–48 h) ist daher
    die beste Schätzung, die wir haben. Kein Nowcast (der reicht nie über
    die nächsten zwei Stunden). Ist die Stufe noch nicht gelernt, bleibt
    der Tag roh – und das Attribut "stand" sagt es.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Mapping

# Vorlaufstufen in Stunden (von, bis einschließlich)
VORLAUF_STUFEN: tuple[tuple[int, int], ...] = (
    (0, 0), (1, 1), (2, 3), (4, 7), (8, 15), (16, 48))

ROH, KALIBRIERT, NOWCAST = "roh", "kalibriert", "nowcast"
VERFAHREN = (ROH, KALIBRIERT, NOWCAST)

LERNTAGE = 21
MIN_PAARE = 20                # Stunden je Stufe, bevor ein Faktor gilt
MIN_TAGE = 3                  # Tage je Stufe, bevor ein Faktor gilt
FAKTOR_GRENZEN = (0.2, 3.0)
MIN_KWH = 0.01                # Zielstunden darunter: Nacht, nicht merken
NOWCAST_STUNDEN = 2
MIN_NOWCAST_KWH = 0.05        # darunter ist die Quote Zufall

PRUEFTAGE = 7
MIN_TAGE_PRUEF = 3
MIN_PAARE_PRUEF = 32
MIN_VERBESSERUNG = 0.02
MIN_SIEGQUOTE = 0.6


def stufe(vorlauf_h: int) -> int | None:
    for i, (von, bis) in enumerate(VORLAUF_STUFEN):
        if von <= vorlauf_h <= bis:
            return i
    return None


def schluessel(t: datetime) -> str:
    """Archiv-Schlüssel einer Zielstunde: lokale volle Stunde, ohne Zeitzone."""
    return t.replace(minute=0, second=0, microsecond=0, tzinfo=None).isoformat()


# ---- Archiv -----------------------------------------------------------------------

@dataclass
class Archiv:
    # ziel ("2026-12-10T12:00:00") -> stufe ("0".."5") -> {verfahren: kWh}
    prognosen: dict[str, dict[str, dict[str, float]]] = field(default_factory=dict)
    ist: dict[str, float] = field(default_factory=dict)        # ziel -> kWh

    def merken(self, ziel: datetime, vorlauf_h: int, werte: Mapping[str, float | None]) -> None:
        s = stufe(vorlauf_h)
        if s is None or (werte.get(ROH) or 0) < MIN_KWH:
            return
        self.prognosen.setdefault(schluessel(ziel), {})[str(s)] = {
            k: round(v, 4) for k, v in werte.items() if v is not None}

    def ist_merken(self, ziel: datetime, kwh: float) -> None:
        self.ist[schluessel(ziel)] = round(max(kwh, 0.0), 4)

    def aufraeumen(self, heute: date, tage: int = LERNTAGE + 1) -> None:
        grenze = (datetime.combine(heute, datetime.min.time()) - timedelta(days=tage)).isoformat()
        self.prognosen = {z: v for z, v in self.prognosen.items() if z >= grenze}
        self.ist = {z: v for z, v in self.ist.items() if z >= grenze}

    def paare(self, verfahren: str = ROH):
        """(ziel, stufe, prognose, ist) für alle Zielstunden mit Ist."""
        for ziel, stufen in self.prognosen.items():
            ist = self.ist.get(ziel)
            if ist is None:
                continue
            for s, werte in stufen.items():
                if verfahren in werte:
                    yield ziel, int(s), werte[verfahren], ist

    @property
    def tage_mit_ist(self) -> int:
        """Tage, an denen schon PV-Ertrag gemessen ist. Nachtstunden (0 kWh)
        zählen nicht – sonst stünde ab 01:00 der neue Tag schon drin."""
        return len({z[:10] for z, kwh in self.ist.items() if kwh >= MIN_KWH})

    def als_dict(self) -> dict[str, Any]:
        return {"prognosen": self.prognosen, "ist": self.ist}

    @staticmethod
    def aus_dict(d: Mapping[str, Any] | None) -> Archiv:
        d = d or {}
        return Archiv(dict(d.get("prognosen") or {}), dict(d.get("ist") or {}))


# ---- Lernen -----------------------------------------------------------------------

def faktoren(archiv: Archiv) -> dict[int, float]:
    """Faktor je Vorlaufstufe: Summe Ist / Summe Prognose (roh)."""
    summen: dict[int, list[float]] = {}
    tage: dict[int, set[str]] = {}
    for ziel, s, prog, ist in archiv.paare(ROH):
        z = summen.setdefault(s, [0.0, 0.0, 0])
        z[0] += prog
        z[1] += ist
        z[2] += 1
        tage.setdefault(s, set()).add(ziel[:10])
    aus = {}
    for s, (prog, ist, n) in summen.items():
        if n >= MIN_PAARE and len(tage[s]) >= MIN_TAGE and prog > 0:
            aus[s] = min(FAKTOR_GRENZEN[1], max(FAKTOR_GRENZEN[0], ist / prog))
    return aus


# ---- Stand in Worten (seit 0.3.0, Attribut "stand" der Diagnose-Sensoren) ----------

def _zahl_text(wert: float, stellen: int = 2) -> str:
    return f"{wert:.{stellen}f}".replace(".", ",")


def stand_korrektur(pruefung: "Pruefung", tage_mit_ist: int, faktor: float | None) -> str:
    """Warum der Faktor der nächsten Stunde so aussieht (oder leer ist)."""
    if pruefung.verfahren == ROH or faktor is None:
        return (f"keine Korrektur, die Prognose gilt roh: noch zu wenig gelernt "
                f"(je Vorlaufzeit mindestens {MIN_TAGE} Tage und {MIN_PAARE} Stunden "
                f"mit Ist; bisher {tage_mit_ist} Tage mit Ist)")
    art = "kalibriert + Nowcast" if pruefung.verfahren == NOWCAST else "kalibriert je Vorlaufzeit"
    return f"{art}: Prognose × {_zahl_text(faktor)}"


def stand_fehler(pruefung: "Pruefung") -> str:
    """Warum der Prognosefehler je Stunde so aussieht (oder leer ist)."""
    if pruefung.verfahren == ROH:
        return "noch kein Fehler: gemessen wird erst, wenn die Korrektur kalibriert ist"
    if pruefung.fehler is None:
        return ("noch kein Tag geprüft: braucht einen abgeschlossenen Tag, an dem die "
                "Korrektur schon galt")
    tage = "1 Tag" if pruefung.tage == 1 else f"{pruefung.tage} Tage"
    return f"mittlerer Fehler über {tage} ({pruefung.verfahren})"


def faktor_spaeter(pruefung: "Pruefung", fak: Mapping[int, float]) -> float | None:
    """Faktor für Tag 3 bis 7: der der weitesten Vorlaufstufe (siehe
    SPÄTERE TAGE). None = roh lassen (nichts gelernt oder Verfahren roh)."""
    if pruefung.verfahren == ROH:
        return None
    return fak.get(len(VORLAUF_STUFEN) - 1)


def stand_spaeter(faktor: float | None) -> str:
    """Warum Tag 3 bis 7 so aussehen (Attribut "stand")."""
    von, bis = VORLAUF_STUFEN[-1]
    if faktor is None:
        return (f"roh: der Faktor für morgen (Vorlauf {von}–{bis} h) ist noch "
                f"nicht gelernt (mindestens {MIN_TAGE} Tage und {MIN_PAARE} Stunden)")
    return f"korrigiert mit dem Faktor für morgen (Vorlauf {von}–{bis} h): Prognose × {_zahl_text(faktor)}"


def nowcast(archiv: Archiv, jetzt: datetime) -> float | None:
    """Ist / kurzfristige Prognose der letzten NOWCAST_STUNDEN vollen
    Stunden. Kurzfristig = kleinste Vorlaufstufe, die es gibt."""
    beginn = jetzt.replace(minute=0, second=0, microsecond=0)
    prog = ist = 0.0
    for i in range(1, NOWCAST_STUNDEN + 1):
        ziel = schluessel(beginn - timedelta(hours=i))
        stufen = archiv.prognosen.get(ziel)
        if not stufen or ziel not in archiv.ist:
            return None
        kurz = stufen[min(stufen, key=int)]
        prog += kurz[ROH]
        ist += archiv.ist[ziel]
    if prog < MIN_NOWCAST_KWH:
        return None
    return min(FAKTOR_GRENZEN[1], max(FAKTOR_GRENZEN[0], ist / prog))


def nowcast_gewicht(vorlauf_h: int) -> float:
    return max(0.0, 1.0 - vorlauf_h / NOWCAST_STUNDEN)


def korrigiert(roh: float, vorlauf_h: int, fak: Mapping[int, float],
               jetzt_quote: float | None) -> dict[str, float | None]:
    """Alle Verfahren für eine Zielstunde (zum Einfrieren und Auswählen)."""
    s = stufe(vorlauf_h)
    f = fak.get(s) if s is not None else None
    kal = None if f is None else roh * f
    w = nowcast_gewicht(vorlauf_h)
    if jetzt_quote is None or w == 0:
        now = kal
    else:
        now = roh * ((1 - w) * (f if f is not None else 1.0) + w * jetzt_quote)
    return {ROH: roh, KALIBRIERT: kal, NOWCAST: now}


# ---- Schattenbetrieb ------------------------------------------------------------

@dataclass(frozen=True)
class Pruefung:
    verfahren: str            # gewählt
    tage: int                 # geprüfte Tage (nowcast gegen kalibriert)
    fehler: float | None      # mittlerer Fehler des gewählten Verfahrens, kWh/h


def _fehler_je_tag(archiv: Archiv, a: str, b: str, bis: date):
    """{tag: (Fehler a, Fehler b, Stunden)} – nur Stunden, die beide
    Verfahren eingefroren haben, nur abgeschlossene Tage vor ``bis``."""
    tage: dict[str, list[float]] = {}
    erste = (bis - timedelta(days=PRUEFTAGE)).isoformat()
    for ziel, stufen in archiv.prognosen.items():
        tag = ziel[:10]
        ist = archiv.ist.get(ziel)
        if ist is None or not (erste <= tag < bis.isoformat()):
            continue
        for werte in stufen.values():
            if a in werte and b in werte:
                summe = tage.setdefault(tag, [0.0, 0.0, 0])
                summe[0] += abs(werte[a] - ist)
                summe[1] += abs(werte[b] - ist)
                summe[2] += 1
    return {t: (fa / n, fb / n, n) for t, (fa, fb, n) in tage.items() if n}


def auswaehlen(archiv: Archiv, fak: Mapping[int, float], heute: date) -> Pruefung:
    """Welches Verfahren gilt (siehe SCHATTENBETRIEB)."""
    if not fak:
        return Pruefung(ROH, 0, None)
    je_tag = _fehler_je_tag(archiv, KALIBRIERT, NOWCAST, heute)
    paare = sum(n for _, _, n in je_tag.values())
    fehler_kal = (sum(k for k, _, _ in je_tag.values()) / len(je_tag)) if je_tag else None
    if len(je_tag) >= MIN_TAGE_PRUEF and paare >= MIN_PAARE_PRUEF:
        fehler_now = sum(n for _, n, _ in je_tag.values()) / len(je_tag)
        siege = sum(1 for k, n, _ in je_tag.values() if n < k) / len(je_tag)
        if (fehler_kal and fehler_now <= fehler_kal * (1 - MIN_VERBESSERUNG)
                and siege >= MIN_SIEGQUOTE):
            return Pruefung(NOWCAST, len(je_tag), fehler_now)
    return Pruefung(KALIBRIERT, len(je_tag), fehler_kal)


# ---- Startwerte aus dem Verlauf -----------------------------------------------------

def aus_ausgaben(archiv: Archiv,
                 ausgaben: list[tuple[datetime, Mapping[date, Mapping[int, float]]]]) -> None:
    """Archiv aus historischen Prognose-Ausgaben nachbauen (nur roh –
    eingefrorene Korrekturen gibt es für die Vergangenheit nicht, die
    Prüfung im Schattenbetrieb beginnt erst live).
    ``ausgaben``: (Ausgabezeit, {Tag: {Stunde: kWh}}), lokal."""
    for ausgabe, tage in ausgaben:
        beginn = ausgabe.replace(minute=0, second=0, microsecond=0)
        for tag, werte in tage.items():
            for h, kwh in werte.items():
                ziel = beginn.replace(year=tag.year, month=tag.month, day=tag.day, hour=h)
                if ziel < beginn:
                    continue
                vorlauf = int((ziel - beginn).total_seconds() // 3600)
                archiv.merken(ziel, vorlauf, {ROH: kwh})
