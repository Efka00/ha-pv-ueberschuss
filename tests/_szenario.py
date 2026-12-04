"""Testszenario: die acht Lasten aus pv_allocator.py v2.0.

Konfiguration und Werte wie im Haus (Stand 04.12.2026), damit Tests die
echten Konstellationen nachstellen.
"""

from __future__ import annotations

from dataclasses import replace

from _laden import modul

L = modul("logik")

# Leistungssensoren (Ankleide und Bad teilen den Multisplit-Sensor)
S_POOL = "sensor.pump_power"
S_HEIZ = "sensor.heater_power"
S_WZ = "sensor.eg_wz_klimaanlage_shelly_switch_0_power"
S_MULTI = "sensor.og_ak_bad_klimaanlage_shelly_switch_0_power"
S_SZ = "sensor.gosund_s14_energy_power"
S_WB = "sensor.go_echarger_208116_nrg_12"
S_ENT = "sensor.gosund_s13_energy_power"

KONFIG = {
    "poolpumpe": L.LastKonfig("poolpumpe", 200, leistungssensor=S_POOL),
    "poolheizung": L.LastKonfig("poolheizung", 1400, leistungssensor=S_HEIZ,
                                voraussetzung="poolpumpe"),
    "klima_wohnzimmer": L.LastKonfig("klima_wohnzimmer", 700, leistungssensor=S_WZ),
    "klima_ankleide": L.LastKonfig("klima_ankleide", 500, leistungssensor=S_MULTI),
    "klima_badezimmer": L.LastKonfig("klima_badezimmer", 500, leistungssensor=S_MULTI),
    "klima_schlafzimmer": L.LastKonfig("klima_schlafzimmer", 500, leistungssensor=S_SZ),
    "wallbox": L.LastKonfig("wallbox", 11000, modus_an="PV", gierig=True,
                            ev_budget=True, abwurf_verzoegerung=600,
                            leistungssensor=S_WB, hat_steck_sensor=True),
    "luftentfeuchter": L.LastKonfig("luftentfeuchter", 300, leistungssensor=S_ENT),
}

_KLIMA = dict(modus="Automatik", ein=600, aus=450, minsoc=60,
              startzeit="08:00:00", min_tagesmax=23)

# Ruhezustand: alle aus, Modi auf Automatik, Schwellen wie heute.
WERTE = {
    "poolpumpe": L.LastWerte(prio=1, modus="Automatik", ein=200, aus=200, minsoc=30, leistung=0),
    "wallbox": L.LastWerte(prio=2, modus="PV", ein=1200, aus=550, minsoc=70, leistung=0,
                           steckt=True, lademerker="PVstart", speicher_offset=3000),
    "poolheizung": L.LastWerte(prio=3, modus="Automatik", ein=1400, aus=450, minsoc=48, leistung=0),
    "klima_ankleide": L.LastWerte(prio=4, leistung=0, **_KLIMA),
    "klima_badezimmer": L.LastWerte(prio=5, leistung=0, **_KLIMA),
    "klima_wohnzimmer": L.LastWerte(prio=6, leistung=0, **_KLIMA),
    "klima_schlafzimmer": L.LastWerte(prio=7, leistung=0, **_KLIMA),
    "luftentfeuchter": L.LastWerte(prio=8, modus="Automatik", ein=350, aus=200, minsoc=80, leistung=0),
}

GLOBAL = L.Global(ueberschuss=0, soc=90, bezug=0, einspeisung=0, tagesmax=28,
                  uhrzeit="12:00")


class Haus:
    """Hält Konfig, Werte und Zustand; ``zyklus`` rechnet einen Takt."""

    def __init__(self, nur: list[str] | None = None, **lasten) -> None:
        namen = nur or list(KONFIG)
        self.konfig = [KONFIG[n] for n in namen]
        self.werte = {n: WERTE[n] for n in namen}
        for name, aenderung in lasten.items():
            self.werte[name] = replace(self.werte[name], **aenderung)
        self.z = L.Zustand()

    def setze(self, name: str, **aenderung) -> None:
        self.werte[name] = replace(self.werte[name], **aenderung)

    def zyklus(self, t: float = 0.0, **glob) -> "L.Ergebnis":
        g = replace(GLOBAL, jetzt=t, **glob)
        return L.zuteilen(self.konfig, self.werte, g, self.z)

    def laufen(self, von: float, bis: float, schritt: float = 10, **glob):
        """Mehrere Takte mit gleichen Werten; liefert das letzte Ergebnis.
        Übernimmt Freigaben wie die Hands (frei -> frei_ist)."""
        e = None
        t = von
        while t <= bis:
            e = self.zyklus(t, **glob)
            for k, le in e.lasten.items():
                self.setze(k, frei_ist=le.frei)
            t += schritt
        return e
