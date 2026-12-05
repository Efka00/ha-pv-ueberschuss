"""Ladesteuerung der Wallbox (Port von ev1_charging, Ampere, Phasen).

Lokal:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

from dataclasses import replace
import unittest

from _laden import modul

W = modul("wallbox")

# Ruhe: Auto steckt, lädt nicht, Tag (MinSOC_EV 20, MaxSOC 90), Akku voll
BASIS = W.Eingang(
    merker=W.AUTOAUS, pv_frei=False, brain_frei=False, gesteckt=True, laedt=False,
    soc=72, minsoc_ev=20, maxsoc_ev=90, vollladen=False, pv_modus=True,
    akku_soc=100, minsoc_akku=70, minsoc_akku_speicher=35, spaetschicht=False,
    restenergie=23.6, ueberschuss=0, einschalten_ab=1200)


def e(**kw):
    return replace(BASIS, **kw)


class Zweige(unittest.TestCase):

    def test_ruhe_kein_zweig(self):
        self.assertIsNone(W.entscheiden(BASIS))

    def test_pv_laden_startet_einphasig_6a(self):
        p = W.entscheiden(e(pv_frei=True))
        self.assertEqual(p.merker, W.PVSTART)
        self.assertEqual(p.befehle[0], ("psm", W.EINPHASIG))
        self.assertIn(("amp", 6), p.befehle)
        self.assertIn(("frc", W.LADEN), p.befehle)

    def test_pv_laden_nur_im_pv_modus(self):
        self.assertIsNone(W.entscheiden(e(pv_frei=True, pv_modus=False)))

    def test_pv_laden_braucht_akku_ueber_minsoc_oder_spaetschicht(self):
        self.assertIsNone(W.entscheiden(e(pv_frei=True, akku_soc=60)))
        p = W.entscheiden(e(pv_frei=True, akku_soc=60, spaetschicht=True, restenergie=32))
        self.assertEqual(p.merker, W.PVSTART)

    def test_pv_laden_stoppt_ohne_freigabe(self):
        p = W.entscheiden(e(merker=W.PVSTART, laedt=True, pv_frei=False))
        self.assertEqual(p.merker, W.PVSTOP)
        self.assertIn(("frc", W.NICHT_LADEN), p.befehle)
        self.assertIn(("psm", W.DREIPHASIG), p.befehle)

    def test_netz_pflichtladen_unter_minsoc(self):
        p = W.entscheiden(e(soc=15))
        self.assertEqual(p.merker, W.MINSOC)
        self.assertEqual(p.befehle[0], ("psm", W.DREIPHASIG))
        self.assertIn(("akku", "laden"), p.befehle)      # Hausakku sperren
        self.assertIn(("amp", 16), p.befehle)

    def test_netz_pflichtladen_endet_am_minsoc(self):
        p = W.entscheiden(e(merker=W.MINSOC, laedt=True, soc=20))
        self.assertEqual((p.zweig, p.merker), ("MinSOC erreicht", W.AUTOAUS))
        self.assertIn(("akku", "normal"), p.befehle)

    def test_vollladen_laedt_bis_maxsoc(self):
        p = W.entscheiden(e(vollladen=True, soc=72, maxsoc_ev=110))
        self.assertEqual(p.merker, W.MINSOC)
        # MinSOC-Zweig stoppt bei Vollladen nicht
        self.assertIsNone(W.entscheiden(e(merker=W.MINSOC, laedt=True, vollladen=True,
                                          soc=95, maxsoc_ev=110)))

    def test_maxsoc_stoppt(self):
        p = W.entscheiden(e(merker=W.PVSTART, laedt=True, pv_frei=True, soc=91))
        self.assertEqual((p.zweig, p.merker), ("MaxSOC erreicht", W.AUTOAUS))

    def test_ausgesteckt_standby(self):
        p = W.entscheiden(e(gesteckt=False, merker=W.PVSTOP))
        self.assertEqual(p.merker, W.AUTOAUS)
        self.assertIsNone(W.entscheiden(e(gesteckt=False, merker=W.AUTOAUS)))


class Fehlwerte(unittest.TestCase):
    """Wie numeric_state: fehlender Wert -> weder unter noch über."""

    def test_soc_unbekannt_kein_laden(self):
        self.assertIsNone(W.entscheiden(e(soc=None, pv_frei=True)))

    def test_soc_unbekannt_stoppt_pflichtladen(self):
        p = W.entscheiden(e(merker=W.MINSOC, laedt=True, soc=None))
        self.assertEqual(p.merker, W.AUTOAUS)


class Spaetschicht(unittest.TestCase):

    def test_pvmitspeicher_setzen(self):
        p = W.entscheiden(e(merker=W.PVSTART, laedt=True, pv_frei=True, spaetschicht=True,
                            restenergie=36, akku_soc=50))
        self.assertEqual(p.merker, W.PVMITSPEICHER)

    def test_pvmitspeicher_hysterese_10_prozent(self):
        self.assertIsNone(W.entscheiden(e(merker=W.PVSTART, laedt=True, pv_frei=True,
                                          spaetschicht=True, restenergie=36, akku_soc=44)))

    def test_pvmitspeicher_zuruecknehmen(self):
        for kw in ({"spaetschicht": False}, {"akku_soc": 30}, {"restenergie": 24}):
            werte = {"spaetschicht": True, "restenergie": 30, "akku_soc": 50, **kw}
            p = W.entscheiden(e(merker=W.PVMITSPEICHER, laedt=True, pv_frei=True, **werte))
            self.assertEqual(p.merker, W.PVSTART, kw)

    def test_freigabe_bleibt_in_pvmitspeicher(self):
        self.assertTrue(W.pv_freigabe(e(merker=W.PVMITSPEICHER, pv_frei=True,
                                        brain_frei=False)))
        self.assertFalse(W.pv_freigabe(e(merker=W.PVSTART, pv_frei=True, brain_frei=False)))
        self.assertTrue(W.pv_freigabe(e(brain_frei=True)))


class Ampere(unittest.TestCase):
    """Fallstrick "Ampere immer für die aktuelle Phase"."""

    def test_aktuelle_phase(self):
        self.assertEqual(W.ziel_ampere(3000, 1), 13)     # nicht 6 A der Ziel-Phase 3
        self.assertEqual(W.ziel_ampere(5000, 1), 16)     # volle 1-Phasen-Leistung
        self.assertEqual(W.ziel_ampere(5000, 3), 7)

    def test_failsafe_6a(self):
        self.assertEqual(W.ziel_ampere(None, 1), 6)
        self.assertEqual(W.ziel_ampere(3000, None), 6)
        self.assertEqual(W.ziel_ampere(500, 1), 6)


if __name__ == "__main__":
    unittest.main()
