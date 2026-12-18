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
    soc=72, minsoc_ev=20, maxsoc_ev=90, vollladen=False, modus="Automatik",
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

    def test_pv_laden_nur_in_automatik(self):
        for modus in ("Manuell", "Deaktiviert"):
            self.assertIsNone(W.entscheiden(e(pv_frei=True, modus=modus)), modus)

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

    def test_vollladen_hat_vorrang_vor_den_grenzen(self):
        # Eingestellt bleibt MaxSOC 90 – Vollladen lädt trotzdem
        p = W.entscheiden(e(vollladen=True, soc=95, maxsoc_ev=90))
        self.assertEqual(p.merker, W.MINSOC)
        self.assertIn(("frc", W.LADEN), p.befehle)
        # Laufendes Vollladen stoppt weder am MinSOC noch am MaxSOC
        self.assertIsNone(W.entscheiden(e(merker=W.MINSOC, laedt=True, vollladen=True,
                                          soc=99, maxsoc_ev=90)))

    def test_vollladen_wird_beim_ausstecken_zurueckgesetzt(self):
        p = W.entscheiden(e(gesteckt=False, merker=W.MINSOC, vollladen=True))
        self.assertIn(("vollladen", False), p.befehle)
        # auch wenn der Merker schon AutoAus ist
        p = W.entscheiden(e(gesteckt=False, merker=W.AUTOAUS, vollladen=True))
        self.assertIn(("vollladen", False), p.befehle)

    def test_vollladen_endet_wenn_auto_voll(self):
        # go-e meldet Complete, nachdem geladen wurde
        p = W.entscheiden(e(merker=W.MINSOC, vollladen=True, soc=93, voll_fertig=True))
        self.assertEqual((p.zweig, p.merker), ("Vollladen fertig", W.AUTOAUS))
        self.assertIn(("vollladen", False), p.befehle)
        self.assertIn(("frc", W.NICHT_LADEN), p.befehle)
        self.assertIn(("akku", "normal"), p.befehle)
        # oder Ladestand 100 %
        p = W.entscheiden(e(merker=W.MINSOC, laedt=True, vollladen=True, soc=100))
        self.assertEqual(p.zweig, "Vollladen fertig")

    def test_vollladen_complete_ohne_laden_ist_nicht_voll(self):
        # Gestecktes Auto meldet Complete, hat aber nie geladen -> Vollladen startet
        p = W.entscheiden(e(vollladen=True, soc=72, voll_fertig=False))
        self.assertEqual(p.merker, W.MINSOC)

    def test_vollladen_wirkt_nur_in_automatik(self):
        self.assertIsNone(W.entscheiden(e(vollladen=True, modus="Manuell")))

    def test_maxsoc_stoppt(self):
        p = W.entscheiden(e(merker=W.PVSTART, laedt=True, pv_frei=True, soc=91))
        self.assertEqual((p.zweig, p.merker), ("MaxSOC erreicht", W.AUTOAUS))

    def test_ausgesteckt_standby(self):
        p = W.entscheiden(e(gesteckt=False, merker=W.PVSTOP))
        self.assertEqual(p.merker, W.AUTOAUS)
        self.assertIsNone(W.entscheiden(e(gesteckt=False, merker=W.AUTOAUS)))


class Modi(unittest.TestCase):

    def test_aus_stoppt_auch_pflichtladen(self):
        p = W.entscheiden(e(modus="Aus", merker=W.MINSOC, laedt=True, soc=15))
        self.assertEqual((p.zweig, p.merker), ("Modus Aus", W.AUTOAUS))
        self.assertIn(("frc", W.NICHT_LADEN), p.befehle)
        self.assertIn(("akku", "normal"), p.befehle)

    def test_aus_laedt_nicht_unter_minsoc(self):
        self.assertIsNone(W.entscheiden(e(modus="Aus", soc=15)))

    def test_manuell_und_deaktiviert_fassen_nichts_an(self):
        for modus in ("Manuell", "Deaktiviert"):
            self.assertIsNone(W.entscheiden(e(modus=modus, soc=15)), modus)
            self.assertIsNone(W.entscheiden(e(modus=modus, gesteckt=False,
                                              merker=W.PVSTART)), modus)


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


class GoeSchreibweisen(unittest.TestCase):
    """go-e-MQTT bis 0.26 (Klartext) und ab 1.0 (Kennung) – seit 2026-12-18."""

    ALT_NEU = (
        ("Charge", "charge", W.LADEN),
        ("Don't charge", "dont_charge", W.NICHT_LADEN),
        ("Neutral", "neutral", W.NEUTRAL),
        ("Force single phase", "one_phase", W.EINPHASIG),
        ("Force three phases", "three_phases", W.DREIPHASIG),
        ("Auto", "auto", W.PHASEN_AUTO),
        ("Charging", "charging", W.STATUS_LAEDT),
        ("Complete", "complete", W.STATUS_FERTIG),
        ("Idle", "idle", "idle"),
        ("Wait for car", "wait_for_car", "wait_for_car"),
        ("Error", "error", "error"),
    )

    def test_beide_schreibweisen_gleiche_kennung(self):
        for alt, neu, kennung in self.ALT_NEU:
            with self.subTest(alt=alt):
                self.assertEqual(W.goe_wert(alt), kennung)
                self.assertEqual(W.goe_wert(neu), kennung)

    def test_kennungen_sind_die_neue_schreibweise(self):
        self.assertEqual((W.LADEN, W.NICHT_LADEN, W.EINPHASIG, W.DREIPHASIG,
                          W.STATUS_LAEDT, W.STATUS_FERTIG),
                         ("charge", "dont_charge", "one_phase", "three_phases",
                          "charging", "complete"))

    def test_none_und_unbekannt(self):
        self.assertIsNone(W.goe_wert(None))
        self.assertEqual(W.goe_wert("unavailable"), "unavailable")
        self.assertNotEqual(W.goe_wert("unavailable"), W.STATUS_LAEDT)

    def test_option_aus_alter_liste(self):
        alt = ["Neutral", "Don't charge", "Charge"]
        self.assertEqual(W.goe_option(W.LADEN, alt), "Charge")
        self.assertEqual(W.goe_option(W.NICHT_LADEN, alt), "Don't charge")
        self.assertEqual(W.goe_option(W.EINPHASIG,
                                      ["Auto", "Force single phase", "Force three phases"]),
                         "Force single phase")

    def test_option_aus_neuer_liste(self):
        neu = ["neutral", "dont_charge", "charge"]
        self.assertEqual(W.goe_option(W.LADEN, neu), "charge")
        self.assertEqual(W.goe_option(W.DREIPHASIG, ["auto", "one_phase", "three_phases"]),
                         "three_phases")

    def test_keine_passende_option(self):
        self.assertIsNone(W.goe_option(W.LADEN, None))
        self.assertIsNone(W.goe_option(W.LADEN, []))
        self.assertIsNone(W.goe_option(W.EINPHASIG, ["neutral", "dont_charge", "charge"]))


if __name__ == "__main__":
    unittest.main()


class AkkuSchutz(unittest.TestCase):
    """Fallstrick 05.12.2026: Laden per App zog den Hausakku von 51 auf 10 %
    leer – die Sperre hing nur am Zweig "MinSOC nicht erreicht"."""

    def test_externes_laden_sperrt(self):
        self.assertEqual(W.akku_soll(W.AUTOAUS, True, "Automatik"), "laden")
        self.assertEqual(W.akku_soll(W.PVSTOP, True, "Automatik"), "laden")

    def test_manuell_und_aus_sperren(self):
        for modus in ("Manuell", "Aus"):
            self.assertEqual(W.akku_soll(W.AUTOAUS, True, modus), "laden", modus)
            # Alter PV-Merker zählt in Manuell nicht: keine PV-Regelung mehr
            self.assertEqual(W.akku_soll(W.PVSTART, True, modus), "laden", modus)

    def test_pv_laden_darf_akku_nutzen(self):
        self.assertEqual(W.akku_soll(W.PVSTART, True, "Automatik"), "normal")
        self.assertEqual(W.akku_soll(W.PVMITSPEICHER, True, "Automatik"), "normal")

    def test_pflichtladen_sperrt_schon_vor_charging(self):
        self.assertEqual(W.akku_soll(W.MINSOC, False, "Automatik"), "laden")

    def test_kein_laden_frei(self):
        self.assertEqual(W.akku_soll(W.AUTOAUS, False, "Automatik"), "normal")
        self.assertEqual(W.akku_soll(W.AUTOAUS, False, "Manuell"), "normal")

    def test_deaktiviert_fasst_nichts_an(self):
        self.assertIsNone(W.akku_soll(W.AUTOAUS, True, "Deaktiviert"))


class Einstecken(unittest.TestCase):
    """Erinnerung "Auto einstecken" (Nacht 11./12.12.2026: Plan 70 %, Auto
    35 %, aber nicht eingesteckt)."""

    def test_nicht_gesteckt_unter_ziel(self):
        self.assertTrue(W.einstecken_noetig(False, 35, 70, "Automatik", True))

    def test_gesteckt_nie(self):
        self.assertFalse(W.einstecken_noetig(True, 35, 70, "Automatik", True))

    def test_ziel_erreicht(self):
        self.assertFalse(W.einstecken_noetig(False, 70, 70, "Automatik", True))
        self.assertFalse(W.einstecken_noetig(False, 80, 70, "Automatik", True))

    def test_manuell_zaehlt_mit(self):
        # Der tägliche Reset stellt vor dem Nachtladen auf Automatik
        self.assertTrue(W.einstecken_noetig(False, 35, 70, "Manuell", True))

    def test_aus_deaktiviert_brain_aus_nie(self):
        self.assertFalse(W.einstecken_noetig(False, 35, 70, "Aus", True))
        self.assertFalse(W.einstecken_noetig(False, 35, 70, "Deaktiviert", True))
        self.assertFalse(W.einstecken_noetig(False, 35, 70, "Automatik", False))

    def test_unbekannt_statt_falsch(self):
        self.assertIsNone(W.einstecken_noetig(None, 35, 70, "Automatik", True))
        self.assertIsNone(W.einstecken_noetig(False, None, 70, "Automatik", True))

    def test_ohne_ziel_keine_erinnerung(self):
        self.assertFalse(W.einstecken_noetig(False, 35, None, "Automatik", True))


def box(k, phasen, wunsch, ist=0):
    return W.LeitungsBox(k, phasen, wunsch, ist)


DREI = (1, 2, 3)


class GemeinsameLeitung(unittest.TestCase):
    """Zwei go-e an einer 16-A-Leitung, zweite mit gedrehten Phasen (L2).
    Martin 17.12.2026: nachts "8 A für beide"."""

    def test_eine_box_bekommt_alles(self):
        self.assertEqual(W.leitung_verteilen(16, [box("a", DREI, 16)]), {"a": 16})

    def test_nachts_beide_dreiphasig_8_8(self):
        self.assertEqual(W.leitung_verteilen(16, [box("a", DREI, 16), box("b", DREI, 16)]),
                         {"a": 8, "b": 8})

    def test_ungerades_ampere_an_den_vorrang(self):
        self.assertEqual(W.leitung_verteilen(15, [box("a", DREI, 16), box("b", DREI, 16)]),
                         {"a": 8, "b": 7})

    def test_weniger_wunsch_gibt_frei(self):
        # Box 2 will nur 6 A (PV einphasig): Box 1 bekommt 10 A
        self.assertEqual(W.leitung_verteilen(16, [box("a", DREI, 16), box("b", (2,), 6)]),
                         {"a": 10, "b": 6})

    def test_gedrehte_phasen_einphasig_kommen_sich_nicht_in_die_quere(self):
        # Beide einphasig: Box 1 auf L1, Box 2 auf L2 -> je 16 A
        self.assertEqual(W.leitung_verteilen(16, [box("a", (1,), 16), box("b", (2,), 16)]),
                         {"a": 16, "b": 16})
        # Ohne Drehung (beide L1): teilen
        self.assertEqual(W.leitung_verteilen(16, [box("a", (1,), 16), box("b", (1,), 16)]),
                         {"a": 8, "b": 8})

    def test_box_die_nicht_laedt_zaehlt_nicht(self):
        self.assertEqual(W.leitung_verteilen(16, [box("a", DREI, 16), box("b", (), 0)]),
                         {"a": 16, "b": 0})

    def test_nie_ueberlasten_solange_die_andere_noch_runterregelt(self):
        # Box 1 steht noch auf 16 A, Box 2 will starten: ihr Anteil wäre 8,
        # die Leitung gibt neben Box 1 aber erst 0 her
        boxen = [box("a", DREI, 16, ist=16), box("b", DREI, 16)]
        self.assertEqual(W.leitung_grenze(16, boxen, "b"), 0)
        self.assertEqual(W.leitung_grenze(16, boxen, "a"), 8)
        # Box 1 ist auf 8 herunter: jetzt darf Box 2 auf 8
        boxen = [box("a", DREI, 16, ist=8), box("b", DREI, 16)]
        self.assertEqual(W.leitung_grenze(16, boxen, "b"), 8)

    def test_wer_mehr_braucht_bekommt_mehr(self):
        # Nachts beide dreiphasig: 4 A über den 6 A, Bedarf 30 : 5 kWh
        a = W.LeitungsBox("a", DREI, 16, 0, gewicht=5.0)
        b = W.LeitungsBox("b", DREI, 16, 0, gewicht=30.0)
        self.assertEqual(W.leitung_verteilen(16, [a, b]), {"a": 6, "b": 10})
        # 2 : 1 -> 4 A Rest im Verhältnis (gerundet nach Höchstzahl)
        a = W.LeitungsBox("a", DREI, 16, 0, gewicht=20.0)
        b = W.LeitungsBox("b", DREI, 16, 0, gewicht=10.0)
        self.assertEqual(W.leitung_verteilen(16, [a, b]), {"a": 9, "b": 7})

    def test_gleicher_bedarf_wie_reihum(self):
        a = W.LeitungsBox("a", DREI, 16, 0, gewicht=12.0)
        b = W.LeitungsBox("b", DREI, 16, 0, gewicht=12.0)
        self.assertEqual(W.leitung_verteilen(15, [a, b]), {"a": 8, "b": 7})

    def test_volles_auto_bekommt_rest_wenn_das_andere_nicht_mehr_will(self):
        a = W.LeitungsBox("a", DREI, 8, 0, gewicht=30.0)
        b = W.LeitungsBox("b", DREI, 16, 0, gewicht=0.0)
        self.assertEqual(W.leitung_verteilen(16, [a, b]), {"a": 8, "b": 8})

    def test_belegte_phasen(self):
        self.assertEqual(W.belegte_phasen(3, 2), DREI)
        self.assertEqual(W.belegte_phasen(1, 2), (2,))
        self.assertEqual(W.belegte_phasen(1, None), (1,))
        self.assertEqual(W.belegte_phasen(None, 2), ())


class EntladesperreAllerWallboxen(unittest.TestCase):

    def test_eine_sperrt_alle_gesperrt(self):
        self.assertEqual(W.akku_soll_gesamt("normal", ["laden"]), "laden")
        self.assertEqual(W.akku_soll_gesamt("laden", ["normal"]), "laden")
        self.assertEqual(W.akku_soll_gesamt("normal", ["normal"]), "normal")

    def test_eigene_deaktiviert(self):
        self.assertIsNone(W.akku_soll_gesamt(None, ["normal"]))
        self.assertEqual(W.akku_soll_gesamt(None, ["laden"]), "laden")

    def test_eine_wallbox_wie_bisher(self):
        for soll in ("laden", "normal", None):
            self.assertEqual(W.akku_soll_gesamt(soll, []), soll)
