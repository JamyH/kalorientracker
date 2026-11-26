"""Freunde: alle, die den Tracker nutzen, sehen voneinander, ob heute getrackt wurde, was, und die Streak,
dazu ob und was trainiert wurde.

Nur Lesen. Ändern kann jeder weiterhin nur sein eigenes Tagebuch (siehe `tagebuch.py`).
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from kalorien.fach import tagebuch, training, verbrauch


def streak(tage: set[date], heute: date) -> int:
    """Tage am Stück mit mindestens einem Eintrag. Ist heute noch leer, zählt es ab gestern
    (die Streak reißt erst, wenn der ganze Tag ohne Eintrag vorbei ist)."""
    d = heute if heute in tage else heute - timedelta(days=1)
    anzahl = 0
    while d in tage:
        anzahl += 1
        d -= timedelta(days=1)
    return anzahl


def _tage_mit_eintrag(conn: sqlite3.Connection, heute: date) -> dict[int, set[date]]:
    tage: dict[int, set[date]] = {}
    for nutzer_id, datum in conn.execute(
        "SELECT DISTINCT nutzer_id, datum FROM eintraege WHERE datum <= ?", (heute.isoformat(),)
    ):
        tage.setdefault(nutzer_id, set()).add(date.fromisoformat(datum))
    return tage


def uebersicht(conn: sqlite3.Connection, nutzer_id: int, heute: date) -> list[dict]:
    """Alle Konten: man selbst zuerst, dann wer heute schon getrackt hat, dann nach Streak."""
    tage = _tage_mit_eintrag(conn, heute)
    heute_summe = {
        z[0]: (z[1], z[2]) for z in conn.execute(
            "SELECT nutzer_id, SUM(kcal), COUNT(*) FROM eintraege WHERE datum = ? GROUP BY nutzer_id",
            (heute.isoformat(),),
        )
    }
    saetze = dict(conn.execute("SELECT nutzer_id, COUNT(*) FROM saetze WHERE datum = ? GROUP BY nutzer_id",
                               (heute.isoformat(),)).fetchall())
    liste = []
    for n in conn.execute("SELECT id, name FROM nutzer ORDER BY name"):
        kcal, anzahl = heute_summe.get(n["id"], (0.0, 0))
        ziel = tagebuch.ziel_am(conn, n["id"], heute)
        sport = verbrauch.kcal_schaetzung(conn, n["id"], heute) or 0.0 if n["id"] in saetze else 0.0
        liste.append({
            "id": n["id"], "name": n["name"], "ich": n["id"] == nutzer_id, "kcal": kcal, "eintraege": anzahl,
            "ziel": ziel["kcal"] if ziel else None, "sport": sport, "streak": streak(tage.get(n["id"], set()), heute),
            "saetze": saetze.get(n["id"], 0),
        })
    liste.sort(key=lambda x: (not x["ich"], x["eintraege"] == 0, -x["streak"]))
    return liste


def freund(conn: sqlite3.Connection, freund_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT id, name FROM nutzer WHERE id = ?", (freund_id,)).fetchone()


def tag_von(conn: sqlite3.Connection, freund_id: int, heute: date) -> dict:
    """Der heutige Tag eines anderen (nur zum Ansehen) samt Streak und Training."""
    daten = tagebuch.tag(conn, freund_id, heute)
    tage = {
        date.fromisoformat(d) for (d,) in conn.execute(
            "SELECT DISTINCT datum FROM eintraege WHERE nutzer_id = ? AND datum <= ?", (freund_id, heute.isoformat())
        )
    }
    return {**daten, "streak": streak(tage, heute), "training": training.tag(conn, freund_id, heute),
            "sport": verbrauch.kcal_schaetzung(conn, freund_id, heute) or 0.0}
