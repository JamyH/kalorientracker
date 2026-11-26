"""Eingaben prüfen. `Fehler` trägt einen Text, der so beim Nutzer angezeigt wird."""
from __future__ import annotations

import unicodedata


class Fehler(ValueError):
    pass


PFLICHT = object()


def zahl(wert, feld: str, minimum: float = 0.0, maximum: float = 100000.0, leer=PFLICHT) -> float:
    """Zahl aus einem Formularfeld, Komma oder Punkt. `leer=…` macht das Feld freiwillig."""
    text = str(wert if wert is not None else "").strip().replace(",", ".")
    if not text:
        if leer is PFLICHT:
            raise Fehler(f"{feld} fehlt.")
        return leer
    try:
        z = float(text)
    except ValueError:
        raise Fehler(f"{feld}: „{text}“ ist keine Zahl.") from None
    if not (minimum <= z <= maximum):
        raise Fehler(f"{feld} muss zwischen {minimum:g} und {maximum:g} liegen.")
    return z


def text(wert, feld: str, laenge: int = 80, leer: bool = False) -> str:
    t = " ".join(str(wert or "").split())
    if not t and not leer:
        raise Fehler(f"{feld} fehlt.")
    if len(t) > laenge:
        raise Fehler(f"{feld} ist zu lang (höchstens {laenge} Zeichen).")
    return t


def suchform(t: str) -> str:
    """Klein, ohne Umlaute und Akzente, Satzzeichen als Leerzeichen: „Käse“ und „kase“ treffen sich,
    „H-Milch, 3,5 %“ wird zu „hmilch 3 5“. Bindestriche verbinden („Joghurt-Dip“ ist kein Joghurt)."""
    t = t.lower().replace("ß", "ss").replace("-", "").replace("‑", "")
    zerlegt = unicodedata.normalize("NFKD", t)
    ohne = "".join(z if z.isalnum() else " " for z in zerlegt if not unicodedata.combining(z))
    return " ".join(ohne.split())


# Gängige Wörter, die in den amtlichen BLS-Namen fehlen: erstes Wort des Namens -> zusätzliches Suchwort
SUCHWOERTER = {
    "Hühnerei": "ei", "Speisequark": "quark", "Süßrahmbutter": "butter", "Sauerrahmbutter": "butter",
    "Vollmilch": "milch", "H-Vollmilch": "milch", "Gemüsepaprika": "paprika",
    **dict.fromkeys(
        ("Teigwaren", "Eierteigwaren", "Vollkornteigwaren", "Vollkorneierteigwaren", "Dinkelteigwaren",
         "Dinkeleierteigwaren", "Frischteigwaren", "Eier-Frischteigwaren"), "nudeln"),
}


def suchname(name: str, marke: str = "") -> str:
    """Wonach gesucht wird: Name und Marke in Suchform. Vorne stehen Extra-Wörter, damit die Suche nach dem
    ersten Wort sie gut findet: das Zusammengeschriebene bei „Hafer Flocken“ oder „Hähnchen Brustfilet“ (so
    schreibt der BLS) und gängige Wörter aus `SUCHWOERTER` („Hühnerei roh“ auch unter „ei“)."""
    worte = name.split()
    erstes = worte[0].rstrip(",") if worte else ""
    extra = SUCHWOERTER.get(erstes, "")
    if len(worte) > 1 and worte[1][:1].isupper() and worte[0].isalpha():
        extra += " " + worte[0] + worte[1]
    return suchform(f"{extra} {name} {marke}")
