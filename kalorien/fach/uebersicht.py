"""Überblick übers Training, alles je Nutzer: Trainingstage einer Woche, Serie in Wochen, die letzten Wochen im
Vergleich (Trainings, Sätze, Volumen), neue Bestleistungen der letzten Zeit und der Vergleich mit dem letzten Mal
(je Satz und je Übung).

Aufwärmsätze zählen nirgends mit. Was „besser“ heißt, ist dieselbe Regel wie bei der Bestleistung in
`fortschritt.py`: mit Gewicht das 1RM, mit Körpergewicht Zusatzgewicht und dann Wdh., Cardio Strecke und dann Dauer.
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from kalorien.fach.fortschritt import e1rm
from kalorien.fach.training import arbeitssaetze, kg_text

TAGE_BESTLEISTUNGEN = 28


def montag(d: date) -> date:
    return d - timedelta(days=d.weekday())


def leistung(s, koerpergewicht: bool, cardio: bool) -> tuple:
    """Womit zwei Sätze derselben Übung verglichen werden (größer = besser)."""
    if cardio or s["dauer_s"] is not None:
        return (s["strecke_m"] or 0, s["dauer_s"] or 0)
    if koerpergewicht:
        return (s["gewicht_kg"] or 0, s["wiederholungen"] or 0)
    return (round(e1rm(s["gewicht_kg"], s["wiederholungen"]) or 0, 2), s["wiederholungen"] or 0)


def richtung(neu: tuple, alt: tuple) -> int:
    return (neu > alt) - (neu < alt)


# ---------- Woche und Serie ----------

def trainingstage(conn: sqlite3.Connection, nutzer_id: int, von: date, bis: date) -> set[date]:
    """Tage mit mindestens einem Satz (Aufwärmen genügt: dann war man ja da)."""
    return {date.fromisoformat(d) for (d,) in conn.execute(
        "SELECT DISTINCT datum FROM saetze WHERE nutzer_id = ? AND datum BETWEEN ? AND ?",
        (nutzer_id, von.isoformat(), bis.isoformat()))}


def wochenleiste(conn: sqlite3.Connection, nutzer_id: int, datum: date) -> list[dict]:
    """Mo–So der Woche um `datum`: [{"datum", "trainiert"}]."""
    mo = montag(datum)
    tage = trainingstage(conn, nutzer_id, mo, mo + timedelta(days=6))
    return [{"datum": mo + timedelta(days=i), "trainiert": mo + timedelta(days=i) in tage} for i in range(7)]


def serie(conn: sqlite3.Connection, nutzer_id: int, heute: date) -> tuple[int, bool]:
    """Wochen am Stück mit mindestens einem Training. Ist diese Woche noch ohne, zählt es ab letzter Woche
    (zweiter Wert False: die Serie läuft noch, diese Woche fehlt aber noch ein Training)."""
    wochen = {montag(date.fromisoformat(d)) for (d,) in conn.execute(
        "SELECT DISTINCT datum FROM saetze WHERE nutzer_id = ? AND datum <= ?", (nutzer_id, heute.isoformat()))}
    diese = montag(heute)
    an = diese in wochen
    w, anzahl = (diese if an else diese - timedelta(days=7)), 0
    while w in wochen:
        anzahl += 1
        w -= timedelta(days=7)
    return anzahl, an


def wochen(conn: sqlite3.Connection, nutzer_id: int, bis: date, anzahl: int = 8) -> list[dict]:
    """Die letzten `anzahl` Wochen bis zur Woche von `bis`, älteste zuerst: Trainingstage, Arbeitssätze, Volumen (kg)."""
    erste = montag(bis) - timedelta(days=7 * (anzahl - 1))
    ergebnis = {erste + timedelta(days=7 * i): {"tage": set(), "saetze": 0, "volumen": 0.0} for i in range(anzahl)}
    for s in conn.execute(
        "SELECT datum, gewicht_kg, wiederholungen, art FROM saetze WHERE nutzer_id = ? AND datum BETWEEN ? AND ?",
        (nutzer_id, erste.isoformat(), (montag(bis) + timedelta(days=6)).isoformat()),
    ):
        tag = date.fromisoformat(s["datum"])
        woche = ergebnis[montag(tag)]
        woche["tage"].add(tag)
        if s["art"] != "aufwaermen":
            woche["saetze"] += 1
            woche["volumen"] += (s["gewicht_kg"] or 0) * (s["wiederholungen"] or 0)
    return [{"montag": m, "trainings": len(w["tage"]), "saetze": w["saetze"], "volumen": w["volumen"]}
            for m, w in ergebnis.items()]


# ---------- Bestleistungen ----------

def bestleistungen(conn: sqlite3.Connection, nutzer_id: int, bis: date, tage: int = TAGE_BESTLEISTUNGEN,
                   anzahl: int = 5) -> list[dict]:
    """Neue Bestleistungen der letzten `tage` bis `bis`, neueste zuerst, je Übung nur die letzte. Der allererste
    Satz einer Übung zählt nicht (sonst wäre alles eine Bestleistung)."""
    von = bis - timedelta(days=tage - 1)
    beste: dict[int, tuple] = {}
    neu: dict[int, dict] = {}
    for s in conn.execute(
        "SELECT s.*, u.name AS uebung_name, u.koerpergewicht AS koerper, u.cardio AS ist_cardio FROM saetze s "
        "JOIN uebungen u ON u.id = s.uebung_id WHERE s.nutzer_id = ? AND s.datum <= ? AND s.art != 'aufwaermen' "
        "ORDER BY s.datum, s.id", (nutzer_id, bis.isoformat()),
    ):
        wert = leistung(s, bool(s["koerper"]), bool(s["ist_cardio"]))
        vorher = beste.get(s["uebung_id"])
        if vorher is not None and wert > vorher and s["datum"] >= von.isoformat():
            neu[s["uebung_id"]] = {"datum": date.fromisoformat(s["datum"]), "uebung_id": s["uebung_id"],
                                   "name": s["uebung_name"], "satz": s, "koerpergewicht": bool(s["koerper"]),
                                   "e1rm": None if s["koerper"] or s["ist_cardio"] else e1rm(s["gewicht_kg"], s["wiederholungen"])}
        if vorher is None or wert > vorher:
            beste[s["uebung_id"]] = wert
    return sorted(neu.values(), key=lambda r: (r["datum"], r["satz"]["id"]), reverse=True)[:anzahl]


# ---------- Vergleich mit dem letzten Mal ----------

def je_satz(heute: list, frueher: list, koerpergewicht: bool, cardio: bool) -> list[tuple]:
    """Zu jedem Satz von heute der Arbeitssatz an derselben Stelle vom letzten Mal und ob es mehr (1), gleich (0)
    oder weniger (-1) war: [(satz_frueher oder None, richtung)]. Aufwärmsätze bekommen keinen Vergleich."""
    alt = arbeitssaetze(frueher)
    ergebnis, stelle = [], 0
    for s in heute:
        if s["art"] == "aufwaermen":
            ergebnis.append((None, 0))
            continue
        f = alt[stelle] if stelle < len(alt) else None
        stelle += 1
        ergebnis.append((f, richtung(leistung(s, koerpergewicht, cardio), leistung(f, koerpergewicht, cardio))
                         if f is not None else 0))
    return ergebnis


def noch_offen(heute: list, frueher: list) -> list:
    """Die Arbeitssätze vom letzten Mal, zu denen es heute noch keinen gibt (für die geplanten Zeilen)."""
    return arbeitssaetze(frueher)[len(arbeitssaetze(heute)):]


def je_uebung(heute: list, frueher: list, koerpergewicht: bool, cardio: bool) -> tuple[str, int] | None:
    """Bester Satz heute gegen den besten vom letzten Mal: („+2,5 kg“, 1), („+2 Wdh.“, 1), („gleich“, 0) …
    None, wenn eins von beiden fehlt."""
    a, b = arbeitssaetze(heute), arbeitssaetze(frueher)
    if not a or not b:
        return None
    wert = lambda s: leistung(s, koerpergewicht, cardio)  # noqa: E731
    neu, alt = max(a, key=wert), max(b, key=wert)
    r = richtung(wert(neu), wert(alt))
    zeichen = lambda x: ("+" if x > 0 else "−") + kg_text(round(abs(x), 2))  # noqa: E731
    if cardio or neu["dauer_s"] is not None:
        km = ((neu["strecke_m"] or 0) - (alt["strecke_m"] or 0)) / 1000
        minuten = ((neu["dauer_s"] or 0) - (alt["dauer_s"] or 0)) / 60
        if round(km, 2):
            return f"{zeichen(km)} km", r
        if round(minuten):
            return f"{zeichen(round(minuten))} min", r
        return "gleich", 0
    kg = (neu["gewicht_kg"] or 0) - (alt["gewicht_kg"] or 0)
    wdh = (neu["wiederholungen"] or 0) - (alt["wiederholungen"] or 0)
    if round(kg, 2) and (kg > 0) == (r > 0):
        return f"{zeichen(kg)} kg", r
    if not koerpergewicht and r:  # schwerer, aber weniger Wdh. (oder umgekehrt): das 1RM sagt, was am Ende mehr war
        return f"1RM {zeichen(round(wert(neu)[0] - wert(alt)[0], 1))} kg", r
    if wdh:
        return f"{zeichen(wdh)} Wdh.", r
    return "gleich", 0
