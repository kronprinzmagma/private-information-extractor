"""Lernen aus Nutzer-Finder-Korrekturen und Neu-Einlesen (Plan 03-02c4).

Nur erfundene Dateien in tmp. Das Modell ist ersetzt (`lokal_probe.frage`), Vision wird nicht gebraucht; Stand und
Text eines erfundenen PDFs werden wie nach `aufbereiten` angelegt (Hilfen aus 03-02c2).
"""

# ruff: noqa: F811 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import ctypes
import json
import os
import posixpath
import plistlib
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

import ablage_anwenden as aa
import ablage_benennen as ab
import ablage_entscheidung as en
import ablage_ereignisse as ae
import ablage_lernen as al
import ablage_umzug as um
import lokal_benennen_kopien as lbk
import lokal_probe as lp
from tests.test_ablage_anwenden import _absturz
from tests.test_ablage_benennen_vorschlag import (  # noqa: F401
    BANK,
    BRIEF,
    TB,
    TEXT,
    Gemma,
    Ort,
    _phase02,
    _vorschlag,
    _zustand,
    ort,
)
from tests.test_lokal_aufbereiten import GEHEIM, pdf, textseite

T = "Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf"          # Werkzeugname
A = "Talblick-Kontoeroeffnung-Korrigiert-20240131.pdf"                # erste Korrektur vom Nutzer
B = "Talblick-Kontoeroeffnung-Zweite-20240131.pdf"                    # zweite Korrektur
WOHNEN = f"05_Wohnen-{GEHEIM}"


def _benannt(ort: Ort) -> Path:
    return ort.basis.parent / lbk.BENANNT


def _lernereignisse(ort: Ort) -> list[dict]:
    ordner = _benannt(ort) / al.LERNEN
    if not ordner.is_dir():
        return []
    return sorted((json.loads(p.read_text(encoding="utf-8")) for p in ordner.glob("*.json")), key=lambda d: d["ns"])


def _benenne(ort: Ort, monkeypatch, *rels: str) -> None:
    rels = rels or (f"{BANK}/scan_0001.pdf",)
    for rel in rels:
        ort.aufbereitet(rel)
    monkeypatch.setattr(lp, "frage", Gemma())
    assert ort.main("benennen", str(ort.wurzel), "--ordner", rels[0].split("/")[0],
                    "--sicherung", str(ort.sichere())) == 0


def _finder(ort: Ort, alt: str, neu: str) -> None:
    """Der Nutzer benennt im Finder um (gleiche Datei, gleiche Dateinummer)."""
    (ort.wurzel / neu).parent.mkdir(parents=True, exist_ok=True)
    os.rename(ort.wurzel / alt, ort.wurzel / neu)


def _inventar(ort: Ort) -> None:
    um.inventar(ort.wurzel, ort.umzug)
    ae.nachtragen(ort.bereich, ort.umzug)


def _phase02_gedaechtnis(ort: Ort) -> bytes:
    benannt = _benannt(ort)
    benannt.mkdir(parents=True, exist_ok=True)
    eintrag = lbk.gedaechtnis_eintrag("f" * 64, {"felder": {"absender": "Quarzwerk", "was_ist_es": "Offerte"},
                                                 "vorschlag": "Quarzwerk-Offerte.pdf", "kopie": "x/Quarzwerk.pdf"},
                                      "Quarzwerk-Offerte-20230101.pdf", ["Zinnober Quarzwerk Feldspat Glimmer"])
    roh = json.dumps({"schema": lbk.SCHEMA_GEDAECHTNIS, "eintraege": {"f" * 64: eintrag}}, indent=1).encode("ascii")
    (benannt / lbk.GEDAECHTNIS).write_bytes(roh)
    return roh


def _nur_zahlen(text: str) -> None:
    for verboten in (GEHEIM, "Talblick", "scan_0001", "Kontoeroeffnung", "Korrigiert", "Wohnen"):
        assert verboten not in text, verboten


def _zahl(text: str, schluessel: str) -> int:
    for wort in text.split():
        if wort.startswith(f"{schluessel}="):
            return int(wort.split("=", 1)[1])
    raise AssertionError(f"{schluessel} fehlt")


# --- Task 1: Tracer ------------------------------------------------------------------------------------------------

def test_tracer_finder_korrektur_wird_gelernt_und_ist_beispiel(ort, monkeypatch, capsys):
    roh = _phase02_gedaechtnis(ort)
    _benenne(ort, monkeypatch)
    _finder(ort, f"{TB}/{T}", f"{TB}/{A}")
    capsys.readouterr()
    assert ort.main("lernen", str(ort.wurzel)) == 0
    aus = capsys.readouterr().out
    _nur_zahlen(aus)
    assert _zahl(aus, "gelernt") == 1

    (le,) = _lernereignisse(ort)
    (datei,) = (_benannt(ort) / al.LERNEN).glob("*.json")
    assert datei.stat().st_mode & 0o777 == 0o400
    assert (_benannt(ort) / al.LERNEN).stat().st_mode & 0o777 == 0o700
    x = ae.Sicht(ae.lies(ort.bereich)[0]).an(f"{TB}/{A}")
    assert le["schema"] == al.SCHEMA_LERNEREIGNIS and le["wurzel_id"] == ort.bereich.name
    assert (le["exemplar"], le["sha256"], le["name"]) == (x["exemplar"], x["sha256"], A)
    assert le["bestaetigt"] is False and le["ersetzt"] is None
    werkzeug = [e for e in ort.ereignisse("name") if e["daten"]["herkunft"] == "werkzeug"][-1]
    assert le["werkzeug"]["name"] == T and le["werkzeug"]["ereignis"] == werkzeug["id"]
    assert (ort.bereich / aa.VORSCHLAEGE / le["werkzeug"]["vorschlag"]).is_file()
    assert le["werkzeug"]["gruppe"] == _vorschlag(ort)["gruppen"][0]["id"]
    assert le["eintrag"]["name"] == A and le["eintrag"]["werkzeug_name"] == T
    assert le["eintrag"]["felder"]["absender"] == "Talblick Energie AG"
    assert le["eintrag"]["woerter"]                     # Merkmale aus den Seitentexten des Stands
    (gelernt,) = ort.ereignisse("gelernt")
    assert gelernt["daten"]["lernereignis"] == le["id"] and gelernt["daten"]["exemplar"] == x["exemplar"]

    # Zweimal lernen: kein zweites Lernereignis.
    assert ort.main("lernen", str(ort.wurzel)) == 0
    assert len(_lernereignisse(ort)) == 1 and len(ort.ereignisse("gelernt")) == 1

    # Die Sicht: Phase-02-Eintraege plus das Lernereignis; .gedaechtnis.json bleibt bytegleich.
    assert (_benannt(ort) / lbk.GEDAECHTNIS).read_bytes() == roh
    sicht = al.gedaechtnis_sicht(_benannt(ort))
    assert set(sicht["eintraege"]) == {"f" * 64, f"ablage:{ort.bereich.name}:{x['exemplar']}"}
    assert sicht["eintraege"][f"ablage:{ort.bereich.name}:{x['exemplar']}"]["name"] == A
    monkeypatch.setattr(lp, "frage", Gemma())
    ergebnis = lbk.benenne([], TEXT, [(TEXT, "")], sicht)
    assert ergebnis["beispiele"] == 1


def test_lernen_liest_felder_aus_dem_ereignis(ort, monkeypatch):
    """Die Felder des Gedaechtniseintrags kommen aus dem Ereignis `felder`, keine Vorschlagsdatei wird gelesen.

    Nur der Lernschritt; die Zeile `Ordnerregeln:` des Befehls kommt seit 05g aus `ablage_entscheidung.kennzahlen`.
    """
    _benenne(ort, monkeypatch)
    _finder(ort, f"{TB}/{T}", f"{TB}/{A}")

    def kein_vorschlag(*_a, **_k):
        raise AssertionError("lernen liest eine Vorschlagsdatei")

    monkeypatch.setattr(aa, "lade_vorschlag", kein_vorschlag)
    assert ab.lernen(ort.wurzel, ort.basis, ort.umzug)["gelernt"] == 1
    (le,) = _lernereignisse(ort)
    assert le["eintrag"]["felder"]["absender"] == "Talblick Energie AG"


def test_sicht_ohne_lernereignisse_ist_das_gedaechtnis(tmp_path):
    assert al.gedaechtnis_sicht(tmp_path) == lbk.lade_gedaechtnis(tmp_path)
    (tmp_path / al.LERNEN).mkdir()
    (tmp_path / al.LERNEN / "1-kaputt.json").write_text("{", encoding="utf-8")
    liste, zahlen = al.lade_lernereignisse(tmp_path)
    assert liste == [] and zahlen["unlesbar"] == 1


def test_lernereignis_ist_unveraenderlich(tmp_path):
    daten = {"wurzel_id": "w" * 16, "exemplar": "e" * 32, "sha256": "a" * 64, "name": "X.pdf", "eintrag": {}}
    p1 = al.schreibe_lernereignis(tmp_path, daten)
    p2 = al.schreibe_lernereignis(tmp_path, daten)
    assert p1 != p2 and p1.stat().st_mode & 0o777 == 0o400
    a, b = (json.loads(p.read_text(encoding="utf-8")) for p in (p1, p2))
    assert a["id"] != b["id"] and a["schema"] == al.SCHEMA_LERNEREIGNIS


# --- Task 2: Kette, Zweifelsfaelle, zwei Schreiber ------------------------------------------------------------------

def test_kette_werkzeug_a_lernen_b_lernen(ort, monkeypatch):
    _benenne(ort, monkeypatch)
    _finder(ort, f"{TB}/{T}", f"{TB}/{A}")
    assert ort.main("lernen", str(ort.wurzel)) == 0
    _finder(ort, f"{TB}/{A}", f"{TB}/{B}")
    assert ort.main("lernen", str(ort.wurzel)) == 0
    erstes, zweites = _lernereignisse(ort)
    assert (erstes["name"], zweites["name"]) == (A, B)
    assert erstes["exemplar"] == zweites["exemplar"]
    assert zweites["werkzeug"] == erstes["werkzeug"] and zweites["werkzeug"]["name"] == T
    assert zweites["ersetzt"] == erstes["id"]
    sicht = al.gedaechtnis_sicht(_benannt(ort))
    (eintrag,) = sicht["eintraege"].values()
    assert eintrag["name"] == B
    assert ort.main("lernen", str(ort.wurzel)) == 0
    assert len(_lernereignisse(ort)) == 2


def test_zwei_aenderungen_vor_einem_lernen(ort, monkeypatch):
    _benenne(ort, monkeypatch)
    _finder(ort, f"{TB}/{T}", f"{TB}/{A}")
    _inventar(ort)
    _finder(ort, f"{TB}/{A}", f"{TB}/{B}")
    assert ort.main("lernen", str(ort.wurzel)) == 0
    (le,) = _lernereignisse(ort)
    assert le["name"] == B and le["werkzeug"]["name"] == T


def test_nie_aus_abgleich_lernen(ort, monkeypatch, capsys):
    ort.aufbereitet(f"{BANK}/scan_0001.pdf")
    monkeypatch.setattr(lp, "frage", Gemma())
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", BANK) == 0
    datei = sorted((ort.bereich / aa.VORSCHLAEGE).glob("vorschlag-*.json"))[-1]
    _absturz(ort, datei, "nach_rename")                     # umbenannt, aber kein `erledigt` im Journal
    assert (ort.wurzel / TB / T).is_file()
    capsys.readouterr()
    assert ort.main("lernen", str(ort.wurzel)) == 0
    aus = capsys.readouterr().out
    assert _lernereignisse(ort) == [] and not ort.ereignisse("gelernt")
    assert _zahl(aus, "abgleich") == 1
    assert not [e for e in ort.ereignisse("name") if e["daten"]["herkunft"] == "nutzer"]


def test_mehrdeutige_finder_aenderung_lernt_nicht(ort, monkeypatch, capsys):
    roh = (ort.wurzel / BANK / "scan_0001.pdf").read_bytes()
    (ort.wurzel / BANK / "scan_0002.pdf").write_bytes(roh)            # zweites Exemplar desselben Inhalts
    _benenne(ort, monkeypatch)
    namen = sorted(p.name for p in (ort.wurzel / TB).glob("Talblick*.pdf"))
    assert len(namen) == 2
    # Der Nutzer ersetzt beide durch Kopien unter neuen Namen: keine passende Dateinummer.
    (ort.wurzel / TB / A).write_bytes(roh)
    (ort.wurzel / TB / B).write_bytes(roh)
    for name in namen:
        (ort.wurzel / TB / name).unlink()
    capsys.readouterr()
    assert ort.main("lernen", str(ort.wurzel)) == 0
    aus = capsys.readouterr().out
    assert _lernereignisse(ort) == []
    assert _zahl(aus, "mehrdeutig") == 2


def test_uebernahme_aus_phase02_lernt_nicht(ort, monkeypatch, capsys):
    sha = ort.aufbereitet(f"{BANK}/scan_0001.pdf")
    _phase02(ort, sha, von_nutzer=True, name="Nutzer-Eigener-Name-20240131.pdf")
    monkeypatch.setattr(lp, "frage", Gemma())
    assert ort.main("benennen", str(ort.wurzel), "--ordner", BANK, "--sicherung", str(ort.sichere())) == 0
    assert [e["daten"]["herkunft"] for e in ort.ereignisse("name")][-1] == "nutzer"
    capsys.readouterr()
    assert ort.main("lernen", str(ort.wurzel)) == 0
    assert _lernereignisse(ort) == []
    assert _zahl(capsys.readouterr().out, "phase02") == 1


def test_ohne_werkzeugvorschlag_lernt_nicht(ort, monkeypatch, capsys):
    _inventar(ort)
    _finder(ort, f"{BANK}/scan_0001.pdf", f"{BANK}/{A}")
    capsys.readouterr()
    assert ort.main("lernen", str(ort.wurzel)) == 0
    assert _lernereignisse(ort) == []
    assert _zahl(capsys.readouterr().out, "ohne_werkzeugvorschlag") == 1


def test_verschoben_ohne_neuen_namen(ort, monkeypatch, capsys):
    pdf(ort.wurzel / BANK / "scan_0002.pdf", textseite(["Talblick Energie AG", "zweiter Brief", "Januar"]))
    _benenne(ort, monkeypatch, f"{BANK}/scan_0001.pdf", f"{BANK}/scan_0002.pdf")
    namen = sorted(p.name for p in (ort.wurzel / TB).glob("Talblick*.pdf"))
    for name in namen:
        _finder(ort, f"{TB}/{name}", f"{WOHNEN}/{name}")
    capsys.readouterr()
    assert ort.main("lernen", str(ort.wurzel)) == 0
    assert _lernereignisse(ort) == []
    assert _zahl(capsys.readouterr().out, "verschoben_von_nutzer") == 2
    # Seit 03-05d: Korrekturen am Dokument (Bestaetigung themenordner) statt gelernter Ordnerregeln (E-18)
    sicht = ae.Sicht(ae.lies(ort.bereich)[0])
    eingaben = ab.eingaben_aus_sicht(sicht, ("99_Archiv", "01_Steuern", "98_Unklar"), [])
    assert list(en.regeln_aus(eingaben.values(), []).korrekturen.values()) == [Counter({WOHNEN: 2})]


def test_vorschlag_lernt_zuerst_und_laesst_nutzer_namen(ort, monkeypatch):
    pdf(ort.wurzel / BANK / "scan_0002.pdf", textseite(["Seeblick Versicherung", "Police", "zweiter Brief"]))
    _benenne(ort, monkeypatch)
    _finder(ort, f"{TB}/{T}", f"{TB}/{A}")
    ort.aufbereitet(f"{BANK}/scan_0002.pdf")
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", BANK) == 0
    assert len(_lernereignisse(ort)) == 1
    v = _vorschlag(ort)
    # 03-05n: «Talblick Energie AG» und «Talblick» sind eine Firma; Nutzer-Name bleibt, sein nicht bestaetigter Ort
    # folgt dem einen Absenderordner der Firma.
    schritte = {g["schritte"][0]["alt"]: g["schritte"][0]["neu"] for g in v["gruppen"]}
    assert set(schritte) == {f"{BANK}/scan_0002.pdf", f"{TB}/{A}"}
    assert schritte[f"{TB}/{A}"] == f"{BANK}/Talblick/{A}"
    assert posixpath.dirname(schritte[f"{BANK}/scan_0002.pdf"]) == f"{BANK}/Talblick"
    assert v["kennzahl"]["nutzer"] == 1


@pytest.mark.skipif(sys.platform != "darwin", reason="Finder-Etiketten nur unter macOS")
def test_gruenes_etikett_bestaetigt_wie_umbenennen(ort, monkeypatch, capsys):
    _benenne(ort, monkeypatch)
    _etikett(ort.wurzel / TB / T, ["Grün\n2"])
    capsys.readouterr()
    assert ort.main("lernen", str(ort.wurzel)) == 0
    _nur_zahlen(capsys.readouterr().out)
    (le,) = _lernereignisse(ort)
    assert le["name"] == T and le["bestaetigt"] is True and le["werkzeug"]["name"] == T
    letzter = ort.ereignisse("name")[-1]["daten"]
    assert (letzter["herkunft"], letzter["wie"]) == ("nutzer", "etikett")
    assert ort.main("lernen", str(ort.wurzel)) == 0                    # das Etikett zaehlt nur einmal
    assert len(_lernereignisse(ort)) == 1


@pytest.mark.skipif(sys.platform != "darwin", reason="Finder-Etiketten nur unter macOS")
def test_anderes_etikett_bestaetigt_nicht(ort, monkeypatch):
    _benenne(ort, monkeypatch)
    _etikett(ort.wurzel / TB / T, ["Rot\n6"])
    assert ort.main("lernen", str(ort.wurzel)) == 0
    assert _lernereignisse(ort) == []


def _etikett(pfad: Path, etiketten: list[str]) -> None:
    roh = plistlib.dumps(etiketten, fmt=plistlib.FMT_BINARY)
    setze = ctypes.CDLL(None, use_errno=True).setxattr
    setze.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32,
                      ctypes.c_int]
    assert setze(os.fsencode(pfad), al.ETIKETT_ATTRIBUT.encode("ascii"), roh, len(roh), 0, 0) == 0


ZWEI_SCHREIBER = """
import sys
from pathlib import Path
sys.path.insert(0, {projekt!r})
import ablage_lernen as al
import lokal_benennen_kopien as lbk
benannt, wer = Path(sys.argv[1]), sys.argv[2]
for i in range(50):
    if wer == "phase02":
        g = lbk.lade_gedaechtnis(benannt)                 # Phase 02 bleibt einziger Schreiber dieser Datei
        g["eintraege"][f"{{i:064x}}"] = {{"name": f"P{{i}}.pdf", "woerter": [], "zeit": ""}}
        lbk._sichere(benannt / lbk.GEDAECHTNIS, g)
    else:
        al.schreibe_lernereignis(benannt, {{"wurzel_id": "w" * 16, "exemplar": f"{{wer}}-{{i}}", "sha256": "a" * 64,
                                           "name": f"{{wer}}-{{i}}.pdf", "eintrag": {{"name": f"{{wer}}-{{i}}.pdf"}}}})
"""


def test_zwei_schreiber_plus_phase02_verlieren_nichts(tmp_path):
    benannt = tmp_path / "benannt"
    benannt.mkdir()
    skript = tmp_path / "schreiber.py"
    skript.write_text(ZWEI_SCHREIBER.format(projekt=str(Path(__file__).resolve().parent.parent)), encoding="utf-8")
    laeufe = [subprocess.Popen([sys.executable, str(skript), str(benannt), wer]) for wer in ("a", "b", "phase02")]
    assert [p.wait(timeout=120) for p in laeufe] == [0, 0, 0]
    sicht = al.gedaechtnis_sicht(benannt)
    ablage = [k for k in sicht["eintraege"] if k.startswith("ablage:")]
    assert len(ablage) == 100
    assert len(sicht["eintraege"]) - len(ablage) == 50


def test_sicht_waehlt_je_exemplar_das_neueste(tmp_path):
    for name in ("Alt.pdf", "Neu.pdf"):
        al.schreibe_lernereignis(tmp_path, {"wurzel_id": "w" * 16, "exemplar": "e" * 32, "sha256": "a" * 64,
                                            "name": name, "eintrag": {"name": name}})
    (eintrag,) = al.gedaechtnis_sicht(tmp_path)["eintraege"].values()
    assert eintrag["name"] == "Neu.pdf"
    assert not (tmp_path / lbk.GEDAECHTNIS).exists()          # die Sicht schreibt nichts zurueck


def test_zustand_unter_der_wurzel_unveraendert_durch_lernen(ort, monkeypatch):
    _benenne(ort, monkeypatch)
    _finder(ort, f"{TB}/{T}", f"{TB}/{A}")
    vorher = _zustand(ort.wurzel)
    assert ort.main("lernen", str(ort.wurzel)) == 0
    assert _zustand(ort.wurzel) == vorher


# --- Task 3: neu-einlesen (E-02, RD-05) ----------------------------------------------------------------------------

N = "Talblick-Energie-AG-Brief-Kontoaufloesung-20240131.pdf"          # neuer Werkzeugname nach dem Neu-Einlesen
NEU = {**BRIEF, "titel": "Kontoauflösung"}


def _journale(ort: Ort) -> list[Path]:
    return sorted(ort.umzug.glob("journal-*.jsonl"), key=lambda p: p.stat().st_mtime_ns)


def test_neu_einlesen_ueber_den_ordner_und_zurueck(ort, monkeypatch, capsys):
    _benenne(ort, monkeypatch)
    _finder(ort, f"{TB}/{T}", f"{BANK}/{ab.NEU_EINLESEN}/{T}")
    vorher = _zustand(ort.wurzel)
    monkeypatch.setattr(lp, "frage", Gemma(NEU))
    capsys.readouterr()
    assert ort.main("neu-einlesen", str(ort.wurzel), "--sicherung", str(ort.sichere())) == 0
    aus = capsys.readouterr().out
    _nur_zahlen(aus)
    assert _zahl(aus, "auswahl") == 1 and _zahl(aus, "angewendet") == 1
    assert (ort.wurzel / TB / N).read_bytes() == vorher[f"{BANK}/{ab.NEU_EINLESEN}/{T}"]
    assert not (ort.wurzel / BANK / ab.NEU_EINLESEN / T).exists()
    assert ort.ereignisse("name")[-1]["daten"]["herkunft"] == "neu-eingelesen"
    v = _vorschlag(ort)
    assert v["art"] == "neu-einlesen"
    journal = _journale(ort)[-1]
    kopf = json.loads(journal.read_text(encoding="ascii").splitlines()[0])
    assert kopf["vorschlag_art"] == "neu-einlesen"
    kennzahl = [e for e in ort.ereignisse("kennzahl") if e["daten"]["art"] == "anwenden"][-1]
    assert kennzahl["daten"]["vorschlag_art"] == "neu-einlesen"
    assert ort.main("zurueck", journal.name) == 0
    assert _zustand(ort.wurzel) == vorher


def test_neu_einlesen_unsicher_in_den_sonderordner(ort, monkeypatch):
    _benenne(ort, monkeypatch)
    _finder(ort, f"{TB}/{T}", f"{BANK}/{ab.NEU_EINLESEN}/{T}")
    monkeypatch.setattr(lp, "frage", Gemma(NEU, {**{k: "ja" for k in lp.PRUEFBAR}, "absender": "unsicher",
                                                 "datum_besser": "", "zeitraum_besser": ""}))
    assert ort.main("neu-einlesen", str(ort.wurzel), "--sicherung", str(ort.sichere())) == 0
    assert (ort.wurzel / "98_Unklar" / "unsicher" / N).is_file()


def test_keine_auswahl(ort, monkeypatch, capsys):
    vorher = _zustand(ort.wurzel)
    assert ort.main("neu-einlesen", str(ort.wurzel)) == 2
    assert "keine Auswahl" in capsys.readouterr().out
    assert _zustand(ort.wurzel) == vorher


def test_filter_ordner_und_codestand(ort, monkeypatch, capsys):
    (ort.wurzel / WOHNEN).mkdir()
    pdf(ort.wurzel / WOHNEN / "scan_0009.pdf", textseite(["Wohnung", "Miete", "Vertrag"]))
    _benenne(ort, monkeypatch)
    monkeypatch.setattr(lp, "frage", Gemma(NEU))
    # Codestand passt nicht: nichts gewaehlt, nichts bewegt.
    vorher = _zustand(ort.wurzel)
    capsys.readouterr()
    assert ort.main("neu-einlesen", str(ort.wurzel), "--codestand", "zzzz", "--sicherung", str(ort.sichere())) == 0
    assert _zahl(capsys.readouterr().out, "auswahl") == 0
    assert _zustand(ort.wurzel) == vorher
    # Codestand des Werkzeugnamens UND Ordner: nur das benannte Exemplar in BANK.
    assert ort.main("neu-einlesen", str(ort.wurzel), "--codestand", ae.codestand()[:6], "--ordner", BANK,
                    "--sicherung", str(ort.sichere())) == 0
    assert (ort.wurzel / TB / N).is_file() and (ort.wurzel / WOHNEN / "scan_0009.pdf").is_file()


def test_filter_ordner_allein_waehlt_alle_im_ordner(ort, monkeypatch, capsys):
    ort.aufbereitet(f"{BANK}/scan_0001.pdf")
    monkeypatch.setattr(lp, "frage", Gemma(NEU))
    capsys.readouterr()
    assert ort.main("neu-einlesen", str(ort.wurzel), "--ordner", BANK, "--sicherung", str(ort.sichere())) == 0
    assert _zahl(capsys.readouterr().out, "auswahl") == 1
    assert (ort.wurzel / TB / N).is_file()


def test_filter_ergebnis_unsicher(ort, monkeypatch):
    pdf(ort.wurzel / BANK / "scan_0002.pdf", textseite(["Seeblick Versicherung", "Police", "zweiter Brief"]))
    ort.aufbereitet(f"{BANK}/scan_0001.pdf")
    ort.aufbereitet(f"{BANK}/scan_0002.pdf")
    (ort.wurzel / WOHNEN).mkdir()
    pdf(ort.wurzel / WOHNEN / "scan_0009.pdf", textseite(["Wohnung", "Miete", "Vertrag"]))
    ort.aufbereitet(f"{WOHNEN}/scan_0009.pdf")
    monkeypatch.setattr(lp, "frage", Gemma())
    assert ort.main("benennen", str(ort.wurzel), "--ordner", WOHNEN, "--sicherung", str(ort.sichere())) == 0
    sicher = sorted(p.name for p in (ort.wurzel / WOHNEN).glob("*.pdf"))
    monkeypatch.setattr(lp, "frage", Gemma(BRIEF, {**{k: "ja" for k in lp.PRUEFBAR}, "absender": "unsicher",
                                                   "datum_besser": "", "zeitraum_besser": ""}))
    assert ort.main("benennen", str(ort.wurzel), "--ordner", BANK, "--sicherung", str(ort.sichere())) == 0
    assert len(list((ort.wurzel / "98_Unklar" / "unsicher").glob("*.pdf"))) == 2
    monkeypatch.setattr(lp, "frage", Gemma(NEU))
    assert ort.main("neu-einlesen", str(ort.wurzel), "--ergebnis", "unsicher",
                    "--sicherung", str(ort.sichere())) == 0
    assert sorted(p.name for p in (ort.wurzel / WOHNEN).glob("*.pdf")) == sicher      # sicher Benanntes bleibt
    assert not list((ort.wurzel / "98_Unklar" / "unsicher").glob("*.pdf"))


def test_muster_bleibt_im_speicher(ort, monkeypatch, capsys):
    ort.aufbereitet(f"{BANK}/scan_0001.pdf")
    monkeypatch.setattr(lp, "frage", Gemma({**BRIEF, "absender": f"Talblick {GEHEIM} AG"}))
    assert ort.main("benennen", str(ort.wurzel), "--ordner", BANK, "--sicherung", str(ort.sichere())) == 0
    muster = "GEHEIMNAME xylophon"                       # gefaltet gleich wie im Namen, woertlich nirgends
    monkeypatch.setattr(lp, "frage", Gemma(NEU))
    capsys.readouterr()
    assert ort.main("neu-einlesen", str(ort.wurzel), "--name-enthaelt", muster,
                    "--sicherung", str(ort.sichere())) == 0
    aus = capsys.readouterr().out
    assert _zahl(aus, "auswahl") == 1 and muster not in aus
    assert (ort.wurzel / TB / N).is_file()
    roh = muster.encode("utf-8")
    for ordner, _u, namen in os.walk(ort.tmp):
        for name in namen:
            pfad = Path(ordner) / name
            if pfad.is_file() and not pfad.is_symlink():
                assert roh not in pfad.read_bytes(), pfad.name
            assert muster not in name


def test_nutzer_name_bleibt_ausser_auf_wunsch(ort, monkeypatch, capsys):
    _benenne(ort, monkeypatch)
    _finder(ort, f"{TB}/{T}", f"{TB}/{A}")
    monkeypatch.setattr(lp, "frage", Gemma(NEU))
    capsys.readouterr()
    assert ort.main("neu-einlesen", str(ort.wurzel), "--ordner", BANK, "--sicherung", str(ort.sichere())) == 0
    assert _zahl(capsys.readouterr().out, "nutzer_bleibt") == 1
    assert (ort.wurzel / TB / A).is_file()
    assert ort.main("neu-einlesen", str(ort.wurzel), "--ordner", BANK, "--auch-nutzer",
                    "--sicherung", str(ort.sichere())) == 0
    assert not (ort.wurzel / TB / A).exists()
    # Neu benannt, mit dem gelernten Muster vom Nutzer (die Korrektur A ist beim Neu-Einlesen schon gelernt).
    # Absender «Talblick» (Muster aus A) hat keine Regel, das Modell keine Struktur: Nacharbeit ohne_modell (03-05d).
    (neu,) = [p.name for p in (ort.wurzel / "98_Unklar" / "ohne_modell").glob("*.pdf")]
    assert neu == "Talblick-Kontoaufloesung-20240131.pdf"          # Muster aus A: Absender-Titel-Datum
    assert ort.ereignisse("name")[-1]["daten"]["herkunft"] == "neu-eingelesen"


def _falscher_lauf(ort: Ort, gesehen: list, rel: str | None = None):
    """Ersetzt `lokal_aufbereiten.lauf`: fuehrt jede offene Stufe zu Ende (ohne Vision, ohne Modell)."""
    import lokal_aufbereiten as auf

    def lauf(ordner, optionen):
        with auf.arbeitsort(ordner, optionen.arbeit):
            stand = auf.lade_stand(ordner)
            gesehen.append(json.loads(json.dumps(stand["dokumente"])))
        if rel is not None and not gesehen[-1]:
            ort.aufbereitet(rel)                            # ganz zurueckgesetzt: der Eintrag entsteht neu
            return {}
        with auf.arbeitsort(ordner, optionen.arbeit):
            stand = auf.lade_stand(ordner)
            for e in stand["dokumente"].values():
                e["offen"] = ""
            auf.sichere_stand(ordner, stand)
        return {}

    return lauf


def test_ab_bewerten_neue_stufenereignisse_merkmal_veraltet(ort, monkeypatch):
    import ablage_register as ar
    import lokal_aufbereiten as auf

    sha = ort.aufbereitet(f"{BANK}/scan_0001.pdf")
    with ae.Schreiber(ort.bereich, ort.bereich.name, "test") as s:
        k1 = s.schreibe("stufe", {"sha256": sha, "stufe": "bewerten", "ergebnis": "sauber", "eingaben": {}})
        s.schreibe("merkmal", {"sha256": sha, "fassung": "v1", "eingaben": {"bewerten": k1}})

    def merkmal():
        ae.nachtragen(ort.bereich, ort.umzug)
        conn = ar.oeffne(ar.register_fuer(ort.bereich))
        try:
            return ar.merkmal_aktuell(conn, sha, "v1")
        finally:
            conn.close()

    um.binde_umzug(um._arbeit(ort.umzug), ort.wurzel)
    assert merkmal() is not None
    gesehen: list = []
    monkeypatch.setattr(auf, "lauf", _falscher_lauf(ort, gesehen))
    monkeypatch.setattr(lp, "frage", Gemma(NEU))
    for _ in range(2):                                   # zweimal: je Wiederholung eigene Ereignisse
        assert ort.main("neu-einlesen", str(ort.wurzel), "--ordner", BANK, "--ab", "bewerten", "--auch-nutzer",
                        "--sicherung", str(ort.sichere())) == 0
    assert [g[sha]["offen"] for g in gesehen] == ["bewerten", "bewerten"]
    bewerten = [e for e in ort.ereignisse("stufe") if e["daten"]["sha256"] == sha
                and e["daten"]["stufe"] == "bewerten"]
    assert len(bewerten) == 3 and len({e["id"] for e in bewerten}) == 3
    assert bewerten[1]["daten"]["ergebnis"] == bewerten[2]["daten"]["ergebnis"] == "sauber"
    assert merkmal() is None
    (verlauf, _zweiter) = sorted((ort.bereich / "verlauf").glob("neu-einlesen-*"))
    assert (verlauf / "stand.json").is_file() and (verlauf / "text" / f"{sha}.txt").is_file()
    assert [e["daten"]["ab"] for e in ort.ereignisse("stufe_zurueck")] == ["bewerten", "bewerten"]   # 03-05i


def test_neu_einlesen_schreibt_stufe_zurueck(ort, monkeypatch, capsys):
    """Ruecksetzen bei neu-einlesen ist ein Ereignis `stufe_zurueck` {dokument, ab, kopie}; `verlauf` zeigt es."""
    import ablage_zurueck as az
    import lokal_aufbereiten as auf

    ort.aufbereitet(f"{BANK}/scan_0001.pdf")
    monkeypatch.setattr(auf, "lauf", _falscher_lauf(ort, [], f"{BANK}/scan_0001.pdf"))
    monkeypatch.setattr(lp, "frage", Gemma(NEU))
    assert ort.main("neu-einlesen", str(ort.wurzel), "--ordner", BANK, "--ab", "lesen",
                    "--sicherung", str(ort.sichere())) == 0
    (e,) = ort.ereignisse("stufe_zurueck")
    assert e["daten"]["ab"] == "lesen" and e["daten"]["kopie"].startswith("verlauf/neu-einlesen-")
    sicht = ae.Sicht(ae.lies(ort.bereich)[0])
    assert e["daten"]["dokument"] in sicht.dokumente()
    seite, _zahlen = az.verlauf(ort.wurzel, ort.basis, ort.umzug, f"{BANK}/scan_0001.pdf")
    assert "Stufe zurückgesetzt" in seite.read_text(encoding="utf-8")


def test_ab_lesen_setzt_den_eintrag_ganz_zurueck(ort, monkeypatch):
    import lokal_aufbereiten as auf

    sha = ort.aufbereitet(f"{BANK}/scan_0001.pdf")
    gesehen: list = []
    monkeypatch.setattr(auf, "lauf", _falscher_lauf(ort, gesehen, f"{BANK}/scan_0001.pdf"))
    monkeypatch.setattr(lp, "frage", Gemma(NEU))
    assert ort.main("neu-einlesen", str(ort.wurzel), "--ordner", BANK, "--ab", "lesen",
                    "--sicherung", str(ort.sichere())) == 0
    assert gesehen == [{}]
    assert (ort.wurzel / TB / N).is_file()
    assert [e for e in ort.ereignisse("stufe") if e["daten"]["sha256"] == sha]


# --- 03-05v Task 1: keine Jahresordner-Entscheide mehr aus Nutzer-Korrekturen ------------------------------------------
#
# Ersetzt 03-05p Task 2: `jahresordner_aus_korrekturen` entfaellt (Entscheid 2026-11-30); die Einheitstests
# `test_jahresordner_aus_nutzer_korrektur`, `test_jahresordner_nur_aus_eindeutiger_bewegung` und
# `test_jahresordner_je_firma_mit_alias_lernen` pruefen eine Funktion, die es nicht mehr gibt, und entfallen.
# `test_jahresordner_aus_finder` bleibt mit derselben Bewegung: kein Ereignis `jahresordner`, die Ort-Korrektur bleibt.

def test_jahresordner_aus_finder(ort, monkeypatch, capsys):
    """Eindeutige Finder-Verschiebung in `<Themenordner>/<Absenderordner>/<JJJJ>/`: kein Ereignis `jahresordner`,
    die Korrektur von Themenordner und Ort wird weiter gelernt."""
    _benenne(ort, monkeypatch)
    _finder(ort, f"{TB}/{T}", f"{TB}/2024/{T}")
    assert ort.main("lernen", str(ort.wurzel)) == 0
    assert ort.ereignisse("jahresordner") == []
    assert not hasattr(al, "jahresordner_aus_korrekturen")
    orte = [e["daten"]["wert"] for e in ort.ereignisse("bestaetigung") if e["daten"]["feld"] == "ort"]
    assert orte and orte[-1] == f"{TB}/2024"
    assert ort.main("lernen", str(ort.wurzel)) == 0
    assert ort.ereignisse("jahresordner") == []
    _nur_zahlen(capsys.readouterr().out)
