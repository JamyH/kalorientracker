"""Excel-Dateien (.xlsx) zeilenweise lesen, nur mit der Standardbibliothek.

Eine .xlsx ist ein ZIP mit XML darin. Gelesen wird nur das erste Blatt, Stück für Stück (auch 100 MB XML
passen so in wenig Speicher). Formeln, Formate und Datumswerte interessieren hier nicht: Zahlen kommen als
Text, wie sie in der Datei stehen.
"""
from __future__ import annotations

import re
import zipfile
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _spalte(ref: str) -> int:
    """„A1“ → 0, „AB7“ → 27."""
    nr = 0
    for z in re.match(r"[A-Z]+", ref).group():
        nr = nr * 26 + ord(z) - 64
    return nr - 1


def _texte(zf: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []
    texte = []
    with zf.open("xl/sharedStrings.xml") as f:
        for _, el in ET.iterparse(f):
            if el.tag == _NS + "si":
                texte.append("".join(t.text or "" for t in el.iter(_NS + "t")))
                el.clear()
    return texte


def zeilen(pfad: Path | str) -> Iterator[list[str]]:
    """Jede Zeile des ersten Blatts als Liste von Texten (leere Zellen = "")."""
    with zipfile.ZipFile(pfad) as zf:
        texte = _texte(zf)
        blatt = sorted(n for n in zf.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))[0]
        with zf.open(blatt) as f:
            for _, el in ET.iterparse(f):
                if el.tag != _NS + "row":
                    continue
                zeile: list[str] = []
                for c in el.iter(_NS + "c"):
                    i = _spalte(c.get("r")) if c.get("r") else len(zeile)
                    typ = c.get("t")
                    if typ == "inlineStr":
                        wert = "".join(t.text or "" for t in c.iter(_NS + "t"))
                    else:
                        v = c.find(_NS + "v")
                        wert = v.text if v is not None and v.text is not None else ""
                        if typ == "s" and wert:
                            wert = texte[int(wert)]
                    zeile.extend([""] * (i + 1 - len(zeile)))
                    zeile[i] = wert
                el.clear()
                yield zeile
