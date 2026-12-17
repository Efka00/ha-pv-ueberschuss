"""Config Flow, Subentries, entity_ids und ID-Schutz gegen echtes Home Assistant.

Lokal:  pip install pytest-homeassistant-custom-component && pytest
"""

from types import MappingProxyType

import pytest

from homeassistant import config_entries
from homeassistant.config_entries import ConfigSubentry
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from custom_components.pv_ueberschuss.const import DOMAIN, REGLER_STANDARD
from altquellen import QUELLEN
from custom_components.pv_ueberschuss.lasttypen import LASTTYPEN, verschachteln

# Formular des Hauptentry: nur Quellen. Die globalen Regler sind seit 0.15.0
# Entities (Startwert aus den Helfern), kein Formularfeld mehr.
HAUPT = dict(QUELLEN)
WALLBOX = {"frc": "select.go_echarger_208116_frc", "psm": "select.go_echarger_208116_psm",
  "amp": "number.go_echarger_208116_amp", "acs": "switch.go_echarger_208116_acs",
  "auto_status": "sensor.go_echarger_208116_car", "soc_auto": "sensor.ev1_soc_effektiv",
  # Entladesperre seit 0.14.0 beim Hausakku (test_hausakku_ha.py)
  "phasen_hysterese": 120,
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

async def _menue(hass, entry, punkt):
    """Zahnrad -> Menüpunkt (wie die Bewässerung)."""
    r = await hass.config_entries.options.async_init(entry.entry_id)
    assert r["type"] == FlowResultType.MENU, r
    return await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": punkt})


async def _last(hass, entry, name, kennung, typ, daten):
    r = await _menue(hass, entry, "last_neu")
    assert r["type"] == FlowResultType.FORM and r["step_id"] == "last_neu"
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"name": name, "kennung": kennung, "typ": typ})
    if r["type"] == FlowResultType.FORM and r["step_id"] == "last_neu":
        return r
    assert r["step_id"] == "last_einstellungen", r
    # Das Formular hat Abschnitte: Felder verschachtelt abschicken
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], verschachteln(LASTTYPEN[typ], daten))
    await hass.async_block_till_done()
    return r

async def _alt_last(hass, entry, name, kennung, typ, daten):
    """Last eines Typs, der nicht mehr im Menü steht ("generisch", seit
    1.1.0): direkt als Subentry anlegen, wie ihn der Flow früher gespeichert
    hat. Solche Lasten gibt es in alten Installationen weiter."""
    hass.config_entries.async_add_subentry(entry, ConfigSubentry(
        data=MappingProxyType({"kennung": kennung, "typ": typ, **daten}),
        subentry_type="last", title=name, unique_id=kennung))
    await hass.async_block_till_done()


VERBRAUCHER = {"schalter": "switch.steckdose_test", "nominal_w": 200}


async def test_menue_bietet_verbraucher_statt_generisch(hass):
    """Seit 1.1.0: "Verbraucher (Schalter)" vorausgewählt, der alte
    Helfer-Typ ist nicht mehr wählbar. Ein neuer Verbraucher schaltet
    selbst und steht erst einmal auf "Aus"."""
    entry = await _haupt(hass)
    r = await _menue(hass, entry, "last_neu")
    feld = next(k for k in r["data_schema"].schema if str(k) == "typ")
    optionen = r["data_schema"].schema[feld].config["options"]
    assert "verbraucher" in optionen and "generisch" not in optionen
    assert feld.default() == "verbraucher"
    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            r["flow_id"], {"name": "Alt", "kennung": "alt", "typ": "generisch"})
    hass.states.async_set("switch.steckdose_test", "off")
    r = await _last(hass, entry, "Heizlüfter", "heizluefter", "verbraucher", VERBRAUCHER)
    assert r["type"] == FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    sub = next(iter(entry.subentries.values()))
    assert sub.data["typ"] == "verbraucher" and sub.data["schalter"] == "switch.steckdose_test"
    assert hass.states.get("select.brain_heizluefter_modus").state == "Aus"
    assert hass.states.get("sensor.brain_heizluefter_leistung_gelernt") is not None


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
    await _alt_last(hass, entry, "Poolpumpe", "poolpumpe", "generisch", GENERISCH)
    reg = er.async_get(hass)
    assert reg.async_get("sensor.brain_poolpumpe") is None
    assert reg.async_get("sensor.brain_poolpumpe_2") is None
    assert reg.async_get("sensor.brain_poolpumpe_grund") is not None
    assert ir.async_get(hass).async_get_issue(DOMAIN, "id_belegt_sensor.brain_poolpumpe")

async def test_reconfigure_last(hass):
    entry = await _haupt(hass)
    await _last(hass, entry, "Wallbox", "wallbox", "wallbox", WALLBOX)
    sub_id = next(iter(entry.subentries))
    r = await _menue(hass, entry, "last_bearbeiten")
    assert r["step_id"] == "last_bearbeiten"
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"last": sub_id})
    assert r["step_id"] == "last_daten"
    r = await hass.config_entries.options.async_configure(r["flow_id"], verschachteln(
        LASTTYPEN["wallbox"], {"name": "Wallbox Garage", **WALLBOX, "nominal_w": 7000}))
    assert r["type"] == FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    sub = entry.subentries[sub_id]
    assert sub.title == "Wallbox Garage" and sub.data["nominal_w"] == 7000 and sub.data["kennung"] == "wallbox"


async def test_menue_anlage_und_loeschen(hass):
    """Menü wie die Bewässerung: Anlage einstellen, Lasten löschen (mit
    Schutz für Voraussetzungen). Keine HA-eigenen Subentry-Knöpfe."""
    entry = await _haupt(hass)
    assert entry.supported_subentry_types == {}
    await _alt_last(hass, entry, "Poolpumpe", "poolpumpe", "generisch", GENERISCH)
    await _alt_last(hass, entry, "Poolheizung", "poolheizung", "generisch",
                {**GENERISCH, "voraussetzung": "poolpumpe"})
    ids = {sub.data["kennung"]: sid for sid, sub in entry.subentries.items()}
    # Pumpe allein löschen geht nicht: Heizung braucht sie
    r = await _menue(hass, entry, "lasten_loeschen")
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"lasten": [ids["poolpumpe"]]})
    assert r["errors"] == {"base": "wird_gebraucht"}
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"lasten": [ids["poolpumpe"], ids["poolheizung"]]})
    assert r["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert not entry.subentries
    assert hass.states.get("sensor.brain_poolpumpe") is None
    # Anlage einstellen ändert den Hauptentry
    r = await _menue(hass, entry, "anlage")
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {**HAUPT, "soc": "sensor.anderer_soc"})
    assert r["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.data["soc"] == "sensor.anderer_soc"


async def test_neue_anlage_ohne_rueckfall_vorbelegung(hass):
    """0.15.1: Eine neue Anlage schlägt für die Rückfall-Quellen nichts vor –
    die alten Helfer dahinter gibt es nicht mehr. Nur "Absenden" ergibt
    leere Rückfälle, und "Eingänge fehlen" nennt keine gelöschten Helfer."""
    rueckfall = ("ueberschuss", "bezug", "tagesmax", "hausverbrauch", "verbrauch")
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    vorschlag = {str(k): (k.description or {}).get("suggested_value")
                 for k in r["data_schema"].schema}
    for schluessel in rueckfall:
        assert vorschlag[schluessel] is None, schluessel
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["type"] == FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    entry = r["result"]
    brain = entry.runtime_data
    for schluessel in rueckfall:
        assert entry.data[schluessel] == ""
        assert brain.quelle_id(schluessel) is None
    # Älterer Entry ohne die Schlüssel: auch dann kein alter Helfer
    hass.config_entries.async_update_entry(
        entry, data={k: v for k, v in entry.data.items() if k not in rueckfall})
    assert all(brain.quelle_id(s) is None for s in rueckfall)


async def test_prognose_als_listen_alte_eintraege_uebernommen(hass):
    """1.0.0: Prognose heute/morgen je Anlage ein Sensor (Liste). Ein Entry
    bis 0.15 (Einzelfeld Dach + Zusatz Carport) läuft ohne Speichern weiter
    und das Formular schlägt genau diese beiden vor."""
    om = ["sensor.pv_dach_energy_production_today", "sensor.pv_carport_energy_production_today",
          "sensor.pv_spielhaus_energy_production_today"]
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    vorschlag = {str(k): (k.description or {}).get("suggested_value")
                 for k in r["data_schema"].schema}
    assert vorschlag["prognose_heute"] == om
    assert "prognose2_heute" not in vorschlag
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"prognose_heute": om})
    entry = r["result"]
    await hass.async_block_till_done()
    bilanz = entry.runtime_data.bilanz
    assert bilanz.prognose_ids(0) == om
    assert bilanz.prognose_ids(1) == []                  # geleert = keine Prognose
    alt = {**entry.data, "prognose_heute": "sensor.solcast_heute",
           "prognose2_heute": "sensor.carport_heute"}
    hass.config_entries.async_update_entry(entry, data=alt)
    assert bilanz.prognose_ids(0) == ["sensor.solcast_heute", "sensor.carport_heute"]
    r = await _menue(hass, entry, "anlage")
    vorschlag = {str(k): (k.description or {}).get("suggested_value")
                 for k in r["data_schema"].schema}
    assert vorschlag["prognose_heute"] == ["sensor.solcast_heute", "sensor.carport_heute"]
