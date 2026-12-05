"""Stufen als Ereignisse, Messungen, Merkmal-Revision, stand und stand.html (Plan 03-02b, Task 2).

Nur erfundene Dateien in tmp; Vision ist eine Attrappe, das Modell ersetzt.
"""

# ruff: noqa: F811 - Fixtures aus tests.test_ablage_benennen werden als Parameter benutzt

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import stat
from pathlib import Path

import pytest

import ablage_benennen as ab
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_register as ar
import ablage_umzug as um
import lokal_aufbereiten as auf
from tests.test_ablage_benennen import (  # noqa: F401 - Fixtures
    _kennung,
    _textpdf,
    ablage,
    freigabe,
    vision_fuer,
)
from tests.test_lokal_aufbereiten import BRIEF, GEHEIM, _stapel, braucht_gs, modell  # noqa: F401


def _stufen(liste, sha=None):
    return [e for e in liste if e["art"] == "stufe" and (sha is None or e["daten"]["sha256"] == sha)]


@pytest.fixture
def haken_ort(ablage):
    """Themenordner, Arbeitsbereich und ein leerer Stand, ohne Rendern."""
    wurzel, basis = ablage
    ordner = Path(os.path.realpath(wurzel / f"02_Bank-{GEHEIM}"))
    bereich = af.arbeitsbereich(wurzel, basis)
    return ordner, bereich


def _eintrag(**werte):
    basis = {"pfad": "x.pdf", "gruppe": "", "offen": "vorsortieren", "seiten": [], "urteil": "", "einteilung": "",
             "schrift": "", "einteilung_fehlt": False}
    return {**basis, **werte}


def _sichere(ordner, dokumente, **mehr):
    auf.sichere_stand(ordner, {"schema": auf.SCHEMA_STAND, "dokumente": json.loads(json.dumps(dokumente)), **mehr})


A, B = "a" * 64, "b" * 64


def test_haken_schreibt_uebergaenge_uebersprungenes_und_wiederholungen(haken_ort):
    ordner, bereich = haken_ort
    with auf.arbeitsort(ordner, bereich), ae.Schreiber(bereich, bereich.name, "test") as s, \
            auf.mit_ereignis_haken(ae.StufenHaken(s, bereich, ordner)):
        doks = {A: _eintrag(gruppe="lesbar", offen="lesen")}
        _sichere(ordner, doks)
        doks[A]["offen"] = "bewerten"
        _sichere(ordner, doks)
        doks[A].update(offen="einteilen", urteil="sauber")
        _sichere(ordner, doks)
        doks[A].update(offen="", einteilung="dokument", schrift="gedruckt")
        doks[B] = _eintrag(gruppe="leer", offen="")
        _sichere(ordner, doks)
        _sichere(ordner, doks)                                 # nichts geaendert: kein Ereignis
        doks[A]["offen"] = "bewerten"                          # Ruecksetzen: kein Ereignis ...
        _sichere(ordner, doks)
        doks[A]["offen"] = "einteilen"                         # ... aber die Wiederholung
        _sichere(ordner, doks)
    liste = ae.lies(bereich)[0]
    assert [(e["daten"]["stufe"], e["daten"]["ergebnis"]) for e in _stufen(liste, A)] == [
        ("vorsortieren", "lesbar"), ("lesen", "gelesen"), ("bewerten", "sauber"), ("nachbessern", "uebersprungen"),
        ("einteilen", {"einteilung": "dokument", "schrift": "gedruckt"}), ("bewerten", "sauber"),
        ("nachbessern", "uebersprungen")]
    assert [(e["daten"]["stufe"], e["daten"]["ergebnis"]) for e in _stufen(liste, B)] == [
        ("vorsortieren", "leer"), *((s, "uebersprungen") for s in ("lesen", "bewerten", "nachbessern", "einteilen"))]
    bewerten = [e for e in _stufen(liste, A) if e["daten"]["stufe"] == "bewerten"]
    assert bewerten[0]["id"] != bewerten[1]["id"]
    (lesen,) = [e for e in _stufen(liste, A) if e["daten"]["stufe"] == "lesen"]
    assert bewerten[0]["daten"]["eingaben"]["lesen"] == lesen["id"]
    assert all(e["codestand"] == ae.codestand() for e in _stufen(liste))


def test_ohne_haken_nichts_und_ereignis_vor_dem_stand(haken_ort, monkeypatch):
    ordner, bereich = haken_ort
    with auf.arbeitsort(ordner, bereich):
        _sichere(ordner, {A: _eintrag(gruppe="lesbar", offen="lesen")})
    assert not _stufen(ae.lies(bereich)[0])
    (bereich / "stand.json").unlink()

    def kaputt(*_a, **_k):
        raise OSError(28, "voll")

    with auf.arbeitsort(ordner, bereich), ae.Schreiber(bereich, bereich.name, "test") as s:
        monkeypatch.setattr(s, "schreibe", kaputt)
        with auf.mit_ereignis_haken(ae.StufenHaken(s, bereich, ordner)), pytest.raises(OSError):
            _sichere(ordner, {A: _eintrag(gruppe="lesbar", offen="lesen")})
    assert not (bereich / "stand.json").exists()


def test_alte_trennbeziehungen_bleiben_lesbar(ablage, capsys):
    """Ereignisse aus der Trennzeit (Stufe trennen, Beziehungen getrennt/zusammengefuehrt) bleiben im Register und
    ueberstehen den Wiederaufbau (03-05b, T-03-50)."""
    wurzel, basis = ablage
    bank = wurzel / f"02_Bank-{GEHEIM}"
    bank.mkdir(parents=True, exist_ok=True)
    (bank / "scan_0007.pdf").write_bytes(b"%PDF scan")
    um.inventar(wurzel, um.ARBEIT)
    bereich = af.arbeitsbereich(wurzel, basis)
    sha = hashlib.sha256(b"%PDF scan").hexdigest()
    teil, vertrag = hashlib.sha256(b"teil-1").hexdigest(), hashlib.sha256(b"vertrag").hexdigest()
    with ae.Schreiber(bereich, bereich.name, "aufbereiten") as s:      # so schrieb der Haken in der Trennzeit
        s.schreibe("stufe", {"sha256": sha, "stufe": "trennen", "ergebnis": "getrennt", "eingaben": {}})
        for art, neu in (("getrennt", teil), ("zusammengefuehrt", vertrag)):
            s.schreibe("beziehung", {"art": art, "alt": {"sha256": sha, "exemplar": None},
                                     "neu": {"sha256": neu, "exemplar": None}})
    assert ab.main(["stand", str(wurzel)]) == 0
    aus = capsys.readouterr().out
    assert "trennen" not in aus and GEHEIM not in aus
    html = (bereich / "stand.html").read_text(encoding="utf-8")
    assert "getrennt: " in html and "zusammengefuehrt: " in html
    conn = ar.oeffne(ar.register_fuer(bereich))
    vorher = ar.historie(conn)
    conn.close()
    ar.neu_aufbauen(bereich)
    conn = ar.oeffne(ar.register_fuer(bereich))
    try:
        assert ar.historie(conn) == vorher
        assert sorted(b["daten"]["art"] for b in ar.ereignisse(conn, ("beziehung",))) == ["getrennt",
                                                                                         "zusammengefuehrt"]
        assert ar.stufen_je_inhalt(conn)[sha]["trennen"][0]["daten"]["ergebnis"] == "getrennt"
    finally:
        conn.close()


def test_messen_schreibt_messungen_je_lauf(ablage):
    wurzel, basis = ablage
    _textpdf(wurzel / f"02_Bank-{GEHEIM}" / "brief.pdf", BRIEF)
    assert ab.main(["messen", str(wurzel)]) == 0
    assert ab.main(["messen", str(wurzel)]) == 0
    messungen = [e for e in ae.lies(basis / _kennung(wurzel))[0] if e["art"] == "messung"]
    assert len(messungen) == 2 and messungen[0]["id"] != messungen[1]["id"]
    assert messungen[0]["daten"] == {"sha256": hashlib.sha256((wurzel / f"02_Bank-{GEHEIM}" / "brief.pdf")
                                                              .read_bytes()).hexdigest(),
                                     "urteil": "sauber", "seiten": 1}


def test_merkmal_veraltet_mit_neuer_eingabe(haken_ort):
    _ordner, bereich = haken_ort
    with ae.Schreiber(bereich, bereich.name, "test") as s:
        lesen = s.schreibe("stufe", {"sha256": A, "stufe": "lesen", "ergebnis": "gelesen", "eingaben": {}})
        merkmal = s.schreibe("merkmal", {"sha256": A, "fassung": "v1", "eingaben": {"lesen": lesen},
                                         "daten": {"zahlen": [1, 2]}})
    conn = ar.oeffne(ar.register_fuer(bereich))
    ar.aktualisiere(conn, bereich)
    aktuell = ar.merkmal_aktuell(conn, A, "v1")
    assert aktuell["id"] == merkmal and aktuell["daten"]["daten"] == {"zahlen": [1, 2]}
    assert ar.merkmal_aktuell(conn, A, "v2") is None
    with ae.Schreiber(bereich, bereich.name, "test") as s:
        s.schreibe("stufe", {"sha256": A, "stufe": "lesen", "ergebnis": "gelesen", "eingaben": {}})
    ar.aktualisiere(conn, bereich)
    assert ar.merkmal_aktuell(conn, A, "v1") is None
    assert conn.execute("SELECT COUNT(*) FROM e_merkmal").fetchone()[0] == 1
    conn.close()


def test_nachtragen_scheitert_ohne_traceback(ablage, monkeypatch, capsys):
    wurzel, basis = ablage
    _textpdf(wurzel / f"02_Bank-{GEHEIM}" / "brief.pdf", BRIEF)

    def kaputt(*_a, **_k):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(ar, "aktualisiere", kaputt)
    assert ab.main(["messen", str(wurzel)]) == 4
    aus = capsys.readouterr().out
    assert "Register: nicht nachgetragen" in aus and "Traceback" not in aus and GEHEIM not in aus
    assert [e for e in ae.lies(basis / _kennung(wurzel))[0] if e["art"] == "messung"]
    monkeypatch.undo()


@braucht_gs
def test_aufbereiten_stufen_stand_und_seite(ablage, vision_fuer, capsys):
    wurzel, basis = ablage
    bank = wurzel / f"02_Bank-{GEHEIM}"
    _stapel(bank, vision_fuer(wurzel), f"brief-{GEHEIM}.pdf", BRIEF)
    um.inventar(wurzel, um.ARBEIT)
    assert ab.main(["aufbereiten", str(wurzel), "--ordner", bank.name]) == 0
    bereich = basis / _kennung(wurzel)
    stufen = _stufen(ae.lies(bereich)[0])
    assert [e["daten"]["stufe"] for e in stufen] == ["vorsortieren", "lesen", "bewerten", "nachbessern", "einteilen"]
    assert stufen[3]["daten"]["ergebnis"] == "uebersprungen"
    capsys.readouterr()
    assert ab.main(["stand", str(wurzel)]) == 0
    aus = capsys.readouterr().out
    assert GEHEIM not in aus
    assert "Ordner 1: exemplare=1 vorsortieren=1 lesen=1 bewerten=1 nachbessern=1 einteilen=1\n" in aus
    assert "Ordner 1 fehlt: vorsortieren=0 lesen=0 bewerten=0 nachbessern=0 einteilen=0" in aus
    seite = bereich / "stand.html"
    assert stat.S_IMODE(seite.stat().st_mode) == 0o600
    html = seite.read_text(encoding="utf-8")
    assert "default-src 'none'" in html and "<script" not in html.lower() and "<details>" in html
    assert f"brief-{GEHEIM}.pdf" in html and "einteilen" in html and ae.codestand() in html
    conn = ar.oeffne(ar.register_fuer(bereich))
    vorher = ar.historie(conn)
    conn.close()
    ar.register_fuer(bereich).unlink()
    assert ab.main(["stand", str(wurzel)]) == 0
    assert capsys.readouterr().out.splitlines()[1:] == aus.splitlines()[1:]
    conn = ar.oeffne(ar.register_fuer(bereich))
    nachher = ar.historie(conn)
    conn.close()
    # Die zweite Abfrage hat nur ein weiteres Nachtragen (lauf, lauf_ende) geschrieben; der Rest ist gleich.
    assert {k: v for k, v in nachher.items() if not k.startswith(("e_lauf", "ereignis"))} == \
        {k: v for k, v in vorher.items() if not k.startswith(("e_lauf", "ereignis"))}


def test_rohlesung_im_register(ablage):
    """03-05s: die Arten `rohlesung` und `datumskandidaten` haben Spalten und ueberstehen den Wiederaufbau."""
    wurzel, basis = ablage
    (wurzel / "02_Bank").mkdir(parents=True, exist_ok=True)
    (wurzel / "02_Bank" / "scan_0001.pdf").write_bytes(b"%PDF scan")
    um.inventar(wurzel, um.ARBEIT)
    bereich = af.arbeitsbereich(wurzel, basis)
    sha = hashlib.sha256(b"%PDF scan").hexdigest()
    assert {"rohlesung", "datumskandidaten"} <= set(ae.ARTEN) and {"rohlesung", "datumskandidaten"} <= set(ar.FELDER)
    with ae.Schreiber(bereich, bereich.name, "aufbereiten") as s:
        s.schreibe("rohlesung", {"sha256": sha, "seite": 1, "leser": "tesseract", "version": "erfunden", "dpi": 170,
                                 "vorverarbeitung": "otsu", "zweck": "aufbereiten", "datei": "lesungen/x.json.gz",
                                 "datei_sha256": "0" * 64, "woerter": 3, "konfidenz_mittel": 0.9, "gewaehlt": True})
    ar.neu_aufbauen(bereich)
    conn = ar.oeffne(ar.register_fuer(bereich))
    try:
        [e] = ar.ereignisse(conn, ("rohlesung",))
        assert e["daten"]["zweck"] == "aufbereiten"
    finally:
        conn.close()
    assert len(ae.Sicht(ae.lies(bereich)[0]).rohlesungen(sha)) == 1
