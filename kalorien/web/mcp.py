"""Konnektor für Claude (MCP, „Streamable HTTP“ ohne Stream): `POST /mcp/<token>` mit JSON-RPC.

Claude (claude.ai, Claude-App am Handy, Claude Desktop) ruft das vom eigenen Abo aus auf. Der Link gehört zu genau
einem Konto (`fach/claude_zugang.py`), alle Werkzeuge sehen und ändern nur dessen Tagebuch. Wofür: Claude schaut
sich das Foto einer Mahlzeit an, schätzt die Mengen, nimmt möglichst echte Werte aus dem Bestand und trägt ein.

Bewusst klein gehalten und ohne Zusatz-Bibliothek: nur `initialize`, `ping`, `tools/list`, `tools/call`;
Antworten immer als einfaches JSON (das erlaubt das Protokoll), keine Sitzungen, kein Server-Stream.
"""
from __future__ import annotations

import base64
import json
from datetime import date

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response

from kalorien.fach import claude_zugang, foto_link, fotos, tagebuch
from kalorien.fach.tagebuch import MAHLZEITEN
from kalorien.kern import config, db, zeit
from kalorien.kern.pruefen import Fehler
from kalorien.web import mcp_training
from kalorien.web.geruest import VERSION, der_reihe_nach

PROTOKOLL = "2025-06-18"  # neueste Fassung, die wir kennen; fragt Claude nach einer anderen, nehmen wir die
MAX_ANFRAGE = 1_000_000
_MAHLZEIT = {"type": "string", "enum": [k for k, _ in MAHLZEITEN],
             "description": "fruehstueck = Frühstück, mittag = Mittagessen, abend = Abendessen, snack = Snacks"}
_DATUM = {"type": "string", "description": "Tag als JJJJ-MM-TT. Weglassen = heute (deutsche Zeit)."}
_LESEN = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}

WERKZEUGE = [
    {
        "name": "tag_ansehen",
        "title": "Tag ansehen",
        "description": "Zeigt einen Tag aus dem Kalorien-Tagebuch: Tagesziel, Summe, je Mahlzeit die Einträge "
                       "(mit id, Menge, kcal) und ob es ein Foto gibt. Nennt auch das heutige Datum.",
        "inputSchema": {"type": "object", "properties": {"datum": _DATUM}},
        "annotations": _LESEN,
    },
    {
        "name": "foto_ansehen",
        "title": "Foto einer Mahlzeit ansehen",
        "description": "Holt die Fotos einer Mahlzeit, die der Nutzer in der App aufgenommen hat (eine Mahlzeit "
                       "kann mehrere haben, z. B. je Gericht eins). Ohne mahlzeit alle Fotos des Tages. Danach: erkennen, was darauf ist, Mengen in Gramm schätzen.",
        "inputSchema": {"type": "object", "properties": {"datum": _DATUM, "mahlzeit": _MAHLZEIT}},
        "annotations": _LESEN,
    },
    {
        "name": "foto_hochladen",
        "title": "Foto aus dem Chat in die App laden",
        "description": "Damit lädst du ein Foto, das der Nutzer hier im Chat geschickt hat, selbst in die App (zu Tag "
                       "und Mahlzeit). Liefert eine Upload-Adresse (30 Minuten gültig) und ein fertiges Python-Skript "
                       "für deine Code-Umgebung: es nimmt das Foto aus /mnt/user-data/uploads, macht ein JPEG daraus "
                       "und schickt es hoch. Danach mit foto_ansehen prüfen.",
        "inputSchema": {"type": "object", "properties": {"datum": _DATUM, "mahlzeit": _MAHLZEIT}, "required": ["mahlzeit"]},
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
    },
    {
        "name": "lebensmittel_suchen",
        "title": "Lebensmittel suchen",
        "description": "Sucht im gemeinsamen Lebensmittel-Bestand (deutsche Namen, BLS und Marken). Liefert id, "
                       "kcal und Makros je 100 g. Am besten ein, zwei Wörter auf Deutsch, z. B. „Reis gekocht“.",
        "inputSchema": {"type": "object", "properties": {"suche": {"type": "string"}}, "required": ["suche"]},
        "annotations": _LESEN,
    },
    {
        "name": "eintragen",
        "title": "Lebensmittel aus dem Bestand eintragen",
        "description": "Trägt ein Lebensmittel aus dem Bestand (id von lebensmittel_suchen) ein: entweder menge_g "
                       "oder portionen (Anzahl, nur wenn lebensmittel_suchen eine Portion nennt, z. B. 1 Döner = "
                       "1 Stück). Bevorzugt vor schaetzung_eintragen, weil die Werte genauer sind.",
        "inputSchema": {
            "type": "object",
            "properties": {"datum": _DATUM, "mahlzeit": _MAHLZEIT, "lebensmittel_id": {"type": "integer"},
                           "menge_g": {"type": "number", "description": "Menge in Gramm"},
                           "portionen": {"type": "number", "description": "Anzahl Portionen, z. B. 2 oder 0.5"}},
            "required": ["mahlzeit", "lebensmittel_id"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
    },
    {
        "name": "schaetzung_eintragen",
        "title": "Geschätzte Mahlzeit eintragen",
        "description": "Trägt eine geschätzte Speise ein, wenn es nichts Passendes im Bestand gibt (z. B. ein "
                       "ganzes Gericht vom Foto). Alle Werte für die ganze Menge, nicht je 100 g. Der Name bekommt "
                       "„(geschätzt)“ und kommt nicht in den gemeinsamen Bestand.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "datum": _DATUM, "mahlzeit": _MAHLZEIT, "name": {"type": "string", "description": "z. B. „Pizza Salami“"},
                "menge_g": {"type": "number"}, "kcal": {"type": "number"}, "eiweiss_g": {"type": "number"},
                "kohlenhydrate_g": {"type": "number"}, "fett_g": {"type": "number"},
            },
            "required": ["mahlzeit", "name", "menge_g", "kcal"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False},
    },
    {
        "name": "eintrag_loeschen",
        "title": "Eintrag löschen",
        "description": "Löscht einen eigenen Eintrag (id aus tag_ansehen), z. B. eine falsche Schätzung.",
        "inputSchema": {"type": "object", "properties": {"eintrag_id": {"type": "integer"}}, "required": ["eintrag_id"]},
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "eintrag_aendern",
        "title": "Eintrag ändern",
        "description": "Ändert einen eigenen Eintrag (id aus tag_ansehen): mahlzeit, "
                       "menge_g oder portionen (nur wenn das Lebensmittel eine Portion hat). kcal und Makros werden "
                       "im selben Verhältnis umgerechnet. kcal setzt bei Schätzungen die kcal direkt. Nur angeben, "
                       "was sich ändert.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "eintrag_id": {"type": "integer"}, "mahlzeit": _MAHLZEIT,
                "menge_g": {"type": "number"}, "portionen": {"type": "number"}, "kcal": {"type": "number"},
            },
            "required": ["eintrag_id"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
]

ANLEITUNG = (
    "Kalorien-Tagebuch von {name} (private App für Freunde und Familie). Typischer Ablauf: Der Nutzer hat ein Foto "
    "einer Mahlzeit gemacht und möchte eine grobe Schätzung. 1) foto_ansehen. 2) Bestandteile erkennen und Mengen in "
    "Gramm schätzen (Teller, Besteck, Verpackung als Größenvergleich). 3) Für jeden Bestandteil lebensmittel_suchen "
    "und mit eintragen die echten Werte nehmen; nur wenn nichts passt, schaetzung_eintragen. 4) Vor dem Eintragen dem "
    "Nutzer die Schätzung kurz zeigen (Bestandteile, Gramm, kcal) und fragen, ob es so passt. Sag ehrlich, dass Fotos "
    "nur eine grobe Schätzung erlauben (versteckte Öle, Soßen, Portionsgröße). Schickt der Nutzer das Foto hier im "
    "Chat: schätzen geht direkt; soll es auch in die App, lade es mit foto_hochladen selbst hoch (Skript in deiner "
    "Code-Umgebung ausführen), ohne den Nutzer etwas tun zu lassen. Antworte auf Deutsch, kurz."
) + mcp_training.ANLEITUNG.replace("{", "{{").replace("}", "}}")


# ---------- Werkzeuge ----------

def _datum(args: dict) -> date:
    roh = str(args.get("datum") or "").strip()
    if not roh:
        return zeit.heute()
    try:
        return date.fromisoformat(roh)
    except ValueError:
        raise Fehler(f"„{roh}“ ist kein Datum. Bitte als JJJJ-MM-TT.") from None


def _zahl(wert: float) -> str:
    return f"{wert:.0f}"


def _tag(conn, nutzer, args) -> list[dict]:
    d, heute = _datum(args), zeit.heute()
    daten = tagebuch.tag(conn, nutzer["id"], d)
    bilder = fotos.vom_tag(conn, nutzer["id"], d)
    s, ziel = daten["summe"], daten["ziel"]
    zeilen = [f"{zeit.datum_text(d, heute)}, {d:%d.%m.%Y} (heute ist {heute:%d.%m.%Y})."]
    zeilen.append(
        f"Summe: {_zahl(s['kcal'])} kcal, Eiweiß {_zahl(s['eiweiss'])} g, Kohlenhydrate {_zahl(s['kohlenhydrate'])} g, "
        f"Fett {_zahl(s['fett'])} g. " + (f"Tagesziel: {_zahl(ziel['kcal'])} kcal." if ziel else "Kein Tagesziel.")
    )
    for schluessel, name in MAHLZEITEN:
        eintraege = daten["mahlzeiten"][schluessel]
        anzahl = len(bilder.get(schluessel, []))
        foto = f" · {anzahl} Fotos vorhanden" if anzahl > 1 else " · Foto vorhanden" if anzahl else ""
        zeilen.append(f"\n{name} ({schluessel}){foto}:")
        zeilen += [f"- [{x['id']}] {x['name']}: {tagebuch.menge_text(x)}, {_zahl(x['kcal'])} kcal" for x in eintraege] or ["- nichts"]
    return [{"type": "text", "text": "\n".join(zeilen)}]


def _foto(conn, nutzer, args) -> list[dict]:
    d = _datum(args)
    mahlzeit = args.get("mahlzeit")
    bilder = fotos.vom_tag(conn, nutzer["id"], d)
    if mahlzeit:
        bilder = {mahlzeit: bilder[mahlzeit]} if mahlzeit in bilder else {}
    namen = dict(MAHLZEITEN)
    if not bilder:
        wo = namen.get(mahlzeit, mahlzeit) if mahlzeit else "diesen Tag"
        return [{"type": "text", "text": f"Kein Foto für {wo} am {d:%d.%m.%Y}. Der Nutzer kann es in der App mit "
                                         "dem Kamera-Knopf bei der Mahlzeit aufnehmen."}]
    inhalt = []
    for schluessel, liste in bilder.items():
        for nr, zeile in enumerate(liste, 1):
            pfad = fotos.datei(zeile)
            if pfad is None:
                continue
            welches = f", Foto {nr} von {len(liste)}" if len(liste) > 1 else ""
            inhalt.append({"type": "text", "text": f"{namen[schluessel]} ({schluessel}) am {d:%d.%m.%Y}{welches}:"})
            inhalt.append({"type": "image", "mimeType": "image/jpeg",
                           "data": base64.b64encode(pfad.read_bytes()).decode()})
    return inhalt or [{"type": "text", "text": "Die Foto-Datei fehlt."}]


# Läuft in Claudes eigener Code-Umgebung (claude.ai „Code-Ausführung“): Foto aus dem Chat nehmen, als JPEG
# (längste Seite 1280 px, wie foto.js) an die Upload-Adresse schicken. Claude kann Bilder nicht direkt an einen
# Konnektor geben, aber aus seiner Code-Umgebung ins Netz, wenn der Nutzer dort Netzzugriff erlaubt hat.
_SKRIPT = r"""import glob, io, os, sys, urllib.request, uuid
from PIL import Image, ImageOps
ADRESSE = "{adresse}"
dateien = [p for p in glob.glob("/mnt/user-data/uploads/*") if os.path.isfile(p)]
pfad = sys.argv[1] if len(sys.argv) > 1 else max(dateien, key=os.path.getmtime)
bild = ImageOps.exif_transpose(Image.open(pfad)).convert("RGB")
bild.thumbnail((1280, 1280))
puffer = io.BytesIO()
bild.save(puffer, "JPEG", quality=82)
grenze = uuid.uuid4().hex
kopf = f'--{{grenze}}\r\nContent-Disposition: form-data; name="bild"; filename="foto.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'
inhalt = kopf.encode() + puffer.getvalue() + f"\r\n--{{grenze}}--\r\n".encode()
anfrage = urllib.request.Request(ADRESSE, inhalt, {{"Content-Type": f"multipart/form-data; boundary={{grenze}}", "x-blatt": "1"}})
print(urllib.request.urlopen(anfrage, timeout=60).read().decode())"""


def _foto_hochladen(conn, nutzer, args) -> list[dict]:
    d, mahlzeit = _datum(args), str(args.get("mahlzeit") or "")
    adresse = f"{config.public_url()}/foto/link/{foto_link.erstellen(conn, nutzer['id'], d, mahlzeit)}"
    name = dict(MAHLZEITEN)[mahlzeit]
    return [{"type": "text", "text": (
        f"Upload für {name} am {d:%d.%m.%Y} (gilt 30 Minuten). Führe dieses Python-Skript in deiner Code-Umgebung "
        "aus (ohne Argument nimmt es die neueste Datei in /mnt/user-data/uploads, sonst den Pfad als Argument). "
        "Antwort mit \"weiter\" = gespeichert, danach mit foto_ansehen prüfen.\n\n"
        + _SKRIPT.format(adresse=adresse)
        + "\n\nKlappt das nicht (keine Code-Umgebung, kein Netz, Datei fehlt): dem Nutzer sagen, dass in claude.ai "
        "unter Einstellungen die Code-Ausführung mit Netzzugriff auf " + config.public_url().split("//")[-1]
        + " an sein muss. Bis dahin kann er das Foto selbst hier hochladen: " + adresse
    )}]


def _suchen(conn, nutzer, args) -> list[dict]:
    treffer = tagebuch.lebensmittel_suchen(conn, nutzer["id"], str(args.get("suche") or ""), limit=12)
    if not treffer:
        return [{"type": "text", "text": "Nichts gefunden. Anders suchen (einfacher, deutsch) oder schaetzung_eintragen."}]
    return [{"type": "text", "text": "Je 100 g:\n" + "\n".join(
        f"- [{x['id']}] {tagebuch.anzeigename(x)}: {x['kcal_100']:g} kcal, Eiweiß {x['eiweiss_100']:g} g, "
        f"Kohlenhydrate {x['kohlenhydrate_100']:g} g, Fett {x['fett_100']:g} g"
        + (f", Portion: 1 {x['portion_name'] or 'Portion'} = {x['portion_g']:g} g" if x["portion_g"] else "")
        for x in treffer
    )}]


def _eintragen(conn, nutzer, args) -> list[dict]:
    d = _datum(args)
    try:
        lm_id = int(args.get("lebensmittel_id"))
    except (TypeError, ValueError):
        raise Fehler("lebensmittel_id fehlt (aus lebensmittel_suchen).") from None
    eintrag_id = tagebuch.eintragen(conn, nutzer["id"], d, str(args.get("mahlzeit") or ""), lm_id,
                                    menge_g=args.get("menge_g"), portionen=args.get("portionen"))
    x = conn.execute("SELECT * FROM eintraege WHERE id = ?", (eintrag_id,)).fetchone()
    return [{"type": "text", "text": f"Eingetragen [{x['id']}]: {x['name']}, {tagebuch.menge_text(x)}, {_zahl(x['kcal'])} kcal."}]


def _schaetzung(conn, nutzer, args) -> list[dict]:
    d = _datum(args)
    eintrag_id = tagebuch.schaetzung_eintragen(
        conn, nutzer["id"], d, str(args.get("mahlzeit") or ""), args.get("name"), args.get("menge_g"), args.get("kcal"),
        args.get("eiweiss_g"), args.get("kohlenhydrate_g"), args.get("fett_g"),
    )
    x = conn.execute("SELECT * FROM eintraege WHERE id = ?", (eintrag_id,)).fetchone()
    return [{"type": "text", "text": f"Eingetragen [{x['id']}]: {x['name']}, {tagebuch.menge_text(x)}, {_zahl(x['kcal'])} kcal."}]


def _loeschen(conn, nutzer, args) -> list[dict]:
    try:
        eintrag_id = int(args.get("eintrag_id"))
    except (TypeError, ValueError):
        raise Fehler("eintrag_id fehlt (aus tag_ansehen).") from None
    if not tagebuch.eintrag_loeschen(conn, nutzer["id"], eintrag_id):
        raise Fehler("Diesen Eintrag gibt es nicht (mehr).")
    return [{"type": "text", "text": f"Eintrag {eintrag_id} gelöscht."}]


def _aendern(conn, nutzer, args) -> list[dict]:
    if args.get("eintrag_id") is None:
        raise Fehler("eintrag_id fehlt (aus tag_ansehen).")
    x = tagebuch.eintrag_aendern(conn, nutzer["id"], args.get("eintrag_id"), mahlzeit=args.get("mahlzeit"),
                                 menge_g=args.get("menge_g"), portionen=args.get("portionen"), kcal=args.get("kcal"))
    mahlzeit = dict(tagebuch.MAHLZEITEN)[x["mahlzeit"]]
    return [{"type": "text", "text": f"Geändert: [{x['id']}] {x['name']}, {tagebuch.menge_text(x)}, "
                                     f"{round(x['kcal'])} kcal ({mahlzeit})."}]


_AUSFUEHREN = {
    "tag_ansehen": _tag, "foto_ansehen": _foto, "foto_hochladen": _foto_hochladen, "lebensmittel_suchen": _suchen,
    "eintragen": _eintragen, "schaetzung_eintragen": _schaetzung, "eintrag_loeschen": _loeschen,
    "eintrag_aendern": _aendern, **mcp_training.AUSFUEHREN,
}
WERKZEUGE += mcp_training.WERKZEUGE


# ---------- Protokoll ----------

def _ergebnis(nr, ergebnis: dict) -> dict:
    return {"jsonrpc": "2.0", "id": nr, "result": ergebnis}


def _fehler(nr, code: int, text: str) -> dict:
    return {"jsonrpc": "2.0", "id": nr, "error": {"code": code, "message": text}}


def _antworten(conn, nutzer, nachricht) -> dict | None:
    """Eine JSON-RPC-Nachricht. None bei Benachrichtigungen (ohne id), die bekommen keine Antwort."""
    if not isinstance(nachricht, dict) or nachricht.get("jsonrpc") != "2.0" or not isinstance(nachricht.get("method"), str):
        return _fehler(None, -32600, "Ungültige Anfrage")
    if "id" not in nachricht:
        return None
    nr, methode, params = nachricht["id"], nachricht["method"], nachricht.get("params") or {}
    if methode == "initialize":
        gewuenscht = params.get("protocolVersion")
        return _ergebnis(nr, {
            "protocolVersion": gewuenscht if isinstance(gewuenscht, str) and gewuenscht[:2] == "20" else PROTOKOLL,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "kalorien", "title": "Kalorien", "version": VERSION},
            "instructions": ANLEITUNG.format(name=nutzer["name"]),
        })
    if methode == "ping":
        return _ergebnis(nr, {})
    if methode == "tools/list":
        return _ergebnis(nr, {"tools": WERKZEUGE})
    if methode == "tools/call":
        werkzeug = _AUSFUEHREN.get(params.get("name"))
        if werkzeug is None:
            return _fehler(nr, -32602, f"Unbekanntes Werkzeug: {params.get('name')}")
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            return _fehler(nr, -32602, "arguments muss ein Objekt sein")
        try:
            inhalt = werkzeug(conn, nutzer, args)
            conn.commit()
            return _ergebnis(nr, {"content": inhalt, "isError": False})
        except Fehler as f:
            conn.rollback()
            return _ergebnis(nr, {"content": [{"type": "text", "text": str(f)}], "isError": True})
    return _fehler(nr, -32601, f"Unbekannte Methode: {methode}")


def _bearbeiten(token: str, nachricht) -> tuple[int, object]:
    with db.offen() as conn:
        nutzer = claude_zugang.nutzer(conn, token)
        if nutzer is None:
            return 404, None
        conn.commit()  # „zuletzt benutzt“ auch dann merken, wenn ein Werkzeug gleich scheitert
        if isinstance(nachricht, list):
            antworten = [a for a in (_antworten(conn, nutzer, n) for n in nachricht) if a is not None]
            return (200, antworten) if antworten else (202, None)
        antwort = _antworten(conn, nutzer, nachricht)
        return (200, antwort) if antwort is not None else (202, None)


async def endpunkt(request: Request) -> Response:
    if request.method != "POST":
        # kein Server-Stream (GET) und keine Sitzungen (DELETE): beides darf ein Server ablehnen
        return Response(status_code=405, headers={"Allow": "POST"})
    if int(request.headers.get("content-length") or 0) > MAX_ANFRAGE:
        return JSONResponse(_fehler(None, -32600, "Anfrage zu groß"), 413)
    try:
        nachricht = json.loads(await request.body())
    except ValueError:
        return JSONResponse(_fehler(None, -32700, "Kein gültiges JSON"), 400)
    status, antwort = await run_in_threadpool(der_reihe_nach, _bearbeiten, request.path_params["token"], nachricht)
    if status == 404:
        return PlainTextResponse("Dieser Konnektor-Link gilt nicht (mehr). Neuen Link in der App unter „Mehr“ holen.", 404)
    if antwort is None:
        return Response(status_code=202)
    return JSONResponse(antwort, headers={"Cache-Control": "no-store"})
