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

1. Automation wieder aktivieren, `priority_normalizer` wieder aktivieren.
2. In HACS Version 0.2.1 wählen, HA neu starten.
3. Wurde der Entfeuchter schon mit Schalter gespeichert (Schritt 5), fehlen
   im Subentry die alten Helfer-IDs: Last „Luftentfeuchter“ löschen und mit
   den Helfern aus Phase 1 neu anlegen.
4. Den Modus im `input_select.automatik_luftentfeuchter01` prüfen – die
   Integration hat ihn seit dem Umstieg nicht mehr gepflegt.
