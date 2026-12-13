"""Datumsregeln nach des Nutzers echten Briefen (Plan 03-05x Teil B, Task 4, Entscheidungstabelle G1).

Je gebaute Klasse ein erfundener Brief mit genau dem gezaehlten Muster (`test_klasse_<name>`) und eine Gegenprobe, in
der der Ausschluss richtig war und bleibt (`test_gegenprobe_<name>`). Belege (Fassung 1, lern):
`faellig_wort_nach_datum` 5, `faellig_nur_bis` 3, `kopf_zeile_15_19` + `kopf_zeile_20_29` 1 + 2,
`kopf_einzige_ortszeile` / `kopf_ohne_besseren` 3 / 3. Die Texte sind frei erfunden und bilden nur die Struktur der
Klasse nach: Gelaender, kein Qualitaetsbeleg.
"""

from __future__ import annotations

import lokal_datum as ld

KOPF = "Musterkasse AG\nBeispielweg 7, 9999 Talhausen"


def _fuell(n: int) -> str:
    return "\n".join(f"Textzeile {i} ohne Angabe" for i in range(n))


def _brief(zeile: str, vorher: int) -> str:
    """`zeile` auf dem Index `vorher + 2` der Seite (nach dem zweizeiligen Kopf)."""
    return f"{KOPF}\n{_fuell(vorher)}\n{zeile}" if vorher else f"{KOPF}\n{zeile}"


# --- faellig_wort_nach_datum: der Ausloeser steht rechts vom Datum (zwei Spalten in einer Zeile) ------------------

def test_klasse_faellig_wort_nach_datum():
    assert ld.datum_nach_regel([_brief("Musterdorf, 3. März 2025      zahlbar bis 2. April 2025", 3)]) == "20250303"
    assert ld.datum_nach_regel(["Rechnungsdatum 05.02.2024   Zahlbar innert 30 Tagen"]) == "20240205"
    kandidaten = ld.datum_kandidaten([_brief("Musterdorf, 3. März 2025      zahlbar bis 2. April 2025", 3)])
    assert [(k.wert, k.rang, k.ausgeschlossen) for k in kandidaten] == [
        ("20250303", 4, ""), ("20250402", None, "faellig")]


def test_gegenprobe_faellig_wort_nach_datum():
    """Ein Datum hinter dem Ausloeser bleibt ausgeschlossen; ebenso der Anfang einer Spanne «… bis …»."""
    for zeile in ("Zahlbar bis 06.03.2024", "Ihr Schreiben vom 10.01.2024", "Fällig am 2. April 2025",
                  "Datum 01.03.2025 bis 31.03.2025", "Leistung 01.03.2025 bis 31.03.2025"):
        assert ld.datum_nach_regel([_brief(zeile, 3)]) == "", zeile
    spanne = ld.datum_kandidaten([_brief("Datum 01.03.2025 bis 31.03.2025", 3)])
    assert {(k.wert, k.ausgeschlossen) for k in spanne} == {("20250301", "faellig"), ("20250331", "faellig")}


# --- faellig_nur_bis: «bis» zaehlt nur direkt vor einem Datum (hoechstens 3 Woerter dazwischen) ----------------------

def test_klasse_faellig_nur_bis():
    zeile = "Bitte den Betrag bis Ende des Monats zu überweisen. Rechnungsdatum: 3.3.2025"
    assert ld.datum_nach_regel([zeile]) == "20250303"


def test_gegenprobe_faellig_nur_bis():
    for zeile in ("Leistungen bis zum 31.3.2025", "bis spätestens am 2.4.2025", "Datum gilt bis 2. April 2025",
                  "Zahlbar bis 06.03.2024"):
        assert ld.datum_nach_regel([zeile]) == "", zeile
    # «bis» als reine Beschriftung auf der Zeile darueber gilt weiter fuer das Datum darunter
    assert ld.datum_nach_regel(["Zahlung bis\nDatum 3.3.2025"]) == ""


# --- kopf_zeile_15_19, kopf_zeile_20_29: «Ort, Datum» bis Zeile 28 gilt als Kopf ---------------------------------

def test_klasse_kopf_zeile_15_29():
    assert ld.KOPF_ZEILEN == 29
    for vorher in (14, 20, 26):                                     # Zeile 16, 22, 28 der Seite
        text = _brief("Musterdorf, 3. März 2025", vorher)
        assert ld.datum_nach_regel([text]) == "20250303", vorher
        assert [(k.rang, k.ausgeschlossen) for k in ld.datum_kandidaten([text])] == [(4, "")]


def test_gegenprobe_kopf_zeile_15_29():
    """Ab Zeile 29 bleibt «Ort, Datum» `kopf`, wenn eine zweite Ortszeile da ist; ein beschriftetes Datum geht vor."""
    zwei = _brief("Musterdorf, 3. März 2025\nBeispielhausen, 4. März 2025", 30)
    assert ld.datum_nach_regel([zwei]) == ""
    assert [k.ausgeschlossen for k in ld.datum_kandidaten([zwei])] == ["kopf", "kopf"]
    beschriftet = _brief("Rechnungsdatum 05.02.2025\n" + _fuell(10) + "\nMusterdorf, 3. März 2025", 3)
    assert ld.datum_nach_regel([beschriftet]) == "20250205"
    # Die Kopfregeln aus 03-05p (Ort im Briefkopf, Datum allein auf einer Kopfzeile) bleiben bei 15 Zeilen.
    assert ld.BRIEFKOPF_ZEILEN == 15
    assert ld.datum_nach_regel([_brief("15. November 2025", 16)]) == ""


# --- kopf_einzige_ortszeile und kopf_ohne_besseren: Rang 5 fuer die einzige Ortszeile -----------------------------

def test_klasse_kopf_einzige_ortszeile():
    text = _brief("Musterdorf, 3. März 2025\nWir danken für Ihre Zahlung.", 35)
    assert ld.datum_nach_regel([text]) == "20250303"
    gewaehlt = [(k.wert, k.rang) for k in ld.datum_kandidaten([text]) if k.gewaehlt]
    assert gewaehlt == [("20250303", 5)]


def test_gegenprobe_kopf_einzige_ortszeile():
    """Nur ohne besseren Kandidaten und nur als einzige Ortszeile der Seite."""
    zwei = _brief("Musterdorf, 3. März 2025\nBeispielhausen, 4. März 2025", 35)
    assert ld.datum_nach_regel([zwei]) == ""
    besser = f"{KOPF}\nDatum: 01.03.2025\n{_fuell(35)}\nMusterdorf, 3. März 2025"
    assert ld.datum_nach_regel([besser]) == "20250301"
    assert [k.ausgeschlossen for k in ld.datum_kandidaten([besser]) if k.wert == "20250303"] == ["kopf"]
    allein = f"{KOPF}\n15. November 2025\n{_fuell(35)}\nMusterdorf, 3. März 2025"        # Rang 5 im Kopf
    assert ld.datum_nach_regel([allein]) == "20251115"
    frist = _brief("Zahlbar bis\nMusterdorf, 3. März 2025", 35)                        # Beschriftung darueber
    assert ld.datum_nach_regel([frist]) == ""
