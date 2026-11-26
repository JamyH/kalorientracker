"""Fotos der Mahlzeiten: mehrere je Nutzer, Tag und Mahlzeit (z. B. Burger und Pommes einzeln). Privat, nur der
Nutzer selbst sieht sie.

Das Handy verkleinert das Bild vorher (`foto.js`, längste Seite 1280 px, JPEG). Hier wird nur geprüft, ob es ein
JPEG ist, und alles Zusätzliche entfernt (Exif mit Ort und Kamera, Kommentare), bevor es auf die Platte geht.
Die Dateien liegen in `config.foto_dir()/<nutzer_id>/<zufall>.jpg`, in der Datenbank steht nur der Pfad.
Jede Funktion bekommt die `nutzer_id` und fasst nur dessen Fotos an.
"""
from __future__ import annotations

import secrets
import sqlite3
from datetime import date
from pathlib import Path

from kalorien.fach.tagebuch import MAHLZEITEN
from kalorien.kern import config, zeit
from kalorien.kern.pruefen import Fehler

MAX_BYTES = 4_000_000  # verkleinert sind es meist 100–300 kB
MAX_JE_MAHLZEIT = 6
_KAPUTT = "Das Foto ließ sich nicht lesen. Bitte noch einmal versuchen."


def ohne_zusatz(daten: bytes) -> bytes:
    """Prüft, ob `daten` ein JPEG ist, und lässt Exif/XMP (APP1), APP3–APP15 und Kommentare weg.
    JFIF (APP0) und Farbprofil (APP2) bleiben, die Bilddaten ab „Start of Scan“ unverändert."""
    if len(daten) > MAX_BYTES:
        raise Fehler("Das Foto ist zu groß (höchstens 4 MB).")
    if not daten.startswith(b"\xff\xd8"):
        raise Fehler("Das ist kein Foto (nur JPEG).")
    aus, i = bytearray(b"\xff\xd8"), 2
    while i + 4 <= len(daten):
        if daten[i] != 0xFF:
            raise Fehler(_KAPUTT)
        marker = daten[i + 1]
        if marker == 0xDA:  # ab hier nur noch Bilddaten
            return bytes(aus + daten[i:])
        laenge = int.from_bytes(daten[i + 2:i + 4], "big")
        if laenge < 2 or i + 2 + laenge > len(daten):
            raise Fehler(_KAPUTT)
        if not (marker == 0xE1 or 0xE3 <= marker <= 0xEF or marker == 0xFE):
            aus += daten[i:i + 2 + laenge]
        i += 2 + laenge
    raise Fehler(_KAPUTT)


def _mahlzeit(mahlzeit: str) -> str:
    if mahlzeit not in dict(MAHLZEITEN):
        raise Fehler("Bitte eine Mahlzeit wählen.")
    return mahlzeit


def speichern(conn: sqlite3.Connection, nutzer_id: int, datum: date, mahlzeit: str, daten: bytes) -> int:
    """Ein weiteres Foto zu einer Mahlzeit ablegen (höchstens MAX_JE_MAHLZEIT). Gibt die neue id zurück
    (ids werden nie wieder vergeben, damit der Browser ein Foto ewig zwischenspeichern darf)."""
    mahlzeit = _mahlzeit(mahlzeit)
    anzahl = conn.execute(
        "SELECT COUNT(*) FROM fotos WHERE nutzer_id = ? AND datum = ? AND mahlzeit = ?",
        (nutzer_id, datum.isoformat(), mahlzeit),
    ).fetchone()[0]
    if anzahl >= MAX_JE_MAHLZEIT:
        raise Fehler(f"Höchstens {MAX_JE_MAHLZEIT} Fotos je Mahlzeit. Lösch erst eins.")
    daten = ohne_zusatz(daten)
    relativ = f"{nutzer_id}/{secrets.token_hex(12)}.jpg"
    ziel = config.foto_dir() / relativ
    ziel.parent.mkdir(parents=True, exist_ok=True)
    halb = ziel.with_suffix(".tmp")
    halb.write_bytes(daten)
    halb.replace(ziel)  # erst ganz geschrieben, dann unter dem echten Namen
    try:
        return conn.execute(
            "INSERT INTO fotos (nutzer_id, datum, mahlzeit, datei, bytes, erstellt) VALUES (?, ?, ?, ?, ?, ?)",
            (nutzer_id, datum.isoformat(), mahlzeit, relativ, len(daten), zeit.stempel()),
        ).lastrowid
    except BaseException:
        ziel.unlink(missing_ok=True)
        raise


def loeschen(conn: sqlite3.Connection, nutzer_id: int, foto_id: int) -> bool:
    """Löscht Eintrag und Datei, aber nur ein eigenes Foto. True, wenn es eins gab."""
    zeile = conn.execute("SELECT datei FROM fotos WHERE id = ? AND nutzer_id = ?", (foto_id, nutzer_id)).fetchone()
    if zeile is None:
        return False
    conn.execute("DELETE FROM fotos WHERE id = ? AND nutzer_id = ?", (foto_id, nutzer_id))
    (config.foto_dir() / zeile["datei"]).unlink(missing_ok=True)
    return True


def vom_tag(conn: sqlite3.Connection, nutzer_id: int, datum: date) -> dict[str, list[sqlite3.Row]]:
    """Die eigenen Fotos eines Tages: Mahlzeit → Fotos (älteste zuerst). Mahlzeiten ohne Foto fehlen."""
    ergebnis: dict[str, list[sqlite3.Row]] = {}
    for z in conn.execute("SELECT * FROM fotos WHERE nutzer_id = ? AND datum = ? ORDER BY id",
                          (nutzer_id, datum.isoformat())):
        ergebnis.setdefault(z["mahlzeit"], []).append(z)
    return ergebnis


def foto(conn: sqlite3.Connection, nutzer_id: int, foto_id: int) -> sqlite3.Row | None:
    """Ein eigenes Foto (fremde gibt es für niemanden)."""
    return conn.execute("SELECT * FROM fotos WHERE id = ? AND nutzer_id = ?", (foto_id, nutzer_id)).fetchone()


def datei(zeile: sqlite3.Row) -> Path | None:
    """Pfad zur Datei, None wenn sie fehlt."""
    pfad = config.foto_dir() / zeile["datei"]
    return pfad if pfad.is_file() else None
