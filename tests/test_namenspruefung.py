"""Namensbereinigung und Pruefregeln (Plan 03-05h, Task 6, A-7 mit Nachfuehrung N-1 bis N-4).

Nur erfundene Namen. Entfernt wird im Betrieb nur, was im Lernteil des Testsets belegt ist (`BEREINIGEN_AKTIV`,
anfangs leer); die Tests der Bereinigung schalten die Regeln darum ausdruecklich ein.
"""

from __future__ import annotations

import datetime

import pytest

import ablage_benennen as ab
import ablage_entscheidung as en
import lokal_benennen_kopien as lbk
import lokal_probe as lp

ALLE = frozenset(lbk.BEREINIGUNG_REGELN)
HEUTE = datetime.date(2026, 12, 1)


def _f(absender: str, **mehr) -> dict[str, str]:
    return {"absender": absender, "was_ist_es": "", "titel": "", "person": "", "datum": "", "zeitraum": "",
            "gruppe": "korrespondenz", **mehr}


def _rein(stamm: str, felder: dict, regeln: frozenset[str] = ALLE) -> tuple[str, list[str], list[str]]:
    name, entfernt, meldungen = lbk.bereinige_name(f"{stamm}.pdf", felder, regeln)
    return name.removesuffix(".pdf"), entfernt, meldungen


@pytest.mark.parametrize(("roh", "absender", "sauber"), [
    ("Seeblick-Abrechnung-Abrechnungsuebersicht-2025", "Seeblick", "Seeblick-Abrechnungsuebersicht-2025"),
    ("Seeblick-Nebenkostenabrechnung-2024-Nebenkosten", "Seeblick", "Seeblick-Nebenkostenabrechnung-2024"),
    ("Bergdorf-Anstellungsbestaetigung-Anstellung-20240301", "Bergdorf",
     "Bergdorf-Anstellungsbestaetigung-20240301"),
    ("Seeblick-Strom-Rechnung-Strom-20240301", "Seeblick", "Seeblick-Strom-Rechnung-20240301"),
    ("Seeblick-Police-20240131", "Seeblick", "Seeblick-Police-20240131"),
    # der Absender-Teil zaehlt nicht mit: «Strom» in «Strombank» entfernt nichts
    ("Strombank-Strom-20240131", "Strombank", "Strombank-Strom-20240131"),
])
def test_bereinigung_doppelte_wortteile(roh, absender, sauber):
    name, entfernt, meldungen = _rein(roh, _f(absender))
    assert (name, meldungen) == (sauber, [])
    assert entfernt == ([] if sauber == roh else ["doppelt"])


def test_bereinigung_person_und_zeitraum_bleiben():
    name, entfernt, _m = _rein("Bergdorf-Kursbestaetigung-Kurs-Mia-Juni-2024",
                               _f("Bergdorf", person="Mia", zeitraum="2024-06"))
    assert name == "Bergdorf-Kursbestaetigung-Mia-Juni-2024" and entfernt == ["doppelt"]
    # die Person bleibt, auch wenn sie in einem anderen Teil steckt
    name, _e_, _m = _rein("Seeblick-Annalena-Anna-20240131", _f("Seeblick", person="Anna"))
    assert name == "Seeblick-Annalena-Anna-20240131"


@pytest.mark.parametrize("roh", [
    "Seeblick-Praemie-Maerz-2025-20250215", "Seeblick-Heizkosten-3-Quartal-2023", "Seeblick-Police-2013",
    "Seeblick-Police-2013-20250110", "Seeblick-Strom-Juli-September-2026-20261005",
    "Seeblick-Abo-November-2025-Januar-2026-20260102", "Seeblick-Auszug-202405", "Seeblick-Steuern-2023-2024",
])
def test_zeitraum_aus_05x_bleibt(roh):
    """N-4: Zeitraum und Datum im Namen sind geschuetzt; `nummer` trifft sie nie."""
    assert _rein(roh, _f("Seeblick")) == (roh, [], [])
    assert lbk.name_meldungen(f"{roh}.pdf", _f("Seeblick")) == []


@pytest.mark.parametrize(("roh", "absender", "regel", "sauber"), [
    ("Talblick-Rechnung-Musterweg-12-9999-Beispielhausen-20240131", "Talblick", "adresse",
     "Talblick-Rechnung-20240131"),
    ("Talblick-Rechnung-9999-Beispielhausen-20240131", "Talblick", "adresse", "Talblick-Rechnung-20240131"),
    ("Talblick-Police-12345678-20240131", "Talblick", "nummer", "Talblick-Police-20240131"),
    ("Seeblick-Garage-Rechnung-ZZZTEST0000000017-20240131", "Seeblick Garage", "fahrgestellnummer",
     "Seeblick-Garage-Rechnung-20240131"),
    ("TEW-Talblick-Energie-Werke-Rechnung-20240131", "TEW Talblick Energie Werke", "kuerzel_doppelt",
     "Talblick-Energie-Werke-Rechnung-20240131"),
])
def test_pruefregeln_melden(roh, absender, regel, sauber):
    """N-2: was erkannt wird, wird entfernt; unsicher erst, wenn danach kein Inhaltskern bleibt."""
    felder = _f(absender)
    assert lbk.name_meldungen(f"{roh}.pdf", felder) == [regel]
    assert _rein(roh, felder) == (sauber, [regel], [])


@pytest.mark.parametrize("roh", ["Talblick-Rechnung-Januar-2024", "Talblick-Police-Hausrat-20240131",
                                 "Talblick-Rechnung-2024-Beitrag-20240131", "Talblick-Konto-12345-20240131"])
def test_sauberer_name_ohne_meldung(roh):
    assert lbk.name_meldungen(f"{roh}.pdf", _f("Talblick")) == []
    assert _rein(roh, _f("Talblick")) == (roh, [], [])


def test_ohne_inhaltskern_bleibt_der_name_und_wird_gemeldet():
    roh = "Talblick-12345678-20240131"
    assert _rein(roh, _f("Talblick")) == (roh, [], ["nummer"])


def test_regel_ohne_beleg_nur_zaehler():
    """N-1: ohne Beleg im Lernteil aendert keine Regel einen Namen; gezaehlt wird sie trotzdem."""
    assert frozenset() == lbk.BEREINIGEN_AKTIV
    roh = "Talblick-Police-12345678-20240131.pdf"
    assert lbk.bereinige_name(roh, _f("Talblick")) == (roh, [], [])
    assert lbk.name_meldungen(roh, _f("Talblick")) == ["nummer"]
    felder = _f("Talblick", was_ist_es="Police", titel="12345678", datum="20240131")
    assert lbk.zusammensetzen_mit_meldungen(felder) == (roh, [])
    assert lbk.zusammensetzen(felder) == roh


def test_nur_aktive_regeln_aendern_namen(monkeypatch):
    monkeypatch.setattr(lbk, "BEREINIGEN_AKTIV", frozenset({"nummer"}))
    felder = _f("Talblick", was_ist_es="Police", titel="Anstellung 12345678", datum="20240131")
    assert lbk.zusammensetzen(felder) == "Talblick-Police-Anstellung-20240131.pdf"
    doppelt = _f("Talblick", was_ist_es="Anstellungsbestaetigung", titel="Anstellung", datum="20240131")
    assert lbk.zusammensetzen(doppelt) == "Talblick-Anstellungsbestaetigung-Anstellung-20240131.pdf"


def test_zusammensetzen_mit_meldungen(monkeypatch):
    monkeypatch.setattr(lbk, "BEREINIGEN_AKTIV", ALLE)
    felder = _f("Talblick", titel="12345678", datum="20240131")
    assert lbk.zusammensetzen_mit_meldungen(felder) == ("Talblick-12345678-20240131.pdf", ["nummer"])
    mit_titel = lbk.zusammensetzen_mit_meldungen(_f("TEW", datum="20240131"), "Talblick Energie Werke",
                                                 "Rechnung 12345678")
    assert mit_titel == ("Talblick-Energie-Werke-Rechnung-20240131.pdf", [])


def _ergebnis(**mehr) -> dict:
    felder = _f("Talblick", was_ist_es="Police", titel="Hausrat", datum="20240131")
    return {"status": "benannt", "name": "Talblick-Police-20240131.pdf", "felder": felder, "zweiter_blick": True,
            "pruefung": dict.fromkeys(lp.PRUEFBAR, "ja"), "gestrichen": [], **mehr}


def test_meldung_macht_unsicher():
    eintrag = {"urteil": "sauber"}
    assert ab.sicher(_ergebnis(meldungen=[]), eintrag, "Text " * 200, HEUTE) == ("sicher", [])
    urteil, gruende = ab.sicher(_ergebnis(meldungen=["nummer"]), eintrag, "Text " * 200, HEUTE)
    assert (urteil, gruende) == ("unsicher", ["name_angehaengt"])


def test_bestaetigter_name_bleibt_sicher(monkeypatch):
    """H3: ein vom Nutzer bestaetigter Name wird nicht geprueft, nicht bereinigt und nicht unsicher."""
    monkeypatch.setattr(lbk, "BEREINIGEN_AKTIV", ALLE)
    name = "Talblick-Police-12345678-20240131.pdf"
    felder = _f("Talblick", was_ist_es="Police", datum="20240131")
    e = en.Eingabe("d", f"04_Vers/Talblick/{name}", "Talblick-Police-20240131.pdf", "unsicher", felder,
                   bestaetigt={"name": name, "themenordner": "04_Vers"}, schluessel=("talblick", "police"))
    ergebnis = en.entscheide_alle([e], en.regeln_aus([e], []), lambda *_a: None, ("99_Archiv", "01_Steuern",
                                                                                 "98_Unklar"), {}, HEUTE)["d"]
    assert (ergebnis.name, ergebnis.nacharbeit) == (name, None)
