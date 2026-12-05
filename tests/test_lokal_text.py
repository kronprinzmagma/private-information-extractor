"""Textquelle (Phase 02, Plan 02-03): Textebene, OCR, Bild. Offline, nur erfundene PDFs."""

import io
import shutil
import stat
import subprocess
import tempfile
import time
from types import SimpleNamespace

import pytest

import lokal_ausfuehren as la
import lokal_text as lt

reportlab_canvas = pytest.importorskip("reportlab.pdfgen.canvas")

OCR_DA = bool(shutil.which("gs") and shutil.which("tesseract"))
braucht_ocr = pytest.mark.skipif(not OCR_DA, reason="Ghostscript und Tesseract fehlen (Pflicht lokal)")

GUTER_TEXT = [
    "Talblick Energie AG",
    "Musterstrasse 1, 9999 Musterdorf",
    "RECHNUNG",
    "Wir danken Ihnen fuer Ihren Auftrag und stellen Ihnen die Lieferung der Energie",
    "fuer den Monat Maerz in Rechnung. Der Betrag ist innert dreissig Tagen zu bezahlen.",
]


def _pdf(pfad, seiten):
    """Je Eintrag in `seiten` eine Seite mit diesen Zeilen."""
    c = reportlab_canvas.Canvas(str(pfad))
    for zeilen in seiten:
        for nr, zeile in enumerate(zeilen):
            c.drawString(50, 800 - 18 * nr, zeile)
        c.showPage()
    c.save()
    return pfad


def _bildpdf(pfad, woerter, seiten=1):
    """PDF ohne Textebene: der Text steht nur als Bild (gross, damit die OCR ihn liest)."""
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.utils import ImageReader

    c = reportlab_canvas.Canvas(str(pfad), pagesize=(595, 842))
    for _ in range(seiten):
        bild = Image.new("L", (1190, 1684), 255)
        zeichner = ImageDraw.Draw(bild)
        schrift = ImageFont.load_default(size=72)
        for nr, wort in enumerate(woerter):
            zeichner.text((80, 120 + 140 * nr), wort, fill=0, font=schrift)
        puffer = io.BytesIO()
        bild.save(puffer, format="PNG")
        puffer.seek(0)
        c.drawImage(ImageReader(puffer), 0, 0, width=595, height=842)
        c.showPage()
    c.save()
    return pfad


# --- Textebene ------------------------------------------------------------------------

def test_gute_textebene_ist_brauchbar_mit_formfeed_je_seite(tmp_path):
    seiten = [GUTER_TEXT, ["Zweite Seite mit etwas Text"], ["Dritte Seite"], ["Letzte Seite Ende"]]
    lesung = lt.lies(_pdf(tmp_path / "gut.pdf", seiten), ocr="nie")
    assert lesung.qualitaet == "brauchbar"
    assert lesung.seiten == 4
    teile = lesung.textebene.split("\f")
    # Seiten 1, 2 und die letzte, nicht die dritte
    assert len(teile) == 3
    assert "Talblick" in teile[0] and "Zweite" in teile[1] and "Letzte" in teile[2]
    assert "Dritte" not in lesung.textebene
    assert lesung.ocr == "" and lesung.fehler == () and lesung.bild is None


def test_einseitig_und_zweiseitig(tmp_path):
    eins = lt.lies(_pdf(tmp_path / "a.pdf", [GUTER_TEXT]), ocr="nie")
    assert eins.seiten == 1 and "\f" not in eins.textebene
    zwei = lt.lies(_pdf(tmp_path / "b.pdf", [GUTER_TEXT, ["Zweite Seite"]]), ocr="nie")
    assert zwei.seiten == 2 and zwei.textebene.count("\f") == 1


def test_schlechte_textebene(tmp_path):
    salat = ["x#q~ zz|k 7%l ;;w \\ ^^ ,, ..", "q1 w2 e3 r4 t5 y6 u7 i8 o9 p0 ## ~~ ^^",
             "bcd fgh jkl mnp qrs tvw xzb"] * 4
    lesung = lt.lies(_pdf(tmp_path / "salat.pdf", [salat]), ocr="nie")
    assert lesung.qualitaet == "schlecht"


def test_duenne_textebene_ist_schlecht_nicht_keine(tmp_path):
    pdf = _pdf(tmp_path / "duenn.pdf", [["Brief an Sie vom Amt, nur ein kurzer Satz ueber den Termin."]])
    lesung = lt.lies(pdf, ocr="nie")
    assert lesung.qualitaet == "schlecht"


def test_qualitaet_ohne_text():
    assert lt.qualitaet("") == "keine"
    assert lt.qualitaet(" \n 12 345 ") == "keine"
    assert lt.qualitaet("\n".join(GUTER_TEXT)) == "brauchbar"


def test_pdf_ohne_textebene(tmp_path):
    lesung = lt.lies(_pdf(tmp_path / "leer.pdf", [[]]), ocr="nie")
    assert lesung.qualitaet == "keine" and lesung.fehler == () and lesung.seiten == 1


def test_kaputte_pdf_nur_die_art(tmp_path):
    pdf = tmp_path / "kaputt-Mueller-Strasse.pdf"
    pdf.write_bytes(b"%PDF-1.4\nnicht wirklich ein Dokument \x00\x01")
    lesung = lt.lies(pdf, bild=True)
    assert lesung.fehler == ("kaputt",) and lesung.unlesbar
    assert lesung.textebene == "" and lesung.ocr == "" and lesung.bild is None


def test_verschluesselte_pdf_nur_die_art(tmp_path):
    pdf = tmp_path / "zu.pdf"
    c = reportlab_canvas.Canvas(str(pdf), encrypt="geheim")
    c.drawString(50, 800, "Vertrauliche Mitteilung")
    c.save()
    lesung = lt.lies(pdf)
    assert lesung.fehler == ("verschluesselt",) and lesung.unlesbar
    assert lesung.textebene == "" and lesung.ocr == ""


def test_fehlende_datei_ist_kaputt(tmp_path):
    assert lt.lies(tmp_path / "gibtsnicht.pdf").fehler == ("kaputt",)


def test_zeitlimit_der_textebene(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "gut.pdf", [GUTER_TEXT])
    monkeypatch.setattr(lt, "ZEIT_DOKUMENT_S", 0.0001)
    assert lt.lies(pdf, ocr="nie").fehler == ("zeitlimit",)


# --- Der Weg des Prozesses: ohne Shell, absoluter Pfad, ohne Reste -----------------------

def test_unterprozess_ohne_shell_mit_absolutem_pfad(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "gut.pdf", [GUTER_TEXT])
    aufrufe = []
    echt = subprocess.run

    def spion(befehl, **kw):
        aufrufe.append((befehl, kw))
        return echt(befehl, **kw)

    monkeypatch.setattr(subprocess, "run", spion)
    lt.lies(pdf, ocr="nie")
    befehl, kw = aufrufe[0]
    assert isinstance(befehl, list) and not kw.get("shell")
    assert befehl[0:2] == [lt.sys.executable, "-I"]
    assert befehl[-1] == str(pdf.resolve()) and befehl[-1].startswith("/")
    assert kw["timeout"] <= lt.ZEIT_DOKUMENT_S and kw["stdin"] == subprocess.DEVNULL


def test_ocr_befehl_ohne_shell_safer_und_stderr_verworfen(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "gut.pdf", [GUTER_TEXT])
    monkeypatch.setattr(lt, "_finde", lambda name: f"/usr/bin/{name}")
    aufrufe = []

    class Fake:
        def __init__(self, befehl, **kw):
            aufrufe.append((befehl, kw))
            self.stdout = SimpleNamespace(close=lambda: None)
            self.returncode = 0

        def communicate(self, timeout=None):
            return b"Text", b""

        def wait(self, timeout=None):
            return 0

        def poll(self):
            return 0

        def kill(self):
            pass

    monkeypatch.setattr(subprocess, "Popen", Fake)
    text, art = lt._ocr_seite(str(pdf.resolve()), 1, 5.0)
    assert (text, art) == ("Text", None)
    gs, tess = aufrufe[0][0], aufrufe[1][0]
    assert "-dSAFER" in gs and "-sOutputFile=%stdout" in gs and "-sDEVICE=pnggray" in gs and "-r300" in gs
    assert tess[1:] == ["stdin", "stdout", "-l", "deu+fra+eng"]
    for _, kw in aufrufe:
        assert not kw.get("shell") and kw["stderr"] == subprocess.DEVNULL
    assert gs[-1].startswith("/")


def _falsches_werkzeug(tmp_path, monkeypatch, inhalt):
    """Ein Werkzeug, das sich nicht wie gs und tesseract verhaelt."""
    skript = tmp_path / "falsch"
    skript.write_text(inhalt, encoding="utf-8")
    skript.chmod(skript.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(lt, "_finde", lambda name: str(skript))


def test_zeitlimit_je_ocr_seite_ohne_nachzuegler(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "gut.pdf", [GUTER_TEXT])
    _falsches_werkzeug(tmp_path, monkeypatch, "#!/bin/sh\nsleep 30\n")
    monkeypatch.setattr(lt, "ZEIT_SEITE_S", 0.5)
    t0 = time.monotonic()
    lesung = lt.lies(pdf, ocr="immer")
    assert time.monotonic() - t0 < 10
    assert "zeitlimit" in lesung.fehler and lesung.ocr == ""
    assert "Talblick" in lesung.textebene  # die Textebene bleibt


def test_werkzeug_fehlt_wird_gezaehlt(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "gut.pdf", [GUTER_TEXT])
    monkeypatch.setattr(lt, "_finde", lambda name: None)
    assert lt.lies(pdf, ocr="immer").fehler == ("werkzeug_fehlt",)
    assert lt.bild_seite_1(pdf) == (None, "werkzeug_fehlt")


def test_werkzeug_fehler_nur_die_art(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "gut.pdf", [GUTER_TEXT])
    _falsches_werkzeug(tmp_path, monkeypatch, "#!/bin/sh\necho 'Geheimer Name Muster' >&2\nexit 3\n")
    lesung = lt.lies(pdf, ocr="immer")
    assert lesung.fehler == ("ocr_fehler",)
    assert "Geheimer" not in repr(lesung)


@braucht_ocr  # ohne Tesseract meldet ergaenze_ocr zuerst werkzeug_fehlt (CI)
def test_gesamtzeit_je_dokument_gilt_auch_fuer_ocr(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "gut.pdf", [GUTER_TEXT])
    lesung = lt.lies_textebene(pdf)
    abgelaufen = time.monotonic() - 1
    assert "zeitlimit" in lt.ergaenze_ocr(lesung, pdf, ende=abgelaufen).fehler


# --- OCR und Bild (lokal Pflicht) -------------------------------------------------------

@braucht_ocr
def test_ocr_liest_ein_pdf_ohne_textebene(tmp_path):
    pdf = _bildpdf(tmp_path / "scan.pdf", ["RECHNUNG", "Talblick Energie"])
    lesung = lt.lies(pdf)  # auto: Textebene «keine», also OCR
    assert lesung.qualitaet == "keine" and lesung.textebene.strip() == ""
    assert "rechnung" in lesung.ocr.lower() and "talblick" in lesung.ocr.lower()
    assert lesung.fehler == ()


@braucht_ocr
def test_ocr_nur_auf_wunsch_oder_wenn_noetig(tmp_path):
    pdf = _pdf(tmp_path / "gut.pdf", [GUTER_TEXT])
    assert lt.lies(pdf).ocr == ""                          # brauchbar: kein OCR
    assert "talblick" in lt.lies(pdf, ocr="immer").ocr.lower()
    assert lt.lies(_bildpdf(tmp_path / "s.pdf", ["RECHNUNG"]), ocr="nie").ocr == ""


@braucht_ocr
def test_ocr_zweite_seite_nur_bei_kurzer_textebene(tmp_path):
    pdf = _bildpdf(tmp_path / "zwei.pdf", ["RECHNUNG"], seiten=2)
    assert lt.lies(pdf).ocr.count("\f") == 1
    lang = _pdf(tmp_path / "lang.pdf", [GUTER_TEXT * 8, ["Zweite Seite"]])
    assert lt.lies(lang, ocr="immer").ocr.count("\f") == 0


@braucht_ocr
def test_bild_der_ersten_seite_und_kein_temporaerrest(tmp_path, monkeypatch):
    spuren = tmp_path / "tmp"
    spuren.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(spuren))
    monkeypatch.setenv("TMPDIR", str(spuren))
    pdf = _pdf(tmp_path / "gut.pdf", [GUTER_TEXT])
    lesung = lt.lies(pdf, bild=True)
    assert lesung.bild and lesung.bild.startswith(b"\x89PNG")
    lt.lies(_bildpdf(tmp_path / "scan.pdf", ["RECHNUNG"]), bild=True)
    assert list(spuren.iterdir()) == []
    assert not list(tmp_path.glob("*.png"))


# --- Der Weg je Dokument -----------------------------------------------------------------

def _benenne(text):
    """Ein Ersatz fuer die Regeln: Absender gesetzt, wenn «Talblick» im Text steht."""
    absender = "Talblick" if "talblick" in text.lower() else ""
    return SimpleNamespace(teile={"absender": absender, "art": "", "datum": ""})


def test_lies_fuer_textebene_wenn_brauchbar_und_mit_absender(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "gut.pdf", [GUTER_TEXT])
    monkeypatch.setattr(lt, "ergaenze_ocr", lambda *a, **k: pytest.fail("kein OCR noetig"))
    gelesen = lt.lies_fuer(pdf, _benenne)
    assert gelesen.weg == "textebene" and gelesen.vorschlag.teile["absender"] == "Talblick"
    assert gelesen.text == gelesen.lesung.textebene


def test_lies_fuer_ocr_wenn_textebene_ohne_absender(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "gut.pdf", [["Allgemeiner Brief ohne Briefkopf, aber mit genug Text damit er brauchbar ist.",
                                       "Wir bestaetigen Ihnen den Eingang der Unterlagen und melden uns bald wieder."]])
    monkeypatch.setattr(lt, "ergaenze_ocr", lambda lesung, p, ende=None: lt.replace(lesung, ocr="Talblick Energie"))
    gelesen = lt.lies_fuer(pdf, _benenne)
    assert gelesen.weg == "ocr" and gelesen.vorschlag.teile["absender"] == "Talblick"
    assert gelesen.text == "Talblick Energie"


def test_lies_fuer_bleibt_bei_der_textebene_wenn_ocr_nichts_besser_macht(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "gut.pdf", [["Allgemeiner Brief ohne Briefkopf, aber mit genug Text damit er brauchbar ist.",
                                       "Wir bestaetigen Ihnen den Eingang der Unterlagen und melden uns bald wieder."]])
    monkeypatch.setattr(lt, "ergaenze_ocr", lambda lesung, p, ende=None: lt.replace(lesung, ocr="nichts"))
    gelesen = lt.lies_fuer(pdf, _benenne)
    assert gelesen.weg == "textebene" and gelesen.text == gelesen.lesung.textebene


def test_lies_fuer_ocr_wenn_textebene_schlecht(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "duenn.pdf", [["x#q~ zz|k 7%l ;;w"] * 3])
    monkeypatch.setattr(lt, "ergaenze_ocr", lambda lesung, p, ende=None: lt.replace(lesung, ocr="Brief von Talblick"))
    gelesen = lt.lies_fuer(pdf, _benenne)
    assert gelesen.weg == "ocr" and gelesen.text == "Brief von Talblick"


def test_lies_fuer_mit_zweiter_lesung_gibt_die_andere_lesung_mit(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "gut.pdf", [["Allgemeiner Brief ohne Briefkopf, aber mit genug Text damit er brauchbar ist.",
                                       "Wir bestaetigen Ihnen den Eingang der Unterlagen und melden uns bald wieder."]])
    monkeypatch.setattr(lt, "ergaenze_ocr", lambda lesung, p, ende=None: lt.replace(lesung, ocr="Talblick Energie"))
    aufrufe = []

    def benenne(text, zweit=None):
        aufrufe.append((text, zweit))
        return _benenne(text)

    gelesen = lt.lies_fuer(pdf, benenne, mit_zweiter=True)
    assert gelesen.weg == "ocr" and gelesen.zweit == gelesen.lesung.textebene
    assert aufrufe[0][1] is None and aufrufe[-1] == ("Talblick Energie", gelesen.lesung.textebene)
    ohne = lt.lies_fuer(pdf, _benenne)                      # Standard: wie bisher, ein Argument
    assert ohne.zweit is None


def test_lies_fuer_unlesbar_kein_ocr_kein_vorschlag(tmp_path, monkeypatch):
    pdf = tmp_path / "kaputt.pdf"
    pdf.write_bytes(b"kein pdf")
    monkeypatch.setattr(lt, "ergaenze_ocr", lambda *a, **k: pytest.fail("kein OCR bei unlesbar"))
    gelesen = lt.lies_fuer(pdf, _benenne)
    assert gelesen.weg == "keine" and gelesen.lesung.unlesbar and gelesen.vorschlag.teile["absender"] == ""


@braucht_ocr
def test_lies_fuer_ganzer_weg_mit_echter_ocr(tmp_path):
    gelesen = lt.lies_fuer(_bildpdf(tmp_path / "scan.pdf", ["RECHNUNG", "Talblick Energie"]), _benenne)
    assert gelesen.weg == "ocr" and gelesen.vorschlag.teile["absender"] == "Talblick"


@braucht_ocr
def test_vorschau_benennt_einen_scan_ohne_textebene_ueber_ocr(tmp_path, monkeypatch):
    import json

    import lokal_eval
    # Unabhaengig von der eingefrorenen Fassung im Repo: Regeln allein, kein Modellaufruf.
    monkeypatch.setattr(lokal_eval, "lies_stempel", lambda *a, **k: None)
    _bildpdf(tmp_path / "Scan_20250315.pdf", ["Talblick Energie AG", "RECHNUNG", "Datum: 12.03.2025"])
    (tmp_path / "Scan_20250316.pdf").write_bytes(b"kein pdf")
    plan = json.loads(la.vorschau(tmp_path).read_text(encoding="utf-8"))
    nach_name = {e["alt"]: e for e in plan["eintraege"]}
    assert nach_name["Scan_20250315.pdf"]["neu"].endswith("Talblick-Energie-Rechnung-20250312.pdf")
    assert nach_name["Scan_20250316.pdf"]["fehler"] == "unlesbar" and nach_name["Scan_20250316.pdf"]["neu"] == ""


# --- 02-10: zweite Lesung bei Verdacht ---------------------------------------------------

ZERLEGT = ["Talblick T a l b l i c k", *GUTER_TEXT[1:]]


def _mit_pruef(aufrufe):
    def benenne(text, zweit=None, pruef=None):
        aufrufe.append((text, zweit, pruef))
        return _benenne(text)
    return benenne


def _verdacht(text):
    return "T a l" in text


def test_pruef_lesung_nur_bei_verdacht_ein_aufruf_seite_1_modelltext_und_pdf_gleich(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "zerlegt.pdf", [ZERLEGT, ["Seite zwei"]])
    vorher = pdf.read_bytes()
    seiten = []
    monkeypatch.setattr(lt, "ergaenze_ocr", lambda *a, **k: pytest.fail("kein OCR des gewoehnlichen Wegs"))
    monkeypatch.setattr(lt, "_ocr_seite", lambda p, nr, frist: seiten.append((nr, frist)) or ("Talblick Energie", None))
    ohne = lt.lies_fuer(pdf, _mit_pruef([]), mit_zweiter=True)
    assert seiten == []                                                         # Schalter aus: kein Aufruf
    aufrufe = []
    mit = lt.lies_fuer(pdf, _mit_pruef(aufrufe), mit_zweiter=True, verdacht=_verdacht)
    assert [nr for nr, _ in seiten] == [1] and 0 < seiten[0][1] <= lt.ZEIT_SEITE_S
    assert aufrufe[-1] == (mit.text, None, "Talblick Energie") and mit.lesung.pruef_ocr == "Talblick Energie"
    assert (mit.text, mit.weg, mit.zweit) == (ohne.text, ohne.weg, ohne.zweit)
    assert (mit.lesung.textebene, mit.lesung.ocr) == (ohne.lesung.textebene, "")   # daraus entsteht der Modelltext
    assert pdf.read_bytes() == vorher
    lt.lies_fuer(pdf, _mit_pruef([]), mit_zweiter=True, verdacht=lambda t: False)
    assert len(seiten) == 1                                                     # ohne Verdacht kein Aufruf


def test_pruef_lesung_scheitert_oder_ist_verboten_leerer_text(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "zerlegt.pdf", [ZERLEGT])
    monkeypatch.setattr(lt, "_ocr_seite", lambda *a: ("", "werkzeug_fehlt"))
    aufrufe = []
    g = lt.lies_fuer(pdf, _mit_pruef(aufrufe), mit_zweiter=True, verdacht=_verdacht)
    assert aufrufe[-1][2] == "" and g.lesung.fehler == ("werkzeug_fehlt",) and not g.lesung.unlesbar
    monkeypatch.setattr(lt, "_ocr_seite", lambda *a: pytest.fail("OCR verboten"))
    lt.lies_fuer(pdf, _mit_pruef(aufrufe), ocr_erlaubt=False, mit_zweiter=True, verdacht=_verdacht)
    assert aufrufe[-1][2] == ""


def test_pruef_lesung_die_frist_je_dokument_gilt(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "zerlegt.pdf", [ZERLEGT])
    echt, fristen = time.monotonic, []
    sprung = [0.0]
    monkeypatch.setattr(lt.time, "monotonic", lambda: echt() + sprung[0])

    def verdacht(text):
        sprung[0] = lt.ZEIT_DOKUMENT_S                       # die 180 s sind um
        return True

    monkeypatch.setattr(lt, "_ocr_seite", lambda p, nr, frist: fristen.append(frist) or ("", "zeitlimit"))
    lt.lies_fuer(pdf, _mit_pruef([]), mit_zweiter=True, verdacht=verdacht)
    assert len(fristen) == 1 and fristen[0] <= 0


def test_pruef_lesung_vorhandene_andere_lesung_ohne_weiteren_aufruf(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "zerlegt.pdf", [[
        "T a l Brief ohne Briefkopf, aber mit genug Text damit er brauchbar ist.",
        "Wir bestaetigen Ihnen den Eingang der Unterlagen und melden uns bald wieder."]])
    monkeypatch.setattr(lt, "_ocr_seite", lambda *a: pytest.fail("kein weiterer Aufruf"))
    for ocr, weg in (("Talblick T a l", "ocr"), ("nichts Besseres T a l", "textebene"), ("", "textebene")):
        monkeypatch.setattr(lt, "ergaenze_ocr", lambda lesung, p, ende=None, o=ocr: lt.replace(lesung, ocr=o))
        aufrufe = []
        g = lt.lies_fuer(pdf, _mit_pruef(aufrufe), mit_zweiter=True, verdacht=_verdacht)
        assert g.weg == weg and g.lesung.pruef_ocr == ""
        assert aufrufe[-1] == (g.text, g.zweit, g.lesung.textebene if weg == "ocr" else ocr)


def test_gemeinsamer_weg_nutzt_die_pruef_lesung_nur_mit_schalter(tmp_path, monkeypatch):
    import lokal_benennen as lb
    pdf = _pdf(tmp_path / "Scan_20250401.pdf", [["T a l b l i c k E n e r g i e", "Weg 1, 8000 Ort", *GUTER_TEXT[2:],
                                                 *["Position Arbeit und Material nach Aufwand"] * 12,
                                                 "Seetal Garage"]])
    ablage = tuple(("x", f"{n}-{a}-2024010{i}.pdf") for n in ("Talblick-Energie", "Seetal-Garage")
                   for i, a in enumerate(("Rechnung", "Brief"), 1))
    aus = lb.Kontext(ablage=ablage, scandatum="20250401")
    rufe = []
    monkeypatch.setattr(lt, "_ocr_seite", lambda *a: rufe.append(a) or ("Talblick Energie AG\nRECHNUNG", None))
    ohne = la.lies_und_benenne(pdf, aus)
    assert rufe == [] and ohne.weg == "textebene" and ohne.vorschlag.pruef is None
    mit = la.lies_und_benenne(pdf, lt.replace(aus, regeln=lb.Regelwahl(zweite_lesung=True)))
    assert len(rufe) == 1 and mit.text == ohne.text and mit.lesung.ocr == ohne.lesung.ocr == ""
    assert mit.vorschlag.pruef == "Talblick Energie AG\nRECHNUNG"


@braucht_ocr
def test_vorschau_mit_schalter_erkennt_die_zerlegte_wortmarke_pdf_bleibt(tmp_path, monkeypatch):
    import json

    import lokal_benennen as lb
    import lokal_eval
    monkeypatch.setattr(lokal_eval, "lies_stempel", lambda *a, **k: None)
    pdf = _pdf(tmp_path / "Scan_20250401.pdf", [["T a l b l i c k  E n e r g i e", *GUTER_TEXT[1:],
                                                 *["Position Arbeit und Material nach Aufwand"] * 12, "Seetal Garage"]])
    (tmp_path / "done" / "x").mkdir(parents=True)
    for n in ("Talblick-Energie", "Seetal-Garage"):
        for i in (1, 2):
            _pdf(tmp_path / "done" / "x" / f"{n}-Rechnung-2024010{i}.pdf", [["x"]])
    vorher = pdf.read_bytes()
    echt = la.kontext_aus_ordner
    namen = []
    for regeln in (lb.Regelwahl(), lb.Regelwahl(zweite_lesung=True)):
        monkeypatch.setattr(la, "kontext_aus_ordner", lambda *a, r=regeln: lt.replace(echt(*a), regeln=r))
        plan = json.loads(la.vorschau(tmp_path, ausgabe=tmp_path).read_text(encoding="utf-8"))
        namen.append(plan["eintraege"][0]["teile"]["absender"])
    assert namen == ["Seetal-Garage", "Talblick-Energie"] and pdf.read_bytes() == vorher
