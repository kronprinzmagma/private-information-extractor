"""`testset messen` (Plan 03-05u, Task 3): erfundene Ereignisse, Leser-Attrappen, kein Modell, kein Netz."""

from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path

import pytest
from PIL import Image

import ablage_korrekturen as ak
import ablage_testset as ts
import ablage_verbessern as av
import lokal_aufbereiten as auf
import lokal_leser as ll
import lokal_probe as lp
from tests.test_ablage_testset import GEHEIM, HEUTE, ORTE, VERS, Bau, _e, _felder

NAMEN = (GEHEIM, "Firma", "Praemienrechnung", "Mitgliederbeitrag", "Heizkosten", "Fernhausen", "Buchung", ".pdf",
         VERS, "20250")


def _doc(b: Bau, d: str, nr: int, gespeichert: str, wahr: str, **felder) -> str:
    """Ein Dokument «Firma<nr>»: gespeicherter Name des Werkzeugs, Nutzer-Name `wahr` (uebernommen bzw. bestaetigt)."""
    firma = f"Firma{nr}"
    ordner = f"{VERS}/{firma}"
    werte = _felder(absender=felder.pop("absender", firma), **{"datum": "", **felder})
    b.neu(d, f"{ordner}/{firma}-{gespeichert}.pdf", werte, name=f"{firma}-{gespeichert}.pdf")
    ziel = f"{ordner}/{firma}-{wahr}.pdf"
    if ziel == b.pfad[d]:
        b.stimmt(d)
    else:
        b.uebernehmen(d, ziel)
    return d


def _zeilen_der_fassung(b: Bau, zurueck: tuple[str, ...] = ()) -> list[dict]:
    zeilen, _z = ts.wahrheit_aus(b.liste, ORTE, HEUTE)
    for z in zeilen:
        z["teil"] = "zurueck" if z["dokument"] in zurueck else "lern"
        z["merkmale"] = {"seiten": "1"}
    return zeilen


class Welt:
    """Arbeitsbereich und Wurzel in tmp, Texte je Dokument, ersetztes Rendern."""

    def __init__(self, tmp_path: Path, monkeypatch, bau: Bau, texte: dict[str, str]) -> None:
        self.bau, self.texte_je = bau, texte
        self.wurzel, self.bereich = tmp_path / "wurzel", tmp_path / "bereich" / ("b" * 16)
        self.tmpdir = tmp_path / "tmpdir"
        for ordner in (self.wurzel, self.bereich, self.tmpdir):
            ordner.mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv("TMPDIR", str(self.tmpdir))
        monkeypatch.setattr(ts.af, "lege_arbeitsordner_an",
                            lambda pfad, wurzel=None: Path(pfad).mkdir(parents=True, exist_ok=True))
        for d, pfad in bau.pfad.items():
            datei = self.wurzel / pfad
            datei.parent.mkdir(parents=True, exist_ok=True)
            datei.write_bytes(f"%PDF {d}".encode())
        self.gerendert: dict[str, str] = {}                      # Schluessel -> Dokument
        self.ordner_beim_lesen: list[Path] = []

        def rendere(ziel, sha, pdf, nummern, versuch=0, vorher=None):
            self.gerendert[sha] = pdf.read_bytes().decode().split()[1]
            self.ordner_beim_lesen.append(Path(ziel))
            assert os.environ["TMPDIR"].startswith(str(self.bereich))   # nie das TMPDIR der Sitzung
            for nr in nummern:
                Image.new("RGB", (20, 20), "white").save(Path(ziel) / "seiten" / auf.bildname(sha, nr), "JPEG")

        monkeypatch.setattr(auf, "_rendere_seiten", rendere)

    def texte(self, sha: str, dokument: str):
        return [(self.texte_je[dokument], "")] if dokument in self.texte_je else None

    def datei(self, dokument: str) -> Path | None:
        return self.wurzel / self.bau.pfad[dokument]

    def messe(self, zeilen: list[dict], leser: list | None = None, **mehr):
        return ts.messe(self.bereich, self.bau.liste, ORTE, [], [], zeilen, leser or [], self.texte, self.datei,
                        heute=HEUTE, **mehr)


class Attrappe:
    def __init__(self, welt: Welt, name: str, wie=lambda t: t) -> None:
        self.welt, self.name, self.wie = welt, name, wie

    def version(self) -> str:
        return "attrappe 1"

    def verfuegbar(self, nur_tesseract: bool) -> bool:
        return True

    def seite(self, ziel, sha, nr, roh, zahlen, basis=None, foto=False):
        text = self.wie(self.welt.texte_je[self.welt.gerendert[sha]])
        return auf.Seite(nr, "text", woerter=len(text.split()), text=text)


def _wirft(_text):
    raise RuntimeError(f"{GEHEIM} geheimer Seitentext")


# --- Felder, Teile, ergaenzt -----------------------------------------------------------------------------------------

def _felder_bau() -> Bau:
    b = Bau()
    _doc(b, "l1", 1, "Police-20250110", "Police-20250110", datum="20250110")
    _doc(b, "l2", 2, "Brief-20250111", "Police-20250111", datum="20250111")                  # Art anders
    _doc(b, "z1", 3, "Police-20250112", "Police-20250112", datum="20250112")
    _doc(b, "e1", 4, "Police-20250113", "Police-20250113", datum="20250113")
    return b


def test_teile_getrennt(tmp_path, monkeypatch):
    b = _felder_bau()
    welt = Welt(tmp_path, monkeypatch, b, {})
    m = welt.messe(_zeilen_der_fassung(b, zurueck=("z1",)))
    assert m.felder["lern"]["art_von"] == 3 and m.felder["lern"]["art"] == 2
    assert m.felder["lern"]["davon_geaendert_von"] == 1 and m.felder["lern"]["davon_geaendert"] == 0
    assert m.felder["zurueck"]["art_von"] == 1 and m.felder["zurueck"]["art"] == 1
    assert m.kopf["dokumente"] == 4 and m.kopf["lern"] == 3 and m.kopf["zurueck"] == 1
    text = ts.zeilen(m)
    assert any(z.startswith("Felder lern: absender=3/3 art=2/3 datum=3/3 ") for z in text), text
    assert any(z.startswith("Felder zurueck: absender=1/1 art=1/1 datum=1/1 ") for z in text), text
    assert any("zurueck dient nur der Abnahme" in z for z in text)


def test_ergaenzt_getrennt(tmp_path, monkeypatch):
    b = Bau()
    b.neu("e", "98_Unklar/unsicher/Firma1-Police-20250110.pdf", _felder(absender="Firma1", datum="20250110"),
          name="Firma1-Police-20250110.pdf")
    b.uebernehmen("e", f"{VERS}/Firma1/Firma1-Police-20250110.pdf")
    welt = Welt(tmp_path, monkeypatch, b, {})
    f = welt.messe(_zeilen_der_fassung(b)).felder["lern"]
    assert f["themenordner_von"] == 0 and f["absenderordner_von"] == 0           # kein Entscheid
    assert f["ergaenzt_von"] == 2 and f["gesamt_von"] == 3


def test_ohne_felder_und_steuer_nicht_gemessen(tmp_path, monkeypatch):
    b = _felder_bau()
    b.neu("o", f"{VERS}/Firma9/Firma9-Police-20250110.pdf")
    b.stimmt("o")
    zeilen = _zeilen_der_fassung(b)
    b.liste.append(_e("markierung", dokument="l1", art="steuerrelevant", aktiv=True))   # nach dem Einfrieren
    m = Welt(tmp_path, monkeypatch, b, {}).messe(zeilen)
    # 03-05g N-2: die Markierung nimmt nichts mehr aus der Messung; sie zaehlt nur als Zahl je Teil (N-5).
    assert m.kopf["ohne_felder"] == 1 and m.kopf["ausgeschlossen_steuer"] == 0 and m.kopf["dokumente"] == 5
    assert m.kopf["markiert_steuerrelevant_lern"] == 1 and m.kopf["markiert_steuerrelevant_zurueck"] == 0
    assert m.felder["lern"]["art_von"] == 4
    assert "markiert_steuerrelevant_lern=1 markiert_steuerrelevant_zurueck=0" in ts.zeilen(m)[0]


# --- Fehlerarten Datum -----------------------------------------------------------------------------------------------

WIDERSPRUCH = "Rechnungsdatum: 10.04.2025\nBuchung vom 12.04.2025 folgt"
FEHLER_TEXTE = {
    "faellig": "Firma1\nzahlbar bis 15.02.2025",
    # 03-05x Teil B: «Ort, Datum» gilt bis Zeile 28 als Kopf, die einzige Ortszeile hat Rang 5 (G1); `kopf` bleibt
    # ab Zeile 29 neben einer zweiten Ortszeile.
    "kopf": "\n".join(["Zeile ohne Angaben"] * 30 + ["Fernhausen, 3. März 2025", "Bern, 4. März 2025"]),
    "rang": "Rechnungsdatum: 01.02.2025\nDatum: 05.02.2025",
    "frei": "Am 07.03.2025 haben wir den Vorgang geprüft und abgelegt, wie besprochen.",
    "wregel": WIDERSPRUCH, "wmodell": WIDERSPRUCH, "wkeiner": WIDERSPRUCH,
}


def _fehler_bau() -> Bau:
    b = Bau()
    for nr, (d, datum, modell) in enumerate((
            ("faellig", "20250215", ""), ("kopf", "20250303", ""), ("rang", "20250205", ""),
            ("frei", "20250307", ""), ("wregel", "20250410", "20250412"), ("wmodell", "20250412", "20250412"),
            ("wkeiner", "20250420", "20250412")), 1):
        alt = f"Brief-{modell or 20240101}"           # ohne Datum waere Nutzer-Datum nur ergaenzt (U-1b)
        _doc(b, d, nr, alt, f"Brief-{datum}", datum=modell, was_ist_es="Brief")
    return b


def test_fehlerarten_datum(tmp_path, monkeypatch):
    b = _fehler_bau()
    welt = Welt(tmp_path, monkeypatch, b, FEHLER_TEXTE)
    m = welt.messe(_zeilen_der_fassung(b, zurueck=("faellig",)))
    lern, zur = m.datum["lern"], m.datum["zurueck"]
    assert zur["ausschluss_faellig"] == 1 and lern["ausschluss_faellig"] == 0
    assert {k: lern[k] for k in ("ausschluss_kopf", "tieferer_rang", "frei", "widerspruch", "fehlend")} == {
        "ausschluss_kopf": 1, "tieferer_rang": 1, "frei": 1, "widerspruch": 1, "fehlend": 1}
    assert sum(lern[k] for k in ts.DATUM_URSACHEN) == 5
    text = "\n".join(ts.zeilen(m))
    assert "jahr_von_anders" not in text
    assert "Datum Fehler lern: ausschluss_faellig=0 " in text and "Datum Fehler zurueck: ausschluss_faellig=1" in text


def test_widerspruch_ausgang(tmp_path, monkeypatch):
    b = _fehler_bau()
    lern = Welt(tmp_path, monkeypatch, b, FEHLER_TEXTE).messe(_zeilen_der_fassung(b)).datum["lern"]
    assert {k: lern[k] for k in ts.WIDERSPRUCH_AUSGANG} == {
        "widerspruch_regel_wie_nutzer": 1, "widerspruch_modell_wie_nutzer": 1, "widerspruch_keiner": 1}


# --- Zeitraum ------------------------------------------------------------------------------------------------------

def test_zeitraum_normalform():
    n = ts.zeitraum_aus_inhalt
    assert n("Praemie-Maerz-2025")[:2] == (ak.woerter("Praemie"), ["2025-03"])
    assert n("Praemie-März-2025")[1] == n("Praemie-03-2025")[1] == n("Praemie-march-2025")[1] == ["2025-03"]
    assert n("Heizkosten-Q3-2023")[1] == n("Heizkosten-3-Quartal-2023")[1] == ["2023-Q3"]
    assert n("Abrechnung-Juli-bis-September-2023")[1] == ["2023-Q3"]
    assert n("Abrechnung-Januar-Juni-2023")[1] == ["2023-H1"]
    assert n("Abrechnung-November-2025-Januar-2026")[1] == ["2025-11", "2026-01"]
    assert n("Police-2013")[:2] == (ak.woerter("Police"), ["2013"])
    assert n("Rechnung-Maerz")[1] == ["?-03"]
    assert n("Rechnung")[1] == [] and n("Mietvertrag-Martin")[1] == []
    vergleich = ts.zeitraum_vergleich
    assert vergleich("Praemienrechnung-Dezember", "Praemienrechnung") == "zeitraum_fehlt"
    assert vergleich("Praemie-Maerz", "Praemie-Maerz-2025") == "zeitraum_ohne_jahr"
    assert vergleich("Praemie-Maerz-2025", "Praemie-Maerz") == "zeitraum_ohne_jahr"
    assert vergleich("Heizkosten-Q3-2023", "Heizkosten-3-Quartal-2023") == "zeitraum_schreibweise"
    assert vergleich("Rechnung", "Rechnung-Januar-2025") == "zeitraum_zu_viel"
    assert vergleich("Rechnung-Mai-2025", "Rechnung-Juni-2025") == "zeitraum_anders"
    assert vergleich("Rechnung-Mai-2025", "Rechnung-Mai-2025") == ""
    assert vergleich("Police-2013", "Brief") == ""                  # anderer Kern: Art falsch, nicht nur Zeitraum


def _zeitraum_bau() -> Bau:
    b = Bau()
    # (Name im felder-Ereignis, Nutzer-Name, Felder)
    _doc(b, "feld", 1, "Praemienrechnung-20251115", "Praemienrechnung-Dezember-20251115",
         was_ist_es="Praemienrechnung", zeitraum="2025-12", datum="20251115")
    _doc(b, "name", 2, "Rechnung-Maerz-20250301", "Rechnung-Maerz-2025-20250301", was_ist_es="Rechnung",
         datum="20250301", absender="Firma2 alt")
    b.liste.append(_e("alias", schreibweise="firma2alt", anzeige="Firma2 alt", kanonisch="Firma2", absender_id="id2",
                      wie="nutzer", aktiv=True, quelle="anderes"))
    _doc(b, "police", 3, "Police-20130105", "Police-2013-20130105", datum="20130105")
    _doc(b, "beitrag", 4, "Mitgliederbeitrag-20250110", "Mitgliederbeitrag-2025-20250110",
         was_ist_es="Mitgliederbeitrag", datum="20250110")
    _doc(b, "ohnejahr", 5, "Praemie-Maerz-20250215", "Praemie-Maerz-2025-20250215", was_ist_es="Praemie",
         datum="20250215")
    _doc(b, "schreib", 6, "Heizkosten-Q3-2023-20231005", "Heizkosten-3-Quartal-2023-20231005",
         was_ist_es="Heizkosten", datum="20231005")
    _doc(b, "zuviel", 7, "Rechnung-Januar-2025-20250101", "Rechnung-20250101", was_ist_es="Rechnung",
         datum="20250101")
    return b


def test_zeitraum_fehlt_jede_art(tmp_path, monkeypatch):
    b = _zeitraum_bau()
    m = Welt(tmp_path, monkeypatch, b, {}).messe(_zeilen_der_fassung(b))
    z = m.zeitraum["lern", ""]
    assert (z["zeitraum_fehlt"], z["zeitraum_ohne_jahr"], z["zeitraum_schreibweise"], z["zeitraum_zu_viel"]) \
        == (4, 1, 1, 1)
    assert m.zeitraum["lern", "rechnung"]["zeitraum_fehlt"] == 2
    assert m.zeitraum["lern", "police"]["zeitraum_fehlt"] == 1
    assert m.zeitraum["lern", "andere"]["zeitraum_fehlt"] == 1
    assert m.zeitraum["lern", "rechnung"]["art_von"] == 3
    text = "\n".join(ts.zeilen(m))
    assert "Zeitraum lern: zeitraum_fehlt=4 " in text and "Zeitraum lern rechnung: art_wie_nutzer=" in text
    for verboten in ("Praemienrechnung", "praemienrechnung", "Mitgliederbeitrag", "mitgliederbeitrag", "heizkosten"):
        assert verboten not in text


def test_zeitraum_stelle_verlust(tmp_path, monkeypatch):
    b = _zeitraum_bau()
    z = Welt(tmp_path, monkeypatch, b, {}).messe(_zeilen_der_fassung(b)).zeitraum["lern", ""]
    assert {k: z[k] for k in ts.ZEITRAUM_VERLUST} == {
        "davon_in_feldern": 1, "davon_im_gespeicherten_namen": 1, "davon_im_vorschlag_verloren": 2,
        "davon_nie_gelesen": 2}


# --- Lesegüte --------------------------------------------------------------------------------------------------------

def _lese_bau() -> tuple[Bau, dict[str, str]]:
    b = Bau()
    texte = {}
    for nr, d in enumerate(("a", "b", "c"), 1):
        datum = f"2025010{nr}"
        _doc(b, d, nr, f"Police-{datum}", f"Police-{datum}", datum=datum)
        texte[d] = f"Firma{nr} {GEHEIM}\nRechnungsdatum: 0{nr}.01.2025\nvielen Dank"
    return b, texte


def test_leser_attrappen(tmp_path, monkeypatch, capsys):
    b, texte = _lese_bau()
    welt = Welt(tmp_path, monkeypatch, b, texte)
    weg = Attrappe(welt, "fehlt")
    weg.verfuegbar = lambda nur_tesseract: False
    leser = [Attrappe(welt, "perfekt"), Attrappe(welt, "blind", lambda t: re.sub(r"\d", "", t)), weg,
             Attrappe(welt, "wirft", _wirft)]
    meldungen: list[str] = []
    m = welt.messe(_zeilen_der_fassung(b, zurueck=("c",)), leser, melde=meldungen.append)
    p = m.lesen["perfekt", "lern"]
    for k in ("datum_kandidat", "datum_regel", "datum_entscheidung", "absender_im_text"):
        assert (p[k], p[f"{k}_von"]) == (2, 2), k
    assert p["docs"] == 2 and p["seiten"] == 2 and p["woerter"] > 0 and p["fehler"] == 0
    assert m.lesen["perfekt", "zurueck"]["datum_regel_von"] == 1
    blind = m.lesen["blind", "lern"]
    assert blind["datum_kandidat"] == 0 and blind["datum_kandidat_von"] == 2 and blind["absender_im_text"] == 0
    assert m.lesen["fehlt", "lern"]["nicht_verfuegbar"] == 2 and m.lesen["fehlt", "lern"]["docs"] == 0
    assert m.lesen["wirft", "lern"]["fehler"] == 2 and m.lesen["wirft", "zurueck"]["fehler"] == 1
    text = "\n".join([*ts.zeilen(m), *meldungen, capsys.readouterr().out])
    assert "geheimer Seitentext" not in text and GEHEIM not in text
    assert "RuntimeError=3" in text                          # nur die Fehlerart
    assert any(z.startswith("Lesen perfekt lern: datum_kandidat=2/2 datum_regel=2/2 datum_entscheidung=2/2 "
                            "absender_im_text=2/2 woerter_je_seite=") for z in ts.zeilen(m))


def test_vision_ueber_lese_seiten(tmp_path, monkeypatch):
    b, texte = _lese_bau()
    welt = Welt(tmp_path, monkeypatch, b, texte)
    reihenfolge = iter(["a", "b", "c"])

    def lese_seiten(pdf, schluessel, nummern, bereich, bau, behalten):
        d = next(reihenfolge)
        assert pdf == welt.datei(d) and not behalten and re.fullmatch(r"[0-9a-f]{64}", schluessel)
        (bereich / "seiten").mkdir(exist_ok=True)
        (bereich / "seiten" / f"{schluessel}-1.liegengeblieben").write_text(texte[d])
        daten = {"breite": 100, "hoehe": 100, "zeilen": [
            {"text": z, "konfidenz": 0.9, "ecken": [[0, 0], [1, 0], [1, 1], [0, 1]], "woerter": []}
            for z in texte[d].splitlines()]}
        ziel = bau / f"{schluessel}-1.vision.json"
        ziel.write_text(json.dumps(daten))
        return {1: ziel}, 1

    monkeypatch.setattr(av, "lese_seiten", lese_seiten)
    (bestehend := welt.bereich / "seiten").mkdir()
    (bestehend / ("f" * 64 + "-1.vision.json")).write_text("bestehendes Ergebnis")
    m = welt.messe(_zeilen_der_fassung(b), [ll.VisionLeser()])
    v = m.lesen["vision", "lern"]
    assert (v["datum_regel"], v["datum_regel_von"], v["konfidenz_n"]) == (3, 3, 3)
    assert [p.name for p in bestehend.iterdir()] == ["f" * 64 + "-1.vision.json"]
    monkeypatch.setattr(av, "lese_seiten", lambda *a, **k: None)
    m = welt.messe(_zeilen_der_fassung(b), [ll.VisionLeser()])
    assert m.lesen["vision", "lern"]["nicht_verfuegbar"] == 3


def test_tessdata_eigen(tmp_path, monkeypatch):
    leser = ts.leser_liste(tmp_path / "gibt-es-nicht")
    titel = [ts.titel(x) for x in leser]
    assert titel.count("tesseract_eigen") == 1 and set(titel) == {"tesseract", "tesseract_eigen", "vision"}
    assert [ts.titel(x) for x in ts.leser_liste(None)] == [t for t in titel if t != "tesseract_eigen"]
    b, texte = _lese_bau()
    eigen = [x for x in leser if ts.titel(x) == "tesseract_eigen"]
    m = Welt(tmp_path, monkeypatch, b, texte).messe(_zeilen_der_fassung(b), eigen)
    assert m.lesen["tesseract_eigen", "lern"]["nicht_verfuegbar"] == 3


def test_arbeitsordner_entfernt(tmp_path, monkeypatch):
    b, texte = _lese_bau()
    welt = Welt(tmp_path, monkeypatch, b, texte)
    vorher = sorted(p.relative_to(welt.wurzel).as_posix() for p in welt.wurzel.rglob("*"))
    umgebung = os.environ["TMPDIR"]
    welt.messe(_zeilen_der_fassung(b), [Attrappe(welt, "wirft", _wirft), Attrappe(welt, "perfekt")])
    assert welt.ordner_beim_lesen and all(o.is_relative_to(welt.bereich / "testset") for o in welt.ordner_beim_lesen)
    assert not list((welt.bereich / "testset").glob("arbeit-*"))
    assert not [p for p in welt.bereich.rglob("*") if p.suffix in (".jpg", ".json")]
    assert list(welt.tmpdir.iterdir()) == [] and os.environ["TMPDIR"] == umgebung
    assert sorted(p.relative_to(welt.wurzel).as_posix() for p in welt.wurzel.rglob("*")) == vorher
    # auch bei einem Abbruch mitten im Lauf
    monkeypatch.setattr(ts, "_absender_im_text", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        welt.messe(_zeilen_der_fassung(b), [Attrappe(welt, "perfekt")])
    assert not list((welt.bereich / "testset").glob("arbeit-*"))


def test_messung_nur_zahlen(tmp_path, monkeypatch):
    b, texte = _lese_bau()
    _doc(b, "wregel", 8, "Brief-20250412", "Praemienrechnung-Dezember-20250410", datum="20250412",
         was_ist_es="Brief")
    texte["wregel"] = WIDERSPRUCH
    welt = Welt(tmp_path, monkeypatch, b, texte)
    leser = [Attrappe(welt, "perfekt")]
    m = welt.messe(_zeilen_der_fassung(b), leser)
    datei = ts.schreibe_messung(welt.bereich, m, 3, leser)
    assert datei.parent == welt.bereich / "testset" and re.fullmatch(r"messung-v3-\d+\.json", datei.name)
    assert stat.S_IMODE(datei.stat().st_mode) == 0o400
    daten = json.loads(datei.read_text("ascii"))
    assert daten["version"] == 3 and daten["leser"] == {"perfekt": "attrappe 1"} and daten["codestand"]
    roh = datei.read_text("ascii") + "\n".join(ts.zeilen(m))
    for verboten in (*NAMEN, "Police", "Rechnungsdatum", "vielen", "Brief", "wurzel"):
        assert verboten not in roh, verboten
    for zeile in ts.zeilen(m):
        assert re.fullmatch(r"(Testset|Lesen|Felder|Datum Fehler|Name bereinigt|Zeitraum|Abgleich|W-1r|Hinweis)"
                            r"[ :].*", zeile), zeile


def test_ohne_modell_keine_frage(tmp_path, monkeypatch):
    b, texte = _lese_bau()
    welt = Welt(tmp_path, monkeypatch, b, texte)
    leser = [Attrappe(welt, "eins"), Attrappe(welt, "zwei")]

    def nie(*_a, **_k):
        raise AssertionError("ohne --modell wird nie gefragt")

    monkeypatch.setattr(lp, "frage", nie)
    monkeypatch.setattr(lp, "benenne", nie)
    m = welt.messe(_zeilen_der_fassung(b), leser)
    assert m.lesen["eins", "lern"]["datum_entscheidung"] == 3
    aufrufe = []

    def benenne(bilder, text, erste_seiten=None):
        aufrufe.append(text)
        assert bilder and "Rechnungsdatum" in text
        return {"name": "x.pdf", "felder": {"datum": "20990101", "gruppe": "korrespondenz"}, "datum_weg": "modell"}

    monkeypatch.setattr(lp, "benenne", benenne)
    m = welt.messe(_zeilen_der_fassung(b), leser, modell=True)
    assert len(aufrufe) == 6                                       # je Leser und Dokument einmal
    assert m.lesen["eins", "lern"]["datum_entscheidung"] == 3       # die Regel ersetzt das erfundene Modell-Datum
    # ohne gespeicherte Felder: nur mit --modell eine Entscheidung
    welt.bau.liste = [e for e in b.liste if e["art"] != "felder"]
    monkeypatch.setattr(lp, "benenne", nie)
    assert welt.messe(_zeilen_der_fassung(b), leser).lesen["eins", "lern"]["datum_entscheidung_von"] == 0
    monkeypatch.setattr(lp, "benenne", benenne)
    assert welt.messe(_zeilen_der_fassung(b), leser, modell=True).lesen["eins", "lern"]["datum_entscheidung_von"] == 3


# --- W-1r und Abgleich -----------------------------------------------------------------------------------------------

def _w1r(alt: dict, neu: dict, alt_z: dict | None = None, neu_z: dict | None = None) -> dict:
    def c(werte):
        basis = {"datum_kandidat": 50, "datum_regel": 40, "absender_im_text": 60, "docs": 70, "seiten": 100,
                 "sekunden": 100.0, "fehler": 0, "nicht_verfuegbar": 0, "datum_kandidat_von": 70,
                 "datum_regel_von": 70, "absender_im_text_von": 70}
        return {**basis, **werte}

    return ts.urteil_w1r({("tesseract", "lern"): c(alt), ("tesseract_eigen", "lern"): c(neu),
                          ("tesseract", "zurueck"): c(alt_z or {}), ("tesseract_eigen", "zurueck"): c(neu_z or {})},
                         "tesseract", "tesseract_eigen")


def test_urteil_w1r():
    gut = {"datum_kandidat": 54, "datum_regel": 42, "absender_im_text": 61}      # +7 von 210 = 3,3 %
    assert _w1r({}, gut) == {"wechsel": True, "a": True, "b": True, "c": True, "d": True}
    u = _w1r({}, {"datum_kandidat": 54, "datum_regel": 42, "absender_im_text": 60})       # +6 < 6,3
    assert (u["wechsel"], u["a"]) == (False, False)
    u = _w1r({}, gut, neu_z={"datum_regel": 39})
    assert (u["wechsel"], u["b"], u["a"]) == (False, False, True)
    u = _w1r({}, {"datum_kandidat": 62, "datum_regel": 45, "absender_im_text": 58})
    assert (u["wechsel"], u["c"], u["a"]) == (False, False, True)
    u = _w1r({}, {**gut, "sekunden": 251.0})
    assert (u["wechsel"], u["d"], u["a"]) == (False, False, True)
    assert _w1r({}, {**gut, "sekunden": 250.0})["wechsel"] is True
    assert _w1r({}, {**gut, "fehler": 1})["wechsel"] is False               # unvollstaendig: kein Wechsel
    assert _w1r({}, {**gut, "nicht_verfuegbar": 70, "docs": 0})["wechsel"] is False
    klein = {k: 2 for k in ("datum_kandidat", "datum_regel", "absender_im_text", "datum_kandidat_von",
                            "datum_regel_von", "absender_im_text_von")}
    assert _w1r(klein, {**klein, "datum_regel": 3})["a"] is False                 # mindestens 2 Treffer


def test_abgleich_gleich_probe(tmp_path, monkeypatch):
    b = _felder_bau()
    _doc(b, "ausser", 5, "Brief-20250120", "Vertrag-20250120", datum="20250120")
    b.liste.append(_e("referenzmenge", name="04_Versicherungen", dokumente=["l1", "l2", "ausser", "fremd"]))
    zeilen = [z for z in _zeilen_der_fassung(b) if z["dokument"] != "ausser"]
    welt = Welt(tmp_path, monkeypatch, b, {})
    m = welt.messe(zeilen)
    soll = ak.probe_zeilen(b.liste, ORTE, [], [], HEUTE, texte=welt.texte, nur={"l1", "l2"})
    assert m.abgleich == ["dokumente=2", *soll]
    assert [z for z in ts.zeilen(m) if z.startswith("Abgleich: ")] == [f"Abgleich: {z}" for z in m.abgleich]
    assert "Probe art: gleich=0 anders=1" in "\n".join(soll)                 # nur l2, nicht «ausser»
    ganz = "\n".join(ak.probe_zeilen(b.liste, ORTE, [], [], HEUTE, texte=welt.texte))
    assert "Probe art: gleich=0 anders=2" in ganz                              # ohne `nur` wie heute
    ohne = [e for e in b.liste if e["art"] != "referenzmenge"]
    welt.bau.liste = ohne
    assert welt.messe(zeilen).abgleich == ["referenzmenge_fehlt=1"]


def test_testset_zeile_name_bereinigt(tmp_path, monkeypatch):
    """N-1: je Teil und Regel, wie oft sie am Werkzeugnamen traefe und ob der Nutzer den entfernten Teil auch nicht hat
    (`wie_nutzer`) oder behalten hat (`anders`). Nur entschiedene Namen (Art), nur Zahlen; keine Regel aendert hier
    einen Namen."""
    b = Bau()
    _doc(b, "l1", 1, "Police-12345678-20240131", "Police-20240131", datum="20240131")          # wie der Nutzer
    _doc(b, "l2", 2, "Police-87654321-20240131", "Police-87654321-20240131", datum="20240131")  # Der Nutzer behaelt
    _doc(b, "z1", 3, "Anstellungsbestaetigung-Anstellung-20240131", "Anstellungsbestaetigung-20240131",
         datum="20240131")
    welt = Welt(tmp_path, monkeypatch, b, {})
    m = welt.messe(_zeilen_der_fassung(b, zurueck=("z1",)))
    text = ts.zeilen(m)
    assert "Name bereinigt lern: nummer=2 wie_nutzer=1 anders=1" in text, text
    assert "Name bereinigt lern: doppelt=0 wie_nutzer=0 anders=0" in text, text
    assert "Name bereinigt zurueck: doppelt=1 wie_nutzer=1 anders=0" in text, text
    zeilen_ = [z for z in text if z.startswith("Name bereinigt ")]
    assert len(zeilen_) == 10 and all(re.fullmatch(r"Name bereinigt (lern|zurueck): [a-z_]+=\d+ wie_nutzer=\d+ "
                                                   r"anders=\d+", z) for z in zeilen_)
    assert "12345678" not in "\n".join(text)
