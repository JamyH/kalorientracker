"""HTML der Seite „Freunde“: Liste aller Konten und Pop-up mit dem heutigen Tag eines anderen (nur ansehen)."""
from __future__ import annotations

from kalorien.fach.tagebuch import MAHLZEITEN, menge_text
from kalorien.web.bausteine import balken, e, netto, sport_zeile, sym, z
from kalorien.web.training_html import saetze_kurz


def _streak(anzahl: int, heute_dabei: bool) -> str:
    """Flamme mit Zahl. Grau, solange heute noch nichts eingetragen ist (die Streak läuft dann noch)."""
    klasse = "streak an" if anzahl and heute_dabei else "streak"
    titel = f"{anzahl} {'Tag' if anzahl == 1 else 'Tage'} am Stück"
    return f'<span class="{klasse}" title="{titel}" aria-label="Streak: {titel}">{sym("flamme")}<b>{anzahl}</b></span>'


def _stand(kcal: float, ziel: float | None, eintraege: int, sport: float = 0) -> str:
    """Netto (gegessen minus Sport) gegen das feste Ziel, an Sport-Tagen mit der Rechnung dahinter."""
    if not eintraege:
        return "heute noch nichts"
    if ziel:
        return f"<b>{z(netto(kcal, sport))}</b> / {z(ziel)} kcal {sport_zeile(kcal, sport)}".rstrip()
    return f"<b>{z(kcal)}</b> kcal"


def liste(personen: list[dict]) -> str:
    zeilen = ""
    for p in personen:
        dabei = p["eintraege"] > 0
        strich = balken(netto(p["kcal"], p.get("sport", 0)), p["ziel"], "duenn") if dabei and p["ziel"] else ""
        haken = f'<span class="haken" aria-label="heute getrackt">{sym("haken")}</span>' if dabei else ""
        if p["saetze"]:
            haken += f'<span class="sport-haken" aria-label="heute trainiert">{sym("training")}</span>'
        name = f"{e(p['name'])} <small>(du)</small>" if p["ich"] else e(p["name"])
        stand = "heute trainiert, Essen noch offen" if p["saetze"] and not dabei else _stand(p["kcal"], p["ziel"], p["eintraege"], p.get("sport", 0))
        # eigene Zeile führt zum eigenen Tag, die anderen öffnen ein Pop-up
        link = 'href="/tag"' if p["ich"] else f'href="/freunde/{p["id"]}" data-pop'
        zeilen += f"""<li{'' if dabei or p['saetze'] else ' class="ohne"'}><a {link}>
<span class="wer"><b>{name}</b>{haken}</span>{_streak(p['streak'], dabei)}
<span class="stand">{stand}</span>{strich}</a></li>"""
    allein = (
        '<p class="leer">Noch niemand sonst dabei. Einladen geht unter „Mehr“.</p>' if len(personen) < 2 else ""
    )
    return f"""<header class="kopf einfach"><h1>Freunde</h1></header>
<p class="klein">Wer heute schon eingetragen und trainiert hat und wie viele Tage am Stück. Antippen zeigt, was es gab.</p>
<ul class="freunde">{zeilen}</ul>
{allein}
<dialog id="pop" class="blatt"></dialog>"""


def tag(person, daten: dict, pop: bool = False) -> str:
    """Heutiger Tag eines anderen: nur ansehen, kein Löschen, kein Korrigieren."""
    summe, ziel = daten["summe"], daten["ziel"]
    bloecke = ""
    for schluessel, name in MAHLZEITEN:
        eintraege = daten["mahlzeiten"][schluessel]
        if not eintraege:
            continue
        zeilen = "".join(
            f'<li><div class="was"><b>{e(x["name"])}</b><span>{e(menge_text(x))}</span></div>'
            f'<div class="kcal">{z(x["kcal"])}</div></li>'
            for x in eintraege
        )
        kcal = sum(x["kcal"] for x in eintraege)
        bloecke += f'<section class="mahlzeit"><h2>{name}<span>{z(kcal)} kcal</span></h2><ul>{zeilen}</ul></section>'
    for u in daten.get("training", []):
        bloecke += (f'<section class="mahlzeit uebung"><h2><b>{e(u["name"])}</b><span>{len(u["saetze"])} '
                    f'{"Satz" if len(u["saetze"]) == 1 else "Sätze"}</span></h2><p class="saetze">{saetze_kurz(u)}</p></section>')
    anzahl = sum(len(v) for v in daten["mahlzeiten"].values())
    stand = _stand(summe["kcal"], ziel["kcal"] if ziel else None, anzahl, daten.get("sport", 0))
    zu = f'<button type="button" class="zu" data-zu aria-label="Schließen">{sym("x")}</button>' if pop else ""
    inhalt = f"""<div class="blatt-kopf"><h2>{e(person['name'])} · heute</h2>{zu}</div>
<p class="freund-stand"><span>{stand}</span>{_streak(daten['streak'], anzahl > 0)}</p>
{bloecke or '<p class="leer">Heute noch nichts eingetragen.</p>'}"""
    if pop:
        return inhalt
    return f'<section class="abschnitt freund">{inhalt}<p><a href="/freunde">‹ Zurück</a></p></section>'
