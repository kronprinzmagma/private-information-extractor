"""Vision-Textschicht einbetten (Plan 03-05l, Weg A aus 03-PDF-RECHERCHE V3).

Laeuft mit dem Python der ocrmypdf-Installation (`ablage_verbessern.ocrmypdf_python`), nie in `.venv`; braucht nur
die Standardbibliothek und die Pakete jener Umgebung (pikepdf, fpdf2 ueber ocrmypdf).

    python -I textschicht_ocrmypdf.py ORIGINAL.pdf WOERTER.json ZIEL.pdf [TITEL]

WOERTER.json: je Seite `null` (Seite bleibt) oder eine Liste von Zeilen, je Zeile eine Liste von Woertern
`{"text", "ecken"}`; Ecken wie Vision: Anteile 0 bis 1 der angezeigten Seite (gedrehte MediaBox), Ursprung unten
links. Je Seite mit Woertern: hOCR in angezeigter Lage (1 pt = 10 hOCR-Pixel) -> `HocrParser` und
`Fpdf2PdfRenderer(invisible_text=True)` -> Textseite -> als Form-XObject ueber den unveraenderten Inhalt. Eine alte
unsichtbare Textschicht derselben Seite wird dabei entfernt (die Vorpruefung baut nur Seiten ohne sichtbaren Text);
dass kein Pixel anders wird, prueft der Aufrufer. Alle hOCR-Ebenen muessen da sein: ohne `ocr_carea`, `ocr_par`
und `ocr_line` bleibt die Schicht leer (gemessen, V3).

`HocrParser` und `Fpdf2PdfRenderer` sind interne API von ocrmypdf (gemessen mit 17.14.2).
Meldungen nennen nie Inhalte, nur die Fehlerart.
"""

from __future__ import annotations

import html
import json
import sys
import tempfile
from pathlib import Path

import ocrmypdf
import pikepdf
from ocrmypdf.font import MultiFontManager
from ocrmypdf.fpdf_renderer import Fpdf2PdfRenderer
from ocrmypdf.hocrtransform import HocrParser

PIXEL_JE_PT = 10
SCAN_RES = 72 * PIXEL_JE_PT
MALOPS = {"S", "s", "f", "F", "f*", "B", "B*", "b", "b*", "sh", "Do", "INLINE IMAGE", "BI"}


def geerbt(seite: pikepdf.Object, schluessel: str):
    knoten = seite
    for _ in range(50):
        if schluessel in knoten:
            return knoten[schluessel]
        if "/Parent" not in knoten:
            return None
        knoten = knoten["/Parent"]
    return None


def kasten(werte: list[float], breite: float, hoehe: float) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = werte
    links, oben = max(int(x0 * breite * PIXEL_JE_PT), 0), max(int(y0 * hoehe * PIXEL_JE_PT), 0)
    return links, oben, max(int(round(x1 * breite * PIXEL_JE_PT)), links + 1), \
        max(int(round(y1 * hoehe * PIXEL_JE_PT)), oben + 1)


def umriss(ecken: list[list[float]]) -> list[float]:
    """Achsenparalleler Kasten in Anteilen, Ursprung oben links."""
    xs = [float(x) for x, _y in ecken]
    ys = [1.0 - float(y) for _x, y in ecken]
    return [min(xs), min(ys), max(xs), max(ys)]


def hocr(zeilen: list[list[dict]], breite: float, hoehe: float) -> str:
    def titel(k: tuple[int, int, int, int]) -> str:
        return "bbox {} {} {} {}".format(*k)

    teile = []
    for zeile in zeilen:
        worte = [(w["text"], kasten(umriss(w["ecken"]), breite, hoehe)) for w in zeile if str(w["text"]).strip()]
        if not worte:
            continue
        ganz = (min(k[0] for _t, k in worte), min(k[1] for _t, k in worte),
                max(k[2] for _t, k in worte), max(k[3] for _t, k in worte))
        spans = " ".join(f'<span class="ocrx_word" title="{titel(k)}; x_wconf 90">{html.escape(str(t))}</span>'
                         for t, k in worte)
        teile.append(f'<span class="ocr_line" title="{titel(ganz)}; baseline 0 0">{spans}</span>')
    seite = (0, 0, int(round(breite * PIXEL_JE_PT)), int(round(hoehe * PIXEL_JE_PT)))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<html xmlns="http://www.w3.org/1999/xhtml"><body>'
            f'<div class="ocr_page" title="{titel(seite)}; scan_res {SCAN_RES} {SCAN_RES}">'
            f'<div class="ocr_carea" title="{titel(seite)}"><p class="ocr_par" title="{titel(seite)}">'
            + "\n".join(teile) + "</p></div></div></body></html>")


def nur_unsichtbarer_text(form: pikepdf.Object) -> bool:
    """Ein Form-XObject, das nichts malt und seinen Text unsichtbar setzt (alte OCR-Schicht von ocrmypdf)."""
    try:
        anweisungen = pikepdf.parse_content_stream(form)
    except Exception:  # noqa: BLE001
        return False
    text, unsichtbar = False, False
    for operanden, operator in anweisungen:
        name = str(operator)
        if name in MALOPS:
            return False
        if name == "Tr":
            if int(operanden[0]) not in (3, 7):
                return False
            unsichtbar = True
        text = text or name in ("Tj", "TJ", "'", '"')
    return text and unsichtbar


def ohne_alte_schicht(pdf: pikepdf.Pdf, seite: pikepdf.Page) -> bytes:
    """Der Seiteninhalt ohne Textbloecke (alles Text ist auf diesen Seiten unsichtbar) und ohne alte OCR-Formulare."""
    resourcen = geerbt(seite.obj, "/Resources")
    xobjekte = resourcen.get("/XObject", {}) if resourcen is not None else {}
    bleibt, im_text = [], False
    for operanden, operator in pikepdf.parse_content_stream(seite):
        name = str(operator)
        if name == "BT":
            im_text = True
        elif name == "ET":
            im_text = False
        elif not im_text:
            if name == "Do":
                ziel = xobjekte.get(str(operanden[0]))
                if ziel is not None and ziel.get("/Subtype") == "/Form" and nur_unsichtbarer_text(ziel):
                    continue
            bleibt.append((operanden, operator))
    return pikepdf.unparse_content_stream(bleibt)


def lage(drehung: int, x0: float, y0: float, w: float, h: float) -> tuple[float, ...]:
    """`cm` von der angezeigten Lage in den Benutzerraum (Tabelle V3)."""
    return {0: (1, 0, 0, 1, x0, y0), 90: (0, 1, -1, 0, w + x0, y0), 180: (-1, 0, 0, -1, w + x0, h + y0),
            270: (0, -1, 1, 0, x0, h + y0)}[drehung]


def textseite(zeilen: list[list[dict]], breite: float, hoehe: float, fonts: MultiFontManager, ordner: Path,
              nr: int) -> Path | None:
    quelle, ziel = ordner / f"s{nr}.hocr", ordner / f"s{nr}.pdf"
    quelle.write_text(hocr(zeilen, breite, hoehe), encoding="utf-8")
    seite = HocrParser(quelle).parse()
    Fpdf2PdfRenderer(page=seite, dpi=SCAN_RES, multi_font_manager=fonts, invisible_text=True).render(ziel)
    return ziel


def baue(original: str, woerter: list, ziel: str, titel: str | None) -> None:
    fonts = MultiFontManager(Path(ocrmypdf.__file__).parent / "data")
    with pikepdf.Pdf.open(original) as pdf, tempfile.TemporaryDirectory(dir=Path(ziel).parent) as tmp:
        if len(woerter) != len(pdf.pages):
            raise ValueError("Seitenzahl")
        offen = []                                   # Quellen bis nach dem Speichern offen halten
        for nr, (seite, zeilen) in enumerate(zip(pdf.pages, woerter, strict=True), start=1):
            if not zeilen or not any(zeilen):
                continue
            x0, y0, x1, y1 = [float(v) for v in geerbt(seite.obj, "/MediaBox")]
            x0, x1, y0, y1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
            drehung = int(geerbt(seite.obj, "/Rotate") or 0) % 360
            w, h = x1 - x0, y1 - y0
            breite, hoehe = (h, w) if drehung in (90, 270) else (w, h)
            quelle = pikepdf.Pdf.open(textseite(zeilen, breite, hoehe, fonts, Path(tmp), nr))
            offen.append(quelle)
            form = pdf.copy_foreign(quelle.make_indirect(pikepdf.Page(quelle.pages[0]).as_form_xobject()))
            inhalt = ohne_alte_schicht(pdf, seite)
            if "/Resources" not in seite.obj:
                seite.obj.Resources = pikepdf.Dictionary(geerbt(seite.obj, "/Resources") or {})
            name = seite.add_resource(form, pikepdf.Name.XObject, prefix="OCRVision")
            cm = " ".join(f"{v:.4f}" for v in lage(drehung, x0, y0, w, h))
            seite.obj.Contents = pdf.make_stream(
                b"q\n" + inhalt + f"\nQ\nq {cm} cm {name} Do Q\n".encode("ascii"))
        if titel:
            pdf.docinfo["/Title"] = titel
        # ohne Dekodieren und Neukomprimieren: die Bilddaten bleiben byte-gleich
        pdf.save(ziel, stream_decode_level=pikepdf.StreamDecodeLevel.none, compress_streams=False)
        for q in offen:
            q.close()


def main(argv: list[str]) -> int:
    try:
        original, datei, ziel = argv[:3]
        baue(original, json.loads(Path(datei).read_text(encoding="utf-8")), ziel,
             argv[3] if len(argv) > 3 else None)
    except Exception as exc:  # noqa: BLE001 - nie die Meldung: sie kann Inhalte enthalten
        print(type(exc).__name__, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
