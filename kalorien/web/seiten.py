"""HTML der Seiten. Hier wird nur gebaut, nichts gespeichert (das macht `app.py` über `fach/`).

Das Blatt „Eintragen“ steht in `blatt.py`.
"""
from __future__ import annotations

from datetime import date, timedelta

from kalorien.fach.tagebuch import MAHLZEITEN, menge_text
from kalorien.kern import zeit
from kalorien.web import gewicht as gewicht_html
from kalorien.web.bausteine import balken, e, g, netto, ring, saeulen, sport_zeile, sym, z
from kalorien.web.blatt import blatt

MENUE = [
    ("tag", "/tag", "Tag"), ("training", "/training", "Training"), ("verlauf", "/verlauf", "Verlauf"),
    ("freunde", "/freunde", "Freunde"), ("mehr", "/mehr", "Mehr"),
]


def rahmen(titel: str, inhalt: str, version: str, nutzer=None, aktiv: str = "", meldung: str = "", fehler: str = "",
           tag: str = "") -> str:
    """`tag`: gewählter Tag (ISO), wenn nicht heute. Er hängt an jedem Menüpunkt, damit der Wechsel zwischen den
    Menüs nicht auf heute zurückspringt."""
    leiste = ""
    if nutzer is not None:
        zusatz = f"?d={e(tag)}" if tag else ""
        punkte = "".join(
            f'<a href="{pfad}{zusatz}"{" class=\"aktiv\" aria-current=\"page\"" if schluessel == aktiv else ""}>'
            f"{sym(schluessel)}<span>{name}</span></a>"
            for schluessel, pfad, name in MENUE
        )
        leiste = f'<nav class="leiste" aria-label="Hauptmenü">{punkte}</nav>'
    toast = ""
    if fehler:
        toast = f'<div class="toast schlecht" role="alert">{e(fehler)}</div>'
    elif meldung:
        toast = f'<div class="toast" role="status">{e(meldung)}</div>'
    return f"""<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover, interactive-widget=resizes-content">
<meta name="theme-color" content="#fbfbf9" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#0e0f0e" media="(prefers-color-scheme: dark)">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Kalorien">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<title>{e(titel)} · Kalorien</title>
<link rel="manifest" href="/manifest.webmanifest?v={version}">
<link rel="icon" href="/icon.svg?v={version}" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png?v={version}">
<link rel="stylesheet" href="/stil.css?v={version}">
<script src="/app.js?v={version}" defer></script>
<script src="/blatt.js?v={version}" defer></script>
<script src="/scan.js?v={version}" defer></script>
<script src="/foto.js?v={version}" defer></script>
<script src="/pause.js?v={version}" defer></script>
<script src="/training.js?v={version}" defer></script>
</head>
<body data-version="{version}"{' class="angemeldet"' if nutzer is not None else ''}>
{toast}
<main>{inhalt}</main>
{leiste}
</body>
</html>"""


def anmelden(fehler: str = "", name: str = "") -> str:
    return f"""<section class="schmal">
<div class="marke">{ring(7, 10)}<h1>Kalorien</h1></div>
{_fehler(fehler)}
<form method="post" action="/anmelden">
<label>Name <input name="name" value="{e(name)}" autocomplete="username" autocapitalize="none" required autofocus></label>
<label>Passwort <input name="passwort" type="password" autocomplete="current-password" required></label>
<button class="haupt" type="submit">Anmelden</button>
</form>
<p class="klein">Ein Konto gibt es nur mit Einladungs-Link.</p>
</section>"""


def einladung(code: str, gueltig: bool, fehler: str = "", name: str = "") -> str:
    if not gueltig:
        return f"""<section class="schmal"><div class="marke">{ring(7, 10)}<h1>Einladung</h1></div>
<p>Diese Einladung gilt nicht mehr. Bitte um einen neuen Link.</p>
<p><a href="/anmelden">Zur Anmeldung</a></p></section>"""
    return f"""<section class="schmal">
<div class="marke">{ring(7, 10)}<h1>Konto anlegen</h1></div>
{_fehler(fehler)}
<form method="post" action="/einladung/{e(code)}">
<label>Dein Name <input name="name" value="{e(name)}" autocomplete="username" minlength="2" maxlength="30" required autofocus></label>
<label>Passwort (mindestens 8 Zeichen) <input name="passwort" type="password" autocomplete="new-password" minlength="8" required></label>
<button class="haupt" type="submit">Konto anlegen</button>
</form>
</section>"""


def tag(daten: dict, d: date, heute: date) -> str:
    summe, ziel = daten["summe"], daten["ziel"]
    sport = daten.get("training_kcal") or 0  # geschätzt beim Training verbrannt, wird abgezogen (netto)
    ziel_kcal = ziel["kcal"] if ziel else None
    n = netto(summe["kcal"], sport)
    kopf = f"""<header class="kopf">
<a class="pfeil" id="tag-zurueck" href="/tag?d={d - timedelta(days=1)}" aria-label="Tag zurück">{sym('links')}</a>
<div class="datum"><b>{e(zeit.datum_text(d, heute))}</b><span>{d:%d.%m.%Y}</span></div>
<a class="pfeil" id="tag-vor" href="/tag?d={d + timedelta(days=1)}" aria-label="Tag vor">{sym('rechts')}</a>
<a class="heute{' aus' if d == heute else ''}" href="/tag">Heute</a>
</header>"""

    if ziel:
        rest = ziel_kcal - n
        mitte = f"<b>{z(abs(rest))}</b><span>{'übrig' if rest >= 0 else 'drüber'}</span>"
        klasse = " drueber" if rest < 0 else ""
        gross = f"<b>{z(n)}</b> von {z(ziel_kcal)} kcal"
    else:
        mitte, klasse = f"<b>{z(summe['kcal'])}</b><span>kcal</span>", ""
        gross = '<a href="/mehr">Tagesziel festlegen</a>'
    makros = "".join(
        _makro(name, summe[feld], ziel[feld] if ziel else None)
        for feld, name in (("eiweiss", "Eiweiß"), ("kohlenhydrate", "Kohlenhydrate"), ("fett", "Fett"))
    )
    uebersicht = f"""<section class="summe">
<div class="ringfeld{klasse}">{ring(n, ziel_kcal)}<div class="mitte">{mitte}</div></div>
<div class="zahlen"><div class="gross">{gross}</div>{_sport(summe['kcal'], sport, d)}<div class="makros">{makros}</div></div>
</section>"""

    bloecke, leer, fotos = "", True, daten.get("fotos", {})
    for schluessel, name in MAHLZEITEN:
        eintraege = daten["mahlzeiten"][schluessel]
        leer = leer and not eintraege
        zeilen = "".join(
            f"""<li><div class="was">{_eintrag_name(x, d)}<span>{e(menge_text(x))}</span></div>
<div class="kcal">{z(x['kcal'])}</div>
<form method="post" action="/eintrag/loeschen"><input type="hidden" name="id" value="{x['id']}">
<input type="hidden" name="d" value="{d}"><button class="weg" data-sicher="Löschen?" aria-label="Eintrag löschen">{sym('x')}</button></form></li>"""
            for x in eintraege
        )
        kcal = sum(x["kcal"] for x in eintraege)
        bloecke += f"""<section class="mahlzeit">
<h2>{name}<span>{z(kcal) + ' kcal' if eintraege else ''}</span>
{_foto_knopf(fotos.get(schluessel), schluessel, name, d)}
<button type="button" class="plus" data-plus="{schluessel}" aria-label="{name}: eintragen">{sym('plus')}</button></h2>
{f'<ul>{zeilen}</ul>' if zeilen else ''}
</section>"""
    hinweis = '<p class="leer">Noch nichts eingetragen. Mit dem Plus bei einer Mahlzeit geht es los.</p>' if leer else ""

    return f"""{kopf}
{uebersicht}
{bloecke}
{hinweis}
{gewicht_html.tag_zeile(daten.get("gewicht"), daten.get("gewicht_zuletzt"), d, heute)}
{blatt(d)}
<dialog id="pop" class="blatt"></dialog>"""


def _sport(gegessen: float, kcal: float, d: date) -> str:
    """Hinweis unter den kcal (nur wenn trainiert wurde): gegessen minus Training ergibt die Zahl darüber."""
    if not round(kcal or 0):
        return ""
    return (f'<a class="sport" href="/training?d={d}">{sym("training")}<span>{z(gegessen)} gegessen − {z(kcal)} kcal '
            f'Training (geschätzt)</span></a>')


def _foto_knopf(liste, schluessel: str, name: str, d: date) -> str:
    """Ohne Foto: Kamera-Knopf (`foto.js` öffnet Kamera oder Galerie). Mit Fotos: das erste klein, bei mehreren mit
    Anzahl; Antippen zeigt alle groß (dort auch „Weiteres Foto“)."""
    if not liste:
        return (f'<button type="button" class="kamera" data-foto="{schluessel}" data-d="{d}" '
                f'aria-label="{name}: Foto aufnehmen">{sym("kamera")}</button>')
    foto, anzahl = liste[0], len(liste)
    zahl = f'<b class="anzahl">{anzahl}</b>' if anzahl > 1 else ""
    was = f"{anzahl} Fotos" if anzahl > 1 else "Foto"
    return (f'<a class="mini" href="/foto/{foto["id"]}/ansehen?d={d}" data-pop aria-label="{name}: {was} ansehen">'
            f'<img src="/foto/{foto["id"]}" alt="" loading="lazy" decoding="async">{zahl}</a>')


def _eintrag_name(x, d: date) -> str:
    """Antippen öffnet „Eintrag ändern“ (Mahlzeit, Menge; als Pop-up, ohne JS als eigene Seite). Von dort geht es
    weiter zu „Lebensmittel korrigieren“."""
    return f'<a class="name" href="/eintrag/{x["id"]}?d={d}" data-pop><b>{e(x["name"])}</b></a>'


def lebensmittel(lm, d: date, heute: date, fehler: str = "", form: dict | None = None, pop: bool = False) -> str:
    """Formular „Lebensmittel korrigieren“. `form` = zuletzt Eingegebenes (nach einem Fehler)."""
    def wert(feld: str, spalte: str) -> str:
        if form is not None:
            return e(form.get(feld, ""))
        roh = lm[spalte]
        return e(f"{roh:g}" if isinstance(roh, (int, float)) else (roh or ""))

    zu = f'<button type="button" class="zu" data-zu aria-label="Schließen">{sym("x")}</button>' if pop else ""
    zurueck = "" if pop else f'<p><a href="/tag?d={d}">‹ Zurück</a></p>'
    inhalt = f"""<form method="post" action="/lebensmittel/{lm['id']}" class="korrektur">
<div class="blatt-kopf"><h2>Lebensmittel korrigieren</h2>{zu}</div>
<input type="hidden" name="d" value="{d}">
<label>Name <input name="name" maxlength="80" value="{wert('name', 'name')}" required></label>
<label>Marke (freiwillig) <input name="marke" maxlength="80" value="{wert('marke', 'marke')}"></label>
<div class="reihe">
<label>kcal je 100 g <input name="kcal" inputmode="decimal" value="{wert('kcal', 'kcal_100')}" required></label>
<label>Portion in g <input name="portion" inputmode="decimal" value="{wert('portion', 'portion_g')}" placeholder="freiwillig"></label>
<label>Portion heißt <input name="portion_name" maxlength="20" value="{wert('portion_name', 'portion_name')}" placeholder="Stück"></label>
</div>
<div class="reihe">
<label>Eiweiß g <input name="eiweiss" inputmode="decimal" value="{wert('eiweiss', 'eiweiss_100')}"></label>
<label>Kohlenh. g <input name="kohlenhydrate" inputmode="decimal" value="{wert('kohlenhydrate', 'kohlenhydrate_100')}"></label>
<label>Fett g <input name="fett" inputmode="decimal" value="{wert('fett', 'fett_100')}"></label>
</div>
<p class="klein">Gilt ab jetzt für alle. Deine Einträge vom {d.day}.{d.month}. werden neu berechnet, andere Tage bleiben.</p>
<p class="fehler" role="alert"{'' if fehler else ' hidden'}>{e(fehler)}</p>
<button class="haupt" type="submit">Speichern</button>
</form>"""
    return inhalt if pop else f'<section class="abschnitt">{inhalt}{zurueck}</section>'


def _makro(name: str, wert: float, ziel: float | None) -> str:
    if ziel:
        return f'<div><span>{name}</span><b>{g(wert)} / {g(ziel)} g</b>{balken(wert, ziel, "duenn")}</div>'
    return f"<div><span>{name}</span><b>{g(wert)} g</b></div>"


def treffer(zeilen, zuletzt: bool = False, online: bool = False) -> str:
    """Teilstück für die Suche im Blatt (wird per JS nachgeladen). `zuletzt` = ohne Suchtext,
    `online` = unten den Knopf „Bei Open Food Facts suchen“ zeigen."""
    knopf = ('<button type="button" class="online-knopf" data-online>Marken-Produkte bei Open Food Facts suchen</button>'
             if online else "")
    if not zeilen:
        return '<p class="klein">Hier noch nichts gefunden.</p>' + knopf
    kopf = '<p class="liste-titel">Zuletzt gegessen</p>' if zuletzt else ""
    return kopf + "".join(
        f'<button type="button" class="treffer" data-id="{x["id"]}" data-name="{e(x["name"])}" '
        f'data-kcal="{x["kcal_100"]:g}" data-portion="{(x["portion_g"] or 0):g}" data-portion-name="{e(x["portion_name"])}">'
        f'<b>{e(x["name"])}</b><span>{e(x["marke"] + " · " if x["marke"] else "")}{z(x["kcal_100"])} kcal je 100 g</span></button>'
        for x in zeilen
    ) + knopf


def online_treffer(produkte: list[dict], fehler: str = "") -> str:
    """Treffer von Open Food Facts. Antippen holt das Produkt über den Barcode und speichert es für alle."""
    if fehler:
        return f'<p class="klein">{e(fehler)}</p>'
    if not produkte:
        return '<p class="klein">Auch bei Open Food Facts nichts gefunden. Unten neu anlegen.</p>'
    return '<p class="liste-titel">Open Food Facts</p>' + "".join(
        f'<button type="button" class="treffer" data-code="{e(p["code"])}">'
        f'<b>{e(p["name"])}</b><span>{e(p["marke"] + " · " if p["marke"] else "")}{z(p["kcal_100"])} kcal je 100 g</span></button>'
        for p in produkte
    )


def verlauf(tage: list[dict], heute: date, gewicht: str = "") -> str:
    """`tage` mit Datum, kcal, festem Ziel und `sport` (geschätzte Trainings-kcal, werden abgezogen: netto)."""
    zeilen = ""
    for t in tage:
        sport = t.get("sport") or 0
        if not t["kcal"]:
            rechts, strich, leer = "–", "", ' class="ohne"'
        elif t["ziel"]:
            n = netto(t["kcal"], sport)
            rechts, leer = f"<b>{z(n)}</b> / {z(t['ziel'])} kcal", ""
            strich = sport_zeile(t["kcal"], sport) + balken(n, t["ziel"], "duenn")
        else:
            rechts, strich, leer = f"<b>{z(t['kcal'])}</b> kcal", "", ""
        zeilen += f"""<li{leer}><a href="/tag?d={t['datum']}">
<span class="wann">{e(zeit.datum_text(t['datum'], heute))}</span><span class="wert">{rechts}</span>{strich}</a></li>"""
    mit = [netto(t["kcal"], t.get("sport") or 0) for t in tage if t["kcal"]]  # netto wie die Liste
    schnitt = (
        f'<p class="schnitt"><b>{z(sum(mit) / len(mit))}</b> kcal netto im Schnitt '
        f'<span>an {len(mit)} {"Tag" if len(mit) == 1 else "Tagen"} mit Einträgen</span></p>'
        if mit else '<p class="leer">Noch keine Einträge in den letzten 14 Tagen.</p>'
    )
    # Säulen wie beim Training: ältester Tag links, heute grün mit Zahl darüber
    alt_zuerst = list(reversed(tage))
    heute_stelle = next((i for i, t in enumerate(alt_zuerst) if t["datum"] == heute), None)
    def n(t):
        return netto(t["kcal"], t.get("sport") or 0) if t["kcal"] else 0
    diagramm = saeulen([(zeit.WOCHENTAGE[t["datum"].weekday()], n(t), z(n(t)) if i == heute_stelle and t["kcal"] else "")
                        for i, t in enumerate(alt_zuerst)], heute_stelle, "kcal netto der letzten 14 Tage") if mit else ""
    return f"""<header class="kopf einfach"><h1>Verlauf</h1></header>
{schnitt}
{diagramm}
<ul class="tage">{zeilen}</ul>
{gewicht}"""


def _link_zeile(feld_id: str, link: str, hinweis: str) -> str:
    return f"""<p>{hinweis}</p>
<div class="link-zeile"><input class="link" id="{feld_id}" readonly value="{e(link)}" data-markieren aria-label="Link">
<button type="button" data-kopieren="{feld_id}" hidden>Kopieren</button></div>"""


def mehr(nutzer, ziel, personen=(), einladungs_link: str = "", ruecksetz: tuple[str, str] | None = None,
         claude: dict | None = None, stand: str = "") -> str:
    """`personen` = alle Konten (nur für den Admin), `ruecksetz` = (Name, Link) nach „Link erstellen“,
    `claude` = {"stand": Zeile oder None, "link": eben erzeugter Konnektor-Link oder ""}."""
    def wert(feld):
        return f"{ziel[feld]:g}" if ziel and ziel[feld] is not None else ""

    verwalten = ""
    if nutzer["ist_admin"]:
        einladung = _link_zeile("einladungs-link", einladungs_link, "Diesen Link weitergeben (gilt 7 Tage, für ein Konto):")             if einladungs_link else ""
        r_link = _link_zeile(
            "ruecksetz-link", ruecksetz[1], f"Link für <b>{e(ruecksetz[0])}</b> (gilt 48 Stunden, einmal):"
        ) if ruecksetz else ""
        wahl = "".join(f'<option value="{p["id"]}">{e(p["name"])}</option>' for p in personen)
        verwalten = f"""<section class="abschnitt"><h2>Einladen und Passwörter</h2>{einladung}
<form method="post" action="/einladung/neu"><button type="submit">Einladungs-Link erstellen</button></form>
<details{' open' if ruecksetz else ''}><summary>Jemand hat das Passwort vergessen</summary>{r_link}
<form method="post" action="/zuruecksetzen/neu" class="link-zeile">
<span class="auswahl"><select name="nutzer_id" aria-label="Für wen">{wahl}</select></span><button type="submit">Link erstellen</button></form>
<p class="klein">Mit dem Link legt die Person selbst ein neues Passwort fest. Die Einträge bleiben.</p></details></section>"""
    return f"""<header class="kopf einfach"><h1>Mehr</h1></header>
<section class="abschnitt"><h2>Tagesziel</h2>
<form method="post" action="/ziel">
<label>Kalorien am Tag <input name="kcal" inputmode="decimal" value="{wert('kcal')}" required></label>
<div class="reihe">
<label>Eiweiß g <input name="eiweiss" inputmode="decimal" value="{wert('eiweiss')}"></label>
<label>Kohlenh. g <input name="kohlenhydrate" inputmode="decimal" value="{wert('kohlenhydrate')}"></label>
<label>Fett g <input name="fett" inputmode="decimal" value="{wert('fett')}"></label>
</div>
<p class="klein">Gilt ab heute. Frühere Tage behalten ihr altes Ziel.</p>
<button class="haupt" type="submit">Speichern</button>
</form></section>
{verwalten}
{_claude(claude or {"stand": None, "link": ""})}
<section class="abschnitt"><h2>Konto</h2>
<div class="konto"><p>Angemeldet als <b>{e(nutzer['name'])}</b></p>
<form method="post" action="/abmelden"><button type="submit">Abmelden</button></form></div>
<details><summary>Passwort ändern</summary>
<form method="post" action="/passwort">
<input name="name" value="{e(nutzer['name'])}" autocomplete="username" hidden>
<label>Bisheriges Passwort <input name="alt" type="password" autocomplete="current-password" required></label>
<label>Neues Passwort (mindestens 8 Zeichen) <input name="neu" type="password" autocomplete="new-password" minlength="8" required></label>
<p class="klein">Auf anderen Geräten musst du dich danach neu anmelden.</p>
<button class="haupt" type="submit">Passwort ändern</button>
</form></details></section>
<p class="klein quelle">Lebensmittel-Grundbestand: Max Rubner-Institut (2025), Bundeslebensmittelschlüssel (BLS) 4.0,
blsdb.de, Lizenz CC BY 4.0 (Namen gekürzt). Marken-Produkte und gescannte Lebensmittel: Open Food Facts
(openfoodfacts.org, Lizenz ODbL). Übungen: wger.de und Mitwirkende, Lizenz je Übung CC BY-SA 3.0/4.0 oder CC0
(Namen teils gekürzt).</p>
{f'<p class="klein quelle stand">Stand: {e(stand)}</p>' if stand else ""}"""


def _claude(claude: dict) -> str:
    """Abschnitt „Kalorien mit Claude schätzen“: Konnektor-Link erzeugen, ersetzen, abschalten."""
    stand, link = claude["stand"], claude["link"]
    if link:
        mitte = _link_zeile("claude-link", link, "Dein Konnektor-Link (wird nur jetzt gezeigt, wie ein Passwort behandeln):") +             """<p class="klein">Bei claude.ai: Einstellungen → Konnektoren → eigenen Konnektor hinzufügen, Name „Kalorien“,
diesen Link als URL. Dann im Chat z. B.: „Schau dir mein Mittagessen von heute an und schätz die Kalorien.“</p>"""
    elif stand:
        zuletzt = f", zuletzt benutzt {e(stand['zuletzt'][:10])}" if stand["zuletzt"] else ", noch nicht benutzt"
        mitte = f'<p class="klein">Eingerichtet am {e(stand["erstellt"][:10])}{zuletzt}.</p>'
    else:
        mitte = ""
    knopf = "Neuer Link" if stand else "Konnektor-Link erstellen"
    aus = ('<form method="post" action="/claude/aus"><button type="submit" data-sicher="Wirklich abschalten?">'
           'Abschalten</button></form>') if stand else ""
    return f"""<section class="abschnitt"><h2>Kalorien mit Claude schätzen</h2>
<p class="klein">Claude kann deine Mahlzeit-Fotos ansehen, die Kalorien grob schätzen und eintragen (über dein
eigenes Claude-Konto). Claude sieht dann dein Tagebuch und deine Fotos, sie gehen dabei an Anthropic.</p>
{mitte}
<div class="knopf-reihe"><form method="post" action="/claude/neu"><button type="submit">{knopf}</button></form>{aus}</div>
<p class="klein">Ein neuer Link, „Abschalten“ oder Passwort ändern macht den alten ungültig.</p></section>"""


def zuruecksetzen(code: str, person, fehler: str = "") -> str:
    """Seite hinter dem Rücksetz-Link. `person` = None, wenn der Link nicht (mehr) gilt."""
    if person is None:
        return f"""<section class="schmal"><div class="marke">{ring(7, 10)}<h1>Passwort</h1></div>
<p>Dieser Link gilt nicht mehr. Bitte um einen neuen.</p>
<p><a href="/anmelden">Zur Anmeldung</a></p></section>"""
    return f"""<section class="schmal">
<div class="marke">{ring(7, 10)}<h1>Neues Passwort</h1></div>
<p>Für <b>{e(person['name'])}</b>. Deine Einträge bleiben, wie sie sind.</p>
{_fehler(fehler)}
<form method="post" action="/zuruecksetzen/{e(code)}">
<input name="name" value="{e(person['name'])}" autocomplete="username" hidden>
<label>Neues Passwort (mindestens 8 Zeichen) <input name="neu" type="password" autocomplete="new-password" minlength="8" required autofocus></label>
<button class="haupt" type="submit">Speichern und anmelden</button>
</form>
</section>"""


def _fehler(text: str) -> str:
    return f'<p class="fehler" role="alert">{e(text)}</p>' if text else ""
