"""HTML des Pop-ups einer Übung: Sätze des Tages (antippen = ändern) samt geplanten, Formular für den nächsten Satz
(Gewicht, Wdh., Anzahl, Reserve, Art, Seite; Cardio: Dauer und Strecke), Vorschlag und Aufwärmsätze, Reihenfolge,
Tauschen, Supersatz, Fortschritt (Diagramm, Bestleistung, letzte Male), Notiz und Pause.

Nach dem Speichern bleibt es offen (`training.js` tauscht nur den Inhalt). Ohne JS ist es eine eigene Seite.
"""
from __future__ import annotations

from datetime import date

from kalorien.fach import verbrauch
from kalorien.fach.fortschritt import e1rm
from kalorien.fach.training import SEITEN, arbeitssaetze, kg_text, satz_text, satz_zusatz, uebung_info
from kalorien.kern import zeit
from kalorien.web.bausteine import e, kurve, sym
from kalorien.web.training_html import zu


def _versteckt(**felder) -> str:
    return "".join(f'<input type="hidden" name="{k}" value="{e(v)}">' for k, v in felder.items())


def _knopf_form(ziel: str, beschriftung: str, felder: dict, extra: str = "", klasse: str = "") -> str:
    klasse = f' class="{klasse}"' if klasse else ""
    return (f'<form method="post" action="{ziel}" data-training>{_versteckt(**felder)}'
            f'<button type="submit"{klasse}{extra}>{beschriftung}</button></form>')


def _zaehler(titel: str, name: str, wert: str, schritt: str, einheit_text: str, modus: str = "decimal",
             platzhalter: str = "", pflicht: bool = False) -> str:
    gesprochen = schritt.replace(".", ",")
    return (f'<label>{titel}<span class="zaehler"><button type="button" data-schritt="-{schritt}" '
            f'aria-label="{gesprochen} {einheit_text} weniger">−</button>'
            f'<input name="{name}" inputmode="{modus}" value="{e(wert)}" placeholder="{platzhalter}"{" required" if pflicht else ""}>'
            f'<button type="button" data-schritt="{schritt}" aria-label="{gesprochen} {einheit_text} mehr">+</button></span></label>')


def _wahl(name: str, optionen: dict, gewaehlt: str, klasse: str, titel: str) -> str:
    return (f'<div class="wahl {klasse}" role="radiogroup" aria-label="{titel}">' + "".join(
        f'<label><input type="radio" name="{name}" value="{k}"{" checked" if k == gewaehlt else ""}><span>{e(t)}</span></label>'
        for k, t in optionen.items()) + "</div>")


PFEIL = {1: ("auf", "▲", "mehr als letztes Mal"), 0: ("gleich", "=", "wie letztes Mal"),
         -1: ("ab", "▼", "weniger als letztes Mal")}


def _vorher(frueher, r: int | None, koerper: bool) -> str:
    """Rechte Spalte einer Satz-Zeile: der Satz an derselben Stelle vom letzten Mal, davor ▲ = ▼."""
    if frueher is None:
        return '<span class="vorher"></span>'
    pfeil = ""
    if r is not None:
        klasse, zeichen, gesprochen = PFEIL[r]
        pfeil = f'<em class="{klasse}" aria-label="{gesprochen}">{zeichen}</em>'
    return f'<span class="vorher">{pfeil}{e(satz_text(frueher, koerper))}</span>'


def _satz_zeile(i: int, s, koerper: bool, d: date, vergleich=(None, 0), mit_vorher: bool = False,
                rekord: bool = False) -> str:
    zusatz = satz_zusatz(s)
    daten = (f'data-satz="{s["id"]}" data-kg="{kg_text(s["gewicht_kg"]) if s["gewicht_kg"] is not None else ""}" '
             f'data-wdh="{s["wiederholungen"] or ""}" data-rir="{"" if s["rir"] is None else s["rir"]}" '
             f'data-art="{s["art"]}" data-seite="{s["seite"]}" '
             f'data-min="{kg_text(round(s["dauer_s"] / 60, 2)) if s["dauer_s"] else ""}" '
             f'data-km="{kg_text(round(s["strecke_m"] / 1000, 2)) if s["strecke_m"] else ""}" '
             f'data-steigung="{kg_text(s["steigung_pct"]) if s["steigung_pct"] else ""}"')
    return f"""<li {daten}{' class="art-' + s['art'] + '"' if s['art'] != 'normal' else ''}>
<span class="nr">{i}</span><b>{sym('stern') if rekord else ''}{e(satz_text(s, koerper))}{f' <small>{e(zusatz)}</small>' if zusatz else ''}</b>
{_vorher(vergleich[0], vergleich[1], koerper) if mit_vorher else ''}
<form method="post" action="/training/satz/loeschen" data-training>{_versteckt(id=s['id'], d=d)}
<button class="weg" data-sicher="Löschen?" aria-label="Satz löschen">{sym('x')}</button></form></li>"""


def _formular(u, d: date, daten: dict, fehler: str) -> str:
    """Formular für den nächsten Satz. Kraft: Gewicht, Wdh., wie viele Sätze, Reserve, Art, Seite. Cardio: Dauer, km,
    zu Fuß (Gehen, Laufen, Laufband) auch die Steigung."""
    kopf = _versteckt(uebung_id=u["id"], d=d, satz_id="")
    if u["cardio"]:
        minuten, km = daten["cardio_vorschlag"]
        felder = f"""<div class="zaehler-reihe">
{_zaehler("Dauer min", "dauer_min", kg_text(round(minuten, 2)), "5", "Minuten", pflicht=True)}
{_zaehler("Strecke km", "strecke_km", kg_text(round(km, 2)) if km else "", "0.5", "km", platzhalter="–")}
</div>"""
        if verbrauch.zu_fuss(u["name"]):
            steigung = daten.get("steigung_vorschlag")
            felder += f"""<div class="zaehler-reihe">
{_zaehler("Steigung %", "steigung_pct", kg_text(steigung) if steigung else "", "0.5", "Prozent", platzhalter="0")}
</div>"""
    else:
        koerper = bool(u["koerpergewicht"])
        kg, wdh, _ = daten["vorschlag"]
        titel_kg = "Zusatz kg (freiwillig)" if koerper else "Gewicht kg"
        stange = ' data-stange="20"' if daten["langhantel"] else ""
        # einseitig: nach links kommt rechts (und umgekehrt), das Feld bleibt dann offen
        letzte = daten["saetze"][-1]["seite"] if daten["saetze"] else ""
        seite = {"links": "rechts", "rechts": "links"}.get(letzte, "")
        felder = f"""<div class="zaehler-reihe">
{_zaehler(titel_kg, "gewicht", kg_text(kg) if kg is not None else "", "2.5", "kg", platzhalter="–" if koerper else "0")}
{_zaehler("Wiederholungen", "wiederholungen", str(wdh), "1", "Wdh.", "numeric", pflicht=True)}
</div>
<p class="klein scheiben" data-scheiben{stange} hidden></p>
<div class="zaehler-reihe">
{_zaehler("Wie viele Sätze", "anzahl", "1", "1", "Satz", "numeric")}
{_zaehler("Reserve (RIR)", "rir", "", "1", "Wdh. Reserve", "numeric", platzhalter="–")}
</div>
{_wahl("art", {"normal": "Normal", "aufwaermen": "Aufwärmen", "drop": "Drop", "versagen": "Versagen"}, "normal", "vier art", "Art des Satzes")}
<details class="satz-mehr"{" open" if seite else ""}><summary>Links und rechts getrennt</summary>
{_wahl("seite", SEITEN, seite, "drei", "Seite")}</details>"""
    return f"""<form method="post" action="/training/satz" class="satz-form{' cardio' if u['cardio'] else ''}" data-training>
{kopf}
{felder}
<p class="fehler" role="alert"{'' if fehler else ' hidden'}>{e(fehler)}</p>
<button class="haupt" type="submit" data-speichern>Satz speichern</button>
<button type="button" class="neu-satz" data-satz-neu hidden>Doch neuen Satz</button>
</form>"""


def _plan(u, d: date, daten: dict) -> str:
    """Geplante Sätze mit − / +, und ob es ein Supersatz mit der Übung davor ist."""
    zeile = daten["zeile"]
    if zeile is None:
        return ""
    ziel = zeile["ziel_saetze"] or len(daten["saetze"]) or 1
    felder = {"uebung_id": u["id"], "d": d}
    minus = _knopf_form("/training/plan/ziel", "−", {**felder, "saetze": max(1, ziel - 1)}, ' aria-label="ein Satz weniger"')
    plus = _knopf_form("/training/plan/ziel", "+", {**felder, "saetze": min(20, ziel + 1)}, ' aria-label="ein Satz mehr"')
    supersatz = f' · Supersatz mit {e(daten["vorige"])}' if zeile["supersatz"] and daten["vorige"] else ""
    return f'<div class="plan-zeile"><span>Geplant: <b>{ziel}</b> {"Satz" if ziel == 1 else "Sätze"}{supersatz}</span>{minus}{plus}</div>'


def _liste(u, d: date, heute: date, daten: dict) -> str:
    """Sätze des Tages, dahinter die noch geplanten. Gab es ein letztes Mal, steht rechts der Satz von damals an
    derselben Stelle (wie bei Strong/Hevy „Vorher“), mit ▲ = ▼; die Bestleistung bekommt einen Stern."""
    koerper = bool(u["koerpergewicht"])
    mit_vorher = daten["letztes_mal"] is not None
    beste = daten["beste"]["id"] if daten["beste"] is not None and mit_vorher else None
    zeilen = "".join(_satz_zeile(i, s, koerper, d, v, mit_vorher, s["id"] == beste)
                     for i, (s, v) in enumerate(zip(daten["saetze"], daten["vergleich"]), 1))
    zeile = daten["zeile"]
    offen = max(0, ((zeile["ziel_saetze"] if zeile else 0) or 0) - len(arbeitssaetze(daten["saetze"])))
    wdh = zeile["ziel_wdh"] if zeile else None
    vorher = list(daten["offen_vorher"])
    for i in range(len(daten["saetze"]) + 1, len(daten["saetze"]) + offen + 1):
        rechts = _vorher(vorher.pop(0) if vorher else None, None, koerper) if mit_vorher else ""
        zeilen += (f'<li class="offen"><span class="nr">{i}</span><b>geplant{f" · {wdh} Wdh." if wdh else ""}</b>'
                   f'{rechts}</li>')
    if not zeilen:
        return '<p class="klein">Noch kein Satz an diesem Tag.</p>'
    kopf = ""
    if mit_vorher:
        tag = daten["letztes_mal"][0]
        kopf = f'<p class="satz-kopf"><span>{e(zeit.datum_text(d, heute))}</span><span>{e(zeit.datum_text(tag, heute))}</span></p>'
    return f'{kopf}<ol class="satz-liste{" mit-vorher" if mit_vorher else ""}">{zeilen}</ol>'


def _tipps(u, daten: dict) -> str:
    """Vorschlag aus dem letzten Mal und Aufwärmsätze (zum Antippen), solange heute noch kein Arbeitssatz da ist."""
    if u["cardio"] or any(s["art"] != "aufwaermen" for s in daten["saetze"]):
        return ""
    kg, wdh, grund = daten["vorschlag"]
    teile = ""
    if grund:
        was = f"{kg_text(kg)} kg × {wdh}" if kg else f"× {wdh}"
        teile += f'<p class="klein tipp">Vorschlag: <b>{e(was)}</b>. {e(grund)}</p>'
    if daten["aufwaermen"]:
        knoepfe = "".join(f'<button type="button" data-aufwaermen data-kg="{kg_text(w)}" data-wdh="{n}">{kg_text(w)} × {n}</button>'
                          for w, n in daten["aufwaermen"])
        teile += f'<div class="aufwaermen"><span class="klein">Aufwärmen:</span><div class="chips">{knoepfe}</div></div>'
    return teile


def _aktionen(u, d: date, daten: dict) -> str:
    if daten["zeile"] is None:
        return ""
    felder = {"uebung_id": u["id"], "d": d}
    hoch = _knopf_form("/training/plan/schieben", f'{sym("links")}<span>Früher</span>', {**felder, "richtung": -1})
    runter = _knopf_form("/training/plan/schieben", f'<span>Später</span>{sym("rechts")}', {**felder, "richtung": 1})
    tauschen = f'<button type="button" data-tauschen="{u["id"]}">Tauschen</button>'
    supersatz = ""
    if daten["vorige"]:
        an = daten["zeile"]["supersatz"]
        supersatz = _knopf_form("/training/plan/supersatz", "Kein Supersatz" if an else "Supersatz", felder)
    weg = _knopf_form("/training/plan/entfernen", "Entfernen", felder, ' data-sicher="Mit Sätzen entfernen?"', "loesch")
    return f'<div class="aktionen">{hoch}{runter}{tauschen}{supersatz}{weg}</div>'


def _beste(u, s) -> str:
    if s is None:
        return ""
    text = satz_text(s, bool(u["koerpergewicht"]))
    max1 = e1rm(s["gewicht_kg"], s["wiederholungen"]) if not (u["koerpergewicht"] or u["cardio"]) else None
    if max1 and s["wiederholungen"] > 1:
        text += f" · 1RM ≈ {kg_text(round(max1, 1))} kg"
    return f'<p class="klein">Bestleistung: {e(text)}</p>'


def _fortschritt(u, heute: date, daten: dict) -> str:
    einheit, punkte = daten["verlauf"]
    diagramm = kurve([(f"{t.day}.{t.month}.", w) for t, w in punkte], einheit)
    koerper = bool(u["koerpergewicht"])
    male = "".join(
        f'<li><span>{e(zeit.datum_text(t, heute))}</span>{" · ".join(e(satz_text(s, koerper)) for s in saetze)}</li>'
        for t, saetze in daten["letzte_male"]
    )
    if not diagramm and not male:
        return ""
    kurz = ""
    if len(punkte) >= 2:  # „Fortschritt · 98,2 kg (1RM) ▲ 4,1 seit 12.10.“
        (erst, alt), (_, neu) = punkte[0], punkte[-1]
        unterschied = round(neu - alt, 1)
        klasse, zeichen, _ = PFEIL[(unterschied > 0) - (unterschied < 0)]
        kurz = (f' <span>· {kg_text(neu)} {e(einheit)} <em class="{klasse}">{zeichen} {kg_text(abs(unterschied))} {e(einheit.split()[0])}</em>'
                f' seit {erst.day}.{erst.month}.</span>')
    return f"""<details class="fortschritt"><summary>Fortschritt{kurz}</summary>
{diagramm}{'' if diagramm else '<p class="klein">Das Diagramm kommt ab dem zweiten Trainingstag.</p>'}
<ul class="male">{male}</ul></details>"""


def _merken(u, d: date, daten: dict) -> str:
    notiz, pause = daten["meine"]["notiz"], daten["meine"]["pause_s"]
    felder = {"uebung_id": u["id"], "d": d}
    pause_text = f"{pause // 60}:{pause % 60:02d}"
    knoepfe = "".join(
        _knopf_form("/training/uebung/pause", t, {**felder, "sekunden": max(15, min(900, pause + um))}, f' aria-label="Pause {t} Sekunden"')
        for t, um in (("−15", -15), ("+15", 15))
    )
    return f"""<details class="satz-mehr"><summary>Notiz{' und ' if not u['cardio'] else ''}{'Pause' if not u['cardio'] else ''}</summary>
<form method="post" action="/training/uebung/notiz" data-training>{_versteckt(**felder)}
<textarea name="notiz" maxlength="300" rows="2" placeholder="z. B. Sitz auf Stufe 4" aria-label="Notiz zur Übung">{e(notiz)}</textarea>
<button type="submit">Notiz speichern</button></form>
{'' if u['cardio'] else f'<div class="plan-zeile"><span>Pause nach jedem Satz: <b>{pause_text}</b></span>{knoepfe}</div>'}
</details>"""


def uebung(u, d: date, heute: date, daten: dict, pop: bool = False, fehler: str = "") -> str:
    """Pop-up einer Übung (oder ohne JS die ganze Seite)."""
    koerper = bool(u["koerpergewicht"])
    frueher = ""
    if daten["letztes_mal"]:
        tag, saetze = daten["letztes_mal"]
        frueher = (f'<p class="klein">Letztes Mal ({e(zeit.datum_text(tag, heute))}): '
                   + " · ".join(e(satz_text(s, koerper)) for s in saetze) + "</p>")
    info = f'<p class="klein">{e(uebung_info(u))}</p>' if uebung_info(u) else ""
    notiz = f'<p class="notiz-text">{e(daten["meine"]["notiz"])}</p>' if daten["meine"]["notiz"] else ""
    zurueck = "" if pop else f'<p><a href="/training?d={d}">‹ Zurück</a></p>'
    pause = "" if u["cardio"] else f' data-pause="{daten["meine"]["pause_s"]}"'
    inhalt = f"""<div class="training-pop" data-uebung="{u['id']}" data-name="{e(u['name'])}"{pause}>
<div class="blatt-kopf"><h2>{e(u['name'])}</h2>{zu() if pop else ''}</div>
{info}{notiz}
{_plan(u, d, daten)}
{_liste(u, d, heute, daten)}
{_tipps(u, daten)}
{_formular(u, d, daten, fehler)}
{frueher}{_beste(u, daten['beste'])}
{_aktionen(u, d, daten)}
{_fortschritt(u, heute, daten)}
{_merken(u, d, daten)}
</div>"""
    return inhalt if pop else f'<section class="abschnitt">{inhalt}{zurueck}</section>'

