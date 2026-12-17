"""Die "Fallstricke" der Systemdoku als Regressionstests.

Quelle: Notion "Home Assistant – Systemdoku", Unterseiten "PV-Überschuss-
Brain", "EV-Laden" und "Speicher-Nachladung". Jeder Abschnitt dort ist hier
ein benannter Test. Was zu einer späteren Phase gehört, ist übersprungen –
mit Grund, damit keiner verloren geht.
"""

from __future__ import annotations

from dataclasses import replace
import unittest

from _laden import modul
from _szenario import KONFIG, S_MULTI, WERTE, Haus

L = modul("logik")

SPEICHER = "gehört zur Speicher-Nachladung (letzte Phase)"


class Brain(unittest.TestCase):

    def test_ev_budget_ist_nicht_der_topf_rest(self):
        """Bei 0 echtem Überschuss zeigte das Budget ~7 kW (genau das, was das
        Auto zog) und regelte nie runter. Richtig: ev_ist + Überschuss − Bezug."""
        h = Haus(nur=["wallbox"], wallbox=dict(frei_ist=True, leistung=7000))
        # Auto zieht 7 kW, alles aus dem Hausakku: Bezug 7 kW, Überschuss 0
        e = h.zyklus(ueberschuss=0, bezug=7000)
        self.assertEqual(e.topf, 7000)                 # der Topf enthält das Auto
        self.assertEqual(e.ev["wallbox"].budget, 0)    # das Budget nicht
        # Echter Überschuss 2 kW zusätzlich, kein Bezug: Budget = 9 kW
        e = h.zyklus(ueberschuss=2000, bezug=0)
        self.assertEqual(e.ev["wallbox"].budget, 9000)

    def test_spaetschicht_offset_nicht_doppelt(self):
        """PVmitSpeicher: Budget mit ROHEM Bezug + Offset (konstant), Abwurf
        mit reduziertem Bezug – gewollte Akku-Entladung ist kein Abwurfgrund."""
        h = Haus(nur=["poolpumpe", "wallbox"],
                 poolpumpe=dict(frei_ist=True, leistung=200),
                 wallbox=dict(frei_ist=True, leistung=3000, lademerker="PVmitSpeicher"))
        # Auto zieht 3 kW aus dem Akku (= Offset): Budget bleibt 3 kW
        e = h.zyklus(ueberschuss=0, bezug=3000)
        self.assertEqual(e.ev["wallbox"].budget, 3000)
        self.assertEqual(e.ev["wallbox"].offset, 3000)
        self.assertEqual(e.bezug, 0)                   # reduziert
        self.assertTrue(e.lasten["poolpumpe"].frei)    # kein Abwurf
        # Ohne Speicher-Modus derselbe Bezug: Budget fällt auf 0
        h.setze("wallbox", lademerker="PVstart")
        self.assertEqual(h.zyklus(ueberschuss=0, bezug=3000).ev["wallbox"].budget, 0)

    def test_einzelner_messwert_schaltet_nicht(self):
        """01:23: ein einzelner ~10-s-Messwert mit 389 W Reserve gab die
        Poolpumpe frei. Der Überschuss muss engage_confirm lang reichen."""
        h = Haus(nur=["poolpumpe"])
        e = h.zyklus(0, ueberschuss=389)
        self.assertFalse(e.lasten["poolpumpe"].frei)
        e = h.zyklus(10, ueberschuss=0)
        self.assertFalse(e.lasten["poolpumpe"].frei)
        # Durchgehend 60 s Überschuss -> frei
        e = h.laufen(20, 80, ueberschuss=389)
        self.assertTrue(e.lasten["poolpumpe"].frei)

    def test_ride_through_statt_hysterese(self):
        """Wolkenzug: kurzer Bezug wirft nichts ab, nur anhaltender."""
        h = Haus(nur=["poolpumpe"], poolpumpe=dict(frei_ist=True, leistung=200))
        e = h.laufen(0, 50, bezug=800)                 # 50 s < 60 s Ride-through
        self.assertTrue(e.lasten["poolpumpe"].frei)
        e = h.zyklus(60, bezug=0)                      # Wolke weg
        self.assertTrue(e.lasten["poolpumpe"].frei)
        e = h.laufen(70, 120, bezug=800)               # Timer neu ab 70 s
        self.assertTrue(e.lasten["poolpumpe"].frei)
        e = h.zyklus(130, bezug=800)                   # 60 s durchgehend
        self.assertFalse(e.lasten["poolpumpe"].frei)

    def test_wallbox_eigener_ride_through(self):
        """Wallbox: 600 s statt globalem Ride-through."""
        h = Haus(nur=["wallbox"], wallbox=dict(frei_ist=True, leistung=5000))
        e = h.laufen(0, 590, bezug=2000)
        self.assertTrue(e.lasten["wallbox"].frei)
        e = h.zyklus(600, bezug=2000)
        self.assertFalse(e.lasten["wallbox"].frei)

    def test_prioritaet_schuetzt_nur_relativ(self):
        """Läuft nur die Prio-1-Last, ist sie selbst der Abwurfkandidat."""
        h = Haus(nur=["poolpumpe", "luftentfeuchter"],
                 poolpumpe=dict(frei_ist=True, leistung=200))
        e = h.laufen(0, 60, bezug=500)
        self.assertFalse(e.lasten["poolpumpe"].frei)
        self.assertIn("Abwurf", e.lasten["poolpumpe"].grund)

    def test_abwurfschwellen_muessen_passen(self):
        """minpv_off_klimaanlagen stand auf 1500 W: die Klima war faktisch
        unabwerfbar, die Poolpumpe (Prio 1, 200 W) wurde zum Bauernopfer.
        Dokumentiert das Verhalten: der Abwurf überspringt Lasten, deren
        Schwelle über dem Bezug liegt."""
        h = Haus(nur=["poolpumpe", "klima_wohnzimmer"],
                 poolpumpe=dict(frei_ist=True, leistung=200),
                 klima_wohnzimmer=dict(frei_ist=True, leistung=700, aus=1500))
        e = h.laufen(0, 60, bezug=400)
        self.assertTrue(e.lasten["klima_wohnzimmer"].frei)
        self.assertFalse(e.lasten["poolpumpe"].frei)

    def test_verdraengung_nur_soweit_noetig(self):
        """Seit logik 0.5.0 (Martin 17.12.2026): Ein ladendes Auto wirft
        laufende Lasten dahinter nur ab, wenn der Überschuss über seinem
        Headroom sie nicht trägt. 14 kW PV: Auto 11 kW + Klima 3 kW bleiben.
        Vorher (Greedy-Schalter) flog die Klima immer."""
        lasten = dict(nur=["wallbox", "klima_wohnzimmer"],
                      wallbox=dict(frei_ist=True, leistung=11000),
                      klima_wohnzimmer=dict(frei_ist=True, leistung=3000))
        e = Haus(**lasten).zyklus(ueberschuss=0, bezug=0)
        self.assertTrue(e.lasten["klima_wohnzimmer"].frei)
        # 8 kW PV: Das Auto will mehr (Headroom 11 kW) -> Klima fliegt
        lasten["wallbox"] = dict(frei_ist=True, leistung=5000)
        e = Haus(**lasten).zyklus(ueberschuss=0, bezug=0)
        self.assertFalse(e.lasten["klima_wohnzimmer"].frei)
        # Grund nennt das Auto und was ihm fehlte, bevor die Klima flog:
        # 5000 + 3000 (Topf) - 11000 (Headroom) - 3000 (Klima) = -6000
        self.assertIn("Verdraengt: Auto wallbox (Prio", e.lasten["klima_wohnzimmer"].grund)
        self.assertIn("fehlen 6000 W", e.lasten["klima_wohnzimmer"].grund)

    def test_verdraengung_niedrigste_zuerst(self):
        """Nur so viele wie nötig, die niedrigste Priorität zuerst
        (Entfeuchter Prio 8 vor Klima Wohnzimmer Prio 6)."""
        lasten = dict(nur=["wallbox", "klima_wohnzimmer", "luftentfeuchter"],
                      wallbox=dict(frei_ist=True, leistung=10500),
                      klima_wohnzimmer=dict(frei_ist=True, leistung=700),
                      luftentfeuchter=dict(frei_ist=True, leistung=300))
        # Topf 11 700 W: Headroom 11 000 + 700 + 300 = 12 000 -> 300 W fehlen
        e = Haus(**lasten).zyklus(ueberschuss=200, bezug=0)
        self.assertFalse(e.lasten["luftentfeuchter"].frei)
        self.assertTrue(e.lasten["klima_wohnzimmer"].frei)
        # Ohne die 200 W fehlen 500 W: beide fliegen
        e = Haus(**lasten).zyklus(ueberschuss=0, bezug=0)
        self.assertFalse(e.lasten["luftentfeuchter"].frei)
        self.assertFalse(e.lasten["klima_wohnzimmer"].frei)

    def test_verdraengung_nicht_vor_dem_auto(self):
        """Lasten mit höherer Priorität als das Auto bleiben unberührt."""
        h = Haus(nur=["poolpumpe", "wallbox"],
                 poolpumpe=dict(frei_ist=True, leistung=200),
                 wallbox=dict(frei_ist=True, leistung=3000))
        self.assertTrue(h.zyklus(ueberschuss=0, bezug=0).lasten["poolpumpe"].frei)

    def test_greedy_nur_wenn_auto_wirklich_laedt(self):
        h = Haus(nur=["wallbox", "klima_wohnzimmer"],
                 wallbox=dict(frei_ist=True, leistung=100),     # < ev_laedt_ab
                 klima_wohnzimmer=dict(frei_ist=True, leistung=700))
        self.assertTrue(h.zyklus(ueberschuss=0, bezug=0).lasten["klima_wohnzimmer"].frei)

    def test_minsoc_bypass_bei_einspeisung(self):
        """Export > Schwelle: Einschalten trotz SOC < MinSOC (09:36-Fall)."""
        h = Haus(nur=["luftentfeuchter"])
        e = h.laufen(0, 60, ueberschuss=448, einspeisung=448, soc=11)
        self.assertTrue(e.lasten["luftentfeuchter"].frei)
        # Ohne Einspeisung bleibt es gesperrt
        h = Haus(nur=["luftentfeuchter"])
        e = h.laufen(0, 60, ueberschuss=448, einspeisung=0, soc=11)
        self.assertFalse(e.lasten["luftentfeuchter"].frei)
        self.assertIn("MinSOC", e.lasten["luftentfeuchter"].grund)

    def test_minsoc_bypass_hat_rueckweg(self):
        """17.08.: Entfeuchter 309 W bei SOC 13 %, Export längst 0 -> nach
        Ride-through abwerfen. Kommt der Export vorher zurück, Timer zurück."""
        h = Haus(nur=["luftentfeuchter"], luftentfeuchter=dict(frei_ist=True, leistung=309))
        e = h.laufen(0, 50, soc=13, einspeisung=0)
        self.assertTrue(e.lasten["luftentfeuchter"].frei)
        e = h.zyklus(55, soc=13, einspeisung=400)     # Export kurz zurück
        self.assertTrue(e.lasten["luftentfeuchter"].frei)
        e = h.laufen(60, 110, soc=13, einspeisung=0)  # Timer neu ab 60
        self.assertTrue(e.lasten["luftentfeuchter"].frei)
        e = h.zyklus(120, soc=13, einspeisung=0)
        self.assertFalse(e.lasten["luftentfeuchter"].frei)
        self.assertIn("Einspeisung weg", e.lasten["luftentfeuchter"].grund.split(": ", 1)[-1])

    def test_startzeit_sperre_greift_auch_laufend(self):
        h = Haus(nur=["klima_schlafzimmer"],
                 klima_schlafzimmer=dict(frei_ist=True, leistung=0))
        e = h.zyklus(uhrzeit="07:59", ueberschuss=5000)
        self.assertFalse(e.lasten["klima_schlafzimmer"].frei)
        self.assertIn("Startzeit", e.lasten["klima_schlafzimmer"].grund)
        self.assertTrue(h.zyklus(uhrzeit="08:00", ueberschuss=5000)
                        .lasten["klima_schlafzimmer"].frei)

    def test_tagesmax_sperre(self):
        h = Haus(nur=["klima_wohnzimmer"], klima_wohnzimmer=dict(frei_ist=True))
        e = h.zyklus(tagesmax=3)
        self.assertFalse(e.lasten["klima_wohnzimmer"].frei)
        self.assertIn("zu kuehl", e.lasten["klima_wohnzimmer"].grund)

    def test_tagesmax_fehlt_fail_open(self):
        """Eine kaputte Wetterquelle darf die Klimas nicht blockieren."""
        h = Haus(nur=["klima_wohnzimmer"], klima_wohnzimmer=dict(frei_ist=True))
        e = h.zyklus(tagesmax=None)
        self.assertTrue(e.lasten["klima_wohnzimmer"].frei)
        self.assertIn("tagesmax", e.fehlend)

    def test_geteilter_leistungssensor_einmal_im_topf(self):
        """Ankleide + Bad hängen am selben Multisplit-Sensor."""
        h = Haus(nur=["klima_ankleide", "klima_badezimmer"],
                 klima_ankleide=dict(frei_ist=True, leistung=800),
                 klima_badezimmer=dict(frei_ist=True, leistung=800))
        self.assertEqual(h.konfig[0].leistungssensor, S_MULTI)
        self.assertEqual(h.zyklus(ueberschuss=100).topf, 900)

    def test_laeuft_extern_nur_anzeige(self):
        h = Haus(nur=["poolheizung"],
                 poolheizung=dict(modus="Aus", leistung=300))
        e = h.zyklus()
        self.assertFalse(e.lasten["poolheizung"].frei)
        self.assertTrue(e.lasten["poolheizung"].grund.startswith("laeuft extern"))

    def test_voraussetzung(self):
        """Poolheizung nur, wenn die Poolpumpe frei ist."""
        h = Haus(nur=["poolpumpe", "poolheizung"], poolheizung=dict(frei_ist=True))
        e = h.zyklus(ueberschuss=0)
        self.assertFalse(e.lasten["poolheizung"].frei)
        self.assertIn("Vorbedingung", e.lasten["poolheizung"].grund)

    def test_hoechstens_eine_last_pro_zyklus(self):
        """Engage-Delay: zwei bereite Lasten schalten nicht gleichzeitig zu."""
        h = Haus(nur=["poolpumpe", "luftentfeuchter"])
        e = h.laufen(0, 60, ueberschuss=3000)
        self.assertEqual(e.freigegeben, ["poolpumpe"])
        self.assertIn("Engage-Delay", e.lasten["luftentfeuchter"].grund)
        e = h.laufen(70, 180, ueberschuss=3000)       # 120 s nach dem ersten
        self.assertEqual(e.freigegeben, ["poolpumpe", "luftentfeuchter"])


class Fehlwerte(unittest.TestCase):
    """Fehlwert-Politik vom 04.12.2026 (sichere Richtung nach der Karenz)."""

    def test_einschaltschwelle_fehlt_last_gesperrt(self):
        """v2.0: on -> 0 -> remaining >= 0 -> Einschalten ohne Überschuss."""
        h = Haus(nur=["poolpumpe"], poolpumpe=dict(ein=None))
        e = h.laufen(0, 120, ueberschuss=0)
        self.assertFalse(e.lasten["poolpumpe"].frei)
        self.assertIn("Eingang fehlt: Einschalt-Schwelle", e.lasten["poolpumpe"].grund)

    def test_minsoc_fehlt_last_gesperrt_auch_laufend(self):
        """v2.0: minsoc -> 0 -> kein Akkuschutz."""
        h = Haus(nur=["luftentfeuchter"],
                 luftentfeuchter=dict(frei_ist=True, minsoc=None))
        e = h.zyklus(soc=5)
        self.assertFalse(e.lasten["luftentfeuchter"].frei)
        self.assertIn("MinSOC", e.lasten["luftentfeuchter"].grund)

    def test_bezug_fehlt_wird_wie_bezug_abgeworfen(self):
        """v2.0: bezug -> 0 -> der Abwurf-Pass lief nie."""
        h = Haus(nur=["poolpumpe", "luftentfeuchter"],
                 poolpumpe=dict(frei_ist=True, leistung=200),
                 luftentfeuchter=dict(frei_ist=True, leistung=300))
        e = h.laufen(0, 60, bezug=None)
        self.assertFalse(e.lasten["luftentfeuchter"].frei)   # niedrigste zuerst
        # Leistung steht im Test noch auf 300 W -> Anzeige "laeuft extern ..."
        self.assertTrue(e.lasten["luftentfeuchter"].grund.endswith("Abwurf: Bezug fehlt"))
        self.assertTrue(e.lasten["poolpumpe"].frei)          # eine pro Zyklus
        self.assertIsNone(e.bezug)

    def test_bezug_fehlt_nichts_neu_einschalten(self):
        h = Haus(nur=["poolpumpe"])
        e = h.laufen(0, 120, ueberschuss=3000, bezug=None)
        self.assertFalse(e.lasten["poolpumpe"].frei)
        self.assertIn("Bezug fehlt", e.lasten["poolpumpe"].grund)

    def test_ev_budget_eingang_nicht_frisch_budget_none(self):
        """Kein gehaltenes Budget (Wallbox lud sonst mit 16 A weiter)."""
        h = Haus(nur=["wallbox"], wallbox=dict(frei_ist=True, leistung=7000))
        self.assertIsNone(h.zyklus(ueberschuss=5000, ueberschuss_frisch=False)
                          .ev["wallbox"].budget)
        self.assertIsNone(h.zyklus(ueberschuss=5000, bezug=None).ev["wallbox"].budget)
        h.setze("wallbox", leistung_frisch=False)
        self.assertIsNone(h.zyklus(ueberschuss=5000).ev["wallbox"].budget)

    def test_ueberschuss_fehlt_sichere_richtung(self):
        h = Haus(nur=["poolpumpe"])
        e = h.laufen(0, 120, ueberschuss=None)
        self.assertFalse(e.lasten["poolpumpe"].frei)
        self.assertIn("ueberschuss", e.fehlend)


class Wallbox(unittest.TestCase):

    def test_vorschau_phasen_schwellen(self):
        self.assertEqual(L.vorschau(1379), (0, 0))
        self.assertEqual(L.vorschau(1380), (1, 6))
        self.assertEqual(L.vorschau(3000), (1, 13))
        self.assertEqual(L.vorschau(4139), (1, 16))
        self.assertEqual(L.vorschau(4140), (3, 6))
        self.assertEqual(L.vorschau(20000), (3, 16))

    def test_auto_abgesteckt(self):
        h = Haus(nur=["wallbox"], wallbox=dict(steckt=False))
        self.assertEqual(h.zyklus(ueberschuss=9000).lasten["wallbox"].grund,
                         "Auto abgesteckt")

    def test_ampere_fuer_aktuelle_phase(self):
        """budget / (230 × AKTUELLE Phasen), nicht Ziel-Phase – sonst 6-A-Loch
        während der 2-min-Phasen-Hysterese. Seit 0.5.0 in wallbox.py."""
        W = modul("wallbox")
        budget = 3000                       # Vorschau: Ziel 1-phasig 13 A
        self.assertEqual(W.ziel_ampere(budget, 1), 13)
        budget = 4500                       # Vorschau schon 3-phasig, Wallbox noch 1-phasig
        self.assertEqual(W.ziel_ampere(budget, 1), 16)   # nicht 6 A der Ziel-Phase


def zwei_autos(a: dict, b: dict, nur: list[str] | None = None) -> Haus:
    """Haus mit einer zweiten Wallbox ("wallbox2", Prio 3, eigener Sensor)."""
    h = Haus(nur=["wallbox"] + (nur or []), wallbox=a)
    h.konfig.append(replace(KONFIG["wallbox"], kennung="wallbox2",
                            leistungssensor="sensor.wallbox2_leistung"))
    h.werte["wallbox2"] = replace(WERTE["wallbox"], prio=3, **b)
    return h


class ZweiWallboxen(unittest.TestCase):
    """EV-Topf seit logik 0.5.0: Headroom für alle Autos zusammen, Budget
    geteilt (Martin 17.12.2026: "dass beide was abbekommen")."""

    def test_zweites_auto_darf_mitladen(self):
        # Auto 1 lädt mit 5 kW, 1 kW gehen noch ins Netz: 6 kW für Autos.
        # Früher: Auto 1 reserviert 11 kW, Auto 2 käme erst ab 12,2 kW dran.
        h = zwei_autos(dict(frei_ist=True, leistung=5000), dict(leistung=0))
        e = h.laufen(0, 70, ueberschuss=1000, bezug=0)
        self.assertTrue(e.lasten["wallbox2"].frei, e.lasten["wallbox2"].grund)
        # Jetzt teilen beide: (1000 + 5000 + 0) / 2
        self.assertEqual(e.ev["wallbox"].budget, 3000)
        self.assertEqual(e.ev["wallbox2"].budget, 3000)

    def test_zu_wenig_fuer_zwei_bleibt_zu(self):
        # 2 kW für Autos: nach 1380 W Mindestanteil für Auto 1 bleiben 620 W
        h = zwei_autos(dict(frei_ist=True, leistung=1500), dict(leistung=0))
        e = h.laufen(0, 70, ueberschuss=500, bezug=0)
        self.assertFalse(e.lasten["wallbox2"].frei)
        self.assertEqual(e.ev["wallbox"].budget, 2000)      # wie mit einer Box

    def test_reicht_nicht_fuer_beide_vorrang_bekommt_alles(self):
        h = zwei_autos(dict(frei_ist=True, leistung=1400), dict(frei_ist=True, leistung=1400))
        # 2800 W reichen für zweimal 1380 W: je die Hälfte
        e = h.zyklus(ueberschuss=0, bezug=0)
        self.assertEqual(e.ev["wallbox"].budget, 1400)
        self.assertEqual(e.ev["wallbox2"].budget, 1400)
        # 2500 W nicht mehr: Vorrang bekommt alles
        e = h.zyklus(ueberschuss=0, bezug=300)
        self.assertEqual(e.ev["wallbox"].budget, 2500)
        self.assertEqual(e.ev["wallbox2"].budget, 0)

    def test_wer_mehr_braucht_bekommt_mehr(self):
        """Martin 17.12.: Auto A bei 20 %, Auto B braucht nur noch 10 % –
        A bekommt entsprechend mehr. 8 kW: je 1380 W, Rest 5240 W 6:1."""
        h = zwei_autos(dict(frei_ist=True, leistung=4000, bedarf=30.0),
                       dict(frei_ist=True, leistung=4000, bedarf=5.0))
        e = h.zyklus(ueberschuss=0, bezug=0)
        self.assertAlmostEqual(e.ev["wallbox"].budget, 1380 + 5240 * 6 / 7, delta=1)
        self.assertAlmostEqual(e.ev["wallbox2"].budget, 1380 + 5240 / 7, delta=1)

    def test_grund_und_ergebnis_zeigen_das_teilen(self):
        h = zwei_autos(dict(frei_ist=True, leistung=4000, bedarf=30.0),
                       dict(frei_ist=True, leistung=4000, bedarf=5.0))
        e = h.zyklus(ueberschuss=0, bezug=0)
        self.assertEqual(e.ev["wallbox"].geteilt_mit, ("wallbox2",))
        self.assertEqual(e.ev["wallbox"].bedarf, 30.0)
        self.assertIn("teilt PV mit wallbox2: 5871 W (Bedarf 30 kWh zu 5 kWh)",
                      e.lasten["wallbox"].grund)
        self.assertIn("teilt PV mit wallbox: 2129 W (Bedarf 5 kWh zu 30 kWh)",
                      e.lasten["wallbox2"].grund)

    def test_eine_wallbox_grund_unveraendert(self):
        e = Haus(nur=["wallbox"], wallbox=dict(frei_ist=True, leistung=4000)).zyklus(
            ueberschuss=0, bezug=0)
        self.assertNotIn("teilt", e.lasten["wallbox"].grund)
        self.assertEqual(e.ev["wallbox"].geteilt_mit, ())

    def test_volles_auto_nur_mindestanteil(self):
        h = zwei_autos(dict(frei_ist=True, leistung=4000, bedarf=20.0),
                       dict(frei_ist=True, leistung=4000, bedarf=0.0))
        e = h.zyklus(ueberschuss=0, bezug=0)
        self.assertEqual(e.ev["wallbox2"].budget, 1380)
        self.assertEqual(e.ev["wallbox"].budget, 8000 - 1380)

    def test_bedarf_unbekannt_teilt_gleich(self):
        h = zwei_autos(dict(frei_ist=True, leistung=4000, bedarf=None),
                       dict(frei_ist=True, leistung=4000, bedarf=None))
        e = h.zyklus(ueberschuss=0, bezug=0)
        self.assertEqual((e.ev["wallbox"].budget, e.ev["wallbox2"].budget), (4000, 4000))

    def test_bedarf_gewichte(self):
        g = L.bedarf_gewichte
        self.assertEqual(g([None, None]), [1.0, 1.0])
        self.assertEqual(g([0.0, 0.0]), [1.0, 1.0])
        self.assertEqual(g([10.0, None]), [10.0, 10.0])       # unbekannt = Schnitt
        self.assertEqual(g([30.0, -2.0]), [30.0, 0.0])

    def test_netzladen_teilt_nicht_mit(self):
        """Auto 2 lädt aus dem Netz (MinSOC): Seine Leistung ist kein
        Überschuss, Auto 1 rechnet wie allein."""
        h = zwei_autos(dict(frei_ist=True, leistung=3000),
                       dict(frei_ist=True, leistung=11000, lademerker="MinSOC"))
        e = h.zyklus(ueberschuss=1000, bezug=0)
        self.assertEqual(e.ev["wallbox"].budget, 4000)

    def test_klima_hinter_zwei_autos(self):
        """Der Headroom gilt für beide Autos zusammen: 14 kW PV, Autos
        zusammen 11 kW, Klima 3 kW bleibt."""
        h = zwei_autos(dict(frei_ist=True, leistung=6000),
                       dict(frei_ist=True, leistung=5000),
                       nur=["klima_wohnzimmer"])
        h.setze("klima_wohnzimmer", frei_ist=True, leistung=3000)
        e = h.zyklus(ueberschuss=0, bezug=0)
        self.assertTrue(e.lasten["klima_wohnzimmer"].frei, e.lasten["klima_wohnzimmer"].grund)
        self.assertTrue(e.lasten["wallbox2"].frei)


class Speicher(unittest.TestCase):

    @unittest.skip(SPEICHER)
    def test_mitternachts_rollover_prognose(self):
        """Vor 05 Uhr prognose_heute, ab 05 Uhr prognose_morgen."""

    @unittest.skip(SPEICHER)
    def test_fehlende_prognose_nicht_null(self):
        """float(0) bei fehlender Prognose -> Fehl-Ladung."""


if __name__ == "__main__":
    unittest.main()
