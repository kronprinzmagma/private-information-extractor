"""Datumskandidaten (Plan 03-05s, Task 3): alle Datumsfunde der ersten Seiten als Beobachtung, die Wahl unveraendert.

`datum_nach_regel` muss fuer jede Eingabe denselben Wert liefern wie vorher: verglichen gegen die bestehenden
Datumstests aus `tests/test_lokal_probe.py`, die erfundenen PDFs aus `generate_test_pdfs.py` und eine eingefrorene
Kopie von `_datumsfunde` vor dem Umbau (ac948e2). Nur erfundene Texte.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

import lokal_datum as ld
from tests import test_lokal_probe as tp


# --- eingefrorene Kopie von `_datumsfunde` (ac948e2), nur fuer den Vergleich --------------------------------------

def _alt_datumsfunde(seitentext: str) -> list[ld.Fund]:
    zeilen = ld._zeilen(seitentext)
    funde = []
    for i, zeile in enumerate(zeilen):
        if ld._NIE.search(zeile):
            continue
        davor = zeilen[i - 1] if i else ""
        if ld._NIE.search(davor) and not ld.daten_in(davor):
            continue
        for rang, etikett in enumerate(ld._ETIKETTEN, 1):
            treffer = etikett.search(zeile)
            if not treffer:
                continue
            rest = zeile[treffer.end():]
            daten = ld.daten_in(rest)
            if not daten and not re.search(r"\d", rest) and i + 1 < len(zeilen) \
                    and re.fullmatch(ld.DATUM_ROH, zeilen[i + 1]):
                daten = ld.daten_in(zeilen[i + 1])
            if daten:
                funde.append(ld.Fund(rang, daten[0][0], daten[0][1]))
            break
        if len(ld.daten_in(zeile)) != 1:
            continue
        if m := ld._ORT_DEN.match(zeile):
            funde += [ld.Fund(3, d, genau) for d, genau, _, _ in ld.daten_in(m[1])]
        elif i < ld.KOPF_ZEILEN and (m := ld._ORT_DATUM.match(zeile)):
            funde += [ld.Fund(4, d, genau) for d, genau, _, _ in ld.daten_in(m[1])]
    return funde


def _parameter(funktion) -> list:
    return [m.args[1] for m in funktion.pytestmark if m.name == "parametrize"][0]


BEISPIEL = "\n".join([
    "Talhausen, 31. Januar 2024",
    "Musterfirma AG",
    "Rechnungsdatum 05.02.2024",
    "zahlbar bis 06.03.2024",
    "Ihr Schreiben vom 10.01.2024",
    "Wie besprochen am 12.12.2023 senden wir Ihnen die Rechnung.",
])


def _korpus() -> list:
    seiten: list = [[s] for s, _d in _parameter(tp.test_datum_nach_regel)]
    seiten += [[s] for s, _d in _parameter(tp.test_verlesene_monate_in_daten)]
    seiten += [[(g, e)] for g, e, _d in _parameter(tp.test_bei_widerspruch_gilt_die_lesung_mit_dem_gueltigen_wort)]
    fuell = "\n".join(f"Zeile {i}" for i in range(20))
    seiten += [[f"{fuell}\nMusterdorf, 5.3.2025"], [f"{fuell}\nMusterdorf, den 5.3.2025"],
               ["", "nur Text", "Datum 5.3.2025"], ["Text", "mehr Text", "Datum 5.3.2025"],
               [BEISPIEL], [("Talhausen, 3l. Januar 2024\nDatum 05.02.2024", "Talhausen, 31. Januar 2024")],
               ["Datum\n12.1.2025\nDatum\n12.1.2025"], ["Datum: 1.1.2025 und 2.1.2025"]]
    return seiten


def _pdf_seiten(tmp_path: Path) -> list:
    pypdf = pytest.importorskip("pypdf")
    pytest.importorskip("reportlab")
    skript = Path(__file__).resolve().parent.parent / "generate_test_pdfs.py"
    subprocess.run([sys.executable, str(skript)], cwd=tmp_path, check=True, capture_output=True)
    return [[s.extract_text() or "" for s in pypdf.PdfReader(p).pages]
            for p in sorted((tmp_path / "test-scans").glob("*.pdf"))]


def test_kandidaten_gleichwertig_zur_regel(tmp_path):
    korpus = _korpus() + _pdf_seiten(tmp_path)
    assert len(korpus) > 60
    for seiten in korpus:
        kandidaten = ld.datum_kandidaten(seiten)
        assert ld.datum_nach_regel(seiten) == next((k.wert for k in kandidaten if k.gewaehlt), ""), seiten
        for seite in seiten:
            for text in (seite,) if isinstance(seite, str) else seite:
                assert ld._datumsfunde(text) == _alt_datumsfunde(text), text
    # Erwartungen der bestehenden Tests, unveraendert
    for seite, datum in _parameter(tp.test_datum_nach_regel):
        assert ld.datum_nach_regel([seite]) == datum


def test_kandidaten_mit_ausgeschlossenen_und_freien():
    kandidaten = ld.datum_kandidaten([BEISPIEL])
    assert [(k.wert, k.rang, k.ausgeschlossen, k.gewaehlt) for k in kandidaten] == [
        ("20240131", 4, "", False),
        ("20240205", 1, "", True),
        ("20240306", None, "faellig", False),
        ("20240110", None, "ihr_schreiben", False),
        ("20231212", "frei", "", False),
    ]
    assert [(k.seite, k.zeile, k.lesung) for k in kandidaten] == [
        (1, 0, "gelesen"), (1, 2, "gelesen"), (1, 3, "gelesen"), (1, 4, "gelesen"), (1, 5, "gelesen")]
    daten = [k.als_daten() for k in kandidaten]
    assert set(daten[0]) == {"wert", "rang", "seite", "zeile", "lesung", "genau", "ausgeschlossen", "gewaehlt"}


def test_kandidaten_spanne_kopf_und_nur_erste_seiten():
    # 03-05x: Kopf bis Zeile 28 (G1 `kopf_zeile_15_19`+`_20_29`=3); `kopf` nur neben einer zweiten Ortszeile, sonst
    # Rang 5 (G1 `kopf_einzige_ortszeile`=3)
    fuell = "\n".join(f"Zeile {i}" for i in range(30))
    spanne = ld.datum_kandidaten(["Musterdorf, 01.01.2025 - 31.01.2025"])
    assert {(k.wert, k.ausgeschlossen) for k in spanne} == {("20250101", "spanne"), ("20250131", "spanne")}
    kopf = ld.datum_kandidaten([f"{fuell}\nMusterdorf, 5.3.2025\nBeispielhausen, 6.3.2025"])
    assert [(k.wert, k.ausgeschlossen) for k in kopf] == [("20250305", "kopf"), ("20250306", "kopf")]
    hinten = ld.datum_kandidaten(["Datum 1.1.2025", "Text", "Datum 5.3.2025"])
    assert [(k.wert, k.seite) for k in hinten] == [("20250101", 1)]           # Seite 3 liegt hinter DATUM_SEITEN
    zwei = ld.datum_kandidaten(["Datum\n12.1.2025"])
    assert [(k.wert, k.rang, k.zeile) for k in zwei] == [("20250112", 2, 1)]  # Wert unter der Beschriftung: einmal


def test_kandidaten_je_lesung():
    gelesen = "Talhausen, 3l. Januar 2024\nDatum 05.02.2024"
    pdf = "Talhausen, 31. Januar 2024"
    kandidaten = ld.datum_kandidaten([(gelesen, pdf)])
    assert [(k.wert, k.lesung, k.rang) for k in kandidaten] == [
        ("20240205", "gelesen", 2), ("20240131", "pdftext", 4)]
    assert [k.gewaehlt for k in kandidaten] == [True, False]
    assert ld.datum_seiten([(gelesen, pdf), "", "x", "y"]) == [1, 3]


GS_UND_OCR = all(__import__("shutil").which(w) for w in ("gs", "tesseract"))


@pytest.mark.skipif(not GS_UND_OCR, reason="Ghostscript und Tesseract fehlen (Pflicht lokal)")
def test_gestuetzt_von_messung(tmp_path, capsys):
    """Anteil der Dokumente, deren Datum zwei Leser stuetzen, an den 20 erfundenen PDFs: Tesseract echt (170 dpi),
    Vision als Attrappe aus dem eingebetteten Text (das Programm laeuft nicht in der Sandbox). Zahl ins SUMMARY."""
    from PIL import Image, ImageOps
    from pypdf import PdfReader

    import ablage_benennen as ab
    import ablage_ereignisse as ae
    import lokal_aufbereiten as auf
    import lokal_leser as ll

    bereich = tmp_path / "bereich"
    mit_datum = zwei = 0
    for i, pdf_ in enumerate(_pdf_dateien(tmp_path)):
        sha = f"{i:064x}"
        texte = [s.extract_text() or "" for s in PdfReader(pdf_).pages]
        ordner = tmp_path / f"r{i}"
        ordner.mkdir()
        ereignisse = [{"id": f"x{i}", "ns": 0, "art": "exemplar_neu",
                       "daten": {"exemplar": f"e{i}", "sha256": sha, "pfad": pdf_.name}}]
        for nr, bild in enumerate(auf.rendere(pdf_, ordner, auf.DPI), 1):
            with Image.open(bild) as roh:
                ocr = auf.lies_bild(ImageOps.grayscale(roh.convert("RGB")))
            vision = ll.Lesung("vision", "attrappe", auf.DPI, "", 0, 1, 1, tuple(
                ll.Zeile(z, (0, 0, 1, 1), 1.0) for z in texte[nr - 1].splitlines() if z.strip()), "zeile")
            for j, lesung in enumerate((ll.lesung_aus_tsv(ocr.tsv, dpi=auf.DPI), vision)):
                daten = ll.lege_ab(bereich, sha, nr, lesung, "aufbereiten", j == 0, melden=False)
                ereignisse.append({"id": f"r{i}-{nr}-{j}", "ns": 0, "art": "rohlesung", "daten": daten})
        kandidaten = [k.als_daten() for k in ld.datum_kandidaten(texte)]
        if not kandidaten:
            continue
        mit_datum += 1
        stuetze = ab.gestuetzt_von(ae.Sicht(ereignisse), bereich, f"e{i}", kandidaten, {})
        zwei += any(len(v) >= 2 for v in stuetze.values())
    with capsys.disabled():
        print(f"\nGestuetzt-Messung: pdfs=20 mit_datum={mit_datum} zwei_leser={zwei}")
    assert mit_datum >= 10 and zwei >= 1


def _pdf_dateien(tmp_path: Path) -> list[Path]:
    pytest.importorskip("reportlab")
    skript = Path(__file__).resolve().parent.parent / "generate_test_pdfs.py"
    subprocess.run([sys.executable, str(skript)], cwd=tmp_path, check=True, capture_output=True)
    return sorted((tmp_path / "test-scans").glob("*.pdf"))


# --- 03-05p: Ausschluesse, die das Briefdatum verwarfen (Fehlbilder aus erfundenen Vorlagen und Verschlechterung) --

KOPF = "Steueramt Talhausen\nAmtsweg 3, 9999 Talhausen | www.talhausen.example"
FUELL = "\n".join(f"Textzeile {i} ohne Angabe" for i in range(16))
FUELL_LANG = "\n".join(f"Textzeile {i} ohne Angabe" for i in range(30))       # 03-05x: hinter KOPF_ZEILEN = 29


def test_tabellenkopf_ist_keine_beschriftung():
    """«Datum  Buchungstext  Betrag» ist ein Spaltenkopf, der Wert darunter eine Buchung, kein Dokumentdatum."""
    auszug = "Periode: 01.09.2025 – 30.09.2025\nDatum       Buchungstext       Betrag\n03.09.2025\nLohn\nCHF 5.00"
    assert ld.datum_nach_regel([auszug]) == ""
    beschriftet = "Auszugsnummer: 12  |  Datum: 31.12.2025\nDatum       Text       Betrag      Saldo\n01.12.2025"
    assert ld.datum_nach_regel([beschriftet]) == "20251231"
    assert ld.datum_nach_regel(["Datum\n12.1.2025"]) == "20250112"           # Beschriftung allein bleibt
    assert ld.datum_nach_regel(["Datum:\n12.1.2025"]) == "20250112"


def test_zeitraum_darueber_sperrt_briefdatum_nicht():
    """Nur eine reine Beschriftung ohne Ziffern («Zahlbar bis») gilt fuer das Datum darunter."""
    assert ld.datum_nach_regel(["Behandlungsperiode: Oktober 2025\nTalhausen, 5. November 2025"]) == "20251105"
    assert ld.datum_nach_regel(["Zahlbar bis\nDatum 11.02.2025"]) == ""
    assert ld.datum_nach_regel(["Zahlbar bis:\nTalhausen, 5. November 2025"]) == ""


def test_ortszeile_hinter_dem_kopf_mit_ort_aus_dem_briefkopf():
    """Texterkennung liest die rechte Spalte nach der linken: «Ort, Datum» landet hinter dem Kopf. Steht der Ort im
    Briefkopf, gilt die Zeile mit dem tiefsten Rang 5; sonst bleibt sie ausgeschlossen (`kopf`). 03-05x: hinter
    Zeile 28 (G1 `kopf_zeile_15_19`+`_20_29`=3, vorher 15); ohne Ort im Kopf `kopf` nur neben einer zweiten
    Ortszeile, sonst Rang 5 (G1 `kopf_einzige_ortszeile`=3)."""
    text = f"{KOPF}\n{FUELL_LANG}\nZahlbar bis: 31.01.2026\nTalhausen, 3. Dezember 2025"
    assert ld.datum_nach_regel([text]) == "20251203"
    gewaehlt = [k for k in ld.datum_kandidaten([text]) if k.gewaehlt]
    assert [(k.wert, k.rang) for k in gewaehlt] == [("20251203", 5)]
    fremd = f"{KOPF}\n{FUELL_LANG}\nMusterdorf, 3. Dezember 2025\nBeispielhausen, 4. Dezember 2025"  # nicht im Kopf
    assert ld.datum_nach_regel([fremd]) == ""
    assert [k.ausgeschlossen for k in ld.datum_kandidaten([fremd])] == ["kopf", "kopf"]
    beschriftet = f"{KOPF}\nRechnungsdatum 05.02.2024\n{FUELL_LANG}\nTalhausen, 3. Dezember 2025"
    assert ld.datum_nach_regel([beschriftet]) == "20240205"                   # Rang 1 geht vor


def test_ortszeile_am_zeilenende():
    """Zwei Spalten auf einer Zeile gelesen: «Empfaenger Ort, Datum». Ort aus dem Kopf → Rang 5, sonst frei."""
    text = f"{KOPF}\nEltern von Laura Muster Talhausen, 20. August 2025\nZahlbar bis: 15.09.2025"
    assert ld.datum_nach_regel([text]) == "20250820"
    fremd = f"{KOPF}\nWir trafen Herrn Muster in Musterdorf, 20. August 2025\nZahlbar bis: 15.09.2025"
    assert ld.datum_nach_regel([fremd]) == ""


def test_ausschluesse_bleiben_fuer_frist_geburt_gueltigkeit():
    """Fälligkeits-, Geburts- und Gültigkeitsdaten werden auch mit Ort aus dem Kopf nie gewaehlt."""
    for zeile in ("Zahlbar bis Talhausen, 31.01.2026", "geboren in Talhausen, 3. April 1980",
                  "Gültig bis Talhausen, 31.12.2026", "Ihr Schreiben aus Talhausen, 2.2.2025",
                  "Gültigkeitsdauer: 01.01.2026 – 31.12.2026"):
        assert ld.datum_nach_regel([f"{KOPF}\n{FUELL}\n{zeile}"]) == "", zeile


def test_tag_mit_komma_vor_monatswort():
    """Texterkennung liest den Punkt nach dem Tag als Komma («15, Oktober 2025»); nur vor einem Monatswort."""
    assert ld.datum_nach_regel(["Talhausen, 15, Oktober 2025"]) == "20251015"
    assert [d[0] for d in ld.daten_in("am 3, Juli 2025")] == ["20250703"]
    assert ld.daten_in("Posten 15, 10.2025") == []
    assert ld.datum_nach_regel(["Zahlbar bis: 15, Oktober 2025"]) == ""


def test_briefdatum_allein_im_kopf():
    """Ein ausgeschriebenes Datum allein auf einer Kopfzeile (Ort fehlt oder ging verloren) gilt mit Rang 5; ein
    Zahlendatum allein (Tabellenzeile eines Auszugs) bleibt frei, ebenso eines hinter dem Kopf."""
    assert ld.datum_nach_regel([f"{KOPF}\n15. November 2025\nZahlbar bis: 15.12.2025"]) == "20251115"
    assert ld.datum_nach_regel([f"{KOPF}\n, 1. Oktober 2025"]) == "20251001"
    assert ld.datum_nach_regel([f"{KOPF}\nDatum Text Betrag\n03.09.2025\nLohn"]) == ""
    assert ld.datum_nach_regel([f"{KOPF}\n{FUELL}\n15. November 2025"]) == ""
    assert ld.datum_nach_regel([f"{KOPF}\nDatum: 01.11.2025\n15. November 2025"]) == "20251101"   # Rang 2 vor 5
