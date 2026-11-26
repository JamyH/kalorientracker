"""Datenquelle Open Food Facts (https://world.openfoodfacts.org, Lizenz ODbL, Nennung unter „Mehr“).

Geschickt wird nur die Barcode-Nummer bzw. der Suchtext, vom Server aus, nie etwas über den Nutzer.
`holen` und `suchen` gehen ins Netz, `umwandeln` nicht (lässt sich so ohne Netz testen).
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request

from kalorien.fach import portion as portion_mod

ADRESSE = "https://world.openfoodfacts.org/api/v2/product/{code}.json?fields=" \
          "product_name,product_name_de,brands,nutriments,serving_quantity,serving_size"
# Namenssuche über „search-a-licious“, den Suchdienst von Open Food Facts (langs=de: deutsche Namen bevorzugt)
SUCHADRESSE = "https://search.openfoodfacts.org/search?q={q}&langs=de&page_size={anzahl}&fields="               "code,product_name,product_name_de,brands,nutriments,serving_quantity,serving_size"
KENNUNG = "Kalorientracker/0.1 (privat)"
WARTEN_S = 8
KJ_JE_KCAL = 4.184


def barcode_pruefen(code: str | None) -> str | None:
    """Nur Ziffern, 8 bis 14 Stellen (EAN-8, UPC, EAN-13, ITF-14). Sonst None."""
    code = re.sub(r"\s", "", code or "")
    return code if re.fullmatch(r"\d{8,14}", code) else None


def holen(code: str) -> dict | None:
    """Produkt zu einem Barcode. None = dort unbekannt. Netzfehler kommen als OSError hoch."""
    anfrage = urllib.request.Request(ADRESSE.format(code=code), headers={"User-Agent": KENNUNG})
    try:
        with urllib.request.urlopen(anfrage, timeout=WARTEN_S) as antwort:
            daten = json.load(antwort)
    except urllib.error.HTTPError as fehler:
        if fehler.code == 404:
            return None
        raise
    except ValueError as fehler:  # kein JSON
        raise OSError("Antwort nicht lesbar") from fehler
    if not isinstance(daten, dict) or daten.get("status") != 1:
        return None
    return umwandeln(daten.get("product") or {})


def suchen(q: str, anzahl: int = 20) -> list[dict]:
    """Produkte zu einem Namen, umgewandelt und mit `code` (Barcode). Nur solche mit Name und kcal.

    Netzfehler kommen als OSError hoch. Open Food Facts erlaubt nur wenige Suchen je Minute, deshalb sucht
    das Blatt erst auf Knopfdruck und nicht bei jedem Tastendruck.
    """
    adresse = SUCHADRESSE.format(q=urllib.parse.quote(q.strip()[:80]), anzahl=anzahl)
    anfrage = urllib.request.Request(adresse, headers={"User-Agent": KENNUNG})
    try:
        with urllib.request.urlopen(anfrage, timeout=WARTEN_S) as antwort:
            daten = json.load(antwort)
    except ValueError as fehler:  # kein JSON
        raise OSError("Antwort nicht lesbar") from fehler
    treffer, gesehen = [], set()
    for produkt in (daten.get("hits") or []) if isinstance(daten, dict) else []:
        code = barcode_pruefen(str((produkt or {}).get("code") or ""))
        if code is None or code in gesehen:
            continue
        p = umwandeln(produkt)
        if p["name"] and p["kcal_100"] is not None:
            gesehen.add(code)
            treffer.append({"code": code, **p})
    return treffer


def umwandeln(produkt: dict) -> dict:
    """Macht aus einem Open-Food-Facts-Produkt unsere Felder. `kcal_100` ist None, wenn die Angabe fehlt."""
    werte = produkt.get("nutriments") or {}
    kcal = _zahl(werte.get("energy-kcal_100g"))
    if kcal is None and _zahl(werte.get("energy_100g")) is not None:
        kcal = _zahl(werte.get("energy_100g")) / KJ_JE_KCAL
    if kcal is not None and not 0 <= kcal <= 900:
        kcal = None
    portion = _zahl(produkt.get("serving_quantity"))
    portion_ok = portion is not None and 1 <= portion <= 5000
    return {
        "name": _text(produkt.get("product_name_de") or produkt.get("product_name")),
        "marke": _text(_erste_marke(produkt.get("brands"))),
        "kcal_100": kcal,
        "eiweiss_100": _anteil(werte.get("proteins_100g")),
        "kohlenhydrate_100": _anteil(werte.get("carbohydrates_100g")),
        "fett_100": _anteil(werte.get("fat_100g")),
        "portion_g": portion if portion_ok else None,
        "portion_name": portion_mod.name_aus_angabe(produkt.get("serving_size")) if portion_ok else "",
    }


def _zahl(wert) -> float | None:
    try:
        z = float(str(wert).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return z if z == z and abs(z) != float("inf") else None


def _anteil(wert) -> float:
    """Gramm je 100 g; Unsinn (negativ, über 100) zählt als 0."""
    z = _zahl(wert)
    return z if z is not None and 0 <= z <= 100 else 0.0


def _text(wert) -> str:
    return " ".join(str(wert or "").split())[:80]


def _erste_marke(marken) -> str:
    """„Ferrero, Nutella“ (Produkt-Abruf) oder ["Ferrero", "Nutella"] (Suche) -> „Ferrero“."""
    if isinstance(marken, list):
        return str(marken[0]) if marken else ""
    return str(marken or "").split(",")[0]
