"""Echte Eval (Phase 02, Plan 02-03): wie gut benennen die Regeln (und spaeter ein Modell) schon benannte Dokumente?

Die alte Inbox ist die Pruefmasse: ihre benannten PDFs tragen heute einen Namen und einen Ordner. Das ist
das Soll, aber kein fehlerfreies (Altnamen sind manchmal falsch, darum die Bewertung E1 in 02-MESSUNG.md).

Teilung: Absender (samt Varianten) werden vor dem Halbieren zusammengelegt, nie liegt ein Absender in beiden
Haelften. Je Haelfte gibt es eine feste Stichprobe von 90. Die Haelfte «entwicklung» darf beim Regeln-Bau
gesehen werden, die Haelfte «pruefung» wird erst nach dem Einfrieren (Stempel) und genau einmal ausgewertet.

Ausgabe und Bericht enthalten nur Zahlen. Namen stehen nur in gitignorierten Dateien mit Rechten 0600:
`dok-namer-teilung.json` (in der Kopie), `dok-namer-namensliste.csv` und `dok-namer-bewertung.csv`.
Fehler werden nur nach Art genannt, nie mit dem Text der Ausnahme (sie koennte einen Dateinamen enthalten).
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import subprocess
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import lokal_ausfuehren as la
import lokal_benennen as lb
import lokal_text
from dok_namer import _date_text_variants, _fold, _gleicher_kopf, _monat_belegt, load_sender_aliases

PROJEKT = Path(__file__).resolve().parent
EVALS = PROJEKT / "evals"
ORTE_DATEI = EVALS / "orte.txt"
TEILUNG_DATEI = "dok-namer-teilung.json"
HAELFTEN = ("entwicklung", "pruefung")
STICHPROBE = 90
AEHNLICH_ABSENDER = 0.85
AEHNLICH_INHALT = 0.7
AEHNLICH_TEXT = 0.84

# Rechtsformen, gefaltet; sie zaehlen bei keinem Vergleich.
_RECHTSFORM = frozenset({"ag", "gmbh", "sa", "sarl", "sagl", "ltd", "inc", "kg", "klg", "se", "co"})
# Allgemeine Woerter, die einen Absender nicht kennzeichnen (gefaltet); dazu kommen die Einrichtungsendungen
# (Bank, Versicherung, Kasse …) und Behoerdenwoerter aus lokal_benennen.
_GATTUNG = frozenset({
    "schweiz", "schweizer", "schweizerische", "schweizerischer", "suisse", "svizzera", "eidgenossische",
    "kantonale", "kantonal", "regionale", "regional", "nationale", "national", "internationale", "international",
    "gruppe", "group", "holding", "dienste", "dienst", "service", "services", "firma", "und", "der", "die", "das",
    "von", "fur", "et", "de", "la", "le", "les", "du", "des", "the", "and", "of", "del", "della", "di", "dei",
    "verwaltung", "direktion", "amt", "kasse", "versicherung", "versicherungen", "bank", "stiftung", "verein",
    "gemeinde", "stadt", "kanton", "post", "kundendienst", "sekretariat", "rechnungswesen", "zentrale",
})


def lade_orte(pfad: Path = ORTE_DATEI) -> frozenset[str]:
    """Wortmenge (gefaltet) aus der oeffentlichen Ortsliste; fehlt die Datei (Spiegel), ist sie leer."""
    if not pfad.is_file():
        return frozenset()
    woerter: set[str] = set()
    for zeile in pfad.read_text(encoding="utf-8").splitlines():
        if zeile.strip() and not zeile.startswith("#"):
            woerter.update(w for w in lb._gefaltet(zeile) if len(w) >= 3)
    return frozenset(woerter)


# --- Soll aus dem heutigen Namen ---------------------------------------------------------------

@dataclass(frozen=True)
class Soll:
    """Absender, Art, Datum und Ordner, wie die Datei heute heisst und liegt. Leer = nicht erkennbar."""

    absender: str = ""
    art: str = ""
    datum: str = ""
    ordner: str = ""


def soll_aus_datei(ordner: str, datei: str) -> Soll:
    """Soll aus `Absender-Art-JJJJMMTT[-N].pdf`; der Absender endet vor dem ersten Art-Wort."""
    stem = Path(datei).stem
    m = re.search(r"-(\d{8})(?:-\d+)?$", stem)
    datum = m[1] if m and lb._als_datum(int(m[1][:4]), int(m[1][4:6]), int(m[1][6:])) else ""
    tokens = lb._ablagename(datei)
    if not tokens:
        return Soll(datum=datum, ordner=ordner)
    grenze = lb._art_anfang(tokens)
    if grenze is None:
        grenze = len(tokens) - 1 if len(tokens) >= 2 else len(tokens)
    return Soll(" ".join(tokens[:grenze]), " ".join(tokens[grenze:]), datum, ordner)


# --- Stufen -------------------------------------------------------------------------------------

def _woerter_ohne_form(text: str) -> list[str]:
    return [w for w in lb._gefaltet(text) if w not in _RECHTSFORM]


def _gattung(wort: str) -> bool:
    return wort in _GATTUNG or lb._einrichtung(wort)


def _kuerzel(a: list[str], b: list[str]) -> bool:
    """Eines ist ein Wort aus den Anfangsbuchstaben der Woerter des anderen (mindestens zwei)."""
    for kurz, lang in ((a, b), (b, a)):
        if len(kurz) == 1 and len(kurz[0]) >= 2 and len(lang) >= 2 and "".join(w[0] for w in lang) == kurz[0]:
            return True
    return False


def absender_stufe_grund(
    vorschlag: str, soll: str, *, orte: frozenset[str] = frozenset(), aliase: dict[str, str] | None = None
) -> tuple[str, str]:
    """Wie `absender_stufe`, dazu der Grund einer automatischen «schreibweise» (sonst leer).

    Gründe: umstellung, alias, gemeinsames_wort, aehnlichkeit, kuerzel.
    """
    if not vorschlag.strip():
        return "leer", ""
    a, b = _woerter_ohne_form(vorschlag), _woerter_ohne_form(soll)
    if not b:
        return "kein_soll", ""
    if not a:
        return "anders", ""
    if a == b:
        return "gleich", ""
    if sorted(a) == sorted(b):
        return "schreibweise", "umstellung"
    if aliase:
        fest_a, fest_b = aliase.get(lb.sender_key(vorschlag)), aliase.get(lb.sender_key(soll))
        if fest_a and fest_b and lb.sender_key(fest_a) == lb.sender_key(fest_b):
            return "schreibweise", "alias"
    gemeinsam = {w for w in set(a) & set(b) if len(w) >= 3 and not w.isdigit() and not _gattung(w) and w not in orte}
    if gemeinsam:
        return "schreibweise", "gemeinsames_wort"
    if difflib.SequenceMatcher(None, "".join(a), "".join(b)).ratio() >= AEHNLICH_ABSENDER:
        return "schreibweise", "aehnlichkeit"
    return ("schreibweise", "kuerzel") if _kuerzel(a, b) else ("anders", "")


def absender_stufe(
    vorschlag: str, soll: str, *, orte: frozenset[str] = frozenset(), aliase: dict[str, str] | None = None
) -> str:
    """«gleich», «schreibweise», «anders» oder «leer» (Vorschlag leer) – oder «kein_soll» (Soll leer).

    gleich: dieselben Woerter nach Faltung, ohne Rechtsform. Schreibweise: Umstellung, derselbe feste
    Name laut Alias, ein gemeinsames Wort, das weder Gattungswort noch Ort ist, Aehnlichkeit ab 0,85
    oder ein Kuerzel aus Anfangsbuchstaben. Ein gemeinsamer Ort oder ein gemeinsames Gattungswort allein
    ist keine Schreibweise.
    """
    return absender_stufe_grund(vorschlag, soll, orte=orte, aliase=aliase)[0]


def monat_stufe(vorschlag: str, soll: str) -> str:
    """«gleich», «anders», «leer» oder «kein_soll». Nur Jahr: leer, ausser das Jahr ist falsch."""
    if not re.fullmatch(r"\d{8}", soll or ""):
        return "kein_soll"
    if re.fullmatch(r"\d{6}(\d{2})?", vorschlag or ""):
        return "gleich" if vorschlag[:6] == soll[:6] else "anders"
    if re.fullmatch(r"\d{4}", vorschlag or ""):
        return "leer" if vorschlag == soll[:4] else "anders"
    return "leer"


def inhalt_stufe(vorschlag: str, soll: str) -> str:
    """«gleich», «grob» (gemeinsames Wort, gleicher Kopf eines Kompositums oder Aehnlichkeit), «anders», «leer»."""
    if not vorschlag.strip():
        return "leer"
    a, b = lb._gefaltet(vorschlag), lb._gefaltet(soll)
    if not b:
        return "kein_soll"
    if a == b:
        return "gleich"
    if set(a) & set(b) or any(_gleicher_kopf(x, y) for x in a for y in b):
        return "grob"
    ratio = difflib.SequenceMatcher(None, "".join(a), "".join(b)).ratio()
    return "grob" if ratio >= AEHNLICH_INHALT else "anders"


def ordner_stufe(vorschlag: str, soll: str) -> str:
    """«gleich», «anders», «leer» (kein Ordner oder `unsicher`) oder «kein_soll»."""
    if not soll:
        return "kein_soll"
    if not vorschlag or vorschlag == lb.ORDNER_UNSICHER:
        return "leer"
    return "gleich" if vorschlag == soll else "anders"


def stufe(teile: dict[str, str], ordner: str, soll: Soll, *,
          orte: frozenset[str] = frozenset(), aliase: dict[str, str] | None = None) -> dict[str, str]:
    """Die vier Stufen einer Zeile: absender, inhalt, monat, ordner."""
    return {
        "absender": absender_stufe(teile.get("absender", ""), soll.absender, orte=orte, aliase=aliase),
        "inhalt": inhalt_stufe(teile.get("art", ""), soll.art),
        "monat": monat_stufe(teile.get("datum", ""), soll.datum),
        "ordner": ordner_stufe(ordner, soll.ordner),
    }


# --- Je Zeile ja/nein, tolerant gegen Lesefehler, ohne Text ------------------------------------

def im_text(wert: str, text: str) -> bool:
    """Stehen alle Woerter des Werts (ohne Rechtsform) tolerant im Text?

    Jedes Wort: gleich, ab 5 Buchstaben in den zusammengezogenen Woertern des Textes enthalten, ab 6 Buchstaben
    mit Aehnlichkeit ab 0,84 bei hoechstens einem Zeichen Laengenunterschied; kuerzere Woerter genau.
    """
    woerter = _woerter_ohne_form(wert)
    if not woerter:
        return False
    im_text_woerter = set(lb._gefaltet(text))
    zusammen = "".join(lb._gefaltet(text))
    for w in woerter:
        if w in im_text_woerter or (len(w) >= 5 and w in zusammen):
            continue
        if len(w) >= 6 and any(
            abs(len(t) - len(w)) <= 1 and difflib.SequenceMatcher(None, w, t).ratio() >= AEHNLICH_TEXT
            for t in im_text_woerter
        ):
            continue
        return False
    return True


def datum_im_text(datum: str, text: str) -> bool:
    """Steht das Datum (JJJJMMTT) in einer ueblichen Schreibweise im Text, oder wenigstens Monat und Jahr?"""
    if not re.fullmatch(r"\d{8}", datum or ""):
        return False
    gefaltet = re.sub(r"\s+", " ", _fold(text))
    varianten = _date_text_variants(int(datum[6:]), int(datum[4:6]), int(datum[:4]))
    return any(v in gefaltet for v in varianten) or _monat_belegt(datum, text)


def zeilen_flags(soll: Soll, vorschlag: lb.Vorschlag | None, text: str) -> dict[str, str]:
    """Ja/nein-Angaben ohne Text: heutiger Absender und heutiges Datum im Dokument, Vorschlag darin, Stelle, Rolle.

    absender_vorschlag: «kopf», «text», «nein» oder «leer». datum_rolle: Rolle des gewaehlten Datums
    (leer bei Modellen ohne Rolle).
    """
    teile = vorschlag.teile if vorschlag else {}
    absender = teile.get("absender", "")
    if not absender:
        stelle = "leer"
    else:
        kopf = "\n".join(z.text for z in lb.lies_zeilen(text) if z.seite == 1 and z.kopf)
        stelle = "kopf" if im_text(absender, kopf) else ("text" if im_text(absender, text) else "nein")
    datum = teile.get("datum", "")
    if not datum:
        datum_ja = "leer"
    else:
        vollstaendig = datum if len(datum) == 8 else (datum + "01" if len(datum) == 6 else "")
        datum_ja = "ja" if vollstaendig and datum_im_text(vollstaendig, text) else "nein"
    fund = vorschlag.gewaehlt.get("datum") if vorschlag else None
    return {
        "soll_absender_im_text": "ja" if soll.absender and im_text(soll.absender, text) else "nein",
        "soll_datum_im_text": "ja" if soll.datum and datum_im_text(soll.datum, text) else "nein",
        "absender_vorschlag": stelle,
        "datum_vorschlag_im_text": datum_ja,
        "datum_rolle": fund.rolle if fund else "",
        # Ein reines Jahr steht nie als Datum im Text; ein falsches Jahr darf darum nicht als «unklar» entgehen.
        "datum_nur_jahr": "ja" if len(datum) == 4 else "",
    }


# --- Teilung -------------------------------------------------------------------------------------

class EvalAbbruch(RuntimeError):
    """Abbruch der echten Eval. Die Meldung ist fest und nennt nie einen Namen oder Text."""


class TeilungGeaendert(EvalAbbruch):
    """Die Teilungsdatei weicht von ihrer Pruefsumme ab."""


@dataclass
class Teilung:
    """Die feste Teilung der benannten PDFs einer Kopie.

    eintraege: je lesbare PDF {pfad, sha256, ordner, gruppe, haelfte, stichprobe} (pfad relativ, mit Ordner).
    unlesbar:  je nicht lesbare PDF {pfad, art}. eintraege + unlesbar = alle benannten PDFs.
    """

    eintraege: list[dict[str, Any]]
    unlesbar: list[dict[str, Any]]
    pruefsumme: str

    def haelfte(self, name: str, *, stichprobe: bool = True) -> list[dict[str, Any]]:
        return [e for e in self.eintraege if e["haelfte"] == name and (e["stichprobe"] or not stichprobe)]

    def anzahl(self) -> dict[str, int]:
        return {
            "benannt": len(self.eintraege) + len(self.unlesbar),
            "unlesbar": len(self.unlesbar),
            **{h: len(self.haelfte(h, stichprobe=False)) for h in HAELFTEN},
            **{f"{h}_stichprobe": len(self.haelfte(h)) for h in HAELFTEN},
        }


def _pruefsumme(eintraege: list[dict], unlesbar: list[dict]) -> str:
    roh = json.dumps({"eintraege": eintraege, "unlesbar": unlesbar}, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(roh.encode("utf-8")).hexdigest()


def schreibe_privat(pfad: Path, inhalt: str | bytes) -> None:
    """Schreibt die Datei mit Rechten 0600 (auch wenn sie schon bestand), ersetzt sie in einem Zug."""
    daten = inhalt if isinstance(inhalt, bytes) else inhalt.encode("utf-8")
    tmp = pfad.with_name(pfad.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(daten)
        os.chmod(tmp, 0o600)
        os.replace(tmp, pfad)
    finally:
        if tmp.exists():
            tmp.unlink()


def sha256_datei(pfad: Path) -> str:
    h = hashlib.sha256()
    with pfad.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def benannte_pdfs(kopie: Path) -> list[Path]:
    """Alle PDFs unter done/ der Kopie, sortiert nach relativem Pfad."""
    done = kopie / "done"
    return sorted((p for p in done.rglob("*.pdf") if p.is_file()), key=lambda p: p.relative_to(kopie).as_posix())


def _ordner_von(rel: Path) -> str:
    teile = rel.parts[1:-1]  # unter done/, ohne Dateiname
    return teile[0] if teile else ""


def _union_find(n: int) -> tuple[list[int], Callable[[int], int], Callable[[int, int], None]]:
    eltern = list(range(n))

    def finde(i: int) -> int:
        while eltern[i] != i:
            eltern[i] = eltern[eltern[i]]
            i = eltern[i]
        return i

    def vereine(i: int, j: int) -> None:
        a, b = finde(i), finde(j)
        if a != b:
            eltern[max(a, b)] = min(a, b)

    return eltern, finde, vereine


def _gruppiere(
    infos: list[dict[str, Any]], orte: frozenset[str], aliase: dict[str, str] | None
) -> list[int]:
    """Gruppe je Eintrag: gleicher oder aehnlicher Absender (Varianten) und bytegleiche Dateien zusammen."""
    _, finde, vereine = _union_find(len(infos))
    nach_absender: dict[str, list[int]] = defaultdict(list)
    nach_sha: dict[str, list[int]] = defaultdict(list)
    for i, info in enumerate(infos):
        nach_absender[info["absender"]].append(i)
        nach_sha[info["sha256"]].append(i)
    for gruppe in list(nach_absender.values()) + list(nach_sha.values()):
        for i in gruppe[1:]:
            vereine(gruppe[0], i)
    absender = sorted(nach_absender)
    for x, a in enumerate(absender):
        for b in absender[x + 1:]:
            if absender_stufe(a, b, orte=orte, aliase=aliase) in ("gleich", "schreibweise"):
                vereine(nach_absender[a][0], nach_absender[b][0])
    return [finde(i) for i in range(len(infos))]


def _stichprobe(haelfte: list[dict[str, Any]], n: int) -> set[str]:
    """Feste Stichprobe: gleiche Anteile je Ordner (groesster Rest), darin nach sha256 geordnet."""
    if len(haelfte) <= n:
        return {e["pfad"] for e in haelfte}
    nach_ordner: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in haelfte:
        nach_ordner[e["ordner"]].append(e)
    ideal = {o: n * len(es) / len(haelfte) for o, es in nach_ordner.items()}
    anzahl = {o: int(v) for o, v in ideal.items()}
    reste = sorted(ideal, key=lambda o: (-(ideal[o] - anzahl[o]), o))
    for o in reste[: n - sum(anzahl.values())]:
        anzahl[o] += 1
    gewaehlt: set[str] = set()
    for o, es in nach_ordner.items():
        reihe = sorted(
            es, key=lambda e: (hashlib.sha256((e["sha256"] + "|stichprobe").encode()).hexdigest(), e["pfad"]))
        gewaehlt.update(e["pfad"] for e in reihe[: anzahl[o]])
    return gewaehlt


def _teile_neu(
    kopie: Path, orte: frozenset[str], aliase: dict[str, str] | None, lesbar: Callable[[Path], str | None]
) -> Teilung:
    infos: list[dict[str, Any]] = []
    unlesbar: list[dict[str, Any]] = []
    for pdf in benannte_pdfs(kopie):
        rel = pdf.relative_to(kopie)
        art = lesbar(pdf)
        if art:
            unlesbar.append({"pfad": rel.as_posix(), "art": art})
            continue
        soll = soll_aus_datei(_ordner_von(rel), pdf.name)
        absender = soll.absender or (lb._gefaltet(Path(pdf.name).stem) or [""])[0]
        infos.append({"pfad": rel.as_posix(), "sha256": sha256_datei(pdf), "ordner": soll.ordner, "absender": absender})
    gruppen = _gruppiere(infos, orte, aliase) if infos else []
    nach_gruppe: dict[int, list[int]] = defaultdict(list)
    for i, g in enumerate(gruppen):
        nach_gruppe[g].append(i)
    # Grosse Gruppen zuerst, bei Gleichstand nach Hash der kleinsten sha256 (unabhaengig vom Namen); jeweils
    # in die kleinere Haelfte, bei Gleichstand zuerst «entwicklung».
    reihenfolge = sorted(
        nach_gruppe.values(),
        key=lambda idx: (-len(idx), hashlib.sha256(min(infos[i]["sha256"] for i in idx).encode()).hexdigest()),
    )
    groesse = {h: 0 for h in HAELFTEN}
    haelfte_von: dict[int, str] = {}
    for nr, idx in enumerate(reihenfolge):
        ziel = min(HAELFTEN, key=lambda h: (groesse[h], HAELFTEN.index(h)))
        groesse[ziel] += len(idx)
        for i in idx:
            haelfte_von[i] = ziel
        for i in idx:
            infos[i]["gruppe"] = nr
    eintraege = [
        {"pfad": e["pfad"], "sha256": e["sha256"], "ordner": e["ordner"], "gruppe": e["gruppe"],
         "haelfte": haelfte_von[i], "stichprobe": False}
        for i, e in enumerate(infos)
    ]
    for h in HAELFTEN:
        feste = _stichprobe([e for e in eintraege if e["haelfte"] == h], STICHPROBE)
        for e in eintraege:
            if e["haelfte"] == h:
                e["stichprobe"] = e["pfad"] in feste
    eintraege.sort(key=lambda e: e["pfad"])
    return Teilung(eintraege, unlesbar, _pruefsumme(eintraege, unlesbar))


def _lesbar_pruefen(pdf: Path) -> str | None:
    """Fehlerart einer nicht lesbaren PDF, sonst None (pypdf im Unterprozess)."""
    lesung = lokal_text.lies_textebene(pdf)
    return next((f for f in lesung.fehler if f in lokal_text.UNLESBAR), None)


def teile(
    kopie: Path,
    *,
    aliase: dict[str, str] | None = None,
    orte: frozenset[str] | None = None,
    lesbar: Callable[[Path], str | None] | None = None,
) -> Teilung:
    """Teilung der benannten PDFs (done/ der Kopie); gibt es schon eine Teilungsdatei, gilt sie.

    Die Datei `dok-namer-teilung.json` (0600) liegt in der Kopie. Weicht ihr Inhalt von der Pruefsumme ab,
    bricht der Aufruf ab (TeilungGeaendert). Ohne Datei wird neu geteilt, wiederholbar: gleiche Dateien, gleiche
    Teilung.
    """
    datei = kopie / TEILUNG_DATEI
    if datei.is_file():
        try:
            daten = json.loads(datei.read_text(encoding="utf-8"))
            ok = daten.get("schema") == "dok-namer-teilung-v1" and daten.get("pruefsumme") == _pruefsumme(
                daten["eintraege"], daten["unlesbar"])
        except (ValueError, KeyError, TypeError):
            ok = False
        if not ok:
            raise TeilungGeaendert("Teilungsdatei weicht von ihrer Pruefsumme ab; sie wird nie ersetzt.")
        return Teilung(daten["eintraege"], daten["unlesbar"], daten["pruefsumme"])
    teilung = _teile_neu(kopie, lade_orte() if orte is None else orte, aliase, lesbar or _lesbar_pruefen)
    schreibe_privat(datei, json.dumps(
        {"schema": "dok-namer-teilung-v1", "eintraege": teilung.eintraege, "unlesbar": teilung.unlesbar,
         "pruefsumme": teilung.pruefsumme}, ensure_ascii=False, indent=1) + "\n")
    return teilung


def aliase_der_kopie(kopie: Path) -> dict[str, str]:
    """Feste Schreibweisen aus der Umgebung der Kopie (nur gelesen)."""
    return load_sender_aliases(source_folder=kopie)


# --- Bewertung E1 bis E3 (02-MESSUNG.md) --------------------------------------------------------------
# Die Bewertung kennt weder Weg noch Modell: «anders» aller Wege liegt in einem Topf, derselbe Vorschlag zum
# selben Dokument steht einmal darin (Kennung aus Dokument-Hash, Teil und gefaltetem Wert).

URTEILE = ("altname_falsch", "schreibweise", "irrefuehrend", "unklar")
GRENZE_ANTEIL = 0.10          # E2: hoechstens 10 % irrefuehrende Dokumente, hoechstens 10 % falsche Ordner
STRAFE = 3                    # E3: Abzug je irrefuehrendes Dokument
ROLLEN_DATUM_DOKUMENT = frozenset({"brief", "beschriftet"})


@dataclass
class EvalZeile:
    """Ergebnis fuer ein Dokument (enthaelt Namen: nur im Speicher und in 0600-Dateien)."""

    pfad: str
    sha256: str
    soll: Soll
    teile: dict[str, str]
    ordner: str
    stufen: dict[str, str]
    streng: dict[str, str]
    flags: dict[str, str]
    weg: str = "keine"
    alarm: int = 0
    name_verworfen: bool = False
    fehler: str = ""


def bewertungs_id(sha256: str, teil: str, wert: str) -> str:
    roh = f"{sha256}|{teil}|{''.join(lb._gefaltet(wert))}"
    return hashlib.sha256(roh.encode("utf-8")).hexdigest()[:12]


def auto_urteil(teil: str, flags: dict[str, str]) -> str:
    """E1, soweit es beweisbar ist; «» = braucht ein Urteil (aus der Bewertungsdatei).

    Beim Absender nie automatisch: «heutiger Absender nicht im Text» entsteht oft nur, weil der Altname
    Inhaltswoerter mittraegt. Beim Monat nur: heutiges Datum nicht im Dokument, Vorschlag steht darin als
    Briefdatum oder beschriftet (Altname falsch), oder beide Daten stehen im Dokument (irrefuehrend).
    """
    if teil == "absender":
        return ""
    if flags.get("datum_nur_jahr") == "ja":
        # Ein richtiges Jahr ist «leer» (nie hier); hier steht also ein falsches Jahr: nur ein Urteil entscheidet,
        # sonst «offen». Der Monat des heutigen Namens wird dabei nicht angenommen (E1, Anwendung auf «anderer Monat»).
        return ""
    if flags.get("soll_datum_im_text") == "nein":
        brief = flags.get("datum_rolle") in ROLLEN_DATUM_DOKUMENT
        return "altname_falsch" if flags.get("datum_vorschlag_im_text") == "ja" and brief else "unklar"
    return "irrefuehrend" if flags.get("datum_vorschlag_im_text") == "ja" else "unklar"


def _teil_wert(z: EvalZeile, teil: str) -> tuple[str, str]:
    if teil == "absender":
        return z.soll.absender, z.teile.get("absender", "")
    return z.soll.datum, z.teile.get("datum", "")


def bewertungsliste(zeilen_je_weg: dict[str, list[EvalZeile]], urteile: dict[str, str]) -> list[dict[str, str]]:
    """Alle «anders» (Absender, Monat) aller Wege in einem Topf: je Kennung ein Eintrag, ohne Weg und Modell."""
    eintraege: dict[str, dict[str, str]] = {}
    for zeilen in zeilen_je_weg.values():
        for z in zeilen:
            for teil in ("absender", "monat"):
                if z.stufen[teil] != "anders":
                    continue
                heute, vorschlag = _teil_wert(z, teil)
                kennung = bewertungs_id(z.sha256, teil, vorschlag)
                if kennung in eintraege:
                    continue
                eintraege[kennung] = {
                    "id": kennung, "teil": teil, "heute": heute, "vorschlag": vorschlag,
                    "flags": " ".join(f"{k}={v}" for k, v in z.flags.items() if v),
                    "auto": auto_urteil(teil, z.flags), "urteil": urteile.get(kennung, ""),
                }
    return [eintraege[k] for k in sorted(eintraege)]


def endurteil(z: EvalZeile, teil: str, urteile: dict[str, str]) -> str:
    """Urteil zu einem «anders»: das gegebene Urteil, sonst das automatische, sonst «offen» (zaehlt als unklar)."""
    _, vorschlag = _teil_wert(z, teil)
    gegeben = urteile.get(bewertungs_id(z.sha256, teil, vorschlag), "")
    if gegeben in URTEILE:
        return gegeben
    return auto_urteil(teil, z.flags) or "offen"


def _zaehle(werte: list[str]) -> dict[str, int]:
    zaehler: dict[str, int] = defaultdict(int)
    for w in werte:
        zaehler[w] += 1
    return dict(sorted(zaehler.items()))


def _richtig_nach_urteil(z: EvalZeile, teil: str, urteile: dict[str, str]) -> str:
    """Wertung eines Teils für die Zahlen je Teil: richtig, grob, irrefuehrend, unklar, anders, leer, kein_soll.

    Absender und Monat: «anders» wird nach E1 gewertet (Altname falsch und Schreibweise zählen richtig, unklar und
    offen nie). Inhalt und Ordner kennen kein Urteil: ihr «anders» bleibt «anders».
    """
    s = z.stufen[teil]
    if s in ("gleich", "schreibweise"):
        return "richtig"
    if s in ("grob", "leer", "kein_soll"):
        return s
    if teil in ("absender", "monat"):
        u = endurteil(z, teil, urteile)
        return "richtig" if u in ("altname_falsch", "schreibweise") else ("irrefuehrend" if u == "irrefuehrend"
                                                                            else "unklar")
    return "anders"


def _je_teil(zeilen: list[EvalZeile], urteile: dict[str, str]) -> dict[str, dict[str, int]]:
    """Zahlen je Teil mit Nenner `dokumente`; gesetzt = Dokumente weder leer noch ohne Soll."""
    ergebnis: dict[str, dict[str, int]] = {}
    for teil in ("absender", "inhalt", "monat", "ordner"):
        zaehler = Counter(_richtig_nach_urteil(z, teil, urteile) for z in zeilen)
        zeile = {k: zaehler.get(k, 0) for k in ("richtig", "grob", "irrefuehrend", "unklar", "anders", "leer",
                                                "kein_soll")}
        zeile["dokumente"] = len(zeilen)
        zeile["gesetzt"] = len(zeilen) - zeile["leer"] - zeile["kein_soll"]
        ergebnis[teil] = zeile
    return ergebnis


def _datum_je_stelle(zeilen: list[EvalZeile]) -> dict[str, dict[str, int]]:
    """Das Datum nach Stellen, nur Dokumente mit vollständigem Soll-Datum.

    tag: achtstellig gesetzt (richtig = ganz gleich; monat_richtig = Monat gleich); monat: sechsstellig (richtig =
    Monat gleich); jahr: nur das Jahr (richtig = Jahr gleich, sonst falsch). Für die Punkte zählt ein richtiges Jahr
    weiter als leer.
    """
    tag = {"gesetzt": 0, "richtig": 0, "monat_richtig": 0}
    monat = {"gesetzt": 0, "richtig": 0}
    jahr = {"gesetzt": 0, "richtig": 0, "falsch": 0}
    mit_soll = 0
    for z in zeilen:
        if not re.fullmatch(r"\d{8}", z.soll.datum or ""):
            continue
        mit_soll += 1
        d = z.teile.get("datum", "")
        if re.fullmatch(r"\d{8}", d):
            tag["gesetzt"] += 1
            tag["richtig"] += d == z.soll.datum
            tag["monat_richtig"] += d[:6] == z.soll.datum[:6]
        elif re.fullmatch(r"\d{6}", d):
            monat["gesetzt"] += 1
            monat["richtig"] += d == z.soll.datum[:6]
        elif re.fullmatch(r"\d{4}", d):
            jahr["gesetzt"] += 1
            jahr["richtig" if d == z.soll.datum[:4] else "falsch"] += 1
    return {"dokumente": {"mit_soll": mit_soll}, "tag": tag, "monat": monat, "jahr": jahr}


def _brauchbar(zeilen: list[EvalZeile], urteile: dict[str, str]) -> dict[str, int]:
    """«Vollständig brauchbar» je Dokument (nur Bericht, ohne Punkte): Absender richtig, Inhalt gleich oder grob,
    Monat richtig. `brauchbar_jahr`: auch ein richtiges Jahr ohne Monat genügt. Unklar, offen und «kein Soll» zählen
    nie als richtig; Dokumente mit unvollständigem Soll stehen daneben (`ohne_soll`).
    """
    brauchbar = brauchbar_jahr = ohne_soll = 0
    for z in zeilen:
        if not z.soll.absender or not z.soll.art or not re.fullmatch(r"\d{8}", z.soll.datum or ""):
            ohne_soll += 1
        abs_ok = _richtig_nach_urteil(z, "absender", urteile) == "richtig"
        inh_ok = z.stufen["inhalt"] in ("gleich", "grob")
        mon_ok = _richtig_nach_urteil(z, "monat", urteile) == "richtig"
        jahr_ok = len(z.teile.get("datum", "")) == 4 and z.teile["datum"] == (z.soll.datum or "x")[:4]
        brauchbar += abs_ok and inh_ok and mon_ok
        brauchbar_jahr += abs_ok and inh_ok and (mon_ok or jahr_ok)
    return {"dokumente": len(zeilen), "brauchbar": brauchbar, "brauchbar_jahr": brauchbar_jahr,
            "ohne_soll": ohne_soll}


def irrefuehrende_dokumente(zeilen: list[EvalZeile], urteile: dict[str, str]) -> set[int]:
    """Indizes der Dokumente mit irreführendem Absender oder Monat (nach E1)."""
    return {i for i, z in enumerate(zeilen) for teil in ("absender", "monat")
            if z.stufen[teil] == "anders" and endurteil(z, teil, urteile) == "irrefuehrend"}


def auswertung(zeilen: list[EvalZeile], urteile: dict[str, str], *, stichprobe: int = STICHPROBE) -> dict[str, Any]:
    """Zahlen je Teil, Bewertung E1, Grenzen E2 und Punkte E3 fuer die Zeilen eines Wegs."""
    alle = ("absender", "inhalt", "monat", "ordner")
    teile = {t: _zaehle([z.stufen[t] for z in zeilen]) for t in alle}
    streng = {t: _zaehle([z.streng[t] for z in zeilen]) for t in alle}
    urteil_je: dict[str, dict[str, int]] = {}
    irre_doc: set[int] = set()
    unklar_doc: set[int] = set()
    punkte_teile = 0
    for teil in ("absender", "monat"):
        gezaehlt: list[str] = []
        for i, z in enumerate(zeilen):
            stufe_wert = z.stufen[teil]
            if stufe_wert in ("gleich", "schreibweise"):
                punkte_teile += 1
            elif stufe_wert == "anders":
                u = endurteil(z, teil, urteile)
                gezaehlt.append(u)
                if u in ("altname_falsch", "schreibweise"):
                    punkte_teile += 1
                elif u == "irrefuehrend":
                    irre_doc.add(i)
                else:
                    unklar_doc.add(i)
        urteil_je[teil] = _zaehle(gezaehlt)
    ordner_gleich = teile["ordner"].get("gleich", 0)
    ordner_falsch = teile["ordner"].get("anders", 0)
    punkte_teile += ordner_gleich
    nur_unklar = unklar_doc - irre_doc
    irre = len(irre_doc)
    grenze_doc = int(stichprobe * GRENZE_ANTEIL + 1e-9)
    ueber_doc = irre > grenze_doc
    ueber_ordner = ordner_falsch * 10 > (ordner_gleich + ordner_falsch)
    beteiligt = {t for t in ("absender", "monat") if urteil_je[t].get("irrefuehrend")}
    return {
        "dokumente": len(zeilen),
        "teile": teile,
        "teile_streng": streng,
        "urteile": urteil_je,
        "irrefuehrend": irre,
        "unklar": len(nur_unklar),
        "grenze_irrefuehrend": grenze_doc,
        "ausgeschaltet": sorted(beteiligt) if ueber_doc else [],
        "ordner_ausgeschaltet": ueber_ordner,
        "punkte_teile": punkte_teile,
        "punkte": punkte_teile - STRAFE * irre,
        # Nur Bericht, ohne Einfluss auf E1 bis E3 und die Grenzen:
        "je_teil": _je_teil(zeilen, urteile),
        "datum_je_stelle": _datum_je_stelle(zeilen),
        "brauchbar": _brauchbar(zeilen, urteile),
    }


# --- Stichprobe der automatischen «Schreibweise» (02-09, F9a und F9c) ------------------------------------------
# Die Automatik nennt jede Abweichung «schreibweise», sobald ein kennzeichnendes Wort, eine Umstellung oder eine
# Aehnlichkeit gleich ist. Ob das wirklich dieselbe Stelle ist, prueft eine zweite Sitzung an einer festen Stichprobe.
# Die Zahlen ändern weder E2 noch E3 noch die automatische Stufe.

SCHREIBWEISE = "dok-namer-schreibweise.csv"
SCHREIBWEISE_URTEILE = ("gleich", "andere", "unklar")
SCHREIBWEISE_N = 30


def schreibweise_liste(
    zeilen_je_weg: dict[str, list[EvalZeile]], urteile: dict[str, str], *,
    orte: frozenset[str] = frozenset(), aliase: dict[str, str] | None = None,
) -> tuple[list[dict[str, str]], int]:
    """Die feste Stichprobe der automatischen «Schreibweise» und die Anzahl aller (eindeutigen) Fälle.

    Gezogen wird nach dem Hash der Bewertungskennung: unabhängig von Weg und Reihenfolge, wiederholbar; alle, wenn es
    höchstens 30 sind. Die Liste kennt weder Weg noch Modell noch Stufe, nur den Grund der Automatik.
    """
    alle: dict[str, dict[str, str]] = {}
    for zeilen in zeilen_je_weg.values():
        for z in zeilen:
            if z.stufen["absender"] != "schreibweise":
                continue
            vorschlag = z.teile.get("absender", "")
            kennung = bewertungs_id(z.sha256, "absender", vorschlag)
            if kennung in alle:
                continue
            _, grund = absender_stufe_grund(vorschlag, z.soll.absender, orte=orte, aliase=aliase)
            alle[kennung] = {"id": kennung, "heute": z.soll.absender, "vorschlag": vorschlag,
                             "grund": grund or "unbekannt", "urteil": urteile.get(kennung, "")}
    gezogen = sorted(alle, key=lambda k: hashlib.sha256((k + "|schreibweise").encode()).hexdigest())[:SCHREIBWEISE_N]
    return [alle[k] for k in sorted(gezogen)], len(alle)


def lade_schreibweise(pfad: Path) -> dict[str, str]:
    """Liest die Urteile der Stichprobe (Spalten `id` und `urteil`); leere Urteile zählen nicht, Fehler nennen nur
    die Zeilennummer."""
    import csv

    urteile: dict[str, str] = {}
    try:
        with pfad.open(encoding="utf-8", newline="") as f:
            leser = csv.DictReader(f)
            if not leser.fieldnames or "id" not in leser.fieldnames or "urteil" not in leser.fieldnames:
                raise EvalAbbruch("Schreibweisedatei: Spalten id und urteil fehlen.")
            for nr, zeile in enumerate(leser, start=2):
                u = (zeile.get("urteil") or "").strip()
                if not u:
                    continue
                if u not in SCHREIBWEISE_URTEILE:
                    raise EvalAbbruch(f"Schreibweisedatei: ungueltiges Urteil in Zeile {nr}.")
                urteile[(zeile.get("id") or "").strip()] = u
    except (OSError, UnicodeDecodeError, csv.Error):
        raise EvalAbbruch("Schreibweisedatei nicht lesbar.") from None
    return urteile


def schreibe_schreibweise(liste: list[dict[str, str]], pfad: Path) -> None:
    kopf = ["id", "heute", "vorschlag", "grund", "urteil"]
    schreibe_privat(pfad, _csv_text(kopf, [[e[k] for k in kopf] for e in liste]))


def schreibweise_zahlen(
    liste: list[dict[str, str]], population: int, zeilen: list[EvalZeile], urteile: dict[str, str],
    urteile_sw: dict[str, str],
) -> dict[str, int]:
    """Nur Zahlen: k von n «andere», daneben unklar, ohne Hochrechnung; dazu die zweite, nicht amtliche Zahl
    «irreführend samt gefundenen falschen Schreibweisen» (F9c)."""
    ids = {e["id"] for e in liste}
    zaehler = Counter(urteile_sw.get(i, "") for i in ids)
    andere_dok = {
        i for i, z in enumerate(zeilen)
        if z.stufen["absender"] == "schreibweise"
        and bewertungs_id(z.sha256, "absender", z.teile.get("absender", "")) in ids
        and urteile_sw.get(bewertungs_id(z.sha256, "absender", z.teile.get("absender", ""))) == "andere"
    }
    return {
        "automatisch": population, "stichprobe": len(ids), "gleich": zaehler["gleich"], "andere": zaehler["andere"],
        "unklar": zaehler["unklar"], "ohne_urteil": zaehler[""], "dokumente": len(zeilen),
        "irrefuehrend_samt_andere": len(irrefuehrende_dokumente(zeilen, urteile) | andere_dok),
    }


# --- Stempel: Pruefhaelfte nur nach dem Einfrieren --------------------------------------------------------

STEMPEL_DATEI = EVALS / "echt-eingefroren.json"
STEMPEL_QUELLEN = ("lokal_benennen.py", "lokal_text.py", "lokales_modell.py", "modelle.toml")
AUSGEWERTET_DATEI = "dok-namer-pruefung-ausgewertet.json"
TEILE_OHNE = ("absender", "art", "datum", "ordner")


class StempelFehlt(EvalAbbruch):
    """Die Pruefhaelfte ist nicht eingefroren, oder der Stempel passt nicht mehr."""


class SchonAusgewertet(EvalAbbruch):
    """Die Pruefhaelfte wurde schon einmal ausgewertet."""


def stempel_hash(
    modell: str, ohne: tuple[str, ...] = (), projekt: Path = PROJEKT, *,
    kombination: str = "", ordner_modell: bool = False, variante: str = "",
) -> str:
    """Hash ueber die Dateien der Benennung, die Kombination (Modell, Variante, Kombination, `--ohne`); keine Pfade.

    Prompt und Modellprofil stehen in lokales_modell.py und modelle.toml; fehlen sie, zaehlt das als Marke «fehlt».
    Nicht dazu gehoeren lokal_ausfuehren.py und dok_namer.py: sie aendern die Benennung nicht.
    """
    h = hashlib.sha256()
    for name in STEMPEL_QUELLEN:
        datei = projekt / name
        h.update(name.encode() + b"\0")
        h.update(datei.read_bytes() if datei.is_file() else b"fehlt")
        h.update(b"\0")
    h.update(("modell=" + modell + "|ohne=" + ",".join(sorted(ohne))).encode())
    if kombination or ordner_modell or variante:     # ohne Angaben bleibt der Hash der frueheren Fassung
        h.update(f"|kombination={kombination}|ordner_modell={int(ordner_modell)}|variante={variante}".encode())
    return h.hexdigest()


KATEGORIEN_VORLAGE = "categories.yaml.example"


def kategorien_sha256(projekt: Path = PROJEKT) -> str:
    """sha256 der Ordnervorlage (sie bestimmt die Ordner der Ablage) oder «fehlt»."""
    datei = projekt / KATEGORIEN_VORLAGE
    return sha256_datei(datei) if datei.is_file() else "fehlt"


def friere_ein(
    modell: str, ohne: tuple[str, ...] = (), *, projekt: Path = PROJEKT, datei: Path | None = None,
    kombination: str = "", ordner_modell: bool = False, variante: str = "",
) -> str:
    """Schreibt den Einfrierstempel; danach darf die Pruefhaelfte einmal ausgewertet werden.

    Zusaetzlich (nicht im Stempelhash) stehen der Commit und der sha256 von categories.yaml.example darin;
    `stempel_passt` verlangt, dass die Vorlage unveraendert ist, wenn die Angabe da steht. Aeltere Stempel ohne
    sie bleiben gueltig.
    """
    wert = stempel_hash(modell, ohne, projekt, kombination=kombination, ordner_modell=ordner_modell,
                        variante=variante)
    ziel = datei or (projekt / "evals" / "echt-eingefroren.json")
    ziel.write_text(json.dumps(
        {"schema": "dok-namer-echt-eingefroren-v1", "stempel": wert, "modell": modell, "ohne": sorted(ohne),
         "kombination": kombination, "ordner_modell": ordner_modell, "variante": variante,
         "commit": git_commit(projekt), "kategorien_sha256": kategorien_sha256(projekt)},
        indent=1) + "\n", encoding="utf-8")
    return wert


def lies_stempel(projekt: Path = PROJEKT, datei: Path | None = None) -> dict[str, Any] | None:
    """Der gespeicherte Stempel, oder None."""
    quelle = datei or (projekt / "evals" / "echt-eingefroren.json")
    try:
        daten = json.loads(quelle.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return daten if isinstance(daten, dict) and isinstance(daten.get("stempel"), str) else None


def stempel_passt(daten: dict[str, Any], projekt: Path = PROJEKT) -> bool:
    """Passt der gespeicherte Stempel zu den heutigen Dateien (samt Ordnervorlage, wenn vermerkt) und seiner
    eigenen Kombination?"""
    try:
        if "kategorien_sha256" in daten and daten["kategorien_sha256"] != kategorien_sha256(projekt):
            return False
        return daten["stempel"] == stempel_hash(
            str(daten.get("modell", "regeln")), tuple(daten.get("ohne", ())), projekt,
            kombination=str(daten.get("kombination", "")), ordner_modell=bool(daten.get("ordner_modell", False)),
            variante=str(daten.get("variante", "")))
    except (TypeError, ValueError):
        return False


def pruefe_stempel(
    modell: str, ohne: tuple[str, ...] = (), *, projekt: Path = PROJEKT, datei: Path | None = None
) -> None:
    daten = lies_stempel(projekt, datei)
    if daten is None:
        raise StempelFehlt("Pruefhaelfte nicht eingefroren: Stempel fehlt.")
    if not stempel_passt(daten, projekt) or daten.get("modell") != modell or tuple(daten.get("ohne", ())) != tuple(
            sorted(ohne)):
        raise StempelFehlt("Pruefhaelfte: Einfrierstempel weicht ab; erst erneut einfrieren.")


# --- Dateien und Bericht ----------------------------------------------------------------------------------

NAMENSLISTE = "dok-namer-namensliste.csv"
BEWERTUNG = "dok-namer-bewertung.csv"
BERICHT = "dok-namer-echt-report.md"


def _csv_text(kopf: list[str], zeilen: list[list[str]]) -> str:
    import csv
    import io

    puffer = io.StringIO()
    schreiber = csv.writer(puffer, lineterminator="\n")
    schreiber.writerow(kopf)
    schreiber.writerows(zeilen)
    return puffer.getvalue()


def lade_urteile(pfad: Path) -> dict[str, str]:
    """Liest eine Bewertungsdatei (Spalten `id` und `urteil`); leere Urteile zaehlen nicht."""
    import csv

    urteile: dict[str, str] = {}
    try:
        with pfad.open(encoding="utf-8", newline="") as f:
            leser = csv.DictReader(f)
            if not leser.fieldnames or "id" not in leser.fieldnames or "urteil" not in leser.fieldnames:
                raise EvalAbbruch("Bewertungsdatei: Spalten id und urteil fehlen.")
            for nr, zeile in enumerate(leser, start=2):
                u = (zeile.get("urteil") or "").strip()
                if not u:
                    continue
                if u not in URTEILE:
                    raise EvalAbbruch(f"Bewertungsdatei: ungueltiges Urteil in Zeile {nr}.")
                urteile[(zeile.get("id") or "").strip()] = u
    except (OSError, UnicodeDecodeError, csv.Error):
        raise EvalAbbruch("Bewertungsdatei nicht lesbar.") from None
    return urteile


def schreibe_namensliste(zeilen: list[EvalZeile], pfad: Path) -> None:
    kopf = ["nr", "alt", "absender", "art", "datum", "ordner", "weg", "stufe_absender", "stufe_inhalt",
            "stufe_monat", "stufe_ordner", "soll_absender_im_text", "soll_datum_im_text", "absender_vorschlag",
            "datum_vorschlag_im_text", "datum_rolle", "fehler"]
    daten = [
        [str(i), z.pfad, z.teile.get("absender", ""), z.teile.get("art", ""), z.teile.get("datum", ""), z.ordner,
         z.weg, z.stufen["absender"], z.stufen["inhalt"], z.stufen["monat"], z.stufen["ordner"],
         z.flags.get("soll_absender_im_text", ""), z.flags.get("soll_datum_im_text", ""),
         z.flags.get("absender_vorschlag", ""), z.flags.get("datum_vorschlag_im_text", ""),
         z.flags.get("datum_rolle", ""), z.fehler]
        for i, z in enumerate(zeilen, start=1)
    ]
    schreibe_privat(pfad, _csv_text(kopf, daten))


def schreibe_bewertung(liste: list[dict[str, str]], pfad: Path) -> None:
    kopf = ["id", "teil", "heute", "vorschlag", "flags", "auto", "urteil"]
    schreibe_privat(pfad, _csv_text(kopf, [[e[k] for k in kopf] for e in liste]))


STUFEN_SPALTEN = ("gleich", "schreibweise", "grob", "anders", "leer", "kein_soll")


def _tabelle(zaehler: dict[str, dict[str, int]], spalten: tuple[str, ...]) -> list[str]:
    zeilen = ["| Teil | " + " | ".join(spalten) + " |", "|---|" + "---:|" * len(spalten)]
    for teil, werte in zaehler.items():
        zeilen.append(f"| {teil} | " + " | ".join(str(werte.get(s, 0)) for s in spalten) + " |")
    return zeilen


def _zusatzzahlen_text(a: dict[str, Any]) -> list[str]:
    """Zahlen je Teil, Datum nach Stellen und «vollständig brauchbar»: nur Bericht, jede Zahl mit Nenner."""
    zeilen = [
        "## Zahlen je Teil (nur Bericht; ändern weder E2 noch E3)", "",
        "Nach der Bewertung E1: richtig = gleich, Schreibweise oder Altname falsch; unklar enthält «offen»; «anders» "
        "nur bei Inhalt und Ordner (ohne Urteil). Genauigkeit = richtig von gesetzt (ohne leer und ohne Soll).", "",
        "| Teil | gesetzt | richtig | grob | irreführend | unklar/offen | anders | leer | kein Soll | Genauigkeit |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for teil, z in a["je_teil"].items():
        genau = f"{z['richtig']} von {z['gesetzt']}" if z["gesetzt"] else "–"
        zeilen.append(f"| {teil} | {z['gesetzt']} von {z['dokumente']} | {z['richtig']} | {z['grob']} | "
                      f"{z['irrefuehrend']} | {z['unklar']} | {z['anders']} | {z['leer']} | {z['kein_soll']} | "
                      f"{genau} |")
    d = a["datum_je_stelle"]
    n = d["dokumente"]["mit_soll"]
    zeilen += [
        "", f"Datum nach Stellen ({n} Dokumente mit vollständigem Soll-Datum; ein richtiges Jahr allein zählt für "
        "die Punkte weiter als leer):", "",
        f"- Tag gesetzt: {d['tag']['gesetzt']} von {n}; ganz richtig {d['tag']['richtig']} von {d['tag']['gesetzt']}, "
        f"Monat richtig {d['tag']['monat_richtig']} von {d['tag']['gesetzt']}",
        f"- nur Monat gesetzt: {d['monat']['gesetzt']} von {n}; richtig {d['monat']['richtig']} von "
        f"{d['monat']['gesetzt']}",
        f"- nur Jahr gesetzt: {d['jahr']['gesetzt']} von {n}; richtig {d['jahr']['richtig']}, falsch "
        f"{d['jahr']['falsch']}",
    ]
    b = a["brauchbar"]
    zeilen += [
        "", "## Vollständig brauchbar (nur Bericht)", "",
        "Absender richtig, Inhalt gleich oder grob, Monat richtig; unklar, offen und «kein Soll» zählen nie als "
        "richtig.",
        "", f"- brauchbar: {b['brauchbar']} von {b['dokumente']}",
        f"- brauchbar, wenn ein richtiges Jahr ohne Monat genügt: {b['brauchbar_jahr']} von {b['dokumente']}",
        f"- daneben: {b['ohne_soll']} von {b['dokumente']} Dokumenten ohne vollständiges Soll (nie brauchbar)", "",
    ]
    return zeilen


def _schreibweise_text(sw: dict[str, int] | None) -> list[str]:
    if not sw:
        return []
    return [
        "## Stichprobe der automatischen «Schreibweise» (F9a, nur Bericht; ändert weder E2 noch E3)", "",
        f"Automatisch als Schreibweise gezählt: {sw['automatisch']} Fälle; Stichprobe {sw['stichprobe']} "
        "(fest, nach Hash der Bewertungskennung).",
        f"Urteile: «andere Stelle» {sw['andere']} von {sw['stichprobe']}; daneben unklar {sw['unklar']}, gleich "
        f"{sw['gleich']}, ohne Urteil {sw['ohne_urteil']}. Keine Hochrechnung.",
        f"Zweite Zahl, nicht amtlich (F9c): irreführend samt gefundenen falschen Schreibweisen "
        f"{sw['irrefuehrend_samt_andere']} von {sw['dokumente']} Dokumenten.", "",
    ]


def bericht_text(zahlen: dict[str, Any]) -> str:
    """Bericht nur mit Zahlen (und Namen von Hälften, Modell, Weg, Stufen); nie ein Dateiname."""
    a = zahlen["auswertung"]
    t = zahlen["teilung"]
    zeilen = [
        "# dok-namer echte Eval (nur Zahlen)",
        "",
        f"Hälfte: {zahlen['haelfte']} · Modell: {zahlen['modell']} · ohne: {', '.join(zahlen['ohne']) or '–'} · "
        f"Dauer: {zahlen['dauer_s']} s",
        f"Teilung (Prüfsumme): `{t['pruefsumme']}`",
        f"Benannte PDFs: {t['benannt']} (unlesbar {t['unlesbar']}); Hälften: entwicklung {t['entwicklung']}, "
        f"pruefung {t['pruefung']}; Stichproben: {t['entwicklung_stichprobe']} / {t['pruefung_stichprobe']}",
        f"Ausgewertet: {a['dokumente']} Dokumente (plus Fehler {sum(zahlen['fehler'].values())} = "
        f"{zahlen.get('dokumente_gesamt', a['dokumente'])}) · Weg: "
        + ", ".join(f"{k} {v}" for k, v in zahlen["wege"].items()) + f" · Alarme: {zahlen['alarme']}"
        f" · Namen verworfen: {zahlen['name_verworfen']} · Fehler: "
        + (", ".join(f"{k} {v}" for k, v in zahlen["fehler"].items()) or "keine"),
        *(["Regeln (Schalter): " + ", ".join(f"{k}={'an' if v else 'aus'}" for k, v in zahlen["regeln"].items())]
          if zahlen.get("regeln") else []),
        *([f"Reserve: {zahlen['reserve']['anzahl']} Dokumente (je Dokument unberührt, nicht je Absender); "
           f"Lauf Nr. {zahlen['reserve']['laeufe']} mit diesem Stempel."] if zahlen.get("reserve") else []),
        "",
        "## Stufen je Teil (massgebend: ganze Ablage ohne eigene Datei samt Kopien)",
        "",
        *_tabelle(a["teile"], STUFEN_SPALTEN),
        "",
        "Zum Vergleich, strenge Fassung (nur Ablage der anderen Hälfte):",
        "",
        *_tabelle(a["teile_streng"], STUFEN_SPALTEN),
        "",
        "## Bewertung der «anders» (E1)",
        "",
        *_tabelle(a["urteile"], (*URTEILE, "offen")),
        "",
        f"Irreführende Dokumente: {a['irrefuehrend']} von {a['dokumente']} (Grenze {a['grenze_irrefuehrend']}); "
        f"daneben unklar: {a['unklar']}.",
        f"Ausgeschaltete Teile (E2): {', '.join(a['ausgeschaltet']) or 'keine'}; Ordner "
        f"{'aus' if a['ordner_ausgeschaltet'] else 'bleibt'}.",
        f"Punkte (E3): {a['punkte_teile']} richtige Teile − {STRAFE} × {a['irrefuehrend']} = **{a['punkte']}**.",
        "",
        *_zusatzzahlen_text(a),
        f"Bewertungsliste: {zahlen['bewertung_eintraege']} Einträge, davon ohne Urteil {zahlen['bewertung_offen']}.",
        "",
        *_schreibweise_text(zahlen.get("schreibweise")),
    ]
    return "\n".join(zeilen)


# --- echt_eval ---------------------------------------------------------------------------------------------

def _ohne_anwenden(v: lb.Vorschlag, ohne: tuple[str, ...]) -> None:
    for teil in ohne:
        if teil == "ordner":
            v.ordner = ""
        else:
            v.teile[teil] = ""


def _ablage(
    teilung: Teilung, ausser_sha: str | None = None, nur_haelfte: str | None = None
) -> tuple[tuple[str, str], ...]:
    eintraege: list[tuple[str, str]] = []
    for e in teilung.eintraege:
        if e["sha256"] == ausser_sha or (nur_haelfte and e["haelfte"] != nur_haelfte):
            continue
        eintraege.append((_ordner_von(Path(e["pfad"])), Path(e["pfad"]).name))
    if nur_haelfte is None:
        eintraege.extend((_ordner_von(Path(u["pfad"])), Path(u["pfad"]).name) for u in teilung.unlesbar)
    return tuple(sorted(eintraege))


class _KeinAufruf:
    """Ersetzt Ollama in der Auswertung: gefragt wird nie, es zaehlen nur gespeicherte Antworten."""

    def chat(self, **_: Any) -> Any:
        raise EvalAbbruch("Auswertung fragt kein Modell.")


class _AntwortFehlt(Exception):
    """Zu einem Dokument liegt keine gespeicherte Antwort vor (wird gezaehlt, nicht sofort gemeldet)."""


def _ordner_schluessel(basis: lb.Kontext, teilung: Teilung) -> tuple[str, ...]:
    return tuple(k for k, _ in (basis.kategorien or lb.waehle_kategorien(
        _ordner_von(Path(e["pfad"])) for e in teilung.eintraege)))


def _gespeichertes_modell(
    kopie: Path, modell: str, konfig: dict[str, Any], basis: lb.Kontext, teilung: Teilung
) -> Callable[..., lb.Vorschlag]:
    """Vorschlag aus gespeicherter Antwort und Regeln in der Kombination `konfig` (Stempel oder Angaben der
    Entwicklung); fehlt eine Antwort: `_AntwortFehlt`, gefragt wird nie."""
    import lokales_modell as lm

    prof = lm.profil(modell, variante=konfig.get("variante", ""))
    keys = _ordner_schluessel(basis, teilung)

    def frage(pdf: Path, sha: str, gelesen: Any, kontext: lb.Kontext) -> lb.Vorschlag:
        png = lokal_text.bild_seite_1(pdf)[0] if prof.get("bild", True) else None
        with lm.bildpfad(png) as bild:
            antwort = lm.frage(_modell_eingabe(gelesen), bild, modell, ordner_schluessel=keys, client=_KeinAufruf(),
                               profil_daten=prof, speicher=kopie / lm.ANTWORTEN_DATEI, pdf_sha256=sha)
        if not antwort.aus_speicher:
            raise _AntwortFehlt
        return lb.kombiniere(gelesen.vorschlag, antwort.felder, gelesen.text, kontext, konfig["kombination"],
                             zweit=gelesen.zweit, modell_ordner=bool(konfig.get("ordner_modell")))
    return frage


# --- Regelschalter (--regel), Reserve und Marken (02-09) ------------------------------------------------------

WERTE_AN = ("1", "an", "ja", "true")
WERTE_AUS = ("0", "aus", "nein", "false")
RESERVE_AUSGEWERTET = "dok-namer-reserve-ausgewertet.json"
RESERVE_MARKE = "reserve-marke.json"        # unter evals/ im Repo; nur Schema, Stempel, Commit, Pruefsumme, Anzahl


def regeln_aus_args(angaben: list[str] | None) -> dict[str, bool]:
    """`NAME=WERT` (WERT: 1/an/ja oder 0/aus/nein) zu einem Wörterbuch; jeder Name nur einmal."""
    ergebnis: dict[str, bool] = {}
    for angabe in angaben or []:
        name, gleich, wert = angabe.partition("=")
        name, wert = name.strip(), wert.strip().lower()
        if not gleich or not re.fullmatch(r"[a-z][a-z0-9_]*", name) or wert not in WERTE_AN + WERTE_AUS:
            raise EvalAbbruch("--regel: erwartet NAME=WERT (WERT: 1 oder 0, an oder aus).")
        if name in ergebnis:
            raise EvalAbbruch(f"--regel: {name} doppelt.")
        ergebnis[name] = wert in WERTE_AN
    return ergebnis


def wende_regeln(kontext: lb.Kontext, regeln: dict[str, bool] | None) -> lb.Kontext:
    """Setzt Schalter in `kontext.regeln`. Gibt es den Schalter (oder `Kontext.regeln` selbst) nicht: Abbruch.

    Ohne Angaben bleibt der Kontext unveraendert. `Regelwahl` (frozen) kommt mit 02-10; bis dahin lehnt jede
    Angabe ab, weil es keinen Schalter gibt.
    """
    import dataclasses

    if not regeln:
        return kontext
    wahl = getattr(lb, "Regelwahl", None)
    if wahl is None or "regeln" not in {f.name for f in dataclasses.fields(kontext)}:
        raise EvalAbbruch("--regel: es gibt keinen Schalter " + ", ".join(sorted(regeln)) + ".")
    bekannt = {f.name for f in dataclasses.fields(wahl)}
    fehlend = sorted(set(regeln) - bekannt)
    if fehlend:
        raise EvalAbbruch("--regel: es gibt keinen Schalter " + ", ".join(fehlend) + ".")
    aktuell = getattr(kontext, "regeln", None) or wahl()
    return dataclasses.replace(kontext, regeln=dataclasses.replace(aktuell, **regeln))


def bytegleiche_shas(ordner: Path) -> frozenset[str]:
    """sha256 aller PDFs unter ORDNER (`--ausser-bytegleich`): sie zaehlen nicht zur Reserve."""
    if not ordner.is_dir():
        raise EvalAbbruch("--ausser-bytegleich: kein Verzeichnis.")
    return frozenset(sha256_datei(p) for p in sorted(ordner.rglob("*")) if p.is_file() and p.suffix.lower() == ".pdf")


def reserve_eintraege(teilung: Teilung, ausser_sha: frozenset[str] = frozenset()) -> list[dict[str, Any]]:
    """Die Reserve: Pruefhaelfte ohne die Stichprobe, ohne bytegleiche Kopien der Stichprobe und ohne `ausser_sha`.

    Sie ist je Dokument unberuehrt, nicht je Absender: die Gruppen teilen sich nach Absender, die Reserve hat darum
    teilweise dieselben Absender wie die ausgewertete Pruefstichprobe. Die Zahl gilt nur mit diesem Satz.
    """
    stichprobe_sha = {e["sha256"] for e in teilung.haelfte("pruefung")}
    return [e for e in teilung.haelfte("pruefung", stichprobe=False)
            if not e["stichprobe"] and e["sha256"] not in stichprobe_sha and e["sha256"] not in ausser_sha]


def _lies_marke(pfad: Path) -> dict[str, Any] | None:
    """Eine Marke oder None; eine unlesbare Marke sperrt die Reserve."""
    if not pfad.exists():
        return None
    try:
        daten = json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise EvalAbbruch("Reserve: eine Marke ist unlesbar; die Reserve bleibt gesperrt.") from None
    if not isinstance(daten, dict):
        raise EvalAbbruch("Reserve: eine Marke ist unlesbar; die Reserve bleibt gesperrt.")
    return daten


def _git(projekt: Path, *argumente: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(projekt), *argumente], capture_output=True, text=True, timeout=30,
                          check=False)


def git_commit(projekt: Path) -> str:
    """Der aktuelle Commit des Projekts (40 Hex) oder leer, wenn kein Git da ist."""
    try:
        lauf = _git(projekt, "rev-parse", "HEAD")
    except (OSError, subprocess.SubprocessError):
        return ""
    wert = lauf.stdout.strip()
    return wert if lauf.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", wert) else ""


def marke_committet(pfad: Path, projekt: Path) -> bool:
    """Liegt die Datei im letzten Commit und ist unveraendert gegenueber diesem?"""
    try:
        rel = pfad.relative_to(projekt).as_posix()
        im_commit = _git(projekt, "cat-file", "-e", f"HEAD:{rel}").returncode == 0
        unveraendert = _git(projekt, "diff", "--quiet", "HEAD", "--", rel).returncode == 0
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    return im_commit and unveraendert


def schreibe_reserve_marke(
    kopie: Path, *, modell: str = "regeln", ohne: tuple[str, ...] = (), projekt: Path = PROJEKT,
    erwartet: int | None = None, ausser_bytegleich: Path | None = None,
) -> dict[str, Any]:
    """Schreibt `evals/reserve-marke.json` (der Hauptchat committet sie), ohne Namen und ohne Datei-Hashes.

    Verlangt den passenden Stempel und die vorhandene Teilung. Eine schon liegende, andere Marke wird nie ersetzt.
    """
    pruefe_stempel(modell, ohne, projekt=projekt)
    stempel = lies_stempel(projekt) or {}
    teilung = _teilung_vorhanden(kopie)
    reserve = reserve_eintraege(teilung, bytegleiche_shas(ausser_bytegleich) if ausser_bytegleich else frozenset())
    if erwartet is not None and erwartet != len(reserve):
        raise EvalAbbruch("Reserve: die Anzahl weicht von --erwartet ab.")
    marke = {"schema": "dok-namer-reserve-marke-v1", "stempel": stempel["stempel"], "commit": git_commit(projekt),
             "teilung": teilung.pruefsumme, "anzahl": len(reserve)}
    ziel = projekt / "evals" / RESERVE_MARKE
    alt = _lies_marke(ziel)
    if alt is not None and {k: alt.get(k) for k in ("stempel", "teilung", "anzahl")} != {
            k: marke[k] for k in ("stempel", "teilung", "anzahl")}:
        raise SchonAusgewertet("Reserve: es liegt schon eine andere Marke; sie wird nie ersetzt.")
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(json.dumps(marke, indent=1) + "\n", encoding="utf-8")
    return marke


def _teilung_vorhanden(kopie: Path) -> Teilung:
    """Die Teilung der Kopie; fehlt die Datei, bricht die Reserve ab (sie teilt nie selbst, liest also nichts)."""
    if not (kopie / TEILUNG_DATEI).is_file():
        raise EvalAbbruch("Reserve: die Teilung fehlt; sie entsteht an der Entwicklung.")
    return teile(kopie)


def _pruefe_reserve_marken(
    kopie: Path, stempel: dict[str, Any], teilung: Teilung, anzahl: int, projekt: Path,
    committet: Callable[[Path, Path], bool],
) -> dict[str, Any] | None:
    """Vor dem Lesen: die Marken der Reserve. Gibt die Marke der Kopie zurueck (oder None beim ersten Lauf)."""
    aktuell = stempel.get("stempel", "")
    in_kopie = _lies_marke(kopie / RESERVE_AUSGEWERTET)
    im_repo_pfad = projekt / "evals" / RESERVE_MARKE
    im_repo = _lies_marke(im_repo_pfad)
    for marke in (in_kopie, im_repo):
        if marke is not None and marke.get("stempel") != aktuell:
            raise SchonAusgewertet("Reserve: zu einem anderen Stempel gibt es schon eine Marke.")
    if im_repo is None:
        raise EvalAbbruch("Reserve: die Marke im Repo fehlt; --reserve-marke schreiben, dann committen.")
    if not committet(im_repo_pfad, projekt):
        raise EvalAbbruch("Reserve: die Marke im Repo ist nicht committet.")
    if im_repo.get("teilung") != teilung.pruefsumme or im_repo.get("anzahl") != anzahl:
        raise EvalAbbruch("Reserve: die Marke passt nicht zu Teilung und Anzahl.")
    return in_kopie


def _kombination_der_stufe(
    haelfte: str, modell: str, kombination: str, variante: str, ordner_modell: bool, stempel: dict[str, Any]
) -> dict[str, Any]:
    """Entwicklung mit eigenen Angaben ohne Stempel; Pruefung und Reserve nur nach dem Stempel."""
    if haelfte == "entwicklung" and modell != "regeln" and kombination:
        if kombination not in lb.KOMBINATIONEN:
            raise EvalAbbruch("--kombination: unbekannt.")
        return {"kombination": kombination, "variante": variante, "ordner_modell": ordner_modell}
    return stempel


def echt_eval(
    kopie: Path,
    haelfte: str,
    *,
    modell: str = "regeln",
    bewertung: Path | None = None,
    ohne: tuple[str, ...] = (),
    ausgabe: Path = PROJEKT,
    projekt: Path = PROJEKT,
    ocr: bool = True,
    orte: frozenset[str] | None = None,
    lesbar: Callable[[Path], str | None] | None = None,
    schreibweise: Path | None = None,
    kombination: str = "",
    variante: str = "",
    ordner_modell: bool = False,
    regeln: dict[str, bool] | None = None,
    erwartet: int | None = None,
    ausser_bytegleich: Path | None = None,
    committet: Callable[[Path, Path], bool] = marke_committet,
) -> dict[str, Any]:
    """Echte Eval einer Haelfte der Kopie (done/): «entwicklung», «pruefung» oder «reserve».

    Namen stehen nur in `dok-namer-namensliste.csv` und `dok-namer-bewertung.csv` (0600, gitignoriert). Fehler werden
    als `EvalAbbruch` mit fester Meldung geworfen. Die Auswertung fragt nie ein Modell: mit Modell zaehlen nur
    gespeicherte Antworten (`--antworten-holen`); fehlen welche, bricht sie mit der Anzahl ab, ehe etwas
    ausgewertet oder gemerkt wird.

    Entwicklung mit `kombination` (und `variante`, `ordner_modell`) braucht keinen Stempel; Pruefung und Reserve
    verlangen ihn. `regeln` (`--regel`) gilt nur an der Entwicklung. Die Reserve ist die Pruefhaelfte ohne die
    Stichprobe (und ohne bytegleiche Kopien davon und `ausser_bytegleich`), hoechstens einmal auswertbar: zwei
    Marken (Kopie, Repo) entstehen vor dem ersten Vergleich mit dem Soll.
    """
    import time
    from dataclasses import replace

    if haelfte not in (*HAELFTEN, "reserve"):
        raise EvalAbbruch("Haelfte: entwicklung, pruefung oder reserve.")
    if any(t not in TEILE_OHNE for t in ohne):
        raise EvalAbbruch("--ohne: nur absender, art, datum, ordner.")
    if not (kopie / "done").is_dir():
        raise EvalAbbruch("Kopie ohne done/.")
    if regeln and haelfte != "entwicklung":
        raise EvalAbbruch("--regel: nur an der Entwicklungshaelfte; Pruefung und Reserve laufen mit der Fassung.")
    if erwartet is not None and haelfte != "reserve":
        raise EvalAbbruch("--erwartet gilt nur fuer die Reserve.")
    if ausser_bytegleich is not None and haelfte != "reserve":
        raise EvalAbbruch("--ausser-bytegleich gilt nur fuer die Reserve.")
    eigene = haelfte == "entwicklung" and modell != "regeln" and bool(kombination)
    if haelfte in ("pruefung", "reserve") or (modell != "regeln" and not eigene):
        pruefe_stempel(modell, ohne, projekt=projekt)      # Kombination und Variante stehen im Stempel
    stempel = lies_stempel(projekt) or {}
    konfig = _kombination_der_stufe(haelfte, modell, kombination, variante, ordner_modell, stempel)
    if haelfte == "pruefung" and (kopie / AUSGEWERTET_DATEI).exists():
        # Nur die Urteile zu genau derselben Fassung duerfen nachgetragen werden, sonst nie ein zweites Mal.
        alt = json.loads((kopie / AUSGEWERTET_DATEI).read_text(encoding="utf-8"))
        if bewertung is None or not alt.get("stempel") or alt["stempel"] != stempel.get("stempel"):
            raise SchonAusgewertet("Pruefhaelfte wurde schon einmal ausgewertet.")
    urteile = lade_urteile(bewertung) if bewertung else {}
    urteile_sw = lade_schreibweise(schreibweise) if schreibweise else {}
    try:
        start = time.monotonic()
        ausser_sha = bytegleiche_shas(ausser_bytegleich) if ausser_bytegleich else frozenset()
        if haelfte == "reserve":
            teilung = _teilung_vorhanden(kopie)
            halbe = reserve_eintraege(teilung, ausser_sha)
            if erwartet is not None and erwartet != len(halbe):
                raise EvalAbbruch("Reserve: die Anzahl weicht von --erwartet ab; nichts gelesen, nichts gefragt.")
            marke_kopie = _pruefe_reserve_marken(kopie, stempel, teilung, len(halbe), projekt, committet)
            aliase = aliase_der_kopie(kopie)
        else:
            aliase = aliase_der_kopie(kopie)
            teilung = teile(kopie, aliase=aliase, orte=orte, lesbar=lesbar)
            halbe = teilung.haelfte(haelfte)
            marke_kopie = None
        ortewoerter = lade_orte() if orte is None else orte
        basis = wende_regeln(la.kontext_aus_ordner(kopie), regeln)
        frage_modell = _gespeichertes_modell(kopie, modell, konfig, basis, teilung) if modell != "regeln" else None
        andere = "pruefung" if haelfte == "entwicklung" else "entwicklung"
        ablage_streng = _ablage(teilung, nur_haelfte=andere)
        # Teil 1: lesen und vorschlagen. Noch kein Vergleich mit dem Soll; fehlt eine Antwort, bleibt alles ungemerkt.
        gelesen_je: list[tuple[dict[str, Any], lb.Vorschlag, str, lb.Vorschlag, str, lb.Kontext]] = []
        fehler: dict[str, int] = defaultdict(int)
        fehlen = 0
        for e in halbe:
            pdf = kopie / e["pfad"]
            kontext = replace(basis, ablage=_ablage(teilung, ausser_sha=e["sha256"]))
            try:
                gelesen = la.lies_und_benenne(pdf, kontext, ocr=ocr)
                v, text = gelesen.vorschlag, gelesen.text
                if frage_modell is not None and not gelesen.lesung.unlesbar:
                    v = frage_modell(pdf, e["sha256"], gelesen, kontext)
            except _AntwortFehlt:
                fehlen += 1
                continue
            except EvalAbbruch:
                raise
            except Exception as exc:  # noqa: BLE001 - nur die Art zaehlt, nie der Text
                fehler[type(exc).__name__] += 1
                continue
            _ohne_anwenden(v, ohne)
            streng_v = (lb.benenne_text(text, replace(basis, ablage=ablage_streng), gelesen.zweit)
                        if text.strip() else lb.Vorschlag())
            _ohne_anwenden(streng_v, ohne)
            gelesen_je.append((e, v, text, streng_v, gelesen.weg, kontext))
        if fehlen:
            raise EvalAbbruch(
                f"Gespeicherte Antwort fehlt bei {fehlen} von {len(halbe)} Dokumenten; zuerst --antworten-holen.")
        if haelfte == "reserve":
            # Beide Marken stehen vor dem ersten Vergleich mit dem Soll: ein Absturz danach gibt nichts frei.
            laeufe = int((marke_kopie or {}).get("laeufe", 0)) + 1
            schreibe_privat(kopie / RESERVE_AUSGEWERTET, json.dumps(
                {"schema": "dok-namer-reserve-ausgewertet-v1", "stempel": stempel.get("stempel", ""),
                 "laeufe": laeufe}) + "\n")
        # Teil 2: Vergleich mit dem Soll.
        zeilen: list[EvalZeile] = []
        for e, v, text, streng_v, weg, kontext in gelesen_je:
            soll = soll_aus_datei(e["ordner"], Path(e["pfad"]).name)
            name = lb.bilde_name(v.teile, "")
            verworfen = bool(name) and not lb.pruefe_name(name, v, text, "", kontext)
            zeilen.append(EvalZeile(
                pfad=e["pfad"], sha256=e["sha256"], soll=soll, teile=dict(v.teile), ordner=v.ordner,
                stufen=stufe(v.teile, v.ordner, soll, orte=ortewoerter, aliase=aliase),
                streng=stufe(streng_v.teile, streng_v.ordner, soll, orte=ortewoerter, aliase=aliase),
                flags=zeilen_flags(soll, v, text), weg=weg, alarm=v.alarm, name_verworfen=verworfen))
        gesamt = len(halbe)
        if len(zeilen) + sum(fehler.values()) != gesamt:
            raise EvalAbbruch("Echte Eval: ausgewertet plus Fehler ergibt nicht die Anzahl der Dokumente.")
        liste = bewertungsliste({modell: zeilen}, urteile)
        sw_liste, sw_alle = schreibweise_liste({modell: zeilen}, urteile_sw, orte=ortewoerter, aliase=aliase)
        a = auswertung(zeilen, urteile, stichprobe=gesamt)
        dauer = round(time.monotonic() - start)
        zahlen = {
            "haelfte": haelfte, "modell": modell, "ohne": list(ohne), "dauer_s": dauer,
            "teilung": {**teilung.anzahl(), "pruefsumme": teilung.pruefsumme}, "dokumente_gesamt": gesamt,
            "auswertung": a, "wege": _zaehle([z.weg for z in zeilen]), "alarme": sum(z.alarm for z in zeilen),
            "name_verworfen": sum(z.name_verworfen for z in zeilen), "fehler": dict(fehler),
            "bewertung_eintraege": len(liste),
            "bewertung_offen": sum(1 for x in liste if not x["urteil"] and not x["auto"]),
            "schreibweise": schreibweise_zahlen(sw_liste, sw_alle, zeilen, urteile, urteile_sw),
            "regeln": dict(sorted((regeln or {}).items())),
        }
        if haelfte == "reserve":
            zahlen["reserve"] = {"anzahl": gesamt, "laeufe": laeufe}
        if haelfte == "pruefung":
            schreibe_privat(kopie / AUSGEWERTET_DATEI, json.dumps(
                {"schema": "dok-namer-ausgewertet-v1", "stempel": stempel.get("stempel", "")}) + "\n")
        schreibe_namensliste(zeilen, ausgabe / NAMENSLISTE)
        schreibe_bewertung(liste, ausgabe / BEWERTUNG)
        schreibe_schreibweise(sw_liste, ausgabe / SCHREIBWEISE)
        (ausgabe / BERICHT).write_text(bericht_text(zahlen), encoding="utf-8")
        return zahlen
    except EvalAbbruch:
        raise
    except Exception as exc:  # noqa: BLE001 - nie den Text der Ausnahme weitergeben
        raise EvalAbbruch(f"Echte Eval abgebrochen ({type(exc).__name__}).") from None


# --- Antworten holen (02-09): fragt nur, was fehlt; wertet nichts aus ------------------------------------------

def antworten_holen(
    kopie: Path,
    haelfte: str,
    *,
    modell: str,
    variante: str = "",
    regeln: dict[str, bool] | None = None,
    erwartet: int | None = None,
    ausser_bytegleich: Path | None = None,
    projekt: Path = PROJEKT,
    client: Any | None = None,
    ocr: bool = True,
    orte: frozenset[str] | None = None,
    lesbar: Callable[[Path], str | None] | None = None,
    melde: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Holt die Antworten des lokalen Modells fuer «entwicklung» oder «reserve» und speichert sie in der Kopie.

    Nennt zuerst, wie viele fehlen, fragt nur diese (mit den Schaltern der Stufe) und wertet nichts aus: Rueckgabe und
    Meldungen enthalten nur Anzahlen und Fehlerarten. Fortsetzbar: bereits gespeicherte Antworten werden nie ein
    zweites Mal gefragt. Fuer die Reserve gilt der Stempel (Modell und Variante), `--regel` ist dort verboten; die
    Reserve selbst wird dabei nicht ausgewertet und keine Marke geschrieben.
    """
    from dataclasses import replace

    import lokales_modell as lm

    if haelfte not in ("entwicklung", "reserve"):
        raise EvalAbbruch("--antworten-holen: Haelfte entwicklung oder reserve.")
    if not modell or modell == "regeln":
        raise EvalAbbruch("--antworten-holen: verlangt --modell mit einem Modell.")
    if not (kopie / "done").is_dir():
        raise EvalAbbruch("Kopie ohne done/.")
    if haelfte == "reserve":
        if regeln:
            raise EvalAbbruch("--regel: nur an der Entwicklungshaelfte.")
        stempel = lies_stempel(projekt) or {}
        pruefe_stempel(modell, tuple(stempel.get("ohne", ())), projekt=projekt)
        if stempel.get("variante", "") != variante:
            raise EvalAbbruch("--variante: weicht vom Stempel ab; die Antworten wuerden nicht verwendet.")
    elif erwartet is not None or ausser_bytegleich is not None:
        raise EvalAbbruch("--erwartet und --ausser-bytegleich gelten nur fuer die Reserve.")
    try:
        prof = lm.profil(modell, variante=variante)
        if haelfte == "reserve":
            teilung = _teilung_vorhanden(kopie)
            halbe = reserve_eintraege(teilung, bytegleiche_shas(ausser_bytegleich) if ausser_bytegleich
                                      else frozenset())
            if erwartet is not None and erwartet != len(halbe):
                raise EvalAbbruch("Reserve: die Anzahl weicht von --erwartet ab; nichts gelesen, nichts gefragt.")
        else:
            teilung = teile(kopie, aliase=aliase_der_kopie(kopie), orte=orte, lesbar=lesbar)
            halbe = teilung.haelfte("entwicklung")
        basis = wende_regeln(la.kontext_aus_ordner(kopie), regeln)
        keys = _ordner_schluessel(basis, teilung)
        speicher = kopie / lm.ANTWORTEN_DATEI
        vorhanden = unlesbar = 0
        offen: list[tuple[dict[str, Any], Any, bytes | None]] = []
        for e in halbe:
            pdf = kopie / e["pfad"]
            gelesen = la.lies_und_benenne(pdf, replace(basis, ablage=_ablage(teilung, ausser_sha=e["sha256"])),
                                          ocr=ocr)
            if gelesen.lesung.unlesbar:
                unlesbar += 1
                continue
            png = lokal_text.bild_seite_1(pdf)[0] if prof.get("bild", True) else None
            with lm.bildpfad(png) as bild:
                da = lm.frage(_modell_eingabe(gelesen), bild, modell, ordner_schluessel=keys, client=_KeinAufruf(),
                              profil_daten=prof, speicher=speicher, pdf_sha256=e["sha256"])
            if da.aus_speicher:
                vorhanden += 1
            else:
                offen.append((e, gelesen, png))
        melde(f"{len(offen)} von {len(halbe)} Antworten fehlen ({vorhanden} da, {unlesbar} unlesbar).")
        fehler: Counter = Counter()
        gespeichert = serie = 0
        if offen:
            c = client or _ollama_client(float(prof.get("zeitlimit_s", 180)))
            try:
                vorhandene = _namen_der_modelle(c.list())
            except Exception:  # noqa: BLE001
                raise EvalAbbruch("Ollama antwortet nicht (Ollama-App starten).") from None
            if modell not in vorhandene:
                raise EvalAbbruch(f"Modell fehlt: {modell} (wird nicht geladen).")
        for nr, (e, gelesen, png) in enumerate(offen, start=1):
            with lm.bildpfad(png) as bild:
                antwort = lm.frage(_modell_eingabe(gelesen), bild, modell, ordner_schluessel=keys, client=c,
                                   profil_daten=prof, speicher=speicher, pdf_sha256=e["sha256"])
            if antwort.fehler:
                fehler[antwort.fehler] += 1
                serie += 1
                if serie >= AUSFALL_SERIE:
                    raise EvalAbbruch("Modell ausgefallen: zehn Fehler in Folge; der gleiche Befehl macht weiter.")
            else:
                gespeichert += 1
                serie = 0
            if nr % 10 == 0 or nr == len(offen):
                melde(f"Antworten {nr}/{len(offen)}")
        zahlen = {"haelfte": haelfte, "dokumente": len(halbe), "vorhanden": vorhanden, "unlesbar": unlesbar,
                  "gefragt": len(offen), "gespeichert": gespeichert, "fehler": dict(fehler)}
        melde(f"Fertig: {gespeichert} gespeichert, Fehler {dict(fehler) or 'keine'}; nichts ausgewertet.")
        return zahlen
    except EvalAbbruch:
        raise
    except Exception as exc:  # noqa: BLE001 - nie den Text der Ausnahme weitergeben
        raise EvalAbbruch(f"Antworten holen abgebrochen ({type(exc).__name__}).") from None


# --- Modelllauf (Plan 02-05): drei Modelle und «Regeln allein» auf denselben echten Dokumenten ------------------

FORTSCHRITT_DATEI = "dok-namer-modelllauf.json"
MODELL_BERICHT = "dok-namer-modelllauf-report.md"
PROBE_SEKUNDEN = 600            # hoechstens 10 Minuten
AUSFALL_SERIE = 10              # zehn Fehler in Folge nach der Probe: das Modell ist ausgefallen
ZULAESSIG_UNGUELTIG = 0.05      # E4: hoechstens 5 % ungueltige Antworten
ZULAESSIG_MEDIAN_S = 60         # E4: Median hoechstens 60 s
GLEICHSTAND_PUNKTE = 6          # E4: bis 6 Punkte Unterschied entscheidet weniger irrefuehrend, dann die Zeit
KONTEXT_RESERVE = 0.15          # prompt_eval_count mit 15 % Reserve unter num_ctx
PROBE_BILD_WERT = "Quarzfeld Zyklopenwerk"      # erfunden: steht nur im Bild
PROBE_ENDE_WERT = "Eibenstein Mondgarn"         # erfunden: steht nur am Ende des maximalen Textes


class ProbeVerstoss(EvalAbbruch):
    """Ein Verstoss der Probe: der Lauf haelt an. Die Meldung nennt Modell und Grund, nie ein Dokument."""


def entscheide(modelle: dict[str, dict[str, Any]], regeln_punkte: int) -> dict[str, str]:
    """E4: Wahl nach Punkten. `modelle[tag]` = {kombinationen: {modus: {punkte, irrefuehrend}}, zeit, ungueltig,
    ausgefallen}. Zulaessig: nicht ausgefallen, hoechstens 5 % ungueltig, Median hoechstens 60 s. Je Modell zaehlt die
    beste seiner Kombinationen; Gleichstand nur zwischen Modellen (bis 6 Punkte). «Regeln allein» gewinnt nur mit
    mehr Punkten als jedes Modell.
    """
    kandidaten: list[tuple[str, str, int, int, float]] = []
    for tag, m in modelle.items():
        if m.get("ausgefallen") or m.get("ungueltig", 0) > ZULAESSIG_UNGUELTIG or m.get("zeit", 0) > ZULAESSIG_MEDIAN_S:
            continue
        kombis = m.get("kombinationen", {})
        if not kombis:
            continue
        modus = min(kombis, key=lambda k: (-kombis[k]["punkte"], kombis[k]["irrefuehrend"], lb.KOMBINATIONEN.index(k)
                                           if k in lb.KOMBINATIONEN else 9))
        kandidaten.append((tag, modus, kombis[modus]["punkte"], kombis[modus]["irrefuehrend"], m.get("zeit", 0)))
    if not kandidaten:
        return {"weg": "regeln", "kombination": "", "grund": "kein Modell zulaessig"}
    spitze = max(k[2] for k in kandidaten)
    kreis = [k for k in kandidaten if spitze - k[2] <= GLEICHSTAND_PUNKTE]
    tag, modus, punkte, irre, _ = min(kreis, key=lambda k: (k[3], k[4], k[0]))
    if regeln_punkte > spitze:
        return {"weg": "regeln", "kombination": "", "grund": "Regeln allein haben mehr Punkte als jedes Modell"}
    return {"weg": tag, "kombination": modus, "grund": f"{punkte} Punkte, irrefuehrend {irre}"}


def _namen_der_modelle(antwort: Any) -> set[str]:
    modelle = antwort["models"] if isinstance(antwort, dict) else getattr(antwort, "models", [])
    namen: set[str] = set()
    for m in modelle:
        name = m.get("model") or m.get("name") if isinstance(m, dict) else getattr(m, "model", None) or getattr(
            m, "name", None)
        if name:
            namen.add(str(name))
    return namen


def _ollama_client(zeitlimit: float) -> Any:
    import ollama

    import lokales_modell as lm
    return ollama.Client(host=lm.HOST, timeout=zeitlimit)


def vorab_pruefen(kopie: Path, tags: list[str], client: Any | None = None) -> list[str]:
    """Alles, was der Lauf braucht, auf einmal: gs, tesseract, reportlab, Ollama, jedes Modell, done/ der Kopie.

    Gibt die Maengel als feste Meldungen zurueck (leer = alles da). Es wird nichts geladen.
    """
    import shutil

    maengel: list[str] = []
    for werkzeug in ("gs", "tesseract"):
        if not shutil.which(werkzeug):
            maengel.append(f"{werkzeug} fehlt")
    try:
        import reportlab  # noqa: F401
    except ImportError:
        maengel.append("reportlab fehlt (erfundene Probedokumente)")
    if not (kopie / "done").is_dir():
        maengel.append("Kopie ohne done/")
    try:
        antwort = (client or _ollama_client(10.0)).list()
    except Exception:  # noqa: BLE001
        maengel.append("Ollama antwortet nicht (Ollama-App starten)")
        return maengel
    vorhanden = _namen_der_modelle(antwort)
    for tag in tags:
        if tag not in vorhanden:
            maengel.append(f"Modell fehlt: {tag} (wird nicht geladen)")
    return maengel


# Probedokumente: erfunden, zur Laufzeit erzeugt (nie echter Text).

def _probe_seite(pfad: Path, zeilen: list[str]) -> bytes:
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(pfad))
    for nr, zeile in enumerate(zeilen):
        c.drawString(60, 800 - 22 * nr, zeile)
    c.save()
    png, fehler = lokal_text.bild_seite_1(pfad)
    if not png:
        raise EvalAbbruch(f"Probe: Bild nicht erzeugt ({fehler or 'leer'}).")
    return png


def probe_dokumente(ordner: Path) -> list[dict[str, Any]]:
    """Drei erfundene Dokumente: ein normales, eines mit einem Wert nur im Bild, eines mit einem Wert nur am Ende
    des maximalen Textes."""
    import lokales_modell as lm

    fuell = "Wir danken fuer Ihren Auftrag und senden die vereinbarte Lieferung der Waren mit freundlichen Gruessen."
    normal = ["Marmorbach Flussgarn AG", "Bachweg 3, 9999 Musterdorf", "Musterdorf, 12. Februar 2025", "RECHNUNG",
              fuell]
    bildnur = [PROBE_BILD_WERT + " AG", "Talweg 9, 9999 Musterdorf", "Musterdorf, 5. Februar 2025", "RECHNUNG"]
    kopf = "Rechnung\nBitte zahlen Sie den offenen Betrag innert dreissig Tagen.\n"
    luecke = (fuell + "\n") * ((lm.MAX_ZEICHEN - 200 - len(kopf)) // (len(fuell) + 1))
    ende = f"\n{PROBE_ENDE_WERT} AG\nRechnung vom 3. Februar 2025\n"
    text_ende = (kopf + luecke)[: lm.MAX_ZEICHEN - len(ende)] + ende
    return [
        {"art": "normal", "text": "\n".join(normal), "bild": _probe_seite(ordner / "p1.pdf", normal),
         "erwartet": "Marmorbach"},
        {"art": "bild", "text": "Rechnung\nBitte zahlen Sie den offenen Betrag innert dreissig Tagen.\n",
         "bild": _probe_seite(ordner / "p2.pdf", bildnur), "erwartet": "Quarzfeld"},
        {"art": "ende", "text": text_ende, "bild": _probe_seite(ordner / "p3.pdf", ["RECHNUNG"]),
         "erwartet": "Eibenstein"},
    ]


def _fortschritt_laden(kopie: Path, stempel: str) -> dict[str, Any]:
    leer = {"schema": "dok-namer-modelllauf-v1", "stempel": stempel, "probe": {}, "zeiten": {}, "serie": {},
            "ausgefallen": [], "probe_sek": {}}
    try:
        daten = json.loads((kopie / FORTSCHRITT_DATEI).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return leer
    if not isinstance(daten, dict) or daten.get("schema") != leer["schema"]:
        return leer
    if daten.get("stempel") != stempel:           # der Code hat sich geaendert: Probe und Serien neu
        daten.update(probe={}, serie={}, ausgefallen=[], stempel=stempel, probe_sek={})
    return {**leer, **daten}


def _fortschritt_speichern(kopie: Path, daten: dict[str, Any]) -> None:
    schreibe_privat(kopie / FORTSCHRITT_DATEI, json.dumps(daten, sort_keys=True) + "\n")


def _probe_fuer_modell(
    tag: str, varianten_reihe: list[str], dokumente: list[dict[str, Any]], dev_dokumente: list[dict[str, Any]],
    ordner_schluessel: tuple[str, ...], client: Any, frist: float, jetzt: Callable[[], float],
) -> tuple[str, float]:
    """Probe eines Modells; gibt (Variante, mittlere Sekunden je Aufruf) zurueck oder wirft ProbeVerstoss."""
    import lokales_modell as lm

    erster: ProbeVerstoss | None = None
    ergebnisse: list[tuple[str, float, int]] = []
    for variante in varianten_reihe:
        prof = lm.profil(tag, variante=variante)
        alle = dokumente + dev_dokumente
        zeiten: list[float] = []
        gelesen: set[str] = set()
        leer = ungueltig = 0
        verstoss: str | None = None
        for d in alle:
            if jetzt() > frist:
                raise ProbeVerstoss(f"Probe {tag}: Zeitgrenze von 10 Minuten ueberschritten.")
            start = jetzt()
            with lm.bildpfad(d["bild"]) as pfad:
                antwort = lm.frage(d["text"], pfad, tag, ordner_schluessel=ordner_schluessel, client=client,
                                   profil_daten=prof)
            zeiten.append(jetzt() - start)
            if antwort.fehler == "abgeschnitten":
                verstoss = "done_reason length (Antwort abgeschnitten)"
            elif antwort.fehler == "ungueltig":
                ungueltig += 1
                verstoss = verstoss or "Schema ungueltig (keine lesbare Antwort)"
            elif antwort.fehler:
                verstoss = verstoss or f"Aufruf fehlgeschlagen ({antwort.fehler})"
            elif prof.get("num_ctx", 8192) * (1 - KONTEXT_RESERVE) < antwort.prompt_eval_count:
                verstoss = verstoss or "prompt_eval_count ohne 15 % Reserve unter num_ctx"
            if antwort.felder is not None:
                if not any(antwort.felder.values()):
                    leer += 1
                if d.get("erwartet") and d["erwartet"].lower() in antwort.felder.get("absender", "").lower():
                    gelesen.add(d["art"])
        if verstoss is None and leer == len(alle):
            verstoss = "alle Antworten leer oder unbekannt"
        if verstoss is None and not {"bild", "ende"} <= gelesen:
            verstoss = "Wert im Bild oder am Ende des Textes nicht gelesen"
        if verstoss is None:
            ergebnisse.append((variante, sum(zeiten) / len(zeiten), ungueltig))
        elif erster is None:
            erster = ProbeVerstoss(f"Probe {tag} ({variante}): {verstoss}.")
        if verstoss is None and "nuextract" not in str(lm.profil(tag).get("rollen", "")):
            break          # die erste Variante ohne Verstoss genuegt; nur NuExtract prueft beide
    if not ergebnisse:
        raise erster or ProbeVerstoss(f"Probe {tag}: kein Ergebnis.")
    beste = min(ergebnisse, key=lambda r: (r[2], varianten_reihe.index(r[0])))
    return beste[0], beste[1]


def _sek_median(werte: list[float]) -> float:
    if not werte:
        return 0.0
    s = sorted(werte)
    m = len(s) // 2
    return float(s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2)


def _modell_eingabe(gelesen: Any) -> str:
    """Der Text fuer das Modell: Textebene, dann OCR (wie in der Vorschau)."""
    les = gelesen.lesung
    return "\n".join(t for t in (les.textebene, les.ocr) if t.strip())


def modelllauf(
    kopie: Path,
    *,
    modelle: list[str] | None = None,
    bewertung: Path | None = None,
    ausgabe: Path = PROJEKT,
    projekt: Path = PROJEKT,
    client: Any | None = None,
    ocr: bool = True,
    orte: frozenset[str] | None = None,
    lesbar: Callable[[Path], str | None] | None = None,
    probe_sekunden: float = PROBE_SEKUNDEN,
    jetzt: Callable[[], float] | None = None,
    melde: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Messlauf: Vorabpruefung, Probe, je Modell die Entwicklung und die versiegelte Pruefhaelfte, Bericht.

    Fortsetzbar (Antwortspeicher und Fortschrittsdatei in der Kopie), ohne Eingaben, ohne Namen in der Ausgabe.
    Die Pruefhaelfte wird nur gefragt und gespeichert, nie ausgewertet und nie gezeigt.
    """
    import tempfile
    import time
    from dataclasses import replace

    import lokales_modell as lm

    jetzt = jetzt or time.monotonic
    kopie = Path(kopie)
    try:
        profile = lm.lade_profile(projekt / "modelle.toml")
        tags = modelle or [t for t in profile.get("profil", {}) if t]
        maengel = vorab_pruefen(kopie, tags, client)
        if maengel:
            raise EvalAbbruch("Vorabpruefung: " + "; ".join(maengel) + ".")
        melde(f"Vorabpruefung: Ollama, {len(tags)} Modelle, gs, tesseract, done/ vorhanden.")
        aliase = aliase_der_kopie(kopie)
        teilung = teile(kopie, aliase=aliase, orte=orte, lesbar=lesbar)
        ortewoerter = lade_orte() if orte is None else orte
        basis = la.kontext_aus_ordner(kopie)
        keys = tuple(k for k, _ in (basis.kategorien or lb.waehle_kategorien(
            _ordner_von(Path(e["pfad"])) for e in teilung.eintraege)))
        speicher = kopie / lm.ANTWORTEN_DATEI
        stempel = stempel_hash("modelllauf", (), projekt)
        fort = _fortschritt_laden(kopie, stempel)
        dev, pruef = teilung.haelfte("entwicklung"), teilung.haelfte("pruefung")

        def kontext_fuer(e: dict[str, Any]) -> lb.Kontext:
            return replace(basis, ablage=_ablage(teilung, ausser_sha=e["sha256"]))

        def client_fuer(tag: str) -> Any:
            return client or _ollama_client(float(lm.profil(tag).get("zeitlimit_s", 180)))

        # --- Probe ------------------------------------------------------------------------------------
        offen = [t for t in tags if t not in fort["probe"]]
        if offen:
            melde(f"Probe: {len(offen)} Modelle, hoechstens {int(probe_sekunden // 60)} Minuten.")
            frist = jetzt() + probe_sekunden
            with tempfile.TemporaryDirectory() as tmp:
                probe_docs = probe_dokumente(Path(tmp))
                dev_probe: list[dict[str, Any]] = []
                kandidaten = []
                for e in dev[:3]:
                    gel = la.lies_und_benenne(kopie / e["pfad"], kontext_fuer(e), ocr=ocr)
                    png, _ = lokal_text.bild_seite_1(kopie / e["pfad"])
                    kandidaten.append({"art": "dev", "text": _modell_eingabe(gel)[: lm.MAX_ZEICHEN], "bild": png})
                if kandidaten:
                    dev_probe = [max(kandidaten, key=lambda d: len(d["text"]))] + [
                        d for d in kandidaten if d is not max(kandidaten, key=lambda d: len(d["text"]))]
                for tag in offen:
                    reihe = list(lm.varianten(tag)) or [""]
                    variante, sek = _probe_fuer_modell(
                        tag, reihe, probe_docs, dev_probe, keys, client_fuer(tag), frist, jetzt)
                    fort["probe"][tag] = variante
                    fort["probe_sek"][tag] = sek
                    _fortschritt_speichern(kopie, fort)
                    melde(f"Probe bestanden: {tag}, Variante {variante or 'Standard'}, {sek:.1f} s je Aufruf.")
        rest = sum(len(dev) + len(pruef) for _ in tags)
        schaetzung = sum(fort["probe_sek"].get(t, 30.0) * (len(dev) + len(pruef)) for t in tags)
        melde(f"Hochrechnung: {rest} Aufrufe, rund {int(schaetzung // 60)} Minuten; es geht ohne Rueckfrage weiter.")

        # --- Entwicklung und Pruefhaelfte je Modell hintereinander ------------------------------------
        gelesen_dev: dict[str, Any] = {}
        antworten: dict[str, dict[str, Any]] = {t: {} for t in tags}
        zaehler: dict[str, Counter] = {t: Counter() for t in tags}
        for nr_modell, tag in enumerate(tags, start=1):
            if tag in fort["ausgefallen"]:
                melde(f"Modell {tag}: ausgefallen, wird uebersprungen.")
                continue
            prof = lm.profil(tag, variante=fort["probe"].get(tag, ""))
            c = client_fuer(tag)
            for stufe_name, halbe in (("Entwicklung", dev), ("Pruefhaelfte", pruef)):
                for i, e in enumerate(halbe, start=1):
                    if tag in fort["ausgefallen"]:
                        break
                    pdf = kopie / e["pfad"]
                    kontext = kontext_fuer(e)
                    if e["sha256"] not in gelesen_dev:
                        gelesen_dev[e["sha256"]] = la.lies_und_benenne(pdf, kontext, ocr=ocr)
                    gel = gelesen_dev[e["sha256"]]
                    if gel.lesung.unlesbar:
                        continue
                    png = None
                    if prof.get("bild", True):
                        png, _ = lokal_text.bild_seite_1(pdf)
                    start = jetzt()
                    with lm.bildpfad(png) as bild:
                        antwort = lm.frage(_modell_eingabe(gel), bild, tag, ordner_schluessel=keys, client=c,
                                           profil_daten=prof, speicher=speicher, pdf_sha256=e["sha256"])
                    sek = jetzt() - start
                    if not antwort.aus_speicher:
                        fort["zeiten"].setdefault(tag, {})[e["sha256"]] = round(sek, 2)
                    fort["serie"][tag] = fort["serie"].get(tag, 0) + 1 if antwort.fehler else 0
                    if fort["serie"][tag] >= AUSFALL_SERIE:
                        fort["ausgefallen"].append(tag)
                        melde(f"Modell {tag}: zehn Fehler in Folge, ausgefallen; die anderen laufen weiter.")
                    if stufe_name == "Entwicklung":
                        antworten[tag][e["sha256"]] = antwort
                    zaehler[tag][f"{stufe_name}_aufrufe"] += 1
                    zaehler[tag][f"{stufe_name}_fehler"] += bool(antwort.fehler)
                    if i % 10 == 0 or i == len(halbe):
                        _fortschritt_speichern(kopie, fort)
                        melde(f"Modell {nr_modell}/{len(tags)} {tag}: {stufe_name} {i}/{len(halbe)}")
            _fortschritt_speichern(kopie, fort)

        # --- Auswertung der Entwicklungshaelfte ---------------------------------------------------------
        urteile = lade_urteile(bewertung) if bewertung else {}
        wege: dict[str, list[EvalZeile]] = {"regeln": []}
        for tag in tags:
            for modus in lb.KOMBINATIONEN:
                wege[f"{tag}|{modus}"] = []
        for e in dev:
            gel = gelesen_dev.get(e["sha256"])
            if gel is None or gel.lesung.unlesbar:
                continue
            soll = soll_aus_datei(e["ordner"], Path(e["pfad"]).name)
            kontext = kontext_fuer(e)

            def zeile(v: lb.Vorschlag, label: str, _e=e, _soll=soll, _gel=gel) -> EvalZeile:
                st = stufe(v.teile, v.ordner, _soll, orte=ortewoerter, aliase=aliase)
                return EvalZeile(pfad=_e["pfad"], sha256=_e["sha256"], soll=_soll, teile=dict(v.teile),
                                 ordner=v.ordner, stufen=st, streng=dict(st), flags=zeilen_flags(_soll, v, _gel.text),
                                 weg=label, alarm=v.alarm)
            wege["regeln"].append(zeile(gel.vorschlag, "regeln"))
            for tag in tags:
                antwort = antworten[tag].get(e["sha256"])
                felder = antwort.felder if antwort else None
                for modus in lb.KOMBINATIONEN:
                    v = lb.kombiniere(gel.vorschlag, felder, gel.text, kontext, modus, zweit=gel.zweit,
                                      modell_ordner=True)
                    wege[f"{tag}|{modus}"].append(zeile(v, f"{tag}|{modus}"))
        liste = bewertungsliste(wege, urteile)
        auswertungen = {w: auswertung(z, urteile, stichprobe=len(dev)) for w, z in wege.items()}
        modell_info: dict[str, dict[str, Any]] = {}
        for tag in tags:
            ant = list(antworten[tag].values())
            geleert: Counter = Counter()
            for a in ant:
                geleert.update(a.geleert)
            zeiten = [fort["zeiten"].get(tag, {}).get(e["sha256"]) for e in dev]
            modell_info[tag] = {
                "ungueltig": (sum(1 for a in ant if a.fehler == "ungueltig") / len(ant)) if ant else 0.0,
                "fehler": dict(Counter(a.fehler for a in ant if a.fehler)), "geleert": dict(geleert),
                "zeit": _sek_median([z for z in zeiten if z is not None]), "antworten": len(ant),
                "ausgefallen": tag in fort["ausgefallen"], "variante": fort["probe"].get(tag, ""),
                "pruef_aufrufe": zaehler[tag]["Pruefhaelfte_aufrufe"],
                "pruef_fehler": zaehler[tag]["Pruefhaelfte_fehler"],
                "kombinationen": {m: {"punkte": auswertungen[f"{tag}|{m}"]["punkte"],
                                      "irrefuehrend": auswertungen[f"{tag}|{m}"]["irrefuehrend"]}
                                  for m in lb.KOMBINATIONEN},
            }
        vorlaeufig = entscheide(modell_info, auswertungen["regeln"]["punkte"])
        zahlen = {"teilung": {**teilung.anzahl(), "pruefsumme": teilung.pruefsumme}, "wege": auswertungen,
                  "modelle": modell_info, "vorlaeufig": vorlaeufig, "bewertung_eintraege": len(liste),
                  "bewertung_offen": sum(1 for x in liste if not x["urteil"] and not x["auto"])}
        namensliste = [replace(z, weg=label) for label, zs in wege.items() for z in zs]
        schreibe_namensliste(namensliste, ausgabe / NAMENSLISTE)
        schreibe_bewertung(liste, ausgabe / BEWERTUNG)
        (ausgabe / MODELL_BERICHT).write_text(modell_bericht_text(zahlen), encoding="utf-8")
        return zahlen
    except EvalAbbruch:
        raise
    except Exception as exc:  # noqa: BLE001 - nie den Text der Ausnahme weitergeben
        raise EvalAbbruch(f"Modelllauf abgebrochen ({type(exc).__name__}).") from None


def modell_bericht_text(zahlen: dict[str, Any]) -> str:
    """Bericht des Messlaufs: nur Zahlen und Modellnamen; die Pruefhaelfte erscheint nur als Anzahl Aufrufe."""
    t = zahlen["teilung"]
    zeilen = [
        "# dok-namer Modelllauf (nur Zahlen)", "",
        f"Teilung `{t['pruefsumme']}`: Stichproben {t['entwicklung_stichprobe']} / {t['pruefung_stichprobe']}", "",
        "## Modelle", "",
        "| Modell | Variante | Antworten | ungültig | Median s | ausgefallen | Prüfhälfte gefragt (Fehler) |",
        "|---|---|---:|---:|---:|---|---:|",
    ]
    for tag, m in zahlen["modelle"].items():
        zeilen.append(f"| {tag} | {m['variante'] or '–'} | {m['antworten']} | {m['ungueltig'] * 100:.1f} % | "
                      f"{m['zeit']:.1f} | {'ja' if m['ausgefallen'] else 'nein'} | "
                      f"{m['pruef_aufrufe']} ({m['pruef_fehler']}) |")
    zeilen += ["", "Fehlerarten und geleerte Felder (Entwicklung):", ""]
    for tag, m in zahlen["modelle"].items():
        zeilen.append(f"- {tag}: Fehler {m['fehler'] or '–'}; geleert {m['geleert'] or '–'}")
    zeilen += ["", "## Wege (Entwicklungshälfte, Punkte vorläufig bis zur Bewertung E1)", "",
               "| Weg | Punkte | irreführend | unklar | ausgeschaltet |", "|---|---:|---:|---:|---|"]
    for weg, a in zahlen["wege"].items():
        aus = ", ".join([*a["ausgeschaltet"], *(["ordner"] if a["ordner_ausgeschaltet"] else [])]) or "–"
        zeilen.append(f"| {weg} | {a['punkte']} | {a['irrefuehrend']} | {a['unklar']} | {aus} |")
    v = zahlen["vorlaeufig"]
    zeilen += ["", f"Vorläufige Wahl nach E4 (ohne Bewertung): {v['weg']} {v['kombination']} ({v['grund']}).",
               f"Bewertungsliste: {zahlen['bewertung_eintraege']} Einträge, davon ohne Urteil "
               f"{zahlen['bewertung_offen']}.",
               "Die Prüfhälfte ist versiegelt: Antworten gespeichert, nicht ausgewertet.", ""]
    return "\n".join(zeilen)
