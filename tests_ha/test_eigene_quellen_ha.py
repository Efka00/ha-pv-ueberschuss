"""Eigene Rechnung statt Template-Helfer (0.15.0): Überschuss, Bezug,
Tagesmax aus der Wettervorhersage, globale Regler und die Speicherentladung
der Wallbox als Entities.

Lokal:  pip install pytest-homeassistant-custom-component && pytest
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from homeassistant.core import SupportsResponse
from homeassistant.util import dt as dt_util

from custom_components.pv_ueberschuss.const import QUELLEN_STANDARD
from custom_components.pv_ueberschuss.wetter import tagesmax_heute

import test_wallbox_ha
from test_wallbox_ha import GOE, _einrichten, _zyklus, uhr  # noqa: F401

AKKU = "sensor.plenticore_battery_power"         # negativ = laden
NETZ = "sensor.ksem_active_power_from_grid"
EINSPEISUNG = QUELLEN_STANDARD["einspeisung"]
WETTER = "weather.forecast_home"


def _wert(hass, eid: str) -> float:
    return float(hass.states.get(eid).state)


async def test_ueberschuss_und_bezug_selbst_gerechnet(hass, uhr, monkeypatch):
    """Wie die alten Helfer: Überschuss = (Einspeisung + Akku-Ladung) × 0,9,
    Bezug = Netzbezug + Akku-Entladung. Der alte Helfer (3000) zählt nicht."""
    for eid, wert in ((AKKU, "-2000"), (EINSPEISUNG, "1000"), (NETZ, "0")):
        monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, eid, wert)
    entry = await _einrichten(hass, GOE)
    brain = entry.runtime_data
    await _zyklus(hass, uhr)
    assert brain.global_stand.ueberschuss == pytest.approx(2700)
    assert brain.global_stand.bezug == 0
    assert _wert(hass, "sensor.brain_ueberschuss") == pytest.approx(2700)
    # Akku entlädt 1500 W, Netz 200 W
    hass.states.async_set(AKKU, "1500")
    hass.states.async_set(EINSPEISUNG, "0")
    hass.states.async_set(NETZ, "200")
    await _zyklus(hass, uhr)
    assert brain.global_stand.ueberschuss == 0
    assert brain.global_stand.bezug == pytest.approx(1700)
    assert brain.quelle_wert("ueberschuss") == 0          # Wallbox liest dasselbe


async def test_ohne_akku_leistung_gilt_der_alte_helfer(hass, uhr):
    entry = await _einrichten(hass, GOE)                    # Akku-Sensor fehlt
    await _zyklus(hass, uhr)
    assert entry.runtime_data.global_stand.ueberschuss == 3000
    assert entry.runtime_data.global_stand.bezug == 0


def test_tagesmax_heute_waehlt_den_heutigen_eintrag():
    heute = dt_util.now().date()
    gestern = (dt_util.now() - timedelta(days=1)).isoformat()
    vorhersage = [{"datetime": gestern, "temperature": 3.0},
                  {"datetime": dt_util.now().isoformat(), "temperature": 7.5}]
    assert tagesmax_heute(vorhersage, heute) == 7.5
    assert tagesmax_heute([{"temperature": -99}], heute) is None     # unplausibel
    assert tagesmax_heute([], heute) is None


async def test_tagesmax_aus_der_wettervorhersage(hass, uhr):
    hass.states.async_set(WETTER, "sunny")

    async def vorhersage(call):
        return {WETTER: {"forecast": [{"datetime": dt_util.now().isoformat(),
                                       "temperature": 24.5}]}}

    hass.services.async_register("weather", "get_forecasts", vorhersage,
                                 supports_response=SupportsResponse.ONLY)
    entry = await _einrichten(hass, GOE)
    brain = entry.runtime_data
    await brain.wetter._abfragen()
    await _zyklus(hass, uhr)
    assert brain.global_stand.tagesmax == 24.5               # nicht der Helfer (5)
    assert _wert(hass, "sensor.brain_tagesmax") == 24.5


async def test_tagesmax_ohne_vorhersage_rueckfall(hass, uhr):
    entry = await _einrichten(hass, GOE)                    # kein Wetter-Entity
    await entry.runtime_data.wetter._abfragen()
    await _zyklus(hass, uhr)
    assert entry.runtime_data.global_stand.tagesmax == 5


async def test_globale_regler_und_speicherentladung_aus_helfern(hass, uhr, monkeypatch):
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, "input_number.byd_speicherentladung_ev",
                        "2500")
    entry = await _einrichten(hass, GOE)
    brain = entry.runtime_data
    assert brain.haupt_regler("ev_headroom") == 11000
    assert brain.haupt_regler("greedy_verdraengung") is True
    assert hass.states.get("switch.brain_greedy_verdraengung").state == "on"
    assert _wert(hass, "number.brain_wallbox_speicher_offset") == 2500
    # Helfer später geändert: zählt nicht mehr (nur Startwert)
    hass.states.async_set("input_number.brain_ev_headroom", "5000")
    await _zyklus(hass, uhr)
    assert brain.haupt_regler("ev_headroom") == 11000


async def test_hausverbrauch_selbst_gerechnet(hass, uhr, monkeypatch):
    """Haus = PV aller Anlagen + Netzbezug − Einspeisung + Akku-Leistung.
    Der alte Template-Sensor (haus_eigenbedarf) zählt nicht."""
    for eid, wert in ((AKKU, "-2000"), (EINSPEISUNG, "1000"), (NETZ, "0"),
                      ("sensor.sw_sum_of_all_pv_inputs", "3500"),
                      ("sensor.au_cp_solarmodul_power", "400"),
                      ("sensor.au_gt_steckdose_power", "100"),
                      ("sensor.haus_eigenbedarf", "9999"),
                      (GOE["leistung"], "300")):
        monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, eid, wert)
    entry = await _einrichten(hass, GOE)
    brain = entry.runtime_data
    await _zyklus(hass, uhr)
    assert brain.pv_leistung == 4000
    assert brain.hausverbrauch == 1000                      # 4000 + 0 − 1000 − 2000
    assert brain.grundverbrauch == 700                      # minus Wallbox
    assert _wert(hass, "sensor.brain_hausverbrauch") == 1000
    # Akku-Leistung fällt weg -> Rückfall auf den alten Sensor
    hass.states.async_remove(AKKU)
    uhr.t += 120
    await _zyklus(hass, uhr)
    assert brain.hausverbrauch == 9999
