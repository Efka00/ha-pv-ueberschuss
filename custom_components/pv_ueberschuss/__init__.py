"""PV-Überschuss – verteilt den PV-Überschuss auf Lasten nach Priorität.

Version 1.3.1

Changelog:
    0.1.0  2026-12-04  Grundgerüst: Hauptentry, Lasten als Subentries,
                       Brain-Laufzeit ohne Logik, Sensoren, Master-Schalter.
    0.2.0  2026-12-04  Allokator portiert (logik.py), Diagnose-Sensor
                       fehlende Eingänge.
    0.2.1  2026-12-04  CI: Übersetzungstext ohne spitze Klammern (hassfest
                       las "<kennung>" als HTML), pytest-Suchpfad.
    0.3.0  2026-12-04  Phase 2 Entfeuchter: Plattformen number und select
                       (Priorität je Last, eigene Regler), Speicher laden
                       vor den Plattformen.
    0.4.0  2026-12-04  Phase 2 Pool und Klimas (Aktoren, Entities). Hier
                       nur die Versionsnummer.
    0.4.1  2026-12-04  Modus "Deaktiviert" (aktor.py, lasttypen.py).
    0.4.2  2026-12-04  Startzeit/Tagesmax als feste Werte (lasttypen.py,
                       brain.py).
    0.5.0  2026-12-05  Wallbox schaltet selbst (wallbox.py, aktor.py).
    0.6.0  2026-12-05  Bedienung über ein Menü wie die Bewässerung
                       (config_flow.py, Options-Flow).
    0.7.0  2026-12-05  Wallbox mit einheitlichem Modus, Vollladen als Vorrang
                       (wallbox.py, aktor.py, lasttypen.py).
    0.8.0  2026-12-05  Ladeplanung des Autos in der Integration (ladeplan.py,
                       planer.py): ersetzt ev_minsoc_planer (AppDaemon) und
                       automation.ev1_soc_einstellen. PV-Prognose als Quelle.
    0.9.0  2026-12-05  Wallbox: Akku-Schutz als Regel, Hand-Erkennung an der
                       go-e, SOC-Schätzung bei Auto offline (wallbox.py,
                       aktor.py, soc.py). Ersetzt sensor.ev1_soc_effektiv und
                       die Puffer-Automation.
    0.9.1  2026-12-05  Ladeplan: Kalender nach 60 s erneut lesen, wenn er
                       beim Start noch nicht bereit ist (planer.py).
    0.9.2  2026-12-06  Netzbezug aus dem Überschuss herausgerechnet (logik.py)
                       – Netzladung des Hausakkus zählt nicht mehr als
                       Überschuss.
    0.10.0 2026-12-10  Tagesbilanz (prognose.py, tagesbilanz.py): gelerntes
                       Verbrauchsprofil, kalibrierte PV-Prognose, Spielraum
                       heute. Nur Anzeige. Idee aus Akkudoktor-EOS.
    0.11.0 2026-12-10  Lernende PV-Korrektur (pvlernen.py) nach dem Vorbild
                       von EOS: Archiv ausgegebener Prognosen, Faktor je
                       Vorlaufzeit, Nowcast, Schattenbetrieb.
    0.11.1 2026-12-10  Startwerte der PV-Korrektur aus den Stunden-Sensoren
                       rekonstruiert (Solcast speichert detailedHourly nicht
                       im Recorder).
    0.12.0 2026-12-12  Wallbox: Einstecken nötig (Erinnerung, wenn das Auto
                       nicht steckt, die nächste Nacht aber laden würde).
                       Kein Fehlalarm "Eingänge fehlen" / "Kalender nicht
                       lesbar" mehr beim HA-Start.
    0.13.0 2026-12-14  Lernende Einschaltschwelle (lastlernen.py), dynamischer
                       MinSOC aus der Tagesbilanz, Netz-Limit für die Wallbox,
                       Ablaufzeiten (Octopus-Nacht, Vollladen, Plandaten).
    0.14.0 2026-12-15  Hausakku als eigenes Gerät: Nachladung aus dem Netz
                       (ersetzt die Automation samt Helfern), Winter-
                       Vollladung, Entladesperre zieht von der Wallbox um.
    0.15.0 2026-12-16  Ladestart des Hausakkus auch tagsüber (SOC-Prognose zum
                       Fensterbeginn), echte Startzeit beim Laden. Keine Helfer
                       mehr: Grundverbrauch, Überschuss und Bezug rechnet die
                       Integration selbst, Tagesmax aus der Wettervorhersage
                       (wetter.py), globale Regler und Speicherentladung der
                       Wallbox sind eigene Entities. PV-Ist = Dach + Neben-
                       anlagen, Hausverbrauch selbst gerechnet, PV-Lernstand
                       einmal neu ab dem Umbau am 15.12.2026.
    0.15.1 2026-12-16  Neue Anlage ohne Vorbelegung der Rückfall-Quellen
                       (Überschuss, Bezug, Tagesmax, Hausverbrauch,
                       Grundverbrauch alt): Die Helfer dahinter gibt es nicht
                       mehr, auf einem fremden System erst recht nicht. Nur
                       const.py, Formulartexte und Tests.
    1.0.0  2026-12-16  PV-Prognose ganz auf Open-Meteo Solar Forecast: je Tag
                       eine Liste von Anlagen, jede mit eigener Tagesform
                       (pvprognose.py). Lernschicht startet je Quelle neu und
                       füllt sich aus den aufgezeichneten Stundenwerten.
                       Ladeplan mit korrigierter Prognose. Neue Sensoren:
                       PV-Prognose heute, Verbleibende Energie, Prognose-
                       Treffer gestern/Schnitt. Eigenes Symbol (brand/).
    1.0.1  2026-12-16  PV-Prognose Tag 3 bis 7 (roh, Summe aller Anlagen aus
                       den Folge-Sensoren von Open-Meteo) – die Uhr-Karte
                       braucht Solcast nicht mehr. Prognose-, Verbleibende-
                       Energie- und Treffer-Sensoren schreiben Langzeit-
                       Statistik (Tageswerte "Prognose vs. Ist"). Hausakku
                       voll um: hält "voll seit" fest statt jede Minute neu
                       zu schreiben, Attribut "stand" sagt in Worten, warum
                       keine Uhrzeit dasteht. Dasselbe Attribut an PV-
                       Korrektur nächste Stunde und PV-Prognosefehler.
    1.0.2  2026-12-16  Tagesmax über Neustarts (wetter.py, brain.py): der
                       letzte Wert aus der Wettervorhersage bleibt im
                       Speicher; bis zur ersten Abfrage meldet der Brain
                       Tagesmax nicht als fehlenden Eingang. Vorher stand
                       nach jedem Neuladen ~10 s "Eingänge fehlen".
                       PV-Erzeugung Dach: Standard und Formulartext auf den
                       DC-Eingang (const.py) – die bisherige Vorbelegung
                       "PV – Ertrag Gesamt" enthielt Carport und Spielhaus
                       schon, sie zählten doppelt. Der Lernstand hängt jetzt
                       auch am PV-Ist (tagesbilanz.py) und baut sich beim
                       Umstellen und beim ersten Start einmal neu aus dem
                       Recorder auf.
    1.1.0  2026-12-17  Gezielte Verdrängung statt Greedy (logik.py 0.5.0,
                       Schalter entfällt). Lasttyp "Verbraucher (Schalter)",
                       "Generisch" nicht mehr im Menü (lasttypen.py 0.11.0).
                       Zweite Wallbox vorbereitet: Budget und gemeinsame
                       Leitung (16 A je Phase) nach Ladebedarf geteilt – das
                       leerere Auto bekommt mehr –, Entladesperre über alle
                       (wallbox.py 0.6.0, aktor.py 0.10.0, brain.py 0.12.0).
                       Grund/Attribute zeigen Teilen und Verdrängung
                       (sensor.py 0.14.0). Kalibriertage ohne reine
                       Nachtstunden (pvlernen.py).
    1.1.1  2026-12-18  PV-Prognose Tag 3 bis 7 korrigiert mit dem Faktor für
                       morgen (pvlernen.py, tagesbilanz.py, sensor.py).
    1.1.2  2026-12-18  go-e MQTT alt (0.26) und neu (ab 1.0, kleingeschriebene
                       Kennungen) gleichermaßen: Lesen normalisiert, Selects
                       mit der angebotenen Option (wallbox.py, aktor.py). Die
                       Reihenfolge der Updates ist egal.
    1.2.0  2026-12-18  Stromkosten in der Integration (kosten.py,
                       kostenrechnung.py): Netzkosten und Realkosten je Gruppe
                       (Auto, Klima, Pool, Entfeuchter, Verbraucher, Haus,
                       gesamt) für Tag/Monat/Jahr, Akku-Einkaufspreis,
                       Ladekosten je Wallbox. Ersetzt Ladekosten-Automation,
                       Tarif-Zähler und Realpreis-Templates; Startwerte
                       einmal aus deren Stand.
    1.3.0  2026-12-21  Autarkie richtig gerechnet (kosten.py AUTARKIE): Akku-
                       strom zählt nur mit seinem PV-Anteil als autark, der
                       wie der Einkaufspreis mitgeführt wird. Autarkie und
                       Eigenverbrauch (mit Nebenanlagen) je Tag/Monat/Jahr,
                       PV-Anteil im Akku, Energiezähler für die Jahreskarte.
                       WARUM: Kostal zählt Akkustrom immer als autark, auch
                       nach Netzladung (21.12.: Kostal 73 %, richtig ~30 %).
    1.3.1  2026-12-23  Kosten, Verbrauch und Autarkie zählen weiter, wenn eine
                       Nebenanlage offline ist (sie gilt so lange als 0 W;
                       brain.py, kostenrechnung.py). WARUM: Die Steckdose am
                       Spielhaus fiel immer wieder aus, jedes Mal stand die
                       ganze Rechnung (23.12.: 2,7 h ohne Buchung).
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .brain import Brain
from .const import DOMAIN
from .entity import HERSTELLER

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

type PVConfigEntry = ConfigEntry[Brain]


async def async_setup_entry(hass: HomeAssistant, entry: PVConfigEntry) -> bool:
    brain = Brain(hass, entry)
    # Hauptgerät vorab anlegen: die Lastgeräte verweisen per via_device darauf.
    geraet = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name="PV-Brain",
        manufacturer=HERSTELLER,
        model="Brain",
    )
    brain.geraet_id = geraet.id
    # Rangliste und eigene Regler müssen stehen, bevor Entities und der
    # erste Zyklus sie lesen.
    await brain.async_laden()
    entry.runtime_data = brain
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    brain.async_start()
    entry.async_on_unload(brain.async_stop)
    # Quellen geändert oder Last angelegt/bearbeitet/gelöscht -> neu laden.
    # Hinweis: Dabei gehen laufende Ride-through-Timer verloren (Einschalten
    # bestätigt sich neu, Abwurf zählt neu) – bewusst in Kauf genommen.
    entry.async_on_unload(entry.add_update_listener(_neu_laden))
    return True


async def _neu_laden(hass: HomeAssistant, entry: PVConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: PVConfigEntry) -> bool:
    entladen = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if entladen:
        await entry.runtime_data.async_sichern()
    return entladen
