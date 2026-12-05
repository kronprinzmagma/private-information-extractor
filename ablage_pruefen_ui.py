r"""Referenzordner in einer lokalen Oberflaeche pruefen (Quick 261127-r3w): `pruefen-ui`.

Ersetzt fuer den Nutzer die Lese-Seite `referenz.html` samt Finder-Arbeit (03-05f). Massstab: 03-SOLL 2, 5.3, 7, 8, 11 und
12 Punkt 3. So pruefst du (im eigenen Terminal, nie in einer Claude-Sitzung auf echten Daten):

    python ablage_benennen.py pruefen-ui "$ABLAGE" --ordner 04_Versicherungen

Seit 03-05u auch ohne Durchlauf fuer die Auswahl des Testsets:

    python ablage_benennen.py pruefen-ui "$ABLAGE" --testset

Nur in diesem Modus (U-5): die Menge ist die Auswahl (`ablage_testset.menge`), zuerst die Zusatzdokumente, dann die
Nachfrage-Karten fuer nur ergaenzte Ordner. «✓ stimmt» oder «uebernehmen» auf einer Nachfrage-Karte bestaetigt die
erfragten Ordner (Ereignis `bestaetigung` mit `nachfrage`); der Nacharbeitsgrund bleibt leer.

Seit 03-05v in allen Modi (V-7, Entscheid 2026-11-30: keine Jahresordner): jedes Feld mit einer Erklaerung
(`ERKLAERUNG_FELD`) und genau einem Kennzeichen (`KENNZEICHEN_FELD`: noetig, darf leer bleiben, nur Anzeige); kein
Jahresfeld als Ort (ein Jahresordner bleibt, solange der Ort bleibt, eine neue Wahl kommt ohne Jahr; den Rest
erledigt der Rueckbau im naechsten `durchlauf`); der Steuerordner steht nicht zur Wahl, ein Dokument dort behaelt
seinen Ort; «fehlt» nur bei Zielordner und Absender-Ordner; Nacharbeitsgruende sagen, was das Werkzeug nicht erkannt
hat, nie «Angabe fehlt».

Der Browser oeffnet sich; je Dokument eine Karte, offene zuerst. «✓ stimmt» bestaetigt Name und Ort, «uebernehmen»
benennt um bzw. verschiebt und bestaetigt. Ende mit Ctrl+C im Terminal.

Entscheide (Q-1 bis Q-5):

- Q-1 «✓ stimmt» ist das gruene Etikett: `lerne(..., markiert={Exemplar})`; dieselben Ereignisse (`name` wie etikett,
  `bestaetigung` je Feld). In der Nacharbeit und im Archiv gesperrt: dort kann der Ort nicht stimmen.
- Q-2 «uebernehmen» ist eine Gruppe `ablegen` (Vorschlagsart `pruefen`) ueber `ablage_anwenden.anwenden`, mit
  Sicherungspruefung, Journal und Rueckweg (`zurueck`). Die Journalzeile traegt `quelle: pruefen-ui`; daraus leitet
  `lerne` je geaendertem Feld die Korrektur (`wie: nutzer`) und das Lernbeispiel ab, danach Q-1 fuer die uebrigen.
- Q-3 Unveraenderte Zielauswahl laesst den Ordner genau, wie er ist (auch tiefere Ebenen). Nie ueberschreiben, kein
  Ausweichname: ein belegtes Ziel wird abgewiesen. `.fest`, Archiv, Nacharbeit und Verknuepfungen sind nie Ziel.
- Q-4 Jede Aktion unter der Sperre des Durchlaufs; die Seite nennt den Pfad, den sie zeigt (veraltet: abgewiesen).
- Q-5 Nach jeder Aktion der Evaluationskorpus nach 05f R-3 (neue Fassung nur bei Aenderung).

Server: nur 127.0.0.1, Host-Kopf geprueft, je Start ein neues Token. Lesen verlangt das Token als Cookie (gesetzt
ueber die Startadresse) oder Kopfzeile, Schreiben immer die Kopfzeile `X-Pruef-Token` (und, wenn der Browser einen
`Origin` schickt, den eigenen). Die Seite zeigt Namen, sie laedt nichts aus dem Netz; am Bildschirm stehen nur Zahlen.
"""

from __future__ import annotations

import contextlib
import hmac
import json
import os
import posixpath
import re
import secrets
import stat
import threading
import time
import unicodedata
import webbrowser
from collections import Counter
from collections.abc import Callable, Iterator
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import ablage_anwenden as aa
import ablage_benennen as ab
import ablage_durchlauf as adl
import ablage_entscheidung as en
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_lernen as al
import ablage_referenz as are
import ablage_testset as ats
import ablage_umzug as um
import lokal_aufbereiten as auf
import lokal_benennen_kopien as lbk

Abbruch = af.Abbruch
HOST = "127.0.0.1"
KOPF_TOKEN = "X-Pruef-Token"
SEITE = Path(__file__).resolve().parent / "ablage_pruefen_ui.html"
MAX_KOERPER = 64 * 1024
MAX_NAME = 200                                   # Bytes (UTF-8); darunter bleibt Platz fuer Zwischennamen
JAHR = re.compile(r"(19|20)\d\d")
VERALTET = "Der Stand hat sich geändert. Die Karte zeigt jetzt den neuen Stand; bitte neu prüfen."
# 03-05u, seit 03-05v in allen Modi: zu jedem Feld, wofuer es dient und was danach passiert (Lehre 2)
ERKLAERUNG_FELD = {
    "name": ("Dateiname aus Firma, Art (mit dem Zeitraum, wenn das Dokument für einen gilt) und Datum. Das Werkzeug "
             "lernt daraus Schreibweise und Art je Firma. Der Zeitraum darf leer bleiben, wenn das Dokument für "
             "keinen Zeitraum gilt."),
    "themenordner": ("Oberster Ordner in der Ablage. Das Dokument wird beim nächsten Durchlauf dorthin gelegt; das "
                     "Werkzeug lernt daraus die Zuordnung dieser Firma."),
    "absender": ("Ordner der Firma im Themenordner. Alle Dokumente dieser Firma liegen darin; das Werkzeug übernimmt "
                 "Ihre Schreibweise für die Firma."),
    "dokumentjahr": ("Nur Anzeige, aus dem Datum gelesen. Es ist kein Ordner; Sie müssen nichts tun. Es gibt keine "
                     "Jahresordner mehr."),
}
# 03-05v (Lehre 4): genau ein Kennzeichen je gezeigtem Feld; «fehlt» nur, wo das Werkzeug die Angabe braucht
KENNZEICHEN_FELD = {"name": "nötig", "themenordner": "nötig", "absender": "nötig (ausser Steuer- und Sonderordner)",
                    "zeitraum": "darf leer bleiben", "dokumentjahr": "nur Anzeige"}
NACHFRAGE_HINWEIS = "Diesen Ordner haben Sie ergänzt, weil das Feld leer war. Bitte bestätigen oder ändern."



def dokumentjahr(felder: dict[str, Any]) -> str:
    """Das Jahr des Dokuments fuer die Karte (03-05p): `jahr_von` (bei Abrechnungen das Ende des Zeitraums, sonst das
    Datum, jeweils das andere als Ersatz); leer ohne gueltiges Jahr. Nur Anzeige, kein Ort."""
    return en.jahr_von(felder, ab.heute(), ab.dokumentart(felder) == "abrechnung") or ""

class Abgelehnt(Exception):
    """Eine Aktion wird nicht ausgefuehrt; `status` ist der HTTP-Status, der Text ist fuer den Nutzer."""

    def __init__(self, text: str, status: int = 409) -> None:
        super().__init__(text)
        self.status = status


def cookie_name(port: int) -> str:
    return f"dok_pruef_{port}"


# --- Grund der Nacharbeit in Klartext -------------------------------------------------------------------------------

_DETAIL = {
    "zweiter_blick_fehlt": "die zweite Prüfung fehlt", "gestrichen": "eine Angabe wurde gestrichen",
    "ersetzt": "der zweite Blick fand ein anderes Datum oder einen anderen Zeitraum",
    "antwort_nein": "die Gegenprüfung hat eine Angabe verneint",
    "antwort_unsicher": "die Gegenprüfung ist bei einer Angabe unsicher",
    "antwort_fehlt": "zu einer Angabe fehlt die Gegenprüfung", "datum_ungueltig": "kein gültiges Datum",
    "urteil": "der Scan ist schlecht lesbar", "ohne_pruefung": "der Name stammt aus Phase 02 ohne Prüfung",
    "unlesbar": "der Text ist kaum lesbar", "art_nicht_erkennbar": "die Dokumentart ist nicht erkennbar",
    "nicht_gewaehlt": "das Dokument wurde dem Modell nicht vorgelegt (Einteilung oder Lesbarkeit)",
    "ohne_namen": "es kam kein Name zustande",
    "name_angehaengt": "nach dem Bereinigen blieb vom Namen kein Inhalt"}
# 03-05h: nach drei erfolglosen Versuchen ruht die Nacharbeit (`nacharbeit_dauerhaft`).
_DAUERHAFT_TEXT = ("Das Werkzeug hat es dreimal mit geänderten Regeln versucht und fasst das Dokument nicht mehr an "
                   "(neu-einlesen setzt die Versuche zurück).")


# Interne Feldnamen der Gruende `feld_fehlt_<x>` in Klartext (03-05v): (mit Artikel, ohne); die Gruende in den
# Ereignissen bleiben, wie sie sind, nur die Anzeige sagt, was das Werkzeug nicht erkannt hat.
_FELD_KLAR = {"absender": ("den Absender", "Absender"), "was_ist_es": ("die Art", "Art"),
              "person": ("die Person", "Person"), "titel": ("den Titel", "Titel")}


def _nicht_erkannt(teile: str) -> str:
    namen = teile.split("_oder_")
    if not all(n in _FELD_KLAR for n in namen):
        return "eine Angabe wurde nicht erkannt"
    if len(namen) == 1:
        return f"das Werkzeug hat {_FELD_KLAR[namen[0]][0]} nicht erkannt"
    return f"das Werkzeug hat {' oder '.join(_FELD_KLAR[n][1] for n in namen)} nicht erkannt"


def _details(gruende: list[str]) -> list[str]:
    texte = []
    for g in gruende:
        if g.startswith("feld_fehlt_"):
            texte.append(_nicht_erkannt(g.removeprefix("feld_fehlt_")))
        elif g in _DETAIL:
            texte.append(_DETAIL[g])
    return list(dict.fromkeys(texte))


def grund_text(grund: str, gruende: list[str], zusatz: dict[str, Any], dauerhaft: bool = False) -> str:
    """Der Grund der Nacharbeit als Satz. `zusatz` ist der der Entscheidung (Indizien, Wahl des Modells)."""
    if dauerhaft and grund:
        return f"{grund_text(grund, gruende, zusatz)} {_DAUERHAFT_TEXT}"
    details = _details(gruende)
    anhang = f" ({'; '.join(details)})" if details else ""
    if grund == "unsicher":
        return f"Der Name ist unsicher{anhang}. Bitte Name und Ort prüfen."
    if grund == "nicht_erkannt":
        return f"Nicht erkannt, der alte Name ist geblieben{anhang}. Bitte Name und Ort selbst setzen."
    if grund == "ohne_absender":
        return "Kein Absender erkannt, darum kein Absenderordner. Bitte den Ort wählen."
    if grund == "ohne_modell":
        return "Es greift keine Regel, und das Modell hat keinen Ordner gewählt. Bitte den Ort wählen."
    if grund == "widerspruch":
        bestand = Counter({o: int(z.get("bestand") or 0) for o, z in (zusatz.get("indizien") or {}).items()})
        meist = en._mehrheit(+bestand, en.BESTAND_MIN)
        wahl = zusatz.get("modellwahl")
        if meist and wahl != meist:
            vorschlag = f"Vorschlag {wahl}" if wahl else "Vorschlag des Modells bei diesem Lauf nicht gespeichert"
            return f"Modell und bisheriger Ort widersprechen sich: {vorschlag}, bisher meist {meist}."
        return "Regeln oder frühere Korrekturen widersprechen sich. Bitte den Ort wählen."
    if grund:
        return f"Nacharbeit: {grund}{anhang}."
    return ""


# --- Ort ------------------------------------------------------------------------------------------------------------

def _text(daten: dict[str, Any], feld: str) -> str:
    wert = daten.get(feld, "")
    if not isinstance(wert, str) or any(unicodedata.category(c).startswith("C") for c in wert):
        raise Abgelehnt(f"Eingabe ungültig: {feld}.", 400)
    return um.nfc(wert).strip()


def pruefe_name(roh: str, bisher: str) -> str:
    """Ein einzelner Dateiname; die Endung der Datei bleibt (fehlt sie, wird sie ergaenzt)."""
    if not roh or "/" in roh or "\\" in roh or ":" in roh or roh.startswith("."):
        raise Abgelehnt("Name ungültig: ein einzelner Dateiname ohne / \\ : und ohne Punkt am Anfang.", 400)
    endung = posixpath.splitext(bisher)[1]
    if not roh.casefold().endswith(endung.casefold()):
        roh += endung
    if len(roh.encode("utf-8")) > MAX_NAME:
        raise Abgelehnt("Name zu lang.", 400)
    return roh


# --- Pruefung --------------------------------------------------------------------------------------------------------

class Pruefung:
    """Alles, was die Oberflaeche liest und tut. Liest Ereignisse; unter der Wurzel aendert nur `anwenden` etwas."""

    def __init__(self, wurzel: Path | str, basis: Path, umzug: Path, ordner: str | None,
                 sicherung: Path | str | None = None, melde: Callable[[str], None] = print,
                 testset: bool = False) -> None:
        self.wurzel = af.pruefe_wurzel(wurzel)
        self.basis = Path(basis)
        self.bereich = af.arbeitsbereich(self.wurzel, self.basis)
        self.testset = testset
        self.rel = ats.TESTSET_AUSWAHL if testset else um.nfc(str(ordner or "").strip("/"))
        if not self.rel or any(teil in ("", ".", "..") for teil in self.rel.split("/")):
            raise Abbruch("der Referenzordner ist ungueltig.")
        self.umzug_roh = Path(umzug)
        self.archiv, self.steuer, self.unklar = (um.nfc(o) for o in ab.sonderorte(self.umzug_roh))
        self.umzug = um._arbeit(umzug)
        um.binde_umzug(self.umzug, self.wurzel)
        self.sicherung = Path(sicherung) if sicherung is not None else None
        self.melde = melde
        self.schloss = threading.RLock()

    @contextlib.contextmanager
    def _gesperrt(self) -> Iterator[None]:
        """Nie zwei Aktionen zugleich und nie neben einem Durchlauf (`durchlauf/.sperre`)."""
        with self.schloss:
            sperre = self.bereich / adl.SPERRE
            if not sperre.is_dir():
                af.lege_arbeitsordner_an(sperre)
            try:
                halter = auf._nur_ein_lauf(sperre)
                halter.__enter__()
            except Abbruch:
                raise Abgelehnt("Gerade läuft ein Durchlauf oder eine zweite Prüfung. Nach dessen Ende nochmals "
                                "klicken.") from None
            try:
                yield
            finally:
                halter.__exit__(None, None, None)

    def einlesen(self) -> None:
        """Beim Start wie `referenz`: Abgleich, neues Inventar, Nutzer-Finder-Aenderungen lernen."""
        with self._gesperrt():
            ae.nachtragen(self.bereich, self.umzug, self.wurzel)
            self._menge(ae.lies(self.bereich)[0])                       # ohne Menge: Abbruch vor dem Inventar
            um.inventar(self.wurzel, self.umzug)
            ae.nachtragen(self.bereich, self.umzug, self.wurzel)
            self._lerne()
            self._korpus()

    def _menge(self, liste: list[dict[str, Any]]) -> tuple[list[str], list[str], int]:
        """(Dokumente, Nachfrage-Dokumente, Index): bei --testset die Auswahl, sonst die Referenzmenge."""
        if self.testset:
            return ats.menge(liste)
        dokumente, index = are.menge_fuer(liste, self.rel)
        return dokumente, [], index

    def _lerne(self, markiert: frozenset[str] = frozenset()) -> None:
        al.lerne(self.wurzel, self.bereich, self.basis.parent / lbk.BENANNT, markiert=markiert,
                 sonderorte=(self.archiv, self.steuer, self.unklar))

    def _korpus(self) -> None:
        lage = _Lage(self)
        are.korpus_aus(self.bereich, self.rel, lage.liste, lage.menge, lage.sicht, lage.je)

    def zeilen(self) -> list[str]:
        lage = _Lage(self)
        return are.zahlenzeilen(lage.zahlen, lage.offen)

    # --- Lesen ---

    def themenordner(self) -> list[str]:
        """Die waehlbaren Themenordner: `struktur` aus zuordnung.yaml, sonst die vorhandenen Themenordner; nie Archiv,
        Nacharbeit oder (seit 03-05v in allen Modi) der Steuerordner."""
        namen = ab.struktur_namen(self.umzug_roh)
        if not namen:
            orte = (self.archiv, self.steuer, self.unklar)
            namen = sorted(o for o in ab.vorhandene_ordner(self.wurzel) if ab.ist_themenordner(o, orte, []))
        weg = (self.archiv, self.unklar, self.steuer)
        return [um.nfc(n) for n in namen if um.nfc(n) not in weg]

    def unterordner(self) -> dict[str, list[str]]:
        """Je Themenordner die vorhandenen Absenderordner (03-05v: ohne Jahreslisten und ohne Ordner der Form JJJJ)."""
        vorhanden = ab.vorhandene_ordner(self.wurzel)
        return {thema: sorted(um.nfc(n) for n in vorhanden.get(thema, {}).values()
                              if not n.startswith("_") and not JAHR.fullmatch(n))
                for thema in self.themenordner()}

    def stand(self) -> dict[str, Any]:
        """Alles fuer die Seite: Zaehler, waehlbare Ordner, je Dokument eine Karte (offene zuerst)."""
        with self.schloss:
            lage = _Lage(self)
            themen, unter = self.themenordner(), self.unterordner()
            karten = [self._karte(lage, d, themen, unter) for d in lage.menge]
            karten.sort(key=lambda k: (k["dokument"] in lage.nachfrage, are.REIHENFOLGE.get(k["zustand"], 9),
                                       k["status"] not in ("nacharbeit", adl.DAUERHAFT), k["pfad"]))
            stand = {"referenz": self.rel, "gesamt": lage.zahlen["gesamt"], "offen": lage.zahlen["offen"],
                     "zahlen": dict(lage.zahlen), "steuerordner": self.steuer, "themenordner": themen,
                     "unterordner": unter, "karten": karten, "erklaerung": ERKLAERUNG_FELD,
                     "kennzeichen": KENNZEICHEN_FELD}                       # 03-05v: in allen Modi
            if self.testset:
                stand.update(testset=True, offen_nachfrage=len(lage.fragt))
            return stand

    def _bilder(self, sicht: ae.Sicht, dokument: str) -> dict[int, Path]:
        """Seitennummer → JPEG der Aufbereitung (neueste Version zuerst), sonst die Vorschau als Seite 1."""
        shas = [sha for v in reversed(sicht.versionen(dokument)) if (sha := (sicht.x.get(v) or {}).get("sha256"))]
        for sha in shas:
            seiten = {}
            for datei in (self.bereich / "bilder").glob(f"{sha}-*.jpg"):
                nummer = datei.stem.removeprefix(f"{sha}-")
                if nummer.isdigit() and _bilddatei(datei):
                    seiten[int(nummer)] = datei
            if seiten:
                return dict(sorted(seiten.items()))
        for sha in shas:
            datei = self.bereich / "vorschau" / f"{sha}.jpg"
            if _bilddatei(datei):
                return {1: datei}
        return {}

    def bild(self, dokument: str, nummer: int) -> bytes:
        with self.schloss:
            lage = _Lage(self)
            if dokument not in lage.menge:
                raise Abgelehnt("kein Bild", 404)
            datei = self._bilder(lage.sicht, dokument).get(nummer)
        if datei is None:
            raise Abgelehnt("kein Bild", 404)
        return datei.read_bytes()

    def _prefill(self, pfad: str, lage: _Lage, dokument: str, zusatz: dict[str, Any], themen: list[str],
                 unter: dict[str, list[str]]) -> dict[str, str]:
        """Die Zielauswahl, die die Karte zeigt: der jetzige Ort, in der Nacharbeit ein Vorschlag. `jahr` ist kein
        Feld (03-05v): nur der jetzige Jahresordner, damit ein unveraenderter Ort bleibt, wie er ist."""
        teile = um.nfc(pfad).split("/")[:-1]
        if pfad and not teile:                       # direkt in der Wurzel: nichts vorschlagen, was nicht gilt
            return {"themenordner": "", "absender": "", "jahr": ""}
        if teile and teile[0] not in (self.unklar, self.archiv):
            if teile[0] == self.steuer:
                jahr = teile[1] if len(teile) > 1 and JAHR.fullmatch(teile[1]) else ""
                return {"themenordner": teile[0], "absender": "", "jahr": jahr}
            if len(teile) == 2 and JAHR.fullmatch(teile[1]):                       # Jahresordner ohne Firma
                return {"themenordner": teile[0], "absender": "", "jahr": teile[1]}
            return {"themenordner": teile[0], "absender": teile[1] if len(teile) > 1 else "",
                    "jahr": teile[2] if len(teile) > 2 and JAHR.fullmatch(teile[2]) else ""}
        felder = lage.sicht.felder(dokument) or {}
        bestand = Counter({o: int(z.get("bestand") or 0) for o, z in (zusatz.get("indizien") or {}).items()})
        vorher = (are.aktuell(lage.damals, dokument) or {}).get("pfad") or ""
        kandidaten = (zusatz.get("modellwahl"), en._mehrheit(+bestand, en.BESTAND_MIN), um.nfc(vorher).split("/")[0],
                      "" if self.testset else self.rel.split("/")[0])
        thema = next((k for k in kandidaten if k in themen), "")
        absender = en.absenderordner(str(felder.get("absender") or "")) if felder.get("absender") else ""
        vorhanden = {n.casefold(): n for n in unter.get(thema, [])}
        absender = vorhanden.get(absender.casefold(), absender)
        # 03-05v: kein Jahresordner als Ziel (der Steuerordner steht nicht zur Wahl); das Dokumentjahr zeigt die Karte
        # getrennt (`dokumentjahr`, nur Anzeige).
        return {"themenordner": thema, "absender": absender, "jahr": ""}

    def _karte(self, lage: _Lage, dokument: str, themen: list[str],
               unter: dict[str, list[str]]) -> dict[str, Any]:
        roh = are.karte(dokument, lage.sicht, lage.damals, self.bereich, lage.je[dokument], mit_vorschau=False)
        pfad = roh["jetzt"]
        x = are.aktuell(lage.sicht, dokument)
        zusatz = lage.zusatz(dokument)
        in_nacharbeit = roh["status"] in ("nacharbeit", adl.DAUERHAFT)
        grund = roh["grund"] if in_nacharbeit else ""
        gruende = []
        for s in lage.sicht.stufen(dokument).get("benennen", [])[:1]:
            gruende = list(s["daten"].get("gruende") or [])
        in_unklar = um.nfc(pfad).split("/")[0] == self.unklar
        sperre = ""
        if roh["zustand"] in ("ausgenommen", "duplikat"):
            sperre = ("Ausgenommen (Notiz oder feste Sammlung): keine Prüfung nötig." if roh["zustand"] == "ausgenommen"
                      else "Duplikat, liegt im Archiv: keine Prüfung nötig.")
        elif x is None:
            sperre = "Die Datei ist nicht mehr da."
        elif x["konflikt"]:
            sperre = "Die Dateilage ist unklar (Konflikt). Bitte Claude die Zahlen melden."
        elif um.nfc(pfad).split("/")[0] == self.archiv:
            sperre = "Liegt im Archiv."
        elif ab.Fest(self.wurzel).unter(pfad):
            sperre = "Liegt in einer festen Sammlung; dort ändert sich nichts."
        darf_aendern = not sperre
        if darf_aendern and in_unklar:
            sperre = "Liegt noch in der Nacharbeit: Zielordner prüfen und «übernehmen»."
        status = roh["status"] + (f" ({roh['grund']})" if roh["grund"] else "")
        karte = {"dokument": dokument, "zustand": roh["zustand"], "status": roh["status"], "status_text": status,
                "grund": grund, "grund_text": grund_text(grund, gruende, zusatz, roh["status"] == adl.DAUERHAFT)
                if grund else "",
                "hinweise": roh["hinweise"], "pfad": pfad, "name": posixpath.basename(pfad),
                "vorher": roh["vorher"], "ort": self._prefill(pfad, lage, dokument, zusatz, themen, unter),
                "dokumentjahr": dokumentjahr(lage.sicht.felder(dokument) or {}),
                "felder": {str(f): str(w) for f, w in roh["felder"].items() if w},
                "bestaetigt": {f: ("korrigiert" if korr else "bestätigt")
                               for f, (_wie, korr) in roh["bestaetigt"].items()},
                "seiten": list(self._bilder(lage.sicht, dokument)), "darf_aendern": darf_aendern,
                "darf_stimmen": darf_aendern and not in_unklar, "sperrgrund": sperre}
        karte["fehlt"] = self._fehlt(karte["ort"]) if darf_aendern else []        # 03-05v: in allen Modi
        if self.testset:
            karte.update(grund_text="", nachfrage=dokument in lage.nachfrage,
                         nachfrage_hinweis=NACHFRAGE_HINWEIS if dokument in lage.fragt else "")
        return karte

    def _fehlt(self, ort: dict[str, str]) -> list[str]:
        """Nur Pflichtfelder (Lehre 4): Themenordner und, ausser im Steuer- oder Sonderordner, der Absenderordner.
        Der Zeitraum im Namen darf immer leer bleiben."""
        if not ort["themenordner"]:
            return ["Zielordner"]
        if ort["themenordner"] in (self.steuer, self.archiv, self.unklar) or ort["absender"]:
            return []
        return ["Absender-Ordner"]

    # --- Tun ---

    def _pruefe_auftrag(self, daten: dict[str, Any]) -> tuple[_Lage, str, dict[str, Any], dict[str, Any]]:
        """Dokument der Menge, gezeigter Stand = jetziger Stand, Datei unveraendert; sonst Abgelehnt."""
        ae.nachtragen(self.bereich, self.umzug, self.wurzel)           # offene Absichten zuerst (Befund 2)
        lage = _Lage(self)
        dokument = daten.get("dokument")
        if not isinstance(dokument, str) or dokument not in lage.menge:
            raise Abgelehnt("Dieses Dokument gehört nicht zur Referenzmenge.", 400)
        karte = self._karte(lage, dokument, self.themenordner(), self.unterordner())
        if not karte["darf_aendern"]:
            raise Abgelehnt(karte["sperrgrund"])
        if not isinstance(daten.get("erwartet"), str) or um.nfc(daten["erwartet"]) != um.nfc(karte["pfad"]):
            raise Abgelehnt(VERALTET)
        x = are.aktuell(lage.sicht, dokument)
        try:
            datei = um._innen(self.wurzel, x["pfad"])
            st = os.lstat(datei)
            if um.ist_platzhalter(st):                                 # nie lesen: das loeste den Download aus
                raise Abgelehnt("Die Datei liegt nur online. Zuerst lokal verfügbar machen.")
            unveraendert = stat.S_ISREG(st.st_mode) and um.inhalt_sha(datei, False) == x["sha256"]
        except (um.Abgewiesen, OSError):
            unveraendert = False
        if not unveraendert:
            raise Abgelehnt("Die Datei wurde ausserhalb geändert oder verschoben. «pruefen-ui» beenden und neu "
                            "starten.")
        return lage, dokument, x, karte

    def _antwort(self, dokument: str, meldung: str) -> dict[str, Any]:
        stand = self.stand()
        (karte,) = [k for k in stand["karten"] if k["dokument"] == dokument]
        return {"karte": karte, "meldung": meldung, "offen": stand["offen"], "gesamt": stand["gesamt"],
                "themenordner": stand["themenordner"], "unterordner": stand["unterordner"]}

    def stimmt(self, daten: dict[str, Any]) -> dict[str, Any]:
        """«✓ stimmt»: wie das gruene Etikett (Q-1)."""
        with self._gesperrt():
            lage, dokument, x, karte = self._pruefe_auftrag(daten)
            if not karte["darf_stimmen"]:
                raise Abgelehnt(karte["sperrgrund"])
            self._bestaetige(x["exemplar"], dokument, lage.fragt.get(dokument, ()))
            return self._antwort(dokument, "Bestätigt.")

    def _bestaetige(self, exemplar: str, dokument: str, erfragt: tuple[str, ...] = ()) -> None:
        self._lerne(frozenset({exemplar}))
        if erfragt:
            self._nachgefragt(dokument, erfragt)
        self._korpus()
        for zeile in self.zeilen():
            self.melde(zeile)

    def _nachgefragt(self, dokument: str, erfragt: tuple[str, ...]) -> None:
        """Die erfragten Ordner ausdruecklich bestaetigt (U-1b): je Feld eine Bestaetigung mit `nachfrage` ueber den
        jetzigen Wert. Ob es eine Korrektur war, bleibt wie zuvor, damit sich am Lernen nichts aendert."""
        sicht = ae.Sicht(ae.lies(self.bereich)[0])
        x = are.aktuell(sicht, dokument)
        werte, bisher = al.feldwerte(x["pfad"]), sicht.bestaetigungen(dokument)
        with ae.Schreiber(self.bereich, self.bereich.name, "pruefen-ui") as s:
            for feld in erfragt:
                konf = ats.BESTAETIGUNG[feld]
                s.schreibe("bestaetigung", {"dokument": dokument, "exemplar": x["exemplar"], "feld": konf,
                                            "wert": werte[konf], "wie": "nutzer",
                                            "korrektur": bool((bisher.get(konf) or {}).get("korrektur")),
                                            "ereignis": None, "nachfrage": True})

    def _zielordner(self, daten: dict[str, Any]) -> str:
        """`<Themenordner>/<Absender>` (SOLL 2, seit 03-05v ohne Jahresordner); nur gepruefte Teile. Der Steuerordner
        steht nicht in `themenordner()` und ist darum nie ein neues Ziel."""
        thema, roh = (_text(daten, f) for f in ("themenordner", "absender"))
        if thema not in self.themenordner():
            raise Abgelehnt("Zielordner: bitte einen Themenordner aus der Liste wählen.", 400)
        if not roh or "/" in roh or "\\" in roh or ":" in roh or roh.startswith("."):
            raise Abgelehnt("Absenderordner: ein einzelner Ordnername (ohne / \\ : und ohne Punkt am Anfang).", 400)
        vorhanden = self.unterordner().get(thema, [])
        absender = roh if roh in vorhanden else next((n for n in vorhanden if n.casefold() == roh.casefold()), "")
        if not absender:                                      # neuer Absenderordner: Schreibweise wie im Dateinamen
            absender = en.absenderordner(roh)
            absender = next((n for n in vorhanden if n.casefold() == absender.casefold()), absender)
        if not absender:
            raise Abgelehnt("Absenderordner: der Name enthält keine verwendbaren Zeichen.", 400)
        return f"{thema}/{absender}"

    def uebernehmen(self, daten: dict[str, Any]) -> dict[str, Any]:
        """Umbenennen und/oder verschieben (Q-2, Q-3); ohne Aenderung wie «✓ stimmt»."""
        with self._gesperrt():
            lage, dokument, x, karte = self._pruefe_auftrag(daten)
            alt = x["pfad"]
            gewaehlt = {f: _text(daten, f) for f in ("themenordner", "absender", "jahr")}
            name = _text(daten, "name")
            name = karte["name"] if name == um.nfc(karte["name"]) else pruefe_name(name, karte["name"])
            vorbelegt = {k: um.nfc(v) for k, v in karte["ort"].items()}
            # 03-05v (alle Modi): kein Jahresfeld; ein gesendetes Jahr (alter Client) zaehlt nicht. Der Ort bleibt mit
            # Themen- und Absenderordner (samt heutigem Jahresordner), eine neue Wahl kommt ohne Jahr.
            gewaehlt["jahr"] = vorbelegt["jahr"]
            ort_bleibt = karte["darf_stimmen"] and gewaehlt == vorbelegt
            erfragt = lage.fragt.get(dokument, ())
            ordner = posixpath.dirname(alt) if ort_bleibt else self._zielordner(daten)
            ziel = f"{ordner}/{name}" if ordner else name
            if um.nfc(ziel) == um.nfc(alt):
                if not karte["darf_stimmen"]:
                    raise Abgelehnt(karte["sperrgrund"])
                self._bestaetige(x["exemplar"], dokument, erfragt)
                return self._antwort(dokument, "Nichts geändert; bestätigt.")
            self._pruefe_ziel(alt, ziel)
            journal = self._wende_an(lage, x, ziel)
            sicht = ae.Sicht(ae.lies(self.bereich)[0])
            neu = sicht.an(ziel)
            if neu is None:
                raise Abgelehnt("Bewegt, aber noch nicht nachgetragen. «pruefen-ui» neu starten.")
            self._bestaetige(neu["exemplar"], dokument, erfragt)
            ae.nachtragen(self.bereich, self.umzug, self.wurzel)
            return self._antwort(dokument, f"Übernommen und bestätigt. Journal für den Rückweg: {journal}")

    def _pruefe_ziel(self, alt: str, ziel: str) -> None:
        """Innerhalb der Wurzel, keine Verknuepfung, keine Sammlung, frei (auch ohne Gross-/Kleinschreibung)."""
        try:
            pfad = um._innen(self.wurzel, ziel)
        except um.Abgewiesen:
            raise Abgelehnt("Dieses Ziel liegt nicht sicher in der Ablage (Verknüpfung oder ungültiger Pfad).",
                            400) from None
        if ab.Fest(self.wurzel).unter(ziel):
            raise Abgelehnt("Das Ziel ist eine feste Sammlung; dorthin wird nichts gelegt.")
        try:
            ausser = os.lstat(um._innen(self.wurzel, alt)).st_ino if aa.nur_schreibweise(alt, ziel) else None
            belegt = (ausser is None and os.path.lexists(pfad)) \
                or um.belegt_ohne_fall(pfad.parent, pfad.name, ausser_ino=ausser)
        except NotADirectoryError:
            belegt = True
        if belegt:
            raise Abgelehnt("Am Ziel liegt schon eine Datei mit diesem Namen. Es wird nichts überschrieben; bitte "
                            "einen anderen Namen wählen.")

    def _wende_an(self, lage: _Lage, x: dict[str, Any], ziel: str) -> str:
        """Eine Gruppe mit einem Schritt ueber `anwenden`; Rueckgabe: Name des Journals."""
        alt, sha = x["pfad"], x["sha256"]
        gruppe = {"id": os.urandom(16).hex(), "art": "ablegen",
                  "schritte": [{"op": "verschiebe", "exemplar": x["exemplar"], "alt": alt, "neu": ziel,
                                "sha256": sha, "groesse": int(x["groesse"] or 0), "grund": "pruefen",
                                "zusatz": {"herkunft": "nutzer", "quelle": ae.PRUEF_UI, "codestand": ae.codestand()}}],
                  "soll": [{"pfad": ziel, "sha256": sha}], "nicht_mehr": [{"pfad": alt}]}
        inventare = [e["id"] for e in lage.liste if e["art"] == "inventarstand"]
        datei = aa.schreibe_vorschlag(self.bereich, {
            "schema": aa.SCHEMA_VORSCHLAG, "art": "pruefen", "wurzel": str(self.wurzel),
            "wurzel_id": self.bereich.name, "umfang": sorted({p.split("/", 1)[0] for p in (alt, ziel)}),
            "codestand": ae.codestand(), "modell": "", "erstellt_ns": time.time_ns(),
            "inventar_ereignis": inventare[-1] if inventare else None, "kennzahl": None, "gruppen": [gruppe]})
        ausgabe: list[str] = []
        try:
            zahlen = aa.anwenden(self.bereich / aa.VORSCHLAEGE / datei.name, self.basis, self.umzug_roh,
                                 self.sicherung, melde=ausgabe.append)
        except Abbruch as exc:
            raise Abgelehnt(f"Nicht ausgeführt: {exc}") from None
        journal = next((z.removeprefix("Journal: ") for z in ausgabe if z.startswith("Journal: ")), "")
        if aa.exitcode(zahlen) == 1:
            raise Abgelehnt(f"Achtung: die Ausführung weicht vom Soll ab. Nichts weiter anklicken und Claude diese "
                            f"Meldung zeigen. Journal: {journal}")
        if zahlen["angewendet"] != 1:
            gruende = ", ".join(sorted(k.removeprefix("grund_") for k in zahlen if k.startswith("grund_")))
            raise Abgelehnt(f"Nicht ausgeführt ({gruende or 'zurückgenommen'}).")
        return journal


def _bilddatei(datei: Path) -> bool:
    try:
        st = os.lstat(datei)
    except OSError:
        return False
    return stat.S_ISREG(st.st_mode) and st.st_size <= are.VORSCHAU_GROESSE


class _Lage:
    """Ein Lesestand aus den Ereignissen: Referenzmenge, Zustand je Dokument, Entscheidung je Dokument."""

    def __init__(self, p: Pruefung) -> None:
        self.bereich = p.bereich
        self.liste = ae.lies(p.bereich)[0]
        self.menge, nachfrage, index = p._menge(self.liste)
        self.sicht = ae.Sicht(self.liste)
        self.damals = ae.Sicht(self.liste[:index + 1])
        self.zahlen, self.offen, self.je = are.zaehle(self.menge, self.sicht)
        self.nachfrage = set(nachfrage)
        # Nachfrage-Karten, deren ergaenzte Ordner noch unbestaetigt sind: Dokument -> diese Felder; sie sind offen
        self.fragt: dict[str, tuple[str, ...]] = {}
        if self.nachfrage:
            zeilen, _tax = ats._bewertet(self.liste, (p.archiv, p.steuer, p.unklar))
            for z in zeilen:
                felder = tuple(f for f in ats.ORDNERFELDER if z["status"][f] == "ergaenzt")
                if felder and z["dokument"] in self.nachfrage:
                    self.fragt[z["dokument"]] = felder
            for dokument in self.fragt:
                alt = self.je.get(dokument)
                if alt in ("bestaetigt", "korrigiert"):
                    self.zahlen[alt] -= 1
                    self.zahlen["offen"] += 1
                    self.offen["teilweise"] += 1
                    self.je[dokument] = "offen"
        self._vorschlaege: dict[str, dict[str, Any]] = {}
        self._entscheidung: dict[str, dict[str, Any]] = {}
        for e in self.liste:
            d = e["daten"]
            if e["art"] == "kette" and d.get("stufe") == "entscheidung" and d.get("vorschlag") and d.get("gruppe"):
                self._entscheidung[self.sicht.dokument(d["dokument"])] = d

    def zusatz(self, dokument: str) -> dict[str, Any]:
        """Der Zusatz der neuesten Entscheidung (Indizien, Wahl des Modells), nur zur Anzeige; sonst leer."""
        d = self._entscheidung.get(dokument)
        if d is None:
            return {}
        name = posixpath.basename(str(d["vorschlag"]))
        if name not in self._vorschlaege:
            try:
                self._vorschlaege[name] = aa.lade_vorschlag(self.bereich / aa.VORSCHLAEGE / name)
            except Abbruch:
                self._vorschlaege[name] = {"gruppen": []}
        for g in self._vorschlaege[name]["gruppen"]:
            if g["id"] == d["gruppe"]:
                return g["schritte"][0].get("zusatz") or {}
        return {}


# --- Server ----------------------------------------------------------------------------------------------------------

class _Anfrage(BaseHTTPRequestHandler):
    server: _Server
    timeout = 60                                   # eine Verbindung ohne Anfrage blockiert nichts auf Dauer

    def log_message(self, *_args: Any) -> None:            # keine Pfade am Bildschirm
        pass

    def _sende(self, status: int, inhalt: bytes, typ: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        kopf = {"Content-Type": typ, "Content-Length": str(len(inhalt)), "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", **(extra or {})}
        for k, v in kopf.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(inhalt)

    def _json(self, status: int, daten: dict[str, Any]) -> None:
        self._sende(status, json.dumps(daten, ensure_ascii=False).encode("utf-8"),
                    "application/json; charset=utf-8")

    def _nein(self, status: int, text: str) -> None:
        self._json(status, {"fehler": text})

    def _adresse(self) -> str:
        return f"{HOST}:{self.server.server_address[1]}"

    def _stimmt_token(self, kandidat: str | None) -> bool:
        return kandidat is not None and hmac.compare_digest(kandidat.encode("utf-8", "replace"),
                                                            self.server.token.encode("utf-8"))

    def _darf_lesen(self) -> bool:
        if self._stimmt_token(self.headers.get(KOPF_TOKEN)):
            return True
        try:
            keks = SimpleCookie(self.headers.get("Cookie") or "").get(cookie_name(self.server.server_address[1]))
        except CookieError:
            return False
        return keks is not None and self._stimmt_token(keks.value)

    def _tue(self, weg: Callable[[], None]) -> None:
        try:
            if (self.headers.get("Host") or "") != self._adresse():      # gegen DNS-Rebinding
                self._nein(421, "falscher Host")
                return
            weg()
        except Abgelehnt as exc:
            self._nein(exc.status, str(exc))
        except Abbruch as exc:
            self._nein(409, str(exc))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:  # noqa: BLE001 - kein Traceback: er kann Dateinamen enthalten
            self.server.pruefung.melde(f"Fehler: {type(exc).__name__}")
            self._nein(500, f"Interner Fehler ({type(exc).__name__}). «pruefen-ui» neu starten.")

    def do_GET(self) -> None:  # noqa: N802 - Name von BaseHTTPRequestHandler
        self._tue(self._lies)

    def do_POST(self) -> None:  # noqa: N802
        self._tue(self._schreibe)

    def _lies(self) -> None:
        teile = urlsplit(self.path)
        if teile.path == "/" and teile.query:
            if not self._stimmt_token((parse_qs(teile.query).get("t") or [None])[0]):
                self._nein(403, "Token fehlt oder stimmt nicht")
                return
            keks = (f"{cookie_name(self.server.server_address[1])}={self.server.token}; Path=/; HttpOnly; "
                    "SameSite=Strict")
            self._sende(303, b"", "text/plain", {"Location": "/", "Set-Cookie": keks})
            return
        if not self._darf_lesen():
            self._nein(403, "Token fehlt. Die Seite über den Befehl «pruefen-ui» öffnen.")
            return
        if teile.path == "/":
            nonce = secrets.token_urlsafe(16)
            seite = SEITE.read_text(encoding="utf-8").replace("{{NONCE}}", nonce) \
                .replace("{{TOKEN}}", self.server.token)
            politik = (f"default-src 'none'; img-src 'self'; script-src 'nonce-{nonce}'; "
                       f"style-src 'nonce-{nonce}'; connect-src 'self'; base-uri 'none'; form-action 'none'; "
                       "frame-ancestors 'none'")
            self._sende(200, seite.encode("utf-8"), "text/html; charset=utf-8", {"Content-Security-Policy": politik})
        elif teile.path == "/api/stand":
            self._json(200, self.server.pruefung.stand())
        elif m := re.fullmatch(r"/bild/([0-9a-f]{32})/(\d{1,4})", teile.path):
            self._sende(200, self.server.pruefung.bild(m[1], int(m[2])), "image/jpeg")
        else:
            self._nein(404, "nicht gefunden")

    def _schreibe(self) -> None:
        origin = self.headers.get("Origin")
        if not self._stimmt_token(self.headers.get(KOPF_TOKEN)) or origin not in (None, f"http://{self._adresse()}"):
            self._nein(403, "Token fehlt oder stimmt nicht. Die Seite über den Befehl «pruefen-ui» öffnen.")
            return
        aktion = {"/api/stimmt": self.server.pruefung.stimmt,
                  "/api/uebernehmen": self.server.pruefung.uebernehmen}.get(self.path)
        if aktion is None:
            self._nein(404, "nicht gefunden")
            return
        try:
            laenge = int(self.headers.get("Content-Length") or 0)
            if not 0 < laenge <= MAX_KOERPER \
                    or not (self.headers.get("Content-Type") or "").startswith("application/json"):
                raise ValueError
            daten = json.loads(self.rfile.read(laenge))
            if not isinstance(daten, dict):
                raise ValueError
        except ValueError:
            self._nein(400, "unlesbare Anfrage")
            return
        self._json(200, aktion(daten))


class _Server(ThreadingHTTPServer):
    daemon_threads = True                          # eine offene Browser-Verbindung haelt das Beenden nicht auf

    def __init__(self, pruefung: Pruefung, token: str, port: int) -> None:
        super().__init__((HOST, port), _Anfrage)
        self.pruefung, self.token = pruefung, token

    def handle_error(self, request: Any, client_address: Any) -> None:
        self.pruefung.melde("Fehler: Verbindung")


def baue_server(pruefung: Pruefung, token: str, port: int = 0) -> _Server:
    try:
        return _Server(pruefung, token, port)
    except OSError:
        raise Abbruch("der Port ist belegt; ohne --port waehlt der Befehl einen freien.") from None


def _laufe(server: _Server) -> None:
    server.serve_forever()


def starte(wurzel: Path | str, basis: Path, umzug: Path, ordner: str | None, sicherung: Path | str | None = None,
           port: int = 0, ohne_browser: bool = False, melde: Callable[[str], None] = print,
           testset: bool = False) -> None:
    """Einlesen, Server auf 127.0.0.1 starten, Browser oeffnen; laeuft bis Ctrl+C."""
    pruefung = Pruefung(wurzel, basis, umzug, ordner, sicherung, melde, testset)
    try:
        pruefung.einlesen()
    except Abgelehnt:
        raise Abbruch("es laeuft schon ein Lauf.") from None
    # 03-05j (SOLL 8, B26): «uebernehmen» braucht keine Vollsicherung mehr (Sicherung je Operation); mit
    # --sicherung prueft anwenden sie zusaetzlich.
    if sicherung is not None and not Path(sicherung).is_dir():
        raise Abbruch("SICHERUNG ist kein Ordner.")
    token = secrets.token_urlsafe(24)
    server = baue_server(pruefung, token, port)
    try:
        for zeile in pruefung.zeilen():
            melde(zeile)
        adresse = f"http://{HOST}:{server.server_address[1]}/"
        if ohne_browser or not webbrowser.open(f"{adresse}?t={token}"):
            melde(f"Im Browser oeffnen: {adresse}?t={token}")
        else:
            melde(f"Der Browser oeffnet {adresse}")
        melde("Beenden mit Ctrl+C.")
        with contextlib.suppress(KeyboardInterrupt):
            _laufe(server)
    finally:
        server.server_close()
        with pruefung.schloss:                     # eine begonnene Aktion laeuft zu Ende
            for zeile in pruefung.zeilen():
                melde(zeile)
