"""Eine Ruecksetz-Engine (Plan 03-05i, 03-SOLL 8, B06): Auswahl, Abhaengigkeiten, Ruecknahme als Ereignis, verlauf.

Nur erfundene Dateien in tmp, keine echten Namen, kein Modell (Attrappe), kein Netz.
"""

# ruff: noqa: F811 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import json
import re
import stat
from pathlib import Path

import pytest

import ablage_ereignisse as ae
import ablage_umzug as um
import lokal_probe as lp
from tests.test_ablage_anwenden import BANK, _schreibe, _sha, _zustand, ort, umbenennen  # noqa: F401
from tests.test_ablage_durchlauf import (SEEBLICK_NAME, SEEBLICK_ORDNER, VERS, Modell, ablage,  # noqa: F401
                                         drei_scans, durchlauf, nur_zahlen)

PROJEKT = Path(__file__).resolve().parent.parent
SOLL_A = f"{VERS}/{SEEBLICK_ORDNER}/{SEEBLICK_NAME}"
ALT_A = f"{VERS}/scan_0001.pdf"
VERLAUF_ZEILE = re.compile(r"^Verlauf: ereignisse=\d+ versionen=\d+ pfade=\d+$", re.M)


def _abgelegt(o) -> dict[str, bytes]:
    """Durchlauf ueber VERS: A (Seeblick) an den Soll-Ort, B (Bergsicht) in die Nacharbeit, C ins Archiv."""
    drei_scans(o)
    vorher = {"A": (o.wurzel / ALT_A).read_bytes()}
    assert durchlauf(o, "--ordner", VERS, "--sicherung", str(o.sichere())) == 0
    assert (o.wurzel / SOLL_A).read_bytes() == vorher["A"]
    return vorher


def _unklar(o) -> dict[str, bytes]:
    return {p: b for p, b in _zustand(o.wurzel).items() if p.startswith("98_Unklar/")}


def _ruecknahmen(o) -> list[dict]:
    return [e["daten"] for e in ae.lies(o.bereich)[0] if e["art"] == "ruecknahme"]


def _rueck_journale(o) -> list[Path]:
    return sorted(o.umzug.glob("zurueck-*.jsonl"))


# --- Task 1: Tracer --------------------------------------------------------------------------------------------

def test_tracer_datei_zurueck_und_verlauf(ablage, monkeypatch, capsys):
    monkeypatch.setattr(lp, "frage", Modell())
    vorher = _abgelegt(ablage)
    unklar = _unklar(ablage)
    assert unklar
    capsys.readouterr()
    assert ablage.main("zurueck", str(ablage.wurzel), "--datei", SOLL_A) == 0
    aus = capsys.readouterr().out
    assert (ablage.wurzel / ALT_A).read_bytes() == vorher["A"]
    assert not (ablage.wurzel / SOLL_A).exists()
    assert _unklar(ablage) == unklar                                # B bleibt
    assert len(_rueck_journale(ablage)) == 1
    (r,) = _ruecknahmen(ablage)
    assert r["auswahl"] == {"art": "datei", "wert": SOLL_A}
    assert r["ziele"] and r["ergebnis"] == "ausgefuehrt" and set(r["erledigt"]) == set(r["ziele"])
    assert "Zurueck: " in aus and "ziele=" in aus
    nur_zahlen(aus)

    assert ablage.main("verlauf", str(ablage.wurzel), ALT_A) == 0
    aus = capsys.readouterr().out
    assert VERLAUF_ZEILE.search(aus), aus
    nur_zahlen(aus)
    (seite,) = ablage.bereich.glob("verlauf-*.html")
    assert stat.S_IMODE(seite.stat().st_mode) == 0o600
    text = seite.read_text(encoding="utf-8")
    assert "<script" not in text.lower() and "http://" not in text and "https://" not in text
    assert "default-src 'none'" in text
    stellen = [text.find(w) for w in ("erfasst", "Felder", "Entscheidung", "Bewegung", "Rücknahme")]
    assert -1 not in stellen and stellen == sorted(stellen), stellen


def test_verlauf_ueber_frueheren_pfad(ablage, monkeypatch, capsys):
    monkeypatch.setattr(lp, "frage", Modell())
    _abgelegt(ablage)
    assert ablage.main("verlauf", str(ablage.wurzel), ALT_A) == 0      # frueherer Pfad vor der Ruecknahme
    assert ablage.main("zurueck", str(ablage.wurzel), "--datei", SOLL_A) == 0
    capsys.readouterr()
    assert ablage.main("verlauf", str(ablage.wurzel), SOLL_A) == 0     # frueherer Pfad nach der Ruecknahme
    aus = capsys.readouterr().out
    zahlen = dict(re.findall(r"(\w+)=(\d+)", VERLAUF_ZEILE.search(aus).group(0)))
    assert int(zahlen["pfade"]) >= 2 and int(zahlen["versionen"]) == 1
    (seite,) = ablage.bereich.glob("verlauf-*.html")
    assert "Rücknahme" in seite.read_text(encoding="utf-8")
    assert ablage.main("verlauf", str(ablage.wurzel), f"{VERS}/gibt-es-nicht.pdf") == 2


def test_zweimal_zurueck_schon_zurueck(ablage, monkeypatch, capsys):
    monkeypatch.setattr(lp, "frage", Modell())
    vorher = _abgelegt(ablage)
    assert ablage.main("zurueck", str(ablage.wurzel), "--datei", SOLL_A) == 0
    zustand = _zustand(ablage.wurzel)
    capsys.readouterr()
    assert ablage.main("zurueck", str(ablage.wurzel), "--datei", SOLL_A) == 0
    aus = capsys.readouterr().out
    assert "schon_zurueck=1" in aus and "ziele=0" in aus
    assert _zustand(ablage.wurzel) == zustand
    assert (ablage.wurzel / ALT_A).read_bytes() == vorher["A"]
    assert len(_rueck_journale(ablage)) == 1
    nur_zahlen(aus)


# --- verbesserte Datei: erfundene Verbesserung ueber anwenden (ohne ocrmypdf) -----------------------------------

def verbessere(o, rel: str, neu: bytes) -> dict:
    """Wie `ablage_verbessern._gruppe`: Original nach 99_Archiv/verbessert/, neue Fassung an den alten Pfad."""
    sicht = o.sicht()
    x = sicht.an(rel)
    bau = o.bereich / "verbessern" / "bau-1" / "neu.pdf"
    bau.parent.mkdir(parents=True, exist_ok=True)
    bau.write_bytes(neu)
    archiv = f"99_Archiv/verbessert/{rel}"
    gruppe = {"id": __import__("os").urandom(16).hex(), "art": "verbessern", "schritte": [
        {"op": "verschiebe", "exemplar": x["exemplar"], "alt": rel, "neu": archiv, "sha256": x["sha256"],
         "groesse": x["groesse"], "grund": "verbessert", "zusatz": {"herkunft": x["herkunft"] or "alt"}},
        {"op": "veroeffentliche", "quelle": "verbessern/bau-1/neu.pdf", "neu": rel, "sha256": _sha(neu),
         "grund": "verbessert", "zusatz": {"herkunft": x["herkunft"] or "alt", "beziehung": {
             "art": "verbessert", "alt": {"sha256": x["sha256"], "exemplar": x["exemplar"]}}}}],
        "soll": [{"pfad": rel, "sha256": _sha(neu)}, {"pfad": archiv, "sha256": x["sha256"]}], "nicht_mehr": []}
    datei = o.vorschlag([gruppe], art="verbessern")
    assert o.main("anwenden", str(datei), "--sicherung", str(o.sichere())) == 0
    return gruppe


SCAN = f"{BANK}/scan_0001.pdf"


def test_verbesserte_datei_ueber_engine(ort, capsys):
    alt = (ort.wurzel / SCAN).read_bytes()
    vor = ort.sicht().an(SCAN)["herkunft"]
    verbessere(ort, SCAN, b"%PDF verbessert-1")
    capsys.readouterr()
    assert ort.main("zurueck", str(ort.wurzel), "--datei", SCAN) == 0
    assert (ort.wurzel / SCAN).read_bytes() == alt
    assert (ort.wurzel / "99_Archiv" / "verbessert-zurueck" / SCAN).read_bytes() == b"%PDF verbessert-1"
    assert not (ort.wurzel / "99_Archiv" / "verbessert" / SCAN).exists()
    assert ort.sicht().an(SCAN)["herkunft"] == vor
    (r,) = _ruecknahmen(ort)
    assert r["ergebnis"] == "ausgefuehrt" and r["auswahl"]["art"] == "datei"
    aus = capsys.readouterr().out
    assert "Geheimname" not in aus and "scan_0001" not in aus


def test_datei_ohne_aenderung_nicht_verbessert(ort, capsys):
    assert ort.main("zurueck", str(ort.wurzel), "--datei", SCAN) == 2
    assert "nicht_verbessert" in capsys.readouterr().out
    assert ort.main("zurueck", str(ort.wurzel), "--datei", f"{BANK}/fehlt.pdf") == 2
    assert "nicht_vorhanden" in capsys.readouterr().out


def test_verbesserte_datei_veraendert(ort, capsys):
    verbessere(ort, SCAN, b"%PDF verbessert-1")
    (ort.wurzel / SCAN).write_bytes(b"%PDF vom Nutzer geaendert")
    zustand = _zustand(ort.wurzel)
    assert ort.main("zurueck", str(ort.wurzel), "--datei", SCAN) == 2
    assert "veraendert" in capsys.readouterr().out
    assert _zustand(ort.wurzel) == zustand
    (r,) = _ruecknahmen(ort)
    assert r["ergebnis"] == "verweigert" and r["grund"] == "veraendert"


def test_verbessern_hat_keinen_eigenen_rueckweg():
    import ablage_anwenden as aa
    import ablage_verbessern as av
    assert not hasattr(av, "zurueck_datei") and not hasattr(av, "ART_ZURUECK")
    assert "verbessern_zurueck" not in aa.ARTEN_GRUPPE
    assert "zurueck" in aa.ARTEN_GRUPPE and "zurueck" in aa.ARTEN_VORSCHLAG
    with pytest.raises(SystemExit) as fehler:
        av.main(["zurueck", "/tmp/x", "--datei", "a.pdf"])
    assert fehler.value.code == 2


# --- Journal-Rueckweg ueber die Engine --------------------------------------------------------------------------

@pytest.mark.parametrize("alle", [False, True])
def test_journal_rueckweg_ueber_engine(ort, capsys, alle):
    sicht = ort.sicht()
    vorher = _zustand(ort.wurzel)
    datei = ort.vorschlag([umbenennen(sicht, SCAN, f"{BANK}/Bank-Kontoauszug-20240131.pdf")])
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere())) == 0
    (journal,) = ort.umzug.glob("journal-*.jsonl")
    assert ort.main("zurueck", *(["--alle"] if alle else [journal.name])) == 0
    assert _zustand(ort.wurzel) == vorher
    (r,) = _ruecknahmen(ort)
    assert r["auswahl"] == {"art": "journal", "wert": journal.name}
    assert r["ergebnis"] == "ausgefuehrt" and r["ziele"] and r["journal"].startswith("zurueck-")
    capsys.readouterr()
    assert ort.main("zurueck", journal.name) == 0                          # schon zurueckgenommen: nichts bewegt
    assert "schon_zurueck=1" in capsys.readouterr().out
    assert _zustand(ort.wurzel) == vorher and len(_ruecknahmen(ort)) == 1


def test_arten_der_ruecknahme():
    assert {"ruecknahme", "stufe_zurueck"} <= set(ae.ARTEN)
    assert "ablage_zurueck.py" in ae.CODESTAND_DATEIEN
    import ablage_register as ar
    assert {"ruecknahme", "stufe_zurueck"} <= set(ar.FELDER)


def test_rohlesung_ueberlebt_neu_einlesen(tmp_path):
    """03-05s: Rohlesungen sind Beobachtungen ohne Rueckweg; neu-einlesen und das Aufraeumen der Seiten lassen
    `lesungen/` stehen (nur `seiten/`, `text/`, `bilder/`, `vorschau/` gehoeren zur Aufbereitung je Inhalt)."""
    import ablage_benennen as ab
    import ablage_zurueck as az
    import lokal_aufbereiten as auf

    assert {"rohlesung", "datumskandidaten"} <= set(az.NICHT_RUECKNEHMBAR)
    assert "lesungen" not in ab.AUSGABEN
    sha = "e" * 64
    roh = tmp_path / "lesungen" / sha[:2] / f"{sha}-1-vision-{'0' * 12}.json.gz"
    for datei in (roh, tmp_path / "seiten" / f"{sha}-1.jpg", tmp_path / "text" / f"{sha}.txt"):
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_bytes(b"erfunden")
    roh.chmod(0o400)
    auf._leere_seiten(tmp_path, sha)
    auf._entferne_ausgaben(tmp_path, sha)
    assert roh.read_bytes() == b"erfunden"
    assert not (tmp_path / "seiten" / f"{sha}-1.jpg").exists() and not (tmp_path / "text" / f"{sha}.txt").exists()


def test_befehl_verlauf_hilfe(capsys):
    import ablage_benennen as ab
    with pytest.raises(SystemExit) as ende:
        ab.main(["verlauf", "--help"])
    assert ende.value.code == 0
    assert "REL" in capsys.readouterr().out


def test_um_zurueck_unveraendert_als_mechanik():
    assert callable(um.zurueck)


# --- Task 2: Lauf, bis, Abhaengigkeiten, Gruppe, Vorschau -------------------------------------------------------

WOHNEN_A = f"05_Wohnen-{__import__('tests.test_ablage_anwenden', fromlist=['GEHEIM']).GEHEIM}/Miete.pdf"
ZURUECK_ZEILE = re.compile(r"^Zurueck: ziele=\d+ abhaengige=\d+ verweigert=\d+ schon_zurueck=\d+ zurueck=\d+ "
                           r"logisch=\d+$", re.M)


def _benenne(o, alt: str, neu: str) -> str:
    """Ein eigenes anwenden je Umbenennung; Rueckgabe: ID des Ereignisses `exemplar_ort` dieser Bewegung."""
    datei = o.vorschlag([umbenennen(o.sicht(), alt, neu)])
    assert o.main("anwenden", str(datei), "--sicherung", str(o.sichere())) == 0
    x = o.sicht().an(neu)
    return [e for e in o.ereignisse("exemplar_ort") if e["daten"]["exemplar"] == x["exemplar"]][-1]["id"]


def test_auswahl_lauf(ablage, monkeypatch, capsys):
    monkeypatch.setattr(lp, "frage", Modell())
    drei_scans(ablage)
    vorher = _zustand(ablage.wurzel)
    assert durchlauf(ablage, "--ordner", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert _zustand(ablage.wurzel) != vorher
    (lauf,) = [e for e in ae.lies(ablage.bereich)[0] if e["art"] == "durchlauf"]
    capsys.readouterr()
    assert ablage.main("zurueck", str(ablage.wurzel), "--lauf", lauf["id"]) == 0
    aus = capsys.readouterr().out
    assert _zustand(ablage.wurzel) == vorher
    assert "ziele=3" in aus and "abhaengige=0" in aus
    (r,) = _ruecknahmen(ablage)
    assert r["auswahl"] == {"art": "lauf", "wert": lauf["id"]} and r["ergebnis"] == "ausgefuehrt"
    nur_zahlen(aus)


def test_auswahl_bis(ort, capsys):
    _benenne(ort, SCAN, f"{BANK}/Eins.pdf")
    vorher = _zustand(ort.wurzel)
    ab_hier = _benenne(ort, f"{BANK}/scan_0002.pdf", f"{BANK}/Zwei.pdf")
    _benenne(ort, WOHNEN_A, WOHNEN_A.replace("Miete", "Drei"))
    assert ort.main("zurueck", str(ort.wurzel), "--bis", ab_hier) == 0
    assert _zustand(ort.wurzel) == vorher                        # Eins bleibt, Zwei und Drei zurueck
    assert "ziele=2" in capsys.readouterr().out


def _eingeordnet_und_verbessert(o) -> tuple[str, bytes]:
    alt = (o.wurzel / SCAN).read_bytes()
    einordnung = _benenne(o, SCAN, f"{BANK}/Absender/A.pdf")
    verbessere(o, f"{BANK}/Absender/A.pdf", b"%PDF verbessert-A")
    return einordnung, alt


def test_abhaengig_verweigert_exit_2(ort, capsys):
    einordnung, _alt = _eingeordnet_und_verbessert(ort)
    zustand = _zustand(ort.wurzel)
    capsys.readouterr()
    assert ort.main("zurueck", str(ort.wurzel), "--datei", f"{BANK}/Absender/A.pdf", "--bis", einordnung) == 2
    aus = capsys.readouterr().out
    assert "abhaengige=1" in aus and "verweigert=1" in aus
    assert _zustand(ort.wurzel) == zustand
    (r,) = _ruecknahmen(ort)
    assert (r["ergebnis"], r["modus"], r["grund"]) == ("verweigert", "verweigert", "abhaengig")
    assert len(r["abhaengige"]) == 2                                # beide Schritte der Verbesserung
    _nur_zahlen_anwenden(aus)


def _nur_zahlen_anwenden(text: str) -> None:
    assert "Geheimname" not in text and "scan_0001" not in text and "Absender" not in text


def test_mit_abhaengigen_lifo(ort, capsys):
    einordnung, alt = _eingeordnet_und_verbessert(ort)
    assert ort.main("zurueck", str(ort.wurzel), "--datei", f"{BANK}/Absender/A.pdf", "--bis", einordnung,
                    "--mit-abhaengigen") == 0
    assert (ort.wurzel / SCAN).read_bytes() == alt
    assert (ort.wurzel / "99_Archiv" / "verbessert-zurueck" / BANK / "Absender" / "A.pdf").read_bytes() \
        == b"%PDF verbessert-A"
    assert not (ort.wurzel / BANK / "Absender" / "A.pdf").exists()
    assert not list((ort.wurzel / "99_Archiv" / "verbessert").rglob("*.pdf"))
    journale = sorted(_rueck_journale(ort), key=lambda p: json.loads(p.read_text("ascii").splitlines()[0])
                      ["erstellt_ns"])
    zuerst = [json.loads(z) for z in journale[0].read_text("ascii").splitlines()]
    assert any("verbessert-zurueck" in str(z.get("neu")) for z in zuerst)      # die Verbesserung zuerst (LIFO)
    (r,) = _ruecknahmen(ort)
    assert r["modus"] == "mit" and r["ergebnis"] == "ausgefuehrt" and len(r["erledigt"]) == 3
    _nur_zahlen_anwenden(capsys.readouterr().out)


def test_nutzer_bewegung_blockiert(ort, capsys):
    _benenne(ort, SCAN, f"{BANK}/Eins.pdf")
    (ort.wurzel / "Nutzer").mkdir()
    (ort.wurzel / BANK / "Eins.pdf").rename(ort.wurzel / "Nutzer" / "Eins.pdf")    # Der Nutzer im Finder
    zustand = _zustand(ort.wurzel)
    for zusatz in ([], ["--mit-abhaengigen"]):
        assert ort.main("zurueck", str(ort.wurzel), "--datei", "Nutzer/Eins.pdf", *zusatz) == 2
        assert "nutzer_bewegt" in capsys.readouterr().out
        assert _zustand(ort.wurzel) == zustand
    assert [r["grund"] for r in _ruecknahmen(ort)] == ["nutzer_bewegt", "nutzer_bewegt"]


def test_doppelt_abhaengig(ort, capsys):
    k_alt = (ort.wurzel / SCAN).read_bytes()
    _schreibe(ort.wurzel, "05_Wohnen-Geheimname-Xylophon/Kopie.pdf", k_alt)
    _benenne(ort, SCAN, f"{BANK}/Absender/K.pdf")
    sicht = ort.sicht()
    k, d = sicht.an(f"{BANK}/Absender/K.pdf"), sicht.an("05_Wohnen-Geheimname-Xylophon/Kopie.pdf")
    ziel = "99_Archiv/doppelt/05_Wohnen-Geheimname-Xylophon/Kopie.pdf"
    gruppe = {"id": __import__("os").urandom(16).hex(), "art": "doppelt_bytegleich",
              "behalten": {"exemplar": k["exemplar"], "pfad": k["pfad"], "sha256": k["sha256"]},
              "schritte": [{"op": "verschiebe", "exemplar": d["exemplar"], "alt": d["pfad"], "neu": ziel,
                            "sha256": d["sha256"], "groesse": d["groesse"], "grund": "doppelt",
                            "zusatz": {"behalten": k["pfad"], "herkunft": "werkzeug"}}],
              "soll": [{"pfad": ziel, "sha256": d["sha256"]}], "nicht_mehr": [{"pfad": d["pfad"]}]}
    datei = ort.vorschlag([gruppe], art="doppelt_bytegleich")
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere())) == 0
    assert [b["daten"]["art"] for b in ort.ereignisse("beziehung")] == ["doppelt"]
    zustand = _zustand(ort.wurzel)
    capsys.readouterr()
    assert ort.main("zurueck", str(ort.wurzel), "--datei", f"{BANK}/Absender/K.pdf") == 2
    assert "abhaengige=1" in capsys.readouterr().out
    assert _zustand(ort.wurzel) == zustand
    assert ort.main("zurueck", str(ort.wurzel), "--datei", f"{BANK}/Absender/K.pdf", "--mit-abhaengigen") == 0
    assert (ort.wurzel / SCAN).read_bytes() == k_alt
    assert (ort.wurzel / "05_Wohnen-Geheimname-Xylophon" / "Kopie.pdf").read_bytes() == k_alt
    assert not (ort.wurzel / ziel).exists()


def test_gruppe_atomar(ort):
    alt = (ort.wurzel / SCAN).read_bytes()
    verbessere(ort, SCAN, b"%PDF verbessert-1")
    nur_bewegung = [e for e in ort.ereignisse("exemplar_ort") if e["daten"]["neu"].startswith("99_Archiv/")][-1]
    assert ort.main("zurueck", str(ort.wurzel), "--bis", nur_bewegung["id"]) == 0
    assert (ort.wurzel / SCAN).read_bytes() == alt
    assert (ort.wurzel / "99_Archiv" / "verbessert-zurueck" / SCAN).read_bytes() == b"%PDF verbessert-1"
    (r,) = _ruecknahmen(ort)
    assert len(r["ziele"]) == 2 and set(r["erledigt"]) == set(r["ziele"])     # beide Schritte der Gruppe


def test_vorschau_seite(ort, capsys):
    _benenne(ort, SCAN, f"{BANK}/Eins.pdf")
    capsys.readouterr()
    assert ort.main("zurueck", str(ort.wurzel), "--datei", f"{BANK}/Eins.pdf") == 0
    aus = capsys.readouterr().out
    assert ZURUECK_ZEILE.search(aus), aus
    _nur_zahlen_anwenden(aus)
    seite = ort.bereich / "zurueck-vorschau.html"
    assert stat.S_IMODE(seite.stat().st_mode) == 0o600
    text = seite.read_text(encoding="utf-8")
    assert "default-src 'none'" in text and "<script" not in text.lower() and "https://" not in text
    assert "Eins.pdf" in text and "Ziel" in text


def test_lauf_nach_datei_rueckweg_uebergeht(ort, capsys):
    sicht = ort.sicht()
    vorher = _zustand(ort.wurzel)
    datei = ort.vorschlag([umbenennen(sicht, SCAN, f"{BANK}/Eins.pdf"),
                           umbenennen(sicht, f"{BANK}/scan_0002.pdf", f"{BANK}/Zwei.pdf")])
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere())) == 0
    (journal,) = ort.umzug.glob("journal-*.jsonl")
    assert ort.main("zurueck", str(ort.wurzel), "--datei", f"{BANK}/Eins.pdf") == 0
    assert (ort.wurzel / SCAN).is_file() and (ort.wurzel / BANK / "Zwei.pdf").is_file()
    capsys.readouterr()
    assert ort.main("zurueck", journal.name) == 0
    assert "schon_zurueck=1" in capsys.readouterr().out
    assert _zustand(ort.wurzel) == vorher
    assert [r["auswahl"]["art"] for r in _ruecknahmen(ort)] == ["datei", "journal"]


# --- Task 3: logische Ruecknahme, Wiederaufbau, Absturz, nur die Engine ruft den Journal-Rueckweg -------------

def _dokument(o, rel: str) -> tuple[ae.Sicht, dict]:
    sicht = o.sicht()
    return sicht, sicht.an(rel)


def _logisch(o, art: str) -> tuple[str, dict]:
    """Zwei Ereignisse derselben Art am Dokument; Rueckgabe: ID des neueren und der Stand nach dem aelteren."""
    sicht, x = _dokument(o, SCAN)
    dokument = sicht.dokument(x["exemplar"])
    with ae.Schreiber(o.bereich, o.bereich.name, "test") as s:
        if art == "felder":
            s.schreibe("felder", {"dokument": dokument, "exemplar": x["exemplar"], "sha256": x["sha256"],
                                  "felder": {"absender": "Erfunden AG", "titel": "Eins"}, "quelle": "regel",
                                  "vorschlag": None, "gruppe": None})
            neu = s.schreibe("felder", {"dokument": dokument, "exemplar": x["exemplar"], "sha256": x["sha256"],
                                        "felder": {"absender": "Erfunden AG", "titel": "Zwei"}, "quelle": "modell",
                                        "vorschlag": None, "gruppe": None})
            return neu, {"felder": {"absender": "Erfunden AG", "titel": "Eins"}}
        neu = s.schreibe(art, {"dokument": dokument, "exemplar": x["exemplar"], "feld": "name", "wert": x["name"],
                               "wie": "nutzer", "korrektur": False, "ereignis": None})
        return neu, {"bestaetigungen": {}}


@pytest.mark.parametrize("art", ["felder", "bestaetigung", "markierung", "alias", "jahresordner"])
def test_logische_ruecknahme(ort, capsys, art):
    if art not in ae.ARTEN:
        pytest.skip(f"Ereignisart {art} entsteht erst mit 05g/05h; die Engine fuehrt sie schon in LOGISCH")
    import ablage_zurueck as az
    assert art in az.LOGISCH
    neu, erwartet = _logisch(ort, art)
    zustand = _zustand(ort.wurzel)
    capsys.readouterr()
    assert ort.main("zurueck", str(ort.wurzel), "--bis", neu) == 0
    assert "logisch=1" in capsys.readouterr().out
    assert _zustand(ort.wurzel) == zustand                           # keine Datei bewegt
    assert not _rueck_journale(ort)
    sicht, x = _dokument(ort, SCAN)
    dokument = sicht.dokument(x["exemplar"])
    if art == "felder":
        assert sicht.felder(dokument) == erwartet["felder"]
    else:
        assert sicht.bestaetigungen(dokument) == erwartet["bestaetigungen"]
    (r,) = _ruecknahmen(ort)
    assert r["erledigt"] == [neu] and r["ergebnis"] == "ausgefuehrt"
    assert ort.main("zurueck", str(ort.wurzel), "--bis", neu) == 0     # nie zweimal
    assert len(_ruecknahmen(ort)) == 1


def test_wiederaufbau_mit_ruecknahmen(ort):
    import ablage_register as ar
    neu, _erwartet = _logisch(ort, "felder")
    _benenne(ort, SCAN, f"{BANK}/Eins.pdf")
    assert ort.main("zurueck", str(ort.wurzel), "--datei", f"{BANK}/Eins.pdf") == 0
    assert ort.main("zurueck", str(ort.wurzel), "--bis", neu) == 0
    ae.nachtragen(ort.bereich, ort.umzug)
    laufend = ae.Sicht(ae.lies(ort.bereich)[0])
    ar.neu_aufbauen(ort.bereich)
    conn = ar.oeffne(ar.register_fuer(ort.bereich))
    try:
        neu_gebaut = ae.Sicht(ar.ereignisse(conn, ae.ARTEN))
    finally:
        conn.close()
    for sicht in (laufend, neu_gebaut):
        assert sicht.felder(sicht.dokument(sicht.an(SCAN)["exemplar"])) == {"absender": "Erfunden AG",
                                                                         "titel": "Eins"}
    assert {(x["pfad"], x["sha256"]) for x in laufend.aktuelle()} == \
        {(x["pfad"], x["sha256"]) for x in neu_gebaut.aktuelle()}
    for d in laufend.dokumente():
        assert laufend.felder(d) == neu_gebaut.felder(d) and laufend.bestaetigungen(d) == neu_gebaut.bestaetigungen(d)


ABSTURZ_ZURUECK = """
import os, sys
from pathlib import Path
sys.path.insert(0, {projekt!r})
import ablage_anwenden as aa
import ablage_freigabe as af
import ablage_umzug as um
import ablage_zurueck as az
af.FREIGABE = Path(sys.argv[1])
basis, umzug, wurzel = (Path(p) for p in sys.argv[2:5])
rel = sys.argv[5]
aufrufe = []

def verschieben(quelle, ziel):
    aufrufe.append(1)
    if len(aufrufe) == 2:
        os._exit(9)                                  # nach dem ersten von zwei Schritten
    um.verschiebe_ohne_ueberschreiben(quelle, ziel)

echt = aa.anwenden
aa.anwenden = lambda *a, **k: echt(*a, **{{**k, "verschieben": verschieben}})
az.zuruecknehmen(wurzel, basis, umzug, "datei", rel, melde=lambda _t: None)
"""


def test_absturz_mitten_in_der_ruecknahme(ort, capsys):
    import subprocess
    import sys

    import ablage_freigabe as af
    sicht = ort.sicht()
    vorher = _zustand(ort.wurzel)
    zwei = umbenennen(sicht, SCAN, f"{BANK}/Eins.pdf")
    zweiter = umbenennen(sicht, f"{BANK}/scan_0002.pdf", f"{BANK}/Zwei.pdf")
    zwei["schritte"] += zweiter["schritte"]
    zwei["soll"] += zweiter["soll"]
    zwei["nicht_mehr"] += zweiter["nicht_mehr"]
    datei = ort.vorschlag([zwei])                                   # eine Gruppe, zwei Schritte
    assert ort.main("anwenden", str(datei), "--sicherung", str(ort.sichere())) == 0
    skript = ort.tmp / "absturz_zurueck.py"
    skript.write_text(ABSTURZ_ZURUECK.format(projekt=str(PROJEKT)))
    lauf = subprocess.run([sys.executable, str(skript), str(af.FREIGABE), str(ort.basis), str(ort.umzug),
                           str(ort.wurzel), f"{BANK}/Eins.pdf"], capture_output=True, timeout=120, check=False)
    assert lauf.returncode == 9, lauf.stderr[-2000:]
    halb = _zustand(ort.wurzel)
    assert halb != vorher and len([p for p in halb if p.startswith(BANK)]) == 2
    assert not _ruecknahmen(ort)
    assert ort.main("zurueck", str(ort.wurzel), "--datei", f"{BANK}/Eins.pdf") == 0
    assert _zustand(ort.wurzel) == vorher                           # vervollstaendigt, nie doppelt bewegt
    (r,) = _ruecknahmen(ort)
    assert r["ergebnis"] == "ausgefuehrt" and len(r["erledigt"]) == 2
    absichten = [e["daten"]["ergebnis"] for e in ort.ereignisse("absicht")]
    assert "nicht_ausgefuehrt" in absichten or "ausgefuehrt" in absichten


def test_nur_engine_ruft_journal_zurueck():
    treffer = []
    for datei in sorted(PROJEKT.glob("*.py")):
        if datei.name in ("ablage_umzug.py", "ablage_zurueck.py"):
            continue
        if re.search(r"\bum\.zurueck\(", datei.read_text(encoding="utf-8")):
            treffer.append(datei.name)
    assert treffer == []


# --- 03-05v Task 1: alte Jahresordner-Entscheide bleiben lesbar -------------------------------------------------------

def test_verlauf_alter_jahresordner():
    """Die Art `jahresordner` bleibt in `ae.ARTEN`, `LOGISCH` und der Sicht; `verlauf` zeigt sie als Geschichte."""
    import ablage_zurueck as az
    assert "jahresordner" in ae.ARTEN and "jahresordner" in az.LOGISCH
    e = {"id": "j1", "art": "jahresordner", "ns": 1, "lauf": "l",
         "daten": {"themenordner": "04_Test", "absenderordner": "Muster", "absender_id": "", "wie": "nutzer",
                   "anzahl": 3, "quelle": "d1"}}
    assert az._etikett(e) == "Jahresordner (gilt nicht mehr, Entscheid 2026-11-30)"
    assert ae.Sicht([e]).jahresordner()[0]["absenderordner"] == "Muster"
