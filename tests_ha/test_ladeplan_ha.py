"""Ladeplan der Wallbox gegen echtes Home Assistant: Kalender, Prognose,
Nachtfenster, Vorränge, Mitternachts-Rollover. Die Rechenregeln selbst
testet tests/test_ladeplan.py.

Lokal:  pip install pytest-homeassistant-custom-component && pytest
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from homeassistant.core import SupportsResponse
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

import test_wallbox_ha
from test_wallbox_ha import FRC, GOE, SOC, STATUS, _aktiv, _einrichten, _zyklus, uhr  # noqa: F401

KALENDER = "calendar.schichtplan"
# Open-Meteo Solar Forecast (Standard seit 1.0.0): je Anlage ein Tages-Sensor
HEUTE, MORGEN = "sensor.pv_dach_energy_production_today", "sensor.pv_dach_energy_production_tomorrow"
NEBEN = {HEUTE: ("sensor.pv_carport_energy_production_today",
                 "sensor.pv_spielhaus_energy_production_today"),
         MORGEN: ("sensor.pv_carport_energy_production_tomorrow",
                  "sensor.pv_spielhaus_energy_production_tomorrow")}
MIT_PLAN = {**GOE, "kalender": KALENDER}
# Montag 07.12.2026
MO = date(2026, 12, 7)


def _form(tag, stunden=range(9, 17)):
    """wh_period wie Open-Meteo: gleichmäßig über die Stunden verteilt."""
    return {"wh_period": {f"{tag.isoformat()}T{h:02d}:00:00+01:00": 1000 for h in stunden}}


def _prognose(hass, eid, kwh, stunden=range(9, 17)):
    """Dach mit ``kwh``, Carport und Spielhaus ohne Ertrag (alle Anlagen
    müssen da sein, sonst gibt es keine Prognose)."""
    tag = dt_util.now().date() + timedelta(days=1 if eid == MORGEN else 0)
    hass.states.async_set(eid, str(kwh), _form(tag, stunden))
    for neben in NEBEN[eid]:
        hass.states.async_set(neben, "0", _form(tag, ()))


@pytest.fixture
async def berlin(hass, freezer):
    await hass.config.async_set_time_zone("Europe/Berlin")
    return freezer


def _kalender(hass, termine: dict[date, list[str]]):
    async def get_events(call):
        tag = call.data["start_date_time"].date()
        return {KALENDER: {"events": [{"summary": t} for t in termine.get(tag, [])]}}
    hass.services.async_register("calendar", "get_events", get_events,
                                 supports_response=SupportsResponse.ONLY)


def _planer(entry):
    return entry.runtime_data.aktoren["wallbox"].planer


def _regler(entry, schluessel, wert):
    brain = entry.runtime_data
    brain.regler_setzen(brain.last_von("wallbox"), schluessel, wert)


async def test_nachtziel_im_fenster_tageswerte_bleiben(hass, uhr, berlin):
    berlin.move_to("2026-12-07T00:30:00+01:00")
    _kalender(hass, {MO: ["S"]})
    _prognose(hass, HEUTE, 4)                    # wenig Sonne vor 13 Uhr -> 55 %
    entry = await _einrichten(hass, MIT_PLAN)
    await _planer(entry).async_planen()
    hass.states.async_set(SOC, "40")
    _aktiv(entry)
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox_schicht_heute").state == "spaet"
    assert hass.states.get("sensor.brain_wallbox_nachtziel").state == "55"
    assert hass.states.get("sensor.brain_wallbox_lademerker").state == "MinSOC"
    assert hass.states.get(FRC).state == "Charge"
    assert float(hass.states.get("number.brain_wallbox_minsoc_ev").state) == 20  # unberührt
    assert float(hass.states.get("sensor.brain_wallbox_minsoc_ev_wirksam").state) == 55

    # 05:00: Fenster zu -> Tages-MinSOC 20 gilt, Netzladen endet
    hass.states.async_set(STATUS, "Charging")
    berlin.move_to("2026-12-07T05:00:30+01:00")
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox_lademerker").state == "AutoAus"
    assert hass.states.get(FRC).state == "Don't charge"


async def test_ohne_kalender_nur_tageswerte(hass, uhr, berlin):
    berlin.move_to("2026-12-07T00:30:00+01:00")
    entry = await _einrichten(hass, GOE)
    await _planer(entry).async_planen()
    hass.states.async_set(SOC, "40")
    _aktiv(entry)
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox_nachtziel").state == "unknown"
    # 40 > Tages-MinSOC 20: kein Netz-Pflichtladen (PV-Laden wäre möglich)
    assert hass.states.get("sensor.brain_wallbox_lademerker").state != "MinSOC"


async def test_octopus_nacht_laedt_voll(hass, uhr, berlin):
    berlin.move_to("2026-12-07T01:00:00+01:00")
    _kalender(hass, {})
    entry = await _einrichten(hass, MIT_PLAN)
    await _planer(entry).async_planen()
    hass.states.async_set(SOC, "80")                             # über jedem Plan
    _regler(entry, "nacht_voll", True)
    _aktiv(entry)
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox_lademerker").state == "MinSOC"
    assert hass.states.get(FRC).state == "Charge"
    # Tagsüber wirkt Octopus nicht
    hass.states.async_set(STATUS, "Charging")
    berlin.move_to("2026-12-07T06:00:00+01:00")
    await _zyklus(hass, uhr)
    assert hass.states.get(FRC).state == "Don't charge"
    # Der Zyklus schaltet Octopus nicht ab; das macht die Ablaufzeit im
    # 20-s-Takt der Wallbox (test_octopus_gilt_nur_eine_nacht).
    assert hass.states.get("switch.brain_wallbox_nacht_voll").state == "on"


async def test_gate_und_spaetschicht_an_sonnigem_spaettag(hass, uhr, berlin):
    berlin.move_to("2026-12-07T12:00:00+01:00")
    _kalender(hass, {MO: ["SRB 13-22", "S"]})
    _prognose(hass, HEUTE, 50)                   # 25 kWh nachmittags >= 20
    entry = await _einrichten(hass, MIT_PLAN)
    await _planer(entry).async_planen()
    await _zyklus(hass, uhr)
    # Master aus: eingestellter Wert, keine Spätschicht
    assert float(hass.states.get("sensor.brain_wallbox_minsoc_wirksam").state) == 70
    assert hass.states.get("binary_sensor.brain_wallbox_spaetschicht").state == "off"
    _regler(entry, "gate_dynamik", True)
    _regler(entry, "speicher_support", True)
    await _zyklus(hass, uhr)
    assert float(hass.states.get("sensor.brain_wallbox_minsoc_wirksam").state) == 25
    assert hass.states.get("binary_sensor.brain_wallbox_spaetschicht").state == "on"
    assert float(hass.states.get("number.brain_wallbox_minsoc").state) == 70   # unberührt
    assert hass.states.get("sensor.brain_wallbox_schicht_heute").state == "srb"


async def test_frei_kein_gate_trotz_sonne(hass, uhr, berlin):
    berlin.move_to("2026-12-07T12:00:00+01:00")
    _kalender(hass, {})
    _prognose(hass, HEUTE, 80)
    entry = await _einrichten(hass, MIT_PLAN)
    await _planer(entry).async_planen()
    _regler(entry, "gate_dynamik", True)
    await _zyklus(hass, uhr)
    assert float(hass.states.get("sensor.brain_wallbox_minsoc_wirksam").state) == 70


async def test_mitternachts_rollover(hass, uhr, berlin):
    """Fallstrick Speicher-Nachladung 19.08.2026: Um 00:00 meint der
    morgen-Sensor den ÜBERnächsten Tag. Die Grundlage von heute bleibt."""
    berlin.move_to("2026-12-06T23:50:00+01:00")   # Sonntag
    _kalender(hass, {MO: ["S"]})
    _prognose(hass, MORGEN, 4)                    # Montag trüb -> 55 %
    entry = await _einrichten(hass, MIT_PLAN)
    await _planer(entry).async_planen()
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox_schicht_morgen").state == "spaet"
    assert hass.states.get("sensor.brain_wallbox_nachtziel").state == "55"   # Vorschau

    berlin.move_to("2026-12-07T00:10:00+01:00")
    _prognose(hass, MORGEN, 60)                   # jetzt Dienstag, sonnig
    _prognose(hass, HEUTE, 60)                    # nachgezogene Montagsprognose
    await _planer(entry).async_planen()
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox_schicht_heute").state == "spaet"
    assert hass.states.get("sensor.brain_wallbox_nachtziel").state == "55"   # steht


async def test_regler_wirkt_sofort(hass, uhr, berlin):
    berlin.move_to("2026-12-07T00:30:00+01:00")
    _kalender(hass, {MO: ["F"]})
    entry = await _einrichten(hass, MIT_PLAN)
    await _planer(entry).async_planen()
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox_nachtziel").state == "50"
    _regler(entry, "plan_frueh", 60)
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox_nachtziel").state == "60"
    _regler(entry, "wintermodus", True)
    _regler(entry, "winter_boden", 70)
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox_nachtziel").state == "70"


async def test_kalender_gestoert_behaelt_schicht(hass, uhr, berlin):
    berlin.move_to("2026-12-07T12:00:00+01:00")
    _kalender(hass, {MO: ["S"]})
    entry = await _einrichten(hass, MIT_PLAN)
    await _planer(entry).async_planen()

    async def kaputt(call):
        raise RuntimeError("Kalender weg")
    hass.services.async_register("calendar", "get_events", kaputt,
                                 supports_response=SupportsResponse.ONLY)
    await _planer(entry).async_planen()
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox_schicht_heute").state == "spaet"


async def test_startwerte_aus_alten_helfern(hass, uhr, berlin, monkeypatch):
    berlin.move_to("2026-12-07T12:00:00+01:00")
    for eid, wert in (("input_boolean.ev1_wintermodus_aktiv", "on"),
                      ("input_number.ev1_minsoc_winter", "70"),
                      ("input_boolean.ev1_minsoc_byd_dynamik_aktiv", "on"),
                      ("input_boolean.octopus_ev_laden", "off"),
                      ("input_boolean.ev1_vollladen", "on")):
        monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, eid, wert)
    entry = await _einrichten(hass, {**MIT_PLAN, "vollladen": "input_boolean.ev1_vollladen"})
    assert hass.states.get("switch.brain_wallbox_wintermodus").state == "on"
    assert float(hass.states.get("number.brain_wallbox_winter_boden").state) == 70
    assert hass.states.get("switch.brain_wallbox_gate_dynamik").state == "on"
    assert hass.states.get("switch.brain_wallbox_nacht_voll").state == "off"
    assert hass.states.get("switch.brain_wallbox_vollladen").state == "on"
    assert float(hass.states.get("number.brain_wallbox_minsoc_ev").state) == 20
    assert entry.runtime_data is not None


async def test_kalender_beim_start_nicht_bereit_wird_nachgelesen(hass, uhr, berlin):
    """05.12.2026: Beim HA-Start war der Kalender einmal noch nicht lesbar.
    Der Planer versucht es nach 60 s erneut, nicht erst im 10-Minuten-Takt."""
    berlin.move_to("2026-12-07T12:00:00+01:00")

    async def kaputt(call):
        raise RuntimeError("Kalender noch nicht geladen")
    hass.services.async_register("calendar", "get_events", kaputt,
                                 supports_response=SupportsResponse.ONLY)
    entry = await _einrichten(hass, MIT_PLAN)
    berlin.tick(21)                                                # Startlauf (20 s), gestört
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox_schicht_heute").state == "frei"

    _kalender(hass, {MO: ["S"]})                                   # jetzt bereit
    berlin.tick(61)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox_schicht_heute").state == "spaet"


async def test_kalender_warnung_erst_nach_letztem_versuch(hass, uhr, berlin, caplog):
    """Beim HA-Start ist "Kalender nicht lesbar" normal – gewarnt wird erst,
    wenn auch alle Nachlese-Versuche scheitern, und nur einmal."""
    berlin.move_to("2026-12-07T12:00:00+01:00")

    async def kaputt(call):
        raise RuntimeError("Kalender noch nicht geladen")
    hass.services.async_register("calendar", "get_events", kaputt,
                                 supports_response=SupportsResponse.ONLY)
    await _einrichten(hass, MIT_PLAN)

    def warnungen():
        return [r for r in caplog.records
                if r.levelname == "WARNING" and "nicht lesbar" in r.getMessage()]

    berlin.tick(21)                                                # Startlauf
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    for _ in range(4):                                             # Versuche 1-4
        berlin.tick(61)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert warnungen() == []
    berlin.tick(61)                                                # Versuch 5 = letzter
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(warnungen()) == 1
    berlin.tick(601)                                               # Takt: nicht nochmal
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(warnungen()) == 1

    _kalender(hass, {MO: ["S"]})                                   # wieder da
    berlin.tick(601)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox_schicht_heute").state == "spaet"
    assert any("wieder lesbar" in r.getMessage() for r in caplog.records)


# ---- Ablaufzeiten (0.13.0) ----------------------------------------------------------

async def test_octopus_gilt_nur_eine_nacht(hass, uhr, berlin):
    berlin.move_to("2026-12-07T22:00:00+01:00")
    _kalender(hass, {})
    entry = await _einrichten(hass, MIT_PLAN)
    _aktiv(entry)
    _regler(entry, "nacht_voll", True)
    aktor = entry.runtime_data.aktoren["wallbox"]
    await aktor._takt(None)                                        # merkt 22:00
    berlin.move_to("2026-12-08T04:59:00+01:00")
    await aktor._takt(None)
    assert hass.states.get("switch.brain_wallbox_nacht_voll").state == "on"
    berlin.move_to("2026-12-08T05:00:30+01:00")
    await aktor._takt(None)
    await hass.async_block_till_done()
    assert hass.states.get("switch.brain_wallbox_nacht_voll").state == "off"


async def test_alte_plandaten_vorsichtig_und_gemeldet(hass, uhr, berlin):
    """Kalender länger als 24 h nicht lesbar: Nachtziel mindestens SRB max,
    kein Speicher-Support, Reparatur-Meldung."""
    from homeassistant.helpers import issue_registry as ir

    from custom_components.pv_ueberschuss.const import DOMAIN

    berlin.move_to("2026-12-07T12:00:00+01:00")
    _kalender(hass, {MO: ["F"]})
    entry = await _einrichten(hass, MIT_PLAN)
    planer = _planer(entry)
    await planer.async_planen()
    assert planer.nachtziel_heute() == 50                          # plan_frueh

    async def kaputt(call):
        raise RuntimeError("Kalender weg")
    hass.services.async_register("calendar", "get_events", kaputt,
                                 supports_response=SupportsResponse.ONLY)
    berlin.move_to("2026-12-08T13:00:00+01:00")                    # 25 h später
    await planer.async_planen()
    assert planer.veraltet
    assert planer.nachtziel(planer.heute()) >= 70                  # plan_srb_max
    assert not planer.spaetschicht()
    assert ir.async_get(hass).async_get_issue(DOMAIN, "plan_veraltet_wallbox")

    _kalender(hass, {MO: ["F"]})                                   # wieder lesbar
    await planer.async_planen()
    assert not planer.veraltet
    assert ir.async_get(hass).async_get_issue(DOMAIN, "plan_veraltet_wallbox") is None
