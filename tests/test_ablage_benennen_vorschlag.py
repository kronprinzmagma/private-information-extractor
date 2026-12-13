"""Ablage am Ort benennen (Plan 03-02c2): Entscheidungstabelle «sicher», Vorschlag, benennen, Sonderordner, Kennzahl.

Nur erfundene Dateien in tmp. Das Modell ist ersetzt (`lokal_probe.frage`), Vision wird nicht gebraucht; Stand und
Text eines erfundenen PDFs werden wie nach `aufbereiten` angelegt.
"""

# ruff: noqa: F811 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import datetime
import json
import os
import shutil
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
from tests.test_lokal_aufbereiten import GEHEIM, braucht_ocr, modell, pdf, textseite  # noqa: F401

HEUTE = datetime.date(2026, 11, 26)
BANK = f"02_Bank-{GEHEIM}"
ABSENDER = f"Talblick {GEHEIM} AG"
TEXT = ("Talblick Energie AG, Musterstrasse 1, 9999 Musterdorf. Sehr geehrte Damen und Herren, wir bestaetigen "
        "Ihnen hiermit die Eroeffnung des Kontos und danken Ihnen fuer das Vertrauen. Die Unterlagen liegen bei. "
        "Bei Fragen erreichen Sie unseren Kundendienst am Morgen und am Nachmittag. Mit freundlichen Gruessen aus "
        "dem sonnigen Musterdorf, Ihre Talblick Energie AG, Abteilung Kundendienst und Beratung, Musterdorf. ") * 2
BRIEF = {"was_ist_es": "Brief", "gruppe": "korrespondenz", "absender": "Talblick Energie AG",
         "titel": "Kontoeröffnung", "person": "", "datum": "2024-01-31", "zeitraum": ""}
JA = {**{k: "ja" for k in lp.PRUEFBAR}, "datum_besser": "", "zeitraum_besser": ""}
SAUBER = {"urteil": "sauber"}
# Seit 03-05d bekommt jedes Dokument beim Benennen seinen Ort (Themenordner/Absender/Name); ohne Regel fragte der
# Vorschlag das Modell, das ohne Struktur nichts waehlt (Nacharbeit ohne_modell). Die Regel haelt die erfundenen
# Briefe in BANK, wie bisher, nur im Absenderordner.
REGELN_ORT = (f"regeln:\n  - {{absender: Talblick Energie AG, art: \"*\", ordner: {BANK}}}\n"
              f"  - {{absender: {ABSENDER}, art: \"*\", ordner: {BANK}}}\n")
TB = f"{BANK}/Talblick-Energie-AG"                     # Absenderordner der erfundenen Briefe


class Gemma:
    """Ersetzt `lokal_probe.frage`: Felder, Pruefantworten und Ordnerwahl je Schema; zaehlt die Aufrufe."""

    def __init__(self, felder: dict | None = BRIEF, pruefung: dict | None = JA, ordner: str | None = None) -> None:
        self.felder, self.pruefung, self.ordner, self.aufrufe = felder, pruefung, ordner, 0

    def __call__(self, prompt, bilder, schema):
        self.aufrufe += 1
        if schema is lp.SCHEMA:
            return dict(self.felder) if self.felder is not None else None
        if schema is lp.PRUEF_SCHEMA:
            return dict(self.pruefung) if self.pruefung is not None else None
        return {"ordner": self.ordner} if self.ordner else None


# --- Entscheidungstabelle (Task 1) ---------------------------------------------------------------------------------

FAELLE = [
    # (Fall, Felder, Pruefung, erste Seiten, Stand, erwartet, Sollname bzw. Ort)
    ("alles_ja", {}, {}, [], SAUBER, "sicher", "Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf"),
    ("datum_regel", {"datum": ""}, {}, ["Musterdorf, 31. Januar 2024"], SAUBER, "sicher",
     "Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf"),
    ("datum_modell_ja", {"datum": "31.01.2024"}, {}, [], SAUBER, "sicher",
     "Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf"),
    ("datum_ersetzt", {}, {"datum": "nein", "datum_besser": "2024-02-01"}, [], SAUBER, "unsicher",
     "Talblick-Energie-AG-Brief-Kontoeroeffnung-20240201.pdf"),
    ("nur_jahr_monat", {"datum": "2024-01"}, {}, [], SAUBER, "unsicher",
     "Talblick-Energie-AG-Brief-Kontoeroeffnung-202401.pdf"),
    ("kein_kalendertag", {"datum": "2024-02-30"}, {}, [], SAUBER, "unsicher",
     "Talblick-Energie-AG-Brief-Kontoeroeffnung-20240230.pdf"),
    ("zukunft", {"datum": "2027-01-15"}, {}, [], SAUBER, "unsicher",
     "Talblick-Energie-AG-Brief-Kontoeroeffnung-20270115.pdf"),
    ("abrechnung_zeitraum", {"was_ist_es": "Rechnung", "titel": "Strom", "zeitraum": "2024-01", "datum": "2024-02-05"},
     {}, [], SAUBER, "sicher", "Talblick-Energie-AG-Rechnung-Strom-Januar-2024-20240205.pdf"),   # 03-05x: R20 weg
    ("brief_zeitraum_ohne_datum", {"zeitraum": "2024-01", "datum": ""}, {}, [], SAUBER, "unsicher",
     "Talblick-Energie-AG-Brief-Kontoeroeffnung.pdf"),
    ("antwort_fehlt", {}, {"absender": None}, [], SAUBER, "unsicher",
     "Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf"),
    ("antwort_unsicher", {}, {"absender": "unsicher"}, [], SAUBER, "unsicher",
     "Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf"),
    ("absender_gestrichen", {}, {"absender": "nein"}, [], SAUBER, "unsicher", "Brief-Kontoeroeffnung-20240131.pdf"),
    ("ohne_absender", {"absender": ""}, {}, [], SAUBER, "unsicher", "Brief-Kontoeroeffnung-20240131.pdf"),
    ("erinnerung_person", {"was_ist_es": "Geburtstagskarte", "gruppe": "erinnerung", "absender": "", "titel": "",
                           "person": "Anna Beispiel"}, {}, [], SAUBER, "sicher",
     "Geburtstagskarte-Anna-Beispiel-20240131.pdf"),
    ("urteil_schlecht", {}, {}, [], {"urteil": "schlecht"}, "unsicher",
     "Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf"),
    ("ohne_namen", {"gruppe": "nichts_erkennbar"}, {}, [], SAUBER, "nicht_erkannt", None),
]


def _ergebnis(monkeypatch, felder: dict, pruefung: dict | None, seiten: list, text: str = TEXT) -> dict:
    voll = {**BRIEF, **felder}
    antworten = None if pruefung is None else {k: v for k, v in {**JA, **pruefung}.items() if v is not None}
    monkeypatch.setattr(lp, "frage", Gemma(voll, antworten))
    return lp.benenne([], text, seiten)


@pytest.mark.parametrize(("fall", "felder", "pruefung", "seiten", "stand", "erwartet", "soll"), FAELLE,
                         ids=[f[0] for f in FAELLE])
def test_entscheidungstabelle(monkeypatch, fall, felder, pruefung, seiten, stand, erwartet, soll):
    ergebnis = _ergebnis(monkeypatch, felder, pruefung, seiten)
    urteil, gruende = ab.sicher(ergebnis, stand, TEXT, heute=HEUTE)
    assert urteil == erwartet, gruende
    assert (urteil == "sicher") == (not gruende)
    # Seit 03-05d: Ort aus der einen Entscheidung (Regel fuer den Absender), Nacharbeit zentral (SOLL 7).
    alt = "02_Bank/2019/scan_0001.pdf"
    felder = ergebnis.get("felder") or {}
    e = en.Eingabe("d", alt, ergebnis.get("name") or "", urteil, felder, schluessel=ab.regelschluessel(felder))
    regeln = en.regeln_aus([e], [(ab.regelschluessel(BRIEF)[0], "*", "02_Bank")])
    ort = en.entscheide_alle([e], regeln, lambda _e, _i: None, ("99_Archiv", "01_Steuern", "98_Unklar"), {},
                             HEUTE)["d"].soll
    if erwartet == "sicher" and felder.get("absender"):
        assert ergebnis["name"] == soll and ort == f"02_Bank/Talblick-Energie-AG/{soll}"
    elif erwartet == "sicher":
        assert ergebnis["name"] == soll and ort == f"98_Unklar/ohne_absender/{soll}"
    elif erwartet == "unsicher":
        assert ergebnis["name"] == soll and ort == f"98_Unklar/unsicher/{soll}"
    else:
        assert ort == "98_Unklar/nicht_erkannt/scan_0001.pdf"


def test_leere_oder_fehlende_pruefung_ist_nie_sicher(monkeypatch):
    monkeypatch.setattr(lp, "frage", Gemma(BRIEF, {}))
    ergebnis = lp.benenne([], TEXT, [])
    assert ergebnis["pruefung"] == {k: "" for k in ("absender", "titel", "datum")}
    assert ab.sicher(ergebnis, SAUBER, TEXT, heute=HEUTE)[0] == "unsicher"
    ergebnis = _ergebnis(monkeypatch, {}, None, [])                  # zweiter Blick gescheitert
    assert ergebnis["zweiter_blick"] is False and ergebnis["pruefung"] == {}
    assert ab.sicher(ergebnis, SAUBER, TEXT, heute=HEUTE)[0] == "unsicher"


def test_pruefung_im_ergebnis_und_fehlschlag():
    assert lp._fehlschlag()["pruefung"] == {}


@pytest.mark.parametrize("fall", ["unlesbar", "fehler"])
def test_nicht_erkannt(monkeypatch, fall):
    if fall == "fehler":
        monkeypatch.setattr(lp, "frage", Gemma(None))
        ergebnis = lp.benenne([], TEXT, [])
        stand = SAUBER
    else:
        ergebnis = _ergebnis(monkeypatch, {}, {}, [], text="kaum")
        stand = {"urteil": "schlecht"}
    assert ab.sicher(ergebnis, stand, "kaum" if fall == "unlesbar" else TEXT, heute=HEUTE)[0] == "nicht_erkannt"


def test_datum_und_zeitraum_gueltig():
    assert ab.datum_gueltig("20240229", HEUTE) and not ab.datum_gueltig("20230229", HEUTE)
    assert not ab.datum_gueltig("18991231", HEUTE) and not ab.datum_gueltig("20261127", HEUTE)
    assert not ab.datum_gueltig("202401", HEUTE) and ab.datum_gueltig("20261126", HEUTE)
    assert ab.zeitraum_gueltig("2024-01 bis 2024-03", HEUTE) and ab.zeitraum_gueltig("2025", HEUTE)
    assert not ab.zeitraum_gueltig("2027-01", HEUTE) and not ab.zeitraum_gueltig("", HEUTE)
    assert ab.ENTSCHEIDUNGSTABELLE["korrespondenz"]["datum"] == "datum"
    assert ab.dokumentart({**BRIEF, "was_ist_es": "Rechnung"}) == "abrechnung"
    assert ab.dokumentart({**BRIEF, "gruppe": "sonstiges"}) == "sonstiges"


# --- Vorschlag und benennen am Ort (Task 1) ------------------------------------------------------------------------

class Ort:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.wurzel = Path(os.path.realpath(tmp_path)) / f"Ablage-{GEHEIM}"
        self.basis = tmp_path / "lokal" / "ablage"
        self.umzug = tmp_path / "lokal" / "umzug"
        self.sicherung = tmp_path / "sicherung"

    @property
    def bereich(self) -> Path:
        return af.arbeitsbereich(self.wurzel, self.basis)

    def main(self, *argv: str) -> int:
        return ab.main(["--arbeit", str(self.basis), "--umzug", str(self.umzug), *argv])

    def sichere(self) -> Path:
        shutil.rmtree(self.sicherung, ignore_errors=True)
        shutil.copytree(self.wurzel, self.sicherung)
        return self.sicherung

    def ereignisse(self, art: str) -> list[dict]:
        return [e for e in ae.lies(self.bereich)[0] if e["art"] == art]

    def aufbereitet(self, rel: str, **stand) -> str:
        """Stand und Text wie nach `aufbereiten`, ohne Ghostscript: eine erfundene Textseite."""
        datei = self.wurzel / rel
        ordner = self.wurzel / rel.split("/", 1)[0]
        bereich = self.bereich
        with auf.arbeitsort(ordner, bereich):
            for name in auf.UNTERORDNER:
                auf._privater_ordner(bereich / name)
            sha = auf.sha256_von(datei)
            eintrag = auf._neuer_eintrag(ordner, datei)
            seite = auf.Seite(nr=1, art="text", woerter=60, text=TEXT, lesung="vision", bild=textseite())
            auf._speichere(bereich, sha, eintrag, [seite])
            eintrag.update({"gruppe": "lesbar", "offen": "", "urteil": "sauber", "einteilung": "dokument",
                            "schrift": "gedruckt", **stand})
            gesamt = auf.lade_stand(ordner)
            gesamt["dokumente"][sha] = eintrag
            auf.sichere_stand(ordner, gesamt)
        return sha


def _zustand(wurzel: Path) -> dict[str, bytes]:
    return {os.path.relpath(Path(o) / n, wurzel): (Path(o) / n).read_bytes()
            for o, _u, namen in os.walk(wurzel) for n in namen}


@pytest.fixture
def ort(tmp_path, monkeypatch):
    o = Ort(tmp_path)
    (o.wurzel / BANK / "2019").mkdir(parents=True)
    pdf(o.wurzel / BANK / "scan_0001.pdf", textseite())
    liste = tmp_path / "freigabe.yaml"
    liste.write_text(f"freigegeben:\n  - {json.dumps(str(o.wurzel))}\n", encoding="utf-8")
    liste.chmod(0o600)
    monkeypatch.setattr(af, "FREIGABE", liste)
    monkeypatch.setattr(auf, "ARBEIT_ABLAGE", o.basis)
    monkeypatch.setattr(um, "ARBEIT", o.umzug)
    monkeypatch.setattr(ab, "heute", lambda: HEUTE)
    o.umzug.mkdir(parents=True)
    (o.umzug / "zuordnung.yaml").write_text(REGELN_ORT, encoding="utf-8")
    return o


def _nur_zahlen(text: str) -> None:
    for verboten in (GEHEIM, "Talblick", "scan_0001", "Kontoeroeffnung"):
        assert verboten not in text, verboten


def test_vorschlag_eine_gruppe_je_exemplar(ort, monkeypatch, capsys):
    sha = ort.aufbereitet(f"{BANK}/scan_0001.pdf")
    monkeypatch.setattr(lp, "frage", Gemma({**BRIEF, "absender": ABSENDER}))
    vorher = _zustand(ort.wurzel)
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", BANK) == 0
    assert _zustand(ort.wurzel) == vorher
    (datei,) = (ort.bereich / aa.VORSCHLAEGE).glob("vorschlag-*.json")
    v = aa.lade_vorschlag(datei, ort.bereich)
    assert v["art"] == "benennen" and v["umfang"] == [BANK]
    (gruppe,) = v["gruppen"]
    (schritt,) = gruppe["schritte"]
    soll = f"Talblick-{GEHEIM}-AG-Brief-Kontoeroeffnung-20240131.pdf"
    assert (gruppe["art"], schritt["alt"], schritt["neu"]) == (
        "ablegen", f"{BANK}/scan_0001.pdf", f"{BANK}/Talblick-{GEHEIM}-AG/{soll}")
    z = schritt["zusatz"]
    assert z["herkunft"] == "werkzeug" and z["ergebnis"] == "sicher" and z["codestand"] == ae.codestand()
    assert z["grund_ort"] == "regel" and z["nacharbeit"] is None
    assert z["felder"]["absender"] == ABSENDER
    assert v["kennzahl"]["sicher"] == 1 and v["kennzahl"]["gesamt"] == 1 and v["kennzahl"]["aufbereitet"] == 1
    (stufe,) = [e for e in ort.ereignisse("stufe") if e["daten"]["stufe"] == "benennen"]
    assert stufe["daten"]["sha256"] == sha and stufe["daten"]["ergebnis"] == "sicher"
    assert stufe["daten"]["gruppe"] == gruppe["id"]
    assert (ort.bereich / "vorschlag.html").is_file()
    aus = capsys.readouterr().out
    assert "sicher=1" in aus
    _nur_zahlen(aus)


def test_benennen_und_zurueck_bytegleich(ort, monkeypatch, capsys):
    ort.aufbereitet(f"{BANK}/scan_0001.pdf")
    monkeypatch.setattr(lp, "frage", Gemma())
    vorher = _zustand(ort.wurzel)
    assert ort.main("benennen", str(ort.wurzel), "--ordner", BANK, "--sicherung", str(ort.sichere())) == 0
    soll = f"{TB}/Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf"
    assert (ort.wurzel / soll).read_bytes() == vorher[f"{BANK}/scan_0001.pdf"]
    assert [e["daten"]["herkunft"] for e in ort.ereignisse("name")][-1] == "werkzeug"
    (journal,) = ort.umzug.glob("journal-*.jsonl")
    assert ort.main("zurueck", journal.name) == 0
    assert _zustand(ort.wurzel) == vorher
    _nur_zahlen(capsys.readouterr().out)


def test_konflikt_steht_nicht_im_vorschlag(ort, monkeypatch, capsys):
    pdf(ort.wurzel / BANK / "scan_0002.pdf", textseite(["Seeblick Versicherung AG", "Police", "zweiter Brief"]))
    ort.aufbereitet(f"{BANK}/scan_0001.pdf")
    ort.aufbereitet(f"{BANK}/scan_0002.pdf")
    um.binde_umzug(um._arbeit(ort.umzug), ort.wurzel)
    um.inventar(ort.wurzel, ort.umzug)
    ae.nachtragen(ort.bereich, ort.umzug)
    x = ae.Sicht(ae.lies(ort.bereich)[0]).an(f"{BANK}/scan_0002.pdf")
    with ae.Schreiber(ort.bereich, ort.bereich.name, "test") as s:
        s.schreibe("absicht", {"journal": "journal-erfunden.jsonl", "zeile": 1, "ergebnis": "konflikt",
                               "exemplar": x["exemplar"]})
    monkeypatch.setattr(lp, "frage", Gemma())
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", BANK) == 0
    (datei,) = (ort.bereich / aa.VORSCHLAEGE).glob("vorschlag-*.json")
    v = aa.lade_vorschlag(datei, ort.bereich)
    assert [g["schritte"][0]["alt"] for g in v["gruppen"]] == [f"{BANK}/scan_0001.pdf"]
    assert v["kennzahl"]["konflikt"] == 1


def test_steuerordner_archiv_und_unklar_werden_abgewiesen(ort, monkeypatch):
    for name in ("01_Steuern", "99_Archiv", "98_Unklar"):
        (ort.wurzel / name).mkdir()
    monkeypatch.setattr(lp, "frage", Gemma())
    vorher = _zustand(ort.wurzel)
    for name in ("01_Steuern", "99_Archiv", "98_Unklar"):
        assert ort.main("vorschlag", str(ort.wurzel), "--ordner", name) == 2, name
    assert _zustand(ort.wurzel) == vorher
    assert not (ort.bereich / aa.VORSCHLAEGE).exists()


@braucht_ocr
def test_ganzer_weg_mit_echtem_aufbereiten(ort, monkeypatch):
    """aufbereiten (Tesseract statt Vision) → benennen → Datei am Ort umbenannt."""
    assert ort.main("aufbereiten", str(ort.wurzel), "--ordner", BANK, "--nur-tesseract") == 0
    monkeypatch.setattr(lp, "frage", Gemma())
    assert ort.main("benennen", str(ort.wurzel), "--ordner", BANK, "--sicherung", str(ort.sichere())) == 0
    assert (ort.wurzel / TB / "Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf").is_file()


# --- Task 2: Sonderordner, schon platzierte, Uebernahme aus Phase 02, Fortsetzen ------------------------------------

def _vorschlag(ort: Ort) -> dict:
    dateien = sorted((ort.bereich / aa.VORSCHLAEGE).glob("vorschlag-*.json"), key=lambda p: p.stat().st_mtime_ns)
    return aa.lade_vorschlag(dateien[-1], ort.bereich)


def _ziele(v: dict) -> dict[str, str]:
    return {g["schritte"][0]["alt"]: g["schritte"][0]["neu"] for g in v["gruppen"]}


def test_sonderordner_immer_auf_ebene_des_themenordners(ort, monkeypatch):
    pdf(ort.wurzel / BANK / "2019" / "scan_0003.pdf", textseite(["Unterordner", "Brief", "2019"]))
    pdf(ort.wurzel / BANK / "2019" / "scan_0004.pdf", textseite(["Unterordner", "Karte", "2019"]))
    ort.aufbereitet(f"{BANK}/2019/scan_0003.pdf")
    ort.aufbereitet(f"{BANK}/2019/scan_0004.pdf", einteilung="sonstiges")       # nicht gewaehlt: nicht erkannt
    monkeypatch.setattr(lp, "frage", Gemma(BRIEF, {**JA, "absender": "unsicher"}))
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", BANK) == 0
    ziele = _ziele(_vorschlag(ort))
    # Seit 03-05d zentral (SOLL 7): 98_Unklar/<grund>/, auch aus einem Unterordner des Themenordners.
    assert ziele[f"{BANK}/2019/scan_0003.pdf"] == \
        "98_Unklar/unsicher/Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf"
    assert ziele[f"{BANK}/2019/scan_0004.pdf"] == "98_Unklar/nicht_erkannt/scan_0004.pdf"
    seite = (ort.bereich / "vorschlag.html").read_text(encoding="utf-8")
    assert "unsicher 1" in seite and "nicht_erkannt 1" in seite and "antwort_unsicher" in seite


def test_schon_platzierte_benannte_und_nutzer_bleiben(ort, monkeypatch):
    # Seit 03-05d (D-3): Dokumente in alten Sonderordnern werden entschieden wie alle anderen; nur der Auswahlordner
    # `_neu-einlesen` bleibt liegen. Benanntes bleibt am Soll-Ort, auch nach Nutzer-Umbenennung im Finder.
    for name in (*ab.ALTE_SONDERORDNER, *ab.SONDERORDNER):          # 03-05g: alte nur noch Altlast
        (ort.wurzel / BANK / name).mkdir()
        pdf(ort.wurzel / BANK / name / f"liegt-{name}.pdf", textseite([name, "schon da"]))
        ort.aufbereitet(f"{BANK}/{name}/liegt-{name}.pdf")
    ort.aufbereitet(f"{BANK}/scan_0001.pdf")
    monkeypatch.setattr(lp, "frage", Gemma())
    assert ort.main("benennen", str(ort.wurzel), "--ordner", BANK, "--sicherung", str(ort.sichere())) == 0
    stamm = "Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131"
    assert sorted(p.name for p in (ort.wurzel / TB).glob("*.pdf")) == [f"{stamm}-2.pdf", f"{stamm}-3.pdf",
                                                                       f"{stamm}.pdf"]
    assert (ort.wurzel / BANK / ab.NEU_EINLESEN / "liegt-_neu-einlesen.pdf").is_file()
    assert not list((ort.wurzel / BANK / "_unsicher").glob("*.pdf"))
    neu = ort.wurzel / TB / f"{stamm}.pdf"
    gemma = Gemma()
    monkeypatch.setattr(lp, "frage", gemma)
    _datei, kennzahl = ab.vorschlag(ort.wurzel, BANK, ort.basis, ort.umzug)
    assert _datei is None and gemma.aufrufe == 0
    assert (kennzahl["schon_platziert"], kennzahl["schon_benannt"], kennzahl["unveraendert"]) == (1, 3, 3)
    neu.rename(neu.with_name("Talblick-Kontoeroeffnung-20240131.pdf"))         # Der Nutzer korrigiert im Finder
    _datei, kennzahl = ab.vorschlag(ort.wurzel, BANK, ort.basis, ort.umzug)
    assert _datei is None and kennzahl["nutzer"] == 1 and gemma.aufrufe == 0


def _phase02(ort: Ort, sha: str, **eintrag) -> None:
    benannt = ort.basis.parent / "benannt"
    benannt.mkdir(parents=True, exist_ok=True)
    stand = {"schema": "dok-namer-benannt-v1", "offener_lauf": "", "dokumente": {sha: {
        "status": "benannt", "felder": BRIEF | {"datum": "20240131"}, "herkunft": {}, "von_nutzer": False,
        "name": "Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf",
        "vorschlag": "Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf", **eintrag}}}
    (benannt / ".stand.json").write_text(json.dumps(stand), encoding="utf-8")


@pytest.mark.parametrize("fall", ["nutzer", "mit_pruefung", "ohne_pruefung"])
def test_uebernahme_aus_phase02_ohne_modellaufruf(ort, monkeypatch, fall):
    sha = ort.aufbereitet(f"{BANK}/scan_0001.pdf")
    if fall == "nutzer":
        _phase02(ort, sha, von_nutzer=True, name="Nutzer-Eigener-Name-20240131.pdf")
    elif fall == "mit_pruefung":
        _phase02(ort, sha, pruefung={"absender": "ja", "titel": "ja", "datum": "ja"}, gestrichen=[],
                 zweiter_blick=True)
    else:
        _phase02(ort, sha)
    gemma = Gemma()
    monkeypatch.setattr(lp, "frage", gemma)
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", BANK) == 0
    assert gemma.aufrufe == 0
    (gruppe,) = _vorschlag(ort)["gruppen"]
    schritt = gruppe["schritte"][0]
    if fall == "nutzer":
        assert schritt["neu"] == f"{TB}/Nutzer-Eigener-Name-20240131.pdf"
        assert schritt["zusatz"]["herkunft"] == "nutzer" and schritt["zusatz"]["quelle"] == "phase02"
    elif fall == "mit_pruefung":
        assert schritt["neu"] == f"{TB}/Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf"
        assert schritt["zusatz"]["herkunft"] == "benannt-uebernommen" and schritt["zusatz"]["ergebnis"] == "sicher"
    else:
        assert schritt["neu"] == "98_Unklar/unsicher/Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf"
        assert schritt["zusatz"]["herkunft"] == "benannt-uebernommen" and schritt["zusatz"]["ergebnis"] == "unsicher"


def test_ablegen_speichert_die_pruefung(tmp_path):
    import lokal_benennen_kopien as lbk

    ordner = tmp_path / "eingang"
    ordner.mkdir()
    datei = ordner / "a.pdf"
    datei.write_bytes(b"%PDF a")
    ergebnis = {"status": "benannt", "name": "Brief.pdf", "felder": dict(BRIEF), "herkunft": {},
                "pruefung": {"absender": "ja"}, "gestrichen": ["titel"], "zweiter_blick": True}
    _was, eintrag = lbk._ablegen(ordner, auf.sha256_von(datei), datei, None, ergebnis, "lauf-1")
    assert (eintrag["pruefung"], eintrag["gestrichen"], eintrag["zweiter_blick"]) == (
        {"absender": "ja"}, ["titel"], True)


class Abbrechen(BaseException):
    pass


def test_abbruch_kostet_hoechstens_ein_dokument(ort, monkeypatch):
    for nr in (2, 3):
        pdf(ort.wurzel / BANK / f"scan_000{nr}.pdf", textseite([f"Brief {nr}", "erfunden"]))
    for nr in (1, 2, 3):
        ort.aufbereitet(f"{BANK}/scan_000{nr}.pdf")
    erst = Gemma()

    def bricht(prompt, bilder, schema):
        if erst.aufrufe >= 4:                         # zwei Dokumente je zwei Aufrufe, dann Abbruch
            raise Abbrechen
        return erst(prompt, bilder, schema)

    monkeypatch.setattr(lp, "frage", bricht)
    with pytest.raises(Abbrechen):
        ab.vorschlag(ort.wurzel, BANK, ort.basis, ort.umzug)
    teile = list(ort.bereich.glob("vorschlag-*.teil.json"))
    assert len(teile) == 1
    weiter = Gemma()
    monkeypatch.setattr(lp, "frage", weiter)
    datei, kennzahl = ab.vorschlag(ort.wurzel, BANK, ort.basis, ort.umzug)
    assert weiter.aufrufe == 2 and kennzahl["sicher"] == 3 and datei is not None
    # Anderer Codestand: der Zwischenstand wird zur Seite gelegt, nicht geloescht, und neu begonnen.
    monkeypatch.setattr(lp, "frage", bricht)
    erst.aufrufe = 0
    with pytest.raises(Abbrechen):
        ab.vorschlag(ort.wurzel, BANK, ort.basis, ort.umzug)
    monkeypatch.setattr(ae, "codestand", lambda: "anderer0000a")
    neu = Gemma()
    monkeypatch.setattr(lp, "frage", neu)
    ab.vorschlag(ort.wurzel, BANK, ort.basis, ort.umzug)
    assert neu.aufrufe == 6
    assert list((ort.bereich / "verlauf").glob("vorschlag-*.teil.json"))


# --- Task 3: je_dokument nach Absender und Art, 98_Unklar, Kennzahl mit Halt --------------------------------------

VARIA = "Ablage/Varia"
ZUORDNUNG = ("struktur: [02_Bank, 05_Wohnen]\n"
             "ordner:\n  Ablage/Varia: je_dokument\n"
             "regeln:\n  - {absender: Talblick Energie AG, art: Brief, ordner: 02_Bank}\n")


@pytest.fixture
def varia(ort):
    ort.umzug.mkdir(parents=True, exist_ok=True)
    (ort.umzug / "zuordnung.yaml").write_text(ZUORDNUNG, encoding="utf-8")
    (ort.wurzel / VARIA).mkdir(parents=True)
    pdf(ort.wurzel / VARIA / "scan_0009.pdf", textseite(["Varia", "erfunden"]))
    ort.aufbereitet(f"{VARIA}/scan_0009.pdf")
    return ort


# Seit 03-05d (SOLL 5.1): Regel ohne Modell-Veto, ohne Regel waehlt das Modell, Steuer nach Thema, Nacharbeit zentral.
@pytest.mark.parametrize(("fall", "felder", "ordner", "ziel", "grund"), [
    ("regel_und_modell", {}, "02_Bank",
     "02_Bank/Talblick-Energie-AG/Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf", "regel"),
    ("steuer", {"was_ist_es": "Lohnausweis", "titel": ""}, "05_Wohnen",
     "05_Wohnen/Talblick-Energie-AG/Talblick-Energie-AG-Lohnausweis-20240131.pdf", "modell"),
    ("andere_art", {"was_ist_es": "Police", "titel": ""}, "02_Bank",
     "02_Bank/Talblick-Energie-AG/Talblick-Energie-AG-Police-20240131.pdf", "modell"),
    ("ohne_modell", {"absender": "Seeblick Versicherung AG"}, None,
     "98_Unklar/ohne_modell/Seeblick-Versicherung-AG-Brief-Kontoeroeffnung-20240131.pdf", "ohne_modell"),
    ("modell_gegen_regel", {}, "05_Wohnen",
     "02_Bank/Talblick-Energie-AG/Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf", "regel"),
])
def test_je_dokument_nach_absender_und_art(varia, monkeypatch, fall, felder, ordner, ziel, grund):
    monkeypatch.setattr(lp, "frage", Gemma({**BRIEF, **felder}, ordner=ordner))
    assert varia.main("vorschlag", str(varia.wurzel), "--ordner", VARIA) == 0
    v = _vorschlag(varia)
    (gruppe,) = v["gruppen"]
    schritt = gruppe["schritte"][0]
    assert schritt["neu"] == ziel and gruppe["art"] == "ablegen"
    if grund in en.NACHARBEIT_GRUENDE:
        assert schritt["zusatz"]["nacharbeit"] == grund and grund in schritt["zusatz"]["gruende"]
        assert v["kennzahl"]["unklar"] == 1
    else:
        assert schritt["zusatz"]["grund_ort"] == grund and schritt["zusatz"]["nacharbeit"] is None
    assert sorted(v["umfang"]) == sorted({VARIA.split("/")[0], ziel.split("/")[0]})


def test_zwei_regeln_gegeneinander(varia, monkeypatch):
    (varia.umzug / "zuordnung.yaml").write_text(
        ZUORDNUNG + "  - {absender: Talblick Energie AG, art: \"*\", ordner: 05_Wohnen}\n", encoding="utf-8")
    monkeypatch.setattr(lp, "frage", Gemma(ordner="02_Bank"))
    assert varia.main("vorschlag", str(varia.wurzel), "--ordner", VARIA) == 0
    (gruppe,) = _vorschlag(varia)["gruppen"]
    assert gruppe["schritte"][0]["neu"].startswith("98_Unklar/")
    assert "widerspruch" in gruppe["schritte"][0]["zusatz"]["gruende"]


@pytest.mark.parametrize("wort", ["Lohnausweis", "Säule 3a", "Zinsausweis", "Spendenbestätigung",
                                  "Prämienverbilligung", "Wertschriftenverzeichnis"])
def test_steuerwoerter(wort):
    """03-05g: `ist_steuer` entfällt; die Steuerarten bestimmen die Markierung, nie den Ort (SOLL 5.2)."""
    assert ab.steuerart({"was_ist_es": "Bescheinigung", "titel": wort, "absender": "Musterbank AG"})
    assert not ab.steuerart({"was_ist_es": "Brief", "titel": "Kontoeröffnung", "absender": "Musterbank AG"})


# Kennzahl und Halt (RD-14, E-01)

def _vorschlag_mit(ort: Ort, sicher_: int, unsicher_: int, modell_: str = "gemma-erfunden") -> Path:
    um.binde_umzug(um._arbeit(ort.umzug), ort.wurzel)
    um.inventar(ort.wurzel, ort.umzug)
    ae.nachtragen(ort.bereich, ort.umzug)
    x = ae.Sicht(ae.lies(ort.bereich)[0]).an(f"{BANK}/scan_0001.pdf")
    neu = f"{BANK}/Brief-{os.urandom(3).hex()}.pdf"
    gruppe = {"id": os.urandom(16).hex(), "art": "umbenennen",
              "schritte": [{"op": "verschiebe", "exemplar": x["exemplar"], "alt": x["pfad"], "neu": neu,
                            "sha256": x["sha256"], "groesse": x["groesse"], "grund": "benennen",
                            "zusatz": {"herkunft": "werkzeug"}}],
              "soll": [{"pfad": neu, "sha256": x["sha256"]}], "nicht_mehr": [{"pfad": x["pfad"]}]}
    return aa.schreibe_vorschlag(ort.bereich, {
        "schema": aa.SCHEMA_VORSCHLAG, "art": "benennen", "wurzel": str(ort.wurzel), "wurzel_id": ort.bereich.name,
        "umfang": [BANK], "codestand": ae.codestand(), "modell": modell_, "erstellt_ns": 1, "inventar_ereignis": None,
        "kennzahl": {"gesamt": sicher_ + unsicher_, "sicher": sicher_, "unsicher": unsicher_, "nicht_erkannt": 0,
                     "unklar": 0, "nicht_aufbereitet": 0}, "gruppen": [gruppe]})


def _frueherer_lauf(ort: Ort, anteil: float, **anders) -> None:
    daten = {"art": "anwenden", "codestand": ae.codestand(), "modell": "gemma-erfunden", "vollstaendig": True,
             "trotzdem": False, "journal": f"journal-{os.urandom(4).hex()}.jsonl", "vorschlag_art": "benennen",
             "zahlen": {"sicher": round(anteil * 100), "unsicher": 100 - round(anteil * 100), "nicht_erkannt": 0,
                        "unklar": 0}, **anders}
    with ae.Schreiber(ort.bereich, ort.bereich.name, "test") as s:
        s.schreibe("kennzahl", daten)


def test_halt_bei_abfall_gegen_vergleichbare_laeufe(ort, capsys):
    _frueherer_lauf(ort, 0.8)
    _frueherer_lauf(ort, 0.9)
    datei = _vorschlag_mit(ort, 1, 1)
    vorher = _zustand(ort.wurzel)
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere())) == 5
    assert _zustand(ort.wurzel) == vorher and not list(ort.umzug.glob("journal-*.jsonl"))
    aus = capsys.readouterr().out
    assert "Anomalie" in aus and "0.50" in aus and "0.85" in aus
    gut = _vorschlag_mit(ort, 4, 1)
    assert ort.main("anwenden", str(gut), "--sicherung", str(ort.sichere())) == 0
    kennzahl = [e for e in ort.ereignisse("kennzahl") if e["daten"]["art"] == "anwenden"][-1]
    assert kennzahl["daten"]["vollstaendig"] is True and kennzahl["daten"]["zahlen"]["angewendet"] == 1


@pytest.mark.parametrize("anders", [{"codestand": "anderer0000a"}, {"modell": "anderes:1b"},
                                    {"vollstaendig": False}, {"trotzdem": True}, "zurueckgenommen"])
def test_nicht_vergleichbare_laeufe_zaehlen_nicht(ort, capsys, anders):
    if anders == "zurueckgenommen":
        for anteil in (0.8, 0.9):
            journal = f"journal-{os.urandom(4).hex()}.jsonl"
            _frueherer_lauf(ort, anteil, journal=journal)
            ort.umzug.mkdir(parents=True, exist_ok=True)
            (ort.umzug / f"zurueck-{journal}").write_text(json.dumps(
                {"art": "kopf", "schema": um.SCHEMA_JOURNAL, "wurzel": str(ort.wurzel), "zurueck_von": journal,
                 "erstellt_ns": 1}) + "\n", encoding="ascii")
    else:
        _frueherer_lauf(ort, 0.8, **anders)
        _frueherer_lauf(ort, 0.9, **anders)
    datei = _vorschlag_mit(ort, 1, 1)
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere())) == 0
    assert "keine Vergleichsbasis" in capsys.readouterr().out


def test_trotzdem_laeuft_und_steht_im_journal(ort):
    _frueherer_lauf(ort, 0.8)
    _frueherer_lauf(ort, 0.9)
    datei = _vorschlag_mit(ort, 1, 1)
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere()), "--trotzdem") == 0
    (journal,) = ort.umzug.glob("journal-*.jsonl")
    assert json.loads(journal.read_text(encoding="ascii").splitlines()[0])["trotzdem"] is True


def test_vorschlag_schreibt_kennzahl_ereignis(ort, monkeypatch):
    ort.aufbereitet(f"{BANK}/scan_0001.pdf")
    monkeypatch.setattr(lp, "frage", Gemma())
    ab.vorschlag(ort.wurzel, BANK, ort.basis, ort.umzug)
    (k,) = ort.ereignisse("kennzahl")
    assert k["daten"]["art"] == "vorschlag" and k["daten"]["zahlen"]["sicher"] == 1
    assert k["daten"]["vollstaendig"] is True and k["daten"]["codestand"] == ae.codestand()


# --- Trennen und Zusammenfuehren entfallen (Plan 03-05b, Entscheid 2026-11-27) --------------------------------

VERS = f"04_Vers-{GEHEIM}"
TRENNZEIT = ("getrennt", "zusammengefuehrt")            # Zwischenstaende im Arbeitsbereich, nur noch liegengelassen
GRUPPENZAEHLER_ALT = ("teile", "getrennt", "zusammengefuehrt", "teil_vorhanden", "doppelt_getrennt", "teile_offen",
                      "zusammen_quelle", "zusammen_fehlt")


def _baum(wurzel: Path) -> dict[str, bytes | None]:
    """Ordner und Dateien unter `wurzel` (Ordner als None), fuer «bytegleich und gleicher Baum»."""
    baum: dict[str, bytes | None] = {}
    for o, unter, namen in os.walk(wurzel):
        for u in unter:
            baum[os.path.relpath(Path(o) / u, wurzel)] = None
        for n in namen:
            baum[os.path.relpath(Path(o) / n, wurzel)] = (Path(o) / n).read_bytes()
    return baum


def _trennzeit_stand(ort: Ort, rel: str, trennung: str) -> str:
    """Ein erfundener Scan mit dem Stand, den `aufbereiten` in der Trennzeit hinterliess (Teile, Bericht)."""
    ordner = ort.wurzel / rel.split("/", 1)[0]
    stand: dict = {"trennung": trennung, "trenn_naehte": [2]}
    if trennung == "getrennt":
        stand["trenn_ordner"] = "scan_0007-1a2b3c4d"
    elif trennung == "markiert":
        stand["trenn_grund"] = "zweifel"
    sha = ort.aufbereitet(rel, **stand)
    with auf.arbeitsort(ordner, ort.bereich):
        k = auf.kennung(ordner)
        teile = ort.bereich / "getrennt" / k / "scan_0007-1a2b3c4d"
        teile.mkdir(parents=True)
        for nr in (1, 2):
            pdf(teile / f"scan_0007-teil{nr}.pdf", textseite([f"Brief {nr}", f"Teil {nr}"]))
        zusammen = ort.bereich / "zusammengefuehrt" / k / "talblick-5e6f7a8b"
        zusammen.mkdir(parents=True)
        pdf(zusammen / "talblick-5e6f7a8b.pdf", textseite(["Zusammen", "Seite 1"]))
        gesamt = auf.lade_stand(ordner)
        for teil in sorted(teile.glob("*.pdf")):             # die Teile hatten einen eigenen Stand
            t_sha = auf.sha256_von(teil)
            gesamt["dokumente"][t_sha] = {**gesamt["dokumente"][sha], "pfad": teil.name, "trennung": "ganz"}
        if trennung == "zusammengefuehrt":
            for name in ("trennung", "trenn_naehte"):
                gesamt["dokumente"][sha].pop(name)
        gesamt["zusammenfuehren"] = {"abgelegt": ["talblick-5e6f7a8b"], "berichte": [
            {"status": "zusammengefuehrt", "grund": "", "kopf": "Talblick", "n": 1, "ordner": "talblick-5e6f7a8b",
             "fehlend": [], "doppelt": [], "ungelesen": False,
             "quellen": [{"sha": sha, "pfad": rel.split("/", 1)[1], "seiten": [[1, 1, False]]}]}]}
        auf.sichere_stand(ordner, gesamt)
    return sha


@pytest.mark.parametrize("trennung", ["getrennt", "zu_trennen", "markiert", "zusammengefuehrt"])
def test_frueher_getrennter_scan_wird_als_ein_dokument_benannt(ort, monkeypatch, capsys, trennung):
    """Tracer 03-05b: eine Datei ist ein Dokument; Zwischenstaende der Trennzeit bleiben liegen und stoeren nicht."""
    rel = f"{VERS}/scan_0007.pdf"
    (ort.wurzel / VERS).mkdir()
    pdf(ort.wurzel / rel, textseite(["Zwei", "Briefe"]), textseite(["im", "Scan"]))
    _trennzeit_stand(ort, rel, trennung)
    stand_vorher = (ort.bereich / "stand.json").read_bytes()
    baum_vorher = {name: _baum(ort.bereich / name) for name in TRENNZEIT}
    monkeypatch.setattr(lp, "frage", Gemma())
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", VERS) == 0
    (datei,) = (ort.bereich / aa.VORSCHLAEGE).glob("vorschlag-*.json")
    v = aa.lade_vorschlag(datei, ort.bereich)
    (gruppe,) = v["gruppen"]
    (schritt,) = gruppe["schritte"]
    assert gruppe["art"] == "ablegen"                     # seit 03-05d: eine Bewegung an den Soll-Ort
    assert (schritt["op"], schritt["alt"]) == ("verschiebe", rel)
    assert schritt["neu"] == f"{TB}/Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf"
    assert not set(v["kennzahl"]) & set(GRUPPENZAEHLER_ALT)
    assert not [k for k in v["kennzahl"] if k.startswith("quelle_")]
    capsys.readouterr()
    assert ort.main("benennen", str(ort.wurzel), "--ordner", VERS, "--sicherung", str(ort.sichere())) == 0
    aus = capsys.readouterr().out
    assert "getrennt=" not in aus and "teile=" not in aus and "zusammengefuehrt=" not in aus
    assert (ort.wurzel / schritt["neu"]).read_bytes() == (ort.sicherung / rel).read_bytes()
    assert not (ort.wurzel / rel).exists() and not (ort.wurzel / "99_Archiv").exists()
    for name in TRENNZEIT:                                  # liegengelassen: Bytes und Baum gleich
        assert _baum(ort.bereich / name) == baum_vorher[name], name
    jetzt = json.loads((ort.bereich / "stand.json").read_bytes())
    alt = json.loads(stand_vorher)
    assert jetzt.get("zusammenfuehren") == alt["zusammenfuehren"]
    for sha, e in alt["dokumente"].items():
        for schluessel in ("trennung", "trenn_ordner", "trenn_naehte", "trenn_grund"):
            assert jetzt["dokumente"][sha].get(schluessel) == e.get(schluessel)


# --- 03-05p Task 1: Datum zuerst (P-0) ------------------------------------------------------------------------------

BRIEFKOPF = "Talblick Energie AG\nMusterstrasse 1, 9999 Talhausen"


def test_gelesenes_datum_immer_im_namen(monkeypatch):
    """Ein gueltiges Datum im Feld steht im Namen, bei Abrechnungen hinter dem Zeitraum (03-05x, R20 aufgehoben);
    ein Jahr-Rest wird ersetzt."""
    monkeypatch.setattr(ab, "heute", lambda: HEUTE)
    felder = {**BRIEF, "datum": "20240131"}
    assert ab.datum_im_namen("Talblick-Police.pdf", felder, False) == "Talblick-Police-20240131.pdf"
    assert ab.datum_im_namen("Talblick-Police-2024.pdf", felder, False) == "Talblick-Police-20240131.pdf"
    assert ab.datum_im_namen("Talblick-Police-202401.pdf", felder, False) == "Talblick-Police-20240131.pdf"
    assert ab.datum_im_namen("Talblick-Police-20240131.pdf", felder, False) == "Talblick-Police-20240131.pdf"
    assert ab.datum_im_namen("Talblick-Steuer-2023.pdf", felder, False) == "Talblick-Steuer-2023-20240131.pdf"
    abrechnung = {**felder, "was_ist_es": "Rechnung", "zeitraum": "2024-01"}
    assert ab.datum_im_namen("Talblick-Rechnung-Januar-2024.pdf", abrechnung, True) == \
        "Talblick-Rechnung-Januar-2024-20240131.pdf"     # 03-05x: R20 aufgehoben (F-P1-Nachtrag)
    for ungueltig in ("unknown", "", "2024", "20240230", "20271231"):
        assert ab.datum_im_namen("Talblick-Police.pdf", {**felder, "datum": ungueltig}, False) == \
            "Talblick-Police.pdf"
    assert ab.datum_im_namen("", felder, False) == ""                            # kein Name: keiner aus dem Datum
    lang = "A" * 175 + ".pdf"
    assert ab.datum_im_namen(lang, felder, False).endswith("-20240131.pdf")
    assert len(ab.datum_im_namen(lang, felder, False)) <= 180


def test_ungelesenes_datum_nach_regel(monkeypatch):
    """Modell lieferte kein Datum, im Kopf steht das Briefdatum: die Regel setzt es, ohne Modellfrage."""
    monkeypatch.setattr(ab, "heute", lambda: HEUTE)
    monkeypatch.setattr(lp, "frage", lambda *_a: pytest.fail("kein Modellaufruf"))
    seiten = [(f"{BRIEFKOPF}\nTalhausen, 31. Januar 2024\nSehr geehrte Damen und Herren", "")]
    felder, name, was = ab.datum_nachtrag({**BRIEF, "datum": "unknown"}, "Talblick-Brief.pdf", seiten, "modell",
                                          False)
    assert (felder["datum"], name, was) == ("20240131", "Talblick-Brief-20240131.pdf", "regel")
    felder, name, was = ab.datum_nachtrag({**BRIEF, "datum": "2024"}, "Talblick-Brief-2024.pdf", seiten, "", False)
    assert (felder["datum"], name, was) == ("20240131", "Talblick-Brief-20240131.pdf", "regel")


def test_mehrere_daten_nicht_raten(monkeypatch):
    """Widersprechen sich gleich gute Daten oder gibt es nur freie, bleibt das Datum leer (nie raten)."""
    monkeypatch.setattr(ab, "heute", lambda: HEUTE)
    for text in ("Datum: 12.01.2024\nDatum: 13.01.2024", "Wir trafen uns am 12.01.2024 in Musterdorf",
                 "Zahlbar bis 06.03.2024\nGeburtsdatum 03.04.1980"):
        felder, name, was = ab.datum_nachtrag({**BRIEF, "datum": "unknown"}, "Talblick-Brief.pdf", [(text, "")],
                                              "modell", False)
        assert (felder["datum"], name, was) == ("unknown", "Talblick-Brief.pdf", ""), text


def test_datum_widerspruch_regel_gewinnt(monkeypatch):
    """Modell- und Regel-Datum verschieden: die Regel gilt, wenn das Modell-Datum nicht im Text steht; sonst bleibt
    das Feld und `widerspruch` wird gezaehlt."""
    monkeypatch.setattr(ab, "heute", lambda: HEUTE)
    text = f"{BRIEFKOPF}\nTalhausen, 31. Januar 2024\nzahlbar bis 06.03.2024"
    felder, name, was = ab.datum_nachtrag({**BRIEF, "datum": "20240215"}, "Talblick-Brief-20240215.pdf",
                                          [(text, "")], "modell", False)
    assert (felder["datum"], name, was) == ("20240131", "Talblick-Brief-20240131.pdf", "widerspruch_regel")
    felder, name, was = ab.datum_nachtrag({**BRIEF, "datum": "20240306"}, "Talblick-Brief-20240306.pdf",
                                          [(text, "")], "modell", False)
    assert (felder["datum"], name, was) == ("20240306", "Talblick-Brief-20240306.pdf", "widerspruch")
    felder, _name, was = ab.datum_nachtrag({**BRIEF, "datum": "20240306"}, "Talblick-Brief-20240306.pdf",
                                           [(text, "")], "regel", False)
    assert (felder["datum"], was) == ("20240306", "")                     # schon nach Regel: kein zweites Urteil


def test_datum_aus_bester_lesung(monkeypatch):
    """Quelle ist die in 05l gewaehlte Lesung: nach `verbessern` die Textschicht der aktiven Fassung zuerst."""
    monkeypatch.setattr(ab, "heute", lambda: HEUTE)
    alt, schicht = ["Text der Aufbereitung ohne Angabe"], [f"{BRIEFKOPF}\nTalhausen, 31. Januar 2024"]
    assert ab.lesung_fuer_datum(alt, schicht, verbessert=True) == [(schicht[0], alt[0])]
    assert ab.lesung_fuer_datum(alt, schicht, verbessert=False) == [(alt[0], schicht[0])]
    felder, _n, was = ab.datum_nachtrag({**BRIEF, "datum": "unknown"}, "Talblick-Brief.pdf",
                                        ab.lesung_fuer_datum(alt, schicht, True), "", False)
    assert (felder["datum"], was) == ("20240131", "regel")
    verlesen = ["Datum: 31.01.2023"]                                        # alte Lesung mit falscher Jahreszahl
    besser = ["Datum: 31.01.2024"]
    felder, _n, _w = ab.datum_nachtrag({**BRIEF, "datum": "unknown"}, "Talblick-Brief.pdf",
                                       ab.lesung_fuer_datum(verlesen, besser, True), "", False)
    assert felder["datum"] == "20240131"


def test_vorschlag_traegt_ungelesenes_datum_nach(ort, monkeypatch):
    """Ende zu Ende: uebernommener Name ohne Datum (Felder ohne Datum), Briefdatum im gespeicherten Text → der
    Vorschlag traegt es nach (Herkunft Regel), ohne Modellaufruf."""
    sha = ort.aufbereitet(f"{BANK}/scan_0001.pdf")
    (ort.bereich / "text" / f"{sha}.txt").write_text(f"{BRIEFKOPF}\nTalhausen, 31. Januar 2024\n{TEXT}",
                                                    encoding="utf-8")
    _phase02(ort, sha, felder=BRIEF | {"datum": "unknown"}, name="Talblick-Energie-AG-Brief-Kontoeroeffnung.pdf",
             vorschlag="Talblick-Energie-AG-Brief-Kontoeroeffnung.pdf",
             pruefung={"absender": "ja", "titel": "ja"}, gestrichen=[], zweiter_blick=True)
    gemma = Gemma()
    monkeypatch.setattr(lp, "frage", gemma)
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", BANK) == 0
    assert gemma.aufrufe == 0
    (gruppe,) = _vorschlag(ort)["gruppen"]
    schritt = gruppe["schritte"][0]
    assert schritt["neu"].endswith("/Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf"), schritt["neu"]
    assert schritt["zusatz"]["felder"]["datum"] == "20240131"
    assert schritt["zusatz"]["datum_nachtrag"] == "regel"


@pytest.mark.parametrize("regel", [
    'match: ungefaehr, absender: GeheimMuster',
    'match: regex, absender: "(GeheimMuster"',
    'match: fuzzy, absender: "  "',
    'match: any, absender: "-- ,"',
    'match: any, absender: GeheimMuster, titel: ""',
    'match: regex, absender: GeheimMuster, titel: "[GeheimTitel"',
])
def test_ungueltige_regel_bricht_ab(varia, monkeypatch, capsys, regel):
    """03-05h A-3: beim Laden geprueft, feste Meldung ohne Regeltext, Exit 2; nichts wird bewegt."""
    (varia.umzug / "zuordnung.yaml").write_text(
        f"struktur: [02_Bank]\nregeln:\n  - {{{regel}, art: \"*\", ordner: 02_Bank}}\n", encoding="utf-8")
    monkeypatch.setattr(lp, "frage", lambda *_a: pytest.fail("kein Modellaufruf"))
    for befehl in (["vorschlag", str(varia.wurzel), "--ordner", VARIA],
                   ["durchlauf", str(varia.wurzel), "--ordner", VARIA]):
        assert varia.main(*befehl) == 2
        aus = capsys.readouterr()
        text = aus.out + aus.err
        assert "die Regeln in zuordnung.yaml sind ungueltig (match oder titel)." in text
        assert "GeheimMuster" not in text and "GeheimTitel" not in text and "ungefaehr" not in text
    assert (varia.wurzel / VARIA / "scan_0009.pdf").is_file()
