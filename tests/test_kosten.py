"""Tests der Kostenrechnung (kosten.py) – ohne Home Assistant.

Version 0.2.0

Changelog:
    0.1.0  2026-12-18  Erste Fassung: Strommix wie realpreis.jinja, Aufteilung
                       mit Netz-Vorrang, Akku-Einkaufspreis wie die alte
                       Automation, Zähler je Zeitraum, Ladungen.
    0.2.0  2026-12-21  Autarkie und Eigenverbrauch: PV-Anteil im Akku, Buchung
                       von kwh_autark/kwh_verbrauch, Prozentwerte, Energie-
                       zähler seit Beginn. Beispiel = Zahlen vom 21.12.
"""

import unittest
from datetime import date

from _laden import modul

K = modul("kosten")
P = K.Preise(netz=0.30, pv=0.08, akku=0.20)


class Strommix(unittest.TestCase):
    def test_tag_pv_deckt_haus_und_laedt_akku(self):
        f = K.fluss(pv=5000, netz_bezug=0, einspeisung=1000, akku_leistung=-2000)
        self.assertEqual((f.haus, f.pv_haus, f.akku_haus, f.netz_haus), (2000, 2000, 0, 0))
        self.assertEqual((f.netz_akku, f.pv_akku), (0, 2000))

    def test_nacht_netzladung_des_akkus(self):
        f = K.fluss(pv=0, netz_bezug=3500, einspeisung=0, akku_leistung=-3000)
        self.assertEqual((f.haus, f.netz_haus, f.netz_akku, f.pv_akku), (500, 500, 3000, 0))

    def test_abends_aus_dem_akku(self):
        f = K.fluss(pv=100, netz_bezug=50, einspeisung=0, akku_leistung=800)
        self.assertEqual((f.haus, f.pv_haus, f.akku_haus, f.netz_haus), (950, 100, 800, 50))

    def test_nie_negativ(self):
        f = K.fluss(pv=-5, netz_bezug=0, einspeisung=300, akku_leistung=0)
        self.assertEqual(f.haus, 0)


class Aufteilung(unittest.TestCase):
    def test_netz_zuerst_ans_auto(self):
        # Haus 5000 W: 2000 Netz, 3000 PV. Auto 4000, Klima 1000.
        f = K.fluss(pv=3000, netz_bezug=2000, einspeisung=0, akku_leistung=0)
        lasten, haus = K.aufteilen(f, [("klima1", "klima", 1000), ("wallbox", "auto", 4000)])
        self.assertEqual(lasten["wallbox"], K.Anteil(2000, 0, 2000))
        self.assertEqual(lasten["klima1"], K.Anteil(0, 0, 1000))
        self.assertEqual(haus, K.Anteil(0, 0, 0))

    def test_nicht_netz_im_verhaeltnis_pv_akku(self):
        f = K.fluss(pv=1000, netz_bezug=0, einspeisung=0, akku_leistung=1000)
        lasten, haus = K.aufteilen(f, [("pool", "pool", 1000)])
        self.assertEqual(lasten["pool"], K.Anteil(0, 500, 500))
        self.assertEqual(haus, K.Anteil(0, 500, 500))

    def test_summe_ist_hausverbrauch_auch_bei_zu_grossen_lasten(self):
        f = K.fluss(pv=1000, netz_bezug=500, einspeisung=0, akku_leistung=0)
        lasten, haus = K.aufteilen(f, [("a", "auto", 3000), ("k", "klima", None)])
        summe = sum(a.gesamt for a in lasten.values()) + haus.gesamt
        self.assertAlmostEqual(summe, f.haus)
        self.assertEqual(lasten["k"], K.Anteil())

    def test_gruppen_aus_typen(self):
        self.assertEqual(K.gruppen_aus_typen(["klima", "wallbox", "pool_pumpe",
                                              "pool_waermepumpe", "hausakku"]),
                         ["auto", "klima", "pool", "haus", "gesamt"])


class Preise(unittest.TestCase):
    def test_tarif_go_ist_nacht(self):
        slots = [("GO", 17.2074), ("STANDARD", 27.2153)]
        self.assertEqual(K.tarif("GO", slots), K.NACHT)
        self.assertEqual(K.tarif("STANDARD", slots), K.TAG)
        self.assertEqual(K.tarif(None, slots), K.TAG)
        self.assertEqual(K.tarif("GO", []), K.TAG)

    def test_preis_in_cent(self):
        self.assertAlmostEqual(K.preis_eur(27.2, "ct/kWh"), 0.272)
        self.assertEqual(K.preis_eur(0.272, "€/kWh"), 0.272)
        self.assertIsNone(K.preis_eur(None, "€/kWh"))

    def test_akku_preis_wie_automation(self):
        # 6 kWh drin zu 20 ct, 1 kWh aus dem Netz zu 17 ct, eta 0,9:
        # gespeichert 0,9; alt = 6,9 − 0,9 = 6 -> (6×0,20 + 1×0,17) / 6,9
        p = K.akku_preis(0.20, 6.9, 1.0, 0.0, 0.17, 0.08, 0.9)
        self.assertAlmostEqual(p, (6 * 0.20 + 0.17) / 6.9)

    def test_akku_preis_pv_ladung_wird_billiger(self):
        self.assertLess(K.akku_preis(0.20, 5.0, 0.0, 1.0, 0.30, 0.08, 0.9), 0.20)

    def test_akku_preis_grenzen(self):
        self.assertEqual(K.akku_preis(0.20, 5.0, 0.0, 0.0, 0.3, 0.08, 0.9), 0.20)
        self.assertEqual(K.akku_preis(0.79, 0.0, 10.0, 0.0, 5.0, 0.08, 0.9), K.AKKU_PREIS_MAX)
        # eta unbekannt -> 0,9; unsinnig klein -> 0,7
        self.assertAlmostEqual(K.akku_preis(0.2, 0.0, 1.0, 0, 0.3, 0, None),
                               K.akku_preis(0.2, 0.0, 1.0, 0, 0.3, 0, 0.9))


class Buchen(unittest.TestCase):
    def _moment(self, tarif=K.TAG):
        # Nacht: Auto 3000 W aus dem Netz, Haus 500 W Netz, Akku lädt 2000 W aus dem Netz
        f = K.fluss(pv=0, netz_bezug=5500, einspeisung=0, akku_leistung=-2000)
        lasten, haus = K.aufteilen(f, [("wallbox", "auto", 3000)])
        return K.Moment(f, {"wallbox": ("auto", lasten["wallbox"])}, haus, P, tarif)

    def test_eine_stunde(self):
        b = K.buchen(self._moment(K.NACHT), 3600)
        # Schritt höchstens MAX_SCHRITT_S
        self.assertAlmostEqual(b.gruppen["auto"]["kwh_nacht"], 3.0 * 120 / 3600)

    def test_zwei_minuten(self):
        b = K.buchen(self._moment(K.NACHT), 120)
        h = 120 / 3600
        auto, haus, gesamt = b.gruppen["auto"], b.gruppen["haus"], b.gruppen["gesamt"]
        self.assertAlmostEqual(auto["kwh_nacht"], 3.0 * h)
        self.assertAlmostEqual(auto["netz_eur"], 3.0 * h * 0.30)
        self.assertAlmostEqual(auto["real_eur"], 3.0 * h * 0.30)
        # Haus: Netzkosten mit Netzladung des Akkus, Realkosten ohne
        self.assertAlmostEqual(haus["kwh_nacht"], 2.5 * h)
        self.assertAlmostEqual(haus["kwh_netz_akku"], 2.0 * h)
        self.assertAlmostEqual(haus["netz_eur"], 2.5 * h * 0.30)
        self.assertAlmostEqual(haus["real_eur"], 0.5 * h * 0.30)
        # Gesamt: Netz am Zähler, Realkosten = Summe
        self.assertAlmostEqual(gesamt["kwh_nacht"], 5.5 * h)
        self.assertEqual(gesamt["kwh_tag"], 0)
        self.assertAlmostEqual(gesamt["real_eur"], auto["real_eur"] + haus["real_eur"])
        self.assertAlmostEqual(b.lasten["wallbox"]["kwh_nacht"], 3.0 * h)

    def test_raten(self):
        r = self._moment().raten()
        self.assertAlmostEqual(r["auto"][0], 0.9)          # 3 kW × 30 ct
        self.assertAlmostEqual(r["haus"], (0.15, 0.75))     # real 0,5 kW, netz 2,5 kW
        self.assertAlmostEqual(r["gesamt"][1], 1.65)


class Zeitraeume(unittest.TestCase):
    def test_periode(self):
        d = date(2026, 12, 18)
        self.assertEqual([K.periode(d, z) for z in K.ZEITRAEUME], ["2026-12-18", "2026-12", "2026"])
        self.assertEqual(K.periode_beginn("2026-12"), date(2026, 12, 1))
        self.assertEqual(K.periode_beginn("2026"), date(2026, 1, 1))
        self.assertEqual(K.periode_beginn("2026-12-18"), date(2026, 12, 18))

    def test_rollen_und_summe(self):
        buch = K.Kostenbuch()
        buch.buchen(date(2026, 12, 31), {"auto": {"real_eur": 1.0, "netz_eur": 0.5}})
        buch.buchen(date(2026, 12, 31), {"auto": {"real_eur": 1.0}})
        self.assertEqual(buch.wert("tag", "auto", "real_eur"), 2.0)
        gerollt = buch.rollen(date(2027, 1, 1))
        self.assertEqual(gerollt, ["tag", "monat", "jahr"])
        self.assertEqual(buch.wert("jahr", "auto", "real_eur"), 0.0)
        self.assertEqual(buch.summe("auto"), 2.0)               # seit Beginn: bleibt
        self.assertEqual(buch.rollen(date(2027, 1, 1)), [])

    def test_speicherform_bleibt_dasselbe_dict(self):
        daten: dict = {}
        buch = K.Kostenbuch(daten)
        buch.buchen(date(2026, 12, 18), {"haus": {"netz_eur": 1.0}})
        self.assertEqual(daten["zeitraeume"]["tag"]["gruppen"]["haus"]["netz_eur"], 1.0)
        self.assertIs(K.Kostenbuch(daten).daten, daten)

    def test_startwert_setzen(self):
        buch = K.Kostenbuch()
        buch.rollen(date(2026, 12, 18))
        buch.setzen("monat", "auto", netz_eur=12.5, kwh_nacht=70.0)
        self.assertEqual(buch.werte("monat", "auto"), {"netz_eur": 12.5, "kwh_nacht": 70.0})



class Autarkie(unittest.TestCase):
    def test_netzladung_senkt_den_pv_anteil(self):
        # Halb voller Akku (5 kWh) zur Hälfte PV, 1 kWh aus dem Netz dazu
        a = K.akku_pv_anteil(0.5, 5.0, 1.0, 0.0, 0.9)
        self.assertAlmostEqual(a, (4.1 * 0.5) / 5.0)

    def test_pv_ladung_hebt_ihn_verluste_kuerzen_sich(self):
        # Leerer Akku nur aus PV geladen -> praktisch 100 %, egal welches eta
        # (Inhalt danach = das Gespeicherte, 5 kWh × eta)
        for eta in (0.7, 0.9, 1.0):
            self.assertGreater(K.akku_pv_anteil(0.0, 5.0 * eta, 0.0, 5.0, eta), 0.98)

    def test_ohne_ladung_unveraendert_und_grenzen(self):
        self.assertEqual(K.akku_pv_anteil(0.3, 5.0, 0.0, 0.0, 0.9), 0.3)
        self.assertEqual(K.akku_pv_anteil(1.0, 0.0, 0.0, 10.0, None), 1.0)
        self.assertEqual(K.akku_pv_anteil(0.0, 0.0, 10.0, 0.0, None), 0.0)

    def _tag(self, akku_pv):
        # Mittag: PV 2000 W, Akku gibt 1000 W, Netz 500 W, Auto lädt 1500 W
        f = K.fluss(pv=2000, netz_bezug=500, einspeisung=0, akku_leistung=1000)
        lasten, haus = K.aufteilen(f, [("wallbox", "auto", 1500)])
        m = K.Moment(f, {"wallbox": ("auto", lasten["wallbox"])}, haus, P, K.TAG, akku_pv)
        return K.buchen(m, 120)

    def test_akkustrom_zaehlt_nur_mit_seinem_pv_anteil(self):
        h = 120 / 3600
        voll = self._tag(1.0).gruppen["gesamt"]
        netz = self._tag(0.0).gruppen["gesamt"]
        self.assertAlmostEqual(voll["kwh_verbrauch"], 3.5 * h)
        self.assertAlmostEqual(voll["kwh_autark"], 3.0 * h)        # PV + ganzer Akku
        self.assertAlmostEqual(netz["kwh_autark"], 2.0 * h)        # nur PV
        # Auto bekommt zuerst das Netz (500 W), Rest aus PV:Akku = 2:1
        auto = self._tag(0.0).gruppen["auto"]
        self.assertAlmostEqual(auto["kwh_autark"], 1000 * 2 / 3 / 1000 * h)

    def test_netzladung_des_akkus_ist_kein_verbrauch(self):
        f = K.fluss(pv=0, netz_bezug=2500, einspeisung=0, akku_leistung=-2000)
        _lasten, haus = K.aufteilen(f, [])
        g = K.buchen(K.Moment(f, {}, haus, P, K.NACHT), 120).gruppen["gesamt"]
        self.assertAlmostEqual(g["kwh_verbrauch"], 0.5 * 120 / 3600)
        self.assertEqual(g["kwh_autark"], 0.0)

    def test_beispiel_21_12(self):
        # Kostal: (PV + Akku) / Verbrauch = 73 %; der Akku war nachts aus dem Netz voll
        w = {"kwh_autark": 2.53 + 4.12 * 0.05, "kwh_verbrauch": 2.39 + 4.12 + 2.53}
        self.assertAlmostEqual(K.autarkie(w), 30.3, places=1)
        self.assertIsNone(K.autarkie({"kwh_verbrauch": 0.001}))

    def test_eigenverbrauch_mit_nebenanlagen(self):
        f = K.fluss(pv=3000, netz_bezug=0, einspeisung=1000, akku_leistung=-500)
        _lasten, haus = K.aufteilen(f, [])
        g = K.buchen(K.Moment(f, {}, haus, P, K.TAG), 120).gruppen["gesamt"]
        self.assertAlmostEqual(K.eigenverbrauch(g), 100 * 2 / 3)
        self.assertIsNone(K.eigenverbrauch({}))
        self.assertEqual(K.eigenverbrauch({"kwh_pv_erzeugt": 1, "kwh_einspeisung": 2}), 0.0)

    def test_energiezaehler_seit_beginn_und_alter_speicher(self):
        daten = {"zeitraeume": {}, "summe": {}}              # Speicher von 1.2.0
        buch = K.Kostenbuch(daten)
        buch.buchen(date(2026, 12, 21), {"gesamt": {"kwh_autark": 1.0, "kwh_verbrauch": 3.0}})
        buch.rollen(date(2027, 1, 1))
        buch.buchen(date(2027, 1, 1), {"gesamt": {"kwh_autark": 0.5, "kwh_verbrauch": 1.0}})
        self.assertEqual(buch.energie("kwh_autark"), 1.5)
        self.assertEqual(buch.energie("kwh_verbrauch"), 4.0)
        self.assertEqual(buch.wert("jahr", "gesamt", "kwh_verbrauch"), 1.0)


class Ladungen(unittest.TestCase):
    def test_buchen_und_text(self):
        l = K.ladung_neu("2026-12-18T22:00:00+01:00")
        K.ladung_buchen(l, {"kwh_nacht": 10.0, "kwh_pv": 2.0, "real_eur": 1.886})
        self.assertEqual(K.ladung_kwh(l), 12.0)
        self.assertEqual(K.ladung_text(l), "1.89 € · 12.00 kWh")

    def test_alter_helfertext(self):
        l = K.ladung_aus_text("0.01 € · 0.05 kWh")
        self.assertEqual((l["eur"], K.ladung_kwh(l)), (0.01, 0.05))
        self.assertIsNone(K.ladung_aus_text("unknown"))
        self.assertIsNone(K.ladung_aus_text(None))


if __name__ == "__main__":
    unittest.main()
