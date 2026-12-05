"""Verschlechterungs-Werkzeug und Messung (Plan 03-05t, T-1, T-2, W-1).

Nur erfundene Seiten: `generate_test_pdfs.py` laeuft in tmp. Kein Modell, kein Netz.
"""

from __future__ import annotations

import io
import json
import shutil
from collections import Counter

import pytest
from PIL import Image, ImageDraw, ImageFont

import ablage_bildpruefung as bp
import lokal_aufbereiten as auf
import lokal_datum as ld
import lokal_leser as ll
from werkzeuge import verschlechtern as vs

braucht_gs = pytest.mark.skipif(not shutil.which("gs"), reason="Ghostscript fehlt (Pflicht lokal)")
braucht_ocr = pytest.mark.skipif(not (shutil.which("gs") and auf.tesseract_bereit()),
                                 reason="Ghostscript oder Tesseract fehlt (Pflicht lokal)")

ALLE_STUFEN = ["sauber", "dpi_200", "dpi_150", "schraeg_1", "schraeg_3", "unscharf_1", "unscharf_2", "jpeg_50",
               "jpeg_25", "rauschen_10", "rauschen_25", "foto", "foto_schlecht"]
VORLAGE = "scan_020_sva_basel_fahrzeugsteuer.pdf"
# Massstab-Pruefung: hier bestimmt die zweispaltige Lesefolge weder CER noch Datumswahl
PLAUSIBEL = "scan_013_ahv_beitrag.pdf"


def _seite() -> Image.Image:
    """Kleine erfundene Seite mit waagrechten Textzeilen (A4 bei 150 dpi)."""
    bild = Image.new("RGB", (1240, 1754), "white")
    zeichne = ImageDraw.Draw(bild)
    schrift = ImageFont.load_default(size=30)
    for i in range(22):
        zeichne.text((130, 180 + i * 60), "Erfundene Zeile der Musterfirma mit Betrag CHF 123.45", fill="black",
                     font=schrift)
    return bild


@pytest.fixture(scope="module")
def erfunden(tmp_path_factory):
    return vs.vorlagen(tmp_path_factory.mktemp("verschlechtern"))


def _vorlage(pdfs, name: str = VORLAGE):
    return next(p for p in pdfs if p.name == name)


# --- Stufen -------------------------------------------------------------------------------------------------------

def test_stufen_fest_und_benannt():
    assert list(vs.STUFEN) == ALLE_STUFEN


@pytest.mark.parametrize("stufe", ALLE_STUFEN)
def test_stufe_reproduzierbar(stufe):
    seite = _seite()
    a, b = vs.verschlechtere(seite, stufe, 7), vs.verschlechtere(seite, stufe, 7)
    assert a.bild.tobytes() == b.bild.tobytes() and (a.dpi, a.ecken, a.jpeg) == (b.dpi, b.ecken, b.jpeg)
    anders = vs.verschlechtere(seite, stufe, 8)
    if stufe.startswith(("rauschen", "foto")):
        assert anders.bild.tobytes() != a.bild.tobytes()
    if stufe == "sauber":
        assert a.bild.tobytes() == seite.tobytes() and a.dpi == vs.BASIS_DPI


def test_seed_je_vorlage_und_stufe():
    assert vs.seed_fuer("a.pdf", "foto") == vs.seed_fuer("a.pdf", "foto")
    assert len({vs.seed_fuer(v, s) for v in ("a.pdf", "b.pdf") for s in ("foto", "rauschen_10")}) == 4


@pytest.mark.parametrize(("stufe", "dpi"), [("dpi_200", 200), ("dpi_150", 150), ("foto", 200)])
def test_dpi_stufen(stufe, dpi):
    seite = _seite()
    aus = vs.verschlechtere(seite, stufe, 1)
    assert aus.dpi == dpi and abs(aus.bild.width - seite.width * dpi / vs.BASIS_DPI) <= 1


def test_rauschen_staerke():
    grau = Image.new("RGB", (600, 600), (128, 128, 128))
    for stufe, sigma in (("rauschen_10", 10), ("rauschen_25", 25)):
        werte = vs.verschlechtere(grau, stufe, 3).bild.convert("L").tobytes()
        mittel = sum(werte) / len(werte)
        streuung = (sum((w - mittel) ** 2 for w in werte) / len(werte)) ** 0.5
        assert abs(streuung - sigma) < 0.15 * sigma and abs(mittel - 128) < 2


def test_schraege_gemessen():
    for stufe, grad in (("schraeg_1", 1.0), ("schraeg_3", 3.0)):
        bild = vs.verschlechtere(_seite(), stufe, 1).bild
        assert abs(abs(bp.schraeglage(bild)) - grad) <= 0.5


def test_foto_ecken_bekannt():
    seite = _seite()
    aus = vs.verschlechtere(seite, "foto", 5)
    b, h = aus.bild.size
    assert len(aus.ecken) == 4 and len(aus.matrix) == 8
    for (x, y), (ex, ey) in zip(aus.ecken, [(0, 0), (b, 0), (b, h), (0, h)], strict=True):
        assert 0.029 <= abs(x - ex) / b <= 0.051 and 0.029 <= abs(y - ey) / h <= 0.051
    # Die Matrix bildet die Ecken im Ergebnis (bei BASIS_DPI) auf die Ecken der Vorlage ab
    f = vs.BASIS_DPI / aus.dpi
    a_, b_, c, d, e, f_, g, i = aus.matrix
    for (x, y), ziel in zip(aus.ecken, [(0, 0), (seite.width, 0), seite.size, (0, seite.height)], strict=True):
        u, v = x * f, y * f
        nenner = g * u + i * v + 1
        assert abs((a_ * u + b_ * v + c) / nenner - ziel[0]) < 2
        assert abs((d * u + e * v + f_) / nenner - ziel[1]) < 2


@pytest.mark.parametrize(("stufe", "qualitaet"), [("jpeg_50", 50), ("jpeg_25", 25), ("foto", 70)])
def test_pdf_ist_bild_pdf_mit_jpeg_qualitaet(tmp_path, stufe, qualitaet):
    from pypdf import PdfReader

    aus = vs.verschlechtere(_seite(), stufe, 1)
    pdf = vs.schreibe_pdf(aus, tmp_path / "scan.pdf")
    seite = PdfReader(pdf).pages[0]
    assert not (seite.extract_text() or "").strip()
    assert abs(float(seite.mediabox.width) - aus.bild.width * 72 / aus.dpi) < 1
    objekte = seite["/Resources"]["/XObject"]
    strom = next(objekte[k].get_object() for k in objekte)
    eingebettet = Image.open(io.BytesIO(strom._data))
    soll = io.BytesIO()
    _seite().save(soll, "JPEG", quality=qualitaet)
    assert eingebettet.quantization == Image.open(soll).quantization


# --- Soll und Masse ----------------------------------------------------------------------------------------------

def test_abstand_wie_levenshtein():
    def einfach(a: str, b: str) -> int:
        zeile = list(range(len(b) + 1))
        for i, x in enumerate(a, 1):
            neu = [i]
            for j, y in enumerate(b, 1):
                neu.append(min(zeile[j] + 1, neu[j - 1] + 1, zeile[j - 1] + (x != y)))
            zeile = neu
        return zeile[-1]

    import random

    rng = random.Random(1)
    for _ in range(300):
        a, b = ("".join(rng.choice("abc d") for _ in range(rng.randrange(0, 90))) for _ in range(2))
        assert vs.abstand(a, b) == einfach(a, b)
    assert vs.cer("abcd", "abcd") == 0 and vs.cer("abcd", "") == 1.0
    assert vs.cer("zwei  Woerter\n", "zwei Woerter") == 0          # Leerraum zaehlt nicht


def test_betraege():
    text = "TOTAL CHF 1'234.50 und 18.50, am 01.08.2025, MwSt 7.7%, 12’000.00, IBAN CH56 0483"
    assert vs.betraege(text) == Counter({"1'234.50": 1, "18.50": 1, "12’000.00": 1})


@braucht_gs
def test_soll_aus_original(erfunden):
    assert len(erfunden) == 20
    pdf = _vorlage(erfunden)
    soll = vs.soll(pdf)
    seiten = auf.seitentexte(pdf)
    assert soll.text == vs.normal("\n".join(seiten))
    assert soll.datum == ld.datum_nach_regel(seiten) == "20251205"
    assert soll.betraege == Counter({"388.00": 1, "348.00": 1, "40.00": 1})


@braucht_ocr
def test_sauber_liest_gut(erfunden, tmp_path):
    ergebnis = vs.messe([_vorlage(erfunden, PLAUSIBEL)], [ll.TesseractLeser()], ["keine"], ["sauber"], tmp_path)
    z = ergebnis["zeilen"][0]
    assert z["status"] == "gemessen" and z["cer_mittel"] <= 0.05
    assert z["datum_n"] == 1 and z["datum_gewaehlt"] == 1 and z["datum_kandidaten"] == 1
    assert z["betrag_treffer"] == z["betrag_soll"] > 0 and z["betrag_vorlagen"] == 1


# --- Messung mit Attrappen ----------------------------------------------------------------------------------------

class Attrappe:
    def __init__(self, name: str, text: str | None):
        self.name, self.text = name, text

    def version(self) -> str:
        return self.name

    def verfuegbar(self, nur_tesseract: bool) -> bool:
        return True

    def seite(self, ziel, sha, nr, roh, zahlen, basis=None, foto=False):
        return None if self.text is None else auf.Seite(nr, "text", text=self.text, lesung=self.name)


@braucht_gs
def test_messe_mit_attrappe(erfunden, tmp_path):
    pdf = _vorlage(erfunden)
    text = "\n".join(auf.seitentexte(pdf))
    ohne_ziffern = "".join(c for c in text if not c.isdigit())
    ergebnis = vs.messe([pdf], [Attrappe("perfekt", text), Attrappe("ziffernlos", ohne_ziffern)],
                        ["keine", "sw_300", "grau_300", "sauvola"], ["sauber", "jpeg_25"], tmp_path)
    je = {(z["stufe"], z["leser"], z["vorverarbeitung"]): z for z in ergebnis["zeilen"]}
    assert len(je) == 2 * 2 * 4 and ergebnis["vorlagen"] == 1
    for vorverarbeitung in ("keine", "sw_300", "grau_300"):
        gut, leer = je["jpeg_25", "perfekt", vorverarbeitung], je["jpeg_25", "ziffernlos", vorverarbeitung]
        assert gut["cer_mittel"] == 0 and gut["datum_gewaehlt"] == 1 and gut["betrag_treffer"] == 3
        assert leer["datum_gewaehlt"] == leer["datum_kandidaten"] == leer["betrag_treffer"] == 0
        assert leer["cer_mittel"] > 0 and gut["sekunden_je_seite"] >= 0
    # Ein Leser ohne eigene Sauvola-Lesung: ausgewiesen statt geschaetzt
    assert je["sauber", "perfekt", "sauvola"]["status"] == "nicht_anwendbar"


@braucht_gs
def test_vorlage_ohne_datum_zaehlt_nicht(erfunden, tmp_path, monkeypatch):
    echt = vs.soll
    monkeypatch.setattr(vs, "soll", lambda pdf: echt(pdf)._replace(datum=""))
    z = vs.messe([_vorlage(erfunden)], [Attrappe("leer", "nichts")], ["keine"], ["sauber"], tmp_path)["zeilen"][0]
    assert z["datum_n"] == 0 and z["datum_gewaehlt"] == 0


@braucht_gs
def test_leser_nicht_verfuegbar(erfunden, tmp_path):
    class Aus(Attrappe):
        def verfuegbar(self, nur_tesseract):
            return False

    ergebnis = vs.messe([_vorlage(erfunden)], [ll.VisionLeser(), Aus("aus", "x"), Attrappe("da", "x")], ["keine"],
                        ["sauber"], tmp_path)
    je = {z["leser"]: z["status"] for z in ergebnis["zeilen"]}
    assert je == {"vision": "nicht_verfuegbar", "aus": "nicht_verfuegbar", "da": "gemessen"}
    assert "vision: nicht_verfuegbar" in vs.als_markdown(ergebnis)


@braucht_gs
def test_leser_fehler_bricht_nicht_ab(erfunden, tmp_path):
    class Kaputt(Attrappe):
        def seite(self, *a, **k):
            raise auf.WerkzeugFehler("Leser")

    z = vs.messe([_vorlage(erfunden)], [Kaputt("kaputt", "x")], ["keine"], ["sauber"], tmp_path)["zeilen"][0]
    assert z["status"] == "fehler" and z["fehler"] == 1


# --- CLI ----------------------------------------------------------------------------------------------------------

@braucht_gs
def test_cli_nur_zahlen(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ll, "LESER", (Attrappe("attrappe", "Stromrechnung Mueller GeheimWort 99.90"),))
    ziel = tmp_path / "aus"
    assert vs.main(["messen", "--ausgabe", str(ziel), "--stufen", "sauber,dpi_150", "--vorverarbeitungen",
                    "keine", "--anzahl", "2"]) == 0
    daten = json.loads((ziel / "messung.json").read_text(encoding="utf-8"))
    tabelle = (ziel / "messung.md").read_text(encoding="utf-8")
    assert daten["vorlagen"] == 2 and len(daten["zeilen"]) == 2 and "| dpi_150 |" in tabelle
    bekannte = {"sauber", "dpi_150", "attrappe", "keine", "gemessen"}

    def texte(wert):
        if isinstance(wert, dict):
            for v in wert.values():
                yield from texte(v)
        elif isinstance(wert, list):
            for v in wert:
                yield from texte(v)
        elif isinstance(wert, str):
            yield wert

    assert set(texte(daten["zeilen"])) <= bekannte
    for ausgabe in (tabelle, json.dumps(daten), capsys.readouterr().out):
        for wort in ("GeheimWort", "Stromrechnung", "Mueller", "99.90", "scan_0"):
            assert wort not in ausgabe


@pytest.mark.parametrize("teil", ["lokal/x", "inbox", "Dokumente/Ablage/x", "Dokumente/Ablage-Werkzeugstand",
                                  "Library/CloudStorage/y", "eval-real-samples"])
def test_verweigert_lokal(tmp_path, teil, capsys):
    ziel = tmp_path / teil
    assert vs.main(["messen", "--ausgabe", str(ziel)]) == 2
    assert not ziel.exists() and "verweigert" in capsys.readouterr().out


def test_verweigert_benutzten_ordner(tmp_path, capsys):
    """Nie ueber fremde Dateien: das Werkzeug liest nur, was es selbst erzeugt hat."""
    (tmp_path / "vorlagen").mkdir()
    (tmp_path / "vorlagen" / "fremd.pdf").write_bytes(b"%PDF")
    assert vs.main(["messen", "--ausgabe", str(tmp_path)]) == 2


# --- Regel W-1 ----------------------------------------------------------------------------------------------------

def _messung(neu_datum=(18, 18), neu_betrag=(45, 45), neu_vorlagen=(15, 15), neu_cer=0.05, neu_zeit=2.0):
    zeilen = []
    for stufe in ("sauber", "dpi_150", "foto"):
        i = 0 if stufe != "foto" else 1
        for leser, datum, betrag, voll, cer, zeit in (
                ("tesseract", 16, 40, 15, 0.05, 1.0),
                ("tesseract_best", neu_datum[i], neu_betrag[i], neu_vorlagen[i], neu_cer, neu_zeit)):
            if stufe == "sauber" and leser == "tesseract_best":     # `sauber` zaehlt nicht
                datum, betrag, voll = 0, 0, 0
            zeilen.append({"stufe": stufe, "leser": leser, "vorverarbeitung": "keine", "status": "gemessen",
                           "datum_n": 20, "datum_gewaehlt": datum, "betrag_soll": 50, "betrag_treffer": betrag,
                           "betrag_vorlagen": voll, "cer_werte": [cer] * 20, "sekunden_je_seite": zeit})
    return {"zeilen": zeilen, "vorlagen": 20}


def test_w1_alle_bedingungen():
    u = vs.urteil_w1(_messung(), "tesseract", "tesseract_best")
    assert u["wechsel"] and u["a"] and u["b"] and u["c"] and u["d"] and u["gewinn_punkte"] == 10.0


@pytest.mark.parametrize(("aenderung", "bedingung"), [
    ({"neu_datum": (16, 16), "neu_betrag": (41, 41)}, "a"),          # 1 Punkt statt 3
    ({"neu_datum": (20, 14)}, "b"),                                  # eine Stufe um 2 Vorlagen schlechter
    ({"neu_vorlagen": (20, 13)}, "b"),
    ({"neu_cer": 0.06}, "c"),
    ({"neu_zeit": 2.6}, "d")])
def test_w1_jede_bedingung_verhindert(aenderung, bedingung):
    u = vs.urteil_w1(_messung(**aenderung), "tesseract", "tesseract_best")
    assert not u["wechsel"] and not u[bedingung]


def test_w1_ohne_messung_kein_wechsel():
    assert not vs.urteil_w1({"zeilen": [], "vorlagen": 20}, "tesseract", "tesseract_best")["wechsel"]
