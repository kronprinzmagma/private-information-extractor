"""Duplikate Stufe 2 und 3 (Plan 03-02d): Merkmale ohne Klartext, Regeln mit Gegenbeispielen, Cliquen, Vollvergleich,
besseres Exemplar, Doppelten-Seite (nur Bericht); der Schalter `doppelte_archivieren` entfaellt (03-05o).

Nur erfundene Texte und Seitenbilder (Pillow) in tmp; kein Modell, keine Netzverbindung. Lesefehler mit festem Zufall.
"""

# ruff: noqa: F811 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import json
import os
import random
import stat
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

import ablage_anwenden as aa
import ablage_doppelte as ad
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_umzug as um
import lokal_aufbereiten as auf
from tests.test_ablage_benennen_vorschlag import BANK, Ort, _zustand, ort  # noqa: F401
from tests.test_lokal_aufbereiten import GEHEIM, pdf

WOHNEN = f"05_Wohnen-{GEHEIM}"
FIRMA = "Zirkonwerk Lindenau AG"

KOPF = ["Zirkonwerk Lindenau AG", "Frau Mirella Quendt", "Fichtenweg 7, 9999 Musterdorf", "Rechnung Nr. 448812",
        "Musterdorf, 14. März 2024"]
RUMPF = ("Wir danken Ihnen fuer Ihren Auftrag und stellen Ihnen die gelieferten Waren wie folgt in Rechnung. "
         "Die Lieferung erfolgte vollstaendig und termingerecht an die angegebene Adresse. Bitte begleichen Sie "
         "den Betrag innert dreissig Tagen auf das unten genannte Konto. Bei Fragen zu dieser Rechnung wenden Sie "
         "sich bitte an unseren Kundendienst, der Ihnen gerne weiterhilft. Wir freuen uns auf eine weitere "
         "angenehme Zusammenarbeit und gruessen Sie freundlich aus Musterdorf.")
FUSS = ["Total CHF 1'240.50", "Konto 80-4471-2"]


def brief(kopf=KOPF, rumpf=RUMPF, fuss=FUSS) -> str:
    return "\n".join([*kopf, rumpf, *fuss])


def lesefehler(text: str, anteil: float, saat: int) -> str:
    """Erfundene Lesefehler im Fliesstext: vertauschte Buchstaben, rn/m, fehlende Leerzeichen (nur Woerter ohne
    Ziffern); in Zahlen nur Verwechslungen O/0, l/1, S/5, B/8.
    """
    zufall = random.Random(saat)
    woerter = text.split(" ")
    for i, w in enumerate(woerter):
        if zufall.random() >= anteil:
            continue
        if any(c.isdigit() for c in w):
            woerter[i] = w.replace("0", "O", 1).replace("1", "l", 1)
        elif len(w) > 3 and w.isalpha():
            art = zufall.randrange(3)
            if art == 0:
                j = zufall.randrange(len(w) - 1)
                woerter[i] = w[:j] + w[j + 1] + w[j] + w[j + 2:]
            elif art == 1:
                woerter[i] = w.replace("m", "rn", 1) if "m" in w else w[:-1]
            else:
                woerter[i] = w + "\u0000"                       # Marke: Leerzeichen danach fehlt
    return " ".join(woerter).replace("\u0000 ", "").replace("\u0000", "")


def seitenbild(zeilen: list[str], versatz=(0, 0), rauschen=0, saat=0, unterschrift=False, stempel=False,
               farbe=False) -> Image.Image:
    bild = Image.new("RGB" if farbe else "L", (1240, 1754), "white")
    zeichner = ImageDraw.Draw(bild)
    schrift = ImageFont.load_default(size=36)
    for nr, zeile in enumerate(zeilen):
        zeichner.text((120 + versatz[0], 160 + versatz[1] + 70 * nr), zeile, fill="black", font=schrift)
    if unterschrift:
        zeichner.line([(700, 1300), (760, 1250), (820, 1330), (900, 1240), (980, 1320)], fill="black", width=6)
    if stempel:
        zeichner.ellipse((780, 1150, 1050, 1420), outline="black", width=8)
    if rauschen:
        zufall = random.Random(saat)
        punkte = bild.load()
        for _ in range(rauschen):
            x, y = zufall.randrange(1240), zufall.randrange(1754)
            punkte[x, y] = (128, 128, 128) if farbe else 128
    return bild


def zeilen_von(text: str) -> list[str]:
    zeilen: list[str] = []
    for teil in text.split("\n"):
        while len(teil) > 60:
            zeilen.append(teil[:60])
            teil = teil[60:]
        zeilen.append(teil)
    return zeilen


def merkmal(text: str, felder: dict | None = None, seiten: int = 1, bilder=None, urteil="sauber", abstand=0.5,
            bildinfo=None, leer=0, bildtext: str | None = None, **bild) -> dict:
    """Merkmale eines erfundenen Scans; `bildtext`: was auf dem Papier steht (sonst der gelesene Text)."""
    felder = {"absender": FIRMA, "datum": "20240314", **(felder or {})}
    if bilder is None:
        bilder = [seitenbild(zeilen_von(bildtext or text), **bild)] * seiten
    return ad.merkmale_aus([text] + [""] * (seiten - 1), bilder, felder,
                           {"urteil": urteil, "abstand": abstand, "seiten_gesamt": seiten, "leer": leer},
                           bildinfo or [])


ORIGINAL = brief()


def gelesen(saat: int, anteil=0.05, kopf=KOPF, fuss=FUSS) -> str:
    """Ein Scan desselben Papiers gelesen: Lesefehler im Fliesstext, in Zahlen nur Verwechslungen (l/1, O/0).

    Namen im Kopf bleiben ohne Lesefehler: ein Lesefehler dort ergaebe nur Stufe 3 (sichere Richtung).
    """
    kopf = [z.replace("448812", "4488l2") if saat % 2 else z for z in kopf]
    fuss = [z.replace("240.50", "24O.5O") if saat % 3 == 0 else z for z in fuss]
    return brief(kopf, lesefehler(RUMPF, anteil, saat), fuss)


def doppelscan(saat: int, anteil=0.05, papier: str = ORIGINAL, **bild):
    return merkmal(gelesen(saat, anteil), bildtext=papier, versatz=(saat % 7, saat % 5), rauschen=400, saat=saat,
                   **bild)


# --- Merkmale ohne Klartext ----------------------------------------------------------------------------------------

def test_merkmale_ohne_klartext():
    m = merkmal(ORIGINAL)
    roh = json.dumps(m)
    for wort in ("Zirkonwerk", "zirkonwerk", "Mirella", "mirella", "448812", "1240.50", "Fichtenweg", "Lieferung"):
        assert wort not in roh, wort
    assert len(m["signatur"]) == ad.SIGNATUR_WERTE and m["seiten"] == 1
    assert m["betraege"] and m["nummern"] and m["empfaenger"]
    assert len(m["bilder"][0]) == 256


# --- Task 2: Regeln, Gegenbeispiele, Abstand -----------------------------------------------------------------------

def test_doppelscans_sind_stufe_2_mit_abstand():
    werte = []
    for saat in range(1, 6):
        a, b = doppelscan(saat), doppelscan(saat + 100, 0.08)
        stufe, gruende = ad.stufe(a, b)
        assert stufe == 2, gruende
        werte.append(ad.aehnlichkeit(a, b))
        assert ad.bildabstand(a, b) < ad.BLOCK_AB
    assert min(werte) >= ad.GLEICH_AB + 0.05


GEGEN_KOPF_FUSS = {
    "betrag": (KOPF, ["Total CHF 1'340.50", FUSS[1]]),
    "nummer": ([*KOPF[:3], "Rechnung Nr. 448813", KOPF[4]], FUSS),
    "empfaenger": ([KOPF[0], "Frau Odile Brandt", *KOPF[2:]], FUSS),
}
GEGEN = {k: brief(kopf, RUMPF, fuss) for k, (kopf, fuss) in GEGEN_KOPF_FUSS.items()}


@pytest.mark.parametrize("fall", sorted(GEGEN))
def test_gegenbeispiele_text_sind_stufe_3(fall):
    kopf, fuss = GEGEN_KOPF_FUSS[fall]
    a = doppelscan(1)
    b = merkmal(gelesen(7, 0.05, kopf, fuss), bildtext=GEGEN[fall], versatz=(3, 2), rauschen=400, saat=7)
    stufe, gruende = ad.stufe(a, b)
    assert stufe == 3 and fall in gruende, gruende


@pytest.mark.parametrize("fall", ["unterschrift", "stempel"])
def test_gegenbeispiele_bild_sind_stufe_3(fall):
    a = doppelscan(1)
    b = doppelscan(9, **{fall: True})
    stufe, gruende = ad.stufe(a, b)
    assert stufe == 3 and "seitenbild" in gruende, gruende
    assert ad.bildabstand(a, b) >= ad.BLOCK_AB + 20


def test_verwechslungen_in_zahlen_sind_erklaert():
    text = ORIGINAL.replace("448812", "4488l2").replace("1'240.50", "l'24O.5O")
    assert ad.stufe(doppelscan(1), merkmal(text, bildtext=ORIGINAL))[0] == 2


def test_monatsrechnungen_mahnung_unbekannt_seiten_unverwandt():
    a = merkmal(ORIGINAL)
    april = merkmal(ORIGINAL.replace("14. März", "14. April"), {"datum": "20240414"})
    assert ad.stufe(a, april)[0] == 3
    mahnung = merkmal(ORIGINAL.replace("Rechnung Nr.", "Mahnung zu Rechnung Nr.")
                      .replace("Wir danken", "Leider haben wir noch keine Zahlung erhalten. Wir danken"),
                      {"datum": "20240420"})
    assert ad.stufe(a, mahnung)[0] == 3
    assert ad.stufe(a, merkmal(ORIGINAL, {"absender": ""}))[0] == 3
    assert ad.stufe(a, merkmal(ORIGINAL, {"datum": ""}))[0] == 3
    assert ad.stufe(a, merkmal(ORIGINAL, seiten=2))[0] == 3
    fremd = merkmal("Seeblick Versicherung\nPolice 7781\nIhre Hausratversicherung wurde erneuert und gilt ab "
                    "Januar fuer ein weiteres Jahr. Die Praemie bleibt unveraendert.",
                    {"absender": "Seeblick Versicherung", "datum": "20230105"})
    assert ad.stufe(a, fremd)[0] is None


# --- Cliquen und Vollvergleich ------------------------------------------------------------------------------------

def _paar(stufen: dict, a: str, b: str) -> int | None:
    return stufen.get((a, b)) or stufen.get((b, a))


def test_kette_ergibt_keine_dreiergruppe():
    stufen = {("A", "B"): 2, ("B", "C"): 2, ("A", "C"): 3}
    rang = {"A": 1, "B": 3, "C": 2}                         # B ist das beste
    gruppen, rest = ad.cliquen(["A", "B", "C"], lambda a, b: _paar(stufen, a, b), lambda k: rang[k])
    assert gruppen == [["B", "C"]]
    assert ("A", "B") in rest or ("B", "A") in rest      # das dritte bleibt, als Stufe-3-Paar (Bruecke)


def test_echte_dreiergruppe():
    stufen = {("A", "B"): 2, ("B", "C"): 2, ("A", "C"): 2}
    gruppen, rest = ad.cliquen(["A", "B", "C"], lambda a, b: _paar(stufen, a, b), {"A": 3, "B": 2, "C": 1}.get)
    assert gruppen == [["A", "B", "C"]] and not rest


def test_vollvergleich_gleich_kandidatensuche():
    bestand = {
        "d1": doppelscan(1), "d2": doppelscan(2), "d3": doppelscan(3),
        "betrag": merkmal(GEGEN["betrag"]), "nummer": merkmal(GEGEN["nummer"]),
        "april": merkmal(ORIGINAL.replace("14. März", "14. April"), {"datum": "20240414"}),
        "ohne": merkmal(ORIGINAL, {"absender": ""}),
        "fremd1": merkmal("Seeblick Versicherung Police 7781 Hausrat erneuert ab Januar.",
                          {"absender": "Seeblick Versicherung", "datum": "20230105"}),
        "fremd2": merkmal("Gemeinde Musterdorf Steuerbezug Rate zwei, faellig im Juni, Betrag CHF 900.00.",
                          {"absender": "Gemeinde Musterdorf", "datum": "20230601"}),
        "fremd3": merkmal("Bibliothek Musterdorf: Ihre Ausleihe ist bereit zur Abholung am Schalter.",
                          {"absender": "Bibliothek", "datum": "20220301"}),
        "gleicherTag": merkmal("Zirkonwerk Lindenau AG Lieferschein 55 fuer Schrauben und Muttern, Lager 3.",
                               {"datum": "20240314"}),
        "fremd4": merkmal("Kinderturnen Musterdorf, Elternbrief zum Sommerlager am See.",
                          {"absender": "Turnverein", "datum": "20240601"}),
    }
    namen = sorted(bestand)
    voll = {(a, b) for i, a in enumerate(namen) for b in namen[i + 1:]
            if ad.stufe(bestand[a], bestand[b])[0] is not None}
    kandidaten = {tuple(sorted(p)) for p in ad.kandidaten(bestand)
                  if ad.stufe(bestand[p[0]], bestand[p[1]])[0] is not None}
    assert voll and kandidaten == voll
    assert ("d1", "d2") in voll and ("fremd1", "fremd2") not in voll


# --- Task 3: besseres Exemplar ------------------------------------------------------------------------------------

def _x(m: dict, pfad: str) -> dict:
    return {"merkmal": m, "pfad": pfad}


def test_besseres_stufenfolge():
    voll = merkmal(ORIGINAL, seiten=2, urteil="schlecht")
    halb = merkmal(ORIGINAL, seiten=1, urteil="sauber")
    behalten, _ = ad.besseres(_x(voll, f"{BANK}/a.pdf"), _x(halb, f"{BANK}/b.pdf"))
    assert behalten == 0                                   # vollstaendiger vor besserer Wortqualitaet
    farbig = merkmal(ORIGINAL, bildinfo=[(3, 1000)])
    grau = merkmal(ORIGINAL, bildinfo=[(2, 1000)])
    assert ad.besseres(_x(grau, f"{BANK}/a.pdf"), _x(farbig, f"{BANK}/b.pdf"))[0] == 1
    sauber, schlecht = merkmal(ORIGINAL, urteil="sauber"), merkmal(ORIGINAL, urteil="schlecht")
    assert ad.besseres(_x(schlecht, f"{BANK}/a.pdf"), _x(sauber, f"{BANK}/b.pdf"))[0] == 1
    gleich = merkmal(ORIGINAL)
    assert ad.besseres(_x(gleich, f"{BANK}/_unsicher/a.pdf"), _x(gleich, f"{WOHNEN}/b.pdf"))[0] == 1
    # 03-05g: alter Sonderordner und Nacharbeit mit Grund gleich schlecht, `_neu-einlesen` dazwischen (SOLL 7).
    assert ad.besseres(_x(gleich, "98_Unklar/unsicher/a.pdf"), _x(gleich, f"{BANK}/_neu-einlesen/b.pdf"))[0] == 1
    assert ad.besseres(_x(gleich, f"{BANK}/_nicht-erkannt/a.pdf"), _x(gleich, f"{BANK}/_neu-einlesen/b.pdf"))[0] == 1


def test_widerspruch_beide_bleiben():
    farbig = merkmal(ORIGINAL, bildinfo=[(3, 1000)])
    gross_grau = merkmal(ORIGINAL, bildinfo=[(2, 4000)])
    behalten, gruende = ad.besseres(_x(farbig, f"{BANK}/a.pdf"), _x(gross_grau, f"{BANK}/b.pdf"))
    assert behalten is None and "widerspruechlich" in gruende


# --- Task 1: Tracer, Schalter, Seite -------------------------------------------------------------------------------

def _anlegen(ort: Ort, rel: str, text: str, bild: Image.Image, felder: dict | None = None) -> str:
    """PDF, Stand, Text und Seitenbild wie nach `aufbereiten`; Felder wie aus einem Benennungs-Vorschlag."""
    datei = ort.wurzel / rel
    datei.parent.mkdir(parents=True, exist_ok=True)
    pdf(datei, bild.convert("RGB"))
    ordner = ort.wurzel / rel.split("/", 1)[0]
    with auf.arbeitsort(ordner, ort.bereich):
        for name in auf.UNTERORDNER:
            auf._privater_ordner(ort.bereich / name)
        sha = auf.sha256_von(datei)
        eintrag = auf._neuer_eintrag(ordner, datei)
        seite = auf.Seite(nr=1, art="text", woerter=120, text=text, lesung="vision", bild=bild.convert("RGB"))
        auf._speichere(ort.bereich, sha, eintrag, [seite])
        eintrag.update({"gruppe": "lesbar", "offen": "", "urteil": "sauber", "einteilung": "dokument",
                        "schrift": "gedruckt"})
        gesamt = auf.lade_stand(ordner)
        gesamt["dokumente"][sha] = eintrag
        auf.sichere_stand(ordner, gesamt)
    ort.felder[sha] = {"absender": FIRMA, "datum": "20240314", **(felder or {})}
    return sha


def _felder(ort: Ort) -> None:
    """Felder je Inhalt sammeln; `_schreibe_felder` legt sie als Ereignis `felder` ans Dokument (03-05c)."""
    ort.felder = {}


def _schreibe_felder(ort: Ort) -> None:
    """Je Exemplar mit gesammelten Feldern ein Ereignis `felder`, wie es `vorschlag` schreibt (ohne Vorschlag)."""
    um.binde_umzug(um._arbeit(ort.umzug), ort.wurzel)
    um.inventar(ort.wurzel, ort.umzug)
    ae.nachtragen(ort.bereich, ort.umzug)
    sicht = ae.Sicht(ae.lies(ort.bereich)[0])
    with ae.Schreiber(ort.bereich, ort.bereich.name, "test") as s:
        for x in sicht.aktuelle():
            if x["sha256"] in ort.felder:
                s.schreibe("felder", {"dokument": sicht.dokument(x["exemplar"]), "exemplar": x["exemplar"],
                                      "sha256": x["sha256"], "felder": ort.felder[x["sha256"]], "quelle": "modell",
                                      "vorschlag": None, "gruppe": None})


@pytest.fixture
def zwei(ort):
    _felder(ort)
    (ort.wurzel / WOHNEN).mkdir()
    papier = zeilen_von(ORIGINAL)
    ort.a = _anlegen(ort, f"{BANK}/scan_0001.pdf", gelesen(1), seitenbild(papier, rauschen=300, saat=1))
    ort.b = _anlegen(ort, f"{WOHNEN}/scan_0002.pdf", gelesen(2), seitenbild(papier, (4, 3), rauschen=300, saat=2))
    _schreibe_felder(ort)
    return ort


def test_merkmal_liest_felder_aus_ereignis(zwei):
    """Absender und Datum der Merkmale kommen aus dem Ereignis `felder` am Dokument, nicht aus Vorschlagsdateien."""
    ort = zwei
    assert not (ort.bereich / aa.VORSCHLAEGE).exists()
    assert ort.main("doppelte", str(ort.wurzel)) == 0
    merk = {e["daten"]["sha256"]: e["daten"]["merkmal"] for e in ort.ereignisse("merkmal")}
    assert merk[ort.a]["absender"] and merk[ort.a]["absender"] == merk[ort.b]["absender"]
    assert ad.felder_je_inhalt(ae.lies(ort.bereich)[0])[ort.a]["absender"] == FIRMA


def _nur_zahlen(text: str) -> None:
    for verboten in (GEHEIM, "Zirkonwerk", "scan_0001", "Mirella", "Wohnen"):
        assert verboten not in text, verboten


def test_tracer_zwei_ordner_nur_bericht(zwei, capsys):
    """03-05o: `doppelte` ist nur noch Bericht (Seite, Zahlen); weggeraeumt wird im `durchlauf`."""
    ort = zwei
    vorher = _zustand(ort.wurzel)
    assert ort.main("doppelte", str(ort.wurzel)) == 0
    aus = capsys.readouterr().out
    _nur_zahlen(aus)
    assert "nur Bericht" in aus and "Schalter" not in aus
    assert _zustand(ort.wurzel) == vorher
    merk = ort.ereignisse("merkmal")
    assert {e["daten"]["sha256"] for e in merk} == {ort.a, ort.b}
    assert all(e["daten"]["fassung"] == ad.MERKMAL_FASSUNG for e in merk)
    roh = b"".join(p.read_bytes() for p in (ort.bereich / "ereignisse").glob("*.jsonl"))
    for wort in (b"Lieferung", b"Mirella", b"Fichtenweg", b"448812"):
        assert wort not in roh
    assert not (ort.bereich / aa.VORSCHLAEGE).exists() or not list((ort.bereich / aa.VORSCHLAEGE).glob("*.json"))
    seite = ort.bereich / "doppelte.html"
    assert stat.S_IMODE(seite.stat().st_mode) == 0o600
    html_ = seite.read_text(encoding="utf-8")
    assert "default-src 'none'" in html_ and "<script" not in html_ and "http" not in html_.replace(
        "http-equiv", "")
    assert "Nur Bericht" in html_ and "bleibt" in html_ and "Stufe 2" in html_


def _alter_vorschlag(ort) -> Path:
    """Ein Vorschlag der Art `doppelte` wie vor 03-05o (inhaltsgleiche ins Archiv)."""
    sicht = ae.Sicht(ae.lies(ort.bereich)[0])
    x, b = sicht.an(f"{BANK}/scan_0001.pdf"), sicht.an(f"{WOHNEN}/scan_0002.pdf")
    neu = f"99_Archiv/doppelt-inhalt/{x['pfad']}"
    return aa.schreibe_vorschlag(ort.bereich, {
        "schema": aa.SCHEMA_VORSCHLAG, "art": "doppelte", "wurzel": str(ort.wurzel), "wurzel_id": ort.bereich.name,
        "umfang": sorted({BANK, WOHNEN, "99_Archiv"}), "codestand": ae.codestand(), "modell": "",
        "erstellt_ns": 1, "inventar_ereignis": None, "kennzahl": None,
        "gruppen": [{"id": "a" * 32, "art": "doppelt_inhalt",
                     "behalten": {"exemplar": b["exemplar"], "sha256": b["sha256"], "pfad": b["pfad"]},
                     "schritte": [{"op": "verschiebe", "exemplar": x["exemplar"], "alt": x["pfad"], "neu": neu,
                                   "sha256": x["sha256"], "groesse": int(x["groesse"]), "grund": "doppelt_inhalt",
                                   "zusatz": {"behalten": b["pfad"]}}],
                     "soll": [{"pfad": neu, "sha256": x["sha256"]}, {"pfad": b["pfad"], "sha256": b["sha256"]}],
                     "nicht_mehr": [{"pfad": x["pfad"]}]}]})


@pytest.mark.parametrize("schalter", [False, True])
def test_vorschlag_doppelte_abgewiesen(zwei, capsys, schalter):
    ort = zwei
    if schalter:
        liste = Path(af.FREIGABE)
        liste.write_text(liste.read_text(encoding="utf-8") + "doppelte_archivieren: true\n", encoding="utf-8")
    datei = _alter_vorschlag(ort)
    vorher = _zustand(ort.wurzel)
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere())) == 2
    assert "Vorschlagsart doppelte entfaellt" in capsys.readouterr().out
    assert _zustand(ort.wurzel) == vorher
    assert not list(ort.umzug.glob("journal-*.jsonl"))


def test_schalter_entfaellt(zwei, capsys):
    ort = zwei
    liste = Path(af.FREIGABE)
    liste.write_text(liste.read_text(encoding="utf-8") + "doppelte_archivieren: true\n", encoding="utf-8")
    vorher = _zustand(ort.wurzel)
    assert ort.main("doppelte", str(ort.wurzel)) == 0
    aus = capsys.readouterr().out
    assert "Hinweis: Schalter doppelte_archivieren entfaellt" in aus
    assert _zustand(ort.wurzel) == vorher
    assert not (ort.bereich / aa.VORSCHLAEGE).exists() or not list((ort.bereich / aa.VORSCHLAEGE).glob("*.json"))
    assert not hasattr(af, "archivieren_erlaubt")
    for wert in ("true", "false", "1"):
        liste.write_text(f"freigegeben: []\ndoppelte_archivieren: {wert}\n", encoding="utf-8")
        assert af.schalter_doppelte_vorhanden(liste) is True
    liste.write_text("freigegeben: []\n", encoding="utf-8")
    assert af.schalter_doppelte_vorhanden(liste) is False


def test_merkmal_neu_wenn_eingabe_neuer(zwei):
    ort = zwei
    assert ort.main("doppelte", str(ort.wurzel)) == 0
    assert len(ort.ereignisse("merkmal")) == 2
    assert ort.main("doppelte", str(ort.wurzel)) == 0
    assert len(ort.ereignisse("merkmal")) == 2              # nichts Neueres: kein neues Merkmal
    with ae.Schreiber(ort.bereich, ort.bereich.name, "test") as s:
        s.schreibe("stufe", {"sha256": ort.a, "stufe": "lesen", "ergebnis": "gelesen", "eingaben": {}})
    assert ort.main("doppelte", str(ort.wurzel)) == 0
    merk = ort.ereignisse("merkmal")
    assert len(merk) == 3 and merk[-1]["daten"]["sha256"] == ort.a
    assert merk[-1]["daten"]["eingaben"]["lesen"]


def test_stufe_3_ueber_zwei_ordner_nichts_bewegt(ort, capsys):
    _felder(ort)
    (ort.wurzel / WOHNEN).mkdir()
    rechnung = ORIGINAL
    mahnung = ORIGINAL.replace("Rechnung Nr.", "Mahnung zu Rechnung Nr.").replace(
        "Wir danken", "Leider haben wir noch keine Zahlung erhalten. Wir danken")
    _anlegen(ort, f"{BANK}/scan_0001.pdf", rechnung, seitenbild(zeilen_von(rechnung)))
    _anlegen(ort, f"{WOHNEN}/scan_0002.pdf", mahnung, seitenbild(zeilen_von(mahnung)), {"datum": "20240420"})
    _schreibe_felder(ort)
    vorher = _zustand(ort.wurzel)
    assert ort.main("doppelte", str(ort.wurzel)) == 0
    _nur_zahlen(capsys.readouterr().out)
    assert _zustand(ort.wurzel) == vorher
    assert not (ort.bereich / aa.VORSCHLAEGE).exists() or not list((ort.bereich / aa.VORSCHLAEGE).glob("*.json"))
    assert [e["daten"]["art"] for e in ort.ereignisse("beziehung")] == ["aehnlich"]
    html_ = (ort.bereich / "doppelte.html").read_text(encoding="utf-8")
    assert "Stufe 3" in html_ and "scan_0002.pdf" in html_


def test_seite_zeigt_stufe_1(zwei):
    ort = zwei
    roh = (ort.wurzel / BANK / "scan_0001.pdf").read_bytes()
    (ort.wurzel / BANK / "kopie.pdf").write_bytes(roh)           # bytegleich, noch nicht archiviert
    assert ort.main("doppelte", str(ort.wurzel)) == 0
    html_ = (ort.bereich / "doppelte.html").read_text(encoding="utf-8")
    assert "Stufe 1" in html_ and "kopie.pdf" in html_
    assert os.stat(ort.bereich / "doppelte.html").st_mode & 0o077 == 0
