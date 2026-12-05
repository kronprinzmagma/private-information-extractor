"""Eine Entscheidung fuer Name und Ort jedes Dokuments (Plan 03-05d; 03-SOLL 5.1, 5.3 und 7 als Vorgabe).

Blattmodul: liest kein Dateisystem und importiert keine Ablage-Module, nur die Standardbibliothek, `dok_namer`
(`sanitize_filename`) und `lokal_datum` (Zeitraum lesen, ebenfalls ohne Dateisystem). Wer es aufruft, traegt die
Eingaben zusammen (`ablage_benennen.eingaben_aus_sicht`) und fuehrt das Ergebnis aus (eine Gruppe `ablegen` mit einem
Schritt `verschiebe` je Dokument, ueber `ablage_anwenden.anwenden`).

Name (5.3, 7): sicher → neuer Name; unsicher → neuer Name, Nacharbeit `unsicher`; nicht erkannt → alter Name,
Nacharbeit `nicht_erkannt`. Ein vom Nutzer bestaetigter Name bleibt.

Themenordner nach 03-SOLL 5.1, Quellen nach Gewicht:

1. Regel aus zuordnung.yaml: verbindlich, kein Modell-Veto; zwei Regeln mit verschiedenen Zielen → `widerspruch`.
   Ob eine Regel gilt, sagt `passt` (03-05h A-3: `match` exact, any, all, regex, fuzzy; optional `titel`).
2. Nutzer-Korrekturen an anderen Dokumenten gleichen Absenders und gleicher Art: eine Regel erst ab `KORREKTUR_MIN`
   gleichen ohne Gegenstimme; eine Gegenstimme → `widerspruch`. Nie «die juengste gewinnt».
3. Bestaetigte Dokumente gleichen Absenders und gleicher Art: mindestens `BESTAETIGT_MIN` im selben Ordner und
   Anteil mindestens `MEHRHEIT`.
4. Der Bestand ist nur Indiz: er entscheidet nie, auch nicht 1/1.
5. Sonst waehlt das lokale Modell (uebergebene Funktion) mit den Indizien aus 3 und 4 (Zahlen je Ordner). Waehlt es
   gegen eine klare Bestand-Mehrheit (mindestens `BESTAND_MIN` im selben Ordner, Anteil mindestens `MEHRHEIT`), ist
   das `widerspruch` (Entscheid F1, 2026-11-27). Keine Antwort → `ohne_modell`.

Steuer bestimmt den Ort nicht (SOLL 5.2): die Markierung `steuerrelevant` setzt `ablage_benennen.markiere_steuer`.
Steuer im engen Sinn (`steuer_eng`: Steuererklaerung, Veranlagung, Steuerrechnung, eSteuerauszug, Steueramt) wird
erkannt und nicht bewegt (03-05g N-4, Vorgabe bis Nutzer-Entscheid zum Steuerweg): der Ordner bleibt, `grund_ort`
`steuer_ruht`, keine Nacharbeit, ein unsicherer oder nicht erkannter Name bleibt der alte. Ohne Absender →
`ohne_absender`. Nacharbeit liegt zentral unter `<Unklar>/<grund>/<Name>` (SOLL 7), Gruende aus `NACHARBEIT_GRUENDE`.

Schutz je Feld (5.3): bestaetigter Name, Themenordner oder Ort bleibt, die anderen Felder werden trotzdem
entschieden; unter einem Ordner mit `.fest` aendert sich nichts.

Ort-Form (aus dem frueheren Einordnen verschoben, E-10/E-11): `<Themenordner>/<Absenderordner>/<Name>`; die Schreibweise
des Absenderordners ist die haeufigste unter den Dokumenten, ein vorhandener Ordner gleicher Schreibweise (ohne
Gross-/Kleinschreibung) gilt. Seit 03-05v keine Jahresordner mehr (Entscheid 2026-11-30, ausser im
Steuerordner); ein bestaetigter Ort mit Jahresteil gilt ohne ihn (`ohne_jahresordner`). Bestehende Jahresordner plant
`jahresordner_rueckbau` zum Aufloesen (rein, ohne Dateisystem).

Was der Kern nicht tut: Dateien lesen oder bewegen, Ereignisse schreiben, das Modell selbst fragen, Steuer markieren
(nur `steuer_eng` erkennen).
"""

from __future__ import annotations

import datetime
import difflib
import json
import posixpath
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

from dok_namer import SENDER_IGNORE_WORDS, _fold, sanitize_filename, sender_key
from lokal_datum import lese_zeitraum

MEHRHEIT = Fraction(2, 3)        # 2 von 3 genuegt (ein Ausreisser bei drei); 1:1 und 3:2 sind keine Mehrheit
# Jahreszahl als Ordnername (19xx, 20xx): nur noch der Steuerordner hat Jahresordner (03-05v).
JAHR = re.compile(r"(19|20)\d\d")
# Nutzer-Korrekturen werden fuer andere Dokumente zur Regel, sobald keine Gegenstimme da ist (B12, SOLL 5.1).
# Seit 03-05n (N-6, Grundsatz «selbst korrigieren»): eine aktive Korrektur ohne Gegenstimme genuegt.
KORREKTUR_MIN = 1
# Bestaetigte Dokumente gleichen Absenders und gleicher Art entscheiden ab zwei im selben Ordner (mit MEHRHEIT).
BESTAETIGT_MIN = 2
# Klare Bestand-Mehrheit als Gegenprobe des Modells: mindestens zwei im selben Ordner (mit MEHRHEIT); 1/1 nie.
BESTAND_MIN = 2
# Logikversion der Stufe «Name, Ort, Markierungen» (03-05e L-5): Teil der Revision im Durchlauf. Bei fachlicher
# Aenderung der Stufe erhoehen (05g, 05h); dann entscheidet der naechste Durchlauf neu, ohne die Felder neu zu holen.
LOGIK_ORT = 8                    # 2: Vereinheitlichung (03-05n); 3: Jahresordner je Firma, Datum zuerst (03-05p)
# 4: keine Jahresordner (03-05v); 5: Zeitraum und Datum im Namen, Datumsregeln nach Testset (03-05x);
# 6: Steuer-Markierung in der Stufe entscheidung, Steuer im engen Sinn ruht (03-05g);
# 7: Matcharten der Regeln, Ortsgrundlage je Dokument, Versuche der Nacharbeit, Namensbereinigung (03-05h)
# 8: Kollisions-Suffix nur, solange der Name belegt ist; behaltene Duplikate tragen ihn (2026-12-01)
NACHARBEIT_GRUENDE = ("unsicher", "nicht_erkannt", "widerspruch", "ohne_absender", "ohne_modell", "fehler")
GRUND_ORT = ("regel", "korrektur", "bestaetigt", "modell", "geschuetzt", "fest", "steuer_ruht")
# Steuer im engen Sinn (03-05g, gefaltet ab Wortanfang): Art oder Titel, bzw. ein Steueramt als Absender.
STEUER_ENG_ARTEN = tuple(_fold(w) for w in ("Steuererklärung", "Veranlagung", "Steuerrechnung", "eSteuerauszug",
                                            "Steuerauszug", "Steuerveranlagung"))
STEUER_ENG_ABSENDER = tuple(_fold(w) for w in ("Steueramt", "Steuerverwaltung", "Steuerbehörde",
                                               "Kantonale Steuer", "Gemeindesteuer", "Steuerkommission"))
SCHUTZ = ("name", "themenordner", "ort")      # Felder, die der Nutzer bestaetigen kann (5.3; Sammlung ueber `.fest`)
_UMLAUTE = (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue"), ("ß", "ss"))

# Matcharten einer Regel aus zuordnung.yaml (03-05h A-3, nach Paperless). Vorgabe `exact` wie bisher.
MATCHARTEN = ("exact", "any", "all", "regex", "fuzzy")
FUZZY_AB = 0.85                  # `fuzzy`: `difflib`-Ratio zwischen gefaltetem Muster und gefaltetem Text

Modellwahl = Callable[["Eingabe", dict[str, dict[str, int]]], "str | None"]


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", str(text))


class Muster(str):
    """Absender-Seite einer Regel mit Matchart oder `titel` (A-3).

    Eine Regel bleibt ein Tripel (Absender, Art, Ordner), wie `ablage_benennen.vorschlag` und die Selbstmessung es
    entpacken; eine Regel ohne `match` und `titel` traegt dort wie bisher den Absender-Schluessel als Text. Der Wert
    des Textes enthaelt Matchart, Muster und Titelmuster (stabil, Teil der Ortsgrundlage). `absender`: bei `exact`
    der Absender-Schluessel, sonst das Muster wie in der Datei.
    """

    absender: str
    match: str
    titel: str

    def __new__(cls, absender: str, match: str, titel: str) -> Muster:
        neu = super().__new__(cls, "\x1f".join(("regel", match, absender, titel)))
        neu.absender, neu.match, neu.titel = absender, match, titel
        return neu


def absendermuster(absender: str, match: str = "exact", titel: str = "") -> str:
    """Die Absender-Seite einer Regel: ohne Matchart und Titel der Schluessel (`sender_key`), sonst ein `Muster`."""
    if match == "exact":
        return Muster(sender_key(absender), match, titel) if titel else sender_key(absender)
    return Muster(absender, match, titel)


def _woerterliste(text: Any) -> list[str]:
    return re.findall(r"[a-z0-9]+", _fold(_nfc(str(text or ""))))


def muster_gueltig(match: str, muster: str) -> bool:
    """Ist das Muster fuer diese Matchart brauchbar? Beim Laden geprueft (A-3)."""
    if match not in MATCHARTEN or not str(muster).strip():
        return False
    if match == "regex":
        try:
            re.compile(muster)
        except re.error:
            return False
        return True
    return match == "exact" or bool(_woerterliste(muster))


def _vergleich(match: str, muster: str, text: Any) -> bool:
    """`match` gilt fuer das Muster auf den gefalteten Text (`dok_namer._fold`: klein, ohne Umlaut-Schreibweisen)."""
    woerter = _woerterliste(text)
    if not woerter:
        return False
    if match == "any":
        return bool(set(_woerterliste(muster)) & set(woerter))
    if match == "all":
        gesucht = set(_woerterliste(muster))
        return bool(gesucht) and gesucht <= set(woerter)
    gefaltet = " ".join(_fold(_nfc(str(text))).split())
    if match == "regex":
        return re.search(muster, gefaltet, re.IGNORECASE) is not None
    if match == "fuzzy":
        return difflib.SequenceMatcher(None, " ".join(_fold(_nfc(muster)).split()), gefaltet).ratio() >= FUZZY_AB
    return " ".join(_fold(_nfc(muster)).split()) == gefaltet


def passt(regel: tuple[str, str, str], felder: dict[str, Any], schluessel: tuple[str, str],
          kanonisch: str = "") -> bool:
    """Gilt die Regel (Absender, Art, Ordner) fuer ein Dokument? Rein, ohne Dateisystem (A-3).

    `schluessel` = (Absender, Art) des Dokuments wie `ablage_benennen.regelschluessel`, nach der Vereinheitlichung.
    Die Art der Regel ist «*» oder gefaltet gleich. `exact` (Vorgabe) vergleicht die Absender-Schluessel wie bisher;
    die uebrigen Matcharten pruefen den gelesenen und den kanonischen Absender (einer genuegt). Ein `titel`-Muster
    muss mit derselben Matchart zusaetzlich auf den Titel des Dokuments passen.
    """
    muster, art, _ordner = regel
    absender, dok_art = schluessel
    if art != "*" and not (dok_art and art == dok_art):
        return False
    if not isinstance(muster, Muster):
        return muster == absender
    if muster.match == "exact":
        if muster.absender != absender:
            return False
    elif not any(_vergleich(muster.match, muster.absender, text)
                 for text in (felder.get("absender"), kanonisch) if text):
        return False
    return not muster.titel or _vergleich(muster.match, muster.titel, felder.get("titel"))


def ortsgrundlage(e: Eingabe, regeln: Regeln) -> str:
    """Was die Quellen 1 bis 3 (SOLL 5.1) fuer dieses Dokument festlegen (A-5): die Regeln, die nach `passt` gelten,
    und die Korrekturen und bestaetigten Dokumente seines Schluessels. Der Bestand ist nur Indiz und fehlt."""
    passend = sorted([str(a), b, o] for a, b, o in regeln.regeln if passt((a, b, o), e.felder, e.schluessel,
                                                                          e.kanonisch))
    zaehler = [sorted((regeln_ or {}).get(e.schluessel, {}).items())
               for regeln_ in (regeln.korrekturen, regeln.bestaetigt)]
    return json.dumps([passend, *zaehler], ensure_ascii=True)


@dataclass
class Eingabe:
    """Ein Dokument fuer die Entscheidung. `pfad` ist der jetzige Pfad relativ zur Wurzel, `name` der vorgeschlagene
    Name ("" ohne), `urteil` sicher | unsicher | nicht_erkannt. `schluessel` = (Absender, Art) wie
    `ablage_benennen.regelschluessel`; `abrechnung`: das Jahr kommt zuerst aus dem Zeitraum. `bestaetigt`: Feld →
    vom Nutzer bestaetigter Wert, `korrigiert`: Felder, deren neueste Bestaetigung eine Korrektur ist. `bestandsort`:
    der Themenordner, in dem das Dokument zum Bestand zaehlt (None: zaehlt nicht). `kandidat`: wird entschieden
    (sonst nur Lernbasis fuer die anderen).
    """
    dokument: str
    pfad: str
    name: str
    urteil: str
    felder: dict[str, Any]
    bestaetigt: dict[str, str] = field(default_factory=dict)
    fest: bool = False
    schluessel: tuple[str, str] = ("", "")
    abrechnung: bool = False
    korrigiert: frozenset[str] = frozenset()
    bestandsort: str | None = None
    kandidat: bool = True
    kanonisch: str = ""                       # 03-05n: kanonischer Absender (SOLL 5.4), "" = wie im Feld
    absender_id: str = ""


@dataclass
class Regeln:
    """Regeln aus zuordnung.yaml und Zaehler je (Absender, Art): Korrekturen, bestaetigte Dokumente, Bestand; dazu der
    Bestand je Absender ueber alle Arten (nur Zahl im Modellauftrag).
    """
    regeln: list[tuple[str, str, str]] = field(default_factory=list)
    korrekturen: dict[tuple[str, str], Counter] = field(default_factory=dict)
    bestaetigt: dict[tuple[str, str], Counter] = field(default_factory=dict)
    bestand: dict[tuple[str, str], Counter] = field(default_factory=dict)
    absender: dict[str, Counter] = field(default_factory=dict)


@dataclass(frozen=True)
class Entscheidung:
    name: str
    themenordner: str | None
    absenderordner: str | None
    jahr: str | None
    soll: str
    grund_ort: str                   # Quelle des Themenordners (GRUND_ORT), "" bei Nacharbeit ohne Ort
    nacharbeit: str | None
    geschuetzt: frozenset[str] = frozenset()
    indizien: dict[str, dict[str, int]] = field(default_factory=dict)
    ohne_jahr: bool = False          # seit 03-05v immer False (wie `jahr` immer None); bleibt fuer die Leser


# --- Ort-Form (aus dem frueheren Einordnen verschoben) --------------------------------------------------------------

def absenderordner(absender: str) -> str:
    """Wie der Absender-Teil des Dateinamens (`lokal_probe.baue_name`): gesaeubert, ohne Endung."""
    wert = str(absender or "")
    for a, b in _UMLAUTE:
        wert = wert.replace(a, b)
    return sanitize_filename(wert).removesuffix(".pdf")


def _datum8(wert: Any) -> str:
    text = str(wert or "").strip()
    return text.replace("-", "") if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) else text


def datum_gueltig(wert: Any, tag: datetime.date) -> bool:
    """Acht Ziffern, ein existierender Kalendertag zwischen 1900 und heute."""
    wert = str(wert or "")
    if len(wert) != 8 or not wert.isdigit():
        return False
    try:
        datum = datetime.date(int(wert[:4]), int(wert[4:6]), int(wert[6:]))
    except ValueError:
        return False
    return datetime.date(1900, 1, 1) <= datum <= tag


def zeitraum_gueltig(wert: Any, tag: datetime.date) -> bool:
    zeitraum = lese_zeitraum(str(wert or ""))
    return bool(zeitraum) and zeitraum[0] <= zeitraum[1] and zeitraum[0][0] >= 1900 \
        and zeitraum[1] <= (tag.year, tag.month)


def jahr_von(felder: dict[str, Any], heute: datetime.date, abrechnung: bool = False) -> str | None:
    """Dokumentjahr (Anzeige, Testset; seit 03-05v kein Ordner mehr): bei Abrechnungen (gleiche Regel wie der Name)
    das Ende des Zeitraums, sonst das Datum (JJJJMMDD), jeweils das andere als Ersatz; gueltig 1900 bis heute, sonst
    None.
    """
    datum = _datum8(felder.get("datum"))
    aus_datum = datum[:4] if datum_gueltig(datum, heute) else None
    zeitraum = str(felder.get("zeitraum") or "")
    aus_zeitraum = str(lese_zeitraum(zeitraum)[1][0]) if zeitraum_gueltig(zeitraum, heute) else None
    if abrechnung:
        return aus_zeitraum or aus_datum
    return aus_datum or aus_zeitraum


def schreibweisen(eintraege: Iterable[tuple[str, Any]]) -> dict[str, str]:
    """Absender-Schluessel → haeufigste Ordnerform (bei Gleichstand die alphabetisch erste); Eintraege (Schluessel,
    Absender wie im Feld).
    """
    formen: dict[str, Counter] = defaultdict(Counter)
    for schluessel, absender in eintraege:            # die kanonische Form steht schon im Eintrag (05n)
        form = absenderordner(absender)
        if schluessel and form:
            formen[schluessel][form] += 1
    return {k: min(c.items(), key=lambda kv: (-kv[1], kv[0]))[0] for k, c in formen.items()}


def ordnerform(themenordner: str, form: str, vorhanden: dict[str, dict[str, str]]) -> str:
    """Die Schreibweise eines vorhandenen Unterordners (NFC, ohne Gross-/Kleinschreibung) gilt, sonst `form`."""
    return (vorhanden or {}).get(_nfc(themenordner), {}).get(_nfc(form).casefold(), form)


def ohne_jahresordner(ort: str, steuer: str) -> str:
    r"""Ein Ort ohne Jahresordner (03-05v): ein Pfadteil `(19|20)\d\d` auf der dritten Ebene ausserhalb des
    Steuerordners entfaellt (`<T>/<A>/<JJJJ>` → `<T>/<A>`, auch mit Dateiname dahinter); alles andere bleibt."""
    teile = _nfc(ort).split("/")
    if len(teile) > 2 and teile[0] != steuer and JAHR.fullmatch(teile[2]):
        teile = teile[:2] + teile[3:]
    return "/".join(teile)


def ort_form(ziele: dict[str, tuple[str, str, str, dict[str, Any], bool]],
             heute: datetime.date) -> dict[str, tuple[str, str | None, bool]]:
    """Kennung → (Soll-Pfad, Jahr, ohne_jahr) aus (Themenordner, Absenderordner, Name, Felder, Abrechnung).

    Seit 03-05v immer `<Themenordner>/<Absenderordner>/<Name>`, Jahr None, ohne_jahr False (keine Jahresordner,
    Entscheid 2026-11-30). `heute` und die Form der Rueckgabe bleiben fuer die Aufrufer.
    """
    del heute
    return {kennung: (f"{ordner}/{form}/{name}", None, False)
            for kennung, (ordner, form, name, _felder, _abrechnung) in ziele.items()}


@dataclass
class Rueckbau:
    """Plan des Rueckbaus (03-05v V-3): je aufzuloesendem Jahresordner (Ordner, [(alt, neu ohne Suffix)]) und die
    Zaehler (gefunden, bleibt_*, direkt, tiefer, steuer_unberuehrt, ausserhalb, leer)."""
    gruppen: list[tuple[str, list[tuple[str, str]]]] = field(default_factory=list)
    zaehler: Counter = field(default_factory=Counter)
    je_themenordner: Counter = field(default_factory=Counter)


RUECKBAU_ZAEHLER = ("gefunden", "bleibt_unterordner", "bleibt_fest", "bleibt_verknuepfung", "direkt", "tiefer",
                    "steuer_unberuehrt", "ausserhalb", "leer", "nur_online")


def jahresordner_rueckbau(pfade: Iterable[str], ordner: dict[str, str], orte: tuple[str, str, str],
                          ist_themenordner: Callable[[str], bool], fest: Callable[[str], bool],
                          themen: Iterable[str] | None = None, gesperrt: Iterable[str] = ()) -> Rueckbau:
    """Welche Jahresordner der Rueckbau aufloest (03-05v V-3), rein: kein Dateisystem, keine Ereignisse.

    `pfade`: Dateien der Wurzel (relativ, aus der Sicht), die bewegt werden duerfen; `ordner`: Ordner der Wurzel
    (relativ) → `ordner` | `verknuepfung`; `orte` = (Archiv, Steuer, Unklar); `ist_themenordner(name)`;
    `fest(rel_ordner)`: liegt der Ordner unter einer Sammlung (`.fest`)?; `themen`: nur diese Themenordner loesen auf
    (Entscheid der Hauptsitzung 2026-11-30: die Themenordner der Menge), die uebrigen zaehlen als `ausserhalb`;
    `gesperrt`: Dateien, die da sind, aber nicht bewegt werden duerfen (ohne Pruefsumme, z. B. nur online, nie
    gelesen): sie zaehlen als `nur_online` und bleiben samt Ordner liegen.

    Ein Jahresordner ist `<T>/<A>/<JJJJ>` (T Themenordner, A beginnt nicht mit `_` oder `.`). Aufgeloest wird er,
    wenn er keine Unterordner hat, nicht unter `.fest` liegt und keine Verknuepfung ist; jede Datei geht nach
    `<T>/<A>/<Name>` (das Suffix bei Kollision setzt der Aufrufer). Ohne Datei: `leer` (bleibt).
    Gezaehlt, nicht aufgeloest: `bleibt_unterordner`, `bleibt_fest`, `bleibt_verknuepfung`, `direkt` (`<T>/<JJJJ>`),
    `tiefer` (Jahr ab der vierten Ebene); `steuer_unberuehrt`: Jahresordner im Steuerordner (bleiben, wie sie sind).
    """
    _archiv, steuer, _unklar = orte
    steuer = _nfc(steuer)
    auswahl = None if themen is None else {_nfc(t) for t in themen}
    rb = Rueckbau(zaehler=Counter({k: 0 for k in RUECKBAU_ZAEHLER}))
    ordner = {_nfc(o).strip("/"): art for o, art in ordner.items()}
    dateien: dict[str, list[str]] = defaultdict(list)
    for pfad in pfade:
        pfad = _nfc(pfad)
        dateien[posixpath.dirname(pfad)].append(pfad)
    fix = Counter(posixpath.dirname(_nfc(p)) for p in gesperrt)
    alle = set(ordner) | set(dateien) | set(fix)
    for rel in sorted(alle):
        teile = rel.split("/")
        if not rel or not JAHR.fullmatch(teile[-1]):
            continue
        if teile[0] == steuer:
            rb.zaehler["steuer_unberuehrt"] += 1
            continue
        if not ist_themenordner(teile[0]):
            continue
        if len(teile) == 2:
            rb.zaehler["direkt"] += 1
            continue
        if len(teile) > 3:
            rb.zaehler["tiefer"] += 1
            continue
        if teile[1].startswith(("_", ".")):
            continue
        rb.zaehler["gefunden"] += 1
        rb.je_themenordner[teile[0]] += 1
        if auswahl is not None and teile[0] not in auswahl:
            rb.zaehler["ausserhalb"] += 1
        elif ordner.get(rel) == "verknuepfung":
            rb.zaehler["bleibt_verknuepfung"] += 1
        elif fest(rel):
            rb.zaehler["bleibt_fest"] += 1
        elif any(o.startswith(rel + "/") for o in alle):
            rb.zaehler["bleibt_unterordner"] += 1
        elif not dateien.get(rel):
            rb.zaehler["nur_online" if fix[rel] else "leer"] += fix[rel] or 1
        else:
            rb.zaehler["nur_online"] += fix[rel]
            ziel = "/".join(teile[:2])
            rb.gruppen.append((rel, [(alt, f"{ziel}/{posixpath.basename(alt)}") for alt in sorted(dateien[rel])]))
    return rb


def _wortanfang(text: str, woerter: tuple[str, ...]) -> bool:
    return any(w and re.search(r"(?<![a-z0-9])" + re.escape(w), text) for w in woerter)


def steuer_eng(felder: dict[str, Any]) -> bool:
    """Steuer im engen Sinn (SOLL 5.2): Steuererklaerung, Veranlagung(sverfuegung), Steuerrechnung, eSteuerauszug in
    Art oder Titel, oder ein Steueramt als Absender. Rein, ohne Modell."""
    art = _fold(f"{felder.get('was_ist_es') or ''} {felder.get('titel') or ''}")
    return _wortanfang(art, STEUER_ENG_ARTEN) or _wortanfang(_fold(str(felder.get("absender") or "")),
                                                             STEUER_ENG_ABSENDER)


def nacharbeit_ziel(unklar: str, grund: str, name: str) -> str:
    """`<Unklar>/<grund>/<Name>` (SOLL 7); der Grund kommt aus der festen Wortliste."""
    if grund not in NACHARBEIT_GRUENDE:
        raise ValueError(grund)
    return f"{unklar}/{grund}/{name}"


# --- Regeln und Quellen --------------------------------------------------------------------------------------------

def regeln_aus(eingaben: Iterable[Eingabe], yaml_regeln: Iterable[tuple[str, str, str]],
               erlaubt: Callable[[str], bool] | None = None) -> Regeln:
    """Regeln aus zuordnung.yaml und die Zaehler je (Absender, Art) aus allen Eingaben, Kandidaten eingeschlossen.

    Korrekturen und bestaetigte Dokumente zaehlen mit dem bestaetigten Themenordner (eine Korrektur ist auch eine
    Bestaetigung), der Bestand mit `bestandsort`. `erlaubt` filtert bestaetigte Themenordner (keine Nacharbeit,
    kein Archiv, kein alter Eingang); ohne Angabe zaehlt jeder. Ohne Absender oder Art zaehlt nichts (ausser beim
    Bestand je Absender).
    """
    r = Regeln(regeln=[(a, b, _nfc(o)) for a, b, o in yaml_regeln])
    for e in eingaben:
        absender, art = e.schluessel
        if not absender:
            continue
        if e.bestandsort:
            r.absender.setdefault(absender, Counter())[_nfc(e.bestandsort)] += 1
        if not art:
            continue
        if e.bestandsort:
            r.bestand.setdefault((absender, art), Counter())[_nfc(e.bestandsort)] += 1
        ordner = e.bestaetigt.get("themenordner")
        if ordner and (erlaubt is None or erlaubt(_nfc(ordner))):
            if "themenordner" in e.korrigiert:
                r.korrekturen.setdefault((absender, art), Counter())[_nfc(ordner)] += 1
            r.bestaetigt.setdefault((absender, art), Counter())[_nfc(ordner)] += 1
    return r


def _mehrheit(zaehler: Counter | None, minimum: int) -> str | None:
    """Der Ordner mit mindestens `minimum` Dokumenten und Anteil mindestens MEHRHEIT (exakt als Bruch), sonst None."""
    gesamt = sum((zaehler or {}).values())
    if not gesamt:
        return None
    ordner, n = min(zaehler.items(), key=lambda kv: (-kv[1], kv[0]))
    return ordner if n >= minimum and Fraction(n, gesamt) >= MEHRHEIT else None


def indizien_fuer(e: Eingabe, regeln: Regeln) -> dict[str, dict[str, int]]:
    """Je Ordner die Zahlen fuer den Modellauftrag: bestaetigte Dokumente und Bestand gleichen Absenders und gleicher
    Art, Bestand des Absenders ueber alle Arten. Nur Ordnernamen und Zahlen, nie Dateinamen.
    """
    absender, art = e.schluessel
    bestaetigt = regeln.bestaetigt.get((absender, art)) or Counter()
    bestand = regeln.bestand.get((absender, art)) or Counter()
    je_absender = regeln.absender.get(absender) or Counter()
    return {o: {"bestaetigt": bestaetigt[o], "bestand": bestand[o], "absender": je_absender[o]}
            for o in sorted(set(bestaetigt) | set(bestand) | set(je_absender))}


def kennzahlen(regeln: Regeln) -> Counter:
    """Zahl der entscheidenden Regeln je Quelle: Regeln aus zuordnung.yaml, Schluessel mit Korrektur-Regel (ohne
    Gegenstimme), mit entscheidenden bestaetigten Dokumenten, mit klarer Bestand-Mehrheit (nur Gegenprobe).
    """
    return Counter({
        "regel": len(regeln.regeln),
        "korrektur": sum(1 for c in regeln.korrekturen.values() if len(c) == 1 and sum(c.values()) >= KORREKTUR_MIN),
        "bestaetigt": sum(1 for c in regeln.bestaetigt.values() if _mehrheit(c, BESTAETIGT_MIN)),
        "bestand": sum(1 for c in regeln.bestand.values() if _mehrheit(c, BESTAND_MIN))})


def _themenordner(e: Eingabe, regeln: Regeln, modellwahl: Modellwahl,
                  indizien: dict[str, dict[str, int]]) -> tuple[str | None, str]:
    """(Themenordner | None, Quelle bzw. Nacharbeitsgrund) nach der Rangfolge aus 5.1."""
    absender, art = e.schluessel
    if not absender:
        return None, "ohne_absender"
    passend = {_nfc(o) for a, b, o in regeln.regeln if passt((a, b, o), e.felder, e.schluessel, e.kanonisch)}
    if len(passend) > 1:
        return None, "widerspruch"
    if passend:
        return next(iter(passend)), "regel"
    if art:
        korrekturen = regeln.korrekturen.get((absender, art)) or Counter()
        if len(korrekturen) > 1:
            return None, "widerspruch"           # Gegenstimme: melden, nie die juengste gewinnen lassen
        if korrekturen and sum(korrekturen.values()) >= KORREKTUR_MIN:
            return next(iter(korrekturen)), "korrektur"
        if ordner := _mehrheit(regeln.bestaetigt.get((absender, art)), BESTAETIGT_MIN):
            return ordner, "bestaetigt"
    wahl = modellwahl(e, indizien)
    if not wahl:
        return None, "ohne_modell"
    klar = _mehrheit(regeln.bestand.get((absender, art)), BESTAND_MIN) if art else None
    if klar and _nfc(wahl) != klar:
        return None, "widerspruch"               # F1: Modell gegen klare Bestand-Mehrheit → Nacharbeit
    return _nfc(wahl), "modell"


def entscheide_alle(eingaben: Iterable[Eingabe], regeln: Regeln, modellwahl: Modellwahl,
                    orte: tuple[str, str, str], vorhandene_ordner: dict[str, dict[str, str]] | None,
                    heute: datetime.date) -> dict[str, Entscheidung]:
    """Dokument → Entscheidung fuer alle Kandidaten; das Modell nur, wo keine hoeher gewichtete Quelle greift.

    `orte` = (Archiv, Steuerordner, Unklar); `vorhandene_ordner`: je Themenordner seine echten Unterordner (NFC ohne
    Gross-/Kleinschreibung → echter Name). Seit 03-05v ohne Jahresordner: ein bestaetigter Ort gilt ohne Jahresteil
    (`ohne_jahresordner`, ausser im Steuerordner).
    """
    _archiv, steuer, unklar = orte
    kandidaten = [e for e in eingaben if e.kandidat]
    schreibweise = schreibweisen((e.schluessel[0], e.kanonisch or e.felder.get("absender")) for e in kandidaten)
    erst: dict[str, dict[str, Any]] = {}
    ziele: dict[str, tuple[str, str, str, dict[str, Any], bool]] = {}
    for e in sorted(kandidaten, key=lambda e: (_nfc(e.pfad), e.dokument)):
        alter_name = posixpath.basename(e.pfad)
        if e.fest:                                   # Sammlung (`.fest`): nichts aendert sich
            erst[e.dokument] = {"name": alter_name, "themenordner": e.pfad.split("/", 1)[0] if "/" in e.pfad else None,
                                "grund_ort": "fest", "nacharbeit": None, "indizien": {}, "soll": e.pfad,
                                "geschuetzt": frozenset(SCHUTZ)}
            continue
        geschuetzt = frozenset(f for f in SCHUTZ if e.bestaetigt.get(f))
        nacharbeit = None
        if "name" in geschuetzt:                     # 5.3: Nutzer-Name bleibt, das Einordnen laeuft weiter
            name = e.bestaetigt["name"]
        elif e.urteil == "nicht_erkannt" or not e.name:
            name, nacharbeit = alter_name, "nicht_erkannt"
        elif e.urteil == "unsicher":
            name, nacharbeit = e.name, "unsicher"
        else:
            name = e.name
        indizien = indizien_fuer(e, regeln)
        erst[e.dokument] = {"name": name, "nacharbeit": nacharbeit, "indizien": indizien, "geschuetzt": geschuetzt}
        if "ort" in geschuetzt:                      # 5.3: bestaetigter Ort bleibt, der Name wird trotzdem vergeben
            ort = ohne_jahresordner(e.bestaetigt["ort"], _nfc(steuer))      # 03-05v: ohne Jahresteil
            erst[e.dokument] |= {"themenordner": ort.split("/", 1)[0], "grund_ort": "geschuetzt",
                                 "soll": f"{ort}/{name}"}
            continue
        if "themenordner" not in geschuetzt and steuer_eng(e.felder):
            # 03-05g N-4: erkennen, markieren, nicht bewegen; nie 98_Unklar wegen Steuer, nie 01_Steuern
            ordner_jetzt = posixpath.dirname(e.pfad)
            name = name if nacharbeit is None else alter_name
            erst[e.dokument] |= {"name": name, "nacharbeit": None, "grund_ort": "steuer_ruht",
                                 "themenordner": ordner_jetzt.split("/", 1)[0] if ordner_jetzt else None,
                                 "soll": f"{ordner_jetzt}/{name}" if ordner_jetzt else name}
            continue
        if "themenordner" in geschuetzt:
            ordner, grund = _nfc(e.bestaetigt["themenordner"]), "geschuetzt"
        else:
            ordner, grund = (None, "") if nacharbeit else _themenordner(e, regeln, modellwahl, indizien)
        if ordner is None and not nacharbeit:
            nacharbeit = grund
        form = schreibweise.get(e.schluessel[0]) if ordner else None
        if ordner and not form and grund == "geschuetzt":
            erst[e.dokument] |= {"themenordner": ordner, "grund_ort": grund, "soll": f"{ordner}/{name}"}
            continue
        if ordner and not form:
            ordner, grund, nacharbeit = None, "", "ohne_absender"
        erst[e.dokument] |= {"themenordner": ordner, "grund_ort": grund if ordner else "", "nacharbeit": nacharbeit}
        if ordner:
            form = ordnerform(ordner, form, vorhandene_ordner or {})
            erst[e.dokument]["absenderordner"] = form
            ziele[e.dokument] = (ordner, form, name, e.felder, e.abrechnung)
    orte_ = ort_form(ziele, heute)
    ergebnis: dict[str, Entscheidung] = {}
    for e in kandidaten:
        d = erst[e.dokument]
        if "soll" in d:
            soll, jahr, ohne_jahr = d["soll"], None, False
        elif e.dokument in orte_:
            soll, jahr, ohne_jahr = orte_[e.dokument]
        else:
            soll, jahr, ohne_jahr = nacharbeit_ziel(unklar, d["nacharbeit"], d["name"]), None, False
        ergebnis[e.dokument] = Entscheidung(d["name"], d["themenordner"], d.get("absenderordner"), jahr, soll,
                                            d["grund_ort"], d["nacharbeit"], d["geschuetzt"], d["indizien"],
                                            ohne_jahr)
    return ergebnis


# --- Vereinheitlichung (03-05n; SOLL 5.4 Absender, 5.5 Titel) --------------------------------------------------------
#
# Das Werkzeug vereinheitlicht selbst, ohne Liste an den Nutzer: Schreibweisen derselben Firma fallen auf eine kanonische
# Form, je Firma und Dokumentklasse gilt ein Titel. des Nutzers aktive Korrekturen (Ereignisse `alias`/`art_alias` mit
# `wie: nutzer`, geschrieben von `ablage_lernen`) gewinnen; zwei verschiedene aktive Ziele sind ein Widerspruch, dann gilt
# die automatische Form (nie «die juengste gewinnt»). Rein: kein Dateisystem, kein Modell, keine Ereignisse.

ZUSAETZE = frozenset({"versicherung", "versicherungen", "versicherungsgesellschaft", "gruppe", "holding",
                      "generalagentur", "agentur", "verwaltung", "services", "dienste"})
ORTSHINWEIS = frozenset({"generalagentur", "agentur"})        # das Wort danach ist ein Ort
# Typische OCR-Verwechslungen (gefaltet, klein): vor dem Vergleich auf eine Form gebracht. Nur Absender und Titel;
# Betraege, IBAN und Daten werden nie so verglichen. Die Textschicht im PDF bleibt, wie sie ist.
OCR_ERSATZ = (("rn", "m"), ("cl", "d"), ("0", "o"), ("1", "l"), ("i", "l"), ("|", "l"))
# Klassen (`lbk.dokumentklasse`) wiederkehrender Dokumente: nur fuer sie gilt je Firma ein Titel (SOLL 5.5, «jedes Jahr
# ein anderer Titel»): Rechnung samt ihren Abwandlungen (alle Werte von `lbk.ABWEICHEND`, per Test gesichert), dazu
# Abrechnung, Gutschrift, Auszug, Bescheinigung und Zahlungserinnerung. Alle anderen (Brief, Vertrag, Police, Offerte,
# unbekannte Arten ...) sind Einzelstuecke und behalten ihren Betreff.
WIEDERKEHREND = frozenset({"rechnung", "abrechnung", "gutschrift", "auszug", "bescheinigung", "zahlungserinnerung",
                           "mahnung", "storno", "proforma", "korrektur"})
OCR_AB = 0.9                     # unscharfer Abgleich einer gestoerten Form (difflib-Ratio), nur bei einem Treffer
MONATE = frozenset(_fold(m) for m in (
    "Januar", "Februar", "März", "Maerz", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
    "November", "Dezember", "Jan", "Feb", "Mar", "Apr", "Jun", "Jul", "Aug", "Sep", "Sept", "Okt", "Oct", "Nov",
    "Dez", "Dec"))
_VERDACHT = (re.compile(r"[A-Za-zÄÖÜäöü][0-9][A-Za-zÄÖÜäöü]|[0-9][A-Za-zÄÖÜäöü]{2}|[a-zäöü][IL][a-zäöü]"),
             re.compile(r"(?:^|[\s.·])\w{1,2}[.·]\w"))


def _woerter(text: Any) -> list[tuple[str, str]]:
    """(Original, gefaltet) je Wort; jedes Zeichen ausser Buchstaben und Ziffern trennt."""
    paare = ((t, re.sub(r"[^a-z0-9]", "", _fold(t))) for t in re.split(r"[\W_]+", _nfc(str(text or ""))))
    return [(t, f) for t, f in paare if f]


def _kern(absender: Any) -> list[tuple[str, str]]:
    woerter, kern, ort_folgt = _woerter(absender), [], False
    for roh, f in woerter:
        if ort_folgt:
            ort_folgt = False
            continue
        if f in ORTSHINWEIS:
            ort_folgt = True
            continue
        if f not in SENDER_IGNORE_WORDS and f not in ZUSAETZE:
            kern.append((roh, f))
    return kern or woerter


def firmenkern(absender: Any) -> tuple[str, ...]:
    """Gefaltete Woerter eines Absenders ohne Rechtsform (`SENDER_IGNORE_WORDS`), ohne `ZUSAETZE` und ohne den Ort
    nach «Generalagentur»/«Agentur». Besteht der Absender nur daraus, gilt er ganz."""
    return tuple(f for _r, f in _kern(absender))


def kern_anzeige(absender: Any) -> str:
    """Der Kern in der Schreibweise des Dokuments, Woerter mit Leerzeichen getrennt."""
    return " ".join(r for r, _f in _kern(absender))


def ocr_schluessel(woerter: Iterable[str]) -> str:
    form = "".join(woerter)
    for a, b in OCR_ERSATZ:
        form = form.replace(a, b)
    return form


def ocr_verdacht(text: Any) -> int:
    """Zahl der Stellen, die nach OCR-Stoerung aussehen (Ziffer im Wort, «I» im Kleinwort, «di.gi.tec»)."""
    return sum(len(m.findall(_nfc(str(text or "")))) for m in _VERDACHT)


def art_schluessel(art: Any, person: Any = "") -> str:
    """Gefaltete Art ohne Ziffern, Jahreszahlen, Monatsnamen und ohne die Woerter des Felds Person."""
    weg = {f for _r, f in _woerter(person)}
    return " ".join(f for _r, f in _woerter(art) if f not in weg and f not in MONATE and not re.search(r"\d", f))


def titel_anzeige(art: Any, person: Any = "") -> str:
    """Wie `art_schluessel`, in der Schreibweise des Dokuments."""
    weg = {f for _r, f in _woerter(person)}
    return " ".join(r for r, f in _woerter(art) if f not in weg and f not in MONATE and not re.search(r"\d", f))


@dataclass(frozen=True)
class Beleg:
    """Was die Vereinheitlichung von einem Dokument braucht: Absender und Art wie gelesen, Klasse, Person."""
    dokument: str
    absender: str
    art: str
    klasse: str
    person: str = ""


@dataclass
class Vereinheitlichung:
    """Schreibweise (`sender_key`) → (Absender-ID, kanonisch, wie); Titel exakt je (ID, Art-Schluessel) und je
    (ID, Klasse), je (Titel, wie). `zaehler`: mehrdeutig, ocr_mehrdeutig, alias_widerspruch, titel_widerspruch,
    titel_mehrdeutig."""
    absender: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    titel: dict[tuple[str, str], tuple[str, str]] = field(default_factory=dict)
    klassentitel: dict[tuple[str, str], tuple[str, str]] = field(default_factory=dict)
    zaehler: Counter = field(default_factory=Counter)
    # 03-05m: bisherige Absender-ID je Schreibweise (aus den gespeicherten Alias-Eintraegen), auch wenn die
    # Schreibweise in keinem Dokument mehr vorkommt; nur fuer `schluessel` (Regeln aus zuordnung.yaml)
    bekannt: dict[str, str] = field(default_factory=dict)

    def firma(self, absender: Any) -> tuple[str, str, str] | None:
        return self.absender.get(sender_key(str(absender or "")))

    def schluessel(self, schreibweise: str) -> str:
        """Regelschluessel eines Absender-Schluessels: der Schluessel der kanonischen Form. Eine Regel mit anderer
        Matchart als `exact` bleibt, wie sie ist (`passt` prueft auch den kanonischen Absender).

        03-05m (Befund F-4): kommt die Schreibweise der Regel in keinem Dokument mehr vor (das Modell schreibt nach
        Nutzer-Korrektur seine Form), gilt sie ueber ihre bisherige Absender-ID weiter fuer dieselbe Firma."""
        if isinstance(schreibweise, Muster):
            if schreibweise.match != "exact":
                return schreibweise
            return Muster(self.schluessel(schreibweise.absender), schreibweise.match, schreibweise.titel)
        f = self.absender.get(schreibweise)
        if f is None and (gid := self.bekannt.get(schreibweise)):
            f = next((w for w in self.absender.values() if w[0] == gid), None)
        return sender_key(f[1]) if f else schreibweise

    def titel_fuer(self, absender: Any, art: Any, klasse: str, person: Any = "") -> str | None:
        f = self.firma(absender)
        if f is None:
            return None
        if exakt := self.titel.get((f[0], art_schluessel(art, person))):
            return exakt[0]
        if klasse and (je_klasse := self.klassentitel.get((f[0], klasse))):
            return je_klasse[0]
        return None


def _auto_form(formen: Counter) -> str:
    """Eine Form: bleibt; sonst der kuerzeste Kern, unverdaechtig, in der haeufigsten Schreibweise."""
    if len(formen) == 1:
        return next(iter(formen))
    kandidaten: Counter = Counter()
    for form, n in formen.items():
        kandidaten[kern_anzeige(form)] += n
    return min(kandidaten.items(), key=lambda kv: (len(firmenkern(kv[0])), ocr_verdacht(kv[0]), -kv[1],
                                                   len(kv[0]), kv[0]))[0]


def vereinheitliche(belege: Iterable[Beleg], nutzer_alias: list[dict[str, Any]], nutzer_titel: list[dict[str, Any]],
                    ids: dict[str, str], neue_id: Callable[[], str]) -> Vereinheitlichung:
    """Die Tabellen aus allen Belegen (Umfang und Bestand) und des Nutzers aktiven Eintraegen; `ids`: bisherige
    Absender-ID je Schreibweise (stabil), `neue_id` fuer neue Firmen.

    Firmen: gleicher Kern nach OCR-Ausgleich; ein Kern, der Wortanfang genau einer anderen Firma ist (sonst Zaehler
    `mehrdeutig`); eine verdaechtige Form unscharf (Ratio ≥ `OCR_AB`) gegen genau eine andere Firma (sonst
    `ocr_mehrdeutig`). Titel nur fuer wiederkehrende Klassen (`WIEDERKEHREND`): Nutzer-Titel exakt je Art und, wenn
    eindeutig, auch fuer die ganze Klasse, sonst ab zwei Dokumenten je Firma und Klasse die haeufigste Art ohne
    Jahreszahlen und Monatsnamen (bei Gleichstand die kuerzeste). Einzelstuecke behalten ihren Betreff; Nutzer-Titel
    gilt dort nur am eigenen Dokument (ueber seinen bestaetigten Namen).
    """
    belege = list(belege)
    vh = Vereinheitlichung(bekannt=dict(ids))
    z = vh.zaehler
    roh: dict[str, Counter] = defaultdict(Counter)
    for b in belege:
        if s := sender_key(str(b.absender or "")):
            roh[s][_nfc(str(b.absender).strip())] += 1
    knoten = sorted(roh)
    kern = {s: firmenkern(min(roh[s].items(), key=lambda kv: (-kv[1], kv[0]))[0]) for s in knoten}
    worte = {s: tuple(ocr_schluessel([w]) for w in kern[s]) for s in knoten}
    ocr = {s: "".join(worte[s]) for s in knoten}
    eltern = {s: s for s in knoten}

    def wurzel(s: str) -> str:
        while eltern[s] != s:
            eltern[s] = eltern[eltern[s]]
            s = eltern[s]
        return s

    def vereine(a: str, b: str) -> None:
        ra, rb = wurzel(a), wurzel(b)
        if ra != rb:
            eltern[max(ra, rb)] = min(ra, rb)

    erste: dict[str, str] = {}
    for s in knoten:                                             # 1. gleicher Kern nach OCR-Ausgleich
        if ocr[s] in erste:
            vereine(s, erste[ocr[s]])
        else:
            erste[ocr[s]] = s
    for s in knoten:                                             # 2. Wortanfang genau einer anderen Firma
        n = len(worte[s])
        ziele = {wurzel(t) for t in knoten if len(worte[t]) > n and worte[t][:n] == worte[s]} - {wurzel(s)}
        if len(ziele) == 1:
            vereine(s, ziele.pop())
        elif ziele:
            z["mehrdeutig"] += 1
    for s in knoten:                                             # 3. gestoerte Form unscharf, nur eindeutig
        if not any(ocr_verdacht(f) for f in roh[s]):
            continue
        treffer = {wurzel(t) for t in knoten if wurzel(t) != wurzel(s)
                   and difflib.SequenceMatcher(None, ocr[s], ocr[t]).ratio() >= OCR_AB}
        if len(treffer) == 1:
            vereine(s, treffer.pop())
        elif treffer:
            z["ocr_mehrdeutig"] += 1
    nutzer_je: dict[str, dict[str, str]] = defaultdict(dict)        # Schreibweise → kanonisch → ID
    for n in nutzer_alias:
        if n.get("schreibweise") in eltern and n.get("kanonisch"):
            nutzer_je[n["schreibweise"]].setdefault(_nfc(n["kanonisch"]), str(n.get("absender_id") or ""))
    for ziele_ in nutzer_je.values():
        z["alias_widerspruch"] += len(ziele_) > 1
    gruppen: dict[str, list[str]] = defaultdict(list)
    for s in knoten:
        gruppen[wurzel(s)].append(s)
    for mitglieder in gruppen.values():
        ziele = {k: i for s in mitglieder if len(nutzer_je.get(s, {})) == 1 for k, i in nutzer_je[s].items()}
        if len(ziele) == 1:
            kanonisch, wie = next(iter(ziele)), "nutzer"
        else:
            z["alias_widerspruch"] += len(ziele) > 1
            formen: Counter = Counter()
            for s in mitglieder:
                formen.update(roh[s])
            kanonisch, wie = _auto_form(formen), "auto"
        bisher = sorted(i for i in ([ziele.get(kanonisch, "")] if wie == "nutzer" else []) if i) \
            or sorted(ids[s] for s in mitglieder if ids.get(s))
        gid = bisher[0] if bisher else neue_id()
        for s in mitglieder:
            vh.absender[s] = (gid, kanonisch, wie)
    exakt: dict[tuple[str, str], set[str]] = defaultdict(set)
    je_klasse: dict[tuple[str, str], set[str]] = defaultdict(set)
    for n in nutzer_titel:
        f = vh.absender.get(str(n.get("schreibweise") or ""))
        if f is None or not n.get("titel") or n.get("klasse") not in WIEDERKEHREND:
            continue                                  # Einzelstueck: Nutzer-Name bleibt nur am eigenen Dokument
        exakt[(f[0], str(n.get("art_schluessel") or ""))].add(_nfc(n["titel"]))
        je_klasse[(f[0], n["klasse"])].add(_nfc(n["titel"]))
    for k, titel in exakt.items():
        if len(titel) == 1:
            vh.titel[k] = (next(iter(titel)), "nutzer")
        else:
            z["titel_widerspruch"] += 1
    for k, titel in je_klasse.items():
        if len(titel) == 1:
            vh.klassentitel[k] = (next(iter(titel)), "nutzer")
        else:
            z["titel_mehrdeutig"] += 1
    docs: dict[tuple[str, str], list[Beleg]] = defaultdict(list)
    for b in belege:
        if (f := vh.firma(b.absender)) and b.klasse in WIEDERKEHREND:
            docs[(f[0], b.klasse)].append(b)
    for k, liste in sorted(docs.items()):
        if k in vh.klassentitel or len(liste) < 2:
            continue
        arten = Counter(a for b in liste if (a := art_schluessel(b.art, b.person)))
        if not arten:
            continue
        beste = min(arten.items(), key=lambda kv: (-kv[1], len(kv[0]), kv[0]))[0]
        vh.klassentitel[k] = (sorted(titel_anzeige(b.art, b.person) for b in liste
                                     if art_schluessel(b.art, b.person) == beste)[0], "auto")
    return vh


EINHEITLICH_ZAHLEN = ("firmen", "mit_mehreren_schreibweisen", "davon_nur_bestaetigt", "davon_ordner_verschieden",
                      "firma_art", "mit_mehreren_titeln", "davon_titel_nur_bestaetigt")


def einheitlich(werte: Iterable[tuple[Any, ...]]) -> Counter:
    """Zaehler der Zeile `Einheitlich:` aus (Absender-ID, Klasse, Schreibweise im Namen, Titel[, bestaetigt,
    Absenderordner]) je Dokument: Firmen und Firmen mit mehr als einer Schreibweise; Firma+Klasse (nur
    wiederkehrende) und solche mit mehr als einem Titel.

    03-05m (Diagnose Referenzlauf 3), nur Zahlen: `davon_nur_bestaetigt` — schon die bestaetigten Namen der Firma
    allein haben mehr als eine Schreibweise (des Nutzers eigene Varianten, das Werkzeug aendert sie nie);
    `davon_ordner_verschieden` — die Dokumente der Firma liegen in mehr als einem Absenderordner;
    `davon_titel_nur_bestaetigt` — wie `davon_nur_bestaetigt` fuer die Titel je Firma und Klasse."""
    formen: dict[str, set[str]] = defaultdict(set)
    formen_nutzer: dict[str, set[str]] = defaultdict(set)
    ordner: dict[str, set[str]] = defaultdict(set)
    titel: dict[tuple[str, str], set[str]] = defaultdict(set)
    titel_nutzer: dict[tuple[str, str], set[str]] = defaultdict(set)
    for gid, klasse, form, t, *mehr in werte:
        bestaetigt, ort = (list(mehr) + [False, ""])[:2]
        formen[gid].add(form)
        ordner[gid].add(ort)
        if bestaetigt:
            formen_nutzer[gid].add(form)
        if klasse in WIEDERKEHREND:
            titel[(gid, klasse)].add(t)
            if bestaetigt:
                titel_nutzer[(gid, klasse)].add(t)
    mehrere = [g for g, v in formen.items() if len(v) > 1]
    mehrere_t = [k for k, v in titel.items() if len(v) > 1]
    return Counter({"firmen": len(formen), "mit_mehreren_schreibweisen": len(mehrere),
                    "davon_nur_bestaetigt": sum(len(formen_nutzer[g]) > 1 for g in mehrere),
                    "davon_ordner_verschieden": sum(len(ordner[g]) > 1 for g in mehrere),
                    "firma_art": len(titel), "mit_mehreren_titeln": len(mehrere_t),
                    "davon_titel_nur_bestaetigt": sum(len(titel_nutzer[k]) > 1 for k in mehrere_t)})


def einheitlich_zeile(z: Counter) -> str:
    return " ".join(["Einheitlich:", *(f"{k}={z[k]}" for k in EINHEITLICH_ZAHLEN)])
