"""Lasttypen: welche Felder eine Last hat und welche Entities sie bekommt.

Version 0.13.0

Changelog:
    0.1.0  2026-12-04  Grundgerüst. Typen generisch, Pool-Pumpe, Pool-WP,
                       Klima, Entfeuchter, Wallbox. Kennung bestimmt die
                       entity_ids (Altlast: sensor.brain_ev_budget).
    0.1.1  2026-12-04  Diagnose-Entity binary_sensor.brain_eingaenge_fehlen.
    0.2.0  2026-12-04  Phase 2 Entfeuchter: Priorität ist kein Formularfeld
                       mehr, sondern eine Entity je Last (Rangliste im
                       Brain). Eigene Regler (Modus, Schwellen, MinSOC) als
                       Entities für Typen mit ``eigene_regler``. Entfeuchter
                       schaltet selbst (Aktor "schalter"), Felder dafür im
                       Flow. Feldart Uhrzeit.
    0.3.0  2026-12-04  Phase 2 Pool und Klimas: Pool-Pumpe (Quota,
                       Zwangslauf, Abschaltzeit), Pool-Wärmepumpe (Pumpen-
                       Schutz, Turbo, Boost), Klima (climate, gemeinsame
                       Betriebsart) schalten selbst. Zusatz-Regler (Boost)
                       und Quota-Sensoren je Typ, ``geraet_feld``.
    0.3.1  2026-12-04  Vierter Modus "Deaktiviert": Last komplett raus.
    0.3.2  2026-12-04  Startzeit-Sperre und Mindest-Tagesmax als feste Werte
                       im Flow statt Helfer-Verweis (entschieden 04.12.2026:
                       werden nie verändert). Klima: 08:00 / 23 °C vorbelegt.
    0.4.0  2026-12-05  Wallbox schaltet selbst (Aktor "wallbox", go-e).
                       ``eigene_regler`` ist jetzt die Liste der Regler je
                       Typ: Die Wallbox hat nur die Schwellen als Entities,
                       Modus und MinSOC bleiben Helfer (die schreiben Regime-
                       Automation und Schicht-Planer). Regler.alt_entity.
    0.4.1  2026-12-05  Felder in Abschnitte gruppiert (GRUPPEN), damit das
                       Last-Formular übersichtlich bleibt.
    0.4.2  2026-12-05  Kommentar Restenergie korrigiert (Akku + PV-Prognose).
    0.5.0  2026-12-05  Wallbox mit einheitlichem Modus (eigene Auswahl statt
                       Ladeeinstellung), Startwert über Regler.alt_zuordnung.
                       Reset-Zeit auch für die Wallbox.
    0.6.0  2026-12-05  Ladeplanung in der Wallbox (ersetzt die AppDaemon-App
                       ev_minsoc_planer und automation.ev1_soc_einstellen):
                       MinSOC/MaxSOC des Autos, Hausakku-Gate, Vollladen,
                       Octopus-Nacht, Spätschicht-Master und alle Planwerte
                       sind eigene Regler statt Helfer. Abschnitt "ladeplan"
                       (Kalender, Nachtfenster). Regler.icon/.konfig.
    0.6.1  2026-12-05  SOC-Schätzung bei Auto offline: Feld "zaehler" (eto),
                       Regler kWh je %, Sensoren SOC effektiv, Schätzfehler,
                       Ladebedarf, SOC geschätzt.
    0.6.2  2026-12-10  Sensoren der Tagesbilanz am Hauptgerät (HAUPT_IDS).
    0.6.3  2026-12-12  Wallbox: binary_sensor Einstecken nötig.
    0.7.0  2026-12-14  Lernende Einschaltschwelle (lastlernen.py): Pool,
                       Pool-WP, Klima und Entfeuchter haben keinen Regler
                       "Einschalten ab" mehr, sondern die Sensoren "Leistung
                       gelernt" und "Einschalten ab". Anlaufzeit je Typ.
                       Hauptgerät: MinSOC dynamisch (Schalter, Budget,
                       Reserve, Freigabe).
    0.8.0  2026-12-15  Gerätetyp "hausakku" (speicher.py, hausakku.py):
                       Nachladung aus dem Netz, Winter-Vollladung, Entlade-
                       sperre. Kein Platz in der Rangliste (zuteilung=False).
                       Die Felder der Entladesperre ziehen von der Wallbox
                       hierher.
    0.9.0  2026-12-16  Sensoren grundverbrauch (Brain) und soc_prognose (Hausakku).
                       Globale Regler des Brains (HAUPT_REGLER) und die
                       Speicherentladung der Wallbox als eigene Entities statt
                       Helfer. Sensoren Überschuss, Bezug, Tagesmax am Brain.
    0.10.0 2026-12-16  IDs der Sensoren PV-Prognose heute, Verbleibende Energie,
                       Prognose-Treffer gestern/Schnitt.
    0.10.1 2026-12-16  IDs der Sensoren PV-Prognose Tag 3 bis 7.
    0.11.0 2026-12-17  Neuer Typ "verbraucher" (Verbraucher mit Schalter):
                       dieselben Felder wie der Entfeuchter, aber neutrale
                       Startwerte – für jedes Gerät, das nur ein- und aus-
                       geschaltet wird. Der Typ "generisch" (Phase 1, Regler
                       als HA-Helfer) steht nicht mehr im Menü
                       (LastTyp.im_menue); bestehende Lasten laufen weiter.
                       Globaler Regler "Greedy-Verdrängung" entfällt (logik
                       verdrängt gezielt). Wallbox: Feld "phase_einphasig"
                       (an welcher Phase sie einphasig lädt, für die
                       gemeinsame Leitung zweier Wallboxen).
    0.11.1 2026-12-18  Nur Kommentar: Status der go-e in beiden Schreibweisen
                       (go-e-MQTT ab 1.0 "charging", bis 0.26 "Charging").
    0.12.0 2026-12-18  Kosten: globaler Regler "Einspeisevergütung" (Preis des
                       PV-Stroms), IDs der Kosten-Sensoren (kosten_ids) und
                       der Ladekosten je Wallbox.
    0.13.0 2026-12-21  IDs der Autarkie-Sensoren (Autarkie und Eigenverbrauch
                       je Zeitraum, PV-Anteil im Akku, Energiezähler Verbrauch
                       und autark seit Beginn) am Hauptgerät.

WARUM ES DIESE DATEI GIBT
    Im Altsystem stand jede Last als Dict in ``self.devices`` – eine neue Last
    hieß Code ändern. Hier ist eine Last ein Config Subentry; WELCHE Felder
    der Subentry-Flow abfragt, steht in einem Lasttyp. Zwei Wege, etwas Neues
    einzubauen:

    * Neue Last eines bekannten Typs (z. B. zweite Wallbox, fünfte Klima):
      nur in der UI „Last hinzufügen“. Kein Code.
    * Neuer Typ von Gerät: EIN Eintrag in ``LASTTYPEN`` unten plus die Texte
      in strings.json/translations. Sonst nichts.

    Diese Datei importiert bewusst NICHTS aus Home Assistant. Dadurch laufen
    die Tests ohne HA, und der Config Flow baut seine Formulare nur aus den
    Beschreibungen hier.

AKTOR
    Jeder Typ nennt seinen Aktor – das Stück Code, das eine Entscheidung
    umsetzt. In Phase 1 ist es für alle Typen ``freigabe`` (schreibt nur das
    input_boolean, die HA-Automationen schalten). Übernimmt die Integration
    das Schalten eines Gerätetyps, ändert sich dort der Aktor (seit 0.2.0
    beim Entfeuchter: ``schalter``) und der Typ bekommt eigene Regler statt
    Helfer. Kennung und entity_ids der Last bleiben.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Mapping

# ---- Feldbeschreibung -----------------------------------------------------

# Arten von Feldern. Der Config Flow macht daraus den passenden Selector.
ART_ENTITY = "entity"   # Entity-Auswahl, eingeschränkt auf ``domains``
ART_ZAHL = "zahl"       # Zahl mit min/max/schritt/einheit
ART_TEXT = "text"       # freier Text (z. B. Optionswert eines Selects)
ART_BOOL = "bool"       # Ja/Nein
ART_LAST = "last"       # Auswahl einer ANDEREN Last (Kennung)
ART_ZEIT = "zeit"       # Uhrzeit "HH:MM:SS"

# Zahlen-Helfer heute input_number. ``number`` ist schon erlaubt, damit in
# Phase 2 eigene number-Entities eingehängt werden können, ohne Typänderung.
_ZAHL = ("input_number", "number")


@dataclass(frozen=True)
class Feld:
    """Ein Eingabefeld im Subentry-Flow."""

    schluessel: str
    art: str
    domains: tuple[str, ...] = ()
    pflicht: bool = True
    standard: Any = None
    minimum: float | None = None
    maximum: float | None = None
    schritt: float | None = None
    einheit: str | None = None


# ---- Felder, die jede Last hat --------------------------------------------
#
# Reihenfolge = Reihenfolge im Formular.
#
# Die PRIORITÄT ist seit 0.2.0 kein Feld mehr: Sie ist der Platz in einer
# gemeinsamen Rangliste und als Entity je Last einstellbar (rangliste.py).
# Alte Subentries tragen noch "prio" (Helfer-ID) – der Brain liest daraus
# einmalig den Startwert.

# Lasten, die der Brain nur freigibt (Phase 1): Regler sind Helfer.
HELFER_REGLER: tuple[Feld, ...] = (
    Feld("freigabe", ART_ENTITY, ("input_boolean",)),
    Feld("modus", ART_ENTITY, ("input_select", "select")),
    # Bei welchem Modus-Wert der Brain zuteilen darf. Altsystem: "Automatik",
    # bei der Wallbox "PV".
    Feld("modus_an", ART_TEXT, standard="Automatik"),
    Feld("ein", ART_ENTITY, _ZAHL),
    Feld("aus", ART_ENTITY, _ZAHL),
    Feld("minsoc", ART_ENTITY, _ZAHL),
)

GEMEINSAM: tuple[Feld, ...] = (
    # Ohne Leistungssensor rechnet der Brain mit nominal_w, solange frei.
    Feld("leistung", ART_ENTITY, ("sensor",), pflicht=False),
    Feld("nominal_w", ART_ZAHL, standard=500, minimum=0, maximum=22000,
         schritt=50, einheit="W"),
    # Altsystem "requires": Poolheizung nur, wenn Poolpumpe frei ist.
    Feld("voraussetzung", ART_LAST, pflicht=False),
    # Leer = globaler Ride-through (brain_ride_through_abwurf).
    Feld("abwurf_verzoegerung", ART_ZAHL, pflicht=False, minimum=0,
         maximum=3600, schritt=30, einheit="s"),
    # Harte Gates vorne in der Kette, greifen auch auf laufende Lasten.
    # Im Altsystem nur bei den Klimas – hier für jede Last wählbar.
    # Feste Werte (seit 0.3.2). Alte Subentries tragen noch eine Helfer-ID;
    # die liest der Brain weiter, bis die Last neu gespeichert wird.
    Feld("startzeit", ART_ZEIT, pflicht=False),
    Feld("min_tagesmax", ART_ZAHL, pflicht=False, minimum=-20, maximum=45,
         schritt=0.5, einheit="°C"),
)

# Lasten, die die Integration selbst schaltet (Aktor "schalter"). Ersetzt
# die Hands-Automation: Mindestlaufzeit/-pause gegen Takten, Hand-Erkennung
# (Schalten von Hand -> Modus Manuell) und täglicher Reset Manuell ->
# Automatik. Selten geändert, daher im Flow, nicht als Entity.
_GERAET_SCHALTER = Feld("schalter", ART_ENTITY, ("switch",))
_MIN_LAUF = Feld("min_laufzeit", ART_ZAHL, standard=5, minimum=0, maximum=120,
                 schritt=1, einheit="min")
_MIN_PAUSE = Feld("min_pause", ART_ZAHL, standard=5, minimum=0, maximum=120,
                  schritt=1, einheit="min")
_RESET = Feld("reset_zeit", ART_ZEIT, standard="00:06:00")

SCHALTER: tuple[Feld, ...] = (_GERAET_SCHALTER, _MIN_LAUF, _MIN_PAUSE, _RESET)

# Pool-Pumpe (ersetzt automation.pool_pumpen_steuerung und die Quota-Helfer)
POOL_PUMPE: tuple[Feld, ...] = SCHALTER + (
    # Danach in Automatik aus (Nachtruhe), außer der Zwangslauf greift.
    Feld("abschaltzeit", ART_ZEIT, standard="22:00:00"),
    # Läuft dieser Schalter (Pool-Wärmepumpe), MUSS die Pumpe laufen –
    # in jedem Modus, auch in der Mindestpause (Durchfluss).
    Feld("zwangslauf", ART_ENTITY, ("switch",), pflicht=False),
    # Quota: Soll-Laufzeit aus Wassertemperatur. Ohne Sensor keine Quota.
    Feld("temperatur", ART_ENTITY, ("sensor",), pflicht=False),
    Feld("volumen_l", ART_ZAHL, standard=7800, minimum=100, maximum=200000,
         schritt=100, einheit="L"),
    Feld("foerderleistung_lh", ART_ZAHL, standard=3500, minimum=100,
         maximum=100000, schritt=100, einheit="L/h"),
    Feld("grad_je_umwaelzung", ART_ZAHL, standard=7, minimum=1, maximum=40,
         schritt=0.5, einheit="°C"),
    Feld("umwaelz_min", ART_ZAHL, standard=3, minimum=0, maximum=20, schritt=0.5),
    Feld("umwaelz_max", ART_ZAHL, standard=5, minimum=0, maximum=20, schritt=0.5),
)

# Pool-Wärmepumpe (ersetzt automation.pool_warmepumpe_steuerung)
POOL_WP: tuple[Feld, ...] = (
    _GERAET_SCHALTER, _MIN_LAUF, _MIN_PAUSE,
    # Trockenlauf-Schutz: WP nur mit laufender Pumpe.
    Feld("pumpe", ART_ENTITY, ("switch",), pflicht=False),
    # 30 s nach dem Einschalten Turbo setzen (localtuya.set_dp).
    Feld("turbo_geraet", ART_TEXT, pflicht=False),
    Feld("turbo_dp", ART_ZAHL, pflicht=False, minimum=1, maximum=255, schritt=1),
    Feld("turbo_wert", ART_TEXT, pflicht=False),
    # Ende der beiden Boost-Schalter
    Feld("boost_abend_ende", ART_ZEIT, standard="19:00:00"),
    Feld("boost_morgen_ende", ART_ZEIT, standard="08:00:00"),
)

# Klimaanlage (ersetzt automation.klimaanlagen_ausfuhrung_freigabe_vorwahl_hand)
KLIMA: tuple[Feld, ...] = (
    Feld("klima", ART_ENTITY, ("climate",)),
    # Folgt nicht der gemeinsamen Betriebsart, kühlt immer (Schlafzimmer).
    Feld("nur_kuehlen", ART_BOOL, standard=False),
    _MIN_LAUF, _MIN_PAUSE, _RESET,
)


# ---- Eigene Regler (Entities statt Helfer) --------------------------------
#
# Für Typen mit ``eigene_regler``. Werte liegen im Speicher des Brains; beim
# ersten Start übernimmt jeder Regler den Wert des Helfers, den der alte
# Subentry unter ``alt_feld`` nennt (Umstieg ohne Abtippen).

REGLER_ZAHL = "zahl"
REGLER_AUSWAHL = "auswahl"
REGLER_SCHALTER = "schalter"

# Automatik  = Integration steuert.
# Manuell    = Handbetrieb, bis zum täglichen Reset (dann Automatik).
# Aus        = Integration schaltet ab und hält aus.
# Deaktiviert = Last komplett raus (Saison, Gerät abgebaut, Steckdose
#              anders genutzt): keine Zuteilung, kein Schalten, kein
#              Geräteschutz, kein Reset. Bleibt, bis man es ändert.
MODI = ("Automatik", "Manuell", "Aus", "Deaktiviert")

# Gemeinsame Betriebsart aller Klimas -> hvac_mode
BETRIEBSARTEN: dict[str, str] = {
    "Kühlbetrieb": "cool",
    "Heizbetrieb": "heat",
    "Heizen/Kühlen": "heat_cool",
}


@dataclass(frozen=True)
class Regler:
    schluessel: str          # zugleich translation_key der Entity
    art: str
    alt_feld: str            # Feld im alten Subentry (Helfer-ID)
    standard: Any
    minimum: float = 0
    maximum: float = 22000
    schritt: float = 10
    einheit: str | None = None
    optionen: tuple[str, ...] = ()
    # Startwert aus einem festen alten Helfer, wenn der Subentry keinen nennt
    alt_entity: str | None = None
    # Alte Helferwerte auf neue Optionen abbilden (Ladeeinstellung -> Modus)
    alt_zuordnung: Mapping[str, str] | None = None
    icon: str | None = None
    # Selten verstellt -> Entity-Kategorie "Konfiguration" (Geräteseite
    # zeigt sie gesammelt unter "Konfiguration", Dashboards bleiben frei)
    konfig: bool = False


EIGENE_REGLER: tuple[Regler, ...] = (
    Regler("modus", REGLER_AUSWAHL, "modus", "Aus", optionen=MODI),
    Regler("einschalten_ab", REGLER_ZAHL, "ein", 500, einheit="W"),
    Regler("abwerfen_ab", REGLER_ZAHL, "aus", 300, einheit="W"),
    Regler("minsoc", REGLER_ZAHL, "minsoc", 50, maximum=100, schritt=1,
           einheit="%"),
)

# Wallbox: Modus einheitlich wie bei allen Lasten (05.12.2026). Die alte
# Ladeeinstellung war nur eine Krücke für die Automation: "Manuell" setzte
# das Regime fürs Vollladen, das ist jetzt ein Vorrang in wallbox.py.
# MinSOC = Hausakku-Gate fürs PV-Laden (früher input_number.ev1_minsoc_byd).
# Seit 0.6.0 ein eigener Regler: Der Planer senkt es an sonnigen Spät-
# tagen nicht mehr durch Umschreiben, sondern als Vorrang (minsoc_sonnig).
WALLBOX_REGLER: tuple[Regler, ...] = (
    Regler("modus", REGLER_AUSWAHL, "modus", "Automatik", optionen=MODI,
           alt_zuordnung={"PV": "Automatik", "Min+PV": "Automatik",
                          "Manuell": "Automatik", "Off": "Aus"}),
) + tuple(r for r in EIGENE_REGLER if r.schluessel in ("einschalten_ab", "abwerfen_ab")) + (
    Regler("minsoc", REGLER_ZAHL, "minsoc", 70, maximum=100, schritt=5, einheit="%",
           icon="mdi:home-battery"),
)


def _prozent(schluessel: str, standard: float, alt: str | None = None, *,
             minimum: float = 0, maximum: float = 100, konfig: bool = True,
             icon: str = "mdi:car-battery") -> Regler:
    return Regler(schluessel, REGLER_ZAHL, "", standard, minimum=minimum,
                  maximum=maximum, schritt=5, einheit="%", alt_entity=alt,
                  konfig=konfig, icon=icon)


def _kwh(schluessel: str, standard: float) -> Regler:
    return Regler(schluessel, REGLER_ZAHL, "", standard, maximum=100, schritt=1,
                  einheit="kWh", konfig=True, icon="mdi:solar-power-variant")


def _schalter(schluessel: str, alt: str | None, icon: str, alt_feld: str = "") -> Regler:
    return Regler(schluessel, REGLER_SCHALTER, alt_feld, False, alt_entity=alt, icon=icon)


# Weitere Regler der Wallbox. Startwerte aus den Helfern der alten App
# bzw. ihrem CONFIG-Block (ev_minsoc_planer 1.7, Stand 05.12.2026).
WALLBOX_ZUSATZ: tuple[Regler, ...] = (
    # Bedienwert der Spätschicht (PVmitSpeicher): Hausakku-Grenze
    Regler("minsoc_speicher", REGLER_ZAHL, "", 35, maximum=100, schritt=1,
           einheit="%", alt_entity="input_number.ev1_minsoc_byd_mit_speicher"),
    # Tageswerte des Autos. KEIN Startwert aus den alten Helfern: Die
    # Automation schrieb nachts den Plan hinein – wer nachts umsteigt,
    # bekäme sonst 70 % als Tages-Boden. Tageswerte der Automation: 20/90.
    _prozent("minsoc_ev", 20, konfig=False),
    _prozent("maxsoc_ev", 90, maximum=110, konfig=False),
    # Vorränge (siehe wallbox.py / ladeplan.py)
    _schalter("vollladen", "input_boolean.ev1_vollladen", "mdi:battery-charging-100",
              alt_feld="vollladen"),
    _schalter("nacht_voll", "input_boolean.octopus_ev_laden", "mdi:weather-night"),
    # Master des Planers (je ein Kill-Switch wie in der App)
    _schalter("speicher_support", "input_boolean.ev1_speicher_support_aktiv",
              "mdi:home-battery-outline"),
    _schalter("gate_dynamik", "input_boolean.ev1_minsoc_byd_dynamik_aktiv",
              "mdi:weather-sunny"),
    _schalter("wintermodus", "input_boolean.ev1_wintermodus_aktiv", "mdi:snowflake"),
    _prozent("minsoc_sonnig", 25, icon="mdi:home-battery"),
    _prozent("winter_boden", 50, "input_number.ev1_minsoc_winter", minimum=20,
             maximum=80, icon="mdi:snowflake"),
    # Nachtziel je Schicht
    _prozent("plan_frei", 35),
    _prozent("plan_frueh", 50),
    _prozent("plan_spaet_min", 40),
    _prozent("plan_spaet_max", 55),
    _prozent("plan_srb_min", 60),
    _prozent("plan_srb_max", 70),
    _prozent("plan_srb_we", 40),
    # SOC-Schätzung: kWh am Zähler je %-Punkt (gemessen 01./02.12.2026)
    Regler("kwh_pro_prozent", REGLER_ZAHL, "", 0.854, minimum=0.3, maximum=2.0,
           schritt=0.001, einheit="kWh/%", alt_entity="input_number.ev1_kwh_pro_prozent",
           konfig=True, icon="mdi:battery-sync"),
    # PV-Schwellen
    _kwh("pv_wenig", 8),
    _kwh("pv_viel", 25),
    _kwh("pv_nachmittag", 20),
    # Gewollte Akku-Entladung fürs Auto in der Spätschicht (Lademerker
    # PVmitSpeicher), seit 0.9.0 eigener Regler statt Subentry-Feld mit
    # Helfer. Startwert aus dem Helfer, den der Subentry nannte.
    Regler("speicher_offset", REGLER_ZAHL, "speicher_offset", 3000, maximum=5000,
           schritt=50, einheit="W", alt_entity="input_number.byd_speicherentladung_ev",
           konfig=True, icon="mdi:home-battery-outline"),
)


# ---- Globale Regler des Brains (seit 0.9.0) ---------------------------------
#
# Waren bis 0.14.0 Helfer, auf die der Hauptentry verwies (Phase 1). Jetzt
# Entities am Gerät "PV-Brain", Werte im Speicher des Brains. alt_feld =
# Schlüssel im Hauptentry (dort steht die Helfer-ID der Phase 1), alt_entity
# = Helfer, falls der Schlüssel fehlt. Grenzen und Schritte wie die Helfer.
# Standard = Helferstand 04.12.2026 (const.REGLER_ERSATZ).
HAUPT_REGLER: tuple[Regler, ...] = (
    Regler("engage_delay", REGLER_ZAHL, "engage_delay", 120, maximum=1800, schritt=30,
           einheit="s", alt_entity="input_number.brain_engage_delay", konfig=True,
           icon="mdi:timer-plus-outline"),
    Regler("disengage_delay", REGLER_ZAHL, "disengage_delay", 90, maximum=1800, schritt=30,
           einheit="s", alt_entity="input_number.brain_disengage_delay", konfig=True,
           icon="mdi:timer-minus-outline"),
    Regler("engage_confirm", REGLER_ZAHL, "engage_confirm", 60, maximum=600, schritt=10,
           einheit="s", alt_entity="input_number.brain_engage_confirm", konfig=True,
           icon="mdi:timer-check"),
    Regler("ride_through_abwurf", REGLER_ZAHL, "ride_through_abwurf", 60, maximum=1800,
           schritt=30, einheit="s", alt_entity="input_number.brain_ride_through_abwurf",
           konfig=True, icon="mdi:timer-sand"),
    Regler("ev_headroom", REGLER_ZAHL, "ev_headroom", 11000, minimum=1400, maximum=11000,
           schritt=100, einheit="W", alt_entity="input_number.brain_ev_headroom",
           konfig=True, icon="mdi:ev-station"),
    Regler("ev_laedt_ab", REGLER_ZAHL, "ev_laedt_ab", 300, minimum=50, maximum=2000,
           schritt=50, einheit="W", alt_entity="input_number.brain_ev_laedt_ab",
           konfig=True, icon="mdi:flash"),
    Regler("einspeise_minsoc_frei", REGLER_ZAHL, "einspeise_minsoc_frei", 300,
           maximum=3000, schritt=50, einheit="W",
           alt_entity="input_number.brain_einspeise_minsoc_frei", konfig=True,
           icon="mdi:transmission-tower-export"),
    # Kosten (seit 1.2.0): Preis des PV-Stroms = was er beim Einspeisen
    # gebracht hätte (kosten.py). Startwert aus dem Realpreis-Helfer.
    Regler("einspeiseverguetung", REGLER_ZAHL, "einspeiseverguetung", 8.0, maximum=50,
           schritt=0.01, einheit="ct/kWh",
           alt_entity="input_number.realpreis_einspeiseverguetung", konfig=True,
           icon="mdi:transmission-tower-export"),
    # "greedy_verdraengung" (Schalter) gibt es seit 1.1.0 nicht mehr: Das
    # Auto verdrängt gezielt, nur so viel, wie es braucht (logik.py 0.5.0).
)

# Boost der Pool-Wärmepumpe: heizt unabhängig von Modus und Freigabe bis
# zur Endzeit (Flow), dann schaltet er sich selbst aus.
# Lernende Lasten (seit 0.7.0): "Einschalten ab" ist kein Regler mehr,
# sondern gelernte Leistung + 10 % (lastlernen.py). Abwerfen ab bleibt.
LERN_REGLER: tuple[Regler, ...] = tuple(
    r for r in EIGENE_REGLER if r.schluessel != "einschalten_ab")

BOOST_REGLER: tuple[Regler, ...] = (
    Regler("boost_abend", REGLER_SCHALTER, "", False),
    Regler("boost_morgen", REGLER_SCHALTER, "", False),
)

@dataclass(frozen=True)
class LastTyp:
    """Beschreibung eines Gerätetyps."""

    schluessel: str
    felder: tuple[Feld, ...]
    # Typ-spezifische Vorbelegung, überschreibt Feld.standard
    standardwerte: Mapping[str, Any] = field(default_factory=dict)
    # Aktor-Schlüssel, siehe aktor.py
    aktor: str = "freigabe"
    # Liefert ein EV-Budget samt Phasen-/Ampere-Vorschau (Wallbox)
    ev_budget: bool = False
    # Welche Regler (Modus, Schwellen, MinSOC) eigene Entities sind statt
    # Helfer. Leer = alle aus Helfern (Phase 1).
    eigene_regler: tuple[Regler, ...] = ()
    # Feld mit dem Gerät, das der Aktor schaltet ("schalter", "klima").
    # Fehlt es in einem alten Subentry, schreibt der Brain übergangsweise
    # die Freigabe (siehe brain._aktor_waehlen).
    geraet_feld: str | None = None
    # Weitere Regler nur dieses Typs (z. B. Boost-Schalter der Pool-WP)
    zusatz_regler: tuple[Regler, ...] = ()
    # Filtrations-Quota mit Sensoren (Pool-Pumpe)
    quota: bool = False
    # Leistung lernen, Einschaltschwelle daraus (lastlernen.py, seit 0.7.0)
    lernt: bool = False
    # False = keine Last der Zuteilung (Hausakku): keine Rangliste, kein
    # Status/Grund, eigenes Menü statt "Last hinzufügen"
    zuteilung: bool = True
    # So lange nach dem Einschalten wird nicht gelernt (Anlaufspitze,
    # Kompressor der Klima zieht erst nach einigen Minuten).
    anlauf_s: float = 60
    # False = nicht mehr unter "Last hinzufügen" wählbar. Bestehende Lasten
    # dieses Typs laufen weiter und lassen sich bearbeiten (seit 0.11.0:
    # "generisch", dessen Regler HA-Helfer sind – die gibt es nicht mehr).
    im_menue: bool = True


# ---- Zusätzliche Felder der Wallbox ---------------------------------------

WALLBOX: tuple[Feld, ...] = (
    # Phase, an der die Wallbox EINPHASIG lädt (go-e: L1 des Anschlusses).
    # Hängen zwei Wallboxen an einer Leitung, wird die zweite mit gedrehten
    # Phasen angeschlossen (L2-L3-L1) – dann lädt sie einphasig auf L2 und
    # kommt der ersten nicht in die Quere. Gemeinsame Leitung: siehe
    # const.CONF_LEITUNG, wallbox.leitung_verteilen (seit 1.1.0).
    Feld("phase_einphasig", ART_ZAHL, standard=1, minimum=1, maximum=3, schritt=1),
    # Auto gesteckt? Sonst "Auto abgesteckt", gesperrt.
    Feld("steckt", ART_ENTITY, ("binary_sensor",)),
    # Gierig: reserviert ev_headroom, verdrängt niederpriore Lasten.
    Feld("gierig", ART_BOOL, standard=True),
    # Gewollte Akku-Entladung fürs Auto: seit 0.9.0 Regler (WALLBOX_ZUSATZ)
)

# Ladeplan (ersetzt ev_minsoc_planer + ev1_soc_einstellen, 0.6.0).
# Ohne Kalender kein Planer: Nachtziel fehlt, es gelten die Tageswerte.
LADEPLAN: tuple[Feld, ...] = (
    Feld("kalender", ART_ENTITY, ("calendar",), pflicht=False),
    # Nachtfenster: Netz-Pflichtladen auf das Nachtziel (Octopus 00–05 Uhr).
    # Beide nach Mitternacht – das Fenster gehört zu EINEM Kalendertag.
    Feld("nacht_beginn", ART_ZEIT, standard="00:00:00"),
    Feld("nacht_ende", ART_ZEIT, standard="05:00:00"),
    # Vor der Spätschicht lädt das Auto nur bis etwa 13 Uhr
    Feld("fenster_ende", ART_ZAHL, standard=13, minimum=6, maximum=20, schritt=1,
         einheit="h"),
    # Nachmittags-PV gegen die Prognose für heute nachziehen
    Feld("abgleich_zeit", ART_ZEIT, standard="10:00:00"),
)

# go-e Charger (MQTT-Integration): die Integration ist einziger Besitzer.
# Ersetzt ev1_charging, Ampere- und Phasen-Automation (05.12.2026).
GOE: tuple[Feld, ...] = (
    Feld("frc", ART_ENTITY, ("select",)),        # Laden erzwingen/verhindern
    Feld("psm", ART_ENTITY, ("select",)),        # 1-/3-phasig
    Feld("amp", ART_ENTITY, ("number",)),        # Ladestrom
    Feld("acs", ART_ENTITY, ("switch",)),        # Zugangskontrolle
    Feld("auto_status", ART_ENTITY, ("sensor",)),  # "charging", "complete", ... (alt "Charging")
    Feld("soc_auto", ART_ENTITY, ("sensor",)),   # SOC des Autos
    # Lebensdauerzähler der Wallbox (eto, Wh). Gesetzt = die Integration
    # schätzt den SOC, wenn das Auto offline ist (soc.py). Leer = soc_auto
    # wird direkt genommen (z. B. ein Template, das selbst schätzt).
    Feld("zaehler", ART_ENTITY, ("sensor",), pflicht=False),
    # Akku-Inhalt + restliche PV-Prognose heute (kWh), für die Spätschicht
    Feld("restenergie", ART_ENTITY, ("sensor",), pflicht=False),
    # Entladesperre (Kostal "min home consumption") gehört seit 0.8.0 dem
    # Hausakku (HAUSAKKU unten). Alte Wallbox-Subentries tragen die Felder
    # noch; die Wallbox nutzt sie, bis ein Hausakku eingerichtet ist.
    # Täglich Manuell -> Automatik (wie bei den anderen Lasten)
    _RESET,
    # Hysterese der Phasenumschaltung: Vorschau muss so lange stehen
    Feld("phasen_hysterese", ART_ZAHL, standard=120, minimum=0, maximum=1800,
         schritt=10, einheit="s"),
)

# Hausakku (seit 0.8.0): Nachladung aus dem Netz wie die frühere Automation
# "Speicher Netzladung (00-05 Uhr)", Kostal per Modbus. Siehe speicher.py.
ENTLADESPERRE: tuple[Feld, ...] = (
    # Kostal "min home consumption": beim Laden des Autos hochgesetzt, damit
    # der Hausakku nicht ins Auto entlädt (Regel in wallbox.akku_soll).
    Feld("akku_sperre", ART_ENTITY, ("number",), pflicht=False),
    Feld("akku_sperre_laden", ART_ZAHL, standard=15000, minimum=0, maximum=40000,
         schritt=50, einheit="W"),
    Feld("akku_sperre_normal", ART_ZAHL, standard=50, minimum=0, maximum=40000,
         schritt=50, einheit="W"),
)

HAUSAKKU: tuple[Feld, ...] = (
    # Modbus wie in automation.speicher_netzladung_00_05_uhr
    Feld("hub", ART_TEXT, standard="kostal_wr"),
    Feld("slave", ART_ZAHL, standard=71, minimum=1, maximum=255, schritt=1),
    Feld("register", ART_ZAHL, standard=1034, minimum=0, maximum=65535, schritt=1),
    # Nur bei externem Batteriemodus laden (Kostal: "2")
    Feld("modus_sensor", ART_ENTITY, ("sensor",)),
    Feld("modus_extern", ART_TEXT, standard="2"),
    # Nachtfenster und Ladeende (Rest bis Fensterende = Puffer)
    Feld("nachtladung_beginn", ART_ZEIT, standard="00:05:00"),
    Feld("nachtladung_ende", ART_ZEIT, standard="05:00:00"),
    Feld("ladeende", ART_ZEIT, standard="04:30:00"),
    # Reserve = Min-SOC des Wechselrichters (nur gelesen)
    Feld("min_soc_wr", ART_ENTITY, ("number", "sensor"), pflicht=False),
    # Kostal-Tageszähler Batterieladung aus dem Netz (Bericht der Nacht)
    Feld("netzladung_zaehler", ART_ENTITY, ("sensor",), pflicht=False),
) + ENTLADESPERRE

# Regler des Hausakkus. Startwerte aus den Helfern der alten Automation.
HAUSAKKU_REGLER: tuple[Regler, ...] = (
    Regler("netzladung", REGLER_SCHALTER, "", True,
           alt_entity="input_boolean.speicher_netzladung_aktiv",
           icon="mdi:transmission-tower-export"),
    Regler("vollladung", REGLER_SCHALTER, "", True, icon="mdi:battery-sync"),
    Regler("max_soc", REGLER_ZAHL, "", 90, maximum=100, schritt=5, einheit="%",
           alt_entity="input_number.speicher_netzladung_max_soc", icon="mdi:battery-90"),
    Regler("ladeleistung", REGLER_ZAHL, "", 2500, minimum=500, maximum=10000, schritt=100,
           einheit="W", alt_entity="input_number.speicher_ladeleistung", konfig=True,
           icon="mdi:battery-charging"),
    Regler("hysterese", REGLER_ZAHL, "", 5, maximum=20, schritt=1, einheit="%",
           alt_entity="input_number.speicher_hysterese", konfig=True,
           icon="mdi:arrow-expand-vertical"),
    Regler("sicherheitsfaktor", REGLER_ZAHL, "", 1.15, minimum=1, maximum=2, schritt=0.05,
           alt_entity="input_number.speicher_sicherheitsfaktor", konfig=True,
           icon="mdi:shield-plus-outline"),
    Regler("vollladung_tage", REGLER_ZAHL, "", 14, minimum=1, maximum=60, schritt=1,
           einheit="d", konfig=True, icon="mdi:calendar-sync"),
)

# Anzeige-Sensoren des Hausakkus (sensor.brain_<kennung>_<schluessel>)
HAUSAKKU_SENSOREN = ("ziel_soc", "ziel_herleitung", "ladestart", "soc_prognose", "ladestatus",
                     "nacht_kwh", "nacht_start_soc", "nacht_ziel_soc", "letzte_vollladung")

# ---- Die Typen ------------------------------------------------------------
#
# Neuen Typ hinzufügen: Eintrag hier + Texte in strings.json und
# translations/*.json (config_subentries.last.step.*.data und selector.lasttyp).

LASTTYPEN: dict[str, LastTyp] = {
    t.schluessel: t
    for t in (
        LastTyp("generisch", HELFER_REGLER + GEMEINSAM, im_menue=False),
        # Phase 2: schalten selbst, eigene Regler. Standardwerte = Helfer-
        # stand vom 04.12.2026.
        LastTyp(
            "pool_pumpe",
            POOL_PUMPE + GEMEINSAM,
            {"nominal_w": 200, "min_laufzeit": 10, "einschalten_ab": 200,
             "abwerfen_ab": 200, "minsoc": 30},
            aktor="pool_pumpe", eigene_regler=LERN_REGLER, geraet_feld="schalter",
            quota=True, lernt=True, anlauf_s=60,
        ),
        LastTyp(
            "pool_waermepumpe",
            POOL_WP + GEMEINSAM,
            {"nominal_w": 1400, "min_laufzeit": 30, "min_pause": 10,
             "einschalten_ab": 1400, "abwerfen_ab": 450, "minsoc": 48},
            aktor="waermepumpe", eigene_regler=LERN_REGLER, geraet_feld="schalter",
            zusatz_regler=BOOST_REGLER, lernt=True, anlauf_s=120,
        ),
        LastTyp(
            "klima",
            KLIMA + GEMEINSAM,
            {"nominal_w": 500, "min_laufzeit": 10, "einschalten_ab": 600,
             "abwerfen_ab": 450, "minsoc": 60, "startzeit": "08:00:00",
             "min_tagesmax": 23},
            aktor="klima", eigene_regler=LERN_REGLER, geraet_feld="klima",
            lernt=True, anlauf_s=600,
        ),
        LastTyp(
            "entfeuchter",
            SCHALTER + GEMEINSAM,
            {"nominal_w": 300, "einschalten_ab": 350, "abwerfen_ab": 200,
             "minsoc": 80},
            aktor="schalter", eigene_regler=LERN_REGLER, geraet_feld="schalter",
            lernt=True, anlauf_s=60,
        ),
        # Verbraucher mit Schalter (seit 0.11.0): technisch dasselbe wie der
        # Entfeuchter – ein switch, optional ein Leistungssensor, Mindest-
        # laufzeit/-pause, gelernte Einschaltschwelle. Nur ohne dessen
        # Vorbelegung (300 W, MinSOC 80 %): Es gelten die allgemeinen
        # Standards (500 W, Abwerfen ab 300 W, MinSOC 50 %, Modus "Aus" –
        # ein neues Gerät schaltet erst, wenn man es auf Automatik stellt).
        LastTyp(
            "verbraucher",
            SCHALTER + GEMEINSAM,
            aktor="schalter", eigene_regler=LERN_REGLER, geraet_feld="schalter",
            lernt=True, anlauf_s=60,
        ),
        LastTyp(
            "wallbox",
            GOE + GEMEINSAM + WALLBOX + LADEPLAN,
            {"nominal_w": 11000, "abwurf_verzoegerung": 600,
             "einschalten_ab": 1200, "abwerfen_ab": 550},
            aktor="wallbox", ev_budget=True, geraet_feld="frc",
            eigene_regler=WALLBOX_REGLER, zusatz_regler=WALLBOX_ZUSATZ,
        ),
        LastTyp(
            "hausakku",
            HAUSAKKU,
            {"modus_sensor": "sensor.kostal_batteriemodus",
             "min_soc_wr": "number.plenticore_battery_min_soc",
             "netzladung_zaehler": "sensor.plenticore_battery_charge_from_grid_day",
             "akku_sperre": "number.plenticore_battery_min_home_consumption"},
            aktor="hausakku", eigene_regler=HAUSAKKU_REGLER, zuteilung=False,
        ),
    )
}


# Anzeige-Sensoren der Ladeplanung (sensor.brain_<kennung>_<schluessel>)
WALLBOX_SENSOREN = ("schicht_heute", "schicht_morgen", "nachtziel", "minsoc_wirksam",
                    "minsoc_ev_wirksam", "soc_effektiv", "soc_schaetzfehler", "ladebedarf")


def alle_regler(typ: LastTyp) -> tuple[Regler, ...]:
    """Eigene Regler + Zusatz-Regler eines Typs."""
    return typ.eigene_regler + typ.zusatz_regler


# ---- Abschnitte im Formular ---------------------------------------------------
#
# Das Last-Formular wird in aufklappbare Abschnitte geteilt (HA "section").
# Reihenfolge der Abschnitte = Reihenfolge hier; zugeklappt = selten benutzt.
# Jedes Feld gehört zu genau einem Abschnitt (Test prüft das).

GRUPPEN: dict[str, tuple[bool, tuple[str, ...]]] = {
    # name: (zugeklappt, Felder)
    "geraet": (False, (
        "schalter", "klima", "nur_kuehlen", "frc", "psm", "phase_einphasig", "amp", "acs",
        "auto_status", "steckt", "soc_auto", "zaehler", "freigabe", "leistung",
        "nominal_w")),
    "zuteilung": (False, (
        "modus", "modus_an", "ein", "aus", "minsoc", "voraussetzung", "gierig",
        "abwurf_verzoegerung", "startzeit", "min_tagesmax")),
    "schutz": (True, (
        "min_laufzeit", "min_pause", "reset_zeit", "abschaltzeit", "zwangslauf",
        "pumpe", "phasen_hysterese")),
    "auto": (True, ("restenergie",)),
    "ladeplan": (True, (
        "kalender", "nacht_beginn", "nacht_ende", "fenster_ende", "abgleich_zeit")),
    "modbus": (False, ("hub", "slave", "register", "modus_sensor", "modus_extern")),
    "nachtladung": (False, ("nachtladung_beginn", "nachtladung_ende", "ladeende", "min_soc_wr",
                            "netzladung_zaehler")),
    "hausakku": (True, ("akku_sperre", "akku_sperre_laden", "akku_sperre_normal")),
    "quota": (True, (
        "temperatur", "volumen_l", "foerderleistung_lh", "grad_je_umwaelzung",
        "umwaelz_min", "umwaelz_max")),
    "extras": (True, (
        "turbo_geraet", "turbo_dp", "turbo_wert", "boost_abend_ende",
        "boost_morgen_ende")),
}


def gruppe_von(feld: str) -> str:
    for name, (_, felder) in GRUPPEN.items():
        if feld in felder:
            return name
    return "zuteilung"


def gruppiert(typ: LastTyp) -> list[tuple[str, bool, list[Feld]]]:
    """Die Felder eines Typs nach Abschnitten: [(name, zugeklappt, felder)]."""
    aus: list[tuple[str, bool, list[Feld]]] = []
    for name, (zu, _) in GRUPPEN.items():
        felder = [f for f in typ.felder if gruppe_von(f.schluessel) == name]
        if felder:
            aus.append((name, zu, felder))
    return aus


def verschachteln(typ: LastTyp, daten: Mapping[str, Any]) -> dict[str, Any]:
    """Flache Felddaten -> Formulardaten mit Abschnitten (für Tests/Werkzeuge)."""
    aus: dict[str, Any] = {k: v for k, v in daten.items()
                           if k not in {f.schluessel for f in typ.felder}}
    for name, _, felder in gruppiert(typ):
        # Auch leere Abschnitte mitschicken – das Frontend tut es ebenso,
        # und ein Abschnitt ist im Schema Pflicht.
        aus[name] = {f.schluessel: daten[f.schluessel] for f in felder if f.schluessel in daten}
    return aus


def regler_standard(typ: LastTyp, regler: Regler) -> Any:
    """Startwert eines eigenen Reglers: erst Typ, dann Regler."""
    return typ.standardwerte.get(regler.schluessel, regler.standard)


def standardwert(typ: LastTyp, feld: Feld) -> Any:
    """Vorbelegung eines Felds: erst Typ, dann Feld."""
    return typ.standardwerte.get(feld.schluessel, feld.standard)


# ---- Kennung und entity_ids -----------------------------------------------
#
# Die Kennung (z. B. "wallbox", "klima_wohnzimmer") bestimmt die entity_ids.
# So bekommen die Lasten dieselben IDs wie die AppDaemon-Sensoren
# (sensor.brain_<name>) und Dashboard/Hands merken den Umstieg nicht.

KENNUNG_MUSTER = re.compile(r"^[a-z][a-z0-9_]{0,39}$")

# Entities des Hauptgeräts.
HAUPT_IDS: dict[str, str] = {
    "status": "sensor.brain_status",
    "aktiv": "switch.brain_aktiv",
    "eingaenge": "binary_sensor.brain_eingaenge_fehlen",
    # Nur angelegt, wenn es eine Klima-Last gibt
    "klima_betriebsart": "select.brain_klima_betriebsart",
    # Tagesbilanz (seit 0.10.0, prognose.py)
    **{s: f"sensor.brain_{s}" for s in (
        "spielraum_heute", "pv_rest_heute", "verbrauch_bis_pv_ende", "akku_fehlt",
        "akku_voll_um", "pv_prognose_morgen", "pv_vertrauen", "pv_verfahren",
        # PV-Prognose heute, Verbleibende Energie, Treffer (seit 1.0.0)
        "pv_prognose_heute", "verbleibende_energie", "pv_treffer_gestern",
        "pv_treffer_schnitt",
        # PV-Prognose Tag 3 bis 7, roh (seit 1.0.1)
        "pv_prognose_tag_3", "pv_prognose_tag_4", "pv_prognose_tag_5",
        "pv_prognose_tag_6", "pv_prognose_tag_7",
        "pv_fehler", "verbrauch_gelernt", "pv_kalibriertage",
        # Dynamischer MinSOC (seit 0.7.0)
        "minsoc_budget", "minsoc_reserve",
        # Grundverbrauch, eigene Rechnung statt Template-Helfer (seit 0.9.0)
        "grundverbrauch", "ueberschuss", "bezug", "tagesmax", "pv_leistung",
        "hausverbrauch")},
    # Globale Regler (seit 0.9.0)
    **{r.schluessel: f"{'switch' if r.art == REGLER_SCHALTER else 'number'}.brain_{r.schluessel}"
       for r in HAUPT_REGLER},
    "minsoc_dynamisch": "switch.brain_minsoc_dynamisch",
    "minsoc_dyn_frei": "binary_sensor.brain_minsoc_dynamisch_frei",
    # Kosten (seit 1.2.0)
    "akku_einkaufspreis": "sensor.brain_akku_einkaufspreis",
    # Autarkie (seit 1.3.0, kosten.py AUTARKIE)
    **{f"{art}_{z}": f"sensor.brain_{art}_{z}"
       for art in ("autarkie", "eigenverbrauch") for z in ("tag", "monat", "jahr")},
    "akku_pv_anteil": "sensor.brain_akku_pv_anteil",
    "energie_verbrauch": "sensor.brain_energie_verbrauch",
    "energie_autark": "sensor.brain_energie_autark",
}

# Zeiträume der Kosten-Sensoren (wie kosten.ZEITRAEUME)
KOSTEN_ZEITRAEUME = ("tag", "monat", "jahr")


def kosten_ids(gruppe: str) -> dict[str, str]:
    """IDs der Kosten-Sensoren einer Gruppe (kosten.ALLE_GRUPPEN), seit 1.2.0.

    {schluessel: entity_id}; der Schlüssel ist zugleich translation_key.
    Netzkosten und Realkosten je Zeitraum, Realkosten seit Beginn,
    Kostenrate."""
    ids = {f"{art}_{gruppe}_{z}": f"sensor.brain_{art}_{gruppe}_{z}"
           for art in ("netzkosten", "realkosten") for z in KOSTEN_ZEITRAEUME}
    ids[f"realkosten_{gruppe}"] = f"sensor.brain_realkosten_{gruppe}"
    ids[f"kostenrate_{gruppe}"] = f"sensor.brain_kostenrate_{gruppe}"
    return ids

# ALTLAST (Phase 1): Das EV-Budget hieß im Altsystem sensor.brain_ev_budget,
# nicht sensor.brain_wallbox_ev_budget. Damit Dashboard und Hands-Automationen
# unverändert weiterlaufen, bekommt die Wallbox mit Kennung "wallbox" diese
# ID. Eine weitere Wallbox bekommt das reguläre Schema. Fällt weg, sobald
# die Konsumenten umgestellt sind (Phase 2, Wallbox).
ALTE_IDS: dict[tuple[str, str], str] = {
    ("wallbox", "ev_budget"): "sensor.brain_ev_budget",
}


def entity_ids(kennung: str, typ: LastTyp) -> dict[str, str]:
    """Alle entity_ids, die eine Last anlegt: {schluessel: entity_id}."""
    ids = {
        "status": f"sensor.brain_{kennung}",
        "grund": f"sensor.brain_{kennung}_grund",
    }
    if typ.ev_budget:
        ids["ev_budget"] = f"sensor.brain_{kennung}_ev_budget"
        ids["vorschau_phasen"] = f"sensor.brain_{kennung}_vorschau_phasen"
        ids["vorschau_ampere"] = f"sensor.brain_{kennung}_vorschau_ampere"
    ids["prioritaet"] = f"number.brain_{kennung}_prioritaet"
    for r in alle_regler(typ):
        domain = {REGLER_AUSWAHL: "select", REGLER_SCHALTER: "switch"}.get(r.art, "number")
        ids[r.schluessel] = f"{domain}.brain_{kennung}_{r.schluessel}"
    if typ.aktor == "wallbox":
        ids["lademerker"] = f"sensor.brain_{kennung}_lademerker"
        for s in WALLBOX_SENSOREN:
            ids[s] = f"sensor.brain_{kennung}_{s}"
        ids["spaetschicht"] = f"binary_sensor.brain_{kennung}_spaetschicht"
        ids["soc_geschaetzt"] = f"binary_sensor.brain_{kennung}_soc_geschaetzt"
        ids["einstecken"] = f"binary_sensor.brain_{kennung}_einstecken"
        # Ladekosten (seit 1.2.0, kosten.py)
        ids["ladekosten"] = f"sensor.brain_{kennung}_ladekosten"
        ids["letzte_ladung"] = f"sensor.brain_{kennung}_letzte_ladung"
    if typ.aktor == "hausakku":
        for s in HAUSAKKU_SENSOREN:
            ids[s] = f"sensor.brain_{kennung}_{s}"
        ids["vollladung_faellig"] = f"binary_sensor.brain_{kennung}_vollladung_faellig"
        ids["laedt"] = f"binary_sensor.brain_{kennung}_laedt"
    if typ.lernt:
        ids["leistung_gelernt"] = f"sensor.brain_{kennung}_leistung_gelernt"
        ids["einschalten_ab"] = f"sensor.brain_{kennung}_einschalten_ab"
    if typ.quota:
        ids["laufzeit_heute"] = f"sensor.brain_{kennung}_laufzeit_heute"
        ids["quota_soll"] = f"sensor.brain_{kennung}_quota_soll"
        ids["quota_fallback"] = f"binary_sensor.brain_{kennung}_quota_fallback"
    for schluessel in ids:
        alt = ALTE_IDS.get((kennung, schluessel))
        if alt:
            ids[schluessel] = alt
    return ids


def kennung_pruefen(kennung: str, typ: LastTyp,
                    andere: Mapping[str, LastTyp]) -> str | None:
    """Fehlerschlüssel oder None.

    ``andere`` = bereits vorhandene Lasten {kennung: typ}. Geprüft wird nicht
    nur die Kennung selbst, sondern ob sich die daraus entstehenden
    entity_ids mit vorhandenen überschneiden – "wallbox_grund" als Kennung
    würde sonst mit dem Grund-Sensor der Last "wallbox" kollidieren.
    """
    if not KENNUNG_MUSTER.match(kennung):
        return "kennung_ungueltig"
    if kennung in andere:
        return "kennung_vergeben"
    belegt = set(HAUPT_IDS.values())
    for k, t in andere.items():
        belegt |= set(entity_ids(k, t).values())
    if belegt & set(entity_ids(kennung, typ).values()):
        return "kennung_kollision"
    return None


def last_pruefen(typ: LastTyp, daten: Mapping[str, Any],
                 kennung: str) -> dict[str, str]:
    """Pflichtfelder und Selbstbezug prüfen. {feld: fehlerschluessel}."""
    fehler: dict[str, str] = {}
    for f in typ.felder:
        wert = daten.get(f.schluessel)
        if f.pflicht and f.art != ART_BOOL and wert in (None, ""):
            fehler[f.schluessel] = "pflichtfeld"
    if daten.get("voraussetzung") == kennung:
        fehler["voraussetzung"] = "selbstbezug"
    return fehler
