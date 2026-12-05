"""Datum und Abrechnungszeitraum aus gelesenem Text, nach Regeln (Plan 02-14, fuer lokal_probe.py).

Monatsnamen werden deutsch, franzoesisch, italienisch und englisch erkannt, auch mit Lesefehlern («AugList»,
«Aug ust», «Auqust»), wenn der Treffer eindeutig ist. Je Seite kann es zwei Lesungen geben (gespeicherter Text und
eingebetteter PDF-Text): die erste gilt; die zweite hilft, wo die erste nichts Gueltiges hat oder nur ein
verlesenes Wort. Reine Funktionen: kein Netz, kein Modell, keine Ausgabe.
"""

from __future__ import annotations

import datetime
import difflib
import re
from collections.abc import Sequence
from typing import NamedTuple

DATUM_SEITEN = 2                  # so viele erste Seiten mit Text werden gelesen
KOPF_ZEILEN = 29                  # «Ort, Datum» ohne «den» gilt nur im Kopf (03-05x: 15 → 29, Testset G1)
BRIEFKOPF_ZEILEN = 15             # Kopf fuer den Ort einer Ortszeile und das Datum allein (Rang 5, 03-05p)
BIS_WOERTER = 3                   # «bis» schliesst nur ein Datum aus, das hoechstens so viele Woerter danach steht
AEHNLICH_AB = 0.75                # Aehnlichkeit eines verlesenen Monatsnamens
UNSCHARF_AB = 5                   # kuerzere Woerter nur genau («Mai», «Juni»)

DEUTSCH = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
           "November", "Dezember")
_NAMEN = (
    ("januar", "janner", "january", "janvier", "gennaio"),
    ("februar", "feber", "february", "fevrier", "febbraio"),
    ("marz", "maerz", "march", "mars", "marzo"),
    ("april", "avril", "aprile"),
    ("mai", "may", "maggio"),
    ("juni", "june", "juin", "giugno"),
    ("juli", "july", "juillet", "luglio"),
    ("august", "aout", "agosto"),
    ("september", "septembre", "settembre"),
    ("oktober", "october", "octobre", "ottobre"),
    ("november", "novembre"),
    ("dezember", "december", "decembre", "dicembre"),
)
_VOLL = {name: nr for nr, namen in enumerate(_NAMEN, 1) for name in namen}
_KURZ = {"jan": 1, "janv": 1, "gen": 1, "feb": 2, "febr": 2, "fevr": 2, "mar": 3, "mrz": 3, "apr": 4, "avr": 4,
         "mag": 5, "jun": 6, "giu": 6, "jul": 7, "juil": 7, "lug": 7, "aug": 8, "ago": 8, "sep": 9, "sept": 9,
         "set": 9, "okt": 10, "oct": 10, "ott": 10, "nov": 11, "dez": 12, "dec": 12, "dic": 12}
# Woerter, die einem Monat aehnlich sehen, aber keiner sind.
_KEINE = frozenset({"jaguar", "martin", "marke", "markt", "marge", "magie", "junior", "julia", "julian",
                    "augusta", "auguste", "march-", "maria", "mario", "marc", "apropos", "dezember-"})
_AKZENTE = str.maketrans("äöüéèêàâîôûáíóúìòùç", "aoueeeaaiouaiouiouc")


def monat(wort: str) -> tuple[int, bool] | None:
    """(Monatszahl, genau geschrieben) oder None. Abkuerzungen gelten nur genau."""
    roh = wort.strip().rstrip(".")
    glatt = roh.lower().translate(_AKZENTE)
    kurz_geschrieben = glatt in _KURZ and len(glatt) <= 4
    if glatt in _VOLL:
        return _VOLL[glatt], True
    if kurz_geschrieben:
        return _KURZ[glatt], True
    zusammen = glatt.replace(" ", "")
    if zusammen != glatt and zusammen in _VOLL:       # «Aug ust»
        return _VOLL[zusammen], False
    if len(zusammen) < UNSCHARF_AB or not zusammen.isalpha() or zusammen in _KEINE:
        return None
    werte = {name: difflib.SequenceMatcher(None, zusammen, name).ratio() for name in _VOLL
             if name[0] == zusammen[0] and abs(len(name) - len(zusammen)) <= 2}
    beste = max(werte.values(), default=0.0)
    if beste < AEHNLICH_AB:
        return None
    # Eindeutig: alle gleich guten Treffer meinen denselben Monat.
    monate = {_VOLL[name] for name, wert in werte.items() if wert >= beste - 0.02}
    return (monate.pop(), False) if len(monate) == 1 else None


# --- Daten -------------------------------------------------------------------------------------------------------

_JAHR = r"(?:19|20)\d\d"
# Ein Monatswort, auch durch ein Leerzeichen zerrissen.
_WORT = r"[A-Za-zÄÖÜäöüéèûàìòù]{2,10}(?:[ ][a-zäöüéèûàìòù]{1,6})?\.?"
# «15, Oktober»: ein Komma statt des Punkts gilt nur vor einem Monatswort (Lesefehler, 03-05p)
_TAG = r"(?:1er|1°|\d{1,2}(?:\.|,(?=\s?[A-Za-zÄÖÜäöü]))?)"
_DATUM_ZAHL = re.compile(rf"(?<![\d.])(\d{{1,2}})\.\s?(\d{{1,2}})\.\s?({_JAHR})(?!\d)")
_DATUM_ISO = re.compile(rf"(?<!\d)({_JAHR})-(\d\d)-(\d\d)(?!\d)")
_DATUM_WORT = re.compile(rf"(?<![\d.])({_TAG})\s*({_WORT})\s+({_JAHR})(?!\d)")
DATUM_ROH = (rf"(?:\d{{1,2}}\.\s?\d{{1,2}}\.\s?{_JAHR}|{_JAHR}-\d\d-\d\d|{_TAG}\s*{_WORT}\s+{_JAHR})")


class Fund(NamedTuple):
    rang: int          # je kleiner, desto verlaesslicher
    wert: object
    genau: bool        # kein Monatswort musste erraten werden


def daten_in(text: str) -> list[tuple[str, bool, int, int]]:
    """(JJJJMMTT, genau, Anfang, Ende) aller vollstaendigen, echten Kalenderdaten in Lesefolge."""
    roh = [(m.start(), m.end(), m[3], int(m[2]), m[1], True) for m in _DATUM_ZAHL.finditer(text)]
    roh += [(m.start(), m.end(), m[1], int(m[2]), m[3], True) for m in _DATUM_ISO.finditer(text)]
    for m in _DATUM_WORT.finditer(text):
        if gefunden := monat(m[2]):
            tag = "1" if m[1].startswith(("1er", "1°")) else m[1].rstrip(".,")
            roh.append((m.start(), m.end(), m[3], gefunden[0], tag, gefunden[1]))
    daten = []
    for anfang, ende, jahr, monat_, tag, genau in sorted(roh):
        try:
            wert = datetime.date(int(jahr), monat_, int(tag)).strftime("%Y%m%d")
        except ValueError:
            continue
        daten.append((wert, genau, anfang, ende))
    return daten


# Rang 1 und 2: Beschriftungen eines Datums.
_ETIKETTEN = (
    re.compile(r"(?i)\b(?:rechnungs|ausstellungs|ausstell|beleg)\s?-?datum\b|\bdate de (?:la )?facture\b|"
               r"\bdata (?:della )?fattura\b"),
    # Nicht als Spaltenkopf einer Tabelle («Datum  Buchungstext  Betrag»): danach mindestens zwei Woerter ohne Ziffer
    # bis zum Zeilenende (03-05p; der Wert darunter ist eine Buchung, kein Dokumentdatum).
    re.compile(r"(?i)(?<![\w-])datum\b(?!(?:[\s|:]+[^\W\d_][\w.]*){2,}\s*$)"),
)
_ORT = r"(?:\d{4,5}\s+)?[A-ZÄÖÜ][\w.’'/-]*(?:[ -][A-ZÄÖÜa-z(][\w.’'()/-]*){0,3}"
_ORT_DEN = re.compile(rf"^\s*{_ORT},\s*(?:den|le|il)\s+({DATUM_ROH})\s*\.?$")
_ORT_DATUM = re.compile(rf"^\s*{_ORT},\s*({DATUM_ROH})\s*$")
# Zeilen, deren Datum nie das Datum des Dokuments ist. Fuer die Zeile darueber gilt das ganze Muster; auf der
# eigenen Zeile zaehlt seit 03-05x nur ein Ausloeser vor dem Datum (`_ausloeser`), «bis» nur direkt vor einem Datum.
_NIE = re.compile(
    r"(?i)\bbis\b|zahlbar|zahlungsziel|zu bezahlen|fällig|faellig|\bfrist|\bgeboren|\bgeb\.|geburt|gestorben|"
    r"\bgest\.|\btodes|†|gültig|gueltig|periode|zeitraum|\bseit\b|\bab dem\b|\bvom\b.*\d.*\ban\b|échéance|"
    r"scadenza|\bné[e]?\b|\bnato\b|"
    # Datum eines frueheren Schreibens, auf das geantwortet wird.
    r"\bihr(?:e|es|em)?\s+(?:schreiben|brief|nachricht|anfrage|zeichen)|votre (?:lettre|courrier)|vostra lettera")
_NIE_OHNE_BIS = re.compile(_NIE.pattern.replace(r"\bbis\b|", "", 1))
_BIS = re.compile(r"(?i)\bbis\b")


# Rang 5 (03-05p): «Ort, Datum» am Zeilenende, wo `_ORT_DATUM` nicht greift (hinter dem Kopf, weil die Texterkennung die
# rechte Spalte nach der linken liest, oder mit einer zweiten Spalte auf derselben Zeile). Gilt nur, wenn der Ort im
# Briefkopf steht (Absender- oder Empfaengeradresse); sonst bleibt es `kopf` bzw. `frei`.
_ORT_ENDE = re.compile(r"((?:[A-ZÄÖÜ][\w.’'-]*[ -]){0,2}[A-ZÄÖÜ][\w’'-]+),\s*(?:(?:den|le|il)\s+)?$")


def _ort_im_kopf(zeilen: list[str], i: int, anfang: int, ende: int) -> bool:
    """Ob das einzige Datum der Zeile `i` nach «Ort,» am Zeilenende steht und der Ort im Kopf vorkommt."""
    zeile = zeilen[i]
    if zeile[ende:].strip(" .") or not (m := _ORT_ENDE.search(zeile[:anfang])):
        return False
    kopf = " ".join(z for n, z in enumerate(zeilen[:BRIEFKOPF_ZEILEN]) if n != i).casefold()
    woerter = re.split(r"[ -]", m[1])
    for n in range(1, len(woerter) + 1):                  # «Gallen», «St. Gallen»: der kuerzeste Schluss genuegt
        ort = " ".join(woerter[-n:]).casefold()
        if len(ort) >= 3 and re.search(rf"(?<![\w]){re.escape(ort)}(?![\w])", kopf):
            return True
    return False


def _allein_im_kopf(zeile: str, i: int, anfang: int, ende: int) -> bool:
    """Ein Datum mit Monatswort allein auf einer Kopfzeile («15. November 2025», «, 1. Oktober 2025»): Rang 5 (03-05p).
    Zahlendaten allein sind oft Tabellenzeilen eines Auszugs und bleiben frei."""
    return i < BRIEFKOPF_ZEILEN and not zeile[:anfang].strip(" ,.;:|") and not zeile[ende:].strip(" .") \
        and bool(re.search(r"[^\W\d_]{3,}", zeile[anfang:ende]))


def _zeilen(text: str) -> list[str]:
    return [z.strip() for z in text.splitlines() if z.strip()]


# Grund eines `_NIE`-Treffers fuer die Kandidaten (03-05s); die Reihenfolge entscheidet bei mehreren.
_NIE_GRUENDE = (
    ("ihr_schreiben", re.compile(r"(?i)\bihr(?:e|es|em)?\s+(?:schreiben|brief|nachricht|anfrage|zeichen)|"
                                 r"votre (?:lettre|courrier)|vostra lettera")),
    ("faellig", re.compile(r"(?i)\bbis\b|zahlbar|zahlungsziel|zu bezahlen|fällig|faellig|\bfrist|échéance|scadenza")),
    ("geburt", re.compile(r"(?i)\bgeboren|\bgeb\.|geburt|\bné[e]?\b|\bnato\b")),
    ("tod", re.compile(r"(?i)gestorben|\bgest\.|\btodes|†")),
    ("gueltig", re.compile(r"(?i)gültig|gueltig")),
    ("periode", re.compile(r"(?i)periode|zeitraum|\bseit\b|\bab dem\b|\bvom\b.*\d.*\ban\b")),
)
LESUNGEN = ("gelesen", "pdftext")


class Kandidat(NamedTuple):
    """Ein Datumsfund der ersten Seiten (03-05s): Beobachtung, keine Wahl.

    `rang` 1–5 wie `Fund` (Beschriftung, Datum-Wort, «Ort, den», «Ort,» im Kopf, seit 03-05p Rang 5: «Ort,» am
    Zeilenende mit Ort aus dem Kopf oder ausgeschriebenes Datum allein auf einer Kopfzeile), «frei» fuer ein
    vollstaendiges Datum ohne Beschriftung und ausserhalb einer Ortszeile, None fuer ausgeschlossene.
    `ausgeschlossen`: Grund aus `_NIE` (`faellig`, `ihr_schreiben`, …), `spanne` (zwei Daten auf der Zeile) oder
    `kopf` (Ortszeile hinter `KOPF_ZEILEN`, Ort nicht im Kopf). `seite` 1-basiert, `zeile` Index in `_zeilen` des
    Seitentexts, `lesung` `gelesen` (Text der Aufbereitung) oder `pdftext` (eingebetteter Text). Kein Auszug: wer
    die Zeile braucht, liest sie dort.
    """
    wert: str
    rang: int | str | None
    seite: int
    zeile: int
    lesung: str
    genau: bool
    ausgeschlossen: str = ""
    gewaehlt: bool = False

    def als_daten(self) -> dict[str, object]:
        return dict(self._asdict())


def _nie_grund(zeile: str) -> str:
    return next((name for name, muster in _NIE_GRUENDE if muster.search(zeile)), "nie")


def _ausloeser(zeile: str) -> int | None:
    """Anfang des ersten Ausloesers aus `_NIE` auf der eigenen Zeile; None ohne. «bis» zaehlt nur, wenn hoechstens
    `BIS_WOERTER` Woerter danach ein Datum beginnt (03-05x, G1 `faellig_nur_bis`=3)."""
    stellen = [m.start() for m in (_NIE_OHNE_BIS.search(zeile),) if m]
    anfaenge = [a for _d, _g, a, _e in daten_in(zeile)]
    stellen += [m.start() for m in _BIS.finditer(zeile)
                if any(a >= m.end() and len(zeile[m.end():a].split()) <= BIS_WOERTER for a in anfaenge)]
    return min(stellen) if stellen else None


def _vor_dem_ausloeser(zeile: str, p: int) -> bool:
    """Ob ein Datum der Zeile ganz vor dem Ausloeser an `p` steht und nicht eine Spanne «Datum bis Datum» beginnt
    (03-05x, G1 `faellig_wort_nach_datum`=5: der Ausloeser gehoert zur anderen Spalte)."""
    vorne = [e for _d, _g, _a, e in daten_in(zeile) if e <= p]
    if not vorne:
        return False
    return not (_BIS.match(zeile, p) and re.fullmatch(r"[\s\-–]*", zeile[max(vorne):p]))


def _kandidaten_seite(seitentext: str) -> list[tuple[int, int, Fund | None, str, str, bool]]:
    """Alle Datumsfunde einer Seite in Lesefolge: (Zeile, Anfang, Fund oder None, Wert, Ausschluss/«frei», genau).

    Die Funde (`Fund`) entstehen an genau denselben Stellen wie bis 03-05s in `_datumsfunde`; die uebrigen Daten
    (ausgeschlossen, frei) kommen nur hinzu.
    """
    zeilen = _zeilen(seitentext)
    aus: list[tuple[int, int, Fund | None, str, str, bool]] = []
    belegt: set[tuple[int, int]] = set()          # (Zeile, Anfang) schon als Fund gezaehlt

    def rest_der_zeile(i: int, grund: str) -> None:
        for d, genau, anfang, _ in daten_in(zeilen[i]):
            if (i, anfang) not in belegt:
                belegt.add((i, anfang))
                aus.append((i, anfang, None, d, grund, genau))

    ortszeilen: set[int] = set()                  # Zeilen mit «Ort, Datum» oder «Ort, den Datum»
    for i, zeile in enumerate(zeilen):
        if (p := _ausloeser(zeile)) is not None:
            if not _vor_dem_ausloeser(zeile, p):
                rest_der_zeile(i, _nie_grund(zeile))
                continue
            # Nur die Daten ab dem Ausloeser sind ausgeschlossen; die Zeile gilt bis davor (03-05x).
            for d, genau, anfang, _e in daten_in(zeile):
                if anfang >= p and (i, anfang) not in belegt:
                    belegt.add((i, anfang))
                    aus.append((i, anfang, None, d, _nie_grund(zeile), genau))
            zeile = zeile[:p].rstrip()
        if _ORT_DATUM.match(zeile) or _ORT_DEN.match(zeile):
            ortszeilen.add(i)
        davor = zeilen[i - 1] if i else ""
        # «zahlbar bis» allein auf der Zeile darueber gilt fuer das Datum darunter; eine Zeile mit Ziffern
        # («Behandlungsperiode: Oktober 2025») ist keine solche Beschriftung (03-05p).
        if _NIE.search(davor) and not re.search(r"\d", davor):
            rest_der_zeile(i, _nie_grund(davor))
            continue
        for rang, etikett in enumerate(_ETIKETTEN, 1):
            treffer = etikett.search(zeile)
            if not treffer:
                continue
            rest = zeile[treffer.end():]
            daten = daten_in(rest)
            ort = (i, treffer.end() + daten[0][2]) if daten else None
            if not daten and not re.search(r"\d", rest) and i + 1 < len(zeilen) \
                    and re.fullmatch(DATUM_ROH, zeilen[i + 1]):
                daten = daten_in(zeilen[i + 1])           # Beschriftung und Wert auf zwei Zeilen
                ort = (i + 1, daten[0][2]) if daten else None
            if daten:
                belegt.add(ort)
                aus.append((ort[0], ort[1], Fund(rang, daten[0][0], daten[0][1]), daten[0][0], "", daten[0][1]))
            break
        alle = daten_in(zeile)
        if len(alle) != 1:                                # zwei Daten auf einer Zeile: eine Spanne
            rest_der_zeile(i, "spanne")
            continue
        d, genau, anfang, ende = alle[0]
        if m := _ORT_DEN.match(zeile):
            for wert, g, _, _ in daten_in(m[1]):
                aus.append((i, anfang, Fund(3, wert, g), wert, "", g))
            belegt.add((i, anfang))
        elif i < KOPF_ZEILEN and (m := _ORT_DATUM.match(zeile)):
            for wert, g, _, _ in daten_in(m[1]):
                aus.append((i, anfang, Fund(4, wert, g), wert, "", g))
            belegt.add((i, anfang))
        elif (i, anfang) not in belegt:
            belegt.add((i, anfang))
            if _ort_im_kopf(zeilen, i, anfang, ende) or _allein_im_kopf(zeile, i, anfang, ende):
                aus.append((i, anfang, Fund(5, d, genau), d, "", genau))
            else:
                aus.append((i, anfang, None, d, "kopf" if _ORT_DATUM.match(zeile) else "frei", genau))
    # Rang 5 fuer die einzige Ortszeile der Seite hinter dem Kopf, wenn die Seite sonst keinen Fund hat (03-05x, G1
    # `kopf_einzige_ortszeile`=3, `kopf_ohne_besseren`=3).
    if len(ortszeilen) == 1 and not any(t[2] is not None for t in aus):
        aus = [(i, a, Fund(5, w, genau), w, "", genau) if g == "kopf" and i in ortszeilen else (i, a, f, w, g, genau)
               for i, a, f, w, g, genau in aus]
    return aus


def _datumsfunde(seitentext: str) -> list[Fund]:
    """Die Funde einer Seite fuer die Wahl: die gefilterte Sicht auf `_kandidaten_seite` (seit 03-05s)."""
    return [f for _i, _a, f, _w, _g, _genau in _kandidaten_seite(seitentext) if f is not None]


def datum_seiten(seiten: Seiten) -> list[int]:
    """Die Seiten (1-basiert), die `datum_nach_regel` liest: die ersten `DATUM_SEITEN` mit Text."""
    paare = [(s, "") if isinstance(s, str) else s for s in seiten]
    return [nr for nr, p in enumerate(paare, 1) if p[0].strip() or p[1].strip()][:DATUM_SEITEN]


def datum_kandidaten(seiten: Seiten) -> list[Kandidat]:
    """Alle Datumsfunde der ersten `DATUM_SEITEN` Seiten beider Lesungen (03-05s), in Seiten-, Lesungs- und
    Lesefolge, je Stelle einmal. `gewaehlt` traegt der Fund, den `datum_nach_regel` nimmt (gleiche Regel wie
    `_waehle`); ohne Regelwert traegt ihn keiner. Die Wahl aendert sich dadurch nicht."""
    paare = [(s, "") if isinstance(s, str) else s for s in seiten]
    roh: list[tuple[int, int, int, int, Fund | None, str, str, bool]] = []
    benutzt: list[tuple[int, int]] = []           # (Seite, Lesung), deren Funde in die Wahl eingehen
    for nr in datum_seiten(seiten):
        je = [_kandidaten_seite(text) for text in paare[nr - 1]]
        for lesung, liste in enumerate(je):
            roh += [(nr, lesung, i, a, f, w, g, genau) for i, a, f, w, g, genau in liste]
        a = [t[2] for t in je[0] if t[2] is not None]
        b = [t[2] for t in je[1] if t[2] is not None]
        zweite = not a or (b and not any(f.genau for f in a) and any(f.genau for f in b))
        benutzt.append((nr, 1 if zweite and b else 0))
    wahl = datum_nach_regel(seiten)
    beste: set[tuple[int, int, int, int]] = set()
    if wahl:
        funde = [(t, t[4]) for t in roh if t[4] is not None and (t[0], t[1]) in benutzt]
        rang = min(f.rang for _t, f in funde)
        oben = [(t, f) for t, f in funde if f.rang == rang]
        if any(f.genau for _t, f in oben):
            oben = [(t, f) for t, f in oben if f.genau]
        beste = {t[:4] for t, f in oben if f.wert == wahl}
    aus: dict[tuple[int, int, int, int], Kandidat] = {}
    for t in sorted(roh, key=lambda t: t[:4]):
        nr, lesung, i, a, f, wert, grund, genau = t
        frueher = aus.get(t[:4])                  # dieselbe Stelle: der bessere Rang bleibt
        if frueher is not None and (f is None or not isinstance(frueher.rang, int) or f.rang >= frueher.rang):
            continue
        aus[t[:4]] = Kandidat(wert, f.rang if f else ("frei" if grund == "frei" else None), nr, i,
                              LESUNGEN[lesung], genau, "" if f or grund == "frei" else grund, t[:4] in beste)
    return list(aus.values())


# --- Zeitraum ----------------------------------------------------------------------------------------------------
# Wert: (von, bis) als (Jahr, Monat).

Zeitraum = tuple[tuple[int, int], tuple[int, int]]

_BEZUG = re.compile(
    r"(?i)monat|periode|zeitraum|abrechnung|abgerechnet|lohn|gehalt|salär|salaer|prämie|praemie|rechnung|auszug|"
    r"leistung|période|periodo|\bmois\b|\bmese\b|décompte|decompte|facture|fattura|salaire|salario|statement")
# Nur unmittelbar oder ueber ein Bindewort: sonst machte ein verlesener Monat («Abrechnung Xgst 2026») ein Jahr.
_JAHRESBEZUG = re.compile(
    r"(?i)\b(?:\w*jahr(?:es\w*)?|\w*prämie\w*|\w*praemie\w*|\w*abrechnung|\w*auszug|année|anno|periode|période)\b"
    r"\s*:?\s*(?:(?:für|fuer|per|pour|de|del)\s+(?:das\s+)?(?:jahr\s+)?)?"
    r"(20\d\d)(?![\d./-]|\s*(?:CHF|EUR|Fr\.))")
_KEIN_ZEITRAUM = re.compile(
    r"(?i)zahlbar|zahlungsziel|fällig|faellig|\bfrist|geboren|\bgeb\.|geburt|gestorben|gültig|gueltig|échéance|"
    r"scadenza|\bseit\b|ihr schreiben|kündbar|kuendbar")
# Rang 6 (03-05x-P): ab wann eine Police oder ein Vertrag gilt; nur fuer `jahr_ab_nach_regel`.
_AB_ETIKETT = (
    r"(?:\b(?:gültig|gueltig)\s+ab\b|\b(?:versicherungs|vertrags)beginn\b|"
    r"\bbeginn\s+(?:der\s+versicherung|des\s+vertrag(?:e?s)?)\b|"
    r"\bdébut\s+(?:du\s+contrat|de\s+l['’]assurance)\b|\bvalable\s+(?:dès|à\s+partir\s+du)(?!\w)|"
    r"\binizio\s+(?:del\s+contratto|dell['’]assicurazione)\b|\bvalido\s+dal\b)")
_AB = re.compile(rf"(?i)(?:(?P<etikett>{_AB_ETIKETT})|\bab\b)\s*:?\s*(?:(?:ab|am|per|dem|den|le|il)\s+)*")
_AB_ZEILE_DAVOR = re.compile(rf"(?i){_AB_ETIKETT}\s*:?$")
# `_KEIN_ZEITRAUM` ohne «gueltig», dazu Woerter fuer ein Ende; «gueltig» zaehlt nur als «gueltig ab».
_KEIN_JAHR_AB = re.compile(
    _KEIN_ZEITRAUM.pattern.replace("gültig|gueltig|", "", 1)
    + r"|ungültig|ungueltig|erlisch|aufgehoben|annul|(?:gültig|gueltig)(?!\s+ab\b)")
_TRENNER = r"\s*(?:-|–|—|\bbis(?:\s+(?:zum|und mit))?\b|\bau\b|\bà\b|\bal\b|\bto\b)\s*"
_MONAT_JAHR = re.compile(rf"(?<![\w.])({_WORT})\s*['’]?\s*({_JAHR})(?!\d|\.\d)")
_ZAHL_JAHR = re.compile(rf"(?<![\d./])(0?[1-9]|1[0-2])\s?[./]\s?({_JAHR})(?!\d|[./]\d)")
# Zwei Monate verbinden auch «Juni/Juli» und «Mai und Juni».
_TRENNER_MONAT = rf"(?:{_TRENNER}|\s*(?:/|&|\bund\b|\bet\b)\s*)"
_MONATSSPANNE = re.compile(rf"(?<![\w.])({_WORT})\s*(?:({_JAHR}))?{_TRENNER_MONAT}({_WORT})\s*({_JAHR})(?!\d)")
# «12/2026» ist oft eine Nummer: es gilt nur neben einem Wort, das wirklich einen Zeitraum meint, nie nach «Nr.».
_ZAHL_BEZUG = re.compile(
    r"(?i)monat|periode|période|periodo|zeitraum|abrechnung|lohn|gehalt|salär|salaer|prämie|praemie|\bmois\b|"
    r"\bmese\b|salaire|salario")
_NUMMER_DAVOR = re.compile(r"(?i)(?:\bnr|\bno|nummer|\bref|referenz|#)\.?\s*:?\s*$")


def _monatswort(wort: str) -> tuple[int, bool] | None:
    """Das letzte Monatswort eines Fundes: davor kann ein anderes Wort mitgefangen sein («Monat August»)."""
    if gefunden := monat(wort):
        return gefunden
    teile = wort.split()
    return monat(teile[-1]) if len(teile) > 1 else None


def _spanne_aus_daten(zeile: str) -> tuple[Zeitraum, bool] | None:
    """Zwei volle Daten mit «bis» oder Strich dazwischen («vom 1.7.2026 bis 30.9.2026»)."""
    daten = daten_in(zeile)
    for (a, genau_a, _, ende_a), (b, genau_b, anfang_b, _) in zip(daten, daten[1:], strict=False):
        if re.fullmatch(_TRENNER, zeile[ende_a:anfang_b]) and a <= b:
            return ((int(a[:4]), int(a[4:6])), (int(b[:4]), int(b[4:6]))), genau_a and genau_b
    return None


def _monatsangaben(zeile: str) -> list[tuple[Zeitraum, bool]]:
    """Monatsspannen oder einzelne «Monat Jahr» einer Zeile, ohne die Monate voller Daten."""
    for datum in reversed(daten_in(zeile)):
        zeile = zeile[:datum[2]] + " | " + zeile[datum[3]:]
    for m in _MONATSSPANNE.finditer(zeile):
        von, bis = _monatswort(m[1]), _monatswort(m[3])
        if von and bis:
            jahr_bis = int(m[4])
            jahr_von = int(m[2]) if m[2] else jahr_bis - (von[0] > bis[0])
            if (jahr_von, von[0]) <= (jahr_bis, bis[0]):
                return [(((jahr_von, von[0]), (jahr_bis, bis[0])), von[1] and bis[1])]
    funde = []
    for m in _MONAT_JAHR.finditer(zeile):
        if gefunden := _monatswort(m[1]):
            wert = (int(m[2]), gefunden[0])
            funde.append(((wert, wert), gefunden[1]))
    funde += [(((int(m[2]), int(m[1])), (int(m[2]), int(m[1]))), True) for m in _ZAHL_JAHR.finditer(zeile)
              if not _NUMMER_DAVOR.search(zeile[:m.start()])]
    return funde


def _nur_zahlen(zeile: str) -> bool:
    """Ob die Zeile ihren Monat nur als Zahl nennt."""
    return bool(_ZAHL_JAHR.search(zeile)) and not any(_monatswort(m[1]) for m in _MONAT_JAHR.finditer(zeile))


def _jahr_ab(zeile: str, davor: str) -> int | None:
    """Das Jahr, ab dem nach dieser Zeile etwas gilt: Datum hinter einem Ausloeser aus `_AB`; Monat oder blosses
    Jahr nur hinter einem eindeutigen Etikett. Eine Spanne «ab … bis …» nennt keinen Beginn allein."""
    if _KEIN_JAHR_AB.search(zeile) or (not daten_in(davor) and _KEIN_JAHR_AB.search(davor)):
        return None
    if _AB_ZEILE_DAVOR.search(davor) and re.fullmatch(DATUM_ROH, zeile) and (daten := daten_in(zeile)):
        return int(daten[0][0][:4])                       # Beschriftung und Wert auf zwei Zeilen
    for m in _AB.finditer(zeile):
        rest = zeile[m.end():]
        daten = daten_in(rest)
        if daten and daten[0][2] == 0:
            return None if _spanne_aus_daten(rest) else int(daten[0][0][:4])
        if not m["etikett"]:
            continue
        if (wort := _MONAT_JAHR.match(rest)) and _monatswort(wort[1]):
            return int(wort[2])
        if jahr := re.match(rf"({_JAHR})(?![\d./-]|\s*(?:CHF|EUR|Fr\.))", rest):
            return int(jahr[1])
    return None


def _zeitraumfunde(seitentext: str, ab_jahr: bool = False) -> list[Fund]:
    """Rang: 1 Spanne mit Bezug, 2 Monat mit Bezug, 3 Spanne ohne Bezug, 4 Zeile nur «Monat Jahr», 5 Jahr; mit
    `ab_jahr` dazu 6 «gueltig ab», «Versicherungsbeginn» und aehnlich als ganzes Jahr (03-05x-P)."""
    zeilen = _zeilen(seitentext)
    funde = []
    for i, zeile in enumerate(zeilen):
        davor = zeilen[i - 1] if i else ""
        if ab_jahr and (jahr := _jahr_ab(zeile, davor)):
            funde.append(Fund(6, ((jahr, 1), (jahr, 12)), True))
        if _KEIN_ZEITRAUM.search(zeile):
            continue
        if _KEIN_ZEITRAUM.search(davor) and not daten_in(davor):
            continue
        # Bei Spalten steht die Beschriftung ueber dem Wert.
        spalte = bool(_BEZUG.search(davor)) and not re.search(r"\d", davor) and len(davor.split()) <= 4
        bezug = bool(_BEZUG.search(zeile)) or spalte
        if spanne := _spanne_aus_daten(zeile):
            funde.append(Fund(1 if bezug else 3, spanne[0], spanne[1]))
            continue
        angaben = _monatsangaben(zeile)
        nur_zahl = _nur_zahlen(zeile)
        if nur_zahl and not (_ZAHL_BEZUG.search(zeile) or (spalte and _ZAHL_BEZUG.search(davor))):
            continue
        for wert, genau in angaben:
            mehrere = wert[0] != wert[1]
            if bezug:
                funde.append(Fund(1 if mehrere else 2, wert, genau))
            elif mehrere:
                funde.append(Fund(3, wert, genau))
            # Auch am Zeilenanfang vor Komma oder Doppelpunkt: «August 2026, Preis: …».
            elif re.fullmatch(rf"{_WORT}\s*{_JAHR}|\d{{1,2}}\s?[./]\s?{_JAHR}", zeile) or re.match(
                    rf"{_WORT}\s*{_JAHR}\s*[,:]", zeile):
                funde.append(Fund(4, wert, genau))
        if not angaben and not daten_in(zeile) and (m := _JAHRESBEZUG.search(zeile)):
            funde.append(Fund(5, ((int(m[1]), 1), (int(m[1]), 12)), True))
    return funde


# --- Beide Lesungen, Auswahl -------------------------------------------------------------------------------------

Seiten = Sequence[str | tuple[str, str]]


def _waehle(seiten: Seiten, finde) -> object | None:
    """Der verlaesslichste Fund der ersten Seiten; None ohne Fund oder bei Widerspruch im besten Rang.

    Je Seite gilt die erste Lesung. Die zweite gilt, wo die erste nichts findet oder nur mit geratenem
    Monatswort, die zweite aber ein richtig geschriebenes hat.
    """
    paare = [(s, "") if isinstance(s, str) else s for s in seiten]
    funde: list[Fund] = []
    for erste, zweite in [p for p in paare if p[0].strip() or p[1].strip()][:DATUM_SEITEN]:
        a, b = finde(erste), finde(zweite)
        if not a or (b and not any(f.genau for f in a) and any(f.genau for f in b)):
            a = b or a
        funde += a
    if not funde:
        return None
    rang = min(f.rang for f in funde)
    beste = [f for f in funde if f.rang == rang]
    # Richtig geschriebene Monatswoerter gehen verlesenen vor.
    if any(f.genau for f in beste):
        beste = [f for f in beste if f.genau]
    werte = {f.wert for f in beste}
    return werte.pop() if len(werte) == 1 else None


def datum_nach_regel(seiten: Seiten) -> str:
    """Das beschriftete Datum der ersten Seiten als JJJJMMTT; leer, wenn keines da ist oder sich die
    verlaesslichsten widersprechen (dann entscheidet das Modell).
    """
    return _waehle(seiten, _datumsfunde) or ""


def zeitraum_nach_regel(seiten: Seiten) -> Zeitraum | None:
    """Abrechnungsmonat oder Zeitraum der ersten Seiten, sonst None."""
    return _waehle(seiten, _zeitraumfunde)


def jahr_ab_nach_regel(seiten: Seiten) -> Zeitraum | None:
    """Das Jahr, ab dem eine Police oder ein Vertrag gilt, als ganzes Jahr; der Aufrufer prueft die Klasse. None
    ohne Fund, bei zwei verschiedenen Jahren oder wenn eine der gelesenen Seiten einen Zeitraum besseren Rangs
    nennt (auch einen widerspruechlichen). Nie aus dem Briefdatum.
    """
    paare = [(s, "") if isinstance(s, str) else s for s in seiten]
    if any(_zeitraumfunde(text) for nr in datum_seiten(seiten) for text in paare[nr - 1]):
        return None
    return _waehle(seiten, lambda text: _zeitraumfunde(text, ab_jahr=True))


def lese_zeitraum(wert: str) -> Zeitraum | None:
    """Die Angabe des Modells: «2026-08», «2026-07 bis 2026-09», «2025» oder in Worten. Sonst None."""
    t = re.sub(r"\s+", " ", str(wert or "")).strip(" .")
    if re.fullmatch(_JAHR, t):
        return (int(t), 1), (int(t), 12)
    iso = rf"({_JAHR})-(0[1-9]|1[0-2])(?:-\d\d)?"
    if m := re.fullmatch(rf"{iso}(?:\s*(?:bis|-|–|/)\s*{iso})?", t):
        von = (int(m[1]), int(m[2]))
        bis = (int(m[3]), int(m[4])) if m[3] else von
        return (von, bis) if von <= bis else None
    if spanne := _spanne_aus_daten(t):
        return spanne[0]
    angaben = _monatsangaben(t)
    return angaben[0][0] if len(angaben) == 1 else None


def zeitraum_text(zeitraum: Zeitraum) -> str:
    """«August-2026», «Juli-September-2026», «November-2025-Januar-2026» oder «2025»."""
    (jahr_von, von), (jahr_bis, bis) = zeitraum
    if jahr_von == jahr_bis:
        if (von, bis) == (1, 12):
            return str(jahr_von)
        if von == bis:
            return f"{DEUTSCH[von - 1]}-{jahr_von}"
        return f"{DEUTSCH[von - 1]}-{DEUTSCH[bis - 1]}-{jahr_bis}"
    return f"{DEUTSCH[von - 1]}-{jahr_von}-{DEUTSCH[bis - 1]}-{jahr_bis}"


def zeitraum_iso(zeitraum: Zeitraum) -> str:
    (jahr_von, von), (jahr_bis, bis) = zeitraum
    if jahr_von == jahr_bis and (von, bis) == (1, 12):
        return str(jahr_von)
    a, b = f"{jahr_von}-{von:02d}", f"{jahr_bis}-{bis:02d}"
    return a if a == b else f"{a} bis {b}"


def ohne_zeitraum(titel: str, zeitraum: Zeitraum) -> str:
    """Der Titel ohne die Monate und Jahre, die der Zeitraum ohnehin nennt."""
    jahre = {str(zeitraum[0][0]), str(zeitraum[1][0])}
    rest = [w for w in re.split(r"[\s]+", titel)
            if w.strip(".,()-–/") not in jahre and not monat(w.strip(".,()-–/"))]
    text = " ".join(rest)
    return re.sub(r"(?i)(?:^|\s)(?:vom|von|bis|für|fuer|im|-|–)(?=\s*$)", "", text).strip(" -–,/")
