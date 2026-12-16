"""Ladeplanung des Autos (Port von ev_minsoc_planer 1.7 und ev1_soc_einstellen).

Lokal:  python3 -m unittest discover -s tests -v

Die Erwartungen stammen aus der App (CONFIG-Block 1.7) und der Automation
(Stand 05.12.2026): Frei 35, Früh 50, Spät 40..55, SRB 60..70, SRB-WE 40,
PV 8..25 kWh, Nachmittag 20 kWh, Winter-Untergrenze aus dem Regler.
"""

from __future__ import annotations

import unittest

from _laden import modul

P = modul("ladeplan")

E = P.Einstellungen(wintermodus=False)
# Mo 07.12.2026, Sa 12.12.2026, Juni-Werktag (kein Wintermonat)
MO, SA, JUNI = "2026-12-07", "2026-12-12", "2026-06-10"


def g(schicht="FREI", datum=MO, vor=None, nach=None):
    return P.Grundlage(datum, schicht, vor, nach)


class Schicht(unittest.TestCase):

    def test_rangfolge(self):
        self.assertEqual(P.schicht(["F", "S"]), "S")
        self.assertEqual(P.schicht(["S", "SRB"]), "SRB")
        self.assertEqual(P.schicht(["SRB", "U"]), "U")
        self.assertEqual(P.schicht([]), "FREI")

    def test_srb_vor_s(self):
        # "SRB" beginnt mit S – muss trotzdem SRB sein
        self.assertEqual(P.code_aus_titel("srb 13-22"), "SRB")
        self.assertEqual(P.code_aus_titel(" S"), "S")
        self.assertEqual(P.code_aus_titel("Geburtstag"), "FREI")
        self.assertEqual(P.code_aus_titel(None), "FREI")

    def test_anzeige(self):
        self.assertEqual(P.anzeige("SRB", True), "srb_we")
        self.assertEqual(P.anzeige("SRB", False), "srb")
        self.assertEqual(P.anzeige("U", False), "urlaub")
        self.assertTrue(set(P.ANZEIGE) >= {P.anzeige(c, w) for c in P.RANG for w in (0, 1)})

    def test_spaet_fahrt(self):
        self.assertTrue(P.spaet_fahrt("S", True))
        self.assertTrue(P.spaet_fahrt("SRB", False))
        self.assertFalse(P.spaet_fahrt("SRB", True))
        self.assertFalse(P.spaet_fahrt("F", False))


class Nachtziel(unittest.TestCase):

    def test_feste_werte(self):
        self.assertEqual(P.nachtziel(g("F"), E)[0], 50)
        self.assertEqual(P.nachtziel(g("FREI"), E)[0], 35)
        self.assertEqual(P.nachtziel(g("U"), E)[0], 35)
        self.assertEqual(P.nachtziel(g("SRB", SA), E)[0], 40)

    def test_spaet_pv_gekoppelt(self):
        self.assertEqual(P.nachtziel(g("S", vor=30), E)[0], 40)     # viel Sonne
        self.assertEqual(P.nachtziel(g("S", vor=5), E)[0], 55)      # wenig
        # halbe Spanne (16,5 kWh) -> 47,5 -> 5er-Schritt
        self.assertIn(P.nachtziel(g("S", vor=16.5), E)[0], (45, 50))
        self.assertEqual(P.nachtziel(g("SRB", vor=30), E)[0], 60)
        self.assertEqual(P.nachtziel(g("SRB", vor=0), E)[0], 70)

    def test_ohne_prognose_kein_rabatt(self):
        # Fehlwert = sichere Seite (oberer Wert), nie "viel Sonne"
        self.assertEqual(P.nachtziel(g("S", vor=None), E)[0], 55)
        self.assertEqual(P.nachtziel(g("SRB", vor=None), E)[0], 70)

    def test_winter_ist_untergrenze(self):
        w = P.Einstellungen(wintermodus=True, winter_boden=50)
        self.assertEqual(P.nachtziel(g("FREI"), w)[0], 50)          # angehoben
        self.assertEqual(P.nachtziel(g("SRB", vor=0), w)[0], 70)    # bleibt höher
        self.assertEqual(P.nachtziel(g("FREI", JUNI), w)[0], 35)    # kein Wintermonat
        aus = P.Einstellungen(wintermodus=False, winter_boden=50)
        self.assertEqual(P.nachtziel(g("FREI"), aus)[0], 35)

    def test_herleitung_lesbar(self):
        _, wie = P.nachtziel(g("S", vor=None), E)
        self.assertIn("unbekannt", wie)


class Nachmittag(unittest.TestCase):

    def test_nur_spaet_fahrtage(self):
        self.assertTrue(P.nachmittag_reicht(g("S", nach=25), E))
        self.assertTrue(P.nachmittag_reicht(g("SRB", nach=20), E))
        self.assertFalse(P.nachmittag_reicht(g("SRB", SA, nach=30), E))
        self.assertFalse(P.nachmittag_reicht(g("FREI", nach=30), E))
        self.assertFalse(P.nachmittag_reicht(g("F", nach=30), E))

    def test_zu_wenig_oder_unbekannt(self):
        self.assertFalse(P.nachmittag_reicht(g("S", nach=19.9), E))
        self.assertFalse(P.nachmittag_reicht(g("S", nach=None), E))


class Vorraenge(unittest.TestCase):
    """Fallstrick: Tageswerte werden nie umgeschrieben."""

    def test_ausserhalb_fenster_tageswerte(self):
        self.assertEqual(P.grenzen(20, 90, False, 70, True), (20, 90))

    def test_nachtziel_im_fenster(self):
        self.assertEqual(P.grenzen(20, 90, True, 70, False), (70, 90))

    def test_tageswert_hoeher_gewinnt(self):
        self.assertEqual(P.grenzen(80, 90, True, 70, False), (80, 90))

    def test_decke_wird_mitgezogen(self):
        self.assertEqual(P.grenzen(20, 60, True, 70, False), (70, 70))

    def test_octopus_im_fenster(self):
        self.assertEqual(P.grenzen(20, 90, True, 70, True), (100, 110))

    def test_ohne_plan(self):
        self.assertEqual(P.grenzen(20, 90, True, None, False), (20, 90))

    def test_fenster(self):
        self.assertTrue(P.im_fenster("00:00:00", "00:00:00", "05:00:00"))
        self.assertTrue(P.im_fenster("04:59:59", "00:00:00", "05:00:00"))
        self.assertFalse(P.im_fenster("05:00:00", "00:00:00", "05:00:00"))
        self.assertFalse(P.im_fenster("23:59:59", "00:00:00", "05:00:00"))


class Grundlage(unittest.TestCase):

    def test_speichern_und_laden(self):
        a = g("S", vor=12.5, nach=None)
        self.assertEqual(P.Grundlage.aus_dict(a.als_dict()), a)
        self.assertIsNone(P.Grundlage.aus_dict(None))
        self.assertIsNone(P.Grundlage.aus_dict({}))


if __name__ == "__main__":
    unittest.main()
