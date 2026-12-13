"""Vision-Textschicht (Plan 03-05l): die beste Lesung als unsichtbarer Text ueber dem unveraenderten Bild.

Nur erfundene Seiten. Vision laeuft nie: eine Attrappe legt `.vision.json` mit Wortboxen ab (aus der bekannten
Geometrie der erfundenen Seite gerechnet). Ohne ocrmypdf-Umgebung uebersprungen.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader

import ablage_bildpruefung as bp
import ablage_verbessern as av
from tests import test_ablage_verbessern as tv
from tests.test_ablage_bildpruefung import seite as blatt
from tests.test_ablage_verbessern import (BANK, DIGITAL, FOTO_ECKEN, SCAN, WOERTER, ZEILE, _befehle,
                                          _drehungen, _lauf, _misch_pdf, _ocrmypdf, _protokoll, _sha, _text,
                                          aufbereitet, benenne, digital_pdf, foto_seite, jpeg_pdf, mit_werkzeugen,
                                          scan_pdf, seitenbild)

vort = tv.vort

mit_ocrmypdf_python = pytest.mark.skipif(av.ocrmypdf_python() is None, reason="ocrmypdf-Umgebung fehlt")


def vision_json(zeilen: list[str], breite: int = 1240, hoehe: int = 1754, woerter: bool = True) -> dict:
    """Wie das Vision-Programm fuer `seitenbild(zeilen)`: Zeilen und Woerter, normiert, Ursprung unten links."""
    zeichne = ImageDraw.Draw(seitenbild())
    schrift = ImageFont.load_default(size=44)

    def ecken(x0, y0, x1, y1):
        u0, u1, v0, v1 = x0 / breite, x1 / breite, 1 - y0 / hoehe, 1 - y1 / hoehe
        return [[u0, v0], [u1, v0], [u1, v1], [u0, v1]]

    aus = []
    for i, zeile in enumerate(zeilen):
        x, y = 110, 160 + i * 100
        eintrag = {"text": zeile, "konfidenz": 1.0, "ecken": ecken(*zeichne.textbbox((x, y), zeile, font=schrift))}
        if woerter:
            teile, vorne = [], ""
            for wort in zeile.split():
                links = zeichne.textlength(vorne, font=schrift)
                kasten = zeichne.textbbox((x + links, y), wort, font=schrift)
                teile.append({"text": wort, "ecken": ecken(*kasten)})
                vorne += wort + " "
            eintrag["woerter"] = teile
        aus.append(eintrag)
    return {"seite": 1, "breite": breite, "hoehe": hoehe, "zeilen": aus}


class Attrappe:
    """Ersetzt `av.vision_lesen`: schreibt je Bild ohne Ergebnis die vorgegebene Lesung."""

    def __init__(self, daten: dict | None = None, gibt_es: bool = True):
        self.daten, self.gibt_es, self.bilder = daten or vision_json(WOERTER), gibt_es, []

    def __call__(self, bereich: Path, bilder: list[Path]) -> bool:
        if not self.gibt_es:
            return False
        for bild in bilder:
            self.bilder.append(bild.name)
            ziel = auf_ergebnis(bild)
            if not ziel.exists():
                ziel.write_text(json.dumps({**self.daten, "seite": int(bild.stem.rsplit("-", 1)[1])}),
                                encoding="utf-8")
        return True


def auf_ergebnis(bild: Path) -> Path:
    return bild.with_name(bild.stem + ".vision.json")


def schlechter_bauer(alt: Path, bau: Path, titel, begradigen: bool = False, **mehr) -> Path:
    """Tesseract-Attrappe, die nichts liest: die Kopie hat keine bessere Textschicht."""
    ziel = bau / "gebaut.pdf"
    shutil.copyfile(alt, ziel)
    return ziel


def zeilen_von(pfad: Path) -> list[str]:
    return [z.strip() for z in _text(pfad).splitlines() if z.strip()]


# --- Task 1: Tracer ------------------------------------------------------------------------------------------------

@mit_werkzeugen
@mit_ocrmypdf_python
def test_tracer_vision_schicht_pixelgleich(vort, monkeypatch):
    alt = scan_pdf(vort.wurzel / SCAN, [seitenbild(WOERTER)], vort.tmp)
    monkeypatch.setattr(av, "vision_lesen", Attrappe())
    zahlen, angewendet = _lauf(vort, schlechter_bauer)
    assert zahlen["ersetzen"] == 1 and angewendet["angewendet"] == 1, zahlen
    assert zahlen["lesung_vision"] == 1
    neu = vort.wurzel / SCAN
    assert neu.read_bytes() != alt
    p = _protokoll(vort)
    assert p["lesung"] == "vision"
    assert all(s["max_abweichung"] <= av.PIXEL_TOLERANZ and s["gleichwertig"] for s in p["seiten"])
    assert av.qpdf_check(neu, vort.tmp) == 0
    assert "4711" in _text(neu)


@mit_werkzeugen
@mit_ocrmypdf_python
def test_woerter_in_lesereihenfolge(tmp_path):
    pdf = tmp_path / "s.pdf"
    scan_pdf(pdf, [seitenbild(WOERTER)], tmp_path)
    bau = tmp_path / "bau"
    bau.mkdir()
    woerter = [av.auf.woerter_aus_daten(vision_json(WOERTER))]
    neu = av.vision_kandidat(pdf, bau, woerter)
    gelesen = " ".join(zeilen_von(neu)).split()
    assert gelesen == " ".join(WOERTER).split()
    assert av.qpdf_check(neu, bau) == 0
    a, b = av.rendere(pdf, tmp_path / "a", av.GLEICHWERTIG_DPI), av.rendere(neu, tmp_path / "b", av.GLEICHWERTIG_DPI)
    assert av._max_abweichung(a[0], b[0]) == 0


@mit_werkzeugen
@mit_ocrmypdf_python
@pytest.mark.parametrize("drehung", [0, 90, 180, 270])
def test_woerter_an_der_richtigen_stelle_auch_gedreht(tmp_path, drehung):
    """Koordinaten nach V3: die angezeigte Lage (gedrehte MediaBox) gilt; der Text steht dort, wo das Wort ist."""
    pdf = tmp_path / "s.pdf"
    scan_pdf(pdf, [seitenbild(WOERTER)], tmp_path)
    if drehung:
        from pypdf import PdfReader, PdfWriter
        w = PdfWriter(clone_from=PdfReader(str(pdf)))
        w.pages[0].rotate(drehung)
        gedreht = tmp_path / "g.pdf"
        with open(gedreht, "wb") as f:
            w.write(f)
        pdf = gedreht
    bau = tmp_path / "bau"
    bau.mkdir()
    # Die Attrappe liest die angezeigte Seite: ein Wort oben links im angezeigten Bild
    breite, hoehe = (1754, 1240) if drehung in (90, 270) else (1240, 1754)
    wort = [[{"text": "Ankerwort", "ecken": [[0.1, 0.9], [0.3, 0.9], [0.3, 0.85], [0.1, 0.85]]}]]
    neu = av.vision_kandidat(pdf, bau, [wort])
    if not shutil.which("pdftotext"):
        pytest.skip("pdftotext fehlt")
    import re
    import subprocess
    aus = subprocess.run(["pdftotext", "-bbox", str(neu), "-"], capture_output=True, check=True).stdout.decode()
    # `<page>` nennt die ungedrehte MediaBox, die Woerter stehen in der angezeigten Lage (gemessen)
    wb, wh = (841.89, 595.28) if breite > hoehe else (595.28, 841.89)
    x0, y0, x1 = re.search(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)"[^>]*>Ankerwort<', aus).groups()
    assert abs(float(x0) / wb - 0.1) < 0.02 and abs(float(x1) / wb - 0.3) < 0.02
    assert abs(float(y0) / wh - 0.1) < 0.04, aus


@mit_werkzeugen
@mit_ocrmypdf_python
def test_alte_unsichtbare_schicht_wird_ersetzt(tmp_path):
    """Hat die Seite schon unsichtbaren Text, steht er nach dem Bau nicht doppelt da."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    bild = tmp_path / "b.png"
    seitenbild(WOERTER).save(bild)
    pdf = tmp_path / "s.pdf"
    c = canvas.Canvas(str(pdf), pagesize=A4)
    c.drawImage(str(bild), 0, 0, *A4)
    t = c.beginText(72, 700)
    t.setTextRenderMode(3)
    t.textLine("Alttext Zzyzx")
    c.drawText(t)
    c.showPage()
    c.save()
    bau = tmp_path / "bau"
    bau.mkdir()
    neu = av.vision_kandidat(pdf, bau, [av.auf.woerter_aus_daten(vision_json(WOERTER))])
    assert "Zzyzx" not in _text(neu) and "4711" in _text(neu)


@mit_werkzeugen
@mit_ocrmypdf_python
def test_vision_gewinnt_bei_besserer_lesung(vort, monkeypatch):
    """Tesseract-Attrappe mit duenner, schlechter Schicht; Vision liest alles."""
    scan_pdf(vort.wurzel / SCAN, [seitenbild(WOERTER)], vort.tmp)
    monkeypatch.setattr(av, "vision_lesen", Attrappe())

    def bauer(alt: Path, bau: Path, titel, begradigen: bool = False, **mehr) -> Path:
        zeilen = ["Rechnung xq~ |l1 zz#"]
        return av.vision_kandidat(alt, bau, [av.auf.woerter_aus_daten(vision_json(zeilen))])
    zahlen, _ = _lauf(vort, bauer)
    assert zahlen["ersetzen"] == 1 and zahlen["lesung_vision"] == 1, zahlen
    p = _protokoll(vort)
    assert p["lesung"] == "vision"
    (m,) = p["lesungen"]["vision"]["masse"]
    (t,) = p["lesungen"]["tesseract"]["masse"]
    assert m["guete"] > t["guete"] and m["woerter"] > t["woerter"]


@mit_werkzeugen
@mit_ocrmypdf_python
def test_hocr_ohne_zeilen_bleibt_leer(tmp_path):
    """Stolperstein aus V3: ohne `ocr_line` uebergeht der Renderer die Woerter. Das Hilfsskript baut darum immer
    alle Ebenen; dieser Test haelt den Stolperstein an der ocrmypdf-Version fest."""
    import subprocess
    hocr = tmp_path / "x.hocr"
    hocr.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<html><body><div class="ocr_page" '
                    'title="bbox 0 0 5950 8420; scan_res 720 720"><span class="ocrx_word" '
                    'title="bbox 600 600 1600 800">Wort</span></div></body></html>', encoding="utf-8")
    ziel = tmp_path / "x.pdf"
    skript = ("import sys\nfrom pathlib import Path\nimport ocrmypdf\n"
              "from ocrmypdf.hocrtransform import HocrParser\nfrom ocrmypdf.fpdf_renderer import Fpdf2PdfRenderer\n"
              "from ocrmypdf.font import MultiFontManager\n"
              "seite = HocrParser(sys.argv[1]).parse()\n"
              "Fpdf2PdfRenderer(page=seite, dpi=720, multi_font_manager=MultiFontManager("
              "Path(ocrmypdf.__file__).parent / 'data'), invisible_text=True).render(Path(sys.argv[2]))\n")
    subprocess.run([av.ocrmypdf_python(), "-I", "-c", skript, str(hocr), str(ziel)], check=True, capture_output=True)
    assert not _text(ziel).strip()
    quelltext = Path(av.HILFSSKRIPT).read_text(encoding="utf-8")
    for ebene in ("ocr_page", "ocr_carea", "ocr_par", "ocr_line", "ocrx_word"):
        assert ebene in quelltext


# --- Task 2: Wahlregeln und Rueckfall ------------------------------------------------------------------------------

def _kandidat(lesung: str, masse: list[tuple[str, float, int]], grund: str | None = None) -> dict:
    return {"lesung": lesung, "grund": grund,
            "masse": [{"seite": i, "urteil": u, "guete": g, "woerter": n}
                      for i, (u, g, n) in enumerate(masse, 1)]}


ORIGINAL = [{"seite": 1, "urteil": "keine", "guete": -10.0, "woerter": 0},
            {"seite": 2, "urteil": "brauchbar", "guete": 0.2, "woerter": 20}]


def _wahl(t: dict, v: dict) -> str:
    gewaehlt, _p = av.waehle_lesung(ORIGINAL, [t, v])
    return gewaehlt["lesung"] if gewaehlt else "original"


def test_wahl_gleichstand_tesseract():
    masse = [("sauber", 1.0, 50), ("sauber", 1.0, 50)]
    assert _wahl(_kandidat("tesseract", masse), _kandidat("vision", masse)) == "tesseract"
    knapp = [("sauber", 1.02, 50), ("sauber", 1.0, 50)]
    assert _wahl(_kandidat("tesseract", masse), _kandidat("vision", knapp)) == "tesseract"


def test_wahl_bessere_summe_gewinnt():
    t = _kandidat("tesseract", [("brauchbar", 0.2, 50), ("sauber", 1.0, 50)])
    v = _kandidat("vision", [("sauber", 1.2, 52), ("sauber", 1.0, 50)])
    assert _wahl(t, v) == "vision"


def test_wahl_keine_seite_schlechter():
    t = _kandidat("tesseract", [("brauchbar", 0.2, 50), ("brauchbar", 0.3, 50)])
    v = _kandidat("vision", [("sauber", 1.9, 50), ("schlecht", -0.1, 50)])      # Seite 2 unter dem Original
    assert _wahl(t, v) == "tesseract"
    t_scheitert = _kandidat("tesseract", [("brauchbar", 0.2, 50), ("brauchbar", 0.3, 50)], "pixel")
    assert _wahl(t_scheitert, v) == "original"


def test_wahl_nur_einer_besteht():
    masse = [("sauber", 1.0, 50), ("sauber", 1.0, 50)]
    assert _wahl(_kandidat("tesseract", masse, "pixel"), _kandidat("vision", masse)) == "vision"
    assert _wahl(_kandidat("tesseract", masse), _kandidat("vision", masse, "pixel")) == "tesseract"
    assert _wahl(_kandidat("tesseract", masse, "pixel"), _kandidat("vision", masse, "pixel")) == "original"


def test_wahl_viel_weniger_text_verliert():
    """Wenige gute Woerter schlagen nie eine volle Lesung (wie `lokal_aufbereiten.besser`)."""
    wenig = _kandidat("tesseract", [("sauber", 1.9, 6), ("sauber", 1.9, 6)])
    voll = _kandidat("vision", [("sauber", 1.0, 60), ("sauber", 1.0, 60)])
    assert _wahl(wenig, voll) == "vision"
    assert _wahl(_kandidat("tesseract", [("sauber", 1.0, 60)] * 2), _kandidat("vision", [("sauber", 1.9, 6)] * 2)) \
        == "tesseract"


@mit_werkzeugen
@pytest.mark.parametrize("fall", ["ohne_woerter", "ohne_programm", "ohne_api"])
def test_rueckfall_ohne_vision(vort, monkeypatch, fall):
    scan_pdf(vort.wurzel / SCAN, [seitenbild(WOERTER)], vort.tmp)
    if fall == "ohne_woerter":
        monkeypatch.setattr(av, "vision_lesen", Attrappe(vision_json(WOERTER, woerter=False)))
    elif fall == "ohne_programm":
        monkeypatch.setattr(av, "vision_lesen", Attrappe(gibt_es=False))
    else:
        monkeypatch.setattr(av, "vision_lesen", Attrappe())
        monkeypatch.setattr(av, "ocrmypdf_python", lambda: None)
    zahlen, angewendet = _lauf(vort)
    assert zahlen["ersetzen"] == 1 and angewendet["angewendet"] == 1, zahlen
    assert zahlen["vision_nicht_verfuegbar"] == 1 and zahlen["lesung_tesseract"] == 1
    p = _protokoll(vort)
    assert p["lesung"] == "tesseract" and p["lesungen"]["vision"]["grund"]


def test_vision_lesen_ohne_programm_ist_kein_abbruch(tmp_path, monkeypatch):
    monkeypatch.setattr(av.auf, "ARBEIT_ABLAGE", tmp_path)
    bereich = tmp_path / ("0" * 16)
    (bereich / "seiten").mkdir(parents=True)
    bild = bereich / "seiten" / ("a" * 64 + "-1.jpg")
    seitenbild(WOERTER).save(bild)
    monkeypatch.setattr(av.auf, "VISION_ABLAGE", str(tmp_path / "gibtsnicht-{kennung}"))
    assert av.vision_lesen(bereich, [bild]) is False


@mit_werkzeugen
@mit_ocrmypdf_python
def test_probe_zeigt_lesung_nur_zahlen_am_bildschirm(vort, monkeypatch, capsys):
    scan_pdf(vort.wurzel / SCAN, [seitenbild(WOERTER)], vort.tmp)
    benenne(vort)
    monkeypatch.setattr(av, "vision_lesen", Attrappe())
    assert vort.main("messen-verbessern", str(vort.wurzel), "--ordner", BANK) == 0
    ausgabe = capsys.readouterr().out
    assert "Musterfirma" not in ausgabe and "scan_0001" not in ausgabe
    assert "lesung_vision=" in ausgabe
    seite = (vort.bereich / "verbessern-probe.html").read_text(encoding="utf-8")
    assert "Lesung: " in seite and "tesseract" in seite and "vision" in seite and "Sauvola: " in seite


# --- Programm: Wortboxen ---------------------------------------------------------------------------------------------

def test_vision_programm_schreibt_woerter():
    quelltext = (Path(av.__file__).parent / "werkzeuge" / "vision_ocr.m").read_text(encoding="utf-8")
    assert '@"woerter"' in quelltext and quelltext.count("boundingBoxForRange") >= 2
    for bleibt in ('@"text"', '@"konfidenz"', '@"ecken"', '@"zeilen"', "O_EXCL", "0600"):
        assert bleibt in quelltext, bleibt


def test_lese_vision_mit_und_ohne_woerter(tmp_path):
    mit, ohne = tmp_path / "a.vision.json", tmp_path / "b.vision.json"
    mit.write_text(json.dumps(vision_json(WOERTER)), encoding="utf-8")
    ohne.write_text(json.dumps(vision_json(WOERTER, woerter=False)), encoding="utf-8")
    a, b = av.auf.lese_vision(mit), av.auf.lese_vision(ohne)
    assert a == b and a is not None and "4711" in a.ocr.text
    woerter = av.auf.woerter_aus(mit)
    assert [w["text"] for w in woerter[0]] == WOERTER[0].split()
    assert av.auf.woerter_aus(ohne) is None
    leer = tmp_path / "c.vision.json"
    leer.write_text(json.dumps({"seite": 1, "breite": 10, "hoehe": 10, "zeilen": []}), encoding="utf-8")
    assert av.auf.woerter_aus(leer) == []
    leer.write_text("", encoding="utf-8")
    assert av.auf.woerter_aus(leer) is None


# --- Task 3: Sauvola nur beim Lesen von Fotos --------------------------------------------------------------------

def _seiteninfo(jpeg: int = 1, bilder: int = 1, ein_bit: int = 0) -> dict:
    return {"bilder": bilder, "jpeg_bilder": jpeg, "ein_bit": ein_bit}


def test_ist_foto():
    assert av.ist_foto({"seiten": [_seiteninfo(), _seiteninfo()]}) is True
    assert av.ist_foto({"seiten": [_seiteninfo(), _seiteninfo(jpeg=0, bilder=0)]}) is True    # leere Seite
    assert av.ist_foto({"seiten": [_seiteninfo(jpeg=0, ein_bit=1)]}) is False                 # CCITT/JBIG2
    assert av.ist_foto({"seiten": [_seiteninfo(), _seiteninfo(jpeg=0)]}) is False             # gemischt
    assert av.ist_foto({"seiten": []}) is False and av.ist_foto(None) is False


@mit_werkzeugen
def test_ist_foto_aus_der_analyse(tmp_path):
    jpeg, png = tmp_path / "j.pdf", tmp_path / "p.pdf"
    jpeg_pdf(jpeg, [seitenbild(WOERTER)], tmp_path)
    scan_pdf(png, [seitenbild(WOERTER).point(lambda v: 255 if v > 128 else 0).convert("1")], tmp_path)
    assert av.ist_foto(av.analysiere(jpeg)) is True
    assert av.ist_foto(av.analysiere(png)) is False
    assert av.auf.foto_seiten(jpeg) == {1} and av.auf.foto_seiten(png) == set()


def test_aufbereiten_sauvola_nur_fuer_fotos_und_nur_wenn_besser(monkeypatch):
    befehle: list[list[str]] = []

    class Lauf:
        returncode, stdout = 0, b""

    monkeypatch.setattr(av.auf, "_werkzeug", lambda name: name)
    monkeypatch.setattr(av.auf.subprocess, "run", lambda befehl, **k: befehle.append(befehl) or Lauf())
    av.auf.lies_bild(seitenbild(WOERTER), sauvola=True)
    av.auf.lies_bild(seitenbild(WOERTER))
    assert "thresholding_method=2" in befehle[0] and befehle[0][-1] == "tsv"
    assert "thresholding_method=2" not in befehle[1]

    gut = " ".join(WOERTER * 3)
    schlecht = "xq |l1 zz# Rechnung"

    def lesung(text: str) -> av.auf.Ocr:
        n = len(text.split())
        return av.auf.Ocr(text, sicher=n, quer=n, kandidaten=n, konfidenz=(1.0, 1.0))

    def lies(sauvola_text: str, normal_text: str):
        gerufen: list[bool] = []

        def ersatz(grau, sauvola: bool = False):
            gerufen.append(sauvola)
            return lesung(sauvola_text if sauvola else normal_text)
        monkeypatch.setattr(av.auf, "lies_bild", ersatz)
        return gerufen

    gerufen = lies(gut, schlecht)
    seite = av.auf.bereite_seite(seitenbild(WOERTER), 1, foto=True)
    assert True in gerufen and seite.text == gut and seite.werte["sauvola"] is True
    gerufen = lies(schlecht, gut)
    seite = av.auf.bereite_seite(seitenbild(WOERTER), 1, foto=True)
    assert True in gerufen and seite.text == gut and not seite.werte.get("sauvola")
    gerufen = lies(gut, schlecht)
    seite = av.auf.bereite_seite(seitenbild(WOERTER), 1, foto=False)
    assert True not in gerufen and seite.text == schlecht


@mit_werkzeugen
@pytest.mark.parametrize("foto", [True, False])
def test_baue_sauvola_fuer_fotos(vort, monkeypatch, foto):
    bild = seitenbild(WOERTER)
    if foto:
        jpeg_pdf(vort.wurzel / SCAN, [bild], vort.tmp)
    else:
        scan_pdf(vort.wurzel / SCAN, [bild.point(lambda v: 255 if v > 128 else 0).convert("1")], vort.tmp)
    befehle = _befehle(monkeypatch)
    zahlen, _ = _lauf(vort)
    ocr = _ocrmypdf(befehle)
    assert ocr and all(("sauvola" in b) is foto for b in ocr if "--redo-ocr" in b or "--force-ocr" in b), ocr
    assert zahlen["ersetzen"] == 1
    assert _protokoll(vort)["sauvola"] is foto


def _bildpunkte(pdf: Path) -> list[bytes]:
    return [s.images[0].image.tobytes() for s in PdfReader(str(pdf)).pages]


@mit_werkzeugen
def test_sauvola_bild_unveraendert(vort, tmp_path):
    """Sauvola wirkt nur auf das Bild fuer die Lesung: Pixelabweichung 0, die JPEG-Daten byte-gleich."""
    jpeg_pdf(vort.wurzel / SCAN, [seitenbild(WOERTER)], vort.tmp)
    vorher = _bildpunkte(vort.wurzel / SCAN)
    alt = tmp_path / "alt.pdf"
    shutil.copyfile(vort.wurzel / SCAN, alt)
    zahlen, _ = _lauf(vort)
    assert zahlen["ersetzen"] == 1
    p = _protokoll(vort)
    assert p["sauvola"] is True and all(s["max_abweichung"] == 0 for s in p["seiten"])
    assert _bildpunkte(vort.wurzel / SCAN) == vorher         # qpdf packt das JPEG nur zusaetzlich ein


# --- Task 4: Lesung nach Begradigen, Messzeile ----------------------------------------------------------------------

@mit_werkzeugen
@mit_ocrmypdf_python
def test_lesung_nach_begradigen(vort, monkeypatch):
    """Begradigt: tesseract mit --force-ocr; Vision liest die begradigte Seite, nicht die schiefe."""
    scan_pdf(vort.wurzel / SCAN, [blatt(200, winkel=1.2)], vort.tmp)
    attrappe = Attrappe()
    schraeg: list[float] = []

    def lesen(bereich, bilder):
        for bild in bilder:
            with Image.open(bild) as b:
                schraeg.append(abs(bp.schraeglage(b.convert("L"))))
        return attrappe(bereich, bilder)
    monkeypatch.setattr(av, "vision_lesen", lesen)
    befehle = _befehle(monkeypatch)
    zahlen, _ = _lauf(vort)
    assert zahlen["begradigt"] == 1, zahlen
    assert any("--force-ocr" in b for b in _ocrmypdf(befehle))
    # erste Lesung: Neulesung des Originals (schief); letzte: Textschicht-Kandidat auf der begradigten Seite
    assert schraeg[0] >= 1.0 and schraeg[-1] < 0.5, schraeg


@mit_werkzeugen
def test_vektorseite_nie_force_ocr(vort, monkeypatch):
    _misch_pdf(vort.wurzel / SCAN, vort.tmp)
    monkeypatch.setattr(av, "vision_lesen", Attrappe())
    befehle = _befehle(monkeypatch)
    _lauf(vort)
    assert not any("--force-ocr" in b for b in _ocrmypdf(befehle))


@mit_werkzeugen
@mit_ocrmypdf_python
def test_zeile_lesung(vort, monkeypatch, capsys):
    scan_pdf(vort.wurzel / SCAN, [seitenbild(WOERTER)], vort.tmp)
    digital_pdf(vort.wurzel / DIGITAL)
    benenne(vort)
    monkeypatch.setattr(av, "vision_lesen", Attrappe())
    monkeypatch.setattr(av, "baue", schlechter_bauer)
    assert vort.main("verbessern", str(vort.wurzel), "--ordner", BANK, "--sicherung", str(vort.sichere())) == 0
    ausgabe = capsys.readouterr().out
    assert "Musterfirma" not in ausgabe and "scan_0001" not in ausgabe
    zeile = ausgabe.strip().splitlines()[-1]
    assert ZEILE.match(zeile), zeile
    assert " lesung_vision=1 lesung_tesseract=0 lesung_original=1" in zeile
    assert re.search(r"sauber=\d+→\d+ mittel=\d+→\d+ schlecht=\d+→\d+", zeile)


@mit_werkzeugen
def test_messung_nach_dem_ersetzen(vort):
    """Die Selbstmessung (05n, `Textschicht:`) liest dieselben Urteile: `messung` je sha vorher und nachher."""
    alt = scan_pdf(vort.wurzel / SCAN, [seitenbild(WOERTER)], vort.tmp)
    zahlen, _ = _lauf(vort)
    assert zahlen["ersetzen"] == 1
    messungen = {e["daten"]["sha256"]: e["daten"]["urteil"] for e in vort.ereignisse("messung")}
    neu = _sha((vort.wurzel / SCAN).read_bytes())
    p = _protokoll(vort)
    assert messungen[_sha(alt)] == "keine" and messungen[neu] == p["urteil_neu"] != "keine"


# --- Groesse: begradigt und groesser nur bei klar besserer Lesung (05q Punkt 11) ----------------------------------

def test_klar_besser():
    def m(urteil, guete, woerter=50):
        return [{"seite": 1, "urteil": urteil, "guete": guete, "woerter": woerter}]
    assert av.klar_besser(m("sauber", 1.0), m("brauchbar", 0.8)) is True
    assert av.klar_besser(m("sauber", 1.0), m("sauber", 0.3)) is True
    assert av.klar_besser(m("sauber", 1.0), m("sauber", 0.8)) is False        # besser, aber nicht klar
    assert av.klar_besser(m("keine", -10.0, 0), m("keine", -10.0, 0)) is False


@mit_werkzeugen
@pytest.mark.parametrize("klar", [True, False])
def test_begradigt_groesser_nur_bei_klar_besserer_lesung(vort, klar):
    scan_pdf(vort.wurzel / SCAN, [blatt(200, winkel=1.2)], vort.tmp)

    def bauer(alt: Path, bau: Path, titel, begradigen: bool = False, **mehr):
        from pypdf import PdfWriter
        ziel = bau / "b.pdf"
        if not begradigen:
            shutil.copyfile(alt, ziel)
            return ziel
        scan_pdf(ziel, [blatt(200)], bau)
        if klar:
            ziel = av.vision_kandidat(ziel, bau, [av.auf.woerter_aus_daten(vision_json(WOERTER))])
        w = PdfWriter(clone_from=PdfReader(str(ziel)))
        w.add_metadata({"/Zusatz": "x" * int(alt.stat().st_size * 1.2)})
        gross = bau / "gross.pdf"
        with open(gross, "wb") as f:
            w.write(f)
        faktor = gross.stat().st_size / alt.stat().st_size
        assert 1.5 < faktor < av.GROESSE_KLAR_FAKTOR, faktor
        return gross
    if klar and av.ocrmypdf_python() is None:
        pytest.skip("ocrmypdf-Umgebung fehlt")
    zahlen, _ = _lauf(vort, bauer)
    assert zahlen["begradigt"] == int(klar), zahlen
    assert zahlen["verworfen_groesse"] == int(not klar)


# --- Drehung aus der besten Lesung (Auftrag 05l, aus 05k Punkt 4) ---------------------------------------------------

def _zwei_seiten(o) -> None:
    scan_pdf(o.wurzel / SCAN, [seitenbild(WOERTER), seitenbild(WOERTER, gedreht=90)], o.tmp)


@mit_werkzeugen
@pytest.mark.parametrize("stand", [None, "tesseract"])
def test_drehung_aus_tesseract_ohne_vision_lage(vort, stand):
    _zwei_seiten(vort)
    benenne(vort)
    if stand:
        aufbereitet(vort, {SCAN: [0, 0]}, lesung=stand)
    zahlen, _ = av.verbessern(vort.wurzel, BANK, vort.basis, vort.umzug, vort.sichere())
    assert zahlen["ersetzen"] == 1 and zahlen["drehung_offen"] == 0, zahlen
    assert _drehungen(vort.wurzel / SCAN) == [0, 90]
    p = _protokoll(vort)
    assert p["drehung_quelle"] == ["tesseract", "tesseract"]
    assert all(s["gleichwertig"] for s in p["seiten"])                    # dieselbe Pruefung wie in 05k


@mit_werkzeugen
def test_lage_unbestimmt_zaehlt_je_seite(vort):
    """Ohne Woerter ist die Lage unbestimmt: die Seite bleibt, `drehung_offen` zaehlt nur solche Seiten."""
    scan_pdf(vort.wurzel / SCAN, [seitenbild(WOERTER), seitenbild(kritzel=True)], vort.tmp)
    zahlen, _ = _lauf(vort)
    assert zahlen["drehung_offen"] == 1, zahlen
    assert _protokoll(vort)["drehung_quelle"] == ["tesseract", "offen"]
    assert _drehungen(vort.wurzel / SCAN) == [0, 0]


@mit_werkzeugen
def test_drehung_aus_neuer_vision_lesung(vort, monkeypatch):
    _zwei_seiten(vort)

    class Lagen(Attrappe):
        def __call__(self, bereich, bilder):
            for bild in bilder:
                daten = vision_json(WOERTER)
                if bild.stem.endswith("-2"):                  # Zeilen laufen von unten nach oben
                    for z in daten["zeilen"]:
                        z["ecken"] = [[0.5, 0.1], [0.5, 0.6], [0.52, 0.6], [0.52, 0.1]]
                ziel = auf_ergebnis(bild)
                if not ziel.exists():
                    ziel.write_text(json.dumps(daten), encoding="utf-8")
            return True
    monkeypatch.setattr(av, "vision_lesen", Lagen())
    zahlen, _ = _lauf(vort, schlechter_bauer)
    p = _protokoll(vort)
    assert p["drehung_quelle"] == ["vision_neu", "vision_neu"] and zahlen["drehung_offen"] == 0
    assert _drehungen(vort.wurzel / SCAN) == [0, 90]


@pytest.mark.parametrize(("sicher", "osd", "erwartet"), [
    ({90: 20}, None, 90),                              # klare Woerter
    ({90: 20}, {"drehung": 270, "konfidenz": 5.0}, 90),     # OSD bestaetigt (im Uhrzeigersinn 270 = 90 dagegen)
    ({90: 20}, {"drehung": 180, "konfidenz": 5.0}, None),   # OSD widerspricht klar
    ({90: 20}, {"drehung": 180, "konfidenz": 0.5}, 90),     # schwacher Widerspruch
    ({0: 20, 180: 19}, None, None),                    # kein Vorsprung
    ({0: 3}, None, None),                              # zu wenige Woerter
    ({}, {"drehung": 90, "konfidenz": 20.0}, 270),     # OSD allein erst ab hoher Konfidenz
    ({}, {"drehung": 90, "konfidenz": 5.0}, None),
])
def test_tesseract_lage(monkeypatch, tmp_path, sicher, osd, erwartet):
    reihe = iter((0, 90, 180, 270))

    def lies(grau, sauvola: bool = False):
        n = sicher.get(next(reihe), 0)
        return av.auf.Ocr("x " * n, sicher=n, quer=n, kandidaten=n)
    monkeypatch.setattr(av.auf, "lies_bild", lies)
    monkeypatch.setattr(av, "osd", lambda bild, bau: osd)
    assert av.tesseract_lage(seitenbild(WOERTER), tmp_path) == erwartet


# --- Neulesung fuer fehlendes `blatt` (05q) -------------------------------------------------------------------------

@mit_werkzeugen
def test_neulesung_fuer_blatt_ohne_alte_lesung_zu_verlieren(vort, monkeypatch):
    scan_pdf(vort.wurzel / SCAN, [foto_seite()], vort.tmp)
    benenne(vort)
    sha = vort.sicht().an(SCAN)["sha256"]
    ordner = vort.bereich / "seiten"
    ordner.mkdir(parents=True, exist_ok=True)
    alt = ordner / f"{sha}-1.vision.json"
    daten = vision_json(WOERTER, woerter=False)              # Lesung vor 05q: ohne `blatt` und `woerter`
    alt.write_text(json.dumps(daten), encoding="utf-8")
    vorher = alt.read_bytes()
    neu = vision_json(WOERTER)
    neu["blatt"] = {"konfidenz": 0.97, "ecken": [[x / 1240, 1 - y / 1754] for x, y in FOTO_ECKEN]}
    attrappe = Attrappe(neu)
    monkeypatch.setattr(av, "vision_lesen", attrappe)
    zahlen, _ = av.verbessern(vort.wurzel, BANK, vort.basis, vort.umzug, vort.sichere())
    assert zahlen["vision_neu_gelesen"] == 1 and zahlen["zugeschnitten"] == 1, zahlen
    assert alt.read_bytes() == vorher                        # die alte Lesung bleibt
    assert not list(ordner.glob("*.jpg"))
    assert not any(b.startswith(sha) for b in attrappe.bilder)


def test_blatt_neue_lesung_ohne_blatt_ist_endgueltig(tmp_path):
    (tmp_path / "ab-1.vision.json").write_text(json.dumps(vision_json(WOERTER)), encoding="utf-8")
    assert av._blatt(tmp_path, "ab", 1) is None
    (tmp_path / "cd-1.vision.json").write_text(json.dumps(vision_json(WOERTER, woerter=False)), encoding="utf-8")
    assert av._blatt(tmp_path, "cd", 1) == "fehlt"
    assert av._blatt(tmp_path, "ef", 1) == "fehlt"


@mit_werkzeugen
@mit_ocrmypdf_python
def test_nach_aufbereiten_sind_die_vision_ergebnisse_weg(vort, monkeypatch):
    """Echter Zustand nach `aufbereiten`: `_leere_seiten` hat `seiten/<sha>-*` geloescht. Wortboxen und `blatt` liest
    `verbessern` darum selbst neu; die Neulesung unter eigenem Schluessel ueberlebt auch ein spaeteres Aufraeumen."""
    scan_pdf(vort.wurzel / SCAN, [foto_seite()], vort.tmp)
    benenne(vort)
    sha = vort.sicht().an(SCAN)["sha256"]
    aufbereitet(vort, {SCAN: [0]})                       # was bleibt: Drehung und Lesung je Seite im Stand
    ordner = vort.bereich / "seiten"
    ordner.mkdir(parents=True, exist_ok=True)
    (ordner / f"{sha}-1.vision.json").write_text(json.dumps(vision_json(WOERTER)), encoding="utf-8")
    av.auf._leere_seiten(vort.bereich, sha)
    assert not list(ordner.iterdir())
    daten = vision_json(WOERTER)
    daten["blatt"] = {"konfidenz": 0.97, "ecken": [[x / 1240, 1 - y / 1754] for x, y in FOTO_ECKEN]}
    attrappe = Attrappe(daten)
    monkeypatch.setattr(av, "vision_lesen", attrappe)
    zahlen, _ = av.verbessern(vort.wurzel, BANK, vort.basis, vort.umzug, vort.sichere())
    assert zahlen["vision_neu_gelesen"] == 1 and zahlen["zugeschnitten"] == 1, zahlen
    assert zahlen["vision_nicht_verfuegbar"] == 0
    assert _protokoll(vort)["lesungen"]["vision"]["masse"], "der Vision-Kandidat wurde aus frischen Boxen gebaut"
    assert len(attrappe.bilder) == 2                     # Neulesung des Originals und Lesung fuer die Textschicht
    av.auf._leere_seiten(vort.bereich, sha)
    assert len(list(ordner.glob("*.vision.json"))) == 1


@mit_werkzeugen
@mit_ocrmypdf_python
def test_rohlesung_textschicht_und_neulesung(vort, monkeypatch):
    """03-05s: die Vision-Lesungen von `verbessern` (Zwischenfassung fuer die Textschicht, Neulesung des Originals)
    bleiben als Rohlesung; `fassung_sha256` nur an der Lesung der uebernommenen Fassung."""
    import ablage_ereignisse as ae
    import lokal_leser as ll

    scan_pdf(vort.wurzel / SCAN, [foto_seite()], vort.tmp)
    benenne(vort)
    x = vort.sicht().an(SCAN)
    aufbereitet(vort, {SCAN: [0]})
    daten = vision_json(WOERTER)
    daten["blatt"] = {"konfidenz": 0.97, "ecken": [[u / 1240, 1 - v / 1754] for u, v in FOTO_ECKEN]}
    monkeypatch.setattr(av, "vision_lesen", Attrappe(daten))
    zahlen, _ = av.verbessern(vort.wurzel, BANK, vort.basis, vort.umzug, vort.sichere())
    rohe = [e["daten"] for e in ae.lies(vort.bereich)[0] if e["art"] == "rohlesung"]
    zwecke = sorted(e["zweck"] for e in rohe)
    assert zwecke == ["neulesung", "textschicht"], zahlen
    neu = next(e for e in rohe if e["zweck"] == "neulesung")
    assert neu["sha256"] == x["sha256"] and not neu["gewaehlt"] and "fassung_sha256" not in neu
    schicht = next(e for e in rohe if e["zweck"] == "textschicht")
    p = _protokoll(vort)
    if p["lesung"] == "vision" and zahlen["ersetzen"]:
        assert schicht["gewaehlt"] and schicht["fassung_sha256"] == vort.sicht().an(SCAN)["sha256"]
    for e in rohe:
        assert ll.lade_rohlesung(vort.bereich / e["datei"]).text == "\n".join(WOERTER)
        assert (vort.bereich / e["datei"]).stat().st_mode & 0o777 == 0o400
