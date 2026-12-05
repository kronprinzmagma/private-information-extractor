"""Ereignisprotokoll der Ablage (Plan 03-02b): unveraenderliche Ereignisse als Grundlage, alles andere ist Sicht.

Grundlage und Sicht (Review D, Befund 3):

- Welche Dateien lagen wann wo? Grundlage: `inventarstand` (mit unveraenderlicher Kopie `inventare/<sha256>.json`)
  und `exemplar_*`. Sicht: Register, `aktuelle_exemplare`.
- Was wurde bewegt, umbenannt, archiviert? Grundlage: Journale in `lokal/umzug/` (Schreib-vor-Absicht), importiert
  als `exemplar_ort`, `name`, `beziehung`, `absicht`. Sicht: Register.
- Welche Stufe lief mit welchem Ergebnis? Grundlage: `stufe` aus dem Haken in `sichere_stand`. Sicht: Register;
  stand.json bleibt Arbeitsspeicher der Aufbereitung, keine Quelle der Geschichte.
- Wie lief die Textschicht-Messung? Grundlage: `messung`. Sicht: Register.
- Merkmale fuer Duplikate (03-02d): Grundlage `merkmal` mit Eingabe-Revision. Sicht: `merkmal_aktuell`.
- Jahresordner-Entscheide (03-05p) sind seit 03-05v nur Geschichte (keine Jahresordner, Entscheid 2026-11-30):
  alte Ereignisse `jahresordner` bleiben lesbar (`Sicht.jahresordner`, `verlauf`), kein Code schreibt oder nutzt sie.
- Welches Dokument, welche Felder, was hat der Nutzer bestaetigt (03-05c)? Grundlage: `beziehung` art `verbessert`,
  `felder`, `bestaetigung`. Sicht: `Sicht.dokument`, `versionen`, `felder`, `stufen`, `bestaetigungen`.

Dokument und Version (03-05c, I-1): ein Dokument ist die Exemplar-ID seiner ersten Version, kein eigenes ID-Format.
Die Kette folgt nur `beziehung` art `verbessert` mit beiden Exemplar-IDs (alt -> neu); Beziehungen mit
`exemplar: None` (alte Inhaltsbeziehungen) und alle anderen Arten (`doppelt`, `aehnlich` ...) verbinden nichts,
bytegleiche Exemplare bleiben eigene Dokumente.

Felder und Bestaetigungen (I-2), additiv, nie umgeschrieben; je Feld gilt das neueste Ereignis, alle bleiben lesbar:
`felder` = {dokument, exemplar, sha256, felder{absender, was_ist_es, titel, person, datum, zeitraum, ...}, quelle
(regel | modell | nutzer | phase02), vorschlag (Datei | None), gruppe (ID | None)};
`bestaetigung` = {dokument, exemplar, feld (name | themenordner | ort | sammlung), wert, wie (etikett | finder |
regel | nutzer), korrektur (bool), ereignis (ID des ausloesenden Ereignisses | None)}.
Felder werden nie aus Vorschlagsdateien zurueckgefuellt (I-3); ein Dokument ohne `felder` hat keine.

Stufen am Dokument (I-4): `stufe`, `messung`, `merkmal` bleiben an sha256 (Eigenschaften der Bytes);
`Sicht.stufen(dokument)` vereint die Stufen der aktuellen Bytes aller Versionen, neueste zuerst.

Kein Befehl schreibt ins Register; jeder schreibt Ereignisse (ueber `Schreiber`) oder Journale, die `nachtragen`
importiert. Das Register (`ablage_register.py`) wird nur aus `lies()` gefuellt und laesst sich jederzeit neu aufbauen.

Ereignis-Vertrag (Schnittstelle fuer 03-02c1 bis 03-02d): je Zeile ein JSON-Objekt mit `v` (1), `id` (uuid4-Hex, neu
je Ausfuehrung), `ns`, `zeit`, `wurzel_id`, `lauf` (ID des `lauf`-Ereignisses), `art`, `codestand`, `modell`, `daten`,
optional `import` ({quelle, schluessel}). Arten: siehe `ARTEN` (spaetere Plaene ergaenzen additiv); eine unbekannte
Art wird beim Lesen gezaehlt und uebersprungen. Exemplar-ID: uuid4-Hex, vergeben beim ersten Sehen und im Ereignis
gespeichert (nie neu berechnet); sha256 bleibt die Inhaltsidentitaet, Namen und Orte gehoeren zum Exemplar.

Speicherung: je Schreiber (Prozess, Lauf) ein eigenes Segment `ereignisse/<ns>-<lauf>.jsonl` (O_EXCL, 0600,
Ordner-fsync), jede Zeile einzeln angehaengt mit F_FULLFSYNC, beim Schliessen `lauf_ende` und 0400. Zwei Schreiber
teilen nie eine Datei (Befund 18). Idempotenz gibt es nur gegen den doppelten Import derselben Quelle
(Import-Schluessel), nie gegen eine wiederholte Ausfuehrung (Befund 5).

Abgleich offener Absichten (Befund 2) ist Pflicht vor jeder Operation: `nachtragen` gleicht zuerst offene
Journalzeilen ab, importiert dann Journale und Inventar und fuehrt zuletzt das Register nach. Spaetere Befehle
(03-02c1 bis 03-02d) rufen `nachtragen` vor dem ersten Schritt auf; aus Ergebnissen eines Abgleichs wird nie gelernt.
"""

from __future__ import annotations

import contextlib
import datetime
import hashlib
import json
import os
import posixpath
import time
import unicodedata
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import ablage_freigabe as af

PROJEKT = Path(__file__).resolve().parent
ORDNER = "ereignisse"
INVENTARE = "inventare"
SCHEMA = "ablage-ereignis-v1"
ARTEN = ("lauf", "lauf_ende", "inventarstand", "exemplar_neu", "exemplar_ort", "exemplar_inhalt", "exemplar_fehlt",
         "name", "stufe", "messung", "merkmal", "beziehung", "absicht", "vorschlag", "gruppe", "kennzahl", "gelernt",
         "felder", "bestaetigung", "durchlauf", "durchlauf_ende", "kette", "referenzmenge", "korpus",
         "ruecknahme", "stufe_zurueck",        # 03-05i: Ruecknahme der Engine, Ruecksetzen bei neu-einlesen
         "markierung",                         # 03-05k: Markierung am Dokument (Leerseite; 05g: steuerrelevant)
         "umgewandelt",                        # 03-05r: Bild → PDF (ablage_umwandeln), Version desselben Dokuments
         "alias", "art_alias",                 # 03-05n: Absender je Schreibweise, Titel je Firma und Art (SOLL 5.4/5.5)
         "ausgelagert", "zurueckgeholt", "entfernt",   # 03-05o: inhaltsgleiches Duplikat lokal, 30 Tage, entfernt
         "rohlesung", "datumskandidaten",      # 03-05s: Rohlesung je Seite und Leser (an sha), Datumskandidaten
         "jahresordner",                       # 03-05p; seit 03-05v nur Geschichte: nie geschrieben, nie Ziel
         "testset",                            # 03-05u: eingefrorene Fassung des Testsets, nur Zahlen und sha256
         "altordner_entfernt",                 # 03-05m: leerer alter Ordner entfernt (SOLL 13), rueckholbar
         "zahlen_unsicher")                    # Plan B 2026-12-01: Zahlen, die zwei Leser verschieden lesen (Zaehler)
ALIAS_WIE = ("auto", "nutzer")
JAHRESORDNER_WIE = ("schwelle", "nutzer")      # 03-05p: wie der Jahresordner-Entscheid entstand
FELDER_QUELLEN = ("regel", "modell", "nutzer", "phase02")
BESTAETIGTE_FELDER = ("name", "themenordner", "ort", "sammlung")
BESTAETIGT_WIE = ("etikett", "finder", "regel", "nutzer")
CODESTAND_DATEIEN = ("lokal_aufbereiten.py", "lokal_probe.py", "lokal_benennen_kopien.py", "lokal_benennen.py",
                     "lokal_datum.py", "lokal_qualitaet.py", "lokal_text.py", "lokal_leser.py", "ablage_freigabe.py",
                     "ablage_benennen.py", "ablage_umzug.py", "ablage_ereignisse.py", "ablage_register.py",
                     "ablage_anwenden.py", "ablage_doppelte.py", "ablage_lernen.py",
                     "ablage_verbessern.py", "ablage_entscheidung.py", "ablage_durchlauf.py", "ablage_umwandeln.py",
                     "ablage_referenz.py", "ablage_pruefen_ui.py", "ablage_zurueck.py", "ablage_sicherung.py",
                     "ablage_bildpruefung.py", "werkzeuge/textschicht_ocrmypdf.py")
HERKUNFT = ("alt", "werkzeug", "benannt-uebernommen", "nutzer", "neu-eingelesen", "zurueck")
# Grund der Rueckbewegungen der Ruecksetz-Engine (03-05i, `ablage_zurueck`): importiert wie ein Rueckweg
# (`wie: zurueck`).
GRUND_RUECKNAHME = "ruecknahme"
# Zusatz `quelle` einer Journalzeile aus der Pruefoberflaeche (`pruefen-ui`): die Bewegung ist Nutzer-Korrektur, auch
# wenn das Werkzeug sie ausfuehrt. Steht dann in `exemplar_ort` und `name` (`ablage_lernen` leitet daraus ab).
PRUEF_UI = "pruefen-ui"

Abbruch = af.Abbruch


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def codestand() -> str:
    """Erste 12 Zeichen der sha256 ueber die Quelldateien von Benennung und Ablage, zur Laufzeit gelesen."""
    h = hashlib.sha256()
    for name in CODESTAND_DATEIEN:
        datei = PROJEKT / name
        h.update(name.encode() + b"\0")
        h.update(datei.read_bytes() if datei.is_file() else b"fehlt")
        h.update(b"\0")
    return h.hexdigest()[:12]


# --- Schreiben ---------------------------------------------------------------------------------------------------

def _ereignisordner(bereich: Path) -> Path:
    ordner = Path(bereich) / ORDNER
    if not ordner.is_dir():
        af.lege_arbeitsordner_an(ordner)
    return ordner


def _fsync_ordner(ordner: Path) -> None:
    fd = os.open(ordner, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class Schreiber:
    """Ein Segment je Schreiber; jede Zeile einzeln und bis auf den Datentraeger geschrieben."""

    def __init__(self, bereich: Path, wurzel_id: str, befehl: str, angaben: dict[str, Any] | None = None,
                 modell: str = "") -> None:
        self.bereich = Path(bereich)
        self.wurzel_id = wurzel_id
        self.befehl = befehl
        self.angaben = angaben or {}
        self.modell = modell
        self.lauf = uuid.uuid4().hex
        self.zahlen: Counter = Counter()
        self.fd: int | None = None
        self.segment: Path | None = None
        self.mitschrift: list[dict[str, Any]] = []      # die geschriebenen Ereignisse (fuer die laufende Sicht)
        self._zeilen = 0
        self.beobachter: Callable[[dict[str, Any]], None] | None = None   # z. B. `Sicht.wende_an`

    def __enter__(self) -> Schreiber:
        ordner = _ereignisordner(self.bereich)
        self.codestand = codestand()
        self.segment = ordner / f"{time.time_ns()}-{self.lauf}.jsonl"
        self.fd = os.open(self.segment, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND, 0o600)
        _fsync_ordner(ordner)
        self._zeile(self.lauf, "lauf", {"befehl": self.befehl, "angaben": self.angaben})
        return self

    def _zeile(self, kennung: str, art: str, daten: dict[str, Any], import_: dict[str, str] | None = None) -> str:
        if art not in ARTEN:
            raise ValueError("unbekannte Ereignisart")
        if self.fd is None:
            raise RuntimeError("der Schreiber ist geschlossen")
        jetzt = time.time_ns()
        ereignis: dict[str, Any] = {
            "v": 1, "id": kennung, "ns": jetzt,
            "zeit": datetime.datetime.fromtimestamp(jetzt / 1e9).isoformat(timespec="microseconds"),
            "wurzel_id": self.wurzel_id, "lauf": self.lauf, "art": art, "codestand": self.codestand,
            "modell": self.modell, "daten": daten}
        if import_ is not None:
            ereignis["import"] = import_
        roh = (json.dumps(ereignis, ensure_ascii=True) + "\n").encode("ascii")
        while roh:
            roh = roh[os.write(self.fd, roh):]
        from ablage_umzug import _sync          # in der Funktion: ablage_umzug importiert dieses Modul spaeter
        _sync(self.fd)
        self.mitschrift.append({**ereignis, "segment": self.segment.name, "zeile": self._zeilen})
        self._zeilen += 1
        if self.beobachter is not None:
            self.beobachter(self.mitschrift[-1])
        return kennung

    def schreibe(self, art: str, daten: dict[str, Any], import_: dict[str, str] | None = None) -> str:
        if art in ("lauf", "lauf_ende"):
            raise ValueError("lauf und lauf_ende schreibt nur der Schreiber selbst")
        kennung = self._zeile(uuid.uuid4().hex, art, daten, import_)
        self.zahlen[art] += 1
        return kennung

    def __exit__(self, art: Any, *_rest: Any) -> None:
        if self.fd is None:
            return
        try:
            self._zeile(uuid.uuid4().hex, "lauf_ende", {"zahlen": dict(self.zahlen), "vollstaendig": art is None})
        finally:
            os.close(self.fd)
            self.fd = None
            os.chmod(self.segment, 0o400)


# --- Lesen -------------------------------------------------------------------------------------------------------

def lies(bereich: Path, wurzel_id: str | None = None) -> tuple[list[dict[str, Any]], Counter]:
    """Alle Ereignisse, sortiert nach (ns, Segment, Zeile); jedes traegt `segment` und `zeile`.

    Eine abgeschnittene letzte Zeile (Absturz beim Schreiben) wird uebergangen und gezaehlt; eine kaputte Zeile
    davor oder ein Ereignis einer fremden Wurzel bricht ab. Unbekannte Arten werden gezaehlt und uebersprungen.
    """
    wurzel_id = wurzel_id or Path(bereich).name
    ordner = Path(bereich) / ORDNER
    liste: list[dict[str, Any]] = []
    zahlen: Counter = Counter()
    if not ordner.is_dir():
        return liste, zahlen
    for segment in sorted(ordner.glob("*.jsonl")):
        roh = segment.read_bytes().decode("ascii", errors="replace").split("\n")
        letzte = len(roh) - 1
        for nr, text in enumerate(roh):
            if not text.strip():
                continue
            try:
                e = json.loads(text)
                if not isinstance(e, dict) or e.get("v") != 1 or not isinstance(e.get("daten"), dict):
                    raise ValueError
            except ValueError:
                if nr == letzte:
                    zahlen["abgeschnitten"] += 1
                    continue
                raise Abbruch("ein Ereignissegment ist beschaedigt.") from None
            if e.get("wurzel_id") != wurzel_id:
                raise Abbruch("ein Ereignis gehoert zu einer anderen Wurzel.")
            if e.get("art") not in ARTEN:
                zahlen["unbekannt"] += 1
                continue
            e["segment"], e["zeile"] = segment.name, nr
            liste.append(e)
    liste.sort(key=lambda e: (e["ns"], e["segment"], e["zeile"]))
    return liste, zahlen


def importiert(liste: list[dict[str, Any]]) -> set[tuple[str, str]]:
    return {(e["import"]["quelle"], e["import"]["schluessel"]) for e in liste if isinstance(e.get("import"), dict)}


# --- Exemplare (Sicht aus den Ereignissen) -------------------------------------------------------------------------

EXEMPLAR_ARTEN = ("exemplar_neu", "exemplar_ort", "exemplar_inhalt", "exemplar_fehlt", "name", "absicht",
                  "ausgelagert", "zurueckgeholt", "entfernt")       # 03-05o
DOKUMENT_ARTEN = ("beziehung", "stufe", "felder", "bestaetigung", "kette", "markierung")


class Sicht:
    """Exemplare aus den Ereignissen, laufend nachfuehrbar (`wende_an`), mit Index der aktuellen Pfade (NFC).

    Dazu die Dokument-Sicht (03-05c): Versionskette ueber `verbessert`, Felder, Stufen und Bestaetigungen je Dokument.
    Zurueckgenommene logische Ereignisse (`ruecknahme.erledigt`, 03-05i) gelten nicht: Felder und Bestaetigungen
    fallen auf das vorige gueltige Ereignis zurueck; Bewegungen wirken ueber die importierten Rueckbewegungen.
    """

    def __init__(self, liste: list[dict[str, Any]] = ()) -> None:
        self.x: dict[str, dict[str, Any]] = {}
        self.ort: dict[str, str] = {}
        self.frueher: dict[str, str] = {}          # Pfad -> letztes Exemplar, das je dort lag
        self.vorgaenger: dict[str, str] = {}       # neue Version -> vorige (Beziehung verbessert)
        self._folge: dict[str, list[str]] = {}     # Dokument -> Versionen in Zeitfolge (nur mit Nachfolger)
        self._nr = 0                               # Reihenfolge der angewendeten Ereignisse
        self._stufen: dict[str, list[tuple[int, dict[str, Any]]]] = defaultdict(list)     # sha256 -> stufe
        self._felder: dict[str, list[tuple[int, dict[str, Any]]]] = defaultdict(list)     # Exemplar -> alle
        self._bestaetigt: dict[str, list[dict[str, Any]]] = defaultdict(list)             # Dokument -> alle
        self._kette: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)     # Dokument -> Stufe -> neuestes
        self._markiert: dict[str, list[dict[str, Any]]] = defaultdict(list)              # Dokument -> alle
        self._alias: dict[tuple[str, str], dict[str, Any]] = {}       # (art, Schluessel, wie, Quelle) -> neuestes
        self._alias_nr: dict[str, int] = {}                          # Ereignis-ID -> Reihenfolge
        self.zurueck: set[str] = set()             # IDs, die eine `ruecknahme` zurueckgenommen hat (03-05i)
        self._roh: dict[str, list[dict[str, Any]]] = defaultdict(list)    # sha256 (auch fassung_sha256) -> Rohlesungen
        self._datum: dict[str, list[dict[str, Any]]] = defaultdict(list)  # Dokument -> datumskandidaten (03-05s)
        self._jahr: list[dict[str, Any]] = []                              # Jahresordner-Entscheide (03-05p)
        for e in liste:
            self.wende_an(e)

    def _setze_ort(self, x: dict[str, Any], pfad: str | None) -> None:
        alt = _nfc(x["pfad"])
        if self.ort.get(alt) == x["exemplar"]:
            del self.ort[alt]
        if pfad is not None:
            x["pfad"] = pfad
            self.ort[_nfc(pfad)] = x["exemplar"]
            self.frueher[_nfc(pfad)] = x["exemplar"]

    def wende_an(self, e: dict[str, Any]) -> None:
        d, art = e["daten"], e["art"]
        self._nr += 1
        if art == "ruecknahme":                    # logische Ereignisse gelten ab hier nicht mehr (Z-2)
            self.zurueck.update(k for k in d.get("erledigt") or [] if isinstance(k, str))
            return
        if art in DOKUMENT_ARTEN:
            self._am_dokument(e)
            return
        if art == "rohlesung":                     # 03-05s: an den gelesenen Bytes und an der daraus gebauten Fassung
            for sha in {d.get("sha256"), d.get("fassung_sha256")} - {None}:
                self._roh[sha].append({"id": e["id"], **d})
            return
        if art == "datumskandidaten":
            if d.get("dokument"):
                self._datum[d["dokument"]].append({"id": e["id"], **d})
            return
        if art == "jahresordner":                  # 03-05p: je Firma, nie automatisch aufgeloest (B14)
            if d.get("wie") in JAHRESORDNER_WIE and d.get("themenordner"):
                self._jahr.append({"id": e["id"], **d})
            return
        if art in ("alias", "art_alias"):          # 03-05n: neuestes Ereignis je Schreibweise (bzw. Titelschluessel),
            if d.get("wie") in ALIAS_WIE:          # Herkunft und Quelle; `aktiv: false` hebt auf
                schluessel = ((d.get("schreibweise"), None, None) if art == "alias" else
                              (d.get("schreibweise") or d.get("absender_id"), d.get("art_schluessel"), d.get("klasse")))
                self._alias[(art, schluessel, d["wie"], d.get("quelle"))] = {"id": e["id"], **d}
                self._alias_nr[e["id"]] = self._nr
            return
        x = self.x.get(d.get("exemplar") or "")
        if art == "exemplar_neu":
            x = self.x[d["exemplar"]] = {
                "exemplar": d["exemplar"], "sha256": d.get("sha256"), "pfad": d["pfad"],
                "name": posixpath.basename(d["pfad"]), "herkunft": None, "ino": d.get("ino"),
                "groesse": d.get("groesse"), "fehlt": False, "konflikt": False, "mehrdeutig": bool(d.get("mehrdeutig"))}
            self.ort[_nfc(d["pfad"])] = d["exemplar"]
            self.frueher[_nfc(d["pfad"])] = d["exemplar"]
        elif x is None:
            return
        elif art == "exemplar_ort":
            self._setze_ort(x, d["neu"])
            x["fehlt"] = False
            if d.get("ino") is not None:
                x["ino"] = d["ino"]
        elif art == "exemplar_inhalt":
            x["sha256"] = d["neu_sha"]
        elif art == "exemplar_fehlt":
            self._setze_ort(x, None)
            x["fehlt"] = True
        elif art == "name":
            x.update(name=d["name"], herkunft=d["herkunft"])
        elif art == "absicht":
            x["konflikt"] = d.get("ergebnis") == "konflikt"
        elif art == "ausgelagert":                 # 03-05o: liegt lokal im Arbeitsbereich, fehlt unter der Wurzel
            self._setze_ort(x, None)
            x.update(fehlt=True, konflikt=False, ausgelagert={"id": e["id"], **d}, zurueckgeholt=False,
                     entfernt=False)
        elif art == "zurueckgeholt":               # der Ort kommt aus dem `exemplar_ort` der Ruecknahme
            x["zurueckgeholt"] = True
        elif art == "entfernt":
            x["entfernt"] = True

    def an(self, pfad: str) -> dict[str, Any] | None:
        kennung = self.ort.get(_nfc(pfad))
        return self.x[kennung] if kennung else None

    def zuletzt_an(self, pfad: str) -> dict[str, Any] | None:
        """Das Exemplar am Pfad oder das letzte, das dort lag (z. B. im selben Lauf schon weiterbewegt)."""
        kennung = self.ort.get(_nfc(pfad)) or self.frueher.get(_nfc(pfad))
        return self.x[kennung] if kennung else None

    def aktuelle(self) -> list[dict[str, Any]]:
        return [x for x in self.x.values() if not x["fehlt"]]

    # --- Dokument (03-05c) ---

    def _am_dokument(self, e: dict[str, Any]) -> None:
        d, art = e["daten"], e["art"]
        if art == "beziehung":
            if d.get("art") != "verbessert":
                return
            alt, neu = (d.get("alt") or {}).get("exemplar"), (d.get("neu") or {}).get("exemplar")
            if not (isinstance(alt, str) and isinstance(neu, str)) or alt == neu or neu in self.vorgaenger \
                    or self.dokument(alt) == neu:
                return
            self.vorgaenger[neu] = alt
            folge = self._folge.setdefault(self.dokument(alt), [self.dokument(alt)])
            folge.extend(v for v in self._folge.pop(neu, [neu]) if v not in folge)
        elif art == "stufe":
            if isinstance(d.get("sha256"), str):
                self._stufen[d["sha256"]].append((self._nr, {"id": e["id"], "ns": e["ns"],
                                                             "codestand": e.get("codestand"), "daten": d}))
        elif art == "felder":
            traeger = d.get("exemplar") or d.get("dokument")
            if isinstance(traeger, str) and isinstance(d.get("felder"), dict):
                self._felder[traeger].append((self._nr, {"id": e["id"], **d}))
        elif art == "bestaetigung" and isinstance(d.get("dokument"), str) and d.get("feld"):
            self._bestaetigt[self.dokument(d["dokument"])].append({"id": e["id"], **d})
        elif art == "kette" and isinstance(d.get("dokument"), str) and d.get("stufe"):
            self._kette[self.dokument(d["dokument"])][d["stufe"]] = {"id": e["id"], **d}
        elif art == "markierung" and isinstance(d.get("dokument"), str) and isinstance(d.get("art"), str):
            self._markiert[self.dokument(d["dokument"])].append({"id": e["id"], **d})

    def dokument(self, exemplar: str) -> str:
        """Die Exemplar-ID der ersten Version (Kette ueber `verbessert`, neu -> alt); sonst das Exemplar selbst."""
        gesehen = {exemplar}
        while exemplar in self.vorgaenger:
            exemplar = self.vorgaenger[exemplar]
            if exemplar in gesehen:
                break
            gesehen.add(exemplar)
        return exemplar

    def versionen(self, dokument: str) -> list[str]:
        """Exemplar-IDs der Versionen in Zeitfolge, die erste ist das Dokument."""
        return list(self._folge.get(dokument, [dokument]))

    def dokumente(self) -> list[str]:
        """Alle Dokumente (erste Versionen) in der Reihenfolge des ersten Sehens."""
        return [k for k in self.x if k not in self.vorgaenger]

    def felder_ereignis(self, dokument: str) -> dict[str, Any] | None:
        """Das neueste `felder`-Ereignis (Daten samt `id`) irgendeiner Version des Dokuments, sonst None."""
        kandidaten = [t for v in self.versionen(dokument) for t in self._felder.get(v, [])
                      if t[1]["id"] not in self.zurueck]
        return dict(max(kandidaten, key=lambda t: t[0])[1]) if kandidaten else None

    def felder(self, dokument: str) -> dict[str, Any] | None:
        """Die Felder des neuesten `felder`-Ereignisses des Dokuments; None, wenn es keines gibt (I-3)."""
        ereignis = self.felder_ereignis(dokument)
        return dict(ereignis["felder"]) if ereignis else None

    def stufen(self, dokument: str) -> dict[str, list[dict[str, Any]]]:
        """Stufe -> `stufe`-Ereignisse der aktuellen Bytes aller Versionen, neueste zuerst (I-4)."""
        shas: list[str] = []
        for v in self.versionen(dokument):
            sha = (self.x.get(v) or {}).get("sha256")
            if sha and sha not in shas:
                shas.append(sha)
        ergebnis: dict[str, list[dict[str, Any]]] = {}
        for _nr, s in sorted((t for sha in shas for t in self._stufen.get(sha, [])), key=lambda t: -t[0]):
            ergebnis.setdefault(s["daten"]["stufe"], []).append(s)
        return ergebnis

    def kette(self, dokument: str) -> dict[str, dict[str, Any]]:
        """Stufe der Kette -> neuestes `kette`-Ereignis (Daten samt `id`) ueber alle Durchlaeufe (03-05e)."""
        return {s: dict(d) for s, d in self._kette.get(dokument, {}).items()}

    def status(self, dokument: str) -> tuple[str, str]:
        """(Status, Grund) nach den Zaehlern des Durchlaufs (03-05e L-6): ausgenommen, duplikat, fehler, nacharbeit,
        nacharbeit_dauerhaft (03-05h A-4), fertig, offen. Ohne `kette` aus der neuesten Stufe `benennen` (unsicher,
        nicht_erkannt → nacharbeit). Nacharbeit ist ein Status mit Grund, nie ein Ordnername (SOLL 7).
        """
        if self._kette.get(dokument):
            from ablage_durchlauf import status_aus       # in der Funktion: ablage_durchlauf importiert dieses Modul
            return status_aus(self.kette(dokument))
        for s in self.stufen(dokument).get("benennen", []):
            urteil = s["daten"].get("ergebnis")
            if urteil in ("unsicher", "nicht_erkannt"):
                return "nacharbeit", urteil
            if urteil == "sicher":
                break
        return "offen", ""

    def versuche(self, dokument: str) -> int:
        """Versuche der Nacharbeit (03-05h A-4); 0, wenn das Dokument nicht in der Nacharbeit ist."""
        from ablage_durchlauf import versuche_von          # in der Funktion wie in `status`
        return versuche_von(self.kette(dokument).get("entscheidung"))

    def rohlesungen(self, sha: str) -> list[dict[str, Any]]:
        """Ereignisse `rohlesung` (Daten samt `id`) zu diesen Bytes: gelesen oder daraus gebaut (`fassung_sha256`),
        in Zeitfolge (03-05s)."""
        return [dict(r) for r in self._roh.get(sha, [])]

    def datumskandidaten(self, dokument: str) -> dict[str, dict[str, Any]]:
        """sha256 -> neuestes Ereignis `datumskandidaten` des Dokuments (Daten samt `id`; 03-05s)."""
        aus: dict[str, dict[str, Any]] = {}
        for d in self._datum.get(dokument, []):
            aus[d.get("sha256") or ""] = dict(d)
        return aus

    def jahresordner(self) -> list[dict[str, Any]]:
        """Die alten Jahresordner-Entscheide je Firma (03-05p P-1): {themenordner, absenderordner, absender_id, wie,
        anzahl, quelle, id}; zurueckgenommene zaehlen nicht. Seit 03-05v nur Geschichte (`verlauf`), kein Ziel."""
        return [dict(d) for d in self._jahr if d["id"] not in self.zurueck]

    def markierungen(self, dokument: str, mit_aufgehobenen: bool = False) -> dict[str, dict[str, Any]]:
        """Art der Markierung -> neueste aktive Markierung (Daten samt `id`). Ein spaeteres Ereignis derselben Art mit
        `aktiv: false` hebt auf; zurueckgenommene (03-05i) zaehlen nicht. Leerseite seit 03-05k, steuerrelevant 05g.
        `mit_aufgehobenen` (05g): die neueste je Art auch dann, wenn sie aufhebt (wer hat zuletzt entschieden?).
        """
        neueste: dict[str, dict[str, Any]] = {}
        for m in self._markiert.get(dokument, []):
            if m["id"] not in self.zurueck:
                neueste[m["art"]] = m
        return {a: dict(m) for a, m in neueste.items() if mit_aufgehobenen or m.get("aktiv", True)}

    # --- Vereinheitlichung (03-05n) ---

    def alias_eintraege(self, art: str = "alias", wie: str | None = None,
                        nur_aktive: bool = True) -> list[dict[str, Any]]:
        """Neueste Eintraege je (Schreibweise bzw. Titelschluessel, wie, Quelle) einer Art; zurueckgenommene zaehlen
        nicht, mit `nur_aktive` auch keine aufgehobenen."""
        return [dict(d) for (a, _s, w, _q), d in self._alias.items()
                if a == art and (wie is None or w == wie) and d["id"] not in self.zurueck
                and (d.get("aktiv", True) or not nur_aktive)]

    def absender(self, schreibweise: str) -> tuple[str, str] | None:
        """(Absender-ID, kanonisch) der Schreibweise aus den gespeicherten Eintraegen: des Nutzers aktive Korrektur, wenn
        eindeutig; zwei verschiedene aktive Ziele gelten nicht (`alias_widersprueche`); sonst die automatische."""
        eintraege = [d for d in self.alias_eintraege() if d.get("schreibweise") == schreibweise]
        nutzer = {(d.get("absender_id"), d.get("kanonisch")) for d in eintraege if d["wie"] == "nutzer"}
        if len({k for _i, k in nutzer}) == 1:
            return min(nutzer)
        auto = sorted((d for d in eintraege if d["wie"] == "auto"), key=lambda d: self._alias_nr[d["id"]])
        return (auto[-1].get("absender_id"), auto[-1].get("kanonisch")) if auto else None

    def alias_widersprueche(self) -> int:
        """Schreibweisen mit zwei verschiedenen aktiven Zielen vom Nutzer."""
        ziele: dict[str, set[str]] = defaultdict(set)
        for d in self.alias_eintraege(wie="nutzer"):
            ziele[d.get("schreibweise")].add(d.get("kanonisch"))
        return sum(len(v) > 1 for v in ziele.values())

    def alias_ids(self) -> dict[str, str]:
        """Schreibweise → bisherige Absender-ID (neuestes Ereignis, auch aufgehobene): die ID bleibt stabil."""
        ids: dict[str, str] = {}
        for d in sorted(self.alias_eintraege(nur_aktive=False), key=lambda d: self._alias_nr[d["id"]]):
            if d.get("schreibweise") and d.get("absender_id"):
                ids[d["schreibweise"]] = d["absender_id"]
        return ids

    def titel(self, absender_id: str, art_schluessel: str) -> str | None:
        """Gespeicherter Titel je Firma und Art: des Nutzers eindeutiger, sonst der automatische der Klasse."""
        eintraege = [d for d in self.alias_eintraege("art_alias") if d.get("absender_id") == absender_id]
        nutzer = {d.get("titel") for d in eintraege if d["wie"] == "nutzer" and d.get("art_schluessel") == art_schluessel}
        if len(nutzer) == 1:
            return nutzer.pop()
        auto = [d for d in eintraege if d["wie"] == "auto"]
        return auto[-1].get("titel") if auto else None

    def bestaetigungen(self, dokument: str, alle: bool = False) -> Any:
        """Feld -> neueste Bestaetigung (Daten samt `id`); mit `alle` die Liste aller in Reihenfolge."""
        liste = [b for b in self._bestaetigt.get(dokument, []) if b["id"] not in self.zurueck]
        if alle:
            return [dict(b) for b in liste]
        return {b["feld"]: dict(b) for b in liste}


def exemplare(liste: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Exemplar-ID -> {exemplar, sha256, pfad, name, herkunft, ino, groesse, fehlt, konflikt, mehrdeutig}."""
    return Sicht(liste).x


def aktuelle(liste: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [x for x in exemplare(liste).values() if not x["fehlt"]]


# --- Inventar-Import -----------------------------------------------------------------------------------------------

def gebundene_wurzel(bereich: Path) -> str:
    try:
        daten = json.loads((Path(bereich) / "wurzel.json").read_text(encoding="ascii"))
        return str(daten["wurzel"])
    except (OSError, ValueError, KeyError, TypeError):
        raise Abbruch("wurzel.json ist unlesbar oder fremd.") from None


def _schreibe_kopie(ziel: Path, roh: bytes, sha: str) -> None:
    """Unveraenderliche Kopie (0400), sha256 geprueft."""
    if not ziel.exists():
        if not ziel.parent.is_dir():
            af.lege_arbeitsordner_an(ziel.parent)
        import lokal_aufbereiten as auf
        auf._schreibe(ziel, roh)
        os.chmod(ziel, 0o400)
    if hashlib.sha256(ziel.read_bytes()).hexdigest() != sha:
        raise Abbruch("eine Kopie im Arbeitsbereich stimmt nicht.")


def _paare(verschwunden: list[dict[str, Any]], neu: list[dict[str, Any]]) -> list[tuple[dict, dict]]:
    """Eindeutige Paare (altes Exemplar, neue Inventarzeile) gleichen Inhalts: 1:1 oder ueber die Dateinummer."""
    if len(verschwunden) == 1 and len(neu) == 1:
        return [(verschwunden[0], neu[0])]
    paare = []
    for v in verschwunden:
        if v.get("ino") is None:
            continue
        kandidaten = [n for n in neu if n.get("ino") == v["ino"]]
        gleich_alt = [w for w in verschwunden if w.get("ino") == v["ino"]]
        if len(kandidaten) == 1 and len(gleich_alt) == 1:
            paare.append((v, kandidaten[0]))
    return paare


def importiere_inventar(bereich: Path, umzug_arbeit: Path, schreiber: Schreiber,
                        liste: list[dict[str, Any]] | None = None) -> Counter:
    """`inventar.json` des Umzugsbereichs als Inventarstand und Exemplar-Ereignisse; je Datei nur einmal importiert."""
    from ablage_umzug import SCHEMA_INVENTAR, _lade_json, nfc

    zahlen: Counter = Counter()
    datei = Path(umzug_arbeit) / "inventar.json"
    if not datei.is_file():
        return zahlen
    roh = datei.read_bytes()
    sha = hashlib.sha256(roh).hexdigest()
    liste = lies(bereich)[0] if liste is None else liste
    if ("inventar", sha) in importiert(liste):
        zahlen["inventar_schon_importiert"] += 1
        return zahlen
    inv = _lade_json(datei, SCHEMA_INVENTAR)
    if _nfc(str(inv.get("wurzel"))) != _nfc(gebundene_wurzel(bereich)):
        zahlen["inventar_fremde_wurzel"] += 1
        return zahlen
    _schreibe_kopie(Path(bereich) / INVENTARE / f"{sha}.json", roh, sha)
    dateien = inv["dateien"]
    umfang = inv.get("umfang") if isinstance(inv.get("umfang"), list) else None
    schreiber.schreibe("inventarstand", {
        "sha256": sha, "erstellt_ns": inv.get("erstellt_ns"), "dateien": len(dateien),
        "platzhalter": sum(1 for d in dateien if d.get("platzhalter")), "umfang": umfang},
        import_={"quelle": "inventar", "schluessel": sha})
    zahlen["inventarstand"] += 1

    # Umfang-Inventar (03-05j, R7): nur Exemplare im Umfang koennen fehlen. Ausserhalb kennt das Inventar nur
    # Metadaten (kein sha256): kein neues Exemplar, kein Inhaltswechsel, aber ein Paar ueber die Dateinummer.
    im = af.Umfang.aus(umfang or [])
    aktuell = {nfc(x["pfad"]): x for x in aktuelle(liste)}
    offen_neu = []
    gesehen = set()
    for d in sorted(dateien, key=lambda d: nfc(d["pfad"])):
        pfad = nfc(d["pfad"])
        x = aktuell.get(pfad)
        if x is None:
            offen_neu.append(d)
            continue
        gesehen.add(pfad)
        if d.get("sha256") and x["sha256"] and d["sha256"] != x["sha256"]:
            schreiber.schreibe("exemplar_inhalt", {"exemplar": x["exemplar"], "pfad": d["pfad"],
                                                   "alt_sha": x["sha256"], "neu_sha": d["sha256"]})
            zahlen["exemplar_inhalt"] += 1
    weg = [x for p, x in sorted(aktuell.items()) if p not in gesehen]
    verschwunden = [x for x in weg if im.enthaelt(x["pfad"])]
    paar_kandidaten = weg                                    # ausserhalb verschwunden: nur als Paar, nie fehlt
    aussen_neu = [d for d in offen_neu if d.get("ausserhalb")]
    offen_neu = [d for d in offen_neu if not d.get("ausserhalb")]

    je_sha_alt: dict[str, list[dict[str, Any]]] = defaultdict(list)
    je_sha_neu: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for x in paar_kandidaten:
        if x["sha256"]:
            je_sha_alt[x["sha256"]].append(x)
    for d in offen_neu:
        if d.get("sha256"):
            je_sha_neu[d["sha256"]].append(d)
    gepaart_alt, gepaart_neu = set(), set()
    for sha_inhalt in sorted(set(je_sha_alt) & set(je_sha_neu)):
        for x, d in _paare(je_sha_alt[sha_inhalt], je_sha_neu[sha_inhalt]):
            gepaart_alt.add(x["exemplar"])
            gepaart_neu.add(id(d))
            schreiber.schreibe("exemplar_ort", {"exemplar": x["exemplar"], "alt": x["pfad"], "neu": d["pfad"],
                                                "wie": "extern", "eindeutig": True, "ino": d.get("ino")})
            zahlen["extern"] += 1
            if _nfc(posixpath.basename(x["pfad"])) != _nfc(posixpath.basename(d["pfad"])):
                schreiber.schreibe("name", {"exemplar": x["exemplar"], "name": posixpath.basename(d["pfad"]),
                                            "herkunft": "nutzer", "wie": "extern", "eindeutig": True})
                zahlen["name_nutzer"] += 1
    for x in verschwunden:                          # ueber Dateinummer und Groesse nach ausserhalb (ohne Lesen)
        if x["exemplar"] in gepaart_alt or x.get("ino") is None:
            continue
        treffer = [d for d in aussen_neu if d.get("ino") == x["ino"] and d.get("groesse") == x.get("groesse")
                   and id(d) not in gepaart_neu]
        if len(treffer) == 1:
            d = treffer[0]
            gepaart_alt.add(x["exemplar"])
            gepaart_neu.add(id(d))
            schreiber.schreibe("exemplar_ort", {"exemplar": x["exemplar"], "alt": x["pfad"], "neu": d["pfad"],
                                                "wie": "extern", "eindeutig": True, "ino": d.get("ino")})
            zahlen["extern"] += 1
            if _nfc(posixpath.basename(x["pfad"])) != _nfc(posixpath.basename(d["pfad"])):
                schreiber.schreibe("name", {"exemplar": x["exemplar"], "name": posixpath.basename(d["pfad"]),
                                            "herkunft": "nutzer", "wie": "extern", "eindeutig": True})
                zahlen["name_nutzer"] += 1
    for x in verschwunden:
        if x["exemplar"] not in gepaart_alt:
            schreiber.schreibe("exemplar_fehlt", {"exemplar": x["exemplar"], "pfad": x["pfad"]})
            zahlen["exemplar_fehlt"] += 1
    for d in offen_neu:
        if id(d) in gepaart_neu:
            continue
        kennung = uuid.uuid4().hex
        daten = {"exemplar": kennung, "sha256": d.get("sha256"), "pfad": d["pfad"], "groesse": d.get("groesse"),
                 "ino": d.get("ino")}
        if d.get("sha256") and je_sha_alt.get(d["sha256"]):
            daten["mehrdeutig"] = True
            zahlen["mehrdeutig"] += 1
        schreiber.schreibe("exemplar_neu", daten)
        schreiber.schreibe("name", {"exemplar": kennung, "name": posixpath.basename(d["pfad"]), "herkunft": "alt"})
        zahlen["exemplar_neu"] += 1
    return zahlen


# --- Stufen der Aufbereitung (Haken) ------------------------------------------------------------------------------

def _position(stufen: tuple[str, ...], offen: str) -> int:
    """Index der naechsten Stufe; fertig (`offen` leer oder unbekannt) steht hinter der letzten Stufe."""
    return stufen.index(offen) if offen in stufen else len(stufen)


def _ergebnis(stufe: str, e: dict[str, Any]) -> Any:
    if e.get("gruppe") == "fehler":
        return "fehler"
    if stufe == "vorsortieren":
        return e.get("gruppe", "")
    if stufe == "lesen":
        return "gelesen"
    if stufe in ("bewerten", "nachbessern"):
        return e.get("urteil", "")
    if stufe == "einteilen":
        return {"einteilung": e.get("einteilung", ""), "schrift": e.get("schrift", "")}
    return ""


class StufenHaken:
    """Vergleicht jeden neuen Stand mit dem vorigen und schreibt je ausgefuehrte Stufe ein `stufe`-Ereignis.

    Die ausgefuehrte Stufe ist die bisherige `offen`-Stufe; Stufen dazwischen gelten als `uebersprungen`. Ein
    Ruecksetzen von `offen` ergibt kein Ereignis, das Wiederholen danach schon (Befund 5). `eingaben` nennt je
    fruehere Stufe die ID ihres neuesten Ereignisses desselben Inhalts.

    Trennen und Zusammenfuehren entfallen (Entscheid 2026-11-27, Plan 03-05b): Schluessel der Trennzeit im Stand
    (`trennung`, `trenn_ordner`, `zusammenfuehren`) ergeben kein Ereignis; alte `beziehung`-Ereignisse bleiben lesbar.
    """

    def __init__(self, schreiber: Schreiber, bereich: Path, ordner: Path) -> None:
        import lokal_aufbereiten as auf

        self.s = schreiber
        self.stufen = auf.STUFEN
        ort = auf.arbeitsort(ordner, bereich) if auf.aktueller_arbeitsort() is None else contextlib.nullcontext()
        with ort:
            stand = auf.lade_stand(ordner)
        self.vorher: dict[str, dict[str, Any]] = json.loads(json.dumps(stand["dokumente"]))
        self.zuletzt: dict[str, dict[str, str]] = defaultdict(dict)
        for e in lies(bereich)[0]:
            if e["art"] == "stufe":
                self.zuletzt[e["daten"]["sha256"]][e["daten"]["stufe"]] = e["id"]

    def _stufe(self, sha: str, stufe: str, ergebnis: Any) -> None:
        vorne = self.stufen[:self.stufen.index(stufe)]
        eingaben = {s: self.zuletzt[sha][s] for s in vorne if s in self.zuletzt[sha]}
        kennung = self.s.schreibe("stufe", {"sha256": sha, "stufe": stufe, "ergebnis": ergebnis,
                                            "eingaben": eingaben})
        self.zuletzt[sha][stufe] = kennung

    def rohlesung(self, daten: dict[str, Any]) -> None:
        """03-05s: eine abgelegte Rohlesung (`lokal_leser.lege_ab`) als Ereignis, nur Kennzahlen."""
        self.s.schreibe("rohlesung", daten)

    def __call__(self, ordner: Path, stand: dict[str, Any]) -> None:
        for sha, e in stand["dokumente"].items():
            a = self.vorher.get(sha)
            if a == e:
                continue
            alt_pos = 0 if a is None else _position(self.stufen, a.get("offen", ""))
            neu_pos = _position(self.stufen, e.get("offen", ""))
            if neu_pos > alt_pos:
                ausgefuehrt = self.stufen[alt_pos]
                self._stufe(sha, ausgefuehrt, _ergebnis(ausgefuehrt, e))
                if e.get("gruppe") != "fehler":
                    for stufe in self.stufen[alt_pos + 1:neu_pos]:
                        self._stufe(sha, stufe, "uebersprungen")
            elif neu_pos == alt_pos and a is not None:
                if e.get("offen") == "nachbessern":
                    self._stufe(sha, "nachbessern", _ergebnis("nachbessern", e))
                elif not e.get("offen"):
                    if _ergebnis("einteilen", e) != _ergebnis("einteilen", a):
                        self._stufe(sha, "einteilen", _ergebnis("einteilen", e))
                    elif e.get("urteil") != a.get("urteil"):
                        self._stufe(sha, "bewerten", _ergebnis("bewerten", e))
            self.vorher[sha] = json.loads(json.dumps(e))


# --- Nachtragen ----------------------------------------------------------------------------------------------------

# --- Journale und Abgleich offener Absichten -----------------------------------------------------------------------

def _journale(umzug_arbeit: Path, wurzel: str) -> list[tuple[int, Path, dict[str, Any], list[dict[str, Any]]]]:
    """Journale von `ausfuehren` und `zurueck` dieser Wurzel, nach Entstehungszeit."""
    from ablage_umzug import _lade_journal

    liste = []
    for datei in [*Path(umzug_arbeit).glob("journal-*.jsonl"), *Path(umzug_arbeit).glob("zurueck-*.jsonl")]:
        kopf, zeilen, _kaputt = _lade_journal(datei)       # eine abgeschnittene letzte Zeile wird uebergangen
        if _nfc(str(kopf.get("wurzel"))) != _nfc(wurzel):
            continue
        liste.append((int(kopf.get("erstellt_ns") or datei.stat().st_mtime_ns), datei, kopf, zeilen))
    return sorted(liste, key=lambda t: (t[0], t[1].name))


def _abgeschlossen(zeilen: list[dict[str, Any]], i: int) -> str | None:
    """«erledigt» oder «nicht_verschoben», wenn eine spaetere Zeile die Absicht in Zeile i abschliesst."""
    neu = zeilen[i].get("neu")
    for z in zeilen[i + 1:]:
        if z.get("art") in ("erledigt", "nicht_verschoben") and z.get("neu") == neu:
            return z["art"]
    return None


def _exemplar_fuer(sicht: Sicht, schreiber: Schreiber, pfad: str, sha: str | None, groesse: Any,
                   ino: Any = None) -> dict[str, Any]:
    """Das Exemplar am Pfad; fehlt es in der Sicht, wird es aus der Journalzeile angelegt."""
    x = sicht.an(pfad)
    if x is not None and (not sha or not x["sha256"] or x["sha256"] == sha):
        return x
    kennung = uuid.uuid4().hex
    schreiber.schreibe("exemplar_neu", {"exemplar": kennung, "sha256": sha, "pfad": pfad, "groesse": groesse,
                                        "ino": ino})
    schreiber.schreibe("name", {"exemplar": kennung, "name": posixpath.basename(pfad), "herkunft": "alt"})
    return sicht.x[kennung]


# Angaben der Journalzeile, die ein `name`-Ereignis mitnimmt (03-02c4: Werkzeugvorschlag fuer `lernen`, Filter
# fuer `neu-einlesen`). Nur additiv; aeltere Ereignisse ohne diese Felder bleiben gueltig.
NAME_ANGABEN = ("gruppe", "codestand", "ergebnis", "quelle")


def name_angaben(z: dict[str, Any] | None, kopf: dict[str, Any] | None, wie: str) -> dict[str, Any]:
    angaben: dict[str, Any] = {"wie": wie}
    angaben.update({k: z[k] for k in NAME_ANGABEN if z and z.get(k) is not None})
    if kopf and kopf.get("vorschlag"):
        angaben["vorschlag"] = kopf["vorschlag"]
    return angaben


def _bewegt(sicht: Sicht, schreiber: Schreiber, x: dict[str, Any], alt: str, neu: str, wie: str, herkunft: str,
            import_: dict[str, str] | None = None, z: dict[str, Any] | None = None,
            kopf: dict[str, Any] | None = None) -> None:
    herkunft_ui = {"quelle": PRUEF_UI} if z and z.get("quelle") == PRUEF_UI else {}
    schreiber.schreibe("exemplar_ort", {"exemplar": x["exemplar"], "alt": alt, "neu": neu, "wie": wie,
                                        "eindeutig": True, **herkunft_ui}, import_=import_)
    if _nfc(posixpath.basename(alt)) != _nfc(posixpath.basename(neu)):
        schreiber.schreibe("name", {"exemplar": x["exemplar"], "name": posixpath.basename(neu), "herkunft": herkunft,
                                    **name_angaben(z, kopf, wie)})


def gleiche_absichten_ab(bereich: Path, umzug_arbeit: Path, wurzel: Path | str, schreiber: Schreiber,
                         sicht: Sicht, liste: list[dict[str, Any]]) -> Counter:
    """Offene Absichten (Zeile `verschiebe` ohne `erledigt`/`nicht_verschoben`) an Quelle, Ziel und sha256 abgleichen.

    Quelle fehlt und Ziel liegt unveraendert da: `ausgefuehrt` (Bewegung des Werkzeugs, `exemplar_ort` wie
    `abgleich`, nie eine Aenderung vom Nutzer); Quelle unveraendert da und Ziel fehlt: `nicht_ausgefuehrt`; sonst
    `konflikt`. Ein Konflikt wird bei jedem Abgleich neu geprueft; ein anderes Ergebnis ist ein neues Ereignis. Die
    Journale bleiben unangetastet.
    """
    from ablage_umzug import Abgewiesen, _innen, _liegt_unveraendert

    wurzel = Path(wurzel)
    zahlen: Counter = Counter()
    bisher: dict[tuple[str, int], str] = {}
    for e in liste:
        if e["art"] == "absicht":
            bisher[(e["daten"]["journal"], e["daten"]["zeile"])] = e["daten"]["ergebnis"]
    for _zeit, datei, kopf, zeilen in _journale(umzug_arbeit, str(wurzel)):
        for i, z in enumerate(zeilen):
            if z.get("art") not in ("verschiebe", "veroeffentliche", "zuruecklegen", "auslagern") \
                    or _abgeschlossen(zeilen, i):
                continue
            vorher = bisher.get((datei.name, i))
            if vorher is not None and vorher != "konflikt":
                continue
            alt, neu, sha, paket = z.get("alt"), z.get("neu"), z.get("sha256"), bool(z.get("paket"))
            try:
                if z["art"] == "veroeffentliche":            # Quelle im Bauordner des Arbeitsbereichs
                    quelle, ziel = Path(str(z.get("quelle"))), _innen(wurzel, neu)
                elif z["art"] == "zuruecklegen":              # zurueck in den Bauordner
                    quelle, ziel = _innen(wurzel, neu), Path(str(z.get("quelle")))
                elif z["art"] == "auslagern":                 # 03-05o: Kopie im Arbeitsbereich, Quelle entfernt
                    quelle, ziel = _innen(wurzel, alt), Path(bereich).joinpath(*str(neu).split("/"))
                else:
                    quelle, ziel = _innen(wurzel, alt), _innen(wurzel, neu)
                q_da, z_da = os.path.lexists(quelle), os.path.lexists(ziel)
                if z["art"] == "auslagern" and _liegt_unveraendert(quelle, sha, z.get("groesse"), False):
                    ergebnis = "nicht_ausgefuehrt"             # Abbruch vor dem Entfernen: die Datei bleibt
                elif not q_da and _liegt_unveraendert(ziel, sha, z.get("groesse"), paket):
                    ergebnis = "ausgefuehrt"
                elif not z_da and _liegt_unveraendert(quelle, sha, z.get("groesse"), paket):
                    ergebnis = "nicht_ausgefuehrt"
                else:
                    ergebnis = "konflikt"
            except Abgewiesen:
                ergebnis = "konflikt"
            if ergebnis == vorher:
                continue
            x = sicht.an(alt) if isinstance(alt, str) else None
            if z["art"] == "auslagern":
                x = sicht.x.get(str(z.get("exemplar"))) or x
                if ergebnis == "ausgefuehrt" and x is not None:
                    _ausgelagert(sicht, schreiber, z, None)
            elif z["art"] == "veroeffentliche":
                x = None
                if ergebnis == "ausgefuehrt":
                    _veroeffentlicht(sicht, schreiber, z, None, wie="abgleich", kopf=kopf)
                    x = sicht.an(neu)
            elif z["art"] == "zuruecklegen":
                x = sicht.an(neu)
                if ergebnis == "ausgefuehrt" and x is not None:
                    schreiber.schreibe("exemplar_fehlt", {"exemplar": x["exemplar"], "pfad": neu})
            elif ergebnis == "ausgefuehrt":
                x = _exemplar_fuer(sicht, schreiber, alt, sha, z.get("groesse"))
                anderes = sicht.an(neu)
                if anderes is not None and anderes["exemplar"] != x["exemplar"]:
                    # Am Ziel steht schon ein Exemplar (aus einem Inventar waehrend des Konflikts): dieses fehlt.
                    schreiber.schreibe("exemplar_fehlt", {"exemplar": x["exemplar"], "pfad": alt})
                else:
                    rueckweg = kopf.get("zurueck_von") or z.get("grund") in ("zurueck_gruppe", GRUND_RUECKNAHME)
                    herkunft = z.get("herkunft") or ("zurueck" if rueckweg else "werkzeug")
                    _bewegt(sicht, schreiber, x, alt, neu, "abgleich", herkunft, z=z, kopf=kopf)
            schreiber.schreibe("absicht", {"journal": datei.name, "zeile": i, "ergebnis": ergebnis,
                                           "exemplar": x["exemplar"] if x else None})
            bisher[(datei.name, i)] = ergebnis
            zahlen[f"absicht_{ergebnis}"] += 1
    return zahlen


def _veroeffentlicht(sicht: Sicht, schreiber: Schreiber, z: dict[str, Any], import_: dict[str, str] | None,
                     wie: str = "werkzeug", kopf: dict[str, Any] | None = None) -> Counter:
    """Eine veroeffentlichte Datei: neues Exemplar, Name mit Herkunft aus dem Zusatz, Beziehung auf Exemplar-Ebene.

    `wiederhergestellt` (03-05j): ein Original aus `originale/` kehrt als sein altes, fehlendes Exemplar zurueck
    (gleiches Dokument, gleiche sha256), nicht als neues.
    """
    wieder = sicht.x.get(z.get("wiederhergestellt") or "")
    if wieder is not None and wieder["fehlt"] and wieder["sha256"] == z.get("sha256"):
        ausgelagert = wieder.get("ausgelagert") and not wieder.get("zurueckgeholt") and not wieder.get("entfernt")
        schreiber.schreibe("exemplar_ort", {"exemplar": wieder["exemplar"], "alt": wieder["pfad"], "neu": z["neu"],
                                            "wie": "wiederhergestellt", "eindeutig": True}, import_=import_)
        if ausgelagert:                            # 03-05o: ein ausgelagertes Duplikat ist zurueckgeholt
            schreiber.schreibe("zurueckgeholt", {"dokument": sicht.dokument(wieder["exemplar"]),
                                                 "exemplar": wieder["exemplar"], "sha256": wieder["sha256"],
                                                 "pfad": z["neu"]})
        if _nfc(wieder["name"]) != _nfc(posixpath.basename(z["neu"])):
            schreiber.schreibe("name", {"exemplar": wieder["exemplar"], "name": posixpath.basename(z["neu"]),
                                        "herkunft": z.get("herkunft") or "zurueck", **name_angaben(z, kopf, wie)})
        return Counter({"wiederhergestellt": 1})
    kennung = uuid.uuid4().hex
    schreiber.schreibe("exemplar_neu", {"exemplar": kennung, "sha256": z.get("sha256"), "pfad": z["neu"],
                                        "groesse": z.get("groesse"), "ino": None, "veroeffentlicht": wie},
                       import_=import_)
    schreiber.schreibe("name", {"exemplar": kennung, "name": posixpath.basename(z["neu"]),
                                "herkunft": z.get("herkunft") or "werkzeug", **name_angaben(z, kopf, wie)})
    zahlen = Counter({"veroeffentlicht": 1})
    # `beziehung` (eine, z. B. getrennt) oder `beziehungen` (mehrere, z. B. zusammengefuehrt je Quelle; 03-02c3)
    liste = [z.get("beziehung"), *(z.get("beziehungen") if isinstance(z.get("beziehungen"), list) else [])]
    for b in liste:
        if isinstance(b, dict) and b.get("art"):
            schreiber.schreibe("beziehung", {"art": b["art"], "alt": b.get("alt") or {},
                                             "neu": {"sha256": z.get("sha256"), "exemplar": kennung}})
            zahlen[f"beziehung_{b['art']}"] += 1
    return zahlen


def _ausgelagert(sicht: Sicht, schreiber: Schreiber, z: dict[str, Any], import_: dict[str, str] | None) -> int:
    """Journalzeile `auslagern` (03-05o) → Ereignis `ausgelagert` {dokument, exemplar, alt, lokal, sha256, groesse,
    behalten {exemplar, pfad, sha256}, bis_ns, gruppe}; das Exemplar fehlt danach unter der Wurzel."""
    x = sicht.x.get(str(z.get("exemplar"))) or (sicht.an(z["alt"]) if isinstance(z.get("alt"), str) else None)
    if x is None:
        return 0
    schreiber.schreibe("ausgelagert", {
        "dokument": sicht.dokument(x["exemplar"]), "exemplar": x["exemplar"], "alt": z.get("alt"),
        "kopie": z.get("neu"), "sha256": z.get("sha256"), "groesse": z.get("groesse"),
        "behalten": {"exemplar": z.get("behalten_exemplar"), "pfad": z.get("behalten"),
                     "sha256": z.get("behalten_sha256")},
        "bis_ns": int(z.get("bis_ns") or 0), "gruppe": z.get("gruppe")}, import_=import_)
    return 1


def importiere_journale(umzug_arbeit: Path, wurzel: Path | str, schreiber: Schreiber, sicht: Sicht,
                        liste: list[dict[str, Any]], vor_ns: int | None = None, ab_ns: int | None = None) -> Counter:
    """Abgeschlossene Bewegungen (`verschiebe` + `erledigt`) als `exemplar_ort`, `name`, `beziehung`.

    Import-Schluessel: Journalname und Zeilennummer (dieselbe Zeile nur einmal). `nicht_verschoben` ergibt nichts.
    `vor_ns`/`ab_ns` waehlen die Journale nach Entstehungszeit (vor bzw. ab dem Inventar).
    """
    zahlen: Counter = Counter()
    schon = importiert(liste) | importiert(schreiber.mitschrift)
    for zeit, datei, kopf, zeilen in _journale(umzug_arbeit, str(wurzel)):
        if (vor_ns is not None and zeit >= vor_ns) or (ab_ns is not None and zeit < ab_ns):
            continue
        zurueck = bool(kopf.get("zurueck_von"))
        for i, z in enumerate(zeilen):
            schluessel = f"{datei.name}:{i}"
            if z.get("art") not in ("verschiebe", "veroeffentliche", "zuruecklegen", "auslagern") \
                    or _abgeschlossen(zeilen, i) != "erledigt" or ("journal", schluessel) in schon:
                continue
            import_ = {"quelle": "journal", "schluessel": schluessel}
            if z["art"] == "auslagern":
                zahlen["ausgelagert"] += _ausgelagert(sicht, schreiber, z, import_)
                continue
            if z["art"] == "veroeffentliche":
                zahlen.update(_veroeffentlicht(sicht, schreiber, z, import_, kopf=kopf))
                continue
            if z["art"] == "zuruecklegen":
                x = sicht.an(z["neu"])
                if x is not None:
                    schreiber.schreibe("exemplar_fehlt", {"exemplar": x["exemplar"], "pfad": z["neu"]},
                                       import_=import_)
                    zahlen["zurueckgelegt"] += 1
                continue
            alt, neu, sha = z["alt"], z["neu"], z.get("sha256")
            x = _exemplar_fuer(sicht, schreiber, alt, sha, z.get("groesse"))
            rueckweg = zurueck or z.get("grund") in ("zurueck_gruppe", GRUND_RUECKNAHME)
            herkunft = z.get("herkunft") or ("zurueck" if rueckweg else "werkzeug")
            _bewegt(sicht, schreiber, x, alt, neu, "zurueck" if rueckweg else "werkzeug", herkunft,
                    import_=import_, z=z, kopf=kopf)
            zahlen["zurueck" if zurueck else "werkzeug"] += 1
            if z.get("grund") in ("doppelt", "original", "doppelt_inhalt") and z.get("behalten"):
                behalten = sicht.zuletzt_an(z["behalten"])
                schreiber.schreibe("beziehung", {
                    "art": z["grund"], "alt": {"sha256": sha, "exemplar": x["exemplar"]},
                    "neu": {"sha256": behalten["sha256"] if behalten else sha,
                            "exemplar": behalten["exemplar"] if behalten else None}})
                zahlen[f"beziehung_{z['grund']}"] += 1
    return zahlen


# --- Nachtragen ----------------------------------------------------------------------------------------------------

@contextlib.contextmanager
def _importsperre(bereich: Path) -> Iterator[None]:
    import lokal_aufbereiten as auf
    with auf._nur_ein_lauf(_ereignisordner(bereich)):
        yield


def _inventar_ns(umzug_arbeit: Path) -> int | None:
    try:
        return int(json.loads((Path(umzug_arbeit) / "inventar.json").read_text(encoding="ascii"))["erstellt_ns"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def nachtragen(bereich: Path, umzug_arbeit: Path, wurzel: Path | str | None = None) -> Counter:
    """Abgleich offener Absichten, Journale und Inventar (nach Entstehungszeit), dann das Register; unter der Sperre.

    Pflicht vor jeder Operation (Befund 2). Bewegungen des Werkzeugs erscheinen so nie als Aenderung von aussen.
    """
    import ablage_register as ar

    bereich = Path(bereich)
    wurzel = str(wurzel) if wurzel is not None else gebundene_wurzel(bereich)
    zahlen: Counter = Counter()
    with _importsperre(bereich):
        liste = lies(bereich)[0]                  # Schluessel erst nach dem Sperren pruefen
        sicht = Sicht(liste)
        with Schreiber(bereich, bereich.name, "nachtragen") as s:
            s.beobachter = sicht.wende_an
            zahlen.update(gleiche_absichten_ab(bereich, umzug_arbeit, wurzel, s, sicht, liste))
            inventar_neu = _inventar_ns(umzug_arbeit)
            zahlen.update(importiere_journale(umzug_arbeit, wurzel, s, sicht, liste, vor_ns=inventar_neu))
            zahlen.update(importiere_inventar(bereich, umzug_arbeit, s, liste + s.mitschrift))
            if inventar_neu is not None:
                zahlen.update(importiere_journale(umzug_arbeit, wurzel, s, sicht, liste, ab_ns=inventar_neu))
    conn = ar.oeffne(ar.register_fuer(bereich))
    try:
        zahlen.update(ar.aktualisiere(conn, bereich))
    finally:
        conn.close()
    return zahlen
