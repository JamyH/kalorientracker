"""Fortschritt beim Training, alles je Nutzer: geschätztes Maximum (1RM), Bestleistungen, Verlauf einer Übung,
Volumen, Sätze je Muskel in der Woche und Vorschläge (nächstes Gewicht, Aufwärmsätze).

Aufwärmsätze zählen hier nirgends mit. Vorschlag fürs nächste Mal = feste Regeln („doppelte Progression“), keine KI:
alle Arbeitssätze mit den geplanten Wiederholungen geschafft → etwas mehr Gewicht, sonst gleich bleiben.
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from kalorien.fach import training
from kalorien.fach.training import KATEGORIEN, arbeitssaetze, kg_text

SAETZE_JE_MUSKEL = 10  # Richtwert je Woche (gängige Empfehlung: 10–20 harte Sätze je Muskelgruppe)
STANGE_KG = 20.0


def e1rm(kg: float | None, wdh: int | None) -> float | None:
    """Geschätztes Maximum für eine Wiederholung (Epley): 100 kg × 5 ≈ 117 kg. Über 12 Wdh. nur noch grob."""
    if not kg or not wdh:
        return None
    return kg if wdh == 1 else kg * (1 + wdh / 30)


def _saetze(conn, nutzer_id: int, uebung_id: int, ohne_id: int | None = None) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM saetze WHERE nutzer_id = ? AND uebung_id = ? AND id IS NOT ? ORDER BY id",
                        (nutzer_id, uebung_id, ohne_id)).fetchall()


def kennzahlen(conn: sqlite3.Connection, nutzer_id: int, u, ohne_id: int | None = None) -> dict | None:
    """Bisher Bestes (ohne Aufwärmen, ohne den Satz `ohne_id`). None, wenn es noch keinen Satz gibt."""
    saetze = arbeitssaetze(_saetze(conn, nutzer_id, u["id"], ohne_id))
    if not saetze:
        return None
    return {
        "e1rm": max((e1rm(s["gewicht_kg"], s["wiederholungen"]) or 0 for s in saetze), default=0),
        "kg": max((s["gewicht_kg"] or 0 for s in saetze), default=0),
        "wdh": max((s["wiederholungen"] or 0 for s in saetze), default=0),
        "strecke": max((s["strecke_m"] or 0 for s in saetze), default=0),
        "dauer": max((s["dauer_s"] or 0 for s in saetze), default=0),
    }


def rekord_text(u, s, vorher: dict | None) -> str | None:
    """Ist der Satz `s` eine neue Bestleistung gegenüber `vorher`? Dann ein Text dazu, sonst None.
    Der allererste Satz ist keine Bestleistung, Aufwärmen auch nicht."""
    if vorher is None or s["art"] == "aufwaermen":
        return None
    if u["cardio"]:
        if (s["strecke_m"] or 0) > vorher["strecke"]:
            return "Neue Bestleistung: weiteste Strecke!"
        if (s["dauer_s"] or 0) > vorher["dauer"]:
            return "Neue Bestleistung: längste Dauer!"
        return None
    kg, wdh = s["gewicht_kg"] or 0, s["wiederholungen"] or 0
    if u["koerpergewicht"]:
        if kg > vorher["kg"]:
            return "Neue Bestleistung: meistes Zusatzgewicht!"
        if kg == vorher["kg"] and wdh > vorher["wdh"]:
            return "Neue Bestleistung: meiste Wiederholungen!"
        return None
    neu = e1rm(kg, wdh) or 0
    if neu > vorher["e1rm"] + 0.01:
        return f"Neue Bestleistung: 1RM ≈ {kg_text(round(neu, 1))} kg!"
    if kg > vorher["kg"]:
        return "Neue Bestleistung: schwerstes Gewicht!"
    return None


def bester_satz(conn: sqlite3.Connection, nutzer_id: int, u):
    """Der beste Arbeitssatz bisher: mit Gewicht das höchste 1RM, mit Körpergewicht das meiste Zusatzgewicht und
    dann die meisten Wdh., Cardio die weiteste Strecke (sonst die längste Dauer)."""
    saetze = arbeitssaetze(_saetze(conn, nutzer_id, u["id"]))
    if not saetze:
        return None
    if u["cardio"]:
        return max(saetze, key=lambda s: (s["strecke_m"] or 0, s["dauer_s"] or 0))
    if u["koerpergewicht"]:
        return max(saetze, key=lambda s: (s["gewicht_kg"] or 0, s["wiederholungen"] or 0))
    return max(saetze, key=lambda s: (e1rm(s["gewicht_kg"], s["wiederholungen"]) or 0, s["wiederholungen"] or 0))


def volumen(saetze) -> float:
    """Gewicht × Wiederholungen über alle Arbeitssätze (ohne Körpergewicht und Cardio)."""
    return sum((s["gewicht_kg"] or 0) * (s["wiederholungen"] or 0) for s in arbeitssaetze(saetze))


def verlauf(conn: sqlite3.Connection, nutzer_id: int, u, bis: date, tage: int = 16) -> tuple[str, list]:
    """Wert je Trainingstag für das Diagramm (die letzten `tage` mit dieser Übung bis `bis`).
    Ergebnis: (Einheit, [(datum, wert)]); mit Gewicht das beste 1RM, mit Körpergewicht die meisten Wdh.,
    Cardio die Strecke (oder die Dauer, wenn nie eine Strecke dabei war)."""
    werte: dict[str, list] = {}
    for s in arbeitssaetze(conn.execute(
            "SELECT * FROM saetze WHERE nutzer_id = ? AND uebung_id = ? AND datum <= ? ORDER BY datum",
            (nutzer_id, u["id"], bis.isoformat())).fetchall()):
        werte.setdefault(s["datum"], []).append(s)
    if u["cardio"]:
        mit_strecke = any(s["strecke_m"] for ss in werte.values() for s in ss)
        einheit = "km" if mit_strecke else "min"
        wert = (lambda ss: sum(s["strecke_m"] or 0 for s in ss) / 1000) if mit_strecke else \
            (lambda ss: sum(s["dauer_s"] or 0 for s in ss) / 60)
    elif u["koerpergewicht"]:
        einheit, wert = "Wdh.", lambda ss: max(s["wiederholungen"] or 0 for s in ss)
    else:
        einheit, wert = "kg (1RM)", lambda ss: max(e1rm(s["gewicht_kg"], s["wiederholungen"]) or 0 for s in ss)
    punkte = [(date.fromisoformat(d), round(wert(ss), 1)) for d, ss in sorted(werte.items())]
    return einheit, [p for p in punkte if p[1] > 0][-tage:]


def letzte_male(conn: sqlite3.Connection, nutzer_id: int, uebung_id: int, vor: date, anzahl: int = 5) -> list:
    """Die letzten Tage vor `vor` mit dieser Übung: [(datum, sätze)], neuester zuerst."""
    tage = [date.fromisoformat(d) for (d,) in conn.execute(
        "SELECT DISTINCT datum FROM saetze WHERE nutzer_id = ? AND uebung_id = ? AND datum < ? ORDER BY datum DESC "
        "LIMIT ?", (nutzer_id, uebung_id, vor.isoformat(), anzahl))]
    return [(d, training.saetze_am(conn, nutzer_id, uebung_id, d)) for d in tage]


def woche_muskeln(conn: sqlite3.Connection, nutzer_id: int, datum: date) -> tuple[date, list[tuple[str, float]]]:
    """Sätze je Muskelgruppe in der Woche (Mo–So) um `datum`, ohne Aufwärmen und Cardio. Links und rechts zählen
    zusammen als ein Satz. Ergebnis: (Montag, [(Muskelgruppe, Sätze)]) in fester Reihenfolge, auch mit 0."""
    montag = datum - timedelta(days=datum.weekday())
    zaehler = dict.fromkeys((k for k in KATEGORIEN if k != "cardio"), 0.0)
    for kategorie, anzahl in conn.execute(
        "SELECT u.kategorie, SUM(CASE s.seite WHEN '' THEN 1.0 ELSE 0.5 END) FROM saetze s "
        "JOIN uebungen u ON u.id = s.uebung_id WHERE s.nutzer_id = ? AND s.datum BETWEEN ? AND ? "
        "AND s.art != 'aufwaermen' AND s.dauer_s IS NULL GROUP BY u.kategorie",
        (nutzer_id, montag.isoformat(), (montag + timedelta(days=6)).isoformat()),
    ):
        if kategorie in zaehler:
            zaehler[kategorie] += anzahl
    return montag, [(KATEGORIEN[k], v) for k, v in zaehler.items()]


def tag_zahlen(uebungen: list[dict]) -> dict:
    """Für die Kopfzeile des Trainingstags: Übungen, Arbeitssätze (gemacht / geplant, ohne Aufwärmen), Volumen."""
    gemacht = [len(arbeitssaetze(u["saetze"])) for u in uebungen]
    geplant = sum(max(n, u["ziel_saetze"] or 0) for n, u in zip(gemacht, uebungen))
    alle = [s for u in uebungen for s in u["saetze"]]
    return {"uebungen": len(uebungen), "saetze": sum(gemacht), "geplant": geplant, "volumen": volumen(alle)}


# ---------- Vorschläge ----------

def _schritt(kg: float) -> float:
    return 2.5 if kg >= 20 else 1.0


def naechstes_mal(conn: sqlite3.Connection, nutzer_id: int, u, datum: date,
                  ziel_wdh: int | None = None) -> tuple[float | None, int, str] | None:
    """Vorschlag für heute aus dem letzten Mal: (kg, Wdh., Grund) oder None (noch nie gemacht, Cardio)."""
    if u["cardio"]:
        return None
    frueher = training.letztes_mal(conn, nutzer_id, u["id"], datum)
    arbeit = [s for s in arbeitssaetze(frueher[1]) if s["art"] != "drop"] if frueher else []
    if not arbeit:
        return None
    kg = max(s["gewicht_kg"] or 0 for s in arbeit) or None
    oben = [s for s in arbeit if (s["gewicht_kg"] or None) == kg]
    ziel = ziel_wdh or oben[0]["wiederholungen"]
    geschafft = all(s["wiederholungen"] >= ziel for s in oben)
    reserven = [s["rir"] for s in oben if s["rir"] is not None]
    if not geschafft:
        return kg, ziel, f"Letztes Mal nicht alle Sätze mit {ziel} Wdh. geschafft: gleiches Gewicht."
    if kg is None or u["koerpergewicht"]:
        return kg, ziel + 1, "Letztes Mal alles geschafft: eine Wiederholung mehr."
    if reserven and min(reserven) == 0:
        return kg, ziel, "Letztes Mal ging es nur knapp: gleiches Gewicht, sauber wiederholen."
    mehr = _schritt(kg)
    return kg + mehr, ziel, f"Letztes Mal alle Sätze mit {ziel} Wdh. geschafft: {kg_text(mehr)} kg mehr."


def vorschlag(conn: sqlite3.Connection, nutzer_id: int, u, datum: date,
              ziel_wdh: int | None = None) -> tuple[float | None, int, str]:
    """Was im Formular schon stehen soll: wie der letzte Arbeitssatz heute (Aufwärmen zählt nicht), sonst der
    Vorschlag aus dem letzten Mal, sonst leer mit 10 Wdh. Ergebnis: (kg, Wdh., Grund – leer, wenn es keiner Erklärung bedarf)."""
    heute = arbeitssaetze(training.saetze_am(conn, nutzer_id, u["id"], datum))
    if heute:
        return heute[-1]["gewicht_kg"], heute[-1]["wiederholungen"] or 10, ""
    if (frueher := naechstes_mal(conn, nutzer_id, u, datum, ziel_wdh)) is not None:
        return frueher
    return None, ziel_wdh or 10, ""


def cardio_vorschlag(conn: sqlite3.Connection, nutzer_id: int, u, datum: date) -> tuple[float, float | None]:
    """Cardio: (Minuten, km) wie zuletzt heute oder beim letzten Mal, sonst 30 Minuten ohne Strecke."""
    for saetze in (training.saetze_am(conn, nutzer_id, u["id"], datum),
                   (training.letztes_mal(conn, nutzer_id, u["id"], datum) or (None, []))[1]):
        if saetze and saetze[-1]["dauer_s"]:
            s = saetze[-1]
            return s["dauer_s"] / 60, (s["strecke_m"] / 1000 if s["strecke_m"] else None)
    return 30.0, None


def steigung_vorschlag(conn: sqlite3.Connection, nutzer_id: int, u, datum: date) -> float | None:
    """Steigung in % wie beim letzten Cardio-Satz dieser Übung (heute oder beim letzten Mal), sonst leer."""
    for saetze in (training.saetze_am(conn, nutzer_id, u["id"], datum),
                   (training.letztes_mal(conn, nutzer_id, u["id"], datum) or (None, []))[1]):
        if saetze and saetze[-1]["dauer_s"]:
            return saetze[-1]["steigung_pct"] or None
    return None


def _runden(kg: float, schritt: float) -> float:
    return round(round(kg / schritt) * schritt, 2)


def aufwaermen(kg: float | None, langhantel: bool) -> list[tuple[float, int]]:
    """Aufwärmsätze vor einem Arbeitsgewicht: Langhantel ab 40 kg (leere Stange × 10, 40 % × 5, 60 % × 3,
    80 % × 2), sonst ab 20 kg (50 % × 8, 75 % × 4). Ergebnis: [(kg, Wdh.)], gerundet auf 2,5 kg."""
    if not kg:
        return []
    if langhantel:
        if kg < 40:
            return []
        stufen = [(STANGE_KG, 10)] + [(_runden(kg * p, 2.5), w) for p, w in ((.4, 5), (.6, 3), (.8, 2))]
        ergebnis = []
        for stufe in stufen:
            if STANGE_KG <= stufe[0] < kg and all(stufe[0] > e[0] for e in ergebnis):
                ergebnis.append(stufe)
        return ergebnis
    if kg < 20:
        return []
    return [(w, n) for w, n in ((_runden(kg * .5, 2.5), 8), (_runden(kg * .75, 2.5), 4)) if 0 < w < kg]
