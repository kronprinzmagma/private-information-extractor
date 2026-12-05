"""Eine Entscheidung fuer Name und Ort (Plan 03-05d, 03-SOLL 5.1, 5.3 und 7).

Nur erfundene Dateien in tmp und erfundene Eingaben. Das Modell ist ersetzt (`lokal_probe.frage` bzw. eine
uebergebene Modellwahl); der Kern `ablage_entscheidung` wird ohne Wurzel und ohne Arbeitsbereich aufgerufen.
"""

# ruff: noqa: F811 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import ast
import builtins
import datetime
import os
import sys
from pathlib import Path

import pytest

import ablage_anwenden as aa
import ablage_entscheidung as en
import lokal_probe as lp
from dok_namer import sender_key
from tests.test_ablage_benennen_vorschlag import BRIEF, JA, Gemma, Ort, _zustand, ort  # noqa: F401
from tests.test_lokal_aufbereiten import GEHEIM, pdf, textseite

PROJEKT = Path(__file__).resolve().parent.parent
HEUTE = datetime.date(2026, 11, 26)
VERS = f"04_Vers-{GEHEIM}"
WOHNEN = f"05_Wohnen-{GEHEIM}"
SEEBLICK = f"Seeblick {GEHEIM} AG"
SEEBLICK_ORDNER = f"Seeblick-{GEHEIM}-AG"
NAME = f"Seeblick-{GEHEIM}-AG-Brief-Kontoeroeffnung-20240131.pdf"
FELDER = {**BRIEF, "absender": SEEBLICK}
REGEL = f"regeln:\n  - {{absender: {SEEBLICK}, art: \"*\", ordner: {VERS}}}\n"
ORTE = ("99_Archiv", "01_Steuern", "98_Unklar")


class Ordnerfragen(Gemma):
    """Gemma, die zusaetzlich die Ordnerauftraege mitschreibt (Text des Auftrags)."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.auftraege: list[str] = []

    def __call__(self, prompt, bilder, schema):
        if schema is not lp.SCHEMA and schema is not lp.PRUEF_SCHEMA:
            self.auftraege.append(prompt)
        return super().__call__(prompt, bilder, schema)


def _zuordnung(o: Ort, text: str) -> None:
    o.umzug.mkdir(parents=True, exist_ok=True)
    (o.umzug / "zuordnung.yaml").write_text(text, encoding="utf-8")


def _vorschlaege(o: Ort) -> list[Path]:
    ordner = o.bereich / aa.VORSCHLAEGE
    return sorted(ordner.glob("vorschlag-*.json"), key=lambda p: p.stat().st_mtime_ns) if ordner.is_dir() else []


def _neuester(o: Ort) -> dict:
    return aa.lade_vorschlag(_vorschlaege(o)[-1], o.bereich)


def _ziele(v: dict) -> dict[str, str]:
    return {g["schritte"][0]["alt"]: g["schritte"][0]["neu"] for g in v["gruppen"]}


@pytest.fixture
def vers(ort):
    (ort.wurzel / VERS).mkdir()
    pdf(ort.wurzel / VERS / "scan_0001.pdf", textseite(["Seeblick", "Brief", "erfunden"]))
    _zuordnung(ort, REGEL)
    return ort


# --- Task 1: eine Bewegung, Nacharbeit zentral, Blattmodul -----------------------------------------------------

def test_eine_bewegung_benannt_und_abgelegt(vers, monkeypatch):
    """Tracer: ein Scan bekommt in einem Schritt Name und Ort; zweiter Vorschlag leer; zurueck bytegleich."""
    vers.aufbereitet(f"{VERS}/scan_0001.pdf")
    monkeypatch.setattr(lp, "frage", Gemma(FELDER))
    vorher = _zustand(vers.wurzel)
    assert vers.main("vorschlag", str(vers.wurzel), "--ordner", VERS) == 0
    (datei,) = _vorschlaege(vers)
    v = aa.lade_vorschlag(datei, vers.bereich)
    (gruppe,) = v["gruppen"]
    (schritt,) = gruppe["schritte"]
    ziel = f"{VERS}/{SEEBLICK_ORDNER}/{NAME}"
    assert (gruppe["art"], schritt["op"], schritt["grund"]) == ("ablegen", "verschiebe", "ablegen")
    assert (schritt["alt"], schritt["neu"]) == (f"{VERS}/scan_0001.pdf", ziel)
    z = schritt["zusatz"]
    assert z["grund_ort"] == "regel" and z["nacharbeit"] is None and z["ergebnis"] == "sicher"
    assert assert_keys(z, ("herkunft", "ergebnis", "gruende", "grund_ort", "nacharbeit", "indizien", "codestand"))
    assert vers.main("anwenden", str(datei), "--sicherung", str(vers.sichere())) == 0
    assert (vers.wurzel / ziel).read_bytes() == vorher[f"{VERS}/scan_0001.pdf"]
    assert vers.main("vorschlag", str(vers.wurzel), "--ordner", VERS) == 0
    assert len(_vorschlaege(vers)) == 1                     # ohne Aenderung: kein weiterer Vorschlag
    (journal,) = vers.umzug.glob("journal-*.jsonl")
    assert vers.main("zurueck", journal.name) == 0
    assert _zustand(vers.wurzel) == vorher


def assert_keys(d: dict, schluessel: tuple[str, ...]) -> bool:
    fehlen = [k for k in schluessel if k not in d]
    assert not fehlen, fehlen
    return True


def test_regel_ohne_modellfrage(vers, monkeypatch):
    _zuordnung(vers, f"struktur: [{VERS}, {WOHNEN}]\n" + REGEL)
    (vers.wurzel / WOHNEN).mkdir()
    vers.aufbereitet(f"{VERS}/scan_0001.pdf")
    gemma = Ordnerfragen(FELDER, ordner=WOHNEN)
    monkeypatch.setattr(lp, "frage", gemma)
    assert vers.main("vorschlag", str(vers.wurzel), "--ordner", VERS) == 0
    assert _ziele(_neuester(vers)) == {f"{VERS}/scan_0001.pdf": f"{VERS}/{SEEBLICK_ORDNER}/{NAME}"}
    assert gemma.auftraege == []                            # keine Ordnerfrage, kein Veto


def test_nacharbeit_zentral_mit_grund(vers, monkeypatch):
    pdf(vers.wurzel / VERS / "scan_0002.pdf", textseite(["Karte", "ohne", "Text"]))
    vers.aufbereitet(f"{VERS}/scan_0001.pdf")
    vers.aufbereitet(f"{VERS}/scan_0002.pdf", einteilung="sonstiges")        # nicht gewaehlt: nicht erkannt
    monkeypatch.setattr(lp, "frage", Gemma(FELDER, {**JA, "absender": "unsicher"}))
    assert vers.main("vorschlag", str(vers.wurzel), "--ordner", VERS) == 0
    v = _neuester(vers)
    assert _ziele(v) == {f"{VERS}/scan_0001.pdf": f"98_Unklar/unsicher/{NAME}",
                         f"{VERS}/scan_0002.pdf": "98_Unklar/nicht_erkannt/scan_0002.pdf"}
    nacharbeit = {g["schritte"][0]["alt"]: g["schritte"][0]["zusatz"]["nacharbeit"] for g in v["gruppen"]}
    assert nacharbeit == {f"{VERS}/scan_0001.pdf": "unsicher", f"{VERS}/scan_0002.pdf": "nicht_erkannt"}
    assert {g["art"] for g in v["gruppen"]} == {"ablegen"}
    assert not any("_unsicher" in z or "_nicht-erkannt" in z for z in _ziele(v).values())
    # ohne Absender (Name sicher): Nacharbeit mit eigenem Grund, rein ueber den Kern
    karte = {"was_ist_es": "Geburtstagskarte", "gruppe": "erinnerung", "absender": "", "titel": "",
             "person": "Anna Beispiel", "datum": "2024-01-31", "zeitraum": ""}
    e = en.Eingabe("d1", f"{VERS}/scan_0003.pdf", "Geburtstagskarte-Anna-Beispiel-20240131.pdf", "sicher", karte)
    (ergebnis,) = en.entscheide_alle([e], en.regeln_aus([e], []), lambda _e, _i: VERS, ORTE, {}, HEUTE).values()
    assert ergebnis.soll == "98_Unklar/ohne_absender/Geburtstagskarte-Anna-Beispiel-20240131.pdf"
    assert ergebnis.nacharbeit == "ohne_absender" and "ohne_absender" in en.NACHARBEIT_GRUENDE
    assert set(en.NACHARBEIT_GRUENDE) >= {"unsicher", "nicht_erkannt", "widerspruch", "ohne_absender",
                                          "ohne_modell", "fehler"}
    assert en.nacharbeit_ziel("98_Unklar", "unsicher", "x.pdf") == "98_Unklar/unsicher/x.pdf"


def test_alter_sonderordner_wird_entschieden(vers, monkeypatch):
    (vers.wurzel / VERS / "_unsicher").mkdir()
    pdf(vers.wurzel / VERS / "_unsicher" / "scan_0005.pdf", textseite(["alter", "Sonderordner"]))
    vers.aufbereitet(f"{VERS}/_unsicher/scan_0005.pdf")
    monkeypatch.setattr(lp, "frage", Gemma(FELDER))
    datei, kennzahl = __import__("ablage_benennen").vorschlag(vers.wurzel, VERS, vers.basis, vers.umzug)
    assert datei is not None and kennzahl["schon_platziert"] == 0
    assert _ziele(_neuester(vers)) == {f"{VERS}/_unsicher/scan_0005.pdf": f"{VERS}/{SEEBLICK_ORDNER}/{NAME}"}


def test_entscheide_ohne_dateisystem(monkeypatch):
    def verboten(*_a, **_k):
        raise AssertionError("Dateisystem gelesen")

    for modul, name in ((builtins, "open"), (os, "stat"), (os, "lstat"), (os, "scandir"), (os, "listdir")):
        monkeypatch.setattr(modul, name, verboten)
    eingaben = [
        en.Eingabe("d1", "Ablage-erfunden/scan_1.pdf", NAME, "sicher", FELDER, schluessel=(sender_key(SEEBLICK), "")),
        en.Eingabe("d2", "Ablage-erfunden/scan_2.pdf", "Talblick-Brief-20240131.pdf", "sicher", BRIEF,
                   schluessel=(sender_key(BRIEF["absender"]), "")),
    ]
    regeln = en.regeln_aus(eingaben, [(sender_key(SEEBLICK), "*", "04_Vers")])
    gefragt = []
    ergebnis = en.entscheide_alle(eingaben, regeln, lambda e, _i: (gefragt.append(e.dokument), "05_Wohnen")[1],
                                  ORTE, {}, HEUTE)
    assert ergebnis["d1"].soll == f"04_Vers/{SEEBLICK_ORDNER}/{NAME}" and ergebnis["d1"].grund_ort == "regel"
    assert ergebnis["d2"].soll == "05_Wohnen/Talblick-Energie-AG/Talblick-Brief-20240131.pdf"
    assert ergebnis["d2"].grund_ort == "modell" and gefragt == ["d2"]
    assert ergebnis["d1"].absenderordner == SEEBLICK_ORDNER and ergebnis["d1"].jahr is None


def test_entscheidung_ist_blattmodul():
    baum = ast.parse((PROJEKT / "ablage_entscheidung.py").read_text(encoding="utf-8"))
    module = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Import):
            module |= {a.name.split(".")[0] for a in knoten.names}
        elif isinstance(knoten, ast.ImportFrom) and knoten.module:
            module.add(knoten.module.split(".")[0])
    erlaubt = (set(sys.stdlib_module_names) - {"os", "pathlib", "shutil", "glob", "io", "sqlite3", "subprocess"}) \
        | {"__future__", "dok_namer", "lokal_datum"}
    assert module <= erlaubt, module - erlaubt
    assert not [m for m in module if m.startswith(("ablage_", "lokal_probe", "lokal_aufbereiten"))]


# --- Task 2: Quellen nach SOLL 5.1, Indizien und Gegenprobe ---------------------------------------------------------

BERG = f"Bergblick {GEHEIM} Treuhand AG"
BERG_ORDNER = f"Bergblick-{GEHEIM}-Treuhand-AG"
BERG_FELDER = {**BRIEF, "absender": BERG, "was_ist_es": "Abrechnung", "titel": "Mandat"}
BERG_KEY = (sender_key(BERG), "abrechnung")


class Modell:
    """Modellwahl-Attrappe fuer den Kern: feste Antwort, zaehlt Aufrufe und merkt sich die Indizien."""

    def __init__(self, antwort: str | None) -> None:
        self.antwort, self.gefragt, self.indizien = antwort, [], {}

    def __call__(self, e, indizien):
        self.gefragt.append(e.dokument)
        self.indizien[e.dokument] = indizien
        return self.antwort


def _neu(nr: int = 0, **anders) -> en.Eingabe:
    """Das zu entscheidende Dokument (noch im Eingang `00_Inbox`)."""
    return en.Eingabe(f"neu{nr}", f"00_Inbox/scan_{nr}.pdf", f"Bergblick-Abrechnung-{nr}.pdf", "sicher",
                      BERG_FELDER, schluessel=BERG_KEY, **anders)


def _andere(ordner: str, n: int, start: int = 0, **anders) -> list[en.Eingabe]:
    """n andere, schon benannte Dokumente gleichen Absenders und gleicher Art (nur Lernbasis)."""
    return [en.Eingabe(f"alt{start + i}", f"{ordner}/{BERG_ORDNER}/a{start + i}.pdf", f"a{start + i}.pdf", "sicher",
                       BERG_FELDER, schluessel=BERG_KEY, kandidat=False, **anders) for i in range(n)]


def _korrigiert(ordner: str, n: int, start: int = 0) -> list[en.Eingabe]:
    return _andere(ordner, n, start, bestaetigt={"themenordner": ordner, "ort": f"{ordner}/{BERG_ORDNER}"},
                   korrigiert=frozenset({"themenordner", "ort"}), bestandsort=ordner)


def _bestaetigt(ordner: str, n: int, start: int = 0) -> list[en.Eingabe]:
    return _andere(ordner, n, start, bestaetigt={"themenordner": ordner, "ort": f"{ordner}/{BERG_ORDNER}"},
                   bestandsort=ordner)


def _bestand(ordner: str, n: int, start: int = 0) -> list[en.Eingabe]:
    return _andere(ordner, n, start, bestandsort=ordner)


def _entscheide(eingaben: list[en.Eingabe], modell: Modell, yaml_regeln=()) -> en.Entscheidung:
    regeln = en.regeln_aus(eingaben, list(yaml_regeln))
    ergebnis = en.entscheide_alle(eingaben, regeln, modell, ORTE, {}, HEUTE)
    (kandidat,) = [e for e in eingaben if e.kandidat]
    return ergebnis[kandidat.dokument]


def test_rangfolge_regel_vor_allem():
    modell = Modell("07_Kinder")
    basis = [*_korrigiert("05_Wohnen", 2), *_bestaetigt("06_Arbeit", 2, 10), *_bestand("08_Auto", 3, 20)]
    ent = _entscheide([_neu(), *basis], modell, [(BERG_KEY[0], "*", "02_Bank")])
    assert (ent.themenordner, ent.grund_ort, ent.nacharbeit) == ("02_Bank", "regel", None)
    assert ent.soll == f"02_Bank/{BERG_ORDNER}/Bergblick-Abrechnung-0.pdf" and modell.gefragt == []
    zwei = _entscheide([_neu(), *basis], modell, [(BERG_KEY[0], "*", "02_Bank"), (BERG_KEY[0], "abrechnung", "05_X")])
    assert (zwei.nacharbeit, zwei.soll) == ("widerspruch", "98_Unklar/widerspruch/Bergblick-Abrechnung-0.pdf")
    # Korrekturen vor bestaetigten Dokumenten, bestaetigte vor dem Modell
    ent = _entscheide([_neu(), *_korrigiert("05_Wohnen", 2), *_bestaetigt("06_Arbeit", 3, 10)], modell)
    assert (ent.themenordner, ent.grund_ort) == ("05_Wohnen", "korrektur") and modell.gefragt == []
    ent = _entscheide([_neu(), *_bestaetigt("06_Arbeit", 2), *_bestand("08_Auto", 5, 10)], modell)
    assert (ent.themenordner, ent.grund_ort) == ("06_Arbeit", "bestaetigt") and modell.gefragt == []


def test_korrektur_ohne_gegenstimme_ist_regel():
    """Seit 03-05n (N-6, «selbst korrigieren»): schon eine aktive Korrektur ohne Gegenstimme ist Regel."""
    modell = Modell("06_Arbeit")
    eine = _entscheide([_neu(), *_korrigiert("05_Wohnen", 1)], modell)
    assert (eine.themenordner, eine.grund_ort) == ("05_Wohnen", "korrektur") and modell.gefragt == []
    modell = Modell("06_Arbeit")
    zwei = _entscheide([_neu(), *_korrigiert("05_Wohnen", 2)], modell)
    assert (zwei.themenordner, zwei.grund_ort) == ("05_Wohnen", "korrektur") and modell.gefragt == []
    for reihenfolge in (1, -1):                         # nie «die juengste gewinnt»: Reihenfolge egal
        basis = [*_korrigiert("05_Wohnen", 2), *_korrigiert("06_Arbeit", 1, 10)][::reihenfolge]
        gegen = _entscheide([_neu(), *basis], Modell("05_Wohnen"))
        assert (gegen.nacharbeit, gegen.themenordner) == ("widerspruch", None)
        assert gegen.soll == "98_Unklar/widerspruch/Bergblick-Abrechnung-0.pdf"


def test_bestaetigte_dokumente_entscheiden():
    modell = Modell(None)
    ent = _entscheide([_neu(), *_bestaetigt("05_Wohnen", 2)], modell)
    assert (ent.themenordner, ent.grund_ort, ent.nacharbeit) == ("05_Wohnen", "bestaetigt", None)
    assert modell.gefragt == []
    allein = _entscheide([_neu(), *_bestaetigt("05_Wohnen", 1)], modell)
    assert (allein.themenordner, allein.nacharbeit) == (None, "ohne_modell") and modell.gefragt == ["neu0"]
    # ein Etikett in der Nacharbeit lehrt nichts (nur Themenordner zaehlen)
    unklar = _andere("98_Unklar", 2, bestaetigt={"themenordner": "98_Unklar"})
    regeln = en.regeln_aus([_neu(), *unklar], [], erlaubt=lambda o: o != "98_Unklar")
    assert not regeln.bestaetigt


def test_bestand_nur_indiz():
    allein = _neu(bestandsort="02_Bank")                # 1/1: das Dokument selbst liegt dort
    ent = _entscheide([allein], Modell(None))
    assert (ent.nacharbeit, ent.soll) == ("ohne_modell", "98_Unklar/ohne_modell/Bergblick-Abrechnung-0.pdf")
    modell = Modell("02_Bank")
    ent = _entscheide([_neu(), *_bestand("02_Bank", 3)], modell)
    assert (ent.themenordner, ent.grund_ort) == ("02_Bank", "modell") and modell.gefragt == ["neu0"]
    assert modell.indizien["neu0"]["02_Bank"] == {"bestaetigt": 0, "bestand": 3, "absender": 3}
    ent = _entscheide([_neu(), *_bestand("02_Bank", 1), *_bestand("05_Wohnen", 1, 10)], Modell("05_Wohnen"))
    assert (ent.themenordner, ent.grund_ort) == ("05_Wohnen", "modell")


def test_modell_gegen_klare_mehrheit_ist_widerspruch():
    for basis in (_bestand("05_Wohnen", 2), [*_bestand("05_Wohnen", 2), *_bestand("02_Bank", 1, 10)]):
        ent = _entscheide([_neu(), *basis], Modell("02_Bank"))
        assert (ent.nacharbeit, ent.themenordner, ent.grund_ort) == ("widerspruch", None, "")
    # nicht klar: 1/1 und 3:2 (unter 2/3) lassen das Modell entscheiden
    for basis in (_bestand("05_Wohnen", 1), [*_bestand("05_Wohnen", 3), *_bestand("02_Bank", 2, 10)]):
        ent = _entscheide([_neu(), *basis], Modell("02_Bank"))
        assert (ent.themenordner, ent.grund_ort) == ("02_Bank", "modell")
    assert (en.KORREKTUR_MIN, en.BESTAETIGT_MIN, en.BESTAND_MIN) == (1, 2, 2)      # KORREKTUR_MIN: 03-05n N-6


def _berg(o: Ort, rel: str, struktur: list[str]) -> None:
    (o.wurzel / rel).parent.mkdir(parents=True, exist_ok=True)
    pdf(o.wurzel / rel, textseite(["Bergblick", rel.rsplit("/", 1)[-1], "erfunden"]))
    o.aufbereitet(rel)
    _zuordnung(o, f"struktur: [{', '.join(struktur)}]\n")


def test_steuerwort_kein_nacharbeitsgrund(ort, monkeypatch):
    arbeit = f"06_Arbeit-{GEHEIM}"
    _berg(ort, f"{arbeit}/scan_0001.pdf", [arbeit, WOHNEN])
    lohn = {**BERG_FELDER, "was_ist_es": "Lohnausweis", "titel": "Lohnausweis 2023"}
    monkeypatch.setattr(lp, "frage", Ordnerfragen(lohn, ordner=arbeit))
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", arbeit) == 0
    (gruppe,) = _neuester(ort)["gruppen"]
    s = gruppe["schritte"][0]
    assert s["neu"].startswith(f"{arbeit}/{BERG_ORDNER}/") and "Lohnausweis" in s["neu"]
    assert (s["zusatz"]["grund_ort"], s["zusatz"]["nacharbeit"]) == ("modell", None)
    assert s["zusatz"]["indizien"] == {arbeit: {"bestaetigt": 0, "bestand": 1, "absender": 1}}


def test_auftrag_mit_indizien_ohne_namen(ort, monkeypatch):
    for nr in (1, 2, 3):
        _berg(ort, f"{WOHNEN}/{BERG_ORDNER}/abrechnung-{nr}.pdf", [BANK_, WOHNEN])
    monkeypatch.setattr(lp, "frage", Gemma(BERG_FELDER, ordner=WOHNEN))
    assert ort.main("benennen", str(ort.wurzel), "--ordner", WOHNEN, "--sicherung", str(ort.sichere())) == 0
    _berg(ort, f"{BANK_}/scan_0007.pdf", [BANK_, WOHNEN])
    gemma = Ordnerfragen(BERG_FELDER, ordner=BANK_)
    monkeypatch.setattr(lp, "frage", gemma)
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", BANK_) == 0
    (auftrag,) = gemma.auftraege
    assert f"{WOHNEN}: bestaetigt 0, Bestand 3, Absender 3" in auftrag
    assert f"{BANK_}: bestaetigt 0, Bestand 1, Absender 1" in auftrag
    assert ".pdf" not in auftrag and "scan_" not in auftrag and "abrechnung-" not in auftrag
    (gruppe,) = _neuester(ort)["gruppen"]
    assert gruppe["schritte"][0]["zusatz"]["nacharbeit"] == "widerspruch"      # 3 von 4 dort, Modell anders
    for name in ("ordnerwahl", "_je_dokument", "zielpfad", "gelernte_regeln"):
        assert not hasattr(__import__("ablage_benennen"), name), name


def test_eingaben_aus_sicht_korrekturen_aus_dem_finder(ort, monkeypatch):
    """Zwei Finder-Verschiebungen vom Nutzer werden zur Regel fuer das naechste Dokument gleicher Art."""
    for nr in (1, 2):
        _berg(ort, f"{BANK_}/scan_000{nr}.pdf", [BANK_, WOHNEN])
    monkeypatch.setattr(lp, "frage", Gemma(BERG_FELDER, ordner=BANK_))
    assert ort.main("benennen", str(ort.wurzel), "--ordner", BANK_, "--sicherung", str(ort.sichere())) == 0
    (ort.wurzel / WOHNEN).mkdir()
    for datei in sorted((ort.wurzel / BANK_ / BERG_ORDNER).glob("*.pdf")):
        os.rename(datei, ort.wurzel / WOHNEN / datei.name)                     # Der Nutzer verschiebt im Finder
    _berg(ort, f"{BANK_}/scan_0003.pdf", [BANK_, WOHNEN])
    gemma = Ordnerfragen(BERG_FELDER, ordner=BANK_)
    monkeypatch.setattr(lp, "frage", gemma)
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", BANK_) == 0
    (gruppe,) = _neuester(ort)["gruppen"]
    s = gruppe["schritte"][0]
    assert s["neu"].startswith(f"{WOHNEN}/{BERG_ORDNER}/") and s["zusatz"]["grund_ort"] == "korrektur"
    assert gemma.auftraege == []
    import ablage_benennen as ab
    import ablage_ereignisse as ae

    sicht = ae.Sicht(ae.lies(ort.bereich)[0])
    eingaben = ab.eingaben_aus_sicht(sicht, ("99_Archiv", "01_Steuern", "98_Unklar"), [BANK_, WOHNEN])
    verschoben = [e for e in eingaben.values() if e.pfad.startswith(f"{WOHNEN}/")]
    assert len(verschoben) == 2 and all(e.korrigiert >= {"themenordner"} for e in verschoben)
    assert {e.bestandsort for e in verschoben} == {WOHNEN} and not any(e.kandidat for e in verschoben)
    assert en.regeln_aus(eingaben.values(), []).korrekturen[BERG_KEY] == {WOHNEN: 2}


BANK_ = f"02_Bank-{GEHEIM}"


# --- Task 3: Schutz je Feld (5.3), Sammlungen (.fest), einordnen wendet nicht mehr an --------------------------------

def _ein(**anders) -> en.Eingabe:
    werte = {"dokument": "d", "pfad": f"{WOHNEN}/Privat/scan_0001.pdf", "name": "Neu-20240131.pdf",
             "urteil": "sicher", "felder": BERG_FELDER, "schluessel": BERG_KEY} | anders
    return en.Eingabe(**werte)


def _allein(e: en.Eingabe, yaml_regeln=((BERG_KEY[0], "*", "02_Bank"),)) -> en.Entscheidung:
    return en.entscheide_alle([e], en.regeln_aus([e], list(yaml_regeln)), Modell("07_Kinder"), ORTE, {}, HEUTE)["d"]


def test_name_bestaetigt_ort_frei(ort, monkeypatch):
    ent = _allein(_ein(urteil="unsicher", bestaetigt={"name": "Nutzer-Name-20240131.pdf"}))
    assert ent.soll == f"02_Bank/{BERG_ORDNER}/Nutzer-Name-20240131.pdf" and ent.geschuetzt == {"name"}
    assert (ent.grund_ort, ent.nacharbeit) == ("regel", None)
    # Im Vorschlag: Der Nutzer benennt einen Scan im Finder um; die Regel ordnet ihn trotzdem ein, der Name bleibt.
    um_ = __import__("ablage_umzug")
    um_.binde_umzug(um_._arbeit(ort.umzug), ort.wurzel)
    um_.inventar(ort.wurzel, ort.umzug)
    __import__("ablage_ereignisse").nachtragen(ort.bereich, ort.umzug)
    os.rename(ort.wurzel / BANK_ / "scan_0001.pdf", ort.wurzel / BANK_ / "Nutzer-Brief-20240131.pdf")
    ort.aufbereitet(f"{BANK_}/Nutzer-Brief-20240131.pdf")
    monkeypatch.setattr(lp, "frage", Gemma())
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", BANK_) == 0
    (gruppe,) = _neuester(ort)["gruppen"]
    assert gruppe["schritte"][0]["neu"] == f"{BANK_}/Talblick-Energie-AG/Nutzer-Brief-20240131.pdf"
    assert gruppe["schritte"][0]["zusatz"]["herkunft"] == "nutzer"          # bleibt Nutzer-Name (kein Werkzeugname)


def test_ort_bestaetigt_name_frei(ort, monkeypatch):
    ent = _allein(_ein(bestaetigt={"themenordner": WOHNEN, "ort": f"{WOHNEN}/Privat"}))
    assert ent.soll == f"{WOHNEN}/Privat/Neu-20240131.pdf"
    assert ent.geschuetzt == {"themenordner", "ort"} and ent.grund_ort == "geschuetzt"
    # Im Vorschlag: Der Nutzer verschiebt einen Scan im Finder nach WOHNEN; er bekommt dort seinen Namen, gegen die Regel.
    (ort.wurzel / WOHNEN).mkdir()
    um_ = __import__("ablage_umzug")
    um_.binde_umzug(um_._arbeit(ort.umzug), ort.wurzel)
    um_.inventar(ort.wurzel, ort.umzug)
    __import__("ablage_ereignisse").nachtragen(ort.bereich, ort.umzug)
    os.rename(ort.wurzel / BANK_ / "scan_0001.pdf", ort.wurzel / WOHNEN / "scan_0001.pdf")
    ort.aufbereitet(f"{WOHNEN}/scan_0001.pdf")
    monkeypatch.setattr(lp, "frage", Gemma())
    assert ort.main("vorschlag", str(ort.wurzel), "--ordner", WOHNEN) == 0
    (gruppe,) = _neuester(ort)["gruppen"]
    s = gruppe["schritte"][0]
    assert s["neu"] == f"{WOHNEN}/Talblick-Energie-AG-Brief-Kontoeroeffnung-20240131.pdf"
    assert s["zusatz"]["grund_ort"] == "geschuetzt"


def test_beides_bestaetigt_keine_gruppe(ort, monkeypatch):
    jetzt = f"{WOHNEN}/Nutzer-20240131.pdf"
    ent = _allein(_ein(pfad=jetzt, bestaetigt={"name": "Nutzer-20240131.pdf", "themenordner": WOHNEN, "ort": WOHNEN}))
    assert (ent.soll, ent.grund_ort, ent.geschuetzt) == (jetzt, "geschuetzt", {"name", "themenordner", "ort"})
    # Im Vorschlag: benannt und abgelegt, dann vom Nutzer umbenannt und verschoben → bleibt, keine Gruppe.
    ort.aufbereitet(f"{BANK_}/scan_0001.pdf")
    monkeypatch.setattr(lp, "frage", Gemma())
    assert ort.main("benennen", str(ort.wurzel), "--ordner", BANK_, "--sicherung", str(ort.sichere())) == 0
    (ort.wurzel / WOHNEN).mkdir()
    (abgelegt,) = (ort.wurzel / BANK_ / "Talblick-Energie-AG").glob("*.pdf")
    os.rename(abgelegt, ort.wurzel / jetzt)
    anzahl = len(_vorschlaege(ort))
    datei, kennzahl = __import__("ablage_benennen").vorschlag(ort.wurzel, WOHNEN, ort.basis, ort.umzug)
    assert datei is None and len(_vorschlaege(ort)) == anzahl and kennzahl["unveraendert"] == 1
    assert (ort.wurzel / jetzt).is_file()


def test_fest_haelt_alles(ort, monkeypatch):
    ent = _allein(_ein(fest=True, urteil="unsicher"))
    assert (ent.soll, ent.grund_ort, ent.nacharbeit) == (f"{WOHNEN}/Privat/scan_0001.pdf", "fest", None)
    sammlung = ort.wurzel / BANK_ / "Sammlung"
    sammlung.mkdir()
    pdf(sammlung / "scan_0002.pdf", textseite(["Sammlung", "fest"]))
    (sammlung / ".fest").write_bytes(b"")
    ort.aufbereitet(f"{BANK_}/Sammlung/scan_0002.pdf")
    ort.aufbereitet(f"{BANK_}/scan_0001.pdf")
    (ort.wurzel / BANK_ / "Talblick-Energie-AG").mkdir()
    (ort.wurzel / BANK_ / "Talblick-Energie-AG" / ".fest").write_bytes(b"")     # Ziel fest: auch nicht hinein
    gemma = Gemma()
    monkeypatch.setattr(lp, "frage", gemma)
    vorher = _zustand(ort.wurzel)
    datei, kennzahl = __import__("ablage_benennen").vorschlag(ort.wurzel, BANK_, ort.basis, ort.umzug)
    assert datei is None and (kennzahl["fest"], kennzahl["ziel_fest"]) == (1, 1)
    assert gemma.aufrufe == 2                                   # nur der Scan ausserhalb der Sammlung
    assert _zustand(ort.wurzel) == vorher
    # Ein Symlink `.fest` gilt nicht.
    (ort.wurzel / BANK_ / "Talblick-Energie-AG" / ".fest").unlink()
    (ort.wurzel / BANK_ / "Talblick-Energie-AG" / ".fest").symlink_to(ort.tmp / "freigabe.yaml")
    (sammlung / ".fest").unlink()
    (sammlung / ".fest").symlink_to(ort.tmp / "freigabe.yaml")
    datei, kennzahl = __import__("ablage_benennen").vorschlag(ort.wurzel, BANK_, ort.basis, ort.umzug)
    assert datei is not None and (kennzahl["fest"], kennzahl["ziel_fest"]) == (0, 0)
    assert len(_neuester(ort)["gruppen"]) == 2


def test_ort_bestaetigt_unsicher_bleibt_am_ort():
    ent = _allein(_ein(urteil="unsicher", bestaetigt={"themenordner": WOHNEN, "ort": f"{WOHNEN}/Privat"}))
    assert ent.soll == f"{WOHNEN}/Privat/Neu-20240131.pdf" and ent.nacharbeit == "unsicher"
    assert not ent.soll.startswith("98_Unklar/")
    erkannt = _allein(_ein(urteil="nicht_erkannt", name="", bestaetigt={"themenordner": WOHNEN,
                                                                      "ort": f"{WOHNEN}/Privat"}))
    assert erkannt.soll == f"{WOHNEN}/Privat/scan_0001.pdf" and erkannt.nacharbeit == "nicht_erkannt"


def test_einordnen_wendet_nicht_mehr_an(ort, capsys):
    """Seit 03-05g gibt es den Befehl nicht mehr (ein Entscheidungsweg): unbekannter Befehl, Exit 2, nichts bewegt."""
    vorher = _zustand(ort.wurzel)
    for argv in (("--sicherung", str(ort.sichere())), ("--nur-vorschlag",)):
        with pytest.raises(SystemExit) as fehler:
            ort.main("einordnen", str(ort.wurzel), *argv)
        assert fehler.value.code == 2
    capsys.readouterr()
    assert _zustand(ort.wurzel) == vorher and not list(ort.umzug.glob("journal-*.jsonl"))


# --- 03-05v Task 1: keine Jahresordner (Entscheid 2026-11-30) ---------------------------------------------------
#
# Ersetzt die Tests aus 03-05p Task 2: `test_schwelle_aus_korrekturen`, `test_jahresordner_ab_20_gespeichert` und
# `test_vorschlag_speichert_jahresordner_ab_schwelle` entfallen (keine Schwelle, kein Ereignis `jahresordner` mehr);
# `test_jahresordner_bleibt`, `test_jahresordner_fuer_neues_dokument`, `test_jahresordner_je_firma_mit_alias` und
# `test_entscheide_alle_reicht_jahresordner_durch` gehen in `test_alter_entscheid_ohne_wirkung` auf (gleiche Lage,
# Erwartung jetzt ohne Jahr).

def _firma(n: int, jahr: str = "2023", ordner: str = VERS, form: str = SEEBLICK_ORDNER, start: int = 0) -> dict:
    return {f"d{i:03d}": (ordner, form, f"x{i:03d}.pdf", {**FELDER, "datum": f"{jahr}0315"}, False)
            for i in range(start, start + n)}


ENTSCHEID = {"themenordner": VERS, "absenderordner": SEEBLICK_ORDNER, "absender_id": "id-seeblick", "wie": "nutzer"}


def test_ort_ohne_jahr_auch_ueber_alter_schwelle():
    """25 Dokumente einer Firma (frueher ueber der Schwelle 20): jedes Soll `<T>/<A>/<Name>`, ohne Jahr."""
    orte = en.ort_form(_firma(25), HEUTE)
    assert {k: v for k, v in orte.items()} == {
        k: (f"{VERS}/{SEEBLICK_ORDNER}/x{int(k[1:]):03d}.pdf", None, False) for k in _firma(25)}
    for name in ("JAHR_AB", "GROESSEN", "schwelle_erreicht", "jahr_ab_aus_zaehlung", "_entschieden"):
        assert not hasattr(en, name), name
    assert en.jahr_von({**FELDER, "datum": "20240131"}, HEUTE) == "2024"            # Dokumentjahr bleibt


def test_alter_entscheid_ohne_wirkung():
    """Ein gespeicherter Entscheid `jahresordner` (05p, wie nutzer) aendert kein Ziel mehr, auch per Absender-ID."""
    e = en.Eingabe("d1", "Ablage-erfunden/scan_1.pdf", NAME, "sicher", FELDER, schluessel=(sender_key(SEEBLICK), ""))
    e.absender_id = "id-seeblick"
    regeln = en.regeln_aus([e], [(sender_key(SEEBLICK), "*", VERS)])
    ergebnis = en.entscheide_alle([e], regeln, lambda *_a: None, ORTE, {}, HEUTE)
    assert ergebnis["d1"].soll == f"{VERS}/{SEEBLICK_ORDNER}/{NAME}"
    assert (ergebnis["d1"].jahr, ergebnis["d1"].ohne_jahr) == (None, False)
    import inspect
    for funktion in (en.entscheide_alle, en.ort_form):
        parameter = inspect.signature(funktion).parameters
        assert not {"jahresordner", "jahr_ab", "schwelle_neu", "liegend"} & set(parameter), funktion
    assert ENTSCHEID["wie"] in __import__("ablage_ereignisse").JAHRESORDNER_WIE      # alte Art bleibt lesbar


def test_bestaetigter_ort_ohne_jahresteil():
    """des Nutzers bestaetigter Ort `<T>/<A>/2024` gilt als `<T>/<A>`; im Steuerordner bleibt er, wie er ist."""
    e = en.Eingabe("d1", f"{VERS}/{SEEBLICK_ORDNER}/2024/scan_1.pdf", NAME, "sicher", FELDER,
                   bestaetigt={"ort": f"{VERS}/{SEEBLICK_ORDNER}/2024"}, schluessel=(sender_key(SEEBLICK), ""))
    s = en.Eingabe("d2", "01_Steuern/2024/scan_2.pdf", NAME, "sicher", FELDER, bestaetigt={"ort": "01_Steuern/2024"},
                   schluessel=(sender_key(SEEBLICK), ""))
    ergebnis = en.entscheide_alle([e, s], en.regeln_aus([e, s], []), lambda *_a: None, ORTE, {}, HEUTE)
    assert ergebnis["d1"].soll == f"{VERS}/{SEEBLICK_ORDNER}/{NAME}" and ergebnis["d1"].grund_ort == "geschuetzt"
    assert ergebnis["d2"].soll == f"01_Steuern/2024/{NAME}" and ergebnis["d2"].grund_ort == "geschuetzt"


def test_ohne_jahresordner():
    steuer = "01_Steuern"
    assert en.ohne_jahresordner(f"{VERS}/A/2024", steuer) == f"{VERS}/A"
    assert en.ohne_jahresordner(f"{VERS}/A/1999", steuer) == f"{VERS}/A"
    assert en.ohne_jahresordner(f"{VERS}/A", steuer) == f"{VERS}/A"
    assert en.ohne_jahresordner(f"{VERS}/2024", steuer) == f"{VERS}/2024"            # direkt: kein Absenderordner
    assert en.ohne_jahresordner(f"{steuer}/2024", steuer) == f"{steuer}/2024"
    assert en.ohne_jahresordner(f"{steuer}/A/2024", steuer) == f"{steuer}/A/2024"    # Steuerordner unberuehrt
    assert en.ohne_jahresordner(f"{VERS}/A/2024x", steuer) == f"{VERS}/A/2024x"
    assert en.ohne_jahresordner(f"{VERS}/A/B/2024", steuer) == f"{VERS}/A/B/2024"    # vierte Ebene
    assert en.ohne_jahresordner(f"{VERS}/A/2024/x.pdf", steuer) == f"{VERS}/A/x.pdf"  # wie `ats._ohne_jahr`
    assert en.ohne_jahresordner("", steuer) == ""
    assert en.LOGIK_ORT >= 4                              # 03-05x: 5 (Zeitraum und Datum im Namen)


def test_kein_jahresordner_ereignis_mehr(vers, monkeypatch):
    """Die Stufe entscheidung schreibt nie mehr `jahresordner`, auch bei 20 Dokumenten einer Firma; Ziele ohne Jahr."""
    for i in range(2, 21):
        pdf(vers.wurzel / VERS / f"scan_{i:04d}.pdf", textseite(["Seeblick", "Brief", f"erfunden{i}"]))
    for i in range(1, 21):
        vers.aufbereitet(f"{VERS}/scan_{i:04d}.pdf")
    monkeypatch.setattr(lp, "frage", Gemma(FELDER))
    assert vers.main("vorschlag", str(vers.wurzel), "--ordner", VERS) == 0
    assert vers.ereignisse("jahresordner") == []
    ziele = list(_ziele(_neuester(vers)).values())
    assert len(ziele) == 20 and all(z.count("/") == 2 and z.startswith(f"{VERS}/{SEEBLICK_ORDNER}/") for z in ziele)


# --- 03-05h Task 2: Matcharten (A-3) ------------------------------------------------------------------------------

def _regel_trifft(muster: str, absender: str, art: str = "*", match: str = "exact", titel: str = "",
                  titel_feld: str = "", kanonisch: str = "") -> bool:
    regel = (en.absendermuster(muster, match, titel), art, "04_Vers")
    felder = {"absender": absender, "was_ist_es": "Police", "titel": titel_feld}
    return en.passt(regel, felder, (sender_key(kanonisch or absender), "police"), kanonisch)


@pytest.mark.parametrize(("match", "muster", "ja", "nein"), [
    ("exact", "Seeblick Versicherung", "Seeblick Versicherung AG", "Seeblick Versicherungen Plus AG"),
    ("any", "Seeblick Talblick", "Talblick Energie AG", "Bergblick Energie AG"),
    ("all", "Seeblick Versicherung", "Versicherung Seeblick AG", "Seeblick Energie AG"),
    ("regex", "^seeblick.*ag$", "Seeblick Versicherung AG", "Neue Seeblick Versicherung AG"),
    ("fuzzy", "Seeblik Versicherung", "Seeblick Versicherung AG", "Bergblick Versicherung AG"),
])
def test_matcharten(match, muster, ja, nein):
    assert _regel_trifft(muster, ja, match=match)
    assert not _regel_trifft(muster, nein, match=match)


def test_matchart_trifft_auch_den_kanonischen_absender():
    assert _regel_trifft("Talblick", "TEW", match="any", kanonisch="Talblick Energie Werke")
    assert not _regel_trifft("Talblick", "TEW", match="any")


def test_matchart_art_bleibt_gleich_oder_stern():
    assert _regel_trifft("Seeblick", "Seeblick AG", art="police", match="any")
    assert not _regel_trifft("Seeblick", "Seeblick AG", art="brief", match="any")


@pytest.mark.parametrize(("match", "titel", "ja", "nein"), [
    ("exact", "Hausrat", "hausrat", "Auto"),
    ("any", "Hausrat Mobiliar", "Police Mobiliar", "Auto"),
    ("all", "Hausrat Police", "Police Hausrat", "Hausrat"),
    ("regex", "haus.*2024", "Hausrat 2024", "Hausrat 2023"),
    ("fuzzy", "Hausratversicherung", "Hausratsversicherung", "Reiseversicherung"),
])
def test_titelmuster(match, titel, ja, nein):
    muster = {"exact": "Seeblick AG", "fuzzy": "Seeblick AG", "regex": "^seeblick"}.get(match, "Seeblick")
    assert _regel_trifft(muster, "Seeblick AG", match=match, titel=titel, titel_feld=ja)
    assert not _regel_trifft(muster, "Seeblick AG", match=match, titel=titel, titel_feld=nein)


def test_titelmuster_exact_folgt_dem_alias():
    """Eine exact-Regel mit Titel gilt wie eine ohne Titel fuer die kanonische Form der Schreibweise."""
    vh = en.Vereinheitlichung(absender={sender_key("TEW"): ("id1", "Talblick Energie Werke", "nutzer")})
    regel = (vh.schluessel(en.absendermuster("TEW", "exact", "Strom")), "*", "04_Vers")
    felder = {"absender": "Talblick Energie Werke", "was_ist_es": "Police", "titel": "Strom"}
    assert en.passt(regel, felder, (sender_key("Talblick Energie Werke"), "police"), "Talblick Energie Werke")


def test_regel_ohne_match_unveraendert():
    """Ohne `match` und ohne `titel` ist die Regel wie bisher ein Tripel aus Absender-Schluessel, Art und Ordner."""
    regel = en.absendermuster(SEEBLICK)
    assert regel == sender_key(SEEBLICK) and type(regel) is str
    assert en.absendermuster(SEEBLICK, "exact", "") == sender_key(SEEBLICK)
    e = _neu()
    treffer = _entscheide([e], Modell("07_Kinder"), [(en.absendermuster(BERG), "*", "04_Vers")])
    assert (treffer.themenordner, treffer.grund_ort) == ("04_Vers", "regel")
    daneben = _entscheide([e], Modell("07_Kinder"), [(en.absendermuster("Bergblick"), "*", "04_Vers")])
    assert (daneben.themenordner, daneben.grund_ort) == ("07_Kinder", "modell")


def test_regel_mit_matchart_entscheidet_und_widerspricht():
    e = _neu()
    r = [(en.absendermuster("Bergblick", "any"), "*", "04_Vers")]
    treffer = _entscheide([e], Modell("07_Kinder"), r)
    assert (treffer.themenordner, treffer.grund_ort) == ("04_Vers", "regel")
    zwei = _entscheide([e], Modell("07_Kinder"), [*r, (en.absendermuster("Treuhand", "any"), "*", "02_Bank")])
    assert zwei.nacharbeit == "widerspruch"


def test_ortsgrundlage_nur_wirksame_regeln():
    """A-5: die Grundlage eines Dokuments enthaelt nur Regeln, die nach `passt` fuer es gelten, dazu die Korrekturen
    und bestaetigten Dokumente seines Schluessels; der Bestand (Indiz) gehoert nicht dazu."""
    e = _neu()
    leer = en.ortsgrundlage(e, en.regeln_aus([e], []))
    fremd = en.ortsgrundlage(e, en.regeln_aus([e], [(en.absendermuster("Talwind", "any"), "*", "04_Vers")]))
    eigen = en.ortsgrundlage(e, en.regeln_aus([e], [(en.absendermuster("Bergblick", "any"), "*", "04_Vers")]))
    assert leer == fremd != eigen
    assert en.ortsgrundlage(e, en.regeln_aus([e, *_bestand("04_Vers", 3)], [])) == leer
    assert en.ortsgrundlage(e, en.regeln_aus([e, *_korrigiert("04_Vers", 1)], [])) != leer
    assert en.ortsgrundlage(e, en.regeln_aus([e, *_bestaetigt("04_Vers", 2)], [])) != leer
