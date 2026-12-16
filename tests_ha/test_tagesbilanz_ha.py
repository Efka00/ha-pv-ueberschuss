"""Tagesbilanz gegen echtes Home Assistant: lernen, kalibrieren, Startwerte,
Sensoren. Die Rechnung selbst testet tests/test_prognose.py.

Lokal:  pip install pytest-homeassistant-custom-component && pytest
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from custom_components.pv_ueberschuss import prognose as pg
from custom_components.pv_ueberschuss import pvlernen as pl
from custom_components.pv_ueberschuss.const import QUELLEN_STANDARD

import test_wallbox_ha
from test_wallbox_ha import GOE, _einrichten, uhr  # noqa: F401

VERBRAUCH, PV_IST = "sensor.hausleistung_basis", "sensor.sw_sum_of_all_pv_inputs"
CARPORT, SPIELHAUS = "sensor.au_cp_solarmodul_power", "sensor.au_gt_steckdose_power"
HAUS = "sensor.haus_eigenbedarf"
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
    """Grundverbrauch rechnet die Integration selbst: Haus 4200 W minus
    Wallbox 3000 W = 1200 W -> 1,2 kWh in der Stunde."""
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, HAUS, "4200")
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, GOE["leistung"], "3000")
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, VERBRAUCH, "999")   # alter Helfer: egal
    entry = await _einrichten(hass, GOE)
    await test_wallbox_ha._zyklus(hass, uhr)
    assert entry.runtime_data.grundverbrauch == 1200
    assert hass.states.get("sensor.brain_grundverbrauch").state == "1200"
    bilanz = entry.runtime_data.bilanz
    _schritte(bilanz, _zeit(hass, "2026-12-09T18:00:00+01:00"), 61)   # Mi 18–19 Uhr
    assert bilanz.profil.werte[pg.WERKTAG][18] == pytest.approx(1.2, abs=0.01)
    assert bilanz.profil.gelernt == 1


async def test_ohne_hausverbrauch_gilt_der_alte_sensor(hass, uhr, berlin, monkeypatch):
    monkeypatch.setitem(test_wallbox_ha.HAUPT, "hausverbrauch", "")
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, VERBRAUCH, "1200")
    entry = await _einrichten(hass, GOE)
    bilanz = entry.runtime_data.bilanz
    assert bilanz.grundverbrauch_w() == 1200
    _schritte(bilanz, _zeit(hass, "2026-12-09T18:00:00+01:00"), 61)
    assert bilanz.profil.werte[pg.WERKTAG][18] == pytest.approx(1.2, abs=0.01)


async def test_luecke_wird_nicht_gelernt(hass, uhr, berlin, monkeypatch):
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, HAUS, "1200")
    entry = await _einrichten(hass, GOE)
    await test_wallbox_ha._zyklus(hass, uhr)
    assert entry.runtime_data.grundverbrauch == 1200
    bilanz = entry.runtime_data.bilanz
    beginn = _zeit(hass, "2026-12-09T18:00:00+01:00")
    _schritte(bilanz, beginn, 30)                                      # halbe Stunde
    bilanz.messen(beginn + timedelta(minutes=61), 1000.0 + 60 * 61)    # Sprung: Lücke
    assert bilanz.profil.gelernt == 0


async def test_startwerte_ohne_recorder_lernt_live(hass, uhr, berlin):
    entry = await _einrichten(hass, GOE)
    bilanz = entry.runtime_data.bilanz
    await bilanz._startwerte()                             # Recorder fehlt im Test
    assert bilanz.profil.gelernt == 0
    assert not bilanz._daten.get("startwerte_v3")          # nächster Start versucht es wieder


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


# ---- Lernende PV-Korrektur (0.11.0) ------------------------------------------------

DETAIL = [{"period_start": f"2026-12-10T{h}:00:00+01:00", "pv_estimate": k}
          for h, k in ((12, 4.0), (13, 4.0), (14, 2.0))]


async def test_stunde_bringt_pv_ist_und_ausgabe_ins_archiv(hass, uhr, berlin, monkeypatch):
    """PV-Ist = Dach + Nebenanlagen (seit 0.15.0); nachts negative
    Werte (Eigenverbrauch des Wechselrichters) zählen als 0."""
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, PV_IST, "400")
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, CARPORT, "200")
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, SPIELHAUS, "-10")
    entry = await _einrichten(hass, GOE)
    await test_wallbox_ha._zyklus(hass, uhr)
    assert entry.runtime_data.pv_leistung == 600
    assert hass.states.get("sensor.brain_pv_leistung").state == "600"
    hass.states.async_set(SOLCAST, "10.0", {"detailedHourly": DETAIL})
    hass.states.async_set("sensor.energy_production_today", "0")
    bilanz = entry.runtime_data.bilanz
    _schritte(bilanz, _zeit(hass, "2026-12-10T11:00:00+01:00"), 61)
    a = bilanz.archiv
    assert a.ist["2026-12-10T11:00:00"] == pytest.approx(0.6, abs=0.01)
    # Ausgabe um 12 Uhr: Vorlauf 0/1/2 für 12/13/14 Uhr, roh eingefroren
    assert a.prognosen["2026-12-10T12:00:00"]["0"]["roh"] == pytest.approx(4.0)
    assert a.prognosen["2026-12-10T14:00:00"]["2"]["roh"] == pytest.approx(2.0)


async def test_pv_ist_fehlt_eine_anlage_keine_summe(hass, uhr, berlin, monkeypatch):
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, PV_IST, "400")
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, CARPORT, "200")    # Spielhaus fehlt
    entry = await _einrichten(hass, GOE)
    uhr.t += 120                                                       # nach der Karenz
    await test_wallbox_ha._zyklus(hass, uhr)
    assert entry.runtime_data.pv_leistung is None


async def test_lernstand_v4_verwirft_das_alte_archiv(hass, uhr, berlin, monkeypatch):
    """Archiv mit Dach-Ist (vor 0.15.0) wird einmal verworfen; danach nur
    Startwerte ab dem Umbau (PV_NEUSTART)."""
    from custom_components.pv_ueberschuss import tagesbilanz as tb
    monkeypatch.setattr(tb, "PV_NEUSTART", "2026-12-08")
    berlin.move_to("2026-12-10T12:00:00+01:00")
    entry = await _einrichten(hass, GOE)
    bilanz = entry.runtime_data.bilanz
    assert bilanz._daten["lernstand_v4"] is True
    assert "startwerte_v3" not in bilanz._daten               # Recorder neu laden
    pv_ist = [(_zeit(hass, f"2026-12-0{t}T10:00:00+01:00"), 0.3) for t in range(1, 10)]

    async def verlauf():
        return [], pv_ist, []
    monkeypatch.setattr(bilanz, "_verlauf_laden", verlauf)
    await bilanz._startwerte()
    assert sorted(bilanz.archiv.ist) == ["2026-12-08T10:00:00", "2026-12-09T10:00:00"]


async def test_startwerte_bauen_das_archiv(hass, uhr, berlin, monkeypatch):
    from custom_components.pv_ueberschuss import tagesbilanz as tb
    monkeypatch.setattr(tb, "PV_NEUSTART", "2026-11-01")     # alle Testtage gelten
    berlin.move_to("2026-12-10T12:00:00+01:00")
    entry = await _einrichten(hass, GOE)
    bilanz = entry.runtime_data.bilanz
    verbrauch = [(_zeit(hass, f"2026-12-0{t}T{h:02d}:00:00+01:00"), 0.5)
                 for t in (7, 8, 9) for h in range(24)]
    pv_ist, ausgaben = [], []
    for t in range(1, 10):
        tag = date(2026, 12, t)
        stunden = {h: 1.2 for h in range(9, 16)}          # Solcast: 4 × zu hoch
        ausgaben.append((_zeit(hass, f"2026-12-0{t}T05:00:00+01:00"), {tag: stunden}))
        ausgaben.append((_zeit(hass, f"2026-12-0{t}T08:00:00+01:00"), {tag: stunden}))
        pv_ist += [(_zeit(hass, f"2026-12-0{t}T{h:02d}:00:00+01:00"), 0.3) for h in range(9, 16)]

    async def verlauf():
        return verbrauch, pv_ist, ausgaben
    monkeypatch.setattr(bilanz, "_verlauf_laden", verlauf)
    await bilanz._startwerte()
    await hass.async_block_till_done()
    assert bilanz.profil.gelernt == 24
    # Vorlauf 4–7 h (05 -> 09–12 Uhr, 08 -> 12–15 Uhr): 63 Stunden, Faktor 0,3 / 1,2
    assert bilanz.faktoren[3] == pytest.approx(0.25)
    assert 1 not in bilanz.faktoren                        # nur 9 Stunden: zu wenig
    assert bilanz.pruefung.verfahren == pl.KALIBRIERT
    assert hass.states.get("sensor.brain_pv_verfahren").state == "kalibriert"
    assert hass.states.get("sensor.brain_pv_kalibriertage").state == "9"


async def test_korrektur_wirkt_auf_den_spielraum(hass, uhr, berlin, monkeypatch):
    berlin.move_to("2026-12-10T12:00:00+01:00")
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, QUELLEN_STANDARD["soc"], "50")
    entry = await _einrichten(hass, GOE)
    hass.states.async_set(SOLCAST, "10.0", {"detailedHourly": DETAIL})
    hass.states.async_set("sensor.energy_production_today", "0")
    bilanz = entry.runtime_data.bilanz
    p = pg.Profil()
    for art in pg.TAGARTEN:
        p.werte[art] = [0.5] * 24
    bilanz._profil_merken(p)
    bilanz.faktoren = {0: 0.5, 1: 0.5, 2: 0.5}            # gelernt: halb so viel
    bilanz.pruefung = pl.Pruefung(pl.KALIBRIERT, 0, None)
    bilanz._rechnen(_zeit(hass, "2026-12-10T12:00:00+01:00"))
    await test_wallbox_ha._zyklus(hass, uhr)
    # 5 kWh PV − 1,5 kWh Verbrauch − 6,4 kWh Akku
    assert float(hass.states.get("sensor.brain_pv_rest_heute").state) == pytest.approx(5.0)
    assert float(hass.states.get("sensor.brain_spielraum_heute").state) == pytest.approx(-2.9)
    assert float(hass.states.get("sensor.brain_pv_vertrauen").state) == 0.5


async def test_stunden_sensoren_ueber_die_registry(hass, uhr, berlin):
    """Die Stunden-Sensoren werden am selben Gerät gefunden, nicht am Namen."""
    from homeassistant.helpers import device_registry as dr, entity_registry as er
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = await _einrichten(hass, GOE)
    fremd = MockConfigEntry(domain="solcast_solar")
    fremd.add_to_hass(hass)
    geraet = dr.async_get(hass).async_get_or_create(
        config_entry_id=fremd.entry_id, identifiers={("solcast_solar", "x")})
    reg = er.async_get(hass)
    reg.async_get_or_create("sensor", "solcast_solar", "heute", device_id=geraet.id,
                            suggested_object_id="solcast_pv_forecast_prognose_heute",
                            translation_key="total_kwh_forecast_today")
    reg.async_get_or_create("sensor", "solcast_solar", "stunde", device_id=geraet.id,
                            suggested_object_id="irgendwas_anderes",
                            translation_key="forecast_this_hour")
    bilanz = entry.runtime_data.bilanz
    assert bilanz._geschwister(SOLCAST, "forecast_this_hour") == "sensor.irgendwas_anderes"
    assert bilanz._geschwister(SOLCAST, "gibt_es_nicht") is None
    assert bilanz._geschwister("sensor.unbekannt", "forecast_this_hour") is None
