"""Probe-Benennung (Plan 02-14). Nur erfundene Dateien und Bilder; das Modell ist ersetzt."""

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess

import pytest
from PIL import Image

import lokal_aufbereiten as auf
import lokal_probe as probe

GEHEIM = "Geheimname-Xylophon"
ANTWORT = {"was_ist_es": "Rechnung", "gruppe": "korrespondenz", "absender": "Talblick Energie AG",
           "titel": "Heizkosten Winter", "person": "", "datum": "2025-01-12", "zeitraum": ""}


@pytest.fixture(autouse=True)
def modell(monkeypatch):
    """Ersetzt die einzige Netzstelle."""
    class Ersatz:
        da = True
        antwort = dict(ANTWORT)
        pruefung = {**{k: "ja" for k in probe.PRUEFBAR}, "datum_besser": "", "zeitraum_besser": ""}

        def __init__(self):
            self.aufrufe = []

        def __call__(self, pfad, koerper, frist):
            if not self.da:
                raise ConnectionRefusedError
            if pfad == "/api/tags":
                return {"models": [{"name": auf.MODELL}]}
            self.aufrufe.append(koerper)
            wert = self.pruefung if "ja" in json.dumps(koerper["format"]) else self.antwort
            if wert is None:
                raise TimeoutError(GEHEIM)
            return {"message": {"content": wert if isinstance(wert, str) else json.dumps(wert)}, "done_reason": "stop"}

    ersatz = Ersatz()
    monkeypatch.setattr(auf, "_http", ersatz)
    return ersatz


def _lege_an(ordner, dokumente):
    """Erfundener Stand: je (Pfad, Felder) eine Datei, zwei aufrechte Seitenbilder, Text und Vorschau."""
    ziel = auf.ausgabe_ordner(ordner)
    for teil in ("bilder", "text", "vorschau"):
        (ziel / teil).mkdir(parents=True, exist_ok=True)
    stand = {"schema": auf.SCHEMA_STAND, "dokumente": {}}
    for pfad, felder in dokumente:
        datei = ordner / pfad
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_bytes(f"erfunden {pfad}".encode())
        sha = hashlib.sha256(datei.read_bytes()).hexdigest()
        seiten = []
        for nr, (art, woerter) in enumerate((("leer", 0), ("wenig_text", 6), ("text", 40), ("text", 80)), 1):
            bild = "" if art == "leer" else f"bilder/{sha}-{nr}.jpg"
            if bild:
                Image.new("RGB", (40 + nr, 60), "white").save(ziel / bild)
            seiten.append({"nr": nr, "art": art, "woerter": woerter, "bild": bild})
        (ziel / "text" / f"{sha}.txt").write_text(f"\fSeite zwei\f{GEHEIM} Seite drei\fSeite vier", encoding="utf-8")
        Image.new("RGB", (40, 60), "white").save(ziel / "vorschau" / f"{sha}.jpg")
        stand["dokumente"][sha] = {"pfad": pfad, "gruppe": "lesbar", "offen": "", "einteilung": "dokument",
                                   "schrift": "gedruckt", "urteil": "sauber", "seiten": seiten, **felder}
    auf.sichere_stand(ordner, stand)


@pytest.fixture
def ordner(tmp_path):
    ziel = tmp_path / "eingang"
    ziel.mkdir()
    return ziel


def _viele(je=15):
    return [(f"{quelle}/{GEHEIM}-{i}.pdf", {}) for quelle in probe.QUELLEN for i in range(je)]


def _ergebnis(ordner):
    dateien = probe._ergebnisdateien(auf.ausgabe_ordner(ordner) / "probe")
    return json.loads(dateien[-1].read_text())["eintraege"]


# --- Auswahl ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("felder", "erwartet"), [
    ({}, True),
    ({"urteil": "schlecht"}, True),                                  # Schrift bestimmt und gedruckt
    ({"schrift": "handschrift"}, False),
    ({"schrift": "gemischt"}, False),
    ({"gruppe": "handschrift", "schrift": "gedruckt"}, False),
    ({"schrift": "", "urteil": "brauchbar"}, True),
    ({"schrift": "", "urteil": "schlecht"}, False),
    ({"schrift": "nicht_bestimmbar", "urteil": "sauber"}, True),
    ({"einteilung": "sonstiges"}, False),
    ({"einteilung": "unklar"}, False),
    ({"urteil": "ohne_text"}, False),
    ({"offen": "einteilen"}, False),
    ({"gruppe": "fehler"}, False),
])
def test_passt(felder, erwartet):
    grund = {"gruppe": "lesbar", "offen": "", "einteilung": "dokument", "schrift": "gedruckt", "urteil": "sauber"}
    assert probe.passt({**grund, **felder}) is erwartet


def test_je_zur_haelfte_mit_festem_seed(ordner):
    _lege_an(ordner, [*_viele(), ("anderswo/scan_1.pdf", {}), ("scan_2.pdf", {}), ("neu.pdf", {}),
                      ("neu/hand.pdf", {"schrift": "handschrift"})])
    wahl, zahlen = probe.ziehe(ordner, 20, 1)
    assert (zahlen["passend_neu"], zahlen["passend_nicht-erkannt"]) == (15, 15)
    assert [q for q, _, _ in wahl] == ["neu"] * 10 + ["nicht-erkannt"] * 10
    assert len({sha for _, sha, _ in wahl}) == 20
    assert all(pdf.relative_to(ordner).parts[0] == quelle for quelle, _, pdf in wahl)
    assert probe.ziehe(ordner, 20, 1)[0] == wahl and probe.ziehe(ordner, 20, 2)[0] != wahl
    assert [q for q, _, _ in probe.ziehe(ordner, 5, 1)[0]] == ["neu"] * 3 + ["nicht-erkannt"] * 2


def test_zu_wenige_in_einer_quelle_wird_nicht_aufgefuellt(ordner):
    _lege_an(ordner, [*[(f"neu/{i}.pdf", {}) for i in range(15)], ("nicht-erkannt/a.pdf", {})])
    wahl, zahlen = probe.ziehe(ordner, 20, 1)
    assert (len(wahl), zahlen["gezogen_neu"], zahlen["gezogen_nicht-erkannt"]) == (11, 10, 1)


def test_nicht_mehr_vorhandene_werden_nicht_gezogen(ordner):
    _lege_an(ordner, [("neu/a.pdf", {}), ("neu/b.pdf", {})])
    (ordner / "neu" / "a.pdf").unlink()
    assert [pdf.name for _, _, pdf in probe.ziehe(ordner, 20, 1)[0]] == ["b.pdf"]


# --- Name ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("geliefert", "teil"), [
    ("2025-01-12", "20250112"), ("2025-01", "202501"), ("1952", "1952"), ("12.1.2025", "20250112"),
    ("3.2025", "202503"), ("Sommer 1987", "Sommer 1987"), ("2031-13-40", "20311340"), 
    ("12. Auqust 2026", "20260812"), ("3 maggio 2025", "20250503"),
    ("unbekannt", ""), (None, ""),
])
def test_datum_so_genau_wie_geliefert(geliefert, teil):
    assert probe.datum_teil(geliefert) == teil


@pytest.mark.parametrize(("felder", "name"), [
    (dict(ANTWORT, datum="20250112"), "Talblick-Energie-AG-Rechnung-Heizkosten-Winter-20250112.pdf"),
    ({"gruppe": "erinnerung", "was_ist_es": "Geburtstagskarte", "titel": "", "person": "Müller",
      "absender": "Kartenverlag", "datum": "1987"}, "Geburtstagskarte-Mueller-1987.pdf"),
    ({"gruppe": "korrespondenz", "was_ist_es": "Rechnung", "titel": "Rechnung Strom"}, "Rechnung-Strom.pdf"),
    ({"gruppe": "sonstiges", "absender": "Amt", "was_ist_es": "Amt", "titel": ""}, "Amt.pdf"),
    ({"gruppe": "korrespondenz", "datum": "20250112"}, ""),
    ({"gruppe": "nichts_erkennbar", "was_ist_es": "Foto"}, ""),
])
def test_baue_name(felder, name):
    assert probe.baue_name(felder) == name


def test_die_antwort_gilt_ohne_abgleich_mit_dem_text(modell):
    modell.antwort = dict(ANTWORT, absender="Steht Nirgends GmbH", datum="1801-01-01")
    ergebnis = probe.benenne(["bild"], "ganz anderer Text " * 30)   # genug lesbar
    assert ergebnis["name"] == "Steht-Nirgends-GmbH-Rechnung-Heizkosten-Winter-18010101.pdf"


@pytest.mark.parametrize(("urteil", "fehlt"), [("nein", True), ("unsicher", False), ("ja", False)])
def test_zweiter_blick_nur_nein_streicht(modell, urteil, fehlt):
    modell.pruefung = {**modell.pruefung, "absender": urteil}
    ergebnis = probe.benenne(["bild"], "text")
    assert ergebnis["name"].startswith("Rechnung") is fehlt
    assert ergebnis["gestrichen"] == (["absender"] if fehlt else []) and len(modell.aufrufe) == 2
    assert modell.aufrufe[1]["messages"][0]["images"] == ["bild"]


def test_ausfall_des_zweiten_blicks_streicht_nichts(modell):
    modell.pruefung = None
    ergebnis = probe.benenne(["bild"], "text")
    assert ergebnis["status"] == "benannt" and not ergebnis["zweiter_blick"] and ergebnis["gestrichen"] == []


@pytest.mark.parametrize("antwort", [None, "kein json", "[1]", {"gruppe": "etwas"}])
def test_unbrauchbare_antwort_ist_ein_fehler(modell, antwort):
    modell.antwort = antwort
    assert probe.benenne(["bild"], "")["status"] == "fehler"


# --- ganzer Lauf -----------------------------------------------------------------------------------------------

def test_lauf_schreibt_json_und_seite_ohne_etwas_zu_aendern(ordner, modell, capsys):
    _lege_an(ordner, _viele())
    ziel = auf.ausgabe_ordner(ordner)
    vorher = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in [*ordner.rglob("*.pdf"), ziel / "stand.json"]}
    alt = os.umask(0)
    try:
        assert probe.main([str(ordner)]) == 0
    finally:
        os.umask(alt)
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in vorher} == vorher
    assert sorted(p.name for p in ordner.parent.iterdir()) == ["aufbereitet", "eingang"]
    zeilen = _ergebnis(ordner)
    assert [z["nr"] for z in zeilen] == list(range(1, 21)) and len(modell.aufrufe) == 40
    ordner_probe = ziel / "probe"
    assert stat.S_IMODE(ordner_probe.stat().st_mode) == 0o700
    assert len(list(ordner_probe.iterdir())) == 2
    assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in ordner_probe.iterdir())
    aus = capsys.readouterr().out
    assert "gezogen_neu=10" in aus and "benannt=20 ohne_namen=0 unlesbar=0 fehler=0" in aus
    assert "Sekunden je Dokument" in aus
    for wort in (GEHEIM, "Talblick", ".pdf", str(ordner)):
        assert wort not in aus
    seite = (ordner_probe / "probe.html").read_text(encoding="utf-8")
    assert seite.count("<tr><td>") == 20 and seite.count("<script") == 1 and "http://" not in seite
    assert "default-src 'none'" in seite and "Seite 2 von 4" in seite
    assert f'src="../bilder/{zeilen[0]["sha256"]}-2.jpg"' in seite
    assert f'href="../../eingang/{zeilen[0]["pfad"]}"' in seite


def test_modell_bekommt_erste_und_beste_weitere_seite_und_den_text_in_folge(ordner, modell):
    _lege_an(ordner, [("neu/a.pdf", {})])
    probe.probe_lauf(ordner, 2)
    erster = modell.aufrufe[0]
    assert erster["model"] == "gemma4:12b-it-qat" and erster["format"]["required"] == list(probe.FELDER)
    nachricht = erster["messages"][0]
    assert len(nachricht["images"]) == 2 and GEHEIM in nachricht["content"]
    import base64
    import io

    breiten = [Image.open(io.BytesIO(base64.b64decode(b))).width for b in nachricht["images"]]
    # Seite 1 ist leer: die erste Textseite (2) und die beste weitere (4).
    assert breiten == [42, 44]
    inhalt = nachricht["content"]
    assert inhalt.index("Seite zwei") < inhalt.index("Seite drei") < inhalt.index("Seite vier")


def test_html_wird_escaped(ordner, modell):
    _lege_an(ordner, [('neu/a "<b>&.pdf', {})])
    modell.antwort = dict(ANTWORT, absender="<script>x</script>")
    probe.probe_lauf(ordner, 2)
    seite = (auf.ausgabe_ordner(ordner) / "probe" / "probe.html").read_text(encoding="utf-8")
    assert seite.count("<script") == 1 and "<script>x" not in seite and "<b>&" not in seite
    assert "%3Cb%3E%26.pdf" in seite


def test_ohne_gemma_wird_nichts_geschrieben(ordner, modell, capsys):
    _lege_an(ordner, [("neu/a.pdf", {})])
    modell.da = False
    assert probe.main([str(ordner)]) == 2
    assert "nicht erreichbar" in capsys.readouterr().out
    assert not (auf.ausgabe_ordner(ordner) / "probe").exists()


def test_fehler_je_dokument_und_abbruch_ohne_namen(ordner, modell, monkeypatch, capsys):
    _lege_an(ordner, _viele(3))

    def kaputt(*args):
        raise RuntimeError(GEHEIM)

    monkeypatch.setattr(probe, "unterlagen", kaputt)
    assert probe.main([str(ordner)]) == 0
    aus = capsys.readouterr().out
    assert "fehler=6" in aus and GEHEIM not in aus
    assert {z["fehler"] for z in _ergebnis(ordner)} == {"RuntimeError"}
    monkeypatch.setattr(probe, "probe_lauf", kaputt)
    assert probe.main([str(ordner)]) == 1
    assert capsys.readouterr().out == "Abbruch: RuntimeError\n"


def test_zweiter_lauf_ueberschreibt_kein_ergebnis(ordner):
    _lege_an(ordner, [("neu/a.pdf", {})])
    probe.probe_lauf(ordner, 2)
    probe.probe_lauf(ordner, 2)
    assert len(list((auf.ausgabe_ordner(ordner) / "probe").glob("probe-*.json"))) == 2


# --- Haekchen und Kopieren --------------------------------------------------------------------------------------

def _seite(ordner):
    return (auf.ausgabe_ordner(ordner) / "probe" / "probe.html").read_text(encoding="utf-8")


def _skript(seite):
    return seite.split("<script>")[1].split("</script>")[0]


def test_seite_hat_haekchen_je_zeile_und_nur_das_erlaubte_skript(ordner):
    import base64

    _lege_an(ordner, _viele(3))
    probe.probe_lauf(ordner, 6)
    seite = _seite(ordner)
    for nr in range(1, 7):
        assert f'data-art="gut" data-nr="{nr}"' in seite and f'data-art="datum" data-nr="{nr}"' in seite
    assert 'data-von="6"' in seite and "Ergebnis kopieren" in seite and "Datum fehlt oder falsch" in seite
    erlaubt = base64.b64encode(hashlib.sha256(_skript(seite).encode()).digest()).decode()
    assert f"script-src 'sha256-{erlaubt}'" in seite
    assert seite.count("'unsafe-inline'") == 1                     # nur fuer den Stil, nie fuer Skripte
    skript = _skript(seite)
    for verboten in ("localStorage", "sessionStorage", "cookie", "fetch(", "XMLHttpRequest", "sendBeacon",
                     "http", "innerHTML", "innerText", "src=", "import("):
        assert verboten not in skript, verboten
    assert " onclick=" not in seite and "<script src" not in seite and "<form" not in seite


@pytest.mark.skipif(not shutil.which("node"), reason="node fehlt")
@pytest.mark.parametrize("zwischenablage", ["gelingt", "verweigert", "fehlt"])
def test_kopiert_werden_nur_zeit_und_nummern(ordner, tmp_path, zwischenablage):
    """Das echte Skript der Seite laeuft in node gegen eine nachgebaute Seite."""
    _lege_an(ordner, _viele(3))
    probe.probe_lauf(ordner, 6)
    seite = _seite(ordner)
    zeit = re.search(r'data-zeit="([^"]+)"', seite)[1]
    haken = [(art, nr) for art, nr in re.findall(r'data-art="(\w+)" data-nr="(\d+)"', seite)]
    an = {("gut", "1"), ("gut", "3"), ("gut", "4"), ("datum", "2"), ("datum", "5")}
    umgebung = f"""
const haken = {json.dumps(haken)}.map(([art, nr]) => ({{art, checked: {json.dumps(sorted(an))}.some(
  (a) => a[0] === art && a[1] === nr), getAttribute: () => nr}}));
let klick, kopiert = null;
const feld = {{value: '', focus() {{}}, select() {{}}}}, meldung = {{textContent: ''}};
const knopf = {{getAttribute: (n) => (n === 'data-zeit' ? '{zeit}' : '6'),
  addEventListener: (_, f) => {{ klick = f; }}}};
global.document = {{querySelectorAll: (s) => haken.filter((h) => s.includes('"' + h.art + '"')),
  getElementById: (i) => ({{kopieren: knopf, ergebnis: feld, meldung}})[i], execCommand: () => false}};
const modus = '{zwischenablage}';
Object.defineProperty(global, 'navigator', {{configurable: true, value: modus === 'fehlt' ? {{}} : {{clipboard: {{
  writeText: (t) => {{ if (modus === 'gelingt') {{ kopiert = t; return Promise.resolve(); }}
    return Promise.reject(new Error('nein')); }}}}}}}});
{_skript(seite)}
klick();
setTimeout(() => console.log(JSON.stringify([feld.value, kopiert, meldung.textContent])), 5);
"""
    (tmp_path / "lauf.js").write_text(umgebung, encoding="utf-8")
    lauf = subprocess.run(["node", str(tmp_path / "lauf.js")], capture_output=True, text=True, check=True, timeout=30)
    feld, kopiert, meldung = json.loads(lauf.stdout)
    assert feld == f"probe {zeit} | gut: 1 3 4 | datum: 2 5 | von 6"
    assert GEHEIM not in feld and "Talblick" not in feld
    if zwischenablage == "gelingt":
        assert (kopiert, meldung) == (feld, "kopiert")
    else:
        assert kopiert is None and meldung == "bitte das Feld mit Cmd+C kopieren"


def test_befehl_seite_schreibt_aus_der_json_neu_ohne_modell(ordner, modell, capsys):
    _lege_an(ordner, _viele(3))
    probe.probe_lauf(ordner, 6)
    ziel = auf.ausgabe_ordner(ordner) / "probe"
    erwartet = _seite(ordner)
    (ziel / "probe.html").write_text("alte Fassung ohne Haekchen")
    ergebnisse = {p: p.read_bytes() for p in ziel.glob("*.json")}
    modell.da = False
    fragen = len(modell.aufrufe)
    capsys.readouterr()
    assert probe.main(["seite", str(ordner)]) == 0
    assert capsys.readouterr().out == "Seite geschrieben: zeilen=6\n"
    assert _seite(ordner) == erwartet and len(modell.aufrufe) == fragen
    assert {p: p.read_bytes() for p in ziel.glob("*.json")} == ergebnisse
    assert stat.S_IMODE((ziel / "probe.html").stat().st_mode) == 0o600


def test_seite_nimmt_das_neuste_oder_das_genannte_ergebnis(ordner):
    _lege_an(ordner, [("neu/a.pdf", {})])
    ziel = auf.ausgabe_ordner(ordner) / "probe"
    ziel.mkdir()
    for name, zeit in (("probe-20260101-120000.json", "erste"), ("probe-20260101-120000-2.json", "zweite"),
                       ("probe-20260101-120000-10.json", "zehnte"), ("probe-20251231-235959.json", "alt")):
        (ziel / name).write_text(json.dumps({"schema": probe.SCHEMA_ERGEBNIS, "zeit": zeit, "eintraege": []}))
    assert probe.lade_ergebnis(ziel)["zeit"] == "zehnte"
    assert probe.lade_ergebnis(ziel, "probe-20251231-235959.json")["zeit"] == "alt"
    for falsch in ("probe-gibt-es-nicht.json", "../stand.json"):
        with pytest.raises(auf.Abbruch):
            probe.lade_ergebnis(ziel, falsch)


def test_seite_ohne_ergebnis_nennt_nichts(ordner, capsys):
    assert probe.main(["seite", str(ordner)]) == 2
    assert str(ordner) not in capsys.readouterr().out


# --- Datum per Regel ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("seite", "datum"), [
    ("Rechnungsdatum: 12.01.2025", "20250112"),
    ("Ausstellungsdatum 3. Februar 2025", "20250203"),
    ("Datum: 2025-03-04", "20250304"),
    ("Datum\n12.1.2025", "20250112"),
    ("Musterdorf, den 5. März 2025", "20250305"),
    ("9999 Musterdorf, den 05.03.2025", "20250305"),
    ("St. Gallen, 1. Mai 2025", "20250501"),
    ("Genève, le 1er juin 2025", "20250601"),
    ("Lugano, il 2 maggio 2025", "20250502"),
    ("Rechnungsdatum 12.01.2025\nZahlbar bis 11.02.2025\nDatum 13.01.2025", "20250112"),
    # Nie: Perioden, Fristen, Faelligkeit, Geburt, Tod
    ("Leistung vom 01.01.2025 bis 31.01.2025", ""),
    ("Datum: 01.01.2025 - 31.01.2025\nAbrechnung", "20250101"),
    ("Musterdorf, 01.01.2025 - 31.01.2025", ""),
    ("Zahlbar bis: Datum 11.02.2025", ""),
    ("Fälligkeitsdatum 11.02.2025", ""),
    ("fällig am 11.02.2025", ""),
    ("Zahlbar bis\nDatum 11.02.2025", ""),
    ("Geburtsdatum: 03.04.1980", ""),
    ("geboren in Musterdorf, den 3. April 1980", ""),
    ("gestorben: Datum 3.4.1990", ""),
    ("Datum der Geburt 3.4.1980", ""),
    ("Gültig bis Datum 3.4.2030", ""),
    ("Lieferdatum 4.4.2025", ""),
    ("Datum Ihres Schreibens: 2.2.2025", ""),
    ("Ihr Schreiben, Datum: 2.2.2025", ""),
    ("Votre lettre, date 2.2.2025", ""),
    # Unbeschriftet oder unsicher
    ("Wir trafen uns am 12.01.2025 in Musterdorf", ""),
    ("Datum: 31.02.2025", ""),
    ("Datum: 12.01.2025\nDatum: 13.01.2025", ""),                              # widerspruechlich
    ("Datum: 12.01.2025\nDatum: 12.01.2025", "20250112"),
    ("Rechnungsdatum: 12.01.2025\nMusterdorf, den 20.01.2025", "20250112"),   # die Beschriftung geht vor
])
def test_datum_nach_regel(seite, datum):
    assert probe.datum_nach_regel([seite]) == datum


def test_ort_und_datum_ohne_den_nur_im_kopf_und_nur_erste_seiten():
    # 03-05x: Kopf bis Zeile 28 (G1 `kopf_zeile_15_19`+`_20_29`=3), die einzige Ortszeile hat Rang 5 (G1
    # `kopf_einzige_ortszeile`=3); ausgeschlossen bleibt «Ort, Datum» ab Zeile 29 neben einer zweiten Ortszeile.
    fuell = "\n".join(f"Zeile {i}" for i in range(30))
    assert probe.datum_nach_regel([f"{fuell}\nMusterdorf, 5.3.2025\nBeispielhausen, 6.3.2025"]) == ""
    assert probe.datum_nach_regel([f"{fuell}\nMusterdorf, den 5.3.2025"]) == "20250305"
    assert probe.datum_nach_regel(["", "nur Text", "Datum 5.3.2025"]) == "20250305"   # leere Seiten zaehlen nicht
    assert probe.datum_nach_regel(["Text", "mehr Text", "Datum 5.3.2025"]) == ""


def test_regel_gilt_vor_dem_modell_und_wird_nicht_geprueft(modell):
    modell.antwort = dict(ANTWORT, datum="1980-04-03")
    modell.pruefung = {**modell.pruefung, "datum": "nein", "datum_besser": "1999-01-01"}
    ergebnis = probe.benenne(["bild"], "t", ["Rechnungsdatum: 12.01.2025"])
    assert (ergebnis["felder"]["datum"], ergebnis["datum_weg"], ergebnis["datum_modell"]) == (
        "20250112", "regel", "19800403")
    assert ergebnis["name"].endswith("-20250112.pdf") and ergebnis["gestrichen"] == []
    assert "\ndatum: \nzeitraum:" in modell.aufrufe[1]["messages"][0]["content"]        # ohne Wert zur Pruefung


@pytest.mark.parametrize(("urteil", "besser", "datum", "weg"), [
    ("nein", "", "20250112", "modell"),                     # nur «nein»: das Datum bleibt
    ("nein", "unbekannt", "20250112", "modell"),
    ("nein", "kein Datum sichtbar", "20250112", "modell"),
    ("nein", "2025-01-12", "20250112", "modell"),           # derselbe Wert
    ("nein", "12.02.2025", "20250212", "zweiter_blick"),
    ("nein", "2024", "2024", "zweiter_blick"),
    ("ja", "2025-02-12", "20250112", "modell"),
    ("unsicher", "2025-02-12", "20250112", "modell"),
])
def test_zweiter_blick_ersetzt_ein_datum_nur_durch_ein_anderes(modell, urteil, besser, datum, weg):
    modell.pruefung = {**modell.pruefung, "datum": urteil, "datum_besser": besser}
    ergebnis = probe.benenne(["bild"], "t", ["ohne Beschriftung"])
    assert (ergebnis["felder"]["datum"], ergebnis["datum_weg"], ergebnis["datum_modell"]) == (datum, weg, "20250112")
    assert ergebnis["name"].endswith(f"-{datum}.pdf") and "datum" not in ergebnis["gestrichen"]
    assert "datum_besser" in modell.aufrufe[1]["format"]["required"]


def test_ohne_datum_kein_weg(modell):
    modell.antwort = dict(ANTWORT, datum="")
    modell.pruefung = {**modell.pruefung, "datum": "nein", "datum_besser": "2025-02-12"}
    ergebnis = probe.benenne(["bild"], "t", [])
    assert (ergebnis["felder"]["datum"], ergebnis["datum_weg"]) == ("", "")   # nichts nachgetragen


def test_nur_ein_regeldatum_ergibt_keinen_namen_und_keinen_zweiten_blick(modell):
    modell.antwort = {"was_ist_es": "", "gruppe": "korrespondenz", "absender": "", "titel": "", "person": "",
                      "datum": ""}
    ergebnis = probe.benenne(["bild"], "t", ["Datum 5.3.2025"])
    assert ergebnis["status"] == "ohne_namen" and len(modell.aufrufe) == 1


# --- Wiederholen --------------------------------------------------------------------------------------------------

def test_wiederholen_nimmt_dieselben_dokumente_mit_denselben_nummern(ordner, modell, capsys):
    _lege_an(ordner, _viele())
    probe.probe_lauf(ordner, 6, seed=3)
    ziel = auf.ausgabe_ordner(ordner) / "probe"
    erste_datei = probe._ergebnisdateien(ziel)[-1]
    erste = _ergebnis(ordner)
    alt = erste_datei.read_bytes()
    (ordner / erste[1]["pfad"]).unlink()                      # eine Datei ist inzwischen weg
    (ordner / "neu" / "dazu.pdf").write_bytes(b"neu dazu")
    modell.antwort = dict(ANTWORT, absender="Seeblick AG")
    capsys.readouterr()
    assert probe.main([str(ordner), "--wiederholen", str(erste_datei)]) == 0
    zweite = _ergebnis(ordner)
    assert [(z["nr"], z["sha256"], z["quelle"]) for z in zweite] == [(z["nr"], z["sha256"], z["quelle"])
                                                                      for z in erste]
    assert zweite[1]["status"] == "fehler" and zweite[1]["fehler"] == "FileNotFoundError"
    assert zweite[0]["name"].startswith("Seeblick-AG")
    assert erste_datei.read_bytes() == alt and len(probe._ergebnisdateien(ziel)) == 2
    daten = probe.lade_ergebnis(ziel)
    assert (daten["wiederholt"], daten["seed"], daten["anzahl"]) == (erste_datei.name, 3, 6)
    aus = capsys.readouterr().out
    assert "wiederholt=6" in aus and "fehler=1" in aus and "Datum aus: regel=0 modell=5" in aus
    assert GEHEIM not in aus and "Seeblick" not in aus
    seite = _seite(ordner)
    assert 'data-nr="6"' in seite and 'data-von="6"' in seite


def test_wiederholen_ohne_passende_datei_bricht_ab(ordner, capsys):
    _lege_an(ordner, [("neu/a.pdf", {})])
    assert probe.main([str(ordner), "--wiederholen", f"{GEHEIM}.json"]) == 2
    assert GEHEIM not in capsys.readouterr().out


# --- Monatsnamen --------------------------------------------------------------------------------------------------

import lokal_datum as ld  # noqa: E402


@pytest.mark.parametrize(("wort", "erwartet"), [
    ("August", (8, True)), ("AUGUST", (8, True)), ("août", (8, True)), ("agosto", (8, True)), ("Aug.", (8, True)),
    ("März", (3, True)), ("Maerz", (3, True)), ("Mai", (5, True)), ("maggio", (5, True)), ("May", (5, True)),
    ("juillet", (7, True)), ("luglio", (7, True)), ("Décembre", (12, True)), ("dicembre", (12, True)),
    ("October", (10, True)), ("Sept.", (9, True)), ("Janvier", (1, True)), ("gennaio", (1, True)),
    ("AugList", (8, False)), ("Aug ust", (8, False)), ("Auqust", (8, False)), ("Augsut", (8, False)),
    ("Septenber", (9, False)), ("Oktcber", (10, False)), ("Dezernber", (12, False)), ("Febrnar", (2, False)),
    # Kein oder kein eindeutiger Treffer
    ("Jun1", None), ("Rechnung", None), ("Martin", None), ("Jaguar", None), ("Auftrag", None), ("Total", None),
    ("Mal", None), ("Seite", None), ("Betrag", None), ("Monat", None), ("Datum", None), ("Konto", None),
])
def test_monat(wort, erwartet):
    assert ld.monat(wort) == erwartet


@pytest.mark.parametrize(("seite", "datum"), [
    ("Musterdorf, den 5. AugList 2026", "20260805"),
    ("Datum: 5. Aug ust 2026", "20260805"),
    ("Rechnungsdatum 3. Auqust 2026", "20260803"),
    ("Datum: 12 settembre 2025", "20250912"),
    ("Datum: 1 March 2025", "20250301"),
    ("Datum: 7. Jaguar 2025", ""),
])
def test_verlesene_monate_in_daten(seite, datum):
    assert ld.datum_nach_regel([seite]) == datum


# --- Zeitraum ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("seite", "name"), [
    ("Abrechnungsmonat: August 2026", "August-2026"),
    ("Lohnabrechnung August 2026", "August-2026"),
    ("Monat\nAugust 2026", "August-2026"),                                      # Spalte
    ("Periode\n08/2026", "August-2026"),
    ("Abrechnung 08.2026", "August-2026"),
    ("Lohn AugList 2026", "August-2026"),
    ("Abrechnungsperiode: Juli - September 2026", "Juli-September-2026"),
    ("Juli bis September 2026", "Juli-September-2026"),
    ("Leistungen vom 1.7.2026 bis 30.9.2026", "Juli-September-2026"),
    ("Zeitraum 01.08.2026 – 31.08.2026", "August-2026"),
    ("vom 1. Januar 2025 bis 31. Dezember 2025", "2025"),
    ("Versicherungsperiode 01.01.2026 - 31.12.2026", "2026"),
    ("Prämie 2026", "2026"),
    ("Jahresabrechnung 2025", "2025"),
    ("Abrechnung für das Jahr 2025", "2025"),
    ("Steuerjahr: 2024", "2024"),
    ("Lohnabrechnung Xgst 2026", None),                                         # verlesener Monat: nicht das Jahr
    ("Rechnung Juni/Juli 2026", "Juni-Juli-2026"),
    ("Abrechnung Mai und Juni 2026", "Mai-Juni-2026"),
    ("Rechnung Nr. 12/2026", None),
    ("Rechnung 12/2026", None),
    ("Abrechnung Referenz 03/2026", None),
    ("Konto 08.2026", None),
    ("Abrechnung 2026-113", None),
    ("Abrechnung November 2025 - Januar 2026", "November-2025-Januar-2026"),
    ("Dezember bis Februar 2026", "Dezember-2025-Februar-2026"),
    ("Période: juillet à septembre 2026", "Juli-September-2026"),
    ("Mese: agosto 2026", "August-2026"),
    ("August 2026", "August-2026"),                                             # Zeile nur Monat und Jahr
    ("Strom\nAugust 2026, Preis: 27.40Rp/kWh", "August-2026"),                  # Monat und Jahr vor Komma
    ("August 2026: Verbrauch 312 kWh", "August-2026"),
    ("August 2026 sehen wir uns wieder", None),
    # Kein Zeitraum
    ("Zahlbar bis September 2026", None),
    ("Gültig vom 1.1.2026 bis 31.12.2026", None),
    ("Geboren im August 1980", None),
    ("Rechnungsdatum: 12. August 2026", None),                                  # ein Datum ist kein Monat
    ("Wir sehen uns im August 2026 wieder", None),
    ("Abrechnung Nr. 2025-113", None),
    ("Prämie CHF 2025.50", None),
    ("Monat Januar 2026\nMonat Februar 2026", None),                            # widerspruechlich
])
def test_zeitraum_nach_regel(seite, name):
    zeitraum = ld.zeitraum_nach_regel([seite])
    assert (ld.zeitraum_text(zeitraum) if zeitraum else None) == name


def test_die_beschriftete_angabe_geht_vor():
    seite = "Mai 2026\nvom 1.4.2026 bis 30.4.2026\nAbrechnungsmonat: August 2026"
    assert ld.zeitraum_text(ld.zeitraum_nach_regel([seite])) == "August-2026"


@pytest.mark.parametrize(("wert", "iso"), [
    ("2026-08", "2026-08"), ("2026-07 bis 2026-09", "2026-07 bis 2026-09"), ("2026-07/2026-09", "2026-07 bis 2026-09"),
    ("2025", "2025"), ("2025-01 bis 2025-12", "2025"), ("August 2026", "2026-08"),
    ("Juli-September 2026", "2026-07 bis 2026-09"), ("1.7.2026 bis 30.9.2026", "2026-07 bis 2026-09"),
    ("2026-09 bis 2026-07", ""), ("2026-13", ""), ("unbekannt", ""), ("Sommer", ""), ("", ""),
])
def test_angabe_des_modells(wert, iso):
    zeitraum = ld.lese_zeitraum(wert)
    assert (ld.zeitraum_iso(zeitraum) if zeitraum else "") == iso


# --- Beide Lesungen -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("gelesen", "eingebettet", "datum"), [
    ("Datum: 5. Xqzust 2026", "Datum: 5. August 2026", "20260805"),      # nur eine hat ein gueltiges Wort
    ("Datum: 5. Auqust 2026", "Datum: 5. April 2026", "20260405"),       # richtig geschrieben vor verlesen
    ("Datum: 5. August 2026", "Datum: 5. Aprll 2026", "20260805"),
    ("Datum: 5. August 2026", "Datum: 6. August 2026", "20260805"),      # beide gueltig: die gespeicherte
    ("ohne Angabe", "Datum: 5.8.2026", "20260805"),
    ("Datum: 5.8.2026", "", "20260805"),
])
def test_bei_widerspruch_gilt_die_lesung_mit_dem_gueltigen_wort(gelesen, eingebettet, datum):
    assert ld.datum_nach_regel([(gelesen, eingebettet)]) == datum


@pytest.mark.parametrize(("gelesen", "eingebettet", "name"), [
    ("Lohnabrechnung Xgst 2026", "Lohnabrechnung August 2026", "August-2026"),
    ("Lohnabrechnung Aprll 2026", "Lohnabrechnung August 2026", "August-2026"),
    ("Lohnabrechnung August 2026", "Lohnabrechnung Apri 2026", "August-2026"),
])
def test_zeitraum_aus_der_lesung_mit_dem_gueltigen_wort(gelesen, eingebettet, name):
    assert ld.zeitraum_text(ld.zeitraum_nach_regel([(gelesen, eingebettet)])) == name


def test_titel_wiederholt_den_zeitraum_nicht():
    august = ld.lese_zeitraum("2026-08")
    assert ld.ohne_zeitraum("Strom August 2026", august) == "Strom"
    assert ld.ohne_zeitraum("Heizkosten für Auqust 2026", august) == "Heizkosten"
    assert ld.ohne_zeitraum("Steuer 2019", august) == "Steuer 2019"          # anderes Jahr bleibt


# --- Zeitraum im Namen -----------------------------------------------------------------------------------------------

# 03-05x: R20 aufgehoben (F-P1-Nachtrag und 2026-11-30: Zeitraum und Rechnungsdatum):
# Zeitraum neben der Art, Datum am Ende.
@pytest.mark.parametrize(("felder", "name"), [
    ({"was_ist_es": "Rechnung", "titel": "", "zeitraum": "2026-08"}, "Amt-Rechnung-August-2026-20260905.pdf"),
    ({"was_ist_es": "Rechnung", "titel": "Rechnung August 2026", "zeitraum": "2026-08"},
     "Amt-Rechnung-August-2026-20260905.pdf"),
    ({"was_ist_es": "Lohnabrechnung", "titel": "", "zeitraum": "2026-07 bis 2026-09"},
     "Amt-Lohnabrechnung-Juli-September-2026-20260905.pdf"),
    ({"was_ist_es": "Schreiben", "titel": "Prämie", "zeitraum": "2025"}, "Amt-Schreiben-Praemie-2025-20260905.pdf"),
    ({"was_ist_es": "Kontoauszug", "titel": "", "zeitraum": "2026-03"},
     "Amt-Kontoauszug-Maerz-2026-20260905.pdf"),
    ({"was_ist_es": "Einladung", "titel": "Sommerfest", "zeitraum": "2026-08"},
     "Amt-Einladung-Sommerfest-20260905.pdf"),                                       # keine Abrechnung
])
def test_zeitraum_im_namen(felder, name):
    assert probe.baue_name({"gruppe": "korrespondenz", "absender": "Amt", "datum": "20260905", **felder}) == name


def test_nur_zeitraum_und_datum_ergeben_keinen_namen():
    assert probe.baue_name({"gruppe": "korrespondenz", "was_ist_es": "", "titel": "", "zeitraum": "2026-08",
                            "datum": "20260905"}) == ""


def test_regel_fuer_den_zeitraum_gilt_vor_dem_modell(modell):
    modell.antwort = dict(ANTWORT, zeitraum="2024-01")
    modell.pruefung = {**modell.pruefung, "zeitraum": "nein", "zeitraum_besser": "2023-01"}
    ergebnis = probe.benenne(["bild"], "t", ["Abrechnungsmonat: August 2026"])
    assert (ergebnis["felder"]["zeitraum"], ergebnis["zeitraum_weg"], ergebnis["zeitraum_modell"]) == (
        "2026-08", "regel", "2024-01")
    assert ergebnis["name"] == "Talblick-Energie-AG-Rechnung-Heizkosten-Winter-August-2026-20250112.pdf"   # 03-05x
    assert "zeitraum" in probe.SCHEMA["required"] and "zeitraum_besser" in modell.aufrufe[1]["format"]["required"]


@pytest.mark.parametrize(("urteil", "besser", "wert", "weg"), [
    ("nein", "", "2026-07", "modell"), ("nein", "keiner", "2026-07", "modell"),
    ("nein", "2026-07", "2026-07", "modell"), ("nein", "August 2026", "2026-08", "zweiter_blick"),
    ("unsicher", "2026-08", "2026-07", "modell"),
])
def test_zweiter_blick_prueft_den_zeitraum_wie_das_datum(modell, urteil, besser, wert, weg):
    modell.antwort = dict(ANTWORT, zeitraum="2026-07")
    modell.pruefung = {**modell.pruefung, "zeitraum": urteil, "zeitraum_besser": besser}
    ergebnis = probe.benenne(["bild"], "t", ["ohne Angabe"])
    assert (ergebnis["felder"]["zeitraum"], ergebnis["zeitraum_weg"]) == (wert, weg)
    assert "zeitraum" not in ergebnis["gestrichen"]


def test_ohne_abrechnung_kein_zeitraum_und_keine_frage_danach(modell):
    modell.antwort = dict(ANTWORT, was_ist_es="Einladung", titel="Fest", zeitraum="2026-08")
    ergebnis = probe.benenne(["bild"], "t", ["August 2026"])
    assert (ergebnis["felder"]["zeitraum"], ergebnis["zeitraum_weg"]) == ("", "")
    assert modell.aufrufe[1]["messages"][0]["content"].rstrip().endswith("zeitraum:")


def test_lauf_nimmt_den_eingebetteten_text_als_zweite_lesung(ordner, monkeypatch, capsys):
    _lege_an(ordner, [("neu/a.pdf", {})])
    monkeypatch.setattr(auf, "seitentexte", lambda pdf: ["", "Rechnungsdatum 5. August 2026",
                                                         "Abrechnungsmonat: Juli 2026"])
    probe.probe_lauf(ordner, 2)
    zeile = _ergebnis(ordner)[0]
    assert (zeile["datum_weg"], zeile["zeitraum_weg"]) == ("regel", "regel")
    assert zeile["name"].endswith("-Juli-2026-20260805.pdf")  # 03-05x: R20 aufgehoben (F-P1-Nachtrag)
    aus = capsys.readouterr().out
    assert "Datum aus: regel=1" in aus and "Zeitraum aus: regel=1" in aus



@pytest.mark.parametrize(("urteil", "zeichen", "aussortiert"), [
    ("schlecht", 167, True), ("schlecht", 1049, False), ("sauber", 167, False), ("brauchbar", 50, False)])
def test_unlesbar_wird_aussortiert(urteil, zeichen, aussortiert):
    assert probe.unlesbar({"urteil": urteil}, "x" * zeichen) is aussortiert

