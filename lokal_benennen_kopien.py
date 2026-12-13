"""Benennen als Kopie und Lernen aus Nachbenennungen (Plan 02-14, Stufen 4 und 6).

    python lokal_benennen_kopien.py benennen ORDNER [--nur dokument|jede-schrift] [--anzahl N] [--neu]
    python lokal_benennen_kopien.py lernen ORDNER
    python lokal_benennen_kopien.py pruefen ORDNER

`benennen`: fuer aufbereitete Dokumente (Vorgabe: Einteilung `dokument`, gedruckt, wie die Probe) den Namen wie in
`lokal_probe` bestimmen und eine bytegleiche **Kopie** nach `lokal/benannt/<Unterordner wie im Original>/<Name>.pdf`
schreiben. Das Original bleibt unveraendert, ein Zielname wird nie ueberschrieben (bei Kollision `-2`, `-3` ...).
Ein neuer Durchlauf ersetzt eine fruehere eigene Kopie nur, wenn sich der Name aendert; die alte Kopie geht vorher
nach `lokal/benannt/.alt/<Lauf>/`, geloescht wird nichts. Ohne Namen bleibt eine fruehere Kopie, wie sie ist.
Schlechte Scans mit kaum Text (`lokal_probe.unlesbar`) werden nicht benannt, nur als `unlesbar` gezaehlt.
Eine eigene Kopie, die verschwunden ist (vom Nutzer geloescht), wird nicht neu angelegt. Der Stand liegt in
`lokal/benannt/.stand.json` (je sha256: Name, Felder, Herkunft je Feld, Zeitpunkt, Pfad der Kopie). Ein
abgebrochener Durchlauf laeuft beim naechsten Aufruf weiter; `--neu` beginnt einen neuen.

`lernen`: findet Kopien, die der Nutzer im Finder umbenannt oder in einen anderen Unterordner von `benannt/` verschoben
hat (gleicher Inhalt, anderer Ort als vom Werkzeug gesetzt). Solche Kopien gehoeren ab dann der Nutzer und werden nie
wieder angefasst. Dasselbe gilt fuer eine Kopie mit dem gruenen Finder-Etikett («Grün»/«Green»): Der Nutzer bestaetigt den
Namen, ohne ihn zu aendern (`bestaetigt=`). Faellt das Etikett spaeter weg, bleibt alles, wie es ist.
Je Umbenennung oder Bestaetigung ein Eintrag in `lokal/benannt/.gedaechtnis.json`: Name, Merkmale (wichtigste
Woerter und Briefkopf aus dem gelesenen Text), Absender, wenn er im Namen erkennbar ist, und ein Muster des Namens.
`benennen` ruft das Erkennen zuerst selbst auf.

Beim Benennen bekommt gemma die drei aehnlichsten Korrekturen als Beispiele und die bekannten Absender-
Schreibweisen. Ein Absender, den der Nutzer schon einmal umgeschrieben hat, wird lokal auf seine Schreibweise abgebildet.
Gleicher Absender und gleiche Art uebernehmen das Muster vom Nutzer (Reihenfolge, Teile, Datumsform).

Alle drei Befehle nehmen `--arbeit PFAD` (Plan 03-02a): der Stand des Aufbereitens kommt dann aus PFAD, Kopien,
Stand und Gedaechtnis liegen unter `PFAD/benannt/`; neben ORDNER entsteht nichts. Jeder Ordner entsteht ueber die
zentrale Pruefung (nie in einem Cloud-Ordner, nie in einer freigegebenen Wurzel).

`pruefen`: jede Korrektur ist eine Pruefaufgabe (ohne sich selbst im Gedaechtnis). Gezaehlt wird, wie viele Namen
genau getroffen werden und wie viele Wortteile uebereinstimmen; verglichen mit der letzten Pruefung. Wird eine
Aufgabe schlechter getroffen als vorher, endet der Aufruf mit Code 1. Ergebnis in `lokal/benannt/.pruefung.json`.

Art je Absender (Plan 03-05h T5, Befund zu Quick 261126-ofu: aus einer Mahnung wurde eine «Rechnung»): gibt es beim
Benennen kein Muster mit woertlich gleicher Art, gilt das neueste Muster desselben Absenders mit derselben
Dokumentart (`gleiche_dokumentart`: «Monatsrechnung» und «Rechnung»); sonst keines. Eine Art mit Grundwoertern
verschiedener Klassen («Mahnung zur Rechnung») wird nie vereinheitlicht. Mahn-, Inkasso- und Zahlungsaufforderungs-
Formen («Mahnrechnung», «Inkasso zur Rechnung») gehoeren zur Mahnung, Storno- und Proforma-Rechnungen sind je eine
eigene Art; keine davon ist eine Rechnung (`ABWEICHEND`). Nur der Name folgt dem Muster; das Feld
`was_ist_es` behaelt die Art des Modells. Aeltere Eintraege mit uebernommener Art (Herkunft gedaechtnis) zaehlt
`benennen` als `art_aus_vorbild`. Ein Dokument, das von sich aus keinen Namen bekommt, bekommt auch so keinen.

Namensbereinigung (03-05h A-7): `bereinige_name` entfernt doppelte Wortteile, angehaengte Adresse oder Nummer,
Fahrgestellnummer und ein Kuerzel vor dem vollen Absender, aber nur mit den Regeln in `BEREINIGEN_AKTIV` (Beleg im
Lernteil des Testsets, anfangs keine). Bliebe kein Inhalt, bleibt der Name, und `benennen` zaehlt `name_pruefen`.

Zeitraum und Datum: hat das Muster einen Zeitraum, das Dokument keinen, steht dort sein Datum als JJJJMMTT (so genau
wie vorhanden); hat das Muster ein Datum, das Dokument keines, steht dort der Zeitraum. Fehlt beides, faellt der Teil
weg. Hat das Muster beide Plaetze, springt keiner ein.

Alle Dateien unter `benannt/` enthalten Namen aus Dokumenten (0600, Ordner 0700). Der Bildschirm zeigt nur Zahlen.
Das Modell laeuft lokal in Ollama auf 127.0.0.1 (ueber `lokal_probe`).
"""

from __future__ import annotations

import contextlib
import ctypes
import datetime as kalender
import hashlib
import json
import os
import plistlib
import re
import sys
import unicodedata
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import dok_namer
import lokal_aufbereiten as auf
import lokal_benennen as lb
import lokal_probe as probe
from dok_namer import MAX_FILENAME_LENGTH, _fold, sanitize_filename, sender_key
from lokal_datum import DEUTSCH, lese_zeitraum, zeitraum_text

BENANNT = "benannt"
ALT = ".alt"
STAND = ".stand.json"
GEDAECHTNIS = ".gedaechtnis.json"
PRUEFUNG = ".pruefung.json"
SCHEMA_STAND = "dok-namer-benannt-v1"
SCHEMA_GEDAECHTNIS = "dok-namer-gedaechtnis-v1"
SCHEMA_PRUEFUNG = "dok-namer-pruefung-v1"
AUSWAHL = ("dokument", "jede-schrift")
BEISPIELE = 3
SCHREIBWEISEN_MAX = 40
WOERTER_MAX = 15
KOPF_ZEILEN = 8
ETIKETT_ATTRIBUT = "com.apple.metadata:_kMDItemUserTags"
BESTAETIGT = ("grün", "green")
# Haeufige Woerter ohne Aussage ueber das Dokument (gefaltet).
STOPPWOERTER = frozenset({
    "und", "oder", "der", "die", "das", "den", "dem", "des", "ein", "eine", "einer", "eines", "einem", "einen",
    "mit", "von", "fur", "auf", "aus", "bei", "nach", "uber", "unter", "sich", "sind", "wird", "werden", "wurde",
    "haben", "hat", "ihre", "ihr", "ihnen", "sie", "wir", "uns", "unser", "unsere", "diese", "dieser", "dieses",
    "nicht", "auch", "noch", "bitte", "sehr", "geehrte", "geehrter", "freundlichen", "grussen", "seite", "total",
    "betrag", "datum", "herr", "frau", "les", "pour", "avec", "dans", "votre", "vous", "the", "and", "for",
    "with", "your", "this", "that", "from",
})
# Grundwoerter einer Dokumentart (gefaltet): je Wort gilt der laengste Eintrag, auf den es (auch in der Mehrzahl) endet.
MEHRZAHL = ("", "e", "n", "en")
KOEPFE = tuple(sorted((_fold(w) for w in (
    "rechnung", "abrechnung", "mahnung", "zahlungserinnerung", "erinnerung", "gutschrift", "angebot", "offerte",
    "auftragsbestaetigung", "bestaetigung", "police", "vertrag", "kuendigung", "verfuegung", "auszug", "ausweis",
    "bescheinigung", "brief", "information")), key=len, reverse=True))
# Wortanfaenge (gefaltet), die aus einer «Rechnung» eine andere Dokumentart machen -> diese Art. Neben ihnen nennt
# «rechnung» nur, worauf sich das Dokument bezieht.
ABWEICHEND = {"mahn": "mahnung", "inkasso": "mahnung", "zahlungsaufforderung": "mahnung",
              "storn": "storno", "proforma": "proforma",
              "korrektur": "korrektur"}           # 03-05n: korrigierte Rechnung ist eine eigene Art (SOLL 5.5)


# --- Orte und Dateien ------------------------------------------------------------------------------------------

def benannt_ordner(ordner: Path) -> Path:
    """Ohne Arbeitsort `benannt/` neben dem Ordner (Phase 02), sonst `<Arbeitsordner>/benannt`."""
    arbeit = auf.aktueller_arbeitsort()
    return ordner.parent / BENANNT if arbeit is None else arbeit / BENANNT


def _pruefe(ordner: Path) -> Path:
    ordner = auf._pruefe_ordner(ordner)
    wurzel = benannt_ordner(ordner)
    if ordner == wurzel or wurzel in ordner.parents:
        raise auf.Abbruch("der Ordner darf nicht die Ausgabe selbst sein.")
    return ordner


def _lade(datei: Path, schema: str, leer: dict[str, Any], liste: str) -> dict[str, Any]:
    if not datei.is_file():
        return {"schema": schema, **leer}
    try:
        daten = json.loads(datei.read_text(encoding="utf-8"))
        if daten["schema"] != schema or not isinstance(daten[liste], type(leer[liste])):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        # Nie still neu anfangen: Stand und Gedaechtnis sind die Fortsetzung.
        raise auf.Abbruch(f"{datei.name} ist unlesbar oder fremd.") from None
    return daten


def lade_stand(wurzel: Path) -> dict[str, Any]:
    return _lade(wurzel / STAND, SCHEMA_STAND, {"offener_lauf": "", "dokumente": {}}, "dokumente")


def lade_gedaechtnis(wurzel: Path) -> dict[str, Any]:
    return _lade(wurzel / GEDAECHTNIS, SCHEMA_GEDAECHTNIS, {"eintraege": {}}, "eintraege")


def _sichere(datei: Path, daten: dict[str, Any]) -> None:
    auf._schreibe(datei, json.dumps(daten, indent=1).encode("ascii"))


def _sha(datei: Path) -> str:
    return hashlib.sha256(datei.read_bytes()).hexdigest()


def _kopien(wurzel: Path) -> dict[str, list[Path]]:
    """sha -> PDFs unter `benannt/` (ohne Punkt-Ordner wie `.alt`, ohne Verknuepfungen)."""
    gefunden: dict[str, list[Path]] = {}
    if not wurzel.is_dir():
        return gefunden
    for pdf in sorted(auf.alle_pdfs(wurzel)):
        with contextlib.suppress(OSError):
            gefunden.setdefault(_sha(pdf), []).append(pdf)
    return gefunden


def _attribut(pfad: Path, name: str) -> bytes | None:
    """Erweitertes Dateiattribut oder None. `os.getxattr` gibt es nur unter Linux; auf macOS ueber die libc."""
    if hasattr(os, "getxattr"):
        try:
            return os.getxattr(pfad, name, follow_symlinks=False)
        except OSError:
            return None
    if sys.platform != "darwin":
        return None
    lies = ctypes.CDLL(None, use_errno=True).getxattr
    lies.restype = ctypes.c_ssize_t
    lies.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32,
                     ctypes.c_int]
    ziel, schluessel, nicht_folgen = os.fsencode(pfad), name.encode("ascii"), 0x0001       # XATTR_NOFOLLOW
    laenge = lies(ziel, schluessel, None, 0, 0, nicht_folgen)
    if laenge <= 0:
        return None
    puffer = ctypes.create_string_buffer(laenge)
    gelesen = lies(ziel, schluessel, puffer, laenge, 0, nicht_folgen)
    return puffer.raw[:gelesen] if gelesen >= 0 else None


def hat_gruenes_etikett(pfad: Path) -> bool:
    """Finder-Etiketten: binaere plist mit Eintraegen der Form `Name\nNummer`."""
    roh = _attribut(pfad, ETIKETT_ATTRIBUT)
    if not roh:
        return False
    try:
        etiketten = plistlib.loads(roh)
    except Exception:  # noqa: BLE001 - ein kaputtes Attribut bestaetigt nichts
        return False
    return isinstance(etiketten, list) and any(
        isinstance(e, str) and unicodedata.normalize("NFC", e.split("\n")[0]).casefold() in BESTAETIGT
        for e in etiketten)


def _ordner_anlegen(wurzel: Path, teile: tuple[str, ...]) -> Path:
    """Jede Stufe privat und keine Verknuepfung."""
    pfad = wurzel
    auf._privater_ordner(pfad)
    for teil in teile:
        pfad = pfad / teil
        auf._privater_ordner(pfad)
    return pfad


def _freie_datei(ordner: Path, name: str) -> tuple[Path, int]:
    """Legt die Datei exklusiv an (nie ueberschreiben); bei Kollision `-2`, `-3` ..."""
    stamm = Path(sanitize_filename(name)).stem
    for nr in range(1, 10_000):
        marke = "" if nr == 1 else f"-{nr}"
        kurz = stamm[: MAX_FILENAME_LENGTH - len(".pdf") - len(marke)].rstrip("-") or "unknown"
        ziel = ordner / f"{kurz}{marke}.pdf"
        try:
            fd = os.open(ziel, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        except FileExistsError:
            continue
        return ziel, fd
    raise auf.Abbruch("kein freier Dateiname.")


def schreibe_kopie(pdf: Path, sha: str, wurzel: Path, unter: tuple[str, ...], name: str) -> Path:
    """Bytegleiche Kopie; prueft vorher, dass das Original noch denselben Inhalt hat."""
    daten = pdf.read_bytes()
    if hashlib.sha256(daten).hexdigest() != sha:
        raise auf.WerkzeugFehler("Datei hat sich geaendert")
    ziel, fd = _freie_datei(_ordner_anlegen(wurzel, unter), name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(daten)
    except BaseException:
        ziel.unlink(missing_ok=True)
        raise
    return ziel


def zur_seite(wurzel: Path, kopie: Path, lauf: str) -> Path:
    """Alte eigene Kopie nach `.alt/<Lauf>/<gleicher Pfad>`; nie ueberschreiben, nie loeschen."""
    rel = kopie.relative_to(wurzel)
    ordner = _ordner_anlegen(wurzel, (ALT, lauf, *rel.parent.parts))
    ziel, nr = ordner / rel.name, 1
    while ziel.exists() or ziel.is_symlink():
        nr += 1
        ziel = ordner / f"{rel.stem}-{nr}{rel.suffix}"
    os.rename(kopie, ziel)
    return ziel


def unterordner(ordner: Path, pdf: Path) -> tuple[str, ...]:
    """Wie im Original (Trennen entfaellt seit 03-05b: `getrennt` ist ein gewoehnlicher Unterordner)."""
    basis = ordner if ordner in pdf.parents else ordner.parent
    return pdf.relative_to(basis).parent.parts


# --- Merkmale und Aehnlichkeit ---------------------------------------------------------------------------------

def _woerter(text: str, mindestens: int) -> list[str]:
    return [w for w in lb._gefaltet(text) if len(w) >= mindestens and not w.isdigit() and w not in STOPPWOERTER]


def merkmale(seiten: list[str]) -> dict[str, list[str]]:
    """Wichtigste Woerter des ganzen Textes und die Woerter des Briefkopfs (erste Zeilen der ersten Textseite)."""
    zaehler = Counter(w for t in seiten for w in _woerter(t, 4))
    woerter = [w for w, _ in sorted(zaehler.items(), key=lambda p: (-p[1], p[0]))[:WOERTER_MAX]]
    erste = next((t for t in seiten if t.strip()), "")
    zeilen = [z for z in erste.splitlines() if z.strip()][:KOPF_ZEILEN]
    kopf = sorted(set(_woerter("\n".join(zeilen), 3)))
    return {"woerter": woerter, "kopf": kopf}


def _jaccard(a: list[str], b: list[str]) -> float:
    x, y = set(a), set(b)
    return len(x & y) / len(x | y) if x | y else 0.0


def aehnlichkeit(a: dict[str, list[str]], b: dict[str, list[str]]) -> float:
    return _jaccard(a.get("woerter", []), b.get("woerter", [])) + _jaccard(a.get("kopf", []), b.get("kopf", []))


# --- Muster eines Namens ---------------------------------------------------------------------------------------

def _teile(wert: str) -> list[str]:
    """Ein Wert in der Form des Dateinamens, als Wortteile."""
    if not str(wert or "").strip():
        return []
    stamm = sanitize_filename(lb._umlaute(str(wert)))[: -len(".pdf")]
    return [] if stamm == "unknown" else [t for t in stamm.split("-") if t]


def _gleich(a: list[str], b: list[str]) -> bool:
    return [_fold(x) for x in a] == [_fold(x) for x in b]


# Datumsformen: Name -> (noetige Stellen, Teile aus JJJJ[MM[TT]]).
DATUMSFORMEN: dict[str, tuple[int, Any]] = {
    "JJJJ-MM-TT": (8, lambda d: [d[:4], d[4:6], d[6:8]]),
    "TT-MM-JJJJ": (8, lambda d: [d[6:8], d[4:6], d[:4]]),
    "JJJJ-MM": (6, lambda d: [d[:4], d[4:6]]),
    "MM-JJJJ": (6, lambda d: [d[4:6], d[:4]]),
    "JJJJMMTT": (8, lambda d: [d[:8]]),
    "JJJJMM": (6, lambda d: [d[:6]]),
    "JJJJ": (4, lambda d: [d[:4]]),
}


def datum_in_form(datum: str, form: str) -> list[str]:
    """Das Datum in Nutzer-Form; reicht die Genauigkeit nicht, so genau wie vorhanden; kein Datum: wie geliefert."""
    if not datum:
        return []
    if not probe._ist_datum(datum):
        return _teile(datum)
    stellen, teile = DATUMSFORMEN.get(form, (99, None))
    return teile(datum) if len(datum) >= stellen else [datum]


def absender_im_namen(teile: list[str], felder: dict[str, str]) -> tuple[int, int] | None:
    """(Anfang, Ende) des Absenders in Nutzer-Namen: der Absender des Werkzeugs, sonst was vor der Art steht."""
    absender = _teile(felder.get("absender", ""))
    gefaltet = [_fold(t) for t in teile]
    schluessel = sender_key(" ".join(absender)) if absender else ""
    for laenge in range(min(len(absender), len(teile)), 0, -1):          # «Talblick-Energie-AG» -> «Talblick»
        for anfang in range(len(teile) - laenge + 1):
            stueck = teile[anfang:anfang + laenge]
            if _gleich(stueck, absender[:laenge]) or (schluessel and sender_key(" ".join(stueck)) == schluessel):
                return anfang, anfang + laenge
    art = [_fold(t) for t in _teile(felder.get("was_ist_es", ""))]
    if art and felder.get("gruppe") != "erinnerung":
        for anfang in range(1, len(teile) - len(art) + 1):
            if gefaltet[anfang:anfang + len(art)] == art:
                return 0, anfang
    return None


def baue_muster(stamm: str, felder: dict[str, str]) -> tuple[list[str], str]:
    """Nutzer-Name als Muster: Absender und Art bleiben in seiner Schreibweise, Titel, Person, Zeitraum und Datum
    werden Platzhalter. Freie Woerter werden zum Titel. Gibt (Muster, Absender in Nutzer-Schreibweise) zurueck.
    """
    teile = [t for t in stamm.split("-") if t]
    belegt: list[str | None] = [None] * len(teile)

    def setze(anfang: int, ende: int, platz: str) -> None:
        belegt[anfang] = platz
        for i in range(anfang + 1, ende):
            belegt[i] = ""

    def suche(stueck: list[str]) -> int | None:
        for anfang in range(len(teile) - len(stueck) + 1):
            if all(b is None for b in belegt[anfang:anfang + len(stueck)]) and \
                    _gleich(teile[anfang:anfang + len(stueck)], stueck):
                return anfang
        return None

    absender = ""
    if (stelle := absender_im_namen(teile, felder)) is not None:
        absender = " ".join(teile[stelle[0]:stelle[1]])
        for i in range(*stelle):
            belegt[i] = "="
    kandidaten: list[tuple[str, list[str]]] = []
    datum = felder.get("datum", "")
    if probe._ist_datum(datum):
        kandidaten += [(f"{{datum:{form}}}", teile_von(datum)) for form, (stellen, teile_von) in DATUMSFORMEN.items()
                       if len(datum) >= stellen]
    if (spanne := lese_zeitraum(felder.get("zeitraum", ""))) is not None:
        kandidaten.append(("{zeitraum}", _teile(zeitraum_text(spanne))))
    kandidaten += [("{titel}", _teile(felder.get("titel", ""))), ("{person}", _teile(felder.get("person", ""))),
                   ("=", _teile(felder.get("was_ist_es", "")))]
    art_da = False
    for platz, stueck in sorted(kandidaten, key=lambda k: -len(k[1])):
        if stueck and not (platz.startswith("{datum") and any((b or "").startswith("{datum") for b in belegt)) \
                and (anfang := suche(stueck)) is not None:
            setze(anfang, anfang + len(stueck), platz)
            if platz == "=":                               # die Art bleibt woertlich: jedes ihrer Woerter
                belegt[anfang:anfang + len(stueck)] = [platz] * len(stueck)
                art_da = True
    # Der Name kann das Grundwort tragen, das Feld eine Schreibvariante («Rechnung» / «Monatsrechnung»).
    if not art_da and (kopf := _kopf(_art(felder))) in KOEPFE:
        belegt = ["=" if b is None and _kopf(_art({"was_ist_es": t})) == kopf else b
                  for t, b in zip(teile, belegt, strict=True)]
    # Ein Datum, das das Werkzeug anders gelesen hat: an der Form erkennen, nicht als Titel nehmen.
    if not any((b or "").startswith("{datum") for b in belegt):
        for i, t in enumerate(teile):
            if belegt[i] is None and re.fullmatch(r"(?:19|20)\d{2}(?:\d{2}(?:\d{2})?)?", t):
                folgend = [j for j in range(i + 1, min(i + 3, len(teile)))
                           if belegt[j] is None and re.fullmatch(r"\d{2}", teile[j])]
                folgend = folgend if folgend == list(range(i + 1, i + 1 + len(folgend))) else []
                form = {8: "JJJJMMTT", 6: "JJJJMM", 4: ("JJJJ", "JJJJ-MM", "JJJJ-MM-TT")[len(folgend)]}[len(t)]
                setze(i, i + 1 + (len(folgend) if len(t) == 4 else 0), f"{{datum:{form}}}")
                break
    muster: list[str] = []
    titel_da = "{titel}" in belegt
    for t, b in zip(teile, belegt, strict=True):
        if b == "=":
            muster.append(t)
        elif b:
            muster.append(b)
        elif b is None:
            if t.isdigit():
                continue                               # einzelne Zahlen sagen nichts ueber andere Dokumente
            if not titel_da:
                muster.append("{titel}")
                titel_da = True
            elif muster[-1:] != ["{titel}"]:
                muster.append(t)
    # Zusammenhaengende freie Woerter bilden einen einzigen Titel.
    gekuerzt = [m for i, m in enumerate(muster) if not (m == "{titel}" and muster[i - 1:i] == ["{titel}"])]
    return gekuerzt, absender


def _zeitraum_teile(felder: dict[str, str]) -> list[str]:
    spanne = lese_zeitraum(felder.get("zeitraum", ""))
    return _teile(zeitraum_text(spanne)) if spanne else []


def fuelle_muster(muster: list[str], felder: dict[str, str]) -> str:
    """Zeitraum und Datum springen fuereinander ein, wenn das Muster nur den einen Platz hat und ein Wert fehlt. Hat
    das Muster nur den Platz fuer den Zeitraum, folgt ihm ein volles Datum JJJJMMTT (03-05x, R20 aufgehoben)."""
    datum_platz = any(m.startswith("{datum:") for m in muster)
    teile: list[str] = []
    for m in muster:
        if m.startswith("{datum:"):
            ersatz = [] if "{zeitraum}" in muster else _zeitraum_teile(felder)
            teile += datum_in_form(felder.get("datum", ""), m[len("{datum:"):-1]) or ersatz
        elif m == "{zeitraum}":
            datum = [] if datum_platz else datum_in_form(felder.get("datum", ""), "JJJJMMTT")
            zeit = _zeitraum_teile(felder)
            teile += (zeit + [d for d in datum if re.fullmatch(r"\d{8}", d)]) if zeit else datum
        elif m in ("{titel}", "{person}"):
            teile += _teile(felder.get(m[1:-1], ""))
        else:
            teile.append(m)
    return sanitize_filename("-".join(teile) + ".pdf") if teile else ""


# --- Benennen mit Gedaechtnis ----------------------------------------------------------------------------------

@contextlib.contextmanager
def _auftrag_mit(zusatz: str) -> Iterator[None]:
    """`lokal_probe.benenne` liest den Auftrag beim Aufruf; der Zusatz gilt nur fuer diesen einen Aufruf."""
    alt = probe.AUFTRAG
    probe.AUFTRAG = alt + zusatz
    try:
        yield
    finally:
        probe.AUFTRAG = alt


def _art(felder: dict[str, str]) -> str:
    return " ".join(lb._gefaltet(felder.get("was_ist_es", "")))


def _kopf(art: str) -> str:
    """Grundwort einer gefalteten Art: die einzige vorkommende Klasse aus `KOEPFE`, ohne Klasse das letzte Wort.
    Leer ohne Art oder bei mehr als einer Klasse («mahnung zur rechnung»). Ein Wort aus `ABWEICHEND` setzt seine
    Klasse, und «rechnung» zaehlt dann nicht («mahnrechnung», «storno rechnung», «inkasso zur rechnung»).
    """
    woerter = art.replace("pro forma", "proforma").split()
    klassen, abweichend = set(), set()
    for w in woerter:
        kopf = next((k for k in KOEPFE if w.endswith(tuple(k + m for m in MEHRZAHL))), "")
        anders = next((klasse for anfang, klasse in ABWEICHEND.items() if w.startswith(anfang)), "")
        if anders and w not in {kopf + m for m in MEHRZAHL}:  # das blosse Grundwort («mahnung») ist ein Kopf
            abweichend.add(anders)
        elif kopf:
            klassen.add(kopf)
    if abweichend:
        klassen = (klassen - {"rechnung"}) | abweichend
    if len(klassen) > 1:
        return ""
    return next(iter(klassen), woerter[-1] if woerter else "")


def dokumentklasse(art: str) -> str:
    """Oeffentliche Huelle um `_kopf` (03-05n N-1): Klasse einer Art, wie das Modell sie liest (ungefaltet)."""
    return _kopf(_art({"was_ist_es": art}))


# --- Namensbereinigung (03-05h A-7, Nachfuehrung N-1 bis N-4) ------------------------------------------------------

BEREINIGUNG_REGELN = ("doppelt", "adresse", "nummer", "fahrgestellnummer", "kuerzel_doppelt")
PRUEFREGELN = BEREINIGUNG_REGELN[1:]       # was `name_meldungen` meldet (A-7)
# N-1: eine Regel entfernt erst, wenn `testset messen` im Teil `lern` Faelle zeigt, in denen Nutzer-Name den entfernten
# Teil nicht hat (Zeile `Name bereinigt`). Bis dahin zaehlt sie nur und aendert keinen Namen. Eine Regel aufnehmen
# heisst: hier eintragen und `ablage_entscheidung.LOGIK_ORT` erhoehen.
BEREINIGEN_AKTIV: frozenset[str] = frozenset()
_MONATSNAMEN = frozenset(_fold(m) for m in DEUTSCH)
_ZEITWOERTER = frozenset({"quartal", "halbjahr", "semester"})
_ADRESSMUSTER = tuple(muster for muster, label in dok_namer.REDACTION_PATTERNS if label == "[ADRESSE]")
# Postleitzahl mit Ort; 19xx und 20xx bleiben, dort stehen Jahre (die volle Strassenadresse darf auch sie enthalten).
_PLZ_ORT = re.compile(r"(?<![^ ])(?!(?:19|20)\d\d)[1-9]\d{3} [A-ZÄÖÜ][a-zäöüéè]{2,}(?![^ ])")
_FAHRGESTELL = re.compile(r"(?=.*\d)(?=.*[A-Z])[A-HJ-NPR-Z0-9]{17}")


def _ist_zeitteil(teile: list[str], i: int) -> bool:
    """Gehoert das Wort zu Datum oder Zeitraum (Formen aus 03-05x)? Solche Teile bleiben immer (N-4)."""
    t, f = teile[i], _fold(teile[i])
    if re.fullmatch(r"(?:19|20)\d\d(?:(?:0[1-9]|1[0-2]))?", t) or f in _MONATSNAMEN or f in _ZEITWOERTER:
        return True
    if re.fullmatch(r"(?:19|20)\d{6}", t):                     # JJJJMMTT: nur ein Kalendertag schuetzt
        with contextlib.suppress(ValueError):
            return bool(kalender.date(int(t[:4]), int(t[4:6]), int(t[6:])))
        return False
    return bool(re.fullmatch(r"[1-4]", t)) and i + 1 < len(teile) and _fold(teile[i + 1]) in _ZEITWOERTER


def _geschuetzt(teile: list[str], felder: dict[str, str]) -> tuple[set[int], set[int]]:
    """(Absender und Person, Datum und Zeitraum) als Wortnummern des Namens."""
    feste: set[int] = set()
    if (stelle := absender_im_namen(teile, felder)) is not None:
        feste.update(range(*stelle))
    person = {_fold(w) for w in _teile(felder.get("person", ""))}
    feste.update(i for i, w in enumerate(teile) if _fold(w) in person)
    return feste, {i for i in range(len(teile)) if _ist_zeitteil(teile, i)}


def _adressen(teile: list[str], feste: set[int]) -> set[int]:
    text, stellen, pos = " ".join(teile), [], 0
    for w in teile:
        stellen.append((pos, pos + len(w)))
        pos += len(w) + 1
    treffer: set[int] = set()
    for muster in (*_ADRESSMUSTER, _PLZ_ORT):
        for m in muster.finditer(text):
            worte = {i for i, (a, b) in enumerate(stellen) if a < m.end() and b > m.start()}
            if not worte & feste and not any(_fold(teile[i]) in _MONATSNAMEN for i in worte):
                treffer |= worte
    return treffer


def _funde(teile: list[str], felder: dict[str, str]) -> dict[str, set[int]]:
    """Je Regel die Wortnummern, die sie entfernen wuerde (nur Regeln mit Fund)."""
    feste, zeit = _geschuetzt(teile, felder)
    frei = [i for i in range(len(teile)) if i not in feste and i not in zeit]
    gefaltet = [_fold(w) for w in teile]
    funde = {
        "doppelt": {i for i in frei if len(gefaltet[i]) >= 4 and any(
            j != i and gefaltet[i] in gefaltet[j] and (len(gefaltet[j]) > len(gefaltet[i]) or j < i) for j in frei)},
        "adresse": _adressen(teile, feste),
        "fahrgestellnummer": {i for i in frei if _FAHRGESTELL.fullmatch(teile[i])},
    }
    funde["nummer"] = {i for i in frei if re.search(r"\d{6}", teile[i])} - funde["fahrgestellnummer"] \
        - funde["adresse"]
    # Kuerzel vor dem vollen Absender: «TEW» vor «Talblick Energie Werke».
    erstes = teile[0] if teile else ""
    funde["kuerzel_doppelt"] = {0} if re.fullmatch(r"[A-ZÄÖÜ]{2,5}", erstes) and len(teile) > len(erstes) \
        and "".join(w[:1].upper() for w in teile[1:1 + len(erstes)]) == erstes else set()
    return {regel: funde[regel] for regel in BEREINIGUNG_REGELN if funde[regel]}


def _wortteile(name: str) -> list[str]:
    return [w for w in (name[:-4] if name.lower().endswith(".pdf") else name).split("-") if w]


def name_meldungen(name: str, felder: dict[str, str]) -> list[str]:
    """Welche Pruefregeln (adresse, nummer, fahrgestellnummer, kuerzel_doppelt) an diesem Namen anschlagen, aktiv
    oder nicht. Nur fuer vom Werkzeug gebaute Namen."""
    return [r for r in _funde(_wortteile(name), felder) if r in PRUEFREGELN]


def entfernte_teile(name: str, felder: dict[str, str], regel: str) -> list[str]:
    """Die Wortteile, die `regel` allein entfernen wuerde (Zaehler in `testset messen`, N-1)."""
    teile = _wortteile(name)
    return [teile[i] for i in sorted(_funde(teile, felder).get(regel, set()))]


def bereinige_name(name: str, felder: dict[str, str],
                   regeln: frozenset[str] | None = None) -> tuple[str, list[str], list[str]]:
    """(Name, angewandte Regeln, Meldungen) nach den aktiven Regeln (Vorgabe `BEREINIGEN_AKTIV`). Absender, Person,
    Datum und Zeitraum bleiben; nur das Kuerzel vor dem vollen Absender faellt aus dem Absender-Teil. Bliebe danach
    kein Inhaltskern, bleibt der Name wie er ist und die Regeln stehen in den Meldungen (dann ist er unsicher).
    """
    aktiv = BEREINIGEN_AKTIV if regeln is None else regeln
    teile = _wortteile(name)
    funde = {r: i for r, i in _funde(teile, felder).items() if r in aktiv}
    if not funde:
        return name, [], []
    weg = set().union(*funde.values())
    feste, zeit = _geschuetzt(teile, felder)
    if not [i for i in range(len(teile)) if i not in weg | feste | zeit]:
        return name, [], list(funde)
    rest = "-".join(w for i, w in enumerate(teile) if i not in weg)
    return sanitize_filename(f"{rest}.pdf"), list(funde), []


def zusammensetzen(felder: dict[str, str], absender: str | None = None, titel: str | None = None) -> str:
    """Der Name aus `zusammensetzen_mit_meldungen`, ohne die Meldungen."""
    return zusammensetzen_mit_meldungen(felder, absender, titel)[0]


def zusammensetzen_mit_meldungen(felder: dict[str, str], absender: str | None = None,
                                 titel: str | None = None) -> tuple[str, list[str]]:
    """(Name, Meldungen): `_gebaut`, danach die aktiven Bereinigungsregeln (03-05h A-7, N-3)."""
    name = _gebaut(felder, absender, titel)
    if not name:
        return name, []
    name, _angewandt, meldungen = bereinige_name(name, {**felder, **({"absender": absender} if absender else {})})
    return name, meldungen


def _gebaut(felder: dict[str, str], absender: str | None = None, titel: str | None = None) -> str:
    """Name aus gespeicherten Feldern, ohne Modell (03-05n N-4): `absender` (kanonische Form) und `titel` (Titel je
    Firma und Art) ersetzen das Feld bzw. den Inhaltskern (Art und Titel des Modells). Die Person (R21, Vorname, wenn
    das Modell ihn im Titel nannte), der Zeitraum und dahinter das Datum bleiben (03-05x, R20 aufgehoben); ohne Titel
    wie `lokal_probe.baue_name`.
    """
    f = {**felder, **({"absender": absender} if absender else {})}
    if titel is None:
        return probe.baue_name(f)
    if f.get("gruppe") == "nichts_erkennbar":
        return ""
    vorher = f"{felder.get('was_ist_es', '')} {felder.get('titel', '')}"
    zeitraum = lese_zeitraum(f.get("zeitraum", ""))
    if zeitraum and not probe.zeitraum_in_den_namen(f, f"{vorher} {titel}"):
        zeitraum = None
    vorname = (str(f.get("person") or "").split() or [""])[0]
    mit_person = bool(vorname) and (f.get("gruppe") == "erinnerung"
                                    or _fold(vorname) in lb._gefaltet(str(felder.get("titel") or "")))
    teile = [] if f.get("gruppe") == "erinnerung" else [str(f.get("absender") or "")]
    teile += [titel, vorname if mit_person else ""]
    gesehen: list[str] = []
    for teil in teile:
        if teil and teil.lower() not in (g.lower() for g in gesehen):
            gesehen.append(teil)
    if not gesehen:
        return ""
    gesehen += probe.zeitraum_und_datum(zeitraum, str(f.get("datum") or ""))
    return sanitize_filename(lb._umlaute("-".join(gesehen)) + ".pdf")


def gleiche_dokumentart(a: str, b: str) -> bool:
    """Woertlich gleich (gefaltet) oder Schreibvarianten mit demselben Grundwort."""
    a, b = (_art({"was_ist_es": x}) for x in (a, b))
    return bool(a and b) and (a == b or bool(_kopf(a)) and _kopf(a) == _kopf(b))


def waehle_vorbild(vom_absender: list[dict[str, Any]], art: str) -> dict[str, Any] | None:
    """Aus Nutzer-Mustern desselben Absenders: gleiche Art; sonst dieselbe Dokumentart. Je das neueste."""
    mit_art = [(a, e) for e in vom_absender if (a := _art(e.get("felder", {})))]
    passend = ([e for a, e in mit_art if a == art]
               or [e for a, e in mit_art if gleiche_dokumentart(a, art)])
    return max(passend, key=lambda e: e.get("zeit", ""), default=None)


def schreibweisen(eintraege: list[dict[str, Any]]) -> dict[str, str]:
    """Absender-Schluessel -> Nutzer-Schreibweise; auch die fruehere Schreibweise des Werkzeugs zeigt dorthin."""
    karte: dict[str, str] = {}
    for e in sorted(eintraege, key=lambda e: e.get("zeit", "")):
        if not e.get("absender"):
            continue
        for alt in (e["absender"], e.get("felder", {}).get("absender", "")):
            if schluessel := sender_key(alt):
                karte[schluessel] = e["absender"]
    return karte


def zusatz(beispiele: list[dict[str, Any]], namen: list[str]) -> str:
    text = ""
    if beispiele:
        text += ("\nSo hat der Nutzer ähnliche Dokumente benannt (Vorbild für Form, Wahl der Teile und Schreibweise; "
                 "Angaben nur übernehmen, wenn sie in diesem Dokument stehen):\n"
                 + "".join(f"- {Path(e['name']).stem}\n" for e in beispiele))
    if namen:
        text += ("Bekannte Schreibweisen von Absendern (verwenden, wenn derselbe Absender gemeint ist): "
                 + "; ".join(namen[:SCHREIBWEISEN_MAX]) + "\n")
    return text


def benenne(bilder: list[str], text: str, paare: list[tuple[str, str]], gedaechtnis: dict[str, Any],
            ausser: str = "") -> dict[str, Any]:
    """Wie die Probe, mit den drei aehnlichsten Korrekturen und den bekannten Schreibweisen im Auftrag.

    Danach lokal: Absender auf Nutzer-Schreibweise; bei gleichem Absender und gleicher Dokumentart nach seinem Muster
    (`waehle_vorbild`). Die Felder behalten die Art des Modells.
    """
    eintraege = [e for sha, e in gedaechtnis["eintraege"].items() if sha != ausser]
    eigene = merkmale([gelesen for gelesen, _ in paare])
    rang = sorted(((aehnlichkeit(eigene, e), e.get("zeit", ""), e) for e in eintraege),
                  key=lambda r: (-r[0], r[1]))
    beispiele = [e for wert, _, e in rang if wert > 0][:BEISPIELE]
    karte = schreibweisen(eintraege)
    with _auftrag_mit(zusatz(beispiele, sorted(set(karte.values())))):
        ergebnis = probe.benenne(bilder, text, paare)
    herkunft = {k: "modell" if ergebnis["felder"].get(k) else "" for k in probe.FELDER}
    herkunft.update({k: ergebnis.get(f"{k}_weg", "") for k in probe.ERSETZBAR})
    if ergebnis["status"] == "fehler":
        return {**ergebnis, "herkunft": herkunft, "beispiele": len(beispiele)}
    felder = dict(ergebnis["felder"])
    schluessel = sender_key(felder.get("absender", ""))
    if schluessel in karte and karte[schluessel] != felder["absender"]:
        felder["absender"], herkunft["absender"] = karte[schluessel], "gedaechtnis"
    name, woher = probe.baue_name(felder), "beispiele" if beispiele else "modell"
    vom_absender = [e for e in eintraege if e.get("muster") and schluessel
                    and schluessel in (sender_key(e.get("absender", "")),
                                       sender_key(e.get("felder", {}).get("absender", "")))]
    vorbild = waehle_vorbild(vom_absender, _art(felder))
    # Eine fremde Art darf aus einem Dokument ohne eigenen Namen keinen machen.
    if vorbild and (name or _art(vorbild["felder"]) == _art(felder)) \
            and (nach_muster := fuelle_muster(vorbild["muster"], felder)):
        name, woher = nach_muster, "muster"
    herkunft["name"] = woher if name else ""
    meldungen: list[str] = []
    if name:                                  # 03-05h A-7: auch Namen nach Nutzer-Muster sind Werkzeugnamen
        name, _angewandt, meldungen = bereinige_name(name, felder)
    if meldungen:
        herkunft["name_meldungen"] = ",".join(meldungen)
    return {**ergebnis, "status": "benannt" if name else "ohne_namen", "name": name, "felder": felder,
            "herkunft": herkunft, "beispiele": len(beispiele), "meldungen": meldungen}


# --- Lernen ----------------------------------------------------------------------------------------------------

def _jetzt() -> str:
    return kalender.datetime.now().isoformat(timespec="seconds")


def gedaechtnis_eintrag(sha: str, e: dict[str, Any], name: str, seiten: list[str]) -> dict[str, Any]:
    felder = e.get("felder", {})
    muster, absender = baue_muster(Path(name).stem, felder)
    return {"name": name, "werkzeug_name": e.get("vorschlag", ""), "felder": felder, "absender": absender,
            "art": felder.get("was_ist_es", ""), "muster": muster, **merkmale(seiten),
            "ordner": str(Path(e["kopie"]).parent.as_posix()), "zeit": _jetzt()}


def erkenne(ordner: Path, stand: dict[str, Any], gedaechtnis: dict[str, Any]) -> Counter:
    """Umbenannte, verschobene oder gruen bestaetigte Kopien gehoeren ab jetzt der Nutzer; Umbenennungen und
    Bestaetigungen kommen ins Gedaechtnis.
    """
    wurzel = benannt_ordner(ordner)
    kopien = _kopien(wurzel)
    ziel = auf.ausgabe_ordner(ordner)
    dokumente = auf.lade_stand(ordner)["dokumente"] if (ziel / "stand.json").is_file() else {}
    zahlen: Counter = Counter()
    for sha, e in stand["dokumente"].items():
        if not e.get("kopie"):
            continue
        orte = kopien.get(sha, [])
        bisher = wurzel / e["kopie"]
        if bisher in orte:
            neu = bisher
        elif orte:
            zahlen["mehrfach"] += len(orte) > 1
            neu = orte[0]
        else:
            zahlen["verschwunden"] += 1
            continue
        umbenannt = neu.name != bisher.name
        # Das Etikett zaehlt nur einmal: ein vorhandener Eintrag behaelt Muster und Zeit.
        bestaetigt = not umbenannt and sha not in gedaechtnis["eintraege"] and hat_gruenes_etikett(neu)
        if neu != bisher:
            e.update(kopie=neu.relative_to(wurzel).as_posix(), von_nutzer=True)
            zahlen["verschoben"] += not (umbenannt or bestaetigt)
        if not (umbenannt or bestaetigt):
            continue
        e.update(name=neu.name, von_nutzer=True)
        aufbereitet = dokumente.get(sha) or {}
        seiten = auf.lade_texte(ziel, sha, len(aufbereitet.get("seiten", []))) if aufbereitet else []
        gedaechtnis["eintraege"][sha] = gedaechtnis_eintrag(sha, e, neu.name, seiten)
        zahlen["umbenannt" if umbenannt else "bestaetigt"] += 1
    return zahlen


def lernen(ordner: Path, arbeit: Path | None = None) -> Counter:
    if arbeit is not None:
        with auf.arbeitsort(ordner, arbeit):
            return lernen(ordner)
    ordner = _pruefe(ordner)
    wurzel = benannt_ordner(ordner)
    if not (wurzel / STAND).is_file():
        raise auf.Abbruch("noch keine benannten Kopien.")
    stand, gedaechtnis = lade_stand(wurzel), lade_gedaechtnis(wurzel)
    zahlen = erkenne(ordner, stand, gedaechtnis)
    _sichere(wurzel / GEDAECHTNIS, gedaechtnis)
    _sichere(wurzel / STAND, stand)
    print(f"umbenannt={zahlen['umbenannt']} bestaetigt={zahlen['bestaetigt']} verschoben={zahlen['verschoben']} "
          f"verschwunden={zahlen['verschwunden']} "
          f"mehrfach={zahlen['mehrfach']} gedaechtnis={len(gedaechtnis['eintraege'])} "
          f"von_nutzer={sum(1 for e in stand['dokumente'].values() if e.get('von_nutzer'))}")
    return zahlen


# --- Benennen --------------------------------------------------------------------------------------------------

def gewaehlt(eintrag: dict[str, Any], nur: str) -> bool:
    if nur == "dokument":
        return probe.passt(eintrag)
    return (eintrag.get("einteilung") == "dokument" and not eintrag.get("offen")
            and eintrag.get("gruppe") not in ("fehler", "leer") and eintrag.get("urteil") != "ohne_text")


def _kandidaten(ordner: Path, nur: str) -> list[tuple[str, Path, dict[str, Any]]]:
    dokumente = auf.lade_stand(ordner)["dokumente"]
    liste = []
    for sha, pdf in auf._finde_pdfs(ordner, Counter()).items():
        eintrag = dokumente.get(sha)
        if eintrag is not None and gewaehlt(eintrag, nur):
            liste.append((sha, pdf, eintrag))
    return sorted(liste, key=lambda k: str(k[1]))


def _ablegen(ordner: Path, sha: str, pdf: Path, alt: dict[str, Any] | None, ergebnis: dict[str, Any],
             lauf: str) -> tuple[str, dict[str, Any]]:
    """Kopie anlegen oder ersetzen. Gibt (was geschah, neuer Eintrag) zurueck."""
    wurzel = benannt_ordner(ordner)
    eintrag = {**(alt or {}), "status": ergebnis["status"], "lauf": lauf, "von_nutzer": False,
               "quelle": auf._ort(ordner.parent, pdf)}
    if ergebnis["status"] != "benannt":
        status = ergebnis["status"]
        return (status if status in ("ohne_namen", "unlesbar") else "fehler"), eintrag
    eintrag.update(felder=ergebnis["felder"], herkunft=ergebnis["herkunft"],
                   # Plan 03-02c2: die Pruefantworten, damit die Ablage den Namen nach der Tabelle uebernehmen kann.
                   pruefung=ergebnis.get("pruefung", {}), gestrichen=ergebnis.get("gestrichen", []),
                   meldungen=ergebnis.get("meldungen", []),
                   zweiter_blick=ergebnis.get("zweiter_blick", False))
    if alt and alt.get("kopie"):
        bisher = wurzel / alt["kopie"]
        eigene = bisher.is_file() and not bisher.is_symlink() and _sha(bisher) == sha
        if not eigene:
            return "kopie_fehlt", eintrag           # vom Nutzer entfernt: nicht neu anlegen
        if alt.get("vorschlag") == ergebnis["name"]:
            return "unveraendert", eintrag
        zur_seite(wurzel, bisher, lauf)
        was = "ersetzt"
    else:
        was = "neu"
    kopie = schreibe_kopie(pdf, sha, wurzel, unterordner(ordner, pdf), ergebnis["name"])
    eintrag.update(name=kopie.name, vorschlag=ergebnis["name"], kopie=kopie.relative_to(wurzel).as_posix(),
                   zeit=_jetzt())
    return was, eintrag


def _neuer_lauf(stand: dict[str, Any]) -> str:
    """Zeitstempel; zwei Laeufe in derselben Sekunde bekommen verschiedene Kennungen."""
    basis = kalender.datetime.now().strftime("%Y%m%d-%H%M%S")
    benutzt = {e.get("lauf") for e in stand["dokumente"].values()} | {stand.get("offener_lauf")}
    kennung, nr = basis, 1
    while kennung in benutzt:
        nr += 1
        kennung = f"{basis}-{nr}"
    return kennung


def benennen(ordner: Path, nur: str = "dokument", anzahl: int | None = None, neu: bool = False,
             arbeit: Path | None = None) -> Counter:
    if arbeit is not None:
        with auf.arbeitsort(ordner, arbeit):
            return benennen(ordner, nur, anzahl, neu)
    ordner = _pruefe(ordner)
    ziel = auf.ausgabe_ordner(ordner)
    kandidaten = _kandidaten(ordner, nur)
    if not kandidaten:
        raise auf.Abbruch("kein passendes aufbereitetes Dokument.")
    if not auf.Modell().da:
        raise auf.Abbruch("gemma ist nicht erreichbar (Ollama auf 127.0.0.1).")
    wurzel = benannt_ordner(ordner)
    auf._privater_ordner(wurzel)
    stand, gedaechtnis = lade_stand(wurzel), lade_gedaechtnis(wurzel)
    zahlen = erkenne(ordner, stand, gedaechtnis)
    _sichere(wurzel / GEDAECHTNIS, gedaechtnis)
    if neu or not stand.get("offener_lauf"):
        stand["offener_lauf"] = _neuer_lauf(stand)
    lauf = stand["offener_lauf"]
    _sichere(wurzel / STAND, stand)
    zahlen["art_aus_vorbild"] = sum(1 for e in stand["dokumente"].values()
                                    if e.get("herkunft", {}).get("was_ist_es") == "gedaechtnis")
    print(f"passend={len(kandidaten)} umbenannt_von_nutzer={zahlen['umbenannt']} "
          f"bestaetigt={zahlen['bestaetigt']} verschoben_von_nutzer={zahlen['verschoben']} "
          f"gedaechtnis={len(gedaechtnis['eintraege'])} art_aus_vorbild={zahlen['art_aus_vorbild']}", flush=True)
    bearbeitet = 0
    for sha, pdf, aufbereitet in kandidaten:
        alt = stand["dokumente"].get(sha)
        if alt and alt.get("von_nutzer"):
            zahlen["von_nutzer"] += 1
            continue
        if alt and alt.get("lauf") == lauf:
            zahlen["schon_in_diesem_lauf"] += 1
            continue
        if anzahl is not None and bearbeitet >= anzahl:
            zahlen["offen"] += 1
            continue
        bearbeitet += 1
        try:
            bilder, text, paare = probe.unterlagen(ziel, sha, aufbereitet, pdf)
            # Schlechter Scan mit kaum Text: aussortiert wie in der Probe, keine Kopie, nur gezaehlt.
            ergebnis = ({**probe._fehlschlag(), "status": "unlesbar"} if probe.unlesbar(aufbereitet, text)
                        else benenne(bilder, text, paare, gedaechtnis))
            was, eintrag = _ablegen(ordner, sha, pdf, alt, ergebnis, lauf)
        except auf.Abbruch:
            raise
        except Exception as exc:  # noqa: BLE001 - nur die Klasse
            was, eintrag = "fehler", {**(alt or {}), "status": "fehler", "fehler": type(exc).__name__, "lauf": lauf}
        zahlen[was] += 1
        if was not in ("fehler", "ohne_namen", "unlesbar"):
            zahlen[f"name_aus_{eintrag['herkunft'].get('name') or 'modell'}"] += 1
            zahlen["name_pruefen"] += bool(eintrag.get("meldungen"))
        stand["dokumente"][sha] = eintrag
        _sichere(wurzel / STAND, stand)              # nach jedem Dokument: ein Abbruch verliert nur das laufende
        if bearbeitet % 10 == 0:
            print(f"{bearbeitet}", flush=True)
    if not zahlen["offen"]:
        stand["offener_lauf"] = ""
        _sichere(wurzel / STAND, stand)
    print(" ".join(f"{k}={zahlen[k]}" for k in ("neu", "ersetzt", "unveraendert", "ohne_namen", "unlesbar", "fehler",
                                                "kopie_fehlt", "von_nutzer", "schon_in_diesem_lauf", "offen")))
    print(" ".join([*(f"name_aus_{k}={zahlen[f'name_aus_{k}']}" for k in ("modell", "beispiele", "muster")),
                    f"name_pruefen={zahlen['name_pruefen']}"]))
    return zahlen


# --- Pruefen ---------------------------------------------------------------------------------------------------

def wertung(vorschlag: str, soll: str) -> tuple[bool, float]:
    """(genau getroffen, Anteil gemeinsamer Wortteile). Gross- und Kleinschreibung zaehlt nicht."""
    a = [_fold(t) for t in Path(vorschlag).stem.split("-") if t] if vorschlag else []
    b = [_fold(t) for t in Path(soll).stem.split("-") if t]
    return a == b, round(_jaccard(a, b), 4)


def _auftrag_kennung() -> str:
    roh = "\n".join((auf.MODELL, probe.AUFTRAG, probe.PRUEF_AUFTRAG, json.dumps(probe.SCHEMA, sort_keys=True)))
    return hashlib.sha256(roh.encode("utf-8")).hexdigest()[:12]


def pruefen(ordner: Path, arbeit: Path | None = None) -> tuple[Counter, int]:
    """Alle Korrekturen als Aufgaben. Gibt (Zahlen, Anzahl schlechter als bei der letzten Pruefung) zurueck."""
    if arbeit is not None:
        with auf.arbeitsort(ordner, arbeit):
            return pruefen(ordner)
    ordner = _pruefe(ordner)
    wurzel = benannt_ordner(ordner)
    gedaechtnis = lade_gedaechtnis(wurzel)
    if not gedaechtnis["eintraege"]:
        raise auf.Abbruch("noch keine Korrekturen im Gedaechtnis.")
    if not auf.Modell().da:
        raise auf.Abbruch("gemma ist nicht erreichbar (Ollama auf 127.0.0.1).")
    ziel = auf.ausgabe_ordner(ordner)
    dokumente = auf.lade_stand(ordner)["dokumente"]
    pdfs = auf._finde_pdfs(ordner, Counter())
    verlauf = _lade(wurzel / PRUEFUNG, SCHEMA_PRUEFUNG, {"laeufe": []}, "laeufe")
    zahlen: Counter = Counter()
    werte: dict[str, float] = {}
    for sha, e in sorted(gedaechtnis["eintraege"].items()):
        pdf, eintrag = pdfs.get(sha), dokumente.get(sha)
        if pdf is None or eintrag is None:
            zahlen["ohne_dokument"] += 1
            continue
        try:
            ergebnis = benenne(*probe.unterlagen(ziel, sha, eintrag, pdf), gedaechtnis, ausser=sha)
        except Exception:  # noqa: BLE001 - zaehlt als nicht getroffen
            ergebnis = {"name": ""}
        genau, anteil = wertung(ergebnis.get("name", ""), e["name"])
        zahlen["aufgaben"] += 1
        zahlen["getroffen"] += genau
        werte[sha] = anteil
    vorher = verlauf["laeufe"][-1]["werte"] if verlauf["laeufe"] else {}
    gemeinsam = [s for s in werte if s in vorher]
    schlechter = sum(1 for s in gemeinsam if werte[s] < vorher[s] - 1e-9)
    besser = sum(1 for s in gemeinsam if werte[s] > vorher[s] + 1e-9)
    verlauf["laeufe"].append({"zeit": _jetzt(), "modell": auf.MODELL, "auftrag": _auftrag_kennung(),
                              "getroffen": zahlen["getroffen"], "aufgaben": zahlen["aufgaben"], "werte": werte})
    auf._privater_ordner(wurzel)
    _sichere(wurzel / PRUEFUNG, verlauf)
    summe = sum(werte.values())
    print(f"aufgaben={zahlen['aufgaben']} getroffen={zahlen['getroffen']} teile={summe:.2f} "
          f"ohne_dokument={zahlen['ohne_dokument']}")
    if len(verlauf["laeufe"]) > 1:
        alt = verlauf["laeufe"][-2]
        print(f"vorher: aufgaben={alt['aufgaben']} getroffen={alt['getroffen']} "
              f"teile={sum(alt['werte'].values()):.2f} verglichen={len(gemeinsam)} besser={besser} "
              f"schlechter={schlechter}")
    return zahlen, schlechter


# --- Aufruf ----------------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    p = auf._Argumente(prog="lokal_benennen_kopien.py", description="Benannte Kopien und Lernen aus Korrekturen")
    befehle = p.add_subparsers(dest="befehl", required=True, parser_class=auf._Argumente)
    b = befehle.add_parser("benennen", help="Kopien mit sprechendem Namen nach lokal/benannt")
    b.add_argument("ordner", type=Path)
    b.add_argument("--nur", choices=AUSWAHL, default="dokument",
                   help="dokument: gedruckte Dokumente wie in der Probe; jede-schrift: jedes Dokument mit Text")
    b.add_argument("--anzahl", type=int, default=None, help="hoechstens so viele Dokumente in diesem Aufruf")
    b.add_argument("--neu", action="store_true", help="neuen Durchlauf beginnen statt den offenen fortsetzen")
    l_ = befehle.add_parser("lernen", help="Umbenennungen vom Nutzer erkennen")
    l_.add_argument("ordner", type=Path)
    r = befehle.add_parser("pruefen", help="alle Korrekturen als Pruefaufgaben")
    r.add_argument("ordner", type=Path)
    for teil in (b, l_, r):
        teil.add_argument("--arbeit", type=Path, default=None, help="Arbeitsordner statt Ordner daneben")
    a = p.parse_args(argv)
    try:
        if a.befehl == "benennen":
            benennen(a.ordner, a.nur, None if a.anzahl is None else max(a.anzahl, 1), a.neu, a.arbeit)
        elif a.befehl == "lernen":
            lernen(a.ordner, a.arbeit)
        else:
            return 1 if pruefen(a.ordner, a.arbeit)[1] else 0
    except auf.Abbruch as exc:
        print(f"Abbruch: {exc}")
        return 2
    except KeyboardInterrupt:
        print("Abgebrochen; fertige Dokumente stehen im Stand.")
        return 130
    except Exception as exc:  # noqa: BLE001 - kein Traceback: er kann Dateinamen enthalten
        print(f"Abbruch: {type(exc).__name__}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
