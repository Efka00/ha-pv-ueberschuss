"""Vergleich gegen das Original: pv_allocator.py v2.0 vs. logik.py.

Lässt die echte AppDaemon-App (mit nachgebautem AppDaemon) und den Port
über viele Zufallsszenarien parallel laufen und vergleicht je Zyklus und
Last Entscheidung und Grund-Text, dazu Rest-Budget und EV-Budget samt
Vorschau. Damit ist belegt: Im Normalbetrieb (alle Werte vorhanden)
entscheidet der Port wie v2.0.

BEWUSSTE ABWEICHUNG (logik 0.3.0, 06.12.2026): Liegen Überschuss und
Netzbezug ZUGLEICH an, rechnet der Port den Bezug aus dem Überschuss heraus
(Netzladung des Hausakkus ist kein Überschuss). Die Zufallswerte sind
deshalb physikalisch stimmig gewürfelt: entweder Überschuss oder Bezug.
Den geänderten Fall prüft tests/test_ueberschuss.py.

BEWUSSTE ABWEICHUNG (logik 0.5.0, 17.12.2026): Der Greedy-Schalter ist weg.
Lädt das Auto, verdrängt es laufende Lasten dahinter nur noch, soweit der
Überschuss über seinem Headroom sie nicht trägt (v2.0: alle oder, Schalter
aus, keine). Gewürfelt wird die Wallbox deshalb nur mit Leistungen unter
"EV lädt ab" (300 W) – dann rechnen beide gleich. Den geänderten Fall
prüft tests/test_fallstricke.py (Verdrängung, ZweiWallboxen).

Braucht Altsystem/pv_allocator.py (liegt nur lokal, nicht im Repo) –
fehlt die Datei, wird übersprungen.
"""

from __future__ import annotations

import datetime as _dt
import importlib.util
from pathlib import Path
import random
import sys
import types
import unittest

from _laden import modul

L = modul("logik")

ALT = Path(__file__).resolve().parents[1] / "Altsystem" / "pv_allocator.py"


# ---- Nachgebautes AppDaemon -------------------------------------------------

class _Uhr:
    def __init__(self) -> None:
        self.t = 1_000_000.0          # monotonic weit weg von 0 (wie echt)
        self.wand = _dt.datetime(2026, 7, 1, 6, 0)

    def monotonic(self) -> float:
        return self.t


class _Hass:
    """Minimal-Hass: Zustände in einem Dict."""

    def __init__(self) -> None:
        self.states: dict[str, object] = {}
        self.uhr: _Uhr

    def get_state(self, entity):
        return self.states.get(entity)

    def turn_on(self, entity):
        self.states[entity] = "on"

    def turn_off(self, entity):
        self.states[entity] = "off"

    def set_state(self, entity, state=None, attributes=None):
        self.states[entity] = (state, attributes or {})

    def datetime(self):
        return self.uhr.wand

    def run_every(self, *a, **k):
        pass

    def listen_state(self, *a, **k):
        pass

    def log(self, *a, **k):
        pass


def _altsystem_laden():
    hassapi = types.ModuleType("appdaemon.plugins.hass.hassapi")
    hassapi.Hass = _Hass
    for name in ("appdaemon", "appdaemon.plugins", "appdaemon.plugins.hass"):
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules["appdaemon.plugins.hass.hassapi"] = hassapi
    spec = importlib.util.spec_from_file_location("pv_allocator_alt", ALT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# ---- Abbildung Altsystem-Gerät -> Port --------------------------------------

def _konfig(dev: dict) -> "L.LastKonfig":
    return L.LastKonfig(
        kennung=dev["name"],
        nominal_w=dev["nominal_w"],
        modus_an=dev.get("mode_on", "Automatik"),
        gierig=bool(dev.get("greedy")),
        ev_budget=bool(dev.get("is_ev")),
        voraussetzung=dev["requires"],
        abwurf_verzoegerung=dev.get("shed_delay_s"),
        leistungssensor=dev["power_sensor"],
        hat_steck_sensor=bool(dev.get("connected_sensor")),
    )


def _werte(dev: dict, s: dict, alt) -> "L.LastWerte":
    f = lambda e: float(s[e])  # noqa: E731 – alle Werte gesetzt
    return L.LastWerte(
        frei_ist=s[dev["freigabe"]] == "on",
        prio=f(dev["prio"]),
        modus=s[dev["mode_select"]],
        ein=f(dev["on"]),
        aus=f(dev["off"]),
        minsoc=f(dev["minsoc"]),
        leistung=f(dev["power_sensor"]),
        startzeit=s.get(dev["not_before"]) if dev.get("not_before") else None,
        min_tagesmax=f(dev["min_tagesmax"]) if dev.get("min_tagesmax") else None,
        steckt=(s[dev["connected_sensor"]] == "on") if dev.get("connected_sensor") else None,
        lademerker=s[alt.lademerker] if dev.get("is_ev") else None,
        speicher_offset=f(alt.spaetschicht_load) if dev.get("is_ev") else None,
    )


def _global(s: dict, alt, uhr: _Uhr) -> "L.Global":
    f = lambda e: float(s[e])  # noqa: E731
    return L.Global(
        ueberschuss=f(alt.surplus_sensor),
        soc=f(alt.soc_sensor),
        bezug=f(alt.bezug_sensor),
        einspeisung=f(alt.export_sensor),
        tagesmax=f(alt.tagesmax_sensor),
        engage_delay=f("input_number.brain_engage_delay"),
        disengage_delay=f("input_number.brain_disengage_delay"),
        ev_headroom=f("input_number.brain_ev_headroom"),
        ev_laedt_ab=f("input_number.brain_ev_laedt_ab"),
        ride_through=f("input_number.brain_ride_through_abwurf"),
        engage_confirm=f("input_number.brain_engage_confirm"),
        einspeise_minsoc_frei=f("input_number.brain_einspeise_minsoc_frei"),
        jetzt=uhr.t,
        uhrzeit=uhr.wand.strftime("%H:%M"),
    )


# ---- Zufallswerte -----------------------------------------------------------

def _wuerfeln(rnd: random.Random, alt, s: dict, erstmal: bool) -> None:
    """Neue Messwerte; Regler und Konfiguration nur beim ersten Mal und
    gelegentlich, damit Timer über mehrere Zyklen wirken können."""
    s[alt.surplus_sensor] = str(rnd.choice([0, 0, 150, 389, 700, 1500, 3000, 6000,
                                             rnd.uniform(0, 8000)]))
    s[alt.bezug_sensor] = str(rnd.choice([0, 0, 0, 120, 300, 600, 2000,
                                           rnd.uniform(0, 4000)]))
    # Überschuss und Bezug nie zugleich (siehe BEWUSSTE ABWEICHUNG)
    if float(s[alt.surplus_sensor]) > 0 and float(s[alt.bezug_sensor]) > 0:
        if rnd.random() < 0.5:
            s[alt.surplus_sensor] = "0"
        else:
            s[alt.bezug_sensor] = "0"
    s[alt.export_sensor] = str(rnd.choice([0, 0, 250, 448, rnd.uniform(0, 3000)]))
    s[alt.soc_sensor] = str(rnd.choice([5, 13, 45, 65, 85, 100, rnd.uniform(0, 100)]))
    for dev in alt.devices:
        if dev["power_sensor"]:
            if dev.get("is_ev"):
                # Nie "lädt" (siehe BEWUSSTE ABWEICHUNG 17.12.2026)
                s[dev["power_sensor"]] = str(rnd.choice([0, 0, 40, 200, rnd.uniform(0, 300)]))
            else:
                s[dev["power_sensor"]] = str(rnd.choice([0, 0, 40, 200, rnd.uniform(0, 1600)]))
        if dev.get("connected_sensor") and (erstmal or rnd.random() < 0.05):
            s[dev["connected_sensor"]] = rnd.choice(["on", "on", "off"])

    if not (erstmal or rnd.random() < 0.08):
        return
    s[alt.tagesmax_sensor] = str(rnd.choice([3, 22.9, 23, 30]))
    s[alt.lademerker] = rnd.choice(["PVstart", "PVmitSpeicher", "PVstop"])
    s[alt.spaetschicht_load] = str(rnd.choice([0, 3000]))
    s["input_datetime.brain_klima_startzeit"] = "08:00:00"
    for e, werte in {
        "input_number.brain_engage_delay": [0, 60, 120, 300],
        "input_number.brain_disengage_delay": [0, 90, 180],
        "input_number.brain_ev_headroom": [1400, 11000],
        "input_number.brain_ev_laedt_ab": [300],
        "input_number.brain_ride_through_abwurf": [0, 60, 300],
        "input_number.brain_engage_confirm": [0, 30, 60],
        "input_number.brain_einspeise_minsoc_frei": [200, 300],
        "input_number.brain_klima_min_tagesmax": [23],
    }.items():
        s[e] = str(rnd.choice(werte))
    s["input_boolean.brain_greedy_verdraengung"] = "on"
    prios = list(range(1, len(alt.devices) + 1))
    rnd.shuffle(prios)
    schwellen = [0, 200, 350, 450, 600, 1200, 1500]
    for dev, prio in zip(alt.devices, prios):
        s[dev["prio"]] = str(prio)
        s[dev["on"]] = str(rnd.choice(schwellen))
        s[dev["off"]] = str(rnd.choice(schwellen))
        s[dev["minsoc"]] = str(rnd.choice([10, 30, 60, 80]))
        an = dev.get("mode_on", "Automatik")
        s[dev["mode_select"]] = rnd.choice([an, an, an, "Manuell", "Aus"])
        if erstmal:
            s[dev["freigabe"]] = rnd.choice(["on", "off"])


@unittest.skipUnless(ALT.exists(), "Altsystem/pv_allocator.py fehlt (nur lokal)")
class VergleichAltsystem(unittest.TestCase):

    SZENARIEN = 300
    ZYKLEN = 40

    def test_port_entscheidet_wie_v2_0(self):
        alt_modul = _altsystem_laden()
        for nr in range(self.SZENARIEN):
            rnd = random.Random(nr)
            uhr = _Uhr()
            uhr.wand = _dt.datetime(2026, 7, 1, rnd.choice([6, 7, 8, 12]),
                                    rnd.randrange(60))
            alt_modul.time = uhr      # time.monotonic im Original umbiegen
            alt = alt_modul.PVAllocator()
            alt.uhr = uhr
            alt.initialize()
            s = alt.states
            konfig = [_konfig(d) for d in alt.devices]
            z = L.Zustand()

            for zyklus in range(self.ZYKLEN):
                _wuerfeln(rnd, alt, s, erstmal=(zyklus == 0))
                werte = {d["name"]: _werte(d, s, alt) for d in alt.devices}
                neu = L.zuteilen(konfig, werte, _global(s, alt, uhr), z)
                alt.allocate()

                ort = f"Szenario {nr}, Zyklus {zyklus}"
                for d in alt.devices:
                    k = d["name"]
                    zustand, attr = s[f"sensor.brain_{k}"]
                    self.assertEqual(neu.lasten[k].frei, zustand == "frei", f"{ort}, {k}")
                    self.assertEqual(neu.lasten[k].grund, attr["grund"], f"{ort}, {k}")
                    self.assertEqual(s[d["freigabe"]], "on" if neu.lasten[k].frei else "off")
                status, sattr = s["sensor.brain_status"]
                self.assertEqual("%.0f" % neu.rest, status, ort)
                self.assertEqual(neu.freigegeben and ", ".join(neu.freigegeben) or "-",
                                 sattr["freigegeben"], ort)
                budget, battr = s["sensor.brain_ev_budget"]
                ev = neu.ev["wallbox"]
                self.assertEqual("%.0f" % ev.budget, budget, ort)
                self.assertEqual((ev.phasen, ev.ampere),
                                 (battr["vorschau_phasen"], battr["vorschau_ampere"]), ort)

                uhr.t += rnd.choice([5, 10, 10, 20, 30, 45, 90])
                uhr.wand += _dt.timedelta(minutes=rnd.choice([0, 0, 1, 15]))


if __name__ == "__main__":
    unittest.main()
