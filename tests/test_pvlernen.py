"""Lernende Korrektur der PV-Prognose (Archiv, Faktor je Vorlaufzeit,
Nowcast, Schattenbetrieb).

Fehlerbild wie Solcast im Dezember 2026: Je weiter voraus, desto stärker
überschätzt (morgens ~4-fach, kurz vorher ~2-fach).

Lokal:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import unittest

from _laden import modul

L = modul("pvlernen")

STUNDEN = range(9, 16)            # Tageslicht im Dezember
IST = 0.3                         # kWh je Stunde, wie es wirklich kam


def archiv_dezember(tage=5, ab=date(2026, 12, 1)) -> "L.Archiv":
    """Je Tag: Ausgabe um 05 Uhr (Vorlauf 4–10 h, Prognose 4 × Ist) und
    jeweils 1 h vorher (Vorlauf 1, Prognose 2 × Ist)."""
    a = L.Archiv()
    for t in range(tage):
        tag = ab + timedelta(days=t)
        for h in STUNDEN:
            ziel = datetime(tag.year, tag.month, tag.day, h)
            a.merken(ziel, h - 5, {L.ROH: IST * 4})
            a.merken(ziel, 1, {L.ROH: IST * 2})
            a.ist_merken(ziel, IST)
    return a


class Grundlagen(unittest.TestCase):

    def test_stufen(self):
        self.assertEqual([L.stufe(h) for h in (0, 1, 2, 3, 4, 7, 8, 15, 16, 40)],
                         [0, 1, 2, 2, 3, 3, 4, 4, 5, 5])
        self.assertIsNone(L.stufe(60))


class ArchivTest(unittest.TestCase):

    def test_nacht_wird_nicht_gemerkt(self):
        a = L.Archiv()
        a.merken(datetime(2026, 12, 10, 3), 2, {L.ROH: 0.0})
        self.assertEqual(a.prognosen, {})

    def test_eine_stimme_je_stufe(self):
        a = L.Archiv()
        ziel = datetime(2026, 12, 10, 12)
        a.merken(ziel, 3, {L.ROH: 1.0})          # Stufe 2–3
        a.merken(ziel, 2, {L.ROH: 0.8})          # gleiche Stufe: ersetzt
        a.merken(ziel, 1, {L.ROH: 0.5})
        self.assertEqual(a.prognosen["2026-12-10T12:00:00"],
                         {"2": {"roh": 0.8}, "1": {"roh": 0.5}})

    def test_lerntage_ohne_nachtstunden(self):
        """17.12.2026: Um 01:00 stand schon der neue Tag in "PV-Lerntage",
        weil die Nachtstunde 00:00 mit 0 kWh im Archiv steht."""
        a = archiv_dezember(tage=2, ab=date(2026, 12, 15))
        self.assertEqual(a.tage_mit_ist, 2)
        a.ist_merken(datetime(2026, 12, 17, 0), 0.0)
        a.ist_merken(datetime(2026, 12, 17, 7), 0.004)     # Dämmerung, kein Ertrag
        self.assertEqual(a.tage_mit_ist, 2)
        a.ist_merken(datetime(2026, 12, 17, 9), 0.2)
        self.assertEqual(a.tage_mit_ist, 3)

    def test_aufraeumen_und_speichern(self):
        a = archiv_dezember(tage=30, ab=date(2026, 11, 1))
        a.aufraeumen(date(2026, 12, 1))
        self.assertTrue(all(z >= "2026-11-08" for z in a.ist))
        b = L.Archiv.aus_dict(a.als_dict())
        self.assertEqual(b.ist, a.ist)
        self.assertEqual(L.Archiv.aus_dict(None).ist, {})


class Lernen(unittest.TestCase):

    def test_faktor_je_vorlaufzeit(self):
        f = L.faktoren(archiv_dezember())
        self.assertAlmostEqual(f[1], 0.5)        # kurz vorher: halb so viel
        self.assertAlmostEqual(f[3], 0.25)       # vom Morgen: ein Viertel
        # Vorlauf 8–15 h: nur 13–15 Uhr, nach 5 Tagen 15 Stunden < MIN_PAARE
        self.assertNotIn(4, f)
        self.assertAlmostEqual(L.faktoren(archiv_dezember(tage=7))[4], 0.25)

    def test_zu_wenig_daten_kein_faktor(self):
        self.assertEqual(L.faktoren(archiv_dezember(tage=2)), {})

    def test_grenzen(self):
        a = L.Archiv()
        for t in range(5):
            for h in STUNDEN:
                ziel = datetime(2026, 12, 1 + t, h)
                a.merken(ziel, 1, {L.ROH: 1.0})
                a.ist_merken(ziel, 0.01)
        self.assertEqual(L.faktoren(a)[1], 0.2)

    def test_nowcast_aus_den_letzten_zwei_stunden(self):
        a = archiv_dezember()
        jetzt = datetime(2026, 12, 3, 13, 20)
        # letzte zwei Stunden: kurzfristig 2 × Ist prognostiziert -> 0,5
        self.assertAlmostEqual(L.nowcast(a, jetzt), 0.5)
        self.assertIsNone(L.nowcast(a, datetime(2026, 12, 3, 10, 0)))   # 08 Uhr fehlt

    def test_nowcast_gewicht_laeuft_aus(self):
        self.assertEqual([L.nowcast_gewicht(h) for h in (0, 1, 2, 5)], [1.0, 0.5, 0.0, 0.0])

    def test_korrigiert(self):
        k = L.korrigiert(2.0, 1, {1: 0.5}, 0.25)
        self.assertEqual(k[L.ROH], 2.0)
        self.assertAlmostEqual(k[L.KALIBRIERT], 1.0)
        self.assertAlmostEqual(k[L.NOWCAST], 2.0 * (0.5 * 0.5 + 0.5 * 0.25))
        weit = L.korrigiert(2.0, 6, {3: 0.25}, 0.9)
        self.assertAlmostEqual(weit[L.NOWCAST], weit[L.KALIBRIERT])  # Nowcast wirkt nicht
        ohne = L.korrigiert(2.0, 6, {}, None)
        self.assertIsNone(ohne[L.KALIBRIERT])


class Schattenbetrieb(unittest.TestCase):

    def _mit_eingefrorenen(self, besser: bool, tage=5):
        a = archiv_dezember(tage=tage)
        for t in range(tage):
            for h in STUNDEN:
                ziel = datetime(2026, 12, 1 + t, h)
                a.merken(ziel, 0, {L.ROH: 0.6, L.KALIBRIERT: 0.45,
                                   L.NOWCAST: 0.31 if besser else 0.55})
        return a

    def test_ohne_faktoren_roh(self):
        self.assertEqual(L.auswaehlen(L.Archiv(), {}, date(2026, 12, 10)).verfahren, L.ROH)

    def test_kalibriert_ist_grundstufe(self):
        a = archiv_dezember()
        p = L.auswaehlen(a, L.faktoren(a), date(2026, 12, 10))
        self.assertEqual(p.verfahren, L.KALIBRIERT)

    def test_nowcast_nur_wenn_nachweislich_besser(self):
        a = self._mit_eingefrorenen(besser=True)
        p = L.auswaehlen(a, L.faktoren(a), date(2026, 12, 6))
        self.assertEqual(p.verfahren, L.NOWCAST)
        self.assertEqual(p.tage, 5)
        a = self._mit_eingefrorenen(besser=False)
        self.assertEqual(L.auswaehlen(a, L.faktoren(a), date(2026, 12, 6)).verfahren,
                         L.KALIBRIERT)

    def test_zu_wenige_tage_kein_nowcast(self):
        a = self._mit_eingefrorenen(besser=True, tage=5)
        # nur 2 abgeschlossene Tage vor "heute"
        p = L.auswaehlen(a, L.faktoren(a), date(2026, 12, 3))
        self.assertEqual(p.verfahren, L.KALIBRIERT)

    def test_heute_zaehlt_nicht(self):
        a = self._mit_eingefrorenen(besser=True)
        p = L.auswaehlen(a, L.faktoren(a), date(2026, 12, 6))
        self.assertEqual(p.tage, 5)                    # 01.–05., nicht der 06.


class Startwerte(unittest.TestCase):

    def test_aus_ausgaben(self):
        a = L.Archiv()
        tag = date(2026, 12, 5)
        L.aus_ausgaben(a, [
            (datetime(2026, 12, 5, 5, 0), {tag: {9: 1.2, 13: 0.8}, date(2026, 12, 6): {10: 1.0}}),
            (datetime(2026, 12, 5, 12, 30), {tag: {9: 0.5, 13: 0.4}}),   # 09 Uhr vorbei
        ])
        p = a.prognosen
        self.assertEqual(p["2026-12-05T09:00:00"], {"3": {"roh": 1.2}})
        self.assertEqual(p["2026-12-05T13:00:00"], {"4": {"roh": 0.8}, "1": {"roh": 0.4}})
        self.assertEqual(p["2026-12-06T10:00:00"], {"5": {"roh": 1.0}})   # 29 h voraus


class StandInWorten(unittest.TestCase):
    """Attribut "stand" der Diagnose-Sensoren (1.0.1)."""

    def test_roh_nennt_die_tage(self):
        p = L.Pruefung(L.ROH, 0, None)
        text = L.stand_korrektur(p, 2, None)
        self.assertTrue(text.startswith("keine Korrektur, die Prognose gilt roh"))
        self.assertIn("bisher 2 Tage mit Ist", text)
        self.assertIn("kalibriert ist", L.stand_fehler(p))

    def test_kalibriert(self):
        p = L.Pruefung(L.KALIBRIERT, 0, None)
        self.assertEqual(L.stand_korrektur(p, 5, 0.46),
                         "kalibriert je Vorlaufzeit: Prognose × 0,46")
        self.assertTrue(L.stand_fehler(p).startswith("noch kein Tag geprüft"))
        p = L.Pruefung(L.NOWCAST, 4, 0.125)
        self.assertEqual(L.stand_korrektur(p, 9, 0.8), "kalibriert + Nowcast: Prognose × 0,80")
        self.assertEqual(L.stand_fehler(p), "mittlerer Fehler über 4 Tage (nowcast)")


class SpaetereTage(unittest.TestCase):
    """Tag 3 bis 7 mit dem Faktor für morgen (1.1.1, entschieden 18.12.2026)."""

    def test_faktor_der_weitesten_stufe(self):
        p = L.Pruefung(L.KALIBRIERT, 0, None)
        self.assertEqual(L.faktor_spaeter(p, {3: 0.5, 4: 0.45, 5: 0.44}), 0.44)

    def test_ohne_gelernte_stufe_roh(self):
        # 17.12.: Stufen bis 8–15 h gelernt, 16–48 h noch nicht
        p = L.Pruefung(L.KALIBRIERT, 0, None)
        self.assertIsNone(L.faktor_spaeter(p, {3: 0.5, 4: 0.45}))
        self.assertIsNone(L.faktor_spaeter(L.Pruefung(L.ROH, 0, None), {5: 0.44}))

    def test_nowcast_aendert_nichts(self):
        p = L.Pruefung(L.NOWCAST, 4, 0.1)
        self.assertEqual(L.faktor_spaeter(p, {5: 0.6}), 0.6)

    def test_stand_in_worten(self):
        self.assertEqual(L.stand_spaeter(0.44),
                         "korrigiert mit dem Faktor für morgen (Vorlauf 16–48 h): Prognose × 0,44")
        text = L.stand_spaeter(None)
        self.assertTrue(text.startswith("roh: der Faktor für morgen (Vorlauf 16–48 h)"))
        self.assertIn("3 Tage und 20 Stunden", text)


if __name__ == "__main__":
    unittest.main()
