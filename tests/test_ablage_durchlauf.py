"""Ein Befehl fuer die ganze Kette (Plan 03-05e, 03-SOLL 4 und 7): `ablage_benennen.py durchlauf`.

Nur erfundene Dateien in tmp, keine echten Namen. Das Modell ist ersetzt (`lokal_probe.frage`, Attrappe `Modell`),
Vision und Tesseract werden nicht gebraucht: Stand und Text eines erfundenen PDFs entstehen wie nach `aufbereiten`.
Die Hilfen `ablage_mit`, `aufbereitet`, `Modell` und `referenzattrappe` werden in 05f und 05m importiert.
"""

# ruff: noqa: F811 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import datetime
from collections import Counter
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import ablage_benennen as ab
import ablage_durchlauf as adl
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_umzug as um
import ablage_verbessern as av
import lokal_aufbereiten as auf
import lokal_probe as lp
from tests.test_ablage_benennen_vorschlag import JA, Ort
from tests.test_lokal_aufbereiten import GEHEIM, pdf, textseite

PROJEKT = Path(__file__).resolve().parent.parent
HEUTE = datetime.date(2026, 11, 26)
VERS = f"04_Vers-{GEHEIM}"
WOHNEN = f"05_Wohnen-{GEHEIM}"
SEEBLICK = f"Seeblick {GEHEIM} AG"
BERGSICHT = f"Bergsicht {GEHEIM} AG"
TALWIND = f"Talwind {GEHEIM} AG"
TALWIND_ORDNER = f"Talwind-{GEHEIM}-AG"
TALWIND_NAME = f"Talwind-{GEHEIM}-AG-Police-Moebel-20240131.pdf"
SEEBLICK_ORDNER = f"Seeblick-{GEHEIM}-AG"
SEEBLICK_NAME = f"Seeblick-{GEHEIM}-AG-Police-Hausrat-20240131.pdf"
BERGSICHT_NAME = f"Bergsicht-{GEHEIM}-AG-Police-Auto-20240229.pdf"
STRUKTUR = f"struktur: [{VERS}, {WOHNEN}]\n"
REGELN = f"regeln:\n  - {{absender: {SEEBLICK}, art: \"*\", ordner: {VERS}}}\n"


def felder(absender: str, titel: str, datum: str = "2024-01-31", art: str = "Police") -> dict:
    return {"was_ist_es": art, "gruppe": "korrespondenz", "absender": absender, "titel": titel, "person": "",
            "datum": datum, "zeitraum": ""}


# Merkwort im Text (Felder) bzw. im Absender (Pruefung, Ordnerwahl) → Antworten der Attrappe.
ANTWORTEN = {
    "Seeblick": {"felder": felder(SEEBLICK, "Hausrat")},
    "Bergsicht": {"felder": felder(BERGSICHT, "Auto", "2024-02-29"), "pruefung": {**JA, "absender": "unsicher"}},
    "Talwind": {"felder": felder(TALWIND, "Moebel"), "ordner": WOHNEN},
}


class Modell:
    """Ersetzt `lokal_probe.frage`: je Dokument (Merkwort im Auftrag) Felder, Pruefantworten und Ordnerwahl.

    Zaehlt Felder-Aufrufe (`felder`, auch der zweite Blick) und Ordnerfragen (`ordner`) getrennt.
    """

    def __init__(self, antworten: dict[str, dict] | None = None) -> None:
        self.antworten = dict(ANTWORTEN if antworten is None else antworten)
        self.felder = 0
        self.ordner = 0

    def _fuer(self, prompt: str) -> dict | None:
        return next((a for wort, a in self.antworten.items() if wort in prompt), None)

    def __call__(self, prompt, bilder, schema):
        a = self._fuer(prompt)
        if schema is lp.SCHEMA:
            self.felder += 1
            return dict(a["felder"]) if a else None
        if schema is lp.PRUEF_SCHEMA:
            self.felder += 1
            return dict(a.get("pruefung", JA)) if a else None
        self.ordner += 1
        return {"ordner": a["ordner"]} if a and a.get("ordner") else None


def text_fuer(wort: str) -> str:
    return (f"{wort} Versicherung, Musterstrasse 1, 9999 Musterdorf. Sehr geehrte Damen und Herren, wir senden "
            f"Ihnen die Police und danken fuer das Vertrauen. Mit freundlichen Gruessen, {wort}. ") * 3


def aufbereitet(o: Ort, rel: str, wort: str = "", text: str | None = None, **stand) -> str:
    """Stand und Text wie nach `aufbereiten`, ohne Ghostscript und Vision: eine erfundene Textseite (`text` ersetzt
    den Standardtext, 03-05m)."""
    datei = o.wurzel / rel
    ordner = o.wurzel / rel.split("/", 1)[0]
    bereich = o.bereich
    with auf.arbeitsort(ordner, bereich):
        for name in auf.UNTERORDNER:
            auf._privater_ordner(bereich / name)
        sha = auf.sha256_von(datei)
        eintrag = auf._neuer_eintrag(ordner, datei)
        seite = auf.Seite(nr=1, art="text", woerter=60, text=text or text_fuer(wort or "Niemand"), lesung="vision",
                          bild=textseite())
        auf._speichere(bereich, sha, eintrag, [seite])
        eintrag.update({"gruppe": "lesbar", "offen": "", "urteil": "sauber", "einteilung": "dokument",
                        "schrift": "gedruckt", **stand})
        gesamt = auf.lade_stand(ordner)
        gesamt["dokumente"][sha] = eintrag
        auf.sichere_stand(ordner, gesamt)
    return sha


def zuordnung(o: Ort, text: str) -> None:
    o.umzug.mkdir(parents=True, exist_ok=True)
    (o.umzug / "zuordnung.yaml").write_text(text, encoding="utf-8")


def ablage_mit(tmp_path: Path, monkeypatch, zuordnung_text: str = STRUKTUR + REGELN) -> Ort:
    """Erfundene Ablage mit Versicherungs- und Wohnordner, Freigabe, Arbeitsbereich und zuordnung.yaml in tmp."""
    o = Ort(tmp_path)
    for rel in (VERS, WOHNEN):
        (o.wurzel / rel).mkdir(parents=True)
    liste = tmp_path / "freigabe.yaml"
    liste.write_text(f"freigegeben:\n  - {json.dumps(str(o.wurzel))}\n", encoding="utf-8")
    liste.chmod(0o600)
    monkeypatch.setattr(af, "FREIGABE", liste)
    monkeypatch.setattr(auf, "ARBEIT_ABLAGE", o.basis)
    monkeypatch.setattr(um, "ARBEIT", o.umzug)
    monkeypatch.setattr(ab, "heute", lambda: HEUTE)
    # 03-05m: Stufe 6 baut nur in Tests mit Bau-Attrappe (`mit_bau`); sonst bleibt jede Fassung (digitale Testseiten)
    monkeypatch.setattr(av, "bearbeite", ohne_neue_fassung)
    zuordnung(o, zuordnung_text)
    return o


def ohne_neue_fassung(x, *_argumente, **_benannt) -> dict:
    """Stufe 6 ohne Bau und ohne Werkzeug: keine neue Fassung, wie `av.bearbeite` fuer ein digitales PDF."""
    return {"grund": "digital", "klasse": "digital"}


@pytest.fixture
def ablage(tmp_path, monkeypatch):
    return ablage_mit(tmp_path, monkeypatch)


def drei_scans(o: Ort) -> dict[str, str]:
    """scan_0001 (Regel, sicher), scan_0002 (Modell unsicher), scan_0003 (bytegleich mit einer Datei im Wohnordner)."""
    pdf(o.wurzel / VERS / "scan_0001.pdf", textseite(["Seeblick", "Police", "erfunden"]))
    pdf(o.wurzel / VERS / "scan_0002.pdf", textseite(["Bergsicht", "Police", "erfunden"]))
    pdf(o.wurzel / VERS / "scan_0003.pdf", textseite(["Miete", "Wohnung", "erfunden"]))
    shutil.copyfile(o.wurzel / VERS / "scan_0003.pdf", o.wurzel / WOHNEN / "Miete-Wohnung-2023.pdf")
    return {"scan_0001": aufbereitet(o, f"{VERS}/scan_0001.pdf", "Seeblick"),
            "scan_0002": aufbereitet(o, f"{VERS}/scan_0002.pdf", "Bergsicht"),
            "scan_0003": aufbereitet(o, f"{VERS}/scan_0003.pdf", "Miete")}


def ereignisse(o: Ort, art: str) -> list[dict]:
    return [e for e in ae.lies(o.bereich)[0] if e["art"] == art]


def dokument_an(o: Ort, rel: str) -> str:
    sicht = ae.Sicht(ae.lies(o.bereich)[0])
    x = sicht.an(rel)
    assert x is not None, rel
    return sicht.dokument(x["exemplar"])


def durchlauf(o: Ort, *argv: str) -> int:
    return o.main("durchlauf", str(o.wurzel), *argv)


ZAHLENZEILE = re.compile(r"^(Durchlauf|Nacharbeit|Ausgenommen): ([a-z_]+=\d+ ?)+$")
FORTSCHRITT = re.compile(r"^Durchlauf: stufe \d+/\d+ [a-z_]+( [a-z_]+=\d+)+$")
ID_ZEILE = re.compile(r"^Durchlauf: id=([0-9a-f]{32})$", re.M)       # Kennung des Werkzeugs fuer `zurueck --lauf`


def nur_zahlen(text: str) -> None:
    for verboten in (GEHEIM, "Seeblick", "Bergsicht", "scan_0", "Miete", "Police"):
        assert verboten not in text, verboten
    for zeile in text.splitlines():
        if zeile.startswith(("Durchlauf:", "Nacharbeit:", "Ausgenommen:")):
            assert ZAHLENZEILE.match(zeile) or FORTSCHRITT.match(zeile) or ID_ZEILE.match(zeile) \
                or zeile == "Durchlauf: Zähler-Lücke=1", zeile


# --- Task 1: Tracer, Zaehlzeile, Befehl --------------------------------------------------------------------------

def test_tracer_drei_scans_ganze_kette(ablage, monkeypatch, capsys):
    """Ein Aufruf: Regel-Scan am Soll-Ort, unsicherer in der Nacharbeit, bytegleicher lokal ausgelagert (03-05o O-4,
    nicht mehr ins Archiv); Summe = gesamt."""
    drei_scans(ablage)
    wohnung = (ablage.wurzel / WOHNEN / "Miete-Wohnung-2023.pdf").read_bytes()
    monkeypatch.setattr(lp, "frage", Modell())
    rc = durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere()))
    aus = capsys.readouterr().out
    assert rc == 0, aus
    assert (ablage.wurzel / VERS / SEEBLICK_ORDNER / SEEBLICK_NAME).is_file()
    assert (ablage.wurzel / "98_Unklar" / "unsicher" / BERGSICHT_NAME).is_file()
    assert not (ablage.wurzel / "99_Archiv").exists()
    (kopie,) = (ablage.bereich / "doppelt-lokal").glob("*.pdf")
    assert kopie.read_bytes() == wohnung
    assert sorted(p.name for p in (ablage.wurzel / VERS).rglob("*.pdf")) == [SEEBLICK_NAME]
    (lauf,) = ereignisse(ablage, "durchlauf")
    assert len(lauf["daten"]["dokumente"]) == 3 and lauf["daten"]["referenz"] is None
    assert lauf["daten"]["umfang"] == [VERS] and tuple(lauf["daten"]["stufen"]) == (
        "erfassen", "aufbereiten", "duplikate", "felder", "duplikate_inhalt", "entscheidung", "verbessern",
        "veroeffentlichen")                                           # 03-05m: Stufe 6 verbessern
    sicht = ae.Sicht(ae.lies(ablage.bereich)[0])
    seeblick = sicht.dokument(sicht.an(f"{VERS}/{SEEBLICK_ORDNER}/{SEEBLICK_NAME}")["exemplar"])
    bergsicht = sicht.dokument(sicht.an(f"98_Unklar/unsicher/{BERGSICHT_NAME}")["exemplar"])
    (aus_lokal,) = ereignisse(ablage, "ausgelagert")
    assert aus_lokal["daten"]["alt"] == f"{VERS}/scan_0003.pdf"
    doppelt = aus_lokal["daten"]["dokument"]
    assert set(lauf["daten"]["dokumente"]) == {seeblick, bergsicht, doppelt}
    kette = ereignisse(ablage, "kette")
    assert {e["daten"]["durchlauf"] for e in kette} == {lauf["id"]}
    stufen = {d: [e["daten"]["stufe"] for e in kette if e["daten"]["dokument"] == d] for d in (seeblick, doppelt)}
    assert stufen[seeblick] == list(lauf["daten"]["stufen"])
    assert stufen[doppelt] == ["erfassen", "aufbereiten", "duplikate"]
    for e in kette:
        assert set(e["daten"]) >= {"durchlauf", "dokument", "stufe", "ergebnis", "grund", "revision", "eingaben"}
    ergebnis = {(e["daten"]["dokument"], e["daten"]["stufe"]): e["daten"]["ergebnis"] for e in kette}
    assert ergebnis[(bergsicht, "entscheidung")] == "nacharbeit:unsicher"
    assert ergebnis[(doppelt, "duplikate")] == "erledigt"
    (ende,) = ereignisse(ablage, "durchlauf_ende")
    assert ende["daten"]["durchlauf"] == lauf["id"] and ende["daten"]["summe_ok"] is True
    assert ende["daten"]["gesamt"] == 3
    assert sicht.status(seeblick) == ("fertig", "")
    assert sicht.status(bergsicht) == ("nacharbeit", "unsicher")
    assert sicht.status(doppelt) == ("duplikat", "")
    assert "Durchlauf: gesamt=3 fertig=1 nacharbeit=1 duplikat=1 ausgenommen=0 fehler=0 offen=0" in aus
    assert "Nacharbeit: unsicher=1" in aus
    nur_zahlen(aus)


def test_zaehlzeile_nur_zahlen(ablage, monkeypatch, capsys):
    drei_scans(ablage)
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    aus = capsys.readouterr().out
    zeilen = [z for z in aus.splitlines() if z.startswith("Durchlauf: stufe ")]
    assert len(zeilen) == 8                                  # 03-05o duplikate_inhalt, 03-05m verbessern
    assert zeilen[0].startswith("Durchlauf: stufe 1/8 erfassen ")
    assert all(re.search(r" offen=\d+ dauer_s=\d+$", z) for z in zeilen), zeilen       # 03-05m Diagnose
    assert any(z.startswith("Nacharbeit: ") for z in aus.splitlines())
    assert any(z.startswith("Ausgenommen: ") for z in aus.splitlines())
    nur_zahlen(aus)


def test_rohlesung_zeile_nur_zahlen(ablage, monkeypatch, capsys):
    """03-05s: Zeile `Rohlesung: neu=… dateien=… mb=… fehler=…` (Bestand unter `lesungen/`, nur Zahlen)."""
    import re

    import ablage_durchlauf as adl

    assert adl.rohlesung_zeile(Counter({"neu": 3, "dateien": 7, "bytes": 2_500_000, "fehler": 1})) == \
        "Rohlesung: neu=3 dateien=7 mb=2.50 fehler=1"
    assert adl.rohlesung_zeile(Counter()) is None
    import lokal_leser as ll

    drei_scans(ablage)
    monkeypatch.setattr(lp, "frage", Modell())
    echt = adl._aufbereiten

    def mit_lesung(lauf, dokumente):          # hier liest niemand: eine erfundene Rohlesung wie aus `aufbereiten`
        lesung = ll.Lesung("tesseract", "erfunden", 170, "otsu", 0, 10, 10,
                           (ll.Zeile("Erfunden", (0, 0, 1, 1), 0.9, (ll.Wort("Erfunden", (0, 0, 1, 1), 0.9),)),),
                           "wort")
        ll.lege_ab(lauf.bereich, "f" * 64, 1, lesung, "aufbereiten", True)
        return echt(lauf, dokumente)

    monkeypatch.setitem(adl.STUFE, "aufbereiten", mit_lesung)
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    aus = capsys.readouterr().out
    [zeile] = [z for z in aus.splitlines() if z.startswith("Rohlesung: ")]
    assert re.fullmatch(r"Rohlesung: neu=[1-9]\d* dateien=[1-9]\d* mb=\d+\.\d\d fehler=0", zeile), zeile
    nur_zahlen(aus)


def test_befehl_durchlauf_hilfe():
    lauf = subprocess.run([sys.executable, "ablage_benennen.py", "durchlauf", "--help"], cwd=PROJEKT,
                          capture_output=True, text=True, timeout=120, check=False)
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    assert "--referenz" in lauf.stdout and "--ordner" in lauf.stdout and "--sicherung" in lauf.stdout


def test_ordner_oder_referenz_genau_eines(ablage, capsys):
    assert durchlauf(ablage) == 2
    assert durchlauf(ablage, "--ordner", VERS, "--referenz", VERS) == 2
    assert durchlauf(ablage, "--ordner", "99_Archiv") == 2
    nur_zahlen(capsys.readouterr().out)


def test_ohne_struktur_meldung_und_zeile_ohne_modell(tmp_path, monkeypatch, capsys):
    """Nachtrag Koordinator: fehlt `struktur`, meldet der Durchlauf es (nur fester Grund) und zaehlt ohne_modell."""
    o = ablage_mit(tmp_path, monkeypatch, zuordnung_text="")
    pdf(o.wurzel / VERS / "scan_0001.pdf", textseite(["Seeblick", "Police", "erfunden"]))
    aufbereitet(o, f"{VERS}/scan_0001.pdf", "Seeblick")
    modell = Modell()
    monkeypatch.setattr(lp, "frage", modell)
    assert durchlauf(o, "--ordner", VERS, "--sicherung", str(o.sichere())) == 0
    aus = capsys.readouterr().out
    assert "Hinweis: struktur fehlt in zuordnung.yaml" in aus
    assert "Nacharbeit: unsicher=0 nicht_erkannt=0 widerspruch=0 ohne_absender=0 ohne_modell=1" in aus
    assert modell.ordner == 0
    assert (o.wurzel / "98_Unklar" / "ohne_modell" / SEEBLICK_NAME).is_file()
    nur_zahlen(aus)


# --- Task 2: Referenzmenge, Fortsetzen, Halt, Revision, ruhende Nacharbeit ----------------------------------------

def referenz_scans(o: Ort) -> None:
    """scan_0002 (unsicher → Nacharbeit), scan_0003 (bytegleich → Archiv), scan_0004 (Modell → Wohnordner)."""
    pdf(o.wurzel / VERS / "scan_0002.pdf", textseite(["Bergsicht", "Police", "erfunden"]))
    pdf(o.wurzel / VERS / "scan_0003.pdf", textseite(["Miete", "Wohnung", "erfunden"]))
    pdf(o.wurzel / VERS / "scan_0004.pdf", textseite(["Talwind", "Police", "erfunden"]))
    shutil.copyfile(o.wurzel / VERS / "scan_0003.pdf", o.wurzel / WOHNEN / "Miete-Wohnung-2023.pdf")
    aufbereitet(o, f"{VERS}/scan_0002.pdf", "Bergsicht")
    aufbereitet(o, f"{VERS}/scan_0003.pdf", "Miete")
    aufbereitet(o, f"{VERS}/scan_0004.pdf", "Talwind")


def kette_von(o: Ort, lauf_id: str) -> dict[tuple[str, str], dict]:
    return {(e["daten"]["dokument"], e["daten"]["stufe"]): e["daten"] for e in ereignisse(o, "kette")
            if e["daten"]["durchlauf"] == lauf_id}


def vorschlaege(o: Ort) -> list[Path]:
    ordner = o.bereich / "vorschlaege"
    return sorted(ordner.glob("vorschlag-*.json")) if ordner.is_dir() else []


def test_referenzmenge_bleibt_nach_wegbewegen(ablage, monkeypatch, capsys):
    referenz_scans(ablage)
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    (menge,) = ereignisse(ablage, "referenzmenge")
    assert menge["daten"]["name"] == VERS and len(menge["daten"]["dokumente"]) == 3
    assert (ablage.wurzel / "98_Unklar" / "unsicher" / BERGSICHT_NAME).is_file()
    assert len(list((ablage.bereich / "doppelt-lokal").glob("*.pdf"))) == 1       # 03-05o O-4: lokal
    assert (ablage.wurzel / WOHNEN / TALWIND_ORDNER / TALWIND_NAME).is_file()
    assert not list((ablage.wurzel / VERS).rglob("*.pdf"))
    capsys.readouterr()
    assert durchlauf(ablage, "--referenz", VERS) == 0
    aus = capsys.readouterr().out
    erster, zweiter = ereignisse(ablage, "durchlauf")
    assert zweiter["daten"]["dokumente"] == erster["daten"]["dokumente"] == menge["daten"]["dokumente"]
    assert zweiter["daten"]["referenz"] == VERS
    assert set(zweiter["daten"]["umfang"]) >= {VERS, WOHNEN, "98_Unklar"}          # 03-05o O-4: nichts im Archiv
    assert len(ereignisse(ablage, "referenzmenge")) == 1
    assert "Durchlauf: gesamt=3 fertig=1 nacharbeit=1 duplikat=1 ausgenommen=0 fehler=0 offen=0" in aus
    nur_zahlen(aus)


def test_referenzmenge_ohne_neue_dateien(ablage, monkeypatch, capsys):
    referenz_scans(ablage)
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    pdf(ablage.wurzel / VERS / "scan_0009.pdf", textseite(["Seeblick", "neu", "erfunden"]))
    aufbereitet(ablage, f"{VERS}/scan_0009.pdf", "Seeblick")
    capsys.readouterr()
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    aus = capsys.readouterr().out
    assert "Durchlauf: gesamt=3 " in aus
    assert (ablage.wurzel / VERS / "scan_0009.pdf").is_file()           # nicht in der Menge, nicht angefasst
    neu = dokument_an(ablage, f"{VERS}/scan_0009.pdf")
    assert all(neu not in e["daten"]["dokumente"] for e in ereignisse(ablage, "durchlauf"))


MODELLWAHL = {"Seeblick": {"felder": felder(SEEBLICK, "Hausrat"), "ordner": VERS},
              "Talwind": {"felder": felder(TALWIND, "Moebel"), "ordner": WOHNEN},
              "Bergsicht": {"felder": felder(BERGSICHT, "Auto", "2024-02-29"), "ordner": VERS}}


def drei_fuer_das_modell(o: Ort) -> None:
    for nr, wort in enumerate(("Bergsicht", "Seeblick", "Talwind"), 1):
        pdf(o.wurzel / VERS / f"scan_000{nr}.pdf", textseite([wort, "Police", "erfunden"]))
        aufbereitet(o, f"{VERS}/scan_000{nr}.pdf", wort)


def test_fortsetzen_mit_denselben_ids(tmp_path, monkeypatch, capsys):
    o = ablage_mit(tmp_path, monkeypatch, zuordnung_text=STRUKTUR)
    drei_fuer_das_modell(o)
    modell = Modell(MODELLWAHL)
    monkeypatch.setattr(lp, "frage", modell)
    echt = ab._modellwahl
    aufrufe = []

    def abbruch_beim_zweiten(*argumente, **benannt):
        aufrufe.append(1)
        if len(aufrufe) == 2:
            raise RuntimeError("eingeschleust")
        return echt(*argumente, **benannt)

    monkeypatch.setattr(ab, "_modellwahl", abbruch_beim_zweiten)
    sicherung = str(o.sichere())
    assert durchlauf(o, "--ordner", VERS, "--sicherung", sicherung) == 1
    assert not ereignisse(o, "durchlauf_ende")
    (lauf,) = ereignisse(o, "durchlauf")
    felder_vorher = modell.felder
    assert felder_vorher > 0
    verschoben = dokument_an(o, f"{VERS}/scan_0001.pdf")
    assert verschoben in lauf["daten"]["dokumente"]
    os.rename(o.wurzel / VERS / "scan_0001.pdf", o.wurzel / WOHNEN / "scan_0001.pdf")     # Der Nutzer im Finder
    monkeypatch.setattr(ab, "_modellwahl", echt)
    capsys.readouterr()
    assert durchlauf(o, "--ordner", VERS, "--sicherung", sicherung) == 0
    aus = capsys.readouterr().out
    assert len(ereignisse(o, "durchlauf")) == 1                       # kein neuer Durchlauf, dieselben IDs
    (ende,) = ereignisse(o, "durchlauf_ende")
    assert ende["daten"]["durchlauf"] == lauf["id"] and ende["daten"]["summe_ok"] is True
    assert ende["daten"]["gesamt"] == 3
    assert modell.felder == felder_vorher                             # Felder nicht neu gerechnet
    sicht = ae.Sicht(ae.lies(o.bereich)[0])
    assert sicht.status(verschoben)[0] == "fertig"                   # in der Menge geblieben und durch
    x = next(x for x in sicht.aktuelle() if sicht.dokument(x["exemplar"]) == verschoben)
    assert x["pfad"].startswith(f"{WOHNEN}/")                         # Nutzer-Ort gilt (Schutz je Feld)
    assert "Durchlauf: fortgesetzt=1" in aus and "Durchlauf: gesamt=3 " in aus
    nur_zahlen(aus)


ABSTURZ_DURCHLAUF = """
import os, sys
sys.path.insert(0, {projekt!r})
import ablage_anwenden as aa
import ablage_benennen as ab
import lokal_probe as lp
echt = aa.anwenden

def anwenden(*argumente, **benannt):
    echt(*argumente, **benannt)
    os._exit(9)                    # nach anwenden, vor dem kette-Ereignis der letzten Stufe

def kein_modell(*argumente, **benannt):
    os._exit(7)

aa.anwenden = anwenden
lp.frage = kein_modell
sys.exit(ab.main(sys.argv[1:]))
"""


def _leere_sicherung(ablage) -> Path:
    """Vollsicherung ohne Inhalt: `--sicherung` mit Luecke bricht vor jeder Bewegung ab (Exit 2)."""
    leer = ablage.tmp / "sicherung-leer"
    leer.mkdir(exist_ok=True)
    return leer


def test_absturz_vor_kette_wird_nachgetragen(ablage, monkeypatch, capsys):
    pdf(ablage.wurzel / VERS / "scan_0001.pdf", textseite(["Seeblick", "Police", "erfunden"]))
    aufbereitet(ablage, f"{VERS}/scan_0001.pdf", "Seeblick")
    monkeypatch.setattr(lp, "frage", Modell())
    # 03-05j: ohne --sicherung kein Halt mehr; eine Vollsicherung mit Luecke haelt weiterhin vor der Bewegung.
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(_leere_sicherung(ablage))) == 2
    skript = ablage.tmp / "absturz_durchlauf.py"
    skript.write_text(ABSTURZ_DURCHLAUF.format(projekt=str(PROJEKT)), encoding="utf-8")
    lauf = subprocess.run([sys.executable, str(skript), "--arbeit", str(ablage.basis), "--umzug", str(ablage.umzug),
                           "--freigabe", str(af.FREIGABE), "durchlauf", str(ablage.wurzel), "--ordner", VERS,
                           "--sicherung", str(ablage.sichere())],
                          capture_output=True, text=True, timeout=300, check=False)
    assert lauf.returncode == 9, lauf.stdout[-2000:] + lauf.stderr[-2000:]
    assert (ablage.wurzel / VERS / SEEBLICK_ORDNER / SEEBLICK_NAME).is_file()
    assert not [e for e in ereignisse(ablage, "kette") if e["daten"]["stufe"] == "veroeffentlichen"]
    capsys.readouterr()
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    aus = capsys.readouterr().out
    (veroeffentlichen,) = [e for e in ereignisse(ablage, "kette") if e["daten"]["stufe"] == "veroeffentlichen"]
    assert veroeffentlichen["daten"]["ergebnis"] == "erledigt"
    assert len(list(ablage.umzug.glob("journal-*.jsonl"))) == 1      # keine zweite Bewegung
    assert [p.name for p in ablage.wurzel.rglob("*.pdf") if VERS in str(p)] == [SEEBLICK_NAME]
    assert "Durchlauf: gesamt=1 fertig=1 " in aus
    nur_zahlen(aus)


def test_laufehler_haelt_an(ablage, monkeypatch, capsys):
    drei_scans(ablage)
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(_leere_sicherung(ablage))) == 2   # Luecke: Exit 2
    assert not ereignisse(ablage, "durchlauf_ende")
    stufen = {e["daten"]["stufe"] for e in ereignisse(ablage, "kette")}
    assert stufen == {"erfassen", "aufbereiten"}                     # Fortschritt bleibt, Halt vor Stufe 3
    capsys.readouterr()
    with monkeypatch.context() as m:
        m.setattr(aa_modul(), "soll_abweichungen", lambda _g, _w: 1)
        assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 1
    aus = capsys.readouterr().out
    assert "Halt: " in aus and "Durchlauf: stufe 3/8" not in aus     # Halt in Stufe 3, das Duplikat ist bewegt
    assert not (ablage.wurzel / VERS / "scan_0003.pdf").exists()     # 03-05o O-4: lokal ausgelagert
    assert len(list((ablage.bereich / "doppelt-lokal").glob("*.pdf"))) == 1
    assert not ereignisse(ablage, "durchlauf_ende") and len(ereignisse(ablage, "durchlauf")) == 1
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    aus = capsys.readouterr().out
    assert "Durchlauf: gesamt=3 fertig=1 nacharbeit=1 duplikat=1 ausgenommen=0 fehler=0 offen=0" in aus


def aa_modul():
    import ablage_anwenden as aa
    return aa


def test_zweiter_lauf_ohne_aenderung_rechnet_nichts(ablage, monkeypatch, capsys):
    referenz_scans(ablage)
    pdf(ablage.wurzel / VERS / "scan_0001.pdf", textseite(["Seeblick", "Police", "erfunden"]))
    aufbereitet(ablage, f"{VERS}/scan_0001.pdf", "Seeblick")
    modell = Modell()
    monkeypatch.setattr(lp, "frage", modell)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    zeile1 = [z for z in capsys.readouterr().out.splitlines() if z.startswith("Durchlauf: gesamt=")]
    aufrufe, vorher = (modell.felder, modell.ordner), vorschlaege(ablage)
    assert durchlauf(ablage, "--referenz", VERS) == 0               # ohne Sicherung: nichts zu bewegen
    zeile2 = [z for z in capsys.readouterr().out.splitlines() if z.startswith("Durchlauf: gesamt=")]
    assert (modell.felder, modell.ordner) == aufrufe and vorschlaege(ablage) == vorher
    assert zeile1 == zeile2
    zweiter = ereignisse(ablage, "durchlauf")[-1]
    for (_d, stufe), k in kette_von(ablage, zweiter["id"]).items():
        if k["ergebnis"].startswith("nacharbeit:"):
            assert stufe == "entscheidung" and k["grund"] == "ruht"
        else:
            assert k["ergebnis"] == "nicht_noetig", (stufe, k["ergebnis"])


def test_nacharbeit_ruht_bei_gleicher_revision(ablage, monkeypatch, capsys):
    pdf(ablage.wurzel / VERS / "scan_0004.pdf", textseite(["Talwind", "Police", "erfunden"]))
    aufbereitet(ablage, f"{VERS}/scan_0004.pdf", "Talwind")
    modell = Modell({"Talwind": {"felder": felder(TALWIND, "Moebel")}})          # waehlt keinen Ordner
    monkeypatch.setattr(lp, "frage", modell)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert (ablage.wurzel / "98_Unklar" / "ohne_modell" / TALWIND_NAME).is_file()
    assert modell.ordner == 1
    capsys.readouterr()
    assert durchlauf(ablage, "--referenz", VERS) == 0
    aus = capsys.readouterr().out
    assert modell.ordner == 1                                         # kein erneuter Modellaufruf
    zweiter = ereignisse(ablage, "durchlauf")[-1]
    (k,) = [k for (_d, s), k in kette_von(ablage, zweiter["id"]).items() if s == "entscheidung"]
    assert (k["ergebnis"], k["grund"]) == ("nacharbeit:ohne_modell", "ruht")
    assert "Nacharbeit: unsicher=0 nicht_erkannt=0 widerspruch=0 ohne_absender=0 ohne_modell=1" in aus


def test_neue_regel_nur_betroffene(tmp_path, monkeypatch, capsys):
    """03-05h A-5: eine neue Regel fuer einen Absender entscheidet nur dessen Dokumente neu; kein Modellaufruf fuer
    das Dokument, dessen Ort jetzt die Regel bestimmt, die anderen bleiben `nicht_noetig`."""
    o = ablage_mit(tmp_path, monkeypatch, zuordnung_text=STRUKTUR)
    pdf(o.wurzel / VERS / "scan_0001.pdf", textseite(["Seeblick", "Police", "erfunden"]))
    pdf(o.wurzel / VERS / "scan_0004.pdf", textseite(["Talwind", "Police", "erfunden"]))
    aufbereitet(o, f"{VERS}/scan_0001.pdf", "Seeblick")
    aufbereitet(o, f"{VERS}/scan_0004.pdf", "Talwind")
    modell = Modell({**ANTWORTEN, "Seeblick": {**ANTWORTEN["Seeblick"], "ordner": VERS}})
    monkeypatch.setattr(lp, "frage", modell)
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 0
    assert (o.wurzel / WOHNEN / TALWIND_ORDNER / TALWIND_NAME).is_file()
    aufrufe = (modell.felder, modell.ordner)
    seeblick = dokument_an(o, f"{VERS}/{SEEBLICK_ORDNER}/{SEEBLICK_NAME}")
    talwind = dokument_an(o, f"{WOHNEN}/{TALWIND_ORDNER}/{TALWIND_NAME}")
    zuordnung(o, STRUKTUR + f"regeln:\n  - {{absender: Talwind, match: any, art: \"*\", ordner: {VERS}}}\n")
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 0
    assert (o.wurzel / VERS / TALWIND_ORDNER / TALWIND_NAME).is_file()
    assert (modell.felder, modell.ordner) == aufrufe
    zweiter = ereignisse(o, "durchlauf")[-1]
    ergebnis = {d: k["ergebnis"] for (d, s), k in kette_von(o, zweiter["id"]).items() if s == "entscheidung"}
    assert ergebnis == {talwind: "erledigt", seeblick: "nicht_noetig"}


def test_regelaenderung_entscheidet_neu(ablage, monkeypatch, capsys):
    pdf(ablage.wurzel / VERS / "scan_0001.pdf", textseite(["Seeblick", "Police", "erfunden"]))
    aufbereitet(ablage, f"{VERS}/scan_0001.pdf", "Seeblick")
    modell = Modell()
    monkeypatch.setattr(lp, "frage", modell)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert (ablage.wurzel / VERS / SEEBLICK_ORDNER / SEEBLICK_NAME).is_file()
    felder_vorher = modell.felder
    zuordnung(ablage, STRUKTUR + f"regeln:\n  - {{absender: {SEEBLICK}, art: \"*\", ordner: {WOHNEN}}}\n")
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert (ablage.wurzel / WOHNEN / SEEBLICK_ORDNER / SEEBLICK_NAME).is_file()
    assert modell.felder == felder_vorher
    zweiter = ereignisse(ablage, "durchlauf")[-1]
    ergebnis = {s: k["ergebnis"] for (_d, s), k in kette_von(ablage, zweiter["id"]).items()}
    assert ergebnis == {"erfassen": "nicht_noetig", "aufbereiten": "nicht_noetig", "duplikate": "nicht_noetig",
                        "felder": "nicht_noetig", "duplikate_inhalt": "nicht_noetig", "entscheidung": "erledigt",
                        "verbessern": "nicht_noetig", "veroeffentlichen": "erledigt"}      # 03-05m
    nur_zahlen(capsys.readouterr().out)


def _bestaetige(o: Ort, rel: str) -> None:
    sicht = ae.Sicht(ae.lies(o.bereich)[0])
    x = sicht.an(rel)
    dokument = sicht.dokument(x["exemplar"])
    with ae.Schreiber(o.bereich, o.bereich.name, "test") as s:
        for feld, wert in (("name", rel.rsplit("/", 1)[1]), ("ort", rel.rsplit("/", 1)[0])):
            s.schreibe("bestaetigung", {"dokument": dokument, "exemplar": x["exemplar"], "feld": feld, "wert": wert,
                                        "wie": "etikett", "korrektur": False, "ereignis": None})


def test_logikversion_rechnet_nur_ihre_stufe(ablage, monkeypatch, capsys):
    import ablage_entscheidung as en

    pdf(ablage.wurzel / VERS / "scan_0001.pdf", textseite(["Seeblick", "Police", "erfunden"]))
    aufbereitet(ablage, f"{VERS}/scan_0001.pdf", "Seeblick")
    pdf(ablage.wurzel / VERS / "scan_0004.pdf", textseite(["Talwind", "Police", "erfunden"]))
    aufbereitet(ablage, f"{VERS}/scan_0004.pdf", "Talwind")
    modell = Modell()
    monkeypatch.setattr(lp, "frage", modell)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    talwind = f"{WOHNEN}/{TALWIND_ORDNER}/{TALWIND_NAME}"
    _bestaetige(ablage, talwind)
    assert durchlauf(ablage, "--referenz", VERS) == 0                # Bestaetigung: neu entschieden, bleibt
    aufrufe = (modell.felder, modell.ordner)
    zustand = sorted(str(p.relative_to(ablage.wurzel)) for p in ablage.wurzel.rglob("*.pdf"))
    assert durchlauf(ablage, "--referenz", VERS) == 0
    dritter = ereignisse(ablage, "durchlauf")[-1]
    assert {k["ergebnis"] for (_d, s), k in kette_von(ablage, dritter["id"]).items()} == {"nicht_noetig"}
    monkeypatch.setattr(en, "LOGIK_ORT", en.LOGIK_ORT + 1)
    assert durchlauf(ablage, "--referenz", VERS) == 0
    vierter = ereignisse(ablage, "durchlauf")[-1]
    ergebnis = {s: k["ergebnis"] for (_d, s), k in kette_von(ablage, vierter["id"]).items()}
    assert ergebnis["felder"] == "nicht_noetig" and ergebnis["entscheidung"] == "erledigt"
    assert (modell.felder, modell.ordner) == aufrufe                  # kein Modellaufruf fuer Felder und Ordner
    assert sorted(str(p.relative_to(ablage.wurzel)) for p in ablage.wurzel.rglob("*.pdf")) == zustand
    assert talwind in zustand
    nur_zahlen(capsys.readouterr().out)


def test_fortschritt_je_stufe(ablage, monkeypatch, capsys):
    drei_scans(ablage)
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    zeilen = [z for z in capsys.readouterr().out.splitlines() if z.startswith("Durchlauf: stufe ")]
    namen = ("erfassen", "aufbereiten", "duplikate", "felder", "duplikate_inhalt", "entscheidung", "verbessern",
             "veroeffentlichen")
    assert [z.split()[3] for z in zeilen] == list(namen)
    for nr, zeile in enumerate(zeilen, 1):
        assert FORTSCHRITT.match(zeile) and zeile.split()[2] == f"{nr}/8"
        werte = dict(teil.split("=") for teil in zeile.split()[4:])
        assert int(werte.pop("dauer_s")) >= 0                       # 03-05m Diagnose: Dauer, kein Dokumentzaehler
        assert set(werte) >= {"erledigt", "nicht_noetig", "fehler", "offen"}
        assert sum(int(v) for v in werte.values()) == 3
    assert " erledigt=1 nicht_noetig=2 nacharbeit=0 fehler=0 offen=0 dauer_s=" in zeilen[2]
    assert " erledigt=2 nicht_noetig=0 nacharbeit=0 fehler=0 offen=1 dauer_s=" in zeilen[7]


def test_zwei_durchlaeufe_gesperrt(ablage, capsys):
    sperre = ablage.bereich / "durchlauf"
    af.lege_arbeitsordner_an(sperre)
    with auf._nur_ein_lauf(sperre):
        assert durchlauf(ablage, "--ordner", VERS) == 2
    assert not ereignisse(ablage, "durchlauf")
    nur_zahlen(capsys.readouterr().out)


# --- Task 3: Summenprobe ueber alle Faelle (Attrappe mit 38 Dateien), Laufzeitpruefung ------------------------------

NORDLICHT = f"Nordlicht {GEHEIM} AG"
# Erwartete Zaehler von Lauf 1 und Lauf 2 (dieselben): 20 + 5 + 1 fertig; 4 unsicher, 1 nicht erkannt, 3 Widerspruch.
ERWARTET_38 = ("Durchlauf: gesamt=38 fertig=26 nacharbeit=8 duplikat=1 ausgenommen=2 fehler=1 offen=0",
               "Nacharbeit: unsicher=4 nicht_erkannt=1 widerspruch=3 ohne_absender=0 ohne_modell=0 fehler=0"
               " dauerhaft=0",
               "Ausgenommen: nicht_pdf=1 fest=1 archiv=0 steuer=0")


def _scan(o: Ort, rel: str, wort: str, absender: str, antworten: dict, nr: int, ordner: str | None = None,
          pruefung: dict | None = None, **stand) -> None:
    (o.wurzel / rel).parent.mkdir(parents=True, exist_ok=True)
    pdf(o.wurzel / rel, textseite([wort, "Police", "erfunden"]))
    aufbereitet(o, rel, wort, **stand)
    antworten[wort] = {"felder": felder(absender, f"Vertrag {wort}", f"2024-01-{nr % 28 + 1:02d}"),
                       "pruefung": pruefung or JA, "ordner": ordner}


def referenzattrappe(o: Ort) -> dict[str, dict]:
    """38 erfundene Dateien unter VERS (Ort aus `ablage_mit`); Rueckgabe: Antworten fuer `Modell`.

    24 gewoehnliche Scans (10 Regel, 10 Modell, 4 unsicher), 5 mit Trennstand aus der Trennzeit, 2 in alten
    Sonderordnern (`_unsicher` sicher, `_nicht-erkannt` nicht gewaehlt), 1 `notiz.txt`, 1 bytegleiches Duplikat einer
    Datei im Wohnordner, 1 unter einem Ordner mit `.fest`, 1 mit gescheiterter Aufbereitung, 3 mit Modellantwort gegen
    die klare Bestand-Mehrheit (Widerspruch). Merkwoerter `MerkwortNNX` stehen in Text und Titel.
    """
    antworten: dict[str, dict] = {}
    unsicher = {**JA, "absender": "unsicher"}
    for nr in range(1, 39):
        wort = f"Merkwort{nr:02d}X"
        rel = f"{VERS}/scan_{nr:04d}.pdf"
        if nr <= 10:
            _scan(o, rel, wort, SEEBLICK, antworten, nr)                                   # Regel
        elif nr <= 20:
            _scan(o, rel, wort, TALWIND, antworten, nr, ordner=VERS)                       # Modell
        elif nr <= 24:
            _scan(o, rel, wort, BERGSICHT, antworten, nr, pruefung=unsicher)               # unsicher
        elif nr <= 29:
            _scan(o, rel, wort, SEEBLICK, antworten, nr, trennung={"teile": 2}, trenn_ordner="getrennt/erfunden",
                  zusammenfuehren=False)                                                    # Trennzeit
        elif nr == 30:
            _scan(o, f"{VERS}/_unsicher/scan_{nr:04d}.pdf", wort, SEEBLICK, antworten, nr)
        elif nr == 31:
            _scan(o, f"{VERS}/_nicht-erkannt/scan_{nr:04d}.pdf", wort, SEEBLICK, antworten, nr,
                  einteilung="sonstiges")
        elif nr == 32:
            (o.wurzel / VERS / "notiz.txt").write_text("erfundene Notiz\n", encoding="utf-8")
        elif nr == 33:
            _scan(o, rel, wort, SEEBLICK, antworten, nr)
            shutil.copyfile(o.wurzel / rel, o.wurzel / WOHNEN / "Rechnung-Wohnung-2023.pdf")
        elif nr == 34:
            (o.wurzel / VERS / "Sammlung").mkdir()
            (o.wurzel / VERS / "Sammlung" / ".fest").write_text("", encoding="utf-8")
            _scan(o, f"{VERS}/Sammlung/scan_{nr:04d}.pdf", wort, SEEBLICK, antworten, nr)
        elif nr == 35:
            _scan(o, rel, wort, SEEBLICK, antworten, nr, gruppe="fehler")                  # Aufbereitung scheitert
        else:
            _scan(o, rel, wort, NORDLICHT, antworten, nr, ordner=WOHNEN)                   # gegen die Mehrheit
    return antworten


@pytest.fixture
def attrappe(tmp_path, monkeypatch):
    o = ablage_mit(tmp_path, monkeypatch)
    modell = Modell(referenzattrappe(o))
    monkeypatch.setattr(lp, "frage", modell)
    return o, modell


def _zeilen(aus: str) -> tuple[str, ...]:
    return tuple(z for z in aus.splitlines() if z.startswith(("Durchlauf: gesamt=", "Nacharbeit:", "Ausgenommen:")))


def test_summe_gleich_gesamt_38(attrappe, capsys):
    o, _modell = attrappe
    assert sum(1 for p in (o.wurzel / VERS).rglob("*") if p.is_file() and not p.name.startswith(".")) == 38
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 4      # ein Dokumentfehler
    aus = capsys.readouterr().out
    assert _zeilen(aus) == ERWARTET_38
    (ende,) = ereignisse(o, "durchlauf_ende")
    assert ende["daten"]["gesamt"] == 38 and ende["daten"]["summe_ok"] is True
    assert sum(ende["daten"]["zahlen"][k] for k in ("fertig", "nacharbeit", "duplikat", "ausgenommen", "fehler",
                                                    "offen")) == 38
    nur_zahlen(aus)


def test_lauf2_zaehlt_wieder_38(attrappe, capsys):
    o, modell = attrappe
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 4
    capsys.readouterr()
    draussen = sum(1 for p in o.wurzel.rglob("*.pdf") if VERS not in str(p.relative_to(o.wurzel)))
    assert draussen == 9                                         # 8 in der Nacharbeit, 1 im Archiv
    aufrufe = (modell.felder, modell.ordner)
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 4
    aus = capsys.readouterr().out
    assert _zeilen(aus) == ERWARTET_38
    assert (modell.felder, modell.ordner) == aufrufe
    erster, zweiter = ereignisse(o, "durchlauf")
    assert zweiter["daten"]["dokumente"] == erster["daten"]["dokumente"] and len(erster["daten"]["dokumente"]) == 38
    nur_zahlen(aus)


def test_alte_sonderordner_werden_entschieden(attrappe, capsys):
    o, _modell = attrappe
    um.binde_umzug(um._arbeit(o.umzug), o.wurzel)
    um.inventar(o.wurzel, o.umzug)
    ae.nachtragen(o.bereich, o.umzug)
    unsicher_doc = dokument_an(o, f"{VERS}/_unsicher/scan_0030.pdf")
    nicht_erkannt_doc = dokument_an(o, f"{VERS}/_nicht-erkannt/scan_0031.pdf")
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 4
    assert not list((o.wurzel / VERS / "_unsicher").glob("*.pdf"))
    assert not list((o.wurzel / VERS / "_nicht-erkannt").glob("*.pdf"))
    assert (o.wurzel / "98_Unklar" / "nicht_erkannt" / "scan_0031.pdf").is_file()
    soll = f"{VERS}/{SEEBLICK_ORDNER}/Seeblick-{GEHEIM}-AG-Police-Vertrag-Merkwort30X-20240103.pdf"
    assert (o.wurzel / soll).is_file()
    sicht = ae.Sicht(ae.lies(o.bereich)[0])
    assert sicht.dokument(sicht.an(soll)["exemplar"]) == unsicher_doc
    assert sicht.dokument(sicht.an("98_Unklar/nicht_erkannt/scan_0031.pdf")["exemplar"]) == nicht_erkannt_doc
    assert sicht.status(nicht_erkannt_doc) == ("nacharbeit", "nicht_erkannt")
    journal = "".join(p.read_text(encoding="ascii") for p in o.umzug.glob("journal-*.jsonl"))
    for alt in (f"{VERS}/_unsicher/scan_0030.pdf", f"{VERS}/_nicht-erkannt/scan_0031.pdf"):
        assert json.dumps(alt)[1:-1] in journal                       # Bewegung im Journal
    nur_zahlen(capsys.readouterr().out)


STAENDE = {
    "erfassen": [None, ("erledigt", ""), ("nicht_noetig", ""), ("nicht_noetig", "nicht_pdf"),
                 ("nicht_noetig", "fest"), ("nicht_noetig", "archiv"), ("nicht_noetig", "duplikat"),
                 ("fehler", "fehlt")],
    "duplikate": [None, ("erledigt", ""), ("nicht_noetig", ""), ("fehler", "gruppe_x")],
    "entscheidung": [None, ("erledigt", ""), ("nacharbeit:unsicher", ""), ("nacharbeit:widerspruch", "ruht"),
                     ("nicht_noetig", ""), ("fehler", "konflikt")],
    "veroeffentlichen": [None, ("erledigt", ""), ("nicht_noetig", ""), ("fehler", "gruppe_x")],
}


def test_genau_ein_bucket_je_dokument():
    import itertools

    import ablage_durchlauf as adl

    menge, staende = [], {}
    for nr, kombination in enumerate(itertools.product(*STAENDE.values())):
        dokument = f"d{nr:04d}"
        menge.append(dokument)
        staende[dokument] = {s: {"ergebnis": k[0], "grund": k[1]} for s, k in zip(STAENDE, kombination, strict=True)
                             if k is not None}
    zuordnung = adl.zaehle(menge, staende)
    assert adl.luecke(menge, zuordnung) == 0
    assert sorted(d for ds in zuordnung.values() for d in ds) == sorted(menge)
    assert {k.split(":", 1)[0] for k in zuordnung} <= set(adl.BUCKETS)
    zahlen = adl.zahlen_aus(zuordnung)
    assert sum(zahlen[k] for k in adl.BUCKETS) == len(menge)
    vorrang = adl.status_aus
    assert vorrang({"erfassen": {"ergebnis": "nicht_noetig", "grund": "archiv"},
                    "duplikate": {"ergebnis": "erledigt", "grund": ""}}) == ("ausgenommen", "archiv")
    assert vorrang({"erfassen": {"ergebnis": "nicht_noetig", "grund": "duplikat"}}) == ("duplikat", "")
    assert vorrang({"entscheidung": {"ergebnis": "nacharbeit:unsicher", "grund": ""},
                    "veroeffentlichen": {"ergebnis": "fehler", "grund": "x"}}) == ("fehler", "x")
    assert vorrang({"entscheidung": {"ergebnis": "nacharbeit:unsicher", "grund": ""}}) == ("offen", "")
    # Laufzeitpruefung erkennt fehlende, doppelte und fremde Zuordnungen
    assert adl.luecke(["a", "b"], {"fertig": ["a"]}) == 1
    assert adl.luecke(["a"], {"fertig": ["a"], "offen": ["a"]}) == 1
    assert adl.luecke(["a"], {"fertig": ["a", "z"]}) == 1
    assert adl.luecke(["a"], {"unbekannt": ["a"]}) == 2


def test_summe_nach_fortsetzen(attrappe, monkeypatch, capsys):
    o, modell = attrappe
    with monkeypatch.context() as m:
        def abbruch(*_argumente, **_benannt):
            raise RuntimeError("eingeschleust")
        m.setattr(ab, "felder_rechnen", abbruch)
        assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 1
    assert not ereignisse(o, "durchlauf_ende")
    assert {e["daten"]["stufe"] for e in ereignisse(o, "kette")} == {"erfassen", "aufbereiten", "duplikate"}
    capsys.readouterr()
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 4
    aus = capsys.readouterr().out
    assert "Durchlauf: fortgesetzt=1" in aus and _zeilen(aus) == ERWARTET_38
    assert len(ereignisse(o, "durchlauf")) == 1
    nur_zahlen(aus)


def test_zaehler_luecke_exit_1(ablage, monkeypatch, capsys):
    import ablage_durchlauf as adl

    drei_scans(ablage)
    monkeypatch.setattr(lp, "frage", Modell())
    echt = adl.zaehle

    def ohne_eines(menge, staende):
        zuordnung = echt(menge, staende)
        schluessel = next(iter(zuordnung))
        zuordnung[schluessel] = zuordnung[schluessel][1:]
        return zuordnung

    monkeypatch.setattr(adl, "zaehle", ohne_eines)
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 1
    aus = capsys.readouterr().out
    assert "Durchlauf: Zähler-Lücke=1" in aus
    assert not [e for e in ereignisse(ablage, "durchlauf_ende") if e["daten"]["summe_ok"] is True]
    nur_zahlen(aus)


# --- Plan 03-05j: Durchlauf, wenn der Rest der Ablage nur online liegt -------------------------------------------

def test_durchlauf_mit_online_ordnern(ablage, monkeypatch, capsys):
    """Ein weiterer Themenordner nur als Platzhalter: der Durchlauf ueber VERS laeuft durch und liest ihn nie;
    nach dem ersten Ganzinventar hasht ein Durchlauf nur noch seinen Umfang (03-05j)."""
    pdf(ablage.wurzel / VERS / "scan_0001.pdf", textseite(["Seeblick", "Police", "erfunden"]))
    aufbereitet(ablage, f"{VERS}/scan_0001.pdf", "Seeblick")
    online = ablage.wurzel / f"06_Online-{GEHEIM}"
    online.mkdir()
    for i in range(3):
        (online / f"alt-{i}.pdf").write_bytes(f"%PDF online {i}".encode())
    (ablage.wurzel / WOHNEN / "Wohnung.pdf").write_bytes(b"%PDF wohnung lokal")
    inos = {os.lstat(p).st_ino for p in online.iterdir()}
    monkeypatch.setattr(um, "ist_platzhalter", lambda st: st.st_ino in inos)
    gelesen: list[str] = []
    echt = auf.sha256_von

    def spion(pfad):
        assert os.lstat(pfad).st_ino not in inos, "Platzhalter gelesen"
        if ablage.wurzel in Path(pfad).parents:
            gelesen.append(Path(pfad).relative_to(ablage.wurzel).as_posix())
        return echt(pfad)

    monkeypatch.setattr(auf, "sha256_von", spion)
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--ordner", VERS) == 0                  # ohne --sicherung (Sicherung je Operation)
    assert (ablage.wurzel / VERS / SEEBLICK_ORDNER / SEEBLICK_NAME).is_file()
    capsys.readouterr()
    gelesen.clear()
    pdf(ablage.wurzel / VERS / "scan_0002.pdf", textseite(["Bergsicht", "Police", "erfunden"]))
    aufbereitet(ablage, f"{VERS}/scan_0002.pdf", "Bergsicht")
    assert durchlauf(ablage, "--ordner", VERS) == 0
    assert (ablage.wurzel / "98_Unklar" / "unsicher" / BERGSICHT_NAME).is_file()
    assert gelesen and not [p for p in gelesen if p.startswith(WOHNEN)]   # nur der Umfang wird gehasht
    nur_zahlen(capsys.readouterr().out)


def test_durchlauf_sichert_am_ende(ablage, monkeypatch, capsys):
    """Nach jedem Durchlauf, auch nach einem Halt, sind die Arbeitsdaten inkrementell gesichert (03-05j, B09)."""
    import ablage_anwenden as aa
    import ablage_sicherung as asi

    drei_scans(ablage)
    monkeypatch.setattr(lp, "frage", Modell())
    with monkeypatch.context() as m:
        m.setattr(aa, "soll_abweichungen", lambda _g, _w: 1)
        assert durchlauf(ablage, "--ordner", VERS) == 1                  # Halt in Stufe 3
    aus = capsys.readouterr().out
    assert "Halt: " in aus and len(re.findall(r"^Sicherung: neu=\d+ unveraendert=\d+ fehler=0$", aus, re.M)) == 1
    manifest = Path(asi.SICHERUNG_ARBEITSDATEN) / asi.MANIFEST
    zeilen = manifest.read_text("ascii").splitlines()
    assert any(f"ablage/{ablage.bereich.name}/ereignisse/" in z for z in zeilen)
    assert durchlauf(ablage, "--ordner", VERS) == 0
    aus = capsys.readouterr().out
    (zeile,) = re.findall(r"^Sicherung: neu=(\d+) unveraendert=(\d+) fehler=0$", aus, re.M)
    assert int(zeile[0]) > 0 and int(zeile[1]) > 0                    # inkrementell: Altes bleibt unveraendert
    nur_zahlen(aus)

    def kaputt(*_a, **_k):
        raise OSError("eingeschleust")

    monkeypatch.setattr(asi, "sichere_arbeitsdaten", kaputt)
    assert durchlauf(ablage, "--ordner", VERS) == 4                    # Fehler der Sicherung: Exit nicht unter 4
    assert "Sicherung: fehler=1" in capsys.readouterr().out


# --- 03-05m Nachtrag: Lauf-ID am Bildschirm, `zurueck --lauf` mit genau dieser ID --------------------------------

def _dateibaum(o: Ort) -> dict[str, bytes | None]:
    """Jeder Ordner und jede Datei mit Inhalt unter der Wurzel."""
    return {p.relative_to(o.wurzel).as_posix(): p.read_bytes() if p.is_file() else None for p in o.wurzel.rglob("*")}


def _angezeigte_id(o: Ort, aus: str) -> str:
    (kennung,) = ID_ZEILE.findall(aus)
    assert [e["id"] for e in ereignisse(o, "durchlauf")] == [kennung]
    return kennung


def test_lauf_id_angezeigt_und_zurueck_lauf_stellt_alles_her(ablage, monkeypatch, capsys):
    drei_scans(ablage)
    (ablage.wurzel / VERS / "_unsicher").mkdir()                 # leer, ohne Dokument: nur `--lauf` legt ihn an
    vorher = _dateibaum(ablage)
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--ordner", VERS) == 0
    aus = capsys.readouterr().out
    kennung = _angezeigte_id(ablage, aus)
    assert _dateibaum(ablage) != vorher
    nur_zahlen(aus)
    assert ablage.main("zurueck", str(ablage.wurzel), "--lauf", kennung) == 0, capsys.readouterr().out
    nachher = _dateibaum(ablage)
    # Jede Datei und jeder fruehere Ordner ist wieder da (auch `_unsicher`); uebrig bleiben darf nur, was der Lauf als
    # Zielordner neu angelegt hat, und das leer (`--lauf` raeumt diese Ordner nicht weg).
    assert {k: v for k, v in nachher.items() if k in vorher} == vorher
    assert {nachher[k] for k in set(nachher) - set(vorher)} <= {None}


@pytest.mark.parametrize(("fehler", "rc"), [(KeyboardInterrupt(), 130), (adl.Laufehler("erfunden"), 1)],
                         ids=["abbruch", "halt"])
def test_lauf_id_auch_bei_abbruch_und_halt(ablage, monkeypatch, capsys, fehler, rc):
    """Der Lauf haelt in Stufe 4, nach der protokollierten Bewegung von Stufe 3: die ID steht trotzdem da, und
    `--lauf` nimmt sie zurueck. (Nicht gedeckt: ein Halt zwischen Bewegung und `kette`-Ereignis derselben Stufe.)"""
    drei_scans(ablage)
    vorher = _dateibaum(ablage)
    monkeypatch.setattr(lp, "frage", Modell())

    def haelt(*_a, **_k):
        raise fehler

    with monkeypatch.context() as m:
        m.setitem(adl.STUFE, "felder", haelt)
        assert durchlauf(ablage, "--ordner", VERS) == rc
    aus = capsys.readouterr().out
    kennung = _angezeigte_id(ablage, aus)
    assert _dateibaum(ablage) != vorher
    assert ablage.main("zurueck", str(ablage.wurzel), "--lauf", kennung) == 0, capsys.readouterr().out
    assert _dateibaum(ablage) == vorher


def test_lauf_id_beim_fortsetzen_dieselbe(ablage, monkeypatch, capsys):
    drei_scans(ablage)
    monkeypatch.setattr(lp, "frage", Modell())
    with monkeypatch.context() as m:
        m.setitem(adl.STUFE, "felder", lambda *_a: (_ for _ in ()).throw(KeyboardInterrupt()))
        assert durchlauf(ablage, "--ordner", VERS) == 130
    erste = _angezeigte_id(ablage, capsys.readouterr().out)
    assert durchlauf(ablage, "--ordner", VERS) == 0
    assert _angezeigte_id(ablage, capsys.readouterr().out) == erste


def test_ohne_lauf_keine_id(ablage, capsys):
    assert durchlauf(ablage, "--ordner", "gibt_es_nicht") == 2
    assert "id=" not in capsys.readouterr().out


# --- 03-05s: Datumskandidaten als Ereignis --------------------------------------------------------------------------

def _ein_scan(o: Ort, zusatz: str) -> str:
    pdf(o.wurzel / VERS / "scan_0001.pdf", textseite(["Seeblick", "Police", "erfunden"]))
    sha = aufbereitet(o, f"{VERS}/scan_0001.pdf", "Seeblick")
    datei = o.bereich / "text" / f"{sha}.txt"
    datei.chmod(0o600)
    datei.write_text(f"{zusatz}\n{text_fuer('Seeblick')}", encoding="utf-8")
    return sha


def _kandidaten_ereignis(o: Ort, zusatz: str, antworten: dict | None = None) -> dict:
    sha = _ein_scan(o, zusatz)
    import lokal_probe as lp_

    modell = Modell(antworten)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(lp_, "frage", modell)
        assert durchlauf(o, "--ordner", VERS, "--sicherung", str(o.sichere())) in (0, 4)
    [e] = [x["daten"] for x in ereignisse(o, "datumskandidaten")]
    assert e["sha256"] == sha and e["dokument"] == dokument_an_sha(o, sha)
    assert modell.felder <= 2                                 # keine weitere Modellfrage
    text = json.dumps(e)
    assert "Seeblick" not in text and "Rechnungsdatum" not in text and "Versicherung" not in text
    return e


def dokument_an_sha(o: Ort, sha: str) -> str:
    sicht = ae.Sicht(ae.lies(o.bereich)[0])
    return next(sicht.dokument(x["exemplar"]) for x in sicht.aktuelle() if x["sha256"] == sha)


def test_ereignis_datumskandidaten_weg_regel(ablage):
    e = _kandidaten_ereignis(ablage, "Rechnungsdatum 05.02.2024")
    assert (e["weg"], e["regel"], e["modell"], e["zweiter_blick"], e["gewaehlt"]) == (
        "regel", "20240205", "20240131", "", "20240205")
    [k] = [k for k in e["kandidaten"] if k["gewaehlt"]]
    assert (k["wert"], k["rang"], k["seite"], k["zeile"], k["lesung"]) == ("20240205", 1, 1, 0, "gelesen")
    assert k["leser"] == "vision" and k["gestuetzt_von"] == ["vision"]


def test_ereignis_datumskandidaten_weg_modell(ablage):
    e = _kandidaten_ereignis(ablage, "Ohne Beschriftung")
    assert (e["weg"], e["regel"], e["modell"], e["gewaehlt"]) == ("modell", "", "20240131", "20240131")
    assert e["kandidaten"] == []


def test_ereignis_datumskandidaten_weg_zweiter_blick(ablage):
    antworten = {**ANTWORTEN, "Seeblick": {"felder": felder(SEEBLICK, "Hausrat"),
                                           "pruefung": {**JA, "datum": "nein", "datum_besser": "2024-02-12"}}}
    e = _kandidaten_ereignis(ablage, "Am 12.02.2024 erhalten", antworten)
    assert (e["weg"], e["modell"], e["zweiter_blick"], e["gewaehlt"]) == (
        "zweiter_blick", "20240131", "20240212", "20240212")
    assert [(k["wert"], k["rang"]) for k in e["kandidaten"]] == [("20240212", "frei")]


def test_kein_ereignis_fuer_nutzer():
    for herkunft in ("nutzer", "phase02"):
        assert ab.datumskandidaten_daten(ae.Sicht(), Path("."), "d" * 32, "a" * 64, None,
                                         {"felder": {"datum": "20240131"}, "datum_kandidaten": []},
                                         herkunft) is None
    assert ab.datumskandidaten_daten(ae.Sicht(), Path("."), "d" * 32, "a" * 64, None,
                                     {"felder": {"datum": "20240131"}}, "werkzeug") is None


def _roh(bereich: Path, sha: str, leser: str, text: str, **mehr) -> dict:
    import lokal_leser as ll

    lesung = ll.Lesung(leser, "erfunden", 170, "", 0, 100, 100,
                       tuple(ll.Zeile(z, (0, 0, 1, 1), 1.0, ()) for z in text.splitlines()), "zeile")
    return {"id": f"r-{leser}-{sha[:4]}", "ns": 1, "art": "rohlesung",
            "daten": ll.lege_ab(bereich, sha, 1, lesung, "aufbereiten", True, melden=False) | mehr}


def test_gestuetzt_von_beiden_lesern(tmp_path):
    import lokal_datum as ld

    alt, neu = "a" * 64, "b" * 64
    basis = [{"id": "x1", "ns": 1, "art": "exemplar_neu", "daten": {"exemplar": "e1", "sha256": alt, "pfad": "a.pdf"}}]
    text = "Rechnungsdatum 05.02.2024"
    # 1. Datum in Vision- und Tesseract-Rohlesung derselben Bytes
    sicht = ae.Sicht(basis + [_roh(tmp_path, alt, "vision", text), _roh(tmp_path, alt, "tesseract", text)])
    kandidaten = [k.als_daten() for k in ld.datum_kandidaten([text])]
    stuetze = ab.gestuetzt_von(sicht, tmp_path, "e1", kandidaten, {1: "vision"})
    assert stuetze == {"20240205": ["tesseract", "vision"]}
    # 2. Vision beim Aufbereiten des Originals, Tesseract-Textschicht der uebernommenen Fassung (anderer sha)
    zweite = basis + [
        {"id": "x2", "ns": 2, "art": "exemplar_neu", "daten": {"exemplar": "e2", "sha256": neu, "pfad": "a.pdf"}},
        {"id": "x3", "ns": 3, "art": "beziehung", "daten": {"art": "verbessert", "alt": {"exemplar": "e1"},
                                                           "neu": {"exemplar": "e2"}}},
        _roh(tmp_path, alt, "vision", text)]
    sicht = ae.Sicht(zweite)
    kandidaten = [k.als_daten() for k in ld.datum_kandidaten([("Ohne", text)])]   # Datum nur im PDF-Text
    assert ab.gestuetzt_von(sicht, tmp_path, "e1", kandidaten, {1: "vision"}) == {"20240205": ["tesseract", "vision"]}
    # nur eine Lesung: ein Leser
    sicht = ae.Sicht(basis + [_roh(tmp_path, alt, "vision", text)])
    kandidaten = [k.als_daten() for k in ld.datum_kandidaten([text])]
    assert ab.gestuetzt_von(sicht, tmp_path, "e1", kandidaten, {1: "vision"}) == {"20240205": ["vision"]}


# --- 03-05v Task 1: Revision der Stufe entscheidung ohne Jahresgrundlage ----------------------------------------------

def test_revision_logik_4(ablage, monkeypatch, capsys):
    """`LOGIK_ORT = 4` (keine Jahresordner): ein mit `logik=3` entschiedenes Dokument wird neu entschieden, ohne
    Felder neu zu holen; `jahr_grundlage` ist aus der Revision entfallen. Seit 03-05x gilt dasselbe fuer `logik=4`
    nach `LOGIK_ORT = 5` (Zeitraum und Datum im Namen, Datumsregeln nach Testset)."""
    import inspect

    import ablage_durchlauf as adl
    import ablage_entscheidung as en

    assert en.LOGIK_ORT == 8                     # 03-05h: 7; Duplikate beste Fassung (2026-12-01): 8
    assert not hasattr(adl._Lauf, "jahr_grundlage") and "jahr_grundlage" not in inspect.getsource(adl.revision)
    pdf(ablage.wurzel / VERS / "scan_0001.pdf", textseite(["Seeblick", "Police", "erfunden"]))
    aufbereitet(ablage, f"{VERS}/scan_0001.pdf", "Seeblick")
    modell = Modell()
    monkeypatch.setattr(lp, "frage", modell)
    monkeypatch.setattr(en, "LOGIK_ORT", 4)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    aufrufe = modell.felder
    monkeypatch.setattr(en, "LOGIK_ORT", 5)
    assert durchlauf(ablage, "--referenz", VERS) == 0
    zweiter = ereignisse(ablage, "durchlauf")[-1]
    ergebnis = {s: k["ergebnis"] for (_d, s), k in kette_von(ablage, zweiter["id"]).items()}
    assert ergebnis["felder"] == "nicht_noetig" and ergebnis["entscheidung"] == "erledigt"
    assert modell.felder == aufrufe
    nur_zahlen(capsys.readouterr().out)


# --- 03-05h Task 3: Wiederholungsregel der Nacharbeit (A-4) --------------------------------------------------------

def _ohne_modell(tmp_path, monkeypatch) -> tuple[Ort, Modell, str]:
    """Ein Scan, fuer den das Modell keinen Ordner waehlt: Nacharbeit `ohne_modell` (erster Versuch)."""
    o = ablage_mit(tmp_path, monkeypatch, zuordnung_text=STRUKTUR)
    pdf(o.wurzel / VERS / "scan_0004.pdf", textseite(["Talwind", "Police", "erfunden"]))
    aufbereitet(o, f"{VERS}/scan_0004.pdf", "Talwind")
    modell = Modell({"Talwind": {"felder": felder(TALWIND, "Moebel")}})
    monkeypatch.setattr(lp, "frage", modell)
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 0
    return o, modell, dokument_an(o, f"98_Unklar/ohne_modell/{TALWIND_NAME}")


def _andere_struktur(o: Ort, nr: int) -> None:
    """Eine Aenderung, die die Revision des Dokuments aendert (die Auswahl fuer das Modell), aber nichts entscheidet."""
    zuordnung(o, f"struktur: [{VERS}, {WOHNEN}, 0{nr}_Zusatz-{GEHEIM}]\n")


def _entscheidung_von(o: Ort, dokument: str) -> dict:
    return ae.Sicht(ae.lies(o.bereich)[0]).kette(dokument)["entscheidung"]


def test_nacharbeit_ohne_aenderung_ruht(tmp_path, monkeypatch, capsys):
    o, modell, dok = _ohne_modell(tmp_path, monkeypatch)
    assert _entscheidung_von(o, dok)["versuche"] == 1 and modell.ordner == 1
    assert durchlauf(o, "--referenz", VERS) == 0
    k = _entscheidung_von(o, dok)
    assert (k["ergebnis"], k["grund"], k["versuche"], modell.ordner) == ("nacharbeit:ohne_modell", "ruht", 1, 1)


def test_drei_versuche_dann_dauerhaft(tmp_path, monkeypatch, capsys):
    o, modell, dok = _ohne_modell(tmp_path, monkeypatch)
    for nr, erwartet in ((1, "nacharbeit:ohne_modell"), (2, "nacharbeit_dauerhaft:ohne_modell")):
        _andere_struktur(o, nr)
        assert durchlauf(o, "--referenz", VERS) == 0
        k = _entscheidung_von(o, dok)
        assert (k["ergebnis"], k["versuche"]) == (erwartet, nr + 1)
    assert modell.ordner == 3
    _andere_struktur(o, 3)                                     # vierter Durchlauf trotz neuer Revision
    assert durchlauf(o, "--referenz", VERS) == 0
    k = _entscheidung_von(o, dok)
    assert (k["ergebnis"], k["grund"], k["versuche"]) == ("nacharbeit_dauerhaft:ohne_modell", "ruht", 3)
    assert modell.ordner == 3
    sicht = ae.Sicht(ae.lies(o.bereich)[0])
    assert sicht.status(dok) == ("nacharbeit_dauerhaft", "ohne_modell") and sicht.versuche(dok) == 3
    nur_zahlen(capsys.readouterr().out)


def test_anderer_grund_zaehlt_von_vorn(tmp_path, monkeypatch, capsys):
    o, modell, dok = _ohne_modell(tmp_path, monkeypatch)
    zuordnung(o, STRUKTUR + f"regeln:\n  - {{absender: Talwind, match: any, art: \"*\", ordner: {VERS}}}\n"
              f"  - {{absender: Talwind, match: any, art: \"*\", ordner: {WOHNEN}}}\n")
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 0
    k = _entscheidung_von(o, dok)
    assert (k["ergebnis"], k["versuche"]) == ("nacharbeit:widerspruch", 1)


def test_entscheidbar_nach_aenderung(tmp_path, monkeypatch, capsys):
    o, modell, dok = _ohne_modell(tmp_path, monkeypatch)
    modell.antworten["Talwind"]["ordner"] = WOHNEN
    _andere_struktur(o, 1)
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 0
    k = _entscheidung_von(o, dok)
    assert k["ergebnis"] == "erledigt" and not k.get("versuche")
    assert ae.Sicht(ae.lies(o.bereich)[0]).versuche(dok) == 0
    assert (o.wurzel / WOHNEN / TALWIND_ORDNER / TALWIND_NAME).is_file()


def test_neu_einlesen_setzt_versuche_zurueck(tmp_path, monkeypatch, capsys):
    o, modell, dok = _ohne_modell(tmp_path, monkeypatch)
    for nr in (1, 2):
        _andere_struktur(o, nr)
        assert durchlauf(o, "--referenz", VERS) == 0
    assert _entscheidung_von(o, dok)["ergebnis"] == "nacharbeit_dauerhaft:ohne_modell"
    assert o.main("neu-einlesen", str(o.wurzel), "--ordner", "98_Unklar", "--sicherung", str(o.sichere())) == 0
    k = _entscheidung_von(o, dok)
    assert (k["ergebnis"], k["versuche"]) == ("zurueckgesetzt", 0)
    modell.antworten["Talwind"]["ordner"] = WOHNEN
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 0
    assert _entscheidung_von(o, dok)["ergebnis"] == "erledigt"


def test_zeile_nacharbeit_mit_dauerhaft(tmp_path, monkeypatch, capsys):
    o, _modell, dok = _ohne_modell(tmp_path, monkeypatch)
    assert "Nacharbeit: unsicher=0 nicht_erkannt=0 widerspruch=0 ohne_absender=0 ohne_modell=1 fehler=0 dauerhaft=0" \
        in capsys.readouterr().out
    for nr in (1, 2):
        _andere_struktur(o, nr)
        assert durchlauf(o, "--referenz", VERS) == 0
    aus = capsys.readouterr().out
    assert "ohne_modell=1 fehler=0 dauerhaft=1" in aus and "nacharbeit=1" in aus
    assert "Zähler-Lücke" not in aus
    nur_zahlen(aus)


# --- 03-05m Task 1: volle Kette mit Stufe 6 verbessern und einer Veroeffentlichung je Dokument ---------------------

ECHT_BEARBEITE = av.bearbeite              # vor jedem Ersetzen in `ablage_mit` festgehalten
WERKZEUGE = all(shutil.which(w) for w in ("ocrmypdf", "qpdf", "gs", "tesseract"))
ZUSATZ = b"\n% verbessert (Attrappe)\n"


class Bau:
    """Ersetzt `av.bearbeite`: liefert je Dokument eine bestehende, gepruefte Fassung (das Original mit einem
    angehaengten PDF-Kommentar) und merkt sich Pfad, Soll-Pfad und Angaben (Metadaten) jedes Aufrufs."""

    def __init__(self) -> None:
        self.aufrufe: list[dict] = []

    def __call__(self, x, wurzel, bau, mit_leerseiten, bauer=None, stand=None, seiten_ordner=None, ziel=None,
                 referenz=None):                                     # Plan B: Rohlesung je Seite
        self.aufrufe.append({"pfad": x["pfad"], "ziel": ziel, "angaben": dict(x.get("angaben") or {}),
                             "nur_metadaten": bool(x.get("nur_metadaten"))})
        if bau.exists():
            shutil.rmtree(bau)
        af.lege_arbeitsordner_an(bau)
        alt = bau / "alt.pdf"
        shutil.copyfile(wurzel / x["pfad"], alt)
        neu = bau / "neu.pdf"
        neu.write_bytes(alt.read_bytes() + ZUSATZ)
        protokoll = {"urteil_alt": "brauchbar", "urteil_neu": "sauber", "seiten_alt": 1, "seiten_neu": 1,
                     "groesse_neu": neu.stat().st_size, "lesung": "tesseract", "metadaten": True,
                     "pdfa": {"grund": None}}
        return {"grund": None, "protokoll": protokoll, "neu": neu, "sha_neu": um.inhalt_sha(neu, False), "alt": alt,
                "leerseiten": [], "drehung_offen": 0, "verworfen": [], "zaehler": Counter(), "rohe": [],
                "urteil_alt": "brauchbar", "groesse_alt": alt.stat().st_size, "klasse": "scan"}


@pytest.fixture
def mit_bau(monkeypatch) -> Bau:
    bau = Bau()
    monkeypatch.setattr(av, "bearbeite", bau)
    monkeypatch.setattr(av, "fehlende_werkzeuge", lambda: [], raising=False)
    monkeypatch.setattr(av, "werkzeugstand", lambda: {"modul": "attrappe", "codestand": "attrappe"})
    return bau


def gruppen_arten(o: Ort) -> list[str]:
    return [e["daten"]["art"] for e in ereignisse(o, "gruppe") if e["daten"]["ergebnis"] == "angewendet"]


def stufe_von(o: Ort, lauf_id: str, stufe: str) -> dict[str, dict]:
    return {d: k for (d, s), k in kette_von(o, lauf_id).items() if s == stufe}


def _seeblick(o: Ort) -> str:
    pdf(o.wurzel / VERS / "scan_0001.pdf", textseite(["Seeblick", "Police", "erfunden"]))
    return aufbereitet(o, f"{VERS}/scan_0001.pdf", "Seeblick")


def test_volle_kette_eine_gruppe_je_dokument(ablage, monkeypatch, mit_bau, capsys):
    """Ein Scan durch die volle Kette: entschieden, verbessert und in einer Gruppe `verbessern` veroeffentlicht
    (Original nach `99_Archiv/verbessert/<Soll-Pfad>`, neue Fassung an den Soll-Pfad, Original in `originale/`)."""
    sha = _seeblick(ablage)
    original = (ablage.wurzel / VERS / "scan_0001.pdf").read_bytes()
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    aus = capsys.readouterr().out
    soll = f"{VERS}/{SEEBLICK_ORDNER}/{SEEBLICK_NAME}"
    assert (ablage.wurzel / soll).read_bytes() == original + ZUSATZ
    assert (ablage.wurzel / "99_Archiv" / "verbessert" / soll).read_bytes() == original
    assert (ablage.bereich / "originale" / f"{sha}.pdf").read_bytes() == original
    assert not (ablage.wurzel / VERS / "scan_0001.pdf").exists()
    assert gruppen_arten(ablage) == ["verbessern"]                   # eine Gruppe, kein `ablegen` davor
    assert [a["ziel"] for a in mit_bau.aufrufe] == [soll]
    (lauf,) = ereignisse(ablage, "durchlauf")
    dok = dokument_an(ablage, soll)
    assert stufe_von(ablage, lauf["id"], "verbessern")[dok]["ergebnis"] == "erledigt"
    assert stufe_von(ablage, lauf["id"], "veroeffentlichen")[dok]["ergebnis"] == "erledigt"
    sicht = ae.Sicht(ae.lies(ablage.bereich)[0])
    assert len(sicht.versionen(dok)) == 2 and sicht.status(dok) == ("fertig", "")
    assert "Durchlauf: gesamt=1 fertig=1 " in aus
    assert any(z.startswith("Verbessern: dokumente=1 ersetzt=1 ") for z in aus.splitlines())
    nur_zahlen(aus)


def test_nacharbeit_wird_nicht_verbessert(ablage, monkeypatch, mit_bau, capsys):
    pdf(ablage.wurzel / VERS / "scan_0002.pdf", textseite(["Bergsicht", "Police", "erfunden"]))
    aufbereitet(ablage, f"{VERS}/scan_0002.pdf", "Bergsicht")
    original = (ablage.wurzel / VERS / "scan_0002.pdf").read_bytes()
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert (ablage.wurzel / "98_Unklar" / "unsicher" / BERGSICHT_NAME).read_bytes() == original
    assert mit_bau.aufrufe == [] and gruppen_arten(ablage) == ["ablegen"]
    (lauf,) = ereignisse(ablage, "durchlauf")
    (k,) = stufe_von(ablage, lauf["id"], "verbessern").values()
    assert (k["ergebnis"], k["grund"]) == ("nicht_noetig", "nacharbeit")
    nur_zahlen(capsys.readouterr().out)


@pytest.mark.skipif(not WERKZEUGE, reason="ocrmypdf, qpdf, gs oder tesseract fehlt")
def test_digital_nie_neu_gebaut(ablage, monkeypatch, capsys):
    """N-2: ein digitales PDF wird nie neu gerastert und bekommt keine neue Textschicht; mit Feldern hoechstens
    `nur_metadaten` (wie `av.auswahl` seit 05r), ohne Felder bleibt es (Grund `digital`, nur `ablegen`)."""
    from pypdf import PdfReader

    monkeypatch.setattr(av, "bearbeite", ECHT_BEARBEITE)

    def nie(*_argumente, **_benannt):
        raise AssertionError("digitales PDF neu gebaut")

    monkeypatch.setattr(av, "baue", nie)
    monkeypatch.setattr(av, "begradige", nie)
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(ablage.wurzel / VERS / "scan_0001.pdf"))
    for i, zeile in enumerate(("Seeblick Versicherung", "Police erfunden", "Freundliche Gruesse")):
        c.drawString(72, 760 - i * 20, zeile)                # echter Text: ein digitales PDF, kein Scan
    c.showPage()
    c.save()
    aufbereitet(ablage, f"{VERS}/scan_0001.pdf", "Seeblick")
    seiten_vorher = [s.extract_text() for s in PdfReader(str(ablage.wurzel / VERS / "scan_0001.pdf")).pages]
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    soll = ablage.wurzel / VERS / SEEBLICK_ORDNER / SEEBLICK_NAME
    assert [s.extract_text() for s in PdfReader(str(soll)).pages] == seiten_vorher
    (lauf,) = ereignisse(ablage, "durchlauf")
    (k,) = stufe_von(ablage, lauf["id"], "verbessern").values()
    assert k["ergebnis"] == "nicht_noetig" or k.get("nur_metadaten") is True
    # ohne Felder (keine Angaben): Grund `digital`, keine Fassung
    bau = ablage.bereich / "verbessern" / "test-digital"
    sicht = ae.Sicht(ae.lies(ablage.bereich)[0])
    x = sicht.an(str(soll.relative_to(ablage.wurzel)))
    assert ECHT_BEARBEITE({**x, "angaben": {}}, ablage.wurzel, bau, False)["grund"] == "digital"
    nur_zahlen(capsys.readouterr().out)


def test_ohne_verbessern(ablage, monkeypatch, mit_bau, capsys):
    _seeblick(ablage)
    original = (ablage.wurzel / VERS / "scan_0001.pdf").read_bytes()
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere()), "--ohne-verbessern") == 0
    assert (ablage.wurzel / VERS / SEEBLICK_ORDNER / SEEBLICK_NAME).read_bytes() == original
    assert mit_bau.aufrufe == [] and gruppen_arten(ablage) == ["ablegen"]
    assert not [e for e in ereignisse(ablage, "kette") if e["daten"]["stufe"] == "verbessern"]
    nur_zahlen(capsys.readouterr().out)


def test_zweiter_lauf_verbessert_nicht_erneut(ablage, monkeypatch, mit_bau, capsys):
    _seeblick(ablage)
    modell = Modell()
    monkeypatch.setattr(lp, "frage", modell)
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    aufrufe, vorher = (modell.felder, modell.ordner, len(mit_bau.aufrufe)), vorschlaege(ablage)
    soll = ablage.wurzel / VERS / SEEBLICK_ORDNER / SEEBLICK_NAME
    inhalt = soll.read_bytes()
    assert durchlauf(ablage, "--referenz", VERS) == 0
    assert (modell.felder, modell.ordner, len(mit_bau.aufrufe)) == aufrufe and vorschlaege(ablage) == vorher
    assert soll.read_bytes() == inhalt and gruppen_arten(ablage) == ["verbessern"]
    zweiter = ereignisse(ablage, "durchlauf")[-1]
    assert {k["ergebnis"] for k in kette_von(ablage, zweiter["id"]).values()} == {"nicht_noetig"}
    nur_zahlen(capsys.readouterr().out)


def test_logik_verbessern_prueft_neu(ablage, monkeypatch, mit_bau, capsys):
    """F-0: eine hoehere `LOGIK_VERBESSERN` prueft die Dokumente erneut; ein schon verbessertes Dokument ohne Nutzen
    einer neuen Fassung (Metadaten aktuell) bleibt `nicht_noetig`, Nutzer-Bestaetigungen bleiben."""
    import ablage_referenz as are

    _seeblick(ablage)
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    soll = f"{VERS}/{SEEBLICK_ORDNER}/{SEEBLICK_NAME}"
    _bestaetige(ablage, soll)
    dok = dokument_an(ablage, soll)
    monkeypatch.setattr(av, "LOGIK_VERBESSERN", av.LOGIK_VERBESSERN + 1)
    monkeypatch.setattr(av, "metadaten_aktuell", lambda pdf, soll_: True)
    assert durchlauf(ablage, "--referenz", VERS) == 0
    zweiter = ereignisse(ablage, "durchlauf")[-1]
    k = stufe_von(ablage, zweiter["id"], "verbessern")[dok]
    assert (k["ergebnis"], k["grund"]) == ("nicht_noetig", "schon_verbessert")
    assert len(mit_bau.aufrufe) == 1 and gruppen_arten(ablage) == ["verbessern"]
    sicht = ae.Sicht(ae.lies(ablage.bereich)[0])
    assert set(are.gueltige_bestaetigungen(dok, sicht)) >= {"name", "ort"}
    nur_zahlen(capsys.readouterr().out)


def test_metadaten_aus_soll_name(ablage, monkeypatch, mit_bau, capsys):
    """N-2: Titel, Autor und Stichwoerter (mit «Steuerjahr JJJJ» aus der Markierung 05g) kommen aus dem Soll-Namen
    und den Feldern dieses Laufs, nicht aus dem alten Namen `scan_0001`."""
    pdf(ablage.wurzel / VERS / "scan_0001.pdf", textseite(["Seeblick", "Zinsausweis", "erfunden"]))
    aufbereitet(ablage, f"{VERS}/scan_0001.pdf", "Seeblick")
    monkeypatch.setattr(lp, "frage", Modell({"Seeblick": {"felder": felder(SEEBLICK, "Konto", art="Zinsausweis")}}))
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    (aufruf,) = mit_bau.aufrufe
    (ziel,) = [p for p in (ablage.wurzel / VERS).rglob("*.pdf")]
    assert aufruf["ziel"] == str(ziel.relative_to(ablage.wurzel))
    angaben = aufruf["angaben"]
    assert angaben["titel"] == ziel.stem and angaben["autor"] == SEEBLICK
    assert "Steuerjahr 2023" in angaben["stichwoerter"]
    assert all("scan_0001" not in wert for wert in angaben.values())
    assert not aufruf["nur_metadaten"]
    nur_zahlen(capsys.readouterr().out)


def test_verbessern_behaelt_nutzer_bestaetigung(ablage, monkeypatch, mit_bau, capsys):
    """N-3: ein vom Nutzer korrigiertes Dokument wird verbessert; `referenz` zaehlt es danach weiter als korrigiert."""
    import ablage_referenz as are

    _seeblick(ablage)
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere()), "--ohne-verbessern") == 0
    soll = f"{VERS}/{SEEBLICK_ORDNER}/{SEEBLICK_NAME}"
    dok = dokument_an(ablage, soll)
    sicht = ae.Sicht(ae.lies(ablage.bereich)[0])
    x = sicht.an(soll)
    with ae.Schreiber(ablage.bereich, ablage.bereich.name, "test") as s:
        for feld, wert in (("name", SEEBLICK_NAME), ("ort", f"{VERS}/{SEEBLICK_ORDNER}")):
            s.schreibe("bestaetigung", {"dokument": dok, "exemplar": x["exemplar"], "feld": feld, "wert": wert,
                                        "wie": "nutzer", "korrektur": True, "ereignis": None})
    assert are.zustand(dok, ae.Sicht(ae.lies(ablage.bereich)[0])) == "korrigiert"
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert [a["ziel"] for a in mit_bau.aufrufe] == [soll] and gruppen_arten(ablage) == ["ablegen", "verbessern"]
    sicht = ae.Sicht(ae.lies(ablage.bereich)[0])
    assert len(sicht.versionen(dok)) == 2
    assert are.zustand(dok, sicht) == "korrigiert"
    nur_zahlen(capsys.readouterr().out)


def test_attrappe_38_lauf2_volle_kette(attrappe, monkeypatch, mit_bau, capsys):
    """Lauf 1 ohne Verbessern (wie Referenzlauf 1), Lauf 2 mit voller Kette ueber `--referenz`: wieder 38 in genau
    einem Zaehler; Nacharbeit wird nicht verbessert, ein vom Nutzer bestaetigtes Dokument (Etikett) schon."""
    o, modell = attrappe
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere()), "--ohne-verbessern") == 4
    assert _zeilen(capsys.readouterr().out) == ERWARTET_38 and mit_bau.aufrufe == []
    bestaetigt = f"{VERS}/{SEEBLICK_ORDNER}/Seeblick-{GEHEIM}-AG-Police-Vertrag-Merkwort01X-20240102.pdf"
    _bestaetige(o, bestaetigt)
    aufrufe = (modell.felder, modell.ordner)
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 4
    aus = capsys.readouterr().out
    assert _zeilen(aus) == ERWARTET_38
    assert (modell.felder, modell.ordner) == aufrufe
    pfade = [a["pfad"] for a in mit_bau.aufrufe]
    assert len(pfade) == 26 and bestaetigt in pfade
    assert not any(p.startswith("98_Unklar/") for p in pfade)
    assert gruppen_arten(o).count("verbessern") == 26
    nur_zahlen(aus)


def test_duplikate_inhalt_unveraendert_in_kette():
    """05o bleibt: die Stufe `duplikate_inhalt` steht nach den Feldern und vor der Entscheidung, ohne Schalter."""
    import ablage_durchlauf as adl

    kette = adl.STUFEN_KETTE
    assert kette.index("felder") < kette.index("duplikate_inhalt") < kette.index("entscheidung")
    assert adl.STUFE["duplikate_inhalt"] is adl._duplikate_inhalt


# --- 03-05m Task 1b: Felder mit der Logik aus 05x/05x-P neu rechnen (F-4, LOGIK_FELDER + 1) ------------------------

LOGIK_FELDER_NACH_05H = 1                  # Wert nach der Abnahme von 05h (seit 05e unveraendert)
POLICE_TEXT = ("Seeblick Versicherung AG\nMusterwil, 31. Januar 2024\nIhre Police Hausrat\n"
               "Versicherungsbeginn: 01.01.2013\nSehr geehrte Damen und Herren, wir senden Ihnen die Police.\n") * 2


def _vor_f4(o: Ort, monkeypatch, modell: Modell, *argv: str) -> None:
    """Lauf mit dem Stand nach 05h: `LOGIK_FELDER` wie vorher, Police ohne Jahr ab (05x-P noch nicht in den Feldern)."""
    import lokal_probe as probe_modul

    with monkeypatch.context() as m:
        m.setattr(ab, "LOGIK_FELDER", LOGIK_FELDER_NACH_05H)
        m.setattr(probe_modul, "KLASSEN_JAHR_AB", ())
        m.setattr(lp, "frage", modell)
        assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere()), *argv) == 0


def test_logik_felder_genau_eins_hoeher():
    assert ab.LOGIK_FELDER == LOGIK_FELDER_NACH_05H + 1


def test_logik_felder_rechnet_neu(ablage, monkeypatch, capsys):
    """F-4: mit der neuen Logikversion fragt die Stufe felder das (ersetzte) Modell neu, die Entscheidung folgt;
    eine erfundene Police mit Versicherungsbeginn 2013 bekommt das Jahr ab in die Felder und in den vorgeschlagenen
    Namen; seit der Freigabe der Hauptsitzung (2026-12-01) nimmt `ab.vorschlag` fuer ein vom Werkzeug benanntes
    Dokument den Namen des neueren felder-Ereignisses, so kommt das Jahr ab auch auf die Platte."""
    pdf(ablage.wurzel / VERS / "scan_0001.pdf", textseite(["Seeblick", "Police", "erfunden"]))
    aufbereitet(ablage, f"{VERS}/scan_0001.pdf", "Seeblick", text=POLICE_TEXT)
    modell = Modell()
    _vor_f4(ablage, monkeypatch, modell)
    assert (ablage.wurzel / VERS / SEEBLICK_ORDNER / SEEBLICK_NAME).is_file()
    aufrufe = modell.felder
    monkeypatch.setattr(lp, "frage", modell)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert modell.felder > aufrufe
    neu = ereignisse(ablage, "felder")[-1]["daten"]
    assert neu["felder"]["zeitraum"] == "2013"
    (pfad,) = (ablage.wurzel / VERS).rglob("*.pdf")
    assert pfad.name == neu["name"]
    assert "-Police-" in pfad.name and "-2013-" in pfad.name and pfad.name.endswith("-20240131.pdf")
    zweiter = ereignisse(ablage, "durchlauf")[-1]
    ergebnis = {s: k["ergebnis"] for (_d, s), k in kette_von(ablage, zweiter["id"]).items()}
    assert ergebnis["felder"] == "erledigt" and ergebnis["entscheidung"] == "erledigt"
    aufrufe = modell.felder                                         # dritter Lauf: nichts neu gefragt
    assert durchlauf(ablage, "--referenz", VERS) == 0
    assert modell.felder == aufrufe
    nur_zahlen(capsys.readouterr().out)


def test_logik_felder_schuetzt_nutzer(ablage, monkeypatch, capsys):
    """T-03-95: ein vom Nutzer korrigiertes Dokument behaelt Name und Ort, auch wenn das Modell andere Felder liefert."""
    import ablage_referenz as are

    _seeblick(ablage)
    _vor_f4(ablage, monkeypatch, Modell())
    soll = f"{VERS}/{SEEBLICK_ORDNER}/{SEEBLICK_NAME}"
    dok = dokument_an(ablage, soll)
    x = ae.Sicht(ae.lies(ablage.bereich)[0]).an(soll)
    with ae.Schreiber(ablage.bereich, ablage.bereich.name, "test") as s:
        for feld, wert in (("name", SEEBLICK_NAME), ("ort", f"{VERS}/{SEEBLICK_ORDNER}")):
            s.schreibe("bestaetigung", {"dokument": dok, "exemplar": x["exemplar"], "feld": feld, "wert": wert,
                                        "wie": "nutzer", "korrektur": True, "ereignis": None})
    anders = Modell({"Seeblick": {"felder": felder(SEEBLICK, "Moebel und Glas", "2023-05-02")}})
    monkeypatch.setattr(lp, "frage", anders)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert anders.felder >= 1                                      # neu gefragt …
    assert (ablage.wurzel / soll).is_file()                          # … Name und Ort bleiben
    assert sorted(str(p.relative_to(ablage.wurzel)) for p in ablage.wurzel.rglob("*.pdf")) == [soll]
    assert are.zustand(dok, ae.Sicht(ae.lies(ablage.bereich)[0])) == "korrigiert"
    nur_zahlen(capsys.readouterr().out)


def test_logik_felder_probe_unveraendert(ablage, monkeypatch, capsys):
    """Ein Feld, das der Nutzer in `pruefen-ui` aktiv geaendert hat (Absender), zaehlt nach der Neuberechnung in
    `korrekturen --probe` gleich wie vorher, auch wenn das Modell den Absender anders schreibt.

    Die Attrappe antwortet auch auf den zweiten Blick (Merkwort in Grossbuchstaben, wie der Absender im Prueftext):
    ohne Antwort waere das Dokument `unsicher` (`zweiter_blick_fehlt`) und laege in der Probe in der Nacharbeit; das
    war eine Eigenheit der Testdaten, kein Verlust durch F-4 (SUMMARY 05m-1)."""
    import ablage_anwenden as aa

    _seeblick(ablage)
    _vor_f4(ablage, monkeypatch, Modell())
    alt = f"{VERS}/{SEEBLICK_ORDNER}/{SEEBLICK_NAME}"
    kurz = f"Seeblick-{GEHEIM}"
    neu = f"{VERS}/{kurz}/{kurz}-Police-Hausrat-20240131.pdf"
    sicht = ae.Sicht(ae.lies(ablage.bereich)[0])
    x = sicht.an(alt)
    gruppe = {"id": os.urandom(16).hex(), "art": "umbenennen",
              "schritte": [{"op": "verschiebe", "exemplar": x["exemplar"], "alt": alt, "neu": neu,
                            "sha256": x["sha256"], "groesse": x["groesse"], "grund": "pruefen",
                            "zusatz": {"herkunft": "nutzer", "quelle": ae.PRUEF_UI}}],
              "soll": [{"pfad": neu, "sha256": x["sha256"]}], "nicht_mehr": [{"pfad": alt}]}
    stand = [e["id"] for e in ereignisse(ablage, "inventarstand")]
    datei = aa.schreibe_vorschlag(ablage.bereich, {
        "schema": aa.SCHEMA_VORSCHLAG, "art": "pruefen", "wurzel": str(ablage.wurzel),
        "wurzel_id": ablage.bereich.name, "umfang": [VERS], "codestand": ae.codestand(), "modell": "",
        "erstellt_ns": 1, "inventar_ereignis": stand[-1], "kennzahl": None, "gruppen": [gruppe]})
    assert aa.exitcode(aa.anwenden(datei, ablage.basis, ablage.umzug)) == 0
    ab.lernen(ablage.wurzel, ablage.basis, ablage.umzug)
    capsys.readouterr()

    def probe() -> str:
        assert ablage.main("korrekturen", str(ablage.wurzel), "--probe") == 0
        (zeile,) = [z for z in capsys.readouterr().out.splitlines() if z.startswith("Probe: ")]
        return zeile

    vorher = probe()
    assert "felder_wie_nutzer=0 von=0" not in vorher
    antwort = {"felder": felder(SEEBLICK.upper(), "Hausrat")}
    anders = Modell({"Seeblick": antwort, "SEEBLICK": antwort})
    monkeypatch.setattr(lp, "frage", anders)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert anders.felder >= 1
    assert (ablage.wurzel / neu).is_file()
    assert ab.gespeichertes_ergebnis(ae.Sicht(ae.lies(ablage.bereich)[0]), dokument_an(ablage, neu),
                                     ae.Sicht(ae.lies(ablage.bereich)[0]).an(neu)["sha256"])[1] == "sicher"
    nachher = probe()
    werte = [dict(teil.split("=") for teil in z.split()[1:]) for z in (vorher, nachher)]
    assert werte[1]["felder_wie_nutzer"] == werte[1]["von"] == werte[0]["von"] == "2"     # 2 von 2, wie vorher
    assert int(werte[1]["kreuzpruefung"]) >= int(werte[0]["kreuzpruefung"])            # nie kleiner


def _pruefen_ui(o: Ort, alt: str, neu: str) -> None:
    """Nutzer-Korrektur wie aus `pruefen-ui`: eine Bewegung mit `quelle` pruefen-ui ueber `anwenden`."""
    import ablage_anwenden as aa

    x = ae.Sicht(ae.lies(o.bereich)[0]).an(alt)
    gruppe = {"id": os.urandom(16).hex(), "art": "umbenennen",
              "schritte": [{"op": "verschiebe", "exemplar": x["exemplar"], "alt": alt, "neu": neu,
                            "sha256": x["sha256"], "groesse": x["groesse"], "grund": "pruefen",
                            "zusatz": {"herkunft": "nutzer", "quelle": ae.PRUEF_UI}}],
              "soll": [{"pfad": neu, "sha256": x["sha256"]}], "nicht_mehr": [{"pfad": alt}]}
    stand = [e["id"] for e in ereignisse(o, "inventarstand")]
    datei = aa.schreibe_vorschlag(o.bereich, {
        "schema": aa.SCHEMA_VORSCHLAG, "art": "pruefen", "wurzel": str(o.wurzel), "wurzel_id": o.bereich.name,
        "umfang": sorted({alt.split("/")[0], neu.split("/")[0]}), "codestand": ae.codestand(), "modell": "",
        "erstellt_ns": 1, "inventar_ereignis": stand[-1], "kennzahl": None, "gruppen": [gruppe]})
    assert aa.exitcode(aa.anwenden(datei, o.basis, o.umzug)) == 0


def test_name_aus_feldern_alias_gewinnt(ablage, monkeypatch, capsys):
    """F-4 Name aus dem neuen felder-Ereignis: Nutzer-Alias (05n, aus seiner Korrektur an einem anderen Dokument
    derselben Firma) gilt trotzdem; der neue Name traegt die kanonische Schreibweise und das Jahr ab."""
    # B zuerst: nach der Korrektur steht Nutzer-Name mit «Merkwort01X» im Gedaechtnis jedes Auftrags
    antworten = {"Merkwort02X": {"felder": felder(SEEBLICK, "Hausrat Merkwort02X")},
                 "Merkwort01X": {"felder": felder(SEEBLICK, "Glas Merkwort01X", "2024-03-15")}}
    for nr, text in ((1, text_fuer("Merkwort01X")), (2, POLICE_TEXT + " Merkwort02X")):
        pdf(ablage.wurzel / VERS / f"scan_000{nr}.pdf", textseite([f"Merkwort0{nr}X", "Police"]))
        aufbereitet(ablage, f"{VERS}/scan_000{nr}.pdf", f"Merkwort0{nr}X", text=text)
    _vor_f4(ablage, monkeypatch, Modell(antworten))
    (a,) = [p for p in (ablage.wurzel / VERS).rglob("*Merkwort01X*.pdf")]
    kurz = "Seeblick-Kurz"
    _pruefen_ui(ablage, str(a.relative_to(ablage.wurzel)),
                f"{VERS}/{kurz}/{kurz}-Police-Glas-Merkwort01X-20240315.pdf")
    monkeypatch.setattr(lp, "frage", Modell(antworten))
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    (b,) = [p for p in (ablage.wurzel / VERS).rglob("*Merkwort02X*.pdf")]
    assert b.name.startswith(f"{kurz}-") and "-2013-" in b.name and "-AG-" not in b.name, b.name
    nur_zahlen(capsys.readouterr().out)


def test_regel_greift_nach_nutzer_schreibweise(ablage, monkeypatch, capsys):
    """Befund F-4 (Frage 2 der Hauptsitzung): nach Nutzer-Korrektur schreibt das Modell den Absender aller Dokumente
    der Firma neu; die alte Schreibweise der Regel in zuordnung.yaml («… AG») kommt in keinem Dokument mehr vor. Die
    Regel gilt trotzdem (ueber die gespeicherten Alias-Eintraege und die Absender-ID): kein Dokument faellt in die
    Nacharbeit `ohne_modell`."""
    # B zuerst: nach der Korrektur steht Nutzer-Name mit «Merkwort01X» im Gedaechtnis jedes Auftrags
    antworten = {"Merkwort02X": {"felder": felder(SEEBLICK, "Hausrat Merkwort02X")},
                 "Merkwort01X": {"felder": felder(SEEBLICK, "Glas Merkwort01X", "2024-03-15")}}
    for nr in (1, 2):
        pdf(ablage.wurzel / VERS / f"scan_000{nr}.pdf", textseite([f"Merkwort0{nr}X", "Police"]))
        aufbereitet(ablage, f"{VERS}/scan_000{nr}.pdf", f"Merkwort0{nr}X")
    _vor_f4(ablage, monkeypatch, Modell(antworten))
    (a,) = [p for p in (ablage.wurzel / VERS).rglob("*Merkwort01X*.pdf")]
    kurz = "Seeblick-Kurz"
    _pruefen_ui(ablage, str(a.relative_to(ablage.wurzel)),
                f"{VERS}/{kurz}/{kurz}-Police-Glas-Merkwort01X-20240315.pdf")
    kurz_felder = {k: {"felder": {**v["felder"], "absender": "Seeblick"}} for k, v in antworten.items()}
    monkeypatch.setattr(lp, "frage", Modell(kurz_felder))           # das Modell schreibt jetzt die Kurzform
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    aus = capsys.readouterr().out
    assert "nacharbeit=0" in aus and "ohne_modell=0" in aus, aus
    (b,) = [p for p in (ablage.wurzel / VERS).rglob("*Merkwort02X*.pdf")]
    assert b.parent == ablage.wurzel / VERS / kurz


def test_name_aus_feldern_nie_fuer_nutzer(ablage, monkeypatch, capsys):
    """Ein vom Nutzer im Finder umbenanntes Dokument (Herkunft nutzer) behaelt seinen Namen, auch wenn das neue
    felder-Ereignis einen anderen Namen vorschlaegt."""
    pdf(ablage.wurzel / VERS / "scan_0001.pdf", textseite(["Seeblick", "Police", "erfunden"]))
    aufbereitet(ablage, f"{VERS}/scan_0001.pdf", "Seeblick", text=POLICE_TEXT)
    _vor_f4(ablage, monkeypatch, Modell())
    ordner = ablage.wurzel / VERS / SEEBLICK_ORDNER
    eigen = f"Seeblick-{GEHEIM}-Hausrat-Eigen-20240131.pdf"
    os.rename(ordner / SEEBLICK_NAME, ordner / eigen)
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert sorted(p.name for p in (ablage.wurzel / VERS).rglob("*.pdf")) == [eigen]
    nur_zahlen(capsys.readouterr().out)


# --- 03-05m Diagnose Referenzlauf 3: Dauer je Stufe aus den Zeitstempeln der Stufenereignisse ----------------------

def test_stufen_dauer_aus_zeitstempeln():
    s = 1_000_000_000
    kette = {"a": {"felder": {"ns": 100 * s}, "entscheidung": {"ns": 103 * s}},
             "b": {"felder": {"ns": 160 * s}, "entscheidung": {"ns": 161 * s}}, "c": {}}
    beginn = 40 * s                                        # Ereignis `durchlauf`
    assert adl.stufen_dauer(kette, ["a", "b", "c"], "felder", beginn) == (120, 160 * s)
    assert adl.stufen_dauer(kette, ["a", "b", "c"], "entscheidung", 160 * s) == (1, 161 * s)
    assert adl.stufen_dauer(kette, ["a", "b", "c"], "verbessern", 161 * s) == (0, 161 * s)     # keine Ereignisse
    assert adl.stufen_dauer(kette, ["c"], "felder", beginn) == (0, beginn)
