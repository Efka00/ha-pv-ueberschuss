"""Config Flow, Subentries, entity_ids und ID-Schutz gegen echtes Home Assistant.

Lokal:  pip install pytest-homeassistant-custom-component && pytest
"""

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from custom_components.pv_ueberschuss.const import DOMAIN, QUELLEN_STANDARD, REGLER_STANDARD
from custom_components.pv_ueberschuss.lasttypen import LASTTYPEN, verschachteln

HAUPT = {**QUELLEN_STANDARD, **REGLER_STANDARD}
WALLBOX = {"modus": "input_select.ev1_ladeeinstellung", "modus_an": "PV",
  "minsoc": "input_number.ev1_minsoc_byd", "minsoc_ev": "input_number.ev1_minsoc_ev",
  "maxsoc_ev": "input_number.ev1_maxsoc_ev",
  "frc": "select.go_echarger_208116_frc", "psm": "select.go_echarger_208116_psm",
  "amp": "number.go_echarger_208116_amp", "acs": "switch.go_echarger_208116_acs",
  "auto_status": "sensor.go_echarger_208116_car", "soc_auto": "sensor.ev1_soc_effektiv",
  "akku_sperre_laden": 15000, "akku_sperre_normal": 50, "phasen_hysterese": 120,
  "nominal_w": 11000, "steckt": "binary_sensor.go_echarger_208116_car", "gierig": True}
# Generische Last mit Helfern (Phase-1-Form)
GENERISCH = {"freigabe": "input_boolean.freigabe_poolpumpe",
  "modus": "input_select.poolpumpe_dropdown", "modus_an": "Automatik",
  "ein": "input_number.at_poolpumpe_poweron", "aus": "input_number.at_poolpumpe_poweroff",
  "minsoc": "input_number.at_poolpumpe_minsoc", "nominal_w": 200}

async def _haupt(hass):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert r["type"] == FlowResultType.FORM
    r = await hass.config_entries.flow.async_configure(r["flow_id"], HAUPT)
    assert r["type"] == FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    return r["result"]

async def _last(hass, entry, name, kennung, typ, daten):
    r = await hass.config_entries.subentries.async_init((entry.entry_id, "last"), context={"source": "user"})
    assert r["type"] == FlowResultType.FORM and r["step_id"] == "user"
    r = await hass.config_entries.subentries.async_configure(r["flow_id"], {"name": name, "kennung": kennung, "typ": typ})
    if r["type"] == FlowResultType.FORM and r["step_id"] == "user":
        return r
    assert r["step_id"] == "einstellungen", r
    # Das Formular hat Abschnitte: Felder verschachtelt abschicken
    r = await hass.config_entries.subentries.async_configure(
        r["flow_id"], verschachteln(LASTTYPEN[typ], daten))
    await hass.async_block_till_done()
    return r

async def test_wallbox_alte_ids(hass):
    entry = await _haupt(hass)
    r = await _last(hass, entry, "Wallbox", "wallbox", "wallbox", WALLBOX)
    assert r["type"] == FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    for eid in ("sensor.brain_status", "switch.brain_aktiv", "sensor.brain_wallbox",
                "sensor.brain_wallbox_grund", "sensor.brain_ev_budget",
                "sensor.brain_wallbox_vorschau_phasen", "sensor.brain_wallbox_vorschau_ampere"):
        assert hass.states.get(eid) is not None, eid
    assert hass.states.get("switch.brain_aktiv").state == "off"
    # zweite Wallbox, doppelte Kennung abgelehnt
    r = await _last(hass, entry, "Wallbox", "wallbox", "wallbox", WALLBOX)
    assert r["errors"] == {"kennung": "kennung_vergeben"}
    r = await _last(hass, entry, "Carport", "", "wallbox", WALLBOX)
    assert r["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass.states.get("sensor.brain_carport_ev_budget") is not None

async def test_id_schutz(hass):
    # AppDaemon-Zustand ohne Registry-Eintrag
    hass.states.async_set("sensor.brain_poolpumpe", "gesperrt")
    entry = await _haupt(hass)
    r = await _last(hass, entry, "Poolpumpe", "poolpumpe", "generisch", GENERISCH)
    assert r["type"] == FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    reg = er.async_get(hass)
    assert reg.async_get("sensor.brain_poolpumpe") is None
    assert reg.async_get("sensor.brain_poolpumpe_2") is None
    assert reg.async_get("sensor.brain_poolpumpe_grund") is not None
    assert ir.async_get(hass).async_get_issue(DOMAIN, "id_belegt_sensor.brain_poolpumpe")

async def test_reconfigure_last(hass):
    entry = await _haupt(hass)
    await _last(hass, entry, "Wallbox", "wallbox", "wallbox", WALLBOX)
    sub_id = next(iter(entry.subentries))
    r = await hass.config_entries.subentries.async_init((entry.entry_id, "last"), context={"source": "reconfigure", "subentry_id": sub_id})
    assert r["step_id"] == "reconfigure"
    r = await hass.config_entries.subentries.async_configure(r["flow_id"], verschachteln(
        LASTTYPEN["wallbox"], {"name": "Wallbox Garage", **WALLBOX, "nominal_w": 7000}))
    assert r["type"] == FlowResultType.ABORT and r["reason"] == "reconfigure_successful", r
    await hass.async_block_till_done()
    sub = entry.subentries[sub_id]
    assert sub.title == "Wallbox Garage" and sub.data["nominal_w"] == 7000 and sub.data["kennung"] == "wallbox"
