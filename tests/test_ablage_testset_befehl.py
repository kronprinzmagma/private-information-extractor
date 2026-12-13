"""Befehl `testset auswahl` und `pruefen-ui --testset` (Plan 03-05u, Task 2) auf erfundenen Dateien in tmp."""

# ruff: noqa: F811, F401 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import json
import posixpath
import stat
from pathlib import Path

import pytest

import ablage_benennen as ab
import ablage_ereignisse as ae
import ablage_pruefen_ui as ui
import ablage_testset as ts
import ablage_verbessern as av
import lokal_aufbereiten as auf
import lokal_leser as ll
from tests.test_ablage_benennen_vorschlag import Ort
from tests.test_ablage_durchlauf import SEEBLICK_ORDNER, VERS, WOHNEN, Modell, ablage, ereignisse
from tests.test_ablage_pruefen_ui import auftrag, dateien, journale, karte, sicht, vorbereitet
from tests.test_lokal_aufbereiten import GEHEIM, pdf, textseite

ORTE = ("99_Archiv", "01_Steuern", "98_Unklar")


@pytest.fixture(autouse=True)
def _ohne_analyse(monkeypatch):
    """Die Vorpruefung (pikepdf im Unterprozess) ersetzt: jede erfundene Datei ist ein Scan mit einer Seite."""
    monkeypatch.setattr(av, "analysiere", lambda pdf_: {
        "verschluesselt": False, "signiert": False, "formular": False, "struktur": {},
        "seiten": [{"bild": 1.0, "sichtbar": False, "fremd": False, "bilder": 1, "jpeg_bilder": 0}]})


def _datei(o: Ort, rel: str, wort: str) -> None:
    (o.wurzel / rel).parent.mkdir(parents=True, exist_ok=True)
    pdf(o.wurzel / rel, textseite([wort, rel[-12:], "erfunden"]))


def _bestand(o: Ort) -> None:
    for thema in (VERS, WOHNEN):
        for i in range(3):
            _datei(o, f"{thema}/Talwind-{GEHEIM}/Talwind-{GEHEIM}-Police-2024010{i + 1}.pdf", f"{thema[:5]}{i}")
    _datei(o, f"01_Steuern/2024/Talwind-{GEHEIM}-Police-20240105.pdf", "Steuer")
    _datei(o, f"98_Unklar/unsicher/Talwind-{GEHEIM}-Police-20240106.pdf", "Unklar")
    _datei(o, f"99_Archiv/Talwind-{GEHEIM}-Police-20240107.pdf", "Archiv")


def _auswahl(o: Ort, *argv: str) -> int:
    return o.main("testset", "auswahl", str(o.wurzel), *argv)


def _menge(o: Ort) -> list[str]:
    return ts.menge(ae.lies(o.bereich)[0])[0]


def _pfade(o: Ort, dokumente: list[str]) -> list[str]:
    s = sicht(o)
    return [s.x[s.versionen(d)[-1]]["pfad"] for d in dokumente]


def _testset_pruefung(o: Ort) -> ui.Pruefung:
    p = ui.Pruefung(o.wurzel, o.basis, o.umzug, None, melde=lambda _z: None, testset=True)
    p.einlesen()
    return p


def test_auswahl_ohne_steuer(ablage, capsys):
    _bestand(ablage)
    vorher = dateien(ablage)
    assert _auswahl(ablage) == 0
    aus = capsys.readouterr().out
    pfade = _pfade(ablage, _menge(ablage))
    assert len(pfade) == 6
    assert not [p for p in pfade if p.split("/")[0] in ("01_Steuern", "98_Unklar", "99_Archiv")]
    assert "ohne_felder=6" in aus                            # nur Leser-Zahlen, bis Felder gerechnet sind
    assert "ausgeschlossen_steuer=1" in aus and GEHEIM not in aus and "Talwind" not in aus and VERS not in aus
    assert dateien(ablage) == vorher                                         # liest nur
    (datei,) = (ablage.bereich / "testset").glob("auswahl-*.json")
    assert stat.S_IMODE(datei.stat().st_mode) == 0o400
    assert json.loads(datei.read_text("ascii"))["vorschlag"] == _menge(ablage)


def test_auswahl_ohne_duplikate(ablage, capsys):
    _bestand(ablage)
    quelle = ablage.wurzel / VERS / f"Talwind-{GEHEIM}" / f"Talwind-{GEHEIM}-Police-20240101.pdf"
    (ablage.wurzel / WOHNEN / "Kopie-Police-20240101.pdf").write_bytes(quelle.read_bytes())
    assert _auswahl(ablage) == 0
    assert len(_menge(ablage)) == 6


def test_auswahl_einmalig(ablage, capsys):
    _bestand(ablage)
    assert _auswahl(ablage) == 0
    capsys.readouterr()
    assert _auswahl(ablage) == 2
    assert "Auswahl besteht schon" in capsys.readouterr().out
    _datei(ablage, f"{WOHNEN}/Neu/Neu-Brief-20240201.pdf", "Neuer")
    assert _auswahl(ablage, "--neu") == 0
    assert len(_menge(ablage)) == 7                                  # die neueste Auswahl gilt
    p = _testset_pruefung(ablage)
    p.stimmt(auftrag(p.stand()["karten"][0]))
    assert ablage.main("testset", "einfrieren", str(ablage.wurzel)) == 0
    capsys.readouterr()
    assert _auswahl(ablage, "--neu") == 2                            # nicht mehr, sobald v1 besteht
    assert "Auswahl besteht schon" in capsys.readouterr().out


def test_pruefen_ui_testset_ohne_durchlauf(ablage, capsys):
    _bestand(ablage)
    with pytest.raises(ui.Abbruch, match="testset auswahl"):
        _testset_pruefung(ablage)
    assert _auswahl(ablage) == 0
    vorher, protokoll = dateien(ablage), journale(ablage)
    p = _testset_pruefung(ablage)
    assert not ereignisse(ablage, "durchlauf")
    stand = p.stand()
    assert stand["testset"] is True and stand["gesamt"] == 6 and stand["offen"] == 6
    for k in stand["karten"]:
        assert k["ort"]["themenordner"] == k["pfad"].split("/")[0]
        assert k["ort"]["absender"] == k["pfad"].split("/")[1]
    assert dateien(ablage) == vorher and journale(ablage) == protokoll        # ohne Klick keine Bewegung


def test_ordner_und_testset_zusammen_abgewiesen(ablage, capsys):
    for argv in (["--testset", "--ordner", VERS], []):
        with pytest.raises(SystemExit) as ende:
            ablage.main("pruefen-ui", str(ablage.wurzel), *argv)
        assert ende.value.code == 2


def test_stimmt_macht_wahrheit(ablage, capsys):
    _bestand(ablage)
    assert _auswahl(ablage) == 0
    p = _testset_pruefung(ablage)
    k = p.stand()["karten"][0]
    assert not ts.wahrheit_aus(ae.lies(ablage.bereich)[0], ORTE)[0]
    antwort = p.stimmt(auftrag(k))
    assert antwort["karte"]["zustand"] == "bestaetigt" and antwort["offen"] == 5
    (z,) = ts.wahrheit_aus(ae.lies(ablage.bereich)[0], ORTE)[0]
    assert z["dokument"] == k["dokument"] and set(z["status"].values()) == {"bestaetigt"}
    (korpus,) = (ablage.bereich / "korpus").glob("referenz-*.jsonl")
    assert json.loads(korpus.read_text("ascii"))["referenz"] == ts.TESTSET_AUSWAHL


def _mit_nachfrage(ablage, monkeypatch, capsys):
    """Der Nutzer holt das unsichere Dokument aus der Nacharbeit: Themen- und Absenderordner nur ergaenzt."""
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = ui.Pruefung(ablage.wurzel, ablage.basis, ablage.umzug, VERS, melde=lambda _z: None)
    p.einlesen()
    p.uebernehmen(auftrag(karte(p, docs["u"]), themenordner=VERS, absender="Bergsicht-Neu"))
    capsys.readouterr()
    assert _auswahl(ablage) == 0
    return docs, capsys.readouterr().out


def test_nachfrage_karten(ablage, monkeypatch, capsys):
    docs, aus = _mit_nachfrage(ablage, monkeypatch, capsys)
    assert "nachfrage=1" in aus
    menge, nachfrage, _i = ts.menge(ae.lies(ablage.bereich)[0])
    assert nachfrage == [docs["u"]] and menge[-1] == docs["u"] and len(menge) > 1
    p = _testset_pruefung(ablage)
    stand = p.stand()
    assert stand["karten"][-1]["dokument"] == docs["u"]                  # Zusatzdokumente zuerst
    k = stand["karten"][-1]
    assert k["nachfrage"] and "weil das Feld leer war" in k["nachfrage_hinweis"]
    assert k["zustand"] == "offen" and k["darf_stimmen"] and stand["offen_nachfrage"] == 1
    assert not any(x["nachfrage"] for x in stand["karten"][:-1])
    orte = ab.sonderorte(ablage.umzug)
    (zeile,) = [z for z in ts.wahrheit_aus(ae.lies(ablage.bereich)[0], orte)[0] if z["dokument"] == docs["u"]]
    assert zeile["status"]["themenordner"] == zeile["status"]["absenderordner"] == "ergaenzt"
    vorher = dateien(ablage)
    antwort = p.stimmt(auftrag(k))
    assert antwort["karte"]["zustand"] == "korrigiert" and not antwort["karte"]["nachfrage_hinweis"]
    assert p.stand()["offen_nachfrage"] == 0 and dateien(ablage) == vorher
    (zeile,) = [z for z in ts.wahrheit_aus(ae.lies(ablage.bereich)[0], orte)[0] if z["dokument"] == docs["u"]]
    assert zeile["status"]["themenordner"] == zeile["status"]["absenderordner"] == "bestaetigt"
    nutzer = sicht(ablage).bestaetigungen(docs["u"])
    assert nutzer["ort"]["korrektur"] is True                           # Nutzer-Korrektur bleibt eine Korrektur


def test_erklaerung_je_feld(ablage, monkeypatch, capsys):
    _bestand(ablage)
    assert _auswahl(ablage) == 0
    stand = _testset_pruefung(ablage).stand()
    erkl = stand["erklaerung"]
    assert set(erkl) == {"name", "themenordner", "absender", "dokumentjahr"} == set(ui.ERKLAERUNG_FELD)
    for feld in ("name", "themenordner", "absender"):
        assert "Werkzeug" in erkl[feld], feld
    assert "nächsten Durchlauf" in erkl["themenordner"] and "Firma" in erkl["absender"]
    assert "Zeitraum" in erkl["name"] and "darf leer bleiben" in erkl["name"]
    seite = ui.SEITE.read_text(encoding="utf-8")
    assert "stand.erklaerung" in seite and "nachfrage_hinweis" in seite


def test_kein_jahresfeld_testset(ablage, capsys):
    rel = f"{VERS}/Talwind-{GEHEIM}/2024/Talwind-{GEHEIM}-Police-20240101.pdf"
    _datei(ablage, rel, "Jahr")
    assert _auswahl(ablage) == 0
    p = _testset_pruefung(ablage)
    (k,) = p.stand()["karten"]
    assert "01_Steuern" not in p.stand()["themenordner"]
    assert k["ort"]["themenordner"] == VERS and k["ort"]["jahr"] == "2024"   # der Ort bleibt, wie er ist
    p.stimmt(auftrag(k))
    assert (ablage.wurzel / rel).is_file()                                    # nichts wird deswegen bewegt
    (k,) = p.stand()["karten"]
    antwort = p.uebernehmen(auftrag(k, absender="Anderswo", jahr="2024"))
    assert antwort["karte"]["pfad"].split("/")[:-1] == [VERS, "Anderswo"]      # neue Wahl ohne Jahr
    seite = ui.SEITE.read_text(encoding="utf-8")
    assert "stand.testset" in seite


def test_fehlt_nur_pflicht(ablage, capsys):
    _datei(ablage, f"{VERS}/Talwind-{GEHEIM}-Police-20240101.pdf", "OhneOrdner")
    _datei(ablage, f"{VERS}/Talwind-{GEHEIM}/Talwind-{GEHEIM}-Police-20240102.pdf", "Voll")
    assert _auswahl(ablage) == 0
    karten = {len(k["pfad"].split("/")): k for k in _testset_pruefung(ablage).stand()["karten"]}
    assert karten[2]["fehlt"] == ["Absender-Ordner"] and karten[3]["fehlt"] == []
    for k in karten.values():
        text = json.dumps(k, ensure_ascii=False)
        assert "Angabe fehlt" not in text and "unvollständig" not in text and k["grund_text"] == ""


def test_ordner_modus_unveraendert(ablage, monkeypatch, capsys):
    """03-05v (V-7): Erklaerung und «fehlt» gelten seit 05v in allen Modi; was nur `--testset` hat (Nachfrage-Karten,
    leerer Nacharbeitsgrund), bleibt dort."""
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = ui.Pruefung(ablage.wurzel, ablage.basis, ablage.umzug, VERS, melde=lambda _z: None)
    p.einlesen()
    stand = p.stand()
    assert stand["erklaerung"] == ui.ERKLAERUNG_FELD and not stand.get("testset")
    for k in stand["karten"]:
        assert "nachfrage" not in k and k["fehlt"] == []
    assert karte(p, docs["u"])["grund_text"]


def test_jahresordner_direkt_im_themenordner_ist_kein_absender(ablage, capsys):
    rel = f"{VERS}/2024/Talwind-{GEHEIM}-Police-20240101.pdf"
    _datei(ablage, rel, "NurJahr")
    assert _auswahl(ablage) == 0
    p = _testset_pruefung(ablage)
    (k,) = p.stand()["karten"]
    assert k["ort"] == {"themenordner": VERS, "absender": "", "jahr": "2024"}
    assert "2024" not in p.stand()["unterordner"][VERS] and k["fehlt"] == ["Absender-Ordner"]
    p.stimmt(auftrag(k))
    (z,) = ts.wahrheit_aus(ae.lies(ablage.bereich)[0], ORTE)[0]
    assert z["wahrheit"]["absenderordner"] == "" and z["status"]["absenderordner"] == "offen"
    assert (ablage.wurzel / rel).is_file()


# --- Task 3: Befehl `testset messen` ---------------------------------------------------------------------------------

def test_befehl_messen(ablage, monkeypatch, capsys):
    from PIL import Image

    _bestand(ablage)
    assert _auswahl(ablage) == 0
    p = _testset_pruefung(ablage)
    for k in p.stand()["karten"][:3]:
        p.stimmt(auftrag(k))
    assert ablage.main("testset", "einfrieren", str(ablage.wurzel)) == 0
    assert "version=1 neue_fassung=1 anzahl=3" in capsys.readouterr().out

    def rendere(ziel, sha, pdf_, nummern, versuch=0, vorher=None):
        for nr in nummern:
            Image.new("RGB", (20, 20), "white").save(Path(ziel) / "seiten" / auf.bildname(sha, nr), "JPEG")

    class Leser:
        name = "tesseract"

        def version(self):
            return "attrappe"

        def verfuegbar(self, nur_tesseract):
            return True

        def seite(self, ziel, sha, nr, roh, zahlen, basis=None, foto=False):
            return auf.Seite(nr, "text", woerter=2, text=f"Talwind {GEHEIM}")

    monkeypatch.setattr(auf, "_rendere_seiten", rendere)
    monkeypatch.setattr(ll, "LESER", (Leser(),))
    vorher, anzahl = dateien(ablage), len(ae.lies(ablage.bereich)[0])
    assert ablage.main("testset", "messen", str(ablage.wurzel)) == 0
    aus = capsys.readouterr().out
    assert "Testset: version=1 dokumente=3 " in aus and "Lesen tesseract " in aus and "Abgleich: " in aus
    assert GEHEIM not in aus and "Talwind" not in aus and VERS not in aus
    assert dateien(ablage) == vorher
    neu = [e["art"] for e in ae.lies(ablage.bereich)[0][anzahl:]]
    assert set(neu) <= {"lauf", "lauf_ende"}                             # kein Ereignis, keine Rohlesung
    (messung,) = (ablage.bereich / "testset").glob("messung-v1-*.json")
    assert GEHEIM not in messung.read_text("ascii")
    assert not list((ablage.bereich / "testset").glob("arbeit-*"))
    assert ablage.main("testset", "messen", str(ablage.wurzel), "--version", "7") == 2
