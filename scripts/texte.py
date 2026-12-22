"""Erzeugt strings.json, translations/de.json und en.json aus einer Quelle.

Version 0.18.0

Changelog:
    0.1.0  2026-12-04  Erste Fassung (lag im Scratchpad).
    0.2.0  2026-12-04  Ins Repo übernommen. Felder des Schalter-Aktors,
                       Entities Priorität/Modus/Schwellen/MinSOC.
    0.3.0  2026-12-04  Pool-Pumpe, Pool-WP, Klima: Felder und Entities.
    0.3.1  2026-12-04  Startzeit/Tagesmax als feste Werte.
    0.4.0  2026-12-05  Wallbox (go-e): Felder, Lademerker, MinSOC Speicher.
    0.5.0  2026-12-05  Last-Formular in Abschnitten; jedes Feld mit
                       ausführlicher Beschreibung (Wunsch 05.12.2026).
    0.6.0  2026-12-05  Menü wie Bewässerung (options statt config_subentries),
                       Restenergie richtig beschrieben.
    0.7.0  2026-12-05  Ladeplan der Wallbox: Prognose-Quellen, Abschnitt
                       „Ladeplan“, Regler und Sensoren des Planers.
    0.7.1  2026-12-05  SOC-Schätzung: Feld Ladezähler, Regler, Sensoren.
    0.8.0  2026-12-10  Tagesbilanz: Quellen, Akku-Kapazität, Sensoren.
    0.9.0  2026-12-10  Lernende PV-Korrektur: Sensoren, Verfahren.
    0.10.0 2026-12-12  Wallbox: Einstecken nötig.
    0.11.0 2026-12-14  Lernende Lasten: Leistung gelernt, Einschalten ab (Sensoren).
                       MinSOC dynamisch: Schalter, Budget, Reserve, Freigabe.
    0.12.0 2026-12-15  Hausakku: Felder, Regler, Sensoren, Menü, Reparatur.
    0.13.0 2026-12-16  Hausverbrauch (Quelle), Grundverbrauch, SOC zum Fensterbeginn.
                       Akku-Leistung, Wettervorhersage; Überschuss/Bezug/Tagesmax
                       als Rückfall; globale Regler als Entities statt Formularfeld.
                       PV-Nebenanlagen, PV-Leistung gesamt, Hausverbrauch.
    0.13.1 2026-12-16  Hausverbrauch/Grundverbrauch (alt): keine gelöschten
                       Helfer mehr als Beispiel, Wirkung richtig beschrieben.
    0.14.0 2026-12-16  PV-Prognose heute/morgen als Liste (alle Anlagen), Felder
                       "zusätzlich" entfallen. Sensoren PV-Prognose heute,
                       Verbleibende Energie, Prognose-Treffer gestern/Schnitt.
    0.15.0 2026-12-16  Sensoren PV-Prognose Tag 3 bis 7.
    0.15.1 2026-12-16  PV-Erzeugung Dach: Beispiel ist der DC-Eingang, mit
                       Warnung vor einer Summe, die die Nebenanlagen schon
                       enthält.
    0.16.0 2026-12-17  Lasttyp "Verbraucher (Schalter)"; "Generisch" heißt
                       jetzt "Generisch (alt, Helfer)" – steht nicht mehr im
                       Menü, nur bestehende Lasten zeigen den Namen noch.
    0.16.1 2026-12-18  go-e frc/Status: beide Schreibweisen der go-e-MQTT-
                       Integration nennen (bis 0.26 „Charge“, ab 1.0 „charge“).
                       Felder "Wallbox-Leitung" und "Phase beim einphasigen
                       Laden"; Greedy-Verdrängung entfällt.
    0.17.0 2026-12-18  Kosten: Quellen Strompreis, Wirkungsgrad und Gesundheit
                       des Hausakkus; Regler Einspeisevergütung; Sensoren
                       Netz-/Realkosten je Gruppe und Zeitraum, Kostenrate,
                       Akku-Einkaufspreis, Ladekosten und letzte Ladung.
    0.18.0 2026-12-21  Autarkie: Sensoren Autarkie und Eigenverbrauch je
                       Zeitraum, PV-Anteil im Akku, Verbrauch und autark seit
                       Beginn.

WARUM
    Drei Dateien mit fast gleichem Inhalt von Hand zu pflegen geht schief.
    Hier steht jeder Text einmal (deutsch, englisch); der Test
    tests/test_lasttypen.py prüft, dass jedes Feld übersetzt ist.

Aufruf (im Repo-Hauptordner):
    python3 scripts/texte.py
"""
import importlib.util
import json
import sys
from pathlib import Path
ziel = Path(__file__).resolve().parents[1] / "custom_components" / "pv_ueberschuss"

# Abschnitte und ihre Felder kommen aus lasttypen.py (eine Quelle).
_spec = importlib.util.spec_from_file_location("lasttypen", ziel / "lasttypen.py")
_lt = importlib.util.module_from_spec(_spec)
sys.modules["lasttypen"] = _lt          # dataclasses braucht das Modul dort
_spec.loader.exec_module(_lt)
GRUPPEN = _lt.GRUPPEN

T = {  # schluessel: (de, en, de_beschreibung, en_beschreibung)
 "ueberschuss": ("PV-Überschuss (Rückfall)", "PV surplus (fallback)", "Nur falls die eigene Rechnung keinen Wert hat (Akku-Leistung oder Einspeisung fehlt). Leer = kein Rückfall.", "Only used if the own calculation has no value."),
 "soc": ("Hausakku-SOC", "Home battery SOC", "", ""),
 "bezug": ("Bezug (Rückfall)", "Draw (fallback)", "Nur falls die eigene Rechnung keinen Wert hat (Akku-Leistung oder Netzbezug am Zähler fehlt). Leer = kein Rückfall.", "Only used if the own calculation has no value."),
 "einspeisung": ("Netzeinspeisung", "Grid export", "Für den MinSOC-Bypass bei echter Einspeisung.", "For the min-SOC bypass while exporting."),
 "tagesmax": ("Tagesmax-Prognose (Rückfall)", "Max temperature forecast (fallback)", "Nur falls die Wettervorhersage keinen Wert liefert. Fehlen beide, wird nicht gesperrt (fail-open). Leer = kein Rückfall.", "Only used if the weather forecast has no value."),
 "akku_leistung": ("Akku-Leistung", "Battery power",
   "Lade-/Entladeleistung des Hausakkus in W, NEGATIV = laden (Kostal: sensor.plenticore_battery_power). Daraus rechnet die Integration Überschuss = (Einspeisung + Akku-Ladung) × 0,9 und Bezug = Netzbezug am Zähler + Akku-Entladung. Leer = die Rückfall-Quellen gelten.",
   "Battery power in W, negative = charging. Used to compute surplus and draw."),
 "wetter": ("Wettervorhersage", "Weather forecast",
   "Wetter-Entity mit Tagesvorhersage (z. B. weather.forecast_home). Daraus die Höchsttemperatur heute für die Klima-Sperre (alle 30 min abgefragt). Leer = Rückfall-Quelle Tagesmax.",
   "Weather entity with daily forecast, for today's max temperature."),
 "hausverbrauch": ("Hausverbrauch gesamt (Rückfall)", "Total house consumption (fallback)",
   "Den Hausverbrauch rechnet die Integration selbst: PV aller Anlagen + Netzbezug − Einspeisung + Akku-Leistung. Ein Sensor hier (z. B. Hausverbrauch des Wechselrichters) gilt nur, wenn ein Baustein fehlt. Davon zieht sie alle Lasten mit Leistungssensor ab = Grundverbrauch, daraus lernt sie, wie viel das Haus zu welcher Stunde braucht. Leer = kein Rückfall.",
   "Only used if the own calculation (PV + grid import − export + battery) has no value."),
 "verbrauch": ("Grundverbrauch (alt)", "Base consumption (legacy)",
   "Fertiger Sensor für den Hausverbrauch OHNE die Lasten des Brains. Gilt nur, wenn die Integration den Grundverbrauch nicht selbst rechnen kann. Beim ersten Start liest sie aus seinem Verlauf außerdem das Verbrauchsprofil vor. Leer = kein Rückfall.",
   "Consumption without the brain's loads. Only used if the integration cannot calculate it itself; its history seeds the consumption profile on first start."),
 "pv_ist": ("PV-Erzeugung Dach", "PV production roof",
   "Leistung der Module am Wechselrichter in W, NUR das Dach (Kostal: sensor.plenticore_sum_power_of_all_pv_dc_inputs). Keine Summe, die Carport oder Spielhaus schon enthält – die kommen unter Nebenanlagen dazu, sonst zählen sie doppelt. Zusammen mit den Nebenanlagen der Ertrag, gegen den die Prognose kalibriert wird – muss dieselben Anlagen umfassen wie die Prognose. Ändert sich das Feld, lernt die PV-Korrektur einmal neu aus dem Recorder.",
   "Power of the modules at the inverter in W."),
 "pv_ist_zusatz": ("PV-Erzeugung Nebenanlagen", "PV production other systems",
   "Weitere PV-Anlagen mit eigenem Wechselrichter, in W (z. B. Carport sensor.au_cp_solarmodul_power, Spielhaus sensor.au_gt_steckdose_power). Werden zum Dach addiert. Leer = nur das Dach.",
   "Further PV systems with their own inverter, added to the roof."),
 "netz_bezug": ("Netzbezug am Zähler", "Grid import at the meter",
   "Was das Haus gerade aus dem Netz zieht, in W, gemessen am Zähler (z. B. sensor.ksem_active_power_from_grid). Dafür passt die Integration auf, dass die Hauptsicherung nicht überlastet wird. Leer = kein Netz-Limit.",
   "Current grid import at the meter in W. Used to keep below the main fuse."),
 "netz_limit": ("Netz-Limit", "Grid limit",
   "Höchster Netzbezug in W, bevor die Integration die Wallboxen drosselt. Hauptsicherung 3×35 A ≈ 24 kW, mit Puffer 22000. Nur die Wallboxen werden gedrosselt (Ladestrom herunter, mindestens 6 A).",
   "Maximum grid import in W before the wallboxes are throttled."),
 "wallbox_leitung": ("Wallbox-Leitung", "Wallbox supply line",
   "Höchster Strom je Phase für ALLE Wallboxen zusammen, in A (Sicherung der gemeinsamen Leitung, 16 A = 11 kW). Laden zwei Autos, teilt die Integration den Strom so auf, dass die Leitung nie überlastet wird. Mit einer Wallbox ohne Wirkung.",
   "Maximum current per phase for all wallboxes together."),
 "strompreis": ("Strompreis", "Electricity price",
   "Aktueller Arbeitspreis in €/kWh (oder ct/kWh, laut Einheit), z. B. sensor.octopus_…_electricity_price. Hat der Sensor Zeitslots (Attribut timeslots, Octopus Go), gilt der günstigere Slot als Tarif „nacht“. Daraus rechnet die Integration Netzkosten und Realkosten. Leer = keine Kostenrechnung.",
   "Current energy price in EUR/kWh (or ct/kWh). Empty = no cost calculation."),
 "akku_wirkungsgrad": ("Hausakku Wirkungsgrad", "Home battery efficiency",
   "Wirkungsgrad in % (z. B. sensor.byd_eta). Verluste beim Laden machen die gespeicherte kWh teurer (Akku-Einkaufspreis). Leer = 90 %.",
   "Round-trip efficiency in %. Empty = 90 %."),
 "akku_gesundheit": ("Hausakku Gesundheit", "Home battery state of health",
   "State of Health in % (z. B. sensor.byd_state_of_health). Ergibt mit dem nutzbaren Inhalt, wie viel kWh gerade im Akku sind. Leer = 100 %.",
   "State of health in %. Empty = 100 %."),
 "akku_kapazitaet": ("Hausakku nutzbar", "Home battery usable",
   "Nutzbarer Inhalt in kWh (BYD: 12,8). Für die Tagesbilanz: wie viel dem Akku bis voll fehlt.",
   "Usable capacity in kWh."),
 "prognose_heute": ("PV-Prognose heute", "PV forecast today",
   "Je Anlage der Tages-Sensor „heute“ in kWh, z. B. Open-Meteo Solar Forecast für Dach, Carport und Spielhaus (sensor.pv_dach_energy_production_today usw.). Dieselben Anlagen wie beim PV-Ist, sonst lernt die Korrektur einen falschen Faktor. Die Stundenwerte kommen aus dem Attribut wh_period (Open-Meteo, Forecast.Solar) oder detailedHourly (Solcast). Leer = keine Prognose.",
   "Per system the \"today\" daily sensor in kWh with hourly values (wh_period or detailedHourly). Same systems as the PV actual."),
 "prognose_morgen": ("PV-Prognose morgen", "PV forecast tomorrow",
   "Wie oben, die Tages-Sensoren „morgen“, in derselben Reihenfolge.", "Same for tomorrow."),
}
# Felder einer Last: (Name de, Name en, Beschreibung de, Beschreibung en).
# Beschreibung: was das Feld bewirkt, Einheit, was "leer" heißt, Beispiel.
L = {
 # -- Gerät --------------------------------------------------------------
 "schalter": ("Schalter", "Switch",
   "Den schaltet die Integration ein und aus, z. B. switch.gosund_s13.",
   "The integration switches this on and off."),
 "klima": ("Klimaanlage", "Air conditioner",
   "Die Integration setzt den Betriebsmodus (Kühlen, Heizen, Aus). Die Solltemperatur bleibt, wie sie ist.",
   "The integration sets the HVAC mode, not the target temperature."),
 "nur_kuehlen": ("Nur kühlen", "Cool only",
   "An: Diese Klima kühlt immer und folgt nicht der gemeinsamen Betriebsart (z. B. Schlafzimmer).",
   "Always cools, ignores the shared operating mode."),
 "frc": ("go-e: Laden erlauben/verhindern", "go-e: force state",
   "Auswahl „charge“ / „dont_charge“ der go-e (frc; bis go-e-MQTT 0.26 „Charge“ / „Don't charge“).",
   "go-e select 'charge' / 'dont_charge' (frc; up to go-e MQTT 0.26 'Charge' / 'Don't charge')."),
 "psm": ("go-e: Phasen", "go-e: phase mode",
   "Auswahl 1- oder 3-phasig der go-e (psm).", "go-e single/three phase select."),
 "amp": ("go-e: Ladestrom", "go-e: charging current",
   "Ampere der go-e (6–16 A).", "go-e current (6–16 A)."),
 "acs": ("go-e: Zugangskontrolle", "go-e: access control",
   "An = Laden gesperrt, bis die Integration freigibt.", "On = charging locked."),
 "auto_status": ("go-e: Ladestatus", "go-e: car state",
   "Zeigt „charging“ (bis go-e-MQTT 0.26 „Charging“), solange das Auto Strom zieht.",
   "Shows 'charging' (up to go-e MQTT 0.26 'Charging') while charging."),
 "steckt": ("Auto angesteckt", "Car plugged in",
   "Binärsensor der Wallbox. Aus = Last gesperrt („Auto abgesteckt“).", "Off = load blocked."),
 "soc_auto": ("Ladestand des Autos", "Car state of charge",
   "In %, so wie das Auto ihn meldet (z. B. sensor.ev3_ev_battery_level). Ist der Ladezähler eingetragen, schätzt die Integration den Wert, solange das Auto offline ist.",
   "In %, as reported by the car. With the charge counter set, the integration estimates it while the car is offline."),
 "zaehler": ("Ladezähler (Lebensdauer)", "Charge counter (lifetime)",
   "Gesamtzähler der Wallbox in Wh, z. B. sensor.go_echarger_208116_eto – nicht der Sessionzähler, der beim Anstecken zurückgesetzt wird. Damit schreibt die Integration den SOC fort, wenn das Auto offline ist: letzter echter SOC + geladene kWh / kWh je %. Leer = keine Schätzung.",
   "Lifetime counter in Wh (eto), not the session counter. Empty = no estimation."),
 "freigabe": ("Freigabe-Schalter", "Release boolean",
   "Nur für Lasten, die noch eine Automation schaltet: Hier schreibt die Integration „frei“ (an) oder „gesperrt“ (aus).",
   "Only for loads still switched by an automation."),
 "leistung": ("Leistungssensor", "Power sensor",
   "Was das Gerät gerade zieht (W). Leer = die Integration rechnet mit der Nennleistung, solange freigegeben.",
   "Actual draw (W). Empty = nominal power while released."),
 "nominal_w": ("Nennleistung", "Nominal power",
   "Typischer Verbrauch im Betrieb. So viel Überschuss reserviert die Integration beim Einschalten.",
   "Typical draw; reserved when switching on."),
 # -- Zuteilung ---------------------------------------------------------------
 "modus": ("Modus-Helfer", "Mode helper",
   "Auswahl-Helfer, der festlegt, ob die Integration zuteilen darf (z. B. die Ladeeinstellung der Wallbox).",
   "Select helper that decides whether the integration may allocate."),
 "modus_an": ("Zuteilen bei Modus", "Allocate at mode",
   "Nur wenn der Modus-Helfer genau diesen Wert hat, gibt die Integration frei (meist „Automatik“, Wallbox „PV“).",
   "Only allocate when the mode helper has this value."),
 "ein": ("Einschalten ab (Helfer)", "Switch on from (helper)",
   "Helfer mit der Überschuss-Schwelle in W.", "Helper with the surplus threshold."),
 "aus": ("Abwerfen ab Bezug (Helfer)", "Shed from draw (helper)",
   "Helfer: Ab diesem Netz- und Akkubezug in W wird die Last abgeworfen.", "Helper: shed at this grid/battery draw."),
 "minsoc": ("MinSOC Hausakku (Helfer)", "Home battery min SOC (helper)",
   "Helfer in %: Darunter wird nicht eingeschaltet, außer es wird ohnehin eingespeist.",
   "Helper in %: no switching on below, unless exporting."),
 "voraussetzung": ("Nur zusammen mit", "Only together with",
   "Diese Last ist nur frei, wenn die gewählte Last auch frei ist (z. B. Poolheizung nur mit Poolpumpe).",
   "Only released while the chosen load is released."),
 "gierig": ("Gierig (Auto)", "Greedy (car)",
   "Reserviert beim Einschalten den ganzen EV-Headroom und wirft beim Laden niedriger priorisierte Lasten ab.",
   "Reserves EV headroom, displaces lower priorities."),
 "abwurf_verzoegerung": ("Eigene Abwurf-Verzögerung", "Own shedding delay",
   "So lange in Sekunden muss der Bezug anstehen, bevor abgeworfen wird. Leer = globaler Ride-through.",
   "Seconds of draw before shedding. Empty = global value."),
 "startzeit": ("Frühestens ab", "Not before",
   "Vor dieser Uhrzeit keine Freigabe, auch für eine laufende Last. Leer = keine Sperre.",
   "No release before this time. Empty = no lock."),
 "min_tagesmax": ("Nur ab Tagesmax", "Only from daily max",
   "Liegt die Höchsttemperatur-Prognose für heute darunter (°C), keine Freigabe. Leer = keine Sperre.",
   "No release if today's forecast max is below. Empty = no lock."),
 # -- Geräteschutz --------------------------------------------------------------
 "min_laufzeit": ("Mindestlaufzeit", "Minimum runtime",
   "Gegen Takten: So viele Minuten bleibt das Gerät nach dem Einschalten mindestens an.",
   "Anti-cycling: minutes on at least."),
 "min_pause": ("Mindestpause", "Minimum pause",
   "Gegen Takten: So viele Minuten bleibt das Gerät nach dem Ausschalten mindestens aus.",
   "Anti-cycling: minutes off at least."),
 "reset_zeit": ("Zurück auf Automatik um", "Back to automatic at",
   "Wer das Gerät von Hand schaltet, setzt den Modus auf Manuell. Zu dieser Uhrzeit springt er zurück auf Automatik.",
   "Manual switching sets mode Manual; reset to Automatic at this time."),
 "abschaltzeit": ("Nachtruhe ab", "Quiet from",
   "Ab dieser Uhrzeit bleibt die Pumpe in Automatik aus (außer die Wärmepumpe läuft).",
   "After this time the pump stays off in automatic mode."),
 "zwangslauf": ("Läuft mit, wenn", "Must run while",
   "Ist dieser Schalter an (Pool-Wärmepumpe), läuft die Pumpe immer – in jedem Modus, auch in der Mindestpause. Schutz für den Durchfluss.",
   "If this switch is on, the pump must run."),
 "pumpe": ("Pool-Pumpe", "Pool pump",
   "Trockenlauf-Schutz: Die Wärmepumpe läuft nur, wenn diese Pumpe läuft. Steht sie 2 Minuten, geht die Wärmepumpe aus.",
   "Dry-run protection."),
 "phase_einphasig": ("Phase beim einphasigen Laden", "Phase for single-phase charging",
   "An welcher Phase die Wallbox einphasig lädt: 1 = L1. Eine zweite Wallbox an derselben Leitung mit gedrehten Phasen anschließen (L2-L3-L1) und hier 2 eintragen – dann teilen sich die beiden die Leitung besser.",
   "Phase used for single-phase charging (1 = L1)."),
 "phasen_hysterese": ("Wartezeit Phasenwechsel", "Phase switch delay",
   "So viele Sekunden muss das Budget für 1- bzw. 3-phasig reichen, bevor umgeschaltet wird.",
   "Seconds the budget must hold before switching phases."),
 # -- Auto & Ladeplan ------------------------------------------------------------
 "kalender": ("Schichtkalender", "Shift calendar",
   "Kalender mit Einträgen U (Urlaub), SRB (Spät + Rufbereitschaft), S (Spät), F (Früh); kein Eintrag = frei. Bei mehreren Einträgen gewinnt U vor SRB vor S vor F. Leer = kein Ladeplan, es gelten nur die Tageswerte.",
   "Calendar with U/SRB/S/F entries. Empty = no charging plan."),
 "nacht_beginn": ("Nachtfenster ab", "Night window from",
   "Ab hier gilt das Nachtziel bzw. Octopus-Nacht (Netzladen zum Billigtarif). Muss nach Mitternacht liegen.",
   "Night target applies from here (after midnight)."),
 "nacht_ende": ("Nachtfenster bis", "Night window until",
   "Danach gelten wieder MinSOC/MaxSOC des Tages, ein laufendes Netzladen stoppt am Tages-MinSOC.",
   "Afterwards the day limits apply again."),
 "fenster_ende": ("PV zählt bis", "PV counts until",
   "Stunde: Vor der Spätschicht kann das Auto nur bis dahin PV laden. PV davor senkt das Nachtziel, PV danach entscheidet über Spätschicht und abgesenktes Hausakku-Gate.",
   "Hour until which PV counts before a late shift."),
 "abgleich_zeit": ("Abgleich um", "Recheck at",
   "Zu dieser Uhrzeit wird die Nachmittags-PV von heute gegen die aktuelle Prognose nachgezogen (Spätschicht, Hausakku-Gate).",
   "Afternoon PV of today is rechecked against the forecast."),
 "restenergie": ("Energie heute verfügbar", "Energy available today",
   "Akku-Inhalt plus restliche PV-Prognose heute in kWh (z. B. sensor.verbleibende_energie). Spätschicht: ab 31 kWh darf PV-Laden auch bei Hausakku unter MinSOC starten, ab 35 kWh mit Akku laden, unter 25 kWh zurück auf reines PV.",
   "Battery content plus remaining PV forecast today, kWh."),
 # -- Hausakku -------------------------------------------------------------------
 "hub": ("Modbus-Hub", "Modbus hub", "Name des Modbus-Hubs des Wechselrichters (wie in der alten Automation: kostal_wr).", "Modbus hub of the inverter."),
 "slave": ("Modbus-Slave", "Modbus slave", "Geräteadresse, Kostal: 71.", "Device address, Kostal: 71."),
 "register": ("Register Ladeleistung", "Charge power register",
   "Kostal 1034: DC-Ladeleistung absolut, Float32, negativ = laden. Wird alle 60 s neu geschrieben, Stopp mit 0.",
   "Kostal 1034: absolute DC charge power, negative = charge."),
 "modus_sensor": ("Batteriemodus", "Battery mode",
   "Zeigt, ob der Wechselrichter externe Steuerung annimmt (z. B. sensor.kostal_batteriemodus). Nur dann wird geladen; ist er länger als 10 min weg, kommt eine Reparatur-Meldung.",
   "Shows whether the inverter accepts external control."),
 "modus_extern": ("Wert für extern", "Value for external", "Kostal: 2.", "Kostal: 2."),
 "nachtladung_beginn": ("Netzladung frühestens ab", "Grid charging from", "Beginn des günstigen Fensters, z. B. 00:05.", "Start of the cheap window."),
 "nachtladung_ende": ("Netzladung spätestens bis", "Grid charging until", "Ende des Fensters, z. B. 05:00. Hier wird spätestens gestoppt.", "End of the window; charging stops at the latest here."),
 "ladeende": ("Fertig geladen um", "Charged by",
   "Der Start wird so spät gelegt, dass der Akku zu dieser Uhrzeit fertig ist (z. B. 04:30). Die Zeit bis zum Fensterende ist Puffer.",
   "Start is placed so charging finishes at this time."),
 "min_soc_wr": ("Min-SOC des Wechselrichters", "Inverter min SOC",
   "Reserve, unter die der Akku nicht fällt (z. B. number.plenticore_battery_min_soc). Nur gelesen.",
   "Reserve the battery does not go below. Read only."),
 "netzladung_zaehler": ("Zähler Netzladung", "Grid charge counter",
   "Kostal-Tageszähler „Batterieladung aus dem Netz“ in kWh, für „Netzladung letzte Nacht“. Leer = 0.",
   "Daily counter of battery charging from grid."),
 "akku_sperre": ("Entladesperre (Kostal)", "Discharge lock (Kostal)",
   "Kostal „min home consumption“. Beim Laden des Autos hochgesetzt, damit der Hausakku nicht ins Auto entlädt (außer PV-Laden in Automatik und PVmitSpeicher).",
   "Raised while the car charges so the battery does not discharge into the car."),
 "akku_sperre_laden": ("Wert beim Netzladen", "Value while grid charging",
   "In W, z. B. 15000.", "In W."),
 "akku_sperre_normal": ("Wert sonst", "Value otherwise",
   "In W, z. B. 50.", "In W."),
 # -- Pool-Quota -----------------------------------------------------------------
 "temperatur": ("Wassertemperatur", "Water temperature",
   "Daraus wird die tägliche Soll-Laufzeit berechnet. Leer = keine Quota.",
   "Used for the daily target runtime. Empty = no quota."),
 "volumen_l": ("Poolvolumen", "Pool volume", "In Litern.", "In litres."),
 "foerderleistung_lh": ("Förderleistung Pumpe", "Pump flow rate", "In Litern pro Stunde.", "Litres per hour."),
 "grad_je_umwaelzung": ("°C je Umwälzung", "°C per turnover",
   "Umwälzungen am Tag = Wassertemperatur / dieser Wert, begrenzt durch Mindest- und Höchstwert.",
   "Turnovers per day = water temperature / this value."),
 "umwaelz_min": ("Umwälzungen mindestens", "Turnovers minimum", "Auch bei kaltem Wasser.", ""),
 "umwaelz_max": ("Umwälzungen höchstens", "Turnovers maximum", "Auch bei warmem Wasser.", ""),
 # -- Turbo & Boost --------------------------------------------------------------
 "turbo_geraet": ("Turbo: Tuya-Gerät", "Turbo: Tuya device",
   "localtuya-Geräte-ID. 30 Sekunden nach dem Einschalten wird Turbo gesetzt. Leer = kein Turbo.",
   "localtuya device ID. Empty = no turbo."),
 "turbo_dp": ("Turbo: Datenpunkt", "Turbo: data point", "Tuya-dp, z. B. 2.", ""),
 "turbo_wert": ("Turbo: Wert", "Turbo: value", "z. B. turbo.", ""),
 "boost_abend_ende": ("Boost Abend endet um", "Evening boost ends at",
   "Der Schalter „Boost bis Abend“ heizt unabhängig vom Modus bis zu dieser Uhrzeit.", ""),
 "boost_morgen_ende": ("Boost Morgen endet um", "Morning boost ends at",
   "Der Schalter „Boost bis Morgen“ heizt bis zu dieser Uhrzeit am Folgetag.", ""),
}

# Abschnitte des Last-Formulars: (Titel de, Titel en, Erklärung de, Erklärung en)
ABSCHNITTE = {
 "geraet": ("Gerät", "Device", "Was die Integration schaltet und misst.", "What the integration switches and measures."),
 "zuteilung": ("Zuteilung", "Allocation", "Wann die Last Überschuss bekommt.", "When the load gets surplus."),
 "schutz": ("Geräteschutz", "Device protection", "Takten vermeiden, Handbetrieb, Nachtruhe, Durchfluss.", "Anti-cycling, manual mode, protection."),
 "auto": ("Spätschicht", "Late shift", "PV-Laden mit Hausakku (PVmitSpeicher). Ob heute Spätschicht ist, entscheidet der Ladeplan.", "PV charging using the home battery."),
 "ladeplan": ("Ladeplan", "Charging plan", "Nachtziel aus Schichtkalender und PV-Prognose. Die Prozentwerte je Schicht und die Schalter sind Entities der Wallbox.", "Night target from shift calendar and PV forecast."),
 "modbus": ("Wechselrichter (Modbus)", "Inverter (Modbus)", "Wie die Integration den Akku ansteuert – wie die frühere Automation.", "How the battery is controlled."),
 "nachtladung": ("Nachtladung", "Night charging", "Günstiges Fenster, Ladeende, Reserve, Zähler. Ziel-SOC, Max-SOC und Ladeleistung sind Entities des Hausakkus.", "Cheap window, end time, reserve, counter."),
 "hausakku": ("Entladesperre", "Discharge lock", "Schutz des Hausakkus, wenn das Auto lädt.", "Protect the home battery while the car charges."),
 "quota": ("Filtrations-Quota", "Filtration quota", "Netz-Garantie: Reicht die Zeit bis zur Nachtruhe nicht für die Soll-Laufzeit, läuft die Pumpe auch ohne Überschuss.", "Grid guarantee for daily filtration."),
 "extras": ("Turbo und Boost", "Turbo and boost", "Zusätzliche Funktionen der Pool-Wärmepumpe.", "Extra functions of the pool heat pump."),
}

TYPEN = {"verbraucher": ("Verbraucher (Schalter)", "Consumer (switch)"),
 "generisch": ("Generisch (alt, Helfer)", "Generic (legacy, helpers)"), "pool_pumpe": ("Pool-Pumpe", "Pool pump"),
 "pool_waermepumpe": ("Pool-Wärmepumpe", "Pool heat pump"), "klima": ("Klimaanlage", "Air conditioner"),
 "entfeuchter": ("Luftentfeuchter", "Dehumidifier"), "wallbox": ("Wallbox", "Wallbox"),
 "hausakku": ("Hausakku", "Home battery")}

# Regler der Wallbox (Ladeplan): Name de, en
ZAHL_REGLER = {
 # Globale Regler des Brains (seit 0.13.0 Entities statt Formularfeld)
 "engage_delay": ("Engage-Delay", "Engage delay"),
 "disengage_delay": ("Disengage-Delay", "Disengage delay"),
 "engage_confirm": ("Engage-Bestätigung", "Engage confirmation"),
 "ride_through_abwurf": ("Ride-through Abwurf", "Shedding ride-through"),
 "ev_headroom": ("EV-Headroom", "EV headroom"),
 "ev_laedt_ab": ("EV lädt ab", "EV charging from"),
 "einspeise_minsoc_frei": ("Einspeisung MinSOC frei ab", "Export min-SOC bypass from"),
 "einspeiseverguetung": ("Einspeisevergütung", "Feed-in tariff"),
 "speicher_offset": ("Speicherentladung fürs Auto", "Battery discharge for the car"),
 "minsoc_ev": ("MinSOC Auto (Tag)", "Car min SOC (day)"),
 "maxsoc_ev": ("MaxSOC Auto", "Car max SOC"),
 "minsoc_sonnig": ("MinSOC Hausakku sonnig", "Home battery min SOC (sunny)"),
 "winter_boden": ("Nachtziel Winter mindestens", "Winter night target minimum"),
 "plan_frei": ("Nachtziel frei/Urlaub", "Night target day off"),
 "plan_frueh": ("Nachtziel Frühschicht", "Night target early shift"),
 "plan_spaet_min": ("Nachtziel Spät bei viel Sonne", "Night target late, sunny"),
 "plan_spaet_max": ("Nachtziel Spät bei wenig Sonne", "Night target late, cloudy"),
 "plan_srb_min": ("Nachtziel SRB bei viel Sonne", "Night target late+on-call, sunny"),
 "plan_srb_max": ("Nachtziel SRB bei wenig Sonne", "Night target late+on-call, cloudy"),
 "plan_srb_we": ("Nachtziel SRB Wochenende", "Night target on-call weekend"),
 "pv_wenig": ("PV vormittags wenig bis", "Morning PV low up to"),
 "pv_viel": ("PV vormittags viel ab", "Morning PV high from"),
 "pv_nachmittag": ("PV nachmittags genug ab", "Afternoon PV enough from"),
 "kwh_pro_prozent": ("kWh je %", "kWh per %"),
 # Hausakku
 "max_soc": ("Max-SOC Netzladung", "Grid charge max SOC"),
 "ladeleistung": ("Ladeleistung Netz", "Grid charge power"),
 "hysterese": ("Hysterese", "Hysteresis"),
 "sicherheitsfaktor": ("Sicherheitsfaktor Verbrauch", "Consumption safety factor"),
 "vollladung_tage": ("Vollladung alle", "Full charge every"),
}
SCHALTER_REGLER = {
 "vollladen": ("Vollladen", "Charge to full"),
 "nacht_voll": ("Octopus-Nacht", "Octopus night"),
 "speicher_support": ("Spätschicht-Support", "Late shift support"),
 "gate_dynamik": ("Hausakku-Gate dynamisch", "Dynamic home battery gate"),
 "wintermodus": ("Wintermodus", "Winter mode"),
 "netzladung": ("Netzladung", "Grid charging"),
 "vollladung": ("Winter-Vollladung", "Winter full charge"),
}
SCHICHT = (
 {"urlaub": "Urlaub", "srb": "Spät + Rufbereitschaft", "srb_we": "Rufbereitschaft (Wochenende)",
  "spaet": "Spätschicht", "frueh": "Frühschicht", "frei": "Frei"},
 {"urlaub": "Holiday", "srb": "Late + on call", "srb_we": "On call (weekend)",
  "spaet": "Late shift", "frueh": "Early shift", "frei": "Day off"},
)

# Kosten-Sensoren je Gruppe und Zeitraum (lasttypen.kosten_ids)
KOSTEN_GRUPPEN = {"auto": ("Auto", "car"), "klima": ("Klima", "air conditioning"),
                  "pool": ("Pool", "pool"), "entfeuchter": ("Entfeuchter", "dehumidifier"),
                  "verbraucher": ("Verbraucher", "consumers"), "haus": ("Haus", "house"),
                  "gesamt": ("gesamt", "total")}
KOSTEN_ZEIT = {"tag": ("heute", "today"), "monat": ("Monat", "month"), "jahr": ("Jahr", "year")}
KOSTEN_NAMEN = tuple({
    **{f"{art}_{g}_{z}": {"name": f"{a[i]} {gn[i]} {zn[i]}"}
       for art, a in (("netzkosten", ("Netzkosten", "Grid cost")),
                      ("realkosten", ("Realkosten", "Real cost")))
       for g, gn in KOSTEN_GRUPPEN.items() for z, zn in KOSTEN_ZEIT.items()},
    **{f"realkosten_{g}": {"name": f"{('Realkosten', 'Real cost')[i]} {gn[i]} "
                                   f"{('seit Beginn', 'since start')[i]}"}
       for g, gn in KOSTEN_GRUPPEN.items()},
    **{f"kostenrate_{g}": {"name": f"{('Kostenrate', 'Cost rate')[i]} {gn[i]}"}
       for g, gn in KOSTEN_GRUPPEN.items()},
} for i in (0, 1))


def bau(i):
    de = i == 0
    haupt = {k: v[i] for k, v in T.items()}
    haupt_b = {k: v[i+2] for k, v in T.items() if v[i+2]}
    abschnitte = {}
    for name, (_, felder) in GRUPPEN.items():
        a = ABSCHNITTE[name]
        abschnitte[name] = {
            "name": a[i], "description": a[i + 2],
            "data": {f: L[f][i] for f in felder},
            "data_description": {f: L[f][i + 2] for f in felder if L[f][i + 2]},
        }
    def s(titel, besch, data, desc): return {"title": titel, "description": besch, "data": data, "data_description": desc}
    return {
     "config": {
      "abort": {"single_instance_allowed": "PV-Überschuss ist bereits eingerichtet." if de else "Already configured."},
      "step": {
       "user": s("PV-Brain einrichten" if de else "Set up PV brain",
                 ("Quellen. Lasten legst du danach über das Zahnrad an („Last hinzufügen“). "
                  "Der Brain setzt erst etwas um, wenn „Brain aktiv“ an ist." if de
                  else "Sources and global controls. Add loads afterwards via the gear icon."),
                 haupt, haupt_b)}},
     "options": {
      "abort": {
        "kennung_kollision": "Die Kennung „hausakku“ ist schon von einer Last belegt." if de else "Identifier hausakku is taken.",
        "kennung_vergeben": "Die Kennung „hausakku“ ist schon von einer Last belegt." if de else "Identifier hausakku is taken."},
      "error": {
        "kennung_ungueltig": "Nur Kleinbuchstaben, Ziffern und _, Beginn mit Buchstabe." if de else "Lowercase letters, digits and _ only.",
        "kennung_vergeben": "Diese Kennung gibt es schon." if de else "Identifier already used.",
        "kennung_kollision": "Die entity_ids dieser Kennung überschneiden sich mit einer vorhandenen Last." if de else "Entity IDs collide with an existing load.",
        "pflichtfeld": "Ein Pflichtfeld ist leer." if de else "A required field is empty.",
        "selbstbezug": "Eine Last kann nicht ihre eigene Voraussetzung sein." if de else "A load cannot require itself.",
        "wird_gebraucht": ("Eine verbleibende Last nennt eine der gewählten als „Nur zusammen mit“. "
                           "Erst dort die Voraussetzung entfernen oder beide löschen." if de
                           else "A remaining load requires one of the selected loads.")},
      "step": {
       "init": {"title": "PV-Überschuss" if de else "PV surplus",
                "description": ("Hier stellst du die Anlage ein und verwaltest die Lasten. Modus, Schwellen, MinSOC "
                                "und Priorität änderst du direkt an den Entities der jeweiligen Last." if de
                                else "Configure the system and manage loads. Change mode, thresholds and priority on the load's entities."),
                "menu_options": {
                   "anlage": "Anlage einstellen" if de else "Configure system",
                   "last_neu": "Last hinzufügen" if de else "Add load",
                   "last_bearbeiten": "Last bearbeiten" if de else "Edit load",
                   "lasten_loeschen": "Lasten löschen" if de else "Delete loads",
                   "hausakku": "Hausakku" if de else "Home battery"}},
       "anlage": s("Anlage einstellen" if de else "Configure system",
                   ("Messquellen des Brains. Die globalen Regler (Engage-Delay usw.) sind Entities am Gerät "
                    "„PV-Brain“. Speichern lädt die Integration neu; laufende Wartezeiten (Bestätigung, Abwurf) "
                    "beginnen dann von vorn." if de
                    else "Sources and global controls. Saving reloads the integration."),
                   haupt, haupt_b),
       "last_neu": s("Last hinzufügen" if de else "Add load", "",
                     {"name": "Name", "kennung": "Kennung" if de else "Identifier", "typ": "Typ" if de else "Type"},
                     {"name": "So heißt das Gerät in Home Assistant." if de else "Device name in Home Assistant.",
                      "kennung": "Bestimmt die entity_ids: sensor.brain_ + Kennung. Leer = aus dem Namen. Später nicht änderbar." if de else "Determines the entity IDs. Cannot be changed later.",
                      "typ": "Bestimmt die Felder im nächsten Schritt und wie die Integration das Gerät schaltet." if de else "Determines the next step's fields."}),
       "last_einstellungen": {**s("Einstellungen" if de else "Settings",
                             ("Kennung **{kennung}**. Abschnitte mit Pfeil aufklappen; leere optionale Felder bedeuten „nicht genutzt“."
                              if de else "Identifier **{kennung}**."), {}, {}),
                         "sections": abschnitte},
       "last_bearbeiten": s("Last bearbeiten" if de else "Edit load", "",
                            {"last": "Last" if de else "Load"}, {}),
       "last_daten": {**s("Last bearbeiten" if de else "Edit load",
                           ("Kennung **{kennung}** (fest). Speichern lädt die Integration neu."
                            if de else "Identifier **{kennung}** (fixed)."), {"name": "Name"}, {}),
                       "sections": abschnitte},
       "lasten_loeschen": s("Lasten löschen" if de else "Delete loads",
                            ("Die gewählten Lasten verschwinden samt Gerät und Entities. Die Prioritäten der übrigen "
                             "rücken nach. Das Gerät selbst (Schalter, Klima, Wallbox) bleibt, wie es gerade ist." if de
                             else "Selected loads are removed with their device and entities."),
                            {"lasten": "Lasten" if de else "Loads"}, {})}},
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
                 # Zustände bewusst NICHT übersetzt: Schlüssel müssten klein
                 # sein, ev_ladekosten vergleicht aber "PVstart" usw.
                 "lademerker": {"name": "Lademerker" if de else "Charge state"},
                 "schicht_heute": {"name": "Schicht heute" if de else "Shift today", "state": SCHICHT[i]},
                 "schicht_morgen": {"name": "Schicht morgen" if de else "Shift tomorrow", "state": SCHICHT[i]},
                 "nachtziel": {"name": "Nachtziel" if de else "Night target"},
                 "minsoc_wirksam": {"name": "MinSOC Hausakku wirksam" if de else "Home battery min SOC (effective)"},
                 "minsoc_ev_wirksam": {"name": "MinSOC Auto wirksam" if de else "Car min SOC (effective)"},
                 "spielraum_heute": {"name": "Spielraum heute" if de else "Headroom today"},
                 "pv_rest_heute": {"name": "PV-Rest heute" if de else "PV remaining today"},
                 "verbrauch_bis_pv_ende": {"name": "Verbrauch bis PV-Ende" if de else "Consumption until PV end"},
                 "akku_fehlt": {"name": "Hausakku fehlt bis voll" if de else "Home battery missing to full"},
                 "akku_voll_um": {"name": "Hausakku voll um" if de else "Home battery full at"},
                 "pv_prognose_morgen": {"name": "PV-Prognose morgen (korrigiert)" if de else "PV forecast tomorrow (corrected)"},
                 "pv_prognose_heute": {"name": "PV-Prognose heute (korrigiert)" if de else "PV forecast today (corrected)"},
                 **{f"pv_prognose_tag_{n}": {"name": f"PV-Prognose Tag {n}" if de else f"PV forecast day {n}"}
                    for n in range(3, 8)},
                 "verbleibende_energie": {"name": "Verbleibende Energie" if de else "Remaining energy"},
                 "pv_treffer_gestern": {"name": "PV-Prognose Treffer gestern" if de else "PV forecast accuracy yesterday"},
                 "pv_treffer_schnitt": {"name": "PV-Prognose Treffer Schnitt" if de else "PV forecast accuracy average"},
                 "pv_vertrauen": {"name": "PV-Korrektur nächste Stunde" if de else "PV correction next hour"},
                 "pv_verfahren": {"name": "PV-Korrekturverfahren" if de else "PV correction method",
                                  "state": {"roh": "Roh (noch nichts gelernt)" if de else "Raw (nothing learned yet)",
                                            "kalibriert": "Kalibriert je Vorlaufzeit" if de else "Calibrated by lead time",
                                            "nowcast": "Kalibriert + Nowcast" if de else "Calibrated + nowcast"}},
                 "pv_fehler": {"name": "PV-Prognosefehler je Stunde" if de else "PV forecast error per hour"},
                 "verbrauch_gelernt": {"name": "Verbrauch gelernt" if de else "Consumption learned"},
                 "pv_kalibriertage": {"name": "PV-Lerntage" if de else "PV learning days"},
                 "soc_effektiv": {"name": "SOC effektiv" if de else "SOC (effective)"},
                 "soc_schaetzfehler": {"name": "SOC-Schätzfehler" if de else "SOC estimation error"},
                 "ladebedarf": {"name": "Ladebedarf bis Ziel" if de else "Energy to target"},
                 "leistung_gelernt": {"name": "Leistung gelernt" if de else "Learned power"},
                 "minsoc_budget": {"name": "Budget unter MinSOC" if de else "Budget below min SOC"},
                 "grundverbrauch": {"name": "Grundverbrauch" if de else "Base consumption"},
                 "pv_leistung": {"name": "PV-Leistung gesamt" if de else "PV power total"},
                 "hausverbrauch": {"name": "Hausverbrauch" if de else "House consumption"},
                 "ueberschuss": {"name": "PV-Überschuss" if de else "PV surplus"},
                 "bezug": {"name": "Bezug (Netz + Akku)" if de else "Draw (grid + battery)"},
                 "tagesmax": {"name": "Tagesmax-Prognose heute" if de else "Max temperature today"},
                 "minsoc_reserve": {"name": "Reserve MinSOC dynamisch" if de else "Dynamic min SOC reserve"},
                 "einschalten_ab": {"name": "Einschalten ab" if de else "Switch on from"},
                 "ziel_soc": {"name": "Ziel-SOC Nacht" if de else "Night target SOC"},
                 "ziel_herleitung": {"name": "Ziel-Herleitung" if de else "Target derivation"},
                 "ladestart": {"name": "Ladestart" if de else "Charge start"},
                 "soc_prognose": {"name": "SOC zum Fensterbeginn" if de else "SOC at window start"},
                 "ladestatus": {"name": "Lade-Status" if de else "Charge status"},
                 "nacht_kwh": {"name": "Netzladung letzte Nacht" if de else "Grid charge last night"},
                 "nacht_start_soc": {"name": "Start-SOC letzte Nacht" if de else "Start SOC last night"},
                 "nacht_ziel_soc": {"name": "Ziel-SOC letzte Nacht" if de else "Target SOC last night"},
                 "letzte_vollladung": {"name": "Letzte Vollladung" if de else "Last full charge"},
                 # Kosten (seit 0.17.0)
                 **KOSTEN_NAMEN[i],
                 "akku_einkaufspreis": {"name": "Akku-Einkaufspreis" if de else "Battery purchase price"},
                 "ladekosten": {"name": "Ladekosten laufende Ladung" if de else "Cost of current charge"},
                 "letzte_ladung": {"name": "Ladekosten letzte Ladung" if de else "Cost of last charge"},
                 # Autarkie (seit 0.18.0)
                 **{f"{art}_{z}": {"name": f"{an[i]} {zn[i]}"}
                    for art, an in (("autarkie", ("Autarkie", "Self-sufficiency")),
                                    ("eigenverbrauch", ("Eigenverbrauch", "Self-consumption")))
                    for z, zn in (("tag", ("heute", "today")), ("monat", ("Monat", "month")),
                                  ("jahr", ("Jahr", "year")))},
                 "akku_pv_anteil": {"name": "PV-Anteil im Akku" if de else "PV share in battery"},
                 "energie_verbrauch": {"name": "Verbrauch seit Beginn" if de
                                       else "Consumption since start"},
                 "energie_autark": {"name": "Verbrauch autark seit Beginn" if de
                                    else "Self-sufficient consumption since start"}},
      "switch": {"aktiv": {"name": "Brain aktiv" if de else "Brain active"},
                 "boost_abend": {"name": "Boost bis Abend" if de else "Boost until evening"},
                 "boost_morgen": {"name": "Boost bis Morgen" if de else "Boost until morning"},
                 "minsoc_dynamisch": {"name": "MinSOC dynamisch" if de else "Dynamic min SOC"},
                 **{k: {"name": v[i]} for k, v in SCHALTER_REGLER.items()}},
      "number": {"prioritaet": {"name": "Priorität" if de else "Priority"},
                 "einschalten_ab": {"name": "Einschalten ab" if de else "Switch on from"},
                 "abwerfen_ab": {"name": "Abwerfen ab Bezug" if de else "Shed from draw"},
                 "minsoc": {"name": "MinSOC Hausakku" if de else "Home battery min SOC"},
                 "minsoc_speicher": {"name": "MinSOC Hausakku mit Speicher" if de else "Home battery min SOC (late shift)"},
                 **{k: {"name": v[i]} for k, v in ZAHL_REGLER.items()}},
      "select": {"modus": {"name": "Modus" if de else "Mode"},
                 "klima_betriebsart": {"name": "Klima-Betriebsart" if de else "Air conditioning mode"}},
      "binary_sensor": {"eingaenge": {"name": "Eingänge fehlen" if de else "Inputs missing"},
                        "quota_fallback": {"name": "Quota-Fallback" if de else "Quota fallback"},
                        "spaetschicht": {"name": "Spätschicht heute" if de else "Late shift today"},
                        "soc_geschaetzt": {"name": "SOC geschätzt" if de else "SOC estimated"},
                        "einstecken": {"name": "Einstecken nötig" if de else "Plug in needed"},
                        "minsoc_dyn_frei": {"name": "MinSOC dynamisch frei" if de else "Dynamic min SOC open"},
                        "vollladung_faellig": {"name": "Vollladung fällig" if de else "Full charge due"},
                        "laedt": {"name": "Netzladung läuft" if de else "Grid charging"}}},
     "issues": {"eingaenge_fehlen": {
      "title": "PV-Brain: Eingänge fehlen" if de else "PV brain: inputs missing",
      "description": ("Diese Eingänge liefern länger als 60 s keinen gültigen Wert: {liste}. Der Brain nimmt dafür die sichere Richtung (Last gesperrt, Abwurf, Ersatzwert für Regler). Prüfe, ob ein Helfer umbenannt oder eine Integration ausgefallen ist."
                      if de else "These inputs have had no valid value for more than 60 s: {liste}. The brain falls back to the safe side.")},
      "hausakku_modus": {
      "title": "Hausakku: externe Steuerung fehlt" if de else "Home battery: external control missing",
      "description": ("Der Batteriemodus steht seit über 10 Minuten auf „{modus}“ statt „{erwartet}“ – z. B. nach einem Update des Wechselrichters oder einem Verbindungsabriss. Solange lädt die Integration den Akku nachts nicht aus dem Netz. Externe Batteriesteuerung am Wechselrichter prüfen."
                      if de else "The battery mode has been {modus} instead of {erwartet} for more than 10 minutes. Night charging is paused.")},
      "plan_veraltet": {
      "title": "{last}: Ladeplan ohne Kalender" if de else "{last}: charging plan without calendar",
      "description": ("Der Kalender {kalender} ist seit über 24 Stunden nicht lesbar. Die gemerkte Schicht ist nicht mehr verlässlich, deshalb plant die Wallbox vorsichtig: Nachtziel mindestens „SRB max“, kein Speicher-Support, kein abgesenktes Hausakku-Gate. Die Meldung verschwindet, sobald der Kalender wieder lesbar ist."
                      if de else "The calendar {kalender} has not been readable for more than 24 hours. The wallbox plans on the safe side until it is readable again.")},
      "id_belegt": {
      "title": "entity_id {entity_id} ist belegt" if de else "Entity ID {entity_id} is taken",
      "description": ("Die Integration legt {entity_id} nicht an, weil die ID schon belegt ist – vermutlich läuft die AppDaemon-App pv_allocator noch oder HA wurde danach nicht neu gestartet. App in apps.yaml deaktivieren, Home Assistant neu starten. Angelegt mit Suffix _2 würde die ID dauerhaft falsch bleiben, deshalb wird gewartet."
                      if de else "The integration does not create {entity_id} because the ID is taken. Disable the AppDaemon app and restart Home Assistant.")}},
    }

(ziel / "translations").mkdir(exist_ok=True)
for name, i in (("strings.json", 0), ("translations/de.json", 0), ("translations/en.json", 1)):
    (ziel / name).write_text(json.dumps(bau(i), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("ok")
