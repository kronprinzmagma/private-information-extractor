r"""Nutzer-Korrekturen aus der Pruefoberflaeche zaehlen (Planung 03-05n, Auswertung vor der Vereinheitlichung).

So zaehlst du (im eigenen Terminal, nie in einer Claude-Sitzung auf echten Daten):

    python ablage_benennen.py korrekturen "$ABLAGE"
    python ablage_benennen.py korrekturen "$ABLAGE" --probe     # Selbstmessung (03-05n): Felder wie der Nutzer

Liest nur die Ereignisse im Arbeitsbereich (keine Datei unter der Wurzel, kein Modell, kein Netz) und schreibt nichts
ausser dem Arbeitsbereich, falls er fehlt. Gezaehlt werden die Bewegungen mit `quelle: pruefen-ui` (Q-2, Korrektur
`wie: nutzer`): je Dokument der Stand vor der ersten Korrektur gegen den Stand nach der letzten. Am Bildschirm stehen
nur Zahlen und feste Woerter, nie Namen, Titel oder Pfade.

Felder (aus Pfad und Name `[Absender]-[Inhalt]-[Datum].pdf`): `absender` (Absender-Teil des Namens), `art` (Inhalt bzw.
Titel), `datum` (Datumsteil am Ende), `themenordner`, `absenderordner`, `name` (ganzer Name). Seit 03-05v kein Feld
`jahr` (keine Jahresordner, Entscheid 2026-11-30); ein Jahresordner direkt im Themenordner ist nie ein
Absenderordner, und ein Dokument, an dem nur ein Jahresordner geaendert wurde, ist keine Korrektur.
Wo der Absender im Namen endet, ist nicht eindeutig; es gilt der laengste passende Hinweis aus neuem und altem
Absenderordner und dem Absender der Felder, sonst das erste Wort. Datum: acht Ziffern am Ende, sonst ein Zeitraum aus
Monaten, Jahren, Quartalen am Ende; eine Jahreszahl davor gehoert zum Inhalt.

Art der Aenderung je Feld (erste passende): `war_leer`, `geleert`, `gross_klein` (nur Gross-/Kleinschreibung),
`schreibweise` (gleiche Woerter nach Faltung: Umlaute, Bindestriche, Zeichen), `rechtsform` (Absender gleich ohne
AG/GmbH/Schweiz …), `ocr` (gleich nach Ausgleich typischer OCR-Stoerungen: «di.gi.tec», l/1/I, O/0,
rn/m, cl/d, Umlaut-Zerfall),
`umgestellt` (gleiche Woerter, andere Reihenfolge), `gekuerzt` / `praezisiert` (nur
Datum: ein Datum ist Anfang des anderen), `teilweise` (Wort ergaenzt oder entfernt, mindestens ein Wort gleich),
`anders` (kein Wort gleich).

Als Regel erklaerbar je geaendertem Feld: `normierung` (gross_klein, schreibweise, rechtsform: ohne Entscheid),
`folgt_absender` (Absenderordner =
neuer Absender), `je_firma` (mindestens zwei Dokumente hat der Nutzer beim selben neuen Absender aktiv auf denselben neuen
Wert geaendert, beim Datum dieselbe Art der Aenderung: eine Regel je Firma bzw. Art deckt sie; unveraenderte
Werte zaehlen nicht, der Nutzer hat nicht alles vereinheitlicht), sonst `einzeln`.
Datum getrennt: `fehlte` (nicht im Namen; davon nicht gelesen = Feld ungueltig, bzw. gelesen, aber nicht im Namen),
`falsch` (anderes Datum). `Selbst machbar`: Aenderungen, die das Werkzeug mit vorhandenem
Wissen (Normierung, Absenderordner aus Absender, Nutzer-Korrekturen je Firma, gelesenes Datum) selbst
haette machen koennen.
Entscheide: je Firma (Absender, Absenderordner, Themenordner) und je Firma und Art (Art, Datum) die Zahl
verschiedener Ziele statt der Zahl der Korrekturen.

Datum Ursache (03-05s, Zeile direkt nach `Datum:`): je vom Nutzer geaendertem Datum (`fehlte` und `falsch`) die erste
passende Ursache, Nutzer-Wert N (kuerzer als acht Ziffern: als Anfang): `falscher_kandidat` (N ist unter den
Datumskandidaten, auch ausgeschlossen oder frei; gewaehlt wurde ein anderes; davon `ausgeschlossen`, `frei`,
`widerspruch` = Regel leer, `tieferer_rang` = die Regel nahm einen besseren Rang), `parsing` (N steht in lockerer Form
im gelesenen Text: zweistelliges Jahr, Leerzeichen oder Schraegstrich, Monatswort, «1er», ueber zwei Zeilen),
`lesefehler` (ein Kandidat weicht nur um eine typische Ziffernverwechslung ab, oder der Text nach Ausgleich von
l/I/O neben Ziffern bzw. ein verlesenes Monatswort ergibt N), `fehlend` (N steht in keiner Form im Text der ersten
Seiten), sonst `unbekannt` (kein Ereignis und kein gespeicherter Text). Kandidaten aus dem Ereignis
`datumskandidaten`; fehlt es (Dokumente vor 05s), nachgerechnet aus `text/<sha>.txt` und dem eingebetteten Text
(`nachgerechnet=`, Weg unbekannt). Fuer die falschen: `weg_regel/weg_modell/weg_zweiter_blick/weg_unbekannt` und
`einig_aber_falsch` (das gewaehlte, falsche Datum ist bei mindestens zwei Lesern belegt: Uebereinstimmung sichert die
Lesung, nicht die Wahl) bzw. `einigkeit_unbekannt`. Dafuer liest `korrekturen` neben den Ereignissen den gespeicherten
Text im Arbeitsbereich und den eingebetteten Text der betroffenen Dateien (nur lesen, nie schreiben).

Datum Ausschluss (03-05p, Zeile direkt nach `Datum Ursache:`): `davon_ausgeschlossen` je Grund des Ausschlusses
(`faellig`, `ihr_schreiben`, `geburt`, `tod`, `gueltig`, `periode`, `spanne`, `kopf`, `nie`), dazu
`regel_jetzt_wie_nutzer`/`regel_jetzt_anders`: was `datum_nach_regel` mit dem heutigen Code auf dem gespeicherten Text
waehlt (nur Dokumente mit Text). Bei nachgerechneten Dokumenten gelten auch die Gruende nach heutigem Code.
"""

from __future__ import annotations

import dataclasses
import posixpath
import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import ablage_benennen as ab
import ablage_entscheidung as en
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_umzug as um
import lokal_benennen_kopien as lbk
import lokal_datum as ld
from dok_namer import SENDER_IGNORE_WORDS, _fold, sender_key

FELDER = ("absender", "art", "datum", "themenordner", "absenderordner", "name")      # ohne `jahr` seit 03-05v
AENDERUNGEN = ("war_leer", "geleert", "gross_klein", "schreibweise", "rechtsform", "ocr", "umgestellt", "gekuerzt",
               "praezisiert", "teilweise", "anders")
ERKLAERT = ("normierung", "folgt_absender", "je_firma", "einzeln")
NORMIERUNG = ("gross_klein", "schreibweise", "rechtsform", "ocr")
# Typische OCR-Verwechslungen (gefaltet, klein): auf eine Form gebracht, bevor verglichen wird. Nur fuer Absender, Titel
# und Name; Betraege, IBAN und Daten werden nie so verglichen (Datum: eigene Arten).
_OCR_ERSATZ = en.OCR_ERSATZ
JE_FIRMA_FELDER = ("absender", "absenderordner", "themenordner")      # Entscheid je Firma
JE_ART_FELDER = ("art", "datum")                                        # Entscheid je Firma und Art
JAHR = re.compile(r"(19|20)\d\d")
_MONATE = ("januar|februar|maerz|marz|april|mai|juni|juli|august|september|oktober|november|dezember|"
           "jan|feb|mar|apr|jun|jul|aug|sep|sept|okt|oct|nov|dez|dec")
_DATUMTEIL = re.compile(rf"(\d{{8}}|\d{{6}}|\d{{4}}|q[1-4]|h[12]|{_MONATE})", re.IGNORECASE)


def woerter(text: str) -> list[str]:
    """Gefaltete Woerter (ASCII, klein, Umlaut-Schreibweisen vereinheitlicht), ohne Trennzeichen."""
    return [w for w in re.split(r"[^a-z0-9]+", _fold(str(text or ""))) if w]


def ort_teile(pfad: str, unklar: str, archiv: str, steuer: str) -> dict[str, Any]:
    """Themenordner, Absenderordner, Jahr eines Pfads; in Nacharbeit oder Archiv ist der Ort leer. Ein Jahresordner
    direkt im Themenordner ist nie ein Absenderordner (03-05v)."""
    teile = um.nfc(pfad).split("/")[:-1]
    leer = {"themenordner": "", "absenderordner": "", "jahr": "", "nacharbeit": False}
    if not teile:
        return leer
    if teile[0] in (unklar, archiv):
        return {**leer, "nacharbeit": True}
    if teile[0] == steuer:
        return {**leer, "themenordner": teile[0],
                "jahr": teile[1] if len(teile) > 1 and JAHR.fullmatch(teile[1]) else ""}
    absender = teile[1] if len(teile) > 1 and not JAHR.fullmatch(teile[1]) else ""
    return {**leer, "themenordner": teile[0], "absenderordner": absender,
            "jahr": teile[2] if len(teile) > 2 and JAHR.fullmatch(teile[2]) else ""}


def zerlege(name: str, hinweise: Iterable[str]) -> tuple[str, str, str]:
    """(Absender, Inhalt, Datum) aus `[Absender]-[Inhalt]-[Datum].pdf`, je mit Bindestrichen."""
    stamm = um.nfc(posixpath.basename(name))
    stamm = stamm[:-4] if stamm.lower().endswith(".pdf") else stamm
    teile = [t for t in stamm.split("-") if t]
    if len(teile) >= 2 and re.fullmatch(r"\d{1,2}", teile[-1]) and re.fullmatch(r"\d{8}", teile[-2]):
        teile = teile[:-1]                                    # Kollisions-Suffix -2, -3 …
    ende = len(teile)
    if ende > 1 and re.fullmatch(r"\d{8}", teile[-1]):         # Briefdatum: nur dieser Teil
        ende -= 1
    else:                                                     # Zeitraum (R20): Monate, Jahre, Quartale am Ende
        while ende > 1 and _DATUMTEIL.fullmatch(teile[ende - 1]):
            ende -= 1
    vorne, datum = teile[:ende], "-".join(teile[ende:])
    gefaltet = [_fold(t) for t in vorne]
    laengen = [len(h) for h in ([_fold(t) for t in re.split(r"[-\s]+", um.nfc(str(x or ""))) if t] for x in hinweise)
               if h and len(h) <= len(vorne) and gefaltet[:len(h)] == h]
    if laengen:                                               # der laengste passende Hinweis
        k = max(laengen)
        return "-".join(vorne[:k]), "-".join(vorne[k:]), datum
    return "-".join(vorne[:1]), "-".join(vorne[1:]), datum


def ocr_form(text: str, ohne_rechtsform: bool = False) -> str:
    """Vergleichsform gegen OCR-Stoerungen: gefaltet, Umlaut-Zerfall und Zeichen zwischen Buchstaben weg («di.gi.tec» →
    «digitec»), Verwechslungen l/1/I, O/0, rn/m, cl/d vereinheitlicht; auf Wunsch ohne Rechtsform."""
    w = woerter(str(text or "").replace("\u0308", "").replace("¨", ""))
    if ohne_rechtsform:
        w = [x for x in w if x not in SENDER_IGNORE_WORDS]
    form = "".join(w)
    for a, b in _OCR_ERSATZ:
        form = form.replace(a, b)
    return form


def aenderung(feld: str, alt: str, neu: str) -> str:
    """`gleich` oder eine Art aus AENDERUNGEN (erste passende)."""
    if alt == neu:
        return "gleich"
    if not alt:
        return "war_leer"
    if not neu:
        return "geleert"
    if alt.casefold() == neu.casefold():
        return "gross_klein"
    wa, wn = woerter(alt), woerter(neu)
    if wa == wn:
        return "schreibweise"
    ohne = [w for w in wa if w not in SENDER_IGNORE_WORDS]
    if feld in ("absender", "absenderordner") and ohne and ohne == [w for w in wn if w not in SENDER_IGNORE_WORDS]:
        return "rechtsform"
    if feld != "datum" and ocr_form(alt, feld in ("absender", "absenderordner")) \
            == ocr_form(neu, feld in ("absender", "absenderordner")):
        return "ocr"
    if sorted(wa) == sorted(wn):
        return "umgestellt"
    if feld == "datum":
        za, zn = re.sub(r"\D", "", alt), re.sub(r"\D", "", neu)
        if za and zn and za != zn and za.startswith(zn):
            return "gekuerzt"
        if za and zn and za != zn and zn.startswith(za):
            return "praezisiert"
    return "teilweise" if set(wa) & set(wn) else "anders"


@dataclass
class Fall:
    """Ein korrigiertes Dokument: Felder vorher und nachher, Art der Aenderung je Feld."""
    dokument: str
    alt: dict[str, str]
    neu: dict[str, str]
    aus_nacharbeit: bool
    feld_datum: str = ""                          # Datum aus dem `felder`-Ereignis, wenn gueltig (JJJJMMDD)
    aenderung: dict[str, str] = field(default_factory=dict)
    erklaert: dict[str, str] = field(default_factory=dict)


def _felder_aus(pfad: str, hinweise: list[str], unklar: str, archiv: str, steuer: str) -> tuple[dict[str, str], bool]:
    ort = ort_teile(pfad, unklar, archiv, steuer)
    absender, art, datum = zerlege(pfad, [ort["absenderordner"], *hinweise])
    werte = {"absender": absender, "art": art, "datum": datum,
             "themenordner": ort["themenordner"], "absenderordner": ort["absenderordner"],
             "name": um.nfc(posixpath.basename(pfad))}
    return werte, bool(ort["nacharbeit"])


def faelle(liste: list[dict[str, Any]], unklar: str, archiv: str, steuer: str,
           heute: Any = None) -> list[Fall]:
    """Je Dokument mit mindestens einer Korrektur aus der Pruefoberflaeche ein Fall (Reihenfolge der Ereignisse);
    ohne geaendertes Feld (z. B. nur ein Jahresordner, 03-05v) kein Fall."""
    heute = heute or ab.heute()
    sicht = ae.Sicht(liste)
    erst: dict[str, str] = {}
    letzt: dict[str, str] = {}
    for e in liste:
        d = e["daten"]
        if e["art"] != "exemplar_ort" or d.get("quelle") != ae.PRUEF_UI or not d.get("exemplar"):
            continue
        dokument = sicht.dokument(d["exemplar"])
        erst.setdefault(dokument, str(d.get("alt") or ""))
        letzt[dokument] = str(d.get("neu") or "")
    ergebnis = []
    for dokument, alt_pfad in erst.items():
        felder = sicht.felder(dokument) or {}
        neu_ort = ort_teile(letzt[dokument], unklar, archiv, steuer)
        alt_ort = ort_teile(alt_pfad, unklar, archiv, steuer)
        aus_feldern = en.absenderordner(str(felder.get("absender") or "")) if felder.get("absender") else ""
        hinweise = [neu_ort["absenderordner"], alt_ort["absenderordner"], aus_feldern]
        alt, nacharbeit = _felder_aus(alt_pfad, hinweise, unklar, archiv, steuer)
        neu, _ = _felder_aus(letzt[dokument], hinweise, unklar, archiv, steuer)
        roh = re.sub(r"\D", "", str(felder.get("datum") or ""))
        f = Fall(dokument, alt, neu, nacharbeit, roh if en.datum_gueltig(roh, heute) else "")
        f.aenderung = {k: aenderung(k, alt[k], neu[k]) for k in FELDER}
        if any(a != "gleich" for a in f.aenderung.values()):
            ergebnis.append(f)
    _erklaere(ergebnis)
    return ergebnis


def _gruppe(feld: str, f: Fall) -> tuple[str, ...]:
    """Schluessel eines Entscheids: je Firma, bei Art-Feldern je Firma und neuer Art."""
    firma = sender_key(f.neu["absender"]) or " ".join(woerter(f.neu["absender"]))
    if feld in JE_FIRMA_FELDER:
        return (feld, firma, " ".join(woerter(f.neu[feld])))
    art = " ".join(woerter(f.neu["art"]))
    if feld == "art":
        return (feld, firma, art)
    return (feld, firma, art, f.aenderung[feld])               # Datum: dieselbe Art der Aenderung


def _erklaere(alle: list[Fall]) -> None:
    gruppen: Counter = Counter()
    for f in alle:
        for feld in FELDER[:-1]:
            if f.aenderung[feld] != "gleich":       # nur aktiv Geaendertes; Unveraendertes bestaetigt nichts
                gruppen[_gruppe(feld, f)] += 1
    for f in alle:
        for feld in FELDER[:-1]:
            art = f.aenderung[feld]
            if art == "gleich":
                continue
            if art in NORMIERUNG:
                f.erklaert[feld] = "normierung"
            elif feld == "absenderordner" and f.neu["absenderordner"] and (
                    woerter(f.neu["absenderordner"]) == woerter(f.neu["absender"])
                    or sender_key(f.neu["absenderordner"]) == sender_key(f.neu["absender"])):
                f.erklaert[feld] = "folgt_absender"
            elif gruppen[_gruppe(feld, f)] >= 2:
                f.erklaert[feld] = "je_firma"
            else:
                f.erklaert[feld] = "einzeln"
        if f.aenderung["name"] != "gleich":
            teile = [f.erklaert[k] for k in ("absender", "art", "datum") if k in f.erklaert]
            if f.aenderung["name"] in NORMIERUNG or (teile and all(t == "normierung" for t in teile)):
                f.erklaert["name"] = "normierung"
            else:
                f.erklaert["name"] = "einzeln" if not teile or "einzeln" in teile else "je_firma"


def _verteilung(paare: Iterable[tuple[str, str]]) -> tuple[int, int, int, Counter]:
    """(Schreibweisen vorher, Ziele nachher, Ziele nach Absender-Schluessel, je Ziel Zahl der Schreibweisen 1/2/3+)."""
    je_ziel: dict[str, set[str]] = defaultdict(set)
    vorher: set[str] = set()
    for alt, neu in paare:
        if alt and neu:
            je_ziel[neu].add(alt)
            vorher.add(alt)
    buckets = Counter({"1": 0, "2": 0, "3+": 0})
    for formen in je_ziel.values():
        buckets["1" if len(formen) == 1 else "2" if len(formen) == 2 else "3+"] += 1
    schluessel = {sender_key(z) or z.casefold() for z in je_ziel}
    return len(vorher), len(je_ziel), len(schluessel), buckets


def zeilen(alle: list[Fall]) -> list[str]:
    """Die Bildschirmzeilen: nur Zahlen und feste Woerter."""
    if not alle:
        return ["Korrekturen: keine aus pruefen-ui"]
    n = len(alle)
    nur_name = sum(f.aenderung["name"] != "gleich" and all(f.aenderung[k] == "gleich" for k in
                                                          ("themenordner", "absenderordner")) for f in alle)
    nur_ort = sum(f.aenderung["name"] == "gleich" for f in alle)
    aus = [f"Korrekturen: dokumente={n} aus_nacharbeit={sum(f.aus_nacharbeit for f in alle)} "
           f"nur_name={nur_name} nur_ort={nur_ort} beides={n - nur_name - nur_ort}"]
    for feld in FELDER:
        z = Counter(f.aenderung[feld] for f in alle)
        arten = [a for a in AENDERUNGEN if a not in ("gekuerzt", "praezisiert") or feld == "datum"]
        aus.append(f"Feld {feld}: geaendert={n - z['gleich']} gleich={z['gleich']} | "
                   + " ".join(f"{a}={z[a]}" for a in arten))
    for feld in FELDER:
        z = Counter(f.erklaert[feld] for f in alle if feld in f.erklaert)
        aus.append(f"Regel {feld}: " + " ".join(f"{k}={z[k]}" for k in ERKLAERT))
    ganz = sum(bool(f.erklaert) and "einzeln" not in f.erklaert.values() for f in alle)
    ohne_entscheid = sum(bool(f.erklaert) and set(f.erklaert.values()) <= {"normierung", "folgt_absender"}
                         for f in alle)
    aenderungen = sum(len(f.erklaert) - ("name" in f.erklaert) for f in alle)
    erklaert = sum(v != "einzeln" for f in alle for k, v in f.erklaert.items() if k != "name")
    aus.append(f"Regel gesamt: feldaenderungen={aenderungen} erklaerbar={erklaert} "
               f"dokumente_ganz_erklaerbar={ganz} davon_ohne_entscheid={ohne_entscheid}")
    for titel, feld in (("Absender", "absender"), ("Absenderordner", "absenderordner"), ("Art", "art")):
        vorher, ziele, schluessel, b = _verteilung((f.alt[feld], f.neu[feld]) for f in alle)
        aus.append(f"Vereinheitlichung {titel}: schreibweisen_vorher={vorher} ziele_nachher={ziele} "
                   f"ziele_nach_schluessel={schluessel} | je_ziel_schreibweisen: "
                   + " ".join(f"{k}={b[k]}" for k in ("1", "2", "3+")))
    je_firma_art: dict[tuple[str, str], set[str]] = defaultdict(set)
    for f in alle:
        if f.alt["art"] and f.neu["art"]:
            je_firma_art[(sender_key(f.neu["absender"]), " ".join(woerter(f.neu["art"])))].add(f.alt["art"])
    mehrere = [v for v in je_firma_art.values() if len(v) >= 2]
    aus.append(f"Vereinheitlichung Art je Firma: gruppen={len(je_firma_art)} mit_mehreren_titeln={len(mehrere)} "
               f"titel_darin={sum(len(v) for v in mehrere)}")
    firma = {_gruppe(k, f)[:2] for f in alle for k, v in f.erklaert.items() if k in JE_FIRMA_FELDER
             and v in ("je_firma", "einzeln")}
    firma_art = {_gruppe(k, f)[:3] for f in alle for k, v in f.erklaert.items() if k in JE_ART_FELDER
                 and v in ("je_firma", "einzeln")}
    aus.append(f"Entscheide: je_firma={len(firma)} je_firma_art={len(firma_art)} statt korrekturen={aenderungen}")
    fehlte = [f for f in alle if f.aenderung["datum"] == "war_leer"]
    falsch = [f for f in alle if f.aenderung["datum"] not in ("gleich", "war_leer")]
    aus.append(f"Datum: fehlte={len(fehlte)} davon_nicht_gelesen={sum(not f.feld_datum for f in fehlte)} "
               f"davon_gelesen_nicht_im_namen={sum(bool(f.feld_datum) for f in fehlte)} falsch={len(falsch)}")
    aus_feld = sum(f.erklaert.get("datum") == "einzeln" and bool(f.feld_datum)
                   and re.sub(r"\D", "", f.neu["datum"]) == f.feld_datum for f in alle)
    machbar = erklaert + aus_feld
    aus.append(f"Selbst machbar: feldaenderungen={aenderungen} mit_vorhandenem_wissen={machbar} "
               f"davon_normierung={sum(v == 'normierung' for f in alle for k, v in f.erklaert.items() if k != 'name')} "
               f"datum_aus_feld={aus_feld}")
    return aus


# --- Datum nach Ursache (03-05s) -------------------------------------------------------------------------------------

URSACHEN = ("falscher_kandidat", "parsing", "lesefehler", "fehlend", "unbekannt")
DAVON = ("davon_ausgeschlossen", "davon_tieferer_rang", "davon_frei", "davon_widerspruch")
# Gruende eines Ausschlusses (`lokal_datum.Kandidat.ausgeschlossen`) fuer die Zeile `Datum Ausschluss:` (03-05p)
AUSSCHLUSS = ("faellig", "ihr_schreiben", "geburt", "tod", "gueltig", "periode", "spanne", "kopf", "nie")
WEGE = ("regel", "modell", "zweiter_blick")
# Ziffernpaare, die Texterkennung typisch verwechselt
VERWECHSLUNG = ({"0", "8"}, {"0", "6"}, {"0", "9"}, {"8", "6"}, {"8", "9"}, {"6", "9"}, {"1", "7"}, {"3", "8"},
                {"5", "6"})
_OCR_ZIFFER = {"l": "1", "I": "1", "|": "1", "O": "0", "o": "0", "D": "0", "S": "5", "B": "8"}
Texte = Callable[[str, str], list[tuple[str, str]] | None]


def _passt(wert: str, n: str) -> bool:
    return bool(n) and (wert == n or (len(n) < 8 and wert.startswith(n)))


def _locker(n: str) -> re.Pattern[str] | None:
    """Lockere Schreibweisen eines vollen Datums (JJJJMMTT), die `lokal_datum` nicht als Datum liest."""
    if len(n) != 8:
        return None
    jahr, monat_, tag = n[:4], int(n[4:6]), int(n[6:])
    namen = [*ld._NAMEN[monat_ - 1], *(k for k, v in ld._KURZ.items() if v == monat_)]
    t = rf"(?:0?{tag}{'|1er|1°' if tag == 1 else ''})"
    m = rf"(?:0?{monat_}|{'|'.join(sorted(namen, key=len, reverse=True))})"
    j = rf"(?:{jahr}|'?{jahr[2:]})"
    sep = r"\s*[./\-\s,]\s*"
    return re.compile(rf"(?i)(?<![\d])(?:{t}\.?{sep}{m}\.?{sep}{j}|{jahr}{sep}0?{monat_}{sep}0?{tag})(?![\d])")


def _flach(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _ocr_ausgleich(text: str) -> str:
    """Buchstaben neben Ziffern, die Texterkennung fuer Ziffern haelt (l/I → 1, O → 0, …)."""
    return re.sub(r"(?<=\d)[lI|OoDSB]|[lI|OoDSB](?=\d)", lambda m: _OCR_ZIFFER[m[0]], text)


def _eine_verwechslung(a: str, b: str) -> bool:
    if len(a) != len(b) or a == b:
        return False
    anders = [(x, y) for x, y in zip(a, b, strict=True) if x != y]
    return len(anders) == 1 and {anders[0][0], anders[0][1]} in VERWECHSLUNG


def _monat_verlesen(text: str, n: str) -> bool:
    if len(n) != 8:
        return False
    import difflib

    namen = ld._NAMEN[int(n[4:6]) - 1]
    for m in re.finditer(rf"(?<!\d)0?{int(n[6:])}\.?\s*([^\W\d_]{{3,12}})\.?\s*{n[:4]}(?!\d)", text):
        wort = m[1].lower().translate(ld._AKZENTE)
        if any(difflib.SequenceMatcher(None, wort, name).ratio() >= ld.AEHNLICH_AB for name in namen):
            return True
    return False


def _ursache(n: str, kandidaten: list[dict[str, Any]] | None, regel: str, texte: list[str]) -> tuple[str, str]:
    """(Ursache, Unterart bei `falscher_kandidat`) fuer Nutzer-Datum N."""
    if not n or (kandidaten is None and not texte):
        return "unbekannt", ""
    treffer = [k for k in kandidaten or [] if _passt(str(k.get("wert")), n)]
    if treffer:
        if grund := next((str(k["ausgeschlossen"]) for k in treffer if k.get("ausgeschlossen")), ""):
            return "falscher_kandidat", f"davon_ausgeschlossen:{grund}"
        if all(k.get("rang") == "frei" for k in treffer):
            return "falscher_kandidat", "davon_frei"
        return "falscher_kandidat", "davon_widerspruch" if not regel else "davon_tieferer_rang"
    if not texte:
        return "unbekannt", ""
    flach = _flach("\n".join(texte))
    locker = _locker(n)
    if locker is not None and locker.search(flach):
        return "parsing", ""
    if any(_eine_verwechslung(str(k.get("wert")), n) for k in kandidaten or []) \
            or (locker is not None and locker.search(_ocr_ausgleich(flach))) or _monat_verlesen(flach, n):
        return "lesefehler", ""
    return "fehlend", ""


def _seiten_texte(seiten: list[tuple[str, str]]) -> list[str]:
    nummern = ld.datum_seiten(seiten)
    return [t for nr in nummern for t in seiten[nr - 1] if t]


def datum_ursachen(alle: list[Fall], liste: list[dict[str, Any]], texte: Texte) -> Counter:
    """Zaehler der Zeile `Datum Ursache:`. `texte(sha, dokument)`: je Seite (gelesener Text, eingebetteter Text) oder
    None; in Tests ersetzt, im Befehl aus dem Arbeitsbereich und der Datei."""
    sicht = ae.Sicht(liste)
    zahlen: Counter = Counter()
    for f in alle:
        art = f.aenderung.get("datum", "gleich")
        if art == "gleich":
            continue
        n = re.sub(r"\D", "", f.neu.get("datum", ""))
        shas = [s for v in sicht.versionen(f.dokument) if (s := (sicht.x.get(v) or {}).get("sha256"))]
        ereignis = next((e for sha in reversed(shas) if (e := sicht.datumskandidaten(f.dokument).get(sha))), None)
        if ereignis is None and (je := sicht.datumskandidaten(f.dokument)):
            ereignis = list(je.values())[-1]
        seiten = next((t for sha in reversed(shas) if (t := texte(sha, f.dokument))), None)
        if ereignis is not None:
            kandidaten, regel, weg = list(ereignis.get("kandidaten") or []), str(ereignis.get("regel") or ""), \
                str(ereignis.get("weg") or "")
        elif seiten:
            kandidaten = [k.als_daten() for k in ld.datum_kandidaten(seiten)]
            regel = next((k["wert"] for k in kandidaten if k["gewaehlt"]), "")
            weg = ""
            zahlen["nachgerechnet"] += 1
        else:
            kandidaten, regel, weg = None, "", ""
        ursache, davon = _ursache(n, kandidaten, regel, _seiten_texte(seiten) if seiten else [])
        zahlen[ursache] += 1
        davon, _, grund = davon.partition(":")
        if davon:
            zahlen[davon] += 1
        if grund:
            zahlen[f"ausschluss_{grund if grund in AUSSCHLUSS else 'nie'}"] += 1
        if seiten and n:                     # 03-05p: was die heutige Regel auf demselben Text waehlt
            zahlen["regel_jetzt_wie_nutzer" if _passt(ld.datum_nach_regel(seiten), n) else "regel_jetzt_anders"] += 1
        if art == "war_leer":
            continue
        zahlen[f"weg_{weg if weg in WEGE else 'unbekannt'}"] += 1
        alt = re.sub(r"\D", "", f.alt.get("datum", ""))
        belegt = max((len(k.get("gestuetzt_von") or []) for k in kandidaten or []
                      if alt and _passt(str(k.get("wert")), alt)), default=0)
        zahlen["einig_aber_falsch" if belegt >= 2 else "einigkeit_unbekannt"] += 1
    return zahlen


def ursache_zeile(zahlen: Counter) -> str:
    """`Datum Ursache: …` nur Zahlen und feste Woerter."""
    return (f"Datum Ursache: falscher_kandidat={zahlen['falscher_kandidat']} ("
            + " ".join(f"{k}={zahlen[k]}" for k in DAVON) + ") "
            + " ".join(f"{k}={zahlen[k]}" for k in (*URSACHEN[1:], "nachgerechnet", *(f"weg_{w}" for w in WEGE),
                                                     "weg_unbekannt", "einig_aber_falsch", "einigkeit_unbekannt")))


def zeilen_mit_ursache(alle: list[Fall], liste: list[dict[str, Any]], texte: Texte) -> list[str]:
    """`zeilen` mit `Datum Ursache:` direkt nach `Datum:`; alle bestehenden Zeilen unveraendert."""
    aus = zeilen(alle)
    if not alle:
        return aus
    i = next(n for n, z in enumerate(aus) if z.startswith("Datum: "))
    return [*aus[:i + 1], ursache_zeile(datum_ursachen(alle, liste, texte)), *aus[i + 1:]]


def ausschluss_zeile(zahlen: Counter) -> str:
    """`Datum Ausschluss: …` (03-05p): `davon_ausgeschlossen` je Grund, dazu wie oft die heutige Regel auf dem
    gespeicherten Text Nutzer-Datum waehlt (`regel_jetzt_wie_nutzer`) oder ein anderes bzw. keines. Nur Zahlen."""
    return ("Datum Ausschluss: " + " ".join(f"{g}={zahlen[f'ausschluss_{g}']}" for g in AUSSCHLUSS)
            + "".join(f" {k}={zahlen[k]}" for k in ("regel_jetzt_wie_nutzer", "regel_jetzt_anders")))


def zeilen_datum(alle: list[Fall], liste: list[dict[str, Any]], texte: Texte) -> list[str]:
    """Wie `zeilen_mit_ursache`, dazu `Datum Ausschluss:` direkt nach `Datum Ursache:` (03-05p); die Ursachen werden
    einmal gerechnet. Alle bestehenden Zeilen unveraendert."""
    aus = zeilen(alle)
    if not alle:
        return aus
    zahlen = datum_ursachen(alle, liste, texte)
    i = next(n for n, z in enumerate(aus) if z.startswith("Datum: "))
    return [*aus[:i + 1], ursache_zeile(zahlen), ausschluss_zeile(zahlen), *aus[i + 1:]]


def texte_aus(wurzel: Path, bereich: Path, liste: list[dict[str, Any]]) -> Texte:
    """Gespeicherter Text (`text/<sha>.txt`) und eingebetteter Text der aktuellen Datei; nur lesen."""
    import lokal_aufbereiten as auf

    sicht = ae.Sicht(liste)

    def texte(sha: str, dokument: str) -> list[tuple[str, str]] | None:
        datei = bereich / "text" / f"{sha}.txt"
        gelesen = datei.read_text(encoding="utf-8").split("\f") if datei.is_file() else []
        x = next((sicht.x[v] for v in reversed(sicht.versionen(dokument)) if v in sicht.x
                  and sicht.x[v].get("sha256") == sha and not sicht.x[v].get("fehlt")), None)
        eingebettet = auf.seitentexte(wurzel / x["pfad"]) if x and (wurzel / x["pfad"]).is_file() else []
        if not gelesen and not eingebettet:
            return None
        n = max(len(gelesen), len(eingebettet))
        return [((gelesen + [""] * n)[i], (eingebettet + [""] * n)[i]) for i in range(n)]

    return texte


# --- Selbstmessung `korrekturen --probe` (03-05n N-5, 03-SOLL 10) ---------------------------------------------------

PROBE_FELDER = ("absender", "art", "datum", "themenordner", "absenderordner")    # ohne `jahr` (03-05v)
TEXTSCHICHT = {"sauber": "sauber", "brauchbar": "mittel", "schlecht": "schlecht", "keine": "schlecht",
               "defekt": "schlecht", "platzhalter": "schlecht"}


def _nie_modell(_e: Any, _i: Any) -> None:
    """Die Probe fragt das Modell nie: ein offener Themenordner zaehlt als «nicht gleich»."""
    return None


def _probe_vorschlag(sicht: ae.Sicht, basis: dict[str, en.Eingabe], dokument: str, orte: tuple[str, str, str],
                     struktur: list[str], yaml_regeln: list[tuple[str, str, str]], heute: Any,
                     kreuz: bool, texte: Texte | None = None) -> dict[str, str]:
    """Was das Werkzeug heute fuer das Dokument vorschlaege: wie die Stufe entscheidung aus Tabellen und Regeln, ohne
    die eigene Bestaetigung des Dokuments; mit `kreuz` auch ohne die aus ihm gelernten Tabelleneintraege."""
    eingaben = {d: dataclasses.replace(e) for d, e in basis.items()}
    e = eingaben[dokument] = dataclasses.replace(basis[dokument], kandidat=True, bestaetigt={},
                                                 korrigiert=frozenset())
    vh, _neu = ab.vereinheitlichung(sicht, eingaben.values(), dokument if kreuz else None)
    for x in eingaben.values():
        ab.vereinheitlicht(x, vh)
    gespeichert = str((sicht.felder_ereignis(dokument) or {}).get("name") or "")
    abrechnung = ab.dokumentart(e.felder) == "abrechnung"
    if texte is not None:                    # 03-05p: Datum zuerst wie die Stufe entscheidung (ohne Modell)
        x = next((sicht.x[v] for v in reversed(sicht.versionen(dokument)) if v in sicht.x), {})
        paare = texte(str(x.get("sha256") or ""), dokument) or []
        seiten = ab.lesung_fuer_datum([a for a, _b in paare], [b for _a, b in paare],
                                      len(sicht.versionen(dokument)) > 1)
        weg = str((sicht.datumskandidaten(dokument).get(str(x.get("sha256") or "")) or {}).get("weg") or "")
        e.felder, gespeichert, _was = ab.datum_nachtrag(e.felder, gespeichert, seiten, weg, abrechnung)
    e.name = ab.name_nach_tabellen(e.felder, vh) or gespeichert or lbk.zusammensetzen(e.felder)
    e.name = ab.datum_im_namen(e.name, e.felder, abrechnung)
    regeln = en.regeln_aus(eingaben.values(), [(vh.schluessel(a), b, o) for a, b, o in yaml_regeln],
                           lambda o: ab.ist_themenordner(o, orte, struktur))
    ent = en.entscheide_alle(eingaben.values(), regeln, _nie_modell, orte, {}, heute)[dokument]
    absender, art, datum = zerlege(ent.name, [ent.absenderordner or "", e.kanonisch,
                                              str(e.felder.get("absender") or "")])
    return {"absender": absender, "art": art, "datum": datum, "themenordner": ent.themenordner or "",
            "absenderordner": ent.absenderordner or ""}


def textschicht_zeile(liste: list[dict[str, Any]], dokumente: Iterable[str]) -> str:
    """Urteil der Textschicht je Dokument aus den `messung`-Ereignissen aller Versionen: neueste und erste Messung
    (sauber, mittel = brauchbar, schlecht = schlecht/keine/defekt/platzhalter), ohne = nie gemessen."""
    sicht = ae.Sicht(liste)
    je_sha: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for nr, e in enumerate(liste):
        if e["art"] == "messung" and e["daten"].get("urteil"):
            je_sha[str(e["daten"].get("sha256"))].append((nr, str(e["daten"]["urteil"])))
    jetzt, erst = Counter(), Counter()
    for dokument in dokumente:
        shas = {(sicht.x.get(v) or {}).get("sha256") for v in sicht.versionen(dokument)}
        folge = sorted(t for sha in shas if sha for t in je_sha.get(sha, []))
        if not folge:
            jetzt["ohne"] += 1
            continue
        jetzt[TEXTSCHICHT.get(folge[-1][1], "schlecht")] += 1
        erst[TEXTSCHICHT.get(folge[0][1], "schlecht")] += 1
    return (f"Textschicht: sauber={jetzt['sauber']} mittel={jetzt['mittel']} schlecht={jetzt['schlecht']} "
            f"ohne={jetzt['ohne']} | erste_messung sauber={erst['sauber']} mittel={erst['mittel']} "
            f"schlecht={erst['schlecht']}")


def probe_zeilen(liste: list[dict[str, Any]], orte: tuple[str, str, str], struktur: list[str],
                 yaml_regeln: list[tuple[str, str, str]], heute: Any = None, texte: Texte | None = None,
                 nur: set[str] | None = None) -> list[str]:
    """Die Selbstmessung gegen Nutzer-Korrekturen: nur Zahlen, ohne Modell, ohne zu schreiben (`orte` = Archiv,
    Steuer, Unklar wie `ablage_benennen.sonderorte`).

    `Probe:` zaehlt nur die Felder, die der Nutzer aktiv geaendert hat (`PROBE_FELDER`); `kreuzpruefung` dasselbe ohne die
    aus dem Dokument selbst gelernten Eintraege. Dazu `Einheitlich:` (dieselbe Funktion wie
    im Durchlauf) und `Textschicht:` ueber die korrigierten Dokumente.

    03-05p: mit `texte` das Datum wie die Stufe entscheidung (`ab.datum_nachtrag`). Seit 03-05v ohne Jahr (die
    Zeilen `Probe jahr_bericht:`, `Probe jahr:`, `Probe mit_jahr:` entfallen; `Probe:` rechnet wie zuvor).
    `nur` (03-05u, Abgleich des Testsets): nur die Korrekturen dieser Dokumente; Lernbasis und `Einheitlich:` wie sonst.
    """
    heute = heute or ab.heute()
    archiv, steuer, unklar = orte
    sicht = ae.Sicht(liste)
    alle = [f for f in faelle(liste, unklar, archiv, steuer, heute) if nur is None or f.dokument in nur]
    basis = ab.eingaben_aus_sicht(sicht, orte, struktur)
    z: dict[str, Counter] = {k: Counter() for k in PROBE_FELDER}
    for f in alle:
        geaendert = [k for k in PROBE_FELDER if f.aenderung[k] != "gleich"]
        if not geaendert or f.dokument not in basis:
            continue
        for kreuz in (False, True):
            v = _probe_vorschlag(sicht, basis, f.dokument, orte, struktur, yaml_regeln, heute, kreuz, texte)
            for k in geaendert:
                gleich = um.nfc(v[k]) == um.nfc(f.neu[k])
                if kreuz:
                    z[k]["kreuz_gleich"] += gleich
                else:
                    z[k]["gleich" if gleich else "anders"] += 1
    gleich = sum(z[k]["gleich"] for k in PROBE_FELDER)
    von = gleich + sum(z[k]["anders"] for k in PROBE_FELDER)
    aus = [f"Probe: felder_wie_nutzer={gleich} von={von} anteil={round(100 * gleich / von) if von else 0} "
           f"kreuzpruefung={sum(z[k]['kreuz_gleich'] for k in PROBE_FELDER)}"]
    aus += [f"Probe {k}: gleich={z[k]['gleich']} anders={z[k]['anders']} kreuz_gleich={z[k]['kreuz_gleich']}"
            for k in PROBE_FELDER]
    aus.append(en.einheitlich_zeile(ab.einheitlich(sicht, orte, struktur)))
    aus.append(textschicht_zeile(liste, [f.dokument for f in alle]))
    return aus


def korrekturen(wurzel: Path | str, basis: Path, umzug: Path, melde: Callable[[str], None] = print,
                probe: bool = False) -> list[Fall]:
    """Der Befehl `korrekturen [--probe]`: liest die Ereignisse des Arbeitsbereichs, zaehlt, zeigt Zahlen. Mit `probe`
    statt der Zaehlung die Selbstmessung (`probe_zeilen`); kein Modell, kein Ereignis, keine Datei unter der Wurzel."""
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    orte = tuple(um.nfc(o) for o in ab.sonderorte(umzug))
    archiv, steuer, unklar = orte
    liste = ae.lies(bereich)[0]
    alle = faelle(liste, unklar, archiv, steuer)
    if probe:
        for zeile in [zeilen(alle)[0], *probe_zeilen(liste, orte, ab.struktur_namen(Path(umzug)),
                                                     ab.lade_regeln(Path(umzug)),
                                                     texte=texte_aus(wurzel, bereich, liste))]:
            melde(zeile)
        return alle
    for zeile in zeilen_datum(alle, liste, texte_aus(wurzel, bereich, liste)):
        melde(zeile)
    return alle
