"""Routen der Seite „Training“: Tag, Übung suchen und anlegen, Pop-up einer Übung, Satz speichern/löschen,
Körpergewicht, Export. Geplantes (Reihenfolge, Vorlagen, Uhr …) in `trainingsplan.py`. HTML in `training_html.py`
und `training_pop.py`, Fachliches in `fach/`.

Mit Kopfzeile `X-Blatt` (von `training.js`) antworten die Formulare mit JSON, damit das Pop-up offen bleibt.
Ohne JS sind es normale Formulare mit Weiterleitung.
"""
from __future__ import annotations

import csv
import io

from starlette.responses import HTMLResponse, JSONResponse, Response

from kalorien.fach import fortschritt, training, trainingsplan, uebersicht, verbrauch
from kalorien.kern import zeit
from kalorien.kern.pruefen import Fehler
from kalorien.web import training_html, training_pop
from kalorien.web.geruest import html_seite, weiter


def tag_lesen(request, form=None):
    heute = zeit.heute()
    return zeit.datum_lesen((form or {}).get("d") or request.query_params.get("d"), heute), heute


def ist_blatt(request) -> bool:
    return bool(request.headers.get("x-blatt"))


def zahl_lesen(wert) -> int:
    try:
        return int(wert or 0)
    except ValueError:
        return 0


def _vergleiche(conn, nutzer_id: int, uebungen: list[dict], d) -> list[dict]:
    """Je Übung des Tages: Vergleich mit dem letzten Mal (`delta`, `frueher`) und der Satz mit der Bestleistung
    (`beste_id`, nur wenn es schon frühere Tage gab, sonst wäre der allererste Satz gleich eine Bestleistung)."""
    for u in uebungen:
        u.update(delta=None, frueher=None, beste_id=None)
        if u["uebung_id"] is None:
            continue
        frueher = training.letztes_mal(conn, nutzer_id, u["uebung_id"], d)
        if frueher is None:
            continue
        art = {"id": u["uebung_id"], "koerpergewicht": u["koerpergewicht"], "cardio": u["cardio"]}
        beste = fortschritt.bester_satz(conn, nutzer_id, art)
        u.update(delta=uebersicht.je_uebung(u["saetze"], frueher[1], u["koerpergewicht"], u["cardio"]),
                 frueher=frueher[0], beste_id=beste["id"] if beste is not None else None)
    return uebungen


def seite(request, conn, nutzer, form):
    d, heute = tag_lesen(request)
    nid = nutzer["id"]
    einheit = trainingsplan.einheit(conn, nid, d)
    anteile = verbrauch.anteile(conn, nid, d)
    daten = {
        "uebungen": _vergleiche(conn, nid, training.tag(conn, nid, d), d),
        "kcal": verbrauch.kcal_schaetzung(conn, nid, d),
        "dauer": anteile["kraft_min"] + sum(m for _, m in anteile["cardio"]),
        "leiste": uebersicht.wochenleiste(conn, nid, d), "serie": uebersicht.serie(conn, nid, heute),
        "wochen": uebersicht.wochen(conn, nid, d), "rekord_tage": uebersicht.TAGE_BESTLEISTUNGEN,
        "rekorde": uebersicht.bestleistungen(conn, nid, d),
        "kg": verbrauch.koerpergewicht_am(conn, nid, d), "uhr": trainingsplan.uhr(conn, nid, d),
        "woche": fortschritt.woche_muskeln(conn, nid, d), "vorlagen": trainingsplan.vorlagen(conn, nid),
        "letztes": trainingsplan.letztes_training(conn, nid, d), "notiz": einheit["notiz"] if einheit else "",
    }
    inhalt = training_html.seite(daten, d, heute)
    return html_seite(request, f"Training · {zeit.datum_text(d, heute)}", inhalt, nutzer, "training")


def suche(request, conn, nutzer, form):
    d, _ = tag_lesen(request)
    q = request.query_params.get("q", "")
    zeilen = training.uebungen_suchen(conn, nutzer["id"], q)
    if q.strip():
        return HTMLResponse(training_html.treffer(zeilen, d))
    if not zeilen:
        return HTMLResponse("")
    titel = "Zuletzt gemacht" if zeilen[0]["zuletzt"] else "Machen die anderen oft"
    return HTMLResponse(training_html.treffer(zeilen, d, titel))


def uebung_neu(request, conn, nutzer, form):
    """Neue Übung (für alle) und gleich an den Tag hängen; mit `tauschen` statt der Übung von vorher."""
    d, _ = tag_lesen(request, form)
    art = form.get("art") or ("koerper" if form.get("koerpergewicht") else "gewicht")
    alt = zahl_lesen(form.get("tauschen"))
    try:
        uebung_id, schon = training.uebung_neu(conn, nutzer["id"], form.get("name"), art == "koerper", art == "cardio")
        if alt:
            trainingsplan.tauschen(conn, nutzer["id"], d, alt, uebung_id)
        else:
            trainingsplan.hinzufuegen(conn, nutzer["id"], d, uebung_id)
    except Fehler as f:
        conn.rollback()
        if ist_blatt(request):
            return JSONResponse({"fehler": str(f)}, 400)
        return weiter(f"/training?d={d}", fehler=str(f))
    ziel = f"/training/uebung/{uebung_id}?d={d}"
    meldung = "Die Übung gab es schon" if schon else "Übung angelegt"
    if ist_blatt(request):
        return JSONResponse({"pop": ziel, "meldung": meldung})
    return weiter(ziel, meldung)


def pop_daten(conn, nutzer_id: int, u, d) -> dict:
    tag = training.tag(conn, nutzer_id, d)
    stelle = next((i for i, x in enumerate(tag) if x["uebung_id"] == u["id"]), None)
    zeile = tag[stelle] if stelle is not None else None
    vorschlag = fortschritt.vorschlag(conn, nutzer_id, u, d, zeile["ziel_wdh"] if zeile else None)
    langhantel = training.ist_langhantel(u)
    saetze = training.saetze_am(conn, nutzer_id, u["id"], d)
    letztes = training.letztes_mal(conn, nutzer_id, u["id"], d)
    return {
        "zeile": zeile, "vorige": tag[stelle - 1]["name"] if stelle else "",
        "saetze": saetze,
        "vorschlag": vorschlag, "cardio_vorschlag": fortschritt.cardio_vorschlag(conn, nutzer_id, u, d),
        "steigung_vorschlag": fortschritt.steigung_vorschlag(conn, nutzer_id, u, d),
        "letztes_mal": letztes,
        "beste": fortschritt.bester_satz(conn, nutzer_id, u),
        "verlauf": fortschritt.verlauf(conn, nutzer_id, u, d),
        "letzte_male": fortschritt.letzte_male(conn, nutzer_id, u["id"], d),
        "meine": trainingsplan.meine(conn, nutzer_id, u["id"]), "langhantel": langhantel,
        "aufwaermen": [] if u["koerpergewicht"] else fortschritt.aufwaermen(vorschlag[0], langhantel),
        "vergleich": uebersicht.je_satz(saetze, letztes[1] if letztes else [], bool(u["koerpergewicht"]), bool(u["cardio"])),
        "offen_vorher": uebersicht.noch_offen(saetze, letztes[1]) if letztes else [],
    }


def pop_html(conn, nutzer, u, d, heute, fehler: str = "") -> str:
    return training_pop.uebung(u, d, heute, pop_daten(conn, nutzer["id"], u, d), pop=True, fehler=fehler)


def uebung(request, conn, nutzer, form):
    """Eine Übung an einem Tag: als Pop-up (`?pop=1`) oder als ganze Seite (ohne JS)."""
    d, heute = tag_lesen(request)
    u = training.uebung(conn, request.path_params["id"])
    if u is None:
        return weiter(f"/training?d={d}", fehler="Die Übung gibt es nicht mehr.")
    if request.query_params.get("pop"):
        return HTMLResponse(pop_html(conn, nutzer, u, d, heute))
    inhalt = training_pop.uebung(u, d, heute, pop_daten(conn, nutzer["id"], u, d))
    return html_seite(request, u["name"], inhalt, nutzer, "training")


def satz(request, conn, nutzer, form):
    """Satz speichern (neu, auch mehrere auf einmal, oder mit `satz_id` ändern). Meldet eine neue Bestleistung und
    sagt `training.js`, ob die Pausen-Uhr laufen soll oder es im Supersatz mit der nächsten Übung weitergeht."""
    d, heute = tag_lesen(request, form)
    u = training.uebung(conn, zahl_lesen(form.get("uebung_id")))
    if u is None:
        return weiter(f"/training?d={d}", fehler="Die Übung gibt es nicht mehr.")
    satz_id = zahl_lesen(form.get("satz_id")) or None
    try:
        vorher = fortschritt.kennzahlen(conn, nutzer["id"], u, ohne_id=satz_id)
        neu_id = training.satz_speichern(
            conn, nutzer["id"], d, u["id"], form.get("gewicht"), form.get("wiederholungen"), satz_id,
            art=form.get("art") or "normal", rir=form.get("rir"), seite=form.get("seite") or "",
            dauer_min=form.get("dauer_min"), strecke_km=form.get("strecke_km"), anzahl=form.get("anzahl") or 1,
            steigung_pct=form.get("steigung_pct"))
    except Fehler as f:
        conn.rollback()
        if ist_blatt(request):
            return JSONResponse({"fehler": str(f)}, 400)
        return weiter(f"/training/uebung/{u['id']}?d={d}", fehler=str(f))
    rekord = fortschritt.rekord_text(u, training.satz(conn, nutzer["id"], neu_id), vorher)
    anzahl = zahl_lesen(form.get("anzahl")) or 1
    meldung = rekord or ("Geändert" if satz_id else (f"{anzahl} Sätze gespeichert" if anzahl > 1 else "Satz gespeichert"))
    if not ist_blatt(request):
        return weiter(f"/training/uebung/{u['id']}?d={d}", meldung)
    naechste = None if satz_id else trainingsplan.supersatz_weiter(training.tag(conn, nutzer["id"], d), u["id"])
    pause = None if satz_id or naechste or u["cardio"] else trainingsplan.meine(conn, nutzer["id"], u["id"])["pause_s"]
    return JSONResponse({
        "html": pop_html(conn, nutzer, u, d, heute), "meldung": meldung, "pause": pause,
        "weiter": f"/training/uebung/{naechste}?d={d}" if naechste else None,
    })


def satz_loeschen(request, conn, nutzer, form):
    d, heute = tag_lesen(request, form)
    s = training.satz(conn, nutzer["id"], zahl_lesen(form.get("id")))
    weg = s is not None and training.satz_loeschen(conn, nutzer["id"], s["id"])
    meldung, fehler = ("Gelöscht", "") if weg else ("", "Den Satz gibt es nicht mehr.")
    u = training.uebung(conn, s["uebung_id"]) if s is not None and s["uebung_id"] is not None else None
    if ist_blatt(request):
        if u is None:
            return JSONResponse({"fehler": fehler or "Die Übung gibt es nicht mehr."}, 400)
        return JSONResponse({"html": pop_html(conn, nutzer, u, d, heute), "meldung": meldung})
    ziel = f"/training/uebung/{u['id']}?d={d}" if u is not None else f"/training?d={d}"
    return weiter(ziel, meldung, fehler)


def koerpergewicht(request, conn, nutzer, form):
    """Gilt ab dem gezeigten Tag (höchstens ab heute). Aus dem Verlauf (`zurueck=verlauf`) geht es dorthin zurück."""
    d, heute = tag_lesen(request, form)
    ziel = {"verlauf": "/verlauf", "tag": f"/tag?d={d}"}.get(form.get("zurueck"), f"/training?d={d}")
    try:
        verbrauch.koerpergewicht_setzen(conn, nutzer["id"], form.get("kg"), min(d, heute))
    except Fehler as f:
        return weiter(ziel, fehler=str(f))
    return weiter(ziel, "Gewicht gespeichert")


def export(request, conn, nutzer, form):
    """Alle eigenen Sätze als CSV (Semikolon und BOM, damit Excel es auf Deutsch richtig öffnet)."""
    puffer = io.StringIO()
    schreiber = csv.writer(puffer, delimiter=";", lineterminator="\r\n")
    schreiber.writerow(["Datum", "Übung", "Art", "Seite", "Gewicht kg", "Wiederholungen", "RIR", "Dauer min",
                        "Strecke km", "Steigung %"])
    komma = lambda wert: "" if wert is None else f"{wert:g}".replace(".", ",")  # noqa: E731
    for s in conn.execute("SELECT * FROM saetze WHERE nutzer_id = ? ORDER BY datum, id", (nutzer["id"],)):
        schreiber.writerow([
            s["datum"], s["name"], training.ARTEN[s["art"]], training.SEITEN[s["seite"]] if s["seite"] else "",
            komma(s["gewicht_kg"]), komma(s["wiederholungen"]), komma(s["rir"]),
            komma(round(s["dauer_s"] / 60, 2) if s["dauer_s"] else None),
            komma(round(s["strecke_m"] / 1000, 2) if s["strecke_m"] else None), komma(s["steigung_pct"]),
        ])
    return Response("﻿" + puffer.getvalue(), media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="training-{zeit.heute()}.csv"', "Cache-Control": "no-store"})
