"""Tagesbilanz gegen echtes Home Assistant: lernen, kalibrieren, Startwerte,
Sensoren. Die Rechnung selbst testet tests/test_prognose.py.

Lokal:  pip install pytest-homeassistant-custom-component && pytest
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from custom_components.pv_ueberschuss import prognose as pg
from custom_components.pv_ueberschuss.const import QUELLEN_STANDARD

import test_wallbox_ha
from test_wallbox_ha import GOE, _einrichten, uhr  # noqa: F401

VERBRAUCH, PV_IST = "sensor.hausleistung_basis", "sensor.sw_sum_of_all_pv_inputs"
SOLCAST = "sensor.solcast_pv_forecast_prognose_heute"


@pytest.fixture
async def berlin(hass, freezer):
    await hass.config.async_set_time_zone("Europe/Berlin")
    return freezer


def _zeit(hass, text: str) -> datetime:
    from homeassistant.util import dt as dt_util
    return dt_util.as_local(dt_util.parse_datetime(text))


def _schritte(bilanz, beginn: datetime, minuten: int, mono0: float = 1000.0):
    """``minuten`` Messschritte im Minutentakt ab ``beginn``."""
    for i in range(minuten + 1):
        bilanz.messen(beginn + timedelta(minutes=i), mono0 + 60 * i)


async def test_stunde_wird_gelernt(hass, uhr, berlin, monkeypatch):
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, VERBRAUCH, "1200")
    entry = await _einrichten(hass, GOE)
    bilanz = entry.runtime_data.bilanz
    _schritte(bilanz, _zeit(hass, "2026-12-09T18:00:00+01:00"), 61)   # Mi 18–19 Uhr
    assert bilanz.profil.werte[pg.WERKTAG][18] == pytest.approx(1.2, abs=0.01)
    assert bilanz.profil.gelernt == 1


async def test_luecke_wird_nicht_gelernt(hass, uhr, berlin, monkeypatch):
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, VERBRAUCH, "1200")
    entry = await _einrichten(hass, GOE)
    bilanz = entry.runtime_data.bilanz
    beginn = _zeit(hass, "2026-12-09T18:00:00+01:00")
    _schritte(bilanz, beginn, 30)                                      # halbe Stunde
    bilanz.messen(beginn + timedelta(minutes=61), 1000.0 + 60 * 61)    # Sprung: Lücke
    assert bilanz.profil.gelernt == 0


async def test_kalibrierung_gegen_morgenprognose(hass, uhr, berlin, monkeypatch):
    """Prognose um 05 Uhr zählt, nicht die nachgezogene vom Abend."""
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, PV_IST, "200")      # 4,8 kWh am Tag
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, SOLCAST, "2.0")
    entry = await _einrichten(hass, GOE)
    bilanz = entry.runtime_data.bilanz
    beginn = _zeit(hass, "2026-12-09T00:00:00+01:00")
    for i in range(24 * 60 + 2):
        jetzt = beginn + timedelta(minutes=i)
        if jetzt.hour == 12:
            hass.states.async_set(SOLCAST, "4.5")                     # nachgezogen
        bilanz.messen(jetzt, 1000.0 + 60 * i)
    assert bilanz.kalibriertage == [["2026-12-09", 2.0, pytest.approx(4.8, abs=0.01)]]


async def test_startwerte_aus_dem_verlauf(hass, uhr, berlin, monkeypatch):
    entry = await _einrichten(hass, GOE)
    bilanz = entry.runtime_data.bilanz
    stunden = [(_zeit(hass, f"2026-12-0{t}T{h:02d}:00:00+01:00"), 0.5 + h / 100)
               for t in (7, 8, 9) for h in range(24)]
    tage = {date(2026, 12, 7): 4.0, date(2026, 12, 8): 6.0, date(2026, 12, 9): 3.0}
    prognosen = {date(2026, 12, 7): 2.0, date(2026, 12, 8): 3.0, date(2026, 12, 9): 1.5}

    async def verlauf():
        return stunden, tage, prognosen
    monkeypatch.setattr(bilanz, "_verlauf_laden", verlauf)
    await bilanz._startwerte()
    await hass.async_block_till_done()
    assert bilanz.profil.gelernt == 24                     # Werktage, je Stunde
    assert bilanz.faktor == pytest.approx(2.0)
    assert hass.states.get("sensor.brain_pv_vertrauen").state == "2.0"
    assert hass.states.get("sensor.brain_pv_kalibriertage").state == "3"
    assert hass.states.get("sensor.brain_verbrauch_gelernt").state == "24"


async def test_startwerte_ohne_recorder_lernt_live(hass, uhr, berlin):
    entry = await _einrichten(hass, GOE)
    bilanz = entry.runtime_data.bilanz
    await bilanz._startwerte()                             # Recorder fehlt im Test
    assert bilanz.profil.gelernt == 0
    assert not bilanz._daten.get("startwerte")             # nächster Start versucht es wieder


async def test_spielraum_sensoren(hass, uhr, berlin, monkeypatch):
    berlin.move_to("2026-12-10T12:00:00+01:00")
    detail = [{"period_start": f"2026-12-10T{h}:00:00+01:00", "pv_estimate": k}
              for h, k in ((12, 4.0), (13, 4.0), (14, 2.0))]
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, QUELLEN_STANDARD["soc"], "50")
    entry = await _einrichten(hass, GOE)
    hass.states.async_set(SOLCAST, "10.0", {"detailedHourly": detail})
    hass.states.async_set("sensor.energy_production_today", "0")
    bilanz = entry.runtime_data.bilanz
    p = pg.Profil()
    for art in pg.TAGARTEN:
        p.werte[art] = [0.5] * 24
    bilanz._profil_merken(p)
    bilanz.messen(_zeit(hass, "2026-12-10T12:00:00+01:00"), 5000.0)
    await test_wallbox_ha._zyklus(hass, uhr)
    # 10 kWh PV − 1,5 kWh Verbrauch (12–15 Uhr) − 6,4 kWh Akku (50 % von 12,8)
    assert float(hass.states.get("sensor.brain_spielraum_heute").state) == pytest.approx(2.1)
    assert float(hass.states.get("sensor.brain_akku_fehlt").state) == pytest.approx(6.4)
    assert hass.states.get("sensor.brain_akku_voll_um").state.startswith("2026-12-10T12:49")


async def test_ohne_prognose_kein_spielraum(hass, uhr, berlin):
    entry = await _einrichten(hass, GOE)
    entry.runtime_data.bilanz.messen(_zeit(hass, "2026-12-10T12:00:00+01:00"), 5000.0)
    await test_wallbox_ha._zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_spielraum_heute").state == "unknown"
