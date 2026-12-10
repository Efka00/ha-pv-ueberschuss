"""Tagesbilanz: Verbrauchsprofil, Kalibrierung, Spielraum bis PV-Ende.

Lokal:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

from datetime import date, datetime
import unittest

from _laden import modul

P = modul("prognose")

MI = date(2026, 12, 9)          # Mittwoch
SA = date(2026, 12, 12)


def profil_flach(kwh=0.8):
    p = P.Profil()
    for t in P.TAGARTEN:
        p.werte[t] = [kwh] * 24
    return p


class Profil(unittest.TestCase):

    def test_tagart(self):
        self.assertEqual(P.tagart(MI), P.WERKTAG)
        self.assertEqual(P.tagart(SA), P.WOCHENENDE)

    def test_lernen_gleitend(self):
        p = P.Profil()
        p.lernen(P.WERKTAG, 18, 2.0)
        self.assertEqual(p.wert(P.WERKTAG, 18), 2.0)            # erster Wert direkt
        p.lernen(P.WERKTAG, 18, 1.0)
        self.assertAlmostEqual(p.wert(P.WERKTAG, 18), 1.8)      # 2 + 0,2 · (1 − 2)

    def test_rueckfall_andere_tagart(self):
        p = P.Profil()
        p.lernen(P.WERKTAG, 7, 1.5)
        self.assertEqual(p.wert(P.WOCHENENDE, 7), 1.5)
        self.assertIsNone(p.wert(P.WOCHENENDE, 8))

    def test_speichern_laden_und_fortschritt(self):
        p = P.Profil()
        p.lernen(P.WOCHENENDE, 10, 0.7)
        q = P.Profil.aus_dict(p.als_dict())
        self.assertEqual(q.wert(P.WOCHENENDE, 10), 0.7)
        self.assertEqual(q.gelernt, 1)
        self.assertEqual(P.Profil.aus_dict(None).gelernt, 0)

    def test_aus_verlauf_mittel_je_tagart(self):
        p = P.profil_aus_verlauf([
            (datetime(2026, 12, 8, 18), 2.0), (datetime(2026, 12, 9, 18), 1.0),   # Di, Mi
            (datetime(2026, 12, 12, 18), 3.0),                                     # Sa
            (datetime(2026, 12, 9, 19), -5.0),                                     # Unsinn
        ])
        self.assertEqual(p.wert(P.WERKTAG, 18), 1.5)
        self.assertEqual(p.wert(P.WOCHENENDE, 18), 3.0)
        self.assertIsNone(p.werte[P.WERKTAG][19])


class Kalibrierung(unittest.TestCase):

    def test_median_ist_durch_prognose(self):
        # Winter: Solcast liegt meist bei der Hälfte (VF-Vorschlag "Ø 200 %")
        self.assertEqual(P.vertrauen([(2.0, 4.0), (3.0, 6.0), (2.5, 1.0), (4.0, 8.0)]), 2.0)

    def test_zu_wenige_tage(self):
        self.assertIsNone(P.vertrauen([(2.0, 4.0), (3.0, 6.0)]))

    def test_kleine_prognose_zaehlt_nicht(self):
        self.assertIsNone(P.vertrauen([(0.2, 3.0), (0.5, 2.0), (2.0, 4.0), (2.0, 4.0)]))

    def test_grenzen(self):
        self.assertEqual(P.vertrauen([(1.0, 9.0)] * 3), 3.0)
        self.assertEqual(P.vertrauen([(10.0, 0.5)] * 3), 0.3)

    def test_nur_die_letzten_tage(self):
        tage = [(2.0, 2.0)] * 20 + [(2.0, 4.0)] * 14
        self.assertEqual(P.vertrauen(tage), 2.0)


STUNDEN = [(8, 0.0106), (9, 0.1621), (10, 0.1331), (11, 0.5066), (12, 0.3541),
           (13, 0.0876), (14, 0.0809), (15, 0.035)]          # Solcast 10.12.2026


class Reststunden(unittest.TestCase):

    def test_form_mal_summe(self):
        rest = P.pv_reststunden(STUNDEN, 2.3374, None, datetime(2026, 12, 10, 6, 0))
        self.assertAlmostEqual(sum(k for _, k in rest), 2.3374, places=4)

    def test_angebrochene_stunde_anteilig(self):
        rest = dict(P.pv_reststunden(STUNDEN, 2.0, 0.0, datetime(2026, 12, 10, 14, 30)))
        self.assertEqual(set(rest), {14, 15})
        voll14 = 0.0809 / sum(k for _, k in STUNDEN) * 2.0
        self.assertAlmostEqual(rest[14], voll14 / 2)

    def test_carport_dazu(self):
        rest = P.pv_reststunden(STUNDEN, 2.0, 1.0, datetime(2026, 12, 10, 6, 0))
        self.assertAlmostEqual(sum(k for _, k in rest), 3.0)

    def test_ohne_prognose(self):
        self.assertIsNone(P.pv_reststunden([], 2.0, 0, datetime(2026, 12, 10, 6)))
        self.assertIsNone(P.pv_reststunden(STUNDEN, None, 0, datetime(2026, 12, 10, 6)))

    def test_verbrauch_bis_stunde(self):
        rest = P.verbrauch_reststunden(profil_flach(1.0), datetime(2026, 12, 10, 13, 15), 15)
        self.assertAlmostEqual(sum(k for _, k in rest), 0.75 + 1 + 1)

    def test_verbrauch_ungelernt(self):
        self.assertIsNone(P.verbrauch_reststunden(P.Profil(), datetime(2026, 12, 10, 13), 15))


class Bilanz(unittest.TestCase):

    def test_sonniger_tag_spielraum(self):
        # 10 kWh PV ab jetzt (12–14 Uhr), 0,5 kWh/h Verbrauch, Akku 50 % von 12,8
        pv = [(12, 4.0), (13, 4.0), (14, 2.0)]
        b = P.bilanz(pv, profil_flach(0.5), 50, 12.8, 1.0, datetime(2026, 12, 10, 12, 0))
        self.assertAlmostEqual(b.pv_rest, 10.0)
        self.assertAlmostEqual(b.verbrauch_rest, 1.5)
        self.assertAlmostEqual(b.akku_fehlt, 6.4)
        self.assertAlmostEqual(b.spielraum, 2.1)
        self.assertEqual(b.pv_ende, datetime(2026, 12, 10, 15, 0))
        # 12 Uhr: netto 3,5 kWh, 13 Uhr: es fehlen noch 2,9 von 3,5 -> 13:49:43
        self.assertEqual((b.voll_um.hour, b.voll_um.minute), (13, 49))

    def test_kalibrierung_wirkt(self):
        pv = [(12, 1.0)]
        b = P.bilanz(pv, profil_flach(0.0), 100, 12.8, 2.0, datetime(2026, 12, 10, 12, 0))
        self.assertAlmostEqual(b.pv_rest, 2.0)
        self.assertAlmostEqual(b.spielraum, 2.0)

    def test_wird_nicht_voll(self):
        b = P.bilanz([(12, 1.0)], profil_flach(0.8), 30, 12.8, 1.0,
                     datetime(2026, 12, 10, 12, 0))
        self.assertLess(b.spielraum, 0)
        self.assertIsNone(b.voll_um)

    def test_pv_vorbei(self):
        b = P.bilanz([], profil_flach(), 60, 10.0, 1.0, datetime(2026, 12, 10, 18, 0))
        self.assertEqual(b.pv_rest, 0.0)
        self.assertAlmostEqual(b.spielraum, -4.0)
        self.assertIsNone(b.pv_ende)

    def test_fehlwerte_kein_spielraum(self):
        jetzt = datetime(2026, 12, 10, 12, 0)
        self.assertIsNone(P.bilanz(None, profil_flach(), 50, 12.8, 1.0, jetzt).spielraum)
        self.assertIsNone(P.bilanz([(12, 1.0)], profil_flach(), None, 12.8, 1.0, jetzt).spielraum)
        self.assertIsNone(P.bilanz([(12, 1.0)], P.Profil(), 50, 12.8, 1.0, jetzt).spielraum)

    def test_schon_voll(self):
        jetzt = datetime(2026, 12, 10, 12, 0)
        b = P.bilanz([(12, 1.0)], profil_flach(0.2), 100, 12.8, 1.0, jetzt)
        self.assertEqual(b.voll_um, jetzt)

    def test_akku_leert_sich_vor_der_sonne(self):
        # 8 Uhr: Verbrauch 2 > PV 0,5 -> Akku verliert 1,5; dann 9 Uhr +5
        pv = [(8, 0.5), (9, 5.0)]
        b = P.bilanz(pv, profil_flach(2.0), 90, 10.0, 1.0, datetime(2026, 12, 10, 8, 0))
        # fehlt: 1,0 + 1,5 = 2,5; 9 Uhr netto 3 -> nach 50 min voll
        self.assertEqual((b.voll_um.hour, b.voll_um.minute), (9, 50))


if __name__ == "__main__":
    unittest.main()
