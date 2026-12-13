r"""Ein Befehl fuer die ganze Kette (Plan 03-05e): `durchlauf`. Vorgabe ist 03-SOLL 4 (die Kette) und 7 (Nacharbeit).

Bedienung fuer den Nutzer (im eigenen Terminal, nie in einer Claude-Sitzung auf echten Daten):

    python ablage_benennen.py durchlauf "$ABLAGE" --referenz 04_Versicherungen [--sicherung PFAD] [--trotzdem]
    python ablage_benennen.py durchlauf "$ABLAGE" --ordner 02_Banken-Vorsorge [--sicherung PFAD] [--trotzdem]

Am Bildschirm stehen nur Zahlen: je Stufe eine Fortschrittszeile, am Ende die Zaehlzeile
`Durchlauf: gesamt=… fertig=… nacharbeit=… duplikat=… ausgenommen=… fehler=… offen=…`, darunter je Grund
`Nacharbeit: …` und `Ausgenommen: …`. Zum Schluss `Durchlauf: id=<ID>` (03-05m; auch nach Halt oder Abbruch, sobald
die Menge steht; beim Fortsetzen dieselbe): die ID fuer `zurueck WURZEL --lauf <ID>`. Jedes Journal, das der Lauf
ueber `lauf.anwenden` anlegt, traegt sie im Kopf (03-05m Teil 4, Ereignis `durchlauf` mit Marke `journal_kopf`);
so findet `--lauf` auch, was ein Halt oder Abbruch vor dem `kette`-Ereignis seiner Stufe bewegt hat.
Haelt der Lauf an (Exit 1, 2 oder 5), setzt der naechste gleiche Aufruf mit denselben Dokumenten fort. Exit 4:
einzelne Dokumente mit Fehler, der Rest ist durch.

Entscheide (L-1 bis L-8):

- L-1 Einheit ist das Dokument (Exemplar-ID der ersten Version, 05c). Die eingefrorene Menge enthaelt alle Dateien des
  Inventars im Umfang (auch Nicht-PDF, `.fest`, Archiv), damit die Summe aufgeht; der aktuelle Pfad kommt immer aus der
  Sicht (B04), nie aus dem Ordner.
- L-2 Referenzmenge: `--referenz X` friert beim ersten Mal den Inhalt von X ein (Ereignis `referenzmenge`); jeder
  spaetere Lauf nimmt genau diese Menge, wo immer die Dokumente liegen. `--ordner X` friert den aktuellen Inhalt ein.
- L-3 Stufen `STUFEN_KETTE` stufenweise ueber die ganze Menge; bewegt wird nur in Stufe 3 (bytegleiche Duplikate), in
  `duplikate_inhalt` (03-05o, inhaltsgleiche: zweite Kopie lokal) und in der letzten (Ergebnis der Entscheidung), alle
  ueber `ablage_anwenden.anwenden`.
- L-10 (03-05m F-1, SOLL 4: 6 Verbessern vor 7 Veroeffentlichen): Stufe `verbessern` baut und prueft nach der
  Entscheidung die neue Fassung im Arbeitsbereich (`av.bearbeite` mit dem Soll-Pfad; Metadaten aus Soll-Name und
  Feldern dieses Laufs, `av.angaben_fuer`, N-2); unter der Wurzel aendert sie nichts. Nacharbeit, Auswahlordner,
  Dokumente ohne Felder und schon verbesserte (ausser neuen Metadaten) bleiben `nicht_noetig:<grund>`; fehlt ein
  Werkzeug, bleibt jedes Dokument (`ohne_werkzeug`). Stufe `veroeffentlichen` bildet je Dokument genau eine Gruppe:
  ohne neue Fassung `ablegen` (aus der Entscheidung), mit neuer Fassung `verbessern` (Original nach
  `<Archiv>/verbessert/<Soll-Pfad>`, Original nach `originale/`, neue Fassung an den Soll-Pfad). Revision:
  Lesegrundlage, Angaben, `av.LOGIK_VERBESSERN`, fehlende Werkzeuge. `--ohne-verbessern` laesst die Stufe aus.
- L-12 (03-05m Task 2, SOLL 13, ersetzt E-16): nach Stufe 7 und nur ohne Laufehler entfernt `aufraeumen_ordner` die
  Ordner im Umfang, in denen je eine Version eines Dokuments der Menge lag (Ereignisse `exemplar_neu`/`exemplar_ort`,
  auch aus frueheren Laeufen), dazu die alten Sonderordner `_unsicher`/`_nicht-erkannt`, wenn sie leer sind; von
  innen nach aussen. Eine `.DS_Store` darin geht mit Journalzeile `finder_rest` weg (05v), dann Zeile
  `ordner_entfernt`, `rmdir` und Ereignis `altordner_entfernt` {pfad, ds_store, durchlauf, journal}. Nie die Wurzel,
  ein oberster Ordner, Archiv, `98_Unklar`, Steuerordner, `_neu-einlesen` oder etwas unter `.fest`. Zeile
  `Aufraeumen: entfernt=… bleibt=…`. Rueckweg: `zurueck --lauf` legt die Ordner wieder an (`ablage_zurueck`).
- L-11 (03-05m) Lesegrundlage: eine von Stufe 6 gebaute Fassung wird nie neu gelesen; Aufbereiten, Felder und
  Entscheidung rechnen mit der Version davor (`_Lauf.lese`), damit ein zweiter Lauf nichts neu fragt.
- L-4 Ereignisse `durchlauf`, `kette` (je Dokument und Stufe: erledigt, nicht_noetig, nacharbeit:<grund>,
  nacharbeit_dauerhaft:<grund>, fehler),
  `durchlauf_ende`, `referenzmenge`.
- L-5 Revision je Stufe: unveraenderte Eingaben werden nicht neu berechnet. Felder: Bytes, Lesung, `MODELL`,
  `LOGIK_FELDER`. Entscheidung: Bytes, Felder, Urteil, Bestaetigungen, Bewegungen von aussen (Finder, Rueckweg),
  Struktur und Sonderorte, `MODELL`, `LOGIK_ORT` und je Dokument (03-05h A-5) die dafuer wirksamen Quellen:
  Vereinheitlichung, die passenden Regeln aus zuordnung.yaml, Korrekturen und Bestaetigungen gleichen Schluessels.
  Gleiche Revision und erledigt → nicht_noetig; gleiche Revision und Nacharbeit → die Stufe ruht (kein Modellaufruf,
  das Ergebnis bleibt). Nacharbeit mit neuer Revision wird neu entschieden und zaehlt `versuche` (gleicher Grund);
  beim dritten Versuch `nacharbeit_dauerhaft:<grund>`, danach ruht sie, bis `neu-einlesen` zuruecksetzt (03-05h A-4).
  Nicht der ganze Codestand (Recherche R1).
- L-6 Zaehler mit Vorrang ausgenommen › duplikat › fehler › nacharbeit › fertig › offen, genau einer je Dokument;
  die Summe wird vor dem Ende geprueft (sonst `Zähler-Lücke`, Exit 1).
- L-7 Ein Fehler bei einem Dokument wird gezaehlt (`kette fehler`), der Lauf geht weiter (Exit 4); ein Laufehler
  (Ausnahme ausserhalb eines Dokuments, Soll-Abweichung, fehlende Sicherung, Kennzahl-Halt) haelt an.
- L-8 Bytegleiche Duplikate gehen ohne Schalter weg, seit 03-05o O-4 (2026-11-29) lokal wie die inhaltsgleichen
  (Gruppe `doppelt_lokal`, nicht mehr `<Archiv>/doppelt/`; der Altbestand dort bleibt). Inhaltsgleiche (03-05o,
  2026-11-29) erkennt die Stufe `duplikate_inhalt` nach den Feldern (`ad.inhaltsgleich_nach_feldern`, ohne Modell);
  die zweite Kopie geht ohne Bestaetigung lokal nach `<bereich>/doppelt-lokal/<sha256>.pdf` (Gruppe
  `doppelt_lokal`), ist `DUPLIKAT_FRIST_TAGE` ueber `zurueck WURZEL --datei REL` holbar, danach entfernt sie das
  Aufraeumen am Ende jedes Durchlaufs (oder `aufraeumen-duplikate WURZEL`) endgueltig. Seit 2026-12-01 («ich
  will nicht selber entscheiden und es soll die beste Version behalten und verbessern») schuetzt nur das Zurueckholen;
  je Gruppe bleibt die beste Fassung, Nutzer-Bestaetigungen gehen auf sie ueber (`_uebertrage`). Zeilen
  `Duplikate: ausgelagert=… entfernt=… angehalten=… holbar=… geschuetzt=… geschuetzt_dokumente=… uebertragen=…
  kollision=…` und `Duplikate-Pruefung: …` (`ad.PRUEFUNG_ZAHLEN`).

- L-9 (03-05v, Entscheid 2026-11-30: keine Jahresordner ausser im Steuerordner): vor dem Einfrieren der Menge
  loest `_jahresordner_aufloesen` jeden Jahresordner `<T>/<A>/<JJJJ>/` in den Themenordnern der Menge auf (Entscheid
  der Hauptsitzung 2026-11-30; `--ordner X`: der Themenordner von X, `--referenz X`: dazu die Themenordner, in denen
  Dokumente der Referenzmenge liegen). Planung `en.jahresordner_rueckbau`, Ausfuehrung nur ueber `aa.anwenden`
  (Vorschlagsart `jahresordner`, je Ordner eine Gruppe `jahresordner_aufloesen`, Suffix bei Kollision ueber
  `um._freier_ort`, leerer Ordner entfernt). Zeile `Jahresordner: …` (nur Zahlen), Vorschau `jahresordner WURZEL`
  mit denselben Zahlen. `jahresordner WURZEL (--ordner X | --referenz X) --anwenden --sicherung P`
  (03-05w) fuehrt nur diesen Teil aus: derselbe Vorlauf (`_bis_zum_rueckbau`), danach Schluss; keine Menge, keine
  Stufe. Eine zurueckgerollte Gruppe zaehlt als `fehler` (Exit 4), der naechste Lauf versucht neu.
  Rueckweg: `zurueck JOURNAL` (das Journal steht in der Zeile `Journal:` davor) oder `zurueck --datei REL`.

Dieses Modul liest keine Vorschlagsdateien: Soll-Orte kommen aus dem Ergebnis von `vorschlag` (im Ereignis `kette`)
und den `gruppe`-Ereignissen von `anwenden`.
"""

from __future__ import annotations

import hashlib
import json
import os
import posixpath
import time
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import ablage_anwenden as aa
import ablage_benennen as ab
import ablage_doppelte as ad
import ablage_entscheidung as en
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_lernen as al
import ablage_sicherung as asi
import ablage_umzug as um
import ablage_verbessern as av
import lokal_aufbereiten as auf
import lokal_benennen_kopien as lbk
import lokal_leser as ll

Abbruch = af.Abbruch
STUFEN_KETTE = ("erfassen", "aufbereiten", "duplikate", "felder", "duplikate_inhalt", "entscheidung",
                "verbessern", "veroeffentlichen")              # 03-05m: Stufe 6 verbessern vor 7
# 2026-11-29 («Ja, 30 Tage»): die lokale Kopie eines inhaltsgleichen Duplikats bleibt so lange ueber den
# Rueckweg holbar, danach entfernt sie der naechste Durchlauf endgueltig (03-05o O-3).
DUPLIKAT_FRIST_TAGE = 30
DUPLIKATE_ZAHLEN = ("ausgelagert", "entfernt", "angehalten", "holbar", "geschuetzt", "geschuetzt_dokumente",
                    "uebertragen", "kollision")          # 2026-12-01: beste Fassung, Uebertrag, Kollision
ANGLEICHUNG_WIE = "angleichung"         # Bestaetigung eines angeglichenen Namens (Freigabe 2026-12-01)
ANGLEICHUNG_ZAHLEN = ("namen", "absender", "titel", "unklar")
UEBERTRAG_WIE = "duplikat_uebertrag"    # Bestaetigung einer ausgelagerten Fassung auf der behaltenen (2026-12-01)
jetzt_ns = time.time_ns          # Uhr der Frist; Tests ersetzen sie
ERLEDIGT, NICHT_NOETIG, FEHLER = "erledigt", "nicht_noetig", "fehler"
# Wiederholungsregel der Nacharbeit (03-05h A-4; SOLL 7, B33): so oft mit geaenderter Revision und gleichem Grund,
# danach `nacharbeit_dauerhaft:<grund>` bis `neu-einlesen` (`kette` mit Ergebnis `ZURUECKGESETZT`, versuche 0).
NACHARBEIT_VERSUCHE = 3
NACHARBEIT, DAUERHAFT = "nacharbeit", "nacharbeit_dauerhaft"
ZURUECKGESETZT = "zurueckgesetzt"
BUCKETS = ("fertig", "nacharbeit", "duplikat", "ausgenommen", "fehler", "offen")      # Reihenfolge der Ausgabe
AUSNAHMEN = ("nicht_pdf", "fest", "archiv", "steuer")
FORTSCHRITT = ("erledigt", "nicht_noetig", "nacharbeit", "fehler", "offen")
# 03-05m Teil 4: ein Durchlauf mit dieser Marke schreibt seine ID in jeden Journalkopf (`aa.anwenden(durchlauf=)`);
# `zurueck --lauf` erkennt daran, ob es den Rest eines Laufs pruefen kann (aeltere Laeufe: nur ueber `kette`).
MARKE = {"journal_kopf": True}
SPERRE = "durchlauf"            # Ordner im Arbeitsbereich fuer die Sperre: nie zwei Durchlaeufe zugleich
HINWEIS_STRUKTUR = ("Hinweis: struktur fehlt in zuordnung.yaml; das Modell waehlt keinen Ordner "
                    "(Nacharbeit ohne_modell).")


class Laufehler(Exception):
    """Fehler ausserhalb eines Dokuments (z. B. Soll-Abweichung aus anwenden): Halt mit Exit 1, Fortsetzen moeglich."""


# --- Zaehler (rein) ------------------------------------------------------------------------------------------------

def _ergebnis(stand: dict[str, dict[str, Any]], stufe: str) -> tuple[str, str]:
    d = stand.get(stufe)
    return (str(d.get("ergebnis") or ""), str(d.get("grund") or "")) if d else ("", "")


def ist_nacharbeit(ergebnis: str) -> bool:
    return ergebnis.startswith((NACHARBEIT + ":", DAUERHAFT + ":"))


def versuche_von(d: dict[str, Any] | None) -> int:
    """Versuche eines `kette`-Ergebnisses der Stufe entscheidung; alte Nacharbeit ohne Zaehler zaehlt als eins."""
    if not d:
        return 0
    if "versuche" in d:
        return int(d["versuche"])
    return 1 if ist_nacharbeit(str(d.get("ergebnis") or "")) else 0


def nach_versuchen(vorher: dict[str, Any] | None, grund: str) -> tuple[str, int]:
    """(Ergebnis, Versuche) einer neuen Nacharbeit: gleicher Grund wie vorher zaehlt weiter, sonst beginnt er neu."""
    alt = str((vorher or {}).get("ergebnis") or "")
    gleich = ist_nacharbeit(alt) and alt.split(":", 1)[1] == grund
    versuche = versuche_von(vorher) + 1 if gleich else 1
    return f"{DAUERHAFT if versuche >= NACHARBEIT_VERSUCHE else NACHARBEIT}:{grund}", versuche


def status_aus(stand: dict[str, dict[str, Any]]) -> tuple[str, str]:
    """(Status, Grund) eines Dokuments aus Stufe → neuestes `kette` (L-6, Vorrang wie in der Zaehlzeile)."""
    erfassen, grund = _ergebnis(stand, "erfassen")
    if erfassen == NICHT_NOETIG and grund in AUSNAHMEN:
        return "ausgenommen", grund
    if grund == "duplikat" or ERLEDIGT in (_ergebnis(stand, "duplikate")[0], _ergebnis(stand, "duplikate_inhalt")[0]):
        return "duplikat", ""
    for stufe in STUFEN_KETTE:
        ergebnis, grund = _ergebnis(stand, stufe)
        if ergebnis == FEHLER:
            return "fehler", grund
    if _ergebnis(stand, "veroeffentlichen")[0] in (ERLEDIGT, NICHT_NOETIG):
        entscheidung = _ergebnis(stand, "entscheidung")[0]
        if ist_nacharbeit(entscheidung):
            return tuple(entscheidung.split(":", 1))
        if entscheidung == ZURUECKGESETZT:
            return "offen", ""
        return "fertig", ""
    return "offen", ""


def zaehle(menge: list[str], staende: dict[str, dict[str, dict[str, Any]]]) -> dict[str, list[str]]:
    """Zaehler → Dokumente; je Dokument genau ein Zaehler (`nacharbeit:<grund>`, `ausgenommen:<grund>` mit Grund)."""
    zuordnung: dict[str, list[str]] = defaultdict(list)
    for dokument in menge:
        status, grund = status_aus(staende.get(dokument) or {})
        status = NACHARBEIT if status == DAUERHAFT else status      # gleicher Zaehler; `dauerhaft` zaehlt eigens
        zuordnung[f"{status}:{grund}" if status in (NACHARBEIT, "ausgenommen") else status].append(dokument)
    return dict(zuordnung)


def luecke(menge: list[str], zuordnung: dict[str, list[str]]) -> int:
    """Dokumente ohne oder mit mehr als einem Zaehler, fremde Dokumente und unbekannte Zaehler (Laufzeitpruefung)."""
    gezaehlt: Counter = Counter()
    fremd = 0
    for schluessel, dokumente in zuordnung.items():
        if schluessel.split(":", 1)[0] not in BUCKETS:
            fremd += len(dokumente)
            continue
        gezaehlt.update(dokumente)
    soll = set(menge)
    return (fremd + sum(1 for d in soll if gezaehlt[d] != 1) + sum(1 for d in gezaehlt if d not in soll)
            + len(menge) - len(soll))


def zahlen_aus(zuordnung: dict[str, list[str]]) -> Counter:
    zahlen: Counter = Counter({k: 0 for k in BUCKETS})
    for schluessel, dokumente in zuordnung.items():
        zahlen[schluessel.split(":", 1)[0]] += len(dokumente)
        if ":" in schluessel:
            zahlen[schluessel] += len(dokumente)
    return zahlen


def zaehlzeilen(gesamt: int, zahlen: Counter) -> list[str]:
    return [f"Durchlauf: gesamt={gesamt} " + " ".join(f"{k}={zahlen[k]}" for k in BUCKETS),
            "Nacharbeit: " + " ".join([*(f"{g}={zahlen[f'nacharbeit:{g}']}" for g in en.NACHARBEIT_GRUENDE),
                                       f"dauerhaft={zahlen['dauerhaft']}"]),
            "Ausgenommen: " + " ".join(f"{g}={zahlen[f'ausgenommen:{g}']}" for g in AUSNAHMEN)]


def exitcode(zahlen: Counter) -> int:
    if zahlen["luecke"]:
        return 1
    return 4 if zahlen["fehler"] or zahlen["sicherung_fehler"] or zahlen["jahresordner_fehler"] else 0


def _gestoppt(stand: dict[str, dict[str, Any]]) -> bool:
    """Endet die Kette fuer dieses Dokument (Ausnahme, Duplikat, Fehler)?"""
    for stufe, d in stand.items():
        if d["ergebnis"] == FEHLER or (stufe == "erfassen" and d["ergebnis"] == NICHT_NOETIG and d.get("grund")) \
                or (stufe in ("duplikate", "duplikate_inhalt") and d["ergebnis"] == ERLEDIGT):
            return True
    return False


def _fortschritt(nr: int, stufe: str, menge: list[str], kette: dict[str, dict[str, dict[str, Any]]],
                 dauer_s: int = 0) -> str:
    z: Counter = Counter()
    for dokument in menge:
        d = kette[dokument].get(stufe)
        z["offen" if d is None else NACHARBEIT if ist_nacharbeit(d["ergebnis"]) else d["ergebnis"]] += 1
    return (f"Durchlauf: stufe {nr}/{len(STUFEN_KETTE)} {stufe} " + " ".join(f"{k}={z[k]}" for k in FORTSCHRITT)
            + f" dauer_s={dauer_s}")


def stufen_dauer(kette: dict[str, dict[str, dict[str, Any]]], menge: list[str], stufe: str,
                 beginn: int) -> tuple[int, int]:
    """(Sekunden, neuer Beginn) einer Stufe aus den Zeitstempeln ihrer Ereignisse `kette` in diesem Durchlauf
    (03-05m, Diagnose Referenzlauf 3): vom Ende der vorigen Stufe (bzw. dem Ereignis `durchlauf`) bis zum neuesten
    Ereignis der Stufe. Ohne Ereignis 0, der Beginn bleibt. Nach einem Halt zaehlt die Pause mit (Wanduhr)."""
    werte = [kette[d][stufe]["ns"] for d in menge if stufe in kette[d]]
    if not werte:
        return 0, beginn
    ende = max(werte)
    return max(0, round((ende - beginn) / 1e9)), max(ende, beginn)


# --- Laufzustand -----------------------------------------------------------------------------------------------

def _oben(pfad: str) -> str:
    return um.nfc(pfad.split("/", 1)[0]) if "/" in pfad else ""


def referenzmenge(liste: list[dict[str, Any]], name: str) -> list[str] | None:
    """Die Dokumente der ersten `referenzmenge` mit diesem Namen (L-2), sonst None."""
    for e in liste:
        if e["art"] == "referenzmenge" and um.nfc(str(e["daten"].get("name"))) == um.nfc(name):
            return list(e["daten"]["dokumente"])
    return None


class _Lauf:
    """Alles, was die Stufen brauchen; `lade` liest die Ereignisse neu (nach jedem schreibenden Schritt)."""

    def __init__(self, wurzel: Path, bereich: Path, basis: Path, umzug: Path, sicherung: Path | None,
                 trotzdem: bool, melde: Callable[[str], None]) -> None:
        self.wurzel, self.bereich, self.basis, self.umzug = wurzel, bereich, Path(basis), Path(umzug)
        self.sicherung, self.trotzdem, self.melde = sicherung, trotzdem, melde
        self.archiv, self.steuer, self.unklar = (um.nfc(o) for o in ab.sonderorte(umzug))
        self.struktur = ab.struktur_namen(Path(umzug))
        self.yaml_regeln = ab.lade_regeln(Path(umzug))      # prueft Matcharten, bevor etwas bewegt wird
        # fuer alle Dokumente gleich: Struktur (Auswahl des Modells) und Sonderorte; Regeln je Dokument (`grundlage`)
        self.rahmen = hashlib.sha256(json.dumps([self.struktur, [self.archiv, self.steuer, self.unklar]],
                                                ensure_ascii=True).encode("ascii")).hexdigest()
        self.lauf: str | None = None
        self.inventar_umfang: list[str] | None = None      # 03-05j: None = ganze Wurzel
        self.duplikate_zahlen: Counter = Counter()         # 03-05o: Zaehler der Stufe duplikate_inhalt
        self.steuer_zahlen: Counter = Counter()            # 03-05g: Markierung steuerrelevant in der Stufe entscheidung
        self.ohne_verbessern = False                       # 03-05m: Schalter --ohne-verbessern
        self.verbessert_erg: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}    # Stufe 6 dieses Prozesses
        self.verbessern_zahlen: Counter = Counter()        # Zeile `Verbessern:` (av.messe)
        self.angleichung_zahlen: Counter = Counter()       # Zeile `Angleichung:` (03-05m, Freigabe 2026-12-01)
        self._bau: Path | None = None
        self._werkzeugstand: dict[str, str] | None = None
        self.lade()

    def lade(self) -> None:
        self.liste = ae.lies(self.bereich)[0]
        self.sicht = ae.Sicht(self.liste)
        self._grundlagen: dict[str, str] | None = None
        self.kette: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)     # dieser Durchlauf
        self.frueher: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)   # neuestes aus anderen
        self.entscheidungen: dict[str, dict[str, Any]] = {}                      # neueste mit Vorschlag
        self.duplikat: set[str] = set()
        self.gruppen: dict[str, dict[str, Any]] = {}
        self.aussen: dict[str, str] = {}
        self.archiviert: set[str] = set()                                          # Exemplare, doppelt
        self.gebaut: set[str] = set()                     # 03-05m: sha256 der Fassungen aus Stufe 6 (nie Lesegrundlage)
        for e in self.liste:
            d = e["daten"]
            if e["art"] == "kette":
                if d.get("stufe") == "verbessern" and d.get("sha_neu"):
                    self.gebaut.add(str(d["sha_neu"]))
                daten = {"id": e["id"], "ns": e["ns"], **d}
                (self.kette if d.get("durchlauf") == self.lauf else self.frueher)[d["dokument"]][d["stufe"]] = daten
                if d["stufe"] == "entscheidung" and "vorschlag" in d:
                    self.entscheidungen[d["dokument"]] = daten
                if (d["stufe"] == "duplikate" and d["ergebnis"] == ERLEDIGT) or \
                        (d["stufe"] == "erfassen" and d.get("grund") == "duplikat"):
                    self.duplikat.add(d["dokument"])
            elif e["art"] == "gruppe":
                self.gruppen[d.get("gruppe")] = d
            elif e["art"] == "beziehung" and d.get("art") == "doppelt":
                self.archiviert.add(str((d.get("alt") or {}).get("exemplar")))
            elif e["art"] == "exemplar_ort" and d.get("wie") in ("extern", "zurueck"):
                self.aussen[d["exemplar"]] = e["id"]       # Bewegung von aussen (Finder) oder Rueckweg

    @property
    def orte(self) -> tuple[str, str, str]:
        return self.archiv, self.steuer, self.unklar

    def grundlage(self, dokument: str) -> str:
        """Was Vereinheitlichung, Regeln, Korrekturen und Bestaetigungen fuer das Dokument festlegen (03-05n N-4,
        03-05h A-5): nur Betroffene werden neu entschieden."""
        if self._grundlagen is None:
            self._grundlagen = ab.grundlagen(self.sicht, self.orte, self.struktur, self.yaml_regeln)
        return self._grundlagen.get(dokument, "")

    def aktuell(self, dokument: str) -> dict[str, Any] | None:
        """Das Exemplar der neuesten vorhandenen Version (B04: Pfad aus der Sicht)."""
        for kennung in reversed(self.sicht.versionen(dokument)):
            x = self.sicht.x.get(kennung)
            if x is not None and not x["fehlt"]:
                return x
        return None

    def lese(self, dokument: str) -> dict[str, Any] | None:
        """Die Lesegrundlage (L-11): die neueste Version, die nicht von Stufe 6 gebaut wurde (sonst die aktuelle).
        Aufbereiten, Felder und Entscheidung rechnen mit ihr; bewegt wird immer die aktuelle Version."""
        for kennung in reversed(self.sicht.versionen(dokument)):
            x = self.sicht.x.get(kennung)
            if x is not None and x.get("sha256") and x["sha256"] not in self.gebaut:
                return x
        return self.aktuell(dokument)

    def fest_pruefung(self) -> Callable[[str], bool]:
        """Ist dieser Ordner geschuetzt (L-12)? Wurzel, oberste Ordner ausser Themenordnern, Sonderorte,
        `_neu-einlesen`, Punkt-Ordner und alles unter `.fest` bleiben immer."""
        fest = ab.Fest(self.wurzel)

        def geschuetzt(rel: str) -> bool:
            teile = um.nfc(rel).split("/")
            return (len(teile) < 2 or not ab.ist_themenordner(teile[0], self.orte, self.struktur)
                    or any(t.startswith(".") or t in ab.SONDERORDNER for t in teile)
                    or fest.unter(f"{rel}/x"))
        return geschuetzt

    def stand(self) -> dict[str, dict[str, Any]]:
        with auf.arbeitsort(self.wurzel, self.bereich):
            return auf.lade_stand(self.wurzel)["dokumente"]

    def schreibe(self, stufe: str, ergebnisse: dict[str, tuple[str, str, str, dict[str, Any]]]) -> None:
        vorne = STUFEN_KETTE[:STUFEN_KETTE.index(stufe)]
        with ae.Schreiber(self.bereich, self.bereich.name, "durchlauf", {"durchlauf": self.lauf, "stufe": stufe},
                          modell=auf.MODELL) as s:
            for dokument in sorted(ergebnisse):
                ergebnis, grund, rev, extra = ergebnisse[dokument]
                daten = {"durchlauf": self.lauf, "dokument": dokument, "stufe": stufe, "ergebnis": ergebnis,
                         "grund": grund, "revision": rev,
                         "eingaben": {v: self.kette[dokument][v]["id"] for v in vorne if v in self.kette[dokument]},
                         **extra}
                kennung = s.schreibe("kette", daten)
                self.kette[dokument][stufe] = {"id": kennung, "ns": time.time_ns(), **daten}
                if stufe == "entscheidung" and "vorschlag" in extra:
                    self.entscheidungen[dokument] = self.kette[dokument][stufe]

    def wie_vorher(self, dokument: str, stufe: str, rev: str) -> bool:
        """Gleiche Revision wie das neueste Ergebnis aus einem frueheren Durchlauf, und das war erledigt?"""
        vorher = self.frueher[dokument].get(stufe)
        return bool(vorher and vorher.get("revision") == rev and vorher["ergebnis"] in (ERLEDIGT, NICHT_NOETIG)
                    and not (stufe == "erfassen" and vorher.get("grund")))

    def anwenden(self, datei: Path) -> None:
        zahlen = aa.anwenden(datei, self.basis, self.umzug, self.sicherung, self.trotzdem, melde=self.melde,
                             sichern=False,                   # gesichert wird einmal am Ende des Durchlaufs
                             durchlauf=self.lauf)             # 03-05m Teil 4: ID im Journalkopf fuer `--lauf`
        if aa.exitcode(zahlen) == 1:
            raise Laufehler("Soll-Abweichung beim Anwenden; nichts weiter bewegt.")
        self.lade()

    def gruppe(self, kennung: str | None, rev: str, extra: dict[str, Any]) -> tuple[str, str, str, dict] | None:
        g = self.gruppen.get(kennung)
        if g is None:
            return None
        if g.get("ergebnis") == "angewendet":
            return ERLEDIGT, "", rev, extra
        return FEHLER, f"gruppe_{g.get('grund') or g.get('ergebnis')}", rev, extra


def revision(stufe: str, lauf: _Lauf, dokument: str, x: dict[str, Any] | None) -> str:
    """Revision der Eingaben einer Stufe (L-5); nie der ganze Codestand, nur die Logikversion der Stufe."""
    sicht = lauf.sicht
    if stufe in ("erfassen", "felder", "entscheidung", "verbessern") and x is not None:
        x = lauf.lese(dokument) or x                       # 03-05m L-11: nie die gebaute Fassung
    sha = str((x or {}).get("sha256") or "")
    teile = [stufe, sha]
    if stufe == "felder":
        stufen = sicht.stufen(dokument)
        teile += [next((e["id"] for e in stufen.get(s) or [] if e["daten"].get("sha256") == sha),
                       stufen[s][0]["id"] if stufen.get(s) else "") for s in auf.STUFEN]
        teile += [auf.MODELL, f"logik={ab.LOGIK_FELDER}"]
    elif stufe == "verbessern":                            # 03-05m F-0: Angaben (N-2), Logik, Werkzeuge
        angaben = av.angaben_fuer(sicht, dokument, soll_pfad(lauf, dokument) or "")
        teile += [json.dumps(angaben, ensure_ascii=True, sort_keys=True), f"logik={av.LOGIK_VERBESSERN}",
                  "fehlt=" + ",".join(av.fehlende_werkzeuge())]
    elif stufe == "duplikate_inhalt":
        teile.append(f"logik={ad.LOGIK_DUPLIKATE}")
    elif stufe == "entscheidung":
        felder = sicht.felder_ereignis(dokument)
        benennen = sicht.stufen(dokument).get("benennen") or []
        teile += [felder["id"] if felder else "", benennen[0]["id"] if benennen else "",
                  *(b["id"] for b in sicht.bestaetigungen(dokument, alle=True)),
                  *(lauf.aussen.get(v, "") for v in sicht.versionen(dokument)
                    if (sicht.x.get(v) or {}).get("sha256") not in lauf.gebaut),          # 03-05m L-11
                  lauf.rahmen, auf.MODELL, f"logik={en.LOGIK_ORT}", lauf.grundlage(dokument)]     # 05v: kein Jahr
    return hashlib.sha256("\0".join(teile).encode("utf-8")).hexdigest()


# --- Stufen ----------------------------------------------------------------------------------------------------

Ergebnisse = dict[str, tuple[str, str, str, dict[str, Any]]]


def _erfassen(lauf: _Lauf, dokumente: list[str]) -> Ergebnisse:
    """Stufe 1: Dokument da? Ausgenommen sind Nicht-PDF, Sammlungen (`.fest`), Archiv und Steuerordner. Bilder (JPG,
    PNG, TIFF, HEIC) werden vorher zu PDFs umgewandelt (03-05r, `ablage_umwandeln`); ohne Wandler bleiben sie
    `nicht_pdf` (mit Zusatz `umwandeln`)."""
    umgewandelt = _umwandeln(lauf, dokumente)
    fest = ab.Fest(lauf.wurzel)
    aus: Ergebnisse = {}
    for dokument in dokumente:
        x = lauf.aktuell(dokument)
        rev = revision("erfassen", lauf, dokument, x)
        if x is None and ausgelagert(lauf.sicht, dokument):
            aus[dokument] = (NICHT_NOETIG, "duplikat", rev, {})      # 03-05o: lokal ausgelagert oder entfernt
            continue
        if x is None:
            aus[dokument] = (FEHLER, "fehlt", rev, {})
            continue
        pfad, oben = x["pfad"], _oben(x["pfad"])
        extra = umgewandelt.get(dokument, {})
        grund = ""
        if oben == lauf.archiv:
            grund = "duplikat" if dokument in lauf.duplikat else "archiv"
        elif oben == lauf.steuer:
            grund = "steuer"                     # Steuerweg offen (F3): nie Quelle
        elif not pfad.lower().endswith(".pdf"):
            grund = "nicht_pdf"
        elif fest.unter(pfad):
            grund = "fest"
        elif not x["sha256"]:
            aus[dokument] = (FEHLER, "ohne_inhalt", rev, extra)
            continue
        if grund:
            aus[dokument] = (NICHT_NOETIG, grund, rev, extra)
        elif extra.get("umwandeln") == "umgewandelt":
            aus[dokument] = (ERLEDIGT, "", rev, extra)
        else:
            aus[dokument] = (NICHT_NOETIG if lauf.wie_vorher(dokument, "erfassen", rev) else ERLEDIGT, "", rev, {})
    return aus


UMWANDELN_ZAHLEN = ("umgewandelt_jpg", "umgewandelt_png", "umgewandelt_tiff", "umgewandelt_heic",
                    "heic_ohne_wandler", "umwandeln_ohne_wandler", "umwandeln_fehler")


def _umwandeln(lauf: _Lauf, dokumente: list[str]) -> dict[str, dict[str, Any]]:
    """Bilder im Umfang → je ein PDF (03-05r): bauen im Arbeitsbereich, eine Gruppe `umwandeln` je Bild ueber
    `anwenden` (Original nach `originale/`, Bild nach `<Archiv>/umgewandelt/`), Ereignis `umgewandelt`. Nie zwei Bilder
    in ein PDF; ein fehlender Wandler oder ein unlesbares Bild laesst die Datei, wie sie ist. Rueckgabe je Dokument
    der Zusatz fuer `kette` (`umwandeln`: umgewandelt | heic_ohne_wandler | ohne_wandler | fehler, `endung`)."""
    import ablage_umwandeln as aw

    kandidaten = []
    for dokument in dokumente:
        x = lauf.aktuell(dokument)
        if x is None or not x["sha256"] or x["konflikt"] or _oben(x["pfad"]) in (lauf.archiv, lauf.steuer) \
                or not aw.ist_bild(x["pfad"]):
            continue
        kandidaten.append((dokument, x))
    if not kandidaten:
        return {}
    ordner = aw.bauordner(lauf.bereich)
    aus: dict[str, dict[str, Any]] = {}
    gruppen, je_gruppe, belegt = [], {}, set()
    for nr, (dokument, x) in enumerate(kandidaten):
        endung = aw.endung(x["pfad"])
        bau = ordner / f"{nr:05d}"
        af.lege_arbeitsordner_an(bau)
        kopie = bau / f"bild{os.path.splitext(x['pfad'])[1].lower()}"
        try:
            with open(um._innen(lauf.wurzel, x["pfad"]), "rb") as quelle, open(kopie, "wb") as ziel:
                ziel.write(quelle.read())
            if um.inhalt_sha(kopie, False) != x["sha256"]:
                raise aw.WandelFehler("veraendert")
            pdf = aw.bild_zu_pdf(kopie, bau / "umgewandelt.pdf")
        except aw.OhneWandler:
            aus[dokument] = {"umwandeln": "heic_ohne_wandler" if endung == "heic" else "ohne_wandler",
                             "endung": endung}
            continue
        except (aw.WandelFehler, OSError, um.Abgewiesen):
            aus[dokument] = {"umwandeln": "fehler", "endung": endung}
            continue
        g = aw.gruppe(x, pdf, lauf.bereich, lauf.wurzel, lauf.archiv, belegt)
        gruppen.append(g)
        je_gruppe[g["id"]] = (dokument, x, endung, g["schritte"][1]["sha256"])
    if gruppen:
        lauf.anwenden(aw.vorschlag(lauf.wurzel, lauf.bereich, gruppen))
        eintraege = []
        for kennung, (dokument, x, endung, sha_pdf) in je_gruppe.items():
            if (lauf.gruppen.get(kennung) or {}).get("ergebnis") == "angewendet":
                aus[dokument] = {"umwandeln": "umgewandelt", "endung": endung, "gruppe": kennung}
                eintraege.append({"dokument": dokument, "exemplar": x["exemplar"], "sha_bild": x["sha256"],
                                  "sha_pdf": sha_pdf, "endung": endung, "gruppe": kennung,
                                  "werkzeug": "sips+img2pdf" if endung == "heic" else "img2pdf"})
            else:
                aus[dokument] = {"umwandeln": "fehler", "endung": endung, "gruppe": kennung}
        aw.merke(lauf.bereich, eintraege)
        lauf.lade()
    return aus


def umwandeln_zahlen(kette: dict[str, dict[str, dict[str, Any]]], menge: list[str]) -> Counter:
    """Zaehler der Umwandlung in diesem Durchlauf aus `kette` erfassen (nur Zahlen)."""
    zahlen: Counter = Counter()
    for dokument in menge:
        d = kette[dokument].get("erfassen") or {}
        wie = d.get("umwandeln")
        if wie == "umgewandelt":
            zahlen[f"umgewandelt_{d.get('endung')}"] += 1
        elif wie == "heic_ohne_wandler":
            zahlen["heic_ohne_wandler"] += 1
        elif wie == "ohne_wandler":
            zahlen["umwandeln_ohne_wandler"] += 1
        elif wie == "fehler":
            zahlen["umwandeln_fehler"] += 1
    return zahlen


def umwandeln_zeile(zahlen: Counter) -> str | None:
    """`Umwandeln: umgewandelt_jpg=… …` (nur Felder ungleich 0); None, wenn es keine Bilder gab."""
    teile = [f"{k}={zahlen[k]}" for k in UMWANDELN_ZAHLEN if zahlen[k]]
    return "Umwandeln: " + " ".join(teile) if teile else None


def rohlesung_zeile(zahlen: Counter) -> str | None:
    """03-05s: `Rohlesung: neu=… dateien=… mb=… fehler=…` (neu und fehler in diesem Lauf, dateien und mb Bestand
    unter `lesungen/`); None, wenn in diesem Lauf nichts gelesen wurde."""
    if not (zahlen["neu"] or zahlen["fehler"]):
        return None
    return (f"Rohlesung: neu={zahlen['neu']} dateien={zahlen['dateien']} mb={zahlen['bytes'] / 1e6:.2f} "
            f"fehler={zahlen['fehler']}")


def _aufbereiten(lauf: _Lauf, dokumente: list[str]) -> Ergebnisse:
    """Stufe 2: nur wo der Stand fehlt oder offen ist, `aufbereiten` je oberstem Ordner."""
    stand = lauf.stand()

    def offen(x: dict[str, Any]) -> bool:
        e = stand.get(x["sha256"])
        return e is None or (bool(e.get("offen")) and e.get("gruppe") != "fehler")

    fehlend = {d for d in dokumente if offen(lauf.lese(d))}          # 03-05m L-11: gebaute Fassung nie neu lesen
    for oben in sorted({_oben(lauf.aktuell(d)["pfad"]) for d in fehlend}):
        ab.aufbereiten(lauf.wurzel, oben, lauf.basis, lauf.umzug)
    if fehlend:
        stand = lauf.stand()
        lauf.lade()
    aus: Ergebnisse = {}
    for dokument in dokumente:
        x = lauf.lese(dokument)
        rev = revision("aufbereiten", lauf, dokument, x)
        e = stand.get(x["sha256"])
        if e is not None and e.get("gruppe") == "fehler":
            aus[dokument] = (FEHLER, "aufbereiten", rev, {})
        elif e is None or e.get("offen"):
            aus[dokument] = (FEHLER, "nicht_aufbereitet", rev, {})
        else:
            aus[dokument] = (ERLEDIGT if dokument in fehlend else NICHT_NOETIG, "", rev, {})
    return aus


def _rang(x: dict[str, Any]) -> tuple:
    """Behalten wird das Exemplar am besten Ort (Themenordner vor Sonderordner vor Unklar, ablage_doppelte), dann
    nach dem Rang des Umzugs (eigener Ordner, kein Scan-Name, kuerzerer Pfad)."""
    return (-ad._ort(x["pfad"]), *um._vorrang({"pfad": x["pfad"]}))


def _duplikate(lauf: _Lauf, dokumente: list[str]) -> Ergebnisse:
    """Stufe 3: bytegleiche Exemplare (ausserhalb des Archivs) ohne Schalter weg (L-8). Seit 03-05o O-4
    (Hauptsitzung 2026-11-29) derselbe Weg wie inhaltsgleiche: Gruppe `doppelt_lokal`, Kopie lokal, 30 Tage holbar,
    dann entfernt; nicht mehr nach `<Archiv>/doppelt/`. Der Altbestand dort bleibt, wie er ist."""
    je_sha: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for x in lauf.sicht.aktuelle():
        if x["sha256"] and not x["konflikt"] and _oben(x["pfad"]) != lauf.archiv:
            je_sha[x["sha256"]].append(x)
    aus: Ergebnisse = {}
    gruppen: list[dict[str, Any]] = []
    je_dokument: dict[str, tuple[str, str]] = {}
    for dokument in dokumente:
        x = lauf.aktuell(dokument)
        rev = revision("duplikate", lauf, dokument, x)
        if x is None and ausgelagert(lauf.sicht, dokument):
            aus[dokument] = (ERLEDIGT, "", rev, {})      # nach einem Halt in dieser Stufe schon ausgelagert (O-4)
            continue
        if x is None:
            aus[dokument] = (FEHLER, "fehlt", rev, {})
            continue
        if _oben(x["pfad"]) == lauf.archiv and x["exemplar"] in lauf.archiviert:
            aus[dokument] = (ERLEDIGT, "", rev, {})      # nach einem Halt in dieser Stufe schon archiviert
            continue
        gleich = je_sha.get(x["sha256"], [])
        behalten = min(gleich, key=_rang) if len(gleich) > 1 else x
        if behalten["exemplar"] == x["exemplar"]:
            aus[dokument] = (NICHT_NOETIG, "behalten" if len(gleich) > 1 else "", rev, {})
            continue
        kennung = os.urandom(16).hex()
        gruppen.append(_auslagern_gruppe(kennung, behalten, x, dokument, "doppelt_bytegleich"))
        je_dokument[dokument] = (kennung, rev)
    if gruppen:
        inventare = [e["id"] for e in lauf.liste if e["art"] == "inventarstand"]
        datei = aa.schreibe_vorschlag(lauf.bereich, {
            "schema": aa.SCHEMA_VORSCHLAG, "art": "doppelt_lokal", "wurzel": str(lauf.wurzel),
            "wurzel_id": lauf.bereich.name,
            "umfang": sorted({p.split("/", 1)[0] for g in gruppen
                              for p in (g["schritte"][0]["alt"], g["behalten"]["pfad"])}),
            "codestand": ae.codestand(), "modell": "", "erstellt_ns": time.time_ns(),
            "inventar_ereignis": inventare[-1] if inventare else None, "kennzahl": None, "gruppen": gruppen})
        lauf.anwenden(datei)
        for dokument, (kennung, rev) in je_dokument.items():
            aus[dokument] = lauf.gruppe(kennung, rev, {"gruppe": kennung}) or (FEHLER, "nicht_angewendet", rev, {})
    return aus


def ausgelagert(sicht: ae.Sicht, dokument: str) -> bool:
    """Liegt eine Version des Dokuments als inhaltsgleiches Duplikat lokal (oder wurde dort entfernt)?"""
    return any((x := sicht.x.get(v)) and x.get("ausgelagert") and not x.get("zurueckgeholt") and x["fehlt"]
               for v in sicht.versionen(dokument))


def _duplikate_inhalt(lauf: _Lauf, dokumente: list[str]) -> Ergebnisse:
    """Stufe nach den Feldern (03-05o): inhaltsgleiche Duplikate nach `ad.inhaltsgleich_nach_feldern`, ohne Modell.

    Kandidaten sind alle aktuellen, aufbereiteten Dokumente ausserhalb von Archiv und Steuerordner (Bestand und
    Menge); ausgelagert wird nur aus der Menge dieses Laufs. Die zweite Kopie geht je Dokument als Gruppe
    `doppelt_lokal` ueber `anwenden` in den Arbeitsbereich (30 Tage holbar). Nur zurueckgeholte Dokumente schuetzen
    (O-5 seit 2026-12-01: «ich will nicht selber entscheiden und es soll die beste Version behalten und
    verbessern»); je Gruppe bleibt die beste Fassung (`ad.inhaltsgleiche_gruppen`), Nutzer-Bestaetigungen der
    ausgelagerten gehen auf sie ueber (`_uebertrage`), danach benennt und verbessert die Kette sie wie jedes Dokument.
    """
    stand = lauf.stand()
    eingaben = ab.eingaben_aus_sicht(lauf.sicht, lauf.orte, lauf.struktur)
    vh, _neu = ab.vereinheitlichung(lauf.sicht, eingaben.values())
    alter = {e["daten"]["exemplar"]: e["ns"] for e in lauf.liste if e["art"] == "exemplar_neu"}
    kandidaten: dict[str, dict[str, Any]] = {}
    inhalte: dict[str, tuple[dict[str, Any], str]] = {}
    for d, e in eingaben.items():
        x = lauf.aktuell(d)
        if x is None or x["konflikt"] or not x["sha256"] or _oben(x["pfad"]) in (lauf.archiv, lauf.steuer):
            continue
        lx = lauf.lese(d) or x                     # 03-05m L-11: Stand und Merkmal der gelesenen Version
        eintrag = stand.get(lx["sha256"])
        if not eintrag or eintrag.get("offen") or not eintrag.get("seiten") or eintrag.get("gruppe") == "fehler":
            continue
        firma = vh.firma(e.felder.get("absender"))
        kandidaten[d] = {"felder": e.felder, "absender_id": firma[0] if firma else "", "urteil": e.urteil,
                         "pfad": x["pfad"], "x": x, "lx": lx, "alter": alter.get(lauf.sicht.versionen(d)[0], 0)}
        inhalte[lx["sha256"]] = (eintrag, lx["pfad"])
    menge = set(dokumente)
    bloecke = Counter((k["absender_id"], ad._ziffern(k["felder"].get("datum"))) for k in kandidaten.values())
    noetig = {d for d, k in kandidaten.items()
              if k["absender_id"] and bloecke[(k["absender_id"], ad._ziffern(k["felder"].get("datum")))] > 1}
    kandidaten = {d: k for d, k in kandidaten.items() if d in noetig}
    with ae.Schreiber(lauf.bereich, lauf.bereich.name, "durchlauf", {"durchlauf": lauf.lauf,
                                                                     "stufe": "duplikate_inhalt"}) as s:
        merkmale = ad.merkmale_fuer(lauf.wurzel, lauf.bereich, lauf.liste,
                                    {k["lx"]["sha256"]: inhalte[k["lx"]["sha256"]] for k in kandidaten.values()}, s)
    for k in kandidaten.values():
        k["merkmal"] = merkmale[k["lx"]["sha256"]]
    zurueck = {d for d in kandidaten
               if any((lauf.sicht.x.get(v) or {}).get("zurueckgeholt") for v in lauf.sicht.versionen(d))}
    gruppen_roh, zahlen = ad.inhaltsgleiche_gruppen(kandidaten, menge, zurueck, ab.heute())
    lauf.duplikate_zahlen = zahlen
    bis = jetzt_ns() + DUPLIKAT_FRIST_TAGE * 24 * 3600 * 10**9
    gruppen: list[dict[str, Any]] = []
    je_dokument: dict[str, str] = {}
    grund_von: dict[str, str] = {}
    for behalten, weg, alle in gruppen_roh:
        for d in alle:
            grund_von.setdefault(d, "geschuetzt" if not behalten else "behalten")
        if not behalten:
            continue
        b = kandidaten[behalten]["x"]
        for d in weg:
            kennung = os.urandom(16).hex()
            gruppen.append(_auslagern_gruppe(kennung, b, kandidaten[d]["x"], d, "doppelt_inhalt", bis))
            je_dokument[d] = kennung
    if gruppen:
        inventare = [e["id"] for e in lauf.liste if e["art"] == "inventarstand"]
        datei = aa.schreibe_vorschlag(lauf.bereich, {
            "schema": aa.SCHEMA_VORSCHLAG, "art": "doppelt_lokal", "wurzel": str(lauf.wurzel),
            "wurzel_id": lauf.bereich.name,
            "umfang": sorted({p.split("/", 1)[0] for g in gruppen
                              for p in (g["schritte"][0]["alt"], g["behalten"]["pfad"])}),
            "codestand": ae.codestand(), "modell": "", "erstellt_ns": time.time_ns(),
            "inventar_ereignis": inventare[-1] if inventare else None, "kennzahl": None, "gruppen": gruppen})
        lauf.anwenden(datei)
        zahlen.update(_uebertrage(lauf, gruppen_roh, je_dokument))
    aus: Ergebnisse = {}
    for dokument in dokumente:
        rev = revision("duplikate_inhalt", lauf, dokument, kandidaten.get(dokument, {}).get("x"))
        if dokument not in je_dokument and lauf.aktuell(dokument) is None and ausgelagert(lauf.sicht, dokument):
            aus[dokument] = (ERLEDIGT, "", rev, {})      # nach einem Halt in dieser Stufe schon ausgelagert
        elif dokument in je_dokument:
            kennung = je_dokument[dokument]
            aus[dokument] = lauf.gruppe(kennung, rev, {"gruppe": kennung}) or (FEHLER, "nicht_angewendet", rev, {})
        else:
            aus[dokument] = (NICHT_NOETIG, grund_von.get(dokument, ""), rev, {})
    return aus


def _uebertrage(lauf: _Lauf, gruppen_roh: list[tuple[str, list[str], list[str]]],
                je_dokument: dict[str, str]) -> Counter:
    """Nutzer-Bestaetigungen (`ae.BESTAETIGTE_FELDER`) der in diesem Lauf ausgelagerten Fassungen gehen auf die
    behaltene ueber (2026-12-01): je Feld gilt die neueste Bestaetigung der Gruppe, der Name ohne
    Kollisions-Suffix (`ad.ohne_kollision`). Ereignis `bestaetigung` mit `wie` `UEBERTRAG_WIE`, `korrektur` false
    (keine neue Korrektur fuers Lernen), `quelle_bestaetigung` die ID der Quelle. Zaehler `uebertragen` (Dokumente),
    `uebertrag_abweichend` (Felder mit verschiedenen Werten in der Gruppe)."""
    zahlen: Counter = Counter()
    stelle = {e["id"]: i for i, e in enumerate(lauf.liste)}
    neu: list[dict[str, Any]] = []
    for behalten, weg, _alle in gruppen_roh:
        x = lauf.aktuell(behalten) if behalten else None
        draussen = [d for d in weg if (lauf.gruppen.get(je_dokument.get(d, "")) or {}).get("ergebnis") == "angewendet"]
        if x is None or not draussen:
            continue
        eigen = lauf.sicht.bestaetigungen(behalten)
        geschrieben = False
        for feld in ae.BESTAETIGTE_FELDER:
            kand = [(stelle.get(b["id"], -1), b) for d in (behalten, *draussen)
                    if (b := lauf.sicht.bestaetigungen(d).get(feld))]
            if not kand:
                continue
            def wert_von(b: dict[str, Any], feld: str = feld) -> str:
                wert = str(b.get("wert") or "")
                return ad.ohne_kollision(wert) if feld == "name" else wert
            zahlen["uebertrag_abweichend"] += len({wert_von(b) for _s, b in kand}) > 1
            quelle = max(kand, key=lambda t: t[0])[1]
            wert = wert_von(quelle)
            if feld in eigen and str(eigen[feld].get("wert") or "") == wert:
                continue
            neu.append({"dokument": behalten, "exemplar": x["exemplar"], "feld": feld, "wert": wert,
                        "wie": UEBERTRAG_WIE, "korrektur": False, "ereignis": None,
                        "quelle_bestaetigung": quelle["id"]})
            geschrieben = True
        zahlen["uebertragen"] += geschrieben
    if neu:
        with ae.Schreiber(lauf.bereich, lauf.bereich.name, "durchlauf", {"durchlauf": lauf.lauf,
                                                                         "stufe": "duplikate_inhalt"}) as s:
            for daten in neu:
                s.schreibe("bestaetigung", daten)
        lauf.lade()
    return zahlen


def kollisionen(sicht: ae.Sicht, menge: list[str]) -> int:
    """Dokumente der Menge, deren Name `<Stamm>-N.pdf` ist, waehrend im selben Ordner `<Stamm>.pdf` aktuell liegt."""
    belegt = {um.nfc(x["pfad"]).casefold() for x in sicht.aktuelle()}
    zahl = 0
    for dokument in menge:
        x = next((sicht.x[v] for v in reversed(sicht.versionen(dokument))
                  if v in sicht.x and not sicht.x[v]["fehlt"]), None)
        if x is None:
            continue
        ordner, _, name = um.nfc(x["pfad"]).rpartition("/")
        stamm = ad.ohne_kollision(name)
        zahl += stamm != name and f"{ordner}/{stamm}".casefold() in belegt
    return zahl


def _auslagern_gruppe(kennung: str, b: dict[str, Any], x: dict[str, Any], dokument: str, art: str,
                      bis: int | None = None) -> dict[str, Any]:
    """Eine Gruppe `doppelt_lokal` (03-05o): die zweite Kopie `x` nach `doppelt-lokal/<sha256>.pdf`, behalten `b`.
    `art` (doppelt_bytegleich | doppelt_inhalt) steht im Zusatz; `bis` = jetzt + `DUPLIKAT_FRIST_TAGE`."""
    bis = jetzt_ns() + DUPLIKAT_FRIST_TAGE * 24 * 3600 * 10**9 if bis is None else bis
    return {"id": kennung, "art": "doppelt_lokal",
            "behalten": {"exemplar": b["exemplar"], "pfad": b["pfad"], "sha256": b["sha256"]},
            "schritte": [{"op": "auslagern", "exemplar": x["exemplar"], "alt": x["pfad"],
                          "neu": f"{aa.LOKAL}/{x['sha256']}.pdf", "sha256": x["sha256"],
                          "groesse": int(x["groesse"] or 0), "grund": "doppelt_lokal",
                          "zusatz": {"behalten": b["pfad"], "behalten_exemplar": b["exemplar"],
                                     "behalten_sha256": b["sha256"], "bis_ns": bis, "dokument": dokument,
                                     "duplikat": art, "herkunft": "werkzeug"}}],
            "soll": [{"pfad": b["pfad"], "sha256": b["sha256"]}], "nicht_mehr": [{"pfad": x["pfad"]}]}


def duplikate_zeile(zahlen: Counter) -> str:
    return "Duplikate: " + " ".join(f"{k}={zahlen[k]}" for k in DUPLIKATE_ZAHLEN)


def aufraeumen(wurzel: Path | str, basis: Path, umzug: Path, jetzt: int | None = None,
               melde: Callable[[str], None] | None = None) -> Counter:
    """Befehl `aufraeumen-duplikate WURZEL` (03-05o O-3) allein: unter der Sperre des Durchlaufs, ohne Inventar
    (das behaltene Exemplar wird an seinem Ort geprueft); Ausgabe nur die Zeile `Duplikate:`."""
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    umzug_ = um._arbeit(umzug)
    um.binde_umzug(umzug_, wurzel)
    sperre = bereich / SPERRE
    if not sperre.is_dir():
        af.lege_arbeitsordner_an(sperre)
    with auf._nur_ein_lauf(sperre):
        ae.nachtragen(bereich, umzug_, wurzel)
        zahlen = ad.aufraeumen(wurzel, bereich, umzug_, jetzt_ns() if jetzt is None else jetzt)
        ae.nachtragen(bereich, umzug_, wurzel)
    if melde is not None:
        melde(duplikate_zeile(zahlen))
    return zahlen


def _felder(lauf: _Lauf, dokumente: list[str]) -> Ergebnisse:
    """Stufe 4: Felder nur, wo die Revision neu ist; vorhandene Felder werden uebernommen (kein Modellaufruf)."""
    aus: Ergebnisse = {}
    rechnen: dict[str, tuple[str, str]] = {}
    for dokument in dokumente:
        x = lauf.lese(dokument)                   # 03-05m L-11: die gelesene Version, nie die gebaute Fassung
        rev = revision("felder", lauf, dokument, x)
        if lauf.wie_vorher(dokument, "felder", rev):
            aus[dokument] = (NICHT_NOETIG, "", rev, {})
            continue
        vorher = lauf.frueher[dokument].get("felder")
        gespeichert = ab.gespeichertes_ergebnis(lauf.sicht, dokument, x["sha256"])
        if gespeichert is not None:
            benennen = lauf.sicht.stufen(dokument).get("benennen") or []
            neuer = bool(benennen) and (vorher is None or benennen[0]["ns"] > vorher["ns"])
            if neuer:                            # z. B. nach einem Abbruch mitten in dieser Stufe
                aus[dokument] = (NICHT_NOETIG, "vorhanden", rev, {})
                continue
        if vorher is None and x["herkunft"] in ab.BENANNT:
            if lauf.sicht.felder(dokument) is not None:
                aus[dokument] = (NICHT_NOETIG, "vorhanden", rev, {})
                continue
            if x["herkunft"] != "nutzer":
                aus[dokument] = (NICHT_NOETIG, "ohne_felder", rev, {})
                continue
        rechnen[x["exemplar"]] = (dokument, rev)
    if rechnen:
        ergebnisse = ab.felder_rechnen(lauf.wurzel, lauf.basis, lauf.umzug, set(rechnen))
        lauf.lade()
        for dokument, rev in rechnen.values():
            r = ergebnisse.get(dokument) or {"fehler": "nicht_gerechnet"}
            aus[dokument] = (FEHLER, r["fehler"], rev, {}) if "fehler" in r else (ERLEDIGT, r["urteil"], rev, {})
    return aus


def _entscheidung(lauf: _Lauf, dokumente: list[str]) -> Ergebnisse:
    """Stufe 5: Name, Ort, Markierungen ueber `vorschlag` (ohne neu zu rechnen); Nacharbeit ruht (L-5)."""
    aus: Ergebnisse = {}
    auswahl: dict[str, tuple[str, str]] = {}
    for dokument in dokumente:
        x = lauf.aktuell(dokument)
        rev = revision("entscheidung", lauf, dokument, x)
        vorher = lauf.frueher[dokument].get("entscheidung")
        if vorher and (vorher["ergebnis"].startswith(DAUERHAFT + ":")
                       or vorher.get("revision") == rev and ist_nacharbeit(vorher["ergebnis"])):
            aus[dokument] = (vorher["ergebnis"], "ruht", rev, {"versuche": versuche_von(vorher)})
            continue                                        # kein Modellaufruf, Ergebnis bleibt
        if lauf.wie_vorher(dokument, "entscheidung", rev):
            aus[dokument] = (NICHT_NOETIG, "", rev, {})
            continue
        auswahl[x["exemplar"]] = (dokument, rev)
    if not auswahl:
        return aus
    meldung: dict[str, dict[str, Any]] = {}
    felder_id = {d: (lauf.sicht.felder_ereignis(d) or {}).get("id") for d, _r in auswahl.values()}
    wahl_vorher = {d: str(v["modellwahl"]) for d, _r in auswahl.values()
                   if (v := lauf.frueher[d].get("entscheidung")) and v.get("modellwahl")
                   and v.get("felder_id") == felder_id[d] and v.get("modell") == auf.MODELL}
    datei, _kennzahl = ab.vorschlag(lauf.wurzel, None, lauf.basis, lauf.umzug, auswahl=set(auswahl),
                                    neu_rechnen=False, ergebnisse=meldung, inventar_umfang=lauf.inventar_umfang,
                                    wahl_vorher=wahl_vorher, angleichen=True)
    # 03-05g: Markierung steuerrelevant aus den gespeicherten Feldern, ohne Modell; aendert weder Name noch Ort
    lauf.steuer_zahlen.update(ab.markiere_steuer(lauf.wurzel, lauf.basis, {d for d, _r in auswahl.values()}))
    lauf.lade()
    for dokument, rev in auswahl.values():
        m = meldung.get(dokument) or {}
        lage = m.get("lage")
        lauf.angleichung_zahlen["unklar"] += bool(m.get("angleichung_unklar"))
        if lage in ("gruppe", "unveraendert", "ziel_fest"):
            ergebnis, versuche = nach_versuchen(lauf.frueher[dokument].get("entscheidung"), m["nacharbeit"]) \
                if m.get("nacharbeit") else (ERLEDIGT, 0)
            extra = {**({"versuche": versuche} if versuche else {}), "gruppe": m.get("gruppe"), "ziel": m.get("ziel"),
                     "vorschlag": datei.name if datei is not None and m.get("gruppe") else None,
                     **({"modellwahl": m["modellwahl"], "felder_id": felder_id[dokument], "modell": auf.MODELL}
                        if m.get("modellwahl") else {}),           # 03-05n: Ordnerwahl wiederverwenden
                     **({"angleichung": m["angleichung"]} if m.get("angleichung") else {})}
            aus[dokument] = (ergebnis, "" if lage == "gruppe" else lage, rev, extra)
        elif lage in ("ohne_felder", "auswahlordner"):
            aus[dokument] = (NICHT_NOETIG, lage, rev, {})
        else:
            aus[dokument] = (FEHLER, lage or "nicht_entschieden", rev, {})
    return aus


def soll_pfad(lauf: _Lauf, dokument: str) -> str | None:
    """Der Soll-Pfad nach der Entscheidung (03-05m): das Ziel der neuesten Entscheidung, solange ihre Gruppe noch
    nicht angewendet ist, sonst der heutige Pfad."""
    x = lauf.aktuell(dokument)
    if x is None:
        return None
    m = lauf.entscheidungen.get(dokument)
    if m and m.get("gruppe") and m.get("ziel") and m["gruppe"] not in lauf.gruppen:
        return str(m["ziel"])
    return str(x["pfad"])


NICHT_VERBESSERN = ("ohne_felder", "auswahlordner", "ziel_fest", "fest")      # Lage der Entscheidung ohne Stufe 6


def _verbessern(lauf: _Lauf, dokumente: list[str]) -> Ergebnisse:
    """Stufe 6 (03-05m F-1, L-10): die neue Fassung im Arbeitsbereich bauen und pruefen, nichts unter der Wurzel.

    Nur entschiedene Dokumente ausserhalb der Nacharbeit; der Soll-Pfad (`soll_pfad`) gibt den Titel der Metadaten.
    Was `av.auswahl` je Klasse entscheidet, gilt unveraendert (`av.bearbeite`: Scan und `schon_ocr` gebaut, digital
    hoechstens `nur_metadaten`). Ergebnis `erledigt` mit {soll, fassung, sha_neu, pruefung} oder
    `nicht_noetig:<grund>`; ein Baufehler laesst das Dokument, wie es ist (Grund `bau_fehler`)."""
    aus: Ergebnisse = {}
    fehlt = av.fehlende_werkzeuge()
    benannt = av.benannte(lauf.sicht)
    umgewandelt = av._umgewandelte(lauf.bereich)
    stand = lauf.stand()
    gesehen: set[str] = set()
    for nr, dokument in enumerate(dokumente):
        x = lauf.aktuell(dokument)
        rev = revision("verbessern", lauf, dokument, x)
        e = lauf.kette[dokument].get("entscheidung") or {}
        vorher_e = lauf.frueher[dokument].get("entscheidung") or {}
        lage = str(e.get("grund") or (vorher_e.get("grund") if e.get("ergebnis") == NICHT_NOETIG else "") or "")
        if ist_nacharbeit(str(e.get("ergebnis") or "")):
            aus[dokument] = (NICHT_NOETIG, NACHARBEIT, rev, {})
            continue
        if e.get("ergebnis") not in (ERLEDIGT, NICHT_NOETIG) or x is None:
            aus[dokument] = (NICHT_NOETIG, "nicht_entschieden", rev, {})
            continue
        if lage in NICHT_VERBESSERN:
            aus[dokument] = (NICHT_NOETIG, lage, rev, {})
            continue
        vorher = lauf.frueher[dokument].get("verbessern")
        if vorher and vorher.get("revision") == rev and (vorher["ergebnis"] == NICHT_NOETIG or (
                vorher["ergebnis"] == ERLEDIGT and vorher.get("sha_neu") == x["sha256"])):
            aus[dokument] = (NICHT_NOETIG, "", rev, {})
            continue
        grund = ""
        if fehlt:
            grund = "ohne_werkzeug"
        elif x["konflikt"]:
            grund = "konflikt"
        elif lauf.sicht.versionen(dokument)[-1] != x["exemplar"]:
            grund = "zurueckgenommen"            # je Datei zurueckgenommen: nie still erneut verbessern (W2)
        elif dokument not in benannt and x.get("herkunft") != "nutzer":
            grund = "nicht_benannt"
        if grund:
            aus[dokument] = (NICHT_NOETIG, grund, rev, {})
            continue
        soll = soll_pfad(lauf, dokument) or x["pfad"]
        kandidat = {**x, "angaben": av.angaben_fuer(lauf.sicht, dokument, soll)}
        try:
            if um.ist_platzhalter(os.lstat(um._innen(lauf.wurzel, x["pfad"]))):
                aus[dokument] = (NICHT_NOETIG, "platzhalter", rev, {})
                continue
        except (OSError, um.Abgewiesen):
            aus[dokument] = (FEHLER, "fehlt", rev, {})
            continue
        if lauf._bau is None:
            lauf._bau = av._neuer_ordner(lauf.bereich, "durchlauf")
        lx = lauf.lese(dokument) or x
        referenz = av.referenz_lesungen(lauf.sicht, lauf.bereich, x["sha256"], lx["sha256"])
        if dokument != x["exemplar"] and x["sha256"] not in umgewandelt:
            # schon verbessert: nur neue Metadaten (Namenskorrektur, anderer Soll-Name); ein zweiter Bau nur, wenn
            # die Schicht der heutigen Fassung unvollstaendig oder falsch ist (Plan B, 2026-12-01)
            if av.schicht_schlecht(um._innen(lauf.wurzel, x["pfad"]), referenz, lauf._bau / f"{nr:05d}-schicht"):
                kandidat["schon_verbessert"] = True
            elif not av._nachfuehren(lauf.wurzel, kandidat, lauf.sicht, dokument):
                aus[dokument] = (NICHT_NOETIG, "schon_verbessert", rev, {})
                continue
            else:
                kandidat["nur_metadaten"] = True
        try:
            erg = av.bearbeite(kandidat, lauf.wurzel, lauf._bau / f"{nr:05d}", False, None,
                               stand.get(x["sha256"]) or stand.get(lx["sha256"]), lauf.bereich / "seiten",
                               ziel=soll, referenz=referenz)
        except Exception:  # noqa: BLE001 - ein Baufehler laesst das Dokument, der Durchlauf geht weiter
            erg = {"grund": "bau_fehler"}
        lauf.verbessert_erg[dokument] = (kandidat, erg)
        if erg.get("grund") is not None or not erg.get("sha_neu"):
            aus[dokument] = (NICHT_NOETIG, str(erg.get("grund") or "ohne_fassung"), rev, {})
            continue
        if erg["sha_neu"] in gesehen:             # je neuer Inhalt hoechstens eine Veroeffentlichung
            erg["behalten"] = "gleicher_inhalt"
            aus[dokument] = (NICHT_NOETIG, "gleicher_inhalt", rev, {})
            continue
        gesehen.add(erg["sha_neu"])
        if lauf._werkzeugstand is None:
            lauf._werkzeugstand = av.werkzeugstand()
        pruefung = av.schreibe_pruefung(x, erg, lauf.bereich, lauf._werkzeugstand)
        aus[dokument] = (ERLEDIGT, "", rev, {
            "soll": soll, "fassung": str(Path(erg["neu"]).relative_to(lauf.bereich)), "sha_neu": erg["sha_neu"],
            "pruefung": pruefung, "werkzeugstand": lauf._werkzeugstand["modul"],
            "nur_metadaten": bool(erg.get("nur_metadaten"))})
    return aus


def _veroeffentlichen(lauf: _Lauf, dokumente: list[str]) -> Ergebnisse:
    """Stufe 7 (03-05m nach `verbessern`): je Dokument genau eine Gruppe ueber `anwenden` an den Soll-Ort.

    Ohne neue Fassung gilt die Gruppe `ablegen` der neuesten Entscheidung mit Vorschlag; mit neuer Fassung ersetzt
    eine Gruppe `verbessern` sie (Original ins Archiv und nach `originale/`, neue Fassung an den Soll-Pfad, Zusatz der
    Ablage uebernommen). Liegt das Dokument schon am Ziel (auch nach einem Absturz zwischen `anwenden` und `kette`),
    wird nichts mehr bewegt.
    """
    aus: Ergebnisse = {}
    offen: dict[str, list[tuple[str, dict[str, Any], bool]]] = defaultdict(list)
    neu: list[tuple[str, dict[str, Any], dict[str, Any] | None]] = []

    def bewerte(dokument: str, m: dict[str, Any], frisch: bool) -> tuple[str, str, str, dict] | None:
        rev, extra = str(m.get("revision") or ""), {"gruppe": m["gruppe"]}
        x = lauf.aktuell(dokument)
        if x is not None and um.nfc(x["pfad"]) == um.nfc(str(m.get("ziel"))):
            return (ERLEDIGT if frisch else NICHT_NOETIG), "", rev, extra
        ergebnis = lauf.gruppe(m["gruppe"], rev, extra)
        if ergebnis is not None and ergebnis[0] == ERLEDIGT:   # angewendet, aber nicht (mehr) am Ziel
            return (FEHLER, "soll_abweichung", rev, extra) if frisch else (NICHT_NOETIG, "", rev, extra)
        return ergebnis

    for dokument in dokumente:
        jetzt = lauf.kette[dokument].get("entscheidung") or {}
        m = lauf.entscheidungen.get(dokument)
        frisch = "vorschlag" in jetzt
        v = lauf.kette[dokument].get("verbessern") or {}
        if v.get("ergebnis") == ERLEDIGT and v.get("sha_neu"):
            x = lauf.aktuell(dokument)
            if x is not None and x["sha256"] == v["sha_neu"] and um.nfc(x["pfad"]) == um.nfc(str(v["soll"])):
                aus[dokument] = (ERLEDIGT, "", str(v.get("revision") or ""), {"art": av.ART})   # vor dem Absturz
                continue
            fassung = lauf.bereich / str(v.get("fassung") or "-")
            if x is not None and fassung.is_file() and um.inhalt_sha(fassung, False) == v["sha_neu"]:
                anstehend = m if m and m.get("gruppe") and m["gruppe"] not in lauf.gruppen else None
                neu.append((dokument, v, anstehend))
                continue
        if m is None or not m.get("gruppe"):
            aus[dokument] = (NICHT_NOETIG, "", str(jetzt.get("revision") or ""), {})
            continue
        ergebnis = bewerte(dokument, m, frisch)
        if ergebnis is None:
            offen[str(m["vorschlag"])].append((dokument, m, frisch))
        else:
            aus[dokument] = ergebnis
    if neu:
        datei, kennungen = _gemeinsamer_vorschlag(lauf, neu, offen)
        lauf.anwenden(datei)
        for dokument, v, _m in neu:
            x = lauf.aktuell(dokument)
            rev, extra = str(v.get("revision") or ""), {"gruppe": kennungen[dokument], "art": av.ART}
            if x is not None and x["sha256"] == v["sha_neu"] and um.nfc(x["pfad"]) == um.nfc(str(v["soll"])):
                aus[dokument] = (ERLEDIGT, "", rev, extra)
            else:
                aus[dokument] = lauf.gruppe(kennungen[dokument], rev, extra) or (FEHLER, "nicht_angewendet", rev, extra)
                if aus[dokument][0] == ERLEDIGT:
                    aus[dokument] = (FEHLER, "soll_abweichung", rev, extra)
        for liste in offen.values():
            for dokument, m, _frisch in liste:
                aus[dokument] = bewerte(dokument, m, True) or (FEHLER, "nicht_angewendet", str(m.get("revision")), {})
    else:
        for datei in sorted(offen):
            lauf.anwenden(lauf.bereich / aa.VORSCHLAEGE / datei)
            for dokument, m, _frisch in offen[datei]:
                aus[dokument] = bewerte(dokument, m, True) or (FEHLER, "nicht_angewendet", str(m.get("revision")), {})
    _merke_verbessern(lauf, {d: aus[d][3].get("gruppe") for d, _v, _m in neu if aus[d][0] == ERLEDIGT})
    _bestaetige_angleichung(lauf, dokumente)
    return aus


def _bestaetige_angleichung(lauf: _Lauf, dokumente: list[str]) -> None:
    """Nach dem Anwenden (03-05m, Freigabe 2026-12-01): je Dokument, dessen bestaetigter Name in der Stufe
    entscheidung angeglichen wurde und das jetzt unter dem angeglichenen Namen liegt, ein Ereignis `bestaetigung`
    (`wie` `ANGLEICHUNG_WIE`, `korrektur` wie die Vorgaengerin, `quelle_bestaetigung` ihre ID, `durchlauf` fuer
    `zurueck --lauf`). So zaehlt `referenz` den Namen weiter als bestaetigt bzw. korrigiert. Idempotent."""
    lauf.lade()
    neu: list[dict[str, Any]] = []
    for dokument in dokumente:
        m = lauf.entscheidungen.get(dokument) or {}
        a = m.get("angleichung")
        x = lauf.aktuell(dokument)
        if not a or x is None:
            continue
        name = posixpath.basename(x["pfad"])
        if ad.ohne_kollision(um.nfc(name)) != ad.ohne_kollision(um.nfc(str(a["name"]))):
            continue                                      # (noch) nicht angewendet: die Nutzer-Bestaetigung gilt
        b = lauf.sicht.bestaetigungen(dokument).get("name") or {}
        if um.nfc(str(b.get("wert") or "")) == um.nfc(name):
            continue
        neu.append({"dokument": dokument, "exemplar": x["exemplar"], "feld": "name", "wert": name,
                    "wie": ANGLEICHUNG_WIE, "korrektur": bool(a.get("korrektur")), "ereignis": None,
                    "quelle_bestaetigung": a.get("vorher"), "durchlauf": lauf.lauf})
        lauf.angleichung_zahlen["namen"] += 1
        lauf.angleichung_zahlen["absender"] += bool(a.get("absender"))
        lauf.angleichung_zahlen["titel"] += bool(a.get("titel"))
    if neu:
        with ae.Schreiber(lauf.bereich, lauf.bereich.name, "durchlauf", {"durchlauf": lauf.lauf,
                                                                         "stufe": "veroeffentlichen"}) as s:
            for daten in neu:
                s.schreibe("bestaetigung", daten)
        lauf.lade()


def angleichung_zeile(z: Counter) -> str:
    return "Angleichung: " + " ".join(f"{k}={z[k]}" for k in ANGLEICHUNG_ZAHLEN)


def _gemeinsamer_vorschlag(lauf: _Lauf, neu: list[tuple[str, dict[str, Any], dict[str, Any] | None]],
                           offen: dict[str, list[tuple[str, dict[str, Any], bool]]]) -> tuple[Path, dict[str, str]]:
    """Ein Vorschlag fuer Stufe 7 mit Fassungen (03-05m F-1): je Dokument mit neuer Fassung eine Gruppe `verbessern`
    (Zusatz der Ablage aus der Entscheidung), dazu die anstehenden Gruppen `ablegen` der uebrigen Dokumente aus den
    Vorschlaegen der Entscheidung. Art und Kennzahl des neuesten dieser Vorschlaege bleiben (Kennzahl-Halt)."""
    gewuenscht: dict[str, set[str]] = defaultdict(set)
    for _d, _v, m in neu:
        if m:
            gewuenscht[str(m["vorschlag"])].add(str(m["gruppe"]))
    for name, liste in offen.items():
        gewuenscht[name] |= {str(m["gruppe"]) for _d, m, _f in liste}
    quellen = {name: aa.gruppen_aus(lauf.bereich, name, ids) for name, ids in gewuenscht.items()}
    je_id = {g["id"]: g for _art, _k, gruppen_ in quellen.values() for g in gruppen_}

    def gruppe_aus(m: dict[str, Any]) -> dict[str, Any] | None:
        return je_id.get(str(m["gruppe"]))

    if lauf._werkzeugstand is None:
        lauf._werkzeugstand = av.werkzeugstand()
    belegt: set[str] = set()
    gruppen: list[dict[str, Any]] = []
    kennungen: dict[str, str] = {}
    for dokument, v, m in neu:
        x = lauf.aktuell(dokument)
        ablegen = gruppe_aus(m) if m else None
        zusatz = dict(ablegen["schritte"][0].get("zusatz") or {}) if ablegen else {}
        erg = {"sha_neu": v["sha_neu"], "neu": lauf.bereich / str(v["fassung"])}
        g = av._gruppe(x, erg, lauf.wurzel, lauf.bereich, lauf.archiv, belegt, lauf._werkzeugstand,
                       ziel=str(v["soll"]), pruefung=str(v.get("pruefung") or ""), zusatz=zusatz)
        gruppen.append(g)
        kennungen[dokument] = g["id"]
    art, kennzahl = av.ART, None
    for name in sorted(offen):
        for _dokument, m, _frisch in offen[name]:
            g = gruppe_aus(m)
            if g is not None:
                gruppen.append(g)
    for name in sorted(quellen):
        art, kennzahl = quellen[name][0], quellen[name][1]
    pfade = [p for g in gruppen for s in g["schritte"] for p in (s.get("alt"), s["neu"]) if p]
    inventare = [e["id"] for e in lauf.liste if e["art"] == "inventarstand"]
    datei = aa.schreibe_vorschlag(lauf.bereich, {
        "schema": aa.SCHEMA_VORSCHLAG, "art": art, "wurzel": str(lauf.wurzel), "wurzel_id": lauf.bereich.name,
        "umfang": sorted({um._teile(p)[0] for p in pfade}), "codestand": ae.codestand(), "modell": auf.MODELL,
        "erstellt_ns": time.time_ns(), "inventar_ereignis": inventare[-1] if inventare else None,
        "kennzahl": kennzahl, "gruppen": gruppen})
    return datei, kennungen


def _merke_verbessern(lauf: _Lauf, angewendet: dict[str, str | None]) -> None:
    """Nach Stufe 7: Messzeile `Verbessern:` und die Ereignisse wie beim Einzelbefehl (`messung` vorher/nachher,
    `rohlesung`, Leerseiten nur markiert), nur fuer die in diesem Prozess gebauten Dokumente."""
    if not lauf.verbessert_erg:
        return
    reihe = sorted(lauf.verbessert_erg)
    ergebnisse = [lauf.verbessert_erg[d] for d in reihe]
    ersetzt = {i for i, d in enumerate(reihe) if d in angewendet}
    av.messe(lauf.verbessern_zahlen, ergebnisse, ersetzt)
    av.merke_messung(lauf.bereich, ergebnisse, ersetzt)
    av.merke_rohlesungen(lauf.bereich, ergebnisse, ersetzt)
    av.merke_unsicher(lauf.bereich, ergebnisse, ersetzt)
    av.markiere_leerseiten(lauf.bereich, ergebnisse, ersetzt, False, lauf.verbessern_zahlen)
    lauf.verbessert_erg = {}


STUFE = {"erfassen": _erfassen, "aufbereiten": _aufbereiten, "duplikate": _duplikate, "felder": _felder,
         "duplikate_inhalt": _duplikate_inhalt,
         "entscheidung": _entscheidung, "verbessern": _verbessern, "veroeffentlichen": _veroeffentlichen}


# --- Durchlauf -------------------------------------------------------------------------------------------------

def _inhalt(sicht: ae.Sicht, rel: str) -> list[str]:
    """Dokumente mit einem aktuellen Exemplar unter REL, in Pfadfolge (L-1: alle Dateien, auch Nicht-PDF)."""
    umfang = af.Umfang.aus([rel])
    dokumente: list[str] = []
    for x in sorted(sicht.aktuelle(), key=lambda x: um.nfc(x["pfad"])):
        dokument = sicht.dokument(x["exemplar"])
        if umfang.enthaelt(x["pfad"]) and dokument not in dokumente:
            dokumente.append(dokument)
    return dokumente


def _menge(lauf: _Lauf, rel: str, ist_referenz: bool,
           stufen: tuple[str, ...] = STUFEN_KETTE) -> tuple[str, list[str], bool]:
    """(Durchlauf-ID, Dokumente, neu?): ein offener Durchlauf derselben Menge wird fortgesetzt (L-2)."""
    beendet = {e["daten"].get("durchlauf") for e in lauf.liste if e["art"] == "durchlauf_ende"}
    for e in reversed(lauf.liste):
        d = e["daten"]
        if e["art"] != "durchlauf" or e["id"] in beendet:
            continue
        if (ist_referenz and d.get("referenz") == rel) or \
                (not ist_referenz and d.get("referenz") is None and d.get("umfang") == [rel]):
            return e["id"], list(d["dokumente"]), False
    gespeichert = referenzmenge(lauf.liste, rel) if ist_referenz else None
    menge = gespeichert if gespeichert is not None else _inhalt(lauf.sicht, rel)
    if ist_referenz:
        umfang = sorted({rel} | {_oben(x["pfad"]) for x in map(lauf.aktuell, menge) if x is not None} - {""})
    else:
        umfang = [rel]
    with ae.Schreiber(lauf.bereich, lauf.bereich.name, "durchlauf", modell=auf.MODELL) as s:
        kennung = s.schreibe("durchlauf", {"umfang": umfang, "dokumente": menge,
                                           "referenz": rel if ist_referenz else None, "stufen": list(stufen),
                                           "codestand": ae.codestand(), "modell": auf.MODELL, **MARKE})
        if ist_referenz and gespeichert is None:
            s.schreibe("referenzmenge", {"name": rel, "dokumente": menge, "durchlauf": kennung})
    return kennung, menge, True


# --- Leere alte Ordner (03-05m Task 2) ----------------------------------------------------------------------------

AUFRAEUMEN_ZAHLEN = ("entfernt", "bleibt")


def aufraeumen_zeile(zahlen: Counter) -> str:
    return "Aufraeumen: " + " ".join(f"{k}={zahlen[k]}" for k in AUFRAEUMEN_ZAHLEN)


def _altordner(lauf: _Lauf, menge: list[str]) -> list[str]:
    """Kandidaten (L-12): jeder Ordner unterhalb eines obersten Ordners des Umfangs, in dem je eine Version eines
    Dokuments der Menge lag, dazu die alten Sonderordner dort; von innen nach aussen."""
    lauf.lade()
    umfang = next((e["daten"].get("umfang") or [] for e in lauf.liste if e["id"] == lauf.lauf), [])
    oben = {um.nfc(str(u)).split("/", 1)[0] for u in umfang}
    versionen = {v for d in menge for v in lauf.sicht.versionen(d)}
    ordner: set[str] = {f"{o}/{s}" for o in oben for s in ab.ALTE_SONDERORDNER}
    for e in lauf.liste:
        d = e["daten"]
        if e["art"] not in ("exemplar_neu", "exemplar_ort") or d.get("exemplar") not in versionen:
            continue
        for pfad in (d.get("pfad"), d.get("alt"), d.get("neu")):
            teile = um.nfc(str(pfad or "")).split("/")
            ordner.update("/".join(teile[:i]) for i in range(2, len(teile)))
    for d in menge:                                     # wo ein Dokument der Menge jetzt liegt, ist nicht leer
        teile = um.nfc(str((lauf.aktuell(d) or {}).get("pfad") or "")).split("/")
        ordner.difference_update("/".join(teile[:i]) for i in range(2, len(teile)))
    return sorted((o for o in ordner if o.split("/", 1)[0] in oben), key=lambda o: (-o.count("/"), o))


def aufraeumen_ordner(wurzel: Path | str, basis: Path, umzug: Path, kandidaten: list[str],
                      durchlauf: str | None = None, geschuetzt: Callable[[str], bool] | None = None) -> Counter:
    """Leere Ordner aus `kandidaten` entfernen (03-05m Task 2, SOLL 13), in der gegebenen Reihenfolge.

    Mechanik aus 05v (`aa.entferne_ordner`): nur leer oder nur `.DS_Store` (Journalzeile `finder_rest`, dann
    loeschen), Journalzeile `ordner_entfernt` vor `rmdir`; jeder andere Eintrag laesst den Ordner stehen. Je
    entferntem Ordner sofort das Ereignis `altordner_entfernt`. Zaehler `entfernt`, `bleibt` (ein vorhandener,
    nicht geschuetzter Kandidat, der nicht leer ist). Fehlende Ordner zaehlen nicht."""
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    umzug_ = um._arbeit(umzug)
    um.binde_umzug(umzug_, wurzel)
    zahlen: Counter = Counter({k: 0 for k in AUFRAEUMEN_ZAHLEN})
    vorhanden = []
    for rel in kandidaten:
        if geschuetzt is not None and geschuetzt(rel):
            continue
        try:
            ordner = um._innen(wurzel, rel)
        except um.Abgewiesen:
            continue
        if ordner.is_dir() and not ordner.is_symlink():
            vorhanden.append(rel)
    if not vorhanden:
        return zahlen
    with auf._nur_ein_lauf(umzug_), ae.Schreiber(bereich, bereich.name, "aufraeumen",
                                                  {"durchlauf": durchlauf}) as s:
        journal = um.Journal(umzug_, "journal")
        try:
            journal.schreibe({"art": "kopf", "schema": um.SCHEMA_JOURNAL, "wurzel": str(wurzel), "vorschlag": "",
                              "werkzeug": "ablage_durchlauf", "vorschlag_art": "aufraeumen",
                              "vorschlag_sha256": "", "codestand": ae.codestand(), "erstellt_ns": time.time_ns(),
                              "trotzdem": False})
            for rel in vorhanden:
                z = aa.entferne_ordner({"id": uuid.uuid4().hex, "ordner_weg": [rel]}, wurzel, journal)
                if z["ordner_entfernt"]:
                    zahlen["entfernt"] += 1
                    s.schreibe("altordner_entfernt", {"pfad": rel, "ds_store": bool(z["finder_rest"]),
                                                      "durchlauf": durchlauf, "journal": journal.pfad.name})
                else:
                    zahlen["bleibt"] += 1
        finally:
            journal.schliesse()
    return zahlen


# --- Rueckbau der Jahresordner (03-05v) --------------------------------------------------------------------------

JAHRESORDNER_ZAEHLER = ("gefunden", "aufgeloest", "dateien", "suffix", "ordner_entfernt", "ordner_bleibt",
                        "bleibt_unterordner", "bleibt_fest", "bleibt_verknuepfung", "direkt", "tiefer",
                        "steuer_unberuehrt", "ausserhalb", "leer", "nur_online", "namensbestaetigung_betroffen",
                        "fehler")
ENTSCHEID_RUECKBAU = "nutzer-2026-11-30"


def jahresordner_zeile(zahlen: Counter, vorschau: bool = False) -> str:
    return "Jahresordner: " + ("vorschau=1 " if vorschau else "") + " ".join(
        f"{k}={zahlen[k]}" for k in JAHRESORDNER_ZAEHLER)


def _ordnerliste(wurzel: Path, orte: tuple[str, str, str], struktur: list[str]) -> dict[str, str]:
    """Alle Ordner unter den Themenordnern und dem Steuerordner (relativ, NFC) → `ordner` | `verknuepfung`. Liest nur
    Ordnerlisten (keine Datei, auch keine nur online liegende), folgt keiner Verknuepfung, uebergeht Punkt-Ordner."""
    _archiv, steuer, _unklar = orte
    aus: dict[str, str] = {}
    try:
        oben = sorted(os.listdir(wurzel))
    except OSError:
        return aus
    for name in oben:
        start = Path(wurzel) / name
        if name.startswith(".") or start.is_symlink() or not start.is_dir():
            continue
        if not (ab.ist_themenordner(name, orte, struktur) or um.nfc(name) == steuer):
            continue
        for ordner, unter, _namen in os.walk(start, followlinks=False):
            bleiben = []
            for u in sorted(unter):
                pfad = os.path.join(ordner, u)
                if u.startswith("."):
                    continue
                rel = um.nfc(os.path.relpath(pfad, wurzel).replace(os.sep, "/"))
                if os.path.islink(pfad):
                    aus[rel] = "verknuepfung"
                    continue
                aus[rel] = "ordner"
                bleiben.append(u)
            unter[:] = bleiben
    return aus


@dataclass
class RueckbauPlan:
    """Was der Rueckbau tun wird: Gruppen fuer `aa.anwenden`, Zaehler, je Themenordner, Bild nach dem Rueckbau."""
    gruppen: list[dict[str, Any]]
    zaehler: Counter
    je_themenordner: Counter
    nachher: Counter


def themen_der_menge(lauf: _Lauf, rel: str, ist_referenz: bool) -> list[str]:
    """Die Themenordner, deren Jahresordner der Rueckbau aufloest (Hauptsitzung 2026-11-30): der von REL, bei
    `--referenz` dazu die, in denen Dokumente der gespeicherten Referenzmenge liegen."""
    themen = {_oben(rel + "/")}
    gespeichert = referenzmenge(lauf.liste, rel) if ist_referenz else None
    for dokument in gespeichert or []:
        x = lauf.aktuell(dokument)
        if x is not None and _oben(x["pfad"]):
            themen.add(_oben(x["pfad"]))
    return sorted(t for t in themen if t and ab.ist_themenordner(t, lauf.orte, lauf.struktur))


def plane_rueckbau(wurzel: Path, sicht: ae.Sicht, orte: tuple[str, str, str], struktur: list[str],
                   themen: list[str] | None) -> RueckbauPlan:
    """Der Rueckbau, wie er laufen wuerde (V-3, V-6), ohne zu schreiben: dieselbe Rechnung fuer Vorschau und Lauf.

    Bewegt werden nur Dateien mit Pruefsumme (Nachweis wie bei jeder Bewegung); ohne sie (nur online, nie gelesen)
    bleiben sie samt Ordner (`nur_online`). Das Ziel bekommt bei Kollision das Suffix (`um._freier_ort`); hatte der Nutzer
    den Namen bestaetigt, zaehlt `namensbestaetigung_betroffen`. `ordner_entfernt`/`ordner_bleibt` sagt die Vorschau
    aus der Ordnerliste voraus (nur `.DS_Store` darf bleiben)."""
    import ablage_referenz as are             # hier: ablage_referenz importiert dieses Modul

    wurzel = Path(wurzel)
    fest = ab.Fest(wurzel)
    _archiv, steuer, _unklar = orte
    aktuelle = [x for x in sicht.aktuelle() if not x["konflikt"] and x["pfad"]]
    nach_pfad = {um.nfc(x["pfad"]): x for x in aktuelle}
    bewegbar = [p for p, x in nach_pfad.items() if x["sha256"]]
    rb = en.jahresordner_rueckbau(bewegbar, _ordnerliste(wurzel, orte, struktur), orte,
                                  lambda t: ab.ist_themenordner(t, orte, struktur),
                                  lambda r: fest.unter(f"{r}/x"), themen,
                                  gesperrt=[p for p, x in nach_pfad.items() if not x["sha256"]])
    zaehler = Counter({k: 0 for k in JAHRESORDNER_ZAEHLER})
    zaehler.update(rb.zaehler)
    belegt: set[str] = set()
    gruppen: list[dict[str, Any]] = []
    ziel_von: dict[str, str] = {}
    for ordner, paare in rb.gruppen:
        schritte, soll = [], []
        for alt, neu in paare:
            x = nach_pfad[alt]
            ziel = um._freier_ort(wurzel, neu, belegt)
            ziel_von[alt] = ziel
            if ziel != neu:
                zaehler["suffix"] += 1
                dokument = sicht.dokument(x["exemplar"])
                zaehler["namensbestaetigung_betroffen"] += "name" in are.gueltige_bestaetigungen(dokument, sicht,
                                                                                                  steuer)
            schritte.append({"op": "verschiebe", "exemplar": x["exemplar"], "alt": x["pfad"], "neu": ziel,
                             "sha256": x["sha256"], "groesse": int(x["groesse"] or 0),
                             "grund": "jahresordner_aufloesen",
                             "zusatz": {"herkunft": "werkzeug", "entscheid": ENTSCHEID_RUECKBAU,
                                        "codestand": ae.codestand()}})
            soll.append({"pfad": ziel, "sha256": x["sha256"]})
        gruppen.append({"id": os.urandom(16).hex(), "art": "jahresordner_aufloesen", "ordner_weg": [ordner],
                        "schritte": schritte, "soll": soll, "nicht_mehr": [{"pfad": a} for a, _n in paare]})
        try:
            rest = {um.nfc(n) for n in os.listdir(wurzel / ordner)} - {posixpath.basename(a) for a, _n in paare}
        except OSError:
            rest = {"?"}
        zaehler["ordner_bleibt" if rest - {aa.FINDER_REST} else "ordner_entfernt"] += 1
    zaehler["aufgeloest"] = len(gruppen)
    zaehler["dateien"] = sum(len(g["schritte"]) for g in gruppen)
    nachher: Counter = Counter()
    absender: set[str] = set()
    for pfad in nach_pfad:
        teile = ziel_von.get(pfad, pfad).split("/")
        if len(teile) == 3 and (themen is None or teile[0] in themen) \
                and ab.ist_themenordner(teile[0], orte, struktur) and not en.JAHR.fullmatch(teile[1]):
            absender.add("/".join(teile[:2]))
            nachher["dateien_in_absenderordnern"] += 1
    nachher["absenderordner_mit_dateien"] = len(absender)
    return RueckbauPlan(gruppen, zaehler, rb.je_themenordner, nachher)


def _jahresordner_aufloesen(lauf: _Lauf, themen: list[str]) -> Counter:
    """V-4: der Rueckbau vor dem Einfrieren der Menge, bei jedem Aufruf (idempotent), nur ueber `aa.anwenden`."""
    plan = plane_rueckbau(lauf.wurzel, lauf.sicht, lauf.orte, lauf.struktur, themen)
    zahlen = plan.zaehler
    if plan.gruppen:
        zahlen["ordner_entfernt"] = zahlen["ordner_bleibt"] = 0          # ab hier zaehlt die Ausfuehrung
        inventare = [e["id"] for e in lauf.liste if e["art"] == "inventarstand"]
        datei = aa.schreibe_vorschlag(lauf.bereich, {
            "schema": aa.SCHEMA_VORSCHLAG, "art": "jahresordner", "wurzel": str(lauf.wurzel),
            "wurzel_id": lauf.bereich.name, "umfang": sorted({g["ordner_weg"][0].split("/", 1)[0]
                                                              for g in plan.gruppen}),
            "codestand": ae.codestand(), "modell": "", "erstellt_ns": time.time_ns(),
            "inventar_ereignis": inventare[-1] if inventare else None,
            "kennzahl": {k: int(zahlen[k]) for k in JAHRESORDNER_ZAEHLER}, "gruppen": plan.gruppen})
        angewendet = aa.anwenden(datei, lauf.basis, lauf.umzug, lauf.sicherung, lauf.trotzdem, melde=lauf.melde,
                                 sichern=False)
        zahlen["ordner_entfernt"] = angewendet["ordner_entfernt"]
        zahlen["ordner_bleibt"] = angewendet["ordner_bleibt"]
        zahlen["fehler"] = angewendet["ausgelassen"] + angewendet["zurueckgerollt"] + angewendet["halb"]
        if aa.exitcode(angewendet) == 1:
            raise Laufehler("Soll-Abweichung beim Rueckbau der Jahresordner; nichts weiter bewegt.")
        lauf.lade()
    lauf.melde(jahresordner_zeile(zahlen))
    return zahlen


def jahresordner_vorschau(wurzel: Path | str, basis: Path, umzug: Path, ordner: str | None = None,
                          referenz: str | None = None, melde: Callable[[str], None] = print) -> Counter:
    """V-6, Befehl `jahresordner WURZEL [--ordner X | --referenz X]`: dieselbe Rechnung wie der Rueckbau im naechsten
    `durchlauf`, auf dem heutigen Stand der Ereignisse; liest nur (kein Inventar, kein Ereignis, keine Datei, keine
    Sperre). Ohne `--ordner`/`--referenz` alle Themenordner. Am Bildschirm nur Zahlen, Themenordner als Nummer."""
    if ordner is not None and referenz is not None:
        raise Abbruch("hoechstens eines von --ordner oder --referenz angeben.")
    wurzel = af.pruefe_wurzel(wurzel)
    echt = os.path.realpath(wurzel)
    bereich = Path(basis) / af.wurzel_id(echt)
    if not (bereich / "wurzel.json").is_file():
        raise Abbruch("fuer diese Wurzel gibt es noch keinen Arbeitsbereich; die Vorschau braucht einen frueheren "
                      "Lauf (z. B. lernen).")
    af.binde(bereich, echt)                              # prueft nur: die Bindung besteht schon
    liste = ae.lies(bereich)[0]
    sicht = ae.Sicht(liste)
    orte = tuple(um.nfc(o) for o in ab.sonderorte(umzug))
    struktur = ab.struktur_namen(Path(umzug))
    themen = None
    rel = ordner if ordner is not None else referenz
    if rel is not None:
        rel = um.nfc(str(rel).strip("/"))
        themen = {_oben(rel + "/")}
        for dokument in (referenzmenge(liste, rel) or []) if referenz is not None else []:
            for v in reversed(sicht.versionen(dokument)):
                x = sicht.x.get(v)
                if x is not None and not x["fehlt"]:
                    themen.add(_oben(x["pfad"]))
                    break
        themen = sorted(t for t in themen if t and ab.ist_themenordner(t, orte, struktur))
    plan = plane_rueckbau(wurzel, sicht, orte, struktur, themen)
    melde(jahresordner_zeile(plan.zaehler, vorschau=True))
    nummern: Counter = Counter()
    for thema, n in plan.je_themenordner.items():
        nummern[thema.split("_", 1)[0] if "_" in thema else "?"] += n
    melde("Jahresordner je Themenordner: " + " ".join(f"{k}={nummern[k]}" for k in sorted(nummern)))
    melde(f"Nach dem Rückbau: absenderordner_mit_dateien={plan.nachher['absenderordner_mit_dateien']} "
          f"dateien_in_absenderordnern={plan.nachher['dateien_in_absenderordnern']}")
    return plan.zaehler


def inventar_umfang(bereich: Path, rel: str, ist_referenz: bool, sonderorte: tuple[str, ...]) -> list[str] | None:
    """Umfang des Inventars eines Durchlaufs (03-05j, R7): oberster Ordner von REL, `98_Unklar` und Archiv (moegliche
    Ziele), bei `--referenz` dazu die obersten Ordner der aktuellen Pfade der Referenzmenge.

    Ohne ein frueheres Ganzinventar (Ereignis `inventarstand` ohne `umfang`) gilt die ganze Wurzel: die Stufe
    Duplikate braucht den Bestand ausserhalb einmal (Platzhalter werden auch dann nie gelesen). Danach hasht ein
    Durchlauf nur seinen Umfang; der Rest der Ablage darf nur online liegen. Ziele in anderen Themenordnern
    inventarisiert `anwenden` mit dem Umfang seines Vorschlags.
    """
    liste = ae.lies(bereich)[0]
    if not any(e["art"] == "inventarstand" and not e["daten"].get("umfang") for e in liste):
        return None
    ordner = {um._teile(rel)[0], *(um.nfc(o) for o in sonderorte if o)}
    gespeichert = referenzmenge(liste, rel) if ist_referenz else None
    if gespeichert:
        sicht = ae.Sicht(liste)
        for dokument in gespeichert:
            for x in sicht.aktuelle():
                if sicht.dokument(x["exemplar"]) == dokument and _oben(x["pfad"]):
                    ordner.add(_oben(x["pfad"]))
    return sorted(ordner)


def _vorbereite(wurzel: Path | str, basis: Path, umzug: Path, ordner: str | None, referenz: str | None,
                melde: Callable[[str], None]) -> tuple[Path, Path, str, Path, Path]:
    """Die Pruefungen vor jedem schreibenden Schritt (durchlauf und `jahresordner --anwenden`): genau eine Menge,
    Wurzel freigegeben, kein Steuerordner, Umzug an die Wurzel gebunden. Rueckgabe: Wurzel, Arbeitsbereich, REL,
    gebundener Umzug, Sperrordner."""
    if (ordner is None) == (referenz is None):
        raise Abbruch("entweder --ordner oder --referenz angeben.")
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    archiv, steuer, _unklar = ab.sonderorte(umzug)
    rel = um.nfc(str(ordner if ordner is not None else referenz).strip("/"))
    ab.themenordner(wurzel, rel, archiv)
    if _oben(rel + "/") == um.nfc(steuer):
        raise Abbruch("Steuerweg offen: der Steuerordner laeuft noch nicht durch.")
    umzug_ = um._arbeit(umzug)
    um.binde_umzug(umzug_, wurzel)
    if not ab.struktur_namen(Path(umzug)):
        melde(HINWEIS_STRUKTUR)
    sperre = bereich / SPERRE
    if not sperre.is_dir():
        af.lege_arbeitsordner_an(sperre)
    return wurzel, bereich, rel, umzug_, sperre


def _bis_zum_rueckbau(wurzel: Path, bereich: Path, basis: Path, umzug: Path, umzug_: Path, rel: str,
                      ist_referenz: bool, sicherung: Path | str | None, trotzdem: bool,
                      melde: Callable[[str], None]) -> tuple[_Lauf, Counter]:
    """Alles, was vor dem Ereignis `durchlauf` geschieht, in dieser Reihenfolge: Abgleich, Inventar, Nutzer-Korrekturen
    lernen, Rueckbau der Jahresordner (03-05v). Aufruf nur unter der Sperre. Mehr tut `jahresordner --anwenden`
    nicht (03-05w)."""
    archiv, _steuer, unklar = ab.sonderorte(umzug)
    ae.nachtragen(bereich, umzug_, wurzel)               # Abgleich offener Absichten zuerst (Befund 2)
    umfang = inventar_umfang(bereich, rel, ist_referenz, (archiv, unklar))
    um.inventar(wurzel, umzug_, umfang=umfang)
    ae.nachtragen(bereich, umzug_, wurzel)
    al.lerne(wurzel, bereich, Path(basis).parent / lbk.BENANNT,        # Nutzer-Korrekturen vor jeder Revision
             sonderorte=ab.sonderorte(umzug))
    lauf = _Lauf(wurzel, bereich, Path(basis), Path(umzug), Path(sicherung) if sicherung else None, trotzdem, melde)
    lauf.inventar_umfang = umfang
    return lauf, _jahresordner_aufloesen(lauf, themen_der_menge(lauf, rel, ist_referenz))


def jahresordner_anwenden(wurzel: Path | str, basis: Path, umzug: Path, ordner: str | None = None,
                          referenz: str | None = None, sicherung: Path | str | None = None,
                          melde: Callable[[str], None] = print) -> Counter:
    """`jahresordner WURZEL (--ordner X | --referenz X) --anwenden --sicherung P` (03-05w): nur der Rueckbau, ueber
    denselben Vorlauf wie `durchlauf`. Keine Menge, keine Stufe, kein Name wird neu entschieden. Anders als beim
    `durchlauf` ist die Vollsicherung Pflicht; geprueft wird sie wie dort (`aa.anwenden`). Exit ueber `exitcode`."""
    if sicherung is None:
        raise Abbruch("--anwenden verlangt --sicherung (die Vollsicherung ausserhalb der Cloud).")
    wurzel, bereich, rel, umzug_, sperre = _vorbereite(wurzel, basis, umzug, ordner, referenz, melde)
    with auf._nur_ein_lauf(sperre):
        gesichert: Counter = Counter()
        try:
            _lauf, jahre = _bis_zum_rueckbau(wurzel, bereich, basis, umzug, umzug_, rel, referenz is not None,
                                             sicherung, False, melde)
            ae.nachtragen(bereich, umzug_, wurzel)
        finally:                                             # auch nach einem Halt (03-05j, B09)
            gesichert = asi.sichere_still(basis, umzug_, wurzel, melde)
    return Counter(jahresordner_fehler=jahre["fehler"], sicherung_fehler=gesichert["fehler"])


def durchlauf(wurzel: Path | str, basis: Path, umzug: Path, ordner: str | None = None, referenz: str | None = None,
              sicherung: Path | str | None = None, trotzdem: bool = False,
              melde: Callable[[str], None] = print, ohne_verbessern: bool = False) -> Counter:
    """Die Kette ueber die eingefrorene Menge (L-1 bis L-11); Rueckgabe: Zaehler, `gesamt` und `luecke`.
    `ohne_verbessern` (03-05m): Stufe 6 entfaellt, jede Gruppe ist `ablegen`."""
    wurzel, bereich, rel, umzug_, sperre = _vorbereite(wurzel, basis, umzug, ordner, referenz, melde)
    roh_vorher = Counter(ll.ZAEHLER)                     # 03-05s: Rohlesungen dieses Laufs
    with auf._nur_ein_lauf(sperre):
        gesichert: Counter = Counter()
        kennung: str | None = None                        # ID des Ereignisses `durchlauf`, sobald sie feststeht
        try:
            lauf, jahre = _bis_zum_rueckbau(wurzel, bereich, basis, umzug, umzug_, rel, referenz is not None,
                                            sicherung, trotzdem, melde)
            lauf.ohne_verbessern = ohne_verbessern
            stufen = tuple(s for s in STUFEN_KETTE if not (ohne_verbessern and s == "verbessern"))
            kennung, menge, neu = _menge(lauf, rel, referenz is not None, stufen)
            lauf.lauf = kennung
            lauf.lade()
            if not neu:
                melde("Durchlauf: fortgesetzt=1")
            beginn = next((e["ns"] for e in lauf.liste if e["id"] == kennung), jetzt_ns())
            for nr, stufe in enumerate(STUFEN_KETTE, 1):
                if stufe not in stufen:
                    continue
                faellig = [d for d in menge if stufe not in lauf.kette[d] and not _gestoppt(lauf.kette[d])]
                if faellig:
                    lauf.schreibe(stufe, STUFE[stufe](lauf, faellig))
                dauer, beginn = stufen_dauer(lauf.kette, menge, stufe, beginn)
                melde(_fortschritt(nr, stufe, menge, lauf.kette, dauer))
            altordner = _altordner(lauf, menge)                               # 03-05m Task 2, nur ohne Laufehler
            leer = aufraeumen_ordner(wurzel, basis, umzug, altordner, lauf.lauf, lauf.fest_pruefung())
            lauf.lade()
            aufgeraeumt = ad.aufraeumen(wurzel, bereich, umzug_, jetzt_ns())      # 03-05o O-3, vor dem Zaehlen
            ae.nachtragen(bereich, umzug_, wurzel)
            pruefung = Counter(lauf.duplikate_zahlen)
            lauf.lade()
            zuordnung = zaehle(menge, {d: lauf.sicht.kette(d) for d in menge})
            fehlt = luecke(menge, zuordnung)
            zahlen = zahlen_aus(zuordnung)
            zahlen["dauerhaft"] = sum(1 for d in menge if status_aus(lauf.sicht.kette(d))[0] == DAUERHAFT)
            with ae.Schreiber(bereich, bereich.name, "durchlauf", modell=auf.MODELL) as s:
                s.schreibe("durchlauf_ende", {"durchlauf": lauf.lauf, "zahlen": dict(zahlen), "gesamt": len(menge),
                                              "summe_ok": not fehlt,
                                              "jahresordner": {k: jahre[k] for k in JAHRESORDNER_ZAEHLER},
                                              "aufraeumen": {k: leer[k] for k in AUFRAEUMEN_ZAHLEN}})
            if not ab.struktur_namen(Path(umzug)):
                melde(HINWEIS_STRUKTUR)
            for zeile in zaehlzeilen(len(menge), zahlen):
                melde(zeile)
            melde(aufraeumen_zeile(leer))
            melde(angleichung_zeile(lauf.angleichung_zahlen))                    # 03-05m, nur Zahlen
            melde(en.einheitlich_zeile(ab.einheitlich(lauf.sicht, lauf.orte, lauf.struktur, set(menge))))
            melde(ab.steuer_zeile(lauf.sicht, menge, lauf.steuer_zahlen))          # 03-05g
            melde(duplikate_zeile(Counter({
                **aufgeraeumt, **{k: pruefung[k] for k in ("geschuetzt", "geschuetzt_dokumente", "uebertragen")},
                "kollision": kollisionen(lauf.sicht, menge),
                "ausgelagert": sum(1 for d in menge if any(
                    (lauf.kette[d].get(st) or {}).get("ergebnis") == ERLEDIGT
                    for st in ("duplikate", "duplikate_inhalt")))})))
            melde(ad.pruefung_zeile(pruefung))                               # 2026-12-01: nur Zahlen
            if lauf.verbessern_zahlen[av.MESS + "dokumente"]:
                melde(av.messzeile(lauf.verbessern_zahlen))                  # 03-05m: Stufe 6, nur Zahlen
                melde(av.zahlen_zeile(lauf.verbessern_zahlen))               # Plan B: unsichere Zahlen, nur Zaehler
            umgewandelt = umwandeln_zahlen(lauf.kette, menge)
            if umwandeln_zeile(umgewandelt):
                melde(umwandeln_zeile(umgewandelt))
            roh = Counter({k: ll.ZAEHLER[k] - roh_vorher[k] for k in ("neu", "fehler")})
            roh["dateien"], roh["bytes"] = ll.bestand(bereich)
            if rohlesung_zeile(roh):
                melde(rohlesung_zeile(roh))
            if fehlt:
                melde(f"Durchlauf: Zähler-Lücke={fehlt}")
            ae.nachtragen(bereich, umzug_, wurzel)
        finally:                                             # auch nach einem Halt (03-05j, B09)
            if kennung:                                      # 03-05m: auch nach Halt oder Abbruch der Rueckweg
                melde(f"Durchlauf: id={kennung}")
            gesichert = asi.sichere_still(basis, umzug_, wurzel, melde)
    return Counter({**zahlen, **umgewandelt, "gesamt": len(menge), "luecke": fehlt,
                    "sicherung_fehler": gesichert["fehler"], "jahresordner_fehler": jahre["fehler"],
                    **{f"jahresordner_{k}": jahre[k] for k in JAHRESORDNER_ZAEHLER if k != "fehler"}})
