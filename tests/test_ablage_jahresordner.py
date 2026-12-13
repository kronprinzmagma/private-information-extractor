"""Rueckbau der Jahresordner (Plan 03-05v, Entscheid 2026-11-30: keine Jahresordner ausser im Steuerordner).

Nur erfundene Ordner und Dateien in tmp, keine echten Namen. Der Durchlauf laeuft hier ohne Stufen
(`STUFEN_KETTE = ()`): der Rueckbau geschieht vor dem Einfrieren der Menge; die Stufen pruefen andere Testdateien.
Entscheide der Hauptsitzung (2026-11-30): Rueckbau nur in den Themenordnern der Menge; `.DS_Store` darf geloescht
werden, sonst nichts.
"""

# ruff: noqa: F811, F401 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

import pytest

import ablage_anwenden as aa
import ablage_durchlauf as adl
import ablage_entscheidung as en
import ablage_ereignisse as ae
import ablage_umzug as um
from tests.test_ablage_benennen_vorschlag import Ort
from tests.test_ablage_durchlauf import VERS, WOHNEN, ablage_mit, durchlauf, nur_zahlen
from tests.test_lokal_aufbereiten import GEHEIM

MUSTER = f"Muster-{GEHEIM}"
M = f"{VERS}/{MUSTER}"
BEISPIEL = f"Beispiel-{GEHEIM}"
FEST = f"Fest-{GEHEIM}"
LINK = f"Link-{GEHEIM}"
STEUER = "01_Steuern"
ZAEHLER = ("gefunden", "aufgeloest", "dateien", "suffix", "ordner_entfernt", "ordner_bleibt", "bleibt_unterordner",
           "bleibt_fest", "bleibt_verknuepfung", "direkt", "tiefer", "steuer_unberuehrt", "ausserhalb", "leer",
           "nur_online", "namensbestaetigung_betroffen", "fehler")
ZEILE = re.compile(r"^Jahresordner: (vorschau=1 )?" + " ".join(f"{k}=\\d+" for k in ZAEHLER) + "$")
# Wohin der Rueckbau mit `--ordner VERS` jede Datei legt (Suffix nach der Reihenfolge der Ordner 2021 < 2022 < …)
ZIELE = {f"{M}/2021/i.pdf": f"{M}/i.pdf", f"{M}/2022/y.pdf": f"{M}/y-2.pdf", f"{M}/2023/a.pdf": f"{M}/a.pdf",
         f"{M}/2023/x.pdf": f"{M}/x.pdf", f"{M}/2024/b.pdf": f"{M}/b.pdf", f"{M}/2024/c.pdf": f"{M}/c.pdf",
         f"{M}/2024/x.pdf": f"{M}/x-2.pdf"}
ERWARTET = {"gefunden": 8, "aufgeloest": 4, "dateien": 7, "suffix": 2, "ordner_entfernt": 3, "ordner_bleibt": 1,
            "bleibt_unterordner": 1, "bleibt_fest": 1, "bleibt_verknuepfung": 1, "direkt": 1, "tiefer": 1,
            "steuer_unberuehrt": 1, "ausserhalb": 1, "leer": 0, "nur_online": 0, "namensbestaetigung_betroffen": 0,
            "fehler": 0}


def _datei(o: Ort, rel: str) -> None:
    pfad = o.wurzel / rel
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(f"%PDF-1.4 erfunden {rel}".encode())


def baue(o: Ort) -> None:
    """Jahresordner in zwei Themenordnern und im Steuerordner, dazu jede Art, die bleibt."""
    for rel in (f"{M}/2023/a.pdf", f"{M}/2023/x.pdf", f"{M}/2024/b.pdf", f"{M}/2024/c.pdf", f"{M}/2024/x.pdf",
                f"{M}/y.pdf", f"{M}/2022/y.pdf", f"{M}/2021/i.pdf", f"{WOHNEN}/{BEISPIEL}/2022/d.pdf",
                f"{STEUER}/2024/s.pdf", f"{VERS}/2021/e.pdf", f"{M}/2020/unter/f.pdf", f"{VERS}/{FEST}/2019/g.pdf",
                f"{M}/Sub/2017/h.pdf"):
        _datei(o, rel)
    (o.wurzel / VERS / FEST / ".fest").write_bytes(b"")
    (o.wurzel / M / "2023" / ".DS_Store").write_bytes(b"\0finder")      # Finder-Rest: darf weg
    (o.wurzel / M / "2021" / ".notiz").write_bytes(b"bleibt")           # anderer Rest: der Ordner bleibt
    draussen = o.tmp / "draussen-2018"
    draussen.mkdir()
    (draussen / "l.pdf").write_bytes(b"%PDF-1.4 erfunden draussen")
    (o.wurzel / VERS / LINK).mkdir()
    os.symlink(draussen, o.wurzel / VERS / LINK / "2018")


@pytest.fixture
def ablage(tmp_path, monkeypatch):
    o = ablage_mit(tmp_path, monkeypatch)
    monkeypatch.setattr(adl, "STUFEN_KETTE", ())
    baue(o)
    return o


def dateien(o: Ort) -> dict[str, str]:
    """Pfad (relativ, ohne Punkt-Dateien) → sha256, ohne Verknuepfungen zu folgen."""
    aus = {}
    for ordner, unter, namen in os.walk(o.wurzel, followlinks=False):
        unter[:] = [u for u in unter if not os.path.islink(os.path.join(ordner, u))]
        for n in namen:
            if not n.startswith("."):
                pfad = Path(ordner) / n
                aus[pfad.relative_to(o.wurzel).as_posix()] = hashlib.sha256(pfad.read_bytes()).hexdigest()
    return aus


def zeile(text: str, vorschau: bool = False) -> dict[str, int]:
    (z,) = [z for z in text.splitlines() if z.startswith("Jahresordner: ") and ("vorschau=1" in z) == vorschau]
    assert ZEILE.match(z), z
    return {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", z) if k != "vorschau"}


def nur_ziffern(text: str) -> None:
    nur_zahlen(text)
    for wort in (GEHEIM, "Muster", "Beispiel", "Fest", "Link", ".pdf", "2023", "2024"):
        assert wort not in text, wort


def journal_des_rueckbaus(o: Ort) -> Path:
    for datei in sorted(o.umzug.glob("journal-*.jsonl")):
        kopf = json.loads(datei.read_text("ascii").splitlines()[0])
        if kopf.get("vorschlag_art") == "jahresordner":
            return datei
    raise AssertionError("kein Journal des Rueckbaus")


# --- Planung (rein) ---------------------------------------------------------------------------------------------------

def test_planung_rein():
    orte = ("99_Archiv", STEUER, "98_Unklar")
    pfade = [f"{M}/2023/a.pdf", f"{M}/2024/b.pdf", f"{WOHNEN}/B/2022/d.pdf", f"{STEUER}/2024/s.pdf"]
    rb = en.jahresordner_rueckbau(pfade, {}, orte, lambda t: t in (VERS, WOHNEN), lambda _r: False, themen=[VERS],
                                  gesperrt=[f"{M}/2024/online.pdf"])
    assert rb.gruppen == [(f"{M}/2023", [(f"{M}/2023/a.pdf", f"{M}/a.pdf")]),
                          (f"{M}/2024", [(f"{M}/2024/b.pdf", f"{M}/b.pdf")])]
    assert (rb.zaehler["gefunden"], rb.zaehler["ausserhalb"], rb.zaehler["steuer_unberuehrt"],
            rb.zaehler["nur_online"]) == (3, 1, 1, 1)


# --- Rueckbau im Durchlauf --------------------------------------------------------------------------------------------

def test_rueckbau_alle_themenordner(ablage, capsys):
    """Alle aufloesbaren Jahresordner der Themenordner der Menge (Hauptsitzung 2026-11-30: nur diese), vor dem
    Einfrieren der Menge; der andere Themenordner bleibt und zaehlt als `ausserhalb`."""
    vorher = dateien(ablage)
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    aus = capsys.readouterr().out
    assert zeile(aus) == ERWARTET
    nachher = dateien(ablage)
    assert {ZIELE.get(p, p): s for p, s in vorher.items()} == nachher
    assert (ablage.wurzel / WOHNEN / BEISPIEL / "2022" / "d.pdf").is_file()       # ausserhalb der Menge
    assert aus.index("Jahresordner: ") < aus.index("Durchlauf: gesamt=")
    (start,) = [e for e in ae.lies(ablage.bereich)[0] if e["art"] == "durchlauf"]
    sicht = ae.Sicht(ae.lies(ablage.bereich)[0])
    assert {sicht.dokument(sicht.an(ziel)["exemplar"]) for ziel in ZIELE.values()} <= set(start["daten"]["dokumente"])
    (ende,) = [e for e in ae.lies(ablage.bereich)[0] if e["art"] == "durchlauf_ende"]
    assert ende["daten"]["jahresordner"] == ERWARTET
    nur_ziffern(aus)


def test_rueckbau_referenz_mehrere_themenordner(ablage, capsys):
    """Mit `--referenz` gelten alle Themenordner, in denen Dokumente der Menge liegen (hier beide)."""
    assert durchlauf(ablage, "--referenz", VERS) == 0
    capsys.readouterr()
    (ablage.wurzel / VERS / "scan.pdf").write_bytes(b"%PDF-1.4 erfunden neu")
    assert durchlauf(ablage, "--ordner", WOHNEN) == 0
    assert zeile(capsys.readouterr().out)["aufgeloest"] == 1
    assert (ablage.wurzel / WOHNEN / BEISPIEL / "d.pdf").is_file()


def test_rueckbau_steuer_unberuehrt(ablage, capsys):
    vorher = {p: s for p, s in dateien(ablage).items() if p.startswith(f"{STEUER}/")}
    assert durchlauf(ablage, "--ordner", VERS) == 0
    assert {p: s for p, s in dateien(ablage).items() if p.startswith(f"{STEUER}/")} == vorher
    assert (ablage.wurzel / STEUER / "2024").is_dir()
    assert zeile(capsys.readouterr().out)["steuer_unberuehrt"] == 1


def test_rueckbau_bleibt_gezaehlt(ablage, capsys):
    assert durchlauf(ablage, "--ordner", VERS) == 0
    z = zeile(capsys.readouterr().out)
    assert (z["bleibt_unterordner"], z["bleibt_fest"], z["bleibt_verknuepfung"], z["direkt"], z["tiefer"]) == \
        (1, 1, 1, 1, 1)
    for rel in (f"{M}/2020/unter/f.pdf", f"{VERS}/{FEST}/2019/g.pdf", f"{VERS}/2021/e.pdf", f"{M}/Sub/2017/h.pdf"):
        assert (ablage.wurzel / rel).is_file(), rel
    assert os.path.islink(ablage.wurzel / VERS / LINK / "2018")


def test_rueckbau_suffix(ablage, capsys):
    """Gleicher Name in zwei Jahresordnern: die zweite Datei bekommt `-2`; hatte der Nutzer ihren Namen bestaetigt, faellt
    die Bestaetigung weg (05u-Abweichung 3) und zaehlt als `namensbestaetigung_betroffen`."""
    assert ablage.main("lernen", str(ablage.wurzel)) == 0
    sicht = ae.Sicht(ae.lies(ablage.bereich)[0])
    x = sicht.an(f"{M}/2024/x.pdf")
    dokument = sicht.dokument(x["exemplar"])
    with ae.Schreiber(ablage.bereich, ablage.bereich.name, "test") as s:
        s.schreibe("bestaetigung", {"dokument": dokument, "exemplar": x["exemplar"], "feld": "name", "wert": "x.pdf",
                                    "wie": "nutzer", "korrektur": False, "ereignis": None})
    capsys.readouterr()
    assert durchlauf(ablage, "--ordner", VERS) == 0
    z = zeile(capsys.readouterr().out)
    assert (z["suffix"], z["namensbestaetigung_betroffen"]) == (2, 1)
    assert (ablage.wurzel / M / "x-2.pdf").read_bytes().endswith(b"2024/x.pdf")
    assert (ablage.wurzel / M / "x.pdf").read_bytes().endswith(b"2023/x.pdf")
    import ablage_referenz as are
    assert "name" not in are.gueltige_bestaetigungen(dokument, ae.Sicht(ae.lies(ablage.bereich)[0]))


def test_rueckbau_leerer_ordner_entfernt(ablage, capsys):
    assert durchlauf(ablage, "--ordner", VERS) == 0
    for jahr in ("2022", "2024"):
        assert not (ablage.wurzel / M / jahr).exists()
    zeilen = [json.loads(z) for z in journal_des_rueckbaus(ablage).read_text("ascii").splitlines()]
    entfernt = [z for z in zeilen if z.get("art") == "ordner_entfernt"]
    assert sorted(z["pfad"] for z in entfernt) == [f"{M}/2022", f"{M}/2023", f"{M}/2024"]
    letzte = max(i for i, z in enumerate(zeilen) if z.get("art") == "erledigt" and z.get("neu") == f"{M}/x-2.pdf")
    assert any(z.get("art") == "ordner_entfernt" and z["pfad"] == f"{M}/2024" for z in zeilen[letzte:])


def test_rueckbau_finder_rest(ablage, capsys):
    """Nur `.DS_Store` geht weg (Hauptsitzung 2026-11-30), mit Journalzeile davor; jeder andere Rest laesst den Ordner
    stehen (`ordner_bleibt`), ohne Halt."""
    assert durchlauf(ablage, "--ordner", VERS) == 0
    assert not (ablage.wurzel / M / "2023").exists()
    assert (ablage.wurzel / M / "2021" / ".notiz").read_bytes() == b"bleibt"
    assert not (ablage.wurzel / M / "2021" / "i.pdf").exists() and (ablage.wurzel / M / "i.pdf").is_file()
    zeilen = [json.loads(z) for z in journal_des_rueckbaus(ablage).read_text("ascii").splitlines()]
    (rest,) = [z for z in zeilen if z.get("art") == "finder_rest"]
    assert rest["pfad"] == f"{M}/2023/.DS_Store"
    assert zeile(capsys.readouterr().out)["ordner_bleibt"] == 1


def test_rueckbau_bytes_unveraendert(ablage, capsys):
    vorher = dateien(ablage)
    assert durchlauf(ablage, "--ordner", VERS) == 0
    nachher = dateien(ablage)
    for alt, neu in ZIELE.items():
        assert nachher[neu] == vorher[alt]
    liste = ae.lies(ablage.bereich)[0]
    gruppen = [e["daten"] for e in liste if e["art"] == "gruppe" and e["daten"]["art"] == "jahresordner_aufloesen"]
    assert len(gruppen) == 4 and {g["ergebnis"] for g in gruppen} == {"angewendet"}
    assert all(g["sicherung"]["art"] == "bewegung" and g["sicherung"]["schritte"] for g in gruppen)
    assert [e for e in liste if e["art"] == "kennzahl" and e["daten"].get("vorschlag_art") == "jahresordner"]
    zeilen = [json.loads(z) for z in journal_des_rueckbaus(ablage).read_text("ascii").splitlines()]
    schritte = [z for z in zeilen if z.get("art") == "verschiebe"]
    assert len(schritte) == 7
    assert all(z["grund"] == "jahresordner_aufloesen" and z["entscheid"] == "nutzer-2026-11-30" for z in schritte)


def test_rueckbau_idempotent(ablage, capsys):
    assert durchlauf(ablage, "--ordner", VERS) == 0
    nachher = dateien(ablage)
    capsys.readouterr()
    assert durchlauf(ablage, "--ordner", VERS) == 0
    z = zeile(capsys.readouterr().out)
    assert (z["aufgeloest"], z["dateien"], z["suffix"], z["ordner_entfernt"]) == (0, 0, 0, 0)
    assert z["gefunden"] == 5 and z["leer"] == 1                     # 2021 mit `.notiz` bleibt, jetzt ohne Datei
    assert dateien(ablage) == nachher


def test_rueckbau_rueckweg(ablage, capsys):
    vorher = dateien(ablage)
    assert durchlauf(ablage, "--ordner", VERS) == 0
    assert ablage.main("zurueck", str(journal_des_rueckbaus(ablage))) == 0
    assert dateien(ablage) == vorher
    for jahr in ("2022", "2023", "2024"):
        assert (ablage.wurzel / M / jahr).is_dir()


def test_rueckbau_keine_korrektur(ablage, capsys):
    """Der Rueckbau ist keine Korrektur vom Nutzer: `lernen` lernt daraus weder Ort noch Name noch Alias."""
    assert durchlauf(ablage, "--ordner", VERS) == 0
    arten = ("bestaetigung", "gelernt", "alias", "art_alias", "jahresordner")
    vorher = [e for e in ae.lies(ablage.bereich)[0] if e["art"] in arten]
    assert ablage.main("lernen", str(ablage.wurzel)) == 0
    assert [e for e in ae.lies(ablage.bereich)[0] if e["art"] in arten] == vorher == []
    sicht = ae.Sicht(ae.lies(ablage.bereich)[0])
    assert all(sicht.an(ziel)["herkunft"] != "nutzer" for ziel in ZIELE.values())


def test_rueckbau_halt_fortsetzen(ablage, capsys, monkeypatch):
    """Abbruch mitten im Rueckbau: die erste Gruppe ist erledigt, die zweite unberuehrt; der gleiche Aufruf setzt
    fort und endet mit denselben Pfaden wie ohne Halt. Eine zurueckgerollte Gruppe zaehlt als `fehler` (Exit 4)."""
    vorher = dateien(ablage)
    echt = aa._fuehre_gruppe_aus
    aufrufe = []

    def halt(g, *args, **kwargs):
        aufrufe.append(g["id"])
        if len(aufrufe) == 2:
            raise aa.Abbruch("erfundener Halt")
        return echt(g, *args, **kwargs)

    monkeypatch.setattr(aa, "_fuehre_gruppe_aus", halt)
    assert durchlauf(ablage, "--ordner", VERS) == 2
    assert (ablage.wurzel / M / "i.pdf").is_file() and (ablage.wurzel / M / "2022" / "y.pdf").is_file()
    assert not [e for e in ae.lies(ablage.bereich)[0] if e["art"] == "durchlauf"]       # Menge noch nicht eingefroren
    monkeypatch.setattr(aa, "_fuehre_gruppe_aus", echt)
    rollen = {"n": 0}
    bewege = __import__("ablage_umzug")._bewege

    def scheitert(wurzel, alt, neu, *args, **kwargs):
        if alt == f"{M}/2024/c.pdf" and not rollen["n"]:
            rollen["n"] += 1
            raise OSError(5, "erfunden")
        return bewege(wurzel, alt, neu, *args, **kwargs)

    monkeypatch.setattr("ablage_umzug._bewege", scheitert)
    capsys.readouterr()
    assert durchlauf(ablage, "--ordner", VERS) == 4
    z = zeile(capsys.readouterr().out)
    assert z["fehler"] == 1 and (ablage.wurzel / M / "2024" / "b.pdf").is_file()       # Gruppe 2024 zurueckgerollt
    assert durchlauf(ablage, "--ordner", VERS) == 0
    assert dateien(ablage) == {ZIELE.get(p, p): s for p, s in vorher.items()}


# --- Vorschau ---------------------------------------------------------------------------------------------------------

def _bereich_stand(o: Ort) -> dict[str, bytes]:
    return {p.relative_to(o.basis).as_posix(): p.read_bytes() for p in o.basis.rglob("*") if p.is_file()}


def test_vorschau_gleiche_zahlen(ablage, capsys):
    assert ablage.main("lernen", str(ablage.wurzel)) == 0
    capsys.readouterr()
    assert ablage.main("jahresordner", str(ablage.wurzel), "--ordner", VERS) == 0
    vorschau = capsys.readouterr().out
    assert durchlauf(ablage, "--ordner", VERS) == 0
    assert zeile(vorschau, vorschau=True) == zeile(capsys.readouterr().out) == ERWARTET
    assert "Jahresordner je Themenordner: 04=7 05=1" in vorschau
    assert "Nach dem Rückbau: absenderordner_mit_dateien=1 dateien_in_absenderordnern=8" in vorschau


def test_vorschau_schreibt_nichts(ablage, capsys):
    assert ablage.main("lernen", str(ablage.wurzel)) == 0
    vorher = (dateien(ablage), _bereich_stand(ablage), sorted(p.name for p in ablage.umzug.iterdir()),
              len(ae.lies(ablage.bereich)[0]))
    for argv in ((), ("--ordner", VERS), ("--referenz", VERS)):
        assert ablage.main("jahresordner", str(ablage.wurzel), *argv) == 0
    assert (dateien(ablage), _bereich_stand(ablage), sorted(p.name for p in ablage.umzug.iterdir()),
            len(ae.lies(ablage.bereich)[0])) == vorher
    assert (ablage.wurzel / M / "2023" / ".DS_Store").is_file()


def test_vorschau_nur_zahlen(ablage, capsys):
    assert ablage.main("lernen", str(ablage.wurzel)) == 0
    capsys.readouterr()
    assert ablage.main("jahresordner", str(ablage.wurzel)) == 0
    aus = capsys.readouterr().out
    z = zeile(aus, vorschau=True)
    assert (z["aufgeloest"], z["ausserhalb"]) == (5, 0)                 # ohne Menge: alle Themenordner
    nur_ziffern(aus)
    assert re.search(r"^Jahresordner je Themenordner: (\d\d=\d+ ?)+$", aus, re.M)


# --- Pruefung des Vorschlags ------------------------------------------------------------------------------------------

def _vorschlag(o: Ort, gruppe: dict, art: str = "jahresordner") -> dict:
    return {"schema": aa.SCHEMA_VORSCHLAG, "art": art, "wurzel": str(o.wurzel), "wurzel_id": o.bereich.name,
            "umfang": sorted({g.split("/", 1)[0] for g in (gruppe["schritte"][0]["alt"],)}), "codestand": "x",
            "modell": "", "erstellt_ns": 1, "inventar_ereignis": None, "kennzahl": None, "gruppen": [gruppe]}


def _gruppe(ordner: str, alt: str, neu: str, art: str = "jahresordner_aufloesen") -> dict:
    return {"id": "a" * 32, "art": art, "ordner_weg": [ordner],
            "schritte": [{"op": "verschiebe", "exemplar": "e1", "alt": alt, "neu": neu, "sha256": "b" * 64,
                          "groesse": 1, "grund": "jahresordner_aufloesen", "zusatz": {}}],
            "soll": [{"pfad": neu, "sha256": "b" * 64}], "nicht_mehr": [{"pfad": alt}]}


def test_ordner_weg_geprueft(ablage, capsys):
    gut = _gruppe(f"{M}/2023", f"{M}/2023/a.pdf", f"{M}/a.pdf")
    aa.pruefe_vorschlag(_vorschlag(ablage, gut))
    for schlecht, art in ((_gruppe(f"{M}/2023", f"{M}/2023/a.pdf", f"{M}/a.pdf", art="ablegen"), "jahresordner"),
                          (gut, "pruefen"),
                          (_gruppe(f"{M}/2022", f"{M}/2023/a.pdf", f"{M}/a.pdf"), "jahresordner"),
                          (_gruppe(f"{M}/2023", f"{M}/2023/a.pdf", f"{VERS}/a.pdf"), "jahresordner"),
                          (_gruppe(f"{VERS}/2023", f"{VERS}/2023/a.pdf", f"{VERS}/a.pdf"), "jahresordner"),
                          (_gruppe(f"{M}/Akten", f"{M}/Akten/a.pdf", f"{M}/a.pdf"), "jahresordner")):
        with pytest.raises(aa.Abbruch):
            aa.pruefe_vorschlag(_vorschlag(ablage, schlecht, art))
    ohne = {k: v for k, v in gut.items() if k != "ordner_weg"}
    with pytest.raises(aa.Abbruch):
        aa.pruefe_vorschlag(_vorschlag(ablage, ohne))
    steuer = _vorschlag(ablage, _gruppe(f"{STEUER}/A/2024", f"{STEUER}/A/2024/s.pdf", f"{STEUER}/A/s.pdf"))
    datei = aa.schreibe_vorschlag(ablage.bereich, steuer)
    vorher = dateien(ablage)
    assert ablage.main("anwenden", str(datei)) == 2                       # Steuerordner: Abbruch vor dem Journal
    assert dateien(ablage) == vorher


# --- `jahresordner --anwenden` (03-05w): nur der Rueckbau, sonst nichts ---------------------------------------------

SAUBER = {f"{M}/2023/a.pdf": f"{M}/a.pdf", f"{M}/2024/b.pdf": f"{M}/b.pdf", f"{M}/2024/c.pdf": f"{M}/c.pdf"}


@pytest.fixture
def sauber(tmp_path, monkeypatch):
    """Zwei saubere Jahresordner im Themenordner, je einer ausserhalb und im Steuerordner, dazu zwei Dateien ohne
    Jahresordner. Die Stufen des Durchlaufs und das Einfrieren der Menge sind verboten."""
    o = ablage_mit(tmp_path, monkeypatch)

    def verboten(*_a, **_k):
        raise AssertionError("--anwenden darf nur den Rueckbau ausfuehren")

    monkeypatch.setattr(adl, "_menge", verboten)
    for stufe in adl.STUFE:
        monkeypatch.setitem(adl.STUFE, stufe, verboten)
    monkeypatch.setattr(adl.ab, "vorschlag", verboten)
    monkeypatch.setattr(adl.ad, "aufraeumen", verboten)
    for rel in (*SAUBER, f"{WOHNEN}/{BEISPIEL}/2022/d.pdf", f"{STEUER}/2024/s.pdf", f"{VERS}/scan.pdf",
                f"{M}/lose.pdf"):
        _datei(o, rel)
    (o.wurzel / M / "2023" / ".DS_Store").write_bytes(b"\0finder")
    return o


def anwenden(o: Ort, *argv: str, sichere: bool = True) -> int:
    extra = ("--sicherung", str(o.sichere())) if sichere else ()
    return o.main("jahresordner", str(o.wurzel), *argv, "--anwenden", *extra)


def journale(o: Ort) -> list[Path]:
    return sorted(o.umzug.glob("journal-*.jsonl"))


def test_anwenden_nur_rueckbau(sauber, capsys):
    """Genau die Dateien der Vorschau wechseln den Ort; Namen und Bytes bleiben, alles andere bleibt liegen."""
    assert sauber.main("lernen", str(sauber.wurzel)) == 0
    capsys.readouterr()
    assert sauber.main("jahresordner", str(sauber.wurzel), "--ordner", VERS) == 0
    vorschau = zeile(capsys.readouterr().out, vorschau=True)
    vorher = dateien(sauber)
    assert anwenden(sauber, "--ordner", VERS) == 0
    aus = capsys.readouterr().out
    assert zeile(aus) == vorschau
    assert (vorschau["gefunden"], vorschau["dateien"], vorschau["suffix"], vorschau["ausserhalb"]) == (3, 3, 0, 1)
    nachher = dateien(sauber)
    assert nachher == {SAUBER.get(p, p): s for p, s in vorher.items()}
    assert sorted(Path(p).name for p in nachher) == sorted(Path(p).name for p in vorher)
    assert not (sauber.wurzel / M / "2023").exists() and not (sauber.wurzel / M / "2024").exists()
    assert (sauber.wurzel / WOHNEN / BEISPIEL / "2022" / "d.pdf").is_file()
    assert (sauber.wurzel / STEUER / "2024" / "s.pdf").is_file()
    (journal,) = journale(sauber)
    assert aus.index(f"Journal: {journal.name}") < aus.index("Jahresordner: ")
    assert "Durchlauf: " not in aus.replace("nachgetragen", "") and "vorschau=1" not in aus
    nur_ziffern(aus.replace(journal.name, "J"))


def test_anwenden_keine_namen_keine_menge(sauber, capsys):
    """Kein Ereignis `durchlauf`, `kette` oder `referenzmenge`; die einzige Gruppe ist der Rueckbau, mit Nachweis."""
    assert anwenden(sauber, "--referenz", VERS) == 0
    liste = ae.lies(sauber.bereich)[0]
    assert not [e for e in liste if e["art"] in ("durchlauf", "durchlauf_ende", "kette", "referenzmenge",
                                                 "bestaetigung", "gelernt", "alias", "art_alias")]
    gruppen = [e["daten"] for e in liste if e["art"] == "gruppe"]
    assert len(gruppen) == 2 and {g["art"] for g in gruppen} == {"jahresordner_aufloesen"}
    assert all(g["ergebnis"] == "angewendet" and g["sicherung"]["schritte"] for g in gruppen)


@pytest.mark.parametrize("draussen", [0, 1])
def test_anwenden_zweiter_lauf(sauber, capsys, draussen):
    """Der zweite Lauf bewegt nichts. `gefunden=0`, wenn ausserhalb der Menge kein Jahresordner liegt; sonst zaehlt
    `gefunden` wie im durchlauf nur diese (`ausserhalb`)."""
    if not draussen:
        (sauber.wurzel / WOHNEN / BEISPIEL / "2022" / "d.pdf").unlink()
        (sauber.wurzel / WOHNEN / BEISPIEL / "2022").rmdir()
    assert anwenden(sauber, "--ordner", VERS) == 0
    nachher = dateien(sauber)
    capsys.readouterr()
    assert anwenden(sauber, "--ordner", VERS) == 0
    aus = capsys.readouterr().out
    z = zeile(aus)
    assert (z["gefunden"], z["ausserhalb"], z["aufgeloest"], z["dateien"], z["fehler"]) == \
        (draussen, draussen, 0, 0, 0)
    assert "Journal: " not in aus and len(journale(sauber)) == 1
    assert dateien(sauber) == nachher


def test_anwenden_rueckweg(sauber, capsys):
    vorher = dateien(sauber)
    assert anwenden(sauber, "--ordner", VERS) == 0
    (journal,) = journale(sauber)
    assert sauber.main("zurueck", str(journal)) == 0
    assert dateien(sauber) == vorher
    for jahr in ("2023", "2024"):
        assert (sauber.wurzel / M / jahr).is_dir()


def test_anwenden_wie_im_durchlauf(ablage, capsys):
    """Auf dem Satz mit allen Sonderfaellen dasselbe Ergebnis und dieselben Zahlen wie der Rueckbau im durchlauf."""
    vorher = dateien(ablage)
    assert anwenden(ablage, "--ordner", VERS) == 0
    assert zeile(capsys.readouterr().out) == ERWARTET
    assert dateien(ablage) == {ZIELE.get(p, p): s for p, s in vorher.items()}


@pytest.mark.parametrize("fall", ["ohne_option", "kein_ordner", "alt"])
def test_anwenden_ohne_gueltige_sicherung(sauber, capsys, fall):
    """Fehlende oder alte Sicherung: Abbruch (Exit 2) vor dem Journal, nichts bewegt."""
    argv = ["jahresordner", str(sauber.wurzel), "--ordner", VERS, "--anwenden"]
    if fall == "kein_ordner":
        argv += ["--sicherung", str(sauber.tmp / "gibt-es-nicht")]
    if fall == "alt":
        argv += ["--sicherung", str(sauber.sichere())]
        _datei(sauber, f"{M}/2024/neu.pdf")
    vorher = dateien(sauber)
    assert sauber.main(*argv) == 2
    aus = capsys.readouterr().out
    assert "Abbruch: " in aus and "Jahresordner: " not in aus
    assert dateien(sauber) == vorher and journale(sauber) == []
    assert (sauber.wurzel / M / "2023" / ".DS_Store").is_file()


@pytest.mark.parametrize("argv", [("--anwenden",), ("--anwenden", "--ordner", STEUER),
                                  ("--ordner", VERS)])
def test_anwenden_falscher_aufruf(sauber, capsys, argv):
    """`--anwenden` verlangt `--ordner` oder `--referenz` (nie den Steuerordner); `--sicherung` gilt nur damit."""
    vorher = dateien(sauber)
    assert sauber.main("jahresordner", str(sauber.wurzel), *argv, "--sicherung", str(sauber.sichere())) == 2
    assert dateien(sauber) == vorher and journale(sauber) == []


def test_anwenden_exit_fehler(sauber, capsys, monkeypatch):
    """Zurueckgerollte Gruppe: `fehler=1`, Exit 4 wie im durchlauf."""
    echt = um._bewege

    def scheitert(wurzel, alt, neu, *args, **kwargs):
        if alt == f"{M}/2024/c.pdf":
            raise OSError(5, "erfunden")
        return echt(wurzel, alt, neu, *args, **kwargs)

    monkeypatch.setattr(um, "_bewege", scheitert)
    assert anwenden(sauber, "--ordner", VERS) == 4
    assert zeile(capsys.readouterr().out)["fehler"] == 1
    assert (sauber.wurzel / M / "2024" / "b.pdf").is_file() and (sauber.wurzel / M / "a.pdf").is_file()


def test_anwenden_exit_soll_abweichung(sauber, capsys, monkeypatch):
    monkeypatch.setattr(aa, "soll_abweichungen", lambda *_a: 1)
    assert anwenden(sauber, "--ordner", VERS) == 1
    assert "Halt: " in capsys.readouterr().out
