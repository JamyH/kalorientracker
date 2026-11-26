"""HTML der Seite „Training“: Tag mit Übungen (Reihenfolge, Supersätze, geplante Sätze), Uhr, Woche je Muskel,
Vorlagen, Notiz, Körpergewicht, Pausen-Uhr und Blatt „Übung hinzufügen“. Das Pop-up einer Übung steht in
`training_pop.py`, das Verhalten in `training.js` und `pause.js`, die Routen in `training.py` und `trainingsplan.py`."""
from __future__ import annotations

from datetime import date, timedelta

from kalorien.fach.training import ART_KURZ, arbeitssaetze, kg_text, satz_text, satz_zusatz, uebung_info
from kalorien.fach.trainingsplan import gruppen
from kalorien.kern import zeit
from kalorien.web import training_uebersicht as ueberblick
from kalorien.web.bausteine import e, sym


def zu() -> str:
    return f'<button type="button" class="zu" data-zu aria-label="Schließen">{sym("x")}</button>'


def satz_marke(s, koerpergewicht: bool, rekord: bool = False) -> str:
    """Ein Satz als kleine Marke, Aufwärmen/Drop/Versagen mit Buchstaben davor, die Bestleistung mit Stern."""
    kurz = ART_KURZ.get(s["art"], "")
    zusatz = satz_zusatz(s) + (" · Bestleistung" if rekord else "")
    titel = f' title="{e(zusatz.strip(" ·"))}"' if zusatz else ""
    vorn = f"<i>{kurz}</i>" if kurz else ""
    klasse = (" art-" + s["art"] if kurz else "") + (" rekord" if rekord else "")
    return (f'<span class="satz{klasse}"{titel}>{sym("stern") if rekord else ""}{vorn}'
            f'{e(satz_text(s, koerpergewicht))}</span>')


def saetze_kurz(uebung: dict, mit_plan: bool = False) -> str:
    """Die Sätze einer Übung nebeneinander: „80 kg × 8“ „80 kg × 8“ …, mit `mit_plan` dahinter die noch offenen.
    Steht in `uebung["beste_id"]` ein Satz, bekommt er den Stern (Bestleistung)."""
    beste = uebung.get("beste_id")
    marken = "".join(satz_marke(s, uebung["koerpergewicht"], s["id"] == beste) for s in uebung["saetze"])
    if mit_plan:
        offen = max(0, (uebung.get("ziel_saetze") or 0) - len(arbeitssaetze(uebung["saetze"])))
        text = f"× {uebung['ziel_wdh']}" if uebung.get("ziel_wdh") else "offen"
        marken += f'<span class="satz offen">{text}</span>' * offen
    return marken


def _uhr(uhr: dict, d: date, heute: date) -> str:
    """Trainings-Uhr: läuft (mit „Beenden“), fertig oder ein leiser „Starten“-Knopf (nur heute). Die Dauer selbst
    steht in den Kennzahlen darüber."""
    if uhr["laeuft"]:
        return (f'<form method="post" action="/training/ende" class="uhr-zeile"><input type="hidden" name="d" value="{d}">'
                '<span><i class="lampe"></i>Training läuft</span><button type="submit">Beenden</button></form>')
    if uhr["minuten"] is not None:
        if d != heute:
            return ""
        return (f'<form method="post" action="/training/start" class="uhr-zeile"><input type="hidden" name="d" value="{d}">'
                '<span>Training beendet</span><button type="submit">Weiter</button></form>')
    if d == heute:
        return (f'<form method="post" action="/training/start" class="uhr-zeile"><input type="hidden" name="d" value="{d}">'
                '<span>Uhr steht</span><button type="submit">Training starten</button></form>')
    return ""


def _block(u: dict, d: date, heute: date) -> str:
    gemacht, ziel = len(arbeitssaetze(u["saetze"])), u["ziel_saetze"] or 0
    zahl = f"{gemacht}/{ziel}" if ziel > gemacht else str(gemacht)
    wort = "Satz" if max(gemacht, ziel) == 1 else "Sätze"
    return f"""<section class="mahlzeit uebung">
<h2>{_uebung_link(u, d)}<span>{zahl} {wort}</span>
{_plus(u, d)}</h2>
<p class="saetze">{saetze_kurz(u, mit_plan=True)}{ueberblick.delta(u.get("delta"), u.get("frueher"), heute)}</p></section>"""


def _start_auswahl(vorlagen: list[dict], letztes: date | None, d: date, heute: date) -> str:
    """Leerer Tag: mit einem Tipp eine Vorlage oder „wie letztes Mal“ übernehmen."""
    knoepfe = ""
    if letztes:
        knoepfe += (f'<form method="post" action="/training/wiederholen"><input type="hidden" name="d" value="{d}">'
                    f'<input type="hidden" name="von" value="{letztes}"><button type="submit">Wie {e(zeit.datum_text(letztes, heute))}'
                    '</button></form>')
    for v in vorlagen:
        knoepfe += (f'<form method="post" action="/training/vorlage/start"><input type="hidden" name="d" value="{d}">'
                    f'<input type="hidden" name="id" value="{v["id"]}"><button type="submit">{e(v["name"])}</button></form>')
    if not knoepfe:
        return ""
    return f'<p class="liste-titel">Übernehmen</p><div class="knopf-reihe start-wahl">{knoepfe}</div>'


def _vorlagen(vorlagen: list[dict], d: date, mit_uebungen: bool) -> str:
    zeilen = "".join(
        f"""<li><div class="was"><b>{e(v['name'])}</b><span>{e(', '.join(v['uebungen']))}</span></div>
<form method="post" action="/training/vorlage/start"><input type="hidden" name="d" value="{d}"><input type="hidden" name="id" value="{v['id']}">
<button type="submit">Starten</button></form>
<form method="post" action="/training/vorlage/loeschen"><input type="hidden" name="d" value="{d}"><input type="hidden" name="id" value="{v['id']}">
<button class="weg" data-sicher="Löschen?" aria-label="Vorlage {e(v['name'])} löschen">{sym('x')}</button></form></li>"""
        for v in vorlagen
    )
    liste = f'<ul class="vorlagen">{zeilen}</ul>' if zeilen else '<p class="klein">Noch keine Vorlage.</p>'
    speichern = ""
    if mit_uebungen:
        speichern = f"""<form method="post" action="/training/vorlage" class="link-zeile">
<input type="hidden" name="d" value="{d}">
<input name="name" maxlength="40" placeholder="Name, z. B. Push-Tag" aria-label="Name der Vorlage" required>
<button type="submit">Als Vorlage</button></form>
<p class="klein">Merkt sich die Übungen dieses Tages mit so vielen Sätzen wie gemacht. Gleicher Name ersetzt die alte.</p>"""
    return f'<details class="koerper"><summary>Vorlagen ({len(vorlagen)})</summary>{liste}{speichern}</details>'


def _notiz(notiz: str, d: date) -> str:
    kurz = (notiz[:40] + "…") if len(notiz) > 40 else notiz
    return f"""<details class="koerper"><summary>Notiz{': ' + e(kurz) if notiz else ' zum Training'}</summary>
<form method="post" action="/training/notiz"><input type="hidden" name="d" value="{d}">
<textarea name="notiz" maxlength="500" rows="3" aria-label="Notiz zum Training">{e(notiz)}</textarea>
<button type="submit">Speichern</button></form></details>"""


def pause_leiste() -> str:
    """Pausen-Uhr: erscheint nach jedem Satz (pause.js), steht über dem Menü bzw. oben im offenen Pop-up."""
    return f"""<div id="pause" class="pause" role="timer" aria-live="off" hidden>
<progress class="balken" value="0" max="90"></progress>
<div class="pause-zeile"><span>Pause <b data-pause-rest>1:30</b></span>
<button type="button" data-pause-um="-15" aria-label="15 Sekunden weniger">−15</button>
<button type="button" data-pause-um="15" aria-label="15 Sekunden mehr">+15</button>
<button type="button" data-pause-fertig aria-label="Pause beenden">{sym('x')}</button></div></div>"""


def seite(daten: dict, d: date, heute: date) -> str:
    uebungen = daten["uebungen"]
    kopf = f"""<header class="kopf">
<a class="pfeil" id="tag-zurueck" href="/training?d={d - timedelta(days=1)}" aria-label="Tag zurück">{sym('links')}</a>
<div class="datum"><b>{e(zeit.datum_text(d, heute))}</b><span>{d:%d.%m.%Y}</span></div>
<a class="pfeil" id="tag-vor" href="/training?d={d + timedelta(days=1)}" aria-label="Tag vor">{sym('rechts')}</a>
<a class="heute{' aus' if d == heute else ''}" href="/training">Heute</a>
</header>"""
    if uebungen:
        stand = ueberblick.kennzahlen(uebungen, daten["kcal"], daten["uhr"], daten["dauer"])
    else:
        stand = ('<p class="leer">Noch kein Training an diesem Tag.</p>'
                 + _start_auswahl(daten["vorlagen"], daten["letztes"], d, heute))
    bloecke = ""
    for gruppe in gruppen(uebungen):
        inhalt = "".join(_block(u, d, heute) for u in gruppe)
        bloecke += (f'<div class="supersatz"><p class="liste-titel">Supersatz</p>{inhalt}</div>'
                    if len(gruppe) > 1 else inhalt)
    kg = daten["kg"]
    gewicht = f"{kg_text(kg)} kg" if kg else "noch nicht eingetragen"
    return f"""{kopf}
{ueberblick.wochenleiste(daten["leiste"], d, heute)}
{stand}
{_uhr(daten["uhr"], d, heute) if uebungen or d == heute else ''}
{bloecke}
<button type="button" class="haupt" data-uebung-blatt>Übung hinzufügen</button>
{ueberblick.woche(daten["woche"], daten["wochen"], daten["serie"], d, heute)}
{ueberblick.bestleistungen(daten["rekorde"], d, heute, daten["rekord_tage"])}
{_vorlagen(daten["vorlagen"], d, bool(uebungen))}
{_notiz(daten["notiz"], d)}
<details class="koerper"><summary>Körpergewicht: {gewicht}</summary>
<form method="post" action="/koerpergewicht" class="link-zeile">
<input type="hidden" name="d" value="{d}">
<input name="kg" inputmode="decimal" value="{kg_text(kg) if kg else ''}" placeholder="kg" aria-label="Körpergewicht in kg" required>
<button type="submit">Speichern</button></form>
<p class="klein">Für die kcal-Schätzung beim Training. Gilt ab diesem Tag.</p></details>
<p class="klein export"><a href="/training/export.csv" download>Alle eigenen Sätze als Tabelle (CSV)</a></p>
{pause_leiste()}
{blatt(d)}
<dialog id="pop" class="blatt"></dialog>"""


def _uebung_link(u: dict, d: date) -> str:
    if u["uebung_id"] is None:
        return f"<b>{e(u['name'])}</b>"
    return f'<a class="name" href="/training/uebung/{u["uebung_id"]}?d={d}" data-pop><b>{e(u["name"])}</b></a>'


def _plus(u: dict, d: date) -> str:
    if u["uebung_id"] is None:
        return ""
    return (f'<a class="plus" href="/training/uebung/{u["uebung_id"]}?d={d}" data-pop '
            f'aria-label="{e(u["name"])}: Satz eintragen">{sym("plus")}</a>')


def blatt(d: date) -> str:
    """Blatt „Übung hinzufügen“ (auch zum Tauschen): Suche (ohne Text: zuletzt gemacht), darunter „Neue Übung“."""
    return f"""<dialog id="uebung-blatt" class="blatt" data-d="{d}">
<div class="blatt-kopf"><h2 data-blatt-titel>Übung hinzufügen</h2>{zu()}</div>
<div class="such-zeile"><input type="search" id="uebung-suche" autocomplete="off" enterkeyhint="search"
placeholder="Übung suchen, z. B. Bankdrücken" aria-label="Übung suchen"></div>
<div id="uebung-treffer" class="treffer-liste"></div>
<details id="uebung-neu"><summary>Neue Übung anlegen</summary>
<form method="post" action="/training/uebung/neu" id="uebung-neu-form">
<input type="hidden" name="d" value="{d}">
<label>Name <input name="name" maxlength="80" required></label>
<div class="wahl drei" role="radiogroup" aria-label="Art der Übung">
<label><input type="radio" name="art" value="gewicht" checked><span>Mit Gewicht</span></label>
<label><input type="radio" name="art" value="koerper"><span>Körper</span></label>
<label><input type="radio" name="art" value="cardio"><span>Cardio</span></label></div>
<p class="fehler" role="alert" hidden></p>
<button class="haupt" type="submit">Anlegen</button>
</form></details>
</dialog>"""


def treffer(zeilen, d: date, titel: str = "") -> str:
    """Trefferliste fürs Blatt (per JS nachgeladen). `titel` steht über der Liste ohne Suchtext."""
    if not zeilen:
        return '<p class="klein">Keine Übung gefunden. Unten neu anlegen.</p>'
    kopf = f'<p class="liste-titel">{e(titel)}</p>' if titel else ""
    return kopf + "".join(
        f'<a class="treffer" href="/training/uebung/{u["id"]}?d={d}" data-uebung="{u["id"]}" data-vorab>'
        f'<b>{e(u["name"])}</b><span>{e(uebung_info(u))}</span></a>'
        for u in zeilen
    )
