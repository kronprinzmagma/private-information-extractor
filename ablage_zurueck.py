"""Eine Ruecksetz-Engine fuer alle Stufen und den Umzug (Plan 03-05i, 03-SOLL 8, B06).

(2026-11-27): «wichtig ist das alles getrackt wird, dass wir das nachvollziehen können und jede einzelne
Veränderung ggf. rückgängig gemacht werden kann». Die Engine waehlt ruecknehmbare Aenderungen nach Datei, Lauf,
«bis Ereignis» oder Journal, prueft abhaengige spaetere Aenderungen, nimmt in umgekehrter Zeitfolge zurueck und haelt
jede Ruecknahme (auch eine verweigerte) als Ereignis `ruecknahme` fest. `verlauf` zeigt die ganze Geschichte eines
Dokuments. Sie ersetzt den eigenen Datei-Rueckweg aus 03-02g (`ablage_verbessern.py zurueck`, entfernt).

Befehle (im eigenen Terminal, nie in einer Claude-Sitzung auf echten Daten):

    python ablage_benennen.py zurueck WURZEL --datei REL [--bis ID] [--mit-abhaengigen] [--sicherung PFAD]
    python ablage_benennen.py zurueck WURZEL --lauf ID | --bis ID [--mit-abhaengigen] [--sicherung PFAD]
    python ablage_benennen.py zurueck JOURNAL | --alle          (ganzes Journal, wie bisher)
    python ablage_benennen.py verlauf WURZEL REL                 (Seite verlauf-<kurz>.html im Arbeitsbereich)

Z-1 Ruecknehmbar. Physisch: jede abgeschlossene Bewegung oder Veroeffentlichung eines Journals des Werkzeugs
(`journal-*`), erkannt am Ereignis mit `import.schluessel` `<journal>:<zeile>` (`exemplar_ort`, `exemplar_neu`) oder
am Abgleich (`absicht` ausgefuehrt). Darunter: Umbenennen und Einordnen, die Version einer `beziehung` verbessert,
Archivierungen (doppelt, original, doppelt_inhalt, ueberfuehrt). Eine Gruppe ist atomar; Zeilen ohne Gruppe (Umzug
03-01) sind je Zeile eine Gruppe. Logisch (nur ein Ereignis, keine Datei bewegt): `felder`, `bestaetigung` und die
spaeteren Arten `markierung`, `alias`, `jahresordner` (05g/05h; sie stehen schon in `LOGISCH`, die `Sicht` uebergeht
zurueckgenommene). Nicht ruecknehmbar (Historie): `ruecknahme`, `lauf`, `lauf_ende`, `inventarstand`,
`exemplar_neu` aus dem Inventar, `kette`, `stufe`, `messung`, `merkmal`, `durchlauf`, `durchlauf_ende`,
`referenzmenge`, `korpus`, `kennzahl`, Rueckweg-Zeilen (`zurueck_gruppe`, `ruecknahme`, `verbessern_zurueck`).
Ein Stufenergebnis setzt `neu-einlesen` zurueck (Ereignis `stufe_zurueck`), nicht die Engine. Bewegungen vom Nutzer
(`wie: extern`) macht der Nutzer im Finder rueckgaengig; die Engine nimmt sie nie zurueck.

Z-2 Ereignis `ruecknahme` = {ziele [IDs], dokumente [IDs], auswahl {art: datei | lauf | bis | journal, wert},
abhaengige [IDs], modus (ohne | mit | verweigert), journal (Name | null), ergebnis (ausgefuehrt | teilweise |
verweigert), grund, erledigt [IDs]}. `erledigt` nennt, was wirklich zurueckgenommen ist; die Sicht wendet diese
logischen Ereignisse beim Falten nicht mehr an, physische wirken ueber die importierten Rueckbewegungen.

Z-3 Abhaengigkeiten (vor jeder Ruecknahme, Bildschirm nur Zahlen, Liste in `zurueck-vorschau.html`): spaetere
ruecknehmbare Aenderungen desselben Dokuments (alle Versionen; damit auch die Version nur mit ihren Nachfolgern),
Folgebewegungen vom Zielort (eine Bewegung vom Nutzer sperrt: `nutzer_bewegt`), Beziehung doppelt (das behaltene
Exemplar bewegt sich nicht ohne sein archiviertes Duplikat), gleiche Gruppe (atomar). Ohne `--mit-abhaengigen`
verweigert die Engine (Exit 2, Zahl der Abhaengigen); mit nimmt sie alles streng umgekehrt chronologisch zurueck.
Schon Zurueckgenommenes zaehlt als `schon_zurueck`, nicht als Fehler; eine Ruecknahme wird nie selbst zurueckgenommen
(erneutes Anwenden ist ein neuer Lauf).

Z-4 Physisch ueber einen Vorschlag der Art `zurueck` und `aa.anwenden` (Journal `zurueck-*`, gleiche Pruefung,
Sicherung, Abgleich wie jedes Anwenden): je urspruenglicher Gruppe eine Rueckgruppe; jedes Exemplar geht an seinen
Ort vor der Gruppe, eine veroeffentlichte Datei ins Archiv (`zurueckgenommen/`, bei einer Verbesserung ueber
`--datei`/`--lauf`/`--bis` `verbessert-zurueck/`). Nichts wird geloescht. Gruppen, die dieselben Exemplare oder Pfade
beruehren, laufen in getrennten Vorschlaegen nacheinander (jede Pruefung sieht den Stand nach der vorigen). Der ganze
Journal-Rueckweg (`zurueck JOURNAL | --alle`) laeuft ueber `um.zurueck` wie bisher (einziger Aufrufer neben dem Umzug
03-01); hat die Engine schon Teile dieses oder eines neueren Journals zurueckgenommen, uebergeht sie diese und nimmt
den Rest ueber `anwenden` zurueck.

Z-5 `--lauf` (03-05m Teil 4, Befund 05m-3 Frage 3): ausgewaehlt wird jeder Schritt eines Journals, in dessen Kopf
die ID des Durchlaufs steht (`aa.anwenden(durchlauf=)`), dazu wie bisher die Gruppen aus den `kette`-Ereignissen und
die logischen Ereignisse des Laufs. So kommt auch zurueck, was ein Halt oder Abbruch vor dem `kette`-Ereignis seiner
Stufe bewegt hat. Alte Journale ohne ID gehen wie bisher nur ueber `kette`. Nach der Ruecknahme zaehlt `rest`, was
vom Lauf noch offen ist (nicht zurueckgenommene Ziele und bewegende Zeilen seiner Journale, die die Engine nicht als
Schritt kennt); ein Rest meldet sich als Zeile `Zurueck: rest=N`, Ergebnis `teilweise` und Exit 4, nie als Erfolg.
Der Rueckbau der Jahresordner vor dem Ereignis `durchlauf` (03-05v) gehoert nicht zum Lauf: er hat noch keine ID
und geht ueber `zurueck JOURNAL` zurueck.

Rueckweg «Duplikat ausgelagert» (03-05o, 03-SOLL 8, 2026-11-29 «Ja, 30 Tage»): die zweite Kopie liegt lokal
im Arbeitsbereich (`doppelt-lokal/<sha256>.pdf`). Das Ereignis `ausgelagert` (importiert aus der Journalzeile
`auslagern`) ist ein ruecknehmbarer Schritt; `_rueckgruppe` macht daraus einen Schritt `veroeffentliche` aus der
lokalen Kopie an den alten Ort mit `wiederhergestellt` (das alte Exemplar kehrt zurueck, Ereignis `zurueckgeholt`;
ein zurueckgeholtes Dokument wird nie wieder ausgelagert). Nach Ablauf der 30 Tage ist die Kopie entfernt und der
Schritt nicht mehr ruecknehmbar (Grund `entfernt`, Exit 2).
"""

from __future__ import annotations

import html
import time
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

import ablage_anwenden as aa
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_umzug as um
import lokal_aufbereiten as auf

Abbruch = af.Abbruch
ART = "zurueck"
GRUND = ae.GRUND_RUECKNAHME
PHYSISCH = ("exemplar_ort", "exemplar_neu", "absicht",
            "ausgelagert")          # 03-05o: ein lokal ausgelagertes Duplikat, holbar bis zur Frist
LOGISCH = ("felder", "bestaetigung", "markierung", "alias", "art_alias", "jahresordner")      # art_alias: 03-05n
# 03-05m: ein entfernter leerer alter Ordner (SOLL 13); die Ruecknahme legt ihn wieder an (nach den Rueckbewegungen,
# Journalzeile `ordner` ueber `um._lege_eltern_an`). Eine entfernte `.DS_Store` kommt nicht zurueck (05v).
ORDNER = ("altordner_entfernt",)
UMKEHR = {**{a: "physisch" for a in PHYSISCH}, **{a: "logisch" for a in LOGISCH}, **{a: "ordner" for a in ORDNER}}
NICHT_RUECKNEHMBAR = ("ruecknahme", "lauf", "lauf_ende", "inventarstand", "kette", "stufe", "messung", "merkmal",
                      "durchlauf", "durchlauf_ende", "referenzmenge", "korpus", "kennzahl", "stufe_zurueck",
                      "rohlesung", "datumskandidaten",       # 03-05s: Beobachtungen, kein Rueckweg noetig
                      "zahlen_unsicher",                     # Plan B: Beobachtung an einer Fassung
                      "testset")                             # 03-05u: eingefrorene Fassung, nur Zahlen
RUECKWEG_GRUENDE = ("zurueck_gruppe", GRUND, "verbessern_zurueck")
AUSWAHL = ("datei", "lauf", "bis", "journal")
GRUENDE = ("nicht_vorhanden", "nicht_verbessert", "nicht_ruecknehmbar", "verschoben", "veraendert", "fehlt",
           "nutzer_bewegt", "abhaengig", "paket", "anwenden",
           "entfernt")              # 03-05o: die lokale Kopie ist nach der Frist entfernt, nicht mehr ruecknehmbar
ARCHIV_ZURUECK = "zurueckgenommen"
ARCHIV_VERBESSERT = "verbessert-zurueck"
ARCHIVIERT = ("doppelt", "original", "doppelt_inhalt")
VORSCHAU = "zurueck-vorschau.html"
ZAHLEN = ("ziele", "abhaengige", "verweigert", "schon_zurueck", "zurueck", "logisch")
BEWEGEND = ("verschiebe", "veroeffentliche", "auslagern")
HINWEIS_ALT = ("Hinweis: dieser Lauf ist aelter als die Lauf-ID im Journal; was ein Halt oder Abbruch bewegt hat, "
               "geht nur ueber `zurueck JOURNAL` zurueck (Journale vom neuesten zum aeltesten).")


def _nfc(pfad: Any) -> str:
    return um.nfc(str(pfad))


# --- Was ruecknehmbar ist ------------------------------------------------------------------------------------

class Stand:
    """Ruecknehmbare Schritte (aus Journalen) und logische Ereignisse, mit dem, was schon zurueckgenommen ist."""

    def __init__(self, liste: list[dict[str, Any]], sicht: ae.Sicht, umzug: Path, wurzel: Path) -> None:
        self.liste, self.sicht = liste, sicht
        self.journale: dict[str, tuple[dict[str, Any], list[dict[str, Any]], int]] = {}
        for zeit, datei, kopf, zeilen in ae._journale(umzug, str(wurzel)):
            self.journale[datei.name] = (kopf, zeilen, zeit)
        self.um_zurueck = um._zurueckgenommen(umzug) if Path(umzug).is_dir() else set()
        self.erledigt: set[str] = set()
        self.ereignis: dict[str, dict[str, Any]] = {e["id"]: e for e in liste}
        self.schritte: dict[str, dict[str, Any]] = {}
        self.gruppen: dict[str, list[str]] = defaultdict(list)
        self.logisch: dict[str, dict[str, Any]] = {}
        gesehen: set[tuple[str, int]] = set()
        for e in liste:
            d, imp = e["daten"], e.get("import") or {}
            if e["art"] == "ruecknahme":
                self.erledigt.update(d.get("erledigt") or [])
            elif e["art"] in ("exemplar_ort", "exemplar_neu", "ausgelagert") and imp.get("quelle") == "journal":
                name, _, nr = str(imp.get("schluessel")).rpartition(":")
                if nr.isdigit():
                    self._schritt(e, name, int(nr), d.get("exemplar"), gesehen)
            elif e["art"] == "absicht" and d.get("ergebnis") == "ausgefuehrt" and d.get("exemplar"):
                self._schritt(e, str(d.get("journal")), int(d.get("zeile") or 0), d["exemplar"], gesehen)
            elif e["art"] in LOGISCH or e["art"] in ORDNER:
                self.logisch[e["id"]] = e
        self.gruppen = dict(self.gruppen)

    def _schritt(self, e: dict[str, Any], name: str, nr: int, exemplar: Any, gesehen: set) -> None:
        if not name.startswith("journal-") or name not in self.journale or (name, nr) in gesehen \
                or not isinstance(exemplar, str):
            return
        kopf, zeilen, _zeit = self.journale[name]
        if nr >= len(zeilen):
            return
        z = zeilen[nr]
        if z.get("art") not in ("verschiebe", "veroeffentliche", "auslagern") or z.get("grund") in RUECKWEG_GRUENDE:
            return
        gerollt = {y.get("gruppe") for y in zeilen if y.get("art") == "gruppe_zurueckgerollt"}
        if z.get("gruppe") and z["gruppe"] in gerollt:
            return
        gesehen.add((name, nr))
        beziehung = z.get("beziehung") if isinstance(z.get("beziehung"), dict) else {}
        schluessel = f"{name}#{z['gruppe']}" if z.get("gruppe") else f"{name}:{nr}"
        self.schritte[e["id"]] = {
            "id": e["id"], "ns": e["ns"], "journal": name, "zeile": nr, "gruppe": schluessel, "op": z["art"],
            "alt": z.get("alt"), "neu": z.get("neu"), "sha256": z.get("sha256"), "groesse": z.get("groesse"),
            "exemplar": exemplar, "grund": z.get("grund"), "paket": bool(z.get("paket")),
            "verbessert": beziehung.get("art") == "verbessert" or z.get("grund") == "verbessert",
            "dokument": self.sicht.dokument(exemplar)}
        self.gruppen[schluessel].append(e["id"])

    # --- Abfragen ---

    def schon(self, kennung: str) -> bool:
        """Ist dieser Schritt oder dieses logische Ereignis schon zurueckgenommen?"""
        if kennung in self.erledigt:
            return True
        s = self.schritte.get(kennung)
        return bool(s and s["journal"] in self.um_zurueck)

    def gruppe_schon(self, gruppe: str) -> bool:
        return all(self.schon(k) for k in self.gruppen[gruppe])

    def gruppe_ns(self, gruppe: str) -> int:
        return max(self.schritte[k]["ns"] for k in self.gruppen[gruppe])

    def dokumente(self, ziel: str) -> set[str]:
        if ziel in self.gruppen:
            return {self.schritte[k]["dokument"] for k in self.gruppen[ziel]}
        d = self.logisch[ziel]["daten"]
        traeger = d.get("dokument") or d.get("exemplar")
        return {self.sicht.dokument(traeger)} if isinstance(traeger, str) else set()

    def ns(self, ziel: str) -> int:
        return self.gruppe_ns(ziel) if ziel in self.gruppen else self.logisch[ziel]["ns"]

    def offen(self) -> list[str]:
        """Alle offenen Ziele (Gruppen-Schluessel und logische IDs)."""
        return [g for g in self.gruppen if not self.gruppe_schon(g)] + \
            [k for k in self.logisch if not self.schon(k)]

    def gruppe_von(self, kennung: str) -> str | None:
        s = self.schritte.get(kennung)
        return s["gruppe"] if s else None

    def ids(self, ziel: str) -> list[str]:
        return list(self.gruppen[ziel]) if ziel in self.gruppen else [ziel]


# --- Auswahl -----------------------------------------------------------------------------------------------------

class Verweigert(Exception):
    def __init__(self, grund: str, text: str) -> None:
        super().__init__(text)
        self.grund = grund


def auswahl(stand: Stand, art: str, wert: str, bis: str | None = None) -> tuple[list[str], int]:
    """(Ziele, schon zurueckgenommen) fuer eine Auswahl; Ziele sind Gruppen-Schluessel oder logische IDs."""
    if art not in AUSWAHL:
        raise Abbruch("unbekannte Auswahl.")
    schon = 0
    if art == "datei":
        x = stand.sicht.zuletzt_an(_nfc(wert).strip("/"))
        if x is None:
            raise Verweigert("nicht_vorhanden", "nicht_vorhanden: an diesem Pfad lag nie ein Dokument.")
        dokument = stand.sicht.dokument(x["exemplar"])
        gruppen = sorted({s["gruppe"] for s in stand.schritte.values() if s["dokument"] == dokument},
                         key=stand.gruppe_ns, reverse=True)
        if not gruppen:
            raise Verweigert("nicht_verbessert",
                             "nicht_verbessert: an dieser Datei hat das Werkzeug nichts geaendert.")
        if bis is not None:
            gruppe = stand.gruppe_von(bis)
            if gruppe is None or gruppe not in gruppen:
                raise Verweigert("nicht_ruecknehmbar",
                                 "nicht_ruecknehmbar: das Ereignis gehoert nicht zu dieser Datei.")
            return ([], 1) if stand.gruppe_schon(gruppe) else ([gruppe], 0)
        for g in gruppen:
            if not stand.gruppe_schon(g):
                return [g], schon
            schon += 1
        return [], schon
    if art == "bis":
        e = stand.ereignis.get(wert)
        if e is None or (wert not in stand.schritte and wert not in stand.logisch):
            raise Verweigert("nicht_ruecknehmbar",
                             "nicht_ruecknehmbar: dieses Ereignis laesst sich nicht zuruecknehmen.")
        ziele = []
        for z in {*stand.gruppen, *stand.logisch}:
            if stand.ns(z) >= e["ns"]:
                if (z in stand.gruppen and stand.gruppe_schon(z)) or (z in stand.logisch and stand.schon(z)):
                    schon += 1
                else:
                    ziele.append(z)
        return ziele, schon
    if art == "lauf":
        gruppen_ids = {e["daten"].get("gruppe") for e in stand.liste
                       if e["art"] == "kette" and e["daten"].get("durchlauf") == wert and e["daten"].get("gruppe")}
        journale = set(lauf_journale(stand, wert))                   # Z-5: auch nach Halt oder Abbruch
        kandidaten = {s["gruppe"] for s in stand.schritte.values()
                      if s["gruppe"].partition("#")[2] in gruppen_ids or stand.ereignis[s["id"]]["lauf"] == wert
                      or s["journal"] in journale}
        # `durchlauf` in den Daten: entfernte Altordner (05m) und Bestaetigungen der Angleichung (2026-12-01)
        kandidaten |= {k for k, e in stand.logisch.items()
                       if e["lauf"] == wert or e["daten"].get("durchlauf") == wert}
    else:                                                              # journal
        kandidaten = {s["gruppe"] for s in stand.schritte.values() if s["journal"] == wert}
    ziele = []
    for z in kandidaten:
        if (z in stand.gruppen and stand.gruppe_schon(z)) or (z in stand.logisch and stand.schon(z)):
            schon += 1
        else:
            ziele.append(z)
    return ziele, schon


def lauf_alt(stand: Stand, wert: str) -> bool:
    """Ein Durchlauf ohne Marke `journal_kopf` (vor 03-05m Teil 4): sein Rest laesst sich nicht pruefen (Z-5)."""
    e = stand.ereignis.get(wert)
    return bool(e and e["art"] == "durchlauf" and not e["daten"].get("journal_kopf"))


def lauf_journale(stand: Stand, wert: str) -> list[str]:
    """Journale des Werkzeugs, in deren Kopf diese Durchlauf-ID steht (Z-5)."""
    return sorted(n for n, (kopf, _z, _t) in stand.journale.items()
                  if n.startswith("journal-") and kopf.get("durchlauf") == wert)


def rest(stand: Stand, wert: str) -> int:
    """Was vom Lauf `wert` noch nicht zurueckgenommen ist (Z-5), unabhaengig von der Auswahl gezaehlt: offene Ziele aus
    `kette` und logischen Ereignissen, offene Gruppen seiner Journale und bewegende Zeilen dieser Journale, die die
    Engine nicht als Schritt kennt (ausser einer Absicht, die nachweislich nie ausgefuehrt wurde)."""
    ziele, _schon = auswahl(stand, "lauf", wert)
    offen: set[Any] = set(ziele)
    absicht = {(e["daten"].get("journal"), e["daten"].get("zeile")): e["daten"].get("ergebnis")
               for e in stand.liste if e["art"] == "absicht"}
    schritt = {(s["journal"], s["zeile"]): s for s in stand.schritte.values()}
    for name in lauf_journale(stand, wert):
        if name in stand.um_zurueck:
            continue
        _kopf, zeilen, _zeit = stand.journale[name]
        gerollt = {y.get("gruppe") for y in zeilen if y.get("art") == "gruppe_zurueckgerollt"}
        for nr, z in enumerate(zeilen):
            if z.get("art") not in BEWEGEND or z.get("grund") in RUECKWEG_GRUENDE \
                    or (z.get("gruppe") and z["gruppe"] in gerollt):
                continue
            s = schritt.get((name, nr))
            if s is not None:
                if not stand.schon(s["id"]):
                    offen.add(s["gruppe"])
            elif absicht.get((name, nr)) != "nicht_ausgefuehrt":
                offen.add((name, nr))
    return len(offen)


def abhaengige(stand: Stand, ziele: list[str], bereich: Path | None = None) -> tuple[list[str], Counter]:
    """(Abhaengige, Sperren) nach Z-3, als Huelle: auch was von den Abhaengigen abhaengt.

    Ein seither fehlendes, weggeschobenes Original sperrt nicht, wenn seine Kopie in `originale/` liegt (03-05j).
    """
    offen = [z for z in stand.offen() if z not in ziele]
    nach_exemplar: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in stand.liste:
        if e["art"] in ("exemplar_ort", "exemplar_fehlt"):
            nach_exemplar[e["daten"].get("exemplar")].append(e)
    behalten: dict[str, list[tuple[str, str]]] = defaultdict(list)     # behaltenes Exemplar -> (Duplikat, Art)
    for e in stand.liste:
        d = e["daten"]
        if e["art"] == "beziehung" and d.get("art") in ARCHIVIERT:
            neu, alt = (d.get("neu") or {}).get("exemplar"), (d.get("alt") or {}).get("exemplar")
            if isinstance(neu, str) and isinstance(alt, str):
                behalten[neu].append((alt, d["art"]))
    sperren: Counter = Counter()
    huelle, arbeit, dazu = set(ziele), list(ziele), []
    while arbeit:
        z = arbeit.pop()
        docs, ns = stand.dokumente(z), stand.ns(z)
        neu: set[str] = set()
        for o in offen:
            if o not in huelle and stand.ns(o) > ns and stand.dokumente(o) & docs:
                neu.add(o)
        if z in stand.gruppen:
            for k in stand.gruppen[z]:
                s = stand.schritte[k]
                for e in nach_exemplar.get(s["exemplar"], []):
                    if e["ns"] <= ns:
                        continue
                    if e["art"] == "exemplar_fehlt":
                        if not (s["op"] == "verschiebe" and _original(bereich, s["sha256"])):
                            sperren["fehlt"] += 1
                    elif e["daten"].get("wie") == "extern":
                        sperren["nutzer_bewegt"] += 1
                if s["op"] != "verschiebe":
                    continue
                for duplikat, art in behalten.get(s["exemplar"], []):
                    for o in offen:
                        if o in huelle or o not in stand.gruppen:
                            continue
                        if any(stand.schritte[j]["exemplar"] == duplikat and stand.schritte[j]["grund"] == art
                               for j in stand.gruppen[o]):
                            neu.add(o)
        for o in neu:
            huelle.add(o)
            dazu.append(o)
            arbeit.append(o)
    return dazu, sperren


# --- Rueckgruppe ---------------------------------------------------------------------------------------------

def _herkunft_vor(liste: list[dict[str, Any]], exemplar: str, ns: int) -> str:
    herkunft = "zurueck"
    for e in liste:
        if e["ns"] >= ns:
            break
        if e["art"] == "name" and e["daten"].get("exemplar") == exemplar and e["daten"].get("herkunft"):
            herkunft = e["daten"]["herkunft"]
    return herkunft


def _original(bereich: Path | None, sha: Any) -> str | None:
    """`originale/<sha256>.pdf` (03-05j), wenn die Kopie im Arbeitsbereich liegt und stimmt; relativ zum Bereich."""
    if bereich is None or not isinstance(sha, str):
        return None
    for endung in (".pdf", *aa.BILD_ENDUNGEN):          # ein umgewandeltes Bild behaelt seine Endung (03-05r)
        datei = Path(bereich) / aa.ORIGINALE / f"{sha}{endung}"
        try:
            if datei.is_file() and not datei.is_symlink() and um.inhalt_sha(datei, False) == sha:
                return f"{aa.ORIGINALE}/{sha}{endung}"
        except OSError:
            pass
    return None


def _lokal(bereich: Path | None, sha: Any) -> str | None:
    """`doppelt-lokal/<sha256>.pdf` (03-05o), wenn die ausgelagerte Kopie noch da ist und stimmt; relativ."""
    if bereich is None or not isinstance(sha, str):
        return None
    datei = Path(bereich) / aa.LOKAL / f"{sha}.pdf"
    try:
        if datei.is_file() and not datei.is_symlink() and um.inhalt_sha(datei, False) == sha:
            return f"{aa.LOKAL}/{sha}.pdf"
    except OSError:
        pass
    return None


def _rueckgruppe(stand: Stand, gruppe: str, sicht: ae.Sicht, liste: list[dict[str, Any]], wurzel: Path,
                 archiv: str, belegt: set[str], journal_modus: bool,
                 bereich: Path | None = None) -> tuple[dict[str, Any] | None, str | None]:
    """(Rueckgruppe | None, Grund | None); (None, None) heisst: liegt schon alles zurueck.

    Fehlt ein weggeschobenes Original (z. B. die Archivkopie), aber seine Kopie liegt in `originale/` (03-05j), wird
    es von dort an seinen alten Ort veroeffentlicht (Kopie ueber `erzeugt/`, die 0400-Datei bleibt liegen) und
    bekommt sein altes Exemplar zurueck (`wiederhergestellt`).
    """
    schritte = [stand.schritte[k] for k in stand.gruppen[gruppe]]
    je: dict[str, dict[str, Any]] = {}
    for nr, s in enumerate(sorted(schritte, key=lambda s: s["zeile"])):
        if s["paket"]:
            return None, "paket"
        eintrag = je.setdefault(s["exemplar"], {"erst": s, "nr": nr, "neu": s["neu"], "sha": s["sha256"]})
        eintrag.update(nr=nr, neu=s["neu"])
    rueck, soll, quellen = [], [], []
    for exemplar, eintrag in sorted(je.items(), key=lambda t: -t[1]["nr"]):
        erst = eintrag["erst"]
        x = sicht.x.get(exemplar)
        if erst["op"] == "auslagern":                     # 03-05o: aus der lokalen Kopie an den alten Ort
            if x is not None and not x["fehlt"] and x["sha256"] == eintrag["sha"]:
                if _nfc(x["pfad"]) == _nfc(erst["alt"]):
                    continue
                return None, "verschoben"
            quelle = _lokal(bereich, eintrag["sha"])
            if x is None or x.get("entfernt") or quelle is None:
                return None, "entfernt"
            rueck.append({"op": "veroeffentliche", "quelle": quelle, "neu": erst["alt"], "sha256": eintrag["sha"],
                          "grund": GRUND, "zusatz": {"herkunft": _herkunft_vor(liste, exemplar, erst["ns"]),
                                                     "ruecknahme_von": gruppe, "wiederhergestellt": exemplar}})
            soll.append({"pfad": erst["alt"], "sha256": eintrag["sha"]})
            continue
        quelle = _original(bereich, eintrag["sha"]) if erst["op"] == "verschiebe" else None
        if (x is None or x["fehlt"]) and quelle is not None:
            rueck.append({"op": "veroeffentliche", "quelle": quelle, "neu": erst["alt"], "sha256": eintrag["sha"],
                          "grund": GRUND, "zusatz": {"herkunft": _herkunft_vor(liste, exemplar, erst["ns"]),
                                                     "ruecknahme_von": gruppe, "wiederhergestellt": exemplar}})
            soll.append({"pfad": erst["alt"], "sha256": eintrag["sha"]})
            continue
        if x is None or x["fehlt"]:
            return None, "fehlt"
        if x["sha256"] != eintrag["sha"]:
            return None, "veraendert"
        pfad = _nfc(x["pfad"])
        if erst["op"] == "veroeffentliche":
            if pfad != _nfc(eintrag["neu"]):
                return None, "verschoben"
            unter = ARCHIV_VERBESSERT if erst["verbessert"] and not journal_modus else ARCHIV_ZURUECK
            ziel = um._freier_ort(wurzel, f"{archiv}/{unter}/{eintrag['neu']}", belegt)
        else:
            if pfad == _nfc(erst["alt"]):
                continue                                      # liegt schon an seinem Ort vor der Gruppe
            if pfad != _nfc(eintrag["neu"]):
                return None, "verschoben"
            ziel = erst["alt"]
        rueck.append({"op": "verschiebe", "exemplar": exemplar, "alt": x["pfad"], "neu": ziel, "sha256": x["sha256"],
                      "groesse": int(x["groesse"] or 0), "grund": GRUND,
                      "zusatz": {"herkunft": _herkunft_vor(liste, exemplar, erst["ns"]), "ruecknahme_von": gruppe}})
        soll.append({"pfad": ziel, "sha256": x["sha256"]})
        quellen.append(x["pfad"])
    if not rueck:
        return None, None
    ziele = {_nfc(z["pfad"]) for z in soll}
    return {"id": uuid.uuid4().hex, "art": ART, "schritte": rueck, "soll": soll,
            "nicht_mehr": [{"pfad": q} for q in quellen if _nfc(q) not in ziele]}, None


def _beruehrt(g: dict[str, Any]) -> tuple[set[str], set[str]]:
    return ({s.get("exemplar") or s["zusatz"].get("wiederhergestellt") for s in g["schritte"]},
            {_nfc(p).casefold() for s in g["schritte"] for p in (s.get("alt"), s["neu"]) if p})


# --- Ausfuehren --------------------------------------------------------------------------------------------------

def _vorbereiten(wurzel: Path | str, basis: Path, umzug: Path) -> tuple[Path, Path, Path]:
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    umzug = um._arbeit(umzug)
    um.binde_umzug(umzug, wurzel)
    ae.nachtragen(bereich, umzug, wurzel)
    return wurzel, bereich, umzug


def _stand(wurzel: Path, bereich: Path, umzug: Path) -> Stand:
    liste = ae.lies(bereich)[0]
    return Stand(liste, ae.Sicht(liste), umzug, wurzel)


def _schreibe_ruecknahme(bereich: Path, daten: dict[str, Any]) -> str:
    with ae.Schreiber(bereich, bereich.name, "zurueck", {"auswahl": daten["auswahl"]["art"]}) as s:
        return s.schreibe("ruecknahme", daten)


def _vorschlag(wurzel: Path, bereich: Path, gruppen: list[dict[str, Any]]) -> Path:
    liste = ae.lies(bereich)[0]
    stand = [e["id"] for e in liste if e["art"] == "inventarstand"]
    pfade = [p for g in gruppen for s in g["schritte"] for p in (s.get("alt"), s["neu"]) if p]
    return aa.schreibe_vorschlag(bereich, {
        "schema": aa.SCHEMA_VORSCHLAG, "art": ART, "wurzel": str(wurzel), "wurzel_id": bereich.name,
        "umfang": sorted({um._teile(p)[0] for p in pfade}), "codestand": ae.codestand(), "modell": "",
        "erstellt_ns": time.time_ns(), "inventar_ereignis": stand[-1] if stand else None, "kennzahl": None,
        "gruppen": gruppen})


def zuruecknehmen(wurzel: Path | str, basis: Path, umzug: Path, art: str, wert: str, bis: str | None = None,
                  mit_abhaengigen: bool = False, sicherung: Path | None = None,
                  melde: Callable[[str], None] = print, ziele: list[str] | None = None) -> Counter:
    """Auswahl → Abhaengigkeiten → Vorschau → Ruecknahme (umgekehrt chronologisch) → Ereignis `ruecknahme`.

    Rueckgabe: Zaehler (`ZAHLEN` und die Zahlen von anwenden); `exitcode` macht daraus den Exit.
    """
    wurzel, bereich, umzug = _vorbereiten(wurzel, basis, umzug)
    um.inventar(wurzel, umzug)                       # Nutzer-Aenderungen sehen, bevor etwas zurueckgeht
    ae.nachtragen(bereich, umzug, wurzel)
    stand = _stand(wurzel, bereich, umzug)
    zahlen: Counter = Counter()
    eintrag: dict[str, Any] = {"auswahl": {"art": art, "wert": wert if bis is None else f"{wert}@{bis}"},
                               "journal": None, "erledigt": [], "abhaengige": [], "ziele": [], "dokumente": []}
    try:
        if ziele is None:
            ziele, schon = auswahl(stand, art, wert, bis)
        else:
            schon = 0
        zahlen["schon_zurueck"] += schon
        dazu, sperren = abhaengige(stand, ziele, bereich)
        alle = sorted([*ziele, *dazu], key=stand.ns, reverse=True)
        eintrag.update(ziele=[k for z in ziele for k in stand.ids(z)],
                       abhaengige=[k for z in dazu for k in stand.ids(z)],
                       dokumente=sorted(set().union(*(stand.dokumente(z) for z in alle)) if alle else set()))
        zahlen.update(ziele=len(ziele), abhaengige=len(dazu))
        _vorschau(bereich, stand, ziele, dazu, sperren)
        if sperren:
            grund = next(iter(sorted(sperren)))
            raise Verweigert(grund, f"{grund}: eine spaetere Aenderung von aussen haengt daran.")
        if dazu and not mit_abhaengigen:
            raise Verweigert("abhaengig", f"abhaengig: {len(dazu)} spaetere Aenderungen haengen daran "
                                          "(--mit-abhaengigen nimmt sie mit).")
        _pruefe_inhalt(stand, alle, bereich)
    except Verweigert as exc:
        zahlen["verweigert"] += 1
        _schreibe_ruecknahme(bereich, {**eintrag, "modus": "verweigert", "ergebnis": "verweigert",
                                       "grund": exc.grund})
        melde(_zeile(zahlen))
        raise Abbruch(str(exc)) from None
    if not alle:
        melde(_zeile(zahlen))
        if art == "lauf":                                # Z-5: nichts gewaehlt heisst nicht, nichts offen
            zahlen["rest"] = rest(stand, wert)
            melde(f"Zurueck: rest={zahlen['rest']}")
            if lauf_alt(stand, wert):
                melde(HINWEIS_ALT)
        return zahlen
    erledigt, grund, journale = _fuehre_aus(stand, alle, wurzel, bereich, basis, umzug, sicherung, art, melde,
                                            zahlen)
    eintrag.update(erledigt=erledigt, journal=journale[-1] if journale else None)
    ergebnis = "ausgefuehrt" if grund is None else ("teilweise" if erledigt else "verweigert")
    if art == "lauf":                                    # Z-5: der Rest des Laufs nach dieser Ruecknahme
        stand.erledigt.update(erledigt)
        zahlen["rest"] = rest(stand, wert)
        eintrag["rest"] = zahlen["rest"]
        if zahlen["rest"] and ergebnis == "ausgefuehrt":
            ergebnis = "teilweise"
    _schreibe_ruecknahme(bereich, {**eintrag, "modus": "mit" if dazu else "ohne", "ergebnis": ergebnis,
                                   "grund": grund or ""})
    ae.nachtragen(bereich, umzug, wurzel)
    if ergebnis == "verweigert":
        zahlen["verweigert"] += 1
    elif ergebnis == "teilweise":
        zahlen["teilweise"] += 1
    melde(_zeile(zahlen))
    if art == "lauf":
        melde(f"Zurueck: rest={zahlen['rest']}")
        if lauf_alt(stand, wert):
            melde(HINWEIS_ALT)
    if ergebnis == "verweigert" and grund in GRUENDE and grund != "anwenden":
        raise Abbruch(f"{grund}: nichts zurueckgenommen.")
    return zahlen


def _pruefe_inhalt(stand: Stand, alle: list[str], bereich: Path | None = None) -> None:
    """Vor dem ersten Schritt: jedes betroffene Exemplar ist vorhanden und hat noch seine Bytes.

    Ein fehlendes, weggeschobenes Original mit geprueft gesicherter Kopie in `originale/` (03-05j) gilt als vorhanden.
    """
    for z in alle:
        for k in stand.gruppen.get(z, []):
            s = stand.schritte[k]
            if s["paket"]:
                raise Verweigert("paket", "paket: ein Ordnerpaket geht nur ueber `zurueck JOURNAL` zurueck.")
            x = stand.sicht.x.get(s["exemplar"])
            if (x is None or x["fehlt"]) and s["op"] == "verschiebe" and _original(bereich, s["sha256"]):
                continue
            if s["op"] == "auslagern":                    # 03-05o
                if (x is None or x["fehlt"]) and (x is None or x.get("entfernt") or not _lokal(bereich, s["sha256"])):
                    raise Verweigert("entfernt", "entfernt: die lokale Kopie ist nach der Frist entfernt.")
                continue
            if x is None or x["fehlt"]:
                raise Verweigert("fehlt", "fehlt: eine betroffene Datei liegt nicht mehr in der Ablage.")
            if x["sha256"] != s["sha256"]:
                raise Verweigert("veraendert", "veraendert: eine betroffene Datei wurde seither veraendert.")


def _fuehre_aus(stand: Stand, alle: list[str], wurzel: Path, bereich: Path, basis: Path, umzug: Path,
                sicherung: Path | None, art: str, melde: Callable[[str], None],
                zahlen: Counter) -> tuple[list[str], str | None, list[str]]:
    """In umgekehrter Zeitfolge; physische Gruppen gebuendelt, solange sie nichts teilen. Halt beim ersten Fehler."""
    archiv = um.archivname(umzug)
    erledigt: list[str] = []
    journale: list[str] = []

    def mitschreiben(text: str) -> None:
        if text.startswith("Journal: "):
            journale.append(text.split(": ", 1)[1])
        melde(text)

    def anwenden(buendel: list[tuple[str, dict[str, Any]]]) -> str | None:
        datei = _vorschlag(wurzel, bereich, [g for _z, g in buendel])
        angewendet = aa.anwenden(datei, basis, umzug, sicherung, melde=mitschreiben, praefix="zurueck")
        zahlen.update({k: v for k, v in angewendet.items() if k in aa_ZAHLEN})
        ergebnis = {e["daten"]["gruppe"]: e["daten"]["ergebnis"] for e in ae.lies(bereich)[0] if e["art"] == "gruppe"}
        for z, g in buendel:
            if ergebnis.get(g["id"]) != "angewendet":
                return "anwenden"
            erledigt.extend(stand.ids(z))
            zahlen["zurueck"] += 1
        return None

    buendel: list[tuple[str, dict[str, Any]]] = []
    exemplare: set[str] = set()
    pfade: set[str] = set()
    belegt: set[str] = set()
    ordner: list[str] = []                                  # 03-05m: entfernte alte Ordner, am Ende anlegen
    liste = ae.lies(bereich)[0]
    sicht = ae.Sicht(liste)
    for z in alle:
        if z in stand.logisch and stand.logisch[z]["art"] in ORDNER:
            ordner.append(z)
            continue
        if z not in stand.gruppen:
            if buendel:                                      # Reihenfolge: zuerst die neueren Bewegungen
                grund = anwenden(buendel)
                buendel, exemplare, pfade = [], set(), set()
                if grund:
                    return erledigt, grund, journale
                liste = ae.lies(bereich)[0]                 # 03-05m Teil 4: die naechste Gruppe sieht den Stand
                sicht = ae.Sicht(liste)                     # nach dem Buendel (sonst `verschoben`)
            erledigt.append(z)
            zahlen["logisch"] += 1
            continue
        g, grund = _rueckgruppe(stand, z, sicht, liste, wurzel, archiv, belegt, art == "journal", bereich)
        teilt = g is not None and bool(_beruehrt(g)[0] & exemplare or _beruehrt(g)[1] & pfade)
        if buendel and (grund is not None or teilt):
            # Gebaut mit dem Stand vor dem Buendel: erst das Buendel anwenden, dann mit frischer Sicht neu bauen.
            grund_b = anwenden(buendel)
            buendel, exemplare, pfade = [], set(), set()
            if grund_b:
                return erledigt, grund_b, journale
            liste = ae.lies(bereich)[0]
            sicht = ae.Sicht(liste)
            g, grund = _rueckgruppe(stand, z, sicht, liste, wurzel, archiv, belegt, art == "journal", bereich)
        if grund is not None:
            return erledigt, grund, journale
        if g is None:                                         # schon zurueck (z. B. nach einem Absturz)
            erledigt.extend(stand.ids(z))
            zahlen["zurueck"] += 1
            continue
        ex, pf = _beruehrt(g)
        buendel.append((z, g))
        exemplare |= ex
        pfade |= pf
    if buendel:
        grund = anwenden(buendel)
        if grund:
            return erledigt, grund, journale
    if ordner:
        journale.append(_lege_ordner_an(stand, ordner, wurzel, umzug))
        erledigt.extend(ordner)
        zahlen["ordner_angelegt"] += len(ordner)
    return erledigt, None, journale


def _lege_ordner_an(stand: Stand, ziele: list[str], wurzel: Path, umzug: Path) -> str:
    """Die entfernten alten Ordner wieder anlegen, die nach den Rueckbewegungen noch fehlen (Journal `zurueck-*`,
    je angelegter Ordner eine Zeile `ordner`); die `.DS_Store` kommt nicht zurueck. Rueckgabe: Name des Journals."""
    with auf._nur_ein_lauf(umzug):
        journal = um.Journal(umzug, "zurueck")
        try:
            journal.schreibe({"art": "kopf", "schema": um.SCHEMA_JOURNAL, "wurzel": str(wurzel), "vorschlag": "",
                              "werkzeug": "ablage_zurueck", "vorschlag_art": "altordner_anlegen",
                              "erstellt_ns": time.time_ns(), "codestand": ae.codestand()})
            for z in sorted(ziele, key=lambda k: str(stand.logisch[k]["daten"].get("pfad")).count("/")):
                um._lege_eltern_an(wurzel, [*um._teile(str(stand.logisch[z]["daten"]["pfad"])), "-"], journal)
        finally:
            journal.schliesse()
    return journal.pfad.name


aa_ZAHLEN = ("gruppen", "angewendet", "ausgelassen", "zurueckgerollt", "halb", "soll_abweichung", "fehlend")


def exitcode(zahlen: Counter) -> int:
    if zahlen["halb"] or zahlen["soll_abweichung"] or zahlen["fehlend"]:
        return 1
    if zahlen["verweigert"]:
        return 2
    if zahlen["teilweise"] or zahlen["ausgelassen"] or zahlen["zurueckgerollt"] or zahlen["rest"]:
        return 4
    return 0


def _zeile(zahlen: Counter) -> str:
    return "Zurueck: " + " ".join(f"{k}={zahlen[k]}" for k in ZAHLEN)


# --- Journal-Rueckweg ----------------------------------------------------------------------------------------

def journal_zurueck(journal: Path | str | None, alle: bool, basis: Path, umzug: Path,
                    sicherung: Path | None = None, melde: Callable[[str], None] = print) -> tuple[Counter, int]:
    """`zurueck JOURNAL | --alle`: je Journal ueber `um.zurueck` (wie bisher) oder, wenn die Engine dort oder in
    einem neueren Journal schon etwas zurueckgenommen hat, ueber die Engine. (Zahlen, Exit)."""
    umzug = um._arbeit(umzug)
    if alle:
        dateien = [d for _z, d, _k, _zl, _kp in reversed(um._journale(umzug))]
    elif journal is None:
        raise Abbruch("entweder JOURNAL oder --alle angeben.")
    else:
        datei = um._datei_in_arbeit(journal, umzug)
        kopf = um._lade_journal(datei)[0]
        if kopf.get("zurueck_von") or not datei.name.startswith("journal-"):
            raise Abbruch("zurueck nimmt nur Journale von `ausfuehren`.")
        dateien = [datei]
    gesamt: Counter = Counter()
    rc = 0
    for datei in dateien:
        zahlen, code = _ein_journal(datei, basis, umzug, sicherung, melde, alle)
        gesamt.update(zahlen)
        rc = max(rc, code)
    return gesamt, rc


def _ein_journal(datei: Path, basis: Path, umzug: Path, sicherung: Path | None, melde: Callable[[str], None],
                 alle: bool) -> tuple[Counter, int]:
    kopf = um._lade_journal(datei)[0]
    wurzel = af.pruefe_wurzel(um._lade_wurzel_aus(kopf))
    bereich = af.arbeitsbereich(wurzel, basis)
    stand = _stand(wurzel, bereich, umzug)
    eigene = [g for g in stand.gruppen if stand.schritte[stand.gruppen[g][0]]["journal"] == datei.name]
    if datei.name in stand.um_zurueck or (eigene and all(stand.gruppe_schon(g) for g in eigene)):
        if alle:
            return Counter(), 0
        return Counter({"schon_zurueck": max(1, len(eigene))}), 0
    zeit = stand.journale.get(datei.name, ({}, [], 0))[2]
    engine = any(k in stand.erledigt for k, s in stand.schritte.items()
                 if s["journal"] == datei.name or stand.journale[s["journal"]][2] > zeit)
    if engine:
        offen = [g for g in eigene if not stand.gruppe_schon(g)]
        schon = len(eigene) - len(offen)
        try:
            zahlen = zuruecknehmen(wurzel, basis, umzug, "journal", datei.name, sicherung=sicherung, melde=melde,
                                   ziele=offen)
        except Abbruch as exc:
            melde(f"Abbruch: {exc}")
            return Counter({"verweigert": 1}), 2
        zahlen["schon_zurueck"] += schon
        return zahlen, exitcode(zahlen)
    ziele = [k for g in eigene for k in stand.ids(g)]
    eintrag = {"auswahl": {"art": "journal", "wert": datei.name}, "ziele": ziele, "abhaengige": [],
               "dokumente": sorted({stand.schritte[k]["dokument"] for k in ziele})}
    journale: list[str] = []

    def mitschreiben(text: str) -> None:
        if text.startswith("Journal: "):
            journale.append(text.split(": ", 1)[1])
        melde(text)

    try:
        zahlen = um.zurueck(datei, umzug, melde=mitschreiben)
    except Abbruch:
        _schreibe_ruecknahme(bereich, {**eintrag, "modus": "verweigert", "journal": None, "erledigt": [],
                                       "ergebnis": "verweigert", "grund": "abhaengig"})
        raise
    gut = um.rueckweg_gut(zahlen)
    _schreibe_ruecknahme(bereich, {**eintrag, "modus": "ohne", "journal": journale[-1] if journale else None,
                                   "erledigt": ziele if gut else [], "ergebnis": "ausgefuehrt" if gut else "teilweise",
                                   "grund": "" if gut else "journal"})
    return zahlen, 0 if gut else 4


# --- Seiten ------------------------------------------------------------------------------------------------------

_KOPF = ("<!doctype html><html lang=\"de\"><head><meta charset=\"utf-8\">"
         "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">"
         "<title>{titel}</title><style>body{{font:14px -apple-system,Helvetica,sans-serif;margin:1.5em}}"
         "table{{border-collapse:collapse}}td,th{{border:1px solid #ccc;padding:3px 6px;vertical-align:top}}"
         "</style></head><body><h1>{titel}</h1>")


def _seite(bereich: Path, name: str, inhalt: str) -> Path:
    ziel = Path(bereich) / name
    auf._schreibe(ziel, inhalt.encode("utf-8"))               # 0600, atomar
    return ziel


def _vorschau(bereich: Path, stand: Stand, ziele: list[str], dazu: list[str], sperren: Counter) -> Path:
    e = html.escape
    teile = [_KOPF.format(titel="Rücknahme: Vorschau"),
             f"<p>Ziele {len(ziele)}, Abhängige {len(dazu)}, Sperren {e(str(dict(sperren)))}</p>",
             "<table><tr><th>Rolle</th><th>Zeit</th><th>Art</th><th>Schritt</th></tr>"]
    for rolle, liste in (("Ziel", ziele), ("abhängig", dazu)):
        for z in sorted(liste, key=stand.ns, reverse=True):
            zeit = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stand.ns(z) / 1e9))
            if z in stand.gruppen:
                for k in stand.gruppen[z]:
                    s = stand.schritte[k]
                    teile.append(f"<tr><td>{rolle}</td><td>{zeit}</td><td>{e(s['op'])} ({e(str(s['grund']))})</td>"
                                 f"<td>{e(str(s.get('alt') or ''))} → {e(str(s['neu']))}</td></tr>")
            else:
                ereignis = stand.logisch[z]
                teile.append(f"<tr><td>{rolle}</td><td>{zeit}</td><td>{e(ereignis['art'])}</td>"
                             f"<td>{e(str(ereignis['daten'].get('feld') or ''))}</td></tr>")
    teile.append("</table></body></html>")
    return _seite(bereich, VORSCHAU, "".join(teile))


ETIKETT = {"exemplar_neu": "erfasst", "exemplar_ort": "Bewegung", "exemplar_inhalt": "Inhalt geändert",
           "exemplar_fehlt": "fehlt", "name": "Name", "absicht": "Abgleich", "felder": "Felder",
           "bestaetigung": "Bestätigung", "beziehung": "Beziehung", "stufe": "Stufe", "messung": "Messung",
           "merkmal": "Merkmal", "ruecknahme": "Rücknahme", "stufe_zurueck": "Stufe zurückgesetzt",
           "markierung": "Markierung", "alias": "Alias", "art_alias": "Titel",
           "jahresordner": "Jahresordner (gilt nicht mehr, Entscheid 2026-11-30)"}       # 03-05v


def _etikett(e: dict[str, Any]) -> str:
    d = e["daten"]
    if e["art"] == "kette":
        return "Entscheidung" if d.get("stufe") == "entscheidung" else f"Kette {d.get('stufe')}"
    if e["art"] == "exemplar_neu" and d.get("veroeffentlicht"):
        return "veröffentlicht"
    return ETIKETT.get(e["art"], e["art"])


def _angabe(e: dict[str, Any]) -> str:
    d = e["daten"]
    art = e["art"]
    if art == "exemplar_neu":
        return str(d.get("pfad"))
    if art == "exemplar_ort":
        return f"{d.get('alt')} → {d.get('neu')} ({d.get('wie')})"
    if art == "name":
        return f"{d.get('name')} ({d.get('herkunft')})"
    if art == "felder":
        f = d.get("felder") or {}
        return ", ".join(f"{k}: {f[k]}" for k in sorted(f) if f[k]) + f" ({d.get('quelle')})"
    if art == "bestaetigung":
        return f"{d.get('feld')}: {d.get('wert')} ({d.get('wie')})"
    if art == "kette":
        return f"{d.get('ergebnis')} {d.get('grund') or ''}".strip()
    if art == "ruecknahme":
        return f"{d.get('auswahl', {}).get('art')}: {d.get('ergebnis')} {d.get('grund') or ''}".strip()
    if art in ("stufe", "messung"):
        return f"{d.get('stufe') or ''} {d.get('ergebnis') or d.get('urteil') or ''}".strip()
    if art == "beziehung":
        return str(d.get("art"))
    if art == "stufe_zurueck":
        return f"ab {d.get('ab')}"
    return ""


def geschichte(liste: list[dict[str, Any]], sicht: ae.Sicht, dokument: str) -> tuple[list[dict[str, Any]], set[str]]:
    """(Ereignisse des Dokuments in Zeitfolge, alle Pfade) ueber alle Versionen."""
    versionen = set(sicht.versionen(dokument))
    shas = {(sicht.x.get(v) or {}).get("sha256") for v in versionen} - {None}
    pfade: set[str] = set()
    eigene = []
    for e in liste:
        d = e["daten"]
        art = e["art"]
        dazu = False
        if art in ae.EXEMPLAR_ARTEN:
            dazu = d.get("exemplar") in versionen
            if dazu and art == "exemplar_neu":
                pfade.add(_nfc(d["pfad"]))
            if dazu and art == "exemplar_ort" and d.get("neu"):
                pfade.add(_nfc(d["neu"]))
        elif art in ("felder", "bestaetigung", "kette", "stufe_zurueck", *LOGISCH):
            traeger = d.get("dokument") or d.get("exemplar")
            dazu = isinstance(traeger, str) and (traeger in versionen or sicht.dokument(traeger) == dokument)
        elif art == "beziehung":
            dazu = bool({(d.get("alt") or {}).get("exemplar"), (d.get("neu") or {}).get("exemplar")} & versionen)
        elif art in ("stufe", "messung"):
            dazu = d.get("sha256") in shas
        elif art == "ruecknahme":
            dazu = dokument in (d.get("dokumente") or [])
        if dazu:
            eigene.append(e)
    return eigene, pfade


def verlauf(wurzel: Path | str, basis: Path, umzug: Path, rel: str) -> tuple[Path, Counter]:
    """Seite `verlauf-<kurz>.html` (0600, ohne Netz und Skript) mit der ganzen Geschichte; Rueckgabe (Seite, Zahlen)."""
    wurzel, bereich, umzug = _vorbereiten(wurzel, basis, umzug)
    liste = ae.lies(bereich)[0]
    sicht = ae.Sicht(liste)
    x = sicht.zuletzt_an(_nfc(rel).strip("/"))
    if x is None:
        raise Abbruch("nicht_vorhanden: an diesem Pfad lag nie ein Dokument.")
    dokument = sicht.dokument(x["exemplar"])
    eigene, pfade = geschichte(liste, sicht, dokument)
    e = html.escape
    jetzt = next((sicht.x[v]["pfad"] for v in reversed(sicht.versionen(dokument))
                  if v in sicht.x and not sicht.x[v]["fehlt"]), None)
    teile = [_KOPF.format(titel="Verlauf eines Dokuments"),
             f"<p>Dokument {e(dokument[:8])}, jetzt: {e(str(jetzt or '–'))}; {len(eigene)} Ereignisse, "
             f"{len(sicht.versionen(dokument))} Versionen, {len(pfade)} Pfade</p>",
             "<table><tr><th>Zeit</th><th>Was</th><th>Angabe</th></tr>"]
    for ereignis in eigene:
        teile.append(f"<tr><td>{e(ereignis['zeit'][:19])}</td><td>{e(_etikett(ereignis))}</td>"
                     f"<td>{e(_angabe(ereignis))}</td></tr>")
    teile.append("</table></body></html>")
    seite = _seite(bereich, f"verlauf-{dokument[:8]}.html", "".join(teile))
    return seite, Counter(ereignisse=len(eigene), versionen=len(sicht.versionen(dokument)), pfade=len(pfade))
