"""Phase 2 gegen echtes Home Assistant: Rangliste, eigene Regler,
Startwerte aus den alten Helfern, Schalter-Aktor (Entfeuchter).

Lokal:  pip install pytest-homeassistant-custom-component && pytest
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from homeassistant.core import Context
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.pv_ueberschuss import brain as brain_modul
from custom_components.pv_ueberschuss.const import DOMAIN, QUELLEN_STANDARD, REGLER_STANDARD

from test_ablauf import Uhr

HAUPT = {**QUELLEN_STANDARD, **REGLER_STANDARD}
SCHALTER = "switch.gosund_s13"

# Subentry so, wie er nach Phase 1 in HA steht (alte Helfer-IDs, kein Schalter)
POOL_ALT = {"kennung": "poolpumpe", "typ": "generisch",
            "freigabe": "input_boolean.freigabe_poolpumpe",
            "prio": "input_number.poolpumpe_prioritat",
            "modus": "input_select.poolpumpe_dropdown", "modus_an": "Automatik",
            "ein": "input_number.at_poolpumpe_poweron",
            "aus": "input_number.at_poolpumpe_poweroff",
            "minsoc": "input_number.at_poolpumpe_minsoc", "nominal_w": 200}
ENT_ALT = {"kennung": "luftentfeuchter", "typ": "entfeuchter",
           "freigabe": "input_boolean.freigabe_luftentfeuchter01",
           "prio": "input_number.prioritat_luftentfeuchter1",
           "modus": "input_select.automatik_luftentfeuchter01", "modus_an": "Automatik",
           "ein": "input_number.minpv_on_luftentfeuchter01",
           "aus": "input_number.minpv_off_luftentfeuchter01",
           "minsoc": "input_number.minsoc_byd_luftentfeuchter01", "nominal_w": 300}
ENT_NEU = {"kennung": "luftentfeuchter", "typ": "entfeuchter", "schalter": SCHALTER,
           "min_laufzeit": 5, "min_pause": 5, "reset_zeit": "00:06:00", "nominal_w": 300}

ZUSTAENDE = {
    QUELLEN_STANDARD["ueberschuss"]: "0", QUELLEN_STANDARD["soc"]: "90",
    QUELLEN_STANDARD["bezug"]: "0", QUELLEN_STANDARD["einspeisung"]: "0",
    QUELLEN_STANDARD["tagesmax"]: "28",
    REGLER_STANDARD["engage_delay"]: "0", REGLER_STANDARD["disengage_delay"]: "0",
    REGLER_STANDARD["ev_headroom"]: "11000", REGLER_STANDARD["ev_laedt_ab"]: "300",
    REGLER_STANDARD["ride_through_abwurf"]: "0", REGLER_STANDARD["engage_confirm"]: "0",
    REGLER_STANDARD["einspeise_minsoc_frei"]: "300", REGLER_STANDARD["greedy_verdraengung"]: "on",
    # Helfer, Stand 04.12.2026
    "input_number.poolpumpe_prioritat": "1", "input_number.prioritat_luftentfeuchter1": "8",
    "input_boolean.freigabe_poolpumpe": "off", "input_select.poolpumpe_dropdown": "Manuell",
    "input_number.at_poolpumpe_poweron": "200", "input_number.at_poolpumpe_poweroff": "200",
    "input_number.at_poolpumpe_minsoc": "30",
    "input_boolean.freigabe_luftentfeuchter01": "off",
    "input_select.automatik_luftentfeuchter01": "Aus",
    "input_number.minpv_on_luftentfeuchter01": "350",
    "input_number.minpv_off_luftentfeuchter01": "200",
    "input_number.minsoc_byd_luftentfeuchter01": "80",
}


@pytest.fixture
def uhr(monkeypatch):
    u = Uhr()
    monkeypatch.setattr(brain_modul, "time", u)
    return u


def _sub(titel, daten):
    return {"data": daten, "subentry_type": "last", "title": titel,
            "unique_id": daten["kennung"]}


async def _einrichten(hass, *subs):
    for eid, wert in ZUSTAENDE.items():
        hass.states.async_set(eid, wert)

    async def boolean(call):
        hass.states.async_set(call.data["entity_id"],
                              "on" if call.service == "turn_on" else "off",
                              context=call.context)

    hass.services.async_register("input_boolean", "turn_on", boolean)
    hass.services.async_register("input_boolean", "turn_off", boolean)
    entry = MockConfigEntry(domain=DOMAIN, data=HAUPT, title="PV-Brain",
                            subentries_data=list(subs))
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    # Der echte Gosund-Schalter fehlt im Test: switch.turn_on/off nach dem
    # Setup (die switch-Plattform registriert die Dienste selbst) durch
    # einen Ersatz, der den Zustand im Context des Aufrufs setzt – wie HA
    # es für echte Entities tut (Entity.async_set_context).
    hass.services.async_register("switch", "turn_on", boolean)
    hass.services.async_register("switch", "turn_off", boolean)
    return entry


async def _zyklus(hass, wert=None):
    eid = QUELLEN_STANDARD["ueberschuss"]
    hass.states.async_set(eid, wert if wert is not None else hass.states.get(eid).state,
                          force_update=True)
    await hass.async_block_till_done()


async def _aktiv(hass):
    # Direkt, weil switch.turn_on im Test ersetzt ist (siehe _einrichten)
    hass.config_entries.async_entries(DOMAIN)[0].runtime_data.aktiv = True


# ---- Umstieg: Startwerte aus den Helfern ----------------------------------

async def test_startwerte_aus_alten_helfern(hass, uhr):
    await _einrichten(hass, _sub("Poolpumpe", POOL_ALT), _sub("Luftentfeuchter", ENT_ALT))
    # Rangliste: Helfer 1 und 8 -> lückenlos 1 und 2
    assert hass.states.get("number.brain_poolpumpe_prioritaet").state == "1"
    assert hass.states.get("number.brain_luftentfeuchter_prioritaet").state == "2"
    # Eigene Regler übernehmen die Helferwerte
    assert hass.states.get("select.brain_luftentfeuchter_modus").state == "Aus"
    # Seit 0.13.0 gelernt: ohne Lernwerte Nennleistung 300 W + 10 %
    assert hass.states.get("number.brain_luftentfeuchter_einschalten_ab") is None
    assert float(hass.states.get("sensor.brain_luftentfeuchter_einschalten_ab").state) == 330
    assert hass.states.get("sensor.brain_luftentfeuchter_leistung_gelernt").state == "unknown"
    assert float(hass.states.get("number.brain_luftentfeuchter_abwerfen_ab").state) == 200
    assert float(hass.states.get("number.brain_luftentfeuchter_minsoc").state) == 80
    # Phase-1-Lasten bekommen keine eigenen Regler
    assert hass.states.get("select.brain_poolpumpe_modus") is None
    # Grund liest den eigenen Modus
    ent = hass.states.get("sensor.brain_luftentfeuchter")
    assert ent.attributes["grund"] == "Modus = Aus (nicht Automatik)"
    # Ohne Schalter: Übergang, Hinweis in der Diagnose
    assert "luftentfeuchter: schalter" in hass.states.get(
        "binary_sensor.brain_eingaenge_fehlen").attributes["fehlend"]


async def test_uebergang_ohne_schalter_schreibt_freigabe(hass, uhr):
    await _einrichten(hass, _sub("Luftentfeuchter", ENT_ALT))
    await hass.services.async_call("select", "select_option", {
        "entity_id": "select.brain_luftentfeuchter_modus", "option": "Automatik"},
        blocking=True)
    await _aktiv(hass)
    uhr.t += 30
    await _zyklus(hass, "1000")
    assert hass.states.get("sensor.brain_luftentfeuchter").state == "frei"
    # Die alte Hands-Automation schaltet weiter über die Freigabe
    assert hass.states.get("input_boolean.freigabe_luftentfeuchter01").state == "on"


# ---- Rangliste ---------------------------------------------------------------

async def test_prioritaet_einsortieren(hass, uhr):
    await _einrichten(hass, _sub("Poolpumpe", POOL_ALT), _sub("Luftentfeuchter", ENT_ALT))
    await hass.services.async_call("number", "set_value", {
        "entity_id": "number.brain_luftentfeuchter_prioritaet", "value": 1}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get("number.brain_luftentfeuchter_prioritaet").state == "1"
    assert hass.states.get("number.brain_poolpumpe_prioritaet").state == "2"
    assert hass.states.get("sensor.brain_poolpumpe").attributes["prioritaet"] == 2


async def test_rangliste_uebersteht_neustart(hass, uhr):
    entry = await _einrichten(hass, _sub("Poolpumpe", POOL_ALT), _sub("Luftentfeuchter", ENT_ALT))
    await hass.services.async_call("number", "set_value", {
        "entity_id": "number.brain_luftentfeuchter_prioritaet", "value": 1}, blocking=True)
    # Helfer ändern: darf nach dem Laden nichts mehr bewirken
    hass.states.async_set("input_number.poolpumpe_prioritat", "1")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("number.brain_luftentfeuchter_prioritaet").state == "1"
    assert hass.states.get("number.brain_poolpumpe_prioritaet").state == "2"


# ---- Schalter-Aktor ------------------------------------------------------------

async def _entfeuchter(hass, uhr, schalter="off", vor_min=10, modus="Automatik"):
    """Entfeuchter mit Schalter; der Schalter steht seit ``vor_min`` Minuten."""
    hass.states.async_set(SCHALTER, schalter)
    gestellt = dt_util.utcnow() - timedelta(minutes=vor_min)
    zustand = hass.states.get(SCHALTER)
    hass.states.async_set(SCHALTER, schalter, zustand.attributes, force_update=False)
    # last_changed zurückdatieren
    hass.states._states_data[SCHALTER].last_changed = gestellt  # noqa: SLF001
    entry = await _einrichten(hass, _sub("Luftentfeuchter", {**ENT_ALT, **ENT_NEU}))
    await hass.services.async_call("select", "select_option", {
        "entity_id": "select.brain_luftentfeuchter_modus", "option": modus}, blocking=True)
    await _aktiv(hass)
    return entry


async def test_schaltet_ein_bei_ueberschuss(hass, uhr):
    await _entfeuchter(hass, uhr)
    uhr.t += 30
    await _zyklus(hass, "1000")
    assert hass.states.get(SCHALTER).state == "on"
    # Freigabe-Boolean wird nicht mehr geschrieben
    assert hass.states.get("input_boolean.freigabe_luftentfeuchter01").state == "off"


async def test_mindestpause(hass, uhr):
    await _entfeuchter(hass, uhr, vor_min=1)
    uhr.t += 30
    await _zyklus(hass, "1000")
    assert hass.states.get(SCHALTER).state == "off"      # erst 1 min aus
    hass.states._states_data[SCHALTER].last_changed -= timedelta(minutes=5)  # noqa: SLF001
    uhr.t += 30
    await _zyklus(hass)
    assert hass.states.get(SCHALTER).state == "on"


async def test_modus_aus_schaltet_ab_nach_mindestlaufzeit(hass, uhr):
    await _entfeuchter(hass, uhr, schalter="on", vor_min=10, modus="Aus")
    uhr.t += 30
    await _zyklus(hass, "1000")
    assert hass.states.get(SCHALTER).state == "off"


async def test_handeingriff_setzt_manuell(hass, uhr):
    await _entfeuchter(hass, uhr)
    hass.states.async_set(SCHALTER, "on", context=Context())
    await hass.async_block_till_done()
    assert hass.states.get("select.brain_luftentfeuchter_modus").state == "Manuell"
    # Manuell: Aktor schaltet nichts, auch ohne Überschuss
    uhr.t += 30
    await _zyklus(hass, "0")
    assert hass.states.get(SCHALTER).state == "on"


async def test_eigenes_schalten_ist_kein_handeingriff(hass, uhr):
    await _entfeuchter(hass, uhr)
    uhr.t += 30
    await _zyklus(hass, "1000")
    assert hass.states.get(SCHALTER).state == "on"
    assert hass.states.get("select.brain_luftentfeuchter_modus").state == "Automatik"


async def test_unavailable_ist_kein_handeingriff(hass, uhr):
    await _entfeuchter(hass, uhr)
    hass.states.async_set(SCHALTER, "unavailable", context=Context())
    hass.states.async_set(SCHALTER, "on", context=Context())
    await hass.async_block_till_done()
    assert hass.states.get("select.brain_luftentfeuchter_modus").state == "Automatik"


async def test_reset_und_seed(hass, uhr):
    entry = await _entfeuchter(hass, uhr)
    hass.states.async_set(SCHALTER, "on", context=Context())     # Hand -> Manuell
    await hass.async_block_till_done()
    brain = entry.runtime_data
    brain.aktoren["luftentfeuchter"]._reset(None)                # 00:06
    await hass.async_block_till_done()
    assert hass.states.get("select.brain_luftentfeuchter_modus").state == "Automatik"
    # Seed: läuft das Gerät beim Wechsel auf Automatik, gilt es als frei
    assert brain.aktoren["luftentfeuchter"].frei_ist is True
    ent = hass.states.get("sensor.brain_luftentfeuchter")
    assert ent.attributes["grund"].startswith("laeuft")


# ---- Leistung lernen (lastlernen.py, seit 0.13.0) -------------------------------

LEISTUNG = "sensor.gosund_s13_energy_power"


async def _laufen(hass, uhr, minuten, watt=330):
    """``minuten`` lang alle 30 s ein Zyklus, Gerät zieht ``watt``."""
    for _ in range(int(minuten * 2)):
        uhr.t += 30
        hass.states.async_set(LEISTUNG, str(watt))
        await _zyklus(hass, "1000")


def _proben(entry):
    brain = entry.runtime_data
    last = brain.aktoren["luftentfeuchter"].last
    return brain.aktordaten.get(last.subentry_id, {}).get("leistung_proben", {})


async def test_lernt_leistung_und_schwelle(hass, uhr):
    hass.states.async_set(LEISTUNG, "0")
    alt = dict(ENT_NEU)
    ENT_NEU["leistung"] = LEISTUNG
    try:
        entry = await _entfeuchter(hass, uhr)
    finally:
        ENT_NEU.clear()
        ENT_NEU.update(alt)
    await _laufen(hass, uhr, 0.5)                    # schaltet ein, Anlauf läuft
    assert hass.states.get(SCHALTER).state == "on"
    assert not _proben(entry).get("betrieb")          # Anlaufzeit (60 s)
    await _laufen(hass, uhr, 40)                      # > 30 min Betrieb
    assert float(hass.states.get(
        "sensor.brain_luftentfeuchter_leistung_gelernt").state) == 330
    assert float(hass.states.get(
        "sensor.brain_luftentfeuchter_einschalten_ab").state) == 360
    # Übersteht einen Neustart (Speicher)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await _zyklus(hass, "1000")
    assert float(hass.states.get(
        "sensor.brain_luftentfeuchter_einschalten_ab").state) == 360


async def test_lernt_nicht_im_handbetrieb(hass, uhr):
    """Von Hand (Manuell) zieht ein Gerät oft anders (hoher Sollwert)."""
    hass.states.async_set(LEISTUNG, "0")
    alt = dict(ENT_NEU)
    ENT_NEU["leistung"] = LEISTUNG
    try:
        entry = await _entfeuchter(hass, uhr, schalter="on", modus="Manuell")
    finally:
        ENT_NEU.clear()
        ENT_NEU.update(alt)
    await _laufen(hass, uhr, 40, watt=500)
    assert not _proben(entry).get("betrieb")
    assert hass.states.get("sensor.brain_luftentfeuchter_leistung_gelernt").state == "unknown"


async def test_geteilter_sensor_lernt_nur_allein(hass, uhr):
    """Ankleide + Bad an einem Shelly: laufen beide, misst man die Summe."""
    hass.states.async_set(LEISTUNG, "0")
    hass.states.async_set(SCHALTER, "off")
    hass.states.async_set("switch.zweiter", "off")
    erster = {**ENT_ALT, **ENT_NEU, "leistung": LEISTUNG}
    zweiter = {**erster, "kennung": "entfeuchter_zwei", "schalter": "switch.zweiter"}
    entry = await _einrichten(hass, _sub("Luftentfeuchter", erster),
                              _sub("Entfeuchter zwei", zweiter))
    for eid in ("select.brain_luftentfeuchter_modus", "select.brain_entfeuchter_zwei_modus"):
        await hass.services.async_call("select", "select_option", {
            "entity_id": eid, "option": "Automatik"}, blocking=True)
    await _aktiv(hass)
    await _laufen(hass, uhr, 15, watt=660)
    brain = entry.runtime_data
    assert brain.aktoren["luftentfeuchter"].frei_ist
    assert brain.aktoren["entfeuchter_zwei"].frei_ist
    assert not _proben(entry).get("betrieb")



# ---- Dynamischer MinSOC (prognose.py 0.3.0) -------------------------------------

async def test_dynamischer_minsoc_oeffnet_gate(hass, uhr):
    """Akku 50 % < MinSOC 80 %: gesperrt – außer die Tagesbilanz sagt, der
    Akku wird bis PV-Ende trotzdem voll."""
    entry = await _entfeuchter(hass, uhr)
    hass.states.async_set(QUELLEN_STANDARD["soc"], "50")
    uhr.t += 30
    await _zyklus(hass, "1000")
    assert hass.states.get(SCHALTER).state == "off"
    assert hass.states.get("binary_sensor.brain_minsoc_dynamisch_frei").state == "off"
    entry.runtime_data.bilanz.minsoc_frei = True
    uhr.t += 30
    await _zyklus(hass, "1000")
    assert hass.states.get(SCHALTER).state == "on"
    assert hass.states.get("binary_sensor.brain_minsoc_dynamisch_frei").state == "on"


async def test_dynamischer_minsoc_hauptschalter(hass, uhr):
    entry = await _entfeuchter(hass, uhr)
    hass.states.async_set(QUELLEN_STANDARD["soc"], "50")
    assert hass.states.get("switch.brain_minsoc_dynamisch").state == "on"   # Standard
    entry.runtime_data.global_setzen("minsoc_dynamisch", False)
    entry.runtime_data.bilanz.minsoc_frei = True
    uhr.t += 30
    await _zyklus(hass, "1000")
    assert hass.states.get(SCHALTER).state == "off"
    assert hass.states.get("switch.brain_minsoc_dynamisch").state == "off"
