# PV-Überschuss

Custom Integration für Home Assistant: verteilt den PV-Überschuss auf mehrere
Lasten (Wallbox, Klimas, Pool, Entfeuchter, …) nach Priorität. Ersetzt die
AppDaemon-App `pv_allocator.py` (v2.0).

> **Stand 0.2.0:** Allokator aus `pv_allocator.py` v2.0 portiert. Ein
> Vergleichstest (`tests/test_vergleich_altsystem.py`, braucht das
> Altsystem lokal) belegt identische Entscheidungen im Normalbetrieb.
> Umstieg nur nach [docs/migration.md](docs/migration.md) – nicht parallel
> zur AppDaemon-App.

## Aufbau

- **Hauptgerät „PV-Brain“** (Config Entry): Quellen (Überschuss, SOC, Bezug,
  Einspeisung, …) und die globalen Regler.
- **Je Last ein Subentry** mit eigenem Gerät. Neue Last = in der Integration
  „Last hinzufügen“, kein Code. Welche Felder eine Last hat, bestimmt ihr
  **Lasttyp** (`lasttypen.py`).
- **Aktor je Last**: Phase 1 schreibt nur das Freigabe-Boolean
  (`input_boolean.freigabe_*`), Schalten und Geräteschutz machen noch die
  HA-Automationen. Später schaltet die Integration selbst – dann wird pro
  Last nur der Aktor getauscht.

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
  Texte in `strings.json` und `translations/`. Ein Test schlägt fehl, wenn
  Texte fehlen.
