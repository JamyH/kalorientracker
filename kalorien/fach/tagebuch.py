"""Tagebuch: Lebensmittel, Einträge, Tagesziele, Tagessummen und Verlauf.

Jede Funktion bekommt die `nutzer_id` und fasst nur dessen Einträge an.
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from kalorien.fach import doppelt, portion, standardportionen
from kalorien.kern import zeit
from kalorien.kern.pruefen import Fehler, suchform, suchname, text, zahl

MAHLZEITEN = [
    ("fruehstueck", "Frühstück"),
    ("mittag", "Mittagessen"),
    ("abend", "Abendessen"),
    ("snack", "Snacks"),
]
NAEHRWERTE = ("kcal", "eiweiss", "kohlenhydrate", "fett")


def lebensmittel_anlegen(
    conn: sqlite3.Connection, nutzer_id: int | None, name, kcal_100, eiweiss_100=None, kohlenhydrate_100=None,
    fett_100=None, portion_g=None, marke="", barcode: str | None = None, quelle: str = "eigen",
    quelle_code: str | None = None, portion_name="",
) -> int:
    """Neues Lebensmittel, ab sofort für alle sichtbar (es gibt nur einen gemeinsamen Bestand).

    Ohne Portion bekommt es die typische, wenn es eine gibt (`standardportionen`, z. B. Döner ≈ 400 g)."""
    name = text(name, "Name")
    marke = text(marke, "Marke", leer=True)
    if not str(portion_g if portion_g is not None else "").strip() and (typisch := standardportionen.vorschlag(name)):
        portion_g, portion_name = typisch
    return conn.execute(
        "INSERT INTO lebensmittel (nutzer_id, name, marke, suchname, barcode, kcal_100, eiweiss_100, "
        "kohlenhydrate_100, fett_100, portion_g, portion_name, quelle, quelle_code, erstellt) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            nutzer_id, name, marke, suchname(name, marke), barcode or None,
            zahl(kcal_100, "kcal je 100 g", 0, 900),
            zahl(eiweiss_100, "Eiweiß", 0, 100, leer=0.0),
            zahl(kohlenhydrate_100, "Kohlenhydrate", 0, 100, leer=0.0),
            zahl(fett_100, "Fett", 0, 100, leer=0.0),
            zahl(portion_g, "Portion", 1, 5000, leer=None), portion.name_pruefen(portion_name),
            quelle, quelle_code, zeit.stempel(),
        ),
    ).lastrowid


class Doppelt(Fehler):
    """Das Lebensmittel gibt es schon (mit anderen Werten). `lm` = das vorhandene, zum Auswählen."""

    def __init__(self, lm: sqlite3.Row):
        super().__init__(
            f"„{anzeigename(lm)}“ gibt es schon mit {lm['kcal_100']:.0f} kcal je 100 g. Nimm das "
            "(Werte falsch? Danach „Korrigieren“) oder gib deinem einen anderen Namen."
        )
        self.lm = lm


def lebensmittel_neu(
    conn: sqlite3.Connection, nutzer_id: int | None, name, kcal_100, eiweiss_100=None, kohlenhydrate_100=None,
    fett_100=None, portion_g=None, marke="", barcode: str | None = None, quelle: str = "eigen", portion_name="",
) -> tuple[int, bool]:
    """Wie `lebensmittel_anlegen`, aber ohne Doppelte. Ergebnis: (id, war schon da).

    Gibt es das Lebensmittel schon (gleicher Barcode, oder gleicher Name und Marke mit ähnlichen kcal), wird
    das vorhandene genommen und bekommt den Barcode, falls ihm einer fehlt. Gleicher Name mit ganz anderen
    kcal: `Doppelt`, damit niemand aus Versehen ein zweites „Apfel“ mit anderen Werten anlegt.
    """
    if barcode and (lm := lebensmittel_mit_barcode(conn, barcode)) is not None:
        return lm["id"], True
    name_t = text(name, "Name")
    vorhanden = doppelt.finden(conn, name_t, text(marke, "Marke", leer=True))
    if vorhanden is None:
        return lebensmittel_anlegen(
            conn, nutzer_id, name_t, kcal_100, eiweiss_100, kohlenhydrate_100, fett_100, portion_g, marke,
            barcode, quelle, portion_name=portion_name,
        ), False
    try:
        kcal = zahl(kcal_100, "kcal je 100 g", 0, 900)
    except Fehler:
        kcal = None
    if kcal is None or not doppelt.kcal_aehnlich(kcal, vorhanden["kcal_100"]):
        raise Doppelt(vorhanden)
    if barcode and not vorhanden["barcode"]:
        conn.execute("UPDATE lebensmittel SET barcode = ? WHERE id = ?", (barcode, vorhanden["id"]))
    return vorhanden["id"], True


def anzeigename(lm) -> str:
    return f"{lm['name']} ({lm['marke']})" if lm["marke"] else lm["name"]


def lebensmittel(conn: sqlite3.Connection, lebensmittel_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM lebensmittel WHERE id = ?", (lebensmittel_id,)).fetchone()


def lebensmittel_aendern(
    conn: sqlite3.Connection, nutzer_id: int, lebensmittel_id: int, datum: date, name, kcal_100, eiweiss_100=None,
    kohlenhydrate_100=None, fett_100=None, portion_g=None, marke="", portion_name="",
) -> sqlite3.Row:
    """Falsche Werte korrigieren (z. B. nach einem Scan). Gilt ab jetzt für alle.

    Neu gerechnet werden nur die eigenen Einträge von `datum`. Alles andere (frühere Tage, Einträge der
    anderen) bleibt, wie es eingetragen wurde.
    """
    alt = lebensmittel(conn, lebensmittel_id)
    if alt is None:
        raise Fehler("Das Lebensmittel gibt es nicht mehr.")
    name = text(name, "Name")
    marke = text(marke, "Marke", leer=True)
    # Umbenennen auf einen Namen, den es schon gibt, würde ein Doppeltes machen. Nur prüfen, wenn sich der
    # Name wirklich ändert: Werte eines (alten) Doppelten zu korrigieren, bleibt erlaubt.
    if doppelt.schluessel(name, marke) != doppelt.schluessel(alt["name"], alt["marke"]):
        if (anderes := doppelt.finden(conn, name, marke, ohne_id=lebensmittel_id)) is not None:
            raise Fehler(f"„{anzeigename(anderes)}“ gibt es schon. Bitte einen anderen Namen wählen.")
    conn.execute(
        "UPDATE lebensmittel SET name = ?, marke = ?, suchname = ?, kcal_100 = ?, eiweiss_100 = ?, "
        "kohlenhydrate_100 = ?, fett_100 = ?, portion_g = ?, portion_name = ? WHERE id = ?",
        (
            name, marke, suchname(name, marke), zahl(kcal_100, "kcal je 100 g", 0, 900),
            zahl(eiweiss_100, "Eiweiß", 0, 100, leer=0.0), zahl(kohlenhydrate_100, "Kohlenhydrate", 0, 100, leer=0.0),
            zahl(fett_100, "Fett", 0, 100, leer=0.0), zahl(portion_g, "Portion", 1, 5000, leer=None),
            portion.name_pruefen(portion_name), lebensmittel_id,
        ),
    )
    lm = lebensmittel(conn, lebensmittel_id)
    # In Portionen Eingetragenes behält die Anzahl (neue Portion = neue Gramm), ohne Portion bleiben die Gramm
    conn.execute(
        "UPDATE eintraege SET menge_g = CASE WHEN ? IS NULL THEN menge_g ELSE portionen * ? END, "
        "portion_name = ?, portionen = CASE WHEN ? IS NULL THEN NULL ELSE portionen END "
        "WHERE portionen IS NOT NULL AND lebensmittel_id = ? AND nutzer_id = ? AND datum = ?",
        (lm["portion_g"], lm["portion_g"], lm["portion_name"], lm["portion_g"], lebensmittel_id, nutzer_id,
         datum.isoformat()),
    )
    conn.execute(
        "UPDATE eintraege SET name = ?, kcal = menge_g / 100.0 * ?, eiweiss = menge_g / 100.0 * ?, "
        "kohlenhydrate = menge_g / 100.0 * ?, fett = menge_g / 100.0 * ? "
        "WHERE lebensmittel_id = ? AND nutzer_id = ? AND datum = ?",
        (anzeigename(lm), lm["kcal_100"], lm["eiweiss_100"], lm["kohlenhydrate_100"], lm["fett_100"],
         lebensmittel_id, nutzer_id, datum.isoformat()),
    )
    return lm


def lebensmittel_mit_barcode(conn: sqlite3.Connection, barcode: str) -> sqlite3.Row | None:
    """Schon bekanntes Lebensmittel zu einem Barcode (das älteste, falls es mehrere gibt)."""
    return conn.execute("SELECT * FROM lebensmittel WHERE barcode = ? ORDER BY id LIMIT 1", (barcode,)).fetchone()


def lebensmittel_suchen(conn: sqlite3.Connection, nutzer_id: int, q: str = "", limit: int = 30) -> list[sqlite3.Row]:
    """Alle Wörter müssen vorkommen. Ohne Suchtext nur „zuletzt gegessen“.

    Reihenfolge: zuletzt selbst Gegessenes, dann was alle zusammen oft eintragen, dann Namen, die mit dem
    ersten Wort anfangen, dann Namen, in denen es als eigenes Wort steht, dann kurze Namen vor langen
    („Apfel roh“ vor „Apfelstrudel mit Vanillesoße“).
    """
    worte = suchform(q or "").split()[:6]
    wo = " AND ".join("l.suchname LIKE ?" for _ in worte) or "zuletzt IS NOT NULL"
    w = worte[0] if worte else ""
    # 0: erstes Wort ist genau der Suchbegriff („Milch fettarm …“), 1: Name fängt damit an („Milchreis“),
    # 2: steht als eigenes Wort drin („… mit Milch“), 3: ein Wort fängt damit an, 4: steckt drin („Buttermilch“)
    stufe = ("CASE WHEN l.suchname = ? OR l.suchname LIKE ? THEN 0 WHEN l.suchname LIKE ? THEN 1 "
             "WHEN ' ' || l.suchname || ' ' LIKE ? THEN 2 WHEN l.suchname LIKE ? THEN 3 ELSE 4 END")
    return conn.execute(
        "SELECT l.*, (SELECT MAX(e.erstellt) FROM eintraege e WHERE e.lebensmittel_id = l.id AND e.nutzer_id = ?) "
        "AS zuletzt, (SELECT COUNT(*) FROM eintraege e WHERE e.lebensmittel_id = l.id) AS beliebt "
        f"FROM lebensmittel l WHERE {wo} "
        f"ORDER BY zuletzt DESC NULLS LAST, beliebt DESC, {stufe}, length(l.name), l.name LIMIT ?",
        (nutzer_id, *[f"%{x}%" for x in worte], w, f"{w} %", f"{w}%", f"% {w} %", f"% {w}%", limit),
    ).fetchall()


def eintragen(conn: sqlite3.Connection, nutzer_id: int, datum: date, mahlzeit: str, lebensmittel_id: int,
              menge_g=None, portionen=None) -> int:
    """Menge in Gramm oder (wenn das Lebensmittel eine Portion hat) als Anzahl Portionen."""
    if mahlzeit not in dict(MAHLZEITEN):
        raise Fehler("Bitte eine Mahlzeit wählen.")
    lm = lebensmittel(conn, lebensmittel_id)
    if lm is None:
        raise Fehler("Das Lebensmittel gibt es nicht mehr.")
    anzahl = None
    if str(portionen if portionen is not None else "").strip():
        if not lm["portion_g"]:
            raise Fehler(f"Für {anzeigename(lm)} ist keine Portion bekannt. Bitte in Gramm eintragen.")
        anzahl = zahl(portionen, "Anzahl Portionen", 0.1, 50)
        menge = anzahl * lm["portion_g"]
    else:
        menge = zahl(menge_g, "Menge", 1, 5000)
    teil = menge / 100
    return conn.execute(
        "INSERT INTO eintraege (nutzer_id, datum, mahlzeit, lebensmittel_id, name, menge_g, portionen, portion_name, "
        "kcal, eiweiss, kohlenhydrate, fett, erstellt) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            nutzer_id, datum.isoformat(), mahlzeit, lm["id"], anzeigename(lm), menge, anzahl,
            lm["portion_name"] if anzahl else "", lm["kcal_100"] * teil, lm["eiweiss_100"] * teil,
            lm["kohlenhydrate_100"] * teil, lm["fett_100"] * teil, zeit.stempel(),
        ),
    ).lastrowid


def portion_merken(conn: sqlite3.Connection, lebensmittel_id: int, menge_g, name="") -> bool:
    """Diese Menge wird die Portion des Lebensmittels (für alle), nur wenn es noch keine hat.
    Eine vorhandene ändert man über „Korrigieren“. Ergebnis: ob sie gemerkt wurde."""
    menge = zahl(menge_g, "Menge", 1, 5000)
    return conn.execute(
        "UPDATE lebensmittel SET portion_g = ?, portion_name = ? WHERE id = ? AND portion_g IS NULL",
        (menge, portion.name_pruefen(name), lebensmittel_id),
    ).rowcount > 0


def menge_text(x) -> str:
    """Menge eines Eintrags zum Anzeigen: „2 Scheiben · 100 g“ oder „120 g“."""
    gramm = f"{x['menge_g']:.0f} g" if x["menge_g"] >= 10 else f"{x['menge_g']:.1f} g".replace(".", ",")
    return f"{portion.als_text(x['portionen'], x['portion_name'])} · {gramm}" if x["portionen"] else gramm


def schaetzung_eintragen(
    conn: sqlite3.Connection, nutzer_id: int, datum: date, mahlzeit: str, name, menge_g, kcal,
    eiweiss=None, kohlenhydrate=None, fett=None,
) -> int:
    """Eintrag ohne Lebensmittel aus dem Bestand, z. B. von Claude aus einem Foto geschätzt. Die Werte gelten für die
    ganze Menge (nicht je 100 g). Kommt nicht in die gemeinsame Lebensmittel-Liste; der Name bekommt „(geschätzt)“."""
    if mahlzeit not in dict(MAHLZEITEN):
        raise Fehler("Bitte eine Mahlzeit wählen.")
    name = text(name, "Name")
    if "geschätzt" not in name.lower():
        name = f"{name[:66]} (geschätzt)"
    return conn.execute(
        "INSERT INTO eintraege (nutzer_id, datum, mahlzeit, lebensmittel_id, name, menge_g, kcal, eiweiss, "
        "kohlenhydrate, fett, erstellt) VALUES (?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?)",
        (
            nutzer_id, datum.isoformat(), mahlzeit, name, zahl(menge_g, "Menge", 1, 5000), zahl(kcal, "kcal", 0, 10000),
            zahl(eiweiss, "Eiweiß", 0, 1000, leer=0.0), zahl(kohlenhydrate, "Kohlenhydrate", 0, 2000, leer=0.0),
            zahl(fett, "Fett", 0, 1000, leer=0.0), zeit.stempel(),
        ),
    ).lastrowid


def eintrag(conn: sqlite3.Connection, nutzer_id: int, eintrag_id) -> sqlite3.Row | None:
    """Ein eigener Eintrag (ein fremder gilt als nicht vorhanden)."""
    try:
        eintrag_id = int(eintrag_id)
    except (TypeError, ValueError):
        return None
    return conn.execute("SELECT * FROM eintraege WHERE id = ? AND nutzer_id = ?", (eintrag_id, nutzer_id)).fetchone()


def eintrag_aendern(conn: sqlite3.Connection, nutzer_id: int, eintrag_id, mahlzeit=None, menge_g=None,
                    portionen=None, kcal=None) -> sqlite3.Row:
    """Mahlzeit und Menge eines eigenen Eintrags ändern. Neue Menge: kcal und Makros werden im selben Verhältnis
    umgerechnet (die Werte von damals bleiben, auch wenn das Lebensmittel inzwischen korrigiert wurde). Portionen nur,
    wenn das Lebensmittel eine Portion hat. `kcal` nur bei Schätzungen (ohne Lebensmittel): setzt die kcal direkt."""
    x = eintrag(conn, nutzer_id, eintrag_id)
    if x is None:
        raise Fehler("Diesen Eintrag gibt es nicht (mehr).")
    mahlzeit = mahlzeit or x["mahlzeit"]
    if mahlzeit not in dict(MAHLZEITEN):
        raise Fehler("Bitte eine Mahlzeit wählen.")
    lm = lebensmittel(conn, x["lebensmittel_id"]) if x["lebensmittel_id"] else None
    menge, anzahl, portion_name = x["menge_g"], x["portionen"], x["portion_name"]
    if str(portionen if portionen is not None else "").strip():
        if not (lm and lm["portion_g"]):
            raise Fehler("Hier ist keine Portion bekannt. Bitte in Gramm angeben.")
        anzahl = zahl(portionen, "Anzahl Portionen", 0.1, 50)
        menge, portion_name = anzahl * lm["portion_g"], lm["portion_name"]
    elif str(menge_g if menge_g is not None else "").strip():
        menge, anzahl, portion_name = zahl(menge_g, "Menge", 1, 5000), None, ""
    faktor = menge / x["menge_g"] if x["menge_g"] else 1
    werte = {feld: x[feld] * faktor for feld in ("kcal", "eiweiss", "kohlenhydrate", "fett")}
    if x["lebensmittel_id"] is None and str(kcal if kcal is not None else "").strip():
        neu = zahl(kcal, "kcal", 0, 10000)
        if round(neu) != round(x["kcal"]):  # unverändert mitgeschickt (Formular) = im Verhältnis umrechnen
            werte["kcal"] = neu
    conn.execute(
        "UPDATE eintraege SET mahlzeit = ?, menge_g = ?, portionen = ?, portion_name = ?, kcal = ?, eiweiss = ?, "
        "kohlenhydrate = ?, fett = ? WHERE id = ? AND nutzer_id = ?",
        (mahlzeit, menge, anzahl, portion_name, werte["kcal"], werte["eiweiss"], werte["kohlenhydrate"],
         werte["fett"], x["id"], nutzer_id),
    )
    return eintrag(conn, nutzer_id, x["id"])


def eintrag_loeschen(conn: sqlite3.Connection, nutzer_id: int, eintrag_id: int) -> bool:
    return conn.execute("DELETE FROM eintraege WHERE id = ? AND nutzer_id = ?", (eintrag_id, nutzer_id)).rowcount > 0


def ziel_setzen(conn: sqlite3.Connection, nutzer_id: int, kcal, eiweiss=None, kohlenhydrate=None, fett=None,
                ab: date | None = None) -> None:
    """Gilt ab `ab` (sonst heute). Frühere Tage behalten ihr altes Ziel."""
    conn.execute(
        "INSERT INTO ziele (nutzer_id, ab_datum, kcal, eiweiss, kohlenhydrate, fett) VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(nutzer_id, ab_datum) DO UPDATE SET kcal = excluded.kcal, eiweiss = excluded.eiweiss, "
        "kohlenhydrate = excluded.kohlenhydrate, fett = excluded.fett",
        (
            nutzer_id, (ab or zeit.heute()).isoformat(), zahl(kcal, "Kalorien", 500, 10000),
            zahl(eiweiss, "Eiweiß", 0, 1000, leer=None), zahl(kohlenhydrate, "Kohlenhydrate", 0, 2000, leer=None),
            zahl(fett, "Fett", 0, 1000, leer=None),
        ),
    )


def ziel_am(conn: sqlite3.Connection, nutzer_id: int, datum: date) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM ziele WHERE nutzer_id = ? AND ab_datum <= ? ORDER BY ab_datum DESC LIMIT 1",
        (nutzer_id, datum.isoformat()),
    ).fetchone()


def tag(conn: sqlite3.Connection, nutzer_id: int, datum: date) -> dict:
    """Alles für die Tagesansicht: Einträge je Mahlzeit, Summen, Ziel."""
    zeilen = conn.execute(
        "SELECT * FROM eintraege WHERE nutzer_id = ? AND datum = ? ORDER BY id", (nutzer_id, datum.isoformat())
    ).fetchall()
    mahlzeiten = {schluessel: [] for schluessel, _ in MAHLZEITEN}
    summe = dict.fromkeys(NAEHRWERTE, 0.0)
    for z in zeilen:
        mahlzeiten[z["mahlzeit"]].append(z)
        for n in NAEHRWERTE:
            summe[n] += z[n]
    return {"mahlzeiten": mahlzeiten, "summe": summe, "ziel": ziel_am(conn, nutzer_id, datum)}


def verlauf(conn: sqlite3.Connection, nutzer_id: int, bis: date, tage: int = 14) -> list[dict]:
    """Die letzten Tage bis `bis`, neuester zuerst: Datum, gegessene kcal, Ziel-kcal (oder None)."""
    von = bis - timedelta(days=tage - 1)
    summen = dict(conn.execute(
        "SELECT datum, SUM(kcal) FROM eintraege WHERE nutzer_id = ? AND datum BETWEEN ? AND ? GROUP BY datum",
        (nutzer_id, von.isoformat(), bis.isoformat()),
    ).fetchall())
    liste = []
    for i in range(tage):
        d = bis - timedelta(days=i)
        ziel = ziel_am(conn, nutzer_id, d)
        liste.append({"datum": d, "kcal": summen.get(d.isoformat(), 0.0), "ziel": ziel["kcal"] if ziel else None})
    return liste
