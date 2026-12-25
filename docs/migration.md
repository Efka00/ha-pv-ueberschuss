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


---

# Phase 2: Wallbox (0.5.0)

Die Integration ist einziger Besitzer der go-e (entschieden 05.12.2026).

| Bisher | Jetzt |
|---|---|
| `automation.ev1_charging` | Aktor `wallbox`, Zustandsautomat `wallbox.py` |
| `automation.ev1_pv_laden_1_phasig_dynamisch` | Ampere im 20-s-Takt (für die aktuelle Phase) |
| `automation.ev_phasenumschaltung_1_3_timer` | Phasenwechsel nach Hysterese (120 s) |
| `input_select.ev1_lademerker` | `sensor.brain_wallbox_lademerker` (gleiche Werte) |
| `input_boolean.pv_vorhanden_ev1`, `input_boolean.freigabe_ev1` | hält der Aktor |
| `input_number.ev1_poweron` / `_poweroff` | `number.brain_wallbox_einschalten_ab` / `_abwerfen_ab` |
| `input_number.ev1_minsoc_byd_mit_speicher` | `number.brain_wallbox_minsoc_speicher` |

**Bleiben Helfer** (schreiben Regime-Automation `ev1_soc_einstellen` und
AppDaemon `ev_minsoc_planer`): `input_select.ev1_ladeeinstellung`,
`input_number.ev1_minsoc_ev`, `input_number.ev1_maxsoc_ev`,
`input_number.ev1_minsoc_byd`, `input_boolean.ev1_spatschichtmodus`,
`input_boolean.ev1_vollladen`. Ebenso außen: SOC-Schätzung
(`sensor.ev1_soc_effektiv`), Ladekosten.

## Ablauf

1. Update installieren, HA neu starten. Übergang: Ohne eingetragene go-e
   schreibt die Integration `input_boolean.freigabe_ev1`, die alten
   Automationen laden weiter. Reparatur nennt `wallbox: frc`.
2. Prüfen: Schwellen und MinSOC-Speicher zeigen die Helferwerte.
3. Die drei Automationen oben **deaktivieren**.
4. Last „Wallbox“ bearbeiten: go-e-Entities (`select.go_echarger_208116_frc`,
   `_psm`, `number.…_amp`, `switch.…_acs`, `sensor.…_car`), SOC
   `sensor.ev1_soc_effektiv`, MinSOC/MaxSOC-Helfer, Vollladen,
   Spätschichtmodus, Restenergie `sensor.verbleibende_energie`,
   Hausakku-Sperre `number.plenticore_battery_min_home_consumption`
   (15000 / 50 W), Hysterese 120 s. Der Lademerker übernimmt beim ersten
   Start den Stand von `input_select.ev1_lademerker`.
5. `automation.ev_ladekosten` auf `sensor.brain_wallbox_lademerker`
   umstellen, Dashboard nachziehen.
6. Später: alte Helfer und Automationen löschen.


---

# Wallbox: einheitlicher Modus und Vollladen (0.7.0)

Entschieden 05.12.2026: Die Wallbox bekommt den Modus wie alle Lasten
(`select.brain_wallbox_modus`: Automatik, Manuell, Aus, Deaktiviert) statt
`input_select.ev1_ladeeinstellung` (Off/PV/Min+PV/Manuell). Die alte
Ladeeinstellung war eine Krücke für die Automationen; was gerade passiert,
zeigt `sensor.brain_wallbox_lademerker`.

**Vollladen** ist jetzt ein Vorrang in der Integration (nur in Automatik):
lädt voll, ohne MinSOC/MaxSOC umzuschreiben; es endet und schaltet sich aus, wenn das Auto voll ist (100 % oder „Complete“ nach dem Laden) oder ausgesteckt wird.

| Modus | Wallbox |
|---|---|
| Automatik | PV-Laden und Netz-Pflichtladen (früher „PV“) |
| Manuell | Integration fasst die go-e nicht an, Reset 00:06 |
| Aus | nicht laden, auch kein Pflichtladen |
| Deaktiviert | komplett raus |

Startwert: PV, Min+PV, Manuell → Automatik („Manuell“ setzte nur das
Regime fürs Vollladen), Off → Aus.

## Ablauf

1. Update installieren, HA neu starten, F5.
2. `automation.ev1_soc_einstellen` anpassen: keine Schritte mehr auf
   `input_select.ev1_ladeeinstellung`, Zweige „Vollladen – Start“ und
   „Ausgesteckt nach Vollladen“ entfernen, die Bedingung „Vollladen aus“ in
   den übrigen Zweigen entfernen (normale Werte werden immer geschrieben).
   Octopus-Nacht bleibt.
3. Dashboard: Ladeeinstellung durch `select.brain_wallbox_modus` ersetzen.
4. Später: `input_select.ev1_ladeeinstellung` löschen.

# Wallbox: Ladeplan in der Integration (0.8.0)

Entschieden 05.12.2026: Die Ladeplanung des Autos zieht in die Wallbox.
Ersetzt werden die AppDaemon-App `ev_minsoc_planer` (1.7) und
`automation.ev1_soc_einstellen`. Was die App entschied, bleibt gleich
(Schicht-Rangfolge U > SRB > S > F > Frei, PV-Kopplung bis 13 Uhr,
SRB-Wochenende, Wintermodus, Spätschicht und Hausakku-Gate nur an sonnigen
Spät-Fahrtagen). Anders ist, WIE es wirkt:

* **Keine Helfer mehr, die hin- und hergeschrieben werden.** Tageswerte
  (MinSOC/MaxSOC des Autos, MinSOC Hausakku) sind Regler der Wallbox und
  werden nie verändert. Nachtziel, Octopus-Nacht, sonniges Gate und
  Vollladen wirken als **Vorrang** darüber.
* **Tagesgrundlage:** Schicht und PV vor/nach 13 Uhr werden je Tag
  gemerkt. Für morgen laufend nachgeführt, ab 00:00 für heute
  festgehalten – kein Mitternachts-Rollover der morgen-Sensoren. Um 10:00
  wird die Nachmittags-PV gegen die Prognose für heute nachgezogen.
* **Prozentwerte live:** Wer einen Planwert verstellt, sieht das Nachtziel
  sofort neu – kein Warten auf den nächsten Planlauf.

| Früher (Helfer) | Jetzt (Wallbox) | Startwert |
|---|---|---|
| `input_number.ev1_minsoc_ev` | `number.brain_wallbox_minsoc_ev` (Tag) | 20 % fest¹ |
| `input_number.ev1_maxsoc_ev` | `number.brain_wallbox_maxsoc_ev` | 90 % fest¹ |
| `input_number.ev1_minsoc_byd` | `number.brain_wallbox_minsoc` | aus dem Helfer |
| – (Planer schrieb 25) | `number.brain_wallbox_minsoc_sonnig` | 25 % |
| `input_boolean.ev1_vollladen` | `switch.brain_wallbox_vollladen` | aus dem Helfer |
| `input_boolean.octopus_ev_laden` | `switch.brain_wallbox_nacht_voll` | aus dem Helfer |
| `input_boolean.ev1_speicher_support_aktiv` | `switch.brain_wallbox_speicher_support` | aus dem Helfer |
| `input_boolean.ev1_minsoc_byd_dynamik_aktiv` | `switch.brain_wallbox_gate_dynamik` | aus dem Helfer |
| `input_boolean.ev1_wintermodus_aktiv` | `switch.brain_wallbox_wintermodus` | aus dem Helfer |
| `input_number.ev1_minsoc_winter` | `number.brain_wallbox_winter_boden` | aus dem Helfer |
| CONFIG-Block der App | `number.brain_wallbox_plan_*`, `pv_*` (Konfiguration) | Werte 1.7 |
| `input_number.ev1_minsoc_geplant` | `sensor.brain_wallbox_nachtziel` | – |
| `input_text.ev1_schicht_heute/_morgen` | `sensor.brain_wallbox_schicht_heute/_morgen` | – |
| `input_boolean.ev1_spatschichtmodus` | `binary_sensor.brain_wallbox_spaetschicht` | – |
| `binary_sensor.ev1_wintermonat` | in der Integration (Sep–März) | – |
| – | `sensor.brain_wallbox_minsoc_wirksam` (Gate gerade) | – |
| – | `sensor.brain_wallbox_minsoc_ev_wirksam` (Netz-Boden gerade) | – |

¹ Nicht aus dem Helfer: Die Automation schrieb nachts den Plan hinein –
wer nachts umsteigt, bekäme sonst z. B. 70 % als Tages-Boden.

**Gefahrlos einspielbar:** Die Integration liest die alten Helfer nicht
mehr (nur einmal als Startwert). App und Automation schreiben ins Leere,
bis sie abgeschaltet sind – sie stören die Wallbox nicht mehr.

## Ablauf

1. Update installieren, HA neu starten, F5.
2. Zahnrad → Last bearbeiten → Wallbox → Abschnitt **Ladeplan**:
   Schichtkalender `calendar.schichtplan` eintragen (Nachtfenster 00–05,
   PV bis 13 Uhr, Abgleich 10:00 sind vorbelegt). Ohne Kalender gibt es
   kein Nachtziel, nur die Tageswerte.
3. Anlage einstellen: PV-Prognose prüfen (vorbelegt mit den Solcast- und
   Forecast.Solar-Sensoren, die die App las).
4. Nach der ersten Nacht vergleichen: `sensor.brain_wallbox_nachtziel` vs.
   `input_number.ev1_minsoc_geplant`.
5. AppDaemon-App `ev_minsoc_planer` in apps.yaml deaktivieren,
   `automation.ev1_soc_einstellen` deaktivieren.
6. ⚠️ `sensor.ev1_ladebedarf` (Template) liest `input_number.ev1_minsoc_ev`
   und `input_boolean.ev1_vollladen` – umstellen auf
   `sensor.brain_wallbox_minsoc_ev_wirksam` (enthält Vollladen).
7. Dashboard „Photovoltaik“ auf die neuen Entities umstellen.
8. Später: die abgelösten Helfer, `binary_sensor.ev1_wintermonat`,
   die Automation und die App löschen.

# Wallbox: Akku-Schutz und Hand-Erkennung (0.9.0)

Anlass 05.12.2026, 10:48: Das Auto wurde per go-e-App geladen (6,7 kW), die
Integration stand auf Automatik. Kein Zweig passte, die Kostal-Sperre blieb
auf 50 W – der Hausakku lief von 51 auf 10 % leer.

* **Akku-Schutz als Regel** (entschieden 05.12.2026): Lädt das Auto, ist der
  Hausakku gesperrt – außer beim PV-Laden in Automatik (kleine Leistung,
  ein kurzer Akku-Anteil bei einer Wolke ist gewollt) und in der
  Spätschicht (PVmitSpeicher). Gilt in Automatik, Manuell und Aus, auch bei
  „Brain aktiv“ aus. Nur „Deaktiviert“ fasst die Sperre nicht an.
* **Hand-Erkennung:** Startet jemand das Laden per App oder Karte (frc
  ändert sich, ohne dass die Integration es befohlen hat, Auto steckt),
  geht der Modus auf Manuell. Zurück auf Automatik zur Reset-Zeit (00:06)
  oder von Hand.

Keine Migration nötig.

# Wallbox: SOC-Schätzung bei Auto offline (0.9.0)

Ersetzt `sensor.ev1_soc_effektiv` (Template), `binary_sensor.ev1_soc_geschaetzt`,
`sensor.ev1_ladebedarf` und `automation.ev1_soc_puffer_schreiben_fallback_bei_auto_offline`.
Rechnung unverändert: letzter echter SOC + seither am Lebensdauerzähler (eto)
geladene kWh / kWh je %. Leerer Puffer, Zählerreset oder fehlender Zähler
ergeben keinen Wert – die Wallbox lädt dann nicht bzw. stoppt.

| Früher | Jetzt (Wallbox) | Startwert |
|---|---|---|
| `sensor.ev1_soc_effektiv` | `sensor.brain_wallbox_soc_effektiv` | – |
| `binary_sensor.ev1_soc_geschaetzt` | `binary_sensor.brain_wallbox_soc_geschaetzt` | – |
| `sensor.ev1_ladebedarf` | `sensor.brain_wallbox_ladebedarf` | – |
| `input_number.ev1_kwh_pro_prozent` | `number.brain_wallbox_kwh_pro_prozent` | aus dem Helfer |
| `input_number.ev1_soc_schaetzfehler` | `sensor.brain_wallbox_soc_schaetzfehler` | aus dem Helfer |
| `input_number.ev1_soc_puffer` / `ev1_zaehlerstand_puffer` | im Speicher der Integration | aus den Helfern |

**Gefahrlos einspielbar:** Ohne eingetragenen Ladezähler nimmt die Wallbox
den Ladestand wie bisher direkt (heute das Template, das selbst schätzt).

## Ablauf

1. Update installieren, HA neu starten, F5.
2. Zahnrad → Last bearbeiten → Wallbox → Gerät: „Ladestand des Autos“ auf
   den rohen SOC (`sensor.ev3_ev_battery_level`), „Ladezähler“ auf
   `sensor.go_echarger_208116_eto`.
3. Prüfen: `sensor.brain_wallbox_soc_effektiv` = `sensor.ev1_soc_effektiv`.
4. Dashboard auf die neuen Entities umstellen.
5. Puffer-Automation deaktivieren; später Template, Ladebedarf-Template und
   die vier Helfer löschen.

# Netzbezug aus dem Überschuss herausgerechnet (0.9.2)

Anlass Nacht 05./06.12.2026: Die Speicher-Nachladung lud den Hausakku mit
3 kW aus dem Netz. `sensor.pv_reserve_total` = (Einspeisung + Batterieladung)
· 0,9 zeigte dadurch 2700 W „Überschuss“ bei −9 W PV und 3567 W Netzbezug.
Sobald der Hausakku über MinSOC lag, startete die Wallbox ab 03:59 viermal
PV-Laden (je ~10 min bis zum Abwurf). Gab es schon mit den alten
Automationen (Nacht 04./05.12.).

Jetzt (Idee Martin): Was aus dem Netz kommt, ist kein Überschuss. Für die
Einschalt-Entscheidung gilt Überschuss − 0,9 × Bezug (nie unter 0), mit dem
Bezug ohne die gewollte Akku-Entladung der Spätschicht. Das EV-Budget zog
den Bezug schon vorher ab und bleibt unverändert. Im Normalbetrieb ändert
sich nichts, weil Überschuss und Bezug nicht zugleich anliegen.

Keine Migration und keine neue Quelle: genutzt wird der eingetragene Bezug.

# Tagesbilanz: wird der Hausakku heute noch voll? (0.10.0)

Idee aus Akkudoktor-EOS (Vergleich vom 10.12.2026): Statt fester MinSOC-
Schwellen die eigentliche Frage beantworten – reicht die PV, die heute noch
kommt, für Grundverbrauch und vollen Akku? Erste Stufe: **nur Anzeige**,
noch keine Wirkung auf die Zuteilung.

Spielraum heute = PV-Rest (kalibriert) − Verbrauch bis PV-Ende (gelernt)
− was dem Akku bis voll fehlt.

* **Verbrauchsprofil:** kWh je Stunde, Werktag und Wochenende getrennt,
  gelernt aus dem Grundverbrauch (`sensor.hausleistung_basis`, ohne die
  Lasten des Brains). Startwert aus den Recorder-Statistiken der letzten
  21 Tage.
* **Kalibrierung:** Tagesertrag (`sensor.sw_sum_of_all_pv_inputs`) geteilt
  durch die Prognose, wie sie zwischen 05 und 07 Uhr stand (nicht die
  nachgezogene), Median der letzten 14 Tage, begrenzt auf 0,3 bis 3,0.
  Startwert aus dem Verlauf.
* **Neue Sensoren am PV-Brain:** Spielraum heute, PV-Rest heute, Verbrauch
  bis PV-Ende, Hausakku fehlt bis voll, Hausakku voll um, dazu als
  Diagnose PV-Vertrauen, Verbrauch gelernt, PV-Kalibriertage.
* **Neu unter „Anlage einstellen“:** Grundverbrauch, PV-Erzeugung jetzt
  (beide vorbelegt), Hausakku nutzbar (12,8 kWh).

Keine Migration. Nächster Schritt nach ein paar Tagen Beobachtung:
dynamischer MinSOC je Last auf Basis des Spielraums.

# Lernende PV-Korrektur (0.11.0)

Anlass: Die Tagesbilanz 0.10.0 kalibrierte mit einem Tagesfaktor gegen die
Prognose vom Morgen (0,37 im Dezember: Solcast lag morgens beim 3- bis
6-Fachen des Ist). Solcast zieht die Tagesprognose aber im Lauf des Tages
kräftig nach (05.12.: 10,9 → 5,6 kWh, Ist 2,7). Auf den nachgezogenen Wert
angewandt, wertete der Morgenfaktor nachmittags doppelt ab.

Jetzt nach dem Vorbild von Akkudoktor-EOS (lernende PV-Prognose, nur die
Lernschicht, eigene Umsetzung – die Physik-Prognose aus Wettermodellen
bleibt bei Solcast und Forecast.Solar):

* **Archiv der ausgegebenen Prognosen:** Jede volle Stunde wird für jede
  kommende Stunde (heute, morgen) gemerkt, was die Prognose gerade sagt,
  samt Vorlaufzeit. Gelernt wird nur dagegen.
* **Faktor je Vorlaufzeit** (0, 1, 2–3, 4–7, 8–15, 16+ h): Summe Ist /
  Summe Prognose der letzten 21 Tage.
* **Nowcast:** Was die letzten zwei Stunden im Verhältnis zur Prognose
  geliefert haben, korrigiert die laufende und die nächste Stunde.
* **Schattenbetrieb:** Der Nowcast wird erst benutzt, wenn er an mindestens
  3 abgeschlossenen Tagen nachweislich besser war (Fehler 2 % kleiner, an
  60 % der Tage besser). Dafür werden die korrigierten Werte bei jeder
  Ausgabe eingefroren.
* **Startwerte:** Archiv aus dem Verlauf von Solcast und Forecast.Solar und
  der Stundenstatistik des PV-Ist der letzten 21 Tage.
* **Sensoren:** PV-Prognose morgen (korrigiert), PV-Korrektur nächste Stunde,
  PV-Korrekturverfahren, PV-Prognosefehler je Stunde, PV-Lerntage.

Keine Migration; die Reste des Tagesfaktors aus 0.10.0 werden beim Start
entfernt. Der Ladeplan nutzt weiterhin die rohe Prognose.

## Nachtrag 0.11.1: Startwerte aus den Stunden-Sensoren

Solcast schließt seine Stundenwerte (`detailedHourly`) vom Recorder aus –
nach 0.11.0 blieb das Archiv deshalb leer, das Verfahren stand auf „roh“.
Jetzt werden die Ausgaben der Vergangenheit aus den Stunden-Sensoren
rekonstruiert, die mit Verlauf gespeichert sind (Solcast „Prognose aktuelle/
nächste Stunde“, Forecast.Solar „diese/nächste Stunde“; gefunden über die
Registry am selben Gerät wie die Tagessensoren):

* Vorlauf 0 und 1 Stunde exakt aus diesen Sensoren.
* Längerer Vorlauf: Tagessumme zur Ausgabezeit, verteilt mit der Tagesform
  aus den Stundenprognosen desselben Tags (nicht aus dem Ist).

Der Nachbau läuft nach dem Update einmal neu.

**Befund dabei:** Die Tagessumme von Solcast ist bei dir die 90-%-Schätzung
(`estimate90`, optimistisch), die Stundenwerte sind die mittlere Schätzung
(`estimate`). Die alte Fallstrick-Erklärung „Stundenwerte decken nur ein
Array ab“ trifft daher vermutlich nicht zu. Die Korrektur lernt das heraus.

## Nachtrag 0.12.0: Einstecken-Erinnerung, kein Fehlalarm beim Start

Anlass: In der Nacht 11./12.12.2026 stand der Plan auf 70 %, das Auto hatte
35 % – es war aber nicht eingesteckt, also wurde nicht geladen.

* **Neu: `binary_sensor.brain_wallbox_einstecken` („Einstecken nötig“).**
  An, wenn das Auto nicht an der go-e steckt und die nächste Nacht laden
  würde: SOC unter dem Ziel des nächsten Nachtfensters (Tages-MinSOC,
  Nachtziel, Octopus-Nacht, Vollladen – dieselben Vorränge wie beim
  Laden). Aus bei Modus Aus/Deaktiviert oder „Brain aktiv“ aus. Unbekannt,
  wenn Steck-Zustand oder SOC fehlen.
  Die Handy-Nachricht schickt eine eigene Automation (die Integration
  verschickt nichts): Bewegung im Flur, Martin zuhause, Sensor an,
  abends höchstens einmal.
* **„Eingänge fehlen“ erst nach der Anlaufzeit.** Beim HA-Start sind die
  Quellen noch nicht alle da; die Reparatur kam deshalb bei jedem Neustart.
  Gemeldet wird jetzt erst, wenn HA fertig gestartet ist und danach die
  Karenz (60 s) vergangen ist. Entschieden wird weiter sofort in die
  sichere Richtung; der Diagnose-Sensor zeigt den echten Stand.
* **„Kalender nicht lesbar“ erst nach dem letzten Nachlese-Versuch** (5 ×
  60 s) als Warnung, und nur einmal je Störung.

Keine Migration nötig.

## Nachtrag 0.13.0: Lernen, dynamischer MinSOC, Netz-Limit, Ablaufzeiten

**Lernende Einschaltschwelle** (Pool, Pool-WP, Klimas, Entfeuchter; nicht die
Wallbox)
* Der Regler `number.brain_<last>_einschalten_ab` entfällt und wird aus der
  Registry entfernt. Neu je Last: `sensor.brain_<last>_leistung_gelernt` und
  `sensor.brain_<last>_einschalten_ab` (gelernt + 10 %; bis genug gelernt
  ist: eingetragene Leistung + 10 %). **Dashboards anpassen.**
* Gelernt wird nur in Automatik, nach der Anlaufzeit (Klima 10 min, Pool-WP
  2 min, sonst 1 min), oberhalb eines Drittels der Leistung (kein Leerlauf),
  bei geteiltem Sensor nur, wenn die Last allein läuft. Klimas je
  Betriebsart. Wert: 80-%-Quantil der letzten ~6 h Betrieb, ab 30 min.
* Die gelernte Leistung reserviert die Zuteilung auch beim Einschalten.

**Dynamischer MinSOC**
* Neu: `switch.brain_minsoc_dynamisch` (Standard an),
  `binary_sensor.brain_minsoc_dynamisch_frei`, `sensor.brain_minsoc_budget`,
  `sensor.brain_minsoc_reserve`.
* Unter dem MinSOC darf eine Last laufen, wenn der Spielraum der
  Tagesbilanz über der Reserve liegt (gelernter Prognosefehler × Stunden bis
  PV-Ende, mindestens 1 kWh); gesperrt wird erst unter der halben Reserve.
  Gilt auch fürs PV-Laden der Wallbox; das Budget sinkt mit dem, was die
  Lasten nehmen.

**Netz-Limit**
* Neu unter „Anlage einstellen“: „Netzbezug am Zähler“ (Standard
  `sensor.ksem_active_power_from_grid`) und „Netz-Limit“ (Standard 22000 W,
  3×35 A mit Puffer). Gilt ohne Neu-Einstellen mit diesen Standardwerten.
* Nur die Wallbox wird gedrosselt, im 20-s-Takt, auch beim Netz-Pflichtladen;
  nie unter 6 A. Gemessen wird die Summe, nicht je Phase.

**Ablaufzeiten**
* Octopus-Nacht gilt für eine Nacht (aus nach dem Nachtfenster, 05:00).
* Vollladen endet spätestens nach 24 h.
* Kalender länger als 24 h nicht lesbar: Nachtziel mindestens „SRB max“,
  kein Speicher-Support, kein abgesenktes Gate, Reparatur-Meldung.

## Nachtrag 0.14.0: Hausakku als eigenes Gerät

Ersetzt `automation.speicher_netzladung_00_05_uhr`,
`automation.speicher_watchdog_batteriemodus` und die Template-Helfer
Ziel-SOC, Ziel oben/unten, Ladestart, Startzeit erreicht, Lade-Status,
Morgenpuffer, PV-Start, Ziel-Rechnung, Nachladebedarf, Ladewörter,
VF-Vorschlag; dazu `automation.prognose_treffer_erfassen_23_55`
(Vertrauensfaktor – das macht jetzt die lernende PV-Korrektur).

**Einrichten:** Zahnrad → „Hausakku“. Standardwerte = Werte der alten
Automation (Hub `kostal_wr`, Slave 71, Register 1034, Batteriemodus „2“,
00:05–05:00, fertig 04:30, Entladesperre 15000/50 W). Die Regler (Max-SOC,
Ladeleistung, Hysterese, Sicherheitsfaktor, Netzladung an/aus) übernehmen
beim ersten Start die Werte der Helfer.

**Ansteuerung unverändert:** `modbus.write_register`, Float32 CDAB, negativ =
laden (−2500 W → [16384, 50460]), alle 60 s neu, Stopp einmal [0, 0], nur
bei externem Batteriemodus.

**Ziel neu:** Stunde für Stunde ab dem Ladeende bis Mitternacht mit dem
gelernten Verbrauch (× Sicherheitsfaktor) und der gelernt korrigierten PV:
der kleinste Akkustand, mit dem der Akku nie unter den Min-SOC des
Wechselrichters fällt, begrenzt auf Max-SOC. Ohne gelerntes Profil: Max-SOC.

**Winter-Vollladung:** Sep–März alle 14 Tage eine Nacht auf 100 % (Regler
„Vollladung alle“, Schalter „Winter-Vollladung“). Zähler neu bei 100 %.

**Entladesperre:** gehört jetzt dem Hausakku; die Wallbox entscheidet,
der Hausakku schreibt. Ohne Hausakku-Gerät nutzt die Wallbox ihre alten
Felder weiter.

**Doppelbetrieb ausgeschlossen:** Solange die alte Netzladungs-Automation an
ist, lädt die Integration nicht (Lade-Status „Alte Automation aktiv“).

**Umstieg:**
1. Update, Neustart, Zahnrad → „Hausakku“ → Speichern.
2. Alte Netzladung, Watchdog und Prognose-Treffer-Automation deaktivieren
   (nicht löschen). Die 05:10-Meldung auf die neuen Sensoren umstellen
   (`sensor.brain_hausakku_nacht_kwh`, `_nacht_start_soc`, `_nacht_ziel_soc`).
3. Nach der ersten Nacht prüfen; Helfer und Automationen erst dann löschen.

## Nachtrag 0.15.0: Ladestart tagsüber, keine Helfer mehr

**Ladestart:** War bisher leer („unbekannt“), solange der Akku über der
unteren Bandgrenze lag – also fast den ganzen Tag. Jetzt sagt die
Integration den SOC zum Fensterbeginn (00:05) voraus: gelernter Verbrauch
und PV Stunde für Stunde, nie unter den Min-SOC, nie über 100 %. Neuer
Sensor `sensor.brain_hausakku_soc_prognose` („SOC zum Fensterbeginn“).
Daraus die Startzeit. Läuft oder lief das Laden in diesem Fenster, steht
dort die echte Startzeit (sie wanderte vorher mit dem steigenden SOC).
Leer = kein Laden nötig; der Lade-Status sagt dann „Kein Laden nötig
(Prognose … % ≥ … %)“. Nur Anzeige: Ob geladen wird, entscheidet im
Fenster weiter der echte SOC.

**PV-Ist aller Anlagen:** Bisher zählte als Ist nur das Dach
(`sensor.sw_sum_of_all_pv_inputs`), die Prognose enthielt aber Carport und
Spielhaus. Der gelernte Faktor (0,44) konnte so nie stimmen. Neues Feld
„PV-Erzeugung Nebenanlagen“ (Standard `sensor.au_cp_solarmodul_power`,
`sensor.au_gt_steckdose_power`), wird zum Dach addiert; jede Anlage nie
negativ. Fehlt eine Anlage, lernt die Stunde nicht. Neuer Sensor
`sensor.brain_pv_leistung`.

**PV-Lernstand neu:** Beim ersten Start von 0.15.0 wird das Lernarchiv
einmal verworfen und ab dem 15.12.2026 (Umbau von Messung und Solcast)
neu aus dem Recorder gefüllt. Bis 3 Tage beisammen sind, gilt die rohe
Prognose („roh“), danach lernt der Faktor neu. Das Verbrauchsprofil
bleibt.

**Hausverbrauch:** rechnet die Integration selbst: PV aller Anlagen +
Netzbezug − Einspeisung + Akku-Leistung (`sensor.brain_hausverbrauch`).
`sensor.haus_eigenbedarf` kannte nur das Dach und ist nur noch Rückfall.

**Grundverbrauch:** Hausverbrauch minus IMMER alle Lasten
mit Leistungssensor ab – Auto, Pool-WP, Klimas, Pool-Pumpe, Entfeuchter –,
auch wenn sie von Hand laufen. Die großen Lasten würden das Profil sonst
verzerren. Neu gegenüber dem Helfer: Pool-Pumpe und Entfeuchter fallen
ebenfalls heraus. Neuer Sensor `sensor.brain_grundverbrauch` (W). Das
Verbrauchsprofil lernt ab dem Update daraus und gleicht sich über die
nächsten Wochen an.

**Überschuss und Bezug:** Neue Quelle „Akku-Leistung“ (Standard
`sensor.plenticore_battery_power`, negativ = laden). Daraus wie bisher in
den Helfern:
* Überschuss = (Einspeisung + Akku-Ladung) × 0,9 – war `sensor.pv_reserve_total`
* Bezug = Netzbezug am Zähler + Akku-Entladung – war `sensor.plenticore_bezug`
Neue Sensoren `sensor.brain_ueberschuss`, `sensor.brain_bezug`. Die alten
Felder „Überschuss“ und „Bezug“ sind nur noch Rückfall (optional, leerbar).

**Tagesmax-Prognose:** Neue Quelle „Wettervorhersage“ (Standard
`weather.forecast_home`). Die Integration fragt alle 30 min, um 00:03 und
nach dem Start `weather.get_forecasts` ab – wie bisher die Automation
„Wetter: Tagesmax-Prognose in Helfer schreiben“. Neuer Sensor
`sensor.brain_tagesmax`. Das alte Feld „Tagesmax“ ist nur noch Rückfall.

**Globale Regler:** Engage-Delay, Disengage-Delay, Engage-Bestätigung,
Ride-through Abwurf, EV-Headroom, EV lädt ab, Einspeisung MinSOC frei
(`number.brain_*`) und Greedy-Verdrängung (`switch.brain_greedy_verdraengung`,
seit 1.1.0 entfallen) sind Entities am Gerät „PV-Brain“ (Kategorie Konfiguration). Startwert
einmal aus den Helfern; danach hängt nichts mehr an ihnen. Kein
Formularfeld mehr.

**Speicherentladung fürs Auto:** `number.brain_wallbox_speicher_offset`
statt `input_number.byd_speicherentladung_ev` (Startwert aus dem Helfer).

**Umstieg:**
1. Update, Neustart. Startwerte werden beim ersten Start übernommen.
2. Prüfen: neue Regler-Entities zeigen die Helferwerte, `sensor.brain_ueberschuss`
   ≈ `sensor.pv_reserve_total`, `sensor.brain_bezug` ≈ `sensor.plenticore_bezug`,
   `sensor.brain_tagesmax` = Helfer.
3. Dashboards auf die neuen Entities umstellen.
4. Zahnrad → Anlage: Rückfall-Felder Überschuss, Bezug, Tagesmax und
   „Grundverbrauch (alt)“ leeren.
5. Dann löschbar (vorher prüfen, ob noch etwas anderes sie nutzt):
   die 8 `brain_*`-Helfer, `input_number.byd_speicherentladung_ev`,
   `input_number.wetter_tagesmax_heute_prognose` + Automation,
   `sensor.hausleistung_basis` + Integral „Hausenergie Basis“,
   `sensor.pv_reserve_total`, `sensor.pv_reserve_total_netto`,
   `sensor.plenticore_bezug`. NICHT ohne Prüfung: `sensor.haus_eigenbedarf`
   (für den Brain nur Rückfall, kennt aber nur das Dach – andere Nutzer
   prüfen), `sensor.batterie_ladeleistung/_entladeleistung` – die nutzen
   auch Kosten-Automationen und das Energie-Dashboard.

## Nachtrag 0.15.1: Rückfall-Quellen ohne Vorbelegung

Das Formular einer NEUEN Anlage schlug für Überschuss, Bezug, Tagesmax,
Hausverbrauch und „Grundverbrauch (alt)“ noch die alten Helfer vor
(`sensor.pv_reserve_total`, `sensor.plenticore_bezug`,
`input_number.wetter_tagesmax_heute_prognose`, `sensor.haus_eigenbedarf`,
`sensor.hausleistung_basis`). Die sind gelöscht; wer nur „Absenden“ klickte,
bekam sofort „Eingänge fehlen“. Jetzt stehen diese Felder leer, und auch ein
alter Entry ohne die Schlüssel greift nicht mehr auf sie zurück.

Für die laufende Anlage ändert sich nichts: Die Felder sind seit dem
16.12. ohnehin geleert. Kein Schritt nötig außer Update und Neustart.

Geprüft mit einem nackten Home Assistant (keine Kostal-, Solcast-, Shelly-
oder Wetter-Entities, kein Recorder), je Gerätetyp eine Last, 26 h Laufzeit:
keine Fehler im Log, Integration bleibt geladen, „Eingänge fehlen“ und die
Reparatur-Meldungen nennen, was fehlt. Weiter vorbelegt (und auf fremden
Systemen anzupassen) bleiben SOC, Einspeisung, Akku-Leistung, Netzbezug,
Wetter, Prognosen und PV-Ist – das sind die Kostal/KSEM/Solcast/Shelly-IDs dieser Anlage.

## 1.0.0: PV-Prognose ganz auf Open-Meteo

Seit dem 14.12.2026 liefert Open-Meteo Solar Forecast die Prognose für alle
drei Anlagen (PV Dach, PV Carport, PV Spielhaus). Bis 0.15 las das Brain
aber noch Solcast (nur Dach) plus die Summen-Helfer „Nebenanlagen“ und
verteilte deren Tagessumme mit der Dach-Form. Jetzt:

* **Prognose heute/morgen sind Listen** – je Anlage der Tages-Sensor
  (`sensor.pv_dach_energy_production_today` usw.). Jede Anlage bringt ihre
  eigene Tagesform mit (Attribut `wh_period`), der Carport (Süd) wird nicht
  mehr wie das Ost/West-Dach verteilt. Die Felder „zusätzlich“ entfallen.
  Solcast (`detailedHourly`) bleibt lesbar, für andere Anlagen.
* **Fehlt eine Anlage** (unavailable), gibt es keine Prognose statt einer zu
  kleinen – sonst lernte die Korrektur einen falschen Faktor.
* **Lernschicht je Quelle:** Das Archiv gehört zu den Prognose-Sensoren, mit
  denen es gefüllt wurde. Wechseln sie, fängt es einmal neu an und füllt sich
  aus dem Recorder ab dem 15.12. – direkt aus den aufgezeichneten
  Stundenwerten, ohne den Umweg über die Stunden-Sensoren (0.11.1).
  Open-Meteo dämpft nicht selbst; korrigiert wird nur einmal, hier.
* **Ladeplan der Wallbox** rechnet mit der korrigierten Prognose (vorher roh
  Solcast). Die Schwellen „viel/wenig Sonne“ sind echte kWh – die rohe
  Prognose lag im Dezember oft beim Doppelten.
* **Neue Sensoren am Brain:**

  | Sensor | ersetzt |
  |---|---|
  | `sensor.brain_pv_prognose_heute` (korrigiert, Attribut `roh`) | „Prognose Heute – Gesamt“ |
  | `sensor.brain_pv_prognose_morgen` (jetzt mit Attribut `roh`) | „Prognose Morgen – Gesamt“ |
  | `sensor.brain_verbleibende_energie` (Akku + PV-Rest korrigiert) | Template „Verbleibende Energie“ |
  | `sensor.brain_pv_treffer_gestern` (%, Attribute `quote_roh`, `ist`, `roh`, `korrigiert`) | `automation.prognose_treffer_erfassen_23_55`, `input_number.prognose_treffer_letzter_tag` |
  | `sensor.brain_pv_treffer_schnitt` (%, 14 Tage) | Statistik „Prognose Treffer Schnitt“ |

  Treffer: Basis ist die Prognose zum Tagesbeginn (bis 04 Uhr), Ist das
  PV-Ist aller Anlagen. Ein Tag mit Lücke im Ist zählt nicht. Der Schnitt
  ist Summe Ist / Summe Prognose. Werte gibt es ab dem zweiten Tag.
* **Symbol:** `brand/icon.png` (Sonne verteilt auf drei Lasten), ab HA 2026.3.

### Umstieg

1. Update, Neustart. Bis Schritt 2 läuft alles wie bisher (Solcast + Summe
   Nebenanlagen werden übernommen).
2. Zahnrad → Anlage einstellen: „PV-Prognose heute“ = die drei
   `…_energy_production_today`, „morgen“ = die drei `…_tomorrow`. Speichern –
   die Lernschicht fängt neu an und lädt die Startwerte.
3. Dashboards auf die neuen Sensoren umstellen.
4. Danach (auf Zuruf): Solcast deaktivieren; später die Summen-Helfer
   „PV-Prognose Nebenanlagen heute/morgen“, „Prognose Heute/Morgen – Gesamt“,
   „Verbleibende Energie“, die Prognose-Treffer-Kette (nach dem 04.01.,
   wenn der Schnitt steht) und die Tagesmax-Automation löschen.

## 1.0.1: Tag 3 bis 7 und Statistik

* **PV-Prognose Tag 3 bis 7** (`sensor.brain_pv_prognose_tag_3` …
  `_tag_7`): Summe aller Anlagen, roh. Die Sensoren werden aus „PV-Prognose
  heute“ abgeleitet – aus `sensor.pv_dach_energy_production_today` wird
  `sensor.pv_dach_energy_production_d2` (Tag 3, übermorgen) bis `_d6`
  (Tag 7). Kein neues Formularfeld. Endet ein Sensor nicht auf
  `_energy_production_today`, bleiben die Tage leer. Ersetzt
  `sensor.solcast_pv_forecast_prognose_tag_3` … `_7` in der Uhr-Karte.
* **Langzeit-Statistik** (`state_class: measurement`) für PV-Prognose heute,
  morgen, Tag 3–7, Verbleibende Energie und die Treffer. Damit kann der
  Balken „Tageswerte: Prognose vs. Ist“ `sensor.brain_pv_prognose_heute`
  zeigen statt „Prognose Heute – Gesamt“. Die Statistik beginnt mit dem
  Update – ältere Tage stehen nur im alten Helfer.
* **Hausakku voll um** (`sensor.brain_akku_voll_um`): Ist der Akku voll,
  steht dort der Zeitpunkt, an dem er voll wurde (bis er unter 99 % fällt),
  statt jede Minute „jetzt“. Neues Attribut `stand` in Worten: „voll seit
  04:04“, „wird voll um 13:49“, „wird heute nicht voll (es fehlen 8,3 kWh)“
  oder „Wert fehlt: …“. „Unbekannt“ im Zustand heißt also nicht mehr
  zwingend einen Fehler – `stand` sagt, was los ist.
* **PV-Korrektur nächste Stunde** und **PV-Prognosefehler je Stunde** haben
  dasselbe Attribut `stand`. Solange die Lernschicht „roh“ ist (je Vorlaufzeit
  noch keine 3 Tage und 20 Stunden mit Ist), bleiben beide leer – `stand`
  sagt das und nennt die Tage, die schon da sind.

### Umstieg

1. Update, Neustart.
2. Uhr-Karte: `entity_day3` … `entity_day7` auf die neuen Sensoren;
   Statistik-Balken auf `sensor.brain_pv_prognose_heute`.
3. Danach kann Solcast deaktiviert werden (auf Zuruf).

## 1.0.2: PV-Ist ohne Doppelzählung, Tagesmax über Neustarts

### Fehler: Carport und Spielhaus zählten im PV-Ist doppelt

Die Vorbelegung von „PV-Erzeugung Dach“ war `sensor.sw_sum_of_all_pv_inputs`
(„PV – Ertrag Gesamt“). Der enthält Carport und Spielhaus schon; unter
„Nebenanlagen“ kamen sie ein zweites Mal dazu. Am 16.12. um 11:00 Uhr: Dach
629 W, Summe 791 W, Brain-PV-Leistung 952 W. Folgen:

* Die PV-Lernschicht lernte gegen ein zu hohes Ist – die Korrektur wäre zu
  optimistisch geworden.
* Hausverbrauch und Grundverbrauch waren tagsüber um die Nebenanlagen zu hoch
  und gingen so ins Verbrauchsprofil (Nachtladeziel).

Richtig ist der DC-Eingang des Wechselrichters,
`sensor.plenticore_sum_power_of_all_pv_dc_inputs`. Das ist jetzt die
Vorbelegung; der Formulartext warnt vor einer Summe mit den Nebenanlagen.

Der Lernstand hängt jetzt auch an den PV-Ist-Sensoren (Speicher:
„lern_quellen“ statt „prognose_quellen“). Wird das Feld umgestellt – und beim
ersten Start von 1.0.2 –, wird das Archiv verworfen und aus dem Recorder neu
gefüllt, mit den neuen Sensoren. Die Tage seit `PV_NEUSTART` (15.12.) bleiben
so erhalten, nur richtig. Das Verbrauchsprofil bleibt; die zu hohen
Tagesstunden vom 16.12. wachsen heraus.

### Tagesmax über Neustarts

* Der letzte Tagesmax aus der Wettervorhersage liegt jetzt im Speicher des
  Brains und gilt nach einem Neustart sofort weiter (höchstens 26 h, nur vom
  selben Wetter-Entity). Vorher fehlte er bis zur ersten Abfrage – nach dem
  Neuladen rund 10 s, beim HA-Start bis das Wetter-Entity da ist.
* Gibt es noch keinen gemerkten Wert (Erstinstallation), meldet der Brain
  Tagesmax erst nach der ersten Abfrage als fehlend.
* Damit kann das Feld „Tagesmax-Prognose (Rückfall)“ leer bleiben; der Helfer
  `input_number.wetter_tagesmax_heute_prognose` und seine Automation werden
  nicht mehr gebraucht.

### Umstieg

1. Zahnrad → Anlage einstellen → „PV-Erzeugung Dach“ auf
   `sensor.plenticore_sum_power_of_all_pv_dc_inputs` (geht auch vor dem
   Update; das Update baut das Archiv dann ohnehin neu).
2. Update, Neustart. Im Log steht „Tagesbilanz: Startwerte aus …“ mit den
   neu gelernten Faktoren.

## 1.1.0: Gezielte Verdrängung, Verbraucher, zweite Wallbox

### Greedy-Verdrängung entfällt

Bisher warf ein ladendes Auto mit eingeschalteter Greedy-Verdrängung ALLE
laufenden Lasten mit niedrigerer Priorität ab – auch bei 14 kW PV, wenn das
Auto 11 kW nahm und 3 kW ins Netz gingen. Jetzt gilt der EV-Headroom als
Reservierung der Autos, und was der Überschuss darüber hinaus hergibt,
bekommen die Lasten dahinter: Reicht er nicht, gehen sie aus, die niedrigste
Priorität zuerst und nur so viele wie nötig. Lasten mit höherer Priorität als
das Auto bleiben unberührt. Grund im Sensor: „Verdraengt: Auto (Prio …)
braucht den Ueberschuss“.

* `switch.brain_greedy_verdraengung` wird beim Start aus der Registry
  entfernt. Dashboards/Automationen, die ihn nennen, anpassen.
* `number.brain_ev_headroom` bleibt (Standard 11 000 W) und gilt für alle
  Autos zusammen. Kleiner gestellt (z. B. 6000 W) bekommen andere Lasten –
  oder ein zweites Auto – früher etwas ab.

### Neuer Lasttyp „Verbraucher (Schalter)“

Für alles, was nur an/aus kennt (Steckdose, Heizlüfter, …): ein Schalter,
lernt seine Leistung wie der Entfeuchter, Modus Aus/Automatik/An. „Last
hinzufügen“ bietet ihn als Vorbelegung an; „Generisch“ (mit Helfern) steht
nicht mehr im Menü – bestehende generische Lasten laufen unverändert weiter.

### Zweite Wallbox (vorbereitet)

Eine zweite go-e wird wie die erste über „Last hinzufügen → Wallbox“ angelegt.
Dann gilt:

* **Überschuss geteilt:** Laden beide mit PV und reicht er für beide (je
  ≥ 1380 W einphasig), bekommt jedes Auto seinen Mindestanteil und den Rest
  nach Ladebedarf bis MaxSOC: Wer leerer ist, bekommt mehr. Beispiel 8 kW,
  Auto A braucht 30 kWh, Auto B 5 kWh: A ≈ 5,9 kW, B ≈ 2,1 kW. Reicht es
  nicht für beide, bekommt die Wallbox mit Vorrang alles. Netzladen (MinSOC)
  teilt nicht.
* **Leitung:** Neues Feld „Wallbox-Leitung“ unter Anlage (A je Phase für
  alle Wallboxen zusammen, Standard 16 A). Jedes Auto bekommt 6 A, die
  übrigen Ampere gehen ebenfalls nach Ladebedarf (gleicher Bedarf: 8 A / 8 A;
  viel gegen wenig: z. B. 10 A / 6 A). Eine startende Box drückt die andere
  vorher herunter, die Leitung wird nie überlastet. Mit einer Wallbox ohne
  Wirkung.
* **Phase beim einphasigen Laden:** Neues Feld je Wallbox (Standard 1). Die
  zweite Box mit gedrehten Phasen anschließen (L2-L3-L1) und 2 eintragen –
  dann laden beide einphasig mit vollem Strom, und PV-Laden der einen nimmt
  dem Netzladen der anderen nur auf L2 etwas weg.
* **Entladesperre:** Der Hausakku bleibt gesperrt, solange eine der
  Wallboxen sie verlangt (vorher hätte die zweite sie wieder gelöst).
* Die Startwerte aus den alten `ev1_*`-Helfern nimmt nur die erste Wallbox
  (Kennung `wallbox`).
* **Sichtbar:** Der Grund einer Wallbox sagt, mit wem sie teilt – „teilt PV
  mit wallbox2: 5871 W (Bedarf 30 kWh zu 5 kWh)“ bzw. „Leitung geteilt mit
  wallbox2: 10 von 16 A (…)“. Das EV-Budget trägt dazu die Attribute
  `geteilt_mit`, `ladebedarf_kwh` und `leitung`. Mit einer Wallbox bleibt
  alles wie bisher.
* **Verdrängung im Grund:** „Verdraengt: Auto wallbox (Prio 2) braucht den
  Ueberschuss (fehlen 6000 W)“ – welches Auto, und wie viel ihm fehlte, als
  die Last ausging.

### Behoben

* **Kalibriertage:** Zählten auch einen Tag, an dem nur Nachtstunden ohne
  Ertrag im Archiv standen (nach Mitternacht sprang die Zahl um eins).
* **Balken „Tageswerte: Prognose vs. Ist“** (Dashboard, kein Code): Die Karte
  zeigte für die Prognose den Tages-**Höchstwert**. Der enthält um 00:00 noch
  für wenige Sekunden den Wert vom Vortag – am 17.12. stand so 9 kWh statt
  ≈ 3,2 kWh. Richtig ist `stat_types: [mean, change]` (Prognose als
  zeitgewichtetes Tagesmittel, PV echt als Tageszuwachs); in Martins
  Dashboard am 17.12. umgestellt.

### Umstieg

1. Update, Neustart. Nichts einzustellen.
2. Prüfen: `switch.brain_greedy_verdraengung` ist weg; Zahnrad → Anlage zeigt
   „Wallbox-Leitung 16 A“.
3. Dashboard: Zeile „Greedy-Verdrängung“ (Ansicht Brain) entfernen.

## 1.1.1: Tag 3 bis 7 korrigiert

* **PV-Prognose Tag 3 bis 7** (`sensor.brain_pv_prognose_tag_3` … `_tag_7`)
  werden mit dem gelernten Faktor für morgen (Vorlauf 16–48 h) korrigiert.
  Anlass: Seit dem 17.12. korrigiert das Brain heute und morgen (Open-Meteo
  lag im Dezember gut doppelt zu hoch, Faktor um 0,44). Tag 3 bis 7 blieben
  roh – „morgen 3 kWh“ stand neben „übermorgen 11 kWh“.
* Neue Attribute: `roh` (Open-Meteo, Summe aller Anlagen) und `stand`
  („korrigiert mit dem Faktor für morgen … × 0,44“ oder „roh: der Faktor
  für morgen … ist noch nicht gelernt“).
* Bis der Faktor für morgen gelernt ist (drei Tage mit Day-Ahead-Prognose
  und Ist, bei Open-Meteo ab 16.12. also etwa ab 19.12.), bleiben die Werte roh.
* Nichts umzustellen. Die Werte sind nur Anzeige (Uhr-Karte); keine
  Entscheidung hängt daran.

## 1.1.2: go-e-MQTT alt und neu

Die go-e-MQTT-Integration (syssi/homeassistant-goecharger-mqtt) liefert ab
1.0.0 kleingeschriebene Kennungen statt englischer Klartexte:

| Entity | bis 0.26 | ab 1.0 |
|---|---|---|
| `select …_frc` | `Charge`, `Don't charge`, `Neutral` | `charge`, `dont_charge`, `neutral` |
| `select …_psm` | `Force single phase`, `Force three phases`, `Auto` | `one_phase`, `three_phases`, `auto` |
| `sensor …_car` | `Charging`, `Complete`, … | `charging`, `complete`, `idle`, `wait_for_car`, `error`, `unknown_error` |

* **Lesen:** Status, frc und psm werden auf eine interne Kennung abgebildet
  (`wallbox.goe_wert`) – beide Schreibweisen gelten gleich.
* **Schreiben:** frc und psm bekommen die Option, die die Entity gerade
  anbietet (Attribut `options`, `wallbox.goe_option`). Passt keine (Entity
  fehlt, `unavailable`, unbekannte Liste), geht kein Befehl raus, und im Log
  steht eine Warnung „go-e … bietet keine Option für '…' an“.
* **Hand-Erkennung:** Springt frc nur die Schreibweise um (`Don't charge` →
  `dont_charge`, z. B. beim go-e-Update im laufenden Betrieb), ist das kein
  Handeingriff; ebenso ein Echo des eigenen Befehls in der anderen
  Schreibweise.

### Umstieg

1. Brain-Update 1.1.2, Neustart. Die Reihenfolge zum go-e-Update ist egal.
2. go-e-MQTT auf 3.1.0, Neustart.
3. Prüfen: Entwicklerwerkzeuge → `select.go_echarger_208116_frc` zeigt
   `options: [neutral, dont_charge, charge]`; nach dem nächsten Laden steht
   im Log „wallbox: … (… -> PVstart)“ bzw. „MinSOC nicht erreicht“, aber
   keine Warnung „bietet keine Option“. `select.brain_wallbox_modus` bleibt
   auf Automatik.

## 1.2.0: Kosten in der Integration

Ersetzt drei Systeme in HA:

| Altsystem | ersetzt durch |
|---|---|
| `automation.ev_ladekosten` + `input_number.ev_session_*` + `input_text.ev_ladekosten_letzte_session` | `sensor.brain_wallbox_ladekosten` (laufend), `sensor.brain_wallbox_letzte_ladung` (Attribut `text` = alte Kurzform), Meldung am Ende der Ladung |
| `automation.stromkosten_tarifumschaltung_nacht_tag`, `select.netzbezug_*`, Utility-Meter `netzbezug_*`, `kostenzaehler_*`, Templates `stromkosten_*`, `netzbezug_haus_*` | `sensor.brain_netzkosten_<gruppe>_<tag\|monat\|jahr>` (Attribute `kwh_nacht`, `kwh_tag`, `kwh`), `sensor.brain_kostenrate_<gruppe>` (Attribut `netz_eur_h`) |
| `custom_templates/realpreis.jinja`, `sensor.realpreis_kostenrate_*`, `sensor.realpreis_kosten_*`, `automation.realpreis_akku_einkaufspreis_nachfuhren`, `input_number.realpreis_*` | `sensor.brain_realkosten_<gruppe>_<zeitraum>`, `sensor.brain_realkosten_<gruppe>` (seit Beginn), `sensor.brain_kostenrate_<gruppe>`, `sensor.brain_akku_einkaufspreis`, `number.brain_einspeiseverguetung` |

Gruppen: `auto`, `klima`, `pool`, `entfeuchter`, `verbraucher` (nur wenn es
solche Lasten gibt), `haus` (Rest), `gesamt`.

### Was anders rechnet (bewusst, 18.12.2026)

* **Ladekosten** nach dem echten Strommix statt nach Lademerker mit festen
  8/17/27 ct: PV zur Einspeisevergütung, Akku zum Einkaufspreis, Netz zum
  aktuellen Tarifpreis.
* **PV-Preis** = Einspeisevergütung (8 ct) statt 0 ct im Realpreis – auch im
  Akku-Einkaufspreis.
* **Pool, Entfeuchter, Verbraucher** sind eigene Gruppen (Netzkosten ab 0);
  bisher steckten sie im Haus.
* Fehlt eine Messung oder der Preis länger als 60 s, wird nicht gebucht
  (Attribut `stand` an `sensor.brain_kostenrate_gesamt`). Seit 1.3.1 gilt das
  nicht mehr für Nebenanlagen: Sie zählen dann als 0 W.

### Startwerte (einmal, sobald HA gestartet ist)

* Netzkosten und kWh nacht/tag je Zeitraum aus `sensor.stromkosten_*` und
  `sensor.netzbezug_*` (gesamt, auto, klima, haus).
* Realkosten je Zeitraum aus der Langzeitstatistik von
  `sensor.realpreis_kosten_*` (Änderung seit Tages-, Monats-, Jahresbeginn),
  seit Beginn aus deren Stand – Statistik-Karten über
  `sensor.brain_realkosten_<gruppe>` laufen nahtlos weiter.
* Akku-Einkaufspreis, Einspeisevergütung und letzte Ladung aus den Helfern.

### Umstieg

1. Update 1.2.0, Neustart.
2. Zahnrad → Anlage: „Strompreis“ ist mit dem Octopus-Sensor vorbelegt;
   Wirkungsgrad und Gesundheit des Hausakkus mit `sensor.byd_eta` /
   `sensor.byd_state_of_health`. Einmal speichern ist nicht nötig.
3. Prüfen: `sensor.brain_netzkosten_gesamt_tag` ≈ `sensor.stromkosten_gesamt_taeglich`,
   `sensor.brain_realkosten_auto` ≈ `sensor.realpreis_kosten_auto`,
   `sensor.brain_akku_einkaufspreis` ≈ Helfer; Log: „Kosten: Startwerte übernommen“.
4. Dashboards (Stromkosten, Jahresstatistik, Auto) auf die neuen Sensoren.
5. Altsysteme **deaktivieren** (nicht löschen): die drei Automationen; die
   Templates und Utility-Meter können bleiben, bis die Statistik umgestellt ist.


## 1.3.0: Autarkie und Eigenverbrauch

Neu, ersetzt nichts (die Kostal-Sensoren bleiben):

| Kostal | PV-Brain | Unterschied |
|---|---|---|
| `sensor.plenticore_autarky_day` | `sensor.brain_autarkie_tag` (dazu `_monat`, `_jahr`) | Akkustrom nur mit seinem PV-Anteil; Kostal zählt ihn immer als autark (Attribut `wie_kostal` zeigt Kostals Rechnung) |
| `sensor.plenticore_own_consumption_rate_*` | `sensor.brain_eigenverbrauch_<tag\|monat\|jahr>` | mit den Nebenanlagen (Carport, Gartenhaus) |
| – | `sensor.brain_akku_pv_anteil` | wie viel des Akkuinhalts aus PV stammt |
| `sensor.plenticore_home_consumption_from_pv_total` + `_from_battery_total` | `sensor.brain_energie_autark` | kWh seit Beginn, für die Jahreskarte |
| `sensor.plenticore_home_consumption_total` | `sensor.brain_energie_verbrauch` | kWh seit Beginn, mit Nebenanlagen |

* Monat und Jahr beginnen beim ersten Zyklus nach dem Update (Attribut
  `seit`), nichts wird aus Kostal übernommen (Martin 21.12.2026).
* PV-Anteil im Akku beginnt bei 0 % – im Winter ist der Akku nachts aus
  dem Netz geladen; die erste PV-Ladung mischt sich ein.
* Jahreskarte (`www/stromkosten-jahr-card.js` ab 1.3.0): `gesamt` und
  `eigen` dürfen wie `kosten` Einträge `{entity, ab, bis}` haben – bis zum
  Stichtag Kostal, danach die Brain-Zähler.
