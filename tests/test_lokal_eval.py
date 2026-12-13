"""Echte Eval (Phase 02, Plan 02-03): Teilung, Stufen, Bericht, Versiegelung. Offline, nur erfundene Ordner."""

import hashlib
import json
import stat
from pathlib import Path

import pytest

import lokal_eval as le

ORTE = le.lade_orte()


def _stufe(vorschlag, soll):
    return le.absender_stufe(vorschlag, soll, orte=ORTE)


# --- Stufen: Absender -----------------------------------------------------------------------------

@pytest.mark.parametrize(("vorschlag", "soll", "erwartet"), [
    ("Talblick Energie", "Talblick-Energie", "gleich"),
    ("Talblick Energie AG", "Talblick-Energie", "gleich"),            # Rechtsform zaehlt nicht
    ("Müller Käserei", "Mueller-Kaeserei", "gleich"),                 # Faltung
    ("Energie Talblick", "Talblick-Energie", "schreibweise"),         # Umstellung
    ("Talblick", "Talblick-Energie-AG", "schreibweise"),              # gemeinsames, kennzeichnendes Wort
    ("Birkenhof Kaeserei", "Birkenhoff-Kaeserei", "schreibweise"),    # Aehnlichkeit
    ("SBB", "Schweizerische-Bundes-Bahnen", "schreibweise"),          # Kuerzel
    ("Bank Aarau", "Versicherung-Aarau", "anders"),                   # nur Ort gemeinsam
    ("Alpen Versicherung", "Sonnen-Versicherung", "anders"),         # nur Gattung gemeinsam
    ("Alpenbank", "Seeversicherung", "anders"),
    ("Kantonalbank Aarau", "Kantonalbank-Thurgau", "anders"),
    ("", "Talblick-Energie", "leer"),
    ("Talblick", "", "kein_soll"),
])
def test_absender_stufe(vorschlag, soll, erwartet):
    assert _stufe(vorschlag, soll) == erwartet


def test_bank_im_soll_trifft_nicht_regionalbank_als_gemeinsames_wort():
    assert _stufe("Bank", "Regionalbank") == "anders"


def test_absender_stufe_ueber_alias():
    aliase = {"krankenkassesana": "Sana-Kasse", "sk": "Sana-Kasse", "sanakasse": "Sana-Kasse"}
    assert le.absender_stufe("Krankenkasse Sana", "SK", orte=ORTE, aliase=aliase) == "schreibweise"
    assert le.absender_stufe("Krankenkasse Sana", "Berner-Kasse", orte=ORTE, aliase=aliase) == "anders"


# --- Stufen: Monat, Inhalt, Ordner -------------------------------------------------------------

@pytest.mark.parametrize(("vorschlag", "soll", "erwartet"), [
    ("20250312", "20250312", "gleich"),
    ("20250315", "20250312", "gleich"),    # Monat genuegt
    ("202503", "20250312", "gleich"),
    ("20250412", "20250312", "anders"),
    ("2025", "20250312", "leer"),          # Jahr allein: leer
    ("2024", "20250312", "anders"),        # falsches Jahr: anders
    ("", "20250312", "leer"),
    ("20250312", "", "kein_soll"),
])
def test_monat_stufe(vorschlag, soll, erwartet):
    assert le.monat_stufe(vorschlag, soll) == erwartet


@pytest.mark.parametrize(("vorschlag", "soll", "erwartet"), [
    ("Rechnung", "Rechnung", "gleich"),
    ("Rechnung", "Stromrechnung", "grob"),      # gleicher Kopf eines Kompositums
    ("Mahnung Rechnung", "Rechnung", "grob"),   # gemeinsames Wort
    ("Kuendigung", "Rechnung", "anders"),
    ("", "Rechnung", "leer"),
    ("Rechnung", "", "kein_soll"),
])
def test_inhalt_stufe(vorschlag, soll, erwartet):
    assert le.inhalt_stufe(vorschlag, soll) == erwartet


@pytest.mark.parametrize(("vorschlag", "soll", "erwartet"), [
    ("04_Versicherungen", "04_Versicherungen", "gleich"),
    ("05_Wohnen", "04_Versicherungen", "anders"),
    ("unsicher", "04_Versicherungen", "leer"),
    ("", "04_Versicherungen", "leer"),
    ("04_Versicherungen", "", "kein_soll"),
])
def test_ordner_stufe(vorschlag, soll, erwartet):
    assert le.ordner_stufe(vorschlag, soll) == erwartet


def test_stufe_alle_vier():
    soll = le.soll_aus_datei("04_Versicherungen", "Talblick-Versicherung-Police-20250312.pdf")
    assert soll == le.Soll("Talblick Versicherung", "Police", "20250312", "04_Versicherungen")
    teile = {"absender": "Talblick", "art": "Police", "datum": "202503"}
    assert le.stufe(teile, "04_Versicherungen", soll, orte=ORTE) == {
        "absender": "schreibweise", "inhalt": "gleich", "monat": "gleich", "ordner": "gleich"}


def test_soll_aus_datei():
    assert le.soll_aus_datei("01_A", "Alpenbank-Kontoauszug-20240131-2.pdf") == le.Soll(
        "Alpenbank", "Kontoauszug", "20240131", "01_A")
    # Kein bekanntes Art-Wort: der letzte Namensteil gilt als Inhalt
    assert le.soll_aus_datei("01_A", "Seehof-Jahreskarte-20240131.pdf").absender == "Seehof"
    # Name nach Konvention nicht lesbar: nur Ordner (und ein Datum, wenn eines am Ende steht)
    assert le.soll_aus_datei("01_A", "irgendein-name.pdf") == le.Soll(ordner="01_A")


def test_ortsliste_ist_oeffentlich_und_gefaltet():
    assert {"aarau", "zurich", "bern", "winterthur"} <= ORTE
    assert le.lade_orte(ORTE and le.EVALS / "gibt-es-nicht.txt") == frozenset()


# --- Ja/nein je Zeile ----------------------------------------------------------------------------

BRIEF = "\n".join([
    "Talblick Energie AG", "Frau Beispiel", "Musterdorf, 12. März 2025", "RECHNUNG",
    "Wir danken Ihnen fuer Ihren Auftrag.", "Total CHF 20.00"])


def test_im_text_ist_tolerant_gegen_lesefehler():
    assert le.im_text("Talblick-Energie", BRIEF)
    assert le.im_text("Talbllck Energie", BRIEF)            # OCR: i -> l (ab 6 Buchstaben ähnlich genug)
    assert le.im_text("Talb", "Talblick") is False          # kurzes Wort: genau
    assert not le.im_text("Bergfried Genossenschaft", BRIEF)
    assert not le.im_text("", BRIEF)


def test_datum_im_text():
    assert le.datum_im_text("20250312", BRIEF)
    assert le.datum_im_text("20250330", BRIEF)              # Monat und Jahr genuegen
    assert not le.datum_im_text("20240312", BRIEF)
    assert not le.datum_im_text("", BRIEF)


def test_zeilen_flags_ohne_text_in_der_antwort():
    import lokal_benennen as lb

    vorschlag = lb.benenne_text(BRIEF)
    soll = le.Soll("Talblick-Energie", "Rechnung", "20250312", "05_Wohnen-Haushalt-Energie")
    flags = le.zeilen_flags(soll, vorschlag, BRIEF)
    assert flags["soll_absender_im_text"] == "ja" and flags["soll_datum_im_text"] == "ja"
    assert flags["absender_vorschlag"] == "kopf" and flags["datum_vorschlag_im_text"] == "ja"
    assert flags["datum_rolle"] == vorschlag.gewaehlt["datum"].rolle
    assert set(flags.values()) <= {"ja", "nein", "kopf", "text", "leer", "", flags["datum_rolle"]}
    assert flags["datum_nur_jahr"] == ""
    fremd = le.zeilen_flags(le.Soll("Bergfried", "Brief", "20200101", ""), None, BRIEF)
    assert fremd["soll_absender_im_text"] == "nein" and fremd["soll_datum_im_text"] == "nein"
    assert fremd["absender_vorschlag"] == "leer" and fremd["datum_vorschlag_im_text"] == "leer"


# --- Teilung ---------------------------------------------------------------------------------------

def _kopie(tmp_path, namen, *, gleiche_bytes=()):
    """Erfundene Kopie: done/<Ordner>/<Name>; Inhalt je Datei verschieden, ausser bei gleiche_bytes."""
    kopie = tmp_path / "kopie"
    for ordner, name in namen:
        ziel = kopie / "done" / ordner / name
        ziel.parent.mkdir(parents=True, exist_ok=True)
        inhalt = b"%PDF-gleich" if name in gleiche_bytes else f"%PDF-{ordner}-{name}".encode()
        ziel.write_bytes(inhalt)
    return kopie


def _teilen(kopie, **kw):
    return le.teile(kopie, orte=ORTE, lesbar=lambda p: None, **kw)


def _viele(n_absender=24, je=4):
    namen = []
    for i in range(n_absender):
        ordner = f"0{1 + i % 4}_Ordner"
        wort = f"Firma{chr(97 + i // 26)}{chr(97 + i % 26)}x{i}"
        for k in range(je):
            namen.append((ordner, f"{wort}-Rechnung-2024{1 + k:02d}15.pdf"))
    return namen


def test_teilung_ist_wiederholbar_und_nie_ein_absender_in_beiden_haelften(tmp_path):
    kopie = _kopie(tmp_path, _viele())
    erste = _teilen(kopie)
    (kopie / le.TEILUNG_DATEI).unlink()
    zweite = _teilen(kopie)
    assert erste.eintraege == zweite.eintraege and erste.pruefsumme == zweite.pruefsumme
    haelften = {h: {Path(e["pfad"]).name.split("-")[0] for e in erste.haelfte(h, stichprobe=False)}
                for h in le.HAELFTEN}
    assert haelften["entwicklung"] and haelften["pruefung"]
    assert not haelften["entwicklung"] & haelften["pruefung"]
    zahl = erste.anzahl()
    assert zahl["benannt"] == 96 and abs(zahl["entwicklung"] - zahl["pruefung"]) <= 4


def test_varianten_eines_absenders_liegen_in_einer_gruppe(tmp_path):
    namen = [
        ("01_A", "Talblick-Energie-Rechnung-20240115.pdf"),
        ("01_A", "Talblick-Energie-AG-Mahnung-20240215.pdf"),          # gemeinsames, kennzeichnendes Wort
        ("01_A", "Energie-Talblick-Brief-20240315.pdf"),               # Umstellung
        ("02_B", "Birkenhof-Kaeserei-Rechnung-20240115.pdf"),
        ("02_B", "Birkenhoff-Kaeserei-Brief-20240215.pdf"),            # Aehnlichkeit
        ("03_C", "Bank-Aarau-Kontoauszug-20240115.pdf"),               # nur Ort gemeinsam: eigene Gruppe
        ("03_C", "Versicherung-Aarau-Police-20240215.pdf"),
        ("03_C", "Regionalbank-Aarau-Brief-20240315.pdf"),
    ]
    teilung = _teilen(_kopie(tmp_path, namen))
    gruppe = {Path(e["pfad"]).name: e["gruppe"] for e in teilung.eintraege}
    assert len({gruppe[n] for _, n in namen[:3]}) == 1
    assert gruppe[namen[3][1]] == gruppe[namen[4][1]]
    assert len({gruppe[n] for _, n in namen[5:]}) == 3                 # Ort allein verbindet nicht
    assert len({gruppe[namen[0][1]], gruppe[namen[3][1]], gruppe[namen[5][1]]}) == 3


def test_alias_legt_varianten_in_eine_gruppe(tmp_path):
    namen = [("01_A", "SK-Rechnung-20240115.pdf"), ("01_A", "Sana-Kasse-Brief-20240215.pdf"),
             ("01_A", "Fremdfirma-Brief-20240215.pdf")]
    aliase = {"sk": "Sana-Kasse", "sanakasse": "Sana-Kasse"}
    teilung = _teilen(_kopie(tmp_path, namen), aliase=aliase)
    gruppe = {Path(e["pfad"]).name: e["gruppe"] for e in teilung.eintraege}
    assert gruppe["SK-Rechnung-20240115.pdf"] == gruppe["Sana-Kasse-Brief-20240215.pdf"]
    assert gruppe["Fremdfirma-Brief-20240215.pdf"] != gruppe["SK-Rechnung-20240115.pdf"]


def test_bytegleiche_dateien_liegen_in_einer_gruppe(tmp_path):
    namen = [("01_A", "Alpha-Rechnung-20240115.pdf"), ("02_B", "Zeta-Brief-20240215.pdf")] + _viele(10, 2)
    teilung = _teilen(_kopie(tmp_path, namen, gleiche_bytes={"Alpha-Rechnung-20240115.pdf", "Zeta-Brief-20240215.pdf"}))
    nach_name = {Path(e["pfad"]).name: e for e in teilung.eintraege}
    a, z = nach_name["Alpha-Rechnung-20240115.pdf"], nach_name["Zeta-Brief-20240215.pdf"]
    assert a["gruppe"] == z["gruppe"] and a["haelfte"] == z["haelfte"]


def test_zweiter_aufruf_gleiche_teilung_geaenderte_datei_bricht_ab(tmp_path):
    kopie = _kopie(tmp_path, _viele(8, 2))
    erste = _teilen(kopie)
    # Neue Datei in der Kopie aendert die Teilung nicht: die Datei gilt
    (kopie / "done" / "01_Ordner" / "Neu-Brief-20250101.pdf").write_bytes(b"%PDF-neu")
    assert _teilen(kopie).eintraege == erste.eintraege
    datei = kopie / le.TEILUNG_DATEI
    assert stat.S_IMODE(datei.stat().st_mode) == 0o600
    daten = json.loads(datei.read_text(encoding="utf-8"))
    erster = daten["eintraege"][0]
    erster["haelfte"] = "pruefung" if erster["haelfte"] == "entwicklung" else "entwicklung"
    datei.write_text(json.dumps(daten), encoding="utf-8")
    with pytest.raises(le.TeilungGeaendert) as fehler:
        _teilen(kopie)
    assert "Alpha" not in str(fehler.value)
    datei.write_text("kein json", encoding="utf-8")
    with pytest.raises(le.TeilungGeaendert):
        _teilen(kopie)


def test_stichprobe_90_mit_gleichen_anteilen_je_ordner(tmp_path):
    namen = []
    for i in range(80):                     # Ordner 01: 160 Dateien, 02: 80, 03: 40, 04: 40  (Summe 320)
        namen.append(("01_A", f"AlphaX{i}x-Brief-20240115.pdf"))
        namen.append(("01_A", f"AlphaY{i}y-Brief-20240215.pdf"))
    for i in range(80):
        namen.append(("02_B", f"BetaX{i}x-Brief-20240115.pdf"))
    for i in range(40):
        namen.append(("03_C", f"GammaX{i}x-Brief-20240115.pdf"))
        namen.append(("04_D", f"DeltaX{i}x-Brief-20240115.pdf"))
    teilung = _teilen(_kopie(tmp_path, namen))
    for h in le.HAELFTEN:
        probe = teilung.haelfte(h)
        assert len(probe) == 90
        je_ordner = {}
        for e in probe:
            je_ordner[e["ordner"]] = je_ordner.get(e["ordner"], 0) + 1
        ganze = {}
        for e in teilung.haelfte(h, stichprobe=False):
            ganze[e["ordner"]] = ganze.get(e["ordner"], 0) + 1
        gesamt = sum(ganze.values())
        for ordner, anzahl in ganze.items():
            assert abs(je_ordner.get(ordner, 0) - 90 * anzahl / gesamt) < 1.0 + 1e-9, (h, ordner)


def test_unlesbare_zaehlen_nicht_in_den_haelften(tmp_path):
    kopie = _kopie(tmp_path, _viele(6, 2) + [("01_A", "Kaputt-Brief-20240101.pdf")])
    teilung = le.teile(kopie, orte=ORTE, lesbar=lambda p: "kaputt" if p.name.startswith("Kaputt") else None)
    zahl = teilung.anzahl()
    assert zahl["unlesbar"] == 1 and zahl["benannt"] == 13
    assert zahl["entwicklung"] + zahl["pruefung"] + zahl["unlesbar"] == zahl["benannt"]


def test_echte_lesbarkeitspruefung_findet_kaputte_pdf(tmp_path):
    pytest.importorskip("reportlab")
    from reportlab.pdfgen import canvas

    kopie = tmp_path / "kopie"
    (kopie / "done" / "01_A").mkdir(parents=True)
    c = canvas.Canvas(str(kopie / "done" / "01_A" / "Gut-Brief-20240101.pdf"))
    c.drawString(50, 800, "Ein Brief")
    c.save()
    (kopie / "done" / "01_A" / "Kaputt-Brief-20240101.pdf").write_bytes(b"kein pdf")
    teilung = le.teile(kopie, orte=ORTE)
    assert [e["art"] for e in teilung.unlesbar] == ["kaputt"]
    assert len(teilung.eintraege) == 1


def test_teilung_ohne_namen_in_der_zahlenansicht(tmp_path):
    teilung = _teilen(_kopie(tmp_path, _viele(6, 2)))
    zahlen = json.dumps(teilung.anzahl())
    assert "Firma" not in zahlen
    assert hashlib.sha256(b"x").hexdigest() != teilung.pruefsumme


# --- Bewertung E1 bis E3, Stempel, echte Eval auf erfundenem Ordner (02-03 Task 3) -------------------------

import csv  # noqa: E402

reportlab_canvas = pytest.importorskip("reportlab.pdfgen.canvas")

FUELL = ("Wir danken Ihnen fuer Ihren Auftrag und stellen Ihnen die Lieferung der Waren in Rechnung. "
         "Der Betrag ist innert dreissig Tagen zu bezahlen.")


def _zeile(sha="a", *, soll=None, teile=None, stufen=None, flags=None, ordner=""):
    soll = soll or le.Soll("Talblick-Energie", "Rechnung", "20240315", "01_A")
    stufen = {"absender": "gleich", "inhalt": "gleich", "monat": "gleich", "ordner": "gleich", **(stufen or {})}
    return le.EvalZeile(
        pfad=f"done/01_A/{sha}.pdf", sha256=sha, soll=soll,
        teile={"absender": "Talblick Energie", "art": "Rechnung", "datum": "20240315", **(teile or {})},
        ordner=ordner, stufen=stufen, streng=dict(stufen), flags=flags or {})


def test_e1_anders_aller_wege_in_einem_topf_gleicher_vorschlag_einmal():
    anders = {"absender": "anders"}
    flags = {"soll_absender_im_text": "ja", "absender_vorschlag": "kopf"}
    z1 = _zeile("d1", teile={"absender": "Fremd Firma"}, stufen=anders, flags=flags)
    # anderer Weg, gleicher Vorschlag
    z2 = _zeile("d1", teile={"absender": "Fremd  Firma"}, stufen=anders, flags=flags)
    z3 = _zeile("d2", teile={"absender": "Andere Firma"}, stufen=anders, flags=flags)
    liste = le.bewertungsliste({"regeln": [z1, z3], "modell-x": [z2]}, {})
    assert len(liste) == 2
    # keine Spalte fuer Weg oder Modell
    assert all(set(e) == {"id", "teil", "heute", "vorschlag", "flags", "auto", "urteil"} for e in liste)
    # Reihenfolge ergibt sich aus der Kennung, nicht vom Weg
    assert [e["id"] for e in liste] == sorted(e["id"] for e in liste)


def test_e1_automatische_urteile():
    a = le.auto_urteil
    for soll_im_text in ("nein", "ja"):         # Absender nie automatisch, auch nicht «altname_falsch»
        for stelle in ("kopf", "text", "nein"):
            assert a("absender", {"soll_absender_im_text": soll_im_text, "absender_vorschlag": stelle}) == ""
    assert a("absender", {"soll_absender_im_text": "ja", "absender_vorschlag": "kopf"}) == ""   # braucht ein Urteil
    assert a("monat", {"soll_datum_im_text": "nein", "datum_vorschlag_im_text": "ja", "datum_rolle": "brief"}) \
        == "altname_falsch"
    assert a("monat", {"soll_datum_im_text": "nein", "datum_vorschlag_im_text": "ja", "datum_rolle": "periode"}) \
        == "unklar"
    assert a("monat", {"soll_datum_im_text": "ja", "datum_vorschlag_im_text": "ja"}) == "irrefuehrend"


def test_urteil_aus_datei_geht_vor_und_offen_zaehlt_als_unklar():
    flags = {"soll_absender_im_text": "ja", "absender_vorschlag": "kopf"}
    z = _zeile("d1", teile={"absender": "Fremd"}, stufen={"absender": "anders"}, flags=flags)
    kennung = le.bewertungs_id("d1", "absender", "Fremd")
    assert le.endurteil(z, "absender", {}) == "offen"
    assert le.endurteil(z, "absender", {kennung: "schreibweise"}) == "schreibweise"
    a = le.auswertung([z], {})
    assert a["irrefuehrend"] == 0 and a["unklar"] == 1 and a["punkte"] == 2
    # Monat gleich + Ordner gleich; offenes «anders» und Inhalt zaehlen nicht
    assert a["urteile"]["absender"] == {"offen": 1}


def test_rueckrechnung_je_weg_stimmt():
    flags = {"soll_absender_im_text": "ja", "absender_vorschlag": "kopf"}
    schlecht = [_zeile(f"s{i}", teile={"absender": f"Fremd{i}"}, stufen={"absender": "anders"}, flags=flags)
                for i in range(3)]
    gut = [_zeile(f"s{i}", teile={"absender": "Talblick"}, stufen={"absender": "schreibweise"}) for i in range(3)]
    urteile = {le.bewertungs_id(f"s{i}", "absender", f"Fremd{i}"): "irrefuehrend" for i in range(3)}
    liste = le.bewertungsliste({"a": schlecht, "b": gut}, urteile)
    assert len(liste) == 3 and all(e["urteil"] == "irrefuehrend" for e in liste)
    assert le.auswertung(schlecht, urteile)["irrefuehrend"] == 3
    assert le.auswertung(gut, urteile)["irrefuehrend"] == 0


def test_punkte_grenzen_e2_e3():
    flags = {"soll_datum_im_text": "ja", "datum_vorschlag_im_text": "ja"}
    zeilen = [_zeile(f"p{i}", stufen={"monat": "anders", "ordner": "anders" if i < 2 else "gleich"}, flags=flags)
              for i in range(10)]
    a = le.auswertung(zeilen, {}, stichprobe=90)
    assert a["irrefuehrend"] == 10 and a["grenze_irrefuehrend"] == 9
    assert a["ausgeschaltet"] == ["monat"]
    # 10 Absender gleich + 8 Ordner gleich = 18 richtige Teile, Monat zaehlt nicht; minus 3 x 10
    assert a["punkte_teile"] == 18 and a["punkte"] == 18 - 30
    assert a["ordner_ausgeschaltet"] is True      # 2 von 10 gesetzten falsch: mehr als 10 %
    ok = le.auswertung(zeilen[:1], {}, stichprobe=90)
    assert ok["ausgeschaltet"] == [] and ok["ordner_ausgeschaltet"] is True    # 1 von 1 falsch
    assert le.auswertung([], {})["punkte"] == 0


def test_altname_falsch_zaehlt_als_richtig_unklar_als_nichts():
    z_alt = _zeile("x1", stufen={"monat": "anders"},
                   flags={"soll_datum_im_text": "nein", "datum_vorschlag_im_text": "ja", "datum_rolle": "brief"})
    z_unklar = _zeile("x2", stufen={"monat": "anders"}, flags={"soll_datum_im_text": "nein"})
    a = le.auswertung([z_alt, z_unklar], {})
    assert a["irrefuehrend"] == 0 and a["unklar"] == 1
    assert a["punkte_teile"] == 2 * 2 + 1       # absender 2, ordner 2, monat 1 (Altname falsch)


# --- Stempel -----------------------------------------------------------------------------------------------

def _projekt(tmp_path):
    p = tmp_path / "projekt"
    if p.exists():
        return p
    (p / "evals").mkdir(parents=True)
    for name in ("lokal_benennen.py", "lokal_text.py"):
        (p / name).write_text(f"# {name}\n", encoding="utf-8")
    return p


def test_stempel_fehlt_oder_weicht_ab_dann_abbruch(tmp_path):
    p = _projekt(tmp_path)
    with pytest.raises(le.StempelFehlt):
        le.pruefe_stempel("regeln", projekt=p)
    le.friere_ein("regeln", projekt=p)
    le.pruefe_stempel("regeln", projekt=p)
    (p / "lokal_benennen.py").write_text("# geaendert\n", encoding="utf-8")
    with pytest.raises(le.StempelFehlt):
        le.pruefe_stempel("regeln", projekt=p)


def test_stempel_haengt_an_modell_und_ohne(tmp_path):
    p = _projekt(tmp_path)
    h0 = le.stempel_hash("regeln", (), p)
    assert h0 == le.stempel_hash("regeln", (), p)
    assert h0 != le.stempel_hash("regeln", ("ordner",), p)
    assert h0 != le.stempel_hash("anderes:tag", (), p)
    assert le.stempel_hash("regeln", ("ordner", "art"), p) == le.stempel_hash("regeln", ("art", "ordner"), p)
    (p / "modelle.toml").write_text("[x]\n", encoding="utf-8")        # Modellprofil gehoert dazu
    assert h0 != le.stempel_hash("regeln", (), p)
    stempel = json.loads((le.friere_ein("regeln", projekt=p) and (p / "evals" / "echt-eingefroren.json")).read_text())
    assert str(tmp_path) not in json.dumps(stempel)                     # keine Pfade


def test_stempeldatei_im_repo_ist_nicht_noetig_fuer_die_entwicklung():
    # Die Vorgabe zeigt auf evals/; die Datei entsteht erst beim Einfrieren (H2).
    assert le.STEMPEL_DATEI.parent.name == "evals"


# --- echte Eval auf erfundenem Ordner ---------------------------------------------------------------------

ERFUNDEN = [
    ("Alpina-Bau", "Rechnung"), ("Birkental-Treuhand", "Rechnung"), ("Cumulus-Reisen", "Rechnung"),
    ("Dorfmatt-Garage", "Rechnung"), ("Eichwald-Holz", "Rechnung"), ("Fliederweg-Gaertnerei", "Rechnung"),
    ("Gipfelblick-Hotel", "Rechnung"), ("Hirzenboden-Kaeserei", "Rechnung"),
]


def _erfundene_kopie(tmp_path):
    kopie = tmp_path / "kopie"
    for i, (absender, art) in enumerate(ERFUNDEN):
        for k in range(3):
            tag = f"2024{1 + k:02d}15"
            ordner = kopie / "done" / f"0{1 + i % 3}_Ordner"
            ordner.mkdir(parents=True, exist_ok=True)
            c = reportlab_canvas.Canvas(str(ordner / f"{absender}-{art}-{tag}.pdf"))
            zeilen = [absender.replace("-", " ") + " AG", "Musterstrasse 1", "9999 Musterdorf", art.upper(),
                      f"{art} vom 15.{1 + k:02d}.2024", FUELL]
            for nr, z in enumerate(zeilen):
                c.drawString(50, 800 - 18 * nr, z)
            c.save()
    return kopie


def _lauf(tmp_path, haelfte="entwicklung", **kw):
    kopie = kw.pop("kopie", None) or _erfundene_kopie(tmp_path)
    ausgabe = tmp_path / "ausgabe"
    ausgabe.mkdir(exist_ok=True)
    projekt = kw.pop("projekt", None) or _projekt(tmp_path)
    zahlen = le.echt_eval(kopie, haelfte, ausgabe=ausgabe, projekt=projekt, orte=ORTE, ocr=False, **kw)
    return kopie, ausgabe, zahlen


def test_echte_eval_laeuft_auf_erfundenem_ordner(tmp_path):
    kopie, ausgabe, zahlen = _lauf(tmp_path)
    a = zahlen["auswertung"]
    assert zahlen["teilung"]["benannt"] == 24
    assert a["dokumente"] == zahlen["teilung"]["entwicklung_stichprobe"] > 0
    assert a["teile"]["absender"].get("gleich", 0) > 0 and a["teile"]["monat"].get("gleich", 0) > 0
    assert a["irrefuehrend"] == 0
    for name in (le.NAMENSLISTE, le.BEWERTUNG, le.BERICHT):
        assert (ausgabe / name).is_file()
    assert (kopie / le.TEILUNG_DATEI).is_file()


def test_namenslisten_sind_privat_der_bericht_enthaelt_nur_zahlen(tmp_path, capsys):
    kopie, ausgabe, zahlen = _lauf(tmp_path)
    for name in (le.NAMENSLISTE, le.BEWERTUNG):
        assert stat.S_IMODE((ausgabe / name).stat().st_mode) == 0o600
    assert stat.S_IMODE((kopie / le.TEILUNG_DATEI).stat().st_mode) == 0o600
    namen = [w for absender, _ in ERFUNDEN for w in absender.split("-")]
    liste = (ausgabe / le.NAMENSLISTE).read_text(encoding="utf-8")
    assert any(n in liste for n in namen)                        # dort stehen Namen
    kanaele = {
        "bericht": (ausgabe / le.BERICHT).read_text(encoding="utf-8"),
        "zahlen": json.dumps(zahlen, ensure_ascii=False),
        "stdout/stderr": "".join(capsys.readouterr()),
    }
    for kanal, text in kanaele.items():
        gefunden = [n for n in namen if n.lower() in text.lower()]
        assert not gefunden, f"{len(gefunden)} Namen in {kanal}"
    assert "Prüfsumme" in kanaele["bericht"] and ".pdf" not in kanaele["bericht"]


def test_ausnahmen_nennen_keinen_namen(tmp_path):
    kopie = _erfundene_kopie(tmp_path)
    teilung = tmp_path / "kopie" / le.TEILUNG_DATEI
    _lauf(tmp_path, kopie=kopie)
    daten = json.loads(teilung.read_text(encoding="utf-8"))
    eintrag = daten["eintraege"][0]
    eintrag["haelfte"] = "pruefung" if eintrag["haelfte"] == "entwicklung" else "entwicklung"
    teilung.write_text(json.dumps(daten), encoding="utf-8")
    with pytest.raises(le.TeilungGeaendert) as info:
        _lauf(tmp_path, kopie=kopie)
    namen = [w for absender, _ in ERFUNDEN for w in absender.split("-")]
    assert not [n for n in namen if n.lower() in str(info.value).lower()]


def test_fehler_im_lauf_werden_ohne_text_gemeldet(tmp_path, monkeypatch):
    def kaputt(*a, **k):
        raise RuntimeError("Geheim-Name-Treuhand.pdf")
    monkeypatch.setattr(le.la, "kontext_aus_ordner", kaputt)
    with pytest.raises(le.EvalAbbruch) as info:
        _lauf(tmp_path)
    assert "Geheim" not in str(info.value) and "RuntimeError" in str(info.value)
    assert info.value.__cause__ is None and info.value.__suppress_context__


def test_pruefhaelfte_nur_mit_stempel_und_nur_einmal(tmp_path):
    kopie = _erfundene_kopie(tmp_path)
    projekt = _projekt(tmp_path)
    with pytest.raises(le.StempelFehlt):
        _lauf(tmp_path, "pruefung", kopie=kopie, projekt=projekt)
    assert not (kopie / le.TEILUNG_DATEI).exists()                # nichts geteilt, nichts gelesen
    le.friere_ein("regeln", projekt=projekt)
    _, _, zahlen = _lauf(tmp_path, "pruefung", kopie=kopie, projekt=projekt)
    assert zahlen["auswertung"]["dokumente"] > 0
    with pytest.raises(le.SchonAusgewertet):
        _lauf(tmp_path, "pruefung", kopie=kopie, projekt=projekt)
    (projekt / "lokal_text.py").write_text("# nachtraeglich\n", encoding="utf-8")
    with pytest.raises(le.StempelFehlt):
        _lauf(tmp_path, "pruefung", kopie=kopie, projekt=projekt)


def test_entwicklung_wertet_keine_pruefdatei_aus(tmp_path):
    kopie, ausgabe, _ = _lauf(tmp_path)
    teilung = le.teile(kopie, orte=ORTE, lesbar=lambda p: None)
    pruef = {Path(e["pfad"]).name.split("-")[0] for e in teilung.haelfte("pruefung", stichprobe=False)}
    liste = list(csv.DictReader((ausgabe / le.NAMENSLISTE).open(encoding="utf-8")))
    assert liste and not [r for r in liste if Path(r["alt"]).name.split("-")[0] in pruef]


def test_ablage_schliesst_eigene_datei_und_bytegleiche_kopien_aus(tmp_path):
    kopie = _erfundene_kopie(tmp_path)
    teilung = le.teile(kopie, orte=ORTE, lesbar=lambda p: None)
    eigen = teilung.eintraege[0]
    name = Path(eigen["pfad"]).name
    mit = le._ablage(teilung)
    ohne = le._ablage(teilung, ausser_sha=eigen["sha256"])
    assert any(n == name for _, n in mit) and not any(n == name for _, n in ohne)
    streng = le._ablage(teilung, nur_haelfte="pruefung")
    assert len(streng) < len(mit)


def test_unbekanntes_modell_und_ohne_und_haelfte_brechen_ab(tmp_path):
    kopie = _erfundene_kopie(tmp_path)
    with pytest.raises(le.EvalAbbruch):
        le.echt_eval(kopie, "entwicklung", modell="llama3.2", ausgabe=tmp_path, projekt=tmp_path)
    with pytest.raises(le.EvalAbbruch):
        le.echt_eval(kopie, "entwicklung", ohne=("farbe",), ausgabe=tmp_path)
    with pytest.raises(le.EvalAbbruch):
        le.echt_eval(kopie, "abnahme", ausgabe=tmp_path)
    with pytest.raises(le.EvalAbbruch):
        le.echt_eval(tmp_path / "leer", "entwicklung", ausgabe=tmp_path)


def test_ohne_schaltet_teile_aus(tmp_path):
    _, _, zahlen = _lauf(tmp_path, ohne=("ordner", "absender"))
    teile = zahlen["auswertung"]["teile"]
    assert set(teile["ordner"]) <= {"leer", "kein_soll"} and set(teile["absender"]) <= {"leer", "kein_soll"}


def test_bewertungsdatei_wird_gelesen_und_ungueltiges_urteil_bricht_ab(tmp_path):
    pfad = tmp_path / "b.csv"
    pfad.write_text("id,teil,urteil\nabc,absender,schreibweise\ndef,monat,\n", encoding="utf-8")
    assert le.lade_urteile(pfad) == {"abc": "schreibweise"}
    pfad.write_text("id,teil,urteil\nabc,absender,vielleicht\n", encoding="utf-8")
    with pytest.raises(le.EvalAbbruch) as info:
        le.lade_urteile(pfad)
    assert "vielleicht" not in str(info.value)
    pfad.write_text("x,y\n1,2\n", encoding="utf-8")
    with pytest.raises(le.EvalAbbruch):
        le.lade_urteile(pfad)
    with pytest.raises(le.EvalAbbruch):
        le.lade_urteile(tmp_path / "gibt-es-nicht.csv")


def test_bewertungsliste_schreibt_urteile_zurueck_und_ist_privat(tmp_path):
    flags = {"soll_absender_im_text": "ja", "absender_vorschlag": "kopf"}
    z = _zeile("d1", teile={"absender": "Fremd"}, stufen={"absender": "anders"}, flags=flags)
    kennung = le.bewertungs_id("d1", "absender", "Fremd")
    liste = le.bewertungsliste({"regeln": [z]}, {kennung: "irrefuehrend"})
    pfad = tmp_path / "bew.csv"
    le.schreibe_bewertung(liste, pfad)
    assert stat.S_IMODE(pfad.stat().st_mode) == 0o600
    assert le.lade_urteile(pfad) == {kennung: "irrefuehrend"}


def test_cli_verlangt_haelfte_und_bricht_ohne_namen_ab(tmp_path, monkeypatch, capsys):
    import dok_namer

    monkeypatch.setattr("sys.argv", ["dok_namer.py", "--echt-eval", str(tmp_path)])
    with pytest.raises(SystemExit) as info:
        dok_namer.main()
    assert "Abbruch" in str(info.value.code)
    monkeypatch.setattr("sys.argv", ["dok_namer.py", "--echt-eval", str(tmp_path), "--haelfte", "pruefung"])
    with pytest.raises(SystemExit) as info:
        dok_namer.main()
    assert "Abbruch" in str(info.value.code)


def test_urteile_aus_der_datei_gehen_der_automatik_vor():
    auto_alt = {"soll_datum_im_text": "nein", "datum_vorschlag_im_text": "ja", "datum_rolle": "brief"}
    auto_irre = {"soll_datum_im_text": "ja", "datum_vorschlag_im_text": "ja"}
    z_alt = _zeile("v1", teile={"datum": "20240415"}, stufen={"monat": "anders"}, flags=auto_alt)
    z_irre = _zeile("v2", teile={"datum": "20240415"}, stufen={"monat": "anders"}, flags=auto_irre)
    assert le.endurteil(z_alt, "monat", {}) == "altname_falsch"
    assert le.endurteil(z_irre, "monat", {}) == "irrefuehrend"
    urteile = {le.bewertungs_id("v1", "monat", "20240415"): "irrefuehrend",
               le.bewertungs_id("v2", "monat", "20240415"): "schreibweise"}
    assert le.endurteil(z_alt, "monat", urteile) == "irrefuehrend"
    assert le.endurteil(z_irre, "monat", urteile) == "schreibweise"
    assert le.auswertung([z_alt], urteile)["irrefuehrend"] == 1
    assert le.auswertung([z_irre], urteile)["irrefuehrend"] == 0


# --- Plan 02-09 Task 1: Zahlen je Teil; E1 bis E6, Punkte und Grenze rechnen wie bisher ---------------------

_IRRE = {"soll_datum_im_text": "ja", "datum_vorschlag_im_text": "ja"}
_ALT = {"soll_datum_im_text": "nein", "datum_vorschlag_im_text": "ja", "datum_rolle": "brief"}
_UNKLAR = {"soll_datum_im_text": "nein"}
_ABS = {"soll_absender_im_text": "ja", "absender_vorschlag": "kopf"}


def _feste_zeilen():
    """14 erfundene Zeilen quer durch alle Stufen (kein reines, falsches Jahr: das hat einen eigenen Test)."""
    return [
        _zeile("f01"),
        _zeile("f02", stufen={"absender": "schreibweise"}),
        _zeile("f03", teile={"absender": "Fremd Eins"}, stufen={"absender": "anders"}, flags=_ABS),
        _zeile("f04", teile={"absender": "Fremd Zwei"}, stufen={"absender": "anders"}, flags=_ABS),
        _zeile("f05", teile={"absender": "Fremd Drei"}, stufen={"absender": "anders"}, flags=_ABS),
        _zeile("f06", teile={"datum": "20240415"}, stufen={"monat": "anders"}, flags=_IRRE),
        _zeile("f07", teile={"datum": "20240415"}, stufen={"monat": "anders"}, flags=_ALT),
        _zeile("f08", teile={"datum": "20240415"}, stufen={"monat": "anders"}, flags=_UNKLAR),
        _zeile("f09", stufen={"ordner": "anders"}),
        _zeile("f10", stufen={"ordner": "leer", "inhalt": "leer"}),
        _zeile("f11", stufen={"inhalt": "grob", "monat": "leer"}, teile={"datum": "2024"}),
        _zeile("f12", stufen={"inhalt": "anders", "absender": "leer"}, teile={"absender": ""}),
        _zeile("f13", stufen={"absender": "kein_soll", "monat": "kein_soll", "ordner": "kein_soll"}),
        _zeile("f14", stufen={"absender": "leer", "inhalt": "leer", "monat": "leer", "ordner": "leer"},
               teile={"absender": "", "art": "", "datum": ""}),
    ]


_FESTE_URTEILE = {le.bewertungs_id("f04", "absender", "Fremd Zwei"): "irrefuehrend",
                  le.bewertungs_id("f05", "absender", "Fremd Drei"): "schreibweise"}
# Eingefroren aus dem Stand vor 02-09 (Commit a0a85ee): diese Zahlen dürfen sich nie verschieben.
_ALT_OHNE_URTEILE = {
    "ausgeschaltet": [], "dokumente": 14, "grenze_irrefuehrend": 9, "irrefuehrend": 1, "ordner_ausgeschaltet": False,
    "punkte": 24, "punkte_teile": 27, "unklar": 4,
    "teile": {"absender": {"anders": 3, "gleich": 7, "kein_soll": 1, "leer": 2, "schreibweise": 1},
              "inhalt": {"anders": 1, "gleich": 10, "grob": 1, "leer": 2},
              "monat": {"anders": 3, "gleich": 8, "kein_soll": 1, "leer": 2},
              "ordner": {"anders": 1, "gleich": 10, "kein_soll": 1, "leer": 2}},
    "urteile": {"absender": {"offen": 3}, "monat": {"altname_falsch": 1, "irrefuehrend": 1, "unklar": 1}},
}
_ALT_MIT_URTEILEN = {
    **_ALT_OHNE_URTEILE, "irrefuehrend": 2, "punkte": 22, "punkte_teile": 28, "unklar": 2,
    "urteile": {"absender": {"irrefuehrend": 1, "offen": 1, "schreibweise": 1},
                "monat": {"altname_falsch": 1, "irrefuehrend": 1, "unklar": 1}},
}


@pytest.mark.parametrize(("urteile", "alt"), [({}, _ALT_OHNE_URTEILE), (_FESTE_URTEILE, _ALT_MIT_URTEILEN)])
def test_alte_zahlen_bleiben_gleich(urteile, alt):
    a = le.auswertung(_feste_zeilen(), urteile)
    assert {k: a[k] for k in alt} == alt
    assert a["teile_streng"] == a["teile"]


def test_zahlen_je_teil_mit_nenner_und_genauigkeit():
    a = le.auswertung(_feste_zeilen(), _FESTE_URTEILE)
    je = a["je_teil"]
    assert je["absender"] == {"anders": 0, "dokumente": 14, "gesetzt": 11, "grob": 0, "irrefuehrend": 1,
                              "kein_soll": 1, "leer": 2, "richtig": 9, "unklar": 1}
    assert je["monat"]["richtig"] == 9 and je["monat"]["irrefuehrend"] == 1 and je["monat"]["unklar"] == 1
    assert je["inhalt"]["grob"] == 1 and je["inhalt"]["anders"] == 1 and je["inhalt"]["richtig"] == 10
    assert je["ordner"]["anders"] == 1 and je["ordner"]["kein_soll"] == 1 and je["ordner"]["gesetzt"] == 11
    for teil in je.values():                    # jedes Dokument steht in genau einer Spalte
        assert sum(teil[k] for k in ("richtig", "grob", "irrefuehrend", "unklar", "anders", "leer",
                                     "kein_soll")) == teil["dokumente"]
    # Ohne Urteile zählen «offen» und «unklar» nie als richtig.
    ohne = le.auswertung(_feste_zeilen(), {})["je_teil"]
    assert (ohne["absender"]["richtig"], ohne["absender"]["unklar"], ohne["absender"]["irrefuehrend"]) == (8, 3, 0)


def test_datum_nach_tag_monat_und_jahr():
    zeilen = [
        _zeile("d1"),                                                     # Tag ganz richtig
        _zeile("d2", teile={"datum": "20240399"}, stufen={"monat": "gleich"}),
        _zeile("d3", teile={"datum": "202403"}),                           # Monat richtig
        _zeile("d4", teile={"datum": "202404"}, stufen={"monat": "anders"}),
        _zeile("d5", teile={"datum": "2024"}, stufen={"monat": "leer"}),   # Jahr richtig: zählt als leer
        _zeile("d6", teile={"datum": "2023"}, stufen={"monat": "anders"}),  # Jahr falsch
        _zeile("d7", soll=le.Soll("A", "B", "", "x"), stufen={"monat": "kein_soll"}),    # kein Soll: daneben
    ]
    d = le.auswertung(zeilen, {})["datum_je_stelle"]
    assert d["dokumente"] == {"mit_soll": 6}
    assert d["tag"] == {"gesetzt": 2, "richtig": 1, "monat_richtig": 2}
    assert d["monat"] == {"gesetzt": 2, "richtig": 1}
    assert d["jahr"] == {"gesetzt": 2, "richtig": 1, "falsch": 1}
    assert le.auswertung(zeilen, {})["teile"]["monat"]["leer"] == 1        # für die Punkte bleibt es «leer»


def test_vollstaendig_brauchbar_zwei_zahlen_und_kein_soll_zaehlt_nie():
    a = le.auswertung(_feste_zeilen(), _FESTE_URTEILE)
    assert a["brauchbar"] == {"dokumente": 14, "brauchbar": 5, "brauchbar_jahr": 6, "ohne_soll": 0}
    ohne_soll = _zeile("k1", soll=le.Soll("Talblick-Energie", "", "20240315", "01_A"), stufen={"inhalt": "kein_soll"})
    b = le.auswertung([ohne_soll, _zeile("k2")], {})["brauchbar"]
    assert b == {"dokumente": 2, "brauchbar": 1, "brauchbar_jahr": 1, "ohne_soll": 1}
    # Zählen ändert weder Punkte noch Grenze
    alt = le.auswertung(_feste_zeilen(), _FESTE_URTEILE)
    assert (alt["punkte"], alt["irrefuehrend"], alt["grenze_irrefuehrend"]) == (22, 2, 9)


def test_falsches_jahr_entgeht_der_grenze_nicht_als_unklar():
    flags = {"soll_datum_im_text": "nein", "datum_vorschlag_im_text": "nein", "datum_nur_jahr": "ja"}
    z = _zeile("j1", teile={"datum": "2023"}, stufen={"monat": "anders"}, flags=flags)
    assert le.auto_urteil("monat", flags) == ""                  # kein automatisches Urteil
    liste = le.bewertungsliste({"regeln": [z]}, {})
    assert len(liste) == 1 and liste[0]["auto"] == "" and liste[0]["urteil"] == ""
    ohne = le.auswertung([z], {})
    assert ohne["irrefuehrend"] == 0 and ohne["unklar"] == 1 and ohne["urteile"]["monat"] == {"offen": 1}
    urteile = {le.bewertungs_id("j1", "monat", "2023"): "irrefuehrend"}
    mit = le.auswertung([z], urteile)
    assert mit["irrefuehrend"] == 1 and mit["urteile"]["monat"] == {"irrefuehrend": 1}
    # auch wenn das Jahr zufällig im Text steht (Soll-Datum im Text): ein reines Jahr bleibt ohne Automatik
    ja = {"soll_datum_im_text": "ja", "datum_vorschlag_im_text": "nein", "datum_nur_jahr": "ja"}
    assert le.auto_urteil("monat", ja) == ""


def test_zeilen_flags_kennzeichnet_ein_reines_jahr():
    import lokal_benennen as lb

    v = lb.Vorschlag(teile={"datum": "2023", "absender": "", "art": "", "ordner": ""})
    soll = le.Soll("Talblick-Energie", "Rechnung", "20240315", "")
    assert le.zeilen_flags(soll, v, "Text")["datum_nur_jahr"] == "ja"
    v2 = lb.Vorschlag(teile={"datum": "20240315"})
    assert le.zeilen_flags(soll, v2, "Text")["datum_nur_jahr"] == ""


@pytest.mark.parametrize(("n", "grenze"), [(95, 9), (90, 9), (89, 8), (60, 6), (30, 3), (7, 0)])
def test_grenze_folgt_der_wirklichen_anzahl(n, grenze):
    assert le.auswertung([], {}, stichprobe=n)["grenze_irrefuehrend"] == grenze


def test_bericht_nennt_je_zahl_den_nenner():
    a = le.auswertung(_feste_zeilen(), _FESTE_URTEILE)
    zahlen = {"auswertung": a, "haelfte": "entwicklung", "modell": "regeln", "ohne": [], "dauer_s": 1, "wege": {},
              "alarme": 0, "name_verworfen": 0, "fehler": {}, "bewertung_eintraege": 0, "bewertung_offen": 0,
              "teilung": {"pruefsumme": "x", "benannt": 14, "unlesbar": 0, "entwicklung": 14, "pruefung": 0,
                          "entwicklung_stichprobe": 14, "pruefung_stichprobe": 0}}
    text = le.bericht_text(zahlen)
    assert "9 von 11" in text                       # Absender: richtig von gesetzt
    assert "5 von 14" in text and "6 von 14" in text      # vollständig brauchbar, mit Jahr
    assert "Tag" in text and "Jahr" in text


# --- Plan 02-09 Task 2: Stichprobe der automatischen «Schreibweise» --------------------------------------------

def _sw_zeilen(n, praefix="s"):
    return [_zeile(f"{praefix}{i:03d}", soll=le.Soll(f"Alpina-Werk-{i}", "Rechnung", "20240315", "01_A"),
                   teile={"absender": f"Werk Alpina {i}"}, stufen={"absender": "schreibweise"}) for i in range(n)]


def test_schreibweise_alle_wenn_hoechstens_30_sonst_30_wiederholbar_und_ohne_weg():
    kleine = _sw_zeilen(12)
    liste, alle = le.schreibweise_liste({"regeln": kleine}, {}, orte=ORTE)
    assert alle == 12 and len(liste) == 12
    grosse = _sw_zeilen(80)
    a, n = le.schreibweise_liste({"regeln": grosse, "modell-x": grosse[:10]}, {}, orte=ORTE)
    assert n == 80 and len(a) == 30
    # unabhängig von Weg und Reihenfolge: gleiche Auswahl
    b, _ = le.schreibweise_liste({"zuerst": list(reversed(grosse))}, {}, orte=ORTE)
    c, _ = le.schreibweise_liste({"regeln": grosse}, {}, orte=ORTE)
    assert [e["id"] for e in a] == [e["id"] for e in b] == [e["id"] for e in c]
    # Urteile verschieben die Auswahl nicht
    d, _ = le.schreibweise_liste({"regeln": grosse}, {a[0]["id"]: "andere"}, orte=ORTE)
    assert [e["id"] for e in d] == [e["id"] for e in a] and d[0]["urteil"] == "andere"
    assert all(set(e) == {"id", "heute", "vorschlag", "grund", "urteil"} for e in a)


def test_schreibweise_nur_automatische_zaehlen_und_grund_der_automatik():
    zeilen = [_zeile("a1", teile={"absender": "Energie Talblick"}, stufen={"absender": "schreibweise"}),
              _zeile("a2", stufen={"absender": "anders"}), _zeile("a3", stufen={"absender": "gleich"})]
    liste, alle = le.schreibweise_liste({"regeln": zeilen}, {}, orte=ORTE)
    assert alle == 1 and liste[0]["grund"] == "umstellung" and liste[0]["heute"] == "Talblick-Energie"


@pytest.mark.parametrize(("vorschlag", "soll", "grund"), [
    ("Energie Talblick", "Talblick-Energie", "umstellung"),
    ("Talblick", "Talblick-Energie-AG", "gemeinsames_wort"),
    ("Birkenhof Kaeserei", "Birkenhoff-Kaeserei", "aehnlichkeit"),
    ("SBB", "Schweizerische-Bundes-Bahnen", "kuerzel"),
    ("Talblick Energie", "Talblick-Energie", ""),
    ("Alpenbank", "Seeversicherung", ""),
])
def test_absender_stufe_grund_stimmt_mit_der_stufe_ueberein(vorschlag, soll, grund):
    stufe_, g = le.absender_stufe_grund(vorschlag, soll, orte=ORTE)
    assert stufe_ == le.absender_stufe(vorschlag, soll, orte=ORTE) and g == grund


def test_schreibweise_alias_ist_ein_grund():
    aliase = {"krankenkassesana": "Sana-Kasse", "sk": "Sana-Kasse", "sanakasse": "Sana-Kasse"}
    assert le.absender_stufe_grund("Krankenkasse Sana", "SK", orte=ORTE, aliase=aliase) == ("schreibweise", "alias")


def test_schreibweise_datei_ist_privat_ohne_weg_und_urteile_werden_geprueft(tmp_path):
    liste, _ = le.schreibweise_liste({"regeln": _sw_zeilen(3)}, {}, orte=ORTE)
    pfad = tmp_path / le.SCHREIBWEISE
    le.schreibe_schreibweise(liste, pfad)
    assert stat.S_IMODE(pfad.stat().st_mode) == 0o600
    kopf = pfad.read_text(encoding="utf-8").splitlines()[0]
    assert kopf == "id,heute,vorschlag,grund,urteil"
    zeilen = list(csv.DictReader(pfad.open(encoding="utf-8")))
    zeilen[0]["urteil"] = "andere"
    zeilen[1]["urteil"] = "gleich"
    pfad.write_text("id,heute,vorschlag,grund,urteil\n" + "\n".join(
        ",".join(z[k] for k in ("id", "heute", "vorschlag", "grund", "urteil")) for z in zeilen), encoding="utf-8")
    assert le.lade_schreibweise(pfad) == {zeilen[0]["id"]: "andere", zeilen[1]["id"]: "gleich"}
    pfad.write_text("id,urteil\nx1,gleich\nx2,vielleicht-Alpina\n", encoding="utf-8")
    with pytest.raises(le.EvalAbbruch) as info:
        le.lade_schreibweise(pfad)
    assert "Zeile 3" in str(info.value) and "Alpina" not in str(info.value) and "vielleicht" not in str(info.value)
    pfad.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(le.EvalAbbruch):
        le.lade_schreibweise(pfad)


def test_schreibweise_zahlen_andere_unklar_und_zweite_zahl_ohne_einfluss_auf_e2_e3():
    zeilen = _sw_zeilen(5) + [_zeile("m1", teile={"datum": "20240415"}, stufen={"monat": "anders"}, flags=_IRRE)]
    liste, alle = le.schreibweise_liste({"regeln": zeilen}, {}, orte=ORTE)
    kennung = [bewertungs_id_von(z) for z in zeilen[:5]]
    urteile_sw = {kennung[0]: "andere", kennung[1]: "andere", kennung[2]: "unklar", kennung[3]: "gleich"}
    z = le.schreibweise_zahlen(liste, alle, zeilen, {}, urteile_sw)
    assert z == {"automatisch": 5, "stichprobe": 5, "gleich": 1, "andere": 2, "unklar": 1, "ohne_urteil": 1,
                 "dokumente": 6, "irrefuehrend_samt_andere": 3}       # 1 irreführender Monat + 2 andere Stellen
    a = le.auswertung(zeilen, {})                    # E2/E3 kennen die Urteile der Stichprobe gar nicht
    assert a["irrefuehrend"] == 1 and a["urteile"]["absender"] == {}


def bewertungs_id_von(z):
    return le.bewertungs_id(z.sha256, "absender", z.teile["absender"])


def test_echte_eval_schreibt_die_stichprobe_und_der_bericht_hat_nur_zahlen(tmp_path):
    _, ausgabe, zahlen = _lauf(tmp_path)
    datei = ausgabe / le.SCHREIBWEISE
    assert datei.is_file() and stat.S_IMODE(datei.stat().st_mode) == 0o600
    sw = zahlen["schreibweise"]
    assert sw["automatisch"] >= 0 and sw["stichprobe"] <= 30 and sw["dokumente"] == zahlen["auswertung"]["dokumente"]
    bericht = (ausgabe / le.BERICHT).read_text(encoding="utf-8")
    assert "Stichprobe der automatischen" in bericht and "Keine Hochrechnung" in bericht
    namen = [w for absender, _ in ERFUNDEN for w in absender.split("-")]
    assert not [n for n in namen if n.lower() in bericht.lower()]


def test_gitignore_und_sync_nennen_die_neuen_dateien():
    import subprocess

    for name, ignoriert in ((le.SCHREIBWEISE, True), ("dok-namer-reserve-ausgewertet.json", True),
                            ("evals/reserve-marke.json", False)):
        lauf = subprocess.run(["git", "check-ignore", "-q", name], cwd=le.PROJEKT, check=False)
        assert (lauf.returncode == 0) is ignoriert, name


# --- Plan 02-09 Task 3: Schalter, Stempel-Zusätze, Reserve und Marken ---------------------------------------------

import dataclasses  # noqa: E402
import subprocess  # noqa: E402

import lokal_benennen as lb  # noqa: E402


def test_regeln_aus_args_liest_name_wert_und_lehnt_fehler_ab():
    assert le.regeln_aus_args(None) == {} and le.regeln_aus_args([]) == {}
    assert le.regeln_aus_args(["datum_neu=1", "absender_neu=aus", "x=Ja"]) == {
        "datum_neu": True, "absender_neu": False, "x": True}
    for kaputt in (["datum_neu"], ["=1"], ["datum_neu=vielleicht"], ["Datum-Neu=1"], ["a=1", "a=0"]):
        with pytest.raises(le.EvalAbbruch):
            le.regeln_aus_args(kaputt)


def test_wende_regeln_ohne_schalter_im_code_bricht_ab_und_ohne_angabe_aendert_nichts():
    kontext = lb.Kontext()
    assert le.wende_regeln(kontext, None) is kontext and le.wende_regeln(kontext, {}) is kontext
    if not hasattr(lb, "Regelwahl"):          # Stand vor 02-10: es gibt keinen Schalter
        with pytest.raises(le.EvalAbbruch, match="keinen Schalter datum_neu"):
            le.wende_regeln(kontext, {"datum_neu": True})


def test_wende_regeln_setzt_nur_bekannte_schalter(monkeypatch):
    @dataclasses.dataclass(frozen=True)
    class Regelwahl:
        datum_neu: bool = False
        absender_neu: bool = False

    @dataclasses.dataclass(frozen=True)
    class KontextMit(lb.Kontext):
        regeln: Regelwahl = dataclasses.field(default_factory=Regelwahl)

    monkeypatch.setattr(lb, "Regelwahl", Regelwahl, raising=False)
    gesetzt = le.wende_regeln(KontextMit(), {"datum_neu": True})
    assert gesetzt.regeln == Regelwahl(datum_neu=True, absender_neu=False)
    mehr = le.wende_regeln(gesetzt, {"absender_neu": True})
    assert mehr.regeln == Regelwahl(datum_neu=True, absender_neu=True)
    with pytest.raises(le.EvalAbbruch, match="keinen Schalter gibt_es_nicht"):
        le.wende_regeln(KontextMit(), {"datum_neu": True, "gibt_es_nicht": True})


def test_regel_gilt_nur_an_der_entwicklung_und_ein_unbekannter_schalter_bricht_ab(tmp_path):
    kopie = _erfundene_kopie(tmp_path)
    projekt = _projekt(tmp_path)
    le.friere_ein("regeln", projekt=projekt)
    for haelfte in ("pruefung", "reserve"):
        with pytest.raises(le.EvalAbbruch, match="nur an der Entwicklungshaelfte"):
            le.echt_eval(kopie, haelfte, regeln={"datum_neu": True}, ausgabe=tmp_path, projekt=projekt)
    assert not (kopie / le.TEILUNG_DATEI).exists()                  # nichts gelesen
    if not hasattr(lb, "Regelwahl"):
        with pytest.raises(le.EvalAbbruch, match="keinen Schalter"):
            le.echt_eval(kopie, "entwicklung", regeln={"datum_neu": True}, ausgabe=tmp_path, projekt=projekt,
                         orte=ORTE, ocr=False)


def test_einfrieren_schreibt_commit_und_ordnervorlage_nicht_in_den_hash(tmp_path):
    p = _projekt(tmp_path)
    h0 = le.stempel_hash("regeln", (), p)
    (p / "categories.yaml.example").write_text("01_A: [x]\n", encoding="utf-8")
    assert le.stempel_hash("regeln", (), p) == h0                      # nicht im Hash
    le.friere_ein("regeln", projekt=p)
    daten = le.lies_stempel(p)
    assert daten["kategorien_sha256"] == hashlib.sha256(b"01_A: [x]\n").hexdigest()
    assert daten["commit"] == "" and daten["stempel"] == h0            # tmp liegt in keinem Git-Repo
    assert le.stempel_passt(daten, p)
    (p / "categories.yaml.example").write_text("01_A: [y]\n", encoding="utf-8")
    assert not le.stempel_passt(daten, p)
    with pytest.raises(le.StempelFehlt):
        le.pruefe_stempel("regeln", projekt=p)


def test_alter_stempel_ohne_ordnervorlage_bleibt_gueltig_und_der_echte_stempel_ist_lesbar(tmp_path):
    p = _projekt(tmp_path)
    le.friere_ein("regeln", projekt=p)
    daten = le.lies_stempel(p)
    del daten["kategorien_sha256"], daten["commit"]
    (p / "categories.yaml.example").write_text("beliebig\n", encoding="utf-8")
    assert le.stempel_passt(daten, p)
    echt = le.lies_stempel()
    assert echt is not None and le.stempel_passt(echt)      # seit 02-12 wieder eingefroren


def test_git_commit_im_repo_und_marke_committet(tmp_path):
    repo = tmp_path / "repo"
    (repo / "evals").mkdir(parents=True)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false",
           "-c", "init.defaultBranch=main", "-C", str(repo)]
    subprocess.run([*git, "init", "-q"], check=True)
    assert le.git_commit(repo) == ""                                    # noch kein Commit
    marke = repo / "evals" / le.RESERVE_MARKE
    marke.write_text("{}\n", encoding="utf-8")
    assert not le.marke_committet(marke, repo)                          # nur im Arbeitsordner
    subprocess.run([*git, "add", "evals/reserve-marke.json"], check=True)
    assert not le.marke_committet(marke, repo)                          # nur vorgemerkt
    subprocess.run([*git, "commit", "-q", "-m", "m"], check=True)
    assert len(le.git_commit(repo)) == 40 and le.marke_committet(marke, repo)
    marke.write_text('{"x": 1}\n', encoding="utf-8")
    assert not le.marke_committet(marke, repo)                          # seit dem Commit verändert


# --- Reserve ------------------------------------------------------------------------------------------------

@pytest.fixture
def klein(monkeypatch):
    monkeypatch.setattr(le, "STICHPROBE", 3)        # die erfundene Kopie hat nur 24 Dokumente


def _reserve_umgebung(tmp_path, *, bytegleich=None):
    """Kopie mit Teilung (Stichprobe 3 je Hälfte), Projekt mit Stempel; gibt (kopie, projekt, ausgabe) zurück."""
    kopie = _erfundene_kopie(tmp_path)
    projekt = _projekt(tmp_path)
    le.friere_ein("regeln", projekt=projekt)
    ausgabe = tmp_path / "ausgabe"
    ausgabe.mkdir(exist_ok=True)
    le.echt_eval(kopie, "entwicklung", ausgabe=ausgabe, projekt=projekt, orte=ORTE, ocr=False)   # teilt
    return kopie, projekt, ausgabe


def _reserve(kopie, projekt, ausgabe, **kw):
    kw.setdefault("committet", lambda pfad, pr: True)
    return le.echt_eval(kopie, "reserve", ausgabe=ausgabe, projekt=projekt, orte=ORTE, ocr=False, **kw)


def test_reserve_ist_pruefhaelfte_ohne_stichprobe_kopien_und_externe(tmp_path, klein):
    kopie, projekt, _ = _reserve_umgebung(tmp_path)
    teilung = le.teile(kopie)
    stich = {e["pfad"] for e in teilung.haelfte("pruefung")}
    reserve = le.reserve_eintraege(teilung)
    assert len(stich) == 3 and len(reserve) == len(teilung.haelfte("pruefung", stichprobe=False)) - 3
    assert not stich & {e["pfad"] for e in reserve} and all(e["haelfte"] == "pruefung" for e in reserve)
    # eine bytegleiche Kopie der Stichprobe ist keine Reserve
    probe = next(e for e in teilung.eintraege if e["pfad"] in stich)
    kopie_eintrag = {**reserve[0], "pfad": "done/01_Ordner/Kopie-der-Probe.pdf", "sha256": probe["sha256"]}
    teilung.eintraege.append(kopie_eintrag)
    assert kopie_eintrag["pfad"] not in {e["pfad"] for e in le.reserve_eintraege(teilung)}
    teilung.eintraege.pop()
    # bytegleiche PDFs aus einem anderen Ordner
    fremd = tmp_path / "fremd"
    fremd.mkdir()
    (fremd / "x.PDF").write_bytes((kopie / reserve[0]["pfad"]).read_bytes())
    assert le.bytegleiche_shas(fremd) == {reserve[0]["sha256"]}
    ohne = le.reserve_eintraege(teilung, le.bytegleiche_shas(fremd))
    assert reserve[0]["pfad"] not in {e["pfad"] for e in ohne} and len(ohne) == len(reserve) - 1
    with pytest.raises(le.EvalAbbruch):
        le.bytegleiche_shas(tmp_path / "gibt-es-nicht")


def test_entwicklung_und_pruefung_lesen_keine_reservedatei(tmp_path, klein, monkeypatch):
    kopie, projekt, ausgabe = _reserve_umgebung(tmp_path)
    teilung = le.teile(kopie)
    reserve = {kopie / e["pfad"] for e in le.reserve_eintraege(teilung)}
    assert reserve
    gelesen = []
    echt = le.la.lies_und_benenne

    def merke(pdf, *a, **k):
        gelesen.append(pdf)
        return echt(pdf, *a, **k)
    monkeypatch.setattr(le.la, "lies_und_benenne", merke)
    le.echt_eval(kopie, "entwicklung", ausgabe=ausgabe, projekt=projekt, orte=ORTE, ocr=False)
    le.echt_eval(kopie, "pruefung", ausgabe=ausgabe, projekt=projekt, orte=ORTE, ocr=False)
    assert gelesen and not reserve & set(gelesen)


def test_reserve_ohne_marke_im_repo_wertet_nicht_aus_und_merkt_nichts(tmp_path, klein):
    kopie, projekt, ausgabe = _reserve_umgebung(tmp_path)
    with pytest.raises(le.EvalAbbruch, match="Marke im Repo fehlt"):
        _reserve(kopie, projekt, ausgabe)
    assert not (kopie / le.RESERVE_AUSGEWERTET).exists()
    le.schreibe_reserve_marke(kopie, projekt=projekt)
    with pytest.raises(le.EvalAbbruch, match="nicht committet"):
        _reserve(kopie, projekt, ausgabe, committet=lambda pfad, pr: False)
    assert not (kopie / le.RESERVE_AUSGEWERTET).exists()


def test_reserve_marke_enthaelt_nur_schema_stempel_commit_pruefsumme_anzahl(tmp_path, klein):
    kopie, projekt, _ = _reserve_umgebung(tmp_path)
    marke = le.schreibe_reserve_marke(kopie, projekt=projekt)
    inhalt = (projekt / "evals" / le.RESERVE_MARKE).read_text(encoding="utf-8")
    assert set(json.loads(inhalt)) == {"schema", "stempel", "commit", "teilung", "anzahl"}
    assert marke["anzahl"] == len(le.reserve_eintraege(le.teile(kopie))) and str(tmp_path) not in inhalt
    namen = [w for absender, _ in ERFUNDEN for w in absender.split("-")]
    assert not [n for n in namen if n.lower() in inhalt.lower()] and ".pdf" not in inhalt
    le.schreibe_reserve_marke(kopie, projekt=projekt)               # dieselbe Marke noch einmal: gut
    le.friere_ein("regeln", ("ordner",), projekt=projekt)
    with pytest.raises(le.SchonAusgewertet, match="nie ersetzt"):
        le.schreibe_reserve_marke(kopie, ohne=("ordner",), projekt=projekt)


def test_reserve_einmal_wiederlauf_gleicher_stempel_zaehlt_laeufe_anderer_stempel_nie(tmp_path, klein):
    kopie, projekt, ausgabe = _reserve_umgebung(tmp_path)
    le.schreibe_reserve_marke(kopie, projekt=projekt)
    erst = _reserve(kopie, projekt, ausgabe)
    assert erst["reserve"] == {"anzahl": erst["dokumente_gesamt"], "laeufe": 1}
    assert erst["auswertung"]["dokumente"] + sum(erst["fehler"].values()) == erst["dokumente_gesamt"]
    marke = json.loads((kopie / le.RESERVE_AUSGEWERTET).read_text(encoding="utf-8"))
    assert marke["laeufe"] == 1 and stat.S_IMODE((kopie / le.RESERVE_AUSGEWERTET).stat().st_mode) == 0o600
    zweit = _reserve(kopie, projekt, ausgabe)                        # Urteile nachtragen: dasselbe Ergebnis
    assert zweit["reserve"]["laeufe"] == 2 and zweit["auswertung"] == erst["auswertung"]
    # anderer Stempel: nie, ob die Marke in der Kopie oder die committete liegt
    le.friere_ein("regeln", ("ordner",), projekt=projekt)
    with pytest.raises(le.SchonAusgewertet):
        _reserve(kopie, projekt, ausgabe, ohne=("ordner",))
    (kopie / le.RESERVE_AUSGEWERTET).unlink()                        # neue Kopie: die Marke im Repo bleibt
    with pytest.raises(le.SchonAusgewertet):
        _reserve(kopie, projekt, ausgabe, ohne=("ordner",))
    assert not (kopie / le.RESERVE_AUSGEWERTET).exists()


def test_reserve_erwartet_weicht_ab_dann_wird_nichts_gelesen(tmp_path, klein, monkeypatch):
    kopie, projekt, ausgabe = _reserve_umgebung(tmp_path)
    le.schreibe_reserve_marke(kopie, projekt=projekt)
    anzahl = len(le.reserve_eintraege(le.teile(kopie)))

    def verboten(*a, **k):
        raise AssertionError("gelesen")
    monkeypatch.setattr(le.la, "lies_und_benenne", verboten)
    monkeypatch.setattr(le.la, "kontext_aus_ordner", verboten)
    with pytest.raises(le.EvalAbbruch, match="weicht von --erwartet ab"):
        _reserve(kopie, projekt, ausgabe, erwartet=anzahl + 1)
    assert not (kopie / le.RESERVE_AUSGEWERTET).exists()
    with pytest.raises(le.EvalAbbruch, match="--erwartet"):
        le.schreibe_reserve_marke(kopie, projekt=projekt, erwartet=anzahl + 1)
    with pytest.raises(le.EvalAbbruch, match="nur fuer die Reserve"):
        le.echt_eval(kopie, "entwicklung", erwartet=3, ausgabe=ausgabe, projekt=projekt)


def test_reserve_marke_passt_nicht_zu_geaenderter_anzahl(tmp_path, klein):
    kopie, projekt, ausgabe = _reserve_umgebung(tmp_path)
    le.schreibe_reserve_marke(kopie, projekt=projekt)
    fremd = tmp_path / "fremd"
    fremd.mkdir()
    teilung = le.teile(kopie)
    erste = le.reserve_eintraege(teilung)[0]
    (fremd / "a.pdf").write_bytes((kopie / erste["pfad"]).read_bytes())
    with pytest.raises(le.EvalAbbruch, match="passt nicht"):
        _reserve(kopie, projekt, ausgabe, ausser_bytegleich=fremd)


def test_reserve_beide_marken_stehen_vor_dem_ersten_vergleich_mit_dem_soll(tmp_path, klein, monkeypatch):
    kopie, projekt, ausgabe = _reserve_umgebung(tmp_path)
    le.schreibe_reserve_marke(kopie, projekt=projekt)

    def absturz(*a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr(le, "stufe", absturz)
    with pytest.raises(KeyboardInterrupt):
        _reserve(kopie, projekt, ausgabe)
    assert json.loads((kopie / le.RESERVE_AUSGEWERTET).read_text(encoding="utf-8"))["laeufe"] == 1
    monkeypatch.undo()
    monkeypatch.setattr(le, "STICHPROBE", 3)
    fertig = _reserve(kopie, projekt, ausgabe)                       # derselbe Stempel darf weiter
    assert fertig["reserve"]["laeufe"] == 2


def test_fehler_je_datei_zaehlen_und_ausgewertet_plus_fehler_ist_n(tmp_path, monkeypatch):
    kopie = _erfundene_kopie(tmp_path)
    echt = le.la.lies_und_benenne
    zaehler = {"n": 0}

    def manchmal(pdf, *a, **k):
        zaehler["n"] += 1
        if zaehler["n"] % 5 == 0:
            raise ValueError("Geheim-Name.pdf")
        return echt(pdf, *a, **k)
    monkeypatch.setattr(le.la, "lies_und_benenne", manchmal)
    _, ausgabe, zahlen = _lauf(tmp_path, kopie=kopie)
    assert zahlen["fehler"] == {"ValueError": sum(zahlen["fehler"].values())} and zahlen["fehler"]["ValueError"] > 0
    assert zahlen["auswertung"]["dokumente"] + zahlen["fehler"]["ValueError"] == zahlen["dokumente_gesamt"]
    bericht = (ausgabe / le.BERICHT).read_text(encoding="utf-8")
    assert "ValueError" in bericht and "Geheim" not in bericht and f"= {zahlen['dokumente_gesamt']})" in bericht
    # die Grenze folgt der wirklichen Anzahl N, nicht der Zahl der Ausgewerteten
    assert zahlen["auswertung"]["grenze_irrefuehrend"] == zahlen["dokumente_gesamt"] // 10
