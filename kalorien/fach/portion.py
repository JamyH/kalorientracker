"""Portionen: wie eine Portion heißt („Scheibe“, „Stück“), Anzahl als Text („1½ Scheiben“).

Jedes Lebensmittel hat höchstens eine Portion (`portion_g` + `portion_name`, leer = „Portion“).
Ein Eintrag merkt sich die Anzahl (`eintraege.portionen`, leer = in Gramm eingetragen) und den Namen.
"""
from __future__ import annotations

import re

from kalorien.kern.pruefen import text

STANDARD = "Portion"
# Mehrzahl, wo die einfache Regel („-e“ → „-en“, sonst gleich) nicht passt
_MEHRZAHL = {"glas": "Gläser", "ei": "Eier", "kugel": "Kugeln", "dose": "Dosen", "tafel": "Tafeln",
             "schüssel": "Schüsseln", "brezel": "Brezeln", "waffel": "Waffeln", "praline": "Pralinen"}
_BRUCH = {0.25: "¼", 0.5: "½", 0.75: "¾"}
_EINHEITEN = {"g", "gr", "gramm", "ml", "l", "cl", "dl", "kg", "oz", "mg"}


def name_pruefen(wert) -> str:
    """Freiwillig, kurz. Großer Anfangsbuchstabe („scheibe“ → „Scheibe“)."""
    t = text(wert, "Name der Portion", laenge=20, leer=True)
    return t[:1].upper() + t[1:]


def mehrzahl(name: str) -> str:
    name = name or STANDARD
    klein = name.lower()
    if klein in _MEHRZAHL:
        return _MEHRZAHL[klein]
    if klein.endswith(("ung", "ion")):
        return name + "en"
    if klein.endswith("e"):
        return name + "n"
    return name  # Stück, Riegel, Becher, Löffel, Brötchen, Handvoll


def anzahl(n: float) -> str:
    """0,5 → „½“, 1,5 → „1½“, 2 → „2“, 1,3 → „1,3“."""
    ganz, rest = int(n), round(n - int(n), 2)
    if rest in _BRUCH:
        return (str(ganz) if ganz else "") + _BRUCH[rest]
    return f"{round(n, 1):g}".replace(".", ",")


def als_text(n: float, name: str) -> str:
    """„1 Scheibe“, „½ Scheibe“, „2 Scheiben“. Bis einschließlich 1 Einzahl."""
    name = name or STANDARD
    return f"{anzahl(n)} {name if n <= 1 else mehrzahl(name)}"


def name_aus_angabe(angabe) -> str:
    """Name der Portion aus einer Angabe wie bei Open Food Facts: „1 Riegel (45 g)“ → „Riegel“.

    Leer, wenn da nur eine Menge steht („30 g“) oder mehrere Stück („2 Kekse (20 g)“, dann passt der Name nicht
    zur Grammzahl).
    """
    t = " ".join(str(angabe or "").split())
    m = re.match(r"^(?:(\d+(?:[.,]\d+)?)\s*)?([^\d()]{1,20}?)\s*\(", t)
    if not m or (m.group(1) and float(m.group(1).replace(",", ".")) != 1):
        return ""
    name = m.group(2).strip(" .,-")
    if not name or name.lower() in _EINHEITEN or not name[0].isalpha():
        return ""
    return name[:1].upper() + name[1:]
