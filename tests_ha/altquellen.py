"""Quellen des Hauptentry für die Tests.

Version 0.1.0

Changelog:
    0.1.0  2026-12-16  Ausgelagert aus const.QUELLEN_STANDARD: Seit 0.15.1
                       haben die Rückfall-Quellen dort keinen Standard mehr.

WARUM
    Die Integration rechnet Überschuss, Bezug, Tagesmax und Hausverbrauch
    selbst; die alten Helfer sind nur noch Rückfall und im Formular einer
    neuen Anlage leer. Die Tests tragen sie trotzdem ein: So prüfen sie den
    Rückfall-Pfad, und eine Zustandsänderung am Überschuss-Helfer löst wie
    bisher einen Zyklus aus (_zyklus in test_wallbox_ha / test_ablauf).
"""

from custom_components.pv_ueberschuss.const import QUELLEN_STANDARD

QUELLEN: dict[str, str] = {
    **QUELLEN_STANDARD,
    "ueberschuss": "sensor.pv_reserve_total",
    "bezug": "sensor.plenticore_bezug",
    "tagesmax": "input_number.wetter_tagesmax_heute_prognose",
    "hausverbrauch": "sensor.haus_eigenbedarf",
    "verbrauch": "sensor.hausleistung_basis",
}
