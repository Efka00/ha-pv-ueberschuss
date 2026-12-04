"""Phase 2 gegen echtes Home Assistant: Pool-Pumpe, Pool-Wärmepumpe, Klimas.

Prüft das Verhalten der ersetzten Hands-Automationen:
automation.pool_pumpen_steuerung, automation.pool_warmepumpe_steuerung,
automation.klimaanlagen_ausfuhrung_freigabe_vorwahl_hand.

Lokal:  pip install pytest-homeassistant-custom-component && pytest
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from homeassistant.core import Context
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.pv_ueberschuss.const import ALT_KLIMA_BETRIEBSART, ALT_POOL_LAUFZEIT

from test_phase2 import _aktiv, _einrichten, _sub, _zyklus, uhr  # noqa: F401

PUMPE, HEIZER, TEMP = "switch.pump", "switch.poolheater_switch", "sensor.gw1100a_temperature_1"
KLIMA_WZ, KLIMA_SZ = "climate.klimaanlage", "climate.in2135363"

POOL = {"kennung": "poolpumpe", "typ": "pool_pumpe", "schalter": PUMPE,
        "min_laufzeit": 10, "min_pause": 5, "reset_zeit": "00:06:00",
        "abschaltzeit": "22:00:00", "zwangslauf": HEIZER, "temperatur": TEMP,
        "volumen_l": 7800, "foerderleistung_lh": 3500, "grad_je_umwaelzung": 7,
        "umwaelz_min": 3, "umwaelz_max": 5, "nominal_w": 200}
WP = {"kennung": "poolheizung", "typ": "pool_waermepumpe", "schalter": HEIZER,
      "min_laufzeit": 30, "min_pause": 10, "pumpe": PUMPE,
      "turbo_geraet": "661451388cce4eebf88a", "turbo_dp": 2, "turbo_wert": "turbo",
      "boost_abend_ende": "19:00:00", "boost_morgen_ende": "08:00:00",
      "nominal_w": 1400}
KLIMA = {"typ": "klima", "min_laufzeit": 10, "min_pause": 5,
         "reset_zeit": "00:06:00", "nominal_w": 500}


@pytest.fixture
async def mittag(freezer, hass):
    """12:00 Ortszeit, damit Abschaltzeit und Quota berechenbar sind."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-12-04 11:00:00+00:00")
    return freezer


def _stellen(hass, eid, zustand, vor_min=60):
    """Zustand setzen und last_changed um ``vor_min`` Minuten zurückdatieren."""
    hass.states.async_set(eid, zustand)
    hass.states._states_data[eid].last_changed = (  # noqa: SLF001
        dt_util.utcnow() - timedelta(minutes=vor_min))


async def _dienste(hass):
    """climate- und localtuya-Ersatz (wie switch in _einrichten)."""
    aufrufe = []

    async def hvac(call):
        hass.states.async_set(call.data["entity_id"], call.data["hvac_mode"],
                              context=call.context)

    async def tuya(call):
        aufrufe.append(dict(call.data))

    hass.services.async_register("climate", "set_hvac_mode", hvac)
    hass.services.async_register("localtuya", "set_dp", tuya)
    return aufrufe


async def _modus(hass, kennung, modus):
    await hass.services.async_call("select", "select_option", {
        "entity_id": f"select.brain_{kennung}_modus", "option": modus}, blocking=True)


# ---- Pool-Pumpe ---------------------------------------------------------------

async def test_zwangslauf_auch_ohne_brain_aktiv(hass, uhr, mittag):
    _stellen(hass, PUMPE, "off", vor_min=1)       # Mindestpause noch nicht um
    _stellen(hass, HEIZER, "off")
    hass.states.async_set(TEMP, "20")
    await _einrichten(hass, _sub("Poolpumpe", POOL))
    await _modus(hass, "poolpumpe", "Manuell")
    hass.states.async_set(HEIZER, "on")           # Wärmepumpe springt an
    await hass.async_block_till_done()
    assert hass.states.get(PUMPE).state == "on"


async def test_quota_fallback_ohne_ueberschuss(hass, uhr, mittag):
    _stellen(hass, PUMPE, "off")
    _stellen(hass, HEIZER, "off")
    hass.states.async_set(TEMP, "-5.9")           # Soll 6,7 h
    await _einrichten(hass, _sub("Poolpumpe", POOL))
    await _modus(hass, "poolpumpe", "Automatik")
    await _aktiv(hass)
    assert hass.states.get("sensor.brain_poolpumpe_quota_soll").state == "6.7"
    await _zyklus(hass, "0")
    assert hass.states.get("binary_sensor.brain_poolpumpe_quota_fallback").state == "off"
    assert hass.states.get(PUMPE).state == "off"
    mittag.move_to("2026-12-04 14:30:00+00:00")   # 15:30, noch 6,5 h bis 22 Uhr
    uhr.t += 30
    await _zyklus(hass)
    assert hass.states.get("binary_sensor.brain_poolpumpe_quota_fallback").state == "on"
    assert hass.states.get(PUMPE).state == "on"


async def test_abschaltzeit_sofort_aus(hass, uhr, mittag):
    _stellen(hass, PUMPE, "on", vor_min=1)        # Mindestlaufzeit nicht um
    _stellen(hass, HEIZER, "off")
    hass.states.async_set(TEMP, "-5.9")
    hass.states.async_set(ALT_POOL_LAUFZEIT, "9")  # Quota erfüllt
    await _einrichten(hass, _sub("Poolpumpe", POOL))
    await _modus(hass, "poolpumpe", "Automatik")
    await _aktiv(hass)
    mittag.move_to("2026-12-04 21:05:00+00:00")   # 22:05
    uhr.t += 30
    await _zyklus(hass, "1000")
    assert hass.states.get(PUMPE).state == "off"


async def test_laufzeit_zaehlt_und_startet_mit_altem_helfer(hass, uhr, mittag):
    _stellen(hass, PUMPE, "on")
    _stellen(hass, HEIZER, "off")
    hass.states.async_set(ALT_POOL_LAUFZEIT, "2.5")
    await _einrichten(hass, _sub("Poolpumpe", POOL))
    assert float(hass.states.get("sensor.brain_poolpumpe_laufzeit_heute").state) == 2.5
    mittag.tick(timedelta(hours=1))
    await _zyklus(hass)
    assert float(hass.states.get("sensor.brain_poolpumpe_laufzeit_heute").state) == 3.5
    hass.states.async_set(PUMPE, "off")
    mittag.tick(timedelta(hours=1))
    await _zyklus(hass)
    assert float(hass.states.get("sensor.brain_poolpumpe_laufzeit_heute").state) == 3.5


# ---- Pool-Wärmepumpe ------------------------------------------------------------

async def test_boost_heizt_auch_im_modus_aus_und_turbo(hass, uhr, mittag):
    _stellen(hass, HEIZER, "off")
    _stellen(hass, PUMPE, "on")
    await _einrichten(hass, _sub("Poolheizung", WP))
    aufrufe = await _dienste(hass)
    await _modus(hass, "poolheizung", "Aus")
    await _aktiv(hass)
    await hass.services.async_call("switch", "turn_on", {
        "entity_id": "switch.brain_poolheizung_boost_abend"}, blocking=False)
    # switch.turn_on ist im Test ersetzt -> Regler direkt setzen
    hass.config_entries.async_entries("pv_ueberschuss")[0].runtime_data.regler_setzen(
        hass.config_entries.async_entries("pv_ueberschuss")[0].runtime_data.last_von("poolheizung"),
        "boost_abend", True)
    await hass.async_block_till_done()
    assert hass.states.get(HEIZER).state == "on"
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=31))
    await hass.async_block_till_done()
    assert aufrufe == [{"device_id": "661451388cce4eebf88a", "dp": 2, "value": "turbo"}]


async def test_trockenlauf_schutz(hass, uhr, mittag):
    _stellen(hass, HEIZER, "on", vor_min=5)
    _stellen(hass, PUMPE, "off", vor_min=5)       # Pumpe bestätigt aus
    await _einrichten(hass, _sub("Poolheizung", WP))
    await _modus(hass, "poolheizung", "Manuell")
    await _zyklus(hass)                           # Brain nicht aktiv: nur Schutz
    assert hass.states.get(HEIZER).state == "off"


async def test_kein_start_wenn_pumpe_weg_und_zuletzt_aus(hass, uhr, mittag):
    _stellen(hass, HEIZER, "off")
    _stellen(hass, PUMPE, "off")
    entry = await _einrichten(hass, _sub("Poolheizung", WP))
    await _modus(hass, "poolheizung", "Aus")
    hass.states.async_set(PUMPE, "unavailable")
    brain = entry.runtime_data
    brain.regler_setzen(brain.last_von("poolheizung"), "boost_morgen", True)
    await _aktiv(hass)
    await _zyklus(hass)
    assert hass.states.get(HEIZER).state == "off"


async def test_boost_endet_zur_endzeit(hass, uhr, mittag):
    _stellen(hass, HEIZER, "off")
    _stellen(hass, PUMPE, "on")
    entry = await _einrichten(hass, _sub("Poolheizung", WP))
    brain = entry.runtime_data
    brain.regler_setzen(brain.last_von("poolheizung"), "boost_abend", True)
    mittag.move_to("2026-12-04 18:00:00+00:00")   # 19:00
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("switch.brain_poolheizung_boost_abend").state == "off"


# ---- Klimas -----------------------------------------------------------------

def _klimas():
    return (_sub("Klima Wohnzimmer", {**KLIMA, "kennung": "klima_wohnzimmer",
                                      "klima": KLIMA_WZ}),
            _sub("Klima Schlafzimmer", {**KLIMA, "kennung": "klima_schlafzimmer",
                                        "klima": KLIMA_SZ, "nur_kuehlen": True}))


async def test_klima_folgt_betriebsart_schlafzimmer_kuehlt(hass, uhr, mittag):
    _stellen(hass, KLIMA_WZ, "off")
    _stellen(hass, KLIMA_SZ, "off")
    hass.states.async_set(ALT_KLIMA_BETRIEBSART, "Heizbetrieb")
    await _einrichten(hass, *_klimas())
    await _dienste(hass)
    assert hass.states.get("select.brain_klima_betriebsart").state == "Heizbetrieb"
    for k in ("klima_wohnzimmer", "klima_schlafzimmer"):
        await _modus(hass, k, "Automatik")
    await _aktiv(hass)
    for _ in range(3):                            # höchstens eine Last je Zyklus
        uhr.t += 30
        await _zyklus(hass, "5000")
    assert hass.states.get(KLIMA_WZ).state == "heat"
    assert hass.states.get(KLIMA_SZ).state == "cool"
    # Betriebsart umstellen: laufende Anlage folgt
    await hass.services.async_call("select", "select_option", {
        "entity_id": "select.brain_klima_betriebsart", "option": "Kühlbetrieb"},
        blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(KLIMA_WZ).state == "cool"


async def test_klima_hand_nur_wenn_nicht_ziel(hass, uhr, mittag):
    _stellen(hass, KLIMA_WZ, "off")
    _stellen(hass, KLIMA_SZ, "off")
    await _einrichten(hass, *_klimas())
    await _dienste(hass)
    await _modus(hass, "klima_wohnzimmer", "Automatik")
    # Kein Überschuss: Ziel off. Zustand "off" ohne eigenen Context (MELCloud-
    # Poll) ist kein Handeingriff, "heat" von Hand schon.
    hass.states.async_set(KLIMA_WZ, "off", {"x": 1}, context=Context())
    await hass.async_block_till_done()
    assert hass.states.get("select.brain_klima_wohnzimmer_modus").state == "Automatik"
    hass.states.async_set(KLIMA_WZ, "heat", context=Context())
    await hass.async_block_till_done()
    assert hass.states.get("select.brain_klima_wohnzimmer_modus").state == "Manuell"


async def test_klima_modus_aus_schaltet_ab(hass, uhr, mittag):
    _stellen(hass, KLIMA_WZ, "cool", vor_min=30)
    _stellen(hass, KLIMA_SZ, "off")
    await _einrichten(hass, *_klimas())
    await _dienste(hass)
    await _modus(hass, "klima_wohnzimmer", "Aus")
    await _aktiv(hass)
    await _zyklus(hass)
    assert hass.states.get(KLIMA_WZ).state == "off"


# ---- Modus Deaktiviert ------------------------------------------------------

async def test_deaktiviert_pumpe_wird_nicht_angefasst(hass, uhr, mittag):
    """Winter: Pumpe abgebaut, Steckdose versorgt die Lichterkette."""
    _stellen(hass, PUMPE, "on")
    _stellen(hass, HEIZER, "off")
    hass.states.async_set(TEMP, "-5.9")
    entry = await _einrichten(hass, _sub("Poolpumpe", POOL))
    await _modus(hass, "poolpumpe", "Deaktiviert")
    await _aktiv(hass)
    mittag.move_to("2026-12-04 21:05:00+00:00")   # nach 22 Uhr
    uhr.t += 30
    await _zyklus(hass, "0")
    assert hass.states.get(PUMPE).state == "on"   # keine Abschaltung
    assert hass.states.get("binary_sensor.brain_poolpumpe_quota_fallback").state == "unknown"
    # Handschalten (Weihnachts-Automation) -> kein Wechsel auf Manuell
    hass.states.async_set(PUMPE, "off", context=Context())
    hass.states.async_set(HEIZER, "on")           # auch kein Zwangslauf
    await hass.async_block_till_done()
    assert hass.states.get(PUMPE).state == "off"
    assert hass.states.get("select.brain_poolpumpe_modus").state == "Deaktiviert"
    # Täglicher Reset lässt Deaktiviert stehen
    aktor = entry.runtime_data.aktoren["poolpumpe"]
    aktor._reset(None)
    await hass.async_block_till_done()
    assert hass.states.get("select.brain_poolpumpe_modus").state == "Deaktiviert"
    assert hass.states.get("sensor.brain_poolpumpe").attributes["grund"] == \
        "Modus = Deaktiviert (nicht Automatik)"


async def test_deaktiviert_wp_ohne_trockenlauf_schutz_und_boost(hass, uhr, mittag):
    _stellen(hass, HEIZER, "on", vor_min=5)
    _stellen(hass, PUMPE, "off", vor_min=5)
    entry = await _einrichten(hass, _sub("Poolheizung", WP))
    await _modus(hass, "poolheizung", "Deaktiviert")
    brain = entry.runtime_data
    brain.regler_setzen(brain.last_von("poolheizung"), "boost_abend", True)
    await _zyklus(hass)                           # Brain aus: nur Schutz
    await _aktiv(hass)
    uhr.t += 30
    await _zyklus(hass)
    assert hass.states.get(HEIZER).state == "on"


async def test_deaktiviert_klima_bleibt_wie_sie_ist(hass, uhr, mittag):
    _stellen(hass, KLIMA_WZ, "heat", vor_min=30)
    _stellen(hass, KLIMA_SZ, "off")
    await _einrichten(hass, *_klimas())
    await _dienste(hass)
    await _modus(hass, "klima_wohnzimmer", "Deaktiviert")
    await _aktiv(hass)
    await _zyklus(hass)
    assert hass.states.get(KLIMA_WZ).state == "heat"


# ---- Startzeit und Tagesmax als feste Werte (0.4.2) ---------------------------

async def test_feste_startzeit_sperrt(hass, uhr, mittag):
    _stellen(hass, KLIMA_WZ, "off")
    await _einrichten(hass, _sub("Klima Wohnzimmer", {
        **KLIMA, "kennung": "klima_wohnzimmer", "klima": KLIMA_WZ,
        "startzeit": "13:00:00", "min_tagesmax": 23}))
    await _zyklus(hass, "5000")                   # 12:00 Ortszeit
    assert hass.states.get("sensor.brain_klima_wohnzimmer").attributes["grund"] == \
        "Startzeit noch nicht erreicht (ab 13:00)"


async def test_fester_tagesmax_sperrt(hass, uhr, mittag):
    _stellen(hass, KLIMA_WZ, "off")
    await _einrichten(hass, _sub("Klima Wohnzimmer", {
        **KLIMA, "kennung": "klima_wohnzimmer", "klima": KLIMA_WZ,
        "startzeit": "08:00:00", "min_tagesmax": 30}))
    await _zyklus(hass, "5000")                   # Prognose 28 °C
    assert hass.states.get("sensor.brain_klima_wohnzimmer").attributes["grund"] == \
        "zu kuehl: Tagesmax 28.0 C < 30.0 C"


async def test_alter_helfer_verweis_wird_noch_gelesen(hass, uhr, mittag):
    """Übergang: Subentry vor 0.4.2 nennt noch die Helfer."""
    _stellen(hass, KLIMA_WZ, "off")
    hass.states.async_set("input_datetime.brain_klima_startzeit", "13:00:00")
    hass.states.async_set("input_number.brain_klima_min_tagesmax", "23")
    await _einrichten(hass, _sub("Klima Wohnzimmer", {
        **KLIMA, "kennung": "klima_wohnzimmer", "klima": KLIMA_WZ,
        "startzeit": "input_datetime.brain_klima_startzeit",
        "min_tagesmax": "input_number.brain_klima_min_tagesmax"}))
    await _zyklus(hass, "5000")
    assert hass.states.get("sensor.brain_klima_wohnzimmer").attributes["grund"] == \
        "Startzeit noch nicht erreicht (ab 13:00)"
