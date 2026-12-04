# PV-Überschuss

Custom Integration für Home Assistant: verteilt den PV-Überschuss auf mehrere
Lasten (Wallbox, Klimas, Pool, Entfeuchter, …) nach Priorität. Ersetzt die
AppDaemon-App `pv_allocator.py` (v2.0).

> **Stand 0.3.0:** Phase 1 läuft seit 04.12.2026 live (Allokator aus
> `pv_allocator.py` v2.0, Entscheidungen im Vergleichstest identisch).
> Phase 2 begonnen: Priorität als Entity mit eigener Rangliste für alle
> Lasten, der Entfeuchter schaltet selbst. Umstieg nach
> [docs/migration.md](docs/migration.md).

## Aufbau

- **Hauptgerät „PV-Brain“** (Config Entry): Quellen (Überschuss, SOC, Bezug,
  Einspeisung, …) und die globalen Regler.
- **Je Last ein Subentry** mit eigenem Gerät. Neue Last = in der Integration
  „Last hinzufügen“, kein Code. Welche Felder eine Last hat, bestimmt ihr
  **Lasttyp** (`lasttypen.py`).
- **Aktor je Last**: Phase-1-Typen schreiben nur das Freigabe-Boolean
  (`input_boolean.freigabe_*`), Schalten und Geräteschutz machen die
  HA-Automationen. Der Entfeuchter schaltet seit 0.3.0 selbst
  (Mindestlaufzeit/-pause, Hand-Erkennung, täglicher Reset).
- **Priorität**: `number.brain_<kennung>_prioritaet` je Last, eine
  gemeinsame Rangliste 1..N (ersetzt `priority_normalizer`).
- **Eigene Regler** (Typen mit `eigene_regler`, zuerst Entfeuchter):
  Modus, Einschalten ab, Abwerfen ab, MinSOC als Entities statt Helfer.

## Phasen

1. Brain-Kern, Schnittstelle unverändert (liest die bestehenden Helfer,
   schreibt dieselben `freigabe_*`, `sensor.brain_*` mit denselben IDs).
2. Pro Gerät: Helfer → eigene Entities, Hands-Automation in die Integration
   (inkl. Phasenumschaltung der Wallbox), Dashboard nachziehen.
   Reihenfolge: Entfeuchter, Pool-Pumpe, Pool-WP, Klimas, Wallbox.
3. Speicher-Nachladung (zuletzt), dazu PV-Prognose.

## Vorgemerkt (Endausbau)

- **Mehrere Wallboxen**: einstellbar, welche Vorrang hat oder ob beide
  laden. Das EV-Budget muss dann nach Priorität geteilt werden – heute
  bekäme jede Wallbox den vollen Überschuss.
- **Kalender**: automatische Entscheidung, wer welche Last bekommt
  (z. B. Schichtplan → welches Auto lädt).
- **PV-Prognose** und **Speicher-Nachtladung** (heute Template-Sensoren,
  Automationen und `ev_minsoc_planer.py`).

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Die Tests laufen ohne Home Assistant. Jeder „Fallstrick“ aus der
Systemdoku ist ein eigener Regressionstest.

Zweite Ebene, gegen echtes Home Assistant (Config Flow, Subentries,
entity_ids, ID-Schutz):

```bash
pip install pytest-homeassistant-custom-component
pytest
```

## Neue Last, neuer Typ

- **Neue Last eines vorhandenen Typs** (z. B. zweite Wallbox): in der
  Integration „Last hinzufügen“. Die Kennung bestimmt die entity_ids
  (`sensor.brain_<kennung>`).
- **Neuer Gerätetyp**: ein Eintrag in `LASTTYPEN` (`lasttypen.py`) plus
  Texte in `scripts/texte.py`, dann `python3 scripts/texte.py` (erzeugt
  `strings.json` und `translations/`). Ein Test schlägt fehl, wenn Texte
  fehlen.
