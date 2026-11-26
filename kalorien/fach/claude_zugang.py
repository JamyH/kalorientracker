"""Zugang für Claude: ein geheimer Konnektor-Link je Nutzer (`/mcp/<token>`).

Wer den Link hat, kann über Claude das Tagebuch dieses einen Nutzers lesen, seine Fotos ansehen und eintragen.
Gespeichert wird nur der Hash. Ein neuer Link ersetzt den alten, „Abschalten“ löscht ihn, Passwort ändern oder
zurücksetzen auch (`konten._neues_passwort`).
"""
from __future__ import annotations

import hashlib
import secrets
import sqlite3

from kalorien.kern import zeit


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def anlegen(conn: sqlite3.Connection, nutzer_id: int) -> str:
    """Neuer Link (der alte gilt ab sofort nicht mehr). Gibt das Geheimnis zurück, es wird nur jetzt gezeigt."""
    token = secrets.token_urlsafe(32)
    conn.execute("DELETE FROM claude_zugaenge WHERE nutzer_id = ?", (nutzer_id,))
    conn.execute(
        "INSERT INTO claude_zugaenge (token_hash, nutzer_id, erstellt) VALUES (?, ?, ?)",
        (_hash(token), nutzer_id, zeit.stempel()),
    )
    return token


def abschalten(conn: sqlite3.Connection, nutzer_id: int) -> bool:
    return conn.execute("DELETE FROM claude_zugaenge WHERE nutzer_id = ?", (nutzer_id,)).rowcount > 0


def stand(conn: sqlite3.Connection, nutzer_id: int) -> sqlite3.Row | None:
    """Ob es einen Link gibt, seit wann und wann Claude zuletzt da war."""
    return conn.execute("SELECT erstellt, zuletzt FROM claude_zugaenge WHERE nutzer_id = ?", (nutzer_id,)).fetchone()


def nutzer(conn: sqlite3.Connection, token: str | None) -> sqlite3.Row | None:
    """Das Konto zum Link (oder None) und „zuletzt benutzt“ merken."""
    if not token:
        return None
    h = _hash(token)
    person = conn.execute(
        "SELECT n.* FROM claude_zugaenge z JOIN nutzer n ON n.id = z.nutzer_id WHERE z.token_hash = ?", (h,)
    ).fetchone()
    if person is not None:
        conn.execute("UPDATE claude_zugaenge SET zuletzt = ? WHERE token_hash = ?", (zeit.stempel(), h))
    return person
