"""Textschicht eines PDFs gegen das Seitenbild und eine unabhaengige Lesung messen (Plan B «Textschicht
bestmoeglich», 2026-12-01: «Lieber wir machen ueberall eine neue Texterkennung als dass wir Dokumente haben,
deren Text unvollstaendig und falsch erkannt wurde»).

Je Bildseite drei unabhaengige Signale gegen die Rohlesung derselben Seite (05s, kein neuer Aufruf):

- `abdeckung`: Woerter der Schicht / Woerter der Lesung (gekappt auf 1),
- `richtigkeit`: Anteil der Schicht-Woerter (gefaltet, mindestens zwei Zeichen), die auch in der Lesung stehen,
- `tinte`: schriftartige Tinte im Seitenbild ohne Wortbox der Schicht, minus dieselbe mit den Boxen der Lesung
  (`lokal_qualitaet.offene_tinte`; Logos, Linien, Unterschriften stehen in beiden und heben sich auf).

«Schicht schlecht», sobald ein Signal unter bzw. ueber seiner Schwelle liegt. Ohne Lesung misst nur die Tinte
(absolut); ebenso, wenn die Lesung selbst viel Tinte offen laesst (sonst haelt eine ebenso duenne Lesung eine
duenne Schicht fuer vollstaendig). Die Schwellen stammen aus der Messung an Attrappen
(`tests/test_ablage_schicht.py`): fuenf Faelle (duenn wie macOS, voll richtig, voll mit 30 % Fehlwoertern, leer,
vertauscht), dazu eine selbst duenne Lesung; Ziel «falsch behalten» = 0, erreicht an 20 Seiten je Fall.

Nur Zahlen nach aussen: `befund` gibt Kennzahlen, nie Woerter.
"""

from __future__ import annotations

import html
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

from PIL import Image

import lokal_leser as ll
import lokal_qualitaet as lq
from dok_namer import _fold

SCHWELLE_ABDECKUNG = 0.8       # weniger als 80 % der Woerter der Lesung: unvollstaendig
SCHWELLE_RICHTIGKEIT = 0.8     # weniger als 80 % der Schicht-Woerter stehen in der Lesung: falsch
SCHWELLE_TINTE = 0.15          # so viel mehr offene Tinte als mit der Lesung: Zeilen ohne Text in der Schicht
SCHWELLE_TINTE_OHNE_LESUNG = 0.3
ZEIT_S = 120

Box = tuple[float, float, float, float]
_WORT = re.compile(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>')
_SEITE = re.compile(r'<page width="([\d.]+)" height="([\d.]+)">(.*?)</page>', re.S)


def verfuegbar() -> bool:
    return shutil.which("pdftotext") is not None


def schicht_woerter(pdf: Path) -> list[list[tuple[str, Box]]] | None:
    """Je Seite die Woerter der Textschicht mit Box (Anteile, Ursprung oben links), ueber `pdftotext -bbox`
    (Poppler) im Unterprozess; sichtbarer und unsichtbarer Text gleich. None ohne pdftotext oder bei einem Fehler."""
    if not verfuegbar():
        return None
    try:
        lauf = subprocess.run(["pdftotext", "-bbox", str(Path(pdf).resolve()), "-"], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=ZEIT_S, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if lauf.returncode != 0:
        return None
    seiten = []
    for b, h, inhalt in _SEITE.findall(lauf.stdout.decode("utf-8", errors="replace")):
        breite, hoehe = float(b) or 1.0, float(h) or 1.0
        seiten.append([(html.unescape(t), (float(x0) / breite, float(y0) / hoehe, float(x1) / breite,
                                           float(y1) / hoehe))
                       for x0, y0, x1, y1, t in _WORT.findall(inhalt) if t.strip()])
    return seiten


def gefaltet(woerter: list[str]) -> list[str]:
    """Vergleichsform: gefaltet, nur Buchstaben und Ziffern, mindestens zwei Zeichen."""
    aus = []
    for w in woerter:
        f = re.sub(r"[^a-z0-9]", "", _fold(w))
        if len(f) >= 2:
            aus.append(f)
    return aus


def lesung_woerter(lesung: ll.Lesung) -> list[tuple[str, Box]]:
    """Woerter einer Lesung mit Box; bei Zeilen-Lesungen ohne Wortboxen die Zeilenbox fuer jedes Wort."""
    aus: list[tuple[str, Box]] = []
    for z in lesung.zeilen:
        if z.woerter:
            aus += [(w.text, w.box) for w in z.woerter if w.konfidenz >= lesung.text_ab]
        else:
            aus += [(w, z.box) for w in z.text.split()]
    return aus


def _vierecke(boxen: list[Box]) -> list:
    return [((x0, y0), (x1, y0), (x1, y1), (x0, y1)) for x0, y0, x1, y1 in boxen]


def befund(schicht: list[tuple[str, Box]], lesung: ll.Lesung | None, bild: Image.Image | None) -> dict[str, Any]:
    """Kennzahlen einer Seite (nie Woerter): `woerter_schicht`, `woerter_lesung`, `abdeckung`, `richtigkeit`,
    `tinte` (Differenz), `gruende` (abdeckung, richtigkeit, tinte) und `schlecht`."""
    s = gefaltet([w for w, _b in schicht])
    ref_paare = lesung_woerter(lesung) if lesung is not None else []
    r = gefaltet([w for w, _b in ref_paare])
    aus: dict[str, Any] = {"woerter_schicht": len(s), "woerter_lesung": len(r) if lesung is not None else None,
                           "abdeckung": None, "richtigkeit": None, "tinte": None, "gruende": []}
    if lesung is not None and r:
        aus["abdeckung"] = round(min(1.0, len(s) / len(r)), 3)
        vorrat = Counter(r)
        treffer = 0
        for w in s:
            if vorrat[w] > 0:
                vorrat[w] -= 1
                treffer += 1
        aus["richtigkeit"] = round(treffer / len(s), 3) if s else 0.0
        if aus["abdeckung"] < SCHWELLE_ABDECKUNG:
            aus["gruende"].append("abdeckung")
        if aus["richtigkeit"] < SCHWELLE_RICHTIGKEIT:
            aus["gruende"].append("richtigkeit")
    if bild is not None:
        offen_s = lq.offene_tinte(bild, _vierecke([b for _w, b in schicht]))
        offen_r = lq.offene_tinte(bild, _vierecke([b for _w, b in ref_paare])) if lesung is not None else None
        aus["lesung_offen"] = None if offen_r is None else round(offen_r, 3)
        if offen_r is not None and offen_r <= SCHWELLE_TINTE_OHNE_LESUNG:
            aus["tinte"] = round(offen_s - offen_r, 3)
            if aus["tinte"] > SCHWELLE_TINTE:
                aus["gruende"].append("tinte")
        else:                         # keine oder selbst duenne Lesung: die Tinte allein entscheidet (Rueckfall)
            aus["tinte"] = round(offen_s, 3)
            if offen_s > SCHWELLE_TINTE_OHNE_LESUNG:
                aus["gruende"].append("tinte")
    aus["schlecht"] = bool(aus["gruende"])
    return aus


# --- Unsichere Zahlen (Plan B, eigener Schritt in derselben Welle) ----------------------------------------------------

_BETRAG = re.compile(r"^\d[\d'’]*[.,]\d{2}$")
UEBERLAPPUNG_MIN = 0.5


def _ziffern(text: str) -> str:
    return re.sub(r"\D", "", text)


def _zahlwort(text: str) -> str | None:
    """`betrag`, `nummer` (mindestens drei Ziffern) oder None."""
    t = text.strip().strip("()[]:;")
    if _BETRAG.match(t.replace("CHF", "").replace("Fr.", "")):
        return "betrag"
    return "nummer" if len(_ziffern(t)) >= 3 or (len(_ziffern(t)) >= 2 and re.search(r"[A-Za-z]", t)) else None


def _ueberlappung(a: Box, b: Box) -> float:
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    schnitt = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    kleiner = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])) or 1e-9
    return schnitt / kleiner


def unsichere_zahlen(a: list[tuple[str, Box]], b: list[tuple[str, Box]]) -> tuple[dict[str, int], list[dict[str, Any]]]:
    """Zahlen einer Seite, die zwei Leser verschieden lesen (oder nur einer liest): ({betraege, nummern}, Stellen).
    Gepaart ueber die Box (Ueberlappung ≥ `UEBERLAPPUNG_MIN` der kleineren); verglichen werden nur die Ziffern. Die
    Stellen (Art, Box, beide Lesungen) sind nur fuer die lokale Datei, nie fuer Ausgabe oder Ereignis."""
    zahlen = {"betraege": 0, "nummern": 0}
    stellen: list[dict[str, Any]] = []
    benutzt: set[int] = set()
    za = [(t, box, art) for t, box in a if (art := _zahlwort(t))]
    zb = [(i, t, box, _zahlwort(t)) for i, (t, box) in enumerate(b)]
    for t, box, art in za:
        paar = max(((i, tb, bb) for i, tb, bb, _ab in zb if i not in benutzt and _ueberlappung(box, bb)
                    >= UEBERLAPPUNG_MIN), key=lambda p: _ueberlappung(box, p[2]), default=None)
        if paar is not None:
            benutzt.add(paar[0])
            if _ziffern(paar[1]) == _ziffern(t):
                continue
        stellen.append({"art": art, "box": list(box), "a": t, "b": paar[1] if paar else None})
        zahlen["betraege" if art == "betrag" else "nummern"] += 1
    for i, tb, bb, art in zb:
        if art and i not in benutzt and not any(_ueberlappung(bb, s["box"]) >= UEBERLAPPUNG_MIN for s in stellen):
            stellen.append({"art": art, "box": list(bb), "a": None, "b": tb})
            zahlen["betraege" if art == "betrag" else "nummern"] += 1
    return zahlen, stellen
