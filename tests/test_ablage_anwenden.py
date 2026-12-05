"""Vorschlag v2 anwenden, zuruecknehmen, Gruppen als Operation, Veroeffentlichen, Absturz (Plan 03-02c1).

Nur erfundene Dateien in tmp, kein Modell, kein Netz. Bewegt werden nur Dateien unter der erfundenen Wurzel.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

import ablage_anwenden as aa
import ablage_benennen as ab
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_umzug as um
import lokal_aufbereiten as auf

GEHEIM = "Geheimname-Xylophon"
BANK = f"02_Bank-{GEHEIM}"


def _schreibe(wurzel: Path, rel: str, inhalt: bytes) -> Path:
    pfad = wurzel / rel
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(inhalt)
    return pfad


def _sha(inhalt: bytes) -> str:
    return hashlib.sha256(inhalt).hexdigest()


def _zustand(wurzel: Path) -> dict[str, bytes]:
    dateien = {}
    for ordner, _unter, namen in os.walk(wurzel):
        for n in namen:
            p = Path(ordner) / n
            dateien[os.path.relpath(p, wurzel)] = p.read_bytes()
    return dateien


class Ort:
    """Erfundene Ablage: Wurzel, Arbeitsbasis, Umzugsbereich und Sicherung in tmp."""

    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.wurzel = Path(os.path.realpath(tmp_path)) / f"Ablage-{GEHEIM}"
        self.basis = tmp_path / "lokal" / "ablage"
        self.umzug = tmp_path / "lokal" / "umzug"
        self.sicherung = tmp_path / "sicherung"

    @property
    def bereich(self) -> Path:
        return af.arbeitsbereich(self.wurzel, self.basis)

    def sicht(self) -> ae.Sicht:
        """Frisches Inventar, nachgetragen; die Sicht der Exemplare."""
        um.inventar(self.wurzel, self.umzug)
        ae.nachtragen(self.bereich, self.umzug)
        return ae.Sicht(ae.lies(self.bereich)[0])

    def sichere(self) -> Path:
        shutil.rmtree(self.sicherung, ignore_errors=True)
        shutil.copytree(self.wurzel, self.sicherung)
        return self.sicherung

    def vorschlag(self, gruppen: list[dict], art: str = "benennen") -> Path:
        liste = ae.lies(self.bereich)[0]
        stand = [e["id"] for e in liste if e["art"] == "inventarstand"]
        pfade = [p for g in gruppen for s in g["schritte"] for p in (s.get("alt"), s["neu"]) if p]
        daten = {"schema": aa.SCHEMA_VORSCHLAG, "art": art, "wurzel": str(self.wurzel),
                 "wurzel_id": self.bereich.name, "umfang": sorted({p.split("/", 1)[0] for p in pfade}),
                 "codestand": ae.codestand(), "modell": "", "erstellt_ns": time.time_ns(),
                 "inventar_ereignis": stand[-1] if stand else None, "kennzahl": None, "gruppen": gruppen}
        return aa.schreibe_vorschlag(self.bereich, daten)

    def main(self, *argv: str) -> int:
        return ab.main(["--arbeit", str(self.basis), "--umzug", str(self.umzug), *argv])

    def ereignisse(self, art: str | None = None) -> list[dict]:
        return [e for e in ae.lies(self.bereich)[0] if art is None or e["art"] == art]


def umbenennen(sicht: ae.Sicht, alt: str, neu: str, herkunft: str = "werkzeug", art: str = "umbenennen") -> dict:
    x = sicht.an(alt)
    return {"id": os.urandom(16).hex(), "art": art,
            "schritte": [{"op": "verschiebe", "exemplar": x["exemplar"], "alt": alt, "neu": neu,
                          "sha256": x["sha256"], "groesse": x["groesse"], "grund": art,
                          "zusatz": {"herkunft": herkunft}}],
            "soll": [{"pfad": neu, "sha256": x["sha256"]}], "nicht_mehr": [{"pfad": alt}]}


@pytest.fixture
def ort(tmp_path, monkeypatch):
    o = Ort(tmp_path)
    _schreibe(o.wurzel, f"{BANK}/scan_0001.pdf", b"%PDF bank-1")
    _schreibe(o.wurzel, f"{BANK}/scan_0002.pdf", b"%PDF bank-2")
    _schreibe(o.wurzel, f"05_Wohnen-{GEHEIM}/Miete.pdf", b"%PDF miete")
    liste = tmp_path / "freigabe.yaml"
    liste.write_text(f"freigegeben:\n  - {json.dumps(str(o.wurzel))}\n", encoding="utf-8")
    liste.chmod(0o600)
    monkeypatch.setattr(af, "FREIGABE", liste)
    monkeypatch.setattr(auf, "ARBEIT_ABLAGE", o.basis)
    monkeypatch.setattr(um, "ARBEIT", o.umzug)
    return o


def _nur_zahlen(text: str) -> None:
    assert GEHEIM not in text and "scan_0001" not in text and "Kontoauszug" not in text


# --- Task 1: Tracer ----------------------------------------------------------------------------------------------

def test_anwenden_und_zurueck_bytegleich(ort, capsys):
    sicht = ort.sicht()
    vorher = _zustand(ort.wurzel)
    neu = f"{BANK}/Bank-Kontoauszug-20240131.pdf"
    gruppe = umbenennen(sicht, f"{BANK}/scan_0001.pdf", neu)
    datei = ort.vorschlag([gruppe])
    assert stat.S_IMODE(datei.stat().st_mode) == 0o400
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere())) == 0
    assert (ort.wurzel / neu).read_bytes() == b"%PDF bank-1" and not (ort.wurzel / f"{BANK}/scan_0001.pdf").exists()
    (journal,) = ort.umzug.glob("journal-*.jsonl")
    kopf = json.loads(journal.read_text(encoding="ascii").splitlines()[0])
    assert kopf["werkzeug"] == "ablage_anwenden" and kopf["vorschlag_art"] == "benennen"
    assert kopf["vorschlag_sha256"] == _sha(datei.read_bytes()) and kopf["codestand"] == ae.codestand()
    assert isinstance(kopf["erstellt_ns"], int)
    marke = json.loads((ort.umzug / "sicherung-marke.json").read_text(encoding="ascii"))
    assert marke["umfang"] == [BANK] and marke["gueltig"] is True
    (v,) = ort.ereignisse("vorschlag")
    assert v["daten"]["sha256"] == _sha(datei.read_bytes()) and v["daten"]["art"] == "benennen"
    (g,) = ort.ereignisse("gruppe")
    assert (g["daten"]["gruppe"], g["daten"]["ergebnis"]) == (gruppe["id"], "angewendet")
    exemplar = gruppe["schritte"][0]["exemplar"]
    (ortswechsel,) = ort.ereignisse("exemplar_ort")
    assert (ortswechsel["daten"]["exemplar"], ortswechsel["daten"]["wie"]) == (exemplar, "werkzeug")
    namen = [e["daten"] for e in ort.ereignisse("name") if e["daten"]["exemplar"] == exemplar]
    kern = {k: namen[-1][k] for k in ("exemplar", "name", "herkunft")}          # 03-02c4: weitere Angaben additiv
    assert kern == {"exemplar": exemplar, "name": "Bank-Kontoauszug-20240131.pdf", "herkunft": "werkzeug"}
    assert namen[-1]["wie"] == "werkzeug" and namen[-1]["gruppe"] == gruppe["id"]
    assert ort.main("zurueck", journal.name) == 0
    assert _zustand(ort.wurzel) == vorher
    namen = [e["daten"] for e in ort.ereignisse("name") if e["daten"]["exemplar"] == exemplar]
    assert namen[-1]["herkunft"] == "zurueck" and namen[-1]["name"] == "scan_0001.pdf"
    (r,) = ort.ereignisse("ruecknahme")                                   # Engine (03-05i)
    assert r["daten"]["ergebnis"] == "ausgefuehrt" and r["daten"]["auswahl"]["art"] == "journal"
    assert ort.main("bericht", journal.name) == 0
    seite = (ort.umzug / f"bericht-{journal.stem}.html").read_text(encoding="utf-8")
    assert "Bank-Kontoauszug-20240131.pdf" in seite
    _nur_zahlen(capsys.readouterr().out)


def test_mit_luecke_in_der_vollsicherung_nichts_bewegt(ort, capsys):
    # 03-05j (SOLL 8, B26): ohne --sicherung kein Abbruch mehr (Sicherung je Operation); mit Schalter wie bisher.
    sicht = ort.sicht()
    datei = ort.vorschlag([umbenennen(sicht, f"{BANK}/scan_0001.pdf", f"{BANK}/Brief-20240101.pdf")])
    vorher = _zustand(ort.wurzel)
    sicherung = ort.sichere()
    (sicherung / BANK / "scan_0002.pdf").unlink()
    assert ort.main("anwenden", str(datei), "--sicherung", str(sicherung)) == 2
    aus = capsys.readouterr().out
    assert "1" in aus and "Sicherung" in aus
    assert _zustand(ort.wurzel) == vorher and not list(ort.umzug.glob("journal-*.jsonl"))
    _nur_zahlen(aus)


@pytest.mark.parametrize("wie", ["veraendert", "verschoben"])
def test_exemplar_seit_dem_vorschlag_geaendert_gruppe_ausgelassen(ort, wie):
    sicht = ort.sicht()
    datei = ort.vorschlag([umbenennen(sicht, f"{BANK}/scan_0001.pdf", f"{BANK}/Brief-20240101.pdf")])
    if wie == "veraendert":
        (ort.wurzel / BANK / "scan_0001.pdf").write_bytes(b"%PDF bank-1 geaendert")
    else:
        (ort.wurzel / BANK / "scan_0001.pdf").rename(ort.wurzel / BANK / "anders.pdf")
    vorher = _zustand(ort.wurzel)
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere())) == 4
    assert _zustand(ort.wurzel) == vorher
    (g,) = ort.ereignisse("gruppe")
    assert g["daten"]["ergebnis"] == "ausgelassen" and g["daten"]["grund"] == "quelle_veraendert"


def test_fremdes_schema_wird_abgewiesen(ort):
    ort.sicht()
    (ort.umzug / "zuordnung.yaml").write_text("ordner: {}\n", encoding="utf-8")
    um.vorschlag(ort.wurzel, ort.umzug)                                # Umzugsvorschlag v1
    alt = sorted(ort.umzug.glob("vorschlag-*.json"))[-1]
    vorher = _zustand(ort.wurzel)
    assert ort.main("anwenden", str(alt), "--sicherung", str(ort.sichere())) == 2
    sicht = ort.sicht()
    v2 = ort.vorschlag([umbenennen(sicht, f"{BANK}/scan_0001.pdf", f"{BANK}/Brief-20240101.pdf")])
    kopie = ort.umzug / "vorschlag-20990101-000000.json"
    kopie.write_bytes(v2.read_bytes())
    assert um.main(["--arbeit", str(ort.umzug), "ausfuehren", kopie.name]) == 2
    assert _zustand(ort.wurzel) == vorher


@pytest.mark.parametrize("kaputt", ["op", "pfad", "gruppe_ohne_id", "wurzel_id"])
def test_kaputter_vorschlag_bricht_ab(ort, kaputt):
    sicht = ort.sicht()
    gruppe = umbenennen(sicht, f"{BANK}/scan_0001.pdf", f"{BANK}/Brief.pdf")
    daten = json.loads(ort.vorschlag([gruppe]).read_text(encoding="ascii"))
    if kaputt == "op":
        daten["gruppen"][0]["schritte"][0]["op"] = "loesche"
    elif kaputt == "pfad":
        daten["gruppen"][0]["schritte"][0]["neu"] = "../draussen.pdf"
    elif kaputt == "gruppe_ohne_id":
        del daten["gruppen"][0]["id"]
    else:
        daten["wurzel_id"] = "0" * 16
    datei = ort.tmp / "kaputt.json"
    datei.write_text(json.dumps(daten), encoding="ascii")
    vorher = _zustand(ort.wurzel)
    with pytest.raises(af.Abbruch):
        aa.lade_vorschlag(datei, ort.bereich)
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere())) == 2
    assert _zustand(ort.wurzel) == vorher


# --- Task 2: Gruppen als eine Operation, Veroeffentlichen ----------------------------------------------------------

ALT_A = f"{BANK}/scan_0002.pdf"
ARCHIV_A = f"99_Archiv/ersetzt/{BANK}/scan_0002.pdf"
TEIL = (f"{BANK}/Teil-1.pdf", f"{BANK}/Teil-2.pdf")


def _ergebnis(ort: Ort, name: str, inhalt: bytes) -> tuple[str, str]:
    pfad = ort.bereich / "ergebnis" / name
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(inhalt)
    return f"ergebnis/{name}", _sha(inhalt)


def dreier(ort: Ort, sicht: ae.Sicht, behalten: str | None = None, art: str = "umbenennen",
           grund: str = "benennen", beziehung: str = "verbessert") -> dict:
    """A ins Archiv, zwei erzeugte Inhalte veroeffentlichen: eine Gruppe (seit 03-05b Art umbenennen)."""
    a = sicht.an(ALT_A)
    schritte = [{"op": "verschiebe", "exemplar": a["exemplar"], "alt": ALT_A, "neu": ARCHIV_A, "sha256": a["sha256"],
                 "groesse": a["groesse"], "grund": grund, "zusatz": {"herkunft": "werkzeug"}}]
    soll = [{"pfad": ARCHIV_A, "sha256": a["sha256"]}]
    for nr, ziel in enumerate(TEIL, 1):
        quelle, sha = _ergebnis(ort, f"teil{nr}.pdf", f"%PDF teil-{nr}".encode())
        schritte.append({"op": "veroeffentliche", "quelle": quelle, "neu": ziel, "sha256": sha, "grund": grund,
                         "zusatz": {"herkunft": "werkzeug", "beziehung": {
                             "art": beziehung, "alt": {"sha256": a["sha256"], "exemplar": a["exemplar"]}}}})
        soll.append({"pfad": ziel, "sha256": sha})
    gruppe = {"id": os.urandom(16).hex(), "art": art, "schritte": schritte, "soll": soll,
              "nicht_mehr": [{"pfad": ALT_A}]}
    if behalten:
        b = sicht.an(behalten)
        gruppe["behalten"] = {"exemplar": b["exemplar"], "pfad": behalten, "sha256": b["sha256"]}
    return gruppe


@pytest.mark.parametrize("fall", ["ergebnis_fehlt", "ergebnis_veraendert", "quelle_veraendert", "ziel_belegt",
                                  "behalten_veraendert", "anderes_volume"])
def test_abweichung_laesst_die_ganze_gruppe_aus(ort, monkeypatch, fall):
    sicht = ort.sicht()
    gruppe = dreier(ort, sicht, behalten=f"{BANK}/scan_0001.pdf")
    datei = ort.vorschlag([gruppe])
    if fall == "ergebnis_fehlt":
        (ort.bereich / "ergebnis" / "teil2.pdf").unlink()
    elif fall == "ergebnis_veraendert":
        (ort.bereich / "ergebnis" / "teil2.pdf").write_bytes(b"%PDF anders")
    elif fall == "quelle_veraendert":
        (ort.wurzel / ALT_A).write_bytes(b"%PDF bank-2 geaendert")
    elif fall == "ziel_belegt":
        (ort.wurzel / TEIL[1]).write_bytes(b"%PDF schon da")
    elif fall == "behalten_veraendert":
        (ort.wurzel / BANK / "scan_0001.pdf").write_bytes(b"%PDF bank-1 geaendert")
    else:
        echt = aa._geraet
        bereich = str(ort.bereich)
        monkeypatch.setattr(aa, "_geraet", lambda p: echt(p) + (1 if str(p).startswith(bereich) else 0))
    sicherung = ort.sichere()
    vorher = _zustand(ort.wurzel)
    assert ort.main("anwenden", str(datei), "--sicherung", str(sicherung)) == 4
    assert _zustand(ort.wurzel) == vorher
    assert not list((ort.bereich / "erzeugt").glob("*")) if (ort.bereich / "erzeugt").exists() else True
    (g,) = ort.ereignisse("gruppe")
    assert (g["daten"]["ergebnis"], g["daten"]["grund"]) == ("ausgelassen", fall)


def test_veroeffentlichen_mit_dauerhafter_kopie_und_rueckweg(ort, capsys):
    sicht = ort.sicht()
    vorher = _zustand(ort.wurzel)
    gruppe = dreier(ort, sicht)
    datei = ort.vorschlag([gruppe])
    beobachtet: list[set[str]] = []
    ziel_ordner = ort.wurzel / BANK

    def beobachter(quelle, ziel):
        beobachtet.append(set(os.listdir(ziel_ordner)))
        um.verschiebe_ohne_ueberschreiben(quelle, ziel)
        beobachtet.append(set(os.listdir(ziel_ordner)))

    zahlen = aa.anwenden(datei, ort.basis, ort.umzug, ort.sichere(), verschieben=beobachter, melde=lambda _t: None)
    assert aa.exitcode(zahlen) == 0 and zahlen["angewendet"] == 1
    erlaubt = {"scan_0001.pdf", "scan_0002.pdf", "Teil-1.pdf", "Teil-2.pdf"}
    assert all(namen <= erlaubt for namen in beobachtet), beobachtet
    for nr, ziel in enumerate(TEIL, 1):
        inhalt = f"%PDF teil-{nr}".encode()
        assert (ort.wurzel / ziel).read_bytes() == inhalt
        kopie = ort.bereich / "erzeugt" / f"{_sha(inhalt)}.pdf"
        assert kopie.read_bytes() == inhalt and stat.S_IMODE(kopie.stat().st_mode) == 0o400
    assert (ort.wurzel / ARCHIV_A).read_bytes() == b"%PDF bank-2"
    assert not list((ort.bereich / "bau").rglob("*.pdf"))
    (journal,) = ort.umzug.glob("journal-*.jsonl")
    zeilen = [json.loads(z) for z in journal.read_text(encoding="ascii").splitlines()]
    veroeff = [z for z in zeilen if z["art"] == "veroeffentliche"]
    assert [z["neu"] for z in veroeff] == list(TEIL) and all(z["erzeugt"].startswith("erzeugt/") for z in veroeff)
    neu = {e["daten"]["pfad"]: e["daten"]["exemplar"] for e in ort.ereignisse("exemplar_neu")}
    a = gruppe["schritte"][0]["exemplar"]
    beziehungen = sorted((b["daten"]["art"], b["daten"]["alt"]["exemplar"], b["daten"]["neu"]["exemplar"])
                         for b in ort.ereignisse("beziehung"))
    assert beziehungen == sorted(("verbessert", a, neu[t]) for t in TEIL)
    assert {e["daten"]["herkunft"] for e in ort.ereignisse("name") if e["daten"]["exemplar"] in
            {neu[t] for t in TEIL}} == {"werkzeug"}
    # Neue Inhalte ohne Sicherung: nur die erzeugten gelten als gesichert.
    um.inventar(ort.wurzel, ort.umzug)
    erzeugt = ort.bereich / "erzeugt"
    assert um.sicherung_pruefen(ort.wurzel, ort.sicherung, ort.umzug, zusaetzlich=(erzeugt,))["fehlend"] == 0
    marke = json.loads((ort.umzug / "sicherung-marke.json").read_text(encoding="ascii"))
    assert marke["zusaetzlich"] == [str(erzeugt)]
    _schreibe(ort.wurzel, f"{BANK}/Fremd.pdf", b"%PDF fremd")
    um.inventar(ort.wurzel, ort.umzug)
    assert um.sicherung_pruefen(ort.wurzel, ort.sicherung, ort.umzug, zusaetzlich=(erzeugt,))["fehlend"] == 1
    (ort.wurzel / BANK / "Fremd.pdf").unlink()
    # Rueckweg: veroeffentlichte Dateien ins Archiv, A zurueck; nichts geloescht.
    assert ort.main("zurueck", journal.name) == 0
    nachher = _zustand(ort.wurzel)
    for nr, ziel in enumerate(TEIL, 1):
        assert nachher.pop(f"99_Archiv/zurueckgenommen/{ziel}") == f"%PDF teil-{nr}".encode()
    assert nachher == vorher
    assert ort.main("bericht", journal.name) == 0
    assert "Teil-1.pdf" in (ort.umzug / f"bericht-{journal.stem}.html").read_text(encoding="utf-8")
    _nur_zahlen(capsys.readouterr().out)


def test_rueckweg_laesst_veraenderte_veroeffentlichung_liegen(ort):
    sicht = ort.sicht()
    aa.anwenden(ort.vorschlag([dreier(ort, sicht)]), ort.basis, ort.umzug, ort.sichere(), melde=lambda _t: None)
    (ort.wurzel / TEIL[1]).write_bytes(b"%PDF vom Nutzer geaendert")
    (journal,) = ort.umzug.glob("journal-*.jsonl")
    zahlen = um.zurueck(journal, ort.umzug, melde=lambda _t: None)
    assert zahlen["veroeffentlicht_zurueck"] == 1 and zahlen["veroeffentlicht_veraendert"] == 1
    assert (ort.wurzel / TEIL[1]).read_bytes() == b"%PDF vom Nutzer geaendert"


@pytest.mark.parametrize("auch_ruecknahme", [False, True])
def test_scheitern_mitten_in_der_gruppe(ort, capsys, auch_ruecknahme):
    sicht = ort.sicht()
    vorher = _zustand(ort.wurzel)
    gruppe = dreier(ort, sicht)
    datei = ort.vorschlag([gruppe])
    aufrufe = []

    def wackelig(quelle, ziel):
        aufrufe.append(1)
        if len(aufrufe) == 2 or (auch_ruecknahme and len(aufrufe) == 3):
            raise OSError(5, "Ein-/Ausgabefehler")
        um.verschiebe_ohne_ueberschreiben(quelle, ziel)

    zahlen = aa.anwenden(datei, ort.basis, ort.umzug, ort.sichere(), verschieben=wackelig, melde=lambda _t: None)
    (g,) = ort.ereignisse("gruppe")
    if auch_ruecknahme:
        assert aa.exitcode(zahlen) == 1 and g["daten"]["ergebnis"] == "halb" and zahlen["soll_abweichung"] > 0
    else:
        assert aa.exitcode(zahlen) == 4 and g["daten"]["ergebnis"] == "zurueckgerollt"
        assert _zustand(ort.wurzel) == vorher
        (journal,) = ort.umzug.glob("journal-*.jsonl")
        zeilen = [json.loads(z) for z in journal.read_text(encoding="ascii").splitlines()]
        assert [z["grund"] for z in zeilen if z["art"] == "verschiebe"] == ["benennen", "zurueck_gruppe"]
        # Der Rueckweg des Journals bewegt nichts mehr: die Gruppe ist schon zurueckgenommen.
        assert um.zurueck(journal, ort.umzug, melde=lambda _t: None).get("zurueck", 0) == 0
        assert _zustand(ort.wurzel) == vorher


def test_soll_pruefung_meldet_veraendertes_ziel(ort):
    sicht = ort.sicht()
    datei = ort.vorschlag([dreier(ort, sicht)])
    aufrufe = []

    def faelscher(quelle, ziel):
        um.verschiebe_ohne_ueberschreiben(quelle, ziel)
        aufrufe.append(ziel)
        if len(aufrufe) == 3:
            Path(aufrufe[1]).chmod(0o600)
            Path(aufrufe[1]).write_bytes(b"%PDF gefaelscht")

    zahlen = aa.anwenden(datei, ort.basis, ort.umzug, ort.sichere(), verschieben=faelscher, melde=lambda _t: None)
    assert aa.exitcode(zahlen) == 1 and zahlen["soll_abweichung"] == 1


# --- Task 3: Wiederherstellen nach Absturz, Dateisystemgrenzen -----------------------------------------------------

ABSTURZ = """
import os, sys
from pathlib import Path
sys.path.insert(0, {projekt!r})
import ablage_anwenden as aa
import ablage_freigabe as af
import ablage_umzug as um
import lokal_aufbereiten as auf
af.FREIGABE = Path(sys.argv[1])
basis, umzug, datei, sicherung = (Path(p) for p in sys.argv[2:6])
art = sys.argv[6]
auf.ARBEIT_ABLAGE = basis
um.ARBEIT = umzug

def verschieben(quelle, ziel):
    if art == "nach_rename":
        um.verschiebe_ohne_ueberschreiben(quelle, ziel)
    os._exit(9)

aa.anwenden(datei, basis, umzug, sicherung, verschieben=verschieben, melde=lambda _t: None)
"""


def _absturz(ort: Ort, datei: Path, art: str) -> None:
    import subprocess
    import sys

    skript = ort.tmp / "absturz.py"
    skript.write_text(ABSTURZ.format(projekt=str(Path(__file__).resolve().parent.parent)))
    lauf = subprocess.run([sys.executable, str(skript), str(af.FREIGABE), str(ort.basis), str(ort.umzug), str(datei),
                           str(ort.sichere()), art], capture_output=True, timeout=120, check=False)
    assert lauf.returncode == 9, lauf.stderr[-2000:]


def _veroeffentlichung(ort: Ort, neu: str, inhalt: bytes) -> dict:
    quelle, sha = _ergebnis(ort, "neu.pdf", inhalt)
    return {"id": os.urandom(16).hex(), "art": "einordnen",
            "schritte": [{"op": "veroeffentliche", "quelle": quelle, "neu": neu, "sha256": sha, "grund": "einordnen",
                          "zusatz": {"herkunft": "werkzeug"}}],
            "soll": [{"pfad": neu, "sha256": sha}], "nicht_mehr": []}


def _faelle(ort: Ort, fall: str) -> tuple[dict, str]:
    sicht = ort.sicht()
    if fall == "verschiebe":
        return umbenennen(sicht, f"{BANK}/scan_0001.pdf", f"{BANK}/Bank-Brief-20240101.pdf"), \
            f"{BANK}/Bank-Brief-20240101.pdf"
    if fall == "veroeffentliche":
        return _veroeffentlichung(ort, f"{BANK}/Erzeugt-20240101.pdf", b"%PDF erzeugt"), f"{BANK}/Erzeugt-20240101.pdf"
    return umbenennen(sicht, f"{BANK}/scan_0001.pdf", f"{BANK}/SCAN_0001.pdf"), None


@pytest.mark.parametrize("fall", ["verschiebe", "veroeffentliche", "zwischenname"])
def test_absturz_nach_dem_umbenennen_vor_erledigt(ort, fall):
    vorher = _zustand(ort.wurzel)
    gruppe, neu = _faelle(ort, fall)
    _absturz(ort, ort.vorschlag([gruppe]), "nach_rename")
    (journal,) = ort.umzug.glob("journal-*.jsonl")
    zeilen = [json.loads(z) for z in journal.read_text(encoding="ascii").splitlines()]
    assert not [z for z in zeilen if z["art"] == "erledigt"]
    # Das naechste anwenden (anderer Vorschlag) gleicht zuerst ab.
    sicht = ort.sicht()
    anderer = ort.vorschlag([umbenennen(sicht, f"05_Wohnen-{GEHEIM}/Miete.pdf", f"05_Wohnen-{GEHEIM}/Miete-1.pdf")])
    assert ort.main("anwenden", str(anderer), "--sicherung", str(ort.sichere())) == 0
    absichten = [e["daten"] for e in ort.ereignisse("absicht")]
    assert [a["ergebnis"] for a in absichten] == ["ausgefuehrt"] and absichten[0]["journal"] == journal.name
    assert not [e for e in ort.ereignisse("exemplar_ort") if e["daten"]["wie"] == "extern"]
    assert not [e for e in ort.ereignisse("name") if e["daten"]["herkunft"] == "nutzer"]
    assert not ort.ereignisse("exemplar_fehlt")
    aktuell = {um.nfc(x["pfad"]): x for x in ae.Sicht(ort.ereignisse()).aktuelle()}
    if neu is not None:
        assert aktuell[neu]["herkunft"] == "werkzeug"
    else:
        (zwischen,) = [p for p in aktuell if p.startswith(f"{BANK}/.ablage-um-")]
        assert aktuell[zwischen]["herkunft"] == "werkzeug"
    assert ort.main("zurueck", "--alle") == 0
    nachher = _zustand(ort.wurzel)
    if fall == "veroeffentliche":
        assert nachher.pop(f"99_Archiv/zurueckgenommen/{neu}") == b"%PDF erzeugt"
    assert nachher == vorher


def test_absturz_vor_dem_umbenennen_ist_nicht_ausgefuehrt(ort):
    vorher = _zustand(ort.wurzel)
    gruppe, _neu = _faelle(ort, "verschiebe")
    _absturz(ort, ort.vorschlag([gruppe]), "vor_rename")
    ort.sicht()
    assert [e["daten"]["ergebnis"] for e in ort.ereignisse("absicht")] == ["nicht_ausgefuehrt"]
    (journal,) = ort.umzug.glob("journal-*.jsonl")
    assert um.zurueck(journal, ort.umzug, melde=lambda _t: None)["schon_zurueck"] == 1
    assert _zustand(ort.wurzel) == vorher


def test_exemplar_im_konflikt_laesst_die_gruppe_aus(ort):
    gruppe, neu = _faelle(ort, "verschiebe")
    _absturz(ort, ort.vorschlag([gruppe]), "nach_rename")
    shutil.copy2(ort.wurzel / neu, ort.wurzel / BANK / "scan_0001.pdf")        # Quelle und Ziel beide da
    sicht = ort.sicht()
    x = sicht.an(f"{BANK}/scan_0001.pdf")
    assert x["konflikt"]
    datei = ort.vorschlag([umbenennen(sicht, f"{BANK}/scan_0001.pdf", f"{BANK}/Anders-20240101.pdf")])
    vorher = _zustand(ort.wurzel)
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere())) == 4
    assert _zustand(ort.wurzel) == vorher
    assert [e["daten"]["grund"] for e in ort.ereignisse("gruppe")] == ["konflikt"]


def test_belegt_ohne_fall_nach_nfc_und_casefold(tmp_path):
    import unicodedata

    (tmp_path / "rechnung.pdf").write_bytes(b"a")
    (tmp_path / unicodedata.normalize("NFD", "Über.pdf")).write_bytes(b"b")
    assert um.belegt_ohne_fall(tmp_path, "Rechnung.pdf")
    assert um.belegt_ohne_fall(tmp_path, unicodedata.normalize("NFC", "über.pdf"))
    assert not um.belegt_ohne_fall(tmp_path, "anders.pdf")
    assert not um.belegt_ohne_fall(tmp_path, "Rechnung.pdf", ausser_ino=os.lstat(tmp_path / "rechnung.pdf").st_ino)
    assert not um.belegt_ohne_fall(tmp_path / "fehlt", "x.pdf")
    belegt: set[str] = set()
    assert um._freier_ort(tmp_path, "sub/x.pdf", belegt) == "sub/x.pdf"
    (tmp_path / "ordner").mkdir()
    (tmp_path / "ordner" / "rechnung.pdf").write_bytes(b"c")
    assert um._freier_ort(tmp_path, "ordner/Rechnung.pdf", set()) == "ordner/Rechnung-2.pdf"


def test_anderes_exemplar_gleichen_namens_in_anderer_schreibweise(ort):
    _schreibe(ort.wurzel, f"{BANK}/rechnung.pdf", b"%PDF andere rechnung")
    sicht = ort.sicht()
    datei = ort.vorschlag([umbenennen(sicht, f"{BANK}/scan_0002.pdf", f"{BANK}/Rechnung.pdf")])
    vorher = _zustand(ort.wurzel)
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere())) == 4
    assert _zustand(ort.wurzel) == vorher
    assert [e["daten"]["grund"] for e in ort.ereignisse("gruppe")] == ["ziel_belegt"]


def _ohne_fall(ordner: Path) -> bool:
    probe = ordner / "fallprobe-a"
    probe.write_bytes(b"")
    try:
        return (ordner / "FALLPROBE-A").exists()
    finally:
        probe.unlink()


def test_nur_schreibweise_aendern_in_zwei_schritten(ort):
    if not _ohne_fall(ort.tmp):
        pytest.skip("Dateisystem unterscheidet Gross-/Kleinschreibung")
    sicht = ort.sicht()
    datei = ort.vorschlag([umbenennen(sicht, f"{BANK}/scan_0001.pdf", f"{BANK}/SCAN_0001.pdf")])
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere())) == 0
    assert "SCAN_0001.pdf" in os.listdir(ort.wurzel / BANK) and "scan_0001.pdf" not in os.listdir(ort.wurzel / BANK)
    (journal,) = ort.umzug.glob("journal-*.jsonl")
    schritte = [json.loads(z) for z in journal.read_text(encoding="ascii").splitlines() if '"verschiebe"' in z]
    assert [s["grund"] for s in schritte] == ["fall", "fall"]
    assert schritte[0]["neu"] == schritte[1]["alt"] and "/.ablage-um-" in schritte[0]["neu"]
    assert ort.main("zurueck", journal.name) == 0
    assert "scan_0001.pdf" in os.listdir(ort.wurzel / BANK)


def test_ziel_zwischen_pruefung_und_veroeffentlichung_belegt(ort):
    sicht = ort.sicht()
    vorher = _zustand(ort.wurzel)
    datei = ort.vorschlag([dreier(ort, sicht)])
    aufrufe = []

    def eindringling(quelle, ziel):
        aufrufe.append(1)
        if len(aufrufe) == 2:
            Path(ziel).write_bytes(b"%PDF von aussen")
        um.verschiebe_ohne_ueberschreiben(quelle, ziel)

    zahlen = aa.anwenden(datei, ort.basis, ort.umzug, ort.sichere(), verschieben=eindringling, melde=lambda _t: None)
    assert aa.exitcode(zahlen) == 4 and zahlen["zurueckgerollt"] == 1
    nachher = _zustand(ort.wurzel)
    assert nachher.pop(TEIL[0]) == b"%PDF von aussen"
    assert nachher == vorher


def test_ordner_fsync_vor_erledigt(ort, monkeypatch):
    sicht = ort.sicht()
    datei = ort.vorschlag([umbenennen(sicht, f"{BANK}/scan_0001.pdf", f"05_Wohnen-{GEHEIM}/Brief-20240101.pdf")])
    spur: list[tuple[str, str]] = []
    echt_sync, echt_schreibe = um._sync_ordner, um.Journal.schreibe
    monkeypatch.setattr(um, "_sync_ordner", lambda p: (spur.append(("sync", str(p))), echt_sync(p))[1])

    def schreibe(self, zeile):
        spur.append(("journal", zeile["art"]))
        return echt_schreibe(self, zeile)

    monkeypatch.setattr(um.Journal, "schreibe", schreibe)
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere())) == 0
    i = spur.index(("journal", "erledigt"))
    syncs = {p for art, p in spur[spur.index(("journal", "verschiebe")):i] if art == "sync"}
    assert {str(ort.wurzel / BANK), str(ort.wurzel / f"05_Wohnen-{GEHEIM}")} <= syncs


def test_keine_anderen_bewegungswege():
    projekt = Path(__file__).resolve().parent.parent
    for name in ("ablage_anwenden.py", "ablage_benennen.py"):
        code = "\n".join(z for z in (projekt / name).read_text(encoding="utf-8").splitlines()
                         if not z.lstrip().startswith("#"))
        for verboten in ("os.rename(", "os.replace(", "shutil.move(", "os.link("):
            assert verboten not in code, (name, verboten)


# --- Plan 03-05a: Arten fest, verbessern ueber `ablage_benennen.py anwenden` ---------------------------------------

PROJEKT = Path(__file__).resolve().parent.parent


def _unterprozess(code: str, *argv: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-c", code, *argv], cwd=PROJEKT, capture_output=True, text=True,
                          timeout=120, check=False)


def test_arten_fest_ohne_laufzeitanmeldung():
    """Die Arten stehen fest in ablage_anwenden, unabhaengig davon, welches Modul vorher importiert wurde (T-03-48)."""
    lauf = _unterprozess("import json, sys\nimport ablage_anwenden as aa\n"
                         "print(json.dumps([aa.ARTEN_VORSCHLAG, aa.ARTEN_GRUPPE, 'ablage_verbessern' in sys.modules]))")
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    vorschlag, gruppe, verbessern_geladen = json.loads(lauf.stdout)
    assert not verbessern_geladen
    assert {"benennen", "neu-einlesen", "doppelte", "einordnen", "verbessern"} <= set(vorschlag)
    assert {"einordnen", "verbessern", "zurueck"} <= set(gruppe) and "verbessern_zurueck" not in gruppe
    assert not {"trennen", "zusammenfuehren"} & set(gruppe)              # entfallen (03-05b)


ARTEN_TRENNZEIT = ("umbenennen", "sonderordner", "einordnen", "trennen", "zusammenfuehren", "doppelt_inhalt",
                   "verbessern", "verbessern_zurueck")


@pytest.mark.parametrize("art", ["trennen", "zusammenfuehren"])
def test_neuer_vorschlag_mit_trenngruppe_abgewiesen(ort, monkeypatch, art):
    sicht = ort.sicht()
    with monkeypatch.context() as m:                     # so entstand ein Vorschlag in der Trennzeit
        m.setattr(aa, "ARTEN_GRUPPE", ARTEN_TRENNZEIT)
        datei = ort.vorschlag([dreier(ort, sicht, art=art, grund="getrennt", beziehung="getrennt")])
    vorher = _zustand(ort.wurzel)
    with pytest.raises(af.Abbruch, match="der Vorschlag ist unlesbar oder fremd."):
        aa.lade_vorschlag(datei, ort.bereich)
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere())) == 2
    assert _zustand(ort.wurzel) == vorher


@pytest.mark.parametrize("art", ["trennen", "zusammenfuehren"])
def test_altes_journal_mit_trenngruppe_zurueck_bytegleich(ort, monkeypatch, art):
    """Ein Journal aus der Trennzeit (Gruppe trennen bzw. zusammenfuehren) bleibt umkehrbar (T-03-50)."""
    sicht = ort.sicht()
    vorher = _zustand(ort.wurzel)
    with monkeypatch.context() as m:
        m.setattr(aa, "ARTEN_GRUPPE", ARTEN_TRENNZEIT)
        gruppe = dreier(ort, sicht, art=art, grund={"trennen": "getrennt"}.get(art, "zusammengefuehrt"),
                        beziehung={"trennen": "getrennt"}.get(art, "zusammengefuehrt"))
        zahlen = aa.anwenden(ort.vorschlag([gruppe]), ort.basis, ort.umzug, ort.sichere(), melde=lambda _t: None)
    assert aa.exitcode(zahlen) == 0 and zahlen["angewendet"] == 1
    assert not {"trennen", "zusammenfuehren"} & set(aa.ARTEN_GRUPPE)
    (journal,) = ort.umzug.glob("journal-*.jsonl")
    assert ort.main("zurueck", journal.name) == 0
    nachher = _zustand(ort.wurzel)
    for nr, ziel in enumerate(TEIL, 1):
        assert nachher.pop(f"99_Archiv/zurueckgenommen/{ziel}") == f"%PDF teil-{nr}".encode()
    assert nachher == vorher
    art_bez = {"trennen": "getrennt"}.get(art, "zusammengefuehrt")
    assert {b["daten"]["art"] for b in ort.ereignisse("beziehung")} == {art_bez}


VERBESSERT_ANWENDEN = """
import sys
import ablage_benennen as ab
freigabe, basis, umzug, vorschlag, sicherung = sys.argv[1:6]
rc = ab.main(["--arbeit", basis, "--umzug", umzug, "--freigabe", freigabe, "anwenden", vorschlag,
              "--sicherung", sicherung])
print("verbessern_geladen=" + str("ablage_verbessern" in sys.modules))
sys.exit(rc)
"""


def test_benennen_anwenden_nimmt_verbessern_vorschlag_an(ort):
    """Tracer 03-05a: ein Vorschlag der Art verbessern laeuft ueber `ablage_benennen.py anwenden`, ohne dass
    ablage_verbessern im Prozess geladen ist (frueher: fremdes Schema, Exit 2)."""
    sicht = ort.sicht()
    alt = f"{BANK}/scan_0001.pdf"
    archiv = f"99_Archiv/verbessert/{alt}"
    x = sicht.an(alt)
    quelle, sha = _ergebnis(ort, "verbessert.pdf", b"%PDF bank-1 verbessert")
    gruppe = {"id": os.urandom(16).hex(), "art": "verbessern", "schritte": [
        {"op": "verschiebe", "exemplar": x["exemplar"], "alt": alt, "neu": archiv, "sha256": x["sha256"],
         "groesse": x["groesse"], "grund": "verbessert", "zusatz": {"herkunft": "alt"}},
        {"op": "veroeffentliche", "quelle": quelle, "neu": alt, "sha256": sha, "grund": "verbessert",
         "zusatz": {"herkunft": "alt", "beziehung": {
             "art": "verbessert", "alt": {"sha256": x["sha256"], "exemplar": x["exemplar"]}}}}],
        "soll": [{"pfad": alt, "sha256": sha}, {"pfad": archiv, "sha256": x["sha256"]}], "nicht_mehr": []}
    datei = ort.vorschlag([gruppe], art="verbessern")
    lauf = _unterprozess(VERBESSERT_ANWENDEN, str(af.FREIGABE), str(ort.basis), str(ort.umzug), str(datei),
                         str(ort.sichere()))
    assert lauf.returncode == 0, lauf.stdout[-2000:] + lauf.stderr[-2000:]
    assert "verbessern_geladen=False" in lauf.stdout
    _nur_zahlen(lauf.stdout)
    assert (ort.wurzel / alt).read_bytes() == b"%PDF bank-1 verbessert"
    assert (ort.wurzel / archiv).read_bytes() == b"%PDF bank-1"


def test_codestand_kennt_einordnen_und_verbessern():
    assert {"ablage_entscheidung.py", "ablage_verbessern.py"} <= set(ae.CODESTAND_DATEIEN)
    assert "ablage_" "einordnen.py" not in ae.CODESTAND_DATEIEN           # 03-05g: entfaellt


# --- Plan 03-05e: bytegleiche Duplikate ohne Schalter, inhaltsgleiche nur mit ----------------------------------------

def _doppelt(sicht: ae.Sicht, alt: str, behalten: str, art: str = "doppelt_bytegleich") -> dict:
    x, b = sicht.an(alt), sicht.an(behalten)
    neu = f"99_Archiv/doppelt/{alt}"
    return {"id": os.urandom(16).hex(), "art": art,
            "behalten": {"exemplar": b["exemplar"], "pfad": b["pfad"], "sha256": b["sha256"]},
            "schritte": [{"op": "verschiebe", "exemplar": x["exemplar"], "alt": alt, "neu": neu,
                          "sha256": x["sha256"], "groesse": x["groesse"], "grund": "doppelt",
                          "zusatz": {"behalten": b["pfad"], "herkunft": "werkzeug"}}],
            "soll": [{"pfad": neu, "sha256": x["sha256"]}], "nicht_mehr": [{"pfad": alt}]}


KOPIE = f"05_Wohnen-{GEHEIM}/Kopie.pdf"


def test_bytegleich_ohne_schalter(ort):
    _schreibe(ort.wurzel, KOPIE, b"%PDF bank-1")
    sicht = ort.sicht()
    datei = ort.vorschlag([_doppelt(sicht, f"{BANK}/scan_0001.pdf", KOPIE)], art="doppelt_bytegleich")
    zahlen = aa.anwenden(datei, ort.basis, ort.umzug, ort.sichere(), melde=lambda _t: None)
    assert zahlen["angewendet"] == 1 and aa.exitcode(zahlen) == 0
    assert (ort.wurzel / f"99_Archiv/doppelt/{BANK}/scan_0001.pdf").read_bytes() == b"%PDF bank-1"
    assert (ort.wurzel / KOPIE).read_bytes() == b"%PDF bank-1"
    assert [e["daten"]["art"] for e in ort.ereignisse("beziehung")] == ["doppelt"]
    assert "doppelt_bytegleich" in aa.ARTEN_VORSCHLAG and "doppelt_bytegleich" in aa.ARTEN_GRUPPE


def test_bytegleich_behaltenes_veraendert(ort):
    _schreibe(ort.wurzel, KOPIE, b"%PDF bank-1")
    sicht = ort.sicht()
    gleich = _doppelt(sicht, f"{BANK}/scan_0001.pdf", KOPIE)
    fremd = _doppelt(sicht, f"{BANK}/scan_0002.pdf", KOPIE)          # andere Bytes als das behaltene
    datei = ort.vorschlag([gleich, fremd], art="doppelt_bytegleich")
    (ort.wurzel / KOPIE).write_bytes(b"%PDF bank-1 inzwischen veraendert")
    vorher = _zustand(ort.wurzel)
    zahlen = aa.anwenden(datei, ort.basis, ort.umzug, ort.sichere(), melde=lambda _t: None)
    assert zahlen["ausgelassen"] == 2 and zahlen["angewendet"] == 0 and aa.exitcode(zahlen) == 4
    assert zahlen["grund_behalten_veraendert"] == 1 and zahlen["grund_nicht_bytegleich"] == 1
    assert _zustand(ort.wurzel) == vorher


def test_inhaltsgleich_braucht_schalter(ort):
    _schreibe(ort.wurzel, KOPIE, b"%PDF bank-1")
    sicht = ort.sicht()
    datei = ort.vorschlag([_doppelt(sicht, f"{BANK}/scan_0001.pdf", KOPIE, art="doppelt_inhalt")], art="doppelte")
    vorher = _zustand(ort.wurzel)
    with pytest.raises(af.Abbruch):
        aa.anwenden(datei, ort.basis, ort.umzug, ort.sichere(), melde=lambda _t: None)
    assert _zustand(ort.wurzel) == vorher
