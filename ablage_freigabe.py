"""Freigabe und Arbeitsorte fuer die Ablage (Plan 03-02a): eine zentrale Pruefung vor jeder Verzeichnisanlage.

Blattmodul: nur Standardbibliothek und `yaml`, kein Projektmodul (lokal_aufbereiten benutzt es ohne Kreisimport).

- Testsperre (Plan 03-05a, B35): ist `DOK_NAMER_TEST` gesetzt, bricht jedes Lesen der Freigabeliste und jede
  Pruefung eines Arbeitsorts unter `<Projekt>/lokal` ab, bevor etwas geoeffnet wird; die Pfade kommen in Tests aus
  `DOK_NAMER_FREIGABE`, `DOK_NAMER_UMZUG` und `DOK_NAMER_ABLAGE`.
- Freigabeliste (R1): `lokal/ablage/freigabe.yaml`, pflegt nur der Nutzer, Schluessel `freigegeben` mit einer Liste
  absoluter Pfade. Die Datei muss eine gewoehnliche Datei des Benutzers sein, kein Symlink und nicht fuer Gruppe
  oder andere schreibbar; sonst Abbruch. Fehlt sie, ist nichts freigegeben.
- `pruefe_wurzel`: eine Wurzel ist nur gleich oder unterhalb eines Eintrags erlaubt (realpath, NFC, an
  Pfadgrenzen); ein Symlink nach aussen hilft nicht.
- `pruefe_arbeitsort` (Review D, Befund 9): ein Arbeitsordner liegt nie in oder unter einem Cloud-Ordner
  (`~/Library/CloudStorage`, `~/Library/Mobile Documents`) und nie gleich, unter oder ueber einer freigegebenen
  Wurzel (mit `wurzel` auch nicht gleich, unter oder ueber dieser). `lege_arbeitsordner_an` ist die einzige
  Stelle, die Arbeitsordner anlegt, und prueft zuerst.
- Arbeitsbereich (Befund 4): je kanonischer Wurzel genau ein Ordner `<basis>/<Wurzel-ID>` (erste 16 Hex der
  sha256 ueber den NFC-realpath); `wurzel.json` bindet ihn an die Wurzel, eine andere Bindung bricht ab.
- `Umfang` (Befund 12): die Themenordner, die ein Lauf bearbeitet; leer heisst ganze Wurzel.

Meldungen nennen nie Pfade.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import stat
import tempfile
import time
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

PROJEKT = Path(__file__).resolve().parent
TESTSPERRE = "DOK_NAMER_TEST"                  # gesetzt nur in der Testumgebung (tests/conftest.py)


def aus_umgebung(variable: str, vorgabe: Path) -> Path:
    """Pfad aus einer Umgebungsvariablen, sonst die Vorgabe unter `lokal/` (Plan 03-05a).

    Die Testumgebung setzt die Variablen (tests/conftest.py, Tabelle `UMGELEITET`); Unterprozesse eines Tests erben
    sie und lesen damit nie die echte Freigabeliste oder Arbeitsdaten (B35). Ausserhalb der Tests gilt die Vorgabe.
    """
    wert = os.environ.get(variable)
    return Path(wert) if wert else vorgabe


FREIGABE = aus_umgebung("DOK_NAMER_FREIGABE", PROJEKT / "lokal" / "ablage" / "freigabe.yaml")
CLOUD_ORDNER = (Path.home() / "Library" / "CloudStorage", Path.home() / "Library" / "Mobile Documents")
SCHEMA_WURZEL = "ablage-wurzel-v1"
KENNUNG_LAENGE = 16


class Abbruch(RuntimeError):
    """Der Lauf kann nicht weiter. Die Meldung ist fest formuliert und enthaelt nie Namen oder Inhalte."""


# --- Pfade -----------------------------------------------------------------------------------------------------

def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _echt(pfad: Path | str) -> str:
    """realpath, auch wenn der Pfad (noch) nicht existiert; NFC."""
    return _nfc(os.path.realpath(os.path.abspath(os.fspath(pfad))))


def _gleich_oder_unter(pfad: str, oben: str) -> bool:
    return pfad == oben or pfad.startswith(oben.rstrip(os.sep) + os.sep)


def _verschachtelt(a: str, b: str) -> bool:
    """a gleich, unter oder ueber b."""
    return _gleich_oder_unter(a, b) or _gleich_oder_unter(b, a)


# --- Testsperre ------------------------------------------------------------------------------------------------

def pruefe_testsperre(pfad: Path | str) -> None:
    """In der Testumgebung (`DOK_NAMER_TEST`) ist `<Projekt>/lokal` gesperrt: Abbruch, bevor etwas geoeffnet wird.

    Zuerst der Pfad als Text (beruehrt nichts), dann sein realpath (ein Symlink nach `lokal/` hilft nicht).
    """
    if not os.environ.get(TESTSPERRE):
        return
    lokal = _nfc(os.path.join(os.fspath(PROJEKT), "lokal"))
    if _gleich_oder_unter(_nfc(os.path.abspath(os.fspath(pfad))), lokal) or _gleich_oder_unter(_echt(pfad), lokal):
        raise Abbruch("Testumgebung: lokal/ ist gesperrt.")


# --- Freigabeliste ---------------------------------------------------------------------------------------------

def lade_freigabe(datei: Path | str | None = None) -> list[str]:
    """Die freigegebenen Wurzeln als NFC-realpaths. `None`: `FREIGABE` zur Aufrufzeit (Tests ersetzen ihn)."""
    datei = Path(FREIGABE if datei is None else datei)
    pruefe_testsperre(datei)
    try:
        st = os.lstat(datei)
    except FileNotFoundError:
        return []
    except OSError:
        raise Abbruch("die Freigabeliste ist nicht lesbar.") from None
    if not stat.S_ISREG(st.st_mode):
        raise Abbruch("die Freigabeliste ist keine gewoehnliche Datei.")
    if st.st_uid != os.getuid():
        raise Abbruch("die Freigabeliste gehoert einem anderen Benutzer.")
    if st.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise Abbruch("die Freigabeliste ist fuer andere schreibbar.")
    try:
        fd = os.open(datei, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as f:
            daten = yaml.safe_load(f.read().decode("utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        raise Abbruch("die Freigabeliste ist unlesbar.") from None
    if daten is None:
        return []
    eintraege = daten.get("freigegeben") if isinstance(daten, dict) else None
    if eintraege is None and isinstance(daten, dict) and "freigegeben" not in daten:
        raise Abbruch("die Freigabeliste hat keinen Schluessel `freigegeben`.")
    if eintraege is None:
        return []
    if not isinstance(eintraege, list) or not all(isinstance(e, str) and e for e in eintraege):
        raise Abbruch("die Freigabeliste muss eine Liste von Pfaden sein.")
    if not all(os.path.isabs(e) for e in eintraege):
        raise Abbruch("die Freigabeliste enthaelt einen relativen Pfad.")
    return [_echt(e) for e in eintraege]


def schalter_doppelte_vorhanden(datei: Path | str | None = None) -> bool:
    """Steht der fruehere Schalter `doppelte_archivieren` (03-02d) noch in Nutzer-Freigabeliste? Er wirkt nicht mehr
    (03-05o: inhaltsgleiche Duplikate raeumt `durchlauf` ohne Schalter lokal weg); nur fuer den Hinweis «Schalter
    entfaellt». Gleiche Besitz- und Rechtepruefung wie die Liste.
    """
    datei = Path(FREIGABE if datei is None else datei)
    try:
        lade_freigabe(datei)                     # Besitz, Rechte, Lesbarkeit; Fehler bleiben Abbruch
        if not datei.is_file():
            return False
        fd = os.open(datei, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as f:
            daten = yaml.safe_load(f.read().decode("utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return False
    return isinstance(daten, dict) and "doppelte_archivieren" in daten


def arbeitssicherung(datei: Path | str | None = None) -> Path | None:
    """Ziel der Arbeitsdaten-Sicherung aus Nutzer-Freigabeliste (`arbeitssicherung:`, 03-05j); fehlt er: None.

    Gleiche Besitz- und Rechtepruefung wie die Liste; ein Wert, der kein absoluter Pfad ist, bricht ab. Ob das Ziel
    erlaubt ist (nicht in der Cloud, nicht unter einer Wurzel), prueft `ablage_sicherung.pruefe_ziel`.
    """
    datei = Path(FREIGABE if datei is None else datei)
    lade_freigabe(datei)
    if not datei.is_file():
        return None
    try:
        fd = os.open(datei, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as f:
            daten = yaml.safe_load(f.read().decode("utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        raise Abbruch("die Freigabeliste ist unlesbar.") from None
    wert = daten.get("arbeitssicherung") if isinstance(daten, dict) else None
    if wert is None:
        return None
    if not isinstance(wert, str) or not os.path.isabs(wert):
        raise Abbruch("`arbeitssicherung` in der Freigabeliste muss ein absoluter Pfad sein.")
    return Path(wert)


def in_cloud(pfad: Path | str, ordner: Iterable[Path | str] | None = None) -> bool:
    """Pfad (realpath, nicht strikt) gleich oder unter einem Cloud-Ordner (Text oder dessen realpath)."""
    echt = _echt(pfad)
    roh = _nfc(os.path.abspath(os.fspath(pfad)))
    for wolke in CLOUD_ORDNER if ordner is None else ordner:
        for kandidat in {_nfc(os.path.abspath(os.fspath(wolke))), _echt(wolke)}:
            if _gleich_oder_unter(echt, kandidat) or _gleich_oder_unter(roh, kandidat):
                return True
    return False


def pruefe_wurzel(pfad: Path | str, datei: Path | str | None = None) -> Path:
    """Die Wurzel muss ein Ordner sein, gleich oder unterhalb eines Eintrags; gibt ihren realpath zurueck."""
    if not os.path.isdir(pfad):
        raise Abbruch("WURZEL ist kein Ordner.")
    echt = _echt(pfad)
    if not any(_gleich_oder_unter(echt, e) for e in lade_freigabe(datei)):
        raise Abbruch("die Wurzel ist nicht freigegeben (Freigabeliste).")
    return Path(os.path.realpath(pfad))


def pruefe_arbeitsort(pfad: Path | str, wurzel: Path | str | None = None, datei: Path | str | None = None) -> Path:
    """Die zentrale Pruefung vor jeder Anlage eines Arbeitsordners; gibt den realpath zurueck."""
    pruefe_testsperre(pfad)
    if in_cloud(pfad):
        raise Abbruch("ein Arbeitsordner laege in einem Cloud-Ordner.")
    echt = _echt(pfad)
    if any(_verschachtelt(echt, e) for e in lade_freigabe(datei)):
        raise Abbruch("ein Arbeitsordner laege in, unter oder ueber einer freigegebenen Wurzel.")
    if wurzel is not None and _verschachtelt(echt, _echt(wurzel)):
        raise Abbruch("ein Arbeitsordner laege in, unter oder ueber dem gelesenen Ordner.")
    return Path(os.path.realpath(os.path.abspath(os.fspath(pfad))))


def lege_arbeitsordner_an(pfad: Path | str, wurzel: Path | str | None = None, eltern: bool = True) -> Path:
    """Zuerst `pruefe_arbeitsort`, dann (Eltern und) Ordner 0700; kein Teil darf ein Symlink sein."""
    echt = pruefe_arbeitsort(pfad, wurzel)
    pfad = Path(os.path.abspath(os.fspath(pfad)))
    if pfad.is_symlink():
        raise Abbruch("ein Ausgabeordner ist eine Verknuepfung.")
    if eltern:
        fehlend = [p for p in [*reversed(pfad.parents), pfad] if not os.path.lexists(p)]
    else:
        fehlend = [] if os.path.lexists(pfad) else [pfad]
    for p in fehlend:
        with contextlib.suppress(FileExistsError):         # ein zweiter Prozess war gleichzeitig schneller
            os.mkdir(p, 0o700)
        os.chmod(p, 0o700)
    if pfad.is_symlink() or not pfad.is_dir():
        raise Abbruch("ein Ausgabeordner ist eine Verknuepfung.")
    os.chmod(pfad, 0o700)
    return echt


# --- Arbeitsbereich je Wurzel ----------------------------------------------------------------------------------

def wurzel_id(realpath: Path | str) -> str:
    """Erste 16 Hex der sha256 ueber den NFC-realpath."""
    text = _nfc(os.fspath(realpath))
    return hashlib.sha256(text.encode("utf-8", errors="surrogateescape")).hexdigest()[:KENNUNG_LAENGE]


def _schreibe_atomar(ziel: Path, daten: bytes) -> None:
    fd, name = tempfile.mkstemp(dir=ziel.parent, prefix=".neu-")
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(daten)
        os.replace(name, ziel)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(name)


def _lies_bindung(datei: Path) -> dict[str, Any]:
    try:
        if datei.is_symlink():
            raise ValueError
        daten = json.loads(datei.read_text(encoding="ascii"))
        if not isinstance(daten, dict) or daten.get("schema") != SCHEMA_WURZEL:
            raise ValueError
    except (OSError, ValueError, UnicodeDecodeError):
        raise Abbruch("wurzel.json ist unlesbar oder fremd.") from None
    return daten


def binde(bereich: Path | str, wurzel: Path | str) -> None:
    """Bindet `bereich` an `wurzel` (schreibt `wurzel.json`, wenn sie fehlt); eine andere Bindung bricht ab."""
    bereich = Path(bereich)
    echt = _nfc(os.path.realpath(wurzel))
    datei = bereich / "wurzel.json"
    if not os.path.lexists(datei):
        _schreibe_atomar(datei, json.dumps({
            "schema": SCHEMA_WURZEL, "wurzel_id": wurzel_id(echt), "wurzel": echt,
            "erstellt_ns": time.time_ns()}, ensure_ascii=True, indent=1).encode("ascii"))
        return
    daten = _lies_bindung(datei)
    if daten.get("wurzel") != echt or daten.get("wurzel_id") != wurzel_id(echt):
        raise Abbruch("der Arbeitsbereich gehoert zu einer anderen Wurzel.")


def arbeitsbereich(wurzel: Path | str, basis: Path | str) -> Path:
    """`basis/<Wurzel-ID>`, angelegt ueber die zentrale Pruefung und an die Wurzel gebunden."""
    echt = os.path.realpath(wurzel)
    bereich = lege_arbeitsordner_an(Path(basis) / wurzel_id(echt), echt)
    binde(bereich, echt)
    return bereich


# --- Umfang ----------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Umfang:
    """Relative Ordnerpfade (NFC), die ein Lauf bearbeitet; leer heisst ganze Wurzel."""
    ordner: frozenset[str] = frozenset()

    @classmethod
    def aus(cls, ordner: Iterable[str]) -> Umfang:
        return cls(frozenset(_nfc(o).strip("/") for o in ordner if o and o.strip("/")))

    @property
    def ganz(self) -> bool:
        return not self.ordner

    def enthaelt(self, rel: str) -> bool:
        if self.ganz:
            return True
        rel = _nfc(rel).strip("/")
        return any(rel == o or rel.startswith(o + "/") for o in self.ordner)

    def deckt(self, anderer: Umfang) -> bool:
        """Deckt dieser Umfang den anderen ganz?"""
        if self.ganz:
            return True
        return not anderer.ganz and all(self.enthaelt(o) for o in anderer.ordner)

    def als_liste(self) -> list[str]:
        return sorted(self.ordner)

    def teile(self, einheiten: Iterable[Any]) -> tuple[list[Any], Counter]:
        """(Einheiten im Umfang, Zaehlung ausserhalb: dateien, platzhalter)."""
        innen: list[Any] = []
        aussen: Counter = Counter()
        for e in einheiten:
            if self.enthaelt(e.rel):
                innen.append(e)
            else:
                aussen["dateien"] += 1
                if getattr(e, "platzhalter", False):
                    aussen["platzhalter"] += 1
        return innen, aussen
