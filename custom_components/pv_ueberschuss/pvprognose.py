"""PV-Prognose lesen – rein, ohne Home Assistant.

Version 0.2.1

Changelog:
    0.1.0  2026-12-16  Erste Fassung (1.0.0). Ersetzt ladeplan.stunden_aus_solcast,
                       ladeplan.pv_fenster und pvlernen.stundenwerte: Statt
                       "eine Hauptprognose mit Stundenwerten + eine Zusatz-
                       prognose ohne" jetzt beliebig viele Anlagen, jede mit
                       ihrer EIGENEN Tagesform.
    0.2.0  2026-12-16  Tag 3 bis 7 (1.0.1): tages_id leitet aus dem Sensor
                       "heute" einer Anlage den Sensor eines späteren Tags ab,
                       tagessumme addiert die Anlagen (für die Uhr-Karte statt
                       der Solcast-Tage).
    0.2.1  2026-12-18  Nur Doku: Tag 3 bis 7 werden seit 1.1.1 in der
                       Tagesbilanz korrigiert (pvlernen, SPÄTERE TAGE).

WARUM
    Bis 0.15 kam die Tagesform nur aus Solcast (Dach, Ost/West). Der
    Carport (Süd) wurde mit der Dach-Form aufgeteilt – eine Näherung. Seit
    dem Umbau am 14.12.2026 liefert Open-Meteo Solar Forecast für JEDE
    Anlage Stundenwerte (Attribut ``wh_period``), und HA zeichnet sie auf.
    Also bekommt jede Anlage ihre eigene Form, und die Summe stimmt je
    Stunde.

FORMATE (Attribute des Tages-Sensors "Prognose heute/morgen")
    wh_period      Open-Meteo Solar Forecast, Forecast.Solar:
                   {"2026-12-16T09:00:00+01:00": 577.75, ...} in Wh je Stunde
    detailedHourly Solcast: [{"period_start": ..., "pv_estimate": kWh}, ...]
    Nur die FORM wird genutzt, der Betrag kommt aus dem Zustand (Tagessumme
    in kWh). So passt es auch, wenn eine Quelle Wh statt kWh in den
    Stundenwerten führt oder nur einen Teil der Flächen darin hat.

FEHLT ETWAS
    * Eine Anlage ohne Zahl (unavailable, unknown): ganze Prognose None.
      Eine zu kleine Summe würde die Lernschicht verfälschen (das Ist
      enthält alle Anlagen) – lieber keine Prognose als eine falsche.
    * Eine Anlage ohne Stundenwerte: ihre Tagessumme wird mit der Form der
      anderen verteilt (so lief es früher beim Carport). Hat keine Anlage
      Stundenwerte, gibt es keine Form -> None.

SPÄTERE TAGE (Tag 3 bis 7, seit 0.2.0)
    Open-Meteo Solar Forecast hat je Anlage Tages-Sensoren bis Tag 7
    (..._energy_production_d2 = übermorgen bis _d6). Die Integration fragt
    dafür KEIN eigenes Feld ab: Der Sensor wird aus dem Sensor "heute" der
    Anlage abgeleitet (gleicher Name, andere Endung). WARUM: fünf Tage mal
    drei Anlagen wären 15 Felder im Formular, und alle hängen am selben
    Gerät. Endet ein Sensor nicht auf ``_energy_production_today`` (Solcast,
    eigener Helfer), gibt es für diese Tage keine Prognose.
    Hier nur roh. Korrigiert wird in der Tagesbilanz (seit 1.1.1) mit dem
    Faktor für morgen – für Tag 3+ lernt das Archiv selbst nichts (siehe
    pvlernen.py, SPÄTERE TAGE).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Mapping, Sequence


def zahl(wert: Any) -> float | None:
    try:
        if wert in (None, "", "unknown", "unavailable"):
            return None
        return float(wert)
    except (TypeError, ValueError):
        return None


def _zeit(wert: Any) -> datetime | None:
    if isinstance(wert, datetime):
        return wert
    try:
        return datetime.fromisoformat(str(wert))
    except ValueError:
        return None


def stunden_aus_attributen(attribute: Mapping[str, Any] | None,
                           tag: date | None = None) -> dict[int, float]:
    """Stundenwerte (Stunde -> Menge, Einheit egal) aus den Attributen.

    ``tag``: nur Einträge dieses Datums (Open-Meteo führt im Sensor "heute"
    nur heute, aber sicher ist sicher). Die Stunde ist die lokale Stunde,
    wie sie im Zeitstempel steht (die Quellen liefern Ortszeit mit Versatz).
    """
    attribute = attribute or {}
    aus: dict[int, float] = {}

    def nehmen(zeit: Any, menge: Any) -> None:
        t, m = _zeit(zeit), zahl(menge)
        if t is None or m is None or (tag is not None and t.date() != tag):
            return
        aus[t.hour] = aus.get(t.hour, 0.0) + max(m, 0.0)

    wh = attribute.get("wh_period")
    if isinstance(wh, Mapping):
        for zeit, menge in wh.items():
            nehmen(zeit, menge)
        return aus
    detail = attribute.get("detailedHourly")
    if isinstance(detail, list):
        for eintrag in detail:
            if isinstance(eintrag, Mapping):
                nehmen(eintrag.get("period_start"), eintrag.get("pv_estimate"))
    return aus


def anlagen_stunden(anlagen: Sequence[tuple[Any, Mapping[str, Any] | None]],
                    tag: date | None = None) -> dict[int, float] | None:
    """kWh je Stunde, Summe aller Anlagen.

    ``anlagen``: je Anlage (Zustand = Tagessumme in kWh, Attribute). Leere
    Liste oder etwas fehlt (siehe Kopf, FEHLT ETWAS) -> None."""
    if not anlagen:
        return None
    summe: dict[int, float] = {}
    ohne_form = 0.0
    for zustand, attribute in anlagen:
        gesamt = zahl(zustand)
        if gesamt is None:
            return None
        if (attribute or {}).get("unit_of_measurement") == "Wh":
            gesamt /= 1000
        form = stunden_aus_attributen(attribute, tag)
        if not form:
            if tag is not None and stunden_aus_attributen(attribute):
                # Stundenwerte da, aber für einen anderen Tag: veralteter
                # Stand (z. B. kurz nach Mitternacht) – nicht raten.
                return None
            ohne_form += max(gesamt, 0.0)
            continue
        alle = sum(form.values())
        if alle <= 0:
            continue                    # Tag ohne Ertrag (Schnee, Nacht)
        for h, menge in form.items():
            if menge > 0:
                summe[h] = summe.get(h, 0.0) + menge / alle * max(gesamt, 0.0)
    if ohne_form > 0:
        alle = sum(summe.values())
        if alle <= 0:
            return None
        summe = {h: k + k / alle * ohne_form for h, k in summe.items()}
    return summe


# Endung des Tages-Sensors "heute" bei Open-Meteo Solar Forecast (und
# Forecast.Solar); spätere Tage heißen ..._energy_production_d2 bis _d6.
ENDUNG_HEUTE = "_energy_production_today"


def tages_id(heute_id: str, tag_offset: int) -> str | None:
    """Sensor eines späteren Tags (``tag_offset`` 2 = übermorgen = "Tag 3")
    aus dem Sensor "heute" einer Anlage. Passt die Endung nicht: None."""
    if tag_offset < 2 or not heute_id.endswith(ENDUNG_HEUTE):
        return None
    return f"{heute_id[:-len(ENDUNG_HEUTE)]}_energy_production_d{tag_offset}"


def tagessumme(anlagen: Sequence[tuple[Any, Mapping[str, Any] | None]]) -> float | None:
    """Tagessumme in kWh aller Anlagen, nur aus dem Zustand (ohne Form).

    Wie anlagen_stunden: Fehlt eine Anlage oder hat sie keine Zahl, None –
    eine zu kleine Summe sähe aus wie ein trüber Tag."""
    if not anlagen:
        return None
    summe = 0.0
    for zustand, attribute in anlagen:
        wert = zahl(zustand)
        if wert is None:
            return None
        if (attribute or {}).get("unit_of_measurement") == "Wh":
            wert /= 1000
        summe += max(wert, 0.0)
    return summe


def fenster(stunden: Mapping[int, float] | None,
            fenster_ende: int) -> tuple[float | None, float | None]:
    """(kWh vor, kWh ab Fensterende). Ohne Prognose (None, None)."""
    if stunden is None:
        return None, None
    vor = sum(k for h, k in stunden.items() if h < fenster_ende)
    nach = sum(k for h, k in stunden.items() if h >= fenster_ende)
    return vor, nach
