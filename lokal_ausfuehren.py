"""Lokal benennen, Ausfuehrung (Phase 02, Plan 02-06): Vorschau, Ausfuehren, Rueckweg.

`vorschau` zaehlt alle PDFs eines Ordners je Grund und schreibt `dok-namer-plan.json` (0600, kein Text, mit
Planhash); keine PDF aendert sich. `ausfuehren` fuehrt genau diesen Plan aus, ohne neu zu rechnen: je Datei
Journalzeile (F_FULLFSYNC), dann ein einziger exklusiver Umbenennungsaufruf relativ zu geoeffneten Ordnern
(macOS renameatx_np, Linux renameat2), nie ein Ueberschreiben und kein Loeschen von PDFs; am Ziel wird die geprueft
Datei nachgewiesen, sonst geht sie zurueck. `zurueck` fuehrt das Journal rueckwaerts an die exakten alten Pfade.
Der Ordner ist waehrend jedes Befehls gesperrt (flock). Meldungen und Berichte enthalten nur Zahlen, nie einen Namen.

Aus lokal_benennen.py umgezogen: `scandatum_dateien`, `kontext_aus_ordner`, `_lade_uid_und_domain`. Was laut Journal
von dok-namer selbst stammt, ist kein Wissen: es bestaetigt weder Absender noch Ordner.
lokal_benennen.py enthaelt nur noch die Benennung (Grundlage des Einfrierstempels).
"""

from __future__ import annotations

import contextlib
import ctypes
import errno
import fcntl
import hashlib
import json
import os
import re
import secrets
import stat
import sys
from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

import lokal_benennen as lb
import lokal_text
from dok_namer import MAX_FILENAME_LENGTH, load_categories, load_sender_aliases, sanitize_filename

PROJEKT = Path(__file__).resolve().parent
JOURNAL = "dok-namer-journal.jsonl"
PLAN_SCHEMA = "dok-namer-plan-v2"
VORSCHAU_BERICHT = "dok-namer-vorschau-report.md"
OHNE_TEILE = ("absender", "art", "datum", "ordner")
ANTWORTEN = "dok-namer-antworten.jsonl"
PROBE_PRAEFIX = ".dok-namer-probe-"
GRUENDE = ("im_plan", "sprechender_name", "in_done_oder_unsicher", "unlesbar", "nichts_belegt", "ausgenommen",
           "verknuepfung", "begleitdatei")
RENAME_EXCL_MACOS = 0x4
RENAME_NOFOLLOW_ANY_MACOS = 0x10
RENAME_NOREPLACE_LINUX = 1
OFFEN = os.O_RDONLY | os.O_NOFOLLOW
VERZEICHNIS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


class PlanFehler(RuntimeError):
    """Abbruch der Vorschau, des Ausfuehrens oder des Rueckwegs. Die Meldung ist fest und nennt nie einen Namen."""


class PfadUngueltig(PlanFehler):
    """Pfad fuehrt aus dem Ordner oder ueber einen Symlink: je Datei gezaehlt (`pfad_ungueltig`), im Vorlauf Halt."""


def scandatum_dateien(ordner: Path) -> list[Path]:
    """PDFs mit Scandatum-Namen in ORDNER, review/ und unrecognized/ (nicht rekursiv)."""
    orte = [ordner, ordner / "review", ordner / "unrecognized"]
    return sorted(
        p for ort in orte if ort.is_dir() for p in ort.iterdir()
        if p.is_file() and p.suffix.lower() == ".pdf" and lb.ist_scandatum_name(p.stem))


def _lade_uid_und_domain(datei: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Optionale Felder `uid` und `domain` aus absender.yaml."""
    if not datei.is_file():
        return {}, {}
    import yaml

    uids: dict[str, str] = {}
    domains: dict[str, str] = {}
    for eintrag in yaml.safe_load(datei.read_text(encoding="utf-8")) or []:
        if not isinstance(eintrag, dict) or not eintrag.get("name"):
            continue
        name = lb._namensform(lb._WORT_RE.findall(str(eintrag["name"])))
        ziffern = re.sub(r"\D", "", str(eintrag.get("uid") or ""))
        if len(ziffern) == 9:
            uids[ziffern] = name
        domain = str(eintrag.get("domain") or "").lower().strip().removeprefix("www.")
        if domain:
            domains[domain] = name
    return uids, domains


def _ablage_pdfs(ordner: Path, ablage: Path | None) -> tuple[Path | None, list[tuple[str, Path]]]:
    """(Wurzel der Ablage, [(Themenordner, Datei)]); die Endung .pdf zaehlt in beliebiger Schreibweise."""
    quelle = ablage or ordner
    done = quelle / "done" if (quelle / "done").is_dir() else (quelle if ablage else None)
    if done is None:
        return None, []
    eintraege = []
    for pdf in sorted(p for p in done.rglob("*") if _ist_pdf(p.name) and p.is_file()):
        unter = pdf.relative_to(done).parts
        eintraege.append((unter[0] if len(unter) > 1 else "", pdf))
    return done, eintraege


def _eigene_bewegungen(ordner: Path, ablage: Path | None) -> tuple[set[Path], set[str], int]:
    """(neue Pfade, sha256, Zahl unlesbarer Zeilen) aus den Journalen der Ablage und des Ordners.

    Alles, was nicht zurueckgefuehrt ist, zaehlt als eigenes Ergebnis. Ist ein Journal selbst nicht lesbar: Halt.
    """
    quelle = ablage or ordner
    wurzeln = {Path(ordner).resolve(), Path(quelle).resolve()}
    if Path(quelle).resolve().name == "done":
        wurzeln.add(Path(quelle).resolve().parent)
    pfade: set[Path] = set()
    shas: set[str] = set()
    unlesbar = 0
    for wurzel in sorted(wurzeln):
        if not wurzel.is_dir():
            continue
        fd, echt = _oeffne_ordner(wurzel)
        try:
            zeilen, kaputt = _journal_lesen(fd)
        finally:
            os.close(fd)
        unlesbar += kaputt
        for eintrag in _letzter_zustand(zeilen).values():
            if eintrag["letzte"] != "zurueck" and "neu" in eintrag:
                pfade.add(echt / eintrag["neu"])
                shas.add(eintrag["sha256"])
    return pfade, shas, unlesbar


def _eigene_eintraege(ordner: Path, ablage: Path | None) -> frozenset[tuple[str, str]]:
    """Eintraege der Ablage, die laut Journal von dok-namer stammen (neuer Pfad oder gleicher Inhalt)."""
    pfade, shas, _ = _eigene_bewegungen(ordner, ablage)
    done, eintraege = _ablage_pdfs(ordner, ablage)
    if done is None or not shas:
        return frozenset()
    echt = done.resolve()
    return frozenset((o, p.name) for o, p in eintraege
                     if echt / p.relative_to(done) in pfade or sha256_von(p) in shas)


def kontext_aus_ordner(ordner: Path, ablage: Path | None = None) -> lb.Kontext:
    """Aliasse, Ablage und Kategorien aus der Umgebung (nur gelesen; bleibt im Prozess)."""
    quelle = ablage or ordner
    eintraege = [(o, p.name) for o, p in _ablage_pdfs(ordner, ablage)[1]]
    uids, domains = _lade_uid_und_domain(quelle / "absender.yaml")
    datei = quelle / "categories.yaml"
    return lb.Kontext(
        ablage=tuple(eintraege),
        aliase=load_sender_aliases(source_folder=quelle),
        kategorien=load_categories(datei) if datei.is_file() else None,
        uids=uids,
        domains=domains,
        eigene=_eigene_eintraege(ordner, ablage),
    )


def scandatum_von(pdf: Path) -> str:
    """Scandatum der Datei: aus dem Namen, sonst Erstellungsdatum der PDF, sonst leer (dann gilt heute)."""
    aus_namen = lb.scandatum(pdf.stem)
    if aus_namen:
        return aus_namen
    try:
        stat = pdf.stat()
        zeit = getattr(stat, "st_birthtime", None) or stat.st_mtime
        return datetime.fromtimestamp(zeit).strftime("%Y%m%d")
    except (OSError, ValueError, OverflowError):
        return ""


def _geschuetzt(funktion):
    """Unerwartete Ausnahmen werden zu `PlanFehler` mit der Klasse allein: ein Dateiname steht nie in einer Meldung."""
    import functools

    @functools.wraps(funktion)
    def innen(*args, **kwargs):
        try:
            return funktion(*args, **kwargs)
        except PlanFehler:
            raise
        except Exception as exc:  # noqa: BLE001
            raise PlanFehler(f"abgebrochen ({type(exc).__name__})") from None

    return innen


def sha256_von(pfad: Path) -> str:
    h = hashlib.sha256()
    with pfad.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# --- Einstellung aus der eingefrorenen Fassung --------------------------------------------------

def einstellung(projekt: Path = PROJEKT) -> dict[str, Any]:
    """Tag, Kombination, ausgeschaltete Teile und Stempelzustand; ohne Stempel: Regeln allein, nicht eingefroren."""
    import lokal_eval

    daten = lokal_eval.lies_stempel(projekt)
    if daten is None:
        return {"modell": "", "ohne": (), "kombination": "einig-sonst-einzeln", "ordner_modell": False,
                "variante": "", "eingefroren": False,
                "stempel": lokal_eval.stempel_hash("regeln", (), projekt)}
    modell = str(daten.get("modell", "regeln"))
    ohne = tuple(sorted(str(t) for t in daten.get("ohne", ())))
    kombination = str(daten.get("kombination", "")) or "einig-sonst-einzeln"
    return {
        "modell": "" if modell == "regeln" else modell, "ohne": ohne, "kombination": kombination,
        "ordner_modell": bool(daten.get("ordner_modell", False)), "variante": str(daten.get("variante", "")),
        "eingefroren": lokal_eval.stempel_passt(daten, projekt), "stempel": daten["stempel"],
    }


def _teile_pruefen(ohne) -> tuple[str, ...]:
    teile = tuple(sorted({t.strip() for x in ohne for t in str(x).split(",") if t.strip()}))
    if any(t not in OHNE_TEILE for t in teile):
        raise PlanFehler("--ohne: nur absender, art, datum, ordner.")
    return teile


def _nummern(ausser) -> set[int]:
    try:
        return {int(n) for x in ausser for n in str(x).split(",") if n.strip()}
    except ValueError:
        raise PlanFehler("--ausser: Nummern, durch Komma getrennt.") from None


def _plan_hash(plan: dict[str, Any]) -> str:
    roh = json.dumps({k: v for k, v in plan.items() if k != "plan_hash"}, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(roh.encode("utf-8")).hexdigest()


def lade_plan(pfad: Path) -> dict[str, Any]:
    """Liest einen Plan und prueft Schema und Planhash; sonst PlanFehler."""
    try:
        fd = os.open(pfad, OFFEN | os.O_NONBLOCK)              # ein Symlink als Plan wird nicht gefolgt
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError("keine regulaere Datei")
            roh = b"".join(iter(lambda: os.read(fd, 1 << 20), b""))
        finally:
            os.close(fd)
        plan = json.loads(roh.decode("utf-8"))
    except (OSError, ValueError):
        raise PlanFehler("Plan fehlt oder ist nicht lesbar.") from None
    if not isinstance(plan, dict) or plan.get("schema") != PLAN_SCHEMA or not isinstance(plan.get("eintraege"), list):
        raise PlanFehler("Plan hat ein unbekanntes Format.")
    if plan.get("plan_hash") != _plan_hash(plan):
        raise PlanFehler("Planhash stimmt nicht: der Plan wurde veraendert.")
    return plan


# --- Namen und Ziele aus gespeicherten Teilen -----------------------------------------------------

def _ziel(alt: str, teile: dict[str, str], ordner: str, ohne: tuple[str, ...]) -> tuple[str, dict[str, str]]:
    """(neuer relativer Pfad oder «», wirksame Teile) aus den belegten Teilen; ausgeschaltete Teile fehlen."""
    wirksam = {t: ("" if t in ohne else teile.get(t, "")) for t in lb.TEILE}
    name = lb.bilde_name(wirksam, Path(alt).stem)
    if not name:
        return "", wirksam
    if "ordner" in ohne:
        eltern = Path(alt).parent.as_posix()
        return (name if eltern == "." else f"{eltern}/{name}"), wirksam
    if not ordner or ordner == lb.ORDNER_UNSICHER:
        return f"{lb.ORDNER_UNSICHER}/{name}", wirksam
    return f"done/{ordner}/{name}", wirksam


def _zaehlung(eintraege: list[dict[str, Any]], uebrige: Counter) -> dict[str, int]:
    z: Counter = Counter(uebrige)
    for e in eintraege:
        z[e["grund"]] += 1
    zahlen = {g: z.get(g, 0) for g in GRUENDE}
    zahlen["alle_pdfs"] = sum(zahlen.values())
    return zahlen


def _grund(e: dict[str, Any]) -> str:
    if e.get("fehler") == "unlesbar":
        return "unlesbar"
    return "im_plan" if e["neu"] else "nichts_belegt"


# --- Vorschau -------------------------------------------------------------------------------------

def lies_und_benenne(pdf: Path, kontext: lb.Kontext, *, ocr: bool = True) -> lokal_text.Gelesen:
    """Der gemeinsame Weg von Vorschau und echter Eval: Textebene, sonst OCR, Regeln mit zweiter Lesung."""
    verdacht = (lambda t: lb.verdacht(t, kontext)) if kontext.regeln.zweite_lesung else None
    return lokal_text.lies_fuer(
        pdf, lambda t, z=None, p=None: lb.benenne_text(t, kontext, z, p), ocr_erlaubt=ocr, mit_zweiter=True,
        verdacht=verdacht)


def _ablage_infos(ordner: Path, ablage: Path | None) -> list[tuple[str, str, str]]:
    return [(o, p.name, sha256_von(p)) for o, p in _ablage_pdfs(ordner, ablage)[1]]


def _ist_pdf(name: str) -> bool:
    return os.path.splitext(name)[1].lower() == ".pdf"


def _pdf_namen(ordner: Path, alle: bool) -> list[Path]:
    """Alle Dateinamen mit Endung .pdf in beliebiger Schreibweise; Symlinks auf Ordner werden nicht gefolgt."""
    gefunden: list[Path] = []
    if alle:
        for wurzel, _verz, dateien in os.walk(ordner, followlinks=False):
            gefunden += [Path(wurzel) / n for n in dateien if _ist_pdf(n)]
        return sorted(gefunden)
    orte = [ordner]
    for name in ("review", "unrecognized"):
        ort = ordner / name
        if ort.is_dir() and not ort.is_symlink():
            orte.append(ort)
    for ort in orte:
        gefunden += [ort / n for n in os.listdir(ort) if _ist_pdf(n)]
    return sorted(gefunden)


def _kandidaten_und_rest(ordner: Path, alle: bool) -> tuple[list[Path], Counter]:
    """(PDFs, die einen Namen bekommen koennen; Zaehler fuer die uebrigen). Symlinks und `._*` werden nie gelesen."""
    rest: Counter = Counter()
    kandidaten: list[Path] = []
    for p in _pdf_namen(ordner, alle):
        if p.name.startswith("._"):
            rest["begleitdatei"] += 1                  # Begleitdatei von macOS auf fremden Dateisystemen
            continue
        try:
            modus = p.lstat().st_mode
        except OSError:
            continue
        if stat.S_ISLNK(modus):
            rest["verknuepfung"] += 1
            continue
        if not stat.S_ISREG(modus):
            continue
        teile = p.relative_to(ordner).parts
        if teile[0] in ("done", lb.ORDNER_UNSICHER) and len(teile) > 1:
            rest["in_done_oder_unsicher"] += 1
        elif not lb.ist_scandatum_name(p.stem):
            rest["sprechender_name"] += 1
        else:
            kandidaten.append(p)
    return kandidaten, rest


def _frage_modell(
    pdf: Path, gelesen: lokal_text.Gelesen, v: lb.Vorschlag, ktx: lb.Kontext, einst: dict[str, Any], sha: str,
    speicher: Path, client: Any, schluessel: tuple[str, ...], zaehler: Counter,
) -> lb.Vorschlag:
    import lokales_modell as lm

    tag = einst["modell"]
    prof = lm.profil(tag, variante=einst["variante"])
    les = gelesen.lesung
    text = "\n".join(t for t in (les.textebene, les.ocr) if t.strip())
    png = None
    if prof.get("bild", True):
        png, fehler = lokal_text.bild_seite_1(pdf)
        if fehler:
            zaehler[f"bild_{fehler}"] += 1
    with lm.bildpfad(png) as bild:
        antwort = lm.frage(text, bild, tag, ordner_schluessel=schluessel, client=client, profil_daten=prof,
                           speicher=speicher, pdf_sha256=sha)
    zaehler["modell_fragen"] += not antwort.aus_speicher
    zaehler["modell_aus_speicher"] += antwort.aus_speicher
    if antwort.fehler:
        zaehler[f"modell_{antwort.fehler}"] += 1
    for grund, n in antwort.geleert.items():
        zaehler[f"modell_leer_{grund}"] += n
    if antwort.felder is None:
        return v
    return lb.kombiniere(v, antwort.felder, gelesen.text, ktx, einst["kombination"],
                         zweit=gelesen.zweit, modell_ordner=einst["ordner_modell"])


def _plan_schreiben(ordner: Path, plan: dict[str, Any]) -> Path:
    import lokal_eval

    plan["plan_hash"] = _plan_hash(plan)
    pfad = ordner / lb.PLAN_DATEI
    lokal_eval.schreibe_privat(pfad, json.dumps(plan, ensure_ascii=False, indent=1) + "\n")
    return pfad


def _ausgabe_schreiben(plan: dict[str, Any], ausgabe: Path) -> None:
    import lokal_eval

    kopf = ["nr", "alt", "neu", "absender", "art", "datum", "ordner", "grund"]
    zeilen = [[str(e["nr"]), e["alt"], e["neu"], e["teile"].get("absender", ""), e["teile"].get("art", ""),
               e["teile"].get("datum", ""), e["ordner"], e["grund"]] for e in plan["eintraege"]]
    lokal_eval.schreibe_privat(ausgabe / lokal_eval.NAMENSLISTE, lokal_eval._csv_text(kopf, zeilen))
    z = plan["zaehlung"]
    texte = [
        "# dok-namer Vorschau (nur Zahlen)", "",
        f"Fassung: {'eingefroren' if plan['eingefroren'] else 'nicht eingefroren'} · Modell: "
        f"{plan['modell'] or 'regeln'} · Kombination: {plan['kombination']} · ohne: {', '.join(plan['ohne']) or '–'}",
        "", "| Grund | Anzahl |", "|---|---:|",
        *[f"| {g} | {z.get(g, 0)} |" for g in GRUENDE],
        f"| **alle PDFs** | **{z['alle_pdfs']}** |", "",
        f"Davon bytegleich in der Ablage: {z['in_ablage_bytegleich']}. Alarme: {plan['alarme']}.",
        "Modell und Lesung: " + (", ".join(f"{k} {v}" for k, v in sorted(plan["modell_zahlen"].items())) or "–"), "",
    ]
    (ausgabe / VORSCHAU_BERICHT).write_text("\n".join(texte), encoding="utf-8")


def _neuer_plan_aus_plan(
    ordner: Path, ohne: tuple[str, ...], ausser: set[int], ausgabe: Path
) -> tuple[Path, dict[str, int]]:
    """`--ohne` oder `--ausser` auf einen vorhandenen Plan: keine PDF gelesen, kein Aufruf, neuer Hash."""
    plan = lade_plan(ordner / lb.PLAN_DATEI)
    gesamt = tuple(sorted(set(plan["ohne"]) | set(ohne)))
    uebrig = Counter(plan.get("uebrige", {}))
    for e in plan["eintraege"]:
        if e["nr"] in ausser:
            e["grund"] = "ausgenommen"
            e["neu"] = ""
            continue
        if e["grund"] in ("unlesbar", "ausgenommen"):
            continue
        e["neu"], _ = _ziel(e["alt"], e["teile"], e["ordner"], gesamt)
        e["grund"] = _grund(e)
    plan["ohne"] = list(gesamt)
    plan["zaehlung"] = {**_zaehlung(plan["eintraege"], uebrig), "in_ablage_bytegleich":
                        plan["zaehlung"]["in_ablage_bytegleich"]}
    pfad = _plan_schreiben(ordner, plan)
    _ausgabe_schreiben(plan, ausgabe)
    return pfad, plan["zaehlung"]


@_geschuetzt
def vorschau_mit_zahlen(ordner: Path, ablage: Path | None = None, **kwargs: Any) -> tuple[Path, dict[str, int]]:
    """Zaehlt alle PDFs je Grund und schreibt den Plan nach ORDNER (0600); keine PDF aendert sich. Ordner gesperrt."""
    with _sperre(Path(ordner)) as (fd, echt):
        _pruefe_begleitdateien(fd)
        return _vorschau_gesperrt(fd, echt, ablage, **kwargs)


def _vorschau_gesperrt(
    fd: int, ordner: Path, ablage: Path | None = None, *, alle: bool = False, ohne=(), ausser=(),
    projekt: Path = PROJEKT, ausgabe: Path = PROJEKT, client: Any = None, ocr: bool = True,
) -> tuple[Path, dict[str, int]]:
    ohne_neu, nummern = _teile_pruefen(ohne), _nummern(ausser)
    if (ohne_neu or nummern) and _lstat(fd, lb.PLAN_DATEI) is not None:
        return _neuer_plan_aus_plan(ordner, ohne_neu, nummern, ausgabe)
    einst = einstellung(projekt)
    gesamt_ohne = tuple(sorted(set(einst["ohne"]) | set(ohne_neu)))
    basis = kontext_aus_ordner(ordner, ablage)
    infos = _ablage_infos(ordner, ablage)
    bekannte_sha = {h for _, _, h in infos}
    schluessel = tuple(k for k, _ in (basis.kategorien or lb.waehle_kategorien(o for o, _, _ in infos)))
    kandidaten, rest = _kandidaten_und_rest(ordner, alle)
    speicher = ordner / ANTWORTEN
    zaehler: Counter = Counter()
    unlesbare_zeilen = _eigene_bewegungen(ordner, ablage)[2]
    if unlesbare_zeilen:
        zaehler["journal_unlesbar"] = unlesbare_zeilen
    eintraege: list[dict[str, Any]] = []
    for nr, pdf in enumerate(kandidaten, start=1):
        alt = pdf.relative_to(ordner).as_posix()
        sha = sha256_von(pdf)
        e: dict[str, Any] = {"nr": nr, "alt": alt, "neu": "", "sha256": sha, "teile": {}, "belegt": {},
                             "ordner": "", "alarm": 0, "fehler": "", "grund": "nichts_belegt"}
        eintraege.append(e)
        if nr in nummern:
            e["grund"] = "ausgenommen"
            continue
        zaehler["in_ablage_bytegleich"] += sha in bekannte_sha
        ktx = replace(basis, ablage=tuple((o, n) for o, n, h in infos if h != sha), scandatum=scandatum_von(pdf))
        gelesen = lies_und_benenne(pdf, ktx, ocr=ocr)
        if gelesen.lesung.unlesbar:
            e["fehler"] = "unlesbar"
            e["grund"] = "unlesbar"
            continue
        v = gelesen.vorschlag
        if einst["modell"]:
            v = _frage_modell(pdf, gelesen, v, ktx, einst, sha, speicher, client, schluessel, zaehler)
        e["neu"], wirksam = _ziel(alt, v.teile, v.ordner, gesamt_ohne)
        alarm = v.alarm
        if e["neu"]:
            pruef = lb.Vorschlag(teile=wirksam, gewaehlt=v.gewaehlt, pruef=v.pruef)
            if not lb.pruefe_name(Path(e["neu"]).name, pruef, gelesen.text, pdf.stem, ktx):
                alarm += 1
                e["neu"] = ""
        e.update(teile=dict(v.teile), belegt={t: bool(v.teile.get(t)) for t in lb.TEILE}, ordner=v.ordner,
                 alarm=alarm)
        e["grund"] = _grund(e)
    in_ablage = zaehler.pop("in_ablage_bytegleich", 0)
    zahlen = {**_zaehlung(eintraege, rest), "in_ablage_bytegleich": in_ablage}
    plan = {
        "schema": PLAN_SCHEMA, "stempel": einst["stempel"], "eingefroren": einst["eingefroren"],
        "modell": einst["modell"], "variante": einst["variante"], "kombination": einst["kombination"],
        "ordner_modell": einst["ordner_modell"], "ohne": list(gesamt_ohne),
        "alarme": sum(e["alarm"] for e in eintraege), "modell_zahlen": dict(zaehler),
        "uebrige": dict(rest), "zaehlung": zahlen, "eintraege": eintraege,
    }
    pfad = _plan_schreiben(ordner, plan)
    _ausgabe_schreiben(plan, ausgabe)
    return pfad, zahlen


def vorschau(ordner: Path, ablage: Path | None = None, **kwargs: Any) -> Path:
    """Schreibt den Plan (alt -> neu) nach ORDNER; keine PDF aendert sich."""
    return vorschau_mit_zahlen(ordner, ablage, **kwargs)[0]


# --- Systemaufruf, Pfade ueber Deskriptoren, Sperre -------------------------------------------------

def _plattform() -> str:
    return sys.platform


def _libc() -> Any:
    return ctypes.CDLL(None, use_errno=True)


def _komponente(name: str) -> bytes:
    if not isinstance(name, str) or name in ("", ".", "..") or "/" in name or "\0" in name:
        raise PfadUngueltig("Pfad fuehrt aus dem Ordner.")
    return os.fsencode(name)


def _umbenennen_exklusiv(von_fd: int, von: str, nach_fd: int, nach: str) -> None:
    """Ein einziger Systemaufruf: `von` (relativ zu `von_fd`) wird `nach` (relativ zu `nach_fd`), ohne Ueberschreiben.

    macOS: renameatx_np mit RENAME_EXCL|RENAME_NOFOLLOW_ANY; Linux: renameat2 mit RENAME_NOREPLACE. Ziel vorhanden:
    FileExistsError. Kann das System oder Dateisystem es nicht (ENOTSUP, EINVAL, ENOSYS, Symbol fehlt): PlanFehler,
    kein Rueckfall. Namen sind einzelne Komponenten.
    """
    alt, neu = _komponente(von), _komponente(nach)
    plattform = _plattform()
    if plattform == "darwin":
        symbol, flags = "renameatx_np", RENAME_EXCL_MACOS | RENAME_NOFOLLOW_ANY_MACOS
    elif plattform.startswith("linux"):
        symbol, flags = "renameat2", RENAME_NOREPLACE_LINUX
    else:
        raise PlanFehler("Exklusives Umbenennen ist auf diesem System nicht vorgesehen.")
    try:
        funktion = getattr(_libc(), symbol)
    except (AttributeError, OSError):
        raise PlanFehler("Exklusives Umbenennen fehlt auf diesem System.") from None
    funktion.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    funktion.restype = ctypes.c_int
    ctypes.set_errno(0)
    if funktion(von_fd, alt, nach_fd, neu, flags) == 0:
        return
    fehler = ctypes.get_errno()
    if fehler in (errno.ENOTSUP, errno.EOPNOTSUPP, errno.EINVAL, errno.ENOSYS):
        raise PlanFehler("Dieses Dateisystem kann nicht exklusiv umbenennen.")
    raise OSError(fehler, os.strerror(fehler))


def _voll_sync(fd: int) -> None:
    """F_FULLFSYNC, wo vorhanden (macOS: fsync allein leert den Plattencache nicht), sonst fsync."""
    voll = getattr(fcntl, "F_FULLFSYNC", None)
    if voll is not None:
        try:
            fcntl.fcntl(fd, voll)
            return
        except OSError:
            pass
    os.fsync(fd)


def _sichern(*fds: int | None) -> None:
    """Die Verzeichnisse sichern, in denen eine Bewegung stattfand."""
    gesehen: set[int] = set()
    for fd in fds:
        if fd is not None and fd not in gesehen:
            gesehen.add(fd)
            _voll_sync(fd)


def _teile(rel: Any) -> tuple[str, ...]:
    """Die Teile des relativen Pfads `rel`; absolute Pfade, «..», «.», leere Teile, «\\» und NUL werden abgewiesen."""
    if not isinstance(rel, str) or not rel or rel.startswith(("/", "\\")) or "\\" in rel or "\0" in rel:
        raise PfadUngueltig("Pfad fuehrt aus dem Ordner.")
    teile = tuple(rel.split("/"))
    if any(t in ("", ".", "..") for t in teile):
        raise PfadUngueltig("Pfad fuehrt aus dem Ordner.")
    return teile


def _oeffne_ordner(ordner: Path) -> tuple[int, Path]:
    """ORDNER einmal aufloesen (er selbst darf ein Symlink sein) und am Deskriptor festhalten."""
    try:
        echt = Path(ordner).resolve(strict=True)
        return os.open(echt, VERZEICHNIS), echt
    except (OSError, RuntimeError):
        raise PlanFehler("Kein Verzeichnis.") from None


@contextlib.contextmanager
def _sperre(ordner: Path):
    """Sperre auf ORDNER (flock auf dem Deskriptor, ohne Sperrdatei); frei am Ende des Blocks oder des Prozesses.

    Grenze: verschachtelte Ordner und andere Rechner sperren sich nicht; dann schuetzt die exklusive Bewegung.
    """
    fd, echt = _oeffne_ordner(ordner)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise PlanFehler("Ein anderer Lauf benutzt diesen Ordner.") from None
        except OSError:
            raise PlanFehler("Dieses Dateisystem kann den Ordner nicht sperren.") from None
        yield fd, echt
    finally:
        os.close(fd)


def _lstat(dir_fd: int | None, name: str) -> os.stat_result | None:
    """Der Eintrag selbst (ein Symlink wird nicht verfolgt); None, wenn es ihn nicht gibt."""
    if dir_fd is None:
        return None
    try:
        return os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except FileNotFoundError:
        return None


def _oeffne_eltern(ordner_fd: int, rel: str, anlegen: bool = False) -> tuple[int, str]:
    """(Deskriptor des Elternordners, Name) fuer `rel`, Komponente fuer Komponente ohne einen Symlink zu folgen.

    Der Aufrufer schliesst den Deskriptor. Fehlt ein Ordner: FileNotFoundError, mit `anlegen` wird er angelegt.
    Ein Symlink oder eine Datei auf dem Weg: PfadUngueltig.
    """
    teile = _teile(rel)
    aktuell = os.dup(ordner_fd)
    try:
        for teil in teile[:-1]:
            try:
                weiter = os.open(teil, VERZEICHNIS, dir_fd=aktuell)
            except FileNotFoundError:
                if not anlegen:
                    raise
                angelegt_hier = True
                try:
                    os.mkdir(teil, 0o777, dir_fd=aktuell)
                except FileExistsError:
                    angelegt_hier = False
                weiter = os.open(teil, VERZEICHNIS, dir_fd=aktuell)
                if angelegt_hier:
                    _voll_sync(aktuell)
            except OSError as exc:
                if exc.errno in (errno.ENOTDIR, errno.ELOOP):
                    raise PfadUngueltig("Pfad fuehrt ueber eine Verknuepfung oder aus dem Ordner.") from None
                raise
            os.close(aktuell)
            aktuell = weiter
        return aktuell, teile[-1]
    except BaseException:
        os.close(aktuell)
        raise


def _eltern_wenn_da(ordner_fd: int, rel: str) -> tuple[int | None, str]:
    """Wie `_oeffne_eltern`, aber (None, Name), wenn ein Ordner auf dem Weg fehlt."""
    try:
        return _oeffne_eltern(ordner_fd, rel)
    except FileNotFoundError:
        return None, _teile(rel)[-1]


def _schliesse(*fds: int | None) -> None:
    for fd in fds:
        if fd is not None:
            with contextlib.suppress(OSError):
                os.close(fd)


def _pruefe_begleitdateien(fd: int) -> None:
    """Plan, Zwischendatei, Antwortdatei und Journal in ORDNER: fehlen oder regulaer, nie ein Symlink. Sonst Halt."""
    for name in (lb.PLAN_DATEI, lb.PLAN_DATEI + ".tmp", ANTWORTEN, JOURNAL):
        st = _lstat(fd, name)
        if st is not None and not stat.S_ISREG(st.st_mode):
            raise PlanFehler("Eine Datei des Laufs ist keine regulaere Datei: nichts veraendert.")


# --- Vorprobe, Quelle, exklusive Bewegung mit Beweis ------------------------------------------------

def _lese_klein(fd: int, name: str) -> bytes:
    f = os.open(name, OFFEN, dir_fd=fd)
    try:
        return os.read(f, 64)
    finally:
        os.close(f)


def _vorprobe(fd: int) -> None:
    """Kann dieses Dateisystem exklusiv umbenennen? Zwei eigene Probedateien in ORDNER; danach entfernt.

    Frei → gelingt; belegt → FileExistsError, beide Inhalte unveraendert. Jede andere Antwort: Halt.
    """
    marke = secrets.token_hex(6)
    a, b, c = (f"{PROBE_PRAEFIX}{marke}-{x}" for x in "abc")
    try:
        for name, inhalt in ((a, b"a"), (b, b"b")):
            p = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
            with os.fdopen(p, "wb") as f:
                f.write(inhalt)
        _umbenennen_exklusiv(fd, a, fd, c)                       # frei: muss gelingen
        try:
            _umbenennen_exklusiv(fd, c, fd, b)                   # belegt: muss scheitern
        except FileExistsError:
            pass
        else:
            raise PlanFehler("Das Dateisystem ueberschreibt beim Umbenennen: nichts bewegt.")
        if _lese_klein(fd, b) != b"b" or _lese_klein(fd, c) != b"a":
            raise PlanFehler("Das Dateisystem hat die Probe veraendert: nichts bewegt.")
    except PlanFehler:
        raise
    except OSError:
        raise PlanFehler("Exklusives Umbenennen ist auf diesem Dateisystem nicht moeglich.") from None
    finally:
        for name in (a, b, c):                                   # nur die eigenen Probedateien
            with contextlib.suppress(OSError):
                os.unlink(name, dir_fd=fd)


def _schluessel(st: os.stat_result) -> tuple[int, int, int, int]:
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def _sha_fd(fd: int) -> str:
    h = hashlib.sha256()
    os.lseek(fd, 0, os.SEEK_SET)
    while block := os.read(fd, 1 << 20):
        h.update(block)
    return h.hexdigest()


@dataclass
class _Quelle:
    """Die geoeffnete, regulaere Datei: Deskriptor, sha256 ueber ihn, Zustand vor und nach dem Hash."""
    fd: int
    sha: str
    vor: tuple[int, int, int, int]
    nach: tuple[int, int, int, int]


def _oeffne_quelle(dir_fd: int | None, name: str) -> _Quelle | None:
    """Datei ohne Symlink-Folgen oeffnen, regulaer verlangen, Hash ueber den Deskriptor. None: gibt es nicht."""
    if dir_fd is None:
        return None
    try:
        fd = os.open(name, OFFEN | os.O_NONBLOCK, dir_fd=dir_fd)
    except FileNotFoundError:
        return None
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOTDIR):
            raise PfadUngueltig("Pfad fuehrt ueber eine Verknuepfung.") from None
        raise
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise PfadUngueltig("Keine regulaere Datei.")
        vor = _schluessel(st)
        sha = _sha_fd(fd)
        return _Quelle(fd, sha, vor, _schluessel(os.fstat(fd)))
    except BaseException:
        os.close(fd)
        raise


def _ziel_stimmt(nach_dir: int, nach: str, q: _Quelle) -> bool:
    """Ist am Ziel die geprueft Datei? Gleiche Inode, Groesse, mtime wie vor und nach dem Hash, sonst zweiter Hash."""
    try:
        fd = os.open(nach, OFFEN | os.O_NONBLOCK, dir_fd=nach_dir)
    except OSError:
        return False
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or (st.st_dev, st.st_ino) != q.vor[:2]:
            return False
        if (st.st_size, st.st_mtime_ns) == q.vor[2:] == q.nach[2:]:
            return True
        return _sha_fd(fd) == q.sha
    except OSError:
        return False
    finally:
        os.close(fd)


def _bewegen_geprueft(q: _Quelle, von_dir: int, von: str, nach_dir: int, nach: str) -> str:
    """Eine Bewegung: ein exklusiver Systemaufruf, dann der Beweis am Ziel, sonst exklusiv zurueck.

    Das Ziel wird nie ueberschrieben; kein Inhalt geht verloren. Stimmt die Datei am Ziel nicht mit der geprueften
    ueberein (andere Inode, anderer Inhalt), geht sie an den alten Ort zurueck («sha_anders»); ist der alte Ort
    inzwischen belegt, bleibt sie am neuen («nicht_zurueckfuehrbar»), beide Inhalte sind vorhanden. Antworten:
    ok, belegt, fehlt, anderes_dateisystem, sha_anders, nicht_zurueckfuehrbar. Zusage: bis zur Pruefung. Fremde
    Programme, die danach gleichzeitig weiterschreiben, liegen ausserhalb.
    """
    try:
        _umbenennen_exklusiv(von_dir, von, nach_dir, nach)
    except FileExistsError:
        return "belegt"
    except FileNotFoundError:
        return "fehlt"
    except OSError as exc:
        if exc.errno == errno.EXDEV:
            return "anderes_dateisystem"
        raise
    if _ziel_stimmt(nach_dir, nach, q):
        return "ok"
    try:
        _umbenennen_exklusiv(nach_dir, nach, von_dir, von)
    except (OSError, PlanFehler):
        return "nicht_zurueckfuehrbar"
    return "sha_anders"


# --- Zielwahl ---------------------------------------------------------------------------------------

def _freier_name(dir_fd: int, name: str) -> str:
    """Wie `unique_destination`: `-2`, `-3`, ... samt Laengengrenze, aber am Deskriptor und ohne Symlinks zu folgen."""
    if _lstat(dir_fd, name) is None:
        return name
    stem, suffix = Path(name).stem, Path(name).suffix
    for i in range(2, 10_000):
        marke = f"-{i}"
        kuerzer = MAX_FILENAME_LENGTH - len(suffix) - len(marke)
        kandidat = f"{stem[:kuerzer].rstrip('-') or 'unknown'}{marke}{suffix}"
        if _lstat(dir_fd, kandidat) is None:
            return kandidat
    raise PlanFehler("Kein freier Dateiname gefunden.")


def _waehle_ziel(fd: int, rel: str) -> tuple[str, list[str]]:
    """(freier Zielpfad relativ zu ORDNER, die dabei neu entstehenden Ordner); nichts wird angelegt."""
    teile = _teile(rel)
    name = sanitize_filename(teile[-1])
    angelegt: list[str] = []
    aktuell = os.dup(fd)
    fehlt = False
    try:
        for nr, teil in enumerate(teile[:-1]):
            if not fehlt:
                try:
                    weiter = os.open(teil, VERZEICHNIS, dir_fd=aktuell)
                except FileNotFoundError:
                    fehlt = True
                except OSError as exc:
                    if exc.errno in (errno.ENOTDIR, errno.ELOOP):
                        raise PfadUngueltig("Pfad fuehrt ueber eine Verknuepfung.") from None
                    raise
                else:
                    os.close(aktuell)
                    aktuell = weiter
            if fehlt:
                angelegt.append("/".join(teile[: nr + 1]))
        frei = name if fehlt else _freier_name(aktuell, name)
        return "/".join((*teile[:-1], frei)), angelegt
    finally:
        os.close(aktuell)


# --- Journal --------------------------------------------------------------------------------------

def _journal_anhaengen(fd: int, eintrag: dict[str, Any]) -> None:
    """Haengt eine Zeile an und wartet auf die Platte (F_FULLFSYNC), bevor etwas bewegt wird.

    Endet das Journal nicht mit einem Zeilenende (halbe Zeile nach einem Absturz), kommt zuerst eines davor.
    """
    zeile = (json.dumps(eintrag, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    j = os.open(JOURNAL, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=fd)
    try:
        groesse = os.fstat(j).st_size
        if groesse and os.pread(j, 1, groesse - 1) != b"\n":
            zeile = b"\n" + zeile
        rest = memoryview(zeile)
        while rest:
            rest = rest[os.write(j, rest):]
        _voll_sync(j)
        if groesse == 0:
            _voll_sync(fd)                                   # der neue Eintrag im Ordner
    finally:
        os.close(j)


def _zeile_gueltig(z: Any) -> bool:
    if not isinstance(z, dict) or not isinstance(z.get("id"), str):
        return False
    if z.get("aktion") == "geplant":
        return (isinstance(z.get("plan"), str) and isinstance(z.get("nr"), int)
                and all(isinstance(z.get(k), str) for k in ("alt", "neu", "sha256")))
    return z.get("aktion") in ("erledigt", "uebersprungen", "zurueck")


def _journal_lesen(fd: int) -> tuple[list[dict[str, Any]], int]:
    """(lesbare Zeilen, Zahl der unlesbaren). Jede unlesbare Zeile, am Ende oder mittendrin, wird uebergangen.

    «geplant» steht vor jeder Bewegung auf der Platte; eine halbe Zeile hat also nichts bewegt.
    Ist die Datei selbst nicht lesbar (oder ein Symlink): Halt.
    """
    try:
        j = os.open(JOURNAL, OFFEN | os.O_NONBLOCK, dir_fd=fd)
    except FileNotFoundError:
        return [], 0
    except OSError:
        raise PlanFehler("Das Journal ist nicht lesbar.") from None
    try:
        if not stat.S_ISREG(os.fstat(j).st_mode):
            raise PlanFehler("Das Journal ist nicht lesbar.")
        roh = b"".join(iter(lambda: os.read(j, 1 << 20), b""))
    except OSError:
        raise PlanFehler("Das Journal ist nicht lesbar.") from None
    finally:
        os.close(j)
    zeilen: list[dict[str, Any]] = []
    unlesbar = 0
    for teil in roh.split(b"\n"):
        if not teil.strip():
            continue
        try:
            eintrag = json.loads(teil.decode("utf-8"))
        except ValueError:
            unlesbar += 1
            continue
        if _zeile_gueltig(eintrag):
            zeilen.append(eintrag)
        else:
            unlesbar += 1
    return zeilen, unlesbar


def _letzter_zustand(zeilen: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Je Bewegungskennung die erste Zeile (mit Pfaden) und die letzte Aktion."""
    zustand: dict[str, dict[str, Any]] = {}
    for z in zeilen:
        eintrag = zustand.setdefault(z["id"], {})
        if z["aktion"] == "geplant":
            eintrag.update(z)
        eintrag["letzte"] = z["aktion"]
    return zustand


# status -> (Grund im Journal, Zaehler)
_STATUS = {
    "belegt": ("ziel_belegt", "ziel_belegt"),
    "anderes_dateisystem": ("anderes_dateisystem", "anderes_dateisystem"),
    "fehlt": ("fehlt", "datei_fehlt"),
    "sha_anders": ("sha_anders", "sha_anders"),
    "nicht_zurueckfuehrbar": ("nicht_zurueckfuehrbar", "nicht_zurueckfuehrbar"),
    "pfad_ungueltig": ("pfad_ungueltig", "pfad_ungueltig"),
    "doppelt": ("doppelt", "doppelt"),
}


def _verbuchen(fd: int, bewegung: str, status: str, zaehler: Counter) -> None:
    """Eine begonnene Bewegung ohne Ergebnis beenden: «uebersprungen» mit Grund, gezaehlt."""
    grund, zaehlt = _STATUS[status]
    _journal_anhaengen(fd, {"aktion": "uebersprungen", "id": bewegung, "grund": grund})
    zaehler[zaehlt] += 1


# --- Ausfuehren -----------------------------------------------------------------------------------

def _hat_hash(fd: int, rel: str, sha: str) -> bool:
    try:
        eltern, name = _eltern_wenn_da(fd, rel)
        try:
            q = _oeffne_quelle(eltern, name)
        finally:
            _schliesse(eltern)
    except (PlanFehler, OSError):
        return False
    if q is None:
        return False
    os.close(q.fd)
    return q.sha == sha


def _eine_ausfuehren(fd: int, plan_hash: str, e: dict[str, Any], zaehler: Counter) -> None:
    """Eine Datei: oeffnen, hashen, Journal «geplant», exklusiv bewegen, pruefen, sichern, «erledigt»."""
    eltern, name = _eltern_wenn_da(fd, e["alt"])
    with contextlib.ExitStack() as stack:
        stack.callback(_schliesse, eltern)
        q = _oeffne_quelle(eltern, name)
        if q is None:
            zaehler["datei_fehlt"] += 1
            return
        stack.callback(os.close, q.fd)
        if q.sha != e["sha256"]:
            zaehler["sha_anders"] += 1
            return
        ziel, angelegt = _waehle_ziel(fd, e["neu"])
        zaehler["ziel_umbenannt"] += ziel != e["neu"]
        bewegung = secrets.token_hex(6)
        _journal_anhaengen(fd, {
            "aktion": "geplant", "id": bewegung, "plan": plan_hash, "nr": e["nr"],
            "alt": e["alt"], "neu": ziel, "sha256": e["sha256"], "angelegt": angelegt})
        try:
            ziel_dir, ziel_name = _oeffne_eltern(fd, ziel, anlegen=True)
        except PfadUngueltig:
            _verbuchen(fd, bewegung, "pfad_ungueltig", zaehler)
            return
        stack.callback(os.close, ziel_dir)
        status = _bewegen_geprueft(q, eltern, name, ziel_dir, ziel_name)
        if status != "ok":
            _verbuchen(fd, bewegung, status, zaehler)
            return
        _sichern(ziel_dir, eltern)
        _journal_anhaengen(fd, {"aktion": "erledigt", "id": bewegung})
        zaehler["ausgefuehrt"] += 1


def _fortsetzen(fd: int, eintrag: dict[str, Any], zaehler: Counter) -> None:
    """Eine nach dem Journal begonnene Bewegung zu Ende fuehren (Absturz nach «geplant»), nach dem Zustand am Ort."""
    bewegung, sha = eintrag["id"], eintrag["sha256"]
    try:
        alt_dir, alt_name = _eltern_wenn_da(fd, eintrag["alt"])
        neu_dir, neu_name = _eltern_wenn_da(fd, eintrag["neu"])
    except PfadUngueltig:
        _verbuchen(fd, bewegung, "pfad_ungueltig", zaehler)
        return
    with contextlib.ExitStack() as stack:
        stack.callback(_schliesse, alt_dir)
        stack.callback(_schliesse, neu_dir)
        alt, neu = _lstat(alt_dir, alt_name), _lstat(neu_dir, neu_name)
        try:
            if alt and neu:                                      # beide Namen: nichts bewegen, nichts loeschen
                gleich = (alt.st_dev, alt.st_ino) == (neu.st_dev, neu.st_ino)
                _verbuchen(fd, bewegung, "doppelt" if gleich else "belegt", zaehler)
                return
            if neu:                                              # Absturz nach der Bewegung
                q = _oeffne_quelle(neu_dir, neu_name)
                if q is None:
                    _verbuchen(fd, bewegung, "fehlt", zaehler)
                    return
                os.close(q.fd)
                if q.sha != sha:
                    _verbuchen(fd, bewegung, "sha_anders", zaehler)
                    return
                _sichern(neu_dir, alt_dir)
            elif alt:                                            # Absturz vor der Bewegung
                q = _oeffne_quelle(alt_dir, alt_name)
                if q is None:
                    _verbuchen(fd, bewegung, "fehlt", zaehler)
                    return
                stack.callback(os.close, q.fd)
                if q.sha != sha:
                    _verbuchen(fd, bewegung, "sha_anders", zaehler)
                    return
                ziel_dir, ziel_name = _oeffne_eltern(fd, eintrag["neu"], anlegen=True)
                stack.callback(os.close, ziel_dir)
                status = _bewegen_geprueft(q, alt_dir, alt_name, ziel_dir, ziel_name)
                if status != "ok":
                    _verbuchen(fd, bewegung, status, zaehler)
                    return
                _sichern(ziel_dir, alt_dir)
            else:
                _verbuchen(fd, bewegung, "fehlt", zaehler)
                return
        except PfadUngueltig:
            _verbuchen(fd, bewegung, "pfad_ungueltig", zaehler)
            return
    _journal_anhaengen(fd, {"aktion": "erledigt", "id": bewegung})
    zaehler["fortgesetzt"] += 1


def _ausfuehren_gesperrt(fd: int, echt: Path, plan_datei: Path | None, projekt: Path) -> dict[str, int]:
    _pruefe_begleitdateien(fd)
    plan = lade_plan(plan_datei or (echt / lb.PLAN_DATEI))
    einst = einstellung(projekt)
    if not plan["eingefroren"] or not einst["eingefroren"]:
        raise PlanFehler("Plan nicht eingefroren: --ausfuehren verweigert ihn.")
    if plan["stempel"] != einst["stempel"]:
        raise PlanFehler("Der Code weicht vom Stempel des Plans ab: neue Vorschau noetig.")
    eintraege = [e for e in plan["eintraege"] if e["neu"]]
    for e in eintraege:     # alle Pfade lexikalisch pruefen, bevor irgendetwas bewegt wird
        _teile(e["alt"])
        _teile(e["neu"])
    zeilen, unlesbar = _journal_lesen(fd)
    zustand = _letzter_zustand(zeilen)
    kennung = {(z["plan"], z["nr"]): z["id"] for z in zeilen if z["aktion"] == "geplant"}
    zaehler: Counter = Counter()
    if unlesbar:
        zaehler["journal_unlesbar"] = unlesbar

    def letzte(e: dict[str, Any]) -> tuple[str | None, str | None]:
        k = kennung.get((plan["plan_hash"], e["nr"]))
        return k, (zustand[k]["letzte"] if k else None)

    arbeit = [e for e in eintraege if letzte(e)[1] in (None, "geplant", "zurueck")]
    zaehler["schon_ausgefuehrt"] = sum(1 for e in eintraege if letzte(e)[1] == "erledigt")
    uebersprungen = sum(1 for e in eintraege if letzte(e)[1] == "uebersprungen")
    if uebersprungen:
        zaehler["uebersprungen"] = uebersprungen
    if arbeit and not any(letzte(e)[1] == "geplant" or _hat_hash(fd, e["alt"], e["sha256"]) for e in arbeit):
        raise PlanFehler("Keine Datei des Plans liegt im Ordner: nichts bewegt.")
    if arbeit:
        _vorprobe(fd)
    zaehler["bleibt_am_ort"] = sum(1 for e in plan["eintraege"] if not e["neu"])
    for e in arbeit:
        k, zuletzt = letzte(e)
        try:
            if zuletzt == "geplant":
                _fortsetzen(fd, zustand[k], zaehler)
            else:
                _eine_ausfuehren(fd, plan["plan_hash"], e, zaehler)
        except PfadUngueltig:
            zaehler["pfad_ungueltig"] += 1
    return dict(zaehler)


@_geschuetzt
def ausfuehren(ordner: Path, plan_datei: Path | None = None, *, projekt: Path = PROJEKT) -> dict[str, int]:
    """Fuehrt genau den geschriebenen Plan aus, ohne neu zu rechnen. Gibt die Zaehlung je Grund zurueck.

    Je Datei ein exklusiver Systemaufruf und der Beweis am Ziel (siehe `_bewegen_geprueft`); der Ordner ist gesperrt.
    """
    with _sperre(Path(ordner)) as (fd, echt):
        return _ausfuehren_gesperrt(fd, echt, plan_datei, projekt)


# --- Rueckweg -------------------------------------------------------------------------------------

def _angelegte_entfernen(fd: int, eintrag: dict[str, Any], zaehler: Counter) -> None:
    """Die beim Ausfuehren neu entstandenen Ordner entfernen, wenn sie leer sind (nur ueber Deskriptoren)."""
    angelegt = eintrag.get("angelegt", [])
    for rel in sorted(angelegt if isinstance(angelegt, list) else [], key=lambda r: len(str(r)), reverse=True):
        try:
            eltern, name = _eltern_wenn_da(fd, rel)
        except PfadUngueltig:
            zaehler["pfad_ungueltig"] += 1
            continue
        try:
            st = _lstat(eltern, name)
            if st is None:
                continue
            if stat.S_ISLNK(st.st_mode):
                zaehler["pfad_ungueltig"] += 1
                continue
            with contextlib.suppress(OSError):
                os.rmdir(name, dir_fd=eltern)
        finally:
            _schliesse(eltern)


def _zurueck_eine(fd: int, kennung: str, eintrag: dict[str, Any], zaehler: Counter) -> None:
    alt_dir = neu_dir = None
    try:
        alt_dir, alt_name = _eltern_wenn_da(fd, eintrag["alt"])
        neu_dir, neu_name = _eltern_wenn_da(fd, eintrag["neu"])
        alt, neu = _lstat(alt_dir, alt_name), _lstat(neu_dir, neu_name)
        if neu:
            if alt:
                gleich = (alt.st_dev, alt.st_ino) == (neu.st_dev, neu.st_ino)
                zaehler["doppelt" if gleich else "alt_belegt"] += 1      # stehen lassen
                return
            q = _oeffne_quelle(neu_dir, neu_name)
            if q is None:
                zaehler["beide_fehlen"] += 1
                return
            try:
                if q.sha != eintrag["sha256"]:
                    zaehler["neu_geaendert"] += 1
                    return
                ziel_dir, ziel_name = _oeffne_eltern(fd, eintrag["alt"], anlegen=True)
                try:
                    status = _bewegen_geprueft(q, neu_dir, neu_name, ziel_dir, ziel_name)
                    if status == "ok":
                        _sichern(ziel_dir, neu_dir)
                finally:
                    os.close(ziel_dir)
            finally:
                os.close(q.fd)
            if status != "ok":
                zaehler[{"belegt": "alt_belegt", "fehlt": "datei_fehlt"}.get(status, status)] += 1
                return
            zaehler["zurueckgefuehrt"] += 1
        elif alt:
            zaehler["nichts_zu_tun"] += 1                       # Absturz vor der Bewegung
        else:
            zaehler["beide_fehlen"] += 1
            return
    finally:
        _schliesse(alt_dir, neu_dir)
    _angelegte_entfernen(fd, eintrag, zaehler)
    _journal_anhaengen(fd, {"aktion": "zurueck", "id": kennung})


@_geschuetzt
def zurueck(ordner: Path) -> dict[str, int]:
    """Fuehrt das Journal rueckwaerts: vom exakten neuen zum exakten alten Pfad, nie ein Ueberschreiben."""
    with _sperre(Path(ordner)) as (fd, _echt):
        _pruefe_begleitdateien(fd)
        zeilen, unlesbar = _journal_lesen(fd)
        zustand = _letzter_zustand(zeilen)
        reihenfolge: list[str] = []
        for z in zeilen:
            if z["id"] not in reihenfolge:
                reihenfolge.append(z["id"])
        zaehler: Counter = Counter()
        if unlesbar:
            zaehler["journal_unlesbar"] = unlesbar
        for kennung in reversed(reihenfolge):
            eintrag = zustand[kennung]
            if eintrag["letzte"] not in ("geplant", "erledigt") or "alt" not in eintrag:
                continue
            try:
                _zurueck_eine(fd, kennung, eintrag, zaehler)
            except PfadUngueltig:
                zaehler["pfad_ungueltig"] += 1
        return dict(zaehler)
