"""Duplikate in der Ablage (Plan 03-02d, Review D Befunde 6, 7, 8, 15, 16; seit 03-05o automatisch nach den Feldern).

Drei Stufen (03-CONTEXT.md «Duplikate», 03-SOLL 4 Stufe 3), jede nachvollziehbar mit Verweis auf das behaltene
Exemplar:

1. Bytegleich (sha256): `durchlauf` Stufe `duplikate` legt die zweite Kopie ins Archiv (`doppelt/`); hier nur auf der
   Doppelten-Seite gezeigt.
2. Inhaltsgleich (anderer Scan desselben Papiers, 2026-11-29: «Von der gleichen Firma am gleichen Datum ein
   identisches Dokument ist zu 100% ein Duplikat»): `inhaltsgleich_nach_feldern` nach den Feldern — gleiche
   Absender-ID (05n), gleiches gueltiges Dokumentdatum, gleiche Dokumentklasse ohne abweichenden Betreff, gleiche
   Person, gleiche Seitenzahl, Text ab `GLEICH_AB`; Gegenbeweise Betraege, Nummern, Empfaenger, Version
   (`VERSION_WOERTER`). Seitenbild und Lesefehler in Namen zaehlen nicht mehr (Scan-Abweichungen). Die Stufe
   `duplikate_inhalt` des Durchlaufs legt die zweite Kopie ohne Bestaetigung lokal nach `<bereich>/doppelt-lokal/`
   (`lokal_ordner`), 30 Tage holbar, danach entfernt sie `aufraeumen` endgueltig (Ausnahme von «nie geloescht»).
   Kein Duplikat: Rechnung/Mahnung, korrigierte Fassung, gleiche Praemie fuer zwei Personen. Seit 2026-12-01
   («ich will nicht selber entscheiden und es soll die beste Version behalten und verbessern») bleibt je Gruppe die
   beste Fassung (`beste`, `_rang`), Nutzer-Bestaetigungen gehen im Durchlauf auf sie ueber; zurueckgeholte Dokumente
   schuetzen ihre Gruppe (das einzige ausdrueckliche «kein Duplikat»). Text je Seite (`seiten_aehnlichkeit`, die
   Seitenfolge zaehlt nicht), schwache Lesung ueber Enthaltensein (`enthalten`), ein falsch gelesenes Vorkommen einer
   wiederholten Zahl ist kein Gegenbeweis (`zahl_varianten`).
3. Aehnlich, aber nicht sicher: beide bleiben; Paar auf der Seite und Ereignis `beziehung` aehnlich.

Gruppen sind Cliquen (Befund 7): jedes Paar der Gruppe ist gleich, keine Vereinigung ueber Ketten. Das behaltene
Exemplar ist das vollstaendigere und bildreichere vor dem mit besserer Wortqualitaet; ist eines in einem Punkt der
Vollstaendigkeit oder Bildinformation besser und das andere in einem anderen, bleiben beide (Befund 15).

Merkmale ohne Klartext: Signatur (`SIGNATUR_WERTE` MinHash-Werte ueber gefaltete Zeichen-Fuenfergruppen,
`hashlib.blake2b` mit festem Schluessel), Betraege, Nummern, Empfaenger, Absender, Datum nur als Hashes normalisierter
Werte, Empfaenger aus dem Text OCR-ausgeglichen (`namen`), gefundene Versionswoerter, Seitenbilder als 16x16
Blockmittel, Bildinformation aus den eingebetteten Bildern ohne Rendern, Zahlen (Seiten, Woerter, Urteil, Abstand).
Sie stehen als Ereignis `merkmal` mit Eingabe-Revision im Protokoll und werden nur neu berechnet, wenn eine Eingabe
neuer ist.

`doppelte WURZEL` ist nur noch Bericht (`doppelte.html`, Zahlen, keine Bewegung, kein Vorschlag); der Schalter
`doppelte_archivieren` und der Weg ins Archiv (Befund 8) sind durch den Entscheid vom 2026-11-29 ueberholt.
Bildschirm nur Zahlen.
"""

from __future__ import annotations

import datetime
import difflib
import hashlib
import html
import os
import re
import time
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PIL import Image, ImageFilter

import ablage_anwenden as aa
import ablage_entscheidung as en
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_umzug as um
import lokal_aufbereiten as auf
import lokal_benennen_kopien as lbk
from dok_namer import sender_key

MERKMAL_FASSUNG = 3                  # 2 (03-05o): `version`, `namen`; 3 (2026-12-01): je Seite, Zahlvarianten
SIGNATUR_WERTE = 128
SEITEN_WERTE = 64                    # MinHash-Werte je Seite (Fassung 3)
# Logik der Stufe `duplikate_inhalt` (Revision im Durchlauf): 2 = beste Fassung statt Schutz bestaetigter Namen,
# Vergleich je Seite, Lesefehler in einer Ziffer, schwache Lesung (2026-12-01).
LOGIK_DUPLIKATE = 2
SCHINDEL = 5                         # Zeichen je Gruppe (gefaltet, ohne Leerzeichen: fehlende Leerzeichen erklaert)
TEXT_MAX = 20000                     # Zeichen fuer die Signatur (Laufzeit in reinem Python)
BAND_ZEILEN = 2                      # MinHash-Baender zu 2 Werten: ein Paar ab AEHNLICH_AB wird praktisch sicher
                                     # gefunden (1 - (1 - 0.5**2)**64 > 0.999999)
# Gemessen an den erfundenen Paaren in tests/test_ablage_doppelte.py (2026-11-26): Doppelscans mit 5-8 % Lesefehlern
# im Fliesstext 0.87-1.00 Aehnlichkeit; Gegenbeispiele mit fast gleichem Text ebenso hoch (0.91-0.96, darum Zahlen,
# Empfaenger und Bild); unverwandte Dokumente unter 0.05. An echten Doppelscans noch nicht gemessen.
GLEICH_AB = 0.70
AEHNLICH_AB = 0.50
# Groesste Abweichung eines Blockmittels (0-255), gemessen ebenda: Doppelscans mit Rauschen und Versatz 1, eine
# Unterschrift 34, ein Stempel 35. Echte Scans (Drehung, Massstab) liegen hoeher: vor dem Schalter an Proben messen.
BLOCK_AB = 12
BLOCK = 16
_SCHLUESSEL = b"dok-namer-doppelte-v1"
_P = (1 << 61) - 1
_PARAMETER = [(int.from_bytes(hashlib.blake2b(f"a{i}".encode(), key=_SCHLUESSEL, digest_size=8).digest()) % _P | 1,
               int.from_bytes(hashlib.blake2b(f"b{i}".encode(), key=_SCHLUESSEL, digest_size=8).digest()) % _P)
              for i in range(SIGNATUR_WERTE)]
VERWECHSLUNG = str.maketrans({"O": "0", "o": "0", "D": "0", "l": "1", "I": "1", "|": "1", "i": "1", "S": "5",
                              "s": "5", "B": "8", "Z": "2", "z": "2"})
URTEIL_RANG = {"sauber": 3, "brauchbar": 2, "schlecht": 1}
FARBRAUM_RANG = {"/DeviceRGB": 3, "/ICCBased": 3, "/Indexed": 3, "/DeviceCMYK": 3, "/CalRGB": 3,
                 "/DeviceGray": 2, "/CalGray": 2}


# --- Merkmale ------------------------------------------------------------------------------------------------------

def _hash(wert: str) -> str:
    return hashlib.blake2b(wert.encode("utf-8"), key=_SCHLUESSEL, digest_size=8).hexdigest()


def _falte(text: str) -> str:
    zerlegt = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in zerlegt if c.isalnum() and c.isascii())


def _schindeln(text: str) -> set[str]:
    gefaltet = _falte(text[:TEXT_MAX])
    return {s for s in (gefaltet[i:i + SCHINDEL] for i in range(max(1, len(gefaltet) - SCHINDEL + 1))) if s}


def signatur(text: str, anzahl: int = SIGNATUR_WERTE) -> list[int]:
    werte = [int.from_bytes(hashlib.blake2b(s.encode(), key=_SCHLUESSEL, digest_size=8).digest())
             for s in _schindeln(text)]
    if not werte:
        return [_P] * anzahl
    return [min((a * h + b) % _P for h in werte) for a, b in _PARAMETER[:anzahl]]


_TOKEN = re.compile(r"[A-Za-z0-9|][A-Za-z0-9|.,'’/-]*[A-Za-z0-9|]")
_BETRAG = re.compile(r"^\d{1,3}(?:['’]?\d{3})*[.,]\d{2}$|^\d+[.,]\d{2}$")
_EMPFAENGER = re.compile(r"\b(?:Frau|Herrn?|Familie)\s+(\S+)\s+(\S+)")


def _zahlwerte(text: str) -> tuple[set[str], set[str]]:
    """(Betraege, Nummern) als normalisierte Ziffernfolgen (nur intern, nie gespeichert)."""
    betraege, nummern = set(), set()
    for token in _TOKEN.findall(text):
        if sum(c.isdigit() for c in token) < 2:
            continue
        zahl = token.translate(VERWECHSLUNG)
        ziffern = sum(c.isdigit() for c in zahl)
        if ziffern / max(1, sum(c.isalnum() for c in zahl)) < 0.6:
            continue
        if _BETRAG.match(zahl):
            ganz, _, rappen = re.sub(r"['’]", "", zahl).replace(",", ".").rpartition(".")
            betraege.add(f"{int(ganz)}.{rappen}")
        elif ziffern >= 4:
            nummern.add(re.sub(r"\D", "", zahl))
    return betraege, nummern


def zahlen(text: str) -> tuple[list[str], list[str]]:
    """(Betraege, Nummern) als Hashes; Verwechslungen beim Lesen werden vorher zurueckgefuehrt."""
    betraege, nummern = _zahlwerte(text)
    return sorted(_hash(b) for b in betraege), sorted(_hash(n) for n in nummern)


def _varianten(wert: str) -> list[str]:
    """Hashes der Formen mit einer verdeckten Ziffer (Lesefehler in einer Ziffer, 2026-12-01)."""
    return sorted({_hash(f"v{wert[:i]}?{wert[i + 1:]}") for i, c in enumerate(wert) if c.isdigit()})


def zahl_varianten(text: str) -> dict[str, dict[str, list[str]]]:
    """{betraege|nummern: {Hash der Zahl: Hashes ihrer Varianten}}, ohne Klartext."""
    betraege, nummern = _zahlwerte(text)
    return {"betraege": {_hash(b): _varianten(b) for b in sorted(betraege)},
            "nummern": {_hash(n): _varianten(n) for n in sorted(nummern)}}


_SEITE_NR = re.compile(r"\b(?:seite|page|s\.)\s*(\d{1,3})\b|\b(\d{1,3})\s*/\s*\d{1,3}\b", re.IGNORECASE)


def seitennummern(texte: list[str]) -> int:
    """1, wenn die gelesenen Seitennummern («Seite n», «n/8») steigen; -1, wenn sie fallen; 0 ohne Aussage."""
    nummern = []
    for t in texte:
        treffer = _SEITE_NR.search(t[:400]) or _SEITE_NR.search(t[-400:])
        if treffer:
            nummern.append(int(treffer.group(1) or treffer.group(2)))
    if len(nummern) < 2:
        return 0
    return 1 if all(a < b for a, b in zip(nummern, nummern[1:], strict=False)) else -1


def empfaenger(text: str, felder: dict[str, Any]) -> list[str]:
    namen = {_falte(f"{a} {b}") for a, b in _EMPFAENGER.findall(text)}
    if felder.get("person"):
        namen.add(_falte(str(felder["person"])))
    return sorted(_hash(n) for n in namen if n)


def blockmittel(bild: Image.Image) -> list[int]:
    """16x16 Mittel des auf den Inhaltsrahmen (Tinte ohne vereinzelte Punkte) zugeschnittenen Graubilds."""
    grau = bild.convert("L")
    tinte = grau.point(lambda v: 255 if v < 128 else 0).filter(ImageFilter.MedianFilter(3))
    rahmen = tinte.getbbox()
    if rahmen:
        grau = grau.crop(rahmen)
    return list(grau.resize((BLOCK, BLOCK), Image.Resampling.BOX).getdata())


def bildinfo(pdf: Path) -> list[tuple[int, int]]:
    """Je Seite (Farbraum-Rang, Pixel) des groessten eingebetteten Bilds, ohne Rendern; leer, wenn unlesbar."""
    try:
        from pypdf import PdfReader
        seiten = []
        for seite in PdfReader(str(pdf)).pages:
            bester = (0, 0)
            xobj = (seite.get("/Resources") or {}).get("/XObject") or {}
            for name in xobj:
                o = xobj[name].get_object()
                if o.get("/Subtype") != "/Image":
                    continue
                raum = o.get("/ColorSpace")
                raum = raum[0] if isinstance(raum, list) else raum
                rang = FARBRAUM_RANG.get(str(raum), 1 if int(o.get("/BitsPerComponent", 8)) == 1 else 2)
                bester = max(bester, (rang, int(o.get("/Width", 0)) * int(o.get("/Height", 0))))
            seiten.append(bester)
        return seiten
    except Exception:  # noqa: BLE001 - ohne Bildinformation gilt der Punkt als gleich
        return []


# Woerter einer anderen Fassung (03-05o O-1): steht eines in genau einem der beiden Texte, ist es kein Duplikat.
VERSION_WOERTER = ("korrigiert", "korrektur", "ersetzt", "berichtigt", "neue fassung", "storno", "annulliert")


def _woertlich(text: str) -> str:
    """Gefaltet wie `_falte`, aber mit Leerzeichen zwischen den Woertern (fuer Wortanfaenge)."""
    zerlegt = unicodedata.normalize("NFKD", text.casefold())
    return " ".join("".join(c if c.isalnum() and c.isascii() else " " for c in zerlegt).split())


def version_woerter(text: str) -> list[str]:
    """Die Woerter aus `VERSION_WOERTER`, mit denen ein Wort des Texts beginnt (korrigierte, Korrektur, …)."""
    gefaltet = f" {_woertlich(text)}"
    return sorted(w for w in VERSION_WOERTER if f" {w}" in gefaltet)


def namen(text: str) -> list[str]:
    """Empfaenger aus dem Text (ohne Feld Person) als Hashes der OCR-ausgeglichenen Form (03-05o: ein Lesefehler
    O/Q, rn/m, l/1 im Namen ist kein Gegenbeweis)."""
    formen = set()
    for a, b in _EMPFAENGER.findall(text):
        form = en.ocr_schluessel([_falte(a), _falte(b)]).replace("q", "o")
        if form:
            formen.add(form)
    return sorted(_hash(n) for n in formen)


def merkmale_aus(texte: list[str], bilder: list[Image.Image | None], felder: dict[str, Any],
                 info: dict[str, Any], bilder_info: list[tuple[int, int]]) -> dict[str, Any]:
    """Merkmale eines Inhalts aus Seitentexten, Seitenbildern, Feldern der Benennung und Stand (ohne Klartext)."""
    text = "\n".join(texte)
    betraege, nummern = zahlen(text)
    absender = sender_key(str(felder.get("absender") or ""))
    datum = re.sub(r"\D", "", str(felder.get("datum") or ""))
    zeitraum = str(felder.get("zeitraum") or "").strip()
    return {
        "fassung": MERKMAL_FASSUNG, "signatur": signatur(text), "betraege": betraege, "nummern": nummern,
        "empfaenger": empfaenger(text, felder), "absender": _hash(absender) if absender else "",
        "zeit": _hash(datum) if len(datum) == 8 else (_hash(zeitraum) if zeitraum else ""),
        "bilder": [blockmittel(b) if b is not None else None for b in bilder],
        "bildinfo": [list(b) for b in bilder_info], "seiten": int(info.get("seiten_gesamt") or len(texte)),
        "leer": int(info.get("leer") or 0), "defekt": bool(info.get("defekt")), "woerter": len(text.split()),
        "urteil": str(info.get("urteil") or ""), "abstand": float(info.get("abstand") or 0.0),
        "version": version_woerter(text), "namen": namen(text),
        "seiten_signaturen": [signatur(t, SEITEN_WERTE) for t in texte],
        "seiten_schindeln": [len(_schindeln(t)) for t in texte],
        "zahl_varianten": zahl_varianten(text), "seitennummern": seitennummern(texte)}


# --- Vergleich -----------------------------------------------------------------------------------------------------

def aehnlichkeit(a: dict[str, Any], b: dict[str, Any]) -> float:
    return sum(x == y for x, y in zip(a["signatur"], b["signatur"], strict=True)) / SIGNATUR_WERTE


def bildabstand(a: dict[str, Any], b: dict[str, Any]) -> int:
    """Groesste Abweichung eines Blockmittels ueber alle Seiten; 255, wenn ein Bild fehlt oder die Zahl abweicht."""
    if len(a["bilder"]) != len(b["bilder"]) or not a["bilder"]:
        return 255
    groesste = 0
    for x, y in zip(a["bilder"], b["bilder"], strict=True):
        if x is None or y is None:
            return 255
        groesste = max(groesste, max(abs(p - q) for p, q in zip(x, y, strict=True)))
    return groesste


def blockschluessel(m: dict[str, Any]) -> tuple[str, str, int] | None:
    return (m["absender"], m["zeit"], m["seiten"]) if m["absender"] and m["zeit"] else None


def stufe(a: dict[str, Any], b: dict[str, Any]) -> tuple[int | None, list[str]]:
    """(2, []) inhaltsgleich; (3, Gruende) aehnlich; (None, []) nichts. Gruende sind feste Woerter."""
    sim = aehnlichkeit(a, b)
    im_block = blockschluessel(a) is not None and blockschluessel(a) == blockschluessel(b)
    if sim < AEHNLICH_AB and not im_block:
        return None, []
    gruende = []
    if sim < GLEICH_AB:
        gruende.append("text")
    if a["seiten"] != b["seiten"]:
        gruende.append("seiten")
    if not a["zeit"] or a["zeit"] != b["zeit"]:
        gruende.append("datum")
    if not a["absender"] or a["absender"] != b["absender"]:
        gruende.append("absender")
    for feld, grund in (("betraege", "betrag"), ("nummern", "nummer"), ("empfaenger", "empfaenger")):
        if a[feld] != b[feld]:
            gruende.append(grund)
    if bildabstand(a, b) > BLOCK_AB:
        gruende.append("seitenbild")
    return (3, gruende) if gruende else (2, [])


def kandidaten(merkmale: dict[str, dict[str, Any]]) -> set[tuple[str, str]]:
    """Alle Paare je Block (Absender, Datum oder Zeitraum, Seiten), dazu MinHash-Baender ueber alle Inhalte."""
    paare: set[tuple[str, str]] = set()
    bloecke: dict[Any, list[str]] = defaultdict(list)
    baender: dict[Any, list[str]] = defaultdict(list)
    for k in sorted(merkmale):
        m = merkmale[k]
        if (s := blockschluessel(m)) is not None:
            bloecke[s].append(k)
        for i in range(0, SIGNATUR_WERTE, BAND_ZEILEN):
            baender[(i, tuple(m["signatur"][i:i + BAND_ZEILEN]))].append(k)
    for liste in [*bloecke.values(), *baender.values()]:
        for i, x in enumerate(liste):
            for y in liste[i + 1:]:
                paare.add((x, y) if x < y else (y, x))
    return paare


def cliquen(knoten: list[str], stufe_von: Callable[[str, str], int | None],
            rang: Callable[[str], Any]) -> tuple[list[list[str]], list[tuple[str, str]]]:
    """(Gruppen, Bruecken). Je freiem Knoten (bester zuerst) die freien aufnehmen, die mit ihm und jedem bisherigen
    Mitglied Stufe 2 haben. Bruecken: Stufe-2-Paare, die keine gemeinsame Gruppe haben (bleiben, Stufe 3).
    """
    ordnung = sorted(knoten, key=rang, reverse=True)
    frei = set(ordnung)
    gruppen: list[list[str]] = []
    for n in ordnung:
        if n not in frei:
            continue
        gruppe = [n]
        for m in ordnung:
            if m in frei and m not in gruppe and all(stufe_von(m, g) == 2 for g in gruppe):
                gruppe.append(m)
        if len(gruppe) > 1:
            gruppen.append(gruppe)
            frei -= set(gruppe)
    zusammen = {(x, y) for g in gruppen for x in g for y in g}
    bruecken = [(x, y) for i, x in enumerate(ordnung) for y in ordnung[i + 1:]
                if stufe_von(x, y) == 2 and (x, y) not in zusammen]
    return gruppen, bruecken


# --- Besseres Exemplar (Befund 15) ---------------------------------------------------------------------------------

def _bild(m: dict[str, Any]) -> tuple[int, float]:
    info = [tuple(b) for b in m.get("bildinfo") or []]
    if not info:
        return 0, 0.0
    return min(r for r, _ in info), sum(p for _, p in info) / len(info)


def _vorzeichen(x: float, y: float) -> int:
    return (x > y) - (x < y)


def _ort(pfad: str) -> int:
    """Rang des Orts (SOLL 7, 03-05g): Nacharbeit `98_Unklar/<grund>/` und alte Sonderordner (`_unsicher`,
    `_nicht-erkannt`, nur noch Altlast) am schlechtesten, der Auswahlordner `_neu-einlesen` dazwischen."""
    teile = pfad.split("/")
    if um.nfc(teile[0]).startswith("98_") or (len(teile) > 2 and teile[1] in ("_unsicher", "_nicht-erkannt")):
        return 0
    return 1 if len(teile) > 2 and teile[1] == "_neu-einlesen" else 2


def vergleich(a: dict[str, Any], b: dict[str, Any]) -> tuple[int, str]:
    """+1: a besser, -1: b besser, 0: gleich, mit Grund; ("widerspruechlich") als (0, "widerspruechlich")."""
    ma, mb = a["merkmal"], b["merkmal"]
    (fa, pa), (fb, pb) = _bild(ma), _bild(mb)
    pixel = 0
    if pa and pb and max(pa, pb) >= 1.1 * min(pa, pb):
        pixel = _vorzeichen(pa, pb)
    punkte = [("seiten", _vorzeichen(ma["seiten"], mb["seiten"])),
              ("leer", _vorzeichen(mb["leer"], ma["leer"])),
              ("defekt", _vorzeichen(mb["defekt"], ma["defekt"])),
              ("farbraum", _vorzeichen(fa, fb) if fa and fb else 0),
              ("pixel", pixel)]
    zeichen = {z for _, z in punkte if z}
    if len(zeichen) > 1:
        return 0, "widerspruechlich"
    if zeichen:
        return zeichen.pop(), next(g for g, z in punkte if z)
    for grund, z in (("wortqualitaet", _vorzeichen(URTEIL_RANG.get(ma["urteil"], 0), URTEIL_RANG.get(mb["urteil"], 0))),
                     ("abstand", _vorzeichen(ma["abstand"], mb["abstand"])),
                     ("ort", _vorzeichen(_ort(a["pfad"]), _ort(b["pfad"])))):
        if z:
            return z, grund
    va, vb = um._vorrang({"pfad": a["pfad"]}), um._vorrang({"pfad": b["pfad"]})
    return (1 if va < vb else -1 if vb < va else 0), "vorrang"


def besseres(*exemplare: dict[str, Any]) -> tuple[int | None, list[str]]:
    """Index des behaltenen Exemplars und Gruende; None mit «widerspruechlich», wenn eines nicht klar unterliegt."""
    bester = 0
    for i in range(1, len(exemplare)):
        z, grund = vergleich(exemplare[i], exemplare[bester])
        if grund == "widerspruechlich":
            return None, ["widerspruechlich"]
        if z > 0:
            bester = i
    gruende = []
    for i, x in enumerate(exemplare):
        if i == bester:
            continue
        z, grund = vergleich(exemplare[bester], x)
        if grund == "widerspruechlich" or z < 0:
            return None, ["widerspruechlich"]
        gruende.append(grund)
    return bester, gruende


def rangschluessel(x: dict[str, Any]) -> tuple:
    m = x["merkmal"]
    farbe, pixel = _bild(m)
    return (m["seiten"], -m["leer"], not m["defekt"], farbe, pixel, URTEIL_RANG.get(m["urteil"], 0), m["abstand"],
            _ort(x["pfad"]))


# --- Inhaltsgleich nach Feldern (03-05o) -------------------------------------------------------------------------

# Betreff zweier Lesungen desselben Papiers: Ziffern genau gleich, Buchstaben ab dieser Aehnlichkeit (difflib) gleich.
BETREFF_AB = 0.8
GRUENDE_INHALT = ("nicht_erkannt", "absender", "datum", "art", "klasse", "betreff", "person", "seiten", "text",
                  "betrag", "nummer", "empfaenger", "version")


def _ziffern(wert: Any) -> str:
    return re.sub(r"\D", "", str(wert or ""))


def betreff_gleich(a: Any, b: Any) -> bool:
    """Gleich, wenn einer fehlt; sonst gleiche Ziffernfolge und Buchstaben ab `BETREFF_AB` gleich (Lesefehler)."""
    fa, fb = _falte(str(a or "")), _falte(str(b or ""))
    if not fa or not fb:
        return True
    if _ziffern(fa) != _ziffern(fb):
        return False
    return difflib.SequenceMatcher(None, re.sub(r"\d", "", fa), re.sub(r"\d", "", fb)).ratio() >= BETREFF_AB


# Enthaltensein einer schwachen Lesung in der starken (2026-12-01, `-3` aus Lauf 3): Anteil der Fuenfergruppen
# der schwachen Seite, die in der zugeordneten starken Seite vorkommen, im Mittel ueber die Seiten.
ENTHALTEN_AB = 0.70
SCHWACH_ANTEIL = 0.4                 # schwach: Urteil «schlecht» oder weniger als 40 % der Woerter des anderen
PRUEFUNG_ZAHLEN = ("block_paare", "gleich", "gleich_schwach", "abgelehnt_text", "abgelehnt_betrag",
                   "abgelehnt_nummer", "abgelehnt_seiten", "abgelehnt_klasse", "abgelehnt_sonst", "schwach_bild_nah")
_KOLLISION = re.compile(r"^(.*-\d{8})-\d{1,2}(\.pdf)$", re.IGNORECASE)


def ohne_kollision(name: str) -> str:
    """Der Name ohne Kollisions-Suffix `-2`, `-3` … nach dem Briefdatum (wie `ablage_korrekturen.zerlege`)."""
    treffer = _KOLLISION.match(name)
    return f"{treffer.group(1)}{treffer.group(2)}" if treffer else name


def _seiten(m: dict[str, Any]) -> list[tuple[int, list[int], int]]:
    """(Index, Signatur, Fuenfergruppen) der Seiten mit Text; ohne Fassung 3 die ganze Signatur als eine Seite."""
    if "seiten_signaturen" not in m:
        return [(0, m["signatur"], 1)]
    return [(i, s, n) for i, (s, n) in enumerate(zip(m["seiten_signaturen"], m["seiten_schindeln"], strict=True)) if n]


def _jaccard(x: list[int], y: list[int]) -> float:
    return sum(p == q for p, q in zip(x, y, strict=True)) / max(1, len(x))


def seiten_aehnlichkeit(a: dict[str, Any], b: dict[str, Any]) -> tuple[float, dict[int, int]]:
    """(Mittel der Aehnlichkeit je Seite, Zuordnung Seite a → Seite b) nach gieriger bester Zuordnung: unabhaengig von
    der Seitenreihenfolge und ohne Abschneiden langer Sendungen. Nicht zugeordnete Seiten zaehlen 0."""
    sa, sb = _seiten(a), _seiten(b)
    if not sa or not sb:
        return 0.0, {}
    paare = sorted(((_jaccard(x, y), i, j) for i, x, _n in sa for j, y, _m in sb), key=lambda t: (-t[0], t[1], t[2]))
    zuordnung: dict[int, int] = {}
    belegt: set[int] = set()
    summe = 0.0
    for wert, i, j in paare:
        if i in zuordnung or j in belegt:
            continue
        zuordnung[i], summe = j, summe + wert
        belegt.add(j)
    return summe / max(len(sa), len(sb)), dict(sorted(zuordnung.items()))


def gleiche_folge(zuordnung: dict[int, int]) -> bool:
    """Liegen die zugeordneten Seiten in derselben Reihenfolge?"""
    ziele = [zuordnung[i] for i in sorted(zuordnung)]
    return all(x < y for x, y in zip(ziele, ziele[1:], strict=False))


def schwache_lesung(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Ist eine der beiden Lesungen schwach (Urteil schlecht, oder unter `SCHWACH_ANTEIL` der Woerter der anderen)?"""
    if "schlecht" in (a.get("urteil"), b.get("urteil")):
        return True
    wa, wb = int(a.get("woerter") or 0), int(b.get("woerter") or 0)
    return min(wa, wb) < SCHWACH_ANTEIL * max(wa, wb)


def _schwach_stark(a: dict[str, Any], b: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    ra = (URTEIL_RANG.get(str(a.get("urteil") or ""), 0), int(a.get("woerter") or 0))
    rb = (URTEIL_RANG.get(str(b.get("urteil") or ""), 0), int(b.get("woerter") or 0))
    return (a, b) if ra < rb else (b, a)


def enthalten(schwach: dict[str, Any], stark: dict[str, Any]) -> float:
    """Anteil der Fuenfergruppen der schwachen Lesung in der starken, je zugeordneter Seite geschaetzt aus MinHash und
    Gruppenzahl: C = J * (|A| + |B|) / ((1 + J) * |A|); Seiten ohne Partner zaehlen 0."""
    sa = {i: (s, n) for i, s, n in _seiten(schwach)}
    sb = {j: (s, n) for j, s, n in _seiten(stark)}
    if not sa or "seiten_signaturen" not in schwach or "seiten_signaturen" not in stark:
        return 0.0
    _sim, zuordnung = seiten_aehnlichkeit(schwach, stark)
    summe = 0.0
    for i, j in zuordnung.items():
        (x, na), (y, nb) = sa[i], sb[j]
        jac = _jaccard(x, y)
        summe += min(1.0, jac * (na + nb) / ((1 + jac) * na))
    return summe / len(sa)


def _ungleich(a: dict[str, list[str]], b: dict[str, list[str]], nur_a: bool = False) -> int:
    """Zahlen ohne Partner. Erklaert ist eine Zahl, die nur auf einer Seite steht und in einer Ziffer von einer Zahl
    abweicht, die in beiden Lesungen steht (ein Vorkommen einer wiederholten Nummer falsch gelesen). Eine einmalige
    Zahl mit anderem Wert bleibt Gegenbeweis: verschiedene Policen oder Rechnungen mit fortlaufenden Nummern sind
    keine Duplikate. `nur_a`: nur Zahlen von a zaehlen (die schwache Lesung muss in der starken enthalten sein)."""
    gemeinsam = set(a) & set(b)
    varianten = {v for k in gemeinsam for v in a[k]}

    def rest(x: dict[str, list[str]]) -> int:
        return sum(1 for k in x if k not in gemeinsam and not set(x[k]) & varianten)
    return rest(a) + (0 if nur_a else rest(b))


def _zahlen_gegenbeweis(ma: dict[str, Any], mb: dict[str, Any], schwach: bool) -> list[str]:
    gruende = []
    for feld, grund in (("betraege", "betrag"), ("nummern", "nummer")):
        if "zahl_varianten" not in ma or "zahl_varianten" not in mb:
            if ma[feld] and mb[feld] and ma[feld] != mb[feld]:
                gruende.append(grund)
            continue
        va, vb = ma["zahl_varianten"][feld], mb["zahl_varianten"][feld]
        if schwach:
            s, st = _schwach_stark(ma, mb)
            if _ungleich(s["zahl_varianten"][feld], st["zahl_varianten"][feld], nur_a=True):
                gruende.append(grund)
        elif va and vb and _ungleich(va, vb):
            gruende.append(grund)
    return gruende


def pruefe_paar(a: dict[str, Any], b: dict[str, Any],
                heute: datetime.date | None = None) -> tuple[bool, list[str], str]:
    """(Duplikat?, Gruende, Art) fuer zwei Dokumente (03-05o O-1, 2026-12-01). Ein Dokument: {merkmal, felder,
    absender_id, urteil}. Art «schwach», wenn eine Lesung schwach ist und die Gleichheit aus dem Enthaltensein kommt.

    Verlangt: beide nicht `nicht_erkannt`; gleiche Absender-ID (05n); gleiches gueltiges Dokumentdatum; gleiche nicht
    leere Dokumentklasse (`lbk.dokumentklasse`, ohne Klasse das letzte Wort der Art) und kein abweichender Betreff;
    gleiche Person (leer = leer); gleiche Seitenzahl; Text je Seite ab `GLEICH_AB` (beste Seitenzuordnung, die
    Reihenfolge zaehlt nicht), bei schwacher Lesung Enthaltensein ab `ENTHALTEN_AB`. Gegenbeweise: Betraege oder
    Nummern ohne Partner (ein Lesefehler in einer Ziffer ist erklaert; bei schwacher Lesung zaehlen nur Zahlen der
    schwachen, die in der starken fehlen), Empfaenger aus dem Text (beide nicht leer, keiner gemeinsam), ein Wort aus
    `VERSION_WOERTER` in genau einem Text. Seitenbild und Lesefehler in Namen zaehlen nicht (Scan-Abweichungen).
    Gruende sind feste Woerter aus `GRUENDE_INHALT`.
    """
    heute = heute or datetime.date.today()
    fa, fb = a.get("felder") or {}, b.get("felder") or {}
    ma, mb = a["merkmal"], b["merkmal"]
    gruende: list[str] = []
    if "nicht_erkannt" in (a.get("urteil"), b.get("urteil")):
        gruende.append("nicht_erkannt")
    if not a.get("absender_id") or a.get("absender_id") != b.get("absender_id"):
        gruende.append("absender")
    da, db = _ziffern(fa.get("datum")), _ziffern(fb.get("datum"))
    if not en.datum_gueltig(da, heute) or da != db:
        gruende.append("datum")
    ka, kb = (lbk.dokumentklasse(str(x.get("was_ist_es") or "")) for x in (fa, fb))
    if not ka or not kb:
        gruende.append("art")
    elif ka != kb:
        gruende.append("klasse")
    if not betreff_gleich(fa.get("titel"), fb.get("titel")):
        gruende.append("betreff")
    if _falte(str(fa.get("person") or "")) != _falte(str(fb.get("person") or "")):
        gruende.append("person")
    if ma["seiten"] != mb["seiten"]:
        gruende.append("seiten")
    sim = seiten_aehnlichkeit(ma, mb)[0] if "seiten_signaturen" in ma and "seiten_signaturen" in mb \
        else aehnlichkeit(ma, mb)
    schwach = False
    if sim < GLEICH_AB:
        if schwache_lesung(ma, mb) and enthalten(*_schwach_stark(ma, mb)) >= ENTHALTEN_AB:
            schwach = True
        else:
            gruende.append("text")
    gruende += _zahlen_gegenbeweis(ma, mb, schwach)
    if ma.get("namen") and mb.get("namen") and not set(ma["namen"]) & set(mb["namen"]):
        gruende.append("empfaenger")
    if set(ma.get("version") or []) != set(mb.get("version") or []):
        gruende.append("version")
    return not gruende, gruende, "schwach" if schwach and not gruende else ""


def inhaltsgleich_nach_feldern(a: dict[str, Any], b: dict[str, Any],
                               heute: datetime.date | None = None) -> tuple[bool, list[str]]:
    """(Duplikat?, Gruende) nach `pruefe_paar`."""
    ok, gruende, _art = pruefe_paar(a, b, heute)
    return ok, gruende


def bild_nah(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Nur gemessen (2026-12-01): liegen die Seitenbilder nach bester Zuordnung je Seite hoechstens `BLOCK_AB`
    auseinander? Entscheidet nichts."""
    xa, xb = a.get("bilder") or [], b.get("bilder") or []
    if not xa or len(xa) != len(xb) or any(x is None for x in [*xa, *xb]):
        return False
    return all(min(max(abs(p - q) for p, q in zip(x, y, strict=True)) for y in xb) <= BLOCK_AB for x in xa)


def _folgepunkte(gruppe: list[str], kandidaten: dict[str, dict[str, Any]]) -> dict[str, int]:
    """Je Mitglied: mit wie vielen anderen teilt es die Seitenreihenfolge (Mehrheit gewinnt)?"""
    punkte = dict.fromkeys(gruppe, 0)
    for i, x in enumerate(gruppe):
        for y in gruppe[i + 1:]:
            mx, my = kandidaten[x]["merkmal"], kandidaten[y]["merkmal"]
            if "seiten_signaturen" in mx and "seiten_signaturen" in my \
                    and gleiche_folge(seiten_aehnlichkeit(mx, my)[1]):
                punkte[x] += 1
                punkte[y] += 1
    return punkte


def _rang(x: dict[str, Any], folge: int) -> tuple:
    """Rangfolge «beste Fassung» (2026-12-01, Hauptsitzung: Lesegüte vor Bild): Vollstaendigkeit, Seitenfolge,
    Lesegüte der Lesegrundlage, Bild, Abstand, Ort, dann das aeltere."""
    m = x["merkmal"]
    farbe, pixel = _bild(m)
    return (m["seiten"], -m["leer"], not m["defekt"], folge, int(m.get("seitennummern") or 0),
            URTEIL_RANG.get(m["urteil"], 0), int(m.get("woerter") or 0), farbe, pixel, m["abstand"],
            _ort(x.get("pfad") or ""), -(x.get("alter") or 0))


def beste(exemplare: list[dict[str, Any]]) -> int:
    """Index der besten Fassung (total, ohne «widerspruechlich»); bei Gleichstand die erste."""
    namen = [str(i) for i in range(len(exemplare))]
    kand = dict(zip(namen, exemplare, strict=True))
    punkte = _folgepunkte(namen, kand)
    return max(range(len(exemplare)), key=lambda i: (_rang(exemplare[i], punkte[str(i)]), -i))


def pruefung_zeile(zahlen: Counter) -> str:
    return "Duplikate-Pruefung: " + " ".join(f"{k}={zahlen[k]}" for k in PRUEFUNG_ZAHLEN)


def inhaltsgleiche_gruppen(kandidaten: dict[str, dict[str, Any]], frei: set[str], zurueck: set[str],
                           heute: datetime.date | None = None
                           ) -> tuple[list[tuple[str, list[str], list[str]]], Counter]:
    """([(behalten, auszulagern, gruppe)], Zaehler) ueber Cliquen (Befund 7) inhaltsgleicher Dokumente.

    `kandidaten`: Dokument → {merkmal, felder, absender_id, urteil, pfad, alter}. Paare nur je Block (Absender-ID,
    Datum). `frei`: Dokumente, die ausgelagert werden duerfen (die Menge des Laufs). Schutz (2026-12-01): nur ein
    ausdrueckliches «kein Duplikat», heute das Zurueckholen eines ausgelagerten; eine solche Gruppe bleibt ganz
    (`geschuetzt`, `geschuetzt_dokumente`). Bestaetigte Namen schuetzen nicht mehr: je Gruppe bleibt die beste Fassung
    (`beste`), der Durchlauf uebertraegt Nutzer-Bestaetigungen auf sie. Zaehler der Pruefung: `PRUEFUNG_ZAHLEN`.
    """
    zahlen: Counter = Counter()
    bloecke: dict[tuple[str, str], list[str]] = defaultdict(list)
    for d in sorted(kandidaten):
        k = kandidaten[d]
        datum = _ziffern((k.get("felder") or {}).get("datum"))
        if k.get("absender_id") and len(datum) == 8:
            bloecke[(k["absender_id"], datum)].append(d)
    gleich: set[tuple[str, str]] = set()
    for liste in bloecke.values():
        if not set(liste) & frei:
            continue
        for i, x in enumerate(liste):
            for y in liste[i + 1:]:
                ok, gruende, art = pruefe_paar(kandidaten[x], kandidaten[y], heute)
                zahlen["block_paare"] += 1
                if ok:
                    gleich.add((x, y))
                    zahlen["gleich"] += 1
                    zahlen["gleich_schwach"] += art == "schwach"
                    continue
                erster = gruende[0]
                zahlen[f"abgelehnt_{erster}" if f"abgelehnt_{erster}" in PRUEFUNG_ZAHLEN else "abgelehnt_sonst"] += 1
                mx, my = kandidaten[x]["merkmal"], kandidaten[y]["merkmal"]
                if gruende == ["text"] and schwache_lesung(mx, my) and bild_nah(mx, my):
                    zahlen["schwach_bild_nah"] += 1
    zahlen["paare"] = len(gleich)

    def stufe_von(x: str, y: str) -> int | None:
        return 2 if (x, y) in gleich or (y, x) in gleich else None

    knoten = sorted({k for p in gleich for k in p})
    roh, _bruecken = cliquen(knoten, stufe_von, lambda d: rangschluessel(kandidaten[d]))
    ergebnis: list[tuple[str, list[str], list[str]]] = []
    for gruppe in roh:
        if not set(gruppe) & frei:
            continue
        if set(gruppe) & zurueck:
            zahlen["geschuetzt"] += 1
            zahlen["geschuetzt_dokumente"] += len(gruppe)
            ergebnis.append(("", [], gruppe))
            continue
        ordnung = sorted(gruppe, key=lambda d: (kandidaten[d].get("alter") or 0, d))
        punkte = _folgepunkte(ordnung, kandidaten)
        behalten = max(ordnung, key=lambda d: (_rang(kandidaten[d], punkte[d]), -ordnung.index(d)))
        ergebnis.append((behalten, [d for d in ordnung if d != behalten and d in frei], gruppe))
    return ergebnis, zahlen


def lokal_ordner(bereich: Path) -> Path:
    """`<bereich>/doppelt-lokal/` (O-2), angelegt nur ueber die zentrale Pruefung: nie in der Cloud, nie unter einer
    Wurzel."""
    ordner = Path(bereich) / aa.LOKAL
    if not ordner.is_dir():
        af.lege_arbeitsordner_an(ordner)
    return af.pruefe_arbeitsort(ordner)


def merkmale_fuer(wurzel: Path, bereich: Path, liste: list[dict[str, Any]], inhalte: dict[str, tuple[dict, str]],
                  schreiber: ae.Schreiber) -> dict[str, dict[str, Any]]:
    """sha256 → Merkmal (Fassung `MERKMAL_FASSUNG`); vorhandene gelten, solange keine Eingabe neuer ist.
    `inhalte`: sha256 → (Eintrag im Stand, Pfad)."""
    eingaben = _eingaben(liste)
    letzte: dict[str, dict[str, Any]] = {}
    for e in liste:
        if e["art"] == "merkmal" and e["daten"].get("fassung") == MERKMAL_FASSUNG and e["daten"].get("merkmal"):
            letzte[e["daten"]["sha256"]] = e["daten"]
    merkmale: dict[str, dict[str, Any]] = {}
    for sha, (eintrag, pfad) in sorted(inhalte.items()):
        ein = dict(eingaben.get(sha, {}))
        alt = letzte.get(sha)
        if alt is not None and alt.get("eingaben") == ein:
            merkmale[sha] = alt["merkmal"]
            continue
        m = _merkmal_rechnen(wurzel, bereich, sha, eintrag, pfad, {})
        schreiber.schreibe("merkmal", {"sha256": sha, "fassung": MERKMAL_FASSUNG, "merkmal": m, "eingaben": ein})
        merkmale[sha] = m
    return merkmale


def aufraeumen(wurzel: Path, bereich: Path, umzug_: Path, jetzt: int) -> Counter:
    """O-3: abgelaufene lokale Kopien endgueltig entfernen (die einzige Loeschung im Werkzeug, 2026-11-29).

    Je `ausgelagert` mit `bis_ns` < jetzt, nicht zurueckgeholt, nicht entfernt: nur wenn das behaltene Exemplar laut
    Sicht da ist, nicht im Konflikt, mit derselben sha256, und unveraendert an seinem Ort liegt, und die lokale Kopie
    noch ihre sha256 hat. Journalzeile `entferne_lokal` (fsync) vor dem Entfernen, Ordner-fsync, Ereignis
    `entfernt`. Sonst `angehalten`. Zaehler: entfernt, angehalten, holbar (danach noch lokal).
    """
    liste = ae.lies(bereich)[0]
    sicht = ae.Sicht(liste)
    zahlen: Counter = Counter({"entfernt": 0, "angehalten": 0, "holbar": 0})
    faellig = []
    aktiv = [x for x in sorted(sicht.x.values(), key=lambda x: x["exemplar"])
             if x.get("ausgelagert") and not x.get("zurueckgeholt") and not x.get("entfernt")]
    # Bytegleiche Kopien (O-4) teilen sich eine Datei: entfernt erst, wenn alle, die sie nennen, faellig sind.
    noch_holbar = {str(x["ausgelagert"].get("kopie")) for x in aktiv
                   if int(x["ausgelagert"].get("bis_ns") or 0) >= jetzt}
    for x in aktiv:
        a = x["ausgelagert"]
        if int(a.get("bis_ns") or 0) >= jetzt or str(a.get("kopie")) in noch_holbar:
            zahlen["holbar"] += 1
            continue
        b = sicht.x.get(str((a.get("behalten") or {}).get("exemplar")))
        try:
            da = b is not None and not b["fehlt"] and not b["konflikt"] \
                and b["sha256"] == a["behalten"].get("sha256") \
                and um._liegt_unveraendert(um._innen(wurzel, b["pfad"]), b["sha256"], b["groesse"], False)
        except um.Abgewiesen:
            da = False
        kopie = Path(bereich) / str(a.get("kopie"))
        if not da or not kopie.is_file() or kopie.is_symlink() or um.inhalt_sha(kopie, False) != a.get("sha256"):
            zahlen["angehalten"] += 1
            zahlen["holbar"] += kopie.is_file()
            continue
        faellig.append((x, a, kopie))
    if not faellig:
        return zahlen
    with auf._nur_ein_lauf(umzug_):
        journal = um.Journal(umzug_, "journal")
        try:
            journal.schreibe({"art": "kopf", "schema": um.SCHEMA_JOURNAL, "wurzel": str(wurzel),
                              "werkzeug": "aufraeumen-duplikate", "codestand": ae.codestand(),
                              "erstellt_ns": time.time_ns()})
            with ae.Schreiber(bereich, bereich.name, "aufraeumen") as s:
                for x, a, kopie in faellig:
                    journal.schreibe({"art": "entferne_lokal", "zeit": um._jetzt(), "kopie": a["kopie"],
                                      "sha256": a["sha256"], "exemplar": x["exemplar"], "grund": "duplikat_frist"})
                    if os.path.lexists(kopie):                 # eine geteilte Kopie nur einmal entfernen
                        os.unlink(kopie)
                        um._sync_ordner(kopie.parent)
                    journal.schreibe({"art": "erledigt", "zeit": um._jetzt(), "kopie": a["kopie"]})
                    s.schreibe("entfernt", {"dokument": a.get("dokument"), "exemplar": x["exemplar"],
                                            "sha256": a["sha256"], "kopie": a["kopie"], "grund": "duplikat_frist"})
                    zahlen["entfernt"] += 1
        finally:
            journal.schliesse()
    return zahlen


# --- Befehl --------------------------------------------------------------------------------------------------------

def felder_je_inhalt(liste: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """sha256 -> Felder des Dokuments (Ereignis `felder`, 03-05c) je aktuellem Exemplar; bei bytegleichen Exemplaren
    das erste nach Pfad mit Feldern. Ohne Ereignis keine Felder (dann das Datum nach Regel).
    """
    sicht = ae.Sicht(liste)
    felder: dict[str, dict[str, Any]] = {}
    for x in sorted(sicht.aktuelle(), key=lambda x: um.nfc(x["pfad"])):
        werte = sicht.felder(sicht.dokument(x["exemplar"]))
        if x["sha256"] and werte and x["sha256"] not in felder:
            felder[x["sha256"]] = werte
    return felder


def _felder_nach_regel(texte: list[str]) -> dict[str, Any]:
    import lokal_datum as ld
    try:
        zeitraum = ld.zeitraum_nach_regel(texte)
        return {"datum": ld.datum_nach_regel(texte), "zeitraum": str(zeitraum) if zeitraum else ""}
    except Exception:  # noqa: BLE001 - ohne Datum hoechstens Stufe 3
        return {}


def _eingaben(liste: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    """sha -> neueste Ereignis-ID je Eingabestufe (lesen bzw. nachbessern, bewerten, benennen)."""
    je: dict[str, dict[str, str]] = defaultdict(dict)
    for e in liste:
        if e["art"] == "stufe" and e["daten"].get("stufe") in ("lesen", "nachbessern", "bewerten", "benennen"):
            je[e["daten"]["sha256"]][e["daten"]["stufe"]] = e["id"]
    return je


def _merkmal_rechnen(wurzel: Path, bereich: Path, sha: str, eintrag: dict[str, Any], pfad: str,
                     felder: dict[str, Any] | None) -> dict[str, Any]:
    seiten = eintrag.get("seiten") or []
    texte = auf.lade_texte(bereich, sha, len(seiten))
    bilder: list[Image.Image | None] = []
    for s in seiten:
        datei = bereich / s["bild"] if s.get("bild") else None
        try:
            bilder.append(Image.open(datei) if datei and datei.is_file() else None)
        except OSError:
            bilder.append(None)
    leer = sum(1 for s in seiten if s.get("art") in ("leer", "unklar"))
    info = {"urteil": eintrag.get("urteil"), "abstand": eintrag.get("abstand"),
            "seiten_gesamt": eintrag.get("seiten_gesamt") or len(seiten), "leer": leer,
            "defekt": eintrag.get("gruppe") == "fehler"}
    return merkmale_aus(texte, bilder, felder if felder else _felder_nach_regel(texte), info,
                        bildinfo(wurzel / pfad))


SEITE_STIL = ("body{font:14px -apple-system,system-ui,sans-serif;margin:24px;color:#222}h2{margin-top:28px}"
              "table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:3px 8px;text-align:left}")


def doppelte(wurzel: Path | str, basis: Path, umzug: Path) -> tuple[None, Counter]:
    """Merkmale, Gruppen und `doppelte.html` (nur Bericht, 03-05o); unter der Wurzel entsteht nichts."""
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    archiv = um.lade_zuordnung(Path(umzug)).archiv if (Path(umzug) / "zuordnung.yaml").is_file() else um.ARCHIV
    umzug_ = um._arbeit(umzug)
    um.binde_umzug(umzug_, wurzel)
    um.inventar(wurzel, umzug_)
    ae.nachtragen(bereich, umzug_, wurzel)
    liste = ae.lies(bereich)[0]
    sicht = ae.Sicht(liste)
    zahlen: Counter = Counter()
    exemplare = [x for x in sicht.aktuelle() if x["sha256"] and not x["konflikt"]
                 and um.nfc(x["pfad"].split("/", 1)[0]) != um.nfc(archiv)]
    je_sha: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for x in sorted(exemplare, key=lambda x: um._vorrang({"pfad": x["pfad"]})):
        je_sha[x["sha256"]].append(x)
    with auf.arbeitsort(wurzel, bereich):
        dokumente = auf.lade_stand(wurzel)["dokumente"]
    felder = felder_je_inhalt(liste)
    eingaben = _eingaben(liste)
    letzte: dict[str, dict[str, Any]] = {}
    for e in liste:
        if e["art"] == "merkmal" and e["daten"].get("fassung") == MERKMAL_FASSUNG and e["daten"].get("merkmal"):
            letzte[e["daten"]["sha256"]] = e["daten"]
    merkmale: dict[str, dict[str, Any]] = {}
    with ae.Schreiber(bereich, bereich.name, "doppelte") as s:
        for sha, xs in sorted(je_sha.items()):
            eintrag = dokumente.get(sha)
            if not eintrag or eintrag.get("offen") or not eintrag.get("seiten"):
                zahlen["ohne_merkmal"] += 1
                continue
            ein = {k: v for k, v in eingaben.get(sha, {}).items()}
            alt = letzte.get(sha)
            if alt is not None and alt.get("eingaben") == ein:      # keine neuere Eingabe: Merkmal gilt
                merkmale[sha] = alt["merkmal"]
                continue
            m = _merkmal_rechnen(wurzel, bereich, sha, eintrag, xs[0]["pfad"], felder.get(sha))
            s.schreibe("merkmal", {"sha256": sha, "fassung": MERKMAL_FASSUNG, "merkmal": m, "eingaben": ein})
            merkmale[sha] = m
            zahlen["merkmal_neu"] += 1
        zahlen["inhalte"] = len(merkmale)

        vertreter = {sha: {"merkmal": merkmale[sha], "pfad": je_sha[sha][0]["pfad"]} for sha in merkmale}
        stufen: dict[tuple[str, str], tuple[int | None, list[str]]] = {}
        for x, y in kandidaten(merkmale):
            stufen[(x, y)] = stufe(merkmale[x], merkmale[y])

        def stufe_von(x: str, y: str) -> int | None:
            return (stufen.get((x, y)) or stufen.get((y, x)) or (None, []))[0]

        knoten = sorted({k for p, (st, _g) in stufen.items() if st == 2 for k in p})
        gruppen_roh, bruecken = cliquen(knoten, stufe_von, lambda k: rangschluessel(vertreter[k]))
        seite_gruppen: list[tuple[str, list[tuple[str, str, str]]]] = []
        paare3: list[tuple[str, str, list[str]]] = [(x, y, g) for (x, y), (st, g) in sorted(stufen.items())
                                                    if st == 3]
        paare3 += [(x, y, ["bruecke"]) for x, y in bruecken]
        for roh in gruppen_roh:
            behalten_i, _gruende = besseres(*(vertreter[k] for k in roh))
            if behalten_i is None:
                paare3 += [(roh[0], k, ["widerspruechlich"]) for k in roh[1:]]
                zahlen["widerspruechlich"] += 1
                continue
            behalten = roh[behalten_i]
            zeilen = [(x["pfad"], "bleibt" if k == behalten else "zweite Kopie", "")
                      for k in roh for x in je_sha[k]]
            seite_gruppen.append(("Stufe 2", zeilen))
            zahlen["gruppen_2"] += 1
            zahlen["zweite_kopien"] += sum(len(je_sha[k]) for k in roh if k != behalten)
        bekannt = {(e["daten"]["alt"].get("sha256"), e["daten"]["neu"].get("sha256")) for e in liste
                   if e["art"] == "beziehung" and e["daten"].get("art") == "aehnlich"}
        for x, y, g in paare3:
            if (x, y) not in bekannt and (y, x) not in bekannt:
                s.schreibe("beziehung", {"art": "aehnlich", "alt": {"sha256": x, "exemplar": None},
                                         "neu": {"sha256": y, "exemplar": None}, "gruende": g})
                bekannt.add((x, y))
        zahlen["paare_3"] = len(paare3)

    stufe1 = [("Stufe 1", [(x["pfad"], "bleibt" if i == 0 else "bytegleich", "") for i, x in enumerate(xs)])
              for xs in je_sha.values() if len(xs) > 1]
    zahlen["gruppen_1"] = len(stufe1)
    stufe1 += _stufe1_aus_journalen(umzug_, wurzel)
    seite = _seite(stufe1 + seite_gruppen, [(je_sha, x, y, g) for x, y, g in paare3])
    ziel = bereich / "doppelte.html"
    if ziel.is_file():
        verlauf = bereich / "verlauf"
        if not verlauf.is_dir():
            af.lege_arbeitsordner_an(verlauf)
        um.verschiebe_ohne_ueberschreiben(ziel, verlauf / f"doppelte-{time.time_ns()}.html")
    auf._schreibe(ziel, seite.encode("utf-8"))
    ae.nachtragen(bereich, umzug_, wurzel)
    return None, zahlen


def _stufe1_aus_journalen(umzug_: Path, wurzel: Path) -> list[tuple[str, list[tuple[str, str, str]]]]:
    """Bytegleiche, die der Umzug schon archiviert hat (Grund `doppelt`, Verweis `behalten`)."""
    je: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for _zeit, _datei, _kopf, zeilen in ae._journale(umzug_, str(wurzel)):
        for z in zeilen:
            if z.get("art") == "verschiebe" and z.get("grund") == "doppelt" and z.get("behalten"):
                je[z["behalten"]].append((z.get("alt", ""), "Archiv", "bytegleich"))
    return [("Stufe 1", [(behalten, "bleibt", ""), *zeilen]) for behalten, zeilen in sorted(je.items())]


def _seite(gruppen: list[tuple[str, list[tuple[str, str, str]]]], paare: list[tuple[Any, str, str, list[str]]]) -> str:
    e = html.escape
    teile = ["<!doctype html><html lang=\"de\"><head><meta charset=\"utf-8\">",
             "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">",
             f"<title>Doppelte</title><style>{SEITE_STIL}</style></head><body><h1>Doppelte</h1>",
             "<p>Nur Bericht: inhaltsgleiche Duplikate raeumt der Durchlauf lokal weg (30 Tage holbar).</p>"]
    for titel in ("Stufe 1", "Stufe 2"):
        liste = [z for t, z in gruppen if t == titel]
        teile.append(f"<h2>{titel} ({len(liste)} Gruppen)</h2>")
        for zeilen in liste:
            teile.append("<table><tr><th>Ordner</th><th>Name</th><th>Stufe</th><th>Ergebnis</th></tr>")
            for pfad, was, _grund in zeilen:
                ordner, _, name = pfad.rpartition("/")
                teile.append(f"<tr><td>{e(ordner.split('/', 1)[0])}</td><td>{e(name)}</td><td>{titel}</td>"
                             f"<td>{e(was)}</td></tr>")
            teile.append("</table>")
    teile.append(f"<h2>Stufe 3 ({len(paare)} Paare, beide bleiben)</h2><table><tr><th>Exemplar</th><th>Exemplar</th>"
                 "<th>Grund</th></tr>")
    for je_sha, x, y, gruende in paare:
        namen = [je_sha[k][0]["pfad"] if je_sha.get(k) else k[:12] for k in (x, y)]
        teile.append(f"<tr><td>{e(namen[0])}</td><td>{e(namen[1])}</td><td>{e(', '.join(gruende))}</td></tr>")
    teile.append("</table></body></html>")
    return "".join(teile)
