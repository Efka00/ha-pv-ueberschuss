"""Hausakku gegen echtes Home Assistant: Nachladung per Modbus wie die alte
Automation, Watchdog, Doppelbetrieb, Vollladung, Entladesperre, Menü.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.pv_ueberschuss.const import DOMAIN, QUELLEN_STANDARD, REGLER_STANDARD
from custom_components.pv_ueberschuss.lasttypen import LASTTYPEN, verschachteln

import test_wallbox_ha
from test_flow import _haupt, _menue
from test_wallbox_ha import GOE, STATUS, SOC as EV_SOC, uhr  # noqa: F401

HAUPT = {**QUELLEN_STANDARD, **REGLER_STANDARD}
AKKU_SOC = QUELLEN_STANDARD["soc"]
MODUS = "sensor.kostal_batteriemodus"
SPERRE = "number.plenticore_battery_min_home_consumption"
ZAEHLER = "sensor.plenticore_battery_charge_from_grid_day"
TYP = LASTTYPEN["hausakku"]
AKKU = {"kennung": "hausakku", "typ": "hausakku", "hub": "kostal_wr", "slave": 71,
        "register": 1034, "modus_sensor": MODUS, "modus_extern": "2",
        "nachtladung_beginn": "00:05:00", "nachtladung_ende": "05:00:00",
        "ladeende": "04:30:00", "min_soc_wr": "number.plenticore_battery_min_soc",
        "netzladung_zaehler": ZAEHLER, "akku_sperre": SPERRE,
        "akku_sperre_laden": 15000, "akku_sperre_normal": 50}


@pytest.fixture
async def berlin(hass, freezer):
    await hass.config.async_set_time_zone("Europe/Berlin")
    return freezer


async def _einrichten(hass, *, mit_wallbox=False, alt=None):
    for eid, wert in test_wallbox_ha.ZUSTAENDE.items():
        hass.states.async_set(eid, wert)
    for eid, wert in {AKKU_SOC: "30", MODUS: "2", "number.plenticore_battery_min_soc": "10",
                      ZAEHLER: "0", SPERRE: "50",
                      "input_number.speicher_ladeleistung": "2500",
                      "input_number.speicher_netzladung_max_soc": "90",
                      "input_number.speicher_hysterese": "5",
                      "input_boolean.speicher_netzladung_aktiv": "on", **(alt or {})}.items():
        hass.states.async_set(eid, wert)
    subs = [{"data": AKKU, "subentry_type": "last", "title": "Hausakku", "unique_id": "hausakku"}]
    if mit_wallbox:
        goe = {k: v for k, v in GOE.items() if not k.startswith("akku_sperre")}
        subs.append({"data": goe, "subentry_type": "last", "title": "Wallbox",
                     "unique_id": "wallbox"})
    entry = MockConfigEntry(domain=DOMAIN, data=HAUPT, title="PV-Brain", subentries_data=subs)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    geschrieben: list[list[int]] = []

    async def modbus(call):
        assert (call.data["hub"], call.data["slave"], call.data["address"]) == (
            "kostal_wr", 71, 1034)
        geschrieben.append(list(call.data["value"]))

    async def setzen(call):
        eid = call.data["entity_id"]
        if call.service == "select_option":
            wert = call.data["option"]
        elif call.service == "set_value":
            wert = str(int(call.data["value"]))
        else:
            wert = "on" if call.service == "turn_on" else "off"
        hass.states.async_set(eid, wert, context=call.context)

    hass.services.async_register("modbus", "write_register", modbus)
    for domain, dienste in (("select", ("select_option",)), ("number", ("set_value",)),
                            ("switch", ("turn_on", "turn_off"))):
        for dienst in dienste:
            hass.services.async_register(domain, dienst, setzen)
    entry.runtime_data.aktiv = True
    # Letzte Vollladung heute: sonst wäre im Dezember sofort eine fällig
    entry.runtime_data.hausakku._daten.setdefault(
        "letzte_voll", dt_util.now().date().isoformat())
    return entry, geschrieben


async def _takt(entry):
    await entry.runtime_data.hausakku._takt()


async def test_laedt_wie_die_alte_automation(hass, berlin):
    """Ohne gelerntes Profil: Ziel = Max-SOC 90 %, Band 85–90 %. Start so
    spät, dass 04:30 fertig: 30 -> 90 % = 7,7 kWh / 2,5 kW = 3,1 h -> 01:26."""
    berlin.move_to("2026-12-16T01:00:00+01:00")
    entry, geschrieben = await _einrichten(hass)
    akku = entry.runtime_data.hausakku
    await _takt(entry)
    assert geschrieben == []                                       # wartet auf Startzeit
    assert "Wartet auf Startzeit" in hass.states.get("sensor.brain_hausakku_ladestatus").state
    berlin.move_to("2026-12-16T01:30:00+01:00")
    await _takt(entry)
    assert geschrieben == [[16384, 50460]]                         # -2500 W, CDAB
    assert akku.laedt
    assert hass.states.get("binary_sensor.brain_hausakku_laedt").state == "on"
    berlin.move_to("2026-12-16T01:31:00+01:00")
    await _takt(entry)
    assert geschrieben[-1] == [16384, 50460]                        # alle 60 s neu
    hass.states.async_set(AKKU_SOC, "91")
    berlin.move_to("2026-12-16T03:00:00+01:00")
    await _takt(entry)
    assert geschrieben[-1] == [0, 0]                                # einmal Stopp
    assert not akku.laedt
    anzahl = len(geschrieben)
    berlin.move_to("2026-12-16T03:01:00+01:00")
    await _takt(entry)
    assert len(geschrieben) == anzahl                               # danach nichts mehr
    assert akku.nacht["start_soc"] == 30 and akku.nacht["ziel_soc"] == 90


async def test_stopp_zum_fensterende(hass, berlin):
    berlin.move_to("2026-12-16T04:59:00+01:00")
    entry, geschrieben = await _einrichten(hass)
    await _takt(entry)
    assert geschrieben == [[16384, 50460]]
    berlin.move_to("2026-12-16T05:00:00+01:00")
    await _takt(entry)
    assert geschrieben[-1] == [0, 0]
    # Bericht 15 min nach Fensterende aus dem Kostal-Tageszähler
    hass.states.async_set(ZAEHLER, "3.4")
    berlin.move_to("2026-12-16T05:16:00+01:00")
    await _takt(entry)
    await hass.async_block_till_done()
    assert float(hass.states.get("sensor.brain_hausakku_nacht_kwh").state) == 3.4


async def test_ausserhalb_fenster_nichts(hass, berlin):
    berlin.move_to("2026-12-16T12:00:00+01:00")
    entry, geschrieben = await _einrichten(hass)
    await _takt(entry)
    assert geschrieben == []
    assert hass.states.get("sensor.brain_hausakku_ladestatus").state == "Außerhalb Fenster"


async def test_alte_automation_aktiv_kein_doppelbetrieb(hass, berlin):
    berlin.move_to("2026-12-16T03:00:00+01:00")
    entry, geschrieben = await _einrichten(
        hass, alt={"automation.speicher_netzladung_00_05_uhr": "on"})
    await _takt(entry)
    assert geschrieben == []
    assert hass.states.get("sensor.brain_hausakku_ladestatus").state == "Alte Automation aktiv"


async def test_ohne_externen_modus_kein_laden_und_meldung(hass, berlin):
    berlin.move_to("2026-12-16T03:00:00+01:00")
    entry, geschrieben = await _einrichten(hass, alt={MODUS: "0"})
    await _takt(entry)
    assert geschrieben == []
    assert ir.async_get(hass).async_get_issue(DOMAIN, "hausakku_modus_hausakku") is None
    berlin.move_to("2026-12-16T03:11:00+01:00")
    await _takt(entry)
    assert ir.async_get(hass).async_get_issue(DOMAIN, "hausakku_modus_hausakku")
    hass.states.async_set(MODUS, "2")
    await _takt(entry)
    assert ir.async_get(hass).async_get_issue(DOMAIN, "hausakku_modus_hausakku") is None


async def test_brain_aus_laedt_nicht(hass, berlin):
    berlin.move_to("2026-12-16T03:00:00+01:00")
    entry, geschrieben = await _einrichten(hass)
    entry.runtime_data.aktiv = False
    await _takt(entry)
    assert geschrieben == []


async def test_vollladung_faellig_laedt_auf_100(hass, berlin):
    # 92 -> 100 %: 1,0 kWh / 2,5 kW = 0,4 h -> Start 04:05
    berlin.move_to("2026-12-16T04:10:00+01:00")
    entry, geschrieben = await _einrichten(hass, alt={AKKU_SOC: "92"})
    akku = entry.runtime_data.hausakku
    akku._daten["letzte_voll"] = (dt_util.now().date() - timedelta(days=20)).isoformat()
    await _takt(entry)
    assert akku.faellig and (akku.unten, akku.oben) == (100, 100)
    assert geschrieben == [[16384, 50460]]                         # über Max-SOC hinaus
    assert hass.states.get("binary_sensor.brain_hausakku_vollladung_faellig").state == "on"
    hass.states.async_set(AKKU_SOC, "100")
    berlin.move_to("2026-12-16T04:40:00+01:00")
    await _takt(entry)
    assert geschrieben[-1] == [0, 0]
    assert akku.letzte_voll == dt_util.now().date()                 # Zähler neu
    assert not akku.faellig


async def test_regler_startwerte_aus_helfern(hass, berlin):
    berlin.move_to("2026-12-16T12:00:00+01:00")
    await _einrichten(hass, alt={"input_number.speicher_ladeleistung": "3000",
                                 "input_number.speicher_netzladung_max_soc": "85"})
    assert float(hass.states.get("number.brain_hausakku_ladeleistung").state) == 3000
    assert float(hass.states.get("number.brain_hausakku_max_soc").state) == 85
    assert hass.states.get("switch.brain_hausakku_netzladung").state == "on"
    assert float(hass.states.get("number.brain_hausakku_vollladung_tage").state) == 14
    # Kein Platz in der Rangliste, keine Entscheidung
    assert hass.states.get("number.brain_hausakku_prioritaet") is None
    assert hass.states.get("sensor.brain_hausakku") is None


async def test_entladesperre_ueber_den_hausakku(hass, berlin, uhr):  # noqa: F811
    """Netz-Pflichtladen des Autos: Die Wallbox entscheidet, der Hausakku
    schreibt die Sperre (die Wallbox hat das Feld nicht mehr)."""
    berlin.move_to("2026-12-16T12:00:00+01:00")
    entry, _ = await _einrichten(hass, mit_wallbox=True)
    hass.states.async_set(EV_SOC, "15")
    uhr.t += 30
    hass.states.async_set(QUELLEN_STANDARD["ueberschuss"], "3000", force_update=True)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.brain_wallbox_lademerker").state == "MinSOC"
    assert hass.states.get(SPERRE).state == "15000"


async def test_menue_hausakku_einrichten_und_bearbeiten(hass):
    entry = await _haupt(hass)
    r = await _menue(hass, entry, "hausakku")
    assert r["type"] == FlowResultType.FORM and r["step_id"] == "last_einstellungen"
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], verschachteln(TYP, {k: v for k, v in AKKU.items()
                                          if k not in ("kennung", "typ")}))
    await hass.async_block_till_done()
    subs = [s for s in entry.subentries.values() if s.data.get("typ") == "hausakku"]
    assert len(subs) == 1 and subs[0].data["kennung"] == "hausakku"
    # Zweites Mal: bearbeiten statt neu
    r = await _menue(hass, entry, "hausakku")
    assert r["step_id"] == "last_daten"
    # "Last hinzufügen" bietet den Typ Hausakku nicht an
    r = await _menue(hass, entry, "last_neu")
    optionen = r["data_schema"].schema["typ"].config["options"]
    assert "hausakku" not in optionen


def _profil(entry, kwh_je_stunde: float):
    from custom_components.pv_ueberschuss import prognose as pg
    p = pg.Profil()
    for art in pg.TAGARTEN:
        p.werte[art] = [kwh_je_stunde] * 24
    entry.runtime_data.bilanz._profil_merken(p)


async def test_ladestart_tagsueber_aus_der_prognose(hass, berlin):
    """Akku 80 % um 18 Uhr – über der Bandgrenze, früher "unbekannt". Mit
    0,5 kWh/h bis 00:05 (6,08 h = 3,04 kWh): 80 % -> 56,3 %. Ziel 90 %
    (Profil gelernt, keine PV -> Max-SOC): 33,7 % = 4,3 kWh / 2,5 kW =
    1,73 h vor 04:30 -> 02:46."""
    berlin.move_to("2026-12-16T18:00:00+01:00")
    entry, geschrieben = await _einrichten(hass, alt={AKKU_SOC: "80"})
    _profil(entry, 0.5)
    akku = entry.runtime_data.hausakku
    await _takt(entry)
    assert akku.soc_prognose == pytest.approx(56.3, abs=0.1)
    assert dt_util.as_local(akku.start).strftime("%H:%M") == "02:46"
    assert float(hass.states.get("sensor.brain_hausakku_soc_prognose").state) == pytest.approx(
        56.3, abs=0.1)
    assert hass.states.get("sensor.brain_hausakku_ladestart").state not in ("unknown", None)
    assert geschrieben == []


async def test_kein_laden_noetig(hass, berlin):
    berlin.move_to("2026-12-16T22:00:00+01:00")
    entry, _ = await _einrichten(hass, alt={AKKU_SOC: "99"})
    _profil(entry, 0.05)
    akku = entry.runtime_data.hausakku
    await _takt(entry)
    assert akku.start is None
    assert hass.states.get("sensor.brain_hausakku_ladestatus").state.startswith(
        "Kein Laden nötig (Prognose 98 %")


async def test_ladestart_bleibt_beim_laden_stehen(hass, berlin):
    """Läuft das Laden, steht die echte Startzeit im Sensor – sie wandert
    nicht mit dem steigenden SOC (Nacht 15./16.12.2026)."""
    # 10 -> 90 % = 10,2 kWh / 2,5 kW = 4,1 h -> Startzeit 00:24
    berlin.move_to("2026-12-16T00:30:00+01:00")
    entry, geschrieben = await _einrichten(hass, alt={AKKU_SOC: "10"})
    akku = entry.runtime_data.hausakku
    await _takt(entry)
    assert geschrieben == [[16384, 50460]]
    start = akku.start
    assert dt_util.as_local(start).strftime("%H:%M") == "00:30"           # echter Start
    hass.states.async_set(AKKU_SOC, "60")
    berlin.move_to("2026-12-16T02:00:00+01:00")
    await _takt(entry)
    assert akku.start == start
    hass.states.async_set(AKKU_SOC, "91")
    berlin.move_to("2026-12-16T03:00:00+01:00")
    await _takt(entry)
    assert not akku.laedt and akku.start == start                # bis Fensterende
    berlin.move_to("2026-12-16T05:01:00+01:00")
    await _takt(entry)
    assert akku.start != start                                   # nächste Nacht
