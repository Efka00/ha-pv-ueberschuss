"""PV-Prognose lesen (pvprognose.py): Stundenwerte je Anlage, Summe, Fenster.

Version 0.2.0

Changelog:
    0.1.0  2026-12-16  Erste Fassung (1.0.0, Umstieg auf Open-Meteo). Übernimmt
                       die Fälle der alten Tests von ladeplan.pv_fenster,
                       ladeplan.stunden_aus_solcast und pvlernen.stundenwerte.
    0.2.0  2026-12-16  Tag 3 bis 7 (1.0.1): tages_id, tagessumme.

Lokal:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

from datetime import date, datetime
import unittest

from _laden import modul

P = modul("pvprognose")

TAG = date(2026, 12, 16)


def open_meteo(werte: dict[int, float], tag: date = TAG) -> dict:
    """Attribute wie Open-Meteo Solar Forecast: wh_period in Wh je Stunde."""
    return {"unit_of_measurement": "kWh",
            "wh_period": {f"{tag.isoformat()}T{h:02d}:00:00+01:00": wh for h, wh in werte.items()}}


class Attribute(unittest.TestCase):

    def test_open_meteo(self):
        a = open_meteo({8: 85, 9: 577.75, 16: 0})
        self.assertEqual(P.stunden_aus_attributen(a, TAG), {8: 85.0, 9: 577.75, 16: 0.0})

    def test_anderer_tag_wird_ignoriert(self):
        self.assertEqual(P.stunden_aus_attributen(open_meteo({9: 100}), date(2026, 12, 17)), {})

    def test_solcast(self):
        detail = [
            {"period_start": datetime(2026, 12, 7, 9, 0), "pv_estimate": 0.5},
            {"period_start": "2026-12-07T14:00:00+01:00", "pv_estimate": "0.25"},
            {"period_start": "kaputt", "pv_estimate": 1},
            {"pv_estimate": None},
            "unsinn",
        ]
        self.assertEqual(P.stunden_aus_attributen({"detailedHourly": detail}),
                         {9: 0.5, 14: 0.25})

    def test_nichts(self):
        self.assertEqual(P.stunden_aus_attributen(None), {})
        self.assertEqual(P.stunden_aus_attributen({"wh_period": "unsinn"}), {})


class Anlagen(unittest.TestCase):

    def test_jede_anlage_mit_eigener_form(self):
        """Dach morgens, Carport mittags: jede Form zählt für sich."""
        dach = ("2.0", open_meteo({9: 500, 10: 500}))          # 1 kWh je Stunde
        carport = ("1.0", open_meteo({12: 250, 13: 750}))      # 0,25 / 0,75
        self.assertEqual(P.anlagen_stunden([dach, carport], TAG),
                         {9: 1.0, 10: 1.0, 12: 0.25, 13: 0.75})

    def test_betrag_aus_dem_zustand(self):
        """Die Stundenwerte liefern nur die Form, die Summe der Zustand."""
        self.assertEqual(P.anlagen_stunden([("4.0", open_meteo({9: 1, 10: 3}))], TAG),
                         {9: 1.0, 10: 3.0})

    def test_wh_als_einheit(self):
        a = {**open_meteo({9: 1}), "unit_of_measurement": "Wh"}
        self.assertEqual(P.anlagen_stunden([("1500", a)], TAG), {9: 1.5})

    def test_anlage_ohne_stundenwerte_mit_form_der_anderen(self):
        """Wie früher der Carport (Forecast.Solar, nur Tageswert)."""
        w = P.anlagen_stunden([("2.0", open_meteo({9: 1, 10: 3})), ("4.0", {})], TAG)
        self.assertAlmostEqual(w[9], 1.5)
        self.assertAlmostEqual(w[10], 4.5)

    def test_fehlende_anlage_keine_prognose(self):
        """Eine zu kleine Summe würde die Lernschicht verfälschen."""
        self.assertIsNone(P.anlagen_stunden(
            [("2.0", open_meteo({9: 1})), ("unavailable", open_meteo({9: 1}))], TAG))
        self.assertIsNone(P.anlagen_stunden([], TAG))

    def test_veralteter_stand_keine_prognose(self):
        """Kurz nach Mitternacht: Stundenwerte noch vom Vortag."""
        self.assertIsNone(P.anlagen_stunden(
            [("2.0", open_meteo({9: 1}, date(2026, 12, 15)))], TAG))

    def test_tag_ohne_ertrag(self):
        self.assertEqual(P.anlagen_stunden([("0", open_meteo({9: 0, 10: 0}))], TAG), {})

    def test_keine_form_nirgends(self):
        self.assertIsNone(P.anlagen_stunden([("2.0", {})], TAG))


class Fenster(unittest.TestCase):

    def test_vor_und_ab_fensterende(self):
        w = {8: 1.0, 10: 2.0, 12: 1.0, 13: 2.0, 15: 2.0}
        self.assertEqual(P.fenster(w, 13), (4.0, 4.0))

    def test_ohne_prognose(self):
        self.assertEqual(P.fenster(None, 13), (None, None))
        self.assertEqual(P.fenster({}, 13), (0, 0))


class SpaetereTage(unittest.TestCase):

    def test_id_aus_dem_sensor_heute(self):
        heute = "sensor.pv_dach_energy_production_today"
        self.assertEqual(P.tages_id(heute, 2), "sensor.pv_dach_energy_production_d2")
        self.assertEqual(P.tages_id(heute, 6), "sensor.pv_dach_energy_production_d6")

    def test_fremder_sensor_oder_heute_morgen_keine_id(self):
        self.assertIsNone(P.tages_id("sensor.solcast_pv_forecast_prognose_heute", 2))
        self.assertIsNone(P.tages_id("sensor.pv_dach_energy_production_today", 1))

    def test_summe_aller_anlagen(self):
        anlagen = [("4.0", {"unit_of_measurement": "kWh"}), ("1.5", {}),
                   ("500", {"unit_of_measurement": "Wh"})]
        self.assertAlmostEqual(P.tagessumme(anlagen), 6.0)

    def test_fehlt_eine_anlage_keine_summe(self):
        self.assertIsNone(P.tagessumme([("4.0", {}), ("unavailable", {})]))
        self.assertIsNone(P.tagessumme([]))


if __name__ == "__main__":
    unittest.main()
