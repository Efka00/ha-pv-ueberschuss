"""Leistung einer Last lernen (lastlernen.py).

Lokal:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import unittest

from _laden import modul

L = modul("lastlernen")
T = modul("lasttypen")


class Schwelle(unittest.TestCase):

    def test_zehn_prozent_auf_zehn_watt(self):
        self.assertEqual(L.schwelle(330), 360)     # 363 -> 360
        self.assertEqual(L.schwelle(176), 190)     # 193.6 -> 190
        self.assertEqual(L.schwelle(1500), 1650)

    def test_kein_mindestaufschlag(self):
        # Entschieden 14.12.2026: nur 10 %, kein Boden in Watt
        self.assertEqual(L.schwelle(100), 110)


class Quantil(unittest.TestCase):

    def test_quantil(self):
        self.assertEqual(L.quantil([1, 2, 3, 4, 5], 0.5), 3)
        self.assertAlmostEqual(L.quantil(range(0, 101), 0.8), 80)
        self.assertIsNone(L.quantil([]))


class Lernen(unittest.TestCase):

    def test_erst_ab_mindestzahl(self):
        lerner = L.Lerner({})
        for _ in range(L.MIN_PROBEN - 1):
            lerner.probe("betrieb", 330, 300)
        self.assertIsNone(lerner.gelernt("betrieb"))
        lerner.probe("betrieb", 330, 300)
        self.assertEqual(lerner.gelernt("betrieb"), 330)

    def test_leerlauf_zaehlt_nicht(self):
        # Klima nur mit Lüfter (5-120 W) bei 500 W Bezug
        lerner = L.Lerner({})
        self.assertFalse(lerner.probe("cool", 120, 500))
        self.assertFalse(lerner.probe("cool", 0, 500))
        self.assertTrue(lerner.probe("cool", 200, 500))

    def test_quantil_traegt_den_start(self):
        # Inverter: 20 % der Zeit 500 W (Start), sonst 200 W -> Schwelle muss
        # nahe an den hohen Werten liegen, nicht am Mittelwert (260 W)
        lerner = L.Lerner({})
        for i in range(100):
            lerner.probe("cool", 500 if i % 5 == 0 else 200, 300)
        self.assertGreaterEqual(lerner.gelernt("cool"), 200)
        self.assertGreater(L.quantil([500] * 21 + [200] * 79), 260)

    def test_alte_werte_fallen_heraus(self):
        daten: dict = {}
        lerner = L.Lerner(daten)
        for _ in range(L.MAX_PROBEN):
            lerner.probe("betrieb", 1500, 1400)
        for _ in range(L.MAX_PROBEN):
            lerner.probe("betrieb", 1100, 1400)
        self.assertEqual(len(daten["betrieb"]), L.MAX_PROBEN)
        self.assertEqual(lerner.gelernt("betrieb"), 1100)

    def test_schluessel_getrennt(self):
        lerner = L.Lerner({})
        for _ in range(L.MIN_PROBEN):
            lerner.probe("cool", 400, 500)
            lerner.probe("heat", 1200, 500)
        self.assertEqual(lerner.gelernt("cool"), 400)
        self.assertEqual(lerner.gelernt("heat"), 1200)


class Typen(unittest.TestCase):

    def test_lernende_typen_ohne_regler_einschalten(self):
        for name in ("pool_pumpe", "pool_waermepumpe", "klima", "entfeuchter"):
            typ = T.LASTTYPEN[name]
            self.assertTrue(typ.lernt, name)
            self.assertNotIn("einschalten_ab",
                             {r.schluessel for r in T.alle_regler(typ)}, name)

    def test_wallbox_lernt_nicht(self):
        typ = T.LASTTYPEN["wallbox"]
        self.assertFalse(typ.lernt)
        self.assertIn("einschalten_ab", {r.schluessel for r in T.alle_regler(typ)})

    def test_klima_wartet_auf_kompressor(self):
        self.assertGreaterEqual(T.LASTTYPEN["klima"].anlauf_s, 600)
        self.assertGreater(T.LASTTYPEN["pool_waermepumpe"].anlauf_s,
                           T.LASTTYPEN["entfeuchter"].anlauf_s)


if __name__ == "__main__":
    unittest.main()



class Reservierung(unittest.TestCase):
    """Die Zuteilung reserviert beim Einschalten die gelernte Leistung."""

    def test_rest_nach_einschalten(self):
        import _szenario as sz
        haus = sz.Haus(nur=["luftentfeuchter"])
        haus.setze("luftentfeuchter", ein=360, reserve_w=330)
        e = haus.zyklus(0, ueberschuss=1000, engage_confirm=0, engage_delay=0)
        self.assertTrue(e.lasten["luftentfeuchter"].frei)
        self.assertEqual(e.rest, 1000 - 330)

    def test_ohne_gelernt_nennleistung(self):
        import _szenario as sz
        haus = sz.Haus(nur=["luftentfeuchter"])
        e = haus.zyklus(0, ueberschuss=1000, engage_confirm=0, engage_delay=0)
        self.assertEqual(e.rest, 1000 - 300)
