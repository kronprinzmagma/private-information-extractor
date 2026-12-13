"""Ereignisprotokoll und Register als Sicht (Plan 03-02b, Task 1). Nur erfundene Dateien in tmp."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

import ablage_benennen as ab
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_register as ar
import ablage_umzug as um
import lokal_aufbereiten as auf

GEHEIM = "Geheimname-Xylophon"
PROJEKT = Path(__file__).resolve().parent.parent


def _schreibe(wurzel: Path, rel: str, inhalt: bytes) -> Path:
    pfad = wurzel / rel
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(inhalt)
    return pfad


@pytest.fixture
def ablage(tmp_path, monkeypatch):
    """Erfundene, freigegebene Wurzel; Arbeitsbereich und Umzugsbereich in tmp."""
    wurzel = tmp_path / f"Ablage-{GEHEIM}"
    _schreibe(wurzel, f"02_Bank-{GEHEIM}/Konto-{GEHEIM}.pdf", b"bank-1")
    _schreibe(wurzel, f"02_Bank-{GEHEIM}/Scan_20190101.pdf", b"bank-2")
    _schreibe(wurzel, f"05_Wohnen-{GEHEIM}/Miete.pdf", b"miete")
    liste = tmp_path / "freigabe.yaml"
    liste.write_text(f"freigegeben:\n  - {json.dumps(str(wurzel))}\n", encoding="utf-8")
    liste.chmod(0o600)
    monkeypatch.setattr(af, "FREIGABE", liste)
    basis = tmp_path / "lokal" / "ablage"
    umzug = tmp_path / "lokal" / "umzug"
    monkeypatch.setattr(auf, "ARBEIT_ABLAGE", basis)
    monkeypatch.setattr(um, "ARBEIT", umzug)
    wurzel = Path(os.path.realpath(wurzel))
    bereich = af.arbeitsbereich(wurzel, basis)
    return wurzel, bereich, umzug


def _nachgetragen(wurzel: Path, bereich: Path, umzug: Path) -> list[dict]:
    um.inventar(wurzel, umzug)
    ae.nachtragen(bereich, umzug)
    return ae.lies(bereich)[0]


def _arten(liste: list[dict], art: str) -> list[dict]:
    return [e for e in liste if e["art"] == art]


# --- Schreiber ---------------------------------------------------------------------------------------------------

def test_schreiber_haengt_einzeln_an_und_schliesst_ab(ablage):
    _wurzel, bereich, _umzug = ablage
    with ae.Schreiber(bereich, bereich.name, "test", {"zahl": 1}, modell="erfunden:1b") as s:
        ids = [s.schreibe("messung", {"sha256": "a" * 64, "urteil": "sauber", "seiten": 1}) for _ in range(3)]
    (segment,) = (bereich / ae.ORDNER).glob("*.jsonl")
    assert stat.S_IMODE(segment.stat().st_mode) == 0o400
    assert re.fullmatch(rf"\d+-{s.lauf}\.jsonl", segment.name)
    liste, zahlen = ae.lies(bereich)
    assert [e["art"] for e in liste] == ["lauf", "messung", "messung", "messung", "lauf_ende"]
    assert [e["id"] for e in liste[1:4]] == ids and len({e["id"] for e in liste}) == 5
    for e in liste:
        assert e["v"] == 1 and e["wurzel_id"] == bereich.name and e["lauf"] == s.lauf
        assert re.fullmatch(r"[0-9a-f]{12}", e["codestand"]) and e["modell"] == "erfunden:1b"
        assert isinstance(e["ns"], int) and e["zeit"]
    assert liste[0]["daten"] == {"befehl": "test", "angaben": {"zahl": 1}}
    assert liste[-1]["daten"]["vollstaendig"] is True and liste[-1]["daten"]["zahlen"] == {"messung": 3}
    assert not zahlen["abgeschnitten"]
    with pytest.raises(ValueError), ae.Schreiber(bereich, bereich.name, "test") as s2:
        s2.schreibe("gibt-es-nicht", {})


def test_codestand_haengt_an_den_quellen(tmp_path, monkeypatch):
    erst = ae.codestand()
    assert re.fullmatch(r"[0-9a-f]{12}", erst) and ae.codestand() == erst
    kopie = tmp_path / "projekt"
    kopie.mkdir()
    for name in ae.CODESTAND_DATEIEN:
        if (PROJEKT / name).is_file():
            (kopie / name).parent.mkdir(exist_ok=True)           # `werkzeuge/…` (03-05l)
            (kopie / name).write_bytes((PROJEKT / name).read_bytes())
    monkeypatch.setattr(ae, "PROJEKT", kopie)
    assert ae.codestand() == erst
    (kopie / "lokal_text.py").write_text("# geaendert\n")
    assert ae.codestand() != erst


def test_abgeschnittene_letzte_zeile_und_fremde_wurzel(ablage):
    _wurzel, bereich, _umzug = ablage
    with ae.Schreiber(bereich, bereich.name, "test") as s:
        s.schreibe("messung", {"sha256": "b" * 64, "urteil": "keine", "seiten": 0})
    (segment,) = (bereich / ae.ORDNER).glob("*.jsonl")
    segment.chmod(0o600)
    with segment.open("a", encoding="ascii") as f:
        f.write('{"v": 1, "id": "abgebro')
    liste, zahlen = ae.lies(bereich)
    assert len(liste) == 3 and zahlen["abgeschnitten"] == 1
    unbekannt = dict(liste[1], id="c" * 32, art="kuenftige_art")
    with segment.open("a", encoding="ascii") as f:
        f.write("\n" + json.dumps(unbekannt) + "\n")
    with pytest.raises(af.Abbruch):                           # kaputte Zeile mitten im Segment
        ae.lies(bereich)
    segment.write_text("".join(json.dumps(e) + "\n" for e in [*liste, unbekannt]), encoding="ascii")
    liste, zahlen = ae.lies(bereich)
    assert len(liste) == 3 and zahlen["unbekannt"] == 1
    with ae.Schreiber(bereich, "f" * 16, "test"):
        pass
    with pytest.raises(af.Abbruch):
        ae.lies(bereich)


ZWEI_SCHREIBER = textwrap.dedent("""
    import sys
    from pathlib import Path
    sys.path.insert(0, {projekt!r})
    import ablage_ereignisse as ae
    bereich = Path(sys.argv[1])
    Path(sys.argv[2]).touch()
    while not Path(sys.argv[3]).exists():
        pass
    with ae.Schreiber(bereich, bereich.name, "zwei") as s:
        for i in range(200):
            s.schreibe("messung", {{"sha256": "%064x" % i, "urteil": "sauber", "seiten": i}})
""")


def test_zwei_schreiber_verlieren_nichts(ablage, tmp_path):
    _wurzel, bereich, _umzug = ablage
    skript = tmp_path / "schreiber.py"
    skript.write_text(ZWEI_SCHREIBER.format(projekt=str(PROJEKT)))
    los = tmp_path / "los"
    prozesse = [subprocess.Popen([sys.executable, str(skript), str(bereich), str(tmp_path / f"bereit{i}"), str(los)])
                for i in range(2)]
    while not all((tmp_path / f"bereit{i}").exists() for i in range(2)):
        pass
    los.touch()
    assert [p.wait(timeout=120) for p in prozesse] == [0, 0]
    liste, _zahlen = ae.lies(bereich)
    assert len(_arten(liste, "messung")) == 400 and len(liste) == 404
    assert len({e["id"] for e in liste}) == 404
    assert len(list((bereich / ae.ORDNER).glob("*.jsonl"))) == 2


# --- Inventar und Exemplare -----------------------------------------------------------------------------------

def test_inventar_import_mit_exemplaren_und_unveraenderlicher_kopie(ablage):
    wurzel, bereich, umzug = ablage
    liste = _nachgetragen(wurzel, bereich, umzug)
    (stand,) = _arten(liste, "inventarstand")
    roh = (umzug / "inventar.json").read_bytes()
    sha = hashlib.sha256(roh).hexdigest()
    assert stand["daten"]["sha256"] == sha and stand["import"] == {"quelle": "inventar", "schluessel": sha}
    kopie = bereich / "inventare" / f"{sha}.json"
    assert kopie.read_bytes() == roh and stat.S_IMODE(kopie.stat().st_mode) == 0o400
    neu = _arten(liste, "exemplar_neu")
    assert sorted(e["daten"]["pfad"] for e in neu) == sorted([
        f"02_Bank-{GEHEIM}/Konto-{GEHEIM}.pdf", f"02_Bank-{GEHEIM}/Scan_20190101.pdf", f"05_Wohnen-{GEHEIM}/Miete.pdf"])
    for e in neu:
        d = e["daten"]
        assert re.fullmatch(r"[0-9a-f]{32}", d["exemplar"]) and d["ino"] == os.lstat(wurzel / d["pfad"]).st_ino
        assert d["sha256"] == hashlib.sha256((wurzel / d["pfad"]).read_bytes()).hexdigest() and d["groesse"] > 0
    namen = _arten(liste, "name")
    assert {e["daten"]["herkunft"] for e in namen} == {"alt"} and len(namen) == 3
    # Dieselbe Inventardatei nochmals: kein zweites Ereignis (nur Schutz gegen doppelten Import).
    ae.nachtragen(bereich, umzug)
    assert len(_arten(ae.lies(bereich)[0], "inventarstand")) == 1


def test_jeder_inventarlauf_ist_ein_eigenes_ereignis(ablage):
    wurzel, bereich, umzug = ablage
    _nachgetragen(wurzel, bereich, umzug)
    liste = _nachgetragen(wurzel, bereich, umzug)          # Wurzel unveraendert
    staende = _arten(liste, "inventarstand")
    assert len(staende) == 2 and staende[0]["id"] != staende[1]["id"]
    assert len(_arten(liste, "exemplar_neu")) == 3          # unveraendert: keine neuen Exemplare


def test_finder_aenderungen_je_exemplar(ablage):
    wurzel, bereich, umzug = ablage
    bank, wohnen = wurzel / f"02_Bank-{GEHEIM}", wurzel / f"05_Wohnen-{GEHEIM}"
    vorher = {e["daten"]["pfad"]: e["daten"]["exemplar"] for e in _arten(_nachgetragen(wurzel, bereich, umzug),
                                                                         "exemplar_neu")}
    (bank / f"Konto-{GEHEIM}.pdf").rename(bank / "Bank-Kontoauszug-20240131.pdf")      # umbenannt
    (bank / "Scan_20190101.pdf").rename(wohnen / "Scan_20190101.pdf")                  # nur verschoben
    (wohnen / "Miete.pdf").write_bytes(b"miete-neu")                                     # Inhalt geaendert
    _schreibe(wurzel, f"05_Wohnen-{GEHEIM}/Neu.pdf", b"neu")                             # neu
    liste = _nachgetragen(wurzel, bereich, umzug)
    orte = {e["daten"]["exemplar"]: e["daten"] for e in _arten(liste, "exemplar_ort")}
    konto = vorher[f"02_Bank-{GEHEIM}/Konto-{GEHEIM}.pdf"]
    scan = vorher[f"02_Bank-{GEHEIM}/Scan_20190101.pdf"]
    assert orte[konto]["wie"] == "extern" and orte[konto]["eindeutig"] is True
    assert orte[konto]["neu"] == f"02_Bank-{GEHEIM}/Bank-Kontoauszug-20240131.pdf"
    assert orte[scan] == {**orte[scan], "wie": "extern", "eindeutig": True,
                          "neu": f"05_Wohnen-{GEHEIM}/Scan_20190101.pdf"}
    nutzer = [e["daten"] for e in _arten(liste, "name") if e["daten"]["herkunft"] == "nutzer"]
    assert nutzer == [{"exemplar": konto, "name": "Bank-Kontoauszug-20240131.pdf", "herkunft": "nutzer",
                     "wie": "extern", "eindeutig": True}]
    (inhalt,) = _arten(liste, "exemplar_inhalt")
    assert inhalt["daten"]["exemplar"] == vorher[f"05_Wohnen-{GEHEIM}/Miete.pdf"]
    assert inhalt["daten"]["alt_sha"] == hashlib.sha256(b"miete").hexdigest()
    assert inhalt["daten"]["neu_sha"] == hashlib.sha256(b"miete-neu").hexdigest()
    assert [e["daten"]["pfad"] for e in _arten(liste, "exemplar_neu")][-1] == f"05_Wohnen-{GEHEIM}/Neu.pdf"
    (wohnen / "Neu.pdf").unlink()
    liste = _nachgetragen(wurzel, bereich, umzug)
    (fehlt,) = _arten(liste, "exemplar_fehlt")
    assert fehlt["daten"]["pfad"] == f"05_Wohnen-{GEHEIM}/Neu.pdf"
    aktuell = {x["exemplar"]: x for x in ae.exemplare(liste).values() if not x["fehlt"]}
    assert aktuell[konto]["name"] == "Bank-Kontoauszug-20240131.pdf" and aktuell[konto]["herkunft"] == "nutzer"
    assert len(aktuell) == 3


def _ohne_ino(umzug: Path) -> None:
    inv = json.loads((umzug / "inventar.json").read_text(encoding="ascii"))
    for d in inv["dateien"]:
        d.pop("ino", None)
    (umzug / "inventar.json").write_text(json.dumps(inv), encoding="ascii")


@pytest.mark.parametrize("mit_ino", [False, True])
def test_mehrdeutige_finder_aenderung_ohne_herkunft_nutzer(ablage, mit_ino):
    wurzel, bereich, umzug = ablage
    _schreibe(wurzel, f"05_Wohnen-{GEHEIM}/Kopie.pdf", b"bank-1")      # zweites Exemplar desselben Inhalts
    _nachgetragen(wurzel, bereich, umzug)
    bank, wohnen = wurzel / f"02_Bank-{GEHEIM}", wurzel / f"05_Wohnen-{GEHEIM}"
    (bank / f"Konto-{GEHEIM}.pdf").rename(bank / "Eins.pdf")
    (wohnen / "Kopie.pdf").rename(wohnen / "Zwei.pdf")
    um.inventar(wurzel, umzug)
    if not mit_ino:
        _ohne_ino(umzug)
    ae.nachtragen(bereich, umzug)
    liste = ae.lies(bereich)[0]
    nutzer = [e for e in _arten(liste, "name") if e["daten"]["herkunft"] == "nutzer"]
    if mit_ino:
        orte = _arten(liste, "exemplar_ort")
        assert len(orte) == 2 and all(e["daten"]["wie"] == "extern" and e["daten"]["eindeutig"] for e in orte)
        assert sorted(e["daten"]["name"] for e in nutzer) == ["Eins.pdf", "Zwei.pdf"]
    else:
        assert not nutzer and not _arten(liste, "exemplar_ort")
        assert len(_arten(liste, "exemplar_fehlt")) == 2
        mehrdeutig = [e for e in _arten(liste, "exemplar_neu") if e["daten"].get("mehrdeutig")]
        assert sorted(e["daten"]["pfad"].rsplit("/", 1)[1] for e in mehrdeutig) == ["Eins.pdf", "Zwei.pdf"]


# --- Register als Sicht ------------------------------------------------------------------------------------------

def test_register_tabellen_sind_unveraenderlich(ablage):
    _wurzel, bereich, _umzug = ablage
    conn = ar.oeffne(ar.register_fuer(bereich))
    assert stat.S_IMODE(ar.register_fuer(bereich).stat().st_mode) == 0o600
    assert "ereignis" in ar.TABELLEN and len(ar.TABELLEN) > 5
    for tabelle in ar.TABELLEN:
        conn.execute(f"INSERT INTO {tabelle} (id) VALUES ('x')")
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute(f"UPDATE {tabelle} SET id = 'y'")
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute(f"DELETE FROM {tabelle}")
    conn.close()


def test_aktualisiere_traegt_nur_neues_nach(ablage):
    wurzel, bereich, umzug = ablage
    liste = _nachgetragen(wurzel, bereich, umzug)
    conn = ar.oeffne(ar.register_fuer(bereich))
    assert ar.aktualisiere(conn, bereich)["neu"] == 0                # `nachtragen` hat schon nachgefuehrt
    anzahl = conn.execute("SELECT COUNT(*) FROM ereignis").fetchone()[0]
    assert anzahl == len(liste)
    aktuell = sorted(ar.aktuelle_exemplare(conn), key=lambda x: x["pfad"])
    assert [(x["pfad"], x["herkunft"]) for x in aktuell] == [
        (f"02_Bank-{GEHEIM}/Konto-{GEHEIM}.pdf", "alt"), (f"02_Bank-{GEHEIM}/Scan_20190101.pdf", "alt"),
        (f"05_Wohnen-{GEHEIM}/Miete.pdf", "alt")]
    assert all(x["name"] == x["pfad"].rsplit("/", 1)[1] and len(x["sha256"]) == 64 for x in aktuell)


def test_neu_aufbauen_ergibt_dieselbe_ganze_historie(ablage):
    wurzel, bereich, umzug = ablage
    _schreibe(wurzel, f"05_Wohnen-{GEHEIM}/Kopie.pdf", b"bank-1")
    _nachgetragen(wurzel, bereich, umzug)
    bank, wohnen = wurzel / f"02_Bank-{GEHEIM}", wurzel / f"05_Wohnen-{GEHEIM}"
    (bank / "Scan_20190101.pdf").rename(bank / "Bank-Brief-20190101.pdf")
    _nachgetragen(wurzel, bereich, umzug)
    (bank / f"Konto-{GEHEIM}.pdf").rename(bank / "Eins.pdf")
    (wohnen / "Kopie.pdf").rename(wohnen / "Zwei.pdf")
    um.inventar(wurzel, umzug)
    _ohne_ino(umzug)
    ae.nachtragen(bereich, umzug)
    conn = ar.oeffne(ar.register_fuer(bereich))
    laufend = ar.historie(conn)
    conn.close()
    assert sum(len(z) for z in laufend.values()) > 20
    ar.neu_aufbauen(bereich)
    conn = ar.oeffne(ar.register_fuer(bereich))
    assert ar.historie(conn) == laufend
    conn.close()
    (alt,) = (bereich / "verlauf").glob("register-*.db")
    assert alt.stat().st_size > 0 and not (bereich / "register.neu.db").exists()


# --- stand -------------------------------------------------------------------------------------------------------

def test_stand_zeigt_nur_zahlen_je_themenordner(ablage, capsys):
    wurzel, bereich, umzug = ablage
    um.inventar(wurzel, umzug)
    assert ab.main(["--umzug", str(umzug), "stand", str(wurzel)]) == 0
    aus = capsys.readouterr().out
    assert GEHEIM not in aus and str(wurzel) not in aus
    assert "Ordner 1: exemplare=2" in aus and "Ordner 2: exemplare=1" in aus and "exemplare=3" in aus
    assert len(_arten(ae.lies(bereich)[0], "exemplar_neu")) == 3


# --- Stufen ohne Trennen und Zusammenfuehren (Plan 03-05b) ------------------------------------------------------

FUENF = ("vorsortieren", "lesen", "bewerten", "nachbessern", "einteilen")


def test_position_fertiges_dokument_ohne_trennstufe():
    for stufen in (auf.STUFEN, FUENF):
        assert ae._position(stufen, "") == len(stufen)             # fertig: hinter der letzten Stufe, kein ValueError
        assert ae._position(stufen, "unbekannt") == len(stufen)
        for nr, stufe in enumerate(stufen):
            assert ae._position(stufen, stufe) == nr
    assert ae._ergebnis("trennen", {"trennung": "getrennt"}) == ""


def test_haken_ignoriert_trennschluessel(ablage):
    wurzel, bereich, _umzug = ablage
    ordner = Path(os.path.realpath(wurzel / f"02_Bank-{GEHEIM}"))
    a, b = "a" * 64, "b" * 64
    fertig = {"pfad": "x.pdf", "gruppe": "lesbar", "offen": "", "seiten": [], "urteil": "sauber",
              "einteilung": "dokument", "schrift": "gedruckt", "einteilung_fehlt": False}
    with auf.arbeitsort(ordner, bereich):
        teile = bereich / "getrennt" / auf.kennung(ordner) / "stapel-aaaaaaaa"
        teile.mkdir(parents=True)
        (teile / "stapel-teil1.pdf").write_bytes(b"teil-1")
        (teile / "stapel-teil2.pdf").write_bytes(b"teil-2")
        zusammen = bereich / "zusammengefuehrt" / auf.kennung(ordner) / "vertrag-12345678"
        zusammen.mkdir(parents=True)
        (zusammen / "vertrag-12345678.pdf").write_bytes(b"vertrag")
        doks = {a: dict(fertig), b: dict(fertig)}
        auf.sichere_stand(ordner, {"schema": auf.SCHEMA_STAND, "dokumente": json.loads(json.dumps(doks))})
        with ae.Schreiber(bereich, bereich.name, "test") as s, \
                auf.mit_ereignis_haken(ae.StufenHaken(s, bereich, ordner)):
            doks[a].update(trennung="getrennt", trenn_ordner="stapel-aaaaaaaa")
            doks[b].update(trennung="markiert")
            bericht = {"status": "zusammengefuehrt", "ordner": "vertrag-12345678", "quellen": [{"sha": a}, {"sha": b}]}
            auf.sichere_stand(ordner, {"schema": auf.SCHEMA_STAND, "dokumente": json.loads(json.dumps(doks)),
                                       "zusammenfuehren": {"abgelegt": ["vertrag-12345678"], "berichte": [bericht]}})
    liste = ae.lies(bereich)[0]
    assert not _arten(liste, "beziehung")
    assert not [e for e in _arten(liste, "stufe") if e["daten"]["stufe"] in ("trennen", "zusammenfuehren")]
    assert sorted(p.name for p in teile.iterdir()) == ["stapel-teil1.pdf", "stapel-teil2.pdf"]
    assert (zusammen / "vertrag-12345678.pdf").read_bytes() == b"vertrag"
