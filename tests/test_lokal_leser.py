"""Leser-Interface und Rohlesungen (Plan 03-05s).

Charakterisierung zuerst (Task 1): `_lies_seite`, `waehle_lesung` und die Zeile `Verbessern:` liefern nach dem Umbau
auf `LESER` dieselben Werte wie vorher. Die erwarteten Werte unten sind auf dem Code vor dem Umbau (ac948e2)
aufgenommen und werden nicht nachgezogen: muss einer geaendert werden, ist das ein Befund.

Nur erfundene Seiten. Tesseract wird durch eine feste Attrappe von `lies_bild` ersetzt (laeuft so auch in der CI),
Vision durch eine erfundene `.vision.json` (wie `tests/test_textschicht.py`).
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

import ablage_verbessern as av
import lokal_aufbereiten as auf
from tests.test_ablage_verbessern import WOERTER, foto_seite, seitenbild
from tests.test_textschicht import vision_json

SHA = "c" * 64


# --- Hilfen -------------------------------------------------------------------------------------------------------

def _ocr(text: str, sicher: int | None = None) -> auf.Ocr:
    n = len(text.split()) if sicher is None else sicher
    kaesten = tuple(((0.1, 0.1 + i * 0.05), (0.5, 0.1 + i * 0.05), (0.5, 0.13 + i * 0.05), (0.1, 0.13 + i * 0.05))
                    for i, _ in enumerate(text.splitlines()))
    return auf.Ocr(text, sicher=n, quer=n, kandidaten=n + 2, konfidenz=(0.9, 0.8), kaesten=kaesten)


NORMAL = "\n".join(WOERTER)
SAUVOLA = "\n".join(WOERTER + ["Zusatzzeile mit weiteren lesbaren Woertern hier"])


@pytest.fixture
def tesseract_attrappe(monkeypatch):
    """Feste Lesung je Aufruf; Sauvola liest eine Zeile mehr."""
    gerufen: list[bool] = []

    def lies(grau, sauvola: bool = False):
        gerufen.append(sauvola)
        return _ocr(SAUVOLA if sauvola else NORMAL)

    monkeypatch.setattr(auf, "lies_bild", lies)
    return gerufen


SEITEN = {"sauber": lambda: seitenbild(WOERTER), "schief": lambda: seitenbild(WOERTER).rotate(2.5, expand=True,
                                                                                               fillcolor=255),
          "foto": foto_seite}


def _lege_seite(ziel: Path, name: str, mit_vision: bool) -> None:
    ordner = ziel / "seiten"
    ordner.mkdir(parents=True, exist_ok=True)
    bild = SEITEN[name]().convert("RGB")
    bild.thumbnail((auf.OCR_SEITE_MAX, auf.OCR_SEITE_MAX))
    (ordner / auf.bildname(SHA, 1)).write_bytes(auf._seiten_jpeg(bild))
    if mit_vision:
        (ordner / f"{SHA}-1.vision.json").write_text(json.dumps(vision_json(WOERTER)), encoding="utf-8")


def _abbild(seite: auf.Seite, zahlen: Counter) -> dict:
    werte = seite.werte or {}
    return {"art": seite.art, "lesung": seite.lesung, "text": seite.text, "woerter": seite.woerter,
            "kandidaten": seite.kandidaten, "drehung": seite.drehung, "schraege": seite.schraege,
            "quelle": werte.get("quelle"), "konfidenz": werte.get("konfidenz"), "sauvola": werte.get("sauvola"),
            "kaesten": werte.get("kaesten"), "zahlen": {k: v for k, v in sorted(zahlen.items())}}


def _lies(tmp_path: Path, name: str, fall: str) -> dict:
    ziel = tmp_path / f"{name}-{fall}"
    _lege_seite(ziel, name, fall == "vision")
    zahlen: Counter = Counter()
    seite = auf._lies_seite(ziel, SHA, 1, fall == "nur_tesseract", zahlen, foto=name == "foto")
    return _abbild(seite, zahlen)


# --- Charakterisierung: _lies_seite -------------------------------------------------------------------------------

def _erwartet(name: str, fall: str) -> dict:
    return ERWARTET_SEITE[f"{name}/{fall}"]


@pytest.mark.parametrize("name", list(SEITEN))
@pytest.mark.parametrize("fall", ["vision", "ohne_vision", "nur_tesseract"])
def test_charakterisierung_lies_seite(tmp_path, tesseract_attrappe, name, fall):
    assert _lies(tmp_path, name, fall) == _erwartet(name, fall)


def test_charakterisierung_lies_seite_mit_basis(tmp_path, tesseract_attrappe):
    """Mit `basis` (Nachbessern) misst Vision die Tinte am unveraenderten Bild; Tesseract nicht."""
    for fall in ("vision", "ohne_vision"):
        ziel = tmp_path / fall
        _lege_seite(ziel, "sauber", fall == "vision")
        zahlen: Counter = Counter()
        basis = seitenbild(WOERTER).convert("RGB")
        seite = auf._lies_seite(ziel, SHA, 1, False, zahlen, basis)
        assert _abbild(seite, zahlen) == ERWARTET_SEITE[f"basis/{fall}"]


# --- Charakterisierung: waehle_lesung -----------------------------------------------------------------------------

def _kandidat(lesung: str, masse: list[tuple[str, float, int]], grund: str | None = None) -> dict:
    return {"lesung": lesung, "grund": grund,
            "masse": [{"seite": i, "urteil": u, "guete": g, "woerter": n} for i, (u, g, n) in enumerate(masse, 1)]}


ORIGINAL = [{"seite": 1, "urteil": "keine", "guete": -10.0, "woerter": 0},
            {"seite": 2, "urteil": "brauchbar", "guete": 0.2, "woerter": 20}]
GLEICH = [("sauber", 1.0, 50), ("sauber", 1.0, 50)]
WAHL_FAELLE = {
    "vision_besser": [_kandidat("tesseract", [("brauchbar", 0.2, 50), ("sauber", 1.0, 50)]),
                      _kandidat("vision", [("sauber", 1.2, 52), ("sauber", 1.0, 50)])],
    "gleichstand": [_kandidat("tesseract", GLEICH), _kandidat("vision", GLEICH)],
    "vision_durchgefallen": [_kandidat("tesseract", GLEICH), _kandidat("vision", GLEICH, "pixel")],
    "nur_vision_waehlbar": [_kandidat("tesseract", GLEICH, "pixel"), _kandidat("vision", GLEICH)],
    "vision_unter_original": [_kandidat("tesseract", [("brauchbar", 0.2, 50), ("brauchbar", 0.3, 50)]),
                              _kandidat("vision", [("sauber", 1.9, 50), ("schlecht", -0.1, 50)])],
    "keiner": [_kandidat("tesseract", GLEICH, "pixel"), _kandidat("vision", [], "ohne_vision")],
}


@pytest.mark.parametrize("fall", list(WAHL_FAELLE))
def test_charakterisierung_waehle_lesung(fall):
    gewaehlt, protokoll = av.waehle_lesung(ORIGINAL, json.loads(json.dumps(WAHL_FAELLE[fall])))
    assert (gewaehlt["lesung"] if gewaehlt else None, protokoll) == ERWARTET_WAHL[fall]


# --- Charakterisierung: Zeile Verbessern --------------------------------------------------------------------------

def test_charakterisierung_messzeile():
    zahlen = Counter({"dokumente": 3, "ersetzen": 2, "lesung_vision": 1, "lesung_tesseract": 1, "lesung_original": 1,
                      "vision_nicht_verfuegbar": 1})
    assert av.messzeile(zahlen) == ERWARTET_MESSZEILE
    assert av.LESUNGEN == ("vision", "tesseract", "original")


# --- Task 1: Leser-Interface ------------------------------------------------------------------------------

TSV_KOPF = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
TSV = "\n".join([TSV_KOPF,
                 "1\t1\t0\t0\t0\t0\t0\t0\t1000\t2000\t-1\t",
                 "5\t1\t1\t1\t1\t1\t100\t200\t300\t50\t96.5\tMusterfirma",
                 "5\t1\t1\t1\t1\t2\t420\t200\t80\t50\t91\tAG",
                 "5\t1\t1\t1\t2\t1\t100\t300\t200\t50\t20\txq",
                 "5\t1\t1\t1\t2\t2\t320\t300\t200\t50\t75\tRechnung",
                 "5\t1\t2\t1\t1\t1\t100\t900\t200\t50\t10\tunsicher"]) + "\n"


def test_lesung_aus_tsv():
    import lokal_leser as ll

    lesung = ll.lesung_aus_tsv(TSV, dpi=170, vorverarbeitung="otsu", drehung=90)
    assert lesung.leser == "tesseract" and lesung.konfidenz_ebene == "wort"
    assert (lesung.breite, lesung.hoehe, lesung.dpi, lesung.drehung) == (1000, 2000, 170, 90)
    assert lesung.text == auf.lese_tsv(TSV).text == "Musterfirma AG\nRechnung"
    woerter = [w for z in lesung.zeilen for w in z.woerter]
    assert [w.text for w in woerter] == ["Musterfirma", "AG", "xq", "Rechnung", "unsicher"]   # alle, auch unsichere
    assert woerter[0].box == pytest.approx((0.1, 0.1, 0.4, 0.125))
    assert woerter[0].konfidenz == pytest.approx(0.965)
    assert all(0 <= c <= 1 for w in woerter for c in (*w.box, w.konfidenz))
    assert lesung.zeilen[0].box == pytest.approx((0.1, 0.1, 0.5, 0.125))


def test_lesung_aus_vision():
    import lokal_leser as ll

    daten = vision_json(WOERTER)
    lesung = ll.lesung_aus_vision(daten, dpi=170)
    assert lesung.leser == "vision" and lesung.konfidenz_ebene == "zeile"
    assert lesung.text == auf.lese_vision_daten(daten).ocr.text == "\n".join(WOERTER)
    assert [z.text for z in lesung.zeilen] == WOERTER
    assert [w.text for w in lesung.zeilen[0].woerter] == WOERTER[0].split()
    for z in lesung.zeilen:
        x0, y0, x1, y1 = z.box
        assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1                    # Ursprung oben links
        assert all(w.konfidenz == z.konfidenz for w in z.woerter)          # Woerter erben die Zeilenkonfidenz
    assert lesung.zeilen[0].box[1] < lesung.zeilen[-1].box[1]
    ohne = ll.lesung_aus_vision(vision_json(WOERTER, woerter=False), dpi=170)
    assert ohne.text == lesung.text and [len(z.woerter) for z in ohne.zeilen] == [0] * len(WOERTER)


def test_leser_liste():
    import lokal_leser as ll

    assert [x.name for x in ll.LESER] == ["vision", "tesseract"]
    assert ll.GLEICHSTAND_VORRANG == ("tesseract", "vision")
    assert (*(x.name for x in ll.LESER), "original") == av.LESUNGEN


def test_tesseract_version_mit_modell(tmp_path, monkeypatch):
    import lokal_leser as ll

    tessdata = tmp_path / "tessdata"
    tessdata.mkdir()
    for sprache in ("deu", "fra", "eng"):                      # ita fehlt
        (tessdata / f"{sprache}.traineddata").write_bytes(sprache.encode() * 10)
    monkeypatch.setattr(ll, "_tesseract_ausgabe", lambda *argumente: {
        ("--version",): "tesseract 5.9.9\n leptonica-1.0",
        ("--list-langs",): f'List of available languages in "{tessdata}/" (3):\ndeu\neng\nfra'}[argumente])
    ll._VERSIONEN.clear()
    version = ll.TesseractLeser().version()
    assert "tesseract 5.9.9" in version and auf.OCR_SPRACHEN in version and "psm=3" in version
    import hashlib
    assert f"deu={hashlib.sha256(b'deu' * 10).hexdigest()[:12]}" in version
    assert "ita=fehlt" in version
    ll._VERSIONEN.clear()


class AttrappenLeser:
    """Ein weiterer Leser, nur im Test: liest jede Seite mit festem Text."""

    name = "attrappe"

    def version(self) -> str:
        return "attrappe-1"

    def verfuegbar(self, nur_tesseract: bool) -> bool:
        return True

    def seite(self, ziel, sha, nr, roh, zahlen, basis=None, foto=False):
        return auf.Seite(nr, "text", woerter=40, kandidaten=40, text="Attrappe liest", lesung=self.name,
                         werte={"quelle": self.name, "konfidenz": [1.0, 1.0]})


def test_weiterer_leser_ohne_umbau(tmp_path, monkeypatch, tesseract_attrappe):
    import lokal_leser as ll

    monkeypatch.setattr(ll, "LESER", (AttrappenLeser(), *ll.LESER))
    _lege_seite(tmp_path, "sauber", True)
    zahlen: Counter = Counter()
    seite = auf._lies_seite(tmp_path, SHA, 1, False, zahlen)
    assert seite.lesung == "attrappe" and not zahlen
    # Faellt die Attrappe aus, kommt der naechste Eintrag dran und der Rueckfall wird je Leser gezaehlt
    monkeypatch.setattr(AttrappenLeser, "seite", lambda self, *a, **k: None)
    seite = auf._lies_seite(tmp_path, SHA, 1, False, zahlen)
    assert seite.lesung == "vision" and zahlen["rueckfall_vision"] == 1
    # `waehle_lesung` behandelt sie gleich wie die beiden anderen
    gleich = [("sauber", 1.0, 50), ("sauber", 1.0, 50)]
    besser = [("sauber", 1.5, 60), ("sauber", 1.5, 60)]
    gewaehlt, p = av.waehle_lesung(ORIGINAL, [_kandidat("tesseract", gleich), _kandidat("vision", gleich),
                                              _kandidat("attrappe", besser)])
    assert gewaehlt["lesung"] == "attrappe" and set(p["lesungen"]) == {"tesseract", "vision", "attrappe"}
    gewaehlt, _ = av.waehle_lesung(ORIGINAL, [_kandidat("attrappe", gleich), _kandidat("tesseract", gleich)])
    assert gewaehlt["lesung"] == "tesseract"                    # Gleichstand: Vorrang wie bisher


# --- Task 2: Rohlesung dauerhaft -------------------------------------------------------------------------

def _rohlesung(text: str = "Musterfirma AG"):
    import lokal_leser as ll

    tsv = TSV.replace("Musterfirma", text.split()[0])
    return ll.lesung_aus_tsv(tsv, dpi=170, vorverarbeitung="otsu", version="tesseract 5.9.9; erfunden")


def test_rohlesung_rundreise(tmp_path):
    import lokal_leser as ll

    lesung = _rohlesung()
    datei, neu = ll.speichere_rohlesung(tmp_path, SHA, 2, lesung)
    assert neu and datei.name.startswith(f"{SHA}-2-tesseract-") and datei.name.endswith(".json.gz")
    assert datei.parent == tmp_path / ll.ORDNER / SHA[:2]
    assert ll.lade_rohlesung(datei) == lesung
    import gzip
    assert json.loads(gzip.decompress(datei.read_bytes()))["schema"] == ll.SCHEMA_ROHLESUNG == "rohlesung-v1"


def test_rohlesung_nie_ueberschrieben(tmp_path):
    import lokal_leser as ll

    datei, neu = ll.speichere_rohlesung(tmp_path, SHA, 1, _rohlesung())
    assert neu and (datei.stat().st_mode & 0o777) == 0o400
    vorher = (datei.read_bytes(), datei.stat().st_mtime_ns)
    zweite, neu = ll.speichere_rohlesung(tmp_path, SHA, 1, _rohlesung())
    assert zweite == datei and not neu and (datei.read_bytes(), datei.stat().st_mtime_ns) == vorher
    andere, neu = ll.speichere_rohlesung(tmp_path, SHA, 1, _rohlesung("Beispiel AG"))
    assert neu and andere != datei and datei.read_bytes() == vorher[0]
    assert len(list((tmp_path / ll.ORDNER).rglob("*.json.gz"))) == 2
    assert not [p for p in (tmp_path / ll.ORDNER).rglob("*") if p.is_file() and not p.name.endswith(".json.gz")]


def test_rohlesung_schreibfehler_zaehlt(tmp_path, monkeypatch):
    import errno
    import os

    import lokal_leser as ll

    def voll(*a, **k):
        raise OSError(errno.ENOSPC, "voll")

    monkeypatch.setattr(os, "fsync", voll)
    ll.ZAEHLER.clear()
    assert ll.lege_ab(tmp_path, SHA, 1, _rohlesung(), "aufbereiten", True) is None
    assert ll.ZAEHLER["fehler"] == 1 and ll.ZAEHLER["neu"] == 0
    assert not list((tmp_path / ll.ORDNER).rglob("*.json.gz"))
    ll.ZAEHLER.clear()


class Haken:
    """Wie `ae.StufenHaken`: bekommt Staende und Rohlesungen."""

    def __init__(self):
        self.rohlesungen: list[dict] = []

    def __call__(self, ordner, stand):
        pass

    def rohlesung(self, daten: dict) -> None:
        self.rohlesungen.append(daten)


def test_ereignis_ohne_woerter(tmp_path):
    import lokal_leser as ll

    haken = Haken()
    with auf.mit_ereignis_haken(haken):
        daten = ll.lege_ab(tmp_path, SHA, 1, _rohlesung(), "aufbereiten", True)
    assert haken.rohlesungen == [daten]
    assert set(daten) == {"sha256", "seite", "leser", "version", "dpi", "vorverarbeitung", "zweck", "datei",
                          "datei_sha256", "woerter", "konfidenz_mittel", "gewaehlt"}
    assert (daten["sha256"], daten["seite"], daten["leser"], daten["zweck"], daten["gewaehlt"]) == (
        SHA, 1, "tesseract", "aufbereiten", True)
    assert daten["woerter"] == 5 and daten["datei"].startswith(f"{ll.ORDNER}/")
    import hashlib
    assert daten["datei_sha256"] == hashlib.sha256((tmp_path / daten["datei"]).read_bytes()).hexdigest()
    text = json.dumps(daten)
    assert not any(w in text for w in ("Musterfirma", "Rechnung", "unsicher", "xq"))


GS_UND_OCR = all(__import__("shutil").which(w) for w in ("gs", "tesseract"))


@pytest.mark.skipif(not GS_UND_OCR, reason="Ghostscript und Tesseract fehlen (Pflicht lokal)")
def test_rohlesung_speicher_messung(tmp_path, capsys):
    """Bytes der Rohlesungen an den 20 erfundenen PDFs (`generate_test_pdfs.py`, in tmp erzeugt), Tesseract wie in
    `aufbereiten` (170 dpi, `OCR_SPRACHEN`). Hochrechnung im SUMMARY (Plan S-3: Halt ueber 2 GB)."""
    import subprocess
    import sys

    import lokal_leser as ll

    skript = Path(__file__).resolve().parent.parent / "generate_test_pdfs.py"
    subprocess.run([sys.executable, str(skript)], cwd=tmp_path, check=True, capture_output=True)
    pdfs = sorted((tmp_path / "test-scans").glob("*.pdf"))
    assert len(pdfs) == 20
    bereich, seiten, woerter, groesse = tmp_path / "bereich", 0, 0, 0
    for i, pdf in enumerate(pdfs):
        ordner = tmp_path / f"r{i}"
        ordner.mkdir()
        for nr, bild in enumerate(auf.rendere(pdf, ordner, auf.DPI), start=1):
            from PIL import Image, ImageOps

            with Image.open(bild) as roh:
                grau = ImageOps.grayscale(roh.convert("RGB"))
            ocr = auf.lies_bild(grau)
            lesung = ll.lesung_aus_tsv(ocr.tsv, dpi=auf.DPI, vorverarbeitung="otsu")
            assert lesung.text == ocr.text
            datei, _neu = ll.speichere_rohlesung(bereich, f"{i:064x}", nr, lesung)
            seiten += 1
            woerter += lesung.woerter
            groesse += datei.stat().st_size
    je_wort = groesse / max(woerter, 1)
    # Hochrechnung nach S-3: 3500 Dateien x 3 Seiten x 2,5 Lesungen x 400 Woerter, Vision doppelt so gross
    hoch_gb = 3500 * 3 * 2.5 * 400 * je_wort * 1.5 / 1e9
    with capsys.disabled():
        print(f"\nRohlesung-Messung: pdfs={len(pdfs)} seiten={seiten} woerter={woerter} bytes={groesse} "
              f"woerter_je_seite={woerter / seiten:.0f} bytes_je_wort={je_wort:.1f} hochrechnung_gb={hoch_gb:.2f}")
    assert seiten >= 20 and je_wort < 60 and hoch_gb < 2.0


# --- Aufnahme auf dem Code vor dem Umbau (ac948e2) ----------------------------------------------------------------

AUFNAHME = Path(__file__).parent / "daten" / "lokal_leser_charakterisierung.json"
_AUFNAHME = json.loads(AUFNAHME.read_text(encoding="utf-8")) if AUFNAHME.is_file() else {}
ERWARTET_SEITE: dict = _AUFNAHME.get("seite", {})
ERWARTET_WAHL: dict = {k: tuple(v) for k, v in _AUFNAHME.get("wahl", {}).items()}
ERWARTET_MESSZEILE: str = _AUFNAHME.get("messzeile", "")


# --- 03-05t Task 2: eigener Modellordner an einer Stelle ----------------------------------------------------------

def _modellordner(pfad: Path, ohne: tuple[str, ...] = ()) -> Path:
    """Erfundener Modellordner: vier Sprachen, `osd` und `configs/tsv` (ohne sie gibt tesseract keine TSV aus)."""
    (pfad / "configs").mkdir(parents=True)
    (pfad / "configs" / "tsv").write_text("tessedit_create_tsv 1\n", encoding="ascii")
    for sprache in (*auf.OCR_SPRACHEN.split("+"), "osd"):
        (pfad / f"{sprache}.traineddata").write_bytes(f"eigen-{sprache}".encode())
    for name in ohne:
        (pfad / name).unlink()
    return pfad


@pytest.fixture
def laeufe(monkeypatch):
    """Alle Aufrufe von `subprocess.run` (Befehl und Umgebung), ohne etwas zu starten."""
    import subprocess

    gesehen: list[tuple[list[str], dict | None]] = []

    def run(befehl, *args, **mehr):
        gesehen.append(([str(t) for t in befehl], mehr.get("env")))
        return subprocess.CompletedProcess(befehl, 0, stdout=b"", stderr=b"")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(auf, "_werkzeug", lambda name: name)
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    return gesehen


def _alle_ablage_aufrufe(bau: Path) -> None:
    """Jeder Tesseract- und ocrmypdf-Aufruf der Ablage-Kette (W5), mit erfundenem Bild."""
    import contextlib

    from PIL import Image

    import ablage_bildpruefung as bp

    bild = Image.new("RGB", (60, 40), "white")
    auf.lies_bild(bild.convert("L"))
    for bauer in (lambda: av.baue(bau / "ein.pdf", bau, None),
                  lambda: av.baue(bau / "ein.pdf", bau, None, begradigen=True),
                  lambda: av.verkleinere(bau / "ein.pdf", bau),
                  lambda: av._pdfa_bauen(bau / "ein.pdf", bau / "pdfa.pdf", bau)):
        with contextlib.suppress(av._BauFehler):      # die Attrappe erzeugt keine Ausgabedatei
            bauer()
    av.osd(bau / "bild.png", bau)
    bp.ziffernprobe(bild, bild, av._umgebung(bau))
    bp.ziffern_verloren(bild, bild, av._umgebung(bau))
    bp.ziffernprobe(bild, bild)


def test_ohne_ordner_wie_bisher(tmp_path, laeufe):
    """Vorgabe None: gleiche Befehlszeilen und gleiche Umgebung wie vor 03-05t."""
    import os

    import lokal_leser as ll

    assert ll.TESSDATA_WAHL is None and ll.tessdata_ordner() is None
    umgebung = {"A": "1"}
    assert ll.tesseract_umgebung(umgebung) is umgebung and ll.tesseract_umgebung(None) is None
    _alle_ablage_aufrufe(tmp_path)
    assert all(env is None or "TESSDATA_PREFIX" not in env for _b, env in laeufe)
    (lies, env_lies), = [x for x in laeufe if x[0][1:2] == ["stdin"]]
    assert lies == ["tesseract", "stdin", "stdout", "-l", "deu+fra+eng+ita", "--psm", "3", "tsv"]
    assert env_lies == {**os.environ, "OMP_THREAD_LIMIT": "1"}
    bauen = [b for b, _e in laeufe if b[0] == "ocrmypdf"]
    assert bauen[0] == ["ocrmypdf", "-q", "--redo-ocr", "-l", "deu+fra", "--output-type", "pdf", "-O1",
                        str(tmp_path / "ein.pdf"), str(tmp_path / "ocr.pdf")]
    assert len(bauen) == 4
    assert av._umgebung(tmp_path) == {**os.environ, "TMPDIR": str(tmp_path.resolve() / "tmp")}
    assert laeufe[-1][1] is None                              # ziffernprobe ohne Umgebung: wie bisher geerbt


def test_ein_modell_fuer_aufbereitung_und_ocrmypdf(tmp_path, laeufe, monkeypatch):
    import lokal_leser as ll

    ordner = _modellordner(tmp_path / "best")
    monkeypatch.setattr(ll, "TESSDATA_WAHL", ordner)
    assert ll.tessdata_ordner() == ordner
    _alle_ablage_aufrufe(tmp_path)
    werkzeuge = [(b, env) for b, env in laeufe if b[0] in ("tesseract", "ocrmypdf")]
    assert len(werkzeuge) >= 10 and {b[0] for b, _e in werkzeuge} == {"tesseract", "ocrmypdf"}
    assert {env["TESSDATA_PREFIX"] for _b, env in werkzeuge} == {str(ordner)}
    assert any("--psm" in b and "0" in b for b, _e in werkzeuge)              # OSD
    # Die Version jeder Rohlesung zeigt das Modell
    ll._VERSIONEN.clear()
    import hashlib
    assert f"deu={hashlib.sha256(b'eigen-deu').hexdigest()[:12]}" in ll.TesseractLeser().version()
    ll._VERSIONEN.clear()


def test_phase02_wege_ohne_modellwahl():
    """`lokal_text` und `lokal_eval` stehen nicht in der Ablage-Kette (W5): sie kennen die Wahl nicht."""
    wurzel = Path(__file__).resolve().parent.parent
    for datei in ("lokal_text.py", "lokal_eval.py"):
        quelle = (wurzel / datei).read_text(encoding="utf-8")
        assert "tesseract_umgebung" not in quelle and "tessdata_ordner" not in quelle


def test_tessdata_eigener_ordner(tmp_path, monkeypatch, laeufe):
    import hashlib

    from PIL import Image

    import lokal_leser as ll

    ordner = _modellordner(tmp_path / "eigen")
    eigen, installiert = ll.TesseractLeser(tessdata=ordner), ll.TesseractLeser()
    assert eigen.name == "tesseract" and eigen.titel == "tesseract_eigen" and installiert.titel == "tesseract"
    assert eigen.verfuegbar(False) and eigen.nicht_verfuegbar() is None
    monkeypatch.setattr(ll, "_tesseract_ausgabe", lambda *a: "tesseract 5.9.9" if a == ("--version",) else
                        f'List of available languages in "{tmp_path / "installiert"}/" (0):')
    ll._VERSIONEN.clear()
    version = eigen.version()
    assert f"ita={hashlib.sha256(b'eigen-ita').hexdigest()[:12]}" in version
    assert "ita=fehlt" in installiert.version() and eigen.version() == version
    ll._VERSIONEN.clear()
    # TESSDATA_PREFIX nur fuer seinen Aufruf
    gelesen: list = []
    echt = auf.bereite_seite
    monkeypatch.setattr(auf, "bereite_seite", lambda roh, nr, foto=False: gelesen.append(ll.tessdata_ordner())
                        or echt(roh, nr, foto))
    eigen.seite(tmp_path, SHA, 1, Image.new("RGB", (300, 200), "white"), Counter())
    assert gelesen == [ordner] and ll.tessdata_ordner() is None
    # Fehlt eine Sprache oder die TSV-Konfiguration: nicht verfuegbar mit Grund, kein Absturz
    for ohne, grund in ((("ita.traineddata",), "sprache_fehlt:ita"), (("configs/tsv",), "konfiguration_fehlt")):
        leser = ll.TesseractLeser(tessdata=_modellordner(tmp_path / grund.replace(":", "-"), ohne))
        assert not leser.verfuegbar(False) and leser.nicht_verfuegbar() == grund
    weg = ll.TesseractLeser(tessdata=tmp_path / "gibt-es-nicht")
    assert not weg.verfuegbar(False) and weg.nicht_verfuegbar() == "ordner_fehlt"


def test_ordner_fehlt_rueckfall(tmp_path, laeufe, monkeypatch):
    import shutil

    import lokal_leser as ll

    ordner = _modellordner(tmp_path / "best")
    monkeypatch.setattr(ll, "TESSDATA_WAHL", ordner)
    monkeypatch.setattr(ll, "ZAEHLER", Counter())
    shutil.rmtree(ordner)
    assert ll.tessdata_ordner() is None and ll.ZAEHLER["tessdata_best_fehlt"] == 1
    _alle_ablage_aufrufe(tmp_path)                              # nie ein Abbruch
    assert all(env is None or "TESSDATA_PREFIX" not in env for _b, env in laeufe)
    assert ll.ZAEHLER["tessdata_best_fehlt"] > 1
