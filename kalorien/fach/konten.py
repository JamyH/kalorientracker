"""Konten: Einladungen, Passwörter (scrypt), Anmeldung mit Sperre, Sitzungen, Passwort ändern/zurücksetzen.

Codes und Sitzungs-Tokens stehen nur als Hash in der Datenbank. Das erste Konto wird Admin.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from datetime import timedelta

from kalorien.kern import zeit
from kalorien.kern.pruefen import Fehler, text

SITZUNG_TAGE = 30
EINLADUNG_TAGE = 7
SPERRE_VERSUCHE = 5
SPERRE_MINUTEN = 15
PASSWORT_MIN = 8
RUECKSETZEN_STUNDEN = 48


def _hash(wert: str) -> str:
    return hashlib.sha256(wert.encode()).hexdigest()


def passwort_hash(passwort: str) -> str:
    salz = secrets.token_bytes(16)
    h = hashlib.scrypt(passwort.encode(), salt=salz, n=2**14, r=8, p=1)
    return f"scrypt${salz.hex()}${h.hex()}"


def passwort_stimmt(passwort: str, gespeichert: str) -> bool:
    try:
        _, salz, h = gespeichert.split("$")
        probe = hashlib.scrypt(passwort.encode(), salt=bytes.fromhex(salz), n=2**14, r=8, p=1)
    except ValueError:
        return False
    return hmac.compare_digest(probe.hex(), h)


def _passwort_pruefen(passwort: str) -> None:
    if len(passwort or "") < PASSWORT_MIN:
        raise Fehler(f"Das Passwort braucht mindestens {PASSWORT_MIN} Zeichen.")


def einladung_anlegen(conn: sqlite3.Connection, von: int | None = None, tage: int = EINLADUNG_TAGE) -> str:
    code = secrets.token_urlsafe(16)
    conn.execute(
        "INSERT INTO einladungen (code_hash, erstellt_von, erstellt, gueltig_bis) VALUES (?, ?, ?, ?)",
        (_hash(code), von, zeit.stempel(), zeit.stempel(timedelta(days=tage))),
    )
    return code


def einladung_gueltig(conn: sqlite3.Connection, code: str) -> bool:
    zeile = conn.execute(
        "SELECT 1 FROM einladungen WHERE code_hash = ? AND eingeloest_von IS NULL AND gueltig_bis > ?",
        (_hash(code or ""), zeit.stempel()),
    ).fetchone()
    return zeile is not None


def konto_anlegen(conn: sqlite3.Connection, code: str, name: str, passwort: str) -> int:
    if not einladung_gueltig(conn, code):
        raise Fehler("Diese Einladung gilt nicht mehr. Bitte um einen neuen Link.")
    name = text(name, "Name", 30)
    if len(name) < 2:
        raise Fehler("Der Name braucht mindestens 2 Zeichen.")
    _passwort_pruefen(passwort)
    if conn.execute("SELECT 1 FROM nutzer WHERE name = ?", (name,)).fetchone():
        raise Fehler("Den Namen gibt es schon. Bitte einen anderen nehmen.")
    erster = conn.execute("SELECT COUNT(*) FROM nutzer").fetchone()[0] == 0
    nutzer_id = conn.execute(
        "INSERT INTO nutzer (name, passwort_hash, ist_admin, erstellt) VALUES (?, ?, ?, ?)",
        (name, passwort_hash(passwort), int(erster), zeit.stempel()),
    ).lastrowid
    conn.execute("UPDATE einladungen SET eingeloest_von = ? WHERE code_hash = ?", (nutzer_id, _hash(code)))
    return nutzer_id


def sitzung_anlegen(conn: sqlite3.Connection, nutzer_id: int) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO sitzungen (token_hash, nutzer_id, erstellt, gueltig_bis) VALUES (?, ?, ?, ?)",
        (_hash(token), nutzer_id, zeit.stempel(), zeit.stempel(timedelta(days=SITZUNG_TAGE))),
    )
    return token


def anmelden(conn: sqlite3.Connection, name: str, passwort: str) -> str:
    """Gibt bei Erfolg ein Sitzungs-Token zurück. Nach 5 Fehlversuchen 15 Minuten Sperre für den Namen."""
    name = " ".join((name or "").split())
    jetzt = zeit.stempel()
    conn.execute("DELETE FROM anmelde_versuche WHERE zeit < ?", (zeit.stempel(-timedelta(minutes=SPERRE_MINUTEN)),))
    conn.execute("DELETE FROM sitzungen WHERE gueltig_bis < ?", (jetzt,))
    versuche = conn.execute("SELECT COUNT(*) FROM anmelde_versuche WHERE name = ?", (name,)).fetchone()[0]
    if versuche >= SPERRE_VERSUCHE:
        raise Fehler(f"Zu viele Fehlversuche. Bitte in {SPERRE_MINUTEN} Minuten noch einmal.")
    nutzer = conn.execute("SELECT id, passwort_hash FROM nutzer WHERE name = ?", (name,)).fetchone()
    if nutzer is None or not passwort_stimmt(passwort or "", nutzer["passwort_hash"]):
        conn.execute("INSERT INTO anmelde_versuche (name, zeit) VALUES (?, ?)", (name, jetzt))
        raise Fehler("Name oder Passwort stimmt nicht.")
    conn.execute("DELETE FROM anmelde_versuche WHERE name = ?", (name,))
    return sitzung_anlegen(conn, nutzer["id"])


def sitzung(conn: sqlite3.Connection, token: str | None) -> sqlite3.Row | None:
    """Der angemeldete Nutzer zu einem Token, sonst None."""
    if not token:
        return None
    return conn.execute(
        "SELECT n.id, n.name, n.ist_admin FROM sitzungen s JOIN nutzer n ON n.id = s.nutzer_id "
        "WHERE s.token_hash = ? AND s.gueltig_bis > ?",
        (_hash(token), zeit.stempel()),
    ).fetchone()


def abmelden(conn: sqlite3.Connection, token: str | None) -> None:
    if token:
        conn.execute("DELETE FROM sitzungen WHERE token_hash = ?", (_hash(token),))


# ---------- Passwort ändern und zurücksetzen ----------

def _neues_passwort(conn: sqlite3.Connection, nutzer_id: int, neu: str) -> str:
    """Setzt das Passwort, meldet das Konto überall ab und gibt eine neue Sitzung für dieses Gerät zurück."""
    _passwort_pruefen(neu)
    conn.execute("UPDATE nutzer SET passwort_hash = ? WHERE id = ?", (passwort_hash(neu), nutzer_id))
    conn.execute("DELETE FROM sitzungen WHERE nutzer_id = ?", (nutzer_id,))
    conn.execute("DELETE FROM claude_zugaenge WHERE nutzer_id = ?", (nutzer_id,))  # auch Claude muss neu verbunden werden
    conn.execute(
        "DELETE FROM anmelde_versuche WHERE name = (SELECT name FROM nutzer WHERE id = ?)", (nutzer_id,)
    )
    return sitzung_anlegen(conn, nutzer_id)


def passwort_aendern(conn: sqlite3.Connection, nutzer_id: int, alt: str, neu: str) -> str:
    """Mit dem alten Passwort ein neues setzen. Andere Geräte werden abgemeldet."""
    gespeichert = conn.execute("SELECT passwort_hash FROM nutzer WHERE id = ?", (nutzer_id,)).fetchone()
    if gespeichert is None or not passwort_stimmt(alt or "", gespeichert[0]):
        raise Fehler("Das bisherige Passwort stimmt nicht.")
    return _neues_passwort(conn, nutzer_id, neu)


def ruecksetzen_anlegen(conn: sqlite3.Connection, nutzer_id: int, von: int | None = None) -> str:
    """Link-Code zum Zurücksetzen (gilt 48 Stunden, einmal). Ältere offene Codes für das Konto gelten nicht mehr."""
    if conn.execute("SELECT 1 FROM nutzer WHERE id = ?", (nutzer_id,)).fetchone() is None:
        raise Fehler("Das Konto gibt es nicht.")
    conn.execute("DELETE FROM ruecksetzungen WHERE nutzer_id = ? AND benutzt IS NULL", (nutzer_id,))
    code = secrets.token_urlsafe(16)
    conn.execute(
        "INSERT INTO ruecksetzungen (code_hash, nutzer_id, erstellt_von, erstellt, gueltig_bis) VALUES (?, ?, ?, ?, ?)",
        (_hash(code), nutzer_id, von, zeit.stempel(), zeit.stempel(timedelta(hours=RUECKSETZEN_STUNDEN))),
    )
    return code


def ruecksetzen_fuer(conn: sqlite3.Connection, code: str) -> sqlite3.Row | None:
    """Das Konto zu einem gültigen Code (id, name), sonst None."""
    return conn.execute(
        "SELECT n.id, n.name FROM ruecksetzungen r JOIN nutzer n ON n.id = r.nutzer_id "
        "WHERE r.code_hash = ? AND r.benutzt IS NULL AND r.gueltig_bis > ?",
        (_hash(code or ""), zeit.stempel()),
    ).fetchone()


def zuruecksetzen(conn: sqlite3.Connection, code: str, neu: str) -> str:
    """Neues Passwort über den Link. Gibt eine Sitzung zurück (man ist danach gleich angemeldet)."""
    nutzer = ruecksetzen_fuer(conn, code)
    if nutzer is None:
        raise Fehler("Dieser Link gilt nicht mehr. Bitte um einen neuen.")
    token = _neues_passwort(conn, nutzer["id"], neu)
    conn.execute("UPDATE ruecksetzungen SET benutzt = ? WHERE code_hash = ?", (zeit.stempel(), _hash(code)))
    return token


def alle(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT id, name FROM nutzer ORDER BY name").fetchall()
