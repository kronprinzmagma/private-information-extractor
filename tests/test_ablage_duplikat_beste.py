"""Duplikate behalten die beste Fassung (Entscheid 2026-12-01: «ich will nicht selber entscheiden und es soll die
beste Version behalten und verbessern»).

Erkennung je Seite (andere Seitenreihenfolge, lange Sendungen), Lesefehler in einer Ziffer, schwache Lesung
(Enthaltensein), Schutz nur nach Zurueckholen, Rangfolge «beste Fassung», Zaehler der Pruefung. Nur erfundene Texte.
"""

from __future__ import annotations

import datetime
import random

import ablage_doppelte as ad
from tests.test_ablage_doppelte import lesefehler

HEUTE = datetime.date(2026, 12, 1)
FELDER = {"was_ist_es": "Police", "gruppe": "korrespondenz", "absender": "Zirkonwerk Lindenau AG",
          "titel": "Hausrat", "person": "", "datum": "2026-01-15", "zeitraum": ""}
THEMEN = ["Begleitbrief Verlaengerung Kundendienst Ansprechperson Unterlagen beiliegend freundlich",
          "Praemienabrechnung Rechnungsposten Grundpraemie Stempelsteuer Rabatt Zahlungsfrist Einzahlung",
          "Praemienabrechnung Fortsetzung Ratenzahlung Mahnspesen Verzugszins Zahlungsweise Lastschrift",
          "Police Hausrat Versicherungssumme Neuwert Unterversicherung Wohnadresse Fahrhabe Wertsachen",
          "Police Haftpflicht Privathaftpflicht Mieterschaden Selbstbehalt Deckungssumme Personenschaeden",
          "Police Glasbruch Mobiliarverglasung Kochflaechen Aquarien Sanitaereinrichtungen Ausschluesse",
          "Police Diebstahl Einbruchdiebstahl Beraubung einfacher Diebstahl auswaerts Fahrraeder Velos",
          "Police Schlussbestimmungen Kuendigung Vertragsdauer Gerichtsstand Datenschutz Mitteilungen"]


def sendung(zeichen_je_seite: int = 1200) -> list[str]:
    """Acht erfundene Seiten mit je eigenem Wortschatz, Seitennummer, Betrag und Nummer."""
    zufall = random.Random(11)
    seiten = []
    for nr, thema in enumerate(THEMEN, 1):
        woerter = thema.split()
        text = []
        while sum(len(w) + 1 for w in text) < zeichen_je_seite:
            text.append(zufall.choice(woerter) + ("." if zufall.random() < 0.1 else ""))
        seiten.append(f"Seite {nr} von 8\nPolice 5512340\n" + " ".join(text)
                      + f"\nPosition {nr} Betrag CHF {137 * nr}.{15 + nr}\nVertrag Nr. 7744{nr}12")
    return seiten


def schwach(seiten: list[str], anteil: float = 0.15) -> list[str]:
    """Eine schwache Lesung: nur ein Teil der Woerter, alle Zahlen erhalten."""
    zufall = random.Random(5)
    return [" ".join(w for w in s.split(" ") if zufall.random() < anteil or any(c.isdigit() for c in w))
            for s in seiten]


def kandidat(seiten: list[str], urteil: str = "sauber", felder: dict | None = None, pfad: str = "a.pdf",
             alter: int = 0, **info) -> dict:
    m = ad.merkmale_aus(seiten, [None] * len(seiten), felder or FELDER,
                        {"urteil": urteil, "abstand": 0.5, "seiten_gesamt": len(seiten), "leer": 0, **info}, [])
    return {"merkmal": m, "felder": felder or FELDER, "absender_id": "firma-1", "urteil": "sicher", "pfad": pfad,
            "alter": alter}


def gleich(a: dict, b: dict) -> tuple[bool, list[str]]:
    return ad.inhaltsgleich_nach_feldern(a, b, HEUTE)


# --- Erkennung -----------------------------------------------------------------------------------------------------

def test_andere_seitenreihenfolge_lange_sendung_gleich():
    """`-2` aus Lauf 3: gleiche Sendung, Seiten 1,7,8,2,3,4,5,6, mehr als `TEXT_MAX` Zeichen."""
    original = sendung(3500)
    assert sum(len(s) for s in original) > ad.TEXT_MAX
    umgeordnet = [lesefehler(original[n - 1], 0.06, n) for n in (1, 7, 8, 2, 3, 4, 5, 6)]
    ok, gruende = gleich(kandidat(original), kandidat(umgeordnet))
    assert ok, gruende


def test_seitenzuordnung_liefert_reihenfolge():
    original = sendung()
    umgeordnet = [original[n - 1] for n in (1, 7, 8, 2, 3, 4, 5, 6)]
    sim, zuordnung = ad.seiten_aehnlichkeit(kandidat(original)["merkmal"], kandidat(umgeordnet)["merkmal"])
    assert sim > 0.95
    assert zuordnung == {0: 0, 6: 1, 7: 2, 1: 3, 2: 4, 3: 5, 4: 6, 5: 7}
    assert ad.gleiche_folge(zuordnung) is False
    assert ad.gleiche_folge({i: i for i in range(8)}) is True


def test_wiederholte_nummer_einmal_falsch_gelesen_ist_kein_gegenbeweis():
    original = sendung()
    falsch = list(original)
    falsch[3] = falsch[3].replace("Police 5512340", "Police 5512840")  # 3 als 8 gelesen, auf den anderen Seiten richtig
    ok, gruende = gleich(kandidat(original), kandidat(falsch))
    assert ok, gruende


def test_einmalige_zahl_anders_bleibt_gegenbeweis():
    """Verschiedene Policen mit fortlaufender Nummer: eine Ziffer anders, ueberall gleich anders."""
    original = sendung()
    andere = [s.replace("Police 5512340", "Police 5512341") for s in original]
    ok, gruende = gleich(kandidat(original), kandidat(andere))
    assert not ok and "nummer" in gruende
    falsch = list(original)
    falsch[3] = falsch[3].replace("CHF 548.19", "CHF 546.19")          # einmaliger Betrag: nicht erklaerbar
    ok, gruende = gleich(kandidat(original), kandidat(falsch))
    assert not ok and "betrag" in gruende


def test_zwei_verschiedene_betraege_bleiben_gegenbeweis():
    original = sendung()
    anders = list(original)
    anders[3] = anders[3].replace("CHF 548.19", "CHF 612.40")
    ok, gruende = gleich(kandidat(original), kandidat(anders))
    assert not ok and "betrag" in gruende


def test_schwache_lesung_ist_enthalten():
    """`-3` aus Lauf 3: dieselbe Sendung, aber nur 15 % der Woerter gelesen (Urteil schlecht)."""
    original = sendung()
    duenn = schwach(original)
    assert ad.aehnlichkeit(kandidat(original)["merkmal"], kandidat(duenn)["merkmal"]) < ad.GLEICH_AB
    ok, gruende = gleich(kandidat(original), kandidat(duenn, urteil="schlecht"))
    assert ok, gruende
    assert ad.pruefe_paar(kandidat(original), kandidat(duenn, urteil="schlecht"), HEUTE)[2] == "schwach"


def test_schwache_lesung_mit_fremder_zahl_nicht_gleich():
    original = sendung()
    duenn = schwach(original)
    duenn[2] += "\nBetrag CHF 999.99"
    ok, gruende = gleich(kandidat(original), kandidat(duenn, urteil="schlecht"))
    assert not ok and "betrag" in gruende


def test_zeichensalat_nicht_gleich():
    zufall = random.Random(3)
    salat = ["".join(zufall.choice("xqzjkvw#%&") for _ in range(300)) for _ in range(8)]
    ok, gruende = gleich(kandidat(sendung()), kandidat(salat, urteil="schlecht"))
    assert not ok and "text" in gruende


def test_schwach_nur_bei_wenig_text_oder_schlechtem_urteil():
    original = sendung()
    stark, duenn = kandidat(original), kandidat(schwach(original))
    assert ad.schwache_lesung(stark["merkmal"], duenn["merkmal"])                      # unter 40 % der Woerter
    assert not ad.schwache_lesung(stark["merkmal"], kandidat(original)["merkmal"])
    assert ad.schwache_lesung(stark["merkmal"], kandidat(original, urteil="schlecht")["merkmal"])


def test_merkmal_fassung_3_ohne_klartext():
    m = kandidat(sendung())["merkmal"]
    assert m["fassung"] == ad.MERKMAL_FASSUNG == 3
    assert len(m["seiten_signaturen"]) == 8 and len(m["seiten_schindeln"]) == 8
    assert m["seitennummern"] == 1
    roh = repr(m)
    assert "Praemienabrechnung" not in roh and "548.19" not in roh and "774412" not in roh


def test_seitennummern_fallend_und_unbekannt():
    original = sendung()
    assert kandidat([original[n - 1] for n in (1, 7, 8, 2, 3, 4, 5, 6)])["merkmal"]["seitennummern"] == -1
    assert kandidat(["ohne Nummern"] * 3)["merkmal"]["seitennummern"] == 0


# --- Gruppen, Schutz, Rangfolge ------------------------------------------------------------------------------------

def drei() -> dict[str, dict]:
    """Lauf 3 nachgestellt: ohne Suffix, `-2` umgeordnet, `-3` schwach gelesen."""
    original = sendung()
    return {"ohne": kandidat(original, pfad="V/X-20260115.pdf", alter=3),
            "zwei": kandidat([lesefehler(original[n - 1], 0.06, n) for n in (1, 7, 8, 2, 3, 4, 5, 6)],
                             pfad="V/X-20260115-2.pdf", alter=1),
            "drei": kandidat(schwach(original), urteil="schlecht", pfad="V/X-20260115-3.pdf", alter=2)}


def test_alle_bestaetigt_behalten_die_beste():
    """Bestaetigte Namen schuetzen nicht mehr (2026-12-01); die beste Fassung bleibt."""
    kand = drei()
    gruppen, zahlen = ad.inhaltsgleiche_gruppen(kand, set(kand), set(), HEUTE)
    assert [(b, sorted(w)) for b, w, _g in gruppen] == [("ohne", ["drei", "zwei"])]
    assert zahlen["geschuetzt"] == 0 and zahlen["geschuetzt_dokumente"] == 0
    assert (zahlen["block_paare"], zahlen["gleich"], zahlen["gleich_schwach"]) == (3, 3, 2)


def test_zurueckgeholt_schuetzt_die_gruppe():
    kand = drei()
    gruppen, zahlen = ad.inhaltsgleiche_gruppen(kand, set(kand), {"zwei"}, HEUTE)
    assert [(b, w) for b, w, _g in gruppen] == [("", [])]
    assert (zahlen["geschuetzt"], zahlen["geschuetzt_dokumente"]) == (1, 3)


def test_rangfolge_vollstaendig_folge_lesung_bild_alter():
    original = sendung()
    voll, halb = kandidat(original, pfad="a.pdf", alter=9), kandidat(original[:7] + [""], pfad="b.pdf", alter=1)
    halb["merkmal"]["leer"] = 1
    assert ad.beste([halb, voll]) == 1                                  # Vollstaendigkeit vor Alter
    umgeordnet = kandidat([original[n - 1] for n in (1, 7, 8, 2, 3, 4, 5, 6)], pfad="c.pdf", alter=0)
    assert ad.beste([umgeordnet, kandidat(original, pfad="d.pdf", alter=5)]) == 1       # Folge vor Alter
    duenn = kandidat(original, urteil="schlecht", pfad="e.pdf", alter=0)
    assert ad.beste([duenn, kandidat(original, urteil="sauber", pfad="f.pdf", alter=5)]) == 1   # Lesung vor Alter
    alt, jung = kandidat(original, pfad="g.pdf", alter=1), kandidat(original, pfad="h.pdf", alter=2)
    assert ad.beste([jung, alt]) == 1                                   # Gleichstand: das aeltere


def test_folge_der_mehrheit_gewinnt():
    kand = drei()
    kand["drei"] = kandidat(sendung(), pfad="V/X-20260115-3.pdf", alter=0)       # gut gelesen, juengste Folge gleich
    gruppen, _z = ad.inhaltsgleiche_gruppen(kand, set(kand), set(), HEUTE)
    (behalten, weg, _g), = gruppen
    assert behalten == "drei" and sorted(weg) == ["ohne", "zwei"]


def test_abgelehnt_zaehlt_ersten_grund():
    original = sendung()
    kand = {"a": kandidat(original), "b": kandidat(original, felder={**FELDER, "was_ist_es": "Rechnung"})}
    _g, zahlen = ad.inhaltsgleiche_gruppen(kand, set(kand), set(), HEUTE)
    assert (zahlen["block_paare"], zahlen["gleich"], zahlen["abgelehnt_klasse"]) == (1, 0, 1)
    zeile = ad.pruefung_zeile(zahlen)
    assert zeile.startswith("Duplikate-Pruefung: block_paare=1 gleich=0 gleich_schwach=0 abgelehnt_text=0")
    assert "abgelehnt_klasse=1" in zeile and "schwach_bild_nah=0" in zeile


def test_ohne_kollision():
    assert ad.ohne_kollision("Firma-Police-Hausrat-20260115-2.pdf") == "Firma-Police-Hausrat-20260115.pdf"
    assert ad.ohne_kollision("Firma-Police-Hausrat-20260115-12.pdf") == "Firma-Police-Hausrat-20260115.pdf"
    assert ad.ohne_kollision("Firma-Police-Hausrat-20260115.pdf") == "Firma-Police-Hausrat-20260115.pdf"
    assert ad.ohne_kollision("Firma-Police-2.pdf") == "Firma-Police-2.pdf"            # kein Datum davor
