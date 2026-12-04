"""Fehlwert-Politik: Karenz und "nie 0 als Ersatz".

Beschlossen 04.12.2026: bis KARENZ_S gilt der letzte gültige Wert, danach
None (die sichere Richtung entscheidet logik.py). EV-Budget: Karenz 0.
"""

from __future__ import annotations

import unittest

from _laden import modul

E = modul("eingaben")


class Zahl(unittest.TestCase):

    def test_ungueltige_zustaende_sind_none_nicht_null(self):
        # Fallstrick float(0): Ein fehlender Wert darf nie als 0 durchgehen.
        for roh in (None, "", "unknown", "unavailable", "abc"):
            self.assertIsNone(E.zahl(roh), roh)

    def test_echte_null_bleibt_null(self):
        self.assertEqual(E.zahl("0"), 0.0)
        self.assertEqual(E.zahl("0.0"), 0.0)

    def test_zahl(self):
        self.assertEqual(E.zahl("1234.5"), 1234.5)


class Karenz(unittest.TestCase):

    def test_gueltiger_wert(self):
        h = E.Haltewert(60)
        self.assertEqual(h.lesen("500", 0), E.Lesung(500.0, False, None))

    def test_einzelner_aussetzer_aendert_nichts(self):
        # Modbus-Timeout: ein unavailable zwischen zwei gültigen Werten.
        h = E.Haltewert(60)
        h.lesen("500", 0)
        lesung = h.lesen("unavailable", 10)
        self.assertEqual(lesung.wert, 500.0)
        self.assertTrue(lesung.ueberbrueckt)
        self.assertEqual(h.lesen("480", 20), E.Lesung(480.0, False, None))

    def test_nach_karenz_kein_wert(self):
        h = E.Haltewert(60)
        h.lesen("500", 0)
        h.lesen("unavailable", 10)       # fehlt seit 10
        self.assertEqual(h.lesen("unavailable", 69).wert, 500.0)
        lesung = h.lesen("unavailable", 70)
        self.assertIsNone(lesung.wert)
        self.assertEqual(lesung.fehlt_seit, 10)

    def test_nie_gueltig_gewesen_sofort_none(self):
        # Nach einem Neustart gibt es keinen letzten Wert zum Halten.
        h = E.Haltewert(60)
        self.assertIsNone(h.lesen("unavailable", 0).wert)

    def test_rueckkehr_setzt_karenz_zurueck(self):
        h = E.Haltewert(60)
        h.lesen("500", 0)
        h.lesen("unavailable", 10)
        h.lesen("400", 50)
        h.lesen("unavailable", 100)      # neuer Ausfall ab 100
        self.assertEqual(h.lesen("unavailable", 159).wert, 400.0)

    def test_ev_budget_ohne_karenz(self):
        # Fallstrick "Fail-safe bei fehlenden Werten": ein gehaltenes Budget
        # lässt die Wallbox mit 16 A weiterladen. Karenz 0 -> sofort None.
        h = E.Haltewert(0)
        h.lesen("7000", 0)
        self.assertIsNone(h.lesen("unavailable", 0).wert)


if __name__ == "__main__":
    unittest.main()
