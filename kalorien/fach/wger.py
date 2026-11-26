"""Grundbestand an Übungen von wger.de (https://wger.de, freie Übungs-Datenbank).

Lizenz: je Übung angegeben, meist CC BY-SA 3.0/4.0, einige CC0 (Nennung unter „Mehr“, Lizenz und Autor stehen an
jeder Übung in `uebungen.lizenz` / `uebungen.autor`). Abgerufen wird nur mit `kt uebungen-import`, einmal vom
Server aus, ohne etwas über die Nutzer. Die App selbst fragt wger nie.

`holen` geht ins Netz, `umwandeln` und `importieren` nicht (lassen sich so ohne Netz testen).
Cardio-Übungen lassen wir vorerst weg (der Tracker kann noch keine Minuten oder Strecken).
"""
from __future__ import annotations

import json
import re
import sqlite3
import urllib.request

from kalorien.fach import training

QUELLE = "wger"
ADRESSE = "https://wger.de/api/v2/exerciseinfo/?limit=200&offset={offset}"
KENNUNG = "Kalorientracker/0.1 (privat)"
WARTEN_S = 30
DEUTSCH, ENGLISCH = 1, 2
CARDIO = 15

# Nummern bei wger -> unsere Namen
_KATEGORIE = {10: "bauch", 8: "arme", 12: "ruecken", 14: "waden", 11: "brust", 9: "beine", 13: "schultern"}
_MUSKEL = {
    1: "Bizeps", 2: "Schultern", 3: "Sägemuskel", 4: "Brust", 5: "Trizeps", 6: "Bauch", 7: "Waden", 8: "Po",
    9: "Nacken", 10: "Oberschenkel vorn", 11: "Oberschenkel hinten", 12: "Latissimus", 13: "Oberarm",
    14: "seitlicher Bauch", 15: "Waden",
}
_GERAET = {
    1: "Langhantel", 2: "SZ-Stange", 3: "Kurzhantel", 4: "Matte", 5: "Gymnastikball", 6: "Klimmzugstange",
    8: "Bank", 9: "Schrägbank", 10: "Kettlebell", 11: "Widerstandsband", 12: "Kabelzug",
}
OHNE_GERAET = 7
# Nur damit (oder gar nichts dabei außer „ohne“) ist es eine Übung mit dem eigenen Körpergewicht
_KOERPER_GERAETE = {4, 5, 6, 7, 8}


def holen() -> list[dict]:
    """Alle Übungen von wger (rund 1.000, in Seiten zu 200). Netzfehler kommen als OSError hoch."""
    alle, offset = [], 0
    for _ in range(30):  # Sicherheitsgrenze
        anfrage = urllib.request.Request(ADRESSE.format(offset=offset), headers={"User-Agent": KENNUNG})
        try:
            with urllib.request.urlopen(anfrage, timeout=WARTEN_S) as antwort:
                daten = json.load(antwort)
        except ValueError as fehler:  # kein JSON
            raise OSError("Antwort nicht lesbar") from fehler
        seite = daten.get("results") or []
        alle += seite
        if not daten.get("next") or not seite:
            break
        offset += len(seite)
    return alle


def _name(roh) -> str:
    """„Leg Curls (sitting) (Custom)“ -> „Leg Curls (sitting)“, erster Buchstabe groß, höchstens 80 Zeichen."""
    name = " ".join(re.sub(r"\(custom\)", "", str(roh or ""), flags=re.IGNORECASE).split())
    return (name[:1].upper() + name[1:])[:80]


def _ids(liste) -> list[int]:
    return [x["id"] for x in liste or [] if isinstance(x, dict) and isinstance(x.get("id"), int)]


def umwandeln(eintrag: dict) -> dict | None:
    """Eine Übung von wger in unsere Felder. Deutscher Name, sonst der englische. None = weglassen."""
    kategorie = (eintrag.get("category") or {}).get("id")
    if kategorie == CARDIO or not isinstance(eintrag.get("id"), int):
        return None
    uebersetzung = {}
    for t in eintrag.get("translations") or []:
        if t.get("language") in (DEUTSCH, ENGLISCH) and _name(t.get("name")):
            uebersetzung.setdefault(t["language"], t)
    t = uebersetzung.get(DEUTSCH) or uebersetzung.get(ENGLISCH)
    if t is None:
        return None
    geraete = _ids(eintrag.get("equipment"))
    muskeln = list(dict.fromkeys(_MUSKEL[m] for m in _ids(eintrag.get("muscles")) if m in _MUSKEL))
    lizenz = eintrag.get("license") or {}
    return {
        "code": str(eintrag["id"]),
        "name": _name(t["name"]),
        "kategorie": _KATEGORIE.get(kategorie, ""),
        "muskeln": ", ".join(muskeln),
        "geraet": ", ".join(_GERAET[g] for g in geraete if g in _GERAET),
        "koerpergewicht": bool(geraete) and set(geraete) <= _KOERPER_GERAETE and bool({6, OHNE_GERAET} & set(geraete)),
        "lizenz": str(lizenz.get("short_name") or "") if isinstance(lizenz, dict) else "",
        "autor": " ".join(str(t.get("license_author") or eintrag.get("license_author") or "").split())[:80],
    }


def importieren(conn: sqlite3.Connection, eintraege: list[dict]) -> tuple[int, int, int]:
    """Legt fehlende Übungen an. Ergebnis: (neu, schon vorhanden, als doppelt übersprungen).

    Erkannt wird an der wger-Nummer (`quelle_code`), Vorhandenes bleibt unverändert. Gibt es eine Übung mit
    gleichem Namen schon (eigene oder eine andere von wger), wird sie nicht noch einmal angelegt."""
    da = {r[0] for r in conn.execute("SELECT quelle_code FROM uebungen WHERE quelle = ?", (QUELLE,))}
    neu = schon = doppelt = 0
    for u in filter(None, map(umwandeln, eintraege)):
        if u["code"] in da:
            schon += 1
            continue
        if training.uebung_finden(conn, u["name"]) is not None:
            doppelt += 1
            continue
        training.uebung_anlegen(
            conn, None, u["name"], u["koerpergewicht"], u["kategorie"], u["muskeln"], u["geraet"], QUELLE, u["code"],
            u["lizenz"], u["autor"],
        )
        da.add(u["code"])
        neu += 1
    return neu, schon, doppelt
