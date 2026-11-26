"""Upload-Link für ein Foto, den Claude über den Konnektor schickt.

Warum: In claude.ai sieht Claude ein Foto aus dem Chat, kann die Datei aber nicht an einen Konnektor weitergeben.
Also gibt Claude dem Nutzer einen Link: antippen, Foto wählen, fertig, es landet bei der Mahlzeit.

Der Link gilt 30 Minuten, nur zum Hochladen (nicht zum Ansehen), nur für ein Konto, einen Tag und eine Mahlzeit.
Nichts davon steht in der Datenbank: der Link trägt Konto, Tag, Mahlzeit und Ablauf selbst und ist unterschrieben
mit dem (gehashten) Konnektor-Link des Kontos. Wird der Konnektor abgeschaltet oder neu erstellt (auch beim
Passwort-Wechsel), gilt kein alter Foto-Link mehr.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import sqlite3
from datetime import date, timedelta

from kalorien.fach.tagebuch import MAHLZEITEN
from kalorien.kern import zeit
from kalorien.kern.pruefen import Fehler

GUELTIG = timedelta(minutes=30)


def _b64(daten: bytes) -> str:
    return base64.urlsafe_b64encode(daten).decode().rstrip("=")


def _aus_b64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _schluessel(conn: sqlite3.Connection, nutzer_id: int) -> bytes | None:
    zeile = conn.execute("SELECT token_hash FROM claude_zugaenge WHERE nutzer_id = ?", (nutzer_id,)).fetchone()
    return zeile[0].encode() if zeile else None


def _unterschrift(schluessel: bytes, inhalt: str) -> bytes:
    return hmac.new(schluessel, b"foto-link|" + inhalt.encode(), hashlib.sha256).digest()[:18]


def erstellen(conn: sqlite3.Connection, nutzer_id: int, datum: date, mahlzeit: str) -> str:
    """Neuer Link-Teil (für `/foto/link/<…>`). Nur mit eingerichtetem Konnektor."""
    if mahlzeit not in dict(MAHLZEITEN):
        raise Fehler("Bitte eine Mahlzeit wählen (fruehstueck, mittag, abend, snack).")
    schluessel = _schluessel(conn, nutzer_id)
    if schluessel is None:
        raise Fehler("Kein Konnektor eingerichtet.")
    ablauf = int((zeit.jetzt() + GUELTIG).timestamp())
    inhalt = f"{nutzer_id}.{datum.isoformat()}.{mahlzeit}.{ablauf}"
    return f"{_b64(inhalt.encode())}.{_b64(_unterschrift(schluessel, inhalt))}"


def pruefen(conn: sqlite3.Connection, link: str) -> tuple[int, date, str] | None:
    """(nutzer_id, Tag, Mahlzeit), wenn der Link echt und nicht abgelaufen ist, sonst None."""
    try:
        teil_inhalt, teil_unterschrift = link.split(".")
        inhalt = _aus_b64(teil_inhalt).decode()
        unterschrift = _aus_b64(teil_unterschrift)
        nutzer_text, datum_text, mahlzeit, ablauf_text = inhalt.split(".")
        nutzer_id, ablauf, datum = int(nutzer_text), int(ablauf_text), date.fromisoformat(datum_text)
    except (ValueError, UnicodeDecodeError):
        return None
    schluessel = _schluessel(conn, nutzer_id)
    if schluessel is None or not hmac.compare_digest(unterschrift, _unterschrift(schluessel, inhalt)):
        return None
    if ablauf < zeit.jetzt().timestamp() or mahlzeit not in dict(MAHLZEITEN):
        return None
    return nutzer_id, datum, mahlzeit
