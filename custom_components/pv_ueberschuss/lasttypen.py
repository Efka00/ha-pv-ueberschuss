"""Lasttypen: welche Felder eine Last hat und welche Entities sie bekommt.

Version 0.5.0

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


EIGENE_REGLER: tuple[Regler, ...] = (
    Regler("modus", REGLER_AUSWAHL, "modus", "Aus", optionen=MODI),
    Regler("einschalten_ab", REGLER_ZAHL, "ein", 500, einheit="W"),
    Regler("abwerfen_ab", REGLER_ZAHL, "aus", 300, einheit="W"),
    Regler("minsoc", REGLER_ZAHL, "minsoc", 50, maximum=100, schritt=1,
           einheit="%"),
)

# Wallbox: Modus und Schwellen als Entities. MinSOC (Gate Hausakku) schreibt
# der Schicht-Planer – bleibt Helfer (entschieden 05.12.2026).
# Modus einheitlich wie bei allen Lasten (05.12.2026). Die alte Lade-
# einstellung war nur eine Krücke für die Automation: "Manuell" setzte das
# Regime fürs Vollladen, das ist jetzt ein Vorrang in wallbox.py.
WALLBOX_REGLER: tuple[Regler, ...] = (
    Regler("modus", REGLER_AUSWAHL, "modus", "Automatik", optionen=MODI,
           alt_zuordnung={"PV": "Automatik", "Min+PV": "Automatik",
                          "Manuell": "Automatik", "Off": "Aus"}),
) + tuple(r for r in EIGENE_REGLER if r.schluessel in ("einschalten_ab", "abwerfen_ab"))

# Bedienwert der Spätschicht (PVmitSpeicher): Hausakku-Grenze
WALLBOX_ZUSATZ: tuple[Regler, ...] = (
    Regler("minsoc_speicher", REGLER_ZAHL, "", 35, maximum=100, schritt=1,
           einheit="%", alt_entity="input_number.ev1_minsoc_byd_mit_speicher"),
)

# Boost der Pool-Wärmepumpe: heizt unabhängig von Modus und Freigabe bis
# zur Endzeit (Flow), dann schaltet er sich selbst aus.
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


# ---- Zusätzliche Felder der Wallbox ---------------------------------------

WALLBOX: tuple[Feld, ...] = (
    # Auto gesteckt? Sonst "Auto abgesteckt", gesperrt.
    Feld("steckt", ART_ENTITY, ("binary_sensor",)),
    # Gierig: reserviert ev_headroom, verdrängt niederpriore Lasten.
    Feld("gierig", ART_BOOL, standard=True),
    # Gewollte Akku-Entladung fürs Auto in der Spätschicht (PVmitSpeicher).
    Feld("speicher_offset", ART_ENTITY, _ZAHL, pflicht=False),
)

# Wallbox-Helfer, die die Planung schreibt (bleiben Helfer, s. o.)
WALLBOX_HELFER: tuple[Feld, ...] = (
    # Hausakku-Gate fürs PV-Laden (MinSOC BYD, vom Planer dynamisch)
    Feld("minsoc", ART_ENTITY, _ZAHL),
    Feld("minsoc_ev", ART_ENTITY, _ZAHL),        # Netz-Boden des Autos
    Feld("maxsoc_ev", ART_ENTITY, _ZAHL),        # PV-Decke des Autos
    Feld("vollladen", ART_ENTITY, ("input_boolean", "switch"), pflicht=False),
    Feld("spaetschicht", ART_ENTITY, ("input_boolean", "switch"), pflicht=False),
)

# go-e Charger (MQTT-Integration): die Integration ist einziger Besitzer.
# Ersetzt ev1_charging, Ampere- und Phasen-Automation (05.12.2026).
GOE: tuple[Feld, ...] = (
    Feld("frc", ART_ENTITY, ("select",)),        # Laden erzwingen/verhindern
    Feld("psm", ART_ENTITY, ("select",)),        # 1-/3-phasig
    Feld("amp", ART_ENTITY, ("number",)),        # Ladestrom
    Feld("acs", ART_ENTITY, ("switch",)),        # Zugangskontrolle
    Feld("auto_status", ART_ENTITY, ("sensor",)),  # "Charging", "Complete", ...
    Feld("soc_auto", ART_ENTITY, ("sensor",)),   # SOC des Autos (effektiv)
    # Akku-Inhalt + restliche PV-Prognose heute (kWh), für die Spätschicht
    Feld("restenergie", ART_ENTITY, ("sensor",), pflicht=False),
    # Hausakku beim Netz-Pflichtladen sperren (Kostal "min home consumption")
    Feld("akku_sperre", ART_ENTITY, ("number",), pflicht=False),
    Feld("akku_sperre_laden", ART_ZAHL, standard=15000, minimum=0, maximum=40000,
         schritt=50, einheit="W"),
    Feld("akku_sperre_normal", ART_ZAHL, standard=50, minimum=0, maximum=40000,
         schritt=50, einheit="W"),
    # Täglich Manuell -> Automatik (wie bei den anderen Lasten)
    _RESET,
    # Hysterese der Phasenumschaltung: Vorschau muss so lange stehen
    Feld("phasen_hysterese", ART_ZAHL, standard=120, minimum=0, maximum=1800,
         schritt=10, einheit="s"),
)

# ---- Die Typen ------------------------------------------------------------
#
# Neuen Typ hinzufügen: Eintrag hier + Texte in strings.json und
# translations/*.json (config_subentries.last.step.*.data und selector.lasttyp).

LASTTYPEN: dict[str, LastTyp] = {
    t.schluessel: t
    for t in (
        LastTyp("generisch", HELFER_REGLER + GEMEINSAM),
        # Phase 2: schalten selbst, eigene Regler. Standardwerte = Helfer-
        # stand vom 04.12.2026.
        LastTyp(
            "pool_pumpe",
            POOL_PUMPE + GEMEINSAM,
            {"nominal_w": 200, "min_laufzeit": 10, "einschalten_ab": 200,
             "abwerfen_ab": 200, "minsoc": 30},
            aktor="pool_pumpe", eigene_regler=EIGENE_REGLER, geraet_feld="schalter",
            quota=True,
        ),
        LastTyp(
            "pool_waermepumpe",
            POOL_WP + GEMEINSAM,
            {"nominal_w": 1400, "min_laufzeit": 30, "min_pause": 10,
             "einschalten_ab": 1400, "abwerfen_ab": 450, "minsoc": 48},
            aktor="waermepumpe", eigene_regler=EIGENE_REGLER, geraet_feld="schalter",
            zusatz_regler=BOOST_REGLER,
        ),
        LastTyp(
            "klima",
            KLIMA + GEMEINSAM,
            {"nominal_w": 500, "min_laufzeit": 10, "einschalten_ab": 600,
             "abwerfen_ab": 450, "minsoc": 60, "startzeit": "08:00:00",
             "min_tagesmax": 23},
            aktor="klima", eigene_regler=EIGENE_REGLER, geraet_feld="klima",
        ),
        LastTyp(
            "entfeuchter",
            SCHALTER + GEMEINSAM,
            {"nominal_w": 300, "einschalten_ab": 350, "abwerfen_ab": 200,
             "minsoc": 80},
            aktor="schalter", eigene_regler=EIGENE_REGLER, geraet_feld="schalter",
        ),
        LastTyp(
            "wallbox",
            WALLBOX_HELFER + GOE + GEMEINSAM + WALLBOX,
            {"nominal_w": 11000, "abwurf_verzoegerung": 600,
             "einschalten_ab": 1200, "abwerfen_ab": 550},
            aktor="wallbox", ev_budget=True, geraet_feld="frc",
            eigene_regler=WALLBOX_REGLER, zusatz_regler=WALLBOX_ZUSATZ,
        ),
    )
}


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
        "schalter", "klima", "nur_kuehlen", "frc", "psm", "amp", "acs",
        "auto_status", "steckt", "soc_auto", "freigabe", "leistung", "nominal_w")),
    "zuteilung": (False, (
        "modus", "modus_an", "ein", "aus", "minsoc", "voraussetzung", "gierig",
        "abwurf_verzoegerung", "startzeit", "min_tagesmax")),
    "schutz": (True, (
        "min_laufzeit", "min_pause", "reset_zeit", "abschaltzeit", "zwangslauf",
        "pumpe", "phasen_hysterese")),
    "auto": (True, (
        "minsoc_ev", "maxsoc_ev", "vollladen", "spaetschicht", "restenergie",
        "speicher_offset")),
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
        teil = {f.schluessel: daten[f.schluessel] for f in felder if f.schluessel in daten}
        if teil:
            aus[name] = teil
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
}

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
