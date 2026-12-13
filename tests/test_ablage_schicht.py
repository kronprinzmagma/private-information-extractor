"""Messung «Schicht schlecht» an Attrappen (Plan B Textschicht, 2026-12-01): fuenf Faelle je 20 erfundene Seiten.

Gemessen wird wie im Bau: die Schicht kommt aus dem PDF (`pdftotext -bbox`, Text wie bei macOS mit Modus 0 vom Bild
verdeckt), die Lesung von Tesseract auf dem Seitenbild. Ziel: «falsch behalten» (schlechte Schicht als gut) = 0;
«unnoetig neu» (gute Schicht als schlecht) wird nur berichtet. Nur erfundene Silbenwoerter und Betraege.
"""

from __future__ import annotations

import random
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

import ablage_schicht as sc
import lokal_leser as ll

mit_werkzeugen = pytest.mark.skipif(not (shutil.which("tesseract") and shutil.which("pdftotext")),
                                    reason="tesseract oder pdftotext fehlt")
SILBEN = ["ver", "sich", "rung", "prae", "mie", "rech", "nung", "be", "trag", "kon", "to", "haus", "rat", "po", "li",
          "ce", "zah", "lung", "frist", "mo", "nat", "jahr", "lei", "stung", "an", "ge", "bot", "kun", "de", "num"]
SEITEN = 20
SCHLECHT = ("duenn", "duenn_schwache_lesung", "voll_30_falsch", "leer", "vertauscht")


def _wort(rnd: random.Random) -> str:
    if rnd.random() < 0.2:
        return f"{rnd.randint(10, 9999)}.{rnd.randint(10, 99)}"
    return "".join(rnd.choice(SILBEN) for _ in range(rnd.randint(2, 4))).capitalize()


def _seite(rnd: random.Random, nr: int) -> tuple[Image.Image, list[tuple[str, sc.Box]]]:
    bild = Image.new("L", (1240, 1754), 255)
    z = ImageDraw.Draw(bild)
    schrift = ImageFont.load_default(size=34)
    woerter = []
    y = 140
    for _ in range(rnd.randint(14, 22)):
        x = 110
        for _ in range(rnd.randint(3, 7)):
            w = _wort(rnd)
            x0, y0, x1, y1 = z.textbbox((x, y), w, font=schrift)
            if x1 > 1150:
                break
            z.text((x, y), w, fill=0, font=schrift)
            woerter.append((w, (x0 / 1240, y0 / 1754, x1 / 1240, y1 / 1754)))
            x = x1 + 22
        y += 62
    if nr % 3 == 0:                                       # Logo und Unterschrift: Tinte ohne Text
        z.rectangle((900, 40, 1150, 120), fill=0)
        z.line([(200, 1600), (260, 1560), (330, 1620), (420, 1570)], fill=0, width=5)
    return bild, woerter


def _pdf(pfad: Path, bild: Image.Image, schicht: list[tuple[str, sc.Box]], tmp: Path) -> None:
    """Wie die macOS-Texterkennung: sichtbarer Text (Modus 0) vor dem ganzseitigen Bild, vom Bild verdeckt."""
    c = canvas.Canvas(str(pfad), pagesize=A4)
    bw, bh = A4
    for text, (x0, y0, _x1, y1) in schicht:
        t = c.beginText(x0 * bw, bh - y1 * bh)
        t.setFont("Helvetica", max((y1 - y0) * bh * 0.9, 4))
        t.textLine(text)
        c.drawText(t)
    datei = tmp / f"seite-{id(bild)}.png"
    bild.save(datei)
    c.drawImage(str(datei), 0, 0, bw, bh)
    c.showPage()
    c.save()


def _tesseract(bild: Image.Image, tmp: Path) -> ll.Lesung:
    bild.save(tmp / "lesung.png")
    tsv = subprocess.run(["tesseract", "lesung.png", "-", "--psm", "3", "-l", "deu", "tsv"], capture_output=True,
                         cwd=tmp, check=False).stdout.decode()
    return ll.lesung_aus_tsv(tsv, dpi=150)


def _faelle(rnd: random.Random, woerter: list, andere: list) -> dict[str, list]:
    falsch = set(rnd.sample(range(len(woerter)), round(0.3 * len(woerter))))        # genau 30 % Fehlwoerter
    return {"duenn": [w for w in woerter if rnd.random() < rnd.uniform(0.1, 0.4)],
            "voll_richtig": list(woerter),
            "voll_30_falsch": [("Qx" + "".join(rnd.choice("zqxvkj") for _ in range(5)), b) if i in falsch
                               else (t, b) for i, (t, b) in enumerate(woerter)],
            "leer": [],
            "vertauscht": [(andere[i % len(andere)][0], b) for i, (_t, b) in enumerate(woerter)]}


@pytest.fixture(scope="module")
def messung(tmp_path_factory) -> dict[str, list[dict]]:
    tmp = tmp_path_factory.mktemp("schicht")
    rnd = random.Random(7)
    seiten = [_seite(rnd, i) for i in range(SEITEN + 1)]
    ergebnis: dict[str, list[dict]] = {}
    for i in range(SEITEN):
        bild, woerter = seiten[i]
        lesung = _tesseract(bild, tmp)
        teil = [w for w in woerter if rnd.random() < 0.3]                  # eine selbst duenne Lesung
        schwach = ll.Lesung("tesseract", "", 150, "", 0, 1240, 1754,
                            tuple(ll.Zeile(t, b, 0.9, (ll.Wort(t, b, 0.9),)) for t, b in teil), "wort", 0.3)
        for fall, schicht in _faelle(rnd, woerter, seiten[i + 1][1]).items():
            pfad = tmp / f"{fall}-{i}.pdf"
            _pdf(pfad, bild, schicht, tmp)
            (gelesen,) = sc.schicht_woerter(pfad)
            ergebnis.setdefault(fall, []).append(sc.befund(gelesen, lesung, bild))
            if fall in ("duenn", "voll_richtig"):
                ergebnis.setdefault(fall + "_schwache_lesung", []).append(sc.befund(gelesen, schwach, bild))
    return ergebnis


@mit_werkzeugen
def test_falsch_behalten_null(messung):
    """Keine schlechte Schicht gilt als gut (Ziel des Plans; sonst gilt fuer den Fall «jede Bildseite neu»)."""
    for fall in SCHLECHT:
        assert len(messung[fall]) == SEITEN
        assert sum(not b["schlecht"] for b in messung[fall]) == 0, fall


@mit_werkzeugen
def test_gute_schicht_bleibt_mit_guter_lesung(messung):
    assert sum(b["schlecht"] for b in messung["voll_richtig"]) == 0
    # mit selbst duenner Lesung wird eine gute Schicht neu erkannt (sichere Richtung, nur berichtet)
    assert all(b["schlecht"] for b in messung["voll_richtig_schwache_lesung"])


@mit_werkzeugen
def test_duenne_schicht_wie_macos(messung):
    """Die Generali-Sendung (8-53 Woerter gegen 50-195) entspricht `duenn`: Abdeckung und Tinte schlagen an."""
    for b in messung["duenn"]:
        assert {"abdeckung", "tinte"} <= set(b["gruende"]) and b["abdeckung"] < sc.SCHWELLE_ABDECKUNG


def test_befund_nur_zahlen():
    lesung = ll.Lesung("tesseract", "", 150, "", 0, 100, 100,
                       (ll.Zeile("Geheimwort Betrag", (0.1, 0.1, 0.5, 0.15), 0.9,
                                 (ll.Wort("Geheimwort", (0.1, 0.1, 0.3, 0.15), 0.9),
                                  ll.Wort("Betrag", (0.32, 0.1, 0.5, 0.15), 0.9))),), "wort", 0.3)
    b = sc.befund([("Geheimwort", (0.1, 0.1, 0.3, 0.15))], lesung, None)
    assert "Geheimwort" not in repr(b)
    assert (b["abdeckung"], b["richtigkeit"], b["gruende"], b["schlecht"]) == (0.5, 1.0, ["abdeckung"], True)
    assert sc.befund([], None, None)["schlecht"] is False                   # nichts zu messen: kein Urteil


# --- Auswahl (Plan B): fremde Schicht unter dem Bild, Wahl ohne Vorrang der alten Schicht, Zaehler ------------------

import ablage_umzug as um          # noqa: E402
import ablage_verbessern as av     # noqa: E402

mit_bau = pytest.mark.skipif(not (shutil.which("tesseract") and shutil.which("pdftotext") and shutil.which("ocrmypdf")
                                  and av.pikepdf_python()), reason="ocrmypdf, pikepdf oder pdftotext fehlt")


def _dokument(tmp: Path, schicht: str, ueber_bild: bool = False) -> tuple[Path, ll.Lesung, Image.Image]:
    """Eine erfundene Bildseite mit Textschicht: `duenn` (20 % der Woerter) oder `voll`; mit `ueber_bild` sichtbar
    ueber dem Bild gezeichnet (wie ein getippter Vermerk), sonst darunter (macOS)."""
    rnd = random.Random(11)
    bild, woerter = _seite(rnd, 1)
    teil = woerter if schicht == "voll" else [w for i, w in enumerate(woerter) if i % 5 == 0]
    pfad = tmp / "dok.pdf"
    c = canvas.Canvas(str(pfad), pagesize=A4)
    bw, bh = A4
    datei = tmp / "dok.png"
    bild.save(datei)
    if ueber_bild:
        c.drawImage(str(datei), 0, 0, bw, bh)
    for text, (x0, y0, _x1, y1) in teil:
        t = c.beginText(x0 * bw, bh - y1 * bh)
        t.setFont("Helvetica", max((y1 - y0) * bh * 0.9, 4))
        t.textLine(text)
        c.drawText(t)
    if not ueber_bild:
        c.drawImage(str(datei), 0, 0, bw, bh)
    c.showPage()
    c.save()
    return pfad, _tesseract(bild, tmp), bild


def _bearbeite(tmp: Path, pfad: Path, lesung: ll.Lesung) -> dict:
    x = {"pfad": pfad.name, "sha256": um.inhalt_sha(pfad, False), "exemplar": "e1",
         "angaben": {"titel": "Musterfirma-Rechnung-20240110", "autor": "Musterfirma", "thema": "Rechnung"}}
    return av.bearbeite(x, tmp, tmp / "bau", False, None, None, None, referenz={1: lesung})


@mit_bau
def test_duenne_fremde_schicht_unter_bild_wird_neu_erkannt(tmp_path):
    pfad, lesung, _bild = _dokument(tmp_path, "duenn")
    assert av.klasse(av.analysiere(pfad)) == "gemischt"                  # heute: nie gebaut
    erg = _bearbeite(tmp_path, pfad, lesung)
    assert erg["grund"] is None, erg.get("grund")
    p = erg["protokoll"]
    assert p["fremde_schicht"] == [1] and p["schicht_alt"][0]["schlecht"]
    a = av.rendere(pfad, tmp_path / "r-alt", av.GLEICHWERTIG_DPI)
    b = av.rendere(erg["neu"], tmp_path / "r-neu", av.GLEICHWERTIG_DPI)
    assert [av._max_abweichung(x, y) for x, y in zip(a, b, strict=True)] == [0]     # sichtbar gleich
    (alt,), (neu,) = sc.schicht_woerter(pfad), sc.schicht_woerter(erg["neu"])
    assert len(neu) > 2 * len(alt)


@mit_bau
def test_sichtbarer_text_ueber_bild_bleibt(tmp_path):
    pfad, lesung, _bild = _dokument(tmp_path, "duenn", ueber_bild=True)
    erg = _bearbeite(tmp_path, pfad, lesung)
    assert erg.get("nicht_gebaut") == "sichtbarer_text"
    assert erg.get("nur_metadaten") or erg["grund"] == "gemischt"


@mit_bau
def test_gute_fremde_schicht_bleibt(tmp_path):
    pfad, lesung, _bild = _dokument(tmp_path, "voll")
    erg = _bearbeite(tmp_path, pfad, lesung)
    assert erg.get("nicht_gebaut") == "schicht_gut"
    assert erg.get("nur_metadaten")                                         # nur die Angaben, Seiten byte-gleich


def test_wahl_ohne_vorrang_der_schlechten_alten_schicht():
    original = [{"seite": 1, "urteil": "sauber", "guete": 0.9, "woerter": 12}]
    kandidat = {"lesung": "tesseract", "grund": None, "pdf": None, "p": {},
                "masse": [{"seite": 1, "urteil": "brauchbar", "guete": 0.7, "woerter": 140}]}
    assert av.waehle_lesung(original, [kandidat])[0] is None                  # heute: die alte gewinnt
    gewaehlt, protokoll = av.waehle_lesung(original, [kandidat], alt_schlecht=True)
    assert gewaehlt is kandidat and protokoll["alt_schlecht"] is True


def test_zeile_nicht_gebaut_je_grund():
    from collections import Counter
    def erg(**k):
        return {"urteil_alt": "sauber", "groesse_alt": 1, **k}
    ergebnisse = [({}, erg(protokoll={"urteil_neu": "sauber", "lesung": "vision", "abdeckung_min": 0.2})),
                  ({}, erg(grund="gemischt", nicht_gebaut="sichtbarer_text")),
                  ({}, erg(nur_metadaten=True, nicht_gebaut="schicht_gut", protokoll={"nur_metadaten": True,
                                                                                         "lesung": "original"})),
                  ({}, erg(grund="geschuetzt"))]
    z = Counter()
    av.messe(z, ergebnisse, {0, 2})
    zeile = av.messzeile(z)
    assert " mit_textschicht=1 " in zeile and " abdeckung_min=20" in zeile, zeile
    for teil in ("nicht_gebaut_sichtbarer_text=1", "nicht_gebaut_schicht_gut=1", "nicht_gebaut_geschuetzt=1"):
        assert teil in zeile, zeile
    summe = sum(v for k, v in z.items() if k.startswith(av.MESS + "nicht_gebaut_"))
    assert z[av.MESS + "mit_textschicht"] + summe == z[av.MESS + "dokumente"] == 4


def test_logik_verbessern_2():
    assert av.LOGIK_VERBESSERN == 2


def test_unsichere_zahlen_nur_zaehler():
    a = [("Betrag", (0.1, 0.1, 0.2, 0.12)), ("123.45", (0.3, 0.1, 0.4, 0.12)), ("4711", (0.5, 0.1, 0.6, 0.12)),
         ("CH12", (0.7, 0.1, 0.8, 0.12))]
    b = [("Betrag", (0.1, 0.1, 0.2, 0.12)), ("128.45", (0.3, 0.1, 0.4, 0.12)), ("4711", (0.5, 0.1, 0.6, 0.12))]
    z, stellen = sc.unsichere_zahlen(a, b)
    assert z == {"betraege": 1, "nummern": 1}
    assert {s["art"] for s in stellen} == {"betrag", "nummer"} and all("box" in s for s in stellen)
