"""Benannte Kopien und Lernen aus Nachbenennungen (Plan 02-14). Nur erfundene Dateien; das Modell ist ersetzt."""

import hashlib
import json
import os
import plistlib
import stat
import subprocess
import sys
import unicodedata

import pytest
from PIL import Image

import lokal_aufbereiten as auf
import lokal_benennen_kopien as kopien
import lokal_probe as probe

GEHEIM = "Geheimname-Xylophon"
ANTWORT = {"was_ist_es": "Rechnung", "gruppe": "korrespondenz", "absender": "Talblick Energie AG",
           "titel": "Heizkosten Winter", "person": "", "datum": "2025-01-12", "zeitraum": ""}
TOOL_NAME = "Talblick-Energie-AG-Rechnung-Heizkosten-Winter-20250112.pdf"


@pytest.fixture(autouse=True)
def modell(monkeypatch):
    """Ersetzt die einzige Netzstelle. Antwort je Dokument ueber eine Marke im Text."""
    class Ersatz:
        da = True

        def __init__(self):
            self.antwort = dict(ANTWORT)
            self.je_marke = {}
            self.pruefung = {**{k: "ja" for k in probe.PRUEFBAR}, "datum_besser": "", "zeitraum_besser": ""}
            self.aufrufe = []

        def __call__(self, pfad, koerper, frist):
            if not self.da:
                raise ConnectionRefusedError
            if pfad == "/api/tags":
                return {"models": [{"name": auf.MODELL}]}
            self.aufrufe.append(koerper)
            inhalt = koerper["messages"][0]["content"]
            if "ja" in json.dumps(koerper["format"]):
                wert = self.pruefung
            else:
                wert = next((a for m, a in self.je_marke.items() if m in inhalt), self.antwort)
            return {"message": {"content": json.dumps(wert)}, "done_reason": "stop"}

    ersatz = Ersatz()
    monkeypatch.setattr(auf, "_http", ersatz)
    monkeypatch.setattr(auf, "seitentexte", lambda pdf, bis=0: [])
    return ersatz


@pytest.fixture
def ordner(tmp_path):
    ziel = tmp_path / "lokal" / "neue-pdfs"
    ziel.mkdir(parents=True)
    return ziel


def _lege_an(ordner, dokumente):
    """Erfundener Stand des Aufbereitens: je (Pfad, Text der ersten Seite, Felder) eine Datei mit Seitenbild."""
    ziel = auf.ausgabe_ordner(ordner)
    for teil in ("bilder", "text"):
        (ziel / teil).mkdir(parents=True, exist_ok=True)
    stand = auf.lade_stand(ordner) if (ziel / "stand.json").is_file() else {"schema": auf.SCHEMA_STAND,
                                                                             "dokumente": {}}
    shas = []
    for pfad, text, felder in dokumente:
        datei = ordner / pfad
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_bytes(f"%PDF-1.4 erfunden {pfad} {GEHEIM}".encode())
        sha = hashlib.sha256(datei.read_bytes()).hexdigest()
        Image.new("RGB", (40, 60), "white").save(ziel / "bilder" / f"{sha}-1.jpg")
        (ziel / "text" / f"{sha}.txt").write_text(text, encoding="utf-8")
        stand["dokumente"][sha] = {"pfad": pfad, "gruppe": "lesbar", "offen": "", "einteilung": "dokument",
                                   "schrift": "gedruckt", "urteil": "sauber", "seiten_gesamt": 1,
                                   "seiten": [{"nr": 1, "art": "text", "woerter": 40,
                                               "bild": f"bilder/{sha}-1.jpg"}], **felder}
        shas.append(sha)
    auf.sichere_stand(ordner, stand)
    return shas


TEXT_A = "Talblick Energie AG\nPostfach Talstrasse\nHeizkosten Abrechnung Winter\nHeizkosten Verbrauch Zaehler A1"
TEXT_B = "Talblick Energie AG\nPostfach Talstrasse\nHeizkosten Abrechnung Fruehling\nHeizkosten Verbrauch Zaehler B2"
TEXT_C = "Gemeinde Bergdorf\nSteueramt\nVeranlagung Grundstueckgewinnsteuer Parzelle C3"


def _benannt(ordner):
    return kopien.benannt_ordner(ordner)


def _dateien(wurzel):
    return sorted(p.relative_to(wurzel).as_posix() for p in wurzel.rglob("*.pdf"))


def _stand(ordner):
    return json.loads((_benannt(ordner) / kopien.STAND).read_text())


def _schnappschuss(ordner):
    return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in ordner.rglob("*.pdf")}


# --- Benennen --------------------------------------------------------------------------------------------------

def test_kopie_bytegleich_original_unveraendert_nur_zahlen(ordner, capsys):
    sha, = _lege_an(ordner, [(f"neu/scan {GEHEIM}.pdf", TEXT_A, {})])
    vorher = _schnappschuss(ordner)
    alt = os.umask(0)
    try:
        assert kopien.main(["benennen", str(ordner)]) == 0
    finally:
        os.umask(alt)
    assert _schnappschuss(ordner) == vorher
    wurzel = _benannt(ordner)
    assert _dateien(wurzel) == [f"neu/{TOOL_NAME}"]
    kopie = wurzel / "neu" / TOOL_NAME
    assert kopie.read_bytes() == (ordner / f"neu/scan {GEHEIM}.pdf").read_bytes()
    assert stat.S_IMODE(kopie.stat().st_mode) == 0o600
    for p in (wurzel, wurzel / "neu"):
        assert stat.S_IMODE(p.stat().st_mode) == 0o700
    for datei in (kopien.STAND, kopien.GEDAECHTNIS):
        assert stat.S_IMODE((wurzel / datei).stat().st_mode) == 0o600
    eintrag = _stand(ordner)["dokumente"][sha]
    assert eintrag["kopie"] == f"neu/{TOOL_NAME}" and eintrag["name"] == TOOL_NAME and eintrag["zeit"]
    assert eintrag["felder"]["absender"] == "Talblick Energie AG"
    assert eintrag["herkunft"]["absender"] == "modell" and eintrag["herkunft"]["name"] == "modell"
    assert eintrag["herkunft"]["datum"] in ("modell", "regel")
    aus = capsys.readouterr().out
    assert "neu=1" in aus
    for wort in (GEHEIM, "Talblick", ".pdf", str(ordner)):
        assert wort not in aus


def test_kein_ueberschreiben_bei_kollision(ordner):
    _lege_an(ordner, [("neu/a.pdf", TEXT_A, {}), ("neu/b.pdf", TEXT_B, {})])
    fremd = _benannt(ordner) / "neu" / TOOL_NAME
    fremd.parent.mkdir(parents=True)
    fremd.write_bytes(b"fremd")
    kopien.benennen(ordner)
    assert fremd.read_bytes() == b"fremd"
    assert _dateien(_benannt(ordner)) == sorted(
        f"neu/{TOOL_NAME[:-4]}{e}.pdf" for e in ("", "-2", "-3"))


def test_unterordner_wie_im_original(ordner):
    assert kopien.unterordner(ordner, ordner / "a" / "b" / "x.pdf") == ("a", "b")
    assert kopien.unterordner(ordner, ordner / "x.pdf") == ()
    # Seit 03-05b ist `getrennt` ein gewoehnlicher Unterordner (Trennen entfaellt).
    assert kopien.unterordner(ordner, ordner / "getrennt" / "scan-1234" / "teil-1.pdf") == ("getrennt", "scan-1234")


def test_frueher_getrenntes_original_wird_wie_jedes_dokument_benannt(ordner, modell):
    """Ein Stand aus der Trennzeit (`trennung: getrennt`, Ordner mit Teilen daneben) haelt nichts mehr zurueck."""
    teile = ordner.parent / "getrennt" / "scan-1234"
    teile.mkdir(parents=True)
    (teile / "scan-teil1.pdf").write_bytes(b"%PDF-1.4 erfundener Teil")
    _lege_an(ordner, [("neu/a.pdf", TEXT_A, {"trennung": "getrennt", "trenn_ordner": "scan-1234"})])
    kopien.benennen(ordner)
    assert _dateien(_benannt(ordner)) == [f"neu/{TOOL_NAME}"]
    assert (teile / "scan-teil1.pdf").read_bytes() == b"%PDF-1.4 erfundener Teil"


def test_gleicher_name_bleibt_neuer_name_ersetzt_und_alte_kopie_geht_zur_seite(ordner, modell):
    sha, = _lege_an(ordner, [("neu/a.pdf", TEXT_A, {})])
    kopien.benennen(ordner)
    alte = _benannt(ordner) / "neu" / TOOL_NAME
    inhalt = alte.read_bytes()
    zeit = alte.stat().st_mtime_ns
    assert kopien.benennen(ordner)["unveraendert"] == 1
    assert alte.stat().st_mtime_ns == zeit and not (_benannt(ordner) / kopien.ALT).exists()
    modell.antwort = dict(ANTWORT, titel="Nebenkosten")
    assert kopien.benennen(ordner)["ersetzt"] == 1
    neu = "neu/Talblick-Energie-AG-Rechnung-Nebenkosten-20250112.pdf"
    alle = _dateien(_benannt(ordner))
    assert neu in alle and f"neu/{TOOL_NAME}" not in alle
    zur_seite = [p for p in (_benannt(ordner) / kopien.ALT).rglob("*.pdf")]
    assert len(zur_seite) == 1 and zur_seite[0].name == TOOL_NAME and zur_seite[0].read_bytes() == inhalt
    assert zur_seite[0].parent.name == "neu"
    assert _stand(ordner)["dokumente"][sha]["kopie"] == neu


def test_ohne_namen_bleibt_fruehere_kopie(ordner, modell):
    _lege_an(ordner, [("neu/a.pdf", TEXT_A, {})])
    kopien.benennen(ordner)
    modell.antwort = dict(ANTWORT, gruppe="nichts_erkennbar")
    assert kopien.benennen(ordner)["ohne_namen"] == 1
    assert _dateien(_benannt(ordner)) == [f"neu/{TOOL_NAME}"]


def test_unlesbar_wird_nur_gezaehlt(ordner, modell):
    _lege_an(ordner, [("neu/a.pdf", "kaum Text", {"urteil": "schlecht"}), ("neu/b.pdf", TEXT_B * 20,
                                                                         {"urteil": "schlecht"})])
    zahlen = kopien.benennen(ordner)
    assert (zahlen["unlesbar"], zahlen["neu"]) == (1, 1)
    assert len(modell.aufrufe) == 2 and len(_dateien(_benannt(ordner))) == 1


def test_geloeschte_kopie_wird_nicht_neu_angelegt(ordner):
    _lege_an(ordner, [("neu/a.pdf", TEXT_A, {})])
    kopien.benennen(ordner)
    (_benannt(ordner) / "neu" / TOOL_NAME).unlink()
    assert kopien.benennen(ordner)["kopie_fehlt"] == 1
    assert _dateien(_benannt(ordner)) == []


def test_fortsetzbar(ordner, modell, capsys):
    _lege_an(ordner, [("neu/a.pdf", TEXT_A, {}), ("neu/b.pdf", TEXT_B, {}), ("neu/c.pdf", TEXT_C, {})])
    zahlen = kopien.benennen(ordner, anzahl=1)
    assert (zahlen["neu"], zahlen["offen"]) == (1, 2) and _stand(ordner)["offener_lauf"]
    aufrufe = len(modell.aufrufe)
    zahlen = kopien.benennen(ordner)
    assert (zahlen["neu"], zahlen["schon_in_diesem_lauf"], zahlen["offen"]) == (2, 1, 0)
    assert len(modell.aufrufe) - aufrufe == 4                 # zwei Dokumente, je erster und zweiter Blick
    assert _stand(ordner)["offener_lauf"] == ""
    assert kopien.benennen(ordner)["unveraendert"] == 3       # danach ein neuer Durchlauf ueber alle


def test_auswahl_wie_probe(ordner):
    _lege_an(ordner, [("neu/a.pdf", TEXT_A, {}), ("neu/hand.pdf", TEXT_B, {"schrift": "handschrift"}),
                      ("neu/sonst.pdf", TEXT_C, {"einteilung": "sonstiges"})])
    assert kopien.benennen(ordner)["neu"] == 1
    assert kopien.benennen(ordner, nur="jede-schrift", neu=True)["neu"] == 1


def test_modell_aus_bricht_ab_ohne_etwas_anzulegen(ordner, modell, capsys):
    _lege_an(ordner, [("neu/a.pdf", TEXT_A, {})])
    modell.da = False
    assert kopien.main(["benennen", str(ordner)]) == 2
    assert not _benannt(ordner).exists()


def test_fremder_stand_bricht_ab(ordner, capsys):
    _lege_an(ordner, [("neu/a.pdf", TEXT_A, {})])
    _benannt(ordner).mkdir()
    (_benannt(ordner) / kopien.STAND).write_text("{kaputt")
    assert kopien.main(["benennen", str(ordner)]) == 2
    assert "Abbruch" in capsys.readouterr().out


def test_ausgabe_ist_kein_eingang(ordner):
    _benannt(ordner).mkdir()
    with pytest.raises(auf.Abbruch):
        kopien.benennen(_benannt(ordner))


# --- Lernen ----------------------------------------------------------------------------------------------------

def _benenne_und_korrigiere(ordner, neuer_pfad):
    sha, = _lege_an(ordner, [("neu/a.pdf", TEXT_A, {})])
    kopien.benennen(ordner)
    wurzel = _benannt(ordner)
    ziel = wurzel / neuer_pfad
    ziel.parent.mkdir(parents=True, exist_ok=True)
    os.rename(wurzel / "neu" / TOOL_NAME, ziel)                # wie im Finder
    return sha, ziel


@pytest.mark.parametrize("neuer_pfad", ["neu/Talblick-Rechnung-2025-01.pdf", "Energie/Talblick-Rechnung-2025-01.pdf"])
def test_umbenennung_wird_erkannt_auch_in_anderem_unterordner(ordner, neuer_pfad, capsys):
    sha, _ = _benenne_und_korrigiere(ordner, neuer_pfad)
    capsys.readouterr()
    assert kopien.main(["lernen", str(ordner)]) == 0
    aus = capsys.readouterr().out
    assert "umbenannt=1" in aus and "Talblick" not in aus and GEHEIM not in aus
    eintrag = _stand(ordner)["dokumente"][sha]
    assert eintrag["von_nutzer"] and eintrag["kopie"] == neuer_pfad
    gedaechtnis = json.loads((_benannt(ordner) / kopien.GEDAECHTNIS).read_text())["eintraege"]
    e = gedaechtnis[sha]
    assert e["name"] == "Talblick-Rechnung-2025-01.pdf" and e["werkzeug_name"] == TOOL_NAME
    assert e["absender"] == "Talblick" and e["muster"] == ["Talblick", "Rechnung", "{datum:JJJJ-MM}"]
    assert "heizkosten" in e["woerter"] and "talblick" in e["kopf"]
    assert stat.S_IMODE((_benannt(ordner) / kopien.GEDAECHTNIS).stat().st_mode) == 0o600


def test_nur_verschoben_gehoert_nutzer_ohne_gedaechtnis(ordner):
    sha, _ = _benenne_und_korrigiere(ordner, f"Ablage/{TOOL_NAME}")
    zahlen = kopien.lernen(ordner)
    assert (zahlen["verschoben"], zahlen["umbenannt"]) == (1, 0)
    assert _stand(ordner)["dokumente"][sha]["von_nutzer"]
    assert json.loads((_benannt(ordner) / kopien.GEDAECHTNIS).read_text())["eintraege"] == {}


def test_von_nutzer_benannte_kopie_bleibt_bei_weiterem_durchlauf_unberuehrt(ordner, modell):
    sha, ziel = _benenne_und_korrigiere(ordner, "Energie/Talblick-Rechnung-2025-01.pdf")
    kopien.lernen(ordner)
    vorher = _schnappschuss(_benannt(ordner))
    modell.antwort = dict(ANTWORT, titel="Ganz Anders")
    zahlen = kopien.benennen(ordner, neu=True)
    assert zahlen["von_nutzer"] == 1 and zahlen["neu"] == zahlen["ersetzt"] == 0
    assert _schnappschuss(_benannt(ordner)) == vorher
    assert not (_benannt(ordner) / kopien.ALT).exists()


def test_benennen_erkennt_umbenennung_selbst(ordner):
    sha, ziel = _benenne_und_korrigiere(ordner, "neu/Talblick-Rechnung-2025-01.pdf")
    vorher = ziel.read_bytes()
    zahlen = kopien.benennen(ordner, neu=True)
    assert zahlen["umbenannt"] == 1 and zahlen["von_nutzer"] == 1
    assert _dateien(_benannt(ordner)) == ["neu/Talblick-Rechnung-2025-01.pdf"] and ziel.read_bytes() == vorher


def test_zweite_umbenennung_ersetzt_den_eintrag(ordner):
    sha, ziel = _benenne_und_korrigiere(ordner, "neu/Talblick-Rechnung-2025-01.pdf")
    kopien.lernen(ordner)
    os.rename(ziel, ziel.with_name("Talblick-Heizung-2025-01.pdf"))
    assert kopien.lernen(ordner)["umbenannt"] == 1
    e = json.loads((_benannt(ordner) / kopien.GEDAECHTNIS).read_text())["eintraege"][sha]
    assert e["name"] == "Talblick-Heizung-2025-01.pdf"


def test_gleicher_absender_und_art_uebernehmen_muster(ordner, modell):
    _benenne_und_korrigiere(ordner, "neu/Talblick-Rechnung-2025-01.pdf")
    kopien.lernen(ordner)
    sha_b, = _lege_an(ordner, [("neu/b.pdf", TEXT_B, {})])
    modell.je_marke = {"Fruehling": dict(ANTWORT, titel="Heizkosten Fruehling", datum="2025-03-15")}
    kopien.benennen(ordner, neu=True)
    eintrag = _stand(ordner)["dokumente"][sha_b]
    assert eintrag["name"] == "Talblick-Rechnung-2025-03.pdf" and eintrag["herkunft"]["name"] == "muster"
    assert eintrag["herkunft"]["absender"] == "gedaechtnis"


def test_beispiele_und_schreibweisen_gehen_an_gemma(ordner, modell):
    _benenne_und_korrigiere(ordner, "neu/Talblick-Rechnung-2025-01.pdf")
    kopien.lernen(ordner)
    _lege_an(ordner, [("neu/b.pdf", TEXT_B, {})])
    modell.aufrufe.clear()
    modell.je_marke = {"Fruehling": dict(ANTWORT, was_ist_es="Mahnung", titel="Heizkosten")}
    kopien.benennen(ordner, neu=True)
    erster = modell.aufrufe[0]["messages"][0]["content"]
    assert "- Talblick-Rechnung-2025-01\n" in erster and "Bekannte Schreibweisen von Absendern" in erster
    assert "Talblick-Rechnung" not in probe.AUFTRAG              # der Zusatz gilt nur fuer den Aufruf
    stand = _stand(ordner)["dokumente"]
    b = next(e for e in stand.values() if e.get("quelle", "").endswith("b.pdf"))
    # Der Nutzer kennt bei diesem Absender nur die Rechnung: eine Mahnung bekommt ihr Muster nicht (A-6)
    assert "Mahnung" in b["name"] and b["herkunft"]["name"] == "beispiele"
    assert b["herkunft"]["absender"] == "gedaechtnis" and b["felder"]["was_ist_es"] == "Mahnung"


def test_unaehnliches_bekommt_keine_beispiele(ordner, modell):
    _benenne_und_korrigiere(ordner, "neu/Talblick-Rechnung-2025-01.pdf")
    kopien.lernen(ordner)
    _lege_an(ordner, [("neu/c.pdf", TEXT_C, {})])
    modell.aufrufe.clear()
    modell.je_marke = {"Bergdorf": dict(ANTWORT, absender="Gemeinde Bergdorf", was_ist_es="Veranlagung")}
    kopien.benennen(ordner, neu=True)
    assert "So hat der Nutzer" not in modell.aufrufe[0]["messages"][0]["content"]


# --- Bestaetigen mit gruenem Etikett ---------------------------------------------------------------------------

ATTRIBUT = "com.apple.metadata:_kMDItemUserTags"


@pytest.fixture
def etikett(monkeypatch):
    """Setzt Finder-Etiketten: auf macOS als echtes Attribut, sonst wird nur die Lesestelle ersetzt."""
    ersatz: dict[str, bytes] = {}
    if sys.platform != "darwin":
        monkeypatch.setattr(kopien, "_attribut", lambda pfad, name: ersatz.get(str(pfad)))

    def setze(datei, *namen, roh=None):
        wert = plistlib.dumps(list(namen), fmt=plistlib.FMT_BINARY) if roh is None else roh
        if sys.platform == "darwin":
            subprocess.run(["/usr/bin/xattr", "-wx", ATTRIBUT, wert.hex(), str(datei)], check=True)
        else:
            ersatz[str(datei)] = wert

    def entferne(datei):
        if sys.platform == "darwin":
            subprocess.run(["/usr/bin/xattr", "-d", ATTRIBUT, str(datei)], check=True)
        else:
            ersatz.pop(str(datei))

    setze.entferne = entferne
    return setze


def _benenne_eines(ordner):
    sha, = _lege_an(ordner, [("neu/a.pdf", TEXT_A, {})])
    kopien.benennen(ordner)
    return sha, _benannt(ordner) / "neu" / TOOL_NAME


def _gedaechtnis(ordner):
    return json.loads((_benannt(ordner) / kopien.GEDAECHTNIS).read_text())["eintraege"]


@pytest.mark.parametrize("namen", [("Gr\u00fcn\n2",), (unicodedata.normalize("NFD", "Gr\u00fcn") + "\n2",),
                                   ("Green\n2",), ("Wichtig\n6", "Gr\u00fcn\n2"), ("Gr\u00fcn",)])
def test_gruenes_etikett_bestaetigt_ohne_umbenennen(ordner, etikett, namen, capsys):
    sha, kopie = _benenne_eines(ordner)
    etikett(kopie, *namen)
    capsys.readouterr()
    assert kopien.main(["lernen", str(ordner)]) == 0
    aus = capsys.readouterr().out
    assert "bestaetigt=1" in aus and "umbenannt=0" in aus and "von_nutzer=1" in aus
    assert "Talblick" not in aus and GEHEIM not in aus
    assert _stand(ordner)["dokumente"][sha]["von_nutzer"]
    e = _gedaechtnis(ordner)[sha]
    assert e["name"] == TOOL_NAME and e["absender"] == "Talblick Energie AG"
    assert e["muster"] == ["Talblick", "Energie", "AG", "Rechnung", "{titel}", "{datum:JJJJMMTT}"]
    assert "heizkosten" in e["woerter"]


@pytest.mark.parametrize(("namen", "roh"), [(("Rot\n6",), None), ((), None), ((), b"keine plist"),
                                            ((), plistlib.dumps({"Gr\u00fcn": 2}, fmt=plistlib.FMT_BINARY))])
def test_anderes_oder_kaputtes_etikett_bestaetigt_nicht(ordner, etikett, namen, roh):
    sha, kopie = _benenne_eines(ordner)
    etikett(kopie, *namen, roh=roh)
    assert kopien.lernen(ordner)["bestaetigt"] == 0
    assert not _stand(ordner)["dokumente"][sha]["von_nutzer"] and _gedaechtnis(ordner) == {}


def test_bestaetigung_zaehlt_einmal_und_bleibt_ohne_etikett(ordner, etikett):
    sha, kopie = _benenne_eines(ordner)
    etikett(kopie, "Gr\u00fcn\n2")
    kopien.lernen(ordner)
    vorher = _gedaechtnis(ordner)
    assert kopien.lernen(ordner)["bestaetigt"] == 0 and _gedaechtnis(ordner) == vorher
    etikett.entferne(kopie)
    assert kopien.lernen(ordner)["bestaetigt"] == 0 and _gedaechtnis(ordner) == vorher
    assert _stand(ordner)["dokumente"][sha]["von_nutzer"]


def test_benennen_erkennt_etikett_und_fasst_die_kopie_nie_mehr_an(ordner, modell, etikett, capsys):
    _, kopie = _benenne_eines(ordner)
    etikett(kopie, "Gr\u00fcn\n2")
    modell.antwort = dict(ANTWORT, titel="Ganz Anders")
    vorher = _schnappschuss(_benannt(ordner))
    capsys.readouterr()
    zahlen = kopien.benennen(ordner, neu=True)
    assert zahlen["bestaetigt"] == 1 and zahlen["von_nutzer"] == 1 and zahlen["ersetzt"] == 0
    assert "bestaetigt=1" in capsys.readouterr().out
    assert _schnappschuss(_benannt(ordner)) == vorher and not (_benannt(ordner) / kopien.ALT).exists()


def test_verschoben_und_bestaetigt_wird_gelernt(ordner, etikett):
    sha, ziel = _benenne_und_korrigiere(ordner, f"Ablage/{TOOL_NAME}")
    etikett(ziel, "Gr\u00fcn\n2")
    zahlen = kopien.lernen(ordner)
    assert (zahlen["bestaetigt"], zahlen["verschoben"], zahlen["umbenannt"]) == (1, 0, 0)
    assert _gedaechtnis(ordner)[sha]["ordner"] == "Ablage"


def test_etikett_nach_dem_verschieben_wird_noch_gelernt(ordner, etikett):
    sha, ziel = _benenne_und_korrigiere(ordner, f"Ablage/{TOOL_NAME}")
    kopien.lernen(ordner)
    etikett(ziel, "Gr\u00fcn\n2")
    assert kopien.lernen(ordner)["bestaetigt"] == 1 and sha in _gedaechtnis(ordner)


def test_umbenannt_mit_etikett_zaehlt_nur_als_umbenennung(ordner, etikett):
    _, ziel = _benenne_und_korrigiere(ordner, "neu/Talblick-Rechnung-2025-01.pdf")
    etikett(ziel, "Gr\u00fcn\n2")
    zahlen = kopien.lernen(ordner)
    assert (zahlen["umbenannt"], zahlen["bestaetigt"]) == (1, 0)
    assert kopien.lernen(ordner)["bestaetigt"] == 0


def test_bestaetigter_kurzer_name_kuerzt_den_langen_derselben_art(ordner, modell, etikett):
    gut, lang = _lege_an(ordner, [("neu/a.pdf", TEXT_A, {}), ("neu/b.pdf", TEXT_B, {})])
    kurz = dict(ANTWORT, titel="", datum="2025-04-03", zeitraum="2025-04")
    modell.antwort = kurz
    modell.je_marke = {"Fruehling": dict(kurz, titel="Abo Gebuehr Produkt", datum="2025-05-03", zeitraum="2025-05")}
    kopien.benennen(ordner)
    namen = {sha: e["name"] for sha, e in _stand(ordner)["dokumente"].items()}
    # 03-05x: F-P1-Nachtrag und 2026-11-30: Zeitraum und Rechnungsdatum
    assert namen[gut] == "Talblick-Energie-AG-Rechnung-April-2025-20250403.pdf"
    assert namen[lang] == "Talblick-Energie-AG-Rechnung-Abo-Gebuehr-Produkt-Mai-2025-20250503.pdf"
    etikett(_benannt(ordner) / "neu" / namen[gut], "Gr\u00fcn\n2")
    assert kopien.lernen(ordner)["bestaetigt"] == 1
    assert _gedaechtnis(ordner)[gut]["muster"] == ["Talblick", "Energie", "AG", "Rechnung", "{zeitraum}",
                                                   "{datum:JJJJMMTT}"]
    assert kopien.benennen(ordner, neu=True)["ersetzt"] == 1
    assert _dateien(_benannt(ordner) / "neu") == ["Talblick-Energie-AG-Rechnung-April-2025-20250403.pdf",
                                                  "Talblick-Energie-AG-Rechnung-Mai-2025-20250503.pdf"]
    eintrag = _stand(ordner)["dokumente"][lang]
    assert eintrag["herkunft"]["name"] == "muster" and eintrag["felder"]["titel"] == "Abo Gebuehr Produkt"


# --- Art je Absender -------------------------------------------------------------------------------------------

def _vorbild(art, stamm, zeit, absender="Talblick Energie AG"):
    """Ein Eintrag mit nur den Feldern, die schon fruehere Gedaechtnisse haben."""
    felder = dict(ANTWORT, was_ist_es=art, absender=absender, datum="20250112")
    muster, nutzer = kopien.baue_muster(stamm, felder)
    return {"name": f"{stamm}.pdf", "felder": felder, "absender": nutzer, "muster": muster, "zeit": zeit}


def _benenne_mit(ordner, modell, vorbilder, art, **antwort):
    sha, = _lege_an(ordner, [("neu/b.pdf", TEXT_B, {})])
    wurzel = _benannt(ordner)
    wurzel.mkdir(exist_ok=True)
    (wurzel / kopien.GEDAECHTNIS).write_text(json.dumps(
        {"schema": kopien.SCHEMA_GEDAECHTNIS, "eintraege": {f"{i:064x}": v for i, v in enumerate(vorbilder)}}))
    modell.antwort = dict(ANTWORT, was_ist_es=art, datum="2025-03-15", **antwort)
    kopien.benennen(ordner)
    return _stand(ordner)["dokumente"][sha]


ALT_R = ("Rechnung", "Talblick-Alt-Rechnung-2025-01", "2026-01-01T10:00:00")
NEU_R = ("Rechnung", "Talblick-Rechnung-2025-01", "2026-02-01T10:00:00")
VERTRAG = ("Vertrag", "Talblick-Vertrag-2025", "2026-03-01T10:00:00")


@pytest.mark.parametrize(("vorbilder", "art", "name"), [
    # mehrere Arten: gelieferte Art enthaelt die vom Nutzer
    ([NEU_R, VERTRAG], "Monatsrechnung", "Talblick-Rechnung-2025-03.pdf"),
    # Nutzer-Art enthaelt die gelieferte
    ([("Monatsrechnung", "Talblick-Monatsrechnung-2025-01", "2026-02-01T10:00:00"), VERTRAG], "Rechnung",
     "Talblick-Monatsrechnung-2025-03.pdf"),
    # mehrere Treffer: das neueste
    ([NEU_R, ("Monatsrechnung", "Talblick-Monatsrechnung-2025", "2026-04-01T10:00:00"), VERTRAG],
     "Monatsrechnung Strom", "Talblick-Monatsrechnung-2025.pdf"),
    # gleiche Art geht vor einem neueren Muster anderer Art
    ([NEU_R, VERTRAG], "Rechnung", "Talblick-Rechnung-2025-03.pdf"),
])
def test_art_je_absender_einheitlich(ordner, modell, vorbilder, art, name):
    eintrag = _benenne_mit(ordner, modell, [_vorbild(*v) for v in vorbilder], art)
    assert eintrag["name"] == name and eintrag["herkunft"]["name"] == "muster"
    assert eintrag["felder"]["was_ist_es"] == art


@pytest.mark.parametrize(("vorbilder", "art"), [
    ([NEU_R, VERTRAG], "Mahnung"),
    ([NEU_R, VERTRAG], ""),
    # nur eine Art bei diesem Absender: sie zaehlt nicht fuer andere Arten
    ([NEU_R, ALT_R], "Mahnung"),
    # ein gemeinsames Wort ist keine gemeinsame Art
    ([("Rechnung Strom", "Talblick-Rechnung-Strom-2025-01", "2026-02-01T10:00:00"), VERTRAG], "Abrechnung Strom"),
    ([("Bestaetigung der Zahlung", "Talblick-Bestaetigung-2025", "2026-02-01T10:00:00"), VERTRAG],
     "Ankuendigung der Ablesung"),
    ([(*NEU_R, "Bergdorf Wasser AG")], "Mahnung"),
])
def test_ohne_passende_art_kein_muster(ordner, modell, vorbilder, art):
    eintrag = _benenne_mit(ordner, modell, [_vorbild(*v) for v in vorbilder], art)
    assert eintrag["herkunft"]["name"] != "muster" and eintrag["felder"]["was_ist_es"] == art


def test_mahnung_wird_nie_rechnung(ordner, modell):
    eintrag = _benenne_mit(ordner, modell, [_vorbild(*NEU_R)], "Mahnung")
    assert eintrag["herkunft"]["name"] != "muster" and eintrag["felder"]["was_ist_es"] == "Mahnung"
    assert "Mahnung" in eintrag["name"] and "Rechnung" not in eintrag["name"]


def test_monatsrechnung_wird_rechnung(ordner, modell):
    assert kopien.gleiche_dokumentart("Monatsrechnung", "Rechnung")
    eintrag = _benenne_mit(ordner, modell, [_vorbild(*NEU_R)], "Monatsrechnung")
    assert eintrag["name"] == "Talblick-Rechnung-2025-03.pdf" and eintrag["herkunft"]["name"] == "muster"


@pytest.mark.parametrize(("art", "vorbild"), [
    ("Zahlungserinnerung", "Rechnung"), ("Gutschrift", "Rechnung"), ("Angebot", "Rechnung"),
    ("Abrechnung", "Rechnung"), ("Jahresabrechnung", "Rechnung"), ("Abrechnung Strom", "Rechnung Strom"),
    ("Zahlungserinnerung", "Erinnerung"), ("Auftragsbest\u00e4tigung", "Best\u00e4tigung"),
])
def test_andere_arten_nie_vereinheitlicht(ordner, modell, art, vorbild):
    assert not kopien.gleiche_dokumentart(art, vorbild)
    stamm = f"Talblick-{vorbild.replace(' ', '-')}-2025-01"
    eintrag = _benenne_mit(ordner, modell, [_vorbild(vorbild, stamm, "2026-02-01T10:00:00")], art)
    assert eintrag["herkunft"]["name"] != "muster" and eintrag["felder"]["was_ist_es"] == art


@pytest.mark.parametrize("art", ["Mahnung zur Rechnung", "Rechnung und Mahnung", "Gutschrift zur Rechnung"])
def test_zwei_koepfe_kein_kopf(ordner, modell, art):
    assert not kopien.gleiche_dokumentart(art, "Rechnung")
    assert not kopien.gleiche_dokumentart(art, "Mahnung")
    assert kopien.gleiche_dokumentart(art, art)                      # woertlich gleich ist keine Vereinheitlichung
    eintrag = _benenne_mit(ordner, modell, [_vorbild(*NEU_R)], art)
    assert eintrag["herkunft"]["name"] != "muster" and eintrag["felder"]["was_ist_es"] == art


@pytest.mark.parametrize(("a", "b", "gleich"), [
    # die Mehrzahl ist dasselbe Grundwort: zwei Klassen bleiben zwei Klassen
    ("Mahnungen zur Rechnung", "Rechnung", False),
    ("Gutschriften zur Rechnung", "Rechnung", False),
    ("Angebote und Rechnung", "Rechnung", False),
    ("Offerten zur Rechnung", "Rechnung", False),
    ("Rechnungen", "Rechnung", True),
    ("Rechnung Strom", "Stromrechnung", True),
    ("K\u00fcndigung", "Kuendigung", True),
    ("Rechnung Monatsrechnung", "Rechnung", True),
    # ohne bekannte Klasse zaehlt das letzte Wort
    ("Kontaktblatt", "Merkblatt", False),
    ("Info Merkblatt", "Merkblatt", True),
    ("", "", False),
    ("Rechnung", "", False),
])
def test_gleiche_dokumentart(a, b, gleich):
    assert kopien.gleiche_dokumentart(a, b) is gleich


# Luecken aus 05h-T5 «Offen»: je Art die Dokumentart, zu der sie gehoert; keine davon ist eine Rechnung.
RESTLUECKE = [
    ("Mahnrechnung", "Mahnung"),
    ("1. Mahnstufe Rechnung", "Mahnung"),
    ("Mahngeb\u00fchr Rechnung", "Mahnung"),
    ("Inkasso zur Rechnung", "Mahnung"),
    ("Zahlungsaufforderung zur Rechnung", "Mahnung"),
    ("Storno-Rechnung", "Storno"),
    ("Proforma-Rechnung", "Proforma-Rechnung"),
]


@pytest.mark.parametrize(("art", "klasse"), RESTLUECKE)
def test_restluecke_nie_rechnung(ordner, modell, art, klasse):
    assert not kopien.gleiche_dokumentart(art, "Rechnung")
    assert not kopien.gleiche_dokumentart("Rechnung", art)
    eintrag = _benenne_mit(ordner, modell, [_vorbild(*NEU_R)], art)
    assert eintrag["herkunft"]["name"] != "muster" and eintrag["felder"]["was_ist_es"] == art


@pytest.mark.parametrize(("art", "klasse"), RESTLUECKE)
def test_restluecke_gehoert_zur_eigenen_art(art, klasse):
    assert kopien.gleiche_dokumentart(art, klasse)


@pytest.mark.parametrize("art", [a for a, klasse in RESTLUECKE if klasse == "Mahnung"])
def test_mahnformen_bekommen_das_mahnungsmuster(ordner, modell, art):
    mahnung = ("Mahnung", "Talblick-Mahnung-2025-01", "2026-01-01T10:00:00")
    eintrag = _benenne_mit(ordner, modell, [_vorbild(*mahnung), _vorbild(*NEU_R)], art)
    assert eintrag["name"] == "Talblick-Mahnung-2025-03.pdf" and eintrag["herkunft"]["name"] == "muster"
    assert eintrag["felder"]["was_ist_es"] == art


@pytest.mark.parametrize(("a", "b", "gleich"), [
    ("Stornorechnung", "Storno-Rechnung", True),
    ("Pro-forma-Rechnung", "Proforma-Rechnung", True),
    ("Proformarechnung", "Proforma-Rechnung", True),
    # Storno ist keine Gutschrift und keine Mahnung; im Bestand steht dafuer keine gemeinsame Art
    ("Storno-Rechnung", "Gutschrift", False),
    ("Storno-Rechnung", "Mahnung", False),
    ("Proforma-Rechnung", "Mahnung", False),
    ("Zahlungserinnerung", "Mahnung", False),
    # zwei abweichende Klassen: keine Vereinheitlichung
    ("Storno-Mahnung", "Mahnung", False),
    ("Storno-Mahnung", "Storno", False),
    ("Storno-Gutschrift", "Gutschrift", False),
    # Gegenproben: Rechnung bleibt Rechnung
    ("Rechnung", "Rechnung", True),
    ("Pr\u00e4mienrechnung", "Rechnung", True),
    ("Schlussrechnung", "Rechnung", True),
    ("Monatsrechnung", "Rechnung", True),
])
def test_abweichende_rechnungsarten(a, b, gleich):
    assert kopien.gleiche_dokumentart(a, b) is gleich


@pytest.mark.parametrize("art", ["Pr\u00e4mienrechnung", "Schlussrechnung"])
def test_rechnungsarten_bekommen_weiter_das_rechnungsmuster(ordner, modell, art):
    eintrag = _benenne_mit(ordner, modell, [_vorbild(*NEU_R)], art)
    assert eintrag["name"] == "Talblick-Rechnung-2025-03.pdf" and eintrag["herkunft"]["name"] == "muster"


def test_feld_behaelt_modellart(ordner, modell):
    eintrag = _benenne_mit(ordner, modell, [_vorbild(*NEU_R)], "Monatsrechnung")
    assert eintrag["herkunft"]["name"] == "muster" and "Monatsrechnung" not in eintrag["name"]
    assert eintrag["felder"]["was_ist_es"] == "Monatsrechnung"
    assert eintrag["herkunft"]["was_ist_es"] == "modell"


def test_bestaetigter_name_aus_muster_behaelt_das_artwort(ordner, modell, etikett):
    """Das Feld heisst «Monatsrechnung», der bestaetigte Name «Rechnung»: das Wort bleibt im Muster."""
    eintrag = _benenne_mit(ordner, modell, [_vorbild(*NEU_R)], "Monatsrechnung")
    etikett(_benannt(ordner) / eintrag["kopie"], "Gr\u00fcn\n2")
    kopien.lernen(ordner)
    gelernt = [e for e in _gedaechtnis(ordner).values() if e.get("art") == "Monatsrechnung"]
    assert [e["muster"] for e in gelernt] == [["Talblick", "Rechnung", "{datum:JJJJ-MM}"]]


def test_zaehlt_art_aus_vorbild(ordner, modell, capsys):
    """Altbestand: die Art kam frueher aus einem Vorbild. Sie wird gezaehlt, nicht angefasst."""
    sha, _ = _benenne_eines(ordner)
    stand = _stand(ordner)
    stand["dokumente"][sha]["herkunft"]["was_ist_es"] = "gedaechtnis"
    stand["dokumente"][sha]["von_nutzer"] = True
    (_benannt(ordner) / kopien.STAND).write_text(json.dumps(stand))
    capsys.readouterr()
    assert kopien.benennen(ordner, neu=True)["art_aus_vorbild"] == 1
    erste = capsys.readouterr().out.splitlines()[0]
    assert "art_aus_vorbild=1" in erste and "Talblick" not in erste
    assert _stand(ordner)["dokumente"][sha] == stand["dokumente"][sha]


def test_vorbild_ohne_art_zaehlt_nicht(ordner, modell):
    ohne = _vorbild("", "Talblick-Beilage-2025", "2026-05-01T10:00:00")
    eintrag = _benenne_mit(ordner, modell, [_vorbild(*NEU_R), ohne], "Monatsrechnung")
    assert eintrag["name"] == "Talblick-Rechnung-2025-03.pdf"


def test_ohne_eigenen_namen_macht_eine_andere_art_keinen(ordner, modell):
    eintrag = _benenne_mit(ordner, modell, [_vorbild(*NEU_R)], "Monatsrechnung", gruppe="nichts_erkennbar")
    assert eintrag["status"] == "ohne_namen" and _dateien(_benannt(ordner)) == []


# --- Muster ----------------------------------------------------------------------------------------------------

FELDER = {"gruppe": "korrespondenz", "was_ist_es": "Rechnung", "absender": "Talblick Energie AG",
          "titel": "Heizkosten Winter", "person": "", "datum": "20250112", "zeitraum": ""}


@pytest.mark.parametrize(("stamm", "muster", "absender", "name"), [
    ("Talblick-Rechnung-2025-01", ["Talblick", "Rechnung", "{datum:JJJJ-MM}"], "Talblick",
     "Talblick-Rechnung-2025-03.pdf"),
    (TOOL_NAME[:-4], ["Talblick", "Energie", "AG", "Rechnung", "{titel}", "{datum:JJJJMMTT}"], "Talblick Energie AG",
     "Talblick-Energie-AG-Rechnung-Heizkosten-Fruehling-20250315.pdf"),
    ("Rechnung-Strom-Talblick-2025", ["Rechnung", "{titel}", "Talblick", "{datum:JJJJ}"], "Talblick",
     "Rechnung-Heizkosten-Fruehling-Talblick-2025.pdf"),
    # anderes Datum als vom Werkzeug gelesen: an der Form erkannt, nicht als Titel
    ("Talblick-Heizung-Jan-Rechnung-2024-12-31", ["Talblick", "{titel}", "Rechnung", "{datum:JJJJ-MM-TT}"],
     "Talblick", "Talblick-Heizkosten-Fruehling-Rechnung-2025-03-15.pdf"),
    ("TEW-Rechnung-12-01-2025", ["TEW", "Rechnung", "{datum:TT-MM-JJJJ}"], "TEW", "TEW-Rechnung-15-03-2025.pdf"),
])
def test_muster(stamm, muster, absender, name):
    assert kopien.baue_muster(stamm, FELDER) == (muster, absender)
    assert kopien.fuelle_muster(muster, dict(FELDER, datum="20250315", titel="Heizkosten Fruehling")) == name


def test_muster_behaelt_eine_art_aus_mehreren_woertern():
    felder = dict(FELDER, was_ist_es="Rechnung Strom")
    muster, _ = kopien.baue_muster("Talblick-Rechnung-Strom-2025-01", felder)
    assert muster == ["Talblick", "Rechnung", "Strom", "{datum:JJJJ-MM}"]


def test_muster_mit_ungenauerem_datum_und_zeitraum():
    felder = dict(FELDER, zeitraum="2025-01", datum="20250203")
    muster, _ = kopien.baue_muster("Talblick-Rechnung-Januar-2025", felder)
    assert muster == ["Talblick", "Rechnung", "{zeitraum}"]
    assert kopien.fuelle_muster(muster, dict(felder, zeitraum="2025-04")) == \
        "Talblick-Rechnung-April-2025-20250203.pdf"        # 03-05x: R20 aufgehoben (F-P1-Nachtrag)
    assert kopien.datum_in_form("2025", "JJJJ-MM-TT") == ["2025"]
    assert kopien.datum_in_form("", "JJJJ") == []


@pytest.mark.parametrize(("muster", "datum", "zeitraum", "name"), [
    # Muster mit Zeitraum: ohne Zeitraum gilt das Datum als JJJJMMTT
    (["Talblick", "Rechnung", "{zeitraum}"], "20250503", "", "Talblick-Rechnung-20250503.pdf"),
    (["Talblick", "Rechnung", "{zeitraum}"], "20250503", "irgendwann", "Talblick-Rechnung-20250503.pdf"),
    (["Talblick", "Rechnung", "{zeitraum}"], "202505", "", "Talblick-Rechnung-202505.pdf"),
    (["Talblick", "Rechnung", "{zeitraum}"], "", "", "Talblick-Rechnung.pdf"),
    # 03-05x (F-P1-Nachtrag und 2026-11-30: Zeitraum und Rechnungsdatum):
    # beide Werte da, das Datum folgt dem Zeitraum
    (["Talblick", "Rechnung", "{zeitraum}"], "20250603", "2025-05", "Talblick-Rechnung-Mai-2025-20250603.pdf"),
    (["Talblick", "Rechnung", "{zeitraum}"], "202506", "2025-05", "Talblick-Rechnung-Mai-2025.pdf"),
    # Muster mit Datum: ohne Datum gilt der Zeitraum
    (["Talblick", "Rechnung", "{datum:JJJJ-MM}"], "", "2025-05", "Talblick-Rechnung-Mai-2025.pdf"),
    (["Talblick", "Rechnung", "{datum:JJJJ-MM}"], "", "", "Talblick-Rechnung.pdf"),
    (["Talblick", "Rechnung", "{datum:JJJJ-MM}"], "20250603", "2025-05", "Talblick-Rechnung-2025-06.pdf"),
    # beide Platzhalter im Muster: nichts steht doppelt
    (["Talblick", "{zeitraum}", "{datum:JJJJMMTT}"], "20250503", "", "Talblick-20250503.pdf"),
    (["Talblick", "{zeitraum}", "{datum:JJJJMMTT}"], "", "2025-05", "Talblick-Mai-2025.pdf"),
])
def test_zeitraum_und_datum_springen_fuereinander_ein(muster, datum, zeitraum, name):
    """Das Einspringen bleibt nur, wenn ein Wert fehlt (03-05x, R20 aufgehoben)."""
    assert kopien.fuelle_muster(muster, dict(FELDER, datum=datum, zeitraum=zeitraum)) == name


# --- Pruefen ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("vorschlag", "soll", "wert"), [
    ("Talblick-Rechnung-2025-01.pdf", "talblick-rechnung-2025-01.pdf", (True, 1.0)),
    ("Talblick-Rechnung-2025-02.pdf", "Talblick-Rechnung-2025-01.pdf", (False, 0.6)),
    ("", "Talblick-Rechnung-2025-01.pdf", (False, 0.0)),
])
def test_wertung(vorschlag, soll, wert):
    assert kopien.wertung(vorschlag, soll) == wert


def test_pruefen_zaehlt_vorher_nachher(ordner, modell, capsys):
    _benenne_und_korrigiere(ordner, "neu/Talblick-Rechnung-2025-01.pdf")
    kopien.lernen(ordner)
    # zweite Korrektur desselben Absenders: liefert das Muster fuer die erste und umgekehrt
    sha_b, = _lege_an(ordner, [("neu/b.pdf", TEXT_B, {})])
    modell.je_marke = {"Fruehling": dict(ANTWORT, titel="Heizkosten Fruehling", datum="2025-03-15")}
    kopien.benennen(ordner, neu=True)
    wurzel = _benannt(ordner)
    b = wurzel / _stand(ordner)["dokumente"][sha_b]["kopie"]
    os.rename(b, b.with_name("Talblick-Rechnung-2025-03-Nachtrag.pdf"))
    kopien.lernen(ordner)
    capsys.readouterr()
    assert kopien.main(["pruefen", str(ordner)]) == 0
    aus = capsys.readouterr().out
    assert "aufgaben=2" in aus and "Talblick" not in aus and GEHEIM not in aus
    verlauf = json.loads((wurzel / kopien.PRUEFUNG).read_text())["laeufe"]
    assert len(verlauf) == 1 and verlauf[0]["aufgaben"] == 2 and verlauf[0]["auftrag"]
    assert kopien.main(["pruefen", str(ordner)]) == 0
    assert "schlechter=0" in capsys.readouterr().out
    modell.antwort = dict(ANTWORT, absender="Sonstwer", was_ist_es="Brief")     # ein schlechterer Auftrag
    modell.je_marke = {}
    assert kopien.main(["pruefen", str(ordner)]) == 1
    aus = capsys.readouterr().out
    assert "schlechter=2" in aus
    assert stat.S_IMODE((wurzel / kopien.PRUEFUNG).stat().st_mode) == 0o600


def test_pruefen_ohne_korrekturen_bricht_ab(ordner, capsys):
    _lege_an(ordner, [("neu/a.pdf", TEXT_A, {})])
    kopien.benennen(ordner)
    assert kopien.main(["pruefen", str(ordner)]) == 2


def test_auftrag_wird_nach_dem_aufruf_wiederhergestellt(ordner):
    vorher = probe.AUFTRAG
    with pytest.raises(RuntimeError), kopien._auftrag_mit("zusatz"):
        assert probe.AUFTRAG.endswith("zusatz")
        raise RuntimeError
    assert vorher == probe.AUFTRAG


# --- 03-05n Task 1: Dokumentklasse als oeffentliche Huelle, Korrekturrechnung als eigene Art -----------------------

def test_dokumentklasse_wie_gleiche_dokumentart():
    """`dokumentklasse` ist dieselbe Logik wie `gleiche_dokumentart` (keine zweite Klassenlogik)."""
    assert kopien.dokumentklasse("Prämienrechnung") == kopien.dokumentklasse("Rechnung") == "rechnung"
    assert kopien.dokumentklasse("Mahnrechnung") == "mahnung"
    assert kopien.dokumentklasse("Storno-Rechnung") == "storno"
    assert kopien.dokumentklasse("Mahnrechnung") != kopien.dokumentklasse("Prämienrechnung")
    assert kopien.dokumentklasse("Storno-Rechnung") != kopien.dokumentklasse("Prämienrechnung")
    assert kopien.dokumentklasse("Mahnung zur Rechnung") == ""          # zwei Klassen: keine
    assert kopien.dokumentklasse("") == ""
    for a, b in (("Prämienrechnung", "Monatsrechnung"), ("Mahnrechnung", "Rechnung"), ("Police", "Police Hausrat"),
                 ("Storno-Rechnung", "Mahnung"), ("Korrekturrechnung", "Rechnung")):
        gleich = kopien.gleiche_dokumentart(a, b)
        assert gleich == (kopien.dokumentklasse(a) == kopien.dokumentklasse(b) != ""), (a, b)


def test_korrekturrechnung_eigene_klasse():
    """SOLL 5.5: eine korrigierte Rechnung wird nie zur «Rechnung» (Rest aus Quick 261129-mhn); Gegenprobe."""
    for art in ("Korrekturrechnung", "Korrektur-Rechnung", "Rechnung Korrektur"):
        assert kopien.dokumentklasse(art) == "korrektur", art
        assert not kopien.gleiche_dokumentart(art, "Prämienrechnung"), art
    # Gegenprobe: was vorher galt, bleibt
    assert kopien.dokumentklasse("Rechnungskorrektur") == "rechnungskorrektur"       # war nie Rechnung
    assert kopien.dokumentklasse("Schlussrechnung") == "rechnung"
    assert kopien.dokumentklasse("Mahnrechnung") == "mahnung"
    assert kopien.dokumentklasse("Proforma-Rechnung") == "proforma"
    assert kopien.gleiche_dokumentart("Korrekturrechnung", "Korrektur-Rechnung")


# --- 03-05h Task 6: Namensbereinigung in Phase 02 ------------------------------------------------------------------

def test_phase02_zaehlt_name_pruefen(ordner, modell, capsys, monkeypatch):
    """Bleibt nach dem Bereinigen kein Inhalt, zaehlt Phase 02 `name_pruefen`; die Kopie entsteht trotzdem, die
    Herkunft des Namens nennt die Meldungen."""
    monkeypatch.setattr(kopien, "BEREINIGEN_AKTIV", frozenset(kopien.BEREINIGUNG_REGELN))
    sha, = _lege_an(ordner, [("neu/b.pdf", TEXT_B, {})])
    modell.antwort = dict(ANTWORT, was_ist_es="", titel="12345678")
    zahlen = kopien.benennen(ordner)
    eintrag = _stand(ordner)["dokumente"][sha]
    assert zahlen["name_pruefen"] == 1 and eintrag["meldungen"] == ["nummer"]
    assert eintrag["herkunft"]["name_meldungen"] == "nummer"
    assert _dateien(_benannt(ordner)) == ["neu/Talblick-Energie-AG-12345678-20250112.pdf"]
    aus = capsys.readouterr().out
    assert "name_pruefen=1" in aus and "12345678" not in aus


def test_benenne_bereinigt_auch_nach_nutzer_muster(ordner, modell, monkeypatch):
    monkeypatch.setattr(kopien, "BEREINIGEN_AKTIV", frozenset({"nummer"}))
    eintrag = _benenne_mit(ordner, modell, [_vorbild(*NEU_R)], "Rechnung", titel="12345678")
    assert eintrag["name"] == "Talblick-Rechnung-2025-03.pdf" and eintrag["meldungen"] == []
    eintrag_ohne = kopien.probe.baue_name(eintrag["felder"])
    assert "12345678" in eintrag_ohne                      # das Feld bleibt wie vom Modell geliefert
