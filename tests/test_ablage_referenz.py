"""Referenzordner pruefen (Plan 03-05f, 03-SOLL 12 Punkt 3): `ablage_benennen.py referenz WURZEL --ordner REL`.

Der Nutzer prueft im Finder: gruenes Etikett = bestaetigt, umbenennen oder verschieben = korrigiert. `referenz` liest das als
`bestaetigung` je Feld ein, zeigt eine Seite ohne Netz und Skript und schreibt den Evaluationskorpus (0400).

Nur erfundene Dateien in tmp, keine echten Namen. Das Modell ist ersetzt (Attrappe `Modell` aus 05e). Finder-Etiketten:
unter macOS echt (erweitertes Attribut), sonst ersetzt `gruen` das Lesen des Attributs je Dateinummer (das Etikett
folgt der Datei beim Umbenennen und geht mit einer neuen Datei verloren, wie im Finder).
"""

# ruff: noqa: F811, F401 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import json
import os
import plistlib
import posixpath
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

import ablage_ereignisse as ae
import ablage_lernen as al
import lokal_probe as lp
from tests.test_ablage_benennen_vorschlag import JA, Ort
from tests.test_ablage_dokument import _verbessere
from tests.test_ablage_durchlauf import (
    BERGSICHT,
    SEEBLICK,
    VERS,
    WOHNEN,
    Modell,
    _scan,
    ablage,
    ablage_mit,
    attrappe,
    durchlauf,
    nur_zahlen,
)
from tests.test_ablage_lernen import _etikett, _finder
from tests.test_lokal_aufbereiten import GEHEIM

PROJEKT = Path(__file__).resolve().parent.parent
REFERENZZEILE = re.compile(r"^Referenz: gesamt=\d+ bestaetigt=\d+ korrigiert=\d+ offen=\d+ ausgenommen=\d+ "
                           r"duplikat=\d+$")
OFFENZEILE = re.compile(r"^Offen: konflikt=\d+ teilweise=\d+ ungeprueft=\d+$")
KORPUSZEILE = re.compile(r"^Korpus: zeilen=\d+ neue_fassung=[01]$")
R3 = {"dokument", "version_sha256", "name", "themenordner", "ort", "felder", "wie", "korrektur", "ereignisse",
      "codestand", "modell", "durchlauf"}


@pytest.fixture
def gruen(monkeypatch):
    """Setzt ein gruenes Finder-Etikett auf eine Datei (macOS echt, sonst je Dateinummer ersetzt)."""
    if sys.platform == "darwin":
        return lambda pfad: _etikett(pfad, ["Grün\n2"])
    marken: dict[tuple[int, int], bytes] = {}
    echt = al._attribut

    def attribut(pfad, name):
        if name != al.ETIKETT_ATTRIBUT:
            return echt(pfad, name)
        try:
            st = os.stat(pfad, follow_symlinks=False)
        except OSError:
            return None
        return marken.get((st.st_dev, st.st_ino))

    monkeypatch.setattr(al, "_attribut", attribut)

    def setze(pfad):
        st = os.stat(pfad, follow_symlinks=False)
        marken[(st.st_dev, st.st_ino)] = plistlib.dumps(["Grün\n2"], fmt=plistlib.FMT_BINARY)

    return setze


def referenz(o: Ort, rel: str = VERS) -> int:
    return o.main("referenz", str(o.wurzel), "--ordner", rel)


def sicht(o: Ort) -> ae.Sicht:
    return ae.Sicht(ae.lies(o.bereich)[0])


def pfad(o: Ort, dokument: str) -> str:
    s = sicht(o)
    for kennung in reversed(s.versionen(dokument)):
        x = s.x.get(kennung)
        if x is not None and not x["fehlt"]:
            return x["pfad"]
    raise AssertionError("Dokument fehlt")


def drei_fertig(o: Ort, monkeypatch, capsys) -> list[str]:
    """Drei erfundene Policen (Regel → fertig im Absenderordner); Rueckgabe: Dokumente A, B, C in Pfadfolge."""
    antworten: dict = {}
    for nr in (1, 2, 3):
        _scan(o, f"{VERS}/scan_000{nr}.pdf", f"Merkwort0{nr}X", SEEBLICK, antworten, nr)
    monkeypatch.setattr(lp, "frage", Modell(antworten))
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 0
    aus = capsys.readouterr().out
    assert "Durchlauf: gesamt=3 fertig=3 " in aus, aus
    (menge,) = [e for e in ae.lies(o.bereich)[0] if e["art"] == "referenzmenge"]
    return sorted(menge["daten"]["dokumente"], key=lambda d: pfad(o, d))


def bestaetigungen(o: Ort, dokument: str) -> dict[str, dict]:
    return sicht(o).bestaetigungen(dokument)


def nur_referenzzahlen(text: str) -> None:
    """Am Bildschirm nur feste Zeilen mit Zahlen; kein Name, kein Merkwort, kein Geheimwort."""
    nur_zahlen(text)
    for verboten in ("Merkwort", "Korrigiert", "Vertrag", "Hausrat", ".pdf"):
        assert verboten not in text, verboten
    for zeile in text.splitlines():
        if zeile.startswith("Referenz:"):
            assert REFERENZZEILE.match(zeile), zeile
        elif zeile.startswith("Offen:"):
            assert OFFENZEILE.match(zeile), zeile
        elif zeile.startswith("Korpus:"):
            assert KORPUSZEILE.match(zeile), zeile


def zahlen(text: str, prefix: str = "Referenz:") -> dict[str, int]:
    (zeile,) = [z for z in text.splitlines() if z.startswith(prefix) and "=" in z]
    return {k: int(v) for k, v in (teil.split("=") for teil in zeile.split()[1:])}


def korpus(o: Ort) -> list[Path]:
    ordner = o.bereich / "korpus"
    return sorted(ordner.glob("referenz-*.jsonl")) if ordner.is_dir() else []


def zeilen(datei: Path) -> list[dict]:
    return [json.loads(z) for z in datei.read_text(encoding="ascii").splitlines() if z.strip()]


# --- Task 1: Tracer ------------------------------------------------------------------------------------------------

def test_tracer_bestaetigt_korrigiert_offen(ablage, monkeypatch, capsys, gruen):
    """Der Nutzer bestaetigt A (Etikett), korrigiert den Namen von B (Finder), laesst C offen."""
    a, b, c = drei_fertig(ablage, monkeypatch, capsys)
    pa, pb = pfad(ablage, a), pfad(ablage, b)
    gruen(ablage.wurzel / pa)
    neu_b = f"{posixpath.dirname(pb)}/Seeblick-{GEHEIM}-Korrigiert-20240103.pdf"
    _finder(ablage, pb, neu_b)
    assert referenz(ablage) == 0
    aus = capsys.readouterr().out
    assert "Referenz: gesamt=3 bestaetigt=1 korrigiert=0 offen=2 ausgenommen=0 duplikat=0" in aus
    ba = bestaetigungen(ablage, a)
    assert {f: (d["wert"], d["wie"], d["korrektur"]) for f, d in ba.items()} == {
        "name": (posixpath.basename(pa), "etikett", False),
        "themenordner": (VERS, "etikett", False),
        "ort": (posixpath.dirname(pa), "etikett", False)}
    bb = bestaetigungen(ablage, b)
    assert set(bb) == {"name"} and bb["name"]["korrektur"] is True and bb["name"]["wie"] == "finder"
    assert bb["name"]["wert"] == posixpath.basename(neu_b)
    assert bestaetigungen(ablage, c) == {}
    nur_referenzzahlen(aus)
    gruen(ablage.wurzel / neu_b)                                     # B: Name korrigiert, Rest bestaetigt
    assert referenz(ablage) == 0
    aus = capsys.readouterr().out
    assert "Referenz: gesamt=3 bestaetigt=1 korrigiert=1 offen=1 ausgenommen=0 duplikat=0" in aus
    bb = bestaetigungen(ablage, b)
    assert (bb["name"]["wie"], bb["name"]["korrektur"]) == ("finder", True)
    assert (bb["ort"]["wie"], bb["ort"]["korrektur"]) == ("etikett", False)
    nur_referenzzahlen(aus)


def _zwei_geprueft(o: Ort, monkeypatch, capsys, gruen) -> tuple[str, str, str, str]:
    """A bestaetigt, B korrigiert (Finder + Etikett), C offen; Rueckgabe: A, B, C, neuer Name von B."""
    a, b, c = drei_fertig(o, monkeypatch, capsys)
    gruen(o.wurzel / pfad(o, a))
    pb = pfad(o, b)
    neu_b = f"{posixpath.dirname(pb)}/Seeblick-{GEHEIM}-Korrigiert-20240103.pdf"
    _finder(o, pb, neu_b)
    gruen(o.wurzel / neu_b)
    return a, b, c, neu_b


def test_seite_ohne_netz_und_skript(ablage, monkeypatch, capsys, gruen):
    a, b, c, neu_b = _zwei_geprueft(ablage, monkeypatch, capsys, gruen)
    assert referenz(ablage) == 0
    aus = capsys.readouterr().out
    seite = ablage.bereich / "referenz.html"
    assert stat.S_IMODE(seite.stat().st_mode) == 0o600
    text = seite.read_text(encoding="utf-8")
    assert "default-src 'none'" in text
    for verboten in ("<script", "<form", "<button", "<input", "<iframe", "<link", "onclick", "javascript:"):
        assert verboten not in text.lower(), verboten
    assert not re.search(r"https?://", text)
    assert text.count('class="karte ') == 3
    for zustand in ("bestätigt", "korrigiert", "offen"):
        assert f'class="karte {zustand}' in text or f">{zustand}<" in text, zustand
    assert "scan_0001.pdf" in text and "scan_0002.pdf" in text and "scan_0003.pdf" in text     # Name vorher
    assert posixpath.basename(neu_b) in text and posixpath.basename(pfad(ablage, a)) in text       # jetzt
    assert "→" in text
    assert "data:image/" in text                                       # Vorschau Seite 1
    assert GEHEIM in text and GEHEIM not in aus
    assert "Referenz: gesamt=3 bestaetigt=1 korrigiert=1 offen=1" in text
    nur_referenzzahlen(aus)


def test_korpus_unveraenderlich(ablage, monkeypatch, capsys, gruen):
    a, b, c = drei_fertig(ablage, monkeypatch, capsys)
    gruen(ablage.wurzel / pfad(ablage, a))
    assert referenz(ablage) == 0
    (erste,) = korpus(ablage)
    assert [z["dokument"] for z in zeilen(erste)] == [a]
    pb = pfad(ablage, b)
    neu_b = f"{posixpath.dirname(pb)}/Seeblick-{GEHEIM}-Korrigiert-20240103.pdf"
    _finder(ablage, pb, neu_b)
    gruen(ablage.wurzel / neu_b)
    assert referenz(ablage) == 0
    aus = capsys.readouterr().out
    vorher, neu = korpus(ablage)
    assert vorher == erste
    assert stat.S_IMODE(neu.stat().st_mode) == 0o400 and stat.S_IMODE(erste.stat().st_mode) == 0o400
    with pytest.raises(PermissionError):
        neu.open("ab")
    liste = zeilen(neu)
    assert {z["dokument"] for z in liste} == {a, b}                   # C ist offen: nicht im Korpus
    for z in liste:
        assert set(z) >= R3, z
        assert z["felder"]["herkunft"] in ("regel", "modell", "nutzer", "phase02")
        assert z["version_sha256"] == sicht(ablage).x[sicht(ablage).an(pfad(ablage, z["dokument"]))["exemplar"]][
            "sha256"]
        assert z["ereignisse"] and all(isinstance(k, str) for k in z["ereignisse"])
    zb = next(z for z in liste if z["dokument"] == b)
    assert zb["name"] == posixpath.basename(neu_b) and zb["korrektur"]["name"] is True
    assert zb["korrektur"]["ort"] is False and zb["wie"]["name"] == "finder"
    za = next(z for z in liste if z["dokument"] == a)
    assert za["korrektur"] == {"name": False, "themenordner": False, "ort": False}
    assert za["ort"] == posixpath.dirname(pfad(ablage, a)) and za["themenordner"] == VERS
    ereignisse = [e for e in ae.lies(ablage.bereich)[0] if e["art"] == "korpus"]
    assert [e["daten"]["datei"] for e in ereignisse] == [erste.name, neu.name]
    import hashlib
    assert ereignisse[-1]["daten"]["sha256"] == hashlib.sha256(neu.read_bytes()).hexdigest()
    assert ereignisse[-1]["daten"]["anzahl"] == 2
    nur_referenzzahlen(aus)


def test_referenz_nur_zahlen(ablage, monkeypatch, capsys, gruen):
    assert referenz(ablage) == 2                                       # ohne Durchlauf: Abbruch
    aus = capsys.readouterr().out
    assert "zuerst durchlauf" in aus
    a, b, c, neu_b = _zwei_geprueft(ablage, monkeypatch, capsys, gruen)
    assert referenz(ablage) == 0
    aus = capsys.readouterr().out
    nur_referenzzahlen(aus)
    werte = zahlen(aus)
    assert werte["gesamt"] == sum(werte[k] for k in ("bestaetigt", "korrigiert", "offen", "ausgenommen",
                                                      "duplikat"))
    offen = zahlen(aus, "Offen:")
    assert sum(offen.values()) == werte["offen"]
    assert any(z.startswith("Korpus: ") for z in aus.splitlines())


def test_befehl_referenz_hilfe():
    lauf = subprocess.run([sys.executable, "ablage_benennen.py", "referenz", "--help"], cwd=PROJEKT,
                          capture_output=True, text=True, timeout=120, check=False)
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    assert "--ordner" in lauf.stdout


# --- Task 2: Korrekturfaelle, Idempotenz, verlorenes Etikett, Konflikt, Attrappe 38 -------------------------------

def test_korrektur_ort_und_name(ablage, monkeypatch, capsys, gruen):
    """Verschieben in einen anderen Themenordner: Themenordner und Ort korrigiert; dazu umbenennen: alle drei."""
    a, b, c = drei_fertig(ablage, monkeypatch, capsys)
    pb, pc = pfad(ablage, b), pfad(ablage, c)
    neu_b = f"{WOHNEN}/{posixpath.basename(posixpath.dirname(pb))}/{posixpath.basename(pb)}"
    neu_c = f"{WOHNEN}/Eigener-Ordner/Seeblick-{GEHEIM}-Neu-20240104.pdf"
    _finder(ablage, pb, neu_b)
    _finder(ablage, pc, neu_c)
    assert referenz(ablage) == 0
    aus = capsys.readouterr().out
    bb = bestaetigungen(ablage, b)
    assert set(bb) == {"themenordner", "ort"}
    assert {f: (d["wert"], d["wie"], d["korrektur"]) for f, d in bb.items()} == {
        "themenordner": (WOHNEN, "finder", True), "ort": (posixpath.dirname(neu_b), "finder", True)}
    bc = bestaetigungen(ablage, c)
    assert {f: (d["wert"], d["korrektur"]) for f, d in bc.items()} == {
        "name": (posixpath.basename(neu_c), True), "themenordner": (WOHNEN, True),
        "ort": (posixpath.dirname(neu_c), True)}
    assert "Referenz: gesamt=3 bestaetigt=0 korrigiert=1 offen=2 ausgenommen=0 duplikat=0" in aus
    assert "Offen: konflikt=0 teilweise=1 ungeprueft=1" in aus
    gruen(ablage.wurzel / neu_b)                                     # Name von B stimmt: Etikett
    assert referenz(ablage) == 0
    aus = capsys.readouterr().out
    assert "Referenz: gesamt=3 bestaetigt=0 korrigiert=2 offen=1 " in aus
    bb = bestaetigungen(ablage, b)
    assert (bb["name"]["korrektur"], bb["ort"]["korrektur"]) == (False, True)
    nur_referenzzahlen(aus)


def test_aus_nacharbeit_geholt(ablage, monkeypatch, capsys, gruen):
    antworten: dict = {}
    _scan(ablage, f"{VERS}/scan_0001.pdf", "Merkwort01X", SEEBLICK, antworten, 1)
    _scan(ablage, f"{VERS}/scan_0002.pdf", "Merkwort02X", BERGSICHT, antworten, 2,
          pruefung={**JA, "absender": "unsicher"})
    monkeypatch.setattr(lp, "frage", Modell(antworten))
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    capsys.readouterr()
    (menge,) = [e for e in ae.lies(ablage.bereich)[0] if e["art"] == "referenzmenge"]
    (unsicher,) = [d for d in menge["daten"]["dokumente"] if pfad(ablage, d).startswith("98_Unklar/unsicher/")]
    alt = pfad(ablage, unsicher)
    neu = f"{VERS}/Bergsicht-{GEHEIM}-AG/{posixpath.basename(alt)}"
    _finder(ablage, alt, neu)
    assert referenz(ablage) == 0
    aus = capsys.readouterr().out
    b = bestaetigungen(ablage, unsicher)
    assert {f: (d["wert"], d["korrektur"]) for f, d in b.items()} == {
        "themenordner": (VERS, True), "ort": (posixpath.dirname(neu), True)}
    text = (ablage.bereich / "referenz.html").read_text(encoding="utf-8")
    assert "aus der Nacharbeit geholt" in text and text.count("aus der Nacharbeit geholt") == 1
    assert "nacharbeit (unsicher)" in text
    assert "Offen: konflikt=0 teilweise=1 ungeprueft=1" in aus
    gruen(ablage.wurzel / neu)
    assert referenz(ablage) == 0
    assert "Referenz: gesamt=2 bestaetigt=0 korrigiert=1 offen=1 " in capsys.readouterr().out


def _arten(o: Ort) -> dict[str, int]:
    zahl: dict[str, int] = {}
    for e in ae.lies(o.bereich)[0]:
        if e["art"] not in ("lauf", "lauf_ende", "inventarstand"):
            zahl[e["art"]] = zahl.get(e["art"], 0) + 1
    return zahl


def _lernereignisse(o: Ort) -> list[str]:
    ordner = o.basis.parent / "benannt" / al.LERNEN
    return sorted(p.name for p in ordner.glob("*.json")) if ordner.is_dir() else []


def test_zweiter_aufruf_aendert_nichts(ablage, monkeypatch, capsys, gruen):
    _zwei_geprueft(ablage, monkeypatch, capsys, gruen)
    assert referenz(ablage) == 0
    erste = capsys.readouterr().out
    arten, dateien, lernen = _arten(ablage), korpus(ablage), _lernereignisse(ablage)
    seite = (ablage.bereich / "referenz.html").read_bytes()
    assert referenz(ablage) == 0
    zweite = capsys.readouterr().out
    assert _arten(ablage) == arten
    assert korpus(ablage) == dateien and len(dateien) == 1
    assert _lernereignisse(ablage) == lernen
    zeilen_erste = [z for z in erste.splitlines() if z.startswith(("Referenz:", "Offen:"))]
    assert zeilen_erste == [z for z in zweite.splitlines() if z.startswith(("Referenz:", "Offen:"))]
    assert "Korpus: zeilen=2 neue_fassung=1" in erste and "Korpus: zeilen=2 neue_fassung=0" in zweite
    verlauf = sorted((ablage.bereich / "verlauf").glob("referenz-*.html"))
    assert verlauf and verlauf[-1].read_bytes() == seite
    assert stat.S_IMODE((ablage.bereich / "referenz.html").stat().st_mode) == 0o600
    nur_referenzzahlen(erste + zweite)


def test_etikett_verloren_bleibt_bestaetigt(ablage, monkeypatch, capsys, gruen):
    a, _b, _c = drei_fertig(ablage, monkeypatch, capsys)
    pa = pfad(ablage, a)
    gruen(ablage.wurzel / pa)
    assert referenz(ablage) == 0
    assert "bestaetigt=1 " in capsys.readouterr().out
    _verbessere(ablage, pa)                                            # neue Datei am selben Ort, ohne Etikett
    assert not al.hat_gruenes_etikett(ablage.wurzel / pa)
    assert len(sicht(ablage).versionen(a)) == 2
    assert referenz(ablage) == 0
    aus = capsys.readouterr().out
    assert "Referenz: gesamt=3 bestaetigt=1 korrigiert=0 offen=2 " in aus
    text = (ablage.bereich / "referenz.html").read_text(encoding="utf-8")
    assert "neue Version" in text and text.count("neue Version") == 1
    vorher, neu = korpus(ablage)                                      # neue Fassung: neue Version des Dokuments
    (zeile,) = zeilen(neu)
    s = sicht(ablage)
    assert zeile["version_sha256"] == s.an(pa)["sha256"] != zeilen(vorher)[0]["version_sha256"]
    nur_referenzzahlen(aus)


def test_konflikt_bleibt_offen(ablage, monkeypatch, capsys, gruen):
    a, _b, _c = drei_fertig(ablage, monkeypatch, capsys)
    pa = pfad(ablage, a)
    with ae.Schreiber(ablage.bereich, ablage.bereich.name, "test") as s:
        s.schreibe("absicht", {"journal": "journal-erfunden.jsonl", "zeile": 1, "ergebnis": "konflikt",
                               "exemplar": sicht(ablage).an(pa)["exemplar"]})
    gruen(ablage.wurzel / pa)
    assert referenz(ablage) == 0
    aus = capsys.readouterr().out
    assert "Referenz: gesamt=3 bestaetigt=0 korrigiert=0 offen=3 ausgenommen=0 duplikat=0" in aus
    assert "Offen: konflikt=1 teilweise=0 ungeprueft=2" in aus
    assert bestaetigungen(ablage, a) == {}
    assert korpus(ablage) == []
    assert "Konflikt" in (ablage.bereich / "referenz.html").read_text(encoding="utf-8")
    nur_referenzzahlen(aus)


def test_attrappe_38_summe(attrappe, capsys, gruen):
    o, _modell = attrappe
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 4
    lauf = zahlen(capsys.readouterr().out, "Durchlauf: gesamt=")
    assert referenz(o) == 0
    aus = capsys.readouterr().out
    assert "Referenz: gesamt=38 bestaetigt=0 korrigiert=0 offen=35 ausgenommen=2 duplikat=1" in aus
    werte = zahlen(aus)
    assert (werte["ausgenommen"], werte["duplikat"]) == (lauf["ausgenommen"], lauf["duplikat"])
    assert len((o.bereich / "referenz.html").read_text(encoding="utf-8").split('class="karte ')) - 1 == 38
    unklar = sorted(p for p in (o.wurzel / "98_Unklar").rglob("*.pdf"))
    assert unklar and len(list((o.bereich / "doppelt-lokal").glob("*.pdf"))) == 1     # 03-05o O-4: lokal
    alt = str(unklar[0].relative_to(o.wurzel))
    _finder(o, alt, f"07_Dritter-{GEHEIM}/{posixpath.basename(alt)}")        # Der Nutzer: in einen dritten Ordner
    # 03-05n: das Merkwort steht nicht mehr im Namen (ein Titel je Firma und Klasse); ein fertiges reicht
    fertig = next(p for p in sorted((o.wurzel / VERS).rglob("*.pdf")) if "Sammlung" not in p.parts)
    gruen(fertig)
    assert referenz(o) == 0
    aus = capsys.readouterr().out
    werte = zahlen(aus)
    assert werte["gesamt"] == 38 and sum(werte[k] for k in ("bestaetigt", "korrigiert", "offen", "ausgenommen",
                                                             "duplikat")) == 38
    assert "Referenz: gesamt=38 bestaetigt=1 korrigiert=0 offen=34 ausgenommen=2 duplikat=1" in aus
    assert "Offen: konflikt=0 teilweise=1 ungeprueft=33" in aus
    nur_referenzzahlen(aus)


# --- 03-05v Task 1: Bestaetigung des Orts ohne Jahresteil -------------------------------------------------------------

def test_bestaetigung_gilt_nach_rueckbau():
    """Eine `ort`-Bestaetigung `<T>/<A>/2024` gilt fuer ein Dokument, das jetzt in `<T>/<A>/` liegt (Rueckbau der
    Jahresordner, 03-05v); `<T>/<B>` gilt dort nicht. Im Steuerordner zaehlt das Jahr weiter."""
    import ablage_referenz as are

    def ereignis(nr: int, art: str, **daten) -> dict:
        return {"id": f"e{nr}", "art": art, "ns": nr, "lauf": "l", "daten": daten}

    def liste(pfad: str, wert: str) -> list[dict]:
        return [ereignis(1, "exemplar_neu", exemplar="x1", sha256="a" * 64, pfad=pfad, groesse=1),
                ereignis(2, "bestaetigung", dokument="x1", exemplar="x1", feld="ort", wert=wert, wie="nutzer",
                         korrektur=True, ereignis=None)]

    jetzt = f"{VERS}/Seeblick-{GEHEIM}/a.pdf"
    assert "ort" in are.gueltige_bestaetigungen("x1", ae.Sicht(liste(jetzt, f"{VERS}/Seeblick-{GEHEIM}/2024")))
    assert "ort" in are.gueltige_bestaetigungen("x1", ae.Sicht(liste(jetzt, f"{VERS}/Seeblick-{GEHEIM}")))
    assert "ort" not in are.gueltige_bestaetigungen("x1", ae.Sicht(liste(jetzt, f"{VERS}/Bergsicht-{GEHEIM}")))
    assert "ort" not in are.gueltige_bestaetigungen("x1", ae.Sicht(liste("01_Steuern/a.pdf", "01_Steuern/2024")))
