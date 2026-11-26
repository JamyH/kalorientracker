"""Körpergewicht (mit Verlauf) und grob verbrannte kcal beim Training. Alles je Nutzer.

Kraft: 3,5 MET über die Dauer. Die Dauer kommt aus Start und Ende des Trainings, wenn beides da ist, sonst aus den
Zeitpunkten der Sätze. Cardio: MET je nach Übung (nach dem Namen) über die eingetragene Dauer. Gehen und Laufen
(auch Laufband) mit Strecke: MET aus Tempo und Steigung nach den ACSM-Formeln statt nach dem Namen.
Zum Tagesziel kommt nur, was über dem Ruheumsatz liegt (der steckt schon im Ziel), also MET − 1.
"""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from kalorien.kern import zeit
from kalorien.kern.pruefen import suchform, zahl

# Krafttraining mit mehreren Übungen, 8–15 Wiederholungen: 3,5 MET (Compendium of Physical Activities).
MET_KRAFT = 3.5
MIN_JE_SATZ = 2.5        # Satz + Pause, wenn die Sätze erst hinterher eingetragen wurden
PAUSE_HOECHSTENS = 10    # längere Lücken zwischen zwei Sätzen zählen nur so viele Minuten
LETZTER_SATZ_MIN = 2
# Cardio nach Wörtern im Namen, mittleres Tempo (Compendium); erstes passendes Wort gilt
MET_CARDIO = [
    ("seil", 11.0), ("lauf", 9.0), ("jogg", 8.0), ("sprint", 10.0), ("spinning", 8.5), ("air bike", 8.0),
    ("ruder", 7.0), ("schwimm", 6.0), ("stepper", 8.0), ("treppe", 8.0), ("cross", 5.0), ("ellip", 5.0),
    ("rad", 7.0), ("ergometer", 7.0), ("bike", 7.0), ("wander", 6.0), ("geh", 3.5), ("walk", 3.5),
]
MET_CARDIO_SONST = 6.0
# Übungen zu Fuß: hier sagen Tempo und Steigung mehr als der Name (Laufband mit 5 km/h ist Gehen, nicht Laufen)
ZU_FUSS = ("lauf", "jogg", "sprint", "geh", "walk", "wander")
GEHEN_BIS_KMH = 7.0  # darunter Geh-, darüber Lauf-Formel


def cardio_met(name: str, strecke_m: float | None = None, minuten: float | None = None,
               steigung_pct: float | None = None) -> float:
    """MET einer Cardio-Übung. Zu Fuß mit Strecke und Dauer aus Tempo und Steigung (ACSM), sonst nach dem Namen."""
    such = suchform(name)
    if strecke_m and minuten and zu_fuss(name):
        return tempo_met(strecke_m / minuten, steigung_pct or 0)
    return next((met for wort, met in MET_CARDIO if wort in such), MET_CARDIO_SONST)


def zu_fuss(name: str) -> bool:
    such = suchform(name)
    return any(wort in such for wort in ZU_FUSS)


def tempo_met(m_je_min: float, steigung_pct: float = 0) -> float:
    """ACSM: Gehen VO2 = 3,5 + 0,1·v + 1,8·v·Steigung, Laufen VO2 = 3,5 + 0,2·v + 0,9·v·Steigung (ml/kg/min,
    v in m/min, Steigung als Bruch). 1 MET = 3,5 ml/kg/min."""
    anteil = steigung_pct / 100
    if m_je_min * 60 / 1000 < GEHEN_BIS_KMH:
        vo2 = 3.5 + 0.1 * m_je_min + 1.8 * m_je_min * anteil
    else:
        vo2 = 3.5 + 0.2 * m_je_min + 0.9 * m_je_min * anteil
    return vo2 / 3.5


# ---------- Körpergewicht ----------

def koerpergewicht_setzen(conn: sqlite3.Connection, nutzer_id: int, kg, datum: date | None = None) -> None:
    conn.execute(
        "INSERT INTO koerpergewicht (nutzer_id, datum, kg) VALUES (?, ?, ?) "
        "ON CONFLICT(nutzer_id, datum) DO UPDATE SET kg = excluded.kg",
        (nutzer_id, (datum or zeit.heute()).isoformat(), round(zahl(kg, "Körpergewicht", 30, 300), 1)),
    )


def koerpergewicht_am(conn: sqlite3.Connection, nutzer_id: int, datum: date) -> float | None:
    zeile = conn.execute("SELECT kg FROM koerpergewicht WHERE nutzer_id = ? AND datum <= ? ORDER BY datum DESC LIMIT 1",
                         (nutzer_id, datum.isoformat())).fetchone()
    return zeile[0] if zeile else None


def koerpergewicht_verlauf(conn: sqlite3.Connection, nutzer_id: int, bis: date, tage: int = 90) -> list[tuple[date, float]]:
    """Eingetragene Gewichte der letzten `tage` bis `bis`: [(datum, kg)], ältester zuerst."""
    von = bis - timedelta(days=tage - 1)
    return [(date.fromisoformat(d), kg) for d, kg in conn.execute(
        "SELECT datum, kg FROM koerpergewicht WHERE nutzer_id = ? AND datum BETWEEN ? AND ? ORDER BY datum",
        (nutzer_id, von.isoformat(), bis.isoformat()))]


def gewicht_trend(punkte: list[tuple[date, float]]) -> dict | None:
    """Trend aus Wochenschnitten, weil das Gewicht täglich schwankt: Schnitt der letzten 7 Tage gegen den Schnitt der
    ersten 7 Tage im Zeitraum. Erst ab einer Woche Abstand, sonst None."""
    if not punkte or (punkte[-1][0] - punkte[0][0]).days < 7:
        return None
    letzter, erster = punkte[-1][0], punkte[0][0]
    jetzt = [kg for d, kg in punkte if d > letzter - timedelta(days=7)]
    anfang = [kg for d, kg in punkte if d < erster + timedelta(days=7)]
    schnitt, start = sum(jetzt) / len(jetzt), sum(anfang) / len(anfang)
    return {"schnitt": round(schnitt, 1), "diff": round(schnitt - start, 1), "seit": erster,
            "wochen": round((letzter - erster).days / 7)}


# ---------- Dauer und kcal ----------

def dauer_min(zeiten: list[str]) -> float:
    """Ungefähre Trainingsdauer aus den Zeitpunkten der Sätze: Lücken zusammengezählt (lange Pausen nur bis
    10 Minuten) plus der letzte Satz. Hinterher auf einmal Eingetragenes zählt 2,5 Minuten je Satz."""
    if not zeiten:
        return 0.0
    punkte = sorted(datetime.fromisoformat(z) for z in zeiten)
    luecken = sum(min((b - a).total_seconds() / 60, PAUSE_HOECHSTENS) for a, b in zip(punkte, punkte[1:]))
    return max(luecken + LETZTER_SATZ_MIN, len(punkte) * MIN_JE_SATZ)


def _minuten(von: str, bis: str) -> float:
    return max(0.0, (datetime.fromisoformat(bis) - datetime.fromisoformat(von)).total_seconds() / 60)


def anteile(conn: sqlite3.Connection, nutzer_id: int, datum: date) -> dict:
    """Woraus die Schätzung besteht: Minuten Kraft, Cardio-Sätze (Name, Minuten) und ob Start/Ende die Dauer geben."""
    saetze = conn.execute("SELECT name, erstellt, dauer_s, strecke_m, steigung_pct FROM saetze "
                          "WHERE nutzer_id = ? AND datum = ?", (nutzer_id, datum.isoformat())).fetchall()
    kraft = [s["erstellt"] for s in saetze if s["dauer_s"] is None]
    cardio = [(s["name"], s["dauer_s"] / 60) for s in saetze if s["dauer_s"] is not None]
    cardio_met_je = [cardio_met(s["name"], s["strecke_m"], s["dauer_s"] / 60, s["steigung_pct"])
                     for s in saetze if s["dauer_s"] is not None]
    t = conn.execute("SELECT start, ende FROM trainings WHERE nutzer_id = ? AND datum = ?",
                     (nutzer_id, datum.isoformat())).fetchone()
    mit_uhr = bool(kraft and t and t["start"] and t["ende"])
    if mit_uhr:
        kraft_min = max(_minuten(t["start"], t["ende"]) - sum(m for _, m in cardio), 0.0)
    else:
        kraft_min = dauer_min(kraft)
    return {"kraft_min": kraft_min, "cardio": cardio, "cardio_met": cardio_met_je, "mit_uhr": mit_uhr}


def kcal_schaetzung(conn: sqlite3.Connection, nutzer_id: int, datum: date) -> float | None:
    """Grob verbrannte kcal beim Training (über dem Ruheumsatz). 0 ohne Training, None wenn das Körpergewicht fehlt."""
    teile = anteile(conn, nutzer_id, datum)
    if not teile["kraft_min"] and not teile["cardio"]:
        return 0.0
    kg = koerpergewicht_am(conn, nutzer_id, datum)
    if kg is None:
        return None
    kraft = (MET_KRAFT - 1) * kg * teile["kraft_min"] / 60
    return kraft + sum((met - 1) * kg * minuten / 60 for (_, minuten), met in zip(teile["cardio"], teile["cardio_met"]))


def kcal_tage(conn: sqlite3.Connection, nutzer_id: int, von: date, bis: date) -> dict[date, float]:
    """Geschätzte Trainings-kcal für jeden Tag von `von` bis `bis`, an dem trainiert wurde (ohne Körpergewicht 0)."""
    tage = [date.fromisoformat(d) for (d,) in conn.execute(
        "SELECT DISTINCT datum FROM saetze WHERE nutzer_id = ? AND datum BETWEEN ? AND ?",
        (nutzer_id, von.isoformat(), bis.isoformat()))]
    return {d: kcal_schaetzung(conn, nutzer_id, d) or 0.0 for d in tage}
