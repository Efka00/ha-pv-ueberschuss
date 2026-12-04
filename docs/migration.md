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
