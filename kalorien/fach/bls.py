"""Grundbestand aus dem Bundeslebensmittelschlüssel (BLS 4.0) des Max Rubner-Instituts.

Quelle: Max Rubner-Institut (2025): Bundeslebensmittelschlüssel (BLS), Version 4.0 – Deutsche
Nährstoffdatenbank. Karlsruhe. DOI 10.25826/Data20251217-134202-0. Lizenz CC BY 4.0 (Nennung unter „Mehr“).
Download: https://blsdb.de/download (ZIP, darin `BLS_4_0_Daten_2025_DE.xlsx`, rund 7.100 Lebensmittel).

Der Import geht nicht ins Netz, er liest nur die Datei. Er legt nur an, was noch fehlt (erkannt am BLS-Code
in `lebensmittel.quelle_code`), und lässt Vorhandenes in Ruhe, auch wenn es jemand korrigiert hat.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

from kalorien.fach import tagebuch
from kalorien.kern import xlsx

QUELLE = "bls"
# Spaltenköpfe beginnen mit dem EuroFIR-Kürzel, z. B. „ENERCC Energie (Kilokalorien) [kcal/100g]“
_SPALTEN = {"kcal_100": "ENERCC", "eiweiss_100": "PROT625", "kohlenhydrate_100": "CHO", "fett_100": "FAT"}


def einlesen(pfad: Path | str) -> Iterator[dict]:
    """Lebensmittel aus der BLS-Excel-Datei: code, name und Nährwerte je 100 g. Ohne kcal-Angabe = übersprungen."""
    zeilen = xlsx.zeilen(pfad)
    kopf = next(zeilen, [])
    spalte = {}
    for feld, kuerzel in _SPALTEN.items():
        treffer = [i for i, k in enumerate(kopf) if k.startswith(kuerzel + " ") and "[" in k]
        if not treffer:
            raise ValueError(f"Spalte {kuerzel} fehlt – ist das die BLS-4.0-Datei?")
        spalte[feld] = treffer[0]
    for z in zeilen:
        if len(z) < 2 or not z[0].strip() or not z[1].strip():
            continue
        werte = {feld: _wert(z[i] if i < len(z) else "") for feld, i in spalte.items()}
        if werte["kcal_100"] is None or not 0 <= werte["kcal_100"] <= 900:
            continue
        for feld in ("eiweiss_100", "kohlenhydrate_100", "fett_100"):
            if werte[feld] is None or not 0 <= werte[feld] <= 100:
                werte[feld] = 0.0
        yield {"code": z[0].strip(), "name": _kurz(z[1]), **werte}


def importieren(conn: sqlite3.Connection, pfad: Path | str) -> tuple[int, int]:
    """Legt fehlende BLS-Lebensmittel an. Ergebnis: (neu angelegt, schon vorhanden)."""
    da = {r[0] for r in conn.execute("SELECT quelle_code FROM lebensmittel WHERE quelle = ?", (QUELLE,))}
    neu = 0
    for lm in einlesen(pfad):
        if lm["code"] in da:
            continue
        tagebuch.lebensmittel_anlegen(
            conn, None, lm["name"], round(lm["kcal_100"]), round(lm["eiweiss_100"], 1),
            round(lm["kohlenhydrate_100"], 1), round(lm["fett_100"], 1), quelle=QUELLE, quelle_code=lm["code"],
        )
        da.add(lm["code"])
        neu += 1
    return neu, len(da) - neu


def _wert(text: str) -> float | None:
    """Zahl aus der Datei. „TR“ (Spuren) = 0, leer oder Unsinn = None."""
    text = text.strip()
    if text.upper() == "TR":
        return 0.0
    try:
        z = float(text.replace(",", "."))
    except ValueError:
        return None
    return z if z == z and abs(z) != float("inf") else None


def _kurz(name: str, laenge: int = 80) -> str:
    """Name auf höchstens 80 Zeichen, an einer Wortgrenze gekürzt."""
    name = " ".join(name.split())
    if len(name) <= laenge:
        return name
    return name[: laenge - 1].rsplit(" ", 1)[0].rstrip(",;-") + "…"
