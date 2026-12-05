"""PDF verbessern (Plan 03-02g, nach 03-SOLL 6 seit 03-05k): gescannte PDFs der Ablage dauerhaft verbessern.

Vorgabe ist 03-SOLL 6 (gilt bei Widerspruch). Massstab (2026-11-29): «sichtbar gleich oder besser»; «mach was
immer sinnvoll ist, um das Maximum aus dem PDF zu holen». Grundlage `03-PDF-RECHERCHE.md` (Abschnitt 10, V2, V4, V5,
V7). Seit 03-05q aendern Zuschnitt von Fotos, Begradigen, Verkleinern von Fotoseiten und einheitliche Seiten auch
Pixel bzw. Geometrie; jede so veraenderte Seite besteht die geometrische Pruefung aus V4 (`ablage_bildpruefung`),
sonst bleibt die Fassung davor (am Ende das Original). Seit 03-05l wird die beste Lesung eingebettet (Tesseract oder
Apple Vision). Seit 03-05r: Metadaten, Archivfassung PDF/A-2b (nur mit veraPDF) und `schon_ocr` wird gebaut.

Was geschieht je Datei (alles im Arbeitsbereich der Wurzel, unter der Wurzel entsteht nichts Halbes):

0. Auswahl: nur benannte Dateien (Stufe `benennen` sicher oder unsicher im Register, oder Nutzer-Name). Verbessern ist
   die letzte Stufe je Themenordner, nach Benennen und Einordnen; die neue sha256 verknuepft die `beziehung` verbessert.
1. Vorpruefung (`qpdf --is-encrypted`, dann pypdf im Unterprozess, V2/V5 Prio 1-3): `verschluesselt`; `geschuetzt`
   (Signatur ueber `SigFlags`, Signaturfelder auch in `Kids`, `/Perms`, Rueckfall `/ByteRange`; Formular, `/XFA`,
   `/NeedsRendering`); `anhang` (eingebettete Dateien, auch als Datei-Anhang-Annotation); sichtbarer Text →
   `digital` bzw. `gemischt`; vorhandene OCR in einem Form-XObject → `schon_ocr`; nur ganzseitige Bilder (und
   leere Seiten) → `scan`; sonst `unklar`. Gebaut werden `scan` und seit 05r `schon_ocr` (`BAUBAR`): die alte
   unsichtbare Schicht (Messung 05l: nur 13 % sauber) wird durch die beste Lesung ersetzt (`--redo-ocr` entfernt in
   ocrmypdf 17.14 auch Text in Form-XObjects, der Vision-Weg `ohne_alte_schicht` ebenso), ersetzt nur, wenn keine
   Seite schlechter liest (5, `waehle_lesung`). Sichtbarer Text macht das Dokument `digital`/`gemischt`: nie gebaut.
   `digital`, `gemischt` bekommen mit Feldern aus dem Register nur die Metadaten (7); alles andere bleibt byte-gleich.
2. Drehung aus der besten Lesung je Seite: Vision-Lage aus `aufbereiten`, sonst eine frische Vision-Lesung
   (`vision_neu`), sonst tesseract (`tesseract_lage`: Woerter in vier Lagen, OSD darf nicht klar widersprechen).
   `/Rotate` wird je Seite selbst gesetzt (pypdf), Bilddaten unberuehrt; nur eine wirklich unbestimmte Seite bleibt
   (`drehung_offen`, zaehlt Seiten). Gegen die Vision-Lage gilt ein OSD-Widerspruch nur im Protokoll
   (`osd_widerspruch`). Seiten ohne Vision-Lage oder ohne `blatt` liest Vision gezielt neu (`neulesung`, eigener
   Schluessel, die alte `.vision.json` bleibt; `vision_neu_gelesen`).
2a. Zuschnitt (03-05q): Fotos auf das Blatt zuschneiden und entzerren, nur bei sicheren Vision-Ecken (`blatt`,
   Konfidenz >= 0,9, innerhalb der Seite), je Seite geprueft (keine Tinte ausserhalb, keine Zahl verloren).
2b. Begradigen (03-05q) ab 0,5 Grad (`schraeglagen`, gemessen vor dem Bau), nur wenn jede Seite eine reine Bildseite
   ist: `ocrmypdf --force-ocr --deskew`; geometrisch geprueft (V4), sonst die vorsichtige Fassung aus 3.
3. Ein Lauf `ocrmypdf --redo-ocr -l deu+fra --output-type pdf -O1` (ohne eigene Drehung): unsichtbare Textschicht,
   verlustfreie Optimierung (jbig2enc generisch). Danach `qpdf --object-streams=generate --recompress-flate`, nur
   wenn kleiner. ocrmypdf-Meldungen ins Protokoll.
3a. Verkleinern (03-05q): nur Fotos (alle Bilder JPEG, eine Seite ueber 1 MB) `ocrmypdf --skip-text -O2
   --jpeg-quality 85`, nur wenn Ziffernprobe, Tinte, Farbe und Text je Seite nicht schlechter sind
   (`verkleinern_verworfen`).
3b. Einheitliche Seiten (03-05q, V7): Seitengroesse ueber Form-XObject ohne Neurastern (Faktor 0,94-1,06),
   hochkant, Scannerrand ueber die CropBox (`vereinheitliche_seiten`).
3c. Beste Lesung (03-05l, 03-SOLL 6, B18): zwei Kandidaten. Tesseract ist die Fassung aus 3 bzw. 2b (bei Fotos,
   `ist_foto`, mit `--tesseract-thresholding sauvola`: nur fuer die Lesung, nie ins PDF). Vision liest dieselbe beste
   Seite (die Eingabe, bei Begradigen die begradigte) im Arbeitsbereich neu; seine Woerter liegen als unsichtbarer
   Text ueber dem unveraenderten Bild (`vision_kandidat`, `werkzeuge/textschicht_ocrmypdf.py` im Python der
   ocrmypdf-Umgebung). Beide bestehen die Pruefung aus 5; `waehle_lesung` nimmt die bessere Lesung, bei Gleichstand
   Tesseract, nie eine mit einer Seite unter dem Original. Ohne Voraussetzung nur Tesseract
   (`vision_nicht_verfuegbar`). Eine begradigte Fassung darf bis `GROESSE_KLAR_FAKTOR` wachsen, wenn sie klar besser
   liest als die vorsichtige Fassung (`klar_besser`).
4. Leerseiten (B20): immer nach strenger Regel erkannt (gerade Seite, kaum Tinte, kein Fleck ueber 2 mm, kein Wort) und
   als Ereignis `markierung` (art leerseite) festgehalten; entfernt nur mit `--leerseiten`.
5. Dreifache Pruefung (B19), in dieser Reihenfolge: Seitenzahl; Drehung wie gesetzt; Struktur je Merkmal (Anhaenge,
   Annotationen samt Link-Ziel, Lesezeichen, PageLabels, OutputIntent-ICC, AcroForm, `/Perms`, `/Encrypt`);
   `qpdf --check` der neuen Fassung (3 → `qpdf_warnung`, sonst ≠ 0 → `qpdf_fehler`); Bild: «visuell gleichwertig bei
   `GLEICHWERTIG_DPI`» je Seite mit Ghostscript und pdftoppm als Gegenprobe; Text je Seite nicht schlechter
   (`lokal_qualitaet`), dann das Gesamturteil; Groesse; Nutzen. Eine Seite oder Eigenschaft schlechter → das
   Original bleibt.
5a. Metadaten und Archivfassung (03-05r, `archivfassung`): auf der gewaehlten Fassung Title (Name nach Schema),
   Author (Absender), Subject (Art, Titel), Keywords (Absender, Art, Jahr, Steuerjahre) in Info und XMP synchron
   (`setze_metadaten`, pikepdf); dann PDF/A-2b (`pdfa_fassung`): ocrmypdf ohne OCR, `--pdfa-backend auto`; nur wenn
   veraPDF 2b bestaetigt, die Bilddaten byte-gleich sind (sonst pixelgleich oder V4 gruen), Text je Seite und Struktur
   gleich bleiben; sonst normales PDF mit Grund (`pdfa_verworfen_<grund>`). Ohne veraPDF kein Versuch.
6. Ersetzt wird nur ueber `ablage_anwenden.anwenden` (Vorschlag der Art `verbessern`, je Datei eine Gruppe): vorher
   das Original als sha256-gepruefte, unveraenderliche Kopie nach `originale/<sha256>.pdf` (05j, das Protokoll nennt
   sie), Original nach `<Archiv>/verbessert/<alter Pfad>`, neue Fassung (Kopie `erzeugt/<sha256>.pdf`, 0400) an den
   alten Pfad. Journal, Ereignisse, Rueckweg ueber die Ruecksetz-Engine (05i). Nichts wird geloescht.

Am Ende jedes Befehls die Messzeile (nur Zahlen): `Verbessern: dokumente=… ersetzt=… sauber=a→b mittel=c→d
schlecht=e→f gedreht=… groesse_vorher=… groesse_nachher=… begradigt=… zugeschnitten=… verkleinert=…
gemischte_groessen=a→b gemischte_ausrichtung=a→b dpi_min=… verworfen_<grund>=… (feste Liste) lesung_vision=…
lesung_tesseract=… lesung_original=… metadaten=… pdfa=… schon_ocr_gebaut=… schon_ocr_ersetzt=… schon_ocr_belassen=…
osd_widerspruch=… ohne_zweiten_renderer=…
pdfa_verworfen_<grund>=… behalten_<grund>=…`.

7. Nur Metadaten (03-05r, `nur_metadaten`): digitale und gemischte PDFs mit Feldern, eine verworfene Fassung mit
   Feldern, und die neueste Version eines schon verbesserten Dokuments, deren Metadaten nicht mehr zum Namen oder zu
   den Feldern passen (Namenskorrektur vom Nutzer; `auswahl` liest dafuer nur die Metadaten). Keine Lesung, kein
   ocrmypdf; geprueft wird, dass Seiteninhalt und Bilddaten byte-gleich bleiben.

Neu bewertet (03-05q, Recherche Abschnitt 10 und V2-V7), je Punkt mit Grund:
- `--force-ocr`: nur, wenn jede Seite eine reine Bildseite ist und begradigt wird (es rastert alle Seiten neu und
  ersetzte echten Vektortext durch Pixel); nie fuer digitale PDFs.
- `--deskew`: an, ab 0,5 Grad, je Seite geometrisch geprueft (V4); `--redo-ocr` vertraegt es nicht (V2).
- `--clean-final`, `--clean`, Kontrast, Hintergrund: nie; das ocrmypdf-Cookbook warnt, es entferne Farbfotos und
  hinterlasse Artefakte (V2 h); `--remove-background` ist in ocrmypdf 17 ohnehin abgeschaltet.
- `-O3` und verlustbehaftetes JBIG2: nie; Symbolersetzung kann Ziffern vertauschen (Xerox 2013), und die
  Ziffernprobe deckt nicht jede Seite sicher ab (Stempel, Kleingedrucktes).
- `-O2`: nur fuer Fotoseiten (s. 3a); eine PNG-Seite schliesst es aus, sonst quantisierte pngquant sie.
- MRC: nie; verlustbehaftet, Farbstempel-Risiko, kein Baustein ohne AGPL-Werkzeug (Abschnitt 3 und 9).
- Downsampling unter 300 dpi: nie (Kleingedrucktes); Hochrechnen auch nicht (keine neue Information, groesser).
- Farbreduktion, Farbe vereinheitlichen: nie (roter Stempel «bezahlt», Leuchtstift, Abschnitt 8).
- Leerseiten: nur markieren (05k), entfernt nur mit `--leerseiten`.
- Anhaenge, signierte, verschluesselte, Formular-PDFs: nie angefasst (05k).
- PDF/A-2b und Metadaten: seit 05r (oben 5a und 7); PDF/A nie ohne veraPDF (`brew install verapdf`).

Befehle (im eigenen Terminal, nie in einer Claude-Sitzung auf echten Daten):

    python ablage_verbessern.py messen-verbessern "$ABLAGE" --ordner REL [--anzahl N] [--leerseiten]
    python ablage_verbessern.py verbessern "$ABLAGE" --ordner REL [--sicherung PFAD] [--anzahl N] [--leerseiten]
    python ablage_benennen.py zurueck "$ABLAGE" --datei REL   (eine Datei, Ruecksetz-Engine 03-05i)
    python ablage_benennen.py zurueck JOURNAL           (ganzer Lauf)

Der eigene Datei-Rueckweg aus 03-02g (`zurueck`, Gruppenart `verbessern_zurueck`) entfaellt seit 03-05i: dieselbe
Wirkung (Original zurueck, neue Fassung nach `<Archiv>/verbessert-zurueck/`) hat die Ruecksetz-Engine
(`ablage_zurueck`).

`messen-verbessern` ersetzt und markiert nichts: es baut und prueft im Arbeitsbereich und schreibt
`verbessern-probe.html` mit vorher/nachher je Seite und den drei Befunden. Am Bildschirm stehen nur Zahlen.

Die Art `verbessern` steht fest in `ablage_anwenden` (Plan 03-05a); ein Vorschlag der Art
`verbessern` laeuft darum auch ueber `ablage_benennen.py anwenden`. Dort sind `verbessern` und `messen-verbessern` auch
als Befehle erreichbar.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageOps

import ablage_anwenden as aa
import ablage_bildpruefung as bp
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_schicht as sc
import ablage_umzug as um
import lokal_aufbereiten as auf
import lokal_leser as ll
import lokal_qualitaet as lq
import lokal_text as lt

Abbruch = af.Abbruch
ART = "verbessern"
# 03-05m F-0: Logikversion der Stufe verbessern im Durchlauf (Teil ihrer Revision). Eine fachliche Aenderung am
# Verbessern erhoeht sie; der naechste Durchlauf prueft die Dokumente dann erneut (schon verbesserte nur auf neue
# Metadaten). Bestaetigungen haengen am Dokument, nicht an der Version, und bleiben.
LOGIK_VERBESSERN = 2
ORDNER = "verbessern"                 # im Arbeitsbereich: bau-*, probe-*, pruefung/
WERKZEUGE = ("ocrmypdf", "qpdf", "gs", "tesseract")
INSTALLATION = "brew install ocrmypdf qpdf ghostscript jbig2enc tesseract tesseract-lang"
SPRACHEN = "deu+fra"
# «visuell gleichwertig bei N dpi» (SOLL 6, B19): so fein wird je Seite verglichen; kleinere Aenderungen als ~0,2 mm
# fallen durchs Raster (02g-SUMMARY Abw. 3). Hiess bis 03-05k `PRUEF_DPI`.
GLEICHWERTIG_DPI = 150
PIXEL_TOLERANZ = 1                    # Graustufen je Kanal (Rundung des Renderers)
GROESSE_FAKTOR_OCR = 1.5              # groesser nur, wenn die Textschicht besser wurde, und hoechstens so viel
# Begradigen u. a. (03-05q): die Fassung darf so viel groesser werden (Versuch V2 h: Deskew +27 %); darueber nur bei
# klar besserer Lesung (05l), sonst bleibt die Fassung davor (Grund `groesse`).
GROESSE_MAX_FAKTOR = 1.5
# 03-05l: eine begradigte Fassung mit klar besserer Lesung als die vorsichtige Fassung darf bis hierher wachsen.
GROESSE_KLAR_FAKTOR = 3.0
KLAR_GUETE = 0.5                      # «klar besser»: eine Seite im Urteil hoeher oder je Seite so viel mehr Guete
BAND_GUETE = auf.BESSER_UM            # je Seite: so nah beieinander gilt als Gleichstand (dann Tesseract)
MEHR_TEXT = 1.15                      # bei Gleichstand gewinnt deutlich mehr Text
WENIG_TEXT = 0.8                      # weniger als so viel Text der anderen Lesung verliert immer
OHNE_WORT = -10.0                     # Guete einer Seite ohne Wort (wie `lokal_qualitaet.guete` ohne Masse)
HILFSSKRIPT = Path(__file__).resolve().parent / "werkzeuge" / "textschicht_ocrmypdf.py"
ZEIT_LESUNG_S = 600
# Drehung ohne Vision-Lage (03-05l): Woerter je Lage und tesseract-OSD
LAGE_WOERTER = 8                      # so viele sichere Woerter muss die beste Lage haben
OSD_WIDERSPRUCH = 2.0                 # ab dieser Konfidenz verhindert eine andere OSD-Lage die Drehung
OSD_ALLEIN = 14.0                     # ab dieser Konfidenz gilt OSD auch ohne Woerter (ocrmypdf-Vorgabe)
NEULESUNG = "neulesung-v2"            # Schluessel der Neulesung einer Originalseite (Vision, 03-05l)
ERSPARNIS_MIN = 0.01                  # so viel kleiner gilt allein als Nutzen
SCAN_ABDECKUNG = 0.85                 # Anteil der Seite, den ein Bild decken muss
LEER_TINTE_MAX = 0.0005               # 0,05 % dunkle Pixel nach Randbeschnitt
LEER_FLECK_MM = 2.0                   # alle dunklen Pixel in einem Kasten von hoechstens 2 mm
LEER_RAND = 0.03
LEER_GRAU = 128
ZEIT_OCR_S = 1800
ZEIT_ANALYSE_S = 120
ZEIT_RENDERN_S = 600
PROBE_SEITEN = 3
PROBE_DPI = 40
URTEIL_RANG = {"defekt": 0, "keine": 1, "schlecht": 2, "brauchbar": 3, "sauber": 4}
SCHEMA_PRUEFUNG = "ablage-verbessern-pruefung-v1"
_SCHEMA_NAME = re.compile(r"-(?:\d{8}|[A-Za-z]+-\d{4})$")
_WORT = re.compile(r"\w{2,}")
GRUENDE = ("verschluesselt", "geschuetzt", "anhang", "schon_ocr", "digital", "gemischt", "unklar", "veraendert",
           "bau_fehler", "seiten", "drehung", "struktur", "qpdf_warnung", "qpdf_fehler", "pixel",
           "text_seite_schlechter", "text_schlechter", "groesser", "ohne_nutzen",
           # 03-05q, geometrische Pruefung (V4) und Groesse pixelveraendernder Schritte
           *bp.GRUENDE, "groesse")
# Verworfene pixelveraendernde Schritte (Zeile `Verbessern:`); die Datei faellt dann auf die Fassung davor zurueck.
LESUNGEN = (*ll.namen(), "original")        # 03-05s: aus der Leserliste, Zeile `Verbessern:` gleich
VERWORFEN = ("tinte_fehlt", "tinte_neu", "farbe", "ziffern", "ausrichtung", "groesse", "tinte_ausserhalb")
FORMAT_TOLERANZ = 0.02                # Seiten bis 2 % verschieden gelten als gleich gross
QPDF_GUT, QPDF_WARNUNG = 0, 3         # `qpdf --check`: 0 gut, 3 Warnungen, sonst (2) Fehler


class _BauFehler(Exception):
    pass


# --- Werkzeuge -----------------------------------------------------------------------------------------------------

def fehlende_werkzeuge() -> list[str]:
    """Die fehlenden Werkzeuge aus `WERKZEUGE` (03-05m: Stufe 6 im Durchlauf laesst dann jedes Dokument, wie es ist)."""
    return [name for name in WERKZEUGE if shutil.which(name) is None]


def pruefe_werkzeuge() -> None:
    for name in fehlende_werkzeuge():
        raise Abbruch(f"Werkzeug fehlt: {name}; installieren mit: {INSTALLATION}")


def _version(befehl: list[str]) -> str:
    try:
        lauf = subprocess.run(befehl, stdin=subprocess.DEVNULL, capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return "?"
    return (lauf.stdout or lauf.stderr).decode("utf-8", errors="replace").strip().splitlines()[0][:80] \
        if (lauf.stdout or lauf.stderr) else "?"


def werkzeugstand() -> dict[str, str]:
    """Versionen der Werkzeuge und Stand dieses Moduls (seit 03-05a auch Teil des Codestands der Ereignisse)."""
    return {"ocrmypdf": _version(["ocrmypdf", "--version"]), "qpdf": _version(["qpdf", "--version"]),
            "gs": _version(["gs", "--version"]), "tesseract": _version(["tesseract", "--version"]),
            "ocrmypdf_api": "ja" if ocrmypdf_python() else "nein",       # interne API der Vision-Schicht (B-2)
            "modul": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12], "codestand": ae.codestand()}


def _umgebung(ordner: Path) -> dict[str, str]:
    """TMPDIR als realpath im Bauordner: Werkzeuge schreiben nur dort (und tesseract findet die Dateien). Mit
    gewaehltem Modellordner (03-05t) dazu `TESSDATA_PREFIX`: ocrmypdf und tesseract lesen mit demselben Modell wie
    die Aufbereitung."""
    tmp = Path(os.path.realpath(ordner)) / "tmp"
    af.lege_arbeitsordner_an(tmp, eltern=False)
    return ll.tesseract_umgebung({**os.environ, "TMPDIR": str(tmp)})


# --- Analyse (Unterprozess) ----------------------------------------------------------------------------------------

_ANALYSE = r"""
import hashlib, json, sys
from pypdf import PdfReader
from pypdf.generic import ArrayObject, ContentStream, DictionaryObject, IndirectObject, StreamObject

def mal(m, n):
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return [a*A + b*C, a*B + b*D, c*A + d*C, c*B + d*D, e*A + f*C + E, e*B + f*D + F]

def obj(x):
    return x.get_object() if x is not None else None

def felder_durch(liste, tiefe=0):
    for f in liste or []:
        f = obj(f)
        if f is None or tiefe > 50:
            continue
        yield f
        yield from felder_durch(f.get("/Kids"), tiefe + 1)

def namensbaum(knoten, tiefe=0):
    knoten = obj(knoten)
    if knoten is None or tiefe > 50:
        return
    paare = knoten.get("/Names") or []
    for i in range(1, len(paare), 2):
        yield obj(paare[i])
    for kind in knoten.get("/Kids") or []:
        yield from namensbaum(kind, tiefe + 1)

def sha(daten):
    return hashlib.sha256(daten).hexdigest()

def datei_sha(spec):
    spec = obj(spec)
    ef = obj(spec.get("/EF")) if spec is not None else None
    strom = obj(ef.get("/F") or ef.get("/UF")) if ef is not None else None
    return sha(strom.get_data()) if strom is not None else "ohne_daten"

def gliederung(knoten, tiefe=0):
    n, titel = 0, []
    knoten = obj(knoten)
    while knoten is not None and tiefe < 10000:
        n += 1
        titel.append(str(knoten.get("/Title", "")))
        kn, kt = gliederung(knoten.get("/First"), tiefe + 1)
        n, titel = n + kn, titel + kt
        knoten = obj(knoten.get("/Next"))
        tiefe += 1
    return n, titel

with open(sys.argv[1], "rb") as f:
    roh = f.read()
r = PdfReader(sys.argv[1])
aus = {"verschluesselt": bool(r.is_encrypted), "signiert": b"/ByteRange" in roh, "formular": False, "seiten": [],
       "eof": roh.count(b"%%EOF"), "linearisiert": b"/Linearized" in roh[:1024]}
if r.is_encrypted:
    print(json.dumps(aus)); sys.exit(0)

SEITE = {}
for i, s in enumerate(r.pages):
    if s.indirect_reference is not None:
        SEITE[s.indirect_reference.idnum] = i + 1
WEG = {"/Parent", "/P", "/Prev", "/Next", "/First", "/Last"}

def fest(x, tiefe=0, gesehen=()):
    # Vergleichbare Form ohne Objektnummern (sie aendern sich beim Neuschreiben); Seiten als Nummer.
    if tiefe > 12:
        return "tief"
    if isinstance(x, IndirectObject):
        if x.idnum in SEITE:
            return "seite:%d" % SEITE[x.idnum]
        if x.idnum in gesehen:
            return "zyklus"
        return fest(x.get_object(), tiefe + 1, gesehen + (x.idnum,))
    if isinstance(x, StreamObject):
        return "strom:" + sha(x.get_data())
    if isinstance(x, DictionaryObject):
        return {str(k): fest(v, tiefe + 1, gesehen) for k, v in sorted(x.items()) if str(k) not in WEG}
    if isinstance(x, ArrayObject):
        return [fest(v, tiefe + 1, gesehen) for v in x]
    return str(x)

def fest_sha(x):
    return sha(json.dumps(fest(x), sort_keys=True, ensure_ascii=True).encode("ascii")) if x is not None else None

def ziel(a):
    aktion = obj(a.get("/A"))
    if aktion is not None and aktion.get("/URI") is not None:
        return "uri:" + str(aktion.get("/URI"))
    dest = a.get("/Dest")
    if dest is None and aktion is not None:
        dest = aktion.get("/D")
    return "" if dest is None else "dest:" + json.dumps(fest(dest), sort_keys=True, ensure_ascii=True)

wurzel = r.trailer["/Root"]
if wurzel.get("/Perms") is not None:
    aus["signiert"] = True
if wurzel.get("/NeedsRendering"):
    aus["formular"] = True
form = obj(wurzel.get("/AcroForm"))
if form is not None:
    if int(form.get("/SigFlags", 0) or 0):
        aus["signiert"] = True
    if form.get("/XFA") is not None or len(form.get("/Fields") or []):
        aus["formular"] = True
    for f in felder_durch(form.get("/Fields")):
        if f.get("/FT") == "/Sig":
            aus["signiert"] = True
namen = obj(wurzel.get("/Names"))
anhaenge = [datei_sha(s) for s in namensbaum(namen.get("/EmbeddedFiles"))] if namen is not None else []
anzahl, titel = gliederung(obj(wurzel.get("/Outlines")).get("/First")) if wurzel.get("/Outlines") else (0, [])
absichten = obj(wurzel.get("/OutputIntents")) or []
profile = []
for a in absichten:
    a = obj(a)
    p = obj(a.get("/DestOutputProfile")) if a is not None else None
    profile.append([str(a.get("/S")) if a is not None else "", sha(p.get_data()) if p is not None else ""])
aus["struktur"] = {"anhaenge": anhaenge, "lesezeichen": anzahl,
                   "lesezeichen_sha": sha("\0".join(titel).encode("utf-8", "replace")),
                   "seitenbeschriftung": fest_sha(wurzel.get("/PageLabels")),
                   "ausgabeabsichten": sorted(profile),
                   "formular": None if form is None else len(form.get("/Fields") or []),
                   "perms": fest_sha(wurzel.get("/Perms")), "annotationen": []}

def durchlaufe(inhalt, res, ctm, zustand, tiefe):
    # Ein Inhaltsstrom; Form-XObjects einmal hinabsteigen (V5 Prio 3), tiefer = fremd.
    xo = obj(res.get("/XObject")) if res is not None else None
    xo = xo or {}
    tr, stapel = 0, []
    for ops, op in ContentStream(inhalt, r).operations:
        if op == b"q":
            stapel.append((ctm, tr))
        elif op == b"Q" and stapel:
            ctm, tr = stapel.pop()
        elif op == b"cm":
            ctm = mal([float(x) for x in ops], ctm)
        elif op == b"Tr":
            tr = int(ops[0])
        elif op in (b"Tj", b"TJ", b"'", b'"'):
            if tr in (3, 7):
                zustand["unsichtbar"] += 1
                if tiefe:
                    zustand["form_text"] = True
            else:
                zustand["sichtbar"] += 1
        elif op == b"Do":
            o = obj(xo.get(ops[0]))
            if o is not None and o.get("/Subtype") == "/Image":
                zustand["bild"] += abs(ctm[0] * ctm[3] - ctm[1] * ctm[2]) / zustand["flaeche"]
                # effektive Aufloesung (03-05q): Pixel je Zoll der gezeichneten Breite und Hoehe, die kleinere
                breite, hoehe = (ctm[0] ** 2 + ctm[1] ** 2) ** 0.5, (ctm[2] ** 2 + ctm[3] ** 2) ** 0.5
                zustand["bilder"] += 1
                if o.get("/ImageMask") or int(o.get("/BitsPerComponent") or 8) == 1:
                    zustand["ein_bit"] += 1
                filter_ = o.get("/Filter")
                filter_ = [str(f) for f in filter_] if isinstance(filter_, list) else [str(filter_)]
                if "/DCTDecode" in filter_:
                    zustand["jpeg_bilder"] += 1
                    zustand["jpeg_bytes"] += len(o._data or b"")
                if breite and hoehe and o.get("/Width") and o.get("/Height"):
                    dpi = min(float(o["/Width"]) * 72 / breite, float(o["/Height"]) * 72 / hoehe)
                    zustand["dpi"] = dpi if zustand["dpi"] is None else min(zustand["dpi"], dpi)
            elif o is not None and o.get("/Subtype") == "/Form" and tiefe == 0:
                zustand["form"] = True
                m = [float(x) for x in (o.get("/Matrix") or [1, 0, 0, 1, 0, 0])]
                durchlaufe(o, obj(o.get("/Resources")) or res, mal(m, ctm), zustand, tiefe + 1)
            elif o is not None:
                zustand["fremd"] = True
        elif op in (b"BI", b"sh"):
            zustand["fremd"] = True

for seite in r.pages:
    annots = [obj(a) for a in (obj(seite.get("/Annots")) or [])]
    aus["struktur"]["annotationen"].append(sorted(str(a.get("/Subtype")) + "|" + ziel(a)
                                                  for a in annots if a is not None))
    anzahl_annots = sum(a is not None for a in annots)
    for a in annots:
        if a is not None and a.get("/Subtype") == "/FileAttachment":
            aus["struktur"]["anhaenge"].append(datei_sha(a.get("/FS")))
    box = seite.mediabox
    zustand = {"sichtbar": 0, "unsichtbar": 0, "bild": 0.0, "fremd": False, "form": False, "form_text": False,
               "dpi": None, "bilder": 0, "jpeg_bilder": 0, "jpeg_bytes": 0, "ein_bit": 0,
               "flaeche": abs(float(box.width) * float(box.height)) or 1.0}
    inhalt = seite.get_contents()
    if inhalt is not None:
        durchlaufe(inhalt, obj(seite.get("/Resources")), [1, 0, 0, 1, 0, 0], zustand, 0)
    zustand.pop("flaeche")
    zustand["bild"] = round(zustand["bild"], 4)
    zustand["dpi"] = None if zustand["dpi"] is None else round(zustand["dpi"], 1)
    zustand["drehung"] = int(seite.get("/Rotate", 0) or 0) % 360
    zustand["breite"], zustand["hoehe"] = round(abs(float(box.width)), 2), round(abs(float(box.height)), 2)
    zustand["annotationen"] = anzahl_annots
    aus["seiten"].append(zustand)
aus["struktur"]["anhaenge"].sort()
print(json.dumps(aus))
"""

_NORMAL = r"""
import json, sys
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, NumberObject
drehung = json.loads(sys.argv[3])
w = PdfWriter(clone_from=PdfReader(sys.argv[1]))
for s, d in zip(w.pages, drehung, strict=True):
    s[NameObject("/Rotate")] = NumberObject(d)
w.write(sys.argv[2])
"""

_ZUSCHNITT = r"""
import io, json, sys, zlib
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ArrayObject, DecodedStreamObject, FloatObject, NameObject, NumberObject, StreamObject)
plan = {int(k): v for k, v in json.loads(sys.argv[3]).items()}
w = PdfWriter(clone_from=PdfReader(sys.argv[1]))
for nr, eintrag in plan.items():
    seite = w.pages[nr - 1]
    xo = seite["/Resources"].get_object()["/XObject"].get_object()
    (name,) = [k for k in xo if xo[k].get_object().get("/Subtype") == "/Image"]
    alt = xo[name].get_object()
    (bild_alt,) = seite.images
    bild = bild_alt.image
    bild = bild.convert("L" if bild.mode in ("1", "L", "LA") else "RGB")
    ecken = [(u * bild.width, (1 - v) * bild.height) for u, v in eintrag["ecken"]]
    breite, hoehe = eintrag["breite"], eintrag["hoehe"]
    koeff = eintrag["koeff"]
    neu = bild.transform((breite, hoehe), Image.PERSPECTIVE, koeff, resample=Image.BICUBIC,
                         fillcolor=255 if bild.mode == "L" else (255, 255, 255))
    strom = StreamObject()
    filter_ = alt.get("/Filter")
    if "/DCTDecode" in (list(filter_) if isinstance(filter_, ArrayObject) else [filter_]):
        puffer = io.BytesIO()
        neu.save(puffer, "JPEG", quality=95)        # ein Foto bleibt JPEG
        strom._data, art = puffer.getvalue(), "/DCTDecode"
    else:
        strom._data, art = zlib.compress(neu.tobytes(), 9), "/FlateDecode"
    strom.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Image"),
                  NameObject("/Width"): NumberObject(breite), NameObject("/Height"): NumberObject(hoehe),
                  NameObject("/ColorSpace"): NameObject("/DeviceGray" if neu.mode == "L" else "/DeviceRGB"),
                  NameObject("/BitsPerComponent"): NumberObject(8), NameObject("/Filter"): NameObject(art)})
    xo[NameObject(name)] = w._add_object(strom)
    dpi = eintrag["dpi"]
    b, h = breite * 72 / dpi, hoehe * 72 / dpi
    kasten = ArrayObject([FloatObject(0), FloatObject(0), FloatObject(b), FloatObject(h)])
    for k in ("/MediaBox", "/CropBox", "/TrimBox", "/BleedBox", "/ArtBox"):
        if k in seite:
            del seite[k]
    seite[NameObject("/MediaBox")] = kasten
    inhalt = DecodedStreamObject()
    inhalt.set_data(f"q {b:.4f} 0 0 {h:.4f} 0 0 cm {name} Do Q".encode("ascii"))
    seite.replace_contents(inhalt)
w.write(sys.argv[2])
print("{}")
"""

_TEXTE = r"""
import json, sys
from pypdf import PdfReader
print(json.dumps([s.extract_text() or "" for s in PdfReader(sys.argv[1]).pages]))
"""


def _unterprozess(skript: str, *argumente: Any, zeit: int = ZEIT_ANALYSE_S) -> Any:
    """Fremde PDFs nur in einem isolierten Unterprozess lesen; stderr wird verworfen."""
    try:
        lauf = subprocess.run([sys.executable, "-I", "-c", skript, *map(str, argumente)], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=zeit, check=False)
        return json.loads(lauf.stdout) if lauf.returncode == 0 and lauf.stdout.strip() else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def analysiere(pdf: Path) -> dict[str, Any] | None:
    return _unterprozess(_ANALYSE, Path(pdf).resolve())


def klasse(a: dict[str, Any] | None) -> str:
    """Vorpruefung (SOLL 6): `scan` und (seit 05r) `schon_ocr` werden gebaut. Nie angefasst: verschluesselt,
    geschuetzt (signiert, `/Perms`, Formular, XFA, `/NeedsRendering`), `anhang` (eingebettete Dateien im Namensbaum
    oder als Datei-Anhang-Annotation, z. B. eSteuerauszug).
    """
    if not a or not isinstance(a.get("seiten"), list):
        return "unklar"
    if a["verschluesselt"]:
        return "verschluesselt"
    if a["signiert"] or a["formular"]:
        return "geschuetzt"
    if (a.get("struktur") or {}).get("anhaenge"):
        return "anhang"
    seiten = a["seiten"]
    if not seiten or any(s["fremd"] for s in seiten):
        return "unklar"
    voll = [s["bild"] >= SCAN_ABDECKUNG for s in seiten]
    if any(s["sichtbar"] for s in seiten):
        return "gemischt" if any(voll) else "digital"
    wie_scan = any(voll) and all(v or s["bild"] == 0 for v, s in zip(voll, seiten, strict=True))
    if any(s.get("form") for s in seiten):
        # Form-XObject (V5 Prio 3): vorhandene OCR darin heisst `schon_ocr`; seit 05r gebaut wie ein Scan (ocrmypdf
        # 17.14 `--redo-ocr` entfernt unsichtbaren Text auch in Form-XObjects, `_graft.py`). Sonst unklar, nie gebaut.
        return "schon_ocr" if wie_scan and any(s.get("form_text") for s in seiten) else "unklar"
    return "scan" if wie_scan else "unklar"


def angezeigt(s: dict[str, Any]) -> tuple[float, float]:
    """Angezeigte Breite und Hoehe einer Seite in pt (MediaBox, `/Rotate` angewandt)."""
    b, h = float(s.get("breite") or 0), float(s.get("hoehe") or 0)
    return (h, b) if s.get("drehung") in (90, 270) else (b, h)


def gemischte_groessen(a: dict[str, Any] | None) -> bool:
    """Haben die Seiten verschiedene Groesse (mehr als 2 %), gleich wie sie ausgerichtet sind? (V7, Messgroesse;
    03-05m Diagnose Referenzlauf 3: getrennt von der Ausrichtung, eine gedrehte Querseite ist keine andere Groesse)"""
    seiten = [_normiert(*angezeigt(s)) for s in (a or {}).get("seiten") or [] if s.get("breite")]
    if len(seiten) < 2:
        return False
    k0, l0 = seiten[0]
    return any(abs(k - k0) > FORMAT_TOLERANZ * k0 or abs(lang - l0) > FORMAT_TOLERANZ * l0 for k, lang in seiten[1:])


def gemischte_ausrichtung(a: dict[str, Any] | None) -> bool:
    """Stehen Seiten hochkant und andere quer (angezeigt, `/Rotate` angewandt; fast quadratische zaehlen nicht)?
    Erwartet bei einer echten Querseite in einem Hochkant-Dokument (05q: sie bleibt quer)."""
    lagen = set()
    for s in (a or {}).get("seiten") or []:
        if s.get("breite"):
            b, h = angezeigt(s)
            if abs(b - h) > FORMAT_TOLERANZ * max(b, h):
                lagen.add(b > h)
    return len(lagen) > 1


def ist_foto(a: dict[str, Any] | None) -> bool:
    """Fotoscan (03-05l, B-5): jedes Bild ist JPEG mit mehr als 1 Bit je Komponente. Nur dafuer liest Tesseract mit
    Sauvola (nur fuer die Lesung, nie ins PDF)."""
    seiten = [s for s in (a or {}).get("seiten") or [] if s.get("bilder")]
    return bool(seiten) and all(s["jpeg_bilder"] == s["bilder"] and not s.get("ein_bit") for s in seiten)


def dpi_min(a: dict[str, Any] | None) -> float | None:
    werte = [s["dpi"] for s in (a or {}).get("seiten") or [] if s.get("dpi")]
    return min(werte) if werte else None


def texte(pdf: Path) -> list[str]:
    return _unterprozess(_TEXTE, Path(pdf).resolve()) or []


def urteil(pdf: Path) -> str:
    """Urteil der eingebetteten Textschicht wie `ablage_benennen.urteil_textschicht` (Wortqualitaet aus Phase 02)."""
    lesung = lt.lies_textebene(pdf)
    if lesung.unlesbar or lesung.fehler:
        return "defekt"
    if lesung.qualitaet == "keine":
        return "keine"
    return lq.urteile(lq.masse(lesung.textebene, None)).urteil


# --- Bauen ---------------------------------------------------------------------------------------------------------

def _lauf(befehl: list[str], ordner: Path, zeit: int) -> subprocess.CompletedProcess:
    return subprocess.run(befehl, stdin=subprocess.DEVNULL, capture_output=True, timeout=zeit, check=False,
                          env=_umgebung(ordner))


MELDUNGEN = "ocrmypdf-meldungen.json"


def _merke_meldungen(stderr: bytes, bau: Path) -> None:
    """Warnungen von ocrmypdf (z. B. «Too few characters») fuer das Protokoll; Pfade des Bauordners entfernt."""
    zeilen = [z.replace(str(bau), "<bau>").replace(os.path.realpath(bau), "<bau>")[:200]
              for z in stderr.decode("utf-8", errors="replace").splitlines() if z.strip()]
    (bau / MELDUNGEN).write_text(json.dumps(zeilen[:20], ensure_ascii=True), encoding="ascii")


def meldungen(bau: Path) -> list[str]:
    try:
        return list(json.loads((bau / MELDUNGEN).read_text(encoding="ascii")))
    except (OSError, ValueError, TypeError):
        return []


def optimiere(pdf: Path, bau: Path) -> Path:
    """Verlustfrei mit qpdf, nur wenn kleiner (fuer beide Lesungen gleich)."""
    klein = bau / "qpdf.pdf"
    try:
        lauf = _lauf(["qpdf", "--object-streams=generate", "--recompress-flate", "--compression-level=9",
                      str(pdf), str(klein)], bau, ZEIT_RENDERN_S)
    except (OSError, subprocess.TimeoutExpired):
        return pdf
    if lauf.returncode in (0, 3) and klein.is_file() and klein.stat().st_size < pdf.stat().st_size:
        return klein
    return pdf


def baue(pdf: Path, bau: Path, titel: str | None, begradigen: bool = False, sauvola: bool = False) -> Path:
    """ocrmypdf (Textschicht, -O1, ohne eigene Drehung: die setzt `drehe` vorher aus der Vision-Lage), dann qpdf, nur
    wenn kleiner. Liefert die neue Fassung im Bauordner.

    `begradigen` (03-05q): `--force-ocr --deskew` statt `--redo-ocr`. `--redo-ocr` vertraegt `--deskew` nicht (V2,
    Exit 1); `--force-ocr` rastert jede Seite neu und ist darum nur erlaubt, wenn jede Seite eine reine Bildseite
    ist (`plane_begradigen`), nie fuer digitale PDFs. Jede Seite besteht danach die geometrische Pruefung (V4).

    `sauvola` (03-05l, nur Fotos, `ist_foto`): tesseract binarisiert oertlich. Sauvola nur fuer die Lesung, nie ins
    PDF: das Bild bleibt, wie es ist.
    """
    ocr = bau / "ocr.pdf"
    modus = ["--force-ocr", "--deskew"] if begradigen else ["--redo-ocr"]
    befehl = ["ocrmypdf", "-q", *modus, "-l", SPRACHEN, "--output-type", "pdf", "-O1"]
    if sauvola:
        befehl += ["--tesseract-thresholding", "sauvola"]
    if titel:
        befehl += ["--title", titel]
    try:
        lauf = _lauf([*befehl, str(pdf), str(ocr)], bau, ZEIT_OCR_S)
    except (OSError, subprocess.TimeoutExpired):
        raise _BauFehler from None
    _merke_meldungen(lauf.stderr, bau)
    if lauf.returncode != 0 or not ocr.is_file():
        raise _BauFehler
    return optimiere(ocr, bau)


def rendere(pdf: Path, ziel: Path, dpi: int, grau: bool = False, bis: int | None = None) -> list[Path]:
    af.lege_arbeitsordner_an(ziel)
    befehl = ["gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", f"-sDEVICE={'pnggray' if grau else 'png16m'}",
              f"-r{dpi}", *([f"-dLastPage={bis}"] if bis else []), f"-sOutputFile={ziel}/s%05d.png",
              str(Path(pdf).resolve())]
    try:
        lauf = _lauf(befehl, ziel, ZEIT_RENDERN_S)
    except (OSError, subprocess.TimeoutExpired):
        raise _BauFehler from None
    if lauf.returncode != 0:
        raise _BauFehler
    return sorted(ziel.glob("s*.png"))


def rendere_zweit(pdf: Path, ziel: Path, dpi: int) -> list[Path] | None:
    """Zweiter Renderer (pdftoppm, Poppler) als Gegenprobe der Bildpruefung (V5 Prio 3); None, wenn er fehlt."""
    if shutil.which("pdftoppm") is None:
        return None
    af.lege_arbeitsordner_an(ziel)
    try:
        lauf = _lauf(["pdftoppm", "-r", str(dpi), "-png", str(Path(pdf).resolve()), str(ziel / "s")], ziel,
                     ZEIT_RENDERN_S)
    except (OSError, subprocess.TimeoutExpired):
        raise _BauFehler from None
    if lauf.returncode != 0:
        raise _BauFehler
    return sorted(ziel.glob("s-*.png"), key=lambda d: int(d.stem.rsplit("-", 1)[1]))


_OSD = re.compile(r"Rotate:\s*(\d+).*?Orientation confidence:\s*([\d.]+)", re.S)


def osd(bild: Path, bau: Path) -> dict[str, Any] | None:
    """Lage nach tesseract (`--psm 0`): Drehung im Uhrzeigersinn und Konfidenz. Nur Protokoll; es gilt die Vision-Lage
    aus `aufbereiten` (V5 Prio 1)."""
    try:
        lauf = _lauf(["tesseract", str(bild), "stdout", "--psm", "0"], bau, ZEIT_ANALYSE_S)
    except (OSError, subprocess.TimeoutExpired):
        return None
    treffer = _OSD.search(lauf.stdout.decode("utf-8", errors="replace"))
    return {"drehung": int(treffer[1]) % 360, "konfidenz": float(treffer[2])} if treffer else None


def ist_leer(bild: Image.Image, text: str, nr: int, gesamt: int, dpi: int = GLEICHWERTIG_DPI) -> bool:
    """Strenge Regel: gerade Seite bei >= 2 Seiten, kein Wort, kaum Tinte, alle dunklen Pixel in <= 2 mm."""
    if gesamt < 2 or nr % 2 or _WORT.search(text or ""):
        return False
    grau = bild.convert("L")
    rx, ry = int(grau.width * LEER_RAND), int(grau.height * LEER_RAND)
    innen = grau.crop((rx, ry, grau.width - rx, grau.height - ry))
    maske = innen.point(lambda v: 255 if v < LEER_GRAU else 0)
    dunkel = maske.histogram()[255]
    if dunkel >= LEER_TINTE_MAX * innen.width * innen.height:
        return False
    kasten = maske.getbbox()
    if kasten is None:
        return True
    mm = 25.4 / dpi
    return (kasten[2] - kasten[0]) * mm <= LEER_FLECK_MM and (kasten[3] - kasten[1]) * mm <= LEER_FLECK_MM


def leerseiten(pdf: Path, bau: Path) -> list[int]:
    """Nummern (1-basiert) der Seiten, die nach der strengen Regel leer sind."""
    bilder = rendere(pdf, bau / "leer", GLEICHWERTIG_DPI, grau=True)
    seitentexte = texte(pdf)
    if len(seitentexte) != len(bilder):
        return []
    leer = []
    for nr, (datei, text) in enumerate(zip(bilder, seitentexte, strict=True), start=1):
        with Image.open(datei) as bild:
            if ist_leer(bild, text, nr, len(bilder)):
                leer.append(nr)
    return leer


def entferne(pdf: Path, seiten: list[int], gesamt: int, bau: Path) -> Path:
    bleibt = [str(n) for n in range(1, gesamt + 1) if n not in seiten]
    ziel = bau / "ohne-leer.pdf"
    lauf = _lauf(["qpdf", "--empty", "--pages", str(pdf), ",".join(bleibt), "--", str(ziel)], bau, ZEIT_RENDERN_S)
    if lauf.returncode not in (0, 3) or not ziel.is_file():
        raise _BauFehler
    return ziel


# --- Pruefen -------------------------------------------------------------------------------------------------------

def _max_abweichung(a: Path, b: Path) -> int:
    with Image.open(a) as x, Image.open(b) as y:
        if x.size != y.size:
            return 255
        extreme = ImageChops.difference(x.convert("RGB"), y.convert("RGB")).getextrema()
        return max(hoch for _tief, hoch in extreme)


STRUKTUR_MERKMALE = (("anhaenge", "anhaenge"), ("lesezeichen", "lesezeichen"), ("lesezeichen_sha", "lesezeichen"),
                     ("seitenbeschriftung", "seitenbeschriftung"), ("ausgabeabsichten", "ausgabeabsichten"),
                     ("formular", "formular"), ("perms", "perms"))


def struktur_abweichungen(a_alt: dict[str, Any], a_neu: dict[str, Any] | None, entfernt: list[int]) -> list[str]:
    """Was die Pixelpruefung nicht sieht (V5 Prio 1), je Merkmal: Anhaenge (SHA-256, auch Annotationen), Annotationen
    je Seite (Art und Link-Ziel), Lesezeichen, PageLabels, OutputIntent-ICC, `/AcroForm`, `/Perms`, `/Encrypt`.
    Entfernte Leerseiten muessen ohne Annotation sein. Leer heisst: nichts veraendert.
    """
    if not a_neu:
        return ["unlesbar"]
    if bool(a_neu.get("verschluesselt")) != bool(a_alt.get("verschluesselt")):
        return ["encrypt"]
    alt, neu = a_alt.get("struktur"), a_neu.get("struktur")
    if not isinstance(alt, dict) or not isinstance(neu, dict):
        return ["unlesbar"]
    abweichungen = []
    annot_alt = alt["annotationen"]
    bleibt = [a for n, a in enumerate(annot_alt, 1) if n not in entfernt]
    if any(annot_alt[n - 1] for n in entfernt if n <= len(annot_alt)) or bleibt != neu["annotationen"]:
        abweichungen.append("annotationen")
    for schluessel, merkmal in STRUKTUR_MERKMALE:
        if alt.get(schluessel) != neu.get(schluessel) and merkmal not in abweichungen:
            abweichungen.append(merkmal)
    if a_neu.get("signiert") and not a_alt.get("signiert") and "perms" not in abweichungen:
        abweichungen.append("signatur")
    return abweichungen


def struktur_gleich(a_alt: dict[str, Any], a_neu: dict[str, Any] | None, entfernt: list[int]) -> bool:
    return not struktur_abweichungen(a_alt, a_neu, entfernt)


def updates(a: dict[str, Any]) -> int:
    """Inkrementelle Updates (V2 e): Anzahl `%%EOF` - (2 wenn linearisiert, sonst 1). Nur protokolliert: beim
    Neuschreiben gehen sie verloren, das Original liegt unter `originale/`."""
    return max(int(a.get("eof") or 0) - (2 if a.get("linearisiert") else 1), 0)


def qpdf_check(pdf: Path, bau: Path) -> int:
    """`qpdf --check` (Struktur der Datei): 0 gut, 3 Warnungen, 2 Fehler. Laeuft es nicht, gilt es als Fehler."""
    try:
        return _lauf(["qpdf", "--check", str(pdf)], bau, ZEIT_ANALYSE_S).returncode
    except (OSError, subprocess.TimeoutExpired):
        return 2


def seiten_urteil(text: str) -> str:
    """Urteil der Textschicht einer Seite (`lokal_qualitaet`): keine (kein Wort), schlecht, brauchbar, sauber."""
    if not _WORT.search(text or ""):
        return "keine"
    return lq.urteile(lq.masse(text, None)).urteil


def text_je_seite(alt: Path, neu: Path, entfernt: list[int] = ()) -> list[dict[str, Any]]:
    """Textschicht alt und neu je verbliebener Seite; `schlechter`, wenn das Urteil der neuen Seite tiefer liegt
    (Toleranz 0, V-3). Ist eine Seite nicht lesbar, gilt sie als schlechter.
    """
    texte_alt, texte_neu = texte(alt), texte(neu)
    bleibt = [i for i in range(len(texte_alt)) if i + 1 not in entfernt]
    befund = []
    for j, i in enumerate(bleibt):
        u_alt = seiten_urteil(texte_alt[i])
        u_neu = seiten_urteil(texte_neu[j]) if j < len(texte_neu) else "defekt"
        befund.append({"seite": i + 1, "alt": u_alt, "neu": u_neu,
                       "schlechter": URTEIL_RANG.get(u_neu, 0) < URTEIL_RANG.get(u_alt, 0)})
    if not texte_alt or len(texte_neu) != len(bleibt):
        befund.append({"seite": 0, "alt": "?", "neu": "?", "schlechter": True})
    return befund


def pruefe_fassung(alt: Path, neu: Path, a_alt: dict[str, Any], entfernt: list[int], bau: Path,
                   soll: list[int] | None = None, geometrisch: list[dict[str, Any]] | None = None,
                   vorlage: Path | None = None, groesse_max: float = GROESSE_MAX_FAKTOR,
                   alt_schlecht: bool = False) -> tuple[str | None, dict[str, Any]]:
    """(Grund oder None, Protokoll). None heisst: die neue Fassung darf das Original ersetzen.

    Dreifache Pruefung (SOLL 6, B19) in dieser Reihenfolge: Seiten, Drehung, Struktur, `qpdf --check`, Bild (visuell
    gleichwertig bei `GLEICHWERTIG_DPI` je Seite), Text je Seite, Gesamturteil, Groesse, Nutzen. `soll`: erwartete
    Drehung je verbliebener Seite (None: nur ganze Vierteldrehungen).

    `geometrisch` (03-05q): die Werte je Seite der geometrischen Pruefung (V4) eines pixelveraendernden Schritts, der
    sie schon bestanden hat; dann entfaellt der Pixelvergleich (er waere sinnlos), die Groesse darf bis
    `GROESSE_MAX_FAKTOR` wachsen, und der Schritt selbst zaehlt als Nutzen. `vorlage`: die Fassung nach einem
    gepruften pixelveraendernden Schritt (Zuschnitt), gegen die das Bild pixelgleich sein muss; sonst das Original.
    """
    a_neu = analysiere(neu)
    seiten_alt = len(a_alt["seiten"])
    bleibt = [i for i in range(seiten_alt) if i + 1 not in entfernt]
    p: dict[str, Any] = {"seiten_alt": seiten_alt, "entfernt": entfernt, "groesse_alt": alt.stat().st_size,
                         "groesse_neu": neu.stat().st_size, "dpi": GLEICHWERTIG_DPI, "updates_alt": updates(a_alt)}
    if not a_neu or not isinstance(a_neu.get("seiten"), list):
        return "seiten", p
    p["seiten_neu"] = len(a_neu["seiten"])
    p["groessen_alt"], p["groessen_neu"] = gemischte_groessen(a_alt), gemischte_groessen(a_neu)
    p["ausrichtung_alt"], p["ausrichtung_neu"] = gemischte_ausrichtung(a_alt), gemischte_ausrichtung(a_neu)
    if p["seiten_neu"] != len(bleibt):
        return "seiten", p
    p["drehungen"] = [s["drehung"] for s in a_neu["seiten"]]
    alt_drehung = [a_alt["seiten"][i]["drehung"] for i in bleibt]
    if any(d % 90 for d in p["drehungen"]) or (soll is not None and p["drehungen"] != soll):
        return "drehung", p
    p["gedreht"] = [(n - a) % 360 for n, a in zip(p["drehungen"], alt_drehung, strict=True)]
    p["struktur_abweichung"] = struktur_abweichungen(a_alt, a_neu, entfernt)
    if p["struktur_abweichung"]:
        return "struktur", p
    p["qpdf_alt"] = qpdf_check(alt, bau)              # nur zur Information
    p["qpdf_neu"] = qpdf_check(neu, bau)
    if p["qpdf_neu"] == QPDF_WARNUNG:
        return "qpdf_warnung", p
    if p["qpdf_neu"] != QPDF_GUT:
        return "qpdf_fehler", p
    if geometrisch is not None:
        p["dpi"] = bp.PRUEF_DPI
        p["geometrisch"] = [g for g in geometrisch if g["seite"] not in entfernt]
        p["seiten"] = [{"seite": g["seite"], "dpi": bp.PRUEF_DPI, "geometrisch": True, "gleichwertig": True}
                       for g in p["geometrisch"]]
        p["osd"] = []
        return _pruefe_text_und_groesse(alt, neu, entfernt, p, True, groesse_max, alt_schlecht)
    normal = bau / "normal.pdf"
    if vorlage is not None:
        normal = neu                      # die Vorlage traegt die gesetzte Drehung schon
    elif _unterprozess(_NORMAL, neu.resolve(), normal.resolve(), json.dumps(alt_drehung),
                       zeit=ZEIT_RENDERN_S) is None and not normal.is_file():
        return "seiten", p
    try:
        bilder_alt = rendere(vorlage or alt, bau / "pruef-alt", GLEICHWERTIG_DPI)
        bilder_neu = rendere(normal, bau / "pruef-neu", GLEICHWERTIG_DPI)
    except _BauFehler:
        return "pixel", p
    if len(bilder_alt) != seiten_alt or len(bilder_neu) != len(bleibt):
        return "seiten", p
    p["pixel_je_seite"] = [_max_abweichung(bilder_alt[i], b) for i, b in zip(bleibt, bilder_neu, strict=True)]
    p["pixel_max"] = max(p["pixel_je_seite"], default=0)
    p["seiten"] = [{"seite": i + 1, "dpi": GLEICHWERTIG_DPI, "max_abweichung": w, "gleichwertig": w <= PIXEL_TOLERANZ}
                   for i, w in zip(bleibt, p["pixel_je_seite"], strict=True)]
    p["osd"] = []                         # nur Information: es gilt die Vision-Lage (V5 Prio 1)
    for j, i in enumerate(bleibt):
        lage = osd(bilder_alt[i], bau)
        eintrag = {"seite": i + 1, **(lage or {})}
        if lage:
            eintrag["widerspruch"] = (alt_drehung[j] + lage["drehung"]) % 360 != p["drehungen"][j]
        p["osd"].append(eintrag)
    zweit_alt = rendere_zweit(vorlage or alt, bau / "pruef2-alt", GLEICHWERTIG_DPI)
    zweit_neu = rendere_zweit(normal, bau / "pruef2-neu", GLEICHWERTIG_DPI) if zweit_alt is not None else None
    p["zweiter_renderer"] = zweit_alt is not None and zweit_neu is not None
    if p["zweiter_renderer"]:
        if len(zweit_alt) != seiten_alt or len(zweit_neu) != len(bleibt):
            return "seiten", p
        for s, i, b in zip(p["seiten"], bleibt, zweit_neu, strict=True):
            s["max_abweichung_pdftoppm"] = _max_abweichung(zweit_alt[i], b)
            s["gleichwertig"] = s["gleichwertig"] and s["max_abweichung_pdftoppm"] <= PIXEL_TOLERANZ
    if not all(s["gleichwertig"] for s in p["seiten"]):
        return "pixel", p
    return _pruefe_text_und_groesse(alt, neu, entfernt, p, vorlage is not None, groesse_max, alt_schlecht)


def _pruefe_text_und_groesse(alt: Path, neu: Path, entfernt: list[int], p: dict[str, Any],
                             veraendert: bool, groesse_max: float,
                             alt_schlecht: bool = False) -> tuple[str | None, dict[str, Any]]:
    """Text je Seite, Gesamturteil, Groesse, Nutzen. `veraendert`: ein gepruefter pixelveraendernder Schritt.
    `alt_schlecht` (Plan B): die alte Schicht ist unvollstaendig oder falsch; ihr Urteil haelt die neue nicht auf, und
    die neue Schicht ist selbst der Nutzen (Groesse bis `GROESSE_FAKTOR_OCR`)."""
    p["text_je_seite"] = text_je_seite(alt, neu, entfernt)
    if not alt_schlecht and any(t["schlechter"] for t in p["text_je_seite"]):
        return "text_seite_schlechter", p
    p["urteil_alt"], p["urteil_neu"] = urteil(alt), urteil(neu)
    rang_alt, rang_neu = URTEIL_RANG.get(p["urteil_alt"], 0), URTEIL_RANG.get(p["urteil_neu"], 0)
    if alt_schlecht:
        if p["groesse_neu"] > p["groesse_alt"] * max(groesse_max if veraendert else GROESSE_FAKTOR_OCR, 1.0):
            return "groesse" if veraendert else "groesser", p
        return None, p
    if rang_neu < rang_alt:
        return "text_schlechter", p
    besser = rang_neu > rang_alt
    if not besser:                        # gleiches Urteil, aber klar mehr oder besser gelesen (03-05l)
        bleibt = [m for m in lesemasse(alt) if m["seite"] not in entfernt]
        besser = besser_gelesen(lesemasse(neu, [m["seite"] for m in bleibt]), bleibt)
    if veraendert:
        if p["groesse_neu"] > p["groesse_alt"] * groesse_max:
            return "groesse", p
        return None, p
    if p["groesse_neu"] > p["groesse_alt"] and not (besser and
                                                    p["groesse_neu"] <= p["groesse_alt"] * GROESSE_FAKTOR_OCR):
        return "groesser", p
    kleiner = p["groesse_neu"] <= p["groesse_alt"] * (1 - ERSPARNIS_MIN)
    if not (any(p["gedreht"]) or besser or kleiner or entfernt):
        return "ohne_nutzen", p
    return None, p


# --- Je Datei ------------------------------------------------------------------------------------------------------

def verschluesselt(pdf: Path, bau: Path) -> bool:
    """`qpdf --is-encrypted`: Exit 0 heisst verschluesselt (auch nur mit Besitzerpasswort, das ocrmypdf still
    entfernen wuerde). Im Zweifel gilt die Datei als verschluesselt.
    """
    try:
        return _lauf(["qpdf", "--is-encrypted", str(pdf)], bau, ZEIT_ANALYSE_S).returncode != 2
    except (OSError, subprocess.TimeoutExpired):
        return True


def erwartete_drehung(stand: dict[str, Any] | None, nr: int, alt: int) -> int | None:
    """/Rotate aus der Vision-Lage, die `aufbereiten` fuer Seite `nr` fand (Drehung dort gegen den Uhrzeigersinn, auf
    das Seitenbild mit dem alten /Rotate), sonst None. Eine Lage aus einer anderen Lesung gilt nicht (V5 Prio 1).
    """
    for s in (stand or {}).get("seiten") or []:
        if s.get("nr") == nr and s.get("lesung") == "vision" and isinstance(s.get("drehung"), int):
            return (alt + 360 - s["drehung"]) % 360
    return None


def vision_lage(stand: dict[str, Any] | None, a_alt: dict[str, Any],
                weitere: dict[int, tuple[int, str]] | None = None) -> tuple[list[int], list[str]]:
    """(Soll-/Rotate je Seite, Quelle je Seite: vision | vision_neu | tesseract | offen).

    Zuerst die Vision-Lage aus `aufbereiten`, sonst `weitere` (Seitennummer -> (Drehung gegen den Uhrzeigersinn wie
    in `aufbereiten`, Quelle)) aus der besten Lesung, die `ergaenze_lage` fand. Sonst ist die Lage unbestimmt und die
    Seite bleibt, wie sie ist."""
    soll, quelle = [], []
    for nr, s in enumerate(a_alt["seiten"], start=1):
        wert = erwartete_drehung(stand, nr, s["drehung"])
        woher = "vision"
        if wert is None and nr in (weitere or {}):
            drehung, woher = weitere[nr]
            wert = (s["drehung"] + 360 - drehung) % 360
        soll.append(s["drehung"] if wert is None else wert)
        quelle.append("offen" if wert is None else woher)
    return soll, quelle


def tesseract_lage(bild: Image.Image, bau: Path) -> int | None:
    """Drehung (gegen den Uhrzeigersinn) der angezeigten Seite nach tesseract, None, wenn unbestimmt.

    Alle vier Lagen werden gelesen; die beste gilt nur mit `LAGE_WOERTER` sicheren Woertern und klarem Vorsprung
    (wie `lokal_aufbereiten.finde_lage`) und solange tesseract-OSD ihr nicht mit `OSD_WIDERSPRUCH` widerspricht.
    Ohne klare Woerter gilt OSD allein erst ab `OSD_ALLEIN`."""
    grau = auf.verbessere(ImageOps.grayscale(bild.convert("RGB")))
    try:
        lesungen = {grad: auf.lies_bild(grau.rotate(grad, expand=True) if grad else grau)
                    for grad in (0, 90, 180, 270)}
    except (auf.WerkzeugFehler, OSError, subprocess.TimeoutExpired):
        return None
    reihe = sorted(lesungen, key=lambda grad: -lesungen[grad].wertung)
    beste, zweite = lesungen[reihe[0]], lesungen[reihe[1]]
    klar = beste.sicher >= LAGE_WOERTER and beste.wertung >= max(zweite.wertung * 1.3, zweite.wertung + 3)
    datei = bau / "lage.png"
    grau.save(datei)
    lage = osd(datei, bau)               # Drehung im Uhrzeigersinn, die die Seite aufrichtet
    if klar:
        if lage and lage["konfidenz"] >= OSD_WIDERSPRUCH and (360 - lage["drehung"]) % 360 != reihe[0]:
            return None
        return reihe[0]
    if lage and lage["konfidenz"] >= OSD_ALLEIN:
        return (360 - lage["drehung"]) % 360
    return None


def ergaenze_lage(kopie: Path, a_alt: dict[str, Any], stand: dict[str, Any] | None, neulesung: dict[int, Path],
                  bau: Path) -> dict[int, tuple[int, str]]:
    """Fuer Seiten ohne Vision-Lage aus `aufbereiten` (03-05l): die beste Lesung dieser Seite, zuerst die frische
    Vision-Lesung (Neulesung), dann tesseract auf dem gerenderten Original."""
    offen = [nr for nr, s in enumerate(a_alt["seiten"], start=1) if erwartete_drehung(stand, nr, s["drehung"]) is None]
    aus: dict[int, tuple[int, str]] = {}
    for nr in offen:
        lesung = auf.lese_vision(neulesung[nr]) if nr in neulesung else None
        if lesung is not None and lesung.ocr.sicher >= auf.WENIG_AB:
            aus[nr] = (lesung.drehung, "vision_neu")
    rest = [nr for nr in offen if nr not in aus]
    if not rest:
        return aus
    ordner = bau / "lage"
    af.lege_arbeitsordner_an(ordner)
    try:
        bilder = auf.rendere(kopie, ordner, bis=max(rest))
    except (auf.WerkzeugFehler, OSError, subprocess.TimeoutExpired):
        return aus
    for nr in rest:
        if nr <= len(bilder):
            with Image.open(bilder[nr - 1]) as bild:
                grad = tesseract_lage(bild, ordner)
            if grad is not None:
                aus[nr] = (grad, "tesseract")
    return aus


def drehe(pdf: Path, a_alt: dict[str, Any], soll: list[int], bau: Path) -> Path:
    """`/Rotate` je Seite setzen (pypdf); Bilddaten und Inhalt bleiben, nur die Anzeige dreht. Ohne Aenderung: `pdf`."""
    if soll == [s["drehung"] for s in a_alt["seiten"]]:
        return pdf
    ziel = bau / "gedreht.pdf"
    if _unterprozess(_NORMAL, pdf.resolve(), ziel.resolve(), json.dumps(soll), zeit=ZEIT_RENDERN_S) is None \
            and not ziel.is_file():
        raise _BauFehler
    return ziel


# --- Pixelveraendernde Schritte (03-05q) ---------------------------------------------------------------------------

def schraeglagen(pdf: Path, bau: Path) -> list[float]:
    """Schraeglage je Seite in Grad (`ablage_bildpruefung.schraeglage` auf dem 150-dpi-Rendering, Drehung angewandt).
    ocrmypdf `--deskew` selbst kennt keine Schwelle; darum wird vor dem Bau gemessen."""
    werte = []
    for datei in rendere(pdf, bau / "schraeg", GLEICHWERTIG_DPI, grau=True):
        with Image.open(datei) as bild:
            werte.append(bp.schraeglage(bild))
    return werte


def plane_begradigen(a_alt: dict[str, Any], schraeg: list[float]) -> str | None:
    """None heisst: begradigen. Sonst der Grund: `unter_schwelle` (jede Seite unter 0,5 Grad), `gemischt` (nicht
    jede Seite ist eine reine Bildseite: `--force-ocr` gilt fuer das ganze Dokument und rasterte sie neu)."""
    if not schraeg or max(abs(w) for w in schraeg) < bp.SCHRAEG_MIN:
        return "unter_schwelle"
    if len(schraeg) != len(a_alt["seiten"]) or not all(s["bild"] >= SCAN_ABDECKUNG and not s["sichtbar"]
                                                         for s in a_alt["seiten"]):
        return "gemischt"
    return None


def pruefe_bild_geometrisch(vorher: Path, nachher: Path, bau: Path,
                            start: list[dict[str, float]] | None = None, winkelsuche: bool = True,
                            dpi: list[float | None] | None = None,
                            mit_ziffern: bool = True) -> tuple[str | None, list[dict[str, Any]]]:
    """Geometrische Pruefung je Seite (V4) bei 300 dpi: (erster roter Grund oder None, Werte je Seite).

    Verglichen wird die angezeigte Seite (Ghostscript wendet `/Rotate` an), `vorher` gegen `nachher`; eine Kette
    so gepruefter Schritte ist als Ganzes geprueft. Nur Zahlen im Ergebnis."""
    try:
        alt = rendere(vorher, bau / "geo-alt", bp.PRUEF_DPI)
        neu = rendere(nachher, bau / "geo-neu", bp.PRUEF_DPI)
    except _BauFehler:
        return "ausrichtung", []
    if len(alt) != len(neu):
        return "seiten", []
    werte, erster = [], None
    for nr, (a, n) in enumerate(zip(alt, neu, strict=True), start=1):
        with Image.open(a) as bild_a, Image.open(n) as bild_n:
            grund, w = bp.pruefe_geometrisch(bild_a.convert("RGB"), bild_n.convert("RGB"),
                                             (start or [None] * len(alt))[nr - 1], winkelsuche,
                                             mit_ziffern=mit_ziffern, umgebung=_umgebung(bau),
                                             r=bp.tinte_radius((dpi or [None] * len(alt))[nr - 1]))
        werte.append({"seite": nr, **w})
        erster = erster or grund
    return erster, werte


def begradige(eingang: Path, bau: Path, titel: str | None, soll: list[int], bauer: Callable[..., Path],
              dpi: list[float | None] | None = None, max_faktor: float = GROESSE_MAX_FAKTOR,
              **mehr: Any) -> tuple[Path | None, str | None, list[dict[str, Any]]]:
    """Begradigte Fassung bauen und pruefen: (Fassung oder None, Grund des Verwerfens, Werte je Seite).

    Verworfen (V4, Original bzw. die vorsichtige Fassung bleibt): Drehung nicht wie gesetzt, geometrisch rot oder
    mehr als `max_faktor` groesser (`bearbeite` laesst bis `GROESSE_KLAR_FAKTOR` zu und prueft dann die Lesung)."""
    ordner = bau / "begradigen"
    af.lege_arbeitsordner_an(ordner)
    kandidat = bauer(eingang, ordner, titel, begradigen=True, **mehr)
    a_neu = analysiere(kandidat)
    if not a_neu or [s["drehung"] for s in a_neu.get("seiten") or []] != soll:
        return None, "ausrichtung", []
    grund, werte = pruefe_bild_geometrisch(eingang, kandidat, ordner, dpi=dpi)
    if grund is None and kandidat.stat().st_size > eingang.stat().st_size * max_faktor:
        grund = "groesse"
    if grund is not None:
        return None, ("ausrichtung" if grund == "seiten" else grund), werte
    return kandidat, None, werte


FOTO_BYTES_MIN = 1_000_000            # Fotoseite: JPEG ueber 1 MB je Seite (Recherche Abschnitt 3 und 10)
JPEG_QUALITAET = 85


def soll_verkleinern(a: dict[str, Any]) -> bool:
    """`-O2 --jpeg-quality 85` nur fuer Fotos: jede Seite mit Bild hat nur JPEG-Bilder und mindestens eine Seite liegt
    ueber 1 MB. Eine PNG-/Flate-Seite schliesst das Dokument aus: `-O2` quantisierte sie mit pngquant (Farbreduktion,
    03-SOLL 6 «bewusst nicht»)."""
    seiten = a.get("seiten") or []
    if any(s.get("bilder", 0) != s.get("jpeg_bilder", 0) for s in seiten):
        return False
    return any(s.get("jpeg_bytes", 0) > FOTO_BYTES_MIN for s in seiten)


def verkleinere(pdf: Path, bau: Path) -> Path:
    """Nur die Optimierung, ohne neue Lesung: `ocrmypdf --skip-text -O2 --jpeg-quality 85` (kein Downsampling, kein
    `-O3`, kein JBIG2 verlustbehaftet)."""
    af.lege_arbeitsordner_an(bau)
    ziel = bau / "klein.pdf"
    befehl = ["ocrmypdf", "-q", "--skip-text", "-O2", "--jpeg-quality", str(JPEG_QUALITAET), "--output-type", "pdf",
              str(pdf), str(ziel)]
    try:
        lauf = _lauf(befehl, bau, ZEIT_OCR_S)
    except (OSError, subprocess.TimeoutExpired):
        raise _BauFehler from None
    if lauf.returncode != 0 or not ziel.is_file():
        raise _BauFehler
    return ziel


# --- Einheitliche Seiten (Task 5, V7) ------------------------------------------------------------------------------

FAKTOR_MIN, FAKTOR_MAX = 0.94, 1.06   # A4/Letter, Scanner-Uebermass; Legal auf A4 (0,835) bliebe 16 % kleiner


def _interpreter(probe: str) -> str | None:
    """Python der ocrmypdf-Umgebung (erste Zeile des Programms), wenn dort `probe` laeuft; sonst None. Deren Pakete
    werden nicht in `.venv` installiert (Regel: keine neuen Pakete), sondern dort im Unterprozess benutzt."""
    programm = shutil.which("ocrmypdf")
    if programm is None:
        return None
    try:
        zeile = Path(programm).read_bytes()[:300].split(b"\n", 1)[0]
    except OSError:
        return None
    if not zeile.startswith(b"#!"):
        return None
    python = zeile[2:].decode("utf-8", errors="replace").strip()
    try:
        lauf = subprocess.run([python, "-I", "-c", probe], stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=ZEIT_ANALYSE_S, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return python if lauf.returncode == 0 else None


def pikepdf_python() -> str | None:
    return _interpreter("import pikepdf")


_API_PROBE = ("import ocrmypdf, pikepdf\n"
              "from ocrmypdf.hocrtransform import HocrParser\n"
              "from ocrmypdf.fpdf_renderer import Fpdf2PdfRenderer\n"
              "from ocrmypdf.font import MultiFontManager\n")


def ocrmypdf_python() -> str | None:
    """Wie `pikepdf_python`, nur wenn auch die interne API fuer die Vision-Schicht da ist (B-2, B-4)."""
    return _interpreter(_API_PROBE)


_VEREINHEITLICHE = r"""
import json, sys
from pikepdf import Array, Dictionary, Page, Pdf, StreamDecodeLevel
plan = json.loads(sys.argv[3])
pdf = Pdf.open(sys.argv[1])
for i, e in enumerate(plan):
    if not e:
        continue
    seite = pdf.pages[i]
    x0, y0, x1, y1 = [float(v) for v in seite.mediabox]
    f, dx, dy = 1.0, 0.0, 0.0
    if e.get("skala"):
        f = float(e["skala"])
        tw, th = e["ziel"]
        # qpdf liefert den Inhalt des Form-XObjects erst beim Schreiben aus dem dann gueltigen /Contents nach
        # (gemessen: sonst zeichnet die Seite sich selbst, leer); darum die Bytes jetzt festhalten.
        quelle = Page(seite).as_form_xobject()
        form = pdf.make_stream(quelle.read_bytes())
        for k in ("/Type", "/Subtype", "/BBox", "/Matrix", "/Resources", "/Group"):
            if k in quelle:
                form[k] = quelle[k]
        form = pdf.make_indirect(form)
        dx, dy = (tw - f * (x1 - x0)) / 2 - f * x0, (th - f * (y1 - y0)) / 2 - f * y0
        seite.obj.Resources = Dictionary(XObject=Dictionary(Seite0=form))
        seite.obj.Contents = pdf.make_stream(f"q {f:.6f} 0 0 {f:.6f} {dx:.4f} {dy:.4f} cm /Seite0 Do Q".encode())
        for k in ("/CropBox", "/TrimBox", "/BleedBox", "/ArtBox"):
            if k in seite.obj:
                del seite.obj[k]
        seite.obj.MediaBox = Array([0, 0, tw, th])
    if e.get("rand"):
        l, o, r, u = e["rand"]
        seite.obj.CropBox = Array([dx + f * (x0 + l), dy + f * (y0 + u), dx + f * (x1 - r), dy + f * (y1 - o)])
# ohne Dekodieren und Neukomprimieren: sonst schriebe qpdf z. B. ASCII85-Bilder als Flate neu (gemessen)
pdf.save(sys.argv[2], stream_decode_level=StreamDecodeLevel.none, compress_streams=False)
print("{}")
"""

_BILDER_SHA = r"""
import hashlib, json, sys
from pypdf import PdfReader
aus = []
def durch(res, tiefe=0):
    xo = (res or {}).get("/XObject") or {}
    for k in xo:
        o = xo[k].get_object()
        if o.get("/Subtype") == "/Image":
            aus.append(hashlib.sha256(o._data).hexdigest())
        elif o.get("/Subtype") == "/Form" and tiefe < 3 and o.get("/Resources") is not None:
            durch(o["/Resources"].get_object(), tiefe + 1)
for s in PdfReader(sys.argv[1]).pages:
    durch(s["/Resources"].get_object() if "/Resources" in s else None)
print(json.dumps(sorted(aus)))
"""


def _normiert(b: float, h: float) -> tuple[int, int]:
    return (round(min(b, h)), round(max(b, h)))


def plane_seiten(a: dict[str, Any], bilder150: list[Path]) -> list[dict[str, Any]]:
    """Je Seite: Skalierung auf die haeufigste Groesse (nur Faktor 0,94-1,06, Ausrichtung der Seite bleibt: sie
    kommt aus der Vision-Drehung, eine echte Querseite bleibt quer) und Scannerrand fuer die CropBox (nur ungedrehte
    Seiten, `ablage_bildpruefung.randband`). Werte in pt."""
    seiten = a["seiten"]
    groessen = [_normiert(*angezeigt(s)) for s in seiten]
    ziel = Counter(groessen).most_common(1)[0][0] if groessen else None
    plan = []
    for nr, (s, g) in enumerate(zip(seiten, groessen, strict=True), start=1):
        e: dict[str, Any] = {"seite": nr, "skala": None, "rand": None, "grund": None}
        b, h = angezeigt(s)
        anders = ziel and any(abs(x - z) > FORMAT_TOLERANZ * z for x, z in zip(g, ziel, strict=True))
        if anders:
            f = min(ziel[0] / g[0], ziel[1] / g[1])
            if not FAKTOR_MIN <= f <= FAKTOR_MAX:
                e["skala_ausserhalb"] = round(f, 4)
            elif s.get("annotationen"):
                e["grund"] = "annotationen"
            else:
                zb, zh = (ziel[1], ziel[0]) if b > h else ziel                 # angezeigt wie die Seite
                e["skala"] = round(f, 6)
                e["ziel"] = [zh, zb] if s["drehung"] in (90, 270) else [zb, zh]
        if s["drehung"] == 0 and nr <= len(bilder150):
            with Image.open(bilder150[nr - 1]) as bild:
                band = bp.randband(bild)
            if any(band.values()):
                k = 72 / GLEICHWERTIG_DPI
                e["rand"] = [round(band[x] * k, 2) for x in ("links", "oben", "rechts", "unten")]
        plan.append(e)
    return plan


def vereinheitliche_seiten(eingang: Path, bau: Path, a: dict[str, Any] | None) \
        -> tuple[Path | None, list[dict[str, Any]]]:
    """Seiten eines Dokuments einheitlich (2026-11-29: «das soll alles einheitlich und sauber sein», V7):
    Groesse ueber Form-XObject ohne Neurastern, Scannerrand ueber die CropBox. Keine Angleichung der Aufloesung, nie
    Farbe. Geprueft: Bilddaten byte-gleich (SHA vor = nach) und je Seite die geometrische Pruefung mit bekannter
    Skalierung (V4, ohne Winkelsuche). (Fassung oder None, Plan und Werte je Seite)."""
    if not a or not a.get("seiten"):
        return None, []
    ordner = bau / "einheitlich"
    af.lege_arbeitsordner_an(ordner)
    plan = plane_seiten(a, rendere(eingang, ordner / "r150", GLEICHWERTIG_DPI, grau=True))
    if not any(e["skala"] or e["rand"] for e in plan):
        return None, plan
    python = pikepdf_python()
    if python is None:
        for e in plan:
            e["grund"] = "ohne_pikepdf"
        return None, plan
    ziel, pruef = ordner / "einheitlich.pdf", ordner / "einheitlich-ohne-rand.pdf"
    # Ghostscript schneidet an der CropBox ab (gemessen: das Band wird weiss); geprueft wird darum dieselbe Fassung
    # ohne CropBox. Dass im Band nichts Helles liegt, sichert `randband`.
    for datei, schluessel in ((ziel, ("skala", "ziel", "rand")), (pruef, ("skala", "ziel"))):
        auftrag = [{k: e[k] for k in schluessel if e.get(k)} for e in plan]
        try:
            lauf = subprocess.run([python, "-I", "-c", _VEREINHEITLICHE, str(eingang.resolve()), str(datei.resolve()),
                                   json.dumps(auftrag)], stdin=subprocess.DEVNULL, capture_output=True,
                                  timeout=ZEIT_RENDERN_S, check=False, env=_umgebung(ordner))
        except (OSError, subprocess.TimeoutExpired):
            raise _BauFehler from None
        if lauf.returncode != 0 or not datei.is_file():
            raise _BauFehler
    if not (_unterprozess(_BILDER_SHA, eingang.resolve()) == _unterprozess(_BILDER_SHA, ziel.resolve())
            == _unterprozess(_BILDER_SHA, pruef.resolve())):
        for e in plan:
            e["grund"] = e["grund"] or "neugerastert"
        return None, plan
    start = [{"skala": 1 / e["skala"]} if e["skala"] else None for e in plan]
    grund, werte = pruefe_bild_geometrisch(eingang, pruef, ordner, start=start, winkelsuche=False,
                                           dpi=[s.get("dpi") for s in a["seiten"]], mit_ziffern=False)
    for e, w in zip(plan, werte, strict=False):
        e["pruefung"] = {k: w[k] for k in ("deckung", "tinte_fehlt_max", "tinte_neu_max", "farbe_max") if k in w}
        e["grund"] = e["grund"] or (w.get("rot") or [None])[0]
    if grund is not None:
        return None, plan
    return ziel, plan


# --- Vision im Bauordner (03-05l, B-1) ----------------------------------------------------------------------------

def vision_lesen(bereich: Path, bilder: list[Path]) -> bool:
    """Das Vision-Programm dieser Wurzel ueber `<bereich>/seiten` (nur diesen Ordner liest es), wie in
    `aufbereiten`. False: kein Programm oder es arbeitet nicht; nie ein Abbruch. Tests ersetzen diese Funktion."""
    try:
        programm = auf.vision_programm(auf.Optionen(arbeit=bereich))
        auf.Vision(programm).hole(bilder)
    except (auf.Angehalten, Abbruch, OSError):
        return False
    return True


def _schluessel(zweck: str, sha: str) -> str:
    """64 Hex wie eine sha256 (das Programm nimmt nur solche Namen), aber eigen: so liest es eine Seite erneut,
    ohne ein bestehendes Ergebnis von `aufbereiten` zu beruehren (es ueberschreibt nie)."""
    return hashlib.sha256(f"{zweck}:{sha}".encode()).hexdigest()


def lese_seiten(pdf: Path, schluessel: str, nummern: list[int], bereich: Path, bau: Path,
                behalten: bool) -> tuple[dict[int, Path], int] | None:
    """Die Seiten `nummern` mit Vision lesen: gerendert wie in `aufbereiten` (gs, MediaBox, `/Rotate` angewandt),
    Ergebnisse je Seite als Datei. (Ergebnisse, neu gelesene Seiten) oder None ohne Vision.

    `behalten`: die `.vision.json` bleibt unter `<bereich>/seiten` (Neulesung einer Originalseite, ein zweiter Lauf
    liest nicht nochmals); sonst wandert sie in den Bauordner. Die Seitenbilder werden wieder entfernt."""
    seiten = bereich / "seiten"
    if not seiten.is_dir():
        af.lege_arbeitsordner_an(seiten)
    bilder = {nr: seiten / auf.bildname(schluessel, nr) for nr in nummern}
    fehlen = [nr for nr, b in bilder.items() if not auf.ergebnisdatei(b).is_file()]
    if fehlen:
        ordner = bau / "vision-bilder"
        af.lege_arbeitsordner_an(ordner)
        try:
            try:
                gerendert = auf.rendere(pdf, ordner, bis=max(fehlen))
            except (auf.WerkzeugFehler, OSError, subprocess.TimeoutExpired):
                raise _BauFehler from None
            if len(gerendert) < max(fehlen):
                raise _BauFehler
            for nr in fehlen:
                with Image.open(gerendert[nr - 1]) as roh:
                    bild = roh.convert("RGB")
                bild.thumbnail((auf.OCR_SEITE_MAX, auf.OCR_SEITE_MAX))
                auf._schreibe(bilder[nr], auf._seiten_jpeg(bild))
            gut = vision_lesen(bereich, [bilder[nr] for nr in fehlen])
        finally:
            for nr in fehlen:
                bilder[nr].unlink(missing_ok=True)
        if not gut:
            return None
    ergebnisse, neu = {}, 0
    for nr, bild in bilder.items():
        datei = auf.ergebnisdatei(bild)
        if not datei.is_file():
            continue
        neu += nr in fehlen and datei.stat().st_size > 0
        if not behalten:
            ziel = bau / datei.name
            os.replace(datei, ziel)
            datei = ziel
        ergebnisse[nr] = datei
    return ergebnisse, neu


def vision_kandidat(pdf: Path, bau: Path, woerter: list[list[list[dict[str, Any]]] | None],
                    titel: str | None = None) -> Path:
    """Die Vision-Textschicht ueber das unveraenderte Bild (Weg A, `werkzeuge/textschicht_ocrmypdf.py`), danach wie
    beim Tesseract-Kandidaten verlustfrei mit qpdf. `woerter`: je Seite Zeilen mit Wortboxen (`auf.woerter_aus`),
    None oder [] laesst die Seite, wie sie ist. `/Rotate` kommt aus `pdf`."""
    python = ocrmypdf_python()
    if python is None:
        raise _BauFehler
    daten, ziel = bau / "woerter.json", bau / "vision.pdf"
    daten.write_text(json.dumps(woerter), encoding="ascii")
    befehl = [python, "-I", str(HILFSSKRIPT), str(pdf.resolve()), str(daten.resolve()), str(ziel.resolve()),
              *([titel] if titel else [])]
    try:
        lauf = _lauf(befehl, bau, ZEIT_LESUNG_S)
    except (OSError, subprocess.TimeoutExpired):
        raise _BauFehler from None
    if lauf.returncode != 0 or not ziel.is_file():
        raise _BauFehler
    return optimiere(ziel, bau)


def _rohe_vision(bereich: Path, sha: str, gelesen: dict[int, Path], zweck: str, rohe: list | None) -> None:
    """03-05s: die Vision-Ergebnisse als Rohlesung ablegen; die Ereignisse schreibt `merke_rohlesungen` nach der Wahl
    (dann sind `gewaehlt` und `fassung_sha256` bekannt). Fehler zaehlt `lokal_leser`, nie ein Abbruch."""
    if rohe is None:
        return
    for nr, datei in sorted(gelesen.items()):
        try:
            lesung = ll.lesung_aus_vision(json.loads(datei.read_text(encoding="utf-8")), dpi=auf.DPI,
                                          version=ll.VisionLeser().version())
        except (OSError, ValueError):
            continue
        daten = ll.lege_ab(bereich, sha, nr, lesung, zweck, False, melden=False)
        if daten is not None:
            rohe.append(daten)


def vision_fassung(basis: Path, bau: Path, bereich: Path | None, titel: str | None,
                   seitenzahl: int, rohe: list | None = None) -> tuple[Path | None, str | None]:
    """Der Vision-Kandidat zu `basis` (die Eingabe, bei Begradigen die begradigte Fassung): (Datei oder None, Grund).

    Gruende: `ohne_api`, `ohne_vision`, `ohne_woerter` (diese drei zaehlen `vision_nicht_verfuegbar`, B-4),
    `ohne_text` (Vision findet keine Zeile), `bau_fehler`."""
    if ocrmypdf_python() is None:
        return None, "ohne_api"
    if bereich is None:
        return None, "ohne_vision"
    ordner = bau / "vision"
    af.lege_arbeitsordner_an(ordner)
    try:
        sha_basis = um.inhalt_sha(basis, False)
        gelesen = lese_seiten(basis, _schluessel("lesung", sha_basis),
                              list(range(1, seitenzahl + 1)), bereich, ordner, behalten=False)
        if gelesen is None:
            return None, "ohne_vision"
        _rohe_vision(bereich, sha_basis, gelesen[0], "textschicht", rohe)
        woerter = [auf.woerter_aus(gelesen[0][nr]) if nr in gelesen[0] else None
                   for nr in range(1, seitenzahl + 1)]
        if all(w is None for w in woerter):
            return None, "ohne_woerter"
        if not any(w and any(w) for w in woerter):
            return None, "ohne_text"
        return vision_kandidat(basis, ordner, woerter, titel), None
    except _BauFehler:
        return None, "bau_fehler"


NICHT_VERFUEGBAR = ("ohne_api", "ohne_vision", "ohne_woerter")


# --- Wahl der Lesung (B-3) ----------------------------------------------------------------------------------------

def lesemasse(pdf: Path, seiten: list[int] | None = None) -> list[dict[str, Any]]:
    """Mass je Seite der eingebetteten Textschicht: Urteil, Guete (`lokal_qualitaet`) und Woerter. `seiten`: die
    Nummern des Originals, denen die Seiten von `pdf` entsprechen."""
    aus = []
    for i, text in enumerate(texte(pdf)):
        urteil_ = seiten_urteil(text)
        aus.append({"seite": seiten[i] if seiten and i < len(seiten) else i + 1, "urteil": urteil_,
                    "guete": OHNE_WORT if urteil_ == "keine" else round(lq.guete(lq.masse(text, None)), 3),
                    "woerter": lq.textmasse(text).woerter})
    return aus


def _nicht_unter(neu: list[dict[str, Any]], alt: list[dict[str, Any]]) -> bool:
    """Keine Seite von `neu` liegt im Urteil tiefer als dieselbe Seite in `alt`."""
    je_seite = {m["seite"]: m["urteil"] for m in alt}
    return all(URTEIL_RANG.get(m["urteil"], 0) >= URTEIL_RANG.get(je_seite.get(m["seite"], "keine"), 0)
               for m in neu)


def besser_gelesen(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> bool:
    """Ist Lesung `a` besser als `b`? Wie `lokal_aufbereiten.besser`, ueber das Dokument: viel weniger Text verliert
    immer; sonst die hoehere Summe der Guete; im Gleichstand nur mit deutlich mehr Text."""
    na, nb = sum(m["woerter"] for m in a), sum(m["woerter"] for m in b)
    if na < WENIG_TEXT * nb:
        return False
    if nb < WENIG_TEXT * na:
        return _nicht_unter(a, b)
    abstand = sum(m["guete"] for m in a) - sum(m["guete"] for m in b)
    band = BAND_GUETE * max(len(a), 1)
    return abstand > band or (abstand >= -band and na > nb and na >= MEHR_TEXT * nb)


def klar_besser(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> bool:
    """`a` klar besser als `b` (erlaubt mehr Groesse): besser gelesen, und eine Seite im Urteil hoeher oder im
    Mittel `KLAR_GUETE` mehr Guete."""
    if not besser_gelesen(a, b):
        return False
    return not _nicht_unter(b, a) or \
        sum(m["guete"] for m in a) - sum(m["guete"] for m in b) >= KLAR_GUETE * max(len(a), 1)


def waehle_lesung(original: list[dict[str, Any]], kandidaten: list[dict[str, Any]], alt_schlecht: bool = False) \
        -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """(Gewaehlter Kandidat oder None, Protokoll). Je Kandidat `lesung`, `grund` (None: dreifache Pruefung
    bestanden) und `masse`. Waehlbar ist nur, wer die Pruefung bestanden hat und keine Seite unter dem Original
    liest; gewaehlt wird die bessere Lesung, bei Gleichstand nach `ll.GLEICHSTAND_VORRANG` (Tesseract, der bisherige
    Weg). None: das Original. Jeder Leser aus `ll.LESER` wird gleich behandelt (03-05s).

    `alt_schlecht` (Plan B, 2026-12-01): die alte Schicht ist nach `ablage_schicht` unvollstaendig oder falsch;
    sie hat dann keinen Vorrang, waehlbar ist jeder Kandidat, der die Schutzpruefungen bestanden hat."""
    waehlbar = {k["lesung"]: k for k in kandidaten
                if k["grund"] is None and (alt_schlecht or _nicht_unter(k["masse"], original))}
    gewaehlt = None
    for name in ll.wahlfolge(list(waehlbar)):
        if gewaehlt is None or besser_gelesen(waehlbar[name]["masse"], gewaehlt["masse"]):
            gewaehlt = waehlbar[name]
    return gewaehlt, {"lesung": gewaehlt["lesung"] if gewaehlt else "original", "lesung_original": original,
                      **({"alt_schlecht": True} if alt_schlecht else {}),     # sonst wie bisher (05s)
                      "lesungen": {k["lesung"]: {"grund": k["grund"], "masse": k["masse"]} for k in kandidaten}}


perspektive = bp.perspektive
ZUSCHNITT_KONFIDENZ = 0.9
ZUSCHNITT_FLAECHE_MAX = 0.97          # deckt das Blatt so viel der Seite, gibt es nichts zuzuschneiden
VOLL_BILD = 0.99                      # Zuschnitt nur, wenn genau ein Bild die ganze Seite deckt


def _lies_json(datei: Path) -> dict[str, Any] | None:
    try:
        daten = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return daten if isinstance(daten, dict) else None


def _blatt(seiten_ordner: Path | None, sha: str, nr: int) -> dict[str, Any] | str | None:
    """Ecken des Blatts aus dem Vision-Ergebnis von `aufbereiten` (Schluessel `blatt`, 03-05q), sonst aus der
    Neulesung (03-05l). "fehlt", wenn es keine Antwort gibt (kein Ergebnis oder eine alte Lesung ohne Wortboxen, in
    der `blatt` fehlen muss); None, wenn ein Programm ab 03-05l kein Blatt fand. Das alte Ergebnis wird nie
    veraendert."""
    if seiten_ordner is None:
        return "fehlt"
    daten = _lies_json(seiten_ordner / f"{sha}-{nr}.vision.json")
    if daten is not None:
        if isinstance(daten.get("blatt"), dict):
            return daten["blatt"]
        if auf.woerter_aus_daten(daten):
            return None
    neu = _lies_json(seiten_ordner / f"{_schluessel(NEULESUNG, sha)}-{nr}.vision.json")
    if neu is None:
        return "fehlt"
    return neu["blatt"] if isinstance(neu.get("blatt"), dict) else None


def neulesung(kopie: Path, sha: str, a_alt: dict[str, Any], stand: dict[str, Any] | None,
              seiten_ordner: Path | None, bau: Path, rohe: list | None = None) -> tuple[dict[int, Path], int]:
    """Originalseiten gezielt nochmals mit Vision lesen: die ohne Vision-Lage aus `aufbereiten` und die, deren `blatt`
    fuer den Zuschnitt fehlt (schon gelesene Seiten; das Programm ueberschreibt bestehende Ergebnisse nie, darum
    unter eigenem Schluessel). (Ergebnis je Seite, neu gelesene Seiten); ohne Vision leer."""
    if seiten_ordner is None:
        return {}, 0
    nummern = [nr for nr, s in enumerate(a_alt["seiten"], start=1)
               if erwartete_drehung(stand, nr, s["drehung"]) is None
               or (_blatt(seiten_ordner, sha, nr) == "fehlt" and not s["drehung"] and s.get("bilder") == 1
                   and s["bild"] >= VOLL_BILD)]
    if not nummern:
        return {}, 0
    ordner = bau / "neulesung"
    af.lege_arbeitsordner_an(ordner)
    gelesen = lese_seiten(kopie, _schluessel(NEULESUNG, sha), nummern, seiten_ordner.parent, ordner, behalten=True)
    if gelesen is not None:
        _rohe_vision(seiten_ordner.parent, sha, gelesen[0], "neulesung", rohe)
    return gelesen if gelesen is not None else ({}, 0)


def _flaeche(ecken: list[tuple[float, float]]) -> float:
    return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ecken, ecken[1:] + ecken[:1], strict=True))) / 2


def zuschnitt_plan(a_alt: dict[str, Any], seiten_ordner: Path | None, sha: str) \
        -> tuple[dict[int, list[tuple[float, float]]], Counter]:
    """Seiten, die auf das Blatt zugeschnitten werden (normierte Ecken, Ursprung unten links), und Zaehler.

    Nur wenn Vision vier Ecken mit Konfidenz >= 0,9 innerhalb der Seite liefert, die Seite ungedreht ist und genau ein
    Bild sie ganz deckt; sonst `zuschnitt_unsicher`. Ohne Vision-Ergebnis `vision_nicht_verfuegbar` (nie Abbruch)."""
    plan: dict[int, list[tuple[float, float]]] = {}
    zaehler: Counter = Counter()
    for nr, s in enumerate(a_alt["seiten"], start=1):
        blatt = _blatt(seiten_ordner, sha, nr)
        if blatt == "fehlt":
            zaehler["vision_nicht_verfuegbar"] = 1
            continue
        if blatt is None:
            continue
        try:
            ecken = [(float(u), float(v)) for u, v in blatt["ecken"]]
            konfidenz = float(blatt["konfidenz"])
        except (KeyError, TypeError, ValueError):
            zaehler["zuschnitt_unsicher"] = 1
            continue
        if len(ecken) != 4 or not all(-0.002 <= c <= 1.002 for e in ecken for c in e):
            zaehler["zuschnitt_unsicher"] = 1
            continue
        if _flaeche(ecken) >= ZUSCHNITT_FLAECHE_MAX:
            continue
        if konfidenz < ZUSCHNITT_KONFIDENZ or s["drehung"] or s.get("bilder") != 1 or s["bild"] < VOLL_BILD:
            zaehler["zuschnitt_unsicher"] = 1
            continue
        plan[nr] = ecken
    return plan, zaehler


def _baue_zuschnitt(eingang: Path, ziel: Path, plan: dict[int, list[tuple[float, float]]],
                    a_alt: dict[str, Any], bilder: dict[int, tuple[int, int]]) -> None:
    auftrag = {}
    for nr, ecken in plan.items():
        b, h = bilder[nr]
        px = [(u * b, (1 - v) * h) for u, v in ecken]
        breite, hoehe = bp.blattgroesse(px)
        auftrag[nr] = {"ecken": ecken, "breite": breite, "hoehe": hoehe, "dpi": a_alt["seiten"][nr - 1]["dpi"],
                       "koeff": bp.perspektive([(0, 0), (breite, 0), (breite, hoehe), (0, hoehe)], px)}
    if _unterprozess(_ZUSCHNITT, eingang.resolve(), ziel.resolve(), json.dumps(auftrag), zeit=ZEIT_RENDERN_S) is None:
        raise _BauFehler


_BILDGROESSE = r"""
import json, sys
from pypdf import PdfReader
print(json.dumps({n: list(s.images[0].image.size) for n, s in enumerate(PdfReader(sys.argv[1]).pages, 1)
                  if len(s.images) == 1}))
"""


def zuschneide(eingang: Path, bau: Path, plan: dict[int, list[tuple[float, float]]], a_alt: dict[str, Any]) \
        -> tuple[Path | None, list[str], list[dict[str, Any]]]:
    """Fotos auf das Blatt zuschneiden und entzerren (Pillow-Perspektive, das Bild bleibt in seiner Aufloesung und
    Kodierung): (Fassung oder None, verworfene Gruende, Werte je Seite). Je Seite gepruefte Bedingungen: ausserhalb
    des Blatts keine Tinte (`tinte_ausserhalb`, 150 dpi), keine Zahl verloren (`ziffern`, 300 dpi). Eine Seite, die
    durchfaellt, bleibt unveraendert; die anderen werden trotzdem zugeschnitten."""
    ordner = bau / "zuschnitt"
    af.lege_arbeitsordner_an(ordner)
    bilder = {int(k): tuple(v) for k, v in (_unterprozess(_BILDGROESSE, eingang.resolve()) or {}).items()}
    verworfen, werte = [], []
    vorher = rendere(eingang, ordner / "r150", GLEICHWERTIG_DPI)
    for nr in sorted(plan):
        if nr not in bilder:
            del plan[nr]
            continue
        with Image.open(vorher[nr - 1]) as bild:
            px = [(u * bild.width, (1 - v) * bild.height) for u, v in plan[nr]]
            aussen = bp.tinte_ausserhalb(bild, px)
        werte.append({"seite": nr, "tinte_ausserhalb": aussen})
        if aussen >= bp.TINTE_MAX:
            verworfen.append("tinte_ausserhalb")
            del plan[nr]
    if not plan:
        return None, verworfen, werte
    ziel = ordner / "zugeschnitten.pdf"
    _baue_zuschnitt(eingang, ziel, plan, a_alt, bilder)
    alt300 = rendere(eingang, ordner / "a300", bp.PRUEF_DPI)
    neu300 = rendere(ziel, ordner / "n300", bp.PRUEF_DPI)
    if len(alt300) != len(neu300):
        return None, [*verworfen, "ausrichtung"], werte
    for w in werte:
        if w["seite"] not in plan:
            continue
        with Image.open(alt300[w["seite"] - 1]) as a, Image.open(neu300[w["seite"] - 1]) as n:
            w.update(bp.ziffern_verloren(a, n, _umgebung(ordner)))
        if w["ziffern_verloren"]:
            verworfen.append("ziffern")
            del plan[w["seite"]]
    if not plan:
        return None, verworfen, werte
    if any(w.get("ziffern_verloren") for w in werte):
        ziel = ordner / "zugeschnitten-2.pdf"
        _baue_zuschnitt(eingang, ziel, plan, a_alt, bilder)
    for w in werte:
        w["zugeschnitten"] = w["seite"] in plan
    return ziel, verworfen, werte


def titel_aus(pfad: str) -> str | None:
    """Titel nur aus einem Namen nach Schema (endet auf -JJJJMMDD oder -Monat-JJJJ), sonst None (E-g3)."""
    stamm = Path(pfad).stem
    return stamm if _SCHEMA_NAME.search(stamm) else None


def _pixelgleich(a: Path, b: Path, bau: Path) -> bool:
    """Gleiche Seitenbilder bei `GLEICHWERTIG_DPI` (Textschicht ueber der begradigten Fassung)."""
    try:
        eins = rendere(a, bau / "gleich-a", GLEICHWERTIG_DPI)
        zwei = rendere(b, bau / "gleich-b", GLEICHWERTIG_DPI)
    except _BauFehler:
        return False
    return len(eins) == len(zwei) and all(_max_abweichung(x, y) <= PIXEL_TOLERANZ
                                          for x, y in zip(eins, zwei, strict=True))


# --- Textschicht bestmoeglich (Plan B, 2026-12-01) ----------------------------------------------------------

_OHNE_TEXT = r"""
import json, sys, pikepdf
seiten = set(json.loads(sys.argv[3]))
with pikepdf.open(sys.argv[1]) as pdf:
    for i, seite in enumerate(pdf.pages):
        if i + 1 not in seiten:
            continue
        ops, drin = [], False
        for operanden, op in pikepdf.parse_content_stream(seite):
            name = str(op)
            if name == "BT":
                drin = True
                continue
            if name == "ET":
                drin = False
                continue
            if not drin:
                ops.append((operanden, op))
        seite.obj.Contents = pdf.make_stream(pikepdf.unparse_content_stream(ops))
    # ohne Dekodieren und Neukomprimieren: die Bilddaten bleiben byte-gleich
    pdf.save(sys.argv[2], stream_decode_level=pikepdf.StreamDecodeLevel.none, compress_streams=False)
print("{}")
"""


def bildseiten(a: dict[str, Any] | None) -> list[int]:
    """Seiten, die ein Bild ganz deckt (`SCAN_ABDECKUNG`), 1-basiert."""
    return [nr for nr, s in enumerate((a or {}).get("seiten") or [], start=1) if s.get("bild", 0) >= SCAN_ABDECKUNG]


def referenz_lesungen(sicht: ae.Sicht | None, bereich: Path | None, *shas: str) -> dict[int, ll.Lesung]:
    """Je Seite die Rohlesung mit den meisten Woertern zu diesen Bytes (05s: gelesen oder daraus gebaut), sonst aus
    den Dateien `lesungen/<sha[:2]>/<sha>-<nr>-…`; leer ohne Rohlesung. Kein neuer Aufruf eines Lesers."""
    aus: dict[int, ll.Lesung] = {}
    if bereich is None:
        return aus
    dateien: list[tuple[int, Path]] = []
    for sha in shas:
        if not sha:
            continue
        for r in (sicht.rohlesungen(sha) if sicht is not None else []):
            if r.get("datei") and r.get("seite"):
                dateien.append((int(r["seite"]), Path(bereich) / str(r["datei"])))
        ordner = Path(bereich) / ll.ORDNER / sha[:2]
        if ordner.is_dir():
            for d in ordner.glob(f"{sha}-*-*.json.gz"):
                teile = d.name.split("-")
                if len(teile) > 2 and teile[1].isdigit():
                    dateien.append((int(teile[1]), d))
    for nr, datei in dateien:
        try:
            lesung = ll.lade_rohlesung(datei)
        except (OSError, ValueError, KeyError, EOFError):
            continue
        if nr not in aus or lesung.woerter > aus[nr].woerter:
            aus[nr] = lesung
    return aus


def schicht_befund(pdf: Path, a: dict[str, Any] | None, referenz: dict[int, ll.Lesung] | None,
                   bau: Path) -> list[dict[str, Any]] | None:
    """Je Bildseite mit Rohlesung der Befund der vorhandenen Textschicht (`ablage_schicht.befund`), nur Kennzahlen;
    None ohne pdftotext, ohne Bildseite oder ohne Rohlesung. Ohne Rohlesung gibt es kein Urteil (in der Kette hat jede
    Seite eine aus `aufbereiten`); dann gelten die bisherigen Schutzregeln der alten Schicht."""
    seiten = [nr for nr in bildseiten(a) if nr in (referenz or {})]
    if not seiten or not sc.verfuegbar():
        return None
    woerter = sc.schicht_woerter(pdf)
    if woerter is None:
        return None
    try:
        bilder = rendere(pdf, bau / "schicht", GLEICHWERTIG_DPI, bis=max(seiten))
    except _BauFehler:
        bilder = []
    aus = []
    for nr in seiten:
        bild = Image.open(bilder[nr - 1]) if nr <= len(bilder) else None
        try:
            b = sc.befund(woerter[nr - 1] if nr <= len(woerter) else [], (referenz or {}).get(nr), bild)
        finally:
            if bild is not None:
                bild.close()
        aus.append({"seite": nr, **b})
    return aus


def ohne_fremde_schicht(pdf: Path, seiten: list[int], bau: Path) -> Path | None:
    """Die Fassung ohne Textobjekte auf `seiten` (pikepdf im Unterprozess), nur wenn sie mit beiden Renderern
    pixelgleich zum Original ist (V4, `PIXEL_TOLERANZ`): Beweis, dass die alte Schicht unsichtbar oder vom Bild
    verdeckt war. Sonst None (der Text ist sichtbar und bleibt)."""
    python = pikepdf_python()
    if python is None:
        return None
    ziel = bau / "ohne-schicht.pdf"
    try:
        lauf = subprocess.run([python, "-I", "-c", _OHNE_TEXT, str(pdf.resolve()), str(ziel.resolve()),
                               json.dumps(seiten)], stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=ZEIT_ANALYSE_S, check=False, env=_umgebung(bau))
    except (OSError, subprocess.TimeoutExpired):
        return None
    if lauf.returncode != 0 or not ziel.is_file():
        return None
    try:
        a, b = rendere(pdf, bau / "ohne-alt", GLEICHWERTIG_DPI), rendere(ziel, bau / "ohne-neu", GLEICHWERTIG_DPI)
    except _BauFehler:
        return None
    if len(a) != len(b) or any(_max_abweichung(x, y) > PIXEL_TOLERANZ for x, y in zip(a, b, strict=True)):
        return None
    za = rendere_zweit(pdf, bau / "ohne2-alt", GLEICHWERTIG_DPI)
    zb = rendere_zweit(ziel, bau / "ohne2-neu", GLEICHWERTIG_DPI) if za is not None else None
    if za is not None and (zb is None or len(za) != len(zb)
                           or any(_max_abweichung(x, y) > PIXEL_TOLERANZ for x, y in zip(za, zb, strict=True))):
        return None
    rest = sc.schicht_woerter(ziel) or []
    if any(rest[nr - 1] for nr in seiten if nr <= len(rest)):
        return None
    return ziel


def _unsichere_zahlen(fassungen: dict[str, tuple[Path | None, str | None]],
                      bau: Path) -> tuple[dict[str, int], list[dict[str, Any]]]:
    """Zahlen, die Tesseract und Vision verschieden lesen (`ablage_schicht.unsichere_zahlen`), ueber die Schichten der
    beiden Kandidaten je Seite: (Zaehler betraege, nummern, seiten; Stellen nur fuer die lokale Datei)."""
    zahlen = {"betraege": 0, "nummern": 0, "seiten": 0}
    stellen: list[dict[str, Any]] = []
    t, v = (fassungen.get("tesseract") or (None, None))[0], (fassungen.get("vision") or (None, None))[0]
    if t is None or v is None or not sc.verfuegbar():
        return zahlen, stellen
    wt, wv = sc.schicht_woerter(t) or [], sc.schicht_woerter(v) or []
    for nr, (a, b) in enumerate(zip(wt, wv, strict=False), start=1):
        z, s = sc.unsichere_zahlen(a, b)
        zahlen["betraege"] += z["betraege"]
        zahlen["nummern"] += z["nummern"]
        zahlen["seiten"] += bool(s)
        stellen += [{"seite": nr, **x} for x in s]
    return zahlen, stellen


def schicht_schlecht(pdf: Path, referenz: dict[int, ll.Lesung] | None, bau: Path) -> bool:
    """Ist die Schicht einer (schon verbesserten) Fassung auf einer Bildseite unvollstaendig oder falsch? Ohne
    Messmoeglichkeit False (dann gilt wie bisher: kein zweiter Bau)."""
    if not bau.is_dir():
        af.lege_arbeitsordner_an(bau)
    try:
        befund = schicht_befund(pdf, analysiere(pdf), referenz, bau)
    finally:
        shutil.rmtree(bau, ignore_errors=True)
    return any(b["schlecht"] for b in befund or [])


def _abdeckung_min(befund: list[dict[str, Any]] | None) -> float | None:
    werte = [b["abdeckung"] for b in befund or [] if b.get("abdeckung") is not None]
    return min(werte) if werte else None


def bearbeite(x: dict[str, Any], wurzel: Path, bau: Path, mit_leerseiten: bool,
              bauer: Callable[[Path, Path, str | None], Path] | None = None,
              stand: dict[str, Any] | None = None, seiten_ordner: Path | None = None,
              ziel: str | None = None, referenz: dict[int, ll.Lesung] | None = None) -> dict[str, Any]:
    """Eine Datei: Kopie, Analyse, Bau, Leerseiten, Pruefung. Das Original wird nur gelesen (einmal kopiert).

    `ziel` (03-05m): der Soll-Pfad aus der Stufe entscheidung; der Titel der Metadaten kommt aus seinem Namen
    (Vorgabe: der heutige Pfad, wie beim Einzelbefehl `verbessern`).

    Plan B (2026-12-01, `LOGIK_VERBESSERN` 2): die vorhandene Schicht jeder Bildseite wird gegen `referenz` (die
    Rohlesung je Seite) gemessen (`schicht_befund`). Ist sie schlecht, gewinnt sie nie per Vorrang; eine fremde, vom
    Bild verdeckte Schicht eines `digital`/`gemischt` eingestuften Dokuments aus lauter Bildseiten wird entfernt
    (`ohne_fremde_schicht`, pixelgleich bewiesen) und das Dokument wie ein Scan gebaut. Grenzen: Text sichtbar ueber
    dem Bild (`nicht_gebaut` `sichtbarer_text`), digitale Seiten neben Bildseiten (`digitale_seiten`). Eine gute
    Schicht bleibt (`schicht_gut`). Ein schon verbessertes Dokument (`schon_verbessert` im Kandidaten) wird nur neu
    gebaut, wenn seine Schicht schlecht ist."""
    bauer = bauer or baue
    if bau.exists():
        shutil.rmtree(bau)
    af.lege_arbeitsordner_an(bau)
    kopie = bau / "alt.pdf"
    shutil.copyfile(um._innen(wurzel, x["pfad"]), kopie)
    if um.inhalt_sha(kopie, False) != x["sha256"]:
        return {"grund": "veraendert"}
    vorher = {"urteil_alt": urteil(kopie), "groesse_alt": kopie.stat().st_size}     # fuer die Messzeile
    if verschluesselt(kopie, bau):
        return {"grund": "verschluesselt", **vorher}
    a_alt = analysiere(kopie)
    vorher.update({"groessen_alt": gemischte_groessen(a_alt), "ausrichtung_alt": gemischte_ausrichtung(a_alt),
                   "dpi_min": dpi_min(a_alt)})
    art = klasse(a_alt)
    vorher["klasse"] = art
    angaben_soll = x.get("angaben") or {}
    kopie_original = kopie               # fuer Nur-Metadaten immer die unveraenderte Kopie
    befund = schicht_befund(kopie, a_alt, referenz, bau) if art in ("digital", "gemischt", "scan", "schon_ocr") \
        else None
    alt_schlecht = any(b["schlecht"] for b in befund or [])
    if befund is not None:
        vorher["schicht_alt"] = befund
        vorher["abdeckung_min"] = _abdeckung_min(befund)
    if x.get("schon_verbessert") and not alt_schlecht:    # eigene Fassung mit guter Schicht: kein zweiter Bau
        if x.get("nur_metadaten") and art in NUR_METADATEN:
            return {**nur_metadaten(x, kopie, bau, angaben_soll, vorher, art), "nicht_gebaut": "schicht_gut"}
        return {"grund": "schon_verbessert", "nicht_gebaut": "schicht_gut", **vorher}
    if x.get("nur_metadaten") and not x.get("schon_verbessert"):
        if art not in NUR_METADATEN:     # Nachfuehren nach einer Namenskorrektur: keine neue Lesung
            return {"grund": art, **vorher}
        return nur_metadaten(x, kopie, bau, angaben_soll, vorher, art)
    if art in ("digital", "gemischt") and befund is not None:
        seiten_bild = bildseiten(a_alt)
        if not alt_schlecht:
            vorher["nicht_gebaut"] = "schicht_gut"
        elif len(seiten_bild) != len(a_alt["seiten"]):
            vorher["nicht_gebaut"] = "digitale_seiten"       # Grenze: digitale Seiten neben Bildseiten
        elif (bereinigt := ohne_fremde_schicht(kopie, seiten_bild, bau)) is None:
            vorher["nicht_gebaut"] = "sichtbarer_text"       # Grenze: Text sichtbar ueber dem Bild
        else:
            kopie, a_alt = bereinigt, analysiere(bereinigt)
            art = klasse(a_alt)
            vorher["fremde_schicht"] = seiten_bild
    if art not in BAUBAR:
        if art in NUR_METADATEN and (angaben_soll.get("autor") or angaben_soll.get("thema")):
            return nur_metadaten(x, kopie, bau, angaben_soll, vorher, art)
        return {"grund": art, **vorher}
    soll, quelle = vision_lage(stand, a_alt)
    titel = titel_aus(ziel or x["pfad"])
    verworfen: list[str] = []
    zaehler: Counter = Counter()
    rohe: list[dict[str, Any]] = []          # 03-05s: abgelegte Rohlesungen, Ereignisse nach der Wahl
    try:
        frisch, neu_gelesen = neulesung(kopie, x["sha256"], a_alt, stand, seiten_ordner, bau, rohe)
        soll, quelle = vision_lage(stand, a_alt, ergaenze_lage(kopie, a_alt, stand, frisch, bau))
        eingang = drehe(kopie, a_alt, soll, bau)
        # Zuschnitt (Fotos, Task 2): die zugeschnittene Fassung ist die Vorlage fuer alles Weitere
        plan, zaehler = zuschnitt_plan(a_alt, seiten_ordner, x["sha256"])
        if neu_gelesen:
            zaehler["vision_neu_gelesen"] += neu_gelesen
        zuschnitt, vorlage = [], None
        if plan:
            fassung, abgelehnt, zuschnitt = zuschneide(eingang, bau, plan, a_alt)
            verworfen += abgelehnt
            if fassung is not None:
                eingang = vorlage = fassung
        # Verkleinern (Fotos, Task 3) vor der Textschicht: nach `-O1` laege jedes JPEG in Flate eingepackt, und
        # ocrmypdf ueberspringt Bilder mit mehreren Filtern (gemessen: «skipping image with multiple compression
        # filters»). Geprueft gegen die Eingabe, ohne Winkelsuche.
        verkleinern: list[dict[str, Any]] = []
        verkleinert = False
        if soll_verkleinern(a_alt):
            klein = verkleinere(eingang, bau / "verkleinern")
            if klein.stat().st_size < eingang.stat().st_size * (1 - ERSPARNIS_MIN):
                abgelehnt, verkleinern = pruefe_bild_geometrisch(eingang, klein, bau / "verkleinern",
                                                                 winkelsuche=False,
                                                                 dpi=[s.get("dpi") for s in a_alt["seiten"]])
                if abgelehnt is None and any(t["schlechter"] for t in text_je_seite(eingang, klein)):
                    abgelehnt = "text"
                if abgelehnt is None:
                    eingang = vorlage = klein
                    verkleinert = True
                else:
                    zaehler["verkleinern_verworfen"] = 1
                    if abgelehnt in VERWORFEN:
                        verworfen.append(abgelehnt)
        # Einheitliche Seiten (Task 5, V7): auf der Eingabe, damit die Textschicht danach pixelgleich geprueft wird
        einheitlich: list[dict[str, Any]] = []
        fassung, einheitlich = vereinheitliche_seiten(eingang, bau, analysiere(eingang) if eingang != kopie
                                                      else a_alt)
        if fassung is not None:
            eingang = vorlage = fassung
        elif any(e.get("grund") in VERWORFEN for e in einheitlich):
            verworfen.append(next(e["grund"] for e in einheitlich if e.get("grund") in VERWORFEN))
        schraeg = schraeglagen(eingang, bau)
        nicht_begradigen = plane_begradigen(a_alt, schraeg)
        foto = ist_foto(a_alt)
        mehr = {"sauvola": True} if foto else {}          # Sauvola nur fuer die Lesung, nie ins PDF
        neu, geometrisch, vorsichtig, groesse_max = None, None, None, GROESSE_MAX_FAKTOR
        if nicht_begradigen is None:
            neu, abgelehnt, geometrisch = begradige(eingang, bau, titel, soll, bauer,
                                                    [s.get("dpi") for s in a_alt["seiten"]],
                                                    GROESSE_KLAR_FAKTOR, **mehr)
            if neu is not None and neu.stat().st_size > eingang.stat().st_size * GROESSE_MAX_FAKTOR:
                # groesser nur bei klar besserer Lesung als die vorsichtige Fassung (05q Punkt 11)
                vorsichtig = bauer(eingang, bau, titel, **mehr)
                if klar_besser(lesemasse(neu), lesemasse(vorsichtig)):
                    groesse_max = GROESSE_KLAR_FAKTOR
                else:
                    neu, abgelehnt = None, "groesse"
            if abgelehnt:
                verworfen.append(abgelehnt)
                geometrisch = None
        if neu is None:
            neu = vorsichtig or bauer(eingang, bau, titel, **mehr)
        # Die weiteren Lesungen (03-05s: je Leser aus `ll.LESER`, heute Vision) auf derselben besten Seite: der
        # Eingabe bzw. der begradigten Fassung; die mit ocrmypdf gebaute Fassung ist die Tesseract-Lesung
        lage = ll.Kandidatlage(neu if geometrisch is not None else eingang, bau,
                               seiten_ordner.parent if seiten_ordner else None, titel, len(a_alt["seiten"]), neu,
                               rohe)
        fassungen: dict[str, tuple[Path | None, str | None]] = {}
        for leser in ll.LESER:
            datei, grund_vorab = leser.kandidat(lage)
            if datei is not neu:
                if grund_vorab in NICHT_VERFUEGBAR:
                    zaehler[f"{leser.name}_nicht_verfuegbar"] = 1
                if datei is not None and geometrisch is not None and not _pixelgleich(neu, datei, bau):
                    datei, grund_vorab = None, "pixel"
            fassungen[leser.name] = (datei, grund_vorab)
        leer = leerseiten(neu, bau)          # B20: immer erkannt und markiert, entfernt nur mit Schalter
        entfernt = leer if mit_leerseiten else []
        if entfernt:
            neu = entferne(neu, entfernt, len(a_alt["seiten"]), bau)
            fassungen = {n: (neu if d is lage.gebaut else
                             entferne(d, entfernt, len(a_alt["seiten"]), d.parent) if d is not None else None, g)
                         for n, (d, g) in fassungen.items()}
        zugeschnitten = [z for z in zuschnitt if z.get("zugeschnitten")]
        # begradigt: geometrisch gegen die Vorlage geprueft, kein Pixelvergleich mehr; nur zugeschnitten: die
        # Textschicht danach muss pixelgleich zur zugeschnittenen Vorlage sein
        bleibt = [n for n in range(1, len(a_alt["seiten"]) + 1) if n not in entfernt]
        original = [m for m in lesemasse(kopie) if m["seite"] in bleibt]
        kandidaten = []
        for lesung in ll.wahlfolge(list(fassungen)):     # Tesseract zuerst: ohne Wahl gilt sein Protokoll
            datei, grund_vorab = fassungen[lesung]
            if datei is None:
                kandidaten.append({"lesung": lesung, "grund": grund_vorab, "masse": [], "pdf": None, "p": {}})
                continue
            ordner = bau / f"pruefung-{lesung}"
            af.lege_arbeitsordner_an(ordner)
            ergebnis, p = pruefe_fassung(kopie, datei, a_alt, entfernt, ordner,
                                         [d for n, d in enumerate(soll, 1) if n not in entfernt], geometrisch,
                                         None if geometrisch is not None else vorlage, groesse_max, alt_schlecht)
            kandidaten.append({"lesung": lesung, "grund": ergebnis, "masse": lesemasse(datei, bleibt),
                               "pdf": datei, "p": p})
        gewaehlt, wahl = waehle_lesung(original, kandidaten, alt_schlecht)
        # ohne waehlbaren Kandidaten gilt das Original; Grund und Protokoll kommen dann vom Tesseract-Kandidaten
        ausschlag = gewaehlt or kandidaten[0]
        grund = None if gewaehlt else ausschlag["grund"] or "text_seite_schlechter"
        neu, protokoll = ausschlag["pdf"], {**ausschlag["p"], **wahl}
        protokoll["sauvola"] = foto
        protokoll["zuschnitt"] = zuschnitt
        protokoll["verkleinern"] = verkleinern
        protokoll["einheitlich"] = einheitlich
        protokoll["vereinheitlicht"] = fassung is not None
        protokoll["verkleinert"] = verkleinert
        protokoll["zugeschnitten"] = bool(zugeschnitten)
        protokoll["drehung_quelle"] = quelle
        protokoll["ocr_warnungen"] = meldungen(bau)
        protokoll["schraeglage"] = schraeg
        protokoll["begradigen"] = {"versucht": nicht_begradigen is None, "grund": nicht_begradigen}
        protokoll["begradigt"] = geometrisch is not None
        protokoll["verworfen"] = verworfen
        protokoll["klasse"] = art
        protokoll["fremde_schicht"] = vorher.get("fremde_schicht") or []
        protokoll["schicht_alt"] = befund
        if grund is None and befund is not None:          # Plan B: die neue Schicht gegen dieselbe Lesung gemessen
            protokoll["abdeckung_min"] = _abdeckung_min(schicht_befund(neu, a_alt, referenz, bau / "schicht-neu"))
        if grund is None:
            zahlen_u, stellen = _unsichere_zahlen(fassungen, bau)
            protokoll["zahlen_unsicher"] = zahlen_u
        else:
            stellen = []
        if grund is None:                 # 05r: Metadaten und Archivfassung PDF/A-2b auf der gewaehlten Fassung
            neu, archiv = archivfassung(neu, bau / "archiv", angaben_soll, [s.get("dpi") for s in a_alt["seiten"]])
            protokoll.update(archiv)
            protokoll["groesse_neu"] = neu.stat().st_size
    except (_BauFehler, OSError, subprocess.TimeoutExpired):
        return {"grund": "bau_fehler", "drehung_offen": quelle.count("offen"), "verworfen": verworfen,
                "zaehler": zaehler, "rohe": rohe, **vorher}
    if grund is not None and art in NUR_METADATEN and (angaben_soll.get("autor") or angaben_soll.get("thema")):
        # Bau verworfen: die Datei bekommt trotzdem ihre Angaben (Recherche 10 Punkt 6), sonst bleibt sie
        erg = nur_metadaten(x, kopie_original, bau / "nur-metadaten", angaben_soll, vorher, art,
                            bau_grund=grund)
        if erg["grund"] is None:
            erg.update(verworfen=verworfen, zaehler=zaehler, drehung_offen=quelle.count("offen"), leerseiten=leer,
                       rohe=rohe)
            return erg
    fertig = bau / "neu.pdf"
    os.replace(neu, fertig)
    return {"grund": grund, "protokoll": protokoll, "neu": fertig, "sha_neu": um.inhalt_sha(fertig, False),
            "alt": kopie, "leerseiten": leer, "drehung_offen": quelle.count("offen"), "verworfen": verworfen,
            "zaehler": zaehler, "rohe": rohe, "unsicher": stellen, **vorher}


# --- Metadaten und Archivfassung (03-05r) -------------------------------------------------------------------------

VERAPDF = "verapdf"
ZEIT_VERAPDF_S = 600
BAUBAR = ("scan", "schon_ocr")        # 05r: auch eine alte, oft schlechte OCR-Schicht weicht der besten Lesung
NUR_METADATEN = ("digital", "gemischt", "schon_ocr", "scan")  # nie: verschluesselt, geschuetzt, anhang, unklar
PDFA_GRUENDE = ("ohne_verapdf", "bau_fehler", "bildtreue", "text", "struktur", "ungueltig")
_JAHR = re.compile(r"(?:19|20)\d\d")

_METADATEN = r"""
import json, sys, pikepdf
angaben = json.loads(sys.argv[3])
with pikepdf.open(sys.argv[1]) as pdf:
    # open_metadata haelt Info-Dictionary und XMP synchron (Recherche Abschnitt 5, wichtig fuer PDF/A)
    with pdf.open_metadata(set_pikepdf_as_editor=False) as m:
        if "titel" in angaben:
            m["dc:title"] = angaben["titel"]
        if "autor" in angaben:
            m["dc:creator"] = [angaben["autor"]]
        if "thema" in angaben:
            m["dc:description"] = angaben["thema"]
        if "stichwoerter" in angaben:
            m["pdf:Keywords"] = angaben["stichwoerter"]
    # ohne Dekodieren und Neukomprimieren: Seiteninhalt und Bilddaten bleiben byte-gleich
    pdf.save(sys.argv[2], stream_decode_level=pikepdf.StreamDecodeLevel.none, compress_streams=False)
print("{}")
"""

_METADATEN_LESEN = r"""
import json, sys
from pypdf import PdfReader
r = PdfReader(sys.argv[1])
info = r.metadata or {}
aus = {"info": {}, "xmp": {}}
for k, s in (("titel", "/Title"), ("autor", "/Author"), ("thema", "/Subject"), ("stichwoerter", "/Keywords")):
    if info.get(s):
        aus["info"][k] = str(info.get(s))
x = r.xmp_metadata
if x is not None:
    titel, schoepfer, beschreibung = x.dc_title or {}, x.dc_creator or [], x.dc_description or {}
    if titel.get("x-default"):
        aus["xmp"]["titel"] = str(titel["x-default"])
    if schoepfer:
        aus["xmp"]["autor"] = "; ".join(str(v) for v in schoepfer)
    if beschreibung.get("x-default"):
        aus["xmp"]["thema"] = str(beschreibung["x-default"])
    if x.pdf_keywords:
        aus["xmp"]["stichwoerter"] = str(x.pdf_keywords)
print(json.dumps(aus))
"""

_SEITEN_SHA = r"""
import hashlib, json, sys
from pypdf import PdfReader
aus = []
for s in PdfReader(sys.argv[1]).pages:
    inhalt = s.get_contents()
    aus.append(hashlib.sha256(inhalt.get_data() if inhalt is not None else b"").hexdigest())
print(json.dumps(aus))
"""

_BILDER_ENTPACKT = r"""
import hashlib, json, sys, zlib
from pypdf import PdfReader
aus = []
def durch(res, tiefe=0):
    xo = (res or {}).get("/XObject") or {}
    for k in xo:
        o = xo[k].get_object()
        if o.get("/Subtype") == "/Image":
            daten, f = o._data, o.get("/Filter")
            # der Flate-Mantel von `-O1` um ein JPEG zaehlt nicht als Aenderung der Bilddaten
            if isinstance(f, list) and len(f) == 2 and str(f[0]) == "/FlateDecode" and str(f[1]) == "/DCTDecode":
                daten = zlib.decompress(daten)
            aus.append(hashlib.sha256(daten).hexdigest())
        elif o.get("/Subtype") == "/Form" and tiefe < 3 and o.get("/Resources") is not None:
            durch(o["/Resources"].get_object(), tiefe + 1)
for s in PdfReader(sys.argv[1]).pages:
    durch(s["/Resources"].get_object() if "/Resources" in s else None)
print(json.dumps(sorted(aus)))
"""


def _jahr(felder: dict[str, Any]) -> str:
    for wert in (felder.get("datum"), felder.get("zeitraum")):
        treffer = _JAHR.match(str(wert or "").strip())
        if treffer:
            return treffer.group(0)
    return ""


def angaben(felder: dict[str, Any] | None, pfad: str, steuerjahre: list[Any] | tuple = ()) -> dict[str, str]:
    """Metadaten nach Recherche Abschnitt 5 und 10 Punkt 6: Title (Name ohne Endung, nur nach Schema wie E-g3),
    Author (Absender), Subject (Art und Titel), Keywords (Absender, Art, Jahr, Steuerjahre). Nie mehr (T-03-R3): keine
    Person, keine Betraege. Leer, wenn nichts bekannt ist."""
    felder = felder or {}
    aus: dict[str, str] = {}
    titel = titel_aus(pfad)
    if titel:
        aus["titel"] = titel
    absender = str(felder.get("absender") or "").strip()
    art = str(felder.get("was_ist_es") or felder.get("art") or "").strip()
    titel_feld = str(felder.get("titel") or "").strip()
    if absender:
        aus["autor"] = absender
    thema = " ".join(dict.fromkeys(w for w in (art, titel_feld) if w))
    if thema:
        aus["thema"] = thema
    worte = [absender, art, _jahr(felder), *(f"Steuerjahr {j}" for j in steuerjahre if str(j).strip())]
    if absender or art:
        aus["stichwoerter"] = ", ".join(dict.fromkeys(w for w in worte if w))
    return aus


def angaben_fuer(sicht: ae.Sicht, dokument: str, pfad: str) -> dict[str, str]:
    """Angaben eines Dokuments aus dem Register: Felder (neuestes Ereignis) und Steuerjahre (Markierung, 05g)."""
    steuer = sicht.markierungen(dokument).get("steuerrelevant") or {}
    return angaben(sicht.felder(dokument), pfad, list(steuer.get("jahre") or []))


def setze_metadaten(pdf: Path, ziel: Path, angaben_: dict[str, str]) -> Path | None:
    """Title, Author, Subject, Keywords in Info-Dictionary und XMP (synchron, pikepdf `open_metadata` im Python der
    ocrmypdf-Umgebung). Seiteninhalt und Bilddaten bleiben byte-gleich. None ohne pikepdf oder bei einem Fehler."""
    python = pikepdf_python()
    if python is None or not angaben_:
        return None
    try:
        lauf = subprocess.run([python, "-I", "-c", _METADATEN, str(Path(pdf).resolve()), str(Path(ziel).resolve()),
                               json.dumps(angaben_, ensure_ascii=True)], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=ZEIT_ANALYSE_S, check=False, env=_umgebung(ziel.parent))
    except (OSError, subprocess.TimeoutExpired):
        return None
    return ziel if lauf.returncode == 0 and ziel.is_file() else None


def lies_metadaten(pdf: Path) -> dict[str, dict[str, str]]:
    """{"info": {...}, "xmp": {...}} mit den Schluesseln von `angaben` (leer, wenn unlesbar)."""
    return _unterprozess(_METADATEN_LESEN, Path(pdf).resolve()) or {"info": {}, "xmp": {}}


def metadaten_aktuell(pdf: Path, soll: dict[str, str]) -> bool:
    """Tragen Info-Dictionary und XMP schon genau diese Angaben?"""
    ist = lies_metadaten(pdf)
    return all(ist["info"].get(k) == v and ist["xmp"].get(k) == v for k, v in soll.items())


def bilder_sha(pdf: Path) -> list[str] | None:
    """SHA-256 der Bilddaten aller Seiten (sortiert); ein Flate-Mantel um ein JPEG (`-O1`) wird abgezogen."""
    return _unterprozess(_BILDER_ENTPACKT, Path(pdf).resolve())


def verapdf_pruefen(pdf: Path | None, bau: Path) -> bool | None:
    """veraPDF `--flavour 2b` (Recherche Abschnitt 4): True gueltig, False ungueltig, None ohne veraPDF. Mit
    `pdf=None` nur: ist veraPDF da (True) oder nicht (None)?"""
    if shutil.which(VERAPDF) is None:
        return None
    if pdf is None:
        return True
    try:
        lauf = subprocess.run([VERAPDF, "--flavour", "2b", "--format", "text", str(Path(pdf).resolve())],
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=ZEIT_VERAPDF_S, check=False,
                              env=_umgebung(bau))
    except (OSError, subprocess.TimeoutExpired):
        return False
    zeilen = [z.strip() for z in lauf.stdout.decode("utf-8", errors="replace").splitlines() if z.strip()]
    return any(z.startswith("PASS") for z in zeilen) and not any(z.startswith("FAIL") for z in zeilen)


def _pdfa_bauen(eingang: Path, ziel: Path, bau: Path) -> None:
    """ocrmypdf ohne OCR (`--ocr-engine none --skip-text`), `--output-type pdfa-2 --pdfa-backend auto -O0`.

    Gemessen (03-05r, erfundene Seiten nach der Textschicht aus `baue`): `internal` reicht JPEG und 1-Bit
    (JBIG2) byte-gleich durch (RGB-JPEG, JPEG mit ICC, 1-Bit); CMYK besteht dort nicht («DeviceCMYK used with
    OutputIntent colour space RGB») und geht ueber Ghostscript, das bei `-O0` die JPEG-Bytes ebenfalls gleich laesst
    (1-Bit wuerde dort JBIG2 → CCITT, darum `internal` zuerst). Metadaten (Info, XMP) und Textschicht bleiben."""
    try:
        lauf = _lauf(["ocrmypdf", "-q", "--ocr-engine", "none", "--skip-text", "--output-type", "pdfa-2",
                      "--pdfa-backend", "auto", "-O0", str(eingang), str(ziel)], bau, ZEIT_OCR_S)
    except (OSError, subprocess.TimeoutExpired):
        raise _BauFehler from None
    if lauf.returncode != 0 or not ziel.is_file():
        raise _BauFehler


def pdfa_fassung(eingang: Path, bau: Path, dpi: list[float | None] | None = None) \
        -> tuple[Path | None, str | None, dict[str, Any]]:
    """Archivfassung PDF/A-2b (Recherche V8): (Fassung oder None, Grund, Werte).

    Nur wenn (a) veraPDF sie als 2b bestaetigt, (b) die Bilddaten byte-gleich sind oder die Seiten pixelgleich bzw.
    die Pruefung nach V4 gruen ist, (c) Text je Seite und Struktur (ausser der neuen Ausgabeabsicht) gleich bleiben.
    Ohne veraPDF wird gar nicht umgewandelt (`pdfa_ohne_verapdf`). Ausnahmen (signiert, verschluesselt, Formular,
    Anhaenge, digital) erreichen diese Funktion nie: gebaut werden nur Scans (`BAUBAR`)."""
    werte: dict[str, Any] = {"bilder_gleich": None}
    if verapdf_pruefen(None, bau) is None:
        return None, "pdfa_ohne_verapdf", werte
    af.lege_arbeitsordner_an(bau)
    ziel = bau / "pdfa.pdf"
    try:
        _pdfa_bauen(eingang, ziel, bau)
    except _BauFehler:
        return None, "pdfa_bau_fehler", werte
    vorher, nachher = bilder_sha(eingang), bilder_sha(ziel)
    werte["bilder_gleich"] = vorher is not None and vorher == nachher
    if not werte["bilder_gleich"]:
        werte["pixelgleich"] = _pixelgleich(eingang, ziel, bau)
        if not werte["pixelgleich"]:
            grund, geo = pruefe_bild_geometrisch(eingang, ziel, bau, winkelsuche=False, dpi=dpi)
            werte["geometrisch"] = [{k: w.get(k) for k in ("seite", "deckung", "rot") if k in w} for w in geo]
            if grund is not None:
                return None, "pdfa_bildtreue", werte
    if any(t["schlechter"] for t in text_je_seite(eingang, ziel)):
        return None, "pdfa_text", werte
    a_ein, a_neu = analysiere(eingang), analysiere(ziel)
    abweichung = struktur_abweichungen(a_ein, a_neu, []) if a_ein else ["unlesbar"]
    if a_ein and not (a_ein.get("struktur") or {}).get("ausgabeabsichten"):
        abweichung = [m for m in abweichung if m != "ausgabeabsichten"]      # die PDF/A-Ausgabeabsicht ist neu
    if abweichung:
        werte["struktur"] = abweichung
        return None, "pdfa_struktur", werte
    gueltig = verapdf_pruefen(ziel, bau)
    werte["verapdf"] = gueltig
    if gueltig is None:
        return None, "pdfa_ohne_verapdf", werte
    if not gueltig:
        return None, "pdfa_ungueltig", werte
    return ziel, None, werte


def archivfassung(neu: Path, bau: Path, soll: dict[str, str], dpi: list[float | None] | None) \
        -> tuple[Path, dict[str, Any]]:
    """Nach der gewaehlten Fassung: Metadaten setzen, dann PDF/A-2b versuchen (die Umwandlung behaelt Info und XMP,
    gemessen). Rueckgabe: die Fassung, die ersetzt, und die Protokollfelder `metadaten`, `pdfa`."""
    p: dict[str, Any] = {"metadaten": False}
    if not bau.is_dir():
        af.lege_arbeitsordner_an(bau)
    if soll:
        mit = setze_metadaten(neu, bau / "metadaten.pdf", soll)
        if mit is not None:
            neu, p["metadaten"] = mit, True
    fassung, grund, werte = pdfa_fassung(neu, bau / "pdfa", dpi)
    p["pdfa"] = {"grund": grund, **werte}
    return (fassung or neu), p


def nur_metadaten(x: dict[str, Any], kopie: Path, bau: Path, soll: dict[str, str], vorher: dict[str, Any],
                  art: str, bau_grund: str | None = None) -> dict[str, Any]:
    """Nur die Metadaten setzen (digitale PDFs, Nachfuehren nach einer Namenskorrektur, verworfener Bau): keine
    Lesung, kein ocrmypdf. Geprueft: der Seiteninhalt ist byte-gleich."""
    if metadaten_aktuell(kopie, soll):
        return {"grund": "metadaten_aktuell", **vorher}
    if not bau.is_dir():
        af.lege_arbeitsordner_an(bau)
    neu = setze_metadaten(kopie, bau / "metadaten.pdf", soll)
    if neu is None:
        return {"grund": "ohne_pikepdf", **vorher}
    inhalt = _unterprozess(_SEITEN_SHA, kopie.resolve())
    if not inhalt or inhalt != _unterprozess(_SEITEN_SHA, neu.resolve()) or bilder_sha(kopie) != bilder_sha(neu):
        return {"grund": "metadaten_inhalt", **vorher}
    fertig = bau / "neu.pdf"
    os.replace(neu, fertig)
    seiten = len(inhalt)
    protokoll = {"nur_metadaten": True, "metadaten": True, "klasse": art, "bau_grund": bau_grund,
                 "urteil_alt": vorher.get("urteil_alt"), "urteil_neu": vorher.get("urteil_alt"),
                 "seiten_alt": seiten, "seiten_neu": seiten, "groesse_neu": fertig.stat().st_size,
                 "lesung": "original", "pdfa": {"grund": None},
                 # Seiten byte-gleich: gemischt wie vorher (03-05m Diagnose, vorher zaehlte es als nicht gemischt)
                 "groessen_neu": bool(vorher.get("groessen_alt")),
                 "ausrichtung_neu": bool(vorher.get("ausrichtung_alt"))}
    return {"grund": None, "protokoll": protokoll, "neu": fertig, "sha_neu": um.inhalt_sha(fertig, False),
            "alt": kopie, "leerseiten": [], "drehung_offen": 0, "verworfen": [], "zaehler": Counter(),
            "nur_metadaten": True, "nachgefuehrt": bool(x.get("nur_metadaten")), "bau_grund": bau_grund, **vorher}


# --- Auswahl -------------------------------------------------------------------------------------------------------

def _vorbereiten(wurzel: Path | str, basis: Path, umzug: Path) -> tuple[Path, Path, Path]:
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    umzug = um._arbeit(umzug)
    um.binde_umzug(umzug, wurzel)
    ae.nachtragen(bereich, umzug, wurzel)
    return wurzel, bereich, umzug


def _ordner(rel: str, archiv: str) -> str:
    rel = um.nfc(rel.strip("/"))
    try:
        teile = um._teile(rel)
    except um.Abgewiesen:
        raise Abbruch("der Ordner ist ungueltig.") from None
    if teile[0] == archiv:
        raise Abbruch("das Archiv wird nicht verbessert.")
    return "/".join(teile)


BENANNT = ("sicher", "unsicher")      # Ergebnis der Stufe benennen, das einen Namen aus dem Register bedeutet


def benannte(sicht: ae.Sicht) -> set[str]:
    """Dokumente, deren neueste Stufe `benennen` ueber alle Versionen einen Namen ergab (sicher oder unsicher).

    Ueber das Dokument (03-05c): eine verbesserte Fassung gilt als benannt, ohne eigene Stufe `benennen`.
    """
    ergebnis = set()
    for dokument in sicht.dokumente():
        benennen = sicht.stufen(dokument).get("benennen")
        if benennen and benennen[0]["daten"].get("ergebnis") in BENANNT:
            ergebnis.add(dokument)
    return ergebnis


def auswahl(wurzel: Path, bereich: Path, umzug: Path, rel: str, anzahl: int | None) \
        -> tuple[list[dict[str, Any]], Counter]:
    """Aktuelle Exemplare unter REL mit Endung .pdf, ohne Archiv, Platzhalter, schon Verbessertes, Zurueckgenommenes
    und ohne Namen aus dem Register (`nicht_benannt`).
    """
    archiv = um.archivname(umzug)
    rel = _ordner(rel, archiv)
    um.inventar(wurzel, umzug)
    ae.nachtragen(bereich, umzug, wurzel)
    sicht = ae.Sicht(ae.lies(bereich)[0])
    # Verbessern ist die letzte Stufe je Themenordner (nach Benennen und Einordnen): ohne Namen aus dem Register,
    # oder einen Namen vom Nutzer, bleibt die Datei, wie sie ist. Alles ueber das Dokument (03-05c).
    mit_namen = benannte(sicht)
    # 03-05r: ein aus einem Bild umgewandeltes PDF ist eine spaetere Version, aber noch nicht verbessert
    umgewandelt = _umgewandelte(bereich)
    zahlen: Counter = Counter()
    gewaehlt = []
    for x in sorted(sicht.aktuelle(), key=lambda x: um.nfc(x["pfad"])):
        pfad = um.nfc(x["pfad"])
        if not (pfad == rel or pfad.startswith(rel + "/")) or not pfad.lower().endswith(".pdf"):
            continue
        if x["konflikt"]:
            zahlen["konflikt"] += 1
            continue
        dokument = sicht.dokument(x["exemplar"])
        x = {**x, "angaben": angaben_fuer(sicht, dokument, x["pfad"])}
        if dokument != x["exemplar"] and x["sha256"] not in umgewandelt:
            # eine spaetere Version: schon verbessert; nur die Metadaten werden nachgefuehrt (Namenskorrektur, 05r)
            if not _nachfuehren(wurzel, x, sicht, dokument):
                zahlen["schon_verbessert"] += 1
                continue
            x["nur_metadaten"] = True
        if sicht.versionen(dokument)[-1] != x["exemplar"]:
            # Je Datei zurueckgenommen: das Original liegt wieder ausserhalb des Archivs; nie still erneut
            # verbessern (W2).
            zahlen["zurueckgenommen"] += 1
            continue
        if dokument not in mit_namen and x.get("herkunft") != "nutzer":
            zahlen["nicht_benannt"] += 1
            continue
        try:
            st = os.lstat(um._innen(wurzel, x["pfad"]))
        except (OSError, um.Abgewiesen):
            zahlen["fehlt"] += 1
            continue
        if um.ist_platzhalter(st):
            zahlen["platzhalter"] += 1
            continue
        gewaehlt.append(x)
    if anzahl is not None:
        gewaehlt = gewaehlt[:anzahl]
    zahlen["dateien"] = len(gewaehlt)
    return gewaehlt, zahlen


def _umgewandelte(bereich: Path) -> set[str]:
    return {str(e["daten"].get("sha_pdf")) for e in ae.lies(bereich)[0] if e["art"] == "umgewandelt"}


def _nachfuehren(wurzel: Path, x: dict[str, Any], sicht: ae.Sicht, dokument: str) -> bool:
    """Braucht die neueste Version neue Metadaten (Name oder Felder geaendert)? Platzhalter werden nie gelesen."""
    if not x["angaben"] or sicht.versionen(dokument)[-1] != x["exemplar"]:
        return False
    try:
        datei = um._innen(wurzel, x["pfad"])
        if um.ist_platzhalter(os.lstat(datei)):
            return False
    except (OSError, um.Abgewiesen):
        return False
    return not metadaten_aktuell(datei, x["angaben"])


def _neuer_ordner(bereich: Path, praefix: str) -> Path:
    ordner = bereich / ORDNER / f"{praefix}-{time.time_ns()}"
    af.lege_arbeitsordner_an(ordner)
    return ordner


def _stand(wurzel: Path, bereich: Path) -> dict[str, Any]:
    """Stand von `aufbereiten` (Drehung je Seite); fehlt er, wird keine Drehung bestaetigt."""
    with auf.arbeitsort(wurzel, bereich):
        return auf.lade_stand(wurzel)["dokumente"]


def _bearbeite_alle(gewaehlt: list[dict[str, Any]], wurzel: Path, ordner: Path, leer: bool, zahlen: Counter,
                    bauer: Callable[..., Path] | None) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    ergebnisse = []
    bereich = ordner.parent.parent
    dokumente = _stand(wurzel, bereich)
    sicht = ae.Sicht(ae.lies(bereich)[0])
    for nr, x in enumerate(gewaehlt):
        erg = bearbeite(x, wurzel, ordner / f"{nr:05d}", leer, bauer, dokumente.get(x["sha256"]),
                        bereich / "seiten", referenz=referenz_lesungen(sicht, bereich, x["sha256"]))
        if erg.get("nur_metadaten"):
            zahlen["nur_metadaten"] += 1
            zahlen["metadaten_nachgefuehrt"] += bool(erg.get("nachgefuehrt"))
            if erg.get("bau_grund"):
                zahlen[erg["bau_grund"]] += 1
        else:
            zahlen["ersetzen" if erg["grund"] is None else erg["grund"]] += 1
        if erg.get("klasse") == "schon_ocr" and not x.get("nur_metadaten"):
            zahlen["schon_ocr_gebaut"] += 1
        p = erg.get("protokoll") or {}
        zahlen["ohne_zweiten_renderer"] += p.get("zweiter_renderer") is False
        zahlen["drehung_offen"] += int(erg.get("drehung_offen") or 0)       # Seiten mit unbestimmter Lage
        if p.get("lesung"):
            zahlen[f"lesung_{p['lesung'] if erg['grund'] is None else 'original'}"] += 1
        zahlen["osd_widerspruch"] += any(o.get("widerspruch") for o in p.get("osd") or [])
        zahlen["begradigt"] += bool(p.get("begradigt")) and erg["grund"] is None
        zahlen["zugeschnitten"] += bool(p.get("zugeschnitten")) and erg["grund"] is None
        zahlen["verkleinert"] += bool(p.get("verkleinert")) and erg["grund"] is None
        zahlen.update(erg.get("zaehler") or {})
        for v in erg.get("verworfen") or []:
            zahlen[f"verworfen_{v}"] += 1
        ergebnisse.append((x, erg))
    return ergebnisse


MESS = "m:"                           # Schluessel der Messzeile in den Zahlen (nicht in der Zeile `Dateien`)
GEMISCHT = ("groessen", "ausrichtung")                         # Zeile: gemischte_<art>=vorher→nachher
MESS_STUFE = {"sauber": "sauber", "brauchbar": "mittel"}      # sonst schlecht (auch keine oder defekte Textschicht)


def messe(zahlen: Counter, ergebnisse: list[tuple[dict[str, Any], dict[str, Any]]], ersetzt: set[int]) -> None:
    """Zahlen der Messzeile (nur Zahlen, Urteile aus `lokal_qualitaet`) in `zahlen` unter `MESS` nachtragen.

    `ersetzt`: Indizes der Ergebnisse, deren neue Fassung veroeffentlicht wurde (bei der Probe: wuerde ersetzt).
    """
    for i, (_x, e) in enumerate(ergebnisse):
        p = e.get("protokoll") or {}
        vorher = MESS_STUFE.get(e.get("urteil_alt"), "schlecht")
        groesse = int(e.get("groesse_alt") or 0)
        zahlen[MESS + "dokumente"] += 1
        zahlen[MESS + "groesse_vorher"] += groesse
        zahlen[MESS + f"vorher_{vorher}"] += 1
        for v in e.get("verworfen") or []:
            zahlen[MESS + f"verworfen_{v}"] += 1
        for art in GEMISCHT:
            zahlen[MESS + f"{art}_vorher"] += bool(e.get(f"{art}_alt"))
        # 03-05m Diagnose: Gegenprobe der Drehung und zweiter Renderer auch im Durchlauf sichtbar
        zahlen[MESS + "osd_widerspruch"] += any(o.get("widerspruch") for o in p.get("osd") or [])
        zahlen[MESS + "ohne_zweiten_renderer"] += p.get("zweiter_renderer") is False
        if e.get("dpi_min"):
            alt_min = zahlen.get(MESS + "dpi_min")
            zahlen[MESS + "dpi_min"] = round(e["dpi_min"]) if not alt_min else min(alt_min, round(e["dpi_min"]))
        zahlen[MESS + f"lesung_{(p.get('lesung') or 'original') if i in ersetzt else 'original'}"] += 1
        pdfa = p.get("pdfa") or {}
        if pdfa.get("grund"):
            zahlen[MESS + "pdfa_verworfen_" + str(pdfa["grund"]).removeprefix("pdfa_")] += 1
        if e.get("klasse") == "schon_ocr" and not e.get("nachgefuehrt"):
            zahlen[MESS + "schon_ocr_gebaut"] += 1
            zahlen[MESS + ("schon_ocr_ersetzt" if i in ersetzt and not e.get("nur_metadaten")
                           else "schon_ocr_belassen")] += 1
        # Plan B: je Dokument entweder eine neue Textschicht oder genau ein Grund `nicht_gebaut_<grund>`
        gebaut = i in ersetzt and not e.get("nur_metadaten") and not p.get("nur_metadaten")
        if gebaut:
            zahlen[MESS + "mit_textschicht"] += 1
        else:
            g = e.get("nicht_gebaut") or e.get("bau_grund") or (e.get("klasse") if e.get("nur_metadaten") else None) \
                or e.get("grund") or e.get("behalten") or "nicht_angewendet"
            zahlen[MESS + f"nicht_gebaut_{g}"] += 1
        abdeckung = p.get("abdeckung_min") if gebaut else e.get("abdeckung_min")
        if abdeckung is not None:
            wert = round(100 * abdeckung)
            alt_min = zahlen.get(MESS + "abdeckung_min_")
            zahlen[MESS + "abdeckung_min_"] = wert if alt_min is None else min(alt_min, wert)
        if gebaut:
            u = p.get("zahlen_unsicher") or {}
            for k in ("betraege", "nummern", "seiten"):
                zahlen[MESS + f"unsicher_{k}"] += int(u.get(k) or 0)
            zahlen[MESS + "unsicher_dokumente"] += bool(u.get("betraege") or u.get("nummern"))
        if i in ersetzt:
            zahlen[MESS + "metadaten"] += bool(p.get("metadaten"))
            zahlen[MESS + "pdfa"] += bool(pdfa) and pdfa.get("grund") is None and not p.get("nur_metadaten")
            zahlen[MESS + "ersetzt"] += 1
            zahlen[MESS + f"nachher_{MESS_STUFE.get(p.get('urteil_neu'), 'schlecht')}"] += 1
            zahlen[MESS + "groesse_nachher"] += int(p.get("groesse_neu") or 0)
            zahlen[MESS + "gedreht"] += int(any(p.get("gedreht") or []))
            for art in GEMISCHT:          # ohne Wert im Protokoll: Seiten unveraendert, wie vorher
                zahlen[MESS + f"{art}_nachher"] += bool(p.get(f"{art}_neu", e.get(f"{art}_alt")))
            for schritt in ("begradigt", "zugeschnitten", "verkleinert"):
                zahlen[MESS + schritt] += bool(p.get(schritt))
        else:
            for art in GEMISCHT:
                zahlen[MESS + f"{art}_nachher"] += bool(e.get(f"{art}_alt"))
            zahlen[MESS + f"nachher_{vorher}"] += 1
            zahlen[MESS + "groesse_nachher"] += groesse
            zahlen[MESS + f"behalten_{e.get('grund') or e.get('behalten') or 'nicht_angewendet'}"] += 1


def messzeile(zahlen: Counter) -> str:
    """`Verbessern: dokumente=… ersetzt=… sauber=a→b mittel=c→d schlecht=e→f gedreht=… groesse_vorher=…
    groesse_nachher=… begradigt=… zugeschnitten=… verkleinert=… gemischte_groessen=a→b gemischte_ausrichtung=a→b
    dpi_min=… verworfen_<grund>=… (feste Liste `VERWORFEN`) lesung_<wahl>=… … osd_widerspruch=…
    ohne_zweiten_renderer=… behalten_<grund>=…` (03-05k, erweitert 03-05q, 05l und die Diagnose zu Referenzlauf 3;
    nur Zahlen).
    `dpi_min`: kleinste effektive Bildaufloesung aller Seiten, `-` ohne Bildseite."""
    def m(name: str) -> int:
        return int(zahlen[MESS + name])
    teile = [f"dokumente={m('dokumente')}", f"ersetzt={m('ersetzt')}",
             *(f"{st}={m('vorher_' + st)}\u2192{m('nachher_' + st)}" for st in ("sauber", "mittel", "schlecht")),
             f"gedreht={m('gedreht')}", f"groesse_vorher={m('groesse_vorher')}",
             f"groesse_nachher={m('groesse_nachher')}",
             *(f"{st}={m(st)}" for st in ("begradigt", "zugeschnitten", "verkleinert")),
             *(f"gemischte_{g}={m(g + '_vorher')}\u2192{m(g + '_nachher')}" for g in GEMISCHT),
             f"dpi_min={m('dpi_min') or '-'}",
             *(f"verworfen_{g}={m('verworfen_' + g)}" for g in VERWORFEN),
             *(f"lesung_{g}={m('lesung_' + g)}" for g in LESUNGEN),
             *(f"{g}={m(g)}" for g in ("metadaten", "pdfa", "schon_ocr_gebaut", "schon_ocr_ersetzt",
                                       "schon_ocr_belassen", "osd_widerspruch", "ohne_zweiten_renderer",
                                       "mit_textschicht")),
             f"abdeckung_min={zahlen.get(MESS + 'abdeckung_min_', '-')}"]
    for vorsilbe in ("pdfa_verworfen_", "behalten_", "nicht_gebaut_"):
        teile += [f"{k.removeprefix(MESS)}={v}" for k, v in sorted(zahlen.items())
                  if k.startswith(MESS + vorsilbe) and v]
    return "Verbessern: " + " ".join(teile)


def zahlen_zeile(zahlen: Counter) -> str:
    """`Zahlen: unsicher=… betraege=… nummern=… seiten=… dokumente=…` (Plan B: Zahlen, die Tesseract und Vision
    verschieden lesen; nur Zaehler, nie Werte)."""
    def m(name: str) -> int:
        return int(zahlen[MESS + "unsicher_" + name])
    return (f"Zahlen: unsicher={m('betraege') + m('nummern')} betraege={m('betraege')} nummern={m('nummern')} "
            f"seiten={m('seiten')} dokumente={m('dokumente')}")


def schreibe_unsicher(bereich: Path, sha: str, stellen: list[dict[str, Any]]) -> str | None:
    """Die unsicheren Stellen einer Fassung lokal unter `lesungen/unsicher/<sha>.json` (Seite, Box, beide Lesungen;
    nie im Ereignis, nie am Bildschirm). Rueckgabe: Pfad relativ zum Arbeitsbereich oder None ohne Stellen."""
    if not stellen:
        return None
    ordner = Path(bereich) / ll.ORDNER / "unsicher"
    if not ordner.is_dir():
        af.lege_arbeitsordner_an(ordner)
    ziel = ordner / f"{sha}.json"
    auf._schreibe(ziel, json.dumps({"sha256": sha, "stellen": stellen}, ensure_ascii=False).encode("utf-8"))
    return ziel.relative_to(bereich).as_posix()


def _schreibe_protokoll(bereich: Path, sha: str, daten: dict[str, Any]) -> str:
    ordner = bereich / ORDNER / "pruefung"
    if not ordner.is_dir():
        af.lege_arbeitsordner_an(ordner)
    ziel = ordner / f"{sha}.json"
    if not ziel.exists():
        auf._schreibe(ziel, json.dumps(daten, ensure_ascii=True, indent=1).encode("ascii"))
        os.chmod(ziel, 0o400)
    return f"{ORDNER}/pruefung/{sha}.json"


def _vorschlag(wurzel: Path, bereich: Path, gruppen: list[dict[str, Any]], kennzahl: dict[str, Any] | None) -> Path:
    pfade = [p for g in gruppen for s in g["schritte"] for p in (s.get("alt"), s["neu"]) if p]
    liste = ae.lies(bereich)[0]
    stand = [e["id"] for e in liste if e["art"] == "inventarstand"]
    return aa.schreibe_vorschlag(bereich, {
        "schema": aa.SCHEMA_VORSCHLAG, "art": ART, "wurzel": str(wurzel), "wurzel_id": bereich.name,
        "umfang": sorted({um._teile(p)[0] for p in pfade}), "codestand": ae.codestand(), "modell": "",
        "erstellt_ns": time.time_ns(), "inventar_ereignis": stand[-1] if stand else None, "kennzahl": kennzahl,
        "gruppen": gruppen})


def schreibe_pruefung(x: dict[str, Any], erg: dict[str, Any], bereich: Path, stand: dict[str, str]) -> str:
    """Das Pruefprotokoll der neuen Fassung (`verbessern/pruefung/<sha_neu>.json`, einmal, 0400); Rueckgabe: Pfad
    relativ zum Arbeitsbereich."""
    return _schreibe_protokoll(bereich, erg["sha_neu"], {
        "schema": SCHEMA_PRUEFUNG, "sha_alt": x["sha256"], "sha_neu": erg["sha_neu"], "exemplar": x["exemplar"],
        "werkzeuge": stand, "zeit_ns": time.time_ns(), "original": f"{aa.ORIGINALE}/{x['sha256']}.pdf",
        **erg["protokoll"]})


def _gruppe(x: dict[str, Any], erg: dict[str, Any], wurzel: Path, bereich: Path, archiv: str, belegt: set[str],
            stand: dict[str, str], ziel: str | None = None, pruefung: str | None = None,
            zusatz: dict[str, Any] | None = None) -> dict[str, Any]:
    """Eine Gruppe `verbessern`: Original nach `<Archiv>/verbessert/<Ziel>`, neue Fassung an das Ziel.

    `ziel` (03-05m F-1): der Soll-Pfad der Stufe entscheidung; so wird das Dokument im Durchlauf in einer Gruppe
    verbessert und abgelegt (Vorgabe: der heutige Pfad, Einzelbefehl `verbessern`). `pruefung`: schon geschriebenes
    Protokoll (Durchlauf, Stufe 6), sonst wird es hier geschrieben. `zusatz`: der Zusatz der Ablage aus der
    Entscheidung (Herkunft, Felder, Urteil), damit die neue Fassung Name und Herkunft wie nach `ablegen` traegt."""
    ziel = ziel or x["pfad"]
    zusatz = dict(zusatz or {})
    archivpfad = um._freier_ort(wurzel, f"{archiv}/verbessert/{ziel}", belegt)
    herkunft = zusatz.get("herkunft") or x.get("herkunft") or "alt"
    protokoll = pruefung or schreibe_pruefung(x, erg, bereich, stand)
    weg = um.nfc(ziel) != um.nfc(x["pfad"])
    return {"id": uuid.uuid4().hex, "art": ART, "schritte": [
        {"op": "verschiebe", "exemplar": x["exemplar"], "alt": x["pfad"], "neu": archivpfad, "sha256": x["sha256"],
         "groesse": int(x["groesse"]), "grund": "verbessert", "zusatz": {"herkunft": herkunft}},
        {"op": "veroeffentliche", "quelle": str(Path(erg["neu"]).relative_to(bereich)), "neu": ziel,
         "sha256": erg["sha_neu"], "grund": "verbessert",
         "zusatz": {**zusatz, "herkunft": herkunft, "pruefung": protokoll, "werkzeugstand": stand["modul"],
                    "beziehung": {"art": "verbessert", "alt": {"sha256": x["sha256"], "exemplar": x["exemplar"]}}}}],
        "soll": [{"pfad": ziel, "sha256": erg["sha_neu"]}, {"pfad": archivpfad, "sha256": x["sha256"]}],
        "nicht_mehr": [{"pfad": x["pfad"]}] if weg else []}


def markiere_leerseiten(bereich: Path, ergebnisse: list[tuple[dict[str, Any], dict[str, Any]]], ersetzt: set[int],
                        mit_leerseiten: bool, zahlen: Counter) -> None:
    """B20: erkannte Leerseiten als Ereignis `markierung` {dokument, art leerseite, seiten, grund verbessern, aktiv,
    entfernt} am Dokument; dieselbe aktive Markierung wird nicht wiederholt. `entfernt` nur, wenn die Fassung ohne
    die Seiten veroeffentlicht wurde (Schalter `--leerseiten`). Die Probe markiert nicht.
    """
    neu = [(i, x, e) for i, (x, e) in enumerate(ergebnisse) if e.get("leerseiten")]
    if not neu:
        return
    sicht = ae.Sicht(ae.lies(bereich)[0])
    with ae.Schreiber(bereich, bereich.name, ART) as s:
        for i, x, e in neu:
            dokument = sicht.dokument(x["exemplar"])
            daten = {"dokument": dokument, "exemplar": x["exemplar"], "sha256": x["sha256"], "art": "leerseite",
                     "seiten": list(e["leerseiten"]), "grund": ART, "aktiv": True,
                     "entfernt": bool(mit_leerseiten and i in ersetzt and not e.get("nur_metadaten"))}
            vorher = sicht.markierungen(dokument).get("leerseite")
            if vorher and all(vorher.get(k) == daten[k] for k in ("seiten", "entfernt")):
                continue
            s.schreibe("markierung", daten)
            zahlen["leerseite_markiert"] += 1


def merke_rohlesungen(bereich: Path, ergebnisse: list[tuple[dict[str, Any], dict[str, Any]]],
                      ersetzt: set[int]) -> None:
    """03-05s: je abgelegter Rohlesung von `verbessern` ein Ereignis `rohlesung` (nur Kennzahlen). `gewaehlt`: die
    Lesung der Textschicht der gewaehlten Fassung; `fassung_sha256` nur, wenn diese Fassung uebernommen wurde."""
    eintraege = []
    for i, (_x, e) in enumerate(ergebnisse):
        p = e.get("protokoll") or {}
        for r in e.get("rohe") or []:
            gewaehlt = (r["zweck"] == "textschicht" and e.get("grund") is None and p.get("lesung") == r["leser"])
            daten = {**r, "gewaehlt": gewaehlt}
            if gewaehlt and i in ersetzt and e.get("sha_neu"):
                daten["fassung_sha256"] = e["sha_neu"]
            eintraege.append(daten)
    if not eintraege:
        return
    with ae.Schreiber(bereich, bereich.name, ART) as s:
        for daten in eintraege:
            s.schreibe("rohlesung", daten)


def merke_unsicher(bereich: Path, ergebnisse: list[tuple[dict[str, Any], dict[str, Any]]], ersetzt: set[int]) -> None:
    """Plan B: je uebernommener Fassung mit unsicheren Zahlen die lokale Datei (`schreibe_unsicher`) und ein Ereignis
    `zahlen_unsicher` nur mit Zaehlern und dem Dateiverweis, nie Werte."""
    eintraege = []
    for i in sorted(ersetzt):
        _x, e = ergebnisse[i]
        stellen = e.get("unsicher") or []
        if not stellen or not e.get("sha_neu"):
            continue
        datei = schreibe_unsicher(bereich, e["sha_neu"], stellen)
        z = (e.get("protokoll") or {}).get("zahlen_unsicher") or {}
        eintraege.append({"sha256": e["sha_neu"], "betraege": int(z.get("betraege") or 0),
                          "nummern": int(z.get("nummern") or 0), "seiten": int(z.get("seiten") or 0), "datei": datei})
    if not eintraege:
        return
    with ae.Schreiber(bereich, bereich.name, ART) as s:
        for daten in eintraege:
            s.schreibe("zahlen_unsicher", daten)


def merke_messung(bereich: Path, ergebnisse: list[tuple[dict[str, Any], dict[str, Any]]], ersetzt: set[int]) -> None:
    """Je ersetzter Datei das Urteil der Textschicht vorher und nachher als Ereignis `messung` (wie `messen`), damit
    die Selbstmessung (`korrekturen --probe`, 05n, Zeile `Textschicht:`) dieselben Zahlen zeigt wie die Zeile
    `Verbessern:`."""
    if not ersetzt:
        return
    bekannt = {(e["daten"].get("sha256"), e["daten"].get("urteil")) for e in ae.lies(bereich)[0]
               if e["art"] == "messung"}
    with ae.Schreiber(bereich, bereich.name, ART) as s:
        for i in sorted(ersetzt):
            x, e = ergebnisse[i]
            p = e["protokoll"]
            for sha, urteil_, seiten in ((x["sha256"], e.get("urteil_alt"), p.get("seiten_alt")),
                                         (e["sha_neu"], p.get("urteil_neu"), p.get("seiten_neu"))):
                if urteil_ and (sha, urteil_) not in bekannt:
                    s.schreibe("messung", {"sha256": sha, "urteil": urteil_, "seiten": seiten})


# --- Befehle -------------------------------------------------------------------------------------------------------

def verbessern(wurzel: Path | str, rel: str, basis: Path, umzug: Path, sicherung: Path | None = None,
               anzahl: int | None = None, mit_leerseiten: bool = False,
               bauer: Callable[..., Path] | None = None) -> tuple[Counter, Counter]:
    """Bauen, pruefen, Vorschlag der Art verbessern, anwenden. (Zahlen je Datei, Zahlen des Anwendens)."""
    pruefe_werkzeuge()
    wurzel, bereich, umzug = _vorbereiten(wurzel, basis, umzug)
    gewaehlt, zahlen = auswahl(wurzel, bereich, umzug, rel, anzahl)
    ergebnisse = _bearbeite_alle(gewaehlt, wurzel, _neuer_ordner(bereich, "bau"), mit_leerseiten, zahlen, bauer)
    ersetzen, gesehen = [], set()
    for i, (x, e) in enumerate(ergebnisse):
        if e["grund"] is not None:
            continue
        if e["sha_neu"] in gesehen:           # je neuer Inhalt hoechstens eine Veroeffentlichung
            zahlen["nur_metadaten" if e.get("nur_metadaten") else "ersetzen"] -= 1
            zahlen["gleicher_inhalt"] += 1
            e["behalten"] = "gleicher_inhalt"
            continue
        gesehen.add(e["sha_neu"])
        ersetzen.append((i, x, e))
    if not ersetzen:
        messe(zahlen, ergebnisse, set())
        merke_rohlesungen(bereich, ergebnisse, set())
        markiere_leerseiten(bereich, ergebnisse, set(), mit_leerseiten, zahlen)
        return zahlen, Counter({"gruppen": 0})
    stand = werkzeugstand()
    archiv, belegt = um.archivname(umzug), set()
    gruppen = {i: _gruppe(x, e, wurzel, bereich, archiv, belegt, stand) for i, x, e in ersetzen}
    datei = _vorschlag(wurzel, bereich, list(gruppen.values()), {k: int(v) for k, v in zahlen.items()})
    angewendet = aa.anwenden(datei, basis, umzug, sicherung, melde=_melde_zahlen)
    fertig = {e["daten"].get("gruppe") for e in ae.lies(bereich)[0]
              if e["art"] == "gruppe" and e["daten"].get("ergebnis") == "angewendet"}
    ersetzt = {i for i, g in gruppen.items() if g["id"] in fertig}
    messe(zahlen, ergebnisse, ersetzt)
    merke_messung(bereich, ergebnisse, ersetzt)
    merke_rohlesungen(bereich, ergebnisse, ersetzt)
    merke_unsicher(bereich, ergebnisse, ersetzt)
    markiere_leerseiten(bereich, ergebnisse, ersetzt, mit_leerseiten, zahlen)
    return zahlen, angewendet


# --- Probe ---------------------------------------------------------------------------------------------------------

_STIL = """body{font:14px -apple-system,Helvetica,sans-serif;margin:1.5em;color:#222}
table{border-collapse:collapse;margin:.5em 0 1.5em}td,th{border:1px solid #ccc;padding:3px 6px;vertical-align:top}
.bild{display:inline-block;margin:0 1em 1em 0;text-align:center}img{border:1px solid #999;max-width:330px}
.gut{color:#060}.nein{color:#a00}"""


def _png(datei: Path) -> str:
    with Image.open(datei) as bild:
        puffer = io.BytesIO()
        bild.save(puffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(puffer.getvalue()).decode("ascii")


def _bilder(pdf: Path, ziel: Path) -> list[str]:
    try:
        return [_png(d) for d in rendere(pdf, ziel, PROBE_DPI, bis=PROBE_SEITEN)]
    except _BauFehler:
        return []


def befunde(p: dict[str, Any]) -> list[str]:
    """Die drei Befunde der Pruefung als Saetze (Probe-Seite): Bild je Seite, qpdf, Text je Seite."""
    saetze = [f"Seite {s['seite']}: {'gleichwertig' if s['gleichwertig'] else 'nicht gleichwertig'} bei "
              f"{s['dpi']} dpi (Abweichung {s['max_abweichung']})" for s in p.get("seiten") or []]
    if "qpdf_neu" in p:
        saetze.append(f"qpdf --check: {p['qpdf_neu']} (Original: {p.get('qpdf_alt')})")
    if "lesung" in p:
        saetze.append(f"Lesung: {p['lesung']}")
        for name, k in (p.get("lesungen") or {}).items():
            masse_ = ", ".join(f"Seite {m['seite']} {m['urteil']} {m['guete']:.2f} ({m['woerter']} Woerter)"
                               for m in k["masse"])
            saetze.append(f"{name}: {k['grund'] or 'bestanden'}" + (f"; {masse_}" if masse_ else ""))
        saetze.append("Sauvola: " + ("ja" if p.get("sauvola") else "nein"))
    if "text_je_seite" in p:
        schlechter = [str(t["seite"]) for t in p["text_je_seite"] if t["schlechter"]]
        saetze.append("Text je Seite: " + (f"schlechter auf Seite {', '.join(schlechter)}" if schlechter
                                           else "nicht schlechter"))
    return saetze


def seite_probe(eintraege: list[dict[str, Any]], zahlen: Counter) -> str:
    teile = ["<!doctype html><html lang='de'><head><meta charset='utf-8'>",
             "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; img-src data:; "
             "style-src 'unsafe-inline'\">", f"<title>PDF verbessern: Probe</title><style>{_STIL}</style></head><body>",
             "<h1>PDF verbessern: Probe (nichts ersetzt)</h1><p>",
             " · ".join(f"{html.escape(k)}: {v}" for k, v in sorted(zahlen.items())), "</p>"]
    for e in eintraege:
        p = e.get("protokoll") or {}
        ergebnis = "würde ersetzt" if e["grund"] is None else f"bleibt ({e['grund']})"
        teile.append(f"<h2>{html.escape(e['pfad'])}</h2><p class='{'gut' if e['grund'] is None else 'nein'}'>"
                     f"{html.escape(ergebnis)}</p><table>")
        for schluessel in ("seiten_alt", "seiten_neu", "entfernt", "drehungen", "pixel_max", "urteil_alt",
                           "urteil_neu", "groesse_alt", "groesse_neu"):
            if schluessel in p:
                teile.append(f"<tr><th>{schluessel}</th><td>{html.escape(str(p[schluessel]))}</td></tr>")
        teile.append("</table>")
        teile.extend(f"<p>{html.escape(b)}</p>" for b in befunde(p))
        for nr, (vorher, nachher) in enumerate(zip(e.get("vorher", []), e.get("nachher", []) or [], strict=False),
                                               start=1):
            teile.append(f"<div class='bild'><img src='{vorher}' alt=''><br>Seite {nr} vorher</div>"
                         f"<div class='bild'><img src='{nachher}' alt=''><br>Seite {nr} nachher</div><br>")
    teile.append("</body></html>")
    return "".join(teile)


def messen_verbessern(wurzel: Path | str, rel: str, basis: Path, umzug: Path, anzahl: int | None = None,
                      mit_leerseiten: bool = False, bauer: Callable[..., Path] | None = None) -> tuple[Path, Counter]:
    """Bauen und pruefen wie `verbessern`, nichts ersetzen; Vorher/Nachher-Seite im Arbeitsbereich."""
    pruefe_werkzeuge()
    wurzel, bereich, umzug = _vorbereiten(wurzel, basis, umzug)
    gewaehlt, zahlen = auswahl(wurzel, bereich, umzug, rel, anzahl)
    ordner = _neuer_ordner(bereich, "probe")
    eintraege = []
    ergebnisse = _bearbeite_alle(gewaehlt, wurzel, ordner, mit_leerseiten, zahlen, bauer)
    for (x, erg), nr in zip(ergebnisse, range(len(gewaehlt)), strict=True):
        bau = ordner / f"{nr:05d}"
        eintrag = {"pfad": x["pfad"], **erg}
        if erg.get("neu") is not None:
            eintrag["vorher"] = _bilder(erg["alt"], bau / "probe-alt")
            eintrag["nachher"] = _bilder(erg["neu"], bau / "probe-neu")
        eintraege.append(eintrag)
    messe(zahlen, ergebnisse, {i for i, (_x, e) in enumerate(ergebnisse) if e["grund"] is None})
    merke_rohlesungen(bereich, ergebnisse, set())       # 03-05s: gelesen ist gelesen, auch in der Probe
    ziel = bereich / "verbessern-probe.html"
    if ziel.exists():
        verlauf = bereich / "verlauf"
        if not verlauf.is_dir():
            af.lege_arbeitsordner_an(verlauf)
        um.verschiebe_ohne_ueberschreiben(ziel, verlauf / f"verbessern-probe-{time.time_ns()}.html")
    auf._schreibe(ziel, seite_probe(eintraege, zahlen).encode("utf-8"))
    os.chmod(ziel, 0o600)
    return ziel, zahlen


# --- CLI -----------------------------------------------------------------------------------------------------------

def _melde_zahlen(text: str) -> None:
    """Meldungen von anwenden: Journalname und Zahlen (keine Dateinamen der Ablage)."""
    print(text)


def _zeile(titel: str, zahlen: Counter, schluessel: tuple[str, ...] | None = None) -> str:
    namen = schluessel or tuple(sorted(k for k, v in zahlen.items() if v and not k.startswith(MESS)))
    return f"{titel}: " + " ".join(f"{k}={zahlen[k]}" for k in namen)


def melde_probe(ziel: Path, zahlen: Counter) -> None:
    """Bildschirm nach `messen-verbessern` (auch ueber ablage_benennen): nur Zahlen, Messzeile zuletzt."""
    print(_zeile("Probe", zahlen))
    print(f"Seite: {ziel.name} im Arbeitsbereich (nichts ersetzt)")
    print(zahlen_zeile(zahlen))
    print(messzeile(zahlen))


def melde_lauf(zahlen: Counter, angewendet: Counter) -> None:
    """Bildschirm nach `verbessern`: Zahlen je Datei, des Anwendens, Messzeile zuletzt."""
    print(_zeile("Dateien", zahlen))
    print(_zeile("Anwenden", angewendet, ANWENDEN_ZAHLEN))
    print(zahlen_zeile(zahlen))
    print(messzeile(zahlen))


@contextlib.contextmanager
def _freigabe(datei: Path | None) -> Iterator[None]:
    """Nur fuer Tests: eine andere Freigabeliste fuer den ganzen Aufruf."""
    if datei is None:
        yield
        return
    vorher = af.FREIGABE
    af.FREIGABE = Path(datei)
    try:
        yield
    finally:
        af.FREIGABE = vorher


ANWENDEN_ZAHLEN = ("gruppen", "angewendet", "ausgelassen", "zurueckgerollt", "halb", "soll_abweichung")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Gescannte PDFs der Ablage verlustfrei verbessern (Plan 03-02g).")
    p.add_argument("--arbeit", type=Path, default=None, help=argparse.SUPPRESS)
    p.add_argument("--freigabe", type=Path, default=None, help=argparse.SUPPRESS)
    p.add_argument("--umzug", type=Path, default=None, help=argparse.SUPPRESS)
    befehle = p.add_subparsers(dest="befehl", required=True)
    for name, hilfe in (("messen-verbessern", "Probe: bauen und pruefen, nichts ersetzen, Vorher/Nachher-Seite"),
                        ("verbessern", "bauen, pruefen, ersetzen (Original ins Archiv)")):
        teil = befehle.add_parser(name, help=hilfe)
        teil.add_argument("wurzel", type=Path)
        teil.add_argument("--ordner", required=True, help="Ordner relativ zur WURZEL")
        teil.add_argument("--anzahl", type=int, default=None, help="hoechstens so viele Dateien")
        teil.add_argument("--leerseiten", action="store_true",
                          help="leere Rueckseiten nach strenger Regel entfernen (sonst nur markiert)")
        if name == "verbessern":
            teil.add_argument("--sicherung", type=Path, default=None, help="Vollsicherung ausserhalb der Cloud")
    a = p.parse_args(argv)
    basis = a.arbeit or auf.ARBEIT_ABLAGE
    umzug = a.umzug or um.ARBEIT
    try:
        with _freigabe(a.freigabe):
            if a.befehl == "messen-verbessern":
                ziel, zahlen = messen_verbessern(a.wurzel, a.ordner, basis, umzug, a.anzahl, a.leerseiten)
                melde_probe(ziel, zahlen)
                return 0
            zahlen, angewendet = verbessern(a.wurzel, a.ordner, basis, umzug, a.sicherung, a.anzahl, a.leerseiten)
            melde_lauf(zahlen, angewendet)
            return aa.exitcode(angewendet)
    except aa.Halt as exc:
        print(f"Halt: {exc}")
        return 5
    except Abbruch as exc:
        print(f"Abbruch: {exc}")
        return 2
    except KeyboardInterrupt:
        print("Abgebrochen; nichts Halbes unter der Wurzel.")
        return 130
    except Exception as exc:  # noqa: BLE001 - kein Traceback: er kann Dateinamen enthalten
        print(f"Abbruch: {type(exc).__name__}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
