"""Prioritäts-Rangliste (Ersatz für priority_normalizer.py).

Lokal:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import unittest

from _laden import modul

R = modul("rangliste")

# Stand der Helfer am 04.12.2026
HEUTE = {"poolpumpe": 1, "klima_ankleide": 2, "klima_schlafzimmer": 3,
         "wallbox": 4, "klima_wohnzimmer": 5, "poolheizung": 6,
         "klima_badezimmer": 7, "luftentfeuchter": 8}


class Einsortieren(unittest.TestCase):
    """Verhalten wie priority_normalizer: Verschieben in einer Liste."""

    def test_nach_hinten(self):
        neu = R.einsortieren(HEUTE, "klima_schlafzimmer", 5)
        self.assertEqual(neu["klima_schlafzimmer"], 5)
        self.assertEqual(neu["wallbox"], 3)
        self.assertEqual(neu["klima_wohnzimmer"], 4)
        self.assertEqual(neu["poolheizung"], 6)   # dahinter unverändert

    def test_nach_vorne(self):
        neu = R.einsortieren(HEUTE, "luftentfeuchter", 1)
        self.assertEqual(neu["luftentfeuchter"], 1)
        self.assertEqual(neu["poolpumpe"], 2)
        self.assertEqual(neu["klima_badezimmer"], 8)

    def test_immer_lueckenlos_und_eindeutig(self):
        for k in HEUTE:
            for ziel in range(-2, 12):
                neu = R.einsortieren(HEUTE, k, ziel)
                self.assertEqual(sorted(neu.values()), list(range(1, 9)), (k, ziel))

    def test_begrenzt_auf_1_bis_n(self):
        self.assertEqual(R.einsortieren(HEUTE, "poolpumpe", 99)["poolpumpe"], 8)
        self.assertEqual(R.einsortieren(HEUTE, "poolpumpe", 0)["poolpumpe"], 1)

    def test_kommazahl_wird_gerundet(self):
        self.assertEqual(R.einsortieren(HEUTE, "poolpumpe", 2.6)["poolpumpe"], 3)

    def test_gleicher_platz_aendert_nichts(self):
        self.assertEqual(R.einsortieren(HEUTE, "wallbox", 4), HEUTE)


class Normalisieren(unittest.TestCase):

    def test_heutiger_stand_bleibt(self):
        self.assertEqual(R.normalisieren(HEUTE, HEUTE), HEUTE)

    def test_neue_last_ans_ende(self):
        neu = R.normalisieren(HEUTE, list(HEUTE) + ["wallbox_carport"])
        self.assertEqual(neu["wallbox_carport"], 9)
        self.assertEqual(neu["poolpumpe"], 1)

    def test_geloeschte_last_hinterlaesst_keine_luecke(self):
        reihe = [k for k in HEUTE if k != "klima_schlafzimmer"]
        neu = R.normalisieren(HEUTE, reihe)
        self.assertNotIn("klima_schlafzimmer", neu)
        self.assertEqual(neu["wallbox"], 3)
        self.assertEqual(sorted(neu.values()), list(range(1, 8)))

    def test_doppelte_plaetze_nach_reihenfolge(self):
        neu = R.normalisieren({"a": 1, "b": 1, "c": 2}, ["b", "a", "c"])
        self.assertEqual(neu, {"b": 1, "a": 2, "c": 3})

    def test_alles_neu(self):
        self.assertEqual(R.normalisieren({}, ["x", "y"]), {"x": 1, "y": 2})


if __name__ == "__main__":
    unittest.main()
