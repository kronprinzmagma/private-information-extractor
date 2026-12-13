"""Steuer nach 03-SOLL 5.2 (Plan 03-05g, Task 2 und 3): Markierung `steuerrelevant` mit Steuerjahren am Dokument.

Die Markierung wählt später die Belege für die Steuererklärung aus; sie ändert weder Name noch Ort. Steuer im
engen Sinn wird erkannt, markiert und nicht bewegt (N-4, Vorgabe bis Nutzer-Entscheid im Metaprojekt). Nur erfundene
Dateien in tmp, das Modell ist ersetzt, keine Cloud.
"""

# ruff: noqa: F811 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import datetime

import pytest

import ablage_benennen as ab
import ablage_doppelte as ad
import ablage_entscheidung as en
import ablage_ereignisse as ae
import ablage_verbessern as av
import lokal_probe as lp
from tests.test_ablage_benennen_vorschlag import JA
from tests.test_ablage_durchlauf import (GEHEIM, SEEBLICK, VERS, Modell, ablage, ablage_mit, aufbereitet,  # noqa: F401
                                         dokument_an, durchlauf, ereignisse, felder, kette_von, nur_zahlen,
                                         zuordnung)
from tests.test_lokal_aufbereiten import pdf, textseite

HEUTE = datetime.date(2026, 11, 26)
LOHNWERK = f"Lohnwerk {GEHEIM} AG"


def _f(art: str, zeitraum: str = "", datum: str = "", titel: str = "", absender: str = "Musterbank AG") -> dict:
    return {"was_ist_es": art, "titel": titel, "absender": absender, "zeitraum": zeitraum, "datum": datum,
            "gruppe": "korrespondenz", "person": ""}


# --- Steuerjahre --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("felder", "jahre"), [
    (_f("Lohnausweis", "2024-01 bis 2024-12", "20250210"), [2024]),
    (_f("Zinsbescheinigung", "", "20250215"), [2024]),                  # Bescheinigung Januar bis März: Vorjahr
    (_f("Zinsausweis", "", "20250515"), [2025]),
    (_f("Prämienbescheinigung", "2023-11 bis 2024-02", "20240310"), [2023, 2024]),
    (_f("Bescheinigung", "", "20250120", titel="Säule 3a"), [2024]),
    (_f("Spendenbestätigung", "2024", "20250105"), [2024]),
    (_f("Veranlagungsverfügung", "2023", "20241001", absender="Kantonales Steueramt"), [2023]),
    (_f("Steuererklärung", "", "20250320"), [2024]),
])
def test_steuerjahre_nach_dokumentart(felder, jahre):
    assert ab.steuerart(felder)
    assert ab.steuerjahre(felder, HEUTE) == jahre


@pytest.mark.parametrize("felder", [
    _f("Police", "", "20250110", titel="Hausrat"),
    _f("Police", "2013", "20250110", titel="Säule 3a"),                   # Vertrag mit Steuerwort: nicht markiert
    _f("Vertrag", "", "20250110", titel="Hypothek"),
    _f("Rechnung", "2025-01", "20250205", titel="Strom"),
    _f("Brief", "", "20250205", titel="Kontoeröffnung"),
])
def test_keine_steuerart(felder):
    assert not ab.steuerart(felder)


@pytest.mark.parametrize("zeitraum", ["ab 2013", "seit 2013", "gültig ab 2013", "2013 bis heute"])
def test_steuerjahre_offener_zeitraum(zeitraum):
    """N-3: ein offener Zeitraum ergibt nur das Jahr des Dokumentdatums, nie alle Jahre bis heute."""
    assert ab.steuerjahre(_f("Vorsorgeausweis", zeitraum, "20250610"), HEUTE) == [2025]
    assert ab.steuerjahre(_f("Vorsorgeausweis", zeitraum, ""), HEUTE) == []
    # Police mit Jahr ab (05x-P): Zeitraum ist nur das Jahr ab, gilt nicht als Steuerjahr.
    assert ab.steuerjahre(_f("Police", "2013", "20250610"), HEUTE) == [2025]


def test_steuerjahre_ohne_gueltiges_datum_und_zeitraum():
    assert ab.steuerjahre(_f("Lohnausweis"), HEUTE) == []
    assert ab.steuerjahre(_f("Lohnausweis", "2027", "20270110"), HEUTE) == []            # Zukunft


def test_sonderordner_nur_neu_einlesen():
    assert ab.SONDERORDNER == ("_neu-einlesen",)
    assert ab.ALTE_SONDERORDNER == ("_unsicher", "_nicht-erkannt")
    assert not hasattr(ab, "ist_steuer") and not hasattr(ab, "STEUER_WOERTER")


def test_ort_rang_unklar_mit_grund():
    assert ad._ort("98_Unklar/unsicher/a.pdf") == 0
    assert ad._ort("02_Bank/_unsicher/a.pdf") == ad._ort("02_Bank/_nicht-erkannt/a.pdf") == 0
    assert ad._ort("02_Bank/_neu-einlesen/a.pdf") == 1
    assert ad._ort("02_Bank/Talblick/a.pdf") == 2


# --- Steuer im engen Sinn: erkennen, markieren, nicht bewegen (N-4) ------------------------------------------------

@pytest.mark.parametrize("felder", [
    _f("Veranlagungsverfügung", "2023", "20241001"),
    _f("Steuererklärung", "", "20250320"),
    _f("eSteuerauszug", "", "20250120"),
    _f("Schreiben", "", "20250120", absender="Kantonales Steueramt"),
])
def test_steuer_eng_erkannt(felder):
    assert en.steuer_eng(felder)


def test_steuer_eng_ruht():
    eng = _f("Veranlagungsverfügung", "2023", "20241001", absender="Kantonales Steueramt")
    lohn = _f("Lohnausweis", "2024", "20250210", absender=LOHNWERK)
    eingaben = [en.Eingabe("v", "02_Bank/alt/Scan-1.pdf", "Steueramt-Veranlagung-2023.pdf", "sicher", eng,
                           schluessel=ab.regelschluessel(eng)),
                en.Eingabe("u", "Scan-2.pdf", "Steueramt-Veranlagung-2022.pdf", "unsicher", eng,
                           schluessel=ab.regelschluessel(eng)),
                en.Eingabe("l", "02_Bank/Scan-3.pdf", "Lohnwerk-Lohnausweis-2024.pdf", "sicher", lohn,
                           schluessel=ab.regelschluessel(lohn))]
    regeln = en.regeln_aus(eingaben, [(ab.regelschluessel(eng)[0], "*", "04_Vers"),
                                      (ab.regelschluessel(lohn)[0], "*", "06_Arbeit")])
    ent = en.entscheide_alle(eingaben, regeln, lambda _e, _i: "04_Vers", ("99_Archiv", "01_Steuern", "98_Unklar"),
                             {}, HEUTE)
    assert ent["v"].soll == "02_Bank/alt/Steueramt-Veranlagung-2023.pdf"           # Ort bleibt, Name wird vergeben
    assert ent["v"].grund_ort == "steuer_ruht" and ent["v"].nacharbeit is None
    assert ent["u"].soll == "Scan-2.pdf" and ent["u"].nacharbeit is None           # unsicher: bleibt ganz liegen
    assert ent["l"].soll.startswith("06_Arbeit/")                                  # Markierung bewegt nichts
    assert not any(e.soll.startswith(("98_Unklar", "01_Steuern")) for e in ent.values())


# --- Markierung als Ereignis --------------------------------------------------------------------------------------

def _ereignis(nr: int, ereignisart: str, **daten) -> dict:
    return {"id": f"e{nr}", "ns": nr, "art": ereignisart, "daten": daten}


def test_markierung_aufheben():
    liste = [_ereignis(1, "markierung", dokument="d", art="steuerrelevant", jahre=[2024], grund="dokumentart",
                       aktiv=True)]
    assert ae.Sicht(liste).markierungen("d")["steuerrelevant"]["jahre"] == [2024]
    liste.append(_ereignis(2, "markierung", dokument="d", art="steuerrelevant", jahre=[2024], grund="nutzer",
                           aktiv=False))
    sicht = ae.Sicht(liste)
    assert sicht.markierungen("d") == {}
    assert sicht.markierungen("d", mit_aufgehobenen=True)["steuerrelevant"]["grund"] == "nutzer"


def test_markierung_aendert_die_stichwoerter():
    """N-6: mit der Markierung ändern sich die Stichwörter (05r); `verbessern` führt dann nur die Metadaten nach."""
    felder_ = _f("Lohnausweis", "2024", "20250210", absender=LOHNWERK)
    liste = [_ereignis(1, "felder", dokument="d", felder=felder_)]
    vorher = av.angaben_fuer(ae.Sicht(liste), "d", "06_Arbeit/Lohnwerk/Lohnwerk-Lohnausweis-2024.pdf")
    liste.append(_ereignis(2, "markierung", dokument="d", art="steuerrelevant", jahre=[2024], grund="dokumentart",
                           aktiv=True))
    nachher = av.angaben_fuer(ae.Sicht(liste), "d", "06_Arbeit/Lohnwerk/Lohnwerk-Lohnausweis-2024.pdf")
    assert "Steuerjahr 2024" in nachher["stichwoerter"] and "Steuerjahr" not in vorher["stichwoerter"]
    assert {k: v for k, v in nachher.items() if k != "stichwoerter"} == \
        {k: v for k, v in vorher.items() if k != "stichwoerter"}


# --- Stufe entscheidung im Durchlauf --------------------------------------------------------------------------------

ANTWORTEN = {
    "Lohnwerk": {"felder": {**felder(LOHNWERK, "", "2025-02-10", art="Lohnausweis"),
                            "zeitraum": "2024-01 bis 2024-12"}},
    "Seeblick": {"felder": felder(SEEBLICK, "Hausrat")},
}
REGELN_STEUER = (f"struktur: [{VERS}]\nregeln:\n  - {{absender: {SEEBLICK}, art: \"*\", ordner: {VERS}}}\n"
                 f"  - {{absender: {LOHNWERK}, art: \"*\", ordner: {VERS}}}\n")


def _zwei(o) -> tuple[str, str]:
    pdf(o.wurzel / VERS / "scan_0001.pdf", textseite(["Lohnwerk", "Lohnausweis", "erfunden"]))
    pdf(o.wurzel / VERS / "scan_0002.pdf", textseite(["Seeblick", "Police", "erfunden"]))
    aufbereitet(o, f"{VERS}/scan_0001.pdf", "Lohnwerk")
    aufbereitet(o, f"{VERS}/scan_0002.pdf", "Seeblick")
    return f"{VERS}/scan_0001.pdf", f"{VERS}/scan_0002.pdf"


def _markierungen(o) -> dict[str, dict]:
    sicht = ae.Sicht(ae.lies(o.bereich)[0])
    return {d: sicht.markierungen(d) for d in sicht.dokumente()}


def test_markierung_in_der_stufe_entscheidung(tmp_path, monkeypatch, capsys):
    o = ablage_mit(tmp_path, monkeypatch, REGELN_STEUER)
    _zwei(o)
    modell = Modell(ANTWORTEN)
    monkeypatch.setattr(lp, "frage", modell)
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 0
    aus = capsys.readouterr().out
    lohn = dokument_an(o, f"{VERS}/Lohnwerk-{GEHEIM}-AG/" + next(
        p.name for p in (o.wurzel / VERS / f"Lohnwerk-{GEHEIM}-AG").glob("*.pdf")))
    marken = _markierungen(o)
    assert marken[lohn]["steuerrelevant"]["jahre"] == [2024]
    assert marken[lohn]["steuerrelevant"]["grund"] == "dokumentart"
    assert sum(1 for m in marken.values() if "steuerrelevant" in m) == 1               # die Police nicht
    assert "Steuer: steuerrelevant=1 markiert=1 aufgehoben=0 steuer_eng_ruht=0" in aus
    nur_zahlen(aus)
    # Zweiter Lauf ohne Änderung: keine zweite Markierung.
    assert durchlauf(o, "--referenz", VERS) == 0
    assert len(ereignisse(o, "markierung")) == 1


def test_markierung_wird_aufgehoben_wenn_die_art_wechselt(tmp_path, monkeypatch):
    o = ablage_mit(tmp_path, monkeypatch, REGELN_STEUER)
    _zwei(o)
    monkeypatch.setattr(lp, "frage", Modell(ANTWORTEN))
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 0
    sicht = ae.Sicht(ae.lies(o.bereich)[0])
    (lohn,) = [d for d in sicht.dokumente() if "steuerrelevant" in sicht.markierungen(d)]
    with ae.Schreiber(o.bereich, o.bereich.name, "test") as s:
        s.schreibe("felder", {"dokument": lohn, "felder": felder(LOHNWERK, "Brief", art="Brief"), "quelle": "nutzer"})
    assert ab.markiere_steuer(o.wurzel, o.basis, {lohn})["aufgehoben"] == 1
    assert _markierungen(o)[lohn] == {}


def test_nutzer_korrektur_der_markierung_bleibt(tmp_path, monkeypatch):
    o = ablage_mit(tmp_path, monkeypatch, REGELN_STEUER)
    _zwei(o)
    monkeypatch.setattr(lp, "frage", Modell(ANTWORTEN))
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 0
    sicht = ae.Sicht(ae.lies(o.bereich)[0])
    (lohn,) = [d for d in sicht.dokumente() if "steuerrelevant" in sicht.markierungen(d)]
    with ae.Schreiber(o.bereich, o.bereich.name, "test") as s:
        s.schreibe("markierung", {"dokument": lohn, "art": "steuerrelevant", "jahre": [2023], "grund": "nutzer",
                                  "aktiv": True})
    assert ab.markiere_steuer(o.wurzel, o.basis, {lohn})["markiert"] == 0
    assert _markierungen(o)[lohn]["steuerrelevant"]["jahre"] == [2023]


def test_steuerordner_als_quelle_gesperrt(ablage, capsys):
    (ablage.wurzel / "01_Steuern" / "2024").mkdir(parents=True)
    pdf(ablage.wurzel / "01_Steuern" / "2024" / "scan_0009.pdf", textseite(["Steuer", "erfunden"]))
    assert ablage.main("vorschlag", str(ablage.wurzel), "--ordner", "01_Steuern") == 2
    assert durchlauf(ablage, "--ordner", "01_Steuern") == 2
    aus = capsys.readouterr().out
    assert "Steuer" in aus and GEHEIM not in aus


def test_lauf2_neue_logik_markiert_und_schuetzt(tmp_path, monkeypatch, capsys):
    """W2: in Lauf 1 (alte Logik, noch ohne Markierung) fertig; Lauf 2 entscheidet neu, markiert ohne Modellaufruf
    für Felder, und das vom Nutzer bestätigte Dokument behält Name und Ort."""
    o = ablage_mit(tmp_path, monkeypatch, REGELN_STEUER)
    _zwei(o)
    modell = Modell(ANTWORTEN)
    monkeypatch.setattr(lp, "frage", modell)
    neu = en.LOGIK_ORT
    assert neu >= 6                              # 03-05g setzte 6; 03-05h erhoeht auf 7
    with monkeypatch.context() as alt:
        alt.setattr(en, "LOGIK_ORT", neu - 1)
        alt.setattr(ab, "markiere_steuer", lambda *_a, **_k: ab.Counter())
        assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 0
    assert not ereignisse(o, "markierung")
    aufrufe = modell.felder
    sicht = ae.Sicht(ae.lies(o.bereich)[0])
    police = next(d for d in sicht.dokumente() if (sicht.felder(d) or {}).get("absender") == SEEBLICK)
    x = next(x for x in sicht.aktuelle() if sicht.dokument(x["exemplar"]) == police)
    ort_, name = x["pfad"].rsplit("/", 1)
    with ae.Schreiber(o.bereich, o.bereich.name, "test") as s:
        for feld, wert in (("name", name), ("ort", ort_)):
            s.schreibe("bestaetigung", {"dokument": police, "feld": feld, "wert": wert, "wie": "nutzer",
                                        "korrektur": False, "ereignis": None})
    capsys.readouterr()
    assert durchlauf(o, "--referenz", VERS) == 0
    zweiter = ereignisse(o, "durchlauf")[-1]
    ergebnis = {(d, s_): k["ergebnis"] for (d, s_), k in kette_von(o, zweiter["id"]).items()}
    assert ergebnis[police, "entscheidung"] == "erledigt" and ergebnis[police, "felder"] == "nicht_noetig"
    assert modell.felder == aufrufe
    marken = _markierungen(o)
    assert [d for d, m in marken.items() if "steuerrelevant" in m] != [] and "steuerrelevant" not in marken[police]
    sicht = ae.Sicht(ae.lies(o.bereich)[0])
    assert next(x for x in sicht.aktuelle() if sicht.dokument(x["exemplar"]) == police)["pfad"] == x["pfad"]
    nur_zahlen(capsys.readouterr().out)


def test_pruefung_unveraendert_ohne_modell(monkeypatch):
    """Die Markierung fragt nie das Modell."""
    def nie(*_a, **_k):
        raise AssertionError("Modell gefragt")

    monkeypatch.setattr(lp, "frage", nie)
    assert ab.steuerjahre(_f("Lohnausweis", "2024", "20250210"), HEUTE) == [2024]
    assert JA
