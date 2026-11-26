"""Routen für das Geplante beim Training: Übung an den Tag hängen, geplante Sätze, Reihenfolge, Supersatz, tauschen,
entfernen (aus dem Pop-up, mit `X-Blatt` als JSON samt neuem Inhalt), Notiz und Pause je Übung, Uhr (Start/Ende),
Notiz zum Training, Vorlagen und „wie letztes Mal“ (von der Seite, mit Weiterleitung)."""
from __future__ import annotations

from starlette.responses import JSONResponse

from kalorien.fach import training, trainingsplan
from kalorien.kern import zeit
from kalorien.kern.pruefen import Fehler
from kalorien.web.geruest import weiter
from kalorien.web.training import ist_blatt, pop_html, tag_lesen, zahl_lesen


def _im_pop(request, conn, nutzer, form, tun, meldung: str = ""):
    """Gemeinsamer Ablauf der Knöpfe im Pop-up: `tun(u, d)` ausführen, dann neuer Inhalt (JSON) oder zurück."""
    d, heute = tag_lesen(request, form)
    u = training.uebung(conn, zahl_lesen(form.get("uebung_id")))
    if u is None:
        return weiter(f"/training?d={d}", fehler="Die Übung gibt es nicht mehr.")
    try:
        ergebnis = tun(u, d)
    except Fehler as f:
        conn.rollback()
        if ist_blatt(request):
            return JSONResponse({"fehler": str(f)}, 400)
        return weiter(f"/training/uebung/{u['id']}?d={d}", fehler=str(f))
    text = ergebnis if isinstance(ergebnis, str) else meldung
    if ist_blatt(request):
        return JSONResponse({"html": pop_html(conn, nutzer, u, d, heute), "meldung": text})
    return weiter(f"/training/uebung/{u['id']}?d={d}", text)


def neu(request, conn, nutzer, form):
    """Übung aus der Suche gewählt: an den Tag hängen, dann ihr Pop-up."""
    d, _ = tag_lesen(request, form)
    try:
        trainingsplan.hinzufuegen(conn, nutzer["id"], d, zahl_lesen(form.get("uebung_id")))
    except Fehler as f:
        if ist_blatt(request):
            return JSONResponse({"fehler": str(f)}, 400)
        return weiter(f"/training?d={d}", fehler=str(f))
    ziel = f"/training/uebung/{zahl_lesen(form.get('uebung_id'))}?d={d}"
    return JSONResponse({"pop": ziel}) if ist_blatt(request) else weiter(ziel)


def ziel(request, conn, nutzer, form):
    return _im_pop(request, conn, nutzer, form,
                   lambda u, d: trainingsplan.ziel_setzen(conn, nutzer["id"], d, u["id"], form.get("saetze")))


def schieben(request, conn, nutzer, form):
    richtung = zahl_lesen(form.get("richtung"))

    def tun(u, d):
        if not trainingsplan.verschieben(conn, nutzer["id"], d, u["id"], richtung):
            return "Schon ganz vorn" if richtung < 0 else "Schon ganz hinten"
        return "Weiter nach vorn" if richtung < 0 else "Weiter nach hinten"
    return _im_pop(request, conn, nutzer, form, tun)


def supersatz(request, conn, nutzer, form):
    return _im_pop(request, conn, nutzer, form, lambda u, d: (
        "Supersatz mit der Übung davor" if trainingsplan.supersatz_umschalten(conn, nutzer["id"], d, u["id"])
        else "Kein Supersatz mehr"))


def tauschen(request, conn, nutzer, form):
    """Übung `alt` durch `uebung_id` ersetzen (aus dem Blatt im Tausch-Modus), dann das Pop-up der neuen."""
    d, _ = tag_lesen(request, form)
    neu_id = zahl_lesen(form.get("uebung_id"))
    try:
        trainingsplan.tauschen(conn, nutzer["id"], d, zahl_lesen(form.get("alt")), neu_id)
    except Fehler as f:
        conn.rollback()
        if ist_blatt(request):
            return JSONResponse({"fehler": str(f)}, 400)
        return weiter(f"/training?d={d}", fehler=str(f))
    ziel_adresse = f"/training/uebung/{neu_id}?d={d}"
    if ist_blatt(request):
        return JSONResponse({"pop": ziel_adresse, "meldung": "Getauscht"})
    return weiter(ziel_adresse, "Getauscht")


def entfernen(request, conn, nutzer, form):
    d, _ = tag_lesen(request, form)
    weg = trainingsplan.entfernen(conn, nutzer["id"], d, zahl_lesen(form.get("uebung_id")))
    meldung = f"Entfernt (mit {weg} {'Satz' if weg == 1 else 'Sätzen'})" if weg else "Entfernt"
    if ist_blatt(request):
        return JSONResponse({"zu": True, "meldung": meldung})
    return weiter(f"/training?d={d}", meldung)


def uebung_notiz(request, conn, nutzer, form):
    return _im_pop(request, conn, nutzer, form, lambda u, d: trainingsplan.notiz_merken(
        conn, nutzer["id"], u["id"], form.get("notiz")), "Notiz gespeichert")


def pause(request, conn, nutzer, form):
    """Pausenzeit je Übung merken. Von der Pausen-Uhr (`pause.js`) ohne neuen Inhalt, aus dem Pop-up mit."""
    if form.get("still"):
        u = training.uebung(conn, zahl_lesen(form.get("uebung_id")))
        try:
            sekunden = trainingsplan.pause_merken(conn, nutzer["id"], u["id"], form.get("sekunden")) if u else None
        except Fehler as f:
            return JSONResponse({"fehler": str(f)}, 400)
        return JSONResponse({"pause": sekunden})
    return _im_pop(request, conn, nutzer, form, lambda u, d: trainingsplan.pause_merken(
        conn, nutzer["id"], u["id"], form.get("sekunden")) and None, "Pause geändert")


# ---------- von der Seite (mit Weiterleitung) ----------

def _auf_seite(request, conn, form, tun, meldung: str):
    d, _ = tag_lesen(request, form)
    try:
        ergebnis = tun(d)
    except Fehler as f:
        conn.rollback()
        return weiter(f"/training?d={d}", fehler=str(f))
    return weiter(f"/training?d={d}", ergebnis if isinstance(ergebnis, str) else meldung)


def start(request, conn, nutzer, form):
    return _auf_seite(request, conn, form, lambda d: trainingsplan.starten(conn, nutzer["id"], d), "Training läuft")


def ende(request, conn, nutzer, form):
    return _auf_seite(request, conn, form, lambda d: trainingsplan.beenden(conn, nutzer["id"], d), "Training beendet, stark!")


def notiz(request, conn, nutzer, form):
    return _auf_seite(request, conn, form, lambda d: trainingsplan.notiz_setzen(conn, nutzer["id"], d, form.get("notiz")),
                      "Notiz gespeichert")


def vorlage(request, conn, nutzer, form):
    def tun(d):
        _, ersetzt = trainingsplan.vorlage_speichern(conn, nutzer["id"], d, form.get("name"))
        return "Vorlage ersetzt" if ersetzt else "Vorlage gespeichert"
    return _auf_seite(request, conn, form, tun, "")


def _anzahl_text(neu: int) -> str:
    return f"{neu} {'Übung' if neu == 1 else 'Übungen'} übernommen" if neu else "War schon alles dabei"


def vorlage_start(request, conn, nutzer, form):
    return _auf_seite(request, conn, form, lambda d: _anzahl_text(
        trainingsplan.vorlage_starten(conn, nutzer["id"], zahl_lesen(form.get("id")), d)), "")


def vorlage_loeschen(request, conn, nutzer, form):
    def tun(d):
        if not trainingsplan.vorlage_loeschen(conn, nutzer["id"], zahl_lesen(form.get("id"))):
            raise Fehler("Die Vorlage gibt es nicht mehr.")
        return "Vorlage gelöscht"
    return _auf_seite(request, conn, form, tun, "")


def wiederholen(request, conn, nutzer, form):
    von = zeit.datum_lesen(form.get("von"), zeit.heute())
    return _auf_seite(request, conn, form, lambda d: _anzahl_text(trainingsplan.wiederholen(conn, nutzer["id"], von, d)), "")
