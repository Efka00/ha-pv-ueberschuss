"""Lasttypen: welche Felder eine Last hat und welche Entities sie bekommt.

Version 0.2.0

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
    # Modus, Schwellen und MinSOC als eigene Entities statt Helfer
    eigene_regler: bool = False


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
    Feld("startzeit", ART_ENTITY, ("input_datetime",), pflicht=False),
    Feld("min_tagesmax", ART_ENTITY, _ZAHL, pflicht=False),
)

# Lasten, die die Integration selbst schaltet (Aktor "schalter"). Ersetzt
# die Hands-Automation: Mindestlaufzeit/-pause gegen Takten, Hand-Erkennung
# (Schalten von Hand -> Modus Manuell) und täglicher Reset Manuell ->
# Automatik. Selten geändert, daher im Flow, nicht als Entity.
SCHALTER: tuple[Feld, ...] = (
    Feld("schalter", ART_ENTITY, ("switch",)),
    Feld("min_laufzeit", ART_ZAHL, standard=5, minimum=0, maximum=120,
         schritt=1, einheit="min"),
    Feld("min_pause", ART_ZAHL, standard=5, minimum=0, maximum=120,
         schritt=1, einheit="min"),
    Feld("reset_zeit", ART_ZEIT, standard="00:06:00"),
)


# ---- Eigene Regler (Entities statt Helfer) --------------------------------
#
# Für Typen mit ``eigene_regler``. Werte liegen im Speicher des Brains; beim
# ersten Start übernimmt jeder Regler den Wert des Helfers, den der alte
# Subentry unter ``alt_feld`` nennt (Umstieg ohne Abtippen).

REGLER_ZAHL = "zahl"
REGLER_AUSWAHL = "auswahl"

MODI = ("Automatik", "Manuell", "Aus")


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


EIGENE_REGLER: tuple[Regler, ...] = (
    Regler("modus", REGLER_AUSWAHL, "modus", "Aus", optionen=MODI),
    Regler("einschalten_ab", REGLER_ZAHL, "ein", 500, einheit="W"),
    Regler("abwerfen_ab", REGLER_ZAHL, "aus", 300, einheit="W"),
    Regler("minsoc", REGLER_ZAHL, "minsoc", 50, maximum=100, schritt=1,
           einheit="%"),
)

# ---- Zusätzliche Felder der Wallbox ---------------------------------------

WALLBOX: tuple[Feld, ...] = (
    # Auto gesteckt? Sonst "Auto abgesteckt", gesperrt.
    Feld("steckt", ART_ENTITY, ("binary_sensor",)),
    # Gierig: reserviert ev_headroom, verdrängt niederpriore Lasten.
    Feld("gierig", ART_BOOL, standard=True),
    # Spätschicht-Offset (PVmitSpeicher). Im Altsystem global verdrahtet,
    # gehört aber zum Auto: eine zweite Wallbox hat ihren eigenen Merker.
    Feld("lademerker", ART_ENTITY, ("input_select", "select"), pflicht=False),
    Feld("lademerker_speicher", ART_TEXT, pflicht=False,
         standard="PVmitSpeicher"),
    Feld("speicher_offset", ART_ENTITY, _ZAHL, pflicht=False),
)

# ---- Die Typen ------------------------------------------------------------
#
# Neuen Typ hinzufügen: Eintrag hier + Texte in strings.json und
# translations/*.json (config_subentries.last.step.*.data und selector.lasttyp).

LASTTYPEN: dict[str, LastTyp] = {
    t.schluessel: t
    for t in (
        LastTyp("generisch", HELFER_REGLER + GEMEINSAM),
        LastTyp("pool_pumpe", HELFER_REGLER + GEMEINSAM, {"nominal_w": 200}),
        LastTyp("pool_waermepumpe", HELFER_REGLER + GEMEINSAM, {"nominal_w": 1400}),
        LastTyp("klima", HELFER_REGLER + GEMEINSAM, {"nominal_w": 500}),
        # Phase 2: schaltet selbst, eigene Regler. Standardwerte = Helfer-
        # stand vom 04.12.2026 (350 W / 200 W / 80 %).
        LastTyp(
            "entfeuchter",
            SCHALTER + GEMEINSAM,
            {"nominal_w": 300, "einschalten_ab": 350, "abwerfen_ab": 200,
             "minsoc": 80},
            aktor="schalter",
            eigene_regler=True,
        ),
        LastTyp(
            "wallbox",
            HELFER_REGLER + GEMEINSAM + WALLBOX,
            {"nominal_w": 11000, "modus_an": "PV", "abwurf_verzoegerung": 600},
            ev_budget=True,
        ),
    )
}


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
    if typ.eigene_regler:
        for r in EIGENE_REGLER:
            domain = "select" if r.art == REGLER_AUSWAHL else "number"
            ids[r.schluessel] = f"{domain}.brain_{kennung}_{r.schluessel}"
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
