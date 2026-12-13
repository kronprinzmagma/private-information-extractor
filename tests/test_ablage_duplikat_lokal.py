"""Inhaltsgleiche Duplikate automatisch (Plan 03-05o, 03-SOLL 4 Stufe 3 und 8, 2026-11-29 «Ja, 30 Tage»).

Doppelscan → nach den Feldern erkannt → zweite Kopie lokal im Arbeitsbereich (`doppelt-lokal/<sha256>.pdf`) → 30
Tage ueber den Rueckweg holbar → danach endgueltig entfernt. Nur erfundene Dateien in tmp, Modell ersetzt, Uhr ersetzt.
"""

# ruff: noqa: F811 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import datetime
import os
import re
from pathlib import Path

import pytest

import ablage_anwenden as aa
import ablage_doppelte as ad
import ablage_durchlauf as adl
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_umzug as um
import lokal_aufbereiten as auf
import lokal_probe as lp
from tests.test_ablage_doppelte import FIRMA, FUSS, KOPF, RUMPF, brief, gelesen, lesefehler
from tests.test_ablage_durchlauf import STRUKTUR, VERS, Modell, ablage_mit, durchlauf, nur_zahlen
from tests.test_lokal_aufbereiten import pdf, textseite

TAG = 24 * 3600 * 10**9
T0 = 1_780_000_000 * 10**9
HEUTE = datetime.date(2026, 11, 26)
REGEL = f"regeln:\n  - {{absender: {FIRMA}, art: \"*\", ordner: {VERS}}}\n"
ZEILE = re.compile(r"^Duplikate: ausgelagert=\d+ entfernt=\d+ angehalten=\d+ holbar=\d+ geschuetzt=\d+ "
                   r"geschuetzt_dokumente=\d+ uebertragen=\d+ kollision=\d+$")


def dz(ausgelagert: int, entfernt: int, angehalten: int, holbar: int) -> str:
    """Die Zeile `Duplikate:` ohne Schutz, Uebertrag und Kollision."""
    return (f"Duplikate: ausgelagert={ausgelagert} entfernt={entfernt} angehalten={angehalten} holbar={holbar} "
            "geschuetzt=0 geschuetzt_dokumente=0 uebertragen=0 kollision=0")


def f(datum: str = "2024-03-14", art: str = "Rechnung", titel: str = "Praemie Hausrat", person: str = "",
      absender: str = FIRMA) -> dict:
    return {"was_ist_es": art, "gruppe": "korrespondenz", "absender": absender, "titel": titel, "person": person,
            "datum": datum, "zeitraum": ""}


def scan(o, rel: str, text: str, marke: str, urteil: str = "sauber") -> str:
    """Erfundener Scan: eigenes Seitenbild (andere Bytes), Stand und Text wie nach `aufbereiten`."""
    datei = o.wurzel / rel
    datei.parent.mkdir(parents=True, exist_ok=True)
    pdf(datei, textseite(["Rechnung", "erfunden", marke]))
    ordner = o.wurzel / rel.split("/", 1)[0]
    with auf.arbeitsort(ordner, o.bereich):
        for name in auf.UNTERORDNER:
            auf._privater_ordner(o.bereich / name)
        sha = auf.sha256_von(datei)
        eintrag = auf._neuer_eintrag(ordner, datei)
        seite = auf.Seite(nr=1, art="text", woerter=len(text.split()), text=text, lesung="vision",
                          bild=textseite(["Rechnung", "erfunden", marke]))
        auf._speichere(o.bereich, sha, eintrag, [seite])
        eintrag.update({"gruppe": "lesbar", "offen": "", "urteil": urteil, "einteilung": "dokument",
                        "schrift": "gedruckt"})
        gesamt = auf.lade_stand(ordner)
        gesamt["dokumente"][sha] = eintrag
        auf.sichere_stand(ordner, gesamt)
    return sha


APRIL = brief([*KOPF[:3], "Rechnung Nr. 551203 Aprilrechnung", "Musterdorf, 20. April 2024"], RUMPF,
              ["Total CHF 980.00", "Konto 80-4471-2"])


@pytest.fixture
def ablage(tmp_path, monkeypatch):
    o = ablage_mit(tmp_path, monkeypatch, STRUKTUR + REGEL)
    monkeypatch.setattr(adl, "jetzt_ns", lambda: T0)
    return o


def doppelscan(o, monkeypatch, antworten: dict | None = None) -> tuple[dict[str, str], Modell]:
    """Zwei Scans derselben Rechnung (6 % Lesefehler, anderes Seitenbild) und eine Rechnung mit anderem Datum."""
    shas = {"a": scan(o, f"{VERS}/scan_0001.pdf", gelesen(1, 0.06), "a"),
            "b": scan(o, f"{VERS}/scan_0002.pdf", gelesen(2, 0.06), "b"),
            "april": scan(o, f"{VERS}/scan_0003.pdf", APRIL, "c")}
    modell = Modell(antworten or {"Aprilrechnung": {"felder": f("2024-04-20")}, "Zirkonwerk": {"felder": f()}})
    monkeypatch.setattr(lp, "frage", modell)
    return shas, modell


def ereignisse(o, art: str) -> list[dict]:
    return [e for e in ae.lies(o.bereich)[0] if e["art"] == art]


def lokal(o) -> list[Path]:
    ordner = o.bereich / aa.LOKAL
    return sorted(ordner.glob("*.pdf")) if ordner.is_dir() else []


def unter_wurzel(o) -> list[str]:
    return sorted(str(p.relative_to(o.wurzel)) for p in o.wurzel.rglob("*.pdf"))


def zeile(aus: str) -> str:
    (z,) = [z for z in aus.splitlines() if z.startswith("Duplikate:")]
    assert ZEILE.match(z), z
    return z


# --- Task 1: Tracer ------------------------------------------------------------------------------------------------

def test_tracer_doppelscan_lokal_dann_entfernt(ablage, monkeypatch, capsys):
    o = ablage
    shas, modell = doppelscan(o, monkeypatch)
    assert durchlauf(o, "--ordner", VERS) == 0
    aus = capsys.readouterr().out
    assert "Durchlauf: gesamt=3 fertig=2 nacharbeit=0 duplikat=1 ausgenommen=0 fehler=0 offen=0" in aus
    assert zeile(aus) == dz(1, 0, 0, 1)
    nur_zahlen(aus)
    (kopie,) = lokal(o)
    weg = kopie.stem
    assert weg in (shas["a"], shas["b"]) and kopie.name == f"{weg}.pdf"
    assert auf.sha256_von(kopie) == weg
    assert len(unter_wurzel(o)) == 2
    assert all(auf.sha256_von(o.wurzel / p) != weg for p in unter_wurzel(o))
    (a,) = ereignisse(o, "ausgelagert")
    assert a["daten"]["sha256"] == weg and a["daten"]["bis_ns"] == T0 + 30 * TAG
    assert a["daten"]["behalten"]["sha256"] in (shas["a"], shas["b"])
    assert a["daten"]["behalten"]["sha256"] != weg
    sicht = ae.Sicht(ae.lies(o.bereich)[0])
    assert sicht.status(a["daten"]["dokument"]) == ("duplikat", "")
    felder_vorher = modell.felder

    monkeypatch.setattr(adl, "jetzt_ns", lambda: T0 + 29 * TAG)
    assert durchlauf(o, "--ordner", VERS) == 0
    aus = capsys.readouterr().out
    assert zeile(aus) == dz(0, 0, 0, 1)
    assert lokal(o) == [kopie] and not ereignisse(o, "entfernt")

    monkeypatch.setattr(adl, "jetzt_ns", lambda: T0 + 31 * TAG)
    assert durchlauf(o, "--ordner", VERS) == 0
    aus = capsys.readouterr().out
    assert zeile(aus) == dz(0, 1, 0, 0)
    assert lokal(o) == []
    (e,) = ereignisse(o, "entfernt")
    assert e["daten"]["sha256"] == weg and e["daten"]["grund"] == "duplikat_frist"
    assert len(unter_wurzel(o)) == 2
    assert modell.felder == felder_vorher                    # die Stufe und das Aufraeumen fragen kein Modell
    nur_zahlen(aus)


def test_frist_29_tage_holbar(ablage, monkeypatch, capsys):
    o = ablage
    doppelscan(o, monkeypatch)
    assert durchlauf(o, "--ordner", VERS) == 0
    capsys.readouterr()
    zahlen = adl.aufraeumen(o.wurzel, o.basis, o.umzug, jetzt=T0 + 29 * TAG)
    assert (zahlen["entfernt"], zahlen["holbar"], zahlen["angehalten"]) == (0, 1, 0)
    zahlen = adl.aufraeumen(o.wurzel, o.basis, o.umzug, jetzt=T0 + 30 * TAG)        # genau die Frist: noch holbar
    assert (zahlen["entfernt"], zahlen["holbar"]) == (0, 1)
    assert len(lokal(o)) == 1


def test_zurueckgeholt_wird_nie_entfernt(ablage, monkeypatch, capsys):
    o = ablage
    doppelscan(o, monkeypatch)
    assert durchlauf(o, "--ordner", VERS) == 0
    capsys.readouterr()
    (a,) = ereignisse(o, "ausgelagert")
    alt, weg = a["daten"]["alt"], a["daten"]["sha256"]
    assert not (o.wurzel / alt).exists()
    assert o.main("zurueck", str(o.wurzel), "--datei", alt) == 0
    capsys.readouterr()
    assert auf.sha256_von(o.wurzel / alt) == weg
    (z,) = ereignisse(o, "zurueckgeholt")
    assert z["daten"]["exemplar"] == a["daten"]["exemplar"]
    zahlen = adl.aufraeumen(o.wurzel, o.basis, o.umzug, jetzt=T0 + 31 * TAG)
    assert (zahlen["entfernt"], zahlen["holbar"]) == (0, 0)
    monkeypatch.setattr(adl, "jetzt_ns", lambda: T0 + 31 * TAG)
    durchlauf(o, "--ordner", VERS)
    aus = capsys.readouterr().out
    assert not ereignisse(o, "entfernt")
    assert len(ereignisse(o, "ausgelagert")) == 1                      # nicht ein zweites Mal ausgelagert
    assert re.search(r"Duplikate: ausgelagert=0 entfernt=0 angehalten=0 holbar=0 geschuetzt=1", aus), aus
    assert any(auf.sha256_von(o.wurzel / p) == weg for p in unter_wurzel(o))


@pytest.mark.parametrize("wie", ["veraendert", "weg"])
def test_behaltenes_veraendert_haelt_an(ablage, monkeypatch, capsys, wie):
    o = ablage
    doppelscan(o, monkeypatch)
    assert durchlauf(o, "--ordner", VERS) == 0
    capsys.readouterr()
    (a,) = ereignisse(o, "ausgelagert")
    sicht = ae.Sicht(ae.lies(o.bereich)[0])
    behalten = o.wurzel / sicht.x[a["daten"]["behalten"]["exemplar"]]["pfad"]
    if wie == "veraendert":
        pdf(behalten, textseite(["anders", "erfunden"]))
    else:
        os.unlink(behalten)
    zahlen = adl.aufraeumen(o.wurzel, o.basis, o.umzug, jetzt=T0 + 31 * TAG)
    assert (zahlen["entfernt"], zahlen["angehalten"]) == (0, 1)
    assert len(lokal(o)) == 1 and not ereignisse(o, "entfernt")


def test_doppelt_lokal_nie_in_cloud(ablage, tmp_path, monkeypatch):
    o = ablage
    wolke = tmp_path / "wolke"
    wolke.mkdir()
    monkeypatch.setattr(af, "CLOUD_ORDNER", (wolke,))
    with pytest.raises(af.Abbruch):
        ad.lokal_ordner(wolke / "bereich")
    with pytest.raises(af.Abbruch):
        ad.lokal_ordner(o.wurzel / VERS)
    assert not (wolke / "bereich").exists() and not (o.wurzel / VERS / aa.LOKAL).exists()
    assert ad.lokal_ordner(o.bereich) == Path(os.path.realpath(o.bereich / aa.LOKAL))


def test_kopie_geprueft_vor_entfernen_unter_wurzel(ablage, monkeypatch, capsys):
    """Stimmt die lokale Kopie nicht, bleibt die Datei unter der Wurzel (die Gruppe scheitert, nichts geht verloren)."""
    o = ablage
    shas, _modell = doppelscan(o, monkeypatch)
    ordner = ad.lokal_ordner(o.bereich)
    for sha in (shas["a"], shas["b"]):                      # fremde Bytes unter dem Namen der Kopie
        (ordner / f"{sha}.pdf").write_bytes(b"fremd")
    assert durchlauf(o, "--ordner", VERS) == 4
    capsys.readouterr()
    assert not ereignisse(o, "ausgelagert")
    assert len(unter_wurzel(o)) == 3


# --- Task 2: Ausnahmen ---------------------------------------------------------------------------------------------

def test_rechnung_mahnung_im_lauf_bleiben(ablage, monkeypatch, capsys):
    o = ablage
    scan(o, f"{VERS}/scan_0001.pdf", gelesen(1, 0.06), "a")
    mahnung = brief([*KOPF[:3], "Mahnung zu Rechnung Nr. 448812 Mahnwort", KOPF[4]], RUMPF, FUSS)
    scan(o, f"{VERS}/scan_0002.pdf", mahnung, "b")
    monkeypatch.setattr(lp, "frage", Modell({"Mahnwort": {"felder": f(art="Mahnung")},
                                             "Zirkonwerk": {"felder": f()}}))
    assert durchlauf(o, "--ordner", VERS) == 0
    aus = capsys.readouterr().out
    assert "duplikat=0" in aus and not lokal(o) and len(unter_wurzel(o)) == 2


def test_drei_scans_eine_clique(ablage, monkeypatch, capsys):
    o = ablage
    for nr in (1, 2, 3):
        scan(o, f"{VERS}/scan_000{nr}.pdf", gelesen(nr, 0.06), str(nr))
    monkeypatch.setattr(lp, "frage", Modell({"Zirkonwerk": {"felder": f()}}))
    assert durchlauf(o, "--ordner", VERS) == 0
    aus = capsys.readouterr().out
    assert "duplikat=2" in aus and len(lokal(o)) == 2 and len(unter_wurzel(o)) == 1
    behalten = {e["daten"]["behalten"]["exemplar"] for e in ereignisse(o, "ausgelagert")}
    assert len(behalten) == 1


def inventar(o) -> None:
    """Inventar und Nachtragen: die erfundenen Scans stehen als Exemplare in der Sicht."""
    umzug = um._arbeit(o.umzug)
    um.binde_umzug(umzug, o.wurzel)
    um.inventar(o.wurzel, umzug)
    ae.nachtragen(o.bereich, umzug, o.wurzel)


def _bestaetige(o, rel: str, name: str | None = None, ort: str | None = None) -> None:
    sicht = ae.Sicht(ae.lies(o.bereich)[0])
    x = sicht.an(rel)
    with ae.Schreiber(o.bereich, o.bereich.name, "test") as s:
        for feld, wert in (("name", name or os.path.basename(rel)), ("ort", ort)):
            if wert is not None:
                s.schreibe("bestaetigung", {"dokument": sicht.dokument(x["exemplar"]), "exemplar": x["exemplar"],
                                            "feld": feld, "wert": wert, "wie": "nutzer", "korrektur": True,
                                            "ereignis": None})


NUTZER_NAME = "Zirkonwerk-Lindenau-Rechnung-Praemie-Hausrat-20240314"


def test_bestaetigung_geht_auf_die_beste_fassung_ueber(ablage, monkeypatch, capsys):
    """2026-12-01: die beste Fassung bleibt, auch wenn der Nutzer nur die schlechtere benannt hat; sein Name (ohne
    Kollisions-Suffix) geht auf sie ueber, sie liegt danach unter diesem Namen."""
    o = ablage
    shas = {"a": scan(o, f"{VERS}/scan_0001.pdf", gelesen(1, 0.06), "a"),
            "b": scan(o, f"{VERS}/scan_0002.pdf", gelesen(2, 0.06), "b", urteil="brauchbar")}
    monkeypatch.setattr(lp, "frage", Modell({"Zirkonwerk": {"felder": f()}}))
    inventar(o)
    _bestaetige(o, f"{VERS}/scan_0002.pdf", name=f"{NUTZER_NAME}-2.pdf")
    assert durchlauf(o, "--ordner", VERS) == 0
    aus = capsys.readouterr().out
    (a,) = ereignisse(o, "ausgelagert")
    assert a["daten"]["sha256"] == shas["b"] and a["daten"]["behalten"]["sha256"] == shas["a"]
    (u,) = [e for e in ereignisse(o, "bestaetigung") if e["daten"].get("wie") == adl.UEBERTRAG_WIE]
    assert u["daten"]["feld"] == "name" and u["daten"]["wert"] == f"{NUTZER_NAME}.pdf"
    assert u["daten"]["korrektur"] is False and u["daten"]["quelle_bestaetigung"]
    (behalten,) = [p for p in unter_wurzel(o) if auf.sha256_von(o.wurzel / p) == shas["a"]]
    # Angleichung (Freigabe 2026-12-01): der uebertragene Name bekommt die kanonische Firmenform (hier die
    # einzige gelesene, mit Rechtsform); Art, Datum und Ordner bleiben
    assert os.path.basename(behalten) == f"{NUTZER_NAME.replace('Lindenau-', 'Lindenau-AG-', 1)}.pdf"
    assert zeile(aus) == ("Duplikate: ausgelagert=1 entfernt=0 angehalten=0 holbar=1 geschuetzt=0 "
                          "geschuetzt_dokumente=0 uebertragen=1 kollision=0")
    assert "Duplikate-Pruefung: block_paare=1 gleich=1 gleich_schwach=0" in aus
    nur_zahlen(aus)


def test_beide_bestaetigt_eines_ausgelagert(ablage, monkeypatch, capsys):
    """Bestaetigte Namen schuetzen nicht mehr (vorher O-5: beide blieben, `geschuetzt=1`)."""
    o = ablage
    doppelscan(o, monkeypatch)
    inventar(o)
    _bestaetige(o, f"{VERS}/scan_0001.pdf")
    _bestaetige(o, f"{VERS}/scan_0002.pdf")
    assert durchlauf(o, "--ordner", VERS) == 0
    aus = capsys.readouterr().out
    (a,) = ereignisse(o, "ausgelagert")
    assert len(lokal(o)) == 1
    assert re.search(r"geschuetzt=0 geschuetzt_dokumente=0 uebertragen=[01] ", zeile(aus)), zeile(aus)
    behalten = a["daten"]["behalten"]["sha256"]
    (pfad,) = [p for p in unter_wurzel(o) if auf.sha256_von(o.wurzel / p) == behalten]
    assert os.path.basename(pfad) == "scan_0002.pdf"                    # die neueste Bestaetigung der Gruppe gilt


def test_zurueckgeholt_schuetzt_mit_dokumentzahl(ablage, monkeypatch, capsys):
    o = ablage
    doppelscan(o, monkeypatch)
    assert durchlauf(o, "--ordner", VERS) == 0
    capsys.readouterr()
    (a,) = ereignisse(o, "ausgelagert")
    assert o.main("zurueck", str(o.wurzel), "--datei", a["daten"]["alt"]) == 0
    capsys.readouterr()
    durchlauf(o, "--ordner", VERS)
    aus = capsys.readouterr().out
    assert re.search(r"geschuetzt=1 geschuetzt_dokumente=2 ", zeile(aus)), zeile(aus)


def test_kollision_gezaehlt(ablage, monkeypatch, capsys):
    """Zwei verschiedene Rechnungen mit gleichem Soll-Namen: die zweite traegt `-2` und zaehlt als Kollision."""
    o = ablage
    scan(o, f"{VERS}/scan_0001.pdf", gelesen(1, 0.06), "a")
    scan(o, f"{VERS}/scan_0002.pdf", brief(KOPF, RUMPF, ["Total CHF 77.00", FUSS[1]]), "b")
    monkeypatch.setattr(lp, "frage", Modell({"Zirkonwerk": {"felder": f()}}))
    assert durchlauf(o, "--ordner", VERS) == 0
    aus = capsys.readouterr().out
    assert not ereignisse(o, "ausgelagert")
    namen = sorted(os.path.basename(p) for p in unter_wurzel(o))
    assert len(namen) == 2 and namen[0].endswith("-20240314-2.pdf") and namen[1].endswith("-20240314.pdf")
    assert zeile(aus).endswith("kollision=1")
    assert "abgelehnt_betrag=1" in aus


# --- Regel (rein, ohne Ablage) ---------------------------------------------------------------------------------

def _kandidat(text: str, felder: dict | None = None, absender_id: str = "firma-1", urteil: str = "sicher",
              seiten: int = 1) -> dict:
    m = ad.merkmale_aus([text] + [""] * (seiten - 1), [None] * seiten, {},
                        {"urteil": "sauber", "abstand": 0.5, "seiten_gesamt": seiten, "leer": 0}, [])
    return {"merkmal": m, "felder": felder or f(), "absender_id": absender_id, "urteil": urteil}


def gleich(a: dict, b: dict) -> tuple[bool, list[str]]:
    return ad.inhaltsgleich_nach_feldern(a, b, HEUTE)


def test_doppelscan_nach_feldern_gleich():
    ok, gruende = gleich(_kandidat(gelesen(1, 0.06)), _kandidat(gelesen(2, 0.06)))
    assert ok and gruende == []


def test_rechnung_mahnung_kein_duplikat():
    mahnung = brief([*KOPF[:3], "Mahnung zu Rechnung Nr. 448812", KOPF[4]], RUMPF, FUSS)
    ok, gruende = gleich(_kandidat(brief()), _kandidat(mahnung, f(art="Mahnung")))
    assert not ok and "klasse" in gruende


@pytest.mark.parametrize("fall", ["betrag", "version"])
def test_version_kein_duplikat(fall):
    if fall == "betrag":
        korrigiert = brief(KOPF, RUMPF, ["Total CHF 1'190.50", FUSS[1]])
    else:
        korrigiert = brief([*KOPF[:3], "Korrigierte Rechnung Nr. 448812", KOPF[4]], RUMPF, FUSS)
    ok, gruende = gleich(_kandidat(brief()), _kandidat(korrigiert))
    assert not ok and fall in gruende


def test_zwei_personen_kein_duplikat():
    zweite = brief([KOPF[0], "Herr Tobias Quendt", *KOPF[2:]], RUMPF, FUSS)
    ok, gruende = gleich(_kandidat(brief(), f(person="Mirella")), _kandidat(zweite, f(person="Tobias")))
    assert not ok and "empfaenger" in gruende and "person" in gruende


def test_lesefehler_im_namen_kein_gegenbeweis():
    kopf = [KOPF[0], "Frau Mirella Ouendt", *KOPF[2:]]            # O statt Q: Lesefehler, gleicher Empfaenger
    ok, gruende = gleich(_kandidat(brief()), _kandidat(brief(kopf, lesefehler(RUMPF, 0.06, 3), FUSS)))
    assert ok, gruende


def test_ohne_datum_oder_absender_nie():
    a, b = _kandidat(gelesen(1)), _kandidat(gelesen(2))
    for aenderung, grund in ((dict(felder=f(datum="")), "datum"), (dict(absender_id=""), "absender"),
                             (dict(felder=f(datum="2024-13-40")), "datum"), (dict(urteil="nicht_erkannt"),
                                                                             "nicht_erkannt")):
        ok, gruende = gleich({**a, **aenderung}, {**b, **aenderung})
        assert not ok and grund in gruende, aenderung


def test_betreff_mit_anderer_nummer_kein_duplikat():
    ok, gruende = gleich(_kandidat(gelesen(1), f(titel="Vertrag 01")), _kandidat(gelesen(2), f(titel="Vertrag 29")))
    assert not ok and "betreff" in gruende
    ok, _g = gleich(_kandidat(gelesen(1), f(titel="Praemie Hausrat")), _kandidat(gelesen(2), f(titel="Prämie Hausrat")))
    assert ok


def test_andere_seitenzahl_oder_text_nie():
    ok, gruende = gleich(_kandidat(gelesen(1)), _kandidat(gelesen(2), seiten=2))
    assert not ok and "seiten" in gruende
    ok, gruende = gleich(_kandidat(gelesen(1)), _kandidat("Ganz anderer Brief ueber etwas anderes " * 20))
    assert not ok and "text" in gruende


def test_merkmal_ohne_klartext_fuer_version_und_namen():
    m = ad.merkmale_aus(["Korrigierte Rechnung fuer Frau Mirella Quendt"], [None], {}, {}, [])
    roh = repr(m)
    assert "Mirella" not in roh and "Quendt" not in roh and "korrigiert" in m["version"]
    assert m["namen"] and m["fassung"] == ad.MERKMAL_FASSUNG


def test_frist_ist_30_tage():
    assert adl.DUPLIKAT_FRIST_TAGE == 30


# --- Task 3: Befehl, Zeile -----------------------------------------------------------------------------------------

def test_aufraeumen_duplikate_befehl(ablage, monkeypatch, capsys):
    o = ablage
    doppelscan(o, monkeypatch)
    assert durchlauf(o, "--ordner", VERS) == 0
    capsys.readouterr()
    monkeypatch.setattr(adl, "jetzt_ns", lambda: T0 + 29 * TAG)
    assert o.main("aufraeumen-duplikate", str(o.wurzel)) == 0
    aus = capsys.readouterr().out
    assert aus.strip().splitlines()[-1] == dz(0, 0, 0, 1)
    nur_zahlen(aus)
    assert "/" not in aus and "pdf" not in aus
    sperre = o.bereich / adl.SPERRE
    with auf._nur_ein_lauf(sperre):
        monkeypatch.setattr(adl, "jetzt_ns", lambda: T0 + 31 * TAG)
        assert o.main("aufraeumen-duplikate", str(o.wurzel)) == 2          # es laeuft schon ein Lauf
    assert len(lokal(o)) == 1
    assert o.main("aufraeumen-duplikate", str(o.wurzel)) == 0
    aus = capsys.readouterr().out
    assert dz(0, 1, 0, 0) in aus
    assert lokal(o) == []


def test_zeile_duplikate(ablage, monkeypatch, capsys):
    o = ablage
    scan(o, f"{VERS}/scan_0001.pdf", gelesen(1, 0.06), "a")
    monkeypatch.setattr(lp, "frage", Modell({"Zirkonwerk": {"felder": f()}}))
    assert durchlauf(o, "--ordner", VERS) == 0
    aus = capsys.readouterr().out
    assert zeile(aus) == dz(0, 0, 0, 0)
    assert adl.duplikate_zeile(adl.Counter({"ausgelagert": 2, "holbar": 2})) == (
        dz(2, 0, 0, 2))


# --- Task 4: Referenzordner mit Nutzer-Korrekturen ------------------------------------------------------------------

def _korrigiert(o, rel: str) -> None:
    """Wie eine Korrektur aus `pruefen-ui`: Name und Ort vom Nutzer bestaetigt."""
    sicht = ae.Sicht(ae.lies(o.bereich)[0])
    x = sicht.an(rel)
    with ae.Schreiber(o.bereich, o.bereich.name, "test") as s:
        for feld, wert in (("name", rel.rsplit("/", 1)[1]), ("ort", rel.rsplit("/", 1)[0])):
            s.schreibe("bestaetigung", {"dokument": sicht.dokument(x["exemplar"]), "exemplar": x["exemplar"],
                                        "feld": feld, "wert": wert, "wie": "nutzer", "korrektur": True,
                                        "ereignis": None})


def _bytes(o) -> dict[str, bytes]:
    return {str(p.relative_to(o.wurzel)): p.read_bytes() for p in o.wurzel.rglob("*.pdf")}


def test_referenzordner_duplikat_mit_korrektur(ablage, monkeypatch, capsys):
    """38 Dokumente im Referenzordner, zwei davon Doppelscans; der Nutzer hat 37 korrigiert, darunter einen der beiden.
    Seit 2026-12-01 bleibt die beste Fassung (hier die korrigierte, gleichwertig und aelter), die andere geht
    lokal; die uebrigen 37 bleiben, wie sie sind."""
    o = ablage
    antworten: dict[str, dict] = {}
    for nr in range(1, 37):
        wort = f"Merkwort{nr:02d}X"
        text = brief([*KOPF[:3], f"Rechnung Nr. 4400{nr:02d} {wort}", KOPF[4]], RUMPF,
                     [f"Total CHF {100 + nr}.50", FUSS[1]])
        scan(o, f"{VERS}/scan_{nr:04d}.pdf", text, wort)
        antworten[wort] = {"felder": f(f"2024-{1 + nr // 28:02d}-{nr % 28 + 1:02d}")}
    scan(o, f"{VERS}/scan_0037.pdf", gelesen(1, 0.06), "a")
    scan(o, f"{VERS}/scan_0038.pdf", gelesen(2, 0.06), "b")
    antworten["Zirkonwerk"] = {"felder": f()}
    monkeypatch.setattr(lp, "frage", Modell(antworten))
    inventar(o)
    for nr in range(1, 39):
        if nr != 37:
            _korrigiert(o, f"{VERS}/scan_{nr:04d}.pdf")
    vorher = _bytes(o)
    assert durchlauf(o, "--referenz", VERS) == 0
    aus = capsys.readouterr().out
    assert "Durchlauf: gesamt=38 fertig=37 nacharbeit=0 duplikat=1 ausgenommen=0 fehler=0 offen=0" in aus
    (ende,) = ereignisse(o, "durchlauf_ende")
    assert ende["daten"]["summe_ok"] is True and sum(
        ende["daten"]["zahlen"][k] for k in adl.BUCKETS) == 38
    (a,) = ereignisse(o, "ausgelagert")
    assert a["daten"]["alt"] == f"{VERS}/scan_0037.pdf"
    assert a["daten"]["behalten"]["pfad"] == f"{VERS}/scan_0038.pdf"
    nachher = _bytes(o)
    assert nachher == {k: v for k, v in vorher.items() if k != f"{VERS}/scan_0037.pdf"}
    assert zeile(aus) == dz(1, 0, 0, 1)
    nur_zahlen(aus)


# --- O-4 (Hauptsitzung 2026-11-29): bytegleiche Duplikate denselben lokalen Weg -----------------------------------

def test_bytegleich_lokal_statt_archiv(ablage, monkeypatch, capsys):
    """Zwei bytegleiche Kopien eines Scans: beide lokal (eine Datei), 30 Tage holbar, dann entfernt; nichts im Archiv.
    Was schon in `99_Archiv/doppelt/` liegt, bleibt unangetastet."""
    o = ablage
    scan(o, f"{VERS}/scan_0001.pdf", gelesen(1, 0.06), "a")
    roh = (o.wurzel / VERS / "scan_0001.pdf").read_bytes()
    for nr in (2, 3):
        (o.wurzel / VERS / f"scan_000{nr}.pdf").write_bytes(roh)
    alt = o.wurzel / "99_Archiv" / "doppelt" / "alt.pdf"
    alt.parent.mkdir(parents=True)
    alt.write_bytes(b"%PDF altbestand")
    monkeypatch.setattr(lp, "frage", Modell({"Zirkonwerk": {"felder": f()}}))
    assert durchlauf(o, "--ordner", VERS) == 0
    aus = capsys.readouterr().out
    assert "duplikat=2" in aus
    assert zeile(aus) == dz(2, 0, 0, 2)
    assert sorted(p.name for p in (o.wurzel / "99_Archiv").rglob("*")) == ["alt.pdf", "doppelt"]
    assert [p.read_bytes() for p in lokal(o)] == [roh]
    assert len(ereignisse(o, "ausgelagert")) == 2 and len(unter_wurzel(o)) == 2      # 1 behalten + Altbestand
    zahlen = adl.aufraeumen(o.wurzel, o.basis, o.umzug, jetzt=T0 + 31 * TAG)
    assert (zahlen["entfernt"], zahlen["angehalten"], zahlen["holbar"]) == (2, 0, 0)
    assert lokal(o) == [] and len(ereignisse(o, "entfernt")) == 2
    assert alt.read_bytes() == b"%PDF altbestand"


def test_bytegleich_zurueckholen(ablage, monkeypatch, capsys):
    o = ablage
    scan(o, f"{VERS}/scan_0001.pdf", gelesen(1, 0.06), "a")
    roh = (o.wurzel / VERS / "scan_0001.pdf").read_bytes()
    (o.wurzel / VERS / "scan_0002.pdf").write_bytes(roh)
    monkeypatch.setattr(lp, "frage", Modell({"Zirkonwerk": {"felder": f()}}))
    assert durchlauf(o, "--ordner", VERS) == 0
    capsys.readouterr()
    (a,) = ereignisse(o, "ausgelagert")
    assert o.main("zurueck", str(o.wurzel), "--datei", a["daten"]["alt"]) == 0
    assert (o.wurzel / a["daten"]["alt"]).read_bytes() == roh
    assert len(ereignisse(o, "zurueckgeholt")) == 1
