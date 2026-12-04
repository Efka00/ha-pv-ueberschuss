"""Filtrations-Quota der Pool-Pumpe (Ersatz der Template-Helfer).

Lokal:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import unittest

from _laden import modul

P = modul("pool")


def soll(temp):
    return P.soll_stunden(temp, 7800, 3500)


class Soll(unittest.TestCase):
    """Werte wie sensor.poolpumpe_quota_soll."""

    def test_kalt_mindestens_drei_umwaelzungen(self):
        self.assertEqual(soll(-5.9), 6.7)     # Stand 04.12.2026
        self.assertEqual(soll(21), 6.7)       # 21/7 = 3

    def test_warm_steigt(self):
        self.assertEqual(soll(28), 8.9)       # 4 Umwälzungen

    def test_hoechstens_fuenf_umwaelzungen(self):
        self.assertEqual(soll(35), 11.1)
        self.assertEqual(soll(40), 11.1)


class Fallback(unittest.TestCase):
    """Wie binary_sensor.poolpumpe_quota_fallback."""

    def test_genug_zeit_kein_fallback(self):
        self.assertFalse(P.fallback(6.7, 2.0, 10.0))

    def test_zeit_wird_knapp(self):
        # Rest 4,7 h, noch 4,9 h bis 22 Uhr -> 4,7 >= 4,65
        self.assertTrue(P.fallback(6.7, 2.0, 4.9))

    def test_quota_erfuellt(self):
        self.assertFalse(P.fallback(6.7, 9.2, 1.0))

    def test_nach_abschaltung_nie(self):
        self.assertFalse(P.fallback(6.7, 0.0, 0.0))
        self.assertFalse(P.fallback(6.7, 0.0, -1.0))


if __name__ == "__main__":
    unittest.main()
