"""Config Flow: Hauptentry und Menü (Anlage, Lasten) wie bei der Bewässerung.

Version 0.11.0

Changelog:
    0.1.0  2026-12-04  Grundgerüst. Hauptentry mit Reconfigure, Subentry-Flow
                       „Last“ in zwei Schritten (Grunddaten, Einstellungen je
                       Lasttyp), Reconfigure je Last.
    0.2.0  2026-12-04  Feldart Uhrzeit (Reset-Zeit des Schalter-Aktors).
                       Priorität ist kein Feld mehr (Entity, Rangliste).
    0.3.0  2026-12-05  Last-Formular in aufklappbare Abschnitte geteilt
                       (lasttypen.GRUPPEN); gespeichert wird weiter flach.
    0.4.0  2026-12-05  Bedienung wie die Bewässerung (Wunsch 05.12.2026): ein
                       Zahnrad mit Menü „Anlage einstellen / Last hinzufügen /
                       Last bearbeiten / Lasten löschen“. Die Lasten bleiben
                       Config Subentries (keine Migration), das Menü legt sie
                       über die Config-Entry-API an. HAs eigene Subentry-
                       Knöpfe und „Neu konfigurieren“ sind ausgeblendet –
                       es gibt nur noch einen Weg. Abschnitte klappen zu,
                       sobald ihre Pflichtfelder einen Wert haben.
    0.5.0  2026-12-05  PV-Prognose (heute/morgen, Dach und Carport) als
                       optionale Quellen unter „Anlage einstellen“.
    0.6.0  2026-12-10  Tagesbilanz: Grundverbrauch, PV-Ist, Akku-Kapazität.
    0.7.0  2026-12-14  Netz-Limit: Netzbezug am Zähler (optional) und Limit
                       in W (Hauptsicherung).
    0.8.0  2026-12-15  Menüpunkt "Hausakku": legt das Gerät Hausakku an bzw.
                       bearbeitet es. Er steht nicht unter "Last hinzufügen"
                       und nicht in den Listen der Lasten (keine Zuteilung).
    0.9.0  2026-12-16  Anlage: neue Quellen Akku-Leistung, Wettervorhersage,
                       Hausverbrauch. Überschuss, Bezug und Tagesmax nur noch
                       Rückfall (optional, leerbar). Die globalen Regler sind
                       kein Formularfeld mehr (eigene Entities am Brain).
                       PV-Nebenanlagen (mehrere Sensoren) zum PV-Ist.
    0.10.0 2026-12-16  PV-Prognose heute/morgen als Listen (alle Anlagen, jede
                       mit Stundenwerten); die Felder "zusätzlich" entfallen.
    0.11.0 2026-12-17  Anlage: Feld "Wallbox-Leitung" (A je Phase, gemeinsam
                       für alle Wallboxen). "Last hinzufügen" bietet nur
                       Typen mit im_menue an:
                       neu "Verbraucher (Schalter)" (vorausgewählt), der
                       alte Helfer-Typ "generisch" entfällt im Menü.

AUFTEILUNG (Muster aus Rollladen/Bewässerung)
    Struktur und selten Wechselndes im Menü: welche Quelle, welche Last mit
    welchen Entities. Werte, an denen live gedreht wird, sind Entities.

WARUM SUBENTRIES HINTER DEM MENÜ
    Jede Last bleibt ein Config Subentry mit eigenem Gerät – so stand es im
    Projekt-Brief, und so hängen unique_ids, Geräte und der Speicher daran.
    Die Bewässerung legt ihre Zonen in die Optionen; das hätte eine
    Migration aller Lasten bedeutet, ohne sichtbaren Unterschied. Das Menü
    sieht gleich aus, schreibt aber Subentries.

NEUE LAST
    Erst Name, Kennung und Typ, dann die Felder des Typs. Die Formulare
    entstehen vollständig aus lasttypen.py – ein neuer Typ braucht hier
    keine Änderung. Kennung und Typ sind danach fest: Die Kennung bestimmt
    die entity_ids, der Typ die Entities.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from types import MappingProxyType

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentry,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector
from homeassistant.util import slugify

from .const import (
    CONF_KENNUNG,
    CONF_TYP,
    DOMAIN,
    AKKU_KAPAZITAET_STANDARD,
    CONF_AKKU_KAPAZITAET,
    CONF_LEITUNG,
    CONF_NETZ_LIMIT,
    LEITUNG_STANDARD,
    NETZ_LIMIT_STANDARD,
    CONF_WETTER,
    CONF_PV_IST,
    CONF_PV_ZUSATZ,
    CONF_PROGNOSE_HEUTE,
    CONF_PROGNOSE_MORGEN,
    OPTIONALE_QUELLEN,
    PROGNOSE_STANDARD,
    PV_ZUSATZ_STANDARD,
    prognose_ids,
    QUELLEN_RUECKFALL,
    QUELLEN_STANDARD,
    SUBENTRY_LAST,
)
from .lasttypen import (
    ART_BOOL,
    ART_ENTITY,
    ART_LAST,
    ART_ZAHL,
    ART_ZEIT,
    GRUPPEN,
    LASTTYPEN,
    Feld,
    LastTyp,
    gruppiert,
    kennung_pruefen,
    last_pruefen,
    standardwert,
)

CONF_NAME = "name"

# Quellen-Domains im Hauptentry
_QUELLEN_DOMAINS = ("sensor", "input_number", "number")


# ---- Hauptentry ------------------------------------------------------------

def _haupt_schema(werte: dict[str, Any]) -> vol.Schema:
    felder: dict[Any, Any] = {}
    for schluessel, standard in QUELLEN_STANDARD.items():
        auswahl = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=list(_QUELLEN_DOMAINS)))
        if schluessel in QUELLEN_RUECKFALL:
            # Seit 0.15.0 nur Rückfall (Integration rechnet selbst): leerbar,
            # damit die alten Template-Helfer gelöscht werden können
            felder[vol.Optional(schluessel, description={
                "suggested_value": werte.get(schluessel, standard) or None})] = auswahl
        else:
            felder[vol.Required(schluessel, default=werte.get(schluessel, standard))] = auswahl
    # Optional: leer = nicht genutzt. Vorschlag statt default, sonst ließe
    # sich ein Feld nicht leeren (HA setzte den default wieder ein).
    for schluessel, standard in OPTIONALE_QUELLEN.items():
        felder[vol.Optional(schluessel, description={
            "suggested_value": werte.get(schluessel, standard) or None})] = (
            selector.EntitySelector(selector.EntitySelectorConfig(
                domain=["weather"] if schluessel == CONF_WETTER else ["sensor"])))
        if schluessel == CONF_WETTER:
            # PV-Prognose je Tag: ein Sensor je Anlage (seit 1.0.0, Listen).
            # Vorschlag = was gilt, auch bei alten Einträgen mit Einzelfeld.
            for tag in PROGNOSE_STANDARD:
                felder[vol.Optional(tag, description={
                    "suggested_value": prognose_ids(werte, tag) if werte
                    else PROGNOSE_STANDARD[tag]})] = selector.EntitySelector(
                    selector.EntitySelectorConfig(domain=["sensor"], multiple=True))
        if schluessel == CONF_PV_IST:
            # Nebenanlagen (Carport, Spielhaus): mehrere, direkt nach dem Dach
            felder[vol.Optional(CONF_PV_ZUSATZ, description={
                "suggested_value": werte.get(CONF_PV_ZUSATZ, PV_ZUSATZ_STANDARD) or None})] = (
                selector.EntitySelector(selector.EntitySelectorConfig(
                    domain=["sensor"], multiple=True)))
    felder[vol.Required(CONF_AKKU_KAPAZITAET, default=werte.get(
        CONF_AKKU_KAPAZITAET, AKKU_KAPAZITAET_STANDARD))] = selector.NumberSelector(
        selector.NumberSelectorConfig(min=0, max=200, step=0.1, unit_of_measurement="kWh",
                                      mode=selector.NumberSelectorMode.BOX))
    felder[vol.Required(CONF_NETZ_LIMIT, default=werte.get(
        CONF_NETZ_LIMIT, NETZ_LIMIT_STANDARD))] = selector.NumberSelector(
        selector.NumberSelectorConfig(min=0, max=100000, step=100, unit_of_measurement="W",
                                      mode=selector.NumberSelectorMode.BOX))
    felder[vol.Required(CONF_LEITUNG, default=werte.get(
        CONF_LEITUNG, LEITUNG_STANDARD))] = selector.NumberSelector(
        selector.NumberSelectorConfig(min=12, max=63, step=1, unit_of_measurement="A",
                                      mode=selector.NumberSelectorMode.BOX))
    # Die globalen Regler sind seit 0.15.0 eigene Entities am Brain
    # (lasttypen.HAUPT_REGLER) – kein Formularfeld mehr.
    return vol.Schema(felder)


def _mit_prognose(eingabe: dict[str, Any]) -> dict[str, Any]:
    """Geleerte optionale Felder als "" speichern: Ein FEHLENDER Schlüssel
    heißt "Entry älter als diese Quelle" und bekommt den Standard (const.py)."""
    return {**{k: "" for k in (*OPTIONALE_QUELLEN, *QUELLEN_RUECKFALL)},
            CONF_PV_ZUSATZ: [], CONF_PROGNOSE_HEUTE: [], CONF_PROGNOSE_MORGEN: [],
            **eingabe}


class PVUeberschussConfigFlow(ConfigFlow, domain=DOMAIN):
    """Hauptentry: genau einer (single_config_entry im Manifest)."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="PV-Brain", data=_mit_prognose(user_input))
        return self.async_show_form(step_id="user", data_schema=_haupt_schema({}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return PVOptionsFlow()

    # Keine Subentry-Typen anmelden: Lasten verwaltet nur das Menü
    # (PVOptionsFlow). Sonst zeigte HA zusätzlich eigene Knöpfe.


# ---- Lasten ----------------------------------------------------------------

def _andere_lasten(entry: ConfigEntry, ausser: str | None = None,
                   nur_lasten: bool = False) -> dict[str, LastTyp]:
    """Vorhandene Geräte {kennung: typ}, optional ohne eine Subentry-ID.
    ``nur_lasten``: ohne Hausakku (z. B. für "Nur zusammen mit")."""
    andere: dict[str, LastTyp] = {}
    for sub_id, sub in entry.subentries.items():
        if sub.subentry_type != SUBENTRY_LAST or sub_id == ausser:
            continue
        typ = LASTTYPEN.get(sub.data.get(CONF_TYP, ""))
        if typ is not None and (typ.zuteilung or not nur_lasten):
            andere[sub.data[CONF_KENNUNG]] = typ
    return andere


def _hausakku(entry: ConfigEntry) -> ConfigSubentry | None:
    """Das Gerät Hausakku, falls eingerichtet."""
    for sub in entry.subentries.values():
        typ = LASTTYPEN.get(sub.data.get(CONF_TYP, ""))
        if sub.subentry_type == SUBENTRY_LAST and typ is not None and not typ.zuteilung:
            return sub
    return None


def _selector(feld: Feld, andere_kennungen: list[str]) -> Any:
    if feld.art == ART_ENTITY:
        return selector.EntitySelector(
            selector.EntitySelectorConfig(domain=list(feld.domains)))
    if feld.art == ART_ZAHL:
        konfig = selector.NumberSelectorConfig(
            step=feld.schritt or 1, mode=selector.NumberSelectorMode.BOX)
        # None-Werte sind im Selector ungültig (HTTP 400), nur gesetzte
        # Grenzen und Einheit übernehmen.
        if feld.minimum is not None:
            konfig["min"] = feld.minimum
        if feld.maximum is not None:
            konfig["max"] = feld.maximum
        if feld.einheit:
            konfig["unit_of_measurement"] = feld.einheit
        return selector.NumberSelector(konfig)
    if feld.art == ART_BOOL:
        return selector.BooleanSelector()
    if feld.art == ART_ZEIT:
        return selector.TimeSelector()
    if feld.art == ART_LAST:
        return selector.SelectSelector(selector.SelectSelectorConfig(
            options=andere_kennungen, mode=selector.SelectSelectorMode.DROPDOWN))
    return selector.TextSelector()


def _einstellungen_schema(typ: LastTyp, werte: dict[str, Any],
                          andere_kennungen: list[str],
                          mit_name: bool) -> vol.Schema:
    oben: dict[Any, Any] = {}
    if mit_name:
        oben[vol.Required(CONF_NAME, default=werte.get(CONF_NAME, ""))] = (
            selector.TextSelector())
    for name, zugeklappt, felder_der_gruppe in gruppiert(typ):
        felder: dict[Any, Any] = {}
        for f in felder_der_gruppe:
            wert = werte.get(f.schluessel, standardwert(typ, f))
            if f.art == ART_LAST and not andere_kennungen:
                continue  # keine andere Last vorhanden -> Feld weglassen
            if f.pflicht or f.art == ART_BOOL:
                schluessel = (vol.Required(f.schluessel, default=wert)
                              if wert is not None else vol.Required(f.schluessel))
            else:
                # Optional + suggested_value: Feld lässt sich wieder leeren.
                schluessel = vol.Optional(
                    f.schluessel, description={"suggested_value": wert})
            felder[schluessel] = _selector(f, andere_kennungen)
        if felder:
            # Aufgeklappt nur, wenn ein Pflichtfeld noch leer ist – sonst
            # sieht man nicht, was fehlt. Mit Standardwert darf er zu.
            fehlt = any(
                f.pflicht and f.art != ART_BOOL
                and werte.get(f.schluessel, standardwert(typ, f)) in (None, "")
                for f in felder_der_gruppe)
            oben[vol.Required(name)] = section(
                vol.Schema(felder), {"collapsed": zugeklappt and not fehlt})
    return vol.Schema(oben)


def _flach(eingabe: dict[str, Any]) -> dict[str, Any]:
    """Formulardaten mit Abschnitten -> flache Felddaten (so wird gespeichert)."""
    flach: dict[str, Any] = {}
    for k, v in eingabe.items():
        if k in GRUPPEN and isinstance(v, dict):
            flach.update(v)
        else:
            flach[k] = v
    return flach


def _fehler_oben(fehler: dict[str, str]) -> dict[str, str]:
    """Feldfehler als allgemeinen Fehler zeigen: Felder in Abschnitten kann
    das Formular nicht einzeln markieren."""
    return {"base": next(iter(fehler.values()))} if fehler else {}


def _bereinigen(daten: dict[str, Any]) -> dict[str, Any]:
    """Leere optionale Felder nicht speichern."""
    return {k: v for k, v in daten.items() if v not in (None, "")}


def _lasten(entry: ConfigEntry) -> list[ConfigSubentry]:
    """Lasten nach Name sortiert (ohne Hausakku, der hat sein Menü)."""
    return sorted((sub for sub in entry.subentries.values()
                   if sub.subentry_type == SUBENTRY_LAST
                   and getattr(LASTTYPEN.get(sub.data.get(CONF_TYP, "")), "zuteilung", True)),
                  key=lambda sub: sub.title.lower())


def _lasten_auswahl(entry: ConfigEntry, mehrfach: bool) -> selector.SelectSelector:
    return selector.SelectSelector(selector.SelectSelectorConfig(
        options=[selector.SelectOptionDict(value=sub.subentry_id, label=sub.title)
                 for sub in _lasten(entry)],
        multiple=mehrfach,
        mode=selector.SelectSelectorMode.LIST if mehrfach
        else selector.SelectSelectorMode.DROPDOWN,
    ))


class PVOptionsFlow(OptionsFlow):
    """Menü: Anlage einstellen, Last hinzufügen/bearbeiten, Lasten löschen.

    Jede Änderung an Hauptentry oder Subentries löst über den Update-
    Listener (__init__.py) ein Neuladen aus. Die Optionen selbst bleiben
    leer – das Menü schreibt Daten und Subentries direkt.
    """

    def __init__(self) -> None:
        self._name = ""
        self._kennung = ""
        self._typ: LastTyp | None = None
        self._sub_id: str | None = None

    def _fertig(self) -> ConfigFlowResult:
        return self.async_create_entry(data=dict(self.config_entry.options))

    # -- Menü -------------------------------------------------------------------

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        menue = ["anlage", "last_neu"]
        if _lasten(self.config_entry):
            menue += ["last_bearbeiten", "lasten_loeschen"]
        menue.append("hausakku")
        return self.async_show_menu(step_id="init", menu_options=menue)

    # -- Hausakku (eigenes Gerät, seit 0.8.0) ----------------------------------------

    async def async_step_hausakku(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Einrichten (erstes Mal) oder bearbeiten – dieselben Formulare wie
        bei den Lasten, mit festem Typ und fester Kennung."""
        vorhanden = _hausakku(self.config_entry)
        if vorhanden is not None:
            self._sub_id = vorhanden.subentry_id
            return await self.async_step_last_daten()
        typ = LASTTYPEN["hausakku"]
        problem = kennung_pruefen("hausakku", typ, _andere_lasten(self.config_entry))
        if problem:
            return self.async_abort(reason=problem)
        self._name, self._kennung, self._typ = "Hausakku", "hausakku", typ
        return await self.async_step_last_einstellungen()

    # -- Anlage (Quellen und Regler) ----------------------------------------------

    async def async_step_anlage(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self.hass.config_entries.async_update_entry(
                self.config_entry, data=_mit_prognose(user_input))
            return self._fertig()
        return self.async_show_form(
            step_id="anlage", data_schema=_haupt_schema(dict(self.config_entry.data)))

    # -- Last hinzufügen -----------------------------------------------------------

    async def async_step_last_neu(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        fehler: dict[str, str] = {}
        if user_input is not None:
            name = user_input[CONF_NAME].strip()
            kennung = (user_input.get(CONF_KENNUNG) or slugify(name)).strip()
            typ = LASTTYPEN[user_input[CONF_TYP]]
            problem = kennung_pruefen(kennung, typ, _andere_lasten(self.config_entry))
            if problem:
                fehler[CONF_KENNUNG] = problem
            else:
                self._name, self._kennung, self._typ = name, kennung, typ
                return await self.async_step_last_einstellungen()

        schema = vol.Schema({
            vol.Required(CONF_NAME): selector.TextSelector(),
            # Leer = aus dem Namen. Bestimmt die entity_ids.
            vol.Optional(CONF_KENNUNG): selector.TextSelector(),
            vol.Required(CONF_TYP, default="verbraucher"): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[k for k, t in LASTTYPEN.items()
                             if t.zuteilung and t.im_menue],
                    translation_key="lasttyp",
                    mode=selector.SelectSelectorMode.DROPDOWN)),
        })
        return self.async_show_form(
            step_id="last_neu",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=fehler)

    async def async_step_last_einstellungen(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._typ is not None
        andere = sorted(_andere_lasten(self.config_entry, nur_lasten=True))
        fehler: dict[str, str] = {}
        if user_input is not None:
            user_input = _flach(user_input)
            fehler = last_pruefen(self._typ, user_input, self._kennung)
            if not fehler:
                self.hass.config_entries.async_add_subentry(
                    self.config_entry,
                    ConfigSubentry(
                        data=MappingProxyType({
                            CONF_KENNUNG: self._kennung,
                            CONF_TYP: self._typ.schluessel,
                            **_bereinigen(user_input)}),
                        subentry_type=SUBENTRY_LAST,
                        title=self._name,
                        unique_id=self._kennung,
                    ))
                return self._fertig()
        return self.async_show_form(
            step_id="last_einstellungen",
            data_schema=_einstellungen_schema(
                self._typ, user_input or {}, andere, mit_name=False),
            errors=_fehler_oben(fehler),
            description_placeholders={"kennung": self._kennung},
        )

    # -- Last bearbeiten -----------------------------------------------------------

    async def async_step_last_bearbeiten(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._sub_id = user_input["last"]
            return await self.async_step_last_daten()
        return self.async_show_form(
            step_id="last_bearbeiten",
            data_schema=vol.Schema({
                vol.Required("last"): _lasten_auswahl(self.config_entry, mehrfach=False)}))

    async def async_step_last_daten(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._sub_id is not None
        entry = self.config_entry
        sub = entry.subentries[self._sub_id]
        typ = LASTTYPEN[sub.data[CONF_TYP]]
        kennung = sub.data[CONF_KENNUNG]
        andere = sorted(_andere_lasten(entry, ausser=sub.subentry_id, nur_lasten=True))
        fehler: dict[str, str] = {}
        if user_input is not None:
            user_input = _flach(user_input)
            fehler = last_pruefen(typ, user_input, kennung)
            if not fehler:
                name = user_input.pop(CONF_NAME).strip()
                self.hass.config_entries.async_update_subentry(
                    entry, sub, title=name,
                    data={CONF_KENNUNG: kennung, CONF_TYP: typ.schluessel,
                          **_bereinigen(user_input)})
                return self._fertig()
        werte = user_input or {CONF_NAME: sub.title, **sub.data}
        return self.async_show_form(
            step_id="last_daten",
            data_schema=_einstellungen_schema(typ, werte, andere, mit_name=True),
            errors=_fehler_oben(fehler),
            description_placeholders={"kennung": kennung},
        )

    # -- Lasten löschen --------------------------------------------------------------

    async def async_step_lasten_loeschen(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self.config_entry
        fehler: dict[str, str] = {}
        if user_input is not None:
            weg = set(user_input.get("lasten", []))
            # Eine Last, die eine verbleibende Last als Voraussetzung nennt,
            # darf nicht verschwinden (Poolheizung braucht Poolpumpe).
            kennungen_weg = {entry.subentries[s].data[CONF_KENNUNG] for s in weg}
            gebraucht = [sub.title for sid, sub in entry.subentries.items()
                         if sid not in weg
                         and sub.data.get("voraussetzung") in kennungen_weg]
            if gebraucht:
                fehler["base"] = "wird_gebraucht"
            else:
                for sid in weg:
                    self.hass.config_entries.async_remove_subentry(entry, sid)
                return self._fertig()
        return self.async_show_form(
            step_id="lasten_loeschen",
            data_schema=vol.Schema({
                vol.Required("lasten"): _lasten_auswahl(entry, mehrfach=True)}),
            errors=fehler)
