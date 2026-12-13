"""Zahlen je Bestandteil (Phase 02, Plan 02-01): Vergleichsregeln, bekannter Ausgang, Abnahmeschutz.

Offline, ohne Modell. Die Tests hier laufen nie auf dem Abnahmesatz selbst; fuer ihn
prueft pytest nur Aufbau und PRUEFSUMME (siehe unten), nie ein Ergebnis.
"""

import ast
import json
import re
from pathlib import Path

import pytest

import dok_namer
import lokal_benennen
from lokal_benennen import Fund, Kontext, Vorschlag


# --- Vergleichsregeln ---------------------------------------------------------

def test_absender_ganzes_wort_nicht_teilwort():
    assert dok_namer._absender_passt("Zuercher Bank AG", ["Bank"])
    assert not dok_namer._absender_passt("Regionalbank", ["Bank"])
    assert not dok_namer._absender_passt("Bankhaus-Muster", ["Bank"])


def test_absender_wortfolge_und_umlaut():
    assert dok_namer._absender_passt("Wüthrich-Florian", ["Wuethrich"])
    assert dok_namer._absender_passt("Migros Bank", ["migros-bank"])
    assert not dok_namer._absender_passt("Migros", ["migros-bank"])


def test_inhalt_gleiches_wort_oder_gleicher_kopf():
    assert dok_namer._inhalt_passt("Rechnung", ["Rechnung"])
    assert dok_namer._inhalt_passt("Stromrechnung", ["Rechnung"])
    assert dok_namer._inhalt_passt("Rechnung", ["Stromrechnung"])
    assert dok_namer._inhalt_passt("Saeule-3a-Beitrag", ["Saeule-3a"])
    assert not dok_namer._inhalt_passt("Mahnung", ["Rechnung"])
    assert not dok_namer._inhalt_passt("Rechnung", ["Rechnungsnummer"])


@pytest.mark.parametrize("datum,soll,erwartet", [
    ("20250312", "20250331", "richtig"),
    ("202503", "20250312", "richtig"),
    ("202504", "20250312", "irrefuehrend"),
    ("2025", "20250312", "leer"),
    ("2024", "20250312", "irrefuehrend"),
    ("", "20250312", "leer"),
])
def test_monat_status(datum, soll, erwartet):
    assert dok_namer._monat_status(datum, soll) == erwartet


@pytest.mark.parametrize("text", [
    "Zürich, 12. März 2025",
    "Rechnungsdatum 12.03.2025",
    "Datum: 12.3.25",
    "Periode 01.03.-31.03.2025",
    "2025-03-12",
    "Lausanne, le 14 mars 2025",
    "March 5, 2025",
])
def test_monat_belegt_schreibweisen(text):
    assert dok_namer._monat_belegt("202503", text)


def test_monat_nicht_belegt():
    assert not dok_namer._monat_belegt("202504", "Zürich, 12. März 2025")
    assert not dok_namer._monat_belegt("202503", "Rechnung Nr. 20250312")  # Rechnungsnummer, kein Datum
    assert not dok_namer._monat_belegt("", "12.03.2025")


def test_absender_und_art_belegt():
    text = "Musterbank AG\nSTROMRECHNUNG\n"
    assert dok_namer._absender_belegt("Musterbank-AG", text)
    assert not dok_namer._absender_belegt("Musterbank-Fremd", text)
    assert dok_namer._art_belegt("Rechnung", text)  # Kopf von «Stromrechnung»
    assert not dok_namer._art_belegt("Mahnung", text)


# --- bekannter Ausgang ----------------------------------------------------------

def _fall(tmp_path, nr, text, **soll):
    datei = f"f{nr}.txt"
    (tmp_path / datei).write_text(text, encoding="utf-8")
    return {"id": f"f{nr}", "file": datei, "input_type": "text", **soll}


@pytest.fixture
def kleiner_satz(tmp_path):
    faelle = [
        _fall(tmp_path, 1, "Musterbank AG\nKontoauszug\nZuerich, 12. März 2025\n",
              sender_any=["Musterbank"], content_any=["Kontoauszug"], date="20250312",
              ordner_any=["02_Banken-Vorsorge"]),
        _fall(tmp_path, 2, "Beispiel GmbH\nRechnung Nr. 5\n3. Juni 2025\n",
              sender_any=["Beispiel"], content_any=["Mahnung"], date="20250603",
              ordner_any=["05_Wohnen-Haushalt-Energie"]),
        _fall(tmp_path, 3, "Alpha Bank\nStromrechnung\n1. Mai 2025\n",
              sender_any=["Alpha"], content_any=["Rechnung"], date="20250501",
              ordner_any=["05_Wohnen-Haushalt-Energie"]),
        _fall(tmp_path, 4, "Regionalbank\nBrief\nMärz 2025\n",
              sender_any=["Bank"], content_any=["Brief"], date="20250312",
              ordner_any=["99_Sonstiges"]),
    ]
    (tmp_path / "expectations.json").write_text(
        json.dumps({"schema": "dok-namer-eval-v1", "cases": faelle}), encoding="utf-8")
    return tmp_path


def _vorschlaege():
    return {
        "Musterbank AG": Vorschlag(
            teile={"absender": "Musterbank", "art": "Kontoauszug", "datum": "20250312"},
            ordner="02_Banken-Vorsorge"),
        "Beispiel GmbH": Vorschlag(
            teile={"absender": "Fremdfirma", "art": "Rechnung", "datum": "2024"},
            ordner="09_Einkaeufe-Mitgliedschaften", alarm=1),
        "Alpha Bank": Vorschlag(
            teile={"absender": "", "art": "", "datum": ""},
            kandidaten={
                "absender": [Fund("Alpha", "kopf", 1, "Alpha Bank", "kopf", 1)],
                "art": [Fund("Stromrechnung", "titel", 2, "Stromrechnung", "liste", 1)],
                "datum": [Fund("20250501", "brief", 3, "1. Mai 2025", "brief", 1)],
                "ordner": [Fund("05_Wohnen-Haushalt-Energie", "stichwort", 0, "strom", "wort", 1)],
            }),
        "Regionalbank": Vorschlag(
            teile={"absender": "Regionalbank", "art": "", "datum": "202503"},
            ordner="unsicher"),
    }


def _lauf(monkeypatch, satz, aufgerufen=None):
    vorschlaege = _vorschlaege()

    def benenne(text, kontext=None):
        if aufgerufen is not None:
            aufgerufen.append(kontext)
        return vorschlaege[text.splitlines()[0]]

    monkeypatch.setattr(lokal_benennen, "benenne_text", benenne)
    monkeypatch.setattr(dok_namer, "PROJECT_DIR", satz)
    berichte = []
    monkeypatch.setattr(dok_namer, "_write_eval_report", lambda corpus, res: berichte.append(res))
    dok_namer.run_eval(satz, [dok_namer.REGELN_MODELL])
    return berichte[0]


def test_kleiner_satz_ergibt_genau_die_erwarteten_zahlen(kleiner_satz, monkeypatch):
    ergebnis = _lauf(monkeypatch, kleiner_satz)
    assert list(ergebnis) == ["regeln (ohne Kontext)"]
    summe = dok_namer._summiere_teile(ergebnis["regeln (ohne Kontext)"])
    z = summe["bestandteile"]
    assert z["absender"] == {"faelle": 4, "richtig": 1, "irrefuehrend": 2, "leer": 1,
                             "belegt": 2, "unbelegt": 1, "weggeworfen": 1}
    assert z["inhalt"] == {"faelle": 4, "richtig": 1, "irrefuehrend": 1, "leer": 2,
                           "belegt": 2, "unbelegt": 0, "weggeworfen": 1}
    assert z["monat"] == {"faelle": 4, "richtig": 2, "irrefuehrend": 1, "leer": 1,
                          "belegt": 2, "unbelegt": 1, "weggeworfen": 1}
    assert z["ordner"] == {"faelle": 4, "richtig": 1, "irrefuehrend": 1, "leer": 2,
                           "belegt": 0, "unbelegt": 0, "weggeworfen": 1}
    assert summe["dokumente"] == {"faelle": 4, "irrefuehrend": 2}
    assert summe["alarm"] == 1


def test_kontext_json_gibt_zweiten_lauf_mit_kontext(kleiner_satz, monkeypatch):
    (kleiner_satz / "kontext.json").write_text(json.dumps({
        "ablage": [{"ordner": "02_Banken-Vorsorge", "datei": "Musterbank-Brief-20240101.pdf"}],
        "aliase": {"MB": "Musterbank"},
    }), encoding="utf-8")
    aufgerufen = []
    ergebnis = _lauf(monkeypatch, kleiner_satz, aufgerufen)
    assert list(ergebnis) == ["regeln (ohne Kontext)", "regeln (mit Kontext)"]
    ohne, mit = aufgerufen[:4], aufgerufen[4:]
    assert all(k is None for k in ohne)
    assert all(isinstance(k, Kontext) for k in mit)
    assert mit[0].ablage == (("02_Banken-Vorsorge", "Musterbank-Brief-20240101.pdf"),)
    assert mit[0].aliase == {"MB": "Musterbank"}


def test_leere_vorschlaege_zaehlen_als_leer(kleiner_satz, monkeypatch):
    """Frueher die Ausgangslage von Plan 02-01 (Regeln noch leer); seit 02-02 mit ausdruecklich leerem Vorschlag."""
    monkeypatch.setattr(lokal_benennen, "benenne_text", lambda text, kontext=None: Vorschlag())
    monkeypatch.setattr(dok_namer, "PROJECT_DIR", kleiner_satz)
    berichte = []
    monkeypatch.setattr(dok_namer, "_write_eval_report", lambda corpus, res: berichte.append(res))
    dok_namer.run_eval(kleiner_satz, [dok_namer.REGELN_MODELL])
    summe = dok_namer._summiere_teile(next(iter(berichte[0].values())))
    for b in dok_namer.BESTANDTEILE:
        assert summe["bestandteile"][b]["irrefuehrend"] == 0
        assert summe["bestandteile"][b]["richtig"] == 0
        assert summe["bestandteile"][b]["leer"] == 4


def test_text_ohne_alles_bleibt_leer():
    v = lokal_benennen.benenne_text("irgendein Text", None)
    assert v.ordner == "" and v.alarm == 0 and not any(v.teile.values())


def test_bericht_enthaelt_bestandteile(kleiner_satz, monkeypatch):
    monkeypatch.setattr(dok_namer, "PROJECT_DIR", kleiner_satz)
    dok_namer.run_eval(kleiner_satz, [dok_namer.REGELN_MODELL])
    bericht = (kleiner_satz / "dok-namer-eval-report.md").read_text(encoding="utf-8")
    assert "## Bestandteile" in bericht
    assert "| `regeln (ohne Kontext)` | absender | 4 |" in bericht


# --- Abnahmeschutz ---------------------------------------------------------------

@pytest.fixture
def abnahme_satz(tmp_path):
    satz = tmp_path / "abnahme"
    satz.mkdir()
    faelle = []
    for nr in (1, 2):
        kennung = f"geheimfall{nr}"
        datei = f"{kennung}.txt"
        (satz / datei).write_text(f"Musterbank AG\nKontoauszug\n{nr}. März 2025\n", encoding="utf-8")
        faelle.append({"id": kennung, "file": datei, "input_type": "text", "sender_any": ["Musterbank"],
                       "content_any": ["Kontoauszug"], "date": "20250301", "ordner_any": ["02_Banken-Vorsorge"]})
    (satz / "expectations.json").write_text(
        json.dumps({"schema": "dok-namer-eval-v1", "abnahme": True, "cases": faelle}), encoding="utf-8")
    (satz / "PRUEFSUMME").write_text(dok_namer.abnahme_pruefsumme(satz) + "\n", encoding="utf-8")
    return satz


def test_abnahme_nur_summen_keine_fallkennung(abnahme_satz, monkeypatch, capsys):
    monkeypatch.setattr(dok_namer, "PROJECT_DIR", abnahme_satz.parent)
    dok_namer.run_eval(abnahme_satz, [dok_namer.REGELN_MODELL])
    ausgabe = capsys.readouterr().out
    bericht = (abnahme_satz.parent / "dok-namer-eval-report.md").read_text(encoding="utf-8")
    for text in (ausgabe, bericht):
        assert "geheimfall" not in text
        assert ".txt" not in text
    assert "Abnahmesatz" in ausgabe


def test_abnahme_abweichung_bricht_ab(abnahme_satz, monkeypatch):
    monkeypatch.setattr(dok_namer, "PROJECT_DIR", abnahme_satz.parent)
    (abnahme_satz / "geheimfall1.txt").write_text("anderer Text", encoding="utf-8")
    with pytest.raises(dok_namer.AbnahmeAbweichung):
        dok_namer.run_eval(abnahme_satz, [dok_namer.REGELN_MODELL])
    assert not (abnahme_satz.parent / "dok-namer-eval-report.md").exists()


def test_abnahme_ohne_pruefsumme_bricht_ab(abnahme_satz):
    (abnahme_satz / "PRUEFSUMME").unlink()
    with pytest.raises(dok_namer.AbnahmeAbweichung):
        dok_namer.load_eval_cases(abnahme_satz)


def test_abnahme_abbruch_im_befehl(abnahme_satz, monkeypatch):
    (abnahme_satz / "PRUEFSUMME").write_text("0" * 64 + "\n", encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["dok_namer.py", "--eval", "--eval-corpus", str(abnahme_satz),
                                     "--eval-models", "regeln"])
    with pytest.raises(SystemExit) as fehler:
        dok_namer.main()
    assert "PRUEFSUMME" in str(fehler.value)


def test_pruefsumme_aendert_sich_mit_gattungswoertern(abnahme_satz):
    vorher = dok_namer.abnahme_pruefsumme(abnahme_satz)
    (abnahme_satz.parent / dok_namer.GATTUNGSWOERTER_DATEI).write_text("bank\n", encoding="utf-8")
    assert dok_namer.abnahme_pruefsumme(abnahme_satz) != vorher


# --- Aufbau der festen Saetze (nie Ergebnisse) ------------------------------------
# Fuer evals/abnahme prueft pytest nur Anzahl, Soll je Bestandteil und PRUEFSUMME.

EVALS = Path(__file__).resolve().parent.parent / "evals"
PROJEKT = Path(__file__).resolve().parent.parent
SOLL_FELDER = ("sender_any", "content_any", "date", "ordner_any")


def _faelle(satz):
    daten = json.loads((EVALS / satz / "expectations.json").read_text(encoding="utf-8"))
    return daten, daten["cases"]


@pytest.mark.parametrize("satz,anzahl,abnahme", [("entwicklung", 32, False), ("abnahme", 60, True)])
def test_satz_hat_alle_faelle_mit_soll_fuer_alle_vier_teile(satz, anzahl, abnahme):
    daten, faelle = _faelle(satz)
    assert len(faelle) == anzahl
    assert daten["abnahme"] is abnahme
    assert len({f["id"] for f in faelle}) == anzahl
    for fall in faelle:
        assert all(fall[feld] for feld in SOLL_FELDER), "Soll fehlt (Fall nicht genannt)"
        assert (EVALS / satz / fall["file"]).is_file()
        assert re.fullmatch(r"\d{8}", fall["date"])
    ordner = {e for fall in faelle for e in fall["ordner_any"]}
    erlaubt = {
        eintrag.split("key:")[1].strip().strip('"')
        for eintrag in (PROJEKT / "categories.yaml.example").read_text(encoding="utf-8").splitlines()
        if "key:" in eintrag
    }
    assert ordner <= erlaubt, "Soll-Ordner ausserhalb von categories.yaml.example"


def test_abnahme_pruefsumme_stimmt():
    dok_namer.pruefe_abnahme(EVALS / "abnahme")


@pytest.mark.parametrize("satz", ["entwicklung", "abnahme"])
def test_kontext_ist_lesbar_und_enthaelt_fremdes_und_falsches(satz):
    kontext = lokal_benennen.lade_kontext(EVALS / satz / "kontext.json")
    assert len(kontext.ablage) >= 10
    assert all(datei.endswith(".pdf") and re.search(r"-\d{8}\.pdf$", datei) for _, datei in kontext.ablage)
    assert kontext.aliase
    # fremde und falsche Altnamen sind je zweimal da (Schreibweise mindestens zweimal)
    dateien = [datei for _, datei in kontext.ablage]
    assert sum(1 for d in dateien if d.startswith("Rechnung-")) == 2
    assert sum(1 for d in dateien if d.startswith("Nordlicht-Reisen-")) == 2


def test_kontext_wird_ohne_zufall_gebaut():
    import importlib.util

    spec = importlib.util.spec_from_file_location("build_corpus", PROJEKT / "scripts" / "build_real_eval_corpus.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    faelle = [{"sender_any": ["Frei-Schneider", "Frei", "Janine"], "ordner_any": ["05_Wohnen-Haushalt-Energie"]},
              {"sender_any": ["Kita", "Sonnenzwerge"], "ordner_any": ["07_Kinder-Bildung"]}]
    assert modul.anzeigename(faelle[0]["sender_any"]) == "Frei-Schneider-Janine"
    assert modul.baue_kontext(faelle) == modul.baue_kontext(faelle)
    assert modul.baue_kontext(faelle)["aliase"]["Sonnenzwerge Kita"] == "Kita-Sonnenzwerge"


def _woerter_aus_zeichenketten(pfad: Path) -> set[str]:
    if pfad.suffix == ".py":
        baum = ast.parse(pfad.read_text(encoding="utf-8"))
        texte = [k.value for k in ast.walk(baum) if isinstance(k, ast.Constant) and isinstance(k.value, str)]
    else:
        texte = [pfad.read_text(encoding="utf-8")]
    return {w for t in texte for w in dok_namer._woerter(t)}


def test_kein_absenderwort_der_saetze_im_code_oder_prompt():
    """Nur Gattungswoerter (evals/gattungswoerter.txt) duerfen im lokalen Code und Prompt stehen."""
    gattung = {w for z in (EVALS / "gattungswoerter.txt").read_text(encoding="utf-8").splitlines()
               if z.strip() and not z.startswith("#") for w in dok_namer._woerter(z)}
    absender = {
        w
        for satz in ("entwicklung", "abnahme")
        for fall in _faelle(satz)[1]
        for s in fall["sender_any"]
        for w in dok_namer._woerter(s)
        if len(w) >= 4
    } - gattung
    assert absender, "Absenderwoerter nicht gefunden"
    # Cloud-Prompt (EXTRACTION_PROMPT) ist festgeschrieben und gehoert nicht dazu; der lokale Prompt schon.
    namen = ("lokal_benennen.py", "lokal_text.py", "lokal_eval.py", "lokales_modell.py", "modelle.toml")
    ziele = [PROJEKT / name for name in namen]
    gefunden = set()
    for ziel in ziele:
        if ziel.is_file():
            gefunden |= absender & _woerter_aus_zeichenketten(ziel)
    assert not gefunden, f"{len(gefunden)} Absenderwoerter der Saetze im lokalen Code oder Prompt"


# --- Regression (R9): nur die Summen der Entwicklung, nie die Abnahme ---------------------
# Bei jeder Regelaenderung dieselben Zahlen; wer sie aendert, traegt die neuen in 02-MESSUNG.md ein.

ENTWICKLUNG_SUMMEN = {
    "regeln (ohne Kontext)": {
        "absender": (28, 0, 4), "inhalt": (30, 0, 2), "monat": (30, 0, 2), "ordner": (20, 0, 12)},
    "regeln (mit Kontext)": {
        "absender": (29, 0, 3), "inhalt": (30, 0, 2), "monat": (30, 0, 2), "ordner": (26, 0, 6)},
}


def test_summen_der_entwicklung_bleiben(monkeypatch, capsys):
    berichte = []
    monkeypatch.setattr(dok_namer, "_write_eval_report", lambda corpus, res: berichte.append(res))
    dok_namer.run_eval(EVALS / "entwicklung", [dok_namer.REGELN_MODELL])
    assert set(berichte[0]) == set(ENTWICKLUNG_SUMMEN)
    for label, erwartet in ENTWICKLUNG_SUMMEN.items():
        summe = dok_namer._summiere_teile(berichte[0][label])
        z = summe["bestandteile"]
        assert {b: (z[b]["richtig"], z[b]["irrefuehrend"], z[b]["leer"]) for b in z} == erwartet
        assert summe["dokumente"] == {"faelle": 32, "irrefuehrend": 0}
        assert summe["alarm"] == 0
        assert all(z[b]["unbelegt"] == 0 for b in z)
