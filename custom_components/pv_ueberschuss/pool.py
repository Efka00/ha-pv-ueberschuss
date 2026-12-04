"""Filtrations-Quota der Pool-Pumpe – rein, ohne Home Assistant.

Version 0.1.0

Changelog:
    0.1.0  2026-12-04  Aus den Template-Helfern übernommen:
                       sensor.poolpumpe_quota_soll (Soll-Laufzeit) und
                       binary_sensor.poolpumpe_quota_fallback (Netz-Garantie).

WARUM EINE QUOTA
    Die Pumpe soll vorrangig mit PV-Überschuss laufen. Das Wasser muss aber
    jeden Tag oft genug umgewälzt werden, auch an trüben Tagen. Reicht die
    Zeit bis zur Abschaltung (22 Uhr) nicht mehr für die Rest-Laufzeit,
    läuft die Pumpe auch ohne Überschuss (Netz-Fallback).

SOLL-LAUFZEIT (Stand Helfer 22.06.2026, volumenbasiert)
    Umwälzungen = Wassertemperatur / 7 °C, begrenzt auf 3..5.
    Soll [h]    = Volumen * Umwälzungen / Förderleistung
    Pool 7800 L, Pumpe 3500 L/h -> 6,7 h (kalt) bis 11,1 h (ab 35 °C).

FALLBACK
    Rest = Soll - Ist (nicht negativ). Fallback, sobald Rest > 0, noch Zeit
    bis zur Abschaltung ist und Rest >= Zeit bis Abschaltung - 15 min.
    Die 15 min Vorlauf sind aus dem Helfer übernommen: lieber etwas früher
    ans Netz als die Quota knapp verfehlen.
"""

from __future__ import annotations

VORLAUF_H = 0.25


def soll_stunden(temperatur: float, volumen_l: float, foerderleistung_lh: float,
                 grad_je_umwaelzung: float = 7.0, umwaelz_min: float = 3.0,
                 umwaelz_max: float = 5.0) -> float:
    """Soll-Laufzeit heute in Stunden, auf 0,1 h gerundet (wie der Helfer)."""
    umwaelzungen = min(max(temperatur / grad_je_umwaelzung, umwaelz_min), umwaelz_max)
    return round(volumen_l * umwaelzungen / foerderleistung_lh, 1)


def fallback(soll_h: float, ist_h: float, bis_abschaltung_h: float) -> bool:
    """Muss die Pumpe jetzt ohne Überschuss laufen, um die Quota zu schaffen?"""
    rest = max(soll_h - ist_h, 0.0)
    return rest > 0 and bis_abschaltung_h > 0 and rest >= bis_abschaltung_h - VORLAUF_H
