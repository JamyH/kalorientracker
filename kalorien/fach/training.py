"""Training im Gym: Übungen (gemeinsam für alle, wie die Lebensmittel) und Sätze (je Nutzer), dazu der
Trainingstag (Übungen in ihrer Reihenfolge mit ihren Sätzen) und wie ein Satz als Text aussieht.

Geplantes (Reihenfolge, Vorlagen, Supersätze, Start/Ende) steht in `trainingsplan.py`, Bestleistungen und
Vorschläge in `fortschritt.py`, Körpergewicht und kcal in `verbrauch.py`.
Jede Funktion für Sätze bekommt die `nutzer_id` und fasst nur dessen Daten an.
"""
from __future__ import annotations

import sqlite3
from datetime import date

from kalorien.fach import doppelt
from kalorien.kern import zeit
from kalorien.kern.pruefen import Fehler, suchform, suchname, text, zahl

KATEGORIEN = {
    "brust": "Brust", "ruecken": "Rücken", "schultern": "Schultern", "arme": "Arme", "beine": "Beine",
    "waden": "Waden", "bauch": "Bauch", "cardio": "Cardio",
}
# Art eines Satzes: Aufwärmsätze zählen nicht als Bestleistung und nicht für die Sätze je Muskel
ARTEN = {"normal": "Normal", "aufwaermen": "Aufwärmen", "drop": "Drop-Satz", "versagen": "Bis zum Versagen"}
ART_KURZ = {"aufwaermen": "A", "drop": "D", "versagen": "V"}
SEITEN = {"": "Beide", "links": "Links", "rechts": "Rechts"}

# Cardio-Grundbestand (wger hat kaum brauchbares Cardio): Name, Gerät
CARDIO_GRUNDBESTAND = [
    ("Laufen", ""), ("Laufband", "Laufband"), ("Radfahren", "Fahrrad"), ("Ergometer", "Ergometer"),
    ("Rudergerät", "Rudergerät"), ("Crosstrainer", "Crosstrainer"), ("Stepper", "Stepper"),
    ("Treppensteigen", ""), ("Seilspringen", "Springseil"), ("Schwimmen", ""), ("Gehen", ""),
    ("Air Bike", "Air Bike"), ("Spinning", "Spinning-Rad"),
]


# ---------- Übungen (gemeinsam) ----------

def uebung_anlegen(
    conn: sqlite3.Connection, nutzer_id: int | None, name, koerpergewicht: bool = False, kategorie: str = "",
    muskeln: str = "", geraet: str = "", quelle: str = "eigen", quelle_code: str | None = None, lizenz: str = "",
    autor: str = "", cardio: bool = False,
) -> int:
    name = text(name, "Name der Übung")
    if cardio:
        kategorie, koerpergewicht = "cardio", False
    if kategorie and kategorie not in KATEGORIEN:
        kategorie = ""
    return conn.execute(
        "INSERT INTO uebungen (nutzer_id, name, suchname, kategorie, muskeln, geraet, koerpergewicht, quelle, "
        "quelle_code, lizenz, autor, erstellt, cardio) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (nutzer_id, name, suchname(name, geraet), kategorie, muskeln, geraet, int(bool(koerpergewicht)), quelle,
         quelle_code, lizenz, autor, zeit.stempel(), int(bool(cardio))),
    ).lastrowid


def uebung_finden(conn: sqlite3.Connection, name: str) -> sqlite3.Row | None:
    """Schon vorhandene Übung mit gleichem Namen (Groß/klein, Umlaute, Reihenfolge, Endungen egal), sonst None."""
    ziel = doppelt.schluessel(name)
    if not ziel:
        return None
    worte = ziel.split()[:6]
    wo = " AND ".join("suchname LIKE ?" for _ in worte)
    for u in conn.execute(f"SELECT * FROM uebungen WHERE {wo} ORDER BY id", [f"%{w}%" for w in worte]):
        if doppelt.schluessel(u["name"]) == ziel:
            return u
    return None


def uebung_neu(conn: sqlite3.Connection, nutzer_id: int, name, koerpergewicht: bool = False,
               cardio: bool = False) -> tuple[int, bool]:
    """Neue eigene Übung, ab sofort für alle. Gibt es sie schon, wird die vorhandene genommen.
    Ergebnis: (id, war schon da)."""
    name = text(name, "Name der Übung")
    if (da := uebung_finden(conn, name)) is not None:
        return da["id"], True
    return uebung_anlegen(conn, nutzer_id, name, koerpergewicht, cardio=cardio), False


def cardio_grundbestand(conn: sqlite3.Connection) -> int:
    """Legt die Cardio-Übungen an, die noch fehlen (ohne Konto, wie der wger-Bestand). Ergebnis: wie viele neu."""
    neu = 0
    for name, geraet in CARDIO_GRUNDBESTAND:
        if uebung_finden(conn, name) is None:
            uebung_anlegen(conn, None, name, geraet=geraet, cardio=True)
            neu += 1
    return neu


def uebung(conn: sqlite3.Connection, uebung_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM uebungen WHERE id = ?", (uebung_id,)).fetchone()


def uebung_info(u) -> str:
    """Kurz, was die Übung trainiert und womit: „Brust, Trizeps · Langhantel, Bank“."""
    was = u["muskeln"] or KATEGORIEN.get(u["kategorie"], "")
    return " · ".join(t for t in (was, u["geraet"]) if t)


def ist_langhantel(u) -> bool:
    """Für den Scheiben-Rechner: Übungen mit der Langhantel (Stange 20 kg)."""
    return "langhantel" in suchform(f"{u['geraet']} {u['name']}") or " lh" in f" {suchform(u['name'])} "


def uebungen_suchen(conn: sqlite3.Connection, nutzer_id: int, q: str = "", limit: int = 30) -> list[sqlite3.Row]:
    """Alle Wörter müssen vorkommen. Ohne Suchtext: zuletzt selbst gemacht, sonst was die anderen oft machen.

    Reihenfolge wie bei den Lebensmitteln: zuletzt selbst gemacht, bei allen beliebt, Name fängt mit dem
    Suchwort an, steht als eigenes Wort drin, kurze Namen vor langen."""
    worte = suchform(q or "").split()[:6]
    wo = " AND ".join("u.suchname LIKE ?" for _ in worte) or "(zuletzt IS NOT NULL OR beliebt > 0)"
    w = worte[0] if worte else ""
    stufe = ("CASE WHEN u.suchname LIKE ? THEN 0 WHEN ' ' || u.suchname || ' ' LIKE ? THEN 1 "
             "WHEN u.suchname LIKE ? THEN 2 ELSE 3 END")
    return conn.execute(
        "SELECT u.*, (SELECT MAX(s.erstellt) FROM saetze s WHERE s.uebung_id = u.id AND s.nutzer_id = ?) AS zuletzt, "
        "(SELECT COUNT(DISTINCT s.nutzer_id || s.datum) FROM saetze s WHERE s.uebung_id = u.id) AS beliebt "
        f"FROM uebungen u WHERE {wo} "
        f"ORDER BY zuletzt DESC NULLS LAST, beliebt DESC, {stufe}, length(u.name), u.name LIMIT ?",
        (nutzer_id, *[f"%{x}%" for x in worte], f"{w}%", f"% {w} %", f"% {w}%", limit),
    ).fetchall()


# ---------- Sätze (je Nutzer) ----------

def _gewicht(wert) -> float | None:
    kg = zahl(wert, "Gewicht", 0, 500, leer=None)
    return None if kg is None else round(kg, 2)


def _ganz(wert, feld: str, minimum: int, maximum: int, pflicht: bool = False) -> int | None:
    anzahl = zahl(wert, feld, minimum, maximum) if pflicht else zahl(wert, feld, minimum, maximum, leer=None)
    if anzahl is None:
        return None
    if anzahl != int(anzahl):
        raise Fehler(f"{feld} bitte als ganze Zahl.")
    return int(anzahl)


def _werte(u, gewicht, wiederholungen, art, rir, seite, dauer_min, strecke_km, steigung_pct=None) -> dict:
    """Prüft die Eingaben eines Satzes. Cardio: Dauer (Pflicht), Strecke und Steigung, sonst Gewicht × Wiederholungen."""
    if u["cardio"]:
        dauer = zahl(dauer_min, "Dauer in Minuten", 0.5, 600)
        km = zahl(strecke_km, "Strecke in km", 0, 500, leer=None)
        steigung = zahl(steigung_pct, "Steigung in %", 0, 40, leer=None)
        return {"gewicht_kg": None, "wiederholungen": None, "art": "normal", "rir": None, "seite": "",
                "dauer_s": round(dauer * 60), "strecke_m": None if km is None else round(km * 1000),
                "steigung_pct": round(steigung, 1) if steigung else None}
    art = art or "normal"
    if art not in ARTEN:
        raise Fehler("Unbekannte Art des Satzes.")
    if (seite or "") not in SEITEN:
        raise Fehler("Seite bitte links, rechts oder leer.")
    return {"gewicht_kg": _gewicht(gewicht), "wiederholungen": _ganz(wiederholungen, "Wiederholungen", 1, 200, True),
            "art": art, "rir": _ganz(rir, "Reserve (RIR)", 0, 10), "seite": seite or "", "dauer_s": None, "strecke_m": None,
            "steigung_pct": None}


def satz_speichern(conn: sqlite3.Connection, nutzer_id: int, datum: date, uebung_id: int, gewicht=None,
                   wiederholungen=None, satz_id: int | None = None, *, art: str = "normal", rir=None, seite: str = "",
                   dauer_min=None, strecke_km=None, anzahl=1, steigung_pct=None) -> int:
    """Neuer Satz (mit `anzahl` gleich mehrere gleiche auf einmal), oder mit `satz_id` einen eigenen ändern.
    Gewicht leer = nur Körpergewicht. Ergebnis: die id (bei mehreren die des letzten)."""
    if satz_id:
        alt = satz(conn, nutzer_id, satz_id)
        u = uebung(conn, alt["uebung_id"]) if alt is not None and alt["uebung_id"] is not None else None
        if alt is None:
            raise Fehler("Den Satz gibt es nicht mehr.")
        werte = _werte(u if u is not None else {"cardio": alt["dauer_s"] is not None}, gewicht, wiederholungen,
                       art, rir, seite, dauer_min, strecke_km, steigung_pct)
        conn.execute("UPDATE saetze SET " + ", ".join(f"{k} = ?" for k in werte) + " WHERE id = ? AND nutzer_id = ?",
                     (*werte.values(), satz_id, nutzer_id))
        return satz_id
    u = uebung(conn, uebung_id)
    if u is None:
        raise Fehler("Die Übung gibt es nicht mehr.")
    werte = _werte(u, gewicht, wiederholungen, art, rir, seite, dauer_min, strecke_km, steigung_pct)
    mal = _ganz(anzahl, "Anzahl Sätze", 1, 20) or 1
    _im_plan(conn, nutzer_id, datum, u["id"])
    if datum == zeit.heute():  # das erste Eintragen startet das Training (für Dauer und kcal)
        conn.execute("INSERT INTO trainings (nutzer_id, datum, start) VALUES (?, ?, ?) "
                     "ON CONFLICT(nutzer_id, datum) DO UPDATE SET start = COALESCE(start, excluded.start)",
                     (nutzer_id, datum.isoformat(), zeit.stempel()))
    spalten = ", ".join(werte)
    for _ in range(mal):
        neu = conn.execute(
            f"INSERT INTO saetze (nutzer_id, datum, uebung_id, name, erstellt, {spalten}) "
            f"VALUES (?, ?, ?, ?, ?{', ?' * len(werte)})",
            (nutzer_id, datum.isoformat(), u["id"], u["name"], zeit.stempel(), *werte.values()),
        ).lastrowid
    return neu


def _im_plan(conn: sqlite3.Connection, nutzer_id: int, datum: date, uebung_id: int) -> None:
    """Die Übung gehört ab dem ersten Satz zum Trainingstag (hinten angehängt)."""
    conn.execute(
        "INSERT OR IGNORE INTO training_uebungen (nutzer_id, datum, uebung_id, pos) VALUES (?, ?, ?, "
        "(SELECT COALESCE(MAX(pos), 0) + 1 FROM training_uebungen WHERE nutzer_id = ? AND datum = ?))",
        (nutzer_id, datum.isoformat(), uebung_id, nutzer_id, datum.isoformat()),
    )


def satz_loeschen(conn: sqlite3.Connection, nutzer_id: int, satz_id: int) -> bool:
    return conn.execute("DELETE FROM saetze WHERE id = ? AND nutzer_id = ?", (satz_id, nutzer_id)).rowcount > 0


def satz(conn: sqlite3.Connection, nutzer_id: int, satz_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM saetze WHERE id = ? AND nutzer_id = ?", (satz_id, nutzer_id)).fetchone()


def tag(conn: sqlite3.Connection, nutzer_id: int, datum: date) -> list[dict]:
    """Die Übungen eines Tages in ihrer Reihenfolge (auch geplante ohne Satz), jede mit ihren Sätzen.
    Sätze einer gelöschten Übung stehen hinten (ohne `zeile_id`)."""
    tag_text = datum.isoformat()
    uebungen: dict = {}
    for z in conn.execute(
        "SELECT t.*, u.name, u.koerpergewicht, u.cardio, u.kategorie FROM training_uebungen t "
        "JOIN uebungen u ON u.id = t.uebung_id WHERE t.nutzer_id = ? AND t.datum = ? ORDER BY t.pos, t.id",
        (nutzer_id, tag_text),
    ):
        uebungen[z["uebung_id"]] = {
            "zeile_id": z["id"], "uebung_id": z["uebung_id"], "name": z["name"], "koerpergewicht": bool(z["koerpergewicht"]),
            "cardio": bool(z["cardio"]), "kategorie": z["kategorie"], "ziel_saetze": z["ziel_saetze"],
            "ziel_wdh": z["ziel_wdh"], "supersatz": bool(z["supersatz"]), "saetze": [],
        }
    for s in conn.execute("SELECT s.*, COALESCE(u.koerpergewicht, 0) AS koerpergewicht FROM saetze s "
                          "LEFT JOIN uebungen u ON u.id = s.uebung_id WHERE s.nutzer_id = ? AND s.datum = ? "
                          "ORDER BY s.id", (nutzer_id, tag_text)):
        schluessel = s["uebung_id"] if s["uebung_id"] in uebungen else f"weg:{s['name']}"
        uebungen.setdefault(schluessel, {
            "zeile_id": None, "uebung_id": None, "name": s["name"], "koerpergewicht": bool(s["koerpergewicht"]),
            "cardio": s["dauer_s"] is not None, "kategorie": "", "ziel_saetze": None, "ziel_wdh": None,
            "supersatz": False, "saetze": [],
        })["saetze"].append(s)
    return list(uebungen.values())


def saetze_am(conn: sqlite3.Connection, nutzer_id: int, uebung_id: int, datum: date) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM saetze WHERE nutzer_id = ? AND uebung_id = ? AND datum = ? ORDER BY id",
                        (nutzer_id, uebung_id, datum.isoformat())).fetchall()


def letztes_mal(conn: sqlite3.Connection, nutzer_id: int, uebung_id: int, vor: date) -> tuple[date, list] | None:
    """Der letzte Tag vor `vor` mit dieser Übung und seine Sätze, sonst None."""
    zeile = conn.execute("SELECT MAX(datum) FROM saetze WHERE nutzer_id = ? AND uebung_id = ? AND datum < ?",
                         (nutzer_id, uebung_id, vor.isoformat())).fetchone()
    if not zeile[0]:
        return None
    d = date.fromisoformat(zeile[0])
    return d, saetze_am(conn, nutzer_id, uebung_id, d)


def arbeitssaetze(saetze) -> list:
    """Alles außer Aufwärmen (zählt für Bestleistung, Volumen und Sätze je Muskel)."""
    return [s for s in saetze if s["art"] != "aufwaermen"]


# ---------- als Text ----------

def kg_text(kg: float) -> str:
    return f"{kg:g}".replace(".", ",")


def dauer_text(sekunden: int) -> str:
    """„30 min“, „12:30 min“, „1:05 h“."""
    if sekunden >= 3600:
        return f"{sekunden // 3600}:{sekunden % 3600 // 60:02d} h"
    if sekunden % 60:
        return f"{sekunden // 60}:{sekunden % 60:02d} min"
    return f"{sekunden // 60} min"


def _steigung(s) -> float:
    """Steigung eines Satzes in % (0, wenn leer oder die Zeile die Spalte nicht hat)."""
    return (s["steigung_pct"] or 0) if "steigung_pct" in s.keys() else 0


def satz_text(s, koerpergewicht: bool = False) -> str:
    """„80 kg × 8“, ohne Gewicht „× 12“, bei Körpergewicht-Übungen mit Zusatz „+10 kg × 8“, einseitig „L 20 kg × 10“,
    Cardio „30 min · 5,2 km“, mit Steigung „30 min · 5,2 km · 5 %“."""
    if s["dauer_s"] is not None:
        strecke = f" · {kg_text(round(s['strecke_m'] / 1000, 2))} km" if s["strecke_m"] else ""
        steigung = f" · {kg_text(_steigung(s))} %" if _steigung(s) else ""
        return dauer_text(s["dauer_s"]) + strecke + steigung
    seite = {"links": "L ", "rechts": "R "}.get(s["seite"], "")
    if s["gewicht_kg"] is None:
        return f"{seite}× {s['wiederholungen']}"
    return f"{seite}{'+' if koerpergewicht else ''}{kg_text(s['gewicht_kg'])} kg × {s['wiederholungen']}"


def satz_zusatz(s) -> str:
    """Was zum Satz noch dazugehört: „Aufwärmen · RIR 2“ (leer bei einem normalen Satz ohne RIR)."""
    teile = [ARTEN[s["art"]]] if s["art"] != "normal" else []
    if s["rir"] is not None:
        teile.append(f"RIR {s['rir']}")
    return " · ".join(teile)


def satz_lang(s, koerpergewicht: bool = False) -> str:
    """Satz mit Zusatz in Klammern, für reinen Text (Konnektor, Export): „80 kg × 8 (Aufwärmen)“."""
    zusatz = satz_zusatz(s)
    return satz_text(s, koerpergewicht) + (f" ({zusatz})" if zusatz else "")
