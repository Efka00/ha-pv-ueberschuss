"""Tagesmax-Prognose direkt aus der Wettervorhersage.

Version 0.1.0

Changelog:
    0.1.0  2026-12-16  Ersatz der Automation "Wetter: Tagesmax-Prognose in
                       Helfer schreiben" und des Helfers
                       input_number.wetter_tagesmax_heute_prognose.

WARUM SO
    Die Vorhersage steht seit HA 2024 nicht mehr als Attribut am Wetter-
    Entity, sondern nur über den Dienst weather.get_forecasts (mit
    Antwort). Deshalb fragt die Integration selbst – wie vorher die
    Automation: alle 30 min, kurz nach Mitternacht (neuer Tag) und kurz
    nach dem Start.

WELCHER WERT
    Die Tagesvorhersage für HEUTE (erster Eintrag mit heutigem Datum,
    sonst der erste Eintrag – so machte es die Automation). Nur plausible
    Werte (> −50 °C). Der letzte gute Wert gilt bis zur nächsten guten
    Abfrage, höchstens GUELTIG (26 h) – wie vorher der Helfer, der stehen
    blieb. Sonst wäre um Mitternacht bis zur Abfrage um 00:03 kurz "kein
    Wert" und die Integration meldete einen fehlenden Eingang.

FEHLT DER WERT
    None. Der Brain fällt dann auf die alte Quelle "Tagesmax" zurück, falls
    eine eingetragen ist; sonst wird nicht gesperrt (fail-open, wie bisher
    bei fehlendem Helfer).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import (
    async_call_later,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from .eingaben import zahl

if TYPE_CHECKING:
    from .brain import Brain

_LOGGER = logging.getLogger(__name__)

TAKT = timedelta(minutes=30)
GUELTIG = timedelta(hours=26)
ERSTE_ABFRAGE_S = 10
PLAUSIBEL_AB = -50.0


def tagesmax_heute(vorhersage: list[dict[str, Any]], heute: date) -> float | None:
    """Höchsttemperatur für ``heute`` aus einer Tagesvorhersage (rein)."""
    if not vorhersage:
        return None
    eintrag = vorhersage[0]
    for e in vorhersage:
        zeit = e.get("datetime")
        t = dt_util.parse_datetime(zeit) if isinstance(zeit, str) else zeit
        if isinstance(t, datetime) and dt_util.as_local(t).date() == heute:
            eintrag = e
            break
    wert = zahl(eintrag.get("temperature"))
    return wert if wert is not None and wert > PLAUSIBEL_AB else None


class Wetter:
    """Gehört zum Brain. ``wert`` = Tagesmax heute oder None."""

    def __init__(self, hass: HomeAssistant, brain: Brain, entity_id: str) -> None:
        self.hass = hass
        self.brain = brain
        self.entity_id = entity_id
        self._wert: float | None = None
        self._zeit: datetime | None = None
        self._abmelden: list[CALLBACK_TYPE] = []

    @property
    def wert(self) -> float | None:
        if self._zeit is None or dt_util.utcnow() - self._zeit > GUELTIG:
            return None
        return self._wert

    @callback
    def async_start(self) -> None:
        self._abmelden.append(async_track_time_interval(self.hass, self._abfragen, TAKT))
        self._abmelden.append(async_track_time_change(
            self.hass, self._abfragen, hour=0, minute=3, second=0))
        self._abmelden.append(async_call_later(self.hass, ERSTE_ABFRAGE_S, self._abfragen))

    @callback
    def async_stop(self) -> None:
        while self._abmelden:
            self._abmelden.pop()()

    async def _abfragen(self, _jetzt: Any = None) -> None:
        if self.hass.states.get(self.entity_id) is None:
            _LOGGER.debug("Wetter: %s fehlt", self.entity_id)
            return
        try:
            antwort = await self.hass.services.async_call(
                "weather", "get_forecasts", {"type": "daily"},
                target={"entity_id": self.entity_id},
                blocking=True, return_response=True)
        except (HomeAssistantError, ValueError) as err:
            # Kein Abbruch: letzter Wert bleibt (bis Mitternacht)
            _LOGGER.debug("Wetter: Vorhersage nicht lesbar: %s", err)
            return
        vorhersage = ((antwort or {}).get(self.entity_id) or {}).get("forecast") or []
        heute = dt_util.now().date()
        wert = tagesmax_heute(vorhersage, heute)
        if wert is None:
            return
        self._wert, self._zeit = wert, dt_util.utcnow()
        self.brain.anstossen()
