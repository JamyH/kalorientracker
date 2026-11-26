"""HTML des Abschnitts „Gewicht“ im Verlauf: eintragen, Kurve der letzten Wochen und Trend aus Wochenschnitten."""
from __future__ import annotations

from datetime import date

from kalorien.fach.training import kg_text
from kalorien.web.bausteine import kurve


def abschnitt(punkte: list[tuple[date, float]], trend: dict | None, heute: date) -> str:
    heute_kg = next((kg for d, kg in punkte if d == heute), None)
    letztes = punkte[-1][1] if punkte else None
    if trend:
        richtung = "−" if trend["diff"] < 0 else "+"
        wochen = trend["wochen"]
        trend_text = (f'<p class="klein gewicht-trend">Wochenschnitt <b>{kg_text(trend["schnitt"])} kg</b>, '
                      f'{richtung} {kg_text(abs(trend["diff"]))} kg seit {trend["seit"]:%d.%m.} '
                      f'({wochen} {"Woche" if wochen == 1 else "Wochen"})</p>')
    elif punkte:
        trend_text = '<p class="klein gewicht-trend">Trend ab einer Woche mit Einträgen. Am besten morgens wiegen.</p>'
    else:
        trend_text = '<p class="klein gewicht-trend">Noch nichts eingetragen. Am besten morgens nach dem Aufstehen wiegen.</p>'
    diagramm = kurve([(f"{d.day}.{d.month}.", kg) for d, kg in punkte], "kg", zuletzt=True)
    vorschlag = kg_text(heute_kg if heute_kg is not None else letztes) if letztes else ""
    knopf = "Ändern" if heute_kg is not None else "Speichern"
    return f"""<section class="abschnitt gewicht"><h2>Gewicht</h2>
{diagramm}
{trend_text}
<form method="post" action="/koerpergewicht" class="link-zeile">
<input type="hidden" name="d" value="{heute}"><input type="hidden" name="zurueck" value="verlauf">
<input name="kg" inputmode="decimal" value="{vorschlag}" placeholder="kg" aria-label="Gewicht heute in kg" required>
<button type="submit">{knopf}</button></form>
<p class="klein">Heute{f": {kg_text(heute_kg)} kg" if heute_kg is not None else " noch nicht gewogen"}.</p></section>"""


def tag_zeile(kg: float | None, zuletzt: float | None, d: date, heute: date) -> str:
    """Kleine Zeile unten auf der Tagesseite: Gewicht dieses Tages zeigen oder gleich eintragen (nicht für die Zukunft).
    `zuletzt` = letzter Wert davor, als Vorschlag im Feld."""
    if d > heute:
        return ""
    vorschlag = kg_text(kg if kg is not None else zuletzt) if (kg or zuletzt) else ""
    text = f"<b>{kg_text(kg)} kg</b>" if kg is not None else ("Heute noch nicht gewogen" if d == heute
                                                             else "An dem Tag nicht gewogen")
    return f"""<section class="tag-gewicht"><details><summary><span>Gewicht</span><span>{text}</span></summary>
<form method="post" action="/koerpergewicht" class="link-zeile">
<input type="hidden" name="d" value="{d}"><input type="hidden" name="zurueck" value="tag">
<input name="kg" inputmode="decimal" value="{vorschlag}" placeholder="kg" aria-label="Gewicht in kg" required>
<button type="submit">{"Ändern" if kg is not None else "Speichern"}</button></form>
<p class="klein"><a href="/verlauf">Verlauf und Trend</a></p></details></section>"""
