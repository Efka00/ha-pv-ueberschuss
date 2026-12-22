"""Sensoren: Rest-Budget, Status/Grund je Last, EV-Budget je Wallbox.

Version 0.17.0

Changelog:
    0.1.0  2026-12-04  Grundgerüst. Entities mit festen IDs, ohne Werte.
    0.2.0  2026-12-04  Werte aus dem Brain. Alte IDs tragen die alten
                       Attribute (Kompatibilitätsschicht). EV-Budget wird
                       unavailable, wenn es nicht verlässlich ist.
    0.3.0  2026-12-04  Pool-Pumpe: Laufzeit heute und Quota-Soll (ersetzen
                       sensor.poolpumpe_laufzeit_heute / _quota_soll).
    0.4.0  2026-12-05  Wallbox: Lademerker als Sensor (ersetzt
                       input_select.ev1_lademerker, liest ev_ladekosten).
    0.5.0  2026-12-05  Wallbox-Ladeplan: Schicht heute/morgen, Nachtziel,
                       MinSOC Hausakku wirksam (ersetzen input_text.ev1_
                       schicht_heute/_morgen und input_number.ev1_minsoc_
                       geplant).
    0.6.0  2026-12-05  Wallbox: SOC effektiv, Schätzfehler, Ladebedarf
                       (ersetzen sensor.ev1_soc_effektiv, input_number.ev1_
                       soc_schaetzfehler, sensor.ev1_ladebedarf).
    0.7.0  2026-12-10  Tagesbilanz am Hauptgerät: Spielraum heute, PV-Rest,
                       Verbrauch bis PV-Ende, Akku fehlt, voll um, PV-
                       Vertrauen, Lernfortschritt.
    0.8.0  2026-12-10  Lernende PV-Korrektur: Faktor nächste Stunde,
                       Verfahren, Prognosefehler, PV-Prognose morgen
                       (korrigiert), Tage mit Ist.
    0.9.0  2026-12-14  Lernende Lasten: Leistung gelernt, Einschalten ab
                       (lastlernen.py; ersetzen den Regler "Einschalten ab").
                       Hauptgerät: Budget und Reserve des dynamischen MinSOC.
    0.10.0 2026-12-15  Hausakku: Ziel-SOC, Herleitung, Ladestart, Status,
                       letzte Nacht (kWh, Start-SOC, Ziel), letzte Vollladung.
    0.11.0 2026-12-16  Grundverbrauch (W, selbst gerechnet) am Brain, SOC zum
                       Fensterbeginn (Prognose) am Hausakku. Überschuss, Bezug
                       und Tagesmax-Prognose (selbst gerechnet bzw. aus der
                       Wettervorhersage) am Brain. PV-Leistung gesamt und
                       Hausverbrauch (selbst gerechnet).
    0.12.0 2026-12-16  PV-Prognose heute (korrigiert), Verbleibende Energie,
                       Prognose-Treffer gestern und im Schnitt (ersetzen die
                       Helfer "Prognose heute gesamt", "Verbleibende Energie"
                       und die Prognose-Treffer-Automation). Prognose heute/
                       morgen tragen den rohen Wert als Attribut.
    0.13.0 2026-12-16  PV-Prognose Tag 3 bis 7 (roh, Summe aller Anlagen;
                       ersetzen die Solcast-Tage in der Uhr-Karte). Prognose,
                       Verbleibende Energie und Treffer mit state_class
                       measurement: Langzeit-Statistik für den Balken
                       "Prognose vs. Ist" (ersetzt den Helfer "Prognose
                       heute gesamt" dort).
                       Hausakku voll um: hält "voll seit" fest statt jede
                       Minute neu. Attribut "stand" in Worten an "voll um",
                       PV-Korrektur nächste Stunde und PV-Prognosefehler.
    0.14.0 2026-12-17  Zwei Wallboxen sichtbar: EV-Budget mit Attributen
                       geteilt_mit, ladebedarf_kwh, leitung; Grund und
                       Status-Attribut "grund" nennen die geteilte Leitung
                       ("Leitung geteilt: 10 von 16 A ...").
    0.15.0 2026-12-18  PV-Prognose Tag 3 bis 7 korrigiert (Faktor für morgen,
                       pvlernen SPÄTERE TAGE); Attribute "roh" und "stand".
    0.16.0 2026-12-18  Kosten (kosten.py): je Gruppe Netzkosten und Realkosten
                       für Tag/Monat/Jahr (state_class total mit last_reset),
                       Realkosten seit Beginn, Kostenrate; Akku-Einkaufspreis
                       am Brain; je Wallbox Ladekosten der laufenden und der
                       letzten Ladung.
    0.17.0 2026-12-21  Autarkie (kosten.py AUTARKIE): Autarkie und
                       Eigenverbrauch für Tag/Monat/Jahr (Gruppen und
                       "wie_kostal" als Attribute), PV-Anteil im Akku,
                       Energiezähler Verbrauch und autark seit Beginn (für die
                       Jahreskarte). WARUM: Kostal zählt Akkustrom immer als
                       autark, auch nach Netzladung.

PHASE 1 – KOMPATIBILITÄTSSCHICHT
    Die Sensoren mit alten IDs (sensor.brain_status, sensor.brain_<kennung>,
    sensor.brain_ev_budget) tragen dieselben Attribute wie die
    AppDaemon-Sensoren (grund, modus, freigegeben, stand, vorschau_*):
    Dashboard und Phasenautomation lesen sie. Neu daneben: Grund und
    Vorschau als eigene Entities. Die Attribute fallen weg, sobald alle
    Konsumenten auf die Entities umgestellt sind.

EV-BUDGET UNAVAILABLE
    Ist das Budget nicht verlässlich (ein Eingang nicht frisch), wird der
    Sensor unavailable statt den letzten Wert zu halten. Die Hands-Automation
    liest dann int(-1) und fällt auf 6 A (Fallstrick "Fail-safe bei
    fehlenden Werten").
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import PVConfigEntry
from .brain import Brain, Last
from .entity import BrainEntity, LastEntity, nur_freie
from .ladeplan import ANZEIGE
from .pvlernen import VERFAHREN
from . import kosten as k
from .lasttypen import HAUPT_IDS, KOSTEN_ZEITRAEUME, kosten_ids
from .logik import EvErgebnis, LastErgebnis

# HA begrenzt Zustände auf 255 Zeichen
MAX_ZUSTAND = 255

EV_HINWEIS = ("Ueberschuss nach hoeher-prioren Lasten (+ Spaetschicht-Offset im "
              "PVmitSpeicher). Phasen/Ampere = Vorschau ohne Hysterese.")


async def async_setup_entry(hass: HomeAssistant, entry: PVConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    brain = entry.runtime_data
    async_add_entities(nur_freie(hass, [RestBudgetSensor(brain)] + [
        BilanzSensor(brain, *b) for b in BILANZ_SENSOREN] + _kosten_sensoren(brain)))
    for last in brain.lasten:
        entities: list = [StatusSensor(brain, last), GrundSensor(brain, last)]
        if last.typ.ev_budget:
            entities += [EvBudgetSensor(brain, last),
                         VorschauPhasenSensor(brain, last),
                         VorschauAmpereSensor(brain, last)]
        if last.typ.quota:
            entities += [LaufzeitSensor(brain, last), QuotaSollSensor(brain, last)]
        if last.typ.lernt:
            entities += [LeistungGelerntSensor(brain, last), EinschaltenAbSensor(brain, last)]
        if last.typ.aktor == "wallbox":
            entities += [LademerkerSensor(brain, last),
                         SchichtSensor(brain, last, "schicht_heute"),
                         SchichtSensor(brain, last, "schicht_morgen"),
                         NachtzielSensor(brain, last), MinsocWirksamSensor(brain, last),
                         MinsocEvWirksamSensor(brain, last),
                         SocEffektivSensor(brain, last), SchaetzfehlerSensor(brain, last),
                         LadebedarfSensor(brain, last),
                         LadekostenSensor(brain, last), LetzteLadungSensor(brain, last)]
        async_add_entities(nur_freie(hass, entities),
                           config_subentry_id=last.subentry_id)
    if brain.hausakku_last is not None:
        h = brain.hausakku_last
        async_add_entities(nur_freie(hass, [HausakkuSensor(brain, h, *d) for d in HAUSAKKU]),
                           config_subentry_id=h.subentry_id)


# ---- Hauptgerät ---------------------------------------------------------------

class RestBudgetSensor(BrainEntity, SensorEntity):
    """sensor.brain_status – Rest-Budget nach der Zuteilung (W)."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:brain"

    def __init__(self, brain: Brain) -> None:
        super().__init__(brain, "rest_budget", HAUPT_IDS["status"])

    @property
    def native_value(self) -> float | None:
        e = self.brain.ergebnis
        return None if e is None else round(e.rest)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        e = self.brain.ergebnis
        if e is None:
            return None
        # Kompatibilität: Attribute wie pv_allocator.py v2.0
        return {
            "ueberschuss_roh_w": round(e.ueberschuss, 1),
            "netto_topf_w": round(e.topf, 1),
            "rest_budget_w": round(e.rest, 1),
            "soc_prozent": round(e.soc, 1),
            "netzbezug_w": None if e.bezug is None else round(e.bezug, 1),
            "einspeisung_w": round(e.einspeisung, 1),
            "minsoc_frei_durch_einspeisung": e.einspeise_frei,
            "tagesmax_prognose_c": round(e.tagesmax, 1),
            "freigegeben": ", ".join(e.freigegeben) or "-",
            "stand": self.brain.stand,
        }


# ---- Je Last ------------------------------------------------------------------

class _LastSensor(LastEntity, SensorEntity):

    def _ergebnis(self) -> LastErgebnis | None:
        e = self.brain.ergebnis
        return None if e is None else e.lasten.get(self.last.kennung)

    def _grund(self, le: LastErgebnis) -> str:
        """Grund aus der Logik, bei einer Wallbox mit geteilter Leitung
        ergänzt (das weiß nur der Aktor, seit 0.14.0)."""
        hinweis = getattr(self.brain.aktoren.get(self.last.kennung), "leitung_hinweis", None)
        return le.grund if not hinweis else "%s | %s" % (le.grund, hinweis)


class StatusSensor(_LastSensor):
    """sensor.brain_<kennung> – frei/gesperrt."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["frei", "gesperrt"]

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "status")

    @property
    def native_value(self) -> str | None:
        le = self._ergebnis()
        return None if le is None else ("frei" if le.frei else "gesperrt")

    @property
    def icon(self) -> str:
        le = self._ergebnis()
        return "mdi:check-circle" if le and le.frei else "mdi:close-circle"

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        le = self._ergebnis()
        if le is None:
            return None
        # Kompatibilität: Attribute wie pv_allocator.py v2.0
        return {
            "grund": self._grund(le),
            "prioritaet": le.prioritaet,
            "modus": le.modus,
            "ist_leistung_w": le.ist_w,
            "schwelle_w": le.schwelle_w,
            "abwurf_bei_w": le.abwurf_bei_w,
            "min_soc": le.min_soc,
        }


class GrundSensor(_LastSensor):
    """sensor.brain_<kennung>_grund – Begründung im Klartext (neu)."""

    _attr_icon = "mdi:comment-text-outline"

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "grund")

    @property
    def native_value(self) -> str | None:
        le = self._ergebnis()
        return None if le is None else self._grund(le)[:MAX_ZUSTAND]


# ---- Je Wallbox ---------------------------------------------------------------

class _EvSensor(LastEntity, SensorEntity):

    def _ev(self) -> EvErgebnis | None:
        e = self.brain.ergebnis
        return None if e is None else e.ev.get(self.last.kennung)

    @property
    def available(self) -> bool:
        ev = self._ev()
        return ev is not None and ev.budget is not None


class EvBudgetSensor(_EvSensor):
    """EV-Budget (W). Kennung "wallbox" -> sensor.brain_ev_budget (Altlast)."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:ev-station"

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "ev_budget")

    @property
    def native_value(self) -> float | None:
        ev = self._ev()
        return None if ev is None or ev.budget is None else round(ev.budget)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        ev = self._ev()
        if ev is None or ev.budget is None:
            return None
        # Kompatibilität: Phasenautomation liest vorschau_phasen/_ampere
        return {
            "vorschau_phasen": ev.phasen,
            "vorschau_ampere": ev.ampere,
            "spaetschicht_offset_w": round(ev.offset, 1),
            # Zwei Wallboxen (seit 0.14.0): mit wem geteilt, eigener
            # Ladebedarf bis MaxSOC, Stand der gemeinsamen Leitung
            "geteilt_mit": list(ev.geteilt_mit),
            "ladebedarf_kwh": None if ev.bedarf is None else round(ev.bedarf, 1),
            "leitung": getattr(self.brain.aktoren.get(self.last.kennung),
                               "leitung_hinweis", None),
            "hinweis": EV_HINWEIS,
            "stand": self.brain.stand,
        }


class VorschauPhasenSensor(_EvSensor):
    """Phasen-Vorschau 0/1/3, ohne Hysterese (neu, ersetzt das Attribut)."""

    _attr_icon = "mdi:sine-wave"

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "vorschau_phasen")

    @property
    def native_value(self) -> int | None:
        ev = self._ev()
        return None if ev is None else ev.phasen


class VorschauAmpereSensor(_EvSensor):
    """Ampere-Vorschau für die ZIEL-Phase (neu, ersetzt das Attribut)."""

    _attr_device_class = SensorDeviceClass.CURRENT
    _attr_native_unit_of_measurement = UnitOfElectricCurrent.AMPERE

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "vorschau_ampere")

    @property
    def native_value(self) -> int | None:
        ev = self._ev()
        return None if ev is None else ev.ampere



# ---- Pool-Pumpe: Quota ------------------------------------------------------

class _PoolSensor(LastEntity, SensorEntity):
    _attr_native_unit_of_measurement = UnitOfTime.HOURS
    _attr_suggested_display_precision = 1

    @property
    def _aktor(self) -> Any:
        """PoolPumpeAktor – oder FreigabeAktor im Übergang (ohne Quota)."""
        return self.brain.aktoren[self.last.kennung]


class LaufzeitSensor(_PoolSensor):
    """Laufzeit der Pumpe heute (h), zählt der Aktor selbst."""

    _attr_icon = "mdi:timer-outline"
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "laufzeit_heute")

    @property
    def native_value(self) -> float | None:
        f = getattr(self._aktor, "laufzeit_h", None)
        return None if f is None else round(f(), 2)


class QuotaSollSensor(_PoolSensor):
    """Soll-Laufzeit heute (h) aus der Wassertemperatur."""

    _attr_icon = "mdi:target"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "quota_soll")

    @property
    def native_value(self) -> float | None:
        f = getattr(self._aktor, "quota_soll_h", None)
        return None if f is None else f()



# ---- Wallbox: Lademerker --------------------------------------------------------

class LademerkerSensor(LastEntity, SensorEntity):
    """Zustand der Ladesteuerung: AutoAus, MinSOC, PVstart, PVmitSpeicher,
    PVstop. Werte wie das frühere input_select.ev1_lademerker, damit
    Auswertungen (Ladekosten) dieselben Texte sehen."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_icon = "mdi:ev-station"
    _attr_options = ["PVstart", "PVmitSpeicher", "PVstop", "AutoAus", "MinSOC"]

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "lademerker")

    @property
    def native_value(self) -> str | None:
        return getattr(self.brain.aktoren[self.last.kennung], "lademerker", None)


# ---- Wallbox: Ladeplan ------------------------------------------------------------

class _PlanSensor(LastEntity, SensorEntity):

    @property
    def _planer(self) -> Any:
        """Ladeplaner – fehlt im Übergang (FreigabeAktor ohne go-e)."""
        return getattr(self.brain.aktoren[self.last.kennung], "planer", None)


class SchichtSensor(_PlanSensor):
    """Schicht heute/morgen laut Kalender, Rangfolge U > SRB > S > F > Frei.
    Ersetzt input_text.ev1_schicht_heute/_morgen (dort Text mit Emoji)."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(ANZEIGE)
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, brain: Brain, last: Last, schluessel: str) -> None:
        super().__init__(brain, last, schluessel)
        self._schluessel = schluessel

    @property
    def native_value(self) -> str | None:
        p = self._planer
        if p is None:
            return None
        return p.anzeige(p.heute() if self._schluessel == "schicht_heute" else p.morgen())


class NachtzielSensor(_PlanSensor):
    """Nachtziel des NÄCHSTEN Nachtfensters (%), mit Wintermodus.
    Ersetzt input_number.ev1_minsoc_geplant. Bis zum Fensterende gilt
    das von heute, danach das von morgen (Vorschau)."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_icon = "mdi:car-clock"

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "nachtziel")

    @property
    def native_value(self) -> int | None:
        p = self._planer
        return None if p is None else p.nachtziel_naechstes()


class MinsocWirksamSensor(_PlanSensor):
    """Wirksames Hausakku-Gate: eingestellt oder abgesenkt (sonniger
    Spättag). Ersetzt den vom Planer umgeschriebenen ev1_minsoc_byd."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_icon = "mdi:home-battery"

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "minsoc_wirksam")

    @property
    def native_value(self) -> float | None:
        return getattr(self.brain.aktoren[self.last.kennung], "minsoc_wirksam", None)


class MinsocEvWirksamSensor(_PlanSensor):
    """Wirksamer Netz-Boden des Autos: Vollladen 100 %, im Nachtfenster
    Nachtziel bzw. Octopus, sonst MinSOC (Tag). Ersetzt für Auswertungen
    (sensor.ev1_ladebedarf) den früher umgeschriebenen ev1_minsoc_ev."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_icon = "mdi:car-battery"

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "minsoc_ev_wirksam")

    @property
    def native_value(self) -> float | None:
        return getattr(self.brain.aktoren[self.last.kennung], "minsoc_ev_wirksam", None)


# ---- Wallbox: SOC mit Schätzung ------------------------------------------------------

class _AktorWert(LastEntity, SensorEntity):
    """Wert einer Aktor-Eigenschaft (fehlt im Übergang -> unbekannt)."""

    _eigenschaft = ""

    @property
    def native_value(self) -> float | None:
        return getattr(self.brain.aktoren[self.last.kennung], self._eigenschaft, None)


class SocEffektivSensor(_AktorWert):
    """SOC des Autos, bei offline geschätzt (ersetzt sensor.ev1_soc_effektiv).
    Nach diesem Wert entscheidet die Wallbox. Kein Wert = sichere Richtung."""

    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _eigenschaft = "soc_effektiv"

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "soc_effektiv")


class SchaetzfehlerSensor(_AktorWert):
    """Echter SOC − Schätzung beim letzten Abgleich (> 1 kWh geflossen).
    Positiv = Schätzung zu niedrig -> kWh je % senken."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:delta"
    _eigenschaft = "soc_schaetzfehler"

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "soc_schaetzfehler")


class LadebedarfSensor(_AktorWert):
    """kWh am Zähler bis zum wirksamen Netz-Boden (ersetzt sensor.ev1_ladebedarf)."""

    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:battery-arrow-up"
    _eigenschaft = "ladebedarf"

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "ladebedarf")


# ---- Tagesbilanz (Hauptgerät) --------------------------------------------------------

def _kwh(wert: float | None) -> float | None:
    return None if wert is None else round(wert, 2)


def _eingang(b: Brain, feld: str) -> float | None:
    """Eingang der Zuteilung aus dem letzten Zyklus (Brain.global_stand)."""
    g = b.global_stand
    wert = getattr(g, feld) if g is not None else None
    return None if wert is None else round(wert, 1)


# (Schlüssel, Wert aus Brain, Einheit, Geräteklasse, Kategorie, Icon)
BILANZ_SENSOREN: tuple[tuple[str, Any, str | None, Any, Any, str], ...] = (
    ("spielraum_heute", lambda b: _kwh(b.bilanz.ergebnis and b.bilanz.ergebnis.spielraum),
     UnitOfEnergy.KILO_WATT_HOUR, None, None, "mdi:scale-balance"),
    ("pv_rest_heute", lambda b: _kwh(b.bilanz.ergebnis and b.bilanz.ergebnis.pv_rest),
     UnitOfEnergy.KILO_WATT_HOUR, None, None, "mdi:solar-power-variant"),
    ("verbrauch_bis_pv_ende",
     lambda b: _kwh(b.bilanz.ergebnis and b.bilanz.ergebnis.verbrauch_rest),
     UnitOfEnergy.KILO_WATT_HOUR, None, None, "mdi:home-lightning-bolt"),
    ("akku_fehlt", lambda b: _kwh(b.bilanz.ergebnis and b.bilanz.ergebnis.akku_fehlt),
     UnitOfEnergy.KILO_WATT_HOUR, None, None, "mdi:battery-arrow-up"),
    # Voll seit … bzw. wird voll um …; Attribut "stand" sagt, warum sonst leer
    ("akku_voll_um", lambda b: b.bilanz.voll_um,
     None, SensorDeviceClass.TIMESTAMP, None, "mdi:battery-clock"),
    ("pv_prognose_heute", lambda b: _kwh(b.bilanz.prognose_heute),
     UnitOfEnergy.KILO_WATT_HOUR, None, None, "mdi:weather-sunny"),
    ("pv_prognose_morgen", lambda b: _kwh(b.bilanz.prognose_morgen),
     UnitOfEnergy.KILO_WATT_HOUR, None, None, "mdi:weather-partly-cloudy"),
    # Tag 3 bis 7 (seit 0.13.0, korrigiert seit 0.15.0): Tag n = Versatz n-1 ab heute
    *((f"pv_prognose_tag_{n}", lambda b, o=n - 1: _kwh(b.bilanz.prognose_spaeter(o)),
       UnitOfEnergy.KILO_WATT_HOUR, None, None, "mdi:calendar-weather") for n in range(3, 8)),
    # Hausakku jetzt + PV-Rest heute (ersetzt den Template-Helfer)
    ("verbleibende_energie", lambda b: _kwh(b.bilanz.verbleibend),
     UnitOfEnergy.KILO_WATT_HOUR, None, None, "mdi:battery-charging-high"),
    # Prognose-Treffer (ersetzt die Automation "Prognose-Treffer erfassen")
    ("pv_treffer_gestern", lambda b: (t := b.bilanz.treffer_gestern) and t["quote_korrigiert"],
     PERCENTAGE, None, None, "mdi:bullseye-arrow"),
    ("pv_treffer_schnitt", lambda b: (t := b.bilanz.treffer_schnitt) and t["quote_korrigiert"],
     PERCENTAGE, None, None, "mdi:bullseye"),
    # Diagnose der lernenden PV-Korrektur (pvlernen.py)
    ("pv_vertrauen", lambda b: (None if b.bilanz.faktor_naechste_stunde is None
                                else round(b.bilanz.faktor_naechste_stunde, 2)),
     None, None, EntityCategory.DIAGNOSTIC, "mdi:tune-variant"),
    ("pv_verfahren", lambda b: b.bilanz.pruefung.verfahren,
     None, SensorDeviceClass.ENUM, EntityCategory.DIAGNOSTIC, "mdi:flask-outline"),
    ("pv_fehler", lambda b: (None if b.bilanz.pruefung.fehler is None
                             else round(b.bilanz.pruefung.fehler, 3)),
     UnitOfEnergy.KILO_WATT_HOUR, None, EntityCategory.DIAGNOSTIC, "mdi:target"),
    ("verbrauch_gelernt", lambda b: b.bilanz.profil.gelernt,
     "h", None, EntityCategory.DIAGNOSTIC, "mdi:school"),
    ("pv_kalibriertage", lambda b: b.bilanz.archiv.tage_mit_ist,
     "d", None, EntityCategory.DIAGNOSTIC, "mdi:calendar-check"),
    # Dynamischer MinSOC (prognose.py): was Lasten heute noch unter MinSOC
    # nehmen dürfen, und der Sicherheitsabstand dafür
    # Grundverbrauch (seit 0.11.0): Hausverbrauch ohne die Lasten,
    # daraus lernt das Verbrauchsprofil
    ("grundverbrauch", lambda b: (None if (w := b.bilanz.grundverbrauch_w()) is None
                                  else round(w)),
     UnitOfPower.WATT, SensorDeviceClass.POWER, None, "mdi:home-lightning-bolt-outline"),
    # PV aller Anlagen und Hausverbrauch, selbst gerechnet (seit 0.11.0)
    ("pv_leistung", lambda b: None if b.pv_leistung is None else round(b.pv_leistung),
     UnitOfPower.WATT, SensorDeviceClass.POWER, None, "mdi:solar-power"),
    ("hausverbrauch", lambda b: None if b.hausverbrauch is None else round(b.hausverbrauch),
     UnitOfPower.WATT, SensorDeviceClass.POWER, None, "mdi:home-lightning-bolt"),
    # Eingänge der Zuteilung, selbst gerechnet (seit 0.11.0, ersetzen die
    # Helfer sensor.pv_reserve_total, sensor.plenticore_bezug und
    # input_number.wetter_tagesmax_heute_prognose)
    ("ueberschuss", lambda b: _eingang(b, "ueberschuss"),
     UnitOfPower.WATT, SensorDeviceClass.POWER, None, "mdi:solar-power-variant"),
    ("bezug", lambda b: _eingang(b, "bezug"),
     UnitOfPower.WATT, SensorDeviceClass.POWER, None, "mdi:transmission-tower-import"),
    ("tagesmax", lambda b: _eingang(b, "tagesmax"),
     UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, None, "mdi:thermometer-high"),
    ("minsoc_budget", lambda b: _kwh(b.bilanz.budget),
     UnitOfEnergy.KILO_WATT_HOUR, None, None, "mdi:battery-plus-variant"),
    ("minsoc_reserve", lambda b: _kwh(b.bilanz.reserve),
     UnitOfEnergy.KILO_WATT_HOUR, None, EntityCategory.DIAGNOSTIC, "mdi:shield-half-full"),
)


def _roh(b: Brain, offset: int) -> dict[str, Any]:
    return {"roh": _kwh(b.bilanz.prognose_roh(offset))}


def _treffer(t: dict[str, Any] | None) -> dict[str, Any]:
    """Treffer als Attribute: roh (Prognose-Quelle) und die Grundlage."""
    if not t:
        return {}
    return {k: t[k] for k in ("quote_roh", "ist", "roh", "korrigiert", "tag", "tage") if k in t}


# Mit Langzeit-Statistik (state_class measurement, seit 0.13.0). WARUM nur
# diese: Für die Tageswerte "Prognose vs. Ist" (Statistik-Balken über Wochen)
# und den Verlauf der Treffer. Keine device_class energy – die verlangt
# total/total_increasing, eine Prognose ist aber kein Zähler.
BILANZ_STATISTIK = frozenset({
    "pv_prognose_heute", "pv_prognose_morgen",
    *(f"pv_prognose_tag_{n}" for n in range(3, 8)),
    "verbleibende_energie", "pv_treffer_gestern", "pv_treffer_schnitt",
})

# Attribute einzelner Bilanz-Sensoren (Schlüssel wie oben)
BILANZ_ATTRIBUTE: dict[str, Any] = {
    "pv_prognose_heute": lambda b: _roh(b, 0),
    "pv_prognose_morgen": lambda b: _roh(b, 1),
    # Tag 3 bis 7: roh daneben und in Worten, ob schon korrigiert (0.15.0)
    **{f"pv_prognose_tag_{n}": (lambda b, o=n - 1: {
        "roh": _kwh(b.bilanz.prognose_spaeter_roh(o)), "stand": b.bilanz.stand_spaeter})
       for n in range(3, 8)},
    "akku_voll_um": lambda b: {"stand": b.bilanz.voll_stand},
    "pv_vertrauen": lambda b: {"stand": b.bilanz.stand_korrektur},
    "pv_fehler": lambda b: {"stand": b.bilanz.stand_fehler},
    "pv_treffer_gestern": lambda b: _treffer(b.bilanz.treffer_gestern),
    "pv_treffer_schnitt": lambda b: _treffer(b.bilanz.treffer_schnitt),
}


class BilanzSensor(BrainEntity, SensorEntity):
    """Ein Wert der Tagesbilanz (tagesbilanz.py). Nur Anzeige – die
    Zuteilung nutzt ihn (noch) nicht."""

    def __init__(self, brain: Brain, schluessel: str, wert: Any, einheit: str | None,
                 klasse: Any, kategorie: Any, icon: str) -> None:
        super().__init__(brain, schluessel, HAUPT_IDS[schluessel])
        self._wert = wert
        self._attribute = BILANZ_ATTRIBUTE.get(schluessel)
        self._attr_native_unit_of_measurement = einheit
        self._attr_device_class = klasse
        self._attr_entity_category = kategorie
        self._attr_icon = icon
        if klasse == SensorDeviceClass.ENUM:
            self._attr_options = list(VERFAHREN)
        if (klasse in (SensorDeviceClass.POWER, SensorDeviceClass.TEMPERATURE)
                or schluessel in BILANZ_STATISTIK):
            # Für Statistik (Leistung auch für einen Integral-Helfer, kWh)
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> Any:
        wert = self._wert(self.brain)
        # "and"-Kette liefert bei fehlendem Ergebnis None statt False
        return None if wert is False else wert

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        return self._attribute(self.brain) if self._attribute else None


# ---- Lernende Lasten (lastlernen.py) -----------------------------------------

class _LernSensor(LastEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_state_class = SensorStateClass.MEASUREMENT


class LeistungGelerntSensor(_LernSensor):
    """Gelernte Leistung im Betrieb (80-%-Quantil). Unbekannt, solange noch
    zu wenig gelernt ist – dann gilt die eingetragene Leistung."""

    _attr_icon = "mdi:school-outline"

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "leistung_gelernt")

    @property
    def native_value(self) -> float | None:
        stand = self.brain.lernstand.get(self.last.kennung)
        return None if stand is None else stand[0]


class EinschaltenAbSensor(_LernSensor):
    """Einschaltschwelle = gelernte (sonst eingetragene) Leistung + 10 %."""

    _attr_icon = "mdi:transmission-tower-import"

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "einschalten_ab")

    @property
    def native_value(self) -> float | None:
        stand = self.brain.lernstand.get(self.last.kennung)
        return None if stand is None else stand[1]


# ---- Hausakku (hausakku.py) -------------------------------------------------------

def _nacht(b: Brain, feld: str) -> Any:
    return b.hausakku.nacht.get(feld) if b.hausakku else None


# (Schlüssel, Wert, Einheit, Geräteklasse, Icon)
HAUSAKKU: tuple[tuple[str, Any, Any, Any, str], ...] = (
    ("ziel_soc", lambda b: b.hausakku.ziel.soc if b.hausakku and b.hausakku.ziel else None,
     PERCENTAGE, None, "mdi:battery-arrow-up"),
    ("ziel_herleitung", lambda b: (b.hausakku.ziel.herleitung[:255]
                                   if b.hausakku and b.hausakku.ziel else None),
     None, None, "mdi:calculator-variant-outline"),
    ("ladestart", lambda b: b.hausakku.start if b.hausakku else None,
     None, SensorDeviceClass.TIMESTAMP, "mdi:clock-start"),
    ("soc_prognose", lambda b: b.hausakku.soc_prognose if b.hausakku else None,
     PERCENTAGE, None, "mdi:battery-clock-outline"),
    ("ladestatus", lambda b: b.hausakku.status if b.hausakku else None,
     None, None, "mdi:information-outline"),
    ("nacht_kwh", lambda b: _nacht(b, "kwh"),
     UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, "mdi:transmission-tower-import"),
    ("nacht_start_soc", lambda b: _nacht(b, "start_soc"), PERCENTAGE, None, "mdi:battery-low"),
    ("nacht_ziel_soc", lambda b: _nacht(b, "ziel_soc"), PERCENTAGE, None, "mdi:battery-high"),
    ("letzte_vollladung", lambda b: b.hausakku.letzte_voll if b.hausakku else None,
     None, SensorDeviceClass.DATE, "mdi:calendar-check"),
)


class HausakkuSensor(LastEntity, SensorEntity):
    """Ein Wert der Nachladung (hausakku.py)."""

    def __init__(self, brain: Brain, last: Last, schluessel: str, wert: Any,
                 einheit: Any, klasse: Any, icon: str) -> None:
        super().__init__(brain, last, schluessel)
        self._wert = wert
        self._attr_native_unit_of_measurement = einheit
        self._attr_device_class = klasse
        self._attr_icon = icon

    @property
    def native_value(self) -> Any:
        return self._wert(self.brain)


# ---- Kosten (seit 0.16.0, kosten.py / kostenrechnung.py) ------------------------

# Gerundet auf Cent bzw. 10 Wh: Die Werte ändern sich in jedem Zyklus;
# feiner gerundet schriebe der Recorder alle 30 s jeden Kosten-Sensor neu.
KOSTEN_ICON = {"auto": "mdi:car-electric", "klima": "mdi:air-conditioner", "pool": "mdi:pool",
               "entfeuchter": "mdi:air-humidifier", "verbraucher": "mdi:power-plug",
               "haus": "mdi:home-lightning-bolt", "gesamt": "mdi:transmission-tower-import"}
EURO = "€"


def _eur(wert: float | None) -> float | None:
    return None if wert is None else round(wert, 2)


def _kosten_sensoren(brain: Brain) -> list[SensorEntity]:
    aus: list[SensorEntity] = []
    for gruppe in brain.kosten.gruppen:
        ids = kosten_ids(gruppe)
        for z in KOSTEN_ZEITRAEUME:
            for art in ("netzkosten", "realkosten"):
                schluessel = f"{art}_{gruppe}_{z}"
                aus.append(KostenSensor(brain, schluessel, ids[schluessel], gruppe, z,
                                        art == "netzkosten"))
        aus.append(RealkostenSummeSensor(brain, gruppe, ids[f"realkosten_{gruppe}"]))
        aus.append(KostenrateSensor(brain, gruppe, ids[f"kostenrate_{gruppe}"]))
    aus.append(AkkuEinkaufspreisSensor(brain))
    # Autarkie (seit 0.17.0)
    for z in KOSTEN_ZEITRAEUME:
        aus += [AutarkieSensor(brain, z), EigenverbrauchSensor(brain, z)]
    aus += [AkkuPvAnteilSensor(brain), EnergieSensor(brain, "verbrauch"),
            EnergieSensor(brain, "autark")]
    return aus


class _KostenBasis(BrainEntity, SensorEntity):
    def __init__(self, brain: Brain, schluessel: str, entity_id: str, gruppe: str) -> None:
        super().__init__(brain, schluessel, entity_id)
        self._gruppe = gruppe
        self._attr_icon = KOSTEN_ICON.get(gruppe)

    @property
    def available(self) -> bool:
        return self.brain.kosten.bereit


class KostenSensor(_KostenBasis):
    """Netz- oder Realkosten einer Gruppe im laufenden Tag/Monat/Jahr.

    state_class total + last_reset: Die Langzeitstatistik sieht den Beginn
    jedes Zeitraums und summiert richtig (wie ein Utility-Meter)."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = EURO
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 2

    def __init__(self, brain: Brain, schluessel: str, entity_id: str, gruppe: str,
                 zeitraum: str, netz: bool) -> None:
        super().__init__(brain, schluessel, entity_id, gruppe)
        self._zeitraum = zeitraum
        self._netz = netz

    @property
    def native_value(self) -> float | None:
        return _eur(self.brain.kosten.buch.wert(
            self._zeitraum, self._gruppe, "netz_eur" if self._netz else "real_eur"))

    @property
    def last_reset(self) -> Any:
        p = self.brain.kosten.buch.periode_von(self._zeitraum)
        return dt_util.start_of_local_day(k.periode_beginn(p)) if p else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        w = self.brain.kosten.buch.werte(self._zeitraum, self._gruppe)
        nacht, tag = w.get("kwh_nacht", 0.0), w.get("kwh_tag", 0.0)
        akku_netz = w.get("kwh_netz_akku", 0.0)
        if self._netz:
            aus = {"kwh_nacht": round(nacht, 2), "kwh_tag": round(tag, 2),
                   "kwh": round(nacht + tag, 2)}
            if self._gruppe in (k.HAUS, k.GESAMT):
                aus["kwh_davon_in_den_akku"] = round(akku_netz, 2)
            return aus
        return {"kwh_netz": round(nacht + tag - akku_netz, 2),
                "kwh_akku": round(w.get("kwh_akku", 0.0), 2),
                "kwh_pv": round(w.get("kwh_pv", 0.0), 2)}


class RealkostenSummeSensor(_KostenBasis):
    """Realkosten einer Gruppe seit Beginn (setzt sensor.realpreis_kosten_*
    fort). state_class total ohne last_reset: nur die Änderung zählt."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = EURO
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 2

    def __init__(self, brain: Brain, gruppe: str, entity_id: str) -> None:
        super().__init__(brain, f"realkosten_{gruppe}", entity_id, gruppe)

    @property
    def native_value(self) -> float | None:
        return round(self.brain.kosten.buch.summe(self._gruppe), 3)


class KostenrateSensor(_KostenBasis):
    """Was die Gruppe gerade kostet (Realpreis), €/h; Netzkosten als Attribut."""

    _attr_native_unit_of_measurement = f"{EURO}/h"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 3

    def __init__(self, brain: Brain, gruppe: str, entity_id: str) -> None:
        super().__init__(brain, f"kostenrate_{gruppe}", entity_id, gruppe)

    @property
    def native_value(self) -> float | None:
        r = self.brain.kosten.raten.get(self._gruppe)
        return None if r is None else round(r[0], 3)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        kr = self.brain.kosten
        r = kr.raten.get(self._gruppe)
        aus: dict[str, Any] = {"netz_eur_h": None if r is None else round(r[1], 3)}
        if self._gruppe == k.GESAMT:
            aus["tarif"] = kr.tarif
            aus["stand"] = kr.stand or "rechnet"
        return aus


class AkkuEinkaufspreisSensor(BrainEntity, SensorEntity):
    """Mittlerer Einkaufspreis des Hausakku-Inhalts (ersetzt den Helfer
    input_number.realpreis_akku_einkaufspreis)."""

    _attr_native_unit_of_measurement = "ct/kWh"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:home-battery"

    def __init__(self, brain: Brain) -> None:
        super().__init__(brain, "akku_einkaufspreis", HAUPT_IDS["akku_einkaufspreis"])

    @property
    def native_value(self) -> float | None:
        p = self.brain.kosten.akku_preis
        return None if p is None else round(p * 100, 3)


# ---- Autarkie (seit 0.17.0, kosten.py AUTARKIE) ----------------------------------

def _prozent(wert: float | None) -> float | None:
    return None if wert is None else round(wert, 1)


class _AnteilSensor(BrainEntity, SensorEntity):
    """Autarkie oder Eigenverbrauch im laufenden Tag/Monat/Jahr, in %.

    state_class measurement: ein Prozentwert lässt sich nicht aufsummieren;
    die Jahreskarte nimmt dafür die Energiezähler (EnergieSensor)."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0

    def __init__(self, brain: Brain, art: str, zeitraum: str) -> None:
        super().__init__(brain, f"{art}_{zeitraum}", HAUPT_IDS[f"{art}_{zeitraum}"])
        self._zeitraum = zeitraum

    @property
    def available(self) -> bool:
        return self.brain.kosten.bereit

    def _werte(self, gruppe: str = k.GESAMT) -> dict[str, float]:
        return self.brain.kosten.buch.werte(self._zeitraum, gruppe)

    def _seit(self) -> dict[str, Any]:
        """Attribut "seit", solange der Zeitraum vor der Autarkie-Zählung
        begann (Martin 21.12.: ab jetzt neu zählen) – sonst leer."""
        kr = self.brain.kosten
        seit, p = kr.autarkie_seit, kr.buch.periode_von(self._zeitraum)
        if seit and p and seit > k.periode_beginn(p).isoformat():
            return {"seit": seit}
        return {}


class AutarkieSensor(_AnteilSensor):
    """Anteil des Verbrauchs aus eigener PV – Akkustrom nur mit seinem
    PV-Anteil. Attribute: je Gruppe, kWh und wie Kostal rechnen würde."""

    _attr_icon = "mdi:home-lightning-bolt-outline"

    def __init__(self, brain: Brain, zeitraum: str) -> None:
        super().__init__(brain, "autarkie", zeitraum)

    @property
    def native_value(self) -> float | None:
        return _prozent(k.autarkie(self._werte()))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        w = self._werte()
        aus: dict[str, Any] = {
            "kwh_autark": round(w.get("kwh_autark", 0.0), 2),
            "kwh_verbrauch": round(w.get("kwh_verbrauch", 0.0), 2),
            "wie_kostal": _prozent(k.wie_kostal(w)),
        }
        for g in self.brain.kosten.gruppen:
            if g != k.GESAMT:
                aus[g] = _prozent(k.autarkie(self._werte(g)))
        return {**aus, **self._seit()}


class EigenverbrauchSensor(_AnteilSensor):
    """Anteil der PV-Erzeugung (Dach + Nebenanlagen), der nicht ins Netz ging."""

    _attr_icon = "mdi:solar-power-variant"

    def __init__(self, brain: Brain, zeitraum: str) -> None:
        super().__init__(brain, "eigenverbrauch", zeitraum)

    @property
    def native_value(self) -> float | None:
        return _prozent(k.eigenverbrauch(self._werte()))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        w = self._werte()
        return {"kwh_pv_erzeugt": round(w.get("kwh_pv_erzeugt", 0.0), 2),
                "kwh_einspeisung": round(w.get("kwh_einspeisung", 0.0), 2),
                **self._seit()}


class AkkuPvAnteilSensor(BrainEntity, SensorEntity):
    """Wie viel des Hausakku-Inhalts aus PV stammt (Rest: Netz), in %."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0
    _attr_icon = "mdi:battery-heart-variant"

    def __init__(self, brain: Brain) -> None:
        super().__init__(brain, "akku_pv_anteil", HAUPT_IDS["akku_pv_anteil"])

    @property
    def available(self) -> bool:
        return self.brain.kosten.bereit

    @property
    def native_value(self) -> float | None:
        return round(self.brain.kosten.akku_pv * 100, 1)


class EnergieSensor(BrainEntity, SensorEntity):
    """Verbrauch bzw. davon autark seit Beginn (kWh, steigt nur). Für die
    Langzeitstatistik: Die Jahreskarte summiert die Tagesänderungen."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 2

    def __init__(self, brain: Brain, wert: str) -> None:
        super().__init__(brain, f"energie_{wert}", HAUPT_IDS[f"energie_{wert}"])
        self._wert = f"kwh_{wert}"
        self._attr_icon = "mdi:solar-power" if wert == "autark" else "mdi:home-lightning-bolt"

    @property
    def available(self) -> bool:
        return self.brain.kosten.bereit

    @property
    def native_value(self) -> float | None:
        return round(self.brain.kosten.buch.energie(self._wert), 2)


def _ladung_attribute(ladung: dict[str, Any] | None) -> dict[str, Any]:
    if not ladung:
        return {}
    aus = {s: round(ladung.get(s, 0.0), 2)
           for s in ("kwh_pv", "kwh_akku", "kwh_nacht", "kwh_tag")}
    aus["kwh"] = round(k.ladung_kwh(ladung), 2)
    aus["text"] = k.ladung_text(ladung)
    for s in ("beginn", "ende"):
        if ladung.get(s):
            aus[s] = ladung[s]
    return aus


class LadekostenSensor(LastEntity, SensorEntity):
    """Kosten der laufenden Ladung (Einstecken bis Ausstecken), Realpreis.
    0 = kein Auto eingesteckt."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = EURO
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:cash-clock"

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "ladekosten")

    @property
    def available(self) -> bool:
        return self.brain.kosten.bereit

    @property
    def native_value(self) -> float | None:
        ladung = self.brain.kosten.ladung(self.last.kennung)
        return 0.0 if ladung is None else _eur(ladung.get("eur", 0.0))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return _ladung_attribute(self.brain.kosten.ladung(self.last.kennung))


class LetzteLadungSensor(LastEntity, SensorEntity):
    """Kosten der letzten abgeschlossenen Ladung (ersetzt den Helfer
    input_text.ev_ladekosten_letzte_session; Kurzform im Attribut "text")."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = EURO
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:cash-check"

    def __init__(self, brain: Brain, last: Last) -> None:
        super().__init__(brain, last, "letzte_ladung")

    @property
    def native_value(self) -> float | None:
        ladung = self.brain.kosten.letzte(self.last.kennung)
        return None if ladung is None else _eur(ladung.get("eur", 0.0))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return _ladung_attribute(self.brain.kosten.letzte(self.last.kennung))

