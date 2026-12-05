r"""Testset aus des Nutzers echten Dokumenten (Plan 03-05u): Leser, Modelle und Regeln an echten Briefen messen.

Befehle (im eigenen Terminal, nie in einer Claude-Sitzung auf echten Daten):

    python ablage_benennen.py testset auswahl "$ABLAGE"          # einmalig 30–40 Zusatzdokumente vorschlagen
    python ablage_benennen.py pruefen-ui "$ABLAGE" --testset     # sie pruefen (ohne durchlauf)
    python ablage_benennen.py testset einfrieren "$ABLAGE"       # Fassung testset-v<N> (nur bei Aenderung)
    python ablage_benennen.py testset messen "$ABLAGE" [--tessdata ORDNER] [--version N] [--modell] [--gegen N]

Nur Messwerkzeug: keine Regel, kein Datenweg, kein Cloud-Aufruf. Darum nicht in `ae.CODESTAND_DATEIEN` (wie
`werkzeuge/verschlechtern.py`): eine Aenderung hier aendert keine Entscheidung und darf keine Revision ungueltig machen.
Die Liste (Namen, Ordner, Wahrheit) liegt nur in `<bereich>/testset/` (Fassungen 0400, nie im Repo, nie in tmp).
Am Bildschirm, im Ereignis `testset` und in `messung-*.json` stehen nur Zahlen und feste Woerter.

Entscheide (U-1 bis U-7, W-1r; Wortlaut im Plan):

- U-1 Wahrheit: gueltige Bestaetigung durch den Nutzer (`wie` etikett, finder oder nutzer, nie `regel`), gelesen wie der
  Korpus (`ablage_referenz.gueltige_bestaetigungen`). Weil der spaetere Rueckbau der Jahresordner die Orte
  verschiebt, gilt eine `ort`-Bestaetigung auch, wenn sich nur der Jahresordner geaendert hat. Felder aus Name und
  Ort beim Einfrieren; ein Jahresordner ist kein Feld. Nacharbeit, Archiv, Duplikat, Ausnahme: keine Wahrheit.
- U-1b Status je Feld: `geaendert` (vorhandenen Wert aktiv geaendert), `bestaetigt` (vorhanden, geblieben und
  ausdruecklich bestaetigt: `etikett` oder `nutzer`; oder ein ergaenzter Ordner nach einer Nachfrage-Karte),
  `ergaenzt` (nur gefuellt, weil leer: kein Entscheid), `offen` (zaehlt nicht).
- U-2 Steuer ganz aus: jeder jetzige, fruehere oder bestaetigte Ort unter dem Steuerordner oder die Markierung
  `steuerrelevant`.

Diagnose (03-05x Teil A, nur Zaehler, keine Regel): `diagnose_zeilen` kommt nach den Zeilen aus `zeilen` (Zeitraum
Stufe und Form, Datum Klassen, Widerspruch mit den Varianten), `wechsel_zeilen` vergleicht je Dokument mit der
juengsten frueheren Messung (`--gegen N`: der Fassung N). Die Werte je Dokument (nur ID und Wahrheitswerte) liegen
nur in `messung-*.json` im gesperrten Arbeitsbereich.
"""

from __future__ import annotations

import base64
import contextlib
import dataclasses
import datetime
import difflib
import functools
import hashlib
import json
import os
import posixpath
import re
import secrets
import shutil
import stat
import tempfile
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any, NamedTuple

from PIL import Image

import ablage_benennen as ab
import ablage_durchlauf as adl
import ablage_entscheidung as en
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_korrekturen as ak
import ablage_lernen as al
import ablage_referenz as are
import ablage_umwandeln as au
import ablage_umzug as um
import ablage_verbessern as av
import lokal_aufbereiten as auf
import lokal_benennen_kopien as lbk
import lokal_datum as ld
import lokal_leser as ll
import lokal_probe as lp
from dok_namer import _fold, sender_key

Abbruch = af.Abbruch

ORDNER = "testset"
SCHEMA = "testset-v1"
FELDER = ak.PROBE_FELDER                       # absender, art, datum, themenordner, absenderordner (nie `jahr`)
ORDNERFELDER = ("themenordner", "absenderordner")
# Welche Bestaetigung ein Feld traegt
BESTAETIGUNG = {"absender": "name", "art": "name", "datum": "name", "themenordner": "themenordner",
                "absenderordner": "ort"}
NUTZER_WIE = ("etikett", "finder", "nutzer")
AUSDRUECKLICH = ("etikett", "nutzer")            # «✓ stimmt», gruenes Etikett, «uebernehmen»
STATUS = ("geaendert", "bestaetigt", "ergaenzt", "offen")
ENTSCHIEDEN = ("geaendert", "bestaetigt")      # nur diese Felder sind ein Entscheid
MERKMALE = ("erfassung", "sprache", "seiten", "textschicht", "themenordner", "absender", "datumsart")
UNKLAR = "unklar"
TEILE = ("lern", "zurueck")
ZURUECK_RAENGE = (2, 5, 8)                     # Rang r in der Schicht mit r % 10 hierin: zurueckgehalten (≈ 30 %)


def _nfc(text: str) -> str:
    return um.nfc(str(text or ""))


# --- Steuer aus (U-2) --------------------------------------------------------------------------------------------

def _unter(pfad: Any, oberordner: str) -> bool:
    return bool(pfad) and _nfc(str(pfad)).split("/", 1)[0] == _nfc(oberordner)


def steuer_dokumente(liste: list[dict[str, Any]], steuer: str, sicht: ae.Sicht | None = None) -> set[str]:
    """Dokumente, die je unter dem Steuerordner lagen oder dort bestaetigt wurden. Die Markierung `steuerrelevant`
    nimmt seit 03-05g nichts aus dem Testset (N-2: Nutzer-Entscheid betrifft den Ordner `01_Steuern`)."""
    sicht = sicht or ae.Sicht(liste)
    aus: set[str] = set()
    for e in liste:
        d, art = e["daten"], e["art"]
        if art in ("exemplar_neu", "exemplar_ort", "ausgelagert", "exemplar_inhalt", "zurueckgeholt"):
            pfade = [d.get(k) for k in ("pfad", "alt", "neu")]
        elif art == "bestaetigung" and d.get("feld") in ("themenordner", "ort"):
            pfade = [d.get("wert")]
        else:
            continue
        if d.get("exemplar") and any(_unter(p, steuer) for p in pfade):
            aus.add(sicht.dokument(d["exemplar"]))
    return aus


# --- Wahrheit (U-1, U-1b) ----------------------------------------------------------------------------------------

def gueltig(dokument: str, sicht: ae.Sicht, steuer: str) -> dict[str, dict[str, Any]]:
    """Bestaetigungsfeld -> des Nutzers gueltige Bestaetigung (U-1): wie der Korpus, dazu `ort` ohne Jahresordner."""
    gilt = dict(are.gueltige_bestaetigungen(dokument, sicht))
    x = are.aktuell(sicht, dokument)
    b = sicht.bestaetigungen(dokument).get("ort")
    if x is not None and "ort" not in gilt and b is not None:
        jetzt = posixpath.dirname(_nfc(x["pfad"]))
        if en.ohne_jahresordner(str(b.get("wert") or ""), steuer) == en.ohne_jahresordner(jetzt, steuer):
            gilt["ort"] = b
    return {f: b for f, b in gilt.items() if b.get("wie") in NUTZER_WIE}


def _nutzer_bewegungen(liste: list[dict[str, Any]], sicht: ae.Sicht) -> dict[str, list[tuple[str, str]]]:
    """Dokument -> (alt, neu) jeder Bewegung durch den Nutzer: `pruefen-ui` oder eindeutig im Finder."""
    aus: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for e in liste:
        d = e["daten"]
        if e["art"] != "exemplar_ort" or not d.get("exemplar"):
            continue
        if d.get("quelle") == ae.PRUEF_UI or (d.get("wie") == "extern" and d.get("eindeutig")):
            aus[sicht.dokument(d["exemplar"])].append((str(d.get("alt") or ""), str(d.get("neu") or "")))
    return aus


def _werte(pfade: list[str], felder: dict[str, Any], orte: tuple[str, str, str]) -> list[dict[str, str]]:
    """Je Pfad die Felder aus Name und Ort, alle mit denselben Hinweisen zerlegt (wie `ak.faelle`)."""
    archiv, steuer, unklar = orte
    aus_feldern = en.absenderordner(str(felder.get("absender") or "")) if felder.get("absender") else ""
    hinweise = [ak.ort_teile(p, unklar, archiv, steuer)["absenderordner"] for p in reversed(pfade)] + [aus_feldern]
    aus = [{k: v for k, v in ak._felder_aus(p, hinweise, unklar, archiv, steuer)[0].items() if k in FELDER}
           for p in pfade]
    for werte in aus:                        # ein Jahresordner direkt im Themenordner ist kein Absenderordner
        if ak.JAHR.fullmatch(werte["absenderordner"]):
            werte["absenderordner"] = ""
    return aus


def _status(feld: str, erst: str, jetzt: str, schritte: list[tuple[str, str]], gilt: dict[str, dict[str, Any]],
            ausdruecklich: bool, nachgefragt: bool) -> str:
    if BESTAETIGUNG[feld] not in gilt:
        return "offen"
    art = ak.aenderung(feld, erst, jetzt)
    aktiv = any(a and ak.aenderung(feld, a, n) != "gleich" for a, n in schritte)
    if art == "war_leer":
        return "geaendert" if aktiv else "bestaetigt" if nachgefragt else "ergaenzt"
    if art != "gleich":
        return "geaendert"
    return "bestaetigt" if jetzt and ausdruecklich else "offen"


def _bewertet(liste: list[dict[str, Any]], orte: tuple[str, str, str],
              heute: Any = None) -> tuple[list[dict[str, Any]], set[str]]:
    """Je Dokument mit einer gueltigen Bestaetigung vom Nutzer eine Zeile (auch ohne entschiedenes Feld), dazu die
    ausgeschlossenen Steuerdokumente. Steuer, Nacharbeit, Archiv, Duplikat, Ausnahme und Konflikt fehlen."""
    archiv, steuer, unklar = orte
    sicht = ae.Sicht(liste)
    tax = steuer_dokumente(liste, steuer, sicht)
    bewegungen = _nutzer_bewegungen(liste, sicht)
    zeilen = []
    for dokument in sicht.dokumente():
        if dokument in tax:
            continue
        x = are.aktuell(sicht, dokument)
        if x is None or x["konflikt"] or sicht.status(dokument)[0] in ("duplikat", "ausgenommen"):
            continue
        pfad = _nfc(x["pfad"])
        if pfad.split("/", 1)[0] in (unklar, archiv):
            continue
        gilt = gueltig(dokument, sicht, steuer)
        if not gilt:
            continue
        schritte = bewegungen.get(dokument, [])
        folge = [schritte[0][0], *(n for _a, n in schritte)] if schritte else []
        werte = _werte([*folge, pfad], sicht.felder(dokument) or {}, orte)
        erst, jetzt = werte[0], werte[-1]
        je_schritt = _werte([p for s in schritte for p in s], sicht.felder(dokument) or {}, orte) if schritte else []
        ausdruecklich = any(b.get("wie") in AUSDRUECKLICH for b in gilt.values())
        alle = sicht.bestaetigungen(dokument, alle=True)
        status = {}
        for feld in FELDER:
            konf = BESTAETIGUNG[feld]
            stand = en.ohne_jahresordner(str((gilt.get(konf) or {}).get("wert") or ""), steuer)
            nachgefragt = konf in gilt and any(
                b.get("nachfrage") and b.get("feld") == konf
                and en.ohne_jahresordner(str(b.get("wert") or ""), steuer) == stand for b in alle)
            paare = [(je_schritt[i][feld], je_schritt[i + 1][feld]) for i in range(0, len(je_schritt), 2)]
            status[feld] = _status(feld, erst[feld], jetzt[feld], paare, gilt, ausdruecklich, nachgefragt)
        korrigiert = "geaendert" in status.values() or any(b.get("korrektur") for b in gilt.values())
        zeilen.append({"dokument": dokument, "version_sha256": x["sha256"], "wahrheit": jetzt, "status": status,
                       "quelle": "korrigiert" if korrigiert else "bestaetigt"})
    return zeilen, tax


def wahrheit_aus(liste: list[dict[str, Any]], orte: tuple[str, str, str],
                 heute: Any = None) -> tuple[list[dict[str, Any]], Counter]:
    """Die Wahrheit nach U-1: Zeilen mit mindestens einem `geaendert` oder `bestaetigt` Feld. `orte` = (Archiv,
    Steuer, Unklar)."""
    zeilen, tax = _bewertet(liste, orte, heute)
    wahr = [z for z in zeilen if set(z["status"].values()) & set(ENTSCHIEDEN)]
    return wahr, Counter({"ausgeschlossen_steuer": len(tax)})


def ergaenzte_ordner(liste: list[dict[str, Any]], orte: tuple[str, str, str], heute: Any = None) -> list[str]:
    """Vom Nutzer bestaetigte Dokumente mit ergaenztem Themen- oder Absenderordner (Nachfrage-Karten, U-4)."""
    zeilen, _tax = _bewertet(liste, orte, heute)
    return [z["dokument"] for z in zeilen if "ergaenzt" in (z["status"][f] for f in ORDNERFELDER)]


# --- Merkmale (U-3) ----------------------------------------------------------------------------------------------

def _woerterliste(text: str) -> frozenset[str]:
    return frozenset(text.split())


_FUNKTIONSWOERTER = {
    "de": _woerterliste("und der das den dem ein eine einen mit fuer für von wir ihre ihnen ist sind nicht auf auch "
                        "zur zum bei die oder werden wird sich"),
    "fr": _woerterliste("les des une et pour avec nous vous votre notre est sont dans sur pas aux ces ou cette que "
                        "qui"),
    "it": _woerterliste("gli della delle degli che per con vi nostra nostro nella nel una di non sono alla dei "
                        "vostra"),
    "en": _woerterliste("the and for with we you your is are our of to this that be please"),
}
SPRACHE_MIN = 5


def sprache(text: str) -> str:
    """de, fr, it, en nach Haeufigkeit fester Funktionswoerter: mindestens `SPRACHE_MIN` Treffer und doppelt so viele
    wie die zweite Sprache, sonst `unklar`."""
    woerter = Counter(re.findall(r"[a-zäöüàâéèêîôûùçìòóú]+", str(text or "").lower()))
    treffer = sorted(((sum(woerter[w] for w in liste), name) for name, liste in _FUNKTIONSWOERTER.items()),
                     reverse=True)
    (beste, name), (zweite, _n) = treffer[0], treffer[1]
    return name if beste >= SPRACHE_MIN and beste >= 2 * zweite else UNKLAR


def datumsart(kandidaten: list[dict[str, Any]] | None, gewaehlt: str) -> str:
    """`rang_1` … `rang_5` (Rang des gewaehlten Kandidaten), `frei`, `nur_ausgeschlossen`, `ohne`, sonst `unklar`."""
    if kandidaten is None:
        return UNKLAR
    if not kandidaten:
        return "ohne"
    if all(k.get("ausgeschlossen") for k in kandidaten):
        return "nur_ausgeschlossen"
    raenge = [k["rang"] for k in kandidaten if k.get("gewaehlt") and isinstance(k.get("rang"), int)]
    if not raenge and gewaehlt:
        raenge = [k["rang"] for k in kandidaten if k.get("wert") == gewaehlt and isinstance(k.get("rang"), int)]
    if raenge:
        return f"rang_{min(raenge)}"
    frei = [k for k in kandidaten if k.get("rang") == "frei"]
    if frei and (any(k.get("wert") == gewaehlt for k in frei)
                 or all(k.get("rang") == "frei" or k.get("ausgeschlossen") for k in kandidaten)):
        return "frei"
    return UNKLAR


def _seitenklasse(n: int) -> str:
    return UNKLAR if n < 1 else "1" if n == 1 else "2-3" if n <= 3 else "4+"


def _erfassung(pfad: str, analyse: dict[str, Any] | None) -> str:
    if au.ist_bild(Path(pfad)):
        return "foto"
    klasse = av.klasse(analyse) if analyse else UNKLAR
    if klasse in ("scan", "schon_ocr"):
        return "foto" if av.ist_foto(analyse) else "scan"
    return klasse if klasse in ("digital", "gemischt") else UNKLAR


def _urteile(liste: list[dict[str, Any]]) -> dict[str, list[tuple[int, str]]]:
    je: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for nr, e in enumerate(liste):
        if e["art"] == "messung" and e["daten"].get("urteil"):
            je[str(e["daten"].get("sha256"))].append((nr, str(e["daten"]["urteil"])))
    return je


Analyse = Callable[[str], "dict[str, Any] | None"]


def merkmale_je_dokument(liste: list[dict[str, Any]], orte: tuple[str, str, str], dokumente: Iterable[str],
                         texte: ak.Texte, analyse: Analyse) -> dict[str, dict[str, str]]:
    """Je Dokument die Merkmale nach U-3, nur aus Vorhandenem (ohne OCR und Modell); was fehlt, heisst `unklar`.
    `texte(sha, dokument)` wie `ak.texte_aus`, `analyse(dokument)` wie `av.analysiere` (None: nicht lesbar)."""
    sicht = ae.Sicht(liste)
    urteile = _urteile(liste)
    aus: dict[str, dict[str, str]] = {}
    for dokument in dokumente:
        x = are.aktuell(sicht, dokument) or {}
        pfad, sha = _nfc(str(x.get("pfad") or "")), str(x.get("sha256") or "")
        felder = sicht.felder(dokument) or {}
        paare = texte(sha, dokument) or []
        a = analyse(dokument)
        shas = {(sicht.x.get(v) or {}).get("sha256") for v in sicht.versionen(dokument)}
        messungen = sorted(t for s in shas if s for t in urteile.get(s, []))
        seiten = len(a["seiten"]) if a and isinstance(a.get("seiten"), list) else len(paare)
        text = "\n".join(t for paar in paare[:ld.DATUM_SEITEN] for t in (paar[0] or paar[1],))
        absender = str(felder.get("absender") or "")
        if absender:
            gespeichert = sicht.absender(sender_key(absender))
            absender = gespeichert[0] if gespeichert else en.absenderordner(absender)
        ereignisse = sicht.datumskandidaten(dokument)
        ereignis = ereignisse.get(sha) or (list(ereignisse.values())[-1] if ereignisse else None)
        if felder and ab.dokumentart(felder) == "abrechnung":
            datum = "abrechnung"
        elif ereignis is not None:
            datum = datumsart(list(ereignis.get("kandidaten") or []), str(ereignis.get("gewaehlt") or ""))
        elif paare:
            roh = [k.als_daten() for k in ld.datum_kandidaten(paare)]
            datum = datumsart(roh, next((str(k["wert"]) for k in roh if k["gewaehlt"]), ""))
        else:
            datum = UNKLAR
        aus[dokument] = {
            "erfassung": _erfassung(pfad, a), "sprache": sprache(text), "seiten": _seitenklasse(seiten),
            "textschicht": ak.TEXTSCHICHT.get(messungen[-1][1], "schlecht") if messungen else "ohne",
            "themenordner": pfad.split("/", 1)[0] if "/" in pfad else UNKLAR,
            "absender": absender or UNKLAR, "datumsart": datum}
    return aus


# --- Einfrieren (U-6) --------------------------------------------------------------------------------------------

def _rang(salz: str, dokument: str) -> str:
    return hashlib.sha256(f"{salz}:{dokument}".encode()).hexdigest()


def teile_zuordnen(salz: str, schichten: dict[str, str], bekannt: dict[str, str]) -> dict[str, str]:
    """Dokument -> `lern` | `zurueck`. Bekannte behalten ihren Teil; neue bekommen ihn nach ihrem Rang in der
    Schicht (nach sha256 aus Salz und Dokument-ID, unabhaengig von der Reihenfolge des Eingangs). Hat eine Schicht
    ab 3 Dokumenten keines zurueckgehalten, geht das erste neue zurueck."""
    je: dict[str, list[str]] = defaultdict(list)
    for dokument, schicht in schichten.items():
        je[schicht].append(dokument)
    teile: dict[str, str] = {}
    for mitglieder in je.values():
        mitglieder.sort(key=lambda d: _rang(salz, d))
        neue = []
        for r, dokument in enumerate(mitglieder):
            if dokument in bekannt:
                teile[dokument] = bekannt[dokument]
            else:
                neue.append(dokument)
                teile[dokument] = "zurueck" if r % 10 in ZURUECK_RAENGE else "lern"
        if len(mitglieder) >= 3 and neue and "zurueck" not in (teile[d] for d in mitglieder):
            teile[neue[0]] = "zurueck"
    return teile


class Fassung(NamedTuple):
    version: int               # 0: noch keine Fassung (keine Wahrheit)
    neu: bool
    zahlen: Counter


EREIGNIS_ZAHLEN = ("anzahl", "lern", "zurueck", "neu", "wahrheit_geaendert", "entfallen", "ausgeschlossen_steuer")


def _fassungen(liste: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    return {int(e["daten"]["version"]): e["daten"] for e in liste if e["art"] == "testset"}


def lade_fassung(bereich: Path, liste: list[dict[str, Any]],
                 version: int | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """(Kopf, Zeilen) der Fassung `version` (Vorgabe: die neueste), gegen die sha256 des Ereignisses geprueft."""
    fassungen = _fassungen(liste)
    if not fassungen:
        raise Abbruch("noch keine Testset-Fassung; zuerst «testset einfrieren».")
    version = max(fassungen) if version is None else version
    if version not in fassungen:
        raise Abbruch("diese Testset-Fassung gibt es nicht.")
    e = fassungen[version]
    try:
        roh = (Path(bereich) / ORDNER / posixpath.basename(str(e["datei"]))).read_bytes()
        if hashlib.sha256(roh).hexdigest() != e["sha256"]:
            raise ValueError
        zeilen = [json.loads(z) for z in roh.decode("ascii").splitlines()]
        kopf = zeilen[0]
        if kopf.get("schema") != SCHEMA:
            raise ValueError
    except (OSError, ValueError, IndexError, KeyError, UnicodeError):
        raise Abbruch("die Testset-Fassung ist veraendert oder fehlt.") from None
    return kopf, zeilen[1:]


def _ordner(bereich: Path) -> Path:
    ordner = Path(bereich) / ORDNER
    if not ordner.is_dir():
        af.lege_arbeitsordner_an(ordner)
    return ordner


def _schreibe_fest(datei: Path, roh: bytes) -> None:
    """Unveraenderlich wie `are.korpus_schreiben`: O_EXCL, fsync, 0400, Ordner-fsync."""
    fd = os.open(datei, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        rest = roh
        while rest:
            rest = rest[os.write(fd, rest):]
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(datei, 0o400)
    are._fsync_ordner(datei.parent)


def einfrieren(bereich: Path, liste: list[dict[str, Any]], orte: tuple[str, str, str],
               merkmale: Callable[[list[str]], dict[str, dict[str, str]]], heute: Any = None) -> Fassung:
    """Die Wahrheit als neue Fassung (U-6), nur wenn sich die Menge, ein Wahrheitswert oder ein Status geaendert hat.
    `merkmale(dokumente)` liefert die Merkmale je Dokument."""
    zeilen, zahlen = wahrheit_aus(liste, orte, heute)
    fassungen = _fassungen(liste)
    vorige_kopf, vorige = lade_fassung(bereich, liste) if fassungen else ({}, [])
    alt = {z["dokument"]: z for z in vorige}
    jetzt = {z["dokument"]: z for z in zeilen}
    if all(d in alt and (alt[d]["wahrheit"], alt[d]["status"]) == (z["wahrheit"], z["status"])
           for d, z in jetzt.items()) and set(alt) == set(jetzt):
        if not fassungen:
            return Fassung(0, False, Counter({**dict.fromkeys(EREIGNIS_ZAHLEN, 0), **zahlen}))
        letzte = fassungen[max(fassungen)]
        stand = Counter({k: int(letzte.get(k) or 0) for k in ("anzahl", "lern", "zurueck")})
        stand.update(zahlen)
        return Fassung(max(fassungen), False, stand)
    salz = vorige_kopf.get("salz") or secrets.token_hex(16)
    bekannt: dict[str, str] = {}
    for version in sorted(fassungen):
        bekannt.update({z["dokument"]: z["teil"] for z in lade_fassung(bereich, liste, version)[1]})
    je = merkmale(list(jetzt)) if jetzt else {}
    for dokument, z in jetzt.items():
        z["merkmale"] = je[dokument]
        z["schicht"] = f"{je[dokument]['themenordner']} x {je[dokument]['erfassung']}"
    teile = teile_zuordnen(salz, {d: z["schicht"] for d, z in jetzt.items()}, bekannt)
    for dokument, z in jetzt.items():
        z["teil"] = teile[dokument]
    ordner = _ordner(bereich)
    version = max(fassungen, default=0) + 1
    while (ordner / f"testset-v{version}.jsonl").exists():          # nie ueberschreiben (Rest eines Abbruchs)
        version += 1
    kopf = {"schema": SCHEMA, "version": version, "salz": salz}
    roh = "".join(json.dumps(z, ensure_ascii=True, sort_keys=True) + "\n"
                  for z in [kopf, *(jetzt[d] for d in sorted(jetzt))]).encode("ascii")
    datei = ordner / f"testset-v{version}.jsonl"
    _schreibe_fest(datei, roh)
    zahlen.update({
        "anzahl": len(jetzt), **{t: sum(v == t for v in teile.values()) for t in TEILE},
        "neu": sum(d not in bekannt for d in jetzt),
        "wahrheit_geaendert": sum(d in alt and alt[d]["wahrheit"] != z["wahrheit"] for d, z in jetzt.items()),
        "entfallen": sum(d not in jetzt for d in alt)})
    with ae.Schreiber(bereich, Path(bereich).name, ORDNER) as s:
        s.schreibe("testset", {"version": version, "datei": datei.name, "sha256": hashlib.sha256(roh).hexdigest(),
                               **{k: zahlen[k] for k in EREIGNIS_ZAHLEN}})
    return Fassung(version, True, zahlen)


def einfrier_zeilen(f: Fassung) -> list[str]:
    return [f"Testset einfrieren: version={f.version} neue_fassung={int(f.neu)} "
            + " ".join(f"{k}={f.zahlen[k]}" for k in
                       (EREIGNIS_ZAHLEN if f.neu else ("anzahl", "lern", "zurueck", "ausgeschlossen_steuer")))]



# --- Auswahl (U-4) -----------------------------------------------------------------------------------------------

TESTSET_AUSWAHL = "testset-auswahl"            # Name der `referenzmenge`; auch der Name des Korpus bei --testset
SCHEMA_AUSWAHL = "testset-auswahl-v1"
MIN_JE_AUSPRAEGUNG = 2
AUSWAHL_MIN, AUSWAHL_MAX = 30, 40
AUSWAHL_JE_ABSENDER = 3
OHNE_NAMEN = ("themenordner", "absender")      # Auspraegungen sind Namen: am Bildschirm nur ihre Zahl


class Auswahl(NamedTuple):
    vorschlag: list[str]
    zahlen: Counter
    je_merkmal: dict[str, Counter]             # nur unter den Vorgeschlagenen


def auswahl(kandidaten: dict[str, dict[str, str]], wahrheit: list[dict[str, str]], salz: str) -> Auswahl:
    """Gierig die Luecken schliessen (Auspraegungen mit weniger als `MIN_JE_AUSPRAEGUNG` unter Wahrheit und
    Vorschlag), seltene staerker gewichtet; hoechstens `AUSWAHL_JE_ABSENDER` je bekanntem Absender; unter
    `AUSWAHL_MIN` auffuellen. Gleiche Eingaben und gleiches Salz geben dieselbe Auswahl."""
    def paare(m: dict[str, str]) -> list[tuple[str, str]]:
        return [(k, m[k]) for k in MERKMALE]

    bestand = Counter(p for m in [*kandidaten.values(), *wahrheit] for p in paare(m))
    gedeckt = Counter(p for m in wahrheit for p in paare(m))
    moeglich = {p for m in kandidaten.values() for p in paare(m)}
    offen = lambda: {p for p in moeglich if gedeckt[p] < MIN_JE_AUSPRAEGUNG}       # noqa: E731
    vorher = len(offen())
    gewaehlt: list[str] = []
    absender: Counter = Counter()

    def frei() -> list[str]:
        return [d for d in kandidaten if d not in gewaehlt
                and (kandidaten[d]["absender"] == UNKLAR or absender[kandidaten[d]["absender"]] < AUSWAHL_JE_ABSENDER)]

    def punkte(d: str, nur: set | None) -> float:
        return round(sum(bestand[p] ** -0.5 for p in paare(kandidaten[d]) if nur is None or p in nur), 9)

    def nimm(d: str) -> None:
        gewaehlt.append(d)
        absender[kandidaten[d]["absender"]] += 1
        gedeckt.update(paare(kandidaten[d]))

    while len(gewaehlt) < AUSWAHL_MAX and (luecken := offen()):
        beste = min(((-punkte(d, luecken), _rang(salz, d), d) for d in frei()), default=None)
        if beste is None or beste[0] == 0:
            break
        nimm(beste[2])
    while len(gewaehlt) < AUSWAHL_MIN and (rest := frei()):
        nimm(min((-punkte(d, None), _rang(salz, d), d) for d in rest)[2])
    je = {k: Counter(kandidaten[d][k] for d in gewaehlt) for k in MERKMALE}
    zahlen = Counter({"kandidaten": len(kandidaten), "wahrheit": len(wahrheit), "vorgeschlagen": len(gewaehlt),
                      "zu_wenig": int(len(gewaehlt) < AUSWAHL_MIN), "luecken_vorher": vorher,
                      "luecken_nachher": len(offen())})
    return Auswahl(gewaehlt, zahlen, je)


AUSPRAEGUNGEN = {
    "erfassung": ("scan", "foto", "digital", "gemischt", UNKLAR), "sprache": ("de", "fr", "it", "en", UNKLAR),
    "seiten": ("1", "2-3", "4+", UNKLAR), "textschicht": ("sauber", "mittel", "schlecht", "ohne"),
    "datumsart": ("rang_1", "rang_2", "rang_3", "rang_4", "rang_5", "frei", "nur_ausgeschlossen", "ohne",
                  "abrechnung", UNKLAR)}


def auswahl_zeilen(a: Auswahl) -> list[str]:
    """Nur Zahlen je Merkmal; bei Themenordner und Absender die Zahl verschiedener Werte, nie ein Name."""
    z = a.zahlen
    aus = ["Auswahl: " + " ".join(f"{k}={z[k]}" for k in
                                  ("kandidaten", "wahrheit", "vorgeschlagen", "zu_wenig", "nachfrage",
                                   "ausgeschlossen_steuer", "nur_online", "ohne_felder")),
           f"Auswahl Luecken: vorher={z['luecken_vorher']} nachher={z['luecken_nachher']}"]
    for merkmal in MERKMALE:
        werte = a.je_merkmal[merkmal]
        if merkmal in OHNE_NAMEN:
            aus.append(f"Auswahl {merkmal}: werte={len(werte)}")
        else:
            aus.append(f"Auswahl {merkmal}: " + " ".join(f"{w}={werte[w]}" for w in AUSPRAEGUNGEN[merkmal]))
    return aus


def menge(liste: list[dict[str, Any]]) -> tuple[list[str], list[str], int]:
    """(Dokumente, davon Nachfrage-Karten, Index des Ereignisses) der neuesten Auswahl. Anders als
    `are.menge_fuer` gilt die neueste, weil `--neu` sie ersetzt."""
    for i in range(len(liste) - 1, -1, -1):
        d = liste[i]["daten"]
        if liste[i]["art"] == "referenzmenge" and d.get("name") == TESTSET_AUSWAHL:
            return list(d["dokumente"]), list(d.get("nachfrage") or []), i
    raise Abbruch("zuerst «testset auswahl» ausfuehren.")


# --- Zeitraum in der Art (U-7) ------------------------------------------------------------------------------------

_QUARTAL = frozenset({"quartal", "trimester", "trimestre", "quarter"})
_HALBJAHR = frozenset({"halbjahr", "semester", "semestre"})
_VERBINDER = frozenset({"bis", "ab"})


def _nummer(token: str, hoechstens: int) -> int | None:
    m = re.fullmatch(r"(\d{1,2})\.?", token)
    return int(m[1]) if m and 1 <= int(m[1]) <= hoechstens else None


def _zeitteile(tokens: list[str]) -> list[tuple[int, int, str, int, int | None]]:
    """(von, bis (exklusiv), Art M|Q|H|J, Nummer, Jahr) jeder Zeitangabe unter den Bestandteilen eines Namens."""
    aus: list[tuple[int, int, str, int, int | None]] = []
    i = 0
    while i < len(tokens):
        t = tokens[i].casefold()
        danach = tokens[i + 1].casefold() if i + 1 < len(tokens) else ""
        art = next((a for a, woerter, hoechstens in (("Q", _QUARTAL, 4), ("H", _HALBJAHR, 2))
                    if (danach.rstrip(".") in woerter and _nummer(t, hoechstens))
                    or (t.rstrip(".") in woerter and _nummer(danach, hoechstens))), "")
        if art:
            nr = _nummer(t, 4) or _nummer(danach, 4)
            aus.append((i, i + 2, art, nr, None))
            i += 2
            continue
        if m := re.fullmatch(r"([qh])([1-4])", t):
            aus.append((i, i + 1, m[1].upper(), int(m[2]), None))
        elif re.fullmatch(r"(19|20)\d\d", t):
            aus.append((i, i + 1, "J", 0, int(t)))
        elif m := re.fullmatch(r"((?:19|20)\d\d)(0[1-9]|1[0-2])", t):
            aus.append((i, i + 1, "M", int(m[2]), int(m[1])))
        elif (treffer := ld.monat(tokens[i])) and treffer[1]:             # nur genau geschriebene Monatswoerter
            aus.append((i, i + 1, "M", treffer[0], None))
        elif _nummer(t, 12) and re.fullmatch(r"(19|20)\d\d", danach):      # «03-2025»
            aus.append((i, i + 1, "M", _nummer(t, 12), None))
        i += 1
    return aus


def _spanne_gekuerzt(perioden: list[tuple[str, int, int | None]]) -> list[tuple[str, int, int | None]]:
    """Zwei Monate desselben Jahres, die ein Quartal, Halbjahr oder Jahr sind, als dieses."""
    if len(perioden) == 2 and perioden[0][0] == perioden[1][0] == "M" and perioden[0][2] == perioden[1][2]:
        (_a, von, jahr), (_b, bis, _j) = perioden
        if bis - von == 2 and von % 3 == 1:
            return [("Q", von // 3 + 1, jahr)]
        if (von, bis) in ((1, 6), (7, 12)):
            return [("H", 1 if von == 1 else 2, jahr)]
        if (von, bis) == (1, 12) and jahr:
            return [("J", 0, jahr)]
    return perioden


def zeitraum_aus_inhalt(inhalt: str) -> tuple[list[str], list[str], list[str]]:
    """(Art-Kern gefaltet, Zeitraum in Normalform, Schreibweise) aus dem Inhaltsteil eines Namens. Normalform:
    Monat `JJJJ-MM`, Quartal `JJJJ-Qn`, Halbjahr `JJJJ-Hn`, Jahr `JJJJ`, Spanne zwei Eintraege; ohne Jahr `?-…`."""
    tokens = [t for t in re.split(r"[-_\s]+", _nfc(inhalt)) if t]
    teile = _zeitteile(tokens)
    belegt = {i for von, bis, *_r in teile for i in range(von, bis)}
    for i, t in enumerate(tokens):                      # «bis» zwischen, «ab» vor Zeitangaben
        if t.casefold() in _VERBINDER and i + 1 in belegt:
            belegt.add(i)
    kern = [w for i, t in enumerate(tokens) if i not in belegt for w in ak.woerter(t)]
    schreibweise = [w for i, t in enumerate(tokens) if i in belegt and t.casefold() not in _VERBINDER
                    for w in ak.woerter(t)]
    perioden: list[tuple[str, int, int | None]] = []
    offen: list[int] = []                              # Perioden, denen noch ihr Jahr fehlt
    for _von, _bis, art, nr, jahr in teile:
        if art == "J" and offen:
            for k in offen:
                perioden[k] = (perioden[k][0], perioden[k][1], jahr)
            offen = []
            continue
        if jahr is None:
            offen.append(len(perioden))
        perioden.append((art, nr, jahr))
    normal = []
    for art, nr, jahr in _spanne_gekuerzt(perioden):
        zusatz = {"M": f"-{nr:02d}", "Q": f"-Q{nr}", "H": f"-H{nr}", "J": ""}[art]
        normal.append(f"{jahr or '?'}{zusatz}")
    return kern, normal, schreibweise


def _ohne_jahr_gleich(a: list[str], b: list[str]) -> bool:
    """Gleich bis auf fehlende Jahre: Monat bzw. Quartal gleich, auf einer Seite ohne Jahr."""
    return len(a) == len(b) and all(
        x == y or ((x.startswith("?") or y.startswith("?")) and x.partition("-")[2] == y.partition("-")[2])
        for x, y in zip(a, b, strict=True))


def zeitraum_vergleich(wahr: str, vorschlag: str) -> str:
    """Inhaltsteil vom Nutzer gegen den des Vorschlags: leer (kein Unterschied am Zeitraum, oder der Art-Kern ist
    anders), `zeitraum_fehlt`, `zeitraum_zu_viel`, `zeitraum_ohne_jahr`, `zeitraum_schreibweise`, `zeitraum_anders`.
    """
    kern_w, zeit_w, form_w = zeitraum_aus_inhalt(wahr)
    kern_v, zeit_v, form_v = zeitraum_aus_inhalt(vorschlag)
    if zeit_v and not zeit_w:
        return "zeitraum_zu_viel"
    if kern_w != kern_v or not zeit_w:
        return ""
    if not zeit_v:
        return "zeitraum_fehlt"
    if zeit_w == zeit_v:
        return "zeitraum_schreibweise" if form_w != form_v else ""
    return "zeitraum_ohne_jahr" if _ohne_jahr_gleich(zeit_w, zeit_v) else "zeitraum_anders"


def _inhalt(art: str, datum: str) -> str:
    """Art samt Zeitraum: Ohne Briefdatum nimmt `ak.zerlege` Monate und Jahre als Datumsteil (R20)."""
    return art if not datum or re.fullmatch(r"\d{8}", datum) else f"{art}-{datum}"


KLASSEN = tuple(sorted({*lbk.KOEPFE, *lbk.ABWEICHEND.values()}))      # feste Woerter; alles andere: «andere»


def _klasse(art: str) -> str:
    klasse = lbk.dokumentklasse(" ".join(zeitraum_aus_inhalt(art)[0]))
    return klasse if klasse in KLASSEN else "andere"


# --- Messung (U-7) -----------------------------------------------------------------------------------------------

SCHEMA_MESSUNG = "testset-messung-v1"
REFERENZ = "04_Versicherungen"                  # die Referenzmenge der Selbstmessung (Ausgangswert)
LESEGUETE = ("datum_kandidat", "datum_regel", "datum_entscheidung", "absender_im_text")
W1R_ZAHLEN = ("datum_kandidat", "datum_regel", "absender_im_text")
W1R_ANTEIL, W1R_MINDESTENS, W1R_VERLUST, W1R_LAUFZEIT = 0.03, 2, 1, 2.5
DATUM_URSACHEN = (*(f"ausschluss_{g}" for g in ak.AUSSCHLUSS), "tieferer_rang", "frei", "widerspruch", "parsing",
                  "lesefehler", "fehlend", "unbekannt")
WIDERSPRUCH_AUSGANG = ("widerspruch_regel_wie_nutzer", "widerspruch_modell_wie_nutzer", "widerspruch_keiner")
ZEITRAUM_ARTEN = ("zeitraum_fehlt", "zeitraum_zu_viel", "zeitraum_ohne_jahr", "zeitraum_schreibweise",
                  "zeitraum_anders")
ZEITRAUM_VERLUST = ("davon_in_feldern", "davon_im_gespeicherten_namen", "davon_im_vorschlag_verloren",
                    "davon_nie_gelesen")
HINWEIS = "Hinweis: Regelwellen begruenden nur mit lern-Zahlen; zurueck dient nur der Abnahme."


# --- Diagnose (03-05x Teil A): nur feste Woerter und Zahlen, keine Regel -------------------------------------------

ZEITRAUM_STUFEN = ("stufe_feld_alt", "stufe_modell_leer", "stufe_tor_art", "stufe_tabellen", "stufe_r20",
                   "stufe_nie_lesbar", "stufe_sonst")
ZEITRAUM_ZUSATZ = ("regel_haette", "zu_viel_aus_feld", "zu_viel_aus_name")
ZEITRAUM_FORMEN = ("monat_wort_jahr", "monat_wort_ohne_jahr", "monat_zahl", "quartal", "halbjahr", "spanne", "jahr",
                   "ab_jahr")
KLASSEN_AB_JAHR = ("police", "vertrag")            # ein Jahr heisst hier «gilt ab»
FAELLIG_KLASSEN = ("faellig_wort_vor_datum_nah", "faellig_wort_vor_datum_fern", "faellig_wort_nach_datum",
                   "faellig_zeile_davor", "faellig_nur_bis", "faellig_zeile_kopf", "faellig_ortszeile",
                   "faellig_andere_daten_seite_0", "faellig_andere_daten_seite_1",
                   "faellig_andere_daten_seite_2plus")
KOPF_KLASSEN = ("kopf_zeile_15_19", "kopf_zeile_20_29", "kopf_zeile_30_plus", "kopf_seite_2", "kopf_ort_aehnlich",
                "kopf_ort_plz_im_kopf", "kopf_ort_fehlt", "kopf_einzige_ortszeile", "kopf_ohne_besseren")
ETIKETTEN = ("etikett_rechnungsdatum", "etikett_datum", "etikett_date_facture", "etikett_data_fattura",
             "etikett_tabellenkopf_nah")
RANG_KLASSEN = (*(f"rang_{g}_vor_{n}" for g in range(1, 6) for n in range(g + 1, 6)), "rang_andere",
                "rang_ohne_wahl")
DATUM_KLASSEN = (*FAELLIG_KLASSEN, *KOPF_KLASSEN, *RANG_KLASSEN, *ETIKETTEN)
NAH_ZEICHEN = 20                                   # Ausloeser hoechstens so viele Zeichen vor dem Datum
WIDERSPRUCH_VARIANTEN = ("modell", "regel", "regel_rang_1_3", "regel_wenn_modell_ausgeschlossen")
MODELL_STATUS = (*(f"modell_datum_ausgeschlossen_{g}" for g in ak.AUSSCHLUSS),
                 *(f"modell_datum_rang_{n}" for n in range(1, 6)), "modell_datum_frei", "modell_datum_ohne_kandidat")
WIDERSPRUCH_ZAHLEN = ("faelle", "regel_wie_nutzer", "modell_wie_nutzer", "keiner", *MODELL_STATUS,
                      *(f"regel_rang_{n}" for n in range(1, 6)))
WECHSEL_FELDER = ("datum", "art")
WECHSEL_ZAHLEN = ("gewonnen", "verloren", "beide_richtig", "beide_falsch", "nur_neu")


def diagnose_zeitraum(felder: dict[str, Any], feld_hat: bool, feld_gueltig: bool, name_hat: bool, regel_hat: bool,
                      neu_gebaut: bool) -> str:
    """Die Stufe, an der ein fehlender Zeitraum verloren ging (genau eine je Fall). `*_hat`: Feld, gespeicherter Name
    bzw. Regel auf der gespeicherten Lesung nennen Nutzer-Zeitraum. Reihenfolge: nirgends lesbar; Felder ohne den
    Schluessel; nur im Namen, den die Tabellen neu bauen; Art ausserhalb `lp._MIT_ZEITRAUM`; Feld leer, Regel liest
    ihn; sonst (`stufe_sonst`)."""
    if not (feld_hat or name_hat or regel_hat):
        return "stufe_nie_lesbar"
    if "zeitraum" not in felder:
        return "stufe_feld_alt"
    if name_hat and not feld_hat and neu_gebaut:
        return "stufe_tabellen"
    tor = lp._MIT_ZEITRAUM.search(f"{felder.get('was_ist_es', '')} {felder.get('titel', '')}")
    if not tor and (feld_hat or regel_hat):
        return "stufe_tor_art"
    if regel_hat and not feld_gueltig:
        return "stufe_modell_leer"
    return "stufe_sonst"


def zeitraum_form(inhalt: str) -> str:
    """Die Schreibweise des Zeitraums im Inhaltsteil eines Namens als festes Wort; leer ohne Zeitraum."""
    tokens = [t for t in re.split(r"[-_\s]+", _nfc(inhalt)) if t]
    teile = _zeitteile(tokens)
    if not teile:
        return ""
    ohne_jahr = [t for t in teile if t[2] != "J"]                  # Monate, Quartale, Halbjahre
    if len(ohne_jahr) > 1 or (not ohne_jahr and len(teile) > 1):
        return "spanne"
    if not ohne_jahr:
        return "ab_jahr" if _klasse(inhalt) in KLASSEN_AB_JAHR else "jahr"
    von, _bis, art, _nr, _jahr = ohne_jahr[0]
    if art in ("Q", "H"):
        return "quartal" if art == "Q" else "halbjahr"
    if not ld.monat(tokens[von]):
        return "monat_zahl"
    return "monat_wort_ohne_jahr" if zeitraum_aus_inhalt(inhalt)[1][0].startswith("?") else "monat_wort_jahr"


def _gleiches_datum(zeile: str, wert: str) -> tuple[int, int]:
    return next(((a, e) for d, _g, a, e in ld.daten_in(zeile) if d == wert), (0, 0))


def _klassen_faellig(k: ld.Kandidat, zeilen_: list[str], kandidaten: list[ld.Kandidat]) -> list[str]:
    zeile = zeilen_[k.zeile]
    anfang, ende = _gleiches_datum(zeile, k.wert)
    eigene = bool(ld._NIE.search(zeile))                  # sonst kam der Ausschluss von der Zeile darueber
    quelle = zeile if eigene else zeilen_[k.zeile - 1]
    ausloeser = list(dict(ld._NIE_GRUENDE)["faellig"].finditer(quelle))
    aus = [] if eigene else ["faellig_zeile_davor"]
    if ausloeser and all(m[0].casefold() == "bis" for m in ausloeser):
        aus.append("faellig_nur_bis")
    if eigene:
        davor = [m for m in ausloeser if m.end() <= anfang]
        if davor:
            nah = any(anfang - m.end() <= NAH_ZEICHEN
                      and re.fullmatch(r"(?i)(?:\s|:|\bbis\b)*", zeile[m.end():anfang]) for m in davor)
            aus.append("faellig_wort_vor_datum_nah" if nah else "faellig_wort_vor_datum_fern")
        elif any(m.start() >= ende for m in ausloeser):
            aus.append("faellig_wort_nach_datum")
    if k.zeile < ld.BRIEFKOPF_ZEILEN:
        aus.append("faellig_zeile_kopf")
    if ld._ORT_DATUM.match(zeile) or ld._ORT_ENDE.search(zeile[:anfang]):
        aus.append("faellig_ortszeile")
    andere = sum((x.seite, x.lesung) == (k.seite, k.lesung) for x in kandidaten) - 1
    aus.append(f"faellig_andere_daten_seite_{andere if andere < 2 else '2plus'}")
    return aus


def _aehnlich(a: str, b: str) -> bool:
    a, b = (x.casefold().translate(ld._AKZENTE).strip(" .,;:") for x in (a, b))
    return difflib.SequenceMatcher(None, a, b).ratio() >= ld.AEHNLICH_AB


def _ort_lage(zeilen_: list[str], i: int, anfang: int) -> str:
    """Wie der Ort der Ortszeile im Kopf vorkommt (genau eines): nach einer Postleitzahl aehnlich, sonst nur
    aehnlich, sonst gar nicht."""
    m = ld._ORT_ENDE.search(zeilen_[i][:anfang])
    woerter = re.split(r"[ -]", m[1]) if m else []
    orte = [woerter[-n:] for n in range(1, len(woerter) + 1) if len(" ".join(woerter[-n:])) >= 3]
    aehnlich = False
    for n, zeile in enumerate(zeilen_[:ld.BRIEFKOPF_ZEILEN]):
        if n == i:
            continue
        stuecke = re.split(r"[\s-]+", zeile)
        for ort in orte:
            for start in range(len(stuecke) - len(ort) + 1):
                if _aehnlich(" ".join(stuecke[start:start + len(ort)]), " ".join(ort)):
                    if start and re.fullmatch(r"(?:CH-)?\d{4,5}", stuecke[start - 1]):
                        return "kopf_ort_plz_im_kopf"
                    aehnlich = True
    return "kopf_ort_aehnlich" if aehnlich else "kopf_ort_fehlt"


def _klassen_kopf(k: ld.Kandidat, zeilen_: list[str], erste_seite: list[str],
                  kandidaten: list[ld.Kandidat]) -> list[str]:
    anfang, _ende = _gleiches_datum(zeilen_[k.zeile], k.wert)
    aus = ["kopf_zeile_15_19" if k.zeile < 20 else "kopf_zeile_20_29" if k.zeile < 30 else "kopf_zeile_30_plus",
           _ort_lage(zeilen_, k.zeile, anfang)]
    if k.seite >= 2:
        aus.append("kopf_seite_2")
    if not any(ld._ORT_DATUM.match(z) or ld._ORT_DEN.match(z) for i, z in enumerate(erste_seite)
               if (k.seite, i) != (1, k.zeile)):
        aus.append("kopf_einzige_ortszeile")
    if not any(isinstance(x.rang, int) for x in kandidaten):
        aus.append("kopf_ohne_besseren")
    return aus


def _etikett(k: ld.Kandidat, zeilen_: list[str]) -> list[str]:
    """Die Beschriftung des gewaehlten Datums (Rang 1 oder 2) und ob daneben eine Datumstabelle steht."""
    muster = ld._ETIKETTEN[k.rang - 1]
    i = k.zeile if muster.search(zeilen_[k.zeile]) else max(k.zeile - 1, 0)   # Beschriftung und Wert auf zwei Zeilen
    if re.search(r"(?i)date de (?:la )?facture", zeilen_[i]):
        wort = "etikett_date_facture"
    elif re.search(r"(?i)data (?:della )?fattura", zeilen_[i]):
        wort = "etikett_data_fattura"
    else:
        wort = "etikett_rechnungsdatum" if k.rang == 1 else "etikett_datum"
    tabelle = any(0 <= n < len(zeilen_) and len(ld.daten_in(zeilen_[n])) >= 2 for n in (i - 1, k.zeile + 1))
    return [wort, *(["etikett_tabellenkopf_nah"] if tabelle else [])]


def diagnose_datum(wahr: str, seiten: list[tuple[str, str]]) -> list[str]:
    """Die Klassen, warum die heutige Regel Nutzer-Datum auf der gespeicherten Lesung nicht waehlt. Leer, wenn sie es
    waehlt oder Nutzer-Datum kein Kandidat ist. Hat Nutzer-Datum einen Rang, zaehlt der Rang, sonst der erste
    Ausschluss (`faellig` oder `kopf`)."""
    if not seiten or ld.datum_nach_regel(seiten) == wahr:
        return []
    kandidaten = ld.datum_kandidaten(seiten)
    treffer = [k for k in kandidaten if k.wert == wahr]

    def zeilen_von(k: ld.Kandidat, seite: int | None = None) -> list[str]:
        return ld._zeilen(seiten[(seite or k.seite) - 1][ld.LESUNGEN.index(k.lesung)])

    if raenge := [k.rang for k in treffer if isinstance(k.rang, int)]:
        n = min(raenge)
        gewaehlt = next((k for k in kandidaten if k.gewaehlt and isinstance(k.rang, int)), None)
        if gewaehlt is None:
            return ["rang_ohne_wahl"]
        g = gewaehlt.rang
        paar = f"rang_{g}_vor_{n}" if g < n else "rang_andere"
        return [paar, *(_etikett(gewaehlt, zeilen_von(gewaehlt)) if g <= 2 else [])]
    k = next((k for k in treffer if k.ausgeschlossen), None)
    if k is not None and k.ausgeschlossen == "faellig":
        return _klassen_faellig(k, zeilen_von(k), kandidaten)
    if k is not None and k.ausgeschlossen == "kopf":
        return _klassen_kopf(k, zeilen_von(k), zeilen_von(k, 1), kandidaten)
    return []


def varianten_widerspruch(regel: str, modell: str, wahr: str, regel_rang: int | None,
                          modell_ausgeschlossen: bool) -> dict[str, bool]:
    """Je Variante fuer `widerspruch` (Plan 03-05x, X-6), ob ihr Datum Nutzer-Datum ist. Nur gerechnet:
    `ab.datum_nachtrag` bleibt, wie es ist."""
    wahl = {"modell": modell, "regel": regel,
            "regel_rang_1_3": regel if regel_rang is not None and regel_rang <= 3 else modell,
            "regel_wenn_modell_ausgeschlossen": regel if modell_ausgeschlossen else modell}
    return {name: wahl[name] == wahr for name in WIDERSPRUCH_VARIANTEN}


def _diagnose_widerspruch(wahr: str, modell: str, seiten: list[tuple[str, str]]) -> Counter:
    """Die Zaehler eines Falls, in dem `datum_nachtrag` «widerspruch» meldet."""
    regel = ld.datum_nach_regel(seiten)
    kandidaten = ld.datum_kandidaten(seiten)
    regel_rang = next((k.rang for k in kandidaten if k.gewaehlt and isinstance(k.rang, int)), None)
    eigene = [k for k in kandidaten if k.wert == modell]
    if raenge := [k.rang for k in eigene if isinstance(k.rang, int)]:
        status = f"modell_datum_rang_{min(raenge)}"
    elif any(k.rang == "frei" for k in eigene):
        status = "modell_datum_frei"
    elif eigene:
        grund = eigene[0].ausgeschlossen
        status = f"modell_datum_ausgeschlossen_{grund if grund in ak.AUSSCHLUSS else 'nie'}"
    else:
        status = "modell_datum_ohne_kandidat"            # steht im Text, aber nicht auf den ersten Seiten als Fund
    c = Counter({"faelle": 1, status: 1})
    c["regel_wie_nutzer" if regel == wahr else "modell_wie_nutzer" if modell == wahr else "keiner"] += 1
    if regel_rang is not None:
        c[f"regel_rang_{regel_rang}"] += 1
    ausgeschlossen = status.startswith("modell_datum_ausgeschlossen_")
    for name, gut in varianten_widerspruch(regel, modell, wahr, regel_rang, ausgeschlossen).items():
        c[f"variante_{name}"] += gut
        c[f"variante_{name}_von"] += 1
    return c


def _neu_gebaut(sicht: ae.Sicht, basis: dict[str, en.Eingabe], dokument: str, felder: dict[str, Any]) -> bool:
    """Ob die Vereinheitlichung den Namen dieses Dokuments aus den Feldern neu baut (wie `ak._probe_vorschlag`,
    ohne die aus ihm gelernten Eintraege)."""
    eingaben = {d: dataclasses.replace(e) for d, e in basis.items()}
    eingaben[dokument] = dataclasses.replace(basis[dokument], kandidat=True, bestaetigt={}, korrigiert=frozenset())
    vh, _neu = ab.vereinheitlichung(sicht, eingaben.values(), dokument)
    return ab.name_nach_tabellen(felder, vh) is not None


def _zeitraum_diagnose(wahr: dict[str, str], vorschlag: dict[str, str], gespeichert: str, felder: dict[str, Any],
                       seiten: list[tuple[str, str]], datum_nachher: str, neu_gebaut: Callable[[], bool],
                       heute: Any) -> tuple[str, Counter, Counter]:
    """(Vergleich wie U-7, Zaehler der Stufen, Zaehler der Formen) fuer ein Dokument mit entschiedener Art."""
    nutzer = _inhalt(wahr["art"], wahr["datum"])
    vorschlag_inhalt = _inhalt(vorschlag["art"], vorschlag["datum"])
    nutzer_zeit, vorschlag_zeit = zeitraum_aus_inhalt(nutzer)[1], zeitraum_aus_inhalt(vorschlag_inhalt)[1]
    art = zeitraum_vergleich(nutzer, vorschlag_inhalt)
    stufen, formen = Counter(), Counter()
    for seite, inhalt in (("nutzer", nutzer), ("vorschlag", vorschlag_inhalt)):
        if form := zeitraum_form(inhalt):
            formen[f"{seite}_{form}"] += 1

    roh = str(felder.get("zeitraum") or "")
    feld_gueltig = bool(en.zeitraum_gueltig(roh, heute)) and ld.lese_zeitraum(roh) is not None
    feld_zeit = zeitraum_aus_inhalt(ld.zeitraum_text(ld.lese_zeitraum(roh)))[1] if feld_gueltig else []
    _a, inhalt, datum = ak.zerlege(gespeichert, [en.absenderordner(str(felder.get("absender") or ""))])
    name_zeit = zeitraum_aus_inhalt(_inhalt(inhalt, datum))[1]
    if art == "zeitraum_fehlt":
        regel = ld.zeitraum_nach_regel(seiten) if seiten else None
        regel_zeit = zeitraum_aus_inhalt(ld.zeitraum_text(regel))[1] if regel else []
        feld_hat = bool(feld_zeit) and _ohne_jahr_gleich(nutzer_zeit, feld_zeit)
        name_hat = bool(name_zeit) and _ohne_jahr_gleich(nutzer_zeit, name_zeit)
        regel_hat = bool(regel_zeit) and _ohne_jahr_gleich(nutzer_zeit, regel_zeit)
        neu = name_hat and not feld_hat and neu_gebaut()
        stufen[diagnose_zeitraum(felder, feld_hat, feld_gueltig, name_hat, regel_hat, neu)] += 1
        stufen["regel_haette"] += regel_hat
    elif art == "zeitraum_zu_viel":
        aus_feld = bool(feld_zeit) and _ohne_jahr_gleich(vorschlag_zeit, feld_zeit)
        stufen["zu_viel_aus_feld" if aus_feld else "zu_viel_aus_name"] += 1
    # R20 verliert nicht den Zeitraum, sondern das Datum: Der Nutzer hat beides, der Vorschlag nur den Zeitraum.
    if nutzer_zeit and vorschlag_zeit and re.fullmatch(r"\d{8}", wahr["datum"]) \
            and not re.fullmatch(r"\d{8}", vorschlag["datum"]) and ab.datum_gueltig(datum_nachher, heute):
        stufen["stufe_r20"] += 1
    return art, stufen, formen


class Messung(NamedTuple):
    kopf: Counter                               # version, dokumente, lern, zurueck, ausgeschlossen_steuer, …
    felder: dict[str, Counter]                  # je Teil
    lesen: dict[tuple[str, str], Counter]       # je (Leser, Teil)
    datum: dict[str, Counter]                   # je Teil
    zeitraum: dict[tuple[str, str], Counter]    # je (Teil, Dokumentklasse; "" = alle)
    abgleich: list[str]
    fehlerarten: Counter                        # nur Namen der Ausnahmen
    w1r: dict[str, bool] | None
    diagnose: dict[str, dict[str, Counter]]     # 03-05x: je Block und Teil (`zeitraum_klasse`: «Teil Klasse»)
    je_dokument: dict[str, dict[str, Any]]      # 03-05x: nur ID und Wahrheitswerte, fuer `Wechsel`
    name_bereinigt: dict[str, Counter]          # 03-05h: je Teil (Regel, n | wie_nutzer | anders)


def titel(leser: Any) -> str:
    return getattr(leser, "titel", leser.name)


def leser_liste(tessdata: Path | None) -> list[Any]:
    """Jeder Leser aus `ll.LESER`, mit `tessdata` zusaetzlich Tesseract mit diesem Modellordner (`tesseract_eigen`)."""
    leser = list(ll.LESER)
    if tessdata is not None:
        leser.append(ll.TesseractLeser(tessdata=tessdata))
    return sorted(leser, key=titel)


def _absender_im_text(absender: str, text: str) -> bool:
    schluessel = sender_key(absender.replace("-", " "))
    return len(schluessel) >= 3 and any(schluessel in sender_key(t) for t in (text, ak._ocr_ausgleich(text)))


@contextlib.contextmanager
def _arbeitsordner(bereich: Path) -> Iterator[tuple[Path, set[str]]]:
    """`<bereich>/testset/arbeit-<ns>/`; auch `TMPDIR` zeigt dorthin (nie das der Sitzung). Am Ende entfernt, mit den
    eigenen Dateien unter `<bereich>/seiten` (die zweite Rueckgabe sammelt deren Schluessel), auch bei Abbruch."""
    arbeit = _ordner(bereich) / f"arbeit-{time.time_ns()}"
    schluessel: set[str] = set()
    vorher, vorher_tempdir = os.environ.get("TMPDIR"), tempfile.tempdir
    try:
        af.lege_arbeitsordner_an(arbeit / "seiten")
        os.environ["TMPDIR"] = tempfile.tempdir = str(arbeit)
        yield arbeit, schluessel
    finally:
        if vorher is None:
            os.environ.pop("TMPDIR", None)
        else:
            os.environ["TMPDIR"] = vorher
        tempfile.tempdir = vorher_tempdir
        for s in schluessel:
            for datei in (Path(bereich) / "seiten").glob(f"{s}-*"):
                datei.unlink(missing_ok=True)
        shutil.rmtree(arbeit, ignore_errors=True)


class _Seiten:
    """Die gemessenen Seiten eines Dokuments; die Bilder (170 dpi, wie `aufbereiten`) werden hoechstens einmal
    gerendert und von allen Lesern ausser Vision geteilt."""

    def __init__(self, arbeit: Path, schluessel: str, pdf: Path, nummern: list[int]) -> None:
        self.arbeit, self.schluessel, self.pdf, self.nummern = arbeit, schluessel, pdf, nummern
        self._bilder: list[Path] | None = None

    def bilder(self) -> list[Path]:
        if self._bilder is None:
            try:
                auf._rendere_seiten(self.arbeit, self.schluessel, self.pdf, self.nummern)
            except auf.KeineSeite:
                if len(self.nummern) < 2:
                    raise
                self.nummern = self.nummern[:1]            # geraten waren zwei Seiten, das Dokument hat eine
                auf._rendere_seiten(self.arbeit, self.schluessel, self.pdf, self.nummern)
            self._bilder = [self.arbeit / "seiten" / auf.bildname(self.schluessel, nr) for nr in self.nummern]
        return self._bilder


class _Gelesen(NamedTuple):
    texte: list[str]
    konfidenz: list[float]
    sekunden: float


def _lies_vision(bereich: Path, seiten: _Seiten, arbeit: Path, eigene: set[str]) -> _Gelesen | None:
    """Ueber `av.lese_seiten` (nur dieser Weg zum Vision-Programm) mit eigenem 64-Hex-Schluessel."""
    schluessel = hashlib.sha256(f"testset-vision:{arbeit.name}:{seiten.schluessel}".encode()).hexdigest()
    eigene.add(schluessel)
    bau = arbeit / f"vision-{schluessel[:16]}"
    af.lege_arbeitsordner_an(bau)
    start = time.perf_counter()
    gelesen = av.lese_seiten(seiten.pdf, schluessel, list(seiten.nummern), bereich, bau, False)
    dauer = time.perf_counter() - start
    if gelesen is None or any(nr not in gelesen[0] for nr in seiten.nummern):
        return None
    lesungen = [ll.lesung_aus_vision(json.loads(gelesen[0][nr].read_text(encoding="utf-8")))
                for nr in seiten.nummern]
    return _Gelesen([x.text for x in lesungen],
                    [x.konfidenz_mittel for x in lesungen if x.konfidenz_mittel is not None], dauer)


def _lies_leser(leser: Any, seiten: _Seiten) -> _Gelesen | None:
    """Wie `werkzeuge/verschlechtern._lies`: `Leser.seite` auf dem gerenderten Bild, ohne Versuch."""
    texte, konfidenz, dauer = [], [], 0.0
    bilder = seiten.bilder()
    for nr, bild in zip(seiten.nummern, bilder, strict=True):
        with Image.open(bild) as roh:
            roh.load()
            start = time.perf_counter()
            seite = leser.seite(seiten.arbeit, seiten.schluessel, nr, roh, Counter(), None, False)
            dauer += time.perf_counter() - start
        if seite is None:
            return None
        texte.append(seite.text)
        konfidenz += [k for r in seite.rohe if r.get("gewaehlt")
                      and (k := r["lesung"].konfidenz_mittel) is not None]
    return _Gelesen(texte, konfidenz, dauer)


def _nummern(paare: list[tuple[str, str]], merkmal: str) -> list[int]:
    """Die Seiten aus `ld.datum_seiten`; ohne gespeicherten Text die ersten Seiten nach dem Merkmal `seiten`."""
    return ld.datum_seiten(paare) or ([1] if merkmal == "1" else list(range(1, ld.DATUM_SEITEN + 1)))


def _ursache(dokument: str, wahr: str, liste: list[dict[str, Any]], texte: ak.Texte) -> str:
    """Die erste passende Ursache wie `korrekturen` (`ak.datum_ursachen` fuer genau dieses Dokument)."""
    fall = ak.Fall(dokument, {"datum": ""}, {"datum": wahr}, False, aenderung={"datum": "anders"})
    z = ak.datum_ursachen([fall], liste, texte)
    if z["davon_ausgeschlossen"]:
        return next(f"ausschluss_{g}" for g in ak.AUSSCHLUSS if z[f"ausschluss_{g}"])
    for davon, name in (("davon_frei", "frei"), ("davon_widerspruch", "widerspruch"),
                        ("davon_tieferer_rang", "tieferer_rang")):
        if z[davon]:
            return name
    return next((u for u in ak.URSACHEN if z[u]), "unbekannt")


def messe(bereich: Path, liste: list[dict[str, Any]], orte: tuple[str, str, str], struktur: list[str],
          yaml_regeln: list[tuple[str, str, str]], fassung: list[dict[str, Any]], leser: list[Any], texte: ak.Texte,
          datei: Callable[[str], Path | None], heute: Any = None, modell: bool = False,
          melde: Callable[[str], None] = lambda _z: None) -> Messung:
    """Die Messung nach U-7 ueber die Zeilen einer Fassung, je Teil getrennt. Liest nur; Renderings und Vision-Dateien
    nur im Arbeitsbereich und am Ende entfernt. `texte` wie `ak.texte_aus`, `datei(dokument)` die lesbare Datei oder
    None. Ohne `modell` wird kein Modell gefragt."""
    heute = heute or ab.heute()
    sicht = ae.Sicht(liste)
    tax = steuer_dokumente(liste, orte[1], sicht)                      # U-2 auch fuer eine aeltere Fassung
    zeilen_ = [z for z in fassung if z["dokument"] not in tax]
    basis = ab.eingaben_aus_sicht(sicht, orte, struktur)
    kopf = Counter({"dokumente": len(zeilen_), **{t: sum(z["teil"] == t for z in zeilen_) for t in TEILE},
                    "ausgeschlossen_steuer": len(fassung) - len(zeilen_), "datei_fehlt": 0, "ohne_felder": 0,
                    # 03-05g N-5: nur als Zahl, ohne Wahrheit (der Nutzer hat keine Steuerjahre bestaetigt)
                    **{f"markiert_steuerrelevant_{t}": sum(z["teil"] == t and "steuerrelevant" in
                                                           sicht.markierungen(z["dokument"]) for z in zeilen_)
                       for t in TEILE}})
    felder_z = {t: Counter() for t in TEILE}
    namen_z = {t: Counter() for t in TEILE}
    lesen = {(titel(x), t): Counter() for x in leser for t in TEILE}
    datum_z = {t: Counter() for t in TEILE}
    zeit_z: dict[tuple[str, str], Counter] = defaultdict(Counter, {(t, ""): Counter() for t in TEILE})
    fehlerarten: Counter = Counter()
    diagnose: dict[str, dict[str, Counter]] = {
        block: {t: Counter() for t in TEILE} for block in ("zeitraum_stufe", "zeitraum_form", "datum_klassen",
                                                           "widerspruch")}
    diagnose["zeitraum_klasse"] = defaultdict(Counter)
    diagnose["fehler"] = {"alle": Counter()}
    je_dokument: dict[str, dict[str, Any]] = {}
    with _arbeitsordner(bereich) as (arbeit, eigene):
        for nummer, z in enumerate(zeilen_, 1):
            if nummer % 10 == 0:
                melde(f"Testset messen: gelesen={nummer} von={len(zeilen_)}")
            dokument, teil, wahr, status = z["dokument"], z["teil"], z["wahrheit"], z["status"]
            pdf = datei(dokument)
            if pdf is None or pdf.suffix.lower() != ".pdf" or dokument not in basis:
                kopf["datei_fehlt"] += 1
                continue
            x = are.aktuell(sicht, dokument)
            sha = str(x.get("sha256") or "")
            paare = texte(sha, dokument) or []
            ereignis = sicht.felder_ereignis(dokument)
            modellfelder = dict(ereignis["felder"]) if ereignis else {}
            gespeichert = str((ereignis or {}).get("name") or "")
            weg = str((sicht.datumskandidaten(dokument).get(sha) or {}).get("weg") or "")
            entschieden = {f for f in FELDER if status[f] in ENTSCHIEDEN}
            wahr_datum = wahr["datum"] if "datum" in entschieden and re.fullmatch(r"\d{8}", wahr["datum"]) else ""
            if not modellfelder:
                kopf["ohne_felder"] += 1
            else:
                v = ak._probe_vorschlag(sicht, basis, dokument, orte, struktur, yaml_regeln, heute, True, texte)
                _vergleiche_felder(felder_z[teil], v, wahr, status)
                seiten = ab.lesung_fuer_datum([a for a, _b in paare], [b for _a, b in paare],
                                              len(sicht.versionen(dokument)) > 1)
                abrechnung = ab.dokumentart(modellfelder) == "abrechnung"
                if wahr_datum:
                    regel = ld.datum_nach_regel(seiten) if seiten else ""
                    was = ab.datum_nachtrag(modellfelder, gespeichert, seiten, weg, abrechnung)[2]
                    if was == "widerspruch":
                        datum_z[teil]["widerspruch_faelle"] += 1
                        datum_z[teil]["widerspruch_regel_wie_nutzer" if regel == wahr_datum else
                                      "widerspruch_modell_wie_nutzer" if modellfelder.get("datum") == wahr_datum else
                                      "widerspruch_keiner"] += 1
                    if um.nfc(v["datum"]) != um.nfc(wahr_datum):
                        ursache = _ursache(dokument, wahr_datum, liste, texte)
                        if was == "widerspruch" and regel == wahr_datum and ursache == "tieferer_rang":
                            ursache = "widerspruch"      # die Regel hatte Nutzer-Datum, das Modell-Datum blieb
                        datum_z[teil][ursache] += 1
                if "art" in entschieden:
                    _vergleiche_zeitraum(zeit_z, teil, wahr, v, gespeichert, modellfelder, heute)
                    _vergleiche_bereinigung(namen_z[teil], wahr, gespeichert, modellfelder)
                je = je_dokument[dokument] = {
                    "teil": teil, **{f"{f}_wie_nutzer": um.nfc(v[f]) == um.nfc(wahr[f]) if f in entschieden else None
                                     for f in WECHSEL_FELDER}, "zeitraum_art": None}
                try:                                       # die Diagnose bricht die Messung nie ab
                    nachher, _name, was = ab.datum_nachtrag(modellfelder, gespeichert, seiten, weg, abrechnung)
                    klassen: Counter = Counter()
                    widerspruch: Counter = Counter()
                    if wahr_datum:
                        klassen.update(diagnose_datum(wahr_datum, seiten))
                        if was == "widerspruch":
                            widerspruch = _diagnose_widerspruch(wahr_datum, str(modellfelder.get("datum") or ""),
                                                                seiten)
                    if "art" in entschieden:
                        art, stufen, formen = _zeitraum_diagnose(
                            wahr, v, gespeichert, modellfelder, seiten, str(nachher.get("datum") or ""),
                            functools.partial(_neu_gebaut, sicht, basis, dokument, nachher), heute)
                        je["zeitraum_art"] = art
                        diagnose["zeitraum_stufe"][teil].update(stufen)
                        if +stufen:
                            diagnose["zeitraum_klasse"][f"{teil} {_klasse(wahr['art'])}"].update(stufen)
                        diagnose["zeitraum_form"][teil].update(formen)
                    diagnose["datum_klassen"][teil].update(klassen)
                    diagnose["widerspruch"][teil].update(widerspruch)
                except Exception as exc:  # noqa: BLE001 - gezaehlt; nie die Meldung (Inhalt)
                    diagnose["fehler"]["alle"].update(("fehler", type(exc).__name__))
            gemessen = _Seiten(arbeit, hashlib.sha256(f"testset:{arbeit.name}:{dokument}".encode()).hexdigest(), pdf,
                               _nummern(paare, str((z.get("merkmale") or {}).get("seiten") or "")))
            for einer in leser:
                c = lesen[titel(einer), teil]
                if not einer.verfuegbar(False):
                    c["nicht_verfuegbar"] += 1
                    continue
                try:
                    gelesen = _lies_vision(bereich, gemessen, arbeit, eigene) if einer.name == "vision" \
                        else _lies_leser(einer, gemessen)
                    if gelesen is None:
                        c["nicht_verfuegbar"] += 1
                        continue
                    _bewerte_lesung(c, gelesen, wahr, entschieden, wahr_datum, modellfelder, gespeichert, weg,
                                    gemessen if modell else None)
                except Exception as exc:  # noqa: BLE001 - gezaehlt, nie ein Abbruch; nie die Meldung (Inhalt)
                    c["fehler"] += 1
                    fehlerarten[type(exc).__name__] += 1
    w1r = urteil_w1r(lesen, "tesseract", "tesseract_eigen") \
        if {"tesseract", "tesseract_eigen"} <= {titel(x) for x in leser} else None
    return Messung(kopf, felder_z, lesen, datum_z, dict(zeit_z),
                   _abgleich(liste, orte, struktur, yaml_regeln, heute, texte, {z["dokument"] for z in zeilen_}),
                   fehlerarten, w1r, {**diagnose, "zeitraum_klasse": dict(diagnose["zeitraum_klasse"])},
                   je_dokument, namen_z)


def _vergleiche_felder(c: Counter, vorschlag: dict[str, str], wahr: dict[str, str],
                       status: dict[str, str]) -> None:
    """`wie_nutzer/von` nur ueber entschiedene Felder (darin `davon_geaendert`); ergaenzte getrennt. `jahr` des
    Vorschlags zaehlt nicht, der Absenderordner ist ohne Jahresteil."""
    for feld in FELDER:
        gleich = um.nfc(vorschlag[feld]) == um.nfc(wahr[feld])
        if status[feld] in ENTSCHIEDEN:
            for name in (feld, "gesamt", *(("davon_geaendert",) if status[feld] == "geaendert" else ())):
                c[name] += gleich
                c[f"{name}_von"] += 1
        elif status[feld] == "ergaenzt":
            c["ergaenzt"] += gleich
            c["ergaenzt_von"] += 1


def _vergleiche_bereinigung(c: Counter, wahr: dict[str, str], gespeichert: str, felder: dict[str, Any]) -> None:
    """03-05h N-1 (Zeile `Name bereinigt`): je Regel, wie oft sie am Werkzeugnamen traefe, und ob Nutzer-Name die
    entfernten Woerter auch nicht hat (`wie_nutzer`) oder mindestens eines mehr behalten hat (`anders`). Nur Zaehler;
    der Name aendert sich nicht."""
    name = gespeichert or lbk.zusammensetzen(felder)
    if not name:
        return
    def worte(text: str) -> Counter:
        return Counter(_fold(w) for w in re.split(r"[-_ .]+", text.removesuffix(".pdf")) if w)

    nutzer = worte("-".join(wahr[f] for f in ("absender", "art", "datum") if wahr.get(f)))
    for regel in lbk.BEREINIGUNG_REGELN:
        weg = worte("-".join(lbk.entfernte_teile(name, felder, regel)))
        if not weg:
            continue
        rest = worte(name) - weg
        c[regel, "n"] += 1
        c[regel, "anders" if any(nutzer[w] > rest[w] for w in weg) else "wie_nutzer"] += 1


def _vergleiche_zeitraum(je: dict[tuple[str, str], Counter], teil: str, wahr: dict[str, str],
                         vorschlag: dict[str, str], gespeichert: str, felder: dict[str, Any], heute: Any) -> None:
    """Je Dokument mit entschiedener Art: Art wie der Nutzer je Dokumentklasse und der Zeitraum, samt der Stelle, an der er
    verloren geht (Felder, gespeicherter Name, Vorschlag)."""
    klasse = _klasse(wahr["art"])
    nutzer = _inhalt(wahr["art"], wahr["datum"])
    art = zeitraum_vergleich(nutzer, _inhalt(vorschlag["art"], vorschlag["datum"]))
    for c in (je[teil, ""], je[teil, klasse]):
        c["art"] += um.nfc(vorschlag["art"]) == um.nfc(wahr["art"])
        c["art_von"] += 1
        if art:
            c[art] += 1
        if art != "zeitraum_fehlt":
            continue
        in_feldern = en.zeitraum_gueltig(str(felder.get("zeitraum") or ""), heute)
        _a, inhalt, datum = ak.zerlege(gespeichert, [en.absenderordner(str(felder.get("absender") or ""))])
        nutzer_zeit, name_zeit = zeitraum_aus_inhalt(nutzer)[1], zeitraum_aus_inhalt(_inhalt(inhalt, datum))[1]
        im_namen = bool(name_zeit) and _ohne_jahr_gleich(nutzer_zeit, name_zeit)
        c["davon_in_feldern"] += in_feldern
        c["davon_im_gespeicherten_namen"] += im_namen
        c["davon_im_vorschlag_verloren"] += in_feldern or im_namen
        c["davon_nie_gelesen"] += not (in_feldern or im_namen)


def _bewerte_lesung(c: Counter, gelesen: _Gelesen, wahr: dict[str, str], entschieden: set[str], wahr_datum: str,
                    felder: dict[str, Any], gespeichert: str, weg: str, fuer_modell: _Seiten | None) -> None:
    """Die Zahlen eines Lesers fuer ein Dokument; erst am Ende gezaehlt, damit ein Fehler nichts halb zaehlt."""
    z: Counter = Counter({"docs": 1, "seiten": len(gelesen.texte), "sekunden": gelesen.sekunden,
                          "woerter": sum(len(t.split()) for t in gelesen.texte),
                          "konfidenz_summe": sum(gelesen.konfidenz), "konfidenz_n": len(gelesen.konfidenz)})

    def zaehle_(name: str, gut: bool) -> None:
        z[name] += gut
        z[f"{name}_von"] += 1

    if wahr_datum:
        zaehle_("datum_kandidat", wahr_datum in {k.wert for k in ld.datum_kandidaten(gelesen.texte)})
        zaehle_("datum_regel", ld.datum_nach_regel(gelesen.texte) == wahr_datum)
    if wahr_datum and (felder or fuer_modell is not None):
        if fuer_modell is not None:                              # --modell: auf dieser Lesung neu benennen
            bilder = [base64.b64encode(b.read_bytes()).decode("ascii") for b in fuer_modell.bilder()]
            neu = lp.benenne(bilder, "\n".join(gelesen.texte), list(gelesen.texte))
            felder, gespeichert = dict(neu.get("felder") or {}), str(neu.get("name") or "")
            weg = str(neu.get("datum_weg") or "")
            z["modell_fehler"] += not felder
        nachher = ab.datum_nachtrag(felder, gespeichert, [(t, "") for t in gelesen.texte], weg,
                                    ab.dokumentart(felder) == "abrechnung")[0]
        zaehle_("datum_entscheidung", bool(felder) and str(nachher.get("datum") or "") == wahr_datum)
    if "absender" in entschieden:
        zaehle_("absender_im_text", _absender_im_text(wahr["absender"], "\n".join(gelesen.texte)))
    c.update(z)


def _abgleich(liste: list[dict[str, Any]], orte: tuple[str, str, str], struktur: list[str],
              yaml_regeln: list[tuple[str, str, str]], heute: Any, texte: ak.Texte, dokumente: set[str]) -> list[str]:
    """Dieselben Zahlen wie `korrekturen --probe` ueber die Testset-Dokumente aus der Referenzmenge `REFERENZ`."""
    referenz = adl.referenzmenge(liste, REFERENZ)
    if referenz is None:
        return ["referenzmenge_fehlt=1"]
    nur = dokumente & set(referenz)
    return [f"dokumente={len(nur)}",
            *ak.probe_zeilen(liste, orte, struktur, yaml_regeln, heute, texte=texte, nur=nur)]


# --- W-1r --------------------------------------------------------------------------------------------------------

def urteil_w1r(zahlen: dict[tuple[str, str], Counter], alt: str, neu: str) -> dict[str, bool]:
    """W-1r, vor der ersten Messung festgelegt: Wechsel von `alt` auf `neu` nur, wenn (a) im Lernteil
    `datum_kandidat + datum_regel + absender_im_text` zusammen um mindestens max(2, 3 % der Moeglichkeiten) hoeher
    liegt, (b) im zurueckgehaltenen Teil diese Summe nicht tiefer liegt, (c) keine der drei Zahlen im Lernteil um mehr
    als 1 tiefer liegt, (d) die Sekunden je Seite (Lernteil) hoechstens das 2,5-Fache sind. Ohne vollstaendige Messung
    beider (Fehler, nicht verfuegbar, ungleiche Moeglichkeiten, kein Dokument): kein Wechsel."""
    nein = dict.fromkeys(("wechsel", "a", "b", "c", "d"), False)
    paare = [(zahlen.get((alt, t)), zahlen.get((neu, t))) for t in TEILE]
    if any(a is None or n is None for a, n in paare) or not paare[0][0]["docs"] \
            or any(x["fehler"] or x["nicht_verfuegbar"] for p in paare for x in p) \
            or any(a[f"{k}_von"] != n[f"{k}_von"] for a, n in paare for k in W1R_ZAHLEN):
        return nein
    (al, nl), (az_, nz) = paare

    def summe(c: Counter) -> int:
        return sum(c[k] for k in W1R_ZAHLEN)

    moeglich = sum(al[f"{k}_von"] for k in W1R_ZAHLEN)
    je_alt, je_neu = (c["sekunden"] / c["seiten"] if c["seiten"] else 0.0 for c in (al, nl))
    aus = {"a": summe(nl) - summe(al) >= max(W1R_MINDESTENS, W1R_ANTEIL * moeglich),
           "b": summe(nz) >= summe(az_), "c": all(nl[k] >= al[k] - W1R_VERLUST for k in W1R_ZAHLEN),
           "d": je_neu <= W1R_LAUFZEIT * je_alt}
    return {"wechsel": all(aus.values()), **aus}


# --- Ausgabe -----------------------------------------------------------------------------------------------------

def _anteil(c: Counter, name: str) -> str:
    return f"{c[name]}/{c[f'{name}_von']}"


def _je(summe: float, n: int, stellen: int) -> str:
    return f"{summe / n:.{stellen}f}" if n else "-"


def zeilen(m: Messung) -> list[str]:
    """Die Bildschirmzeilen: nur Zahlen und feste Woerter, je Zeile ein Block, ggf. Leser, und ein Teil."""
    k = m.kopf
    aus = ["Testset: " + " ".join(f"{n}={k[n]}" for n in ("version", "dokumente", *TEILE, "ausgeschlossen_steuer",
                                                          "datei_fehlt", "ohne_felder",
                                                          *(f"markiert_steuerrelevant_{t}" for t in TEILE)))
           + f" stand={ae.codestand()}"]
    for (leser, teil), c in sorted(m.lesen.items()):
        aus.append(f"Lesen {leser} {teil}: " + " ".join(f"{n}={_anteil(c, n)}" for n in LESEGUETE)
                   + f" woerter_je_seite={_je(c['woerter'], c['seiten'], 0)}"
                   + f" konfidenz={_je(c['konfidenz_summe'], c['konfidenz_n'], 2)}"
                   + f" s_je_seite={_je(c['sekunden'], c['seiten'], 2)} "
                   + " ".join(f"{n}={c[n]}" for n in ("docs", "fehler", "nicht_verfuegbar", "modell_fehler")))
    if m.fehlerarten:
        aus.append("Lesen Fehlerarten: " + " ".join(f"{n}={v}" for n, v in sorted(m.fehlerarten.items())))
    for teil in TEILE:
        c = m.felder[teil]
        aus.append(f"Felder {teil}: " + " ".join(f"{n}={_anteil(c, n)}" for n in (*FELDER, "gesamt",
                                                                                   "davon_geaendert"))
                   + f" ergaenzt_wie_werkzeug={_anteil(c, 'ergaenzt')}")
    for teil in TEILE:
        c = m.name_bereinigt[teil]
        aus += [f"Name bereinigt {teil}: {r}={c[r, 'n']} wie_nutzer={c[r, 'wie_nutzer']} anders={c[r, 'anders']}"
                for r in lbk.BEREINIGUNG_REGELN]
    for teil in TEILE:
        aus.append(f"Datum Fehler {teil}: " + " ".join(f"{n}={m.datum[teil][n]}" for n in
                                                       (*DATUM_URSACHEN, "widerspruch_faelle",
                                                        *WIDERSPRUCH_AUSGANG)))
    for teil in TEILE:
        for klasse in sorted(kl for t, kl in m.zeitraum if t == teil):
            c = m.zeitraum[teil, klasse]
            vorne = f"Zeitraum {teil} {klasse}: art_wie_nutzer={_anteil(c, 'art')} " if klasse \
                else f"Zeitraum {teil}: "
            aus.append(vorne + " ".join(f"{n}={c[n]}" for n in
                                        (ZEITRAUM_ARTEN[0], *ZEITRAUM_VERLUST, *ZEITRAUM_ARTEN[1:])))
    aus += [f"Abgleich: {z}" for z in m.abgleich]
    if m.w1r is not None:
        aus.append("W-1r: " + " ".join(f"{n}={v}" for n, v in m.w1r.items()))
    return [*aus, HINWEIS]


def diagnose_zeilen(m: Messung) -> list[str]:
    """Die Zeilen aus 03-05x, nach denen aus `zeilen`: nur Zahlen und feste Woerter, je Teil."""
    def zahlen(c: Counter, namen: Iterable[str]) -> str:
        return " ".join(f"{n}={c[n]}" for n in namen)

    d = m.diagnose
    stufen = (*ZEITRAUM_STUFEN, *ZEITRAUM_ZUSATZ)
    aus: list[str] = []
    for teil in TEILE:
        aus.append(f"Zeitraum Stufe {teil}: " + zahlen(d["zeitraum_stufe"][teil], stufen))
        aus += [f"Zeitraum Stufe {schluessel}: " + zahlen(c, stufen)
                for schluessel, c in sorted(d["zeitraum_klasse"].items()) if schluessel.split()[0] == teil]
    aus += [f"Zeitraum Form {t}: " + zahlen(d["zeitraum_form"][t],
                                            (f"{s}_{f}" for s in ("nutzer", "vorschlag") for f in ZEITRAUM_FORMEN))
            for t in TEILE]
    aus += [f"Datum Klassen {t}: " + zahlen(d["datum_klassen"][t], DATUM_KLASSEN) for t in TEILE]
    aus += [f"Widerspruch {t}: " + zahlen(d["widerspruch"][t], WIDERSPRUCH_ZAHLEN) + " "
            + " ".join(f"variante_{v}={_anteil(d['widerspruch'][t], f'variante_{v}')}" for v in WIDERSPRUCH_VARIANTEN)
            for t in TEILE]
    if fehler := d["fehler"]["alle"]:
        aus.append(f"Diagnose: fehler={fehler['fehler']} "
                   + " ".join(f"{n}={v}" for n, v in sorted(fehler.items()) if n != "fehler"))
    return aus


# --- Wechsel (03-05x, X-3) ---------------------------------------------------------------------------------------

def fruehere_messung(bereich: Path, version: int | None = None) -> dict[str, Any] | None:
    """Die juengste Messdatei mit Werten je Dokument (mit `version`: der Fassung); None ohne eine. Eine unlesbare
    oder aeltere Datei ohne diese Werte zaehlt nicht. Vor `schreibe_messung` aufrufen."""
    funde = []
    for datei in (Path(bereich) / ORDNER).glob("messung-v*.json"):
        if (m := re.fullmatch(r"messung-v(\d+)-(\d+)\.json", datei.name)) and version in (None, int(m[1])):
            funde.append((int(m[2]), datei))
    for _ns, datei in sorted(funde, reverse=True):
        try:
            daten = json.loads(datei.read_text(encoding="ascii"))
        except (OSError, ValueError):
            continue
        if isinstance(daten, dict) and daten.get("schema") == SCHEMA_MESSUNG \
                and isinstance(daten.get("je_dokument"), dict):
            return daten
    return None


def wechsel(alt: dict[str, dict[str, Any]], neu: dict[str, dict[str, Any]]) -> Counter:
    """(Teil, Feld, Wort) -> Zahl ueber die Werte je Dokument zweier Messungen. `nur_neu`: nur die neue Messung hat
    fuer das Dokument einen Wert. Dokumente, die nur in der alten vorkommen, zaehlen nicht; der Teil ist der neue."""
    z: Counter = Counter()
    for dokument, jetzt in neu.items():
        for feld in WECHSEL_FELDER:
            n = jetzt.get(f"{feld}_wie_nutzer")
            if n is None:
                continue
            a = (alt.get(dokument) or {}).get(f"{feld}_wie_nutzer")
            if a is None:
                wort = "nur_neu"
            elif a == n:
                wort = "beide_richtig" if n else "beide_falsch"
            else:
                wort = "gewonnen" if n else "verloren"
            z[jetzt["teil"], feld, wort] += 1
    return z


def wechsel_zeilen(frueher: dict[str, Any] | None, m: Messung, gegen: int | None) -> list[str]:
    if frueher is None:
        return ["Wechsel: keine_fruehere=1" + ("" if gegen is None else f" gegen={int(gegen)}")]
    z = wechsel(frueher["je_dokument"], m.je_dokument)
    stand = str(frueher.get("codestand") or "")
    stand = stand if re.fullmatch(r"[0-9a-f]+", stand) else "-"
    return [f"Wechsel Grundlage: version={int(frueher.get('version') or 0)} codestand={stand}",
            *(f"Wechsel {t} {f}: " + " ".join(f"{w}={z[t, f, w]}" for w in WECHSEL_ZAHLEN)
              for t in TEILE for f in WECHSEL_FELDER)]


def schreibe_messung(bereich: Path, m: Messung, version: int, leser: list[Any]) -> Path:
    """`testset/messung-v<N>-<ns>.json` (0400): dieselben Zahlen, dazu Leser-Versionen, Codestand, Datum, Fassung."""
    daten = {"schema": SCHEMA_MESSUNG, "version": version, "datum": datetime.date.today().isoformat(),
             "codestand": ae.codestand(), "leser": {titel(x): x.version() for x in leser}, "kopf": m.kopf,
             "felder": m.felder, "lesen": {f"{a} {b}": c for (a, b), c in m.lesen.items()}, "datum_fehler": m.datum,
             "zeitraum": {f"{a} {b or 'alle'}": c for (a, b), c in m.zeitraum.items()}, "abgleich": m.abgleich,
             "fehlerarten": m.fehlerarten, "w1r": m.w1r, "diagnose": m.diagnose, "je_dokument": m.je_dokument,
             "name_bereinigt": {teil: {f"{r} {w}": n for (r, w), n in c.items()}
                                for teil, c in m.name_bereinigt.items()}}
    datei = _ordner(bereich) / f"messung-v{version}-{time.time_ns()}.json"
    _schreibe_fest(datei, json.dumps(daten, ensure_ascii=True, sort_keys=True, indent=1).encode("ascii"))
    return datei


# --- Befehl ------------------------------------------------------------------------------------------------------

class _Umgebung(NamedTuple):
    wurzel: Path
    bereich: Path
    umzug_roh: Path
    umzug: Path
    orte: tuple[str, str, str]


def _umgebung(wurzel: Path | str, basis: Path, umzug: Path) -> _Umgebung:
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    orte = tuple(_nfc(o) for o in ab.sonderorte(umzug))
    umzug_ = um._arbeit(umzug)
    um.binde_umzug(umzug_, wurzel)
    return _Umgebung(wurzel, bereich, Path(umzug), umzug_, orte)


@contextlib.contextmanager
def _gesperrt(u: _Umgebung) -> Iterator[None]:
    """Nie neben einem Durchlauf oder `pruefen-ui`."""
    sperre = u.bereich / adl.SPERRE
    if not sperre.is_dir():
        af.lege_arbeitsordner_an(sperre)
    with auf._nur_ein_lauf(sperre):
        yield


def _einlesen(u: _Umgebung, basis: Path) -> None:
    """Wie `referenz`: Abgleich, Inventar, Nutzer-Finder-Korrekturen lernen."""
    ae.nachtragen(u.bereich, u.umzug, u.wurzel)
    um.inventar(u.wurzel, u.umzug)
    ae.nachtragen(u.bereich, u.umzug, u.wurzel)
    al.lerne(u.wurzel, u.bereich, Path(basis).parent / lbk.BENANNT, sonderorte=ab.sonderorte(u.umzug_roh))
    ae.nachtragen(u.bereich, u.umzug, u.wurzel)


def _datei(u: _Umgebung, sicht: ae.Sicht, dokument: str) -> Path | None:
    """Die aktuelle Datei, sofern sie da und nicht nur online ist (ein Platzhalter wird nie gelesen)."""
    x = are.aktuell(sicht, dokument)
    if x is None or not x.get("pfad"):
        return None
    pfad = u.wurzel / x["pfad"]
    try:
        st = os.lstat(pfad)
    except OSError:
        return None
    return pfad if stat.S_ISREG(st.st_mode) and not um.ist_platzhalter(st) else None


def _texte(u: _Umgebung, liste: list[dict[str, Any]], sicht: ae.Sicht) -> ak.Texte:
    """`ak.texte_aus`, aber nie ein Platzhalter und nie ein Abbruch durch eine unlesbare Datei."""
    gespeichert = ak.texte_aus(u.wurzel, u.bereich, liste)

    def texte(sha: str, dokument: str) -> list[tuple[str, str]] | None:
        if _datei(u, sicht, dokument) is None:
            return None
        try:
            return gespeichert(sha, dokument)
        except Exception:  # noqa: BLE001 - eine unlesbare Datei hat keinen Text
            return None

    return texte


def _merkmale(u: _Umgebung, liste: list[dict[str, Any]], dokumente: list[str],
              melde: Callable[[str], None]) -> dict[str, dict[str, str]]:
    """`merkmale_je_dokument` mit den echten Lesern der Datei (nur lesen, nie ein Platzhalter)."""
    sicht = ae.Sicht(liste)
    gelesen: Counter = Counter()

    def analyse(dokument: str) -> dict[str, Any] | None:
        gelesen["n"] += 1
        if gelesen["n"] % 100 == 0:
            melde(f"Merkmale: gelesen={gelesen['n']} von={len(dokumente)}")
        pfad = _datei(u, sicht, dokument)
        if pfad is None or pfad.suffix.lower() != ".pdf":
            return None
        try:
            return av.analysiere(pfad)
        except Exception:  # noqa: BLE001 - nie den Text der Ausnahme weitergeben
            return None

    return merkmale_je_dokument(liste, u.orte, dokumente, _texte(u, liste, sicht), analyse)


def _kandidaten(u: _Umgebung, liste: list[dict[str, Any]], bekannt: set[str]) -> tuple[list[str], int]:
    """(Kandidaten, davon nur online ausgelassen): ohne Wahrheit, Steuer, Nacharbeit, Archiv, Ausnahme, feste
    Sammlung und Duplikat (auch bytegleich zu einem bekannten oder frueher gezaehlten); nur PDF."""
    archiv, steuer, unklar = u.orte
    sicht = ae.Sicht(liste)
    tax = steuer_dokumente(liste, steuer, sicht)
    fest = ab.Fest(u.wurzel)
    inhalte = {x["sha256"] for d in bekannt if (x := are.aktuell(sicht, d))}
    aus, online = [], 0
    for dokument in sorted(sicht.dokumente(), key=lambda d: _nfc((are.aktuell(sicht, d) or {}).get("pfad"))):
        x = are.aktuell(sicht, dokument)
        if dokument in bekannt or dokument in tax or x is None or x["konflikt"] \
                or sicht.status(dokument)[0] in ("duplikat", "ausgenommen"):
            continue
        pfad = _nfc(x["pfad"])
        if pfad.split("/", 1)[0] in (unklar, archiv) or not pfad.lower().endswith(".pdf") or fest.unter(pfad):
            continue
        if _datei(u, sicht, dokument) is None:
            online += 1
        elif x["sha256"] not in inhalte:
            inhalte.add(x["sha256"])
            aus.append(dokument)
    return aus, online


def _auswaehlen(u: _Umgebung, basis: Path, neu: bool, melde: Callable[[str], None]) -> Auswahl:
    liste = ae.lies(u.bereich)[0]
    if any(e["art"] == "referenzmenge" and e["daten"].get("name") == TESTSET_AUSWAHL for e in liste) \
            and (not neu or _fassungen(liste)):
        raise Abbruch("Auswahl besteht schon (--neu nur, solange keine Fassung testset-v1 besteht).")
    _einlesen(u, basis)
    liste = ae.lies(u.bereich)[0]
    wahr, zaehler = wahrheit_aus(liste, u.orte)
    wahre = [z["dokument"] for z in wahr]
    nachfrage = ergaenzte_ordner(liste, u.orte)
    kandidaten, online = _kandidaten(u, liste, {*wahre, *nachfrage})
    je = _merkmale(u, liste, [*kandidaten, *wahre], melde)
    salz = secrets.token_hex(16)
    a = auswahl({d: je[d] for d in kandidaten}, [je[d] for d in wahre], salz)
    sicht = ae.Sicht(liste)               # ohne gespeicherte Felder misst `messen` nur die Leser (nicht den Stand)
    a.zahlen.update({"nachfrage": len(nachfrage), "nur_online": online, **zaehler,
                     "ohne_felder": sum(not sicht.felder(d) for d in a.vorschlag)})
    ordner = _ordner(u.bereich)
    roh = json.dumps({"schema": SCHEMA_AUSWAHL, "salz": salz, "vorschlag": a.vorschlag, "nachfrage": nachfrage},
                     ensure_ascii=True).encode("ascii")
    _schreibe_fest(ordner / f"auswahl-{time.time_ns()}.json", roh)
    with ae.Schreiber(u.bereich, u.bereich.name, ORDNER) as s:       # Zusatzdokumente zuerst (Entscheid 4)
        s.schreibe("referenzmenge", {"name": TESTSET_AUSWAHL, "dokumente": [*a.vorschlag, *nachfrage],
                                     "nachfrage": nachfrage, "durchlauf": None})
    return a


def _messen(u: _Umgebung, version: int | None, tessdata: Path | None, modell: bool,
            melde: Callable[[str], None], gegen: int | None = None) -> list[str]:
    liste = ae.lies(u.bereich)[0]
    kopf, fassung = lade_fassung(u.bereich, liste, version)
    sicht = ae.Sicht(liste)
    leser = leser_liste(tessdata)
    m = messe(u.bereich, liste, u.orte, ab.struktur_namen(u.umzug_roh), ab.lade_regeln(u.umzug_roh), fassung, leser,
              _texte(u, liste, sicht), lambda d: _datei(u, sicht, d), modell=modell, melde=melde)
    m.kopf["version"] = kopf["version"]
    frueher = fruehere_messung(u.bereich, gegen)                   # vor dem Schreiben der neuen
    schreibe_messung(u.bereich, m, kopf["version"], leser)
    return [*zeilen(m), *diagnose_zeilen(m), *wechsel_zeilen(frueher, m, gegen)]


def testset(wurzel: Path | str, basis: Path, umzug: Path, befehl: str, neu: bool = False,
            tessdata: Path | None = None, version: int | None = None, modell: bool = False,
            melde: Callable[[str], None] = print, gegen: int | None = None) -> None:
    """Die Befehle `testset auswahl|einfrieren|messen`. Unter der Wurzel aendert sich nichts; am Bildschirm nur
    Zahlen."""
    u = _umgebung(wurzel, basis, umzug)
    with _gesperrt(u):
        if befehl == "messen":
            ae.nachtragen(u.bereich, u.umzug, u.wurzel)
            aus = _messen(u, version, tessdata, modell, melde, gegen)
        elif befehl == "auswahl":
            aus = auswahl_zeilen(_auswaehlen(u, basis, neu, melde))
        else:
            _einlesen(u, basis)
            liste = ae.lies(u.bereich)[0]
            aus = einfrier_zeilen(einfrieren(u.bereich, liste, u.orte, lambda d: _merkmale(u, liste, d, melde)))
        for zeile in aus:
            melde(zeile)
        ae.nachtragen(u.bereich, u.umzug, u.wurzel)
