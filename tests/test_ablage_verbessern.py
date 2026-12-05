"""PDF verbessern (Plan 03-02g): nur Scans, verlustfrei, je Seite geprueft, ersetzt ueber `anwenden`, je Datei zurueck.

Nur erfundene PDFs in tmp (reportlab und Pillow), keine echten Namen, kein Modell, kein Netz. Tests, die ocrmypdf
brauchen, werden ohne das Werkzeug uebersprungen.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

import ablage_benennen as ab
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_umzug as um
import ablage_verbessern as av
import lokal_aufbereiten as auf
from tests.test_ablage_anwenden import GEHEIM, Ort

BANK = f"02_Bank-{GEHEIM}"
SCAN = f"{BANK}/scan_0001.pdf"
DIGITAL = f"{BANK}/Digital-Rechnung-20240131.pdf"
WOERTER = ["Musterfirma AG", "Rechnung Nummer 4711", "Betrag CHF 123.45", "Zahlbar bis 31.12.2024",
           "Freundliche Gruesse aus Beispielstadt"]

WERKZEUGE = all(shutil.which(w) for w in ("ocrmypdf", "qpdf", "gs", "tesseract"))
mit_werkzeugen = pytest.mark.skipif(not WERKZEUGE, reason="ocrmypdf, qpdf, gs oder tesseract fehlt")


# --- erfundene PDFs ------------------------------------------------------------------------------------------------

def seitenbild(zeilen: list[str] | None = None, gedreht: int = 0, kritzel: bool = False, punkt: bool = False,
               farbe: bool = False) -> Image.Image:
    """A4 bei 150 dpi, schwarzer Text auf weiss; `gedreht` dreht das Bild (Grad, Gegenuhrzeigersinn)."""
    bild = Image.new("RGB" if farbe else "L", (1240, 1754), "white" if farbe else 255)
    zeichne = ImageDraw.Draw(bild)
    schrift = ImageFont.load_default(size=44)
    for i, zeile in enumerate(zeilen or []):
        zeichne.text((110, 160 + i * 100), zeile, fill=(0, 0, 0) if farbe else 0, font=schrift)
    if farbe:
        zeichne.ellipse((800, 1300, 1050, 1550), outline=(200, 0, 0), width=12)
    if kritzel:
        zeichne.line([(500, 1500), (560, 1460), (620, 1520), (700, 1470)], fill=0, width=4)
    if punkt:
        zeichne.point((620, 870), fill=0)
    return bild.rotate(gedreht, expand=True) if gedreht else bild


def scan_pdf(pfad: Path, bilder: list[Image.Image], tmp: Path) -> bytes:
    """Bild-PDF wie aus einem Scanner: je Seite ein ganzseitiges Bild, keine Textschicht."""
    pfad.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(pfad), pagesize=A4)
    for i, bild in enumerate(bilder):
        datei = tmp / f"bild-{os.getpid()}-{i}-{id(bild)}.png"
        bild.save(datei)
        breite, hoehe = (A4[1], A4[0]) if bild.width > bild.height else A4
        c.setPageSize((breite, hoehe))
        c.drawImage(str(datei), 0, 0, breite, hoehe)
        c.showPage()
    c.save()
    return pfad.read_bytes()


def digital_pdf(pfad: Path) -> bytes:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(pfad), pagesize=A4)
    for i, zeile in enumerate(WOERTER):
        c.drawString(72, 760 - i * 20, zeile)
    c.showPage()
    c.save()
    return pfad.read_bytes()


def _sha(daten: bytes) -> str:
    return hashlib.sha256(daten).hexdigest()


def _drehungen(pfad: Path) -> list[int]:
    return [int(s.get("/Rotate", 0)) % 360 for s in PdfReader(str(pfad)).pages]


def _text(pfad: Path) -> str:
    return "\n".join(s.extract_text() or "" for s in PdfReader(str(pfad)).pages)


class VOrt(Ort):
    def main(self, *argv: str) -> int:
        return av.main(["--arbeit", str(self.basis), "--umzug", str(self.umzug), *argv])

    def benennen_main(self, *argv: str) -> int:
        return ab.main(["--arbeit", str(self.basis), "--umzug", str(self.umzug), *argv])


@pytest.fixture
def vort(tmp_path, monkeypatch):
    o = VOrt(tmp_path)
    o.wurzel.mkdir(parents=True)
    liste = tmp_path / "freigabe.yaml"
    liste.write_text(f"freigegeben:\n  - {json.dumps(str(o.wurzel))}\n", encoding="utf-8")
    liste.chmod(0o600)
    monkeypatch.setattr(af, "FREIGABE", liste)
    monkeypatch.setattr(auf, "ARBEIT_ABLAGE", o.basis)
    monkeypatch.setattr(um, "ARBEIT", o.umzug)
    return o


def schiefer_scan(o: VOrt, rel: str = SCAN) -> bytes:
    """Zwei Seiten: Seite 1 aufrecht, Seite 2 um 90 Grad gedreht eingelegt (Querformat)."""
    return scan_pdf(o.wurzel / rel, [seitenbild(WOERTER), seitenbild(WOERTER, gedreht=90)], o.tmp)


def benenne(o: VOrt, ergebnis: str = "sicher") -> None:
    """Wie nach `benennen`: je aktuellem Inhalt ausserhalb des Archivs ein Ereignis `stufe` benennen im Register."""
    sicht = o.sicht()
    with ae.Schreiber(o.bereich, o.bereich.name, "benennen") as s:
        for x in sicht.aktuelle():
            if not x["pfad"].startswith("99_Archiv/"):
                s.schreibe("stufe", {"sha256": x["sha256"], "stufe": "benennen", "ergebnis": ergebnis,
                                     "gruende": [], "vorschlag": None})


def _nur_zahlen(text: str) -> None:
    assert GEHEIM not in text and "scan_0001" not in text and "Musterfirma" not in text


# --- Task 1: Tracer ------------------------------------------------------------------------------------------------

def test_arten_angemeldet():
    """Die Arten stehen fest in ablage_anwenden (Plan 03-05a); ablage_verbessern veraendert die Tupel nicht."""
    import ablage_anwenden as aa
    assert "verbessern" in aa.ARTEN_VORSCHLAG
    assert "verbessern" in aa.ARTEN_GRUPPE and "verbessern_zurueck" not in aa.ARTEN_GRUPPE   # Rueckweg: 03-05i
    assert aa.ARTEN_VORSCHLAG.count("verbessern") == 1
    quelltext = Path(av.__file__).read_text(encoding="utf-8")
    assert not re.search(r"\baa\.ARTEN_\w+\s*=", quelltext)


@mit_werkzeugen
def test_verbessern_und_zurueck_je_datei(vort, capsys):
    alt = schiefer_scan(vort)
    digital = digital_pdf(vort.wurzel / DIGITAL)
    benenne(vort)
    aufbereitet(vort, {SCAN: [0, 270]})              # aufbereiten fand Seite 2 um 90 Grad gedreht
    assert vort.main("verbessern", str(vort.wurzel), "--ordner", BANK, "--sicherung", str(vort.sichere())) == 0
    ausgabe = capsys.readouterr().out
    _nur_zahlen(ausgabe)

    neu = (vort.wurzel / SCAN).read_bytes()
    assert neu != alt
    assert _drehungen(vort.wurzel / SCAN) == [0, 90]
    assert "4711" in _text(vort.wurzel / SCAN)
    archiv = vort.wurzel / "99_Archiv" / "verbessert" / SCAN
    assert archiv.read_bytes() == alt
    assert (vort.wurzel / DIGITAL).read_bytes() == digital
    erzeugt = vort.bereich / "erzeugt" / f"{_sha(neu)}.pdf"
    assert erzeugt.read_bytes() == neu and stat.S_IMODE(erzeugt.stat().st_mode) == 0o400

    (journal,) = vort.umzug.glob("journal-*.jsonl")
    kopf = json.loads(journal.read_text(encoding="ascii").splitlines()[0])
    assert kopf["vorschlag_art"] == "verbessern"
    (g,) = vort.ereignisse("gruppe")
    assert g["daten"]["ergebnis"] == "angewendet" and g["daten"]["art"] == "verbessern"
    sicht = vort.sicht()
    x_neu, x_alt = sicht.an(SCAN), sicht.an(f"99_Archiv/verbessert/{SCAN}")
    assert x_neu["sha256"] == _sha(neu) and x_alt["sha256"] == _sha(alt)
    assert x_neu["herkunft"] == x_alt["herkunft"]
    (b,) = [e for e in vort.ereignisse("beziehung") if e["daten"]["art"] == "verbessert"]
    assert b["daten"]["alt"]["exemplar"] == x_alt["exemplar"] and b["daten"]["neu"]["exemplar"] == x_neu["exemplar"]
    protokoll = json.loads((vort.bereich / "verbessern" / "pruefung" / f"{_sha(neu)}.json").read_text("ascii"))
    assert protokoll["seiten_alt"] == protokoll["seiten_neu"] == 2
    assert protokoll["drehungen"] == [0, 90] and protokoll["pixel_max"] <= av.PIXEL_TOLERANZ
    assert {"ocrmypdf", "qpdf", "gs"} <= set(protokoll["werkzeuge"])

    assert vort.benennen_main("zurueck", str(vort.wurzel), "--datei", SCAN) == 0      # Engine (03-05i)
    _nur_zahlen(capsys.readouterr().out)
    assert (vort.wurzel / SCAN).read_bytes() == alt
    assert (vort.wurzel / "99_Archiv" / "verbessert-zurueck" / SCAN).read_bytes() == neu
    assert not archiv.exists()
    assert len(list(vort.umzug.glob("journal-*.jsonl"))) == 1
    assert len(list(vort.umzug.glob("zurueck-*.jsonl"))) == 1
    assert [e["daten"]["ergebnis"] for e in vort.ereignisse("ruecknahme")] == ["ausgefuehrt"]


@mit_werkzeugen
def test_zurueck_ueber_das_journal(vort, capsys):
    alt = schiefer_scan(vort)
    benenne(vort)
    assert vort.main("verbessern", str(vort.wurzel), "--ordner", BANK, "--sicherung", str(vort.sichere())) == 0
    neu = (vort.wurzel / SCAN).read_bytes()
    (journal,) = vort.umzug.glob("journal-*.jsonl")
    assert vort.benennen_main("zurueck", str(journal)) == 0
    assert (vort.wurzel / SCAN).read_bytes() == alt
    assert (vort.wurzel / "99_Archiv" / "zurueckgenommen" / SCAN).read_bytes() == neu
    assert [e["daten"]["auswahl"]["art"] for e in vort.ereignisse("ruecknahme")] == ["journal"]
    _nur_zahlen(capsys.readouterr().out)


@mit_werkzeugen
def test_zurueck_datei_ohne_verbesserung(vort, capsys):
    schiefer_scan(vort)
    assert vort.benennen_main("zurueck", str(vort.wurzel), "--datei", SCAN) == 2
    assert "nicht_verbessert" in capsys.readouterr().out
    with pytest.raises(SystemExit) as fehler:                   # der eigene Rueckweg aus 03-02g entfaellt
        vort.main("zurueck", str(vort.wurzel), "--datei", SCAN)
    assert fehler.value.code == 2


@mit_werkzeugen
def test_herkunft_bleibt_bei_belegtem_archivziel(vort):
    alt = schiefer_scan(vort)
    belegt = vort.wurzel / "99_Archiv" / "verbessert" / SCAN
    belegt.parent.mkdir(parents=True)
    belegt.write_bytes(b"%PDF fremd")
    benenne(vort)
    vor = vort.sicht().an(SCAN)["herkunft"]
    assert vor
    assert vort.main("verbessern", str(vort.wurzel), "--ordner", BANK, "--sicherung", str(vort.sichere())) == 0
    archiviert = belegt.with_name("scan_0001-2.pdf")
    assert archiviert.read_bytes() == alt and belegt.read_bytes() == b"%PDF fremd"
    sicht = vort.sicht()
    assert sicht.an(SCAN)["herkunft"] == vor
    assert sicht.an(f"99_Archiv/verbessert/{BANK}/scan_0001-2.pdf")["herkunft"] == vor
    assert vort.benennen_main("zurueck", str(vort.wurzel), "--datei", SCAN) == 0
    assert (vort.wurzel / SCAN).read_bytes() == alt
    assert vort.sicht().an(SCAN)["herkunft"] == vor


def test_werkzeug_fehlt(vort, monkeypatch, capsys):
    schiefer_scan(vort)
    monkeypatch.setattr(av.shutil, "which", lambda name: None if name == "ocrmypdf" else "/bin/" + name)
    assert vort.main("verbessern", str(vort.wurzel), "--ordner", BANK) == 2
    ausgabe = capsys.readouterr().out
    assert "brew install" in ausgabe and "ocrmypdf" in ausgabe
    assert not list(vort.umzug.glob("journal-*.jsonl"))


# --- Task 2: Pruefungen, Auswahl, Leerseiten -----------------------------------------------------------------------

SAUBER = ("Sehr geehrte Damen und Herren wir danken Ihnen fuer Ihre Bestellung und senden Ihnen hiermit die Rechnung "
          "fuer die gelieferten Waren Bitte bezahlen Sie den Betrag innerhalb von dreissig Tagen auf unser Konto "
          "Bei Fragen stehen wir Ihnen gerne zur Verfuegung Mit freundlichen Gruessen Ihre Musterfirma")
WIRR = "xq zrv vbnq ptkw qqzx lmnv wrtz hjkq zzpx qwvr " * 6


def scan_mit_text(pfad: Path, bilder: list[Image.Image], tmp: Path, text: str, anhang: bytes = b"") -> bytes:
    """Bild-PDF mit unsichtbarer Textschicht (Render-Modus 3), wie ein frueherer OCR-Lauf."""
    pfad.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(pfad), pagesize=A4)
    for i, bild in enumerate(bilder):
        datei = tmp / f"tbild-{i}-{id(bild)}.png"
        bild.save(datei)
        c.drawImage(str(datei), 0, 0, *A4)
        if text:
            t = c.beginText(72, 760)
            t.setTextRenderMode(3)
            for n in range(0, len(text), 80):
                t.textLine(text[n:n + 80])
            c.drawText(t)
        c.showPage()
    c.save()
    if anhang:
        with open(pfad, "ab") as f:
            f.write(anhang)
    return pfad.read_bytes()


def _lauf(o: VOrt, bauer=None, leer: bool = False, rel: str = BANK):
    benenne(o)
    return av.verbessern(o.wurzel, rel, o.basis, o.umzug, o.sichere(), mit_leerseiten=leer, bauer=bauer)


def _kopie_bauer(erzeuge):
    def bauer(alt: Path, bau: Path, titel):
        ziel = bau / "gebaut.pdf"
        erzeuge(ziel, alt, bau)
        return ziel
    return bauer


@mit_werkzeugen
@pytest.mark.parametrize("fall", ["pixel", "seiten", "bau_fehler", "ohne_nutzen", "groesser"])
def test_fassung_wird_verworfen(vort, fall):
    bilder = [seitenbild(WOERTER), seitenbild(["Seite zwei"])]
    alt = scan_pdf(vort.wurzel / SCAN, bilder, vort.tmp)

    def erzeuge(ziel: Path, quelle: Path, bau: Path) -> None:
        if fall == "pixel":
            anders = seitenbild(["Seite zwei"])
            for dx in (0, 1):
                for dy in (0, 1):
                    anders.putpixel((600 + dx, 900 + dy), 0)
            scan_pdf(ziel, [bilder[0], anders], bau)
        elif fall == "seiten":
            scan_pdf(ziel, bilder[:1], bau)
        elif fall == "bau_fehler":
            raise av._BauFehler
        elif fall == "ohne_nutzen":
            shutil.copyfile(quelle, ziel)
        else:
            # Groesser, aber gueltig (03-05k: Muell hinter %%EOF faengt schon `qpdf --check` ab)
            from pypdf import PdfWriter
            w = PdfWriter(clone_from=PdfReader(str(quelle)))
            w.add_metadata({"/Zusatz": "x" * 50000})
            with open(ziel, "wb") as f:
                w.write(f)

    zahlen, angewendet = _lauf(vort, _kopie_bauer(erzeuge))
    assert zahlen[fall] == 1 and zahlen["ersetzen"] == 0 and angewendet["gruppen"] == 0
    assert (vort.wurzel / SCAN).read_bytes() == alt
    assert not list(vort.umzug.glob("journal-*.jsonl"))


@mit_werkzeugen
def test_textschicht_schlechter(vort):
    bilder = [seitenbild(WOERTER)]
    alt = scan_mit_text(vort.wurzel / SCAN, bilder, vort.tmp, SAUBER)
    bauer = _kopie_bauer(lambda ziel, quelle, bau: scan_mit_text(ziel, bilder, bau, WIRR))
    zahlen, _ = _lauf(vort, bauer)
    # Seit 03-05k greift der Vergleich je Seite vor dem Gesamturteil (V-3).
    assert zahlen["text_seite_schlechter"] == 1 and (vort.wurzel / SCAN).read_bytes() == alt


@mit_werkzeugen
def test_nur_scans_werden_veraendert(vort):
    from pypdf import PdfWriter
    digital = digital_pdf(vort.wurzel / DIGITAL)
    w = PdfWriter(clone_from=PdfReader(str(vort.wurzel / DIGITAL)))
    w.encrypt("geheim-test")
    geschuetzt = vort.wurzel / f"{BANK}/Geschuetzt.pdf"
    with open(geschuetzt, "wb") as f:
        w.write(f)
    gemischt = vort.wurzel / f"{BANK}/Gemischt.pdf"
    c = canvas.Canvas(str(gemischt), pagesize=A4)
    datei = vort.tmp / "gemischt.png"
    seitenbild(WOERTER).save(datei)
    c.drawImage(str(datei), 0, 0, *A4)
    c.showPage()
    c.drawString(72, 700, "Sichtbarer Text")
    c.showPage()
    c.save()
    vorher = {p: p.read_bytes() for p in (vort.wurzel / BANK).iterdir()}
    zahlen, angewendet = _lauf(vort)
    assert (zahlen["digital"], zahlen["verschluesselt"], zahlen["gemischt"]) == (1, 1, 1)
    assert angewendet["gruppen"] == 0
    assert {p: p.read_bytes() for p in (vort.wurzel / BANK).iterdir()} == vorher
    assert (vort.wurzel / DIGITAL).read_bytes() == digital


@mit_werkzeugen
def test_schon_verbessert_und_zurueckgenommen(vort):
    alt = schiefer_scan(vort)
    zahlen, angewendet = _lauf(vort)
    assert zahlen["ersetzen"] == 1 and angewendet["angewendet"] == 1
    zahlen, angewendet = _lauf(vort)
    assert zahlen["schon_verbessert"] == 1 and zahlen["dateien"] == 0
    (lauf_journal,) = vort.umzug.glob("journal-*.jsonl")
    assert vort.benennen_main("zurueck", str(vort.wurzel), "--datei", SCAN) == 0
    assert (vort.wurzel / SCAN).read_bytes() == alt
    zahlen, angewendet = _lauf(vort)
    assert zahlen["zurueckgenommen"] == 1 and angewendet["gruppen"] == 0
    assert (vort.wurzel / SCAN).read_bytes() == alt
    # Der Lauf-Rueckweg uebergeht das schon Zurueckgenommene, statt zu blockieren (03-05i).
    assert vort.benennen_main("zurueck", str(lauf_journal)) == 0
    assert (vort.wurzel / SCAN).read_bytes() == alt


@mit_werkzeugen
def test_gleicher_neuer_inhalt_nur_einmal(vort):
    bilder = [seitenbild(WOERTER)]
    alt = scan_pdf(vort.wurzel / SCAN, bilder, vort.tmp)
    (vort.wurzel / f"{BANK}/scan_0002.pdf").write_bytes(alt)
    vorlage = vort.tmp / "vorlage.pdf"
    scan_mit_text(vorlage, bilder, vort.tmp, SAUBER)          # einmal erzeugt: beide Bauten liefern dieselben Bytes
    bauer = _kopie_bauer(lambda ziel, quelle, bau: shutil.copyfile(vorlage, ziel))
    zahlen, angewendet = _lauf(vort, bauer)
    assert zahlen["ersetzen"] == 1 and zahlen["gleicher_inhalt"] == 1 and angewendet["angewendet"] == 1


def test_leerseiten_regel():
    leer = seitenbild()
    assert av.ist_leer(leer.resize((827, 1169)), "", 2, 3)
    assert not av.ist_leer(leer.resize((827, 1169)), "", 3, 3)          # ungerade
    assert not av.ist_leer(leer.resize((827, 1169)), "", 1, 1)          # einseitig
    assert not av.ist_leer(leer.resize((827, 1169)), "Ja", 2, 2)        # ein Wort
    assert not av.ist_leer(seitenbild(kritzel=True).resize((827, 1169)), "", 2, 2)   # Unterschrift > 2 mm
    assert av.ist_leer(seitenbild(punkt=True), "", 2, 2, dpi=150)       # ein Staubkorn
    assert not av.ist_leer(seitenbild(["Seite"]).resize((827, 1169)), "", 2, 2)


def _markierungen(o: VOrt) -> list[dict]:
    return [e["daten"] for e in o.ereignisse("markierung")]


@mit_werkzeugen
def test_leerseite_nur_markiert(vort):
    """B20: ohne Schalter bleibt die leere Seite; sie wird nur markiert (Ereignis markierung art leerseite)."""
    alt = scan_pdf(vort.wurzel / SCAN, [seitenbild(WOERTER), seitenbild(), seitenbild(WOERTER)], vort.tmp)
    dokument = vort.sicht().an(SCAN)["exemplar"]
    zahlen, angewendet = _lauf(vort)
    assert zahlen["ersetzen"] == 1 and angewendet["angewendet"] == 1          # Nutzen: Textschicht
    assert len(PdfReader(str(vort.wurzel / SCAN)).pages) == 3
    assert (vort.wurzel / "99_Archiv" / "verbessert" / SCAN).read_bytes() == alt
    assert _protokoll(vort)["entfernt"] == []
    (m,) = _markierungen(vort)
    assert (m["dokument"], m["art"], m["seiten"], m["grund"], m["aktiv"], m["entfernt"]) == (
        dokument, "leerseite", [2], "verbessern", True, False)
    sicht = vort.sicht()
    assert sicht.markierungen(dokument)["leerseite"]["seiten"] == [2]
    zahlen, _ = _lauf(vort)                                  # schon verbessert: keine zweite Markierung
    assert len(_markierungen(vort)) == 1


@mit_werkzeugen
def test_leerseite_mit_schalter_entfernt_und_markiert(vort):
    alt = scan_pdf(vort.wurzel / SCAN, [seitenbild(WOERTER), seitenbild(), seitenbild(WOERTER)], vort.tmp)
    zahlen, angewendet = _lauf(vort, leer=True)
    assert zahlen["ersetzen"] == 1 and angewendet["angewendet"] == 1
    assert len(PdfReader(str(vort.wurzel / SCAN)).pages) == 2
    assert (vort.wurzel / "99_Archiv" / "verbessert" / SCAN).read_bytes() == alt
    assert _protokoll(vort)["entfernt"] == [2]
    (m,) = _markierungen(vort)
    assert (m["art"], m["seiten"], m["entfernt"]) == ("leerseite", [2], True)


@mit_werkzeugen
def test_probe_markiert_nicht(vort):
    scan_pdf(vort.wurzel / SCAN, [seitenbild(WOERTER), seitenbild(), seitenbild(WOERTER)], vort.tmp)
    benenne(vort)
    av.messen_verbessern(vort.wurzel, BANK, vort.basis, vort.umzug)
    assert _markierungen(vort) == []


# --- Task 3: Probe ---------------------------------------------------------------------------------------------------

@mit_werkzeugen
def test_probe_ersetzt_nichts(vort, capsys):
    schiefer_scan(vort)
    digital_pdf(vort.wurzel / DIGITAL)
    benenne(vort)
    vorher = {p: p.read_bytes() for p in (vort.wurzel / BANK).iterdir()}
    assert vort.main("messen-verbessern", str(vort.wurzel), "--ordner", BANK) == 0
    ausgabe = capsys.readouterr().out
    _nur_zahlen(ausgabe)
    assert "ersetzen=1" in ausgabe and "digital=1" in ausgabe
    assert {p: p.read_bytes() for p in (vort.wurzel / BANK).iterdir()} == vorher
    assert not (vort.wurzel / "99_Archiv").exists()
    assert not list(vort.umzug.glob("journal-*.jsonl")) and not vort.ereignisse("vorschlag")
    seite = vort.bereich / "verbessern-probe.html"
    assert stat.S_IMODE(seite.stat().st_mode) == 0o600
    inhalt = seite.read_text(encoding="utf-8")
    assert "default-src 'none'" in inhalt and "<script" not in inhalt and "http" not in inhalt.replace(
        "http-equiv", "")
    assert inhalt.count("data:image/png;base64,") == 4        # zwei Seiten vorher und nachher
    assert "scan_0001.pdf" in inhalt
    assert list((vort.bereich / "verbessern").glob("probe-*/*/neu.pdf"))
    # Zweite Probe: die vorige Seite geht nach verlauf/.
    assert vort.main("messen-verbessern", str(vort.wurzel), "--ordner", BANK, "--anzahl", "1") == 0
    assert len(list((vort.bereich / "verlauf").glob("verbessern-probe-*.html"))) == 1


def test_probe_werkzeug_fehlt(vort, monkeypatch, capsys):
    monkeypatch.setattr(av.shutil, "which", lambda name: None)
    assert vort.main("messen-verbessern", str(vort.wurzel), "--ordner", BANK) == 2
    assert "brew install" in capsys.readouterr().out
    assert not (vort.bereich / "verbessern-probe.html").exists()


@mit_werkzeugen
@pytest.mark.parametrize("ergebnis", [None, "nicht_erkannt"])
def test_nicht_benannt_wird_nicht_verbessert(vort, ergebnis, capsys):
    """Verbessern ist die letzte Stufe: ohne Namen aus dem Register (benennen sicher/unsicher) bleibt die Datei."""
    alt = schiefer_scan(vort)
    if ergebnis:
        benenne(vort, ergebnis)
    assert vort.main("verbessern", str(vort.wurzel), "--ordner", BANK, "--sicherung", str(vort.sichere())) == 0
    assert "nicht_benannt=1" in capsys.readouterr().out
    assert (vort.wurzel / SCAN).read_bytes() == alt
    assert not list(vort.umzug.glob("journal-*.jsonl"))


@mit_werkzeugen
def test_unsicher_benannt_wird_ausgewaehlt(vort):
    schiefer_scan(vort)
    benenne(vort, "unsicher")
    zahlen, _ = av.verbessern(vort.wurzel, BANK, vort.basis, vort.umzug, vort.sichere(), anzahl=0)
    assert zahlen["nicht_benannt"] == 0


# --- Nachtrag aus der Vertiefung 2026-11-27 -------------------------------------------------------------------------

def aufbereitet(o: VOrt, drehungen: dict[str, list[int]], lesung: str = "vision") -> None:
    """Wie nach `aufbereiten`: Stand mit der Drehung je Seite (Grad gegen den Uhrzeigersinn, wie lokal_aufbereiten)
    und der Lesung, aus der sie stammt (Vision-Lage, 03-05k)."""
    sicht = o.sicht()
    dokumente = {sicht.an(rel)["sha256"]: {"seiten": [{"nr": n, "drehung": d, "lesung": lesung}
                                                      for n, d in enumerate(liste, 1)]}
                 for rel, liste in drehungen.items()}
    with auf.arbeitsort(o.wurzel, o.bereich):
        auf.sichere_stand(o.wurzel, {"schema": auf.SCHEMA_STAND, "dokumente": dokumente})


def _mit(pfad: Path, aendere) -> bytes:
    from pypdf import PdfWriter
    w = PdfWriter(clone_from=PdfReader(str(pfad)))
    aendere(w)
    with open(pfad, "wb") as f:
        w.write(f)
    return pfad.read_bytes()


def _perms(w) -> None:
    from pypdf.generic import DictionaryObject, NameObject
    w._root_object[NameObject("/Perms")] = DictionaryObject()


def _byterange(w) -> None:
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject
    w._root_object[NameObject("/Zusatz")] = DictionaryObject(
        {NameObject("/ByteRange"): ArrayObject([NumberObject(n) for n in (0, 1, 2, 3)])})


def _xfa(w) -> None:
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject
    w._root_object[NameObject("/AcroForm")] = DictionaryObject(
        {NameObject("/Fields"): ArrayObject(), NameObject("/XFA"): ArrayObject()})


def _verschluesselt(w) -> None:
    w.encrypt(user_password="", owner_password="nur-besitzer", algorithm="RC4-128")


@mit_werkzeugen
@pytest.mark.parametrize("aendere", [_perms, _byterange, _xfa, _verschluesselt])
def test_geschuetzt_bleibt(vort, aendere):
    scan_pdf(vort.wurzel / SCAN, [seitenbild(WOERTER)], vort.tmp)
    alt = _mit(vort.wurzel / SCAN, aendere)
    zahlen, angewendet = _lauf(vort)
    # 03-05k (V5 Prio 2): verschluesselt hat einen eigenen Grund
    assert zahlen["verschluesselt" if aendere is _verschluesselt else "geschuetzt"] == 1 and angewendet["gruppen"] == 0
    assert (vort.wurzel / SCAN).read_bytes() == alt


def _anhang(w) -> None:
    w.add_attachment("steuerauszug.xml", b"<?xml version='1.0'?><auszug betrag='123.45'/>")


def _spion():
    """Bauer, der nur zaehlt: ein geschuetztes PDF darf ihn nie erreichen."""
    aufrufe = []

    def bauer(alt: Path, bau: Path, titel):
        aufrufe.append(alt)
        raise av._BauFehler
    return bauer, aufrufe


@mit_werkzeugen
def test_anhang_nie_angefasst(vort):
    """SOLL 6: PDFs mit Anhaengen (eSteuerauszug) werden nie gebaut, auch nicht als Scan."""
    scan_pdf(vort.wurzel / SCAN, [seitenbild(WOERTER)], vort.tmp)
    alt = _mit(vort.wurzel / SCAN, _anhang)
    bauer, aufrufe = _spion()
    zahlen, angewendet = _lauf(vort, bauer)
    assert zahlen["anhang"] == 1 and zahlen["ersetzen"] == 0 and angewendet["gruppen"] == 0
    assert aufrufe == [] and (vort.wurzel / SCAN).read_bytes() == alt


def test_anhang_als_annotation_heisst_anhang():
    a = {"verschluesselt": False, "signiert": False, "formular": False,
         "seiten": [{"sichtbar": 0, "bild": 1.0, "fremd": False, "drehung": 0}],
         "struktur": {"anhaenge": ["ab" * 32]}}
    assert av.klasse(a) == "anhang"
    a["struktur"]["anhaenge"] = []
    assert av.klasse(a) == "scan"


@mit_werkzeugen
def test_struktur_gleich_meldet_verlorenen_anhang(tmp_path):
    """Reine Funktion (der Fluss erreicht Anhaenge nicht mehr): ein verlorener Anhang ist eine Abweichung."""
    bilder = [seitenbild(WOERTER)]
    ohne = tmp_path / "ohne.pdf"
    scan_pdf(ohne, bilder, tmp_path)
    mit = tmp_path / "mit.pdf"
    shutil.copyfile(ohne, mit)
    _mit(mit, _anhang)
    a_mit, a_ohne = av.analysiere(mit), av.analysiere(ohne)
    assert av.struktur_gleich(a_mit, a_mit, [])
    assert not av.struktur_gleich(a_mit, a_ohne, [])


# --- 03-05k Task 1: dreifache Pruefung (SOLL 6, B19) ---------------------------------------------------------------

def _felder_und_bestaetigung(o: VOrt, rel: str = SCAN) -> tuple[str, dict, dict]:
    """Felder und eine Bestaetigung am Dokument, wie nach `felder` und `lernen`."""
    sicht = o.sicht()
    x = sicht.an(rel)
    with ae.Schreiber(o.bereich, o.bereich.name, "test") as s:
        s.schreibe("felder", {"dokument": x["exemplar"], "exemplar": x["exemplar"], "sha256": x["sha256"],
                              "felder": {"absender": "Erfunden AG", "titel": "Beleg"}, "quelle": "regel",
                              "vorschlag": None, "gruppe": None})
        s.schreibe("bestaetigung", {"dokument": x["exemplar"], "exemplar": x["exemplar"], "feld": "name",
                                    "wert": x["name"], "wie": "nutzer", "korrektur": False, "ereignis": None})
    sicht = o.sicht()
    return x["exemplar"], sicht.felder(x["exemplar"]), sicht.bestaetigungen(x["exemplar"])


def _protokoll(o: VOrt) -> dict:
    (datei,) = (o.bereich / "verbessern" / "pruefung").glob("*.json")
    return json.loads(datei.read_text("ascii"))


@mit_werkzeugen
def test_tracer_dreifache_pruefung(vort, capsys):
    alt = schiefer_scan(vort)
    benenne(vort)
    aufbereitet(vort, {SCAN: [0, 270]})
    dokument, felder, bestaetigt = _felder_und_bestaetigung(vort)
    assert vort.main("verbessern", str(vort.wurzel), "--ordner", BANK, "--sicherung", str(vort.sichere())) == 0
    ausgabe = capsys.readouterr().out
    _nur_zahlen(ausgabe)
    assert ausgabe.strip().splitlines()[-1].startswith("Verbessern: dokumente=1 ersetzt=1 ")
    neu = (vort.wurzel / SCAN).read_bytes()
    assert neu != alt
    p = _protokoll(vort)
    assert [s["seite"] for s in p["seiten"]] == [1, 2]
    assert all(s["dpi"] == av.GLEICHWERTIG_DPI == 150 and s["gleichwertig"] is True
               and s["max_abweichung"] <= av.PIXEL_TOLERANZ for s in p["seiten"])
    assert p["qpdf_neu"] == 0 and "qpdf_alt" in p
    assert [t["seite"] for t in p["text_je_seite"]] == [1, 2]
    assert not any(t["schlechter"] for t in p["text_je_seite"])
    assert {"alt", "neu"} <= set(p["text_je_seite"][0])
    assert p["original"] == f"originale/{_sha(alt)}.pdf"
    original = vort.bereich / p["original"]
    assert original.read_bytes() == alt and stat.S_IMODE(original.stat().st_mode) == 0o400
    sicht = vort.sicht()
    x_neu = sicht.an(SCAN)
    assert x_neu["sha256"] == _sha(neu) and sicht.dokument(x_neu["exemplar"]) == dokument
    assert sicht.felder(dokument) == felder and sicht.bestaetigungen(dokument) == bestaetigt


def _qpdf_attrappe(exit_neu: int):
    def qpdf_check(pdf: Path, bau: Path) -> int:
        return 0 if Path(pdf).name == "alt.pdf" else exit_neu
    return qpdf_check


@mit_werkzeugen
@pytest.mark.parametrize(("exit_neu", "grund"), [(3, "qpdf_warnung"), (2, "qpdf_fehler")])
def test_qpdf_check_original_bleibt(vort, monkeypatch, exit_neu, grund):
    alt = schiefer_scan(vort)
    monkeypatch.setattr(av, "qpdf_check", _qpdf_attrappe(exit_neu))
    zahlen, angewendet = _lauf(vort)
    assert zahlen[grund] == 1 and zahlen["ersetzen"] == 0 and angewendet["gruppen"] == 0
    assert (vort.wurzel / SCAN).read_bytes() == alt
    assert not list(vort.umzug.glob("journal-*.jsonl"))


@mit_werkzeugen
def test_qpdf_warnung_original_bleibt(vort, monkeypatch):
    test_qpdf_check_original_bleibt(vort, monkeypatch, 3, "qpdf_warnung")


@mit_werkzeugen
def test_qpdf_fehler_original_bleibt(vort, monkeypatch):
    test_qpdf_check_original_bleibt(vort, monkeypatch, 2, "qpdf_fehler")


def test_qpdf_check_ohne_werkzeug_ist_fehler(tmp_path, monkeypatch):
    def fehlt(*_a, **_k):
        raise OSError("fehlt")
    monkeypatch.setattr(av, "_lauf", fehlt)
    assert av.qpdf_check(tmp_path / "x.pdf", tmp_path) == 2


@mit_werkzeugen
def test_protokoll_gleichwertig_je_seite(vort, capsys):
    schiefer_scan(vort)
    benenne(vort)
    vorher = {p: p.read_bytes() for p in (vort.wurzel / BANK).iterdir()}
    assert vort.main("messen-verbessern", str(vort.wurzel), "--ordner", BANK) == 0
    ausgabe = capsys.readouterr().out
    _nur_zahlen(ausgabe)
    assert ausgabe.strip().splitlines()[-1].startswith("Verbessern: dokumente=1 ersetzt=1 ")
    assert {p: p.read_bytes() for p in (vort.wurzel / BANK).iterdir()} == vorher
    inhalt = (vort.bereich / "verbessern-probe.html").read_text(encoding="utf-8")
    assert inhalt.count("gleichwertig bei 150 dpi") == 2            # je Seite
    assert "qpdf --check: 0" in inhalt and "Text je Seite: nicht schlechter" in inhalt


def test_text_je_seite_vergleicht_jede_seite(monkeypatch, tmp_path):
    seiten = {"alt.pdf": [SAUBER, WIRR], "neu.pdf": [WIRR, SAUBER]}
    monkeypatch.setattr(av, "texte", lambda pdf: seiten[Path(pdf).name])
    befund = av.text_je_seite(tmp_path / "alt.pdf", tmp_path / "neu.pdf")
    assert [(t["seite"], t["alt"], t["neu"], t["schlechter"]) for t in befund] == [
        (1, "sauber", "schlecht", True), (2, "schlecht", "sauber", False)]


# --- 03-05k Task 2: Text je Seite ----------------------------------------------------------------------------------

def scan_mit_texten(pfad: Path, bilder: list[Image.Image], tmp: Path, texte: list[str]) -> bytes:
    """Wie `scan_mit_text`, aber je Seite eine eigene unsichtbare Textschicht."""
    pfad.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(pfad), pagesize=A4)
    for i, (bild, text) in enumerate(zip(bilder, texte, strict=True)):
        datei = tmp / f"tsbild-{i}-{id(bild)}.png"
        bild.save(datei)
        c.drawImage(str(datei), 0, 0, *A4)
        t = c.beginText(72, 760)
        t.setTextRenderMode(3)
        for n in range(0, len(text), 80):
            t.textLine(text[n:n + 80])
        c.drawText(t)
        c.showPage()
    c.save()
    return pfad.read_bytes()


@mit_werkzeugen
def test_text_eine_seite_schlechter(vort):
    """Seite 1 schlechter, Seite 2 besser, Gesamturteil gleich: das Original bleibt (V-3)."""
    bilder = [seitenbild(WOERTER), seitenbild(["Seite zwei"])]
    alt = scan_mit_texten(vort.wurzel / SCAN, bilder, vort.tmp, [SAUBER, WIRR])
    bauer = _kopie_bauer(lambda ziel, quelle, bau: scan_mit_texten(ziel, bilder, bau, [WIRR, SAUBER]))
    zahlen, angewendet = _lauf(vort, bauer)
    assert zahlen["text_seite_schlechter"] == 1 and angewendet["gruppen"] == 0
    assert (vort.wurzel / SCAN).read_bytes() == alt


# --- 03-05k Task 3: Vorpruefung und Strukturvergleich nach Recherche V5 Prio 1-3 -----------------------------------

def _spion_lauf(o: VOrt, aendere=None, datei: bytes | None = None):
    """Ein einseitiger Scan, veraendert; Lauf mit Spion-Bauer. (zahlen, Aufrufe des Bauers, Bytes vorher)."""
    if datei is None:
        scan_pdf(o.wurzel / SCAN, [seitenbild(WOERTER)], o.tmp)
        alt = _mit(o.wurzel / SCAN, aendere) if aendere else (o.wurzel / SCAN).read_bytes()
    else:
        alt = datei
    bauer, aufrufe = _spion()
    zahlen, angewendet = _lauf(o, bauer)
    assert angewendet["gruppen"] == 0 and (o.wurzel / SCAN).read_bytes() == alt
    return zahlen, aufrufe


def _formular(w, felder, sigflags=None) -> None:
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject
    form = DictionaryObject({NameObject("/Fields"): ArrayObject(felder)})
    if sigflags is not None:
        form[NameObject("/SigFlags")] = NumberObject(sigflags)
    w._root_object[NameObject("/AcroForm")] = form


def _sigfeld(**zusatz):
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject
    feld = DictionaryObject({NameObject("/FT"): NameObject("/Sig"), NameObject("/T"): TextStringObject("Sig1")})
    if zusatz.get("widget"):
        feld[NameObject("/Subtype")] = NameObject("/Widget")
        feld[NameObject("/Rect")] = ArrayObject([NumberObject(0)] * 4)
    return feld


def _kids(w) -> None:
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, TextStringObject
    eltern = DictionaryObject({NameObject("/T"): TextStringObject("Gruppe"),
                               NameObject("/Kids"): ArrayObject([_sigfeld()])})
    _formular(w, [eltern])


def _sigflags_widget(w) -> None:                       # f10: unsichtbare Signatur, SigFlags 3
    _formular(w, [_sigfeld(widget=True)], sigflags=3)


def _sigfeld_ohne_flags(w) -> None:                    # f11
    _formular(w, [_sigfeld()])


@mit_werkzeugen
def test_perms_geschuetzt(vort):
    """f12: `/Perms` (DocMDP, UR3) ohne Formular wird nie gebaut."""
    zahlen, aufrufe = _spion_lauf(vort, _perms)
    assert zahlen["geschuetzt"] == 1 and aufrufe == []


@mit_werkzeugen
@pytest.mark.parametrize("aendere", [_kids, _sigflags_widget, _sigfeld_ohne_flags, _byterange])
def test_signatur_in_kids_geschuetzt(vort, aendere):
    """f16 (Signatur in `Kids`), f10, f11 und der Rueckfall `/ByteRange` in den Rohbytes."""
    zahlen, aufrufe = _spion_lauf(vort, aendere)
    assert zahlen["geschuetzt"] == 1 and aufrufe == []


@mit_werkzeugen
@pytest.mark.parametrize("benutzer", ["", "benutzer-test"])
def test_besitzerpasswort_verschluesselt(vort, benutzer):
    """f09 (nur Besitzerpasswort, AES-256: ocrmypdf entfernte es still) und f08 (Benutzerpasswort): Grund
    `verschluesselt`, nie gebaut."""
    import subprocess
    klar = vort.tmp / "klar.pdf"
    scan_pdf(klar, [seitenbild(WOERTER)], vort.tmp)
    (vort.wurzel / BANK).mkdir(parents=True, exist_ok=True)
    subprocess.run(["qpdf", "--encrypt", f"--user-password={benutzer}", "--owner-password=besitzer-test",
                    "--bits=256", "--", str(klar), str(vort.wurzel / SCAN)], check=True)
    zahlen, aufrufe = _spion_lauf(vort, datei=(vort.wurzel / SCAN).read_bytes())
    assert zahlen["verschluesselt"] == 1 and zahlen["geschuetzt"] == 0 and aufrufe == []


def _needs_rendering(w) -> None:
    from pypdf.generic import BooleanObject, NameObject
    w._root_object[NameObject("/NeedsRendering")] = BooleanObject(True)


@mit_werkzeugen
@pytest.mark.parametrize("aendere", [_xfa, _needs_rendering])
def test_xfa_geschuetzt(vort, aendere):
    """f14: `/XFA` ohne Felder und dynamisches XFA (`/NeedsRendering`) gelten als Formular."""
    zahlen, aufrufe = _spion_lauf(vort, aendere)
    assert zahlen["geschuetzt"] == 1 and aufrufe == []


def form_ocr_pdf(pfad: Path, tmp: Path, text: str = SAUBER) -> bytes:
    """Seite = ein Form-XObject mit ganzseitigem Bild und unsichtbarer Textschicht (`Tr 3`), wie manche
    Scanprogramme."""
    pfad.parent.mkdir(parents=True, exist_ok=True)
    datei = tmp / "form-bild.png"
    seitenbild(WOERTER).save(datei)
    c = canvas.Canvas(str(pfad), pagesize=A4)
    c.beginForm("seite")
    c.drawImage(str(datei), 0, 0, *A4)
    t = c.beginText(72, 760)
    t.setTextRenderMode(3)
    t.textLine(text[:80])
    c.drawText(t)
    c.endForm()
    c.doForm("seite")
    c.showPage()
    c.save()
    return pfad.read_bytes()


@mit_werkzeugen
def test_schon_ocr(vort):
    """V5 Prio 3: vorhandene OCR in einem Form-XObject heisst `schon_ocr`, nie unklar; seit 05r wird es gebaut wie ein
    Scan (die alte unsichtbare Schicht wird ersetzt)."""
    alt = form_ocr_pdf(vort.wurzel / SCAN, vort.tmp)
    a = av.analysiere(vort.wurzel / SCAN)
    assert av.klasse(a) == "schon_ocr"
    bauer, aufrufe = _spion()
    zahlen, angewendet = _lauf(vort, bauer)
    assert zahlen["unklar"] == 0 and len(aufrufe) == 1 and zahlen["schon_ocr_gebaut"] == 1
    assert (vort.wurzel / SCAN).read_bytes() == alt                    # Bau scheiterte: Original bleibt
    assert "schon_ocr" in av.GRUENDE


def reicher_scan(pfad: Path, tmp: Path) -> bytes:
    """f06 ohne Anhang: Scan mit Lesezeichen, Seitenbeschriftung, Ausgabeabsicht (ICC), Link und internem Link."""
    from pypdf import PdfWriter
    from pypdf.annotations import Link
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, StreamObject, TextStringObject
    scan_pdf(pfad, [seitenbild(WOERTER), seitenbild(["Seite zwei"])], tmp)
    w = PdfWriter(clone_from=PdfReader(str(pfad)))
    w.add_outline_item("Kapitel eins", 0)
    w.add_outline_item("Kapitel zwei", 1)
    w.set_page_label(0, 1, style="/D", prefix="S-")
    w.add_annotation(0, Link(rect=(50, 50, 200, 80), url="https://beispiel.invalid/a"))
    w.add_annotation(0, Link(rect=(50, 100, 200, 130), target_page_index=1))
    icc = StreamObject()
    icc.set_data(b"erfundenes-farbprofil-" * 20)
    absicht = DictionaryObject({NameObject("/Type"): NameObject("/OutputIntent"),
                                NameObject("/S"): NameObject("/GTS_PDFA1"),
                                NameObject("/OutputConditionIdentifier"): TextStringObject("Erfunden"),
                                NameObject("/DestOutputProfile"): w._add_object(icc)})
    w._root_object[NameObject("/OutputIntents")] = ArrayObject([absicht])
    with open(pfad, "wb") as f:
        w.write(f)
    return pfad.read_bytes()


def _anders_link(w) -> None:
    from pypdf.generic import NameObject, TextStringObject
    for a in w.pages[0]["/Annots"]:
        a = a.get_object()
        if "/A" in a and "/URI" in a["/A"]:
            a["/A"][NameObject("/URI")] = TextStringObject("https://beispiel.invalid/b")


def _anders_label(w) -> None:
    w.set_page_label(0, 1, style="/r")


def _anders_lesezeichen(w) -> None:
    w.add_outline_item("Kapitel drei", 1)


def _anders_icc(w) -> None:
    profil = w._root_object["/OutputIntents"][0].get_object()["/DestOutputProfile"].get_object()
    profil.set_data(b"anderes-farbprofil-" * 20)


def _leeres_formular(w) -> None:
    _formular(w, [])


@mit_werkzeugen
@pytest.mark.parametrize(("aendere", "merkmal"), [
    (_anhang, "anhaenge"), (_anders_link, "annotationen"), (_anders_lesezeichen, "lesezeichen"),
    (_anders_label, "seitenbeschriftung"), (_anders_icc, "ausgabeabsichten"), (_leeres_formular, "formular"),
    (_perms, "perms"), (_verschluesselt, "encrypt")])
def test_struktur_je_merkmal(tmp_path, aendere, merkmal):
    """V5 Prio 1: jede Strukturaenderung hat ihr Merkmal; der Bau selbst (ocrmypdf) aendert keines (f06)."""
    basis = tmp_path / "basis.pdf"
    reicher_scan(basis, tmp_path)
    a_basis = av.analysiere(basis)
    assert a_basis["struktur"]["lesezeichen"] == 2 and a_basis["struktur"]["seitenbeschriftung"]
    assert a_basis["struktur"]["ausgabeabsichten"] and a_basis["struktur"]["annotationen"][0]
    anders = tmp_path / "anders.pdf"
    shutil.copyfile(basis, anders)
    _mit(anders, aendere)
    assert av.struktur_abweichungen(a_basis, av.analysiere(anders), []) == [merkmal]
    assert av.struktur_abweichungen(a_basis, a_basis, []) == []


@mit_werkzeugen
def test_struktur_bleibt_beim_bau(tmp_path):
    basis = tmp_path / "basis.pdf"
    reicher_scan(basis, tmp_path)
    bau = tmp_path / "bau"
    af.lege_arbeitsordner_an(bau)
    neu = av.baue(basis, bau, None)
    assert av.struktur_abweichungen(av.analysiere(basis), av.analysiere(neu), []) == []


@mit_werkzeugen
def test_zweiter_renderer(vort, monkeypatch):
    """V5 Prio 3: pdftoppm als Gegenprobe; ohne pdftoppm uebersprungen und gezaehlt; sieht es eine Abweichung, die
    Ghostscript nicht sieht, bleibt das Original."""
    if shutil.which("pdftoppm") is None:
        pytest.skip("pdftoppm fehlt")
    alt = schiefer_scan(vort)
    zahlen, _ = _lauf(vort)
    assert zahlen["ersetzen"] == 1 and zahlen["ohne_zweiten_renderer"] == 0
    p = _protokoll(vort)
    assert p["zweiter_renderer"] is True
    assert all(s["max_abweichung_pdftoppm"] <= av.PIXEL_TOLERANZ for s in p["seiten"])
    assert p["updates_alt"] == 0 and isinstance(p["osd"], list) and len(p["osd"]) == 2
    assert isinstance(p["ocr_warnungen"], list)

    vort2 = VOrt(vort.tmp / "zwei")
    vort2.wurzel.mkdir(parents=True)
    liste = vort.tmp / "freigabe2.yaml"
    liste.write_text(f"freigegeben:\n  - {json.dumps(str(vort2.wurzel))}\n", encoding="utf-8")
    liste.chmod(0o600)
    monkeypatch.setattr(af, "FREIGABE", liste)
    alt2 = schiefer_scan(vort2)
    echt = av.rendere_zweit

    def anders(pdf, ziel, dpi):
        bilder = echt(pdf, ziel, dpi)
        if bilder and ziel.name.endswith("neu"):
            with Image.open(bilder[0]) as b:
                b = b.convert("RGB")
                b.putpixel((10, 10), (0, 0, 0))
                b.save(bilder[0])
        return bilder
    monkeypatch.setattr(av, "rendere_zweit", anders)
    zahlen, _ = _lauf(vort2)
    assert zahlen["pixel"] == 1 and (vort2.wurzel / SCAN).read_bytes() == alt2

    monkeypatch.setattr(av, "rendere_zweit", lambda pdf, ziel, dpi: None)
    vort3 = VOrt(vort.tmp / "drei")
    vort3.wurzel.mkdir(parents=True)
    liste.write_text(f"freigegeben:\n  - {json.dumps(str(vort3.wurzel))}\n", encoding="utf-8")
    schiefer_scan(vort3)
    zahlen, _ = _lauf(vort3)
    assert zahlen["ersetzen"] == 1 and zahlen["ohne_zweiten_renderer"] == 1
    assert alt != b""


def test_updates_mit_linearisierung():
    """V2 e: Updates = Anzahl %%EOF - (2 wenn linearisiert, sonst 1)."""
    assert av.updates({"eof": 1, "linearisiert": False}) == 0
    assert av.updates({"eof": 4, "linearisiert": False}) == 3
    assert av.updates({"eof": 2, "linearisiert": True}) == 0
    assert av.updates({"eof": 3, "linearisiert": True}) == 1


# --- 03-05k Task 4: Drehung aus der Vision-Lage, Messzeile -----------------------------------------------------------

def _bilddaten(pfad: Path) -> list[list[str]]:
    """SHA-256 der Rohdaten aller Bilder je Seite (Drehung darf sie nicht beruehren)."""
    ergebnis = []
    for seite in PdfReader(str(pfad)).pages:
        xo = seite["/Resources"].get_object().get("/XObject") or {}
        ergebnis.append(sorted(_sha(xo[k].get_object()._data) for k in xo))
    return ergebnis


def _mitschreiber():
    """Bauer, der die Eingabe aufhebt und dann wirklich baut."""
    eingaben = []

    def bauer(alt: Path, bau: Path, titel):
        kopie = bau / f"eingabe-{len(eingaben)}.pdf"
        shutil.copyfile(alt, kopie)
        eingaben.append(kopie)
        return av.baue(alt, bau, titel)
    return bauer, eingaben


@mit_werkzeugen
@pytest.mark.parametrize(("bild", "vision", "rotate"), [(90, 270, 90), (180, 180, 180)])
def test_drehung_aus_vision(vort, bild, vision, rotate):
    """V5 Prio 1: `/Rotate` aus der Vision-Lage selbst gesetzt (pypdf), ocrmypdf ohne `--rotate-pages`."""
    alt = scan_pdf(vort.wurzel / SCAN, [seitenbild(WOERTER), seitenbild(WOERTER, gedreht=bild)], vort.tmp)
    benenne(vort)
    aufbereitet(vort, {SCAN: [0, vision]})
    bauer, eingaben = _mitschreiber()
    zahlen, angewendet = av.verbessern(vort.wurzel, BANK, vort.basis, vort.umzug, vort.sichere(), bauer=bauer)
    assert zahlen["ersetzen"] == 1 and angewendet["angewendet"] == 1 and zahlen["drehung_offen"] == 0
    (eingabe,) = eingaben
    assert _drehungen(eingabe) == [0, rotate]
    assert _bilddaten(eingabe) == _bilddaten(vort.wurzel / "99_Archiv" / "verbessert" / SCAN)    # Bild unberuehrt
    assert (vort.wurzel / "99_Archiv" / "verbessert" / SCAN).read_bytes() == alt
    assert _drehungen(vort.wurzel / SCAN) == [0, rotate]
    assert "4711" in (PdfReader(str(vort.wurzel / SCAN)).pages[1].extract_text() or "")
    p = _protokoll(vort)
    assert p["gedreht"] == [0, rotate] and p["drehung_quelle"] == ["vision", "vision"]


def test_kein_rotate_pages_im_bau():
    quelltext = "\n".join(z for z in Path(av.__file__).read_text(encoding="utf-8").splitlines()
                          if not z.lstrip().startswith("#"))
    assert '"--rotate-pages' not in quelltext and "rotate-pages-threshold" not in quelltext


@mit_werkzeugen
def test_geerbte_drehung_und_cropbox_bleiben(vort):
    """f15: `/Rotate` vom `/Pages`-Knoten geerbt und eine CropBox bleiben, wenn Vision nichts zu drehen findet."""
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, FloatObject, NameObject, NumberObject
    scan_pdf(vort.wurzel / SCAN, [seitenbild(WOERTER, gedreht=270)], vort.tmp)
    w = PdfWriter(clone_from=PdfReader(str(vort.wurzel / SCAN)))
    w._root_object["/Pages"].get_object()[NameObject("/Rotate")] = NumberObject(90)
    del w.pages[0]["/Rotate"]                                  # reportlab schreibt /Rotate 0 an die Seite
    w.pages[0][NameObject("/CropBox")] = ArrayObject([FloatObject(v) for v in (10, 10, 832, 585)])
    with open(vort.wurzel / SCAN, "wb") as f:
        w.write(f)
    benenne(vort)
    aufbereitet(vort, {SCAN: [0]})
    zahlen, angewendet = av.verbessern(vort.wurzel, BANK, vort.basis, vort.umzug, vort.sichere())
    assert zahlen["ersetzen"] == 1
    neu = PdfReader(str(vort.wurzel / SCAN)).pages[0]
    assert int(neu.get("/Rotate", 0)) % 360 == 90
    assert [round(float(v)) for v in neu.cropbox] == [10, 10, 832, 585]


@mit_werkzeugen
def test_osd_widerspricht_vision(vort, monkeypatch):
    """Sagt tesseract-OSD eine Drehung, Vision keine, gilt Vision; der Widerspruch steht im Protokoll."""
    alt = scan_pdf(vort.wurzel / SCAN, [seitenbild(WOERTER), seitenbild(WOERTER)], vort.tmp)
    benenne(vort)
    aufbereitet(vort, {SCAN: [0, 0]})
    monkeypatch.setattr(av, "osd", lambda bild, bau: {"drehung": 90, "konfidenz": 30.0})
    zahlen, _ = av.verbessern(vort.wurzel, BANK, vort.basis, vort.umzug, vort.sichere())
    assert zahlen["ersetzen"] == 1 and zahlen["osd_widerspruch"] == 1
    assert _drehungen(vort.wurzel / SCAN) == [0, 0]
    p = _protokoll(vort)
    assert [o["widerspruch"] for o in p["osd"]] == [True, True] and p["gedreht"] == [0, 0]
    assert (vort.wurzel / "99_Archiv" / "verbessert" / SCAN).read_bytes() == alt


@mit_werkzeugen
@pytest.mark.parametrize("stand", [None, "tesseract"])
def test_ohne_vision_keine_drehung(vort, stand, monkeypatch):
    """Bleibt die Lage unbestimmt (keine Vision-Lage, auch tesseract nicht, 03-05l), wird nicht gedreht: Zaehler
    drehung_offen je Seite."""
    monkeypatch.setattr(av, "tesseract_lage", lambda bild, bau: None)
    schiefer_scan(vort)
    benenne(vort)
    if stand:
        aufbereitet(vort, {SCAN: [0, 270]}, lesung=stand)
    zahlen, angewendet = av.verbessern(vort.wurzel, BANK, vort.basis, vort.umzug, vort.sichere())
    assert zahlen["ersetzen"] == 1 and zahlen["drehung_offen"] == 2       # Textschicht lohnt sich trotzdem
    assert _drehungen(vort.wurzel / SCAN) == [0, 0]
    assert _protokoll(vort)["drehung_quelle"] == ["offen", "offen"]


ZEILE = re.compile(r"^Verbessern: dokumente=(\d+) ersetzt=(\d+) sauber=(\d+)\u2192(\d+) mittel=(\d+)\u2192(\d+) "
                   r"schlecht=(\d+)\u2192(\d+) gedreht=(\d+) groesse_vorher=(\d+) groesse_nachher=(\d+)"
                   r" begradigt=(\d+) zugeschnitten=(\d+) verkleinert=(\d+) gemischte_groessen=(\d+)\u2192(\d+)"
                   r" gemischte_ausrichtung=(\d+)\u2192(\d+)"
                   r" dpi_min=(\d+|-)"
                   r" verworfen_tinte_fehlt=(\d+) verworfen_tinte_neu=(\d+) verworfen_farbe=(\d+)"
                   r" verworfen_ziffern=(\d+) verworfen_ausrichtung=(\d+) verworfen_groesse=(\d+)"
                   r" verworfen_tinte_ausserhalb=(\d+)"
                   r" lesung_vision=(\d+) lesung_tesseract=(\d+) lesung_original=(\d+)"
                   r" metadaten=(\d+) pdfa=(\d+) schon_ocr_gebaut=(\d+) schon_ocr_ersetzt=(\d+)"
                   r" schon_ocr_belassen=(\d+) osd_widerspruch=(\d+) ohne_zweiten_renderer=(\d+)"
                   r" mit_textschicht=(\d+) abdeckung_min=(\d+|-)"
                   r"((?: pdfa_verworfen_[a-z_]+=\d+)*)"
                   r"((?: behalten_[a-z_]+=\d+)*)((?: nicht_gebaut_[a-z_]+=\d+)*)$")


@mit_werkzeugen
@pytest.mark.parametrize("befehl", ["verbessern", "messen-verbessern"])
def test_zeile_verbessern(vort, capsys, befehl):
    alt = schiefer_scan(vort)
    digital_pdf(vort.wurzel / DIGITAL)
    benenne(vort)
    aufbereitet(vort, {SCAN: [0, 270]})
    argumente = ["--sicherung", str(vort.sichere())] if befehl == "verbessern" else []
    assert vort.main(befehl, str(vort.wurzel), "--ordner", BANK, *argumente) == 0
    ausgabe = capsys.readouterr().out
    _nur_zahlen(ausgabe)
    treffer = ZEILE.match(ausgabe.strip().splitlines()[-1])
    assert treffer, ausgabe
    zahlen = [int(g) for g in treffer.groups()[:11]]
    assert zahlen[:2] == [2, 1] and zahlen[8] == 1
    assert sum(zahlen[2:8:2]) == sum(zahlen[3:8:2]) == 2                 # vorher und nachher je zwei Dokumente
    assert zahlen[7] < zahlen[6]                                         # der Scan ohne Textschicht ist jetzt besser
    assert zahlen[9] == len(alt) + (vort.wurzel / DIGITAL).stat().st_size
    assert treffer.group(12) == treffer.group(13) == treffer.group(14) == "0"      # nichts Pixelveraenderndes
    assert treffer.groups()[-2] == " behalten_digital=1"                # danach die Gruppe nicht_gebaut_* (Plan B)
    assert treffer.groups()[-1] == " nicht_gebaut_digital=1"


# --- 03-05q Task 1: Begradigen mit geometrischer Pruefung (V4) ------------------------------------------------------

from tests.test_ablage_bildpruefung import GEGENBEISPIELE  # noqa: E402
from tests.test_ablage_bildpruefung import seite as blatt  # noqa: E402


def _befehle(monkeypatch) -> list[list[str]]:
    """Spion auf die Werkzeugaufrufe des Moduls (die Werkzeuge laufen wirklich)."""
    befehle: list[list[str]] = []
    echt = av._lauf

    def lauf(befehl, ordner, zeit):
        befehle.append(list(befehl))
        return echt(befehl, ordner, zeit)
    monkeypatch.setattr(av, "_lauf", lauf)
    return befehle


def _ocrmypdf(befehle: list[list[str]]) -> list[list[str]]:
    return [b for b in befehle if b and b[0] == "ocrmypdf"]


@mit_werkzeugen
def test_tracer_begradigen_ersetzt(vort, monkeypatch, capsys):
    """Ein 1,2 Grad schiefer Scan wird mit `--deskew` begradigt, besteht die Pruefung nach V4 und ersetzt das
    Original; das Original liegt geprueft unter `originale/`."""
    alt = scan_pdf(vort.wurzel / SCAN, [blatt(200, winkel=1.2)], vort.tmp)
    befehle = _befehle(monkeypatch)
    benenne(vort)
    zahlen, angewendet = av.verbessern(vort.wurzel, BANK, vort.basis, vort.umzug, vort.sichere())
    assert zahlen["ersetzen"] == 1 and angewendet["angewendet"] == 1 and zahlen["begradigt"] == 1
    (ocr,) = [b for b in _ocrmypdf(befehle) if "--deskew" in b]
    assert "--force-ocr" in ocr and "--redo-ocr" not in ocr          # V2: --redo-ocr verträgt --deskew nicht
    neu = (vort.wurzel / SCAN).read_bytes()
    assert neu != alt
    p = _protokoll(vort)
    assert abs(p["schraeglage"][0] - 1.2) <= 0.1 and p["begradigen"] == {"versucht": True, "grund": None}
    (g,) = p["geometrisch"]
    assert g["tinte_fehlt_max"] == 0 and g["tinte_neu_max"] == 0, g
    assert g["farbe_max"] <= 4 and g["ziffern_gleich"] is True, g
    assert p["groesse_alt"] == len(alt) and p["groesse_neu"] == len(neu)
    assert (vort.bereich / p["original"]).read_bytes() == alt
    with Image.open(av.rendere(vort.wurzel / SCAN, vort.tmp / "nachher", 150, grau=True)[0]) as bild:
        from ablage_bildpruefung import schraeglage
        assert abs(schraeglage(bild)) < 0.5
    ausgabe = capsys.readouterr().out
    _nur_zahlen(ausgabe)


def _gegenbauer(aenderung: dict, aufrufe: list):
    """Attrappe des Baus: begradigt «gerade» mit der Aenderung aus V4; ohne Begradigen nur eine Kopie."""
    def bauer(alt: Path, bau: Path, titel, begradigen: bool = False):
        aufrufe.append(begradigen)
        ziel = bau / ("gerade.pdf" if begradigen else "kopie.pdf")
        if begradigen:
            scan_pdf(ziel, [blatt(200, **aenderung)], bau)
        else:
            shutil.copyfile(alt, ziel)
        return ziel
    return bauer


@mit_werkzeugen
@pytest.mark.parametrize("fall", ["ziffer", "stempel", "punkt"])
def test_gegenbeispiele_v4(vort, fall):
    """Geaenderte Ziffer, fehlender Stempel, fehlender Punkt: die begradigte Fassung wird verworfen, das Original
    bleibt (danach gibt es nichts mehr zu gewinnen: ohne_nutzen)."""
    aenderung, grund, rot = GEGENBEISPIELE[fall]
    alt = scan_pdf(vort.wurzel / SCAN, [blatt(200, winkel=1.2)], vort.tmp)
    aufrufe: list = []
    zahlen, angewendet = _lauf(vort, _gegenbauer(aenderung, aufrufe))
    assert aufrufe == [True, False]                    # erst begradigt versucht, dann die vorsichtige Fassung
    assert zahlen[f"verworfen_{grund}"] == 1 and zahlen["begradigt"] == 0
    assert zahlen["ersetzen"] == 0 and angewendet["gruppen"] == 0
    assert (vort.wurzel / SCAN).read_bytes() == alt


@mit_werkzeugen
def test_gegenbeispiel_harmlos_ersetzt(vort):
    aufrufe: list = []
    scan_pdf(vort.wurzel / SCAN, [blatt(200, winkel=1.2)], vort.tmp)
    zahlen, angewendet = _lauf(vort, _gegenbauer({}, aufrufe))
    assert aufrufe == [True] and zahlen["begradigt"] == 1 and zahlen["ersetzen"] == 1
    assert not any(k.startswith("verworfen_") and v for k, v in zahlen.items())


@mit_werkzeugen
def test_unter_halbem_grad_nicht(vort, monkeypatch):
    """0,3 Grad liegt unter der Schwelle: kein `--deskew`, kein `--force-ocr`; die Textschicht kommt trotzdem."""
    scan_pdf(vort.wurzel / SCAN, [blatt(200, winkel=0.3)], vort.tmp)
    # Ohne veraPDF: sonst kaeme ein zweiter ocrmypdf-Aufruf fuer PDF/A dazu (Test gilt der Textschicht).
    monkeypatch.setattr(av, "VERAPDF", "verapdf-fehlt-test")
    befehle = _befehle(monkeypatch)
    zahlen, _ = _lauf(vort)
    assert zahlen["ersetzen"] == 1 and zahlen["begradigt"] == 0
    (ocr,) = _ocrmypdf(befehle)
    assert "--deskew" not in ocr and "--force-ocr" not in ocr and "--redo-ocr" in ocr
    p = _protokoll(vort)
    assert p["begradigen"] == {"versucht": False, "grund": "unter_schwelle"} and p["schraeglage"][0] < 0.5


def _misch_pdf(pfad: Path, tmp: Path) -> bytes:
    """Seite 1 ein schiefer Scan, Seite 2 Vektortext (sichtbar)."""
    pfad.parent.mkdir(parents=True, exist_ok=True)
    datei = tmp / "misch.png"
    blatt(150, winkel=1.2).save(datei)
    c = canvas.Canvas(str(pfad), pagesize=A4)
    c.drawImage(str(datei), 0, 0, *A4)
    c.showPage()
    for i, zeile in enumerate(WOERTER):
        c.drawString(72, 760 - i * 20, zeile)
    c.showPage()
    c.save()
    return pfad.read_bytes()


@mit_werkzeugen
def test_mischdokument_kein_force_ocr(vort, monkeypatch):
    alt = _misch_pdf(vort.wurzel / SCAN, vort.tmp)
    befehle = _befehle(monkeypatch)
    zahlen, _ = _lauf(vort)
    assert zahlen["gemischt"] == 1 and zahlen["begradigt"] == 0
    assert not any("--force-ocr" in b or "--deskew" in b for b in _ocrmypdf(befehle))
    assert (vort.wurzel / SCAN).read_bytes() == alt                  # Vektorseite unveraendert


@mit_werkzeugen
def test_digital_nie_force_ocr(vort, monkeypatch):
    alt = digital_pdf(vort.wurzel / DIGITAL)
    befehle = _befehle(monkeypatch)
    zahlen, _ = _lauf(vort)
    assert zahlen["digital"] == 1 and not _ocrmypdf(befehle)
    assert (vort.wurzel / DIGITAL).read_bytes() == alt


def test_schraeglage_je_seite_gemessen(tmp_path):
    """`schraeglagen` misst je Seite auf dem 150-dpi-Rendering (Winkelsuche aus V4)."""
    if not shutil.which("gs"):
        pytest.skip("gs fehlt")
    pdf = tmp_path / "s.pdf"
    scan_pdf(pdf, [blatt(150, winkel=w) for w in (0.3, 0.7, 1.2)], tmp_path)
    werte = av.schraeglagen(pdf, tmp_path / "bau")
    assert [abs(w - s) <= 0.1 for w, s in zip(werte, (0.3, 0.7, 1.2), strict=True)] == [True] * 3


# --- 03-05q Task 2: Fotos auf das Blatt zuschneiden und entzerren --------------------------------------------------

FOTO_ECKEN = [(170, 140), (1080, 190), (1120, 1560), (120, 1610)]     # oben links, oben rechts, unten rechts, -links


def _koeff(von: list[tuple[float, float]], nach: list[tuple[float, float]]) -> list[float]:
    """Perspektive: 8 Koeffizienten, die Punkte `nach` auf `von` abbilden (fuer Image.transform)."""
    zeilen = []
    for (x, y), (u, v) in zip(von, nach, strict=True):
        zeilen.append([u, v, 1, 0, 0, 0, -x * u, -x * v, x])
        zeilen.append([0, 0, 0, u, v, 1, -y * u, -y * v, y])
    n = 8
    for i in range(n):
        p = max(range(i, n), key=lambda k: abs(zeilen[k][i]))
        zeilen[i], zeilen[p] = zeilen[p], zeilen[i]
        for k in range(n):
            if k != i:
                f = zeilen[k][i] / zeilen[i][i]
                zeilen[k] = [a - f * b for a, b in zip(zeilen[k], zeilen[i], strict=True)]
    return [zeilen[i][n] / zeilen[i][i] for i in range(n)]


def foto_seite(notiz: bool = False) -> Image.Image:
    """Erfundenes Handyfoto (150 dpi, A4-Seite): Blatt perspektivisch auf dunklem Tisch."""
    blatt_bild = blatt(100, notiz=notiz)
    w, h = blatt_bild.size
    tisch = Image.new("RGB", (1240, 1754), (55, 50, 45))
    koeff = _koeff([(0, 0), (w, 0), (w, h), (0, h)], FOTO_ECKEN)
    gewarpt = blatt_bild.transform(tisch.size, Image.PERSPECTIVE, koeff, resample=Image.BICUBIC,
                                   fillcolor=(55, 50, 45))
    maske = Image.new("L", tisch.size, 0)
    ImageDraw.Draw(maske).polygon(FOTO_ECKEN, fill=255)
    tisch.paste(gewarpt, (0, 0), maske)
    return tisch


def vision_blatt(o: VOrt, rel: str, ecken: list[tuple[float, float]] | None, konfidenz: float = 0.95,
                 groesse: tuple[int, int] = (1240, 1754)) -> None:
    """Wie nach `aufbereiten` mit dem Vision-Programm: `<sha>-1.vision.json` mit dem Schluessel `blatt`
    (normiert, Ursprung unten links)."""
    sha = o.sicht().an(rel)["sha256"]
    ordner = o.bereich / "seiten"
    ordner.mkdir(parents=True, exist_ok=True)
    daten = {"seite": 1, "breite": 1445, "hoehe": 2044, "zeilen": []}
    if ecken is not None:
        daten["blatt"] = {"konfidenz": konfidenz,
                          "ecken": [[x / groesse[0], 1 - y / groesse[1]] for x, y in ecken]}
    (ordner / f"{sha}-1.vision.json").write_text(json.dumps(daten), encoding="utf-8")


def _seitenmass(pfad: Path) -> tuple[float, float]:
    box = PdfReader(str(pfad)).pages[0].mediabox
    return float(box.width), float(box.height)


@mit_werkzeugen
def test_foto_zugeschnitten(vort):
    alt = scan_pdf(vort.wurzel / SCAN, [foto_seite()], vort.tmp)
    benenne(vort)
    vision_blatt(vort, SCAN, FOTO_ECKEN)
    zahlen, angewendet = av.verbessern(vort.wurzel, BANK, vort.basis, vort.umzug, vort.sichere())
    assert zahlen["zugeschnitten"] == 1 and zahlen["ersetzen"] == 1 and angewendet["angewendet"] == 1, zahlen
    breite, hoehe = _seitenmass(vort.wurzel / SCAN)
    # Seitenverhaeltnis aus dem Mittel gegenueberliegender Kanten: bei starker Perspektive bis ~7 % daneben
    assert abs(hoehe / breite - 2339 / 1654) < 0.1
    p = _protokoll(vort)
    (z,) = p["zuschnitt"]
    assert z["seite"] == 1 and z["tinte_ausserhalb"] < 6 and z["ziffern_verloren"] == 0, z
    assert (vort.bereich / p["original"]).read_bytes() == alt
    with Image.open(av.rendere(vort.wurzel / SCAN, vort.tmp / "nachher", 40, grau=True)[0]) as bild:
        ecke = bild.crop((0, 0, 8, 8))                                 # kein Tisch mehr in der Ecke
        assert min(ecke.getextrema()) > 150


@mit_werkzeugen
@pytest.mark.parametrize("fall", ["konfidenz", "ausserhalb"])
def test_zuschnitt_unsicher(vort, fall):
    scan_pdf(vort.wurzel / SCAN, [foto_seite()], vort.tmp)
    benenne(vort)
    if fall == "konfidenz":
        vision_blatt(vort, SCAN, FOTO_ECKEN, konfidenz=0.8)
    else:
        vision_blatt(vort, SCAN, [(-60, 140), *FOTO_ECKEN[1:]])
    zahlen, _ = av.verbessern(vort.wurzel, BANK, vort.basis, vort.umzug, vort.sichere())
    assert zahlen["zuschnitt_unsicher"] == 1 and zahlen["zugeschnitten"] == 0
    assert _seitenmass(vort.wurzel / SCAN) == pytest.approx(A4, abs=1)


@mit_werkzeugen
def test_tinte_ausserhalb(vort):
    """Vision erkennt das Blatt zu knapp: die Notiz unten am Blatt laege ausserhalb und ginge verloren."""
    alt = scan_pdf(vort.wurzel / SCAN, [foto_seite(notiz=True)], vort.tmp)
    benenne(vort)
    (tl, tr, br, bl) = FOTO_ECKEN
    knapp = [tl, tr, (tr[0] + (br[0] - tr[0]) * 0.8, tr[1] + (br[1] - tr[1]) * 0.8),
             (tl[0] + (bl[0] - tl[0]) * 0.8, tl[1] + (bl[1] - tl[1]) * 0.8)]
    vision_blatt(vort, SCAN, knapp)
    zahlen, _ = av.verbessern(vort.wurzel, BANK, vort.basis, vort.umzug, vort.sichere())
    assert zahlen["verworfen_tinte_ausserhalb"] == 1 and zahlen["zugeschnitten"] == 0
    assert _seitenmass(vort.wurzel / SCAN) == pytest.approx(A4, abs=1)        # nicht zugeschnitten
    archiv = vort.wurzel / "99_Archiv" / "verbessert" / SCAN
    assert (archiv if archiv.exists() else vort.wurzel / SCAN).read_bytes() == alt


@mit_werkzeugen
def test_ohne_vision_kein_zuschnitt(vort):
    scan_pdf(vort.wurzel / SCAN, [foto_seite()], vort.tmp)
    benenne(vort)
    zahlen, _ = av.verbessern(vort.wurzel, BANK, vort.basis, vort.umzug, vort.sichere())
    assert zahlen["vision_nicht_verfuegbar"] == 1 and zahlen["zugeschnitten"] == 0
    assert "bau_fehler" not in zahlen


def test_perspektive_koeffizienten():
    """Die Entzerrung im Modul bildet die vier Ecken auf das Rechteck ab."""
    w, h = 827, 1169
    k = av.perspektive([(0, 0), (w, 0), (w, h), (0, h)], FOTO_ECKEN)
    for (u, v), (x, y) in zip([(0, 0), (w, 0), (w, h), (0, h)], FOTO_ECKEN, strict=True):
        n = k[6] * u + k[7] * v + 1
        assert abs((k[0] * u + k[1] * v + k[2]) / n - x) < 1e-6 and abs((k[3] * u + k[4] * v + k[5]) / n - y) < 1e-6


# --- 03-05q Task 3: Dateigroesse, «Neu bewertet» -------------------------------------------------------------------

def jpeg_pdf(pfad: Path, bilder: list[Image.Image], tmp: Path, qualitaet: int = 98) -> bytes:
    """Bild-PDF mit eingebettetem JPEG, nur `/DCTDecode` wie aus einer Scan-App (img2pdf uebernimmt die JPEG-Daten
    unveraendert; reportlab legte ASCII85 darueber, und ocrmypdf liesse das Bild dann aus)."""
    import subprocess
    if not shutil.which("img2pdf"):
        pytest.skip("img2pdf fehlt")
    pfad.parent.mkdir(parents=True, exist_ok=True)
    dateien = []
    for i, bild in enumerate(bilder):
        datei = tmp / f"foto-{i}-{id(bild)}.jpg"
        bild.save(datei, "JPEG", quality=qualitaet, dpi=(300, 300))
        dateien.append(str(datei))
    subprocess.run(["img2pdf", *dateien, "--pagesize", "A4", "-o", str(pfad)], check=True, capture_output=True)
    return pfad.read_bytes()


def grosses_foto() -> Image.Image:
    """300 dpi, Papierrauschen: als JPEG q98 deutlich ueber 1 MB."""
    return blatt(300, rauschen=18)


def _filter(pfad: Path) -> list[str]:
    ergebnis = []
    for s in PdfReader(str(pfad)).pages:
        xo = s["/Resources"].get_object().get("/XObject") or {}
        for k in xo:
            f = xo[k].get_object().get("/Filter")
            ergebnis.append(str(f[-1] if isinstance(f, list) else f))
    return ergebnis


@mit_werkzeugen
def test_verlustfrei_pixelgleich(vort):
    """-O1 mit jbig2 generisch und qpdf: Pixel unveraendert (Pruefung bei 150 dpi mit zwei Renderern)."""
    if not shutil.which("img2pdf"):
        pytest.skip("img2pdf fehlt")
    import subprocess
    png = vort.tmp / "eins.png"
    seitenbild(WOERTER).point(lambda v: 255 if v > 128 else 0).convert("1").save(png)
    (vort.wurzel / SCAN).parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["img2pdf", str(png), "-o", str(vort.wurzel / SCAN)], check=True, capture_output=True)
    zahlen, _ = _lauf(vort)
    assert zahlen["ersetzen"] == 1 and zahlen["verkleinert"] == 0
    p = _protokoll(vort)
    assert all(s["max_abweichung"] <= av.PIXEL_TOLERANZ and s["gleichwertig"] for s in p["seiten"])
    if shutil.which("jbig2"):
        assert "/JBIG2Decode" in _filter(vort.wurzel / SCAN)


@mit_werkzeugen
def test_foto_verkleinert_nur_lesbar(vort):
    alt = jpeg_pdf(vort.wurzel / SCAN, [grosses_foto()], vort.tmp)
    assert len(alt) > 1_000_000
    zahlen, angewendet = _lauf(vort)
    assert zahlen["verkleinert"] == 1 and zahlen["ersetzen"] == 1, zahlen
    neu = vort.wurzel / SCAN
    assert neu.stat().st_size < len(alt) and "/DCTDecode" in _filter(neu)
    p = _protokoll(vort)
    (v,) = p["verkleinern"]
    assert v["ziffern_gleich"] is True and not v["rot"], v


@mit_werkzeugen
def test_foto_verkleinert_unleserlich_verworfen(vort, monkeypatch):
    """Macht die Verkleinerung Ziffern unleserlich, bleibt die verlustfreie Fassung (Grund verkleinern_verworfen)."""
    alt = jpeg_pdf(vort.wurzel / SCAN, [grosses_foto()], vort.tmp)

    def matsch(pdf: Path, bau: Path) -> Path:
        ziel = bau / "matsch.pdf"
        jpeg_pdf(ziel, [grosses_foto().resize((310, 438)).resize((2480, 3508))], bau, qualitaet=10)
        return ziel
    monkeypatch.setattr(av, "verkleinere", matsch)
    zahlen, _ = _lauf(vort)
    assert zahlen["verkleinert"] == 0 and zahlen["verkleinern_verworfen"] == 1
    assert sum(v for k, v in zahlen.items() if k.startswith("verworfen_")) >= 1
    if zahlen["ersetzen"]:
        assert "/DCTDecode" in _filter(vort.wurzel / SCAN)
    else:
        assert (vort.wurzel / SCAN).read_bytes() == alt


def test_kein_verkleinern_bei_png(tmp_path):
    """-O2 nur, wenn alle Bilder JPEG sind: sonst quantisierte ocrmypdf PNG-Seiten (pngquant, Farbreduktion)."""
    seiten = [{"bilder": 1, "jpeg_bilder": 1, "jpeg_bytes": 2_000_000}, {"bilder": 1, "jpeg_bilder": 0,
                                                                          "jpeg_bytes": 0}]
    assert av.soll_verkleinern({"seiten": seiten}) is False
    assert av.soll_verkleinern({"seiten": seiten[:1]}) is True
    assert av.soll_verkleinern({"seiten": [{"bilder": 1, "jpeg_bilder": 1, "jpeg_bytes": 900_000}]}) is False


@mit_werkzeugen
def test_begradigt_zu_gross(vort):
    """Waechst die begradigte Fassung ueber GROESSE_MAX_FAKTOR, bleibt die vorsichtige Fassung (Grund groesse)."""
    scan_pdf(vort.wurzel / SCAN, [blatt(200, winkel=1.2)], vort.tmp)
    aufrufe: list = []

    def bauer(alt: Path, bau: Path, titel, begradigen: bool = False):
        aufrufe.append(begradigen)
        ziel = bau / "b.pdf"
        if begradigen:
            from pypdf import PdfWriter
            scan_pdf(ziel, [blatt(200)], bau)
            w = PdfWriter(clone_from=PdfReader(str(ziel)))
            w.add_metadata({"/Zusatz": "x" * (alt.stat().st_size * 2)})
            with open(ziel, "wb") as f:
                w.write(f)
        else:
            shutil.copyfile(alt, ziel)
        return ziel
    zahlen, _ = _lauf(vort, bauer)
    assert av.GROESSE_MAX_FAKTOR == 1.5
    assert aufrufe == [True, False] and zahlen["verworfen_groesse"] == 1 and zahlen["begradigt"] == 0


def test_nie_schalter_im_befehl():
    """Quelltext: kein --clean-final, kein -O3, kein verlustbehaftetes JBIG2, kein MRC, kein Downsampling, keine
    Farbreduktion in einem Befehl (03-SOLL 6, «bewusst nicht»); der Docstring begruendet jeden Punkt."""
    quelltext = Path(av.__file__).read_text(encoding="utf-8")
    code = "\n".join(z for z in quelltext.splitlines() if not z.lstrip().startswith("#"))
    befehle = code[code.index('"""', code.index('"""') + 3) + 3:]               # ohne Modul-Docstring
    for verboten in ('"--clean-final"', '"--clean"', '"-O3"', '"-O", "3"', '"--jbig2-lossy"', '"--png-quality"',
                     '"--color-conversion-strategy"', "PDFSETTINGS", "Downsample", "recode_pdf",
                     '"--remove-background"'):
        assert verboten not in befehle, verboten
    kopf = av.__doc__
    assert "Neu bewertet" in kopf
    for punkt in ("--force-ocr", "--deskew", "--clean-final", "-O3", "JBIG2", "MRC", "Downsampling",
                  "Farbreduktion", "Leerseiten", "PDF/A"):
        assert punkt in kopf.split("Neu bewertet", 1)[1], punkt


# --- 03-05q Task 4: Zeile `Verbessern:` erweitert ------------------------------------------------------------------

@mit_werkzeugen
def test_zeile_verbessern_erweitert(vort, capsys):
    """Ein begradigter und ein verworfener Scan (Attrappe mit geaenderter Ziffer): die Zeile zaehlt beides."""
    scan_pdf(vort.wurzel / SCAN, [blatt(200, winkel=1.2)], vort.tmp)
    zweit = f"{BANK}/scan_0002.pdf"
    scan_pdf(vort.wurzel / zweit, [blatt(200, winkel=1.2, betrag="999.10")], vort.tmp)
    benenne(vort)

    def bauer(alt: Path, bau: Path, titel, begradigen: bool = False):
        ziel = bau / "b.pdf"
        if begradigen:
            betrag = "123.45" if "999" not in _text_bild(alt) else "999.18"
            scan_pdf(ziel, [blatt(200, betrag=betrag)], bau)
        else:
            shutil.copyfile(alt, ziel)
        return ziel
    zahlen, angewendet = av.verbessern(vort.wurzel, BANK, vort.basis, vort.umzug, vort.sichere(), bauer=bauer)
    zeile = av.messzeile(zahlen)
    _nur_zahlen(zeile)
    treffer = ZEILE.match(zeile)
    assert treffer, zeile
    g = treffer.groups()
    assert g[0] == "2" and g[1] == "1" and g[11] == "1"              # dokumente, ersetzt, begradigt
    assert g[19 + 3] == "1"                                           # verworfen_ziffern
    assert g[18] == "200"                                             # dpi_min


def _text_bild(pdf: Path) -> str:
    """Zahlen auf dem Seitenbild (tesseract), um in der Attrappe die beiden Dokumente zu unterscheiden."""
    import ablage_bildpruefung as bp
    (bild,) = av.rendere(pdf, pdf.parent / "erkennen", 150)
    with Image.open(bild) as b:
        return " ".join((bp.lies_zahlen(b.convert("RGB")) or {}).keys())


# --- 03-05q Task 5: Seiten eines Dokuments einheitlich (V7) --------------------------------------------------------

def _rahmen(bild: Image.Image) -> Image.Image:
    ImageDraw.Draw(bild).rectangle((20, 20, bild.width - 21, bild.height - 21), outline=(200, 20, 20), width=10)
    return bild


def v7_pdf(pfad: Path, tmp: Path, quer_inhalt: bool = False) -> bytes:
    """Wie im Versuch V7: A4 300 dpi, Letter 200 dpi mit rotem Rahmen, Legal 300 dpi mit Scannerrand (60 px oben und
    links), A4 quer 300 dpi (Inhalt hochkant, 90 Grad gedreht eingelegt; mit `quer_inhalt` echter Querinhalt)."""
    pfad.parent.mkdir(parents=True, exist_ok=True)
    a4 = blatt(300, stempel=False)
    letter = _rahmen(blatt(200, stempel=False).resize((1700, 2200)))
    legal = Image.new("RGB", (2550, 4200), "white")
    legal.paste(blatt(300, stempel=False), (60, 60))
    ImageDraw.Draw(legal).rectangle((0, 0, 2549, 59), fill="black")
    ImageDraw.Draw(legal).rectangle((0, 0, 59, 4199), fill="black")
    quer = blatt(300, stempel=False).resize((3508, 2480)) if quer_inhalt else blatt(300, stempel=False).rotate(
        90, expand=True)
    c = canvas.Canvas(str(pfad))
    for i, (bild, groesse) in enumerate([(a4, A4), (letter, (612, 792)), (legal, (612, 1008)), (quer, (842, 595))]):
        datei = tmp / f"v7-{i}.png"
        bild.save(datei)
        c.setPageSize(groesse)
        c.drawImage(str(datei), 0, 0, *groesse)
        c.showPage()
    c.save()
    return pfad.read_bytes()


def _bilder_sha(pfad: Path) -> list[str]:
    """SHA-256 der Rohdaten aller Bilder, auch in Form-XObjects (sortiert)."""
    ergebnis = []

    def durch(res, tiefe=0):
        xo = (res or {}).get("/XObject") or {}
        for k in xo:
            o = xo[k].get_object()
            if o.get("/Subtype") == "/Image":
                ergebnis.append(_sha(o._data))
            elif o.get("/Subtype") == "/Form" and tiefe < 3:
                durch(o.get("/Resources").get_object() if o.get("/Resources") else None, tiefe + 1)
    for s in PdfReader(str(pfad)).pages:
        durch(s["/Resources"].get_object())
    return sorted(ergebnis)


def _angezeigt(pfad: Path) -> list[tuple[int, int]]:
    ergebnis = []
    for s in PdfReader(str(pfad)).pages:
        b, h = round(float(s.mediabox.width)), round(float(s.mediabox.height))
        ergebnis.append((h, b) if int(s.get("/Rotate", 0)) % 180 else (b, h))
    return ergebnis


def _pikepdf_da() -> bool:
    """pikepdf in der Python-Umgebung von ocrmypdf (wie das Modul sie findet: erste Zeile des Programms)."""
    import subprocess
    programm = shutil.which("ocrmypdf")
    if not programm:
        return False
    zeile = Path(programm).read_bytes()[:200].split(b"\n", 1)[0]
    if not zeile.startswith(b"#!"):
        return False
    python = zeile[2:].decode().strip()
    return subprocess.run([python, "-c", "import pikepdf"], capture_output=True).returncode == 0


hat_pikepdf = pytest.mark.skipif(not _pikepdf_da(), reason="pikepdf (ocrmypdf-Umgebung) fehlt")


@hat_pikepdf
@mit_werkzeugen
def test_seiten_einheitlich_ohne_neurastern(tmp_path):
    pdf = tmp_path / "v7.pdf"
    v7_pdf(pdf, tmp_path)
    eingang = tmp_path / "gedreht.pdf"
    from pypdf import PdfWriter
    w = PdfWriter(clone_from=PdfReader(str(pdf)))
    from pypdf.generic import NameObject, NumberObject
    w.pages[3][NameObject("/Rotate")] = NumberObject(270)            # wie `drehe` aus der Vision-Lage
    with open(eingang, "wb") as f:
        w.write(f)
    a = av.analysiere(eingang)
    bau = tmp_path / "bau"
    bau.mkdir()
    neu, werte = av.vereinheitliche_seiten(eingang, bau, a)
    assert neu is not None, werte
    assert _angezeigt(neu) == [(595, 842), (595, 842), (612, 1008), (595, 842)]
    assert _bilder_sha(neu) == _bilder_sha(eingang)                    # kein Neurastern
    plan = {w["seite"]: w for w in werte}
    assert plan[2]["skala"] == pytest.approx(0.972, abs=0.002) and plan[3].get("skala") is None
    s3 = PdfReader(str(neu)).pages[2]
    rand = [round(float(v), 1) for v in s3.cropbox]
    assert rand == [14.4, 0.0, 612.0, 993.6]                           # 60 px oben und links bei 300 dpi
    assert all(w["grund"] is None for w in werte), werte
    with Image.open(av.rendere(neu, tmp_path / "r", 50, bis=2)[1]) as bild:   # roter Rahmen bleibt farbig
        rot = sum(1 for r, g, b in bild.convert("RGB").get_flattened_data() if r > 150 and g < 100 and b < 100)
        assert rot > 200


@hat_pikepdf
@mit_werkzeugen
def test_legal_bleibt(tmp_path):
    pdf = tmp_path / "v7.pdf"
    v7_pdf(pdf, tmp_path)
    neu, werte = av.vereinheitliche_seiten(pdf, tmp_path, av.analysiere(pdf))
    assert _angezeigt(neu)[2] == (612, 1008)
    assert {w["seite"]: w for w in werte}[3]["skala_ausserhalb"] == pytest.approx(0.835, abs=0.002)


@hat_pikepdf
@mit_werkzeugen
def test_querinhalt_bleibt_quer(tmp_path):
    pdf = tmp_path / "v7.pdf"
    v7_pdf(pdf, tmp_path, quer_inhalt=True)
    neu, _ = av.vereinheitliche_seiten(pdf, tmp_path, av.analysiere(pdf))
    assert _angezeigt(neu)[3] == (842, 595)


@hat_pikepdf
@mit_werkzeugen
def test_randband_mit_inhalt_bleibt(tmp_path):
    """Steht im schwarzen Rand helle Schrift, bleibt der Rand sichtbar (keine CropBox)."""
    bild = blatt(150, stempel=False)
    z = ImageDraw.Draw(bild)
    z.rectangle((0, 0, bild.width, 29), fill="black")
    z.text((200, 4), "Eingang 12.03.2025", fill="white", font=ImageFont.load_default(size=22))
    pdf = tmp_path / "rand.pdf"
    scan_pdf(pdf, [bild, blatt(150, stempel=False)], tmp_path)
    neu, werte = av.vereinheitliche_seiten(pdf, tmp_path, av.analysiere(pdf))
    assert neu is None or [round(float(v)) for v in PdfReader(str(neu)).pages[0].cropbox] == [0, 0, 595, 842]


@hat_pikepdf
@mit_werkzeugen
def test_zeile_gemischte_groessen_und_ausrichtung(vort, capsys):
    v7_pdf(vort.wurzel / SCAN, vort.tmp)
    benenne(vort)
    aufbereitet(vort, {SCAN: [0, 0, 0, 90]})
    assert vort.main("verbessern", str(vort.wurzel), "--ordner", BANK, "--sicherung", str(vort.sichere())) == 0
    ausgabe = capsys.readouterr().out
    zeile = ausgabe.strip().splitlines()[-1]
    _nur_zahlen(zeile)
    treffer = ZEILE.match(zeile)
    assert treffer, zeile
    g = treffer.groups()
    assert g[1] == "1" and (g[14], g[15]) == ("1", "1") and g[18] == "200", ausgabe   # mit Legal bleibt gemischt
    assert (g[16], g[17]) == ("1", "0"), ausgabe                       # die Querseite steht danach hochkant
    assert _angezeigt(vort.wurzel / SCAN) == [(595, 842), (595, 842), (612, 1008), (595, 842)]


# --- 03-05r: schon_ocr bauen (Zusatz der Hauptsitzung), PDF/A-2b, Metadaten ---------------------------------------

def form_ocr_voll(pfad: Path, tmp: Path, text: str, zeilen: list[str] | None = None) -> bytes:
    """Wie `form_ocr_pdf`, die alte unsichtbare Schicht aber mit dem ganzen Text (mehrere Zeilen)."""
    pfad.parent.mkdir(parents=True, exist_ok=True)
    datei = tmp / f"form-voll-{id(text)}.png"
    seitenbild(zeilen or WOERTER).save(datei)
    c = canvas.Canvas(str(pfad), pagesize=A4)
    c.beginForm("seite")
    c.drawImage(str(datei), 0, 0, *A4)
    t = c.beginText(72, 760)
    t.setTextRenderMode(3)
    for n in range(0, len(text), 80):
        t.textLine(text[n:n + 80])
    c.drawText(t)
    c.endForm()
    c.doForm("seite")
    c.showPage()
    c.save()
    return pfad.read_bytes()


@mit_werkzeugen
def test_schon_ocr_schlechte_schicht_ersetzt(vort):
    """Die alte, schlechte unsichtbare Schicht (Form-XObject) wird durch die beste Lesung ersetzt."""
    alt = form_ocr_voll(vort.wurzel / SCAN, vort.tmp, WIRR)
    zahlen, angewendet = _lauf(vort)
    assert angewendet["angewendet"] == 1, zahlen
    neu = vort.wurzel / SCAN
    assert neu.read_bytes() != alt
    text = _text(neu)
    assert "4711" in text and "zrv" not in text                         # alte Schicht weg, neue Lesung da
    assert (vort.wurzel / "99_Archiv" / "verbessert" / SCAN).read_bytes() == alt
    zeile = av.messzeile(zahlen)
    assert "schon_ocr_gebaut=1 schon_ocr_ersetzt=1 schon_ocr_belassen=0" in zeile, zeile


@mit_werkzeugen
def test_schon_ocr_gute_schicht_bleibt(vort):
    """Gegenbeispiel: eine gute alte Schicht wird nie durch eine schlechtere ersetzt (Text je Seite, 05k/05l)."""
    alt = form_ocr_voll(vort.wurzel / SCAN, vort.tmp, SAUBER)
    bilder = [seitenbild(WOERTER)]
    bauer = _kopie_bauer(lambda ziel, quelle, bau: scan_mit_text(ziel, bilder, bau, WIRR))
    zahlen, angewendet = _lauf(vort, bauer)
    assert angewendet["gruppen"] == 0
    assert (vort.wurzel / SCAN).read_bytes() == alt
    assert zahlen["text_seite_schlechter"] == 1, zahlen
    assert "schon_ocr_gebaut=1 schon_ocr_ersetzt=0 schon_ocr_belassen=1" in av.messzeile(zahlen)


@mit_werkzeugen
def test_schon_ocr_gemischt_unangetastet(vort):
    """Gegenbeispiel: eine Seite mit sichtbarem Text macht das Dokument `gemischt`; nichts wird gebaut, kein sichtbarer
    Text geht verloren."""
    from pypdf import PdfWriter
    teil = vort.tmp / "teil.pdf"
    form_ocr_voll(teil, vort.tmp, WIRR)
    sichtbar = vort.tmp / "sichtbar.pdf"
    c = canvas.Canvas(str(sichtbar), pagesize=A4)
    c.drawString(72, 700, "Sichtbarer Text Vertrag 815")
    c.showPage()
    c.save()
    w = PdfWriter()
    for quelle in (teil, sichtbar):
        w.append(str(quelle))
    (vort.wurzel / SCAN).parent.mkdir(parents=True, exist_ok=True)
    with open(vort.wurzel / SCAN, "wb") as f:
        w.write(f)
    alt = (vort.wurzel / SCAN).read_bytes()
    assert av.klasse(av.analysiere(vort.wurzel / SCAN)) == "gemischt"
    bauer, aufrufe = _spion()
    zahlen, angewendet = _lauf(vort, bauer)
    assert aufrufe == [] and angewendet["gruppen"] == 0 and zahlen["gemischt"] == 1
    assert (vort.wurzel / SCAN).read_bytes() == alt and "Vertrag 815" in _text(vort.wurzel / SCAN)


FELDER = {"absender": "Musterfirma AG", "was_ist_es": "Rechnung", "titel": "Lieferung", "datum": "2024-01-31",
          "zeitraum": "", "person": "Erika Beispiel", "gruppe": "korrespondenz"}
NAME = f"{BANK}/Musterfirma-Rechnung-20240131.pdf"


def mit_feldern(o: VOrt, rel: str, felder: dict | None = None) -> str:
    """Wie nach `felder`: ein Ereignis `felder` am Dokument der Datei REL; Rueckgabe: Dokument."""
    sicht = o.sicht()
    x = sicht.an(rel)
    dokument = sicht.dokument(x["exemplar"])
    with ae.Schreiber(o.bereich, o.bereich.name, "benennen") as s:
        s.schreibe("felder", {"dokument": dokument, "exemplar": x["exemplar"], "sha256": x["sha256"],
                              "felder": dict(felder or FELDER), "quelle": "regel", "vorschlag": None,
                              "gruppe": None, "name": ""})
    return dokument


def test_angaben_aus_feldern():
    """Recherche Abschnitt 5 und 10 Punkt 6; T-03-R3: nur Name, Absender, Art, Jahr, Steuerjahre, nie die Person."""
    a = av.angaben(FELDER, NAME, steuerjahre=[2024, 2023])
    assert a == {"titel": "Musterfirma-Rechnung-20240131", "autor": "Musterfirma AG", "thema": "Rechnung Lieferung",
                 "stichwoerter": "Musterfirma AG, Rechnung, 2024, Steuerjahr 2024, Steuerjahr 2023"}
    assert "Erika" not in json.dumps(a)
    assert av.angaben({}, f"{BANK}/scan_0001.pdf") == {}                  # ohne Schema-Namen kein Titel (E-g3)
    assert av.angaben({"absender": "Musterfirma AG", "datum": "20231105"}, "x/scan.pdf")["stichwoerter"] == \
        "Musterfirma AG, 2023"


ANGABEN = {"titel": "Musterfirma-Rechnung-20240131", "autor": "Musterfirma AG", "thema": "Rechnung",
           "stichwoerter": "Musterfirma AG, Rechnung, 2024"}


@hat_pikepdf
def test_metadaten_xmp_synchron(tmp_path):
    pdf = tmp_path / "d.pdf"
    digital_pdf(pdf)
    ziel = av.setze_metadaten(pdf, tmp_path / "m.pdf", ANGABEN)
    m = av.lies_metadaten(ziel)
    assert m["info"] == m["xmp"] == ANGABEN, m
    assert av.metadaten_aktuell(ziel, ANGABEN) and not av.metadaten_aktuell(pdf, ANGABEN)


def _seiteninhalt(pdf: Path) -> list[bytes]:
    return [s.get_contents().get_data() for s in PdfReader(str(pdf)).pages]


@hat_pikepdf
@mit_werkzeugen
def test_digital_nur_metadaten(vort):
    """Ein digitales PDF bekommt nur die Metadaten: Seiteninhalt und Text gleich, nie ocrmypdf."""
    alt = digital_pdf(vort.wurzel / NAME)
    benenne(vort)
    mit_feldern(vort, NAME)
    bauer, aufrufe = _spion()
    zahlen, angewendet = _lauf(vort, bauer)
    assert aufrufe == [] and angewendet["angewendet"] == 1, zahlen
    neu = vort.wurzel / NAME
    assert neu.read_bytes() != alt
    assert _seiteninhalt(neu) == _seiteninhalt(vort.wurzel / "99_Archiv" / "verbessert" / NAME)
    assert _text(neu) == _text(vort.wurzel / "99_Archiv" / "verbessert" / NAME)
    assert (vort.wurzel / "99_Archiv" / "verbessert" / NAME).read_bytes() == alt
    m = av.lies_metadaten(neu)
    assert m["info"]["autor"] == "Musterfirma AG" and m["info"]["titel"] == "Musterfirma-Rechnung-20240131"
    assert "Erika" not in json.dumps(m)
    assert _protokoll(vort)["nur_metadaten"] is True
    assert zahlen["nur_metadaten"] == 1


@mit_werkzeugen
def test_digital_ohne_felder_bytegleich(vort):
    """Gegenbeispiel aus dem Auftrag: ohne Felder bleibt ein digitales PDF byte-gleich (nichts zu setzen)."""
    alt = digital_pdf(vort.wurzel / NAME)
    zahlen, angewendet = _lauf(vort)
    assert angewendet["gruppen"] == 0 and (vort.wurzel / NAME).read_bytes() == alt and zahlen["digital"] == 1


@hat_pikepdf
@mit_werkzeugen
def test_metadaten_folgen_namen(vort):
    """Der Nutzer benennt um: beim naechsten Lauf werden die Metadaten nachgefuehrt, ohne neue Lesung."""
    digital_pdf(vort.wurzel / NAME)
    benenne(vort)
    mit_feldern(vort, NAME)
    _lauf(vort)
    zahlen, _ = _lauf(vort)
    assert zahlen["schon_verbessert"] == 1 and zahlen["dateien"] == 0          # nichts zu tun
    umbenannt = f"{BANK}/Musterfirma-Mahnung-20240131.pdf"
    os.rename(vort.wurzel / NAME, vort.wurzel / umbenannt)                     # wie im Finder
    bauer, aufrufe = _spion()
    zahlen, angewendet = _lauf(vort, bauer)
    assert aufrufe == [] and angewendet["angewendet"] == 1, zahlen
    assert av.lies_metadaten(vort.wurzel / umbenannt)["info"]["titel"] == "Musterfirma-Mahnung-20240131"
    assert zahlen["metadaten_nachgefuehrt"] == 1
    zahlen, _ = _lauf(vort)
    assert zahlen["schon_verbessert"] == 1 and zahlen["dateien"] == 0


@hat_pikepdf
@mit_werkzeugen
def test_zeile_metadaten(vort, capsys, monkeypatch):
    monkeypatch.setattr(av, "VERAPDF", "verapdf-fehlt-test")
    schiefer_scan(vort)
    digital_pdf(vort.wurzel / NAME)
    benenne(vort)
    mit_feldern(vort, SCAN)
    mit_feldern(vort, NAME)
    assert vort.main("verbessern", str(vort.wurzel), "--ordner", BANK, "--sicherung", str(vort.sichere())) == 0
    zeile = capsys.readouterr().out.strip().splitlines()[-1]
    _nur_zahlen(zeile)
    treffer = ZEILE.match(zeile)
    assert treffer, zeile
    assert " metadaten=2 pdfa=0 " in zeile and " pdfa_verworfen_ohne_verapdf=1" in zeile
    assert "Musterfirma" not in zeile


# PDF/A-2b (Recherche V8) -----------------------------------------------------------------------------------------

def _bild_pdfs(tmp: Path) -> dict[str, Path]:
    """Erfundene Bildseiten wie in V6 verlangt: RGB-JPEG, CMYK-JPEG, 1-Bit, JPEG mit ICC (img2pdf)."""
    import io

    from PIL import ImageCms

    import ablage_umwandeln as aw
    bild = seitenbild(WOERTER, farbe=True)
    daten: dict[str, bytes] = {}
    for name, (art, mehr, modus) in {
            "rgb": ("JPEG", {"quality": 85}, "RGB"), "cmyk": ("JPEG", {"quality": 85}, "CMYK"),
            "bit1": ("PNG", {}, "1"),
            "icc": ("JPEG", {"quality": 85, "icc_profile": ImageCms.ImageCmsProfile(
                ImageCms.createProfile("sRGB")).tobytes()}, "RGB")}.items():
        puffer = io.BytesIO()
        bild.convert(modus).save(puffer, art, dpi=(150, 150), **mehr)
        daten[name] = puffer.getvalue()
    aus = {}
    for name, roh in daten.items():
        quelle = tmp / f"{name}.{'png' if name == 'bit1' else 'jpg'}"
        quelle.write_bytes(roh)
        aus[name] = aw.bild_zu_pdf(quelle, tmp / f"{name}.pdf")
    return aus


def _img2pdf_da() -> bool:
    import ablage_umwandeln as aw
    return aw.img2pdf_python() is not None


mit_img2pdf = pytest.mark.skipif(not _img2pdf_da(), reason="img2pdf (ocrmypdf-Umgebung) fehlt")
MIT_VERAPDF = shutil.which("verapdf") is not None


@mit_img2pdf
@hat_pikepdf
@mit_werkzeugen
def test_pdfa_messung_bildtreue(tmp_path, monkeypatch):
    """V6-Messung: RGB-JPEG, CMYK-JPEG, 1-Bit und ICC werden PDF/A-2b mit byte-gleichen Bilddaten (die Fassung nach der
    Textschicht ist die Eingabe); veraPDF ersetzt eine Attrappe."""
    monkeypatch.setattr(av, "verapdf_pruefen", lambda pdf, bau: True)
    for name, pdf in _bild_pdfs(tmp_path).items():
        bau = tmp_path / f"bau-{name}"
        bau.mkdir()
        eingang = av.baue(pdf, bau, None)
        fassung, grund, werte = av.pdfa_fassung(eingang, bau / "pdfa", [150.0])
        assert grund is None, (name, grund, werte)
        assert werte["bilder_gleich"] is True, (name, werte)
        assert av.bilder_sha(fassung) == av.bilder_sha(eingang)
        xmp = PdfReader(str(fassung)).xmp_metadata
        roh = xmp.rdf_root.toxml() if xmp is not None else ""
        assert 'part="2"' in roh or "<pdfaid:part>2</pdfaid:part>" in roh, name


@mit_werkzeugen
def test_pdfa_nur_mit_verapdf(vort, monkeypatch, tmp_path):
    """Ohne veraPDF kein PDF/A (und kein Umwandlungsversuch); veraPDF ungueltig → normales PDF."""
    befehle = _befehle(monkeypatch)
    pdf = tmp_path / "scan.pdf"
    scan_pdf(pdf, [seitenbild(WOERTER)], tmp_path)
    monkeypatch.setattr(av, "VERAPDF", "verapdf-fehlt-test")
    assert av.verapdf_pruefen(pdf, tmp_path) is None
    fassung, grund, _ = av.pdfa_fassung(pdf, tmp_path / "a", [150.0])
    assert (fassung, grund) == (None, "pdfa_ohne_verapdf") and _ocrmypdf(befehle) == []
    monkeypatch.setattr(av, "verapdf_pruefen", lambda pdf, bau: False)
    fassung, grund, _ = av.pdfa_fassung(pdf, tmp_path / "b", [150.0])
    assert (fassung, grund) == (None, "pdfa_ungueltig")


@hat_pikepdf
@mit_werkzeugen
def test_pdfa_ersetzt_im_lauf(vort, monkeypatch):
    monkeypatch.setattr(av, "verapdf_pruefen", lambda pdf, bau: True)
    schiefer_scan(vort)
    zahlen, angewendet = _lauf(vort)
    assert angewendet["angewendet"] == 1
    xmp = PdfReader(str(vort.wurzel / SCAN)).xmp_metadata
    assert xmp is not None and "pdfaid" in xmp.rdf_root.toxml()
    assert _protokoll(vort)["pdfa"]["grund"] is None
    assert "pdfa=1" in av.messzeile(zahlen)


@mit_werkzeugen
def test_pdfa_bildtreue_rot(vort, monkeypatch, tmp_path):
    """Kodiert die Umwandlung ein Bild neu und ist die Pruefung nach V4 rot (Ziffer anders), bleibt es ein PDF."""
    monkeypatch.setattr(av, "verapdf_pruefen", lambda pdf, bau: True)
    pdf = tmp_path / "scan.pdf"
    scan_pdf(pdf, [blatt(200)], tmp_path)

    def falsch(eingang: Path, ziel: Path, bau: Path) -> None:
        scan_pdf(ziel, [blatt(200, betrag="999.10")], bau)
    monkeypatch.setattr(av, "_pdfa_bauen", falsch)
    fassung, grund, werte = av.pdfa_fassung(pdf, tmp_path / "a", [200.0])
    assert (fassung, grund) == (None, "pdfa_bildtreue"), werte
    assert werte["bilder_gleich"] is False


@mit_werkzeugen
@pytest.mark.parametrize("aendere", [_perms, _verschluesselt, _xfa, "anhang"])
def test_pdfa_nie_geschuetzt(vort, monkeypatch, aendere):
    """Signiert, verschluesselt, Formular, Anhaenge: nie PDF/A und nie Metadaten (Spion: 0 Aufrufe)."""
    if aendere == "anhang":
        alt = scan_mit_text(vort.wurzel / SCAN, [seitenbild(WOERTER)], vort.tmp, "")
        from pypdf import PdfWriter
        w = PdfWriter(clone_from=PdfReader(str(vort.wurzel / SCAN)))
        w.add_attachment("erfunden.xml", b"<erfunden/>")
        with open(vort.wurzel / SCAN, "wb") as f:
            w.write(f)
        alt = (vort.wurzel / SCAN).read_bytes()
    else:
        scan_pdf(vort.wurzel / SCAN, [seitenbild(WOERTER)], vort.tmp)
        alt = _mit(vort.wurzel / SCAN, aendere)
    benenne(vort)
    mit_feldern(vort, SCAN)
    aufrufe: list[str] = []
    monkeypatch.setattr(av, "pdfa_fassung", lambda *a, **k: aufrufe.append("pdfa") or (None, "x", {}))
    monkeypatch.setattr(av, "setze_metadaten", lambda *a, **k: aufrufe.append("metadaten"))
    zahlen, angewendet = _lauf(vort)
    assert aufrufe == [] and angewendet["gruppen"] == 0
    assert (vort.wurzel / SCAN).read_bytes() == alt


@pytest.mark.skipif(not MIT_VERAPDF, reason="veraPDF fehlt (brew install verapdf)")
@hat_pikepdf
@mit_werkzeugen
def test_verapdf_echt(tmp_path):
    pdf = tmp_path / "scan.pdf"
    scan_pdf(pdf, [seitenbild(WOERTER)], tmp_path)
    assert av.verapdf_pruefen(pdf, tmp_path) is False
    fassung, grund, werte = av.pdfa_fassung(pdf, tmp_path / "a", [150.0])
    assert grund is None, werte
    assert av.verapdf_pruefen(fassung, tmp_path) is True


# --- 03-05m Diagnose Referenzlauf 3: Groesse und Ausrichtung getrennt, Zaehler aus dem Protokoll -------------------

def _leere_seiten(pfad: Path, groessen: list[tuple[int, int]], drehung: dict[int, int] | None = None) -> dict:
    from pypdf import PdfWriter
    from pypdf.generic import NameObject, NumberObject
    w = PdfWriter()
    for b, h in groessen:
        w.add_blank_page(b, h)
    for i, d in (drehung or {}).items():
        w.pages[i][NameObject("/Rotate")] = NumberObject(d)
    w.write(pfad)
    return av.analysiere(pfad)


def test_gedrehte_querseite_nur_ausrichtung(tmp_path):
    """Eine richtig gedrehte Querseite in einem Hochkant-Dokument: andere Ausrichtung, gleiche Groesse."""
    a = _leere_seiten(tmp_path / "a.pdf", [(595, 842)] * 3, {1: 90})
    assert (av.gemischte_groessen(a), av.gemischte_ausrichtung(a)) == (False, True)
    a = _leere_seiten(tmp_path / "b.pdf", [(595, 842)] * 3, {0: 180, 1: 180, 2: 180})
    assert (av.gemischte_groessen(a), av.gemischte_ausrichtung(a)) == (False, False)
    a = _leere_seiten(tmp_path / "c.pdf", [(595, 842), (612, 1008)])
    assert (av.gemischte_groessen(a), av.gemischte_ausrichtung(a)) == (True, False)
    a = _leere_seiten(tmp_path / "d.pdf", [(595, 842), (842, 595)])
    assert (av.gemischte_groessen(a), av.gemischte_ausrichtung(a)) == (False, True)
    assert (av.gemischte_groessen(None), av.gemischte_ausrichtung({"seiten": []})) == (False, False)


def test_messe_nur_metadaten_behaelt_gemischt():
    """Nur Metadaten aendert keine Seite: nachher gemischt wie vorher (vorher zaehlte es als nicht gemischt)."""
    from collections import Counter
    e = {"groessen_alt": True, "ausrichtung_alt": True, "urteil_alt": "sauber", "groesse_alt": 1,
         "nur_metadaten": True, "protokoll": {"nur_metadaten": True, "metadaten": True, "urteil_neu": "sauber",
                                              "lesung": "original", "pdfa": {"grund": None}}}
    z = Counter()
    av.messe(z, [({}, e)], {0})
    zeile = av.messzeile(z)
    assert "gemischte_groessen=1\u21921 gemischte_ausrichtung=1\u21921" in zeile, zeile


def test_messe_osd_und_zweiter_renderer():
    from collections import Counter
    gebaut = {"urteil_alt": "schlecht", "groesse_alt": 1, "protokoll": {
        "urteil_neu": "sauber", "lesung": "tesseract", "zweiter_renderer": False, "gedreht": [90],
        "osd": [{"seite": 1, "widerspruch": True}], "groessen_neu": False, "ausrichtung_neu": True}}
    belassen = {"urteil_alt": "sauber", "groesse_alt": 1, "grund": "ohne_nutzen", "protokoll": {
        "zweiter_renderer": True, "osd": [{"seite": 1, "widerspruch": False}]}}
    z = Counter()
    av.messe(z, [({}, gebaut), ({}, belassen)], {0})
    zeile = av.messzeile(z)
    assert ZEILE.match(zeile), zeile
    assert " osd_widerspruch=1 ohne_zweiten_renderer=1" in zeile and "gemischte_ausrichtung=0\u21921" in zeile
