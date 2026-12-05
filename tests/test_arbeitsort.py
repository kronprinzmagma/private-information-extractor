"""Zentrale Pruefung vor jeder Verzeichnisanlage, ueber alle CLI-Einstiege (Plan 03-02a, Review D Befund 9).

Jeder Fall laeuft ueber `main(argv)` in tmp, mit Cloud-Attrappe und Freigabeliste in tmp; verglichen wird der
ganze Verzeichnisbaum vor und nach dem Aufruf. Nur erfundene Dateien.
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import ablage_benennen as ab
import ablage_freigabe as af
import ablage_umzug as um
import lokal_aufbereiten as auf
import lokal_benennen_kopien as lbk
import lokal_probe as lp

PROJEKT = Path(__file__).resolve().parent.parent
MODULE = ("ablage_freigabe.py", "ablage_benennen.py", "ablage_umzug.py", "lokal_aufbereiten.py", "lokal_probe.py",
          "lokal_benennen_kopien.py", "ablage_ereignisse.py", "ablage_register.py",
          "ablage_anwenden.py", "ablage_lernen.py", "ablage_doppelte.py",
          "ablage_verbessern.py", "ablage_entscheidung.py", "ablage_durchlauf.py", "ablage_referenz.py",
          "ablage_zurueck.py", "ablage_sicherung.py")
ERLAUBT = {("ablage_freigabe.py", "lege_arbeitsordner_an"), ("ablage_umzug.py", "_lege_eltern_an")}


def _baum(pfad: Path) -> set[str]:
    eintraege = set()
    for ordner, unter, namen in os.walk(pfad):
        for name in unter + namen:
            eintraege.add(os.path.relpath(os.path.join(ordner, name), pfad))
    return eintraege


@pytest.fixture
def ort(tmp_path, monkeypatch):
    """Cloud-Attrappe, freigegebene Wurzel mit Themenordner und ein Eingang ausserhalb von beiden."""
    cloud = tmp_path / "CloudStorage"
    (cloud / "Anbieter").mkdir(parents=True)
    monkeypatch.setattr(af, "CLOUD_ORDNER", (cloud,))
    wurzel = tmp_path / "ablage"
    (wurzel / "02_Bank").mkdir(parents=True)
    (wurzel / "02_Bank" / "brief.pdf").write_bytes(b"%PDF-1.4 erfunden")
    liste = tmp_path / "freigabe.yaml"
    liste.write_text(f"freigegeben:\n  - {json.dumps(str(wurzel))}\n", encoding="utf-8")
    liste.chmod(0o600)
    monkeypatch.setattr(af, "FREIGABE", liste)
    eingang = tmp_path / "eingang"
    eingang.mkdir()
    eingang_cloud = cloud / "Anbieter" / "eingang"
    eingang_cloud.mkdir()
    return {"cloud": cloud, "wurzel": wurzel, "eingang": eingang, "eingang_cloud": eingang_cloud}


def _phase02(modul, befehl):
    """argv-Bauer fuer die Einstiege aus Phase 02: (ordner, arbeit|None) -> argv."""
    def argv(ordner, arbeit):
        zusatz = ["--arbeit", str(arbeit)] if arbeit is not None else []
        return [*befehl, str(ordner), *zusatz]
    return modul, argv


EINSTIEGE_02 = {
    "aufbereiten-vorsortieren": _phase02(auf, ["vorsortieren"]),
    "aufbereiten-uebersicht": _phase02(auf, ["uebersicht"]),
    "probe": _phase02(lp, []),
    "probe-seite": _phase02(lp, ["seite"]),
    "kopien-benennen": _phase02(lbk, ["benennen"]),
    "kopien-lernen": _phase02(lbk, ["lernen"]),
    "kopien-pruefen": _phase02(lbk, ["pruefen"]),
}
EINSTIEGE_03 = {
    "umzug-inventar": (um, lambda w, a: ["--arbeit", str(a), "inventar", str(w)]),
    "benennen-messen": (ab, lambda w, a: ["--arbeit", str(a), "messen", str(w)]),
    "benennen-aufbereiten": (ab, lambda w, a: ["--arbeit", str(a), "aufbereiten", str(w), "--ordner", "02_Bank"]),
    "benennen-anleitung": (ab, lambda w, a: ["--arbeit", str(a), "vision-anleitung", str(w)]),
    "benennen-verbessern": (ab, lambda w, a: ["--arbeit", str(a), "verbessern", str(w), "--ordner", "02_Bank"]),
    "benennen-durchlauf": (ab, lambda w, a: ["--arbeit", str(a), "durchlauf", str(w), "--ordner", "02_Bank"]),
    "benennen-referenz": (ab, lambda w, a: ["--arbeit", str(a), "referenz", str(w), "--ordner", "02_Bank"]),
    "benennen-zurueck-datei": (ab, lambda w, a: ["--arbeit", str(a), "zurueck", str(w), "--datei",
                                                 "02_Bank/brief.pdf"]),
    "benennen-verlauf": (ab, lambda w, a: ["--arbeit", str(a), "verlauf", str(w), "02_Bank/brief.pdf"]),
    "benennen-aufraeumen-duplikate": (ab, lambda w, a: ["--arbeit", str(a), "aufraeumen-duplikate", str(w)]),
    "benennen-status": (ab, lambda w, a: ["--arbeit", str(a), "status", str(w)]),
}


def _abgewiesen(tmp_path, modul, argv):
    vorher = _baum(tmp_path)
    assert modul.main(argv) == 2
    assert _baum(tmp_path) == vorher


@pytest.mark.parametrize("einstieg", sorted(EINSTIEGE_02))
@pytest.mark.parametrize("wo", ["cloud", "freigabe"])
def test_phase02_arbeit_in_cloud_oder_freigabe_abgewiesen(ort, tmp_path, einstieg, wo):
    modul, argv = EINSTIEGE_02[einstieg]
    arbeit = ort["cloud"] / "Anbieter" / "arbeit" if wo == "cloud" else ort["wurzel"] / "arbeit"
    _abgewiesen(tmp_path, modul, argv(ort["eingang"], arbeit))


@pytest.mark.parametrize("einstieg", sorted(EINSTIEGE_02))
def test_phase02_eingang_in_der_cloud_abgewiesen(ort, tmp_path, einstieg):
    modul, argv = EINSTIEGE_02[einstieg]
    _abgewiesen(tmp_path, modul, argv(ort["eingang_cloud"], None))


@pytest.mark.parametrize("einstieg", sorted(EINSTIEGE_02))
def test_phase02_eingang_in_der_freigabe_ohne_arbeit_abgewiesen(ort, tmp_path, einstieg):
    """Ohne --arbeit laege der Vorgabeort neben dem Themenordner, also in der freigegebenen Wurzel."""
    modul, argv = EINSTIEGE_02[einstieg]
    _abgewiesen(tmp_path, modul, argv(ort["wurzel"] / "02_Bank", None))


@pytest.mark.parametrize("einstieg", sorted(EINSTIEGE_03))
@pytest.mark.parametrize("wo", ["cloud", "freigabe"])
def test_ablage_arbeit_in_cloud_oder_freigabe_abgewiesen(ort, tmp_path, einstieg, wo):
    modul, argv = EINSTIEGE_03[einstieg]
    arbeit = ort["cloud"] / "Anbieter" / "arbeit" if wo == "cloud" else ort["wurzel"] / "arbeit"
    _abgewiesen(tmp_path, modul, argv(ort["wurzel"], arbeit))


# --- Orte mit und ohne --arbeit ---------------------------------------------------------------------------------

def test_vorgabeorte_ohne_arbeit_bleiben_wie_in_phase02(tmp_path):
    ordner = tmp_path / "eingang"
    ordner.mkdir()
    assert auf.ausgabe_ordner(ordner) / "probe" == tmp_path / "aufbereitet" / "probe"
    assert lbk.benannt_ordner(ordner) == tmp_path / "benannt"
    with auf.arbeitsort(ordner, tmp_path / "arbeit"):
        arbeit = Path(os.path.realpath(tmp_path / "arbeit"))
        assert lbk.benannt_ordner(ordner) == arbeit / lbk.BENANNT


def test_probe_seite_mit_arbeit_schreibt_nur_in_den_arbeitsordner(tmp_path):
    ordner, arbeit = tmp_path / "eingang", tmp_path / "arbeit"
    ordner.mkdir()
    (arbeit / "probe").mkdir(parents=True)
    (arbeit / "probe" / "probe-20260101-120000.json").write_text(json.dumps(
        {"schema": lp.SCHEMA_ERGEBNIS, "zeit": "20260101-120000", "eintraege": []}), encoding="utf-8")
    assert lp.main(["seite", str(ordner), "--arbeit", str(arbeit)]) == 0
    assert (arbeit / "probe" / "probe.html").is_file()
    assert _baum(tmp_path) == {"eingang", "arbeit", "arbeit/probe", "arbeit/probe/probe-20260101-120000.json",
                               "arbeit/probe/probe.html"}


def test_probe_lauf_mit_arbeit_liest_den_stand_aus_dem_arbeitsordner(tmp_path, monkeypatch):
    ordner, arbeit = tmp_path / "eingang", tmp_path / "arbeit"
    ordner.mkdir()
    gesehen = {}

    def ziehe(o, anzahl, seed):
        gesehen["ausgabe"] = auf.ausgabe_ordner(o)
        raise auf.Abbruch("erfunden")

    monkeypatch.setattr(lp, "ziehe", ziehe)
    assert lp.main([str(ordner), "--arbeit", str(arbeit)]) == 2
    assert gesehen["ausgabe"] == Path(os.path.realpath(arbeit))
    assert _baum(tmp_path) == {"eingang"}


@pytest.mark.parametrize("befehl", ["benennen", "lernen", "pruefen"])
def test_kopien_mit_arbeit_unter_arbeit_benannt(tmp_path, monkeypatch, befehl):
    ordner, arbeit = tmp_path / "eingang", tmp_path / "arbeit"
    ordner.mkdir()
    gesehen = {}

    def merke(erstes, *_a, **_k):
        gesehen["arbeit"] = auf.aktueller_arbeitsort()
        gesehen["benannt"] = lbk.benannt_ordner(erstes) if befehl == "benennen" else erstes
        raise auf.Abbruch("erfunden")

    ersetzt = {"benennen": "_kandidaten", "lernen": "lade_stand", "pruefen": "lade_gedaechtnis"}[befehl]
    monkeypatch.setattr(lbk, ersetzt, merke)
    if befehl == "lernen":
        (arbeit / lbk.BENANNT).mkdir(parents=True)
        (arbeit / lbk.BENANNT / lbk.STAND).write_text("{}", encoding="utf-8")
    assert lbk.main([befehl, str(ordner), "--arbeit", str(arbeit)]) == 2
    assert gesehen["arbeit"] == Path(os.path.realpath(arbeit))
    assert Path(os.path.realpath(gesehen["benannt"])) == Path(os.path.realpath(arbeit)) / lbk.BENANNT
    assert not any(p.startswith("benannt") or p.startswith("aufbereitet") for p in _baum(tmp_path))


# --- Quelltext: keine weiteren Verzeichnisanlagen ---------------------------------------------------------------

def _mkdir_stellen(datei: str) -> list[tuple[str, int, str]]:
    baum = ast.parse((PROJEKT / datei).read_text(encoding="utf-8"))
    stellen: list[tuple[str, int, str]] = []

    def gehe(knoten: ast.AST, funktion: str) -> None:
        for kind in ast.iter_child_nodes(knoten):
            name = kind.name if isinstance(kind, (ast.FunctionDef, ast.AsyncFunctionDef)) else funktion
            if isinstance(kind, ast.Call) and isinstance(kind.func, ast.Attribute) \
                    and kind.func.attr in ("mkdir", "makedirs"):
                stellen.append((datei, kind.lineno, funktion))
            gehe(kind, name)

    gehe(baum, "<modul>")
    return stellen


def test_verzeichnisse_entstehen_nur_ueber_die_zentrale_pruefung():
    stellen = [s for datei in MODULE for s in _mkdir_stellen(datei)]
    fremd = [s for s in stellen if (s[0], s[2]) not in ERLAUBT]
    assert not fremd, fremd
    assert {(d, f) for d, _z, f in stellen} == ERLAUBT


# --- Unterprozesse lesen nie `lokal/` (Plan 03-05a, Befund Orchestrator 2026-11-27, B35, T-03-46) ---------------

TESTVARIABLEN = ("DOK_NAMER_FREIGABE", "DOK_NAMER_UMZUG", "DOK_NAMER_ABLAGE", "DOK_NAMER_TEST")
PFADE_AUSGEBEN = """
import json
import ablage_freigabe as af
import ablage_umzug as um
import lokal_aufbereiten as auf
print(json.dumps([str(af.FREIGABE), str(um.ARBEIT), str(auf.ARBEIT_ABLAGE)]))
"""
SPERRE_PRUEFEN = """
import json, os, sys
import ablage_freigabe as af
lokal = os.path.join(str(af.PROJEKT), "lokal")
gesehen = []
for name in ("lstat", "stat", "open", "listdir", "scandir"):
    echt = getattr(os, name)
    def spion(pfad, *argumente, _echt=echt, _name=name, **benannt):
        if isinstance(pfad, (str, bytes, os.PathLike)) and os.fsdecode(os.fspath(pfad)).startswith(lokal):
            gesehen.append(_name)
            raise PermissionError("Spion: lokal/ beruehrt")
        return _echt(pfad, *argumente, **benannt)
    setattr(os, name, spion)
meldungen = []
for aufruf in (lambda: af.lade_freigabe(), lambda: af.pruefe_arbeitsort(os.path.join(lokal, "ablage", "x"))):
    try:
        aufruf()
        meldungen.append(None)
    except af.Abbruch as exc:
        meldungen.append(str(exc))
print(json.dumps({"gesehen": gesehen, "meldungen": meldungen}))
"""


def _python(code: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-c", code], cwd=PROJEKT, capture_output=True, text=True, timeout=120,
                          check=False, **({} if env is None else {"env": env}))


def _unter(pfad: str, oben: Path) -> bool:
    return Path(os.path.abspath(pfad)).is_relative_to(Path(os.path.abspath(oben)))


def test_unterprozess_sieht_nur_testpfade(tmp_path):
    lauf = _python(PFADE_AUSGEBEN)
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    pfade = json.loads(lauf.stdout)
    assert len(pfade) == 3
    for pfad in pfade:
        assert _unter(pfad, tmp_path), pfad
        assert not _unter(pfad, PROJEKT / "lokal"), pfad


def test_testsperre_fuer_lokal():
    """Mit DOK_NAMER_TEST, aber ohne Pfadvariablen: Abbruch mit fester Meldung, bevor `lokal/` beruehrt wird."""
    umgebung = {k: v for k, v in os.environ.items() if not k.startswith("DOK_NAMER_")}
    umgebung["DOK_NAMER_TEST"] = "1"
    lauf = _python(SPERRE_PRUEFEN, umgebung)
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    ergebnis = json.loads(lauf.stdout)
    assert ergebnis["gesehen"] == []
    assert ergebnis["meldungen"] == ["Testumgebung: lokal/ ist gesperrt."] * 2


def test_ohne_testvariablen_bleibt_die_vorgabe():
    """Ausserhalb der Tests aendert sich nichts: Vorgabe `lokal/…`; der Unterprozess gibt nur Pfade aus."""
    umgebung = {k: v for k, v in os.environ.items() if not k.startswith("DOK_NAMER_")}
    lauf = _python(PFADE_AUSGEBEN, umgebung)
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    assert json.loads(lauf.stdout) == [str(PROJEKT / "lokal" / "ablage" / "freigabe.yaml"),
                                       str(PROJEKT / "lokal" / "umzug"), str(PROJEKT / "lokal" / "ablage")]


def _env_aufrufe(datei: Path) -> list[tuple[str, int]]:
    """Aufrufe mit `env=`, deren Umgebung die Testvariablen nicht weitergibt.

    Erlaubt: die Umgebung enthaelt `os.environ` (z. B. `{**os.environ, ...}`), oder sie ist leer (`{}`) und das
    Programm ist kein Python dieses Projekts (kein `sys.executable` im Aufruf, z. B. die Vision-Attrappe).
    """
    quelle = datei.read_text(encoding="utf-8")
    funde = []
    for knoten in ast.walk(ast.parse(quelle)):
        if not isinstance(knoten, ast.Call):
            continue
        for kw in knoten.keywords:
            if kw.arg != "env":
                continue
            text = ast.get_source_segment(quelle, kw.value) or ""
            aufruf = ast.get_source_segment(quelle, knoten) or ""
            leer = isinstance(kw.value, ast.Dict) and not kw.value.keys
            if "os.environ" in text or (leer and "sys.executable" not in aufruf):
                continue
            funde.append((datei.name, knoten.lineno))
    return funde


def test_unterprozesse_erben_die_testumgebung(tmp_path):
    from tests.conftest import UMGELEITET

    for _modul, _konstante, variable in UMGELEITET:
        assert _unter(os.environ[variable], tmp_path), variable
    assert os.environ.get("DOK_NAMER_TEST") == "1"
    funde = [f for datei in sorted((PROJEKT / "tests").glob("*.py")) for f in _env_aufrufe(datei)]
    assert not funde, funde
    # Gegenprobe: eine Umgebung ohne os.environ fuer ein Python des Projekts wird gefunden.
    abbild = tmp_path / "test_abbild.py"
    abbild.write_text("import subprocess, sys\nsubprocess.run([sys.executable, '-c', 'pass'], env={'A': '1'})\n"
                      "subprocess.run([sys.executable, '-c', 'pass'], env={})\n", encoding="utf-8")
    assert _env_aufrufe(abbild) == [("test_abbild.py", 2), ("test_abbild.py", 3)]


def _lokal_konstanten(ordner: Path) -> set[tuple[str, str]]:
    """Zuweisungen auf Modulebene, deren Ausdruck einen Pfadteil `lokal` enthaelt: (Modul, Name)."""
    funde = set()
    for datei in sorted(ordner.glob("*.py")):
        baum = ast.parse(datei.read_text(encoding="utf-8"))
        for knoten in baum.body:
            if isinstance(knoten, ast.Assign):
                ziele, wert = knoten.targets, knoten.value
            elif isinstance(knoten, ast.AnnAssign) and knoten.value is not None:
                ziele, wert = [knoten.target], knoten.value
            else:
                continue
            texte = [c.value for c in ast.walk(wert) if isinstance(c, ast.Constant) and isinstance(c.value, str)]
            if any("lokal" in t.replace("\\", "/").split("/") for t in texte):
                funde |= {(datei.stem, z.id) for z in ziele if isinstance(z, ast.Name)}
    return funde


def test_jede_lokal_konstante_umgeleitet(tmp_path):
    import importlib

    from tests.conftest import UMGELEITET

    umgeleitet = {(m, k) for m, k, _v in UMGELEITET}
    gefunden = _lokal_konstanten(PROJEKT) | _lokal_konstanten(PROJEKT / "scripts")
    assert gefunden >= {("ablage_freigabe", "FREIGABE"), ("ablage_umzug", "ARBEIT"),
                        ("lokal_aufbereiten", "ARBEIT_ABLAGE")}
    assert gefunden <= umgeleitet, sorted(gefunden - umgeleitet)
    for modul, konstante, variable in UMGELEITET:
        wert = getattr(importlib.import_module(modul), konstante)
        assert _unter(str(wert), tmp_path) and os.environ[variable] == str(wert), (modul, konstante)
    # Gegenprobe: eine erfundene neue Konstante unter lokal/ (z. B. eine Sicherung der Arbeitsdaten) faellt auf.
    abbild = tmp_path / "abbild"
    abbild.mkdir()
    (abbild / "ablage_neu.py").write_text('from pathlib import Path\nPROJEKT = Path(__file__).parent\n'
                                          'SICHERUNG: Path = PROJEKT / "lokal" / "sicherung"\n'
                                          'ANDERS = "lokal_text.py"\n', encoding="utf-8")
    assert _lokal_konstanten(abbild) - umgeleitet == {("ablage_neu", "SICHERUNG")}
