"""Erzeugt strings.json, translations/de.json und en.json aus einer Quelle.

Version 0.4.0

Changelog:
    0.1.0  2026-12-04  Erste Fassung (lag im Scratchpad).
    0.2.0  2026-12-04  Ins Repo übernommen. Felder des Schalter-Aktors,
                       Entities Priorität/Modus/Schwellen/MinSOC.
    0.3.0  2026-12-04  Pool-Pumpe, Pool-WP, Klima: Felder und Entities.
    0.3.1  2026-12-04  Startzeit/Tagesmax als feste Werte.
    0.4.0  2026-12-05  Wallbox (go-e): Felder, Lademerker, MinSOC Speicher.

WARUM
    Drei Dateien mit fast gleichem Inhalt von Hand zu pflegen geht schief.
    Hier steht jeder Text einmal (deutsch, englisch); der Test
    tests/test_lasttypen.py prüft, dass jedes Feld übersetzt ist.

Aufruf (im Repo-Hauptordner):
    python3 scripts/texte.py
"""
import json
from pathlib import Path
ziel = Path(__file__).resolve().parents[1] / "custom_components" / "pv_ueberschuss"

T = {  # schluessel: (de, en, de_beschreibung, en_beschreibung)
 "ueberschuss": ("PV-Überschuss", "PV surplus", "(Einspeisung + Batterieladung) · 0,9, z. B. sensor.pv_reserve_total.", "(Export + battery charging) · 0.9."),
 "soc": ("Hausakku-SOC", "Home battery SOC", "", ""),
 "bezug": ("Bezug (Netz + Akku-Entladung)", "Draw (grid + battery discharge)", "Abwurfsignal.", "Signal for shedding."),
 "einspeisung": ("Netzeinspeisung", "Grid export", "Für den MinSOC-Bypass bei echter Einspeisung.", "For the min-SOC bypass while exporting."),
 "tagesmax": ("Tagesmax-Prognose heute", "Today's max temperature forecast", "Fehlt der Wert, wird nicht gesperrt (fail-open).", "If missing, nothing is blocked (fail-open)."),
 "engage_delay": ("Engage-Delay", "Engage delay", "", ""),
 "disengage_delay": ("Disengage-Delay", "Disengage delay", "", ""),
 "ev_headroom": ("EV-Headroom", "EV headroom", "", ""),
 "ev_laedt_ab": ("EV lädt ab", "EV charging from", "", ""),
 "ride_through_abwurf": ("Ride-through Abwurf", "Shedding ride-through", "", ""),
 "engage_confirm": ("Engage-Bestätigung", "Engage confirmation", "", ""),
 "einspeise_minsoc_frei": ("Einspeisung MinSOC frei ab", "Export min-SOC bypass from", "", ""),
 "greedy_verdraengung": ("Greedy-Verdrängung", "Greedy displacement", "", ""),
}
L = {
 "freigabe": ("Freigabe", "Release", "Boolean, das der Brain setzt (z. B. input_boolean.freigabe_poolpumpe).", "Boolean set by the brain."),
 "prio": ("Priorität", "Priority", "1 = wird zuletzt abgeworfen.", "1 = shed last."),
 "modus": ("Modus", "Mode", "", ""),
 "modus_an": ("Modus-Wert für Zuteilung", "Mode value for allocation", "Nur bei diesem Wert teilt der Brain zu (meist „Automatik“, Wallbox „PV“).", "The brain only allocates at this value."),
 "ein": ("Einschalten ab", "Switch on from", "Überschuss-Schwelle.", "Surplus threshold."),
 "aus": ("Abwerfen ab Bezug", "Shed from draw", "", ""),
 "minsoc": ("MinSOC Hausakku", "Home battery min SOC", "", ""),
 "leistung": ("Leistungssensor", "Power sensor", "Leer = Nennleistung, solange freigegeben.", "Empty = nominal power while released."),
 "nominal_w": ("Nennleistung", "Nominal power", "", ""),
 "voraussetzung": ("Voraussetzung", "Prerequisite", "Nur frei, wenn diese Last frei ist (z. B. Poolheizung → Poolpumpe).", "Only released if this load is released."),
 "abwurf_verzoegerung": ("Eigener Ride-through Abwurf", "Own shedding ride-through", "Leer = globaler Wert.", "Empty = global value."),
 "startzeit": ("Startzeit-Sperre", "Start time lock", "Vorher keine Freigabe. Leer = keine Sperre.", "No release before. Empty = no lock."),
 "min_tagesmax": ("Mindest-Tagesmax", "Minimum daily max", "Liegt die Tagesmax-Prognose darunter, keine Freigabe (Klimas). Leer = keine Sperre.", "No release if today's forecast is below. Empty = no lock."),
 "steckt": ("Auto gesteckt", "Car plugged in", "", ""),
 "gierig": ("Gierig", "Greedy", "Reserviert EV-Headroom und verdrängt niederpriore Lasten.", "Reserves EV headroom, displaces lower priorities."),
 "minsoc_ev": ("MinSOC Auto (Netz-Boden)", "Car min SOC (grid floor)", "Darunter lädt die Wallbox aus dem Netz (3-phasig, 16 A).", "Below this, charge from grid."),
 "maxsoc_ev": ("MaxSOC Auto", "Car max SOC", "Darüber wird nicht geladen.", "No charging above this."),
 "vollladen": ("Vollladen", "Charge to full", "", ""),
 "spaetschicht": ("Spätschichtmodus", "Late-shift mode", "Erlaubt PV-Laden mit Akku-Unterstützung (PVmitSpeicher).", "Allows charging with battery support."),
 "frc": ("go-e: Laden erzwingen (frc)", "go-e: force state (frc)", "", ""),
 "psm": ("go-e: Phasen (psm)", "go-e: phase mode (psm)", "", ""),
 "amp": ("go-e: Ladestrom (amp)", "go-e: current (amp)", "", ""),
 "acs": ("go-e: Zugangskontrolle (acs)", "go-e: access control (acs)", "", ""),
 "auto_status": ("go-e: Ladestatus", "go-e: car state", "Text „Charging“ = lädt.", ""),
 "soc_auto": ("SOC des Autos", "Car SOC", "Am besten der effektive SOC mit Schätzung (sensor.ev1_soc_effektiv).", ""),
 "restenergie": ("Restenergie Hausakku", "Remaining battery energy", "kWh, für die Spätschicht.", ""),
 "akku_sperre": ("Hausakku-Sperre", "Home battery lock", "Kostal „min home consumption“. Beim Netz-Pflichtladen hoch, damit der Akku nicht ins Auto entlädt.", ""),
 "akku_sperre_laden": ("Sperre beim Netzladen", "Lock while grid charging", "", ""),
 "akku_sperre_normal": ("Sperre sonst", "Lock otherwise", "", ""),
 "phasen_hysterese": ("Hysterese Phasenwechsel", "Phase switch hysteresis", "So lange muss die Vorschau 1- bzw. 3-phasig stehen.", ""),
 "speicher_offset": ("Speicher-Offset", "Battery offset", "Gewollte Akku-Entladung fürs Auto (W).", "Intended battery discharge for the car."),
 "schalter": ("Schalter", "Switch", "Den schaltet die Integration selbst (z. B. switch.gosund_s13).", "The integration switches it itself."),
 "min_laufzeit": ("Mindestlaufzeit", "Minimum runtime", "Gegen Takten: so lange bleibt das Gerät mindestens an.", "Anti-cycling."),
 "min_pause": ("Mindestpause", "Minimum pause", "Gegen Takten: so lange bleibt das Gerät mindestens aus.", "Anti-cycling."),
 "abschaltzeit": ("Abschaltzeit", "Switch-off time", "Danach bleibt die Pumpe in Automatik aus (außer Zwangslauf).", "After this the pump stays off in automatic mode."),
 "zwangslauf": ("Zwangslauf durch", "Forced run by", "Läuft dieser Schalter (Pool-Wärmepumpe), muss die Pumpe laufen – in jedem Modus.", "If this switch is on, the pump must run."),
 "temperatur": ("Wassertemperatur", "Water temperature", "Für die Filtrations-Quota. Leer = keine Quota.", "For the filtration quota. Empty = no quota."),
 "volumen_l": ("Poolvolumen", "Pool volume", "", ""),
 "foerderleistung_lh": ("Förderleistung", "Flow rate", "", ""),
 "grad_je_umwaelzung": ("°C je Umwälzung", "°C per turnover", "Umwälzungen am Tag = Wassertemperatur / dieser Wert.", "Turnovers per day = water temperature / this value."),
 "umwaelz_min": ("Umwälzungen mindestens", "Turnovers minimum", "", ""),
 "umwaelz_max": ("Umwälzungen höchstens", "Turnovers maximum", "", ""),
 "pumpe": ("Pool-Pumpe", "Pool pump", "Trockenlauf-Schutz: Die Wärmepumpe läuft nur mit laufender Pumpe.", "Dry-run protection."),
 "turbo_geraet": ("Turbo: Tuya-Gerät", "Turbo: Tuya device", "localtuya-Geräte-ID. Leer = kein Turbo.", "localtuya device ID. Empty = no turbo."),
 "turbo_dp": ("Turbo: dp", "Turbo: dp", "", ""),
 "turbo_wert": ("Turbo: Wert", "Turbo: value", "z. B. turbo", ""),
 "boost_abend_ende": ("Ende Boost Abend", "End of evening boost", "", ""),
 "boost_morgen_ende": ("Ende Boost Morgen", "End of morning boost", "Am Folgetag, wenn die Zeit schon vorbei ist.", ""),
 "klima": ("Klimaanlage", "Air conditioner", "", ""),
 "nur_kuehlen": ("Nur kühlen", "Cool only", "Folgt nicht der gemeinsamen Betriebsart (z. B. Schlafzimmer).", "Ignores the shared operating mode."),
 "reset_zeit": ("Reset Manuell → Automatik", "Reset manual → automatic", "Täglich zu dieser Zeit. Manuell setzt die Integration, wenn das Gerät von Hand geschaltet wird.", "Daily at this time."),
}
TYPEN = {"generisch": ("Generisch", "Generic"), "pool_pumpe": ("Pool-Pumpe", "Pool pump"),
 "pool_waermepumpe": ("Pool-Wärmepumpe", "Pool heat pump"), "klima": ("Klimaanlage", "Air conditioner"),
 "entfeuchter": ("Luftentfeuchter", "Dehumidifier"), "wallbox": ("Wallbox", "Wallbox")}

def bau(i):
    de = i == 0
    haupt = {k: v[i] for k, v in T.items()}
    haupt_b = {k: v[i+2] for k, v in T.items() if v[i+2]}
    last = {k: v[i] for k, v in L.items()}
    last_b = {k: v[i+2] for k, v in L.items() if v[i+2]}
    def s(titel, besch, data, desc): return {"title": titel, "description": besch, "data": data, "data_description": desc}
    return {
     "config": {
      "abort": {"single_instance_allowed": "PV-Überschuss ist bereits eingerichtet." if de else "Already configured.",
                "reconfigure_successful": "Gespeichert." if de else "Saved."},
      "step": {
       "user": s("PV-Brain einrichten" if de else "Set up PV brain",
                 "Quellen und globale Regler. Lasten legst du danach mit „Last hinzufügen“ an. Der Brain setzt erst etwas um, wenn „Brain aktiv“ an ist." if de else "Sources and global controls. Add loads afterwards.",
                 haupt, haupt_b),
       "reconfigure": s("PV-Brain bearbeiten" if de else "Edit PV brain", "", haupt, haupt_b)}},
     "config_subentries": {"last": {
      "entry_type": "Last" if de else "Load",
      "initiate_flow": {"user": "Last hinzufügen" if de else "Add load"},
      "abort": {"reconfigure_successful": "Gespeichert." if de else "Saved."},
      "error": {
        "kennung_ungueltig": "Nur Kleinbuchstaben, Ziffern und _, Beginn mit Buchstabe." if de else "Lowercase letters, digits and _ only.",
        "kennung_vergeben": "Diese Kennung gibt es schon." if de else "Identifier already used.",
        "kennung_kollision": "Die entity_ids dieser Kennung überschneiden sich mit einer vorhandenen Last." if de else "Entity IDs collide with an existing load.",
        "pflichtfeld": "Pflichtfeld." if de else "Required.",
        "selbstbezug": "Eine Last kann nicht ihre eigene Voraussetzung sein." if de else "A load cannot require itself."},
      "step": {
       "user": s("Last hinzufügen" if de else "Add load", "",
                 {"name": "Name", "kennung": "Kennung" if de else "Identifier", "typ": "Typ" if de else "Type"},
                 {"kennung": "Bestimmt die entity_ids: sensor.brain_ + Kennung. Leer = aus dem Namen. Für den Umstieg die alten Namen verwenden (wallbox, poolpumpe, klima_wohnzimmer, …). Später nicht änderbar." if de else "Determines the entity IDs. Cannot be changed later.",
                  "typ": "Bestimmt die Felder im nächsten Schritt." if de else "Determines the fields in the next step."}),
       "einstellungen": s("Einstellungen" if de else "Settings", "Kennung: {kennung}", last, last_b),
       "reconfigure": s("Last bearbeiten" if de else "Edit load", "Kennung: {kennung} (fest)" if de else "Identifier: {kennung} (fixed)", {"name": "Name", **last}, last_b)}}},
     "selector": {"lasttyp": {"options": {k: v[i] for k, v in TYPEN.items()}}},
     "entity": {
      "sensor": {"rest_budget": {"name": "Rest-Budget" if de else "Remaining budget"},
                 "status": {"name": "Entscheidung" if de else "Decision",
                            "state": {"frei": "frei" if de else "released", "gesperrt": "gesperrt" if de else "blocked"}},
                 "grund": {"name": "Grund" if de else "Reason"},
                 "ev_budget": {"name": "EV-Budget" if de else "EV budget"},
                 "vorschau_phasen": {"name": "Vorschau Phasen" if de else "Phase preview"},
                 "vorschau_ampere": {"name": "Vorschau Ampere" if de else "Current preview"},
                 "laufzeit_heute": {"name": "Laufzeit heute" if de else "Runtime today"},
                 "quota_soll": {"name": "Quota Soll" if de else "Quota target"},
                 "lademerker": {"name": "Lademerker" if de else "Charge state",
                                "state": {k: k for k in ("PVstart", "PVmitSpeicher", "PVstop", "AutoAus", "MinSOC")}}},
      "switch": {"aktiv": {"name": "Brain aktiv" if de else "Brain active"},
                 "boost_abend": {"name": "Boost bis Abend" if de else "Boost until evening"},
                 "boost_morgen": {"name": "Boost bis Morgen" if de else "Boost until morning"}},
      "number": {"prioritaet": {"name": "Priorität" if de else "Priority"},
                 "einschalten_ab": {"name": "Einschalten ab" if de else "Switch on from"},
                 "abwerfen_ab": {"name": "Abwerfen ab Bezug" if de else "Shed from draw"},
                 "minsoc": {"name": "MinSOC Hausakku" if de else "Home battery min SOC"},
                 "minsoc_speicher": {"name": "MinSOC Hausakku mit Speicher" if de else "Home battery min SOC (late shift)"}},
      "select": {"modus": {"name": "Modus" if de else "Mode"},
                 "klima_betriebsart": {"name": "Klima-Betriebsart" if de else "Air conditioning mode"}},
      "binary_sensor": {"eingaenge": {"name": "Eingänge fehlen" if de else "Inputs missing"},
                        "quota_fallback": {"name": "Quota-Fallback" if de else "Quota fallback"}}},
     "issues": {"eingaenge_fehlen": {
      "title": "PV-Brain: Eingänge fehlen" if de else "PV brain: inputs missing",
      "description": ("Diese Eingänge liefern länger als 60 s keinen gültigen Wert: {liste}. Der Brain nimmt dafür die sichere Richtung (Last gesperrt, Abwurf, Ersatzwert für Regler). Prüfe, ob ein Helfer umbenannt oder eine Integration ausgefallen ist."
                      if de else "These inputs have had no valid value for more than 60 s: {liste}. The brain falls back to the safe side.")},
      "id_belegt": {
      "title": "entity_id {entity_id} ist belegt" if de else "Entity ID {entity_id} is taken",
      "description": ("Die Integration legt {entity_id} nicht an, weil die ID schon belegt ist – vermutlich läuft die AppDaemon-App pv_allocator noch oder HA wurde danach nicht neu gestartet. App in apps.yaml deaktivieren, Home Assistant neu starten. Angelegt mit Suffix _2 würde die ID dauerhaft falsch bleiben, deshalb wird gewartet."
                      if de else "The integration does not create {entity_id} because the ID is taken. Disable the AppDaemon app and restart Home Assistant.")}},
    }

(ziel / "translations").mkdir(exist_ok=True)
for name, i in (("strings.json", 0), ("translations/de.json", 0), ("translations/en.json", 1)):
    (ziel / name).write_text(json.dumps(bau(i), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("ok")
