"""Geometrische Bildpruefung fuer pixelveraendernde Schritte (Plan 03-05q, 03-PDF-RECHERCHE V4).

Massstab (03-SOLL 6, 2026-11-29): «sichtbar gleich oder besser». Begradigen, Zuschnitt, Verkleinern und
einheitliche Seiten rechnen Pixel neu; ein Pixelvergleich ist dann sinnlos. Jede so veraenderte Seite besteht
stattdessen diese Pruefung, sonst bleibt die Fassung davor (am Ende das Original):

1. **Ausrichten**: Winkelsuche +-`WINKEL_MAX` Grad (grob 0,1, dann 0,02 und 0,01 Grad) und Versatz +-`VERSATZ_MAX`
   px bei 150 dpi nach kleinster mittlerer Abweichung. Rot (`ausrichtung`), wenn danach weniger als `DECKUNG_MIN`
   (90 %) der Tinte im Umkreis r wiedergefunden wird (bessere der beiden Richtungen). Skalierung kommt von aussen
   (einheitliche Seiten), sie wird nicht gesucht.
2. **Tintenabgleich** bei 300 dpi: dunkle Pixel (Grauwert < `TINTE_GRAU`); «fehlt» = Tinte alt ohne Tinte neu im
   Umkreis r = `TINTE_R` px, «neu» umgekehrt; rot ab `TINTE_MAX` px in einer 64-px-Kachel (`tinte_fehlt`,
   `tinte_neu`). Faengt einen entfernten Punkt (V4: 20 px) und eine geaenderte Ziffer (69 px).
3. **Farbmittel** je 32-px-Kachel bei 150 dpi, je Kanal; rot ueber `FARBE_MAX` (`farbe`). Faengt Farbiges unter der
   Tintenschwelle (heller Stempel, Leuchtstift; V4: Stempel 139, harmlos 4,0).
4. **Ziffernprobe**: tesseract `deu+fra`, Sauvola, 300 dpi; die Multimenge aller Zahlen alt = neu (`ziffern`).
   Faengt Ziffer und Punkt, nicht den Stempel; darum nur zusammen mit 2 und 3.

Kein Kachel-SSIM und kein pHash als Entscheid (V4: harmlos und Ziffer haben dasselbe SSIM-Minimum 0,558).
Ein Rand von `RAND` (2 %) wird ausgeblendet: dort liegen die Ecken, die ein Drehen weiss auffuellt.

Schwellen, gemessen (V6, Task 4) mit echtem `ocrmypdf --deskew` an erfundenen Seiten (1,2 Grad) mit Papierrauschen
(sigma 6 und 12, dasselbe Rauschen in allen Varianten wie bei einem Scan), 200- und 300-dpi-Vorlagen und JPEG-Vorlage
q70: Tinte, Farbe und Ziffern halten unveraendert (harmlos ueberall fehlt/neu 0/0, Farbe <= 4; Ziffer 3→8 «neu» 60-84
px, Punkt «fehlt» 40-46 px, Stempel Farbe 82-85; je rot). **Geaendert:** der V4-Entscheid «mittlere Abweichung > 2»
heisst nicht mehr rot. Gemessen wuchs sie im harmlosen Fall mit dem Rauschen (sigma 6: 1,70; sigma 12: 1,91; JPEG q70
mit sigma 6: 2,08, mit sigma 12: 2,43) und haette harmlose Begradigungen verworfen. Entscheid ist jetzt die
Tintendeckung (`DECKUNG_MIN`); die mittlere Abweichung bleibt Messwert. Ein falsches Ausrichten kann die Kachelmasse
nur roeter machen, nie gruener.

Dazu `schraeglage` (Winkelsuche auf dem 150-dpi-Rendering, Projektionsprofil der Tinte) und `randband` (schwarzer
Scannerrand fuer die CropBox, V7). Reine Funktionen auf Pillow-Bildern; tesseract nur in `ziffernprobe`.
Alle Werte im Ergebnis sind Zahlen, nie Inhalte (die gelesenen Zahlen selbst verlassen die Funktion nicht).
"""

from __future__ import annotations

import math
import os
import re
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat

import lokal_leser as ll

PRUEF_DPI = 300                       # Tinte und Ziffern
FARB_DPI = 150                        # Ausrichten und Farbmittel
TINTE_GRAU = 160
TINTE_R = 1
# Vorlagen unter ~300 dpi werden fuer die Pruefung hochgerechnet; die Interpolation verschiebt Kanten um einen
# Bruchteil. Gemessen (Task 1, echtes `ocrmypdf --deskew`, 1,2 Grad): 200-dpi-Vorlage harmlos mit r = 1 «neu» 20 px
# (rot), mit r = 2 0 px; Ziffer 3→8 60, Punkt 46, Stempel 1492 px (rot). 300-dpi-Vorlage mit r = 1: 0 / 82 / 40 / 1449.
TINTE_R_UNTER_300 = 2
TINTE_KACHEL = 64
TINTE_MAX = 6                         # rot ab so vielen px «fehlt» oder «neu» in einer Kachel
FARBE_KACHEL = 32
FARBE_MAX = 8.0                       # rot ueber dieser Abweichung im Kanalmittel einer Kachel
AUSRICHT_MAX = 2.0                    # nur noch Messwert (V4-Startwert), kein Entscheid mehr (Task 4, siehe oben)
DECKUNG_MIN = 0.9                     # Anteil der Tinte, der nach dem Ausrichten wiedergefunden wird
WINKEL_MAX = 3.0
VERSATZ_MAX = 2
RAND = 0.02
SCHRAEG_MIN = 0.5                     # ab so viel Grad wird begradigt (03-SOLL 6)
SCHRAEG_SUCHE = 5.0
ZEIT_OCR_S = 300
# Reihenfolge der Gruende: die Ziffernprobe zuerst (sie sagt am deutlichsten, was verloren ginge), dann Farbe,
# dann Tinte. Gemessen werden immer alle; der erste rote Grund entscheidet.
GRUENDE = ("ausrichtung", "ziffern", "farbe", "tinte_fehlt", "tinte_neu")   # in dieser Reihenfolge entscheidend
_ZAHL = re.compile(r"\d+(?:[.,'’]\d+)*")


# --- Hilfen --------------------------------------------------------------------------------------------------------

def _grau(bild: Image.Image) -> Image.Image:
    return bild if bild.mode == "L" else bild.convert("L")


def _innen(bild: Image.Image, rand: float = RAND) -> Image.Image:
    rx, ry = int(bild.width * rand), int(bild.height * rand)
    return bild.crop((rx, ry, bild.width - rx, bild.height - ry))


def _tinte(bild: Image.Image) -> Image.Image:
    """Maske 255 = dunkel (Grauwert < TINTE_GRAU)."""
    return _grau(bild).point(lambda v: 255 if v < TINTE_GRAU else 0)


def transformiere(bild: Image.Image, winkel: float = 0.0, dx: float = 0.0, dy: float = 0.0, skala: float = 1.0,
                  groesse: tuple[int, int] | None = None, fuellung: Any = None) -> Image.Image:
    """Drehen um die Mitte (Grad, Gegenuhrzeigersinn wie `Image.rotate`), skalieren, verschieben; Ausgabe in
    `groesse` (Vorgabe: Eingabegroesse), mittig. Aussen wird weiss aufgefuellt."""
    groesse = groesse or bild.size
    t = math.radians(winkel)
    c, s = math.cos(t), math.sin(t)
    k = 1.0 / skala
    cox, coy = groesse[0] / 2 + dx, groesse[1] / 2 + dy
    cix, ciy = bild.width / 2, bild.height / 2
    a, b, d, e = k * c, -k * s, k * s, k * c
    koeff = (a, b, cix - a * cox - b * coy, d, e, ciy - d * cox - e * coy)
    if fuellung is None:
        fuellung = 255 if bild.mode in ("L", "1") else (255,) * len(bild.getbands())
    return bild.transform(groesse, Image.AFFINE, koeff, resample=Image.BICUBIC, fillcolor=fuellung)


def _abweichung(a: Image.Image, b: Image.Image) -> float:
    return ImageStat.Stat(ImageChops.difference(_innen(a), _innen(b))).mean[0]


# --- Schraeglage ---------------------------------------------------------------------------------------------------

def _werte(bild: Image.Image) -> list:
    return list(bild.get_flattened_data() if hasattr(bild, "get_flattened_data") else bild.getdata())


STREIFEN_PX = 40                      # Breite der senkrechten Streifen fuer die Projektion


def _profil(streifen: Image.Image, breite: int, winkel: float) -> float:
    """Schaerfe des Projektionsprofils unter `winkel`: jeder Streifen (eine Spalte von `streifen`, sein Zeilenprofil)
    wird um die ganzzahlige Hoehe verschoben, die eine Linie dieses Winkels an seiner Stelle hat; Mass ist die Summe
    der quadrierten Spruenge zwischen benachbarten Zeilen. Ganzzahlig verschoben statt gedreht: Interpolation
    verwischt die Kanten je Winkel verschieden (gemessen: falsche Spitze bei 0 Grad)."""
    t = math.tan(math.radians(winkel))
    n, h = streifen.size
    rand = int(breite * math.tan(math.radians(SCHRAEG_SUCHE + 1)) / 2) + 2
    summe = Image.new("F", (n, h + 2 * rand), 0)
    for i in range(n):
        versatz = round(t * ((i + 0.5) * STREIFEN_PX - breite / 2))
        summe.paste(streifen.crop((i, 0, i + 1, h)), (i, rand + versatz))
    zeilen = _werte(summe.reduce((n, 1)))
    return sum((b - a) ** 2 for a, b in zip(zeilen, zeilen[1:], strict=False))


def schraeglage(bild: Image.Image, suche: float = SCHRAEG_SUCHE) -> float:
    """Schraeglage des Inhalts in Grad (Gegenuhrzeigersinn positiv, wie `Image.rotate`), gemessen am
    Projektionsprofil der Tinte (V4: Winkelsuche); ohne Tinte 0. Gedacht fuer das 150-dpi-Rendering einer Seite
    (groessere Bilder werden darauf verkleinert); gemessen auf 0,05 Grad genau (Tests: 0,3 / 0,7 / 1,2 / 2,5 Grad).
    """
    grau = _grau(bild)
    if grau.width > 1600:
        grau = grau.reduce(grau.width // 1240 or 1)
    maske = _innen(_tinte(grau), 0.03)
    if maske.getbbox() is None:
        return 0.0
    streifen = maske.convert("F").reduce((STREIFEN_PX, 1))

    def beste(mitte: float, weite: float, schritt: float) -> float:
        n = round(weite / schritt)
        return max((mitte + i * schritt for i in range(-n, n + 1)),
                   key=lambda w: (_profil(streifen, maske.width, w), -abs(w)))
    w = beste(0.0, suche, 0.1)
    w = beste(w, 0.12, 0.02)
    return round(w, 2)


# --- Ausrichten ----------------------------------------------------------------------------------------------------

def ausrichten(alt: Image.Image, neu: Image.Image, skala: float = 1.0, winkelsuche: bool = True,
               winkel_max: float = WINKEL_MAX, versatz_max: int = VERSATZ_MAX) -> dict[str, float]:
    """Transformation, die `neu` (bei 150 dpi) auf `alt` legt: {winkel, dx, dy, skala, abweichung}.

    `abweichung` ist die mittlere Abweichung im Innenbereich nach einem 3x3-Median (Papierrauschen, V6).
    """
    a = _grau(alt).filter(ImageFilter.MedianFilter(3))
    n = _grau(neu).filter(ImageFilter.MedianFilter(3))

    def wert(w: float, x: float, y: float, fa: Image.Image = a, fn: Image.Image = n, f: float = 1.0) -> float:
        return _abweichung(fa, transformiere(fn, w, x / f, y / f, skala, fa.size))

    versatz = [(x, y) for x in range(-versatz_max, versatz_max + 1) for y in range(-versatz_max, versatz_max + 1)]
    winkel, dx, dy = 0.0, 0, 0
    if winkelsuche:
        ka, kn = a.reduce(4), n.reduce(4)
        schritte = round(winkel_max / 0.1)
        winkel = min((i * 0.1 for i in range(-schritte, schritte + 1)),
                     key=lambda w: (wert(w, 0, 0, ka, kn), abs(w)))
        # gemeinsam auf Viertelgroesse: sonst ahmt ein Winkel den Versatz nach (gemessen: 1,11 statt 1,2 Grad)
        winkel, dx, dy = min(((winkel + i * 0.02, x, y) for i in range(-6, 7) for x, y in versatz),
                             key=lambda v: (wert(v[0], v[1], v[2], ka, kn, 4.0), abs(v[0])))
    # Winkel und Versatz haengen zusammen (ein Versatz laesst sich teilweise durch Drehen nachahmen): abwechselnd
    for weite, schritt in ((0.12, 0.02), (0.04, 0.01), (0.02, 0.01)):
        if winkelsuche:
            m = round(weite / schritt)
            winkel = min((winkel + i * schritt for i in range(-m, m + 1)),
                         key=lambda w: (wert(w, dx, dy), abs(w)))
        dx, dy = min(versatz, key=lambda v: (wert(winkel, *v), abs(v[0]) + abs(v[1])))
        if not winkelsuche:
            break
    return {"winkel": round(winkel, 3), "dx": dx, "dy": dy, "skala": skala,
            "abweichung": round(wert(winkel, dx, dy), 3)}


# --- Masse ---------------------------------------------------------------------------------------------------------

def _je_kachel(maske: Image.Image, kachel: int) -> list[float]:
    """Anzahl gesetzter Pixel (255) je Kachel."""
    mittel = maske.convert("F").reduce(kachel)
    return [v / 255.0 * kachel * kachel for v in _werte(mittel)]


def tinte_radius(dpi: float | None) -> int:
    """r fuer den Tintenabgleich: 1 px bei Vorlagen ab 270 dpi, sonst 2 px (gemessen, siehe `TINTE_R_UNTER_300`).
    Unbekannte Aufloesung: 2 (die Ziffernprobe bleibt streng)."""
    return TINTE_R if dpi is not None and dpi >= 0.9 * PRUEF_DPI else TINTE_R_UNTER_300


def tinte_abgleich(alt: Image.Image, neu: Image.Image, r: int = TINTE_R, kachel: int = TINTE_KACHEL) \
        -> dict[str, int]:
    """Tinte «fehlt» (alt, aber neu nicht im Umkreis r) und «neu» (umgekehrt), je 64-px-Kachel bei 300 dpi.

    `neu` muss schon auf `alt` ausgerichtet sein (gleiche Groesse)."""
    ta, tn = _innen(_tinte(alt)), _innen(_tinte(neu))
    weit = ImageFilter.MaxFilter(2 * r + 1)
    fehlt = _je_kachel(ImageChops.subtract(ta, tn.filter(weit)), kachel)
    dazu = _je_kachel(ImageChops.subtract(tn, ta.filter(weit)), kachel)
    summe_a, summe_n = sum(_je_kachel(ta, kachel)), sum(_je_kachel(tn, kachel))
    deckung_alt = 1 - sum(fehlt) / summe_a if summe_a else 1.0
    deckung_neu = 1 - sum(dazu) / summe_n if summe_n else 1.0
    return {"tinte_fehlt_max": round(max(fehlt, default=0)), "tinte_neu_max": round(max(dazu, default=0)),
            "tinte_fehlt_kacheln": sum(v >= TINTE_MAX for v in fehlt),
            "tinte_neu_kacheln": sum(v >= TINTE_MAX for v in dazu),
            "deckung": round(max(deckung_alt, deckung_neu), 4)}


def farbmittel(alt: Image.Image, neu: Image.Image, kachel: int = FARBE_KACHEL) -> dict[str, float]:
    """Groesste Abweichung im Kanalmittel einer 32-px-Kachel (150 dpi) und Zahl der roten Kacheln."""
    a, n = _innen(alt.convert("RGB")).reduce(kachel), _innen(neu.convert("RGB")).reduce(kachel)
    unterschied = ImageChops.difference(a, n)
    werte = [max(px) for px in _werte(unterschied)]
    return {"farbe_max": float(max(werte, default=0)), "farbe_kacheln": sum(v > FARBE_MAX for v in werte)}


def zahlen(text: str) -> Counter:
    return Counter(_ZAHL.findall(text or ""))


def lies_zahlen(bild: Image.Image, umgebung: dict[str, str] | None = None) -> Counter | None:
    """tesseract `deu+fra` mit Sauvola (V3: Fotos 0 → 17 von 18 Zahlen) auf dem 300-dpi-Bild; None, wenn es nicht
    laeuft."""
    with tempfile.TemporaryDirectory(dir=(umgebung or {}).get("TMPDIR")) as ordner:
        datei = Path(os.path.realpath(ordner)) / "seite.png"      # realpath: tesseract folgt /tmp nicht
        _grau(bild).save(datei)
        try:
            lauf = subprocess.run(["tesseract", str(datei), "stdout", "-l", "deu+fra", "-c", "thresholding_method=2"],
                                  stdin=subprocess.DEVNULL, capture_output=True, timeout=ZEIT_OCR_S, check=False,
                                  env=ll.tesseract_umgebung(umgebung))
        except (OSError, subprocess.TimeoutExpired):
            return None
    if lauf.returncode != 0:
        return None
    return zahlen(lauf.stdout.decode("utf-8", errors="replace"))


def ziffernprobe(alt: Image.Image, neu: Image.Image, umgebung: dict[str, str] | None = None) -> dict[str, Any]:
    """Zahlen-Multimenge alt = neu (nur Anzahlen im Ergebnis). Laeuft tesseract nicht, gilt die Probe als rot."""
    za, zn = lies_zahlen(alt, umgebung), lies_zahlen(neu, umgebung)
    if za is None or zn is None:
        return {"ziffern_gleich": False, "ziffern_alt": -1, "ziffern_neu": -1, "ziffern_abweichung": -1}
    return {"ziffern_gleich": za == zn, "ziffern_alt": sum(za.values()), "ziffern_neu": sum(zn.values()),
            "ziffern_abweichung": sum(((za - zn) + (zn - za)).values())}


# --- Gesamtpruefung je Seite ---------------------------------------------------------------------------------------

def pruefe_geometrisch(alt: Image.Image, neu: Image.Image, start: dict[str, float] | None = None,
                       winkelsuche: bool = True, mit_ziffern: bool = True,
                       umgebung: dict[str, str] | None = None, ziffern: Any = None,
                       r: int = TINTE_R) -> tuple[str | None, dict]:
    """(Grund oder None, Werte) fuer eine Seite: `alt` und `neu` gerendert bei 300 dpi.

    `start`: bekannte Skalierung (einheitliche Seiten) als {"skala": f}; der Winkel wird dann nur gesucht, wenn
    `winkelsuche`. `ziffern`: Ersatz fuer `ziffernprobe` (Tests), sonst tesseract.
    """
    skala = float((start or {}).get("skala", 1.0))
    a150, n150 = alt.reduce(2), neu.reduce(2)
    lage = ausrichten(a150, n150, skala=skala, winkelsuche=winkelsuche)
    werte: dict[str, Any] = {**lage}
    gelegt = transformiere(neu, lage["winkel"], lage["dx"] * 2, lage["dy"] * 2, skala, alt.size)
    werte["tinte_r"] = r
    werte.update(tinte_abgleich(alt, gelegt, r=r))
    werte.update(farbmittel(a150, gelegt.reduce(2)))
    if mit_ziffern:
        werte.update((ziffern or ziffernprobe)(alt, neu, umgebung))
    rot = []
    if werte["deckung"] < DECKUNG_MIN:
        rot.append("ausrichtung")
    if mit_ziffern and not werte["ziffern_gleich"]:
        rot.append("ziffern")
    if werte["farbe_kacheln"]:
        rot.append("farbe")
    if werte["tinte_fehlt_kacheln"]:
        rot.append("tinte_fehlt")
    if werte["tinte_neu_kacheln"]:
        rot.append("tinte_neu")
    werte["rot"] = rot
    return (rot[0] if rot else None), werte


# --- Zuschnitt von Fotos (Task 2) ---------------------------------------------------------------------------------

ZUSCHNITT_RAND = 0.015                # Band um die erkannten Ecken, das nicht zaehlt (Ungenauigkeit der Ecken, Annahme)
HELL_GRAU = 200                       # Papier


def perspektive(rechteck: list[tuple[float, float]], ecken: list[tuple[float, float]]) -> list[float]:
    """8 Koeffizienten fuer `Image.transform(..., PERSPECTIVE)`: bildet die Punkte `rechteck` (Ausgabe) auf `ecken`
    (Eingabe) ab. Gauss-Elimination ohne numpy."""
    zeilen = []
    for (u, v), (x, y) in zip(rechteck, ecken, strict=True):
        zeilen.append([u, v, 1.0, 0.0, 0.0, 0.0, -x * u, -x * v, x])
        zeilen.append([0.0, 0.0, 0.0, u, v, 1.0, -y * u, -y * v, y])
    for i in range(8):
        p = max(range(i, 8), key=lambda k: abs(zeilen[k][i]))
        zeilen[i], zeilen[p] = zeilen[p], zeilen[i]
        if abs(zeilen[i][i]) < 1e-12:
            raise ValueError("Ecken liegen auf einer Linie")
        for k in range(8):
            if k != i:
                f = zeilen[k][i] / zeilen[i][i]
                zeilen[k] = [a - f * b for a, b in zip(zeilen[k], zeilen[i], strict=True)]
    return [zeilen[i][8] / zeilen[i][i] for i in range(8)]


def blattgroesse(ecken: list[tuple[float, float]]) -> tuple[int, int]:
    """Breite und Hoehe des entzerrten Blatts in px: Mittel der gegenueberliegenden Kanten. Grenze: ohne Brennweite
    ist das wahre Seitenverhaeltnis nicht bestimmbar; bei starker Perspektive gemessen bis ~7 % daneben (Test-Foto:
    1,485 statt 1,414). Kein Inhalt geht dabei verloren, das Blatt wirkt nur leicht gestreckt."""
    (tl, tr, br, bl) = ecken
    breite = (math.dist(tl, tr) + math.dist(bl, br)) / 2
    hoehe = (math.dist(tl, bl) + math.dist(tr, br)) / 2
    return max(round(breite), 1), max(round(hoehe), 1)


def tinte_ausserhalb(bild: Image.Image, ecken: list[tuple[float, float]], rand: float = ZUSCHNITT_RAND) -> int:
    """Groesste Zahl von Tintenpixeln je 32-px-Kachel ausserhalb des erkannten Blatts (ohne ein Band von `rand` der
    kurzen Seite um die Ecken). Tinte heisst hier: dunkel **und** neben Papier (hell im Umkreis 2 px). Ein dunkler
    Tisch allein zaehlt so nicht, wohl aber Schrift auf einem Blattstueck, das der Zuschnitt abschnitte."""
    grau = _grau(bild)
    innen = Image.new("L", grau.size, 0)
    zeichne = ImageDraw.Draw(innen)
    zeichne.polygon([tuple(e) for e in ecken], fill=255)
    breite = max(round(min(grau.size) * rand * 2), 1)
    zeichne.line([*map(tuple, ecken), tuple(ecken[0])], fill=255, width=breite)
    dunkel = grau.point(lambda v: 255 if v < TINTE_GRAU else 0)
    papier = grau.point(lambda v: 255 if v >= HELL_GRAU else 0).filter(ImageFilter.MaxFilter(5))
    tinte = ImageChops.multiply(dunkel, papier)
    aussen = ImageChops.subtract(tinte, innen)
    return round(max(_je_kachel(aussen, FARBE_KACHEL), default=0))


def ziffern_verloren(alt: Image.Image, neu: Image.Image, umgebung: dict[str, str] | None = None) -> dict[str, int]:
    """Zuschnitt: keine Zahl darf verloren gehen oder sich aendern (alt ⊆ neu). Mehr gelesene Zahlen sind erlaubt,
    weil das entzerrte Blatt besser lesbar ist als das Foto (die Perspektive vertauscht keine Symbole). -1: tesseract
    lief nicht (gilt als verloren)."""
    za, zn = lies_zahlen(alt, umgebung), lies_zahlen(neu, umgebung)
    if za is None or zn is None:
        return {"ziffern_verloren": -1, "ziffern_alt": -1, "ziffern_neu": -1}
    return {"ziffern_verloren": sum((za - zn).values()), "ziffern_alt": sum(za.values()),
            "ziffern_neu": sum(zn.values())}


# --- Randband (V7) -------------------------------------------------------------------------------------------------

RAND_DUNKEL = 0.9                     # Zeile/Spalte zu >= 90 % dunkel
RAND_MAX = 0.05                       # hoechstens 5 % der Breite bzw. Hoehe
RAND_HELL_MAX = 6                     # so viele helle px in einer 32-px-Kachel des Bandes heissen Inhalt


def _band(grau: Image.Image, seite: str) -> int:
    w, h = grau.size
    grenze = int((w if seite in ("links", "rechts") else h) * RAND_MAX)
    n = 0
    for i in range(grenze + 1):
        if seite == "links":
            streifen = grau.crop((i, 0, i + 1, h))
        elif seite == "rechts":
            streifen = grau.crop((w - 1 - i, 0, w - i, h))
        elif seite == "oben":
            streifen = grau.crop((0, i, w, i + 1))
        else:
            streifen = grau.crop((0, h - 1 - i, w, h - i))
        dunkel = streifen.point(lambda v: 255 if v < TINTE_GRAU else 0).histogram()[255]
        if dunkel < RAND_DUNKEL * (h if seite in ("links", "rechts") else w):
            break
        n = i + 1
    return 0 if n > grenze else n


def _hell_im_band(grau: Image.Image, kasten: tuple[int, int, int, int]) -> bool:
    band = grau.crop(kasten).point(lambda v: 255 if v >= TINTE_GRAU else 0)
    return any(v >= RAND_HELL_MAX for v in _je_kachel(band, FARBE_KACHEL))


def randband(bild: Image.Image) -> dict[str, int]:
    """Schwarzer Scannerrand je Seite in px (links, oben, rechts, unten): ein vom Rand her zusammenhaengendes Band
    aus Zeilen bzw. Spalten, die zu >= 90 % dunkel sind, hoechstens 5 %. Liegt im Band helle Struktur (Text im Rand,
    Tintenabgleich invertiert), bleibt diese Seite des Randes (0)."""
    grau = _grau(bild)
    w, h = grau.size
    ergebnis = {}
    for seite in ("links", "oben", "rechts", "unten"):
        n = _band(grau, seite)
        if n:
            kasten = {"links": (0, 0, n, h), "rechts": (w - n, 0, w, h), "oben": (0, 0, w, n),
                      "unten": (0, h - n, w, h)}[seite]
            if _hell_im_band(grau, kasten):
                n = 0
        ergebnis[seite] = n
    return ergebnis
