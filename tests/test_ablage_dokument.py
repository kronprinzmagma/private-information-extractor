"""Dokument über Versionen, Felder und Bestätigungen als Ereignis, Wiederaufbau ohne OCR und Modell (Plan 03-05c).

Ein Dokument ist die Exemplar-ID seiner ersten Version (I-1); Versionen hängen über die Beziehung `verbessert` daran.
Felder (`felder`) und Bestätigungen (`bestaetigung`) sind Ereignisse am Dokument (I-2). Nur erfundene Dateien in tmp;
das Modell ist ersetzt (`lokal_probe.frage`), Vision wird nicht gebraucht.
"""

# ruff: noqa: F811 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import hashlib
import os
import sqlite3
import sys
import time

import pytest

import ablage_anwenden as aa
import ablage_ereignisse as ae
import ablage_register as ar
import ablage_umzug as um
import ablage_verbessern as av
import lokal_probe as lp
from tests.test_ablage_benennen_vorschlag import BANK, BRIEF, REGELN_ORT, TB, Gemma, Ort, _phase02, ort  # noqa: F401
from tests.test_ablage_lernen import WOHNEN, A, _etikett, _finder, _zahl
from tests.test_lokal_aufbereiten import GEHEIM, pdf, textseite

VERS = f"04_Vers-{GEHEIM}"
SCAN = f"{VERS}/scan_0001.pdf"
ABSENDER = f"Seeblick {GEHEIM} AG"
POLICE = {**BRIEF, "was_ist_es": "Police", "absender": ABSENDER, "titel": "Hausrat", "datum": "2024-01-31"}


# --- Hilfen --------------------------------------------------------------------------------------------------------

def _sicht(ort: Ort) -> ae.Sicht:
    return ae.Sicht(ae.lies(ort.bereich)[0])


def _inventar(ort: Ort) -> ae.Sicht:
    um.binde_umzug(um._arbeit(ort.umzug), ort.wurzel)
    um.inventar(ort.wurzel, ort.umzug)
    ae.nachtragen(ort.bereich, ort.umzug)
    return _sicht(ort)


def _nur_zahlen(text: str) -> None:
    for verboten in (GEHEIM, "Seeblick", "scan_0001", "Hausrat", "Police"):
        assert verboten not in text, verboten


def _benenne(ort: Ort, monkeypatch, rel: str = SCAN) -> str:
    """Wie nach `aufbereiten`, dann `benennen` mit der Modell-Attrappe; gibt den Pfad nach dem Benennen."""
    (ort.wurzel / rel).parent.mkdir(parents=True, exist_ok=True)
    pdf(ort.wurzel / rel, textseite(["Seeblick Versicherung", "Police", "Hausrat"]))
    ort.aufbereitet(rel)
    # Seit 03-05d legt benennen auch ab: die Regel haelt die Police im eigenen Themenordner (Absenderordner).
    (ort.umzug / "zuordnung.yaml").write_text(
        REGELN_ORT + f"  - {{absender: {ABSENDER}, art: \"*\", ordner: {rel.split('/', 1)[0]}}}\n", encoding="utf-8")
    monkeypatch.setattr(lp, "frage", Gemma(POLICE))
    assert ort.main("benennen", str(ort.wurzel), "--ordner", rel.split("/", 1)[0],
                    "--sicherung", str(ort.sichere())) == 0
    (neu,) = [x for x in _sicht(ort).aktuelle() if x["pfad"].startswith(rel.split("/", 1)[0] + "/")
              and "Police" in x["name"]]
    return neu["pfad"]


def _verbessere(ort: Ort, rel: str) -> None:
    """Wie `verbessern`: Original ins Archiv, neue Fassung am selben Pfad, ein Vorschlag über `aa.anwenden`."""
    sicht = _inventar(ort)
    x = sicht.an(rel)
    archiv = f"99_Archiv/verbessert/{rel}"
    inhalt = (ort.wurzel / rel).read_bytes() + b"\n% verbessert\n"
    quelle = ort.bereich / "ergebnis" / f"neu-{time.time_ns()}.pdf"
    quelle.parent.mkdir(parents=True, exist_ok=True)
    quelle.write_bytes(inhalt)
    sha = hashlib.sha256(inhalt).hexdigest()
    gruppe = {"id": os.urandom(16).hex(), "art": "verbessern", "schritte": [
        {"op": "verschiebe", "exemplar": x["exemplar"], "alt": rel, "neu": archiv, "sha256": x["sha256"],
         "groesse": x["groesse"], "grund": "verbessert", "zusatz": {"herkunft": x["herkunft"] or "alt"}},
        {"op": "veroeffentliche", "quelle": str(quelle.relative_to(ort.bereich)), "neu": rel, "sha256": sha,
         "grund": "verbessert",
         "zusatz": {"herkunft": x["herkunft"] or "alt", "beziehung": {
             "art": "verbessert", "alt": {"sha256": x["sha256"], "exemplar": x["exemplar"]}}}}],
        "soll": [{"pfad": rel, "sha256": sha}, {"pfad": archiv, "sha256": x["sha256"]}], "nicht_mehr": []}
    stand = [e["id"] for e in ae.lies(ort.bereich)[0] if e["art"] == "inventarstand"]
    datei = aa.schreibe_vorschlag(ort.bereich, {
        "schema": aa.SCHEMA_VORSCHLAG, "art": "verbessern", "wurzel": str(ort.wurzel),
        "wurzel_id": ort.bereich.name, "umfang": sorted({rel.split("/", 1)[0], "99_Archiv"}),
        "codestand": ae.codestand(), "modell": "", "erstellt_ns": time.time_ns(),
        "inventar_ereignis": stand[-1] if stand else None, "kennzahl": None, "gruppen": [gruppe]})
    angewendet = aa.anwenden(datei, ort.basis, ort.umzug, ort.sichere(), melde=lambda _text: None)
    assert angewendet["angewendet"] == 1, angewendet
    ae.nachtragen(ort.bereich, ort.umzug)


# --- Task 1: Tracer ------------------------------------------------------------------------------------------------

def test_felder_ueberleben_die_verbesserung(ort, monkeypatch, capsys):
    capsys.readouterr()
    pfad = _benenne(ort, monkeypatch)
    _nur_zahlen(capsys.readouterr().out)
    sicht = _sicht(ort)
    alt = sicht.an(pfad)
    (felder,) = [e["daten"] for e in ae.lies(ort.bereich)[0] if e["art"] == "felder"]
    assert felder["dokument"] == alt["exemplar"] and felder["exemplar"] == alt["exemplar"]
    assert felder["sha256"] == alt["sha256"] and felder["quelle"] == "modell"
    assert felder["felder"]["absender"] == ABSENDER and felder["felder"]["was_ist_es"] == "Police"
    assert felder["vorschlag"] and felder["gruppe"]
    (benennen,) = [e for e in ae.lies(ort.bereich)[0] if e["art"] == "stufe" and e["daten"]["stufe"] == "benennen"]
    assert benennen["lauf"] == [e for e in ae.lies(ort.bereich)[0] if e["art"] == "felder"][0]["lauf"]

    _verbessere(ort, pfad)
    _nur_zahlen(capsys.readouterr().out)
    sicht = _sicht(ort)
    neu = sicht.an(pfad)
    assert neu["exemplar"] != alt["exemplar"] and neu["sha256"] != alt["sha256"]
    dokument = sicht.dokument(neu["exemplar"])
    assert dokument == alt["exemplar"] == sicht.dokument(alt["exemplar"])
    assert sicht.versionen(dokument) == [alt["exemplar"], neu["exemplar"]]
    assert sicht.felder(dokument) == felder["felder"]
    assert sicht.felder(sicht.dokument(neu["exemplar"]))["absender"] == ABSENDER
    stufen = sicht.stufen(dokument)
    assert stufen["benennen"][0]["daten"]["sha256"] == alt["sha256"]       # von der alten Version


def test_bytegleiche_exemplare_sind_zwei_dokumente(ort):
    roh = (ort.wurzel / BANK / "scan_0001.pdf").read_bytes()
    (ort.wurzel / VERS).mkdir()
    (ort.wurzel / VERS / "kopie.pdf").write_bytes(roh)
    sicht = _inventar(ort)
    a = sicht.an(f"{BANK}/scan_0001.pdf")
    b = sicht.an(f"{VERS}/kopie.pdf")
    assert a["sha256"] == b["sha256"]
    # Eine Beziehung doppelt und eine alte Inhaltsbeziehung ohne Exemplar-ID verbinden keine Dokumente.
    with ae.Schreiber(ort.bereich, ort.bereich.name, "test") as s:
        s.schreibe("beziehung", {"art": "doppelt", "alt": {"sha256": b["sha256"], "exemplar": b["exemplar"]},
                                 "neu": {"sha256": a["sha256"], "exemplar": a["exemplar"]}})
        s.schreibe("beziehung", {"art": "verbessert", "alt": {"sha256": a["sha256"], "exemplar": None},
                                 "neu": {"sha256": b["sha256"], "exemplar": None}})
    sicht = _sicht(ort)
    assert sicht.dokument(a["exemplar"]) == a["exemplar"]
    assert sicht.dokument(b["exemplar"]) == b["exemplar"]
    assert sicht.versionen(a["exemplar"]) == [a["exemplar"]]
    assert sicht.felder(a["exemplar"]) is None


def test_altes_register_bekommt_neue_tabellen(ort, monkeypatch):
    alte_arten = tuple(a for a in ae.ARTEN if a not in ("felder", "bestaetigung"))
    assert len(alte_arten) == len(ae.ARTEN) - 2
    pfad = ort.tmp / "alt" / "register.db"
    with monkeypatch.context() as m:
        m.setattr(ae, "ARTEN", alte_arten)
        m.setattr(ar, "TABELLEN", ("ereignis", *(f"e_{a}" for a in alte_arten)))
        ar.oeffne(pfad).close()
    tabellen = {z[0] for z in sqlite3.connect(pfad).execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "e_felder" not in tabellen
    conn = ar.oeffne(pfad)
    try:
        tabellen = {z[0] for z in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"e_felder", "e_bestaetigung"} <= tabellen
        spalten = [z[1] for z in conn.execute("PRAGMA table_info(e_felder)")]
        assert spalten == ["id", *ar.FELDER["felder"], "daten"]
        assert {"dokument", "exemplar", "sha256", "felder", "quelle", "vorschlag", "gruppe"} <= set(spalten)
        spalten = [z[1] for z in conn.execute("PRAGMA table_info(e_bestaetigung)")]
        assert {"dokument", "feld", "wert", "wie", "korrektur", "ereignis"} <= set(spalten)
        conn.execute("INSERT INTO e_felder (id) VALUES ('x')")
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute("DELETE FROM e_felder")              # Trigger auch auf der neuen Tabelle
    finally:
        conn.close()


def test_stufen_je_dokument(ort, monkeypatch):
    pfad = _benenne(ort, monkeypatch)
    _verbessere(ort, pfad)
    sicht = _sicht(ort)
    dokument = sicht.dokument(sicht.an(pfad)["exemplar"])
    conn = ar.oeffne(ar.register_fuer(ort.bereich))
    try:
        je = ar.stufen_je_dokument(conn)
        assert je[dokument] == sicht.stufen(dokument)
        assert "benennen" in je[dokument]
        assert set(je) == set(sicht.dokumente())
        (zeile,) = conn.execute("SELECT dokument, quelle FROM e_felder").fetchall()
        assert zeile == (dokument, "modell")
    finally:
        conn.close()
    neu = ar.neu_aufbauen(ort.bereich)
    conn = sqlite3.connect(neu)
    try:
        assert conn.execute("SELECT count(*) FROM e_felder").fetchone()[0] == 1
    finally:
        conn.close()


# --- Task 2: Bestaetigung je Feld, Leser auf Ereignissen, Wiederaufbau ----------------------------------------------

nur_macos = pytest.mark.skipif(sys.platform != "darwin", reason="Finder-Etiketten nur unter macOS")


def _bestaetigungen(ort: Ort) -> list[dict]:
    return [e["daten"] | {"id": e["id"]} for e in ae.lies(ort.bereich)[0] if e["art"] == "bestaetigung"]


def _lernen(ort: Ort, capsys) -> str:
    capsys.readouterr()
    assert ort.main("lernen", str(ort.wurzel)) == 0
    aus = capsys.readouterr().out
    _nur_zahlen(aus)
    return aus


@nur_macos
def test_etikett_bestaetigt_drei_felder_einmal(ort, monkeypatch, capsys):
    pfad = _benenne(ort, monkeypatch)
    _etikett(ort.wurzel / pfad, ["Grün\n2"])
    aus = _lernen(ort, capsys)
    assert _zahl(aus, "bestaetigt_feld") == 3
    x = _sicht(ort).an(pfad)
    werte = {b["feld"]: (b["wert"], b["wie"], b["korrektur"], b["dokument"]) for b in _bestaetigungen(ort)}
    assert werte == {"name": (pfad.split("/")[-1], "etikett", False, x["exemplar"]),
                     "themenordner": (VERS, "etikett", False, x["exemplar"]),
                     "ort": (pfad.rpartition("/")[0], "etikett", False, x["exemplar"])}
    assert len(_bestaetigungen(ort)) == 3
    aus = _lernen(ort, capsys)                                     # nichts geaendert: keine weiteren
    assert _zahl(aus, "bestaetigt_feld") == 0 and len(_bestaetigungen(ort)) == 3
    assert set(_sicht(ort).bestaetigungen(x["exemplar"])) == {"name", "themenordner", "ort"}


def test_finder_verschiebung_ist_korrektur_am_dokument(ort, monkeypatch, capsys):
    pfad = _benenne(ort, monkeypatch)
    name = pfad.split("/")[-1]
    dokument = _sicht(ort).an(pfad)["exemplar"]
    _finder(ort, pfad, f"{WOHNEN}/{name}")
    _lernen(ort, capsys)
    (ort_ext,) = [e for e in ae.lies(ort.bereich)[0] if e["art"] == "exemplar_ort" and e["daten"]["wie"] == "extern"]
    werte = {b["feld"]: b for b in _bestaetigungen(ort)}
    assert set(werte) == {"themenordner", "ort"}
    for feld in ("themenordner", "ort"):
        b = werte[feld]
        assert (b["wert"], b["wie"], b["korrektur"], b["ereignis"], b["dokument"]) == (
            WOHNEN, "finder", True, ort_ext["id"], dokument)

    _finder(ort, f"{WOHNEN}/{name}", f"{WOHNEN}/{A}")               # Der Nutzer benennt um
    _lernen(ort, capsys)
    nutzer = [e for e in ae.lies(ort.bereich)[0] if e["art"] == "name" and e["daten"]["herkunft"] == "nutzer"]
    (b,) = [b for b in _bestaetigungen(ort) if b["feld"] == "name"]
    assert (b["wert"], b["wie"], b["korrektur"], b["ereignis"]) == (A, "finder", True, nutzer[-1]["id"])
    anzahl = len(_bestaetigungen(ort))
    assert anzahl == 3
    _lernen(ort, capsys)
    assert len(_bestaetigungen(ort)) == anzahl
    sicht = _sicht(ort)
    assert {f: b["wert"] for f, b in sicht.bestaetigungen(dokument).items()} == {
        "themenordner": WOHNEN, "ort": WOHNEN, "name": A}


@nur_macos
def test_nutzer_name_mit_etikett_bestaetigbar(ort, monkeypatch, capsys):
    sha = ort.aufbereitet(f"{BANK}/scan_0001.pdf")
    _phase02(ort, sha, von_nutzer=True, name="Nutzer-Eigener-Name-20240131.pdf")
    monkeypatch.setattr(lp, "frage", Gemma())
    assert ort.main("benennen", str(ort.wurzel), "--ordner", BANK, "--sicherung", str(ort.sichere())) == 0
    pfad = f"{TB}/Nutzer-Eigener-Name-20240131.pdf"
    x = _sicht(ort).an(pfad)
    assert x["herkunft"] == "nutzer"
    (felder,) = [e["daten"] for e in ae.lies(ort.bereich)[0] if e["art"] == "felder"]
    assert felder["quelle"] == "nutzer"
    # Ein zweites, benanntes Dokument im Konflikt wird nicht bestaetigt.
    (ort.wurzel / VERS).mkdir()
    pfad2 = _benenne(ort, monkeypatch)
    y = _sicht(ort).an(pfad2)
    with ae.Schreiber(ort.bereich, ort.bereich.name, "test") as s:
        s.schreibe("absicht", {"journal": "journal-erfunden.jsonl", "zeile": 1, "ergebnis": "konflikt",
                               "exemplar": y["exemplar"]})
    _etikett(ort.wurzel / pfad, ["Grün\n2"])
    _etikett(ort.wurzel / pfad2, ["Green\n2"])
    aus = _lernen(ort, capsys)
    assert _zahl(aus, "bestaetigt_feld") == 3 and _zahl(aus, "konflikt") == 1
    assert {b["dokument"] for b in _bestaetigungen(ort)} == {x["exemplar"]}
    assert {b["feld"]: b["wert"] for b in _bestaetigungen(ort)} == {
        "name": "Nutzer-Eigener-Name-20240131.pdf", "themenordner": BANK, "ort": TB}


@nur_macos
def test_bestaetigung_bleibt_nach_verbesserung(ort, monkeypatch, capsys):
    pfad = _benenne(ort, monkeypatch)
    _etikett(ort.wurzel / pfad, ["Grün\n2"])
    _lernen(ort, capsys)
    dokument = _sicht(ort).an(pfad)["exemplar"]
    vorher = _sicht(ort).bestaetigungen(dokument)
    assert set(vorher) == {"name", "themenordner", "ort"}
    _verbessere(ort, pfad)
    from ablage_lernen import hat_gruenes_etikett
    assert not hat_gruenes_etikett(ort.wurzel / pfad)                 # neue Datei ohne Etikett
    _lernen(ort, capsys)
    sicht = _sicht(ort)
    assert sicht.dokument(sicht.an(pfad)["exemplar"]) == dokument
    assert sicht.bestaetigungen(dokument) == vorher                    # auch nicht vom archivierten Original
    assert len(_bestaetigungen(ort)) == 3


def test_verbesserte_fassung_gilt_als_benannt(ort, monkeypatch):
    pfad = _benenne(ort, monkeypatch)
    _verbessere(ort, pfad)
    sicht = _sicht(ort)
    neu = sicht.an(pfad)
    assert not [e for e in ae.lies(ort.bereich)[0] if e["art"] == "stufe" and e["daten"]["stufe"] == "benennen"
                and e["daten"]["sha256"] == neu["sha256"]]
    assert sicht.dokument(neu["exemplar"]) in av.benannte(sicht)
    gewaehlt, zahlen = av.auswahl(ort.wurzel, ort.bereich, ort.umzug, VERS, None)
    # 03-05r: eine verbesserte Fassung ohne passende Metadaten wird nur zum Nachfuehren gewaehlt, nie neu gebaut
    assert all(x.get("nur_metadaten") for x in gewaehlt) and zahlen["nicht_benannt"] == 0
    assert len(gewaehlt) + zahlen["schon_verbessert"] == 1


def _scheitert(*_a, **_k):
    raise AssertionError("OCR oder Modell beim Wiederaufbau")


def _je_dokument(sicht: ae.Sicht) -> dict:
    return {d: (sicht.felder(d), {f: (b["wert"], b["wie"], b["korrektur"]) for f, b in sicht.bestaetigungen(d).items()},
                sicht.versionen(d)) for d in sicht.dokumente()}


def test_wiederaufbau_ohne_ocr_und_modell(ort, monkeypatch, capsys):
    pfad = _benenne(ort, monkeypatch)
    name = pfad.split("/")[-1]
    _finder(ort, pfad, f"{WOHNEN}/{name}")
    _lernen(ort, capsys)
    _verbessere(ort, f"{WOHNEN}/{name}")
    _lernen(ort, capsys)
    laufend = _sicht(ort)
    assert any(laufend.bestaetigungen(d) for d in laufend.dokumente())
    assert any(laufend.felder(d) for d in laufend.dokumente())
    conn = ar.oeffne(ar.register_fuer(ort.bereich))
    try:
        a = ar.historie(conn)
        sicht_a = ae.Sicht(ar.ereignisse(conn, ae.ARTEN))
    finally:
        conn.close()

    import lokal_aufbereiten as auf
    import lokal_text as lt
    for modul, namen in ((auf, ("lies_bild", "lese_vision")), (lp, ("frage",)),
                         (lt, ("lies", "lies_textebene", "ergaenze_ocr"))):
        for n in namen:
            monkeypatch.setattr(modul, n, _scheitert)
    neu = ar.neu_aufbauen(ort.bereich)
    conn = ar.oeffne(neu)
    try:
        assert ar.historie(conn) == a
        sicht_b = ae.Sicht(ar.ereignisse(conn, ae.ARTEN))
    finally:
        conn.close()
    assert _je_dokument(sicht_b) == _je_dokument(sicht_a) == _je_dokument(laufend)
    assert a["e_felder"] and a["e_bestaetigung"]
