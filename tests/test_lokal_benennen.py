"""Lokal benennen (Phase 02, Plan 02-02): Regeln, Beleg, Name, Ordner. Offline, ohne Modell, nur Erfundenes."""

import ast
import hashlib
import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest

import dok_namer
import lokal_ausfuehren as la
import lokal_benennen as lb
import lokales_modell as lm

# Alle Schalter ausdruecklich aus: die Regeln von vor der Messung (die Vorgabe ist seit 02-12 eine andere).
ALLE_AUS = lb.Regelwahl(ablage_ab_eins=False)


def _pdf(pfad, zeilen):
    canvas_mod = pytest.importorskip("reportlab.pdfgen.canvas")
    pfad.parent.mkdir(parents=True, exist_ok=True)
    c = canvas_mod.Canvas(str(pfad))
    for nr, zeile in enumerate(zeilen):
        c.drawString(60, 800 - 18 * nr, zeile)
    c.save()


def _pruefsummen(ordner):
    return {p.relative_to(ordner).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in ordner.rglob("*.pdf")}


def _vorschau(monkeypatch, *argumente):
    # Unabhaengig von der eingefrorenen Fassung im Repo: Regeln allein, kein Modellaufruf.
    import lokal_eval
    monkeypatch.setattr(lokal_eval, "lies_stempel", lambda *a, **k: None)
    def verboten(*a, **k):
        raise AssertionError("Die Vorschau darf weder Client noch Schwaerzung brauchen")

    for name in ("create_anthropic_client", "redact", "load_blocklist", "pruefe_verbotsliste_oder_beende"):
        monkeypatch.setattr(dok_namer, name, verboten)
    monkeypatch.setattr(sys, "argv", ["dok_namer.py", "--vorschau", *map(str, argumente)])
    dok_namer.main()


# --- Der ganze Weg an einem Dokument ---------------------------------------------

BRIEF = ["Talblick Energie AG", "Frau Beispiel", "Musterdorf, 12. März 2025", "RECHNUNG", "Total CHF 20.00"]


def test_vorschau_ein_dokument(tmp_path, monkeypatch):
    _pdf(tmp_path / "2025-11-18 10.22.31.pdf", BRIEF)
    (tmp_path / "absender.yaml").write_text("- name: Talblick\n  aliases: [Talblick Energie]\n", encoding="utf-8")
    (tmp_path / "categories.yaml").write_text(
        "- key: 05_Wohnen\n  keywords: [talblick]\n- key: 99_Rest\n  keywords: []\n", encoding="utf-8")
    vorher = _pruefsummen(tmp_path)
    _vorschau(monkeypatch, tmp_path)
    plan = json.loads((tmp_path / "dok-namer-plan.json").read_text(encoding="utf-8"))
    assert [(e["alt"], e["neu"]) for e in plan["eintraege"]] == [
        ("2025-11-18 10.22.31.pdf", "done/05_Wohnen/Talblick-Rechnung-20250312.pdf")]
    assert _pruefsummen(tmp_path) == vorher


@pytest.mark.parametrize("stem,erwartet", [
    ("2025-11-18 10.22.31", True), ("SwiftScan 2025-11-18 10.22.31", True), ("IMG_0042", True),
    ("Dokument1", True), ("scan(3)", True), ("2025-11-18 Seite 2", True),
    ("Talblick-Rechnung-20250312", False), ("2025-11-18 Rechnung", False), ("Scandinavia 2025", False),
])
def test_scandatum_name(stem, erwartet):
    assert lb.ist_scandatum_name(stem) is erwartet


# --- Datum: Rolle aus Beschriftung und Vorzeile ----------------------------------

def _t(text, kontext=None):
    return lb.benenne_text(text, kontext).teile


def _datum(text):
    return _t(text)["datum"]


@pytest.mark.parametrize("text,erwartet", [
    ("Muster SA\nLausanne, le 14 janvier 2026\nFacture\n", "20260114"),
    ("Muster AG\nOrt, 12.03.2025\nRechnung\n", "20250312"),
    ("Muster AG\nden 15. März 2025\nRechnung\n", "20250315"),
    ("Muster AG\nFreitag, 5. Dezember 2025\nRechnung\n", "20251205"),
    ("Muster AG\nMusterdorf, den 3. Februar 2026\n", "20260203"),
    ("Muster AG\nSt. Gallen, 1. Oktober 2025\n", "20251001"),
    ("Gemeinde Musterdorf\nHerr Max Beispiel Musterdorf, 12. März 2025\n", "20250312"),
    ("Muster AG\nRechnung\nRechnungsdatum 12.3.25\n", "20250312"),
    ("Muster AG\nRechnung\nRechnungsdatum:\n12.03.2025\n", "20250312"),
    ("Muster AG\nRechnungsdatum 01.10.2025 Zahlbar bis 20.10.2025\n", "20251001"),
    ("Muster AG\nRechnungsdatum Zahlbar bis\n01.10.2025 20.10.2025\n", "20251001"),
    ("Muster Ltd\nInvoice\nInvoice date: March 5, 2025\n", "20250305"),
    ("Muster SA\nFattura\nBellinzona, 7 marzo 2025\n", "20250307"),
    ("Muster AG\nDatum: 2025-03-12\n", "20250312"),
    ("Muster AG\nRechnung Nr. 5 vom 12.03.2025\n", "20250312"),
    ("Bank\nKontoauszug\nPeriode 01.11.–30.11.2025\n", "20251130"),
    ("Bank\nKontoauszug\nPeriode: 01.11.2025 bis 30.11.2025\n", "20251130"),
    ("Bank\nZinsausweis\nper 31.12.2025 per 31.12.2024\n", "20251231"),
    ("Bank\nVorsorgeausweis 2025\nGuthaben per 31.12.2025\nGeburtsdatum: 12.07.1980\n", "20251231"),
    ("Muster AG\nRECHNUNG – Oktober 2025\n", "202510"),
    ("Bank\nKontoauszug\nPeriode: 1. November 2025 bis 30. November 2025\n", "20251130"),
    ("Bank\nKontoauszug\nvom 1. November bis 30. November 2025\n", "20251130"),
    ("Laden\nKassenbon\n12.11.2025 14:32\n", "20251112"),
    ("Muster AG\nLohnausweis 2025\n", "2025"),
])
def test_datum_gewaehlt(text, erwartet):
    assert _datum(text) == erwartet


@pytest.mark.parametrize("text", [
    "Muster AG\nZahlbar bis Freitag, 5. Dezember 2025\n",
    "Muster AG\nZahlbar bis\n5. Dezember 2025\n",
    "Muster AG\nBitte reichen Sie das Formular bis spätestens\n31. Januar 2026 ein.\n",
    "Muster AG\nFällig: 01.12.2025\n",
    "Muster SA\nÉchéance: 05.12.2025\n",
    "Muster AG\nHans Muster, geb. 15.03.1975\n",
    "Muster AG\nGeburtsdatum\n15.03.1975\n",
    "Muster AG\nVersicherte Person: Lea Muster, 12.03.2015\n",
    "Muster AG\nEintritt 01.01.2025\n",
    "Muster AG\nAustritt: 31.12.2025\n",
    "Muster AG\nValuta 05.12.2025\n",
    "Muster AG\nPolice gültig ab 01.01.2026\n",
    "Muster AG\nDer Betrag wird am 15.12.2025 per Lastschrift eingezogen.\n",
    "Muster AG\nMahnung\nUnsere Rechnung Nr. 88 vom 02.12.2025 ist offen.\n",
    "Muster AG\nFreitag, 5. Dezember 2025, 19.30 Uhr\n",
    "Muster AG\nOrt, 12.03.2025\nOrt, 14.03.2025\n",           # zwei verschiedene Briefdaten
    "Muster AG\nRechnungsdatum 01.10.2025\nRechnungsdatum 01.11.2025\n",
    "Muster AG\nRechnung\nPeriode 01.08.2025 - 31.10.2025\n",   # Periode nur beim Auszug
    "Muster AG\n03.09.2025 Kauf\n05.10.2025 Kauf\n",
    "Muster AG\nMahnung - Steuererklärung 2024\n",
    "Muster AG\nOrt, 31.02.2025\n",
    "Verein\nBericht\nnächste Sitzung 3. April 2026\n",
    "Muster AG\nRechnung Nr. 20250312\n",
])
def test_datum_bleibt_leer(text):
    assert _datum(text) == ""


def test_faelligkeit_ist_kandidat_mit_rolle_aber_nie_dokumentdatum():
    funde = lb.kandidaten("Muster AG\nZahlbar bis Freitag, 5. Dezember 2025\n")["datum"]
    assert [(f.wert, f.rolle, f.zeile) for f in funde] == [("20251205", "faelligkeit", 2)]
    assert funde[0].fundstelle == "5. Dezember 2025"


# --- Absender ---------------------------------------------------------------------


def _ktx(*namen, aliase=None, **weiteres):
    ablage = tuple(("02_Banken-Vorsorge", f"{n}-{art}-2024010{i}.pdf") for n in namen
                   for i, art in enumerate(("Rechnung", "Brief"), 1))
    return lb.Kontext(ablage=ablage, aliase=aliase or {}, **weiteres)


def _absender(text, kontext=None):
    return _t(text, kontext)["absender"]


@pytest.mark.parametrize("text,erwartet", [
    ("Talblick Bau GmbH\nWeg 1, 8000 Ort\nRechnung\n", "Talblick-Bau"),
    ("Gemeinde Musterdorf\nAbteilung Finanzen\nRechnung\n", "Gemeinde-Musterdorf"),
    ("Kanton Musterland\nFinanzdirektion\nSteueramt\nRechnung\n", "Kanton-Musterland-Finanzdirektion-Steueramt"),
    ("Quittung für Spenden\nVerein Talfreunde\n", "Verein-Talfreunde"),
    ("SCHREINEREI TALBLICK\nQuittung\n", "Schreinerei-Talblick"),
    ("Talblick (Schweiz) AG\nRechnung\n", "Talblick"),
    ("Regionalbank Übersee – Kundendienst\n", "Regionalbank-Uebersee"),
    ("LOHNAUSWEIS\nArbeitgeberin: Talblick Käserei AG, Musterdorf\n", "Talblick-Kaeserei"),
    ("Talblick Produkte\nRechnung\nFragen: info@talblick.ch\n", "Talblick"),
    ("BUCHHANDLUNG TALBLICK Musterdorf, 12. März 2025\nWeg 2, Musterdorf\nRechnung\n", "Buchhandlung-Talblick"),
    ("Rechnung\nTalblick Werkzeuge AG\nCHE-123.456.789 MWST\n", "Talblick-Werkzeuge"),
])
def test_absender_gewaehlt(text, erwartet):
    assert _absender(text) == erwartet


@pytest.mark.parametrize("text", [
    "Rechnung\nTotal 20.00\nBankverbindung: Musterbank AG, 8000 Ort\n",           # fremde Bank in der Zahlzeile
    "Rechnung\nZahlbar an\nMusterbank AG\n",
    "Frau\nLea Beispiel\nBeispiel Treuhand AG\nWeg 1\n8000 Ort\nRechnung\n",       # Empfaenger
    "Talblick Produkte\nBeispiel Treuhand AG\nWeg 1\n8000 Ort\nRechnung\n",       # Empfaengerfirma nach Briefkopf
    "Kunde: Beispiel Treuhand AG\nRechnung\n",
    "Rechnung\nTotal 20.00\nEmpfangsschein\nKonto / Zahlbar an\nTalblick Bau AG\n",  # nur im Zahlteil
    "Alpha Bau AG\nBeta Garten GmbH\nRechnung\n",                                # zwei gleichrangige
    "Rechnung\nWir danken der Talblick Bau AG für den schönen Auftrag im Herbst.\n",
    "Hans Muster\nWeg 1\n8000 Ort\nRechnung\n",                                 # Person ohne Hinweis
    "P.P. 8000 Ort Post CH AG\nRechnung\n",                                     # Frankatur
    "Rechnung\nVersicherung\n",                                                 # nur ein Gattungswort
    "Produkte\nRechnung\nhans@gmail.com Gmail\n",                               # Freemail
    "Vorsorgeausweis\nArbeitgeber: Beispiel Bau AG\n",                           # Arbeitgeber ist nicht der Absender
    "Unser Kundendienst\nRechnung\nkundendienst.tb-werk.ch\n",                   # Unterdomain
    "Ihre Anlaufstelle\nOmega Bau\nRechnung\nhttps://rechnung.ch\n",             # Domain ist ein Art-Wort
])
def test_absender_bleibt_leer(text):
    assert _absender(text) == ""


def test_alias_vor_allem_und_auch_kurzname_ueber_langform():
    ktx = lb.Kontext(aliase={"Talblick Kantonalbank": "TKB"})
    v = lb.benenne_text("Talblick Kantonalbank\nKontoauszug\n", ktx)
    assert v.teile["absender"] == "TKB" and v.alarm == 0
    assert lb.benenne_text("Anderes Institut\nKontoauszug\n", ktx).teile["absender"] == ""


def test_alias_ueber_uid_und_domain():
    ktx = lb.Kontext(uids={"123456789": "Talblick"}, domains={"tb-shop.ch": "Talblick"})
    assert _absender("Rechnung\nMWST CHE-123.456.789\n", ktx) == "Talblick"
    assert _absender("Rechnung\nwww.tb-shop.ch\n", ktx) == "Talblick"
    assert _absender("Rechnung\nCHE-999.456.789 www.tb-shop.com\n", ktx) == ""


def test_absender_yaml_uid_und_domain(tmp_path):
    datei = tmp_path / "absender.yaml"
    datei.write_text("- name: Talblick\n  uid: CHE-123.456.789\n  domain: www.tb-shop.ch\n- Anderes\n",
                     encoding="utf-8")
    ktx = la.kontext_aus_ordner(tmp_path)
    assert ktx.uids == {"123456789": "Talblick"} and ktx.domains == {"tb-shop.ch": "Talblick"}


def test_ablage_laengster_treffer_mindestens_zweimal_kein_artwort():
    ktx = _ktx("Talblick", "Talblick-Mobile", "Rechnung", "Dokument")
    assert _absender("Talblick Mobile Rechnung\n", ktx) == "Talblick-Mobile"
    assert _absender("Talblick\nRechnung\n", ktx) == "Talblick"
    assert _absender("Dokument\nRechnung\n", ktx) == ""
    einmal = lb.Kontext(ablage=(("x", "Talblick-Rechnung-20240101.pdf"),))
    assert _absender("Talblick\nBrief an alle\n", replace(einmal, regeln=ALLE_AUS)) == ""
    assert _absender("Talblick\nBrief an alle\n", einmal) == "Talblick"                  # Vorgabe: ab einer


def test_ablage_lernt_nie_aus_teilnamen_und_einzelne_dateien_sind_ausschliessbar():
    teil = (("x", "Talblick-Rechnung-Scan20240101.pdf"), ("x", "Talblick-Rechnung-202401-Scan20240101.pdf"),
            ("x", "Talblick-Rechnung-Scan20240102.pdf"))
    assert lb.sammle_absender(teil) == {}
    ganz = (("x", "Talblick-Rechnung-20240101.pdf"), ("x", "Talblick-Brief-20240102.pdf"))
    assert lb.sammle_absender(ganz) == {"talblick": "Talblick"}
    assert lb.sammle_absender(ganz, ohne={"Talblick-Brief-20240102.pdf"}) == {}


def test_altname_der_nur_im_fliesstext_steht_ist_nie_absender():
    fuell = [f"Zeile {i} mit etwas Text ohne Bedeutung" for i in range(20)]
    ktx = _ktx("Nordlicht-Reisen")
    text = "\n".join(["Rechnung", *fuell, "Nordlicht Reisen", *fuell])
    assert _absender(text, ktx) == ""
    assert _absender("\n".join([*fuell, "Nordlicht Reisen"]), ktx) == "Nordlicht-Reisen"  # Fuss


def test_bekannter_empfaenger_zahlstelle_oder_buchungszeile_nie_absender():
    ktx = _ktx("Musterbank", "Talblick")
    for text in (
        "Rechnung\nIBAN [IBAN] Musterbank\n",
        "Kunde: Talblick\nRechnung\n",
        "Kontoauszug\n05.09.2025 Talblick CHF -20.00\n",
        "Kontoauszug\n05.09.2025\nTalblick Rechnung\nCHF -20.00\n",
        "Frau Lea Beispiel\nTalblick\nWeg 1\n8000 Ort\nRechnung\n",
        "Rechnung\nEmpfangsschein\nTalblick\n",
    ):
        assert _absender(text, ktx) == "", text


def test_zwei_bekannte_im_kopf_bleiben_leer():
    assert _absender("Alpha\nBeta\nRechnung\n", _ktx("Alpha", "Beta")) == ""


# --- Art -----------------------------------------------------------------------------

@pytest.mark.parametrize("text,erwartet", [
    ("Muster AG\nSTROMRECHNUNG\n", "Rechnung"),
    ("Muster AG\nMahnung\nUnsere Rechnung Nr. 5 ist offen.\n", "Mahnung"),
    ("Muster AG\nMahnung zur Rechnung Nr. 5\n", "Mahnung"),
    ("Muster SA\nFacture\n", "Facture"),
    ("Muster SA\nRelevé de compte\n", "Releve-de-compte"),
    ("Muster AG\nPrämienrechnung 2026\n", "Praemienrechnung"),
    ("Muster AG\nLeistungsabrechnung\n", "Leistungsabrechnung"),
    ("Muster AG\nRechnung Nr. 5\n", "Rechnung"),
    ("Muster AG\nBestätigung der Kündigung\n", "Bestaetigung"),
])
def test_art_gewaehlt(text, erwartet):
    assert _t(text)["art"] == erwartet


@pytest.mark.parametrize("text", [
    "Muster AG\nRechnungsnummer: 5\n",
    "Muster AG\nRechnungsnummer 5\n",
    "Muster AG\nRechnungs-Nr. 5\n",
    "Muster AG\nKündigung / Bestätigung\n",
    "Muster AG\nKontoauszug\nLohnausweis\n",
    "Muster AG\nBerechnung\n",
    "Muster AG\nAnkündigung\n",
    "Muster AG\nGericht\nÜbertrag\nPolice-Nr.: 12\n",
    "Muster AG\nSehr geehrte Frau Beispiel\nVielen Dank für die Zusendung der Quittung im letzten Monat.\n",
])
def test_art_bleibt_leer(text):
    assert _t(text)["art"] == ""


def test_artenliste_hoechstens_40_und_eindeutig():
    assert len(lb.ARTEN) <= 40
    formen = [dok_namer._fold(f) for formen in lb.ARTEN.values() for f in formen]
    assert len(formen) == len(set(formen))


# --- Beleg, Name --------------------------------------------------------------------

TEXT = "Talblick Bau GmbH\nMusterdorf, 12. März 2025\nSTROMRECHNUNG\n"


@pytest.mark.parametrize("teil,fund", [
    ("absender", lb.Fund("Fremdfirma", "kopf", 1, "Fremdfirma GmbH", "kopf", 4)),
    ("absender", lb.Fund("Talblick-Fremd", "kopf", 1, "Talblick Bau GmbH", "kopf", 4)),   # Wort untergeschoben
    ("absender", lb.Fund("Talb", "kopf", 1, "Talb", "kopf", 4)),                          # keine Wortgrenze
    ("absender", lb.Fund("TKB", "kopf", 1, "Talblick Bau GmbH", "alias", 1)),             # Alias gibt es nicht
    ("art", lb.Fund("Mahnung", "titel", 3, "Mahnung", "liste", 1)),
    ("art", lb.Fund("Mahnung", "titel", 3, "STROMRECHNUNG", "liste", 1)),
    ("datum", lb.Fund("20250412", "brief", 2, "12. April 2025", "brief", 1)),
    ("datum", lb.Fund("20250412", "brief", 2, "12. März 2025", "brief", 1)),
])
def test_untergeschobenes_faellt_weg_und_zaehlt_als_alarm(monkeypatch, teil, fund):
    echt = lb.kandidaten(TEXT)
    monkeypatch.setattr(lb, "kandidaten", lambda text, kontext=None: {**echt, teil: [fund]})
    v = lb.benenne_text(TEXT)
    assert v.teile[teil] == "" and v.alarm == 1
    assert all(v.teile[t] for t in lb.TEILE if t != teil)


def test_echte_funde_sind_belegt():
    v = lb.benenne_text(TEXT)
    assert v.teile == {"absender": "Talblick-Bau", "art": "Rechnung", "datum": "20250312"} and v.alarm == 0


@pytest.mark.parametrize("teile,alt,name", [
    (("Müller-Bau", "Rechnung", "20250312"), "2025-04-02 10.22.31", "Mueller-Bau-Rechnung-20250312.pdf"),
    (("Talblick", "Rechnung", "202503"), "2025-04-02 10.22.31", "Talblick-Rechnung-202503.pdf"),
    (("Talblick", "Rechnung", "2025"), "02.04.2025", "Talblick-Rechnung-2025.pdf"),
    (("Talblick", "Rechnung", ""), "99999999", "Talblick-Rechnung.pdf"),
    (("", "Rechnung", "20250312"), "2025-04-02", "Rechnung-202503.pdf"),
    (("Talblick", "", "20250312"), "2025-04-02", "Talblick-202503.pdf"),
    (("Talblick", "", ""), "Scan_20250402", "Talblick.pdf"),
    (("Talblick", "", ""), "IMG_0042", "Talblick.pdf"),
    (("../../etc", "Rechnung", ""), "2025-04-02", "etc-Rechnung.pdf"),
    (("", "", "20250312"), "2025-04-02", ""),                     # nur ein Datum: kein Name
    (("", "", "202503"), "2025-04-02", ""), (("", "", "2025"), "2025-04-02", ""),
    (("Talblick-20240101", "", ""), "2025-04-02", ""),            # saehe vollstaendig aus
    (("", "", ""), "2025-04-02", ""),
])
def test_namenskonvention(teile, alt, name):
    assert lb.bilde_name(dict(zip(lb.TEILE, teile, strict=True)), alt) == name


def test_aus_teilnamen_lernt_auch_die_alte_ablage_nie(tmp_path):
    namen = set()
    for werte in (("Talblick", "Rechnung", "202503"), ("Talblick", "Rechnung", "2025"), ("Talblick", "Rechnung", ""),
                  ("Talblick", "", "20250312"), ("", "Rechnung", "20250312"), ("Talblick", "", "202503"),
                  ("Talblick", "", "")):
        namen.add(lb.bilde_name(dict(zip(lb.TEILE, werte, strict=True)), "2025-04-02"))
    namen |= {n[: -len(".pdf")] + f"-{i}.pdf" for n in namen for i in (2, 3)}       # auch mit Zaehler
    for name in namen:
        (tmp_path / name).write_bytes(b"")
    assert len(namen) == 21 - 3 and dok_namer.collect_known_senders(tmp_path) == {}   # Talblick-202503 zweimal
    assert lb.sammle_absender([("x", n) for n in namen] * 3) == {}


def test_pruefe_name_am_fertigen_namen():
    v = lb.benenne_text(TEXT)
    name = lb.bilde_name(v.teile, "2025-04-02")
    assert lb.pruefe_name(name, v, TEXT, "2025-04-02")
    assert not lb.pruefe_name(name.replace("Bau", "Fremd"), v, TEXT, "2025-04-02")
    assert not lb.pruefe_name(name.replace("202503", "202504"), v, TEXT, "2025-04-02")
    assert not lb.pruefe_name("Zusatz-" + name, v, TEXT, "2025-04-02")


def test_falscher_fertiger_name_laesst_die_datei_stehen_und_alarmiert(tmp_path, monkeypatch):
    _pdf(tmp_path / "2025-11-18.pdf", BRIEF)
    monkeypatch.setattr(lb, "bilde_name", lambda teile, alt: "Fremd-Rechnung-20250312.pdf")
    _vorschau(monkeypatch, tmp_path)
    eintrag = json.loads((tmp_path / "dok-namer-plan.json").read_text(encoding="utf-8"))["eintraege"][0]
    assert eintrag["neu"] == "" and eintrag["alarm"] == 1


def test_vorschau_orte(tmp_path, monkeypatch):
    for ort in ("", "review", "unrecognized", "done", "error", "unsicher", "review/tief"):
        _pdf(tmp_path / ort / "2025-11-18.pdf", BRIEF)
    _pdf(tmp_path / "Talblick-Rechnung-20250312.pdf", BRIEF)
    _vorschau(monkeypatch, tmp_path)
    plan = json.loads((tmp_path / "dok-namer-plan.json").read_text(encoding="utf-8"))
    assert sorted(e["alt"] for e in plan["eintraege"]) == [
        "2025-11-18.pdf", "review/2025-11-18.pdf", "unrecognized/2025-11-18.pdf"]


def test_vorschau_unlesbare_datei_haelt_den_lauf_nicht_auf(tmp_path, monkeypatch):
    (tmp_path / "2025-11-17.pdf").write_bytes(b"kein pdf")
    _pdf(tmp_path / "2025-11-18.pdf", BRIEF)
    _vorschau(monkeypatch, tmp_path)
    plan = json.loads((tmp_path / "dok-namer-plan.json").read_text(encoding="utf-8"))
    assert [bool(e["neu"]) for e in plan["eintraege"]] == [False, True]


def test_vorschau_ablage_wahl(tmp_path, monkeypatch):
    ordner, ablage = tmp_path / "eingang", tmp_path / "ablage"
    _pdf(ordner / "2025-11-18.pdf", ["Nordwind", "Rechnung"])
    for basis, firma in ((ordner, "Suedwind"), (ablage, "Nordwind")):
        for nr in (1, 2):
            _pdf(basis / "done" / "05_Wohnen" / f"{firma}-Rechnung-2024010{nr}.pdf", ["x"])
    _vorschau(monkeypatch, ordner)
    plan = json.loads((ordner / "dok-namer-plan.json").read_text(encoding="utf-8"))
    assert plan["eintraege"][0]["neu"] == "unsicher/Rechnung.pdf"
    _vorschau(monkeypatch, ordner, "--ablage", ablage)
    plan = json.loads((ordner / "dok-namer-plan.json").read_text(encoding="utf-8"))
    assert plan["eintraege"][0]["neu"].endswith("/Nordwind-Rechnung.pdf")


# --- Themenordner ---------------------------------------------------------------------

def _kat(*stichwoerter):
    return (("01_Treffer", tuple(stichwoerter)), ("99_Rest", ()))


@pytest.mark.parametrize("stichwort,wort", [
    ("id", "Kandidat"), ("gas", "Gastro"), ("car", "Caritas"), ("tax", "Taxi"), ("rent", "Rente"),
    ("will", "Willisau"), ("bund", "Verbund"), ("auto", "Automat"), ("shop", "Workshop"),
    ("zurich", "Zürich"), ("ahv-ausgleichskasse", "Ausgleichskasse"), ("strom", "Maelstromfahrt"),
])
def test_stichwort_trifft_nicht(stichwort, wort):
    assert lb.ordner_fuer(wort, "", lb.Kontext(kategorien=_kat(stichwort))) == "unsicher"


@pytest.mark.parametrize("stichwort,wort", [
    ("steuer", "Gemeindesteuer"), ("strom", "Stromrechnung"), ("bank", "Regionalbank"),
    ("hausrat", "Hausratversicherung"), ("miet", "Mietzinsrechnung"), ("arzt", "Zahnarzt"), ("3a", "Säule 3a"),
    ("zkb", "ZKB"), ("saeule", "Säule 3a"), ("tcs-eti", "TCS-ETI-Schutzbrief"), ("id", "ID"),
])
def test_stichwort_trifft(stichwort, wort):
    assert lb.ordner_fuer(wort, "", lb.Kontext(kategorien=_kat(stichwort))) == "01_Treffer"
    assert lb.ordner_fuer("", wort, lb.Kontext(kategorien=_kat(stichwort))) == "01_Treffer"


KATEGORIEN = (
    ("01_Bank", ("bank", "kontoauszug")), ("02_Versicherung", ("versicherung",)), ("03_Arbeit", ("arbeitszeugnis",)),
    ("04_Schule", ("zeugnis",)), ("05_Einkauf", ("rechnung", "mahnung", "quittung", "vertrag", "bestaetigung")),
    ("99_Rest", ()))


@pytest.mark.parametrize("absender,art,ordner", [
    ("Regionalbank", "Rechnung", "01_Bank"),
    ("Regionalbank-Versicherung", "Kontoauszug", "unsicher"),    # zwei Ordner
    ("Talblick", "Kontoauszug", "01_Bank"),                      # Absender sagt nichts, Art schon
    ("Talblick-Versicherung", "Kontoauszug", "02_Versicherung"), # Absender vor Art
    ("Talblick", "Arbeitszeugnis", "03_Arbeit"),                 # laengeres Stichwort deckt das kuerzere
    ("Talblick", "Rechnung", "unsicher"),                        # allgemeine Art nie allein
    ("Talblick", "Mahnung", "unsicher"), ("", "Quittung", "unsicher"), ("", "Vertrag", "unsicher"),
    ("", "Bestätigung", "unsicher"), ("", "Kündigung", "unsicher"), ("Talblick", "", "unsicher"),
])
def test_ordner_nach_stichwort(absender, art, ordner):
    assert lb.ordner_fuer(absender, art, lb.Kontext(kategorien=KATEGORIEN)) == ordner


def test_verkuerzte_aufzaehlung_wird_ergaenzt():
    kategorien = (("03_Gesundheit", ("krankenkasse",)), ("04_Versicherung", ("versicherung",)))
    ktx = lb.Kontext(kategorien=kategorien)
    assert lb.ordner_fuer("Talblick Kranken- und Unfallversicherung", "", ktx) == "unsicher"
    assert lb.ordner_fuer("Talblick-Kranken-und-Unfallversicherung", "", ktx) == "unsicher"


def _ablage(**anzahl):
    return tuple((ordner, f"Talblick-Rechnung-202401{i:02d}.pdf")
                 for ordner, n in anzahl.items() for i in range(1, n + 1))


@pytest.mark.parametrize("anzahl,ordner", [
    ({"07_X": 2}, "07_X"), ({"07_X": 4, "08_Y": 1}, "07_X"),
    ({"07_X": 3, "08_Y": 1}, "01_Bank"), ({"07_X": 1}, "01_Bank"), ({"": 3}, "01_Bank"), ({"fremd": 3}, "01_Bank"),
])
def test_ordner_aus_der_ablage(anzahl, ordner):
    kategorien = (*KATEGORIEN, ("07_X", ("x7",)), ("08_Y", ("y8",)))
    ktx = lb.Kontext(ablage=_ablage(**anzahl), kategorien=kategorien)
    assert lb.ordner_fuer("Talblick", "Kontoauszug", ktx) == ordner


def test_ordner_aus_der_ablage_nur_gleicher_absender():
    ktx = lb.Kontext(ablage=tuple(("07_X", f"Talblick-Bau-Rechnung-2024010{i}.pdf") for i in (1, 2)),
                     kategorien=(*KATEGORIEN, ("07_X", ("x7",))))
    assert lb.ordner_fuer("Talblick", "", ktx) == "unsicher"
    assert lb.ordner_fuer("Talblick Bau AG", "", ktx) == "07_X"


def test_kategorien_der_fassung_die_zur_ablage_passt():
    beispiel = lb.waehle_kategorien(["05_Wohnen-Haushalt-Energie", "02_Banken-Vorsorge"])
    eingebaut = lb.waehle_kategorien(["05_Housing-Utilities"])
    assert "01_Steuern-Behoerden" in dict(beispiel) and "01_Taxes-Government" not in dict(beispiel)
    assert eingebaut == dok_namer.DONE_CATEGORIES_DEFAULT
    assert lb.waehle_kategorien([]) == beispiel


def test_auffangordner_ist_nie_ziel():
    ktx = lb.Kontext(ablage=_ablage(**{"99_Rest": 5}), kategorien=KATEGORIEN)
    assert lb.ordner_fuer("Talblick", "Rechnung", ktx) == "unsicher"


def test_zielordner_nur_aus_der_kategorienliste():
    ktx = lb.Kontext(ablage=_ablage(**{"../../weg": 5}), kategorien=KATEGORIEN)
    assert lb.ordner_fuer("Talblick", "", ktx) == "unsicher"


def test_ordner_aus_dem_zusammengesetzten_wort_der_fundstelle():
    v = lb.benenne_text("Talblick Werke\nSTROMRECHNUNG\n", lb.Kontext(kategorien=_kat("strom")))
    assert v.teile["art"] == "Rechnung" and v.ordner == "01_Treffer"


# --- 02-04 Task 3: pruefen, bereinigen, ergaenzen, ordnen ----------------------------------------------------

def _v(text, kontext=None, zweit=None):
    return lb.benenne_text(text, kontext, zweit)


def test_unbekannter_absender_verstreute_woerter_bleiben_leer():
    text = "Sonnhalde\nKundenservice\nGlasbau\nRechnung\nGrosse Auswahl, Beratung und Montage\nMuehle Berg AG\n"
    assert _v(text).teile["absender"] != "Sonnhalde-Glasbau-Muehle-Berg"
    assert _v(text).teile["absender"] in ("", "Muehle-Berg")


def test_unbekannter_absender_nur_in_einer_lesung_gleich_bleibt_leer():
    eins = "Sonnhalde Glasbau AG\nWeg 1, 8000 Ort\nRechnung\n"
    zwei = "Sonnhalde Glasbau AG\nWeg 1, 8000 Ort\nRechnung\n"
    assert _v(eins, zweit=zwei).teile["absender"] == "Sonnhalde-Glasbau"          # beide gleich: gesetzt
    verlesen = "Sonnhalde Glasbau AG\nRechnung\n".replace("Glasbau", "Giasbau")
    assert _v(eins, zweit=verlesen).teile["absender"] == ""                       # Schreibweise nur in einer Lesung
    assert _v(eins, zweit=verlesen).alarm == 1


def test_domain_bestaetigt_die_schreibweise_ohne_zweite_lesung():
    eins = "Sonnhalde Glasbau AG\nwww.sonnhalde-glasbau.ch\nRechnung\n"
    verlesen = eins.replace("Glasbau AG", "Giasbau AG", 1)
    assert _v(eins, zweit=verlesen).teile["absender"] == "Sonnhalde-Glasbau"


def test_eine_lesung_gilt_als_beide():
    assert _v("Sonnhalde Glasbau AG\nWeg 1, 8000 Ort\nRechnung\n").teile["absender"] == "Sonnhalde-Glasbau"


def test_ziffern_in_woertern_sind_kein_sauberer_name_bekannte_aber_schon():
    assert _v("Beispi3l Glasbau AG\nWeg 1, 8000 Ort\nRechnung\n").teile["absender"] == ""
    bekannt = _ktx("4Wort-Glasbau")
    assert _v("4Wort Glasbau AG\nWeg 1, 8000 Ort\nRechnung\n", bekannt).teile["absender"] == "4Wort-Glasbau"


def test_bekannter_absender_mit_lesefehler_bekommt_die_schreibweise_der_ablage():
    ktx = _ktx("Talblick-Energie")
    v = _v("Talblick Energle AG\nWeg 1, 8000 Ort\nRechnung\n", ktx)
    assert v.teile["absender"] == "Talblick-Energie" and v.gewaehlt["absender"].quelle == "tolerant"
    assert lb.pruefe_beleg("absender", v.gewaehlt["absender"], "Talblick Energle AG\nWeg 1\nRechnung\n", ktx)


def test_zwei_gleich_nahe_bekannte_ergeben_keine_zuordnung():
    ktx = _ktx("Talblick-Energie", "Talblick-Energia")
    assert lb._bekannt_tolerant("Talblick Energic", ktx) is None
    assert _v("Talblick Energic AG\nWeg 1, 8000 Ort\nRechnung\n", ktx).teile["absender"] == ""


def test_tolerante_zuordnung_erst_ab_acht_zeichen():
    ktx = _ktx("Bauer-AG")
    assert lb._bekannt_tolerant("Bauei AG", ktx) is None


def test_anker_nur_im_empfaengerblock_oder_in_der_zahlzeile_wird_verworfen():
    text = "Absenderfirma Weg AG\nRechnung\n\nHerr Max Muster\nSonnhalde Glasbau\nMusterweg 1\n8000 Ort\n"
    assert lb._modell_absender("Sonnhalde Glasbau", text, None, lb.Kontext()) is None
    zahl = ("Absenderfirma Weg AG\nRechnung\nZahlbar an: Sonnhalde Glasbau AG\n"
            "IBAN CH93 0076 2011 6238 5295 7\n")  # gitleaks:allow
    assert lb._modell_absender("Sonnhalde Glasbau", zahl, None, lb.Kontext()) is None


def test_modell_absender_im_kopf_wird_gesetzt_woertlicher_ocr_text_nicht():
    text = "Sonnhalde Glasbau AG\nWeg 1, 8000 Ort\nRechnung\n"
    f = lb._modell_absender("Sonnhalde Glasbau", text, None, lb.Kontext())
    assert f is not None and f.wert == "Sonnhalde-Glasbau" and f.rolle == "kopf"
    assert lb._modell_absender("Sonnhalde Giasbau", text, None, lb.Kontext()) is None   # nur tolerant, nicht bekannt


def test_datum_nach_dem_scandatum_oder_in_der_zukunft_wird_verworfen():
    text = "Muster AG\nOrt, 12.03.2025\nRechnung\n"
    assert _v(text).teile["datum"] == "20250312"
    assert _v(text, lb.Kontext(scandatum="20250311")).teile["datum"] == ""
    assert _v(text, lb.Kontext(scandatum="20250312")).teile["datum"] == "20250312"
    zukunft = "Muster AG\nOrt, 12.03.2028\nRechnung\n"
    assert _v(zukunft).teile["datum"] == "" and _v(zukunft).alarm >= 1


def test_nur_faelligkeit_ergibt_kein_datum():
    assert _v("Muster AG\nRechnung\nZahlbar bis 12.03.2025\n").teile["datum"] == ""


def test_widersprechen_sich_die_lesungen_beim_datum_bleibt_es_leer():
    eins = "Muster AG\nOrt, 12.03.2025\nRechnung\n"
    assert _v(eins, zweit="Muster AG\nOrt, 12.03.2025\nRechnung\n").teile["datum"] == "20250312"
    assert _v(eins, zweit="Muster AG\nOrt, 17.03.2025\nRechnung\n").teile["datum"] == ""
    assert _v(eins, zweit="Muster AG\nRechnung\n").teile["datum"] == "20250312"   # die zweite nennt keines


FELDER = {"absender": "Sonnhalde Glasbau", "art": "Rechnung", "datum": "2025-03-12", "ordner": "02_Banken-Vorsorge"}
DOKUMENT = "Sonnhalde Glasbau AG\nWeg 1, 8000 Ort\nOrt, 12.03.2025\nRechnung\n"


def test_kombinationen_modell_regel_einig():
    regel = _v(DOKUMENT)
    modell_nur = {**FELDER, "absender": "Sonnhalde Glasbau", "datum": "2025-03-12"}
    v = lb.kombiniere(regel, modell_nur, DOKUMENT)
    assert v.teile == {"absender": "Sonnhalde-Glasbau", "art": "Rechnung", "datum": "20250312"}
    # Regeln ohne Ergebnis, das Modell ergaenzt (Anker vorhanden)
    leer = lb.Vorschlag()
    for modus in lb.KOMBINATIONEN:
        assert lb.kombiniere(leer, modell_nur, DOKUMENT, modus=modus).teile["art"] == "Rechnung"


def test_vorrang_je_modus_bei_widerspruch():
    text = ("Sonnhalde Glasbau AG\nWeg 1, 8000 Ort\nOrt, 12.03.2025\nRechnung\n"
            "Wir senden Ihnen diese Mitteilung zur Kenntnis.\n")
    regel = _v(text)
    assert regel.teile["art"] == "Rechnung"
    felder = {**FELDER, "art": "Mitteilung"}
    assert lb.kombiniere(regel, felder, text, modus="modell-vor-regel").teile["art"] == "Mitteilung"
    assert lb.kombiniere(regel, felder, text, modus="regel-vor-modell").teile["art"] == "Rechnung"
    assert lb.kombiniere(regel, felder, text, modus="einig-sonst-einzeln").teile["art"] == ""
    einig = lb.kombiniere(regel, {**FELDER, "art": "Rechnung"}, text, modus="einig-sonst-einzeln")
    assert einig.teile["art"] == "Rechnung"


def test_unbekannte_kombination_ist_ein_fehler_ohne_antwort_gilt_die_regel():
    regel = _v(DOKUMENT)
    with pytest.raises(ValueError):
        lb.kombiniere(regel, FELDER, DOKUMENT, modus="geraten")
    assert lb.kombiniere(regel, None, DOKUMENT) is regel


def test_gegenprobe_zehn_untergeschobene_absender_ohne_anker_kommen_nie_in_den_namen():
    erfunden = ["Zeltweg Handel", "Kornfeld Treuhand", "Blauberg Verlag", "Mondsee Garage", "Riedtal Apotheke",
                "Seeblick Werke", "Fuchsloch Verein", "Birkenau Praxis", "Tannegg Bank", "Lindenhof Versicherung"]
    text = "Sonnhalde Glasbau AG\nWeg 1, 8000 Ort\nOrt, 12.03.2025\nRechnung\n"
    regel = _v(text)
    for name in erfunden:
        for modus in lb.KOMBINATIONEN:
            v = lb.kombiniere(regel, {**FELDER, "absender": name}, text, modus=modus)
            wert = v.teile["absender"]
            assert wert in ("", "Sonnhalde-Glasbau"), (modus, wert)
        v = lb.kombiniere(lb.Vorschlag(), {**FELDER, "absender": name}, text, modus="modell-vor-regel")
        assert v.teile["absender"] == "" and v.alarm >= 1
        name_datei = lb.bilde_name(v.teile, "")
        assert name.split()[0] not in name_datei


def test_modell_datum_nur_mit_rolle_und_nicht_nach_dem_scan():
    text = "Sonnhalde Glasbau AG\nRechnung\nZahlbar bis 12.04.2025\nOrt, 12.03.2025\n"
    regel = _v(text)
    zahlbar = {**FELDER, "datum": "2025-04-12"}
    assert lb.kombiniere(lb.Vorschlag(kandidaten=regel.kandidaten), zahlbar, text).teile["datum"] == ""
    monat = {**FELDER, "datum": "2025-03"}
    assert lb.kombiniere(lb.Vorschlag(kandidaten=regel.kandidaten), monat, text).teile["datum"] == "20250312"
    spaet = lb.Kontext(scandatum="20250301")
    assert lb.kombiniere(lb.Vorschlag(kandidaten=regel.kandidaten), FELDER, text, spaet).teile["datum"] == ""


def test_modell_art_nur_wenn_ihre_form_im_text_steht():
    text = "Sonnhalde Glasbau AG\nWeg 1, 8000 Ort\nOrt, 12.03.2025\nRechnung\n"
    v = lb.kombiniere(lb.Vorschlag(), {**FELDER, "art": "Kontoauszug"}, text, modus="modell-vor-regel")
    assert v.teile["art"] == "" and v.alarm >= 1
    erfunden = lb.kombiniere(lb.Vorschlag(), {**FELDER, "art": "Erfunden"}, text, modus="modell-vor-regel")
    assert erfunden.teile["art"] == ""


def test_ordner_mit_modell_nur_wenn_zwei_quellen_einig_sind():
    ablage = tuple(("03_Ordner", f"Sonnhalde-Glasbau-Rechnung-2024010{i}.pdf") for i in range(1, 4))
    kategorien = (("02_Banken-Vorsorge", ("bank",)), ("03_Ordner", ("glasbau",)), ("04_Anderes", ()))
    ktx = lb.Kontext(ablage=ablage, kategorien=kategorien)

    def ordner(ktx, modell, e2=True):
        return lb.kombiniere(_v(DOKUMENT, ktx), {**FELDER, "ordner": modell}, DOKUMENT, ktx, modell_ordner=e2).ordner

    # Ablage und Stichwort sind sich einig, das Modell widerspricht
    assert ordner(ktx, "04_Anderes") == "03_Ordner"
    neu = lb.Kontext(kategorien=kategorien)
    assert ordner(neu, "04_Anderes", e2=False) == "03_Ordner"      # ohne Modellordner: Stichwort allein genuegt
    assert ordner(neu, "03_Ordner") == "03_Ordner"                 # Stichwort und Modell
    for modell in ("04_Anderes", "unsicher", "", "99_Erfunden"):   # eine Quelle allein, oder Widerspruch
        assert ordner(neu, modell) == lb.ORDNER_UNSICHER
    ohne_stichwort = lb.Kontext(kategorien=(("03_Ordner", ()), ("99_Sonstiges", ())))
    for modell in ("03_Ordner", "99_Sonstiges"):
        assert ordner(ohne_stichwort, modell) == lb.ORDNER_UNSICHER


def test_pruefe_name_prueft_den_fertigen_namen_gegen_dieselben_anker():
    ktx = _ktx("Talblick-Energie")
    text = "Talblick Energle AG\nWeg 1, 8000 Ort\nOrt, 12.03.2025\nRechnung\n"
    v = _v(text, ktx)
    name = lb.bilde_name(v.teile, "Scan20250312")
    assert name.startswith("Talblick-Energie-Rechnung-20250312") and lb.pruefe_name(name, v, text, "Scan20250312", ktx)
    fremd = lb.Vorschlag(teile=dict(v.teile), gewaehlt=dict(v.gewaehlt))
    assert not lb.pruefe_name(name, fremd, "Ganz anderer Text\nRechnung\n", "Scan20250312", ktx)


def test_vorschau_verwirft_ein_datum_nach_dem_scandatum_aus_dem_namen(tmp_path, monkeypatch):
    _pdf(tmp_path / "2025-02-18 10.22.31.pdf", BRIEF)       # Scan 18.2.2025, Briefdatum 12.3.2025: nach dem Scan
    _vorschau(monkeypatch, tmp_path)
    plan = json.loads((tmp_path / "dok-namer-plan.json").read_text(encoding="utf-8"))
    teile = plan["eintraege"][0]["teile"]
    assert teile["datum"] == "" and plan["eintraege"][0]["alarm"] >= 1


def test_scandatum_von_name_sonst_dateizeit(tmp_path):
    _pdf(tmp_path / "IMG_0042.pdf", BRIEF)
    assert la.scandatum_von(tmp_path / "2025-02-18 10.22.31.pdf") == "20250218"
    assert len(la.scandatum_von(tmp_path / "IMG_0042.pdf")) == 8
    assert la.scandatum_von(tmp_path / "gibt-es-nicht.pdf") == ""


# --- 02-10: ab hier neue Regeln. Die Texte oberhalb dieser Zeile sind die Vergleichstexte «alle Schalter aus». ----

PROJEKT = Path(__file__).resolve().parent.parent
# Vor 02-10 am alten Code gerechnet (Teile, Ordner, Alarme je Text) bzw. ueber Auftrag, Schema, Listen und Profile.
ANZAHL_TEXTE = 165
ABDRUCK_TEILE = "1e6a9f8dd63fa8bc84b1331306b1fe3a4cdae34d426891321bd6b75a24dd8f99"
ABDRUCK_FEST = "7f2b301e5089ff08830c6766a3360bbff1cbbb4f546237c8650b779aecdd9387"


def _vergleichstexte():
    """evals/entwicklung und alle mehrzeiligen Texte dieser Datei oberhalb der Marke 02-10."""
    quelle = Path(__file__).read_text(encoding="utf-8").split("# --- 02-10: " + "ab hier")[0]
    return [p.read_text(encoding="utf-8") for p in sorted((PROJEKT / "evals" / "entwicklung").glob("*.txt"))] + sorted(
        {k.value for k in ast.walk(ast.parse(quelle))
         if isinstance(k, ast.Constant) and isinstance(k.value, str) and "\n" in k.value})


def test_alle_schalter_aus_gleiche_teile_wie_vor_02_10(monkeypatch):
    # Die Stichwoerter «bahn» und «sbb» (02-11) sind kein Schalter; der Vergleich rechnet mit der Vorlage von damals.
    echt = lb.waehle_kategorien
    monkeypatch.setattr(lb, "waehle_kategorien", lambda namen: tuple(
        (k, tuple(w for w in worte if w not in ("bahn", "sbb"))) for k, worte in echt(namen)))
    texte = _vergleichstexte()
    assert len(texte) == ANZAHL_TEXTE
    ktx = replace(lb.lade_kontext(PROJEKT / "evals" / "entwicklung" / "kontext.json"), scandatum="20251231",
                  regeln=ALLE_AUS)
    assert not any(vars(ktx.regeln).values())
    ergebnis = []
    for i, text in enumerate(texte):
        for k in (lb.Kontext(scandatum="20251231", regeln=ALLE_AUS), ktx):
            for zweit in (None, texte[(i + 1) % len(texte)]):
                v = lb.benenne_text(text, k, zweit)
                for x in (v, *(lb.kombiniere(v, FELDER, text, k, m, zweit=zweit, modell_ordner=True)
                               for m in lb.KOMBINATIONEN)):
                    ergebnis.append([x.teile, x.ordner, x.alarm])
    roh = json.dumps(ergebnis, sort_keys=True).encode()
    assert hashlib.sha256(roh).hexdigest() == ABDRUCK_TEILE


def test_auftrag_schema_arten_ordnerschluessel_und_profile_bleiben_byteweise_gleich():
    fest = [lm.auftrag(("a", "b")), lm.schema(("a", "b")), lm.nuextract_vorlage(("a", "b")), list(lb.ARTEN.items()),
            [k for k, _ in lb.waehle_kategorien([])], [k for k, _ in dok_namer.DONE_CATEGORIES_DEFAULT],
            lm.lade_profile()]
    roh = json.dumps(fest, sort_keys=True, ensure_ascii=False).encode()
    assert hashlib.sha256(roh).hexdigest() == ABDRUCK_FEST


def test_pruefe_name_monatsform_ist_dasselbe_belegte_datum_und_kein_rest():
    text = "Ort, 12.03.2025\nRechnung\n"
    v = lb.benenne_text("Ort Datum\n" + text)
    assert v.teile == {"absender": "", "art": "Rechnung", "datum": "20250312"}
    ok = lb.bilde_name(v.teile, "Scan_20250402")
    assert ok == "Rechnung-202503.pdf" and lb.pruefe_name(ok, v, text, "Scan_20250402")
    for falsch in ("Rechnung-20250312.pdf", "Rechnung-202504.pdf", "Rechnung-2025.pdf", "Rechnung.pdf",
                   "Rechnung-202503-Scan20250402.pdf", "Rechnung-202503-2.pdf"):
        assert not lb.pruefe_name(falsch, v, text, "Scan_20250402"), falsch
    nur = lb.Vorschlag(teile={"absender": "", "art": "", "datum": "20250312"}, gewaehlt=v.gewaehlt)
    assert not lb.pruefe_name("202503.pdf", nur, text, "Scan_20250402")


def test_alte_teilnamen_mit_scan_lehren_weiter_nichts():
    assert lb._ablagename("Talblick-Rechnung-Scan20250402.pdf") is None
    assert lb._ablagename("Talblick-Scan-20250402.pdf") is None
    assert lb._ablagename("Talblick-Rechnung-20250402.pdf") == ["Talblick", "Rechnung"]


# --- 02-10 Task 2: Datumsrollen (datum_neu) -----------------------------------------------------------------

DATUM_NEU = lb.Kontext(scandatum="20261124", regeln=lb.Regelwahl(datum_neu=True))


def _d(text, zweit=None, kontext=DATUM_NEU):
    v = lb.benenne_text(text, kontext, zweit)
    fund = v.gewaehlt.get("datum")
    assert bool(fund) == bool(v.teile["datum"])
    if fund:
        assert lb.pruefe_beleg("datum", fund, text, kontext)
        anders = replace(fund, wert=lb.date(2019, 1, 1).strftime("%Y%m%d")[: len(fund.wert)])
        assert not lb.pruefe_beleg("datum", anders, text, kontext)          # ein anderer Wert ist nie belegt
        assert not lb.pruefe_beleg("datum", fund, "Ganz anderer Text\n", kontext)
    return v.teile["datum"]


@pytest.mark.parametrize("text,erwartet", [
    ("Muster AG\nOrt, 12.03.2025\nRechnung\n", "20250312"),
    ("Muster AG\nRechnung\nRechnungsdatum: 12.03.2025\nZahlbar bis 11.04.2025\n", "20250312"),
    ("Muster AG\nOrt, 12.03.2025\nOrt, 14.03.2025\nRechnung\n", "202503"),
    ("Muster AG\nOrt, 12.03.2025\nOrt, 14.04.2025\nRechnung\n", "2025"),
    ("Muster AG\nOrt, 12.03.2025\nOrt, 14.04.2024\nRechnung\n", ""),
    ("Muster AG\nRechnungsdatum 01.10.2025\nRechnungsdatum 01.11.2025\n", "2025"),
    ("Muster AG\nRechnung März 2025\n", "202503"),
    ("Muster AG\nRECHNUNG – Oktober 2025\n", "202510"),
    ("Muster AG\nRechnung März 2025\nOrt, 2. April 2025\n", "20250402"),          # Brief vor Titelmonat
    # Auszug: Periode
    ("Bank\nKontoauszug\nPeriode 01.03.2025 - 31.03.2025\n", "202503"),
    ("Bank\nKontoauszug\nPeriode 01.03. – 31.03.2025\n", "202503"),
    ("Bank\nKontoauszug\nvom 1. bis 31. März 2025\n", "202503"),
    ("Bank\nKontoauszug\nvom 1. März bis 31. März 2025\n", "202503"),
    ("Bank\nKontoauszug\nPeriode vom 01.03.2025\nbis 31.03.2025\n", "202503"),
    ("Bank\nKontoauszug\nPeriode: 2025-03-01 bis 2025-03-31\n", "202503"),
    ("Bank\nKontoauszug\nPeriode 1.3.25 - 31.3.25\n", "202503"),
    ("Banque\nRelevé de compte\ndu 1er mars au 31 mars 2025\n", "202503"),
    ("Bank\nKontoauszug vom 15.03.2025 bis 31.03.2025\n", "202503"),
    ("Kasse\nLeistungsabrechnung\nfür die Zeit vom 01.03.2025 bis 31.03.2025\n", "202503"),
    ("Bank\nKontoauszug\nPeriode 01.01.2025 - 31.03.2025\n", "2025"),
    ("Bank\nKontoauszug\nJanuar bis März 2025\n", "2025"),
    ("Bank\nDepotauszug\nPeriode 01.01.2025 - 31.12.2025\n", "2025"),
    ("Bank\nKontoauszug\nPeriode 01.12.2024 - 31.01.2025\n", ""),                  # zwei Jahre stehen da
    ("Bank\nKontoauszug\nPeriode 01.12. - 31.01.2025\n", "2025"),                  # nur das Jahr des Endes steht da
    ("Bank\nKontoauszug\nPeriode bis 31.03.2025\n", "2025"),                       # nur das Ende
    ("Bank\nKontoauszug\nPeriode bis 31.03.2025\nPeriode 01.01.2024 - 31.12.2024\n", ""),
    ("Bank\nKontoauszug\nPeriode 01.03.2025 - 31.03.2025\nVorperiode 01.03.2024 - 31.03.2024\n", ""),
    ("Bank\nKontoauszug\nPeriode 01.03.2025 - 31.03.2025\nJahr 01.01.2025 - 31.03.2025\n", "2025"),
    ("Muster AG\nRechnung\nPeriode 01.03.2025 - 31.03.2025\n", ""),               # Periode nur beim Auszug
    # Auszug: Stichtag, Jahr
    ("Bank\nZinsausweis\nper 31.12.2025\n", "202512"),
    ("Bank\nZinsausweis\nper 31.12.2025 Saldo\nper 30.06.2025\n", "2025"),
    ("Bank\nZinsausweis\nper 31.12.2025 per 31.12.2024\n", ""),
    ("Bank\nVorsorgeausweis 2025\nGuthaben per 31.12.2025\nGeburtsdatum: 12.07.1980\n", "202512"),
    ("Muster AG\nLohnausweis 2025\n", "2025"),
    ("Muster AG\nLohnabrechnung März 2025\nEintritt 01.02.2020\n", "202503"),
])
def test_datum_neu(text, erwartet):
    assert _d(text) == erwartet


def test_zwoelf_monatsauszuege_zwoelf_namen():
    namen = set()
    for m in range(1, 13):
        ende = 28 if m == 2 else 30
        v = lb.benenne_text(f"Regionalbank Talblick\nKontoauszug\nPeriode 01.{m:02d}.2025 - {ende}.{m:02d}.2025\n",
                            DATUM_NEU)
        namen.add(lb.bilde_name(v.teile, "x"))
    assert len(namen) == 12 and "Regionalbank-Talblick-Kontoauszug-202503.pdf" in namen


@pytest.mark.parametrize("zeilen", [
    "Hans Muster, geb. 15.03.1975", "Geburtsdatum\n15.03.1975", "Geburtsdatum: 15. März 1975",
    "Jahrgang 1975", "Versicherte Person: Lea Muster, 12.03.2015", "Vorsorgeausweis Jahrgang 1975",
    "Zahlbar bis Freitag, 5. Dezember 2025", "Zahlbar bis\n5. Dezember 2025", "Fällig: 01.12.2025",
    "Échéance: 05.12.2025", "Nächster Termin: 3. April 2025", "Freitag, 5. Dezember 2025, 19.30 Uhr",
    "Police gültig ab 01.01.2025", "Gültig 01.03.2025 - 31.03.2025", "Laufzeit 01.03.2025 bis 31.03.2025",
    "Eintritt 01.01.2025", "Valuta 05.12.2025", "03.09.2025 Kauf\n05.10.2025 Kauf", "12.11.2025 14:32", "12.11.2025",
    "05.09.2025 Einkauf CHF 20.00", "Der Betrag wird am 15.12.2025 per Lastschrift eingezogen.",
    "Wir haben vom 01.03.2025 bis 31.03.2025 leider für alle geschlossen.", "Datum\n03.09.2025\nKauf\n05.10.2025",
    "03.09.2025 - 05.09.2025 Miete 120.00", "Ihre Unterlagen sind am 12.03.2025 bei uns gut eingetroffen.",
    "Termin 01.03.2025 - 02.03.2025", "Kündigung auf Ende März 2025", "Einladung März 2025",
])
@pytest.mark.parametrize("art", ["Rechnung", "Kontoauszug"])
def test_datum_neu_nie_aus_geburt_frist_termin_gueltigkeit_buchung_satz_oder_unbeschriftet(zeilen, art):
    text = f"Muster AG\n{art}\n{zeilen}\n"
    assert _d(text) == ""
    regel = lb.benenne_text(text, DATUM_NEU)
    for tag in ("1975-03-15", "1975-03", "2015-03-12", "2025-12-05", "2025-04-03", "2025-03-31", "2025-03",
                "2025-09-03", "2025-11-12", "2025-01-01", "2025-12"):
        v = lb.kombiniere(regel, {**FELDER, "absender": "", "art": art, "datum": tag}, text, DATUM_NEU,
                          "modell-vor-regel")
        assert v.teile["datum"] == "" and v.alarm >= 1, tag


@pytest.mark.parametrize("block", [
    "Lea Beispiel\n12. März 1980\nWeg 1\n8000 Ort", "Frau Lea Beispiel\n12. März 1980\nWeg 1\n8000 Ort",
    "Frau\nLea Beispiel\n12. März 1980\nWeg 1\n8000 Ort", "Lea Beispiel, 12.03.1980\nWeg 1\n8000 Ort",
    "Herr Max Beispiel\n12. März 1980", "Lea Beispiel\n12.03.1980\nPostfach\n8000 Ort",
])
def test_datum_neu_geburtsdatum_unter_dem_namen_im_empfaengerblock(block):
    text = f"Talblick Energie AG\n{block}\nRechnung\nKundin Beispiel\n"
    funde = lb.kandidaten(text, DATUM_NEU)["datum"]
    assert [f.rolle for f in funde] == ["geburt"] and _d(text) == ""
    assert _d(f"Talblick Energie AG\n{block}\nOrt, 2. April 2025\nRechnung\n") == "20250402"


def test_datum_neu_briefdatum_unter_der_adresse_und_neben_dem_ort_bleibt():
    assert _d("Talblick AG\nFrau Lea Beispiel\nWeg 1\n8000 Ort\n12. März 2025\nRechnung\n") == "20250312"
    assert _d("Gemeinde Musterdorf\nHerr Max Beispiel Musterdorf, 12. März 2025\nWeg 1\n8000 Musterdorf\n") \
        == "20250312"


def test_datum_neu_modell_gleiche_rollen_und_hoechstens_so_genau():
    def modell(text, datum, modus="modell-vor-regel", kontext=DATUM_NEU, art="Kontoauszug", zweit=None):
        regel = lb.benenne_text(text, kontext, zweit)
        v = lb.kombiniere(lb.Vorschlag(kandidaten=regel.kandidaten), {"datum": datum, "art": art}, text, kontext, modus,
                          zweit=zweit)
        fund = v.gewaehlt.get("datum")
        assert fund is None or lb.pruefe_beleg("datum", fund, text, kontext)
        return v.teile["datum"], v.alarm

    auszug = "Bank\nKontoauszug\nPeriode 01.03.2025 - 31.03.2025\n"
    assert modell(auszug, "2025-03-31") == ("202503", 0) and modell(auszug, "2025-03-01") == ("202503", 0)
    assert modell(auszug, "2025-03-15") == ("", 1)                                # steht so nicht da
    assert modell(auszug, "2025-03-31", art="")[0] == ""                          # ohne Auszug keine Periode
    jahr = "Bank\nKontoauszug\nPeriode 01.01.2025 - 31.12.2025\n"
    assert modell(jahr, "2025-12-31") == ("2025", 0)
    zwei = "Muster AG\nOrt, 12.03.2025\nOrt, 14.03.2025\nRechnung\n"
    assert modell(zwei, "2025-03-12", art="Rechnung") == ("202503", 0)
    fremd = "Muster AG\nOrt, 12.03.2025\nOrt, 14.04.2024\nRechnung\n"
    assert modell(fremd, "2025-03-12", art="Rechnung") == ("", 1)                 # mehrdeutig: Alarm
    brief = "Muster AG\nOrt, 12.03.2025\nRechnung\n"
    assert modell(brief, "2025-03", art="Rechnung") == ("20250312", 0)
    assert modell(brief, "2025-03-12", art="Rechnung", zweit=brief.replace("12.", "17.")) == ("202503", 0)
    assert modell(brief, "2025-03-12", art="Rechnung", zweit=brief.replace("2025", "2023"))[0] == ""
    assert modell(brief, "2025-03-12", art="Rechnung", kontext=replace(DATUM_NEU, scandatum="20250311")) == ("", 1)


def test_datum_neu_zwei_lesungen_gemeinsame_genauigkeit_oder_leer():
    eins = "Muster AG\nOrt, 12.03.2025\nRechnung\n"
    assert _d(eins, eins) == "20250312"
    assert _d(eins, eins.replace("12.", "17.")) == "202503"
    assert _d(eins, eins.replace("12.03", "17.08")) == "2025"
    assert _d(eins, eins.replace("2025", "2023")) == ""
    assert _d(eins, "Muster AG\nRechnung\n") == "20250312"


def test_datum_neu_nach_dem_scandatum_leer_auch_gekuerzt():
    spaet = replace(DATUM_NEU, scandatum="20250320")
    for text in ("Bank\nKontoauszug\nPeriode 01.03.2025 - 31.03.2025\n", "Bank\nZinsausweis\nper 31.03.2025\n",
                 "Muster AG\nOrt, 12.03.2025\nOrt, 24.03.2025\nRechnung\n", "Muster AG\nRechnung April 2025\n"):
        v = lb.benenne_text(text, spaet)
        assert v.teile["datum"] == "" and v.alarm == 1, text
    assert _d("Muster AG\nRechnung März 2025\n", kontext=spaet) == "202503"


def test_datum_neu_gekuerzter_wert_nur_mit_schalter_und_eigener_ableitung():
    text = "Bank\nKontoauszug\nPeriode 01.03.2025 - 31.03.2025\n"
    fund = lb.benenne_text(text, DATUM_NEU).gewaehlt["datum"]
    assert fund.quelle == "gekuerzt" and fund.fundstelle == "01.03.2025 - 31.03.2025" and fund.wert == "202503"
    assert not lb.pruefe_beleg("datum", fund, text, lb.Kontext())                 # Schalter aus
    for f in (replace(fund, wert="20250331"), replace(fund, wert="2025"), replace(fund, wert="202504"),
              replace(fund, rolle="brief"), replace(fund, rolle="geburt"), replace(fund, stellen=3),
              replace(fund, fundstelle="01.03.2025 - 30.04.2025")):
        assert not lb.pruefe_beleg("datum", f, text, DATUM_NEU)
    name = lb.bilde_name({"absender": "", "art": "Kontoauszug", "datum": "202503"}, "x")
    v = lb.Vorschlag(teile={"absender": "", "art": "Kontoauszug", "datum": "202503"},
                     gewaehlt=lb.benenne_text(text, DATUM_NEU).gewaehlt)
    assert lb.pruefe_name(name, v, text, "x", DATUM_NEU)


def test_datum_neu_jahr_ist_im_titel_verankert():
    text = "Bank\nSteuerauszug\nGeburtsdatum: 12.07.1980\nKundennummer 2025\n"
    for jahr in ("1980", "2025"):
        assert not lb.pruefe_beleg("datum", lb.Fund(jahr, "jahr", 1, jahr, "jahr", 8), text, DATUM_NEU)
    assert _d("Bank\nSteuerauszug 2025\n") == "2025"


def test_datum_neu_die_saetze_der_entwicklung_kein_falsches_datum():
    faelle = json.loads((PROJEKT / "evals" / "entwicklung" / "expectations.json").read_text(encoding="utf-8"))
    assert faelle
    for pfad in sorted((PROJEKT / "evals" / "entwicklung").glob("*.txt")):
        text = pfad.read_text(encoding="utf-8")
        alt = lb.benenne_text(text, replace(DATUM_NEU, regeln=lb.Regelwahl())).teile["datum"]
        neu = _d(text)
        assert not neu or not alt or alt.startswith(neu) or neu.startswith(alt), pfad.name


# --- 02-10 Task 3: Absender (absender_neu, ablage_ab_eins), Herkunft ------------------------------------------

ABS_NEU = lb.Kontext(scandatum="20261124", regeln=lb.Regelwahl(absender_neu=True))


def _neu(kontext, **schalter):
    return replace(kontext, scandatum="20261124", regeln=lb.Regelwahl(**(schalter or {"absender_neu": True})))


@pytest.mark.parametrize("text,modell", [
    ("Retouren an: Talblick Glasbau AG\nRechnung\n", "Talblick Glasbau"),                 # Ruecksendezeile
    ("Bei Unzustellbarkeit zurück an\nTalblick Glasbau AG\nRechnung\n", "Talblick Glasbau"),
    ("PP Talblick Glasbau AG\nRechnung\n", "Talblick Glasbau"),                 # Frankatur
    ("Postage paid Talblick Glasbau AG\nRechnung\n", "Talblick Glasbau"),
    ("Steueramt\nRechnung\n", "Steueramt"),                                             # Behoerde ohne Namen
    ("Kantonales Steueramt\nAbteilung Finanzen\nRechnung\n", "Kantonales Steueramt"),
    ("Finanzdirektion\nSteueramt\nRechnung\n", "Finanzdirektion Steueramt"),
    ("Gemeindeverwaltung\nRechnung\n", "Gemeindeverwaltung"),
    ("Fachärztin für Innere Medizin Praxis\nRechnung\n", "Fachärztin für Innere Medizin"),   # Berufszusatz
    ("Eidg. dipl. Treuhänder\nRechnung\n", "Eidg. dipl. Treuhänder"),
    ("Dipl. Ingenieur\nRechnung\n", "Dipl. Ingenieur"),
    ("T a Glasbau AG\nRechnung\n", "T a Glasbau"),                                       # kurze Wortteile
    ("Ta Bl Ick Glasbau AG\nRechnung\n", "Ta Bl Ick Glasbau"),
])
def test_absender_neu_nie_regel_und_modell_gleich(text, modell):
    regel = lb.benenne_text(text, ABS_NEU)
    assert regel.teile["absender"] == ""
    v = lb.kombiniere(regel, {**FELDER, "absender": modell}, text, ABS_NEU, "modell-vor-regel")
    assert v.teile["absender"] == "" and v.alarm > regel.alarm


def test_absender_neu_ausschluesse_wirken_erst_mit_dem_schalter():
    aus = lb.Kontext(scandatum="20261124")
    assert _absender("Steueramt\nRechnung\n", aus) == "Steueramt"
    assert _absender("PP Talblick Glasbau AG\nRechnung\n", aus) != ""


@pytest.mark.parametrize("text,erwartet", [
    ("Regionalbank Talblick\nKontoauszug\n", "Regionalbank-Talblick"),
    ("Gemeinde Musterdorf\nAbteilung Finanzen\nRechnung\n", "Gemeinde-Musterdorf"),
    ("Kanton Musterland\nFinanzdirektion\nSteueramt\nRechnung\n", "Kanton-Musterland-Finanzdirektion-Steueramt"),
    ("Steueramt Musterdorf\nRechnung\n", "Steueramt-Musterdorf"),
    ("Talblick Kurier AG\nRechnung\n", "Talblick-Kurier"),                    # einziger echter Absender
    ("Talblick Glasbau AG\nSeetal Kurier GmbH\nRechnung\n", "Talblick-Glasbau"),
    ("Seetal Logistik AG\nTalblick Glasbau AG\nRechnung\n", "Talblick-Glasbau"),
    ("Dr. med. Lea Muster Praxis\nRechnung\n", "Dr-med-Lea-Muster-Praxis"),
    ("Dr. Muster Treuhand AG\nRechnung\n", "Dr-Muster-Treuhand"),             # ein kurzer Wortteil genuegt nicht
])
def test_absender_neu_gegenfaelle(text, erwartet):
    assert _absender(text, ABS_NEU) == erwartet
    v = lb.kombiniere(lb.benenne_text(text, ABS_NEU), {**FELDER, "absender": erwartet.replace("-", " ")}, text,
                      ABS_NEU, "modell-vor-regel")
    assert v.teile["absender"] == erwartet


def test_absender_neu_versanddienst_neben_anderem_kandidaten_auch_beim_modell():
    text = "Talblick Glasbau AG\nSeetal Kurier GmbH\nRechnung\n"
    assert lb._modell_absender("Seetal Kurier", text, None, ABS_NEU) is None
    assert lb._modell_absender("Seetal Kurier", "Seetal Kurier GmbH\nRechnung\n", None, ABS_NEU).wert == "Seetal-Kurier"
    assert lb._modell_absender("Seetal Kurier", text, None, lb.Kontext()) is not None      # Schalter aus


FUELLUNG = "\n".join(f"Position {i} Arbeit und Material nach Aufwand" for i in range(20))


@pytest.mark.parametrize("fuss,erwartet", [
    ("Talblick Glasbau AG, Weg 1, 8000 Ort", "Talblick-Glasbau"),
    ("Seetal Garage CHE-123.456.789 MWST", "Seetal-Garage"),
    ("Regionalbank Seetal AG\nIBAN [IBAN]", ""),                      # Zahlstelle
    ("Talblick Glasbau AG\nIBAN [IBAN]", ""),
    ("Zahlbar an Talblick Glasbau AG", ""),
    ("Ein Betrieb der Talblick Gruppe AG", ""),                       # Satzteil
    ("Seetal Garage", ""),                                            # weder Rechtsform noch UID
    ("Talblick Glasbau AG\nSeetal Werkbau GmbH", ""),                 # zwei verschiedene
])
def test_absender_neu_fusszeile_wenn_der_kopf_keinen_hat(fuss, erwartet):
    text = f"Rechnung\n{FUELLUNG}\n{fuss}\n"
    assert _absender(text, ABS_NEU) == erwartet
    assert _absender(text, lb.Kontext(scandatum="20261124")) in ("", "Seetal-Garage")
    kopf = f"Nordwind Werkbau GmbH\n{text}"
    assert _absender(kopf, ABS_NEU) == "Nordwind-Werkbau"


def test_absender_neu_listen_nennen_nur_gattungen():
    gattung = (lb._VERSAND_WORT | lb._BERUF_WORT | lb._BEHOERDE_FUELL | set(lb._VERSAND_ENDE) | set(lb._BERUF_ENDE)
               | set(lb._GELDINSTITUT_ENDE) | set(lb._BEHOERDE_EIGENSCHAFT))
    assert all(w == dok_namer._fold(w) for w in gattung)       # gefaltet, sonst traefen sie nie


def test_absender_neu_was_in_absender_yaml_steht_gilt_immer():
    ktx = _neu(lb.Kontext(aliase={"Steueramt": "Steueramt"}))
    assert _absender("Steueramt\nRechnung\n", ktx) == "Steueramt"


def _ein(name="Talblick-Energie", **weiteres):
    ablage = (("02_Banken-Vorsorge", f"{name}-Rechnung-20240101.pdf"),)
    return lb.Kontext(ablage=ablage, scandatum="20261124", **weiteres)


def test_ablage_ab_eins_exakt_ab_einer_tolerant_ab_zwei():
    an = lb.Regelwahl(ablage_ab_eins=True)
    text = "Talblick Energie\nRechnung\n"
    assert _absender(text, _ein(regeln=ALLE_AUS)) == "" and _absender(text, _ein(regeln=an)) == "Talblick-Energie"
    v = lb.benenne_text(text, _ein(regeln=an))
    assert v.gewaehlt["absender"].quelle == "ablage"
    fast = "Talblick Energle\nRechnung\n"
    assert _absender(fast, _ein(regeln=an)) == "" and lb._nahe_bekannte("Talblick Energle", _ein(regeln=an)) == {}
    zwei = replace(_ktx("Talblick-Energie"), regeln=an)
    assert lb._bekannt_tolerant("Talblick Energle", zwei) == "Talblick-Energie"
    mehrdeutig = replace(_ktx("Talblick-Energie", "Talblick-Energia"), regeln=an)
    assert lb._bekannt_tolerant("Talblick Energic", mehrdeutig) is None
    # der Ordner braucht weiterhin zwei Dateien
    assert lb._ordner_aus_ablage("Talblick-Energie", _ein(regeln=an), {"02_Banken-Vorsorge"}) == ""


def test_wissen_traegt_herkunft_und_anzahl_und_kennt_keine_eigenen_ergebnisse():
    ktx = replace(_ktx("Talblick", "Seetal"), aliase={"Tal Blick GmbH": "Talblick"})
    w = lb.wissen(ktx)
    assert w["talblick"] == lb.Bekannt("Talblick", "alias", 0) and w["seetal"] == lb.Bekannt("Seetal", "ablage", 2)
    eigen = replace(ktx, aliase={}, eigene=frozenset(ktx.ablage[:1]))
    assert lb.wissen(eigen)["talblick"].anzahl == 1
    assert _absender("Talblick\nRechnung\n", replace(eigen, regeln=ALLE_AUS)) == ""
    for regeln in (ALLE_AUS, lb.Regelwahl()):
        ganz = replace(ktx, aliase={}, eigene=frozenset(ktx.ablage), regeln=regeln)
        assert lb.wissen(ganz) == {} and _absender("Talblick\nRechnung\n", ganz) == ""
        assert lb._ordner_aus_ablage("Talblick", ganz, {"02_Banken-Vorsorge"}) == ""


def test_niemand_schreibt_absender_yaml():
    import inspect
    for modul in (lb, la):
        quelle = inspect.getsource(modul)
        for zeile in quelle.splitlines():
            assert not ("absender.yaml" in zeile and ("write" in zeile or "open(" in zeile))


# --- 02-10 Task 4: zweite Lesung bei Verdacht (zweite_lesung) --------------------------------------------------

ZWEI = lb.Regelwahl(zweite_lesung=True)


def _z(*namen, **weiteres):
    return replace(_ktx(*namen), scandatum="20261124", regeln=ZWEI, **weiteres)


def _pruef(text, pruef, kontext):
    v = lb.benenne_text(text, kontext, None, pruef)
    fund = v.gewaehlt.get("absender")
    if fund:
        quelle = pruef if fund.lesung == "pruef" else text
        assert lb.pruefe_beleg("absender", fund, quelle, kontext)
        name = lb.bilde_name(v.teile, "x")
        assert lb.pruefe_name(name, v, text, "x", kontext)
    return v.teile["absender"], v.alarm


@pytest.mark.parametrize("zeile,ja", [
    ("T a l b l i c k", True), ("T.a.l.b.l.i.c.k Energie", True), ("Tal.blick Energie AG", True),
    ("Tal|blick Energie", True), ("Ta1blick Energie AG", True), ("Talblick Energie AG", False),
    ("Talblick Energie S.A.", False), ("Dr.med. Lea Muster Praxis", False),
    ("www.talblick.ch info@tal.blick.ch", False),
    ("Ort, 12.03.2025", False), ("Weg 12a", False), ("Talblick Bau / Planung", False), ("H & M Muster AG", False),
])
def test_zerlegt(zeile, ja):
    assert lb._zerlegt(zeile) is ja
    assert lb.verdacht(f"{zeile}\nRechnung\n", _z()) is ja


def test_verdacht_fast_bekannter_name_nur_im_kopf_und_nicht_im_empfaengerblock():
    ktx = _z("Talblick-Energie")
    assert lb.verdacht("Talblick Energle AG\nRechnung\n", ktx)
    assert not lb.verdacht("Talblick Energie AG\nRechnung\n", ktx)
    assert not lb.verdacht("Nordwind AG\nRechnung\n", ktx)
    assert not lb.verdacht("Seetal Bau AG\nFrau\nL e a Beispiel\nWeg 1\n8000 Ort\nRechnung\n", ktx)
    assert not lb.verdacht("Seetal Bau AG\nRechnung\n" + FUELLUNG + "\nT a l b l i c k\n", lb.Kontext())


@pytest.mark.parametrize("text,pruef,erwartet,alarm", [
    ("T a l b l i c k E n e r g i e\nRechnung\n", "Talblick Energie\nRechnung\n", "Talblick-Energie", 0),
    ("T a l b l i c k Energie AG\nRechnung\n", "", "Talblick-Energie", 0),                 # OCR fehlt: bekannt genuegt
    ("T4lb1ick Ener9ie AG\nRechnung\n", "Talblick Energie AG\nRechnung\n", "Talblick-Energie", 0),   # nur OCR lesbar
    ("Tal.blick Energie\nRechnung\n", "Unlesbares\nRechnung\n", "Talblick-Energie", 0),
    ("T a l b l i c k E n e r g i e\nRechnung\n", "Seetal Garage\nRechnung\n", "", 1),   # verschiedene Bekannte
    ("Talblick Energle AG\nRechnung\n", "Seetal Garage AG\nRechnung\n", "", 1),
    ("Talblick Energle AG\nRechnung\n", "Talblick Energie AG\nRechnung\n", "Talblick-Energie", 0),
    ("Talblick Energle AG\nRechnung\n", "", "Talblick-Energie", 0),
    ("Talblick Energle AG\nRechnung\n", "Talblick Energle AG\nRechnung\n", "", 1),       # aehnlicher Name eines Dritten
    ("N o r d w i n d Handel AG\nRechnung\n", "N o r d w i n d Handel AG\nRechnung\n", "", 0),   # unbekannt, nie sauber
    ("N o r d w i n d Handlung AG\nRechnung\n", "Nordwind Handlung AG\nRechnung\n", "", 0),     # nur in einer sauber
    ("N o r d w i n d\nRechnung\nNordwind Handlung AG\n", "Nordwind Handlung AG\nRechnung\n", "Nordwind-Handlung", 0),
    ("Nord.wind Handlung AG\nRechnung\n", "Nord wind Handlung AG\nRechnung\n", "", 1),
    ("Nord.wind Handlung AG\nRechnung\n", "", "", 1),                                     # OCR fehlt, unbekannt
    ("Nordwind Handlung AG\nRechnung\n", "", "Nordwind-Handlung", 0),                      # kein Verdacht: wie bisher
])
def test_zweite_lesung(text, pruef, erwartet, alarm):
    assert _pruef(text, pruef, _z("Talblick-Energie", "Seetal-Garage")) == (erwartet, alarm)


def test_zweite_lesung_schalter_aus_oder_ohne_pruef_lesung_wie_bisher():
    text = "Nord.wind Handlung AG\nRechnung\n"
    aus = replace(_z("Talblick-Energie"), regeln=lb.Regelwahl())
    heute = lb.benenne_text(text, aus)
    assert lb.benenne_text(text, aus, None, "ganz anders") == heute and heute.pruef is None
    an = lb.benenne_text(text, _z("Talblick-Energie"))
    assert an.teile == heute.teile and an.pruef is None


def test_zweite_lesung_beleg_stammt_aus_der_lesung_des_fundes():
    text, pruef = "T4lb1ick Ener9ie AG\nRechnung\n", "Talblick Energie AG\nRechnung\n"
    ktx = _z("Talblick-Energie")
    v = lb.benenne_text(text, ktx, None, pruef)
    assert v.gewaehlt["absender"].lesung == "pruef" and v.gewaehlt["art"].lesung == ""
    name = lb.bilde_name(v.teile, "x")
    assert lb.pruefe_name(name, v, text, "x", ktx)
    ohne = lb.Vorschlag(teile=v.teile, gewaehlt=v.gewaehlt)                  # ohne die Pruef-Lesung kein Beleg
    assert not lb.pruefe_name(name, ohne, text, "x", ktx)
    untergeschoben = replace(v.gewaehlt["absender"], lesung="")
    assert not lb.pruefe_beleg("absender", untergeschoben, text, ktx)
    for modus in lb.KOMBINATIONEN:                                          # die Pruef-Lesung geht mit
        k = lb.kombiniere(v, {"art": "Rechnung"}, text, ktx, modus)
        assert k.pruef == pruef and lb.pruefe_name(lb.bilde_name(k.teile, "x"), k, text, "x", ktx)


def test_zweite_lesung_gilt_auch_fuer_den_absender_des_modells():
    ktx = _z("Talblick-Energie", "Seetal-Garage")
    text = "Talblick Energle AG\nRechnung\n"
    for pruef, erwartet in (("Talblick Energie AG\n", "Talblick-Energie"), ("Seetal Garage AG\n", ""),
                            ("Talblick Energle AG\n", ""), ("", "Talblick-Energie")):
        regel = lb.Vorschlag(pruef=pruef)
        v = lb.kombiniere(regel, {"absender": "Talblick Energle"}, text, ktx, "modell-vor-regel")
        assert v.teile["absender"] == erwartet and v.alarm == (0 if erwartet else 1), pruef
    ohne = lb.kombiniere(lb.Vorschlag(), {"absender": "Talblick Energle"}, text, ktx, "modell-vor-regel")
    assert ohne.teile["absender"] == "Talblick-Energie"


def test_zweite_lesung_bekannte_wortmarke_im_kopf_vor_dem_dritten_im_fuss():
    ktx = _z("Talblick-Energie", "Seetal-Garage")
    text = f"T a l b l i c k E n e r g i e\nRechnung\n{FUELLUNG}\nSeetal Garage\n"
    assert lb.benenne_text(text, ktx).teile["absender"] == "Seetal-Garage"
    assert _pruef(text, "", ktx) == ("Talblick-Energie", 0)


# --- 02-11: ab hier. Die Texte oberhalb sind die Vergleichstexte «nach 02-10». --------------------------------

# Am Code nach 02-10 gerechnet: Teile, Alarme und Name je Text, Schalter aus 02-10 aus und an.
ANZAHL_TEXTE_02_10 = 272
ABDRUCK_NAMEN_02_10 = "1af7acef6732ffe8fe24a3b4f9a319d174f8a8b27c8543286ffb77891d4ae6e4"


def test_neue_schalter_aus_gleiche_namen_wie_nach_02_10():
    quelle = Path(__file__).read_text(encoding="utf-8").split("# --- 02-11: " + "ab hier")[0]
    texte = [p.read_text(encoding="utf-8") for p in sorted((PROJEKT / "evals" / "entwicklung").glob("*.txt"))] + sorted(
        {k.value for k in ast.walk(ast.parse(quelle))
         if isinstance(k, ast.Constant) and isinstance(k.value, str) and "\n" in k.value})
    assert len(texte) == ANZAHL_TEXTE_02_10
    basis = replace(lb.lade_kontext(PROJEKT / "evals" / "entwicklung" / "kontext.json"), scandatum="20261231",
                    regeln=ALLE_AUS)
    an = lb.Regelwahl(datum_neu=True, absender_neu=True, zweite_lesung=True, ablage_ab_eins=True)
    ergebnis = []
    for i, text in enumerate(texte):
        for k in (lb.Kontext(scandatum="20261231", regeln=ALLE_AUS), basis, replace(basis, regeln=an)):
            for zweit in (None, texte[(i + 1) % len(texte)]):
                v = lb.benenne_text(text, k, zweit, pruef=zweit)
                for x in (v, *(lb.kombiniere(v, FELDER, text, k, m, zweit=zweit, modell_ordner=True)
                               for m in lb.KOMBINATIONEN)):
                    ergebnis.append([x.teile, x.alarm, lb.bilde_name(x.teile, "Scan")])
    roh = json.dumps(ergebnis, sort_keys=True).encode()
    assert hashlib.sha256(roh).hexdigest() == ABDRUCK_NAMEN_02_10


# --- 02-11 Task 1: freier Titel (titel_frei), genaue Art (art_genau) ------------------------------------------

TITEL = lb.Kontext(scandatum="20261124", regeln=lb.Regelwahl(titel_frei=True))
GENAU = lb.Kontext(scandatum="20261124", regeln=lb.Regelwahl(art_genau=True))
KOPF = "Talblick Glasbau AG\nWeg 1\n8000 Ort\nHerrn\nMax Beispiel\nHofgasse 2\n8000 Ort\nOrt, 12. März 2025\n"
SCHLUSS = "Sehr geehrter Herr Beispiel\nWir senden Ihnen die Unterlagen.\n"


def _brief(*titel):
    return KOPF + "".join(f"{z}\n" for z in titel) + SCHLUSS


@pytest.mark.parametrize("zeilen,erwartet", [
    (("Kartenantrag",), "Kartenantrag"),
    (("Grundstückgewinnsteuer 2024",), "Grundstueckgewinnsteuer"),          # Jahr faellt weg
    (("Antrag für eine", "zusätzliche Karte"), "Antrag-fuer-eine-zusaetzliche-Karte"),
    (("Betreff: Neue Zugangsdaten",), "Neue-Zugangsdaten"),
    (("Betreff", "Kartenantrag"), "Kartenantrag"),
    (("KARTENANTRAG",), "Kartenantrag"),
])
def test_titel_frei_wird_inhalt(zeilen, erwartet):
    v = lb.benenne_text(_brief(*zeilen), TITEL)
    assert v.teile["art"] == erwartet
    assert v.gewaehlt["art"].quelle == "freier-titel"
    assert lb.pruefe_beleg("art", v.gewaehlt["art"], _brief(*zeilen), TITEL)


def test_titel_frei_ohne_empfaenger_nach_dem_briefdatum_oder_hinter_betreff():
    assert _t("Talblick Glasbau AG\nOrt, 12.03.2025\nUnser Zeichen: ab\nKartenantrag\n", TITEL)["art"] == "Kartenantrag"
    assert _t("Talblick Glasbau AG\nBetreff: Kartenantrag\n", TITEL)["art"] == "Kartenantrag"
    assert _t("Talblick Glasbau AG\nKartenantrag\n", TITEL)["art"] == ""      # ohne Anker: leer


def test_titel_frei_aus_heisst_heutiges_ergebnis():
    aus = lb.Kontext(scandatum="20261124")
    assert lb.benenne_text(_brief("Kartenantrag"), aus).teile["art"] == ""
    fund = lb.benenne_text(_brief("Kartenantrag"), TITEL).gewaehlt["art"]
    assert not lb.pruefe_beleg("art", fund, _brief("Kartenantrag"), aus)


def test_titel_frei_nur_wenn_keine_art_gewaehlt_ist_und_nur_genau_ein_kandidat():
    assert lb.benenne_text(_brief("Rechnung", "Kartenantrag"), TITEL).teile["art"] == "Rechnung"
    assert lb.benenne_text(_brief("Kartenantrag", "Zugangsdaten"), TITEL).teile["art"] == ""
    assert lb.benenne_text(_brief("Kartenantrag", "Kartenantrag"), TITEL).teile["art"] == "Kartenantrag"


@pytest.mark.parametrize("zeile", [
    "Talblick Glasbau",                  # Absender
    "Nordwind Werkbau GmbH",             # Firma
    "Sehr geehrte Damen",                # Anrede
    "Frau Lea Muster",
    "Max Beispiel",                      # Empfaengerzeile
    "Unterlagen Beispiel",               # Wort daraus
    "Hofgasse 7",                        # Adresse
    "Postfach",
    "8000 Ort",
    "Ort, 3. April 2025",                # Ortsdatum
    "Wir danken Ihnen herzlich",         # Satz
    "Alles ist bereit.",
    "Kundennummer: Kartenantrag",        # Beschriftung mit Doppelpunkt
    "Total CHF 20.00",                   # Betrag
    "Dossier 4711",                      # Nummer
    "Dossier Nr",
    "UVG",                               # Kuerzel
    "Antrag KVG",
    "www.talblick.ch",
    "Vertraulich",
    "Beilagen",
    "Ein viel zu langer Titel Mit Sehr Vielen Worten",
])
def test_titel_frei_nie(zeile):
    assert lb.benenne_text(_brief(zeile), TITEL).teile["art"] == ""


def test_titel_frei_zeile_unter_dem_logo_und_nach_dem_gruss_nie():
    assert _t("Talblick Glasbau AG\nKlarer Durchblick\nOrt, 12.03.2025\n", TITEL)["art"] == ""
    assert _t(KOPF + SCHLUSS + "Kartenantrag\n", TITEL)["art"] == ""
    assert _t("Talblick Glasbau AG\nOrt, 12.03.2025\nKundenname:\nLea Muster\n", TITEL)["art"] == ""
    assert _t(KOPF + "Kartenantrag\nHofgasse 3\n" + SCHLUSS, TITEL)["art"] == ""        # Namenszeile ueber Strasse


@pytest.mark.parametrize("name", [
    "Max Beispiel", "Max", "Beispiel", "Herr Beispiel", "Familie Beispiel", "Beispiel Max",
    "Dossier Beispiel", "Unterlagen für Max", "Max Beispiel 2024", "MAX BEISPIEL",
])
def test_titel_frei_zehn_gegenproben_kein_empfaengername_als_titel(name):
    v = lb.benenne_text(_brief(name), TITEL)
    assert v.teile["art"] == ""
    assert "Beispiel" not in lb.bilde_name(v.teile, "Scan")


def test_titel_frei_zwei_lesungen_gleich_oder_leer():
    text = _brief("Kartenantrag")
    assert lb.benenne_text(text, TITEL, zweit=text).teile["art"] == "Kartenantrag"
    assert lb.benenne_text(text, TITEL, zweit=_brief("Kartenamtrag")).teile["art"] == ""
    assert lb.benenne_text(text, TITEL, zweit=_brief()).teile["art"] == ""
    assert lb.benenne_text(text, TITEL, zweit="  \n").teile["art"] == "Kartenantrag"    # keine zweite Lesung


def test_titel_frei_name_traegt_nur_den_monat_und_lehrt_nichts(tmp_path):
    text = _brief("Kartenantrag")
    v = lb.benenne_text(text, TITEL)
    assert v.teile == {"absender": "Talblick-Glasbau", "art": "Kartenantrag", "datum": "20250312"}
    name = lb.bilde_name(v.teile, "Scan_20250402")
    assert name == "Talblick-Glasbau-Kartenantrag-202503.pdf"
    assert lb.pruefe_name(name, v, text, "Scan_20250402", TITEL)
    assert not lb.pruefe_name("Talblick-Glasbau-Kartenantrag-20250312.pdf", v, text, "Scan_20250402", TITEL)
    (tmp_path / "done").mkdir()
    (tmp_path / "done" / name).write_bytes(b"x")
    assert dok_namer.collect_known_senders(tmp_path / "done") == {}
    assert lb.sammle_absender([("01_X", name), ("01_X", name.replace("202503", "202504"))]) == {}


def test_titel_frei_modellart_geht_vor_und_modellabsender_teilt_kein_wort():
    text = _brief("Kartenantrag") + "Wir senden Ihnen auch den Kostenvoranschlag, wie besprochen und gewünscht.\n"
    regel = lb.benenne_text(text, TITEL)
    assert regel.teile["art"] == "Kartenantrag"
    for modus in lb.KOMBINATIONEN:
        v = lb.kombiniere(regel, {**FELDER, "art": "Kostenvoranschlag"}, text, TITEL, modus)
        assert v.teile["art"] == "Kostenvoranschlag", modus
        ohne = lb.kombiniere(regel, {**FELDER, "art": ""}, text, TITEL, modus)
        assert ohne.teile["art"] == "Kartenantrag", modus
    gleich = lb.Vorschlag(teile={"absender": "Kartenantrag", "art": "Kartenantrag", "datum": ""},
                          gewaehlt={"absender": lb.Fund("Kartenantrag", "kopf", 1, "Kartenantrag", "modell", 4),
                                    "art": regel.gewaehlt["art"]})
    assert lb.kombiniere(gleich, {**FELDER, "art": ""}, text, TITEL, "regel-vor-modell").teile["art"] == ""


@pytest.mark.parametrize("titel,erwartet", [
    ("Nebenkostenabrechnung 2024", "Nebenkostenabrechnung"),
    ("NEBENKOSTENABRECHNUNG", "Nebenkostenabrechnung"),
    ("Prämienabrechnung", "Praemienabrechnung"),
    ("Jahresrechnung", "Jahresrechnung"),
    ("Abrechnung", "Abrechnung"),
    ("Leistungsabrechnung", "Leistungsabrechnung"),
])
def test_art_genau_das_ganze_wort_im_titel(titel, erwartet):
    v = lb.benenne_text(_brief(titel), GENAU)
    assert v.teile["art"] == erwartet
    name = lb.bilde_name(v.teile, "Scan")
    assert name.endswith("-20250312.pdf") and lb.pruefe_name(name, v, _brief(titel), "Scan", GENAU)


def test_art_genau_aus_wie_heute_ziffernmix_und_fliesstext_bleiben_grundform():
    aus = lb.Kontext(scandatum="20261124")
    text = _brief("Nebenkostenabrechnung")
    assert lb.benenne_text(text, aus).teile["art"] == "Abrechnung"
    genau = lb.benenne_text(text, GENAU).gewaehlt["art"]
    assert not lb.pruefe_beleg("art", genau, text, aus)
    assert lb.benenne_text(_brief("Neb3nkostenabrechnung"), GENAU).teile["art"] == "Abrechnung"
    fliess = "Talblick Glasbau AG\nJahresrechnung folgt\nund so weiter\n"
    assert all(f.wert == "Rechnung" for f in lb.kandidaten(fliess, GENAU)["art"] if f.rolle == "text")


def test_art_genau_modellart_bekommt_das_ganze_wort_und_ordner_bleibt():
    text = _brief("Nebenkostenabrechnung")
    regel = lb.benenne_text(text, GENAU)
    for modus in lb.KOMBINATIONEN:
        v = lb.kombiniere(regel, {**FELDER, "art": "Abrechnung"}, text, GENAU, modus)
        assert v.teile["art"] == "Nebenkostenabrechnung", modus
    assert regel.ordner == lb.benenne_text(text, lb.Kontext(scandatum="20261124")).ordner


def test_jede_art_form_traegt_im_namen_ein_art_wort():
    # Daran erkennt `bilde_name` den freien Titel (kein Art-Wort): jede Form der Liste muss eines behalten.
    for formen in lb.ARTEN.values():
        for form in formen:
            assert lb._arten_in(lb._namensform(lb._WORT_RE.findall(form))), form


# --- 02-11 Task 2: Ordnerregel (ordner_regel), Stichwoerter Bahn und SBB ---------------------------------------

ORDNER_KAT = (("02_Bank", ("bank",)), ("03_Bau", ("glasbau",)), ("04_Anderes", ()), ("99_Rest", ()))


def _ordner(absender, ablage_in, modell="", einig=True, an=True, art=""):
    ablage = tuple((ordner, f"{absender}-Rechnung-2024010{i}.pdf") for ordner in ablage_in for i in range(1, 4))
    ktx = lb.Kontext(ablage=ablage, kategorien=ORDNER_KAT, regeln=lb.Regelwahl(ordner_regel=an))
    v = lb.Vorschlag(teile={"absender": absender, "art": art, "datum": ""})
    lb._setze_ordner(v, ktx, modell, einig=einig)
    return v.ordner


@pytest.mark.parametrize("absender,modell,heute,neu", [
    ("Talblick", "", "unsicher", "03_Bau"),              # Ablage allein
    ("Talblick", "unsicher", "unsicher", "03_Bau"),      # das Modell enthaelt sich: kein Widerspruch
    ("Talblick", "99_Rest", "unsicher", "03_Bau"),       # der Auffangordner ist keine Quelle
    ("Talblick", "03_Bau", "03_Bau", "03_Bau"),
    ("Talblick", "04_Anderes", "unsicher", "unsicher"),  # Modell widerspricht
    ("Glasbau", "04_Anderes", "03_Bau", "unsicher"),     # zwei gegen eines: mit Schalter Widerspruch
    ("Regionalbank", "", "unsicher", "unsicher"),        # Stichwort widerspricht der Ablage
    ("Regionalbank", "02_Bank", "02_Bank", "unsicher"),  # zwei gegen die Ablage
    ("Regionalbank-Glasbau", "", "unsicher", "03_Bau"),  # Stichwort nennt auch den Ordner der Ablage
])
def test_ordner_regel_mit_modell(absender, modell, heute, neu):
    assert _ordner(absender, ["03_Bau"], modell, an=False) == heute
    assert _ordner(absender, ["03_Bau"], modell, an=True) == neu


def test_ordner_regel_ohne_modell_widerspruch_ist_unsicher():
    assert _ordner("Regionalbank", ["03_Bau"], einig=False, an=False) == "03_Bau"
    assert _ordner("Regionalbank", ["03_Bau"], einig=False, an=True) == "unsicher"
    assert _ordner("Talblick", ["03_Bau"], einig=False, an=True) == "03_Bau"


def test_ordner_regel_ohne_ablage_wie_heute_und_ablage_braucht_zwei_dateien_und_80_prozent():
    for an in (False, True):
        assert _ordner("Regionalbank", [], "02_Bank", an=an) == "02_Bank"
        assert _ordner("Regionalbank", [], "", an=an) == "unsicher"
        assert _ordner("Talblick", ["03_Bau", "04_Anderes"], "", an=an) == "unsicher"       # je die Haelfte
    eine = lb.Kontext(ablage=(("03_Bau", "Talblick-Rechnung-20240101.pdf"),), kategorien=ORDNER_KAT,
                      regeln=lb.Regelwahl(ordner_regel=True))
    v = lb.Vorschlag(teile={"absender": "Talblick", "art": "", "datum": ""})
    lb._setze_ordner(v, eine, einig=True)
    assert v.ordner == "unsicher"


@pytest.mark.parametrize("wort,ordner", [
    ("SBB", "08_Auto-Mobilitaet"), ("Talblick-Bahn", "08_Auto-Mobilitaet"),
    ("Bahnhofstrasse", "unsicher"), ("Bahnhof-Kiosk", "unsicher"), ("Talblick-Sbbau", "unsicher"),
])
def test_bahn_und_sbb_fuehren_zu_mobilitaet(wort, ordner):
    assert lb.ordner_fuer(wort, "", lb.Kontext()) == ordner


def test_jeder_neue_schalter_ist_ueber_regel_setzbar():
    import lokal_eval
    for name in ("titel_frei", "art_genau", "ordner_regel"):
        ktx = lokal_eval.wende_regeln(lb.Kontext(regeln=ALLE_AUS), lokal_eval.regeln_aus_args([f"{name}=1"]))
        assert [n for n, an in vars(ktx.regeln).items() if an] == [name]

def test_vorgabe_ist_die_gemessene_fassung_s6():
    assert [n for n, an in vars(lb.Regelwahl()).items() if an] == ["ablage_ab_eins"]
    assert lb.Kontext().regeln == lb.Regelwahl()
