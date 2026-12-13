"""Zeitraum und Datum im Namen (Plan 03-05x Teil B, X-4.3): R20 («Zeitraum statt Datum», 2026-11-26) gilt nicht mehr.

2026-11-30 (F-P1-Nachtrag, «Zeitraum in der Art, erweitert»): `Praemie-Maerz-2025-20250215`, der Zeitraum steht
neben der Art, das Rechnungsdatum am Ende. Beleg G1 (Fassung 1, lern): `stufe_r20=13`. Die erfundenen Faelle hier
sind Gelaender, kein Qualitaetsbeleg; gemessen wird mit `testset messen` (Zeile `Wechsel`). Nur erfundene Werte.
"""

from __future__ import annotations

import datetime

import pytest

import ablage_benennen as ab
import ablage_entscheidung as en
import lokal_benennen_kopien as lbk
import lokal_probe as probe

PRAEMIE = {"gruppe": "korrespondenz", "absender": "Musterkasse", "was_ist_es": "Prämie", "titel": "", "person": "",
           "zeitraum": "2025-03", "datum": "20250215"}


@pytest.fixture(autouse=True)
def _heute(monkeypatch):
    monkeypatch.setattr(ab, "heute", lambda: datetime.date(2026, 11, 30))


def test_zeitraum_und_datum_im_namen():
    """Alle vier Bausteine liefern Zeitraum **und** Datum: `baue_name`, `zusammensetzen`, `fuelle_muster`,
    `datum_im_namen`."""
    soll = "Musterkasse-Praemie-Maerz-2025-20250215.pdf"
    assert probe.baue_name(PRAEMIE) == soll
    assert lbk.zusammensetzen(PRAEMIE, None, "Prämie") == soll
    assert lbk.zusammensetzen(PRAEMIE, "Musterkasse AG", "Prämienrechnung") == \
        "Musterkasse-AG-Praemienrechnung-Maerz-2025-20250215.pdf"                  # Titel je Firma (05n) bleibt Kern
    assert lbk.fuelle_muster(["Musterkasse", "Praemie", "{zeitraum}"], PRAEMIE) == soll
    assert ab.datum_im_namen("Musterkasse-Praemie-Maerz-2025.pdf", PRAEMIE, True) == soll


def test_ohne_datum_nur_zeitraum_ohne_zeitraum_wie_bisher():
    ohne_datum = {**PRAEMIE, "datum": ""}
    assert probe.baue_name(ohne_datum) == "Musterkasse-Praemie-Maerz-2025.pdf"
    assert lbk.zusammensetzen(ohne_datum, None, "Prämie") == "Musterkasse-Praemie-Maerz-2025.pdf"
    assert lbk.fuelle_muster(["Musterkasse", "Praemie", "{zeitraum}"], ohne_datum) == \
        "Musterkasse-Praemie-Maerz-2025.pdf"
    ohne_zeitraum = {**PRAEMIE, "zeitraum": ""}
    assert probe.baue_name(ohne_zeitraum) == "Musterkasse-Praemie-20250215.pdf"
    assert lbk.fuelle_muster(["Musterkasse", "Praemie", "{zeitraum}"], ohne_zeitraum) == \
        "Musterkasse-Praemie-20250215.pdf"
    # Ein unvollstaendiges Datum (Jahr, Monat) wiederholte nur den Zeitraum: es kommt nicht dazu.
    assert probe.baue_name({**PRAEMIE, "datum": "202502"}) == "Musterkasse-Praemie-Maerz-2025.pdf"


def test_kein_doppelter_zeitraum():
    """`ohne_zeitraum` verhindert weiter die Doppelung im Titel; das Datum kommt trotzdem dazu."""
    felder = {**PRAEMIE, "was_ist_es": "Rechnung", "titel": "Prämie März 2025"}
    assert probe.baue_name(felder) == "Musterkasse-Rechnung-Praemie-Maerz-2025-20250215.pdf"


def test_jahr_als_zeitraum_bleibt_vor_dem_datum():
    """Ein Jahreszeitraum am Namensende ist kein Datumsrest: `datum_im_namen` ersetzt ihn nicht."""
    felder = {**PRAEMIE, "zeitraum": "2025", "datum": "20250110"}
    assert ab.datum_im_namen("Musterkasse-Praemie-2025.pdf", felder, True) == "Musterkasse-Praemie-2025-20250110.pdf"
    assert probe.baue_name(felder) == "Musterkasse-Praemie-2025-20250110.pdf"
    # ohne Abrechnung und ohne gelesenes Jahr ab bleibt der bisherige Ersatz eines Jahr-Rests (05x-P)
    police = {**felder, "was_ist_es": "Police", "zeitraum": ""}
    assert ab.datum_im_namen("Musterkasse-Police-2025.pdf", police, False) == \
        "Musterkasse-Police-20250110.pdf"


def test_datum_nachtrag_haengt_datum_an_abrechnung():
    """Die Stufe entscheidung (`datum_nachtrag`) setzt das Datum hinter den Zeitraum (`im_namen`)."""
    felder, name, was = ab.datum_nachtrag(PRAEMIE, "Musterkasse-Praemie-Maerz-2025.pdf", [], "regel", True)
    assert (name, was) == ("Musterkasse-Praemie-Maerz-2025-20250215.pdf", "im_namen")
    assert felder == PRAEMIE


def test_logik_ort_5():
    """Der naechste `durchlauf` entscheidet Namen mit den neuen Regeln neu, ohne Felder neu zu holen."""
    assert en.LOGIK_ORT >= 5                     # 03-05x setzte 5; 03-05g erhoeht auf 6 (Steuer-Markierung)
