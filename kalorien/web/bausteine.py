"""Kleine HTML-Helfer, von allen Seiten benutzt. Alles, was vom Nutzer kommt, geht durch `e()`."""
from __future__ import annotations

import html
import math


def e(wert) -> str:
    return html.escape(str(wert if wert is not None else ""), quote=True)


def z(wert: float) -> str:
    """Ganze Zahl mit Tausenderpunkt: 2.150"""
    return f"{round(wert):,}".replace(",", ".")


def g(wert: float) -> str:
    """Gramm: ganze Zahl, unter 10 eine Kommastelle."""
    if wert < 10 and round(wert, 1) != round(wert):
        return f"{wert:.1f}".replace(".", ",")
    return z(wert)


def balken(wert: float, ziel: float, klasse: str = "") -> str:
    """Fortschritt ohne Inline-Stil (die Seite erlaubt keinen)."""
    zu_viel = " zu-viel" if wert > ziel else ""
    return f'<progress class="balken {klasse}{zu_viel}" value="{min(wert, ziel):.0f}" max="{ziel:.0f}"></progress>'


def netto(gegessen: float, sport: float) -> float:
    """Netto-kcal wie bei MyFitnessPal/Yazio: Gegessenes minus geschätzter Sport. Das Ziel bleibt fest."""
    return max(gegessen - (sport or 0), 0.0)


def sport_zeile(gegessen: float, sport: float) -> str:
    """Kleine Erklärung unter der Netto-Zahl, nur an Tagen mit Sport: „1.981 gegessen − 285 Sport“."""
    if not round(sport or 0):
        return ""
    return f'<span class="sport-rechnung">{z(gegessen)} gegessen <span class="sport">− {z(sport)} Sport</span></span>'


_RING_R = 52
_RING_UMFANG = 2 * math.pi * _RING_R


def ring(wert: float, ziel: float | None) -> str:
    """Tagesring als SVG. Farben und Strichstärke stehen in `stil.css`, hier nur die Länge des Bogens
    (als SVG-Attribut, das ist kein Inline-Stil)."""
    anteil = min(wert / ziel, 1) if ziel else 0
    bogen = ""
    if anteil > 0:
        bogen = (
            f'<circle class="wert" cx="60" cy="60" r="{_RING_R}" '
            f'stroke-dasharray="{anteil * _RING_UMFANG:.1f} {_RING_UMFANG:.1f}" transform="rotate(-90 60 60)"/>'
        )
    zu_viel = " zu-viel" if ziel and wert > ziel else ""
    return (
        f'<svg class="ring{zu_viel}" viewBox="0 0 120 120" aria-hidden="true">'
        f'<circle class="spur" cx="60" cy="60" r="{_RING_R}"/>{bogen}</svg>'
    )


# Symbole als Inline-SVG (nichts kommt von fremden Servern). Strich und Farbe setzt `.sym` in `stil.css`.
_SYMBOLE = {
    "links": '<path d="M15 5l-7 7 7 7"/>',
    "rechts": '<path d="M9 5l7 7-7 7"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "tag": '<path d="M4 11h16a8 8 0 0 1-16 0z"/><path d="M9.5 7.5c0-1.6 1.5-1.6 1.5-3.2M14 7.5c0-1.6 1.5-1.6 1.5-3.2"/>',
    "verlauf": '<path d="M5 20V11M12 20V4M19 20v-6"/>',
    "mehr": '<path d="M4 7h9M19 7h1M4 17h1M11 17h9"/><circle cx="16" cy="7" r="2.5"/><circle cx="8" cy="17" r="2.5"/>',
    "freunde": '<circle cx="9" cy="8" r="3.2"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/>'
               '<path d="M15.5 4.9a3.2 3.2 0 0 1 0 6.2M17.5 14.3c2 .8 3.5 3 3.5 5.7"/>',
    "flamme": '<path d="M12 21c-3.6 0-6-2.4-6-5.6 0-3.9 3.5-5.6 3.9-10.4 2.8 1.6 4.4 4.3 4.6 6.6.8-.6 1.3-1.6 1.4-2.7'
              ' 1.4 1.4 2.1 3.4 2.1 5.5 0 3.6-2.4 6.6-6 6.6z"/>',
    "haken": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "kamera": '<path d="M4 8.5h3.2L9 6h6l1.8 2.5H20V19H4z"/><circle cx="12" cy="13.5" r="3.3"/>',
    "training": '<path d="M7 7v10M17 7v10M4 9.5v5M20 9.5v5M7 12h10"/>',
    "barcode":'<path d="M4 6v12M7.5 6v12M10 6v12M14 6v12M16.5 6v12M20 6v12"/>',
    "stern": '<path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z"/>',
}


def sym(name: str) -> str:
    return f'<svg class="sym" viewBox="0 0 24 24" aria-hidden="true">{_SYMBOLE[name]}</svg>'


def kurve(punkte: list[tuple[str, float]], einheit: str, zuletzt: bool = False) -> str:
    """Kleines Liniendiagramm als SVG (ohne Inline-Stil, Farben in `stil.css`): Wert je Tag, links oben das Beste,
    unten erster und letzter Tag. `punkte` = [(Beschriftung, Wert)], ältester zuerst. `zuletzt`: statt des höchsten
    Werts den letzten hervorheben und oben nennen (Körpergewicht, wo „höher“ nicht „besser“ heißt)."""
    if len(punkte) < 2:
        return ""
    breite, hoehe, links, oben, unten = 320, 130, 8, 22, 22
    werte = [w for _, w in punkte]
    tief, hoch = min(werte), max(werte)
    spanne = (hoch - tief) or 1
    x = lambda i: links + i * (breite - 2 * links) / (len(punkte) - 1)  # noqa: E731
    y = lambda w: oben + (hoehe - oben - unten) * (1 - (w - tief) / spanne)  # noqa: E731
    linie = " ".join(f"{x(i):.1f},{y(w):.1f}" for i, w in enumerate(werte))
    best = len(werte) - 1 if zuletzt else len(werte) - 1 - werte[::-1].index(hoch)  # gefüllt (bei Gleichstand der letzte)
    kreise = "".join(f'<circle class="punkt{" best" if i == best else ""}" cx="{x(i):.1f}" cy="{y(w):.1f}" '
                     f'r="{4 if i == best else 3}"/>' for i, w in enumerate(werte))
    zahl_text = lambda w: f"{w:g}".replace(".", ",")  # noqa: E731
    titel = (f'<text class="wert" x="{breite - links}" y="14" text-anchor="end">{zahl_text(werte[-1])} {e(einheit)}</text>'
             if zuletzt else f'<text class="wert" x="{links}" y="14">{zahl_text(hoch)} {e(einheit)}</text>')
    return (
        f'<svg class="kurve" viewBox="0 0 {breite} {hoehe}" role="img" '
        f'aria-label="Verlauf: von {zahl_text(werte[0])} auf {zahl_text(werte[-1])} {e(einheit)}">'
        f'<line class="gitter" x1="{links}" y1="{y(hoch):.1f}" x2="{breite - links}" y2="{y(hoch):.1f}"/>'
        f'<line class="gitter" x1="{links}" y1="{y(tief):.1f}" x2="{breite - links}" y2="{y(tief):.1f}"/>'
        f'<polyline class="linie" points="{linie}"/>{kreise}'
        f'{titel}'
        f'<text class="tag" x="{links}" y="{hoehe - 5}">{e(punkte[0][0])}</text>'
        f'<text class="tag" x="{breite - links}" y="{hoehe - 5}" text-anchor="end">{e(punkte[-1][0])}</text></svg>'
    )


def saeulen(werte: list[tuple[str, float, str]], hervor: int | None = None, titel: str = "") -> str:
    """Säulen als SVG (ohne Inline-Stil): [(Beschriftung unten, Wert, Text über der Säule)], die Säule `hervor`
    in Grün, die anderen neutral. Ohne einen Wert über 0 leer."""
    if not werte or max(w for _, w, _ in werte) <= 0:
        return ""
    breite, hoehe, oben, unten = 320, 116, 18, 20
    feld = breite / len(werte)
    dicke = min(26.0, feld * .62)
    hoch = max(w for _, w, _ in werte)
    teile = [f'<line class="grund" x1="0" y1="{hoehe - unten}" x2="{breite}" y2="{hoehe - unten}"/>']
    for i, (unter, wert, ueber) in enumerate(werte):
        mitte = feld * i + feld / 2
        h = max(2.0, (hoehe - oben - unten) * wert / hoch) if wert > 0 else 0
        klasse = "saeule an" if i == hervor else "saeule"
        if h:
            teile.append(f'<rect class="{klasse}" x="{mitte - dicke / 2:.1f}" y="{hoehe - unten - h:.1f}" '
                         f'width="{dicke:.1f}" height="{h:.1f}" rx="3"/>')
            teile.append(f'<text class="ueber{" an" if i == hervor else ""}" x="{mitte:.1f}" '
                         f'y="{hoehe - unten - h - 5:.1f}" text-anchor="middle">{e(ueber)}</text>')
        teile.append(f'<text class="unter{" an" if i == hervor else ""}" x="{mitte:.1f}" y="{hoehe - 5}" '
                     f'text-anchor="middle">{e(unter)}</text>')
    return (f'<svg class="saeulen" viewBox="0 0 {breite} {hoehe}" role="img" aria-label="{e(titel)}">'
            + "".join(teile) + "</svg>")
