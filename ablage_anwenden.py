"""Vorschlaege der Ablage anwenden (Plan 03-02c1): der eine Weg, auf dem Ablage-Befehle etwas unter der Wurzel aendern.

Benennen (03-02c2), Neu-Einlesen (03-02c4), Duplikate (03-02d), Einordnen (03-02e) und Verbessern (03-02g) erzeugen
nur Vorschlaege; angewendet wird ausschliesslich hier, mit Protokoll und Rueckweg statt Durchsicht.

Vorschlag, Schema `ablage-vorschlag-v2` (Vertrag fuer 03-02c2 bis 03-02d):

- Kopf: `schema`, `art` (benennen | neu-einlesen | doppelte (abgewiesen seit 03-05o) | einordnen | doppelt_lokal …),
  `wurzel`, `wurzel_id`, `umfang` (oberste Ordner aller beruehrten Pfade), `codestand`, `modell`, `erstellt_ns`,
  `inventar_ereignis` (ID des `inventarstand`), `kennzahl` (03-02c2, sonst null), `gruppen`.
- Gruppe: `id` (32 Hex), `art` (umbenennen | sonderordner | einordnen | doppelt_inhalt | verbessern | ablegen |
  doppelt_bytegleich | zurueck; `verbessern_zurueck` entfaellt seit 03-05i; trennen und zusammenfuehren entfallen
  seit 03-05b, alte Journale bleiben umkehrbar),
  optional `behalten` ({exemplar, pfad, sha256}), `schritte` in Ausfuehrungsreihenfolge, `soll` ([{pfad, sha256}]) und
  `nicht_mehr` ([{pfad}]).
- Schritt `verschiebe`: exemplar, alt, neu, sha256, groesse, grund, zusatz. Schritt `veroeffentliche`: quelle (relativ
  zum Arbeitsbereich), neu, sha256, grund, zusatz. `zusatz` traegt herkunft, ergebnis, codestand, gruppe, beziehung
  (bzw. beziehungen, eine je Quelle; alte Journale) und felder (Felder der Benennung, fuer `lernen` in 03-02c4).
- Vorschlagsdateien liegen in `<Arbeitsbereich>/vorschlaege/`, werden nach dem Schreiben 0400 und als Ereignis
  `vorschlag` (Datei, sha256, art) festgehalten.

Bytegleiche Duplikate (03-05e): Vorschlags- und Gruppenart `doppelt_bytegleich` ohne Schalter; die Gruppe verlangt
ein behaltenes Exemplar mit derselben sha256, unveraendert an seinem Ort. Inhaltsgleiche (03-05o): Vorschlags- und
Gruppenart `doppelt_lokal`, je Gruppe genau ein Schritt `auslagern` {exemplar, alt, neu = `doppelt-lokal/<sha256>.pdf`
relativ zum Arbeitsbereich, sha256, groesse, grund, zusatz (behalten, behalten_exemplar, behalten_sha256, bis_ns)};
Journalzeile `auslagern` (fsync) vor dem Schritt, Kopie 0400 geprueft, erst dann verlaesst die Datei die Wurzel.

Rueckbau der Jahresordner (03-05v, Entscheid 2026-11-30): Vorschlagsart `jahresordner`, je Jahresordner eine
Gruppe `jahresordner_aufloesen` mit Schritten `verschiebe` aus `<T>/<A>/<JJJJ>/` nach `<T>/<A>/` und dem Feld
`ordner_weg: ["<T>/<A>/<JJJJ>"]` (nur bei dieser Gruppenart). Nach dem letzten Schritt: bleibt im Ordner nur
`.DS_Store` (Finder-Ansicht, Entscheid der Hauptsitzung 2026-11-30: darf geloescht werden, sonst nichts), wird sie
mit Journalzeile `finder_rest` entfernt; dann Journalzeile `ordner_entfernt` (fsync) und `rmdir`. Jeder andere Rest
laesst den Ordner stehen (`ordner_bleibt`, kein Halt). Der Steuerordner und die Sonderorte sind ausgeschlossen.

Ablauf von `anwenden` (ein Befehl fuer den Nutzer): Vorschlag streng pruefen → Freigabe und Bindung → Abgleich offener
Absichten (`nachtragen`, Befund 2) → Pruefung je Vorschlagsart (`PRUEFUNGEN_VOR_ANWENDEN`) → neues Inventar und
Nachtragen (Unlesbares im Umfang → Abbruch) → nur mit `--sicherung`: Vollsicherung fuer den Umfang pruefen und Marke
(03-05j S-3; ohne Schalter wird keine Marke gelesen) → Journal in `lokal/umzug/` → je Gruppe Nachweis, vollstaendige
Pruefung, Sicherung je Operation (`sichere_operation`: Nachweis der Bewegung, Original vor jeder Inhaltsaenderung
nach `originale/`) und Ausfuehrung (eine Gruppe ist eine Operation, Befund 1) → Soll-Pruefung → `pruefen` →
Ereignisse `gruppe` (mit Nachweis `sicherung`) und Nachtragen. Exit: 0 gut, 1 Soll-Abweichung oder fehlender Inhalt,
2 Abbruch, 4 Gruppe ausgelassen (auch `nachweis_fehlt`, `original_nicht_gesichert`) oder zurueckgerollt.
Bildschirm nur Zahlen.
"""

from __future__ import annotations

import hashlib
import json
import os
import posixpath
import re
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_sicherung as asi
import ablage_umzug as um
import lokal_aufbereiten as auf

Abbruch = af.Abbruch
SCHEMA_VORSCHLAG = "ablage-vorschlag-v2"
VORSCHLAEGE = "vorschlaege"
ERZEUGT = "erzeugt"             # unveraenderliche Kopien erzeugter Inhalte (Befund 11)
BAU = "bau"                     # Baukopien je Gruppe, von hier aus wird veroeffentlicht (Befund 10)
ORIGINALE = "originale"         # Originale vor jeder Inhaltsaenderung, `<sha256>.pdf` (Bild: `.jpg` …), 0400 (05j, 05r)
NACHWEIS = ("exemplar", "alt", "sha256", "groesse")     # Pflichtfelder einer Bewegung (S-1)
# Alle Arten stehen hier fest (Plan 03-05a); kein Modul erweitert sie zur Laufzeit (T-03-48).
# `doppelt_bytegleich` (03-05e L-8): bytegleiche Duplikate gehen ohne Schalter ins Archiv, mit eigener Pruefung in
# `pruefe_gruppe`; die Vorschlagsart `doppelte` (inhaltsgleiche ins Archiv, 03-02d) wird seit 03-05o abgewiesen,
# alte Journale mit `doppelt_inhalt` bleiben umkehrbar.
# `zurueck` (03-05i): Rueckbewegungen der Ruecksetz-Engine (`ablage_zurueck`), je urspruenglicher Gruppe eine
# Rueckgruppe; ersetzt die Gruppenart `verbessern_zurueck` aus 03-02g (alte Journale bleiben ueber `um.zurueck`
# umkehrbar).
# `doppelt_lokal` (03-05o O-2): die zweite Kopie eines inhaltsgleichen Duplikats verlaesst die Wurzel und liegt
# 30 Tage im Arbeitsbereich (`doppelt-lokal/<sha256>.pdf`); eine Gruppe = genau ein Schritt `auslagern`.
ARTEN_VORSCHLAG = ("benennen", "neu-einlesen", "doppelte", "einordnen", "verbessern", "doppelt_bytegleich",
                   "pruefen",     # Nutzer-Korrektur aus `pruefen-ui`
                   "zurueck",
                   "umwandeln",   # 03-05r: Bild → PDF (ablage_umwandeln)
                   "doppelt_lokal",
                   "jahresordner")   # 03-05v: Rueckbau der Jahresordner (ablage_durchlauf)
ARTEN_GRUPPE = ("umbenennen", "sonderordner", "einordnen", "doppelt_inhalt", "verbessern", "ablegen",
                "doppelt_bytegleich", "zurueck", "umwandeln", "doppelt_lokal",
                "jahresordner_aufloesen")    # 03-05v: ein Jahresordner, mit `ordner_weg`
# Gruppenarten, die immer den Inhalt aendern: das Original wird vorher nach `originale/` kopiert (05j, 05r)
ARTEN_INHALT = ("verbessern", "umwandeln")


def original_datei(sha: str, alt: str | None = None) -> str:
    """`originale/<sha256>.pdf`; ein umgewandeltes Bild behaelt seine Endung (`<sha256>.jpg`, 03-05r)."""
    endung = Path(alt).suffix.lower() if alt else ""
    return f"{ORIGINALE}/{sha}{endung if endung in BILD_ENDUNGEN else '.pdf'}"


BILD_ENDUNGEN = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic")
OPS = ("verschiebe", "veroeffentliche", "auslagern")
LOKAL = "doppelt-lokal"         # Ordner der ausgelagerten Kopien im Arbeitsbereich (03-05o), nie gesichert (S-4)
FINDER_REST = ".DS_Store"       # einzige Datei, die der Rueckbau loescht (Hauptsitzung 2026-11-30)
_JAHR = re.compile(r"(19|20)\d\d")
_LOKAL_NAME = re.compile(r"doppelt-lokal/[0-9a-f]{64}\.pdf")
# Je Vorschlagsart eine Pruefung vor dem Anwenden (vorschlag, bereich, umzug, trotzdem, melde); 03-02c2 und 03-02d
# tragen ein. Sie laeuft vor jedem Inventar, jeder Sicherungspruefung und jedem Journal.
PRUEFUNGEN_VOR_ANWENDEN: dict[str, Callable[..., None]] = {}
# Kennzahl statt Stichprobe (E-01, Review D Befund 14): Halt, wenn der Anteil «sicher» mehr als SICHER_ABFALL_MAX
# unter dem Mittel vollstaendiger, vergleichbarer frueherer Laeufe liegt. 15 Prozentpunkte: Vorschlag dieses Plans,
# vom Nutzer zu bestaetigen.
SICHER_ABFALL_MAX = 0.15
VERGLEICH_MIN = 2


class Halt(Exception):
    """Anomalie der Kennzahl: nichts wird angewendet (Exit 5). Die Quote ist Anomalieanzeige, kein Qualitaetsbeweis."""


def anteil_sicher(zahlen: dict[str, Any]) -> float | None:
    nenner = sum(int(zahlen.get(k) or 0) for k in ("sicher", "unsicher", "nicht_erkannt", "unklar"))
    return int(zahlen.get("sicher") or 0) / nenner if nenner else None


def pruefe_kennzahl(v: dict[str, Any], bereich: Path, umzug: Path, trotzdem: bool,
                    melde: Callable[[str], None] = print) -> None:
    """Vergleichsbasis: fruehere `anwenden`-Laeufe der Art benennen mit gleichem Codestand und Modell, vollstaendig,
    nicht zurueckgenommen, nicht mit --trotzdem; mindestens VERGLEICH_MIN. Ohne Basis kein Halt.
    """
    neu = anteil_sicher(v.get("kennzahl") or {})
    zurueck = um._zurueckgenommen(Path(umzug)) if Path(umzug).is_dir() else set()
    basis = []
    for e in ae.lies(bereich)[0]:
        d = e["daten"]
        if e["art"] != "kennzahl" or d.get("art") != "anwenden" or d.get("vorschlag_art") != v["art"]:
            continue
        if d.get("codestand") != v["codestand"] or d.get("modell") != v["modell"] or d.get("vollstaendig") is not True \
                or d.get("trotzdem") or d.get("journal") in zurueck:
            continue
        wert = anteil_sicher(d.get("zahlen") or {})
        if wert is not None:
            basis.append(wert)
    if neu is None or len(basis) < VERGLEICH_MIN:
        melde("Kennzahl: keine Vergleichsbasis")
        return
    mittel = sum(basis) / len(basis)
    if neu < mittel - SICHER_ABFALL_MAX:
        text = (f"Anomalie: Anteil sicher {neu:.2f} liegt mehr als {SICHER_ABFALL_MAX:.2f} unter dem Mittel "
                f"{mittel:.2f} aus {len(basis)} vergleichbaren Laeufen")
        if not trotzdem:
            raise Halt(text + "; nichts angewendet (--trotzdem uebergeht den Halt).")
        melde(text + "; mit --trotzdem angewendet.")
    else:
        melde(f"Kennzahl: Anteil sicher {neu:.2f}, Mittel {mittel:.2f} aus {len(basis)} Laeufen")


PRUEFUNGEN_VOR_ANWENDEN["benennen"] = pruefe_kennzahl


def pruefe_doppelte(v: dict[str, Any], bereich: Path, umzug: Path, trotzdem: bool,
                    melde: Callable[[str], None] = print) -> None:
    """Der alte Weg inhaltsgleicher Exemplare ins Archiv (03-02d) ist abgeloest (03-05o): ein solcher Vorschlag wird
    immer abgewiesen, auch mit `--trotzdem`; `durchlauf` raeumt sie lokal weg (Gruppe `doppelt_lokal`)."""
    raise Abbruch("Vorschlagsart doppelte entfaellt; inhaltsgleiche Duplikate raeumt `durchlauf` lokal weg.")


PRUEFUNGEN_VOR_ANWENDEN["doppelte"] = pruefe_doppelte


def pruefe_jahresordner(v: dict[str, Any], bereich: Path, umzug: Path, trotzdem: bool,
                        melde: Callable[[str], None] = print) -> None:
    """03-05v: der Rueckbau beruehrt nie den Steuerordner, das Archiv oder die Nacharbeit (auch mit `--trotzdem`)."""
    import ablage_benennen as ab            # hier: ablage_benennen importiert dieses Modul

    gesperrt = {um.nfc(o) for o in ab.sonderorte(umzug)}
    for g in v["gruppen"]:
        pfade = [*g.get("ordner_weg", []), *(p for s in g["schritte"] for p in (s.get("alt"), s["neu"]) if p)]
        if any(um.nfc(p).split("/", 1)[0] in gesperrt for p in pfade):
            raise Abbruch("der Rueckbau der Jahresordner beruehrt den Steuerordner oder einen Sonderort nicht.")


PRUEFUNGEN_VOR_ANWENDEN["jahresordner"] = pruefe_jahresordner

_HEX = re.compile(r"[0-9a-f]+")


# --- Vorschlag -----------------------------------------------------------------------------------------------------

class _Fremd(ValueError):
    pass


def _pruefe(bedingung: bool) -> None:
    if not bedingung:
        raise _Fremd


def _hex(wert: Any, laenge: int) -> bool:
    return isinstance(wert, str) and len(wert) == laenge and bool(_HEX.fullmatch(wert))


def _rel(wert: Any) -> None:
    try:
        um._teile(wert)
    except um.Abgewiesen:
        raise _Fremd from None


def pruefe_vorschlag(v: Any, bereich: Path | None = None) -> None:
    """Strenge Pruefung aller Felder; Abbruch bei jeder Abweichung (Pfade ohne `..`, nie absolut)."""
    try:
        _pruefe(isinstance(v, dict) and v.get("schema") == SCHEMA_VORSCHLAG and v.get("art") in ARTEN_VORSCHLAG)
        _pruefe(isinstance(v.get("wurzel"), str) and os.path.isabs(v["wurzel"]) and _hex(v.get("wurzel_id"), 16))
        _pruefe(bereich is None or v["wurzel_id"] == Path(bereich).name)
        _pruefe(isinstance(v.get("umfang"), list) and all(isinstance(o, str) and o for o in v["umfang"]))
        for o in v["umfang"]:
            _rel(o)
        _pruefe(isinstance(v.get("codestand"), str) and isinstance(v.get("modell"), str))
        _pruefe(isinstance(v.get("erstellt_ns"), int))
        _pruefe(v.get("inventar_ereignis") is None or isinstance(v["inventar_ereignis"], str))
        _pruefe(v.get("kennzahl") is None or isinstance(v["kennzahl"], dict))
        _pruefe(isinstance(v.get("gruppen"), list) and v["gruppen"])
        kennungen = set()
        for g in v["gruppen"]:
            _pruefe(isinstance(g, dict) and _hex(g.get("id"), 32) and g["id"] not in kennungen)
            kennungen.add(g["id"])
            _pruefe(g.get("art") in ARTEN_GRUPPE)
            _pruefe((g["art"] == "jahresordner_aufloesen") == (v["art"] == "jahresordner"))
            if "ordner_weg" in g or g["art"] == "jahresordner_aufloesen":
                _pruefe_ordner_weg(g)
            b = g.get("behalten")
            if b is not None:
                _pruefe(isinstance(b, dict) and isinstance(b.get("exemplar"), str) and _hex(b.get("sha256"), 64))
                _rel(b.get("pfad"))
            _pruefe(isinstance(g.get("schritte"), list) and g["schritte"])
            for s in g["schritte"]:
                _pruefe(isinstance(s, dict) and s.get("op") in OPS)
                _pruefe(isinstance(s.get("grund"), str) and isinstance(s.get("zusatz", {}), dict))
                _rel(s.get("neu"))
                _pruefe((s["op"] == "auslagern") == (g["art"] == "doppelt_lokal"))
                if s["op"] == "auslagern":
                    # Ziel relativ zum Arbeitsbereich, genau `doppelt-lokal/<sha256>.pdf` (03-05o O-2)
                    _pruefe(_hex(s.get("sha256"), 64) and s.get("neu") == f"{LOKAL}/{s['sha256']}.pdf"
                            and bool(_LOKAL_NAME.fullmatch(s["neu"])))
                    _pruefe(isinstance(s.get("exemplar"), str) and isinstance(s.get("groesse"), int))
                    _pruefe(len(g["schritte"]) == 1 and isinstance(g.get("behalten"), dict))
                    _rel(s.get("alt"))
                elif s["op"] == "verschiebe":
                    # Ein fehlender Nachweis (sha256, Groesse) laesst nur die Gruppe aus (03-05j S-1, `nachweis_fehlt`).
                    _pruefe(s.get("sha256") is None or _hex(s["sha256"], 64))
                    _pruefe(isinstance(s.get("exemplar"), str) and isinstance(s.get("groesse", 0), (int, type(None))))
                    _rel(s.get("alt"))
                else:
                    _pruefe(_hex(s.get("sha256"), 64))
                    _rel(s.get("quelle"))
            _pruefe(isinstance(g.get("soll"), list) and isinstance(g.get("nicht_mehr"), list))
            for z in g["soll"]:
                _pruefe(isinstance(z, dict) and _hex(z.get("sha256"), 64))
                _rel(z.get("pfad"))
            for z in g["nicht_mehr"]:
                _pruefe(isinstance(z, dict))
                _rel(z.get("pfad"))
    except (_Fremd, KeyError, TypeError, AttributeError):
        raise Abbruch("der Vorschlag ist unlesbar oder fremd.") from None


def _pruefe_ordner_weg(g: dict[str, Any]) -> None:
    """03-05v: `ordner_weg` nur bei `jahresordner_aufloesen`, genau ein Ordner `<T>/<A>/<JJJJ>`, Elternordner aller
    Schritte; jeder Schritt ein `verschiebe` nach `<T>/<A>/`."""
    weg = g.get("ordner_weg")
    _pruefe(g["art"] == "jahresordner_aufloesen" and isinstance(weg, list) and len(weg) == 1
            and isinstance(weg[0], str))
    _rel(weg[0])
    teile = um.nfc(weg[0]).split("/")
    _pruefe(len(teile) == 3 and bool(_JAHR.fullmatch(teile[2])) and not teile[1].startswith(("_", ".")))
    for s in g["schritte"]:
        _pruefe(s.get("op") == "verschiebe" and isinstance(s.get("alt"), str) and isinstance(s.get("neu"), str))
        _pruefe(posixpath.dirname(um.nfc(s["alt"])) == um.nfc(weg[0])
                and posixpath.dirname(um.nfc(s["neu"])) == "/".join(teile[:2]))


def lade_vorschlag(datei: Path | str, bereich: Path | None = None) -> dict[str, Any]:
    try:
        v = json.loads(Path(datei).read_text(encoding="ascii"))
    except (OSError, ValueError, UnicodeDecodeError):
        raise Abbruch("der Vorschlag ist unlesbar oder fremd.") from None
    pruefe_vorschlag(v, bereich)
    return v


def gruppen_aus(bereich: Path, datei: str, ids: set[str]) -> tuple[str, dict[str, Any] | None, list[dict[str, Any]]]:
    """(Art, Kennzahl, Gruppen mit diesen IDs) eines Vorschlags in `vorschlaege/`, geprueft wie beim Anwenden.

    03-05m: `durchlauf` fasst so in Stufe 7 die anstehenden Gruppen `ablegen` der Entscheidung mit den Gruppen
    `verbessern` zu einem Vorschlag zusammen; die Gruppen gehen unveraendert weiter, keine Felder werden gelesen."""
    v = lade_vorschlag(Path(bereich) / VORSCHLAEGE / datei, bereich)
    return v["art"], v.get("kennzahl"), [g for g in v["gruppen"] if g["id"] in ids]


def schreibe_vorschlag(bereich: Path, daten: dict[str, Any]) -> Path:
    """Atomar in `vorschlaege/`, danach 0400 und als Ereignis `vorschlag` mit sha256 festgehalten."""
    bereich = Path(bereich)
    pruefe_vorschlag(daten, bereich)
    ordner = bereich / VORSCHLAEGE
    if not ordner.is_dir():
        af.lege_arbeitsordner_an(ordner)
    roh = json.dumps(daten, ensure_ascii=True, indent=1).encode("ascii")
    ziel = ordner / f"vorschlag-{time.time_ns()}.json"
    auf._schreibe(ziel, roh)
    os.chmod(ziel, 0o400)
    with ae.Schreiber(bereich, bereich.name, "vorschlag", modell=daten.get("modell", "")) as s:
        s.schreibe("vorschlag", {"datei": ziel.name, "sha256": hashlib.sha256(roh).hexdigest(), "art": daten["art"],
                                 "gruppen": len(daten["gruppen"])})
    return ziel


# --- Gruppen -------------------------------------------------------------------------------------------------------

class _Gescheitert(Exception):
    def __init__(self, grund: str) -> None:
        super().__init__(grund)
        self.grund = grund


def _geraet(pfad: Path) -> int:
    """st_dev des Pfads oder seines naechsten vorhandenen Elternordners (Tests ersetzen die Funktion)."""
    pfad = Path(pfad)
    while not os.path.lexists(pfad) and pfad != pfad.parent:
        pfad = pfad.parent
    return os.stat(pfad).st_dev


def _ergebnisdatei(bereich: Path, rel: str) -> Path:
    pfad = Path(bereich).joinpath(*um._teile(rel))
    if pfad.is_symlink() or any(p.is_symlink() for p in pfad.parents if Path(bereich) in p.parents):
        raise um.Abgewiesen
    return pfad


def pruefe_gruppe(g: dict[str, Any], wurzel: Path, bereich: Path, sicht: ae.Sicht) -> str | None:
    """Alle Quellen, Ergebnisse, das behaltene Exemplar und alle Ziele vor dem ersten Schritt; None heisst: geht.

    `doppelt_bytegleich` (03-05e L-8): nur Verschiebungen, und jede mit derselben sha256 wie das behaltene Exemplar,
    das unveraendert an seinem Ort liegen muss (sonst `nicht_bytegleich` bzw. `behalten_veraendert`).
    """
    frei: set[str] = set()
    try:
        b = g.get("behalten")
        if g["art"] == "doppelt_bytegleich" and (
                b is None or any(s["op"] != "verschiebe" or s["sha256"] != b["sha256"] for s in g["schritte"])):
            return "nicht_bytegleich"
        if b is not None:
            x = sicht.x.get(b["exemplar"])
            if x is None or x["fehlt"] or x["konflikt"] or um.nfc(x["pfad"]) != um.nfc(b["pfad"]) \
                    or x["sha256"] != b["sha256"] \
                    or not um._liegt_unveraendert(um._innen(wurzel, b["pfad"]), b["sha256"], None, False):
                return "behalten_veraendert"
        for s in g["schritte"]:
            if s["op"] == "auslagern":
                return _pruefe_auslagern(s, wurzel, bereich, sicht)
            if s["op"] == "veroeffentliche":
                quelle = _ergebnisdatei(bereich, s["quelle"])
                if not quelle.is_file():
                    return "ergebnis_fehlt"
                if um.inhalt_sha(quelle, False) != s["sha256"]:
                    return "ergebnis_veraendert"
                if _geraet(bereich) != _geraet(um._innen(wurzel, s["neu"]).parent):
                    return "anderes_volume"
            if s["op"] == "verschiebe":
                x = sicht.x.get(s["exemplar"])
                if x is None or x["fehlt"]:
                    return "quelle_veraendert"
                if x["konflikt"]:
                    return "konflikt"
                if um.nfc(x["pfad"]) != um.nfc(s["alt"]) or x["sha256"] != s["sha256"]:
                    return "quelle_veraendert"
                if not um._liegt_unveraendert(um._innen(wurzel, s["alt"]), s["sha256"], s["groesse"], False):
                    return "quelle_veraendert"
            ziel = um._innen(wurzel, s["neu"])
            if um.nfc(s["neu"]) not in frei:
                ausser = None
                if s["op"] == "verschiebe" and nur_schreibweise(s["alt"], s["neu"]):
                    ausser = os.lstat(um._innen(wurzel, s["alt"])).st_ino      # dieselbe Datei, andere Schreibweise
                elif os.path.lexists(ziel):
                    return "ziel_belegt"
                if um.belegt_ohne_fall(ziel.parent, ziel.name, ausser_ino=ausser):
                    return "ziel_belegt"
            if s["op"] == "verschiebe":
                frei.add(um.nfc(s["alt"]))
    except um.Abgewiesen:
        return "pfad_abgewiesen"
    return None


def _pruefe_auslagern(s: dict[str, Any], wurzel: Path, bereich: Path, sicht: ae.Sicht) -> str | None:
    """Quelle unveraendert an ihrem Ort, kein Platzhalter (eine Kopie liest den Inhalt); eine lokale Kopie unter
    demselben Namen muss dieselben Bytes haben (z. B. nach einem Abbruch zwischen Kopie und Entfernen)."""
    x = sicht.x.get(s["exemplar"])
    if x is None or x["fehlt"]:
        return "quelle_veraendert"
    if x["konflikt"]:
        return "konflikt"
    if um.nfc(x["pfad"]) != um.nfc(s["alt"]) or x["sha256"] != s["sha256"]:
        return "quelle_veraendert"
    quelle = um._innen(wurzel, s["alt"])
    if os.path.lexists(quelle) and um.ist_platzhalter(os.lstat(quelle)):
        return "platzhalter"
    if not um._liegt_unveraendert(quelle, s["sha256"], s["groesse"], False):
        return "quelle_veraendert"
    ziel = _ergebnisdatei(bereich, s["neu"])
    if os.path.lexists(ziel) and (ziel.is_symlink() or not ziel.is_file()
                                  or um.inhalt_sha(ziel, False) != s["sha256"]):
        return "ziel_belegt"
    return None


def _auslagern(s: dict[str, Any], wurzel: Path, bereich: Path, journal: um.Journal, zusatz: dict[str, Any],
               ino: int | None) -> str:
    """Zweite Kopie aus der Wurzel in den Arbeitsbereich (03-05o O-2): Journalzeile (fsync) vor dem Schritt, Kopie
    exklusiv (0400, fsync, sha256 neu gelesen), erst dann die Datei unter der Wurzel entfernen, Ordner-fsync.
    Nie Ueberschreiben; stimmt die Kopie nicht, bleibt die Datei unter der Wurzel (`nicht_verschoben`)."""
    import ablage_doppelte as ad

    try:
        quelle = um._innen(wurzel, s["alt"])
        st = os.lstat(quelle)
    except (um.Abgewiesen, OSError):
        return "fehlt"
    if not os.path.isfile(quelle) or os.path.islink(quelle) or um.ist_platzhalter(st) \
            or (ino is not None and st.st_ino != ino) or um.inhalt_sha(quelle, False) != s["sha256"]:
        return "geaendert"
    ziel = ad.lokal_ordner(bereich) / Path(s["neu"]).name
    journal.schreibe(um._zusatz_zeile(zusatz, {"art": "auslagern", "zeit": um._jetzt(), "grund": s["grund"],
                                               "alt": s["alt"], "neu": s["neu"], "sha256": s["sha256"],
                                               "groesse": st.st_size}))
    try:
        _kopiere(quelle, ziel, s["sha256"], 0o400)
        st_neu = os.lstat(quelle)
        if (st_neu.st_ino, st_neu.st_size, st_neu.st_mtime_ns) != (st.st_ino, st.st_size, st.st_mtime_ns):
            raise Abbruch("die Quelle hat sich waehrend des Auslagerns geaendert.")
    except (Abbruch, OSError):
        journal.schreibe({"art": "nicht_verschoben", "zeit": um._jetzt(), "neu": s["neu"]})
        return "kopie_falsch"
    os.unlink(quelle)
    um._sync_ordner(quelle.parent)
    journal.schreibe({"art": "erledigt", "zeit": um._jetzt(), "neu": s["neu"]})
    return "verschoben"


def nachweis_fehlt(g: dict[str, Any]) -> str | None:
    """S-1: jede Bewegung nennt Exemplar, alten Ort, sha256 und Groesse; sonst wird die Gruppe ausgelassen."""
    for s in g["schritte"]:
        if s["op"] in ("verschiebe", "auslagern") and any(s.get(k) in (None, "") for k in NACHWEIS):
            return "nachweis_fehlt"
    return None


def _sichere_original(quelle: Path, ziel: Path, sha: str) -> None:
    """Vollstaendige, unveraenderliche Kopie (0400) unter `originale/<sha256>.pdf`.

    Erst gelesen und geprueft, dann ueber eine temporaere Datei (fsync) exklusiv verlinkt: unter dem Namen der
    sha256 liegt nie eine halbe oder fremde Datei. Liegt die Kopie schon da, wird sie geprueft, nicht ersetzt.
    """
    if not ziel.parent.is_dir():
        af.lege_arbeitsordner_an(ziel.parent)
    if not os.path.lexists(ziel):
        daten = Path(quelle).read_bytes()
        if hashlib.sha256(daten).hexdigest() != sha:
            raise Abbruch("das Original hat nicht mehr die erwarteten Bytes.")
        temp = ziel.parent / f".neu-{os.urandom(8).hex()}"
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            ansicht = memoryview(daten)
            while ansicht:
                ansicht = ansicht[os.write(fd, ansicht):]
            um._sync(fd)
        finally:
            os.close(fd)
        os.chmod(temp, 0o400)
        try:
            um.verschiebe_ohne_ueberschreiben(temp, ziel)      # exklusiv; ein gleichzeitiger Lauf: gleiche Bytes
        except FileExistsError:
            os.unlink(temp)
    if ziel.is_symlink() or not ziel.is_file() or um.inhalt_sha(ziel, False) != sha:
        raise Abbruch("eine Originalkopie im Arbeitsbereich stimmt nicht.")


def sichere_operation(g: dict[str, Any], wurzel: Path, bereich: Path, sicht: ae.Sicht) -> dict[str, Any] | str:
    """Sicherung je Operation (03-SOLL 8, B26), vor dem ersten Schritt der Gruppe; Rueckgabe Nachweis oder Grund.

    Bewegung (S-1): Identitaet, alter Ort, sha256, Groesse und Dateinummer je Schritt; dieselben Angaben stehen in
    der Journalzeile, die vor dem Schritt mit fsync geschrieben wird. Inhaltsaenderung (S-2): eine Veroeffentlichung
    an einen Pfad, an dem vorher ein Exemplar lag (es wird in derselben Gruppe weggeschoben), oder jede Gruppe der
    Art `verbessern`: das Original wird vorher vollstaendig nach `originale/<sha256>.pdf` kopiert und geprueft.
    Ein Platzhalter (nur online) hat keinen lokalen Inhalt; ohne Kopie keine Aenderung (`original_nicht_gesichert`).

    Spaeter ohne Umbau (Hinweis der Hauptsitzung, 2026-11-29): Die Aufbereitung nach «sichtbar gleich oder besser»
    (05k/05q/05r) ist eine Inhaltsaenderung und bekommt hier ihr Original. Inhaltsgleiche Duplikate (05o) legen ihre
    zweite Kopie nicht nach `originale/` (dort bleibt alles), sondern nach `doppelt-lokal/` (nach 30 Tagen entfernt);
    hier nur der Nachweis der Bewegung, ein Platzhalter wird nie ausgelagert.
    """
    grund = nachweis_fehlt(g)
    if grund is not None:
        return grund
    schritte, originale = [], []
    ziele = {um.nfc(s["neu"]) for s in g["schritte"] if s["op"] == "veroeffentliche"}
    try:
        for s in g["schritte"]:
            if s["op"] not in ("verschiebe", "auslagern"):
                continue
            quelle = um._innen(wurzel, s["alt"])
            st = os.lstat(quelle)
            einheit = um._einheit(s["alt"], quelle, st)
            if s["op"] == "auslagern" and (einheit.platzhalter or einheit.paket):
                return "original_nicht_gesichert"          # eine Kopie muesste den Inhalt lesen (03-05o)
            inhalt = g["art"] in ARTEN_INHALT or um.nfc(s["alt"]) in ziele
            if einheit.platzhalter and not inhalt:
                # Bewegung ohne Lesen (SOLL 8): Groesse und Dateinummer wie im Inventar, sonst eine andere Datei.
                x = sicht.x.get(s["exemplar"]) or {}
                if einheit.groesse != s["groesse"] or (x.get("ino") is not None and st.st_ino != x["ino"]):
                    return "platzhalter_veraendert"
            schritte.append({"exemplar": s["exemplar"], "alt": s["alt"], "sha256": s["sha256"],
                             "groesse": s["groesse"], "ino": st.st_ino})
            if not inhalt:
                continue
            if einheit.platzhalter or einheit.paket:
                return "original_nicht_gesichert"
            datei = original_datei(s["sha256"], s["alt"])
            _sichere_original(quelle, Path(bereich) / datei, s["sha256"])
            originale.append({"exemplar": s["exemplar"], "sha256": s["sha256"], "datei": datei})
    except (um.Abgewiesen, Abbruch, OSError):
        return "original_nicht_gesichert" if ziele or g["art"] in ARTEN_INHALT else "nachweis_fehlt"
    if g["art"] in ARTEN_INHALT and not originale:
        return "original_nicht_gesichert"
    nachweis: dict[str, Any] = {"art": "original" if originale else "bewegung", "schritte": schritte}
    if originale:
        nachweis.update(sha256=originale[0]["sha256"], datei=originale[0]["datei"], originale=originale)
    return nachweis


def _kopiere(quelle: Path, ziel: Path, sha: str, modus: int) -> None:
    """Exklusiv (O_EXCL), 0600, fsync, danach sha256 neu geprueft; liegt das Ziel schon da, wird es nur geprueft."""
    if not ziel.parent.is_dir():
        af.lege_arbeitsordner_an(ziel.parent)
    if not os.path.lexists(ziel):
        daten = Path(quelle).read_bytes()
        fd = os.open(ziel, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            ansicht = memoryview(daten)
            while ansicht:
                ansicht = ansicht[os.write(fd, ansicht):]
            um._sync(fd)
        finally:
            os.close(fd)
        os.chmod(ziel, modus)
    if ziel.is_symlink() or um.inhalt_sha(ziel, False) != sha:
        raise Abbruch("eine Kopie im Arbeitsbereich stimmt nicht.")


def _bereite_vor(g: dict[str, Any], bereich: Path) -> dict[int, tuple[Path, str]]:
    """Je Veroeffentlichung: unveraenderliche Kopie `erzeugt/<sha256>.pdf` (0400) und Baukopie `bau/<gruppe>/`."""
    bau: dict[int, tuple[Path, str]] = {}
    for nr, s in enumerate(g["schritte"]):
        if s["op"] != "veroeffentliche":
            continue
        quelle = _ergebnisdatei(bereich, s["quelle"])
        erzeugt = Path(bereich) / ERZEUGT / f"{s['sha256']}.pdf"
        _kopiere(quelle, erzeugt, s["sha256"], 0o400)
        ziel = Path(bereich) / BAU / g["id"] / f"{nr}-{os.path.basename(s['neu'])}"
        _kopiere(erzeugt, ziel, s["sha256"], 0o600)
        bau[nr] = (ziel, f"{ERZEUGT}/{s['sha256']}.pdf")
    return bau


def nur_schreibweise(alt: str, neu: str) -> bool:
    """Gleicher Ordner, Name nur in Gross-/Kleinschreibung oder Unicode-Form verschieden."""
    a_ordner, _, a_name = alt.rpartition("/")
    n_ordner, _, n_name = neu.rpartition("/")
    return um.nfc(a_ordner) == um.nfc(n_ordner) and um.nfc(a_name).casefold() == um.nfc(n_name).casefold() \
        and alt != neu


def _teilschritte(s: dict[str, Any]) -> list[tuple[str, str, str]]:
    """(alt, neu, grund) je Umbenennen; nur die Schreibweise: zwei Schritte ueber einen Zwischennamen."""
    if not nur_schreibweise(s["alt"], s["neu"]):
        return [(s["alt"], s["neu"], s["grund"])]
    ordner = s["alt"].rpartition("/")[0]
    zwischen = f"{ordner + '/' if ordner else ''}{um.ZWISCHEN}{os.urandom(8).hex()}"
    return [(s["alt"], zwischen, "fall"), (zwischen, s["neu"], "fall")]


def _fuehre_gruppe_aus(g: dict[str, Any], wurzel: Path, bereich: Path, journal: um.Journal,
                       verschieben: Callable[[Path, Path], None], nachweis: dict[str, Any] | None = None) -> str:
    """Alle Schritte in Reihenfolge; scheitert einer, werden die erledigten sofort im selben Journal zurueckgenommen.

    `nachweis` (03-05j): die Dateinummer je Bewegung kommt in die Journalzeile (fsync vor dem Schritt).
    """
    inos = {(n["exemplar"], n["alt"]): n["ino"] for n in (nachweis or {}).get("schritte", [])}
    bau = _bereite_vor(g, bereich)
    erledigt: list[tuple[Any, ...]] = []
    try:
        for nr, s in enumerate(g["schritte"]):
            zusatz = {**s.get("zusatz", {}), "gruppe": g["id"]}
            if s["op"] == "auslagern":
                ino = inos.get((s["exemplar"], s["alt"]))
                ergebnis = _auslagern(s, wurzel, bereich, journal, {**zusatz, "exemplar": s["exemplar"]}, ino)
                if ergebnis != "verschoben":
                    raise _Gescheitert(ergebnis)
                erledigt.append(("auslagern",))
                continue
            if s["op"] == "veroeffentliche":
                ergebnis = um._veroeffentliche(wurzel, bau[nr][0], s["neu"], s["sha256"], journal, verschieben,
                                               grund=s["grund"], zusatz={**zusatz, "erzeugt": bau[nr][1]})
                if ergebnis != "verschoben":
                    raise _Gescheitert(ergebnis)
                erledigt.append(("veroeffentliche", s["neu"], bau[nr][0], s["sha256"]))
                continue
            for alt, neu, grund in _teilschritte(s):
                ino = inos.get((s["exemplar"], s["alt"]))
                ergebnis = um._bewege(wurzel, alt, neu, s["sha256"], journal, verschieben, grund=grund,
                                      groesse=s["groesse"], platzhalter_erlaubt=True, ino=ino,
                                      zusatz={**zusatz, "exemplar": s["exemplar"],
                                              **({"ino": ino} if ino is not None else {})})
                if ergebnis != "verschoben":
                    raise _Gescheitert(ergebnis)
                erledigt.append(("verschiebe", alt, neu, s["sha256"], s["groesse"], s["exemplar"]))
    except (_Gescheitert, OSError):
        return _rolle_zurueck(g, wurzel, journal, verschieben, erledigt)
    return "angewendet"


def _rolle_zurueck(g: dict[str, Any], wurzel: Path, journal: um.Journal, verschieben: Callable[[Path, Path], None],
                   erledigt: list[tuple[Any, ...]]) -> str:
    zusatz = {"gruppe": g["id"]}
    try:
        for schritt in reversed(erledigt):
            if schritt[0] == "auslagern":
                return "halb"                        # nie: eine Gruppe `doppelt_lokal` hat genau einen Schritt
            if schritt[0] == "verschiebe":
                _op, alt, neu, sha, groesse, exemplar = schritt
                ergebnis = um._bewege(wurzel, neu, alt, sha, journal, verschieben, grund="zurueck_gruppe",
                                      groesse=groesse, platzhalter_erlaubt=True,
                                      zusatz={**zusatz, "exemplar": exemplar})
            else:
                _op, neu, bau, sha = schritt
                ergebnis = um._lege_zurueck(wurzel, neu, bau, sha, journal, verschieben, zusatz)
            if ergebnis != "verschoben":
                return "halb"
    except OSError:
        return "halb"
    journal.schreibe({"art": "gruppe_zurueckgerollt", "zeit": um._jetzt(), "gruppe": g["id"]})
    return "zurueckgerollt"


def entferne_ordner(g: dict[str, Any], wurzel: Path, journal: um.Journal) -> Counter:
    """03-05v: nach einer angewendeten Gruppe `jahresordner_aufloesen` ihren leer gewordenen Ordner entfernen.

    Liegt nur noch `.DS_Store` darin, wird sie mit Journalzeile `finder_rest` (fsync davor) entfernt; dann Zeile
    `ordner_entfernt` und `rmdir`. Jeder andere Eintrag, eine Verknuepfung oder ein Fehler laesst den Ordner stehen
    (`ordner_bleibt`); nie ein Halt, nie etwas anderes geloescht."""
    zahlen: Counter = Counter()
    for rel in g.get("ordner_weg") or []:
        try:
            ordner = um._innen(wurzel, rel)
            if ordner.is_symlink() or not ordner.is_dir():
                raise um.Abgewiesen
            namen = {um.nfc(n) for n in os.listdir(ordner)}
            rest = ordner / FINDER_REST
            if namen - {FINDER_REST} or (namen and not (rest.is_file() and not rest.is_symlink())):
                zahlen["ordner_bleibt"] += 1
                continue
            if namen:
                journal.schreibe({"art": "finder_rest", "zeit": um._jetzt(), "pfad": f"{rel}/{FINDER_REST}",
                                  "groesse": os.lstat(rest).st_size, "gruppe": g["id"]})
                os.unlink(rest)
                zahlen["finder_rest"] += 1
            journal.schreibe({"art": "ordner_entfernt", "zeit": um._jetzt(), "pfad": rel, "gruppe": g["id"]})
            os.rmdir(ordner)
            um._sync_ordner(ordner.parent)
            zahlen["ordner_entfernt"] += 1
        except (um.Abgewiesen, OSError):
            zahlen["ordner_bleibt"] += 1
    return zahlen


def _genau_da(pfad: Path) -> bool:
    """Liegt ein Eintrag mit genau diesem Namen (NFC, mit Gross-/Kleinschreibung) im Ordner?"""
    try:
        return um.nfc(pfad.name) in {um.nfc(e) for e in os.listdir(pfad.parent)}
    except OSError:
        return False


def soll_abweichungen(g: dict[str, Any], wurzel: Path) -> int:
    """Nach der Gruppe: jedes Ziel mit erwarteter sha256 unter genau seinem Namen da, keine Quelle mehr am alten Ort."""
    abweichungen = 0
    groesse = {um.nfc(s["neu"]): s.get("groesse") for s in g["schritte"] if s["op"] == "verschiebe"}
    for z in g["soll"]:
        try:
            pfad = um._innen(wurzel, z["pfad"])
            ok = _genau_da(pfad) and pfad.is_file() and not pfad.is_symlink()
            if ok and um.ist_platzhalter(os.lstat(pfad)):       # nie lesen: Groesse der Bewegung (03-05j)
                ok = groesse.get(um.nfc(z["pfad"])) == os.lstat(pfad).st_size
            elif ok:
                ok = um.inhalt_sha(pfad, False) == z["sha256"]
        except (um.Abgewiesen, OSError):
            ok = False
        abweichungen += not ok
    for z in g["nicht_mehr"]:
        try:
            abweichungen += _genau_da(um._innen(wurzel, z["pfad"]))
        except um.Abgewiesen:
            abweichungen += 1
    return abweichungen


# --- Anwenden ------------------------------------------------------------------------------------------------------

def _unlesbar(inv: dict[str, Any], umfang: af.Umfang) -> bool:
    """Unlesbares im Umfang oder unlesbare Ordner ohne Pfad (Ort unbekannt) sperren; Platzhalter nicht (03-05j)."""
    mit_pfad = sum(1 for d in inv["dateien"] if d.get("unlesbar"))
    if int(inv.get("unlesbar") or 0) > mit_pfad:
        return True
    return any(d.get("unlesbar") for d in inv["dateien"] if umfang.enthaelt(um.nfc(d["pfad"])))


def anwenden(vorschlag_datei: Path | str, basis: Path, umzug: Path, sicherung: Path | str | None = None,
             trotzdem: bool = False, verschieben: Callable[[Path, Path], None] = um.verschiebe_ohne_ueberschreiben,
             melde: Callable[[str], None] = print, praefix: str = "journal", sichern: bool = True,
             durchlauf: str | None = None) -> Counter:
    """`praefix` des Journals: `journal` (Vorgabe) oder `zurueck` fuer die Ruecksetz-Engine (03-05i), damit der
    alte Journal-Rueckweg (`um.zurueck`) eine Ruecknahme nie selbst wieder zuruecknimmt.

    `durchlauf` (03-05m Teil 4): die ID des Durchlaufs, der anwendet; sie steht im Journalkopf, damit
    `zurueck --lauf` auch Bewegungen findet, die nach einem Halt oder Abbruch noch in keinem `kette`-Ereignis stehen.
    Ohne Durchlauf bleibt der Kopf wie bisher (kein Feld).

    `sichern` (03-05j): nach dem Journal werden die Arbeitsdaten inkrementell gesichert, auch wenn danach etwas
    scheitert; `durchlauf` schaltet es ab und sichert einmal am Ende.
    """
    if praefix not in ("journal", "zurueck"):
        raise Abbruch("unbekanntes Journal.")
    datei = Path(vorschlag_datei)
    v = lade_vorschlag(datei)
    roh = datei.read_bytes()
    wurzel = af.pruefe_wurzel(v["wurzel"])
    bereich = af.arbeitsbereich(wurzel, basis)
    if v["wurzel_id"] != bereich.name:
        raise Abbruch("der Vorschlag gehoert zu einer anderen Wurzel.")
    umzug = um._arbeit(umzug)
    um.binde_umzug(umzug, wurzel)
    ae.nachtragen(bereich, umzug, wurzel)                     # Abgleich offener Absichten zuerst (Befund 2)
    pruefung = PRUEFUNGEN_VOR_ANWENDEN.get(v["art"])
    if pruefung is not None:
        pruefung(v, bereich, umzug, trotzdem, melde)
    umfang = af.Umfang.aus(v["umfang"])
    um.inventar(wurzel, umzug, umfang=umfang)                 # nur der Umfang wird gehasht (03-05j, R7)
    ae.nachtragen(bereich, umzug, wurzel)
    inv = um.lade_inventar(umzug, wurzel)
    if _unlesbar(inv, umfang):
        raise Abbruch("im Umfang liegt Unlesbares; zuerst lesbar machen.")
    zahlen: Counter = Counter()
    zahlen["ausserhalb_platzhalter"] = sum(1 for d in inv["dateien"]
                                           if d.get("platzhalter") and not umfang.enthaelt(um.nfc(d["pfad"])))
    if sicherung is not None:                                 # Vollpruefung nur auf Wunsch (03-05j S-3)
        geprueft = um.sicherung_pruefen(wurzel, Path(sicherung), umzug, umfang, zusaetzlich=(bereich / ERZEUGT,))
        if geprueft["fehlend"] or geprueft["platzhalter"]:
            raise Abbruch(f"{geprueft['fehlend']} Inhalte des Umfangs fehlen in der Sicherung.")
        um.pruefe_marke(umzug, wurzel, umfang)

    try:
        sicht = ae.Sicht(ae.lies(bereich)[0])
        ergebnisse: dict[str, tuple[str, str]] = {}
        nachweise: dict[str, dict[str, Any]] = {}
        ordner: dict[str, Counter] = {}
        sha_vorschlag = hashlib.sha256(roh).hexdigest()
        with auf._nur_ein_lauf(umzug):
            journal = um.Journal(umzug, praefix)
            melde(f"Journal: {journal.pfad.name}")
            try:
                journal.schreibe({"art": "kopf", "schema": um.SCHEMA_JOURNAL, "wurzel": str(wurzel),
                                  "vorschlag": datei.name, "werkzeug": "ablage_anwenden", "vorschlag_art": v["art"],
                                  "vorschlag_sha256": sha_vorschlag, "codestand": ae.codestand(),
                                  "erstellt_ns": time.time_ns(), "trotzdem": trotzdem,
                                  **({"durchlauf": durchlauf} if durchlauf else {})})
                for g in v["gruppen"]:
                    grund = nachweis_fehlt(g) or pruefe_gruppe(g, wurzel, bereich, sicht)
                    nachweis = sichere_operation(g, wurzel, bereich, sicht) if grund is None else None
                    if isinstance(nachweis, str):
                        grund = nachweis
                    if grund is not None:
                        ergebnisse[g["id"]] = ("ausgelassen", grund)
                        continue
                    nachweise[g["id"]] = nachweis
                    ergebnisse[g["id"]] = (_fuehre_gruppe_aus(g, wurzel, bereich, journal, verschieben, nachweis), "")
                    if ergebnisse[g["id"]][0] == "angewendet" and g.get("ordner_weg"):     # 03-05v
                        ordner[g["id"]] = entferne_ordner(g, wurzel, journal)
                        zahlen.update(ordner[g["id"]])
            finally:
                journal.schliesse()
        for g in v["gruppen"]:
            ergebnis, grund = ergebnisse[g["id"]]
            zahlen[ergebnis] += 1
            if grund:
                zahlen[f"grund_{grund}"] += 1
            if ergebnis in ("angewendet", "halb"):
                zahlen["soll_abweichung"] += soll_abweichungen(g, wurzel)
        pruefung_danach = um.pruefen(wurzel, umzug, zusaetzlich=(Path(bereich) / LOKAL,))
        melde("Pruefen: " + um._zeile(pruefung_danach, ("inhalte", "vorhanden", "fehlend")))
        if pruefung_danach["fehlend"]:
            zahlen["fehlend"] = pruefung_danach["fehlend"]
        with ae.Schreiber(bereich, bereich.name, "anwenden", {"vorschlag": sha_vorschlag}) as s:
            for g in v["gruppen"]:
                ergebnis, grund = ergebnisse[g["id"]]
                s.schreibe("gruppe", {"vorschlag": sha_vorschlag, "gruppe": g["id"], "art": g["art"],
                                      "ergebnis": ergebnis, "grund": grund, "sicherung": nachweise.get(g["id"]),
                                      **({"ordner": dict(ordner[g["id"]])} if g["id"] in ordner else {})})
            kennzahl = dict(v.get("kennzahl") or {})
            uebersprungen = zahlen["ausgelassen"] + zahlen["zurueckgerollt"] + zahlen["halb"]
            s.schreibe("kennzahl", {
                "art": "anwenden", "vorschlag_art": v["art"], "codestand": v["codestand"], "modell": v["modell"],
                "trotzdem": trotzdem, "journal": journal.pfad.name,
                "vollstaendig": not kennzahl.get("nicht_aufbereitet") and not uebersprungen and not zahlen["fehlend"],
                "zahlen": {**kennzahl, "angewendet": zahlen["angewendet"], "uebersprungen": uebersprungen}})
        ae.nachtragen(bereich, umzug, wurzel)
        zahlen["gruppen"] = len(v["gruppen"])
    finally:
        if sichern:                                           # Arbeitsdaten inkrementell (03-05j, B09)
            zahlen["sicherung_fehler"] = asi.sichere_still(basis, umzug, wurzel, melde)["fehler"]
    return zahlen


def exitcode(zahlen: Counter) -> int:
    if zahlen["halb"] or zahlen["soll_abweichung"] or zahlen["fehlend"]:
        return 1
    if zahlen["ausgelassen"] or zahlen["zurueckgerollt"] or zahlen["sicherung_fehler"]:
        return 4
    return 0
