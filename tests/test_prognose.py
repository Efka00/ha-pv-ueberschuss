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


STUNDEN = [(8, 0.0106), (9, 0.1621), (10, 0.1331), (11, 0.5066), (12, 0.3541),
           (13, 0.0876), (14, 0.0809), (15, 0.035)]          # Solcast 10.12.2026


class Reststunden(unittest.TestCase):

    def test_verbrauch_bis_stunde(self):
        rest = P.verbrauch_reststunden(profil_flach(1.0), datetime(2026, 12, 10, 13, 15), 15)
        self.assertAlmostEqual(sum(k for _, k in rest), 0.75 + 1 + 1)

    def test_verbrauch_ungelernt(self):
        self.assertIsNone(P.verbrauch_reststunden(P.Profil(), datetime(2026, 12, 10, 13), 15))


class Bilanz(unittest.TestCase):

    def test_sonniger_tag_spielraum(self):
        # 10 kWh PV ab jetzt (12–14 Uhr), 0,5 kWh/h Verbrauch, Akku 50 % von 12,8
        pv = [(12, 4.0), (13, 4.0), (14, 2.0)]
        b = P.bilanz(pv, profil_flach(0.5), 50, 12.8, datetime(2026, 12, 10, 12, 0))
        self.assertAlmostEqual(b.pv_rest, 10.0)
        self.assertAlmostEqual(b.verbrauch_rest, 1.5)
        self.assertAlmostEqual(b.akku_fehlt, 6.4)
        self.assertAlmostEqual(b.spielraum, 2.1)
        self.assertEqual(b.pv_ende, datetime(2026, 12, 10, 15, 0))
        # 12 Uhr: netto 3,5 kWh, 13 Uhr: es fehlen noch 2,9 von 3,5 -> 13:49:43
        self.assertEqual((b.voll_um.hour, b.voll_um.minute), (13, 49))

    def test_wird_nicht_voll(self):
        b = P.bilanz([(12, 1.0)], profil_flach(0.8), 30, 12.8,
                     datetime(2026, 12, 10, 12, 0))
        self.assertLess(b.spielraum, 0)
        self.assertIsNone(b.voll_um)

    def test_pv_vorbei(self):
        b = P.bilanz([], profil_flach(), 60, 10.0, datetime(2026, 12, 10, 18, 0))
        self.assertEqual(b.pv_rest, 0.0)
        self.assertAlmostEqual(b.spielraum, -4.0)
        self.assertIsNone(b.pv_ende)

    def test_fehlwerte_kein_spielraum(self):
        jetzt = datetime(2026, 12, 10, 12, 0)
        self.assertIsNone(P.bilanz(None, profil_flach(), 50, 12.8, jetzt).spielraum)
        self.assertIsNone(P.bilanz([(12, 1.0)], profil_flach(), None, 12.8, jetzt).spielraum)
        self.assertIsNone(P.bilanz([(12, 1.0)], P.Profil(), 50, 12.8, jetzt).spielraum)

    def test_schon_voll(self):
        jetzt = datetime(2026, 12, 10, 12, 0)
        b = P.bilanz([(12, 1.0)], profil_flach(0.2), 100, 12.8, jetzt)
        self.assertEqual(b.voll_um, jetzt)

    def test_akku_leert_sich_vor_der_sonne(self):
        # 8 Uhr: Verbrauch 2 > PV 0,5 -> Akku verliert 1,5; dann 9 Uhr +5
        pv = [(8, 0.5), (9, 5.0)]
        b = P.bilanz(pv, profil_flach(2.0), 90, 10.0, datetime(2026, 12, 10, 8, 0))
        # fehlt: 1,0 + 1,5 = 2,5; 9 Uhr netto 3 -> nach 50 min voll
        self.assertEqual((b.voll_um.hour, b.voll_um.minute), (9, 50))


class VollAnzeige(unittest.TestCase):
    """"Voll um" für die Anzeige (1.0.1): voll seit, Stand in Worten."""

    JETZT = datetime(2026, 12, 16, 4, 4)

    def test_voll_seit_bleibt_stehen(self):
        seit = P.voll_seit(None, 100, self.JETZT)
        self.assertEqual(seit, self.JETZT)
        spaeter = datetime(2026, 12, 16, 4, 7)
        self.assertEqual(P.voll_seit(seit, 100, spaeter), self.JETZT)

    def test_pendeln_um_99_haelt_voll_seit(self):
        self.assertEqual(P.voll_seit(self.JETZT, 99, datetime(2026, 12, 16, 5, 0)), self.JETZT)
        self.assertIsNone(P.voll_seit(None, 99, self.JETZT))      # nie voll gewesen

    def test_entladen_beendet_voll_seit(self):
        self.assertIsNone(P.voll_seit(self.JETZT, 98.5, datetime(2026, 12, 16, 6, 0)))

    def test_soc_unbekannt_aendert_nichts(self):
        self.assertEqual(P.voll_seit(self.JETZT, None, datetime(2026, 12, 16, 6, 0)), self.JETZT)

    def test_stand_in_worten(self):
        jetzt = datetime(2026, 12, 10, 12, 0)
        voll = P.bilanz([(12, 4.0), (13, 4.0), (14, 2.0)], profil_flach(0.5), 50, 12.8, jetzt)
        self.assertEqual(P.voll_stand(voll, None, jetzt), "wird voll um 13:49")
        nicht = P.bilanz([], profil_flach(), 35, 12.8, datetime(2026, 12, 10, 16, 17))
        self.assertEqual(P.voll_stand(nicht, None, jetzt),
                         "wird heute nicht voll (es fehlen 8,3 kWh)")
        self.assertEqual(P.voll_stand(nicht, datetime(2026, 12, 10, 4, 4), jetzt),
                         "voll seit 04:04")
        self.assertEqual(P.voll_stand(nicht, datetime(2026, 12, 9, 15, 0), jetzt),
                         "voll seit 09.12. 15:00")

    def test_stand_wert_fehlt(self):
        jetzt = datetime(2026, 12, 10, 12, 0)
        self.assertEqual(P.voll_stand(None, None, jetzt), "noch nicht gerechnet")
        ohne_soc = P.bilanz([(12, 1.0)], profil_flach(), None, 12.8, jetzt)
        self.assertEqual(P.voll_stand(ohne_soc, None, jetzt), "Wert fehlt: Ladestand (SOC)")
        ohne_pv = P.bilanz(None, profil_flach(), 50, 12.8, jetzt)
        self.assertEqual(P.voll_stand(ohne_pv, None, jetzt), "Wert fehlt: PV-Prognose")
        ohne_profil = P.bilanz([(12, 1.0)], P.Profil(), 50, 12.8, jetzt)
        self.assertEqual(P.voll_stand(ohne_profil, None, jetzt), "Wert fehlt: Verbrauchsprofil")


if __name__ == "__main__":
    unittest.main()


class DynamischerMinsoc(unittest.TestCase):
    """Reserve und Gate des dynamischen MinSOC (prognose.py 0.3.0)."""

    def test_reserve_aus_fehler_und_stunden(self):
        jetzt = datetime(2026, 12, 14, 10, 0)
        ende = datetime(2026, 12, 14, 16, 0)
        self.assertAlmostEqual(P.reserve(0.3, 5.0, ende, jetzt), 1.8)   # 0,3 × 6 h
        self.assertEqual(P.reserve(0.05, 5.0, ende, jetzt), 1.0)        # Mindestwert

    def test_reserve_ohne_gelernten_fehler(self):
        jetzt = datetime(2026, 12, 14, 10, 0)
        self.assertAlmostEqual(P.reserve(None, 10.0, None, jetzt), 3.0)  # 30 % PV-Rest
        self.assertEqual(P.reserve(None, None, None, jetzt), 1.0)

    def test_hysterese(self):
        self.assertFalse(P.minsoc_frei(1.5, 2.0, war_frei=False))
        self.assertTrue(P.minsoc_frei(2.0, 2.0, war_frei=False))
        self.assertTrue(P.minsoc_frei(1.2, 2.0, war_frei=True))         # bleibt offen
        self.assertFalse(P.minsoc_frei(0.9, 2.0, war_frei=True))        # unter halber Reserve
        self.assertFalse(P.minsoc_frei(None, 2.0, war_frei=True))

    def test_auto_verbraucht_das_budget(self):
        """Frage Martin 14.12.: Das Auto nimmt dem Akku nicht alles. Jede
        Stunde Laden senkt den Spielraum um das, was ins Auto ging."""
        spielraum, reserve, frei = 6.0, 2.0, False
        geladen = 0.0
        for _ in range(10):                         # Stunden mit 2,5 kWh ins Auto
            frei = P.minsoc_frei(spielraum, reserve, frei)
            if not frei:
                break
            spielraum -= 2.5
            geladen += 2.5
        self.assertFalse(frei)
        self.assertLessEqual(geladen, 6.0 - reserve / 2 + 2.5)
        self.assertGreaterEqual(spielraum, 0.0 - 2.5)


class Grundverbrauch(unittest.TestCase):
    """Hausverbrauch minus ALLE Lasten (seit 0.4.0, entschieden 16.12.2026)."""

    def test_alle_lasten_heraus(self):
        lasten = [("sensor.klima", 400.0), ("sensor.pumpe", 180.0), ("sensor.goe", 3000.0)]
        self.assertEqual(P.grundverbrauch(4000.0, lasten), 420.0)

    def test_geteilter_sensor_einmal(self):
        lasten = [("sensor.shelly", 500.0), ("sensor.shelly", 500.0)]
        self.assertEqual(P.grundverbrauch(1200.0, lasten), 700.0)

    def test_nie_negativ_und_fehlwerte(self):
        self.assertEqual(P.grundverbrauch(300.0, [("a", 500.0)]), 0.0)
        self.assertEqual(P.grundverbrauch(300.0, [("a", None)]), 300.0)
        self.assertIsNone(P.grundverbrauch(None, [("a", 100.0)]))
