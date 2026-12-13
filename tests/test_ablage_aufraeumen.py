"""Leere alte Ordner rueckholbar entfernen (Plan 03-05m Task 2, 03-SOLL 13, ersetzt E-16).

Nach der Kette entfernt `durchlauf` die Ordner im Umfang, in denen ein Dokument der Menge lag (oder die alte
Sonderordner sind) und die jetzt leer sind; eine `.DS_Store` darin wird mit der Journalzeile `finder_rest` entfernt
(Regel aus 05v), sonst wird nichts geloescht. Je Ordner die Journalzeile `ordner_entfernt` vor `rmdir` und das
Ereignis `altordner_entfernt`; `zurueck --lauf` legt die Ordner wieder an. Nur erfundene Dateien in tmp, Modell
ersetzt.
"""

# ruff: noqa: F811 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import json
import os

import pytest

import ablage_anwenden as aa
import ablage_durchlauf as adl
import ablage_ereignisse as ae
import lokal_probe as lp
from tests.test_ablage_durchlauf import (BERGSICHT_NAME, GEHEIM, SEEBLICK_NAME, SEEBLICK_ORDNER, TALWIND_NAME,
                                         TALWIND_ORDNER, VERS, WOHNEN, Modell, aufbereitet, durchlauf,
                                         ereignisse, nur_zahlen)
from tests.test_ablage_durchlauf import ablage  # noqa: F401 - Fixture
from tests.test_lokal_aufbereiten import pdf, textseite

ZEILE = "Aufraeumen: entfernt="


def _scan(o, rel: str, wort: str) -> None:
    (o.wurzel / rel).parent.mkdir(parents=True, exist_ok=True)
    pdf(o.wurzel / rel, textseite([wort, "Police", "erfunden"]))
    aufbereitet(o, rel, wort)


def _journalzeilen(o) -> list[dict]:
    zeilen = []
    for datei in sorted(o.umzug.glob("journal-*.jsonl")):
        zeilen += [json.loads(z) for z in datei.read_text(encoding="ascii").splitlines() if z.strip()]
    return zeilen


def _aufraeumen_zeile(aus: str) -> str:
    (z,) = [z for z in aus.splitlines() if z.startswith(ZEILE)]
    return z


def _zwei_alte(o) -> None:
    """`alt-2019/` (mit `.DS_Store`) und `_unsicher/` leeren sich: beide Dokumente gehen an ihren Soll-Ort."""
    _scan(o, f"{VERS}/alt-2019/scan_0001.pdf", "Seeblick")
    (o.wurzel / VERS / "alt-2019" / ".DS_Store").write_bytes(b"\0finder")
    _scan(o, f"{VERS}/_unsicher/scan_0004.pdf", "Talwind")


def test_leere_ordner_entfernt_ds_store_journal(ablage, monkeypatch, capsys):
    _zwei_alte(ablage)
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    aus = capsys.readouterr().out
    assert (ablage.wurzel / VERS / SEEBLICK_ORDNER / SEEBLICK_NAME).is_file()
    assert (ablage.wurzel / WOHNEN / TALWIND_ORDNER / TALWIND_NAME).is_file()
    assert not (ablage.wurzel / VERS / "alt-2019").exists()
    assert not (ablage.wurzel / VERS / "_unsicher").exists()
    zeilen = _journalzeilen(ablage)
    rest = [z for z in zeilen if z.get("art") == "finder_rest"]
    assert [z["pfad"] for z in rest] == [f"{VERS}/alt-2019/.DS_Store"]
    assert sorted(z["pfad"] for z in zeilen if z.get("art") == "ordner_entfernt") == \
        sorted([f"{VERS}/alt-2019", f"{VERS}/_unsicher"])
    entfernt = {e["daten"]["pfad"]: e["daten"] for e in ereignisse(ablage, "altordner_entfernt")}
    assert set(entfernt) == {f"{VERS}/alt-2019", f"{VERS}/_unsicher"}
    assert entfernt[f"{VERS}/alt-2019"]["ds_store"] is True and entfernt[f"{VERS}/_unsicher"]["ds_store"] is False
    (lauf,) = ereignisse(ablage, "durchlauf")
    assert {d["durchlauf"] for d in entfernt.values()} == {lauf["id"]}
    assert _aufraeumen_zeile(aus) == "Aufraeumen: entfernt=2 bleibt=0"
    nur_zahlen(aus)
    assert "alt-2019" not in aus and "_unsicher" not in aus


def test_alte_sonderordner_entfernt(ablage, monkeypatch, capsys):
    """N-4: leere `_unsicher/` und `_nicht-erkannt/` im Umfang gehen weg, auch ohne Dokument der Menge;
    `_neu-einlesen/` (aktiver Auswahlordner) bleibt."""
    _scan(ablage, f"{VERS}/scan_0001.pdf", "Seeblick")
    (ablage.wurzel / VERS / "_unsicher").mkdir()
    (ablage.wurzel / VERS / "_unsicher" / ".DS_Store").write_bytes(b"\0finder")
    (ablage.wurzel / VERS / "_nicht-erkannt").mkdir()
    (ablage.wurzel / VERS / "_neu-einlesen").mkdir()
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert not (ablage.wurzel / VERS / "_unsicher").exists()
    assert not (ablage.wurzel / VERS / "_nicht-erkannt").exists()
    assert (ablage.wurzel / VERS / "_neu-einlesen").is_dir()
    assert _aufraeumen_zeile(capsys.readouterr().out) == "Aufraeumen: entfernt=2 bleibt=0"


def test_geschuetzte_ordner_bleiben(ablage, monkeypatch, capsys):
    """Bleiben: Ordner mit einer anderen (auch versteckten) Datei, die Wurzel, Themenordner, `98_Unklar`, ein Ordner
    unter `.fest`, ein leerer Ordner ohne Dokument der Menge, der Steuerordner."""
    _scan(ablage, f"{VERS}/alt/scan_0001.pdf", "Seeblick")
    (ablage.wurzel / VERS / "alt" / ".notiz").write_bytes(b"bleibt")
    _scan(ablage, f"{VERS}/scan_0002.pdf", "Bergsicht")               # → 98_Unklar/unsicher/
    (ablage.wurzel / VERS / "leer-ohne-dokument").mkdir()
    (ablage.wurzel / VERS / "Sammlung" / "leer").mkdir(parents=True)
    (ablage.wurzel / VERS / "Sammlung" / ".fest").write_bytes(b"")
    (ablage.wurzel / "01_Steuern" / "2024").mkdir(parents=True)
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert (ablage.wurzel / "98_Unklar" / "unsicher" / BERGSICHT_NAME).is_file()
    for rel in (f"{VERS}/alt", VERS, WOHNEN, "98_Unklar/unsicher", f"{VERS}/leer-ohne-dokument",
                f"{VERS}/Sammlung/leer", "01_Steuern/2024"):
        assert (ablage.wurzel / rel).is_dir(), rel
    assert (ablage.wurzel / VERS / "alt" / ".notiz").read_bytes() == b"bleibt"
    assert _aufraeumen_zeile(capsys.readouterr().out) == "Aufraeumen: entfernt=0 bleibt=1"
    assert not ereignisse(ablage, "altordner_entfernt")


def test_kein_entfernen_bei_soll_abweichung(ablage, monkeypatch, capsys):
    _zwei_alte(ablage)
    monkeypatch.setattr(lp, "frage", Modell())
    monkeypatch.setattr(aa, "soll_abweichungen", lambda g, wurzel: 1)
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 1
    assert (ablage.wurzel / VERS / "alt-2019" / ".DS_Store").is_file()
    assert not ereignisse(ablage, "altordner_entfernt")
    assert not [z for z in _journalzeilen(ablage) if z.get("art") in ("finder_rest", "ordner_entfernt")]


def test_ruecknahme_legt_ordner_an(ablage, monkeypatch, capsys):
    """`zurueck --lauf <Durchlauf>` legt die Ordner wieder an (ueber die Engine); `.DS_Store` kommt nicht zurueck."""
    _zwei_alte(ablage)
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    (lauf,) = ereignisse(ablage, "durchlauf")
    capsys.readouterr()
    assert ablage.main("zurueck", str(ablage.wurzel), "--lauf", lauf["id"], "--mit-abhaengigen") == 0
    assert (ablage.wurzel / VERS / "alt-2019" / "scan_0001.pdf").is_file()
    assert (ablage.wurzel / VERS / "_unsicher" / "scan_0004.pdf").is_file()
    assert not (ablage.wurzel / VERS / "alt-2019" / ".DS_Store").exists()
    (ruecknahme,) = ereignisse(ablage, "ruecknahme")
    entfernt = {e["id"] for e in ereignisse(ablage, "altordner_entfernt")}
    assert entfernt and entfernt <= set(ruecknahme["daten"]["erledigt"])
    nur_zahlen(capsys.readouterr().out)


def test_ruecknahme_legt_leeren_ordner_an(ablage, monkeypatch, capsys):
    """Ein alter Sonderordner ohne Dokument (nur `.DS_Store`) kommt bei `zurueck --lauf` leer zurueck."""
    _scan(ablage, f"{VERS}/scan_0001.pdf", "Seeblick")
    (ablage.wurzel / VERS / "_unsicher").mkdir()
    (ablage.wurzel / VERS / "_unsicher" / ".DS_Store").write_bytes(b"\0finder")
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert not (ablage.wurzel / VERS / "_unsicher").exists()
    (lauf,) = ereignisse(ablage, "durchlauf")
    assert ablage.main("zurueck", str(ablage.wurzel), "--lauf", lauf["id"], "--mit-abhaengigen") == 0
    assert (ablage.wurzel / VERS / "_unsicher").is_dir()
    assert os.listdir(ablage.wurzel / VERS / "_unsicher") == []


def test_absturz_beim_entfernen(ablage, monkeypatch, capsys):
    """Absturz zwischen Journalzeile und `rmdir`: der naechste gleiche Aufruf setzt fort, entfernt den Ordner, ohne
    Fehler und ohne eine Datei doppelt zu bewegen."""
    _zwei_alte(ablage)
    monkeypatch.setattr(lp, "frage", Modell())
    echt = os.rmdir

    def absturz(pfad, *argumente, **benannt):
        if str(pfad).endswith("alt-2019"):
            raise KeyboardInterrupt("eingeschleust")
        return echt(pfad, *argumente, **benannt)

    with monkeypatch.context() as m:
        m.setattr(os, "rmdir", absturz)
        with pytest.raises(KeyboardInterrupt):
            adl.durchlauf(ablage.wurzel, ablage.basis, ablage.umzug, ordner=VERS, sicherung=ablage.sichere(),
                          melde=lambda _z: None)
    assert (ablage.wurzel / VERS / "alt-2019").is_dir()
    gruppen = len(ereignisse(ablage, "gruppe"))
    capsys.readouterr()
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    aus = capsys.readouterr().out
    assert "Durchlauf: fortgesetzt=1" in aus
    assert not (ablage.wurzel / VERS / "alt-2019").exists()
    assert len(ereignisse(ablage, "gruppe")) == gruppen                 # nichts doppelt bewegt
    assert {e["daten"]["pfad"] for e in ereignisse(ablage, "altordner_entfernt")} == \
        {f"{VERS}/alt-2019", f"{VERS}/_unsicher"}
    nur_zahlen(aus)


def test_ereignisart_und_umkehr():
    import ablage_register as ar
    import ablage_zurueck as az

    assert "altordner_entfernt" in ae.ARTEN and "altordner_entfernt" in ar.FELDER
    assert "altordner_entfernt" in az.UMKEHR
    assert GEHEIM not in "altordner_entfernt"
