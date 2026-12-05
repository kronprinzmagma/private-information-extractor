r"""Ablage umziehen (Plan 03-01): ganze Ordner nach einer Zuordnung in die neue Struktur, Doppelte und alte
Originale ins Archiv. Umbenennen je Dokument gehoert nicht hierher (03-02).

    python ablage_umzug.py inventar WURZEL                      je Datei Pfad, Groesse, mtime, sha256
    python ablage_umzug.py vorschlag WURZEL                     Vorschlag (JSON) und Seite vorschlag.html
                                                               (oben je Ordner, Einzelliste eingeklappt)
    python ablage_umzug.py ausfuehren VORSCHLAG [--nur ZIEL]    verschieben nach Vorschlag, mit Journal
    python ablage_umzug.py zurueck JOURNAL | --alle             rueckwaerts; neuere Journale zuerst
    python ablage_umzug.py pruefen WURZEL                       jede sha256 des Inventars noch vorhanden?
    python ablage_umzug.py sicherung-pruefen WURZEL SICHERUNG   liegt jeder Inhalt in der Vollsicherung? Marke
    python ablage_umzug.py bericht JOURNAL                      lesbare Seite «was ist wohin»

Arbeitsdateien liegen in `lokal/umzug/` (gitignoriert, 0700/0600): `zuordnung.yaml` (pflegt der Nutzer),
`inventar.json`, `sicherung-marke.json`, `vorschlag-<zeit>.json`, `vorschlag.html`, `journal-<zeit>.jsonl`,
`zurueck-<zeit>.jsonl`, `bericht-<journal>.html` und optional `verknuepfung.json`.
Nur dort und in der Seite stehen Namen; Bildschirm und Fehlermeldungen
nennen nur Zahlen und Ausnahmeklassen. Zielordner erscheinen am Bildschirm als Nummer (Liste in der Seite);
`--nur` nimmt die Nummer oder den Namen.

`zuordnung.yaml`:

    struktur: [01_Wohnen, 02_Bank]       # erlaubte Zielordner (optional; leer: jedes Ziel erlaubt)
    archiv: 99_Archiv                    # optional, Vorgabe 99_Archiv
    ordner:                              # alter Ordner (relativ zur WURZEL) -> Ziel | je_dokument | offen
      Ablage/Bank: 02_Bank
      Ablage/Varia: offen

Unterordner erben die Zuordnung des naechsten genannten Elternordners; ihr Unterpfad bleibt unter dem Ziel
erhalten (`Ablage/Bank/2019/x.pdf` -> `02_Bank/2019/x.pdf`). Nicht genannte Ordner sind `offen`. Pfade werden
NFC-normalisiert verglichen (macOS liefert NFD). Doppelte (gleiche sha256): ein Exemplar bleibt (Vorrang
eigener Ordner > `umbenannt` > `dok-namer-inbox` > `Inbox`, dann sprechender Name vor Scanname, dann kuerzester
Pfad), die anderen gehen nach `<archiv>/doppelt/<alter Pfad>`. Dateien unter `umbenannt` gehen nach
`<archiv>/originale/<alter Pfad>`, wenn ein bytegleiches Exemplar ausserhalb von `umbenannt` bleibt oder eine
in `verknuepfung.json` (`{"paare": [{"original": sha, "benannt": sha}]}`) verknuepfte benannte Fassung; sonst
`offen`. `je_dokument` und `offen` bleiben liegen. Was schon im Archiv liegt, bleibt (`archiv`).

Sicherheit: nur unterhalb der WURZEL, keinem Symlink folgen (Symlinks werden gezaehlt, nie gelesen oder
verschoben), keine `..`. Verschoben wird nur per `rename` auf demselben Volume, ohne Ueberschreiben
(`renamex_np`/`renameat2`, sonst `link` und `unlink`, nie erst pruefen und dann `rename`).
Vor jeder Datei: sha256 wie im Inventar, Ziel frei; die Journalzeile steht mit
fsync vor dem Verschieben. Geloescht wird nichts; `zurueck` entfernt nur leere Ordner, die der Umzug selbst
angelegt hat.

Vollsicherung (Plan 03-01, «Sicherheit»): `ausfuehren` verweigert ohne gueltige Marke von `sicherung-pruefen`
zum selben Inventar (sha256 von `inventar.json`, auch im Vorschlag vermerkt) und solange die Sicherung fehlt.
Nach jedem `ausfuehren` laeuft `pruefen`; fehlt ein Inhalt, Exit 1. Exit 4: etwas wurde uebersprungen.

Pakete (`.rtfd`, `.pages`, `.numbers`, `.key` …) sind eine Einheit, werden nie zerlegt und sind wie leere
Dateien nie doppelt. Unlesbare Ordner oder Dateien werden gezaehlt und sperren `ausfuehren`. Ein Fehler je
Datei (`fehler_<errno>`) haelt `ausfuehren` nicht an; `pruefen` laeuft danach immer. `zurueck` verweigert,
solange ein neueres Journal derselben Wurzel offen ist; eine abgeschnittene letzte Journalzeile wird
uebergangen und gezaehlt. Journalzeilen gehen mit F_FULLFSYNC auf den Datentraeger. Eine Sicherung in einem
Cloud-Ordner (`~/Library/CloudStorage`) wird abgewiesen.

Nie ueber nichts (Exit 1): findet `inventar` keine Datei (leere oder nicht lesbare Wurzel), bleibt ein
bestehendes `inventar.json` unveraendert. `sicherung-pruefen` schreibt keine Marke, wenn das Inventar keinen
Inhalt hat oder unlesbare Ordner zaehlt.

Platzhalter (Cloud-Laufwerk nur online): Dateien mit Groesse > 0 und ohne belegte Bloecke werden nie gelesen, weil Lesen
den Download ausloest. Das Inventar zaehlt sie ohne sha256; `ausfuehren` und `sicherung-pruefen` verweigern,
solange es solche Eintraege im Bearbeitungsumfang gibt. `zurueck` verschiebt einen Platzhalter ohne Lesen, wenn
die Groesse stimmt.

Plan 03-02a:
- Freigabe (R1): jede Wurzel eines Aufrufs muss nach realpath gleich oder unterhalb eines Eintrags von
  `lokal/ablage/freigabe.yaml` liegen, auch die aus Vorschlag oder Journal (`ausfuehren`, `zurueck`); sonst Exit 2.
- Bindung (Review D, Befund 4): `lokal/umzug` ist ueber `wurzel.json` an genau eine Wurzel gebunden (beim ersten
  Befehl, bei vorhandenem Inventar an dessen Wurzel); ein Befehl mit anderer Wurzel bricht ab.
- Umfang (Befund 12): `ausfuehren --nur` betrifft nur die obersten Ordner seiner Zeilen (alter und neuer Ort);
  Platzhalter ausserhalb sperren nicht. `sicherung-pruefen ... --umfang ORDNER` (mehrfach) prueft nur diese
  Inhalte und vermerkt den Umfang in der Marke; eine Marke deckt nur ihren Umfang, ohne `--umfang` die ganze Wurzel.
- Der Umzugsbereich entsteht ueber die zentrale Pruefung (`ablage_freigabe.lege_arbeitsordner_an`).

Plan 03-02b (Ereignisse): `inventar.json` traegt `erstellt_ns` und je Datei `ino` (aus lstat, ohne Lesen). `main`
gleicht vor `inventar`, `ausfuehren` und `zurueck` offene Absichten der Journale ab und traegt danach Journale,
Inventar und Register nach (`ablage_ereignisse.nachtragen`, Arbeitsbereich `<Umzugsbereich>/../ablage/<Wurzel-ID>`).
Ein Fehler dabei haelt keine Bewegung an: Ausgabe «Register: nicht nachgetragen», Exit 4, das naechste Nachtragen
holt alles nach. `_bewege(..., zusatz=...)` schreibt Zusatzfelder (z. B. `behalten`) in die `verschiebe`-Zeile.
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import datetime
import errno
import fcntl
import hashlib
import html
import json
import os
import stat
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

import ablage_freigabe as af
import lokal_aufbereiten as auf

Abbruch = auf.Abbruch

PROJEKT = Path(__file__).resolve().parent
ARBEIT = af.aus_umgebung("DOK_NAMER_UMZUG", PROJEKT / "lokal" / "umzug")   # Tests: tmp (Plan 03-05a)
SCHEMA_INVENTAR = "ablage-umzug-inventar-v1"
SCHEMA_VORSCHLAG = "ablage-umzug-vorschlag-v1"
SCHEMA_JOURNAL = "ablage-umzug-journal-v1"
SCHEMA_MARKE = "ablage-umzug-sicherung-v1"
ARCHIV = "99_Archiv"
JE_DOKUMENT = "je_dokument"
OFFEN = "offen"
GRUENDE = ("ordner", "doppelt", "original", JE_DOKUMENT, OFFEN, "archiv")
# Rang des Ortes fuer Doppelte: kleiner gewinnt. Erkannt an einem Ordnernamen irgendwo im Pfad.
RANG_EIGEN = 0
RANG_ORDNER = {"umbenannt": 1, "dok-namer-inbox": 2, "inbox": 3}
RANG_UMBENANNT = RANG_ORDNER["umbenannt"]
# Ordner mit dieser Endung sind fuer macOS eine Datei (Paket): nie zerlegen, nie in die Doppeltenwahl.
PAKET_ENDUNGEN = (".rtfd", ".pages", ".numbers", ".key", ".band", ".graffle", ".scriv")
SF_DATALESS = 0x40000000         # macOS: Inhalt liegt nur in der Cloud
# Eine Sicherung hier waere keine: sie liegt wieder bei einem Cloud-Anbieter (gleich welcher).
CLOUD_ORDNER = af.CLOUD_ORDNER          # Verweis; Tests ersetzen ihn fuer die Pruefung der Sicherung


class Verweigert(Abbruch):
    """Es gaebe nichts zu belegen: nichts wird geschrieben, Exit 1."""


class Abgewiesen(Exception):
    """Ein Pfad verlaesst die Wurzel oder geht ueber einen Symlink; die Datei wird nicht angefasst."""


# --- Pfade -----------------------------------------------------------------------------------------------------

def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _teile(rel: Any) -> list[str]:
    """Relativer Pfad mit `/` in Teile; leer, absolut, `.` oder `..` wird abgewiesen."""
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\x00" in rel or "\\" in rel:
        raise Abgewiesen
    teile = rel.split("/")
    if any(t in ("", ".", "..") for t in teile):
        raise Abgewiesen
    return teile


def _eltern_sicher(wurzel: Path, teile: list[str]) -> None:
    """Jeder vorhandene Elternteil ist ein echter Ordner (kein Symlink) und liegt in der Wurzel."""
    aktuell = wurzel
    for teil in teile[:-1]:
        aktuell = aktuell / teil
        try:
            st = os.lstat(aktuell)
        except FileNotFoundError:
            return                                  # der Rest fehlt ebenfalls; wird bei Bedarf angelegt
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            raise Abgewiesen
        echt = os.path.realpath(aktuell)
        if echt != str(wurzel) and not echt.startswith(str(wurzel) + os.sep):
            raise Abgewiesen


def _innen(wurzel: Path, rel: Any) -> Path:
    teile = _teile(rel)
    _eltern_sicher(wurzel, teile)
    return wurzel.joinpath(*teile)


def _wurzel(pfad: Path | str) -> Path:
    pfad = Path(pfad)
    if not pfad.is_dir():
        raise Abbruch("WURZEL ist kein Ordner.")
    return Path(os.path.realpath(pfad))


def _arbeit(arbeit: Path) -> Path:
    """Legt den Umzugsbereich ueber die zentrale Pruefung an (nie in der Cloud, nie in einer Freigabe)."""
    arbeit = Path(arbeit)
    af.lege_arbeitsordner_an(arbeit)
    return arbeit


def _datei_in_arbeit(pfad: Path | str, arbeit: Path) -> Path:
    pfad = Path(pfad)
    if not pfad.exists() and (Path(arbeit) / pfad.name).exists():
        pfad = Path(arbeit) / pfad.name
    if not pfad.is_file():
        raise Abbruch("die angegebene Datei fehlt.")
    return pfad


def _zeitname(arbeit: Path, praefix: str, endung: str) -> Iterator[Path]:
    zeit = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    yield arbeit / f"{praefix}-{zeit}{endung}"
    for n in range(2, 1000):
        yield arbeit / f"{praefix}-{zeit}-{n}{endung}"


def _schreibe_json(ziel: Path, daten: dict[str, Any]) -> None:
    # ensure_ascii: auch Dateinamen mit ungueltigen Bytes (Surrogate) lassen sich speichern.
    auf._schreibe(ziel, json.dumps(daten, ensure_ascii=True, indent=1).encode("ascii"))


def _lade_json(datei: Path, schema: str) -> dict[str, Any]:
    try:
        daten = json.loads(Path(datei).read_text(encoding="ascii"))
        if not isinstance(daten, dict) or daten.get("schema") != schema:
            raise ValueError
    except (OSError, ValueError, UnicodeDecodeError):
        raise Abbruch("eine Arbeitsdatei ist unlesbar oder fremd.") from None
    return daten


def ist_platzhalter(st: os.stat_result) -> bool:
    """Nur online gehaltene Datei (File Provider): Groesse ohne belegte Bloecke. Lesen wuerde sie herunterladen."""
    if getattr(st, "st_flags", 0) & SF_DATALESS:
        return True
    return st.st_size > 0 and getattr(st, "st_blocks", 1) == 0


def _sha_von_datei(datei: Path) -> str:
    return hashlib.sha256(Path(datei).read_bytes()).hexdigest()


# --- Dateien unter der Wurzel ----------------------------------------------------------------------------------

def ist_paket(name: str) -> bool:
    return name.lower().endswith(PAKET_ENDUNGEN)


@dataclass
class Einheit:
    """Eine Datei oder ein Paket (Ordner, den macOS als eine Datei zeigt)."""
    rel: str
    pfad: Path
    paket: bool
    groesse: int
    mtime: float
    platzhalter: bool
    ino: int | None = None          # Dateinummer aus lstat (ohne Lesen), fuer die Zuordnung von Exemplaren


def _paket_teile(pfad: Path) -> Iterator[tuple[str, Path, os.stat_result]]:
    """Alles im Paket, sortiert; Symlinks werden nicht verfolgt. Unlesbares wirft OSError."""
    def fehler(exc: OSError) -> None:
        raise exc
    for ordner, unter, namen in os.walk(pfad, followlinks=False, onerror=fehler):
        unter.sort()
        for name in sorted(namen + [u for u in unter if os.path.islink(os.path.join(ordner, u))]):
            p = Path(ordner) / name
            yield os.path.relpath(p, pfad).replace(os.sep, "/"), p, os.lstat(p)


def _einheit(rel: str, pfad: Path, st: os.stat_result) -> Einheit:
    if not stat.S_ISDIR(st.st_mode):
        return Einheit(rel, pfad, False, st.st_size, st.st_mtime, ist_platzhalter(st), st.st_ino)
    groesse, platzhalter = 0, False
    for _r, _p, t in _paket_teile(pfad):
        if stat.S_ISREG(t.st_mode):
            groesse += t.st_size
            platzhalter = platzhalter or ist_platzhalter(t)
    return Einheit(rel, pfad, True, groesse, st.st_mtime, platzhalter, st.st_ino)


def inhalt_sha(pfad: Path, paket: bool) -> str:
    """sha256 einer Datei; bei einem Paket ueber Namen und Inhalte aller Teile (Symlinks: nur das Ziel als Text)."""
    if not paket:
        return auf.sha256_von(pfad)
    h = hashlib.sha256(b"paket\0")
    for rel, p, st in _paket_teile(pfad):
        if stat.S_ISLNK(st.st_mode):
            teil = "link:" + os.readlink(p)
        elif stat.S_ISREG(st.st_mode):
            teil = "datei:" + auf.sha256_von(p)
        else:
            continue
        h.update(os.fsencode(rel) + b"\0" + teil.encode() + b"\0")
    return h.hexdigest()


def _dateien(wurzel: Path, arbeit: Path, zahlen: Counter) -> Iterator[Einheit]:
    """Alle Dateien und Pakete, ohne Punkt-Dateien und -Ordner, ohne Symlinks (gezaehlt), ohne den Arbeitsordner.

    Unlesbare Ordner und Dateien werden als `unlesbar` gezaehlt.
    """
    arbeit_echt = os.path.realpath(arbeit)

    def fehler(_exc: OSError) -> None:
        zahlen["unlesbar"] += 1

    for ordner, unter, namen in os.walk(wurzel, followlinks=False, onerror=fehler):
        bleiben, pakete = [], []
        for u in sorted(unter):
            p = os.path.join(ordner, u)
            if u.startswith("."):
                continue
            if os.path.islink(p):
                zahlen["verknuepfungen"] += 1
                continue
            if os.path.realpath(p) == arbeit_echt:
                continue
            (pakete if ist_paket(u) else bleiben).append(u)
        unter[:] = bleiben
        for name in sorted(namen + pakete):
            if name.startswith(".") and not name.startswith(ZWISCHEN):   # Zwischennamen sind echte Dokumente
                continue
            p = Path(ordner) / name
            try:
                st = os.lstat(p)
                if stat.S_ISLNK(st.st_mode):
                    zahlen["verknuepfungen"] += 1
                    continue
                if not (stat.S_ISREG(st.st_mode) or name in pakete):
                    continue
                einheit = _einheit(os.path.relpath(p, wurzel).replace(os.sep, "/"), p, st)
            except OSError:
                zahlen["unlesbar"] += 1
                continue
            yield einheit


def lade_inventar(arbeit: Path, wurzel: Path) -> dict[str, Any]:
    datei = Path(arbeit) / "inventar.json"
    if not datei.is_file():
        raise Abbruch("inventar.json fehlt; zuerst `inventar`.")
    inv = _lade_json(datei, SCHEMA_INVENTAR)
    if inv.get("wurzel") != str(wurzel):
        raise Abbruch("das Inventar gehoert zu einer anderen Wurzel.")
    return inv


def inventar(wurzel: Path | str, arbeit: Path = ARBEIT, umfang: Any = None) -> Counter:
    """Bestandsaufnahme nach `inventar.json`.

    `umfang` (03-05j, R7; Liste oberster Ordner oder `af.Umfang`, leer/None = ganze Wurzel): verzeichnet und hasht
    nur Dateien im Umfang. Ausserhalb steht je Datei nur, was `lstat` ohne Lesen liefert (Pfad, Groesse, mtime,
    Dateinummer; `ausserhalb: true`, `sha256: null`), gezaehlt als `ausserhalb` und `ausserhalb_platzhalter`. Der
    Kopf traegt `umfang`; der Import fuehrt Exemplare ausserhalb nie als fehlend und legt dort keine neuen an, paart
    aber ueber die Dateinummer (der Nutzer hat eine Datei aus dem Umfang hinausgeschoben). Der Umzug ruft ohne Umfang.
    """
    wurzel = _wurzel(wurzel)
    arbeit = _arbeit(arbeit)
    bereich_ = umfang if isinstance(umfang, af.Umfang) else af.Umfang.aus(umfang or [])
    zahlen: Counter = Counter()
    eintraege = []
    for e in _dateien(wurzel, arbeit, zahlen):
        if not bereich_.enthaelt(e.rel):
            zahlen["ausserhalb"] += 1
            zahlen["ausserhalb_platzhalter"] += e.platzhalter
            eintraege.append({"pfad": e.rel, "groesse": e.groesse, "mtime": e.mtime, "sha256": None, "ino": e.ino,
                              "ausserhalb": True, **({"platzhalter": True} if e.platzhalter else {}),
                              **({"paket": True} if e.paket else {})})
            continue
        eintrag = {"pfad": e.rel, "groesse": e.groesse, "mtime": e.mtime, "sha256": None, "ino": e.ino}
        if e.paket:
            eintrag["paket"] = True
        if e.platzhalter:
            zahlen["platzhalter"] += 1
            eintrag["platzhalter"] = True
        else:
            try:
                eintrag["sha256"] = inhalt_sha(e.pfad, e.paket)
            except OSError:
                zahlen["unlesbar"] += 1
                eintrag["unlesbar"] = True
        eintraege.append(eintrag)
    if not eintraege:                                # auch: die Wurzel selbst ist nicht lesbar (Sandbox, Rechte)
        raise Verweigert(f"dateien 0 · unlesbar {zahlen['unlesbar']}: die Wurzel ist leer oder nicht lesbar; "
                         "inventar.json bleibt, wie es ist.")
    kopf: dict[str, Any] = {
        "schema": SCHEMA_INVENTAR, "wurzel": str(wurzel),
        "erstellt": datetime.datetime.now().isoformat(timespec="seconds"), "erstellt_ns": time.time_ns(),
        "verknuepfungen": zahlen["verknuepfungen"], "platzhalter": zahlen["platzhalter"],
        "unlesbar": zahlen["unlesbar"]}
    if not bereich_.ganz:
        kopf.update(umfang=bereich_.als_liste(), ausserhalb=zahlen["ausserhalb"],
                    ausserhalb_platzhalter=zahlen["ausserhalb_platzhalter"])
    _schreibe_json(arbeit / "inventar.json", {**kopf, "dateien": eintraege})
    gelesen = [e for e in eintraege if e["sha256"]]
    inhalte = len({e["sha256"] for e in gelesen})
    ergebnis = Counter({"dateien": len(eintraege) - zahlen["ausserhalb"], "inhalte": inhalte,
                        "doppelte": len(gelesen) - inhalte,
                        "verknuepfungen": zahlen["verknuepfungen"], "platzhalter": zahlen["platzhalter"]})
    if zahlen["unlesbar"]:
        ergebnis["unlesbar"] = zahlen["unlesbar"]
    if not bereich_.ganz:
        ergebnis.update(ausserhalb=zahlen["ausserhalb"], ausserhalb_platzhalter=zahlen["ausserhalb_platzhalter"])
    return ergebnis


def _ohne_inhalt(inv: dict[str, Any], umfang: af.Umfang | None = None) -> bool:
    """Platzhalter oder Unlesbares im Umfang (ohne: ganze Wurzel): das Inventar ist dort nicht vollstaendig.

    Unlesbare Ordner haben keinen Pfad; sie sperren immer, weil ihr Ort nicht bekannt ist.
    """
    umfang = umfang or af.Umfang()
    mit_pfad = sum(1 for d in inv["dateien"] if d.get("unlesbar"))
    if int(inv.get("unlesbar") or 0) > mit_pfad:
        return True
    return any(not d.get("sha256") for d in inv["dateien"] if umfang.enthaelt(nfc(d["pfad"])))


# --- Zuordnung -------------------------------------------------------------------------------------------------

@dataclass
class Zuordnung:
    struktur: list[str]
    archiv: str
    ordner: dict[str, str]            # NFC-Schluessel ("" = Wurzel) -> Ziel | je_dokument | offen

    def fuer(self, rel_ordner: str) -> tuple[str, str | None]:
        teile = rel_ordner.split("/") if rel_ordner else []
        for i in range(len(teile), -1, -1):
            schluessel = "/".join(teile[:i])
            if schluessel in self.ordner:
                return self.ordner[schluessel], schluessel
        return OFFEN, None

    def im_archiv(self, rel: str) -> bool:
        return rel == self.archiv or rel.startswith(self.archiv + "/")


def _norm_pfad(roh: Any, wurzel_erlaubt: bool = False) -> str:
    if not isinstance(roh, str):
        raise Abbruch("zuordnung.yaml: ein Eintrag ist kein Text.")
    text = nfc(roh.strip())
    if wurzel_erlaubt and text in ("", ".", "/"):
        return ""
    try:
        return "/".join(_teile(text[:-1] if text.endswith("/") and len(text) > 1 else text))
    except Abgewiesen:
        raise Abbruch("zuordnung.yaml: ein Pfad ist leer, absolut oder enthaelt `..`.") from None


def lade_zuordnung(arbeit: Path) -> Zuordnung:
    datei = Path(arbeit) / "zuordnung.yaml"
    if not datei.is_file():
        raise Abbruch("zuordnung.yaml fehlt.")
    try:
        roh = yaml.safe_load(datei.read_text(encoding="utf-8")) or {}
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        raise Abbruch("zuordnung.yaml ist unlesbar.") from None
    if not isinstance(roh, dict) or not isinstance(roh.get("ordner") or {}, dict) \
            or not isinstance(roh.get("struktur") or [], list):
        raise Abbruch("zuordnung.yaml hat nicht die erwartete Form.")
    struktur = [_norm_pfad(s) for s in roh.get("struktur") or []]
    archiv = _norm_pfad(roh.get("archiv", ARCHIV))
    ordner: dict[str, str] = {}
    for alt, ziel in (roh.get("ordner") or {}).items():
        schluessel = _norm_pfad(alt, wurzel_erlaubt=True)
        if schluessel in ordner:
            raise Abbruch("zuordnung.yaml nennt einen Ordner doppelt.")
        if ziel not in (JE_DOKUMENT, OFFEN):
            ziel = _norm_pfad(ziel)
            if struktur and not any(ziel == s or ziel.startswith(s + "/") for s in struktur):
                raise Abbruch("zuordnung.yaml: ein Ziel liegt ausserhalb der Struktur.")
            if ziel == archiv or ziel.startswith(archiv + "/"):
                raise Abbruch("zuordnung.yaml: ein Ziel liegt im Archiv.")
        ordner[schluessel] = ziel
    return Zuordnung(struktur, archiv, ordner)


def lade_verknuepfung(arbeit: Path) -> dict[str, set[str]]:
    datei = Path(arbeit) / "verknuepfung.json"
    if not datei.is_file():
        return {}
    try:
        paare = json.loads(datei.read_text(encoding="utf-8"))["paare"]
        ergebnis: dict[str, set[str]] = defaultdict(set)
        for p in paare:
            ergebnis[str(p["original"])].add(str(p["benannt"]))
    except (OSError, ValueError, KeyError, TypeError):
        raise Abbruch("verknuepfung.json ist unlesbar.") from None
    return ergebnis


# --- Vorschlag -------------------------------------------------------------------------------------------------

def _rang(rel: str) -> int:
    for teil in rel.split("/")[:-1]:
        rang = RANG_ORDNER.get(teil.casefold())
        if rang is not None:
            return rang
    return RANG_EIGEN


def _vorrang(eintrag: dict[str, Any]) -> tuple:
    rel = nfc(eintrag["pfad"])
    name = rel.rsplit("/", 1)[-1]
    stamm = name.rsplit(".", 1)[0] if "." in name else name
    return _rang(rel), auf.ist_scandatum_name(stamm), len(rel), rel


def _freier_ort(wurzel: Path, ziel: str, belegt: set[str]) -> str:
    ordner, _, name = ziel.rpartition("/")
    stamm, punkt, endung = name.rpartition(".")
    if not punkt or not stamm:
        stamm, endung = name, ""
    n = 1
    while True:
        kandidat = ziel if n == 1 else f"{ordner}/{stamm}-{n}{'.' + endung if endung else ''}"
        schluessel = nfc(kandidat).casefold()     # APFS: gross/klein und NFC/NFD sind derselbe Ort
        pfad = wurzel / kandidat
        if schluessel not in belegt and not os.path.lexists(pfad) and not belegt_ohne_fall(pfad.parent, pfad.name):
            belegt.add(schluessel)
            return kandidat
        n += 1


def _oberster(rel: str) -> str:
    return rel.split("/", 1)[0]


def erstelle_vorschlag(wurzel: Path, arbeit: Path) -> dict[str, Any]:
    inv = lade_inventar(arbeit, wurzel)
    zu = lade_zuordnung(arbeit)
    verknuepft = lade_verknuepfung(arbeit)
    dateien = inv["dateien"]

    def gruppe_von(d: dict[str, Any]) -> str:
        # Pakete, leere Dateien und solche ohne sha256 sind nie doppelt.
        if not d["sha256"] or d.get("paket") or not d["groesse"]:
            return f"einzeln:{d['pfad']}"
        return d["sha256"]

    def vorrang(d: dict[str, Any]) -> tuple:
        rel = nfc(d["pfad"])
        rang = _rang(rel)
        # Gleicher Rang «eigener Ordner»: ein Ordner mit echtem Ziel geht einem offenen vor.
        ohne_ziel = rang == RANG_EIGEN and zu.fuer(rel.rpartition("/")[0])[0] == OFFEN
        return (rang, ohne_ziel, *_vorrang(d)[1:])

    gruppen: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for d in dateien:
        if not zu.im_archiv(nfc(d["pfad"])):
            gruppen[gruppe_von(d)].append(d)
    behalten = {sha: min(liste, key=vorrang)["pfad"] for sha, liste in gruppen.items()}

    def bleibt_ausserhalb_umbenannt(sha: str) -> bool:
        return sha in behalten and _rang(nfc(behalten[sha])) != RANG_UMBENANNT

    belegt: set[str] = set()
    eintraege = []
    for d in sorted(dateien, key=lambda d: nfc(d["pfad"])):
        alt, sha = d["pfad"], d["sha256"]
        gruppe = gruppe_von(d)
        rel = nfc(alt)
        ziel: str | None = None
        verweis = None
        if zu.im_archiv(rel):
            grund = "archiv"
        elif behalten[gruppe] != alt:
            verweis = behalten[gruppe]
            if _rang(rel) == RANG_UMBENANNT and bleibt_ausserhalb_umbenannt(sha):
                grund, ziel = "original", f"{zu.archiv}/originale/{rel}"
            else:
                grund, ziel = "doppelt", f"{zu.archiv}/doppelt/{rel}"
        elif _rang(rel) == RANG_UMBENANNT:
            if sha and any(bleibt_ausserhalb_umbenannt(b) for b in verknuepft.get(sha, ())):
                grund, ziel = "original", f"{zu.archiv}/originale/{rel}"
            else:
                grund = OFFEN
        else:
            wert, schluessel = zu.fuer(rel.rpartition("/")[0])
            if wert in (JE_DOKUMENT, OFFEN):
                grund = wert
            else:
                grund = "ordner"
                rest = rel[len(schluessel) + 1:] if schluessel else rel
                if f"{wert}/{rest}" != rel:
                    ziel = f"{wert}/{rest}"
        neu = _freier_ort(wurzel, ziel, belegt) if ziel else None
        eintraege.append({"alt": alt, "neu": neu, "grund": grund, "sha256": sha, "groesse": d["groesse"],
                          "behalten": verweis, "paket": bool(d.get("paket"))})

    oberste = {_oberster(e["neu"]) for e in eintraege if e["neu"]}
    zielordner = [s for s in dict.fromkeys(_oberster(s) for s in zu.struktur) if s in oberste]
    zielordner += sorted(o for o in oberste if o not in zielordner and o != zu.archiv)
    if zu.archiv in oberste:
        zielordner.append(zu.archiv)
    return {"schema": SCHEMA_VORSCHLAG, "wurzel": str(wurzel),
            "inventar_sha256": _sha_von_datei(Path(arbeit) / "inventar.json"),
            "erstellt": datetime.datetime.now().isoformat(timespec="seconds"),
            "zielordner": zielordner, "eintraege": eintraege}


def vorschlag(wurzel: Path | str, arbeit: Path = ARBEIT) -> tuple[Path, Counter, Counter]:
    wurzel = _wurzel(wurzel)
    arbeit = _arbeit(arbeit)
    v = erstelle_vorschlag(wurzel, arbeit)
    for ziel in _zeitname(arbeit, "vorschlag", ".json"):
        if not ziel.exists():
            break
    _schreibe_json(ziel, v)
    auf._schreibe(arbeit / "vorschlag.html", seite(v).encode("utf-8", errors="replace"))
    je_grund = Counter(e["grund"] for e in v["eintraege"])
    nummer = {o: i for i, o in enumerate(v["zielordner"], 1)}
    je_ziel = Counter(nummer[_oberster(e["neu"])] for e in v["eintraege"] if e["neu"])
    return ziel, je_grund, je_ziel


_STIL = """
body{font:14px/1.4 -apple-system,system-ui,sans-serif;margin:2em;color:#222}
table{border-collapse:collapse;width:100%;margin-bottom:1.5em}
td,th{border-bottom:1px solid #ddd;padding:3px 6px;text-align:left;vertical-align:top;word-break:break-all}
th{background:#f4f4f4}h2{margin-top:1.6em;font-size:16px}.zahl{color:#666;font-weight:normal}
.filter label{margin-right:1.2em;white-space:nowrap}.g-doppelt{color:#8a5a00}.g-original{color:#5a3d8a}
.g-offen,.g-je_dokument{color:#777}
#uebersicht td.anzahl{text-align:right;width:4em}#uebersicht span{margin-right:1em;white-space:nowrap}
summary{cursor:pointer;font-size:16px;font-weight:bold;margin-top:1.6em}
"""

_SKRIPT = """
function filtern(){
  var an={};document.querySelectorAll('.filter input').forEach(function(c){an[c.value]=c.checked});
  document.querySelectorAll('section').forEach(function(s){
    var n=0;s.querySelectorAll('tbody tr').forEach(function(r){
      var z=an[r.dataset.grund];r.hidden=!z;if(z)n++});
    s.hidden=n===0;s.querySelector('.sichtbar').textContent=n});
  document.querySelectorAll('#uebersicht tbody tr').forEach(function(r){
    var n=0;r.querySelectorAll('span[data-grund]').forEach(function(t){
      var z=an[t.dataset.grund];t.hidden=!z;if(z)n+=Number(t.dataset.zahl)});
    r.hidden=n===0;r.querySelector('.anzahl').textContent=n});
}
document.getElementById('ohne-skript').hidden=true;
document.querySelectorAll('.filter input').forEach(function(c){c.addEventListener('change',filtern)});
filtern();
"""


def _uebersicht_html(eintraege: list[dict[str, Any]]) -> str:
    """Je alter Ordner und Ziel eine Zeile mit Anzahl und Gruenden; fertiges HTML, braucht kein Skript."""
    je_zeile: dict[tuple[str, str | None], Counter] = defaultdict(Counter)
    for x in eintraege:
        neu = nfc(x["neu"]).rpartition("/")[0] if x["neu"] else None
        je_zeile[nfc(x["alt"]).rpartition("/")[0], neu][x["grund"]] += 1

    def ordnung(schluessel: tuple[str, str | None]) -> tuple:
        alt, neu = schluessel                     # nach Pfadteilen: Unterordner stehen direkt beim Elternordner
        teile = alt.split("/") if alt else []
        return ([t.casefold() for t in teile], teile, neu is None, neu or "")

    def ordner(pfad: str | None) -> str:
        if pfad is None:
            return "bleibt liegen"
        return html.escape(pfad) if pfad else "(oberste Ebene)"

    zeilen = []
    for alt, neu in sorted(je_zeile, key=ordnung):
        je = je_zeile[alt, neu]
        gruende = " ".join(f'<span data-grund="{g}" data-zahl="{je[g]}" class="g-{g}">{g} {je[g]}</span>'
                           for g in GRUENDE if je[g])
        zeilen.append(f'<tr><td>{ordner(alt)}</td><td>{ordner(neu)}</td>'
                      f'<td class="anzahl">{sum(je.values())}</td><td>{gruende}</td></tr>')
    return ('<h2>Übersicht je Ordner</h2><table id="uebersicht"><thead><tr><th>Alter Ordner</th>'
            f'<th>→ Neuer Ordner</th><th>Dateien</th><th>Nach Grund</th></tr></thead>'
            f'<tbody>{"".join(zeilen)}</tbody></table>')


def seite(v: dict[str, Any]) -> str:
    """Schlichte lokale Seite ohne Netz: Filter nach Grund, Uebersicht je Ordner, Zielordner und eingeklappt die
    Einzelliste je Zielordner.
    """
    e = html.escape
    je_grund = Counter(x["grund"] for x in v["eintraege"])
    nummer = {o: i for i, o in enumerate(v["zielordner"], 1)}
    gruppen: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for x in v["eintraege"]:
        gruppen[x["neu"].rpartition("/")[0] if x["neu"] else f"bleibt liegen: {x['grund']}"].append(x)

    def ordnung(titel: str) -> tuple:
        return (titel.startswith("bleibt liegen"), nummer.get(_oberster(titel), 0), titel)

    filter_html = "".join(
        f'<label><input type="checkbox" value="{e(g)}" checked> {e(g)} ({je_grund[g]})</label>'
        for g in GRUENDE if je_grund[g])
    ziel_html = "".join(f"<tr><td>{i}</td><td>{e(o)}</td></tr>" for o, i in nummer.items())
    abschnitte = []
    for titel in sorted(gruppen, key=ordnung):
        zeilen = "".join(
            f'<tr data-grund="{e(x["grund"])}" class="g-{e(x["grund"])}"><td>{e(x["alt"])}</td>'
            f'<td>{e(x["neu"] or "–")}</td><td>{e(x["grund"])}</td><td>{e(x["behalten"] or "")}</td></tr>'
            for x in gruppen[titel])
        abschnitte.append(
            f'<section><h2>{e(titel)} <span class="zahl">(<span class="sichtbar">{len(gruppen[titel])}</span> von '
            f'{len(gruppen[titel])})</span></h2><table><thead><tr><th>Alt</th><th>Neu</th><th>Grund</th>'
            f'<th>Behaltenes Exemplar</th></tr></thead><tbody>{zeilen}</tbody></table></section>')
    return (
        "<!doctype html><html lang=\"de\"><head><meta charset=\"utf-8\">"
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; "
        "style-src 'unsafe-inline'; script-src 'unsafe-inline'\">"
        f"<title>Umzug: Vorschlag</title><style>{_STIL}</style></head><body>"
        f"<h1>Umzug: Vorschlag</h1><p>{len(v['eintraege'])} Dateien, erstellt {e(v['erstellt'])}. "
        "Verschoben wird erst mit <code>ausfuehren</code>.</p>"
        f'<p class="filter">{filter_html}</p>'
        '<p id="ohne-skript" class="zahl">Ohne Skript wirken die Häkchen nicht; dann zeigt die Seite alles.</p>'
        f"{_uebersicht_html(v['eintraege'])}"
        f"<h2>Zielordner (Nummer wie am Bildschirm)</h2><table>{ziel_html}</table>"
        f"<details><summary>Einzelliste ({len(v['eintraege'])} Dateien)</summary>{''.join(abschnitte)}</details>"
        f"<script>{_SKRIPT}</script></body></html>")


# --- Verschieben -----------------------------------------------------------------------------------------------

_RENAME_EXCL = 0x00000004        # macOS renamex_np
_RENAME_NOREPLACE = 1            # Linux renameat2
_AT_FDCWD = -100


def _libc() -> Any:
    return ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)


def _exklusiv_umbenennen(q: bytes, z: bytes) -> int:
    """`renamex_np(RENAME_EXCL)` bzw. `renameat2(RENAME_NOREPLACE)`: 0 oder errno; ENOTSUP, wenn es keinen gibt."""
    try:
        libc = _libc()
    except OSError:
        return errno.ENOTSUP
    if sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        ergebnis = libc.renamex_np(q, z, ctypes.c_uint(_RENAME_EXCL))
    elif sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        ergebnis = libc.renameat2(_AT_FDCWD, q, _AT_FDCWD, z, ctypes.c_uint(_RENAME_NOREPLACE))
    else:
        return errno.ENOTSUP
    return 0 if ergebnis == 0 else ctypes.get_errno()


def verschiebe_ohne_ueberschreiben(quelle: Path, ziel: Path) -> None:
    """`rename`, das nie ein vorhandenes Ziel ersetzt; FileExistsError, wenn es belegt ist.

    Kennt das Dateisystem den exklusiven Aufruf nicht: `link` (EEXIST kommt atomar), dann `unlink` der Quelle.
    Geht auch das nicht, scheitert die Datei. Nie erst pruefen und dann `rename`.

    Festlegung (Plan 03-02c1, Befund 20): nach dem Umbenennen werden Ziel- und Quellordner mit F_FULLFSYNC (sonst
    fsync) gesichert, bevor der Aufrufer `erledigt` schreibt. So ueberlebt der neue Ordnereintrag einen Stromausfall.
    """
    nummer = _exklusiv_umbenennen(os.fsencode(quelle), os.fsencode(ziel))
    if nummer != 0:
        if nummer not in (errno.EINVAL, errno.ENOTSUP, errno.ENOSYS, errno.EOPNOTSUPP):
            raise OSError(nummer, os.strerror(nummer))
        os.link(quelle, ziel, follow_symlinks=False)
        os.unlink(quelle)
    _sync_ordner(Path(ziel).parent)
    if Path(quelle).parent != Path(ziel).parent:
        _sync_ordner(Path(quelle).parent)


SYNC_FEHLER: Counter = Counter()      # Ordner-fsync gescheitert: gezaehlt, der Schritt bleibt ausgefuehrt


def _sync_ordner(pfad: Path) -> None:
    """Einen Ordner bis auf den Datentraeger sichern (O_RDONLY, O_DIRECTORY, dann `_sync`)."""
    try:
        fd = os.open(pfad, os.O_RDONLY | os.O_DIRECTORY)
    except OSError:
        SYNC_FEHLER["ordner"] += 1
        return
    try:
        _sync(fd)
    except OSError:
        SYNC_FEHLER["ordner"] += 1
    finally:
        os.close(fd)


ZWISCHEN = ".ablage-um-"            # Zwischenname, wenn sich nur die Schreibweise aendert (Plan 03-02c1)


def belegt_ohne_fall(ordner: Path, name: str, ausser_ino: int | None = None) -> bool:
    """Liegt im Ordner ein Eintrag, der nach NFC und ohne Gross-/Kleinschreibung gleich `name` ist?

    `ausser_ino`: dieser Eintrag (dieselbe Datei in anderer Schreibweise) zaehlt nicht. Reine Funktion ueber
    `os.listdir`; gilt auf jedem Dateisystem gleich, auch wenn es selbst Gross-/Kleinschreibung unterscheidet.
    """
    schluessel = nfc(name).casefold()
    try:
        eintraege = os.listdir(ordner)
    except OSError:
        return False
    for eintrag in eintraege:
        if nfc(eintrag).casefold() != schluessel:
            continue
        if ausser_ino is not None:
            try:
                if os.lstat(Path(ordner) / eintrag).st_ino == ausser_ino:
                    continue
            except OSError:
                pass
        return True
    return False


def _sync(fd: int) -> None:
    """Bis auf den Datentraeger: unter macOS F_FULLFSYNC (fsync allein leert den Plattencache nicht)."""
    if hasattr(fcntl, "F_FULLFSYNC"):
        try:
            fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
            return
        except OSError:
            pass
    os.fsync(fd)


class Journal:
    """Eine JSON-Zeile je Schritt, jede mit F_FULLFSYNC, bevor der Schritt geschieht."""

    def __init__(self, arbeit: Path, praefix: str) -> None:
        for pfad in _zeitname(arbeit, praefix, ".jsonl"):
            try:
                self.fd = os.open(pfad, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND, 0o600)
                break
            except FileExistsError:
                continue
        self.pfad = pfad
        ordner = os.open(arbeit, os.O_RDONLY)          # der neue Eintrag im Ordner ueberlebt einen Absturz
        try:
            os.fsync(ordner)
        finally:
            os.close(ordner)

    def schreibe(self, zeile: dict[str, Any]) -> None:
        daten = (json.dumps(zeile, ensure_ascii=True) + "\n").encode("ascii")
        while daten:
            daten = daten[os.write(self.fd, daten):]
        _sync(self.fd)

    def schliesse(self) -> None:
        os.close(self.fd)


def _lege_eltern_an(wurzel: Path, teile: list[str], journal: Journal) -> None:
    for i in range(1, len(teile)):
        ordner = wurzel.joinpath(*teile[:i])
        if not os.path.lexists(ordner):
            journal.schreibe({"art": "ordner", "zeit": _jetzt(), "pfad": "/".join(teile[:i])})
            os.mkdir(ordner)


def _jetzt() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _bewege(wurzel: Path, alt: str, neu: str, sha: str | None, journal: Journal,
            verschieben: Callable[[Path, Path], None], grund: str = "", groesse: int | None = None,
            platzhalter_erlaubt: bool = False, paket: bool = False, zusatz: dict[str, Any] | None = None,
            ino: int | None = None) -> str:
    """Eine Datei (oder ein Paket) von `alt` nach `neu`, nur wenn sie unveraendert ist und das Ziel frei.

    Platzhalter (nur online) werden nie gelesen; mit `platzhalter_erlaubt` gelten Groesse und, wenn bekannt (`ino`,
    03-05j: Vorwaertsbewegung aus `anwenden`), Dateinummer als Nachweis, dass es dieselbe Datei ist.

    `zusatz` (Plan 03-02b): weitere Felder der `verschiebe`-Zeile (z. B. `behalten`, `herkunft`); feste Schluessel
    werden nie ueberschrieben, ohne `zusatz` hat die Zeile genau die bisherigen Schluessel.
    """
    try:
        quelle, ziel = _innen(wurzel, alt), _innen(wurzel, neu)
    except Abgewiesen:
        return "abgewiesen"
    try:
        st = os.lstat(quelle)
    except FileNotFoundError:
        return "fehlt"
    if stat.S_ISLNK(st.st_mode):
        return "abgewiesen"
    if not (stat.S_ISDIR(st.st_mode) if paket else stat.S_ISREG(st.st_mode)):
        return "fehlt"
    if os.path.lexists(ziel):
        return "ziel_belegt"
    einheit = _einheit(alt, quelle, st)
    if einheit.platzhalter:
        # Nie lesen: das loeste den Download aus. Nur der Rueckweg darf ueber die Groesse gehen.
        if not platzhalter_erlaubt:
            return "platzhalter"
        if einheit.groesse != groesse or (ino is not None and einheit.ino != ino):
            return "geaendert"
    elif not sha or inhalt_sha(quelle, paket) != sha:
        return "geaendert"
    _lege_eltern_an(wurzel, _teile(neu), journal)
    journal.schreibe(_zusatz_zeile(zusatz, {"art": "verschiebe", "zeit": _jetzt(), "grund": grund, "alt": alt,
                                            "neu": neu, "sha256": sha, "groesse": einheit.groesse, "paket": paket}))
    try:
        verschieben(quelle, ziel)
    except FileExistsError:
        journal.schreibe({"art": "nicht_verschoben", "zeit": _jetzt(), "neu": neu})
        return "ziel_belegt"
    except OSError as exc:
        journal.schreibe({"art": "nicht_verschoben", "zeit": _jetzt(), "neu": neu, "errno": exc.errno})
        raise
    journal.schreibe({"art": "erledigt", "zeit": _jetzt(), "neu": neu})
    return "verschoben"


def _zusatz_zeile(zusatz: dict[str, Any] | None, zeile: dict[str, Any]) -> dict[str, Any]:
    return {**{k: v for k, v in (zusatz or {}).items() if k not in zeile}, **zeile}


def _veroeffentliche(wurzel: Path, quelle: Path, neu: str, sha: str, journal: Journal,
                     verschieben: Callable[[Path, Path], None], grund: str = "",
                     zusatz: dict[str, Any] | None = None) -> str:
    """Ein fertiges, geprueftes Ergebnis aus dem Arbeitsbereich unter die Wurzel (Plan 03-02c1, Befund 10).

    Die Zeile `veroeffentliche` steht mit fsync vor dem Umbenennen; veroeffentlicht wird nur exklusiv
    (`verschieben`, Vorgabe `verschiebe_ohne_ueberschreiben`): unter der Wurzel entsteht nie eine Teilkopie.
    """
    try:
        ziel = _innen(wurzel, neu)
    except Abgewiesen:
        return "abgewiesen"
    if os.path.lexists(ziel):
        return "ziel_belegt"
    try:
        st = os.lstat(quelle)
        if not stat.S_ISREG(st.st_mode) or inhalt_sha(quelle, False) != sha:
            return "geaendert"
    except OSError:
        return "fehlt"
    _lege_eltern_an(wurzel, _teile(neu), journal)
    journal.schreibe(_zusatz_zeile(zusatz, {"art": "veroeffentliche", "zeit": _jetzt(), "grund": grund,
                                            "quelle": str(quelle), "neu": neu, "sha256": sha,
                                            "groesse": st.st_size}))
    try:
        verschieben(quelle, ziel)
    except FileExistsError:
        journal.schreibe({"art": "nicht_verschoben", "zeit": _jetzt(), "neu": neu})
        return "ziel_belegt"
    except OSError as exc:
        journal.schreibe({"art": "nicht_verschoben", "zeit": _jetzt(), "neu": neu, "errno": exc.errno})
        raise
    journal.schreibe({"art": "erledigt", "zeit": _jetzt(), "neu": neu})
    return "verschoben"


def _lege_zurueck(wurzel: Path, neu: str, bau: Path, sha: str, journal: Journal,
                  verschieben: Callable[[Path, Path], None], zusatz: dict[str, Any] | None = None) -> str:
    """Ruecknahme einer Veroeffentlichung innerhalb einer gescheiterten Gruppe: zurueck in den Bauordner."""
    ziel = _innen(wurzel, neu)
    if os.path.lexists(bau) or not _liegt_unveraendert(ziel, sha, None, False):
        return "geaendert"
    journal.schreibe(_zusatz_zeile(zusatz, {"art": "zuruecklegen", "zeit": _jetzt(), "neu": neu,
                                            "quelle": str(bau), "sha256": sha}))
    try:
        verschieben(ziel, bau)
    except OSError as exc:
        journal.schreibe({"art": "nicht_verschoben", "zeit": _jetzt(), "neu": neu, "errno": exc.errno})
        raise
    journal.schreibe({"art": "erledigt", "zeit": _jetzt(), "neu": neu})
    return "verschoben"


def archivname(arbeit: Path) -> str:
    return lade_zuordnung(arbeit).archiv if (Path(arbeit) / "zuordnung.yaml").is_file() else ARCHIV


def _zielordner_waehlen(v: dict[str, Any], nur: str) -> str:
    if nur.isdigit() and 1 <= int(nur) <= len(v["zielordner"]):
        return v["zielordner"][int(nur) - 1]
    gesucht = nfc(nur.strip("/"))
    for o in v["zielordner"]:
        if nfc(o) == gesucht:
            return o
    raise Abbruch("dieser Zielordner kommt im Vorschlag nicht vor.")


def _lade_wurzel_aus(daten: dict[str, Any]) -> Path:
    wurzel = daten.get("wurzel")
    if not isinstance(wurzel, str) or not os.path.isdir(wurzel) or os.path.realpath(wurzel) != wurzel:
        raise Abbruch("die Wurzel aus der Arbeitsdatei fehlt oder ist eine Verknuepfung.")
    return Path(wurzel)


def ausfuehren(vorschlag_datei: Path | str, arbeit: Path = ARBEIT, nur: str | None = None,
               verschieben: Callable[[Path, Path], None] = verschiebe_ohne_ueberschreiben,
               melde: Callable[[str], None] = print) -> Counter:
    arbeit = _arbeit(arbeit)
    datei = _datei_in_arbeit(vorschlag_datei, arbeit)
    v = _lade_json(datei, SCHEMA_VORSCHLAG)
    wurzel = _lade_wurzel_aus(v)
    inv = lade_inventar(arbeit, wurzel)
    auswahl = [x for x in v["eintraege"] if x.get("neu")]
    umfang = af.Umfang()
    if nur is not None:
        ordner = nfc(_zielordner_waehlen(v, nur))
        auswahl = [x for x in auswahl if nfc(_oberster(x["neu"])) == ordner]
        # Bearbeitungsumfang (Review D, Befund 12): die obersten Ordner, die die gewaehlten Zeilen beruehren.
        umfang = af.Umfang.aus({nfc(_oberster(x[k])) for x in auswahl for k in ("alt", "neu")} or {ordner})
    if _ohne_inhalt(inv, umfang):
        raise Abbruch("das Inventar enthaelt im Umfang Platzhalter oder Unlesbares ohne sha256; zuerst beheben.")
    if v.get("inventar_sha256") != _sha_von_datei(arbeit / "inventar.json"):
        raise Abbruch("der Vorschlag gehoert nicht zum aktuellen Inventar; neu vorschlagen.")
    pruefe_marke(arbeit, wurzel, umfang)
    zahlen: Counter = Counter()
    journal = None
    try:
        with auf._nur_ein_lauf(arbeit):
            journal = Journal(arbeit, "journal")
            melde(f"Journal: {journal.pfad.name}")
            try:
                journal.schreibe({"art": "kopf", "schema": SCHEMA_JOURNAL, "wurzel": str(wurzel),
                                  "vorschlag": datei.name, "erstellt_ns": time.time_ns()})
                for x in auswahl:
                    try:
                        zusatz = {"behalten": x["behalten"]} if x.get("behalten") else None
                        zahlen[_bewege(wurzel, x["alt"], x["neu"], x["sha256"], journal, verschieben,
                                       grund=x.get("grund", ""), paket=bool(x.get("paket")), zusatz=zusatz)] += 1
                    except OSError as exc:            # je Datei gezaehlt, der Lauf geht weiter
                        zahlen[f"fehler_{exc.errno}"] += 1
            finally:
                journal.schliesse()
    finally:
        if journal is not None:                       # nach jedem Lauf, auch nach Abbruch
            geprueft = pruefen(wurzel, arbeit)
            melde("Pruefen: " + _zeile(geprueft, ("inhalte", "vorhanden", "fehlend")))
            if geprueft["fehlend"]:
                zahlen["fehlend"] = geprueft["fehlend"]
    return zahlen


def _journale(arbeit: Path) -> list[tuple[int, Path, dict[str, Any], list[dict[str, Any]], int]]:
    """Alle Journale von `ausfuehren`, aelteste zuerst (Zeit aus dem Kopf)."""
    liste = []
    for datei in Path(arbeit).glob("journal-*.jsonl"):
        kopf, zeilen, kaputt = _lade_journal(datei)
        liste.append((int(kopf.get("erstellt_ns") or datei.stat().st_mtime_ns), datei, kopf, zeilen, kaputt))
    return sorted(liste, key=lambda x: x[0])


def _zurueckgenommen(arbeit: Path) -> set[str]:
    namen = set()
    for datei in Path(arbeit).glob("zurueck-*.jsonl"):
        kopf = _lade_journal(datei)[0]
        if kopf.get("zurueck_von"):
            namen.add(str(kopf["zurueck_von"]))
    return namen


def zurueck(journal_datei: Path | str | None, arbeit: Path = ARBEIT,
            verschieben: Callable[[Path, Path], None] = verschiebe_ohne_ueberschreiben,
            melde: Callable[[str], None] = print, alle: bool = False) -> Counter:
    """Ein Journal rueckwaerts; nur wenn kein neueres derselben Wurzel offen ist. `alle`: neuestes zuerst."""
    arbeit = _arbeit(arbeit)
    journale = _journale(arbeit)
    erledigt = _zurueckgenommen(arbeit)
    if alle:
        zahlen: Counter = Counter()
        for _zeit, datei, *_rest in reversed(journale):
            if datei.name not in erledigt:
                zahlen.update(zurueck(datei, arbeit, verschieben, melde))
        return zahlen
    if journal_datei is None:
        raise Abbruch("JOURNAL oder --alle angeben.")
    datei = _datei_in_arbeit(journal_datei, arbeit)
    kopf, zeilen, kaputt = _lade_journal(datei)
    if kopf.get("zurueck_von") or not datei.name.startswith("journal-"):
        raise Abbruch("zurueck nimmt nur Journale von `ausfuehren`.")
    wurzel = _lade_wurzel_aus(kopf)
    eigene_zeit = next(z for z, d, *_r in journale if d.name == datei.name)
    if any(zeit > eigene_zeit and k.get("wurzel") == kopf.get("wurzel") and d.name not in erledigt
           and any(z.get("art") == "verschiebe" for z in zl) for zeit, d, k, zl, _k in journale):
        raise Abbruch("ein neueres Journal ist noch nicht zurueckgenommen; zuerst jenes oder `zurueck --alle`.")
    # Gruppen, die anwenden schon selbst zurueckgerollt hat, bleiben unberuehrt (Plan 03-02c1).
    gerollt = {z.get("gruppe") for z in zeilen if z.get("art") == "gruppe_zurueckgerollt"}
    schritte = [z for z in zeilen if z.get("art") in ("verschiebe", "veroeffentliche")
                and not (z.get("gruppe") and z.get("gruppe") in gerollt)]
    angelegt = [z.get("pfad") for z in zeilen if z.get("art") == "ordner"]
    zahlen = Counter({"zeile_abgeschnitten": kaputt}) if kaputt else Counter()
    if any(z.get("art") == "zuruecklegen" and z.get("gruppe") not in gerollt for z in zeilen):
        zahlen["zuruecklegen_uebergangen"] += 1
    if any(z.get("art") == "auslagern" for z in zeilen):
        # 03-05o: ausgelagerte Duplikate holt die Ruecksetz-Engine (`zurueck WURZEL --datei REL`), nicht dieser Weg
        zahlen["auslagern_uebergangen"] += sum(1 for z in zeilen if z.get("art") == "auslagern")
    archiv = archivname(arbeit)
    with auf._nur_ein_lauf(arbeit):
        rueck = Journal(arbeit, "zurueck")
        melde(f"Journal: {rueck.pfad.name}")
        try:
            rueck.schreibe({"art": "kopf", "schema": SCHEMA_JOURNAL, "wurzel": str(wurzel),
                            "zurueck_von": datei.name, "erstellt_ns": time.time_ns()})
            for z in reversed(schritte):
                if z.get("art") == "veroeffentliche":
                    zahlen[_nimm_veroeffentlichung_zurueck(wurzel, z, archiv, rueck, verschieben)] += 1
                    continue
                alt, neu, sha = z.get("alt"), z.get("neu"), z.get("sha256")
                try:
                    quelle, ziel = _innen(wurzel, neu), _innen(wurzel, alt)
                except Abgewiesen:
                    zahlen["abgewiesen"] += 1
                    continue
                paket = bool(z.get("paket"))
                if not os.path.lexists(quelle):
                    if _liegt_unveraendert(ziel, sha, z.get("groesse"), paket):
                        zahlen["schon_zurueck"] += 1       # Abbruch zwischen Journalzeile und Verschieben
                    else:
                        zahlen["fehlt"] += 1
                    continue
                try:
                    ergebnis = _bewege(wurzel, neu, alt, sha, rueck, verschieben, grund="zurueck",
                                       groesse=z.get("groesse"), platzhalter_erlaubt=True, paket=paket)
                except OSError as exc:
                    ergebnis = f"fehler_{exc.errno}"
                zahlen["zurueck" if ergebnis == "verschoben" else
                       "alter_ort_belegt" if ergebnis == "ziel_belegt" else ergebnis] += 1
            for pfad in reversed(angelegt):
                try:
                    ordner = _innen(wurzel, pfad)
                    if os.path.islink(ordner):
                        raise Abgewiesen
                    os.rmdir(ordner)                     # nur leere Ordner; sonst bleibt er
                    zahlen["ordner_entfernt"] += 1
                except (Abgewiesen, OSError):
                    zahlen["ordner_bleibt"] += 1
        finally:
            rueck.schliesse()
    return zahlen


def rueckweg_gut(zahlen: Counter) -> bool:
    """Alles zurueck. Ein Ordner darf bleiben, wenn er zurueckgenommene Veroeffentlichungen aufnimmt (Archiv)."""
    gut = {"zurueck", "schon_zurueck", "ordner_entfernt", "zeile_abgeschnitten", "veroeffentlicht_zurueck"}
    if zahlen["veroeffentlicht_zurueck"]:
        gut.add("ordner_bleibt")
    return set(k for k, v in zahlen.items() if v) <= gut


def _nimm_veroeffentlichung_zurueck(wurzel: Path, z: dict[str, Any], archiv: str, rueck: Journal,
                                    verschieben: Callable[[Path, Path], None]) -> str:
    """Eine veroeffentlichte, unveraenderte Datei nach `<Archiv>/zurueckgenommen/<Pfad>`; nichts wird geloescht."""
    neu, sha = z.get("neu"), z.get("sha256")
    try:
        pfad = _innen(wurzel, neu)
    except Abgewiesen:
        return "abgewiesen"
    if not os.path.lexists(pfad):
        return "veroeffentlicht_fehlt"
    if not _liegt_unveraendert(pfad, sha, None, False):
        return "veroeffentlicht_veraendert"
    try:
        ergebnis = _bewege(wurzel, neu, f"{archiv}/zurueckgenommen/{neu}", sha, rueck, verschieben,
                           grund="zurueck_veroeffentlicht")
    except OSError as exc:
        return f"fehler_{exc.errno}"
    return "veroeffentlicht_zurueck" if ergebnis == "verschoben" else f"veroeffentlicht_{ergebnis}"


def _liegt_unveraendert(pfad: Path, sha: Any, groesse: Any, paket: bool) -> bool:
    try:
        st = os.lstat(pfad)
        if stat.S_ISLNK(st.st_mode) or not (stat.S_ISDIR(st.st_mode) if paket else stat.S_ISREG(st.st_mode)):
            return False
        e = _einheit("", pfad, st)
        return e.groesse == groesse if e.platzhalter else inhalt_sha(pfad, paket) == sha
    except OSError:
        return False


# --- Pruefen ---------------------------------------------------------------------------------------------------

def pruefen(wurzel: Path | str, arbeit: Path = ARBEIT, zusaetzlich: tuple[Path, ...] = ()) -> Counter:
    """`zusaetzlich` (03-05o): Ordner ausserhalb der Wurzel, deren Dateien ebenfalls zaehlen (die lokal
    ausgelagerten Duplikate im Arbeitsbereich, `ablage_anwenden.LOKAL`)."""
    wurzel = _wurzel(wurzel)
    arbeit = _arbeit(arbeit)
    inv = lade_inventar(arbeit, wurzel)
    return _vergleiche(inv, wurzel, arbeit, zusaetzlich)


def _vergleiche(inv: dict[str, Any], ordner: Path, arbeit: Path, zusaetzlich: tuple[Path, ...] = ()) -> Counter:
    """Wie viele sha256 des Inventars liegen unter `ordner` (oder direkt in einem der `zusaetzlich`-Ordner)?
    Platzhalter werden nicht gelesen, nur gezaehlt."""
    soll_je_groesse: dict[int, set[str]] = defaultdict(set)
    for d in inv["dateien"]:
        if d.get("sha256"):
            soll_je_groesse[d["groesse"]].add(d["sha256"])
    soll = set().union(*soll_je_groesse.values()) if soll_je_groesse else set()
    gefunden: set[str] = set()
    zahlen: Counter = Counter()
    for e in _dateien(ordner, arbeit, zahlen):
        offen = soll_je_groesse.get(e.groesse, set()) - gefunden
        if not offen:
            continue
        if e.platzhalter:
            zahlen["platzhalter"] += 1
            continue
        try:
            sha = inhalt_sha(e.pfad, e.paket)
        except OSError:
            zahlen["unlesbar"] += 1
            continue
        if sha in offen:
            gefunden.add(sha)
    for extra in zusaetzlich:
        try:
            dateien = sorted(Path(extra).iterdir()) if Path(extra).is_dir() and not Path(extra).is_symlink() else []
        except OSError:
            dateien = []
        for datei in dateien:
            try:
                st = os.lstat(datei)
                if not stat.S_ISREG(st.st_mode) or not (soll_je_groesse.get(st.st_size, set()) - gefunden):
                    continue
                sha = inhalt_sha(datei, False)
            except OSError:
                continue
            if sha in soll:
                gefunden.add(sha)
    zahlen.update({"inhalte": len(soll), "vorhanden": len(gefunden), "fehlend": len(soll - gefunden)})
    return zahlen


# --- Vollsicherung ---------------------------------------------------------------------------------------------

def sicherung_pruefen(wurzel: Path | str, sicherung: Path | str, arbeit: Path = ARBEIT,
                      umfang: af.Umfang | None = None, zusaetzlich: tuple[Path, ...] = ()) -> Counter:
    """Jede sha256 des Inventars im Umfang (ohne: ganze Wurzel) liegt in der Sicherung? Schreibt die Marke mit dem
    Umfang; gueltig nur ohne Fehlende. Ohne einen einzigen Inhalt im Umfang oder mit unlesbaren Ordnern im Inventar
    entsteht keine Marke (`Verweigert`).
    """
    umfang = umfang or af.Umfang()
    wurzel = _wurzel(wurzel)
    sicherung = Path(sicherung)
    # Erst am Text pruefen, bevor irgendetwas unter einem Cloud-Ordner angefasst wird.
    if af.in_cloud(Path(os.path.abspath(sicherung)), CLOUD_ORDNER):
        raise Abbruch("die Sicherung liegt in einem Cloud-Ordner; sie muss ausserhalb liegen.")
    if not sicherung.is_dir():
        raise Abbruch("SICHERUNG ist kein Ordner.")
    sicherung = Path(os.path.realpath(sicherung))
    if af.in_cloud(sicherung, CLOUD_ORDNER):
        raise Abbruch("die Sicherung liegt in einem Cloud-Ordner; sie muss ausserhalb liegen.")
    if sicherung == wurzel or wurzel in sicherung.parents or sicherung in wurzel.parents:
        raise Abbruch("die Sicherung muss ausserhalb der Wurzel liegen.")
    arbeit = _arbeit(arbeit)
    inv = lade_inventar(arbeit, wurzel)
    if isinstance(inv.get("umfang"), list) and not af.Umfang.aus(inv["umfang"]).deckt(umfang):
        raise Abbruch("das Inventar deckt den Umfang der Sicherung nicht; zuerst `inventar` ueber diesen Umfang.")
    im_umfang = [d for d in inv["dateien"] if umfang.enthaelt(nfc(d["pfad"]))]
    if any(not d.get("sha256") for d in im_umfang if not d.get("unlesbar")):
        raise Abbruch("das Inventar enthaelt im Umfang Platzhalter ohne sha256; zuerst lokal verfuegbar machen.")
    inhalte = len({d["sha256"] for d in im_umfang if d.get("sha256")})
    ordner = int(inv.get("unlesbar") or 0) - sum(1 for d in inv["dateien"] if d.get("unlesbar"))
    if not inhalte or ordner > 0:                    # unlesbare Ordner haben keinen Eintrag, nur die Zahl
        raise Verweigert(f"inhalte {inhalte} · unlesbare_ordner {max(ordner, 0)}: das Inventar belegt die Wurzel "
                         "nicht; keine Marke geschrieben. Zuerst `inventar` mit lesbarer Wurzel.")
    zahlen = _vergleiche({**inv, "dateien": im_umfang}, sicherung, arbeit)
    if zahlen["fehlend"] and zusaetzlich:
        # Erzeugte Inhalte (Plan 03-02c1): ihre unveraenderliche Kopie im Arbeitsbereich gilt als Sicherung.
        offen = {d["sha256"] for d in im_umfang if d.get("sha256")}
        gefunden: set[str] = set()
        for ordner in zusaetzlich:
            for datei in sorted(Path(ordner).glob("*")) if Path(ordner).is_dir() else []:
                if datei.is_file() and not datei.is_symlink():
                    gefunden.add(_sha_von_datei(datei))
        noch = {s for s in offen if s not in gefunden}
        vorhanden = _vergleiche({**inv, "dateien": [d for d in im_umfang if d.get("sha256") in noch]},
                                sicherung, arbeit)["vorhanden"]
        zahlen["fehlend"] = len(noch) - vorhanden
        zahlen["vorhanden"] = len(offen) - zahlen["fehlend"]
    _schreibe_json(arbeit / "sicherung-marke.json", {
        "schema": SCHEMA_MARKE, "zeit": _jetzt(), "gueltig": zahlen["fehlend"] == 0 and not zahlen["platzhalter"],
        "zahl": zahlen["vorhanden"], "fehlend": zahlen["fehlend"], "sicherung": str(sicherung),
        "wurzel": str(wurzel), "inventar_sha256": _sha_von_datei(arbeit / "inventar.json"),
        "umfang": umfang.als_liste(), "zusaetzlich": [str(o) for o in zusaetzlich]})
    return zahlen


def pruefe_marke(arbeit: Path, wurzel: Path, umfang: af.Umfang | None = None) -> None:
    datei = Path(arbeit) / "sicherung-marke.json"
    if not datei.is_file():
        raise Abbruch("keine Sicherungsmarke; zuerst Vollsicherung und `sicherung-pruefen`.")
    marke = _lade_json(datei, SCHEMA_MARKE)
    if marke.get("gueltig") is not True:
        raise Abbruch("die Sicherungsmarke ist nicht gueltig (es fehlen Inhalte in der Sicherung).")
    if marke.get("wurzel") != str(wurzel) or \
            marke.get("inventar_sha256") != _sha_von_datei(Path(arbeit) / "inventar.json"):
        raise Abbruch("die Sicherungsmarke gehoert zu einem anderen Inventar; `sicherung-pruefen` neu.")
    gedeckt = marke.get("umfang", [])
    if not isinstance(gedeckt, list) or not all(isinstance(o, str) for o in gedeckt) or \
            not af.Umfang.aus(gedeckt).deckt(umfang or af.Umfang()):
        raise Abbruch("die Sicherungsmarke deckt den Umfang dieses Laufs nicht; `sicherung-pruefen` mit Umfang.")
    if not os.path.isdir(str(marke.get("sicherung"))):
        raise Abbruch("die Sicherung aus der Marke ist nicht erreichbar.")


# --- Bericht ---------------------------------------------------------------------------------------------------

def _lade_journal(datei: Path) -> tuple[dict[str, Any], list[dict[str, Any]], int]:
    """Kopf, Zeilen und 1, wenn die letzte Zeile abgeschnitten war (Absturz beim Schreiben); sie wird uebergangen.

    Eine kaputte fruehere Zeile heisst: das Journal ist nicht vertrauenswuerdig.
    """
    try:
        roh = [z for z in datei.read_bytes().decode("ascii").splitlines() if z.strip()]
        zeilen, kaputt = [], 0
        for i, text in enumerate(roh):
            try:
                zeile = json.loads(text)
                if not isinstance(zeile, dict):
                    raise ValueError
            except ValueError:
                if i == len(roh) - 1 and i > 0:
                    kaputt = 1
                    continue
                raise
            zeilen.append(zeile)
        kopf = zeilen[0]
        if kopf.get("art") != "kopf" or kopf.get("schema") != SCHEMA_JOURNAL:
            raise ValueError
    except (OSError, ValueError, UnicodeDecodeError, IndexError):
        raise Abbruch("das Journal ist unlesbar oder fremd.") from None
    return kopf, zeilen, kaputt


def bericht(journal_datei: Path | str, arbeit: Path = ARBEIT) -> tuple[Path, Counter]:
    """Lesbare Seite «was ist wohin»: jede Bewegung mit Zeit, Grund, alt, neu und Stand."""
    arbeit = _arbeit(arbeit)
    datei = _datei_in_arbeit(journal_datei, arbeit)
    kopf, zeilen, kaputt = _lade_journal(datei)
    stand: dict[str, str] = {}
    for z in zeilen:
        if z.get("art") == "erledigt":
            stand[z.get("neu")] = "verschoben"
        elif z.get("art") == "nicht_verschoben":
            stand[z.get("neu")] = ("nicht verschoben (Fehler)" if z.get("errno") is not None
                                   else "nicht verschoben (Ziel belegt)")
    schritte = [z for z in zeilen if z.get("art") in ("verschiebe", "veroeffentliche", "zuruecklegen")]
    ordner = [z for z in zeilen if z.get("art") == "ordner"]
    zahlen = Counter(stand.get(z.get("neu"), "offen (abgebrochen?)") for z in schritte)
    zahlen["ordner_angelegt"] = len(ordner)
    if kaputt:
        zahlen["zeile_abgeschnitten"] = kaputt
    e = html.escape
    zeilen_html = "".join(
        f"<tr><td>{e(str(z.get('zeit', '')))}</td><td>{e(str(z.get('grund', '')))}</td>"
        f"<td>{e(str(z.get('alt') or '(erzeugt)'))}</td><td>{e(str(z.get('neu')))}</td>"
        f"<td>{e(stand.get(z.get('neu'), 'offen (abgebrochen?)'))}</td></tr>" for z in schritte)
    ordner_html = "".join(f"<li>{e(str(z.get('pfad')))}</li>" for z in ordner)
    zaehler = " · ".join(f"{e(k)}: {v}" for k, v in sorted(zahlen.items()))
    seite_html = (
        "<!doctype html><html lang=\"de\"><head><meta charset=\"utf-8\">"
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        f"<title>Umzug: was ist wohin</title><style>{_STIL}</style></head><body>"
        f"<h1>Umzug: was ist wohin</h1><p>Journal {e(datei.name)}"
        f"{', Vorschlag ' + e(str(kopf['vorschlag'])) if kopf.get('vorschlag') else ''}"
        f"{', Rueckweg von ' + e(str(kopf['zurueck_von'])) if kopf.get('zurueck_von') else ''}. {zaehler}</p>"
        "<table><thead><tr><th>Zeit</th><th>Grund</th><th>Alt</th><th>Neu</th><th>Stand</th></tr></thead>"
        f"<tbody>{zeilen_html}</tbody></table><h2>Angelegte Ordner ({len(ordner)})</h2><ul>{ordner_html}</ul>"
        "</body></html>")
    ziel = arbeit / f"bericht-{datei.stem}.html"
    auf._schreibe(ziel, seite_html.encode("utf-8", errors="replace"))
    return ziel, zahlen


# --- Aufruf ----------------------------------------------------------------------------------------------------

def _zeile(zahlen: Counter, reihenfolge: tuple[str, ...] = ()) -> str:
    schluessel = [k for k in reihenfolge if k in zahlen] + sorted(k for k in zahlen if k not in reihenfolge)
    return " · ".join(f"{k} {zahlen[k]}" for k in schluessel) or "nichts"


def _wurzel_der_arbeitsdatei(datei: Path | str, arbeit: Path, schema: str | None) -> str | None:
    """Die Wurzel aus Vorschlag (schema) bzw. Journal-Kopf (schema None); None, wenn die Datei fehlt."""
    try:
        pfad = _datei_in_arbeit(datei, arbeit)
    except Abbruch:
        return None
    daten = _lade_json(pfad, schema) if schema else _lade_journal(pfad)[0]
    wurzel = daten.get("wurzel")
    if not isinstance(wurzel, str):
        raise Abbruch("die Wurzel aus der Arbeitsdatei fehlt oder ist eine Verknuepfung.")
    return wurzel


def _wurzeln(a: argparse.Namespace) -> list[str]:
    """Alle Wurzeln, die dieser Aufruf anfasst: aus dem Argument oder aus Vorschlag und Journalen."""
    if a.befehl in ("inventar", "vorschlag", "pruefen", "sicherung-pruefen"):
        return [str(a.wurzel)]
    if a.befehl == "ausfuehren":
        wurzel = _wurzel_der_arbeitsdatei(a.vorschlag, a.arbeit, SCHEMA_VORSCHLAG)
        return [wurzel] if wurzel else []
    if a.befehl == "zurueck":
        if a.alle:
            return sorted({str(k.get("wurzel")) for _z, _d, k, _zl, _k in _journale(a.arbeit)}) \
                if Path(a.arbeit).is_dir() else []
        wurzel = _wurzel_der_arbeitsdatei(a.journal, a.arbeit, None) if a.journal is not None else None
        return [wurzel] if wurzel else []
    return []


def pruefe_aufruf(a: argparse.Namespace) -> None:
    """Freigabe (R1) jeder Wurzel des Aufrufs, auch aus Arbeitsdateien; dann Bindung des Umzugsbereichs (RD-04).

    Gilt nur fuer die CLI; die Funktionen darunter pruefen nicht, damit ablage_benennen sie mit eigener Pruefung
    benutzen kann. Der Bereich wird an die Wurzel des ersten Befehls gebunden, bei vorhandenem Inventar an dessen.
    """
    wurzeln = [af.pruefe_wurzel(w) for w in _wurzeln(a)]
    if not wurzeln:
        return
    arbeit = _arbeit(a.arbeit)
    for wurzel in wurzeln:
        binde_umzug(arbeit, wurzel)


def binde_umzug(arbeit: Path, wurzel: Path | str) -> None:
    """Bindet den Umzugsbereich an die Wurzel (bei vorhandenem Inventar ohne Bindung zuerst an dessen Wurzel)."""
    arbeit = Path(arbeit)
    if not (arbeit / "wurzel.json").exists() and (arbeit / "inventar.json").is_file():
        af.binde(arbeit, _lade_json(arbeit / "inventar.json", SCHEMA_INVENTAR).get("wurzel") or wurzel)
    af.binde(arbeit, wurzel)


def _ereignisbereich(a: argparse.Namespace, fehler: Counter) -> Path | None:
    """Arbeitsbereich der Wurzel fuer das Nachtragen (Plan 03-02b): `<Umzugsbereich>/../ablage/<Wurzel-ID>`."""
    if a.befehl not in ("inventar", "ausfuehren", "zurueck"):
        return None
    try:
        wurzeln = _wurzeln(a)
        if not wurzeln:
            return None
        return af.arbeitsbereich(af.pruefe_wurzel(wurzeln[0]), Path(a.arbeit).parent / "ablage")
    except Exception:  # noqa: BLE001 - ein Fehler hier haelt keine Bewegung an
        fehler["nachtragen"] += 1
        return None


def _nachtrag(bereich: Path | None, arbeit: Path, fehler: Counter) -> None:
    """Abgleich, Journale, Inventar und Register (ablage_ereignisse.nachtragen); Fehler nur gezaehlt."""
    if bereich is None:
        return
    try:
        import ablage_ereignisse      # in der Funktion: ablage_ereignisse benutzt dieses Modul

        ablage_ereignisse.nachtragen(bereich, arbeit)
    except Exception:  # noqa: BLE001 - nie die Bewegung beeinflussen; Ausgabe «Register: nicht nachgetragen»
        fehler["nachtragen"] += 1


def _fuehre_aus(a: argparse.Namespace) -> int:
    if a.befehl == "inventar":
        zahlen = inventar(a.wurzel, a.arbeit)
        print("Inventar:", _zeile(zahlen, ("dateien", "inhalte", "doppelte", "verknuepfungen", "platzhalter")))
        if zahlen["platzhalter"]:
            print("Hinweis: Platzhalter wurden nicht gelesen; vor `ausfuehren` lokal verfuegbar machen.")
    elif a.befehl == "vorschlag":
        datei, je_grund, je_ziel = vorschlag(a.wurzel, a.arbeit)
        print(f"Vorschlag: {datei.name} und vorschlag.html")
        print("Je Grund:", _zeile(je_grund, GRUENDE))
        print("Je Zielordner (Nummer):", " · ".join(f"{n}: {je_ziel[n]}" for n in sorted(je_ziel)) or "keine")
    elif a.befehl == "ausfuehren":
        zahlen = ausfuehren(a.vorschlag, a.arbeit, a.nur)
        print("Ausgefuehrt:", _zeile(zahlen, ("verschoben",)))
        if zahlen["fehlend"]:
            print("Abbruch: es fehlt ein Inhalt; Rueckweg mit `zurueck JOURNAL`.")
            return 1
        return 0 if set(zahlen) <= {"verschoben"} else 4
    elif a.befehl == "zurueck":
        if (a.journal is None) == (not a.alle):
            raise Abbruch("entweder JOURNAL oder --alle angeben.")
        zahlen = zurueck(a.journal, a.arbeit, alle=a.alle)
        print("Zurueck:", _zeile(zahlen, ("zurueck", "schon_zurueck")))
        return 0 if rueckweg_gut(zahlen) else 4
    elif a.befehl == "sicherung-pruefen":
        zahlen = sicherung_pruefen(a.wurzel, a.sicherung, a.arbeit, af.Umfang.aus(a.umfang))
        print("Sicherung:", _zeile(zahlen, ("inhalte", "vorhanden", "fehlend")))
        print("Marke:", "gueltig" if not zahlen["fehlend"] and not zahlen["platzhalter"] else "nicht gueltig")
        return 1 if zahlen["fehlend"] or zahlen["platzhalter"] else 0
    elif a.befehl == "bericht":
        datei, zahlen = bericht(a.journal, a.arbeit)
        print(f"Bericht: {datei.name}")
        print("Bewegungen:", _zeile(zahlen))
    else:
        zahlen = pruefen(a.wurzel, a.arbeit)
        print("Pruefen:", _zeile(zahlen, ("inhalte", "vorhanden", "fehlend")))
        return 1 if zahlen["fehlend"] else 0
    return 0


def main(argv: list[str] | None = None) -> int:
    p = auf._Argumente(prog="ablage_umzug.py", description="Ablage in die neue Struktur umziehen (Plan 03-01)")
    p.add_argument("--arbeit", type=Path, default=ARBEIT, help=argparse.SUPPRESS)
    p.add_argument("--freigabe", type=Path, default=None, help=argparse.SUPPRESS)
    befehle = p.add_subparsers(dest="befehl", required=True, parser_class=auf._Argumente)
    befehle.add_parser("inventar", help="je Datei Pfad, Groesse, mtime, sha256").add_argument("wurzel", type=Path)
    befehle.add_parser("vorschlag", help="Vorschlag und vorschlag.html").add_argument("wurzel", type=Path)
    a_aus = befehle.add_parser("ausfuehren", help="verschieben nach Vorschlag")
    a_aus.add_argument("vorschlag", type=Path)
    a_aus.add_argument("--nur", default=None, help="nur dieser Zielordner (Nummer oder Name)")
    a_zur = befehle.add_parser("zurueck", help="Journal rueckwaerts (neuere zuerst)")
    a_zur.add_argument("journal", type=Path, nargs="?")
    a_zur.add_argument("--alle", action="store_true", help="alle Journale, neuestes zuerst")
    befehle.add_parser("pruefen", help="jede sha256 des Inventars vorhanden?").add_argument("wurzel", type=Path)
    a_sich = befehle.add_parser("sicherung-pruefen", help="jeder Inhalt in der Vollsicherung? schreibt die Marke")
    a_sich.add_argument("wurzel", type=Path)
    a_sich.add_argument("sicherung", type=Path)
    a_sich.add_argument("--umfang", action="append", default=[], metavar="ORDNER",
                        help="nur dieser oberste Ordner (mehrfach moeglich); ohne: ganze Wurzel")
    befehle.add_parser("bericht", help="Seite «was ist wohin» zu einem Journal").add_argument("journal", type=Path)
    a = p.parse_args(argv)
    vorher = af.FREIGABE
    try:
        if a.freigabe is not None:                    # nur fuer Tests
            af.FREIGABE = a.freigabe
        pruefe_aufruf(a)
        fehler: Counter = Counter()
        bereich = _ereignisbereich(a, fehler)
        _nachtrag(bereich, a.arbeit, fehler)          # Abgleich offener Absichten vor der Operation
        try:
            rc = _fuehre_aus(a)
        finally:
            _nachtrag(bereich, a.arbeit, fehler)
        if fehler["nachtragen"]:
            print("Register: nicht nachgetragen")
            return rc or 4
        return rc
    except Verweigert as exc:
        print(f"Abbruch: {exc}")
        return 1
    except Abbruch as exc:
        print(f"Abbruch: {exc}")
        return 2
    except KeyboardInterrupt:
        print("Abgebrochen; das Journal ist gueltig, Rueckweg mit `zurueck JOURNAL`.")
        return 130
    except Exception as exc:  # noqa: BLE001 - kein Traceback: er kann Pfade enthalten
        print(f"Abbruch: {type(exc).__name__}")
        return 1
    finally:
        af.FREIGABE = vorher
    return 0


if __name__ == "__main__":
    sys.exit(main())
