# PV-Überschuss

Custom Integration für Home Assistant: verteilt den PV-Überschuss auf mehrere
Lasten (Wallbox, Klimas, Pool, Entfeuchter, …) nach Priorität. Ersetzt die
AppDaemon-App `pv_allocator.py` (v2.0).

> **Stand 1.3.1:** Phase 1 läuft seit 04.12.2026 live (Allokator aus
> `pv_allocator.py` v2.0, Entscheidungen im Vergleichstest identisch).
> Phase 2 abgeschlossen: Alle Lasten schalten selbst – Entfeuchter, Pool,
> Klimas und die Wallbox (go-e inkl. Ampere, Phasen, Netz-Pflichtladen).
> Seit 0.8.0 plant die Wallbox selbst (Schichtkalender, PV-Prognose,
> Nachtziel, Spätschicht, Hausakku-Gate) – ersetzt `ev_minsoc_planer` und
> `ev1_soc_einstellen`. Seit 0.9.0 auch die SOC-Schätzung bei Auto offline
> und ein fester Akku-Schutz (der Hausakku lädt das Auto nur beim PV-Laden).
> Außen bleiben die Ladekosten.
> Seit 0.10.0 rechnet eine Tagesbilanz aus gelerntem Verbrauch und
> kalibrierter Prognose, ob der Hausakku heute noch voll wird (erst Anzeige).
> Die PV-Prognose wird seit 0.11.0 je Vorlaufzeit gegen den echten Ertrag
> gelernt (nach dem Vorbild der lernenden Prognose von Akkudoktor-EOS).
> Seit 0.12.0 meldet die Wallbox „Einstecken nötig“, wenn das Auto nicht
> steckt, die nächste Nacht aber laden würde (Erinnerung per Automation).
> Seit 0.13.0 lernt jede Last ihre Leistung (Einschalten ab = gelernt + 10 %),
> der MinSOC gibt nach, wenn der Akku laut Bilanz trotzdem voll wird, die
> Wallbox hält das Netz-Limit ein, und Octopus-Nacht/Vollladen laufen ab.
> Seit 0.14.0 steuert die Integration auch die Nachladung des Hausakkus
> (eigenes Gerät „Hausakku“, Ziel aus gelerntem Verbrauch und korrigierter PV).
> Seit 0.15.0 zeigt der Ladestart schon tagsüber die voraussichtliche Uhrzeit,
> und die Integration hängt an keinem Helfer mehr: Grundverbrauch, Überschuss
> und Bezug rechnet sie aus den Geräte-Sensoren, die Tagesmax-Prognose holt sie
> aus der Wettervorhersage, die globalen Regler sind eigene Entities. PV-Ist
> umfasst jetzt alle Anlagen (Dach, Carport, Spielhaus) wie die Prognose.
> Seit 0.15.1 schlägt das Formular einer neuen Anlage für die Rückfall-Quellen
> nichts mehr vor; auf einem frischen System startet die Integration sauber
> (Hauptschalter aus, „Eingänge fehlen“ nennt, was noch einzutragen ist).
> 1.0.0 stellt die PV-Prognose ganz auf Open-Meteo Solar Forecast um: je
> Anlage ein Tages-Sensor mit eigenen Stundenwerten, die Lernschicht korrigiert
> sie, und auch der Ladeplan der Wallbox nutzt jetzt die korrigierte Prognose.
> Neu sind PV-Prognose heute, Verbleibende Energie und der Prognose-Treffer
> (gestern, Schnitt 14 Tage) – sie ersetzen die Helfer und die Treffer-
> Automation. Dazu ein eigenes Symbol.
> 1.0.1 ergänzt PV-Prognose Tag 3 bis 7 (Summe aller Anlagen) und
> Langzeit-Statistik für Prognose und Treffer – Solcast wird nicht mehr gebraucht.
> „Hausakku voll um“ zeigt „voll seit“ und sagt im Attribut `stand`, warum
> sonst keine Uhrzeit dasteht; ebenso PV-Korrektur und Prognosefehler.
> 1.0.2: Tagesmax aus der Wettervorhersage übersteht einen Neustart – kein
> kurzes „Eingänge fehlen“ mehr nach dem Neuladen. „PV-Erzeugung Dach“ ist
> nur noch das Dach (DC-Eingang); bisher zählten Carport und Spielhaus im
> Ist doppelt. Die PV-Korrektur lernt einmal neu aus dem Recorder.
> 1.1.0: Das Auto verdrängt nur noch so viele Lasten, wie es braucht (der
> Schalter „Greedy-Verdrängung“ entfällt). Neuer Lasttyp „Verbraucher
> (Schalter)“ für alles, was nur an/aus kennt. Eine zweite Wallbox an
> derselben Leitung ist vorbereitet: Überschuss und Leitung (16 A je Phase)
> werden nach Ladebedarf geteilt (das leerere Auto bekommt mehr), die
> Entladesperre des Hausakkus gilt für beide.
> 1.1.1: PV-Prognose Tag 3 bis 7 sind jetzt korrigiert wie heute und morgen
> (mit dem gelernten Faktor für morgen); der rohe Wert steht im Attribut `roh`,
> das Attribut `stand` sagt, ob schon korrigiert wird.
> 1.1.2: Die Wallbox läuft mit der go-e-MQTT-Integration bis 0.26 („Charge“)
> und ab 1.0 („charge“) – die Reihenfolge der beiden Updates ist egal.
> 1.2.0: Die Stromkosten rechnet die Integration selbst (siehe „Kosten“
> unten) – Ladekosten je Ladung, Netzkosten nach Tarif und Realpreis aus
> einem Strommix. Die drei Systeme in HA können danach aus.
> 1.3.0: Autarkie und Eigenverbrauch rechnet die Integration selbst (siehe
> „Autarkie“ unten) – Akkustrom aus Netzladung zählt nicht mehr als autark.
> 1.3.1: Ist eine Nebenanlage offline, laufen Kosten und Autarkie weiter (die
> Anlage zählt so lange als 0 W); vorher stand die ganze Rechnung.
> Umstieg nach [docs/migration.md](docs/migration.md).

## Aufbau

- **Hauptgerät „PV-Brain“** (Config Entry): Quellen (Überschuss, SOC, Bezug,
  Einspeisung, …) und die globalen Regler.
- **Je Last ein Subentry** mit eigenem Gerät. Bedienung wie die
  Bewässerung über **ein Zahnrad** mit Menü: Anlage einstellen, Last
  hinzufügen, Last bearbeiten, Lasten löschen. Neue Last = kein Code.
  Welche Felder eine Last hat, bestimmt ihr **Lasttyp** (`lasttypen.py`).
- **Aktor je Last**: Phase-1-Typen schreiben nur das Freigabe-Boolean
  (`input_boolean.freigabe_*`), Schalten und Geräteschutz machen die
  HA-Automationen (nur noch die Wallbox). Selbst schaltend (`aktor.py`):
  - **Entfeuchter** (0.3.0): Mindestlaufzeit/-pause, Hand-Erkennung,
    täglicher Reset.
  - **Pool-Pumpe** (0.4.0): zusätzlich Filtrations-Quota (Netz-Garantie,
    `pool.py`), Zwangslauf bei laufender Wärmepumpe, Abschaltzeit 22 Uhr.
  - **Pool-Wärmepumpe** (0.4.0): Boost-Schalter, Turbo per localtuya,
    Trockenlauf-Schutz (nur mit laufender Pumpe).
  - **Klimas** (0.4.0): hvac_mode aus der gemeinsamen Betriebsart
    (`select.brain_klima_betriebsart`), Hand-Erkennung über Soll/Ist.
  - **Wallbox** (0.5.0): einziger Besitzer der go-e. Zustandsautomat aus
    `ev1_charging` (`wallbox.py`: PV-Laden, Netz-Pflichtladen bis MinSOC mit
    Hausakku-Sperre, MaxSOC, Vollladen, Spätschicht), Ampere für die
    aktuelle Phase und Phasenwechsel mit Hysterese im 20-s-Takt.
    Lademerker als `sensor.brain_wallbox_lademerker`.
  - Geräteschutz (Zwangslauf, Trockenlauf) gilt auch bei „Brain aktiv“ aus.
  - **Modi** (alle Lasten, auch die Wallbox): Automatik, Manuell (bis zum
    Reset 00:06), Aus (schaltet ab und hält aus), Deaktiviert (Last komplett
    raus, auch ohne Geräteschutz – z. B. Pool im Winter, wenn die Steckdose
    anders genutzt wird).
  - **Vollladen** (Wallbox): Vorrang in Automatik – lädt voll, ohne MinSOC/
    MaxSOC anzufassen; endet, wenn das Auto voll ist oder ausgesteckt wird.
- **Priorität**: `number.brain_<kennung>_prioritaet` je Last, eine
  gemeinsame Rangliste 1..N (ersetzt `priority_normalizer`).
- **Eigene Regler** (Typen mit `eigene_regler`, zuerst Entfeuchter):
  Modus, Einschalten ab, Abwerfen ab, MinSOC als Entities statt Helfer.

## Kosten (seit 1.2.0)

Eine Rechnung statt drei (`kosten.py`, rein; `kostenrechnung.py`, HA). In
jedem Zyklus der Strommix: PV, Akku und Netz ins Haus, Netz und PV in den
Akku. Den Netzbezug bekommen die Lasten nach Vorrang (Auto › Klima › Pool ›
Entfeuchter › Verbraucher), der Rest kommt aus PV und Akku; das Haus ist der
Rest. Gruppen ergeben sich aus den Lasttypen.

- **Netzkosten** (wie die Stromrechnung): Netzbezug × Arbeitspreis, je
  Gruppe und Tag/Monat/Jahr, kWh nach Tarif („nacht“ = günstigerer
  Zeitslot, bei Octopus Go 0–5 Uhr) als Attribute. Haus enthält die
  Netzladung des Hausakkus. `sensor.brain_netzkosten_<gruppe>_<tag|monat|jahr>`.
- **Realkosten**: jede kWh mit ihrem Preis – Netz zum Tarif, Akku zum
  **Akku-Einkaufspreis** (`sensor.brain_akku_einkaufspreis`, mittlerer
  Preis des Inhalts inkl. Verluste), PV zur **Einspeisevergütung**
  (`number.brain_einspeiseverguetung`, 8 ct). Je Zeitraum
  `sensor.brain_realkosten_<gruppe>_<zeitraum>`, seit Beginn
  `sensor.brain_realkosten_<gruppe>`, gerade `sensor.brain_kostenrate_<gruppe>` (€/h).
- **Ladekosten** je Wallbox: laufende Ladung (Einstecken bis Ausstecken)
  und letzte Ladung mit PV/Akku/Netz-nachts/Netz-tags, Meldung am Ende.
- Quellen im Zahnrad → Anlage: Strompreis (Pflicht für die Kosten),
  Wirkungsgrad und Gesundheit des Hausakkus (optional).
- Startwerte einmal aus den alten Zählern; fehlt ein Wert, gibt es keine
  Buchung statt einer erfundenen. Ausnahme seit 1.3.1: Eine Nebenanlage, die
  offline ist, zählt als 0 W. Das Attribut `stand` an
  `sensor.brain_kostenrate_gesamt` nennt sie dann.

## Autarkie (seit 1.3.0)

Kostal zählt Strom aus dem Hausakku immer als autark – auch wenn der Akku
nachts aus dem Netz geladen wurde (21.12.2026: Kostal 73 %, richtig rund
30 %). Die Integration rechnet auf dem Strommix der Kosten:

- **PV-Anteil im Akku** (`sensor.brain_akku_pv_anteil`): gemischt wie der
  Akku-Einkaufspreis – PV-Ladung hebt ihn, Netzladung senkt ihn. Start bei
  0 %; nach einem vollen Zyklus egal.
- **Autarkie** = (PV direkt + Akku × PV-Anteil) ÷ Verbrauch,
  `sensor.brain_autarkie_<tag|monat|jahr>`. Attribute: je Gruppe (Auto,
  Haus, …), kWh, `wie_kostal` (PV + Akku ÷ Verbrauch) zum Vergleich, `seit`
  solange der Zeitraum vor dem Umstieg begann.
- **Eigenverbrauch** = (PV − Einspeisung) ÷ PV, mit den Nebenanlagen,
  `sensor.brain_eigenverbrauch_<tag|monat|jahr>`.
- **Energiezähler** seit Beginn (kWh, für Langzeitstatistik und
  Jahreskarte): `sensor.brain_energie_verbrauch`, `sensor.brain_energie_autark`.
- Monat und Jahr zählen ab dem Umstieg neu (nichts aus Kostal übernommen).
- Nicht die Bilanz 1 − Netzbezug ÷ Verbrauch: nach einer Nacht mit
  Netzladung wäre der Tag sonst negativ.

## Phasen

1. Brain-Kern, Schnittstelle unverändert (liest die bestehenden Helfer,
   schreibt dieselben `freigabe_*`, `sensor.brain_*` mit denselben IDs).
2. Pro Gerät: Helfer → eigene Entities, Hands-Automation in die Integration
   (inkl. Phasenumschaltung der Wallbox), Dashboard nachziehen.
   Reihenfolge: Entfeuchter (0.3.0), Pool-Pumpe, Pool-WP, Klimas (0.4.0),
   Wallbox (0.5.0). Abgeschlossen.
3. Speicher-Nachladung (zuletzt), dazu PV-Prognose.

## Vorgemerkt (Endausbau)

- **Mehrere Wallboxen**: seit 1.1.0 vorbereitet (gemeinsame Leitung,
  geteiltes Budget, eine Entladesperre). Offen: im Betrieb testen, sobald
  die zweite go-e hängt; ggf. Lastmanagement der go-e-App statt/zusätzlich.
- **Kalender**: automatische Entscheidung, wer welche Last bekommt
  (z. B. Schichtplan → welches Auto lädt).
- **Speicher-Nachtladung** (heute Template-Sensoren und Automationen):
  eigener Eintrag „Hausakku“, nutzt dieselben Prognose-Quellen wie der
  Ladeplan.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Die Tests laufen ohne Home Assistant. Jeder „Fallstrick“ aus der
Systemdoku ist ein eigener Regressionstest.

Zweite Ebene, gegen echtes Home Assistant (Config Flow, Subentries,
entity_ids, ID-Schutz):

```bash
pip install pytest-homeassistant
pytest
```

Das Paket kommt von Home Assistant selbst und passt zur jeweils neuesten
HA-Version (Python 3.14 nötig). Nicht zusammen mit dem früheren
`pytest-homeassistant-custom-component` installieren.

## Neue Last, neuer Typ

- **Neue Last eines vorhandenen Typs** (z. B. zweite Wallbox): Zahnrad →
  „Last hinzufügen“. Die Kennung bestimmt die entity_ids
  (`sensor.brain_<kennung>`).
- **Neuer Gerätetyp**: ein Eintrag in `LASTTYPEN` (`lasttypen.py`) plus
  Texte in `scripts/texte.py`, dann `python3 scripts/texte.py` (erzeugt
  `strings.json` und `translations/`). Ein Test schlägt fehl, wenn Texte
  fehlen.
