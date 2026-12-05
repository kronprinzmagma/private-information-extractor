"""Police und Vertrag mit dem Jahr, ab dem sie gelten (Welle 03-05x-P, X-5.1).

2026-11-30: «Police 2013». Nur was im Dokument steht, nie aus dem Briefdatum. Nur erfundene Werte.
"""

from __future__ import annotations

import datetime

import pytest

import ablage_benennen as ab
import lokal_benennen_kopien as lbk
import lokal_datum as ld
import lokal_probe as probe

BRIEF = "Musterversicherung AG\nMusterwil, 10. Januar 2025\n"
POLICE = {"gruppe": "korrespondenz", "absender": "Musterkasse", "was_ist_es": "Police", "titel": "", "person": "",
          "zeitraum": "2013", "datum": "20250110"}


@pytest.fixture(autouse=True)
def _heute(monkeypatch):
    monkeypatch.setattr(ab, "heute", lambda: datetime.date(2026, 11, 30))


def _benenne(monkeypatch, seite: str, art: str, zeitraum: str = "") -> dict:
    """`lokal_probe.benenne` mit einem erfundenen Modell: erster Blick die Felder, zweiter Blick ohne Einwand."""
    felder = {"was_ist_es": art, "gruppe": "korrespondenz", "absender": "Musterkasse", "titel": "", "person": "",
              "datum": "2025-01-10", "zeitraum": zeitraum}
    monkeypatch.setattr(probe, "frage", lambda _p, _b, schema: dict(felder) if schema is probe.SCHEMA else {})
    return probe.benenne([], "", [seite])


@pytest.mark.parametrize("zeile", [
    "Versicherungsbeginn: 01.01.2013",
    "Vertragsbeginn 1. Januar 2013",
    "Beginn der Versicherung: 01.01.2013",
    "Gültig ab 01.01.2013",
    "Diese Police gilt ab dem 1.1.2013.",
    "Versicherungsbeginn:\n01.01.2013",
    "Gültig ab:\n01.01.2013",
    "Versicherungsbeginn: Januar 2013",
    "Gültig ab 2013",
    "Début du contrat: 01.01.2013",
    "Inizio del contratto: 01.01.2013",
])
def test_police_jahr_ab(monkeypatch, zeile):
    ergebnis = _benenne(monkeypatch, BRIEF + zeile, "Police")
    assert ergebnis["felder"]["zeitraum"] == "2013"
    assert ergebnis["name"] == "Musterkasse-Police-2013-20250110.pdf"


def test_vertrag_jahr_ab(monkeypatch):
    ergebnis = _benenne(monkeypatch, BRIEF + "Vertragsbeginn: 01.03.2013", "Mietvertrag")
    assert ergebnis["name"] == "Musterkasse-Mietvertrag-2013-20250110.pdf"


@pytest.mark.parametrize("zeile", [
    "Gültig bis 31.12.2018",
    "Gültig vom 01.01.2013 bis 31.12.2018",
    "Gültig bis:\n31.12.2018",
    "Ungültig ab 01.01.2013",
    "Kündbar ab 01.01.2013",
    "Zahlbar ab 01.01.2013",
    "Versichert seit 01.01.2013",
    "Neue Ansätze ab 2013 CHF 120",
])
def test_gueltig_bis_kein_zeitraum(monkeypatch, zeile):
    ergebnis = _benenne(monkeypatch, BRIEF + zeile, "Police")
    assert ergebnis["felder"]["zeitraum"] == ""
    assert ergebnis["name"] == "Musterkasse-Police-20250110.pdf"


def test_widerspruechliche_jahre_und_jahr_des_modells_gelten_nicht(monkeypatch):
    """Zwei verschiedene Jahre ab: keines. Ein Jahr, das nur das Modell nennt, kommt nie in den Namen."""
    zwei = BRIEF + "Versicherungsbeginn: 01.01.2013\nGültig ab 01.01.2025"
    for seite in (zwei, BRIEF):
        ergebnis = _benenne(monkeypatch, seite, "Police", "2025")
        assert ergebnis["felder"]["zeitraum"] == ""
        assert ergebnis["name"] == "Musterkasse-Police-20250110.pdf"


def test_monat_vor_gueltig_ab(monkeypatch):
    """Ein Fund mit besserem Rang (Monat mit Bezug, Rang 2) schlaegt «gueltig ab» (Rang 6)."""
    seite = BRIEF + "Prämie März 2025\nGültig ab 01.01.2013"
    assert ld.jahr_ab_nach_regel([seite]) is None
    assert ld.zeitraum_text(ld.zeitraum_nach_regel([seite])) == "März-2025"
    assert _benenne(monkeypatch, seite, "Police")["felder"]["zeitraum"] == ""     # Police: nie ein Monat


def test_rechnung_ohne_police_kein_jahr_ab(monkeypatch):
    seite = BRIEF + "Prämienrechnung\nGültig ab 01.01.2025"
    assert ld.zeitraum_nach_regel([seite]) is None
    ergebnis = _benenne(monkeypatch, seite, "Prämienrechnung")
    assert ergebnis["felder"]["zeitraum"] == ""
    assert ergebnis["name"] == "Musterkasse-Praemienrechnung-20250110.pdf"


@pytest.mark.parametrize("zeitraum", ["2013-03", "2013-01 bis 2013-03", "2013-01 bis 2015-12"])
def test_tor_police_nur_ganzes_jahr(zeitraum):
    felder = {**POLICE, "zeitraum": zeitraum}
    assert probe.baue_name(felder) == "Musterkasse-Police-20250110.pdf"
    assert lbk.zusammensetzen(felder, None, "Police") == "Musterkasse-Police-20250110.pdf"


def test_tor_andere_art_bleibt_zu():
    felder = {**POLICE, "was_ist_es": "Heizkosten"}
    assert probe.baue_name(felder) == "Musterkasse-Heizkosten-20250110.pdf"
    assert lbk.zusammensetzen(felder, None, "Heizkosten") == "Musterkasse-Heizkosten-20250110.pdf"


def test_police_ist_keine_abrechnung():
    """Das Tor aendert die Entscheidungstabelle nicht: fuer die Police gilt weiter die Datumsregel."""
    assert ab.dokumentart(POLICE) == "korrespondenz"


@pytest.mark.parametrize("datum", ["20250110", "20130105"])
def test_kette_police(datum):
    """Alle Bausteine bis `datum_nachtrag`: das Jahr ab ist kein Datumsrest, auch nicht im Jahr des Datums."""
    felder = {**POLICE, "datum": datum}
    soll = f"Musterkasse-Police-2013-{datum}.pdf"
    assert probe.baue_name(felder) == soll
    assert lbk.zusammensetzen(felder, None, "Police") == soll
    assert lbk.fuelle_muster(["Musterkasse", "Police", "{zeitraum}"], felder) == soll
    assert ab.datum_im_namen("Musterkasse-Police-2013.pdf", felder, False) == soll
    assert ab.datum_nachtrag(felder, "Musterkasse-Police-2013.pdf", [], "regel", False) == (felder, soll, "im_namen")
    assert ab.datum_im_namen(soll, felder, False) == soll
