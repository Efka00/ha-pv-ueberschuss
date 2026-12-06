"""Netzbezug aus dem Überschuss herausrechnen (logik.ueberschuss_bereinigt).

Fall Nacht 05./06.12.2026, 03:55: Speicher-Nachladung lädt den Hausakku mit
3 kW aus dem Netz. pv_reserve_total = (Einspeisung + Akkuladung) · 0,9 =
2700 W, plenticore_bezug = 3567 W, PV = −9 W. Ab 03:59 (Hausakku über
MinSOC 70 %) startete die Wallbox viermal PV-Laden.

Lokal:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import unittest

from _laden import modul

L = modul("logik")

KONFIG = [L.LastKonfig(kennung="wallbox", nominal_w=11000, modus_an="Automatik",
                       gierig=True, ev_budget=True)]


def _frei_nach_10_min(ueberschuss, bezug, lademerker=None, offset=None):
    werte = {"wallbox": L.LastWerte(frei_ist=False, prio=1, modus="Automatik", ein=1200,
                                    aus=550, minsoc=70, steckt=True, lademerker=lademerker,
                                    speicher_offset=offset)}
    z, frei = L.Zustand(), False
    for t in range(0, 600, 30):
        g = L.Global(ueberschuss=ueberschuss, soc=71, bezug=bezug, einspeisung=0,
                     tagesmax=5, engage_delay=0, engage_confirm=0, jetzt=t)
        frei = frei or L.zuteilen(KONFIG, werte, g, z).lasten["wallbox"].frei
    return frei


class Bereinigt(unittest.TestCase):

    def test_nacht_netzladung_ist_kein_ueberschuss(self):
        self.assertEqual(L.ueberschuss_bereinigt(2700.9, 3567.0), 0.0)

    def test_einspeisung_unveraendert(self):
        self.assertEqual(L.ueberschuss_bereinigt(1800.0, 0.0), 1800.0)

    def test_teilweise(self):
        # 2000 W Reserve, 1000 W Bezug -> 2000 − 900
        self.assertEqual(L.ueberschuss_bereinigt(2000.0, 1000.0), 1100.0)

    def test_bezug_fehlt_sichere_richtung(self):
        self.assertEqual(L.ueberschuss_bereinigt(2700.0, float("inf")), 0.0)


class Zuteilung(unittest.TestCase):

    def test_nacht_gibt_wallbox_nicht_frei(self):
        self.assertFalse(_frei_nach_10_min(2700.9, 3567.0))

    def test_gegenprobe_echter_ueberschuss_gibt_frei(self):
        self.assertTrue(_frei_nach_10_min(2700.9, 0.0))

    def test_spaetschicht_entladung_zaehlt_nicht_als_bezug(self):
        """PVmitSpeicher: die gewollte Akku-Entladung (Offset) steckt im
        Bezug-Signal, darf den Überschuss aber nicht wegnehmen."""
        self.assertTrue(_frei_nach_10_min(2700.9, 3000.0, lademerker="PVmitSpeicher",
                                          offset=3000.0))


if __name__ == "__main__":
    unittest.main()
