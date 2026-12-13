"""Wie gut ist eine Lesung? Reine Messungen und Urteile fuer lokal_aufbereiten.py (Plan 02-14).

Gemessen wird je Seite: Sicherheit der Texterkennung, Anteil wortartiger und bekannter Woerter, Zeichensalat,
Uebereinstimmung mit einer zweiten Lesung und Tinte ohne erkannte Zeile. Daraus folgt `sauber`, `brauchbar`
oder `schlecht`. Kein Netz, kein Modell, keine Ausgabe.

Alle Schwellen stehen hier als Konstanten, mit dem Vermerk, was an erfundenen Seiten mit Tesseract gemessen ist
und was nur gesetzt (alles zu Vision: es liess sich beim Bauen nicht ausfuehren). An echten Seiten ist nichts
geeicht; dafuer zeigt die Uebersicht die Grenzfaelle.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

URTEILE = ("sauber", "brauchbar", "schlecht")


@dataclass(frozen=True)
class Schwelle:
    """Ein Mass mit zwei Grenzen. `hoch_ist_gut`: sonst gilt «hoechstens» statt «mindestens»."""

    sauber: float
    schlecht: float
    streuung: float               # so viel Abstand zaehlt als eine Einheit (fuer die Grenzfaelle)
    hoch_ist_gut: bool = True

    def abstand(self, wert: float) -> float:
        """Abstand zur Sauber-Grenze in Einheiten; negativ heisst: nicht sauber."""
        return (wert - self.sauber if self.hoch_ist_gut else self.sauber - wert) / self.streuung

    def ist_schlecht(self, wert: float) -> bool:
        return wert < self.schlecht if self.hoch_ist_gut else wert > self.schlecht


# Konfidenz: Vision liefert fast nur 0.3, 0.5 und 1.0. «ab 0.5» allein wuerde 0.5 und 1.0 gleichsetzen, deshalb ist
# der Wert das Mittel aus dem Zeichenanteil ab 0.5 und dem mit 1.0: 0.3 zaehlt 0, 0.5 zaehlt halb, 1.0 ganz.
KONFIDENZ_AB = 0.5
KONFIDENZ_VOLL_AB = 0.9
KONFIDENZ_ABZUG = 2.5             # Abzug in der Guete je fehlendem Punkt Vision-Konfidenz
SCHWELLEN = {
    # Gemessen mit Tesseract an erfundenen Seiten: sauber ab etwa 97 % richtig gelesenen Woertern, schlecht unter 75 %.
    "konfidenz": Schwelle(sauber=0.90, schlecht=0.70, streuung=0.10),
    "tinte_ohne_zeile": Schwelle(sauber=0.08, schlecht=0.32, streuung=0.08, hoch_ist_gut=False),
    # Nur nach unten abgesichert: auf den erfundenen Seiten trennen diese drei kaum (Tesseract laesst weg,
    # statt Salat zu liefern, und der erfundene Brief besteht aus haeufigen Woertern).
    # Entscheidet nicht ueber «sauber», nur Muell faellt auf (sauber und schlecht an derselben Stelle).
    "wortartig": Schwelle(sauber=0.70, schlecht=0.70, streuung=0.05),
    "bekannte_woerter": Schwelle(sauber=0.40, schlecht=0.20, streuung=0.10),
    "zeichensalat": Schwelle(sauber=0.03, schlecht=0.12, streuung=0.03, hoch_ist_gut=False),
    # Gesetzt, nicht gemessen: Vision gegen Tesseract liess sich nicht nachstellen.
    "zweite_lesung": Schwelle(sauber=0.85, schlecht=0.55, streuung=0.10),
    "konfidenz_vision": Schwelle(sauber=0.75, schlecht=0.45, streuung=0.10),
}
KAUM_WOERTER = "kaum_sichere_woerter"
GRUENDE = (*(n for n in SCHWELLEN if n != "konfidenz_vision"), KAUM_WOERTER)
# Eingebetteter PDF-Text gilt sofort als sauber, wenn er gut ist und abdeckt, was die Texterkennung sah.
PDF_WOERTER_MIN = 15
PDF_DECKUNG = 0.80                # Anteil der Woerter der Texterkennung, die er auch hat
PDF_MENGE = 0.90                  # und mindestens so viele Woerter im Verhaeltnis
PDF_ABSTAND = 99.0                # kein Grenzfall
LEXIKON_DOKUMENTE = 3             # ein Wort gilt als bekannt, wenn es in so vielen ANDEREN Dokumenten vorkommt
LEXIKON_AB = 4                    # Buchstaben

_WOERTER = """
der die das und oder aber auch nicht kein keine ein eine einer eines einem einen ist sind war waren wird werden wurde
wurden sein haben hat hatte wir sie er es ich ihr ihre ihren ihrem ihrer unser unsere unseren unserem dein mein
mit von vom zu zum zur bei beim nach vor aus auf an am in im um uber ueber unter fur fuer gegen ohne durch bis seit
als wie so dass wenn weil da dann noch nur schon sehr mehr alle allen alles dieser diese dieses diesem diesen
welche welcher kann koennen konnen muss muessen mussen soll sollen darf wollen moechten bitte danke dank herzlich
herzlichen gerne freundlich freundlichen gruss gruesse grusse gruessen grussen geehrte geehrter damen herren frau
herr liebe lieber guten tag jahr jahre monat monate woche tage heute morgen gestern januar februar marz maerz april
mai juni juli august september oktober november dezember montag dienstag mittwoch donnerstag freitag samstag
sonntag rechnung rechnungen betrag total summe zahlung zahlen bezahlen zahlbar konto bank franken rappen steuer
steuern mehrwertsteuer preis kosten gebuhr gebuehr gebuehren versicherung vertrag police praemie pramie leistung
leistungen antrag bestatigung bestaetigung mitteilung schreiben brief unterlagen beilage anhang seite nummer datum
adresse strasse weg platz postfach telefon fax internet kunde kunden kundendienst auftrag bestellung lieferung
artikel menge einheit stuck stueck zeit termin frist ende anfang beginn dauer periode anzahl gemaess gemass
betreffend betreff referenz zeichen kontakt fragen frage antwort verfugung verfuegung amt gemeinde kanton stadt
verwaltung kasse stelle abteilung person personen name vorname kinder eltern familie wohnung haus energie strom
wasser heizung miete arbeit lohn stelle schule arzt behandlung gesundheit auto fahrzeug erhalten erhalt senden
stellen finden sehen geben nehmen machen kommen gehen bleiben stehen liegen neu neue neuen alt alte gut gute guten
ganz viel viele wenig weitere weiteren folgt folgende folgenden innert innerhalb dreissig zehn zwei drei vier
funf fuenf sechs sieben acht neun hundert tausend erste ersten zweite zweiten letzte letzten gesamt monatlich
jahrlich jaehrlich
le la les un une des du de et ou est sont etait avec pour par sur sous dans en au aux ce cette ces nous vous ils
elles votre notre vos nos leur plus moins ne pas que qui quoi dont madame monsieur veuillez agreer salutations
distinguees merci facture montant paiement compte date adresse assurance contrat lettre annee mois jour avant apres
chez tout tous toute faire etre avoir recevoir envoyer payer prix frais impot commune canton service client
il lo gli uno una dei delle del della di da in con per su tra fra che chi non piu meno sono era essere avere
questo questa questi nostro vostro signora signore cordiali saluti grazie fattura importo pagamento conto data
indirizzo assicurazione contratto lettera anno mese giorno prima dopo tutto fare ricevere inviare pagare prezzo
spese imposta comune cantone servizio cliente
the a an and or but not is are was were be been have has had we you they he she it our your their with from to of
for on at by as in this that these those please thank thanks dear sir madam regards invoice amount payment account
date address insurance contract letter year month day before after all new number page total
"""
BEKANNTE = frozenset(_WOERTER.split())

_KANTEN = ".,;:!?()[]{}\"'«»„“”‚‘’*…"
_WORT = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")
_VOKALE = frozenset("aeiouyäöüéèàâêîôûáíóúìòùë")
_EINZELN_ERLAUBT = frozenset("aàäoöüieèéyu")
_ZERLEGT = re.compile(r"[^\W\d_]{1,3}(?:\.[^\W\d_]{1,3}){2,}")
_FREMDZEICHEN = re.compile(r"[^\W\d_][^\w\s.,;:'’\-/&()+@§%°]+[^\W\d_]|[^\W\d_]\d[a-zäöü]|[a-zäöü][A-ZÄÖÜ][a-zäöü]")
_SCHMUCK = frozenset({"-", "–", "—", "•", "·", "|", "+", "&", "/", ":", "=", "--", "§", "%", "°", "*", "x"})


def falte(wort: str) -> str:
    """Kleinschreibung, Umlaute und Akzente auf die Grundform: «für», «Fuer» und «fur» sind dasselbe."""
    wort = wort.lower()
    for von, nach in (("ä", "a"), ("ö", "o"), ("ü", "u"), ("é", "e"), ("è", "e"), ("ê", "e"), ("à", "a"),
                      ("â", "a"), ("î", "i"), ("ô", "o"), ("û", "u"), ("ß", "ss"), ("ae", "a"), ("oe", "o"),
                      ("ue", "u")):
        wort = wort.replace(von, nach)
    return wort


_BEKANNTE_GEFALTET = frozenset(falte(w) for w in BEKANNTE)
_ENDUNGEN = tuple(w for w in _BEKANNTE_GEFALTET if len(w) >= 6)


@dataclass(frozen=True)
class Textmasse:
    wortartig: float
    bekannt: float
    salat: float
    woerter: int                  # wortartige Funde


def zerlege(text: str) -> tuple[list[str], int, int]:
    """(wortartige Woerter, Zahl der Funde mit Buchstaben, Zahl der Salatfunde).

    Reine Zahlen, Betraege und Daten zaehlen nicht mit: sie sind auf Rechnungen normal und kein Wort.
    """
    woerter: list[str] = []
    mit_buchstaben = salat = 0
    for roh in text.split():
        if "@" in roh or "://" in roh or roh.lower().startswith("www."):
            continue
        kern = roh.strip(_KANTEN)
        if not any(c.isalpha() for c in kern):
            if len(kern) >= 2 and kern not in _SCHMUCK and not any(c.isdigit() for c in kern):
                salat += 1
                mit_buchstaben += 1
            continue
        mit_buchstaben += 1
        if len(kern) == 1:
            # «M. Muster» ist eine Abkuerzung; ein einzeln stehender Buchstabe sonst meist ein Lesefehler.
            if kern.lower() not in _EINZELN_ERLAUBT and not roh.endswith("."):
                salat += 1
            continue
        if _ZERLEGT.fullmatch(kern) or _FREMDZEICHEN.search(kern):
            salat += 1
            continue
        teile = [t for t in re.split(r"[/–]", kern) if t]
        if all(_WORT.fullmatch(t) and len(t) >= 2 and (
                any(c in _VOKALE for c in t.lower()) or (t.isupper() or t.istitle()) and len(t) <= 5)
               for t in teile):
            woerter += teile
    return woerter, mit_buchstaben, salat


def ist_bekannt(wort: str, lexikon: frozenset[str] | set[str] = frozenset()) -> bool:
    gefaltet = falte(wort)
    return (gefaltet in _BEKANNTE_GEFALTET or gefaltet in lexikon
            or any(gefaltet.endswith(e) for e in _ENDUNGEN))          # «Hausratversicherung»


def textmasse(text: str, lexikon: frozenset[str] | set[str] = frozenset()) -> Textmasse:
    woerter, mit_buchstaben, salat = zerlege(text)
    if not mit_buchstaben:
        return Textmasse(0.0, 0.0, 0.0, 0)
    bekannt = sum(ist_bekannt(w, lexikon) for w in woerter) / len(woerter) if woerter else 0.0
    return Textmasse(len(woerter) / mit_buchstaben, bekannt, salat / mit_buchstaben, len(woerter))


def lexikonwoerter(text: str) -> set[str]:
    return {falte(w) for w in zerlege(text)[0] if len(w) >= LEXIKON_AB}


def baue_lexikon(dokumente: dict[str, set[str]]) -> Counter:
    """Wort -> in wie vielen Dokumenten es vorkommt."""
    return Counter(w for woerter in dokumente.values() for w in woerter)


def lexikon_fuer(haeufigkeit: Counter, eigene: set[str]) -> set[str]:
    """Die Woerter, die in mindestens LEXIKON_DOKUMENTE anderen Dokumenten stehen (das eigene zaehlt nicht)."""
    return {w for w, n in haeufigkeit.items() if n - (w in eigene) >= LEXIKON_DOKUMENTE}


def uebereinstimmung(erste: str, zweite: str) -> float | None:
    """Anteil der Woerter (ab 4 Buchstaben) der ersten Lesung, die auch die zweite hat; None ohne Woerter."""
    a = Counter(falte(w) for w in zerlege(erste)[0] if len(w) >= 4)
    b = Counter(falte(w) for w in zerlege(zweite)[0] if len(w) >= 4)
    return sum((a & b).values()) / sum(a.values()) if a else None


def konfidenz_anteile(zeilen: Iterable[tuple[str, float]]) -> tuple[float, float] | None:
    """(Zeichenanteil ab 0.5, Zeichenanteil mit voller Sicherheit) ueber (Text, Konfidenz)."""
    gesamt = ab = voll = 0
    for text, konfidenz in zeilen:
        n = len(text.replace(" ", ""))
        gesamt += n
        ab += n * (konfidenz >= KONFIDENZ_AB)
        voll += n * (konfidenz >= KONFIDENZ_VOLL_AB)
    return (round(ab / gesamt, 4), round(voll / gesamt, 4)) if gesamt else None


# --- Bild --------------------------------------------------------------------------------------------------------

def _dunkler_als_umgebung(grau: Image.Image, fenster: int, weich: int) -> Image.Image:
    """Wie viel dunkler ist jeder Punkt als das Papier ringsum? Gleicht Vergilbung und Schatten aus."""
    grund = grau.filter(ImageFilter.MaxFilter(fenster)).filter(ImageFilter.BoxBlur(weich))
    return ImageChops.subtract(grund, grau)


# «Tinte ohne Zeile»: gezaehlt werden nur schriftartige Zusammenhaenge. Alle Masse in Zeilenhoehen (h).
TINTE_BREITE = 1000               # lange Seite, auf der gemessen wird
TINTE_HOEHE = (0.35, 1.8)         # kleiner: Punkte, Rauschen, waagrechte Linien; groesser: Logo, Wappen, Unterschrift
TINTE_BREIT_MAX = 15.0            # breiter: Balken, Rahmen
TINTE_KETTE_LUECKE = 1.2          # Nachbarn einer Zeile: so weit auseinander ...
TINTE_KETTE_VERSATZ = 0.5         # ... und so wenig in der Hoehe versetzt
TINTE_KETTE_TEILE = 4             # so viele Teile ergeben eine Zeile
TINTE_KETTE_SPANNE = 2.5          # und sie ist mindestens so breit
TINTE_FARBE = (60, 0.35)          # farbig: Abstand der Kanaele und Saettigung; Stempel, Logos, Markierungen


def _drehe_punkt(x: float, y: float, drehung: int) -> tuple[float, float]:
    """Ein Punkt (Anteile, Ursprung oben links) nach `Image.rotate(drehung, expand=True)`."""
    return {0: (x, y), 90: (y, 1 - x), 180: (1 - x, 1 - y), 270: (1 - y, x)}[drehung % 360]


def gedreht(vierecke: Iterable, drehung: int) -> list:
    return [[_drehe_punkt(x, y, drehung) for x, y in ecken] for ecken in vierecke]


def _zusammenhaenge(maske: Image.Image) -> list[tuple[int, int, int, int, int, list[tuple[int, int, int]]]]:
    """Zusammenhaengende Flaechen (acht Nachbarn): (x0, y0, x1, y1, Punkte, Laeufe). Ueber Zeilenlaeufe,
    damit es ohne weitere Pakete schnell bleibt.
    """
    breite, hoehe = maske.size
    daten = maske.tobytes()
    laeufe: list[tuple[int, int, int]] = []
    eltern: list[int] = []

    def wurzel(i: int) -> int:
        while eltern[i] != i:
            eltern[i] = eltern[eltern[i]]
            i = eltern[i]
        return i

    vorige: list[int] = []
    for y in range(hoehe):
        aktuelle: list[int] = []
        j = 0
        for treffer in re.finditer(rb"\xff+", daten[y * breite:(y + 1) * breite]):
            von, bis = treffer.span()
            nr = len(laeufe)
            laeufe.append((y, von, bis))
            eltern.append(nr)
            aktuelle.append(nr)
            while j < len(vorige) and laeufe[vorige[j]][2] < von:
                j += 1
            k = j
            while k < len(vorige) and laeufe[vorige[k]][1] <= bis:
                eltern[wurzel(vorige[k])] = wurzel(nr)
                k += 1
        vorige = aktuelle
    gruppen: dict[int, list[tuple[int, int, int]]] = {}
    for nr, lauf in enumerate(laeufe):
        gruppen.setdefault(wurzel(nr), []).append(lauf)
    return [(min(v for _, v, _ in g), g[0][0], max(b for _, _, b in g), g[-1][0] + 1,
             sum(b - v for _, v, b in g), g) for g in gruppen.values()]


def _zeilenhoehe(vierecke: list, breite: int, hoehe: int) -> float:
    """Mittlere (Median-)Hoehe der erkannten Zeilen in Bildpunkten; ohne Zeilen ein uebliches Mass."""
    hoehen = []
    for ecken in vierecke:
        (x0, y0), (x1, y1), _, (x3, y3) = ((x * breite, y * hoehe) for x, y in ecken)
        kurz = min(((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5, ((x3 - x0) ** 2 + (y3 - y0) ** 2) ** 0.5)
        if kurz > 2:
            hoehen.append(kurz)
    ueblich = 0.014 * max(breite, hoehe)
    if not hoehen:
        return ueblich
    # Ein einzelner uebergrosser Kasten (Titel, Fehlfund) soll das Mass nicht verschieben.
    return min(max(sorted(hoehen)[len(hoehen) // 2], 0.5 * ueblich), 3 * ueblich)


def _in_zeilen(teile: list[tuple], h: float) -> int:
    """Punkte der Teile, die zeilenfoermig gereiht sind (oder als breites Wort zusammengewachsen)."""
    teile = sorted(teile)
    eltern = list(range(len(teile)))

    def wurzel(i: int) -> int:
        while eltern[i] != i:
            eltern[i] = eltern[eltern[i]]
            i = eltern[i]
        return i

    for i, (_, y0, x1, y1, _, _) in enumerate(teile):
        for j in range(i + 1, len(teile)):
            u0, v0, _, v1, _, _ = teile[j]
            if u0 - x1 > TINTE_KETTE_LUECKE * h:
                break
            if (abs((y0 + y1) - (v0 + v1)) / 2 <= TINTE_KETTE_VERSATZ * h
                    and max(y1 - y0, v1 - v0) <= 2.2 * min(y1 - y0, v1 - v0)):
                eltern[wurzel(j)] = wurzel(i)
    ketten: dict[int, list[tuple]] = {}
    for i, teil in enumerate(teile):
        ketten.setdefault(wurzel(i), []).append(teil)
    punkte = 0
    for kette in ketten.values():
        spanne = max(t[2] for t in kette) - min(t[0] for t in kette)
        summe = sum(t[4] for t in kette)
        flaeche = sum((t[2] - t[0]) * (t[3] - t[1]) for t in kette)
        wort = len(kette) < TINTE_KETTE_TEILE and spanne >= 3 * h and 0.2 <= summe / flaeche <= 0.75
        if (len(kette) >= TINTE_KETTE_TEILE and spanne >= TINTE_KETTE_SPANNE * h) or wort:
            punkte += summe
    return punkte


def offene_tinte(bild: Image.Image, vierecke: list, drehung: int = 0, rand: float = 0.06) -> float:
    """Anteil der schriftartigen Tinte, ueber der keine erkannte Zeile liegt.

    `vierecke`: je Zeile vier Ecken als Anteile, Ursprung oben links; `drehung` stellt Bild und Ecken aufrecht,
    damit Zeilen waagrecht liegen. Gezaehlt werden nur kleine, zeilenfoermig gereihte Zusammenhaenge in der Hoehe
    der erkannten Schrift. Logos, Wappen, Fotos, Unterschriften, grosse Stempel, Linien, Rahmen und Farbiges
    zaehlen nicht.
    """
    klein = bild.convert("RGB")
    klein.thumbnail((TINTE_BREITE, TINTE_BREITE))
    if drehung:
        klein = klein.rotate(drehung, expand=True)
        vierecke = gedreht(vierecke, drehung)
    breite, hoehe = klein.size
    maske = _dunkler_als_umgebung(ImageOps.grayscale(klein), 15, 14).point(lambda p: 255 if p > 45 else 0)
    r, g, b = klein.split()
    hell = ImageChops.lighter(ImageChops.lighter(r, g), b)
    abstand = ImageChops.subtract(hell, ImageChops.darker(ImageChops.darker(r, g), b))
    # Farbig ist, was einen grossen Kanalabstand hat, absolut und im Verhaeltnis zur Helligkeit.
    grenze, anteil = TINTE_FARBE
    farbig = ImageChops.multiply(abstand.point(lambda p: 255 if p > grenze else 0),
                                 ImageChops.subtract(abstand, hell.point(lambda p: int(p * anteil)))
                                 .point(lambda p: 255 if p > 0 else 0))
    maske = ImageChops.subtract(maske, farbig)
    kasten = (int(breite * rand), int(hoehe * rand), breite - int(breite * rand), hoehe - int(hoehe * rand))
    maske = maske.crop(kasten)
    alles = maske.histogram()[255]
    if alles < 0.0008 * breite * hoehe:
        return 0.0
    h = _zeilenhoehe(vierecke, breite, hoehe)
    zeichner = ImageDraw.Draw(maske)
    for ecken in vierecke:
        punkte = [(x * breite - kasten[0], y * hoehe - kasten[1]) for x, y in ecken]
        zeichner.polygon(punkte, fill=0)
        zeichner.line([*punkte, punkte[0]], fill=0, width=max(int(0.45 * h), 3), joint="curve")   # Ober-, Unterlaengen
    erkannt = alles - maske.histogram()[255]
    schrift = []
    for teil in _zusammenhaenge(maske):
        x0, y0, x1, y1, punkte, _ = teil
        b_, h_ = x1 - x0, y1 - y0
        voll = punkte > 0.85 * b_ * h_ and b_ > 0.8 * h and h_ > 0.8 * h
        if TINTE_HOEHE[0] * h <= h_ <= TINTE_HOEHE[1] * h and b_ <= TINTE_BREIT_MAX * h and not voll:
            schrift.append(teil)
    offen = _in_zeilen(schrift, h)
    return round(offen / (erkannt + offen), 4) if offen else 0.0


def _hintergrund_weg(grau: Image.Image) -> Image.Image:
    """Dunkelheit gegen das oertliche Papier; auf verkleinertem Bild geschaetzt, damit es bei 300 dpi schnell geht."""
    klein = grau.resize((max(grau.width // 4, 1), max(grau.height // 4, 1)), Image.Resampling.BOX)
    grund = klein.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(6))
    return ImageChops.subtract(grund.resize(grau.size, Image.Resampling.BILINEAR), grau)


def grau_ohne_hintergrund(bild: Image.Image) -> Image.Image:
    return ImageOps.autocontrast(ImageOps.invert(_hintergrund_weg(ImageOps.grayscale(bild))), cutoff=(1, 0))


def schwarzweiss(bild: Image.Image) -> Image.Image:
    """Hintergrund abziehen, dann Schwelle nach Otsu (zwischen 25 und 110 gehalten)."""
    dunkel = _hintergrund_weg(ImageOps.grayscale(bild))
    stufen = dunkel.histogram()
    gesamt, summe = sum(stufen), sum(i * n for i, n in enumerate(stufen))
    beste, schwelle, unten, unten_summe = 0.0, 60, 0, 0
    for i, n in enumerate(stufen):
        unten += n
        unten_summe += i * n
        if not 0 < unten < gesamt:
            continue
        zwischen = unten * (gesamt - unten) * (unten_summe / unten - (summe - unten_summe) / (gesamt - unten)) ** 2
        if zwischen > beste:
            beste, schwelle = zwischen, i
    schwelle = min(max(schwelle, 25), 110)
    return dunkel.point(lambda p: 0 if p > schwelle else 255)


# --- Urteil ------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Urteil:
    urteil: str                           # «sauber», «brauchbar», «schlecht»
    gruende: tuple[str, ...] = ()         # Masse unter der Sauber-Grenze
    abstand: float = 0.0                  # kleinster Abstand zur Sauber-Grenze; negativ: nicht sauber


def masse(text: str, werte: dict | None, lexikon: frozenset[str] | set[str] = frozenset()) -> dict[str, float]:
    """Alle vorhandenen Masse einer Seite unter den Namen der Schwellen."""
    werte = werte or {}
    t = textmasse(text, lexikon)
    ergebnis = {"wortartig": t.wortartig, "bekannte_woerter": t.bekannt, "zeichensalat": t.salat}
    if werte.get("konfidenz") is not None:
        ab, voll = werte["konfidenz"]
        wert = (ab + voll) / 2
        if werte.get("quelle") != "vision":
            ergebnis["konfidenz"] = wert
        elif wert < 1.0 - 1e-9:
            # Vision meldet fast ueberall 1.0 (echter Lauf: 327 von 334 Seiten): das belegt nichts. Nur Zweifel zaehlt.
            ergebnis["konfidenz_vision"] = wert
    if werte.get("offene_tinte") is not None:
        ergebnis["tinte_ohne_zeile"] = werte["offene_tinte"]
    # Ist Vision sicher, entscheidet Tesseract nicht mit: es liest oft schlechter als Vision.
    if werte.get("zweit") is not None and not (werte.get("quelle") == "vision" and vision_sicher(ergebnis)):
        ergebnis["zweite_lesung"] = werte["zweit"]
    return ergebnis


def vision_sicher(werte: dict[str, float]) -> bool:
    """Bekannte Woerter und Zeichensalat sind gut und Vision meldet keinen nennenswerten Zweifel."""
    return all(name in werte and SCHWELLEN[name].abstand(werte[name]) >= -1e-9
               for name in ("bekannte_woerter", "zeichensalat")) \
        and ("konfidenz_vision" not in werte or SCHWELLEN["konfidenz_vision"].abstand(werte["konfidenz_vision"]) >= 0)


def pdf_ist_gut(pdftext: str, gelesen: str) -> bool:
    """Viele bekannte Woerter, kein Zeichensalat, und er deckt, was die Texterkennung auf der Seite fand."""
    t = textmasse(pdftext)
    if (t.woerter < PDF_WOERTER_MIN or t.salat > SCHWELLEN["zeichensalat"].sauber
            or t.bekannt < SCHWELLEN["bekannte_woerter"].sauber):
        return False
    andere = textmasse(gelesen).woerter
    if andere < 4:
        return True
    deckung = uebereinstimmung(gelesen, pdftext)
    return t.woerter >= PDF_MENGE * andere and (deckung is None or deckung >= PDF_DECKUNG)


def urteile(werte: dict[str, float]) -> Urteil:
    if not werte:
        return Urteil("schlecht", (KAUM_WOERTER,), -10.0)
    abstaende = {name: SCHWELLEN[name].abstand(wert) for name, wert in werte.items()}
    unter = {n.removesuffix("_vision") for n, a in abstaende.items() if a < -1e-9}
    gruende = tuple(n for n in GRUENDE if n in unter)
    if any(SCHWELLEN[n].ist_schlecht(w) for n, w in werte.items()):
        stufe = "schlecht"
    else:
        stufe = "brauchbar" if gruende else "sauber"
    return Urteil(stufe, gruende, round(min(abstaende.values()), 3))


def schlechteres(a: Urteil, b: Urteil) -> Urteil:
    stufe = max(a.urteil, b.urteil, key=URTEILE.index)
    gruende = tuple(n for n in GRUENDE if n in {*a.gruende, *b.gruende})
    return Urteil(stufe, gruende, min(a.abstand, b.abstand))


def guete(werte: dict[str, float]) -> float:
    """Eine Zahl zum Vergleich zweier Lesungen derselben Seite: Mittel der (begrenzten) Abstaende ohne die
    zweite Lesung, die es nicht fuer jede gibt.
    """
    teile = [max(min(SCHWELLEN[n].abstand(w), 2.0), -6.0) for n, w in werte.items()
             if n not in ("zweite_lesung", "konfidenz_vision")]
    if not teile:
        return -10.0
    # Die Konfidenz von Vision zieht nur ab: 1.0 (nicht in den Massen) und 0.99 sollen sich kaum unterscheiden.
    return sum(teile) / len(teile) - KONFIDENZ_ABZUG * (1.0 - werte.get("konfidenz_vision", 1.0))
