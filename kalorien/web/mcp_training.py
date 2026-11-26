"""Werkzeuge des Claude-Konnektors fürs Training (`mcp.py` hängt sie an seine Liste an). Wie dort: nur das Konto des
Links, Antworten als kurzer deutscher Text."""
from __future__ import annotations

from datetime import date, timedelta

from kalorien.fach import fortschritt, training, trainingsplan, verbrauch
from kalorien.kern import zeit
from kalorien.kern.pruefen import Fehler

_DATUM = {"type": "string", "description": "Tag als JJJJ-MM-TT. Weglassen = heute (deutsche Zeit)."}
_LESEN = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}
_SCHREIBEN = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False}

WERKZEUGE = [
    {
        "name": "training_ansehen",
        "title": "Training eines Tages ansehen",
        "description": "Zeigt das Training eines Tages: Übungen in ihrer Reihenfolge (mit uebung_id), je Satz die id, "
                       "Gewicht × Wiederholungen (oder Dauer/Strecke bei Cardio), Art und RIR, geplante Sätze, Dauer, "
                       "geschätzte kcal und die Sätze je Muskel in dieser Woche.",
        "inputSchema": {"type": "object", "properties": {"datum": _DATUM}},
        "annotations": _LESEN,
    },
    {
        "name": "uebungen_suchen",
        "title": "Übungen suchen",
        "description": "Sucht im gemeinsamen Übungs-Bestand (deutsche Namen, z. B. „Bankdrücken“, „Klimmzug“, „Laufband“). "
                       "Liefert uebung_id, Muskeln, Gerät und ob es Cardio oder eine Körpergewicht-Übung ist.",
        "inputSchema": {"type": "object", "properties": {"suche": {"type": "string"}}, "required": ["suche"]},
        "annotations": _LESEN,
    },
    {
        "name": "uebung_verlauf",
        "title": "Verlauf einer Übung",
        "description": "Bestleistung, die letzten fünf Male und der Vorschlag fürs nächste Mal für eine Übung.",
        "inputSchema": {"type": "object", "properties": {"uebung_id": {"type": "integer"}}, "required": ["uebung_id"]},
        "annotations": _LESEN,
    },
    {
        "name": "saetze_eintragen",
        "title": "Sätze eintragen",
        "description": "Trägt einen oder mehrere gleiche Sätze ein. Kraft: wiederholungen (Pflicht), gewicht_kg (leer = "
                       "nur Körpergewicht), anzahl (wie viele gleiche Sätze), art (normal, aufwaermen, drop, versagen), "
                       "rir (Wiederholungen in Reserve). Cardio: dauer_min (Pflicht) und strecke_km, "
                       "zu Fuß (Gehen, Laufen, Laufband) auch steigung_pct (Steigung in %, leer = 0).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "datum": _DATUM, "uebung_id": {"type": "integer"}, "gewicht_kg": {"type": "number"},
                "wiederholungen": {"type": "integer"}, "anzahl": {"type": "integer"},
                "art": {"type": "string", "enum": list(training.ARTEN)}, "rir": {"type": "integer"},
                "dauer_min": {"type": "number"}, "strecke_km": {"type": "number"},
                "steigung_pct": {"type": "number"},
            },
            "required": ["uebung_id"],
        },
        "annotations": _SCHREIBEN,
    },
    {
        "name": "satz_loeschen",
        "title": "Satz löschen",
        "description": "Löscht einen eigenen Satz (id aus training_ansehen).",
        "inputSchema": {"type": "object", "properties": {"satz_id": {"type": "integer"}}, "required": ["satz_id"]},
        "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "gewicht_eintragen",
        "title": "Körpergewicht eintragen",
        "description": "Trägt das Körpergewicht in kg für einen Tag ein (weglassen = heute). Ein Wert je Tag, ein neuer "
                       "ersetzt den alten. Zählt auch für die kcal-Schätzung beim Training.",
        "inputSchema": {"type": "object", "properties": {"kg": {"type": "number"}, "datum": _DATUM}, "required": ["kg"]},
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "gewicht_verlauf",
        "title": "Gewichtsverlauf ansehen",
        "description": "Zeigt die eingetragenen Körpergewichte der letzten Wochen und den Trend aus Wochenschnitten.",
        "inputSchema": {"type": "object", "properties": {}},
        "annotations": _LESEN,
    },
]

ANLEITUNG = (" Training: training_ansehen zeigt einen Tag, uebungen_suchen findet die uebung_id, saetze_eintragen trägt "
             "ein (vorher kurz bestätigen lassen), uebung_verlauf zeigt Bestleistung und Vorschlag fürs nächste Mal. "
             "Gewicht: gewicht_eintragen (kg, Tag), gewicht_verlauf zeigt Verlauf und Trend.")


def _datum(args: dict) -> date:
    roh = str(args.get("datum") or "").strip()
    if not roh:
        return zeit.heute()
    try:
        return date.fromisoformat(roh)
    except ValueError:
        raise Fehler(f"„{roh}“ ist kein Datum. Bitte als JJJJ-MM-TT.") from None


def _uebung(conn, args):
    try:
        u = training.uebung(conn, int(args.get("uebung_id")))
    except (TypeError, ValueError):
        u = None
    if u is None:
        raise Fehler("uebung_id fehlt oder gibt es nicht (aus uebungen_suchen).")
    return u


def _text(zeilen: list[str]) -> list[dict]:
    return [{"type": "text", "text": "\n".join(zeilen)}]


def _ansehen(conn, nutzer, args) -> list[dict]:
    d, heute, nid = _datum(args), zeit.heute(), nutzer["id"]
    uebungen = training.tag(conn, nid, d)
    zeilen = [f"Training {zeit.datum_text(d, heute)}, {d:%d.%m.%Y} (heute ist {heute:%d.%m.%Y})."]
    if not uebungen:
        zeilen.append("Noch kein Training an diesem Tag.")
    for u in uebungen:
        geplant = f", geplant {u['ziel_saetze']} Sätze" if u["ziel_saetze"] else ""
        zeilen.append(f"\n{u['name']} (uebung_id {u['uebung_id']}){' · Supersatz mit der davor' if u['supersatz'] else ''}{geplant}:")
        zeilen += [f"- [{s['id']}] {training.satz_lang(s, u['koerpergewicht'])}" for s in u["saetze"]] or ["- noch kein Satz"]
    t = trainingsplan.einheit(conn, nid, d)
    if t and t["notiz"]:
        zeilen.append(f"\nNotiz: {t['notiz']}")
    kcal = verbrauch.kcal_schaetzung(conn, nid, d)
    if kcal:
        zeilen.append(f"Grob verbrannt: {kcal:.0f} kcal (wird vom Gegessenen abgezogen, das Tagesziel bleibt fest).")
    elif kcal is None:
        zeilen.append("Für die kcal-Schätzung fehlt das Körpergewicht.")
    _, muskeln = fortschritt.woche_muskeln(conn, nid, d)
    zeilen.append("Sätze je Muskel diese Woche: " + ", ".join(f"{name} {n:g}" for name, n in muskeln))
    return _text(zeilen)


def _suchen(conn, nutzer, args) -> list[dict]:
    treffer = training.uebungen_suchen(conn, nutzer["id"], str(args.get("suche") or ""), limit=12)
    if not treffer:
        return _text(["Nichts gefunden. Anders suchen (deutsch, ein Wort), z. B. „Bank“ statt „Bankdrücken Langhantel“."])
    art = lambda u: " · Cardio" if u["cardio"] else (" · Körpergewicht" if u["koerpergewicht"] else "")  # noqa: E731
    return _text([f"- [{u['id']}] {u['name']}: {training.uebung_info(u) or '–'}{art(u)}" for u in treffer])


def _verlauf(conn, nutzer, args) -> list[dict]:
    u, heute = _uebung(conn, args), zeit.heute()
    koerper = bool(u["koerpergewicht"])
    zeilen = [f"{u['name']}:"]
    beste = fortschritt.bester_satz(conn, nutzer["id"], u)
    zeilen.append(f"Bestleistung: {training.satz_text(beste, koerper)}" if beste else "Noch nie gemacht.")
    for d, saetze in fortschritt.letzte_male(conn, nutzer["id"], u["id"], heute + timedelta(days=1)):
        zeilen.append(f"- {d:%d.%m.%Y}: " + " · ".join(training.satz_lang(s, koerper) for s in saetze))
    if (v := fortschritt.naechstes_mal(conn, nutzer["id"], u, heute)) is not None:
        kg, wdh, grund = v
        zeilen.append(f"Vorschlag fürs nächste Mal: {training.kg_text(kg) + ' kg ' if kg else ''}× {wdh} ({grund})")
    return _text(zeilen)


def _eintragen(conn, nutzer, args) -> list[dict]:
    d, u = _datum(args), _uebung(conn, args)
    vorher = fortschritt.kennzahlen(conn, nutzer["id"], u)
    satz_id = training.satz_speichern(
        conn, nutzer["id"], d, u["id"], args.get("gewicht_kg"), args.get("wiederholungen"),
        art=str(args.get("art") or "normal"), rir=args.get("rir"), dauer_min=args.get("dauer_min"),
        strecke_km=args.get("strecke_km"), anzahl=args.get("anzahl") or 1,
        steigung_pct=args.get("steigung_pct"))
    s = training.satz(conn, nutzer["id"], satz_id)
    anzahl = int(args.get("anzahl") or 1)
    rekord = fortschritt.rekord_text(u, s, vorher)
    return _text([f"Eingetragen: {anzahl} × {u['name']} {training.satz_lang(s, bool(u['koerpergewicht']))}"
                  + (f" – {rekord}" if rekord else "")])


def _loeschen(conn, nutzer, args) -> list[dict]:
    try:
        satz_id = int(args.get("satz_id"))
    except (TypeError, ValueError):
        raise Fehler("satz_id fehlt (aus training_ansehen).") from None
    if not training.satz_loeschen(conn, nutzer["id"], satz_id):
        raise Fehler("Diesen Satz gibt es nicht (mehr).")
    return _text([f"Satz {satz_id} gelöscht."])


def _gewicht_eintragen(conn, nutzer, args) -> list[dict]:
    d = _datum(args)
    if d > zeit.heute():
        raise Fehler("Gewicht nur für heute oder frühere Tage.")
    verbrauch.koerpergewicht_setzen(conn, nutzer["id"], args.get("kg"), d)
    kg = verbrauch.koerpergewicht_am(conn, nutzer["id"], d)
    return _text([f"Eingetragen: {training.kg_text(kg)} kg am {d:%d.%m.%Y}."])


def _gewicht_verlauf(conn, nutzer, args) -> list[dict]:
    punkte = verbrauch.koerpergewicht_verlauf(conn, nutzer["id"], zeit.heute())
    if not punkte:
        return _text(["Noch kein Gewicht eingetragen (letzte 90 Tage)."])
    zeilen = [f"- {d:%d.%m.%Y}: {training.kg_text(kg)} kg" for d, kg in punkte[-30:]]
    if (t := verbrauch.gewicht_trend(punkte)) is not None:
        zeilen.append(f"Trend: Wochenschnitt {training.kg_text(t['schnitt'])} kg, "
                      f"{'+' if t['diff'] >= 0 else '−'}{training.kg_text(abs(t['diff']))} kg seit {t['seit']:%d.%m.%Y}.")
    else:
        zeilen.append("Trend gibt es ab einer Woche mit Einträgen.")
    return _text(zeilen)


AUSFUEHREN = {
    "training_ansehen": _ansehen, "uebungen_suchen": _suchen, "uebung_verlauf": _verlauf,
    "saetze_eintragen": _eintragen, "satz_loeschen": _loeschen,
    "gewicht_eintragen": _gewicht_eintragen, "gewicht_verlauf": _gewicht_verlauf,
}
