"""Config Flow: Hauptentry (Quellen, Regler) und Subentry „Last“.

Version 0.3.0

Changelog:
    0.1.0  2026-12-04  Grundgerüst. Hauptentry mit Reconfigure, Subentry-Flow
                       „Last“ in zwei Schritten (Grunddaten, Einstellungen je
                       Lasttyp), Reconfigure je Last.
    0.2.0  2026-12-04  Feldart Uhrzeit (Reset-Zeit des Schalter-Aktors).
                       Priorität ist kein Feld mehr (Entity, Rangliste).
    0.3.0  2026-12-05  Last-Formular in aufklappbare Abschnitte geteilt
                       (lasttypen.GRUPPEN); gespeichert wird weiter flach.

AUFTEILUNG (Muster aus Rollladen/Bewässerung)
    Struktur und selten Wechselndes im Flow: welche Quelle, welche Last mit
    welchen Entities. Werte, an denen live gedreht wird, sind Entities
    (Phase 1: die bestehenden Helfer, Phase 2: eigene number/switch).

NEUE LAST
    „Last hinzufügen“ fragt erst Name, Kennung und Typ, dann die Felder des
    Typs. Die Formulare entstehen vollständig aus lasttypen.py – ein neuer
    Typ braucht hier keine Änderung.

    Kennung und Typ sind nach dem Anlegen fest: Die Kennung bestimmt die
    entity_ids, der Typ die Entities. Ändern hieße neue IDs – dafür Last
    löschen und neu anlegen.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector
from homeassistant.util import slugify

from .const import (
    CONF_KENNUNG,
    CONF_TYP,
    DOMAIN,
    QUELLEN_STANDARD,
    REGLER_STANDARD,
    SUBENTRY_LAST,
)
from .lasttypen import (
    ART_BOOL,
    ART_ENTITY,
    ART_LAST,
    ART_TEXT,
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
        felder[vol.Required(schluessel, default=werte.get(schluessel, standard))] = (
            selector.EntitySelector(
                selector.EntitySelectorConfig(domain=list(_QUELLEN_DOMAINS))))
    for schluessel, standard in REGLER_STANDARD.items():
        domain = standard.split(".", 1)[0]
        felder[vol.Required(schluessel, default=werte.get(schluessel, standard))] = (
            selector.EntitySelector(selector.EntitySelectorConfig(
                domain=[domain, "switch"] if domain == "input_boolean"
                else [domain, "number"])))
    return vol.Schema(felder)


class PVUeberschussConfigFlow(ConfigFlow, domain=DOMAIN):
    """Hauptentry: genau einer (single_config_entry im Manifest)."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="PV-Brain", data=user_input)
        return self.async_show_form(step_id="user", data_schema=_haupt_schema({}))

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            return self.async_update_reload_and_abort(entry, data=user_input)
        return self.async_show_form(
            step_id="reconfigure", data_schema=_haupt_schema(dict(entry.data)))

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_LAST: LastSubentryFlow}


# ---- Subentry „Last“ -------------------------------------------------------

def _andere_lasten(entry: ConfigEntry,
                   ausser: str | None = None) -> dict[str, LastTyp]:
    """Vorhandene Lasten {kennung: typ}, optional ohne eine Subentry-ID."""
    andere: dict[str, LastTyp] = {}
    for sub_id, sub in entry.subentries.items():
        if sub.subentry_type != SUBENTRY_LAST or sub_id == ausser:
            continue
        typ = LASTTYPEN.get(sub.data.get(CONF_TYP, ""))
        if typ is not None:
            andere[sub.data[CONF_KENNUNG]] = typ
    return andere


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
            # Abschnitt mit Pflichtfeld nie zugeklappt – sonst sieht man nicht,
            # was fehlt.
            pflicht = any(f.pflicht and f.art != ART_BOOL for f in felder_der_gruppe)
            oben[vol.Required(name)] = section(
                vol.Schema(felder), {"collapsed": zugeklappt and not pflicht})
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


class LastSubentryFlow(ConfigSubentryFlow):
    """Eine Last anlegen oder bearbeiten."""

    def __init__(self) -> None:
        self._name = ""
        self._kennung = ""
        self._typ: LastTyp | None = None

    # -- Anlegen, Schritt 1: Name, Kennung, Typ --------------------------------

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        fehler: dict[str, str] = {}
        if user_input is not None:
            name = user_input[CONF_NAME].strip()
            kennung = (user_input.get(CONF_KENNUNG) or slugify(name)).strip()
            typ = LASTTYPEN[user_input[CONF_TYP]]
            problem = kennung_pruefen(kennung, typ, _andere_lasten(self._get_entry()))
            if problem:
                fehler[CONF_KENNUNG] = problem
            else:
                self._name, self._kennung, self._typ = name, kennung, typ
                return await self.async_step_einstellungen()

        schema = vol.Schema({
            vol.Required(CONF_NAME): selector.TextSelector(),
            # Leer = aus dem Namen. Bestimmt die entity_ids:
            # sensor.brain_<kennung>. Für den Umstieg die alten Namen
            # verwenden (wallbox, klima_wohnzimmer, poolpumpe, ...).
            vol.Optional(CONF_KENNUNG): selector.TextSelector(),
            vol.Required(CONF_TYP, default="generisch"): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=list(LASTTYPEN),
                    translation_key="lasttyp",
                    mode=selector.SelectSelectorMode.DROPDOWN)),
        })
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=fehler)

    # -- Anlegen, Schritt 2: Felder des Typs ----------------------------------

    async def async_step_einstellungen(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        assert self._typ is not None
        andere = sorted(_andere_lasten(self._get_entry()))
        fehler: dict[str, str] = {}
        if user_input is not None:
            user_input = _flach(user_input)
            fehler = last_pruefen(self._typ, user_input, self._kennung)
            if not fehler:
                return self.async_create_entry(
                    title=self._name,
                    data={CONF_KENNUNG: self._kennung,
                          CONF_TYP: self._typ.schluessel,
                          **_bereinigen(user_input)},
                    unique_id=self._kennung,
                )
        return self.async_show_form(
            step_id="einstellungen",
            data_schema=_einstellungen_schema(
                self._typ, user_input or {}, andere, mit_name=False),
            errors=_fehler_oben(fehler),
            description_placeholders={"kennung": self._kennung},
        )

    # -- Bearbeiten -----------------------------------------------------------

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        entry = self._get_entry()
        sub = self._get_reconfigure_subentry()
        typ = LASTTYPEN[sub.data[CONF_TYP]]
        kennung = sub.data[CONF_KENNUNG]
        andere = sorted(_andere_lasten(entry, ausser=sub.subentry_id))
        fehler: dict[str, str] = {}
        if user_input is not None:
            user_input = _flach(user_input)
            fehler = last_pruefen(typ, user_input, kennung)
            if not fehler:
                name = user_input.pop(CONF_NAME).strip()
                return self.async_update_and_abort(
                    entry, sub, title=name,
                    data={CONF_KENNUNG: kennung, CONF_TYP: typ.schluessel,
                          **_bereinigen(user_input)})
        werte = user_input or {CONF_NAME: sub.title, **sub.data}
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_einstellungen_schema(typ, werte, andere, mit_name=True),
            errors=_fehler_oben(fehler),
            description_placeholders={"kennung": kennung},
        )
