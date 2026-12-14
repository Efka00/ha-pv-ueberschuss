"""Konstanten der Integration PV-Überschuss.

Version 0.6.0

Changelog:
    0.1.0  2026-12-04  Grundgerüst: Quellen und Regler des Hauptentry,
                       Ersatzwerte, Takt, Karenz.
    0.2.0  2026-12-04  Alte Helfer, aus denen Phase 2 einmalig Startwerte
                       übernimmt (Pool-Laufzeit, Klima-Betriebsart).
    0.3.0  2026-12-05  Wallbox: Lademerker, PV-Freigabe, Brain-Freigabe.
    0.4.0  2026-12-05  PV-Prognose als Quellen (Ladeplan, später Hausakku).
    0.4.1  2026-12-05  Startwerte der SOC-Schätzung (Puffer, Schätzfehler).
    0.5.0  2026-12-10  Tagesbilanz: Quellen Grundverbrauch und PV-Ist,
                       Akku-Kapazität.
    0.6.0  2026-12-14  Netz-Limit: Quelle Netzbezug am Zähler und Limit in W
                       (Hauptsicherung 3×35 A, nur die Wallboxen drosseln).
"""

from __future__ import annotations

DOMAIN = "pv_ueberschuss"

# Subentry-Typ für Lasten (siehe config_flow.LastSubentryFlow)
SUBENTRY_LAST = "last"

# Schlüssel in den Subentry-Daten neben den Lasttyp-Feldern
CONF_KENNUNG = "kennung"
CONF_TYP = "typ"

# ---- Hauptentry: Quellen --------------------------------------------------
#
# Standardwerte = die Entities, die pv_allocator.py v2.0 hart verdrahtet hat.

CONF_UEBERSCHUSS = "ueberschuss"     # (Einspeisung + Batterieladung) * 0,9
CONF_SOC = "soc"                     # Hausakku-SOC in %
CONF_BEZUG = "bezug"                 # Netzbezug + Akku-Entladung = Abwurfsignal
CONF_EINSPEISUNG = "einspeisung"     # echte Netzeinspeisung (MinSOC-Bypass)
CONF_TAGESMAX = "tagesmax"           # Tagesmax-PROGNOSE heute (°C)

QUELLEN_STANDARD: dict[str, str] = {
    CONF_UEBERSCHUSS: "sensor.pv_reserve_total",
    CONF_SOC: "sensor.plenticore_battery_soc",
    CONF_BEZUG: "sensor.plenticore_bezug",
    CONF_EINSPEISUNG: "sensor.ksem_active_power_to_grid",
    CONF_TAGESMAX: "input_number.wetter_tagesmax_heute_prognose",
}

# ---- Hauptentry: PV-Prognose (seit 0.4.0) ----------------------------------
#
# Nur gelesen – prognostizieren tun Solcast und Forecast.Solar selbst.
# Eine Auswahl für alle, die sie brauchen (Ladeplan, später Hausakku).
# Optional: leer = nicht genutzt. Fehlt der Schlüssel (Entry älter als
# 0.8.0), gilt der Standard – das sind die Sensoren, die die AppDaemon-App
# ev_minsoc_planer gelesen hat.
# Die Hauptprognose (Dach, Solcast) muss das Attribut detailedHourly tragen:
# Aus ihm kommt die FORM des Tages (Anteil vor/nach dem Fensterende). Die
# Zusatzprognose (Carport, Forecast.Solar) liefert nur Tageswerte und wird
# mit derselben Form aufgeteilt.
CONF_PROGNOSE_HEUTE = "prognose_heute"
CONF_PROGNOSE_MORGEN = "prognose_morgen"
CONF_PROGNOSE2_HEUTE = "prognose2_heute"
CONF_PROGNOSE2_MORGEN = "prognose2_morgen"

PROGNOSE_STANDARD: dict[str, str] = {
    CONF_PROGNOSE_HEUTE: "sensor.solcast_pv_forecast_prognose_heute",
    CONF_PROGNOSE_MORGEN: "sensor.solcast_pv_forecast_prognose_morgen",
    CONF_PROGNOSE2_HEUTE: "sensor.energy_production_today",
    CONF_PROGNOSE2_MORGEN: "sensor.energy_production_tomorrow",
}

# ---- Hauptentry: Tagesbilanz (seit 0.5.0) -----------------------------------
#
# Optional wie die Prognose (fehlt der Schlüssel -> Standard, "" -> aus).
# Grundverbrauch = Hausverbrauch OHNE die Lasten des Brains: Daraus lernt
# die Integration ihr Verbrauchsprofil (prognose.py). PV-Ist = Leistung
# aller Module; daraus der Tagesertrag für die Kalibrierung der Prognose.
CONF_VERBRAUCH = "verbrauch"
CONF_PV_IST = "pv_ist"
BILANZ_QUELLEN: dict[str, str] = {
    CONF_VERBRAUCH: "sensor.hausleistung_basis",
    CONF_PV_IST: "sensor.sw_sum_of_all_pv_inputs",
}
# Nutzbarer Inhalt des Hausakkus (BYD, wie sensor.verbleibende_energie)
CONF_AKKU_KAPAZITAET = "akku_kapazitaet"
AKKU_KAPAZITAET_STANDARD = 12.8

# Netz-Limit (seit 0.6.0): Bezug AM ZÄHLER (KSEM), nicht der Bezug des
# Wechselrichters (sensor.plenticore_bezug zeigt auch ohne Netzbezug Werte).
# Leer = kein Limit. Limit: 3×35 A ≈ 24 kW minus Puffer.
CONF_NETZ_BEZUG = "netz_bezug"
NETZ_QUELLEN: dict[str, str] = {CONF_NETZ_BEZUG: "sensor.ksem_active_power_from_grid"}
CONF_NETZ_LIMIT = "netz_limit"
NETZ_LIMIT_STANDARD = 22000

# Alle optionalen Entity-Quellen des Hauptentry (Formular, Speichern)
OPTIONALE_QUELLEN: dict[str, str] = {**PROGNOSE_STANDARD, **BILANZ_QUELLEN, **NETZ_QUELLEN}

# ---- Hauptentry: globale Regler -------------------------------------------
#
# Phase 1: Verweise auf die bestehenden Helfer. Phase 2: eigene
# number-/switch-Entities der Integration.

CONF_ENGAGE_DELAY = "engage_delay"
CONF_DISENGAGE_DELAY = "disengage_delay"
CONF_EV_HEADROOM = "ev_headroom"
CONF_EV_LAEDT_AB = "ev_laedt_ab"
CONF_RIDE_THROUGH = "ride_through_abwurf"
CONF_ENGAGE_CONFIRM = "engage_confirm"
CONF_EINSPEISE_FREI = "einspeise_minsoc_frei"
CONF_GREEDY = "greedy_verdraengung"

REGLER_STANDARD: dict[str, str] = {
    CONF_ENGAGE_DELAY: "input_number.brain_engage_delay",
    CONF_DISENGAGE_DELAY: "input_number.brain_disengage_delay",
    CONF_EV_HEADROOM: "input_number.brain_ev_headroom",
    CONF_EV_LAEDT_AB: "input_number.brain_ev_laedt_ab",
    CONF_RIDE_THROUGH: "input_number.brain_ride_through_abwurf",
    CONF_ENGAGE_CONFIRM: "input_number.brain_engage_confirm",
    CONF_EINSPEISE_FREI: "input_number.brain_einspeise_minsoc_frei",
    CONF_GREEDY: "input_boolean.brain_greedy_verdraengung",
}

# Ersatzwerte, falls ein Regler-Helfer dauerhaft fehlt.
#
# WARUM DIESE WERTE: Im Altsystem standen hier eigene Code-Defaults
# (Engage-Delay 300 s, Einspeise-Schwelle 200 W), die NICHT zu den
# eingestellten Helfern passten. Fiel ein Helfer weg, änderte sich das
# Verhalten still. Jetzt = Helferstand vom 04.12.2026, dazu eine Reparatur-
# meldung, damit der Ausfall auffällt.
REGLER_ERSATZ: dict[str, float] = {
    CONF_ENGAGE_DELAY: 120.0,
    CONF_DISENGAGE_DELAY: 90.0,
    CONF_EV_HEADROOM: 11000.0,
    CONF_EV_LAEDT_AB: 300.0,
    CONF_RIDE_THROUGH: 60.0,
    CONF_ENGAGE_CONFIRM: 60.0,
    CONF_EINSPEISE_FREI: 300.0,
    CONF_GREEDY: 1.0,          # an
}

# ---- Zeiten ----------------------------------------------------------------

# Rechentakt wie im Altsystem (run_every 30 s) plus Zustandsänderungen der
# Quellen.
TAKT_S = 30

# Fehlwert-Karenz: So lange gilt bei unavailable/unknown der letzte gültige
# Wert. Zwei Takte – ein Modbus-Aussetzer darf keine Entscheidung kippen
# ("ein einzelner Messwert darf nie eine Last schalten").
# AUSNAHME EV-Budget: Karenz 0, siehe eingaben.py.
KARENZ_S = 60

# ---- Alte Helfer als Startwerte (Phase 2) -----------------------------------
#
# Nur beim ersten Start gelesen. Fehlen sie, gilt der Standard. Danach
# hängt nichts mehr an ihnen.

ALT_POOL_LAUFZEIT = "sensor.poolpumpe_laufzeit_heute"
ALT_KLIMA_BETRIEBSART = "input_select.klimaanlagen_vorwahl"
ALT_EV_LADEMERKER = "input_select.ev1_lademerker"
ALT_EV_PV_FREI = "input_boolean.pv_vorhanden_ev1"
ALT_EV_FREIGABE = "input_boolean.freigabe_ev1"
ALT_SOC_PUFFER = "input_number.ev1_soc_puffer"
ALT_ZAEHLER_PUFFER = "input_number.ev1_zaehlerstand_puffer"
ALT_SCHAETZFEHLER = "input_number.ev1_soc_schaetzfehler"
