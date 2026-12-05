"""Bilder → PDF (Plan 03-05r Task 1, 03-SOLL 6, 03-PDF-RECHERCHE V8).

2026-11-29: «ggf. wandelst du pdfs auch um - aber wie gesagt wäre das alles teil der recherche nach best
practices». Fotos und Bilder im Umfang (JPG, JPEG, PNG, TIFF, HEIC) werden in der Stufe `erfassen` des Durchlaufs zu
PDFs, statt als `nicht_pdf` liegen zu bleiben:

- JPG/JPEG, PNG, TIFF: img2pdf (bettet JPEG-Daten unveraendert ein, PNG verlustfrei, TIFF je Seite; Projekt
  https://gitlab.mister-muffin.de/josch/img2pdf). img2pdf laeuft im Python der ocrmypdf-Umgebung (Unterprozess, nie
  in `.venv`; Regel «keine neuen Pakete»).
- HEIC: `sips -s format png` (macOS, verlustfrei), dann img2pdf. Ohne `sips` bleibt die Datei unveraendert
  (`OhneWandler`, Zaehler `heic_ohne_wandler`), nie Abbruch.

Das Bild bleibt als Original: vor dem Ersetzen unter `originale/<sha256>.<endung>` (05j) und an der Wurzel unter
`<Archiv>/umgewandelt/<alter Pfad>`. Das PDF ist eine neue Version desselben Dokuments (Beziehung `verbessert` mit
Grund `umgewandelt`, dazu das Ereignis `umgewandelt`) und durchlaeuft danach die ganze Kette (Lesung, Felder, Name,
Ort; Begradigen und Zuschnitt in `verbessern`). Mehrere Fotos werden nie zusammengefuehrt (03-SOLL 3: eine Datei = ein
Dokument). Geschrieben wird unter der Wurzel nur ueber `ablage_anwenden.anwenden` (Gruppe `umwandeln`).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

import ablage_anwenden as aa
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_umzug as um

ART = "umwandeln"
ORDNER = "umwandeln"                  # im Arbeitsbereich: je Lauf ein Bauordner
ARCHIV_UNTERORDNER = "umgewandelt"
ENDUNGEN = {".jpg": "jpg", ".jpeg": "jpg", ".png": "png", ".tif": "tiff", ".tiff": "tiff", ".heic": "heic"}
SIPS = "sips"
ZEIT_S = 600

_IMG2PDF = r"""
import sys, img2pdf
quelle, ziel = sys.argv[1], sys.argv[2]
with open(ziel, "wb") as f:
    f.write(img2pdf.convert(quelle, rotation=img2pdf.Rotation.ifvalid))
"""


class OhneWandler(Exception):
    """Fuer diese Endung fehlt das Werkzeug (HEIC ohne `sips`, img2pdf fehlt): die Datei bleibt, wie sie ist."""


class WandelFehler(Exception):
    """Das Umwandeln scheiterte (unlesbares Bild); Meldungen nennen nie Inhalte."""


def ist_bild(pfad: str) -> bool:
    return Path(pfad).suffix.lower() in ENDUNGEN


def endung(pfad: str) -> str:
    return ENDUNGEN[Path(pfad).suffix.lower()]


def img2pdf_python() -> str | None:
    """Python der ocrmypdf-Umgebung, wenn dort img2pdf laeuft; sonst None."""
    import ablage_verbessern as av            # spaet: ablage_verbessern ist gross und braucht dieses Modul nicht
    return av._interpreter("import img2pdf")


def heic_zu_png(bild: Path, ziel: Path) -> Path | None:
    """HEIC → PNG mit `sips` (verlustfrei); None, wenn `sips` fehlt oder scheitert."""
    if shutil.which(SIPS) is None:
        return None
    try:
        lauf = subprocess.run([SIPS, "-s", "format", "png", str(bild), "--out", str(ziel)], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=ZEIT_S, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return ziel if lauf.returncode == 0 and ziel.is_file() and ziel.stat().st_size else None


def bild_zu_pdf(bild: Path, ziel: Path) -> Path:
    """Eine Bilddatei → ein PDF (TIFF: alle Seiten in einem PDF). JPEG-Daten werden unveraendert eingebettet."""
    bild, ziel = Path(bild), Path(ziel)
    quelle = bild
    if bild.suffix.lower() == ".heic":
        quelle = heic_zu_png(bild, ziel.with_suffix(".heic.png"))
        if quelle is None:
            raise OhneWandler("heic")
    python = img2pdf_python()
    if python is None:
        raise OhneWandler("img2pdf")
    try:
        lauf = subprocess.run([python, "-I", "-c", _IMG2PDF, str(quelle), str(ziel)], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=ZEIT_S, check=False,
                              env={**os.environ, "TMPDIR": str(ziel.parent)})
    except (OSError, subprocess.TimeoutExpired):
        raise WandelFehler("img2pdf") from None
    if lauf.returncode != 0 or not ziel.is_file() or not ziel.stat().st_size:
        raise WandelFehler("img2pdf")
    return ziel


# --- im Durchlauf --------------------------------------------------------------------------------------------------

def bauordner(bereich: Path) -> Path:
    ordner = Path(bereich) / ORDNER / f"lauf-{time.time_ns()}"
    af.lege_arbeitsordner_an(ordner)
    return ordner


def gruppe(x: dict[str, Any], pdf: Path, bereich: Path, wurzel: Path, archiv: str, belegt: set[str]) \
        -> dict[str, Any]:
    """Eine Gruppe `umwandeln`: Bild ins Archiv (`<Archiv>/umgewandelt/<Pfad>`), PDF an den Ort des Bildes (gleicher
    Stamm, Endung .pdf; ist der Name belegt, mit Zaehler)."""
    sha_pdf = um.inhalt_sha(pdf, False)
    archivpfad = um._freier_ort(wurzel, f"{archiv}/{ARCHIV_UNTERORDNER}/{x['pfad']}", belegt)
    ziel = um._freier_ort(wurzel, str(Path(x["pfad"]).with_suffix(".pdf")), belegt)
    herkunft = x.get("herkunft") or "alt"
    return {"id": uuid.uuid4().hex, "art": ART, "schritte": [
        {"op": "verschiebe", "exemplar": x["exemplar"], "alt": x["pfad"], "neu": archivpfad, "sha256": x["sha256"],
         "groesse": int(x["groesse"] or 0), "grund": "umgewandelt", "zusatz": {"herkunft": herkunft}},
        {"op": "veroeffentliche", "quelle": str(pdf.relative_to(bereich)), "neu": ziel, "sha256": sha_pdf,
         "grund": "umgewandelt",
         "zusatz": {"herkunft": herkunft,
                    "beziehung": {"art": "verbessert", "alt": {"sha256": x["sha256"], "exemplar": x["exemplar"]}}}}],
        "soll": [{"pfad": ziel, "sha256": sha_pdf}, {"pfad": archivpfad, "sha256": x["sha256"]}],
        "nicht_mehr": [{"pfad": x["pfad"]}]}


def vorschlag(wurzel: Path, bereich: Path, gruppen: list[dict[str, Any]]) -> Path:
    pfade = [p for g in gruppen for s in g["schritte"] for p in (s.get("alt"), s["neu"]) if p]
    inventare = [e["id"] for e in ae.lies(bereich)[0] if e["art"] == "inventarstand"]
    return aa.schreibe_vorschlag(bereich, {
        "schema": aa.SCHEMA_VORSCHLAG, "art": ART, "wurzel": str(wurzel), "wurzel_id": Path(bereich).name,
        "umfang": sorted({um._teile(p)[0] for p in pfade}), "codestand": ae.codestand(), "modell": "",
        "erstellt_ns": time.time_ns(), "inventar_ereignis": inventare[-1] if inventare else None, "kennzahl": None,
        "gruppen": gruppen})


def merke(bereich: Path, eintraege: list[dict[str, Any]]) -> None:
    """Ereignis `umgewandelt` je angewendeter Gruppe: Dokument, Bild- und PDF-sha256, Endung, Werkzeug."""
    if not eintraege:
        return
    with ae.Schreiber(bereich, Path(bereich).name, ART) as s:
        for e in eintraege:
            s.schreibe("umgewandelt", e)
