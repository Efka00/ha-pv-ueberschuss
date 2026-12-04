"""Prioritäts-Rangliste aller Lasten – rein, ohne Home Assistant.

Version 0.1.0

Changelog:
    0.1.0  2026-12-04  Ersetzt die AppDaemon-App priority_normalizer.py:
                       Rangliste 1..N ohne Lücken und Doppel, Einsortieren
                       wie Verschieben in einer Liste.

WARUM HIER UND NICHT JE LAST
    Die Priorität ist keine Eigenschaft eines Geräts, sondern sein Platz in
    EINER gemeinsamen Liste (1 = wird zuletzt abgeworfen). Bisher hielt die
    AppDaemon-App priority_normalizer die acht input_number-Helfer als
    eindeutige Rangliste. Mit eigenen Entities je Last gehört das Sortieren
    in den Brain – er kennt alle Lasten, auch neue und gelöschte.

VERHALTEN (wie priority_normalizer)
    Setzt man eine Last auf Platz v, wird sie dort einsortiert und die
    anderen rücken nach: Schlafzimmer 3 -> 5 heißt Ankleide 5 -> 4 usw.
    Werte außerhalb 1..N werden begrenzt.

    Neu gegenüber dem Normalizer:
    * Neue Lasten (ohne Platz) kommen ans Ende – sie verdrängen niemanden.
    * Gelöschte Lasten hinterlassen keine Lücke.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping


def normalisieren(raenge: Mapping[str, int | None],
                  reihenfolge: Iterable[str]) -> dict[str, int]:
    """Lückenlose Rangliste 1..N für genau die Schlüssel aus ``reihenfolge``.

    ``raenge``: bisherige Plätze, None/fehlend = noch keiner (neu).
    ``reihenfolge``: alle aktuellen Lasten, zugleich Tie-Break bei gleichem
    Platz und Reihenfolge der neuen Lasten am Ende.
    Plätze von Lasten, die nicht mehr in ``reihenfolge`` stehen, fallen weg.
    """
    reihe = list(reihenfolge)
    index = {k: i for i, k in enumerate(reihe)}
    mit_platz = sorted((k for k in reihe if raenge.get(k) is not None),
                       key=lambda k: (raenge[k], index[k]))
    ohne_platz = [k for k in reihe if raenge.get(k) is None]
    return {k: i for i, k in enumerate(mit_platz + ohne_platz, start=1)}


def einsortieren(raenge: Mapping[str, int], schluessel: str,
                 ziel: float) -> dict[str, int]:
    """``schluessel`` auf Platz ``ziel`` setzen, die anderen rücken nach.

    Erwartet eine normalisierte Rangliste (siehe ``normalisieren``).
    """
    if schluessel not in raenge:
        raise KeyError(schluessel)
    n = len(raenge)
    platz = max(1, min(n, int(round(ziel))))
    andere = sorted((k for k in raenge if k != schluessel),
                    key=lambda k: raenge[k])
    andere.insert(platz - 1, schluessel)
    return {k: i for i, k in enumerate(andere, start=1)}
