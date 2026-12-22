"""Stromkosten: Strommix, Aufteilung auf die Verbraucher, Zähler je Zeitraum.

Version 0.2.0

Changelog:
    0.1.0  2026-12-18  Erste Fassung. Ersetzt drei Systeme in HA:
                       Ladekosten je Ladung (automation.ev_ladekosten),
                       Stromkosten nach Tarif (Tarif-Automation, 18
                       Utility-Meter, Kosten-Templates) und den Realpreis
                       (custom_templates/realpreis.jinja, Automation
                       "Akku-Einkaufspreis nachführen").
    0.2.0  2026-12-21  Autarkie und Eigenverbrauch (siehe AUTARKIE). Neue
                       Werte kwh_autark, kwh_verbrauch, kwh_eigen_kostal
                       (Vergleich: so zählt Kostal; je Gruppe),
                       kwh_pv_erzeugt, kwh_einspeisung (gesamt); PV-Anteil
                       im Akku (akku_pv_anteil), Fluss kennt PV und
                       Einspeisung, Moment den PV-Anteil im Akku.
                       Energiezähler seit Beginn im Kostenbuch.
                       WARUM: Kostal zählt Akkustrom immer als autark, auch
                       wenn der Akku nachts aus dem Netz geladen wurde
                       (21.12.: Kostal 73 %, richtig rund 30 %).

WARUM EINE RECHNUNG STATT DREI
    Die drei Systeme rechneten dieselbe Frage („was hat das gekostet?“)
    dreimal verschieden: Ladekosten mit festen Preisen nach Lademerker
    (8/17/27 ct), Stromkosten nur den Netzbezug, der Realpreis mit dem
    Strommix. Hier gibt es EINEN Strommix je Zyklus, und alle Zahlen kommen
    daraus. Entschieden mit Martin am 18.12.2026:

    * PV-Strom kostet die Einspeisevergütung (Regler, 8 ct) – das ist,
      was er beim Einspeisen gebracht hätte. Auch der Akku-Einkaufspreis
      rechnet PV-Ladung damit.
    * Gruppen ergeben sich aus den Lasten (GRUPPE_VON_TYP), Haus = Rest.
    * Ladekosten rechnen den echten Mix statt des Lademerkers.

STROMMIX (wie rp_fluss in realpreis.jinja)
    Leistungen in W, Akku NEGATIV = laden (Kostal):
        haus      = PV + Netzbezug + Akku-Entladung − Einspeisung − Akku-Ladung
        pv_haus   = min(PV, haus)
        akku_haus = min(Entladung, haus − pv_haus)
        netz_haus = haus − pv_haus − akku_haus
        netz_akku = min(Netzbezug − netz_haus, Ladung)   (Netzladung des Akkus)
        pv_akku   = Ladung − netz_akku

AUFTEILUNG (wie rp_kostenrate)
    Den Netzbezug im Haus bekommen die Lasten nach Vorrang (GRUPPEN_VORRANG:
    Auto vor Klima vor Pool …), innerhalb einer Gruppe in der Reihenfolge der
    Lasten. Was eine Last darüber hinaus braucht, kommt aus PV und Akku im
    Verhältnis pv_haus : akku_haus. Das Haus bekommt den Rest. WARUM Netz
    zuerst an die großen Lasten: Ohne Auto und Klima gäbe es den Netzbezug
    meist nicht – das Haus läuft sonst aus PV und Akku.

    Eine Last bekommt höchstens, was im Haus noch übrig ist (Messungen
    passen nie genau zusammen; sonst würde mehr verteilt als verbraucht).

ZWEI SICHTEN
    * Netzkosten (wie die Stromrechnung): nur Netzbezug × Preis. Haus =
      Netzbezug minus das, was die Lasten bekamen – also MIT der Netzladung
      des Akkus (so rechneten die alten Zähler; Attribut zeigt den Anteil).
    * Realkosten (Realpreis): jede kWh mit ihrem Preis – Netz zum Tarif,
      Akku zum Einkaufspreis, PV zur Einspeisevergütung. Die Netzladung des
      Akkus steckt hier NICHT drin, sondern im Akku-Einkaufspreis; sie kommt
      beim Entladen dort an, wo der Strom verbraucht wird.

AKKU-EINKAUFSPREIS (wie die Automation, nur je Zyklus statt je Minute)
    Mittlerer Preis des Akkuinhalts. Beim Laden:
        gespeichert = (e_netz + e_pv) × eta
        inhalt_alt  = max(inhalt − gespeichert, 0,05 kWh)
        p_neu = (inhalt_alt × p_alt + e_netz × p_netz + e_pv × p_pv)
                / (inhalt_alt + gespeichert)
    Verluste (eta) machen die gespeicherte kWh teurer. Begrenzt auf 0–80 ct.

AUTARKIE (seit 0.2.0, entschieden mit Martin am 21.12.2026)
    Wie viel des Verbrauchs wirklich aus der eigenen PV kam:
        autark    = PV direkt + Akku × PV-Anteil im Akku
        Autarkie  = autark ÷ Verbrauch      (Verbrauch = Netz + Akku + PV,
                                             ohne die Netzladung des Akkus)
    Der PV-Anteil im Akku wird gemischt wie der Einkaufspreis:
        anteil_neu = (inhalt_alt × anteil_alt + e_pv × eta)
                     / (inhalt_alt + gespeichert)
    PV-Ladung hebt ihn, Netzladung senkt ihn, Entladen ändert ihn nicht
    (der Inhalt gilt als gut gemischt). Die Verluste treffen PV- und
    Netzstrom gleich, darum kürzt sich eta im neuen Teil heraus.
    WARUM nicht die Bilanz 1 − Netzbezug ÷ Verbrauch: Nach einer Nacht mit
    Netzladung käme für den Tag eine negative Autarkie heraus, weil der
    Netzstrom heute gezählt, aber erst morgen verbraucht wird.
    Autarkie je Gruppe genauso (Auto, Klima … bekommen ihren Mix aus der
    AUFTEILUNG).

EIGENVERBRAUCH (seit 0.2.0)
    Anteil der PV-Erzeugung (Dach + Nebenanlagen), der nicht eingespeist
    wurde: (PV − Einspeisung) ÷ PV. Kostal sieht die Nebenanlagen nicht.
    PV, die in den Akku geht, zählt als Eigenverbrauch (wie üblich).

TARIF
    "nacht" = ein günstigerer Zeitslot als der teuerste (Octopus Go: GO
    00–05 Uhr), sonst "tag". Ohne Zeitslots immer "tag".

Diese Datei importiert bewusst NICHTS aus Home Assistant (Tests ohne HA).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Iterable, Sequence

# Netz-Vorrang der Gruppen (siehe AUFTEILUNG); Haus = Rest, Gesamt = Summe
GRUPPEN_VORRANG: tuple[str, ...] = ("auto", "klima", "pool", "entfeuchter", "verbraucher")
HAUS = "haus"
GESAMT = "gesamt"
ALLE_GRUPPEN: tuple[str, ...] = (*GRUPPEN_VORRANG, HAUS, GESAMT)

# Lasttyp -> Gruppe (lasttypen.LASTTYPEN). Der Hausakku ist keine Last
# (eigene Rechnung im Akku-Einkaufspreis).
GRUPPE_VON_TYP: dict[str, str] = {
    "wallbox": "auto",
    "klima": "klima",
    "pool_pumpe": "pool",
    "pool_waermepumpe": "pool",
    "entfeuchter": "entfeuchter",
    "verbraucher": "verbraucher",
    "generisch": "verbraucher",
}

ZEITRAEUME: tuple[str, ...] = ("tag", "monat", "jahr")
NACHT, TAG = "nacht", "tag"

# Längster Schritt, der gebucht wird (Takt 30 s). Eine längere Lücke (HA
# hing, Neustart) wird nur so lang gebucht – lieber eine kleine Lücke als
# den letzten Wert über Minuten fortschreiben.
MAX_SCHRITT_S = 120.0
AKKU_PREIS_MAX = 0.80        # €/kWh, wie die alte Automation (80 ct)
INHALT_MIN_KWH = 0.05        # Akku nie als ganz leer rechnen (Teilen durch 0)
ETA_MIN, ETA_MAX = 0.7, 1.0  # Wirkungsgrad des Akkus, wie die alte Automation

# Werte eines Zählers (je Gruppe und Zeitraum). Netz-kWh nach Tarif für die
# Netzkosten; netz_akku = davon in den Akku (nur Haus und Gesamt).
# Seit 0.2.0: kwh_autark/kwh_verbrauch je Gruppe (AUTARKIE), kwh_pv_erzeugt/
# kwh_einspeisung nur gesamt (EIGENVERBRAUCH). WARUM kwh_verbrauch eigens
# gezählt und nicht aus netz/akku/pv gerechnet: Monat und Jahr hatten beim
# Umstieg Startwerte nur für Netz und Kosten (Martin 21.12.: Autarkie ab
# jetzt neu zählen). So passen Zähler und Nenner immer zusammen.
WERTE: tuple[str, ...] = ("netz_eur", "real_eur", "kwh_nacht", "kwh_tag",
                          "kwh_pv", "kwh_akku", "kwh_netz_akku",
                          "kwh_autark", "kwh_verbrauch", "kwh_eigen_kostal",
                          "kwh_pv_erzeugt", "kwh_einspeisung")
# Energiezähler seit Beginn (Kostenbuch.energie, nur gesamt): für die
# Langzeitstatistik der Jahreskarte (Tagesänderung je Zähler).
ENERGIE: tuple[str, ...] = ("kwh_autark", "kwh_verbrauch", "kwh_pv_erzeugt",
                            "kwh_einspeisung")
# Unter so wenig Verbrauch bzw. PV gibt es keinen Prozentwert (kurz nach
# Mitternacht wäre er sonst Zufall).
MIN_KWH_ANTEIL = 0.01


def gruppe(typ: str) -> str | None:
    """Gruppe eines Lasttyps; None = zählt nicht als Last (Haus = Rest)."""
    return GRUPPE_VON_TYP.get(typ)


def gruppen_aus_typen(typen: Iterable[str]) -> list[str]:
    """Gruppen, die es bei diesen Lasten gibt, plus Haus und Gesamt – in
    der Reihenfolge von ALLE_GRUPPEN (für die Sensoren)."""
    da = {g for t in typen if (g := gruppe(t))}
    return [g for g in ALLE_GRUPPEN if g in da or g in (HAUS, GESAMT)]


# ---- Strommix ------------------------------------------------------------------

@dataclass(frozen=True)
class Fluss:
    """Momentane Flüsse in W (siehe STROMMIX)."""

    haus: float
    pv_haus: float
    akku_haus: float
    netz_haus: float
    netz_akku: float
    pv_akku: float
    netz: float          # gesamter Netzbezug am Zähler
    # Seit 0.2.0 (EIGENVERBRAUCH): Erzeugung und Einspeisung
    pv: float = 0.0
    einspeisung: float = 0.0


def fluss(pv: float, netz_bezug: float, einspeisung: float, akku_leistung: float) -> Fluss:
    pv = max(pv, 0.0)
    gin = max(netz_bezug, 0.0)
    gout = max(einspeisung, 0.0)
    dis = max(akku_leistung, 0.0)
    chg = max(-akku_leistung, 0.0)
    haus = max(pv + gin + dis - gout - chg, 0.0)
    pv_haus = max(min(pv, haus), 0.0)
    akku_haus = max(min(dis, haus - pv_haus), 0.0)
    netz_haus = max(haus - pv_haus - akku_haus, 0.0)
    netz_akku = max(min(gin - netz_haus, chg), 0.0)
    pv_akku = max(chg - netz_akku, 0.0)
    return Fluss(haus, pv_haus, akku_haus, netz_haus, netz_akku, pv_akku, gin, pv, gout)


@dataclass(frozen=True)
class Anteil:
    """Woher die Leistung einer Last (oder des Hauses) kommt, in W."""

    netz: float = 0.0
    akku: float = 0.0
    pv: float = 0.0

    @property
    def gesamt(self) -> float:
        return self.netz + self.akku + self.pv


def aufteilen(f: Fluss, lasten: Sequence[tuple[str, str, float | None]]
              ) -> tuple[dict[str, Anteil], Anteil]:
    """Lasten (schluessel, gruppe, Leistung in W) -> (Anteil je Last, Haus).

    Fehlende Leistung (None) zählt als 0 – sie landet dann im Haus.
    """
    rang = {g: i for i, g in enumerate(GRUPPEN_VORRANG)}
    reihe = sorted(range(len(lasten)),
                   key=lambda i: (rang.get(lasten[i][1], len(rang)), i))
    s = f.pv_haus + f.akku_haus
    b = f.akku_haus / s if s > 0 else 0.0       # Akku-Anteil am Nicht-Netz
    haus_rest, netz_rest = f.haus, f.netz_haus
    aus: dict[str, Anteil] = {}
    for i in reihe:
        schluessel, _g, leistung = lasten[i]
        p = min(max(leistung or 0.0, 0.0), haus_rest)
        haus_rest -= p
        n = min(p, netz_rest)
        netz_rest -= n
        rest = p - n
        aus[schluessel] = Anteil(n, rest * b, rest * (1 - b))
    n = min(haus_rest, netz_rest)
    rest = max(haus_rest - n, 0.0)
    return aus, Anteil(n, rest * b, rest * (1 - b))


# ---- Preise ----------------------------------------------------------------------

@dataclass(frozen=True)
class Preise:
    """€/kWh."""

    netz: float
    pv: float
    akku: float


def preis_eur(wert: float | None, einheit: str | None) -> float | None:
    """Preis in €/kWh – auch wenn die Quelle ct/kWh liefert."""
    if wert is None:
        return None
    if einheit and "ct" in einheit.lower():
        return wert / 100
    return wert


def tarif(aktiv: str | None, slots: Sequence[tuple[str, float]]) -> str:
    """NACHT, wenn der aktive Zeitslot billiger ist als der teuerste."""
    preise = {name: rate for name, rate in slots}
    if aktiv is None or aktiv not in preise or not preise:
        return TAG
    return NACHT if preise[aktiv] < max(preise.values()) else TAG


def rate_real(a: Anteil, p: Preise) -> float:
    """Realkosten in €/h."""
    return (a.netz * p.netz + a.akku * p.akku + a.pv * p.pv) / 1000


def akku_preis(p_alt: float, inhalt_kwh: float, e_netz: float, e_pv: float,
               p_netz: float, p_pv: float, eta: float | None) -> float:
    """Neuer mittlerer Einkaufspreis des Akkuinhalts (€/kWh), siehe oben.

    inhalt_kwh = Inhalt JETZT (nach dem Laden); e_netz/e_pv = in diesem
    Schritt geladen (kWh, vor Verlusten)."""
    eta = min(max(eta if eta is not None else 0.9, ETA_MIN), ETA_MAX)
    gespeichert = (e_netz + e_pv) * eta
    if gespeichert <= 0:
        return p_alt
    alt = max(inhalt_kwh - gespeichert, INHALT_MIN_KWH)
    p = (alt * p_alt + e_netz * p_netz + e_pv * p_pv) / (alt + gespeichert)
    return min(max(p, 0.0), AKKU_PREIS_MAX)


def akku_pv_anteil(a_alt: float, inhalt_kwh: float, e_netz: float, e_pv: float,
                   eta: float | None) -> float:
    """Neuer PV-Anteil des Akkuinhalts (0–1), siehe AUTARKIE.

    Gleiche Mischung wie akku_preis: inhalt_kwh = Inhalt JETZT, e_netz/e_pv
    = in diesem Schritt geladen (vor Verlusten)."""
    eta = min(max(eta if eta is not None else 0.9, ETA_MIN), ETA_MAX)
    gespeichert = (e_netz + e_pv) * eta
    if gespeichert <= 0:
        return a_alt
    alt = max(inhalt_kwh - gespeichert, INHALT_MIN_KWH)
    a = (alt * a_alt + e_pv * eta) / (alt + gespeichert)
    return min(max(a, 0.0), 1.0)


def autarkie(werte: dict[str, float]) -> float | None:
    """Autarkie in % aus den Werten eines Zählers; None = zu wenig Verbrauch."""
    verbrauch = werte.get("kwh_verbrauch", 0.0)
    if verbrauch < MIN_KWH_ANTEIL:
        return None
    return min(max(werte.get("kwh_autark", 0.0) / verbrauch * 100, 0.0), 100.0)


def wie_kostal(werte: dict[str, float]) -> float | None:
    """Autarkie, wie Kostal sie rechnet (PV + Akku ÷ Verbrauch), in %."""
    verbrauch = werte.get("kwh_verbrauch", 0.0)
    if verbrauch < MIN_KWH_ANTEIL:
        return None
    return min(max(werte.get("kwh_eigen_kostal", 0.0) / verbrauch * 100, 0.0), 100.0)


def eigenverbrauch(werte: dict[str, float]) -> float | None:
    """Eigenverbrauchsquote in % (nur gesamt); None = zu wenig PV."""
    pv = werte.get("kwh_pv_erzeugt", 0.0)
    if pv < MIN_KWH_ANTEIL:
        return None
    return min(max((pv - werte.get("kwh_einspeisung", 0.0)) / pv * 100, 0.0), 100.0)


# ---- Buchung eines Schritts ----------------------------------------------------

@dataclass(frozen=True)
class Moment:
    """Was in einem Zyklus gilt – gebucht wird es beim NÄCHSTEN Zyklus für
    die Zeit dazwischen (die Leistung galt bis dahin)."""

    fluss: Fluss
    lasten: dict[str, tuple[str, Anteil]]      # schluessel -> (gruppe, Anteil)
    haus: Anteil
    preise: Preise
    tarif: str
    # PV-Anteil im Akku (0–1) zu diesem Zeitpunkt (AUTARKIE, seit 0.2.0)
    akku_pv: float = 0.0

    def raten(self) -> dict[str, tuple[float, float]]:
        """(Realkosten, Netzkosten) in €/h je Gruppe inkl. Haus und Gesamt."""
        aus: dict[str, list[float]] = {}
        p = self.preise
        for g, a in [*self.lasten.values(), (HAUS, self.haus)]:
            r = aus.setdefault(g, [0.0, 0.0])
            r[0] += rate_real(a, p)
            r[1] += a.netz * p.netz / 1000
        # Netzkosten Haus: mit der Netzladung des Akkus (ZWEI SICHTEN)
        aus.setdefault(HAUS, [0.0, 0.0])[1] += self.fluss.netz_akku * p.netz / 1000
        real = sum(r[0] for r in aus.values())
        aus[GESAMT] = [real, self.fluss.netz * p.netz / 1000]
        return {g: (r[0], r[1]) for g, r in aus.items()}


@dataclass
class Buchung:
    """Zuwachs eines Schritts: je Gruppe (WERTE) und je Last (für Ladungen)."""

    gruppen: dict[str, dict[str, float]] = field(default_factory=dict)
    lasten: dict[str, dict[str, float]] = field(default_factory=dict)


def _kwh(w: float, dt_s: float) -> float:
    return w * dt_s / 3_600_000


def _werte(a: Anteil, p: Preise, tarif_: str, dt_s: float,
           akku_pv: float = 0.0) -> dict[str, float]:
    netz, akku, pv = (_kwh(a.netz, dt_s), _kwh(a.akku, dt_s), _kwh(a.pv, dt_s))
    return {"netz_eur": netz * p.netz,
            "real_eur": netz * p.netz + akku * p.akku + pv * p.pv,
            "kwh_nacht": netz if tarif_ == NACHT else 0.0,
            "kwh_tag": netz if tarif_ == TAG else 0.0,
            "kwh_pv": pv, "kwh_akku": akku, "kwh_netz_akku": 0.0,
            # AUTARKIE: Akkustrom nur mit seinem PV-Anteil
            "kwh_autark": pv + akku * akku_pv,
            "kwh_verbrauch": netz + akku + pv,
            # Zum Vergleich: so zählt Kostal (Akkustrom immer autark)
            "kwh_eigen_kostal": pv + akku}


def _addieren(ziel: dict[str, float], dazu: dict[str, float]) -> None:
    for k, v in dazu.items():
        ziel[k] = ziel.get(k, 0.0) + v


def buchen(m: Moment, dt_s: float) -> Buchung:
    dt_s = min(max(dt_s, 0.0), MAX_SCHRITT_S)
    b = Buchung()
    for schluessel, (g, a) in m.lasten.items():
        w = _werte(a, m.preise, m.tarif, dt_s, m.akku_pv)
        b.lasten[schluessel] = w
        _addieren(b.gruppen.setdefault(g, {}), w)
    _addieren(b.gruppen.setdefault(HAUS, {}),
              _werte(m.haus, m.preise, m.tarif, dt_s, m.akku_pv))
    # Netzladung des Akkus: Netzkosten im Haus (wie die alten Zähler), im
    # Realpreis nicht (steckt im Akku-Einkaufspreis)
    na = _kwh(m.fluss.netz_akku, dt_s)
    _addieren(b.gruppen[HAUS], {
        "netz_eur": na * m.preise.netz, "kwh_netz_akku": na,
        "kwh_nacht": na if m.tarif == NACHT else 0.0,
        "kwh_tag": na if m.tarif == TAG else 0.0})
    gesamt: dict[str, float] = {}
    for w in b.gruppen.values():
        _addieren(gesamt, w)
    # Netzkosten gesamt = ALLER Netzbezug am Zähler (Rechnung)
    netz = _kwh(m.fluss.netz, dt_s)
    gesamt["netz_eur"] = netz * m.preise.netz
    gesamt["kwh_nacht"] = netz if m.tarif == NACHT else 0.0
    gesamt["kwh_tag"] = netz if m.tarif == TAG else 0.0
    # EIGENVERBRAUCH: nur gesamt (die Erzeugung gehört keiner Gruppe)
    gesamt["kwh_pv_erzeugt"] = _kwh(m.fluss.pv, dt_s)
    gesamt["kwh_einspeisung"] = _kwh(m.fluss.einspeisung, dt_s)
    b.gruppen[GESAMT] = gesamt
    return b


# ---- Zähler je Zeitraum ---------------------------------------------------------

def periode(datum: date, zeitraum: str) -> str:
    """Schlüssel des Zeitraums, in dem ``datum`` liegt."""
    if zeitraum == "tag":
        return datum.isoformat()
    if zeitraum == "monat":
        return f"{datum.year:04d}-{datum.month:02d}"
    return f"{datum.year:04d}"


def periode_beginn(schluessel: str) -> date:
    """Erster Tag eines Zeitraums (Umkehrung von periode)."""
    teile = [int(t) for t in schluessel.split("-")]
    return date(teile[0], teile[1] if len(teile) > 1 else 1, teile[2] if len(teile) > 2 else 1)


class Kostenbuch:
    """Zähler je Zeitraum und Gruppe plus die Realkosten seit Beginn.

    Speicherform (JSON):
        {"zeitraeume": {zeitraum: {"periode": "2026-12-18",
                                   "gruppen": {gruppe: {wert: float}}}},
         "summe": {gruppe: float},
         "energie": {wert: float}}      (seit 0.2.0, ENERGIE, nur gesamt)
    """

    def __init__(self, daten: dict[str, Any] | None = None) -> None:
        self.daten: dict[str, Any] = daten if daten is not None else {}
        self.daten.setdefault("zeitraeume", {})
        self.daten.setdefault("summe", {})
        self.daten.setdefault("energie", {})

    def rollen(self, datum: date) -> list[str]:
        """Neuer Tag/Monat/Jahr: Zähler auf 0. Gibt die gerollten Zeiträume."""
        gerollt = []
        for z in ZEITRAEUME:
            p = periode(datum, z)
            eintrag = self.daten["zeitraeume"].get(z)
            if eintrag is None or eintrag.get("periode") != p:
                self.daten["zeitraeume"][z] = {"periode": p, "gruppen": {}}
                gerollt.append(z)
        return gerollt

    def buchen(self, datum: date, zuwachs: dict[str, dict[str, float]]) -> None:
        self.rollen(datum)
        for z in ZEITRAEUME:
            gruppen = self.daten["zeitraeume"][z]["gruppen"]
            for g, w in zuwachs.items():
                _addieren(gruppen.setdefault(g, {}), w)
        summe = self.daten["summe"]
        for g, w in zuwachs.items():
            summe[g] = summe.get(g, 0.0) + w.get("real_eur", 0.0)
        energie = self.daten["energie"]
        for wert in ENERGIE:
            energie[wert] = energie.get(wert, 0.0) + zuwachs.get(GESAMT, {}).get(wert, 0.0)

    def setzen(self, zeitraum: str, g: str, **werte: float) -> None:
        """Startwert (Übernahme aus den Altsystemen)."""
        gruppen = self.daten["zeitraeume"][zeitraum]["gruppen"]
        gruppen.setdefault(g, {}).update(werte)

    def wert(self, zeitraum: str, g: str, schluessel: str) -> float:
        z = self.daten["zeitraeume"].get(zeitraum)
        if z is None:
            return 0.0
        return z["gruppen"].get(g, {}).get(schluessel, 0.0)

    def werte(self, zeitraum: str, g: str) -> dict[str, float]:
        z = self.daten["zeitraeume"].get(zeitraum)
        return dict(z["gruppen"].get(g, {})) if z else {}

    def periode_von(self, zeitraum: str) -> str | None:
        z = self.daten["zeitraeume"].get(zeitraum)
        return z["periode"] if z else None

    def summe(self, g: str) -> float:
        return self.daten["summe"].get(g, 0.0)

    def energie(self, wert: str) -> float:
        """Energiezähler seit Beginn (ENERGIE), kWh."""
        return self.daten["energie"].get(wert, 0.0)


# ---- Ladungen (Ladekosten je Wallbox) -------------------------------------------
#
# Eine Ladung läuft vom Einstecken bis zum Ausstecken (wie die alte
# Automation: binary_sensor …_car on/off). Gezählt wird die Leistung der
# Wallbox mit ihrem Anteil am Strommix.

LADUNG_WERTE: tuple[str, ...] = ("kwh_pv", "kwh_akku", "kwh_nacht", "kwh_tag", "eur")


def ladung_neu(beginn: str) -> dict[str, Any]:
    return {"beginn": beginn, **{k: 0.0 for k in LADUNG_WERTE}}


def ladung_buchen(ladung: dict[str, Any], w: dict[str, float]) -> None:
    """Zuwachs einer Last (Buchung.lasten[...]) in die Ladung."""
    for k_ladung, k_buchung in (("kwh_pv", "kwh_pv"), ("kwh_akku", "kwh_akku"),
                                ("kwh_nacht", "kwh_nacht"), ("kwh_tag", "kwh_tag"),
                                ("eur", "real_eur")):
        ladung[k_ladung] = ladung.get(k_ladung, 0.0) + w.get(k_buchung, 0.0)


def ladung_kwh(ladung: dict[str, Any]) -> float:
    return sum(ladung.get(k, 0.0)
               for k in ("kwh_pv", "kwh_akku", "kwh_nacht", "kwh_tag", "kwh_unbekannt"))


def ladung_text(ladung: dict[str, Any]) -> str:
    """Kurzform wie im alten Helfer: "1.23 € · 4.56 kWh"."""
    return f"{ladung.get('eur', 0.0):.2f} € · {ladung_kwh(ladung):.2f} kWh"


def ladung_aus_text(text: str | None) -> dict[str, Any] | None:
    """Alte Kurzform "0.01 € · 0.05 kWh" -> Ladung (Startwert). Die
    Aufteilung kannte der Helfer nicht; die kWh stehen deshalb unter
    "kwh_unbekannt"."""
    if not text:
        return None
    try:
        eur_teil, kwh_teil = text.split("·")
        eur = float(eur_teil.replace("€", "").strip().replace(",", "."))
        kwh = float(kwh_teil.replace("kWh", "").strip().replace(",", "."))
    except ValueError:
        return None
    return {"beginn": None, "ende": None, "eur": eur, "kwh_unbekannt": kwh,
            **{k: 0.0 for k in ("kwh_pv", "kwh_akku", "kwh_nacht", "kwh_tag")}}
