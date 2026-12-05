"""SOC-Schätzung bei Auto offline (Port von sensor.ev1_soc_effektiv und
automation.ev1_soc_puffer_schreiben_fallback_bei_auto_offline).

Lokal:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import unittest

from _laden import modul

S = modul("soc")
K = 0.854
P = S.Puffer(soc=22.5, zaehler=13_776_000)


class Effektiv(unittest.TestCase):

    def test_echter_wert_hat_vorrang(self):
        self.assertEqual(S.effektiv(60.0, P, 13_800_000, K), (60.0, False))
        self.assertEqual(S.effektiv(0.0, P, 13_800_000, K), (0.0, False))

    def test_offline_fortschreiben(self):
        # Messnacht 01./02.12.: 41,795 kWh -> +48,9 Punkte
        wert, geschaetzt = S.effektiv(None, P, 13_776_000 + 41_795, K)
        self.assertTrue(geschaetzt)
        self.assertAlmostEqual(wert, 71.4, places=1)

    def test_hoechstens_100(self):
        self.assertEqual(S.geschaetzt(P, 13_776_000 + 100_000, K), 100.0)

    def test_leerer_puffer_meldet_nichts_statt_voll(self):
        """Fallstrick 03.12.: 0 % + Lebensdauerzähler -> 'voll'."""
        self.assertEqual(S.effektiv(None, S.Puffer(), 13_776_000, K), (None, True))
        self.assertIsNone(S.geschaetzt(S.Puffer(0, 13_776_000), 13_800_000, K))

    def test_zaehlerreset_und_zaehler_weg(self):
        self.assertIsNone(S.geschaetzt(P, 1_000, K))
        self.assertIsNone(S.geschaetzt(P, None, K))

    def test_ohne_laden_bleibt_der_puffer(self):
        self.assertEqual(S.geschaetzt(P, P.zaehler, K), 22.5)


class Abgleich(unittest.TestCase):

    def test_puffer_neu(self):
        neu, fehler = S.abgleich(40.0, P, 13_790_000, K)
        self.assertEqual(neu, S.Puffer(40.0, 13_790_000))

    def test_fehler_vor_dem_ueberschreiben(self):
        # 8,54 kWh -> Schätzung 32,5; echt 34 -> +1,5 (Schätzung zu niedrig)
        _, fehler = S.abgleich(34.0, P, 13_776_000 + 8_540, K)
        self.assertEqual(fehler, 1.5)

    def test_kein_fehler_unter_1_kwh(self):
        _, fehler = S.abgleich(23.0, P, 13_776_000 + 900, K)
        self.assertIsNone(fehler)

    def test_erster_abgleich_ohne_fehler(self):
        neu, fehler = S.abgleich(50.0, S.Puffer(), 13_776_000, K)
        self.assertIsNone(fehler)
        self.assertTrue(neu.gefuellt)


class Ladebedarf(unittest.TestCase):

    def test_bis_ziel(self):
        self.assertEqual(S.ladebedarf(35, 70, K), 29.89)
        self.assertEqual(S.ladebedarf(80, 70, K), 0.0)
        self.assertIsNone(S.ladebedarf(None, 70, K))
        self.assertIsNone(S.ladebedarf(50, None, K))


if __name__ == "__main__":
    unittest.main()
