"""Doppelte Lebensmittel erkennen, damit im gemeinsamen Bestand nicht fünfmal „Apfel“ steht.

Gleich ist, was nach Name und Marke dasselbe meint: Groß/klein, Umlaute, Satzzeichen, Reihenfolge der Wörter
und einfache Endungen (Banane/Bananen, Nudel/Nudeln) zählen nicht. „Apfel“ und „Apfel roh“ sind verschieden.
Geprüft wird beim Anlegen von Hand, bei Online-Treffern und beim Umbenennen, nicht beim BLS-Import
(dort sind gleich gekürzte Namen verschiedene Lebensmittel, der BLS-Code unterscheidet sie).
"""
from __future__ import annotations

import sqlite3

from kalorien.kern.pruefen import suchform


def _stamm(wort: str) -> str:
    """Einfache Mehrzahl- und Beugungs-Endungen weg: e, n und s am Ende, solange 3 Buchstaben bleiben.
    So landen „grün“, „grüne“, „grünen“ und „Banane“, „Bananen“ jeweils beim selben Stamm."""
    if not wort.isalpha():
        return wort
    while len(wort) > 3 and wort[-1] in "ens":
        wort = wort[:-1]
    return wort


def schluessel(name: str, marke: str = "") -> str:
    """Vergleichsform: „Äpfel, grün“ und „grüne Apfel“ ergeben dasselbe."""
    return " ".join(sorted(_stamm(w) for w in suchform(f"{name} {marke}").split()))


def finden(conn: sqlite3.Connection, name: str, marke: str = "", ohne_id: int | None = None) -> sqlite3.Row | None:
    """Schon vorhandenes Lebensmittel mit gleichem Namen und gleicher Marke (das älteste), sonst None."""
    ziel = schluessel(name, marke)
    if not ziel:
        return None
    # grob vorfiltern: jeder Wortstamm muss im Suchnamen stecken; genau verglichen wird danach in Python
    worte = ziel.split()[:6]
    wo = " AND ".join("suchname LIKE ?" for _ in worte)
    for lm in conn.execute(
        f"SELECT * FROM lebensmittel WHERE {wo} AND id IS NOT ? ORDER BY id", (*[f"%{w}%" for w in worte], ohne_id)
    ):
        if schluessel(lm["name"], lm["marke"]) == ziel:
            return lm
    return None


def kcal_aehnlich(a: float, b: float) -> bool:
    """Werte so nah beieinander, dass es dasselbe Lebensmittel ist (±10 %, mindestens ±5 kcal)."""
    return abs(a - b) <= max(5.0, 0.1 * max(a, b))
