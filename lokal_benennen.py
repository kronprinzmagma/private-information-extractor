"""Lokal benennen (Phase 02): Text -> Teile -> Beleg -> Name -> Ordner, ohne Modell.

Dieses Modul ist der Nachbar von ausgangssperre.py. dok_namer.py importiert es
erst bei Gebrauch (Eval-Modell «regeln», Vorschau), nie auf dem Cloudweg.
Es schwaerzt nichts: lokal gelesen, lokal benannt, nichts verlaesst den Rechner.

Ablauf: `kandidaten` sammelt Funde mit Rolle, Zeile und woertlicher Fundstelle,
`waehle` entscheidet (im Zweifel leer), `pruefe_beleg` prueft unabhaengig gegen den
Text (ohne Beleg faellt der Teil weg, ein Alarm zaehlt), `bilde_name` baut den Namen,
`pruefe_name` prueft ihn am Schluss noch einmal.
"""

from __future__ import annotations

import difflib
import json
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

from dok_namer import (
    _MONATSNAMEN,
    DONE_CATEGORIES_DEFAULT,
    PROJECT_DIR,
    _fold,
    load_categories,
    match_sender,
    sanitize_filename,
    sender_key,
)

# Die Teile eines Namens in der Reihenfolge der Konvention.
TEILE = ("absender", "art", "datum")

# Marke fuer einen Ordner, in den nichts Sicheres passt (nie geraten).
ORDNER_UNSICHER = "unsicher"

PLAN_DATEI = "dok-namer-plan.json"

# Kopf und Fuss einer Seite, in nichtleeren Zeilen; ein Titel steht spaetestens hier.
KOPF_ZEILEN = 12
FUSS_ZEILEN = 8
TITEL_ZEILEN = 20


@dataclass(frozen=True)
class Fund:
    """Ein Kandidat fuer einen Teil, mit Rolle und woertlicher Fundstelle.

    rang: kleiner ist besser. Absender: Zone * 10 + Quelle (Alias 1, Ablage 2, Domain/UID 3,
    Kopfwort 4, uebrige Zeile 5). Zeilen zaehlen ab 1 ueber die nichtleeren Zeilen.
    stellen: hoechste Genauigkeit eines gekuerzten Datums (8 Tag, 6 Monat, 4 Jahr); sonst ohne Bedeutung.
    lesung:  «pruef», wenn die Fundstelle aus der Pruef-Lesung (OCR) stammt; dort wird sie auch belegt.
    """

    wert: str
    rolle: str
    zeile: int
    fundstelle: str
    quelle: str
    rang: int
    stellen: int = 8
    lesung: str = ""


@dataclass(frozen=True)
class Regelwahl:
    """Schalter der Regeln aus 02-10; alle aus: dann gelten die Regeln von vorher (R16 hat keinen Schalter).
    Vorgabe nach der Messung (02-12, S6): nur `ablage_ab_eins` ist an.

    datum_neu:      Datumsrollen; so genau, wie es belegt ist (Tag, Monat, Jahr).
    absender_neu:   Ausschluesse (Frankatur, Versanddienst, Gattung ohne Namen) und Fusszeile.
    zweite_lesung:  OCR der Seite 1 als Pruefung, nur bei Verdacht auf eine zerlegte Wortmarke.
    ablage_ab_eins: eine Datei der Ablage genuegt bei exakt gleichem Schluessel.
    """

    # Aus 02-11, ebenfalls alle aus (Kommentar, kein Docstring: der Waechter gegen Absenderwoerter liest Texte):
    # titel_frei  ohne gewaehlte Art wird ein verankerter Titel ohne Art-Wort zum Inhalt.
    # art_genau   das ganze zusammengesetzte Wort im Titel («Nebenkostenabrechnung») statt der Grundform.
    # ordner_regel  aus («zwei»): mit Modell zaehlt ein Ordner nur, wenn zwei Quellen ihn nennen. An («ablage»):
    #             die Ablage (ab 2 Dateien und 80 %) genuegt allein; widerspricht eine andere Quelle: unsicher.

    datum_neu: bool = False
    absender_neu: bool = False
    zweite_lesung: bool = False
    ablage_ab_eins: bool = True
    titel_frei: bool = False
    art_genau: bool = False
    ordner_regel: bool = False


@dataclass(frozen=True)
class Kontext:
    """Bekanntes aus der Umgebung: die Ablage und feste Schreibweisen.

    ablage:     (Ordner, Dateiname) der schon benannten Dokumente.
    aliase:     Variante (oder ihr sender_key) -> feste Schreibweise (wie absender.yaml).
    kategorien: Themenordner mit Stichwoertern; None = die Fassung, die zur Ablage passt.
    uids:       neun Ziffern der UID -> feste Schreibweise.
    domains:    Domain ohne www -> feste Schreibweise.
    scandatum:  JJJJMMTT; ein Datum danach (oder in der Zukunft, wenn leer) wird verworfen. Nie im Namen (R16).
    regeln:     Schalter der neuen Regeln.
    eigene:     Eintraege der Ablage, die laut Journal von dok-namer stammen: sie belegen weder Absender noch Ordner.
    """

    ablage: tuple[tuple[str, str], ...] = ()
    aliase: dict[str, str] = field(default_factory=dict)
    kategorien: tuple[tuple[str, tuple[str, ...]], ...] | None = None
    uids: dict[str, str] = field(default_factory=dict)
    domains: dict[str, str] = field(default_factory=dict)
    scandatum: str = ""
    regeln: Regelwahl = Regelwahl()
    eigene: frozenset[tuple[str, str]] = frozenset()


@dataclass
class Vorschlag:
    """Ergebnis fuer ein Dokument.

    teile:      belegte Teile; Schluessel aus TEILE. «datum» ist JJJJMMTT, JJJJMM,
                JJJJ oder leer. Fehlt ein Teil, steht dort ein leerer Text.
    kandidaten: alle Funde je Teil (plus «ordner»), auch die verworfenen.
    gewaehlt:   der Fund hinter jedem gesetzten Teil.
    ordner:     Themenordner, ORDNER_UNSICHER oder leer.
    alarm:      Anzahl Teile, die ohne Beleg im Text verworfen wurden (R5).
    pruef:      Text der Pruef-Lesung (`zweite_lesung`); None, wenn nicht verlangt, leer, wenn sie scheiterte.
    """

    teile: dict[str, str] = field(default_factory=lambda: {t: "" for t in TEILE})
    kandidaten: dict[str, list[Fund]] = field(default_factory=dict)
    ordner: str = ""
    alarm: int = 0
    gewaehlt: dict[str, Fund] = field(default_factory=dict)
    pruef: str | None = None


def lade_kontext(pfad: Path) -> Kontext:
    """Liest kontext.json: {"ablage": [{"ordner": ..., "datei": ...}], "aliase": {...}}."""
    daten = json.loads(Path(pfad).read_text(encoding="utf-8"))
    ablage = tuple(
        (str(eintrag["ordner"]), str(eintrag["datei"]))
        for eintrag in daten.get("ablage", [])
    )
    aliase = {str(k): str(v) for k, v in (daten.get("aliase") or {}).items()}
    return Kontext(ablage=ablage, aliase=aliase)


# --- Woerter und Zeilen -------------------------------------------------------------

_WORT_RE = re.compile(r"[^\W_]+")


def _umlaute(wert: str) -> str:
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue"), ("ß", "ss")):
        wert = wert.replace(a, b)
    return wert


def _gefaltet(text: str) -> list[str]:
    return [f for f in (_fold(w) for w in _WORT_RE.findall(text)) if f]


def _namensform(woerter: Iterable[str]) -> str:
    """Woerter in der Form des Dateinamens: Umlaute ausgeschrieben, lange Versalien klein."""
    teile = [w.capitalize() if w.isupper() and len(w) >= 5 else w for w in woerter]
    return sanitize_filename(_umlaute("-".join(teile)))[: -len(".pdf")]


@dataclass(frozen=True)
class Zeile:
    nr: int
    text: str
    seite: int
    kopf: bool
    fuss: bool


_ZAHLTEIL_RE = re.compile(
    r"^\W*(empfangsschein|zahlteil|r[ée]c[ée]piss[ée]|section paiement|ricevuta|sezione pagamento"
    r"|payment part)\b", re.IGNORECASE)


def lies_zeilen(text: str) -> list[Zeile]:
    """Nichtleere Zeilen mit Kopf und Fuss je Seite (Seitenwechsel: \f).

    Ab «Empfangsschein» oder «Zahlteil» zaehlt eine Seite nicht mehr: dort steht der
    Zahlungsempfaenger, und der ist hoechstens eine Bestaetigung, nie eine Quelle.
    """
    zeilen: list[Zeile] = []
    nr = 0
    for seite, inhalt in enumerate(text.split("\f"), 1):
        roh = [(nr + i, z.strip()) for i, z in enumerate((z for z in inhalt.splitlines() if z.strip()), 1)]
        nr += len(roh)
        behalten = []
        for eintrag in roh:
            if _ZAHLTEIL_RE.match(eintrag[1]):
                break
            behalten.append(eintrag)
        n = len(behalten)
        zeilen += [Zeile(k, z, seite, i < KOPF_ZEILEN, i >= n - FUSS_ZEILEN) for i, (k, z) in enumerate(behalten)]
    return zeilen


_ANREDE_RE = re.compile(
    r"^(herrn?|frau|familie|eheleute|eltern von|an die eltern|monsieur|madame|mme|signora?|signor|mrs?|ms)\b\.?",
    re.IGNORECASE)
_GRUSS_RE = re.compile(
    r"^(sehr geehrte|liebe[rs]?\b|guten tag|gr[üu]ezi|bonjour|madame,|monsieur,|dear|gentile|egregio|buongiorno)",
    re.IGNORECASE)
_PLZ_RE = re.compile(r"^(?:CH[- ])?\d{4}\s+[A-ZÄÖÜÉ][^\d]*(?:\s\d)?$")
_PLZ_IN_RE = re.compile(r"(?<!\d)(?:CH-)?\d{4}\s+[A-ZÄÖÜÉ]\w")
_KONTAKT_RE = re.compile(
    r"^\W*(tel\b|telefon|t[ée]l[ée]phone|phone|fax|e-?mail|mail|internet|web|www|uid\b|mwst|tva|che-)", re.IGNORECASE)
_BETRAG_RE = re.compile(r"(?:\b(?:CHF|EUR|Fr\.?|USD)\b|(?<![\d.])\d[\d'’ ]*[.,]\d{2}(?![\d.]))")
_ZAHL_RE = re.compile(
    r"\b(iban|bic|clearing|zahlbar an|zahlung an|zahlungsempf[äa]nger\w*|bankverbindung|kontoinhaber\w*|zugunsten"
    r"|zu gunsten|lautend auf|postkonto|pc-konto|konto-?nr|einzahlung|[üu]berweisung an|en faveur de|payable [àa]"
    r"|compte|beg[üu]nstigte\w*|twint|bank\s*:)", re.IGNORECASE)
_LABEL_RE = re.compile(r"^[^\W\d_][\w .()/'-]{0,40}:(?:\s|$)")
_FRANKATUR_RE = re.compile(r"\bP\.\s?P\.|\b[AB]-?(?:PRIORITY|ECONOMY|POST)\b", re.IGNORECASE)
_TAGDATUM_RE = re.compile(r"^\d{1,2}\.\s?\d{1,2}\.\s?(?:\d{2,4})?\b")


def _ist_satz(text: str) -> bool:
    """Fliesstext: genug Woerter, davon mehrheitlich kleingeschrieben."""
    woerter = [w for w in _WORT_RE.findall(text) if w[0].isalpha()]
    klein = sum(1 for w in woerter if w[0].islower())
    return len(woerter) >= 5 and klein * 2 >= len(woerter)


# --- Arten ----------------------------------------------------------------------------
# Feste Liste (hoechstens 40). Quellen: categories.yaml.example, TEST_EXPECTATIONS,
# CONTENT_LABELS, Belegtypen eines privaten Schwesterprojekts, evals/entwicklung. Je Art alle
# Schreibweisen; der Name traegt die Form, die im Dokument steht.

ARTEN: dict[str, tuple[str, ...]] = {
    "Rechnung": ("Rechnung", "Facture", "Fattura", "Invoice"),
    "Mahnung": ("Mahnung", "Rappel", "Sollecito", "Reminder"),
    "Zahlungserinnerung": ("Zahlungserinnerung",),
    "Quittung": ("Quittung", "Quittance", "Receipt"),
    "Kassenbon": ("Kassenbon",),
    "Vertrag": ("Vertrag", "Contrat", "Contratto", "Contract"),
    "Bestaetigung": ("Bestätigung", "Confirmation", "Conferma"),
    "Bescheinigung": ("Bescheinigung", "Attestation", "Attestazione"),
    "Abrechnung": ("Abrechnung", "Décompte", "Conteggio"),
    "Leistungsabrechnung": ("Leistungsabrechnung", "Décompte de prestations"),
    "Lohnabrechnung": ("Lohnabrechnung", "Payslip"),
    "Lohnausweis": ("Lohnausweis", "Certificat de salaire", "Certificato di salario"),
    "Kreditkartenabrechnung": ("Kreditkartenabrechnung",),
    "Kontoauszug": ("Kontoauszug", "Relevé de compte", "Estratto conto", "Account statement"),
    "Kontoabschluss": ("Kontoabschluss",),
    "Depotauszug": ("Depotauszug",),
    "Steuerauszug": ("Steuerauszug",),
    "Steuerverzeichnis": ("Steuerverzeichnis",),
    "Wertschriftenverzeichnis": ("Wertschriftenverzeichnis",),
    "Saldoverzeichnis": ("Saldoverzeichnis",),
    "Zinsausweis": ("Zinsausweis",),
    "Zinsabrechnung": ("Zinsabrechnung",),
    "Zinsbestaetigung": ("Zinsbestätigung",),
    "Vorsorgeausweis": ("Vorsorgeausweis",),
    "Praemienrechnung": ("Prämienrechnung", "Facture de primes"),
    "Praemienbescheinigung": ("Prämienbescheinigung",),
    "Praemienverbilligung": ("Prämienverbilligung",),
    "Motorfahrzeugsteuer": ("Motorfahrzeugsteuer",),
    "Police": ("Police",),
    "Kostenvoranschlag": ("Kostenvoranschlag", "Devis"),
    "Lieferschein": ("Lieferschein",),
    "Kuendigung": ("Kündigung",),
    "Arbeitszeugnis": ("Arbeitszeugnis",),
    "Zeugnis": ("Zeugnis",),
    "Rezept": ("Rezept", "Ordonnance"),
    "Vollmacht": ("Vollmacht",),
    "Bericht": ("Bericht", "Rapport"),
    "Einladung": ("Einladung", "Invitation"),
    "Mitteilung": ("Mitteilung",),
    "Brief": ("Brief",),
}

# Arten, die eine Forderung anmahnen: sie nennen die Rechnung nur.
MAHN_ARTEN = frozenset({"Mahnung", "Zahlungserinnerung"})

# Arten ueber einen Stichtag oder eine Periode: ihr Datum ist das Periodenende.
AUSZUG_ARTEN = frozenset({
    "Abrechnung", "Leistungsabrechnung", "Lohnabrechnung", "Lohnausweis", "Kreditkartenabrechnung", "Kontoauszug",
    "Kontoabschluss", "Depotauszug", "Steuerauszug", "Steuerverzeichnis", "Wertschriftenverzeichnis",
    "Saldoverzeichnis", "Zinsausweis", "Zinsabrechnung", "Zinsbestaetigung", "Vorsorgeausweis",
    "Praemienbescheinigung", "Bescheinigung", "Bericht",
})

# Woerter, die nur wie eine zusammengesetzte Art aussehen.
_SCHEIN_ARTEN = frozenset(_fold(w) for w in ("Berechnung", "Ankündigung", "Anrechnung", "Verrechnung"))
# Hinter diesen Arten ist «Nr.» eine Vertragsnummer, kein Titel.
_NUMMER_ARTEN = frozenset({"Vertrag", "Police"})
_NUMMER_WOERTER = frozenset({"nr", "no", "nummer", "numero", "number"})
_VORWOERTER = frozenset({
    "zu", "zur", "zum", "der", "des", "fur", "ihrer", "ihre", "unsere", "uber", "betreffend", "von", "de", "du",
    "della", "of", "for", "the", "laut", "gemass", "per"})

_ART_FORMEN = sorted(
    ((tuple(_gefaltet(form)), form, art) for art, formen in ARTEN.items() for form in formen),
    key=lambda e: (-len(e[0]), -len("".join(e[0]))))


@dataclass(frozen=True)
class _ArtTreffer:
    art: str
    form: str
    fundstelle: str
    anfang: int
    ende: int
    vorwort: bool


def _arten_in(text: str) -> list[_ArtTreffer]:
    """Arten als ganzes Wort oder als Kopf (Ende) eines zusammengesetzten; laengste Form zuerst."""
    worte = [(m.group(), _fold(m.group()), m.start(), m.end()) for m in _WORT_RE.finditer(text)]
    treffer: list[_ArtTreffer] = []
    for i, (_, gefaltet, anfang, _) in enumerate(worte):
        for form, schreibweise, art in _ART_FORMEN:
            n = len(form)
            fenster = worte[i:i + n]
            if len(fenster) < n:
                continue
            if n == 1:
                passt = gefaltet == form[0] or (
                    len(form[0]) >= 5 and gefaltet.endswith(form[0]) and gefaltet not in _SCHEIN_ARTEN)
            else:
                passt = tuple(w[1] for w in fenster) == form
            if not passt:
                continue
            ende = fenster[-1][3]
            rest = text[ende:]
            nummer = re.match(r"[\s-]*([^\W\d_]+)", rest)
            if nummer and _fold(nummer.group(1)) in _NUMMER_WOERTER and (
                    art in _NUMMER_ARTEN or rest.startswith(("s-", "-"))):
                break
            vorwort = i > 0 and worte[i - 1][1] in _VORWOERTER
            treffer.append(_ArtTreffer(art, schreibweise, text[anfang:ende], anfang, ende, vorwort))
            break
    return treffer


def _titelteil(text: str) -> str:
    """Der Teil einer Zeile, der ein Titel sein kann: bis zur ersten Beschriftung mit Doppelpunkt."""
    betreff = re.match(r"^\s*(betreff|betrifft|concerne|oggetto|subject)\s*:\s*", text, re.IGNORECASE)
    if betreff:
        text = text[betreff.end():]
    doppelpunkt = re.search(r"[\w.)-]+\s*:", text)
    return text[: doppelpunkt.start()].rstrip(" ,|-–") if doppelpunkt else text


def _titelzeilen(zeilen: list[Zeile]) -> list[tuple[Zeile, list[_ArtTreffer]]]:
    """Zeilen im oberen Teil der ersten Seite, die eine Art als Titel tragen."""
    ergebnis = []
    oben = [z for z in zeilen if z.seite == 1][:TITEL_ZEILEN]
    for i, zeile in enumerate(oben):
        if _GRUSS_RE.match(zeile.text):
            break
        titel = _titelteil(zeile.text)
        if not titel or _ist_satz(titel) or len(titel.split()) > 9 or _BETRAG_RE.search(zeile.text):
            continue
        if _ZAHL_RE.search(zeile.text) or zeile.text.endswith("."):
            continue
        naechste = oben[i + 1].text if i + 1 < len(oben) else ""
        vorige = oben[i - 1].text if i else ""
        tabelle = _BETRAG_RE.match(naechste) and len(naechste.split()) <= 3 and not titel.isupper()
        if tabelle or _TAGDATUM_RE.fullmatch(vorige.strip()):
            continue
        treffer = _arten_in(titel)
        if treffer:
            ergebnis.append((zeile, treffer))
    return ergebnis


def _ganzes_wort(t: _ArtTreffer) -> str:
    """Das ganze zusammengesetzte Wort, dessen Ende die Art ist; sonst (oder unsauber gelesen) die Form der Liste."""
    worte = _WORT_RE.findall(t.fundstelle)
    form = _gefaltet(t.form)
    if len(worte) != 1 or len(form) != 1 or _gefaltet(t.fundstelle) == form:
        return t.form
    return t.form if _ziffernmix(t.fundstelle) or _zerlegt(t.fundstelle) else t.fundstelle


def _art_kandidaten(zeilen: list[Zeile], genau: bool = False) -> list[Fund]:
    funde: list[Fund] = []
    titel_nr = set()
    for zeile, treffer in _titelzeilen(zeilen):
        titel_nr.add(zeile.nr)
        versal = _titelteil(zeile.text).isupper()
        for t in treffer:
            rang = 3 if t.vorwort else (1 if versal else 2)
            wort = _ganzes_wort(t) if genau else t.form
            funde.append(Fund(_namensform(_WORT_RE.findall(wort)), "titel", zeile.nr, t.fundstelle, t.art, rang))
    for zeile in zeilen:
        if zeile.nr not in titel_nr:
            for t in _arten_in(zeile.text):
                anfang = t.anfang == 0 and not _LABEL_RE.match(zeile.text)
                rang = 4 if anfang and not _ist_satz(zeile.text) else 5
                funde.append(
                    Fund(_namensform(_WORT_RE.findall(t.form)), "text", zeile.nr, t.fundstelle, t.art, rang))
    return funde


def _waehle_art(funde: list[Fund]) -> Fund | None:
    """Titel vor Fliesstext; Mahnung vor der Rechnung, die sie nennt; mehrdeutig bleibt leer."""
    titel = [f for f in funde if f.rolle == "titel"]
    for f in titel:
        if f.quelle in MAHN_ARTEN and f.rang < 3:
            return f
    for stufe in (
        [f for f in titel if f.rang < 3],
        [f for f in titel if f.rang == 1],
        titel,
    ):
        arten = {f.quelle for f in stufe}
        if len(arten) == 1:
            return stufe[0]
        # «Abrechnung» neben «Leistungsabrechnung»: dieselbe Art, einmal genauer gesagt.
        laengste = max(arten, key=len, default="")
        if arten and all(_fold(laengste).endswith(_fold(a)) for a in arten):
            return next(f for f in stufe if f.quelle == laengste)
    if titel:
        return None
    # Ohne Titel nur eine Art, die eine kurze Zeile beginnt und die einzige im ganzen Text ist.
    anfang = [f for f in funde if f.rang == 4]
    if anfang and len({f.quelle for f in funde}) == 1:
        return anfang[0]
    return None


# --- Datum ------------------------------------------------------------------------------

MONATE = {name: monat for monat, namen in _MONATSNAMEN.items() for name in namen}
_WOCHENTAGE = frozenset({
    "montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag",
    "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "lunedi", "martedi", "mercoledi", "giovedi", "venerdi", "sabato", "domenica"})
_ORT_VORWORT = frozenset({"st", "sankt", "san", "la", "le", "les", "bad", "neu"})

_M = r"([^\W\d_]{3,10})"
_DATUM_MUSTER_LISTE: tuple[tuple[str, re.Pattern], ...] = (
    ("iso", re.compile(r"(?<![\d-])(\d{4})-(\d{2})-(\d{2})(?![\d-])")),
    ("zahl", re.compile(r"(?<![\d.,])(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4}|\d{2})(?![\d.]*\d)")),
    ("zahl", re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})/(\d{4})(?![\d/])")),
    ("wort", re.compile(r"(?<!\d)(\d{1,2})(?:\.|er|st|nd|rd|th)?\s*" + _M + r"\.?,?\s+(?:de\s+)?(\d{4})(?!\d)")),
    ("engl", re.compile(r"(?<!\w)" + _M + r"\.?\s+(\d{1,2})(?:st|nd|rd|th)?,\s*(\d{4})(?!\d)")),
    ("monat", re.compile(r"(?<!\w)" + _M + r"\.?\s+(\d{4})(?!\d)")),
)
_PERIODE_ANFANG_RE = re.compile(
    r"(?<![\d.])\d{1,2}\.\s?\d{1,2}\.\s?(?:\d{4}|\d{2})?\s*(?:-|–|—|bis|au|al|to)\s*(?:zum\s+)?$", re.IGNORECASE)
_PERIODE_WORT_RE = re.compile(r"(?<!\d)\d{1,2}\.?\s*[^\W\d_]{3,10}\s*(?:-|–|—|bis|au|al|to)\s*(?:zum\s+)?$",
                              re.IGNORECASE)
_PERIODE_MITTE_RE = re.compile(r"^\s*(?:-|–|—|bis|au|al|to)\s*(?:zum\s+)?$", re.IGNORECASE)
_PERIODE_WEITER_RE = re.compile(r"^\s*(?:-|–|—|bis|au|al|to)\s*(?:zum\s+)?\d", re.IGNORECASE)


@dataclass(frozen=True)
class _Datum:
    wert: str
    art: str      # iso, zahl, wort, engl, monat
    kurz: bool    # zweistelliges Jahr
    anfang: int
    ende: int


def _als_datum(jahr: int, monat: int, tag: int) -> str:
    if jahr < 100:
        jahr += 2000
    if not 1900 <= jahr <= datetime.now().year + 2:
        return ""
    try:
        return date(jahr, monat, tag).strftime("%Y%m%d")
    except ValueError:
        return ""


def _lies_datum(art: str, m: re.Match) -> str:
    if art == "iso":
        return _als_datum(int(m[1]), int(m[2]), int(m[3]))
    if art == "zahl":
        return _als_datum(int(m[3]), int(m[2]), int(m[1]))
    if art == "wort":
        monat = MONATE.get(_fold(m[2]))
        return _als_datum(int(m[3]), monat, int(m[1])) if monat else ""
    if art == "engl":
        monat = MONATE.get(_fold(m[1]))
        return _als_datum(int(m[3]), monat, int(m[2])) if monat else ""
    monat = MONATE.get(_fold(m[1]))
    return _als_datum(int(m[2]), monat, 1)[:6] if monat else ""


def _daten_in(text: str) -> list[_Datum]:
    """Alle Daten einer Zeile, ohne Ueberschneidung, in Reihenfolge."""
    daten: list[_Datum] = []
    for art, muster in _DATUM_MUSTER_LISTE:
        for m in muster.finditer(text):
            wert = _lies_datum(art, m)
            if not wert or any(m.start() < d.ende and d.anfang < m.end() for d in daten):
                continue
            daten.append(_Datum(wert, art, art == "zahl" and len(m[3]) == 2, m.start(), m.end()))
    return sorted(daten, key=lambda d: d.anfang)


# Rollen, die nie Dokumentdatum werden.
NIE_DOKUMENTDATUM = frozenset({
    "faelligkeit", "geburt", "ein-austritt", "valuta", "gueltigkeit", "termin", "bezug", "satz", "buchung"})

_ROLLEN_LINKS: tuple[tuple[str, re.Pattern], ...] = tuple((rolle, re.compile(muster)) for rolle, muster in (
    ("geburt", r"\b(geb|geboren|geburtsdatum|geburtstag|jahrgang|ne le|nee le|date of birth|naissance|nato|nata"
               r"|versicherte person|patient\w*)\b"),
    ("valuta", r"\b(valuta|val|buchungsdatum|buchung)\b"),
    ("periode", r"\b(\w*periode|\w*jahr|zeitraum|periodo)\s+(vom\s+)?bis\W*$"),
    ("faelligkeit", r"\b(zahlbar|fallig\w*|falligkeit\w*|zahlungsfrist|zahlungsziel|zahltermin|zu bezahlen|bezahlen"
                    r"|spatestens|frist|echeance|payable|jusqu|due|scadenza|pagabile|eingezogen|uberweis\w+ bis"
                    r"|einzureichen|einzahlen)\b|\bbis( zum| spatestens)?\W*$"),
    ("ein-austritt", r"\b(eintritt\w*|austritt\w*|entree|sortie|\w*beginn|anstellung|entry|exit|dienstantritt)\b"),
    ("gueltigkeit", r"\b(gultig\w*|seit|ab|valable|valid|mietdauer|laufzeit|wirkung|depuis|ablauf\w*)\b\W*(ab\W*)?$"),
    ("termin", r"\b(termin|findet|nachste\w*|prochaine?|next)\b"),
    ("beschriftet", r"(^|[\s|/(])((rechnungs|ausstellungs|beleg|brief|auszugs|erstellungs|dokument|verfugungs|faktura"
                    r"|druck)?datum( der rechnung)?|date( de( la)? facture| de facturation| d emission)?|invoice date"
                    r"|issue date|data|(ausgestellt|erstellt|datiert)( am)?)\W*$"),
    ("stichtag", r"\b(per|stand|stichtag|saldo|valeur au|etat au|as at|as of)\W*$"),
    ("bezug", r"\b(vom|du|of|dated|del)\W*$"),
))
_SATZ_LASTSCHRIFT_RE = re.compile(r"lastschrift|eingezogen|abgebucht|belastet", re.IGNORECASE)
_LABEL_WORTE = re.compile(
    r"(?:\w*datum|zahlbar bis|f[äa]llig\w*(?: am)?|zahlungsfrist|valuta|eintritt|austritt|[ée]ch[ée]ance|due date"
    r"|invoice date)", re.IGNORECASE)


def _flach(text: str) -> str:
    """Gefaltet, Apostrophe als Leerzeichen: Grundlage der Rollenmuster."""
    return re.sub(r"\s+", " ", _fold(text.replace("'", " ").replace("’", " ")))


def _rolle_links(links: str) -> str:
    letzte = " ".join(_flach(links).split()[-6:])
    for rolle, muster in _ROLLEN_LINKS:
        if muster.search(letzte):
            return rolle
    return ""


def _ist_ort(links: str, zeile: Zeile, zeilen: list[Zeile], empfaenger: set[int]) -> bool:
    """Steht unmittelbar vor «, Datum» eine Ortschaft? `links` endet vor dem Komma."""
    woerter = [w for w in re.split(r"\s+", links.strip()) if w]
    if not woerter or not woerter[-1][0].isupper() or ":" in links or re.search(r"\d", links):
        return False
    gefaltet = [_fold(w).strip(".,") for w in woerter]
    if gefaltet[-1] in _WOCHENTAGE or _LABEL_WORTE.search(links):
        return False
    if len(woerter) == 1 or (len(woerter) <= 3 and gefaltet[0] in _ORT_VORWORT):
        return True
    for andere in zeilen:
        if andere.nr == zeile.nr:
            continue
        for m in re.finditer(r"(?<!\d)\d{4}\s+([A-ZÄÖÜÉ][^\d|,]*)", andere.text):
            ort = _gefaltet(m[1])
            if ort and gefaltet[-len(ort):] == ort:
                return True
        if andere.nr in empfaenger or _ANREDE_RE.match(andere.text) or _ist_satz(andere.text):
            continue
        if not _LABEL_RE.match(andere.text) and gefaltet[-1] in _gefaltet(andere.text):
            return True
    return False


def _ist_brief(d: _Datum, links: str, rechts: str, zeile: Zeile, zeilen: list[Zeile], empfaenger: set[int]) -> bool:
    """«Ort, Datum», «den Datum», «le Datum», «Wochentag, Datum» oder das Datum in Worten allein."""
    if len(rechts.split()) > 3 or re.search(r"uhr|\d\s?h\b|\d[:.]\d\d", rechts, re.IGNORECASE):
        return False
    kern = re.sub(r"(?:^|(?<=[\s,]))(?:den|le|il|li|the|im|am)\s*$", "", links.rstrip(), flags=re.IGNORECASE)
    mit_artikel = kern.rstrip() != links.rstrip()
    kern = kern.rstrip()
    wort = _gefaltet(kern.rstrip(","))
    if wort and wort[-1] in _WOCHENTAGE:
        kern = kern.rstrip(", ")
        kern = kern[: len(kern) - len(_WORT_RE.findall(kern)[-1])].rstrip()
        if not kern:
            return zeile.kopf
    if not kern:
        return zeile.kopf and d.art in ("wort", "engl") and (mit_artikel or not rechts)
    if kern.endswith(","):
        return _ist_ort(kern[:-1], zeile, zeilen, empfaenger)
    if zeile.kopf and d.art != "monat" and len(kern.split()) <= 2 and not _LABEL_RE.match(kern):
        # «Musterdorf 12. Maerz 2025» ohne Komma nur, wenn der Ort hinter einer Postleitzahl steht.
        return any(
            _gefaltet(m[1]) == _gefaltet(kern)
            for z in zeilen for m in re.finditer(r"(?<!\d)\d{4}\s+([A-ZÄÖÜÉ][^\d|,]*)", z.text))
    return False


def _spaltenkoepfe(text: str) -> list[str]:
    """Rollen einer Kopfzeile wie «Rechnungsdatum Zahlbar bis», wenn sie nur aus Beschriftungen besteht."""
    teile = [m.group() for m in _LABEL_WORTE.finditer(text)]
    if not teile or _LABEL_WORTE.sub("", text).strip(" :|\t"):
        return []
    return [_rolle_links(t) or "unbekannt" for t in teile]


# --- Datumsrollen (`datum_neu`) ----------------------------------------------------------
# Eine Periode gilt nur als Paar aus Anfang und Ende an einer Fundstelle (eine Zeile oder ihr Umbruch).

_PERIODE_TRENNER = r"\s*(?:-|–|—|\bbis(?:\s+(?:zum|und\s+mit))?\b|\bau\b|\bal\b|\bto\b)\s*$"
_PERIODE_ANFAENGE: tuple[tuple[str, re.Pattern], ...] = tuple((art, re.compile(muster + _PERIODE_TRENNER, re.I))
                                                             for art, muster in (
    ("iso", r"(?<![\d-])(\d{4})-(\d{2})-(\d{2})"),
    ("zahl", r"(?<![\d.,])(\d{1,2})\.\s?(\d{1,2})(?:\.\s?(\d{4}|\d{2})?)?"),
    ("zahl", r"(?<![\d/])(\d{1,2})/(\d{1,2})/(\d{4})"),
    ("wort", r"(?<!\d)(\d{1,2})(?:\.|er|st|nd|rd|th)?\s*([^\W\d_]{3,10})\.?(?:\s+(\d{4}))?"),
    ("monat", r"(?<!\w)([^\W\d_]{3,10})\.?(?:\s+(\d{4}))?"),
    ("tag", r"(?<![\d.,])(\d{1,2})(?:\.|er)"),
))
_PERIODE_NIE_RE = re.compile(r"gultig|laufzeit|mietdauer|vertragsdauer")
_PERIODE_ZEILE_RE = re.compile(r"periode|periodo|zeitraum|fur die zeit")
_HAUSNUMMER_RE = re.compile(r"^[^\W\d_][^\d]*\s\d{1,4}\s?[a-z]?$", re.IGNORECASE)
_STELLEN = {"brief": 8, "beschriftet": 8, "monat-im-titel": 6, "stichtag": 6, "periode": 8}


def _jahr_aus(text: str) -> int:
    return int(text) + (2000 if len(text) == 2 else 0)


def _periode_anfang(art: str, m: re.Match, ende: _Datum) -> tuple[str, int | None] | None:
    """(Anfang als JJJJMMTT oder JJJJMM, das dastehende Jahr des Anfangs oder None); None: kein Anfang."""
    ende_jahr, ende_monat = int(ende.wert[:4]), int(ende.wert[4:6])
    jahr: int | None = None
    tag = 1
    if art == "iso":
        jahr, monat, tag = int(m[1]), int(m[2]), int(m[3])
    elif art == "zahl":
        tag, monat, jahr = int(m[1]), int(m[2]), _jahr_aus(m[3]) if m[3] else None
    elif art == "wort":
        tag, monat, jahr = int(m[1]), MONATE.get(_fold(m[2]), 0), int(m[3]) if m[3] else None
    elif art == "monat":
        monat, jahr = MONATE.get(_fold(m[1]), 0), int(m[2]) if m[2] else None
    else:
        tag, monat = int(m[1]), ende_monat
    if (art == "monat") != (ende.art == "monat"):
        return None
    stellen = 6 if art == "monat" else 8
    wert = _als_datum(jahr or ende_jahr, monat, tag)[:stellen]
    if wert and jahr is None and wert > ende.wert:
        wert = _als_datum(ende_jahr - 1, monat, tag)[:stellen]
    return (wert, jahr) if wert and wert <= ende.wert else None


def _periode_vor(vor: str, ende: _Datum) -> tuple[int, str, int | None] | None:
    """(Stelle des Anfangs, Anfang, dastehendes Jahr), wenn `vor` auf «Anfang bis» endet."""
    for art, muster in _PERIODE_ANFAENGE:
        m = muster.search(vor)
        anfang = _periode_anfang(art, m, ende) if m else None
        if m and anfang:
            return m.start(), anfang[0], anfang[1]
    return None


def _lies_periode(stelle: str) -> tuple[str, str, frozenset[str]] | None:
    """(Anfang, Ende, dastehende Jahre) einer Fundstelle, die genau ein Paar ist; sonst None."""
    stelle = re.sub(r"\s+", " ", stelle).strip()
    daten = _daten_in(stelle)
    if not daten or daten[-1].ende != len(stelle):
        return None
    ende = daten[-1]
    paar = _periode_vor(stelle[: ende.anfang], ende)
    if paar is None or paar[0] != 0:
        return None
    jahre = {ende.wert[:4]} | ({str(paar[2])} if paar[2] else set())
    return paar[1], ende.wert, frozenset(jahre)


@dataclass(frozen=True)
class _Paar:
    erste: int      # Index der Zeile, in der der Anfang steht
    letzte: int     # Index der Zeile mit dem Ende
    anfang: int     # Stelle in der ersten Zeile
    ende: int       # Stelle hinter dem Ende in der letzten Zeile
    ende_ab: int    # Stelle des Enddatums in der letzten Zeile
    stelle: str


def _paare(zeilen: list[Zeile]) -> list[_Paar]:
    paare: list[_Paar] = []
    for i, zeile in enumerate(zeilen):
        for d in _daten_in(zeile.text):
            vor = zeile.text[: d.anfang]
            paar = _periode_vor(vor, d)
            if paar:
                paare.append(_Paar(i, i, paar[0], d.ende, d.anfang, zeile.text[paar[0]: d.ende]))
                continue
            if not i or zeilen[i - 1].seite != zeile.seite or len(vor.split()) > 2:
                continue
            davor = zeilen[i - 1].text + "\n"
            paar = _periode_vor(davor + vor, d)
            if paar and paar[0] < len(davor) - 1:
                paare.append(_Paar(i - 1, i, paar[0], d.ende, d.anfang, (davor + zeile.text[: d.ende])[paar[0]:]))
    return paare


def _paar_rolle(paar: _Paar, zeilen: list[Zeile]) -> str:
    """«periode» oder eine Rolle, die nie Dokumentdatum wird."""
    erste, letzte = zeilen[paar.erste].text, zeilen[paar.letzte].text
    links, rechts = erste[: paar.anfang], letzte[paar.ende:]
    flach = _flach(erste + " " + letzte)
    vorige = zeilen[paar.erste - 1].text if paar.erste and not links.strip() else ""
    beschriftet = bool(_PERIODE_ZEILE_RE.search(_flach(vorige) + " " + flach))
    if _PERIODE_NIE_RE.search(_flach(vorige) + " " + flach):
        return "gueltigkeit"
    for text in (links, vorige):
        rolle = _rolle_links(text) if text and not _daten_in(text) else ""
        if rolle in NIE_DOKUMENTDATUM and rolle != "bezug" and not (rolle == "faelligkeit" and beschriftet):
            return rolle
    if _SATZ_LASTSCHRIFT_RE.search(flach):
        return "faelligkeit"
    if re.search(r"\d\s*uhr|\bh\d\d\b", flach):
        return "termin"
    treffer = _arten_in(erste)
    if not beschriftet and not (treffer and treffer[0].anfang == 0):
        if _ist_satz(erste) or _ist_satz(letzte):
            return "satz"
        if _BETRAG_RE.search(rechts):
            return "buchung"
    return "periode"


def _namenszeile(text: str) -> bool:
    """Sieht eine Zeile wie ein Personenname aus (mit Anrede oder zwei bis vier grosse Woerter ohne Firmenwort)?"""
    worte = text.split()
    if _ANREDE_RE.match(text):
        return not _hat_einrichtung(text)
    return (2 <= len(worte) <= 4 and all(w[0].isupper() for w in worte) and not re.search(r"[\d:]", text)
            and not _hat_einrichtung(text) and not _arten_in(text))


def _geburt_im_empfaenger(
    i: int, zeilen: list[Zeile], links: str, rechts: str, empfaenger: set[int]
) -> bool:
    """Ein Datum unter (oder neben) dem Namen im Empfaengerblock ist ein Geburtsdatum, nie ein Briefdatum."""
    zeile = zeilen[i]
    if not zeile.kopf:
        return False
    naechste = zeilen[i + 1].text if i + 1 < len(zeilen) and zeilen[i + 1].seite == zeile.seite else ""
    adresse = bool(_HAUSNUMMER_RE.match(naechste) or _PLZ_RE.match(naechste)
                   or re.match(r"(postfach|c/o)\b", naechste, re.IGNORECASE))
    worte = _WORT_RE.findall(links)
    if worte:
        kern = links.strip().rstrip(",").strip()
        if not adresse or not _namenszeile(kern):
            return False
        letztes = _fold(worte[-1])
        return not any(letztes in _gefaltet(m[1]) for z in zeilen
                       for m in re.finditer(r"(?<!\d)\d{4}\s+([A-ZÄÖÜÉ][^\d|,]*)", z.text))
    if not i or zeilen[i - 1].seite != zeile.seite or len(_WORT_RE.findall(rechts)) > 1:
        return False
    vorige = zeilen[i - 1]
    if _PLZ_RE.match(vorige.text):
        return False            # unter der Adresse steht das Briefdatum
    if _ANREDE_RE.match(vorige.text) or vorige.nr in empfaenger:
        return True
    if i > 1 and _ANREDE_RE.match(zeilen[i - 2].text) and _namenszeile(vorige.text):
        return True
    return adresse and _namenszeile(vorige.text)


def _buchungsspalte(i: int, zeilen: list[Zeile], rest: str) -> bool:
    """Steht das Datum unter der blossen Spalte «Datum» einer Buchungsliste?"""
    koepfe = [_fold(w) for w in _WORT_RE.findall(zeilen[i - 1].text)] if i else []
    if "datum" not in koepfe:
        return False
    return bool(_WORT_RE.search(rest)) or any(
        _TAGDATUM_RE.match(z.text) for z in zeilen[i + 1: i + 6] if z.seite == zeilen[i].seite)


def _jahre_im_titel(zeilen: list[Zeile]) -> list[tuple[Zeile, str]]:
    """Jahre im Titel (ohne Datum daneben) und hinter «Steuerjahr», ohne Geburt, Frist oder Gueltigkeit."""
    ergebnis = []
    titel = {z.nr for z, _ in _titelzeilen(zeilen)}
    for zeile in zeilen:
        treffer = []
        if zeile.nr in titel and not _daten_in(zeile.text):
            text = _titelteil(zeile.text)
            treffer = list(re.finditer(r"(?<![\d.'/-])((?:19|20)\d{2})(?![\d.'/-])", text))
        elif not _ist_satz(zeile.text):
            text = zeile.text
            treffer = list(re.finditer(r"\bsteuerjahr\W{0,10}(\d{4})(?!\d)", text, re.IGNORECASE))
        for m in treffer:
            rolle = _rolle_links(text[: m.start(1)])
            if rolle not in NIE_DOKUMENTDATUM and not re.search(r"\b(auf|per|bis)\W*$", _flach(text[: m.start(1)])):
                ergebnis.append((zeile, m[1]))
    return ergebnis


def _gemeinsam(werte: Iterable[str]) -> str:
    """Die gemeinsame Genauigkeit verschiedener Daten: gleich, sonst gemeinsamer Monat, sonst Jahr, sonst leer."""
    menge = set(werte)
    if not menge or "" in menge:
        return ""
    if len(menge) == 1:
        return menge.pop()
    for stellen in (6, 4):
        kurz = {w[:stellen] for w in menge}
        if len(kurz) == 1 and all(len(w) >= stellen for w in menge):
            return kurz.pop()
    return ""


def _leite_datum_ab(rolle: str, stellen_im_text: Iterable[str]) -> str:
    """Der Wert, den diese woertlichen Fundstellen mit dieser Rolle hergeben; leer, wenn keiner eindeutig ist."""
    werte: list[str] = []
    schwach = False         # nur das Jahr des Endes ist bekannt oder es reicht ueber einen Jahreswechsel
    jahre: set[str] = set()
    if rolle not in _STELLEN:
        return ""
    for stelle in stellen_im_text:
        periode = _lies_periode(stelle) if rolle == "periode" else None
        if periode:
            anfang, ende, dastehend = periode
            jahre |= dastehend
            schwach |= anfang[:4] != ende[:4]
            werte.append(ende[:6] if anfang[:6] == ende[:6] else ende[:4])
            continue
        daten = _daten_in(re.sub(r"\s+", " ", stelle))
        if len(daten) != 1:
            return ""
        if rolle == "periode":
            schwach = True
            jahre.add(daten[0].wert[:4])
            werte.append(daten[0].wert[:4])
        else:
            werte.append(daten[0].wert[: _STELLEN[rolle]])
    return "" if schwach and len(jahre) > 1 else _gemeinsam(werte)


def _stufen_neu(funde: list[Fund], auszug: bool) -> list[list[Fund]]:
    """Die zulaessigen Stufen in der Reihenfolge des Vorrangs; Periode, Stichtag und Jahr nur beim Auszug."""
    def stufe(rolle: str, rang: int | None = None) -> list[Fund]:
        return [f for f in funde if f.rolle == rolle and (rang is None or f.rang == rang)]

    stufen = [stufe("brief", 1), stufe("brief", 2), stufe("beschriftet"), stufe("monat-im-titel")]
    if auszug:
        stufen += [stufe("periode"), stufe("stichtag"), stufe("jahr")]
    return [liste for liste in stufen if liste]


def _stufe_wert(liste: list[Fund], funde: list[Fund]) -> Fund | None:
    """Ein Fund fuer die Stufe: der Wert selbst oder gekuerzt auf das, was alle ihre Fundstellen hergeben."""
    rolle, erster = liste[0].rolle, min(liste, key=lambda f: (f.rang, f.zeile))
    if rolle == "jahr":
        return erster if len({f.wert for f in liste}) == 1 else None
    if rolle not in ("periode", "stichtag") and len({f.wert for f in liste}) == 1:
        return erster
    stellen = list(dict.fromkeys(re.sub(r"\s+", " ", f.fundstelle) for f in sorted(liste, key=lambda f: f.zeile)))
    wert = _leite_datum_ab(rolle, stellen)
    if rolle == "periode" and wert:
        perioden = [_lies_periode(st) for st in stellen]
        schwach = any(p is None or p[0][:4] != p[1][:4] for p in perioden)
        fremd = {f.wert[:4] for f in funde if f.rolle == "periode-anfang"} - {wert[:4]}
        if schwach and fremd:
            return None
    if not wert:
        return None
    return Fund(wert, rolle, erster.zeile, "\f".join(stellen), "gekuerzt", erster.rang)


def _waehle_datum_neu(funde: list[Fund], art: Fund | None) -> Fund | None:
    """Die beste Stufe entscheidet: so genau, wie sie belegt ist, sonst leer."""
    stufen = _stufen_neu(funde, art is not None and art.quelle in AUSZUG_ARTEN)
    return _stufe_wert(stufen[0], funde) if stufen else None


def _kuerze_datum(fund: Fund, wert: str) -> Fund:
    """Dasselbe Datum in geringerer Genauigkeit, mit derselben woertlichen Fundstelle."""
    if fund.wert == wert:
        return fund
    return replace(fund, wert=wert, quelle="gekuerzt", stellen=len(wert))


def _einige_lesungen(fund: Fund, anders: Fund | None, neu: bool) -> Fund | None:
    """Zwei Lesungen: ohne Datum in der zweiten gilt die erste; sonst gleich, mit `neu` die gemeinsame Genauigkeit."""
    if anders is None or anders.wert == fund.wert:
        return fund
    wert = _gemeinsam((fund.wert, anders.wert)) if neu else ""
    return _kuerze_datum(fund, wert) if wert else None


def _datum_kandidaten(zeilen: list[Zeile], empfaenger: set[int], neu: bool = False) -> list[Fund]:
    funde: list[Fund] = []
    titel = {z.nr: t for z, t in _titelzeilen(zeilen)}
    in_paar: set[tuple[int, int]] = set()      # (Zeilenindex, Stelle) der Daten, die zu einer Periode gehoeren
    for paar in _paare(zeilen) if neu else ():
        for k in range(paar.erste, paar.letzte + 1):
            von = paar.anfang if k == paar.erste else 0
            bis = paar.ende if k == paar.letzte else len(zeilen[k].text)
            in_paar |= {(k, d.anfang) for d in _daten_in(zeilen[k].text) if von <= d.anfang < bis}
        rolle = _paar_rolle(paar, zeilen)
        funde.append(Fund(_daten_in(re.sub(r"\s+", " ", paar.stelle))[-1].wert, rolle, zeilen[paar.erste].nr,
                          paar.stelle, "paar", 4 if rolle == "periode" else 9))
    for i, zeile in enumerate(zeilen):
        text = zeile.text
        daten = _daten_in(text)
        vorige = zeilen[i - 1].text if i and zeilen[i - 1].seite == zeile.seite else ""
        koepfe = _spaltenkoepfe(vorige) if daten and not _daten_in(vorige) else []
        ende = 0
        for k, d in enumerate(daten):
            links, rechts = text[ende:d.anfang], text[d.ende:]
            naechstes = daten[k + 1].anfang - d.ende if k + 1 < len(daten) else len(rechts)
            rechts_teil = rechts[:naechstes]
            ende = d.ende
            fundstelle = text[d.anfang:d.ende]
            if (i, d.anfang) in in_paar:
                continue
            rolle = ""
            if neu and _geburt_im_empfaenger(i, zeilen, links, rechts_teil, empfaenger):
                rolle = "geburt"
            if rolle:
                pass
            elif _PERIODE_WEITER_RE.match(rechts):
                rolle = "periode-anfang"
            elif any(m.search(text[:d.anfang]) for m in (_PERIODE_ANFANG_RE, _PERIODE_WORT_RE)) or (
                    k and _PERIODE_MITTE_RE.match(links)):
                rolle = "periode-anfang" if neu else "periode"      # ohne lesbares Paar nie ein Dokumentdatum
                if re.search(r"gultig|laufzeit|mietdauer", _flach(text)):
                    rolle = "gueltigkeit"
            elif len(koepfe) == len(daten):
                rolle = koepfe[k]
            elif koepfe:
                rolle = "faelligkeit" if "faelligkeit" in koepfe else "unbekannt"
            if neu and rolle == "beschriftet" and koepfe and _buchungsspalte(
                    i, zeilen, text[: daten[0].anfang] + text[daten[-1].ende:]):
                rolle = "buchung"
            if not rolle and _SATZ_LASTSCHRIFT_RE.search(text):
                rolle = "faelligkeit"
            if not rolle:
                rolle = _rolle_links(links)
                if rolle == "stichtag" and re.search(r"k[üu]ndigung|auf\b", links, re.IGNORECASE):
                    rolle = "bezug"
            if not rolle and not links.strip() and k == 0 and vorige and not _daten_in(vorige):
                # Umbrochene Beschriftung oder umbrochener Satz: nur ausschliessende Rollen gelten weiter.
                davor = _rolle_links(vorige)
                if davor in NIE_DOKUMENTDATUM and davor != "bezug":
                    rolle = davor
            if not rolle and re.search(r"\d\s*uhr|\bh\d\d\b", text, re.IGNORECASE):
                rolle = "termin"
            if not rolle and k == 0 and len(daten) == 1 and _ist_brief(
                    d, links, rechts_teil, zeile, zeilen, empfaenger):
                rolle = "brief"
            if rolle == "bezug" and zeile.nr in titel and all(t.art == "Rechnung" for t in titel[zeile.nr]):
                rolle = "beschriftet"
            if (not rolle or rolle == "unbekannt") and zeile.nr in titel and d.art == "monat":
                rolle = "monat-im-titel"
                # Der Monat einer Einladung ist der Termin; «auf Ende Mai 2025» ist eine Frist.
                if neu and (any(t.art == "Einladung" for t in titel[zeile.nr])
                            or re.search(r"\b(auf|ende|anfang|mitte|ab|bis)\W*$", _flach(links))):
                    rolle = "termin"
            if not rolle and _ist_satz(text):
                rolle = "satz"
            if not rolle and _BETRAG_RE.search(rechts_teil):
                rolle = "buchung"
            if not rolle:
                rolle = "unbekannt"
            if d.kurz and rolle not in NIE_DOKUMENTDATUM and rolle not in ("beschriftet", "brief", "periode"):
                continue  # zweistelliges Jahr ohne Beschriftung: auch eine Ziffernfolge wie 1.2.25
            rang = {"brief": 1 if zeile.kopf and zeile.seite == 1 else 2, "beschriftet": 3, "periode": 4,
                    "stichtag": 5, "monat-im-titel": 6, "unbekannt": 7, "periode-anfang": 7}.get(rolle, 9)
            funde.append(Fund(d.wert, rolle, zeile.nr, fundstelle, d.art, rang))
    if neu:
        return funde + [Fund(jahr, "jahr", z.nr, jahr, "jahr", 8) for z, jahr in _jahre_im_titel(zeilen)]
    for zeile in zeilen:
        treffer = re.search(r"\bsteuerjahr\W{0,10}(\d{4})(?!\d)", zeile.text, re.IGNORECASE)
        ist_titel = zeile.nr in titel
        if ist_titel and not _daten_in(zeile.text):
            treffer = treffer or re.search(r"(?<![\d.'/-])((?:19|20)\d{2})(?![\d.'/-])", _titelteil(zeile.text))
        if treffer:
            funde.append(Fund(treffer[1], "jahr", zeile.nr, treffer[1], "jahr", 8))
    return funde


def _waehle_datum(funde: list[Fund], art: Fund | None) -> Fund | None:
    """Brief; beschriftet; beim Auszug Periodenende; Monat im Titel; einziges Datum; Jahr. Im Zweifel leer."""
    auszug = art is not None and art.quelle in AUSZUG_ARTEN

    def stufe(*rollen: str, rang: int | None = None) -> list[Fund]:
        return [f for f in funde if f.rolle in rollen and (rang is None or f.rang == rang)]

    def eines(liste: list[Fund]) -> Fund | None:
        return liste[0] if len({f.wert for f in liste}) == 1 else None

    for liste in (stufe("brief", rang=1), stufe("brief", rang=2), stufe("beschriftet")):
        if liste:
            return eines(liste)
    if auszug:
        for liste in (stufe("periode"), stufe("stichtag")):
            if liste:
                if len({f.wert[4:] for f in liste}) == 1:  # Vorjahresspalte: derselbe Tag, das spaetere Jahr
                    return max(liste, key=lambda f: f.wert)
                return None
    titelmonat = stufe("monat-im-titel")
    if titelmonat:
        return eines(titelmonat)
    frei = [f for f in funde if f.rolle not in NIE_DOKUMENTDATUM and f.rolle != "jahr"]
    if frei:
        einziges = eines(frei)
        return einziges if einziges and einziges.quelle != "monat" else None
    # Das Jahr im Titel ist bei einer Rechnung oft das kommende oder vergangene: nur beim Auszug.
    return eines(stufe("jahr")) if auszug else None


# --- Absender ---------------------------------------------------------------------------

# Rechtsform: gross geschrieben, genau so.
_RECHTSFORM = frozenset({"AG", "GmbH", "SA", "Sàrl", "SARL", "Sarl", "SAGL", "Sagl", "Ltd", "Inc", "KG", "KlG", "SE"})
# Behoerden: ganzes Wort oder Ende eines zusammengesetzten.
_BEHOERDE_WORT = frozenset({"gemeinde", "stadt", "kanton", "commune", "polizei", "gericht"})
_BEHOERDE_ENDE = ("amt", "verwaltung", "direktion", "departement", "gericht", "ausgleichskasse", "polizei", "kanzlei")
# Weitere Einrichtungen, allgemein (Gattung, nie ein Eigenname).
_EINRICHTUNG_ENDE = (
    "bank", "kasse", "versicherung", "versicherungen", "werke", "verein", "verband", "genossenschaft", "stiftung",
    "schule", "akademie", "universitat", "praxis", "klinik", "spital", "apotheke", "garage", "handlung", "erei",
    "technik", "verlag", "treuhand", "zentrum", "gesellschaft", "insurance", "assurance", "assurances", "banque",
    "caisse", "fondation", "association", "societe", "kita", "bibliothek")
_KEINE_BEHOERDE = frozenset({"gesamt", "insgesamt", "samt", "beamt", "mitsamt"})
_FREEMAIL = frozenset({
    "gmail", "gmx", "bluewin", "hotmail", "outlook", "icloud", "yahoo", "protonmail", "proton", "live", "me",
    "googlemail", "hispeed", "bluemail", "windowslive"})
_DOMAIN_FUELL = frozenset({
    "www", "info", "mail", "service", "shop", "online", "kontakt", "admin", "web", "http", "https"})
# Keine Absender, auch wenn sie in der Ablage vorne stehen.
_KEIN_ABSENDER = frozenset({
    "dokument", "document", "scan", "kopie", "copy", "seite", "page", "datei", "file", "unknown", "unbekannt",
    "die", "der", "das", "und", "von", "the"})
_ABSENDER_LABEL_RE = re.compile(
    r"^(absender|aussteller|rechnungssteller|arbeitgeber(?:in)?|exp[ée]diteur|employeur)\s*:\s*", re.IGNORECASE)
# Der Arbeitgeber ist nur bei Lohn und Zeugnis der Absender, nicht im Vorsorgeausweis.
_ARBEITGEBER_RE = re.compile(r"^(arbeitgeber|employeur)", re.IGNORECASE)
_ARBEITGEBER_ARTEN = frozenset({"Lohnausweis", "Lohnabrechnung", "Arbeitszeugnis", "Zeugnis"})
_DOMAIN_RE = re.compile(
    r"(?:(?<=@)|(?<![\w@.-]))((?:[a-zA-Z0-9äöü-]+\.)+(?:ch|com|org|net|li|de|swiss|info|eu|fr|it|at))"
    r"(?![\w.-]*@)(?!\w)")
_URL_RE = re.compile(
    r"\S*(?:@|www\.|https?:)\S*|(?<!\w)[\w-]+(?:\.[\w-]+)*\.(?:ch|com|org|net|li|de|swiss|info|eu)\b\S*")
_UID_RE = re.compile(r"CHE[-\s]?(\d{3})[.\s]?(\d{3})[.\s]?(\d{3})")
_ORT_DATUM_ENDE_RE = re.compile(
    r"(?:\b(?:St\.|Sankt|San|La|Le|Les|Bad|Neu)\s)?[A-ZÄÖÜÉ][\w.-]*,?\s*(?:den|le|il)?\s*$")


# --- Ausschluesse (`absender_neu`): nur Gattungen, keine Eigennamen. In der Form von `_fold` (banque wird banqu).
_RUECKSENDE_RE = re.compile(
    r"r[üu]cksend|\bretouren?\b|unzustellbar|nicht zustellbar|non-distribution|retourner|if undelivered|\breturn to\b"
    r"|mancato recapito|\bzur[üu]ck an\b", re.IGNORECASE)
_FRANKATUR_WORT_RE = re.compile(
    r"\bPP\b|\bport pay[ée]\b|\bpostage paid\b|\bporto bezahlt\b|\bfrankiert\b|\baffranchi\b|\btassa pagata\b",
    re.IGNORECASE)
_GELDINSTITUT_ENDE = ("bank", "banqu", "banca", "kasse", "caisse")
_VERSAND_WORT = frozenset({"post", "poste", "posta", "versand", "kurier", "express", "courier", "paketdienst"})
_VERSAND_ENDE = ("kurier", "versand", "logistik", "spedition", "paketdienst", "zustelldienst")
_BERUF_WORT = frozenset({
    "dipl", "eidg", "med", "dent", "vet", "phil", "lic", "iur", "oc", "dr", "prof", "mag", "bsc", "msc", "mba", "fmh",
    "notar", "notarin", "zugelassen", "zugelassener", "zugelassene"})
_BERUF_ENDE = (
    "arzt", "arztin", "anwalt", "anwaltin", "treuhander", "treuhanderin", "ingenieur", "ingenieurin", "architekt",
    "architektin", "therapeut", "therapeutin", "meister", "meisterin", "experte", "expertin", "buchhalter",
    "buchhalterin", "psychologe", "psychologin", "revisor", "revisorin")
_BEHOERDE_FUELL = frozenset({
    "der", "des", "die", "das", "und", "fur", "von", "de", "du", "la", "le", "abteilung", "sektion", "bereich",
    "dienst", "dienste", "dienststelle", "fachstelle", "amt", "finanzen", "steurn", "zentrale"})
_BEHOERDE_EIGENSCHAFT = ("kantonal", "stadtisch", "kommunal", "offentlich")


def _behoerde(wort: str) -> bool:
    f = _fold(wort)
    return f in _BEHOERDE_WORT or (f not in _KEINE_BEHOERDE and len(f) > 3 and f.endswith(_BEHOERDE_ENDE))


def _einrichtung(wort: str) -> bool:
    f = _fold(wort)
    return wort in _RECHTSFORM or _behoerde(wort) or any(
        f == ende or (f.endswith(ende) and len(f) >= len(ende) + 3) for ende in _EINRICHTUNG_ENDE)


def _nur_gattung(wert: str) -> bool:
    """Nie ein Absender: Berufszusatz, Behoerdenwort ohne Namen, zwei oder mehr Wortteile unter drei Buchstaben."""
    worte = [w for w in _WORT_RE.findall(wert) if w not in _RECHTSFORM]
    if sum(1 for w in worte if 0 < sum(z.isalpha() for z in w) < 3) >= 2:
        return True
    gefaltet = [_fold(w) for w in worte]
    beruf = [w in _BERUF_WORT or w.endswith(_BERUF_ENDE) for w in gefaltet]
    # «Fachaerztin fuer …»: was hinter «fuer» steht, ist das Fach.
    grenze = gefaltet.index("fur") if "fur" in gefaltet else len(gefaltet)
    if grenze and all(beruf[:grenze]):
        return True
    behoerde = [_behoerde(w) for w in worte]
    return any(behoerde) and all(
        b or g in _BEHOERDE_FUELL or g.startswith(_BEHOERDE_EIGENSCHAFT)
        for b, g in zip(behoerde, gefaltet, strict=True))


def _versanddienst(wert: str) -> bool:
    return any(g in _VERSAND_WORT or g.endswith(_VERSAND_ENDE) for g in _gefaltet(wert))


def _absender_erlaubt(fund: Fund, kontext: Kontext) -> bool:
    """Gilt fuer Regel- und Modellabsender gleich; was der Nutzer selbst in absender.yaml festlegt, gilt immer."""
    if not kontext.regeln.absender_neu or fund.quelle in ("alias", "uid", "domain-alias"):
        return True
    return sender_key(fund.wert) in _aliase(kontext) or not _nur_gattung(fund.wert)


def _versand_neben_anderem(fund: Fund, funde: list[Fund]) -> bool:
    """Ein Versanddienst, neben dem ein anderer Kandidat im Kopf steht."""
    schluessel = sender_key(fund.wert)
    return _versanddienst(fund.wert) and any(
        f.rolle == "kopf" and f.rang % 10 < 5 and not _versanddienst(f.wert) and sender_key(f.wert) not in schluessel
        for f in funde)


def _nie_zeilen(zeilen: list[Zeile]) -> set[int]:
    """Frankatur, Ruecksendung, Zahlstelle in der Fusszeile (ein Geldinstitut direkt ueber der Kontozeile)."""
    nummern: set[int] = set()
    for i, zeile in enumerate(zeilen):
        t = zeile.text
        vorige = zeilen[i - 1].text if i and zeilen[i - 1].seite == zeile.seite else ""
        naechste = zeilen[i + 1].text if i + 1 < len(zeilen) and zeilen[i + 1].seite == zeile.seite else ""
        ruecksendung = _RUECKSENDE_RE.search(t) or (_RUECKSENDE_RE.search(vorige) and len(vorige.split()) <= 4)
        zahlstelle = (zeile.fuss and not zeile.kopf and _ZAHL_RE.search(naechste) and not _UID_RE.search(t)
                      and any(g.endswith(_GELDINSTITUT_ENDE) for g in _gefaltet(t)))
        if ruecksendung or _FRANKATUR_WORT_RE.search(t) or zahlstelle:
            nummern.add(zeile.nr)
    return nummern


def _fusszeile(i: int, zeilen: list[Zeile], firma: tuple[str, str]) -> bool:
    """Darf die Firma dieser Fusszeile Absender sein: Rechtsform oder UID, keine Zahlstelle, kein Satzteil?"""
    zeile = zeilen[i]
    nachbarn = [z.text for z in zeilen[max(0, i - 1): i + 2] if z.seite == zeile.seite and z.nr != zeile.nr]
    uid = bool(_UID_RE.search(zeile.text))
    if not uid and any(_ZAHL_RE.search(t) for t in nachbarn):
        return False
    worte = _WORT_RE.findall(firma[1])
    if any(w[0].islower() and _fold(w) not in ("und", "fur", "de", "du", "la", "le") for w in worte):
        return False
    return uid or any(w in _RECHTSFORM for w in worte)


def _hat_einrichtung(text: str) -> bool:
    return any(_einrichtung(w) for w in _WORT_RE.findall(text))


def _ohne_datum(text: str) -> str:
    """Zeile ohne «Ort, Datum» am Ende (Briefkopf und Datum auf einer Zeile)."""
    daten = _daten_in(text)
    if not daten:
        return text
    vor = text[: daten[0].anfang]
    if vor.rstrip().endswith((",", " den", " le")):
        vor = _ORT_DATUM_ENDE_RE.sub("", vor)
    return vor


def _firmenname(text: str) -> tuple[str, str] | None:
    """(Namensform, woertliche Fundstelle) des Abschnitts mit Rechtsform, Behoerde oder Einrichtung."""
    text = _ABSENDER_LABEL_RE.sub("", _ohne_datum(text))
    text = re.sub(r"\([^)]*\)", lambda m: " " * len(m.group()), _UID_RE.sub("|", text))
    for abschnitt in re.split(r"[|•·;:,]|\s[-–—]\s", text):
        woerter = [m for m in _WORT_RE.finditer(abschnitt)]
        while woerter and _arten_in(woerter[-1].group()):
            woerter.pop()
        while woerter and _arten_in(woerter[0].group()):
            woerter.pop(0)
        namen = [m.group() for m in woerter]
        if not namen or len(namen) > 7 or not any(_einrichtung(n) for n in namen) or re.search(r"\d{3}", abschnitt):
            continue
        if _ist_satz(abschnitt) or not namen[0][0].isalnum() or namen[0][0].islower():
            continue
        rumpf = [n for n in namen if n not in _RECHTSFORM]
        if not rumpf or (len(rumpf) == 1 and len(namen) == 1 and not _behoerde(rumpf[0]) and _einrichtung(rumpf[0])):
            continue  # nur ein Gattungswort wie «Versicherung»
        while namen[-1] in _RECHTSFORM:
            namen.pop()
        fundstelle = re.sub(r"\s+", " ", abschnitt[woerter[0].start():woerter[-1].end()])
        return _namensform(namen), fundstelle
    return None


def _empfaengerbloecke(zeilen: list[Zeile]) -> set[int]:
    """Zeilennummern der Empfaengerbloecke: Name, Strasse, Postleitzahl und Ort untereinander.

    Mit Anrede oder ohne Firmenwort ist der Block ein Empfaenger. Ein Firmenblock ist nur dann
    Absender, wenn er oben steht oder Telefon, Website oder UID folgen; sonst Empfaenger. Zwei
    solche Firmenbloecke sind mehrdeutig und bleiben beide stehen (die Wahl ist dann leer).
    """
    nummern: set[int] = set()
    firmen: list[list[Zeile]] = []
    for i, zeile in enumerate(zeilen):
        if not zeile.kopf or not _PLZ_RE.match(zeile.text) or len(zeile.text.split()) > 5:
            if _ANREDE_RE.match(zeile.text):
                nummern.add(zeile.nr)
            continue
        block = [zeile]
        for davor in reversed(zeilen[max(0, i - 5):i]):
            t = davor.text
            if davor.seite != zeile.seite or davor.nr in nummern or _daten_in(t) or _LABEL_RE.match(t) \
                    or _PLZ_IN_RE.search(t) or _ist_satz(t) or len(t.split()) > 6 or _arten_in(t):
                break
            block.insert(0, davor)
            if _ANREDE_RE.match(t):
                break
        if len(block) < 2:
            continue
        anrede = next((k for k, z in enumerate(block) if _ANREDE_RE.match(z.text)), None)
        if anrede is not None:
            nummern.update(z.nr for z in block[anrede:])
        elif any(_hat_einrichtung(z.text) for z in block[:-1]):
            firmen.append(block)
        elif block[0].nr > 1:
            # Nur die letzten drei Zeilen: darueber kann der Briefkopf ohne Adresse stehen.
            nummern.update(z.nr for z in block[-3:])
    # Anrede direkt ueber dem Block («Frau» allein auf der Zeile) gehoert dazu.
    stellen = {z.nr: k for k, z in enumerate(zeilen)}
    if len(firmen) == 1:
        block = firmen[0]
        davor = [z for z in zeilen[: stellen[block[0].nr]] if z.nr not in nummern and not _daten_in(z.text)]
        danach = zeilen[stellen[block[-1].nr] + 1: stellen[block[-1].nr] + 3]
        oben = not davor
        kontakt = any(_KONTAKT_RE.match(z.text) for z in danach)
        erste = next(k for k, z in enumerate(block) if _hat_einrichtung(z.text))
        if not kontakt and (not oben or erste > 0):
            nummern.update(z.nr for z in block[erste:])
    return nummern


def _gesperrt(zeilen: list[Zeile], empfaenger: set[int], neu: bool = False) -> set[int]:
    """Zeilen, aus denen nie ein Absender kommt (Empfaenger, Zahlung, Beschriftung, Buchung, Satz)."""
    nummern = set(empfaenger) | (_nie_zeilen(zeilen) if neu else set())
    lohn = any(t.art in _ARBEITGEBER_ARTEN for _, treffer in _titelzeilen(zeilen) for t in treffer)
    for i, zeile in enumerate(zeilen):
        t = zeile.text
        if _ARBEITGEBER_RE.match(t) and not lohn:
            nummern.add(zeile.nr)
        vorige = zeilen[i - 1].text if i else ""
        naechste = zeilen[i + 1].text if i + 1 < len(zeilen) else ""
        beschriftet = _LABEL_RE.match(t) and not _ABSENDER_LABEL_RE.match(t) and not _KONTAKT_RE.match(t)
        zahlung = _ZAHL_RE.search(t) or (_ZAHL_RE.search(vorige) and len(vorige.split()) <= 4)
        buchung = (
            _TAGDATUM_RE.match(t) or _BETRAG_RE.search(t)
            or _TAGDATUM_RE.fullmatch(vorige.strip() or "x")
            or (re.match(r"(CHF|EUR|USD|[+-]\d)", naechste) and len(naechste.split()) <= 3))
        frankatur = any(_FRANKATUR_RE.search(x) for x in (t, vorige, naechste))
        nach_gruss = any(_GRUSS_RE.match(z.text) for z in zeilen[:i] if z.seite == zeile.seite) and not zeile.fuss
        if beschriftet or zahlung or buchung or frankatur or nach_gruss or _ist_satz(t) or t.endswith("."):
            nummern.add(zeile.nr)
    return nummern


def _art_anfang(tokens: list[str]) -> int | None:
    """Stelle des ersten Art-Worts in den Teilen eines Dateinamens."""
    return next((k for k, t in enumerate(tokens) if _arten_in(t)), None)


def _ablagename(datei: str) -> list[str] | None:
    """Teile vor dem Datum eines vollstaendigen Ablagenamens (Absender-Art-JJJJMMTT), sonst None."""
    m = re.fullmatch(r"(.+)-(\d{8})(?:-\d+)?", Path(datei).stem)
    if not m or not _als_datum(int(m[2][:4]), int(m[2][4:6]), int(m[2][6:])):
        return None
    tokens = [t for t in m[1].split("-") if t]
    if any(re.fullmatch(r"Scan\d*", t) for t in tokens):
        return None
    return tokens


def sammle_absender(ablage: Iterable[tuple[str, str]], ohne: Iterable[str] = ()) -> dict[str, str]:
    """{Schluessel: Schreibweise} aus den Dateinamen der Ablage, je mindestens zweimal.

    Der Absender endet vor dem ersten Art-Wort; Teilnamen lehren nichts. `ohne`: Dateinamen,
    die nicht zaehlen (die gerade beurteilte Datei und ihre Kopien).
    """
    return {k: name for k, (name, anzahl) in _zaehle_absender(ablage, ohne).items() if anzahl >= 2}


def _zaehle_absender(ablage: Iterable[tuple[str, str]], ohne: Iterable[str] = ()) -> dict[str, tuple[str, int]]:
    """{Schluessel: (haeufigste Schreibweise, Anzahl Dateien)} aus vollstaendigen Ablagenamen."""
    ausgeschlossen = set(ohne)
    zaehler: dict[str, Counter] = {}
    for _, datei in ablage:
        tokens = None if datei in ausgeschlossen else _ablagename(datei)
        grenze = _art_anfang(tokens) if tokens else None
        if not tokens or not grenze:
            continue
        namen = tokens[:grenze]
        schluessel = sender_key(" ".join(namen))
        if len(schluessel) < 3 or any(_fold(n) in _KEIN_ABSENDER for n in namen[:1]):
            continue
        zaehler.setdefault(schluessel, Counter())["-".join(namen)] += 1
    return {
        k: (sorted(c.items(), key=lambda kv: (-kv[1], len(kv[0]), kv[0]))[0][0], sum(c.values()))
        for k, c in zaehler.items()
    }


@dataclass(frozen=True)
class Bekannt:
    """Ein bekannter Absender mit Herkunft: «alias» (absender.yaml) oder «ablage» (Anzahl Dateien, ohne eigene)."""

    name: str
    herkunft: str
    anzahl: int


@lru_cache(maxsize=4)
def _wissen_ablage(
    ablage: tuple[tuple[str, str], ...], eigene: frozenset[tuple[str, str]]
) -> dict[str, tuple[str, int]]:
    return _zaehle_absender(e for e in ablage if e not in eigene)


def wissen(kontext: Kontext) -> dict[str, Bekannt]:
    """Alles Bekannte nach sender_key; der Alias geht vor. Eigene Ergebnisse (Journal) zaehlen nie."""
    tabelle = {k: Bekannt(name, "ablage", n) for k, (name, n) in _wissen_ablage(kontext.ablage, kontext.eigene).items()}
    tabelle.update({k: Bekannt(name, "alias", 0) for k, name in _aliase(kontext).items()})
    return tabelle


def _bekannte(kontext: Kontext, tolerant: bool = False) -> dict[str, str]:
    """Schreibweisen der Ablage: ab zwei Dateien; mit `ablage_ab_eins` exakt schon ab einer, tolerant weiter ab zwei."""
    genug = 1 if kontext.regeln.ablage_ab_eins and not tolerant else 2
    eintraege = _wissen_ablage(kontext.ablage, kontext.eigene)
    return {k: name for k, (name, n) in eintraege.items() if n >= genug}


def _aliase(kontext: Kontext) -> dict[str, str]:
    """Aliasse nach sender_key; die feste Schreibweise selbst gilt auch als Variante."""
    tabelle = {sender_key(v): v for v in kontext.aliase.values()}
    tabelle.update({sender_key(k): v for k, v in kontext.aliase.items()})
    tabelle.pop("", None)
    return tabelle


def _bekannte_in(text: str, bekannt: dict[str, str], aliase: dict[str, str]) -> list[tuple[str, str, str]]:
    """(Schreibweise, Quelle, Fundstelle) der bekannten Absender in einer Zeile; laengster Treffer gewinnt."""
    worte = [(m.start(), m.end()) for m in _WORT_RE.finditer(_URL_RE.sub(lambda m: " " * len(m.group()), text))]
    funde: list[tuple[int, str, str, str]] = []
    belegt: set[int] = set()
    for n in range(min(7, len(worte)), 0, -1):
        for i in range(len(worte) - n + 1):
            if belegt & set(range(i, i + n)):
                continue
            fundstelle = text[worte[i][0]:worte[i + n - 1][1]]
            if len(sender_key(fundstelle)) < 3:
                continue
            name, quelle = match_sender(fundstelle, bekannt, aliase)
            if quelle != "neu":
                belegt |= set(range(i, i + n))
                funde.append((i, name, quelle, re.sub(r"\s+", " ", fundstelle)))
    return [f[1:] for f in sorted(funde)]


def _domains(text: str) -> list[str]:
    return [m[1].lower().removeprefix("www.") for m in _DOMAIN_RE.finditer(text)]


def _domainwort_in(text: str, wort: str) -> str:
    """Woertliche Stelle, deren zusammengezogene Woerter das Domainwort ergeben (hoechstens vier Woerter)."""
    frei = _URL_RE.sub(lambda m: " " * len(m.group()), text)
    worte = list(_WORT_RE.finditer(frei))
    for n in range(1, 5):
        for i in range(len(worte) - n + 1):
            stueck = frei[worte[i].start():worte[i + n - 1].end()]
            if "".join(_gefaltet(stueck)) == wort:
                return re.sub(r"\s+", " ", stueck)
    return ""


def _zonen(zeilen: list[Zeile], empfaenger: set[int]) -> dict[int, int]:
    """Zone je Zeile: 0 Briefkopf (vor Empfaenger und Titel), 1 uebriger Kopf, 2 Fuss."""
    titel = [z.nr for z, _ in _titelzeilen(zeilen)]
    nach_titel = min(titel, default=None)
    nach_empf = min(empfaenger, default=None)
    grenzen = [n for n in (nach_titel, nach_empf) if n is not None]
    zonen: dict[int, int] = {}
    for z in zeilen:
        if z.seite == 1 and z.kopf and (not grenzen or z.nr < min(grenzen)):
            zonen[z.nr] = 0
        elif z.seite == 1 and (z.nr == nach_titel or z.kopf and (len(grenzen) < 2 or z.nr <= max(grenzen))):
            zonen[z.nr] = 1
        elif z.fuss:
            zonen[z.nr] = 2
    return zonen


def _absender_kandidaten(zeilen: list[Zeile], kontext: Kontext, empfaenger: set[int]) -> list[Fund]:
    funde: list[Fund] = []
    neu = kontext.regeln.absender_neu
    gesperrt = _gesperrt(zeilen, empfaenger, neu)
    nie = empfaenger | _nie_zeilen(zeilen) if neu else empfaenger
    zonen = _zonen(zeilen, empfaenger)
    bekannt, aliase = _bekannte(kontext), _aliase(kontext)
    frei = [z for z in zeilen if z.nr in zonen and z.nr not in gesperrt]
    rollen = ("kopf", "kopf", "fuss")

    def dazu(wert: str, zeile: Zeile, fundstelle: str, quelle: str, stufe: int) -> None:
        zone = zonen[zeile.nr]
        # Gleiche Person hinter einem Namen: die Schreibweise der Ablage oder des Alias gilt.
        name, herkunft = match_sender(fundstelle, bekannt, aliase)
        if herkunft != "neu" and quelle not in ("alias", "ablage"):
            wert = name
        funde.append(Fund(wert, rollen[zone], zeile.nr, fundstelle, quelle, zone * 10 + stufe))

    # 1 Alias, 2 Ablage (auch ueber UID und Domain aus absender.yaml)
    for z in frei:
        for name, quelle, fundstelle in _bekannte_in(_ohne_datum(z.text), bekannt, aliase):
            dazu(name, z, fundstelle, quelle, 1 if quelle == "alias" else 2)
    for z in zeilen:
        if z.nr not in zonen or z.nr in nie or _ZAHL_RE.search(z.text):
            continue
        for m in _UID_RE.finditer(z.text):
            name = kontext.uids.get(m[1] + m[2] + m[3])
            if name:
                funde.append(Fund(name, rollen[zonen[z.nr]], z.nr, m.group(), "uid", zonen[z.nr] * 10 + 1))
        for domain in _domains(z.text):
            name = kontext.domains.get(domain)
            if name:
                funde.append(Fund(name, rollen[zonen[z.nr]], z.nr, domain, "domain-alias", zonen[z.nr] * 10 + 1))

    # 3 Domainwort, das auch im Text steht, oder Firmenname neben einer UID
    for z in zeilen:
        if z.nr not in zonen or z.nr in nie or _ZAHL_RE.search(z.text):
            continue
        for domain in _domains(z.text):
            marken = domain.split(".")[:-1]
            marke = marken[-2] if len(marken[-1]) < 3 and len(marken) > 1 else marken[-1]
            wort = "".join(_gefaltet(marke))
            if len(wort) < 3 or wort in _DOMAIN_FUELL | _KEIN_ABSENDER | _FREEMAIL or _arten_in(marke):
                continue
            for ziel in frei:
                text = _ohne_datum(ziel.text)
                stelle = "" if _PLZ_IN_RE.search(text) else _domainwort_in(text, wort)
                if not stelle:
                    continue
                firma = _firmenname(text)
                im_namen = firma and set(_gefaltet(stelle)) <= set(_gefaltet(firma[1]))
                if firma and (im_namen or zonen[ziel.nr] == 0):  # auch «Langname (KURZ)»
                    dazu(firma[0], ziel, firma[1], "domain", 3)
                else:
                    dazu(_namensform(_WORT_RE.findall(stelle)), ziel, stelle, "domain", 3)
                break
    for i, z in enumerate(zeilen):
        if z.nr not in zonen or not _UID_RE.search(z.text) or z.nr in nie:
            continue
        for nachbar in (z, zeilen[i - 1] if i else z):
            firma = _firmenname(nachbar.text) if nachbar.nr in zonen and nachbar.nr not in gesperrt else None
            if firma and any(w in _RECHTSFORM for w in _WORT_RE.findall(nachbar.text)):
                dazu(firma[0], nachbar, firma[1], "uid-name", 3)
                break

    # 4 Kopfzeile mit Rechtsform oder Behoerde, 5 uebrige Kopf- und Fusszeilen (nur fuer das Modell)
    letzte_behoerde: Fund | None = None
    for z in frei:
        firma = _firmenname(z.text)
        if firma and zonen[z.nr] < 2:
            worte = _WORT_RE.findall(firma[1])
            behoerde = any(_behoerde(w) for w in worte) and len(worte) <= 3
            vorher = letzte_behoerde
            gesamt = len(_WORT_RE.findall(vorher.fundstelle)) + len(worte) if vorher else 0
            if vorher and behoerde and z.nr == vorher.zeile + vorher.fundstelle.count("\n") + 1 and gesamt <= 6 \
                    and not set(_gefaltet(vorher.fundstelle)) & set(_gefaltet(firma[1])) and funde[-1] is vorher:
                # Kanton, Direktion, Amt auf aufeinanderfolgenden Zeilen: ein Absender.
                funde[-1] = letzte_behoerde = Fund(
                    f"{vorher.wert}-{firma[0]}", vorher.rolle, vorher.zeile, f"{vorher.fundstelle}\n{firma[1]}",
                    vorher.quelle, vorher.rang)
                continue
            dazu(firma[0], z, firma[1], "kopfwort", 4)
            letzte_behoerde = funde[-1] if behoerde else None
        elif not firma:
            worte = _WORT_RE.findall(_ohne_datum(z.text))
            if 1 <= len(worte) <= 6 and not _PLZ_IN_RE.search(z.text) and not _arten_in(z.text):
                name = _namensform(worte)
                funde.append(Fund(name, rollen[zonen[z.nr]], z.nr, _ohne_datum(z.text).strip(), "zeile",
                                  zonen[z.nr] * 10 + 5))
        elif neu and _fusszeile(next(i for i, x in enumerate(zeilen) if x.nr == z.nr), zeilen, firma):
            dazu(firma[0], z, firma[1], "fusszeile", 4)      # Rang hinter jedem Kandidaten im Kopf
    if neu:
        funde = [f for f in funde if f.rang % 10 == 5 or _absender_erlaubt(f, kontext)]
        funde = [f for f in funde if f.rang % 10 == 5 or not _versand_neben_anderem(f, funde)]
    return funde


def _waehle_absender(funde: list[Fund]) -> Fund | None:
    """Briefkopf vor Kopf vor Fuss, darin der beste Rang; zwei verschiedene gleichrangige bleiben leer."""
    frei = [f for f in funde if f.rang % 10 < 5]
    if not frei:
        return None
    bester = min(f.rang for f in frei)
    gleich = [f for f in frei if f.rang == bester]
    mengen = [frozenset(_gefaltet(f.wert)) for f in gleich]
    for f, menge in zip(gleich, mengen, strict=True):
        # Dieselbe Einrichtung in kuerzerer Form zaehlt nicht als zweite.
        if all(m <= menge for m in mengen):
            return f
    return None


# --- Kandidaten, Beleg, Wahl --------------------------------------------------------------

def kandidaten(text: str, kontext: Kontext | None = None) -> dict[str, list[Fund]]:
    """Alle Funde je Teil mit Rolle, Zeile, woertlicher Fundstelle und Rang."""
    kontext = kontext or Kontext()
    zeilen = lies_zeilen(text)
    empfaenger = _empfaengerbloecke(zeilen)
    return {
        "absender": sorted(_absender_kandidaten(zeilen, kontext, empfaenger),
                           key=lambda f: (f.rang, f.zeile)),
        "art": sorted(_art_kandidaten(zeilen, kontext.regeln.art_genau), key=lambda f: (f.rang, f.zeile)),
        "datum": sorted(_datum_kandidaten(zeilen, empfaenger, kontext.regeln.datum_neu),
                        key=lambda f: (f.rang, f.zeile)),
    }


def waehle(funde: dict[str, list[Fund]], regeln: Regelwahl | None = None) -> dict[str, Fund | None]:
    """Je Teil ein Fund oder None (im Zweifel leer)."""
    art = _waehle_art(funde.get("art", []))
    waehle_datum = _waehle_datum_neu if (regeln or Regelwahl()).datum_neu else _waehle_datum
    return {
        "absender": _waehle_absender(funde.get("absender", [])),
        "art": art,
        "datum": waehle_datum(funde.get("datum", []), art),
    }


def _steht_im_text(woerter: list[str], text: str) -> bool:
    """Alle (gefalteten) Woerter stehen auf Wortgrenzen im Text."""
    gefaltet = re.sub(r"\s+", " ", _fold(text))
    return bool(woerter) and all(
        re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", gefaltet) for w in woerter)


def pruefe_beleg(teil: str, fund: Fund, text: str, kontext: Kontext | None = None) -> bool:
    """Traut dem Kandidaten nicht: steht die Fundstelle im Text, und ergibt sie genau diesen Wert?"""
    kontext = kontext or Kontext()
    if teil == "datum":
        flach = re.sub(r"\s+", " ", text)
        stellen = [re.sub(r"\s+", " ", st) for st in fund.fundstelle.split("\f")]
        if not all(re.search(r"(?<!\d)" + re.escape(st) + r"(?!\d)", flach) for st in stellen):
            return False
        if fund.quelle == "gekuerzt":
            # Neu abgeleitet aus den woertlichen Fundstellen, nicht aus dem mitgegebenen Wert.
            abgeleitet = _leite_datum_ab(fund.rolle, stellen)[: fund.stellen]
            return (kontext.regeln.datum_neu and fund.stellen in (4, 6, 8) and len(abgeleitet) in (4, 6, 8)
                    and abgeleitet == fund.wert)
        if re.fullmatch(r"\d{4}", fund.wert):
            if kontext.regeln.datum_neu and fund.wert not in {j for _, j in _jahre_im_titel(lies_zeilen(text))}:
                return False
            return fund.fundstelle == fund.wert
        return [d.wert for d in _daten_in(fund.fundstelle)] == [fund.wert]
    if fund.quelle == "uid":
        return fund.fundstelle in text and kontext.uids.get(re.sub(r"\D", "", fund.fundstelle)) == fund.wert
    if fund.quelle == "domain-alias":
        return fund.fundstelle in _domains(text) and kontext.domains.get(fund.fundstelle) == fund.wert
    if fund.quelle == "tolerant":
        # Bekannte Schreibweise, im Text mit Lesefehlern: die Zeile steht im Text und enthaelt den Namen tolerant.
        flach = re.sub(r"\s+", " ", text)
        return (re.sub(r"\s+", " ", fund.fundstelle) in flach and _bekannt_tolerant(fund.wert, kontext) == fund.wert
                and tolerant_im_text(_ohne_rechtsform(_gefaltet(fund.wert)), fund.fundstelle))
    if teil == "art" and fund.quelle == TITEL_FREI:
        # Wortfolge und Ausschluesse neu: dieselbe Suche muss genau diesen einen Titel ergeben.
        neu = _freie_titel(text, kontext) if kontext.regeln.titel_frei else []
        return [(f.wert, f.fundstelle) for f in neu] == [(fund.wert, fund.fundstelle)]
    stellen, werte = _gefaltet(fund.fundstelle), _gefaltet(fund.wert)
    if not werte or not _steht_im_text(stellen, text):
        return False
    if teil == "art":
        treffer = [t for t in _arten_in(fund.fundstelle) if t.fundstelle == fund.fundstelle]
        genau = kontext.regeln.art_genau and fund.rolle == "titel"
        return any(werte == _gefaltet(t.form) or (genau and werte == _gefaltet(_ganzes_wort(t))) for t in treffer)
    if set(werte) <= set(stellen):
        return True
    # Kurzname aus Alias oder Ablage: erlaubt, weil seine Langform (die Fundstelle) belegt ist.
    name, herkunft = match_sender(fund.fundstelle, _bekannte(kontext), _aliase(kontext))
    return herkunft != "neu" and name == fund.wert


def _ohne_rechtsform(woerter: list[str]) -> list[str]:
    return [w for w in woerter if w not in _RECHTSFORM_GEFALTET]


_RECHTSFORM_GEFALTET = frozenset(_fold(w) for w in _RECHTSFORM)
AEHNLICH_TEXT = 0.84        # Wort im Text: Aehnlichkeit ab 0,84 bei hoechstens einem Zeichen Laengenunterschied
AEHNLICH_BEKANNT = 0.9      # bekannter Absender mit Lesefehler: ab 8 Zeichen und 0,9, eindeutig
BEKANNT_MIN_ZEICHEN = 8


def tolerant_im_text(woerter: list[str], text: str) -> bool:
    """Stehen alle (gefalteten, rechtsformfreien) Woerter tolerant gegen Lesefehler im Text?

    Jedes Wort: gleich, ab 5 Buchstaben in den zusammengezogenen Woertern des Textes enthalten, ab 6 Buchstaben
    mit Aehnlichkeit ab 0,84 bei hoechstens einem Zeichen Laengenunterschied; kuerzere Woerter genau.
    """
    if not woerter:
        return False
    im_text = set(_gefaltet(text))
    zusammen = "".join(_gefaltet(text))
    for w in woerter:
        if w in im_text or (len(w) >= 5 and w in zusammen):
            continue
        if len(w) >= 6 and any(
                abs(len(t) - len(w)) <= 1 and difflib.SequenceMatcher(None, w, t).ratio() >= AEHNLICH_TEXT
                for t in im_text):
            continue
        return False
    return True


def _nahe_bekannte(wert: str, kontext: Kontext) -> dict[str, float]:
    """Bekannte Schreibweisen (ab 8 Zeichen) mit Aehnlichkeit ab 0,9 zu `wert`, mit ihrer Aehnlichkeit."""
    schluessel = sender_key(wert)
    if len(schluessel) < BEKANNT_MIN_ZEICHEN:
        return {}
    treffer: dict[str, float] = {}
    for k, v in {**_bekannte(kontext, tolerant=True), **_aliase(kontext)}.items():
        if len(k) >= BEKANNT_MIN_ZEICHEN:
            r = difflib.SequenceMatcher(None, schluessel, k).ratio()
            if r >= AEHNLICH_BEKANNT:
                treffer[v] = max(treffer.get(v, 0.0), r)
    return treffer


def _bekannt_tolerant(wert: str, kontext: Kontext) -> str | None:
    """Bekannte Schreibweise (Alias, Ablage) zu `wert`; mit Lesefehlern ab 8 Zeichen, Aehnlichkeit 0,9, eindeutig."""
    name, herkunft = match_sender(wert, _bekannte(kontext), _aliase(kontext))
    if herkunft != "neu":
        return name
    rang = sorted(_nahe_bekannte(wert, kontext).items(), key=lambda kv: -kv[1])
    if len(rang) == 1 or (len(rang) > 1 and rang[0][1] - rang[1][1] >= 0.03):
        return rang[0][0]
    return None


def _ziffernmix(wert: str) -> bool:
    """Ein Wort mit Ziffern und Buchstaben gemischt («Beispi3l»): kein sauberer Name."""
    return any(re.search(r"\d", w) and re.search(r"[^\W\d_]", w) for w in _WORT_RE.findall(wert))


def _folge_in(woerter: list[str], text: str) -> bool:
    """Die gefalteten Woerter stehen hintereinander (gleiche Schreibweise) im Text."""
    gefaltet, n = _gefaltet(text), len(woerter)
    return n > 0 and any(gefaltet[i:i + n] == woerter for i in range(len(gefaltet) - n + 1))


def _absender_sauber(fund: Fund, text: str, zweit: str | None, kontext: Kontext) -> Fund | None:
    """Absender nur, wenn er bekannt und verankert ist, oder nah beieinander steht und in beiden Lesungen gleich
    geschrieben ist (oder die Domain ihn bestaetigt). Woertlicher OCR-Text kommt nie in den Namen.
    """
    if fund.quelle in ("alias", "ablage", "uid", "domain-alias"):
        return fund
    zeilen = fund.fundstelle.split("\n")
    # Mehr als zwei Zeilen nur als Behoerdenkette (Kanton, Direktion, Amt), jede Zeile mit einem Behoerdenwort.
    if len(zeilen) > 2 and not all(any(_behoerde(w) for w in _WORT_RE.findall(z)) for z in zeilen):
        return None
    bekannt = _bekannt_tolerant(fund.wert, kontext) or _bekannt_tolerant(fund.fundstelle, kontext)
    if bekannt:
        if sender_key(bekannt) == sender_key(fund.wert) and fund.quelle not in ("tolerant",):
            return Fund(bekannt, fund.rolle, fund.zeile, fund.fundstelle, fund.quelle, fund.rang)
        if tolerant_im_text(_ohne_rechtsform(_gefaltet(bekannt)), fund.fundstelle):
            return Fund(bekannt, fund.rolle, fund.zeile, re.sub(r"\s+", " ", fund.fundstelle), "tolerant", fund.rang)
        return None
    if _ziffernmix(fund.wert) or _nahe_bekannte(fund.wert, kontext):
        return None          # fast ein bekannter Name, aber nicht eindeutig: sicher falsch gelesen, nie in den Namen
    if fund.quelle == "domain":
        return fund
    woerter = _ohne_rechtsform(_gefaltet(fund.wert))
    lesungen = [text] + ([zweit] if zweit else [])
    return fund if all(_folge_in(woerter, t) for t in lesungen) else None


def _datum_zulaessig(fund: Fund, kontext: Kontext) -> bool:
    """Kein Datum nach dem Scandatum (sonst heute): Zukunft ist nie das Ausstellungsdatum."""
    grenze = kontext.scandatum or date.today().strftime("%Y%m%d")
    if fund.quelle == "gekuerzt":      # auch das genaue Datum hinter dem Monat oder Jahr liegt nie danach
        return all(d.wert <= grenze[: len(d.wert)] for st in fund.fundstelle.split("\f")
                   for d in _daten_in(re.sub(r"\s+", " ", st)))
    return fund.wert <= grenze[: len(fund.wert)]


# --- Freier Titel (`titel_frei`) ------------------------------------------------------------
# Ein Titel ohne Art-Wort wird Inhalt, wenn keine Art gewaehlt ist. Gesucht wird nur zwischen Anker (Empfaengerblock
# oder Briefdatum) und Gruss, sonst hinter «Betreff». Genau ein Kandidat, sonst leer. Alle Listen: nur Gattungen.

TITEL_FREI = "freier-titel"
TITEL_WORTE = 5
TITEL_BUCHSTABEN = 5        # mindestens ein Wort dieser Laenge
KUERZEL_BIS = 4             # Woerter in Grossbuchstaben bis zu dieser Laenge sind Kuerzel
_BETREFF_RE = re.compile(r"^\s*(?:betreff|betrifft|betr\.|concerne|oggetto|subject)\s*(?::\s*|$)", re.IGNORECASE)
_TITEL_JAHR_RE = re.compile(r"(?<![\w.'/-])(?:19|20)\d{2}(?![\w.'/-])")
_TITEL_ZEICHEN_RE = re.compile(r"[:|@€$%=+;,!?\"()<>«»*_#\t]| {3,}|\d")
_VERBINDER = frozenset({
    "fur", "zur", "zum", "zu", "von", "vom", "der", "des", "die", "das", "den", "dem", "und", "oder", "uber", "auf",
    "an", "am", "bei", "beim", "im", "in", "mit", "ein", "eine", "einen", "einer", "eines", "de", "du", "di", "of",
    "for", "the", "pour", "per"})
_TITEL_NIE_ANFANG = frozenset({
    "wir", "sie", "ich", "ihr", "ihre", "ihren", "unser", "unsere", "bitte", "vielen", "herzlichen", "herzliche",
    "danke", "dank", "mit", "freundliche", "freundlichen", "beste", "viele", "an", "kopie", "beilage", "beilagen",
    "seite", "page", "referenz", "zeichen"})
_TITEL_NIE_WORT = frozenset({
    "vertraulich", "personlich", "einschreiben", "priority", "economy", "total", "summe", "betrag", "position",
    "beschreibung", "menge", "preis", "anzahl", "saldo", "datum", "postfach", "chemin", "route", "rue", "via",
    "avenue", "iban", "nr", "no", "nummer", "chf", "eur", "usd"}) | _KEIN_ABSENDER - _VERBINDER
_STRASSE_ENDE = ("strasse", "str", "gasse", "weg", "platz", "allee", "ring", "quai", "halde", "matte", "rain")


def _ist_adresse(text: str) -> bool:
    return bool(_PLZ_RE.match(text) or _PLZ_IN_RE.search(text) or _HAUSNUMMER_RE.match(text)
                or re.match(r"\s*(postfach|c/o)\b", text, re.IGNORECASE))


def _titelstueck(text: str) -> bool:
    """Kann diese Zeile (ohne «Betreff» und Jahr) ein Titel oder ein Teil davon sein?"""
    worte = _WORT_RE.findall(text)
    if not worte or _TITEL_ZEICHEN_RE.search(text) or text.endswith((".", "-")) or _ist_satz(text):
        return False
    if any(muster.search(text) for muster in (
            _ANREDE_RE, _GRUSS_RE, _KONTAKT_RE, _URL_RE, _BETRAG_RE, _ZAHL_RE, _FRANKATUR_RE, _FRANKATUR_WORT_RE,
            _RUECKSENDE_RE, _LABEL_WORTE)):
        return False
    if _ist_adresse(text) or _daten_in(text) or _arten_in(text) or _zerlegt(text) or _firmenname(text):
        return False
    gefaltet = [_fold(w) for w in worte]
    if set(gefaltet) & _TITEL_NIE_WORT or all(g in MONATE or g in _WOCHENTAGE for g in gefaltet):
        return False
    if any(w in _RECHTSFORM or (len(w) >= 2 and w.isupper() and len(w) <= KUERZEL_BIS) for w in worte):
        return False
    return not any(_einrichtung(w) or _behoerde(w) or (len(g) > 4 and g.endswith(_STRASSE_ENDE))
                   for w, g in zip(worte, gefaltet, strict=True))


def _setzt_fort(erste: str, zweite: str) -> bool:
    """Ein Titel auf zwei Zeilen: die erste endet auf ein Verbindungswort, oder die zweite beginnt klein oder so."""
    a, b = _gefaltet(erste), _gefaltet(zweite)
    return bool(a and b) and (a[-1] in _VERBINDER or b[0] in _VERBINDER or zweite[:1].islower())


def _verbotene_woerter(zeilen: list[Zeile], empfaenger: set[int], anker: int, kontext: Kontext) -> set[str]:
    """Woerter, die nie Teil eines freien Titels sind: Absender, Kopf bis zum Anker, Empfaenger und Anrede."""
    texte = [z.text for i, z in enumerate(zeilen) if i <= anker or z.nr in empfaenger or i == 0]
    for i, z in enumerate(zeilen):
        if _ANREDE_RE.match(z.text):
            texte += [x.text for x in zeilen[i: i + 3] if x is z or _namenszeile(x.text)]
        elif _GRUSS_RE.match(z.text):
            texte.append(z.text)
    for f in _absender_kandidaten(zeilen, kontext, empfaenger):
        if f.rang % 10 < 5:
            texte += [f.wert, f.fundstelle]
    texte += [b.name for b in wissen(kontext).values()]
    return {w for t in texte for w in _gefaltet(t) if len(w) >= 3 and w not in _VERBINDER}


def _freie_titel(text: str, kontext: Kontext) -> list[Fund]:
    """Alle verschiedenen Titel ohne Art-Wort im oberen Teil der Seite 1; gesetzt wird nur, wenn es genau einer ist."""
    zeilen = lies_zeilen(text)
    empfaenger = _empfaengerbloecke(zeilen)
    oben = [z for z in zeilen if z.seite == 1][:TITEL_ZEILEN]
    gruss = next((i for i, z in enumerate(oben) if _GRUSS_RE.match(z.text)), len(oben))
    oben = oben[:gruss]
    briefdaten = {f.zeile for f in _datum_kandidaten(zeilen, empfaenger, kontext.regeln.datum_neu)
                  if f.rolle in ("brief", "beschriftet")}
    anker = max((i for i, z in enumerate(oben) if z.nr in empfaenger or z.nr in briefdaten), default=None)
    verboten = _verbotene_woerter(zeilen, empfaenger, -1 if anker is None else anker, kontext)
    nie = _nie_zeilen(zeilen)

    funde: dict[tuple[str, ...], Fund] = {}
    i = 0
    while i < len(oben):
        betreff = _BETREFF_RE.match(oben[i].text)
        start = i
        if betreff and not oben[i].text[betreff.end():]:
            start += 1                      # «Betreff» allein: der Titel steht darunter
        if start >= len(oben):
            break
        erste = oben[start].text[betreff.end():] if betreff and start == i else oben[start].text
        teile, stellen = [erste], [start]
        if start + 1 < len(oben) and _setzt_fort(erste, oben[start + 1].text):
            teile.append(oben[start + 1].text)
            stellen.append(start + 1)
        i = stellen[-1] + 1
        # Ohne «Betreff»: nur nach dem Anker, nie die Zeile unter dem Logo, nie der Wert einer Beschriftung darueber.
        if not betreff and (anker is None or start <= anker or start <= 1 or oben[start - 1].text.endswith(":")):
            continue
        if any(oben[k].nr in nie or oben[k].nr in empfaenger for k in stellen):
            continue
        ohne_jahr = [re.sub(r"\s{2,}", " ", _TITEL_JAHR_RE.sub("", t)).strip(" -–—/") for t in teile]
        ohne_jahr = [t for t in ohne_jahr if t]
        titel = " ".join(ohne_jahr)
        worte = _WORT_RE.findall(titel)
        if not ohne_jahr or not all(_titelstueck(t) for t in ohne_jahr) or not titel[:1].isupper():
            continue
        gefaltet = _gefaltet(titel)
        if (len(titel.split()) > TITEL_WORTE or max(len(w) for w in worte) < TITEL_BUCHSTABEN
                or gefaltet[0] in _TITEL_NIE_ANFANG or gefaltet[-1] in _VERBINDER or set(gefaltet) & verboten):
            continue
        naechste = zeilen[zeilen.index(oben[stellen[-1]]) + 1:][:1]
        if naechste and (_ist_adresse(naechste[0].text) or _BETRAG_RE.match(naechste[0].text)):
            continue                        # Namenszeile ueber einer Adresse oder Kopf einer Tabelle
        wert = _namensform(worte)
        if wert:
            fundstelle = "\n".join(t.strip() for t in teile)
            funde.setdefault(tuple(gefaltet), Fund(wert, "titel", oben[start].nr, fundstelle, TITEL_FREI, 3))
    return list(funde.values())


def _freier_titel(text: str, zweit: str | None, kontext: Kontext) -> Fund | None:
    """Genau ein Titel; mit zweiter Lesung steht in beiden derselbe, sonst leer."""
    funde = _freie_titel(text, kontext)
    if len(funde) != 1:
        return None
    if zweit and zweit.strip():
        andere = _freie_titel(zweit, kontext)
        if len(andere) != 1 or _gefaltet(andere[0].wert) != _gefaltet(funde[0].wert):
            return None
    return funde[0]


def _titel_ohne_absender(v: Vorschlag) -> None:
    """Teilt der freie Titel ein Wort mit dem gewaehlten Absender (auch aus Modell oder Pruef-Lesung): leer."""
    art, absender = v.gewaehlt.get("art"), v.gewaehlt.get("absender")
    if art is None or absender is None or art.quelle != TITEL_FREI:
        return
    namen = set(_gefaltet(f"{absender.wert} {absender.fundstelle}")) - _VERBINDER
    if namen & set(_gefaltet(art.fundstelle)):
        v.teile["art"] = ""
        del v.gewaehlt["art"]


# --- Zweite Lesung bei Verdacht (`zweite_lesung`, R18) -------------------------------------
# Eine zerlegte Wortmarke («T a l b l i c k») wird nur fuer den Schluesselvergleich zusammengezogen; in den Namen kommt
# die bekannte Schreibweise oder eine saubere Folge, die in beiden Lesungen gleich steht.

_EINZELBUCHSTABEN_RE = re.compile(r"(?<![^\W_])[^\W\d_](?:[ .·]+[^\W\d_]){2,}(?![^\W_])")
_ZEICHEN_IM_WORT_RE = re.compile(r"([^\W\d_]{2,})[.·|!*~^°¦_•¬][^\W\d_]{2,}")
_ABKUERZUNGEN = frozenset({"dr", "med", "dent", "vet", "st", "prof", "dipl", "lic", "iur", "tel", "nr"})
_BEKANNTE_QUELLEN = frozenset({"alias", "ablage", "uid", "domain-alias", "tolerant"})


def _ohne_adressen_und_daten(text: str) -> str:
    text = _URL_RE.sub(lambda m: " " * len(m.group()), text)
    for d in _daten_in(text):
        text = text[: d.anfang] + " " * (d.ende - d.anfang) + text[d.ende:]
    return text


def _zerlegt(text: str) -> bool:
    """Einzelbuchstaben-Folge ab drei, Punkt oder Sonderzeichen im Wort, Ziffern in einem Wort."""
    text = _ohne_adressen_und_daten(text)
    if _EINZELBUCHSTABEN_RE.search(text):
        return True
    if any(_fold(m[1]) not in _ABKUERZUNGEN for m in _ZEICHEN_IM_WORT_RE.finditer(text)):
        return True
    return any(sum(z.isalpha() for z in w) >= 3 and any(z.isdigit() for z in w) for w in _WORT_RE.findall(text))


def _verdachtszeilen(text: str, kontext: Kontext) -> list[tuple[Zeile, int]]:
    """(Zeile, Zone) der zerlegten Zeilen im Kopf, die ein Absender sein koennten."""
    zeilen = lies_zeilen(text)
    # Gesperrt wird nach der zusammengezogenen Zeile, sonst saehe eine Einzelbuchstaben-Folge wie ein Satz aus.
    glatt = [replace(z, text=_EINZELBUCHSTABEN_RE.sub(lambda m: re.sub(r"[ .·]+", "", m.group()), z.text))
             for z in zeilen]
    empfaenger = _empfaengerbloecke(glatt)
    gesperrt, zonen = _gesperrt(glatt, empfaenger, kontext.regeln.absender_neu), _zonen(glatt, empfaenger)
    return [(z, zonen[z.nr]) for z, g in zip(zeilen, glatt, strict=True)
            if zonen.get(z.nr, 2) < 2 and z.nr not in gesperrt and not _PLZ_IN_RE.search(z.text)
            and not _KONTAKT_RE.match(z.text) and not _arten_in(g.text) and _zerlegt(_ohne_datum(z.text))]


def _ist_bekannt(fund: Fund, kontext: Kontext) -> bool:
    return (fund.quelle in _BEKANNTE_QUELLEN
            or match_sender(fund.wert, _bekannte(kontext), _aliase(kontext))[1] != "neu")


def _fast_bekannt(fund: Fund, kontext: Kontext) -> bool:
    return fund.quelle == "tolerant" or (not _ist_bekannt(fund, kontext) and bool(_nahe_bekannte(fund.wert, kontext)))


def _fund_verdacht(fund: Fund, kontext: Kontext) -> bool:
    if fund.quelle in ("uid", "domain-alias"):
        return False
    return _zerlegt(fund.fundstelle) or _fast_bekannt(fund, kontext)


def verdacht(text: str, kontext: Kontext) -> bool:
    """Lohnt sich eine zweite Lesung: eine zerlegte Zeile oder ein fast bekannter Name im Kopf?"""
    if _verdachtszeilen(text, kontext):
        return True
    return any(f.rolle == "kopf" and _fast_bekannt(f, kontext) for f in kandidaten(text, kontext)["absender"])


def _zerlegt_bekannt(text: str, kontext: Kontext) -> list[Fund]:
    """Bekannte Absender in zerlegten Kopfzeilen, ueber den zusammengezogenen Schluessel; laengster Treffer je Zeile."""
    bekannt, aliase = _bekannte(kontext), _aliase(kontext)
    funde: list[Fund] = []
    for zeile, zone in _verdachtszeilen(text, kontext):
        roh = _ohne_datum(zeile.text)
        worte = list(_WORT_RE.finditer(_ohne_adressen_und_daten(roh)))
        fenster = ((i, i + n) for n in range(len(worte), 0, -1) for i in range(len(worte) - n + 1))
        for i, j in fenster:
            stelle = re.sub(r"\s+", " ", roh[worte[i].start(): worte[j - 1].end()])
            if not _zerlegt(stelle) or len(sender_key(stelle)) < 3:
                continue
            name, quelle = match_sender(stelle, bekannt, aliase)
            if quelle != "neu":
                funde.append(Fund(name, "kopf", zeile.nr, stelle, quelle, zone * 10 + (1 if quelle == "alias" else 2)))
                break
    return funde


def _saubere_folge(woerter: list[str], text: str) -> bool:
    """Die gefalteten Woerter stehen hintereinander im Text, und diese Stelle ist nicht zerlegt."""
    worte = [m for m in _WORT_RE.finditer(text) if _fold(m.group())]
    gefaltet, n = [_fold(m.group()) for m in worte], len(woerter)
    return n > 0 and any(gefaltet[i:i + n] == woerter and not _zerlegt(text[worte[i].start(): worte[i + n - 1].end()])
                         for i in range(len(worte) - n + 1))


def _zweite_lesung(fund: Fund | None, text: str, pruef: str, kontext: Kontext) -> tuple[Fund | None, int]:
    """(Absender, Alarm) nach dem Vergleich beider Lesungen.

    Bekannt in einer Lesung (auch zerlegt): die bekannte Schreibweise; verschiedene Bekannte: leer mit Alarm.
    Unbekannt: nur die gleiche saubere Folge in beiden Lesungen. Ohne Pruef-Lesung zaehlt nur Bekanntes.
    """
    bekannte = _zerlegt_bekannt(text, kontext)
    if fund is not None and not _fund_verdacht(fund, kontext):
        bekannte = [f for f in bekannte if f.rang < fund.rang]
        if not bekannte:
            return fund, 0
        fund = None
    elif fund is None and not verdacht(text, kontext):
        return None, 0
    if fund is not None and _ist_bekannt(fund, kontext):
        bekannte.append(fund)
    andere = kandidaten(pruef, kontext)["absender"] if pruef.strip() else []
    aus_pruef = [f for f in andere if f.rolle == "kopf" and f.rang % 10 < 5 and _ist_bekannt(f, kontext)]
    aus_pruef = [f for f in aus_pruef if f.rang == min(g.rang for g in aus_pruef)]
    if pruef.strip():
        aus_pruef += _zerlegt_bekannt(pruef, kontext)
    alle = bekannte + [replace(f, lesung="pruef") for f in aus_pruef]
    if len({sender_key(f.wert) for f in alle}) > 1:
        return None, 1
    if alle:
        # Beide Lesungen zeigen genau denselben fremden Wortlaut: wohl ein Dritter mit aehnlichem Namen.
        if not aus_pruef and fund is not None and fund.quelle == "tolerant" and _saubere_folge(
                _ohne_rechtsform(_gefaltet(fund.fundstelle)), pruef):
            return None, 1
        return alle[0], 0
    kandidat = _waehle_absender(andere)
    if kandidat is not None and kandidat.rolle == "kopf" and not _fund_verdacht(kandidat, kontext):
        sauber = _absender_sauber(kandidat, pruef, text, kontext)
        woerter = _ohne_rechtsform(_gefaltet(kandidat.wert))
        if sauber is not None and all(_saubere_folge(woerter, t) for t in (text, pruef)):
            return replace(sauber, lesung="pruef"), 0
    return None, int(fund is not None)


def _absender_der_regeln(
    fund: Fund | None, text: str, zweit: str | None, pruef: str | None, kontext: Kontext
) -> tuple[Fund | None, int]:
    """(Absender, Alarm): belegt, sauber, erlaubt; mit Pruef-Lesung (`pruef` nicht None) auch dort geprueft."""
    alarm = 0
    if fund is not None:
        sauber = _absender_sauber(fund, text, zweit, kontext) if pruefe_beleg("absender", fund, text, kontext) else None
        if sauber is not None and not (
                _absender_erlaubt(sauber, kontext) and pruefe_beleg("absender", sauber, text, kontext)):
            sauber = None
        alarm = int(sauber is None)
        fund = sauber
    if pruef is None:
        return fund, alarm
    wahl, widerspruch = _zweite_lesung(fund, text, pruef, kontext)
    if wahl is not None and not (_absender_erlaubt(wahl, kontext)
                                 and pruefe_beleg("absender", wahl, _lesetext(wahl, text, pruef), kontext)):
        wahl, widerspruch = None, 1
    return (wahl, 0) if wahl is not None else (None, max(alarm, widerspruch))


def _lesetext(fund: Fund, text: str, pruef: str | None) -> str:
    """Die Lesung, aus der ein Fund stammt: dort wird er belegt."""
    return (pruef or "") if fund.lesung == "pruef" else text


def benenne_text(
    text: str, kontext: Kontext | None = None, zweit: str | None = None, pruef: str | None = None
) -> Vorschlag:
    """Teile und Ordner aus dem Text; jeder Teil mit Beleg oder leer.

    `zweit` ist die zweite Lesung desselben Dokuments (Textebene und OCR); ohne sie gilt die eine Lesung als beide.
    `pruef` ist die Lesung bei Verdacht (leer: gescheitert); ohne den Schalter `zweite_lesung` zaehlt sie nicht.
    """
    kontext = kontext or Kontext()
    pruef = pruef if kontext.regeln.zweite_lesung else None
    v = Vorschlag(kandidaten=kandidaten(text, kontext), pruef=pruef)
    for teil, fund in waehle(v.kandidaten, kontext.regeln).items():
        if teil == "absender":
            fund, alarm = _absender_der_regeln(fund, text, zweit, pruef, kontext)
            v.alarm += alarm
        if fund is None:
            continue
        if teil == "datum" and pruefe_beleg(teil, fund, text, kontext):
            if not _datum_zulaessig(fund, kontext):
                v.alarm += 1
                continue
            if zweit and zweit.strip():
                anders = waehle(kandidaten(zweit, kontext), kontext.regeln)["datum"]
                fund = _einige_lesungen(fund, anders, kontext.regeln.datum_neu)
                if fund is None:
                    continue        # die zwei Lesungen widersprechen sich: leer
        if pruefe_beleg(teil, fund, _lesetext(fund, text, pruef), kontext):
            v.teile[teil] = fund.wert
            v.gewaehlt[teil] = fund
        else:
            v.alarm += 1
    if kontext.regeln.titel_frei and "art" not in v.gewaehlt:
        frei = _freier_titel(text, zweit, kontext)
        if frei is not None:
            v.teile["art"] = frei.wert
            v.gewaehlt["art"] = frei
            _titel_ohne_absender(v)
    _setze_ordner(v, kontext)
    return v


def _setze_ordner(v: Vorschlag, kontext: Kontext, modell_ordner: str = "", einig: bool = False) -> None:
    """Ordner aus den Quellen Ablage (des Absenders), Stichwort und Modell.

    Ohne `einig`: Ablage, sonst Stichwort, sonst unsicher. Mit `einig`: nur, was zwei Quellen nennen.
    Mit `ordner_regel` genuegt die Ablage allein; nennt eine andere Quelle etwas anderes, ist es unsicher.
    """
    if not any(v.teile.values()):
        return
    # Fuer den Ordner zaehlt das ganze Wort der Fundstelle («Stromrechnung»), nicht nur die Art.
    art = v.gewaehlt["art"].fundstelle if "art" in v.gewaehlt else ""
    v.kandidaten["ordner"] = ordner_kandidaten(v.teile["absender"], art, kontext)
    ablage = next((f.wert for f in v.kandidaten["ordner"] if f.rolle == "ablage"), "")
    je_rang = [{f.wert for f in v.kandidaten["ordner"] if f.rang == rang} for rang in (2, 3)]
    stichwort = je_rang[0] or je_rang[1]          # der Absender geht vor der Art
    # Enthaltung und Auffangordner sind keine Quelle.
    modell = "" if modell_ordner == ORDNER_UNSICHER or modell_ordner.startswith("99") else modell_ordner
    if kontext.regeln.ordner_regel and ablage:
        widerspruch = (stichwort and ablage not in stichwort) or modell not in ("", ablage)
        v.ordner = ORDNER_UNSICHER if widerspruch else ablage
    elif einig:
        # Mit Modell zaehlt ein Ordner nur, wenn zwei von drei Quellen ihn nennen (E5, 02-MESSUNG).
        quellen = Counter([q for q in (ablage, modell) if q] + (list(stichwort) if len(stichwort) == 1 else []))
        v.ordner = next((o for o, n in quellen.items() if n >= 2), ORDNER_UNSICHER)
    elif ablage:
        v.ordner = ablage
    else:
        v.ordner = ordner_fuer(v.teile["absender"], art, kontext)


# --- Modell: pruefen, bereinigen, ergaenzen, kombinieren -----------------------------------------

KOMBINATIONEN = ("modell-vor-regel", "regel-vor-modell", "einig-sonst-einzeln")


def _freie_zeilen(text: str, neu: bool = False) -> tuple[list[Zeile], dict[int, int], set[int]]:
    zeilen = lies_zeilen(text)
    empfaenger = _empfaengerbloecke(zeilen)
    gesperrt = _gesperrt(zeilen, empfaenger, neu)
    return zeilen, _zonen(zeilen, empfaenger), gesperrt


def _modell_absender(wert: str, text: str, zweit: str | None, kontext: Kontext) -> Fund | None:
    """Der Absender des Modells: im Kopf, Fuss oder Absenderfeld verankert (nie Empfaenger, Zahlstelle), sauber."""
    fund = _modell_absender_anker(wert, text, zweit, kontext)
    if fund is None or not kontext.regeln.absender_neu:
        return fund
    if not _absender_erlaubt(fund, kontext) or _versand_neben_anderem(fund, kandidaten(text, kontext)["absender"]):
        return None
    return fund


def _modell_absender_anker(wert: str, text: str, zweit: str | None, kontext: Kontext) -> Fund | None:
    namen = [n for n in _WORT_RE.findall(wert) if n not in _RECHTSFORM]
    woerter = _ohne_rechtsform(_gefaltet(wert))
    if not namen or not woerter or len(namen) > 7:
        return None
    zeilen, zonen, gesperrt = _freie_zeilen(text, kontext.regeln.absender_neu)
    frei = [z for z in zeilen if z.nr in zonen and z.nr not in gesperrt]
    rollen = ("kopf", "kopf", "fuss")
    for i, z in enumerate(frei):
        folge = [z]
        if i + 1 < len(frei) and frei[i + 1].nr == z.nr + 1 and frei[i + 1].seite == z.seite:
            folge.append(frei[i + 1])
        for n in range(1, len(folge) + 1):
            stueck = " ".join(f.text for f in folge[:n])
            if not tolerant_im_text(woerter, stueck):
                continue
            exakt = _folge_in(woerter, stueck)
            roh = Fund(_namensform(namen), rollen[zonen[z.nr]], z.nr,
                       re.sub(r"\s+", " ", stueck), "modell", zonen[z.nr] * 10 + 4)
            bekannt = _bekannt_tolerant(wert, kontext) or _bekannt_tolerant(stueck, kontext)
            if bekannt and (exakt or tolerant_im_text(_ohne_rechtsform(_gefaltet(bekannt)), stueck)):
                return Fund(bekannt, roh.rolle, roh.zeile, roh.fundstelle, "tolerant", roh.rang)
            if exakt:
                sauber = _absender_sauber(roh, text, zweit, kontext)
                if sauber is not None:
                    return sauber
    return None


def _modell_art(art: str, regel: Vorschlag, text: str, kontext: Kontext) -> Fund | None:
    if art not in ARTEN:
        return None
    for f in regel.kandidaten.get("art", []):
        if f.quelle == art and pruefe_beleg("art", f, text, kontext):
            return f
    zeilen, _, gesperrt = _freie_zeilen(text)
    for z in zeilen:
        if z.nr in gesperrt:
            continue
        for t in _arten_in(z.text):
            if t.art == art:
                f = Fund(_namensform(_WORT_RE.findall(t.form)), "text", z.nr, t.fundstelle, t.art, 5)
                if pruefe_beleg("art", f, text):
                    return f
    return None


def _modell_datum_neu(ziel: str, regel: Vorschlag, text: str, kontext: Kontext, art: Fund | None) -> Fund | None:
    """Das Datum des Modells steht in einer zulaessigen Rolle; gesetzt wird, was diese Stufe hergibt (nie genauer)."""
    funde = regel.kandidaten.get("datum", [])
    for stufe in _stufen_neu(funde, art is not None and art.quelle in AUSZUG_ARTEN):
        roh = {d.wert for f in stufe for d in _daten_in(re.sub(r"\s+", " ", f.fundstelle))}
        roh |= {f.wert for f in stufe if f.rolle == "jahr"}
        for f in stufe:
            periode = _lies_periode(f.fundstelle) if f.rolle == "periode" else None
            roh |= {periode[0]} if periode else set()
        if not any(w.startswith(ziel) or (len(w) < len(ziel) and ziel.startswith(w)) for w in roh):
            continue
        fund = _stufe_wert(stufe, funde)
        if fund is None or not (fund.wert.startswith(ziel) or ziel.startswith(fund.wert)):
            return None
        return fund if pruefe_beleg("datum", fund, text, kontext) and _datum_zulaessig(fund, kontext) else None
    return None


def _modell_datum(
    datum: str, regel: Vorschlag, text: str, kontext: Kontext, art: Fund | None = None
) -> Fund | None:
    """«JJJJ-MM-TT» oder «JJJJ-MM»: genau so im Dokument, Rolle nicht in NIE_DOKUMENTDATUM, nicht nach dem Scan."""
    m = re.fullmatch(r"(\d{4})-(\d{2})(?:-(\d{2}))?", datum)
    if not m:
        return None
    ziel = m[1] + m[2] + (m[3] or "")
    if kontext.regeln.datum_neu:
        return _modell_datum_neu(ziel, regel, text, kontext, art)
    for f in regel.kandidaten.get("datum", []):
        if (f.wert.startswith(ziel) and len(f.wert) == 8 and f.rolle not in NIE_DOKUMENTDATUM
                and f.rolle != "jahr" and pruefe_beleg("datum", f, text, kontext) and _datum_zulaessig(f, kontext)):
            return f
    return None


def _modell_funde(
    felder: dict[str, str], regel: Vorschlag, text: str, zweit: str | None, kontext: Kontext,
    modus: str = "modell-vor-regel",
) -> tuple[dict[str, Fund | None], int]:
    """Die Teile aus der Antwort des Modells, jeder gegen den Text geprueft; (Funde, Alarme fuer verworfene)."""
    funde: dict[str, Fund | None] = {"absender": None, "art": None, "datum": None}
    alarm = 0
    versuche = (
        ("absender", felder.get("absender", ""), lambda w: _modell_absender(w, text, zweit, kontext)),
        ("art", felder.get("art", ""), lambda w: _modell_art(w, regel, text, kontext)),
        ("datum", felder.get("datum", ""), lambda w: _modell_datum(
            w, regel, text, kontext, _kombiniere_teil(modus, "art", regel.gewaehlt.get("art"), funde["art"]))),
    )
    for teil, wert, pruefung in versuche:
        if not wert:
            continue
        fund = pruefung(wert)
        if teil == "absender" and fund is not None and regel.pruef is not None and _fund_verdacht(fund, kontext):
            fund, _ = _zweite_lesung(fund, text, regel.pruef, kontext)
            fund = fund if fund is not None and _absender_erlaubt(fund, kontext) else None
        if fund is not None and not pruefe_beleg(teil, fund, _lesetext(fund, text, regel.pruef), kontext):
            fund = None
        funde[teil] = fund
        alarm += fund is None
    if funde["datum"] and zweit and zweit.strip():
        anders = waehle(kandidaten(zweit, kontext), kontext.regeln)["datum"]
        funde["datum"] = _einige_lesungen(funde["datum"], anders, kontext.regeln.datum_neu)
    return funde, alarm


def _einig(teil: str, a: Fund, b: Fund) -> bool:
    if teil == "absender":
        return sender_key(a.wert) == sender_key(b.wert)
    if teil == "datum":
        return a.wert[:6] == b.wert[:6]
    return a.wert == b.wert


def _kombiniere_teil(modus: str, teil: str, regel: Fund | None, modell: Fund | None) -> Fund | None:
    if regel and modell and regel.quelle == TITEL_FREI:
        return modell          # der freie Titel gilt nur, wenn keine Art gewaehlt ist
    if modus == "modell-vor-regel":
        return modell or regel
    if modus == "regel-vor-modell":
        return regel or modell
    if regel and modell:
        return regel if _einig(teil, regel, modell) else None
    return regel or modell


def kombiniere(
    regel: Vorschlag,
    felder: dict[str, str] | None,
    text: str,
    kontext: Kontext | None = None,
    modus: str = "einig-sonst-einzeln",
    *,
    zweit: str | None = None,
    modell_ordner: bool = False,
) -> Vorschlag:
    """Verbindet das Ergebnis der Regeln mit der Antwort des Modells, Teil fuer Teil.

    Jeder Teil des Modells wird zuerst gegen den Text geprueft (Anker, saubere Schreibweise, Datum nicht nach dem
    Scan); was nicht besteht, ist leer und zaehlt als Alarm. Ohne Antwort gilt das Ergebnis der Regeln.
    Ordner: mit `modell_ordner` nur, was zwei von Ablage, Stichwort und Modell nennen; sonst wie bei den Regeln.
    """
    if modus not in KOMBINATIONEN:
        raise ValueError("Kombination unbekannt")
    kontext = kontext or Kontext()
    if felder is None:
        return regel
    modell, alarm = _modell_funde(felder, regel, text, zweit, kontext, modus)
    v = Vorschlag(kandidaten=dict(regel.kandidaten), alarm=regel.alarm + alarm, pruef=regel.pruef)
    for teil in TEILE:
        wahl = _kombiniere_teil(modus, teil, regel.gewaehlt.get(teil), modell[teil])
        if wahl is not None:
            v.teile[teil] = wahl.wert
            v.gewaehlt[teil] = wahl
    _titel_ohne_absender(v)
    erlaubt = {k for k, _ in (kontext.kategorien or waehle_kategorien(o for o, _ in kontext.ablage))}
    gewuenscht = felder.get("ordner", "") if modell_ordner and felder.get("ordner", "") in erlaubt else ""
    _setze_ordner(v, kontext, gewuenscht, einig=modell_ordner)
    return v


# --- Themenordner ---------------------------------------------------------------------------
# Eigene Zuordnung nur hier; done_category_for_filename (Cloudweg) bleibt, wie es ist.

Kategorien = tuple[tuple[str, tuple[str, ...]], ...]

# Allgemeine Arten entscheiden nie allein: jede Branche verschickt sie.
ALLGEMEINE_ARTEN = frozenset({
    "rechnung", "mahnung", "quittung", "vertrag", "bestaetigung", "kuendigung", "kostenvoranschlag",
    "praemienrechnung", "invoice", "reminder", "receipt", "contract", "quote", "termination", "reference"})
# Vierbuchstabige Staemme, die auch am Anfang oder Ende eines Worts zaehlen.
FESTE_STAEMME = frozenset({"bank", "zins", "arzt", "miet", "heiz"})
# Krankenversicherung und Krankenkasse sind dasselbe.
_GLEICHBEDEUTEND = {"krankenversicherung": "krankenkasse", "krankenversicherungen": "krankenkasse",
                    "krankenversicherer": "krankenkasse"}
_GEMEINSAMES_ENDE = ("versicherungen", "versicherung", "kasse", "verwaltung", "bank")


def _ordnerwoerter(text: str) -> list[str]:
    """Woerter fuer den Stichwortvergleich: klein, Umlaute ausgeschrieben (ein Ortsname
    mit Umlaut trifft kein gleich gefaltetes Stichwort ohne Umlaut).

    «Kranken- und Unfallversicherung» wird zu Krankenversicherung und Unfallversicherung ergaenzt.
    """
    worte = [w for w in re.split(r"[^a-z0-9]+", _umlaute(text).lower()) if w]
    for i in range(1, len(worte) - 1):
        if worte[i] == "und":
            for ende in _GEMEINSAMES_ENDE:
                if worte[i + 1].endswith(ende) and not worte[i - 1].endswith(ende):
                    worte[i - 1] += ende
                    break
    return [_GLEICHBEDEUTEND.get(w, w) for w in worte]


def _trifft_wort(stichwort: str, wort: str) -> bool:
    if stichwort == wort:
        return True
    if len(stichwort) >= 5 or stichwort in FESTE_STAEMME:
        return wort.startswith(stichwort) or wort.endswith(stichwort)
    return False


def _ordner_nach_stichwort(text: str, kategorien: Kategorien) -> list[tuple[str, str]]:
    """(Ordner, Stichwort) aller Treffer; ein kuerzeres Stichwort im laengeren Treffer zaehlt nicht."""
    worte = _ordnerwoerter(text)
    treffer: list[tuple[str, str, frozenset[int]]] = []
    for ordner, stichwoerter in kategorien:
        for stichwort in stichwoerter:
            folge = [w for w in re.split(r"[^a-z0-9]+", _umlaute(stichwort).lower()) if w]
            if not folge or "-".join(folge) in ALLGEMEINE_ARTEN:
                continue
            for i in range(len(worte) - len(folge) + 1):
                fenster = worte[i:i + len(folge)]
                if _trifft_wort(folge[0], fenster[0]) if len(folge) == 1 else folge == fenster:
                    treffer.append((ordner, "".join(folge), frozenset(range(i, i + len(folge)))))
    return [
        (ordner, wort) for ordner, wort, stellen in treffer
        if not any(stellen <= s and wort != w and wort in w for _, w, s in treffer)
    ]


def waehle_kategorien(ordnernamen: Iterable[str]) -> Kategorien:
    """Beispiel oder eingebaute Liste, je nachdem, welche zu den Unterordnern der Ablage passt (Vorgabe: Beispiel)."""
    vorhanden = set(ordnernamen)
    beispiel_datei = PROJECT_DIR / "categories.yaml.example"
    beispiel = load_categories(beispiel_datei) if beispiel_datei.is_file() else DONE_CATEGORIES_DEFAULT
    passt = [len(vorhanden & {k for k, _ in liste}) for liste in (beispiel, DONE_CATEGORIES_DEFAULT)]
    return DONE_CATEGORIES_DEFAULT if passt[1] > passt[0] else beispiel


def _ordner_aus_ablage(absender: str, kontext: Kontext, erlaubt: set[str]) -> str:
    """Ordner, in dem die Ablage diesen Absender fuehrt: mindestens 2 Dateien und mindestens 80 %."""
    schluessel = sender_key(absender)
    zaehler: Counter = Counter()
    for ordner, datei in kontext.ablage:
        if (ordner, datei) in kontext.eigene:
            continue
        tokens = _ablagename(datei)
        grenze = _art_anfang(tokens) if tokens else None
        if tokens and grenze and schluessel and sender_key(" ".join(tokens[:grenze])) == schluessel:
            zaehler[ordner] += 1
    if not zaehler:
        return ""
    ordner, anzahl = zaehler.most_common(1)[0]
    genug = anzahl >= 2 and anzahl * 5 >= sum(zaehler.values()) * 4
    return ordner if genug and ordner in erlaubt else ""


def ordner_kandidaten(absender: str, art: str, kontext: Kontext) -> list[Fund]:
    """Alle Ordner mit Grund: Ablage (1), Stichwort im Absender (2), Stichwort in der Art (3)."""
    kategorien = kontext.kategorien
    if kategorien is None:
        kategorien = waehle_kategorien(o for o, _ in kontext.ablage)
    ziele = tuple(
        (k, worte) for i, (k, worte) in enumerate(kategorien)
        if not k.startswith("99") and not (i == len(kategorien) - 1 and not worte))
    funde = []
    aus_ablage = _ordner_aus_ablage(absender, kontext, {k for k, _ in ziele})
    if aus_ablage:
        funde.append(Fund(aus_ablage, "ablage", 0, absender, "ablage", 1))
    for rang, text in ((2, absender), (3, art)):
        for ordner, stichwort in _ordner_nach_stichwort(text, ziele):
            funde.append(Fund(ordner, "stichwort", 0, text, stichwort, rang))
    return funde


def ordner_fuer(absender: str, art: str, kontext: Kontext) -> str:
    """Themenordner, wenn der beste Grund genau einen nennt; sonst `unsicher` (nie geraten, nie 99_…)."""
    funde = ordner_kandidaten(absender, art, kontext)
    bester = min((f.rang for f in funde), default=0)
    ziele = {f.wert for f in funde if f.rang == bester}
    return ziele.pop() if len(ziele) == 1 else ORDNER_UNSICHER


# --- Name ---------------------------------------------------------------------------------

SCAN_WOERTER = frozenset({
    "scan", "swiftscan", "img", "image", "dokument", "document", "doc", "file", "pdf", "seite", "page"})


def ist_scandatum_name(stem: str) -> bool:
    """Besteht der Name nur aus Ziffern, Trennzeichen und Scan-Woertern?"""
    return all(w.lower() in SCAN_WOERTER for w in re.findall(r"[^\W\d_]+", stem))


def scandatum(stem: str) -> str:
    """Erstes Kalenderdatum im Dateinamen als JJJJMMTT, sonst leer."""
    for muster, folge in (
        (r"(?<!\d)(\d{4})[-._ ]?(\d{2})[-._ ]?(\d{2})(?!\d)", (1, 2, 3)),
        (r"(?<!\d)(\d{2})[-._ ](\d{2})[-._ ](\d{4})(?!\d)", (3, 2, 1)),
    ):
        for m in re.finditer(muster, stem):
            wert = _als_datum(*(int(m[k]) for k in folge))
            if wert:
                return wert
    return ""


def _datumsform(teile: dict[str, str]) -> str:
    """Das Datum, wie es im Namen steht: ein Tag nur neben Absender und Art, sonst der Monat desselben Datums (F2).

    Der Cloudweg lernt Absender aus Namen, die auf -JJJJMMTT enden; ein Teilname darf nie so enden, ein Name mit
    freiem Titel (Inhalt ohne Art-Wort) auch nicht.
    """
    datum = teile.get("datum", "")
    if len(datum) == 8 and not (teile.get("absender") and _arten_in(teile.get("art", ""))):
        return datum[:6]
    return datum


def bilde_name(teile: dict[str, str], alter_stem: str) -> str:
    """Dateiname nach der einen Konvention, nur aus belegten Teilen; ein Datum allein ergibt keinen Namen.

    `alter_stem` fliesst nicht ein (R16); die Signatur bleibt fuer die Aufrufer.
    """
    if not (teile.get("absender") or teile.get("art")):
        return ""
    werte = [w for w in (teile.get("absender"), teile.get("art"), _datumsform(teile)) if w]
    name = sanitize_filename(_umlaute("-".join(werte)) + ".pdf")
    if not all(teile.get(t) for t in TEILE) and re.search(r"-\d{8}$", name[: -len(".pdf")]):
        return ""       # ein Teilname, der auf acht Ziffern endet, saehe vollstaendig aus
    return name


def pruefe_name(name: str, vorschlag: Vorschlag, text: str, alter_stem: str, kontext: Kontext | None = None) -> bool:
    """Letzte Pruefung am fertigen Namen: er besteht genau aus den belegten Teilen, ohne Rest."""
    if not name.endswith(".pdf"):
        return False
    if not (vorschlag.teile.get("absender") or vorschlag.teile.get("art")):
        return False
    rest = name[: -len(".pdf")]
    for teil in TEILE:
        wert = vorschlag.teile.get(teil)
        if not wert:
            continue
        fund = vorschlag.gewaehlt.get(teil)
        if fund is None or fund.wert != wert or not pruefe_beleg(
                teil, fund, _lesetext(fund, text, vorschlag.pruef), kontext):
            return False
        form = _datumsform(vorschlag.teile) if teil == "datum" else wert
        stueck = sanitize_filename(_umlaute(form) + ".pdf")[: -len(".pdf")]
        if rest != stueck and not rest.startswith(stueck + "-"):
            return False
        rest = rest[len(stueck):].removeprefix("-")
    return rest == ""
