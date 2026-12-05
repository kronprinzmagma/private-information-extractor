"""Tests fuer ablage_umzug.py (Plan 03-01). Nur erfundene Dateien in tmp."""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import unicodedata
from pathlib import Path

import pytest

import ablage_umzug as um


@pytest.fixture(autouse=True)
def _freigabe(tmp_path, monkeypatch):
    """Plan 03-02a (R1): die Wurzel der Fixture `ablage` ist freigegeben; die Liste liegt in tmp."""
    import ablage_freigabe as af

    liste = tmp_path / "freigabe.yaml"
    liste.write_text(f"freigegeben:\n  - {json.dumps(str(tmp_path / 'wurzel'))}\n", encoding="utf-8")
    liste.chmod(0o600)
    monkeypatch.setattr(af, "FREIGABE", liste)


def _schreibe(wurzel: Path, rel: str, inhalt: bytes) -> Path:
    pfad = wurzel / rel
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(inhalt)
    return pfad


def _zustand(wurzel: Path) -> tuple[dict[str, bytes], set[str]]:
    """Alle Dateien bytegleich und alle Ordner, ohne den Arbeitsordner."""
    dateien, ordner = {}, set()
    for o, unter, namen in os.walk(wurzel):
        for u in unter:
            ordner.add(os.path.relpath(os.path.join(o, u), wurzel))
        for n in namen:
            p = os.path.join(o, n)
            dateien[os.path.relpath(p, wurzel)] = Path(p).read_bytes() if not os.path.islink(p) else b"LINK"
    return dateien, ordner


@pytest.fixture
def ablage(tmp_path: Path) -> tuple[Path, Path]:
    wurzel = tmp_path / "wurzel"
    arbeit = tmp_path / "arbeit" / "umzug"
    _schreibe(wurzel, "Ablage/Bank/Kontoauszug-Januar.pdf", b"bank-1")
    _schreibe(wurzel, "Ablage/Bank/2019/Scan_20190101.pdf", b"bank-2")
    _schreibe(wurzel, "Ablage/Wohnung/Mietvertrag.pdf", b"miete")
    _schreibe(wurzel, "Ablage/Varia/Notiz.pdf", b"varia")
    _schreibe(wurzel, "Ablage/umbenannt/Scan_20200202.pdf", b"miete")          # Original, Exemplar bleibt
    _schreibe(wurzel, "Ablage/umbenannt/Scan_20200303.pdf", b"nur-hier")       # Original ohne Exemplar
    _schreibe(wurzel, "Ablage/dok-namer-inbox/Bank-Kontoauszug.pdf", b"bank-1")
    _schreibe(wurzel, "Inbox/Scan_20240101.pdf", b"bank-1")
    _schreibe(wurzel, "Inbox/Neu.pdf", b"neu")
    arbeit.mkdir(parents=True)
    (arbeit / "zuordnung.yaml").write_text(
        "struktur: [02_Bank, 05_Wohnen]\n"
        "ordner:\n"
        "  Ablage/Bank: 02_Bank\n"
        "  Ablage/Wohnung: 05_Wohnen\n"
        "  Ablage/Varia: je_dokument\n", encoding="utf-8")
    return wurzel, arbeit


def _sicherung(wurzel: Path) -> Path:
    return wurzel.parent / f"sicherung-{wurzel.name}"


def _lauf(wurzel: Path, arbeit: Path) -> dict:
    """Inventar, Vollsicherung mit gueltiger Marke, Vorschlag."""
    um.inventar(wurzel, arbeit)
    shutil.rmtree(_sicherung(wurzel), ignore_errors=True)
    shutil.copytree(wurzel, _sicherung(wurzel), symlinks=True)
    assert um.sicherung_pruefen(wurzel, _sicherung(wurzel), arbeit)["fehlend"] == 0
    datei, _, _ = um.vorschlag(wurzel, arbeit)
    return json.loads(datei.read_text(encoding="ascii"))


def _je_alt(v: dict) -> dict[str, dict]:
    return {unicodedata.normalize("NFC", e["alt"]): e for e in v["eintraege"]}


# --- Inventar und Vorschlag ------------------------------------------------------------------------------------

def test_inventar_zaehlt_dateien_inhalte_doppelte(ablage):
    wurzel, arbeit = ablage
    zahlen = um.inventar(wurzel, arbeit)
    assert zahlen == {"dateien": 9, "inhalte": 6, "doppelte": 3, "verknuepfungen": 0, "platzhalter": 0}
    inv = json.loads((arbeit / "inventar.json").read_text(encoding="ascii"))
    assert {"pfad", "groesse", "mtime", "sha256"} <= set(inv["dateien"][0])
    assert (arbeit / "inventar.json").stat().st_mode & 0o777 == 0o600
    assert arbeit.stat().st_mode & 0o777 == 0o700


def test_vererbung_unterordner_behaelt_unterpfad(ablage):
    wurzel, arbeit = ablage
    e = _je_alt(_lauf(wurzel, arbeit))
    assert e["Ablage/Bank/2019/Scan_20190101.pdf"]["neu"] == "02_Bank/2019/Scan_20190101.pdf"
    assert e["Ablage/Bank/2019/Scan_20190101.pdf"]["grund"] == "ordner"
    assert e["Ablage/Wohnung/Mietvertrag.pdf"]["neu"] == "05_Wohnen/Mietvertrag.pdf"
    assert e["Ablage/Varia/Notiz.pdf"]["grund"] == "je_dokument" and e["Ablage/Varia/Notiz.pdf"]["neu"] is None
    assert e["Inbox/Neu.pdf"]["grund"] == "offen" and e["Inbox/Neu.pdf"]["neu"] is None


def test_nfd_ordner_trifft_nfc_zuordnung(tmp_path):
    wurzel, arbeit = tmp_path / "w", tmp_path / "a"
    nfd = unicodedata.normalize("NFD", "Bänk")
    _schreibe(wurzel, f"{nfd}/Unter/Brief.pdf", b"x")
    arbeit.mkdir()
    (arbeit / "zuordnung.yaml").write_text("ordner:\n  Bänk: Zíel\n", encoding="utf-8")
    e = _lauf(wurzel, arbeit)["eintraege"][0]
    assert e["grund"] == "ordner"
    assert e["neu"] == unicodedata.normalize("NFC", "Zíel/Unter/Brief.pdf")
    datei = sorted(arbeit.glob("vorschlag-*.json"))[-1]
    assert um.ausfuehren(datei, arbeit, melde=lambda _t: None) == {"verschoben": 1}
    assert (wurzel / unicodedata.normalize("NFC", "Zíel/Unter/Brief.pdf")).read_bytes() == b"x"


def test_doppelte_mit_vorrang(ablage):
    wurzel, arbeit = ablage
    e = _je_alt(_lauf(wurzel, arbeit))
    # bank-1: eigener Ordner gewinnt vor dok-namer-inbox und Inbox
    assert e["Ablage/Bank/Kontoauszug-Januar.pdf"]["grund"] == "ordner"
    for alt in ("Ablage/dok-namer-inbox/Bank-Kontoauszug.pdf", "Inbox/Scan_20240101.pdf"):
        assert e[alt]["grund"] == "doppelt"
        assert e[alt]["neu"] == f"99_Archiv/doppelt/{alt}"
        assert e[alt]["behalten"] == "Ablage/Bank/Kontoauszug-Januar.pdf"


def test_vorrang_sprechend_vor_scanname_dann_kuerzer(tmp_path):
    wurzel, arbeit = tmp_path / "w", tmp_path / "a"
    _schreibe(wurzel, "Inbox/Scan_20240101.pdf", b"x")
    _schreibe(wurzel, "Inbox/Unter/Sehr-langer-sprechender-Name.pdf", b"x")
    _schreibe(wurzel, "Inbox/Kurz.pdf", b"x")
    arbeit.mkdir()
    (arbeit / "zuordnung.yaml").write_text("ordner: {}\n", encoding="utf-8")
    e = _je_alt(_lauf(wurzel, arbeit))
    assert e["Inbox/Kurz.pdf"]["grund"] == "offen"
    assert e["Inbox/Scan_20240101.pdf"]["grund"] == "doppelt"
    assert e["Inbox/Unter/Sehr-langer-sprechender-Name.pdf"]["grund"] == "doppelt"


def test_original_nur_mit_verbleibendem_exemplar(ablage):
    wurzel, arbeit = ablage
    e = _je_alt(_lauf(wurzel, arbeit))
    assert e["Ablage/umbenannt/Scan_20200202.pdf"]["grund"] == "original"
    assert e["Ablage/umbenannt/Scan_20200202.pdf"]["neu"] == "99_Archiv/originale/Ablage/umbenannt/Scan_20200202.pdf"
    assert e["Ablage/umbenannt/Scan_20200303.pdf"]["grund"] == "offen"
    assert e["Ablage/umbenannt/Scan_20200303.pdf"]["neu"] is None


def test_original_ueber_verknuepfung(ablage):
    wurzel, arbeit = ablage
    inv_zahlen = um.inventar(wurzel, arbeit)
    assert inv_zahlen["dateien"] == 9
    inv = json.loads((arbeit / "inventar.json").read_text(encoding="ascii"))
    sha = {d["pfad"]: d["sha256"] for d in inv["dateien"]}
    (arbeit / "verknuepfung.json").write_text(json.dumps({"paare": [
        {"original": sha["Ablage/umbenannt/Scan_20200303.pdf"], "benannt": sha["Ablage/Varia/Notiz.pdf"]}]}))
    datei, _, _ = um.vorschlag(wurzel, arbeit)
    e = _je_alt(json.loads(datei.read_text(encoding="ascii")))
    assert e["Ablage/umbenannt/Scan_20200303.pdf"]["grund"] == "original"


def test_kollision_bekommt_suffix(tmp_path):
    wurzel, arbeit = tmp_path / "w", tmp_path / "a"
    _schreibe(wurzel, "Alt1/Brief.pdf", b"1")
    _schreibe(wurzel, "Alt2/Brief.pdf", b"2")
    _schreibe(wurzel, "Ziel/Brief-2.pdf", b"liegt schon da")
    arbeit.mkdir()
    (arbeit / "zuordnung.yaml").write_text("ordner:\n  Alt1: Ziel\n  Alt2: Ziel\n", encoding="utf-8")
    e = _je_alt(_lauf(wurzel, arbeit))
    assert e["Alt1/Brief.pdf"]["neu"] == "Ziel/Brief.pdf"
    assert e["Alt2/Brief.pdf"]["neu"] == "Ziel/Brief-3.pdf"


def test_ziel_ausserhalb_struktur_oder_mit_punkten_abgewiesen(tmp_path):
    wurzel, arbeit = tmp_path / "w", tmp_path / "a"
    _schreibe(wurzel, "Alt/Brief.pdf", b"1")
    arbeit.mkdir()
    um.inventar(wurzel, arbeit)
    for text in ("ordner:\n  Alt: ../draussen\n", "ordner:\n  Alt: /abs\n",
                 "struktur: [01_A]\nordner:\n  Alt: 02_B\n", "ordner:\n  Alt: 99_Archiv/x\n"):
        (arbeit / "zuordnung.yaml").write_text(text, encoding="utf-8")
        with pytest.raises(um.Abbruch):
            um.vorschlag(wurzel, arbeit)


def test_symlinks_werden_nicht_verfolgt(tmp_path):
    wurzel, arbeit, draussen = tmp_path / "w", tmp_path / "a", tmp_path / "draussen"
    _schreibe(draussen, "Geheim.pdf", b"geheim")
    _schreibe(wurzel, "Alt/Brief.pdf", b"1")
    (wurzel / "Alt" / "Link.pdf").symlink_to(draussen / "Geheim.pdf")
    (wurzel / "LinkOrdner").symlink_to(draussen, target_is_directory=True)
    arbeit.mkdir()
    zahlen = um.inventar(wurzel, arbeit)
    assert zahlen["dateien"] == 1 and zahlen["verknuepfungen"] == 2
    assert "geheim" not in (arbeit / "inventar.json").read_text(encoding="ascii").lower()


def test_ausfuehren_weist_symlink_und_punkte_ab(ablage, tmp_path):
    wurzel, arbeit = ablage
    v = _lauf(wurzel, arbeit)
    draussen = tmp_path / "draussen"
    draussen.mkdir()
    v["eintraege"] = [
        {"alt": "Ablage/Wohnung/Mietvertrag.pdf", "neu": "../draussen/x.pdf", "sha256": "0", "groesse": 0},
        {"alt": "Ablage/Wohnung/Mietvertrag.pdf", "neu": "Link/x.pdf", "sha256": "0", "groesse": 0},
    ]
    (wurzel / "Link").symlink_to(draussen, target_is_directory=True)
    datei = arbeit / "manipuliert.json"
    datei.write_text(json.dumps(v), encoding="ascii")
    vorher = _zustand(wurzel)
    zahlen = um.ausfuehren(datei, arbeit, melde=lambda _t: None)
    assert zahlen == {"abgewiesen": 2}
    assert _zustand(wurzel) == vorher
    assert list(draussen.iterdir()) == []


# --- Ausfuehren, Zurueck, Pruefen ------------------------------------------------------------------------------

def test_ausfuehren_verschiebt_und_zurueck_stellt_her(ablage):
    wurzel, arbeit = ablage
    vorher = _zustand(wurzel)
    _lauf(wurzel, arbeit)
    datei = sorted(arbeit.glob("vorschlag-*.json"))[-1]
    zahlen = um.ausfuehren(datei, arbeit, melde=lambda _t: None)
    assert zahlen == {"verschoben": 6}
    assert (wurzel / "02_Bank/2019/Scan_20190101.pdf").read_bytes() == b"bank-2"
    assert (wurzel / "99_Archiv/doppelt/Inbox/Scan_20240101.pdf").read_bytes() == b"bank-1"
    assert not (wurzel / "Ablage/Bank/Kontoauszug-Januar.pdf").exists()
    assert um.pruefen(wurzel, arbeit) == {"inhalte": 6, "vorhanden": 6, "fehlend": 0}
    journal = sorted(arbeit.glob("journal-*.jsonl"))[-1]
    assert journal.stat().st_mode & 0o777 == 0o600
    rueck = um.zurueck(journal, arbeit, melde=lambda _t: None)
    assert rueck["zurueck"] == 6 and rueck["ordner_entfernt"] > 0
    assert _zustand(wurzel) == vorher


def test_nur_ein_zielordner(ablage):
    wurzel, arbeit = ablage
    v = _lauf(wurzel, arbeit)
    nummer = v["zielordner"].index("05_Wohnen") + 1
    datei = sorted(arbeit.glob("vorschlag-*.json"))[-1]
    assert um.ausfuehren(datei, arbeit, nur=str(nummer), melde=lambda _t: None) == {"verschoben": 1}
    assert (wurzel / "05_Wohnen/Mietvertrag.pdf").exists()
    assert (wurzel / "Ablage/Bank/Kontoauszug-Januar.pdf").exists()
    with pytest.raises(um.Abbruch):
        um.ausfuehren(datei, arbeit, nur="gibt-es-nicht", melde=lambda _t: None)


def test_geaenderte_datei_wird_nicht_verschoben(ablage):
    wurzel, arbeit = ablage
    _lauf(wurzel, arbeit)
    (wurzel / "Ablage/Wohnung/Mietvertrag.pdf").write_bytes(b"veraendert")
    datei = sorted(arbeit.glob("vorschlag-*.json"))[-1]
    zahlen = um.ausfuehren(datei, arbeit, melde=lambda _t: None)
    assert zahlen["geaendert"] == 1
    assert (wurzel / "Ablage/Wohnung/Mietvertrag.pdf").read_bytes() == b"veraendert"
    assert not (wurzel / "05_Wohnen/Mietvertrag.pdf").exists()


def test_nie_ueberschreiben(ablage):
    wurzel, arbeit = ablage
    _lauf(wurzel, arbeit)
    _schreibe(wurzel, "05_Wohnen/Mietvertrag.pdf", b"inzwischen da")
    datei = sorted(arbeit.glob("vorschlag-*.json"))[-1]
    zahlen = um.ausfuehren(datei, arbeit, melde=lambda _t: None)
    assert zahlen["ziel_belegt"] == 1
    assert (wurzel / "05_Wohnen/Mietvertrag.pdf").read_bytes() == b"inzwischen da"
    assert (wurzel / "Ablage/Wohnung/Mietvertrag.pdf").read_bytes() == b"miete"


def test_verschieben_ohne_ueberschreiben_direkt(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_bytes(b"a")
    b.write_bytes(b"b")
    with pytest.raises(FileExistsError):
        um.verschiebe_ohne_ueberschreiben(a, b)
    assert a.read_bytes() == b"a" and b.read_bytes() == b"b"
    c = tmp_path / "c"
    um.verschiebe_ohne_ueberschreiben(a, c)
    assert c.read_bytes() == b"a" and not a.exists()


def test_abbruch_mitten_im_ausfuehren_dann_zurueck(ablage):
    wurzel, arbeit = ablage
    vorher = _zustand(wurzel)
    _lauf(wurzel, arbeit)
    datei = sorted(arbeit.glob("vorschlag-*.json"))[-1]
    aufrufe = []

    def bricht_ab(quelle: Path, ziel: Path) -> None:
        aufrufe.append(1)
        if len(aufrufe) == 3:
            raise KeyboardInterrupt               # nach der Journalzeile, vor dem Verschieben
        um.verschiebe_ohne_ueberschreiben(quelle, ziel)

    with pytest.raises(KeyboardInterrupt):
        um.ausfuehren(datei, arbeit, verschieben=bricht_ab, melde=lambda _t: None)
    assert _zustand(wurzel) != vorher
    journal = sorted(arbeit.glob("journal-*.jsonl"))[-1]
    zeilen = [json.loads(z) for z in journal.read_text(encoding="ascii").splitlines()]
    assert sum(z["art"] == "verschiebe" for z in zeilen) == 3
    assert sum(z["art"] == "erledigt" for z in zeilen) == 2
    rueck = um.zurueck(journal, arbeit, melde=lambda _t: None)
    assert rueck["zurueck"] == 2 and rueck["schon_zurueck"] == 1
    assert _zustand(wurzel) == vorher


def test_zurueck_nur_wenn_unveraendert_und_alter_ort_frei(ablage):
    wurzel, arbeit = ablage
    _lauf(wurzel, arbeit)
    datei = sorted(arbeit.glob("vorschlag-*.json"))[-1]
    um.ausfuehren(datei, arbeit, melde=lambda _t: None)
    (wurzel / "05_Wohnen/Mietvertrag.pdf").write_bytes(b"am ziel veraendert")
    _schreibe(wurzel, "Ablage/Bank/Kontoauszug-Januar.pdf", b"alter ort neu belegt")
    journal = sorted(arbeit.glob("journal-*.jsonl"))[-1]
    rueck = um.zurueck(journal, arbeit, melde=lambda _t: None)
    assert rueck["geaendert"] == 1 and rueck["alter_ort_belegt"] == 1 and rueck["zurueck"] == 4
    assert (wurzel / "05_Wohnen/Mietvertrag.pdf").read_bytes() == b"am ziel veraendert"
    assert (wurzel / "Ablage/Bank/Kontoauszug-Januar.pdf").read_bytes() == b"alter ort neu belegt"
    assert (wurzel / "02_Bank/Kontoauszug-Januar.pdf").read_bytes() == b"bank-1"


def test_pruefen_findet_fehlendes_exemplar(ablage):
    wurzel, arbeit = ablage
    um.inventar(wurzel, arbeit)
    (wurzel / "Inbox/Neu.pdf").rename(wurzel.parent / "weg.pdf")
    assert um.pruefen(wurzel, arbeit) == {"inhalte": 6, "vorhanden": 5, "fehlend": 1}
    assert um.main(["--arbeit", str(arbeit), "pruefen", str(wurzel)]) == 1


# --- Seite und Bildschirm --------------------------------------------------------------------------------------

def test_seite_ohne_netz_mit_filter_und_zaehler(ablage):
    wurzel, arbeit = ablage
    _lauf(wurzel, arbeit)
    seite = (arbeit / "vorschlag.html").read_text(encoding="utf-8")
    assert "default-src 'none'" in seite
    assert "http://" not in seite and "https://" not in seite
    assert 'value="doppelt"' in seite and "doppelt (2)" in seite
    assert "<h2>02_Bank" in seite and "Kontoauszug-Januar.pdf" in seite
    assert (arbeit / "vorschlag.html").stat().st_mode & 0o777 == 0o600


def _uebersicht(seite: str) -> list[tuple[str, str, int, dict[str, int]]]:
    """Zeilen der Ordner-Uebersicht, wie sie ohne Skript im HTML stehen."""
    tabelle = re.search(r'<table id="uebersicht">.*?<tbody>(.*?)</tbody>', seite, re.S).group(1)
    zeilen = []
    for zeile in re.findall(r"<tr>(.*?)</tr>", tabelle, re.S):
        alt, neu, anzahl, gruende = re.findall(r"<td[^>]*>(.*?)</td>", zeile, re.S)
        je = {g: int(n) for g, n in re.findall(r'data-grund="(\w+)" data-zahl="(\d+)"', gruende)}
        zeilen.append((html.unescape(alt), html.unescape(neu), int(re.sub(r"<[^>]*>", "", anzahl)), je))
    return zeilen


def test_seite_zuoberst_uebersicht_je_ordner_und_ziel(ablage):
    wurzel, arbeit = ablage
    _schreibe(wurzel, "Ablage/Bank/Zweitexemplar-vom-Kontoauszug.pdf", b"bank-1")  # zweites Ziel, gleicher Ordner
    _schreibe(wurzel, "Ablage/Bank-Alt & <Neu>/a.pdf", b"alt-a")      # sortiert nach Pfadteilen, maskiert
    _schreibe(wurzel, "Lose.pdf", b"lose")
    _lauf(wurzel, arbeit)
    seite = (arbeit / "vorschlag.html").read_text(encoding="utf-8")
    assert _uebersicht(seite) == [
        ("(oberste Ebene)", "bleibt liegen", 1, {"offen": 1}),
        ("Ablage/Bank", "02_Bank", 1, {"ordner": 1}),
        ("Ablage/Bank", "99_Archiv/doppelt/Ablage/Bank", 1, {"doppelt": 1}),
        ("Ablage/Bank/2019", "02_Bank/2019", 1, {"ordner": 1}),
        ("Ablage/Bank-Alt & <Neu>", "bleibt liegen", 1, {"offen": 1}),
        ("Ablage/dok-namer-inbox", "99_Archiv/doppelt/Ablage/dok-namer-inbox", 1, {"doppelt": 1}),
        ("Ablage/umbenannt", "99_Archiv/originale/Ablage/umbenannt", 1, {"original": 1}),
        ("Ablage/umbenannt", "bleibt liegen", 1, {"offen": 1}),
        ("Ablage/Varia", "bleibt liegen", 1, {"je_dokument": 1}),
        ("Ablage/Wohnung", "05_Wohnen", 1, {"ordner": 1}),
        ("Inbox", "99_Archiv/doppelt/Inbox", 1, {"doppelt": 1}),
        ("Inbox", "bleibt liegen", 1, {"offen": 1}),
    ]
    assert "<Neu>" not in seite


def test_seite_uebersicht_zaehlt_je_zeile_alle_gruende(tmp_path):
    zeilen = [{"alt": f"A/{i}.pdf", "neu": None, "grund": g, "behalten": None}
              for i, g in enumerate(["offen", "je_dokument", "offen", "archiv"])]
    seite = um.seite({"eintraege": zeilen, "zielordner": [], "erstellt": "heute"})
    assert _uebersicht(seite) == [("A", "bleibt liegen", 4, {"je_dokument": 1, "offen": 2, "archiv": 1})]


def test_seite_einzelliste_eingeklappt_unter_der_uebersicht(ablage):
    wurzel, arbeit = ablage
    _lauf(wurzel, arbeit)
    seite = (arbeit / "vorschlag.html").read_text(encoding="utf-8")
    anfang, ende = seite.index("<details>"), seite.index("</details>")      # ohne `open`: eingeklappt
    assert seite.index('class="filter"') < seite.index('id="uebersicht"') < anfang
    assert seite.count("<details") == 1 and "<summary>Einzelliste (9 Dateien)</summary>" in seite
    assert all(anfang < m.start() < ende for m in re.finditer("<section>", seite))
    # ohne Skript stimmen auch die Zaehler der Einzelliste, und ein Hinweis erklaert die Haekchen
    assert '<span class="sichtbar"></span>' not in seite and 'id="ohne-skript"' in seite
    assert "<script src" not in seite


def test_ausgabe_nennt_keine_namen(ablage, capsys):
    wurzel, arbeit = ablage
    pfad = (wurzel / "Ablage/Wohnung/Mietvertrag.pdf")
    vorher = _zustand(wurzel)
    a = ["--arbeit", str(arbeit)]
    assert um.main([*a, "inventar", str(wurzel)]) == 0
    shutil.copytree(wurzel, _sicherung(wurzel))
    assert um.main([*a, "sicherung-pruefen", str(wurzel), str(_sicherung(wurzel))]) == 0
    assert um.main([*a, "vorschlag", str(wurzel)]) == 0
    datei = sorted(arbeit.glob("vorschlag-*.json"))[-1]
    assert um.main([*a, "ausfuehren", datei.name]) == 0
    assert um.main([*a, "pruefen", str(wurzel)]) == 0
    journal = sorted(arbeit.glob("journal-*.jsonl"))[-1]
    assert um.main([*a, "bericht", journal.name]) == 0
    assert um.main([*a, "zurueck", journal.name]) == 0
    assert _zustand(wurzel) == vorher and pfad.exists()
    assert um.main([*a, "vorschlag", str(wurzel / "fehlt")]) == 2
    ausgabe = capsys.readouterr()
    text = ausgabe.out + ausgabe.err
    for name in ("Ablage", "Bank", "Wohn", "Varia", "Miet", "Konto", "Notiz", "Scan_", "Inbox", "Neu.pdf",
                 "umbenannt", "dok-namer-inbox", "Archiv", str(wurzel), "sicherung-"):
        assert name not in text, name
    assert "Je Grund:" in text and "doppelt 2" in text


def test_fehler_ohne_traceback(ablage, capsys, monkeypatch):
    wurzel, arbeit = ablage

    def kaputt(*_a, **_k):
        raise RuntimeError(f"{wurzel}/Ablage/Bank/geheim.pdf")

    monkeypatch.setattr(um, "inventar", kaputt)
    assert um.main(["--arbeit", str(arbeit), "inventar", str(wurzel)]) == 1
    text = capsys.readouterr().out
    assert text.strip() == "Abbruch: RuntimeError"


# --- Vollsicherung, Bericht, Pruefen nach Ausfuehren -----------------------------------------------------------

def test_ausfuehren_ohne_sicherungsmarke_abgewiesen(ablage):
    wurzel, arbeit = ablage
    um.inventar(wurzel, arbeit)
    datei, _, _ = um.vorschlag(wurzel, arbeit)
    vorher = _zustand(wurzel)
    with pytest.raises(um.Abbruch):
        um.ausfuehren(datei, arbeit, melde=lambda _t: None)
    assert _zustand(wurzel) == vorher
    assert not list(arbeit.glob("journal-*.jsonl"))


def test_marke_gilt_nur_fuer_dasselbe_inventar(ablage):
    wurzel, arbeit = ablage
    _lauf(wurzel, arbeit)
    alt_vorschlag = sorted(arbeit.glob("vorschlag-*.json"))[-1]
    _schreibe(wurzel, "Inbox/Spaeter.pdf", b"spaeter")
    um.inventar(wurzel, arbeit)                           # neues Inventar: alte Marke und alter Vorschlag ungueltig
    with pytest.raises(um.Abbruch):
        um.ausfuehren(alt_vorschlag, arbeit, melde=lambda _t: None)
    neu, _, _ = um.vorschlag(wurzel, arbeit)
    with pytest.raises(um.Abbruch):
        um.ausfuehren(neu, arbeit, melde=lambda _t: None)


def test_sicherung_pruefen_erkennt_fehlende_datei(ablage):
    wurzel, arbeit = ablage
    um.inventar(wurzel, arbeit)
    sicherung = _sicherung(wurzel)
    shutil.copytree(wurzel, sicherung)
    (sicherung / "Inbox/Neu.pdf").unlink()
    assert um.sicherung_pruefen(wurzel, sicherung, arbeit) == {"inhalte": 6, "vorhanden": 5, "fehlend": 1}
    marke = json.loads((arbeit / "sicherung-marke.json").read_text(encoding="ascii"))
    assert marke["gueltig"] is False and marke["fehlend"] == 1
    datei, _, _ = um.vorschlag(wurzel, arbeit)
    with pytest.raises(um.Abbruch):
        um.ausfuehren(datei, arbeit, melde=lambda _t: None)
    assert um.main(["--arbeit", str(arbeit), "sicherung-pruefen", str(wurzel), str(sicherung)]) == 1


def test_sicherung_in_der_wurzel_abgewiesen(ablage):
    wurzel, arbeit = ablage
    um.inventar(wurzel, arbeit)
    with pytest.raises(um.Abbruch):
        um.sicherung_pruefen(wurzel, wurzel / "Ablage", arbeit)


def test_bericht_listet_jede_bewegung(ablage):
    wurzel, arbeit = ablage
    v = _lauf(wurzel, arbeit)
    datei = sorted(arbeit.glob("vorschlag-*.json"))[-1]
    um.ausfuehren(datei, arbeit, melde=lambda _t: None)
    journal = sorted(arbeit.glob("journal-*.jsonl"))[-1]
    zeilen = [json.loads(z) for z in journal.read_text(encoding="ascii").splitlines()]
    assert all({"zeit", "grund", "alt", "neu", "sha256"} <= set(z) for z in zeilen if z["art"] == "verschiebe")
    seite, zahlen = um.bericht(journal, arbeit)
    assert zahlen["verschoben"] == 6
    text = seite.read_text(encoding="utf-8")
    for e in v["eintraege"]:
        if e["neu"]:
            assert e["alt"] in text and e["neu"] in text
    assert seite.stat().st_mode & 0o777 == 0o600


def test_ausfuehren_prueft_danach_und_meldet_fehlendes(ablage, monkeypatch, capsys):
    wurzel, arbeit = ablage
    _lauf(wurzel, arbeit)
    datei = sorted(arbeit.glob("vorschlag-*.json"))[-1]
    from collections import Counter
    monkeypatch.setattr(um, "pruefen", lambda *_a, **_k: Counter({"inhalte": 6, "vorhanden": 5, "fehlend": 1}))
    assert um.main(["--arbeit", str(arbeit), "ausfuehren", datei.name]) == 1
    assert "fehlend 1" in capsys.readouterr().out


# --- Platzhalter (Cloud-Laufwerk nur online) ---------------------------------------------------------------------------

PLATZHALTER = b"P" * 37            # eindeutige Groesse; nur sie gilt im Test als Platzhalter


def _platzhalter_simulieren(monkeypatch):
    monkeypatch.setattr(um, "ist_platzhalter", lambda st: st.st_size == len(PLATZHALTER))
    echt = um.auf.sha256_von

    def nie_platzhalter_lesen(pfad):
        assert Path(pfad).stat().st_size != len(PLATZHALTER), "Platzhalter gelesen"
        return echt(pfad)

    monkeypatch.setattr(um.auf, "sha256_von", nie_platzhalter_lesen)


def test_platzhalter_werden_gezaehlt_nicht_gelesen_und_sperren_ausfuehren(ablage, monkeypatch):
    wurzel, arbeit = ablage
    _schreibe(wurzel, "Ablage/Wohnung/Nur-online.pdf", PLATZHALTER)
    _platzhalter_simulieren(monkeypatch)
    zahlen = um.inventar(wurzel, arbeit)
    assert zahlen["platzhalter"] == 1 and zahlen["dateien"] == 10 and zahlen["inhalte"] == 6
    inv = json.loads((arbeit / "inventar.json").read_text(encoding="ascii"))
    assert [d["sha256"] for d in inv["dateien"] if d.get("platzhalter")] == [None]
    shutil.copytree(wurzel, _sicherung(wurzel))
    with pytest.raises(um.Abbruch):
        um.sicherung_pruefen(wurzel, _sicherung(wurzel), arbeit)
    datei, _, _ = um.vorschlag(wurzel, arbeit)
    vorher = _zustand(wurzel)
    with pytest.raises(um.Abbruch):
        um.ausfuehren(datei, arbeit, melde=lambda _t: None)
    assert _zustand(wurzel) == vorher
    assert um.pruefen(wurzel, arbeit)["fehlend"] == 0


def test_zurueck_verschiebt_platzhalter_ohne_lesen(ablage, monkeypatch):
    wurzel, arbeit = ablage
    _schreibe(wurzel, "Ablage/Wohnung/Spaeter-online.pdf", PLATZHALTER)
    vorher = _zustand(wurzel)
    _lauf(wurzel, arbeit)
    datei = sorted(arbeit.glob("vorschlag-*.json"))[-1]
    um.ausfuehren(datei, arbeit, melde=lambda _t: None)
    assert (wurzel / "05_Wohnen/Spaeter-online.pdf").exists()
    _platzhalter_simulieren(monkeypatch)               # inzwischen nur noch online
    journal = sorted(arbeit.glob("journal-*.jsonl"))[-1]
    rueck = um.zurueck(journal, arbeit, melde=lambda _t: None)
    assert rueck["zurueck"] == 7
    assert _zustand(wurzel) == vorher


# --- Sicherheitspruefung 2026-11-26 ----------------------------------------------------------------------------

def _ausgefuehrt(wurzel: Path, arbeit: Path, nur: str | None = None, **k) -> Path:
    datei = sorted(arbeit.glob("vorschlag-*.json"))[-1]
    um.ausfuehren(datei, arbeit, nur=nur, melde=lambda _t: None, **k)
    return max(arbeit.glob("journal-*.jsonl"), key=lambda p: p.stat().st_mtime_ns)


def test_journal_abgeschnittene_letzte_zeile_gilt(ablage):
    wurzel, arbeit = ablage
    vorher = _zustand(wurzel)
    _lauf(wurzel, arbeit)
    journal = _ausgefuehrt(wurzel, arbeit)
    with journal.open("a", encoding="ascii") as f:
        f.write('{"art": "verschiebe", "alt": "Abl')
    rueck = um.zurueck(journal, arbeit, melde=lambda _t: None)
    assert rueck["zeile_abgeschnitten"] == 1 and rueck["zurueck"] == 6
    assert _zustand(wurzel) == vorher


def test_journal_kaputte_fruehere_zeile_abgewiesen(ablage):
    wurzel, arbeit = ablage
    _lauf(wurzel, arbeit)
    journal = _ausgefuehrt(wurzel, arbeit)
    zeilen = journal.read_text(encoding="ascii").splitlines()
    zeilen[2] = zeilen[2][:10]
    journal.write_text("\n".join(zeilen) + "\n", encoding="ascii")
    with pytest.raises(um.Abbruch):
        um.zurueck(journal, arbeit, melde=lambda _t: None)


def test_pakete_sind_eine_einheit_und_nie_doppelt(ablage):
    wurzel, arbeit = ablage
    _schreibe(wurzel, "Ablage/Bank/Notiz.rtfd/TXT.rtf", b"paket")
    _schreibe(wurzel, "Ablage/Bank/Notiz.rtfd/Bild.png", b"bild")
    _schreibe(wurzel, "Inbox/Kopie.rtfd/TXT.rtf", b"paket")
    _schreibe(wurzel, "Inbox/Kopie.rtfd/Bild.png", b"bild")
    vorher = _zustand(wurzel)
    e = _je_alt(_lauf(wurzel, arbeit))
    assert not any("/TXT.rtf" in alt for alt in e)
    assert e["Ablage/Bank/Notiz.rtfd"]["neu"] == "02_Bank/Notiz.rtfd"
    assert e["Inbox/Kopie.rtfd"]["grund"] == "offen"
    journal = _ausgefuehrt(wurzel, arbeit)
    assert (wurzel / "02_Bank/Notiz.rtfd/TXT.rtf").read_bytes() == b"paket"
    assert um.pruefen(wurzel, arbeit)["fehlend"] == 0
    um.zurueck(journal, arbeit, melde=lambda _t: None)
    assert _zustand(wurzel) == vorher


def test_leere_dateien_nie_doppelt(ablage):
    wurzel, arbeit = ablage
    _schreibe(wurzel, "Ablage/Bank/Icon\r", b"")
    _schreibe(wurzel, "Inbox/Icon\r", b"")
    e = _je_alt(_lauf(wurzel, arbeit))
    assert e["Inbox/Icon\r"]["grund"] == "offen"
    assert e["Ablage/Bank/Icon\r"]["grund"] == "ordner"


def test_vorrang_ordner_mit_ziel_vor_offen(ablage):
    wurzel, arbeit = ablage
    _schreibe(wurzel, "Ablage/Lose/Brief.pdf", b"brief")
    _schreibe(wurzel, "Ablage/Bank/Unterordner/Ein-viel-laengerer-Brief.pdf", b"brief")
    e = _je_alt(_lauf(wurzel, arbeit))
    assert e["Ablage/Lose/Brief.pdf"]["grund"] == "doppelt"
    assert e["Ablage/Bank/Unterordner/Ein-viel-laengerer-Brief.pdf"]["grund"] == "ordner"


def test_zurueck_nur_neuestes_zuerst_und_alle(ablage):
    wurzel, arbeit = ablage
    vorher = _zustand(wurzel)
    v = _lauf(wurzel, arbeit)
    erstes = _ausgefuehrt(wurzel, arbeit, nur=str(v["zielordner"].index("05_Wohnen") + 1))
    zweites = _ausgefuehrt(wurzel, arbeit, nur=str(v["zielordner"].index("02_Bank") + 1))
    assert erstes != zweites
    with pytest.raises(um.Abbruch):
        um.zurueck(erstes, arbeit, melde=lambda _t: None)
    zahlen = um.zurueck(None, arbeit, alle=True, melde=lambda _t: None)
    assert zahlen["zurueck"] == 3
    assert _zustand(wurzel) == vorher
    assert um.main(["--arbeit", str(arbeit), "zurueck", "--alle"]) == 0


def test_oserror_je_datei_gezaehlt_und_pruefen_immer(ablage):
    wurzel, arbeit = ablage
    _lauf(wurzel, arbeit)
    datei = sorted(arbeit.glob("vorschlag-*.json"))[-1]
    aufrufe, meldungen = [], []

    def scheitert_einmal(quelle, ziel):
        aufrufe.append(1)
        if len(aufrufe) == 2:
            raise PermissionError(13, "verweigert")
        um.verschiebe_ohne_ueberschreiben(quelle, ziel)

    zahlen = um.ausfuehren(datei, arbeit, verschieben=scheitert_einmal, melde=meldungen.append)
    assert zahlen["verschoben"] == 5 and zahlen["fehler_13"] == 1
    assert any(m.startswith("Pruefen:") for m in meldungen)

    def bricht_ab(quelle, ziel):
        raise KeyboardInterrupt

    meldungen.clear()
    with pytest.raises(KeyboardInterrupt):
        um.ausfuehren(datei, arbeit, verschieben=bricht_ab, melde=meldungen.append)
    assert any(m.startswith("Pruefen:") for m in meldungen)


@pytest.mark.skipif(not hasattr(um.fcntl, "F_FULLFSYNC"), reason="nur macOS")
def test_journal_mit_fullfsync_und_ordner_fsync(tmp_path, monkeypatch):
    aufrufe, ordner_fsync = [], []
    echt_fcntl, echt_fsync = um.fcntl.fcntl, os.fsync
    monkeypatch.setattr(um.fcntl, "fcntl", lambda fd, cmd, *a: (aufrufe.append(cmd), echt_fcntl(fd, cmd, *a))[1])

    def fsync(fd):
        if os.path.isdir(f"/dev/fd/{fd}") or __import__("stat").S_ISDIR(os.fstat(fd).st_mode):
            ordner_fsync.append(fd)
        return echt_fsync(fd)

    monkeypatch.setattr(um.os, "fsync", fsync)
    j = um.Journal(tmp_path, "journal")
    j.schreibe({"art": "kopf"})
    j.schliesse()
    assert um.fcntl.F_FULLFSYNC in aufrufe
    assert ordner_fsync


def test_platzhalter_auch_ueber_sf_dataless():
    from types import SimpleNamespace
    assert um.ist_platzhalter(SimpleNamespace(st_size=10, st_blocks=8, st_flags=0x40000000))
    assert not um.ist_platzhalter(SimpleNamespace(st_size=10, st_blocks=8, st_flags=0))
    assert not um.ist_platzhalter(SimpleNamespace(st_size=0, st_blocks=0, st_flags=0))


def test_ersatzweg_link_statt_rename(tmp_path, monkeypatch):
    import errno
    monkeypatch.setattr(um, "_exklusiv_umbenennen", lambda q, z: errno.ENOTSUP)

    def kein_rename(*_a):
        raise AssertionError("os.rename darf nicht laufen")

    monkeypatch.setattr(um.os, "rename", kein_rename)
    a, b, c = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    a.write_bytes(b"a")
    b.write_bytes(b"b")
    with pytest.raises(FileExistsError):
        um.verschiebe_ohne_ueberschreiben(a, b)
    assert a.read_bytes() == b"a" and b.read_bytes() == b"b"
    um.verschiebe_ohne_ueberschreiben(a, c)
    assert c.read_bytes() == b"a" and not a.exists()

    def kein_link(*_a, **_k):
        raise PermissionError(1, "nein")

    monkeypatch.setattr(um.os, "link", kein_link)
    with pytest.raises(OSError):
        um.verschiebe_ohne_ueberschreiben(c, a)
    assert c.read_bytes() == b"a" and not a.exists()


def test_sicherung_in_der_cloud_abgewiesen(ablage, tmp_path, monkeypatch):
    wurzel, arbeit = ablage
    cloud = tmp_path / "CloudStorage"
    monkeypatch.setattr(um, "CLOUD_ORDNER", (cloud,))
    um.inventar(wurzel, arbeit)
    shutil.copytree(wurzel, cloud / "Anbieter" / "Sicherung")
    with pytest.raises(um.Abbruch):
        um.sicherung_pruefen(wurzel, cloud / "Anbieter" / "Sicherung", arbeit)


@pytest.mark.skipif(os.geteuid() == 0, reason="root liest alles")
def test_unlesbare_ordner_gezaehlt_und_sperren_ausfuehren(ablage):
    wurzel, arbeit = ablage
    gesperrt = wurzel / "Ablage" / "Gesperrt"
    _schreibe(wurzel, "Ablage/Gesperrt/x.pdf", b"x")
    os.chmod(gesperrt, 0)
    try:
        assert um.inventar(wurzel, arbeit)["unlesbar"] == 1
        shutil.copytree(wurzel, _sicherung(wurzel), ignore=shutil.ignore_patterns("Gesperrt"))
        with pytest.raises(um.Verweigert):
            um.sicherung_pruefen(wurzel, _sicherung(wurzel), arbeit)
        assert not (arbeit / "sicherung-marke.json").exists()
        datei, _, _ = um.vorschlag(wurzel, arbeit)
        with pytest.raises(um.Abbruch):
            um.ausfuehren(datei, arbeit, melde=lambda _t: None)
    finally:
        os.chmod(gesperrt, 0o700)


# --- Nie ueber nichts ------------------------------------------------------------------------------------------

def _stand_von(datei: Path) -> tuple[bytes, int]:
    return datei.read_bytes(), datei.stat().st_mtime_ns


@pytest.mark.skipif(os.geteuid() == 0, reason="root liest alles")
def test_inventar_unlesbare_wurzel_bricht_ab_und_laesst_das_alte(ablage, capsys):
    wurzel, arbeit = ablage
    um.inventar(wurzel, arbeit)
    vorher = _stand_von(arbeit / "inventar.json")
    os.chmod(wurzel, 0)
    try:
        assert um.main(["--arbeit", str(arbeit), "inventar", str(wurzel)]) == 1
    finally:
        os.chmod(wurzel, 0o700)
    assert _stand_von(arbeit / "inventar.json") == vorher
    aus = capsys.readouterr().out
    assert "dateien 0" in aus and "unlesbar 1" in aus and str(wurzel) not in aus


@pytest.mark.parametrize("inhalt", ["leer", "nur_leere_ordner", "nur_punktdateien"])
def test_inventar_ohne_dateien_schreibt_nichts(ablage, capsys, inhalt):
    wurzel, arbeit = ablage
    shutil.rmtree(wurzel)
    wurzel.mkdir()
    if inhalt == "nur_leere_ordner":
        (wurzel / "Ordner").mkdir()
    elif inhalt == "nur_punktdateien":
        _schreibe(wurzel, ".versteckt", b"x")
    assert um.main(["--arbeit", str(arbeit), "inventar", str(wurzel)]) == 1
    assert not (arbeit / "inventar.json").exists()
    assert "dateien 0" in capsys.readouterr().out


def _inventar_von_hand(wurzel: Path, arbeit: Path, dateien: list[dict], unlesbar: int) -> None:
    """Ein Inventar, wie es der Fehler hinterlassen hat."""
    arbeit.mkdir(parents=True, exist_ok=True)
    (arbeit / "inventar.json").write_text(json.dumps({
        "schema": um.SCHEMA_INVENTAR, "wurzel": os.path.realpath(wurzel), "erstellt": "2026-01-01T00:00:00",
        "verknuepfungen": 0, "platzhalter": 0, "unlesbar": unlesbar, "dateien": dateien}), encoding="ascii")


UNLESBARE_DATEI = {"pfad": "x.pdf", "groesse": 1, "mtime": 0, "sha256": None, "unlesbar": True}


@pytest.mark.parametrize(("dateien", "unlesbar", "meldung"), [
    ([], 0, ("inhalte 0", "unlesbare_ordner 0")),
    ([], 1, ("inhalte 0", "unlesbare_ordner 1")),
    ([UNLESBARE_DATEI], 1, ("inhalte 0", "unlesbare_ordner 0")),
    ([{"pfad": "a.pdf", "groesse": 1, "mtime": 0, "sha256": "0" * 64}, UNLESBARE_DATEI], 3,
     ("inhalte 1", "unlesbare_ordner 2")),
])
def test_keine_marke_ueber_nichts(ablage, capsys, dateien, unlesbar, meldung):
    wurzel, arbeit = ablage
    sicherung = _sicherung(wurzel)
    sicherung.mkdir()
    _inventar_von_hand(wurzel, arbeit, dateien, unlesbar)
    aufruf = ["--arbeit", str(arbeit), "sicherung-pruefen", str(wurzel), str(sicherung)]
    assert um.main(aufruf) == 1
    assert not (arbeit / "sicherung-marke.json").exists()
    aus = capsys.readouterr().out
    assert all(m in aus for m in meldung) and "gueltig" not in aus
    # eine vorhandene Marke wird auch nicht angefasst
    (arbeit / "sicherung-marke.json").write_text("alt", encoding="ascii")
    vorher = _stand_von(arbeit / "sicherung-marke.json")
    assert um.main(aufruf) == 1 and _stand_von(arbeit / "sicherung-marke.json") == vorher


# --- Plan 03-02a: Freigabe (R1), Bindung (RD-04), Umfang (RD-12) -----------------------------------------------

def test_nicht_freigegebene_wurzel_abgewiesen(tmp_path):
    fremd, arbeit = tmp_path / "fremd", tmp_path / "arbeit-fremd"
    _schreibe(fremd, "Ablage/Bank/a.pdf", b"a")
    vorher = _zustand(tmp_path)
    for befehl in (["inventar", str(fremd)], ["vorschlag", str(fremd)], ["pruefen", str(fremd)],
                   ["sicherung-pruefen", str(fremd), str(tmp_path / "wurzel")]):
        assert um.main(["--arbeit", str(arbeit), *befehl]) == 2, befehl
    assert _zustand(tmp_path) == vorher and not arbeit.exists()


def test_wurzel_aus_vorschlag_und_journal_muss_freigegeben_sein(ablage, tmp_path, monkeypatch):
    import ablage_freigabe as af

    wurzel, arbeit = ablage
    _lauf(wurzel, arbeit)
    datei = sorted(arbeit.glob("vorschlag-*.json"))[-1]
    journal = _ausgefuehrt(wurzel, arbeit)
    andere = tmp_path / "andere.yaml"
    andere.write_text(f"freigegeben:\n  - {json.dumps(str(tmp_path / 'sonstwo'))}\n", encoding="utf-8")
    andere.chmod(0o600)
    monkeypatch.setattr(af, "FREIGABE", andere)
    vorher = _zustand(wurzel)
    assert um.main(["--arbeit", str(arbeit), "zurueck", journal.name]) == 2
    assert um.main(["--arbeit", str(arbeit), "zurueck", "--alle"]) == 2
    assert um.main(["--arbeit", str(arbeit), "ausfuehren", datei.name]) == 2
    assert _zustand(wurzel) == vorher


def test_umzugsbereich_an_eine_wurzel_gebunden(ablage, tmp_path):
    wurzel, arbeit = ablage
    zweite = tmp_path / "wurzel" / "Ablage"            # freigegeben (unter der Wurzel), aber eine andere
    assert um.main(["--arbeit", str(arbeit), "inventar", str(wurzel)]) == 0
    bindung = json.loads((arbeit / "wurzel.json").read_text(encoding="ascii"))
    assert bindung["wurzel"] == os.path.realpath(wurzel)
    assert um.main(["--arbeit", str(arbeit), "inventar", str(zweite)]) == 2
    assert um.main(["--arbeit", str(arbeit), "pruefen", str(wurzel)]) == 0


def test_bindung_folgt_einem_vorhandenen_inventar(ablage, tmp_path):
    wurzel, arbeit = ablage
    um.inventar(wurzel, arbeit)                          # alter Stand ohne wurzel.json
    assert not (arbeit / "wurzel.json").exists()
    assert um.main(["--arbeit", str(arbeit), "vorschlag", str(wurzel / "Ablage")]) == 2
    assert json.loads((arbeit / "wurzel.json").read_text(encoding="ascii"))["wurzel"] == os.path.realpath(wurzel)


def test_platzhalter_ausserhalb_des_umfangs_sperren_nicht(ablage, monkeypatch):
    import ablage_freigabe as af

    wurzel, arbeit = ablage
    _schreibe(wurzel, "Inbox/Nur-online.pdf", PLATZHALTER)
    _platzhalter_simulieren(monkeypatch)
    um.inventar(wurzel, arbeit)
    shutil.copytree(wurzel, _sicherung(wurzel))
    with pytest.raises(um.Abbruch):                      # ganze Wurzel: der Platzhalter fehlt in der Sicherung
        um.sicherung_pruefen(wurzel, _sicherung(wurzel), arbeit)
    umfang = af.Umfang.aus(["Ablage", "02_Bank"])
    assert um.sicherung_pruefen(wurzel, _sicherung(wurzel), arbeit, umfang)["fehlend"] == 0
    marke = json.loads((arbeit / "sicherung-marke.json").read_text(encoding="ascii"))
    assert marke["umfang"] == ["02_Bank", "Ablage"] and marke["gueltig"] is True
    datei, _, _ = um.vorschlag(wurzel, arbeit)
    with pytest.raises(um.Abbruch):                      # ohne --nur gilt die ganze Wurzel
        um.ausfuehren(datei, arbeit, melde=lambda _t: None)
    zahlen = um.ausfuehren(datei, arbeit, nur="1", melde=lambda _t: None)
    assert zahlen["verschoben"] == 2 and (wurzel / "02_Bank/Kontoauszug-Januar.pdf").exists()
    assert (wurzel / "Inbox/Nur-online.pdf").exists()


def test_platzhalter_im_umfang_sperren(ablage, monkeypatch):
    import ablage_freigabe as af

    wurzel, arbeit = ablage
    _schreibe(wurzel, "Ablage/Varia/Nur-online.pdf", PLATZHALTER)
    _platzhalter_simulieren(monkeypatch)
    um.inventar(wurzel, arbeit)
    shutil.copytree(wurzel, _sicherung(wurzel))
    with pytest.raises(um.Abbruch):
        um.sicherung_pruefen(wurzel, _sicherung(wurzel), arbeit, af.Umfang.aus(["Ablage", "02_Bank"]))
    datei, _, _ = um.vorschlag(wurzel, arbeit)
    vorher = _zustand(wurzel)
    with pytest.raises(um.Abbruch):
        um.ausfuehren(datei, arbeit, nur="1", melde=lambda _t: None)
    assert _zustand(wurzel) == vorher


def test_marke_deckt_nur_ihren_umfang(ablage):
    import ablage_freigabe as af

    wurzel, arbeit = ablage
    um.inventar(wurzel, arbeit)
    shutil.copytree(wurzel, _sicherung(wurzel))
    um.sicherung_pruefen(wurzel, _sicherung(wurzel), arbeit, af.Umfang.aus(["Inbox"]))
    datei, _, _ = um.vorschlag(wurzel, arbeit)
    vorher = _zustand(wurzel)
    with pytest.raises(um.Abbruch):
        um.ausfuehren(datei, arbeit, nur="1", melde=lambda _t: None)
    assert _zustand(wurzel) == vorher
    um.pruefe_marke(arbeit, wurzel, af.Umfang.aus(["Inbox"]))
    um.sicherung_pruefen(wurzel, _sicherung(wurzel), arbeit)
    marke = json.loads((arbeit / "sicherung-marke.json").read_text(encoding="ascii"))
    assert marke["umfang"] == []
    um.pruefe_marke(arbeit, wurzel, af.Umfang.aus(["Inbox"]))      # ganze Wurzel deckt alles
    assert um.ausfuehren(datei, arbeit, nur="1", melde=lambda _t: None)["verschoben"] == 2


def test_sicherung_pruefen_mit_umfang_ueber_die_cli(ablage, capsys):
    wurzel, arbeit = ablage
    a = ["--arbeit", str(arbeit)]
    assert um.main([*a, "inventar", str(wurzel)]) == 0
    shutil.copytree(wurzel, _sicherung(wurzel))
    assert um.main([*a, "sicherung-pruefen", str(wurzel), str(_sicherung(wurzel)), "--umfang", "Inbox"]) == 0
    marke = json.loads((arbeit / "sicherung-marke.json").read_text(encoding="ascii"))
    assert marke["umfang"] == ["Inbox"]
    assert "Inbox" not in capsys.readouterr().out


# --- Plan 03-02b: Ereignisse, Journal-Import, Abgleich offener Absichten ------------------------------------------

ALTE_SCHLUESSEL = {"art", "zeit", "grund", "alt", "neu", "sha256", "groesse", "paket"}
ABSTURZ = """
import os, sys
from pathlib import Path
sys.path.insert(0, {projekt!r})
import ablage_freigabe as af
import ablage_umzug as um
af.FREIGABE = Path(sys.argv[3])
art = sys.argv[4]

def verschieben(quelle, ziel):
    if art == "nach_rename":
        um.verschiebe_ohne_ueberschreiben(quelle, ziel)
    os._exit(9)

um.ausfuehren(Path(sys.argv[1]), Path(sys.argv[2]), verschieben=verschieben, melde=lambda _t: None)
"""


def _bereich(wurzel: Path, arbeit: Path) -> Path:
    import ablage_freigabe as af

    return arbeit.parent / "ablage" / af.wurzel_id(os.path.realpath(wurzel))


def _ereignisse(wurzel: Path, arbeit: Path, art: str | None = None) -> list[dict]:
    import ablage_ereignisse as ae

    liste = ae.lies(_bereich(wurzel, arbeit))[0]
    return [e for e in liste if art is None or e["art"] == art]


def _main(arbeit: Path, *befehl: str) -> int:
    return um.main(["--arbeit", str(arbeit), *befehl])


def _bereit(wurzel: Path, arbeit: Path) -> Path:
    """Inventar (mit Nachtragen), Vollsicherung mit Marke, Vorschlag; gibt die Vorschlagsdatei zurueck."""
    assert _main(arbeit, "inventar", str(wurzel)) == 0
    shutil.copytree(wurzel, _sicherung(wurzel))
    assert _main(arbeit, "sicherung-pruefen", str(wurzel), str(_sicherung(wurzel))) == 0
    assert _main(arbeit, "vorschlag", str(wurzel)) == 0
    return sorted(arbeit.glob("vorschlag-*.json"))[-1]


def test_inventar_traegt_ino_und_erstellt_ns(ablage):
    wurzel, arbeit = ablage
    um.inventar(wurzel, arbeit)
    inv = json.loads((arbeit / "inventar.json").read_text(encoding="ascii"))
    assert isinstance(inv["erstellt_ns"], int)
    for d in inv["dateien"]:
        assert d["ino"] == os.lstat(wurzel / d["pfad"]).st_ino


def test_zusatzfelder_in_der_verschiebezeile(ablage):
    wurzel, arbeit = ablage
    _lauf(wurzel, arbeit)
    journal = _ausgefuehrt(wurzel, arbeit)
    zeilen = [json.loads(z) for z in journal.read_text(encoding="ascii").splitlines()]
    schritte = [z for z in zeilen if z["art"] == "verschiebe"]
    assert {frozenset(z) for z in schritte if z["grund"] == "ordner"} == {frozenset(ALTE_SCHLUESSEL)}
    assert all(set(z) == ALTE_SCHLUESSEL | {"behalten"} for z in schritte if z["grund"] in ("doppelt", "original"))
    # Feste Schluessel werden von Zusatzfeldern nie ueberschrieben.
    j = um.Journal(arbeit, "journal")
    _schreibe(wurzel, "Inbox/Zusatz.pdf", b"zusatz")
    sha = um.inhalt_sha(wurzel / "Inbox/Zusatz.pdf", False)
    assert um._bewege(wurzel, "Inbox/Zusatz.pdf", "Inbox/Zusatz-2.pdf", sha, j, um.verschiebe_ohne_ueberschreiben,
                      grund="test", zusatz={"herkunft": "werkzeug", "alt": "falsch", "neu": "falsch"}) == "verschoben"
    j.schliesse()
    zeile = [json.loads(z) for z in j.pfad.read_text(encoding="ascii").splitlines() if '"verschiebe"' in z][-1]
    assert (zeile["alt"], zeile["neu"], zeile["herkunft"]) == ("Inbox/Zusatz.pdf", "Inbox/Zusatz-2.pdf", "werkzeug")


def test_ausfuehren_und_zurueck_als_ereignisse(ablage, capsys):
    import ablage_benennen as ab

    wurzel, arbeit = ablage
    vorschlag = _bereit(wurzel, arbeit)
    assert _main(arbeit, "ausfuehren", vorschlag.name) == 0
    orte = _ereignisse(wurzel, arbeit, "exemplar_ort")
    v = json.loads(vorschlag.read_text(encoding="ascii"))
    bewegt = [x for x in v["eintraege"] if x["neu"]]
    assert sorted((e["daten"]["alt"], e["daten"]["neu"]) for e in orte) == sorted((x["alt"], x["neu"]) for x in bewegt)
    assert {e["daten"]["wie"] for e in orte} == {"werkzeug"}
    neu = {e["daten"]["pfad"]: e["daten"]["exemplar"] for e in _ereignisse(wurzel, arbeit, "exemplar_neu")}
    beziehungen = _ereignisse(wurzel, arbeit, "beziehung")
    erwartet = sorted((x["grund"], neu[x["alt"]], neu[x["behalten"]]) for x in bewegt if x["grund"] in
                      ("doppelt", "original"))
    assert erwartet and sorted((b["daten"]["art"], b["daten"]["alt"]["exemplar"], b["daten"]["neu"]["exemplar"])
                               for b in beziehungen) == erwartet
    # Ein neues Inventar sieht die Bewegungen des Werkzeugs nicht als Aenderung von aussen.
    assert _main(arbeit, "inventar", str(wurzel)) == 0
    assert not [e for e in _ereignisse(wurzel, arbeit, "exemplar_ort") if e["daten"]["wie"] == "extern"]
    assert not _ereignisse(wurzel, arbeit, "exemplar_fehlt") and len(_ereignisse(wurzel, arbeit, "exemplar_neu")) == 9
    capsys.readouterr()
    assert ab.main(["--arbeit", str(arbeit.parent / "ablage"), "--umzug", str(arbeit), "stand", str(wurzel)]) == 0
    assert "Ordner 1: exemplare=2 " in capsys.readouterr().out          # 02_Bank
    journal = sorted(arbeit.glob("journal-*.jsonl"))[-1]
    assert _main(arbeit, "zurueck", journal.name) == 0
    zurueck = [e for e in _ereignisse(wurzel, arbeit, "exemplar_ort") if e["daten"]["wie"] == "zurueck"]
    assert sorted((e["daten"]["neu"], e["daten"]["alt"]) for e in zurueck) == sorted(
        (x["alt"], x["neu"]) for x in bewegt)
    anzahl = len(_ereignisse(wurzel, arbeit))
    import ablage_ereignisse as ae
    ae.nachtragen(_bereich(wurzel, arbeit), arbeit)                 # doppelter Import: nichts Neues ausser Lauf
    assert len(_ereignisse(wurzel, arbeit)) == anzahl + 2


def _absturz(tmp_path: Path, vorschlag: Path, arbeit: Path, art: str) -> None:
    import ablage_freigabe as af
    import subprocess
    import sys

    skript = tmp_path / "absturz.py"
    skript.write_text(ABSTURZ.format(projekt=str(Path(__file__).resolve().parent.parent)))
    lauf = subprocess.run([sys.executable, str(skript), str(vorschlag), str(arbeit), str(af.FREIGABE), art],
                          capture_output=True, timeout=120, check=False)
    assert lauf.returncode == 9, lauf.stderr[-2000:]


def test_absturz_nach_rename_vor_erledigt_gilt_als_ausgefuehrt(ablage, tmp_path):
    wurzel, arbeit = ablage
    vorschlag = _bereit(wurzel, arbeit)
    _absturz(tmp_path, vorschlag, arbeit, "nach_rename")
    (journal,) = arbeit.glob("journal-*.jsonl")
    zeilen = [json.loads(z) for z in journal.read_text(encoding="ascii").splitlines()]
    (offen,) = [z for z in zeilen if z["art"] == "verschiebe"]
    assert not [z for z in zeilen if z["art"] in ("erledigt", "nicht_verschoben")]
    assert _main(arbeit, "inventar", str(wurzel)) == 0
    (absicht,) = _ereignisse(wurzel, arbeit, "absicht")
    assert absicht["daten"]["ergebnis"] == "ausgefuehrt" and absicht["daten"]["journal"] == journal.name
    (ort,) = _ereignisse(wurzel, arbeit, "exemplar_ort")
    assert (ort["daten"]["wie"], ort["daten"]["alt"], ort["daten"]["neu"]) == ("abgleich", offen["alt"], offen["neu"])
    assert not [e for e in _ereignisse(wurzel, arbeit, "name") if e["daten"]["herkunft"] == "nutzer"]
    assert not _ereignisse(wurzel, arbeit, "exemplar_fehlt")
    assert journal.read_text(encoding="ascii").count("\n") == len(zeilen)      # Journal unangetastet


def test_absicht_ohne_rename_gilt_als_nicht_ausgefuehrt(ablage, tmp_path):
    wurzel, arbeit = ablage
    vorschlag = _bereit(wurzel, arbeit)
    vorher = _zustand(wurzel)
    _absturz(tmp_path, vorschlag, arbeit, "vor_rename")
    assert _main(arbeit, "inventar", str(wurzel)) == 0
    (absicht,) = _ereignisse(wurzel, arbeit, "absicht")
    assert absicht["daten"]["ergebnis"] == "nicht_ausgefuehrt"
    assert not _ereignisse(wurzel, arbeit, "exemplar_ort")
    assert _zustand(wurzel)[0] == vorher[0]


def test_konflikt_wird_bei_jedem_abgleich_neu_geprueft(ablage, tmp_path):
    import ablage_register as ar

    wurzel, arbeit = ablage
    vorschlag = _bereit(wurzel, arbeit)
    _absturz(tmp_path, vorschlag, arbeit, "nach_rename")
    (journal,) = arbeit.glob("journal-*.jsonl")
    (offen,) = [json.loads(z) for z in journal.read_text(encoding="ascii").splitlines() if '"verschiebe"' in z]
    shutil.copy2(wurzel / offen["neu"], wurzel / offen["alt"])              # Quelle und Ziel beide da
    assert _main(arbeit, "pruefen", str(wurzel)) == 0
    assert _main(arbeit, "inventar", str(wurzel)) == 0
    assert [e["daten"]["ergebnis"] for e in _ereignisse(wurzel, arbeit, "absicht")] == ["konflikt"]
    conn = ar.oeffne(ar.register_fuer(_bereich(wurzel, arbeit)))
    (betroffen,) = [x for x in ar.aktuelle_exemplare(conn) if x["konflikt"]]
    conn.close()
    assert betroffen["pfad"] == offen["alt"]
    assert _main(arbeit, "inventar", str(wurzel)) == 0                         # unveraendert: kein neues Ereignis
    assert len(_ereignisse(wurzel, arbeit, "absicht")) == 1
    (wurzel / offen["alt"]).unlink()
    assert _main(arbeit, "inventar", str(wurzel)) == 0
    assert [e["daten"]["ergebnis"] for e in _ereignisse(wurzel, arbeit, "absicht")] == ["konflikt", "ausgefuehrt"]
    conn = ar.oeffne(ar.register_fuer(_bereich(wurzel, arbeit)))
    assert not [x for x in ar.aktuelle_exemplare(conn) if x["konflikt"]]
    conn.close()


def test_register_nicht_beschreibbar_haelt_keine_bewegung_an(ablage, monkeypatch, capsys):
    import ablage_ereignisse as ae
    import ablage_register as ar

    wurzel, arbeit = ablage
    vorschlag = _bereit(wurzel, arbeit)

    def kaputt(*_a, **_k):
        raise OSError(30, "nur lesbar")

    monkeypatch.setattr(ar, "aktualisiere", kaputt)
    capsys.readouterr()
    assert _main(arbeit, "ausfuehren", vorschlag.name) == 4
    aus = capsys.readouterr().out
    assert "Register: nicht nachgetragen" in aus and "Traceback" not in aus
    assert (wurzel / "02_Bank/Kontoauszug-Januar.pdf").exists()
    (journal,) = arbeit.glob("journal-*.jsonl")
    zeilen = journal.read_text(encoding="ascii")
    assert zeilen.count('"verschiebe"') == zeilen.count('"erledigt"') > 0
    monkeypatch.undo()
    ae.nachtragen(_bereich(wurzel, arbeit), arbeit)
    conn = ar.oeffne(ar.register_fuer(_bereich(wurzel, arbeit)))
    assert conn.execute("SELECT COUNT(*) FROM ereignis").fetchone()[0] == len(_ereignisse(wurzel, arbeit))
    conn.close()


def test_neu_aufbauen_ueber_die_ganze_folge(ablage, tmp_path):
    import ablage_register as ar

    wurzel, arbeit = ablage
    vorschlag = _bereit(wurzel, arbeit)
    _absturz(tmp_path, vorschlag, arbeit, "nach_rename")
    assert _main(arbeit, "inventar", str(wurzel)) == 0
    shutil.rmtree(_sicherung(wurzel))
    shutil.copytree(wurzel, _sicherung(wurzel))
    assert _main(arbeit, "sicherung-pruefen", str(wurzel), str(_sicherung(wurzel))) == 0
    assert _main(arbeit, "vorschlag", str(wurzel)) == 0
    neuester = max(arbeit.glob("vorschlag-*.json"), key=lambda p: p.stat().st_mtime_ns)
    assert _main(arbeit, "ausfuehren", neuester.name) == 0
    journal = max(arbeit.glob("journal-*.jsonl"), key=lambda p: p.stat().st_mtime_ns)
    assert _main(arbeit, "zurueck", journal.name) == 0
    (wurzel / "Inbox/Neu.pdf").rename(wurzel / "Inbox/Neu-Brief-20240101.pdf")
    assert _main(arbeit, "inventar", str(wurzel)) == 0
    arten = {e["art"] for e in _ereignisse(wurzel, arbeit)}
    assert {"absicht", "exemplar_ort", "name", "beziehung", "inventarstand"} <= arten
    assert [e["daten"]["herkunft"] for e in _ereignisse(wurzel, arbeit, "name")
            if e["daten"]["herkunft"] == "nutzer"] == ["nutzer"]
    bereich = _bereich(wurzel, arbeit)
    conn = ar.oeffne(ar.register_fuer(bereich))
    laufend = ar.historie(conn)
    conn.close()
    ar.neu_aufbauen(bereich)
    conn = ar.oeffne(ar.register_fuer(bereich))
    assert ar.historie(conn) == laufend
    conn.close()
