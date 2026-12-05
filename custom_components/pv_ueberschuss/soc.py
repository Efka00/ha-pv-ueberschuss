"""SOC des Autos mit Schätzung, wenn das Auto offline ist – rein, ohne HA.

Version 0.1.0

Changelog:
    0.1.0  2026-12-05  Port von sensor.ev1_soc_effektiv (Template) und
                       automation.ev1_soc_puffer_schreiben_fallback_bei_auto_
                       offline (v1.1). Rechnung unverändert.

WARUM ES DAS GIBT (Nacht 02./03.12.2026)
    Das Auto ist zeitweise offline (Modem/Kia-Server), der SOC-Sensor steht
    dann auf unavailable. Das Billigfenster verstrich still: Das Auto
    steckte, aber nichts konnte gegen MinSOC prüfen. Jetzt wird der SOC
    fortgeschrieben: letzter echter SOC + seither geflossene kWh / Faktor.

PUFFER
    Bei jeder echten SOC-Meldung: SOC und Stand des Wallbox-Zählers merken.

ZÄHLER = LEBENSDAUERZÄHLER (eto), NICHT DER SESSIONZÄHLER (wh)
    Der Sessionzähler wird beim Anstecken zurückgesetzt – ein Reset mitten
    in der Offline-Phase zerstörte die Rechnung, unbemerkt.

FAKTOR kWh je %-Punkt (gemessen, nicht gerechnet)
    0,854 aus der Nacht 01./02.12.2026 (SOC 22,5 -> 71,5 % bei 41,795 kWh
    am Zähler). Enthält alle Ladeverluste. Die Kapazitätsangaben des Autos
    widersprechen sich (81,4 vs. ~70 kWh), der Messwert umgeht die Frage.

FEHLWERTE (sichere Richtung)
    Kein Wert (None) statt einer falschen Zahl, wenn
    * der Puffer leer ist – sonst rechnete die Formel 0 % + Lebensdauer-
      zähler (~13.776 kWh) und meldete "voll" (Fallstrick 03.12.),
    * der Zähler fehlt oder kleiner ist als im Puffer (Zählerreset).
    Ohne SOC wird nicht geladen bzw. gestoppt (wallbox.py, FEHLWERTE).

SCHÄTZFEHLER
    Bei jeder echten Meldung: echter SOC − Schätzung, sofern seit dem
    letzten Puffer mehr als 1 kWh geflossen ist (sonst ist der Fehler nur
    Rundung). Positiv = Schätzung zu niedrig -> Faktor senken.

RESTRISIKO (bewusst nicht gebaut, wie bisher)
    Steht der Zähler (MQTT der Wallbox weg) während das Auto offline lädt,
    steigt die Schätzung nicht – der MinSOC-Stopp bleibt aus, es greift nur
    das Limit des Autos.
"""

from __future__ import annotations

from dataclasses import dataclass

MIN_KWH_FUER_FEHLER = 1.0


@dataclass(frozen=True)
class Puffer:
    soc: float | None = None     # %
    zaehler: float | None = None  # Wh (eto)

    @property
    def gefuellt(self) -> bool:
        return (self.soc is not None and self.soc > 0
                and self.zaehler is not None and self.zaehler > 0)


def geschaetzt(p: Puffer, zaehler: float | None, faktor: float) -> float | None:
    """Fortgeschriebener SOC oder None (siehe FEHLWERTE)."""
    if not p.gefuellt or zaehler is None or zaehler < p.zaehler or faktor <= 0:
        return None
    return round(min(p.soc + (zaehler - p.zaehler) / 1000 / faktor, 100.0), 1)


def effektiv(echt: float | None, p: Puffer, zaehler: float | None,
             faktor: float) -> tuple[float | None, bool]:
    """(SOC, geschätzt?). Echter Wert hat immer Vorrang."""
    if echt is not None and echt >= 0:
        return echt, False
    return geschaetzt(p, zaehler, faktor), True


def abgleich(echt: float, p: Puffer, zaehler: float,
             faktor: float) -> tuple[Puffer, float | None]:
    """Neue echte Meldung: (neuer Puffer, Schätzfehler oder None).

    Der Fehler wird VOR dem Überschreiben des Puffers gemessen – gegen die
    Schätzung, die der alte Puffer jetzt liefern würde.
    """
    fehler = None
    if p.gefuellt and zaehler - p.zaehler > MIN_KWH_FUER_FEHLER * 1000:
        schaetzung = p.soc + (zaehler - p.zaehler) / 1000 / faktor
        fehler = round(echt - schaetzung, 1)
    return Puffer(echt, zaehler), fehler


def ladebedarf(soc: float | None, ziel: float | None, faktor: float) -> float | None:
    """kWh am Zähler bis zum Ziel (früher sensor.ev1_ladebedarf).
    SOC unbekannt -> None, Ziel erreicht -> 0."""
    if soc is None or ziel is None or soc < 0:
        return None
    return 0.0 if soc >= ziel else round((ziel - soc) * faktor, 2)
