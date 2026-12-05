"""Ablage benennen (Plan 03-02a): zentrale Pruefung, Freigabe, Arbeitsbereich je Wurzel, aufbereiten, messen.

Nur erfundene Dateien in tmp. Vision ist eine Attrappe, das Modell ist ersetzt (Fixture aus den Tests von
lokal_aufbereiten), die Freigabeliste liegt je Test in tmp.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import sys
import unicodedata
from pathlib import Path

import pytest

import ablage_benennen as ab
import ablage_freigabe as af
import ablage_umzug as um
import lokal_aufbereiten as auf
from tests.test_lokal_aufbereiten import (  # noqa: F401 - `modell` ist eine autouse-Fixture
    A1,
    A2,
    ATTRAPPE,
    B1,
    BRIEF,
    GEHEIM,
    Attrappe,
    _stapel,
    braucht_gs,
    modell,
    vseite,
)

HEX16 = re.compile(r"[0-9a-f]{16}")
PLATZHALTER = b"nur-online-gehalten-platzhalter"
# Feste Woerter, Zahlen, Hex und Trennzeichen; keine Pfade (kein «/» ausser in Zahlen wie 3/4).
ZEILE = re.compile(r"[A-Za-zÄÖÜäöü0-9_ :;=,.()·%+|\-]*(?:\d+/\d+[A-Za-zÄÖÜäöü0-9_ :;=,.()·%+|\-]*)*")


# --- Hilfen ----------------------------------------------------------------------------------------------------

def _baum(pfad: Path) -> dict[str, object]:
    """Jeder Eintrag unter `pfad`, auch Punktdateien: Ordner, Verknuepfungen und Dateien mit Inhalt und Zeit."""
    eintraege: dict[str, object] = {}
    for ordner, unter, namen in os.walk(pfad):
        for name in unter + namen:
            p = os.path.join(ordner, name)
            rel = os.path.relpath(p, pfad)
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode):
                eintraege[rel] = ("link", os.readlink(p))
            elif stat.S_ISDIR(st.st_mode):
                eintraege[rel] = "ordner"
            else:
                eintraege[rel] = (hashlib.sha256(Path(p).read_bytes()).hexdigest(), st.st_mtime_ns,
                                  stat.S_IMODE(st.st_mode))
    return eintraege


def _schreibe_liste(datei: Path, *eintraege: object) -> Path:
    datei.write_text("freigegeben:\n" + "".join(f"  - {json.dumps(str(e))}\n" for e in eintraege),
                     encoding="utf-8")
    datei.chmod(0o600)
    return datei


@pytest.fixture
def freigabe(tmp_path, monkeypatch):
    """`freigabe(*pfade)` schreibt die Liste in tmp und macht sie zur geltenden."""
    def setze(*eintraege: object) -> Path:
        datei = _schreibe_liste(tmp_path / "freigabe.yaml", *eintraege)
        monkeypatch.setattr(af, "FREIGABE", datei)
        return datei
    return setze


@pytest.fixture
def cloud(tmp_path, monkeypatch):
    ordner = tmp_path / "CloudStorage"
    ordner.mkdir()
    monkeypatch.setattr(af, "CLOUD_ORDNER", (ordner,))
    return ordner


class AblageAttrappe(Attrappe):
    """Vision-Attrappe fuer den Seitenordner eines Arbeitsbereichs."""

    def __init__(self, seiten: Path, pfad: Path) -> None:
        self.seiten_ordner = seiten
        self.pfad = pfad
        self.pfad.write_text(ATTRAPPE.format(python=sys.executable))
        self.pfad.chmod(0o700)
        self.art = "normal"
        self.seiten = {}
        self.schreibe()

    def schreibe(self) -> None:
        self.pfad.with_suffix(".plan").write_text(json.dumps(
            {"art": self.art, "seiten": self.seiten, "ordner": str(self.seiten_ordner)}))


def _kennung(wurzel: Path) -> str:
    return hashlib.sha256(unicodedata.normalize("NFC", os.path.realpath(wurzel)).encode()).hexdigest()[:16]


@pytest.fixture
def ablage(tmp_path, monkeypatch, freigabe):
    """Erfundene Wurzel mit zwei Themenordnern, freigegeben; Arbeitsbasis und Vision je Wurzel in tmp."""
    wurzel = tmp_path / f"Ablage-{GEHEIM}"
    (wurzel / f"02_Bank-{GEHEIM}").mkdir(parents=True)
    (wurzel / f"05_Wohnen-{GEHEIM}").mkdir()
    basis = tmp_path / "lokal" / "ablage"
    monkeypatch.setattr(auf, "ARBEIT_ABLAGE", basis)
    monkeypatch.setattr(auf, "VISION_ABLAGE", str(tmp_path / "attrappe-{kennung}"))
    freigabe(wurzel)
    return wurzel, basis


@pytest.fixture
def vision_fuer(tmp_path):
    """Attrappe am Ort, den `vision_programm` fuer die Wurzel waehlt."""
    def baue(wurzel: Path) -> AblageAttrappe:
        kennung = _kennung(wurzel)
        return AblageAttrappe(auf.ARBEIT_ABLAGE / kennung / "seiten", tmp_path / f"attrappe-{kennung}")
    return baue


def _nur_zahlen(text: str) -> None:
    assert GEHEIM not in text
    for zeile in text.splitlines():
        assert ZEILE.fullmatch(zeile), zeile


# --- zentrale Pruefung (RD-09) ---------------------------------------------------------------------------------

def test_abbruch_ist_eine_klasse():
    assert auf.Abbruch is af.Abbruch
    assert um.Abbruch is af.Abbruch


def test_arbeitsort_in_der_cloud_abgewiesen(tmp_path, cloud):
    (tmp_path / "umweg").symlink_to(cloud, target_is_directory=True)
    vorher = _baum(tmp_path)
    for pfad in (cloud, cloud / "Anbieter" / "neu" / "arbeit", tmp_path / "umweg" / "arbeit"):
        with pytest.raises(af.Abbruch) as fehler:
            af.pruefe_arbeitsort(pfad)
        assert str(tmp_path) not in str(fehler.value)
        with pytest.raises(af.Abbruch):
            af.lege_arbeitsordner_an(pfad)
    assert af.in_cloud(cloud / "fehlt" / "noch")
    assert not af.in_cloud(tmp_path / "lokal")
    assert _baum(tmp_path) == vorher


def test_arbeitsort_gleich_unter_oder_ueber_einer_freigabe_abgewiesen(tmp_path, freigabe):
    wurzel = tmp_path / "ablage"
    (wurzel / "02_Bank").mkdir(parents=True)
    freigabe(wurzel)
    vorher = _baum(tmp_path)
    for pfad in (wurzel, wurzel / "02_Bank" / "arbeit", wurzel / "neu", tmp_path):
        with pytest.raises(af.Abbruch):
            af.lege_arbeitsordner_an(pfad)
    assert _baum(tmp_path) == vorher
    anders = tmp_path / "anders"
    anders.mkdir()
    with pytest.raises(af.Abbruch):
        af.lege_arbeitsordner_an(anders / "arbeit", wurzel=anders)
    with pytest.raises(af.Abbruch):
        af.lege_arbeitsordner_an(anders, wurzel=anders / "tief")
    neu = af.lege_arbeitsordner_an(tmp_path / "lokal" / "ablage" / "eins")
    assert neu == Path(os.path.realpath(tmp_path / "lokal" / "ablage" / "eins"))
    for ordner in (tmp_path / "lokal", tmp_path / "lokal" / "ablage", neu):
        assert stat.S_IMODE(ordner.stat().st_mode) == 0o700
    (tmp_path / "ziel").mkdir()
    (tmp_path / "lokal" / "link").symlink_to(tmp_path / "ziel", target_is_directory=True)
    with pytest.raises(af.Abbruch):
        af.lege_arbeitsordner_an(tmp_path / "lokal" / "link")


def test_ohne_liste_ist_nichts_freigegeben_aber_arbeitsorte_gehen(tmp_path):
    assert af.lade_freigabe() == []
    (tmp_path / "w").mkdir()
    with pytest.raises(af.Abbruch):
        af.pruefe_wurzel(tmp_path / "w")
    assert af.pruefe_arbeitsort(tmp_path / "arbeit") == Path(os.path.realpath(tmp_path / "arbeit"))


@pytest.mark.parametrize("art", ["verknuepfung", "gruppe", "andere", "yaml", "relativ", "kein_text", "liste",
                                 "besitzer", "ordner"])
def test_kaputte_oder_fremde_liste_bricht_ab(tmp_path, monkeypatch, art):
    datei = tmp_path / "freigabe.yaml"
    (tmp_path / "w").mkdir()
    if art == "verknuepfung":
        _schreibe_liste(tmp_path / "echt.yaml", tmp_path / "w")
        datei.symlink_to(tmp_path / "echt.yaml")
    elif art == "ordner":
        datei.mkdir()
    else:
        _schreibe_liste(datei, tmp_path / "w")
        if art == "gruppe":
            datei.chmod(0o620)
        elif art == "andere":
            datei.chmod(0o602)
        elif art == "yaml":
            datei.write_text("freigegeben: [nicht geschlossen\n", encoding="utf-8")
        elif art == "relativ":
            datei.write_text("freigegeben:\n  - relativ/ablage\n", encoding="utf-8")
        elif art == "kein_text":
            datei.write_text("freigegeben:\n  - 17\n", encoding="utf-8")
        elif art == "liste":
            datei.write_text("freigegeben: /ein/pfad\n", encoding="utf-8")
        elif art == "besitzer":
            echt = os.getuid()
            monkeypatch.setattr(af.os, "getuid", lambda: echt + 1)
    monkeypatch.setattr(af, "FREIGABE", datei)
    with pytest.raises(af.Abbruch) as fehler:
        af.lade_freigabe()
    assert str(tmp_path) not in str(fehler.value)


def test_freigabe_nur_gleich_oder_unterhalb_nach_realpath(tmp_path, freigabe):
    ablage = tmp_path / "ablage"
    (ablage / "02_Bank").mkdir(parents=True)
    aussen = tmp_path / "aussen"
    aussen.mkdir()
    (ablage / "umweg").symlink_to(aussen, target_is_directory=True)
    (tmp_path / "ablage-zwei").mkdir()
    nfc = tmp_path / unicodedata.normalize("NFC", "Ablage-Über")
    nfc.mkdir()
    (ablage / "datei.pdf").write_bytes(b"x")
    freigabe(ablage, unicodedata.normalize("NFD", str(nfc)))
    assert af.pruefe_wurzel(ablage) == Path(os.path.realpath(ablage))
    assert af.pruefe_wurzel(ablage / "02_Bank") == Path(os.path.realpath(ablage / "02_Bank"))
    assert af.pruefe_wurzel(nfc) == Path(os.path.realpath(nfc))
    for falsch in (aussen, ablage / "umweg", tmp_path, tmp_path / "ablage-zwei", ablage / "datei.pdf",
                   ablage / "fehlt"):
        with pytest.raises(af.Abbruch) as fehler:
            af.pruefe_wurzel(falsch)
        assert str(tmp_path) not in str(fehler.value)


# --- Arbeitsbereich je Wurzel (RD-04) --------------------------------------------------------------------------

def test_ein_arbeitsbereich_je_wurzel_mit_bindung(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    basis = tmp_path / "lokal" / "ablage"
    bereich_a = af.arbeitsbereich(a, basis)
    assert bereich_a.parent == Path(os.path.realpath(basis)) and HEX16.fullmatch(bereich_a.name)
    assert bereich_a.name == af.wurzel_id(os.path.realpath(a)) == _kennung(a)
    assert stat.S_IMODE(bereich_a.stat().st_mode) == 0o700
    bindung = bereich_a / "wurzel.json"
    assert stat.S_IMODE(bindung.stat().st_mode) == 0o600
    daten = json.loads(bindung.read_text(encoding="utf-8"))
    assert daten["schema"] == "ablage-wurzel-v1" and daten["wurzel"] == os.path.realpath(a)
    assert daten["wurzel_id"] == bereich_a.name and isinstance(daten["erstellt_ns"], int)
    roh = bindung.read_bytes()
    assert af.arbeitsbereich(a, basis) == bereich_a and bindung.read_bytes() == roh
    bereich_b = af.arbeitsbereich(b, basis)
    assert bereich_b != bereich_a
    af.binde(bereich_b, b)
    with pytest.raises(af.Abbruch):
        af.binde(bereich_b, a)
    bindung.write_text(json.dumps({**daten, "wurzel": os.path.realpath(b)}), encoding="utf-8")
    with pytest.raises(af.Abbruch):
        af.arbeitsbereich(a, basis)
    bindung.write_text("kaputt", encoding="utf-8")
    with pytest.raises(af.Abbruch):
        af.arbeitsbereich(a, basis)


def test_umfang():
    umfang = af.Umfang.aus(["02_Bank"])
    assert umfang.enthaelt("02_Bank/x.pdf") and umfang.enthaelt("02_Bank")
    assert not umfang.enthaelt("02_Bank-alt/x.pdf") and not umfang.enthaelt("05_Wohnen/x.pdf")
    assert af.Umfang.aus([]).enthaelt("irgendwo/x.pdf")
    nfd = af.Umfang.aus([unicodedata.normalize("NFD", "Über")])
    assert nfd.enthaelt(unicodedata.normalize("NFC", "Über/a.pdf"))
    einheiten = [um.Einheit("02_Bank/a.pdf", Path("a"), False, 1, 0.0, False),
                 um.Einheit("05_Wohnen/b.pdf", Path("b"), False, 1, 0.0, True),
                 um.Einheit("05_Wohnen/c.pdf", Path("c"), False, 1, 0.0, False)]
    innen, aussen = umfang.teile(einheiten)
    assert [e.rel for e in innen] == ["02_Bank/a.pdf"]
    assert aussen == {"dateien": 2, "platzhalter": 1}


# --- lokal_aufbereiten mit Arbeitsort --------------------------------------------------------------------------

def test_vorgabeort_in_der_cloud_wird_abgewiesen(tmp_path, cloud, capsys):
    eingang = cloud / "Anbieter" / f"eingang-{GEHEIM}"
    eingang.mkdir(parents=True)
    (eingang / f"{GEHEIM}.pdf").write_bytes(b"%PDF-1.4")
    vorher = _baum(tmp_path)
    assert auf.main(["vorsortieren", str(eingang)]) == 2
    assert auf.main(["uebersicht", str(eingang)]) == 2
    assert _baum(tmp_path) == vorher
    _nur_zahlen(capsys.readouterr().out)


def test_ausgabeort_mit_arbeitsort_nur_fuer_seinen_ordner(tmp_path):
    ordner, anderer, arbeit = tmp_path / "eingang", tmp_path / "anderer", tmp_path / "arbeit"
    ordner.mkdir()
    anderer.mkdir()
    assert auf.aktueller_arbeitsort() is None
    with auf.arbeitsort(ordner, arbeit):
        assert auf.aktueller_arbeitsort() == Path(os.path.realpath(arbeit))
        assert auf.ausgabe_ordner(ordner) == Path(os.path.realpath(arbeit))
        kennung = auf.kennung(ordner)
        assert HEX16.fullmatch(kennung) and kennung == _kennung(ordner)
        with pytest.raises(auf.Abbruch):
            auf.ausgabe_ordner(anderer)
    assert auf.aktueller_arbeitsort() is None
    assert auf.ausgabe_ordner(anderer) == anderer.parent / auf.AUSGABE
    with auf.arbeitsort(ordner, ordner / "drin"), pytest.raises(auf.Abbruch):
        auf._pruefe_ordner(ordner)
    with auf.arbeitsort(ordner, tmp_path), pytest.raises(auf.Abbruch):
        auf._pruefe_ordner(ordner)
    assert not (ordner / "drin").exists()


# --- aufbereiten an einem Themenordner (Tracer) ----------------------------------------------------------------

@braucht_gs
def test_aufbereiten_laesst_die_wurzel_unberuehrt(ablage, vision_fuer, capfd):
    wurzel, basis = ablage
    bank, wohnen = wurzel / f"02_Bank-{GEHEIM}", wurzel / f"05_Wohnen-{GEHEIM}"
    vision = vision_fuer(wurzel)
    _stapel(bank, vision, f"Brief-{GEHEIM}.pdf", BRIEF)
    _stapel(bank, vision, f"Stapel-{GEHEIM}.pdf", A1, A2, None, B1, A2)
    _stapel(bank, vision, f"scan_20240312_141000_{GEHEIM}.pdf", *[vseite(x) for x in (1, 2, 3, 4, 5)])
    _stapel(bank, vision, "scan_20240312_141500.pdf", *[vseite(x) for x in (3, 4, 5, 6, 7, 8)])
    _stapel(wohnen, vision, f"Wohnen-{GEHEIM}.pdf", BRIEF)
    vorher = _baum(wurzel)
    assert ab.main(["aufbereiten", str(wurzel), "--ordner", bank.name]) == 0
    assert _baum(wurzel) == vorher
    bereich = Path(os.path.realpath(basis)) / _kennung(wurzel)
    assert sorted(p.name for p in basis.iterdir()) == [bereich.name]
    for name in ("wurzel.json", "stand.json"):
        assert (bereich / name).is_file()
    for name in ("seiten", "text", "bilder", "vorschau"):
        assert (bereich / name).is_dir()
    stand = json.loads((bereich / "stand.json").read_text(encoding="utf-8"))
    assert len(stand["dokumente"]) == 4                       # 05_Wohnen wurde nicht gelesen
    # Eine Datei ist ein Dokument (03-05b): weder Teile noch Zusammengefuehrtes, auch im zweiten Lauf nicht.
    for name in ("getrennt", "zusammengefuehrt"):
        assert not (bereich / name).exists(), name
    assert ab.main(["aufbereiten", str(wurzel), "--ordner", bank.name]) == 0
    assert _baum(wurzel) == vorher
    stand = json.loads((bereich / "stand.json").read_text(encoding="utf-8"))
    assert len(stand["dokumente"]) == 4
    for name in ("getrennt", "zusammengefuehrt"):
        assert not (bereich / name).exists(), name
    aus = capfd.readouterr()
    assert str(wurzel) not in aus.out + aus.err
    _nur_zahlen(aus.out + aus.err)


@braucht_gs
def test_zwei_wurzeln_zwei_bereiche(ablage, vision_fuer, freigabe, tmp_path):
    wurzel_a, basis = ablage
    wurzel_b = tmp_path / "zweite"
    (wurzel_b / "02_Bank").mkdir(parents=True)
    freigabe(wurzel_a, wurzel_b)
    for wurzel, ordner in ((wurzel_a, f"02_Bank-{GEHEIM}"), (wurzel_b, "02_Bank")):
        _stapel(wurzel / ordner, vision_fuer(wurzel), "brief.pdf", BRIEF)
    assert ab.main(["aufbereiten", str(wurzel_a), "--ordner", f"02_Bank-{GEHEIM}"]) == 0
    bereich_a = basis / _kennung(wurzel_a)
    vorher = _baum(bereich_a)
    assert ab.main(["aufbereiten", str(wurzel_b), "--ordner", "02_Bank"]) == 0
    assert (basis / _kennung(wurzel_b) / "stand.json").is_file()
    assert _baum(bereich_a) == vorher


def test_nicht_freigegebene_wurzel_und_falscher_ordner(ablage, tmp_path, capsys):
    wurzel, basis = ablage
    fremd = tmp_path / "fremd"
    (fremd / "02_Bank").mkdir(parents=True)
    (wurzel / "99_Archiv").mkdir()
    aussen = tmp_path / "aussen"
    aussen.mkdir()
    (wurzel / "umweg").symlink_to(aussen, target_is_directory=True)
    vorher = _baum(tmp_path)
    assert ab.main(["aufbereiten", str(fremd), "--ordner", "02_Bank"]) == 2
    assert _baum(tmp_path) == vorher and not basis.exists()
    for ordner in ("99_Archiv", "../fremd", "umweg", "fehlt", f"02_Bank-{GEHEIM}/../99_Archiv", "/tmp"):
        assert ab.main(["aufbereiten", str(wurzel), "--ordner", ordner]) == 2, ordner
    assert {k: v for k, v in _baum(tmp_path).items() if not k.startswith("lokal")} == vorher
    _nur_zahlen(capsys.readouterr().out)


def _platzhalter_simulieren(monkeypatch):
    monkeypatch.setattr(um, "ist_platzhalter", lambda st: st.st_size == len(PLATZHALTER))
    echt = auf.sha256_von

    def nie_platzhalter_lesen(pfad):
        assert Path(pfad).stat().st_size != len(PLATZHALTER), "Platzhalter gelesen"
        return echt(pfad)

    monkeypatch.setattr(auf, "sha256_von", nie_platzhalter_lesen)
    monkeypatch.setattr(um.auf, "sha256_von", nie_platzhalter_lesen)


@braucht_gs
def test_platzhalter_sperren_nur_im_umfang(ablage, vision_fuer, monkeypatch, capsys):
    wurzel, _basis = ablage
    bank, wohnen = wurzel / f"02_Bank-{GEHEIM}", wurzel / f"05_Wohnen-{GEHEIM}"
    _platzhalter_simulieren(monkeypatch)
    _stapel(bank, vision_fuer(wurzel), "brief.pdf", BRIEF)
    (bank / f"online-{GEHEIM}.pdf").write_bytes(PLATZHALTER)
    assert ab.main(["aufbereiten", str(wurzel), "--ordner", bank.name]) == 2
    aus = capsys.readouterr().out
    assert "1" in aus and "Platzhalter" in aus
    _nur_zahlen(aus)
    (bank / f"online-{GEHEIM}.pdf").rename(wohnen / f"online-{GEHEIM}.pdf")
    assert ab.main(["aufbereiten", str(wurzel), "--ordner", bank.name]) == 0
    aus = capsys.readouterr().out
    assert "ausserhalb_platzhalter=1" in aus
    _nur_zahlen(aus)


# --- Vision je Wurzel (Task 2) ---------------------------------------------------------------------------------

def test_vision_programm_paarung(tmp_path, monkeypatch):
    basis = tmp_path / "lokal" / "ablage"
    monkeypatch.setattr(auf, "ARBEIT_ABLAGE", basis)
    monkeypatch.setattr(auf, "VISION_ABLAGE", str(tmp_path / "bin" / "vision_ocr_ablage-{kennung}"))
    kennung = "0123456789abcdef"
    programm = tmp_path / "bin" / f"vision_ocr_ablage-{kennung}"
    programm.parent.mkdir()
    programm.write_text("#!/bin/sh\n")
    assert auf.vision_programm(auf.Optionen(arbeit=basis / kennung)) == str(programm)
    assert auf.vision_programm(auf.Optionen()) == auf.VISION_VORGABE
    assert auf.vision_programm(auf.Optionen(vision="/anders")) == "/anders"
    for fremd in (tmp_path / "anders" / kennung, basis / "0123456789ABCDEF", basis / "zu-kurz", basis):
        with pytest.raises(auf.Abbruch):
            auf.vision_programm(auf.Optionen(arbeit=fremd))
        auf.vision_programm(auf.Optionen(arbeit=fremd, nur_tesseract=True))
    with pytest.raises(auf.Abbruch) as fehler:
        auf.vision_programm(auf.Optionen(arbeit=basis / "fedcba9876543210"))
    assert "vision-anleitung" in str(fehler.value) and "--nur-tesseract" in str(fehler.value)
    auf.vision_programm(auf.Optionen(arbeit=basis / "fedcba9876543210", nur_tesseract=True))
    # Ein ausdruecklich genanntes Programm gilt nur ohne Arbeitsordner.
    assert auf.vision_programm(auf.Optionen(arbeit=basis / kennung, vision="/anders")) == str(programm)
    assert auf.main(["lesen", str(tmp_path), "--arbeit", str(basis / kennung), "--vision", "/anders"]) == 2


@braucht_gs
def test_falsch_gebautes_programm_faellt_an_der_selbstprobe_durch(ablage, tmp_path, capsys):
    wurzel, _basis = ablage
    bank = wurzel / f"02_Bank-{GEHEIM}"
    (tmp_path / "anderswo" / "seiten").mkdir(parents=True)
    falsch = AblageAttrappe(tmp_path / "anderswo" / "seiten", tmp_path / f"attrappe-{_kennung(wurzel)}")
    _stapel(bank, falsch, "brief.pdf", BRIEF)
    assert ab.main(["aufbereiten", str(wurzel), "--ordner", bank.name]) == 2
    aus = capsys.readouterr().out
    assert "Abbruch" in aus and "vision-anleitung" in aus
    _nur_zahlen(aus)


def test_vision_anleitung_eine_zeile_fuer_die_wurzel(ablage, capsys):
    wurzel, basis = ablage
    kennung = _kennung(wurzel)
    assert ab.main(["vision-anleitung", str(wurzel)]) == 0
    zeilen = capsys.readouterr().out.splitlines()
    assert len(zeilen) == 1
    (zeile,) = zeilen
    assert GEHEIM not in zeile and str(wurzel) not in zeile
    assert f'-DORDNER="\\"{basis / kennung / "seiten"}\\""' in zeile
    assert f"-o ~/bin/vision_ocr_ablage-{kennung} " in zeile and zeile.endswith("werkzeuge/vision_ocr.m")
    assert zeile.startswith("clang -fobjc-arc -O2 ")
    assert (basis / kennung / "wurzel.json").is_file()


# --- messen (Task 2) -------------------------------------------------------------------------------------------

SALAT = ["Tlbk Enrg AG Mstrss 1 9999 Mstrdrf Rchng vm 12 Jnr 2025 Wr dnkn hnn shr hrzlch",
         "fr hrn Aftrg nd stlln hnn d glfrt Enrg n Rchng Dr Btrg st nnrhlb vn drssg Tgn",
         "zu bzhln B Frgn rrchn S nsrn Kndndnst m Mrgn Mt frndlchn Grssn s dm snngn Mstrdrf"] * 3


def _textpdf(pfad: Path, zeilen: list[str]) -> Path:
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(pfad))
    for nr, zeile in enumerate(zeilen):
        c.drawString(60, 780 - 18 * nr, zeile)
    c.showPage()
    c.save()
    return pfad


def test_messen_zaehlt_je_themenordner(ablage, monkeypatch, capsys):
    from tests.test_lokal_aufbereiten import pdf, textseite

    wurzel, basis = ablage
    bank, wohnen = wurzel / f"02_Bank-{GEHEIM}", wurzel / f"05_Wohnen-{GEHEIM}"
    (wurzel / "99_Archiv").mkdir()
    sauber = _textpdf(bank / f"sauber-{GEHEIM}.pdf", BRIEF)
    _textpdf(bank / "salat.pdf", SALAT)
    pdf(bank / "bild.pdf", textseite())
    (bank / "kaputt.pdf").write_bytes(b"%PDF-1.4 kaputt")
    (bank / "notiz.txt").write_text("keine pdf")
    (wohnen / f"kopie-{GEHEIM}.PDF").write_bytes(sauber.read_bytes())
    (wohnen / "online.pdf").write_bytes(PLATZHALTER)
    _textpdf(wurzel / "99_Archiv" / "alt.pdf", BRIEF[:3])
    _textpdf(wurzel / "lose.pdf", SALAT[1:])
    _platzhalter_simulieren(monkeypatch)
    gelesen = []
    echt = ab.lt.lies_textebene

    def zaehle(pfad, *a, **k):
        assert Path(pfad).stat().st_size != len(PLATZHALTER), "Platzhalter gelesen"
        gelesen.append(hashlib.sha256(Path(pfad).read_bytes()).hexdigest())
        return echt(pfad, *a, **k)

    monkeypatch.setattr(ab.lt, "lies_textebene", zaehle)
    vorher = _baum(wurzel)
    assert ab.main(["messen", str(wurzel)]) == 0
    assert _baum(wurzel) == vorher
    assert len(gelesen) == len(set(gelesen)) == 5            # die Kopie wird nicht nochmals gelesen
    aus = capsys.readouterr().out
    _nur_zahlen(aus)
    assert "Ordner 1: sauber=1 brauchbar=0 schlecht=1 keine=1 defekt=1 platzhalter=0" in aus
    assert "Ordner 2: sauber=1 brauchbar=0 schlecht=0 keine=0 defekt=0 platzhalter=1" in aus
    assert "Ordner 0: sauber=0 brauchbar=0 schlecht=1 keine=0 defekt=0 platzhalter=0" in aus
    assert "archiv=1" in aus and "dateien=7" in aus and "inhalte=5" in aus
    bereich = basis / _kennung(wurzel)
    (datei,) = bereich.glob("messen-*.json")
    assert stat.S_IMODE(datei.stat().st_mode) == 0o600
    daten = json.loads(datei.read_text(encoding="ascii"))
    assert daten["schema"] == "ablage-messen-v1" and daten["wurzel_id"] == bereich.name
    assert isinstance(daten["erstellt_ns"], int)
    assert [o["nummer"] for o in daten["ordner"]] == [1, 2]
    assert [unicodedata.normalize("NFC", o["name"]) for o in daten["ordner"]] == [bank.name, wohnen.name]
    je_pfad = {d["pfad"]: d for d in daten["dateien"]}
    assert set(je_pfad) == {f"{bank.name}/sauber-{GEHEIM}.pdf", f"{bank.name}/salat.pdf", f"{bank.name}/bild.pdf",
                            f"{bank.name}/kaputt.pdf", f"{wohnen.name}/kopie-{GEHEIM}.PDF",
                            f"{wohnen.name}/online.pdf", "lose.pdf"}
    eintrag = je_pfad[f"{bank.name}/sauber-{GEHEIM}.pdf"]
    assert eintrag["urteil"] == "sauber" and eintrag["seiten"] == 1 and eintrag["ordner"] == 1
    assert eintrag["sha256"] == hashlib.sha256(sauber.read_bytes()).hexdigest()
    assert je_pfad[f"{wohnen.name}/online.pdf"] == {"pfad": f"{wohnen.name}/online.pdf", "sha256": None,
                                                    "ordner": 2, "urteil": "platzhalter", "seiten": None}
    assert je_pfad["lose.pdf"]["ordner"] == 0 and je_pfad[f"{bank.name}/kaputt.pdf"]["urteil"] == "defekt"


def test_messen_und_anleitung_nur_freigegeben(tmp_path, capsys):
    fremd = tmp_path / "fremd"
    fremd.mkdir()
    assert ab.main(["messen", str(fremd)]) == 2
    assert ab.main(["vision-anleitung", str(fremd)]) == 2
    _nur_zahlen(capsys.readouterr().out)
