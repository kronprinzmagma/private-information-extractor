"""Textquelle (Phase 02, Plan 02-03): Textebene, OCR und Bild einer PDF, lokal und ohne Modell.

Dieses Modul schwaerzt nichts und ruft nichts im Netz auf: fremde PDFs gehen nur durch
pypdf (in einem Unterprozess), Ghostscript und Tesseract, ohne Shell, mit absolutem
Pfad, mit Zeitlimit und mit verworfenem stderr. Fehler werden nur nach Art gezaehlt
(«kaputt», «verschluesselt», «zeitlimit», «werkzeug_fehlt», «ocr_fehler»), nie mit Text.

Die zwei Lesungen bleiben getrennt: die Textebene (Seiten 1, 2 und die letzte, Seitenwechsel
als Form Feed) und der OCR-Text (Seite 1, bei kurzer Textebene auch Seite 2).
`lies_fuer` waehlt je Dokument den Weg: Textebene, wenn sie brauchbar ist und einen Absender
ergibt, sonst OCR (Weiche 2 in 02-MESSUNG.md).
"""

from __future__ import annotations

import contextlib
import json
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

ZEIT_SEITE_S = 60            # je OCR-Seite und je Bild
ZEIT_DOKUMENT_S = 180        # je Dokument, die Textebene (pypdf) eingerechnet
KURZ_TEXTEBENE = 400         # weniger Zeichen: auch Seite 2 lesen
OCR_DPI = 300
BILD_DPI = 150
OCR_SPRACHEN = "deu+fra+eng"
MIN_BUCHSTABEN = 25          # darunter: keine Textebene
GENUG_BUCHSTABEN = 80        # darunter: schlechte (zu duenne) Textebene
BRAUCHBAR_WORTANTEIL = 0.6   # Anteil plausibler Woerter
BRAUCHBAR_BUCHSTABENANTEIL = 0.55

_VOKALE = frozenset("aeiouyäöüéèàâêîôûáíóúìò")

# Laeuft mit `python -I -c`: nur pypdf, kein Code aus diesem Projekt. Die Antwort ist ein JSON-Objekt
# mit Seitenzahl und Text der Seiten 1, 2 und der letzten, oder nur einer Fehlerart.
_TEXT_SKRIPT = r"""
import json, sys
from pypdf import PdfReader

def antwort(daten):
    sys.stdout.write(json.dumps(daten))

try:
    leser = PdfReader(sys.argv[1])
    if leser.is_encrypted:
        try:
            offen = leser.decrypt("")
        except Exception:
            offen = 0
        if not offen:
            antwort({"fehler": "verschluesselt"})
            sys.exit(0)
    n = len(leser.pages)
    wahl = sorted({0, 1, n - 1} & set(range(n)))
    texte = []
    for i in wahl:
        try:
            texte.append(leser.pages[i].extract_text() or "")
        except Exception:
            texte.append("")
    antwort({"seiten": n, "texte": texte})
except Exception:
    antwort({"fehler": "kaputt"})
"""

FEHLER_ARTEN = frozenset({"kaputt", "verschluesselt", "zeitlimit", "werkzeug_fehlt", "ocr_fehler"})
UNLESBAR = frozenset({"kaputt", "verschluesselt"})


@dataclass(frozen=True)
class Lesung:
    """Was eine PDF hergibt. Textebene und OCR bleiben getrennt.

    textebene:  Text der Seiten 1, 2 und der letzten, Seitenwechsel als Form Feed.
    ocr:        OCR-Text der Seite 1 (und 2), Seitenwechsel als Form Feed; leer, wenn nicht gelesen.
    qualitaet:  «brauchbar», «schlecht» oder «keine» (die Textebene betreffend).
    seiten:     Seitenzahl, 0 wenn nicht lesbar.
    bild:       PNG der Seite 1 in Graustufen, nur auf Wunsch.
    fehler:     Fehlerarten (keine Texte), in der Reihenfolge des Auftretens.
    pruef_ocr:  OCR-Text der Seite 1, nur bei Verdacht gelesen; er geht nie an ein Modell.
    """

    textebene: str = ""
    ocr: str = ""
    qualitaet: str = "keine"
    seiten: int = 0
    bild: bytes | None = None
    fehler: tuple[str, ...] = ()
    pruef_ocr: str = ""

    @property
    def unlesbar(self) -> bool:
        return any(f in UNLESBAR for f in self.fehler)


@dataclass(frozen=True)
class Gelesen:
    """Ergebnis von `lies_fuer`: der Text, auf dem der Vorschlag beruht, der Vorschlag und der Weg."""

    text: str
    vorschlag: Any
    weg: str            # «textebene», «ocr» oder «keine»
    lesung: Lesung
    zweit: str | None = None    # die andere Lesung (Textebene zum OCR-Text), wenn es beide gibt und `mit_zweiter`


def qualitaet(text: str) -> str:
    """Taugt die Textebene zum Lesen? «keine» (kaum Buchstaben), «schlecht» (duenn oder Zeichensalat), «brauchbar».

    Schlecht: weniger als GENUG_BUCHSTABEN Buchstaben, weniger als 55 % Buchstaben unter den
    nichtleeren Zeichen oder weniger als 60 % plausible Woerter (mindestens drei Buchstaben, ein Vokal).
    """
    zeichen = [c for c in text if not c.isspace()]
    buchstaben = sum(1 for c in zeichen if c.isalpha())
    if buchstaben < MIN_BUCHSTABEN:
        return "keine"
    if buchstaben < GENUG_BUCHSTABEN or buchstaben / len(zeichen) < BRAUCHBAR_BUCHSTABENANTEIL:
        return "schlecht"
    woerter = re.findall(r"[^\W\d_]{2,}", text)
    plausibel = [w for w in woerter if len(w) >= 3 and any(c in _VOKALE for c in w.lower())]
    return "brauchbar" if woerter and len(plausibel) / len(woerter) >= BRAUCHBAR_WORTANTEIL else "schlecht"


def _finde(werkzeug: str) -> str | None:
    """Absoluter, aufgeloester Pfad des Werkzeugs oder None."""
    pfad = shutil.which(werkzeug)
    return str(Path(pfad).resolve()) if pfad else None


def _rest(ende: float | None, grenze: float) -> float:
    """Zeit, die noch bleibt: die Grenze, hoechstens bis zum Ende des Dokumentzeitlimits."""
    return grenze if ende is None else min(grenze, ende - time.monotonic())


def lies_textebene(pdf: Path, ende: float | None = None) -> Lesung:
    """Textebene von Seite 1, 2 und der letzten in einem Unterprozess (pypdf), mit Zeitlimit."""
    frist = _rest(ende, ZEIT_DOKUMENT_S)
    if frist <= 0:
        return Lesung(fehler=("zeitlimit",))
    pfad = str(Path(pdf).resolve())
    try:
        lauf = subprocess.run(
            [sys.executable, "-I", "-c", _TEXT_SKRIPT, pfad],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=frist, check=False)
        daten = json.loads(lauf.stdout.decode("utf-8", errors="replace")) if lauf.returncode == 0 else {}
    except subprocess.TimeoutExpired:
        return Lesung(fehler=("zeitlimit",))
    except (OSError, ValueError):
        return Lesung(fehler=("kaputt",))
    if not isinstance(daten, dict) or "texte" not in daten:
        art = daten.get("fehler") if isinstance(daten, dict) else None
        return Lesung(fehler=(art if art in FEHLER_ARTEN else "kaputt",))
    text = "\f".join(str(t) for t in daten["texte"])
    return Lesung(textebene=text, qualitaet=qualitaet(text), seiten=int(daten.get("seiten", 0)))


def _gs_befehl(gs: str, pfad: str, dpi: int, seite: int) -> list[str]:
    return [gs, "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=pnggray", f"-r{dpi}",
            f"-dFirstPage={seite}", f"-dLastPage={seite}", "-sOutputFile=%stdout", pfad]


def _beende(*prozesse: subprocess.Popen) -> None:
    for p in prozesse:
        if p.poll() is None:
            p.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):  # ein getoeteter Prozess antwortet immer
            p.wait(timeout=5)


def _ocr_seite(pfad: str, seite: int, frist: float) -> tuple[str, str | None]:
    """OCR einer Seite: Ghostscript (300 dpi, Graustufen) in Tesseract, ohne Shell. (Text, Fehlerart)."""
    gs, tesseract = _finde("gs"), _finde("tesseract")
    if not gs or not tesseract:
        return "", "werkzeug_fehlt"
    if frist <= 0:
        return "", "zeitlimit"
    erste = zweite = None
    try:
        erste = subprocess.Popen(
            _gs_befehl(gs, pfad, OCR_DPI, seite),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        zweite = subprocess.Popen(
            [tesseract, "stdin", "stdout", "-l", OCR_SPRACHEN],
            stdin=erste.stdout, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        erste.stdout.close()
        try:
            ausgabe, _ = zweite.communicate(timeout=frist)
        except subprocess.TimeoutExpired:
            return "", "zeitlimit"
        erste.wait(timeout=max(1.0, min(5.0, frist)))
        if zweite.returncode != 0 or erste.returncode != 0:
            return "", "ocr_fehler"
        return ausgabe.decode("utf-8", errors="replace").strip(), None
    except (OSError, subprocess.TimeoutExpired):
        return "", "ocr_fehler"
    finally:
        _beende(*(p for p in (erste, zweite) if p is not None))


def ergaenze_ocr(lesung: Lesung, pdf: Path, ende: float | None = None) -> Lesung:
    """OCR-Text der Seite 1 (bei kurzer Textebene auch Seite 2) zur Lesung; nicht lesbare PDFs bleiben, wie sie sind."""
    if lesung.unlesbar or lesung.seiten < 1:
        return lesung
    pfad = str(Path(pdf).resolve())
    seiten = [1] + ([2] if lesung.seiten >= 2 and len(lesung.textebene.strip()) < KURZ_TEXTEBENE else [])
    texte: list[str] = []
    fehler = list(lesung.fehler)
    for nr in seiten:
        text, art = _ocr_seite(pfad, nr, _rest(ende, ZEIT_SEITE_S))
        if art:
            fehler.append(art)
            break
        texte.append(text)
    return replace(lesung, ocr="\f".join(texte), fehler=tuple(fehler))


def bild_seite_1(pdf: Path, ende: float | None = None) -> tuple[bytes | None, str | None]:
    """PNG der Seite 1 (Graustufen, 150 dpi) aus der Standardausgabe von Ghostscript; keine Datei entsteht."""
    gs = _finde("gs")
    if not gs:
        return None, "werkzeug_fehlt"
    frist = _rest(ende, ZEIT_SEITE_S)
    if frist <= 0:
        return None, "zeitlimit"
    prozess = None
    try:
        prozess = subprocess.Popen(
            _gs_befehl(gs, str(Path(pdf).resolve()), BILD_DPI, 1),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            ausgabe, _ = prozess.communicate(timeout=frist)
        except subprocess.TimeoutExpired:
            return None, "zeitlimit"
        if prozess.returncode != 0 or not ausgabe.startswith(b"\x89PNG"):
            return None, "ocr_fehler"
        return ausgabe, None
    except OSError:
        return None, "ocr_fehler"
    finally:
        if prozess is not None:
            _beende(prozess)


def lies(pdf: Path, *, ocr: str = "auto", bild: bool = False) -> Lesung:
    """Textebene, auf Wunsch OCR und Bild.

    ocr: «auto» liest OCR nur, wenn die Textebene nicht brauchbar ist; «immer» immer; «nie» nie.
    """
    if ocr not in ("auto", "immer", "nie"):
        raise ValueError("ocr: auto, immer oder nie")
    ende = time.monotonic() + ZEIT_DOKUMENT_S
    lesung = lies_textebene(pdf, ende)
    if ocr == "immer" or (ocr == "auto" and lesung.qualitaet != "brauchbar"):
        lesung = ergaenze_ocr(lesung, pdf, ende)
    if bild and not lesung.unlesbar:
        daten, art = bild_seite_1(pdf, ende)
        lesung = replace(lesung, bild=daten, fehler=lesung.fehler + ((art,) if art else ()))
    return lesung


def lies_fuer(
    pdf: Path, benenne: Callable[..., Any], *, ocr_erlaubt: bool = True, mit_zweiter: bool = False,
    verdacht: Callable[[str], bool] | None = None,
) -> Gelesen:
    """Der Weg je Dokument (Weiche 2): Textebene, wenn brauchbar und mit Absender; sonst OCR.

    `benenne(text)` gibt einen Vorschlag mit `.teile["absender"]` zurueck. Der OCR-Text ersetzt die
    Textebene, wenn diese nicht brauchbar ist (und der OCR-Text etwas ergibt), oder wenn die Textebene
    keinen Absender ergab und der OCR-Text einen.
    Mit `mit_zweiter` ruft sie `benenne(text, zweit)`: `zweit` ist beim OCR-Text die Textebene (soweit sie Text
    enthaelt), sonst None; so lassen sich Schreibweisen in zwei Lesungen bestaetigen.
    Mit `verdacht` (nur wenn es fuer den gewaehlten Text wahr ist) fragt sie am Schluss `benenne(text, zweit, pruef)`:
    `pruef` ist die schon vorhandene andere Lesung, sonst OCR der Seite 1 (`Lesung.pruef_ocr`); leer, wenn sie fehlt.
    Text, Weg, `zweit` und damit der Modelltext bleiben dabei, wie sie ohne Verdacht waeren.
    """
    ende = time.monotonic() + ZEIT_DOKUMENT_S

    def frage(text: str, zweit: str | None) -> Any:
        return benenne(text, zweit) if mit_zweiter else benenne(text)

    lesung = lies_textebene(pdf, ende)
    text = lesung.textebene
    vorschlag = frage(text, None) if text.strip() else None
    weg = "textebene" if text.strip() else "keine"
    zweit: str | None = None
    hat_absender = bool(vorschlag and vorschlag.teile.get("absender"))
    ocr_versucht = False
    if ocr_erlaubt and not lesung.unlesbar and (lesung.qualitaet != "brauchbar" or not hat_absender):
        lesung, ocr_versucht = ergaenze_ocr(lesung, pdf, ende), True
        if lesung.ocr.strip():
            andere = lesung.textebene if lesung.qualitaet != "keine" and lesung.textebene.strip() else None
            ocr_vorschlag = frage(lesung.ocr, andere)
            if lesung.qualitaet != "brauchbar" or (ocr_vorschlag.teile.get("absender") and not hat_absender):
                text, vorschlag, weg, zweit = lesung.ocr, ocr_vorschlag, "ocr", andere
    if vorschlag is None:
        vorschlag = frage("", None)
    if verdacht is not None and text.strip() and not lesung.unlesbar and verdacht(text):
        if weg == "ocr":
            pruef = zweit or ""
        elif ocr_versucht:
            pruef = lesung.ocr              # schon gelesen (oder gescheitert): kein zweiter Aufruf
        else:
            pruef = ""
            if ocr_erlaubt:
                pruef, art = _ocr_seite(str(Path(pdf).resolve()), 1, _rest(ende, ZEIT_SEITE_S))
                lesung = replace(lesung, pruef_ocr=pruef, fehler=lesung.fehler + ((art,) if art else ()))
        vorschlag = benenne(text, zweit, pruef)
    return Gelesen(text=text, vorschlag=vorschlag, weg=weg, lesung=lesung, zweit=zweit if mit_zweiter else None)
