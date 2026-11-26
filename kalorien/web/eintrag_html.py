"""HTML von „Eintrag ändern“ (Pop-up beim Antippen eines Eintrags auf der Tagesseite, ohne JS eigene Seite):
Mahlzeit und Menge, bei Schätzungen auch die kcal. Von hier geht es weiter zu „Lebensmittel korrigieren“."""
from __future__ import annotations

from datetime import date

from kalorien.fach import portion
from kalorien.fach.tagebuch import MAHLZEITEN
from kalorien.web.bausteine import e, sym, z
from kalorien.web.blatt import KURZ


def _zahl(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def eintrag(x, lm, d: date, fehler: str = "", pop: bool = False) -> str:
    """`x` = der Eintrag, `lm` = sein Lebensmittel (None bei Schätzungen oder wenn es gelöscht wurde)."""
    mahlzeiten = "".join(
        f'<label><input type="radio" name="mahlzeit" value="{s}"{" checked" if s == x["mahlzeit"] else ""}>'
        f"<span>{KURZ.get(s, n)}</span></label>"
        for s, n in MAHLZEITEN
    )
    mit_portion = bool(lm and lm["portion_g"])
    in_portionen = bool(x["portionen"]) and mit_portion
    menge = _zahl(x["portionen"]) if in_portionen else _zahl(round(x["menge_g"], 1))
    einheit = ""
    if mit_portion:
        name = e(portion.als_text(2, lm["portion_name"]).split(" ", 1)[1])
        einheit = f"""<div class="wahl zwei einheit" role="radiogroup" aria-label="Einheit">
<label><input type="radio" name="einheit" value="portion"{" checked" if in_portionen else ""}><span>{name}</span></label>
<label><input type="radio" name="einheit" value="g"{"" if in_portionen else " checked"}><span>Gramm</span></label></div>"""
    kcal_feld = ""
    if x["lebensmittel_id"] is None:
        kcal_feld = (f'<label>kcal (für die ganze Menge) <input name="kcal" inputmode="decimal" '
                     f'value="{_zahl(round(x["kcal"]))}"></label>'
                     '<p class="klein">Neue Menge ohne neue kcal: die kcal werden im selben Verhältnis umgerechnet.</p>')
    korrigieren = (f'<p class="klein"><a href="/lebensmittel/{lm["id"]}?d={d}" data-pop>Lebensmittel korrigieren</a> '
                   f'(kcal je 100 g, gilt für alle)</p>' if lm else "")
    zu = f'<button type="button" class="zu" data-zu aria-label="Schließen">{sym("x")}</button>' if pop else ""
    inhalt = f"""<form method="post" action="/eintrag/{x['id']}" class="eintrag-aendern">
<div class="blatt-kopf"><h2>{e(x['name'])}</h2>{zu}</div>
<input type="hidden" name="d" value="{d}">
<div class="wahl" role="radiogroup" aria-label="Mahlzeit">{mahlzeiten}</div>
<label>Menge{"" if mit_portion else " in g"} <input name="menge" inputmode="decimal" value="{menge}" required></label>
{einheit}
{kcal_feld}
{"" if kcal_feld else f'<p class="klein">Jetzt {z(x["kcal"])} kcal. Bei neuer Menge werden kcal und Makros mitgerechnet.</p>'}
<p class="fehler" role="alert"{'' if fehler else ' hidden'}>{e(fehler)}</p>
<button class="haupt" type="submit">Speichern</button>
{korrigieren}
</form>"""
    zurueck = "" if pop else f'<p><a href="/tag?d={d}">‹ Zurück</a></p>'
    return inhalt if pop else f'<section class="abschnitt">{inhalt}{zurueck}</section>'
