"""Tagesbilanz gegen echtes Home Assistant: lernen, kalibrieren, Startwerte,
Sensoren. Die Rechnung selbst testet tests/test_prognose.py.

Lokal:  pip install pytest-homeassistant-custom-component && pytest
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from custom_components.pv_ueberschuss import prognose as pg
from custom_components.pv_ueberschuss import pvlernen as pl
from altquellen import QUELLEN

import test_wallbox_ha
from test_wallbox_ha import GOE, _einrichten, uhr  # noqa: F401

# PV_IST = Standard "PV-Erzeugung Dach" seit 1.0.2 (nur Dach, DC-Eingang)
VERBRAUCH, PV_IST = "sensor.hausleistung_basis", "sensor.plenticore_sum_power_of_all_pv_dc_inputs"
CARPORT, SPIELHAUS = "sensor.au_cp_solarmodul_power", "sensor.au_gt_steckdose_power"
HAUS = "sensor.haus_eigenbedarf"
# Open-Meteo Solar Forecast je Anlage (Standard seit 1.0.0)
DACH_HEUTE = "sensor.pv_dach_energy_production_today"
NEBEN_HEUTE = ("sensor.pv_carport_energy_production_today",
               "sensor.pv_spielhaus_energy_production_today")


def _wh(tag: str, werte: dict[int, float]) -> dict:
    """Attribute wie Open-Meteo: wh_period in Wh je Stunde."""
    return {"wh_period": {f"{tag}T{h:02d}:00:00+01:00": k * 1000 for h, k in werte.items()}}


def _prognose(hass, werte: dict[int, float], tag: str = "2026-12-10", neben: float = 0.0):
    """Dach mit ``werte`` (kWh je Stunde), Carport/Spielhaus mit ``neben``
    kWh ohne eigene Stundenwerte (verteilt mit der Dach-Form)."""
    hass.states.async_set(DACH_HEUTE, str(sum(werte.values())), _wh(tag, werte))
    for eid in NEBEN_HEUTE:
        hass.states.async_set(eid, str(neben / 2), {})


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
    assert not bilanz._daten.get("startwerte_v5")          # nächster Start versucht es wieder


async def test_spielraum_sensoren(hass, uhr, berlin, monkeypatch):
    berlin.move_to("2026-12-10T12:00:00+01:00")
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, QUELLEN["soc"], "50")
    entry = await _einrichten(hass, GOE)
    _prognose(hass, STUNDEN)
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
    assert hass.states.get("sensor.brain_akku_voll_um").attributes["stand"] == "wird voll um 13:49"  # Ortszeit
    # Lernschicht noch roh: Korrektur und Fehler leer, "stand" sagt warum
    vertrauen = hass.states.get("sensor.brain_pv_vertrauen")
    assert vertrauen.state == "unknown"
    assert vertrauen.attributes["stand"].startswith("keine Korrektur, die Prognose gilt roh")
    assert hass.states.get("sensor.brain_pv_fehler").attributes["stand"].startswith("noch kein Fehler")
    # Verbleibende Energie: 6,4 kWh im Akku + 10 kWh PV-Rest
    assert float(hass.states.get("sensor.brain_verbleibende_energie").state) == pytest.approx(16.4)
    heute = hass.states.get("sensor.brain_pv_prognose_heute")
    assert float(heute.state) == pytest.approx(10.0)
    assert heute.attributes["roh"] == pytest.approx(10.0)


async def test_ohne_prognose_kein_spielraum(hass, uhr, berlin):
    entry = await _einrichten(hass, GOE)
    entry.runtime_data.bilanz.messen(_zeit(hass, "2026-12-10T12:00:00+01:00"), 5000.0)
    await test_wallbox_ha._zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_spielraum_heute").state == "unknown"


# ---- Lernende PV-Korrektur (0.11.0) ------------------------------------------------

STUNDEN = {12: 4.0, 13: 4.0, 14: 2.0}


async def test_stunde_bringt_pv_ist_und_ausgabe_ins_archiv(hass, uhr, berlin, monkeypatch):
    """PV-Ist = Dach + Nebenanlagen (seit 0.15.0); nachts negative
    Werte (Eigenverbrauch des Wechselrichters) zählen als 0."""
    berlin.move_to("2026-12-10T10:30:00+01:00")
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, PV_IST, "400")
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, CARPORT, "200")
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, SPIELHAUS, "-10")
    entry = await _einrichten(hass, GOE)
    await test_wallbox_ha._zyklus(hass, uhr)
    assert entry.runtime_data.pv_leistung == 600
    assert hass.states.get("sensor.brain_pv_leistung").state == "600"
    _prognose(hass, STUNDEN)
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


async def test_lernstand_haengt_an_den_prognose_quellen(hass, uhr, berlin, monkeypatch):
    """Erster Start: Quellen gemerkt, Archiv verworfen; danach nur
    Startwerte ab PV_NEUSTART."""
    from custom_components.pv_ueberschuss import tagesbilanz as tb
    monkeypatch.setattr(tb, "PV_NEUSTART", "2026-12-08")
    berlin.move_to("2026-12-10T12:00:00+01:00")
    entry = await _einrichten(hass, GOE)
    bilanz = entry.runtime_data.bilanz
    quellen = bilanz._daten["lern_quellen"]
    assert DACH_HEUTE in quellen["prognose"]
    assert "sensor.pv_dach_energy_production_tomorrow" in quellen["prognose"]
    assert quellen["ist"] == sorted([PV_IST, CARPORT, SPIELHAUS])
    assert "startwerte_v5" not in bilanz._daten               # Recorder neu laden
    pv_ist = [(_zeit(hass, f"2026-12-0{t}T10:00:00+01:00"), 0.3) for t in range(1, 10)]

    async def verlauf():
        return [], pv_ist, []
    monkeypatch.setattr(bilanz, "_verlauf_laden", verlauf)
    await bilanz._startwerte()
    assert sorted(bilanz.archiv.ist) == ["2026-12-08T10:00:00", "2026-12-09T10:00:00"]


async def test_neues_pv_ist_baut_das_archiv_neu(hass, uhr, berlin, monkeypatch):
    """1.0.2: Wird "PV-Erzeugung Dach" umgestellt (bis 1.0.1 zählte eine
    Summe die Nebenanlagen doppelt), wird das Archiv verworfen und aus dem
    Recorder neu gefüllt. Der Verbrauch (Profil) bleibt. Ebenso wirft der
    erste Start mit 1.0.2 einen Lernstand von 1.0.1 ("prognose_quellen")
    einmal weg."""
    from custom_components.pv_ueberschuss import tagesbilanz as tb
    monkeypatch.setattr(tb, "PV_NEUSTART", "2026-12-08")
    berlin.move_to("2026-12-10T12:00:00+01:00")
    entry = await _einrichten(hass, GOE)
    brain = entry.runtime_data
    bilanz = brain.bilanz
    a = bilanz.archiv
    a.ist_merken(_zeit(hass, "2026-12-09T10:00:00+01:00"), 0.9)
    bilanz._archiv_merken(a)
    bilanz._daten["startwerte_v5"] = True
    bilanz._profil_merken(pg.profil_aus_verlauf(
        [(_zeit(hass, "2026-12-09T10:00:00+01:00"), 0.5)]))
    profil = bilanz._daten["profil"]
    assert profil
    await brain.async_sichern()

    # Gleiche Quellen: Neuladen behält das Archiv
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.bilanz.archiv.ist == {"2026-12-09T10:00:00": 0.9}

    # Dach umgestellt: Archiv weg, Startwerte neu, Profil bleibt
    neu = "sensor.anderes_dach"
    hass.states.async_set(neu, "0")
    hass.config_entries.async_update_entry(entry, data={**entry.data, "pv_ist": neu})
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    bilanz = entry.runtime_data.bilanz
    assert bilanz.archiv.ist == {}
    assert "startwerte_v5" not in bilanz._daten
    assert bilanz._daten["lern_quellen"]["ist"] == sorted([neu, CARPORT, SPIELHAUS])
    assert bilanz._daten["profil"] == profil

    # Lernstand von 1.0.1 (nur "prognose_quellen"): einmal neu
    bilanz._daten.pop("lern_quellen")
    bilanz._daten["prognose_quellen"] = ["x"]
    a = bilanz.archiv
    a.ist_merken(_zeit(hass, "2026-12-09T10:00:00+01:00"), 0.9)
    bilanz._archiv_merken(a)
    await entry.runtime_data.async_sichern()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    bilanz = entry.runtime_data.bilanz
    assert bilanz.archiv.ist == {}
    assert "prognose_quellen" not in bilanz._daten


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
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, QUELLEN["soc"], "50")
    entry = await _einrichten(hass, GOE)
    _prognose(hass, STUNDEN)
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


async def test_startwerte_aus_aufgezeichneten_stundenwerten(hass, uhr, berlin, monkeypatch):
    """_verlauf_laden: Prognose je volle Stunde aus dem Verlauf der Tages-
    Sensoren samt wh_period – der Stand, der damals galt."""
    from homeassistant.components import recorder
    from homeassistant.components.recorder import history, statistics
    from homeassistant.core import State
    from homeassistant.util import dt as dt_util
    from custom_components.pv_ueberschuss import tagesbilanz as tb

    monkeypatch.setattr(tb, "PV_NEUSTART", "2026-12-10")
    berlin.move_to("2026-12-10T12:00:00+01:00")
    entry = await _einrichten(hass, GOE)
    bilanz = entry.runtime_data.bilanz

    class Recorder:
        async def async_add_executor_job(self, f):
            return f()
    monkeypatch.setattr(recorder, "get_instance", lambda _hass: Recorder())
    monkeypatch.setattr(statistics, "statistics_during_period", lambda *a, **k: {})

    def zustand(eid, kwh, werte, um):
        z = State(eid, str(kwh), _wh("2026-12-10", werte) if werte is not None else {})
        z.last_updated = dt_util.as_utc(_zeit(hass, um))
        return z

    def verlauf(_hass, start, end_time=None, entity_ids=None, **_k):
        assert dt_util.as_local(start).isoformat().startswith("2026-12-10T00:00")
        aus = {DACH_HEUTE: [
            zustand(DACH_HEUTE, 4.0, {9: 2.0, 10: 2.0}, "2026-12-09T23:00:00+01:00"),
            # 09:40 neue Prognose – gilt ab der Ausgabe 10:00
            zustand(DACH_HEUTE, 2.0, {9: 0.5, 10: 1.5}, "2026-12-10T09:40:00+01:00")]}
        for eid in NEBEN_HEUTE:
            aus[eid] = [zustand(eid, 0.5, {10: 1.0}, "2026-12-09T23:00:00+01:00")]
        return {e: aus.get(e, []) for e in entity_ids}
    monkeypatch.setattr(history, "get_significant_states", verlauf)

    _verbrauch, _pv, ausgaben = await bilanz._verlauf_laden()
    je_stunde = {t.hour: tage for t, tage in ausgaben}
    assert sorted(je_stunde) == list(range(12))               # 00 bis 11 Uhr
    tag = date(2026, 12, 10)
    assert je_stunde[5][tag] == pytest.approx({9: 2.0, 10: 3.0})   # Dach + 2×0,5 um 10
    assert je_stunde[10][tag] == pytest.approx({9: 0.5, 10: 2.5})
    assert date(2026, 12, 11) not in je_stunde[5]             # morgen: keine Sensoren


async def test_fehlt_eine_anlage_keine_prognose(hass, uhr, berlin):
    berlin.move_to("2026-12-10T12:00:00+01:00")
    entry = await _einrichten(hass, GOE)
    _prognose(hass, STUNDEN)
    hass.states.async_set(NEBEN_HEUTE[1], "unavailable")
    bilanz = entry.runtime_data.bilanz
    assert bilanz.prognose_roh(0) is None
    assert bilanz.stunden(date(2026, 12, 10))[0] is None


async def test_neben_anlage_ohne_stundenwerte_mit_dachform(hass, uhr, berlin):
    berlin.move_to("2026-12-10T12:00:00+01:00")
    entry = await _einrichten(hass, GOE)
    _prognose(hass, STUNDEN, neben=5.0)                       # 10 + 5 kWh
    pv, _ = entry.runtime_data.bilanz.stunden(date(2026, 12, 10))
    assert pv == pytest.approx({12: 6.0, 13: 6.0, 14: 3.0})


async def test_voll_seit_bleibt_stehen_und_ueberlebt_neustart(hass, uhr, berlin, monkeypatch):
    berlin.move_to("2026-12-10T04:04:00+01:00")
    monkeypatch.setitem(test_wallbox_ha.ZUSTAENDE, QUELLEN["soc"], "100")
    entry = await _einrichten(hass, GOE)
    await test_wallbox_ha._zyklus(hass, uhr)
    zustand = hass.states.get("sensor.brain_akku_voll_um")
    assert zustand.state.startswith("2026-12-10T03:04")       # UTC
    assert zustand.attributes["stand"] == "voll seit 04:04"
    bilanz = entry.runtime_data.bilanz
    berlin.move_to("2026-12-10T04:30:00+01:00")
    bilanz.messen(_zeit(hass, "2026-12-10T04:30:00+01:00"), 5000.0)
    await test_wallbox_ha._zyklus(hass, uhr)
    assert hass.states.get("sensor.brain_akku_voll_um").state.startswith("2026-12-10T03:04")
    # Gemerkt im gespeicherten Stand: ein Neustart fängt nicht neu an
    assert bilanz._daten["voll_seit"].startswith("2026-12-10T04:04")
    hass.states.async_set(QUELLEN["soc"], "90")
    bilanz.messen(_zeit(hass, "2026-12-10T04:31:00+01:00"), 5060.0)
    await test_wallbox_ha._zyklus(hass, uhr)
    zustand = hass.states.get("sensor.brain_akku_voll_um")
    assert zustand.state == "unknown"
    assert zustand.attributes["stand"] == "Wert fehlt: PV-Prognose"   # im Test keine gesetzt


# ---- Tag 3 bis 7 und Statistik (1.0.1) ---------------------------------------------

async def test_prognose_tag_3_bis_7_summe_aller_anlagen(hass, uhr, berlin):
    berlin.move_to("2026-12-10T12:00:00+01:00")
    entry = await _einrichten(hass, GOE)
    for n in range(2, 7):                                     # d2 = Tag 3 … d6 = Tag 7
        hass.states.async_set(f"sensor.pv_dach_energy_production_d{n}", str(n), {})
        for eid in NEBEN_HEUTE:
            hass.states.async_set(eid.replace("_today", f"_d{n}"), "0.5", {})
    await test_wallbox_ha._zyklus(hass, uhr)
    for n in range(3, 8):
        z = hass.states.get(f"sensor.brain_pv_prognose_tag_{n}")
        assert float(z.state) == pytest.approx(n - 1 + 1.0)
        assert z.attributes["state_class"] == "measurement"
    # Noch nichts gelernt: roh, und "stand" sagt es (1.1.1)
    z = hass.states.get("sensor.brain_pv_prognose_tag_3")
    assert z.attributes["roh"] == pytest.approx(3.0)
    assert z.attributes["stand"].startswith("roh: der Faktor für morgen")
    # Faktor für morgen gelernt: Tag 3 bis 7 damit korrigiert, roh bleibt Attribut
    bilanz = entry.runtime_data.bilanz
    bilanz.faktoren = {4: 0.5, 5: 0.4}
    bilanz.pruefung = pl.Pruefung(pl.KALIBRIERT, 0, None)
    await test_wallbox_ha._zyklus(hass, uhr)
    for n in range(3, 8):
        z = hass.states.get(f"sensor.brain_pv_prognose_tag_{n}")
        assert float(z.state) == pytest.approx((n - 1 + 1.0) * 0.4)
        assert z.attributes["roh"] == pytest.approx(n - 1 + 1.0)
        assert z.attributes["stand"] == ("korrigiert mit dem Faktor für morgen "
                                         "(Vorlauf 16–48 h): Prognose × 0,40")
    hass.states.async_set("sensor.pv_spielhaus_energy_production_d4", "unavailable")
    assert bilanz.prognose_spaeter(4) is None
    assert bilanz.prognose_spaeter_roh(4) is None


async def test_prognose_sensoren_mit_statistik(hass, uhr, berlin):
    berlin.move_to("2026-12-10T12:00:00+01:00")
    await _einrichten(hass, GOE)
    _prognose(hass, STUNDEN)
    await test_wallbox_ha._zyklus(hass, uhr)
    for s in ("pv_prognose_heute", "pv_prognose_morgen", "verbleibende_energie",
              "pv_treffer_gestern", "pv_treffer_schnitt"):
        assert hass.states.get(f"sensor.brain_{s}").attributes.get("state_class") == "measurement", s
    # Nicht jede Bilanz-Zahl: Spielraum bleibt ohne Statistik
    assert "state_class" not in hass.states.get("sensor.brain_spielraum_heute").attributes


# ---- Prognose-Treffer (1.0.0) ------------------------------------------------------

async def test_treffer_gestern_und_schnitt(hass, uhr, berlin):
    """Basis = Prognose zum Tagesbeginn; am nächsten Tag Ist / Basis."""
    berlin.move_to("2026-12-10T03:00:00+01:00")
    entry = await _einrichten(hass, GOE)
    bilanz = entry.runtime_data.bilanz
    _prognose(hass, STUNDEN)                                  # 10 kWh roh
    bilanz.faktoren = {s: 0.5 for s in range(6)}              # korrigiert 5 kWh
    bilanz.pruefung = pl.Pruefung(pl.KALIBRIERT, 0, None)
    bilanz._treffer(_zeit(hass, "2026-12-10T03:00:00+01:00"))
    basis = bilanz._daten["treffer"]["basis"]["2026-12-10"]
    assert basis["roh"] == pytest.approx(10.0)
    assert basis["korrigiert"] == pytest.approx(5.0)
    assert basis["stunden"] == [12, 13, 14]
    # später am Tag: Basis bleibt
    _prognose(hass, {12: 1.0})
    bilanz._treffer(_zeit(hass, "2026-12-10T04:00:00+01:00"))
    assert bilanz._daten["treffer"]["basis"]["2026-12-10"]["roh"] == pytest.approx(10.0)

    a = bilanz.archiv
    for h, k in ((12, 2.0), (13, 1.5), (14, 0.5)):
        a.ist_merken(_zeit(hass, f"2026-12-10T{h}:00:00+01:00"), k)
    bilanz._archiv_merken(a)
    berlin.move_to("2026-12-11T00:30:00+01:00")
    bilanz._treffer(_zeit(hass, "2026-12-11T00:00:00+01:00"))
    gestern = bilanz.treffer_gestern
    assert gestern["ist"] == pytest.approx(4.0)
    assert gestern["quote_roh"] == 40 and gestern["quote_korrigiert"] == 80
    assert bilanz.treffer_schnitt["tage"] == 1
    await test_wallbox_ha._zyklus(hass, uhr)
    z = hass.states.get("sensor.brain_pv_treffer_gestern")
    assert z.state == "80" and z.attributes["quote_roh"] == 40
    assert hass.states.get("sensor.brain_pv_treffer_schnitt").state == "80"


async def test_treffer_mit_luecke_im_ist_zaehlt_nicht(hass, uhr, berlin):
    berlin.move_to("2026-12-10T03:00:00+01:00")
    entry = await _einrichten(hass, GOE)
    bilanz = entry.runtime_data.bilanz
    _prognose(hass, STUNDEN)
    bilanz._treffer(_zeit(hass, "2026-12-10T03:00:00+01:00"))
    a = bilanz.archiv
    a.ist_merken(_zeit(hass, "2026-12-10T12:00:00+01:00"), 2.0)               # 13, 14 fehlen
    bilanz._archiv_merken(a)
    berlin.move_to("2026-12-11T00:30:00+01:00")
    bilanz._treffer(_zeit(hass, "2026-12-11T00:00:00+01:00"))
    assert bilanz.treffer_gestern is None
    assert bilanz._daten["treffer"]["basis"] == {}            # verworfen, nicht ewig gemerkt
