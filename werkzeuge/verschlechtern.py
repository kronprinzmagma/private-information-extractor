"""Verschlechterungs-Werkzeug und Messung der Leser (Plan 03-05t, T-1, T-2, W-1).

Misst jeden Leser aus `lokal_leser.LESER` und jede Vorverarbeitung aus `lokal_aufbereiten` an kuenstlich
verschlechterten Fassungen der erfundenen PDFs aus `generate_test_pdfs.py`. Ausgabe nur Zahlen (`messung.json`,
`messung.md`). Das Werkzeug erzeugt seine Vorlagen selbst und liest nur diese; Ordner unter `lokal/`, `inbox/`,
der Ablage oder der Cloud-Ablage verweigert es (`pruefe_ordner`), ebenso einen schon benutzten Ausgabeordner.

    python werkzeuge/verschlechtern.py messen --ausgabe "$TMPDIR/messung" [--leser vision,tesseract]
        [--stufen sauber,foto] [--vorverarbeitungen keine,sauvola] [--tessdata ORDNER] [--anzahl N] [--parallel N]

Stufen (Tabelle `STUFEN`, erweiterbar). Basis ist die born-digital Seite, mit Ghostscript bei 300 dpi gerendert
(`BASIS_DPI`); je (Vorlage, Stufe) ein fester Seed (`seed_fuer`). Nur Pillow, kein NumPy. Reihenfolge je Stufe:
Schraege, Perspektive, Unschaerfe, Helligkeitsverlauf, Verkleinern, Rauschen, JPEG.
- `sauber`: nichts; `dpi_200`, `dpi_150`: verkleinert (Lanczos), wie ein Scan mit weniger dpi.
- `schraeg_1`, `schraeg_3`: 1 bzw. 3 Grad gedreht, gleiche Blattgroesse, Ecken weiss (schief eingelegtes Blatt;
  die Seitenraender der Vorlagen reichen, es geht kein Text verloren).
- `unscharf_1`, `unscharf_2`: Gauss r = 1 bzw. 2 px bei 300 dpi. `jpeg_50`, `jpeg_25`: JPEG-Qualitaet.
- `rauschen_10`, `rauschen_25`: Gauss-Rauschen sigma 10 bzw. 25 Graustufen, je Pixel gleich auf allen Kanaelen
  (`random.Random(seed)`, Bytes ueber die Quantile der Normalverteilung: schnell und reproduzierbar).
- `foto`: jede Ecke um 3-5 % der Breite bzw. Hoehe nach innen versetzt (Perspektive; ausserhalb dunkler Grund, wie
  ein Tisch), Helligkeitsverlauf 30 % in einer von vier Richtungen, 200 dpi, JPEG 70. `foto_schlecht`: dazu
  Unschaerfe r = 1,5 px und Rauschen sigma 15.
Die verschlechterte Seite wird als Bild-PDF ohne Textschicht geschrieben (Pillow, wie ein Scan); ohne JPEG-Stufe mit
Qualitaet `VERLUSTARM` ohne Farbunterabtastung, damit die Datei selbst fast nichts dazutut.

Gelesen wird wie in `aufbereiten`: dieselbe PDF-Seite ueber `lokal_aufbereiten._rendere_seiten` (170 dpi bzw. fuer
`sw_300`/`grau_300` 300 dpi mit Hintergrundabzug, schon aufrecht nach der Lesung `keine`) und `Leser.seite`.
`sauvola` ist die Sauvola-Rohlesung, die der Leser fuer eine Fotoseite zusaetzlich macht (`seite(..., foto=True)`,
`Seite.rohe` mit Zweck `sauvola`, unabhaengig davon, ob sie gewinnt); hat ein Leser keine, steht `nicht_anwendbar`.
Seine Laufzeit enthaelt darum beide Lesungen.

Masse (T-2): `cer` = Levenshtein-Abstand / Soll-Laenge auf normalisiertem Text (NFC, Leerraum zu einem
Leerzeichen); Soll ist die Textschicht des Originals. Die Lesefolge zaehlt mit: bei zweispaltigen Seiten liegt die
CER darum auch ohne Lesefehler ueber 0. Datum `gewaehlt`: `datum_nach_regel` auf der Lesung = Wert auf dem
Original; `kandidaten`: der Wert steht in `datum_kandidaten`. Betrag: Anteil der Betraege des Originals (`_BETRAG`),
die exakt in der Lesung stehen (als Multimenge); `betrag_vorlagen` zaehlt Vorlagen, in denen alle stehen.

Vision liest nur ueber sein gebautes Programm, das einen fest eingebauten Ordner liest; das Werkzeug startet es nie.
Ohne `.vision.json` heisst es `nicht_verfuegbar`.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import random
import re
import statistics
import subprocess
import sys
import time
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, NamedTuple

PROJEKT = Path(__file__).resolve().parent.parent
if str(PROJEKT) not in sys.path:
    sys.path.insert(0, str(PROJEKT))

from PIL import Image, ImageChops, ImageFilter  # noqa: E402

import ablage_bildpruefung as bp  # noqa: E402
import lokal_aufbereiten as auf  # noqa: E402
import lokal_datum as ld  # noqa: E402
import lokal_leser as ll  # noqa: E402

BASIS_DPI = 300
VERLUSTARM = 95
SCHEMA = "verschlechterung-v1"
STUFEN: dict[str, dict[str, Any]] = {
    "sauber": {},
    "dpi_200": {"dpi": 200},
    "dpi_150": {"dpi": 150},
    "schraeg_1": {"schraege": 1.0},
    "schraeg_3": {"schraege": 3.0},
    "unscharf_1": {"unschaerfe": 1.0},
    "unscharf_2": {"unschaerfe": 2.0},
    "jpeg_50": {"jpeg": 50},
    "jpeg_25": {"jpeg": 25},
    "rauschen_10": {"rauschen": 10},
    "rauschen_25": {"rauschen": 25},
    "foto": {"perspektive": (0.03, 0.05), "verlauf": 0.30, "dpi": 200, "jpeg": 70},
    "foto_schlecht": {"perspektive": (0.03, 0.05), "verlauf": 0.30, "dpi": 200, "jpeg": 70, "unschaerfe": 1.5,
                      "rauschen": 15},
}
TISCH = (110, 105, 100)               # Grund ausserhalb des Blatts bei `foto`
VORVERARBEITUNGEN = ("keine", "sauvola", *auf.VERSUCHE)
_BETRAG = re.compile(r"(?<![\d.'’])\d{1,3}(?:['’]\d{3})*\.\d{2}(?!\d|\.\d)")
# W-1 (steht vor der Messung fest)
W1_GEWINN_PUNKTE = 3.0
W1_VORLAGEN_SCHLECHTER = 1
W1_LAUFZEIT_FAKTOR = 2.5
VERBOTEN = ("lokal", "inbox", "eval-real-samples", "cloudstorage")


class Verweigert(Exception):
    pass


# --- Stufen -------------------------------------------------------------------------------------------------------

class Verschlechtert(NamedTuple):
    bild: Image.Image                 # was ein Scanner geliefert haette (nach JPEG)
    roh: Image.Image                  # vor dem JPEG; `schreibe_pdf` kodiert es einmal
    dpi: int
    jpeg: int | None
    ecken: list[tuple[float, float]] | None = None      # Blattecken im Ergebnis (ol, or, ur, ul)
    matrix: list[float] | None = None  # PERSPECTIVE-Koeffizienten bei BASIS_DPI: Ergebnis -> Vorlage


def seed_fuer(vorlage: str, stufe: str) -> int:
    return int(hashlib.sha256(f"{vorlage}:{stufe}".encode()).hexdigest()[:12], 16)


def _ecken(groesse: tuple[int, int], spanne: tuple[float, float], rng: random.Random) -> list[tuple[float, float]]:
    b, h = groesse
    aus = []
    for x, y, rx, ry in ((0, 0, 1, 1), (b, 0, -1, 1), (b, h, -1, -1), (0, h, 1, -1)):
        aus.append((x + rx * rng.uniform(*spanne) * b, y + ry * rng.uniform(*spanne) * h))
    return aus


def _verlauf(bild: Image.Image, staerke: float, richtung: int) -> Image.Image:
    """Helligkeit faellt linear von 100 % auf 100 - `staerke` in einer von vier Richtungen."""
    verlauf = Image.linear_gradient("L").point(lambda v: 255 - round(v * staerke))
    if richtung:
        verlauf = verlauf.rotate(90 * richtung)
    maske = verlauf.resize(bild.size, Image.Resampling.BILINEAR).convert("RGB")
    return ImageChops.multiply(bild, maske)


def _rauschen(bild: Image.Image, sigma: float, rng: random.Random) -> Image.Image:
    normal = statistics.NormalDist(0.0, sigma)
    tafel = [min(max(round(128 + normal.inv_cdf((i + 0.5) / 256)), 0), 255) for i in range(256)]
    korn = Image.frombytes("L", bild.size, rng.randbytes(bild.width * bild.height)).point(tafel)
    return ImageChops.add(bild, korn.convert("RGB"), 1.0, -128)


def _jpeg_rundreise(bild: Image.Image, qualitaet: int) -> Image.Image:
    puffer = io.BytesIO()
    bild.save(puffer, "JPEG", quality=qualitaet)
    with Image.open(puffer) as neu:
        return neu.convert("RGB")


def verschlechtere(seite: Image.Image, stufe: str, seed: int) -> Verschlechtert:
    """`seite` (bei `BASIS_DPI` gerendert) in der Stufe `stufe`; gleicher Seed, gleiche Bytes."""
    werte = STUFEN[stufe]
    rng = random.Random(seed)
    bild = seite.convert("RGB")
    ecken = matrix = None
    if grad := werte.get("schraege"):
        bild = bild.rotate(grad, resample=Image.Resampling.BICUBIC, fillcolor=(255, 255, 255))
    if spanne := werte.get("perspektive"):
        b, h = bild.size
        ecken = _ecken(bild.size, spanne, rng)
        matrix = bp.perspektive(ecken, [(0, 0), (b, 0), (b, h), (0, h)])
        bild = bild.transform(bild.size, Image.Transform.PERSPECTIVE, matrix, resample=Image.Resampling.BICUBIC,
                              fillcolor=TISCH)
    if radius := werte.get("unschaerfe"):
        bild = bild.filter(ImageFilter.GaussianBlur(radius))
    if staerke := werte.get("verlauf"):
        bild = _verlauf(bild, staerke, rng.randrange(4))
    dpi = werte.get("dpi", BASIS_DPI)
    if dpi != BASIS_DPI:
        f = dpi / BASIS_DPI
        bild = bild.resize((round(bild.width * f), round(bild.height * f)), Image.Resampling.LANCZOS)
        if ecken:
            ecken = [(x * f, y * f) for x, y in ecken]
    if sigma := werte.get("rauschen"):
        bild = _rauschen(bild, sigma, rng)
    qualitaet = werte.get("jpeg")
    return Verschlechtert(_jpeg_rundreise(bild, qualitaet) if qualitaet else bild, bild, dpi, qualitaet, ecken, matrix)


def schreibe_pdf(aus: Verschlechtert, ziel: Path) -> Path:
    """Bild-PDF ohne Textschicht; die Seitengroesse folgt aus Pixeln und dpi."""
    mehr = {"quality": aus.jpeg} if aus.jpeg else {"quality": VERLUSTARM, "subsampling": 0}
    aus.roh.save(ziel, "PDF", resolution=float(aus.dpi), **mehr)
    return Path(ziel)


# --- Vorlagen und Soll ----------------------------------------------------------------------------------------------

def pruefe_ordner(ordner: Path) -> Path:
    """Aufgeloester Ordner oder `Verweigert`: nie unter `lokal/`, `inbox/`, der Ablage oder der Cloud-Ablage."""
    for pfad in (Path(os.path.abspath(Path(ordner).expanduser())), Path(os.path.realpath(Path(ordner).expanduser()))):
        teile = [t.casefold() for t in pfad.parts]
        ablage = any(a == "dokumente" and b.startswith("ablage") for a, b in zip(teile, teile[1:], strict=False))
        if ablage or any(t in VERBOTEN or t.startswith("sicherung-ablage") for t in teile):
            raise Verweigert("Ordner verweigert: unter lokal/, inbox/, der Ablage oder der Cloud-Ablage")
    return Path(os.path.realpath(Path(ordner).expanduser()))


def vorlagen(ordner: Path) -> list[Path]:
    """Die erfundenen PDFs aus `generate_test_pdfs.py`, neu erzeugt unter `<ordner>/vorlagen/`."""
    ziel = pruefe_ordner(ordner) / "vorlagen"
    if ziel.exists():
        raise Verweigert("Ordner verweigert: `vorlagen/` besteht schon; einen neuen Ausgabeordner nennen")
    ziel.mkdir(parents=True)
    subprocess.run([sys.executable, str(PROJEKT / "generate_test_pdfs.py")], cwd=ziel, check=True,
                   capture_output=True, timeout=300)
    return sorted((ziel / "test-scans").glob("*.pdf"))


def normal(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text or "").split())


def betraege(text: str) -> Counter:
    return Counter(_BETRAG.findall(text or ""))


class Soll(NamedTuple):
    text: str
    datum: str
    betraege: Counter


def soll(pdf: Path) -> Soll:
    seiten = auf.seitentexte(pdf)
    ganz = "\n".join(seiten)
    return Soll(normal(ganz), ld.datum_nach_regel(seiten), betraege(ganz))


def abstand(a: str, b: str) -> int:
    """Levenshtein-Abstand, bitparallel nach Myers/Hyyroe (Python-Ganzzahlen als Bitvektor): eine Runde je Zeichen
    von `b`."""
    if not a or not b:
        return len(a) + len(b)
    stellen: dict[str, int] = {}
    for i, z in enumerate(a):
        stellen[z] = stellen.get(z, 0) | (1 << i)
    maske, oben = (1 << len(a)) - 1, 1 << (len(a) - 1)
    plus, minus, wert = maske, 0, len(a)
    for z in b:
        gleich = stellen.get(z, 0)
        xv = gleich | minus
        xh = (((gleich & plus) + plus) ^ plus) | gleich
        hoch = minus | (~(xh | plus) & maske)
        runter = plus & xh
        wert += bool(hoch & oben) - bool(runter & oben)
        hoch = ((hoch << 1) | 1) & maske
        runter = (runter << 1) & maske
        plus = runter | (~(xv | hoch) & maske)
        minus = hoch & xv
    return wert


def cer(soll_text: str, ist: str) -> float:
    a, b = normal(soll_text), normal(ist)
    return abstand(a, b) / len(a) if a else 0.0


# --- Messen ---------------------------------------------------------------------------------------------------------

def titel(leser: Any) -> str:
    return getattr(leser, "titel", leser.name)


class Ergebnis(NamedTuple):
    status: str                       # gemessen, nicht_verfuegbar, nicht_anwendbar, fehler
    text: str = ""
    sekunden: float = 0.0


def _lies(leser: Any, pdf: Path, arbeit: Path, schluessel: str, vorverarbeitung: str,
          vorher: dict[str, Any] | None) -> tuple[Ergebnis, auf.Seite | None]:
    """Eine Seite wie in `aufbereiten`: rendern nach `seiten/`, dann `Leser.seite`."""
    versuch = auf.VERSUCHE.index(vorverarbeitung) + 1 if vorverarbeitung in auf.VERSUCHE else 0
    art = f"{schluessel}:{titel(leser)}:{vorverarbeitung}" if versuch else schluessel
    sha = hashlib.sha256(art.encode()).hexdigest()
    try:
        auf._rendere_seiten(arbeit, sha, pdf, [1], versuch, {1: vorher} if vorher else None)
        with Image.open(arbeit / "seiten" / auf.bildname(sha, 1)) as roh:
            roh.load()
            start = time.perf_counter()
            seite = leser.seite(arbeit, sha, 1, roh, Counter(), None, vorverarbeitung == "sauvola")
            dauer = time.perf_counter() - start
    except Exception:  # noqa: BLE001 - ein Leserfehler wird gezaehlt, nie ein Abbruch; keine Meldung (Inhalt)
        return Ergebnis("fehler"), None
    if seite is None:
        return Ergebnis("nicht_verfuegbar"), None
    if vorverarbeitung != "sauvola":
        return Ergebnis("gemessen", seite.text, dauer), seite
    lesung = next((r["lesung"] for r in seite.rohe if r.get("zweck") == "sauvola"), None)
    if lesung is None:
        return Ergebnis("nicht_anwendbar"), None
    return Ergebnis("gemessen", lesung.text, dauer), seite


def _eine_vorlage(pdf: Path, stufe: str, leser: list, folge: list[str], arbeit: Path) \
        -> dict[tuple[str, str], tuple[Ergebnis, Soll]]:
    erwartet = soll(pdf)
    roh_ordner = arbeit / "roh" / f"{pdf.stem}-{stufe}"
    roh_ordner.mkdir(parents=True)
    basis = auf.rendere(pdf, roh_ordner, BASIS_DPI, 1)[0]
    with Image.open(basis) as seite:
        schlecht = schreibe_pdf(verschlechtere(seite, stufe, seed_fuer(pdf.name, stufe)), roh_ordner / "scan.pdf")
    basis.unlink()
    aus = {}
    for einer in leser:
        keine: auf.Seite | None = None
        ergebnisse: dict[str, Ergebnis] = {}
        if not einer.verfuegbar(False):
            ergebnisse = {v: Ergebnis("nicht_verfuegbar") for v in folge}
        else:
            # sw_300/grau_300 brauchen die Lage aus `keine` (wie das Nachbessern); darum zuerst, auch wenn nicht
            # gemessen
            if "keine" in folge or any(v in auf.VERSUCHE for v in folge):
                ergebnisse["keine"], keine = _lies(einer, schlecht, arbeit, f"{pdf.stem}:{stufe}", "keine", None)
            vorher = {"drehung": keine.drehung, "schraege": keine.schraege} if keine else None
            for v in folge:
                if v != "keine":
                    ergebnisse[v], _ = _lies(einer, schlecht, arbeit, f"{pdf.stem}:{stufe}", v, vorher)
        for v in folge:
            aus[titel(einer), v] = (ergebnisse[v], erwartet)
    return aus


def _zeile(stufe: str, leser: str, vorverarbeitung: str, werte: list[tuple[Ergebnis, Soll]]) -> dict[str, Any]:
    gut = [(e, s) for e, s in werte if e.status == "gemessen"]
    status = "gemessen" if gut else Counter(e.status for e, _s in werte).most_common(1)[0][0]
    zeile = {"stufe": stufe, "leser": leser, "vorverarbeitung": vorverarbeitung, "status": status, "n": len(gut),
             "fehler": sum(e.status == "fehler" for e, _s in werte)}
    if not gut:
        return zeile
    cers = [round(cer(s.text, e.text), 4) for e, s in gut]
    mit_datum = [(e, s) for e, s in gut if s.datum]
    gefunden = [(betraege(e.text) & s.betraege, s.betraege) for e, s in gut if s.betraege]
    zeile.update({
        "cer_mittel": round(statistics.fmean(cers), 4), "cer_median": round(statistics.median(cers), 4),
        "cer_werte": cers, "datum_n": len(mit_datum),
        "datum_gewaehlt": sum(ld.datum_nach_regel([e.text]) == s.datum for e, s in mit_datum),
        "datum_kandidaten": sum(s.datum in {k.wert for k in ld.datum_kandidaten([e.text])} for e, s in mit_datum),
        "betrag_soll": sum(sum(s.values()) for _t, s in gefunden),
        "betrag_treffer": sum(sum(t.values()) for t, _s in gefunden),
        "betrag_vorlagen": sum(t == s for t, s in gefunden), "betrag_n": len(gefunden),
        "sekunden_je_seite": round(statistics.fmean(e.sekunden for e, _s in gut), 3)})
    return zeile


def messe(vorlagen_: list[Path], leser: list, vorverarbeitungen: list[str], stufen: list[str] | None = None,
          ordner: Path | None = None, parallel: int = 1) -> dict[str, Any]:
    """Tabelle Stufe x Leser x Vorverarbeitung ueber alle Vorlagen. Arbeitsdateien unter `<ordner>/arbeit`
    (Vorgabe: neben den Vorlagen). `parallel` liest mehrere Vorlagen gleichzeitig (die Laufzeiten steigen dann
    fuer alle Leser)."""
    stufen = list(stufen or STUFEN)
    if unbekannt := set(stufen) - set(STUFEN) | set(vorverarbeitungen) - set(VORVERARBEITUNGEN):
        raise Verweigert(f"unbekannt: {len(unbekannt)} Stufe(n) oder Vorverarbeitung(en)")
    arbeit = pruefe_ordner(ordner if ordner is not None else Path(vorlagen_[0]).parent) / "arbeit"
    (arbeit / "seiten").mkdir(parents=True, exist_ok=True)
    zeilen = []
    for stufe in stufen:
        with ThreadPoolExecutor(max_workers=max(parallel, 1)) as pool:
            je = list(pool.map(lambda pdf, s=stufe: _eine_vorlage(Path(pdf), s, leser, vorverarbeitungen, arbeit),
                               vorlagen_))
        for einer in leser:
            for v in vorverarbeitungen:
                zeilen.append(_zeile(stufe, titel(einer), v, [x[titel(einer), v] for x in je]))
        for datei in (arbeit / "seiten").glob("*.jpg"):
            datei.unlink()
    return {"schema": SCHEMA, "vorlagen": len(vorlagen_), "parallel": max(parallel, 1), "zeilen": zeilen}


# --- Regel W-1 ----------------------------------------------------------------------------------------------------

def urteil_w1(messung: dict[str, Any], alt: str, neu: str, vorverarbeitung: str = "keine") -> dict[str, Any]:
    """W-1 ueber alle Stufen ausser `sauber`, am Produktionsweg (`vorverarbeitung`): (a) Datum gewaehlt und Betrag
    zusammen (Mittel der beiden Anteile) mindestens 3 Prozentpunkte hoeher, (b) keine Stufe in Datum oder Betrag um
    mehr als 1 Vorlage schlechter, (c) Median der CER nicht hoeher, (d) Laufzeit je Seite hoechstens 2,5-fach. Ohne
    vollstaendige Messung beider: kein Wechsel."""
    je: dict[str, dict[str, dict]] = {alt: {}, neu: {}}
    for z in messung["zeilen"]:
        if z["leser"] in je and z["vorverarbeitung"] == vorverarbeitung and z["stufe"] != "sauber" \
                and z["status"] == "gemessen":
            je[z["leser"]][z["stufe"]] = z
    a, n = je[alt], je[neu]
    if not a or set(a) != set(n):
        return {"wechsel": False, "a": False, "b": False, "c": False, "d": False, "stufen": 0}

    def punkte(zeilen: dict[str, dict]) -> float:
        def anteil(treffer: str, soll_: str) -> float:
            gesamt = sum(z[soll_] for z in zeilen.values())
            return sum(z[treffer] for z in zeilen.values()) / gesamt if gesamt else 0.0

        return 50 * (anteil("datum_gewaehlt", "datum_n") + anteil("betrag_treffer", "betrag_soll"))

    gewinn = round(punkte(n) - punkte(a), 2)
    verlust = max(max(a[s][k] - n[s][k], 0) for s in a for k in ("datum_gewaehlt", "betrag_vorlagen"))
    cer_alt, cer_neu = (statistics.median(w for z in x.values() for w in z["cer_werte"]) for x in (a, n))
    zeit_alt, zeit_neu = (statistics.fmean(z["sekunden_je_seite"] for z in x.values()) for x in (a, n))
    faktor = round(zeit_neu / zeit_alt, 2) if zeit_alt else float("inf")
    aus = {"a": gewinn >= W1_GEWINN_PUNKTE, "b": verlust <= W1_VORLAGEN_SCHLECHTER, "c": cer_neu <= cer_alt,
           "d": faktor <= W1_LAUFZEIT_FAKTOR}
    return {"wechsel": all(aus.values()), **aus, "stufen": len(a), "gewinn_punkte": gewinn,
            "vorlagen_schlechter_max": verlust, "cer_median_alt": round(cer_alt, 4),
            "cer_median_neu": round(cer_neu, 4), "laufzeit_faktor": faktor}


# --- Ausgabe ------------------------------------------------------------------------------------------------------

def als_markdown(messung: dict[str, Any]) -> str:
    kopf = ["| Stufe | Leser | Vorverarbeitung | n | CER Mittel | CER Median | Datum gewählt | Datum Kandidat "
            "| Betrag | Beträge ganz | s/Seite |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    ausgefallen: dict[str, set[str]] = {}
    for z in messung["zeilen"]:
        wer = f"| {z['stufe']} | {z['leser']} | {z['vorverarbeitung']} |"
        if z["status"] != "gemessen":
            ausgefallen.setdefault(z["leser"], set()).add(z["status"])
            kopf.append(f"{wer} 0 | {z['status']} | – | – | – | – | – | – |")
            continue
        kopf.append(f"{wer} {z['n']} | {z['cer_mittel']:.3f} | {z['cer_median']:.3f} "
                    f"| {z['datum_gewaehlt']}/{z['datum_n']} | {z['datum_kandidaten']}/{z['datum_n']} "
                    f"| {z['betrag_treffer']}/{z['betrag_soll']} | {z['betrag_vorlagen']}/{z['betrag_n']} "
                    f"| {z['sekunden_je_seite']:.2f} |")
    nachsatz = [f"{leser}: {', '.join(sorted(arten))}" for leser, arten in sorted(ausgefallen.items())]
    return "\n".join([f"Vorlagen: {messung['vorlagen']}, parallel: {messung.get('parallel', 1)}", "", *kopf,
                      "", *nachsatz]) + "\n"


def _liste(wert: str | None) -> list[str] | None:
    return [t.strip() for t in wert.split(",") if t.strip()] if wert else None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Leser an verschlechterten erfundenen Seiten messen (nur Zahlen)")
    sub = p.add_subparsers(dest="befehl", required=True)
    m = sub.add_parser("messen")
    m.add_argument("--ausgabe", type=Path, required=True, help="neuer Ordner (z. B. unter $TMPDIR)")
    m.add_argument("--leser", help="Namen aus lokal_leser.LESER, mit Komma")
    m.add_argument("--stufen", help="Stufen mit Komma (Vorgabe: alle)")
    m.add_argument("--vorverarbeitungen", help="mit Komma (Vorgabe: alle)")
    m.add_argument("--tessdata", type=Path, help="zweiter Tesseract-Eintrag mit diesem Modellordner, dazu W-1")
    m.add_argument("--anzahl", type=int, help="nur die ersten N Vorlagen")
    m.add_argument("--parallel", type=int, default=1)
    args = p.parse_args(argv)
    try:
        namen = _liste(args.leser)
        leser = [x for x in ll.LESER if namen is None or x.name in namen]
        if namen and len(leser) != len(namen):
            raise Verweigert("unbekannter Leser")
        if args.tessdata is not None:
            zweiter = ll.TesseractLeser(tessdata=args.tessdata)
            if grund := zweiter.nicht_verfuegbar():
                print(f"{zweiter.titel}: nicht_verfuegbar ({grund})")
            leser.append(zweiter)
        pdfs = vorlagen(args.ausgabe)[:args.anzahl]
        ergebnis = messe(pdfs, leser, _liste(args.vorverarbeitungen) or list(VORVERARBEITUNGEN),
                         _liste(args.stufen), args.ausgabe, args.parallel)
    except Verweigert as exc:
        print(f"Abbruch: {exc}")
        return 2
    if args.tessdata is not None:
        ergebnis["w1"] = urteil_w1(ergebnis, "tesseract", zweiter.titel)
    ziel = pruefe_ordner(args.ausgabe)
    (ziel / "messung.json").write_text(json.dumps(ergebnis, indent=1), encoding="utf-8")
    (ziel / "messung.md").write_text(als_markdown(ergebnis), encoding="utf-8")
    print(als_markdown(ergebnis))
    if "w1" in ergebnis:
        print("W-1: " + " ".join(f"{k}={v}" for k, v in ergebnis["w1"].items()))
    print("geschrieben: messung.json, messung.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
