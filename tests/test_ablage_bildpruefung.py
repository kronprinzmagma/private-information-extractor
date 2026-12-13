"""Geometrische Bildpruefung (Plan 03-05q, Recherche V4): die Gegenbeispiele muessen rot sein, Harmloses gruen.

Nur erfundene Seiten (Pillow): «Muster Treuhand AG», CHF 123.45, roter Stempel «BEZAHLT». Tests mit tesseract
werden ohne das Werkzeug uebersprungen.
"""

from __future__ import annotations

import functools
import io
import shutil

import pytest
from PIL import Image, ImageChops, ImageDraw, ImageFont

import ablage_bildpruefung as bp

mit_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract fehlt")

ZEILEN = ["Muster Treuhand AG", "Beispielweg 12, 8000 Beispielstadt", "Rechnung Nr. 4711 vom 20.03.2025",
          "Leistung im Maerz 2025", "Zahlbar bis 30.04.2025"]


def seite(dpi: int = 300, betrag: str = "123.45", stempel: bool = True, punkt: bool = True,
          winkel: float = 0.0, rauschen: float = 0.0, notiz: bool = False) -> Image.Image:
    """Erfundene A4-Seite (RGB). `punkt=False` laesst nur den Dezimalpunkt weg («123 45», V4). `winkel` dreht den
    Inhalt wie ein schief eingelegtes Blatt (Grad, Gegenuhrzeigersinn). `rauschen`: Papierrauschen (sigma)."""
    f = dpi / 300
    bild = Image.new("RGB", (round(2480 * f), round(3508 * f)), "white")
    zeichne = ImageDraw.Draw(bild)
    schrift = ImageFont.load_default(size=round(56 * f))
    for i, zeile in enumerate(ZEILEN):
        zeichne.text((round(250 * f), round((350 + i * 110) * f)), zeile, fill="black", font=schrift)
    y = round(1100 * f)
    vorne = "Betrag CHF "
    x = round(250 * f)
    if punkt:
        zeichne.text((x, y), vorne + betrag, fill="black", font=schrift)
    else:
        ganz, rest = betrag.split(".")
        zeichne.text((x, y), vorne + ganz, fill="black", font=schrift)
        zeichne.text((x + schrift.getlength(vorne + ganz + "."), y), rest, fill="black", font=schrift)
    if stempel:
        lage = Image.new("RGBA", (round(900 * f), round(300 * f)), (0, 0, 0, 0))
        z = ImageDraw.Draw(lage)
        z.rectangle((5, 5, lage.width - 6, lage.height - 6), outline=(200, 20, 20, 255), width=round(14 * f))
        z.text((round(60 * f), round(90 * f)), "BEZAHLT", fill=(200, 20, 20, 255),
               font=ImageFont.load_default(size=round(110 * f)))
        lage = lage.rotate(12, expand=True, resample=Image.BICUBIC)
        bild.paste(lage, (round(1300 * f), round(1500 * f)), lage)
    if notiz:
        zeichne.text((round(30 * f), round(3200 * f)), "Notiz 77", fill="black", font=schrift)
    if winkel:
        bild = bild.rotate(winkel, resample=Image.BICUBIC, fillcolor="white")
    if rauschen:
        # Papierrauschen: Normalverteilung um 0 (effect_noise liefert sie um 128), oben bei Weiss abgeschnitten.
        # Je Groesse und Staerke dasselbe Rauschen: die Varianten stammen wie im echten Fall aus demselben Scan.
        bild = ImageChops.add(bild, _rauschen(bild.size, rauschen), 1.0, -128)
    return bild


@functools.cache
def _rauschen(groesse: tuple[int, int], sigma: float) -> Image.Image:
    rausch = Image.effect_noise(groesse, sigma)
    return Image.merge("RGB", [rausch] * 3)


def jpeg(bild: Image.Image, qualitaet: int = 70) -> Image.Image:
    puffer = io.BytesIO()
    bild.save(puffer, "JPEG", quality=qualitaet)
    puffer.seek(0)
    return Image.open(puffer).convert("RGB")


# --- Schraeglage ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("winkel", [0.0, 0.3, 0.7, 1.2, -1.2, 2.5])
def test_schraeglage_gemessen(winkel):
    """Winkelsuche auf dem 150-dpi-Rendering trifft die erfundene Schraeglage auf 0,1 Grad."""
    assert abs(bp.schraeglage(seite(150, winkel=winkel)) - winkel) <= 0.1


def test_schraeglage_leere_seite():
    assert bp.schraeglage(Image.new("L", (1240, 1754), 255)) == 0.0


# --- Ausrichten und Masse ------------------------------------------------------------------------------------------

def test_transformiere_wie_rotate():
    bild = seite(150, stempel=False)
    a = bild.rotate(1.5, resample=Image.BICUBIC, fillcolor="white")
    b = bp.transformiere(bild, 1.5)
    assert bp._abweichung(a.convert("L"), b.convert("L")) < 0.01


def test_ausrichten_findet_winkel_und_versatz():
    gerade = seite(150)
    schief = bp.transformiere(gerade, 1.2, 1, -1)
    lage = bp.ausrichten(schief, gerade)
    assert abs(lage["winkel"] - 1.2) <= 0.02 and (lage["dx"], lage["dy"]) == (1, -1)
    assert lage["abweichung"] <= 1.0


def _nie_ziffern(alt, neu, umgebung=None):
    return {"ziffern_gleich": True, "ziffern_alt": 0, "ziffern_neu": 0, "ziffern_abweichung": 0}


def test_harmlos_ohne_ziffern_gruen():
    grund, w = bp.pruefe_geometrisch(seite(winkel=1.2), seite(), ziffern=_nie_ziffern)
    assert grund is None, w
    assert w["tinte_fehlt_max"] < bp.TINTE_MAX and w["tinte_neu_max"] < bp.TINTE_MAX
    assert w["farbe_max"] <= bp.FARBE_MAX


def test_anderes_blatt_rot():
    anders = Image.new("RGB", (2480, 3508), "white")
    ImageDraw.Draw(anders).rectangle((200, 200, 2200, 3300), fill="black")
    grund, w = bp.pruefe_geometrisch(seite(winkel=1.2), anders, ziffern=_nie_ziffern)
    assert grund is not None and {"farbe", "tinte_neu"} <= set(w["rot"]), w


def test_verschoben_ausrichtung():
    """Liegt der Inhalt weiter weg als die Versatzsuche reicht, findet sich die Tinte nicht wieder: ausrichtung."""
    alt = seite(stempel=False)
    neu = bp.transformiere(alt, 0, 40, 30)
    grund, w = bp.pruefe_geometrisch(alt, neu, ziffern=_nie_ziffern)
    assert grund == "ausrichtung" and w["deckung"] < bp.DECKUNG_MIN, w


# --- Task 4: Schwellen an Rauschen und JPEG (V6) -------------------------------------------------------------------

def _begradigt(bild: Image.Image) -> Image.Image:
    """Wie ein Begradigen: dieselbe Vorlage um -1,2 Grad zurueckgedreht (bikubisch)."""
    return bp.transformiere(bild, -1.2)


@pytest.mark.parametrize("sigma", [6, 12])
def test_rauschen_harmlos_gruen(sigma):
    alt = seite(winkel=1.2, rauschen=sigma)
    grund, w = bp.pruefe_geometrisch(alt, _begradigt(alt), ziffern=_nie_ziffern)
    assert grund is None, w
    assert w["abweichung"] > 1.0                        # das Rauschen ist da (Messwert, kein Entscheid mehr)


@mit_tesseract
@pytest.mark.parametrize("fall", ["ziffer", "stempel", "punkt"])
def test_rauschen_aenderung_rot(fall):
    aenderung, grund, rot = GEGENBEISPIELE[fall]
    alt = seite(winkel=1.2, rauschen=12)
    neu = _begradigt(seite(winkel=1.2, rauschen=12, **aenderung))
    g, w = bp.pruefe_geometrisch(alt, neu)
    assert g == grund and rot <= set(w["rot"]), w


@mit_tesseract
@pytest.mark.parametrize("fall", ["harmlos", "ziffer"])
def test_jpeg_vorlage(fall):
    """JPEG-Vorlage q70 mit Rauschen: harmlos gruen, die Ziffer rot."""
    aenderung, grund, _rot = GEGENBEISPIELE[fall]
    alt = jpeg(seite(winkel=1.2, rauschen=6))
    neu = jpeg(_begradigt(seite(winkel=1.2, rauschen=6, **aenderung)))
    g, w = bp.pruefe_geometrisch(alt, neu)
    assert g == grund, w


GEGENBEISPIELE = {
    "harmlos": ({}, None, set()),
    "ziffer": ({"betrag": "128.45"}, "ziffern", {"ziffern", "tinte_neu"}),
    "stempel": ({"stempel": False}, "farbe", {"farbe", "tinte_fehlt"}),
    "punkt": ({"punkt": False}, "ziffern", {"ziffern", "tinte_fehlt"}),
}


@mit_tesseract
@pytest.mark.parametrize("fall", list(GEGENBEISPIELE))
def test_gegenbeispiele_v4_je_seite(fall):
    """V4: Vorlage 1,2 Grad schief; die gerade Fassung ist harmlos oder hat 3→8, keinen Stempel, keinen Punkt."""
    aenderung, grund, rot = GEGENBEISPIELE[fall]
    g, w = bp.pruefe_geometrisch(seite(winkel=1.2), seite(**aenderung))
    assert g == grund, w
    assert rot <= set(w["rot"]), w
    if fall == "harmlos":
        assert w["tinte_fehlt_max"] == 0 and w["tinte_neu_max"] == 0 and w["ziffern_gleich"]


def test_ohne_tesseract_ziffern_rot(monkeypatch):
    monkeypatch.setattr(bp, "lies_zahlen", lambda bild, umgebung=None: None)
    w = bp.ziffernprobe(seite(150), seite(150))
    assert w["ziffern_gleich"] is False


def test_ziffernprobe_nur_anzahlen(monkeypatch):
    """Im Ergebnis stehen nur Anzahlen, nie die gelesenen Zahlen selbst."""
    lesungen = iter([bp.zahlen("CHF 123.45 und 4711"), bp.zahlen("CHF 128.45 und 4711")])
    monkeypatch.setattr(bp, "lies_zahlen", lambda bild, umgebung=None: next(lesungen))
    w = bp.ziffernprobe(seite(150), seite(150))
    assert w == {"ziffern_gleich": False, "ziffern_alt": 2, "ziffern_neu": 2, "ziffern_abweichung": 2}
    assert not any("123" in str(v) for v in w.values())


def test_zahlen_trennt_punkt():
    assert bp.zahlen("123.45") != bp.zahlen("123 45")
    assert bp.zahlen("1'234.50 20.03.2025") == bp.zahlen("20.03.2025 1'234.50")


# --- Task 5: Randband (V7) -----------------------------------------------------------------------------------------

def _mit_rand(text_im_rand: bool = False) -> Image.Image:
    bild = seite(150, stempel=False)
    z = ImageDraw.Draw(bild)
    z.rectangle((0, 0, bild.width, 29), fill="black")               # 30 px oben (= 60 px bei 300 dpi)
    z.rectangle((0, 0, 29, bild.height), fill="black")              # 30 px links
    if text_im_rand:
        z.text((200, 4), "Eingang 12.03.2025", fill="white", font=ImageFont.load_default(size=22))
    return bild


def test_randband_findet_scannerrand():
    assert bp.randband(_mit_rand()) == {"links": 30, "oben": 30, "rechts": 0, "unten": 0}


def test_randband_mit_inhalt_bleibt_je_seite():
    """Helle Schrift im Band (Eingangsstempel im Rand): dieser Rand bleibt, der andere wird erkannt."""
    assert bp.randband(_mit_rand(text_im_rand=True)) == {"links": 30, "oben": 0, "rechts": 0, "unten": 0}


def test_randband_hoechstens_5_prozent():
    bild = seite(150, stempel=False)
    ImageDraw.Draw(bild).rectangle((0, 0, bild.width, 200), fill="black")      # 11 %: kein Scannerrand
    assert bp.randband(bild)["oben"] == 0
