"""Leser (Plan 03-05s): ein gemeinsamer Ergebnistyp fuer jede Texterkennung und eine geordnete Liste `LESER`.

Bis 03-05s waren Vision und Tesseract als Zweige fest in `lokal_aufbereiten._lies_seite`,
`ablage_verbessern.waehle_lesung` und der Kandidatenschleife in `ablage_verbessern.bearbeite` verdrahtet. Jetzt ist
ein Leser ein Eintrag in `LESER`; ein weiterer Leser (RapidOCR, ein anderes Modell) braucht keinen Umbau, nur einen
Eintrag. Das Verhalten ist dabei gleich geblieben (Charakterisierung in `tests/test_lokal_leser.py`).

`Lesung`: Leser, Version, dpi, Vorverarbeitung, Drehung, Masse und Zeilen mit Woertern; jede Box normiert 0..1 als
(x0, y0, x1, y1), Ursprung oben links, in der gelesenen Lage (`drehung` sagt die Lage). `konfidenz_ebene` ist `wort`
(Tesseract) oder `zeile` (Vision: das Programm liefert je Wort nur Ecken, die Woerter erben die Zeilenkonfidenz).
`Lesung.text` ist der Text, den die Aufbereitung bisher aus derselben Lesung nahm (`Ocr.text` bzw. Vision-Text).

Leser (Protokoll `Leser`):
- `name`, `version()` (einmal je Lauf bestimmt), `verfuegbar(nur_tesseract)`;
- `seite(ziel, sha, nr, roh, zahlen, basis, foto)`: eine Seite der Aufbereitung aus ihrem Bild unter `seiten/`
  (`lokal_aufbereiten.Seite`), None: dieser Leser hat fuer die Seite nichts (dann der naechste in `LESER`);
- `kandidat(lage)`: die Textschicht-Fassung fuer `verbessern` als (Datei oder None, Grund).

Reihenfolge: `LESER` ist die Reihenfolge der Versuche in `_lies_seite` (Vision, sonst Tesseract). Die Wahl in
`waehle_lesung` geht nach `besser_gelesen`; bei Gleichstand gilt `GLEICHSTAND_VORRANG` (Tesseract, der bisherige Weg).

Fest verdrahtet bleiben (begruendet, Plan S-1): die Lage (`ergaenze_lage`, `tesseract_lage`, `vision_lage`) und
`neulesung` (der Vision-Schluessel `blatt` fuer den Zuschnitt; nur Vision kann das).

Rohlesung (Plan S-2): jede Lesung, die in `aufbereiten` (Vision, Tesseract-TSV, Versuche `sw_300`/`grau_300`, Sauvola)
oder `verbessern` (Vision der Zwischenfassung, Neulesung) entsteht, liegt dauerhaft unter
`<bereich>/lesungen/<sha[:2]>/<sha>-<nr>-<leser>-<inhalt12>.json.gz` (Schema `rohlesung-v1`, gzip ohne Zeitstempel,
0400; `inhalt12` = sha256 des unkomprimierten JSON: gleiche Lesung, gleiche Datei; nie ueberschrieben, nie geloescht,
auch nicht bei `neu-einlesen` oder Ruecknahme). Je Ablage ein Ereignis `rohlesung` an den gelesenen Bytes mit
Kennzahlen und Dateiverweis, nie mit Woertern (`lege_ab`). Schreibfehler werden gezaehlt (`ZAEHLER`), nie ein
Abbruch. Die Tesseract-Lesung, die ocrmypdf intern fuer die Textschicht macht, und die Lagen-Lesungen von
`tesseract_lage` werden nicht gespeichert.

Modellordner (03-05t): `tessdata_ordner()` ist die eine Stelle; `tesseract_umgebung` setzt `TESSDATA_PREFIX` in
`lokal_aufbereiten.lies_bild`, in `ablage_verbessern._umgebung` (ocrmypdf, OSD) und in
`ablage_bildpruefung.lies_zahlen`. `lokal_text` und `lokal_eval` (Phase 02, nicht in der Ablage-Kette) bleiben beim
installierten Modell.
"""

from __future__ import annotations

import contextlib
import contextvars
import csv
import gzip
import hashlib
import io
import json
import os
import platform
import re
import subprocess
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from PIL import Image

    import lokal_aufbereiten as auf

import ablage_freigabe as af

Box = tuple[float, float, float, float]
SCHEMA_ROHLESUNG = "rohlesung-v1"
ORDNER = "lesungen"
ZWECKE = ("aufbereiten", "versuch", "sauvola", "textschicht", "neulesung")
# Je Prozess: neu geschriebene Dateien, schon vorhandene, Bytes der neuen, Fehler (Zeile `Rohlesung:` im Durchlauf)
ZAEHLER: Counter = Counter()
KONFIDENZ_EBENEN = ("wort", "zeile")
PSM = 3
GLEICHSTAND_VORRANG = ("tesseract", "vision")
# 03-05t (W-1): eigener Tesseract-Modellordner fuer die Ablage-Kette. None: das installierte Modell (heutiger Stand,
# solange W-1 nicht erfuellt ist). Nur nach einer Messung nach W-1 setzen, mit den Zahlen in 03-PDF-RECHERCHE V11.
TESSDATA_WAHL: Path | None = None


# --- Ergebnistyp --------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Wort:
    text: str
    box: Box
    konfidenz: float


@dataclass(frozen=True)
class Zeile:
    text: str
    box: Box
    konfidenz: float
    woerter: tuple[Wort, ...] = ()


@dataclass(frozen=True)
class Lesung:
    leser: str
    version: str
    dpi: int | None
    vorverarbeitung: str
    drehung: int
    breite: int
    hoehe: int
    zeilen: tuple[Zeile, ...]
    konfidenz_ebene: str
    # Ab dieser Konfidenz steht ein Wort im Text (Tesseract: `lokal_aufbereiten.KANDIDAT_AB` / 100)
    text_ab: float = field(default=0.0)

    @property
    def text(self) -> str:
        if self.konfidenz_ebene == "zeile":
            return "\n".join(z.text for z in self.zeilen)
        zeilen = [" ".join(w.text for w in z.woerter if w.konfidenz >= self.text_ab) for z in self.zeilen]
        return "\n".join(z for z in zeilen if z)

    @property
    def woerter(self) -> int:
        return sum(len(z.woerter) or len(z.text.split()) for z in self.zeilen)

    @property
    def konfidenz_mittel(self) -> float | None:
        werte = [w.konfidenz for z in self.zeilen for w in z.woerter] if self.konfidenz_ebene == "wort" else \
            [z.konfidenz for z in self.zeilen]
        return round(sum(werte) / len(werte), 4) if werte else None


def _vereint(boxen: list[Box]) -> Box:
    return (min(b[0] for b in boxen), min(b[1] for b in boxen), max(b[2] for b in boxen), max(b[3] for b in boxen))


def _klemme(wert: float) -> float:
    return min(max(wert, 0.0), 1.0)


def _box(x0: float, y0: float, x1: float, y1: float) -> Box:
    """Normiert, auf 4 Stellen (1/10000 der Seite, unter 0,03 mm bei A4): spart in der Rohlesung ein Drittel."""
    return tuple(round(_klemme(v), 4) for v in (x0, y0, x1, y1))


def lesung_aus_tsv(tsv: str, dpi: int | None = None, vorverarbeitung: str = "", drehung: int = 0,
                   version: str = "") -> Lesung:
    """Die Tesseract-TSV als Lesung: alle Woerter (auch unsichere), Zeilen je (Block, Absatz, Zeile) in Lesefolge.
    Gelesen wie `lokal_aufbereiten.lese_tsv`, damit `Lesung.text` gleich `Ocr.text` ist."""
    import lokal_aufbereiten as auf

    zeilen: dict[tuple[str, str, str], list[Wort]] = {}
    breite = hoehe = 0
    for r in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        wort = (r.get("text") or "").strip()
        try:
            conf, b, h = float(r["conf"]), int(r["width"]), int(r["height"])
        except (KeyError, TypeError, ValueError):
            continue
        if r.get("level") == "1":
            breite, hoehe = b, h
        if not wort or conf < 0:
            continue
        box: Box = (0.0, 0.0, 0.0, 0.0)
        if breite and hoehe and r.get("left") and r.get("top"):
            x, y = int(r["left"]) / breite, int(r["top"]) / hoehe
            box = _box(x, y, x + b / breite, y + h / hoehe)
        zeilen.setdefault((r["block_num"], r["par_num"], r["line_num"]), []).append(
            Wort(wort, box, _klemme(conf / 100)))
    aus = tuple(Zeile(" ".join(w.text for w in ws), _vereint([w.box for w in ws]),
                      round(sum(w.konfidenz for w in ws) / len(ws), 4), tuple(ws)) for ws in zeilen.values())
    return Lesung("tesseract", version, dpi, vorverarbeitung, drehung, breite, hoehe, aus, "wort",
                  auf.KANDIDAT_AB / 100)


def _box_aus_ecken(ecken: Any) -> Box:
    """Vision-Ecken (normiert, Ursprung unten links) als Box mit Ursprung oben links."""
    xs = [float(x) for x, _y in ecken]
    ys = [1.0 - float(y) for _x, y in ecken]
    return _box(min(xs), min(ys), max(xs), max(ys))


def lesung_aus_vision(daten: dict[str, Any], dpi: int | None = None, vorverarbeitung: str = "",
                      version: str = "") -> Lesung:
    """Ein Ergebnis des Vision-Programms (`.vision.json`) als Lesung; ValueError, wenn es nicht passt. Die Drehung
    ist die des Bildes (0): Vision liest jede Lage, die Zeilenrichtung steckt in den Boxen."""
    try:
        zeilen = []
        for z in daten["zeilen"]:
            konfidenz = _klemme(float(z["konfidenz"]))
            woerter = tuple(Wort(str(w["text"]), _box_aus_ecken(w["ecken"]), konfidenz) for w in z.get("woerter", ()))
            zeilen.append(Zeile(str(z["text"]), _box_aus_ecken(z["ecken"]), konfidenz, woerter))
        return Lesung("vision", version, dpi, vorverarbeitung, 0, int(float(daten["breite"])),
                      int(float(daten["hoehe"])), tuple(zeilen), "zeile")
    except (KeyError, TypeError, IndexError) as exc:
        raise ValueError("keine Vision-Lesung") from exc


# --- Modellordner (03-05t) ----------------------------------------------------------------------------------------

_TESSDATA_AUFRUF: contextvars.ContextVar[Path | None] = contextvars.ContextVar("tessdata", default=None)


def pruefe_modellordner(ordner: Path) -> str | None:
    """Warum `ordner` als `TESSDATA_PREFIX` nicht taugt, sonst None: `ordner_fehlt`, `sprache_fehlt:<kuerzel>`
    (`OCR_SPRACHEN`) oder `konfiguration_fehlt` (ohne `configs/tsv` gibt tesseract keine TSV aus, gemessen)."""
    import lokal_aufbereiten as auf

    if not Path(ordner).is_dir():
        return "ordner_fehlt"
    for sprache in auf.OCR_SPRACHEN.split("+"):
        if not (Path(ordner) / f"{sprache}.traineddata").is_file():
            return f"sprache_fehlt:{sprache}"
    return None if (Path(ordner) / "configs" / "tsv").is_file() else "konfiguration_fehlt"


def tessdata_ordner() -> Path | None:
    """Die eine Stelle fuer den Modellordner der Ablage-Kette (Aufbereitung, ocrmypdf, OSD, Ziffernprobe): der Ordner
    des laufenden `TesseractLeser(tessdata=...)`, sonst `TESSDATA_WAHL`, None fuer das installierte Modell. Taugt
    die Wahl nicht mehr (dazu `osd` fuer die Lage), gilt das installierte Modell und `tessdata_best_fehlt` zaehlt."""
    if (eigen := _TESSDATA_AUFRUF.get()) is not None:
        return eigen
    if TESSDATA_WAHL is None:
        return None
    if pruefe_modellordner(TESSDATA_WAHL) or not (Path(TESSDATA_WAHL) / "osd.traineddata").is_file():
        ZAEHLER["tessdata_best_fehlt"] += 1
        return None
    return Path(TESSDATA_WAHL)


def tesseract_umgebung(umgebung: dict[str, str] | None = None) -> dict[str, str] | None:
    """`umgebung` fuer einen Aufruf von tesseract oder ocrmypdf. Ohne gewaehlten Ordner unveraendert (None bleibt
    None: geerbt), sonst eine Kopie mit `TESSDATA_PREFIX`."""
    ordner = tessdata_ordner()
    if ordner is None:
        return umgebung
    return {**(os.environ if umgebung is None else umgebung), "TESSDATA_PREFIX": str(ordner)}


@contextlib.contextmanager
def _mit_modellordner(ordner: Path | None):
    if ordner is None:
        yield
        return
    marke = _TESSDATA_AUFRUF.set(Path(ordner))
    try:
        yield
    finally:
        _TESSDATA_AUFRUF.reset(marke)


# --- Leser --------------------------------------------------------------------------------------------------------

@dataclass
class Kandidatlage:
    """Was ein Leser fuer seine Textschicht-Fassung in `verbessern` braucht."""
    basis: Path                   # die Eingabe der Textschicht (bei Begradigen die begradigte Fassung)
    bau: Path
    bereich: Path | None
    titel: str | None
    seitenzahl: int
    gebaut: Path | None           # die mit ocrmypdf gebaute Fassung (Tesseract-Textschicht)
    rohe: list | None = None      # 03-05s: hierhin legen die Leser ihre abgelegten Rohlesungen (Ereignis nach der Wahl)


class Leser(Protocol):
    name: str

    def version(self) -> str: ...

    def verfuegbar(self, nur_tesseract: bool) -> bool: ...

    def seite(self, ziel: Path, sha: str, nr: int, roh: Image.Image, zahlen: Counter,
              basis: Image.Image | None = None, foto: bool = False) -> auf.Seite | None: ...

    def kandidat(self, lage: Kandidatlage) -> tuple[Path | None, str | None]: ...


_VERSIONEN: dict[Any, str] = {}


def _tesseract_ausgabe(*argumente: str) -> str:
    """Ausgabe von `tesseract <argumente>` (Tests ersetzen sie)."""
    import lokal_aufbereiten as auf

    try:
        lauf = subprocess.run([auf._werkzeug("tesseract"), *argumente], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired, Exception):  # noqa: BLE001 - Version ist nie ein Abbruch
        return ""
    return (lauf.stdout or lauf.stderr or b"").decode("utf-8", errors="replace")


def _kurz(pfad: Path) -> str:
    try:
        return hashlib.sha256(pfad.read_bytes()).hexdigest()[:12]
    except OSError:
        return "fehlt"


class TesseractLeser:
    name = "tesseract"

    def __init__(self, tessdata: Path | None = None) -> None:
        """`tessdata` (03-05t, Messung): eigener Modellordner, `TESSDATA_PREFIX` nur fuer die Aufrufe dieses
        Eintrags; ohne ihn gilt `tessdata_ordner()`."""
        self.tessdata = None if tessdata is None else Path(tessdata).expanduser().resolve()

    @property
    def titel(self) -> str:
        return self.name if self.tessdata is None else f"{self.name}_eigen"

    def version(self) -> str:
        """Erste Zeile von `tesseract --version`, Sprachen, psm, Schwellwertverfahren und je Sprache ein Kuerzel der
        `.traineddata` (macht einen Modellwechsel sichtbar); `fehlt` statt Absturz."""
        eigen = self.tessdata or tessdata_ordner()
        schluessel = self.name if eigen is None else (self.name, str(eigen))
        if schluessel not in _VERSIONEN:
            import lokal_aufbereiten as auf

            erste = (_tesseract_ausgabe("--version").strip().splitlines() or ["?"])[0].strip()[:80]
            treffer = None if eigen else re.search(r'"([^"]+)"', _tesseract_ausgabe("--list-langs"))
            ordner = eigen or (Path(treffer.group(1)) if treffer else None)
            modelle = ", ".join(f"{s}={_kurz(ordner / f'{s}.traineddata') if ordner else 'fehlt'}"
                                for s in auf.OCR_SPRACHEN.split("+"))
            _VERSIONEN[schluessel] = f"{erste}; {auf.OCR_SPRACHEN}; psm={PSM}; schwelle=otsu|sauvola; {modelle}"
        return _VERSIONEN[schluessel]

    def nicht_verfuegbar(self) -> str | None:
        """Grund, warum der eigene Modellordner nicht geht; None beim installierten Modell."""
        return None if self.tessdata is None else pruefe_modellordner(self.tessdata)

    def verfuegbar(self, nur_tesseract: bool) -> bool:
        return self.nicht_verfuegbar() is None

    def seite(self, ziel: Path, sha: str, nr: int, roh: Image.Image, zahlen: Counter,
              basis: Image.Image | None = None, foto: bool = False) -> auf.Seite | None:
        import lokal_aufbereiten as auf

        with _mit_modellordner(self.tessdata):
            seite = auf.bereite_seite(roh, nr, foto)
        zahlen["sauvola_besser"] += bool((seite.werte or {}).get("sauvola"))
        return seite

    def kandidat(self, lage: Kandidatlage) -> tuple[Path | None, str | None]:
        return lage.gebaut, None


class VisionLeser:
    name = "vision"

    def version(self, programm: str | None = None) -> str:
        """sha256-Kuerzel des gebauten Programms und die macOS-Version."""
        if self.name not in _VERSIONEN:
            import lokal_aufbereiten as auf

            datei = Path(programm or auf.VISION_VORGABE).expanduser()
            _VERSIONEN[self.name] = f"vision_ocr {_kurz(datei)}; macos {platform.mac_ver()[0] or '?'}"
        return _VERSIONEN[self.name]

    def verfuegbar(self, nur_tesseract: bool) -> bool:
        return not nur_tesseract

    def seite(self, ziel: Path, sha: str, nr: int, roh: Image.Image, zahlen: Counter,
              basis: Image.Image | None = None, foto: bool = False) -> auf.Seite | None:
        import lokal_aufbereiten as auf

        try:
            daten = json.loads(auf.ergebnisdatei(ziel / "seiten" / auf.bildname(sha, nr)).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        lesung = auf.lese_vision_daten(daten)
        if lesung is None:
            return None
        seite = auf.seite_aus_vision(roh, nr, lesung)
        if basis is not None and seite.werte:
            seite.werte.update(auf._tintenwerte(basis, lesung.ocr.kaesten, lesung.drehung))
        with contextlib.suppress(ValueError):            # 03-05s: dieselbe Lesung als Rohlesung
            seite.rohe = [{"zweck": "aufbereiten", "lesung": lesung_aus_vision(daten), "gewaehlt": True}]
        return seite

    def kandidat(self, lage: Kandidatlage) -> tuple[Path | None, str | None]:
        import ablage_verbessern as av

        return av.vision_fassung(lage.basis, lage.bau, lage.bereich, lage.titel, lage.seitenzahl, lage.rohe)


LESER: tuple[Leser, ...] = (VisionLeser(), TesseractLeser())


def namen() -> tuple[str, ...]:
    return tuple(x.name for x in LESER)


def wahlfolge(namen_: list[str]) -> list[str]:
    """Reihenfolge, in der `waehle_lesung` vergleicht: zuerst `GLEICHSTAND_VORRANG`, dann die uebrigen wie gegeben.
    Ein spaeterer gewinnt nur, wenn er besser liest; so gilt bei Gleichstand der Vorrang."""
    return [n for n in GLEICHSTAND_VORRANG if n in namen_] + [n for n in namen_ if n not in GLEICHSTAND_VORRANG]


# --- Rohlesung dauerhaft (03-05s, S-2) ----------------------------------------------------------------------------

def als_daten(lesung: Lesung) -> dict[str, Any]:
    return {"schema": SCHEMA_ROHLESUNG, "leser": lesung.leser, "version": lesung.version, "dpi": lesung.dpi,
            "vorverarbeitung": lesung.vorverarbeitung, "drehung": lesung.drehung, "breite": lesung.breite,
            "hoehe": lesung.hoehe, "konfidenz_ebene": lesung.konfidenz_ebene, "text_ab": lesung.text_ab,
            "zeilen": [{"text": z.text, "box": list(z.box), "konfidenz": z.konfidenz,
                        "woerter": [{"text": w.text, "box": list(w.box), "konfidenz": w.konfidenz}
                                    for w in z.woerter]} for z in lesung.zeilen]}


def aus_daten(daten: dict[str, Any]) -> Lesung:
    if daten.get("schema") != SCHEMA_ROHLESUNG:
        raise ValueError("keine Rohlesung")
    zeilen = tuple(Zeile(z["text"], tuple(z["box"]), z["konfidenz"],
                         tuple(Wort(w["text"], tuple(w["box"]), w["konfidenz"]) for w in z["woerter"]))
                   for z in daten["zeilen"])
    return Lesung(daten["leser"], daten["version"], daten["dpi"], daten["vorverarbeitung"], daten["drehung"],
                  daten["breite"], daten["hoehe"], zeilen, daten["konfidenz_ebene"], daten.get("text_ab", 0.0))


def _fsync_ordner(ordner: Path) -> None:
    fd = os.open(ordner, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def speichere_rohlesung(bereich: Path, sha: str, nr: int, lesung: Lesung) -> tuple[Path, bool]:
    """(Datei, neu geschrieben). Temporaer, fsync, 0400, dann als harter Verweis unter dem endgueltigen Namen
    (scheitert, wenn er schon besteht: nie ueberschrieben), Ordner-fsync. OSError geht an den Aufrufer."""
    roh = json.dumps(als_daten(lesung), ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ordner = Path(bereich) / ORDNER / sha[:2]
    datei = ordner / f"{sha}-{nr}-{lesung.leser}-{hashlib.sha256(roh).hexdigest()[:12]}.json.gz"
    if datei.is_file():
        return datei, False
    if not ordner.is_dir():
        af.lege_arbeitsordner_an(ordner)
    teil = ordner / f".teil-{os.getpid()}-{datei.name}"
    try:
        fd = os.open(teil, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(gzip.compress(roh, mtime=0))
            f.flush()
            os.fsync(f.fileno())
        os.chmod(teil, 0o400)
        try:
            os.link(teil, datei)
        except FileExistsError:            # ein zweiter Prozess war schneller: dieselbe Lesung
            return datei, False
        _fsync_ordner(ordner)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(teil)
    return datei, True


def lade_rohlesung(datei: Path) -> Lesung:
    return aus_daten(json.loads(gzip.decompress(Path(datei).read_bytes())))


def ereignis_daten(bereich: Path, datei: Path, sha: str, nr: int, lesung: Lesung, zweck: str, gewaehlt: bool,
                   fassung_sha256: str | None = None) -> dict[str, Any]:
    """Nur Kennzahlen und der Dateiverweis, nie Woerter (T-03-S1)."""
    daten = {"sha256": sha, "seite": nr, "leser": lesung.leser, "version": lesung.version, "dpi": lesung.dpi,
             "vorverarbeitung": lesung.vorverarbeitung, "zweck": zweck,
             "datei": Path(datei).relative_to(bereich).as_posix(),
             "datei_sha256": hashlib.sha256(Path(datei).read_bytes()).hexdigest(), "woerter": lesung.woerter,
             "konfidenz_mittel": lesung.konfidenz_mittel, "gewaehlt": bool(gewaehlt)}
    if fassung_sha256:
        daten["fassung_sha256"] = fassung_sha256
    return daten


def lege_ab(bereich: Path, sha: str, nr: int, lesung: Lesung, zweck: str, gewaehlt: bool,
            fassung_sha256: str | None = None, melden: bool = True) -> dict[str, Any] | None:
    """Rohlesung ablegen und (mit `melden`) dem Ereignis-Haken der Aufbereitung melden, wenn er Rohlesungen nimmt
    (`ae.StufenHaken.rohlesung`). None bei einem Schreibfehler: gezaehlt, nie ein Abbruch."""
    try:
        datei, neu = speichere_rohlesung(bereich, sha, nr, lesung)
        daten = ereignis_daten(bereich, datei, sha, nr, lesung, zweck, gewaehlt, fassung_sha256)
    except (OSError, ValueError, af.Abbruch):
        ZAEHLER["fehler"] += 1
        return None
    ZAEHLER["neu" if neu else "vorhanden"] += 1
    if neu:
        ZAEHLER["bytes"] += Path(datei).stat().st_size
    if melden:
        import lokal_aufbereiten as auf

        haken = auf._ereignis_haken.get()
        if haken is not None and hasattr(haken, "rohlesung"):
            haken.rohlesung(daten)
    return daten


def bestand(bereich: Path) -> tuple[int, int]:
    """(Dateien, Bytes) unter `<bereich>/lesungen`."""
    dateien = [p for p in (Path(bereich) / ORDNER).rglob("*.json.gz") if p.is_file()] \
        if (Path(bereich) / ORDNER).is_dir() else []
    return len(dateien), sum(p.stat().st_size for p in dateien)
