"""Zaehlbefehl `status` (Plan 03-05m Task 3, F-3): nur lesend, nur Zahlen, Datum und feste Woerter.

Zeigt den letzten Durchlauf je Umfang (Umfang als Themenordner-Nummer wie in `stand`), die Nacharbeit je Grund (auch
dauerhaft), offene Durchlaeufe, die letzte Arbeitsdaten-Sicherung und die Integritaet des Registers. Nur erfundene
Dateien in tmp, Modell ersetzt.
"""

# ruff: noqa: F811 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
from pathlib import Path

import ablage_anwenden as aa
import ablage_ereignisse as ae
import ablage_register as ar
import lokal_probe as lp
from tests.test_ablage_durchlauf import (GEHEIM, SEEBLICK_ORDNER, VERS, WOHNEN, Modell, dokument_an, drei_scans,
                                         durchlauf)
from tests.test_ablage_durchlauf import ablage  # noqa: F401 - Fixture

ZEILEN = re.compile(
    r"^Status: ("
    r"durchlauf \d+( teil=\d+)? art=(ordner|referenz) gesamt=\d+ fertig=\d+ nacharbeit=\d+ duplikat=\d+"
    r" ausgenommen=\d+ fehler=\d+ offen=\d+"
    r"|nacharbeit (gesamt|unsicher|nicht_erkannt|widerspruch|ohne_absender|ohne_modell|fehler|sonstige)=\d+"
    r" dauerhaft=\d+"
    r"|offen_durchlaeufe=\d+"
    r"|sicherung zuletzt=(\d{4}-\d{2}-\d{2}|nie) neu=\d+"
    r"|register=(ok( nachzutragen=\d+)?|abweichend|fehlt))$")


def _status(o, capsys) -> tuple[int, list[str]]:
    capsys.readouterr()
    rc = o.main("status", str(o.wurzel))
    aus = capsys.readouterr().out
    return rc, aus.splitlines()


def _nur_zahlen(zeilen: list[str]) -> None:
    for zeile in zeilen:
        assert ZEILEN.match(zeile), zeile
    text = "\n".join(zeilen)
    for verboten in (GEHEIM, "Seeblick", "Bergsicht", "scan_0", "04_Vers", "05_Wohnen", "98_Unklar"):
        assert verboten not in text, verboten


def _baum(pfad: Path) -> dict[str, tuple]:
    """Jede Datei mit Inhalt, Groesse und Aenderungszeit, jeder Ordner: `status` darf nichts davon aendern."""
    stand: dict[str, tuple] = {}
    for oben, ordner, namen in os.walk(pfad):
        for name in ordner:
            stand[os.path.relpath(os.path.join(oben, name), pfad)] = ("ordner",)
        for name in namen:
            datei = Path(oben) / name
            st = datei.lstat()
            stand[os.path.relpath(datei, pfad)] = (st.st_size, st.st_mtime_ns,
                                                   hashlib.sha256(datei.read_bytes()).hexdigest())
    return stand


def _ein_durchlauf(o, monkeypatch) -> None:
    drei_scans(o)
    monkeypatch.setattr(lp, "frage", Modell())
    assert durchlauf(o, "--ordner", VERS) == 0


def test_status_nur_zahlen(ablage, monkeypatch, capsys, tmp_path):
    _ein_durchlauf(ablage, monkeypatch)
    vorher = _baum(tmp_path)
    rc, zeilen = _status(ablage, capsys)
    assert rc == 0, zeilen
    assert _baum(tmp_path) == vorher                       # nur lesend: Wurzel, Arbeitsbereich, Register, Sicherung
    _nur_zahlen(zeilen)
    # VERS ist nach `stand` der erste Themenordner mit Dateien
    assert zeilen[0] == ("Status: durchlauf 1 art=ordner gesamt=3 fertig=1 nacharbeit=1 duplikat=1 ausgenommen=0"
                         " fehler=0 offen=0")
    assert "Status: nacharbeit gesamt=1 dauerhaft=0" in zeilen
    assert "Status: nacharbeit unsicher=1 dauerhaft=0" in zeilen
    assert "Status: offen_durchlaeufe=0" in zeilen
    (sicherung,) = [z for z in zeilen if z.startswith("Status: sicherung ")]
    assert re.fullmatch(r"Status: sicherung zuletzt=\d{4}-\d{2}-\d{2} neu=[1-9]\d*", sicherung)
    assert zeilen[-1] == "Status: register=ok"


def test_status_nummern_wie_stand_und_letzter_durchlauf_je_umfang(ablage, monkeypatch, capsys):
    """Je Umfang zaehlt nur der juengste beendete Durchlauf; die Nummer ist die von `stand`."""
    _ein_durchlauf(ablage, monkeypatch)
    assert durchlauf(ablage, "--ordner", VERS) == 0
    assert durchlauf(ablage, "--referenz", WOHNEN) == 0
    rc, zeilen = _status(ablage, capsys)
    assert rc == 0, zeilen
    _nur_zahlen(zeilen)
    laeufe = [z.split(" gesamt=")[0] for z in zeilen if z.startswith("Status: durchlauf ")]
    # `stand`: 1 Versicherungen, 2 98_Unklar. Der Wohnordner ist nach dem Lauf leer: naechste freie Nummer.
    assert laeufe == ["Status: durchlauf 1 art=ordner", "Status: durchlauf 3 art=referenz"]
    assert durchlauf(ablage, "--ordner", f"{VERS}/{SEEBLICK_ORDNER}") == 0
    rc, zeilen = _status(ablage, capsys)
    assert rc == 0, zeilen
    _nur_zahlen(zeilen)
    laeufe = [z.split(" gesamt=")[0] for z in zeilen if z.startswith("Status: durchlauf ")]
    assert laeufe == ["Status: durchlauf 1 teil=1 art=ordner", "Status: durchlauf 1 teil=2 art=ordner",
                      "Status: durchlauf 3 art=referenz"]


def test_status_nacharbeit_dauerhaft_je_grund(ablage, monkeypatch, capsys):
    _ein_durchlauf(ablage, monkeypatch)
    (kette,) = [e for e in ae.lies(ablage.bereich)[0] if e["art"] == "kette"
                and e["daten"]["stufe"] == "entscheidung" and e["daten"]["ergebnis"] == "nacharbeit:unsicher"]
    with ae.Schreiber(ablage.bereich, ablage.bereich.name, "test") as s:
        s.schreibe("kette", {**kette["daten"], "ergebnis": "nacharbeit_dauerhaft:unsicher", "versuche": 3})
    rc, zeilen = _status(ablage, capsys)
    assert rc == 0, zeilen
    _nur_zahlen(zeilen)
    assert "Status: nacharbeit gesamt=1 dauerhaft=1" in zeilen
    assert "Status: nacharbeit unsicher=1 dauerhaft=1" in zeilen


def test_status_offener_durchlauf(ablage, monkeypatch, capsys):
    drei_scans(ablage)
    monkeypatch.setattr(lp, "frage", Modell())
    with monkeypatch.context() as m:
        m.setattr(aa, "soll_abweichungen", lambda _g, _w: 1)
        assert durchlauf(ablage, "--ordner", VERS) == 1                  # Halt in Stufe 3
    rc, zeilen = _status(ablage, capsys)
    assert rc == 0, zeilen
    _nur_zahlen(zeilen)
    assert "Status: offen_durchlaeufe=1" in zeilen
    assert not [z for z in zeilen if z.startswith("Status: durchlauf ")]


def test_status_ohne_durchlauf(ablage, capsys):
    rc, zeilen = _status(ablage, capsys)
    assert rc == 0, zeilen
    assert zeilen == ["Status: nacharbeit gesamt=0 dauerhaft=0", "Status: offen_durchlaeufe=0",
                      "Status: sicherung zuletzt=nie neu=0", "Status: register=ok"]


def _zeile_ergaenzen(register: Path, tabellen: tuple[str, ...]) -> None:
    """Eine erfundene Zeile direkt ins Register (INSERT ist erlaubt, UPDATE/DELETE sperren die Trigger)."""
    conn = sqlite3.connect(register)
    try:
        with conn:
            for tabelle in tabellen:
                spalten = [z[1] for z in conn.execute(f"PRAGMA table_info({tabelle})")]
                werte = ["erfunden" if s == "id" else 0 for s in spalten]
                conn.execute(f"INSERT INTO {tabelle} VALUES ({', '.join('?' * len(werte))})", werte)
    finally:
        conn.close()


def test_status_register_abweichend(ablage, monkeypatch, capsys):
    _ein_durchlauf(ablage, monkeypatch)
    register = ar.register_fuer(ablage.bereich)
    _zeile_ergaenzen(register, ("ereignis", "e_kette"))
    vorher = register.read_bytes()
    rc, zeilen = _status(ablage, capsys)
    assert rc == 1, zeilen
    _nur_zahlen(zeilen)
    assert zeilen[-1] == "Status: register=abweichend"
    assert register.read_bytes() == vorher                              # nie repariert, nur gemeldet


def test_status_register_zeile_ohne_ereignis_abweichend(ablage, monkeypatch, capsys):
    """Eine Zeile nur in einer Art-Tabelle faellt in `historie()` (Verbund) nicht auf; `status` zaehlt sie."""
    _ein_durchlauf(ablage, monkeypatch)
    _zeile_ergaenzen(ar.register_fuer(ablage.bereich), ("e_kette",))
    rc, zeilen = _status(ablage, capsys)
    assert (rc, zeilen[-1]) == (1, "Status: register=abweichend"), zeilen


def test_status_register_kein_sqlite_abweichend(ablage, monkeypatch, capsys):
    _ein_durchlauf(ablage, monkeypatch)
    ar.register_fuer(ablage.bereich).write_bytes(b"erfunden, keine Datenbank" * 100)
    rc, zeilen = _status(ablage, capsys)
    assert (rc, zeilen[-1]) == (1, "Status: register=abweichend"), zeilen


def test_status_register_noch_nicht_nachgetragen_ist_ok(ablage, monkeypatch, capsys):
    """Ein Rueckstand (Ereignisse, die das Register noch nicht kennt) ist keine Abweichung; `status` traegt nichts
    nach, sondern zaehlt ihn."""
    _ein_durchlauf(ablage, monkeypatch)
    with ae.Schreiber(ablage.bereich, ablage.bereich.name, "test") as s:
        s.schreibe("stufe_zurueck", {"dokument": dokument_an(ablage, f"{WOHNEN}/Miete-Wohnung-2023.pdf"),
                                     "ab": "benennen", "kopie": ""})
    rc, zeilen = _status(ablage, capsys)
    assert rc == 0, zeilen
    _nur_zahlen(zeilen)
    assert re.fullmatch(r"Status: register=ok nachzutragen=[1-9]\d*", zeilen[-1]), zeilen


def test_status_register_fehlt(ablage, monkeypatch, capsys):
    _ein_durchlauf(ablage, monkeypatch)
    ar.register_fuer(ablage.bereich).unlink()
    rc, zeilen = _status(ablage, capsys)
    assert (rc, zeilen[-1]) == (1, "Status: register=fehlt"), zeilen
    assert not ar.register_fuer(ablage.bereich).exists()
