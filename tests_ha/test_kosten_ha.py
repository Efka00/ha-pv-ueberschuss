"""Kosten gegen echtes Home Assistant: Startwerte aus den Altsystemen,
Buchung je Zyklus, Tarif, Akku-Einkaufspreis, Ladungen, Tageswechsel.
Die Rechnung selbst testet tests/test_kosten.py.

Version 0.3.0

Changelog:
    0.1.0  2026-12-18  Erste Fassung (Kosten in der Integration, 1.2.0).
    0.2.0  2026-12-21  Autarkie (1.3.0): Netzladung macht den Akkustrom nicht
                       autark, PV-Ladung schon; Eigenverbrauch, Energiezähler.
    0.3.0  2026-12-23  Ausfall einer Nebenanlage (1.3.1): Kosten laufen mit
                       0 W für sie weiter; fehlt das Dach, wird wie bisher
                       nichts gebucht. WARUM: Am 23.12. fehlten 2,7 h, weil die
                       Steckdose am Spielhaus immer wieder offline war.
"""

from __future__ import annotations

import pytest

from homeassistant.components import persistent_notification

from custom_components.pv_ueberschuss.const import (
    AKKU_QUELLEN, BILANZ_QUELLEN, KOSTEN_QUELLEN, NETZ_QUELLEN, PV_ZUSATZ_STANDARD)
from altquellen import QUELLEN

import test_wallbox_ha
from test_wallbox_ha import GOE, STECKT, _einrichten, _zyklus, uhr  # noqa: F401

PREIS = KOSTEN_QUELLEN["strompreis"]
NETZ = NETZ_QUELLEN["netz_bezug"]
AKKU = AKKU_QUELLEN["akku_leistung"]
DACH = BILANZ_QUELLEN["pv_ist"]
NRG = GOE["leistung"]
SLOTS = [{"name": "GO", "rate": "17.2074"}, {"name": "STANDARD", "rate": "27.2153"}]


@pytest.fixture
async def berlin(hass, freezer):
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-12-18T02:00:00+01:00")
    return freezer


def _preis(hass, slot="GO"):
    rate = {"GO": "0.172074", "STANDARD": "0.272153"}[slot]
    hass.states.async_set(PREIS, rate, {"unit_of_measurement": "€/kWh",
                                        "active_timeslot": slot, "timeslots": SLOTS})


def _messung(monkeypatch, pv=0, netz=0, einsp=0, akku=0, wallbox=0, steckt="on"):
    werte = {DACH: pv, NETZ: netz, QUELLEN["einspeisung"]: einsp, AKKU: akku,
             NRG: wallbox, **{z: 0 for z in PV_ZUSATZ_STANDARD}}
    for eid, w in werte.items():
        monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, eid, str(w))
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, STECKT, steckt)


def _setzen(hass, **werte):
    namen = {"pv": DACH, "netz": NETZ, "einsp": QUELLEN["einspeisung"], "akku": AKKU,
             "wallbox": NRG}
    for k, w in werte.items():
        hass.states.async_set(namen[k], str(w))


def _wert(hass, eid):
    return float(hass.states.get(eid).state)


async def test_startwerte_aus_den_altsystemen(hass, uhr, berlin, monkeypatch):
    alt = {
        "sensor.stromkosten_gesamt_taeglich": "10.17",
        "sensor.netzbezug_gesamt_taeglich_nacht": "59.08",
        "sensor.netzbezug_gesamt_taeglich_tag": "1.5",
        "sensor.stromkosten_auto_monatlich": "80.5",
        "sensor.stromkosten_haus_jaehrlich": "300",
        "sensor.realpreis_kosten_auto": "70.366",
        "sensor.realpreis_kosten_haus": "70.149",
        "input_number.realpreis_akku_einkaufspreis": "19.354",
        "input_number.realpreis_einspeiseverguetung": "7.5",
        "input_text.ev_ladekosten_letzte_session": "4.20 € · 21.5 kWh",
    }
    for eid, w in alt.items():
        monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, eid, w)
    _messung(monkeypatch)
    await _einrichten(hass, GOE)
    assert _wert(hass, "sensor.brain_netzkosten_gesamt_tag") == 10.17
    a = hass.states.get("sensor.brain_netzkosten_gesamt_tag").attributes
    assert (a["kwh_nacht"], a["kwh_tag"], a["kwh"]) == (59.08, 1.5, 60.58)
    assert a["last_reset"] == "2026-12-18T00:00:00+01:00"             # Mitternacht Berlin
    assert _wert(hass, "sensor.brain_netzkosten_auto_monat") == 80.5
    assert _wert(hass, "sensor.brain_netzkosten_haus_jahr") == 300
    assert _wert(hass, "sensor.brain_realkosten_auto") == 70.366
    assert _wert(hass, "sensor.brain_realkosten_gesamt") == pytest.approx(140.515)
    assert _wert(hass, "sensor.brain_akku_einkaufspreis") == 19.354
    assert _wert(hass, "number.brain_einspeiseverguetung") == 7.5
    letzte = hass.states.get("sensor.brain_wallbox_letzte_ladung")
    assert (float(letzte.state), letzte.attributes["kwh"]) == (4.2, 21.5)
    # Ohne Recorder (Test): Realkosten je Zeitraum beginnen bei 0
    assert _wert(hass, "sensor.brain_realkosten_auto_tag") == 0
    # Gruppen nur, wo es Lasten gibt
    assert hass.states.get("sensor.brain_netzkosten_klima_tag") is None


async def test_nachts_laedt_das_auto_aus_dem_netz(hass, uhr, berlin, monkeypatch):
    """GO-Tarif: 3 kW Auto, 0,5 kW Haus, 2 kW Netzladung des Hausakkus."""
    _messung(monkeypatch, netz=5500, akku=-2000, wallbox=3000)
    await _einrichten(hass, GOE)
    _preis(hass, "GO")
    await _zyklus(hass, uhr)                       # Moment steht
    for _ in range(4):                             # 4 × 30 s = 2 min
        await _zyklus(hass, uhr)
    h = 120 / 3600
    auto = hass.states.get("sensor.brain_netzkosten_auto_tag")
    assert auto.attributes["kwh_nacht"] == pytest.approx(3 * h, abs=0.006)
    assert auto.attributes["kwh_tag"] == 0
    haus = hass.states.get("sensor.brain_netzkosten_haus_tag").attributes
    assert haus["kwh_nacht"] == pytest.approx(2.5 * h, abs=0.006)
    assert haus["kwh_davon_in_den_akku"] == pytest.approx(2 * h, abs=0.006)
    gesamt = hass.states.get("sensor.brain_netzkosten_gesamt_tag").attributes
    assert gesamt["kwh_nacht"] == pytest.approx(5.5 * h, abs=0.006)
    rate = hass.states.get("sensor.brain_kostenrate_gesamt")
    assert rate.attributes["tarif"] == "nacht"
    assert rate.attributes["netz_eur_h"] == pytest.approx(5.5 * 0.172074, abs=0.006)
    assert _wert(hass, "sensor.brain_kostenrate_auto") == pytest.approx(3 * 0.172074, abs=0.006)
    # Laufende Ladung
    ladung = hass.states.get("sensor.brain_wallbox_ladekosten")
    assert ladung.attributes["kwh_nacht"] == pytest.approx(3 * h, abs=0.006)
    assert float(ladung.state) == pytest.approx(3 * h * 0.172074, abs=0.01)


async def test_akku_einkaufspreis_sinkt_bei_billiger_netzladung(hass, uhr, berlin, monkeypatch):
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE,
                        "input_number.realpreis_akku_einkaufspreis", "30")
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, QUELLEN["soc"], "50")
    _messung(monkeypatch, netz=3000, akku=-3000)
    await _einrichten(hass, GOE)
    _preis(hass, "GO")
    await _zyklus(hass, uhr)
    for _ in range(10):
        await _zyklus(hass, uhr)
    preis = _wert(hass, "sensor.brain_akku_einkaufspreis")
    assert 17.2 < preis < 30


async def test_pv_kostet_die_einspeiseverguetung(hass, uhr, berlin, monkeypatch):
    berlin.move_to("2026-12-18T12:00:00+01:00")
    _messung(monkeypatch, pv=4000, einsp=1000, wallbox=2000)
    await _einrichten(hass, GOE)
    _preis(hass, "STANDARD")
    await _zyklus(hass, uhr)
    for _ in range(4):
        await _zyklus(hass, uhr)
    h = 120 / 3600
    assert _wert(hass, "sensor.brain_netzkosten_auto_tag") == 0
    real = hass.states.get("sensor.brain_realkosten_auto_tag")
    assert real.attributes["kwh_pv"] == pytest.approx(2 * h, abs=0.006)
    assert float(real.state) == pytest.approx(2 * h * 0.08, abs=0.01)
    assert hass.states.get("sensor.brain_kostenrate_gesamt").attributes["tarif"] == "tag"


async def test_ausstecken_beendet_die_ladung(hass, uhr, berlin, monkeypatch):
    _messung(monkeypatch, netz=11000, wallbox=11000)
    await _einrichten(hass, GOE)
    _preis(hass, "GO")
    await _zyklus(hass, uhr)
    for _ in range(4):
        await _zyklus(hass, uhr)
    _setzen(hass, netz=0, wallbox=0)
    hass.states.async_set(STECKT, "off")
    await _zyklus(hass, uhr)
    letzte = hass.states.get("sensor.brain_wallbox_letzte_ladung")
    assert letzte.attributes["kwh_nacht"] == pytest.approx(11 * 120 / 3600, abs=0.006)
    assert "ende" in letzte.attributes
    assert float(hass.states.get("sensor.brain_wallbox_ladekosten").state) == 0
    meldungen = persistent_notification._async_get_or_create_notifications(hass)
    assert "pv_ueberschuss_ladekosten_wallbox" in meldungen


async def test_ohne_strompreis_wird_nicht_gebucht(hass, uhr, berlin, monkeypatch):
    _messung(monkeypatch, netz=2000)
    await _einrichten(hass, GOE)                   # Octopus-Sensor fehlt
    for _ in range(4):
        await _zyklus(hass, uhr)
    assert _wert(hass, "sensor.brain_netzkosten_gesamt_tag") == 0
    stand = hass.states.get("sensor.brain_kostenrate_gesamt").attributes["stand"]
    assert "Strompreis fehlt" in stand


async def test_tageswechsel_setzt_tag_zurueck(hass, uhr, berlin, monkeypatch):
    berlin.move_to("2026-12-18T23:58:00+01:00")
    _messung(monkeypatch, netz=6000)
    await _einrichten(hass, GOE)
    _preis(hass, "STANDARD")
    for _ in range(4):                             # 3 × 30 s gebucht
        await _zyklus(hass, uhr)
    kwh = hass.states.get("sensor.brain_netzkosten_gesamt_tag").attributes["kwh"]
    assert kwh == pytest.approx(6 * 90 / 3600, abs=0.006)
    berlin.move_to("2026-12-19T00:00:30+01:00")
    await _zyklus(hass, uhr)                       # 30 s über Mitternacht: neuer Tag
    neu = hass.states.get("sensor.brain_netzkosten_gesamt_tag")
    assert neu.attributes["kwh"] == pytest.approx(6 * 30 / 3600, abs=0.006)
    assert neu.attributes["last_reset"] == "2026-12-19T00:00:00+01:00"
    monat = hass.states.get("sensor.brain_netzkosten_gesamt_monat").attributes["kwh"]
    assert monat == pytest.approx(6 * 120 / 3600, abs=0.006)


async def test_realkosten_je_zeitraum_aus_der_statistik(hass, uhr, berlin, monkeypatch):
    """Änderung von sensor.realpreis_kosten_* seit Beginn von Tag/Monat/Jahr."""
    from homeassistant.components import recorder
    from homeassistant.components.recorder import statistics
    from homeassistant.util import dt as dt_util

    class Recorder:
        async def async_add_executor_job(self, f, *a):
            return f(*a)

    beginne = {}

    def aenderung(_hass, start, _ende, eid, _typen, _einheiten):
        beginne[dt_util.as_local(start).isoformat()] = True
        tage = (dt_util.now() - start).days
        return {"change": {"sensor.realpreis_kosten_auto": 0.5,
                           "sensor.realpreis_kosten_pool": 0.1}.get(eid, 0.0) * (tage + 1)}

    monkeypatch.setattr(recorder, "get_instance", lambda _hass: Recorder())
    monkeypatch.setattr(statistics, "statistic_during_period", aenderung)
    hass.config.components.add("recorder")
    _messung(monkeypatch)
    await _einrichten(hass, GOE)
    assert set(beginne) == {"2026-12-18T00:00:00+01:00", "2026-12-01T00:00:00+01:00",
                            "2026-01-01T00:00:00+01:00"}
    assert _wert(hass, "sensor.brain_realkosten_auto_tag") == 0.5
    assert _wert(hass, "sensor.brain_realkosten_auto_monat") == 9.0      # 18 Tage
    # Pool hat hier keine Last (kein Sensor), zählt aber in Gesamt
    assert _wert(hass, "sensor.brain_realkosten_gesamt_tag") == pytest.approx(0.6)


async def test_autarkie_akkustrom_aus_netzladung_zaehlt_nicht(hass, uhr, berlin, monkeypatch):
    """Nachts lädt der Akku aus dem Netz, morgens deckt er das Haus: Kostal
    sähe 100 % autark, richtig ist 0 %. Danach PV-Ladung hebt den Anteil."""
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, QUELLEN["soc"], "10")
    _messung(monkeypatch, netz=3000, akku=-3000)     # Netzladung 3 kW
    await _einrichten(hass, GOE)
    _preis(hass, "GO")
    for _ in range(5):
        await _zyklus(hass, uhr)
    assert _wert(hass, "sensor.brain_akku_pv_anteil") == 0
    # Morgens: Haus 1 kW nur aus dem Akku
    _setzen(hass, netz=0, akku=1000)
    for _ in range(5):
        await _zyklus(hass, uhr)
    autarkie = hass.states.get("sensor.brain_autarkie_tag")
    assert float(autarkie.state) == 0
    assert autarkie.attributes["wie_kostal"] == 100
    assert autarkie.attributes["haus"] == 0
    # 4–5 Schritte zu 30 s (die Änderung der Quellen stößt einen Zyklus an)
    assert autarkie.attributes["kwh_verbrauch"] == pytest.approx(4.5 * 30 / 3600, abs=0.01)
    # Mittag: PV 4 kW, 1 kW Haus, 2 kW in den Akku, 1 kW eingespeist
    _setzen(hass, pv=4000, akku=-2000, einsp=1000)
    for _ in range(20):
        await _zyklus(hass, uhr)
    assert _wert(hass, "sensor.brain_akku_pv_anteil") > 0
    assert 0 < _wert(hass, "sensor.brain_autarkie_tag") < 100
    eigen = hass.states.get("sensor.brain_eigenverbrauch_tag")
    assert float(eigen.state) == pytest.approx(75, abs=1)
    assert _wert(hass, "sensor.brain_energie_verbrauch") == pytest.approx(
        hass.states.get("sensor.brain_autarkie_tag").attributes["kwh_verbrauch"], abs=0.01)
    assert "seit" not in autarkie.attributes          # Tag begann mit der Zählung
    assert hass.states.get("sensor.brain_autarkie_monat").attributes["seit"] == "2026-12-18"


async def test_nebenanlage_offline_haelt_die_kosten_nicht_an(hass, uhr, berlin, monkeypatch):
    """23.12.2026: Die Steckdose am Spielhaus war abends immer wieder offline.
    Kosten und Verbrauch laufen weiter, die Anlage zählt so lange als 0 W."""
    carport, spielhaus = PV_ZUSATZ_STANDARD
    _messung(monkeypatch, netz=6000)
    await _einrichten(hass, GOE)
    _preis(hass, "GO")
    await _zyklus(hass, uhr)
    hass.states.async_set(spielhaus, "unavailable")
    for _ in range(4):                             # Karenz (60 s) sicher vorbei
        await _zyklus(hass, uhr)
    vorher = hass.states.get("sensor.brain_netzkosten_gesamt_tag").attributes["kwh"]
    verbrauch = _wert(hass, "sensor.brain_energie_verbrauch")
    for _ in range(10):                            # 10 × 30 s = 5 min
        await _zyklus(hass, uhr)
    erwartet = 6 * 300 / 3600
    nachher = hass.states.get("sensor.brain_netzkosten_gesamt_tag").attributes["kwh"]
    assert nachher - vorher == pytest.approx(erwartet, abs=0.011)
    assert _wert(hass, "sensor.brain_energie_verbrauch") - verbrauch == pytest.approx(
        erwartet, abs=0.011)
    # Der Ausfall bleibt sichtbar
    stand = hass.states.get("sensor.brain_kostenrate_gesamt").attributes["stand"]
    assert stand == f"rechnet ohne {spielhaus} (zählt als 0 W)"
    # Für die Prognose bleibt die Summe unbekannt: Sie darf keine zu kleine lernen
    assert hass.states.get("sensor.brain_pv_leistung").state == "unknown"
    # Der Carport zählt weiter
    hass.states.async_set(carport, "500")
    for _ in range(10):                            # 9–10 Schritte zu 30 s
        await _zyklus(hass, uhr)
    erzeugt = hass.states.get("sensor.brain_eigenverbrauch_tag").attributes["kwh_pv_erzeugt"]
    assert erzeugt == pytest.approx(0.5 * 300 / 3600, abs=0.011)
    # Wieder da: ganz normal
    hass.states.async_set(spielhaus, "0")
    await _zyklus(hass, uhr)
    stand = hass.states.get("sensor.brain_kostenrate_gesamt").attributes["stand"]
    assert stand == "rechnet"


async def test_dach_offline_bucht_weiter_nichts(hass, uhr, berlin, monkeypatch):
    """Ohne den Wechselrichter fehlt der größte Teil: lieber eine Lücke."""
    _messung(monkeypatch, netz=6000)
    await _einrichten(hass, GOE)
    _preis(hass, "GO")
    await _zyklus(hass, uhr)
    hass.states.async_set(DACH, "unavailable")
    for _ in range(4):
        await _zyklus(hass, uhr)
    vorher = hass.states.get("sensor.brain_netzkosten_gesamt_tag").attributes["kwh"]
    for _ in range(4):
        await _zyklus(hass, uhr)
    assert hass.states.get(
        "sensor.brain_netzkosten_gesamt_tag").attributes["kwh"] == vorher
    stand = hass.states.get("sensor.brain_kostenrate_gesamt").attributes["stand"]
    assert "PV fehlt" in stand
