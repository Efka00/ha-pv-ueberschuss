"""PV-Überschuss – verteilt den PV-Überschuss auf Lasten nach Priorität.

Version 0.2.1

Changelog:
    0.1.0  2026-12-04  Grundgerüst: Hauptentry, Lasten als Subentries,
                       Brain-Laufzeit ohne Logik, Sensoren, Master-Schalter.
    0.2.0  2026-12-04  Allokator portiert (logik.py), Diagnose-Sensor
                       fehlende Eingänge.
    0.2.1  2026-12-04  CI: Übersetzungstext ohne spitze Klammern (hassfest
                       las "<kennung>" als HTML), pytest-Suchpfad.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .brain import Brain
from .const import DOMAIN
from .entity import HERSTELLER

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR, Platform.SWITCH]

type PVConfigEntry = ConfigEntry[Brain]


async def async_setup_entry(hass: HomeAssistant, entry: PVConfigEntry) -> bool:
    brain = Brain(hass, entry)
    # Hauptgerät vorab anlegen: die Lastgeräte verweisen per via_device darauf.
    geraet = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name="PV-Brain",
        manufacturer=HERSTELLER,
        model="Brain",
    )
    brain.geraet_id = geraet.id
    entry.runtime_data = brain
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    brain.async_start()
    entry.async_on_unload(brain.async_stop)
    # Quellen geändert oder Last angelegt/bearbeitet/gelöscht -> neu laden.
    # Hinweis: Dabei gehen laufende Ride-through-Timer verloren (Einschalten
    # bestätigt sich neu, Abwurf zählt neu) – bewusst in Kauf genommen.
    entry.async_on_unload(entry.add_update_listener(_neu_laden))
    return True


async def _neu_laden(hass: HomeAssistant, entry: PVConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: PVConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
