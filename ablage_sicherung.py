"""Arbeitsdaten inkrementell sichern (Plan 03-05j, 03-SOLL 8, B09): nach jedem `durchlauf` und jedem `anwenden`.

Gesichert wird, was sich nicht wieder herstellen laesst: je Arbeitsbereich `lokal/ablage/<Wurzel-ID>/` die
Ereignisse, Inventare, Vorschlaege, erzeugten Inhalte, Originale (`originale/`, 03-05j), Korpus, `stand.json`,
`text/` und `wurzel.json`; aus `lokal/umzug/` die Journale (`journal-*`, `zurueck-*`), `zuordnung.yaml`,
`inventar.json` und `sicherung-marke.json`. Nicht gesichert werden abgeleitete Sichten, die jederzeit neu entstehen:
`register.db`, `*.html`, `bilder/`, `vorschau/`, `seiten/`, `bau*/`, `verlauf/` (S-4).

Ablauf je Datei, inkrementell gegen `manifest.jsonl` im Ziel (eine Zeile je gesicherter Fassung: pfad, sha256,
groesse, mtime_ns, zeit, art `link` | `kopie`; die letzte Zeile je Pfad gilt):

- Unveraenderliche Dateien (0400: Vorschlaege, Originale, erzeugte Inhalte, abgeschlossene Segmente) werden als
  Hardlink gesichert, wenn das Ziel auf demselben Volume liegt, sonst als Kopie. Eine 0400-Datei aendert sich nie.
- Veraenderliche Dateien (offene Ereignis-Segmente, Journale, `inventar.json`) immer als Kopie, nie als Hardlink:
  ein Fehler an der Arbeitsdatei traefe sonst auch die Sicherung. Neu kopiert wird, wenn sich Groesse oder sha256
  geaendert haben (gleiche Groesse und mtime gelten ohne Lesen als unveraendert).
- Jede Kopie entsteht unter einem temporaeren Namen (`TEMP…`), wird mit fsync geschrieben, per Umbenennen an ihren
  Platz gebracht und danach neu gelesen und gegen die sha256 geprueft; erst dann folgt die Manifestzeile (fsync).
  Ein Abbruch hinterlaesst darum nie eine halbe Datei unter ihrem Namen; temporaere Reste raeumt der naechste Lauf.
  Bestehende Eintraege im Ziel werden nur ersetzt (neuer Verzeichniseintrag), nie beschrieben: ein Hardlink auf die
  Arbeitsdatei bleibt unberuehrt.

Ziel: `ziel` des Aufrufs, sonst `arbeitssicherung:` aus der freigabe.yaml des Nutzers, sonst `SICHERUNG_ARBEITSDATEN`
(Umgebungsvariable `DOK_NAMER_SICHERUNG_ARBEITSDATEN`, Vorgabe `lokal/sicherung-arbeitsdaten/`, damit unter des Nutzers
Claude-Sperre). Abgewiesen wird ein Ziel in einem Cloud-Ordner, gleich, unter oder ueber einer freigegebenen Wurzel
und in oder ueber den Quellordnern (`pruefe_ziel`; danach die zentrale Arbeitsortpruefung beim Anlegen).

Grenze: die Vorgabe liegt auf derselben Platte. Das schuetzt gegen Werkzeugfehler (ein falscher Schritt, ein
kaputtes Segment), nicht gegen Plattenverlust; die unabhaengige, verschluesselte Sicherung auf dem Cloud-Laufwerk mit echtem
Wiederherstellungstest kommt mit 03-06 (B30).

Die zweite Kopie inhaltsgleicher Duplikate (05o, 30 Tage lokal holbar, `doppelt-lokal/`) wird bewusst nicht
gesichert: sie ist selbst die Sicherung, und nach der Frist soll sie endgueltig weg sein (2026-11-29); die
Originale der Aufbereitung nach «sichtbar gleich oder besser» (05k/05q/05r) liegen schon in `originale/`.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import stat
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import ablage_freigabe as af

Abbruch = af.Abbruch
PROJEKT = Path(__file__).resolve().parent
SICHERUNG_ARBEITSDATEN = af.aus_umgebung("DOK_NAMER_SICHERUNG_ARBEITSDATEN",
                                         PROJEKT / "lokal" / "sicherung-arbeitsdaten")
MANIFEST = "manifest.jsonl"
TEMP = ".teil-"
# Je Arbeitsbereich (Ordner mit `wurzel.json`): was gesichert wird (S-4).
BEREICH_TEILE = ("ereignisse", "inventare", "vorschlaege", "erzeugt", "originale", "korpus", "text",
                 "lesungen",              # 03-05s: Rohlesungen, unveraenderlich (0400)
                 "testset",               # 03-05u: Auswahl, Fassungen und Messungen (0400)
                 "stand.json", "wurzel.json")
UMZUG_MUSTER = ("journal-*", "zurueck-*", "zuordnung.yaml", "inventar.json", "sicherung-marke.json")
# Abgeleitete Sichten, auch innerhalb der gesicherten Ordner nie gesichert.
SICHTEN_ORDNER = ("bilder", "vorschau", "seiten", "verlauf")
SICHTEN_DATEIEN = ("register.db",)


# --- Ziel ------------------------------------------------------------------------------------------------------

def _echt(pfad: Path | str) -> str:
    return af._echt(pfad)


def pruefe_ziel(ziel: Path | str, quellen: tuple[Path, ...], wurzel: Path | str | None = None) -> Path:
    """Feste Meldungen, nie ein Pfad. Erst am Text, bevor irgendetwas unter dem Ziel angefasst wird."""
    if af.in_cloud(ziel):
        raise Abbruch("das Ziel der Arbeitsdaten-Sicherung liegt in einem Cloud-Ordner.")
    echt = _echt(ziel)
    wurzeln = list(af.lade_freigabe()) + ([_echt(wurzel)] if wurzel is not None else [])
    if any(af._verschachtelt(echt, w) for w in wurzeln):
        raise Abbruch("das Ziel der Arbeitsdaten-Sicherung liegt in, unter oder ueber einer Wurzel.")
    if any(af._verschachtelt(echt, _echt(q)) for q in quellen):
        raise Abbruch("das Ziel der Arbeitsdaten-Sicherung liegt in oder ueber einem Quellordner.")
    return Path(ziel)


def ziel_fuer(ziel: Path | str | None = None) -> Path:
    if ziel is not None:
        return Path(ziel)
    return af.arbeitssicherung() or Path(SICHERUNG_ARBEITSDATEN)


# --- Quellen ---------------------------------------------------------------------------------------------------

def _ist_sicht(teile: tuple[str, ...]) -> bool:
    name = teile[-1]
    return name.endswith(".html") or name in SICHTEN_DATEIEN or name.startswith(".") \
        or any(t in SICHTEN_ORDNER or t.startswith("bau") for t in teile[:-1])


def _unter(ordner: Path) -> Iterator[Path]:
    """Gewoehnliche Dateien unter `ordner`, sortiert, ohne Symlinks und ohne Punkt-Ordner."""
    for oben, unter, namen in os.walk(ordner, followlinks=False):
        unter[:] = sorted(u for u in unter if not u.startswith(".") and not os.path.islink(os.path.join(oben, u)))
        for name in sorted(namen):
            yield Path(oben) / name


def quellen(arbeit_ablage: Path, umzug: Path) -> Iterator[tuple[str, Path]]:
    """(Pfad im Ziel, Quelle) fuer alles, was gesichert wird."""
    arbeit_ablage, umzug = Path(arbeit_ablage), Path(umzug)
    if arbeit_ablage.is_dir():
        for bereich in sorted(arbeit_ablage.iterdir()):
            if bereich.is_symlink() or not (bereich / "wurzel.json").is_file():
                continue
            for teil in BEREICH_TEILE:
                pfad = bereich / teil
                dateien = _unter(pfad) if pfad.is_dir() and not pfad.is_symlink() else [pfad]
                for datei in dateien:
                    rel = datei.relative_to(arbeit_ablage)
                    if not _ist_sicht(rel.parts):
                        yield "ablage/" + rel.as_posix(), datei
    if umzug.is_dir():
        gesehen = set()
        for muster in UMZUG_MUSTER:
            for datei in sorted(umzug.glob(muster)):
                if datei.name not in gesehen:
                    gesehen.add(datei.name)
                    yield "umzug/" + datei.name, datei


# --- Kopieren --------------------------------------------------------------------------------------------------

def _sha(daten: bytes) -> str:
    return hashlib.sha256(daten).hexdigest()


def _ersetze(quelle: Path, ziel: Path) -> None:
    """Umbenennen an den endgueltigen Platz (Tests ersetzen die Funktion fuer den Abbruchtest)."""
    os.replace(quelle, ziel)


def _sync_ordner(ordner: Path) -> None:
    fd = os.open(ordner, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _schreibe(ziel: Path, daten: bytes, modus: int) -> None:
    temp = ziel.parent / f"{TEMP}{os.urandom(8).hex()}"
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        ansicht = memoryview(daten)
        while ansicht:
            ansicht = ansicht[os.write(fd, ansicht):]
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(temp, modus)
    _ersetze(temp, ziel)
    _sync_ordner(ziel.parent)


def _verlinke(quelle: Path, ziel: Path) -> bool:
    """Hardlink ueber einen temporaeren Namen; False, wenn das Volume oder das Dateisystem es nicht erlaubt."""
    temp = ziel.parent / f"{TEMP}{os.urandom(8).hex()}"
    try:
        os.link(quelle, temp, follow_symlinks=False)
    except OSError:
        return False
    _ersetze(temp, ziel)
    _sync_ordner(ziel.parent)
    return True


def _ordner(pfad: Path, ziel: Path) -> None:
    if not pfad.is_dir():
        af.lege_arbeitsordner_an(pfad)
    if pfad.is_symlink() or ziel not in [pfad, *pfad.parents]:
        raise Abbruch("ein Ordner der Arbeitsdaten-Sicherung ist eine Verknuepfung.")


def _raeume_auf(ziel: Path) -> int:
    """Temporaere Reste eines abgebrochenen Laufs entfernen (nur Namen mit `TEMP`, nur im Ziel)."""
    weg = 0
    for oben, _ordner_unten, namen in os.walk(ziel, followlinks=False):
        for name in namen:
            if name.startswith(TEMP):
                os.unlink(os.path.join(oben, name))
                weg += 1
    return weg


def _lade_manifest(ziel: Path) -> dict[str, dict]:
    stand: dict[str, dict] = {}
    datei = ziel / MANIFEST
    if not datei.is_file():
        return stand
    for zeile in datei.read_text(encoding="ascii").splitlines():
        try:
            e = json.loads(zeile)
        except ValueError:                      # abgeschnittene letzte Zeile nach einem Absturz
            continue
        if isinstance(e, dict) and isinstance(e.get("pfad"), str):
            stand[e["pfad"]] = e
    return stand


def _manifestzeile(ziel: Path, eintrag: dict) -> None:
    fd = os.open(ziel / MANIFEST, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, (json.dumps(eintrag, ensure_ascii=True, sort_keys=True) + "\n").encode("ascii"))
        os.fsync(fd)
    finally:
        os.close(fd)


def letzte(ziel: Path | str | None = None) -> tuple[str, int]:
    """(Datum der letzten Sicherung oder `nie`, an diesem Tag neu gesicherte Dateien) aus dem Manifest; liest nur
    (03-05m `status`). Ein Lauf ohne neue oder geaenderte Datei schreibt keine Manifestzeile und zaehlt hier nicht."""
    ziel = ziel_fuer(ziel)
    if af.in_cloud(ziel):                       # nie in der Cloud lesen (dorthin wird auch nie gesichert)
        return "nie", 0
    tage = Counter(str(e.get("zeit") or "")[:10] for e in _lade_manifest(ziel).values())
    gueltig = [t for t in tage if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t)]
    if not gueltig:
        return "nie", 0
    return max(gueltig), tage[max(gueltig)]


def sichere_arbeitsdaten(arbeit_ablage: Path | str, umzug: Path | str, ziel: Path | str | None = None,
                         wurzel: Path | str | None = None) -> Counter:
    """Neues und Geaendertes sichern; Rueckgabe Zaehler `neu`, `unveraendert`, `fehler`, `link`, `kopie`.

    Ein Lesefehler einer einzelnen Quelle zaehlt als `fehler` und haelt nicht an; ein Fehler beim Schreiben ins Ziel
    bricht ab (der naechste Aufruf setzt fort).
    """
    arbeit_ablage, umzug = Path(arbeit_ablage), Path(umzug)
    ziel = pruefe_ziel(ziel_fuer(ziel), (arbeit_ablage, umzug), wurzel)
    _ordner(ziel, ziel)
    ziel = Path(os.path.realpath(ziel))
    zahlen: Counter = Counter()
    zahlen["aufgeraeumt"] = _raeume_auf(ziel)
    manifest = _lade_manifest(ziel)
    for rel, quelle in quellen(arbeit_ablage, umzug):
        try:
            st = os.lstat(quelle)
        except OSError:
            continue                            # zwischen Auflisten und Lesen verschwunden
        if not stat.S_ISREG(st.st_mode):
            continue
        fest = stat.S_IMODE(st.st_mode) & 0o222 == 0          # 0400: unveraenderlich
        ablage = ziel.joinpath(*rel.split("/"))
        alt = manifest.get(rel)
        if alt is not None and os.path.isfile(ablage) and alt.get("groesse") == st.st_size \
                and (fest or alt.get("mtime_ns") == st.st_mtime_ns):
            zahlen["unveraendert"] += 1
            continue
        try:
            daten = quelle.read_bytes()
        except OSError:
            zahlen["fehler"] += 1
            continue
        sha = _sha(daten)
        if alt is not None and alt.get("sha256") == sha and os.path.isfile(ablage) \
                and os.path.getsize(ablage) == len(daten):
            zahlen["unveraendert"] += 1         # nur die Zeit hat sich geaendert
            continue
        _ordner(ablage.parent, ziel)
        art = "link" if fest and _verlinke(quelle, ablage) else "kopie"
        if art == "kopie":
            _schreibe(ablage, daten, 0o400 if fest else 0o600)
        if _sha(ablage.read_bytes()) != sha:
            raise Abbruch("eine Datei der Arbeitsdaten-Sicherung stimmt nach dem Schreiben nicht.")
        eintrag = {"pfad": rel, "sha256": sha, "groesse": len(daten), "mtime_ns": st.st_mtime_ns, "art": art,
                   "zeit": datetime.datetime.now().isoformat(timespec="seconds")}
        _manifestzeile(ziel, eintrag)
        manifest[rel] = eintrag
        zahlen["neu"] += 1
        zahlen[art] += 1
    return zahlen


def zeile(zahlen: Counter) -> str:
    return f"Sicherung: neu={zahlen['neu']} unveraendert={zahlen['unveraendert']} fehler={zahlen['fehler']}"


def sichere_still(arbeit_ablage: Path | str, umzug: Path | str, wurzel: Path | str | None = None,
                  melde=print) -> Counter:
    """Fuer `durchlauf` und `anwenden`: sichert, meldet die Zeile; ein Fehler wird gezaehlt, nie weitergereicht."""
    try:
        zahlen = sichere_arbeitsdaten(arbeit_ablage, umzug, wurzel=wurzel)
    except (Abbruch, OSError):
        melde("Sicherung: fehler=1")
        return Counter({"fehler": 1})
    melde(zeile(zahlen))
    return zahlen
