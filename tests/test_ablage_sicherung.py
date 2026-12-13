"""Sicherung je Operation (Plan 03-05j, 03-SOLL 8, B26) und Sicherung der Arbeitsdaten (B09).

Nur erfundene Dateien in tmp, kein Modell, kein Netz. Platzhalter (nur online) werden ueber die Dateinummer
simuliert; ihr Inhalt wird nie gelesen.
"""

from __future__ import annotations

import json
import re
import os
import stat
from pathlib import Path

import ablage_anwenden as aa
import ablage_ereignisse as ae
import ablage_umzug as um
import lokal_aufbereiten as auf
from tests.test_ablage_anwenden import BANK, GEHEIM, _nur_zahlen, _sha, _zustand, ort, umbenennen

FIXTURES = (ort,)                        # Fixture aus test_ablage_anwenden (Wurzel, Freigabe, Arbeitsbereich in tmp)

SCAN = f"{BANK}/scan_0001.pdf"
ALT = b"%PDF bank-1"
NEU = b"%PDF bank-1 verbessert"


def verbessern_gruppe(o, sicht: ae.Sicht, rel: str, neu: bytes) -> dict:
    """Wie `ablage_verbessern._gruppe`: Original ins Archiv, neue Fassung an den alten Pfad."""
    x = sicht.an(rel)
    bau = o.bereich / "verbessern" / f"bau-{os.urandom(4).hex()}"
    bau.mkdir(parents=True)
    (bau / "neu.pdf").write_bytes(neu)
    archivpfad = f"99_Archiv/verbessert/{rel}"
    return {"id": os.urandom(16).hex(), "art": "verbessern", "schritte": [
        {"op": "verschiebe", "exemplar": x["exemplar"], "alt": rel, "neu": archivpfad, "sha256": x["sha256"],
         "groesse": x["groesse"], "grund": "verbessert", "zusatz": {"herkunft": "alt"}},
        {"op": "veroeffentliche", "quelle": str((bau / "neu.pdf").relative_to(o.bereich)), "neu": rel,
         "sha256": _sha(neu), "grund": "verbessert",
         "zusatz": {"herkunft": "alt",
                    "beziehung": {"art": "verbessert", "alt": {"sha256": x["sha256"], "exemplar": x["exemplar"]}}}}],
        "soll": [{"pfad": rel, "sha256": _sha(neu)}, {"pfad": archivpfad, "sha256": x["sha256"]}],
        "nicht_mehr": []}


def _still(_text: str) -> None:
    pass


def _als_platzhalter(monkeypatch, *pfade: Path) -> None:
    """Diese Dateien gelten als nur online; ihr Inhalt darf nicht gelesen werden."""
    inos = {os.lstat(p).st_ino for p in pfade}
    echt_platzhalter, echt_sha = um.ist_platzhalter, auf.sha256_von
    monkeypatch.setattr(um, "ist_platzhalter", lambda st: st.st_ino in inos or echt_platzhalter(st))

    def nie_lesen(pfad):
        assert os.lstat(pfad).st_ino not in inos, "Platzhalter gelesen"
        return echt_sha(pfad)

    monkeypatch.setattr(auf, "sha256_von", nie_lesen)


# --- Task 1: Sicherung je Operation ---------------------------------------------------------------------------

def test_tracer_original_vor_ersetzen_und_zurueck(ort, capsys):
    sicht = ort.sicht()
    dokument = sicht.an(SCAN)["exemplar"]
    datei = ort.vorschlag([verbessern_gruppe(ort, sicht, SCAN, NEU)], art="verbessern")
    kopie = ort.bereich / "originale" / f"{_sha(ALT)}.pdf"
    gesehen = []
    echt = um.verschiebe_ohne_ueberschreiben

    def spion(quelle, ziel):
        if Path(ziel) == ort.wurzel / SCAN:                  # die neue Fassung ersetzt das Original
            gesehen.append(kopie.is_file() and kopie.read_bytes() == ALT)
        echt(quelle, ziel)

    zahlen = aa.anwenden(datei, ort.basis, ort.umzug, verschieben=spion, melde=_still)
    assert aa.exitcode(zahlen) == 0 and gesehen == [True]
    assert not (ort.umzug / "sicherung-marke.json").exists()
    assert kopie.read_bytes() == ALT and stat.S_IMODE(kopie.stat().st_mode) == 0o400
    assert (ort.wurzel / SCAN).read_bytes() == NEU
    (g,) = ort.ereignisse("gruppe")
    nachweis = g["daten"]["sicherung"]
    assert nachweis["art"] == "original" and nachweis["sha256"] == _sha(ALT)
    assert nachweis["datei"] == f"originale/{_sha(ALT)}.pdf"

    (ort.wurzel / "99_Archiv" / "verbessert" / SCAN).unlink()      # die Archivkopie ist weg
    assert ort.main("zurueck", str(ort.wurzel), "--datei", SCAN) == 0
    _nur_zahlen(capsys.readouterr().out)
    assert (ort.wurzel / SCAN).read_bytes() == ALT
    assert (ort.wurzel / "99_Archiv" / "verbessert-zurueck" / SCAN).read_bytes() == NEU
    assert kopie.read_bytes() == ALT and stat.S_IMODE(kopie.stat().st_mode) == 0o400
    sicht = ort.sicht()
    assert sicht.an(SCAN)["exemplar"] == dokument                   # dasselbe Dokument, nicht ein neues


def test_platzhalter_original_ausgelassen(ort, monkeypatch, capsys):
    sicht = ort.sicht()
    datei = ort.vorschlag([verbessern_gruppe(ort, sicht, SCAN, NEU)], art="verbessern")
    vorher = _zustand(ort.wurzel)
    _als_platzhalter(monkeypatch, ort.wurzel / SCAN)
    assert ort.main("anwenden", str(datei)) == 4
    _nur_zahlen(capsys.readouterr().out)
    assert _zustand(ort.wurzel) == vorher
    assert not (ort.bereich / "originale").exists() or not list((ort.bereich / "originale").iterdir())
    (g,) = ort.ereignisse("gruppe")
    assert g["daten"]["ergebnis"] == "ausgelassen" and g["daten"]["grund"] == "original_nicht_gesichert"


def test_bewegung_mit_nachweis_ohne_vollsicherung(ort, capsys):
    sicht = ort.sicht()
    ino = os.lstat(ort.wurzel / SCAN).st_ino
    datei = ort.vorschlag([umbenennen(sicht, SCAN, f"{BANK}/Brief-20240101.pdf", art="ablegen")])
    assert ort.main("anwenden", str(datei)) == 0
    _nur_zahlen(capsys.readouterr().out)
    assert (ort.wurzel / BANK / "Brief-20240101.pdf").read_bytes() == ALT
    (g,) = ort.ereignisse("gruppe")
    nachweis = g["daten"]["sicherung"]
    assert nachweis["art"] == "bewegung"
    (schritt,) = nachweis["schritte"]
    assert schritt == {"exemplar": sicht.an(SCAN)["exemplar"], "alt": SCAN, "sha256": _sha(ALT),
                       "groesse": len(ALT), "ino": ino}
    (journal,) = ort.umzug.glob("journal-*.jsonl")
    (zeile,) = [json.loads(z) for z in journal.read_text("ascii").splitlines() if '"verschiebe"' in z]
    assert zeile["ino"] == ino and zeile["sha256"] == _sha(ALT) and zeile["alt"] == SCAN
    assert not (ort.umzug / "sicherung-marke.json").exists()


def test_nachweis_fehlt(ort, capsys):
    sicht = ort.sicht()
    g = umbenennen(sicht, SCAN, f"{BANK}/Brief-20240101.pdf")
    g["schritte"][0]["sha256"] = None
    datei = ort.vorschlag([g])
    vorher = _zustand(ort.wurzel)
    assert ort.main("anwenden", str(datei)) == 4
    assert _zustand(ort.wurzel) == vorher
    (e,) = ort.ereignisse("gruppe")
    assert e["daten"]["ergebnis"] == "ausgelassen" and e["daten"]["grund"] == "nachweis_fehlt"


def test_vollsicherung_auf_wunsch(ort, capsys):
    sicht = ort.sicht()
    datei = ort.vorschlag([umbenennen(sicht, SCAN, f"{BANK}/Brief-20240101.pdf")])
    vorher = _zustand(ort.wurzel)
    sicherung = ort.sichere()
    (sicherung / BANK / "scan_0002.pdf").unlink()
    assert ort.main("anwenden", str(datei), "--sicherung", str(sicherung)) == 2     # mit Luecke: nichts bewegt
    assert _zustand(ort.wurzel) == vorher and not list(ort.umzug.glob("journal-*.jsonl"))
    um.inventar(ort.wurzel, ort.umzug)                               # Ganzinventar, dann Marke der ganzen Wurzel
    um.sicherung_pruefen(ort.wurzel, ort.sichere(), ort.umzug)
    (ort.sicherung / BANK / "scan_0002.pdf").unlink()                # seither veraltet: ohne Schalter egal
    assert ort.main("anwenden", str(datei)) == 0
    assert (ort.wurzel / BANK / "Brief-20240101.pdf").exists()
    _nur_zahlen(capsys.readouterr().out)


# --- Task 2: Inventar nur ueber den Umfang ---------------------------------------------------------------------

WOHNEN = f"05_Wohnen-{GEHEIM}"
MIETE = f"{WOHNEN}/Miete.pdf"


def _gehasht(monkeypatch, wurzel: Path) -> list[str]:
    """Spion auf das Hashen: welche Dateien unter der Wurzel werden gelesen?"""
    gelesen: list[str] = []
    echt = auf.sha256_von

    def spion(pfad):
        p = Path(pfad)
        if wurzel in p.parents:
            gelesen.append(p.relative_to(wurzel).as_posix())
        return echt(pfad)

    monkeypatch.setattr(auf, "sha256_von", spion)
    return gelesen


def test_inventar_nur_im_umfang(ort, monkeypatch):
    gelesen = _gehasht(monkeypatch, ort.wurzel)
    zahlen = um.inventar(ort.wurzel, ort.umzug, umfang=[BANK, "98_Unklar"])
    assert sorted(gelesen) == [SCAN, f"{BANK}/scan_0002.pdf"]
    inv = um.lade_inventar(ort.umzug, ort.wurzel)
    assert sorted(d["pfad"] for d in inv["dateien"] if d["sha256"]) == sorted(gelesen)
    (aussen,) = [d for d in inv["dateien"] if not d["sha256"]]           # nur Metadaten, nie gelesen
    assert aussen["pfad"] == MIETE and aussen["ausserhalb"] is True and aussen["ino"]
    assert inv["umfang"] == [BANK, "98_Unklar"] and inv["ausserhalb"] == 1
    assert zahlen["dateien"] == 2 and zahlen["ausserhalb"] == 1
    ae.nachtragen(ort.bereich, ort.umzug)
    (stand,) = ort.ereignisse("inventarstand")
    assert stand["daten"]["umfang"] == [BANK, "98_Unklar"]
    gelesen.clear()
    um.inventar(ort.wurzel, ort.umzug)                               # ohne Umfang wie bisher: ganze Wurzel
    assert len(gelesen) == 3 and "umfang" not in um.lade_inventar(ort.umzug, ort.wurzel)


def test_ausserhalb_nie_fehlend(ort):
    sicht = ort.sicht()                                               # Ganzinventar: alle drei bekannt
    miete = sicht.an(MIETE)["exemplar"]
    zwei = sicht.an(f"{BANK}/scan_0002.pdf")["exemplar"]
    (ort.wurzel / MIETE).unlink()                                     # ausserhalb weg: nicht gesehen
    (ort.wurzel / BANK / "scan_0002.pdf").unlink()                    # im Umfang weg: fehlt
    um.inventar(ort.wurzel, ort.umzug, umfang=[BANK])
    ae.nachtragen(ort.bereich, ort.umzug)
    fehlt = {e["daten"]["exemplar"] for e in ort.ereignisse("exemplar_fehlt")}
    assert fehlt == {zwei} and miete not in fehlt
    sicht = ae.Sicht(ae.lies(ort.bereich)[0])
    assert sicht.an(SCAN) is not None and not sicht.x[miete]["fehlt"]
    assert not ort.ereignisse("exemplar_neu")[3:]                    # ausserhalb entsteht kein neues Exemplar


def test_platzhalter_ausserhalb_nur_gezaehlt(ort, monkeypatch, capsys):
    sicht = ort.sicht()
    datei = ort.vorschlag([umbenennen(sicht, SCAN, f"{BANK}/Brief-20240101.pdf")])
    _als_platzhalter(monkeypatch, ort.wurzel / MIETE)
    gelesen = _gehasht(monkeypatch, ort.wurzel)
    zahlen = aa.anwenden(datei, ort.basis, ort.umzug, melde=_still)
    assert aa.exitcode(zahlen) == 0 and zahlen["ausserhalb_platzhalter"] == 1
    assert (ort.wurzel / BANK / "Brief-20240101.pdf").is_file()
    assert not [p for p in gelesen if p.startswith(WOHNEN)]
    inv = um.lade_inventar(ort.umzug, ort.wurzel)
    assert inv["umfang"] == [BANK] and inv["ausserhalb_platzhalter"] == 1


def test_platzhalter_bewegung_nach_groesse(ort, monkeypatch, capsys):
    sicht = ort.sicht()
    zwei = f"{BANK}/scan_0002.pdf"
    datei = ort.vorschlag([umbenennen(sicht, SCAN, f"{BANK}/Brief-1.pdf", art="ablegen"),
                           umbenennen(sicht, zwei, f"{BANK}/Brief-2.pdf", art="ablegen")])
    ersatz = ort.wurzel / BANK / "ersatz.tmp"                         # gleiche Groesse, andere Datei(nummer)
    ersatz.write_bytes(b"%PDF bank-X")
    os.replace(ersatz, ort.wurzel / zwei)
    _als_platzhalter(monkeypatch, ort.wurzel / SCAN, ort.wurzel / zwei)
    zahlen = aa.anwenden(datei, ort.basis, ort.umzug, melde=_still)
    assert aa.exitcode(zahlen) == 4 and zahlen["angewendet"] == 1
    assert zahlen["grund_platzhalter_veraendert"] == 1
    assert (ort.wurzel / BANK / "Brief-1.pdf").is_file() and not (ort.wurzel / SCAN).exists()
    assert (ort.wurzel / zwei).is_file() and not (ort.wurzel / BANK / "Brief-2.pdf").exists()
    grund = {e["daten"]["ergebnis"]: e["daten"]["grund"] for e in ort.ereignisse("gruppe")}
    assert grund == {"angewendet": "", "ausgelassen": "platzhalter_veraendert"}


# --- Task 3: Arbeitsdaten inkrementell sichern ------------------------------------------------------------------

def _asi():
    import ablage_sicherung
    return ablage_sicherung


def _arbeitsdaten(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Erfundene Arbeitsdaten: Arbeitsbereich mit Segment (0600), Vorschlag und Original (0400), Umzugsordner."""
    basis, umzug = tmp_path / "arbeit" / "ablage", tmp_path / "arbeit" / "umzug"
    bereich = basis / "0123456789abcdef"
    for rel, inhalt, modus in (("wurzel.json", b'{"schema": "erfunden"}', 0o600),
                               ("ereignisse/werkzeug-1.jsonl", b'{"art": "lauf"}\n', 0o600),
                               ("vorschlaege/vorschlag-1.json", b'{"gruppen": []}', 0o400),
                               ("originale/" + "a" * 64 + ".pdf", b"%PDF erfunden", 0o400),
                               ("stand.json", b"{}", 0o600),
                               ("register.db", b"sicht", 0o600), ("seite.html", b"<p>", 0o600),
                               ("text/notiz.html", b"<p>", 0o600), ("bilder/a.png", b"png", 0o600),
                               ("vorschau/b.png", b"png", 0o600), ("seiten/c.png", b"png", 0o600),
                               ("bau-1/d.pdf", b"%PDF", 0o600), ("verlauf/register-1.db", b"db", 0o600)):
        pfad = bereich / rel
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_bytes(inhalt)
        pfad.chmod(modus)
    umzug.mkdir(parents=True)
    for name in ("journal-20261129-000000.jsonl", "zuordnung.yaml", "inventar.json", "vorschlag-1.json"):
        (umzug / name).write_bytes(b'{"erfunden": 1}\n')
    return basis, umzug, tmp_path / "sicherung-arbeitsdaten"


def _manifest(ziel: Path) -> dict[str, dict]:
    stand = {}
    for zeile in (ziel / "manifest.jsonl").read_text("ascii").splitlines():
        e = json.loads(zeile)
        stand[e["pfad"]] = e
    return stand


GESICHERT = {"ablage/0123456789abcdef/wurzel.json", "ablage/0123456789abcdef/ereignisse/werkzeug-1.jsonl",
             "ablage/0123456789abcdef/vorschlaege/vorschlag-1.json",
             f"ablage/0123456789abcdef/originale/{'a' * 64}.pdf", "ablage/0123456789abcdef/stand.json",
             "umzug/journal-20261129-000000.jsonl", "umzug/zuordnung.yaml", "umzug/inventar.json"}


def _im_ziel(ziel: Path) -> set[str]:
    return {p.relative_to(ziel).as_posix() for p in ziel.rglob("*") if p.is_file() and p.name != "manifest.jsonl"}


def test_arbeitsdaten_erst_und_inkrementell(tmp_path):
    asi = _asi()
    basis, umzug, ziel = _arbeitsdaten(tmp_path)
    zahlen = asi.sichere_arbeitsdaten(basis, umzug, ziel)
    assert zahlen["neu"] == len(GESICHERT) and zahlen["fehler"] == 0
    assert _im_ziel(ziel) == GESICHERT and set(_manifest(ziel)) == GESICHERT
    for pfad, e in _manifest(ziel).items():
        assert e["sha256"] == _sha((ziel / pfad).read_bytes()) and e["groesse"] == (ziel / pfad).stat().st_size
        assert e["art"] in ("link", "kopie") and e["zeit"]
    zahlen = asi.sichere_arbeitsdaten(basis, umzug, ziel)
    assert zahlen["neu"] == 0 and zahlen["unveraendert"] == len(GESICHERT)
    segment = basis / "0123456789abcdef" / "ereignisse" / "werkzeug-1.jsonl"
    with segment.open("ab") as f:
        f.write(b'{"art": "lauf_ende"}\n')
    (umzug / "journal-20261129-000001.jsonl").write_bytes(b'{"art": "kopf"}\n')
    zahlen = asi.sichere_arbeitsdaten(basis, umzug, ziel)
    assert zahlen["neu"] == 2 and zahlen["unveraendert"] == len(GESICHERT) - 1
    assert (ziel / "ablage/0123456789abcdef/ereignisse/werkzeug-1.jsonl").read_bytes() == segment.read_bytes()
    assert _manifest(ziel)["umzug/journal-20261129-000001.jsonl"]["art"] == "kopie"


def test_segment_kopie_vorschlag_link(tmp_path):
    asi = _asi()
    basis, umzug, ziel = _arbeitsdaten(tmp_path)
    asi.sichere_arbeitsdaten(basis, umzug, ziel)
    bereich, gesichert = basis / "0123456789abcdef", ziel / "ablage" / "0123456789abcdef"
    segment = bereich / "ereignisse" / "werkzeug-1.jsonl"
    assert (gesichert / "ereignisse" / "werkzeug-1.jsonl").stat().st_ino != segment.stat().st_ino
    vorschlag = bereich / "vorschlaege" / "vorschlag-1.json"
    assert (gesichert / "vorschlaege" / "vorschlag-1.json").stat().st_ino == vorschlag.stat().st_ino
    stand = _manifest(ziel)
    assert stand["ablage/0123456789abcdef/ereignisse/werkzeug-1.jsonl"]["art"] == "kopie"
    assert stand["ablage/0123456789abcdef/vorschlaege/vorschlag-1.json"]["art"] == "link"
    vorher = (gesichert / "ereignisse" / "werkzeug-1.jsonl").read_bytes()
    segment.write_bytes(b"kaputt")                                  # ein Fehler am Segment trifft die Sicherung nicht
    assert (gesichert / "ereignisse" / "werkzeug-1.jsonl").read_bytes() == vorher


def test_sichten_nicht_gesichert(tmp_path):
    asi = _asi()
    basis, umzug, ziel = _arbeitsdaten(tmp_path)
    asi.sichere_arbeitsdaten(basis, umzug, ziel)
    im_ziel = _im_ziel(ziel)
    for sicht in ("register.db", ".html", "/bilder/", "/vorschau/", "/seiten/", "/bau-", "/verlauf/",
                  "umzug/vorschlag-"):
        assert not [p for p in im_ziel if sicht in p], sicht


def test_abbruch_beim_kopieren(tmp_path, monkeypatch):
    asi = _asi()
    basis, umzug, ziel = _arbeitsdaten(tmp_path)
    echt = asi._ersetze
    aufrufe = []

    def bricht(quelle, ziel_):
        aufrufe.append(1)
        if len(aufrufe) == 2:
            raise OSError("eingeschleust")
        echt(quelle, ziel_)

    monkeypatch.setattr(asi, "_ersetze", bricht)
    try:
        asi.sichere_arbeitsdaten(basis, umzug, ziel)
    except OSError:
        pass
    else:
        raise AssertionError("Abbruch erwartet")
    monkeypatch.setattr(asi, "_ersetze", echt)
    fertig = {p for p in _im_ziel(ziel) if not Path(p).name.startswith(asi.TEMP)}
    assert len(fertig) == 1 and set(_manifest(ziel)) == fertig     # keine halbe Datei unter ihrem Namen
    for pfad in fertig:
        assert _manifest(ziel)[pfad]["sha256"] == _sha((ziel / pfad).read_bytes())
    zahlen = asi.sichere_arbeitsdaten(basis, umzug, ziel)
    assert zahlen["neu"] == len(GESICHERT) - 1 and zahlen["fehler"] == 0
    assert _im_ziel(ziel) == GESICHERT                              # temporaere Reste weggeraeumt
    for pfad, e in _manifest(ziel).items():
        assert e["sha256"] == _sha((ziel / pfad).read_bytes())


def test_ziel_cloud_oder_wurzel_abgewiesen(tmp_path, monkeypatch):
    import ablage_freigabe as af
    import pytest

    asi = _asi()
    basis, umzug, _ziel = _arbeitsdaten(tmp_path)
    wolke = tmp_path / "CloudStorage"
    (wolke / "Anbieter").mkdir(parents=True)
    monkeypatch.setattr(af, "CLOUD_ORDNER", (wolke,))
    monkeypatch.setattr(um, "CLOUD_ORDNER", (wolke,))
    wurzel = tmp_path / f"Ablage-{GEHEIM}"
    wurzel.mkdir()
    liste = tmp_path / "freigabe.yaml"
    liste.write_text(f"freigegeben:\n  - {json.dumps(str(wurzel))}\n", encoding="utf-8")
    liste.chmod(0o600)
    monkeypatch.setattr(af, "FREIGABE", liste)
    for ziel, meldung in ((wolke / "Anbieter" / "sicherung", "Cloud"), (wurzel / "sicherung", "Wurzel"),
                          (basis / "sicherung", "Quellordner"), (umzug / "x", "Quellordner"),
                          (tmp_path / "arbeit", "Quellordner")):
        with pytest.raises(af.Abbruch, match=meldung) as fehler:
            asi.sichere_arbeitsdaten(basis, umzug, ziel)
        assert GEHEIM not in str(fehler.value)
        assert not ziel.exists() or ziel == tmp_path / "arbeit"          # nichts angelegt
    eigenes = tmp_path / "platte" / "sicherung"
    liste.write_text(f"freigegeben:\n  - {json.dumps(str(wurzel))}\narbeitssicherung: {json.dumps(str(eigenes))}\n",
                     encoding="utf-8")
    assert af.arbeitssicherung() == eigenes
    asi.sichere_arbeitsdaten(basis, umzug)                            # Ziel aus freigabe.yaml
    assert _im_ziel(eigenes) == GESICHERT
    liste.write_text(f"freigegeben:\n  - {json.dumps(str(wurzel))}\n"
                     f"arbeitssicherung: {json.dumps(str(wolke / 'Anbieter'))}\n", encoding="utf-8")
    with pytest.raises(af.Abbruch, match="Cloud"):
        asi.sichere_arbeitsdaten(basis, umzug)


def test_sicherung_in_tests_unter_tmp(tmp_path):
    import subprocess
    import sys

    asi = _asi()
    assert tmp_path in Path(asi.SICHERUNG_ARBEITSDATEN).parents
    lauf = subprocess.run([sys.executable, "-c", "import ablage_sicherung as a; print(a.SICHERUNG_ARBEITSDATEN)"],
                          cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True, check=True)
    assert tmp_path in Path(lauf.stdout.strip()).parents


def test_anwenden_sichert_am_ende(ort, capsys, monkeypatch):
    asi = _asi()
    sicht = ort.sicht()
    datei = ort.vorschlag([umbenennen(sicht, SCAN, f"{BANK}/Brief-20240101.pdf")])
    assert ort.main("anwenden", str(datei)) == 0
    aus = capsys.readouterr().out
    assert re.search(r"^Sicherung: neu=\d+ unveraendert=\d+ fehler=0$", aus, re.M), aus
    _nur_zahlen(aus)
    gesichert = _manifest(Path(asi.SICHERUNG_ARBEITSDATEN))
    assert any(p.startswith(f"ablage/{ort.bereich.name}/ereignisse/") for p in gesichert)
    assert any(p.startswith("umzug/journal-") for p in gesichert)
    datei = ort.vorschlag([umbenennen(ort.sicht(), f"{BANK}/scan_0002.pdf", f"{BANK}/Brief-2.pdf")])

    def kaputt(*_a, **_k):
        raise OSError("eingeschleust")

    monkeypatch.setattr(asi, "sichere_arbeitsdaten", kaputt)
    assert ort.main("anwenden", str(datei)) == 4                     # Fehler der Sicherung: nie unter 4
    assert "Sicherung: fehler=1" in capsys.readouterr().out
    assert (ort.wurzel / BANK / "Brief-2.pdf").is_file()


def test_rohlesung_gesichert(tmp_path):
    """03-05s: `lesungen/` gehoert zu den Arbeitsdaten (unveraenderliche Dateien, inkrementell)."""
    asi = _asi()
    basis, umzug, ziel = _arbeitsdaten(tmp_path)
    roh = basis / "0123456789abcdef" / "lesungen" / "aa" / ("a" * 64 + "-1-tesseract-000000000000.json.gz")
    roh.parent.mkdir(parents=True)
    roh.write_bytes(b"gzip erfunden")
    roh.chmod(0o400)
    assert "lesungen" in asi.BEREICH_TEILE
    zahlen = asi.sichere_arbeitsdaten(basis, umzug, ziel)
    rel = roh.relative_to(basis.parent).as_posix()
    assert rel in _im_ziel(ziel) and rel in _manifest(ziel) and zahlen["neu"] == len(GESICHERT) + 1
    zahlen = asi.sichere_arbeitsdaten(basis, umzug, ziel)
    assert zahlen["neu"] == 0 and zahlen["unveraendert"] == len(GESICHERT) + 1
