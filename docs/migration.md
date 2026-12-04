# Umstieg AppDaemon → Integration (Phase 1)

Ein Parallelbetrieb ist nicht möglich: Beide würden dieselben
`sensor.brain_*` und `input_boolean.freigabe_*` schreiben. Der Umstieg ist
ein harter Schnitt, der Rückweg dauert wenige Minuten.

## Warum die Reihenfolge zählt

Die AppDaemon-Sensoren (`set_state`) stehen nicht in der Entity-Registry.
Ihr Zustand liegt aber in der State-Machine, bis Home Assistant neu startet.
Solange er dort liegt, ist die entity_id belegt – Home Assistant würde der
neuen Entity `_2` anhängen, und zwar dauerhaft (Registry).

Die Integration prüft das selbst: Ist eine Ziel-ID durch einen fremden
Zustand belegt, legt sie die Entity **nicht** an und meldet eine Reparatur
(„AppDaemon läuft noch?“). So kann kein `_2` entstehen.

## Ablauf

1. In `apps.yaml` die App `pv_allocator` deaktivieren (auskommentieren).
2. Home Assistant neu starten. Danach sind die `sensor.brain_*` weg.
3. Integration einrichten, Lasten als Subentries anlegen.
4. Prüfen: alle `sensor.brain_*` ohne Suffix vorhanden, Reparaturen leer.
5. Schalter „Brain aktiv“ einschalten – erst jetzt schreibt die
   Integration Freigaben.

## Rückweg

1. Integration deaktivieren (Einstellungen → Geräte & Dienste).
2. App in `apps.yaml` wieder aktivieren.
3. Home Assistant neu starten.

## Erfahrung vom 04.12.2026

Wird die App abgeschaltet, ohne danach Home Assistant neu zu starten,
stehen die alten `sensor.brain_*` weiter in der State-Machine. Die
Integration legt sie dann nicht an (Reparatur „ID belegt“). Schritt 2 ist
also wirklich nötig, nicht nur ein AppDaemon-Neustart.

---

# Phase 2: Entfeuchter und Prioritäten (0.3.0)

Ab 0.3.0 gilt für **alle** Lasten:

- Die **Priorität** ist eine Entity je Last
  (`number.brain_<kennung>_prioritaet`). Die Integration hält die
  Rangliste 1..N selbst – wie bisher die AppDaemon-App
  `priority_normalizer`. Beim ersten Start übernimmt jede Last den Wert
  ihres alten Helfers.

Für den **Entfeuchter**:

- Eigene Entities statt Helfer: `select.brain_luftentfeuchter_modus`,
  `number.brain_luftentfeuchter_einschalten_ab`, `…_abwerfen_ab`,
  `…_minsoc`. Startwerte aus den alten Helfern.
- Die Integration schaltet `switch.gosund_s13` selbst
  (Mindestlaufzeit/-pause, Hand-Erkennung → Manuell, Reset 00:06). Das
  ersetzt `automation.luftentfeuchter01_steuerung_brain_hands`.
- `input_boolean.freigabe_luftentfeuchter01` wird nicht mehr geschrieben.

## Ablauf

1. Update über HACS installieren, Home Assistant neu starten.
   Übergang: Solange beim Entfeuchter kein Schalter eingetragen ist,
   schreibt die Integration wie bisher die Freigabe und die alte
   Automation schaltet weiter. Die Reparatur „Eingänge fehlen“ nennt
   `luftentfeuchter: schalter`.
2. Prüfen: Prioritäts-Entities zeigen die alten Plätze, die Entfeuchter-
   Entities die alten Helferwerte.
3. In `apps.yaml` die App `priority_normalizer` deaktivieren. Sonst
   sortiert sie weiter die alten Helfer – schadet nicht, ist aber
   verwirrend.
4. `automation.luftentfeuchter01_steuerung_brain_hands` **deaktivieren**
   (nicht löschen). Reihenfolge wichtig: Die alte Automation hielte jedes
   Schalten der Integration für einen Handeingriff und stellte den Modus
   auf Manuell.
5. Last „Luftentfeuchter“ bearbeiten: Schalter `switch.gosund_s13`
   eintragen, Mindestlaufzeit/-pause 5 min, Reset 00:06.
6. Dashboard: Helfer durch die neuen Entities ersetzen.
7. Nach ein paar Tagen ohne Auffälligkeiten: alte Helfer und Automation
   löschen.

## Rückweg

Nicht mehr möglich: Die alten Entfeuchter- und Prioritäts-Helfer sowie die
Entfeuchter-Automation wurden am 04.12.2026 gelöscht (ohne Backup, bewusst).


---

# Phase 2: Pool und Klimas (0.4.0)

Pool-Pumpe, Pool-Wärmepumpe und die vier Klimas schalten selbst. Ersetzt:

| Bisher | Jetzt |
|---|---|
| `automation.pool_pumpen_steuerung` | Aktor `pool_pumpe` |
| `automation.pool_warmepumpe_steuerung` | Aktor `waermepumpe` |
| `automation.poolpumpe_zustand_merken_fuer_wp_interlock` + `input_boolean.poolpumpe_lief_zuletzt_bekannt` | merkt sich der WP-Aktor |
| `automation.klimaanlagen_ausfuhrung_freigabe_vorwahl_hand` | Aktor `klima` |
| `sensor.poolpumpe_quota_soll`, `binary_sensor.poolpumpe_quota_fallback`, `sensor.poolpumpe_laufzeit_heute` | `sensor.brain_poolpumpe_quota_soll`, `binary_sensor.brain_poolpumpe_quota_fallback`, `sensor.brain_poolpumpe_laufzeit_heute` |
| `input_boolean.pool_hand_schalter` / `_2` | `switch.brain_poolheizung_boost_abend` / `_boost_morgen` |
| `input_select.klimaanlagen_vorwahl` | `select.brain_klima_betriebsart` |
| Modus-Dropdowns, Schwellen-, MinSOC-Helfer | `select.brain_<kennung>_modus`, `number.brain_<kennung>_…` |

Entscheidungen 04.12.2026: Klima-Schwellen je Raum eigene Werte (Start:
gemeinsamer Helferstand); eine gemeinsame Betriebsart, Schlafzimmer per
„nur kühlen“; Quota in der Integration; Modus **Aus schaltet ab** – auch
bei den Klimas (vorher unangetastet).

Startwerte kommen beim ersten Start aus den alten Helfern (Modus,
Schwellen, MinSOC, Betriebsart, Laufzeit heute).

Seit 0.4.2 sind Startzeit-Sperre und Mindest-Tagesmax feste Werte im Flow
(Klima: 08:00 / 23 °C). Alte Subentries mit Helfer-Verweis werden weiter
gelesen, bis die Last neu gespeichert wird.

## Ablauf

1. Update installieren, HA neu starten. Übergang: Solange bei einer Last
   kein Gerät eingetragen ist, schreibt die Integration deren Freigabe und
   die alte Automation schaltet weiter. Die Reparatur nennt
   `poolpumpe: schalter`, `klima_…: klima` usw.
2. Prüfen: Modus, Schwellen, Betriebsart, Laufzeit zeigen die alten Werte.
3. Die vier Automationen oben **deaktivieren** (nicht löschen) – vor
   Schritt 4, sonst hielten sie das Schalten der Integration für Handeingriffe.
4. Je Last bearbeiten und das Gerät eintragen:
   - Poolpumpe: `switch.pump`, Zwangslauf `switch.poolheater_switch`,
     Temperatur `sensor.gw1100a_temperature_1`, 7800 L, 3500 L/h,
     10/5 min, Abschaltung 22:00.
   - Poolheizung: `switch.poolheater_switch`, Pumpe `switch.pump`, Turbo
     `661451388cce4eebf88a` / dp 2 / `turbo`, 30/10 min, Boost 19:00/08:00.
   - Klimas: `climate.klimaanlage` (WZ), `climate.ankleide`,
     `climate.badezimmer`, `climate.in2135363` (SZ, nur kühlen), 10/5 min.
5. Dashboard auf die neuen Entities umstellen.
6. Alte Helfer, Template-/History-Helfer und Automationen löschen –
   erledigt am 04.12.2026 (ohne Backup, bewusst). Das Template „PV Reserve
   Total Netto“ liest seitdem `select.brain_poolheizung_modus`.
