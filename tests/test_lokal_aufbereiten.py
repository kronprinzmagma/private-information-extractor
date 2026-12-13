"""Aufbereiten (Plan 02-14, Schritt 1). Offline, nur erfundene Seiten; Modell und Vision sind ersetzt."""

import hashlib
import http.client
import http.server
import json
import os
import random
import re
import shutil
import socket
import stat
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

import lokal_aufbereiten as auf

reportlab_canvas = pytest.importorskip("reportlab.pdfgen.canvas")

GS_DA = bool(shutil.which("gs"))
OCR_DA = GS_DA and bool(shutil.which("tesseract"))
braucht_gs = pytest.mark.skipif(not GS_DA, reason="Ghostscript fehlt (Pflicht lokal)")
braucht_ocr = pytest.mark.skipif(not OCR_DA, reason="Ghostscript und Tesseract fehlen (Pflicht lokal)")
QUELLE = Path(__file__).resolve().parent.parent / "werkzeuge" / "vision_ocr.m"

GEHEIM = "Geheimname-Xylophon"      # darf in keiner Ausgabe erscheinen
BRIEF = [
    "Talblick Energie AG",
    "Musterstrasse 1, 9999 Musterdorf",
    "Rechnung vom 12. Januar 2025",
    "Wir danken Ihnen sehr herzlich fuer Ihren Auftrag",
    "und stellen Ihnen die gelieferte Energie in Rechnung.",
    "Der Betrag ist innerhalb von dreissig Tagen zu bezahlen.",
    "Bei Fragen erreichen Sie unseren Kundendienst am Morgen.",
    "Mit freundlichen Gruessen aus dem sonnigen Musterdorf",
]
# Lang genug fuer «Text», aber ohne zwei Merkmale eines Dokuments.
PLAUDEREI = [
    "Liebe Tante, gestern waren wir lange draussen im Garten",
    "und haben zusammen einen grossen Kuchen gebacken.",
    "Die Kinder haben gelacht und viel gesungen bis am Abend.",
    "Hoffentlich sehen wir uns bald wieder bei schoenem Wetter.",
]
A4 = (1240, 1754)
_ECHTES_HTTP = auf._http             # vor jedem Ersatz gemerkt


# --- erfundene Seiten ----------------------------------------------------------------------------------------

def papier(farbe=255):
    return Image.new("RGB", A4, (farbe, farbe, farbe))


def textseite(zeilen=BRIEF, farbe=0):
    bild = papier()
    zeichner = ImageDraw.Draw(bild)
    schrift = ImageFont.load_default(size=40)
    for nr, zeile in enumerate(zeilen):
        zeichner.text((110, 200 + 90 * nr), zeile, fill=(farbe,) * 3, font=schrift)
    return bild


def foto():
    """Flaechiges Bild ohne Text: Verlauf mit weichen Formen."""
    bild = Image.linear_gradient("L").resize(A4).point(lambda p: 40 + p // 2)
    zeichner = ImageDraw.Draw(bild)
    zeichner.ellipse((200, 300, 900, 1100), fill=200)
    zeichner.polygon([(100, 1600), (600, 900), (1100, 1600)], fill=70)
    return bild.filter(ImageFilter.GaussianBlur(4)).convert("RGB")


def gekritzel():
    """Etwas, das wie Handschrift Tinte hat, aber keine lesbaren Woerter."""
    zufall = random.Random(7)
    bild = papier()
    zeichner = ImageDraw.Draw(bild)
    for zeile in range(5):
        x, y = 120, 300 + 130 * zeile
        punkte = [(x, y)]
        while x < 1000:
            x += zufall.randint(4, 22)
            punkte.append((x, y + zufall.randint(-28, 28)))
        zeichner.line(punkte, fill=(30, 30, 60), width=3, joint="curve")
    return bild


def rueckseite():
    """Die Vorderseite scheint durch: blass, gespiegelt, verwischt."""
    blass = ImageOps.grayscale(textseite()).point(lambda p: 205 + p * 45 // 255)
    return ImageOps.mirror(blass).filter(ImageFilter.GaussianBlur(1.2)).convert("RGB")


def pdf(pfad, *seiten):
    from reportlab.lib.utils import ImageReader

    c = reportlab_canvas.Canvas(str(pfad))
    for bild in seiten:
        breite, hoehe = bild.width * 595 / 1240, bild.height * 595 / 1240
        c.setPageSize((breite, hoehe))
        c.drawImage(ImageReader(bild), 0, 0, width=breite, height=hoehe)
        c.showPage()
    c.save()
    return pfad


@pytest.fixture
def ordner(tmp_path):
    ziel = tmp_path / "eingang"
    ziel.mkdir()
    return ziel


@pytest.fixture(autouse=True)
def modell(monkeypatch):
    """Ersetzt die einzige Netzstelle. Vorgabe: Ollama ist aus."""
    class Ersatz:
        da = False
        einteilung = "sonstiges"
        seitenpaar = "unklar"
        schrift = "gedruckt"
        inhalt = "foto_oder_zeichnung"
        roh = None

        def __init__(self):
            self.aufrufe = []

        def __call__(self, pfad, koerper, frist):
            if not self.da:
                raise ConnectionRefusedError
            if pfad == "/api/tags":
                return {"models": [{"name": auf.MODELL}]}
            self.aufrufe.append(koerper)
            wert = {k: getattr(self, k) for k in koerper["format"]["required"]}
            return {"message": {"content": self.roh or json.dumps(wert)}, "done_reason": "stop"}

        @property
        def dokumentfragen(self):
            """Ohne die Frage der Selbstprobe."""
            return [a for a in self.aufrufe if a is not self.aufrufe[0]]

    ersatz = Ersatz()
    monkeypatch.setattr(auf, "_http", ersatz)
    return ersatz


ATTRAPPE = """#!{python}
import json, math, os, sys
from pathlib import Path
from PIL import Image
if len(sys.argv) != 1:
    sys.exit(2)
ich = Path(__file__)
plan = json.loads(ich.with_suffix(".plan").read_text())
with ich.with_suffix(".log").open("a") as log:
    log.write("start\\n")
if plan["art"] == "absturz_immer":
    for bild in sorted(Path(plan["ordner"]).glob("*.jpg")):
        ziel = bild.with_name(bild.stem + ".vision.json")
        if not ziel.exists():
            ziel.touch()
            os.kill(os.getpid(), 9)
if plan["art"] in ("sandbox", "stumm"):
    sys.exit(3 if plan["art"] == "sandbox" else 0)
for bild in sorted(Path(plan["ordner"]).glob("*.jpg")):
    ziel = bild.with_name(bild.stem + ".vision.json")
    if ziel.exists():
        continue
    sha, nr = bild.stem.rsplit("-", 1)
    with Image.open(bild) as b:
        breite, hoehe = b.size
    if sha == "0" * 64:
        lage = (90, 180)[int(nr) - 1] if plan["art"] != "lage_falsch" else 0
        seite = {{"lage": lage, "zeilen": ["Dies ist eine erfundene Probeseite"]}}
    else:
        seite = plan["seiten"].get(bild.stem, {{"lage": 0, "zeilen": []}})
        with ich.with_suffix(".log").open("a") as log:
            log.write(f"seite {{bild.stem}} {{max(breite, hoehe)}}\\n")
        if seite.get("absturz"):
            ziel.touch()
            os.kill(os.getpid(), 9)
        if seite.get("fehlt"):
            continue
        if seite.get("gross_ab") and max(breite, hoehe) >= seite["gross_ab"]:
            # Bei hoher Aufloesung liest die Attrappe anders: ab dem ersten oder erst beim zweiten Versuch.
            versuche = ich.with_suffix(".versuche-" + bild.stem)
            zahl = int(versuche.read_text()) + 1 if versuche.exists() else 1
            versuche.write_text(str(zahl))
            if zahl >= seite.get("ab_versuch", 1):
                seite = {{**seite, "zeilen": seite["gross_zeilen"], "konfidenz": seite.get("gross_konfidenz", 1.0)}}
    winkel = math.radians(seite["lage"] + seite.get("schief", 0))
    # Ein gedrehtes Rechteck ueber die ganze Seite (so bleibt keine Tinte ohne Zeile), ausser der Plan will anderes.
    weit = 200 if seite.get("kleine_kaesten") else 3 * max(breite, hoehe)
    ux, uy = weit * math.cos(winkel), weit * math.sin(winkel)
    ecken = [[0.5 + (a * ux - b * uy) / breite, 0.5 + (a * uy + b * ux) / hoehe]
             for a, b in ((-1, 1), (1, 1), (1, -1), (-1, -1))]
    zeilen = [{{"text": t, "konfidenz": seite.get("konfidenz", 1.0), "ecken": ecken}} for t in seite["zeilen"]]
    ziel.write_text(json.dumps({{"seite": int(nr), "breite": breite, "hoehe": hoehe, "zeilen": zeilen}}))
"""


class Attrappe:
    """Steht fuer das Vision-Programm: ohne Argumente, fester Ordner, liefert JSON."""

    def __init__(self, ordner):
        self.ordner = ordner
        self.pfad = ordner.parent.parent / f"attrappe-{ordner.parent.name}"
        self.pfad.write_text(ATTRAPPE.format(python=sys.executable))
        self.pfad.chmod(0o700)
        self.art = "normal"
        self.seiten = {}
        self.schreibe()

    def schreibe(self):
        self.pfad.with_suffix(".plan").write_text(json.dumps(
            {"art": self.art, "seiten": self.seiten, "ordner": str(auf.ausgabe_ordner(self.ordner) / "seiten")}))

    def seite(self, pdf_pfad, nr=1, zeilen=BRIEF, lage=0, **mehr):
        sha = hashlib.sha256(pdf_pfad.read_bytes()).hexdigest()
        self.seiten[f"{sha}-{nr}"] = {"lage": lage, "zeilen": zeilen, **mehr}
        self.schreibe()

    def stelle(self, art):
        self.art = art
        self.schreibe()

    @property
    def protokoll(self):
        log = self.pfad.with_suffix(".log")
        return log.read_text().splitlines() if log.is_file() else []

    def optionen(self, **mehr):
        return auf.Optionen(vision=str(self.pfad), **mehr)


@pytest.fixture
def vision(ordner):
    programm = Attrappe(ordner)
    yield programm
    programm.pfad.unlink()
    for rest in programm.pfad.parent.glob(programm.pfad.name + ".*"):
        rest.unlink()


def eintraege(ordner):
    """pfad -> Eintrag im Stand."""
    return {e["pfad"]: e for e in auf.lade_stand(ordner)["dokumente"].values()}


def fingerabdruck(ordner):
    return {p.relative_to(ordner).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns,
                                               stat.S_IMODE(p.stat().st_mode))
            for p in sorted(ordner.rglob("*")) if p.is_file()}


def seitenordner(ordner):
    return sorted(p.name for p in (auf.ausgabe_ordner(ordner) / "seiten").iterdir())


def textdatei(ordner, name):
    sha = hashlib.sha256((ordner / name).read_bytes()).hexdigest()
    return (auf.ausgabe_ordner(ordner) / "text" / f"{sha}.txt").read_text(encoding="utf-8")


# --- Vision-Ergebnis ohne Werkzeuge ----------------------------------------------------------------------------

def _visiondatei(pfad, zeilen, breite=1000, hoehe=2000):
    pfad.write_text(json.dumps({"seite": 1, "breite": breite, "hoehe": hoehe, "zeilen": zeilen}))
    return pfad


def _zeile(text, grad, konfidenz=1.0, breite=1000, hoehe=2000):
    import math

    ecke = [0.5 + 300 * math.cos(math.radians(grad)) / breite, 0.5 + 300 * math.sin(math.radians(grad)) / hoehe]
    return {"text": text, "konfidenz": konfidenz, "ecken": [[0.5, 0.5], ecke, [0, 0], [0, 0]]}


@pytest.mark.parametrize("lage", [0, 90, 180, 270])
@pytest.mark.parametrize("schief", [0, 3, -2])
def test_drehung_und_schraege_aus_den_ecken(tmp_path, lage, schief):
    zeilen = [_zeile("Wir danken Ihnen herzlich fuer den Auftrag", lage + schief),
              _zeile("und stellen die Energie in Rechnung", lage + schief),
              _zeile("ab", lage + 90)]               # kurze Querzeile (Randvermerk) ueberstimmt nichts
    lesung = auf.lese_vision(_visiondatei(tmp_path / "a.json", zeilen))
    assert lesung.drehung == (360 - lage) % 360
    assert lesung.schraege == -schief
    assert lesung.ocr.sicher >= 10


def test_unsichere_zeilen_zaehlen_nicht_als_sicher(tmp_path):
    lesung = auf.lese_vision(_visiondatei(tmp_path / "a.json", [_zeile("lauter unsichere Woerter hier", 0, 0.3)]))
    assert lesung.ocr.sicher == 0 and lesung.ocr.kandidaten == 4


@pytest.mark.parametrize("inhalt", ["", "kein json", "{}", '{"breite":1,"hoehe":1,"zeilen":[{"text":"x"}]}', "[1]"])
def test_leere_oder_fremde_ausgabe_gilt_nicht(tmp_path, inhalt):
    (tmp_path / "a.json").write_text(inhalt)
    assert auf.lese_vision(tmp_path / "a.json") is None


def test_ohne_zeilen_ist_ein_gueltiges_ergebnis(tmp_path):
    lesung = auf.lese_vision(_visiondatei(tmp_path / "a.json", []))
    assert (lesung.drehung, lesung.ocr.sicher) == (0, 0)


@pytest.mark.parametrize(("art", "erwartet"), [
    ("normal", "Vision ja (Lage stimmt)"), ("lage_falsch", "Vision ja (LAGE STIMMT NICHT, bitte melden)"),
    ("sandbox", "Vision nein"), ("stumm", "Vision nein"),
])
def test_selbstprobe(ordner, vision, modell, art, erwartet):
    vision.stelle(art)
    ziel = auf.ausgabe_ordner(ordner)
    (ziel / "seiten").mkdir(parents=True)
    zeile = auf.selbstprobe(ziel, auf.Vision(str(vision.pfad)), auf.Modell(), False)
    assert zeile.startswith(f"Selbstprobe: {erwartet}, gemma nein, tesseract ")
    assert list((ziel / "seiten").iterdir()) == []
    modell.da = True
    zeile = auf.selbstprobe(ziel, auf.Vision(str(vision.pfad)), auf.Modell(), True)
    assert zeile.startswith("Selbstprobe: Vision nein (ausgeschaltet), gemma ja")


# --- Stufe 0 ----------------------------------------------------------------------------------------------------

@braucht_gs
def test_vorsortieren_sprechend_leer_bild_text(ordner, modell, capsys):
    pdf(ordner / "scan_1.pdf", papier(), papier(246))
    pdf(ordner / "scan_2.pdf", foto())
    pdf(ordner / "scan_3.pdf", papier(), textseite())
    pdf(ordner / "Talblick-Rechnung-20250112.pdf", textseite())
    zahlen = auf.einzelstufe("vorsortieren", ordner, auf.Optionen(nur_scandatum=True))
    stand = eintraege(ordner)
    assert set(stand) == {"scan_1.pdf", "scan_2.pdf", "scan_3.pdf"}
    assert [(stand[n]["offen"], [s["art"] for s in stand[n]["seiten"]]) for n in sorted(stand)] == [
        ("", ["leer", "leer"]), ("einteilen", ["bild"]), ("lesen", ["leer", "ungelesen"])]
    assert (zahlen["hinein"], zahlen["hinaus"], zahlen["fertig"], zahlen["sprechend"]) == (3, 2, 1, 1)
    assert "Stufe 0 vorsortieren: hinein=3 hinaus=2" in capsys.readouterr().out
    assert seitenordner(ordner) == [] and modell.aufrufe == []
    assert auf.einzelstufe("vorsortieren", ordner, auf.Optionen(nur_scandatum=True))["hinein"] == 0
    # Vorgabe: auch schon sprechend Benannte werden bearbeitet.
    zahlen = auf.einzelstufe("vorsortieren", ordner, auf.Optionen())
    assert (zahlen["hinein"], zahlen["sprechend"]) == (1, 0)
    assert "Talblick-Rechnung-20250112.pdf" in eintraege(ordner)


@braucht_gs
def test_defekte_pdf_grossschreibung_unterordner_und_ausgelassenes(ordner):
    (ordner / "scan_9.pdf").write_bytes(b"%PDF-1.4\nkein Inhalt " + bytes(range(256)))
    (ordner / "unter").mkdir()
    pdf(ordner / "unter" / "SCAN_2.PDF", textseite())
    (ordner / ".versteckt").mkdir()
    pdf(ordner / ".versteckt" / "scan_3.pdf", textseite(BRIEF[:3]))
    (ordner / "scan_4.pdf").symlink_to(ordner / "unter" / "SCAN_2.PDF")
    (ordner.parent / "fremd").mkdir()
    pdf(ordner.parent / "fremd" / "scan_5.pdf", textseite(BRIEF[:2]))
    (ordner / "verknuepft").symlink_to(ordner.parent / "fremd", target_is_directory=True)
    zahlen = auf.einzelstufe("vorsortieren", ordner, auf.Optionen())
    stand = eintraege(ordner)
    assert set(stand) == {"scan_9.pdf", "unter/SCAN_2.PDF"} and zahlen["gefunden"] == 2
    assert stand["scan_9.pdf"]["gruppe"] == "fehler" and stand["scan_9.pdf"]["offen"] == ""
    assert stand["unter/SCAN_2.PDF"]["offen"] == "lesen"


@braucht_gs
def test_nur_acht_seiten_zuerst_nachbessern_liest_weitere(ordner, vision):
    a = pdf(ordner / "scan_1.pdf", *[textseite(["Seite"])] * 10)
    vision.seite(a, 10, BRIEF)
    auf.einzelstufe("vorsortieren", ordner, vision.optionen())
    assert len(eintraege(ordner)["scan_1.pdf"]["seiten"]) == 8
    ziel = auf.ausgabe_ordner(ordner)
    for name in ("lesen", "bewerten", "nachbessern"):
        (ziel / "seiten").mkdir(exist_ok=True)
        v = auf.Vision(str(vision.pfad), erprobt=True)
        with auf._arbeit_an(ordner, vision.optionen()):
            auf.stufe(name, ordner, ziel, vision.optionen(), v, auf.Modell())
    eintrag = eintraege(ordner)["scan_1.pdf"]
    assert [s["nr"] for s in eintrag["seiten"]] == list(range(1, 11)) and eintrag["seiten_gesamt"] == 10
    assert eintrag["gruppe"] == "lesbar" and eintrag["offen"] == "einteilen"


# --- Stufen 1 bis 3 mit Vision ------------------------------------------------------------------------------------

@braucht_gs
@pytest.mark.parametrize("lage", [0, 90, 180, 270])
def test_lauf_stellt_jede_lage_auf(ordner, vision, lage, capsys):
    a = pdf(ordner / "scan_1.pdf", textseite().rotate(lage, expand=True))
    vision.seite(a, lage=lage)
    auf.lauf(ordner, vision.optionen())
    eintrag = eintraege(ordner)["scan_1.pdf"]
    seite = eintrag["seiten"][0]
    assert (eintrag["gruppe"], eintrag["offen"]) == ("lesbar", "")
    assert (seite["drehung"], seite["lesung"]) == ((360 - lage) % 360, "vision")
    with Image.open(auf.ausgabe_ordner(ordner) / seite["bild"]) as bild:
        assert bild.height > bild.width and max(bild.size) <= auf.BILD_MAX
    assert "Kundendienst" in textdatei(ordner, "scan_1.pdf")
    assert (eintrag["einteilung"], eintrag["einteilung_von"]) == ("dokument", "regel")
    assert seitenordner(ordner) == []
    aus = capsys.readouterr().out
    assert "Selbstprobe: Vision ja (Lage stimmt), gemma nein" in aus
    for nr, name in enumerate(auf.STUFEN):
        assert f"Stufe {nr} {name}: hinein=" in aus
    assert "Dokument: sauber=1" in aus and (auf.ausgabe_ordner(ordner) / "uebersicht.html").is_file()


@braucht_gs
@pytest.mark.parametrize("art", ["fehlt_programm", "sandbox", "stumm", "absturz_immer"])
def test_ohne_vision_ergebnis_wird_angehalten_und_spaeter_fortgesetzt(ordner, vision, art, capsys):
    a = pdf(ordner / "scan_1.pdf", textseite())
    vision.seite(a)
    programm = str(ordner.parent / "gibt-es-nicht") if art == "fehlt_programm" else str(vision.pfad)
    if art != "fehlt_programm":
        vision.stelle(art)
    assert auf.main(["lauf", str(ordner), "--vision", programm]) == 3
    zeilen = capsys.readouterr().out.splitlines()
    assert zeilen[-1].startswith("Angehalten: 1 Seitenbilder ohne Vision-Ergebnis") and programm in zeilen[-1]
    assert "--nur-tesseract" in zeilen[-1]
    sha = hashlib.sha256(a.read_bytes()).hexdigest()
    assert seitenordner(ordner) == [f"{sha}-1.jpg"]
    assert eintraege(ordner)["scan_1.pdf"]["offen"] == "lesen"
    # Der Benutzer fuehrt das Programm selbst aus; `lauf` nimmt das Ergebnis, auch wenn es selbst keines holt.
    vision.stelle("normal")
    subprocess.run([str(vision.pfad)], check=True, env={})
    vision.stelle("sandbox")
    assert auf.main(["lauf", str(ordner), "--vision", programm]) == 0
    eintrag = eintraege(ordner)["scan_1.pdf"]
    assert (eintrag["gruppe"], eintrag["seiten"][0]["lesung"]) == ("lesbar", "vision")


@braucht_ocr
def test_absturz_und_einzelne_ausfaelle_fallen_gezaehlt_auf_tesseract_zurueck(ordner, vision):
    for nr, mehr in ((1, {"absturz": True}), (2, {}), (3, {"fehlt": True})):
        datei = pdf(ordner / f"scan_{nr}.pdf", textseite([*BRIEF, f"Seite Nummer {nr}"]))
        vision.seite(datei, **mehr)
    ergebnisse = auf.lauf(ordner, vision.optionen())
    lesungen = {n: e["seiten"][0]["lesung"] for n, e in eintraege(ordner).items()}
    assert lesungen == {"scan_1.pdf": "tesseract", "scan_2.pdf": "vision", "scan_3.pdf": "tesseract"}
    assert ergebnisse["lesen"]["rueckfall_tesseract"] == 2
    assert all(e["gruppe"] == "lesbar" for e in eintraege(ordner).values())


@braucht_gs
def test_nachbessern_nur_bei_wenig_text_und_mit_hoeherer_aufloesung(ordner, vision):
    gut = pdf(ordner / "scan_1.pdf", textseite())
    schwach = pdf(ordner / "scan_2.pdf", textseite(["Herzliche Gruesse"]))
    vision.seite(gut)
    vision.seite(schwach, zeilen=["Herzliche Gruesse"], gross_ab=3000, gross_zeilen=BRIEF)
    ergebnisse = auf.lauf(ordner, vision.optionen())
    assert (ergebnisse["lesen"]["hinein"], ergebnisse["nachbessern"]["hinein"]) == (2, 1)
    assert eintraege(ordner)["scan_2.pdf"]["gruppe"] == "lesbar"
    kanten = [int(z.split()[2]) for z in vision.protokoll if z.startswith("seite")
              and hashlib.sha256(schwach.read_bytes()).hexdigest() in z]
    assert len(kanten) == 2 and kanten[0] < 2100 < 3000 <= kanten[1] <= auf.SEITE_NACH_MAX
    assert seitenordner(ordner) == []


@braucht_gs
def test_eingebetteter_text_gewinnt_wenn_er_mehr_hergibt(ordner, vision):
    c = reportlab_canvas.Canvas(str(ordner / "scan_1.pdf"))
    for i, zeile in enumerate(BRIEF):
        c.drawString(60, 780 - 24 * i, zeile)
    c.showPage()
    c.save()
    vision.seite(ordner / "scan_1.pdf", zeilen=["Talblick Energie"])
    auf.lauf(ordner, vision.optionen())
    eintrag = eintraege(ordner)["scan_1.pdf"]
    assert (eintrag["seiten"][0]["lesung"], eintrag["gruppe"]) == ("pdftext", "lesbar")
    assert "Kundendienst" in textdatei(ordner, "scan_1.pdf")


@braucht_gs
def test_gemma_nur_fuer_den_unklaren_rest_ein_aufruf_je_dokument(ordner, vision, modell):
    modell.da, modell.einteilung = True, "sonstiges"
    vision.seite(pdf(ordner / "scan_1.pdf", textseite()))
    b = pdf(ordner / "scan_2.pdf", textseite(PLAUDEREI), textseite(PLAUDEREI[:2]), textseite(PLAUDEREI[:3]))
    for nr, zeilen in enumerate((PLAUDEREI, PLAUDEREI[:2], PLAUDEREI[:3]), 1):
        vision.seite(b, nr, zeilen)
    pdf(ordner / "scan_3.pdf", foto())
    auf.lauf(ordner, vision.optionen())
    stand = eintraege(ordner)
    assert [(stand[f"scan_{n}.pdf"]["einteilung"], stand[f"scan_{n}.pdf"]["einteilung_von"]) for n in (1, 2, 3)] == [
        ("dokument", "regel"), ("sonstiges", "modell"), ("sonstiges", "regel")]
    assert [a["format"]["required"] for a in modell.dokumentfragen] == [
        ["schrift"], ["schrift", "einteilung"], ["schrift"]]                  # je Dokument genau ein Aufruf
    frage = modell.dokumentfragen[1]
    assert frage["model"] == "gemma4:12b-it-qat" and len(frage["messages"][0]["images"]) == 2
    assert "Talblick" not in modell.dokumentfragen[0]["messages"][0]["content"]   # Schrift entscheidet das Bild
    assert "Liebe Tante" in frage["messages"][0]["content"]
    # Das Foto wurde nie an Vision gegeben.
    assert not any(hashlib.sha256((ordner / "scan_3.pdf").read_bytes()).hexdigest() in z for z in vision.protokoll)


@braucht_gs
@pytest.mark.parametrize(("inhalt", "gruppe", "art"), [
    ("handschrift", "handschrift_oder_schlecht", "handschrift"),
    ("gedruckter_text", "handschrift_oder_schlecht", "schlecht"),
    ("foto_oder_zeichnung", "bild", "bild"),
    ("leer", "leer", "leer"),
])
def test_zweifel_beantwortet_derselbe_aufruf(ordner, vision, modell, inhalt, gruppe, art):
    modell.da, modell.inhalt, modell.einteilung = True, inhalt, "unklar"
    pdf(ordner / "scan_1.pdf", gekritzel())
    auf.lauf(ordner, vision.optionen())
    eintrag = eintraege(ordner)["scan_1.pdf"]
    assert (eintrag["gruppe"], eintrag["seiten"][0]["art"]) == (gruppe, art)
    assert eintrag["einteilung"] == ("" if gruppe == "leer" else "unklar") and not eintrag["einteilung_fehlt"]
    assert len(modell.dokumentfragen) == 1
    assert modell.dokumentfragen[0]["format"]["required"] == ["schrift", "einteilung", "inhalt"]


@braucht_gs
@pytest.mark.parametrize("schalter", [True, False])
def test_ohne_modell_unklar_spaeter_wird_nur_die_einteilung_nachgeholt(ordner, vision, modell, schalter,
                                                                    monkeypatch):
    modell.da = schalter                    # einmal ueber --ohne-modell, einmal weil Ollama aus ist
    vision.seite(pdf(ordner / "scan_1.pdf", textseite(PLAUDEREI)), zeilen=PLAUDEREI)
    pdf(ordner / "scan_2.pdf", gekritzel())
    ergebnisse = auf.lauf(ordner, vision.optionen(ohne_modell=schalter))
    stand = eintraege(ordner)
    assert [(e["einteilung"], e["einteilung_fehlt"]) for e in stand.values()] == [("unklar", True)] * 2
    assert ergebnisse["einteilen"]["ohne_einteilung_durch_modell"] == 2
    assert modell.aufrufe == []
    modell.da = False
    assert auf.lauf(ordner, vision.optionen())["einteilen"]["hinein"] == 0
    modell.da, modell.einteilung = True, "dokument"
    start = len(vision.protokoll)
    monkeypatch.setattr(auf, "rendere", lambda *a, **k: pytest.fail("nichts neu rendern"))
    ergebnisse = auf.lauf(ordner, vision.optionen())
    assert [ergebnisse[n]["hinein"] for n in auf.STUFEN] == [0, 0, 0, 0, 2]
    assert not any(z.startswith("seite") for z in vision.protokoll[start:])
    assert [(e["einteilung"], e["einteilung_fehlt"]) for e in eintraege(ordner).values()] == [("dokument", False)] * 2
    assert len(modell.dokumentfragen) == 2
    assert auf.lauf(ordner, vision.optionen())["einteilen"]["hinein"] == 0


# --- tesseract ausdruecklich --------------------------------------------------------------------------------------

def _nur_tesseract(ordner, **mehr):
    return auf.lauf(ordner, auf.Optionen(nur_tesseract=True, vision="/gibt/es/nicht", **mehr))


@braucht_ocr
@pytest.mark.parametrize("lage", [0, 90, 180, 270])
def test_tesseract_jede_lage(ordner, lage):
    pdf(ordner / "scan_1.pdf", textseite().rotate(lage, expand=True))
    _nur_tesseract(ordner)
    seite = eintraege(ordner)["scan_1.pdf"]["seiten"][0]
    assert (seite["drehung"], seite["lesung"], seite["art"]) == ((360 - lage) % 360, "tesseract", "text")
    assert "Kundendienst" in textdatei(ordner, "scan_1.pdf")


@braucht_ocr
@pytest.mark.parametrize("winkel", [-3.0, 2.5])
def test_tesseract_kleine_schieflage(ordner, winkel):
    pdf(ordner / "scan_1.pdf",
        textseite().rotate(winkel, resample=Image.Resampling.BICUBIC, fillcolor=(255, 255, 255)))
    _nur_tesseract(ordner)
    seite = eintraege(ordner)["scan_1.pdf"]["seiten"][0]
    assert seite["drehung"] == 0 and abs(seite["schraege"] + winkel) <= 0.5


@braucht_ocr
def test_tesseract_wenig_text_auch_auf_dem_kopf(ordner):
    karte = textseite(["Herzliche Glueckwuensche zum schoenen Geburtstag wuenscht Familie Beispiel"])
    pdf(ordner / "scan_1.pdf", karte)
    pdf(ordner / "scan_2.pdf", karte.rotate(180))
    _nur_tesseract(ordner)
    stand = eintraege(ordner)
    assert [stand[f"scan_{n}.pdf"]["gruppe"] for n in (1, 2)] == ["wenig_text", "wenig_text"]
    assert [stand[f"scan_{n}.pdf"]["seiten"][0]["drehung"] for n in (1, 2)] == [0, 180]


@braucht_ocr
def test_tesseract_durchscheinende_rueckseite_vor_der_vorderseite(ordner):
    pdf(ordner / "scan_1.pdf", rueckseite(), textseite())
    _nur_tesseract(ordner)
    eintrag = eintraege(ordner)["scan_1.pdf"]
    assert eintrag["gruppe"] == "lesbar"
    assert [s["art"] for s in eintrag["seiten"]] == ["durchscheinend", "text"]
    assert eintrag["seiten"][0]["bild"] == ""
    teile = textdatei(ordner, "scan_1.pdf").split("\f")
    assert teile[0] == "" and "Rechnung" in teile[1]


@braucht_ocr
def test_tesseract_blasse_vorderseite_ist_keine_rueckseite(ordner):
    pdf(ordner / "scan_1.pdf", ImageOps.mirror(rueckseite()))
    _nur_tesseract(ordner)
    eintrag = eintraege(ordner)["scan_1.pdf"]
    assert eintrag["gruppe"] == "lesbar" and eintrag["seiten"][0]["art"] == "text"


@braucht_ocr
def test_tesseract_schlecht_lesbar(ordner):
    pdf(ordner / "scan_1.pdf", gekritzel())
    _nur_tesseract(ordner, ohne_modell=True)
    assert eintraege(ordner)["scan_1.pdf"]["gruppe"] == "handschrift_oder_schlecht"


# --- Fortsetzen, Rechte, Originale, Ausgabe -----------------------------------------------------------------------

def _drei(ordner, vision):
    for i in range(3):
        vision.seite(pdf(ordner / f"scan_{i}.pdf", textseite([*BRIEF, f"Seite Nummer {i}"])))


@braucht_gs
def test_fortsetzen_zweiter_lauf_tut_nichts_originale_bleiben_bytegleich(ordner, vision):
    _drei(ordner, vision)
    shutil.copy(ordner / "scan_0.pdf", ordner / "scan_9.pdf")
    vorher = fingerabdruck(ordner)
    assert auf.lauf(ordner, vision.optionen(anzahl=2))["vorsortieren"]["hinein"] == 2
    zweiter = auf.lauf(ordner, vision.optionen())
    assert zweiter["vorsortieren"]["hinein"] == 1 and zweiter["vorsortieren"]["doppelt"] == 1
    ziel = auf.ausgabe_ordner(ordner)

    def ohne_uebersicht():
        return {k: v for k, v in fingerabdruck(ziel).items() if k != "uebersicht.html"}

    stand_vorher = ohne_uebersicht()
    assert all(z["hinein"] == 0 for z in auf.lauf(ordner, vision.optionen()).values())
    assert ohne_uebersicht() == stand_vorher
    assert fingerabdruck(ordner) == vorher
    assert sorted(p.name for p in ordner.parent.iterdir()) == ["aufbereitet", "eingang"]


@braucht_gs
def test_abbruch_verliert_nur_das_laufende_dokument(ordner, vision, monkeypatch):
    _drei(ordner, vision)
    echt, aufrufe = auf._uebernimm, []

    def unterbrochen(*args):
        aufrufe.append(1)
        if len(aufrufe) == 3:
            raise KeyboardInterrupt
        return echt(*args)

    monkeypatch.setattr(auf, "_uebernimm", unterbrochen)
    assert auf.main(["lauf", str(ordner), "--vision", str(vision.pfad)]) == 130
    assert sorted(e["offen"] for e in eintraege(ordner).values()) == ["bewerten", "bewerten", "lesen"]
    assert not list(auf.ausgabe_ordner(ordner).glob(".arbeit-*"))
    monkeypatch.setattr(auf, "_uebernimm", echt)
    ergebnisse = auf.lauf(ordner, vision.optionen())
    assert (ergebnisse["lesen"]["hinein"], ergebnisse["einteilen"]["hinein"]) == (1, 3)


@braucht_gs
def test_rechte_auch_bei_offener_umask(ordner, vision):
    vision.seite(pdf(ordner / "scan_1.pdf", textseite()))
    vision.stelle("sandbox")
    ziel = auf.ausgabe_ordner(ordner)
    ziel.mkdir(mode=0o755)

    def pruefe():
        # 03-05s (Entscheid Hauptsitzung 2026-11-29, Variante A): Rohlesungen unter `lesungen/` genau 0400 (nur
        # lesbar), alle anderen Dateien weiter 0600; keine Datei hat Rechte fuer Gruppe oder andere.
        for p in [ziel, *ziel.rglob("*")]:
            modus = stat.S_IMODE(p.stat().st_mode)
            assert modus & 0o077 == 0, p.name
            roh = p.is_file() and "lesungen" in p.relative_to(ziel).parts
            assert modus == (0o700 if p.is_dir() else 0o400 if roh else 0o600), p.name

    alt = os.umask(0)
    try:
        with pytest.raises(auf.Angehalten):
            auf.lauf(ordner, vision.optionen())
        pruefe()                                    # auch die Seitenbilder, die auf Vision warten
        if OCR_DA:
            auf.lauf(ordner, auf.Optionen(nur_tesseract=True))
            pruefe()
    finally:
        os.umask(alt)


@braucht_ocr
def test_keine_namen_und_keine_inhalte_auf_dem_bildschirm(ordner, vision, capfd, modell):
    modell.da, modell.roh = True, "unsinn " + GEHEIM
    unter = ordner / f"{GEHEIM}-ordner"
    unter.mkdir()
    vision.seite(pdf(unter / "scan_1.pdf", textseite([GEHEIM, *BRIEF])), zeilen=[GEHEIM, *BRIEF])
    vision.seite(pdf(unter / "scan_2.pdf", gekritzel()), absturz=True)
    pdf(unter / f"{GEHEIM}.pdf", textseite([GEHEIM]))
    for i in range(10):
        (unter / f"scan_{i + 10}.pdf").write_bytes(f"nichts {i}".encode())
    assert auf.main(["lauf", str(ordner), "--vision", str(vision.pfad)]) == 0
    assert auf.main(["uebersicht", str(ordner)]) == 0
    aus, fehler = capfd.readouterr()
    assert "10/13" in aus and "13/13" in aus
    for wort in (GEHEIM, "Talblick", "Rechnung", ".pdf", str(ordner)):
        assert wort not in aus + fehler


@pytest.mark.parametrize("argumente", [
    ["lauf", f"/nirgends/{GEHEIM}"],
    ["lauf", "ordner", f"{GEHEIM}.pdf"],
    ["lesen", "ordner", "--anzahl", GEHEIM],
    [GEHEIM],
])
def test_fehlerhafte_aufrufe_nennen_nichts(argumente, capfd):
    try:
        code = auf.main(argumente)
    except SystemExit as exc:
        code = exc.code
    aus, fehler = capfd.readouterr()
    assert code == 2 and GEHEIM not in aus + fehler


def test_ausnahme_mit_dateinamen_wird_nur_als_klasse_gemeldet(ordner, monkeypatch, capsys):
    def kaputt(*args, **kwargs):
        raise PermissionError(13, "verboten", f"/pfad/{GEHEIM}.pdf")

    monkeypatch.setattr(auf, "lauf", kaputt)
    assert auf.main(["lauf", str(ordner)]) == 1
    assert capsys.readouterr().out == "Abbruch: PermissionError\n"


def test_fehler_je_dokument_nur_als_klasse(ordner, monkeypatch, capsys):
    (ordner / "scan_1.pdf").write_bytes(b"x")

    def kaputt(*args):
        raise RuntimeError(GEHEIM)

    monkeypatch.setattr(auf, "pruefe_werkzeuge", lambda *a: None)
    monkeypatch.setattr(auf, "sortiere_grob", kaputt)
    assert auf.main(["vorsortieren", str(ordner)]) == 0
    aus = capsys.readouterr().out
    assert "fehler_RuntimeError=1" in aus and GEHEIM not in aus


def test_volle_platte_bricht_ab_statt_dokumente_als_fehler_abzuhaken(ordner, monkeypatch, capsys):
    (ordner / "scan_1.pdf").write_bytes(b"x")

    def voll(*args):
        raise OSError(28, "kein Platz")

    monkeypatch.setattr(auf, "pruefe_werkzeuge", lambda *a: None)
    monkeypatch.setattr(auf, "sortiere_grob", voll)
    assert auf.main(["vorsortieren", str(ordner)]) == 1
    assert eintraege(ordner) == {}


def test_nur_tesseract_ohne_sprache_bricht_ab(ordner, monkeypatch, capsys):
    from types import SimpleNamespace

    monkeypatch.setattr(auf, "_werkzeug", lambda name: name)
    monkeypatch.setattr(auf.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(returncode=0, stdout=b"deu\neng\n"))
    assert auf.main(["lauf", str(ordner), "--nur-tesseract"]) == 2
    assert "Sprache" in capsys.readouterr().out
    assert not auf.ausgabe_ordner(ordner).exists()


def test_kaputter_stand_wird_nie_ueberschrieben(ordner, monkeypatch):
    monkeypatch.setattr(auf, "pruefe_werkzeuge", lambda *a: None)
    ziel = auf.ausgabe_ordner(ordner)
    ziel.mkdir()
    (ziel / "stand.json").write_text("{halb")
    with pytest.raises(auf.Abbruch):
        auf.einzelstufe("vorsortieren", ordner, auf.Optionen())
    assert (ziel / "stand.json").read_text() == "{halb"


def test_ausgabe_als_verknuepfung_und_ausgabe_als_eingang_werden_abgewiesen(ordner, monkeypatch):
    monkeypatch.setattr(auf, "pruefe_werkzeuge", lambda *a: None)
    anderswo = ordner.parent / "anderswo"
    anderswo.mkdir()
    auf.ausgabe_ordner(ordner).symlink_to(anderswo, target_is_directory=True)
    with pytest.raises(auf.Abbruch):
        auf.lauf(ordner)
    assert list(anderswo.iterdir()) == []
    selbst = ordner.parent / "tief" / "aufbereitet"
    selbst.mkdir(parents=True)
    with pytest.raises(auf.Abbruch):
        auf.lauf(selbst)


# --- Uebersicht ------------------------------------------------------------------------------------------------

def _seiteneintrag(nr, art, **mehr):
    return {"nr": nr, "art": art, "drehung": 0, "schraege": 0.0, "woerter": 0, "kandidaten": 0, "flaeche": 0.1,
            "spiegelschrift": False, "lesung": "", "bild": "", **mehr}


def test_uebersicht_gliedert_escaped_kodiert_und_ohne_fremde_quellen(ordner):
    name = 'a "<script>alert(1)<&> #100%?.pdf'
    ziel = auf.ausgabe_ordner(ordner)
    (ziel / "vorschau").mkdir(parents=True)
    dokumente = {}
    for datei, einteilung, gruppe, offen, urteil in (
            (name, "dokument", "lesbar", "", "sauber"), ("scan_2.pdf", "sonstiges", "bild", "", "brauchbar"),
            ("scan_3.pdf", "unklar", "lesbar", "", "schlecht"),
            ("scan_6.pdf", "sonstiges", "handschrift", "", "sauber"),
            ("scan_4.pdf", "", "leer", "", "ohne_text"), ("scan_5.pdf", "", "", "lesen", "")):
        (ordner / datei).write_bytes(datei.encode())
        sha = hashlib.sha256(datei.encode()).hexdigest()
        (ziel / "vorschau" / f"{sha}.jpg").write_bytes(b"x")
        dokumente[sha] = {
            "pfad": "frueher.pdf", "gruppe": gruppe, "offen": offen, "einteilung": einteilung, "urteil": urteil,
            "schrift": "gemischt" if gruppe == "handschrift" else "gedruckt",
            "einteilung_von": "regel" if einteilung else "", "einteilung_fehlt": einteilung == "unklar",
            "seiten_gesamt": 11,
            "seiten": [_seiteneintrag(1, "leer"), _seiteneintrag(2, "text", drehung=90, woerter=30,
                                                              lesung="vision")]}
    auf.sichere_stand(ordner, {"schema": auf.SCHEMA_STAND, "dokumente": dokumente})
    (ordner / "neu.pdf").write_bytes(b"noch nicht aufbereitet")
    zahlen = auf.uebersicht(ordner)
    assert zahlen["dokument/sauber"] == 1 and zahlen["nicht_aufbereitet"] == 1 and zahlen["offen"] == 1
    inhalt = (ziel / "uebersicht.html").read_text(encoding="utf-8")
    assert "<script" not in inhalt and "http://" not in inhalt and "https://" not in inhalt
    assert 'href="../eingang/a%20%22%3Cscript%3Ealert%281%29%3C%26%3E%20%23100%25%3F.pdf"' in inhalt
    assert "&lt;script&gt;" in inhalt
    assert "Seite 2 von 11, gelesen mit vision, gedreht um 90°, leere Seiten: 1, nicht gelesene Seiten: 9" in inhalt
    stellen = [inhalt.index(t) for t in (
        "<h2>Dokument (1)</h2><h3>Sauber (1)", "<h2>Sonstiges (1)</h2><h3>Brauchbar (1)",
        "<h2>Unklar (1)</h2><h3>Schlecht (1)", "<h2>Handschrift (1)</h2><h3>Sauber (1)",
        "<h2>Ohne Einteilung (1)</h2><h3>Ohne Text (1)", "<h2>Noch nicht fertig (1)")]
    assert stellen == sorted(stellen)
    assert "Schrift gemischt, Einteilung sonstiges" in inhalt
    for alt_ in ("Lesbar", "Wenig Text", "Handschrift oder schlecht", "Foto oder Bild"):
        assert alt_ not in inhalt
    assert "Einteilung fehlt" in inhalt and "default-src 'none'" in inhalt
    assert auf.gliederung(list(dokumente.values())) == (
        "Dokument: sauber=1 | Sonstiges: brauchbar=1 | Unklar: schlecht=1 | Handschrift: sauber=1 | "
        "Ohne Einteilung: ohne_text=1 | noch nicht fertig: 1")


# --- Erfundene Scans aus mehreren Briefen oder Teilen (ein Dokument je Datei, Plan 03-05b) ----------------------

A1 = ["Talblick Energie AG", "Musterstrasse 1, 9999 Musterdorf", "12. Januar 2025", "Rechnung Nr. 20250117",
      "Sehr geehrte Damen und Herren", "wir stellen Ihnen die gelieferte Energie dieses Winters in Rechnung."]
A2 = ["Die Aufstellung der einzelnen Lieferungen folgt hier ausfuehrlich",
      "Strom und warmes Wasser fuer die ganze Wohnung im Winter", "Freundliche Gruesse und besten Dank"]
B1 = ["Seeblick Versicherung AG", "Hafenweg 3, 8888 Seedorf", "3. Februar 2025", "Police zur Hausratdeckung",
      "Sehr geehrte Damen und Herren", "anbei erhalten Sie Ihre neuen Unterlagen zur Aufbewahrung."]

KOPF6 = "Talblick Energie AG"
_THEMEN = ("Gegenstand", "Dauer", "Lieferung", "Preise", "Haftung", "Datenschutz", "Kuendigung", "Unterschriften")


def vseite(x, n=8, person="Anna Beispiel", datum="12.03.2024", kopf=KOPF6, zaehlung=True):
    """Eine erfundene Vertragsseite. Personen und Daten stehen nur auf Seite 1."""
    zeilen = [kopf, "Liefervertrag fuer Energie"]
    if zaehlung:
        zeilen.append(f"Seite {x} von {n}")
    if x == 1:
        zeilen += [f"zwischen der Lieferantin und {person}", f"abgeschlossen am {datum}"]
    thema = _THEMEN[(x - 1) % len(_THEMEN)]
    return zeilen + [
        f"Abschnitt {thema} regelt die gegenseitigen Pflichten der Parteien.",
        f"Zum Thema {thema} gelten die nachstehenden Bestimmungen ohne Ausnahme.",
        "Aenderungen und Ergaenzungen beduerfen der schriftlichen Form.",
    ]


def _verteilt(ordner, vision, name, nummern, **mehr):
    return _stapel(ordner, vision, name, *[vseite(x, **mehr) for x in nummern])


def _stapel(ordner, vision, name, *seiten):
    """Eine PDF mit je einer erfundenen Bildseite je Eintrag; Vision liest die zugehoerigen Zeilen."""
    datei = pdf(ordner / name, *[textseite(z or [""]) if z is not None else papier() for z in seiten])
    for nr, zeilen in enumerate(seiten, 1):
        if zeilen is not None:
            vision.seite(datei, nr, zeilen)
    return datei


# --- Alle Dateien, nicht mehr vorhandene -------------------------------------------------------------------------

@braucht_gs
def test_nicht_mehr_vorhandene_dateien_zaehlen_und_erscheinen_nicht(ordner, vision, capsys):
    vision.seite(pdf(ordner / "Talblick-Rechnung.pdf", textseite()))
    weg = pdf(ordner / "scan_2.pdf", textseite([*BRIEF, "zwei"]))
    vision.seite(weg)
    auf.lauf(ordner, vision.optionen())
    assert "Dokument: sauber=2" in capsys.readouterr().out
    weg.unlink()
    auf.lauf(ordner, vision.optionen())
    assert "Dokument: sauber=1" in capsys.readouterr().out
    inhalt = (auf.ausgabe_ordner(ordner) / "uebersicht.html").read_text(encoding="utf-8")
    assert "scan_2.pdf" not in inhalt and "<h2>Dokument (1)</h2>" in inhalt
    assert len(auf.lade_stand(ordner)["dokumente"]) == 2              # kommt die Datei zurueck, ist sie fertig
    auf.einzelstufe("einteilen", ordner, vision.optionen(nur_scandatum=True))
    assert "Stand: nichts" in capsys.readouterr().out


# --- Eine Datei ist ein Dokument (Plan 03-05b, Entscheid 2026-11-27) -----------------------------------------

FUENF_STUFEN = ("vorsortieren", "lesen", "bewerten", "nachbessern", "einteilen")


def _baum(wurzel):
    """Ordner (None) und Dateien (Bytes) unter `wurzel`: «bytegleich und gleicher Baum»."""
    return {p.relative_to(wurzel).as_posix(): (p.read_bytes() if p.is_file() else None)
            for p in sorted(wurzel.rglob("*"))}


@braucht_gs
def test_lauf_ohne_trennen_und_zusammenfuehren(ordner, vision, capsys):
    zwei = _stapel(ordner, vision, f"{GEHEIM}.pdf", A1, A2, None, B1, A2)
    eins = _verteilt(ordner, vision, f"scan_20240312_141000_{GEHEIM}.pdf", [1, 2, 3, 4, 5])
    rest = _verteilt(ordner, vision, "scan_20240312_141500.pdf", [3, 4, 5, 6, 7, 7, 8])
    vorher = fingerabdruck(ordner)
    ergebnisse = auf.lauf(ordner, vision.optionen())
    assert auf.STUFEN == FUENF_STUFEN and tuple(ergebnisse) == FUENF_STUFEN
    assert fingerabdruck(ordner) == vorher
    for name in ("getrennt", "zusammengefuehrt"):
        assert not (ordner.parent / name).exists(), name
    stand = auf.lade_stand(ordner)
    assert sorted(e["pfad"] for e in stand["dokumente"].values()) == sorted(p.name for p in (zwei, eins, rest))
    assert "zusammenfuehren" not in stand
    assert not [k for e in stand["dokumente"].values() for k in e if k.startswith("trenn")]
    inhalt = (auf.ausgabe_ordner(ordner) / "uebersicht.html").read_text(encoding="utf-8")
    for alt in ("Getrennt", "Vielleicht zusammengelegt", "Zusammengeführt", "Unvollständig"):
        assert alt not in inhalt, alt
    aus = capsys.readouterr().out
    assert "Stufe 5" not in aus and "Stufe 6" not in aus and "getrennt" not in aus and GEHEIM not in aus


@braucht_gs
def test_alter_trennstand_wird_gelesen_und_ignoriert(ordner, vision, capsys):
    eins = _stapel(ordner, vision, "Talblick-Rechnung.pdf", BRIEF)
    zwei = _stapel(ordner, vision, "scan_2.pdf", [*BRIEF, "zwei"])
    auf.lauf(ordner, vision.optionen())
    sha1, sha2 = (hashlib.sha256(p.read_bytes()).hexdigest() for p in (eins, zwei))
    # Zwischenstaende, wie sie `aufbereiten` in der Trennzeit hinterliess, samt halber Reste eines Abbruchs.
    getrennt = ordner.parent / "getrennt"
    (getrennt / "Talblick-Rechnung-1a2b3c4d").mkdir(parents=True)
    pdf(getrennt / "Talblick-Rechnung-1a2b3c4d" / "Talblick-Rechnung-teil1.pdf", textseite(["Teil", "eins"]))
    (getrennt / ".teilung-abgebrochen").mkdir()
    (getrennt / ".teilung-abgebrochen" / "halb.pdf").write_bytes(b"%PDF-halb")
    zusammen = ordner.parent / "zusammengefuehrt"
    (zusammen / "talblick-5e6f7a8b").mkdir(parents=True)
    pdf(zusammen / "talblick-5e6f7a8b" / "talblick-5e6f7a8b.pdf", textseite(["Zusammen", "Seite 1"]))
    (zusammen / "talblick-5e6f7a8b" / "herkunft.json").write_text("{}", encoding="utf-8")
    (zusammen / ".zusammen-abgebrochen").mkdir()
    stand = auf.lade_stand(ordner)
    stand["dokumente"][sha1].update(trennung="getrennt", trenn_ordner="Talblick-Rechnung-1a2b3c4d",
                                    trenn_naehte=[2], trenn_grund="", trenn_fehlt=False)
    stand["dokumente"][sha2].update(trennung="markiert", trenn_ordner="", trenn_naehte=[1],
                                    trenn_grund="zweifel", trenn_fehlt=True)
    stand["zusammenfuehren"] = {"abgelegt": ["talblick-5e6f7a8b"], "berichte": [
        {"status": "zusammengefuehrt", "grund": "", "kopf": "Talblick", "n": 2, "ordner": "talblick-5e6f7a8b",
         "fehlend": [], "doppelt": [], "ungelesen": False,
         "quellen": [{"sha": sha1, "pfad": eins.name, "seiten": [[1, 1, False]]},
                     {"sha": sha2, "pfad": zwei.name, "seiten": [[2, 1, False]]}]}]}
    auf.sichere_stand(ordner, stand)
    alt = json.loads(json.dumps(stand))
    baeume = {name: _baum(ordner.parent / name) for name in ("getrennt", "zusammengefuehrt")}
    capsys.readouterr()
    auf.lauf(ordner, vision.optionen())
    auf.uebersicht(ordner)
    for name, baum in baeume.items():
        assert _baum(ordner.parent / name) == baum, name
    jetzt = auf.lade_stand(ordner)
    assert jetzt["zusammenfuehren"] == alt["zusammenfuehren"]
    assert sorted(jetzt["dokumente"]) == sorted(alt["dokumente"])          # die Teile sind keine Quellen
    for sha in (sha1, sha2):
        assert {k: v for k, v in jetzt["dokumente"][sha].items() if k.startswith("trenn")} == {
            k: v for k, v in alt["dokumente"][sha].items() if k.startswith("trenn")}
    inhalt = (auf.ausgabe_ordner(ordner) / "uebersicht.html").read_text(encoding="utf-8")
    assert "<h2>Dokument (2)</h2>" in inhalt
    for titel in ("Getrennt", "Vielleicht zusammengelegt", "Zusammengeführt"):
        assert titel not in inhalt, titel
    assert "getrennt" not in capsys.readouterr().out


def test_arbeitsziel_ist_kein_eingangsordner(tmp_path, monkeypatch):
    monkeypatch.setattr(auf, "pruefe_werkzeuge", lambda *a: None)
    (tmp_path / "aufbereitet").mkdir()
    with pytest.raises(auf.Abbruch):
        auf.lauf(tmp_path / "aufbereitet")
    # Ordner der Trennzeit sind gewoehnliche Ordner: verboten ist nur das Arbeitsziel selbst.
    for alt in ("getrennt", "zusammengefuehrt"):
        (tmp_path / alt).mkdir()
        assert auf._pruefe_ordner(tmp_path / alt) == (tmp_path / alt).resolve()


# --- Qualitaet: Masse und Urteil -------------------------------------------------------------------------------

import lokal_qualitaet as lq  # noqa: E402

SATZ = "Wir danken Ihnen sehr herzlich und stellen die Lieferung der Energie in Rechnung."
MUELL = "Wlr d4nk~n lhn3n s e h r h#rzl Di.gi.tec xqvz brtk |~ Rechn&ng"


def test_textmasse_trennen_sauber_von_salat():
    gut, schlecht = lq.textmasse(SATZ), lq.textmasse(MUELL)
    assert gut.wortartig == 1.0 and gut.salat == 0.0 and gut.bekannt > 0.7
    assert schlecht.wortartig < 0.5 and schlecht.salat > 0.4 and schlecht.bekannt < 0.4


def test_zahlen_abkuerzungen_und_adressen_sind_kein_salat():
    masse = lq.textmasse("CHF 1'482.35 am 12.01.2025, z.B. an M. Muster, St. Gallen, info@beispiel.ch 756 - 8,5 %")
    assert masse.salat == 0.0


@pytest.mark.parametrize("wort", ["Di.gi.tec", "R~chnung", "Re4hnung", "reChnung"])
def test_zerlegtes_und_verstuemmeltes_zaehlt_als_salat(wort):
    assert lq.textmasse(f"{wort} und").salat == 0.5


def test_bekannte_woerter_und_lexikon():
    assert lq.ist_bekannt("für") and lq.ist_bekannt("Fuer") and lq.ist_bekannt("Hausratversicherung")
    assert lq.ist_bekannt("assurance") and lq.ist_bekannt("pagamento") and not lq.ist_bekannt("Xylograph")
    woerter = {n: lq.lexikonwoerter("Quarzwerke Musterdorf") for n in "abc"} | {"d": lq.lexikonwoerter("nur hier")}
    haeufigkeit = lq.baue_lexikon(woerter)
    # Mindestens drei ANDERE Dokumente: fuer a sind es nur b und c, fuer d alle drei.
    assert "quarzwerke" not in lq.lexikon_fuer(haeufigkeit, woerter["a"])
    assert "quarzwerke" in lq.lexikon_fuer(haeufigkeit, woerter["d"])


def test_vision_stufen_0_3_0_5_und_1():
    def wert(konfidenz):
        ab, voll = lq.konfidenz_anteile([("abcd", konfidenz)])
        return lq.masse(SATZ, {"konfidenz": [ab, voll], "quelle": "vision"}).get("konfidenz_vision")

    assert (wert(0.3), wert(0.5), wert(1.0)) == (0.0, 0.5, None)      # 1.0 belegt nichts
    assert lq.konfidenz_anteile([("aaaaaaaaa", 1.0), ("b", 0.3)]) == (0.9, 0.9)       # nach Zeichen gewichtet

    def urteil(zeilen):
        ab, voll = lq.konfidenz_anteile(zeilen)
        return lq.urteile(lq.masse(SATZ, {"konfidenz": [ab, voll], "quelle": "vision"})).urteil

    assert urteil([("a" * 10, 1.0)]) == "sauber"
    assert urteil([("a" * 5, 1.0), ("b" * 5, 0.5)]) == "sauber"
    assert urteil([("a" * 10, 0.5)]) == "brauchbar"
    assert urteil([("a" * 6, 0.3), ("b" * 4, 1.0)]) == "schlecht"


def test_urteil_nennt_gruende_und_abstand():
    sauber = lq.urteile(lq.masse(SATZ, {"offene_tinte": 0.0}))
    offen = lq.urteile(lq.masse(SATZ, {"offene_tinte": 0.2}))
    weg = lq.urteile(lq.masse(SATZ, {"offene_tinte": 0.6, "zweit": 0.6}))
    assert (sauber.urteil, sauber.gruende) == ("sauber", ()) and sauber.abstand > 0
    assert (offen.urteil, offen.gruende) == ("brauchbar", ("tinte_ohne_zeile",)) and offen.abstand < 0
    assert (weg.urteil, weg.gruende) == ("schlecht", ("tinte_ohne_zeile", "zweite_lesung"))


def test_uebereinstimmung_zweier_lesungen():
    assert lq.uebereinstimmung(SATZ, SATZ) == 1.0
    assert lq.uebereinstimmung("Lieferung Energie Rechnung Auftrag", "Lieferung Energie") == 0.5
    assert lq.uebereinstimmung("ab 12", "Lieferung") is None


def test_offene_tinte_findet_ungelesene_bloecke_aber_keine_fotos():
    bild = ImageOps.grayscale(textseite())
    alles = [[(0, 0), (1, 0), (1, 1), (0, 1)]]
    oben = [[(0, 0), (1, 0), (1, 0.3), (0, 0.3)]]          # nur die ersten Zeilen sind «erkannt»
    assert lq.offene_tinte(bild, alles) == 0.0
    assert 0.3 < lq.offene_tinte(bild, oben) < 0.9
    assert lq.offene_tinte(bild, []) == 1.0
    assert lq.offene_tinte(Image.new("L", A4, 255), []) == 0.0
    flaeche = Image.new("L", A4, 255)
    ImageDraw.Draw(flaeche).rectangle((200, 300, 1000, 1200), fill=40)
    assert lq.offene_tinte(flaeche, []) < 1.01                    # nur die Kante bleibt, die Flaeche zaehlt nicht
    vergilbt = ImageOps.grayscale(textseite(farbe=60)).point(lambda p: p * 200 // 255)
    assert lq.offene_tinte(vergilbt, alles) == 0.0


def test_schwarzweiss_hebt_blasse_schrift_auf_vergilbtem_papier():
    verlauf = Image.linear_gradient("L").resize(A4).point(lambda p: 150 + p * 90 // 255)
    schrift = ImageOps.grayscale(textseite(farbe=0)).point(lambda p: 255 if p > 128 else 0)
    from PIL import ImageChops

    blass = ImageChops.subtract(verlauf, ImageOps.invert(schrift).point(lambda p: p * 60 // 255))
    sw = lq.schwarzweiss(blass.convert("RGB"))
    assert set(sw.getcolors() and [f for _, f in sw.getcolors()]) == {0, 255}
    schwarz = sum(n for n, f in sw.getcolors() if f == 0) / (sw.width * sw.height)
    soll = schrift.histogram()[0] / (sw.width * sw.height)
    assert 0.5 * soll < schwarz < 2 * soll


# --- Qualitaet: erfundene Stufen, wie bei der Eichung ------------------------------------------------------------

LANG = """Talblick Energie AG
Musterstrasse 12, 9999 Musterdorf
Musterdorf, 12. Januar 2025
Rechnung Nr. 20250117 fuer Ihre Wohnung
Sehr geehrte Damen und Herren
Wir danken Ihnen sehr herzlich fuer Ihren Auftrag
und stellen Ihnen die gelieferte Energie in Rechnung.
Die Aufstellung umfasst Strom, Wasser und Heizung
fuer die Monate Oktober, November und Dezember.
Der Betrag von CHF 482.35 ist innerhalb von
dreissig Tagen auf unser Konto zu bezahlen.
Bitte verwenden Sie dafuer den beiliegenden
Einzahlungsschein mit der Referenznummer.
Bei Fragen erreichen Sie unseren Kundendienst
jeweils von Montag bis Freitag am Vormittag.
Die naechste Ablesung findet im Maerz statt.
Wir wuenschen Ihnen ein gutes neues Jahr
und gruessen Sie freundlich aus Musterdorf.""".splitlines()


def _stufenseite(groesse=34, farbe=0, grund=255):
    bild = Image.new("L", A4, grund)
    zeichner, schrift = ImageDraw.Draw(bild), ImageFont.load_default(size=groesse)
    for i, zeile in enumerate(LANG):
        zeichner.text((110, 170 + 74 * i), zeile, fill=farbe, font=schrift)
    return bild


def _dpi(bild, dpi):
    return bild.resize((bild.width * dpi // 150, bild.height * dpi // 150), Image.Resampling.BOX)


def _verdeckt(bild):
    """Die untere Haelfte ist bis zur Unleserlichkeit verpixelt: Tinte ohne lesbare Zeile."""
    teil = bild.crop((0, 850, *bild.size))
    klein = teil.resize((teil.width // 9, teil.height // 9), Image.Resampling.BOX)
    neu = bild.copy()
    neu.paste(klein.resize(teil.size, Image.Resampling.NEAREST), (0, 850))
    return neu


STUFEN_ERWARTET = {
    "sauber": (lambda: _stufenseite(), {"sauber"}),
    "dpi150": (lambda: _dpi(_stufenseite(24), 150), {"sauber"}),
    "dpi100": (lambda: _dpi(_stufenseite(24), 100), {"sauber"}),
    "dpi75": (lambda: _dpi(_stufenseite(24), 75), {"sauber"}),
    "vergilbt": (lambda: ImageOps.colorize(_stufenseite(farbe=60, grund=215), (40, 25, 10),
                                           (225, 205, 150)).convert("L"), {"sauber"}),
    "schief": (lambda: _stufenseite().rotate(3, resample=Image.Resampling.BICUBIC, fillcolor=255), {"sauber"}),
    "verblasst": (lambda: _stufenseite(farbe=175, grund=235), {"sauber"}),
    "dpi50": (lambda: _dpi(_stufenseite(24), 50), {"schlecht", "brauchbar"}),
    "dpi45": (lambda: _dpi(_stufenseite(24), 45), {"schlecht"}),
    "stark_verblasst": (lambda: _stufenseite(farbe=225, grund=232).filter(ImageFilter.GaussianBlur(2)),
                        {"schlecht", "ohne_text"}),
    "halb_verdeckt": (lambda: _verdeckt(_stufenseite()), {"schlecht", "brauchbar"}),
}


@braucht_ocr
@pytest.mark.parametrize("stufe", list(STUFEN_ERWARTET))
def test_erfundene_stufen_treffen_ihr_urteil(tmp_path, stufe):
    bauen, erlaubt = STUFEN_ERWARTET[stufe]
    from reportlab.lib.utils import ImageReader

    # Immer eine A4-Seite: weniger Bildpunkte heissen weniger Aufloesung, nicht ein kleineres Blatt.
    blatt = reportlab_canvas.Canvas(str(tmp_path / "a.pdf"), pagesize=(595, 842))
    blatt.drawImage(ImageReader(bauen().convert("RGB")), 0, 0, width=595, height=842)
    blatt.save()
    (tmp_path / "bilder").mkdir()
    with Image.open(auf.rendere(tmp_path / "a.pdf", tmp_path / "bilder")[0]) as roh:
        seite = auf.bereite_seite(roh, 1)
    urteil = auf.dokumenturteil([seite], set())
    assert (urteil.urteil if urteil else "ohne_text") in erlaubt, (urteil, seite.werte)


# --- Qualitaet: Stufen im Lauf -----------------------------------------------------------------------------------

def _vseite(nr, text, art="text", **werte):
    return auf.Seite(nr, art, woerter=auf.plausible_woerter(text), text=text, lesung="vision",
                     werte={"quelle": "vision", "konfidenz": [1.0, 1.0], "offene_tinte": 0.0, **werte},
                     bild=Image.new("RGB", (10, 10)))


def test_dokumenturteil_aus_titelseite_und_mittel():
    lang = "\n".join([SATZ] * 6)
    assert auf.dokumenturteil([_vseite(1, lang), _vseite(2, lang)], set()).urteil == "sauber"
    # Rueckseite vorn: die beste der ersten zwei Seiten ist die Titelseite; das Mittel leidet nur wenig.
    kurz_schlecht = _vseite(1, SATZ[:40], konfidenz=[0.0, 0.0])
    assert auf.dokumenturteil([kurz_schlecht, _vseite(2, "\n".join([SATZ] * 20))], set()).urteil == "sauber"
    # Eine gute Titelseite rettet kein schlechtes Dokument.
    rest = [_vseite(n, lang, konfidenz=[0.2, 0.0]) for n in (2, 3, 4)]
    assert auf.dokumenturteil([_vseite(1, lang), *rest], set()).urteil == "schlecht"
    unklar = _vseite(1, "ab", art="unklar")
    assert auf.dokumenturteil([unklar], set()).gruende == ("kaum_sichere_woerter",)
    assert auf.dokumenturteil([auf.Seite(1, "bild")], set()) is None


def test_bessere_lesung_gewinnt_nach_qualitaet_nicht_nach_wortzahl():
    gut = _vseite(1, "\n".join([SATZ] * 3))
    viel_muell = _vseite(1, "\n".join([SATZ] * 3 + [MUELL] * 6), konfidenz=[0.4, 0.1])
    wenig_perfekt = _vseite(1, SATZ)
    unsicher = _vseite(1, "\n".join([SATZ] * 3), konfidenz=[0.5, 0.2])
    assert auf.plausible_woerter(viel_muell.text) > auf.plausible_woerter(gut.text)
    assert not auf.besser(viel_muell, gut, set())
    assert not auf.besser(wenig_perfekt, gut, set())           # viel weniger Text verliert immer
    assert auf.besser(gut, unsicher, set()) and not auf.besser(unsicher, gut, set())
    assert not auf.besser(gut, gut, set())
    assert auf.besser(_vseite(1, "\n".join([SATZ] * 4)), gut, set())      # gleich gut, deutlich mehr
    assert auf.besser(gut, _vseite(1, "ab", art="unklar"), set()) and auf.besser(gut, None, set())


MITTEL = {"konfidenz": 0.5}        # Vision halb sicher: die Woerter zaehlen, sauber ist das nicht


@braucht_gs
@pytest.mark.parametrize(("ab_versuch", "geholfen"), [(1, "sw_300"), (2, "grau_300")])
def test_nachbessern_in_hoechstens_zwei_versuchen(ordner, vision, capsys, ab_versuch, geholfen):
    vision.seite(pdf(ordner / "scan_1.pdf", textseite()))
    schwach = pdf(ordner / "scan_2.pdf", textseite([*BRIEF, "zwei"]))
    # Viele Woerter, aber unsicher: «Text» nach der Wortzahl, schlecht nach der Qualitaet.
    vision.seite(schwach, **MITTEL, gross_ab=3000, gross_zeilen=BRIEF, ab_versuch=ab_versuch)
    ergebnisse = auf.lauf(ordner, vision.optionen())
    assert (ergebnisse["bewerten"]["hinein"], ergebnisse["nachbessern"]["hinein"]) == (2, 1)
    assert ergebnisse["nachbessern"][f"besser_mit_{geholfen}"] == 1
    eintrag = eintraege(ordner)["scan_2.pdf"]
    assert (eintrag["urteil_vorher"], eintrag["urteil"], eintrag["versuch"]) == ("brauchbar", "sauber", ab_versuch)
    assert "konfidenz" in eintrag["gruende_vorher"] and eintrag["gruende"] == []
    assert eintrag["seiten"][0]["geholfen"] == geholfen and eintrag["offen"] == ""
    aus = capsys.readouterr().out
    assert "Qualitaet vor dem Nachbessern: sauber=1 brauchbar=1 schlecht=0" in aus
    assert "Qualitaet nach dem Nachbessern: sauber=2 brauchbar=0 schlecht=0" in aus
    assert "konfidenz=50%" in aus
    with Image.open(auf.ausgabe_ordner(ordner) / eintrag["seiten"][0]["bild"]) as bild:
        assert len(bild.convert("L").getcolors(256)) > 2      # gezeigt wird nie die Schwarzweiss-Fassung
    assert f"nachgebessert mit {geholfen}" in (auf.ausgabe_ordner(ordner) / "uebersicht.html").read_text()


@braucht_gs
def test_ohne_besserung_bleibt_die_alte_lesung_nach_zwei_versuchen(ordner, vision):
    datei = pdf(ordner / "scan_1.pdf", textseite())
    vision.seite(datei, **MITTEL, gross_ab=3000, gross_zeilen=BRIEF[:2])
    ergebnisse = auf.lauf(ordner, vision.optionen())
    eintrag = eintraege(ordner)["scan_1.pdf"]
    assert (eintrag["urteil"], eintrag["versuch"], eintrag["offen"]) == ("brauchbar", 2, "")
    assert "Kundendienst" in textdatei(ordner, "scan_1.pdf") and eintrag["seiten"][0]["geholfen"] == ""
    sha = hashlib.sha256(datei.read_bytes()).hexdigest()
    kanten = [int(z.split()[2]) for z in vision.protokoll if z.startswith(f"seite {sha}")]
    assert len(kanten) == 3 and kanten[0] < 2100 and min(kanten[1:]) >= 3000
    assert not any(k.startswith("besser_mit") for k in ergebnisse["nachbessern"])
    assert seitenordner(ordner) == []
    assert all(z["hinein"] == 0 for z in auf.lauf(ordner, vision.optionen()).values())


def _wie_frueher(ordner):
    """Der Stand, wie ihn die vorige Fassung hinterliess: ohne Messwerte und Urteile, alles fertig."""
    stand = auf.lade_stand(ordner)
    for eintrag in stand["dokumente"].values():
        for name in ("urteil", "gruende", "abstand", "urteil_vorher", "gruende_vorher", "versuch", "danach",
                     "versuch_vorbereitet", "gebessert", "bewertung"):
            eintrag.pop(name, None)
        for seite in eintrag["seiten"]:
            for name in ("werte", "geholfen", "urteil", "gruende"):
                seite.pop(name, None)
    auf.sichere_stand(ordner, stand)


@braucht_gs
def test_alter_stand_wird_neu_bewertet_nur_gelesene_seiten_nochmals(ordner, vision, modell, capsys):
    modell.da, modell.einteilung = True, "sonstiges"
    vision.seite(pdf(ordner / "scan_1.pdf", textseite(), papier()))
    vision.seite(pdf(ordner / "scan_2.pdf", textseite(PLAUDEREI)), zeilen=PLAUDEREI)
    pdf(ordner / "scan_3.pdf", foto())
    pdf(ordner / "scan_4.pdf", papier())
    auf.lauf(ordner, vision.optionen())
    _wie_frueher(ordner)
    vorher = {n: (e["einteilung"], e["einteilung_von"], e["gruppe"]) for n, e in eintraege(ordner).items()}
    start, fragen = len(vision.protokoll), len(modell.aufrufe)
    ergebnisse = auf.lauf(ordner, vision.optionen())
    gelesen = [z for z in vision.protokoll[start:] if z.startswith("seite")]
    assert len(gelesen) == 2                       # je die eine gelesene Seite; leere und das Foto nie
    assert ergebnisse["bewerten"]["hinein"] == 4 and ergebnisse["bewerten"]["seiten_neu_gemessen"] == 2
    assert [ergebnisse[n]["hinein"] for n in ("vorsortieren", "lesen", "nachbessern", "einteilen")] == [0] * 4
    assert len(modell.aufrufe) == fragen + 1                  # nur die Selbstprobe
    stand = eintraege(ordner)
    assert {n: (e["einteilung"], e["einteilung_von"], e["gruppe"]) for n, e in stand.items()} == vorher
    assert [stand[f"scan_{n}.pdf"]["urteil"] for n in range(1, 5)] == ["sauber", "sauber", "ohne_text", "ohne_text"]
    assert seitenordner(ordner) == []
    assert "ohne_text=2" in capsys.readouterr().out


@braucht_gs
def test_alter_stand_ohne_vision_haelt_an_und_verliert_nichts(ordner, vision):
    vision.seite(pdf(ordner / "scan_1.pdf", textseite()))
    auf.lauf(ordner, vision.optionen())
    _wie_frueher(ordner)
    vorher = auf.lade_stand(ordner)
    vision.stelle("sandbox")
    with pytest.raises(auf.Angehalten):
        auf.lauf(ordner, vision.optionen())
    assert auf.lade_stand(ordner) == vorher
    vision.stelle("normal")
    subprocess.run([str(vision.pfad)], check=True, env={})
    vision.stelle("sandbox")
    auf.lauf(ordner, vision.optionen())
    assert eintraege(ordner)["scan_1.pdf"]["urteil"] == "sauber"


@braucht_ocr
def test_zweite_lesung_nur_wo_nicht_klar_gut(ordner, vision, monkeypatch):
    gut = pdf(ordner / "scan_1.pdf", textseite())
    maessig = pdf(ordner / "scan_2.pdf", textseite([*BRIEF, "zwei"]))
    vision.seite(gut)
    vision.seite(maessig, konfidenz=0.5)
    auf.lauf(ordner, vision.optionen())
    stand = eintraege(ordner)
    assert "zweit" not in stand["scan_1.pdf"]["seiten"][0]["werte"]
    assert stand["scan_2.pdf"]["seiten"][0]["werte"]["zweit"] > 0.7


@braucht_gs
def test_lexikon_bleibt_in_aufbereitet(ordner, vision):
    for i in range(4):
        vision.seite(pdf(ordner / f"scan_{i}.pdf", textseite([*BRIEF, f"Beleg {i}"])), zeilen=[*BRIEF, "Quarzwerke"])
    auf.lauf(ordner, vision.optionen())
    datei = auf.ausgabe_ordner(ordner) / "lexikon.json"
    assert json.loads(datei.read_text())["quarzwerke"] == 4 and stat.S_IMODE(datei.stat().st_mode) == 0o600


def test_uebersicht_zeigt_urteil_grund_und_hoechstens_zwoelf_grenzfaelle(ordner):
    ziel = auf.ausgabe_ordner(ordner)
    ziel.mkdir()
    dokumente = {}
    for i in range(-10, 10):
        name = f"scan_{i + 20}.pdf"
        (ordner / name).write_bytes(name.encode())
        abstand = i / 10 + 0.05
        dokumente[hashlib.sha256(name.encode()).hexdigest()] = {
            "pfad": name, "gruppe": "lesbar", "offen": "", "einteilung": "dokument", "einteilung_von": "regel",
            "einteilung_fehlt": False, "seiten_gesamt": 1, "urteil": "sauber" if abstand >= 0 else "brauchbar",
            "gruende": [] if abstand >= 0 else ["tinte_ohne_zeile"], "abstand": abstand,
            "seiten": [_seiteneintrag(1, "text", woerter=30)]}
    auf.sichere_stand(ordner, {"schema": auf.SCHEMA_STAND, "dokumente": dokumente})
    auf.uebersicht(ordner)
    inhalt = (ziel / "uebersicht.html").read_text(encoding="utf-8")
    assert "<h2>Grenzfälle (12): 6 knapp über, 6 knapp unter «sauber»</h2>" in inhalt
    teil = inhalt.split("<h2>Grenzfälle")[1].split("<h2>")[0]
    zahlen = [float(x) for x in __import__("re").findall(r"Abstand zur Grenze ([+-][\d.]+)", teil)]
    assert zahlen == sorted(zahlen, reverse=True) and zahlen[0] == 0.55 and zahlen[-1] == -0.55
    assert "Qualität brauchbar (Tinte ohne Lesung)" in inhalt and "Qualität sauber" in inhalt


# --- Tinte ohne Zeile: nur schriftartige Flaechen ----------------------------------------------------------------

def _briefbild(zeilen=None):
    bild = Image.new("RGB", A4, "white")
    zeichner, schrift = ImageDraw.Draw(bild), ImageFont.load_default(size=30)
    for i, zeile in enumerate(zeilen or LANG[:12]):
        zeichner.text((110, 330 + 62 * i), zeile, fill="black", font=schrift)
    return bild


def _kaesten(zeilen=None):
    """Die wahren Kaesten der gesetzten Zeilen, als Anteile: so liest eine fehlerfreie Texterkennung."""
    zeichner, schrift = ImageDraw.Draw(Image.new("L", A4)), ImageFont.load_default(size=30)
    kaesten = []
    for i, zeile in enumerate(zeilen or LANG[:12]):
        x0, y0, x1, y1 = zeichner.textbbox((110, 330 + 62 * i), zeile, font=schrift)
        kaesten.append([(x0 / A4[0], y0 / A4[1]), (x1 / A4[0], y0 / A4[1]), (x1 / A4[0], y1 / A4[1]),
                        (x0 / A4[0], y1 / A4[1])])
    return kaesten


def _logo(bild):
    z = ImageDraw.Draw(bild)
    z.ellipse((110, 80, 250, 220), fill="black")
    z.ellipse((140, 110, 220, 190), outline="white", width=14)
    z.rectangle((270, 90, 330, 210), fill=(40, 40, 40))
    z.text((350, 110), "TE", font=ImageFont.load_default(size=100), fill="black")


def _wappen(bild):
    z = ImageDraw.Draw(bild)
    z.line([(560, 80), (700, 80), (700, 180), (630, 260), (560, 180), (560, 80)], fill="black", width=7)
    z.line((560, 80, 700, 200), fill="black", width=6)
    z.ellipse((600, 110, 660, 170), outline="black", width=6)
    z.polygon([(630, 185), (655, 225), (605, 225)], fill="black")


def _unterschrift(bild):
    import math

    z = ImageDraw.Draw(bild)
    punkte = [(150 + t * 3, 1300 + 55 * math.sin(t / 7) + 25 * math.sin(t / 2.3)) for t in range(150)]
    z.line(punkte, fill=(25, 25, 25), width=4, joint="curve")
    z.line((140, 1370, 640, 1290), fill=(25, 25, 25), width=3)


def _tabelle(bild):
    z = ImageDraw.Draw(bild)
    for y in range(1180, 1501, 80):
        z.line((110, y, 1130, y), fill="black", width=3)
    for x in (110, 480, 800, 1130):
        z.line((x, 1180, x, 1500), fill="black", width=3)
    z.rectangle((80, 280, 1160, 1560), outline="black", width=4)


def _stempel(farbe):
    def setze(bild):
        maske = Image.new("L", (700, 220), 0)
        z = ImageDraw.Draw(maske)
        z.rectangle((5, 5, 694, 214), outline=255, width=10)
        z.text((60, 45), "BEZAHLT", fill=255, font=ImageFont.load_default(size=120))
        maske = maske.rotate(14, expand=True)
        bild.paste(Image.new("RGB", maske.size, farbe), (420, 1180), maske)
    return setze


def _kleines_foto(bild):
    grau = Image.linear_gradient("L").resize((420, 300)).point(lambda p: 30 + p // 2)
    z = ImageDraw.Draw(grau)
    for i in range(12):
        z.ellipse((i * 30, 80 + (i % 3) * 50, i * 30 + 90, 170 + (i % 3) * 50), fill=40 + i * 15)
    bild.paste(grau.convert("RGB"), (700, 1200))


def _markierung(bild):
    """Farbige Schrift in Zeilenhoehe, etwa ein farbiger Aufdruck."""
    z = ImageDraw.Draw(bild)
    for i in range(3):
        z.text((110, 1250 + 62 * i), LANG[i + 3], fill=(200, 30, 40), font=ImageFont.load_default(size=30))


SCHMUCK = {
    "logo": [_logo], "wappen": [_wappen], "unterschrift": [_unterschrift], "tabellenlinien_rahmen": [_tabelle],
    "stempel_schwarz": [_stempel((20, 20, 20))], "stempel_rot": [_stempel((200, 30, 40))], "foto": [_kleines_foto],
    "farbige_schrift": [_markierung],
    "alles": [_stempel((190, 30, 40)), _tabelle, _logo, _wappen, _unterschrift],
}


@pytest.mark.parametrize("name", list(SCHMUCK))
def test_schmuck_ist_keine_ungelesene_schrift(name):
    bild = _briefbild()
    for setze in SCHMUCK[name]:
        setze(bild)
    assert lq.offene_tinte(bild, _kaesten()) <= 0.02


@pytest.mark.parametrize("schmuck", [False, True])
@pytest.mark.parametrize(("erkannt", "von", "bis"), [(10, 0.10, 0.25), (6, 0.40, 0.60), (0, 0.95, 1.0)])
def test_wirklich_ungelesener_textblock_zaehlt(erkannt, von, bis, schmuck):
    bild = _briefbild()
    if schmuck:
        for setze in SCHMUCK["alles"]:
            setze(bild)
    kaesten = _kaesten()[:erkannt]
    wert = lq.offene_tinte(bild, kaesten)
    if schmuck and not erkannt:
        assert wert > 0.9
    elif not schmuck or erkannt:
        assert von <= wert <= bis, wert


@pytest.mark.parametrize("lage", [90, 180, 270])
def test_ungelesener_block_auch_in_gedrehter_lage(lage):
    bild, kaesten = _briefbild(), _kaesten()[:6]
    zurueck = (360 - lage) % 360
    wert = lq.offene_tinte(bild.rotate(lage, expand=True), lq.gedreht(kaesten, lage), zurueck)
    assert abs(wert - lq.offene_tinte(bild, kaesten)) < 0.03


# --- Zweite Lesung, PDF-Text -------------------------------------------------------------------------------------

def test_zweite_lesung_zaehlt_nur_bei_unsicherem_vision():
    werte = {"quelle": "vision", "konfidenz": [1.0, 1.0], "zweit": 0.2}
    assert "zweite_lesung" not in lq.masse(SATZ, werte)
    assert lq.urteile(lq.masse(SATZ, werte)).urteil == "sauber"
    unsicher = {**werte, "konfidenz": [0.8, 0.3]}                     # Konfidenz nicht gut
    assert lq.urteile(lq.masse(SATZ, unsicher)).gruende == ("konfidenz", "zweite_lesung")
    fremd = "Quarzit Zirbel Brontal Wexford Klamath Dornig"           # kaum bekannte Woerter
    assert "zweite_lesung" in lq.masse(fremd, werte)


def test_die_beiden_grenzfaelle_sind_jetzt_klar_sauber():
    """Nachgestellt aus den Zahlen: 14 von 15 Funden wortartig, Konfidenz 1.0, zweite Lesung 0.97."""
    text = "Talblick Energie Mahnung Wir danken Ihnen fuer die Zahlung der Rechnung vom Januar bis xq"
    u = lq.urteile(lq.masse(text, {"quelle": "vision", "konfidenz": [1.0, 1.0], "offene_tinte": 0.011, "zweit": 0.97}))
    assert u.urteil == "sauber" and u.abstand > 0.5


@pytest.mark.parametrize(("pdftext", "gelesen", "gut"), [
    ("\n".join([SATZ] * 3), "\n".join([SATZ] * 3), True),
    ("\n".join([SATZ] * 3), "", True),                                    # Texterkennung fand nichts
    (SATZ, SATZ, False),                                                  # zu wenig Woerter
    ("\n".join([MUELL] * 3), SATZ, False),                                # Salat
    ("\n".join([SATZ] * 3), "\n".join([SATZ] * 6), False),               # deckt die Textflaeche nicht
    ("\n".join([SATZ] * 3), "Police Hausrat Versicherung Praemie Deckung Schaden Gebaeude Mobiliar", False),
])
def test_pdf_ist_gut(pdftext, gelesen, gut):
    assert lq.pdf_ist_gut(pdftext, gelesen) is gut


def test_guter_pdftext_macht_sofort_sauber_schlechter_weicht_vision():
    lang = "\n".join([SATZ] * 3)
    seite = _vseite(1, lang, konfidenz=[0.2, 0.0], offene_tinte=0.9)
    gut = auf._mit_pdftext(seite, lang)
    assert (gut.lesung, gut.werte["pdf_gut"]) == ("pdftext", True)
    assert auf.seitenurteil(gut, set()).urteil == "sauber" and auf.dokumenturteil([gut], set()).urteil == "sauber"
    # Schlechter als Vision: mehr Woerter allein genuegen nicht mehr.
    schlecht = auf._mit_pdftext(_vseite(1, lang), "\n".join([lang, MUELL, MUELL]))
    assert schlecht.lesung == "vision"
    mager = auf._mit_pdftext(_vseite(1, "ab", art="unklar"), "Quarzit Zirbel Brontal Wexford Klamath Dornig " * 3)
    assert (mager.lesung, mager.werte["pdf_gut"]) == ("pdftext", False)   # Notbehelf, wird normal beurteilt


def _digital(pfad, zeilen=None):
    """Digital erzeugtes Schreiben mit Textebene."""
    blatt = reportlab_canvas.Canvas(str(pfad))
    for i, zeile in enumerate(zeilen or LANG):
        blatt.drawString(60, 780 - 24 * i, zeile)
    blatt.showPage()
    blatt.save()
    return pfad


def _wie_vorige_fassung(ordner, tinte=0.5, lesung=None):
    """Der Stand der vorigen Fassung: Werte ohne Kaesten, altes Tintenmass, keine Fassung der Bewertung."""
    stand = auf.lade_stand(ordner)
    for eintrag in stand["dokumente"].values():
        eintrag.pop("bewertung", None)
        for seite in eintrag["seiten"]:
            werte = seite.get("werte")
            if werte:
                for name in ("kaesten", "tinte_mass", "pdf_gut"):
                    werte.pop(name, None)
                werte["offene_tinte"] = tinte
                if lesung and seite["lesung"] == "pdftext":
                    seite["lesung"] = lesung
                    werte.update(quelle="vision", konfidenz=[1.0, 1.0])
    auf.sichere_stand(ordner, stand)


@braucht_gs
def test_neubewertung_liest_nur_wo_die_alte_tinte_ueber_der_grenze_lag(ordner, vision, capsys):
    for nr in (1, 2):
        vision.seite(pdf(ordner / f"scan_{nr}.pdf", textseite([*BRIEF, f"Beleg {nr}"])))
    auf.lauf(ordner, vision.optionen())
    _wie_vorige_fassung(ordner, tinte=0.05)                       # lag unter der Grenze: nichts zu lesen
    start = len(vision.protokoll)
    ergebnisse = auf.lauf(ordner, vision.optionen())
    assert ergebnisse["bewerten"]["hinein"] == 2
    assert not any(z.startswith("seite") for z in vision.protokoll[start:])
    _wie_vorige_fassung(ordner, tinte=0.5)
    texte = [textdatei(ordner, f"scan_{n}.pdf") for n in (1, 2)]
    ergebnisse = auf.lauf(ordner, vision.optionen())
    assert ergebnisse["bewerten"]["seiten_tinte_neu_gemessen"] == 2
    assert [textdatei(ordner, f"scan_{n}.pdf") for n in (1, 2)] == texte          # die Lesung bleibt
    seite = eintraege(ordner)["scan_1.pdf"]["seiten"][0]
    assert seite["werte"]["offene_tinte"] == 0.0 and seite["werte"]["kaesten"] and seite["urteil"] == "sauber"
    assert ergebnisse["nachbessern"]["hinein"] == 0 and seitenordner(ordner) == []
    start = len(vision.protokoll)
    assert auf.lauf(ordner, vision.optionen())["bewerten"]["hinein"] == 0
    assert not any(z.startswith("seite") for z in vision.protokoll[start:])


@braucht_gs
def test_neubewertung_nimmt_guten_pdftext_ohne_neues_lesen(ordner, vision):
    datei = _digital(ordner / "scan_1.pdf")
    vision.seite(datei, zeilen=LANG)
    auf.lauf(ordner, vision.optionen())
    assert eintraege(ordner)["scan_1.pdf"]["seiten"][0]["lesung"] == "pdftext"
    _wie_vorige_fassung(ordner, tinte=0.5, lesung="vision")       # frueher galt Vision, mit viel «Tinte»
    start = len(vision.protokoll)
    ergebnisse = auf.lauf(ordner, vision.optionen())
    eintrag = eintraege(ordner)["scan_1.pdf"]
    assert (eintrag["seiten"][0]["lesung"], eintrag["urteil"]) == ("pdftext", "sauber")
    assert ergebnisse["bewerten"]["seiten_mit_gutem_pdftext"] == 1
    assert not any(z.startswith("seite") for z in vision.protokoll[start:])
    assert "Grenzfälle" not in (auf.ausgabe_ordner(ordner) / "uebersicht.html").read_text(encoding="utf-8")


def test_gruende_je_urteil_werden_ausgegeben():
    eintraege_ = [{"urteil": "brauchbar", "gruende": ["konfidenz"]},
                  {"urteil": "brauchbar", "gruende": ["konfidenz", "tinte_ohne_zeile"]},
                  {"urteil": "schlecht", "gruende": ["kaum_sichere_woerter"]}, {"urteil": "sauber", "gruende": []}]
    zeilen = auf.qualitaetszeile(eintraege_, False).splitlines()
    assert zeilen[0].startswith("Qualitaet nach dem Nachbessern: sauber=1 brauchbar=2 schlecht=1")
    assert zeilen[1:] == ["  brauchbar (n=2): konfidenz=100% tinte_ohne_zeile=50%",
                          "  schlecht (n=1): kaum_sichere_woerter=100%"]


# --- Ghostscript-Fehler benennen ---------------------------------------------------------------------------------

@pytest.mark.parametrize(("code", "ausgabe", "art"), [
    (1, b"This file requires a password for access.", "passwort"),
    (1, f"Error: /syntaxerror in {GEHEIM}".encode(), "beschaedigt"),
    (1, b"irgendetwas", "code_1"), (-9, b"", "signal"),
])
def test_gs_fehlerart_ist_eine_feste_kategorie(code, ausgabe, art):
    assert auf.gs_fehlerart(code, ausgabe) == art


@pytest.mark.parametrize(("seiten", "art"), [(0, "code_1_ohne_seiten"), (2, "code_1_2_seiten")])
def test_gs_fehler_haelt_art_und_gerenderte_seiten_fest(tmp_path, monkeypatch, seiten, art):
    from types import SimpleNamespace

    def scheitert(befehl, **kwargs):
        for i in range(seiten):
            (tmp_path / f"s{i + 1:02d}.png").write_bytes(b"x")
        return SimpleNamespace(returncode=1, stdout=GEHEIM.encode(), stderr=b"")

    monkeypatch.setattr(auf, "_werkzeug", lambda name: name)
    monkeypatch.setattr(auf.subprocess, "run", scheitert)
    with pytest.raises(auf.WerkzeugFehler) as fehler:
        auf.rendere(tmp_path / "a.pdf", tmp_path)
    assert fehler.value.art == art and GEHEIM not in str(fehler.value)


def test_alter_werkzeugfehler_wird_einmal_nachgeholt_und_benannt(ordner, monkeypatch, capsys):
    (ordner / "scan_1.pdf").write_bytes(b"x")

    def scheitert(*args):
        raise auf.WerkzeugFehler("Ghostscript", "code_1_ohne_seiten")

    monkeypatch.setattr(auf, "pruefe_werkzeuge", lambda *a: None)
    monkeypatch.setattr(auf, "sortiere_grob", scheitert)
    auf.einzelstufe("vorsortieren", ordner, auf.Optionen())
    assert "fehler_art_code_1_ohne_seiten=1" in capsys.readouterr().out
    assert auf.einzelstufe("vorsortieren", ordner, auf.Optionen())["hinein"] == 0
    stand = auf.lade_stand(ordner)
    next(iter(stand["dokumente"].values())).pop("fehler_art")          # so hinterliess es die vorige Fassung
    auf.sichere_stand(ordner, stand)
    assert auf.einzelstufe("vorsortieren", ordner, auf.Optionen())["hinein"] == 1
    assert auf.einzelstufe("vorsortieren", ordner, auf.Optionen())["hinein"] == 0
    assert eintraege(ordner)["scan_1.pdf"]["fehler_art"] == "code_1_ohne_seiten"


# --- Vision-Konfidenz 1.0, Schrift ------------------------------------------------------------------------------

def test_volle_vision_konfidenz_macht_nichts_sauber():
    werte = {"quelle": "vision", "konfidenz": [1.0, 1.0], "offene_tinte": 0.0}
    fremd = "Quarzit Zirbel Brontal Wexford Klamath Dornig"           # liest Vision «sicher», ist aber unbekannt
    assert lq.urteile(lq.masse(fremd, werte)).urteil == "schlecht"
    assert lq.urteile(lq.masse(MUELL, werte)).urteil == "schlecht"
    sauber = lq.urteile(lq.masse(SATZ, werte))
    ohne = lq.urteile(lq.masse(SATZ, {"quelle": "vision", "offene_tinte": 0.0}))
    assert sauber == ohne and sauber.urteil == "sauber"
    # Unter 1.0 zaehlt sie weiter.
    assert lq.urteile(lq.masse(SATZ, {**werte, "konfidenz": [0.3, 0.2]})).gruende == ("konfidenz",)


def test_vergleich_zweier_lesungen_belohnt_keine_konfidenz_unter_eins():
    lang = "\n".join([SATZ] * 3)
    voll, fast = _vseite(1, lang), _vseite(1, lang, konfidenz=[0.99, 0.99])
    assert not auf.besser(fast, voll, set()) and not auf.besser(voll, fast, set())
    assert auf.besser(voll, _vseite(1, lang, konfidenz=[0.5, 0.0]), set())


@braucht_gs
@pytest.mark.parametrize("schrift", ["handschrift"])
def test_handschrift_ist_eine_eigene_gruppe_auch_wenn_regeln_entscheiden(ordner, vision, modell, schrift, capsys):
    modell.da, modell.schrift = True, schrift
    vision.seite(pdf(ordner / "scan_1.pdf", textseite()))            # lesbar, nach Regeln ein Dokument
    ergebnisse = auf.lauf(ordner, vision.optionen())
    eintrag = eintraege(ordner)["scan_1.pdf"]
    assert (eintrag["gruppe"], eintrag["lesbarkeit"], eintrag["schrift"]) == ("handschrift", "lesbar", schrift)
    assert (eintrag["einteilung"], eintrag["einteilung_von"]) == ("dokument", "regel")
    assert len(modell.dokumentfragen) == 1 and modell.dokumentfragen[0]["format"]["required"] == ["schrift"]
    assert ergebnisse["einteilen"][f"schrift_{schrift}"] == 1
    assert "Handschrift: sauber=1" in capsys.readouterr().out
    inhalt = (auf.ausgabe_ordner(ordner) / "uebersicht.html").read_text(encoding="utf-8")
    assert "<h2>Handschrift (1)</h2><h3>Sauber (1)" in inhalt and "<h2>Dokument (0)</h2>" in inhalt


# --- «gemischt»: gedruckt, wo der gedruckte Text das Dokument traegt ----------------------------------------------

def _gemischt_eintrag(**mehr):
    seiten = [{"nr": 1, "art": "text", "woerter": 40}]
    return {"gruppe": "lesbar", "offen": "", "urteil": "sauber", "seiten": seiten, **mehr}


TRAGEND = "\n".join(BRIEF)
OHNE_KOPF = "\n".join(PLAUDEREI)


@pytest.mark.parametrize(("aenderung", "text", "wirksam"), [
    ({}, TRAGEND, "gedruckt"),                                              # Briefkopf, nur unterschrieben
    ({"urteil": "brauchbar"}, TRAGEND, "gedruckt"),
    ({}, "Anmeldung zum Vertrag\n" + OHNE_KOPF, "gedruckt"),                 # nur gedruckter Titel
    ({}, OHNE_KOPF, "gemischt"),                                            # weder Kopf noch Titel
    ({"urteil": "schlecht"}, TRAGEND, "gemischt"),
    ({"gruppe": "wenig_text"}, TRAGEND, "gemischt"),
    ({"gruppe": "handschrift_oder_schlecht"}, TRAGEND, "gemischt"),
    ({"seiten": [{"nr": 1, "art": "text", "woerter": auf.TRAGEND_WOERTER - 1}]}, TRAGEND, "gemischt"),
])
def test_gemischt_zaehlt_nur_mit_tragendem_gedrucktem_text_als_gedruckt(aenderung, text, wirksam):
    eintrag = _gemischt_eintrag(**aenderung)
    unten = eintrag["gruppe"]
    auf._setze_schrift(eintrag, "gemischt", [text])
    assert (eintrag["schrift"], eintrag["schrift_modell"]) == (wirksam, "gemischt")
    if wirksam == "gedruckt":
        assert eintrag["gruppe"] == unten and "lesbarkeit" not in eintrag
    else:
        assert (eintrag["gruppe"], eintrag["lesbarkeit"]) == ("handschrift", unten)


def test_handschrift_bleibt_handschrift_auch_mit_briefkopf():
    eintrag = _gemischt_eintrag()
    auf._setze_schrift(eintrag, "handschrift", [TRAGEND])
    assert (eintrag["gruppe"], eintrag["schrift"]) == ("handschrift", "handschrift")


@braucht_gs
def test_vorhandene_gemischte_werden_ohne_modell_und_ohne_lesen_neu_eingeordnet(ordner, vision, modell,
                                                                                monkeypatch, capsys):
    modell.da = True
    vision.seite(pdf(ordner / "scan_1.pdf", textseite()))                         # gedruckter Brief
    vision.seite(pdf(ordner / "scan_2.pdf", textseite(PLAUDEREI)), zeilen=PLAUDEREI)
    auf.lauf(ordner, vision.optionen())
    stand = auf.lade_stand(ordner)
    for eintrag in stand["dokumente"].values():                 # so hinterliess es die vorige Fassung
        eintrag.pop("schrift_modell", None)
        eintrag.update(schrift="gemischt", lesbarkeit=eintrag["gruppe"], gruppe="handschrift")
    auf.sichere_stand(ordner, stand)
    start, fragen = len(vision.protokoll), len(modell.aufrufe)
    capsys.readouterr()
    modell.da = False
    monkeypatch.setattr(auf, "rendere", lambda *a, **k: pytest.fail("keine Seite neu"))
    zahlen = auf.einzelstufe("einteilen", ordner, vision.optionen(ohne_modell=True))
    assert (zahlen["gemischt_als_gedruckt"], zahlen["gemischt_als_handschrift"], zahlen["hinein"]) == (1, 1, 0)
    assert len(modell.aufrufe) == fragen and vision.protokoll[start:] == []
    brief, privat = eintraege(ordner)["scan_1.pdf"], eintraege(ordner)["scan_2.pdf"]
    assert (brief["gruppe"], brief["schrift"], brief["schrift_modell"]) == ("lesbar", "gedruckt", "gemischt")
    assert "lesbarkeit" not in brief
    assert (privat["gruppe"], privat["schrift"], privat["lesbarkeit"]) == ("handschrift", "gemischt", "lesbar")
    assert "Handschrift: sauber=1" in capsys.readouterr().out
    datei = auf.ausgabe_ordner(ordner) / "stand.json"
    vorher = datei.stat().st_mtime_ns
    auf.einzelstufe("einteilen", ordner, vision.optionen(ohne_modell=True))
    assert datei.stat().st_mtime_ns == vorher                    # zweimal aendert nichts


@braucht_gs
def test_modell_antwort_ausserhalb_der_liste_setzt_keine_schrift(ordner, vision, modell):
    modell.da, modell.schrift = True, "kursiv"
    vision.seite(pdf(ordner / "scan_1.pdf", textseite()))
    ergebnisse = auf.lauf(ordner, vision.optionen())
    eintrag = eintraege(ordner)["scan_1.pdf"]
    assert eintrag["einteilung"] == "dokument" and not eintrag["schrift"] and not eintrag["einteilung_fehlt"]
    assert ergebnisse["einteilen"]["ohne_schrift"] == 1


@braucht_gs
def test_schrift_wird_allein_nachgeholt_ohne_neues_lesen(ordner, vision, modell, monkeypatch):
    modell.da, modell.einteilung = True, "sonstiges"
    vision.seite(pdf(ordner / "scan_1.pdf", textseite()))
    vision.seite(pdf(ordner / "scan_2.pdf", textseite(PLAUDEREI)), zeilen=PLAUDEREI)
    pdf(ordner / "scan_3.pdf", papier())
    auf.lauf(ordner, vision.optionen())
    stand = auf.lade_stand(ordner)
    for eintrag in stand["dokumente"].values():                # so hinterliess es die vorige Fassung
        eintrag.pop("schrift", None)
    auf.sichere_stand(ordner, stand)
    vorher = {n: (e["einteilung"], e["einteilung_von"], e["gruppe"], [s["art"] for s in e["seiten"]])
              for n, e in eintraege(ordner).items()}
    start, fragen = len(vision.protokoll), len(modell.aufrufe)
    modell.einteilung, modell.schrift = "unklar", "gedruckt"
    monkeypatch.setattr(auf, "rendere", lambda *a, **k: pytest.fail("keine Seite neu"))
    ergebnisse = auf.lauf(ordner, vision.optionen())
    assert [ergebnisse[n]["hinein"] for n in auf.STUFEN] == [0, 0, 0, 0, 2]
    neu_gefragt = modell.aufrufe[fragen + 1:]                   # ohne die Selbstprobe
    assert [a["format"]["required"] for a in neu_gefragt] == [["schrift"], ["schrift"]]
    assert not any(z.startswith("seite") for z in vision.protokoll[start:])
    assert {n: (e["einteilung"], e["einteilung_von"], e["gruppe"], [s["art"] for s in e["seiten"]])
            for n, e in eintraege(ordner).items()} == vorher
    assert [eintraege(ordner)[f"scan_{n}.pdf"].get("schrift") for n in (1, 2)] == ["gedruckt"] * 2
    assert auf.lauf(ordner, vision.optionen())["einteilen"]["hinein"] == 0


# --- Seite 1 immer dabei ----------------------------------------------------------------------------------------

def _eintraege_seiten(*angaben):
    return [{"nr": nr, "art": art, "woerter": woerter, "flaeche": flaeche}
            for nr, (art, woerter, flaeche) in enumerate(angaben, 1)]


SIEBEN = [("wenig_text", 8, 0.05), ("text", 40, 0.1), ("text", 300, 0.2), ("text", 90, 0.1), ("text", 280, 0.2),
          ("text", 50, 0.1), ("leer", 0, 0.0)]


@pytest.mark.parametrize(("seiten", "erste", "wahl"), [
    (SIEBEN, 1, [1, 3]),                                              # Seite 1 trotz wenig Text
    ([("leer", 0, 0), ("durchscheinend", 0, 0.1), ("bild", 0, 0.6), ("text", 20, 0.1), ("text", 90, 0.1)], 4, [4, 5]),
    ([("durchscheinend", 0, 0.1), ("text", 20, 0.1)], 2, [2]),
    ([("bild", 0, 0.7), ("text", 90, 0.1), ("text", 20, 0.1)], 1, [1, 2]),   # Seite 1 mit Inhalt bleibt Seite 1
    ([("leer", 0, 0), ("bild", 0, 0.6)], 2, [2]),
    ([("leer", 0, 0), ("leer", 0, 0)], 1, None),
])
def test_titelseite_und_seitenwahl(seiten, erste, wahl):
    eintraege_ = _eintraege_seiten(*seiten)
    assert auf.titelseite(eintraege_)["nr"] == erste
    if wahl:
        mit_inhalt = [e for e in eintraege_ if e["art"] not in auf.UEBERSPRUNGEN]
        assert [e["nr"] for e in auf.seitenwahl(mit_inhalt)] == wahl
    assert auf.titelseite([]) is None and auf.seitenwahl([]) == []


def _nummernbild(nr):
    return Image.new("RGB", (100 + nr, 100), "white")


def _breiten(aufruf):
    import base64
    import io

    return [Image.open(io.BytesIO(base64.b64decode(b))).width - 100 for b in aufruf["messages"][0]["images"]]


@pytest.mark.parametrize("zweifel", [False, True])
def test_einteilen_zeigt_seite_eins_und_die_beste_weitere(modell, zweifel):
    modell.da, modell.inhalt = True, "handschrift"
    unlesbar = [("unklar", 0, flaeche) for flaeche in (0.05, 0.1, 0.4, 0.2)]
    arten = unlesbar if zweifel else SIEBEN[:6]
    seiten = [auf.Seite(nr, art, woerter=woerter, flaeche=flaeche, text=f"Text Seite {nr} " * 3,
                        bild=_nummernbild(nr)) for nr, (art, woerter, flaeche) in enumerate(arten, 1)]
    auf.beurteile(seiten, "\n".join(s.text for s in seiten), auf.Modell())
    assert len(modell.aufrufe) == 1 and _breiten(modell.aufrufe[0]) == [1, 3]
    inhalt = modell.aufrufe[0]["messages"][0]["content"]
    if "Text Seite" in inhalt:
        assert inhalt.index("Text Seite 1") < inhalt.index("Text Seite 2") < inhalt.index("Text Seite 3")
    if zweifel:                                  # die Antwort zum Inhalt gilt der Seite mit der meisten Tinte
        assert [s.art for s in seiten] == ["unklar", "unklar", "handschrift", "unklar"]


@braucht_gs
def test_uebersicht_zeigt_seite_eins_auch_bei_altem_vorschaubild(ordner, vision):
    datei = pdf(ordner / "scan_1.pdf", textseite(BRIEF[:2]), textseite([*BRIEF, *BRIEF[:3]]).rotate(180))
    vision.seite(datei, 1, BRIEF[:2])
    vision.seite(datei, 2, [*BRIEF, *BRIEF], lage=180)
    auf.lauf(ordner, vision.optionen())
    ziel = auf.ausgabe_ordner(ordner)
    sha = hashlib.sha256(datei.read_bytes()).hexdigest()
    vorschau = ziel / "vorschau" / f"{sha}.jpg"
    richtig = vorschau.read_bytes()
    vorschau.write_bytes(b"alte Vorschau der textreichsten Seite")
    auf.uebersicht(ordner)
    inhalt = (ziel / "uebersicht.html").read_text(encoding="utf-8")
    assert "Seite 1 von 2" in inhalt and "Seite 2 von 2" not in inhalt
    assert vorschau.read_bytes() == richtig


# --- Regeln ohne Werkzeuge -----------------------------------------------------------------------------------

def _seite(nr, art, flaeche=0.05, **mehr):
    return auf.Seite(nr, art, flaeche=flaeche, bild=Image.new("RGB", (10, 10)), **mehr)


@pytest.mark.parametrize(("arten", "gruppe", "zweifel"), [
    (["leer", "text", "unklar"], "lesbar", False),
    (["unklar", "wenig_text"], "wenig_text", False),
    (["schlecht", "unklar"], "handschrift_oder_schlecht", False),
    (["bild", "leer"], "bild", False),
    (["unklar", "bild"], "handschrift_oder_schlecht", True),
    (["durchscheinend"], "handschrift_oder_schlecht", True),
    (["leer", "leer"], "leer", False),
])
def test_regel_gruppe(arten, gruppe, zweifel):
    assert auf.regel_gruppe([_seite(i, art) for i, art in enumerate(arten, 1)]) == (gruppe, zweifel)


def test_einzelne_spiegelschrift_ist_leer():
    assert auf.regel_gruppe([_seite(1, "durchscheinend", spiegelschrift=True)]) == ("leer", False)


@pytest.mark.parametrize(("text", "erwartet"), [
    ("\n".join(BRIEF), "dokument"),
    ("Sehr geehrte Frau Beispiel, Ihre Police liegt bei.", "dokument"),
    ("Steueramt der Gemeinde Musterdorf: Veranlagung", "dokument"),
    ("\n".join(PLAUDEREI), ""),
    ("Ich war heute auf der Bank im Park und habe an dich gedacht", ""),
])
def test_regel_einteilung(text, erwartet):
    assert auf.regel_einteilung("lesbar", [_seite(1, "text", woerter=30)], text) == erwartet


def test_modell_gibt_nach_drei_fehlschlaegen_auf(modell):
    modell.da, modell.roh = True, '{"einteilung": "etwas anderes"}'
    m = auf.Modell()
    bild = Image.new("RGB", (10, 10))
    assert [m.frage([bild], "", ("einteilung",)) for _ in range(5)] == [None] * 5
    assert len(modell.aufrufe) == auf.MODELL_AUFGEBEN_NACH


def test_modell_fehlt_in_ollama(monkeypatch):
    monkeypatch.setattr(auf, "_http", lambda pfad, koerper, frist: {"models": [{"name": "anderes:1b"}]})
    assert auf.Modell().da is False


def test_unsichere_funde_in_menge_heissen_schlecht_lesbar():
    assert auf._art_nach_woertern(auf.Ocr(sicher=5, kandidaten=40)) == "schlecht"
    assert auf._art_nach_woertern(auf.Ocr(sicher=5, kandidaten=7)) == "wenig_text"
    assert auf._art_nach_woertern(auf.Ocr(sicher=2, kandidaten=4)) == "unklar"
    assert auf._art_nach_woertern(auf.Ocr(sicher=20, kandidaten=80)) == "text"


# --- das Vision-Programm selbst ---------------------------------------------------------------------------------
# Nur auf macOS mit clang. In der Sandbox scheitert die Erkennung selbst; geprueft werden die Zugriffsregeln.

BAUBAR = sys.platform == "darwin" and bool(shutil.which("clang"))
braucht_clang = pytest.mark.skipif(not BAUBAR, reason="clang und macOS fehlen")


def _baue(ziel, ordner):
    lauf = subprocess.run(
        ["clang", "-fobjc-arc", "-Wall", "-Werror", "-framework", "Foundation", "-framework", "Vision",
         "-framework", "ImageIO", "-framework", "CoreGraphics", f'-DORDNER="{ordner}"', "-o", str(ziel),
         str(QUELLE)], capture_output=True, text=True, check=False)
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    return ziel


def _starte(programm, *argumente):
    return subprocess.run([str(programm), *argumente], capture_output=True, text=True, check=False, env={},
                          timeout=300)


@braucht_clang
def test_programm_nimmt_nur_zulaessige_dateien(tmp_path):
    basis = tmp_path.resolve()
    ordner = basis / "lokal" / "aufbereitet" / "seiten"
    ordner.mkdir(parents=True)
    aussen = basis / "aussen"
    aussen.mkdir()
    probebild = auf._seiten_jpeg(auf.probebild())
    (aussen / "geheim.jpg").write_bytes(probebild)

    def name(zeichen, nr=1, endung="jpg"):
        return ordner / f"{zeichen * 64}-{nr}.{endung}"

    name("a").write_bytes(probebild)                                 # zulaessig
    name("b").symlink_to(aussen / "geheim.jpg")                      # Verknuepfung nach aussen
    (aussen / "hart.jpg").write_bytes(probebild)
    os.link(aussen / "hart.jpg", name("c"))                          # zweiter Verweis
    os.mkfifo(name("d"))                                             # keine gewoehnliche Datei
    name("e").write_bytes(b"\xff\xd8\xff" + b"0" * (20 * 1024 * 1024))      # zu gross
    name("f").write_bytes(b"%PDF-1.4 kein Bild")                     # kein JPEG
    name("1").mkdir()                                                # Ordner mit passendem Namen
    (ordner / f"{GEHEIM}.jpg").write_bytes(probebild)                # falsche Namen
    (ordner / f"{'g' * 64}-1.jpg").write_bytes(probebild)
    (ordner / f"{'2' * 64}-1234.jpg").write_bytes(probebild)
    name("3").write_bytes(probebild)                                 # Ziel ist schon belegt: nie ueberschreiben
    (aussen / "ziel.txt").write_text("unberuehrt")
    name("3", endung="vision.json").symlink_to(aussen / "ziel.txt")
    programm = _baue(basis / "vision_ocr", ordner)
    lauf = _starte(programm)
    assert lauf.stderr == "" and GEHEIM not in lauf.stdout
    zahlen = dict(teil.split("=") for teil in lauf.stdout.split())
    neu, fehler = int(zahlen["neu"]), int(zahlen["fehler"])
    # a ist das einzige zulaessige Bild; b bis f und 1 werden abgewiesen, drei falsche Namen uebergangen.
    assert (int(zahlen["bilder"]), int(zahlen["vorhanden"]), neu + fehler, int(zahlen["uebergangen"])) == (8, 1, 1, 9)
    assert lauf.returncode == (0 if neu else 3)
    json_dateien = sorted(p.name for p in ordner.glob("*.vision.json"))
    erwartet = [f"{'3' * 64}-1.vision.json"] + ([f"{'a' * 64}-1.vision.json"] if neu else [])
    assert json_dateien == sorted(erwartet)
    assert (aussen / "ziel.txt").read_text() == "unberuehrt"
    assert sorted(p.name for p in aussen.iterdir()) == ["geheim.jpg", "hart.jpg", "ziel.txt"]
    if neu:                                                          # ausserhalb der Sandbox
        ergebnis = ordner / f"{'a' * 64}-1.vision.json"
        assert stat.S_IMODE(ergebnis.stat().st_mode) == 0o600
        assert auf.lese_vision(ergebnis) is not None


@braucht_clang
def test_programm_weist_argumente_und_fremde_ordner_ab(tmp_path):
    basis = tmp_path.resolve()
    gut = basis / "lokal" / "aufbereitet" / "seiten"
    gut.mkdir(parents=True)
    programm = _baue(basis / "gut", gut)
    lauf = _starte(programm, str(basis))
    assert lauf.returncode == 2 and "keine Argumente" in lauf.stdout and str(basis) not in lauf.stdout
    assert _starte(programm).returncode == 0
    falsch = basis / "anderswo"
    falsch.mkdir()
    (basis / "umweg").symlink_to(basis / "lokal", target_is_directory=True)
    for nummer, ziel in enumerate((falsch, basis / "umweg" / "aufbereitet" / "seiten", "lokal/aufbereitet/seiten",
                                   f"{basis}/lokal/../lokal/aufbereitet/seiten", basis / "fehlt" / "lokal")):
        lauf = _starte(_baue(basis / f"p{nummer}", ziel))
        assert lauf.returncode == 2 and lauf.stdout.startswith("abgewiesen"), ziel


@braucht_clang
def test_programm_fuer_die_ablage_nur_mit_kennung_der_wurzel(tmp_path):
    """Plan 03-02a: `/lokal/ablage/<16 Hex>/seiten` ist die zweite zulaessige Form, sonst nichts."""
    basis = tmp_path.resolve()
    gut = basis / "lokal" / "ablage" / "0123456789abcdef" / "seiten"
    gut.mkdir(parents=True)
    programm = _baue(basis / "gut", gut)
    assert _starte(programm).returncode == 0
    (gut / f"{'a' * 64}-1.jpg").write_bytes(auf._seiten_jpeg(auf.probebild()))
    lauf = _starte(programm)
    zahlen = dict(teil.split("=") for teil in lauf.stdout.split())
    assert int(zahlen["bilder"]) == 1 and int(zahlen["uebergangen"]) == 0
    lauf = _starte(programm, str(gut))
    assert lauf.returncode == 2 and lauf.stdout.startswith("abgewiesen")
    for nummer, ordner in enumerate(("lokal/ablage/seiten", "lokal/ablage/0123456789ABCDEF/seiten",
                                     "lokal/ablage/0123456789abcde/seiten", "lokal/ablage/0123456789abcdef/seiten/x",
                                     "lokal/ablagex/0123456789abcdef/seiten", "lokal/ablage/0123456789abcdefa/seiten")):
        ziel = basis / ordner
        ziel.mkdir(parents=True, exist_ok=True)
        lauf = _starte(_baue(basis / f"p{nummer}", ziel))
        assert lauf.returncode == 2 and lauf.stdout.startswith("abgewiesen"), ordner


def test_programm_erlaubt_nur_zwei_ordnerformen():
    quelle = QUELLE.read_text(encoding="utf-8")
    code = "\n".join(z for z in quelle.splitlines() if not z.lstrip().startswith("//"))
    assert "ENDE_ORDNER" not in code
    assert '#define ENDE_AUFBEREITET "/lokal/aufbereitet/seiten"' in code
    assert '#define TEIL_ABLAGE "/lokal/ablage/"' in code
    assert '#define TEIL_SEITEN "/seiten"' in code
    assert "#define KENNUNG_LAENGE 16" in code
    # Keine weiteren fest eingetragenen Pfade (ausser /dev/null fuer die Ausgabe).
    ohne_hinweis = "\n".join(z for z in code.splitlines() if not z.startswith("#error"))
    assert sorted(set(re.findall(r'"(/[^"]*)"', ohne_hinweis))) == [
        "/", "/dev/null", "/lokal/ablage/", "/lokal/aufbereitet/seiten", "/seiten"]
    kopf = quelle.split("#import", 1)[0]
    assert "vision_ocr_ablage-" in kopf and "lokal/ablage/" in kopf and "lokal/aufbereitet/seiten" in kopf


def test_programm_ohne_argumente_umgebung_prozesse_und_netz():
    quelle = QUELLE.read_text(encoding="utf-8")
    code = "\n".join(z for z in quelle.splitlines() if not z.lstrip().startswith("//"))
    for verboten in ("getenv", "environ", "NSProcessInfo", "system(", "popen", "posix_spawn", "execv", "execl",
                     "fork(", "NSTask", "NSURL", "socket", "connect("):
        assert verboten not in code, verboten
    for noetig in ("O_NOFOLLOW", "O_EXCL", "st_nlink != 1", "S_ISREG", "st_uid != getuid()", "argc != 1"):
        assert noetig in code, noetig


# --- Netz --------------------------------------------------------------------------------------------------------

def test_netz_nur_127_0_0_1_ohne_proxy_und_ohne_umleitung(monkeypatch):
    """Das echte `_http` gegen einen erfundenen Server; die Sperre fuer Port 11434 bleibt in Kraft."""
    monkeypatch.setattr(auf, "_http", _ECHTES_HTTP)
    assert auf.HOST == "http://127.0.0.1:11434"

    class Antwort(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/um":
                self.send_response(302)
                self.send_header("Location", "http://example.invalid/weg")
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok": true}')

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Antwort)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    ziele = []
    echt = socket.create_connection

    def merke(adresse, *args, **kwargs):
        ziele.append(adresse[0])
        return echt(adresse, *args, **kwargs)

    monkeypatch.setattr(socket, "create_connection", merke)
    for variable in ("http_proxy", "HTTP_PROXY", "all_proxy"):
        monkeypatch.setenv(variable, "http://proxy.example.invalid:3128")
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    try:
        monkeypatch.setattr(auf, "HOST", f"http://127.0.0.1:{server.server_port}")
        assert auf._http("/", None, 5) == {"ok": True}
        with pytest.raises(OSError):
            auf._http("/um", None, 5)
    finally:
        server.shutdown()
        server.server_close()
    assert set(ziele) == {"127.0.0.1"}


def test_sperre_gilt_auch_fuer_den_http_weg(monkeypatch):
    """Ohne den Ersatz erreicht `_http` kein echtes Ollama: conftest sperrt die Verbindung zum Port."""
    monkeypatch.setattr(auf, "_http", _ECHTES_HTTP)
    with pytest.raises(pytest.fail.Exception, match="echtes Ollama"):
        auf.Modell().frage([Image.new("RGB", (10, 10))], "", ("schrift",))
    with pytest.raises(pytest.fail.Exception, match="echtes Ollama"):
        http.client.HTTPConnection("localhost", 11434).connect()


# --- 03-05s: Rohlesungen bleiben ---------------------------------------------------------------------------------

class _RohHaken:
    def __init__(self):
        self.rohlesungen = []

    def __call__(self, ordner, stand):
        pass

    def rohlesung(self, daten):
        self.rohlesungen.append(daten)


def _rohdateien(ordner):
    return sorted((auf.ausgabe_ordner(ordner) / "lesungen").rglob("*.json.gz"))


@braucht_gs
def test_rohlesung_nach_aufbereiten_vision(ordner, vision):
    import lokal_leser as ll

    a = pdf(ordner / "scan_1.pdf", textseite(), textseite(PLAUDEREI), textseite(BRIEF[:4]))
    for nr, zeilen in ((1, BRIEF), (2, PLAUDEREI), (3, BRIEF[:4])):
        vision.seite(a, nr, zeilen)
    haken = _RohHaken()
    with auf.mit_ereignis_haken(haken):
        auf.lauf(ordner, vision.optionen())
    assert seitenordner(ordner) == []                    # Seitenbilder und .vision.json weg wie bisher
    dateien = _rohdateien(ordner)
    assert [d.name.split("-")[2] for d in dateien] == ["vision"] * 3
    assert sorted(e["seite"] for e in haken.rohlesungen) == [1, 2, 3]
    for e in haken.rohlesungen:
        assert (e["leser"], e["zweck"], e["gewaehlt"], e["dpi"]) == ("vision", "aufbereiten", True, auf.DPI)
        lesung = ll.lade_rohlesung(auf.ausgabe_ordner(ordner) / e["datei"])
        assert e["woerter"] == lesung.woerter > 0
    assert all((d.stat().st_mode & 0o777) == 0o400 for d in dateien)


def test_rohlesung_tesseract_mit_sauvola(tmp_path, monkeypatch):
    """Ohne Vision: je Seite die TSV als Rohlesung; der Sauvola-Versuch eines Fotos eine eigene, gewaehlt nur die
    uebernommene."""
    tsv = "\n".join(["level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext",
                     "1\t1\t0\t0\t0\t0\t0\t0\t1000\t2000\t-1\t",
                     *(f"5\t1\t1\t1\t{i}\t1\t100\t{100 * i}\t300\t50\t95\t{w}" for i, w in enumerate(
                         ["Wir", "danken", "Ihnen", "herzlich", "fuer", "den", "Auftrag"], 1))]) + "\n"
    mehr = tsv + "5\t1\t1\t1\t9\t1\t100\t900\t300\t50\t95\tZusatz\n"
    monkeypatch.setattr(auf, "lies_bild", lambda grau, sauvola=False: auf.lese_tsv(mehr if sauvola else tsv))
    seite = auf.bereite_seite(textseite(), 1, foto=True)
    assert [r["zweck"] for r in seite.rohe] == ["aufbereiten", "sauvola"]
    assert [r["gewaehlt"] for r in seite.rohe] == [not seite.werte.get("sauvola"), bool(seite.werte.get("sauvola"))]
    haken = _RohHaken()
    with auf.mit_ereignis_haken(haken):
        auf._lege_rohe(tmp_path, "d" * 64, seite, True)
    assert [(e["zweck"], e["leser"], e["vorverarbeitung"]) for e in haken.rohlesungen] == [
        ("aufbereiten", "tesseract", "otsu"), ("sauvola", "tesseract", "sauvola")]
    assert sum(e["gewaehlt"] for e in haken.rohlesungen) == 1
    haken.rohlesungen.clear()
    seite = auf.bereite_seite(textseite(), 2, foto=False)
    with auf.mit_ereignis_haken(haken):
        auf._lege_rohe(tmp_path, "d" * 64, seite, False, versuch=1)       # Versuch, nicht uebernommen
    assert [(e["zweck"], e["vorverarbeitung"], e["dpi"], e["gewaehlt"]) for e in haken.rohlesungen] == [
        ("versuch", "sw_300", auf.DPI_NACH, False)]


@braucht_gs
def test_rohlesung_versuche_beim_nachbessern(ordner, vision):
    vision.seite(pdf(ordner / "scan_1.pdf", textseite()))
    schwach = pdf(ordner / "scan_2.pdf", textseite([*BRIEF, "zwei"]))
    vision.seite(schwach, **MITTEL, gross_ab=3000, gross_zeilen=BRIEF, ab_versuch=2)
    haken = _RohHaken()
    with auf.mit_ereignis_haken(haken):
        auf.lauf(ordner, vision.optionen())
    sha = hashlib.sha256(schwach.read_bytes()).hexdigest()
    eigene = [(e["zweck"], e["vorverarbeitung"], e["gewaehlt"]) for e in haken.rohlesungen if e["sha256"] == sha]
    assert eigene[0] == ("aufbereiten", "", True)
    assert ("versuch", "sw_300", False) in eigene and ("versuch", "grau_300", True) in eigene
    assert seitenordner(ordner) == []
