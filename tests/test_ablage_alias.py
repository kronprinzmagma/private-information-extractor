"""Vereinheitlichung (Plan 03-05n, 03-SOLL 5.4 und 5.5): je Firma eine Schreibweise, je Firma und Art ein Titel.

Nur erfundene Firmen und Titel. Das Modell ist ersetzt (Attrappe `Modell` aus 05e). Reine Faelle laufen ueber
`ablage_entscheidung.vereinheitliche`, die Kette ueber `durchlauf` in tmp.
"""

# ruff: noqa: F811, F401 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import itertools
import posixpath
from collections import Counter

import ablage_benennen as ab
import ablage_entscheidung as en
import ablage_ereignisse as ae
import ablage_lernen as al
import ablage_register as ar
import lokal_benennen_kopien as lbk
import lokal_probe as lp
from tests.test_ablage_benennen_vorschlag import JA, Ort
from tests.test_ablage_durchlauf import (
    SEEBLICK,
    VERS,
    WOHNEN,
    Modell,
    ablage,
    aufbereitet,
    durchlauf,
    felder,
    nur_zahlen,
)
from tests.test_ablage_pruefen_ui import auftrag, dateien, karte, pruefung
from tests.test_lokal_aufbereiten import GEHEIM, pdf, textseite

ORTE = ("99_Archiv", "01_Steuern", "98_Unklar")
_nr = itertools.count()
_ids = itertools.count()


def neue_id() -> str:
    return f"id{next(_ids):04d}"


def beleg(absender: str, art: str = "Police", person: str = "", dokument: str | None = None) -> en.Beleg:
    return en.Beleg(dokument or f"d{next(_nr)}", absender, art, lbk.dokumentklasse(art), person)


def vh_aus(belege, nutzer_alias=(), nutzer_titel=(), ids=None) -> en.Vereinheitlichung:
    return en.vereinheitliche(belege, list(nutzer_alias), list(nutzer_titel), dict(ids or {}), neue_id)


def kanonisch(vh: en.Vereinheitlichung, absender: str) -> str:
    return vh.firma(absender)[1]


# --- Task 2: Absender -----------------------------------------------------------------------------------------------

FUENF = (f"Seeblick Versicherungen {GEHEIM} AG", f"SEEBLICK {GEHEIM.upper()}",
         f"Seeblick {GEHEIM} Versicherungsgesellschaft", f"Seeblick {GEHEIM} Generalagentur Talhausen",
         f"Seeblick-{GEHEIM}-AG")


def test_firmenkern_ohne_rechtsform_zusaetze_und_ort():
    for form in FUENF:
        assert en.firmenkern(form) == ("seeblick", "geheimname", "xylophon"), form
    assert en.firmenkern("Bergsee Holding Gruppe AG") == ("bergsee",)


def test_vereinheitliche_fuenf_schreibweisen_eine_firma():
    vh = vh_aus([beleg(f) for f in FUENF])
    ids = {vh.firma(f)[0] for f in FUENF}
    assert len(ids) == 1
    assert {kanonisch(vh, f) for f in FUENF} == {f"Seeblick {GEHEIM.replace('-', ' ')}"}
    assert all(vh.firma(f)[2] == "auto" for f in FUENF)


def test_eine_schreibweise_bleibt_wie_sie_ist():
    """Wo alle Dokumente einer Firma gleich heissen, aendert die Vereinheitlichung nichts (schon einheitlich)."""
    vh = vh_aus([beleg(SEEBLICK), beleg(SEEBLICK)])
    assert kanonisch(vh, SEEBLICK) == SEEBLICK


def test_ocr_stoerung_eine_firma():
    formen = ("Ta.lb.lick Energie AG", "Talb1ick Energie", "TaIblick-Energie", "Talblick Energie")
    vh = vh_aus([beleg(f, "Rechnung") for f in formen])
    assert len({vh.firma(f)[0] for f in formen}) == 1
    assert {kanonisch(vh, f) for f in formen} == {"Talblick Energie"}
    assert vh.zaehler["ocr_mehrdeutig"] == 0


def test_ocr_mehrdeutig_bleibt():
    """Eine gestoerte Form, die zwei bekannten Firmen gleich nahe ist, bleibt, wie sie gelesen wurde."""
    vh = vh_aus([beleg("Talblick Energie"), beleg("Talblock Energie"), beleg("Ta1bl.ck Energie")])
    assert kanonisch(vh, "Ta1bl.ck Energie") == "Ta1bl.ck Energie"
    assert vh.firma("Ta1bl.ck Energie")[0] not in {vh.firma("Talblick Energie")[0], vh.firma("Talblock Energie")[0]}
    assert vh.zaehler["ocr_mehrdeutig"] == 1


def test_aehnliche_firmen_getrennt():
    vh = vh_aus([beleg(f"Seeblick {GEHEIM}"), beleg("Seeblick Bergbahnen"), beleg("Seeblick AG")])
    assert vh.firma(f"Seeblick {GEHEIM}")[0] != vh.firma("Seeblick Bergbahnen")[0]
    assert vh.firma("Seeblick AG")[0] not in {vh.firma(f"Seeblick {GEHEIM}")[0], vh.firma("Seeblick Bergbahnen")[0]}
    assert vh.zaehler["mehrdeutig"] == 1


def test_wortanfang_genau_einer_firma_gehoert_dazu():
    vh = vh_aus([beleg(f"Seeblick {GEHEIM} AG"), beleg("Seeblick AG")])
    assert vh.firma("Seeblick AG")[0] == vh.firma(f"Seeblick {GEHEIM} AG")[0]
    assert kanonisch(vh, f"Seeblick {GEHEIM} AG") == "Seeblick"


# --- Task 2: Nutzer-Korrekturen (Lernen aus pruefen-ui-Ereignissen) --------------------------------------------------

def _e(art: str, **daten) -> dict:
    return {"id": f"e{next(_nr)}", "art": art, "ns": next(_nr), "daten": daten}


def _dok(kennung: str, pfad: str, neu: str | None, felder_: dict) -> list[dict]:
    liste = [_e("exemplar_neu", exemplar=kennung, sha256=f"{next(_nr):064d}", pfad=pfad, groesse=1),
             _e("felder", dokument=kennung, felder=felder_)]
    if neu:
        liste.append(_e("exemplar_ort", exemplar=kennung, alt=pfad, neu=neu, wie="pruefen", eindeutig=True,
                        quelle=ae.PRUEF_UI))
    return liste


def _f(absender: str, art: str = "Police", datum: str = "20240131") -> dict:
    return {"absender": absender, "was_ist_es": art, "titel": "", "gruppe": "korrespondenz", "datum": datum,
            "person": "", "zeitraum": ""}


def _als_ereignisse(neu: list[tuple[str, dict]]) -> list[dict]:
    return [_e(art, **daten) for art, daten in neu]


def _gelernt(liste: list[dict]) -> tuple[list[dict], Counter]:
    neu, zahlen = al.tabellen_aus_korrekturen(liste, ORTE)
    return liste + _als_ereignisse(neu), zahlen


def _nutzer_bestand() -> list[dict]:
    lang = f"Seeblick Versicherungen {GEHEIM} AG"
    g = GEHEIM
    return [
        # Der Nutzer aendert den Absender aktiv auf «Seeblick»
        *_dok("a1", f"{VERS}/Seeblick-Versicherungen-{g}-AG/Seeblick-Versicherungen-{g}-AG-Police-20240131.pdf",
              f"{VERS}/Seeblick/Seeblick-Police-20240131.pdf", _f(lang)),
        # Der Nutzer laesst den Absender, wie er war (nur Datum anders): keine Bestaetigung der Schreibweise
        *_dok("a2", f"{VERS}/Seeblick-{g}/Seeblick-{g}-Police-20240229.pdf",
              f"{VERS}/Seeblick-{g}/Seeblick-{g}-Police-20240228.pdf", _f(f"Seeblick {g}", datum="20240229")),
        # unkorrigiert, dritte Schreibweise
        *_dok("a3", f"{VERS}/scan_0003.pdf", None, _f(f"SEEBLICK {g.upper()} AG")),
    ]


def test_nutzer_form_gewinnt():
    liste, zahlen = _gelernt(_nutzer_bestand())
    sicht = ae.Sicht(liste)
    nutzer = [e["daten"] for e in liste if e["art"] == "alias"]
    assert [(d["wie"], d["kanonisch"], d["quelle"]) for d in nutzer] == [("nutzer", "Seeblick", "a1")]
    assert zahlen["alias"] == 1
    vh = ab.vereinheitlichung(sicht, ab.eingaben_aus_sicht(sicht, ORTE, [VERS]).values())[0]
    lang, kurz, gross = (f"Seeblick Versicherungen {GEHEIM} AG", f"Seeblick {GEHEIM}", f"SEEBLICK {GEHEIM.upper()} AG")
    assert {kanonisch(vh, a) for a in (lang, kurz, gross)} == {"Seeblick"}
    assert {vh.firma(a)[2] for a in (lang, kurz, gross)} == {"nutzer"}
    assert vh.firma(gross)[0] == nutzer[0]["absender_id"]


def test_unveraendert_ist_keine_bestaetigung():
    liste, _ = _gelernt(_nutzer_bestand())
    quellen = {e["daten"]["quelle"] for e in liste if e["art"] in ("alias", "art_alias")}
    assert "a2" not in quellen


def test_alias_widerspruch_gezaehlt():
    g = GEHEIM
    lang = f"Seeblick Versicherungen {g} AG"
    liste = [
        *_dok("a1", f"{VERS}/X/Seeblick-Versicherungen-{g}-AG-Police-20240131.pdf",
              f"{VERS}/Seeblick/Seeblick-Police-20240131.pdf", _f(lang)),
        *_dok("a2", f"{VERS}/X/Seeblick-Versicherungen-{g}-AG-Police-20240229.pdf",
              f"{VERS}/Seeblick-Vers/Seeblick-Vers-Police-20240229.pdf", _f(lang, datum="20240229")),
    ]
    liste, zahlen = _gelernt(liste)
    assert zahlen["alias_widerspruch"] == 1
    assert not [e for e in liste if e["art"] == "alias" and e["daten"]["aktiv"]]
    sicht = ae.Sicht(liste)
    vh = ab.vereinheitlichung(sicht, ab.eingaben_aus_sicht(sicht, ORTE, [VERS]).values())[0]
    assert vh.firma(lang)[2] == "auto"


def test_alias_aufheben():
    sicht = ae.Sicht([_e("alias", schreibweise="seeblick", anzeige="Seeblick", kanonisch="Seeblick See",
                         absender_id="x1", wie="nutzer", aktiv=True, quelle="a1")])
    assert sicht.absender("seeblick") == ("x1", "Seeblick See")
    sicht.wende_an(_e("alias", schreibweise="seeblick", anzeige="Seeblick", kanonisch="Seeblick See",
                      absender_id="x1", wie="nutzer", aktiv=False, quelle="a1"))
    assert sicht.absender("seeblick") is None


def test_alias_rueckwirkend_idempotent():
    liste, _ = _gelernt(_nutzer_bestand())
    neu, zahlen = al.tabellen_aus_korrekturen(liste, ORTE)
    assert neu == [] and zahlen["alias"] == 0


# --- Task 3: Titel je Firma und Art ---------------------------------------------------------------------------------

def test_praemienrechnung_jedes_jahr_gleich():
    a = f"Seeblick {GEHEIM}"
    vh = vh_aus([beleg(a, "Prämienrechnung 2023"), beleg(a, "Prämienrechnung"), beleg(a, "Jahresrechnung Hausrat")])
    titel = {vh.titel_fuer(a, art, lbk.dokumentklasse(art)) for art in
             ("Prämienrechnung 2023", "Prämienrechnung", "Jahresrechnung Hausrat")}
    assert titel == {"Prämienrechnung"}
    name = lbk.zusammensetzen(_f(a, "Jahresrechnung Hausrat", "20240110"), titel="Prämienrechnung")
    assert name == f"Seeblick-{GEHEIM}-Praemienrechnung-20240110.pdf"


def test_nutzer_titel_gewinnt():
    a = f"Seeblick {GEHEIM}"
    nutzer = [{"schreibweise": lbk.sender_key(a), "art_schluessel": en.art_schluessel("Prämienrechnung 2023"),
             "klasse": "rechnung", "titel": "Praemie", "quelle": "d1"}]
    vh = vh_aus([beleg(a, "Prämienrechnung 2023", dokument="d1"), beleg(a, "Prämienrechnung"),
                 beleg(a, "Jahresrechnung Hausrat")], nutzer_titel=nutzer)
    for art in ("Prämienrechnung 2023", "Prämienrechnung", "Jahresrechnung Hausrat"):
        assert vh.titel_fuer(a, art, "rechnung") == "Praemie", art


def test_mahnrechnung_bekommt_titel_nicht():
    a = f"Seeblick {GEHEIM}"
    vh = vh_aus([beleg(a, "Prämienrechnung"), beleg(a, "Prämienrechnung 2024"), beleg(a, "Mahnrechnung"),
                 beleg(a, "Police")])
    assert vh.titel_fuer(a, "Prämienrechnung 2024", "rechnung") == "Prämienrechnung"
    assert vh.titel_fuer(a, "Mahnrechnung", lbk.dokumentklasse("Mahnrechnung")) is None
    assert vh.titel_fuer(a, "Police", "police") is None


def test_zwei_briefe_behalten_ihren_betreff():
    """Einzelstuecke (03-05n, offener Punkt): kein Titel je Firma und Klasse, der Betreff bleibt im Namen."""
    a = f"Seeblick {GEHEIM}"
    for art in ("Brief", "Vertrag", "Police", "Offerte"):
        vh = vh_aus([beleg(a, art), beleg(a, art), beleg(a, art)])
        assert vh.titel_fuer(a, art, lbk.dokumentklasse(art)) is None, art
    eins = {**_f("Seeblick See", "Brief", "20240110"), "titel": "Neue Tarife"}
    zwei = {**_f("Seeblick AG", "Brief", "20240210"), "titel": "Adresswechsel"}
    vh = vh_aus([beleg("Seeblick See", "Brief"), beleg("Seeblick AG", "Brief"), beleg("Seeblick AG", "Brief")])
    namen = [ab.name_nach_tabellen(f, vh) or lbk.zusammensetzen(f) for f in (eins, zwei)]
    assert "Neue-Tarife" in namen[0] and "Adresswechsel" in namen[1]


def test_praemienrechnungen_mit_anderem_betreff_heissen_gleich():
    a = f"Seeblick {GEHEIM}"
    vh = vh_aus([beleg(a, "Prämienrechnung"), beleg(a, "Prämienrechnung")])
    namen = {ab.name_nach_tabellen({**_f(a, "Prämienrechnung", "20240110"), "titel": t}, vh)
             for t in ("Hausrat Neue Police", "Ihre Jahrespraemie")}
    assert namen == {f"Seeblick-{GEHEIM}-Praemienrechnung-20240110.pdf"}


def test_nutzer_titel_beim_einzelstueck_nur_am_eigenen_dokument():
    """Entscheid der Hauptsitzung 2026-11-29: benennt der Nutzer einen Brief um, behaelt der zweite Brief derselben Firma
    seinen Betreff; der Name des eigenen Dokuments ist des Nutzers bestaetigter Name."""
    a = f"Seeblick {GEHEIM}"
    nutzer = [{"schreibweise": lbk.sender_key(a), "art_schluessel": en.art_schluessel("Brief"), "klasse": "brief",
             "titel": "Neue-Tarife", "quelle": "d1"}]
    vh = vh_aus([beleg(a, "Brief", dokument="d1"), beleg(a, "Brief")], nutzer_titel=nutzer)
    assert vh.titel_fuer(a, "Brief", "brief") is None
    zwei = {**_f(a, "Brief", "20240210"), "titel": "Adresswechsel"}
    name = ab.name_nach_tabellen(zwei, vh) or lbk.zusammensetzen(zwei)
    assert "Adresswechsel" in name and "Neue-Tarife" not in name


def test_wiederkehrende_klassen():
    assert set(lbk.ABWEICHEND.values()) <= en.WIEDERKEHREND
    for art in ("Rechnung", "Prämienrechnung", "Leistungsabrechnung", "Kontoauszug", "Bescheinigung", "Mahnung",
                "Zahlungserinnerung", "Gutschrift", "Stornorechnung", "Proformarechnung", "Korrekturrechnung"):
        assert lbk.dokumentklasse(art) in en.WIEDERKEHREND, art
    for art in ("Brief", "Vertrag", "Police", "Offerte", "Angebot", "Kündigung", "Verfügung", "Information",
                "Bestätigung", "Auftragsbestätigung", "Ausweis", "Zeugnis"):
        assert lbk.dokumentklasse(art) not in en.WIEDERKEHREND, art


def test_einheitlich_zaehlt_titel_nur_bei_wiederkehrenden():
    z = en.einheitlich([("x", "brief", "S", "a"), ("x", "brief", "S", "b"),
                        ("x", "rechnung", "S", "a"), ("x", "rechnung", "S", "b")])
    assert (z["firma_art"], z["mit_mehreren_titeln"]) == (1, 1)


def test_titel_mehrdeutig():
    a = f"Seeblick {GEHEIM}"
    s = lbk.sender_key(a)
    nutzer = [{"schreibweise": s, "art_schluessel": en.art_schluessel("Prämienrechnung"), "klasse": "rechnung",
             "titel": "Praemienrechnung", "quelle": "d1"},
            {"schreibweise": s, "art_schluessel": en.art_schluessel("Schadenrechnung"), "klasse": "rechnung",
             "titel": "Schadenrechnung", "quelle": "d2"}]
    vh = vh_aus([beleg(a, "Prämienrechnung", dokument="d1"), beleg(a, "Schadenrechnung", dokument="d2"),
                 beleg(a, "Jahresrechnung"), beleg(a, "Jahresrechnung")], nutzer_titel=nutzer)
    assert vh.zaehler["titel_mehrdeutig"] == 1
    assert vh.titel_fuer(a, "Prämienrechnung", "rechnung") == "Praemienrechnung"
    assert vh.titel_fuer(a, "Schadenrechnung", "rechnung") == "Schadenrechnung"
    assert vh.titel_fuer(a, "Jahresrechnung", "rechnung") == "Jahresrechnung"        # automatisch


def test_titel_behaelt_person_und_zeitraum():
    f = {**_f("Seeblick", "Leistungsabrechnung", ""), "titel": "Anna Juli 2024", "person": "Anna Muster",
         "zeitraum": "2024-07"}
    assert lbk.zusammensetzen(f, titel="Abrechnung") == "Seeblick-Abrechnung-Anna-Juli-2024.pdf"
    ohne = {**_f("Seeblick", "Prämienrechnung 2023", "20230115"), "titel": "Hausrat 2023"}
    assert lbk.zusammensetzen(ohne, absender="Seeblick See", titel="Prämienrechnung") \
        == "Seeblick-See-Praemienrechnung-20230115.pdf"
    assert lbk.zusammensetzen(ohne) == lp.baue_name(ohne)                             # ohne Tabelle wie bisher


# --- Kette: Durchlauf ------------------------------------------------------------------------------------------------

class Attrappe(Modell):
    """Wie `Modell`; das Merkwort steht nur im Text, nicht in den Feldern: der zweite Blick sagt immer «ja», die
    Ordnerwahl richtet sich nach dem Absender im Auftrag."""

    def __call__(self, prompt, bilder, schema):
        if schema is lp.PRUEF_SCHEMA:
            self.felder += 1
            return dict(JA)
        if schema is lp.SCHEMA:
            return super().__call__(prompt, bilder, schema)
        self.ordner += 1
        a = next((a for a in self.antworten.values() if f"Absender: {a['felder']['absender']};" in prompt), None)
        return {"ordner": a["ordner"]} if a and a.get("ordner") else None


def _scans(o: Ort, firmen: list[tuple[str, str, str | None]], start: int = 1) -> dict[str, dict]:
    """Je (Absender, Art, Ordnerwahl) ein erfundener Scan unter VERS mit Merkwort; Rueckgabe: Antworten."""
    antworten: dict[str, dict] = {}
    for nr, (absender, art, ordner) in enumerate(firmen, start):
        wort = f"Merkwort{nr:02d}X"
        rel = f"{VERS}/scan_{nr:04d}.pdf"
        pdf(o.wurzel / rel, textseite([wort, "Brief", "erfunden"]))
        aufbereitet(o, rel, wort)
        antworten[wort] = {"felder": felder(absender, art, f"2024-01-{nr:02d}", art), "pruefung": JA,
                           "ordner": ordner}
    return antworten


def _pfade(o: Ort) -> list[str]:
    return sorted(p.relative_to(o.wurzel).as_posix() for p in o.wurzel.rglob("*.pdf"))


def test_tracer_firma_automatisch_einheitlich(ablage, monkeypatch, capsys):
    modell = Attrappe(_scans(ablage, [(f, "Police", None) for f in FUENF]))
    monkeypatch.setattr(lp, "frage", modell)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    aus = capsys.readouterr().out
    assert _pfade(ablage) == [f"{VERS}/Seeblick-{GEHEIM}/Seeblick-{GEHEIM}-Police-202401{nr:02d}.pdf"
                              for nr in range(1, 6)]
    assert modell.ordner == 0                                    # Regel, keine Ordnerwahl
    alias = [e["daten"] for e in ablage.ereignisse("alias")]
    assert {d["wie"] for d in alias} == {"auto"} and len({d["absender_id"] for d in alias}) == 1
    assert len(alias) == len({lbk.sender_key(f) for f in FUENF})
    assert "Einheitlich: firmen=1 mit_mehreren_schreibweisen=0 davon_nur_bestaetigt=0 davon_ordner_verschieden=0 " \
           "firma_art=0 mit_mehreren_titeln=0 davon_titel_nur_bestaetigt=0" in aus
    assert "Durchlauf: gesamt=5 fertig=5" in aus
    nur_zahlen(aus)
    # Register: Wiederaufbau ergibt dieselbe Tabelle
    conn = ar.oeffne(ar.neu_aufbauen(ablage.bereich))
    try:
        zeilen = ar.ereignisse(conn, ("alias",))
    finally:
        conn.close()
    assert sorted(z["daten"]["schreibweise"] for z in zeilen) == sorted(d["schreibweise"] for d in alias)
    # zweiter Durchlauf: nichts Neues, kein Modell
    vorher, felder_ = _pfade(ablage), modell.felder
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert _pfade(ablage) == vorher and modell.felder == felder_ and len(ablage.ereignisse("alias")) == len(alias)


# --- Task 4: ohne Modell, nur Betroffene; keine Korrektur geht verloren ----------------------------------------------

TALWIND = f"Talwind {GEHEIM} AG"


def _zwei_firmen(o: Ort, monkeypatch, capsys, art: str = "Police") -> tuple[Attrappe, dict[str, str]]:
    modell = Attrappe(_scans(o, [(SEEBLICK, art, None), (SEEBLICK, art, None), (TALWIND, art, VERS)]))
    monkeypatch.setattr(lp, "frage", modell)
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 0
    capsys.readouterr()
    sicht = ae.Sicht(ae.lies(o.bereich)[0])
    docs = {}
    for p in _pfade(o):
        x = sicht.an(p)
        docs[posixpath.basename(p)] = sicht.dokument(x["exemplar"])
    return modell, docs


def _kette(o: Ort, dokument: str) -> str:
    return ae.Sicht(ae.lies(o.bereich)[0]).kette(dokument)["entscheidung"]["ergebnis"]


def test_neuer_alias_ohne_modell_nur_betroffene(ablage, monkeypatch, capsys):
    modell, docs = _zwei_firmen(ablage, monkeypatch, capsys)
    s1 = f"Seeblick-{GEHEIM}-AG-Police-20240101.pdf"
    s2 = f"Seeblick-{GEHEIM}-AG-Police-20240102.pdf"
    t3 = f"Talwind-{GEHEIM}-AG-Police-20240103.pdf"
    assert set(docs) == {s1, s2, t3}
    p = pruefung(ablage)
    p.uebernehmen(auftrag(karte(p, docs[s1]), name="Seeblick-Police-20240101.pdf", absender="Seeblick"))
    zaehler = (modell.felder, modell.ordner)
    capsys.readouterr()
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert (modell.felder, modell.ordner) == zaehler
    assert _pfade(ablage) == sorted([f"{VERS}/Seeblick/Seeblick-Police-20240101.pdf",
                                     f"{VERS}/Seeblick/Seeblick-Police-20240102.pdf",
                                     f"{VERS}/Talwind-{GEHEIM}-AG/{t3}"])
    assert _kette(ablage, docs[t3]) == "nicht_noetig"
    assert _kette(ablage, docs[s2]) == "erledigt"


def test_neuer_titel_ohne_modell_nur_betroffene(ablage, monkeypatch, capsys):
    modell, docs = _zwei_firmen(ablage, monkeypatch, capsys, "Rechnung")
    s1 = f"Seeblick-{GEHEIM}-AG-Rechnung-20240101.pdf"
    t3 = f"Talwind-{GEHEIM}-AG-Rechnung-20240103.pdf"
    p = pruefung(ablage)
    p.uebernehmen(auftrag(karte(p, docs[s1]), name=f"Seeblick-{GEHEIM}-AG-Versicherungsrechnung-20240101.pdf"))
    zaehler = (modell.felder, modell.ordner)
    capsys.readouterr()
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert (modell.felder, modell.ordner) == zaehler
    assert f"{VERS}/Seeblick-{GEHEIM}-AG/Seeblick-{GEHEIM}-AG-Versicherungsrechnung-20240102.pdf" in _pfade(ablage)
    assert _kette(ablage, docs[t3]) == "nicht_noetig"


def test_umbenanntes_einzelstueck_laesst_die_anderen(ablage, monkeypatch, capsys):
    modell, docs = _zwei_firmen(ablage, monkeypatch, capsys)
    s1 = f"Seeblick-{GEHEIM}-AG-Police-20240101.pdf"
    eigen = f"{VERS}/Seeblick-{GEHEIM}-AG/Seeblick-{GEHEIM}-AG-Versicherungspolice-20240101.pdf"
    p = pruefung(ablage)
    p.uebernehmen(auftrag(karte(p, docs[s1]), name=posixpath.basename(eigen)))
    vorher, zaehler = _pfade(ablage), (modell.felder, modell.ordner)
    assert eigen in vorher
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert (modell.felder, modell.ordner) == zaehler
    assert _pfade(ablage) == vorher


def test_neue_logik_entscheidet_neu_ohne_modell(ablage, monkeypatch, capsys):
    modell, docs = _zwei_firmen(ablage, monkeypatch, capsys)
    vorher, zaehler = _pfade(ablage), (modell.felder, modell.ordner)
    monkeypatch.setattr(en, "LOGIK_ORT", en.LOGIK_ORT + 1)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert (modell.felder, modell.ordner) == zaehler                  # auch die Ordnerwahl wird wiederverwendet
    assert _pfade(ablage) == vorher
    assert {_kette(ablage, d) for d in docs.values()} == {"erledigt"}


def test_eine_korrektur_ohne_gegenstimme_wird_regel():
    def eingabe(dok: str, ordner: str | None, korrigiert: bool, kandidat: bool = False) -> en.Eingabe:
        return en.Eingabe(dok, f"x/{dok}.pdf", f"{dok}.pdf", "sicher", {"absender": "Seeblick", "datum": "20240101"},
                          bestaetigt={"themenordner": ordner} if ordner else {},
                          schluessel=("seeblick", "police"), korrigiert=frozenset({"themenordner"} if korrigiert
                                                                                  else set()),
                          kandidat=kandidat)
    frage = []

    def modellwahl(e, _i):
        frage.append(e.dokument)
        return None

    alle = [eingabe("a", WOHNEN, True), eingabe("b", None, False, True)]
    r = en.regeln_aus(alle, [])
    ent = en.entscheide_alle(alle, r, modellwahl, ORTE, {}, __import__("datetime").date(2026, 11, 29))
    assert ent["b"].themenordner == WOHNEN and ent["b"].grund_ort == "korrektur" and frage == []
    alle = [eingabe("a", WOHNEN, True), eingabe("c", VERS, True), eingabe("b", None, False, True)]
    ent = en.entscheide_alle(alle, en.regeln_aus(alle, []), modellwahl, ORTE, {},
                             __import__("datetime").date(2026, 11, 29))
    assert ent["b"].nacharbeit == "widerspruch"


def test_38_korrekturen_bleiben(ablage, monkeypatch, capsys):
    """Viele erfundene Dokumente, alle in der Pruefoberflaeche korrigiert; lernen, zwei Durchlaeufe mit neuer
    Logik und Wiederaufbau: kein Pfad aendert sich, kein Modell wird gefragt."""
    firmen = [(SEEBLICK if nr % 3 else TALWIND, "Police" if nr % 2 else "Prämienrechnung", VERS)
              for nr in range(1, 39)]
    modell = Attrappe(_scans(ablage, firmen))
    monkeypatch.setattr(lp, "frage", modell)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    p = pruefung(ablage)
    korrigiert = 0
    for nr, k in enumerate(sorted(p.stand()["karten"], key=lambda k: k["pfad"]), 1):
        jahr = "2023" if nr % 2 else ""
        p.uebernehmen(auftrag(k, name=f"Von-Nutzer-{nr:02d}-Brief-202401{nr % 28 + 1:02d}.pdf",
                              absender=f"Nutzer Firma {nr % 4}", themenordner=WOHNEN if nr % 5 == 0 else VERS,
                              jahr=jahr))
        korrigiert += 1
    assert korrigiert == 38
    vorher = dateien(ablage)
    zaehler = (modell.felder, modell.ordner)
    monkeypatch.setattr(en, "LOGIK_ORT", en.LOGIK_ORT + 1)
    for _ in range(2):
        assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    ar.neu_aufbauen(ablage.bereich)
    assert dateien(ablage) == vorher
    assert (modell.felder, modell.ordner) == zaehler
    sicht = ae.Sicht(ae.lies(ablage.bereich)[0])
    bestaetigt = [d for d in sicht.dokumente() if sicht.bestaetigungen(d).get("name")]
    assert len(bestaetigt) == 38


# --- Task 6: Einheitlichkeit im ganzen Umfang -------------------------------------------------------------------------

def _gemischt(o: Ort, monkeypatch) -> Attrappe:
    g = GEHEIM
    firmen = [(f"Seeblick Versicherungen {g} AG", "Prämienrechnung 2023", None),
              (f"SEEBLICK {g.upper()}", "Prämienrechnung", None),
              (f"Seeblick-{g}-AG", "Jahresrechnung Hausrat", None),
              (f"Seeblick {g} Generalagentur Talhausen", "Police", None),
              (f"Talwind {g} AG", "Rechnung", VERS),
              (f"Talwind {g}", "Monatsrechnung Januar", VERS),
              (f"Talw1nd {g}", "Rechnung", VERS),
              (f"Bergsicht {g} AG", "Police", VERS),
              (f"Bergsicht {g} AG", "Police", VERS)]
    modell = Attrappe(_scans(o, firmen))
    monkeypatch.setattr(lp, "frage", modell)
    return modell


def test_referenz_einheitlich_nach_einem_lauf(ablage, monkeypatch, capsys):
    _gemischt(ablage, monkeypatch)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    pfade = _pfade(ablage)
    assert len(pfade) == 9 and all(p.startswith(f"{VERS}/") for p in pfade)
    ordner = Counter(p.split("/")[1] for p in pfade)
    assert ordner == Counter({f"Seeblick-{GEHEIM}": 4, f"Talwind-{GEHEIM}": 3, f"Bergsicht-{GEHEIM}-AG": 2})
    namen = [posixpath.basename(p) for p in pfade if p.split("/")[1] == f"Seeblick-{GEHEIM}"]
    assert sum("Praemienrechnung" in n for n in namen) == 3 and sum("Police" in n for n in namen) == 1
    talwind = [posixpath.basename(p) for p in pfade if p.split("/")[1] == f"Talwind-{GEHEIM}"]
    assert all(n.startswith(f"Talwind-{GEHEIM}-Rechnung-") for n in talwind), talwind


def test_zeile_einheitlich(ablage, monkeypatch, capsys):
    _gemischt(ablage, monkeypatch)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    aus = capsys.readouterr().out
    (zeile,) = [z for z in aus.splitlines() if z.startswith("Einheitlich:")]
    assert zeile == ("Einheitlich: firmen=3 mit_mehreren_schreibweisen=0 davon_nur_bestaetigt=0 "
                     "davon_ordner_verschieden=0 firma_art=2 mit_mehreren_titeln=0 davon_titel_nur_bestaetigt=0")
    nur_zahlen(aus)


def test_spaetere_umbenennung_wird_gelernt(ablage, monkeypatch, capsys):
    modell = _gemischt(ablage, monkeypatch)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    sicht = ae.Sicht(ae.lies(ablage.bereich)[0])
    (erste,) = [p for p in _pfade(ablage) if p.endswith("Police-20240104.pdf")]
    dokument = sicht.dokument(sicht.an(erste)["exemplar"])
    p = pruefung(ablage)
    p.uebernehmen(auftrag(karte(p, dokument), name="Seeblick-Police-20240104.pdf", absender="Seeblick"))
    zaehler = (modell.felder, modell.ordner)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert (modell.felder, modell.ordner) == zaehler
    seeblick = [p for p in _pfade(ablage) if "eeblick" in p]
    assert len(seeblick) == 4 and all(p.startswith(f"{VERS}/Seeblick/Seeblick-") for p in seeblick), seeblick


def test_titel_nur_mit_erkanntem_absender():
    """Ein Name ohne erkennbaren Absender-Teil («Von-mir.pdf») lehrt keinen Titel (Grenze geraten): `titel_unklar`."""
    g = GEHEIM
    liste = _dok("a1", f"{VERS}/Seeblick-{g}/Seeblick-{g}-Police-20240131.pdf", f"{VERS}/Seeblick-{g}/Von-mir.pdf",
                 _f(f"Seeblick {g}"))
    liste, zahlen = _gelernt(liste)
    assert zahlen["titel_unklar"] == 1 and zahlen["titel"] == 0
    assert not [e for e in liste if e["art"] == "art_alias"]


def test_38_korrekturen_mit_jahresordnern(ablage, monkeypatch, capsys):
    """Wie `test_38_korrekturen_bleiben`; ein altes Formular sendet ein Jahr (03-05p), das 03-05v ignoriert: seine 38
    Korrekturen bleiben, es entsteht kein Jahresordner und kein Ereignis `jahresordner`; neue Dokumente derselben Firma
    liegen ohne Jahr im Absenderordner (Entscheid 2026-11-30)."""
    firmen = [(SEEBLICK if nr % 3 else TALWIND, "Police" if nr % 2 else "Prämienrechnung", VERS)
              for nr in range(1, 39)]
    modell = Attrappe(_scans(ablage, firmen))
    monkeypatch.setattr(lp, "frage", modell)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    p = pruefung(ablage)
    for nr, k in enumerate(sorted(p.stand()["karten"], key=lambda k: k["pfad"]), 1):
        seeblick = k["felder"].get("absender") == SEEBLICK
        p.uebernehmen(auftrag(k, name=f"Von-Nutzer-{nr:02d}-Brief-202401{nr % 28 + 1:02d}.pdf",
                              absender="Nutzer Firma S" if seeblick else "Nutzer Firma T", themenordner=VERS,
                              jahr="2024" if seeblick else ""))
    vorher = dateien(ablage)
    assert not any("/2024/" in p for p in vorher)
    for _ in range(2):
        assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert dateien(ablage) == vorher                                       # die 38 bleiben, wo der Nutzer sie hinlegte
    sicht = ae.Sicht(ae.lies(ablage.bereich)[0])
    assert sicht.jahresordner() == []
    neue = _scans(ablage, [(SEEBLICK, "Police", VERS), (TALWIND, "Police", VERS)], start=39)
    for antwort in neue.values():                                          # `_scans` nimmt die Nummer als Tag
        antwort["felder"]["datum"] = "2024-02-03"
    modell.antworten.update(neue)
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    neu = [p for p in _pfade(ablage) if p not in {k for k in vorher}]
    assert len(neu) == 2, neu
    assert not any("/2024/" in p for p in neu), neu
    assert all(p in dateien(ablage) for p in vorher)


# --- Angleichung bestaetigter Namen (Freigabe 2026-12-01, schlanke Variante der Hauptsitzung) ----------------

G = GEHEIM.replace("-", " ")              # "Geheimname Xylophon"
KANON = f"Seeblick-{GEHEIM}"


def _vh_seeblick():
    belege = [beleg(f"Seeblick {G} AG", "Prämienrechnung"), beleg(f"Seeblick {G}", "Prämienrechnung"),
              beleg(f"Seeblick {G}", "Prämienrechnung")]
    vh = vh_aus(belege)
    felder = {"absender": f"Seeblick {G} AG", "was_ist_es": "Prämienrechnung", "person": "Anna Muster"}
    return vh, felder, ab.firmenformen(vh, [{"absender": b.absender} for b in belege])


def test_angleiche_absender_und_titel_zeitraum_bleibt():
    vh, felder, formen = _vh_seeblick()
    assert kanonisch(vh, felder["absender"]) == f"Seeblick {G}"
    neu, was = ab.angleiche_name(f"SEEBLICK-{GEHEIM.upper()}-Jahresrechnung-2024-20240110.pdf", felder, vh, formen)
    assert neu == f"{KANON}-Praemienrechnung-2024-20240110.pdf" and was == {"absender", "titel"}


def test_angleiche_suffix_und_person_bleiben():
    vh, felder, formen = _vh_seeblick()
    neu, was = ab.angleiche_name(f"Seeblick-{GEHEIM}-AG-Praemienrechnung-Anna-20240110-2.pdf", felder, vh, formen)
    assert neu == f"{KANON}-Praemienrechnung-Anna-20240110-2.pdf" and was == {"absender"}


def test_angleiche_nichts_zu_tun_und_unklar():
    vh, felder, formen = _vh_seeblick()
    assert ab.angleiche_name(f"{KANON}-Praemienrechnung-20240110.pdf", felder, vh, formen) == (None, frozenset())
    assert ab.angleiche_name("Meine-Ablage-Police-20240110.pdf", felder, vh, formen) == (None, frozenset({"unklar"}))


def test_angleiche_einzelstueck_und_mahnung_behalten_titel():
    vh, felder, formen = _vh_seeblick()
    for titel in ("Kuendigung", "Mahnung", "Police"):
        neu, was = ab.angleiche_name(f"SEEBLICK-{GEHEIM}-{titel}-20240110.pdf", felder, vh, formen)
        assert neu == f"{KANON}-{titel}-20240110.pdf" and was == {"absender"}, titel


def _nutzer_benennt(o: Ort, alt_ende: str, name: str) -> str:
    sicht = ae.Sicht(ae.lies(o.bereich)[0])
    (pfad,) = [p for p in _pfade(o) if p.endswith(alt_ende)]
    dokument = sicht.dokument(sicht.an(pfad)["exemplar"])
    p = pruefung(o)
    p.uebernehmen(auftrag(karte(p, dokument), name=name))
    return dokument


def test_durchlauf_gleicht_bestaetigten_namen_an(ablage, monkeypatch, capsys):
    import ablage_referenz as are
    from tests.test_ablage_durchlauf import ID_ZEILE
    modell = _gemischt(ablage, monkeypatch)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    nutzer = f"SEEBLICK-{GEHEIM.upper()}-Praemienrechnung-20240102.pdf"
    dokument = _nutzer_benennt(ablage, "Praemienrechnung-20240102.pdf", nutzer)
    ort = posixpath.dirname(next(p for p in _pfade(ablage) if p.endswith(nutzer)))
    capsys.readouterr()
    zaehler = (modell.felder, modell.ordner)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    aus = capsys.readouterr().out
    assert (modell.felder, modell.ordner) == zaehler                        # kein Modellaufruf
    assert f"{ort}/{KANON}-Praemienrechnung-20240102.pdf" in _pfade(ablage)
    assert "Angleichung: namen=1 absender=1 titel=0 unklar=0" in aus
    (zeile,) = [z for z in aus.splitlines() if z.startswith("Einheitlich:")]
    assert " mit_mehreren_schreibweisen=0 " in zeile and " mit_mehreren_titeln=0 " in zeile, zeile
    sicht = ae.Sicht(ae.lies(ablage.bereich)[0])
    assert are.zustand(dokument, sicht) == "korrigiert"
    b = sicht.bestaetigungen(dokument)["name"]
    assert b["wie"] == "angleichung" and b["korrektur"] is True
    assert b["wert"] == f"{KANON}-Praemienrechnung-20240102.pdf"
    nur_zahlen(aus)
    kennung = ID_ZEILE.search(aus).group(1)
    # zweiter Lauf: nichts mehr anzugleichen
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert "Angleichung: namen=0 absender=0 titel=0 unklar=0" in capsys.readouterr().out
    # Rueckweg des Laufs der Angleichung: Nutzer-Name und seine Bestaetigung gelten wieder
    assert ablage.main("zurueck", str(ablage.wurzel), "--lauf", kennung) == 0
    assert f"{ort}/{nutzer}" in _pfade(ablage)
    sicht = ae.Sicht(ae.lies(ablage.bereich)[0])
    assert sicht.bestaetigungen(dokument)["name"]["wert"] == nutzer and are.zustand(dokument, sicht) == "korrigiert"


def test_werkzeug_namen_ueber_mehrere_ordner_einheitlich(ablage, monkeypatch, capsys):
    """Hauptfall: nur Werkzeug-Namen, mehrere Firmen, Arten und Themenordner; die Zeile misst die echten Namen."""
    g = GEHEIM
    modell = Attrappe(_scans(ablage, [(f"Seeblick Versicherungen {g} AG", "Prämienrechnung 2023", VERS),
                                      (f"SEEBLICK {g.upper()}", "Prämienrechnung", VERS),
                                      (f"Talwind {g} AG", "Rechnung", WOHNEN),
                                      (f"Talw1nd {g}", "Monatsrechnung Januar", WOHNEN),
                                      (f"Bergsicht {g}", "Police", VERS),
                                      (f"Bergsicht {g} AG", "Kündigung", VERS)]))
    monkeypatch.setattr(lp, "frage", modell)
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    aus = capsys.readouterr().out
    assert {p.split("/")[0] for p in _pfade(ablage)} >= {VERS, WOHNEN}
    (zeile,) = [z for z in aus.splitlines() if z.startswith("Einheitlich:")]
    assert zeile == ("Einheitlich: firmen=3 mit_mehreren_schreibweisen=0 davon_nur_bestaetigt=0 "
                     "davon_ordner_verschieden=0 firma_art=2 mit_mehreren_titeln=0 davon_titel_nur_bestaetigt=0"), zeile
