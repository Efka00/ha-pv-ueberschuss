"""Ganzer Ablauf gegen echtes Home Assistant: Zustände -> Zyklus ->
Sensoren (mit alten Attributen) -> Freigaben (nur bei "Brain aktiv").
"""

from __future__ import annotations

import pytest

from homeassistant.helpers import issue_registry as ir

from custom_components.pv_ueberschuss import brain as brain_modul
from custom_components.pv_ueberschuss.const import DOMAIN, QUELLEN_STANDARD, REGLER_STANDARD

from test_flow import HAUPT, WALLBOX, _haupt, _last

POOL = {"freigabe": "input_boolean.freigabe_poolpumpe",
        "modus": "input_select.poolpumpe_dropdown", "modus_an": "Automatik",
        "ein": "input_number.at_poolpumpe_poweron", "aus": "input_number.at_poolpumpe_poweroff",
        "minsoc": "input_number.at_poolpumpe_minsoc", "leistung": "sensor.pump_power",
        "nominal_w": 200}
WALLBOX_MIT_LEISTUNG = {**WALLBOX, "leistung": "sensor.go_echarger_208116_nrg_12"}

ZUSTAENDE = {
    # Quellen
    QUELLEN_STANDARD["ueberschuss"]: "3000", QUELLEN_STANDARD["soc"]: "90",
    QUELLEN_STANDARD["bezug"]: "0", QUELLEN_STANDARD["einspeisung"]: "0",
    QUELLEN_STANDARD["tagesmax"]: "28",
    # Regler (Bestätigung/Delays 0, damit ein Zyklus reicht)
    REGLER_STANDARD["engage_delay"]: "0", REGLER_STANDARD["disengage_delay"]: "0",
    REGLER_STANDARD["ev_headroom"]: "11000", REGLER_STANDARD["ev_laedt_ab"]: "300",
    REGLER_STANDARD["ride_through_abwurf"]: "60", REGLER_STANDARD["engage_confirm"]: "0",
    REGLER_STANDARD["einspeise_minsoc_frei"]: "300", REGLER_STANDARD["greedy_verdraengung"]: "on",
    # Poolpumpe
    "input_boolean.freigabe_poolpumpe": "off", "input_number.poolpumpe_prioritat": "1",
    "input_select.poolpumpe_dropdown": "Automatik", "input_number.at_poolpumpe_poweron": "200",
    "input_number.at_poolpumpe_poweroff": "200", "input_number.at_poolpumpe_minsoc": "30",
    "sensor.pump_power": "0",
    # Wallbox
    "input_select.ev1_ladeeinstellung": "PV", "input_number.ev1_minsoc_byd": "70",
    "input_number.ev1_minsoc_ev": "20", "input_number.ev1_maxsoc_ev": "90",
    "sensor.ev1_soc_effektiv": "72", "sensor.go_echarger_208116_car": "Complete",
    "select.go_echarger_208116_frc": "Don't charge",
    "select.go_echarger_208116_psm": "Force three phases",
    "number.go_echarger_208116_amp": "16", "switch.go_echarger_208116_acs": "on",
    "binary_sensor.go_echarger_208116_car": "on", "sensor.go_echarger_208116_nrg_12": "0",
    "input_select.ev1_lademerker": "PVstart", "input_number.byd_speicherentladung_ev": "3000",
}


class Uhr:
    t = 1000.0

    def monotonic(self):
        return self.t


@pytest.fixture
def uhr(monkeypatch):
    u = Uhr()
    monkeypatch.setattr(brain_modul, "time", u)
    return u


async def _aufbauen(hass):
    for eid, wert in ZUSTAENDE.items():
        hass.states.async_set(eid, wert)
    # Freigaben schalten wie echte input_boolean
    async def schalten(call):
        for eid in call.data["entity_id"] if isinstance(call.data["entity_id"], list) else [call.data["entity_id"]]:
            hass.states.async_set(eid, "on" if call.service == "turn_on" else "off")
    hass.services.async_register("input_boolean", "turn_on", schalten)
    hass.services.async_register("input_boolean", "turn_off", schalten)
    entry = await _haupt(hass)
    await _last(hass, entry, "Poolpumpe", "poolpumpe", "generisch", POOL)
    await _last(hass, entry, "Wallbox", "wallbox", "wallbox", WALLBOX_MIT_LEISTUNG)
    await hass.async_block_till_done()
    return entry


async def _zyklus(hass, eid=QUELLEN_STANDARD["ueberschuss"], wert=None):
    """Zyklus auslösen über eine Zustandsänderung einer Quelle."""
    alt = hass.states.get(eid).state
    hass.states.async_set(eid, wert if wert is not None else alt, force_update=True)
    await hass.async_block_till_done()


async def test_entscheidet_und_zeigt_alte_attribute(hass, uhr):
    await _aufbauen(hass)
    await _zyklus(hass)
    pool = hass.states.get("sensor.brain_poolpumpe")
    assert pool.state == "frei"
    assert pool.attributes["grund"].startswith("Einschalten: Ueberschuss")
    assert pool.attributes["prioritaet"] == 1
    assert hass.states.get("sensor.brain_poolpumpe_grund").state == pool.attributes["grund"]
    status = hass.states.get("sensor.brain_status")
    assert status.attributes["freigegeben"] == "poolpumpe"
    assert "stand" in status.attributes
    budget = hass.states.get("sensor.brain_ev_budget")
    assert budget.state == "3000"
    assert budget.attributes["vorschau_phasen"] == 1
    assert budget.attributes["vorschau_ampere"] == 13
    assert hass.states.get("sensor.brain_wallbox_vorschau_phasen").state == "1"


async def test_schreibt_freigaben_nur_wenn_aktiv(hass, uhr):
    await _aufbauen(hass)
    await _zyklus(hass)
    assert hass.states.get("sensor.brain_poolpumpe").state == "frei"
    assert hass.states.get("input_boolean.freigabe_poolpumpe").state == "off"
    await hass.services.async_call("switch", "turn_on",
                                   {"entity_id": "switch.brain_aktiv"}, blocking=True)
    uhr.t += 30
    await _zyklus(hass)
    assert hass.states.get("input_boolean.freigabe_poolpumpe").state == "on"


async def test_ev_budget_unavailable_bei_aussetzer(hass, uhr):
    """Kein gehaltenes Budget: schon ein einzelner Aussetzer -> unavailable,
    die Hands fallen auf 6 A. Die Zuteilung selbst überbrückt (Karenz)."""
    await _aufbauen(hass)
    await _zyklus(hass)
    assert hass.states.get("sensor.brain_ev_budget").state == "3000"
    uhr.t += 10
    await _zyklus(hass, wert="unavailable")
    assert hass.states.get("sensor.brain_ev_budget").state == "unavailable"
    assert hass.states.get("sensor.brain_poolpumpe").state == "frei"   # überbrückt
    assert hass.states.get("binary_sensor.brain_eingaenge_fehlen").state == "off"


async def test_fehlender_eingang_nach_karenz_gemeldet(hass, uhr):
    await _aufbauen(hass)
    await _zyklus(hass)
    hass.states.async_set("input_number.at_poolpumpe_minsoc", "unavailable")
    uhr.t += 30
    await _zyklus(hass)
    assert hass.states.get("sensor.brain_poolpumpe").state == "frei"   # Karenz
    uhr.t += 61
    await _zyklus(hass)
    pool = hass.states.get("sensor.brain_poolpumpe")
    assert pool.state == "gesperrt"
    assert "Eingang fehlt: MinSOC" in pool.attributes["grund"]
    diag = hass.states.get("binary_sensor.brain_eingaenge_fehlen")
    assert diag.state == "on"
    assert "poolpumpe: minsoc" in diag.attributes["fehlend"]
    assert ir.async_get(hass).async_get_issue(DOMAIN, "eingaenge_fehlen")
    # Rückkehr: Meldung verschwindet
    hass.states.async_set("input_number.at_poolpumpe_minsoc", "30")
    uhr.t += 10
    await _zyklus(hass)
    assert hass.states.get("binary_sensor.brain_eingaenge_fehlen").state == "off"
    assert ir.async_get(hass).async_get_issue(DOMAIN, "eingaenge_fehlen") is None


async def test_regler_helfer_geloescht_aendert_nichts(hass, uhr):
    """Seit 0.15.0 sind die globalen Regler Entities: Der alte Helfer gab
    nur den Startwert. Wird er gelöscht, bleibt der Wert, nichts fehlt."""
    await _aufbauen(hass)
    assert float(hass.states.get("number.brain_engage_delay").state) == 0   # aus dem Helfer
    hass.states.async_remove(REGLER_STANDARD["engage_delay"])
    uhr.t += 10
    await _zyklus(hass)
    uhr.t += 61
    await _zyklus(hass)
    diag = hass.states.get("binary_sensor.brain_eingaenge_fehlen")
    assert not any(f.startswith("Regler") for f in diag.attributes["fehlend"])
    assert float(hass.states.get("number.brain_engage_delay").state) == 0
    # Verstellen über die Entity
    await hass.services.async_call("number", "set_value", {
        "entity_id": "number.brain_engage_delay", "value": 300}, blocking=True)
    assert hass.config_entries.async_entries(DOMAIN)[0].runtime_data.haupt_regler(
        "engage_delay") == 300


ISSUE = "eingaenge_fehlen"
MINSOC_POOL = "input_number.at_poolpumpe_minsoc"


async def test_start_meldet_erst_nach_anlaufzeit(hass, uhr, monkeypatch):
    """10.12.2026: Beim HA-Start kam jedes Mal "Eingänge fehlen" – die
    Quellen waren nur noch nicht da. Gemeldet wird erst nach der Anlaufzeit;
    der Diagnose-Sensor zeigt den echten Stand sofort."""
    monkeypatch.setitem(ZUSTAENDE, MINSOC_POOL, "unavailable")
    await _aufbauen(hass)
    await _zyklus(hass)
    assert hass.states.get("binary_sensor.brain_eingaenge_fehlen").state == "on"
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE) is None
    uhr.t += 61
    await _zyklus(hass)
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE)


async def test_start_quelle_kommt_spaeter_keine_meldung(hass, uhr, monkeypatch):
    monkeypatch.setitem(ZUSTAENDE, MINSOC_POOL, "unavailable")
    await _aufbauen(hass)
    await _zyklus(hass)
    hass.states.async_set(MINSOC_POOL, "30")
    uhr.t += 20
    await _zyklus(hass)
    uhr.t += 61
    await _zyklus(hass)
    assert hass.states.get("binary_sensor.brain_eingaenge_fehlen").state == "off"
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE) is None


async def test_anlaufzeit_zaehlt_ab_ha_gestartet(hass, uhr, monkeypatch):
    """Lädt die Integration, während HA noch startet, beginnt die Uhr erst
    mit EVENT_HOMEASSISTANT_STARTED (Kostal/Solcast brauchen beim Start)."""
    from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
    from homeassistant.core import CoreState

    monkeypatch.setitem(ZUSTAENDE, MINSOC_POOL, "unavailable")
    hass.set_state(CoreState.starting)
    await _aufbauen(hass)
    await _zyklus(hass)
    uhr.t += 500
    await _zyklus(hass)
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE) is None
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    uhr.t += 30
    await _zyklus(hass)
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE) is None
    uhr.t += 31
    await _zyklus(hass)
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE)
