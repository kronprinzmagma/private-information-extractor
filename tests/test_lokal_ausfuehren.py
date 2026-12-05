"""Vorschau, Ausfuehren, Rueckweg (Phase 02, Plan 02-06). Offline, nur erfundene PDFs, Ollama ersetzt."""

import contextlib
import ctypes
import dataclasses
import errno
import hashlib
import json
import os
import socket
import stat
import subprocess
import sys
from pathlib import Path

import pytest

import dok_namer
import lokal_ausfuehren as la
import lokal_benennen as lb
import lokal_eval as le

canvas_mod = pytest.importorskip("reportlab.pdfgen.canvas")

BRIEF = ["Sonnhalde Glasbau AG", "Frau Beispiel", "Musterdorf, 12. Februar 2025", "RECHNUNG", "Total CHF 20.00"]
GOLD = ["Kornfeld Treuhand AG", "Weg 2, 8000 Ort", "Ort, 3. Februar 2025", "MAHNUNG"]


class Absturz(BaseException):
    """Ein simulierter Absturz mitten in einer Bewegung (kein Exception, damit nichts ihn auffaengt)."""


def _pdf(pfad, zeilen):
    pfad.parent.mkdir(parents=True, exist_ok=True)
    c = canvas_mod.Canvas(str(pfad))
    for nr, zeile in enumerate(zeilen):
        c.drawString(60, 800 - 18 * nr, zeile)
    c.save()
    return pfad


def _projekt(tmp_path, eingefroren=True, **kw):
    p = tmp_path / "projekt"
    (p / "evals").mkdir(parents=True, exist_ok=True)
    for name in ("lokal_benennen.py", "lokal_text.py", "lokales_modell.py", "lokal_ausfuehren.py", "dok_namer.py"):
        (p / name).write_text(f"# {name}\n", encoding="utf-8")
    (p / "modelle.toml").write_text('gewaehlt = ""\n', encoding="utf-8")
    if eingefroren:
        le.friere_ein(kw.pop("modell", "regeln"), projekt=p, **kw)
    return p


def _zustand(ordner):
    return {p.relative_to(ordner).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(ordner.rglob("*.pdf"))}


def _dateien(ordner):
    return {p.relative_to(ordner).as_posix() for p in ordner.rglob("*") if p.is_file()}


@pytest.fixture
def ordner(tmp_path):
    o = tmp_path / "scans"
    _pdf(o / "Scan_20250301.pdf", BRIEF)
    _pdf(o / "Scan_20250302.pdf", GOLD)
    return o


def _vor(ordner, tmp_path, **kw):
    ausgabe = tmp_path / "ausgabe"
    ausgabe.mkdir(exist_ok=True)
    kw.setdefault("projekt", _projekt(tmp_path) if not (tmp_path / "projekt").exists() else tmp_path / "projekt")
    return la.vorschau_mit_zahlen(ordner, ausgabe=ausgabe, ocr=False, **kw)


def _plan(ordner):
    return json.loads((ordner / lb.PLAN_DATEI).read_text(encoding="utf-8"))


# --- Vorschau: Zaehlung ------------------------------------------------------------------------------------

def test_acht_pdfs_je_ein_grund_summe_stimmt_alle_bytegleich_am_alten_ort(tmp_path):
    o = tmp_path / "scans"
    _pdf(o / "Scan_20250301.pdf", BRIEF)                                  # im Plan
    _pdf(o / "Scan_20250302.pdf", ["Hallo", "ein paar Worte"])            # nichts belegt
    (o / "Scan_20250303.pdf").write_bytes(b"kein pdf")                    # unlesbar
    _pdf(o / "Scan_20250304.pdf", GOLD)                                   # wird ausgenommen
    _pdf(o / "Talblick-Rechnung-20250312.pdf", BRIEF)                       # sprechender Name
    _pdf(o / "done" / "01_X" / "Foo-Rechnung-20250101.pdf", BRIEF)          # in done/
    _pdf(o / "unsicher" / "Bar-Brief-20250101.pdf", GOLD)                   # in unsicher/
    _pdf(o / "Scan_20250306.pdf", ["Kornfeld Treuhand AG", "Ort, 5. Februar 2025", "BRIEF"])  # im Plan
    vorher = _zustand(o)
    _, z = _vor(o, tmp_path, alle=True)
    nr_d = next(e["nr"] for e in _plan(o)["eintraege"] if e["alt"].endswith("20250304.pdf"))
    _, z = _vor(o, tmp_path, alle=True, ausser=[str(nr_d)])
    assert z["alle_pdfs"] == 8
    assert z["im_plan"] == 2 and z["nichts_belegt"] == 1 and z["unlesbar"] == 1 and z["ausgenommen"] == 1
    assert z["sprechender_name"] == 1 and z["in_done_oder_unsicher"] == 2
    assert sum(v for k, v in z.items() if k not in ("alle_pdfs", "in_ablage_bytegleich")) == 8
    assert _zustand(o) == vorher                                            # keine PDF veraendert


def test_standard_ohne_alle_nicht_rekursiv_und_ablage_bytegleich_gezaehlt(tmp_path):
    o = tmp_path / "scans"
    _pdf(o / "Scan_20250301.pdf", BRIEF)
    _pdf(o / "done" / "01_X" / "Foo-Rechnung-20250101.pdf", BRIEF)
    (o / "done" / "01_X" / "Kopie-Rechnung-20250102.pdf").write_bytes((o / "Scan_20250301.pdf").read_bytes())
    (o / "tief").mkdir()
    _pdf(o / "tief" / "Scan_20250309.pdf", BRIEF)
    _, z = _vor(o, tmp_path)
    assert z["alle_pdfs"] == 1 and z["in_ablage_bytegleich"] == 1
    _, z_alle = _vor(o, tmp_path, alle=True)
    assert z_alle["alle_pdfs"] == 4


def test_plan_ist_privat_ohne_text_mit_hash_und_stempel(tmp_path, ordner):
    pfad, _ = _vor(ordner, tmp_path)
    assert stat.S_IMODE(pfad.stat().st_mode) == 0o600
    plan = _plan(ordner)
    assert plan["plan_hash"] == la._plan_hash(plan) and plan["eingefroren"] is True
    assert plan["stempel"] and {"nr", "alt", "neu", "sha256", "teile", "belegt"} <= set(plan["eintraege"][0])
    assert "RECHNUNG" not in pfad.read_text(encoding="utf-8") and "Beispiel" not in pfad.read_text(encoding="utf-8")
    assert all(isinstance(e["belegt"].get("absender"), bool) for e in plan["eintraege"])


def test_nicht_eingefroren_steht_im_plan_und_im_bericht(tmp_path, ordner):
    projekt = _projekt(tmp_path, eingefroren=False)
    _vor(ordner, tmp_path, projekt=projekt)
    assert _plan(ordner)["eingefroren"] is False
    assert "nicht eingefroren" in (tmp_path / "ausgabe" / la.VORSCHAU_BERICHT).read_text(encoding="utf-8")


def test_bericht_und_namensliste_privat_nur_zahlen_im_bericht(tmp_path, ordner):
    _vor(ordner, tmp_path)
    bericht = (tmp_path / "ausgabe" / la.VORSCHAU_BERICHT).read_text(encoding="utf-8")
    assert "Sonnhalde" not in bericht and ".pdf" not in bericht
    liste = tmp_path / "ausgabe" / le.NAMENSLISTE
    assert stat.S_IMODE(liste.stat().st_mode) == 0o600 and "Sonnhalde" in liste.read_text(encoding="utf-8")


# --- Ausnehmen ohne neues Lesen -----------------------------------------------------------------------------

def test_ohne_und_ausser_auf_vorhandenen_plan_lesen_nichts_und_rufen_nichts_auf(tmp_path, ordner, monkeypatch):
    _vor(ordner, tmp_path)
    erster = _plan(ordner)
    nummern = [e["nr"] for e in erster["eintraege"]]
    monkeypatch.setattr(la.lokal_text, "lies_fuer", lambda *a, **k: pytest.fail("keine PDF lesen"))
    monkeypatch.setattr(la, "sha256_von", lambda p: pytest.fail("keine PDF lesen"))
    _vor(ordner, tmp_path, ausser=[str(nummern[0])])
    zweiter = _plan(ordner)
    assert [e["nr"] for e in zweiter["eintraege"]] == nummern                  # Nummern bleiben
    assert zweiter["plan_hash"] != erster["plan_hash"]
    assert zweiter["eintraege"][0]["grund"] == "ausgenommen" and zweiter["eintraege"][0]["neu"] == ""
    assert zweiter["zaehlung"]["ausgenommen"] == 1
    _vor(ordner, tmp_path, ohne=["ordner"])
    dritter = _plan(ordner)
    assert dritter["ohne"] == ["ordner"] and dritter["plan_hash"] not in (erster["plan_hash"], zweiter["plan_hash"])
    for e in dritter["eintraege"]:
        if e["neu"]:
            assert "/" not in e["neu"]                                           # am Ort, kein Zielordner
    assert dritter["eintraege"][0]["grund"] == "ausgenommen"                     # frueherer Ausschluss bleibt


def test_ohne_teile_aendern_den_namen_nach_den_belegten_teilen(tmp_path, ordner):
    _vor(ordner, tmp_path)
    voll = {e["alt"]: e["neu"] for e in _plan(ordner)["eintraege"]}
    _vor(ordner, tmp_path, ohne=["datum"])
    ohne = {e["alt"]: e["neu"] for e in _plan(ordner)["eintraege"]}
    assert ohne != voll and not any("20250212" in n for n in ohne.values())
    with pytest.raises(la.PlanFehler):
        _vor(ordner, tmp_path, ohne=["farbe"])
    with pytest.raises(la.PlanFehler):
        _vor(ordner, tmp_path, ausser=["x"])


def test_vorschau_und_eval_benutzen_denselben_weg(tmp_path, ordner, monkeypatch):
    aufrufe = []
    echt = la.lies_und_benenne
    monkeypatch.setattr(la, "lies_und_benenne", lambda *a, **k: aufrufe.append(1) or echt(*a, **k))
    _vor(ordner, tmp_path)
    assert aufrufe
    import inspect
    assert "la.lies_und_benenne" in inspect.getsource(le.echt_eval)


# --- Ausfuehren ----------------------------------------------------------------------------------------------

def _ausfuehren(ordner, tmp_path, **kw):
    return la.ausfuehren(ordner, projekt=tmp_path / "projekt", **kw)


@pytest.fixture
def geplant(tmp_path, ordner):
    _vor(ordner, tmp_path)
    return ordner


def test_ohne_eingefrorenen_stempel_oder_mit_falschem_hash_bewegt_sich_nichts(tmp_path, ordner):
    projekt = _projekt(tmp_path, eingefroren=False)
    _vor(ordner, tmp_path, projekt=projekt)
    vorher = _dateien(ordner)
    with pytest.raises(la.PlanFehler):
        la.ausfuehren(ordner, projekt=projekt)
    le.friere_ein("regeln", projekt=projekt)
    with pytest.raises(la.PlanFehler):
        la.ausfuehren(ordner, projekt=projekt)                  # der Plan wurde vor dem Einfrieren geschrieben
    assert _dateien(ordner) == vorher


def test_plan_fehlt_oder_planhash_falsch_bewegt_sich_nichts(tmp_path, geplant):
    vorher = _dateien(geplant)
    plan = _plan(geplant)
    plan["eintraege"][0]["neu"] = "done/01/Anders-Brief-20250101.pdf"
    (geplant / lb.PLAN_DATEI).write_text(json.dumps(plan), encoding="utf-8")
    with pytest.raises(la.PlanFehler):
        _ausfuehren(geplant, tmp_path)
    (geplant / lb.PLAN_DATEI).unlink()
    with pytest.raises(la.PlanFehler):
        _ausfuehren(geplant, tmp_path)
    assert _dateien(geplant) == vorher - {lb.PLAN_DATEI}


@pytest.mark.parametrize("neu", ["../draussen.pdf", "/tmp/absolut.pdf", "done/../../x.pdf"])
def test_pfad_aus_dem_ordner_hinaus_bewegt_nichts(tmp_path, geplant, neu):
    plan = _plan(geplant)
    plan["eintraege"][0]["neu"] = neu
    la._plan_schreiben(geplant, plan)
    vorher = _zustand(geplant)
    with pytest.raises(la.PlanFehler):
        _ausfuehren(geplant, tmp_path)
    assert _zustand(geplant) == vorher and not (tmp_path / "draussen.pdf").exists()


def test_rundlauf_pfade_und_sha_wie_am_anfang_zweites_ausfuehren_tut_nichts(tmp_path, geplant):
    anfang = _zustand(geplant)
    z = _ausfuehren(geplant, tmp_path)
    assert z["ausgefuehrt"] == 2 and not (set(anfang) & set(_zustand(geplant)))
    assert sorted(anfang.values()) == sorted(_zustand(geplant).values())
    z2 = _ausfuehren(geplant, tmp_path)
    assert z2.get("ausgefuehrt", 0) == 0 and z2["schon_ausgefuehrt"] == 2
    rueck = la.zurueck(geplant)
    assert rueck["zurueckgefuehrt"] == 2 and _zustand(geplant) == anfang
    assert la.zurueck(geplant) == {}                                          # zweites Mal: nichts
    assert not (geplant / "done").exists() and not (geplant / "unsicher").exists()   # angelegte Ordner entfernt
    assert stat.S_IMODE((geplant / la.JOURNAL).stat().st_mode) == 0o600


def test_datei_fehlt_und_sha_anders_werden_uebersprungen_und_gezaehlt(tmp_path, geplant):
    (geplant / "Scan_20250301.pdf").unlink()
    (geplant / "Scan_20250302.pdf").write_bytes(b"%PDF-1.4 anders")
    with pytest.raises(la.PlanFehler):                                        # keine Datei des Plans mehr
        _ausfuehren(geplant, tmp_path)
    _pdf(geplant / "Scan_20250301.pdf", BRIEF)
    # neu erzeugte Datei hat andere Bytes: auch sie wird uebersprungen, der Lauf haelt vor der ersten Bewegung
    with pytest.raises(la.PlanFehler):
        _ausfuehren(geplant, tmp_path)


def test_eine_fehlende_datei_unter_mehreren_zaehlt_nur_sie(tmp_path, geplant):
    (geplant / "Scan_20250302.pdf").unlink()
    z = _ausfuehren(geplant, tmp_path)
    assert z["ausgefuehrt"] == 1 and z["datei_fehlt"] == 1


class _FalscheLibc:
    """Ein Systemaufruf, der mit einem Fehlercode antwortet; ohne Fehlercode fehlt das Symbol."""

    def __init__(self, fehler=None):
        if fehler is not None:
            def aufruf(*args):
                ctypes.set_errno(fehler)
                return -1
            self.renameatx_np = aufruf


@pytest.mark.parametrize("fehler", [errno.ENOTSUP, errno.EINVAL, errno.ENOSYS, None])
def test_exklusives_umbenennen_nicht_moeglich_haelt_vor_der_ersten_datei(tmp_path, geplant, monkeypatch, fehler):
    vorher = _zustand(geplant)
    monkeypatch.setattr(la, "_plattform", lambda: "darwin")
    monkeypatch.setattr(la, "_libc", lambda: _FalscheLibc(fehler))
    with pytest.raises(la.PlanFehler):
        _ausfuehren(geplant, tmp_path)
    assert _zustand(geplant) == vorher and not (geplant / la.JOURNAL).exists()
    assert not [p for p in geplant.iterdir() if p.name.startswith(la.PROBE_PRAEFIX)]


def test_vorprobe_belegt_gibt_eexist_und_laesst_beide_inhalte_unveraendert(tmp_path):
    d = tmp_path / "probe"
    d.mkdir()
    fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY)
    try:
        (d / "a").write_bytes(b"A")
        (d / "b").write_bytes(b"B")
        with pytest.raises(FileExistsError):
            la._umbenennen_exklusiv(fd, "a", fd, "b")
        assert (d / "a").read_bytes() == b"A" and (d / "b").read_bytes() == b"B"
        os.symlink("gibt-es-nicht", d / "baumelnd")              # baumelnder Symlink als Ziel: ebenso belegt
        with pytest.raises(FileExistsError):
            la._umbenennen_exklusiv(fd, "a", fd, "baumelnd")
        la._umbenennen_exklusiv(fd, "a", fd, "c")                # frei: gelingt
        assert (d / "c").read_bytes() == b"A" and not (d / "a").exists()
        for schlecht in ("", ".", "..", "x/y", "a\0b"):
            with pytest.raises(la.PlanFehler):
                la._umbenennen_exklusiv(fd, schlecht, fd, "z")
        la._vorprobe(fd)
        assert sorted(p.name for p in d.iterdir()) == ["b", "baumelnd", "c"]    # Probedateien entfernt
    finally:
        os.close(fd)


def test_linux_weg_mit_ersetztem_systemaufruf_renameat2_noreplace(tmp_path, geplant, monkeypatch):
    flags = []

    class Libc:
        @staticmethod
        def renameat2(vfd, von, nfd, nach, flag):
            flags.append(flag)
            if _lstat_oder_none(nfd, nach):
                ctypes.set_errno(errno.EEXIST)
                return -1
            os.rename(von, nach, src_dir_fd=vfd, dst_dir_fd=nfd)
            return 0

    def _lstat_oder_none(fd, name):
        try:
            return os.stat(name, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            return None
    monkeypatch.setattr(la, "_plattform", lambda: "linux")
    monkeypatch.setattr(la, "_libc", lambda: Libc)
    anfang = _zustand(geplant)
    assert _ausfuehren(geplant, tmp_path)["ausgefuehrt"] == 2
    assert set(flags) == {1} and len(flags) == 4              # RENAME_NOREPLACE: zwei Probeaufrufe und zwei Bewegungen
    assert la.zurueck(geplant)["zurueckgefuehrt"] == 2 and _zustand(geplant) == anfang
    monkeypatch.setattr(la, "_plattform", lambda: "win32")
    with pytest.raises(la.PlanFehler):
        la._umbenennen_exklusiv(0, "a", 0, "b")


def test_andere_inode_oder_exdev_nur_bei_dieser_datei(tmp_path, geplant, monkeypatch):
    echt = la._umbenennen_exklusiv
    anzahl = []

    def exdev(vfd, von, nfd, nach):
        if not von.startswith(la.PROBE_PRAEFIX) and not anzahl:
            anzahl.append(1)
            raise OSError(errno.EXDEV, "anderes Dateisystem")
        return echt(vfd, von, nfd, nach)
    monkeypatch.setattr(la, "_umbenennen_exklusiv", exdev)
    z = _ausfuehren(geplant, tmp_path)
    assert z["anderes_dateisystem"] == 1 and z["ausgefuehrt"] == 1            # kein Kopieren, kein Abbruch
    assert (geplant / "Scan_20250301.pdf").exists()
    zeilen = (geplant / la.JOURNAL).read_text(encoding="utf-8")
    assert '"grund": "anderes_dateisystem"' in zeilen
    assert _ausfuehren(geplant, tmp_path)["uebersprungen"] == 1              # nicht erneut versucht


def test_zwei_bytegleiche_pdfs_beide_benannt_beide_zurueck(tmp_path):
    o = tmp_path / "scans"
    _pdf(o / "Scan_20250301.pdf", BRIEF)
    (o / "Scan_20250301_2.pdf").write_bytes((o / "Scan_20250301.pdf").read_bytes())
    _projekt(tmp_path)
    _vor(o, tmp_path)
    anfang = _zustand(o)
    z = _ausfuehren(o, tmp_path)
    assert z["ausgefuehrt"] == 2 and z["ziel_umbenannt"] == 1
    assert len(_zustand(o)) == 2 and not set(anfang) & set(_zustand(o))
    la.zurueck(o)
    assert _zustand(o) == anfang


def test_ziel_taucht_nach_der_zielwahl_auf_nichts_wird_ueberschrieben(tmp_path, geplant, monkeypatch):
    fremd = b"%PDF-1.4 fremd"
    echt = la._waehle_ziel

    def waehle_dann_belegt(fd, rel):
        ziel, angelegt = echt(fd, rel)
        (geplant / ziel).parent.mkdir(parents=True, exist_ok=True)
        (geplant / ziel).write_bytes(fremd)
        return ziel, angelegt
    monkeypatch.setattr(la, "_waehle_ziel", waehle_dann_belegt)
    z = _ausfuehren(geplant, tmp_path)
    assert z["ziel_belegt"] == 2 and z.get("ausgefuehrt", 0) == 0
    assert all(p.read_bytes() == fremd for p in geplant.rglob("*.pdf") if "done" in p.parts or "unsicher" in p.parts)
    assert (geplant / "Scan_20250301.pdf").exists() and (geplant / "Scan_20250302.pdf").exists()
    zeilen = (geplant / la.JOURNAL).read_text(encoding="utf-8")
    z2 = _ausfuehren(geplant, tmp_path)           # «uebersprungen» zaehlt als solches, kein neuer Versuch
    assert z2["uebersprungen"] == 2 and z2["schon_ausgefuehrt"] == 0 and z2.get("ausgefuehrt", 0) == 0
    assert (geplant / la.JOURNAL).read_text(encoding="utf-8") == zeilen


def test_alter_pfad_beim_rueckweg_belegt_stehen_lassen(tmp_path, geplant):
    _ausfuehren(geplant, tmp_path)
    fremd = b"%PDF-1.4 jemand war schneller"
    (geplant / "Scan_20250301.pdf").write_bytes(fremd)
    z = la.zurueck(geplant)
    assert z["alt_belegt"] == 1 and z["zurueckgefuehrt"] == 1
    assert (geplant / "Scan_20250301.pdf").read_bytes() == fremd
    assert len([p for p in geplant.rglob("*.pdf") if "done" in p.parts or "unsicher" in p.parts]) == 1


# --- Absturz --------------------------------------------------------------------------------------------------

def _abstuerzen(monkeypatch, ort):
    """Wirft einmal Absturz: «vor»/«nach» der Bewegung, «pruefung» (vor dem Sichern), «erledigt» (vor der Zeile)."""
    aufgerufen = []
    echt_ren, echt_sichern, echt_journal = la._umbenennen_exklusiv, la._sichern, la._journal_anhaengen

    def ren(vfd, von, nfd, nach):
        if ort in ("vor", "nach") and not aufgerufen and not von.startswith(la.PROBE_PRAEFIX):
            aufgerufen.append(1)
            if ort == "vor":
                raise Absturz
            echt_ren(vfd, von, nfd, nach)
            raise Absturz
        return echt_ren(vfd, von, nfd, nach)

    def sichern(*fds):
        if ort == "pruefung" and not aufgerufen:
            aufgerufen.append(1)
            raise Absturz
        return echt_sichern(*fds)

    def journal(fd, eintrag):
        if ort == "erledigt" and eintrag["aktion"] == "erledigt" and not aufgerufen:
            aufgerufen.append(1)
            raise Absturz
        return echt_journal(fd, eintrag)
    monkeypatch.setattr(la, "_umbenennen_exklusiv", ren)
    monkeypatch.setattr(la, "_sichern", sichern)
    monkeypatch.setattr(la, "_journal_anhaengen", journal)
    return aufgerufen


@pytest.mark.parametrize("ort", ["vor", "nach", "pruefung", "erledigt"])
def test_absturz_beim_ausfuehren_neu_ausfuehren_und_rueckweg_enden_richtig(tmp_path, geplant, monkeypatch, ort):
    anfang = _zustand(geplant)
    with monkeypatch.context() as m:
        aufgerufen = _abstuerzen(m, ort)
        with pytest.raises(Absturz):
            _ausfuehren(geplant, tmp_path)
        assert aufgerufen
    # nie ein Verlust: jeder Inhalt ist noch irgendwo
    assert sorted(set(_zustand(geplant).values())) == sorted(set(anfang.values()))
    z = _ausfuehren(geplant, tmp_path)
    assert z.get("fortgesetzt", 0) + z.get("ausgefuehrt", 0) >= 1
    jetzt = _zustand(geplant)
    assert len(jetzt) == 2 and not set(anfang) & set(jetzt)                    # nie doppelt
    assert sorted(jetzt.values()) == sorted(anfang.values())
    assert _ausfuehren(geplant, tmp_path).get("ausgefuehrt", 0) == 0
    la.zurueck(geplant)
    assert _zustand(geplant) == anfang


@pytest.mark.parametrize("ort", ["vor", "nach", "pruefung"])
def test_absturz_beim_rueckweg_neuer_rueckweg_endet_richtig(tmp_path, geplant, monkeypatch, ort):
    anfang = _zustand(geplant)
    _ausfuehren(geplant, tmp_path)
    with monkeypatch.context() as m:
        aufgerufen = _abstuerzen(m, ort)
        with pytest.raises(Absturz):
            la.zurueck(geplant)
        assert aufgerufen
    assert sorted(set(_zustand(geplant).values())) == sorted(set(anfang.values()))
    la.zurueck(geplant)
    assert _zustand(geplant) == anfang
    assert la.zurueck(geplant) == {}


def _tausche_vor_der_bewegung(monkeypatch, name, inhalt=b"%PDF-1.4 fremd", wie="ersetzen"):
    """Im Zeitfenster vor dem Systemaufruf: die Datei `name` wird ersetzt (neue Inode) oder am Ort veraendert."""
    echt = la._umbenennen_exklusiv
    getan = []

    def ren(vfd, von, nfd, nach):
        if von == name and not getan:
            getan.append(1)
            if wie == "ersetzen":
                fd = os.open(f"{von}.neu", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=vfd)
                os.write(fd, inhalt)
                os.close(fd)
                os.rename(f"{von}.neu", von, src_dir_fd=vfd, dst_dir_fd=vfd)
            else:
                fd = os.open(von, os.O_WRONLY | os.O_APPEND, dir_fd=vfd)
                os.write(fd, inhalt)
                os.close(fd)
        return echt(vfd, von, nfd, nach)
    monkeypatch.setattr(la, "_umbenennen_exklusiv", ren)
    return getan


@pytest.mark.parametrize("wie", ["ersetzen", "anhaengen"])
def test_datei_zwischen_hash_und_bewegung_ersetzt_fremde_liegt_am_alten_ort(tmp_path, geplant, monkeypatch, wie):
    fremd = b"%PDF-1.4 fremd"
    original = (geplant / "Scan_20250301.pdf").read_bytes()
    getan = _tausche_vor_der_bewegung(monkeypatch, "Scan_20250301.pdf", fremd, wie)
    z = _ausfuehren(geplant, tmp_path)
    assert getan and z["sha_anders"] == 1 and z["ausgefuehrt"] == 1
    erwartet = fremd if wie == "ersetzen" else original + fremd
    assert (geplant / "Scan_20250301.pdf").read_bytes() == erwartet            # bytegleich am alten Ort
    assert '"grund": "sha_anders"' in (geplant / la.JOURNAL).read_text(encoding="utf-8")
    assert _ausfuehren(geplant, tmp_path)["uebersprungen"] == 1                # nicht erneut versucht


def test_datei_zwischen_hash_und_bewegung_ersetzt_auch_beim_fortsetzen(tmp_path, geplant, monkeypatch):
    fremd = b"%PDF-1.4 fremd"
    with monkeypatch.context() as m:
        _abstuerzen(m, "vor")
        with pytest.raises(Absturz):
            _ausfuehren(geplant, tmp_path)
    getan = _tausche_vor_der_bewegung(monkeypatch, "Scan_20250301.pdf", fremd)
    z = _ausfuehren(geplant, tmp_path)
    assert getan and z["sha_anders"] == 1
    assert (geplant / "Scan_20250301.pdf").read_bytes() == fremd


def test_datei_zwischen_hash_und_bewegung_ersetzt_auch_im_rueckweg(tmp_path, geplant, monkeypatch):
    fremd = b"%PDF-1.4 fremd"
    _ausfuehren(geplant, tmp_path)
    plan = _plan(geplant)
    neu = next(e["neu"] for e in plan["eintraege"] if e["alt"] == "Scan_20250301.pdf")
    getan = _tausche_vor_der_bewegung(monkeypatch, Path(neu).name, fremd)
    z = la.zurueck(geplant)
    assert getan and z["sha_anders"] == 1 and z["zurueckgefuehrt"] == 1
    assert (geplant / neu).read_bytes() == fremd and not (geplant / "Scan_20250301.pdf").exists()


def test_datei_im_hash_veraendert_geht_zurueck(tmp_path, geplant, monkeypatch):
    monkeypatch.setattr(la, "_hat_hash", lambda *a: True)
    echt = la._sha_fd
    getan = []

    def hash_und_aendern(fd):
        sha = echt(fd)
        if not getan:
            getan.append(1)
            with (geplant / "Scan_20250301.pdf").open("ab") as f:
                f.write(b"\n% spaeter angehaengt")
        return sha
    monkeypatch.setattr(la, "_sha_fd", hash_und_aendern)
    z = _ausfuehren(geplant, tmp_path)
    assert getan and z["sha_anders"] == 1 and z["ausgefuehrt"] == 1
    assert (geplant / "Scan_20250301.pdf").read_bytes().endswith(b"spaeter angehaengt")


def _nach_der_bewegung(monkeypatch, name, aktion):
    echt = la._umbenennen_exklusiv
    getan = []

    def ren(vfd, von, nfd, nach):
        echt(vfd, von, nfd, nach)
        if von == name and not getan:
            getan.append(1)
            aktion(vfd, von, nfd, nach)
    monkeypatch.setattr(la, "_umbenennen_exklusiv", ren)
    return getan


def test_nach_der_bewegung_veraendert_zurueck_oder_beide_inhalte_bleiben(tmp_path, geplant, monkeypatch):
    def anhaengen(vfd, von, nfd, nach):
        fd = os.open(nach, os.O_WRONLY | os.O_APPEND, dir_fd=nfd)
        os.write(fd, b"\n% geaendert")
        os.close(fd)
    getan = _nach_der_bewegung(monkeypatch, "Scan_20250301.pdf", anhaengen)
    z = _ausfuehren(geplant, tmp_path)
    assert getan and z["sha_anders"] == 1 and z["ausgefuehrt"] == 1
    assert (geplant / "Scan_20250301.pdf").read_bytes().endswith(b"geaendert")      # zurueck am alten Ort


def test_nach_der_bewegung_veraendert_und_alter_ort_belegt_nicht_zurueckfuehrbar(tmp_path, geplant, monkeypatch):
    def anhaengen_und_belegen(vfd, von, nfd, nach):
        fd = os.open(nach, os.O_WRONLY | os.O_APPEND, dir_fd=nfd)
        os.write(fd, b"\n% geaendert")
        os.close(fd)
        fd = os.open(von, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=vfd)
        os.write(fd, b"%PDF-1.4 jemand war schneller")
        os.close(fd)
    original = (geplant / "Scan_20250301.pdf").read_bytes()
    getan = _nach_der_bewegung(monkeypatch, "Scan_20250301.pdf", anhaengen_und_belegen)
    z = _ausfuehren(geplant, tmp_path)
    assert getan and z["nicht_zurueckfuehrbar"] == 1 and z["ausgefuehrt"] == 1
    assert (geplant / "Scan_20250301.pdf").read_bytes() == b"%PDF-1.4 jemand war schneller"
    gefunden = [p.read_bytes() for p in geplant.rglob("*.pdf") if p.read_bytes().startswith(original)]
    assert len(gefunden) == 1 and gefunden[0].endswith(b"geaendert")          # beide Inhalte vorhanden
    assert '"grund": "nicht_zurueckfuehrbar"' in (geplant / la.JOURNAL).read_text(encoding="utf-8")


def test_altes_journal_zwischen_link_und_unlink_beide_namen_nichts_geloescht(tmp_path, geplant):
    _ausfuehren(geplant, tmp_path)
    erster = next(e for e in _plan(geplant)["eintraege"] if e["neu"])
    os.link(geplant / erster["neu"], geplant / erster["alt"])                   # beide Namen, eine Inode
    zeilen = [json.loads(z) for z in (geplant / la.JOURNAL).read_text(encoding="utf-8").splitlines()]
    kennung = next(z["id"] for z in zeilen if z["aktion"] == "geplant" and z["alt"] == erster["alt"])
    (geplant / la.JOURNAL).write_text(
        "".join(json.dumps(z) + "\n" for z in zeilen if not (z["aktion"] == "erledigt" and z["id"] == kennung)),
        encoding="utf-8")
    z = _ausfuehren(geplant, tmp_path)
    assert z["doppelt"] == 1 and z.get("ausgefuehrt", 0) == 0
    assert (geplant / erster["alt"]).exists() and (geplant / erster["neu"]).exists()
    assert '"grund": "doppelt"' in (geplant / la.JOURNAL).read_text(encoding="utf-8")
    z2 = la.zurueck(geplant)                                                     # auch hier wird nichts geloescht
    assert (geplant / erster["alt"]).exists() and (geplant / erster["neu"]).exists()
    assert z2["zurueckgefuehrt"] == 1


def test_halb_geschriebene_letzte_journalzeile_stoert_nicht(tmp_path, geplant):
    _ausfuehren(geplant, tmp_path)
    with (geplant / la.JOURNAL).open("a", encoding="utf-8") as f:
        f.write('{"aktion": "gepl')
    assert la.zurueck(geplant)["zurueckgefuehrt"] == 2


def test_halbe_journalzeile_die_naechste_zeile_bleibt_lesbar_und_wird_gezaehlt(tmp_path, geplant):
    (geplant / la.JOURNAL).write_text('{"aktion": "gepl', encoding="utf-8")   # Absturz mitten in der Zeile
    (geplant / la.JOURNAL).chmod(0o600)
    z = _ausfuehren(geplant, tmp_path)
    assert z["ausgefuehrt"] == 2 and z["journal_unlesbar"] == 1
    zeilen = (geplant / la.JOURNAL).read_text(encoding="utf-8").splitlines()
    assert sum(1 for t in zeilen if t.startswith("{") and t.endswith("}")) == 4    # zwei Bewegungen, je zwei Zeilen
    r = la.zurueck(geplant)
    assert r["zurueckgefuehrt"] == 2 and r["journal_unlesbar"] == 1


def test_unlesbare_zeile_mittendrin_wird_uebergangen_und_gezaehlt(tmp_path, geplant):
    _ausfuehren(geplant, tmp_path)
    zeilen = (geplant / la.JOURNAL).read_text(encoding="utf-8").splitlines()
    zeilen.insert(1, "kein json {")
    zeilen.insert(3, '{"aktion": "erledigt"}')                                  # lesbar, aber ohne Kennung
    (geplant / la.JOURNAL).write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    r = la.zurueck(geplant)
    assert r["zurueckgefuehrt"] == 2 and r["journal_unlesbar"] == 2


def test_journal_nicht_lesbar_ist_halt(tmp_path, geplant):
    _ausfuehren(geplant, tmp_path)
    (geplant / la.JOURNAL).chmod(0)
    try:
        with pytest.raises(la.PlanFehler):
            la.zurueck(geplant)
    finally:
        (geplant / la.JOURNAL).chmod(0o600)


def test_journal_wird_mit_vollem_sync_gesichert(tmp_path, geplant, monkeypatch):
    gesichert = []
    echt = la._voll_sync
    monkeypatch.setattr(la, "_voll_sync", lambda fd: gesichert.append(fd) or echt(fd))
    _ausfuehren(geplant, tmp_path)
    assert len(gesichert) >= 2 * 2 + 4          # je Bewegung: zwei Journalzeilen und zwei Ordner, dazu neue Ordner


# --- Netz, Namen, Stempel, Modell ----------------------------------------------------------------------------

def test_alle_drei_befehle_laufen_ohne_netz_und_ohne_cloud_client(tmp_path, geplant, monkeypatch):
    def verboten(*a, **k):
        raise AssertionError("kein Netz, kein Cloud-Client")
    monkeypatch.setattr(dok_namer, "create_anthropic_client", verboten)
    monkeypatch.setattr(socket.socket, "connect", verboten)
    monkeypatch.setattr(socket, "create_connection", verboten)
    _vor(geplant, tmp_path)
    assert _ausfuehren(geplant, tmp_path)["ausgefuehrt"] == 2
    assert la.zurueck(geplant)["zurueckgefuehrt"] == 2


def test_cli_meldungen_ohne_namen_auch_bei_fehlern(tmp_path, ordner, monkeypatch, capsys):
    _pdf(ordner / "Scan_20250303.pdf", ["Kornfeld Treuhand AG", "Ort, 5. Februar 2025", "BRIEF"])
    projekt = _projekt(tmp_path)
    monkeypatch.setattr(la, "PROJEKT", projekt)
    ausgabe = tmp_path / "ausgabe"
    ausgabe.mkdir()
    echt = la.vorschau_mit_zahlen
    monkeypatch.setattr(la, "vorschau_mit_zahlen", lambda *a, **k: echt(*a, ausgabe=ausgabe, projekt=projekt,
                                                                       ocr=False, **k))
    echt_aus = la.ausfuehren
    monkeypatch.setattr(la, "ausfuehren", lambda *a, **k: echt_aus(*a, projekt=projekt, **k))

    def lauf(*argumente):
        monkeypatch.setattr("sys.argv", ["dok_namer.py", *argumente])
        try:
            dok_namer.main()
        except SystemExit as exc:
            return str(exc.code)
        return ""
    assert lauf("--vorschau", str(ordner)) == ""
    assert lauf("--ausfuehren", str(ordner)) == ""
    (ordner / lb.PLAN_DATEI).write_text("kaputt", encoding="utf-8")
    abbruch = lauf("--ausfuehren", str(ordner))
    assert abbruch.startswith("Abbruch")
    assert lauf("--zurueck", str(ordner)) == ""
    assert lauf("--vorschau", str(tmp_path / "gibt-es-nicht")).startswith("Abbruch")
    out, err = capsys.readouterr()
    kanaele = out + err + abbruch + (ausgabe / la.VORSCHAU_BERICHT).read_text(encoding="utf-8")
    for name in ("Sonnhalde", "Kornfeld", "Glasbau", "Treuhand", "Scan_2025"):
        assert name.lower() not in kanaele.lower(), name


def test_unerwartete_fehler_nennen_nur_die_klasse(tmp_path, geplant, monkeypatch):
    def kaputt(*a, **k):
        raise RuntimeError("Sonnhalde-Geheim.pdf")
    monkeypatch.setattr(la, "_sha_fd", kaputt)
    with pytest.raises(la.PlanFehler) as info:
        _ausfuehren(geplant, tmp_path)
    assert "Sonnhalde" not in str(info.value) and "RuntimeError" in str(info.value)
    assert info.value.__cause__ is None and info.value.__suppress_context__


def test_stempel_aendert_sich_nur_mit_der_benennung(tmp_path):
    p = _projekt(tmp_path, eingefroren=False)
    h0 = le.stempel_hash("regeln", (), p)
    for name in ("lokal_ausfuehren.py", "dok_namer.py"):
        (p / name).write_text("# geaendert\n", encoding="utf-8")
        assert le.stempel_hash("regeln", (), p) == h0, name
    for name in ("lokal_benennen.py", "lokal_text.py", "lokales_modell.py", "modelle.toml"):
        vorher = (p / name).read_text(encoding="utf-8")
        (p / name).write_text(vorher + "# geaendert\n", encoding="utf-8")
        assert le.stempel_hash("regeln", (), p) != h0, name
        (p / name).write_text(vorher, encoding="utf-8")
    assert le.stempel_hash("regeln", (), p, kombination="modell-vor-regel") != h0


class FalscherOllama:
    def __init__(self, antwort=None, wirft=None):
        self.antwort = antwort or {"message": {"content": json.dumps({
            "absender": "Sonnhalde Glasbau", "art": "Rechnung", "datum": "2025-03-12", "ordner": "unsicher"})},
            "done_reason": "stop", "prompt_eval_count": 10}
        self.wirft = wirft
        self.aufrufe = 0

    def chat(self, **kw):
        self.aufrufe += 1
        if self.wirft:
            raise self.wirft
        return self.antwort


def test_vorschau_mit_modell_speicher_fortsetzen_und_ollama_aus(tmp_path, ordner):
    _projekt(tmp_path, modell="gemma4:12b-it-qat", kombination="einig-sonst-einzeln", variante="ohne_format")
    client = FalscherOllama()
    _, z = _vor(ordner, tmp_path, client=client)
    plan = _plan(ordner)
    assert plan["modell"] == "gemma4:12b-it-qat" and plan["modell_zahlen"]["modell_fragen"] == 2
    assert client.aufrufe == 2 and stat.S_IMODE((ordner / "dok-namer-antworten.jsonl").stat().st_mode) == 0o600
    # Abbruch und Fortsetzen: keine doppelten Aufrufe
    client2 = FalscherOllama()
    _vor(ordner, tmp_path, client=client2)
    assert client2.aufrufe == 0 and _plan(ordner)["modell_zahlen"]["modell_aus_speicher"] == 2
    # Ollama aus (kein Speicher): Regeln allein, gezaehlt
    (ordner / "dok-namer-antworten.jsonl").unlink()
    _, z = _vor(ordner, tmp_path, client=FalscherOllama(wirft=ConnectionError("Sonnhalde")))
    plan = _plan(ordner)
    assert plan["modell_zahlen"]["modell_ollama_aus"] == 2 and z["im_plan"] >= 1


# --- Task 2: Pfade ueber Deskriptoren, Symlinks, Sperre ---------------------------------------------------------

def _plan_aendern(ordner, aendern):
    plan = _plan(ordner)
    aendern(plan)
    la._plan_schreiben(ordner, plan)


def _eintrag(plan, alt):
    return next(e for e in plan["eintraege"] if e["alt"] == alt)


def test_review_a_4_symlink_nach_base_other_geht_nicht_mehr_durch(tmp_path):
    """Nachgestellt: `base/s` ist ein Symlink nach `base-other`; `startswith` liess ihn bisher passieren."""
    base, anderes = tmp_path / "base", tmp_path / "base-other"
    _pdf(base / "Scan_20250301.pdf", BRIEF)
    _pdf(base / "Scan_20250302.pdf", GOLD)
    anderes.mkdir()
    os.symlink(anderes, base / "s")
    _vor(base, tmp_path)
    _plan_aendern(base, lambda p: _eintrag(p, "Scan_20250301.pdf").update(neu="s/Brief-20250301.pdf"))
    z = _ausfuehren(base, tmp_path)
    assert z["pfad_ungueltig"] == 1 and z["ausgefuehrt"] == 1
    assert list(anderes.iterdir()) == [] and (base / "Scan_20250301.pdf").exists()


def test_symlink_entsteht_erst_nach_der_vorpruefung_nichts_ausserhalb_angelegt(tmp_path, geplant, monkeypatch):
    ausserhalb = tmp_path / "ausserhalb"
    ausserhalb.mkdir()
    echt = la._waehle_ziel

    def waehle_dann_symlink(fd, rel):
        ergebnis = echt(fd, rel)
        for name in ("done", "unsicher"):
            if not (geplant / name).exists():
                os.symlink(ausserhalb, geplant / name)
        return ergebnis
    monkeypatch.setattr(la, "_waehle_ziel", waehle_dann_symlink)
    z = _ausfuehren(geplant, tmp_path)
    assert z["pfad_ungueltig"] >= 1 and z.get("ausgefuehrt", 0) == 0
    assert list(ausserhalb.iterdir()) == []
    assert (geplant / "Scan_20250301.pdf").exists() and (geplant / "Scan_20250302.pdf").exists()
    assert '"grund": "pfad_ungueltig"' in (geplant / la.JOURNAL).read_text(encoding="utf-8")


@pytest.mark.parametrize("ziel_im_ordner", [False, True])
def test_symlink_als_quelle_wird_nie_gefolgt(tmp_path, geplant, ziel_im_ordner):
    ziel = geplant / "gleiche-datei.bin" if ziel_im_ordner else tmp_path / "draussen.bin"
    ziel.write_bytes(b"ZIEL")
    original = (geplant / "Scan_20250301.pdf").read_bytes()
    (geplant / "Scan_20250301.pdf").unlink()
    os.symlink(ziel, geplant / "Scan_20250301.pdf")
    z = _ausfuehren(geplant, tmp_path)
    assert z["pfad_ungueltig"] == 1 and z["ausgefuehrt"] == 1
    assert (geplant / "Scan_20250301.pdf").is_symlink() and ziel.read_bytes() == b"ZIEL"
    assert original                                                                # nur die Datei, nicht der Verweis


def test_symlink_als_zwischenordner_der_quelle_und_als_zielordner(tmp_path, geplant):
    echt = geplant / "echt"
    _pdf(echt / "Scan_20250305.pdf", BRIEF)
    os.symlink(echt, geplant / "sub")
    os.mkdir(geplant / "innen")
    os.symlink(geplant / "innen", geplant / "zielverweis")

    def aendern(plan):
        e0 = _eintrag(plan, "Scan_20250301.pdf")
        e0["alt"] = "sub/Scan_20250305.pdf"
        e0["sha256"] = hashlib.sha256((echt / "Scan_20250305.pdf").read_bytes()).hexdigest()
        _eintrag(plan, "Scan_20250302.pdf")["neu"] = "zielverweis/Mahnung-20250203.pdf"
    _plan_aendern(geplant, aendern)
    z = _ausfuehren(geplant, tmp_path)
    assert z["pfad_ungueltig"] == 2 and z.get("ausgefuehrt", 0) == 0
    assert (echt / "Scan_20250305.pdf").exists() and list((geplant / "innen").iterdir()) == []
    assert (geplant / "Scan_20250302.pdf").exists()


@pytest.mark.parametrize("name", [la.JOURNAL, lb.PLAN_DATEI, lb.PLAN_DATEI + ".tmp", la.ANTWORTEN])
@pytest.mark.parametrize("befehl", ["vorschau", "ausfuehren", "zurueck"])
def test_symlink_als_journal_plan_tmp_oder_antwortdatei_ist_halt_vor_jeder_aenderung(tmp_path, geplant, name, befehl):
    ziel = tmp_path / "fremd.txt"
    ziel.write_text("FREMD", encoding="utf-8")
    if (geplant / name).exists():
        (geplant / name).unlink()
    os.symlink(ziel, geplant / name)
    vorher = (_dateien(geplant), _zustand(geplant))
    with pytest.raises(la.PlanFehler):
        {"vorschau": lambda: _vor(geplant, tmp_path), "ausfuehren": lambda: _ausfuehren(geplant, tmp_path),
         "zurueck": lambda: la.zurueck(geplant)}[befehl]()
    assert ziel.read_text(encoding="utf-8") == "FREMD" and (_dateien(geplant), _zustand(geplant)) == vorher
    assert not [p for p in tmp_path.iterdir() if p.name not in ("scans", "ausgabe", "projekt", "fremd.txt")]


def test_plan_ausserhalb_als_symlink_wird_nicht_gefolgt(tmp_path, geplant):
    echt = tmp_path / "plan-echt.json"
    echt.write_bytes((geplant / lb.PLAN_DATEI).read_bytes())
    os.symlink(echt, tmp_path / "plan-link.json")
    vorher = _zustand(geplant)
    with pytest.raises(la.PlanFehler):
        _ausfuehren(geplant, tmp_path, plan_datei=tmp_path / "plan-link.json")
    assert _zustand(geplant) == vorher
    assert _ausfuehren(geplant, tmp_path, plan_datei=echt)["ausgefuehrt"] == 2


def test_angelegt_als_symlink_wird_im_rueckweg_nie_gefolgt(tmp_path, geplant):
    leer = tmp_path / "leerer-ort"
    leer.mkdir()
    os.symlink(leer, geplant / "verweis")
    _ausfuehren(geplant, tmp_path)
    zeilen = [json.loads(z) for z in (geplant / la.JOURNAL).read_text(encoding="utf-8").splitlines()]
    for z in zeilen:
        if z["aktion"] == "geplant":
            z["angelegt"] = ["verweis", "../draussen"]
    (geplant / la.JOURNAL).write_text("".join(json.dumps(z) + "\n" for z in zeilen), encoding="utf-8")
    z = la.zurueck(geplant)
    assert z["zurueckgefuehrt"] == 2 and z["pfad_ungueltig"] == 4
    assert leer.is_dir() and (geplant / "verweis").is_symlink()


def test_pfade_im_journal_werden_gepruefte_nie_ausserhalb_bewegt(tmp_path, geplant):
    _ausfuehren(geplant, tmp_path)
    zeilen = [json.loads(z) for z in (geplant / la.JOURNAL).read_text(encoding="utf-8").splitlines()]
    for z in zeilen:
        if z["aktion"] == "geplant":
            z["alt"] = "../draussen.pdf"
    (geplant / la.JOURNAL).write_text("".join(json.dumps(z) + "\n" for z in zeilen), encoding="utf-8")
    vorher = _zustand(geplant)
    z = la.zurueck(geplant)
    assert z["pfad_ungueltig"] == 2 and _zustand(geplant) == vorher


def test_ordner_darf_ein_symlink_sein_er_wird_einmal_aufgeloest(tmp_path, ordner):
    verweis = tmp_path / "verweis"
    os.symlink(ordner, verweis)
    _vor(verweis, tmp_path)
    anfang = _zustand(ordner)
    assert _ausfuehren(verweis, tmp_path)["ausgefuehrt"] == 2
    assert la.zurueck(verweis)["zurueckgefuehrt"] == 2 and _zustand(ordner) == anfang


def test_zielwahl_stimmt_mit_unique_destination_ueberein(tmp_path):
    d = tmp_path / "ziel"
    d.mkdir()
    fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for name in ("Absender-Rechnung-20250101.pdf", "X" * 300 + ".pdf", "Aeussere-Strasse.PDF", "a.pdf",
                     "-".join(["Lang"] * 60) + ".pdf"):
            for _ in range(5):
                erwartet = dok_namer.unique_destination(d, name)
                ziel, angelegt = la._waehle_ziel(fd, f"ziel/{name}")
                assert Path(ziel).name == erwartet.name and angelegt == []
                erwartet.write_bytes(b"x")
        ziel, angelegt = la._waehle_ziel(fd, "neu/tiefer/Name.pdf")
        assert ziel == "neu/tiefer/Name.pdf" and angelegt == ["neu", "neu/tiefer"]
        os.symlink("gibt-es-nicht", d / "Baumelnd.pdf")                    # baumelnder Symlink zaehlt als belegt
        assert la._waehle_ziel(fd, "ziel/Baumelnd.pdf")[0] == "ziel/Baumelnd-2.pdf"
    finally:
        os.close(fd)


@contextlib.contextmanager
def _fremde_sperre(ordner):
    """Ein echter zweiter Prozess haelt die Sperre auf ORDNER."""
    code = ("import sys\nimport lokal_ausfuehren as la\n"
            "with la._sperre(sys.argv[1]):\n    print('bereit', flush=True)\n    sys.stdin.read()\n")
    prozess = subprocess.Popen([sys.executable, "-c", code, str(ordner)], cwd=str(Path(la.__file__).parent),
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert prozess.stdout.readline().strip() == "bereit"
        yield
    finally:
        prozess.stdin.close()
        prozess.wait(timeout=30)


@pytest.mark.parametrize("ueber_symlink", [False, True])
def test_zweiter_lauf_aus_anderem_prozess_feste_meldung_nichts_veraendert(tmp_path, geplant, ueber_symlink):
    os.symlink(geplant, tmp_path / "pfad-ueber-symlink")
    ziel = tmp_path / "pfad-ueber-symlink" if ueber_symlink else geplant
    vorher = (_dateien(geplant), _zustand(geplant), (geplant / lb.PLAN_DATEI).read_bytes())
    befehle = {
        "vorschau": lambda: la.vorschau_mit_zahlen(ziel, ausgabe=tmp_path / "ausgabe", ocr=False,
                                                   projekt=tmp_path / "projekt"),
        "ohne": lambda: la.vorschau_mit_zahlen(ziel, ausgabe=tmp_path / "ausgabe", ohne=["datum"],
                                               projekt=tmp_path / "projekt"),
        "ausser": lambda: la.vorschau_mit_zahlen(ziel, ausgabe=tmp_path / "ausgabe", ausser=["1"],
                                                 projekt=tmp_path / "projekt"),
        "ausfuehren": lambda: la.ausfuehren(ziel, projekt=tmp_path / "projekt"),
        "zurueck": lambda: la.zurueck(ziel),
    }
    with _fremde_sperre(geplant):
        for befehl in befehle.values():
            with pytest.raises(la.PlanFehler, match="anderer Lauf"):
                befehl()
        assert (_dateien(geplant), _zustand(geplant), (geplant / lb.PLAN_DATEI).read_bytes()) == vorher
    assert la.ausfuehren(ziel, projekt=tmp_path / "projekt")["ausgefuehrt"] == 2      # nach Prozessende frei
    assert la.zurueck(ziel)["zurueckgefuehrt"] == 2


def test_sperre_im_selben_prozess_schliesst_einen_zweiten_lauf_aus_und_gibt_frei(tmp_path, ordner):
    with la._sperre(ordner), pytest.raises(la.PlanFehler, match="anderer Lauf"), la._sperre(ordner):
        pytest.fail("die zweite Sperre darf nicht gelten")
    with la._sperre(ordner):
        pass
    with contextlib.suppress(la.PlanFehler), la._sperre(ordner):                      # auch nach einem Fehler frei
        raise la.PlanFehler("x")
    with la._sperre(ordner):
        pass


def test_sperre_nicht_unterstuetzt_ist_halt(tmp_path, ordner, monkeypatch):
    def keine_sperre(fd, art):
        raise OSError(errno.ENOTSUP, "keine Sperre")
    monkeypatch.setattr(la.fcntl, "flock", keine_sperre)
    with pytest.raises(la.PlanFehler, match="sperren"):
        _vor(ordner, tmp_path)
    assert not (ordner / lb.PLAN_DATEI).exists()


def test_kein_startswith_auf_pfaden_und_keine_loeschende_oder_ueberschreibende_funktion():
    import re
    quelle = Path(la.__file__).read_text(encoding="utf-8")
    assert "startswith(str(" not in quelle
    assert not re.search(r"os\.(link|replace|rename)\(|shutil\.(move|copy)", quelle)
    for zeile in quelle.splitlines():
        if "unlink(" in zeile and not zeile.strip().startswith(("#", '"')):
            assert "dir_fd=fd" in zeile, zeile                 # nur die eigenen Probedateien, relativ zu ORDNER


# --- Task 3: .PDF und Auslassungen -----------------------------------------------------------------------------

@pytest.mark.parametrize("alle", [False, True])
def test_endung_ohne_gross_kleinschreibung_ziel_endet_auf_pdf(tmp_path, alle):
    o = tmp_path / "scans"
    _pdf(o / "Scan_20250301.PDF", BRIEF)
    _pdf(o / "Scan_20250302.Pdf", GOLD)
    _pdf(o / "Scan_20250303.pdf", BRIEF)
    _, z = _vor(o, tmp_path, alle=alle)
    assert z["alle_pdfs"] == 3 and z["im_plan"] == 3
    assert all(e["neu"].endswith(".pdf") for e in _plan(o)["eintraege"])
    assert _ausfuehren(o, tmp_path)["ausgefuehrt"] == 3
    assert not list(o.glob("Scan_*"))
    if alle:
        _pdf(o / "tief" / "Scan_20250304.PDF", BRIEF)
        _, z = _vor(o, tmp_path, alle=True)
        assert z["alle_pdfs"] == 4 and z["im_plan"] == 1 and z["in_done_oder_unsicher"] == 3


@pytest.mark.parametrize("alle", [False, True])
def test_verknuepfungen_und_begleitdateien_gezaehlt_nie_gelesen_summe_stimmt(tmp_path, alle, monkeypatch):
    o = tmp_path / "scans"
    _pdf(o / "Scan_20250301.pdf", BRIEF)
    _pdf(tmp_path / "draussen" / "Fremd.pdf", GOLD)
    os.symlink(tmp_path / "draussen" / "Fremd.pdf", o / "Scan_20250302.pdf")             # Verknuepfung
    (o / "._Scan_20250303.pdf").write_bytes(b"\x00\x05\x16\x07 AppleDouble")             # Begleitdatei
    os.symlink(tmp_path / "draussen", o / "ordner-verweis")                               # nicht gefolgt
    echt = la.sha256_von
    gelesen = []
    monkeypatch.setattr(la, "sha256_von", lambda p: gelesen.append(Path(p).name) or echt(p))
    _, z = _vor(o, tmp_path, alle=alle)
    assert z["verknuepfung"] == 1 and z["begleitdatei"] == 1 and z["im_plan"] == 1
    assert z["alle_pdfs"] == 3 and sum(v for k, v in z.items() if k not in ("alle_pdfs", "in_ablage_bytegleich")) == 3
    assert gelesen == ["Scan_20250301.pdf"] and not any(e["alt"] != "Scan_20250301.pdf" for e in _plan(o)["eintraege"])
    bericht = (tmp_path / "ausgabe" / la.VORSCHAU_BERICHT).read_text(encoding="utf-8")
    assert "| verknuepfung | 1 |" in bericht and "| begleitdatei | 1 |" in bericht


# --- 02-10: Name ohne Scandatum (R16) ------------------------------------------------------------------------

def test_nur_ein_datum_ist_nichts_belegt_und_die_datei_bleibt_auch_mit_ohne(tmp_path):
    o = tmp_path / "scans"
    _pdf(o / "Scan_20250301.pdf", ["Hallo", "Ort, 12. Februar 2025", "ein paar Worte", "Weg 2, 8000 Ort"])
    _pdf(o / "Scan_20250302.pdf", BRIEF)
    anfang = _zustand(o)
    _vor(o, tmp_path)
    nur, voll = _plan(o)["eintraege"]
    assert nur["teile"]["datum"] == "20250212" and not nur["teile"]["absender"] and not nur["teile"]["art"]
    assert nur["neu"] == "" and nur["grund"] == "nichts_belegt" and voll["grund"] == "im_plan"
    _vor(o, tmp_path, ohne=["absender,art"])
    assert [(e["neu"], e["grund"]) for e in _plan(o)["eintraege"]] == [("", "nichts_belegt")] * 2
    assert _zustand(o) == anfang
    (o / lb.PLAN_DATEI).unlink()
    _vor(o, tmp_path, ohne=["absender,art"])                                   # frisch gerechnet: dasselbe
    assert [(e["neu"], e["grund"]) for e in _plan(o)["eintraege"]] == [("", "nichts_belegt")] * 2


def test_ohne_absender_steht_der_tag_nur_als_monat(tmp_path, ordner):
    _vor(ordner, tmp_path, ohne=["absender"])
    assert sorted(Path(e["neu"]).name for e in _plan(ordner)["eintraege"]) == [
        "Mahnung-202502.pdf", "Rechnung-202502.pdf"]


def test_fuenf_gleiche_ziele_in_einem_plan_zaehler_und_rundlauf(tmp_path):
    o = tmp_path / "scans"
    for i in range(1, 6):
        _pdf(o / f"Scan_2025030{i}.pdf", ["Sonnhalde Glasbau AG", "Weg 1, 8000 Ort", "RECHNUNG", f"Posten {i}"])
    _projekt(tmp_path)
    _vor(o, tmp_path)
    assert {Path(e["neu"]).name for e in _plan(o)["eintraege"]} == {"Sonnhalde-Glasbau-Rechnung.pdf"}
    anfang = _zustand(o)
    z = _ausfuehren(o, tmp_path)
    assert z["ausgefuehrt"] == 5 and z["ziel_umbenannt"] == 4
    assert {Path(p).name for p in _zustand(o)} == {
        "Sonnhalde-Glasbau-Rechnung.pdf", *(f"Sonnhalde-Glasbau-Rechnung-{i}.pdf" for i in range(2, 6))}
    assert sorted(_zustand(o).values()) == sorted(anfang.values())
    assert dok_namer.collect_known_senders(o) == {}
    la.zurueck(o)
    assert _zustand(o) == anfang


# --- 02-10: eigene Ergebnisse sind kein Wissen (Journal), .PDF zaehlt in der Ablage ---------------------------

KAT = "- key: 05_Wohnen\n  keywords: [glasbau]\n- key: 99_Rest\n  keywords: []\n"


def _journal(wurzel, *eintraege):
    """Ein Journal mit (neuer Pfad, sha256, letzte Aktion)."""
    zeilen = []
    for nr, (neu, sha, letzte) in enumerate(eintraege):
        zeilen.append({"aktion": "geplant", "id": f"i{nr}", "plan": "p", "nr": nr, "alt": f"Scan_{nr}.pdf", "neu": neu,
                       "sha256": sha})
        if letzte != "geplant":
            zeilen.append({"aktion": letzte, "id": f"i{nr}"})
    (wurzel / la.JOURNAL).write_text("".join(json.dumps(z) + "\n" for z in zeilen), encoding="utf-8")


def test_derselbe_lesefehler_in_zehn_dokumenten_wird_nie_bekannt(tmp_path):
    o = tmp_path / "scans"
    (o / "x").mkdir(parents=True)
    (o / "categories.yaml").write_text(KAT, encoding="utf-8")
    for i in range(1, 11):
        _pdf(o / f"Scan_202503{i:02d}.pdf", ["Sonnhalbe Glasbau AG", "Weg 1, 8000 Ort", "Ort, 12. Februar 2025",
                                            "RECHNUNG", f"Posten {i}"])
    _projekt(tmp_path)
    _vor(o, tmp_path)
    assert _ausfuehren(o, tmp_path)["ausgefuehrt"] == 10
    abgelegt = [p.name for p in (o / "done" / "05_Wohnen").iterdir()]
    assert len(abgelegt) == 10 and all(n.startswith("Sonnhalbe-Glasbau-Rechnung-20250212") for n in abgelegt)
    for regeln in (lb.Regelwahl(), lb.Regelwahl(ablage_ab_eins=True)):
        ktx = dataclasses.replace(la.kontext_aus_ordner(o), regeln=regeln)
        assert len(ktx.ablage) == 10 and lb.wissen(ktx) == {}
        assert lb._bekannt_tolerant("Sonnhalbe Glasbau", ktx) is None
        assert lb._ordner_aus_ablage("Sonnhalbe Glasbau", ktx, {"05_Wohnen"}) == ""
    # auch verschoben und umbenannt (gleicher Inhalt), auch als eigene Ablage und ueber done/ selbst
    (o / "done" / "01_X").mkdir()
    for nr, p in enumerate(sorted((o / "done" / "05_Wohnen").iterdir())):
        p.rename(o / "done" / "01_X" / f"Sonnhalbe-Glasbau-Brief-202401{nr + 10}.pdf")
    for ablage in (None, o, o / "done"):
        assert lb.wissen(la.kontext_aus_ordner(o, ablage)) == {}
    assert lb.wissen(la.kontext_aus_ordner(tmp_path / "anderswo", o / "done")) == {}
    la.zurueck(o)                                       # die Dateien liegen nicht mehr dort: nichts geschieht
    assert lb.wissen(la.kontext_aus_ordner(o)) == {}


@pytest.mark.parametrize("letzte,zaehlt", [("geplant", False), ("erledigt", False), ("uebersprungen", False),
                                           ("zurueck", True)])
def test_eigene_ergebnisse_nach_zustand_pfad_oder_sha(tmp_path, letzte, zaehlt):
    o = tmp_path / "scans"
    dateien = [_pdf(o / "done" / "01_X" / f"Talblick-Rechnung-2024010{i}.pdf", [f"x{i}"]) for i in (1, 2)]
    assert lb.wissen(la.kontext_aus_ordner(o))["talblick"].anzahl == 2
    _journal(o, ("done/01_X/Talblick-Rechnung-20240101.pdf", "0" * 64, letzte),
             ("unsicher/weg.pdf", la.sha256_von(dateien[1]), letzte))
    w = lb.wissen(la.kontext_aus_ordner(o))
    assert (w.get("talblick") is not None) is zaehlt


def test_unlesbare_journalzeile_wird_gezaehlt_unlesbares_journal_ist_halt(tmp_path, ordner):
    (ordner / la.JOURNAL).write_text('{"halb\n', encoding="utf-8")
    _vor(ordner, tmp_path)
    assert _plan(ordner)["modell_zahlen"]["journal_unlesbar"] == 1
    (ordner / la.JOURNAL).unlink()
    ablage = tmp_path / "ablage"
    _pdf(ablage / "done" / "01_X" / "Foo-Rechnung-20250101.pdf", BRIEF)
    (ablage / la.JOURNAL).symlink_to(tmp_path / "fremd")
    with pytest.raises(la.PlanFehler):
        la.kontext_aus_ordner(ordner, ablage)


def test_eval_ersetzt_die_ablage_die_eigenen_ergebnisse_bleiben_ausgeschlossen(tmp_path):
    o = tmp_path / "kopie"
    for i in (1, 2):
        _pdf(o / "done" / "01_X" / f"Talblick-Rechnung-2024010{i}.pdf", [f"x{i}"])
    _journal(o, *((f"done/01_X/Talblick-Rechnung-2024010{i}.pdf", "0" * 64, "erledigt") for i in (1, 2)))
    basis = la.kontext_aus_ordner(o)
    wie_eval = dataclasses.replace(basis, ablage=(("01_X", "Talblick-Rechnung-20240101.pdf"),
                                                  ("01_X", "Talblick-Rechnung-20240102.pdf")))
    assert lb.wissen(wie_eval) == {}


def test_pdf_gross_in_der_ablage_ist_wissen(tmp_path):
    o = tmp_path / "scans"
    _pdf(o / "done" / "01_X" / "Talblick-Rechnung-20240101.PDF", ["x"])
    _pdf(o / "done" / "01_X" / "Talblick-Brief-20240102.Pdf", ["y"])
    (o / "done" / "ordner.pdf").mkdir()
    ktx = la.kontext_aus_ordner(o)
    assert lb.wissen(ktx)["talblick"] == lb.Bekannt("Talblick", "ablage", 2)
    assert lb._ordner_aus_ablage("Talblick", ktx, {"01_X"}) == "01_X"
    assert len(la._ablage_infos(o, None)) == 2


def test_jeder_regelschalter_ist_ueber_die_eval_setzbar():
    for name in ("datum_neu", "absender_neu", "zweite_lesung", "ablage_ab_eins"):
        ktx = le.wende_regeln(lb.Kontext(regeln=lb.Regelwahl(ablage_ab_eins=False)), {name: True})
        assert [n for n, an in vars(ktx.regeln).items() if an] == [name]
    with pytest.raises(le.EvalAbbruch):
        le.wende_regeln(lb.Kontext(), {"erfunden": True})
