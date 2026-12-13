"""`zurueck --lauf` nach Halt oder Abbruch vollstaendig (03-05m Teil 4, Befund 05m-3 Frage 3).

Der Durchlauf schreibt seine ID in den Kopf jedes Journals, das er ueber `aa.anwenden` anlegt; `zurueck --lauf ID`
waehlt alle Schritte solcher Journale, nicht nur die Gruppen, die schon in einem `kette`-Ereignis stehen. Ein Rest,
der nicht zurueckgeht, wird gezaehlt und nie als Erfolg gemeldet. Nur erfundene Dateien in tmp, Modell ersetzt.
"""

# ruff: noqa: F811 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import re
from collections import Counter

import pytest

import ablage_anwenden as aa
import ablage_durchlauf as adl
import ablage_umzug as um
import ablage_zurueck as az
import lokal_probe as lp
from tests.test_ablage_duplikat_lokal import REGEL, doppelscan
from tests.test_ablage_durchlauf import (ID_ZEILE, STRUKTUR, VERS, Bau, Modell, ablage_mit, drei_scans, durchlauf,
                                         ereignisse, nur_zahlen)
from tests.test_ablage_zurueck import BANK, SCAN, _benenne, ort  # noqa: F401
from tests.test_ablage_umwandeln import IMG2PDF, _aufbereiten_attrappe, foto
from tests.test_lokal_aufbereiten import pdf, textseite

ARCHIVE = ("99_Archiv/zurueckgenommen/", "99_Archiv/verbessert-zurueck/")
REST = re.compile(r"^Zurueck: rest=(\d+)$", re.M)


def _dateibaum(o) -> dict[str, bytes | None]:
    return {p.relative_to(o.wurzel).as_posix(): p.read_bytes() if p.is_file() else None for p in o.wurzel.rglob("*")}


def _wie_vorher(o, vorher: dict[str, bytes | None]) -> None:
    """Jede fruehere Datei und jeder fruehere Ordner ist wieder da, mit denselben Bytes. Neu sein darf nur ein leerer
    Ordner (ein Zielordner des Laufs) oder eine zurueckgenommene Veroeffentlichung im Archiv (nichts wird geloescht)."""
    nachher = _dateibaum(o)
    assert {k: v for k, v in nachher.items() if k in vorher} == vorher, \
        sorted(set(vorher) - set(nachher))
    neu = {k: v for k, v in nachher.items() if k not in vorher and v is not None}
    assert all(k.startswith(ARCHIVE) for k in neu), sorted(neu)


# --- Szenarien: je bewegende Stufe ein Aufbau ----------------------------------------------------------------------

def _umwandeln(tmp_path, monkeypatch):
    if not IMG2PDF:
        pytest.skip("img2pdf (ocrmypdf-Umgebung) fehlt")
    o = ablage_mit(tmp_path, monkeypatch)
    (o.wurzel / VERS / "foto_0001.jpg").write_bytes(foto())
    monkeypatch.setattr(lp, "frage", Modell())
    import ablage_benennen as ab
    monkeypatch.setattr(ab, "aufbereiten", _aufbereiten_attrappe(o, {"foto_0001": "Seeblick"}))
    return o, "erfassen"


def _duplikate(tmp_path, monkeypatch):
    o = ablage_mit(tmp_path, monkeypatch)
    drei_scans(o)
    monkeypatch.setattr(lp, "frage", Modell())
    return o, "duplikate"


def _duplikate_inhalt(tmp_path, monkeypatch):
    o = ablage_mit(tmp_path, monkeypatch, STRUKTUR + REGEL)
    doppelscan(o, monkeypatch)
    return o, "duplikate_inhalt"


def _veroeffentlichen(tmp_path, monkeypatch):
    o = ablage_mit(tmp_path, monkeypatch)
    drei_scans(o)
    monkeypatch.setattr(lp, "frage", Modell())
    return o, "veroeffentlichen"


def _verbessern(tmp_path, monkeypatch):
    """Zwei Scans, beide verbessert: die Gruppen `verbessern` gehen in der Stufe `veroeffentlichen` hinaus."""
    import ablage_verbessern as av
    o = ablage_mit(tmp_path, monkeypatch)
    monkeypatch.setattr(av, "bearbeite", Bau())
    monkeypatch.setattr(av, "fehlende_werkzeuge", lambda: [], raising=False)
    monkeypatch.setattr(av, "werkzeugstand", lambda: {"modul": "attrappe", "codestand": "attrappe"})
    from tests.test_ablage_durchlauf import aufbereitet
    pdf(o.wurzel / VERS / "scan_0001.pdf", textseite(["Seeblick", "Police", "erfunden"]))
    aufbereitet(o, f"{VERS}/scan_0001.pdf", "Seeblick")
    monkeypatch.setattr(lp, "frage", Modell())
    return o, "veroeffentlichen"


SZENARIEN = {"umwandeln": _umwandeln, "duplikate": _duplikate, "duplikate_inhalt": _duplikate_inhalt,
             "veroeffentlichen": _veroeffentlichen, "verbessern": _verbessern}


def _halt_in(monkeypatch, stufe: str, wie: str) -> list[int]:
    """In `stufe` haelt der Lauf direkt nach der ersten Bewegung (vor dem `kette`-Ereignis dieser Stufe): `soll` ueber
    eine Soll-Abweichung beim Anwenden (Exit 1), `abbruch` ueber Ctrl+C (Exit 130). Rueckgabe: Zahl der Bewegungen."""
    bewegt = [0]
    aktiv = [False]
    echt_stufe = adl.STUFE[stufe]
    echt_anwenden = adl._Lauf.anwenden
    echt_soll = aa.soll_abweichungen

    def stufe_mit_marke(lauf, dokumente):
        aktiv[0] = True
        try:
            return echt_stufe(lauf, dokumente)
        finally:
            aktiv[0] = False

    def anwenden(self, datei):
        echt_anwenden(self, datei)
        if aktiv[0] and wie == "abbruch":
            raise KeyboardInterrupt()

    def soll(g, w):                                  # je angewendete Gruppe einmal gefragt
        bewegt[0] += aktiv[0]
        return 1 if aktiv[0] and wie == "soll" else echt_soll(g, w)

    monkeypatch.setitem(adl.STUFE, stufe, stufe_mit_marke)
    monkeypatch.setattr(adl._Lauf, "anwenden", anwenden)
    monkeypatch.setattr(aa, "soll_abweichungen", soll)
    return bewegt


@pytest.mark.parametrize("fortsetzen", [False, True], ids=["ohne_fortsetzen", "nach_fortsetzen"])
@pytest.mark.parametrize("wie", ["soll", "abbruch"])
@pytest.mark.parametrize("szenario", list(SZENARIEN))
def test_lauf_zurueck_nach_halt_vollstaendig(tmp_path, monkeypatch, capsys, szenario, wie, fortsetzen):
    o, stufe = SZENARIEN[szenario](tmp_path, monkeypatch)
    vorher = _dateibaum(o)
    with monkeypatch.context() as m:
        bewegt = _halt_in(m, stufe, wie)
        rc = durchlauf(o, "--ordner", VERS)
    aus = capsys.readouterr().out
    assert rc == (130 if wie == "abbruch" else 1), aus
    assert bewegt[0] >= 1, "der Aufbau bewegt in dieser Stufe nichts"
    (kennung,) = ID_ZEILE.findall(aus)
    assert _dateibaum(o) != vorher
    if fortsetzen:
        assert durchlauf(o, "--ordner", VERS) != 130
        assert ID_ZEILE.findall(capsys.readouterr().out) == [kennung]
    rc = o.main("zurueck", str(o.wurzel), "--lauf", kennung, "--mit-abhaengigen")
    aus = capsys.readouterr().out
    assert rc == 0, aus
    assert REST.findall(aus) == ["0"], aus
    _wie_vorher(o, vorher)
    nur_zahlen(aus)


def test_journal_kopf_nennt_lauf(tmp_path, monkeypatch, capsys):
    o, _stufe = _duplikate(tmp_path, monkeypatch)
    assert durchlauf(o, "--ordner", VERS) == 0
    (kennung,) = ID_ZEILE.findall(capsys.readouterr().out)
    koepfe = [um._lade_journal(d)[0] for d in sorted(o.umzug.glob("journal-*.jsonl"))]
    assert koepfe and {k.get("durchlauf") for k in koepfe} == {kennung}


def test_anwenden_ohne_lauf_ohne_feld(ort, capsys):
    """Ein Anwenden von Hand (ohne Durchlauf) schreibt kein Feld `durchlauf` in den Kopf (Format wie bisher)."""
    _benenne(ort, SCAN, f"{BANK}/Eins.pdf")
    (kopf,) = [um._lade_journal(d)[0] for d in ort.umzug.glob("journal-*.jsonl")]
    assert "durchlauf" not in kopf


def _wie_vor_teil_4(m) -> None:
    """Ein Durchlauf wie vor 05m Teil 4: keine ID im Journalkopf, keine Marke im Ereignis `durchlauf`."""
    echt = aa.anwenden
    m.setattr(aa, "anwenden", lambda *a, durchlauf=None, **k: echt(*a, **k))
    m.setattr(adl, "MARKE", {})


def test_alte_journale_ohne_id_wie_bisher(tmp_path, monkeypatch, capsys):
    """Ohne ID im Kopf waehlt `--lauf` wie bisher ueber die `kette`-Gruppen: ein ganzer Lauf geht ganz zurueck."""
    o, _stufe = _duplikate(tmp_path, monkeypatch)
    vorher = _dateibaum(o)
    with monkeypatch.context() as m:
        _wie_vor_teil_4(m)
        assert durchlauf(o, "--ordner", VERS) == 0
    (kennung,) = ID_ZEILE.findall(capsys.readouterr().out)
    assert {um._lade_journal(d)[0].get("durchlauf") for d in o.umzug.glob("journal-*.jsonl")} == {None}
    assert o.main("zurueck", str(o.wurzel), "--lauf", kennung) == 0
    aus = capsys.readouterr().out
    assert REST.findall(aus) == ["0"] and az.HINWEIS_ALT in aus
    _wie_vorher(o, vorher)


def test_alte_journale_nach_halt_hinweis_auf_journal(tmp_path, monkeypatch, capsys):
    """Alter Lauf mit Halt: `--lauf` nimmt zurueck, was es kennt, mit Exit wie bisher; der Rest ist nicht pruefbar,
    darum steht der Hinweis auf die Journale da (Befund 05m-3 Frage 3, dort auch die Grenzen dieses Wegs)."""
    o, stufe = _duplikate(tmp_path, monkeypatch)
    with monkeypatch.context() as m:
        _wie_vor_teil_4(m)
        _halt_in(m, stufe, "abbruch")
        assert durchlauf(o, "--ordner", VERS) == 130
    (kennung,) = ID_ZEILE.findall(capsys.readouterr().out)
    assert o.main("zurueck", str(o.wurzel), "--lauf", kennung) == 0          # wie bisher
    assert az.HINWEIS_ALT in capsys.readouterr().out


def test_rest_wird_gezaehlt_exit_ungleich_0(tmp_path, monkeypatch, capsys):
    """Bleibt ein Schritt des Laufs offen (hier: die Auswahl uebergeht eine Gruppe), meldet `--lauf` den Rest mit
    Exit 4, nie Erfolg."""
    o, _stufe = _duplikate(tmp_path, monkeypatch)
    assert durchlauf(o, "--ordner", VERS) == 0
    (kennung,) = ID_ZEILE.findall(capsys.readouterr().out)
    echt = az.auswahl

    def ohne_eine(stand, art, wert, bis=None):
        ziele, schon = echt(stand, art, wert, bis)
        gruppen = sorted(z for z in ziele if z in stand.gruppen)
        return [z for z in ziele if z != gruppen[0]], schon

    monkeypatch.setattr(az, "auswahl", ohne_eine)
    rc = o.main("zurueck", str(o.wurzel), "--lauf", kennung)
    aus = capsys.readouterr().out
    assert rc == 4, aus
    assert [int(n) for n in REST.findall(aus)] == [1], aus
    (r,) = [e["daten"] for e in ereignisse(o, "ruecknahme")]
    assert r["rest"] == 1 and r["ergebnis"] == "teilweise"
    assert az.exitcode(Counter(rest=1)) == 4
