"""Eingaben lesen: Zustände → Zahlen, mit festgelegter Fehlwert-Politik.

Version 0.2.0

Changelog:
    0.1.0  2026-12-04  Grundgerüst: Haltewert (Karenz für Fehlwerte).
    0.2.0  2026-12-04  Haltewert für beliebige Umwandlung (Zahl, Text,
                       Schalter), damit auch Modus/Lademerker/Freigabe die
                       Karenz bekommen.

WARUM
    Das Altsystem las jede Zahl mit ``fnum(entity, default)``. Bei
    unavailable/unknown galt sofort der Default – und die Defaults fielen
    teils auf die unsichere Seite:

        MinPV ein  -> 0  : remaining >= 0 ist immer wahr -> Last schaltet ohne
                           Überschuss ein, Abwurf wirft raus -> Pendeln
        MinSOC     -> 0  : kein Akkuschutz mehr
        Bezug      -> 0  : bezug > 0 nie wahr -> Abwurf-Pass läuft gar nicht

    Beschlossene Politik (04.12.2026), zwei Stufen:

    1. Karenz (KARENZ_S): Bis dahin gilt der letzte gültige Wert. Ein
       einzelner Aussetzer ändert nichts.
    2. Danach je Wert eine festgelegte sichere Richtung (in logik.py
       entschieden, nicht hier – diese Datei meldet nur "fehlt seit").

    AUSNAHME EV-Budget: Karenz 0. Ein gehaltenes Budget lässt die Wallbox mit
    16 A weiterladen (Fallstrick "Fail-safe bei fehlenden Werten"). Fehlt ein
    Eingang des Budgets, wird der Budget-Sensor sofort unavailable; die
    Hands-Automation fällt dann auf 6 A.

    Rein, ohne Home Assistant: Die Zeit wird übergeben (monotone Sekunden),
    damit die Tests sie steuern können.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

# Zustände, die "kein Messwert" bedeuten
_UNGUELTIG = (None, "", "unknown", "unavailable", "none", "None")


def zahl(roh: object) -> float | None:
    """Zustandstext → Zahl, oder None wenn ungültig. Nie 0 als Ersatz."""
    if roh in _UNGUELTIG:
        return None
    try:
        return float(roh)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def text(roh: object) -> str | None:
    """Zustandstext (Modus, Lademerker, Uhrzeit) oder None."""
    if roh in _UNGUELTIG:
        return None
    return str(roh)


def schalter(roh: object) -> bool | None:
    """"on"/"off" -> True/False, sonst None."""
    if roh == "on":
        return True
    if roh == "off":
        return False
    return None


@dataclass(frozen=True)
class Lesung:
    """Ergebnis eines Lesevorgangs."""

    wert: Any                 # None = kein verwertbarer Wert (Stufe 2)
    ueberbrueckt: bool        # True = letzter gültiger Wert in der Karenz
    fehlt_seit: float | None  # monotone Sekunden, None = Wert ist gültig


class Haltewert:
    """Hält den letzten gültigen Wert für die Dauer der Karenz."""

    def __init__(self, karenz_s: float,
                 umwandeln: Callable[[object], Any] = zahl) -> None:
        self.karenz_s = karenz_s
        self.umwandeln = umwandeln
        self._letzter: Any = None
        self._fehlt_seit: float | None = None

    def lesen(self, roh: object, jetzt: float) -> Lesung:
        """``jetzt`` in monotonen Sekunden. Liefert den Wert, den letzten
        gültigen (in der Karenz, ueberbrueckt=True) oder None."""
        wert = self.umwandeln(roh)
        if wert is not None:
            self._letzter = wert
            self._fehlt_seit = None
            return Lesung(wert, False, None)

        if self._fehlt_seit is None:
            self._fehlt_seit = jetzt
        in_karenz = (jetzt - self._fehlt_seit) < self.karenz_s
        if in_karenz and self._letzter is not None:
            return Lesung(self._letzter, True, self._fehlt_seit)
        return Lesung(None, False, self._fehlt_seit)
