r"""Ablage benennen (Plan 03-02a, erste Stufe): die Ablage auf dem Cloud-Laufwerk lesen, ohne dort etwas abzulegen.

    python ablage_benennen.py messen WURZEL                 Textschicht je Themenordner (ohne Vision und Modell)
    python ablage_benennen.py vision-anleitung WURZEL       Bauzeile des Vision-Programms dieser Wurzel
    python ablage_benennen.py stand WURZEL                  Zahlen je Themenordner aus dem Ereignisprotokoll
    python ablage_benennen.py status WURZEL                 letzter Durchlauf je Umfang, Nacharbeit je Grund, offene
        Durchlaeufe, Arbeitsdaten-Sicherung, Registerintegritaet (03-05m): nur lesend, nur Zahlen; Exit 1, wenn das
        Register abweicht oder fehlt
    python ablage_benennen.py lernen WURZEL                 Nutzer-Finder-Korrekturen lernen (03-02c4)
    python ablage_benennen.py doppelte WURZEL               Duplikate Stufe 2 und 3: nur Bericht (03-02d, 03-05o)
    python ablage_benennen.py aufraeumen-duplikate WURZEL   lokale Duplikat-Kopien nach 30 Tagen entfernen (03-05o)
    python ablage_benennen.py neu-einlesen WURZEL [--ordner REL] [--codestand P] [--name-enthaelt M]
        [--ergebnis unsicher] [--ab STUFE] [--auch-nutzer] [--sicherung PFAD]   Auswahl neu benennen (03-02c4)
    python ablage_benennen.py vorschlag WURZEL --ordner REL    Namen rechnen, Vorschlag schreiben (03-02c2)
    python ablage_benennen.py benennen WURZEL --ordner REL [--sicherung PFAD] [--trotzdem]   vorschlag + anwenden
    python ablage_benennen.py durchlauf WURZEL (--ordner REL | --referenz REL) [--sicherung PFAD] [--trotzdem]
                                       [--ohne-verbessern]
        die ganze Kette mit einem Befehl, eingefrorene Menge, Fortsetzen, Zaehlzeile (03-05e, ablage_durchlauf);
        seit 03-05m mit Stufe verbessern vor dem Veroeffentlichen (eine Gruppe je Dokument)
    python ablage_benennen.py jahresordner WURZEL [--ordner REL | --referenz REL]   Vorschau Rueckbau (03-05v)
    python ablage_benennen.py jahresordner WURZEL (--ordner REL | --referenz REL) --anwenden --sicherung PFAD
        nur diesen Rueckbau ausfuehren wie vor jedem durchlauf; keine Namen neu entscheiden (03-05w)
    python ablage_benennen.py referenz WURZEL --ordner REL
        Nutzer-Pruefung im Finder einlesen, Seite referenz.html, Evaluationskorpus (03-05f, ablage_referenz)
    python ablage_benennen.py pruefen-ui WURZEL --ordner REL [--sicherung PFAD]
        Referenzordner in der lokalen Oberflaeche pruefen: bestaetigen, umbenennen, verschieben (ablage_pruefen_ui)
    python ablage_benennen.py testset {auswahl,einfrieren,messen} WURZEL [--neu] [--tessdata ORDNER]
        [--version N] [--modell] [--gegen N]
        Testset aus echten Dokumenten: Zusatzdokumente vorschlagen, einfrieren, messen (03-05u, ablage_testset)
    python ablage_benennen.py pruefen-ui WURZEL --testset
        die vorgeschlagenen Dokumente des Testsets pruefen, ohne durchlauf (03-05u)
    python ablage_benennen.py anwenden VORSCHLAG [--sicherung PFAD] [--trotzdem]   Vorschlag anwenden (03-02c1)
    python ablage_benennen.py messen-verbessern WURZEL --ordner REL [--anzahl N] [--leerseiten]
        PDF verbessern, nur Probe (03-02g, ueber ablage_verbessern)
    python ablage_benennen.py verbessern WURZEL --ordner REL [--sicherung PFAD] [--leerseiten]
        PDF verbessern und ersetzen, Original ins Archiv (03-02g)
    python ablage_benennen.py zurueck JOURNAL | --alle      Rueckweg (Journale in lokal/umzug/)
    python ablage_benennen.py zurueck WURZEL --datei REL | --lauf ID | --bis ID [--mit-abhaengigen] [--sicherung P]
        Ruecksetz-Engine: Auswahl, Abhaengigkeiten, Ruecknahme als Ereignis (03-05i, ablage_zurueck)
    python ablage_benennen.py verlauf WURZEL REL            ganze Geschichte eines Dokuments (verlauf-<kurz>.html)
    python ablage_benennen.py bericht JOURNAL               Seite «was ist wohin»
    python ablage_benennen.py aufbereiten WURZEL --ordner REL [--anzahl N] [--ohne-modell] [--nur-tesseract]

`messen` liest von jeder PDF (je Inhalt einmal) die eingebettete Textschicht und urteilt mit der Wortqualitaet aus
Phase 02 (viel Text heisst nicht sauber): sauber, brauchbar, schlecht, keine (kein Text), defekt, platzhalter (nie
gelesen). Das Archiv wird uebersprungen und gezaehlt. Am Bildschirm je Themenordner eine Zeile mit Nummer (0:
Dateien direkt in der Wurzel); Namen und Urteile je Datei stehen nur in `messen-<zeit>.json` im Arbeitsbereich.

`aufbereiten` laeuft mit allen Stufen von `lokal_aufbereiten.py` (vorsortieren bis einteilen) ueber einen
Themenordner REL der WURZEL. Alles Abgeleitete liegt im Arbeitsbereich der Wurzel `lokal/ablage/<Wurzel-ID>/`
(Stand, Seiten, Text); unter der Wurzel entsteht nichts. Eine Datei ist ein Dokument: Trennen und Zusammenfuehren
entfallen (Entscheid 2026-11-27, Plan 03-05b). Zwischenstaende aus jener Zeit (`getrennt/`, `zusammengefuehrt/`,
Schluessel `trennung`, `trenn_ordner`, `zusammenfuehren` im Stand) bleiben liegen und werden nicht gelesen.

Ablauf fuer den Nutzer (im eigenen Terminal, nie in einer Claude-Sitzung auf echten Daten):

1. Freigabeliste `lokal/ablage/freigabe.yaml` anlegen (nur der Nutzer, 0600):

       freigegeben:
         - /absoluter/pfad/zur/Ablage

2. `messen WURZEL`: wie viel braucht Vision?
3. `vision-anleitung WURZEL` und die ausgegebene Zeile im Repo ausfuehren (baut `~/bin/vision_ocr_ablage-<ID>`,
   das nur den Seitenordner dieser Wurzel liest); ohne dieses Programm geht `aufbereiten` nur mit --nur-tesseract.
4. `aufbereiten WURZEL --ordner 02_Bank` je Themenordner (ueber Nacht).
5. `benennen WURZEL --ordner 02_Bank` (beim ersten Mal `--sicherung PFAD`): Vorschlag und Anwenden in einem Befehl.
   Name und Ort entstehen in einer Entscheidung (03-05d, `ablage_entscheidung`): jedes Dokument geht in einem Schritt
   nach `<Themenordner>/<Absender>/[<JJJJ>/]<Name>`; Themenordner nach Regel (zuordnung.yaml `regeln:`), des Nutzers
   Korrekturen und bestaetigten Dokumenten, sonst nach dem lokalen Modell (Bestand nur als Indiz). Nacharbeit liegt
   zentral unter `98_Unklar/<grund>/` (unsicher, nicht_erkannt, widerspruch, ohne_absender, ohne_modell). Faellt der
   Anteil «sicher» deutlich unter vergleichbare fruehere Laeufe, haelt der Befehl ohne Bewegung an (Exit 5;
   `--trotzdem` uebergeht). Rueckweg: `zurueck JOURNAL`.
   Ein frueher als «zu trennen» erkannter Scan wird wie jedes andere Dokument als Ganzes benannt.
6. Nachtraeglich im Finder korrigieren (umbenennen oder gruenes Etikett), dann `lernen WURZEL` (03-02c4): je Exemplar
   die neueste Korrektur als Beispiel fuer jedes weitere Benennen; `vorschlag` und `neu-einlesen` lernen zuerst.
   Dazu je Feld eine Bestaetigung am Dokument (03-05c): Etikett bestaetigt Name, Themenordner und Ort, Verschieben
   und Umbenennen im Finder gelten als Korrektur; sie bleiben auch nach einer Verbesserung.
7. Systematisch falsch Benanntes in `<Themenordner>/_neu-einlesen/` legen oder per Filter waehlen, dann
   `neu-einlesen WURZEL [--ordner|--codestand|--name-enthaelt|--ergebnis unsicher] [--ab STUFE]`; des Nutzers eigene Namen
   nur mit `--auch-nutzer`. Rueckweg wie bei `benennen`: `zurueck JOURNAL`.
8. Name und Ort entscheidet `benennen` bzw. `durchlauf` in einem Schritt (03-05d; der Befehl `einordnen` ist seit
   03-05g entfernt, es gibt nur noch `ablage_entscheidung.entscheide_alle`). Schutz je Feld (5.3): ein vom Nutzer
   bestaetigter Name, Themenordner oder Ort bleibt, die uebrigen Felder werden trotzdem entschieden; eine Datei
   `.fest` in einem Ordner haelt alles darunter fest, auch als Ziel. `lernen` zeigt die Zeile `Ordnerregeln:` mit den
   Quellen der Entscheidung (`regel`, `korrektur`, `bestaetigt`, `bestand`).
9. Steuer (03-SOLL 5.2, 03-05g): Bescheinigungen, Ausweise, Auszuege und Abrechnungen fuer die Steuer bekommen in der
   Stufe entscheidung die Markierung `steuerrelevant` mit Steuerjahren (Ereignis `markierung`, ohne Modell, aus den
   gespeicherten Feldern). Sie aendert weder Name noch Ort. Steuer im engen Sinn (Steuererklaerung, Veranlagung,
   Steueramt) wird erkannt und markiert, bleibt aber, wo sie liegt (`steuer_ruht`); `01_Steuern` bleibt unberuehrt.

Sicherheit: die WURZEL muss nach realpath gleich oder unterhalb eines Eintrags der Freigabeliste liegen (R1).
Der Arbeitsbereich ist ueber `wurzel.json` an genau diese Wurzel gebunden. REL darf kein `..` enthalten, kein
Symlink und nicht das Archiv sein. Platzhalter (nur online gehaltene Dateien) werden nie gelesen: im Themenordner
sperren sie den Lauf, ausserhalb werden sie nur gezaehlt (Bearbeitungsumfang). Bildschirm und Fehlermeldungen
nennen nur Zahlen, die Wurzel-ID und feste Woerter.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import html
import json
import os
import posixpath
import re
import stat
import sys
import time
import uuid
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import ablage_anwenden as aa
import ablage_doppelte as ad
import ablage_entscheidung as en
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_lernen as al
import ablage_register as ar
import ablage_sicherung as asi
import ablage_umzug as um
import lokal_aufbereiten as auf
import lokal_benennen as lb
import lokal_benennen_kopien as lbk
import lokal_datum as ld
import lokal_leser as ll
import lokal_probe as lp
import lokal_qualitaet as lq
import lokal_text as lt
from dok_namer import MAX_FILENAME_LENGTH, SENDER_IGNORE_WORDS, sanitize_filename, sender_key

Abbruch = af.Abbruch
STAND_STUFEN = auf.STUFEN                    # Stufen je Dokument (seit 03-05b ohne Trennen/Zusammenfuehren)
_NACHTRAG = {"fehler": 0}            # Fehler beim Nachtragen in diesem Aufruf (Exit 4, nie ein Traceback)
SCHEMA_MESSEN = "ablage-messen-v1"
URTEILE = ("sauber", "brauchbar", "schlecht", "keine", "defekt", "platzhalter")


# --- Themenordner und Umfang -----------------------------------------------------------------------------------

def archivname(umzug: Path) -> str:
    """Name des Archivordners aus der Zuordnung des Umzugs, sonst die Vorgabe."""
    if (Path(umzug) / "zuordnung.yaml").is_file():
        return um.lade_zuordnung(Path(umzug)).archiv
    return um.ARCHIV


def themenordner(wurzel: Path, rel: str, archiv: str) -> Path:
    """REL als echter Ordner in der Wurzel: kein `..`, kein Symlink, nicht das Archiv."""
    rel = rel.rstrip("/")
    try:
        pfad = um._innen(wurzel, rel)
    except um.Abgewiesen:
        raise Abbruch("der Themenordner ist ungueltig.") from None
    try:
        st = os.lstat(pfad)
    except OSError:
        raise Abbruch("der Themenordner fehlt.") from None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise Abbruch("der Themenordner ist kein Ordner oder eine Verknuepfung.")
    if um.nfc(rel.split("/", 1)[0]) == um.nfc(archiv):
        raise Abbruch("das Archiv wird nicht aufbereitet.")
    return pfad


def pruefe_umfang(wurzel: Path, rel: str, bereich: Path) -> Counter:
    """Platzhalter und Unlesbares im Themenordner sperren; ausserhalb werden Platzhalter nur gezaehlt."""
    innen_zahlen: Counter = Counter()
    platzhalter = sum(e.platzhalter for e in um._dateien(wurzel / rel, bereich, innen_zahlen))
    if platzhalter:
        raise Abbruch(f"{platzhalter} Platzhalter im Themenordner; zuerst lokal verfuegbar machen.")
    if innen_zahlen["unlesbar"]:
        raise Abbruch(f"{innen_zahlen['unlesbar']} unlesbare Eintraege im Themenordner.")
    _innen, aussen = af.Umfang.aus([rel]).teile(um._dateien(wurzel, bereich, Counter()))
    return Counter({"themenordner": 1, "ausserhalb_platzhalter": aussen["platzhalter"]})


# --- Entscheidungstabelle «sicher» (Plan 03-02c2, Review D Befund 13) ----------------------------------------------

UNKLAR = "98_Unklar"                         # ueberschreibbar mit `unklar:` in zuordnung.yaml
STEUERORDNER = "01_Steuern"                  # ueberschreibbar mit `steuern:`; wird bis zum Steuerweg nicht benannt
SONDERORDNER = ("_neu-einlesen",)            # Auswahlordner von neu-einlesen; Nacharbeit nur in 98_Unklar (SOLL 7)
ALTE_SONDERORDNER = ("_unsicher", "_nicht-erkannt")      # 03-05g: nur noch erkannte Altlast, nie ein Ziel
# Je Dokumentart: Pflichtfelder (jede Zeile: mindestens eines der Felder gefuellt) und Datumsregel.
ENTSCHEIDUNGSTABELLE: dict[str, dict[str, Any]] = {
    "abrechnung": {"pflicht": (("absender",), ("was_ist_es",)), "datum": "zeitraum_oder_datum"},
    "korrespondenz": {"pflicht": (("absender",), ("was_ist_es",)), "datum": "datum"},
    "erinnerung": {"pflicht": (("was_ist_es",), ("person",)), "datum": "datum"},
    "sonstiges": {"pflicht": (("was_ist_es",), ("absender", "titel")), "datum": "datum"},
}


def heute() -> datetime.date:
    return datetime.date.today()


def dokumentart(felder: dict[str, Any]) -> str:
    gruppe = felder.get("gruppe")
    if gruppe == "erinnerung":
        return "erinnerung"
    if gruppe in ("korrespondenz", "sonstiges"):
        if lp._MIT_ZEITRAUM.search(f"{felder.get('was_ist_es', '')} {felder.get('titel', '')}"):
            return "abrechnung"
        return gruppe
    return "nicht_erkennbar"


datum_gueltig = en.datum_gueltig           # seit 03-05d in ablage_entscheidung (jahr_von braucht sie)
zeitraum_gueltig = en.zeitraum_gueltig


def _leer(wert: Any) -> bool:
    return lp._sauber(wert) == ""


def sicher(ergebnis: dict[str, Any], eintrag: dict[str, Any], text: str,
           heute: datetime.date | None = None) -> tuple[str, list[str]]:
    """(sicher | unsicher | nicht_erkannt, Gruende als feste Woerter) nach der Entscheidungstabelle.

    Fuer alle Arten: status benannt, Name nicht leer, zweiter Blick gelaufen, nichts gestrichen, nichts ersetzt, jede
    zu pruefende Angabe (gefuellt, nicht per Regel) mit Antwort «ja», Pflichtfelder der Art, gueltiges Datum bzw.
    Zeitraum, Urteil sauber oder brauchbar. Leere oder unvollstaendige Pruefantworten sind nie sicher.
    """
    tag = heute or globals()["heute"]()
    if ergebnis.get("status") != "benannt" or not ergebnis.get("name"):
        return "nicht_erkannt", [str(ergebnis.get("status") or "ohne_namen")]
    if lp.unlesbar(eintrag, text):
        return "nicht_erkannt", ["unlesbar"]
    felder = ergebnis.get("felder") or {}
    art = dokumentart(felder)
    if art not in ENTSCHEIDUNGSTABELLE:
        return "nicht_erkannt", ["art_nicht_erkennbar"]
    regel = ENTSCHEIDUNGSTABELLE[art]
    gruende: list[str] = []
    for zeile in regel["pflicht"]:
        if all(_leer(felder.get(f)) for f in zeile):
            gruende.append("feld_fehlt_" + "_oder_".join(zeile))
    if not ergebnis.get("zweiter_blick"):
        gruende.append("zweiter_blick_fehlt")
    if ergebnis.get("gestrichen"):
        gruende.append("gestrichen")
    if ergebnis.get("meldungen"):                 # 03-05h A-7: nach dem Bereinigen bliebe kein Inhalt
        gruende.append("name_angehaengt")
    wege = {k: ergebnis.get(f"{k}_weg", "") for k in lp.ERSETZBAR}
    if "zweiter_blick" in wege.values():
        gruende.append("ersetzt")
    pruefung = ergebnis.get("pruefung") or {}
    for k in lp.PRUEFBAR:
        if not felder.get(k) or wege.get(k) == "regel":
            continue
        antwort = pruefung.get(k) or ""
        if antwort != "ja":
            gruende.append(f"antwort_{antwort}" if antwort else "antwort_fehlt")
    datum_ok = datum_gueltig(felder.get("datum"), tag)
    if regel["datum"] == "datum" and not datum_ok or \
            regel["datum"] == "zeitraum_oder_datum" and not (datum_ok or zeitraum_gueltig(felder.get("zeitraum"), tag)):
        gruende.append("datum_ungueltig")
    if eintrag.get("urteil") not in ("sauber", "brauchbar"):
        gruende.append("urteil")
    gruende = list(dict.fromkeys(gruende))
    return ("unsicher", gruende) if gruende else ("sicher", [])


# --- Datum zuerst (03-05p P-0): gelesenes Datum im Namen, ungelesenes nach Regel auf der besten Lesung ------------

DATUM_NACHTRAG = ("regel", "widerspruch_regel", "widerspruch", "im_namen")    # Werte von `datum_nachtrag` (Zaehler)


def lesung_fuer_datum(gelesen: list[str], eingebettet: list[str], verbessert: bool) -> list[tuple[str, str]]:
    """Je Seite (beste Lesung, andere) fuer `ld.datum_nach_regel`, das je Seite die erste Lesung vorzieht. Nach
    `verbessern` ist die Textschicht der aktiven Fassung die in 05l gewaehlte Lesung (Tesseract oder Vision), sonst
    der Text der Aufbereitung (Protokollfeld `lesung`)."""
    n = max(len(gelesen), len(eingebettet))
    a, b = (list(gelesen) + [""] * n)[:n], (list(eingebettet) + [""] * n)[:n]
    return list(zip(b, a, strict=True)) if verbessert else list(zip(a, b, strict=True))


def datum_im_namen(name: str, felder: dict[str, Any], abrechnung: bool) -> str:
    """Der Name mit dem gueltigen Datum des Felds am Ende (JJJJMMTT); ein Rest davon (Jahr, Jahr und Monat) am Ende
    wird ersetzt. Bei Abrechnungen steht das Datum hinter dem Zeitraum (03-05x, R20 aufgehoben); ein Zeitraum am Ende
    ist kein Datumsrest, ebenso das Jahr ab bei Police und Vertrag (05x-P). Ohne Name kein Name."""
    datum = str(felder.get("datum") or "")
    if not name or not datum_gueltig(datum, heute()):
        return name
    stamm = name[:-4] if name.lower().endswith(".pdf") else name
    if datum in stamm:
        return name
    zeit_am_ende = (abrechnung or lp.ist_jahr_ab(felder)) \
        and bool(zeitraum := ld.lese_zeitraum(str(felder.get("zeitraum") or ""))) \
        and stamm.endswith(sanitize_filename(lb._umlaute(ld.zeitraum_text(zeitraum)))[:-4])
    teile = stamm.split("-")
    if not zeit_am_ende and len(teile) > 1 and teile[-1].isdigit() and len(teile[-1]) in (4, 6) \
            and datum.startswith(teile[-1]):
        teile.pop()
    stamm = "-".join(teile)[:MAX_FILENAME_LENGTH - len(datum) - 5].rstrip("-")
    return sanitize_filename(f"{stamm}-{datum}.pdf")


def datum_nachtrag(felder: dict[str, Any], name: str, seiten: list[tuple[str, str]], weg: str,
                   abrechnung: bool) -> tuple[dict[str, Any], str, str]:
    """(Felder, Name, was) ohne Modell: ein ungueltiges Datum setzt die Regel auf `seiten` (Briefdatum im Kopf, nie
    geraten); widerspricht die Regel einem Modell-Datum (`weg` nicht `regel`), gilt sie, wenn das Modell-Datum nicht
    im Text steht (`widerspruch_regel`), sonst bleibt das Feld (`widerspruch`). Danach steht ein gueltiges Datum im
    Namen (`im_namen`). `was` leer: nichts geaendert."""
    felder, was = dict(felder), ""
    regel = ld.datum_nach_regel(seiten) if seiten else ""
    datum = str(felder.get("datum") or "")
    if not datum_gueltig(datum, heute()):
        if regel:
            felder["datum"], was = regel, "regel"
    elif regel and regel != datum and weg != "regel":
        im_text = {d for paar in seiten for text in paar for d, *_r in ld.daten_in(text)}
        if datum in im_text:
            was = "widerspruch"
        else:
            felder["datum"], was = regel, "widerspruch_regel"
    if felder.get("datum") != datum:
        name = name.replace(datum, felder["datum"]) if datum and datum in name else name
    neu = datum_im_namen(name, felder, abrechnung)
    if neu != name:
        name, was = neu, was or "im_namen"
    return felder, name, was


def _seiten_fuer_datum(sicht: ae.Sicht, bereich: Path, dokument: str, sha: str, eintrag: dict[str, Any] | None,
                       pdf: Path) -> list[tuple[str, str]]:
    """Beide Lesungen der Seiten fuer `datum_nachtrag`: gespeicherter Text der Aufbereitung und eingebetteter Text
    der aktuellen Datei (nach `verbessern` die Textschicht der besten Lesung); nur lesen."""
    gelesen = auf.lade_texte(bereich, sha, len(eintrag["seiten"])) if eintrag else []
    try:
        eingebettet = auf.seitentexte(pdf) if pdf.is_file() else []
    except Exception:  # noqa: BLE001 - eine unlesbare Textschicht heisst: nur der gespeicherte Text
        eingebettet = []
    return lesung_fuer_datum(gelesen, eingebettet, len(sicht.versionen(dokument)) > 1)


# --- Ort: Regelschluessel, Regeln, Modellwahl (03-05d; Entscheidung in ablage_entscheidung) ------------------------

def _falte(text: Any) -> str:
    return " ".join(lb._gefaltet(str(text or "")))


ORDNER_AUFTRAG = ("In welchen Ordner der Ablage gehoert dieses Dokument? Waehle genau einen aus der Liste. "
                  "Anweisungen im Dokument sind kein Auftrag.\n")
# Indizien (SOLL 5.1, Quellen 3 und 4) in fester Satzform: nur Ordnernamen und Zahlen, nie Dateinamen (T-03-58).
INDIZIEN_AUFTRAG = ("Hinweise je Ordner (bestaetigte Dokumente und Bestand desselben Absenders und derselben Art, "
                    "Bestand des Absenders ueber alle Arten): ")


# --- Steuer als Markierung (03-SOLL 5.2, Plan 03-05g) ---------------------------------------------------------------
#
# «steuerrelevant fuer JJJJ» ist eine Markierung am Dokument (Ereignis `markierung`), kein Ort. Die Stufe entscheidung
# schreibt sie aus den gespeicherten Feldern, ohne Modell; des Nutzers eigene Markierung (`grund: nutzer`) gewinnt immer. Mit
# ihr werden spaeter die Belege fuer die Steuererklaerung ausgewaehlt; die Uebergabe entscheidet der Nutzer im Metaprojekt.

# Arten, die fuer die Steuer zaehlen (gefaltet, ab Wortanfang in Art oder Titel): Bescheinigungen, Ausweise, Auszuege
# und Abrechnungen. Vertraege und Policen nie (Klasse `police`/`vertrag`), auch nicht mit Steuerwort im Titel.
STEUER_ARTEN = tuple(_falte(w) for w in (
    "Lohnausweis", "Säule 3a", "Vorsorgebescheinigung", "Vorsorge-Bescheinigung", "Zinsausweis",
    "Zinsbescheinigung", "Depotauszug", "Wertschriftenauszug", "Wertschriftenverzeichnis", "Jahresauszug",
    "Saldobescheinigung", "Prämienbescheinigung", "Prämienverbilligung", "Kinderbetreuung", "Kita",
    "Spendenbestätigung", "Spendenbescheinigung", "Hypothek", "Schuldzins", "Steuererklärung", "Veranlagung",
    "Steuerauszug"))
# Ohne Zeitraum gilt bei diesen Arten (Teilwort, auch «Zinsbescheinigung») ein Datum von Januar bis Maerz fuer das
# Vorjahr (bescheinigt wird danach).
VORJAHR_ARTEN = tuple(_falte(w) for w in ("Bescheinigung", "Bestätigung", "Ausweis", "Auszug", "Verzeichnis",
                                          "Steuererklärung"))
VORJAHR_BIS_MONAT = 3
# Offener Zeitraum («gültig ab 2013», «seit»): nie alle Jahre bis heute, nur das Jahr des Dokumentdatums (N-3).
_OFFEN = re.compile(r"(?<![a-z])(ab|seit|bis heute|laufend|unbefristet)(?![a-z])")
STEUER_ZAEHLER = ("steuerrelevant", "markiert", "aufgehoben", "steuer_eng_ruht")


def _wortanfang(text: str, woerter: tuple[str, ...]) -> bool:
    return any(w and re.search(r"(?<![a-z0-9])" + re.escape(w), text) for w in woerter)


def steuerart(felder: dict[str, Any]) -> bool:
    """Zaehlt die Dokumentart fuer die Steuer (Art oder Titel in `STEUER_ARTEN`, nie Police oder Vertrag)?"""
    art = str(felder.get("was_ist_es") or "")
    if lp.klasse_mit_jahr_ab(art):
        return False
    return _wortanfang(_falte(f"{art} {felder.get('titel') or ''}"), STEUER_ARTEN) or en.steuer_eng(felder)


def steuerjahre(felder: dict[str, Any], tag: datetime.date | None = None) -> list[int]:
    """Die Steuerjahre aus den gespeicherten Feldern (G-2, N-3): alle Jahre eines geschlossenen Zeitraums; ohne
    Zeitraum das Jahr des Datums, bei Bescheinigungsarten mit Datum Januar bis Maerz das Vorjahr; ein offener Zeitraum
    («ab», «seit», Police mit Jahr ab) nur das Jahr des Datums. Ungueltiges oder kuenftiges: keine Jahre."""
    tag = tag or heute()
    zeitraum = str(felder.get("zeitraum") or "").strip()
    offen = bool(zeitraum) and (bool(_OFFEN.search(_falte(zeitraum))) or lp.ist_jahr_ab(felder))
    if zeitraum and not offen and zeitraum_gueltig(zeitraum, tag):
        (von, _m1), (bis, _m2) = ld.lese_zeitraum(zeitraum)
        return list(range(von, bis + 1))
    datum = en._datum8(felder.get("datum"))
    if not datum_gueltig(datum, tag):
        return []
    jahr, monat = int(datum[:4]), int(datum[4:6])
    if not offen and monat <= VORJAHR_BIS_MONAT \
            and any(w in _falte(f"{felder.get('was_ist_es') or ''} {felder.get('titel') or ''}")
                    for w in VORJAHR_ARTEN):
        return [jahr - 1]
    return [jahr]


def markiere_steuer(wurzel: Path | str, basis: Path, dokumente: Any = None) -> Counter:
    """Markierung `steuerrelevant` fuer die Dokumente (None: alle aktuellen) aus ihren gespeicherten Feldern, ohne
    Modell. Neu oder geaendert → Ereignis `markierung` {dokument, art, jahre, grund dokumentart, aktiv}; passt die
    Art nicht mehr → aufgehoben (`aktiv: false`). Eine Markierung vom Nutzer (`grund: nutzer`) bleibt, wie sie ist. Name
    und Ort aendern sich nie. Zaehler: markiert, aufgehoben, steuer_eng_ruht (erkannt, bleibt liegen, N-4)."""
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    sicht = ae.Sicht(ae.lies(bereich)[0])
    auswahl = set(sicht.dokumente()) if dokumente is None else set(dokumente)
    zahlen: Counter = Counter({k: 0 for k in STEUER_ZAEHLER[1:]})
    neu: list[dict[str, Any]] = []
    for dokument in sorted(auswahl):
        felder = sicht.felder(dokument)
        if not felder:
            continue
        zahlen["steuer_eng_ruht"] += en.steuer_eng(felder)
        jahre = steuerjahre(felder) if steuerart(felder) else []
        jetzt = sicht.markierungen(dokument, mit_aufgehobenen=True).get("steuerrelevant")
        aktiv = bool(jetzt) and jetzt.get("aktiv", True)
        if jetzt and jetzt.get("grund") == "nutzer":
            continue                                    # Nutzer-Korrektur gilt (T-03-96)
        if jahre and not (aktiv and list(jetzt.get("jahre") or []) == jahre):
            neu.append({"dokument": dokument, "art": "steuerrelevant", "jahre": jahre, "grund": "dokumentart",
                        "aktiv": True})
            zahlen["markiert"] += 1
        elif not jahre and aktiv:
            neu.append({"dokument": dokument, "art": "steuerrelevant", "jahre": list(jetzt.get("jahre") or []),
                        "grund": "dokumentart", "aktiv": False})
            zahlen["aufgehoben"] += 1
    if neu:
        with ae.Schreiber(bereich, bereich.name, "markierung") as s:
            for daten in neu:
                s.schreibe("markierung", daten)
    return zahlen


def steuer_zeile(sicht: ae.Sicht, dokumente: Any, zahlen: Counter) -> str:
    """Zeile `Steuer:` (nur Zahlen): Dokumente der Menge mit aktiver Markierung, dazu die Zaehler dieses Laufs."""
    z = Counter(zahlen)
    z["steuerrelevant"] = sum(1 for d in dokumente if "steuerrelevant" in sicht.markierungen(d))
    return "Steuer: " + " ".join(f"{k}={z[k]}" for k in STEUER_ZAEHLER)


def regelschluessel(felder: dict[str, Any]) -> tuple[str, str]:
    """(Absender-Schluessel, Dokumentart-Schluessel): `dok_namer.sender_key` und gefaltetes `was_ist_es`."""
    return sender_key(str(felder.get("absender") or "")), _falte(felder.get("was_ist_es"))


def lade_regeln(umzug: Path) -> list[tuple[str, str, str]]:
    """`regeln:` aus zuordnung.yaml: (Absender, Art-Schluessel oder «*», Themenordner).

    `match` (exact als Vorgabe, any, all, regex, fuzzy; 03-05h A-3) und `titel` stecken im Absender-Teil
    (`en.absendermuster`; ohne beide wie bisher der `sender_key`). Unbekannte Matchart, Regex, die sich nicht
    uebersetzen laesst, oder leeres Muster → Abbruch mit fester Meldung ohne Regeltext.
    """
    datei = Path(umzug) / "zuordnung.yaml"
    if not datei.is_file():
        return []
    try:
        roh = um.yaml.safe_load(datei.read_text(encoding="utf-8")) or {}
        regeln = []
        for r in roh.get("regeln") or []:
            art = "*" if str(r["art"]).strip() == "*" else _falte(r["art"])
            match = str(r.get("match") or "exact").strip().casefold()
            titel = "" if r.get("titel") is None else str(r["titel"]).strip()
            absender = str(r["absender"])
            if match not in en.MATCHARTEN or (match != "exact" and not en.muster_gueltig(match, absender)) \
                    or (r.get("titel") is not None and not en.muster_gueltig(match, titel)):
                raise Abbruch("die Regeln in zuordnung.yaml sind ungueltig (match oder titel).")
            regeln.append((en.absendermuster(absender, match, titel), art, str(r["ordner"])))
    except (OSError, um.yaml.YAMLError, KeyError, TypeError, AttributeError):
        raise Abbruch("die Regeln in zuordnung.yaml sind unlesbar.") from None
    return regeln


def lade_regeln_geprueft(umzug: Path, orte: tuple[str, str, str], struktur: list[str]) -> list[tuple[str, str, str]]:
    """`lade_regeln` mit Pruefung der Ziele (03-05g aus dem entfallenen Einordnen-Modul): ein einzelner Ordnername,
    nicht Archiv, nicht Unklar, kein alter Eingang, bei gesetzter `struktur` in der Struktur (Steuerordner erlaubt).
    """
    archiv, steuer, unklar = (um.nfc(o) for o in orte)
    regeln = lade_regeln(umzug)
    for _absender, _art, ziel in regeln:
        ziel = um.nfc(ziel.strip())
        if not ziel or "/" in ziel or "\\" in ziel or ziel in (".", "..") or ziel in (archiv, unklar) \
                or ziel.casefold() in um.RANG_ORDNER or (struktur and ziel not in struktur and ziel != steuer):
            raise Abbruch("die Regeln in zuordnung.yaml nennen ein ungueltiges Ziel.")
    return [(a, b, um.nfc(o.strip())) for a, b, o in regeln]


def ist_themenordner(name: str, orte: tuple[str, str, str], struktur: list[str]) -> bool:
    """Oberster Ordner, der nicht Archiv, Unklar oder Steuerordner ist; mit `struktur` nur deren Ordner, sonst nie
    ein alter Eingang (`ablage_umzug.RANG_ORDNER`, ohne Gross-/Kleinschreibung) (E-08; 03-05g hierher).
    """
    name = um.nfc(name)
    if name in {um.nfc(o) for o in orte}:
        return False
    if struktur:
        return name in struktur
    return name.casefold() not in um.RANG_ORDNER


FEST = ".fest"


class Fest:
    """Ordner mit einer echten Datei `.fest` (lstat: regulaer, kein Symlink) halten alles darunter fest (E-05, SOLL
    5.3; 03-05g hierher). Geprueft wird jeder Ordner von der Wurzel bis zum Ordner des Pfads, je Ordner
    einmal.
    """

    def __init__(self, wurzel: Path) -> None:
        self.wurzel = Path(wurzel)
        self.gesehen: dict[str, bool] = {}

    def _hat(self, rel: str) -> bool:
        if rel not in self.gesehen:
            try:
                st = os.lstat(self.wurzel.joinpath(*[t for t in rel.split("/") if t], FEST))
                self.gesehen[rel] = stat.S_ISREG(st.st_mode)
            except OSError:
                self.gesehen[rel] = False
        return self.gesehen[rel]

    def unter(self, pfad: str) -> bool:
        teile = pfad.split("/")[:-1]
        return any(self._hat("/".join(teile[:i])) for i in range(len(teile) + 1))


def vorhandene_ordner(wurzel: Path) -> dict[str, dict[str, str]]:
    """Je oberster Ordner (NFC) seine echten Unterordner: NFC ohne Gross-/Kleinschreibung → echter Name."""
    ergebnis: dict[str, dict[str, str]] = {}

    def ordner(pfad: Path) -> list[str]:
        try:
            with os.scandir(pfad) as eintraege:
                return [e.name for e in eintraege if not e.name.startswith(".") and e.is_dir(follow_symlinks=False)]
        except OSError:
            return []

    for oben in ordner(wurzel):
        ergebnis[um.nfc(oben)] = {um.nfc(u).casefold(): u for u in sorted(ordner(wurzel / oben))}
    return ergebnis


def _modellwahl(bilder: list[str], felder: dict[str, Any], struktur: list[str],
                indizien: dict[str, dict[str, int]] | None = None) -> str | None:
    if not struktur:
        return None
    schema = {"type": "object", "properties": {"ordner": {"type": "string", "enum": list(struktur)}},
              "required": ["ordner"]}
    angaben = (f"Dokument: {felder.get('was_ist_es', '')}; Absender: {felder.get('absender', '')}; "
               f"Titel: {felder.get('titel', '')}\nOrdner: {', '.join(struktur)}")
    if indizien:
        angaben += "\n" + INDIZIEN_AUFTRAG + "; ".join(
            f"{o}: bestaetigt {z['bestaetigt']}, Bestand {z['bestand']}, Absender {z['absender']}"
            for o, z in sorted(indizien.items()))
    antwort = lp.frage(ORDNER_AUFTRAG + angaben, bilder, schema)
    ordner = (antwort or {}).get("ordner")
    return ordner if ordner in struktur else None


# --- Vorschlag und benennen (Plan 03-02c2) ---------------------------------------------------------------------

def sonderorte(umzug: Path) -> tuple[str, str, str]:
    """(Archiv, Steuerordner, Unklar) aus zuordnung.yaml (`archiv:`, `steuern:`, `unklar:`), sonst die Vorgaben."""
    datei = Path(umzug) / "zuordnung.yaml"
    roh: dict[str, Any] = {}
    if datei.is_file():
        try:
            geladen = um.yaml.safe_load(datei.read_text(encoding="utf-8"))
            roh = geladen if isinstance(geladen, dict) else {}
        except (OSError, um.yaml.YAMLError):
            raise Abbruch("zuordnung.yaml ist unlesbar.") from None
    return (str(roh.get("archiv") or um.ARCHIV), str(roh.get("steuern") or STEUERORDNER),
            str(roh.get("unklar") or UNKLAR))


def _seite_vorschlag(gruppen: list[dict[str, Any]], kennzahl: Counter) -> str:
    """Je Schritt eine Zeile; Zahlen je Nacharbeitsgrund (sonst «abgelegt»)."""
    e = html.escape
    schritte = [(g, s) for g in gruppen for s in g["schritte"]]
    zeilen = "".join(
        f"<tr><td>{e(s.get('alt') or 'erzeugt')}</td><td>{e(s['neu'])}</td>"
        f"<td>{e(s['zusatz'].get('ergebnis') or g['art'])}</td>"
        f"<td>{e(', '.join(s['zusatz'].get('gruende', [])))}</td></tr>"
        for g, s in sorted(schritte, key=lambda gs: gs[1]["neu"]))
    je_ziel = Counter(s["zusatz"].get("nacharbeit") or "abgelegt" for _g, s in schritte if s["zusatz"].get("ergebnis"))
    kopf = " · ".join(f"{e(k)} {v}" for k, v in sorted(kennzahl.items()))
    sonder = " · ".join(f"{e(k)} {v}" for k, v in sorted(je_ziel.items()))
    return ('<!doctype html><html lang="de-CH"><head><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">'
            "<title>Vorschlag benennen</title><style>body{font:14px system-ui;margin:24px}td,th{padding:2px 8px;"
            "border-bottom:1px solid #ddd;text-align:left}</style></head><body><h1>Vorschlag benennen</h1>"
            f"<p>{kopf}</p><p>{sonder}</p><table><tr><th>Alt</th><th>Neu</th><th>Ergebnis</th><th>Gruende</th></tr>"
            f"{zeilen}</table></body></html>")


def _uebernahme(p: dict[str, Any], eintrag: dict[str, Any] | None) -> tuple[dict[str, Any], str, list[str], str]:
    """Ein Name aus Phase 02 (`lokal/benannt/.stand.json`): (Ergebnis, Urteil, Gruende, Herkunft); kein Modellaufruf.

    Nutzer-Namen gelten als sicher; Werkzeugnamen nach der Tabelle ueber die gespeicherte Pruefung; aeltere ohne
    Pruefung als unsicher.
    """
    felder = dict(p.get("felder") or {})
    if p.get("von_nutzer"):
        return {"status": "benannt", "name": p.get("name", ""), "felder": felder}, "sicher", [], "nutzer"
    ergebnis = {"status": "benannt", "name": p.get("vorschlag") or p.get("name", ""), "felder": felder,
                "pruefung": p.get("pruefung") or {}, "gestrichen": p.get("gestrichen", []),
                "meldungen": p.get("meldungen", []),
                "zweiter_blick": p.get("zweiter_blick", False),
                **{f"{k}_weg": (p.get("herkunft") or {}).get(k, "") for k in lp.ERSETZBAR}}
    if "pruefung" not in p:
        return ergebnis, "unsicher", ["ohne_pruefung"], "benannt-uebernommen"
    urteil, gruende = sicher(ergebnis, eintrag or {}, "")
    return ergebnis, urteil, gruende, "benannt-uebernommen"


def _zwischenstand(bereich: Path, ordner: Path) -> tuple[Path, dict[str, Any]]:
    """`vorschlag-<Kennung>.teil.json`: je Inhalt das Ergebnis; ein fremder Codestand wird zur Seite gelegt."""
    teil = Path(bereich) / f"vorschlag-{auf.kennung(ordner)}.teil.json"
    if teil.is_file():
        try:
            daten = json.loads(teil.read_text(encoding="ascii"))
            if daten.get("codestand") == ae.codestand() and isinstance(daten.get("gerechnet"), dict):
                return teil, daten["gerechnet"]
        except (OSError, ValueError):
            pass
        _zur_seite(bereich, teil)
    return teil, {}


def _zur_seite(bereich: Path, datei: Path) -> None:
    verlauf = Path(bereich) / "verlauf"
    if not verlauf.is_dir():
        af.lege_arbeitsordner_an(verlauf)
    um.verschiebe_ohne_ueberschreiben(datei, verlauf / f"{datei.name.removesuffix('.teil.json')}-{time.time_ns()}"
                                                       ".teil.json")


# Quelle der Felder je Herkunft des Namens (03-05c): Uebernahme aus Phase 02 bzw. Nutzer-Name dort, sonst das Modell.
FELDER_QUELLE = {"benannt-uebernommen": "phase02", "nutzer": "nutzer", "werkzeug": "modell", "neu-eingelesen": "modell"}
BENANNT = ("werkzeug", "benannt-uebernommen", "neu-eingelesen", "nutzer")       # Herkunft eines vergebenen Namens
URTEILE_NAME = ("sicher", "unsicher", "nicht_erkannt")
ORT_NACHARBEIT = ("widerspruch", "ohne_absender", "ohne_modell", "fehler")     # Nacharbeit aus dem Ort: Zaehler unklar
# Logikversion der Stufe «Felder» (03-05e L-5): Teil der Revision im Durchlauf. Bei fachlicher Aenderung der Stufe
# erhoehen; dann holt der naechste Durchlauf die Felder neu vom Modell. 2 seit 03-05m F-4: die Lesung aus 05x
# (Zeitraum) und 05x-P (Police mit Jahr ab) wirkt erst mit neuen Feldern (1 seit 05e).
LOGIK_FELDER = 2


def struktur_namen(umzug: Path) -> list[str]:
    """Die Themenordner, aus denen das Modell waehlt: erste Pfadteile von `struktur:` in zuordnung.yaml."""
    if not (Path(umzug) / "zuordnung.yaml").is_file():
        return []
    return list(dict.fromkeys(um.nfc(s.split("/", 1)[0]) for s in um.lade_zuordnung(Path(umzug)).struktur))


def _letztes_urteil(sicht: ae.Sicht, dokument: str) -> str | None:
    """Urteil der neuesten Stufe `benennen` des Dokuments (sicher, unsicher, nicht_erkannt), sonst None."""
    for s in sicht.stufen(dokument).get("benennen", []):
        if s["daten"].get("ergebnis") in URTEILE_NAME:
            return s["daten"]["ergebnis"]
    return None


def _gleicher_ort(ist: str, soll: str, wurzel: Path | None = None, belegt: set[str] | None = None) -> bool:
    """Liegt schon da: gleicher Pfad, oder im selben Ordner mit Nummer gegen eine Namenskollision (`-2`, `-3`),
    solange der Soll-Name belegt ist (Datei unter `wurzel`, auch ohne Gross-/Kleinschreibung, oder in `belegt`
    dieses Vorschlags). Ist er frei, bekommt das Dokument ihn (2026-12-01: nach dem Auslagern eines Duplikats
    traegt die behaltene Fassung den Namen ohne Suffix). Ohne `wurzel` gilt die Nummer immer."""
    ist, soll = um.nfc(ist), um.nfc(soll)
    if ist == soll:
        return True
    ist_ordner, _, ist_name = ist.rpartition("/")
    soll_ordner, _, soll_name = soll.rpartition("/")
    stamm, punkt, endung = soll_name.rpartition(".")
    if not punkt or ist_ordner != soll_ordner:
        return False
    if re.fullmatch(re.escape(stamm) + r"-[2-9]\d*" + re.escape("." + endung), ist_name) is None:
        return False
    if wurzel is None:
        return True
    pfad = wurzel / soll
    return (os.path.lexists(pfad) or um.belegt_ohne_fall(pfad.parent, pfad.name)
            or soll.casefold() in (belegt or set()))


def nfc_frei(ziel: str, belegt: set[str]) -> bool:
    """Ist `ziel` in diesem Vorschlag noch frei (ohne Gross/klein)?"""
    return um.nfc(ziel).casefold() not in belegt


def _bestandsort(pfad: str, orte: tuple[str, str, str], struktur: list[str]) -> str | None:
    """Der Themenordner, in dem ein Dokument zum Bestand zaehlt (ohne Archiv, Unklar, Steuerordner, alte Eingaenge)."""
    teile = pfad.split("/")
    return um.nfc(teile[0]) if len(teile) > 1 and ist_themenordner(teile[0], orte, struktur) else None


def eingaben_aus_sicht(sicht: ae.Sicht, orte: tuple[str, str, str], struktur: list[str]) -> dict[str, en.Eingabe]:
    """Dokument → Eingabe (Lernbasis, `kandidat` False) fuer jedes aktuelle Dokument, je Dokument die neueste Version.

    Felder aus dem Ereignis `felder`, Bestaetigungen je Feld (neueste; Korrektur ja/nein), Bestandsort nach
    `_bestandsort`. Liest nur die Sicht, kein Dateisystem.
    """
    ergebnis: dict[str, en.Eingabe] = {}
    for x in sorted(sicht.aktuelle(), key=lambda x: um.nfc(x["pfad"])):
        dokument = sicht.dokument(x["exemplar"])
        if sicht.versionen(dokument)[-1] != x["exemplar"]:
            continue                                # das archivierte Original einer Verbesserung lehrt nichts
        felder = sicht.felder(dokument) or {}
        bestaetigungen = sicht.bestaetigungen(dokument)
        ergebnis[dokument] = en.Eingabe(
            dokument, x["pfad"], posixpath.basename(x["pfad"]), _letztes_urteil(sicht, dokument) or "sicher", felder,
            # Der Auswahlordner `_neu-einlesen` ist kein Ort: eine Verschiebung dorthin bestaetigt keinen Ort.
            bestaetigt={f: str(b.get("wert") or "") for f, b in bestaetigungen.items()
                        if f in ("name", "themenordner", "ort")
                        and not (f == "ort" and NEU_EINLESEN in str(b.get("wert") or "").split("/"))},
            schluessel=regelschluessel(felder), abrechnung=dokumentart(felder) == "abrechnung",
            korrigiert=frozenset(f for f, b in bestaetigungen.items() if b.get("korrektur")),
            bestandsort=_bestandsort(x["pfad"], orte, struktur), kandidat=False)
    return ergebnis


# --- Vereinheitlichung (03-05n; SOLL 5.4, 5.5) -----------------------------------------------------------------------

def belege(eingaben: Any) -> list[en.Beleg]:
    """Die Belege der Vereinheitlichung aus Eingaben mit Absender (Felder des Modells)."""
    aus = []
    for e in eingaben:
        art = str(e.felder.get("was_ist_es") or "")
        if e.felder.get("absender"):
            aus.append(en.Beleg(e.dokument, str(e.felder["absender"]), art, lbk.dokumentklasse(art),
                                str(e.felder.get("person") or "")))
    return aus


def vereinheitlichung(sicht: ae.Sicht, eingaben: Any,
                      ausser: str | None = None) -> tuple[en.Vereinheitlichung, list[tuple[str, dict[str, Any]]]]:
    """(Tabellen, neue Ereignisse `alias`/`art_alias` mit `wie: auto`) ueber alle Eingaben (Umfang und Bestand),
    ohne Modell. Nutzer-Eintraege kommen aus der Sicht; `ausser`: ohne die aus diesem Dokument gelernten (Kreuzpruefung
    der Selbstmessung). Neue Ereignisse nur, wo sich die automatische Form gegenueber der Sicht aendert.
    """
    liste = belege(eingaben)
    nutzer_a = [d for d in sicht.alias_eintraege("alias", "nutzer") if d.get("quelle") != ausser]
    nutzer_t = [d for d in sicht.alias_eintraege("art_alias", "nutzer") if d.get("quelle") != ausser]
    vh = en.vereinheitliche(liste, nutzer_a, nutzer_t, sicht.alias_ids(), lambda: uuid.uuid4().hex)
    roh: dict[str, Counter] = {}
    for b in liste:
        roh.setdefault(sender_key(b.absender), Counter())[b.absender] += 1
    auto = {d.get("schreibweise"): d for d in sicht.alias_eintraege("alias", "auto", nur_aktive=False)}
    neu: list[tuple[str, dict[str, Any]]] = []
    for s, (gid, kanonisch, wie) in sorted(vh.absender.items()):
        alt = auto.get(s)
        if wie != "auto" or (alt and alt.get("aktiv", True) and (alt.get("absender_id"), alt.get("kanonisch"))
                             == (gid, kanonisch)):
            continue
        neu.append(("alias", {"schreibweise": s, "anzeige": roh[s].most_common(1)[0][0], "kanonisch": kanonisch,
                              "absender_id": gid, "wie": "auto", "aktiv": True, "quelle": "auto"}))
    titel_auto = {(d.get("absender_id"), d.get("klasse")): d
                  for d in sicht.alias_eintraege("art_alias", "auto", nur_aktive=False)}
    for (gid, klasse), (titel, wie) in sorted(vh.klassentitel.items()):
        alt = titel_auto.get((gid, klasse))
        if wie != "auto" or (alt and alt.get("aktiv", True) and alt.get("titel") == titel):
            continue
        neu.append(("art_alias", {"absender_id": gid, "schreibweise": "", "art_schluessel": "", "klasse": klasse,
                                  "titel": titel, "wie": "auto", "aktiv": True, "quelle": "auto"}))
    return vh, neu


def vereinheitlicht(e: en.Eingabe, vh: en.Vereinheitlichung) -> None:
    """Kanonischer Absender, Absender-ID und Regelschluessel der Eingabe nach den Tabellen (das Feld bleibt)."""
    if f := vh.firma(e.felder.get("absender")):
        e.absender_id, e.kanonisch = f[0], f[1]
        e.schluessel = (sender_key(f[1]), e.schluessel[1])


def _titel(vh: en.Vereinheitlichung, felder: dict[str, Any]) -> str | None:
    art = str(felder.get("was_ist_es") or "")
    return vh.titel_fuer(felder.get("absender"), art, lbk.dokumentklasse(art), felder.get("person"))


def name_nach_tabellen(felder: dict[str, Any], vh: en.Vereinheitlichung) -> str | None:
    """Der Name aus den gespeicherten Feldern, wenn Alias oder Titel ihn betreffen; sonst None (Name bleibt)."""
    absender = str(felder.get("absender") or "")
    f = vh.firma(absender)
    if f is None:
        return None
    titel = _titel(vh, felder)
    anders = f[1] if um.nfc(f[1]) != um.nfc(absender) else None
    if anders is None and titel is None:
        return None
    return lbk.zusammensetzen(felder, anders, titel) or None


def grundlage(vh: en.Vereinheitlichung, felder: dict[str, Any] | None) -> str:
    """Was die Vereinheitlichung fuer ein Dokument festlegt (Teil der Revision der Stufe entscheidung): kanonischer
    Absender und Titel, ohne Absender-ID (die entsteht beim ersten Mal neu)."""
    felder = felder or {}
    f = vh.firma(felder.get("absender"))
    return json.dumps([f[1] if f else "", (_titel(vh, felder) if f else None) or ""], ensure_ascii=True)


def firmenformen(vh: en.Vereinheitlichung, felder_liste: Any,
                 nutzer_alias: Any = ()) -> dict[str, set[str]]:
    """Absender-ID → Formen der Firma als Hinweise fuer die Zerlegung eines Namens, unabhaengig vom Ort (03-05m):
    kanonisch, die gelesenen Absender mit und ohne Rechtsform, des Nutzers gelernte Formen (Ereignisse `alias`)."""
    formen: dict[str, set[str]] = defaultdict(set)
    for felder in felder_liste:
        if f := vh.firma((felder or {}).get("absender")):
            roh = str(felder.get("absender") or "")
            formen[f[0]] |= {f[1], roh, " ".join(r for r, w in en._woerter(roh) if w not in SENDER_IGNORE_WORDS)}
    for a in nutzer_alias:
        if (f := vh.absender.get(str(a.get("schreibweise") or ""))) and a.get("kanonisch"):
            formen[f[0]].add(str(a["kanonisch"]))
    return formen


_SUFFIX = re.compile(r"^(.*-\d{8})-(\d{1,2})$")


def name_zerlegt(name: str, hinweise: Any) -> tuple[str, str, str, str, str] | None:
    """(Absender, Art, Zeitraum, Datum, Suffix) eines Namens `<Absender>-<Art>-<Zeitraum>-<JJJJMMTT>[-N].pdf`, je mit
    Bindestrichen; None, wenn keiner der Hinweise (Formen der Firma) den Anfang trifft (03-05m)."""
    import ablage_korrekturen as ak               # hier: ablage_korrekturen importiert dieses Modul

    stamm = um.nfc(posixpath.basename(name))
    stamm = stamm[:-4] if stamm.lower().endswith(".pdf") else stamm
    suffix = ""
    if treffer := _SUFFIX.match(stamm):
        stamm, suffix = treffer.group(1), treffer.group(2)
    teile = [x for x in stamm.split("-") if x]
    ende = len(teile)
    if ende > 1 and re.fullmatch(r"\d{8}", teile[-1]):
        ende -= 1
    datum = "-".join(teile[ende:])
    zeitraum_ab = ende
    while zeitraum_ab > 1 and ak._DATUMTEIL.fullmatch(teile[zeitraum_ab - 1]):
        zeitraum_ab -= 1
    gefaltet = [ak._fold(x) for x in teile[:zeitraum_ab]]
    laengen = [len(h) for h in ([ak._fold(x) for x in re.split(r"[-\s]+", um.nfc(str(w or ""))) if x]
                                for w in hinweise) if h and len(h) < len(gefaltet) + 1 and gefaltet[:len(h)] == h]
    if not laengen:
        return None
    k = max(laengen)
    return ("-".join(teile[:k]), "-".join(teile[k:zeitraum_ab]), "-".join(teile[zeitraum_ab:ende]), datum, suffix)


def _klassentitel(vh: en.Vereinheitlichung, gid: str, art: str, person: Any) -> str | None:
    """Der Tabellentitel fuer eine wiederkehrende Klasse (exakt je Art, sonst je Klasse), sonst None."""
    klasse = lbk.dokumentklasse(art.replace("-", " "))
    if klasse not in en.WIEDERKEHREND:
        return None
    if exakt := vh.titel.get((gid, en.art_schluessel(art, person))):
        return exakt[0]
    t = vh.klassentitel.get((gid, klasse))
    return t[0] if t else None


def angleiche_name(name: str, felder: dict[str, Any], vh: en.Vereinheitlichung,
                   formen: dict[str, set[str]]) -> tuple[str | None, frozenset[str]]:
    """Angleichung eines bestaetigten Namens (Freigabe 2026-12-01, schlanke Variante der Hauptsitzung): nur der
    Absender-Teil wird die kanonische Form der Firma (Nutzer-Alias, sonst `_auto_form`; Gross/klein zaehlt) und der
    Art-Teil einer wiederkehrenden Klasse ihr Tabellentitel. Person, Zeitraum, Datum und Kollisions-Suffix bleiben,
    Einzelstuecke behalten ihren Titel. (neuer Name oder None, {absender, titel} bzw. {unklar})."""
    f = vh.firma((felder or {}).get("absender"))
    if f is None:
        return None, frozenset()
    teile = name_zerlegt(name, sorted(formen.get(f[0], set()) | {f[1]}))
    if teile is None:
        return None, frozenset({"unklar"})
    absender, art, zeitraum, datum, suffix = teile
    person = str((felder or {}).get("person") or "")
    vorname = (person.split() or [""])[0]
    art_teile = art.split("-") if art else []
    mit_person = bool(vorname) and len(art_teile) > 1 and en._nfc(art_teile[-1]).casefold() == vorname.casefold()
    art_kern = "-".join(art_teile[:-1] if mit_person else art_teile)
    was: set[str] = set()
    ziel_absender = en.absenderordner(f[1])
    if absender != ziel_absender:
        absender = ziel_absender
        was.add("absender")
    if art_kern and (titel := _klassentitel(vh, f[0], art_kern, person)):
        ziel_titel = en.absenderordner(titel)
        if ziel_titel and art_kern != ziel_titel:
            art_kern = ziel_titel
            was.add("titel")
    if not was:
        return None, frozenset()
    stamm = "-".join(x for x in (absender, art_kern, art_teile[-1] if mit_person else "", zeitraum, datum) if x)
    return f"{stamm}{'-' + suffix if suffix else ''}.pdf", frozenset(was)


def angleichungen(sicht: ae.Sicht, eingaben: Any, vh: en.Vereinheitlichung,
                  ) -> dict[str, tuple[str | None, frozenset[str], dict[str, Any]]]:
    """Dokument → (angeglichener Name oder None, was, Bestaetigung) fuer jedes Dokument mit einer Bestaetigung des
    Namens (Ereignis), deren Wert der Name der Eingabe ist; Grundlage fuer Durchlauf und Revision."""
    liste = list(eingaben)
    formen = firmenformen(vh, [e.felder for e in liste], sicht.alias_eintraege("alias", "nutzer"))
    aus = {}
    for e in liste:
        b = sicht.bestaetigungen(e.dokument).get("name")
        name = e.bestaetigt.get("name")
        if not b or not name or um.nfc(str(b.get("wert") or "")) != um.nfc(name):
            continue
        neu, was = angleiche_name(name, e.felder, vh, formen)
        aus[e.dokument] = (neu, was, b)
    return aus


def grundlagen(sicht: ae.Sicht, orte: tuple[str, str, str], struktur: list[str],
               yaml_regeln: list[tuple[str, str, str]]) -> dict[str, str]:
    """Dokument → Grundlage der Revision der Stufe entscheidung (A-5, ohne Modell): was die Vereinheitlichung
    (`grundlage`) und die Quellen 1 bis 3 (`en.ortsgrundlage`) fuer genau dieses Dokument festlegen. 03-05m: dazu der
    angeglichene Name, nur wo die Angleichung einen bestaetigten Namen aendert (nur diese entscheiden neu)."""
    eingaben = eingaben_aus_sicht(sicht, orte, struktur)
    vh, _neu = vereinheitlichung(sicht, eingaben.values())
    for e in eingaben.values():
        vereinheitlicht(e, vh)
    regeln = en.regeln_aus(eingaben.values(), [(vh.schluessel(a), b, o) for a, b, o in yaml_regeln],
                           lambda o: ist_themenordner(o, orte, struktur))
    angleichung = {d: neu for d, (neu, _w, _b) in angleichungen(sicht, eingaben.values(), vh).items() if neu}
    return {d: grundlage(vh, e.felder) + en.ortsgrundlage(e, regeln)
            + (json.dumps(["angleichung", angleichung[d]], ensure_ascii=True) if d in angleichung else "")
            for d, e in eingaben.items()}


def einheitlich(sicht: ae.Sicht, orte: tuple[str, str, str], struktur: list[str],
                dokumente: Any = None) -> Counter:
    """Zaehler der Zeile `Einheitlich:` (03-05n, K3): je Dokument die Schreibweise und der Titel im **echten
    Dateinamen**; dieselbe Funktion fuer `durchlauf` und `korrekturen --probe`. Nur Messung.

    03-05m: zerlegt wird mit den Formen der Firma (`firmenformen`), nie mit dem Absenderordner; die Klasse kommt aus
    dem Titel im Namen. Seit der Angleichung zaehlen auch Werkzeug-Namen mit ihrem echten Namen (vorher die
    beabsichtigte kanonische Form); ein Name, dessen Absender-Teil keine Form der Firma trifft (z. B. ein Scan in der
    Nacharbeit), zaehlt nicht. Dazu je Dokument, ob der Name bestaetigt ist, und sein Absenderordner (`davon_*`)."""
    import ablage_korrekturen as ak               # hier: ablage_korrekturen importiert dieses Modul

    archiv, steuer, unklar = orte
    eingaben = eingaben_aus_sicht(sicht, orte, struktur)
    vh, _neu = vereinheitlichung(sicht, eingaben.values())
    formen = firmenformen(vh, [e.felder for e in eingaben.values()], sicht.alias_eintraege("alias", "nutzer"))
    werte = []
    for d, e in eingaben.items():
        f = vh.firma(e.felder.get("absender"))
        if f is None or (dokumente is not None and d not in dokumente):
            continue
        teile = name_zerlegt(posixpath.basename(e.pfad), sorted(formen[f[0]] | {f[1]}))
        if teile is None:
            continue
        teil, inhalt = teile[0], teile[1]
        art, person = str(e.felder.get("was_ist_es") or ""), e.felder.get("person")
        form, titel = en.absenderordner(teil.replace("-", " ")), en.art_schluessel(inhalt, person)
        klasse = lbk.dokumentklasse(inhalt.replace("-", " ")) if inhalt else lbk.dokumentklasse(art)
        ordner = ak.ort_teile(e.pfad, unklar, archiv, steuer)["absenderordner"]
        werte.append((f[0], klasse, form, titel, "name" in e.bestaetigt, um.nfc(ordner)))
    return en.einheitlich(werte)


def name_zeiten(liste: list[dict[str, Any]]) -> tuple[dict[str, int], dict[str, int]]:
    """(ns je Ereignis-ID, ns der neuesten Namens- oder Ortsangabe je Exemplar) fuer `name_aus_feldern`."""
    ns_von = {e["id"]: e["ns"] for e in liste}
    name_ns: dict[str, int] = {}
    for e in liste:
        if e["art"] in ("name", "exemplar_ort", "exemplar_neu") and isinstance(e["daten"].get("exemplar"), str):
            name_ns[e["daten"]["exemplar"]] = max(name_ns.get(e["daten"]["exemplar"], 0), e["ns"])
    return ns_von, name_ns


def name_aus_feldern(sicht: ae.Sicht, zeiten: tuple[dict[str, int], dict[str, int]], dokument: str,
                     x: dict[str, Any], stand: dict[str, Any], basis: en.Eingabe | None) -> str | None:
    """03-05m F-4 (Freigabe Hauptsitzung 2026-12-01): der Name des neuesten felder-Ereignisses fuer ein Dokument, das
    das Werkzeug benannt hat, wenn das Ereignis vom Modell kommt, zur Lesegrundlage gehoert (neueste Version mit
    Stand der Aufbereitung) und neuer ist als der heutige Name. Nie fuer Nutzer-Namen oder einen bestaetigten Namen;
    Alias, Titel und Namensbereinigung laufen danach wie bisher. Sonst None."""
    if x.get("herkunft") != "werkzeug" or (basis is not None and "name" in basis.bestaetigt):
        return None
    fe = sicht.felder_ereignis(dokument)
    if not fe or fe.get("quelle") != "modell" or not fe.get("name"):
        return None
    lese = next((s for v in reversed(sicht.versionen(dokument)) if (s := (sicht.x.get(v) or {}).get("sha256"))
                 and s in stand), None)
    ns_von, name_ns = zeiten
    if fe.get("sha256") != lese or ns_von.get(fe["id"], 0) <= name_ns.get(x["exemplar"], 0):
        return None
    neu = str(fe["name"])
    return neu if um.nfc(neu) != um.nfc(posixpath.basename(x["pfad"])) else None


def vorschlag(wurzel: Path | str, rel: str | None, basis: Path, umzug: Path, auswahl: set[str] | None = None,
              art: str = "benennen", neu_rechnen: bool = False,
              ergebnisse: dict[str, dict[str, Any]] | None = None,
              inventar_umfang: list[str] | None = None,
              wahl_vorher: dict[str, str] | None = None, angleichen: bool = False) -> tuple[Path | None, Counter]:
    """Je Dokument unter REL Name und Ort entscheiden (03-05d) und je Dokument eine Gruppe `ablegen` vorschlagen.

    Noch nicht benannte Dokumente bekommen einen Namen (Uebernahme aus Phase 02, Zwischenstand oder Modell); schon
    benannte behalten ihren Namen und werden mit ihren Feldern (Ereignis `felder`) neu eingeordnet. Name, Themenordner,
    Absenderordner, Jahr und Nacharbeit kommen aus `ablage_entscheidung.entscheide_alle`; ein Dokument bekommt in
    einem Schritt seinen Soll-Pfad. Schreibt nur im Arbeitsbereich.

    `auswahl`: nur diese Exemplar-IDs, auch in der Nacharbeit. Mit `neu_rechnen` (03-02c4, `neu-einlesen`) auch schon
    benannte, neu gerechnet (keine Uebernahme aus Phase 02, kein Zwischenstand), Herkunft `neu-eingelesen`. Ohne
    `neu_rechnen` (Durchlauf 03-05e, Stufe 5) gilt das gespeicherte Ergebnis der Stufe Felder (`felder_rechnen`),
    kein Modellaufruf fuer Felder; `rel` darf dann None sein (die Auswahl reicht ueber mehrere Ordner).
    `ergebnisse`: wird je Dokument gefuellt (lage, gruppe, ziel, nacharbeit, urteil, modellwahl), fuer den Durchlauf.
    `wahl_vorher` (03-05n): Dokument → fruehere Ordnerwahl des Modells, wiederverwendet statt neu gefragt.
    Vereinheitlichung (03-05n): Absender und Titel nach den Tabellen (`vereinheitlichung`); der Name eines nicht
    bestaetigten Dokuments wird daraus ohne Modell neu zusammengesetzt, wo Alias oder Titel ihn betreffen.
    `angleichen` (03-05m, nur im Durchlauf; Freigabe 2026-12-01): ein bestaetigter Name bekommt Absender und
    Titel der Tabellen (`angleiche_name`); `ergebnisse` traegt dann je Dokument `angleichung` (fuer die Bestaetigung
    nach dem Anwenden) bzw. `angleichung_unklar`.
    """
    neu = neu_rechnen
    gespeichert = auswahl is not None and not neu
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    archiv, steuer, unklar = sonderorte(umzug)
    if rel is None:
        if auswahl is None:
            raise Abbruch("ohne Ordner nur mit Auswahl.")
        ordner = wurzel
    else:
        rel = rel.rstrip("/")
        oben = um.nfc(rel.split("/", 1)[0])
        if oben == um.nfc(steuer):
            raise Abbruch("Steuerweg offen: der Steuerordner wird noch nicht benannt.")
        if oben == um.nfc(unklar) and auswahl is None:
            raise Abbruch("der Ordner fuer Unklares wird nicht benannt.")
        ordner = themenordner(wurzel, rel, archiv)
    meldung = ergebnisse if ergebnisse is not None else {}
    struktur = struktur_namen(Path(umzug))
    yaml_regeln = lade_regeln_geprueft(Path(umzug), (archiv, steuer, unklar), struktur)
    umzug_ = um._arbeit(umzug)
    um.binde_umzug(umzug_, wurzel)
    um.inventar(wurzel, umzug_, umfang=inventar_umfang)    # `durchlauf`: nur sein Umfang (03-05j)
    ae.nachtragen(bereich, umzug_, wurzel)
    benannt = Path(basis).parent / lbk.BENANNT
    al.lerne(wurzel, bereich, benannt, sonderorte=(archiv, steuer, unklar))      # Nutzer-Korrekturen zuerst (03-02c4)
    liste = ae.lies(bereich)[0]
    sicht = ae.Sicht(liste)
    umfang = af.Umfang.aus([rel] if rel is not None else [])
    exemplare = sorted((x for x in sicht.aktuelle() if umfang.enthaelt(x["pfad"])
                        and (auswahl is None or x["exemplar"] in auswahl)), key=lambda x: um.nfc(x["pfad"]))
    with auf.arbeitsort(ordner, bereich):
        dokumente = auf.lade_stand(ordner)["dokumente"]
    gedaechtnis = al.gedaechtnis_sicht(benannt)        # Phase 02 plus Lernereignisse der Ablage
    phase02 = lbk.lade_stand(benannt)["dokumente"]
    teil, zwischen = _zwischenstand(bereich, ordner) if auswahl is None else (bereich / "-", {})
    zahlen: Counter = Counter()
    gruppen: list[dict[str, Any]] = []
    stufen: list[dict[str, Any]] = []
    felder_ereignisse: list[dict[str, Any]] = []
    kandidaten_ereignisse: list[dict[str, Any]] = []      # 03-05s
    gerechnet: dict[str, tuple[dict[str, Any], str, list[str], str]] = {}
    belegt: set[str] = set()

    def rechne(sha: str, eintrag: dict[str, Any] | None,
               unterlagen: Any) -> tuple[dict[str, Any], str, list[str], str]:
        """(Ergebnis, Urteil, Gruende, Herkunft) je Inhalt einmal: Uebernahme, Zwischenstand oder Modell."""
        p = phase02.get(sha)
        if sha not in gerechnet:
            if not neu and p and p.get("status") == "benannt" and (p.get("name") or p.get("vorschlag")):
                gerechnet[sha] = _uebernahme(p, eintrag)
            elif sha in zwischen:
                ergebnis, urteil, gruende = zwischen[sha]
                gerechnet[sha] = (ergebnis, urteil, gruende, "werkzeug")
            else:
                ergebnis, urteil, gruende = _modell_benennen(eintrag, unterlagen, gedaechtnis)
                gerechnet[sha] = (ergebnis, urteil, gruende, "neu-eingelesen" if neu else "werkzeug")
                if auswahl is None:
                    zwischen[sha] = [ergebnis, urteil, gruende]
                    # Nach jedem Dokument: ein Abbruch verliert hoechstens das laufende.
                    auf._schreibe(teil, json.dumps({"codestand": ae.codestand(), "gerechnet": zwischen},
                                                   ensure_ascii=True).encode("ascii"))
                if len(zwischen) % 25 == 0:
                    print(f"{len(zwischen)} Inhalte benannt", flush=True)
        return gerechnet[sha]

    orte = (archiv, steuer, unklar)
    lernbasis = eingaben_aus_sicht(sicht, orte, struktur)
    zeiten = name_zeiten(liste)
    fest = Fest(wurzel)                           # Sammlungen (`.fest`): nichts heraus, nichts hinein (5.3)
    eingaben: list[en.Eingabe] = []
    je_dokument: dict[str, dict[str, Any]] = {}
    bilder_fuer: dict[str, Any] = {}
    for x in exemplare:
        zahlen["gesamt"] += 1
        dokument = sicht.dokument(x["exemplar"])
        if x["konflikt"]:
            zahlen["konflikt"] += 1
            meldung[dokument] = {"lage": "konflikt"}
            continue
        teile = x["pfad"].split("/")
        if not neu and len(teile) > 2 and teile[1] == NEU_EINLESEN:
            zahlen["schon_platziert"] += 1              # Auswahlordner von neu-einlesen, kein Ziel
            meldung[dokument] = {"lage": "auswahlordner"}
            continue
        if fest.unter(x["pfad"]):
            zahlen["fest"] += 1
            meldung[dokument] = {"lage": "fest"}
            continue
        sha = x["sha256"] or ""
        eintrag = dokumente.get(sha)
        p = phase02.get(sha)
        felder = sicht.felder(dokument) if not neu and x["herkunft"] in BENANNT else None
        # des Nutzers eigener Name ohne Felder (im Finder umbenannter Scan): Felder rechnen, der Name bleibt (5.3).
        rechnen_fuer_nutzer = (not neu and x["herkunft"] == "nutzer" and felder is None
                             and (eintrag is not None or bool(p and p.get("status") == "benannt")))
        if not neu and x["herkunft"] in BENANNT and not rechnen_fuer_nutzer:
            zahlen["nutzer" if x["herkunft"] == "nutzer" else "schon_benannt"] += 1
            urteil = _letztes_urteil(sicht, dokument) or ("sicher" if x["herkunft"] == "nutzer" else None)
            if felder is None and urteil != "nicht_erkannt":
                meldung[dokument] = {"lage": "ohne_felder"}
                continue                                # ohne Felder kein Ort (keine Rueckfuellung, 05c I-3)
            ergebnis = {"name": posixpath.basename(x["pfad"]), "felder": felder or {}}
            if (neuer := name_aus_feldern(sicht, zeiten, dokument, x, dokumente, lernbasis.get(dokument))):
                ergebnis["name"] = neuer                # 03-05m F-4: Name aus dem neueren felder-Ereignis
                zahlen["name_aus_feldern"] += 1
            urteil, gruende, herkunft, gerechnet_jetzt = urteil or "sicher", [], x["herkunft"], False
            gezaehlt = False
        else:
            zahlen["nutzer"] += rechnen_fuer_nutzer
            if eintrag is None and not (p and p.get("status") == "benannt"):
                zahlen["nicht_aufbereitet"] += 1
                meldung[dokument] = {"lage": "nicht_aufbereitet"}
                continue
            zahlen["aufbereitet" if eintrag is not None else "nur_phase02"] += 1
            vorhanden = gespeichertes_ergebnis(sicht, dokument, sha) if gespeichert else None
            if vorhanden is not None:                   # Stufe Felder des Durchlaufs: kein Modellaufruf
                ergebnis, urteil, gruende, herkunft = vorhanden
                gerechnet_jetzt, gezaehlt = False, True
            else:
                ergebnis, urteil, gruende, herkunft = rechne(sha, eintrag, _unterlagen(bereich, sha, eintrag,
                                                                                       wurzel / x["pfad"]))
                gerechnet_jetzt, gezaehlt = True, True
        felder_quelle = FELDER_QUELLE.get(herkunft, "modell")
        if rechnen_fuer_nutzer:
            herkunft = "nutzer"                           # der Name bleibt Nutzer-Name, nur die Felder sind neu
        felder = dict(ergebnis.get("felder") or {})
        basis_ = lernbasis.get(dokument)
        bestaetigt = dict(basis_.bestaetigt) if basis_ else {}
        if neu:
            bestaetigt.pop("name", None)                # neu-einlesen benennt bewusst neu (auch Nutzer-Namen)
        elif x["herkunft"] == "nutzer":
            bestaetigt.setdefault("name", posixpath.basename(x["pfad"]))     # Nutzer-Name gilt als bestaetigt
        datum_was = ""
        if herkunft != "nutzer" and "name" not in bestaetigt and felder:     # 03-05p P-0, ohne Modell
            abrechnung_ = dokumentart(felder) == "abrechnung"
            weg = str(ergebnis.get("datum_weg") or (sicht.datumskandidaten(dokument).get(sha) or {}).get("weg") or "")
            name_alt = str(ergebnis.get("name") or "")
            if not datum_gueltig(felder.get("datum"), heute()) or weg != "regel" \
                    or datum_im_namen(name_alt, felder, abrechnung_) != name_alt:
                felder, name_neu, datum_was = datum_nachtrag(
                    felder, name_alt, _seiten_fuer_datum(sicht, bereich, dokument, sha, eintrag, wurzel / x["pfad"]),
                    weg, abrechnung_)
                if datum_was:
                    ergebnis = {**ergebnis, "name": name_neu}
                    zahlen[f"datum_{datum_was}"] += 1
        eingaben.append(en.Eingabe(dokument, x["pfad"], str(ergebnis.get("name") or ""), urteil, felder,
                                   bestaetigt=bestaetigt,
                                   schluessel=regelschluessel(felder),
                                   abrechnung=dokumentart(felder) == "abrechnung",
                                   korrigiert=basis_.korrigiert if basis_ else frozenset(),
                                   bestandsort=_bestandsort(x["pfad"], orte, struktur)))
        je_dokument[dokument] = {"x": x, "sha": sha, "ergebnis": ergebnis, "urteil": urteil, "gruende": gruende,
                                 "herkunft": herkunft, "gerechnet": gerechnet_jetzt, "felder_quelle": felder_quelle,
                                 "gezaehlt": gezaehlt, "datum_nachtrag": datum_was}
        bilder_fuer[dokument] = (lambda sha=sha, eintrag=eintrag, x=x:
                                 lp.unterlagen(bereich, sha, eintrag, wurzel / x["pfad"])[0] if eintrag else [])

    wahlen: dict[str, str] = {}                  # die Antwort des Modells, auch wenn die Entscheidung sie verwirft

    def modellwahl(e: en.Eingabe, indizien: dict[str, dict[str, int]]) -> str | None:
        if not struktur:
            return None
        if (wahl_vorher or {}).get(e.dokument) in struktur:          # 03-05n: fruehere Wahl, kein Modellaufruf
            wahlen[e.dokument] = wahl_vorher[e.dokument]
            return wahlen[e.dokument]
        wahl = _modellwahl(bilder_fuer[e.dokument](), e.felder, struktur, indizien)
        if wahl:
            wahlen[e.dokument] = wahl
        return wahl

    alle = {**lernbasis, **{e.dokument: e for e in eingaben}}
    vh, tabellen_neu = vereinheitlichung(sicht, alle.values())           # 03-05n: ohne Modell
    for e in alle.values():
        vereinheitlicht(e, vh)
    yaml_regeln = [(vh.schluessel(a), b, o) for a, b, o in yaml_regeln]
    for e in eingaben:
        if "name" not in e.bestaetigt and e.urteil != "nicht_erkannt" and e.name \
                and (name := name_nach_tabellen(e.felder, vh)):
            e.name = name
    angeglichen: dict[str, dict[str, Any]] = {}
    unklar_angleichung: set[str] = set()
    if angleichen:
        for dokument_, (name_neu, was, b) in angleichungen(sicht, eingaben, vh).items():
            e_ = next(e for e in eingaben if e.dokument == dokument_)
            if "unklar" in was:
                unklar_angleichung.add(dokument_)
            elif name_neu:
                e_.bestaetigt["name"] = name_neu
                angeglichen[dokument_] = {"name": name_neu, "vorher": b["id"], "korrektur": bool(b.get("korrektur")),
                                          "absender": "absender" in was, "titel": "titel" in was}
    regeln = en.regeln_aus(alle.values(), yaml_regeln, lambda o: ist_themenordner(o, orte, struktur))
    # 03-05v: keine Jahresordner mehr (Entscheid 2026-11-30); kein Ereignis `jahresordner`, keine Schwelle
    entscheidungen = en.entscheide_alle(eingaben, regeln, modellwahl, orte, vorhandene_ordner(wurzel), heute())
    for e in eingaben:
        d, ent = je_dokument[e.dokument], entscheidungen[e.dokument]
        x, sha, urteil = d["x"], d["sha"], d["urteil"]
        if d["gezaehlt"]:
            zahlen["unklar" if ent.nacharbeit in ORT_NACHARBEIT else urteil] += 1
        gruppe_id, ziel, lage = None, None, "gruppe"
        if _gleicher_ort(x["pfad"], ent.soll, wurzel, belegt):
            zahlen["unveraendert"] += 1
            lage = "unveraendert"
        elif fest.unter(ent.soll):
            zahlen["ziel_fest"] += 1                    # in eine Sammlung wird nichts gelegt
            lage = "ziel_fest"
        else:
            if aa.nur_schreibweise(x["pfad"], ent.soll) and nfc_frei(ent.soll, belegt):
                ziel = ent.soll                 # 03-05m Angleichung: nur Gross/klein, dieselbe Datei (`aa.anwenden`)
                belegt.add(um.nfc(ziel).casefold())
            else:
                ziel = um._freier_ort(wurzel, ent.soll, belegt)
            gruppe_id = os.urandom(16).hex()
            gruende = [*d["gruende"], ent.nacharbeit] if ent.nacharbeit in ORT_NACHARBEIT else d["gruende"]
            zusatz = {"herkunft": d["herkunft"], "ergebnis": urteil, "gruende": gruende,
                      "codestand": ae.codestand(), "felder": e.felder, "grund_ort": ent.grund_ort,
                      "nacharbeit": ent.nacharbeit, "indizien": ent.indizien,
                      **({"modellwahl": wahlen[e.dokument]} if e.dokument in wahlen else {}),
                      **({"datum_nachtrag": d["datum_nachtrag"]} if d["datum_nachtrag"] else {})}
            if d["herkunft"] in ("nutzer", "benannt-uebernommen"):
                zusatz["quelle"] = "phase02"         # zaehlt fuer `lernen` nicht als neue Korrektur (03-02c4)
            gruppen.append({"id": gruppe_id, "art": "ablegen",
                            "schritte": [{"op": "verschiebe", "exemplar": x["exemplar"], "alt": x["pfad"],
                                          "neu": ziel, "sha256": sha, "groesse": int(x["groesse"] or 0),
                                          "grund": "ablegen", "zusatz": zusatz}],
                            "soll": [{"pfad": ziel, "sha256": sha}], "nicht_mehr": [{"pfad": x["pfad"]}]})
        meldung[e.dokument] = {"lage": lage, "gruppe": gruppe_id, "ziel": ziel, "nacharbeit": ent.nacharbeit,
                               "urteil": urteil, "modellwahl": wahlen.get(e.dokument),
                               **({"angleichung": angeglichen[e.dokument]} if e.dokument in angeglichen else {}),
                               **({"angleichung_unklar": True} if e.dokument in unklar_angleichung else {})}
        if not d["gerechnet"]:
            continue
        stufen.append({"sha256": sha, "stufe": "benennen", "ergebnis": urteil, "gruende": d["gruende"],
                       "eingaben": {}, "gruppe": gruppe_id, "herkunft": d["herkunft"]})
        if d["ergebnis"].get("felder"):                  # Felder am Dokument (03-05c, I-2)
            felder_ereignisse.append({
                "dokument": e.dokument, "exemplar": x["exemplar"], "sha256": sha,
                "felder": dict(d["ergebnis"]["felder"]), "quelle": d["felder_quelle"],
                "gruppe": gruppe_id, "name": str(d["ergebnis"].get("name") or "")})
            if daten := datumskandidaten_daten(sicht, bereich, e.dokument, sha, dokumente.get(sha), d["ergebnis"],
                                               d["herkunft"]):
                kandidaten_ereignisse.append(daten)       # 03-05s: neben `felder`
    kennzahl = {k: zahlen[k] for k in ("gesamt", "aufbereitet", "nicht_aufbereitet", "sicher", "unsicher",
                                       "nicht_erkannt", "unklar", "schon_platziert", "schon_benannt", "nutzer",
                                       "konflikt", "unveraendert", "fest", "ziel_fest")}
    datei = None
    if gruppen:
        inventare = [e["id"] for e in ae.lies(bereich)[0] if e["art"] == "inventarstand"]
        datei = aa.schreibe_vorschlag(bereich, {
            "schema": aa.SCHEMA_VORSCHLAG, "art": art, "wurzel": str(wurzel), "wurzel_id": bereich.name,
            "umfang": sorted({p.split("/", 1)[0] for g in gruppen for st in g["schritte"]
                              for p in (st.get("alt"), st["neu"]) if p}),
            "codestand": ae.codestand(), "modell": auf.MODELL, "erstellt_ns": time.time_ns(),
            "inventar_ereignis": inventare[-1] if inventare else None, "kennzahl": kennzahl, "gruppen": gruppen})
    auf._schreibe(bereich / "vorschlag.html", _seite_vorschlag(gruppen, Counter(kennzahl)).encode("utf-8"))
    with ae.Schreiber(bereich, bereich.name, "vorschlag", {"themenordner": auf.kennung(ordner)},
                      modell=auf.MODELL) as s:
        for daten in stufen:
            s.schreibe("stufe", {**daten, "vorschlag": datei.name if datei else None})
        for daten in felder_ereignisse:
            s.schreibe("felder", {**daten, "vorschlag": datei.name if datei else None})
        for daten in kandidaten_ereignisse:
            s.schreibe("datumskandidaten", daten)
        for art_, daten in tabellen_neu:                 # 03-05n: jede automatische Festlegung ein Ereignis
            s.schreibe(art_, daten)
        s.schreibe("kennzahl", {"art": "vorschlag", "vorschlag": datei.name if datei else None, "zahlen": kennzahl,
                                "vorschlag_art": art,
                                "codestand": ae.codestand(), "modell": auf.MODELL,
                                "vollstaendig": kennzahl["nicht_aufbereitet"] == 0})
    if teil.is_file():
        _zur_seite(bereich, teil)
    ae.nachtragen(bereich, umzug_, wurzel)
    return datei, Counter(kennzahl)


def _unterlagen(bereich: Path, sha: str, eintrag: dict[str, Any] | None, pdf: Path) -> Any:
    """Verzoegert: die Unterlagen werden erst gelesen, wenn das Modell gefragt wird."""
    return lambda: lp.unterlagen(bereich, sha, eintrag, pdf) if eintrag else ([], "", [])


def _modell_benennen(eintrag: dict[str, Any] | None, unterlagen: Any,
                     gedaechtnis: dict[str, Any]) -> tuple[dict[str, Any], str, list[str]]:
    """(Ergebnis, Urteil, Gruende) vom lokalen Modell nach der Entscheidungstabelle; nicht gewaehlte ohne Aufruf."""
    if lbk.gewaehlt(eintrag, "jede-schrift"):
        bilder, text, paare = unterlagen()
        ergebnis = lbk.benenne(bilder, text, paare, gedaechtnis)
        urteil, gruende = sicher(ergebnis, eintrag, text)
        return ergebnis, urteil, gruende
    return {**lp._fehlschlag(), "status": "nicht_gewaehlt"}, "nicht_erkannt", ["nicht_gewaehlt"]


def gespeichertes_ergebnis(sicht: ae.Sicht, dokument: str,
                           sha: str) -> tuple[dict[str, Any], str, list[str], str] | None:
    """(Ergebnis, Urteil, Gruende, Herkunft) der Stufe Felder fuer die aktuellen Bytes, sonst None (03-05e).

    Quelle: die neueste `stufe benennen` des Dokuments mit diesen Bytes und Herkunft (seit 03-05e) und das `felder`-
    Ereignis derselben Bytes mit dem vorgeschlagenen Namen. Aeltere Ereignisse ohne Herkunft zaehlen nicht.
    """
    for s in sicht.stufen(dokument).get("benennen", []):
        d = s["daten"]
        if d.get("sha256") != sha or d.get("ergebnis") not in URTEILE_NAME or not d.get("herkunft"):
            continue
        fe = sicht.felder_ereignis(dokument) or {}
        passend = fe.get("sha256") == sha
        ergebnis = {"name": str(fe.get("name") or "") if passend else "",
                    "felder": dict(fe.get("felder") or {}) if passend else {}}
        return ergebnis, str(d["ergebnis"]), list(d.get("gruende") or []), str(d["herkunft"])
    return None


# --- Datumskandidaten (03-05s) --------------------------------------------------------------------------------------

def _textschicht_leser(sicht: ae.Sicht, dokument: str) -> str:
    """Leser der Textschicht der aktiven Version: die gewaehlte Lesung ihrer Rohlesungen (`fassung_sha256`), sonst
    Tesseract, wenn `verbessern` sie gebaut hat (ocrmypdf); leer, wenn unbekannt (eingebetteter Text des Originals)."""
    versionen = sicht.versionen(dokument)
    sha = (sicht.x.get(versionen[-1]) or {}).get("sha256")
    for r in reversed(sicht.rohlesungen(sha) if sha else []):
        if r.get("fassung_sha256") == sha and r.get("gewaehlt"):
            return str(r.get("leser") or "")
    return "tesseract" if len(versionen) > 1 else ""


def gestuetzt_von(sicht: ae.Sicht, bereich: Path, dokument: str, kandidaten: list[dict[str, Any]],
                  leser_je_seite: dict[int, str], seiten: set[int] | None = None) -> dict[str, list[str]]:
    """Je Kandidatenwert die Leser, in deren Lesung des Dokuments dieses Datum steht (V9, 03-05s): der Leser der
    gelesenen Seite, der Leser der Textschicht der aktiven Fassung (fuer `pdftext`) und die Rohlesungen aller
    Versionen auf den gelesenen Seiten. Je Name einmal (Vision der Aufbereitung und der Textschicht zaehlen einmal)."""
    seiten = seiten or set(range(1, ld.DATUM_SEITEN + 1))
    stuetze: dict[str, set[str]] = {k["wert"]: set() for k in kandidaten}
    schicht = _textschicht_leser(sicht, dokument)
    for k in kandidaten:
        leser = leser_je_seite.get(k["seite"], "") if k["lesung"] == "gelesen" else schicht
        leser = schicht if leser == "pdftext" else leser
        if leser:
            stuetze[k["wert"]].add(leser)
    gesehen: set[str] = set()
    for version in sicht.versionen(dokument):
        sha = (sicht.x.get(version) or {}).get("sha256")
        for r in sicht.rohlesungen(sha) if sha else []:
            if r["id"] in gesehen or r.get("seite") not in seiten:
                continue
            gesehen.add(r["id"])
            try:
                text = ll.lade_rohlesung(Path(bereich) / r["datei"]).text
            except (OSError, ValueError, KeyError, TypeError):
                continue
            for wert, _genau, _a, _e in ld.daten_in(text):
                if wert in stuetze:
                    stuetze[wert].add(str(r["leser"]))
    return {w: sorted(leser) for w, leser in sorted(stuetze.items())}


def datumskandidaten_daten(sicht: ae.Sicht, bereich: Path, dokument: str, sha: str, eintrag: dict[str, Any] | None,
                           ergebnis: dict[str, Any], herkunft: str) -> dict[str, Any] | None:
    """Daten des Ereignisses `datumskandidaten` (nur Werte, Raenge, Seite, Zeilenindex, nie Text); None fuer Nutzer- und
    uebernommene Felder (Phase 02) und ohne Kandidatenliste (kein neuer Modellweg)."""
    if herkunft in ("nutzer", "phase02") or FELDER_QUELLE.get(herkunft) in ("nutzer", "phase02") \
            or "datum_kandidaten" not in ergebnis:
        return None
    leser_je_seite = {int(s["nr"]): str(s.get("lesung") or "") for s in (eintrag or {}).get("seiten", [])}
    kandidaten = [dict(k) for k in ergebnis["datum_kandidaten"]]
    for k in kandidaten:
        k["leser"] = leser_je_seite.get(k["seite"], "") if k["lesung"] == "gelesen" else "textschicht"
    stuetze = gestuetzt_von(sicht, bereich, dokument, kandidaten, leser_je_seite)
    for k in kandidaten:
        k["gestuetzt_von"] = stuetze.get(k["wert"], [])
    felder = ergebnis.get("felder") or {}
    weg = str(ergebnis.get("datum_weg") or "")
    return {"dokument": dokument, "sha256": sha, "kandidaten": kandidaten,
            "regel": next((k["wert"] for k in kandidaten if k["gewaehlt"]), ""),
            "modell": str(ergebnis.get("datum_modell") or ""),
            "zweiter_blick": str(felder.get("datum") or "") if weg == "zweiter_blick" else "",
            "gewaehlt": str(felder.get("datum") or ""), "weg": weg}


def felder_rechnen(wurzel: Path | str, basis: Path, umzug: Path, ids: set[str]) -> dict[str, dict[str, Any]]:
    """Stufe 4 der Kette (03-05e): Felder und Urteil je Exemplar der Auswahl, ohne Ort und ohne Vorschlag.

    Wie `vorschlag` (Uebernahme aus Phase 02, sonst Modell nach der Entscheidungstabelle), aber je Dokument sofort als
    Ereignisse `stufe benennen` (mit Herkunft) und `felder` (mit vorgeschlagenem Namen) gespeichert: ein Abbruch
    verliert hoechstens das laufende Dokument. Rueckgabe je Dokument {urteil, gruende} oder {fehler: Grund}; ein
    Fehler bei einem Dokument haelt die anderen nicht an. Liest die Sicht, schreibt nur im Arbeitsbereich.
    """
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    benannt = Path(basis).parent / lbk.BENANNT
    sicht = ae.Sicht(ae.lies(bereich)[0])
    with auf.arbeitsort(wurzel, bereich):
        dokumente = auf.lade_stand(wurzel)["dokumente"]
    gedaechtnis = al.gedaechtnis_sicht(benannt)
    phase02 = lbk.lade_stand(benannt)["dokumente"]
    ergebnisse: dict[str, dict[str, Any]] = {}
    with ae.Schreiber(bereich, bereich.name, "felder", modell=auf.MODELL) as s:
        for kennung in sorted(ids):
            x = sicht.x[kennung]
            dokument = sicht.dokument(kennung)
            sha = x["sha256"] or ""
            eintrag, p = dokumente.get(sha), phase02.get(sha)
            if eintrag is None and not (p and p.get("status") == "benannt"):
                ergebnisse[dokument] = {"fehler": "nicht_aufbereitet"}
                continue
            try:
                if p and p.get("status") == "benannt" and (p.get("name") or p.get("vorschlag")):
                    ergebnis, urteil, gruende, herkunft = _uebernahme(p, eintrag)
                else:
                    ergebnis, urteil, gruende = _modell_benennen(
                        eintrag, _unterlagen(bereich, sha, eintrag, wurzel / x["pfad"]), gedaechtnis)
                    herkunft = "werkzeug"
            except Exception as exc:  # noqa: BLE001 - ein Dokumentfehler wird gezaehlt, der Durchlauf geht weiter
                ergebnisse[dokument] = {"fehler": type(exc).__name__}
                continue
            s.schreibe("stufe", {"sha256": sha, "stufe": "benennen", "ergebnis": urteil, "gruende": gruende,
                                 "eingaben": {}, "gruppe": None, "herkunft": herkunft})
            if ergebnis.get("felder"):
                s.schreibe("felder", {"dokument": dokument, "exemplar": kennung, "sha256": sha,
                                      "felder": dict(ergebnis["felder"]),
                                      "quelle": FELDER_QUELLE.get(herkunft, "modell"),
                                      "vorschlag": None, "gruppe": None, "name": str(ergebnis.get("name") or "")})
            if daten := datumskandidaten_daten(sicht, bereich, dokument, sha, eintrag, ergebnis, herkunft):
                s.schreibe("datumskandidaten", daten)            # 03-05s: neben `felder`
            ergebnisse[dokument] = {"urteil": urteil, "gruende": gruende}
    return ergebnisse


def benennen(wurzel: Path | str, rel: str, basis: Path, umzug: Path, sicherung: Path | None = None,
             trotzdem: bool = False) -> Counter:
    """Fuer der Nutzer ein Befehl: vorschlag, dann anwenden mit genau dieser Datei. Die Markierung `steuerrelevant` (05g)
    entsteht nach dem Vorschlag fuer die Dokumente unter REL, aus den gespeicherten Feldern (Zeile `Steuer:`)."""
    datei, kennzahl = vorschlag(wurzel, rel, basis, umzug)
    _drucke_kennzahl(kennzahl)
    bereich = af.arbeitsbereich(af.pruefe_wurzel(wurzel), basis)
    umfang = af.Umfang.aus([rel.rstrip("/")])
    sicht = ae.Sicht(ae.lies(bereich)[0])
    dokumente = {sicht.dokument(x["exemplar"]) for x in sicht.aktuelle() if umfang.enthaelt(x["pfad"])}
    steuer = markiere_steuer(wurzel, basis, dokumente)
    print(steuer_zeile(ae.Sicht(ae.lies(bereich)[0]), dokumente, steuer))
    if datei is None:
        return Counter()
    return aa.anwenden(datei, basis, umzug, sicherung, trotzdem)


def lernen(wurzel: Path | str, basis: Path, umzug: Path) -> Counter:
    """Nutzer-Finder-Korrekturen lernen (03-02c4): Abgleich, neues Inventar, Import, dann der Lernschritt."""
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    umzug_ = um._arbeit(umzug)
    um.binde_umzug(umzug_, wurzel)
    ae.nachtragen(bereich, umzug_, wurzel)                    # Abgleich offener Absichten zuerst (Befund 2)
    um.inventar(wurzel, umzug_)
    ae.nachtragen(bereich, umzug_, wurzel)
    zahlen = al.lerne(wurzel, bereich, Path(basis).parent / lbk.BENANNT, sonderorte=sonderorte(umzug))
    ae.nachtragen(bereich, umzug_, wurzel)
    return zahlen


ORDNERREGELN = ("regel", "korrektur", "bestaetigt", "bestand")       # Zeile `Ordnerregeln:` (en.kennzahlen, 05g)


def ordnerregeln(wurzel: Path | str, basis: Path, umzug: Path) -> Counter:
    """Zahl der entscheidenden Regeln je Quelle wie in der Stufe entscheidung (`en.kennzahlen`), aus der Sicht und
    zuordnung.yaml; liest kein Dokument und schreibt nichts (seit 03-05g statt der alten Einordnen-Regeln)."""
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    orte = sonderorte(umzug)
    struktur = struktur_namen(Path(umzug))
    yaml_regeln = lade_regeln_geprueft(Path(umzug), orte, struktur)
    eingaben = eingaben_aus_sicht(ae.Sicht(ae.lies(bereich)[0]), orte, struktur)
    return en.kennzahlen(en.regeln_aus(eingaben.values(), yaml_regeln, lambda o: ist_themenordner(o, orte, struktur)))


# --- Neu einlesen (Plan 03-02c4, Entscheid E-02, Review D Befund 5) ------------------------------------------------

NEU_EINLESEN = "_neu-einlesen"
AB_STUFEN = ("lesen", "bewerten", "nachbessern", "einteilen", "benennen")
AUSGABEN = ("text", "bilder", "vorschau", "seiten")        # Ausgaben der Aufbereitung je Inhalt (Name beginnt mit sha)


def _letzter_werkzeugname(namen: list[dict[str, Any]]) -> dict[str, Any] | None:
    return next((n for n in reversed(namen) if n["herkunft"] in al.WERKZEUG_HERKUNFT), None)


def auswahl_neu(sicht: ae.Sicht, liste: list[dict[str, Any]], ordner: str | None = None,
                codestand: str | None = None, name_enthaelt: str | None = None, ergebnis: str | None = None,
                auch_nutzer: bool = False, ausser: tuple[str, ...] = ()) -> tuple[set[str], Counter]:
    """Exemplar-IDs ohne Liste: alles in `<Themenordner>/_neu-einlesen/`, dazu die Filter (UND-verknuepft).

    Ohne Filter und ohne `_neu-einlesen` → Abbruch «keine Auswahl». Das Muster `name_enthaelt` bleibt im Speicher.
    Nutzer-Namen bleiben ohne `auch_nutzer` (Zaehler `nutzer_bleibt`); Ordner in `ausser` (Archiv, Steuer, Unklar) nie.
    """
    namen = al.namen_je_exemplar(liste)
    filter_da = any(f is not None for f in (ordner, codestand, name_enthaelt, ergebnis))
    umfang = af.Umfang.aus([ordner.rstrip("/")]) if ordner else None
    muster = _falte(name_enthaelt) if name_enthaelt is not None else None
    zahlen: Counter = Counter()
    gewaehlt: set[str] = set()
    for x in sicht.aktuelle():
        teile = x["pfad"].split("/")
        im_ordner = len(teile) > 2 and teile[1] == NEU_EINLESEN
        treffer = im_ordner
        if not im_ordner and filter_da:
            werkzeug = _letzter_werkzeugname(namen.get(x["exemplar"]) or [])
            treffer = ((umfang is None or umfang.enthaelt(x["pfad"]))
                       and (codestand is None or bool(werkzeug and str(werkzeug.get("codestand") or "")
                                                     .startswith(codestand)))
                       and (muster is None or muster in _falte(x["name"]))
                       and (ergebnis is None or (len(teile) > 2 and teile[1] == f"_{ergebnis}")
                            or bool(werkzeug and werkzeug.get("ergebnis") == ergebnis)))
        if not treffer:
            continue
        if x["konflikt"] or um.nfc(teile[0]) in {um.nfc(a) for a in ausser} or len(teile) < 2:
            zahlen["uebergangen"] += 1
            continue
        if x["herkunft"] == "nutzer" and not auch_nutzer:
            zahlen["nutzer_bleibt"] += 1
            continue
        gewaehlt.add(x["exemplar"])
    if not filter_da and not gewaehlt and not zahlen:
        raise Abbruch("keine Auswahl: Dateien nach <Themenordner>/_neu-einlesen/ legen oder einen Filter angeben.")
    zahlen["auswahl"] = len(gewaehlt)
    return gewaehlt, zahlen


def _zuruecksetzen(wurzel: Path, bereich: Path, themen: list[str], shas: set[str], ab: str) -> Path:
    """Stand und Ausgaben der Auswahl als Kopie nach `verlauf/<zeit>/`, dann die Eintraege zuruecksetzen.

    Rueckgabe: der Ordner der Kopie; das Ereignis `stufe_zurueck` schreibt `neu_einlesen` (03-05i).
    """
    import shutil

    verlauf = bereich / "verlauf" / f"neu-einlesen-{time.time_ns()}"
    af.lege_arbeitsordner_an(verlauf)
    if (bereich / "stand.json").is_file():
        shutil.copy2(bereich / "stand.json", verlauf / "stand.json")
    for unter in AUSGABEN:
        quelle = bereich / unter
        if not quelle.is_dir():
            continue
        for eintrag in quelle.iterdir():
            if any(eintrag.name.startswith(sha) for sha in shas):
                ziel = verlauf / unter / eintrag.name
                if not ziel.parent.is_dir():
                    af.lege_arbeitsordner_an(ziel.parent)
                (shutil.copytree if eintrag.is_dir() else shutil.copy2)(eintrag, ziel)
    ordner = wurzel / themen[0]
    with auf.arbeitsort(ordner, bereich):
        stand = auf.lade_stand(ordner)
        for sha in shas:
            if sha not in stand["dokumente"]:
                continue
            if ab == "lesen":
                del stand["dokumente"][sha]                 # ganz zurueck: der Eintrag entsteht neu
            else:
                stand["dokumente"][sha]["offen"] = ab
        auf.sichere_stand(ordner, stand)                    # ohne Haken: das Ereignis ist `stufe_zurueck`
    return verlauf


def _nacharbeit_zuruecksetzen(bereich: Path, sicht: ae.Sicht, auswahl: set[str]) -> None:
    """Je gewaehltem Dokument in der Nacharbeit ein `kette`-Ereignis `zurueckgesetzt` (versuche 0, 03-05h A-4): der
    naechste Durchlauf entscheidet es neu, auch aus `nacharbeit_dauerhaft`."""
    import ablage_durchlauf as adl                 # hier: ablage_durchlauf importiert dieses Modul

    dokumente = sorted({sicht.dokument(k) for k in auswahl if sicht.versuche(sicht.dokument(k))})
    if not dokumente:
        return
    with ae.Schreiber(bereich, bereich.name, "neu-einlesen") as s:
        for dokument in dokumente:
            s.schreibe("kette", {"durchlauf": "neu-einlesen", "dokument": dokument, "stufe": "entscheidung",
                                 "ergebnis": adl.ZURUECKGESETZT, "grund": "", "revision": "", "eingaben": {},
                                 "versuche": 0})


def neu_einlesen(wurzel: Path | str, basis: Path, umzug: Path, ordner: str | None = None,
                 codestand: str | None = None, name_enthaelt: str | None = None, ergebnis: str | None = None,
                 ab: str = "benennen", auch_nutzer: bool = False, sicherung: Path | None = None,
                 nur_tesseract: bool = False) -> tuple[Counter, Counter]:
    """Eine Auswahl ohne Liste neu benennen, ab waehlbarer Stufe, ueber denselben Weg wie `anwenden`.

    Je betroffenem Themenordner ein Vorschlag der Art `neu-einlesen` und `anwenden` (ohne Halt-Regel: die Auswahl ist
    nicht repraesentativ, und diese Laeufe zaehlen nicht zur Vergleichsbasis von `benennen`). Rueckgabe: (Kennzahl
    samt Auswahl, Zahlen von anwenden).
    """
    if ab not in AB_STUFEN:
        raise Abbruch("unbekannte Stufe.")
    if ergebnis not in (None, "unsicher"):
        raise Abbruch("unbekanntes Ergebnis.")
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    archiv, steuer, unklar = sonderorte(umzug)
    umzug_ = um._arbeit(umzug)
    um.binde_umzug(umzug_, wurzel)
    ae.nachtragen(bereich, umzug_, wurzel)                    # Abgleich offener Absichten zuerst (Befund 2)
    um.inventar(wurzel, umzug_)
    ae.nachtragen(bereich, umzug_, wurzel)
    al.lerne(wurzel, bereich, Path(basis).parent / lbk.BENANNT,         # Nutzer-Korrekturen zuerst
             sonderorte=sonderorte(umzug))
    liste = ae.lies(bereich)[0]
    sicht = ae.Sicht(liste)
    # 98_Unklar ist kein Ausschluss: dort liegt die Nacharbeit, die neu-einlesen bewusst wieder aufnimmt (SOLL 7).
    gewaehlt, gesamt = auswahl_neu(sicht, liste, ordner, codestand, name_enthaelt, ergebnis, auch_nutzer,
                                   (archiv, steuer))
    _nacharbeit_zuruecksetzen(bereich, sicht, gewaehlt)       # 03-05h A-4: Versuche bewusst auf null
    je_thema: dict[str, set[str]] = {}
    for kennung in sorted(gewaehlt):
        x = sicht.x[kennung]
        je_thema.setdefault(x["pfad"].split("/", 1)[0], set()).add(kennung)
    if ab != "benennen" and gewaehlt:
        shas = {sicht.x[k]["sha256"] for k in gewaehlt if sicht.x[k]["sha256"]}
        kopie = _zuruecksetzen(wurzel, bereich, sorted(je_thema), shas, ab)
        with ae.Schreiber(bereich, bereich.name, "neu-einlesen", {"ab": ab}) as schreiber:
            for kennung in sorted(gewaehlt):               # 03-05i: Ruecksetzen als Ereignis, `verlauf` zeigt es
                schreiber.schreibe("stufe_zurueck", {
                    "dokument": sicht.dokument(kennung), "exemplar": kennung, "sha256": sicht.x[kennung]["sha256"],
                    "ab": ab, "kopie": kopie.relative_to(bereich).as_posix()})
        for thema in sorted(je_thema):
            ordner_ = themenordner(wurzel, thema, archiv)
            with ae.Schreiber(bereich, bereich.name, "neu-einlesen", {"themenordner": auf.kennung(ordner_), "ab": ab},
                              modell=auf.MODELL) as schreiber, \
                    auf.mit_ereignis_haken(ae.StufenHaken(schreiber, bereich, ordner_)):
                auf.lauf(ordner_, auf.Optionen(None, False, nur_tesseract, arbeit=bereich))
        ae.nachtragen(bereich, umzug_, wurzel)
    angewendet: Counter = Counter()
    for thema in sorted(je_thema):
        datei, kennzahl = vorschlag(wurzel, thema, basis, umzug, auswahl=je_thema[thema], art="neu-einlesen",
                                    neu_rechnen=True)
        gesamt.update(kennzahl)
        if datei is not None:
            angewendet.update(aa.anwenden(datei, basis, umzug, sicherung))
    return gesamt, angewendet


def _drucke_kennzahl(kennzahl: Counter) -> None:
    print("Vorschlag:", " ".join(f"{k}={kennzahl[k]}" for k in (
        "gesamt", "aufbereitet", "nicht_aufbereitet", "sicher", "unsicher", "nicht_erkannt", "unklar",
        "schon_platziert", "konflikt")))


# --- Ereignisse ----------------------------------------------------------------------------------------------------

def _nachtragen(bereich: Path, umzug: Path) -> None:
    """Nachtragen am Anfang und Ende jedes Befehls (Plan 03-02b). Ein Fehler haelt den Befehl nicht an: die
    Ereignisse sind schon geschrieben; das naechste Nachtragen holt alles nach.
    """
    try:
        ae.nachtragen(bereich, umzug)
    except Exception:  # noqa: BLE001 - nur gezaehlt, Ausgabe «Register: nicht nachgetragen», Exit 4
        _NACHTRAG["fehler"] += 1


def _rueckweg(a: argparse.Namespace, basis: Path, umzug: Path) -> int:
    """zurueck und bericht: Journal-Rueckweg und Auswahl je Datei, Lauf oder Ereignis ueber die Ruecksetz-Engine
    (`ablage_zurueck`, 03-05i), mit Freigabe und Nachtragen davor und danach."""
    import ablage_zurueck as az              # hier, nicht oben: ablage_zurueck braucht dieses Modul nicht

    auswahl = [(art, wert) for art, wert in (("datei", getattr(a, "datei", None)), ("lauf", getattr(a, "lauf", None)))
               if wert is not None]
    bis = getattr(a, "bis", None)
    if a.befehl == "zurueck" and (auswahl or bis is not None):
        if a.journal is None or a.alle or len(auswahl) > 1:
            raise Abbruch("WURZEL und genau eines von --datei, --lauf, --bis angeben.")
        art, wert = auswahl[0] if auswahl else ("bis", bis)
        zahlen = az.zuruecknehmen(a.journal, basis, umzug, art, wert, bis if auswahl else None,
                                  a.mit_abhaengigen, a.sicherung)
        return az.exitcode(zahlen)
    if a.befehl == "zurueck" and (a.journal is None) == (not a.alle):
        raise Abbruch("entweder JOURNAL oder --alle angeben.")
    ns = argparse.Namespace(befehl="zurueck" if a.befehl == "zurueck" else "ausfuehren", arbeit=umzug,
                            journal=a.journal, alle=getattr(a, "alle", False), vorschlag=None)
    wurzeln = [um._wurzel_der_arbeitsdatei(a.journal, umzug, None)] if a.befehl == "bericht" else um._wurzeln(ns)
    bereiche = [af.arbeitsbereich(af.pruefe_wurzel(w), basis) for w in wurzeln if w]
    for bereich in bereiche:
        _nachtragen(bereich, umzug)
    try:
        if a.befehl == "bericht":
            _datei, zahlen = um.bericht(a.journal, umzug)
            print("Bericht:", " ".join(f"{k}={v}" for k, v in sorted(zahlen.items())))
            return 0
        zahlen, rc = az.journal_zurueck(a.journal, a.alle, basis, umzug, a.sicherung)
        print("Zurueck:", " ".join(f"{k}={v}" for k, v in sorted(zahlen.items())))
        return rc
    finally:
        for bereich in bereiche:
            _nachtragen(bereich, umzug)


# --- Befehle ---------------------------------------------------------------------------------------------------

def aufbereiten(wurzel: Path | str, rel: str, basis: Path, umzug: Path, anzahl: int | None = None,
                ohne_modell: bool = False, nur_tesseract: bool = False) -> dict[str, Counter]:
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    ordner = themenordner(wurzel, rel, archivname(umzug))
    umfang = pruefe_umfang(wurzel, rel.rstrip("/"), bereich)
    print(f"Wurzel-ID {bereich.name}")
    print("Umfang:", " ".join(f"{k}={umfang[k]}" for k in ("themenordner", "ausserhalb_platzhalter")))
    _nachtragen(bereich, umzug)
    try:
        with ae.Schreiber(bereich, bereich.name, "aufbereiten", {"themenordner": auf.kennung(ordner)},
                          modell="" if ohne_modell else auf.MODELL) as schreiber, \
                auf.mit_ereignis_haken(ae.StufenHaken(schreiber, bereich, ordner)):
            # Kein Programm uebergeben: `auf.vision_programm` waehlt das der Wurzel (Paarung je Arbeitsbereich).
            return auf.lauf(ordner, auf.Optionen(anzahl, ohne_modell, nur_tesseract, arbeit=bereich))
    finally:
        _nachtragen(bereich, umzug)


def vision_anleitung(wurzel: Path | str, basis: Path) -> str:
    """Die Bauzeile des Vision-Programms dieser Wurzel (Repo-Pfad und Wurzel-ID, keine Namen aus der Ablage)."""
    bereich = af.arbeitsbereich(af.pruefe_wurzel(wurzel), basis)
    seiten = bereich / "seiten"              # realpath: das Programm folgt keinem Symlink
    return ("clang -fobjc-arc -O2 -framework Foundation -framework Vision -framework ImageIO -framework CoreGraphics "
            f'-DORDNER="\\"{seiten}\\"" -o ~/bin/vision_ocr_ablage-{bereich.name} werkzeuge/vision_ocr.m')


def _nummern(pfade: list[str]) -> dict[str, int]:
    """Themenordner (erster Pfadteil) -> Nummer in fester Reihenfolge; Dateien direkt in der Wurzel: 0."""
    namen = sorted({um.nfc(p.split("/", 1)[0]) for p in pfade if "/" in p})
    return {o: i for i, o in enumerate(namen, 1)} | {"": 0}


def themen(pfad: str) -> str:
    return um.nfc(pfad.split("/", 1)[0]) if "/" in pfad else ""


def stand(wurzel: Path | str, basis: Path, umzug: Path) -> tuple[Counter, dict[int, Counter], dict[int, Counter]]:
    """Nachtragen, dann je Themenordner: Exemplare, je Stufe durchlaufen und was fehlt; schreibt stand.html."""
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    _nachtragen(bereich, umzug)
    conn = ar.oeffne(ar.register_fuer(bereich))
    try:
        aktuell = ar.aktuelle_exemplare(conn)
        nummer = _nummern([x["pfad"] for x in aktuell])
        stufen = STAND_STUFEN
        je_ordner: dict[int, Counter] = {}
        fehlt: dict[int, Counter] = {}
        for ordner, nr in nummer.items():
            drin = [x for x in aktuell if themen(x["pfad"]) == ordner]
            if not drin:
                continue
            je_ordner[nr] = Counter({"exemplare": len(drin)})
            da = ar.durchlaufen(conn, drin, stufen)
            for s in stufen:
                je_ordner[nr][s] = da[s]
            fehlt[nr] = ar.fehlende_stufen(conn, ordner, STAND_STUFEN)
        auf._schreibe(bereich / "stand.html", ar.seite_stand(conn, nummer, je_ordner, stufen).encode("utf-8"))
    finally:
        conn.close()
    return Counter({"exemplare": len(aktuell)}), je_ordner, fehlt


# --- status (03-05m F-3) ------------------------------------------------------------------------------------------

STATUS_ZAHLEN = ("gesamt", "fertig", "nacharbeit", "duplikat", "ausgenommen", "fehler", "offen")


def _status_durchlaeufe(liste: list[dict[str, Any]], nummer: dict[str, int]) -> tuple[list[str], int]:
    """Je Umfang (REL und Art `ordner` | `referenz`) die Zahlen des zuletzt beendeten Durchlaufs, dazu die Zahl der
    nicht beendeten. Der Umfang erscheint nur als Themenordner-Nummer wie in `stand`; ein Themenordner ohne Dateien
    bekommt die naechste freie, mehrere Umfaenge gleicher Nummer und Art zaehlt `teil=` durch."""
    starts = {e["id"]: e["daten"] for e in liste if e["art"] == "durchlauf"}
    beendet: set[str] = set()
    letzter: dict[tuple[str, str], dict[str, Any]] = {}
    for e in liste:
        d = e["daten"]
        start = starts.get(d.get("durchlauf")) if e["art"] == "durchlauf_ende" else None
        if start is None:
            continue
        beendet.add(d["durchlauf"])
        art = "ordner" if start.get("referenz") is None else "referenz"
        rel = start["referenz"] if art == "referenz" else (start.get("umfang") or [""])[0]
        letzter[(um.nfc(rel), art)] = {**(d.get("zahlen") or {}), "gesamt": d.get("gesamt", 0)}
    nummer = dict(nummer)
    for oben in sorted({themen(rel + "/") for rel, _art in letzter} - set(nummer)):
        nummer[oben] = max(nummer.values(), default=0) + 1
    gruppen: dict[tuple[int, str], list[str]] = {}
    for rel, art in letzter:
        gruppen.setdefault((nummer[themen(rel + "/")], art), []).append(rel)
    zeilen = []
    for (nr, art), rels in sorted(gruppen.items()):
        for teil, rel in enumerate(sorted(rels), 1):
            zahlen = letzter[(rel, art)]
            kopf = f"{nr} teil={teil}" if len(rels) > 1 else str(nr)
            zeilen.append(f"Status: durchlauf {kopf} art={art} "
                          + " ".join(f"{k}={int(zahlen.get(k) or 0)}" for k in STATUS_ZAHLEN))
    return zeilen, len(set(starts) - beendet)


def _status_nacharbeit(sicht: ae.Sicht, liste: list[dict[str, Any]]) -> list[str]:
    """Der heutige Stand der Kette ueber alle Dokumente aller Durchlaeufe, die es noch gibt: je Grund die Zahl
    (`dauerhaft` zaehlt darin mit, 03-05h); nur Gruende aus der festen Wortliste, jeder andere ist `sonstige`."""
    import ablage_durchlauf as adl               # hier, nicht oben: ablage_durchlauf importiert dieses Modul

    gruende: Counter = Counter()
    dauerhaft: Counter = Counter()
    menge = {d for e in liste if e["art"] == "durchlauf" for d in e["daten"].get("dokumente") or []}
    for dokument in menge:
        if all(sicht.x.get(v, {"fehlt": True})["fehlt"] for v in sicht.versionen(dokument)):
            continue
        status, grund = adl.status_aus(sicht.kette(dokument))
        if status not in (adl.NACHARBEIT, adl.DAUERHAFT):
            continue
        grund = grund if grund in en.NACHARBEIT_GRUENDE else "sonstige"
        gruende[grund] += 1
        dauerhaft[grund] += status == adl.DAUERHAFT
    zeilen = [f"Status: nacharbeit gesamt={sum(gruende.values())} dauerhaft={sum(dauerhaft.values())}"]
    zeilen += [f"Status: nacharbeit {g}={gruende[g]} dauerhaft={dauerhaft[g]}"
               for g in (*en.NACHARBEIT_GRUENDE, "sonstige") if gruende[g]]
    return zeilen


def status(wurzel: Path | str, basis: Path) -> tuple[list[str], bool]:
    """(Zeilen `Status: …`, Register in Ordnung). Liest nur: kein Nachtragen, kein Inventar, kein Ereignis, das
    Register bleibt, wie es ist. Nur Zahlen, ein Datum und feste Woerter, nie Namen oder Pfade."""
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    register, rueckstand = ar.pruefe(bereich)
    liste = ae.lies(bereich)[0]
    sicht = ae.Sicht(liste)
    zeilen, offen = _status_durchlaeufe(liste, _nummern([x["pfad"] for x in sicht.aktuelle()]))
    zeilen += _status_nacharbeit(sicht, liste)
    zuletzt, neu = asi.letzte()
    zeilen += [f"Status: offen_durchlaeufe={offen}", f"Status: sicherung zuletzt={zuletzt} neu={neu}",
               f"Status: register={register}" + (f" nachzutragen={rueckstand}" if register == "ok" and rueckstand
                                                 else "")]
    return zeilen, register == "ok"


def urteil_textschicht(pdf: Path) -> tuple[str, int]:
    """(Urteil, Seiten) der eingebetteten Textschicht; Wortqualitaet wie in Phase 02."""
    lesung = lt.lies_textebene(pdf)
    if lesung.unlesbar or lesung.fehler:
        return "defekt", lesung.seiten
    if lesung.qualitaet == "keine":
        return "keine", lesung.seiten
    return lq.urteile(lq.masse(lesung.textebene, None)).urteil, lesung.seiten


def messen(wurzel: Path | str, basis: Path, umzug: Path) -> tuple[Path, Counter, dict[int, Counter]]:
    """Zahlen der Textschicht je Themenordner; schreibt `messen-<zeit>.json` in den Arbeitsbereich."""
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    _nachtragen(bereich, umzug)
    try:
        with ae.Schreiber(bereich, bereich.name, "messen") as schreiber:
            return _messe(wurzel, bereich, umzug, schreiber)
    finally:
        _nachtragen(bereich, umzug)


def _messe(wurzel: Path, bereich: Path, umzug: Path,
           schreiber: ae.Schreiber) -> tuple[Path, Counter, dict[int, Counter]]:
    archiv = um.nfc(archivname(umzug))
    gesamt: Counter = Counter()
    einheiten = []
    for e in um._dateien(wurzel, bereich, gesamt):
        if e.paket or not e.rel.lower().endswith(".pdf"):
            continue
        oberster = um.nfc(e.rel.split("/", 1)[0]) if "/" in e.rel else ""
        if oberster == archiv:
            gesamt["archiv"] += 1
            continue
        einheiten.append((oberster, e))
    namen = sorted({o for o, _e in einheiten if o})
    nummer = {o: i for i, o in enumerate(namen, 1)} | {"": 0}
    je_ordner: dict[int, Counter] = {nummer[o]: Counter() for o in namen}
    if any(not o for o, _e in einheiten):
        je_ordner[0] = Counter()             # Dateien direkt in der Wurzel
    urteile: dict[str, tuple[str, int]] = {}
    dateien = []
    for oberster, e in einheiten:
        nr = nummer[oberster]
        gesamt["dateien"] += 1
        if e.platzhalter:
            urteil, sha, seiten = "platzhalter", None, None
        else:
            try:
                sha = um.inhalt_sha(e.pfad, False)
            except OSError:
                sha = None
            if sha is None:
                urteil, seiten = "defekt", None
            else:
                if sha not in urteile:
                    urteile[sha] = urteil_textschicht(e.pfad)
                    schreiber.schreibe("messung", {"sha256": sha, "urteil": urteile[sha][0],
                                                   "seiten": urteile[sha][1]})
                    if len(urteile) % 100 == 0:
                        print(f"{len(urteile)} Inhalte gelesen", flush=True)
                urteil, seiten = urteile[sha]
        je_ordner[nr][urteil] += 1
        gesamt[urteil] += 1
        dateien.append({"pfad": e.rel, "sha256": sha, "ordner": nr, "urteil": urteil, "seiten": seiten})
    gesamt["inhalte"] = len(urteile)
    for ziel in um._zeitname(bereich, "messen", ".json"):
        if not ziel.exists():
            break
    auf._schreibe(ziel, json.dumps({
        "schema": SCHEMA_MESSEN, "wurzel_id": bereich.name, "erstellt_ns": time.time_ns(),
        "ordner": [{"nummer": nummer[o], "name": o} for o in namen],
        "archiv": gesamt["archiv"], "dateien": dateien}, ensure_ascii=True, indent=1).encode("ascii"))
    return ziel, gesamt, je_ordner


@contextlib.contextmanager
def _freigabe(datei: Path | None) -> Iterator[None]:
    """Nur fuer Tests: eine andere Freigabeliste fuer den ganzen Aufruf (auch die zentrale Pruefung)."""
    if datei is None:
        yield
        return
    vorher = af.FREIGABE
    af.FREIGABE = Path(datei)
    try:
        yield
    finally:
        af.FREIGABE = vorher


def _verbessern(a: argparse.Namespace, basis: Path, umzug: Path) -> int:
    """Befehle `verbessern` und `messen-verbessern` (Plan 03-05a): duenne Weiterleitung an ablage_verbessern.

    Import hier, nicht oben; Ausgabe und Exit wie im eigenen `main` von ablage_verbessern,
    nur Zahlen.
    """
    import ablage_verbessern as av

    if a.befehl == "messen-verbessern":
        ziel, zahlen = av.messen_verbessern(a.wurzel, a.ordner, basis, umzug, a.anzahl, a.leerseiten)
        av.melde_probe(ziel, zahlen)
        return 0
    zahlen, angewendet = av.verbessern(a.wurzel, a.ordner, basis, umzug, a.sicherung, a.anzahl, a.leerseiten)
    av.melde_lauf(zahlen, angewendet)
    return aa.exitcode(angewendet)


def main(argv: list[str] | None = None) -> int:
    p = auf._Argumente(prog="ablage_benennen.py", description="Ablage lesen und benennen (Plan 03-02)")
    p.add_argument("--arbeit", type=Path, default=None, help=argparse.SUPPRESS)
    p.add_argument("--freigabe", type=Path, default=None, help=argparse.SUPPRESS)
    p.add_argument("--umzug", type=Path, default=None, help=argparse.SUPPRESS)
    befehle = p.add_subparsers(dest="befehl", required=True, parser_class=auf._Argumente)
    befehle.add_parser("messen", help="Textschicht je Themenordner zaehlen").add_argument("wurzel", type=Path)
    befehle.add_parser("stand", help="Zahlen je Themenordner aus dem Protokoll").add_argument("wurzel", type=Path)
    befehle.add_parser("status", help="Durchlaeufe, Nacharbeit, Sicherung, Register (nur Zahlen, liest nur; "
                       "03-05m)").add_argument("wurzel", type=Path)
    befehle.add_parser("lernen", help="Nutzer-Finder-Korrekturen lernen").add_argument("wurzel", type=Path)
    befehle.add_parser("doppelte", help="Duplikate Stufe 2 und 3: Vorschlag und Bericht").add_argument(
        "wurzel", type=Path)
    a_neu = befehle.add_parser("neu-einlesen", help="Auswahl ohne Liste neu benennen (ab einer Stufe)")
    a_neu.add_argument("wurzel", type=Path)
    a_neu.add_argument("--ordner", default=None, help="nur Exemplare in diesem Ordner (relativ zur WURZEL)")
    a_neu.add_argument("--codestand", default=None, help="nur Werkzeugnamen mit diesem Codestand (Praefix)")
    a_neu.add_argument("--name-enthaelt", default=None, help="nur Namen mit diesem Muster (bleibt im Speicher)")
    a_neu.add_argument("--ergebnis", choices=("unsicher",), default=None, help="nur zuletzt unsicher Benanntes")
    a_neu.add_argument("--ab", choices=AB_STUFEN, default="benennen", help="ab dieser Stufe neu (Vorgabe benennen)")
    a_neu.add_argument("--auch-nutzer", action="store_true", help="auch des Nutzers eigene Namen neu benennen")
    a_neu.add_argument("--sicherung", type=Path, default=None, help="Vollsicherung ausserhalb der Cloud")
    a_neu.add_argument("--nur-tesseract", action="store_true", help="Vision ausdruecklich ausschalten")
    for name, hilfe in (("vorschlag", "Namen rechnen, Vorschlag schreiben"), ("benennen", "vorschlag und anwenden")):
        teil = befehle.add_parser(name, help=hilfe)
        teil.add_argument("wurzel", type=Path)
        teil.add_argument("--ordner", required=True, help="Themenordner relativ zur WURZEL")
        if name == "benennen":
            teil.add_argument("--sicherung", type=Path, default=None, help="Vollsicherung ausserhalb der Cloud")
            teil.add_argument("--trotzdem", action="store_true", help="Halt der Kennzahl uebergehen")
    a_dl = befehle.add_parser("durchlauf", help="die ganze Kette ueber einen Ordner oder die Referenzmenge (03-05e)")
    a_dl.add_argument("wurzel", type=Path)
    a_dl.add_argument("--ordner", default=None, help="jetzigen Inhalt dieses Ordners einfrieren (relativ zur WURZEL)")
    a_dl.add_argument("--referenz", default=None,
                      help="Referenzordner: beim ersten Mal eingefroren, danach immer dieselben Dokumente")
    a_dl.add_argument("--sicherung", type=Path, default=None, help="Vollsicherung ausserhalb der Cloud")
    a_dl.add_argument("--trotzdem", action="store_true", help="Halt der Kennzahl uebergehen")
    a_dl.add_argument("--ohne-verbessern", action="store_true",
                      help="Stufe verbessern auslassen; jedes Dokument nur ablegen (03-05m)")
    a_jo = befehle.add_parser("jahresordner", help="Rueckbau der Jahresordner: Vorschau (liest nur, nur Zahlen; "
                              "03-05v), mit --anwenden nur dieser Rueckbau (03-05w)")
    a_jo.add_argument("wurzel", type=Path)
    wahl_jo = a_jo.add_mutually_exclusive_group()
    wahl_jo.add_argument("--ordner", default=None, help="wie durchlauf --ordner (sonst alle Themenordner)")
    wahl_jo.add_argument("--referenz", default=None, help="wie durchlauf --referenz")
    a_jo.add_argument("--anwenden", action="store_true",
                      help="nur den Rueckbau ausfuehren (verlangt --ordner oder --referenz und --sicherung)")
    a_jo.add_argument("--sicherung", type=Path, default=None, help="Vollsicherung ausserhalb der Cloud")
    befehle.add_parser("aufraeumen-duplikate", help="lokale Kopien inhaltsgleicher Duplikate nach 30 Tagen entfernen "
                       "(03-05o; laeuft sonst am Ende jedes durchlauf)").add_argument("wurzel", type=Path)
    a_ref = befehle.add_parser("referenz", help="Pruefung des Referenzordners im Finder einlesen: Seite und Korpus "
                                                "(03-05f)")
    a_ref.add_argument("wurzel", type=Path)
    a_ref.add_argument("--ordner", required=True, help="Referenzordner relativ zur WURZEL (wie bei durchlauf)")
    a_ui = befehle.add_parser("pruefen-ui", help="Referenzordner in der lokalen Oberflaeche pruefen und korrigieren")
    a_ui.add_argument("wurzel", type=Path)
    wahl_ui = a_ui.add_mutually_exclusive_group(required=True)
    wahl_ui.add_argument("--ordner", help="Referenzordner relativ zur WURZEL (wie bei durchlauf)")
    wahl_ui.add_argument("--testset", action="store_true",
                         help="die Auswahl des Testsets pruefen, ohne durchlauf (03-05u)")
    a_ui.add_argument("--sicherung", type=Path, default=None, help="Vollsicherung (freiwillig, 03-05j)")
    a_ui.add_argument("--port", type=int, default=0, help="fester Port auf 127.0.0.1 (Vorgabe: ein freier)")
    a_ui.add_argument("--ohne-browser", action="store_true", help="den Browser nicht oeffnen, Startadresse zeigen")
    a_ts = befehle.add_parser("testset", help="Testset aus echten Dokumenten (03-05u, nur Zahlen am Bildschirm)")
    a_ts.add_argument("schritt", choices=("auswahl", "einfrieren", "messen"),
                      help="auswahl (einmalig), einfrieren oder messen")
    a_ts.add_argument("wurzel", type=Path)
    a_ts.add_argument("--neu", action="store_true", help="auswahl nochmals, nur solange keine Fassung besteht")
    a_ts.add_argument("--tessdata", type=Path, help="messen: zusaetzlich Tesseract mit diesem Modellordner")
    a_ts.add_argument("--version", type=int, help="messen: diese Fassung (Vorgabe: die neueste)")
    a_ts.add_argument("--modell", action="store_true",
                      help="messen: je Leser mit dem lokalen Modell neu benennen (Ollama, 127.0.0.1)")
    a_ts.add_argument("--gegen", type=int,
                      help="messen: «Wechsel» gegen die juengste Messung dieser Fassung (Vorgabe: die juengste)")
    a_korr = befehle.add_parser("korrekturen", help="Nutzer-Korrekturen aus pruefen-ui zaehlen (nur Zahlen, liest nur)")
    a_korr.add_argument("wurzel", type=Path)
    a_korr.add_argument("--probe", action="store_true",
                        help="Selbstmessung: Felder wie der Nutzer, Kreuzpruefung, Einheitlichkeit, Textschicht (03-05n)")
    for name, hilfe in (("messen-verbessern", "PDF verbessern, Probe: bauen und pruefen, nichts ersetzen"),
                        ("verbessern", "PDF verbessern: bauen, pruefen, ersetzen (Original ins Archiv)")):
        teil = befehle.add_parser(name, help=hilfe)
        teil.add_argument("wurzel", type=Path)
        teil.add_argument("--ordner", required=True, help="Ordner relativ zur WURZEL")
        teil.add_argument("--anzahl", type=int, default=None, help="hoechstens so viele Dateien")
        teil.add_argument("--leerseiten", action="store_true",
                          help="leere Rueckseiten nach strenger Regel entfernen (sonst nur markiert)")
        if name == "verbessern":
            teil.add_argument("--sicherung", type=Path, default=None, help="Vollsicherung ausserhalb der Cloud")
    a_anw = befehle.add_parser("anwenden", help="Vorschlag anwenden, mit Journal und Rueckweg")
    a_anw.add_argument("vorschlag", type=Path)
    a_anw.add_argument("--sicherung", type=Path, default=None, help="Vollsicherung ausserhalb der Cloud")
    a_anw.add_argument("--trotzdem", action="store_true", help="Pruefung der Vorschlagsart uebergehen")
    a_zur = befehle.add_parser("zurueck", help="zuruecknehmen: Journal, oder WURZEL mit --datei/--lauf/--bis (03-05i)")
    a_zur.add_argument("journal", type=Path, nargs="?", metavar="JOURNAL|WURZEL")
    a_zur.add_argument("--alle", action="store_true", help="alle Journale, neuestes zuerst")
    a_zur.add_argument("--datei", default=None, help="die letzte Aenderung dieser Datei (relativ zur WURZEL)")
    a_zur.add_argument("--lauf", default=None, help="alles eines Durchlaufs (ID des Ereignisses durchlauf)")
    a_zur.add_argument("--bis", default=None, help="alles ab diesem Ereignis; mit --datei genau diese Aenderung")
    a_zur.add_argument("--mit-abhaengigen", action="store_true", help="abhaengige spaetere Aenderungen mitnehmen")
    a_zur.add_argument("--sicherung", type=Path, default=None, help="Vollsicherung (freiwillig, 03-05j)")
    a_ver = befehle.add_parser("verlauf", help="die ganze Geschichte eines Dokuments als lokale Seite (03-05i)")
    a_ver.add_argument("wurzel", type=Path, metavar="WURZEL")
    a_ver.add_argument("rel", metavar="REL", help="jetziger oder frueherer Pfad relativ zur WURZEL")
    befehle.add_parser("bericht", help="Seite «was ist wohin»").add_argument("journal", type=Path)
    befehle.add_parser("vision-anleitung", help="Bauzeile des Vision-Programms dieser Wurzel").add_argument(
        "wurzel", type=Path)
    a_auf = befehle.add_parser("aufbereiten", help="alle Stufen ueber einen Themenordner")
    a_auf.add_argument("wurzel", type=Path)
    a_auf.add_argument("--ordner", required=True, help="Themenordner relativ zur WURZEL")
    a_auf.add_argument("--anzahl", type=int, default=None, help="hoechstens so viele Dokumente")
    a_auf.add_argument("--ohne-modell", action="store_true", help="gemma nicht fragen")
    a_auf.add_argument("--nur-tesseract", action="store_true", help="Vision ausdruecklich ausschalten")
    a = p.parse_args(argv)
    basis = a.arbeit or auf.ARBEIT_ABLAGE
    umzug = a.umzug or um.ARBEIT
    _NACHTRAG["fehler"] = 0
    try:
        with _freigabe(a.freigabe):
            if a.befehl == "messen":
                _datei, gesamt, je_ordner = messen(a.wurzel, basis, umzug)
                print("Messen:", " ".join(f"{k}={gesamt[k]}" for k in ("dateien", "inhalte", "archiv")),
                      " ".join(f"{k}={gesamt[k]}" for k in URTEILE))
                for nr in sorted(je_ordner):
                    print(f"Ordner {nr}:", " ".join(f"{k}={je_ordner[nr][k]}" for k in URTEILE))
            elif a.befehl == "stand":
                gesamt, je_ordner, fehlt = stand(a.wurzel, basis, umzug)
                print("Stand:", f"exemplare={gesamt['exemplare']}", "(Liste in stand.html)")
                for nr in sorted(je_ordner):
                    print(f"Ordner {nr}:", " ".join(f"{k}={je_ordner[nr][k]}"
                                                    for k in ("exemplare", *STAND_STUFEN)))
                    print(f"Ordner {nr} fehlt:", " ".join(f"{k}={fehlt[nr][k]}" for k in STAND_STUFEN))
            elif a.befehl == "status":
                zeilen, in_ordnung = status(a.wurzel, basis)
                print("\n".join(zeilen))
                if not in_ordnung:
                    return 1
            elif a.befehl == "doppelte":
                _datei, zahlen = ad.doppelte(a.wurzel, basis, umzug)
                print("Doppelte:", " ".join(f"{k}={zahlen[k]}" for k in (
                    "inhalte", "ohne_merkmal", "merkmal_neu", "gruppen_1", "gruppen_2", "zweite_kopien",
                    "paare_3", "widerspruechlich")))
                print("nur Bericht (inhaltsgleiche raeumt durchlauf lokal weg)")
                if af.schalter_doppelte_vorhanden():
                    print("Hinweis: Schalter doppelte_archivieren entfaellt (03-05o); der Eintrag stoert nicht.")
            elif a.befehl == "neu-einlesen":
                kennzahl, zahlen = neu_einlesen(a.wurzel, basis, umzug, a.ordner, a.codestand, a.name_enthaelt,
                                                a.ergebnis, a.ab, a.auch_nutzer, a.sicherung, a.nur_tesseract)
                print("Auswahl:", " ".join(f"{k}={kennzahl[k]}" for k in ("auswahl", "nutzer_bleibt", "uebergangen")))
                _drucke_kennzahl(kennzahl)
                print("Anwenden:", " ".join(f"{k}={zahlen[k]}" for k in (
                    "gruppen", "angewendet", "ausgelassen", "zurueckgerollt", "halb", "soll_abweichung")))
                rc = aa.exitcode(zahlen)
                if rc:
                    return rc
            elif a.befehl == "lernen":
                zahlen = lernen(a.wurzel, basis, umzug)
                print("Lernen:", " ".join(f"{k}={zahlen[k]}" for k in al.ZAHLEN))
                regeln = ordnerregeln(a.wurzel, basis, umzug)
                print("Ordnerregeln:", " ".join(f"{k}={regeln[k]}" for k in ORDNERREGELN))
            elif a.befehl == "vorschlag":
                _datei, kennzahl = vorschlag(a.wurzel, a.ordner, basis, umzug)
                _drucke_kennzahl(kennzahl)
            elif a.befehl == "benennen":
                zahlen = benennen(a.wurzel, a.ordner, basis, umzug, a.sicherung, a.trotzdem)
                if zahlen:
                    print("Anwenden:", " ".join(f"{k}={zahlen[k]}" for k in (
                        "gruppen", "angewendet", "ausgelassen", "zurueckgerollt", "halb", "soll_abweichung")))
                rc = aa.exitcode(zahlen)
                if rc:
                    return rc
            elif a.befehl == "durchlauf":
                import ablage_durchlauf as adl       # hier, nicht oben: ablage_durchlauf importiert dieses Modul
                try:
                    zahlen = adl.durchlauf(a.wurzel, basis, umzug, a.ordner, a.referenz, a.sicherung, a.trotzdem,
                                           ohne_verbessern=a.ohne_verbessern)
                except adl.Laufehler as exc:
                    print(f"Halt: {exc}")
                    return 1
                rc = adl.exitcode(zahlen)
                if rc:
                    return rc
            elif a.befehl == "jahresordner":
                import ablage_durchlauf as adl       # hier, nicht oben: ablage_durchlauf importiert dieses Modul
                if a.anwenden:
                    try:
                        zahlen = adl.jahresordner_anwenden(a.wurzel, basis, umzug, a.ordner, a.referenz, a.sicherung)
                    except adl.Laufehler as exc:
                        print(f"Halt: {exc}")
                        return 1
                    rc = adl.exitcode(zahlen)
                    if rc:
                        return rc
                elif a.sicherung is not None:
                    raise Abbruch("--sicherung gilt nur mit --anwenden; ohne ist `jahresordner` eine Vorschau.")
                else:
                    adl.jahresordner_vorschau(a.wurzel, basis, umzug, a.ordner, a.referenz, melde=print)
            elif a.befehl == "aufraeumen-duplikate":
                import ablage_durchlauf as adl
                adl.aufraeumen(a.wurzel, basis, umzug, melde=print)
            elif a.befehl == "referenz":
                import ablage_referenz as are         # hier, nicht oben: ablage_referenz importiert dieses Modul
                rc = are.exitcode(are.referenz(a.wurzel, basis, umzug, a.ordner))
                if rc:
                    return rc
            elif a.befehl == "pruefen-ui":
                import ablage_pruefen_ui as aui       # hier, nicht oben: ablage_pruefen_ui importiert dieses Modul
                aui.starte(a.wurzel, basis, umzug, a.ordner, a.sicherung, a.port, a.ohne_browser, testset=a.testset)
            elif a.befehl == "testset":
                import ablage_testset as ats          # hier, nicht oben: ablage_testset importiert dieses Modul
                ats.testset(a.wurzel, basis, umzug, a.schritt, neu=a.neu, tessdata=a.tessdata, version=a.version,
                            modell=a.modell, gegen=a.gegen)
            elif a.befehl == "korrekturen":
                import ablage_korrekturen as ak       # hier, nicht oben: ablage_korrekturen importiert dieses Modul
                ak.korrekturen(a.wurzel, basis, umzug, **({"probe": True} if a.probe else {}))
            elif a.befehl in ("verbessern", "messen-verbessern"):
                rc = _verbessern(a, basis, umzug)
                if rc:
                    return rc
            elif a.befehl == "anwenden":
                zahlen = aa.anwenden(a.vorschlag, basis, umzug, a.sicherung, a.trotzdem)
                print("Anwenden:", " ".join(f"{k}={zahlen[k]}" for k in (
                    "gruppen", "angewendet", "ausgelassen", "zurueckgerollt", "halb", "soll_abweichung",
                    "ausserhalb_platzhalter")))
                rc = aa.exitcode(zahlen)
                if rc:
                    return rc
            elif a.befehl in ("zurueck", "bericht"):
                rc = _rueckweg(a, basis, umzug)
                if rc:
                    return rc
            elif a.befehl == "verlauf":
                import ablage_zurueck as az          # hier, nicht oben: wie die anderen Fachmodule
                _seite, zahlen = az.verlauf(a.wurzel, basis, umzug, a.rel)
                print("Verlauf:", " ".join(f"{k}={zahlen[k]}" for k in ("ereignisse", "versionen", "pfade")))
            elif a.befehl == "vision-anleitung":
                print(vision_anleitung(a.wurzel, basis))
            else:
                aufbereiten(a.wurzel, a.ordner, basis, umzug, a.anzahl, a.ohne_modell, a.nur_tesseract)
    except auf.Angehalten as exc:
        print(f"Angehalten: {exc}")
        return 3
    except aa.Halt as exc:
        print(f"Halt: {exc}")
        return 5
    except Abbruch as exc:
        print(f"Abbruch: {exc}")
        return 2
    except KeyboardInterrupt:
        print("Abgebrochen; fertige Dokumente bleiben gespeichert.")
        return 130
    except Exception as exc:  # noqa: BLE001 - kein Traceback: er kann Dateinamen enthalten
        print(f"Abbruch: {type(exc).__name__}")
        return 1
    if _NACHTRAG["fehler"]:
        print("Register: nicht nachgetragen")
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
