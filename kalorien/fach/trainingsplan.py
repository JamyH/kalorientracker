"""Was um die Sätze herum geplant wird, alles je Nutzer und privat: die Übungen eines Tages (Reihenfolge, geplante
Sätze, Supersätze, tauschen, entfernen), das Training selbst (Start, Ende, Notiz), was man sich je Übung merkt
(Notiz, Pause) und Vorlagen („Push-Tag“, „wie letztes Mal“).

Jede Funktion bekommt die `nutzer_id` und fasst nur dessen Daten an.
"""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta, timezone

from kalorien.fach import training
from kalorien.kern import zeit
from kalorien.kern.pruefen import Fehler, text, zahl

STANDARD_SAETZE = 3
STANDARD_PAUSE_S = 90
LAEUFT_HOECHSTENS = timedelta(hours=3)  # so lange nach dem letzten Satz gilt ein Training noch als „läuft“


# ---------- Übungen eines Tages ----------

def _zeile(conn, nutzer_id: int, datum: date, uebung_id: int):
    return conn.execute("SELECT * FROM training_uebungen WHERE nutzer_id = ? AND datum = ? AND uebung_id = ?",
                        (nutzer_id, datum.isoformat(), uebung_id)).fetchone()


def _ziele_von_frueher(conn, nutzer_id: int, uebung, datum: date) -> tuple[int, int | None]:
    """Geplante Sätze und Wiederholungen wie beim letzten Mal, sonst 3 Sätze (Cardio: 1)."""
    if uebung["cardio"]:
        return 1, None
    frueher = training.letztes_mal(conn, nutzer_id, uebung["id"], datum)
    arbeit = training.arbeitssaetze(frueher[1]) if frueher else []
    if not arbeit:
        return STANDARD_SAETZE, None
    return len(arbeit), arbeit[0]["wiederholungen"]


def hinzufuegen(conn: sqlite3.Connection, nutzer_id: int, datum: date, uebung_id: int, ziel_saetze: int | None = None,
                ziel_wdh: int | None = None, supersatz: bool = False) -> bool:
    """Übung hinten an den Tag hängen (noch ohne Satz). Ergebnis: False, wenn sie schon dabei war."""
    u = training.uebung(conn, uebung_id)
    if u is None:
        raise Fehler("Die Übung gibt es nicht mehr.")
    if _zeile(conn, nutzer_id, datum, uebung_id) is not None:
        return False
    if ziel_saetze is None:
        ziel_saetze, frueher_wdh = _ziele_von_frueher(conn, nutzer_id, u, datum)
        ziel_wdh = ziel_wdh if ziel_wdh is not None else frueher_wdh
    conn.execute(
        "INSERT INTO training_uebungen (nutzer_id, datum, uebung_id, pos, ziel_saetze, ziel_wdh, supersatz) "
        "VALUES (?, ?, ?, (SELECT COALESCE(MAX(pos), 0) + 1 FROM training_uebungen WHERE nutzer_id = ? AND datum = ?), "
        "?, ?, ?)",
        (nutzer_id, datum.isoformat(), uebung_id, nutzer_id, datum.isoformat(), ziel_saetze, ziel_wdh, int(supersatz)),
    )
    return True


def ziel_setzen(conn: sqlite3.Connection, nutzer_id: int, datum: date, uebung_id: int, saetze) -> None:
    """Wie viele Sätze geplant sind (1–20). Hängt die Übung an den Tag, falls sie noch fehlt."""
    anzahl = zahl(saetze, "Geplante Sätze", 1, 20)
    hinzufuegen(conn, nutzer_id, datum, uebung_id)
    conn.execute("UPDATE training_uebungen SET ziel_saetze = ? WHERE nutzer_id = ? AND datum = ? AND uebung_id = ?",
                 (int(anzahl), nutzer_id, datum.isoformat(), uebung_id))


def _ordnen(conn, nutzer_id: int, datum: date) -> list:
    """Positionen 1, 2, 3 … ohne Lücken, in der jetzigen Reihenfolge."""
    zeilen = conn.execute("SELECT id FROM training_uebungen WHERE nutzer_id = ? AND datum = ? ORDER BY pos, id",
                          (nutzer_id, datum.isoformat())).fetchall()
    for pos, z in enumerate(zeilen, 1):
        conn.execute("UPDATE training_uebungen SET pos = ? WHERE id = ?", (pos, z["id"]))
    return [z["id"] for z in zeilen]


def verschieben(conn: sqlite3.Connection, nutzer_id: int, datum: date, uebung_id: int, richtung: int) -> bool:
    """Eine Stelle früher (−1) oder später (+1). Ergebnis: False, wenn es nicht weiter geht."""
    z = _zeile(conn, nutzer_id, datum, uebung_id)
    if z is None:
        return False
    ids = _ordnen(conn, nutzer_id, datum)
    i = ids.index(z["id"])
    j = i + (1 if richtung > 0 else -1)
    if not 0 <= j < len(ids):
        return False
    ids[i], ids[j] = ids[j], ids[i]
    for pos, zeile_id in enumerate(ids, 1):
        conn.execute("UPDATE training_uebungen SET pos = ? WHERE id = ?", (pos, zeile_id))
    return True


def supersatz_umschalten(conn: sqlite3.Connection, nutzer_id: int, datum: date, uebung_id: int) -> bool:
    """Im Wechsel mit der Übung davor (an/aus). Ergebnis: ist es jetzt ein Supersatz? Die erste Übung kann nicht."""
    z = _zeile(conn, nutzer_id, datum, uebung_id)
    if z is None or _ordnen(conn, nutzer_id, datum)[0] == z["id"]:
        raise Fehler("Ein Supersatz braucht eine Übung davor.")
    an = not z["supersatz"]
    conn.execute("UPDATE training_uebungen SET supersatz = ? WHERE id = ?", (int(an), z["id"]))
    return an


def tauschen(conn: sqlite3.Connection, nutzer_id: int, datum: date, alt_id: int, neu_id: int) -> None:
    """Übung durch eine andere ersetzen. Die Sätze dieses Tages wandern mit (falsche Übung erwischt)."""
    neu = training.uebung(conn, neu_id)
    if neu is None:
        raise Fehler("Die Übung gibt es nicht mehr.")
    if alt_id == neu_id:
        return
    if _zeile(conn, nutzer_id, datum, neu_id) is not None:
        raise Fehler(f"„{neu['name']}“ ist an diesem Tag schon dabei.")
    if _zeile(conn, nutzer_id, datum, alt_id) is None:
        raise Fehler("Die Übung ist an diesem Tag nicht dabei.")
    conn.execute("UPDATE training_uebungen SET uebung_id = ? WHERE nutzer_id = ? AND datum = ? AND uebung_id = ?",
                 (neu_id, nutzer_id, datum.isoformat(), alt_id))
    conn.execute("UPDATE saetze SET uebung_id = ?, name = ? WHERE nutzer_id = ? AND datum = ? AND uebung_id = ?",
                 (neu_id, neu["name"], nutzer_id, datum.isoformat(), alt_id))


def entfernen(conn: sqlite3.Connection, nutzer_id: int, datum: date, uebung_id: int) -> int:
    """Übung samt ihren Sätzen an diesem Tag herausnehmen. Ergebnis: wie viele Sätze mit weg sind."""
    weg = conn.execute("DELETE FROM saetze WHERE nutzer_id = ? AND datum = ? AND uebung_id = ?",
                       (nutzer_id, datum.isoformat(), uebung_id)).rowcount
    conn.execute("DELETE FROM training_uebungen WHERE nutzer_id = ? AND datum = ? AND uebung_id = ?",
                 (nutzer_id, datum.isoformat(), uebung_id))
    _ordnen(conn, nutzer_id, datum)
    return weg


def gruppen(uebungen: list[dict]) -> list[list[dict]]:
    """Übungen eines Tages in Gruppen: ein Supersatz ist eine Gruppe, jede andere Übung allein."""
    teile: list[list[dict]] = []
    for u in uebungen:
        if u["supersatz"] and teile:
            teile[-1].append(u)
        else:
            teile.append([u])
    return teile


def supersatz_weiter(uebungen: list[dict], uebung_id: int) -> int | None:
    """Nach einem Satz im Supersatz: die nächste Übung der Gruppe, die noch Sätze offen hat (sonst None = Pause)."""
    for gruppe in gruppen(uebungen):
        ids = [u["uebung_id"] for u in gruppe]
        if uebung_id not in ids or len(gruppe) < 2:
            continue
        i = ids.index(uebung_id)
        for u in gruppe[i + 1:] + gruppe[:i]:
            if len(training.arbeitssaetze(u["saetze"])) < (u["ziel_saetze"] or STANDARD_SAETZE):
                return u["uebung_id"]
    return None


# ---------- Das Training selbst: Start, Ende, Notiz ----------

def einheit(conn: sqlite3.Connection, nutzer_id: int, datum: date) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM trainings WHERE nutzer_id = ? AND datum = ?",
                        (nutzer_id, datum.isoformat())).fetchone()


def starten(conn: sqlite3.Connection, nutzer_id: int, datum: date) -> None:
    """Training läuft ab jetzt (nur heute). Nach „Beenden“ geht es damit weiter."""
    if datum != zeit.heute():
        raise Fehler("Starten geht nur heute.")
    conn.execute("INSERT INTO trainings (nutzer_id, datum, start) VALUES (?, ?, ?) "
                 "ON CONFLICT(nutzer_id, datum) DO UPDATE SET start = COALESCE(start, excluded.start), ende = NULL",
                 (nutzer_id, datum.isoformat(), zeit.stempel()))


def beenden(conn: sqlite3.Connection, nutzer_id: int, datum: date) -> None:
    t = einheit(conn, nutzer_id, datum)
    if t is None or not t["start"]:
        raise Fehler("Das Training läuft gar nicht.")
    conn.execute("UPDATE trainings SET ende = ? WHERE nutzer_id = ? AND datum = ?",
                 (zeit.stempel(), nutzer_id, datum.isoformat()))


def notiz_setzen(conn: sqlite3.Connection, nutzer_id: int, datum: date, notiz) -> None:
    notiz = str(notiz or "").strip()[:500]
    conn.execute("INSERT INTO trainings (nutzer_id, datum, notiz) VALUES (?, ?, ?) "
                 "ON CONFLICT(nutzer_id, datum) DO UPDATE SET notiz = excluded.notiz",
                 (nutzer_id, datum.isoformat(), notiz))


def _zeitpunkt(stempel: str) -> datetime:
    return datetime.fromisoformat(stempel).replace(tzinfo=timezone.utc)


def uhr(conn: sqlite3.Connection, nutzer_id: int, datum: date) -> dict:
    """Stand der Trainings-Uhr: {"laeuft", "start" (ISO, UTC), "minuten" (bei Start und Ende, sonst None)}."""
    t = einheit(conn, nutzer_id, datum)
    if t is None or not t["start"]:
        return {"laeuft": False, "start": None, "minuten": None}
    if t["ende"]:
        return {"laeuft": False, "start": t["start"],
                "minuten": max(0.0, (_zeitpunkt(t["ende"]) - _zeitpunkt(t["start"])).total_seconds() / 60)}
    zuletzt = conn.execute("SELECT MAX(erstellt) FROM saetze WHERE nutzer_id = ? AND datum = ?",
                           (nutzer_id, datum.isoformat())).fetchone()[0] or t["start"]
    jetzt = datetime.now(timezone.utc)
    laeuft = datum == zeit.heute() and jetzt - _zeitpunkt(max(zuletzt, t["start"])) < LAEUFT_HOECHSTENS
    return {"laeuft": laeuft, "start": t["start"], "minuten": None}


# ---------- Was man sich je Übung merkt ----------

def meine(conn: sqlite3.Connection, nutzer_id: int, uebung_id: int) -> dict:
    z = conn.execute("SELECT notiz, pause_s FROM meine_uebungen WHERE nutzer_id = ? AND uebung_id = ?",
                     (nutzer_id, uebung_id)).fetchone()
    return {"notiz": z["notiz"] if z else "", "pause_s": (z["pause_s"] if z else None) or STANDARD_PAUSE_S}


def notiz_merken(conn: sqlite3.Connection, nutzer_id: int, uebung_id: int, notiz) -> None:
    notiz = str(notiz or "").strip()[:300]
    conn.execute("INSERT INTO meine_uebungen (nutzer_id, uebung_id, notiz) VALUES (?, ?, ?) "
                 "ON CONFLICT(nutzer_id, uebung_id) DO UPDATE SET notiz = excluded.notiz", (nutzer_id, uebung_id, notiz))


def pause_merken(conn: sqlite3.Connection, nutzer_id: int, uebung_id: int, sekunden) -> int:
    s = int(zahl(sekunden, "Pause in Sekunden", 15, 900))
    conn.execute("INSERT INTO meine_uebungen (nutzer_id, uebung_id, pause_s) VALUES (?, ?, ?) "
                 "ON CONFLICT(nutzer_id, uebung_id) DO UPDATE SET pause_s = excluded.pause_s", (nutzer_id, uebung_id, s))
    return s


# ---------- Vorlagen und „wie letztes Mal“ ----------

def _plan_aus_tag(conn, nutzer_id: int, datum: date) -> list[tuple]:
    """(uebung_id, ziel_saetze, ziel_wdh, supersatz) für jede Übung des Tages: so viele Sätze wie gemacht
    (ohne Aufwärmen), sonst wie geplant."""
    plan = []
    for u in training.tag(conn, nutzer_id, datum):
        if u["zeile_id"] is None:
            continue
        arbeit = training.arbeitssaetze(u["saetze"])
        saetze = len(arbeit) or u["ziel_saetze"] or (1 if u["cardio"] else STANDARD_SAETZE)
        wdh = (arbeit[0]["wiederholungen"] if arbeit else None) or u["ziel_wdh"]
        plan.append((u["uebung_id"], saetze, wdh, int(u["supersatz"])))
    return plan


def vorlagen(conn: sqlite3.Connection, nutzer_id: int) -> list[dict]:
    """Eigene Vorlagen, A–Z, jede mit den Namen ihrer Übungen."""
    ergebnis = []
    for v in conn.execute("SELECT * FROM vorlagen WHERE nutzer_id = ? ORDER BY name COLLATE NOCASE", (nutzer_id,)):
        namen = [n for (n,) in conn.execute("SELECT u.name FROM vorlage_uebungen vu JOIN uebungen u ON u.id = vu.uebung_id "
                                            "WHERE vu.vorlage_id = ? ORDER BY vu.pos", (v["id"],))]
        ergebnis.append({"id": v["id"], "name": v["name"], "uebungen": namen})
    return ergebnis


def vorlage_speichern(conn: sqlite3.Connection, nutzer_id: int, datum: date, name) -> tuple[int, bool]:
    """Den Tag als Vorlage merken. Gleicher Name = die alte wird ersetzt. Ergebnis: (id, ersetzt)."""
    name = text(name, "Name der Vorlage", 40)
    plan = _plan_aus_tag(conn, nutzer_id, datum)
    if not plan:
        raise Fehler("An diesem Tag gibt es noch keine Übung für die Vorlage.")
    alt = conn.execute("SELECT id FROM vorlagen WHERE nutzer_id = ? AND name = ? COLLATE NOCASE",
                       (nutzer_id, name)).fetchone()
    if alt:
        vorlage_id = alt["id"]
        conn.execute("UPDATE vorlagen SET name = ? WHERE id = ?", (name, vorlage_id))
        conn.execute("DELETE FROM vorlage_uebungen WHERE vorlage_id = ?", (vorlage_id,))
    else:
        vorlage_id = conn.execute("INSERT INTO vorlagen (nutzer_id, name, erstellt) VALUES (?, ?, ?)",
                                  (nutzer_id, name, zeit.stempel())).lastrowid
    conn.executemany("INSERT INTO vorlage_uebungen (vorlage_id, pos, uebung_id, ziel_saetze, ziel_wdh, supersatz) "
                     "VALUES (?, ?, ?, ?, ?, ?)", [(vorlage_id, pos, *p) for pos, p in enumerate(plan, 1)])
    return vorlage_id, bool(alt)


def _einplanen(conn, nutzer_id: int, datum: date, plan) -> int:
    neu = 0
    for uebung_id, saetze, wdh, supersatz in plan:
        neu += hinzufuegen(conn, nutzer_id, datum, uebung_id, saetze, wdh, bool(supersatz))
    return neu


def vorlage_starten(conn: sqlite3.Connection, nutzer_id: int, vorlage_id: int, datum: date) -> int:
    """Die Übungen der Vorlage an den Tag hängen (was schon dabei ist, bleibt). Ergebnis: wie viele neu."""
    if conn.execute("SELECT 1 FROM vorlagen WHERE id = ? AND nutzer_id = ?", (vorlage_id, nutzer_id)).fetchone() is None:
        raise Fehler("Die Vorlage gibt es nicht mehr.")
    plan = conn.execute("SELECT uebung_id, ziel_saetze, ziel_wdh, supersatz FROM vorlage_uebungen "
                        "WHERE vorlage_id = ? ORDER BY pos", (vorlage_id,)).fetchall()
    return _einplanen(conn, nutzer_id, datum, [tuple(p) for p in plan])


def vorlage_loeschen(conn: sqlite3.Connection, nutzer_id: int, vorlage_id: int) -> bool:
    return conn.execute("DELETE FROM vorlagen WHERE id = ? AND nutzer_id = ?", (vorlage_id, nutzer_id)).rowcount > 0


def letztes_training(conn: sqlite3.Connection, nutzer_id: int, vor: date) -> date | None:
    """Der letzte Tag vor `vor`, an dem trainiert wurde."""
    d = conn.execute("SELECT MAX(datum) FROM saetze WHERE nutzer_id = ? AND datum < ?",
                     (nutzer_id, vor.isoformat())).fetchone()[0]
    return date.fromisoformat(d) if d else None


def wiederholen(conn: sqlite3.Connection, nutzer_id: int, von: date, datum: date) -> int:
    """„Wie am Montag“: die Übungen eines früheren Tages (mit so vielen Sätzen wie damals) an den Tag hängen."""
    return _einplanen(conn, nutzer_id, datum, _plan_aus_tag(conn, nutzer_id, von))
