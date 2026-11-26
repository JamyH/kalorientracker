"""Die Starlette-App: Routentabelle, Tagebuch- und Freunde-Seiten, feste Dateien, Technik (`/gesund`, `/version`).

Jede Seite läuft im Thread (`seite(...)`), damit eine langsame Abfrage nicht den ganzen Server anhält.
Fachliches steht in `fach/`, HTML in `seiten.py`.
"""
from __future__ import annotations

import json
from urllib.parse import quote

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from starlette.routing import Route

from kalorien.fach import fotos, freunde, openfoodfacts, tagebuch, verbrauch
from kalorien.kern import config, db, zeit
from kalorien.kern.pruefen import Fehler
from kalorien.web import freunde as freunde_seite
from kalorien.web import gewicht as gewicht_html
from kalorien.web import eintrag_html, foto, konto, mcp, seiten
from kalorien.web import training as training_seite
from kalorien.web import trainingsplan as plan_seite
from kalorien.web.geruest import VERSION, Kopfzeilen, html_seite, seite, weiter

# Damit das Handy die Seite „zum Home-Bildschirm“ legen kann und sie dann wie eine App ohne Browser-Leiste startet
_MANIFEST = {
    "name": "Kalorien", "short_name": "Kalorien", "lang": "de", "start_url": "/tag", "scope": "/",
    "display": "standalone", "background_color": "#0e0f0e", "theme_color": "#0e0f0e",
    "icons": [
        {"src": f"/icon-{groesse}.png?v={VERSION}", "sizes": f"{groesse}x{groesse}", "type": "image/png", "purpose": zweck}
        for groesse in (192, 512) for zweck in ("any", "maskable")
    ],
}
_JS, _PNG = "text/javascript; charset=utf-8", "image/png"
# Vorladen (Chrome/Android): Menüpunkte und Nachbartage holt der Browser gleich nach dem Laden,
# beim Antippen baut er die Seite schon fertig auf. So wartet ein Tipp nicht mehr aufs Netz.
_VORAB = ".leiste a:not(.aktiv), #tag-zurueck, #tag-vor"
_VORLADEN = {
    "prefetch": [{"source": "document", "where": {"selector_matches": _VORAB}, "eagerness": "immediate"}],
    "prerender": [{"source": "document", "where": {"selector_matches": _VORAB}, "eagerness": "moderate"}],
}
_DATEIEN = {
    "stil.css": ((config.WEB_DIR / "stil.css").read_bytes(), "text/css; charset=utf-8"),
    "app.js": ((config.WEB_DIR / "app.js").read_bytes(), _JS),
    "blatt.js": ((config.WEB_DIR / "blatt.js").read_bytes(), _JS),
    "scan.js": ((config.WEB_DIR / "scan.js").read_bytes(), _JS),
    "foto.js": ((config.WEB_DIR / "foto.js").read_bytes(), _JS),
    "training.js": ((config.WEB_DIR / "training.js").read_bytes(), _JS),
    "pause.js": ((config.WEB_DIR / "pause.js").read_bytes(), _JS),
    "zxing.min.js": ((config.WEB_DIR / "fremd" / "zxing.min.js").read_bytes(), _JS),
    "icon.svg": ((config.WEB_DIR / "icon.svg").read_bytes(), "image/svg+xml"),
    "icon-192.png": ((config.WEB_DIR / "icon-192.png").read_bytes(), _PNG),
    "icon-512.png": ((config.WEB_DIR / "icon-512.png").read_bytes(), _PNG),
    "apple-touch-icon.png": ((config.WEB_DIR / "apple-touch-icon.png").read_bytes(), _PNG),
    "manifest.webmanifest": (json.dumps(_MANIFEST).encode(), "application/manifest+json"),
    "vorladen.json": (json.dumps(_VORLADEN).encode(), "application/speculationrules+json"),
}


# ---------- Tagebuch ----------

def tag(request, conn, nutzer, form):
    heute = zeit.heute()
    d = zeit.datum_lesen(request.query_params.get("d"), heute)
    gewogen = verbrauch.koerpergewicht_verlauf(conn, nutzer["id"], d, tage=1)
    daten = {**tagebuch.tag(conn, nutzer["id"], d), "fotos": fotos.vom_tag(conn, nutzer["id"], d),
             "training_kcal": verbrauch.kcal_schaetzung(conn, nutzer["id"], d),
             "gewicht": gewogen[0][1] if gewogen else None,
             "gewicht_zuletzt": verbrauch.koerpergewicht_am(conn, nutzer["id"], d)}
    return html_seite(request, zeit.datum_text(d, heute), seiten.tag(daten, d, heute), nutzer, "tag")


def suche(request, conn, nutzer, form):
    q = request.query_params.get("q", "")
    zeilen = tagebuch.lebensmittel_suchen(conn, nutzer["id"], q)
    # ohne Suchtext = „zuletzt gegessen“; ist das leer, einfach nichts zeigen
    return HTMLResponse(
        seiten.treffer(zeilen, zuletzt=not q.strip(), online=len(q.strip()) >= 2) if zeilen or q.strip() else ""
    )


def suche_online(request, conn, nutzer, form):
    """Marken-Produkte bei Open Food Facts nach Namen. Gespeichert wird erst, was jemand auswählt
    (das Blatt holt es dann über `/barcode`); was wir schon haben, steht oben in der normalen Liste."""
    q = request.query_params.get("q", "").strip()
    if len(q) < 2:
        return HTMLResponse("")
    try:
        produkte = openfoodfacts.suchen(q)
    except OSError:
        return HTMLResponse(seiten.online_treffer([], "Open Food Facts antwortet gerade nicht. Gleich noch einmal versuchen."))
    bekannt = {r[0] for r in conn.execute(
        f"SELECT barcode FROM lebensmittel WHERE barcode IN ({','.join('?' * len(produkte))})", [p["code"] for p in produkte]
    )} if produkte else set()
    return HTMLResponse(seiten.online_treffer([p for p in produkte if p["code"] not in bekannt]))


def barcode(request, conn, nutzer, form):
    """Für den Scanner: Lebensmittel zum Barcode, erst bei uns, sonst bei Open Food Facts (und dann merken)."""
    code = openfoodfacts.barcode_pruefen(request.query_params.get("code"))
    if code is None:
        return JSONResponse({"fehler": "Das ist kein Barcode (8 bis 14 Ziffern)."}, 400)
    lm = tagebuch.lebensmittel_mit_barcode(conn, code)
    if lm is None:
        # Hier ist noch nichts geschrieben, die Datenbank ist also während des Abrufs nicht gesperrt.
        try:
            produkt = openfoodfacts.holen(code)
        except OSError:
            return JSONResponse({"fehler": "Open Food Facts antwortet gerade nicht. Bitte von Hand suchen."}, 502)
        if produkt is None or not produkt["name"] or produkt["kcal_100"] is None:
            # unbekannt oder ohne Kalorien: der Nutzer legt es an, der Barcode wird dabei gemerkt
            return JSONResponse({"gefunden": False, "code": code, "name": produkt["name"] if produkt else ""})
        try:
            lm_id, _ = tagebuch.lebensmittel_neu(
                conn, nutzer["id"], produkt["name"], produkt["kcal_100"], produkt["eiweiss_100"],
                produkt["kohlenhydrate_100"], produkt["fett_100"], produkt["portion_g"], marke=produkt["marke"],
                barcode=code, quelle="openfoodfacts", portion_name=produkt.get("portion_name", ""),
            )
        except tagebuch.Doppelt:
            # gleicher Name und Marke, aber andere Werte (z. B. andere Sorte): eigenes Produkt mit Barcode
            lm_id = tagebuch.lebensmittel_anlegen(
                conn, nutzer["id"], produkt["name"], produkt["kcal_100"], produkt["eiweiss_100"],
                produkt["kohlenhydrate_100"], produkt["fett_100"], produkt["portion_g"], marke=produkt["marke"],
                barcode=code, quelle="openfoodfacts", portion_name=produkt.get("portion_name", ""),
            )
        lm = tagebuch.lebensmittel(conn, lm_id)
    return JSONResponse({"gefunden": True, **_lm_kurz(lm)})


def _lm_kurz(lm) -> dict:
    """Was das Blatt „Eintragen“ von einem Lebensmittel braucht."""
    return {"id": lm["id"], "name": tagebuch.anzeigename(lm), "kcal": lm["kcal_100"], "portion": lm["portion_g"] or 0,
            "portion_name": lm["portion_name"]}


def lebensmittel(request, conn, nutzer, form):
    """Lebensmittel korrigieren: als Pop-up (`?pop=1`, nur das Formular) oder als ganze Seite."""
    heute = zeit.heute()
    d = zeit.datum_lesen(form.get("d") or request.query_params.get("d"), heute)
    lm = tagebuch.lebensmittel(conn, request.path_params["id"])
    if lm is None:
        return weiter(f"/tag?d={d}", fehler="Das Lebensmittel gibt es nicht mehr.")
    blatt = bool(request.headers.get("x-blatt"))
    if request.method == "POST":
        try:
            lm = tagebuch.lebensmittel_aendern(
                conn, nutzer["id"], lm["id"], d, form.get("name"), form.get("kcal"), form.get("eiweiss"),
                form.get("kohlenhydrate"), form.get("fett"), form.get("portion"), marke=form.get("marke", ""),
                portion_name=form.get("portion_name", ""),
            )
        except Fehler as f:
            conn.rollback()
            if blatt:
                return JSONResponse({"fehler": str(f)}, 400)
            return html_seite(request, "Korrigieren", seiten.lebensmittel(lm, d, heute, str(f), form), nutzer, "tag", 400)
        if blatt:
            return JSONResponse({"lm": _lm_kurz(lm), "weiter": f"/tag?d={d}&m=Korrigiert"})
        return weiter(f"/tag?d={d}", "Korrigiert")
    if request.query_params.get("pop"):
        return HTMLResponse(seiten.lebensmittel(lm, d, heute, pop=True))
    return html_seite(request, "Korrigieren", seiten.lebensmittel(lm, d, heute), nutzer, "tag")


def eintrag_aendern(request, conn, nutzer, form):
    """Eigenen Eintrag ändern: als Pop-up (`?pop=1`, nur das Formular) oder als ganze Seite; Speichern lädt den Tag."""
    heute = zeit.heute()
    d = zeit.datum_lesen(form.get("d") or request.query_params.get("d"), heute)
    x = tagebuch.eintrag(conn, nutzer["id"], request.path_params["id"])
    if x is None:
        return weiter(f"/tag?d={d}", fehler="Diesen Eintrag gibt es nicht (mehr).")
    lm = tagebuch.lebensmittel(conn, x["lebensmittel_id"]) if x["lebensmittel_id"] else None
    if request.method == "POST":
        in_portionen = form.get("einheit") == "portion"
        try:
            tagebuch.eintrag_aendern(
                conn, nutzer["id"], x["id"], mahlzeit=form.get("mahlzeit"),
                menge_g=None if in_portionen else form.get("menge"), portionen=form.get("menge") if in_portionen else None,
                kcal=form.get("kcal"))
        except Fehler as f:
            conn.rollback()
            return html_seite(request, "Eintrag ändern", eintrag_html.eintrag(x, lm, d, str(f)), nutzer, "tag", 400)
        return weiter(f"/tag?d={d}", "Geändert")
    if request.query_params.get("pop"):
        return HTMLResponse(eintrag_html.eintrag(x, lm, d, pop=True))
    return html_seite(request, "Eintrag ändern", eintrag_html.eintrag(x, lm, d), nutzer, "tag")


def eintrag(request, conn, nutzer, form):
    d = zeit.datum_lesen(form.get("d"), zeit.heute())
    schon_da = False
    try:
        if form.get("lebensmittel_id"):
            try:
                lm_id = int(form["lebensmittel_id"])
            except ValueError:
                raise Fehler("Das Lebensmittel gibt es nicht mehr.") from None
        elif form.get("neu_name", "").strip():
            # gibt es das schon (gleicher Name, ähnliche Werte), wird das vorhandene genommen
            lm_id, schon_da = tagebuch.lebensmittel_neu(
                conn, nutzer["id"], form["neu_name"], form.get("neu_kcal"), form.get("neu_eiweiss"),
                form.get("neu_kohlenhydrate"), form.get("neu_fett"), form.get("neu_portion"),
                barcode=openfoodfacts.barcode_pruefen(form.get("neu_barcode")),  # nach erfolglosem Scan
                portion_name=form.get("neu_portion_name", ""),
            )
        else:
            raise Fehler("Bitte ein Lebensmittel wählen oder neu anlegen.")
        # Menge als Anzahl Portionen (`einheit=portion`) oder in Gramm; `menge_g` = alte Form ohne Einheit
        menge, in_portionen = form.get("menge", form.get("menge_g")), form.get("einheit") == "portion"
        if form.get("portion_merken") and not in_portionen:
            # Lebensmittel ohne Portion: diese Menge wird seine Portion (für alle), der Eintrag ist dann 1 Portion
            in_portionen = tagebuch.portion_merken(conn, lm_id, menge, form.get("portion_name", ""))
            menge = "1" if in_portionen else menge
        if in_portionen:
            tagebuch.eintragen(conn, nutzer["id"], d, form.get("mahlzeit", ""), lm_id, portionen=menge)
        else:
            tagebuch.eintragen(conn, nutzer["id"], d, form.get("mahlzeit", ""), lm_id, menge_g=menge)
    except Fehler as f:
        conn.rollback()  # ein eben angelegtes Lebensmittel nicht ohne Eintrag stehen lassen
        if request.headers.get("x-blatt"):
            antwort = {"fehler": str(f)}
            if isinstance(f, tagebuch.Doppelt):
                antwort["vorhanden"] = _lm_kurz(f.lm)  # das Blatt bietet es zum Antippen an
            return JSONResponse(antwort, 400)
        return weiter(f"/tag?d={d}", fehler=str(f))
    meldung = "Eingetragen (gab es schon)" if schon_da else "Eingetragen"
    if request.headers.get("x-blatt"):
        return JSONResponse({"weiter": f"/tag?d={d}&m={quote(meldung)}"})
    return weiter(f"/tag?d={d}", meldung)


def eintrag_loeschen(request, conn, nutzer, form):
    d = zeit.datum_lesen(form.get("d"), zeit.heute())
    try:
        weg = tagebuch.eintrag_loeschen(conn, nutzer["id"], int(form.get("id", "")))
    except ValueError:
        weg = False
    return weiter(f"/tag?d={d}", "Gelöscht" if weg else "", "" if weg else "Den Eintrag gibt es nicht mehr.")


def verlauf(request, conn, nutzer, form):
    heute = zeit.heute()
    tage = tagebuch.verlauf(conn, nutzer["id"], heute)
    # Geschätzte Trainings-kcal werden vom Gegessenen abgezogen (netto), das Ziel bleibt fest – wie auf der Tagesseite.
    sport = verbrauch.kcal_tage(conn, nutzer["id"], tage[-1]["datum"], heute)
    for t in tage:
        t["sport"] = sport.get(t["datum"], 0.0) if t["ziel"] else 0.0
    punkte = verbrauch.koerpergewicht_verlauf(conn, nutzer["id"], heute)
    gewicht = gewicht_html.abschnitt(punkte, verbrauch.gewicht_trend(punkte), heute)
    return html_seite(request, "Verlauf", seiten.verlauf(tage, heute, gewicht), nutzer, "verlauf")


def freunde_liste(request, conn, nutzer, form):
    personen = freunde.uebersicht(conn, nutzer["id"], zeit.heute())
    return html_seite(request, "Freunde", freunde_seite.liste(personen), nutzer, "freunde")


def freund(request, conn, nutzer, form):
    """Heutiger Tag eines anderen: als Pop-up (`?pop=1`) oder als ganze Seite. Nur ansehen."""
    person = freunde.freund(conn, request.path_params["id"])
    if person is None:
        return weiter("/freunde", fehler="Das Konto gibt es nicht mehr.")
    if person["id"] == nutzer["id"]:
        return RedirectResponse("/tag", 303)
    daten = freunde.tag_von(conn, person["id"], zeit.heute())
    if request.query_params.get("pop"):
        return HTMLResponse(freunde_seite.tag(person, daten, pop=True))
    return html_seite(request, person["name"], freunde_seite.tag(person, daten), nutzer, "freunde")


# ---------- Technik ----------

async def gesund(request: Request) -> Response:
    """Für Überwachung: prüft auch, ob die Datenbank antwortet."""

    def pruefen() -> int:
        with db.offen() as conn:
            return conn.execute("PRAGMA user_version").fetchone()[0]

    return JSONResponse({"ok": True, "schema": await run_in_threadpool(pruefen), "version": VERSION})


async def version(request: Request) -> Response:
    return PlainTextResponse(VERSION, headers={"Cache-Control": "no-store"})


def datei(name: str):
    async def endpunkt(request: Request) -> Response:
        inhalt, art = _DATEIEN[name]
        return Response(inhalt, media_type=art, headers={"Cache-Control": "public, max-age=31536000, immutable"})

    return endpunkt


app = Starlette(
    routes=[
        Route("/", seite(konto.start, offen=True)),
        Route("/anmelden", seite(konto.anmelden, offen=True), methods=["GET", "POST"]),
        Route("/abmelden", seite(konto.abmelden, offen=True), methods=["POST"]),
        Route("/einladung/neu", seite(konto.einladung_neu), methods=["POST"]),
        Route("/einladung/{code}", seite(konto.einladung, offen=True), methods=["GET", "POST"]),
        Route("/passwort", seite(konto.passwort), methods=["POST"]),
        Route("/zuruecksetzen/neu", seite(konto.ruecksetzen_neu), methods=["POST"]),
        Route("/zuruecksetzen/{code}", seite(konto.zuruecksetzen, offen=True), methods=["GET", "POST"]),
        Route("/tag", seite(tag)),
        Route("/suche", seite(suche)),
        Route("/suche/online", seite(suche_online, nacheinander=False)),
        Route("/barcode", seite(barcode, nacheinander=False)),
        Route("/lebensmittel/{id:int}", seite(lebensmittel), methods=["GET", "POST"]),
        Route("/eintrag", seite(eintrag), methods=["POST"]),
        Route("/eintrag/loeschen", seite(eintrag_loeschen), methods=["POST"]),
        Route("/eintrag/{id:int}", seite(eintrag_aendern), methods=["GET", "POST"]),
        Route("/foto", seite(foto.hochladen), methods=["POST"]),
        Route("/foto/loeschen", seite(foto.loeschen), methods=["POST"]),
        Route("/foto/{id:int}", seite(foto.bild)),
        Route("/foto/{id:int}/ansehen", seite(foto.ansehen)),
        Route("/foto/link/{link}", seite(foto.link_seite, offen=True)),
        Route("/foto/link/{link}", seite(foto.link_hochladen, offen=True), methods=["POST"]),
        Route("/training", seite(training_seite.seite)),
        Route("/training/suche", seite(training_seite.suche)),
        Route("/training/uebung/neu", seite(training_seite.uebung_neu), methods=["POST"]),
        Route("/training/uebung/{id:int}", seite(training_seite.uebung)),
        Route("/training/satz", seite(training_seite.satz), methods=["POST"]),
        Route("/training/satz/loeschen", seite(training_seite.satz_loeschen), methods=["POST"]),
        Route("/training/export.csv", seite(training_seite.export)),
        Route("/training/plan/neu", seite(plan_seite.neu), methods=["POST"]),
        Route("/training/plan/ziel", seite(plan_seite.ziel), methods=["POST"]),
        Route("/training/plan/schieben", seite(plan_seite.schieben), methods=["POST"]),
        Route("/training/plan/supersatz", seite(plan_seite.supersatz), methods=["POST"]),
        Route("/training/plan/tauschen", seite(plan_seite.tauschen), methods=["POST"]),
        Route("/training/plan/entfernen", seite(plan_seite.entfernen), methods=["POST"]),
        Route("/training/uebung/notiz", seite(plan_seite.uebung_notiz), methods=["POST"]),
        Route("/training/uebung/pause", seite(plan_seite.pause), methods=["POST"]),
        Route("/training/start", seite(plan_seite.start), methods=["POST"]),
        Route("/training/ende", seite(plan_seite.ende), methods=["POST"]),
        Route("/training/notiz", seite(plan_seite.notiz), methods=["POST"]),
        Route("/training/vorlage", seite(plan_seite.vorlage), methods=["POST"]),
        Route("/training/vorlage/start", seite(plan_seite.vorlage_start), methods=["POST"]),
        Route("/training/vorlage/loeschen", seite(plan_seite.vorlage_loeschen), methods=["POST"]),
        Route("/training/wiederholen", seite(plan_seite.wiederholen), methods=["POST"]),
        Route("/koerpergewicht", seite(training_seite.koerpergewicht), methods=["POST"]),
        Route("/verlauf", seite(verlauf)),
        Route("/freunde", seite(freunde_liste)),
        Route("/freunde/{id:int}", seite(freund)),
        Route("/mehr", seite(konto.mehr)),
        Route("/ziel", seite(konto.ziel), methods=["POST"]),
        Route("/claude/neu", seite(konto.claude_neu), methods=["POST"]),
        Route("/claude/aus", seite(konto.claude_aus), methods=["POST"]),
        Route("/mcp/{token}", mcp.endpunkt, methods=["GET", "POST", "DELETE"]),
        Route("/gesund", gesund),
        Route("/version", version),
        *(Route(f"/{name}", datei(name)) for name in _DATEIEN),
    ],
    middleware=[Middleware(Kopfzeilen), Middleware(GZipMiddleware, minimum_size=500)],
)
