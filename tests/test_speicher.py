"""Nachladung des Hausakkus (speicher.py).

Lokal:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

from datetime import date, datetime
import unittest

from _laden import modul

S = modul("speicher")

KAP = 12.8
# Grundverbrauch je Stunde (kWh), flach 0,5 kWh -> 12 kWh am Tag
FLACH = {h: 0.5 for h in range(24)}


class Woerter(unittest.TestCase):

    def test_wie_die_alte_automation(self):
        # In HA gegengerechnet (15.12.2026): -2500.0 -> [16384, 50460]
        self.assertEqual(S.woerter(2500), [16384, 50460])

    def test_3000_watt(self):
        # -3000.0 = 0xC53B8000 -> CDAB [0x8000, 0xC53B]
        self.assertEqual(S.woerter(3000), [0x8000, 0xC53B])

    def test_stopp(self):
        self.assertEqual(S.STOPP_WOERTER, [0, 0])


class ZielSoc(unittest.TestCase):

    def test_ohne_pv_reicht_bis_mitternacht(self):
        # 04:30-24:00 = 19,5 h × 0,5 kWh = 9,75 kWh + Reserve 1,28 -> 87 %
        z = S.ziel_soc({}, FLACH, 4.5, KAP, 10, 90, 1.0)
        self.assertEqual(z.soc, 87)
        self.assertEqual(z.grund, "bilanz")

    def test_ohne_prognose_wie_ohne_pv(self):
        z = S.ziel_soc(None, FLACH, 4.5, KAP, 10, 90, 1.0)
        self.assertEqual(z.soc, 87)
        self.assertIn("PV-Prognose fehlt", z.herleitung)

    def test_max_soc_deckelt(self):
        z = S.ziel_soc({}, FLACH, 4.5, KAP, 10, 85, 1.15)
        self.assertEqual(z.soc, 85)
        self.assertEqual(z.grund, "max")

    def test_sonniger_tag_nur_morgenluecke(self):
        # PV 9-17 Uhr je 3 kWh: Akku füllt sich mittags, Abend aus PV-Rest.
        # Nötig nur die Morgenlücke 04:30-09:00 = 4,5 h × 0,5 = 2,25 kWh
        pv = {h: 3.0 for h in range(9, 17)}
        z = S.ziel_soc(pv, FLACH, 4.5, KAP, 10, 90, 1.0)
        self.assertLessEqual(z.soc, 28)          # (1,28 + 2,25) / 12,8 = 27,6 %
        self.assertGreaterEqual(z.soc, 27)

    def test_mittags_voll_abends_wieder_leer(self):
        # Viel PV mittags, aber der Akku kann nur bis voll: der Abend muss
        # aus dem vollen Akku reichen, Nachtladen hilft da nicht mehr.
        pv = {h: 5.0 for h in range(10, 14)}
        verbrauch = {h: (1.0 if h >= 14 else 0.3) for h in range(24)}
        z = S.ziel_soc(pv, verbrauch, 4.5, KAP, 10, 90, 1.0)
        self.assertLess(z.soc, 30)

    def test_ohne_profil_max_soc(self):
        z = S.ziel_soc({}, None, 4.5, KAP, 10, 90, 1.15)
        self.assertEqual(z.soc, 90)
        self.assertEqual(z.grund, "ohne_profil")

    def test_reserve_als_untergrenze(self):
        pv = {h: 5.0 for h in range(5, 23)}
        z = S.ziel_soc(pv, {h: 0.1 for h in range(24)}, 4.5, KAP, 10, 90, 1.0)
        self.assertEqual(z.soc, 11)              # Reserve 10 % + erste halbe Stunde
        z = S.ziel_soc(pv, {h: 0.0 for h in range(24)}, 4.5, KAP, 10, 90, 1.0)
        self.assertEqual(z.soc, 10)
        self.assertEqual(z.grund, "reserve")


class Band(unittest.TestCase):

    def test_band(self):
        self.assertEqual(S.band(60, 5, 90), (55, 65))
        self.assertEqual(S.band(88, 5, 90), (83, 90))      # oben gedeckelt

    def test_vollladung(self):
        self.assertEqual(S.band(60, 5, 90, voll=True), (100, 100))


class Startzeit(unittest.TestCase):

    def test_so_spaet_wie_moeglich(self):
        ende = datetime(2026, 12, 16, 4, 30)
        beginn = datetime(2026, 12, 16, 0, 5)
        # 40 % -> 65 %: 3,2 kWh bei 2,5 kW = 1,28 h -> 03:13
        t = S.startzeit(40, 65, KAP, 2500, ende, beginn)
        self.assertEqual((t.hour, t.minute), (3, 13))

    def test_nicht_vor_fensterbeginn(self):
        ende = datetime(2026, 12, 16, 4, 30)
        beginn = datetime(2026, 12, 16, 0, 5)
        # 0 -> 90 %: 11,5 kWh / 2,5 kW = 4,6 h -> vor 00:05
        self.assertEqual(S.startzeit(0, 90, KAP, 2500, ende, beginn), beginn)


class Entscheiden(unittest.TestCase):

    BASIS = dict(aktiv=True, im_fenster=True, modus_ok=True, laedt=False, soc=40.0,
                 unten=55.0, oben=65.0, startzeit_erreicht=True)

    def e(self, **kw):
        return S.entscheiden(**{**self.BASIS, **kw})

    def test_start(self):
        self.assertEqual(self.e(), S.LADEN)

    def test_wartet_auf_startzeit(self):
        self.assertIsNone(self.e(startzeit_erreicht=False))

    def test_im_band_kein_start(self):
        self.assertIsNone(self.e(soc=60))

    def test_laeuft_weiter_trotz_startzeit(self):
        self.assertEqual(self.e(laedt=True, soc=60, startzeit_erreicht=False), S.WEITER)

    def test_stopp_ueber_oberer_grenze_fensterende_schalter_modus(self):
        self.assertEqual(self.e(laedt=True, soc=66), S.STOPP)
        self.assertEqual(self.e(laedt=True, im_fenster=False), S.STOPP)
        self.assertEqual(self.e(laedt=True, aktiv=False), S.STOPP)
        self.assertEqual(self.e(laedt=True, modus_ok=False), S.STOPP)

    def test_ohne_externen_modus_kein_start(self):
        self.assertIsNone(self.e(modus_ok=False))

    def test_vollladung_stoppt_bei_100(self):
        self.assertEqual(self.e(laedt=True, soc=99, unten=100, oben=100), S.WEITER)
        self.assertEqual(self.e(laedt=True, soc=100, unten=100, oben=100), S.STOPP)


class Vollladung(unittest.TestCase):

    def test_alle_14_tage_im_winter(self):
        heute = date(2026, 12, 15)
        self.assertTrue(S.vollladung_faellig(date(2026, 12, 1), heute, 14, True))
        self.assertFalse(S.vollladung_faellig(date(2026, 12, 2), heute, 14, True))
        self.assertTrue(S.vollladung_faellig(None, heute, 14, True))

    def test_nicht_im_sommer_und_nicht_wenn_aus(self):
        self.assertFalse(S.vollladung_faellig(None, date(2026, 6, 15), 14, True))
        self.assertFalse(S.vollladung_faellig(None, date(2026, 12, 15), 14, False))


if __name__ == "__main__":
    unittest.main()


class SocPrognose(unittest.TestCase):
    """SOC zum Fensterbeginn (seit 0.2.0): nur Anzeige des Ladestarts."""

    def test_abends_entladen(self):
        # 60 % von 12,8 kWh = 7,68; 5 h × 0,5 kWh = 2,5 -> 5,18 kWh = 40,5 %
        self.assertEqual(S.soc_prognose(60, [(0.0, 0.5)] * 5, KAP, 10), 40.5)

    def test_nie_unter_reserve(self):
        self.assertEqual(S.soc_prognose(20, [(0.0, 1.0)] * 10, KAP, 10), 10.0)

    def test_schon_unter_reserve_bleibt(self):
        # Reserve gerade erhöht: der Akku entlädt nicht weiter, lädt aber auch nicht
        self.assertEqual(S.soc_prognose(5, [(0.0, 0.5)] * 3, KAP, 10), 5.0)

    def test_pv_laedt_bis_voll(self):
        self.assertEqual(S.soc_prognose(90, [(3.0, 0.2)] * 2, KAP, 10), 100.0)

    def test_ohne_scheiben_unveraendert(self):
        self.assertEqual(S.soc_prognose(55, [], KAP, 10), 55.0)
