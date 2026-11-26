"""Routen und HTML für die Fotos der Mahlzeiten: hochladen, ansehen (Pop-up), löschen, die Bilddatei selbst.

Privat: jede Route findet nur eigene Fotos, für alle anderen gibt es sie nicht (404).
Verkleinert wird im Browser (`foto.js`), geprüft und von Exif befreit in `fach/fotos.py`.
"""
from __future__ import annotations

from datetime import date

from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response

from kalorien.fach import foto_link, fotos
from kalorien.fach.tagebuch import MAHLZEITEN
from kalorien.kern import zeit
from kalorien.kern.pruefen import Fehler
from kalorien.web.bausteine import e, sym
from kalorien.web.geruest import html_seite, weiter

_WEG = "Das Foto gibt es nicht mehr."


def hochladen(request, conn, nutzer, form):
    d = zeit.datum_lesen(str(form.get("d", "")), zeit.heute())
    blatt = bool(request.headers.get("x-blatt"))
    try:
        bild = form.get("bild")
        if not isinstance(bild, bytes) or not bild:
            raise Fehler("Bitte ein Foto wählen.")
        fotos.speichern(conn, nutzer["id"], d, str(form.get("mahlzeit", "")), bild)
    except Fehler as f:
        conn.rollback()
        if blatt:
            return JSONResponse({"fehler": str(f)}, 400)
        return weiter(f"/tag?d={d}", fehler=str(f))
    if blatt:
        return JSONResponse({"weiter": f"/tag?d={d}&m=Foto+gespeichert"})
    return weiter(f"/tag?d={d}", "Foto gespeichert")


_LINK_ALT = "Der Link ist abgelaufen oder ungültig. Bitte Claude um einen neuen."


def link_seite(request, conn, nutzer, form):
    """Seite zum Upload-Link aus dem Konnektor (`fach/foto_link.py`): ohne Anmeldung, nur ein Knopf.
    Zeigt keine Fotos, nur wie viele die Mahlzeit schon hat."""
    ziel = foto_link.pruefen(conn, request.path_params["link"])
    if ziel is None:
        return html_seite(request, "Foto", f'<section class="schmal"><h1>Foto</h1><p>{_LINK_ALT}</p></section>',
                          status=410)
    nutzer_id, d, mahlzeit = ziel
    name = conn.execute("SELECT name FROM nutzer WHERE id = ?", (nutzer_id,)).fetchone()[0]
    anzahl = len(fotos.vom_tag(conn, nutzer_id, d).get(mahlzeit, []))
    schon = f"Schon da: {anzahl} {'Foto' if anzahl == 1 else 'Fotos'}." if anzahl else ""
    link = e(request.path_params["link"])
    knopf = (f'<button type="button" class="haupt foto-mehr" data-foto="{e(mahlzeit)}" data-d="{d}" '
             f'data-ziel="/foto/link/{link}">{sym("kamera")} Foto wählen</button>'
             if anzahl < fotos.MAX_JE_MAHLZEIT else f"<p>Höchstens {fotos.MAX_JE_MAHLZEIT} Fotos je Mahlzeit.</p>")
    return html_seite(request, "Foto hochladen", f"""<section class="schmal">
<h1>Foto für {e(dict(MAHLZEITEN)[mahlzeit])}</h1>
<p>{d:%d.%m.%Y} · Tagebuch von {e(name)}. {schon}</p>
{knopf}
<p class="klein">Danach zurück zu Claude und Bescheid sagen. Der Link gilt 30 Minuten und kann nur hochladen,
nichts ansehen.</p>
</section>""")


def link_hochladen(request, conn, nutzer, form):
    link = request.path_params["link"]
    ziel = foto_link.pruefen(conn, link)
    blatt = bool(request.headers.get("x-blatt"))
    try:
        if ziel is None:
            raise Fehler(_LINK_ALT)
        bild = form.get("bild")
        if not isinstance(bild, bytes) or not bild:
            raise Fehler("Bitte ein Foto wählen.")
        nutzer_id, d, mahlzeit = ziel
        fotos.speichern(conn, nutzer_id, d, mahlzeit, bild)
    except Fehler as f:
        conn.rollback()
        if blatt:
            return JSONResponse({"fehler": str(f)}, 400)
        return weiter(f"/foto/link/{link}", fehler=str(f))
    if blatt:
        return JSONResponse({"weiter": f"/foto/link/{link}?m=Foto+gespeichert"})
    return weiter(f"/foto/link/{link}", "Foto gespeichert")


def loeschen(request, conn, nutzer, form):
    d = zeit.datum_lesen(str(form.get("d", "")), zeit.heute())
    try:
        weg = fotos.loeschen(conn, nutzer["id"], int(form.get("id", "")))
    except ValueError:
        weg = False
    return weiter(f"/tag?d={d}", "Foto gelöscht" if weg else "", "" if weg else _WEG)


def bild(request, conn, nutzer, form):
    """Die Bilddatei. Jedes Foto hat eine eigene id (Ersetzen gibt eine neue), darf also lange im Browser bleiben,
    aber nur in diesem (`private`)."""
    zeile = fotos.foto(conn, nutzer["id"], request.path_params["id"])
    pfad = fotos.datei(zeile) if zeile is not None else None
    if pfad is None:
        return PlainTextResponse(_WEG, 404)
    return Response(pfad.read_bytes(), media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=31536000, immutable"})


def ansehen(request, conn, nutzer, form):
    """Alle Fotos der Mahlzeit groß, je mit „Löschen“, dazu „Weiteres Foto“: als Pop-up (`?pop=1`) oder als
    ganze Seite. Die id in der Adresse ist eins der Fotos (das kleine im Kopf der Mahlzeit)."""
    heute = zeit.heute()
    d = zeit.datum_lesen(request.query_params.get("d"), heute)
    zeile = fotos.foto(conn, nutzer["id"], request.path_params["id"])
    if zeile is None:
        return weiter(f"/tag?d={d}", fehler=_WEG)
    alle = fotos.vom_tag(conn, nutzer["id"], date.fromisoformat(zeile["datum"])).get(zeile["mahlzeit"], [zeile])
    pop = bool(request.query_params.get("pop"))
    inhalt = gross(alle, pop)
    if pop:
        return HTMLResponse(inhalt)
    return html_seite(request, "Fotos", f'<section class="abschnitt">{inhalt}<p><a href="/tag?d={d}">‹ Zurück</a></p></section>',
                      nutzer, "tag")


def gross(zeilen, pop: bool = False) -> str:
    erste = zeilen[0]
    name = dict(MAHLZEITEN)[erste["mahlzeit"]]
    d = erste["datum"]
    zu = f'<button type="button" class="zu" data-zu aria-label="Schließen">{sym("x")}</button>' if pop else ""
    titel = f"{len(zeilen)} Fotos" if len(zeilen) > 1 else "Foto"
    bilder = "".join(
        f"""<figure class="foto-eins"><img class="foto-gross" src="/foto/{z['id']}" alt="Foto {nr} {e(name)}">
<form method="post" action="/foto/loeschen"><input type="hidden" name="id" value="{z['id']}">
<input type="hidden" name="d" value="{e(d)}"><button type="submit" class="foto-weg" data-sicher="Dieses Foto löschen?">Löschen</button></form>
</figure>"""
        for nr, z in enumerate(zeilen, 1)
    )
    mehr = (f'<button type="button" class="foto-mehr" data-foto="{e(erste["mahlzeit"])}" data-d="{e(d)}">'
            f'{sym("kamera")} Weiteres Foto</button>') if len(zeilen) < fotos.MAX_JE_MAHLZEIT else ""
    return f"""<div class="blatt-kopf"><h2>{e(name)} · {titel}</h2>{zu}</div>
{bilder}
{mehr}
<p class="klein">Nur du siehst deine Fotos.</p>"""
