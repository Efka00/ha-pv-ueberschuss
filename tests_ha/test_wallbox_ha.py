"""Wallbox gegen echtes Home Assistant: Übergang, Startwerte, Befehle an die
go-e, Ampere und Phasen. Die Zweig-Logik selbst testet tests/test_wallbox.py.

Lokal:  pip install pytest-homeassistant-custom-component && pytest
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.pv_ueberschuss import aktor as aktor_modul
from custom_components.pv_ueberschuss.const import DOMAIN, QUELLEN_STANDARD, REGLER_STANDARD

from test_ablauf import Uhr
from test_flow import WALLBOX

HAUPT = {**QUELLEN_STANDARD, **REGLER_STANDARD}
FRC, PSM, AMP, ACS = ("select.go_echarger_208116_frc", "select.go_echarger_208116_psm",
                      "number.go_echarger_208116_amp", "switch.go_echarger_208116_acs")
STATUS, STECKT, SOC = ("sensor.go_echarger_208116_car", "binary_sensor.go_echarger_208116_car",
                       "sensor.ev1_soc_effektiv")
SPERRE = "number.plenticore_battery_min_home_consumption"

GOE = {**WALLBOX, "kennung": "wallbox", "typ": "wallbox",
       "leistung": "sensor.go_echarger_208116_nrg_12", "akku_sperre": SPERRE,
       "restenergie": "sensor.verbleibende_energie"}
VOLL = "switch.brain_wallbox_vollladen"
# Subentry vor 0.5.0: Helfer statt go-e
ALT = {"kennung": "wallbox", "typ": "wallbox", "freigabe": "input_boolean.freigabe_ev1",
       "modus": "input_select.ev1_ladeeinstellung", "modus_an": "PV",
       "ein": "input_number.ev1_poweron", "aus": "input_number.ev1_poweroff",
       "minsoc": "input_number.ev1_minsoc_byd", "nominal_w": 11000,
       "steckt": STECKT, "gierig": True}

ZUSTAENDE = {
    QUELLEN_STANDARD["ueberschuss"]: "3000", QUELLEN_STANDARD["soc"]: "90",
    QUELLEN_STANDARD["bezug"]: "0", QUELLEN_STANDARD["einspeisung"]: "0",
    QUELLEN_STANDARD["tagesmax"]: "5",
    REGLER_STANDARD["engage_delay"]: "0", REGLER_STANDARD["disengage_delay"]: "0",
    REGLER_STANDARD["ev_headroom"]: "11000", REGLER_STANDARD["ev_laedt_ab"]: "300",
    REGLER_STANDARD["ride_through_abwurf"]: "60", REGLER_STANDARD["engage_confirm"]: "0",
    REGLER_STANDARD["einspeise_minsoc_frei"]: "300", REGLER_STANDARD["greedy_verdraengung"]: "on",
    "input_select.ev1_ladeeinstellung": "PV", "input_number.ev1_minsoc_byd": "70",
    "input_number.ev1_minsoc_ev": "20", "input_number.ev1_maxsoc_ev": "90",
    "input_number.ev1_poweron": "1200", "input_number.ev1_poweroff": "550",
    "input_number.ev1_minsoc_byd_mit_speicher": "35",
    "input_boolean.ev1_vollladen": "off", "input_boolean.ev1_spatschichtmodus": "off",
    "sensor.verbleibende_energie": "20", "sensor.go_echarger_208116_nrg_12": "0",
    STECKT: "on", STATUS: "Complete", SOC: "72",
    FRC: "Don't charge", PSM: "Force three phases", AMP: "16", ACS: "on", SPERRE: "50",
    "input_select.ev1_lademerker": "PVstop", "input_boolean.pv_vorhanden_ev1": "off",
    "input_boolean.freigabe_ev1": "off",
}


@pytest.fixture
def uhr(monkeypatch):
    u = Uhr()
    monkeypatch.setattr("custom_components.pv_ueberschuss.brain.time", u)
    monkeypatch.setattr(aktor_modul.WallboxAktor, "PAUSE_S", 0)
    return u


async def _einrichten(hass, daten):
    for eid, wert in ZUSTAENDE.items():
        hass.states.async_set(eid, wert)
    entry = MockConfigEntry(domain=DOMAIN, data=HAUPT, title="PV-Brain", subentries_data=[
        {"data": daten, "subentry_type": "last", "title": "Wallbox", "unique_id": "wallbox"}])
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Ersatz für go-e, Kostal und Helfer (nach dem Setup, s. test_phase2)
    async def setzen(call):
        eid = call.data["entity_id"]
        if call.service == "select_option":
            wert = call.data["option"]
        elif call.service == "set_value":
            wert = str(int(call.data["value"]))
        else:
            wert = "on" if call.service == "turn_on" else "off"
        hass.states.async_set(eid, wert, context=call.context)

    for domain, dienste in (("select", ("select_option",)), ("number", ("set_value",)),
                            ("switch", ("turn_on", "turn_off")),
                            ("input_boolean", ("turn_on", "turn_off"))):
        for dienst in dienste:
            hass.services.async_register(domain, dienst, setzen)
    return entry


async def _zyklus(hass, uhr, wert=None):
    uhr.t += 30
    eid = QUELLEN_STANDARD["ueberschuss"]
    hass.states.async_set(eid, wert or hass.states.get(eid).state, force_update=True)
    await hass.async_block_till_done()


def _aktiv(entry):
    entry.runtime_data.aktiv = True


async def test_uebergang_ohne_goe_schreibt_freigabe(hass, uhr):
    entry = await _einrichten(hass, ALT)
    _aktiv(entry)
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox").state == "frei"
    assert hass.states.get("input_boolean.freigabe_ev1").state == "on"
    assert hass.states.get(FRC).state == "Don't charge"          # go-e unberührt
    assert "wallbox: frc" in hass.states.get(
        "binary_sensor.brain_eingaenge_fehlen").attributes["fehlend"]
    # Startwerte der neuen Entities aus den Helfern
    assert float(hass.states.get("number.brain_wallbox_einschalten_ab").state) == 1200
    assert float(hass.states.get("number.brain_wallbox_abwerfen_ab").state) == 550
    assert float(hass.states.get("number.brain_wallbox_minsoc_speicher").state) == 35


async def test_lademerker_startwert_aus_helfer(hass, uhr):
    await _einrichten(hass, GOE)
    assert hass.states.get("sensor.brain_wallbox_lademerker").state == "PVstop"


async def test_pv_laden_startet(hass, uhr):
    entry = await _einrichten(hass, GOE)
    _aktiv(entry)
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox").state == "frei"
    assert hass.states.get(PSM).state == "Force single phase"
    assert hass.states.get(ACS).state == "off"
    assert hass.states.get(AMP).state == "6"
    assert hass.states.get(FRC).state == "Charge"
    assert hass.states.get(SPERRE).state == "50"
    assert hass.states.get("sensor.brain_wallbox_lademerker").state == "PVstart"


async def test_netz_pflichtladen_sperrt_hausakku(hass, uhr):
    entry = await _einrichten(hass, GOE)
    hass.states.async_set(SOC, "15")
    _aktiv(entry)
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox_lademerker").state == "MinSOC"
    assert hass.states.get(PSM).state == "Force three phases"
    assert hass.states.get(FRC).state == "Charge"
    assert hass.states.get(AMP).state == "16"
    assert hass.states.get(SPERRE).state == "15000"


async def test_nichts_ohne_brain_aktiv(hass, uhr):
    await _einrichten(hass, GOE)
    hass.states.async_set(SOC, "15")
    await _zyklus(hass, uhr)
    assert hass.states.get(FRC).state == "Don't charge"


async def test_ampere_fuer_aktuelle_phase_und_phasenwechsel(hass, uhr, freezer):
    entry = await _einrichten(hass, GOE)
    _aktiv(entry)
    await _zyklus(hass, uhr)                                     # PV-Start
    hass.states.async_set(STATUS, "Charging")
    await _zyklus(hass, uhr, "3000")
    freezer.tick(timedelta(seconds=21))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(AMP).state == "13"                    # 3000 W / 230 V, 1-phasig
    # Budget für 3-phasig: Wechsel erst nach der Hysterese (120 s)
    await _zyklus(hass, uhr, "5000")
    for _ in range(3):
        freezer.tick(timedelta(seconds=21))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert hass.states.get(PSM).state == "Force single phase"
    assert hass.states.get(AMP).state == "16"                    # volle 1-Phasen-Leistung
    for _ in range(5):
        freezer.tick(timedelta(seconds=21))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert hass.states.get(PSM).state == "Force three phases"
    assert hass.states.get(AMP).state == "7"                     # 5000 W / 690 V


# ---- Einheitlicher Modus und Vollladen-Vorrang (0.7.0) ------------------------

async def _modus(hass, modus):
    await hass.services.async_call("select", "select_option", {
        "entity_id": "select.brain_wallbox_modus", "option": modus}, blocking=True)


async def test_modus_startwert_aus_ladeeinstellung(hass, uhr):
    ZUSTAENDE_OFF = "Off"
    hass.states.async_set("input_select.ev1_ladeeinstellung", ZUSTAENDE_OFF)
    entry = MockConfigEntry(domain=DOMAIN, data=HAUPT, subentries_data=[
        {"data": ALT, "subentry_type": "last", "title": "Wallbox", "unique_id": "wallbox"}])
    for eid, wert in ZUSTAENDE.items():
        if eid != "input_select.ev1_ladeeinstellung":
            hass.states.async_set(eid, wert)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("select.brain_wallbox_modus").state == "Aus"


async def test_modus_pv_wird_automatik(hass, uhr):
    await _einrichten(hass, ALT)
    assert hass.states.get("select.brain_wallbox_modus").state == "Automatik"


async def test_manuell_fasst_nichts_an(hass, uhr):
    entry = await _einrichten(hass, GOE)
    hass.states.async_set(SOC, "15")
    _aktiv(entry)
    # select.select_option ist im Test ersetzt -> Modus direkt setzen
    brain = entry.runtime_data
    brain.regler_setzen(brain.last_von("wallbox"), "modus", "Manuell")
    await _zyklus(hass, uhr)
    assert hass.states.get(FRC).state == "Don't charge"
    assert hass.states.get("sensor.brain_wallbox").attributes["grund"] == \
        "Modus = Manuell (nicht Automatik)"


async def test_aus_stoppt_pflichtladen(hass, uhr):
    entry = await _einrichten(hass, GOE)
    hass.states.async_set(SOC, "15")
    _aktiv(entry)
    await _zyklus(hass, uhr)
    assert hass.states.get(FRC).state == "Charge"                # Pflichtladen
    hass.states.async_set(STATUS, "Charging")
    brain = entry.runtime_data
    brain.regler_setzen(brain.last_von("wallbox"), "modus", "Aus")
    await _zyklus(hass, uhr)
    assert hass.states.get(FRC).state == "Don't charge"
    assert hass.states.get("sensor.brain_wallbox_lademerker").state == "AutoAus"
    # Akku bleibt gesperrt, solange das Auto noch Strom zieht (0.8.1)
    assert hass.states.get(SPERRE).state == "15000"
    hass.states.async_set(STATUS, "Complete")
    await _zyklus(hass, uhr)
    assert hass.states.get(SPERRE).state == "50"


async def test_vollladen_trotz_maxsoc_und_reset_beim_ausstecken(hass, uhr):
    entry = await _einrichten(hass, GOE)
    hass.states.async_set(SOC, "95")                               # über MaxSOC 90
    brain = entry.runtime_data
    brain.regler_setzen(brain.last_von("wallbox"), "vollladen", True)
    _aktiv(entry)
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox_lademerker").state == "MinSOC"
    assert hass.states.get(FRC).state == "Charge"
    assert float(hass.states.get("number.brain_wallbox_maxsoc_ev").state) == 90  # unberührt
    hass.states.async_set(STECKT, "off")
    await _zyklus(hass, uhr)
    assert hass.states.get(VOLL).state == "off"
    assert hass.states.get("sensor.brain_wallbox_lademerker").state == "AutoAus"



async def test_vollladen_endet_wenn_auto_voll(hass, uhr):
    entry = await _einrichten(hass, GOE)
    brain = entry.runtime_data
    brain.regler_setzen(brain.last_von("wallbox"), "vollladen", True)
    _aktiv(entry)
    await _zyklus(hass, uhr)                                     # Status noch Complete
    assert hass.states.get("sensor.brain_wallbox_lademerker").state == "MinSOC"
    assert hass.states.get(VOLL).state == "on"
    hass.states.async_set(STATUS, "Charging")
    await _zyklus(hass, uhr)
    hass.states.async_set(STATUS, "Complete")                    # Auto hört auf
    await _zyklus(hass, uhr)
    assert hass.states.get(VOLL).state == "off"
    assert hass.states.get(FRC).state == "Don't charge"
    assert hass.states.get(SPERRE).state == "50"
    assert hass.states.get("sensor.brain_wallbox_lademerker").state == "AutoAus"


# ---- Akku-Schutz und Hand-Erkennung (0.8.1) -------------------------------------

async def test_laden_per_app_sperrt_akku_und_geht_auf_manuell(hass, uhr):
    """Fall 05.12.2026 10:48: Laden per App (frc -> Neutral), Integration in
    Automatik. Früher blieb die Sperre auf 50 W, der Akku lief leer."""
    entry = await _einrichten(hass, GOE)
    _aktiv(entry)
    await _zyklus(hass, uhr)
    assert hass.states.get(SPERRE).state == "50"
    hass.states.async_set(FRC, "Neutral")                         # App
    hass.states.async_set(STATUS, "Charging")
    await _zyklus(hass, uhr)
    assert hass.states.get("select.brain_wallbox_modus").state == "Manuell"
    assert hass.states.get(SPERRE).state == "15000"
    assert hass.states.get(FRC).state == "Neutral"                # nicht dazwischenfunken
    hass.states.async_set(STATUS, "Complete")                     # fertig
    await _zyklus(hass, uhr)
    assert hass.states.get(SPERRE).state == "50"


async def test_akku_schutz_auch_bei_brain_aus(hass, uhr):
    await _einrichten(hass, GOE)                                  # Brain aktiv aus
    hass.states.async_set(STATUS, "Charging")
    await _zyklus(hass, uhr)
    assert hass.states.get(SPERRE).state == "15000"


async def test_pv_laden_laesst_akku_frei(hass, uhr):
    entry = await _einrichten(hass, GOE)
    _aktiv(entry)
    await _zyklus(hass, uhr)                                      # PV-Start
    assert hass.states.get("sensor.brain_wallbox_lademerker").state == "PVstart"
    hass.states.async_set(STATUS, "Charging")
    await _zyklus(hass, uhr)
    assert hass.states.get(SPERRE).state == "50"
    assert hass.states.get("select.brain_wallbox_modus").state == "Automatik"  # eigene Befehle


async def test_frc_wechsel_ohne_auto_ist_kein_handeingriff(hass, uhr):
    entry = await _einrichten(hass, GOE)
    _aktiv(entry)
    hass.states.async_set(STECKT, "off")
    await _zyklus(hass, uhr)
    hass.states.async_set(FRC, "Neutral")
    await _zyklus(hass, uhr)
    assert hass.states.get("select.brain_wallbox_modus").state == "Automatik"


# ---- SOC-Schätzung bei Auto offline (0.8.1) ---------------------------------------

ROH, ETO = "sensor.ev3_ev_battery_level", "sensor.go_echarger_208116_eto"


async def test_soc_schaetzung_offline_und_abgleich(hass, uhr, monkeypatch):
    """Port von sensor.ev1_soc_effektiv + Puffer-Automation: offline wird
    fortgeschrieben, die nächste echte Meldung misst den Fehler."""
    monkeypatch.setitem(ZUSTAENDE, ROH, "22.5")
    monkeypatch.setitem(ZUSTAENDE, ETO, "13776000")
    entry = await _einrichten(hass, {**GOE, "soc_auto": ROH, "zaehler": ETO})
    await _zyklus(hass, uhr)
    assert float(hass.states.get("sensor.brain_wallbox_soc_effektiv").state) == 22.5
    assert hass.states.get("binary_sensor.brain_wallbox_soc_geschaetzt").state == "off"

    hass.states.async_set(ROH, "unavailable")                     # Auto offline
    hass.states.async_set(ETO, str(13776000 + 8540))              # 8,54 kWh geladen
    await _zyklus(hass, uhr)
    assert float(hass.states.get("sensor.brain_wallbox_soc_effektiv").state) == 32.5
    assert hass.states.get("binary_sensor.brain_wallbox_soc_geschaetzt").state == "on"

    hass.states.async_set(ROH, "34")                               # wieder online
    await _zyklus(hass, uhr)
    assert float(hass.states.get("sensor.brain_wallbox_soc_schaetzfehler").state) == 1.5
    daten = entry.runtime_data.aktordaten[next(iter(entry.subentries))]
    assert daten["soc_puffer"] == 34 and daten["soc_zaehler"] == 13776000 + 8540


async def test_soc_ohne_puffer_laedt_nicht(hass, uhr, monkeypatch):
    """Fallstrick 03.12.: leerer Puffer darf nicht 'voll' melden – kein Wert,
    kein Netz-Pflichtladen (sichere Richtung)."""
    monkeypatch.setitem(ZUSTAENDE, ROH, "unavailable")
    monkeypatch.setitem(ZUSTAENDE, ETO, "13776000")
    entry = await _einrichten(hass, {**GOE, "soc_auto": ROH, "zaehler": ETO})
    _aktiv(entry)
    await _zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_wallbox_soc_effektiv").state == "unknown"
    assert hass.states.get("sensor.brain_wallbox_lademerker").state != "MinSOC"


async def test_soc_startwerte_aus_alten_helfern(hass, uhr, monkeypatch):
    for eid, wert in (("input_number.ev1_soc_puffer", "40"),
                      ("input_number.ev1_zaehlerstand_puffer", "13770000"),
                      ("input_number.ev1_soc_schaetzfehler", "-0.1"),
                      ("input_number.ev1_kwh_pro_prozent", "0.9"),
                      (ROH, "unavailable"), (ETO, "13779000")):
        monkeypatch.setitem(ZUSTAENDE, eid, wert)
    await _einrichten(hass, {**GOE, "soc_auto": ROH, "zaehler": ETO})
    assert float(hass.states.get("number.brain_wallbox_kwh_pro_prozent").state) == 0.9
    assert float(hass.states.get("sensor.brain_wallbox_soc_schaetzfehler").state) == -0.1
    assert float(hass.states.get("sensor.brain_wallbox_soc_effektiv").state) == 50.0


async def test_ladebedarf_bis_ziel(hass, uhr):
    entry = await _einrichten(hass, GOE)                           # SOC 72, Tag 20 %
    brain = entry.runtime_data
    brain.regler_setzen(brain.last_von("wallbox"), "vollladen", True)   # Ziel 100
    await _zyklus(hass, uhr)
    assert float(hass.states.get("sensor.brain_wallbox_ladebedarf").state) == round(28 * 0.854, 2)


# ---- Netzbezug aus dem Überschuss herausgerechnet (0.9.2) ------------------------------

async def test_nachts_kein_pv_laden_durch_akku_netzladung(hass, uhr, monkeypatch):
    """Nacht 05./06.12.2026, 03:55: Hausakku lädt 3 kW aus dem Netz,
    pv_reserve_total 2700 W, Bezug 3567 W, Hausakku über MinSOC. Früher
    startete ab 03:59 viermal PV-Laden."""
    monkeypatch.setitem(ZUSTAENDE, QUELLEN_STANDARD["bezug"], "3567")
    entry = await _einrichten(hass, GOE)
    _aktiv(entry)
    for _ in range(5):
        await _zyklus(hass, uhr, "2700.9")
    assert hass.states.get("sensor.brain_wallbox").state == "gesperrt"
    assert hass.states.get("sensor.brain_wallbox_lademerker").state != "PVstart"
    assert hass.states.get(FRC).state == "Don't charge"


async def test_einstecken_noetig(hass, uhr, monkeypatch):
    """Nacht 11./12.12.2026: Plan 70 %, Auto 35 %, aber nicht eingesteckt.
    Der Sensor ist an, solange die nächste Nacht laden würde."""
    monkeypatch.setitem(ZUSTAENDE, STECKT, "off")
    monkeypatch.setitem(ZUSTAENDE, STATUS, "Idle")
    monkeypatch.setitem(ZUSTAENDE, SOC, "35")
    entry = await _einrichten(hass, GOE)
    _aktiv(entry)
    await _zyklus(hass, uhr)
    sensor = "binary_sensor.brain_wallbox_einstecken"
    assert hass.states.get(sensor).state == "off"          # 35 % > MinSOC 20 %, kein Plan
    brain = entry.runtime_data
    last = brain.aktoren["wallbox"].last
    # Direkt über den Brain: _einrichten ersetzt den switch-Dienst (go-e)
    brain.regler_setzen(last, "nacht_voll", True)
    await _zyklus(hass, uhr)
    assert hass.states.get(sensor).state == "on"           # Octopus: Ziel 100 %
    hass.states.async_set(STECKT, "on")
    await _zyklus(hass, uhr)
    assert hass.states.get(sensor).state == "off"          # eingesteckt
    hass.states.async_set(STECKT, "off")
    brain.regler_setzen(last, "modus", "Aus")
    await _zyklus(hass, uhr)
    assert hass.states.get(sensor).state == "off"          # Aus lädt ohnehin nicht


# ---- Netz-Limit und Ablaufzeiten (0.13.0) -----------------------------------------

KSEM = "sensor.ksem_active_power_from_grid"
NRG = "sensor.go_echarger_208116_nrg_12"


async def test_netz_limit_drosselt_pflichtladen(hass, uhr):
    """3×35 A, Limit 22 kW: Laden zwei Autos und das Kochfeld, wird der
    Ladestrom gesenkt – und danach wieder auf 16 A."""
    entry = await _einrichten(hass, GOE)
    hass.states.async_set(SOC, "15")
    _aktiv(entry)
    await _zyklus(hass, uhr)
    assert hass.states.get(AMP).state == "16"
    hass.states.async_set(STATUS, "Charging")
    aktor = entry.runtime_data.aktoren["wallbox"]
    hass.states.async_set(NRG, "11000")
    hass.states.async_set(KSEM, "23000")            # 12 kW ohne Wallbox
    await aktor._takt(None)
    await hass.async_block_till_done()
    assert hass.states.get(AMP).state == "14"       # (22000 - 12000) / 690
    hass.states.async_set(KSEM, "13000")            # Kochfeld aus
    await aktor._takt(None)
    await hass.async_block_till_done()
    assert hass.states.get(AMP).state == "16"


async def test_netz_limit_nie_unter_6a(hass, uhr):
    entry = await _einrichten(hass, GOE)
    hass.states.async_set(SOC, "15")
    _aktiv(entry)
    await _zyklus(hass, uhr)
    hass.states.async_set(STATUS, "Charging")
    hass.states.async_set(NRG, "11000")
    hass.states.async_set(KSEM, "40000")
    await entry.runtime_data.aktoren["wallbox"]._takt(None)
    await hass.async_block_till_done()
    assert hass.states.get(AMP).state == "6"


async def test_ohne_zaehler_kein_limit(hass, uhr):
    """Fehlt der Netzbezug am Zähler, gilt nichts Neues (16 A bleiben)."""
    entry = await _einrichten(hass, GOE)
    hass.states.async_set(SOC, "15")
    _aktiv(entry)
    await _zyklus(hass, uhr)
    hass.states.async_set(STATUS, "Charging")
    hass.states.async_set(KSEM, "unavailable")
    await entry.runtime_data.aktoren["wallbox"]._takt(None)
    await hass.async_block_till_done()
    assert hass.states.get(AMP).state == "16"


async def test_vollladen_endet_nach_24_stunden(hass, uhr, freezer):
    entry = await _einrichten(hass, GOE)
    brain = entry.runtime_data
    brain.regler_setzen(brain.last_von("wallbox"), "vollladen", True)
    _aktiv(entry)
    aktor = brain.aktoren["wallbox"]
    await aktor._takt(None)                          # merkt den Beginn
    freezer.tick(timedelta(hours=23))
    await aktor._takt(None)
    assert hass.states.get(VOLL).state == "on"
    freezer.tick(timedelta(hours=2))
    await aktor._takt(None)
    await hass.async_block_till_done()
    assert hass.states.get(VOLL).state == "off"
