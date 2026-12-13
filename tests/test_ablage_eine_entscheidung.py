"""Ein Entscheidungsweg (Plan 03-05g, Task 1; 03-SOLL 5.1): was `einordnen` konnte, kann `vorschlag`/`benennen`.

Die Absichten aus der entfallenen Testdatei des Einordnens (03-02e), die weiter gelten (Tabelle «Tests
ändern/entfernen», B03), laufen hier gegen `ablage_benennen.vorschlag` und `ablage_entscheidung.entscheide_alle`. Nur
erfundene Ordner und Dateien in tmp; das Geheimwort steht in Ordner-, Datei- und Absendernamen und darf am Bildschirm
nie erscheinen. Kein Modell: die Dokumente sind schon benannt (Felder als Ereignis, Name bestätigt), der Themenordner
kommt aus der Regel.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest

import ablage_anwenden as aa
import ablage_benennen as ab
import ablage_entscheidung as en
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_umzug as um
import lokal_aufbereiten as auf
import lokal_probe as lp
from tests.test_ablage_anwenden import GEHEIM, Ort, _schreibe, umbenennen

PROJEKT = Path(__file__).resolve().parent.parent
HEUTE = datetime.date(2026, 11, 26)
BANK = f"02_Bank-{GEHEIM}"
WOHNEN = f"05_Wohnen-{GEHEIM}"
UNKLAR = "98_Unklar"
ABSENDER = f"Talblick {GEHEIM} AG"
ORDNER_A = "Talblick-Geheimname-Xylophon-AG"             # gesaeuberter Absender (wie im Dateinamen)
RECHNUNG = {"absender": ABSENDER, "was_ist_es": "Rechnung", "titel": "Strom", "datum": "20240205",
            "zeitraum": "2024-01", "gruppe": "korrespondenz", "person": ""}
MAHNUNG = {**RECHNUNG, "was_ist_es": "Mahnung", "titel": "", "zeitraum": ""}
ORTE = ("99_Archiv", "01_Steuern", UNKLAR)


@pytest.fixture
def ort(tmp_path, monkeypatch):
    o = Ort(tmp_path)
    o.wurzel.mkdir(parents=True)
    liste = tmp_path / "freigabe.yaml"
    liste.write_text(f"freigegeben:\n  - {json.dumps(str(o.wurzel))}\n", encoding="utf-8")
    liste.chmod(0o600)
    monkeypatch.setattr(af, "FREIGABE", liste)
    monkeypatch.setattr(auf, "ARBEIT_ABLAGE", o.basis)
    monkeypatch.setattr(um, "ARBEIT", o.umzug)
    monkeypatch.setattr(ab, "heute", lambda: HEUTE)
    o.modell = []                                           # jeder Modellaufruf wird hier vermerkt

    def kein_modell(*_a, **_k):
        o.modell.append(1)
        return None

    monkeypatch.setattr(lp, "frage", kein_modell)
    return o


def _zuordnung(ort: Ort, text: str) -> None:
    ort.umzug.mkdir(parents=True, exist_ok=True)
    (ort.umzug / "zuordnung.yaml").write_text(text, encoding="utf-8")


def _regel(ziel: str = BANK, struktur: str = "") -> str:
    return f"{struktur}regeln:\n  - {{absender: {ABSENDER}, art: '*', ordner: '{ziel}'}}\n"


def _benannt(ort: Ort, eintraege: list[tuple[str, dict]]) -> list[str]:
    """Erfundene, vom Werkzeug benannte Dokumente (Umbenennung ueber `anwenden`), dazu das Ereignis `felder` und der
    bestaetigte Name (gruenes Etikett): kein Modell, der Name bleibt."""
    scans = {rel: f"{rel.rpartition('/')[0]}/scan_{i:04d}.pdf".lstrip("/") for i, (rel, _f) in enumerate(eintraege)}
    for rel, _felder in eintraege:
        _schreibe(ort.wurzel, scans[rel], f"%PDF erfunden {rel} {os.urandom(6).hex()}".encode())
    sicht = ort.sicht()
    datei = ort.vorschlag([umbenennen(sicht, scans[rel], rel) for rel, _f in eintraege], "benennen")
    assert aa.exitcode(aa.anwenden(datei, ort.basis, ort.umzug, ort.sichere(), melde=lambda _t: None)) == 0
    sicht = ort.sicht()
    with ae.Schreiber(ort.bereich, ort.bereich.name, "vorschlag") as s:
        for rel, felder in eintraege:
            x = sicht.an(rel)
            dokument = sicht.dokument(x["exemplar"])
            s.schreibe("felder", {"dokument": dokument, "exemplar": x["exemplar"], "sha256": x["sha256"],
                                  "felder": dict(felder), "quelle": "modell", "name": rel.rpartition("/")[2]})
            s.schreibe("bestaetigung", {"dokument": dokument, "feld": "name", "wert": rel.rpartition("/")[2],
                                        "wie": "etikett", "korrektur": False, "ereignis": None})
    return [rel for rel, _f in eintraege]


def _rechnungen(n: int, ordner: str, felder: dict = RECHNUNG, start: int = 1) -> list[tuple[str, dict]]:
    return [(f"{ordner}/Talblick-{felder['was_ist_es']}-{i:04d}.pdf", felder) for i in range(start, start + n)]


def _baum(wurzel: Path) -> dict[str, bytes | None]:
    baum: dict[str, bytes | None] = {}
    for ordner, unter, namen in os.walk(wurzel):
        for u in unter:
            baum[os.path.relpath(Path(ordner) / u, wurzel)] = None
        for n in namen:
            baum[os.path.relpath(Path(ordner) / n, wurzel)] = (Path(ordner) / n).read_bytes()
    return baum


def _letzter(ort: Ort) -> dict | None:
    ordner = ort.bereich / aa.VORSCHLAEGE
    dateien = sorted(ordner.glob("vorschlag-*.json"), key=lambda p: p.stat().st_mtime_ns) if ordner.is_dir() else []
    return aa.lade_vorschlag(dateien[-1]) if dateien else None


def _ziele(v: dict) -> dict[str, str]:
    return {g["schritte"][0]["alt"]: g["schritte"][0]["neu"] for g in v["gruppen"]}


def _journale(ort: Ort) -> set[str]:
    return {p.name for p in ort.umzug.glob("journal-*.jsonl")}


def _nur_zahlen(text: str) -> None:
    for verboten in (GEHEIM, "Talblick", "Rechnung", "Mahnung", "alt-2019", "Diverses"):
        assert verboten not in text, verboten


# --- Tracer -------------------------------------------------------------------------------------------------------

def test_ad_hoc_ordner_in_absenderordner(ort, capsys):
    _zuordnung(ort, _regel())
    alt = _benannt(ort, [(f"{BANK}/alt-2019/Talblick-Rechnung-Januar-2024.pdf", RECHNUNG),
                         (f"{BANK}/alt-2019/Talblick-Rechnung-Februar-2024.pdf", {**RECHNUNG, "zeitraum": "2024-02"}),
                         (f"{BANK}/Diverses/Talblick-Rechnung-Maerz-2024.pdf", {**RECHNUNG, "zeitraum": "2024-03"})])
    _schreibe(ort.wurzel, f"{WOHNEN}/Miete.pdf", b"%PDF miete unbenannt")
    vorher = _baum(ort.wurzel)
    capsys.readouterr()
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", BANK) == 0
    assert _baum(ort.wurzel) == vorher and ort.modell == []
    v = _letzter(ort)
    soll = {a: f"{BANK}/{ORDNER_A}/{a.rpartition('/')[2]}" for a in alt}
    assert _ziele(v) == soll                                                   # gleicher Name, im Absenderordner
    assert {g["schritte"][0]["zusatz"]["grund_ort"] for g in v["gruppen"]} == {"regel"}
    _nur_zahlen(capsys.readouterr().out)

    journale = _journale(ort)
    assert ort.main("anwenden", str(sorted((ort.bereich / aa.VORSCHLAEGE).glob("vorschlag-*.json"))[-1]),
                    "--sicherung", str(ort.sichere())) == 0
    for a, n in soll.items():
        assert (ort.wurzel / n).read_bytes() == vorher[a] and not (ort.wurzel / a).exists()
    (journal,) = _journale(ort) - journale
    _nur_zahlen(capsys.readouterr().out)
    # 03-05m Task 2 (SOLL 13, E-16 ueberholt): die geleerten Ordner werden entfernt, der Rueckweg legt sie an
    import ablage_durchlauf as adl

    zahlen = adl.aufraeumen_ordner(ort.wurzel, ort.basis, ort.umzug, [f"{BANK}/alt-2019", f"{BANK}/Diverses"])
    assert zahlen["entfernt"] == 2 and zahlen["bleibt"] == 0
    assert not (ort.wurzel / BANK / "alt-2019").exists() and not (ort.wurzel / BANK / "Diverses").exists()
    assert ort.main("zurueck", journal) == 0
    assert {k: w for k, w in _baum(ort.wurzel).items() if w is not None} == \
        {k: w for k, w in vorher.items() if w is not None}
    assert (ort.wurzel / BANK / "alt-2019").is_dir() and (ort.wurzel / BANK / "Diverses").is_dir()


def test_einordnen_gibt_es_nicht_mehr(ort, capsys):
    modul = "ablage_" "einordnen"                 # zusammengesetzt: `git grep` findet den Namen nirgends mehr
    assert not (PROJEKT / f"{modul}.py").exists()
    lauf = subprocess.run([sys.executable, "-c", f"import {modul}"], cwd=PROJEKT, capture_output=True,
                          check=False)
    assert lauf.returncode != 0
    with pytest.raises(SystemExit) as fehler:
        ab.main(["einordnen", "--help"])
    assert fehler.value.code == 2
    capsys.readouterr()


def test_vorschlagsdateien_nur_in_anwenden():
    """Kein Leser rekonstruiert Felder aus Vorschlagsdateien (I-3): `lade_vorschlag(` nur in ablage_anwenden.py und
    in der Prüfoberfläche (sie zeigt den eigenen Vorschlag an, Felder kommen dort aus dem Ereignis)."""
    treffer = set()
    for datei in PROJEKT.glob("ablage_*.py"):
        code = "\n".join(z for z in datei.read_text(encoding="utf-8").splitlines() if not z.lstrip().startswith("#"))
        if "lade_vorschlag(" in code:
            treffer.add(datei.name)
    assert treffer <= {"ablage_anwenden.py", "ablage_pruefen_ui.py"}
    assert "ablage_anwenden.py" in treffer


def test_lernen_zeigt_ordnerregeln_neu(ort, capsys):
    _zuordnung(ort, _regel() + f"  - {{absender: Seeblick {GEHEIM} AG, art: Police, ordner: {WOHNEN}}}\n")
    _benannt(ort, [*_rechnungen(2, f"{BANK}/alt"), *_rechnungen(2, f"{BANK}/m", MAHNUNG, start=3)])
    capsys.readouterr()
    assert ort.main("lernen", str(ort.wurzel)) == 0
    aus = capsys.readouterr().out
    zeile = next(z for z in aus.splitlines() if z.startswith("Ordnerregeln:"))
    assert re.fullmatch(r"Ordnerregeln: regel=2 korrektur=\d+ bestaetigt=\d+ bestand=2", zeile), zeile
    _nur_zahlen(aus)


# --- Uebernommene Absichten -----------------------------------------------------------------------------------------

def test_umfang_zielordner_ohne_quelle(ort, capsys):
    """Der Zielordner liegt ausserhalb von `--ordner`: Umfang mit Zielordner, fehlende Sicherung dort → Halt."""
    _zuordnung(ort, _regel())
    (alt,) = _benannt(ort, _rechnungen(1, WOHNEN))
    _schreibe(ort.wurzel, f"{BANK}/Fremd.pdf", b"%PDF fremd ohne Felder")
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", WOHNEN) == 0
    v = _letzter(ort)
    assert v["umfang"] == sorted([BANK, WOHNEN])
    datei = sorted((ort.bereich / aa.VORSCHLAEGE).glob("vorschlag-*.json"))[-1]
    sicherung = ort.sichere()
    shutil.rmtree(sicherung / BANK)
    vorher = _baum(ort.wurzel)
    assert ort.main("anwenden", str(datei), "--sicherung", str(sicherung)) == 2
    assert _baum(ort.wurzel) == vorher
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere())) == 0
    assert (ort.wurzel / BANK / ORDNER_A / alt.rpartition("/")[2]).is_file()
    _nur_zahlen(capsys.readouterr().out)


def test_umfang_neuer_unklar_ordner(ort):
    """Nacharbeit legt `98_Unklar/<grund>/` neu an (im Umfang); `zurueck` nimmt den Ordner wieder weg."""
    _zuordnung(ort, f"regeln:\n  - {{absender: {ABSENDER}, art: '*', ordner: {BANK}}}\n"
                    f"  - {{absender: {ABSENDER}, art: Rechnung, ordner: {WOHNEN}}}\n")    # Widerspruch
    (alt,) = _benannt(ort, _rechnungen(1, f"{WOHNEN}/a"))
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", WOHNEN) == 0
    v = _letzter(ort)
    assert v["umfang"] == sorted([UNKLAR, WOHNEN]) and not (ort.wurzel / UNKLAR).exists()
    ziel = f"{UNKLAR}/widerspruch/{alt.rpartition('/')[2]}"
    assert _ziele(v) == {alt: ziel}
    vorher = _baum(ort.wurzel)
    journale = _journale(ort)
    datei = sorted((ort.bereich / aa.VORSCHLAEGE).glob("vorschlag-*.json"))[-1]
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere())) == 0
    assert (ort.wurzel / ziel).is_file()
    (journal,) = _journale(ort) - journale
    assert ort.main("zurueck", journal) == 0
    assert _baum(ort.wurzel) == vorher and not (ort.wurzel / UNKLAR).exists()


@pytest.mark.parametrize("form", ["gross", "nfd"])
def test_ziel_belegt_andere_schreibweise_wird_minus_2(ort, form):
    _zuordnung(ort, _regel())
    name = "Talblick-Rechnung-Zürich.pdf"
    _benannt(ort, [(f"{BANK}/a/{name}", RECHNUNG)])
    fremd = name.upper() if form == "gross" else unicodedata.normalize("NFD", name)
    _schreibe(ort.wurzel, f"{BANK}/{ORDNER_A}/{fremd}", b"%PDF fremd")
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", f"{BANK}/a") == 0
    assert list(_ziele(_letzter(ort)).values()) == [f"{BANK}/{ORDNER_A}/Talblick-Rechnung-Zürich-2.pdf"]


def test_gleicher_name_aus_zwei_ordnern_nach_pfad(ort):
    _zuordnung(ort, _regel())
    _benannt(ort, [(f"{BANK}/b/Talblick-Rechnung.pdf", RECHNUNG),
                   (f"{BANK}/a/Talblick-Rechnung.pdf", {**RECHNUNG, "zeitraum": "2024-02"})])
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", BANK) == 0
    assert _ziele(_letzter(ort)) == {f"{BANK}/a/Talblick-Rechnung.pdf": f"{BANK}/{ORDNER_A}/Talblick-Rechnung.pdf",
                                     f"{BANK}/b/Talblick-Rechnung.pdf": f"{BANK}/{ORDNER_A}/Talblick-Rechnung-2.pdf"}


def test_ordner_aendert_keine_soll_orte(ort):
    """`--ordner` waehlt nur aus, welche Dokumente einen Vorschlag bekommen; der Soll-Ort ist derselbe wie ohne."""
    _zuordnung(ort, _regel())
    anders = {**MAHNUNG, "absender": ABSENDER.upper()}          # andere Schreibweise, gleicher Absender
    _benannt(ort, [*_rechnungen(3, f"{BANK}/alt", MAHNUNG), (f"{WOHNEN}/x/Talblick-Mahnung-0099.pdf", anders)])
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", BANK) == 0
    bank = _ziele(_letzter(ort))
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", WOHNEN) == 0
    v = _letzter(ort)
    (neu,) = _ziele(v).values()
    (ordner,) = {n.rsplit("/", 1)[0] for n in bank.values()}           # Absenderordner aus der kanonischen Form
    assert ordner.startswith(f"{BANK}/") and neu == f"{ordner}/Talblick-Mahnung-0099.pdf"
    assert v["umfang"] == sorted([BANK, WOHNEN])


def _eingabe(nr: int, absender: str, ordner: str = BANK, felder: dict = MAHNUNG) -> en.Eingabe:
    f = {**felder, "absender": absender}
    return en.Eingabe(f"d{nr}", f"{ordner}/x/D-{nr}.pdf", f"D-{nr}.pdf", "sicher", f,
                      schluessel=ab.regelschluessel(f))


def _orte(eingaben: list[en.Eingabe], vorhanden: dict | None = None) -> dict[str, str]:
    regeln = en.regeln_aus(eingaben, [(ab.regelschluessel(MAHNUNG)[0], "*", BANK)])
    return {d: e.soll for d, e in en.entscheide_alle(eingaben, regeln, lambda _e, _i: None, ORTE, vorhanden,
                                                     HEUTE).items()}


def test_absenderschreibweise_deterministisch():
    formen = ["Talblick AG", "Talblick-AG", "Talblick AG", "Talblick AG"]
    eingaben = [_eingabe(i, a) for i, a in enumerate(formen)]
    regeln = [(ab.regelschluessel({"absender": "Talblick AG"})[0], "*", BANK)]
    for reihe in (eingaben, list(reversed(eingaben))):
        r = en.regeln_aus(reihe, regeln)
        orte = en.entscheide_alle(reihe, r, lambda _e, _i: None, ORTE, {}, HEUTE)
        assert {e.soll.split("/")[1] for e in orte.values()} == {"Talblick-AG"}
    vorhanden = {um.nfc(BANK): {"talblick-ag": "talblick-ag"}}
    r = en.regeln_aus(eingaben, regeln)
    orte = en.entscheide_alle(eingaben, r, lambda _e, _i: None, ORTE, vorhanden, HEUTE)
    assert {e.soll.split("/")[1] for e in orte.values()} == {"talblick-ag"}
    assert en.absenderordner("Ärzte Zentrum GmbH") == "Aerzte-Zentrum-GmbH"


def test_themenordner_begriff():
    """Alte Eingänge, Archiv, Unklar und Steuerordner sind nie Bestand; mit `struktur` nur deren Ordner."""
    orte = ORTE
    assert ab.ist_themenordner(BANK, orte, [])
    for name in ("umbenannt", "Inbox", "99_Archiv", UNKLAR, "01_Steuern"):
        assert not ab.ist_themenordner(name, orte, []), name
    assert not ab.ist_themenordner(BANK, orte, [um.nfc(WOHNEN)])
    assert ab.ist_themenordner(WOHNEN, orte, [um.nfc(WOHNEN)])


@pytest.mark.parametrize("ziel", [f"{BANK}/Unter", "99_Archiv", "98_Unklar", "07_Fremd", ".."])
def test_regel_ziel_ungueltig_bricht_ab(ort, capsys, ziel):
    _benannt(ort, _rechnungen(1, BANK))
    _zuordnung(ort, _regel(ziel, f"struktur: [{BANK}, {WOHNEN}]\n"))
    vorher = _baum(ort.wurzel)
    capsys.readouterr()
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", BANK) == 2
    aus = capsys.readouterr().out
    assert "Abbruch:" in aus and _baum(ort.wurzel) == vorher
    _nur_zahlen(aus)


def test_fest_zog_nach_benennen(ort):
    """`Fest`/`FEST` aus dem entfallenen Modul: eine echte Datei `.fest` hält alles darunter fest, ein Symlink nicht."""
    _schreibe(ort.wurzel, f"{BANK}/Sammlung/{ab.FEST}", b"")
    (ort.wurzel / WOHNEN).mkdir()
    os.symlink(ort.wurzel / BANK / "Sammlung" / ab.FEST, ort.wurzel / WOHNEN / ab.FEST)
    fest = ab.Fest(ort.wurzel)
    assert fest.unter(f"{BANK}/Sammlung/x/a.pdf") and not fest.unter(f"{BANK}/a.pdf")
    assert not fest.unter(f"{WOHNEN}/a.pdf")
