"""Ladesteuerung der Wallbox (go-e) – rein, ohne Home Assistant.

Version 0.7.0

Changelog:
    0.1.0  2026-12-05  Port von automation.ev1_charging (Zustandsautomat
                       über den Lademerker), automation.ev1_pv_laden_1_
                       phasig_dynamisch (Ampere) und automation.ev_phasen-
                       umschaltung_1_3_timer (Phasen). Verhalten gleich, nur
                       ohne Automationen.
    0.2.0  2026-12-05  Einheitliche Modi wie bei allen Lasten (Automatik,
                       Manuell, Aus, Deaktiviert) statt der Ladeeinstellung
                       Off/PV/Min+PV/Manuell. Vollladen ist ein Vorrang:
                       lädt voll, ohne MinSOC/MaxSOC anzufassen; Ausstecken
                       setzt es zurück (früher Regime-Automation). Ebenso
                       endet es, wenn das Auto voll ist.
    0.3.0  2026-12-05  Akku-Schutz als feste Regel (akku_soll): Der Hausakku
                       ist gesperrt, sobald das Auto lädt – außer beim PV-
                       Laden in Automatik. Anlass: Laden per App am 05.12.
                       um 10:48 zog den Akku von 51 auf 10 % leer, weil die
                       Sperre nur im Zweig "MinSOC nicht erreicht" gesetzt
                       wurde.
    0.4.0  2026-12-12  einstecken_noetig: Auto steckt nicht, die nächste
                       Nacht würde aber laden (SOC unter dem Ziel). Anlass:
                       Nacht 11./12.12. – Plan stand auf 70 %, das Auto
                       hatte 35 %, war aber nicht eingesteckt.
    0.5.0  2026-12-14  Netz-Limit: ampere_netzlimit() – höchster Ladestrom,
                       bei dem der Netzbezug unter dem Limit bleibt
                       (Hauptsicherung 3×35 A, zwei Autos + Kochfeld).
    0.6.0  2026-12-17  Vorbereitet für eine zweite Wallbox an derselben
                       Leitung (Martin: zweite go-e am selben 2,5-mm²-Kabel,
                       16-A-Sicherung, Phasen gedreht): leitung_verteilen /
                       leitung_grenze teilen 16 A je Phase fair auf, und
                       akku_soll_gesamt sperrt den Hausakku, sobald EINE
                       Wallbox es verlangt. Die Ampere über 6 A teilen sich
                       nach Ladebedarf (LeitungsBox.gewicht).
    0.7.0  2026-12-18  go-e MQTT 0.26 UND ab 1.0 (Update auf 3.1.0 geplant):
                       Ab 1.0.0 liefern Selects und Status kleingeschriebene
                       Kennungen ("charge", "one_phase", "charging") statt
                       englischer Klartexte ("Charge", "Force single phase",
                       "Charging"). Intern gelten jetzt die neuen Kennungen;
                       ``goe_wert`` bildet beide Schreibweisen darauf ab,
                       ``goe_option`` sucht beim Schreiben die Option, die
                       die Entity gerade anbietet. So ist egal, ob erst der
                       Brain oder erst die go-e-Integration aktualisiert wird.

GO-E: ZWEI SCHREIBWEISEN (seit 0.7.0)
    Die go-e-MQTT-Integration (syssi/homeassistant-goecharger-mqtt) hat mit
    1.0.0 ihre Optionswerte umgestellt:
        frc     "Charge" / "Don't charge" / "Neutral"  ->  charge / dont_charge / neutral
        psm     "Force single phase" / "Force three phases" / "Auto"
                                                       ->  one_phase / three_phases / auto
        car     "Charging" / "Complete" / ...          ->  charging / complete / idle /
                                                           wait_for_car / error / unknown_error
    Gerechnet wird nur mit den neuen Kennungen (Konstanten unten). Gelesen
    wird über ``goe_wert`` (alt UND neu -> Kennung), geschrieben über
    ``goe_option`` (Kennung -> die Option aus der aktuellen Liste der Entity).
    WARUM nicht einfach umstellen: Brain und go-e kommen als getrennte
    Updates. Wer nur eins einspielt, darf die Wallbox nicht verlieren.

GEMEINSAME LEITUNG (seit 0.6.0)
    Zwei Wallboxen an einer 16-A-Leitung dürfen zusammen je Phase nicht mehr
    als 16 A ziehen. Dreiphasig belegt eine Box L1–L3, einphasig nur ihre
    Phase (Feld phase_einphasig; die zweite Box hängt mit gedrehten Phasen
    an L2). Verteilt wird fair (Martin 17.12.: nachts "8 A für beide"):
    jede ladende Box zuerst 6 A (sonst kann sie nicht laden), dann reihum
    je 1 A, bis ihr Wunsch erfüllt oder eine ihrer Phasen voll ist. Die Box
    mit Vorrang steht in der Reihe vorn – ein ungerades Ampere bekommt sie.
    Seit 1.1.0 nach Ladebedarf gewichtet (Martin 17.12.: "der weniger hat,
    bekommt entsprechend mehr"): Die Ampere über 6 A gehen im Verhältnis
    des Bedarfs bis MaxSOC (Höchstzahlverfahren). Gleicher Bedarf:
    Beispiele bei 16 A: beide dreiphasig 16 A gewünscht -> 8/8; Box 1
    dreiphasig, Box 2 einphasig auf L2 -> 8/8, Box 1 nutzt L1/L3 dann nur
    zur Hälfte; will Box 2 nur 6 A, bekommt Box 1 10 A.
    NIE ÜBERLASTEN: Eine Box geht nur so weit hoch, wie die Leitung neben dem
    hergibt, was die anderen GERADE eingestellt haben (leitung_grenze).
    Wer herunter muss, regelt sofort (aktor: leitung_freimachen); wer
    hinauf darf, folgt im nächsten Takt.

MODI (entschieden 05.12.2026)
    Automatik    PV-Laden und Netz-Pflichtladen (früher Ladeeinstellung "PV")
    Manuell      Integration fasst die go-e nicht an (Laden per App), bis
                 zum täglichen Reset
    Aus          nicht laden, auch kein Pflichtladen – stoppt aktiv
    Deaktiviert  komplett raus, auch kein Standby

VOLLLADEN (Vorrang, nur in Automatik)
    Statt dass die Regime-Automation MinSOC/MaxSOC auf 100/110 umschreibt
    (und morgens zurückschreiben muss), gilt hier für die Dauer des
    Vollladens MinSOC 100 und MaxSOC 110: Netz-Pflichtladen, bis das Auto
    selbst aufhört. Die eingestellten Werte bleiben unberührt.
    Vollladen endet (und schaltet sich aus), wenn das Auto voll ist oder
    ausgesteckt wird. "Voll" = Ladestand 100 % ODER die go-e meldet
    "complete" (alt "Complete"), NACHDEM in diesem Vollladen schon geladen
    wurde. Nur "complete" reicht nicht: Das meldet die go-e auch bei einem gesteckten
    Auto, das nie geladen hat (beobachtet 05.12.2026).

AKKU-SCHUTZ (seit 0.3.0, entschieden 05.12.2026)
    "Der Speicher darf nie ins Auto entladen" – ausgenommen PV-Laden: Dort
    ist die Ladeleistung klein und ein kurzer Akku-Anteil bei einer Wolke
    gewollt (bis der Abwurf greift); PVmitSpeicher entlädt ohnehin bewusst.
    Früher hing die Sperre an den Befehlen der Zweige. Lud das Auto, ohne
    dass ein Zweig es angestoßen hatte (App, Karte, Manuell), blieb sie aus.
    Jetzt ist sie eine REGEL über den Zustand (akku_soll), die der Aktor in
    jedem Zyklus prüft – auch bei "Brain aktiv" aus, wie ein Geräteschutz.

WARUM REIN
    Die Wallbox-Logik ist die verzweigteste im Haus (Netz-Pflichtladen,
    MaxSOC, Vollladen, PV, Spätschicht). Als reine Funktionen lässt sich
    jeder Zweig ohne HA testen. aktor.WallboxAktor liest nur die Eingänge,
    ruft ``entscheiden`` auf und führt die Befehle aus.

LADEMERKER (Zustand, übernommen)
    AutoAus       Auto ab, Laden fertig (MaxSOC/MinSOC erreicht) oder Standby
    MinSOC        Netz-Pflichtladen bis MinSOC_EV (16 A, 3-phasig, Hausakku
                  gesperrt, damit er nicht ins Auto entlädt)
    PVstart       PV-Laden (1-phasig, Ampere folgt dem EV-Budget)
    PVmitSpeicher PV-Laden mit gewollter Akku-Entladung (Spätschicht)
    PVstop        PV-Laden gestoppt, Freigabe weg

REIHENFOLGE = REIHENFOLGE DER AUTOMATION
    ev1_charging war ein ``choose``: Der erste passende Zweig gewinnt. Genau
    so hier (``entscheiden`` geht die Zweige der Reihe nach durch).
    Einzige Änderung: Die PV-Freigabe (früher input_boolean.pv_vorhanden_
    ev1, ein eigener Zweig) wird VOR den Zweigen nachgeführt
    (``pv_freigabe``). Früher kam der PV-Start dadurch erst im nächsten
    Lauf, hier im selben – gleiches Ergebnis, nur früher.

FEHLWERTE (wie die numeric_state-Bedingungen der Automation)
    Fehlt ein Wert (None), ist "liegt unter" UND "liegt über" falsch. Daraus
    folgt dieselbe sichere Richtung wie bisher: SOC des Autos unbekannt ->
    kein Laden, laufendes Netz-Pflichtladen stoppt (Zweig 1: "nicht unter
    MinSOC" ist dann wahr).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

AUTOMATIK, MANUELL, AUS, DEAKTIVIERT = "Automatik", "Manuell", "Aus", "Deaktiviert"
VOLL_MINSOC, VOLL_MAXSOC = 100.0, 110.0

AUTOAUS, MINSOC, PVSTART, PVMITSPEICHER, PVSTOP = (
    "AutoAus", "MinSOC", "PVstart", "PVmitSpeicher", "PVstop")
MERKER = (PVSTART, PVMITSPEICHER, PVSTOP, AUTOAUS, MINSOC)
PV_MERKER = (PVSTART, PVMITSPEICHER)

# Optionswerte der go-e als interne Kennungen = Schreibweise der go-e-MQTT-
# Integration ab 1.0.0 (siehe GO-E: ZWEI SCHREIBWEISEN). Bis 0.7.0 standen
# hier die Klartexte von 0.26 ("Charge", "Force single phase", "Charging").
LADEN, NICHT_LADEN, NEUTRAL = "charge", "dont_charge", "neutral"
EINPHASIG, DREIPHASIG, PHASEN_AUTO = "one_phase", "three_phases", "auto"
STATUS_LAEDT = "charging"
STATUS_FERTIG = "complete"

# Klartexte der go-e-MQTT-Integration bis 0.26 -> Kennung. Nur die Werte,
# die sich nicht schon durch Kleinschreiben ergeben ("Idle" -> "idle").
GOE_ALT: dict[str, str] = {
    "Charge": LADEN,
    "Don't charge": NICHT_LADEN,
    "Neutral": NEUTRAL,
    "Force single phase": EINPHASIG,
    "Force three phases": DREIPHASIG,
    "Auto": PHASEN_AUTO,
    "Charging": STATUS_LAEDT,
    "Complete": STATUS_FERTIG,
}


def goe_wert(wert: str | None) -> str | None:
    """Ein go-e-Wert (alte oder neue Schreibweise) als interne Kennung.

    Bekannte Klartexte über GOE_ALT, sonst kleingeschrieben mit "_" statt
    Leerzeichen und ohne Apostroph ("Don't charge" -> "dont_charge"). Die
    neuen Kennungen bleiben dabei, wie sie sind. None bleibt None."""
    if wert is None:
        return None
    if wert in GOE_ALT:
        return GOE_ALT[wert]
    return wert.strip().lower().replace("'", "").replace(" ", "_")


def goe_option(kennung: str, optionen: list[str] | tuple[str, ...] | None) -> str | None:
    """Die Option, die die Entity für eine Kennung gerade anbietet.

    ``optionen`` = Attribut ``options`` des Select-States. Bietet die
    Entity "Charge" an (alte Integration), kommt "Charge" zurück, bietet sie
    "charge" an, "charge". Nichts passt (oder keine Liste): None – dann
    schickt der Aktor keinen Befehl (er weiß nicht, was die go-e versteht)."""
    for option in optionen or ():
        if isinstance(option, str) and goe_wert(option) == kennung:
            return option
    return None

AMPERE_MIN, AMPERE_MAX = 6, 16
VOLT = 230


def _unter(wert: float | None, grenze: float | None) -> bool:
    return wert is not None and grenze is not None and wert < grenze


def _ueber(wert: float | None, grenze: float | None) -> bool:
    return wert is not None and grenze is not None and wert > grenze


@dataclass(frozen=True)
class Eingang:
    """Alles, was ev1_charging gelesen hat. None = fehlt."""

    merker: str
    pv_frei: bool                   # gehaltene PV-Freigabe (pv_vorhanden_ev1)
    brain_frei: bool                # Entscheidung des Brains
    gesteckt: bool | None           # binary_sensor ..._car
    laedt: bool                     # sensor ..._car == charging (alt "Charging")
    soc: float | None               # SOC des Autos (effektiv, mit Schätzung)
    minsoc_ev: float | None
    maxsoc_ev: float | None
    vollladen: bool
    modus: str                      # Automatik / Manuell / Aus / Deaktiviert
    akku_soc: float | None          # Hausakku
    minsoc_akku: float | None       # MinSOC BYD (Gate fürs PV-Laden)
    minsoc_akku_speicher: float | None   # MinSOC BYD mit Speicher
    spaetschicht: bool
    restenergie: float | None       # verbleibende Akku-Energie (kWh)
    ueberschuss: float | None       # pv_reserve_total
    einschalten_ab: float | None    # PowerOn
    # Vollladen: Auto hat aufgehört (Complete nach Laden), siehe oben
    voll_fertig: bool = False


@dataclass
class Plan:
    """Ergebnis: neuer Merker und Befehle in Reihenfolge.

    Befehle: ("frc", wert) | ("psm", wert) | ("amp", A) | ("acs", bool) |
    ("akku", "laden"/"normal") | ("vollladen", False)
    """

    zweig: str
    merker: str
    befehle: list[tuple[str, object]] = field(default_factory=list)


def pv_freigabe(e: Eingang) -> bool:
    """Zweige "Helfer setzen" / "Helfer zurücksetzen" von ev1_charging.

    Die PV-Freigabe folgt dem Brain – bleibt aber in PVmitSpeicher stehen
    (sonst bräche das gewollte Laden aus dem Akku ab, sobald der Brain
    mangels Überschuss sperrt).
    """
    if e.brain_frei and not e.pv_frei:
        return True
    if e.pv_frei and e.merker != PVMITSPEICHER:
        if not e.brain_frei:
            return False
        if _unter(e.ueberschuss, e.einschalten_ab) and e.gesteckt is False:
            return False
    return e.pv_frei


def entscheiden(e: Eingang, ausgesteckt_jetzt: bool = False) -> Plan | None:
    """Ein Durchlauf von ev1_charging. None = kein Zweig passt."""
    stopp = [("frc", NICHT_LADEN), ("acs", True), ("amp", AMPERE_MAX), ("akku", "normal")]

    # Modi: Manuell und Deaktiviert fassen nichts an
    if e.modus in (MANUELL, DEAKTIVIERT):
        return None
    if e.modus == AUS:
        if e.merker != AUTOAUS or e.laedt:
            return Plan("Modus Aus", AUTOAUS, stopp)
        return None

    # Vollladen fertig: Auto voll -> stoppen und Vollladen ausschalten
    if e.vollladen and (e.voll_fertig or (e.soc is not None and e.soc >= VOLL_MINSOC)):
        return Plan("Vollladen fertig", AUTOAUS, stopp + [("vollladen", False)])

    # Vollladen hat Vorrang vor den eingestellten Grenzen
    if e.vollladen:
        e = replace(e, minsoc_ev=VOLL_MINSOC, maxsoc_ev=VOLL_MAXSOC)

    # 1) Netz-Pflichtladen am MinSOC-Boden beenden (unabhängig vom Auslöser)
    if (e.merker == MINSOC and e.laedt and not e.vollladen
            and not _unter(e.soc, e.minsoc_ev)):
        return Plan("MinSOC erreicht", AUTOAUS, stopp)

    # 2) MaxSOC erreicht
    if e.laedt and _ueber(e.soc, e.maxsoc_ev):
        return Plan("MaxSOC erreicht", AUTOAUS, stopp)

    # 3) Unter MinSOC (oder Vollladen): Netz-Pflichtladen
    if (e.gesteckt and _unter(e.soc, e.maxsoc_ev)
            and (_unter(e.soc, e.minsoc_ev) or e.vollladen)
            and e.merker != MINSOC):
        return Plan("MinSOC nicht erreicht", MINSOC, [
            ("psm", DREIPHASIG), ("acs", False), ("frc", LADEN),
            ("amp", AMPERE_MAX), ("akku", "laden")])

    # 4) PV-Laden stoppen, Freigabe weg
    if e.gesteckt and e.laedt and e.merker == PVSTART and not e.pv_frei:
        return Plan("PV stoppen", PVSTOP, stopp + [("psm", DREIPHASIG)])

    # 5) PV-Laden starten
    if (e.gesteckt and e.pv_frei and _unter(e.soc, e.maxsoc_ev)
            and not (e.merker in PV_MERKER or _unter(e.soc, e.minsoc_ev))
            and (_ueber(e.akku_soc, e.minsoc_akku)
                 or (_ueber(e.restenergie, 31) and e.spaetschicht))):
        return Plan("PV laden", PVSTART, [
            ("psm", EINPHASIG), ("acs", False), ("amp", AMPERE_MIN),
            ("frc", LADEN), ("akku", "normal")])

    # 6) Standby: Auto ab (setzt auch Vollladen zurück)
    if ausgesteckt_jetzt or (e.gesteckt is False and (e.merker != AUTOAUS or e.vollladen)):
        befehle: list[tuple[str, object]] = [
            ("acs", True), ("amp", AMPERE_MAX), ("akku", "normal")]
        if e.vollladen:
            befehle.append(("vollladen", False))
        return Plan("Standby", AUTOAUS, befehle)

    # 7) Spätschicht: PVmitSpeicher setzen / zurücknehmen
    if e.laedt:
        if (e.spaetschicht and e.merker == PVSTART and _ueber(e.restenergie, 35)
                and e.akku_soc is not None and e.minsoc_akku_speicher is not None
                and e.akku_soc > e.minsoc_akku_speicher + 10):
            return Plan("PVmitSpeicher setzen", PVMITSPEICHER)
        if e.merker == PVMITSPEICHER and (
                not e.spaetschicht
                or _unter(e.akku_soc, e.minsoc_akku_speicher)
                or _unter(e.restenergie, 25)):
            return Plan("PVmitSpeicher zurücknehmen", PVSTART)
    return None


def akku_soll(merker: str, laedt: bool, modus: str) -> str | None:
    """Soll der Hausakku gesperrt sein? "laden" = Sperre (Kostal min home
    consumption hoch), "normal" = frei, None = nicht anfassen (Deaktiviert).

    Gesperrt, solange das Netz-Pflichtladen läuft (auch kurz bevor das Auto
    "charging" meldet) oder das Auto lädt und es KEIN PV-Laden in Automatik
    ist. In Manuell/Aus zählt ein alter PV-Merker nicht: Dann regelt die
    Integration die Ampere nicht mehr nach dem Überschuss.
    """
    if modus == DEAKTIVIERT:
        return None
    if modus == AUTOMATIK and merker == MINSOC:
        return "laden"
    if laedt and not (modus == AUTOMATIK and merker in PV_MERKER):
        return "laden"
    return "normal"


def einstecken_noetig(gesteckt: bool | None, soc: float | None,
                      ziel: float | None, modus: str | None,
                      brain_aktiv: bool) -> bool | None:
    """Erinnerung "Auto einstecken": an, wenn das Auto NICHT steckt und die
    nächste Nacht laden würde, weil der SOC unter ``ziel`` liegt.

    ``ziel`` ist der MinSOC, den das nächste Nachtfenster hätte (Tages-
    MinSOC, Nachtziel, Octopus, Vollladen – siehe WallboxAktor).

    Aus, wenn ohnehin nichts geladen würde: Modus Aus/Deaktiviert oder
    Brain aus. Manuell zählt mit: Der tägliche Reset (00:06) stellt vor
    dem Nachtladen wieder auf Automatik.
    None (unbekannt), wenn Steck-Zustand oder SOC fehlen – lieber keine
    Erinnerung als eine falsche.
    """
    if gesteckt is True:
        return False
    if not brain_aktiv or modus in (AUS, DEAKTIVIERT):
        return False
    if gesteckt is None or soc is None:
        return None
    if ziel is None:
        return False
    return soc < ziel


# ---- Ampere und Phasen (PV-Laden) --------------------------------------------

def ziel_ampere(budget: float | None, phasen: int | None) -> int:
    """Ampere für die AKTUELLE Phase (Fallstrick "Ampere immer für die
    aktuelle Phase"): volle 1-Phasen-Leistung bis zum Umschalten.
    Fail-safe: Budget oder Phase unbekannt -> 6 A, nie den letzten Wert."""
    if budget is None or budget < 0 or phasen not in (1, 3):
        return AMPERE_MIN
    return max(AMPERE_MIN, min(AMPERE_MAX, int(budget / (VOLT * phasen))))


def ampere_netzlimit(limit_w: float | None, bezug_w: float | None,
                     wallbox_w: float | None, phasen: int | None) -> int | None:
    """Höchster Ladestrom, bei dem der Netzbezug am Zähler unter dem Limit
    bleibt. None = kein Limit oder Werte fehlen (dann gilt nichts Neues).

    Was die Wallbox gerade zieht, steckt schon im Bezug – es wird
    herausgerechnet: erlaubt = Limit − (Bezug − Wallbox). Gemessen ist nur
    die SUMME, nicht je Phase (der KSEM liefert in HA keine Phasenströme).
    """
    if not limit_w or bezug_w is None or phasen not in (1, 3):
        return None
    erlaubt = limit_w - (bezug_w - (wallbox_w or 0.0))
    return int(erlaubt // (VOLT * phasen))


def akku_soll_gesamt(eigen: str | None, andere: list[str | None]) -> str | None:
    """Entladesperre über alle Wallboxen: gesperrt ("laden"), sobald EINE
    es verlangt – sonst gilt die eigene Regel. Ohne das würde Box 1 beim
    Netzladen sperren und Box 2 (lädt nicht) in jedem Zyklus wieder
    freigeben."""
    if "laden" in (eigen, *andere):
        return "laden"
    return eigen


@dataclass(frozen=True)
class LeitungsBox:
    """Eine Wallbox an der gemeinsamen Leitung."""

    kennung: str
    phasen: tuple[int, ...]   # belegte Phasen: (1, 2, 3) oder z. B. (2,)
    wunsch: int               # gewünschter Strom in A, 0 = lädt nicht
    ist: int                  # gerade eingestellter Strom, 0 = lädt nicht
    gewicht: float = 1.0      # Ladebedarf (logik.bedarf_gewichte); gleich = fair


def belegte_phasen(phasen: int | None, phase_einphasig: int | None) -> tuple[int, ...]:
    """Welche Phasen eine Box belegt (psm 1/3, Feld phase_einphasig)."""
    if phasen == 3:
        return (1, 2, 3)
    if phasen == 1:
        p = int(phase_einphasig or 1)
        return (p,) if p in (1, 2, 3) else (1,)
    return ()


def leitung_verteilen(limit: int, boxen: list[LeitungsBox]) -> dict[str, int]:
    """Fairer Anteil je Box in A (siehe GEMEINSAME LEITUNG). ``boxen`` in
    der Reihenfolge des Vorrangs. 0 = lädt nicht oder passt nicht mehr
    (unter 6 A geht nicht; bei 16 A und zwei Boxen kommt das nicht vor)."""
    rest = {p: limit for p in (1, 2, 3)}
    anteil = {b.kennung: 0 for b in boxen}
    aktiv = []
    for b in boxen:
        if b.wunsch <= 0 or not b.phasen:
            continue
        # Unter 6 A lädt eine go-e nicht: erst jeder Box ihre 6 A
        if all(rest[p] >= AMPERE_MIN for p in b.phasen):
            for p in b.phasen:
                rest[p] -= AMPERE_MIN
            anteil[b.kennung] = AMPERE_MIN
            aktiv.append(b)
    # Den Rest ampereweise: jeweils an die Box, die im Verhältnis zu ihrem
    # Gewicht (Ladebedarf) am wenigsten über 6 A hat (Höchstzahlverfahren).
    # Gleiche Gewichte = reihum, bei Gleichstand der Vorrang.
    while True:
        kandidaten = [b for b in aktiv if anteil[b.kennung] < b.wunsch
                      and all(rest[p] >= 1 for p in b.phasen)]
        if not kandidaten:
            return anteil
        b = max(kandidaten, key=lambda b: max(b.gewicht, 1e-6)
                / (anteil[b.kennung] - AMPERE_MIN + 1))
        for p in b.phasen:
            rest[p] -= 1
        anteil[b.kennung] += 1


def leitung_grenze(limit: int, boxen: list[LeitungsBox], kennung: str) -> int:
    """Höchster Strom, den ``kennung`` JETZT einstellen darf: ihr fairer
    Anteil, aber nicht mehr, als die Leitung neben dem hergibt, was die
    anderen gerade eingestellt haben (die regeln vielleicht erst herunter).
    Kann unter 6 A liegen – dann muss erst eine andere Box herunter."""
    box = next(b for b in boxen if b.kennung == kennung)
    anteil = leitung_verteilen(limit, boxen)[kennung]
    if not box.phasen:
        return anteil
    frei = min(limit - sum(o.ist for o in boxen if o.kennung != kennung and p in o.phasen)
               for p in box.phasen)
    return max(0, min(anteil, frei))


def begrenzt(ampere: int | None) -> int:
    return max(AMPERE_MIN, min(AMPERE_MAX, ampere if ampere is not None else AMPERE_MIN))
