"""Lasttypen, Kennungen und entity_ids.

Lokal:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import unittest

from _laden import PAKET, modul

T = modul("lasttypen")

# Die IDs, die pv_allocator.py v2.0 per set_state geschrieben hat. Dashboard
# und Hands-Automationen lesen genau diese – sie müssen 1:1 entstehen.
ALTSYSTEM_LASTEN = {
    "poolpumpe": "pool_pumpe",
    "poolheizung": "pool_waermepumpe",
    "klima_wohnzimmer": "klima",
    "klima_ankleide": "klima",
    "klima_badezimmer": "klima",
    "klima_schlafzimmer": "klima",
    "wallbox": "wallbox",
    "luftentfeuchter": "entfeuchter",
}


class AlteIdsBleiben(unittest.TestCase):
    """Phase 1: Schnittstelle unverändert."""

    def test_status_ids_wie_im_altsystem(self):
        for kennung, typ in ALTSYSTEM_LASTEN.items():
            ids = T.entity_ids(kennung, T.LASTTYPEN[typ])
            self.assertEqual(ids["status"], f"sensor.brain_{kennung}")

    def test_ev_budget_der_wallbox_hat_die_alte_id(self):
        ids = T.entity_ids("wallbox", T.LASTTYPEN["wallbox"])
        self.assertEqual(ids["ev_budget"], "sensor.brain_ev_budget")

    def test_hauptgeraet(self):
        self.assertEqual(T.HAUPT_IDS["status"], "sensor.brain_status")

    def test_altsystem_lasten_kollidieren_nicht(self):
        vorhanden = {}
        for kennung, typ in ALTSYSTEM_LASTEN.items():
            self.assertIsNone(
                T.kennung_pruefen(kennung, T.LASTTYPEN[typ], vorhanden), kennung)
            vorhanden[kennung] = T.LASTTYPEN[typ]


class NeueLast(unittest.TestCase):
    """Neue Last = Subentry, auch eine zweite Wallbox."""

    def test_zweite_wallbox_bekommt_eigenes_schema(self):
        ids = T.entity_ids("wallbox_carport", T.LASTTYPEN["wallbox"])
        self.assertEqual(ids["ev_budget"], "sensor.brain_wallbox_carport_ev_budget")
        self.assertEqual(ids["vorschau_phasen"],
                         "sensor.brain_wallbox_carport_vorschau_phasen")

    def test_zweite_wallbox_neben_erster_erlaubt(self):
        vorhanden = {"wallbox": T.LASTTYPEN["wallbox"]}
        self.assertIsNone(T.kennung_pruefen(
            "wallbox_carport", T.LASTTYPEN["wallbox"], vorhanden))

    def test_nur_wallbox_liefert_ev_budget(self):
        for typ in T.LASTTYPEN.values():
            ids = T.entity_ids("x", typ)
            self.assertEqual("ev_budget" in ids, typ.ev_budget, typ.schluessel)


class Phase2(unittest.TestCase):
    """Priorität als Entity für alle, eigene Regler beim Entfeuchter."""

    def test_jede_last_hat_prioritaet(self):
        for kennung, typ in ALTSYSTEM_LASTEN.items():
            ids = T.entity_ids(kennung, T.LASTTYPEN[typ])
            self.assertEqual(ids["prioritaet"], f"number.brain_{kennung}_prioritaet")

    def test_prio_ist_kein_formularfeld_mehr(self):
        for typ in T.LASTTYPEN.values():
            self.assertNotIn("prio", {f.schluessel for f in typ.felder})

    def test_vier_modi(self):
        self.assertEqual(T.MODI, ("Automatik", "Manuell", "Aus", "Deaktiviert"))

    def test_entfeuchter_ids(self):
        ids = T.entity_ids("luftentfeuchter", T.LASTTYPEN["entfeuchter"])
        self.assertEqual(ids["modus"], "select.brain_luftentfeuchter_modus")
        # Seit 0.13.0 gelernt: Sensor statt Regler
        self.assertEqual(ids["einschalten_ab"], "sensor.brain_luftentfeuchter_einschalten_ab")
        self.assertEqual(ids["leistung_gelernt"],
                         "sensor.brain_luftentfeuchter_leistung_gelernt")
        self.assertEqual(ids["abwerfen_ab"], "number.brain_luftentfeuchter_abwerfen_ab")
        self.assertEqual(ids["minsoc"], "number.brain_luftentfeuchter_minsoc")

    def test_entfeuchter_schaltet_selbst_ohne_helfer(self):
        typ = T.LASTTYPEN["entfeuchter"]
        felder = {f.schluessel for f in typ.felder}
        self.assertEqual(typ.aktor, "schalter")
        self.assertIn("schalter", felder)
        for helfer in ("freigabe", "modus", "ein", "aus", "minsoc"):
            self.assertNotIn(helfer, felder)

    def test_entfeuchter_standard_wie_helfer_heute(self):
        typ = T.LASTTYPEN["entfeuchter"]
        werte = {r.schluessel: T.regler_standard(typ, r) for r in T.EIGENE_REGLER}
        self.assertEqual(werte["einschalten_ab"], 350)
        self.assertEqual(werte["abwerfen_ab"], 200)
        self.assertEqual(werte["minsoc"], 80)

    def test_regler_alt_feld_zeigt_auf_helferfeld(self):
        helfer = {f.schluessel for f in T.HELFER_REGLER}
        for r in T.EIGENE_REGLER:
            self.assertIn(r.alt_feld, helfer, r.schluessel)


class PoolUndKlima(unittest.TestCase):
    """Phase 2: Pool-Pumpe, Pool-WP, Klimas schalten selbst."""

    def test_pool_pumpe_ids(self):
        ids = T.entity_ids("poolpumpe", T.LASTTYPEN["pool_pumpe"])
        self.assertEqual(ids["laufzeit_heute"], "sensor.brain_poolpumpe_laufzeit_heute")
        self.assertEqual(ids["quota_soll"], "sensor.brain_poolpumpe_quota_soll")
        self.assertEqual(ids["quota_fallback"], "binary_sensor.brain_poolpumpe_quota_fallback")
        self.assertEqual(ids["modus"], "select.brain_poolpumpe_modus")

    def test_waermepumpe_boost(self):
        ids = T.entity_ids("poolheizung", T.LASTTYPEN["pool_waermepumpe"])
        self.assertEqual(ids["boost_abend"], "switch.brain_poolheizung_boost_abend")
        self.assertEqual(ids["boost_morgen"], "switch.brain_poolheizung_boost_morgen")

    def test_standardwerte_wie_helfer(self):
        erwartet = {"pool_pumpe": (200, 200, 30), "pool_waermepumpe": (1400, 450, 48),
                    "klima": (600, 450, 60)}
        for name, (ein, aus, soc) in erwartet.items():
            typ = T.LASTTYPEN[name]
            werte = {r.schluessel: T.regler_standard(typ, r) for r in T.EIGENE_REGLER}
            self.assertEqual((werte["einschalten_ab"], werte["abwerfen_ab"],
                              werte["minsoc"]), (ein, aus, soc), name)

    def test_mindestzeiten_wie_automationen(self):
        def std(typ, feld):
            f = next(f for f in T.LASTTYPEN[typ].felder if f.schluessel == feld)
            return T.standardwert(T.LASTTYPEN[typ], f)
        self.assertEqual((std("pool_pumpe", "min_laufzeit"), std("pool_pumpe", "min_pause")), (10, 5))
        self.assertEqual((std("pool_waermepumpe", "min_laufzeit"),
                          std("pool_waermepumpe", "min_pause")), (30, 10))
        self.assertEqual((std("klima", "min_laufzeit"), std("klima", "min_pause")), (10, 5))

    def test_betriebsart_kollidiert_nicht(self):
        self.assertEqual(T.kennung_pruefen("klima_betriebsart", T.LASTTYPEN["generisch"], {}),
                         None)  # sensor.brain_klima_betriebsart ≠ select.brain_klima_betriebsart


class Wallbox(unittest.TestCase):
    """Wallbox: go-e, alle Bedienwerte und der Ladeplan als Entities (0.8.0)."""

    def test_ids(self):
        ids = T.entity_ids("wallbox", T.LASTTYPEN["wallbox"])
        self.assertEqual(ids["ev_budget"], "sensor.brain_ev_budget")    # Altlast bleibt
        self.assertEqual(ids["lademerker"], "sensor.brain_wallbox_lademerker")
        self.assertEqual(ids["einschalten_ab"], "number.brain_wallbox_einschalten_ab")
        self.assertEqual(ids["minsoc_speicher"], "number.brain_wallbox_minsoc_speicher")
        self.assertEqual(ids["modus"], "select.brain_wallbox_modus")   # seit 05.12.
        # Seit 0.8.0 eigene Regler statt Helfer (Ladeplan in der Integration)
        self.assertEqual(ids["minsoc"], "number.brain_wallbox_minsoc")
        self.assertEqual(ids["minsoc_ev"], "number.brain_wallbox_minsoc_ev")
        self.assertEqual(ids["vollladen"], "switch.brain_wallbox_vollladen")
        self.assertEqual(ids["nacht_voll"], "switch.brain_wallbox_nacht_voll")
        self.assertEqual(ids["nachtziel"], "sensor.brain_wallbox_nachtziel")
        self.assertEqual(ids["schicht_heute"], "sensor.brain_wallbox_schicht_heute")
        self.assertEqual(ids["spaetschicht"], "binary_sensor.brain_wallbox_spaetschicht")

    def test_keine_helfer_mehr(self):
        felder = {f.schluessel for f in T.LASTTYPEN["wallbox"].felder}
        for f in ("minsoc", "minsoc_ev", "maxsoc_ev", "spaetschicht", "vollladen",
                  "freigabe", "ein", "aus", "lademerker", "modus", "modus_an"):
            self.assertNotIn(f, felder)
        for f in ("kalender", "nacht_beginn", "nacht_ende", "fenster_ende", "abgleich_zeit"):
            self.assertIn(f, felder)
            self.assertEqual(T.gruppe_von(f), "ladeplan")

    def test_startwerte_aus_alten_helfern(self):
        alt = {r.schluessel: r.alt_entity for r in T.alle_regler(T.LASTTYPEN["wallbox"])}
        self.assertEqual(alt["wintermodus"], "input_boolean.ev1_wintermodus_aktiv")
        self.assertEqual(alt["winter_boden"], "input_number.ev1_minsoc_winter")
        self.assertEqual(alt["nacht_voll"], "input_boolean.octopus_ev_laden")
        # Tageswerte bewusst NICHT aus Helfern (nachts stünde dort der Plan)
        self.assertIsNone(alt["minsoc_ev"])
        self.assertIsNone(alt["maxsoc_ev"])

    def test_modus_startwert_aus_ladeeinstellung(self):
        [modus] = [r for r in T.LASTTYPEN["wallbox"].eigene_regler if r.schluessel == "modus"]
        self.assertEqual(modus.optionen, T.MODI)
        self.assertEqual(modus.alt_zuordnung["PV"], "Automatik")
        self.assertEqual(modus.alt_zuordnung["Manuell"], "Automatik")   # war Regime
        self.assertEqual(modus.alt_zuordnung["Off"], "Aus")

    def test_standard_wie_helfer(self):
        typ = T.LASTTYPEN["wallbox"]
        werte = {r.schluessel: T.regler_standard(typ, r) for r in T.alle_regler(typ)}
        # Werte der Automation und des CONFIG-Blocks der App (Stand 05.12.2026)
        erwartet = {"modus": "Automatik", "einschalten_ab": 1200, "abwerfen_ab": 550,
                    "minsoc": 70, "minsoc_speicher": 35, "minsoc_ev": 20, "maxsoc_ev": 90,
                    "vollladen": False, "nacht_voll": False, "speicher_support": False,
                    "gate_dynamik": False, "wintermodus": False, "minsoc_sonnig": 25,
                    "winter_boden": 50, "plan_frei": 35, "plan_frueh": 50,
                    "plan_spaet_min": 40, "plan_spaet_max": 55, "plan_srb_min": 60,
                    "plan_srb_max": 70, "plan_srb_we": 40, "pv_wenig": 8, "pv_viel": 25,
                    "pv_nachmittag": 20, "kwh_pro_prozent": 0.854,
                    # seit 0.9.0 Regler statt Helfer (Stand Helfer 15.12.2026)
                    "speicher_offset": 3000}
        self.assertEqual(werte, erwartet)


class HauptRegler(unittest.TestCase):
    """Globale Regler des Brains (seit 0.9.0 Entities statt Helfer)."""

    def test_standard_wie_helferstand(self):
        werte = {r.schluessel: r.standard for r in T.HAUPT_REGLER}
        self.assertEqual(werte, {
            "engage_delay": 120, "disengage_delay": 90, "engage_confirm": 60,
            "ride_through_abwurf": 60, "ev_headroom": 11000, "ev_laedt_ab": 300,
            "einspeise_minsoc_frei": 300,
            # Kosten (seit 1.2.0): Preis des PV-Stroms in ct/kWh
            "einspeiseverguetung": 8.0})

    def test_startwert_aus_dem_alten_helfer(self):
        for r in T.HAUPT_REGLER:
            self.assertEqual(r.alt_feld, r.schluessel)          # Schlüssel im Hauptentry
            # Brain-Helfer der Phase 1; die Einspeisevergütung aus dem Realpreis
            self.assertTrue(r.alt_entity.split(".")[1].startswith(("brain_", "realpreis_")))

    def test_entity_ids(self):
        self.assertEqual(T.HAUPT_IDS["engage_delay"], "number.brain_engage_delay")
        # Seit 1.1.0 weg (gezielte Verdrängung)
        self.assertNotIn("greedy_verdraengung", T.HAUPT_IDS)
        self.assertEqual(T.HAUPT_IDS["einspeiseverguetung"], "number.brain_einspeiseverguetung")

    def test_kosten_ids(self):
        ids = T.kosten_ids("auto")
        self.assertEqual(ids["netzkosten_auto_tag"], "sensor.brain_netzkosten_auto_tag")
        self.assertEqual(ids["realkosten_auto_jahr"], "sensor.brain_realkosten_auto_jahr")
        self.assertEqual(ids["realkosten_auto"], "sensor.brain_realkosten_auto")
        self.assertEqual(ids["kostenrate_auto"], "sensor.brain_kostenrate_auto")
        self.assertEqual(len(ids), 8)

    def test_planwerte_wie_ladeplan(self):
        # Eine Quelle für Standards: Regler und ladeplan.Einstellungen gleich
        P = modul("ladeplan")
        typ = T.LASTTYPEN["wallbox"]
        werte = {r.schluessel: T.regler_standard(typ, r) for r in T.alle_regler(typ)}
        e = P.Einstellungen()
        for regler, feld in (("plan_frei", "frei"), ("plan_frueh", "frueh"),
                             ("plan_spaet_min", "spaet_min"), ("plan_spaet_max", "spaet_max"),
                             ("plan_srb_min", "srb_min"), ("plan_srb_max", "srb_max"),
                             ("plan_srb_we", "srb_we"), ("pv_wenig", "pv_wenig"),
                             ("pv_viel", "pv_viel"), ("pv_nachmittag", "pv_nachmittag"),
                             ("winter_boden", "winter_boden")):
            self.assertEqual(werte[regler], getattr(e, feld), regler)


class KennungPruefen(unittest.TestCase):

    def test_ungueltig(self):
        for k in ("", "Wallbox", "1klima", "klima wohnzimmer", "küche"):
            self.assertEqual(
                T.kennung_pruefen(k, T.LASTTYPEN["generisch"], {}),
                "kennung_ungueltig", k)

    def test_vergeben(self):
        vorhanden = {"poolpumpe": T.LASTTYPEN["pool_pumpe"]}
        self.assertEqual(
            T.kennung_pruefen("poolpumpe", T.LASTTYPEN["generisch"], vorhanden),
            "kennung_vergeben")

    def test_kollision_mit_grund_sensor_einer_anderen_last(self):
        # "wallbox_grund" -> sensor.brain_wallbox_grund = Grund der Last "wallbox"
        vorhanden = {"wallbox": T.LASTTYPEN["wallbox"]}
        self.assertEqual(
            T.kennung_pruefen("wallbox_grund", T.LASTTYPEN["generisch"], vorhanden),
            "kennung_kollision")

    def test_kollision_mit_hauptgeraet(self):
        # "status" -> sensor.brain_status = Rest-Budget
        self.assertEqual(
            T.kennung_pruefen("status", T.LASTTYPEN["generisch"], {}),
            "kennung_kollision")


class LastPruefen(unittest.TestCase):

    def _voll(self, typ):
        return {f.schluessel: "x" for f in typ.felder if f.pflicht}

    def test_vollstaendig(self):
        for typ in T.LASTTYPEN.values():
            self.assertEqual(T.last_pruefen(typ, self._voll(typ), "k"), {})

    def test_pflichtfeld_fehlt(self):
        typ = T.LASTTYPEN["wallbox"]
        daten = self._voll(typ)
        del daten["frc"]
        self.assertEqual(T.last_pruefen(typ, daten, "k"), {"frc": "pflichtfeld"})

    def test_last_nicht_eigene_voraussetzung(self):
        typ = T.LASTTYPEN["pool_waermepumpe"]
        daten = {**self._voll(typ), "voraussetzung": "poolheizung"}
        self.assertEqual(T.last_pruefen(typ, daten, "poolheizung"),
                         {"voraussetzung": "selbstbezug"})


class TypenVollstaendig(unittest.TestCase):
    """Sicherheitsnetz für "neuer Typ = ein Eintrag": fehlt etwas, schlägt
    dieser Test fehl statt erst im Formular."""

    def setUp(self):
        self.texte = {
            name: json.loads((PAKET / pfad).read_text(encoding="utf-8"))
            for name, pfad in (("strings", "strings.json"),
                               ("de", "translations/de.json"),
                               ("en", "translations/en.json"))
        }

    def test_feldschluessel_eindeutig(self):
        for typ in T.LASTTYPEN.values():
            schluessel = [f.schluessel for f in typ.felder]
            self.assertEqual(len(schluessel), len(set(schluessel)), typ.schluessel)

    def test_jeder_typ_hat_die_gemeinsamen_felder(self):
        gemeinsam = {f.schluessel for f in T.GEMEINSAM}
        for typ in T.LASTTYPEN.values():
            if not typ.zuteilung:
                continue                 # Hausakku ist keine Last der Zuteilung
            self.assertLessEqual(gemeinsam, {f.schluessel for f in typ.felder})

    def test_jeder_typ_und_jedes_feld_ist_uebersetzt(self):
        for sprache, texte in self.texte.items():
            optionen = texte["selector"]["lasttyp"]["options"]
            abschnitte = texte["options"]["step"]["last_einstellungen"]["sections"]
            for typ in T.LASTTYPEN.values():
                self.assertIn(typ.schluessel, optionen, f"{sprache}: {typ.schluessel}")
                for f in typ.felder:
                    gruppe = T.gruppe_von(f.schluessel)
                    self.assertIn(f.schluessel, abschnitte[gruppe]["data"],
                                  f"{sprache}: {f.schluessel}")

    def test_jedes_feld_hat_eine_beschreibung(self):
        abschnitte = self.texte["de"]["options"]["step"]["last_einstellungen"]["sections"]
        for typ in T.LASTTYPEN.values():
            for f in typ.felder:
                beschreibung = abschnitte[T.gruppe_von(f.schluessel)].get("data_description", {})
                self.assertIn(f.schluessel, beschreibung, f.schluessel)

    def test_jedes_feld_genau_einem_abschnitt_zugeordnet(self):
        alle = [f for _, felder in T.GRUPPEN.values() for f in felder]
        self.assertEqual(len(alle), len(set(alle)))
        for typ in T.LASTTYPEN.values():
            for f in typ.felder:
                self.assertIn(f.schluessel, alle, f.schluessel)

    def test_aktor_bekannt(self):
        # aktor.py importiert HA, daher nur gegen die bekannten Schlüssel.
        for typ in T.LASTTYPEN.values():
            self.assertIn(typ.aktor, {"freigabe", "schalter", "pool_pumpe",
                                      "waermepumpe", "klima", "wallbox", "hausakku"},
                          typ.schluessel)

    def test_selbst_schaltende_typen_nennen_ihr_geraet(self):
        for typ in T.LASTTYPEN.values():
            if typ.aktor != "freigabe" and typ.zuteilung:
                self.assertIn(typ.geraet_feld, {f.schluessel for f in typ.felder},
                              typ.schluessel)

    def test_eigene_regler_haben_standardwerte(self):
        for typ in T.LASTTYPEN.values():
            if typ.eigene_regler:
                for r in T.EIGENE_REGLER:
                    self.assertIsNotNone(T.regler_standard(typ, r),
                                         (typ.schluessel, r.schluessel))


if __name__ == "__main__":
    unittest.main()


class Hausakku(unittest.TestCase):
    """Gerät Hausakku (seit 0.8.0): keine Last der Zuteilung."""

    def test_kein_platz_in_der_zuteilung(self):
        typ = T.LASTTYPEN["hausakku"]
        self.assertFalse(typ.zuteilung)
        self.assertEqual(typ.aktor, "hausakku")

    def test_ansteuerung_wie_die_alte_automation(self):
        typ = T.LASTTYPEN["hausakku"]
        std = {f.schluessel: T.standardwert(typ, f) for f in typ.felder}
        self.assertEqual((std["hub"], std["slave"], std["register"]), ("kostal_wr", 71, 1034))
        self.assertEqual(std["modus_extern"], "2")
        self.assertEqual((std["nachtladung_beginn"], std["nachtladung_ende"], std["ladeende"]),
                         ("00:05:00", "05:00:00", "04:30:00"))

    def test_entladesperre_gehoert_dem_hausakku(self):
        felder = {f.schluessel for f in T.LASTTYPEN["hausakku"].felder}
        self.assertLessEqual({"akku_sperre", "akku_sperre_laden", "akku_sperre_normal"}, felder)
        wallbox = {f.schluessel for f in T.LASTTYPEN["wallbox"].felder}
        self.assertNotIn("akku_sperre", wallbox)

    def test_regler_startwerte_aus_den_helfern(self):
        alt = {r.schluessel: r.alt_entity for r in T.LASTTYPEN["hausakku"].eigene_regler}
        self.assertEqual(alt["ladeleistung"], "input_number.speicher_ladeleistung")
        self.assertEqual(alt["max_soc"], "input_number.speicher_netzladung_max_soc")
        self.assertEqual(alt["netzladung"], "input_boolean.speicher_netzladung_aktiv")

