"""Konstanten der Integration PV-Überschuss.

Version 0.10.0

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
    0.7.0  2026-12-16  Hausverbrauch als Quelle: Den Grundverbrauch rechnet die
                       Integration selbst (Template-Helfer entfällt). Überschuss
                       und Bezug aus der Akku-Leistung selbst gerechnet,
                       Tagesmax direkt aus der Wettervorhersage, die globalen
                       Regler sind eigene Entities (Helfer nur noch Startwert).
                       PV-Ist mit Nebenanlagen (CONF_PV_ZUSATZ), Hausverbrauch
                       selbst gerechnet, PV_NEUSTART für den Lernstand.
    0.7.1  2026-12-16  Rückfall-Quellen ohne Vorbelegung: Überschuss, Bezug,
                       Tagesmax, Hausverbrauch und Grundverbrauch (alt) stehen
                       im Formular einer neuen Anlage leer. Die alten Helfer
                       dahinter sind gelöscht.
    0.8.0  2026-12-16  PV-Prognose als LISTEN je Tag (alle Anlagen, jede mit
                       eigener Tagesform, pvprognose.py). Standard: Open-Meteo
                       Solar Forecast für Dach, Carport, Spielhaus. Die Felder
                       "zusätzlich" (prognose2_*) entfallen; alte Einträge
                       werden beim Lesen übernommen (prognose_ids).
    0.8.1  2026-12-16  Standard "PV-Erzeugung Dach" ist der DC-Eingang des
                       Wechselrichters (sensor.plenticore_sum_power_of_all_
                       pv_dc_inputs). Der bisherige Standard sw_sum_of_all_
                       pv_inputs ("PV – Ertrag Gesamt") enthält Carport und
                       Spielhaus schon – mit den Nebenanlagen zählten sie
                       doppelt.
    0.9.0  2026-12-17  CONF_GREEDY entfällt (gezielte Verdrängung, logik.py).
                       Neu CONF_LEITUNG: gemeinsame Leitung der Wallboxen in A
                       je Phase (Standard 16 A = 11 kW). ERSTE_WALLBOX: nur
                       sie übernimmt Startwerte aus den ev1_*-Helfern.
    0.10.0 2026-12-18  Kosten (kosten.py): Quellen Strompreis, Wirkungsgrad und
                       Gesundheit des Hausakkus; alte Zähler, aus denen die
                       Kosten einmal ihre Startwerte übernehmen.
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
# Sie dienen zweimal: als Vorschlag im Formular einer NEUEN Anlage und als
# Wert, wenn einem älteren Entry der Schlüssel fehlt.
#
# Seit 0.7.1 haben die Rückfall-Quellen KEINEN Standard mehr (""). WARUM:
# Die Helfer dahinter (sensor.pv_reserve_total, sensor.plenticore_bezug,
# input_number.wetter_tagesmax_heute_prognose, sensor.haus_eigenbedarf,
# sensor.hausleistung_basis) sind gelöscht bzw. werden es; die Integration
# rechnet die Werte selbst. Ein Vorschlag auf eine nicht vorhandene Entity
# brachte bei einer Neuinstallation nur "Eingänge fehlen".

# Seit 0.7.0 rechnet die Integration Überschuss, Bezug und Tagesmax selbst
# (siehe unten). Diese drei Quellen sind nur noch der RÜCKFALL, falls die
# eigene Rechnung keinen Wert hat – im Formular optional und leerbar, damit
# die alten Template-Helfer gelöscht werden können.
CONF_UEBERSCHUSS = "ueberschuss"     # (Einspeisung + Batterieladung) * 0,9
CONF_SOC = "soc"                     # Hausakku-SOC in %
CONF_BEZUG = "bezug"                 # Netzbezug + Akku-Entladung = Abwurfsignal
CONF_EINSPEISUNG = "einspeisung"     # echte Netzeinspeisung (MinSOC-Bypass)
CONF_TAGESMAX = "tagesmax"           # Tagesmax-PROGNOSE heute (°C)

QUELLEN_STANDARD: dict[str, str] = {
    CONF_UEBERSCHUSS: "",                    # Rückfall, kein Standard (0.7.1)
    CONF_SOC: "sensor.plenticore_battery_soc",
    CONF_BEZUG: "",                          # Rückfall, kein Standard (0.7.1)
    CONF_EINSPEISUNG: "sensor.ksem_active_power_to_grid",
    CONF_TAGESMAX: "",                       # Rückfall, kein Standard (0.7.1)
}

# ---- Hauptentry: PV-Prognose (seit 0.4.0, Listen seit 1.0.0) ------------------
#
# Nur gelesen – prognostizieren tut die Prognose-Integration selbst. Eine
# Auswahl für alle, die sie brauchen (Ladeplan, Tagesbilanz, Hausakku).
#
# Seit 1.0.0 je Tag eine LISTE: ein Tages-Sensor je Anlage, alle Anlagen,
# die auch im PV-Ist stecken (sonst lernt die Korrektur einen falschen
# Faktor). Jeder Sensor trägt seine Stundenwerte als Attribut (wh_period
# bei Open-Meteo/Forecast.Solar, detailedHourly bei Solcast), daraus die
# Tagesform je Anlage (pvprognose.py). Leer = keine Prognose.
#
# WARUM Open-Meteo als Standard: Martin hat am 14.12.2026 alles auf
# Open-Meteo Solar Forecast umgestellt (eine Quelle, alle Flächen je
# Anlage eingetragen, keine eigene Dämpfung – die Korrektur macht allein
# die Lernschicht). Solcast dämpft selbst nach; beides zusammen hätte
# doppelt korrigiert.
CONF_PROGNOSE_HEUTE = "prognose_heute"
CONF_PROGNOSE_MORGEN = "prognose_morgen"
# Bis 0.15: Zusatzprognose ohne Stundenwerte (Carport, Forecast.Solar).
# Nur noch zum Übernehmen alter Einträge gelesen (prognose_ids).
CONF_PROGNOSE2_HEUTE = "prognose2_heute"
CONF_PROGNOSE2_MORGEN = "prognose2_morgen"

PROGNOSE_STANDARD: dict[str, list[str]] = {
    CONF_PROGNOSE_HEUTE: ["sensor.pv_dach_energy_production_today",
                          "sensor.pv_carport_energy_production_today",
                          "sensor.pv_spielhaus_energy_production_today"],
    CONF_PROGNOSE_MORGEN: ["sensor.pv_dach_energy_production_tomorrow",
                           "sensor.pv_carport_energy_production_tomorrow",
                           "sensor.pv_spielhaus_energy_production_tomorrow"],
}
_PROGNOSE_ALT_ZUSATZ = {CONF_PROGNOSE_HEUTE: CONF_PROGNOSE2_HEUTE,
                        CONF_PROGNOSE_MORGEN: CONF_PROGNOSE2_MORGEN}


def prognose_ids(daten: dict, schluessel: str) -> list[str]:
    """Prognose-Sensoren eines Tags aus den Daten des Hauptentry.

    Fehlt der Schlüssel (Entry älter als 0.8.0): Standard. Ein einzelner
    Text (Entry bis 0.15): diese Entity plus die alte Zusatzprognose –
    so läuft ein altes System nach dem Update unverändert weiter, bis
    jemand "Anlage einstellen" speichert."""
    if schluessel not in daten:
        return list(PROGNOSE_STANDARD[schluessel])
    wert = daten[schluessel]
    if isinstance(wert, str):
        alt = daten.get(_PROGNOSE_ALT_ZUSATZ[schluessel])
        return [e for e in (wert, alt) if isinstance(e, str) and e]
    return [e for e in (wert or []) if isinstance(e, str) and e]

# ---- Hauptentry: Tagesbilanz (seit 0.5.0) -----------------------------------
#
# Optional wie die Prognose (fehlt der Schlüssel -> Standard, "" -> aus).
# Grundverbrauch = Hausverbrauch OHNE die Lasten des Brains: Daraus lernt
# die Integration ihr Verbrauchsprofil (prognose.py). PV-Ist = Leistung
# aller Module; daraus der Tagesertrag für die Kalibrierung der Prognose.
#
# Seit 0.7.0: Hausverbrauch GESAMT (Wechselrichter). Den Grundverbrauch
# rechnet die Integration selbst: Hausverbrauch minus alle Lasten des
# Brains (prognose.grundverbrauch). Der
# alte Grundverbrauch-Sensor gilt nur noch, wenn Hausverbrauch leer ist.
#
# Seit 0.7.0 außerdem (Umbau der PV-Messung am 14./15.12.2026):
# * PV-Ist = Dach (Wechselrichter, DC) PLUS die Nebenanlagen (Carport,
#   Spielhaus – eigene Wechselrichter mit Shelly). Vorher nur das Dach,
#   die Prognose enthielt aber den Carport -> der gelernte Faktor konnte
#   nie bei 1 landen.
# * Hausverbrauch rechnet die Integration selbst: PV gesamt + Netzbezug −
#   Einspeisung + Akku-Leistung (negativ = laden). sensor.haus_eigenbedarf
#   kannte nur das Dach. Der Sensor im Feld "Hausverbrauch" ist Rückfall.
CONF_HAUSVERBRAUCH = "hausverbrauch"
CONF_VERBRAUCH = "verbrauch"
CONF_PV_IST = "pv_ist"
BILANZ_QUELLEN: dict[str, str] = {
    CONF_HAUSVERBRAUCH: "",                  # Rückfall, kein Standard (0.7.1)
    CONF_VERBRAUCH: "",                      # Rückfall, kein Standard (0.7.1)
    # NUR das Dach: Die Nebenanlagen kommen über CONF_PV_ZUSATZ dazu. Nicht
    # sensor.sw_sum_of_all_pv_inputs – der enthält sie schon (bis 1.0.1 der
    # Standard, Carport und Spielhaus zählten doppelt).
    CONF_PV_IST: "sensor.plenticore_sum_power_of_all_pv_dc_inputs",
}
# Liste (mehrere Entities); fehlt der Schlüssel -> Standard, [] -> keine
CONF_PV_ZUSATZ = "pv_ist_zusatz"
PV_ZUSATZ_STANDARD: list[str] = ["sensor.au_cp_solarmodul_power",   # Carport
                                 "sensor.au_gt_steckdose_power"]    # Spielhaus
# Ab diesem Tag gelten PV-Ist und Prognose in der heutigen Form. Ältere
# Stunden im Lernarchiv passen nicht dazu (nur Dach, alte Solcast-Flächen)
# und werden einmal verworfen (tagesbilanz.py, Lernstand v4).
PV_NEUSTART = "2026-12-15"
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

# Gemeinsame Leitung der Wallboxen (seit 1.1.0): Höchststrom je Phase für
# ALLE Wallboxen zusammen. Bei Martin hängt eine zweite go-e am selben
# 2,5-mm²-Kabel (16-A-Sicherung): Beide zusammen höchstens 16 A je Phase.
# Mit einer Wallbox ändert sich nichts (die lädt ohnehin höchstens 16 A).
# Mindestens 12 A: Zwei Autos müssen je 6 A bekommen können.
CONF_LEITUNG = "wallbox_leitung"
LEITUNG_STANDARD = 16

# ---- Hauptentry: eigene Rechnung statt Template-Helfer (seit 0.7.0) ----------
#
# Akku-Leistung des Wechselrichters, NEGATIV = laden (Kostal battery_power,
# wie im alten Template "Batterie Ladeleistung": -p wenn p < 0). Daraus:
#   Überschuss = (Einspeisung + Akku-Ladung) × 0,9   (wie sensor.pv_reserve_total)
#   Bezug      = Netzbezug am Zähler + Akku-Entladung (wie sensor.plenticore_bezug)
# Die 0,9 sind der Sicherheitsabschlag des Altsystems (Messung schwankt,
# lieber eine Last zu spät als Netzbezug).
CONF_AKKU_LEISTUNG = "akku_leistung"
AKKU_QUELLEN: dict[str, str] = {CONF_AKKU_LEISTUNG: "sensor.plenticore_battery_power"}
UEBERSCHUSS_FAKTOR = 0.9

# Wettervorhersage für die Tagesmax-Prognose (ersetzt die Automation "Wetter:
# Tagesmax-Prognose in Helfer schreiben" samt Helfer; wetter.py).
CONF_WETTER = "wetter"
WETTER_QUELLEN: dict[str, str] = {CONF_WETTER: "weather.forecast_home"}

# Kosten (seit 1.2.0, kosten.py). Strompreis in €/kWh (oder ct/kWh, laut
# Einheit); Zeitslots im Attribut "timeslots" bestimmen den Tarif nacht/tag
# (Octopus Germany: GO 00–05 Uhr). Wirkungsgrad (%) und Gesundheit (%) des
# Hausakkus für den Akku-Einkaufspreis; fehlen sie: 90 % bzw. 100 %.
# Leer Strompreis = keine Kostenrechnung.
CONF_STROMPREIS = "strompreis"
CONF_AKKU_ETA = "akku_wirkungsgrad"
CONF_AKKU_SOH = "akku_gesundheit"
KOSTEN_QUELLEN: dict[str, str] = {
    CONF_STROMPREIS: "sensor.octopus_a_f2991b13_electricity_price",
    CONF_AKKU_ETA: "sensor.byd_eta",
    CONF_AKKU_SOH: "sensor.byd_state_of_health",
}

# Quellen, die im Formular OPTIONAL sind, obwohl sie in QUELLEN_STANDARD
# stehen (Rückfall, siehe oben)
QUELLEN_RUECKFALL = (CONF_UEBERSCHUSS, CONF_BEZUG, CONF_TAGESMAX)
# Hausverbrauch steht in OPTIONALE_QUELLEN (Standard gesetzt, leerbar) und
# ist seit 0.7.0 ebenfalls nur Rückfall.

# Alle optionalen Entity-Quellen des Hauptentry (Formular, Speichern)
# Seit 1.0.0 ohne die Prognose: das sind Listen (eigene Felder im Formular).
OPTIONALE_QUELLEN: dict[str, str] = {**AKKU_QUELLEN, **WETTER_QUELLEN,
                                     **BILANZ_QUELLEN, **NETZ_QUELLEN, **KOSTEN_QUELLEN}

# ---- Hauptentry: globale Regler -------------------------------------------
#
# Seit 0.7.0 eigene number-/switch-Entities am Brain (lasttypen.HAUPT_REGLER),
# Werte im Speicher des Brains. Die Helfer unten liefern nur noch EINMAL den
# Startwert (Schlüssel im Entry = Helfer-ID aus der Phase 1, sonst diese).

CONF_ENGAGE_DELAY = "engage_delay"
CONF_DISENGAGE_DELAY = "disengage_delay"
CONF_EV_HEADROOM = "ev_headroom"
CONF_EV_LAEDT_AB = "ev_laedt_ab"
CONF_RIDE_THROUGH = "ride_through_abwurf"
CONF_ENGAGE_CONFIRM = "engage_confirm"
CONF_EINSPEISE_FREI = "einspeise_minsoc_frei"

REGLER_STANDARD: dict[str, str] = {
    CONF_ENGAGE_DELAY: "input_number.brain_engage_delay",
    CONF_DISENGAGE_DELAY: "input_number.brain_disengage_delay",
    CONF_EV_HEADROOM: "input_number.brain_ev_headroom",
    CONF_EV_LAEDT_AB: "input_number.brain_ev_laedt_ab",
    CONF_RIDE_THROUGH: "input_number.brain_ride_through_abwurf",
    CONF_ENGAGE_CONFIRM: "input_number.brain_engage_confirm",
    CONF_EINSPEISE_FREI: "input_number.brain_einspeise_minsoc_frei",
}

# Standardwerte der globalen Regler, falls es keinen Helfer als Startwert gibt
# (neue Anlage). = Helferstand vom 04.12.2026. Bis 0.14.0 waren das die
# Ersatzwerte bei fehlendem Helfer (samt Reparaturmeldung) – seit die Regler
# eigene Entities sind, kann kein Regler mehr "fehlen".
REGLER_ERSATZ: dict[str, float] = {
    CONF_ENGAGE_DELAY: 120.0,
    CONF_DISENGAGE_DELAY: 90.0,
    CONF_EV_HEADROOM: 11000.0,
    CONF_EV_LAEDT_AB: 300.0,
    CONF_RIDE_THROUGH: 60.0,
    CONF_ENGAGE_CONFIRM: 60.0,
    CONF_EINSPEISE_FREI: 300.0,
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
# Kennung der Wallbox, die aus den ev1_*-Helfern übernommen wurde. Nur sie
# liest beim ersten Start deren Werte; eine zweite Wallbox nicht (seit 1.1.0).
ERSTE_WALLBOX = "wallbox"
ALT_EV_PV_FREI = "input_boolean.pv_vorhanden_ev1"
ALT_EV_FREIGABE = "input_boolean.freigabe_ev1"
ALT_SOC_PUFFER = "input_number.ev1_soc_puffer"
ALT_ZAEHLER_PUFFER = "input_number.ev1_zaehlerstand_puffer"
ALT_SCHAETZFEHLER = "input_number.ev1_soc_schaetzfehler"

# Kosten (seit 1.2.0): Startwerte aus den drei Altsystemen, einmal beim
# ersten Start nach HA-Start (kostenrechnung.py, STARTWERTE). Alte Namen der
# Zeiträume: taeglich/monatlich/jaehrlich.
ALT_KOSTEN_ZEITRAUM = {"tag": "taeglich", "monat": "monatlich", "jahr": "jaehrlich"}
# Netzkosten in € und Netzbezug nach Tarif: Gruppen der alten Zähler
ALT_NETZKOSTEN = "sensor.stromkosten_{gruppe}_{zeitraum}"
ALT_NETZBEZUG = "sensor.netzbezug_{gruppe}_{zeitraum}_{tarif}"
ALT_NETZ_GRUPPEN = ("gesamt", "auto", "klima", "haus")
# Realpreis: Zähler seit 27.11.2026 (state_class total); je Zeitraum die
# Änderung laut Langzeitstatistik
ALT_REALKOSTEN = "sensor.realpreis_kosten_{gruppe}"
ALT_REAL_GRUPPEN = ("auto", "klima", "pool", "haus")
ALT_AKKU_PREIS = "input_number.realpreis_akku_einkaufspreis"     # ct/kWh
ALT_LETZTE_LADUNG = "input_text.ev_ladekosten_letzte_session"    # "0.01 € · 0.05 kWh"
