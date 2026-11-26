"""HTML für den Überblick auf der Seite „Training“: Wochenleiste (Mo–So, trainiert = Punkt), Kennzahlen des Tages
(Sätze, Volumen, Dauer, kcal), Woche (Serie, Sätze je Muskel, Volumen der letzten Wochen) und neue Bestleistungen.
Die Zahlen kommen aus `fach/uebersicht.py` und `fach/fortschritt.py`, die Seite baut `training_html.py`."""
from __future__ import annotations

from datetime import date, timedelta

from kalorien.fach.fortschritt import SAETZE_JE_MUSKEL, tag_zahlen
from kalorien.fach.training import kg_text, satz_text
from kalorien.kern import zeit
from kalorien.web.bausteine import e, saeulen, sym, z

KURZ = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
PFEIL = {1: "▲", 0: "=", -1: "▼"}
RICHTUNG = {1: "auf", 0: "gleich", -1: "ab"}


def tonnen(kg: float) -> str:
    """Volumen kurz: „850 kg“, „12,4 t“."""
    return f"{kg_text(round(kg / 1000, 1))} t" if kg >= 1000 else f"{z(kg)} kg"


def dauer_text(minuten: float) -> str:
    m = int(minuten)
    return f"{m // 60}:{m % 60:02d} h" if m >= 60 else f"{m} min"


def wochenleiste(leiste: list[dict], d: date, heute: date) -> str:
    """Mo–So der gezeigten Woche zum Antippen; ein grüner Punkt = an dem Tag trainiert."""
    tage = ""
    for t in leiste:
        tag = t["datum"]
        klassen = " ".join(k for k, an in (("gezeigt", tag == d), ("trainiert", t["trainiert"]), ("heute", tag == heute),
                                           ("spaeter", tag > heute)) if an)
        aktuell = ' aria-current="date"' if tag == d else ""
        was = ", trainiert" if t["trainiert"] else ""
        tage += (f'<a href="/training?d={tag}" class="{klassen}"{aktuell} aria-label="{e(zeit.datum_text(tag, heute))}{was}">'
                 f'<span>{KURZ[tag.weekday()]}</span><b>{tag.day}</b><i></i></a>')
    return f'<nav class="wochenleiste" aria-label="Tage dieser Woche">{tage}</nav>'


def kennzahlen(uebungen: list[dict], kcal: float | None, uhr: dict, dauer_min: float) -> str:
    """Die Einheit auf einen Blick: Sätze (gemacht/geplant, darunter ein Balken), Volumen, Dauer, kcal."""
    zahlen = tag_zahlen(uebungen)
    gemacht, geplant = zahlen["saetze"], max(zahlen["geplant"], zahlen["saetze"])
    plan = f"<small>/{geplant}</small>" if geplant > gemacht else ""
    if uhr["laeuft"]:
        dauer = f'<time class="uhr" data-seit="{e(uhr["start"])}Z">{dauer_text(dauer_min)}</time>'
    elif uhr["minuten"] is not None:  # mit Start und Ende die echte Dauer
        dauer = dauer_text(uhr["minuten"])
    else:  # sonst geschätzt aus den Zeitpunkten der Sätze
        dauer = dauer_text(dauer_min) if dauer_min else "–"
    kcal_wert = "–" if not kcal else f"≈ {z(kcal)}"
    zellen = (
        f'<div><b>{gemacht}{plan}</b><span>{"Satz" if geplant == 1 else "Sätze"}</span></div>'
        f'<div><b>{tonnen(zahlen["volumen"]) if zahlen["volumen"] else "–"}</b><span>Volumen</span></div>'
        f'<div><b>{dauer}</b><span>Dauer</span></div>'
        f'<div><b>{kcal_wert}</b><span>kcal verbrannt</span></div>'
    )
    balken = (f'<progress class="balken duenn" value="{gemacht}" max="{geplant}" aria-label="{gemacht} von {geplant} Sätzen">'
              '</progress>' if geplant else "")
    hinweis = ('<p class="klein kcal-zeile">Für die kcal-Schätzung fehlt dein Körpergewicht (unten eintragen).</p>'
               if kcal is None else "")
    return f'<div class="kennzahlen">{zellen}</div>{balken}{hinweis}'


def delta(vergleich: tuple[str, int] | None, frueher: date | None, heute: date) -> str:
    """Kleine Marke hinter den Sätzen einer Übung: besser (grün ▲), gleich, schlechter als beim letzten Mal."""
    if vergleich is None or frueher is None:
        return ""
    text, r = vergleich
    return (f'<span class="delta {RICHTUNG[r]}" title="gegenüber {e(zeit.datum_text(frueher, heute))}">'
            f'{PFEIL[r]} {e(text)}</span>')


def _muskeln(zeilen: list[tuple[str, float]]) -> str:
    teile = ""
    for name, n in zeilen:
        wert = kg_text(round(n, 1))
        klasse = " voll" if n >= SAETZE_JE_MUSKEL else (" null" if not n else "")
        teile += (f'<li class="{klasse.strip()}"><span>{e(name)}</span><b>{wert}</b>'
                  f'<progress class="balken duenn" value="{min(n, SAETZE_JE_MUSKEL):g}" max="{SAETZE_JE_MUSKEL}"></progress></li>')
    return f'<ul class="muskeln zwei">{teile}</ul>'


def woche(woche_muskeln, verlauf: list[dict], serie: tuple[int, bool], d: date, heute: date) -> str:
    """Abschnitt „Diese Woche“: Serie, Trainings/Sätze/Volumen, Sätze je Muskel (Richtwert 10), Säulen der letzten Wochen."""
    montag, zeilen = woche_muskeln
    diese = next((w for w in verlauf if w["montag"] == montag), {"trainings": 0, "saetze": 0, "volumen": 0})
    titel = "Diese Woche" if montag <= heute < montag + timedelta(days=7) else f"Woche ab {montag.day}.{montag.month}."
    anzahl, an = serie
    flamme = (f'<span class="streak{" an" if an else ""}" title="Wochen am Stück mit Training">{sym("flamme")}'
              f'<b>{anzahl}</b> {"Woche" if anzahl == 1 else "Wochen"}</span>') if anzahl else ""
    teile = [f'<b>{diese["trainings"]}</b> {"Training" if diese["trainings"] == 1 else "Trainings"}',
             f'<b>{diese["saetze"]}</b> Sätze']
    if diese["volumen"]:
        teile.append(f'<b>{tonnen(diese["volumen"])}</b>')
    gesamt = sum(n for _, n in zeilen)
    muskeln = (_muskeln(zeilen) + f'<p class="klein">Sätze je Muskel, ohne Aufwärmen und Cardio. Richtwert: '
               f'{SAETZE_JE_MUSKEL}–20 harte Sätze je Muskel und Woche.</p>') if gesamt else ""
    hervor = next((i for i, w in enumerate(verlauf) if w["montag"] == montag), None)
    werte = [(f'{w["montag"].day}.{w["montag"].month}.', w["volumen"], tonnen(w["volumen"]) if w["volumen"] else "")
             for w in verlauf]
    mit = [w["trainings"] for w in verlauf if w["trainings"]]
    schnitt = (f'<p class="klein">Volumen je Woche (kg × Wdh.). Im Schnitt {kg_text(round(sum(mit) / len(verlauf), 1))} '
               f'Trainings je Woche.</p>') if mit else ""
    diagramm = saeulen(werte, hervor, "Volumen der letzten Wochen")
    return f"""<section class="ueberblick">
<h2>{titel}{flamme}</h2>
<p class="woche-zahlen">{" · ".join(teile)}</p>
{muskeln}{diagramm}{schnitt if diagramm else ''}</section>"""


def bestleistungen(rekorde: list[dict], d: date, heute: date, tage: int) -> str:
    """Die neuen Bestleistungen der letzten Wochen, antippen öffnet die Übung."""
    if not rekorde:
        return ""
    zeilen = ""
    for r in rekorde:
        text = satz_text(r["satz"], r["koerpergewicht"])
        if r["e1rm"] and r["satz"]["wiederholungen"] > 1:
            text += f" · 1RM ≈ {kg_text(round(r['e1rm'], 1))} kg"
        zeilen += (f'<li><a href="/training/uebung/{r["uebung_id"]}?d={d}" data-pop>{sym("stern")}'
                   f'<span class="was"><b>{e(r["name"])}</b><span>{e(text)}</span></span>'
                   f'<time>{e(zeit.datum_text(r["datum"], heute))}</time></a></li>')
    return (f'<section class="ueberblick"><h2>Neue Bestleistungen <span class="klein">letzte {tage // 7} Wochen</span></h2>'
            f'<ul class="rekorde">{zeilen}</ul></section>')
