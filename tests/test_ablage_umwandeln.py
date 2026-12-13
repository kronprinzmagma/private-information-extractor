"""Bilder → PDF (Plan 03-05r Task 1, 03-PDF-RECHERCHE V8): Fotos im Bestand werden PDFs, ohne Bildverlust und ohne
Zusammenfuehren; das Bild bleibt als Original.

Nur erfundene Bilder in tmp (Pillow), keine echten Namen. img2pdf laeuft im Python der ocrmypdf-Umgebung; fehlt sie,
werden die Tests uebersprungen. HEIC braucht `sips` (macOS).
"""

# ruff: noqa: F811 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import hashlib
import io
import shutil
import subprocess
import zlib
from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfReader

import ablage_benennen as ab
import ablage_ereignisse as ae
import ablage_umwandeln as aw
import lokal_probe as lp
from tests.test_ablage_durchlauf import (SEEBLICK_NAME, SEEBLICK_ORDNER, VERS, Modell, ablage,  # noqa: F401
                                         aufbereitet, durchlauf, nur_zahlen)
from tests.test_lokal_aufbereiten import textseite

IMG2PDF = aw.img2pdf_python() is not None
mit_img2pdf = pytest.mark.skipif(not IMG2PDF, reason="img2pdf (ocrmypdf-Umgebung) fehlt")
mit_sips = pytest.mark.skipif(shutil.which("sips") is None, reason="sips fehlt (nur macOS)")


def _sha(daten: bytes) -> str:
    return hashlib.sha256(daten).hexdigest()


def foto(wort: str = "Seeblick", art: str = "JPEG", **mehr) -> bytes:
    """Ein erfundenes Foto eines Briefs (Text in Graustufen-Seite) als Bilddatei."""
    puffer = io.BytesIO()
    bild = textseite([wort, "Police", "erfunden"]).convert("RGB")
    bild.save(puffer, art, **({"dpi": (150, 150), "quality": 85} if art == "JPEG" else {"dpi": (150, 150)}),
              **mehr)
    return puffer.getvalue()


def eingebettet(pdf: Path) -> list[bytes]:
    """Rohdaten der Bilder je Seite (Flate-Mantel entfernt, wie ocrmypdf `-O1` ihn legt)."""
    aus = []
    for seite in PdfReader(str(pdf)).pages:
        xo = seite["/Resources"].get_object()["/XObject"]
        for k in xo:
            o = xo[k].get_object()
            if o.get("/Subtype") == "/Image":
                daten, filter_ = o._data, o.get("/Filter")
                if isinstance(filter_, list) and str(filter_[0]) == "/FlateDecode":
                    daten = zlib.decompress(daten)
                aus.append(daten)
    return aus


# --- Einheiten ---------------------------------------------------------------------------------------------------

def test_endungen():
    assert set(aw.ENDUNGEN) == {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic"}
    assert aw.ENDUNGEN[".jpeg"] == "jpg" and aw.ENDUNGEN[".tif"] == "tiff"
    assert aw.ist_bild("a/b/Foto.JPG") and not aw.ist_bild("a/b/notiz.txt") and not aw.ist_bild("a/b.pdf")


@mit_img2pdf
def test_jpeg_bytes_unveraendert(tmp_path):
    jpg = tmp_path / "foto.jpg"
    jpg.write_bytes(foto())
    ziel = aw.bild_zu_pdf(jpg, tmp_path / "foto.pdf")
    (bild,) = eingebettet(ziel)
    assert _sha(bild) == _sha(jpg.read_bytes())          # nicht neu kodiert


@mit_img2pdf
def test_png_verlustfrei(tmp_path):
    png = tmp_path / "foto.png"
    png.write_bytes(foto(art="PNG"))
    ziel = aw.bild_zu_pdf(png, tmp_path / "foto.pdf")
    (seite,) = PdfReader(str(ziel)).pages
    (bild,) = seite.images
    with Image.open(png) as vorher:
        assert bild.image.convert("RGB").tobytes() == vorher.convert("RGB").tobytes()


@mit_img2pdf
def test_tiff_mehrseitig(tmp_path):
    seiten = [textseite([f"Seite {n}", "erfunden"]).convert("L") for n in range(1, 4)]
    tif = tmp_path / "stapel.tiff"
    seiten[0].save(tif, save_all=True, append_images=seiten[1:], dpi=(150, 150))
    ziel = aw.bild_zu_pdf(tif, tmp_path / "stapel.pdf")
    leser = PdfReader(str(ziel))
    assert len(leser.pages) == 3
    for seite, vorher in zip(leser.pages, seiten, strict=True):
        assert seite.images[0].image.convert("L").tobytes() == vorher.tobytes()


def test_heic_ohne_sips(tmp_path, monkeypatch):
    heic = tmp_path / "foto.heic"
    heic.write_bytes(b"erfundenes-heic")
    monkeypatch.setattr(aw, "SIPS", "sips-fehlt-test")
    assert aw.heic_zu_png(heic, tmp_path / "foto.png") is None
    with pytest.raises(aw.OhneWandler):
        aw.bild_zu_pdf(heic, tmp_path / "foto.pdf")
    assert heic.read_bytes() == b"erfundenes-heic"


@mit_sips
@mit_img2pdf
def test_heic_mit_sips(tmp_path):
    png = tmp_path / "vorlage.png"
    png.write_bytes(foto(art="PNG"))
    heic = tmp_path / "foto.heic"
    lauf = subprocess.run(["sips", "-s", "format", "heic", str(png), "--out", str(heic)], capture_output=True)
    if lauf.returncode != 0 or not heic.is_file():
        pytest.skip("sips schreibt hier kein HEIC")
    ziel = aw.bild_zu_pdf(heic, tmp_path / "foto.pdf")
    assert len(PdfReader(str(ziel)).pages) == 1


# --- Durchlauf ---------------------------------------------------------------------------------------------------

def _aufbereiten_attrappe(o, worte: dict[str, str]):
    """Ersetzt `ab.aufbereiten`: je PDF ohne Stand ein Stand wie nach `aufbereiten` (Merkwort nach Dateistamm)."""
    def aufbereiten(wurzel, rel, basis, umzug, *a, **k):
        for pdf in sorted((Path(wurzel) / rel).rglob("*.pdf")):
            relpfad = str(pdf.relative_to(wurzel))
            aufbereitet(o, relpfad, worte.get(pdf.stem, "Niemand"))
        return None
    return aufbereiten


@mit_img2pdf
def test_tracer_jpg_wird_pdf(ablage, monkeypatch, capsys):
    """Ein Foto (JPG) wird ein PDF und durchlaeuft die Kette; das Foto bleibt als Original."""
    jpg = ablage.wurzel / VERS / "foto_0001.jpg"
    jpg.write_bytes(foto())
    roh = jpg.read_bytes()
    monkeypatch.setattr(lp, "frage", Modell())
    monkeypatch.setattr(ab, "aufbereiten", _aufbereiten_attrappe(ablage, {"foto_0001": "Seeblick"}))
    rc = durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere()))
    aus = capsys.readouterr().out
    assert rc == 0, aus
    nur_zahlen(aus)
    assert "Umwandeln: umgewandelt_jpg=1" in aus

    fertig = ablage.wurzel / VERS / SEEBLICK_ORDNER / SEEBLICK_NAME          # Felder, Name, Ort wie bei jedem Scan
    assert fertig.is_file()
    (bild,) = eingebettet(fertig)
    assert _sha(bild) == _sha(roh)                                              # JPEG-Bytes unveraendert
    assert (ablage.wurzel / "99_Archiv" / "umgewandelt" / VERS / "foto_0001.jpg").read_bytes() == roh
    original = ablage.bereich / "originale" / f"{_sha(roh)}.jpg"
    assert original.read_bytes() == roh
    assert not list((ablage.wurzel / VERS).rglob("*.jpg"))

    sicht = ae.Sicht(ae.lies(ablage.bereich)[0])
    neu = sicht.an(f"{VERS}/{SEEBLICK_ORDNER}/{SEEBLICK_NAME}")
    dokument = sicht.dokument(neu["exemplar"])
    versionen = sicht.versionen(dokument)
    assert len(versionen) == 2 and sicht.x[versionen[0]]["sha256"] == _sha(roh)    # neue Version desselben Dokuments
    (u,) = ablage.ereignisse("umgewandelt")
    assert u["daten"]["dokument"] == dokument and u["daten"]["endung"] == "jpg"
    assert u["daten"]["sha_bild"] == _sha(roh) and u["daten"]["sha_pdf"]
    (lauf_ende,) = ablage.ereignisse("durchlauf_ende")
    assert lauf_ende["daten"]["zahlen"]["fertig"] == 1

    # das umgewandelte PDF ist eine spaetere Version, gilt fuer `verbessern` aber nicht als schon verbessert
    import ablage_verbessern as av
    gewaehlt, zahlen = av.auswahl(ablage.wurzel, ablage.bereich, ablage.umzug, VERS, None)
    assert [x["sha256"] for x in gewaehlt] == [neu["sha256"]] and zahlen["schon_verbessert"] == 0, zahlen


@mit_img2pdf
def test_zwei_fotos_zwei_pdfs(ablage, monkeypatch, capsys):
    """Zwei Fotos im selben Ordner werden zwei PDFs, nie eines (03-SOLL 3)."""
    (ablage.wurzel / VERS / "foto_0001.jpg").write_bytes(foto("Seeblick"))
    (ablage.wurzel / VERS / "foto_0002.png").write_bytes(foto("Talwind", art="PNG"))
    monkeypatch.setattr(lp, "frage", Modell())
    monkeypatch.setattr(ab, "aufbereiten", _aufbereiten_attrappe(ablage, {"foto_0001": "Seeblick",
                                                                          "foto_0002": "Talwind"}))
    rc = durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere()))
    aus = capsys.readouterr().out
    assert rc in (0, 4), aus
    assert "Umwandeln: umgewandelt_jpg=1 umgewandelt_png=1" in aus
    umgewandelt = ablage.ereignisse("umgewandelt")
    assert len(umgewandelt) == 2
    assert len({u["daten"]["sha_pdf"] for u in umgewandelt}) == 2
    assert len({u["daten"]["dokument"] for u in umgewandelt}) == 2
    pdfs = [p for p in ablage.wurzel.rglob("*.pdf") if "99_Archiv" not in p.parts]
    assert len(pdfs) == 2 and all(len(PdfReader(str(p)).pages) == 1 for p in pdfs)


def test_heic_ohne_sips_im_durchlauf(ablage, monkeypatch, capsys):
    """Ohne Wandler bleibt das HEIC unveraendert (ausgenommen nicht_pdf), gezaehlt, nie Abbruch."""
    heic = ablage.wurzel / VERS / "foto_0003.heic"
    heic.write_bytes(b"erfundenes-heic")
    monkeypatch.setattr(aw, "SIPS", "sips-fehlt-test")
    monkeypatch.setattr(lp, "frage", Modell())
    rc = durchlauf(ablage, "--ordner", VERS)
    aus = capsys.readouterr().out
    assert rc == 0, aus
    assert heic.read_bytes() == b"erfundenes-heic"
    assert "Umwandeln: heic_ohne_wandler=1" in aus
    assert "Ausgenommen: nicht_pdf=1" in aus
    assert not ablage.ereignisse("umgewandelt")


def test_andere_dateien_bleiben_nicht_pdf(ablage, monkeypatch, capsys):
    (ablage.wurzel / VERS / "notiz.txt").write_text("erfunden", encoding="utf-8")
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--ordner", VERS) == 0
    aus = capsys.readouterr().out
    assert "Ausgenommen: nicht_pdf=1" in aus and "Umwandeln:" not in aus
