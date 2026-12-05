"""Interaktive Pruefoberflaeche des Referenzordners (Quick 261127-r3w): `ablage_benennen.py pruefen-ui`.

Nur erfundene Dateien in tmp, keine echten Namen. Das Modell ist ersetzt (Attrappe `Modell` aus 05e). Der Server laeuft
auf einem freien Port von 127.0.0.1; kein Browser wird geoeffnet.
"""

# ruff: noqa: F811, F401 - Fixtures aus anderen Testmodulen werden als Parameter benutzt

from __future__ import annotations

import http.client
import json
import posixpath
import re
import threading
from pathlib import Path

import pytest

import ablage_benennen as ab
import ablage_durchlauf as adl
import ablage_ereignisse as ae
import ablage_lernen as al
import ablage_pruefen_ui as ui
import ablage_umzug as um
import lokal_aufbereiten as auf
import lokal_probe as lp
from tests.test_ablage_benennen_vorschlag import Ort, _zustand
from tests.test_ablage_durchlauf import (
    BERGSICHT,
    SEEBLICK,
    SEEBLICK_ORDNER,
    VERS,
    WOHNEN,
    Modell,
    _scan,
    ablage,
    attrappe,
    durchlauf,
)
from tests.test_lokal_aufbereiten import GEHEIM

UNSICHER = "98_Unklar/unsicher"
TOKEN = "erfundenes-token-0123456789"
UNSICHER_NAME = f"Bergsicht-{GEHEIM}-AG-Police-Vertrag-Merkwort03X-20240104.pdf"


def vorbereitet(o: Ort, monkeypatch, capsys) -> dict[str, str]:
    """Zwei fertige Policen (Regel) und eine unsichere in der Nacharbeit; Rueckgabe: a, b (fertig), u (unsicher)."""
    antworten: dict = {}
    unsicher = {"absender": "unsicher", "was_ist_es": "ja", "titel": "ja", "datum": "ja", "person": "ja",
                "zeitraum": "ja"}
    _scan(o, f"{VERS}/scan_0001.pdf", "Merkwort01X", SEEBLICK, antworten, 1)
    _scan(o, f"{VERS}/scan_0002.pdf", "Merkwort02X", SEEBLICK, antworten, 2)
    _scan(o, f"{VERS}/scan_0003.pdf", "Merkwort03X", BERGSICHT, antworten, 3, pruefung=unsicher)
    monkeypatch.setattr(lp, "frage", Modell(antworten))
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 0
    assert "Durchlauf: gesamt=3 fertig=2 nacharbeit=1" in capsys.readouterr().out
    pfade = sorted(p.relative_to(o.wurzel).as_posix() for p in o.wurzel.rglob("*.pdf"))
    (u,) = [p for p in pfade if p.startswith("98_Unklar/")]
    a, b = [p for p in pfade if p.startswith(f"{VERS}/")]
    s = sicht(o)
    return {k: s.dokument(s.an(p)["exemplar"]) for k, p in (("a", a), ("b", b), ("u", u))}


def sicht(o: Ort) -> ae.Sicht:
    return ae.Sicht(ae.lies(o.bereich)[0])


def pruefung(o: Ort, meldungen: list[str] | None = None) -> ui.Pruefung:
    p = ui.Pruefung(o.wurzel, o.basis, o.umzug, VERS, melde=(meldungen.append if meldungen is not None else print))
    p.einlesen()
    return p


def karte(p: ui.Pruefung, dokument: str) -> dict:
    (k,) = [k for k in p.stand()["karten"] if k["dokument"] == dokument]
    return k


def auftrag(k: dict, **neu) -> dict:
    """Was die Seite bei «uebernehmen» schickt: der gezeigte Stand, ueberschrieben mit `neu`."""
    return {"dokument": k["dokument"], "erwartet": k["pfad"], "name": k["name"], **k["ort"], **neu}


def dateien(o: Ort) -> dict[str, bytes]:
    return {p: b for p, b in _zustand(o.wurzel).items() if not posixpath.basename(p).startswith(".")}


def journale(o: Ort) -> list[str]:
    return sorted(p.name for p in o.umzug.glob("journal-*.jsonl"))


# --- Server: Token, Herkunft, nur lokal ----------------------------------------------------------------------------

class Netz:
    def __init__(self, p: ui.Pruefung) -> None:
        self.server = ui.baue_server(p, TOKEN, 0)
        self.port = self.server.server_address[1]
        self.faden = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.faden.start()

    def schluss(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def frage(self, methode: str, pfad: str, kopf: dict | None = None, koerper: dict | None = None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        roh = None if koerper is None else json.dumps(koerper).encode()
        kopf = dict(kopf or {})
        if roh is not None:
            kopf.setdefault("Content-Type", "application/json")
        c.request(methode, pfad, body=roh, headers=kopf)
        antwort = c.getresponse()
        inhalt = antwort.read()
        ergebnis = antwort.status, dict(antwort.getheaders()), inhalt
        c.close()
        return ergebnis


@pytest.fixture
def netz(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    n = Netz(p)
    yield ablage, p, docs, n
    n.schluss()


def test_nur_localhost(netz):
    _o, _p, _docs, n = netz
    assert n.server.server_address[0] == "127.0.0.1" and ui.HOST == "127.0.0.1"


@pytest.mark.parametrize("weg", ["/api/stimmt", "/api/uebernehmen"])
@pytest.mark.parametrize("kopf", [{}, {"X-Pruef-Token": "falsch"}, {"Cookie": "{cookie}"},
                                  {"X-Pruef-Token": TOKEN, "Origin": "http://fremd.example"}])
def test_schreiben_ohne_oder_mit_falschem_token_abgewiesen(netz, weg, kopf):
    o, p, docs, n = netz
    vorher, ereignisse, protokoll = dateien(o), len(ae.lies(o.bereich)[0]), journale(o)
    kopf = {k: v.replace("{cookie}", f"{ui.cookie_name(n.port)}={TOKEN}") for k, v in kopf.items()}
    status, _k, _i = n.frage("POST", weg, kopf, auftrag(karte(p, docs["u"]), absender="Anderswo"))
    assert status == 403
    assert dateien(o) == vorher and len(ae.lies(o.bereich)[0]) == ereignisse and journale(o) == protokoll


def test_fremder_host_und_falscher_inhaltstyp(netz):
    o, p, docs, n = netz
    status, _k, _i = n.frage("POST", "/api/stimmt", {"Host": "fremd.example", "X-Pruef-Token": TOKEN},
                             auftrag(karte(p, docs["a"])))
    assert status == 421
    status, _k, _i = n.frage("POST", "/api/stimmt", {"X-Pruef-Token": TOKEN, "Content-Type": "text/plain"},
                             auftrag(karte(p, docs["a"])))
    assert status == 400
    assert sicht(o).bestaetigungen(docs["a"]) == {}


@pytest.mark.parametrize("weg", ["/", "/api/stand", "/bild/{doc}/1"])
def test_lesen_braucht_token(netz, weg):
    _o, _p, docs, n = netz
    weg = weg.replace("{doc}", docs["a"])
    for kopf in ({}, {"Cookie": f"{ui.cookie_name(n.port)}=falsch"}, {"X-Pruef-Token": "falsch"}):
        status, _k, inhalt = n.frage("GET", weg, kopf)
        assert status == 403 and GEHEIM.encode() not in inhalt and TOKEN.encode() not in inhalt


def test_startadresse_setzt_cookie_und_seite_ist_lokal(netz):
    _o, _p, docs, n = netz
    assert n.frage("GET", "/?t=falsch")[0] == 403
    status, kopf, _i = n.frage("GET", f"/?t={TOKEN}")
    assert status == 303 and kopf["Location"] == "/"
    assert "HttpOnly" in kopf["Set-Cookie"] and "SameSite=Strict" in kopf["Set-Cookie"]
    cookie = {"Cookie": f"{ui.cookie_name(n.port)}={TOKEN}"}
    status, kopf, seite = n.frage("GET", "/", cookie)
    assert status == 200 and "default-src 'none'" in kopf["Content-Security-Policy"]
    assert kopf["Cache-Control"] == "no-store"
    text = seite.decode()
    assert not re.search(r"https?://", text)
    for wort in ("stimmt", "übernehmen", "nächstes offenes", "nur Nacharbeit"):
        assert wort in text, wort
    assert "innerHTML" not in text                 # Namen aus Dateien nie als HTML
    status, kopf, bild = n.frage("GET", f"/bild/{docs['a']}/1", cookie)
    assert status == 200 and kopf["Content-Type"] == "image/jpeg" and bild[:2] == b"\xff\xd8"
    assert n.frage("GET", f"/bild/{docs['a']}/9", cookie)[0] == 404
    assert n.frage("GET", "/bild/../../wurzel.json/1", cookie)[0] == 404


def test_stimmt_ueber_den_server(netz):
    o, p, docs, n = netz
    status, _k, inhalt = n.frage("POST", "/api/stimmt",
                                 {"X-Pruef-Token": TOKEN, "Origin": f"http://127.0.0.1:{n.port}"},
                                 auftrag(karte(p, docs["a"])))
    assert status == 200, inhalt
    antwort = json.loads(inhalt)
    assert antwort["karte"]["zustand"] == "bestaetigt" and antwort["offen"] == 2 and antwort["gesamt"] == 3


# --- Stand: Karten ---------------------------------------------------------------------------------------------------

def test_stand_offene_zuerst_mit_vorschlag_und_grund(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    stand = p.stand()
    assert (stand["gesamt"], stand["offen"]) == (3, 3)
    assert stand["themenordner"] == [VERS, WOHNEN]
    assert SEEBLICK_ORDNER in stand["unterordner"][VERS]
    a, u = karte(p, docs["a"]), karte(p, docs["u"])
    assert a["ort"] == {"themenordner": VERS, "absender": SEEBLICK_ORDNER, "jahr": ""}
    assert a["darf_stimmen"] and a["darf_aendern"] and a["seiten"] == [1] and a["grund_text"] == ""
    assert u["name"] == UNSICHER_NAME and u["pfad"] == f"{UNSICHER}/{UNSICHER_NAME}"
    assert u["status"] == "nacharbeit" and "unsicher" in u["grund_text"] and "Gegenprüfung" in u["grund_text"]
    assert u["ort"]["themenordner"] == VERS and u["ort"]["absender"] == f"Bergsicht-{GEHEIM}-AG"
    assert not u["darf_stimmen"] and u["darf_aendern"] and "Nacharbeit" in u["sperrgrund"]
    p.stimmt(auftrag(karte(p, docs["a"])))
    zustaende = [k["zustand"] for k in p.stand()["karten"]]
    assert zustaende == ["offen", "offen", "bestaetigt"]


def test_vorschau_blaettert_ueber_seiten(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    s = sicht(ablage)
    sha = s.x[docs["a"]]["sha256"]
    seite1 = (ablage.bereich / "bilder" / f"{sha}-1.jpg").read_bytes()
    (ablage.bereich / "bilder" / f"{sha}-3.jpg").write_bytes(seite1 + b"drei")
    assert karte(p, docs["a"])["seiten"] == [1, 3]
    assert p.bild(docs["a"], 3) == seite1 + b"drei"
    with pytest.raises(ui.Abgelehnt):
        p.bild(docs["a"], 2)
    for datei in (ablage.bereich / "bilder").glob(f"{sha}-*.jpg"):
        datei.unlink()
    assert karte(p, docs["a"])["seiten"] == [1]                       # Rueckfall auf die Vorschau
    assert p.bild(docs["a"], 1)[:2] == b"\xff\xd8"


def test_widerspruch_nennt_vorschlag_und_bisher(attrappe, capsys):
    o, _modell = attrappe
    assert durchlauf(o, "--referenz", VERS, "--sicherung", str(o.sichere())) == 4
    capsys.readouterr()
    stand = pruefung(o).stand()
    assert stand["gesamt"] == 38 and len(stand["karten"]) == 38
    widerspruch = [k for k in stand["karten"] if k["grund"] == "widerspruch"]
    assert len(widerspruch) == 3
    for k in widerspruch:
        assert k["grund_text"] == (f"Modell und bisheriger Ort widersprechen sich: Vorschlag {WOHNEN}, "
                                   f"bisher meist {VERS}.")
        assert k["ort"]["themenordner"] == WOHNEN
    ohne = [k for k in stand["karten"] if k["zustand"] in ("ausgenommen", "duplikat")]
    assert ohne and not any(k["darf_stimmen"] or k["darf_aendern"] for k in ohne)


def test_grundtext_ohne_gespeicherte_modellwahl():
    indizien = {VERS: {"bestaetigt": 0, "bestand": 3, "absender": 3}, WOHNEN: {"bestaetigt": 0, "bestand": 0,
                                                                              "absender": 0}}
    text = ui.grund_text("widerspruch", [], {"indizien": indizien})
    assert "bisher meist " + VERS in text and "nicht gespeichert" in text
    assert "Regeln" in ui.grund_text("widerspruch", [], {"indizien": {}})
    assert "Datum" in ui.grund_text("unsicher", ["datum_ungueltig"], {})


# --- «stimmt» ----------------------------------------------------------------------------------------------------

def test_stimmt_schreibt_bestaetigung_wie_das_gruene_etikett(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    k = karte(p, docs["a"])
    vorher, protokoll = dateien(ablage), journale(ablage)
    neu = p.stimmt(auftrag(k))
    assert neu["karte"]["zustand"] == "bestaetigt" and neu["offen"] == 2
    bestaetigt = sicht(ablage).bestaetigungen(docs["a"])
    assert {f: (b["wert"], b["wie"], b["korrektur"]) for f, b in bestaetigt.items()} == {
        "name": (k["name"], "etikett", False), "themenordner": (VERS, "etikett", False),
        "ort": (posixpath.dirname(k["pfad"]), "etikett", False)}
    ereignisse, _ = al.lade_lernereignisse(ablage.basis.parent / "benannt")
    assert [(e["name"], e["bestaetigt"]) for e in ereignisse] == [(k["name"], True)]
    assert dateien(ablage) == vorher and journale(ablage) == protokoll        # nichts bewegt
    (korpus,) = (ablage.bereich / "korpus").glob("referenz-*.jsonl")
    assert [json.loads(z)["dokument"] for z in korpus.read_text("ascii").splitlines()] == [docs["a"]]
    assert sicht(ablage).bestaetigungen(docs["b"]) == {}
    anzahl = len(sicht(ablage).bestaetigungen(docs["a"], alle=True))
    p.stimmt(auftrag(karte(p, docs["a"])))                                   # zweiter Klick: nichts doppelt
    assert len(sicht(ablage).bestaetigungen(docs["a"], alle=True)) == anzahl


def test_stimmt_in_der_nacharbeit_abgewiesen(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    with pytest.raises(ui.Abgelehnt, match="Nacharbeit"):
        p.stimmt(auftrag(karte(p, docs["u"])))
    assert sicht(ablage).bestaetigungen(docs["u"]) == {}


def test_veralteter_stand_und_geaenderte_datei_abgewiesen(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    k = karte(p, docs["a"])
    with pytest.raises(ui.Abgelehnt, match="geändert"):
        p.stimmt(auftrag(k, erwartet=f"{VERS}/anders.pdf"))
    with open(ablage.wurzel / k["pfad"], "ab") as f:
        f.write(b"%neu")
    for tun, daten in ((p.stimmt, auftrag(k)), (p.uebernehmen, auftrag(k, name="Neu.pdf"))):
        with pytest.raises(ui.Abgelehnt, match="geändert"):
            tun(daten)
    assert sicht(ablage).bestaetigungen(docs["a"]) == {}
    assert (ablage.wurzel / k["pfad"]).is_file()


def test_dokument_ausserhalb_der_menge_abgewiesen(ablage, monkeypatch, capsys):
    vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    for tun in (p.stimmt, p.uebernehmen):
        with pytest.raises(ui.Abgelehnt):
            tun({"dokument": "f" * 32, "erwartet": "x.pdf", "name": "y.pdf", "themenordner": VERS,
                 "absender": "A", "jahr": ""})


# --- «uebernehmen» -------------------------------------------------------------------------------------------------

def test_uebernehmen_bewegt_genau_eine_datei_mit_journal_und_ist_korrektur(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    k = karte(p, docs["u"])
    vorher, protokoll = dateien(ablage), journale(ablage)
    name = f"Bergsicht-{GEHEIM}-AG-Police-Auto-richtig-20240229.pdf"
    ziel = f"{WOHNEN}/Neuer-Absender-{GEHEIM}/{name}"
    neu = p.uebernehmen(auftrag(k, name=name, themenordner=WOHNEN, absender=f"Neuer Absender {GEHEIM}"))
    nachher = dateien(ablage)
    assert set(vorher) - set(nachher) == {k["pfad"]} and set(nachher) - set(vorher) == {ziel}
    assert nachher[ziel] == vorher[k["pfad"]]
    assert {p_: b for p_, b in vorher.items() if p_ != k["pfad"]} == {p_: b for p_, b in nachher.items() if p_ != ziel}
    (journal,) = set(journale(ablage)) - set(protokoll)
    assert journal in neu["meldung"]
    zeilen = (ablage.umzug / journal).read_text("ascii").splitlines()
    assert sum(1 for z in zeilen if json.loads(z).get("art") == "verschiebe") == 1
    assert neu["karte"]["zustand"] == "korrigiert" and neu["karte"]["pfad"] == ziel
    s = sicht(ablage)
    bestaetigt = s.bestaetigungen(docs["u"])
    assert {f: (b["wert"], b["wie"], b["korrektur"]) for f, b in bestaetigt.items()} == {
        "name": (name, "nutzer", True), "themenordner": (WOHNEN, "nutzer", True),
        "ort": (posixpath.dirname(ziel), "nutzer", True)}
    assert s.an(ziel)["herkunft"] == "nutzer"
    ereignisse, _ = al.lade_lernereignisse(ablage.basis.parent / "benannt")       # Lernquelle
    assert name in [e["name"] for e in ereignisse]
    eingabe = ab.eingaben_aus_sicht(s, ab.sonderorte(ablage.umzug), [VERS, WOHNEN])[docs["u"]]
    assert "themenordner" in eingabe.korrigiert and eingabe.bestaetigt["name"] == name

    assert ablage.main("zurueck", str(ablage.umzug / journal)) == 0                 # Rueckweg funktioniert
    assert dateien(ablage) == vorher
    assert karte(pruefung(ablage), docs["u"])["zustand"] == "offen"


def test_nur_name_oder_nur_ort_korrigiert(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    a = karte(p, docs["a"])
    name = f"Seeblick-{GEHEIM}-AG-Police-Anders-20240102.pdf"
    p.uebernehmen(auftrag(a, name=name.removesuffix(".pdf")))                      # Endung wird ergaenzt
    assert (ablage.wurzel / posixpath.dirname(a["pfad"]) / name).is_file()
    ba = sicht(ablage).bestaetigungen(docs["a"])
    assert {f: (b["wie"], b["korrektur"]) for f, b in ba.items()} == {
        "name": ("nutzer", True), "themenordner": ("etikett", False), "ort": ("etikett", False)}
    b = karte(p, docs["b"])
    neu = p.uebernehmen(auftrag(b, absender=f"Anders-{GEHEIM}"))        # 03-05v: Ort statt Jahresordner
    assert (ablage.wurzel / VERS / f"Anders-{GEHEIM}" / b["name"]).is_file()
    assert neu["karte"]["zustand"] == "korrigiert" and neu["karte"]["ort"]["jahr"] == ""
    bb = sicht(ablage).bestaetigungen(docs["b"])
    assert {f: x["korrektur"] for f, x in bb.items()} == {"name": False, "themenordner": False, "ort": True}


def test_uebernehmen_ohne_aenderung_ist_stimmt(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    protokoll = journale(ablage)
    neu = p.uebernehmen(auftrag(karte(p, docs["a"])))
    assert neu["karte"]["zustand"] == "bestaetigt" and journale(ablage) == protokoll


def test_tiefer_ordner_bleibt_bei_namensaenderung(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    alt = karte(pruefung(ablage), docs["a"])
    tief = f"{VERS}/{SEEBLICK_ORDNER}/Ebene-a/Ebene-b/{alt['name']}"
    (ablage.wurzel / tief).parent.mkdir(parents=True)
    (ablage.wurzel / alt["pfad"]).rename(ablage.wurzel / tief)
    p = pruefung(ablage)
    p.uebernehmen(auftrag(karte(p, docs["a"]), name="Anders.pdf"))
    assert (ablage.wurzel / posixpath.dirname(tief) / "Anders.pdf").is_file()


def test_kollision_wird_abgewiesen(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    a, b = karte(p, docs["a"]), karte(p, docs["b"])
    vorher, protokoll = dateien(ablage), journale(ablage)
    for name in (b["name"], b["name"].upper().removesuffix(".PDF") + ".pdf"):
        with pytest.raises(ui.Abgelehnt, match="schon eine Datei") as fehler:
            p.uebernehmen(auftrag(a, name=name))
        assert fehler.value.status == 409
    assert dateien(ablage) == vorher and journale(ablage) == protokoll
    assert sicht(ablage).bestaetigungen(docs["a"]) == {}


@pytest.mark.parametrize("neu", [
    {"themenordner": ".."}, {"themenordner": "/tmp"}, {"themenordner": "99_Archiv"}, {"themenordner": "98_Unklar"},
    {"themenordner": f"{VERS}/.."}, {"themenordner": "Erfunden"}, {"absender": ".."}, {"absender": "../../x"},
    {"absender": "a/b"}, {"absender": "a\\b"}, {"absender": ".versteckt"}, {"absender": ""},
    {"absender": "x\x00y"}, {"name": "../x.pdf"}, {"name": "/tmp/x.pdf"},
    {"name": "a/b.pdf"}, {"name": ".x.pdf"}, {"name": ""}, {"name": "x\ny.pdf"}, {"name": "x" * 300 + ".pdf"},
    {"name": 7}, {"themenordner": None}])
def test_pfade_ausserhalb_der_wurzel_abgewiesen(ablage, monkeypatch, capsys, neu):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    vorher, protokoll = dateien(ablage), journale(ablage)
    with pytest.raises(ui.Abgelehnt) as fehler:
        p.uebernehmen(auftrag(karte(p, docs["u"]), **neu))
    assert fehler.value.status in (400, 409)
    assert dateien(ablage) == vorher and journale(ablage) == protokoll


def test_verknuepfter_zielordner_abgewiesen(ablage, monkeypatch, capsys, tmp_path):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    draussen = tmp_path / "draussen"
    draussen.mkdir()
    (ablage.wurzel / VERS / "Verweis").symlink_to(draussen, target_is_directory=True)
    p = pruefung(ablage)
    vorher = dateien(ablage)
    with pytest.raises(ui.Abgelehnt):
        p.uebernehmen(auftrag(karte(p, docs["u"]), absender="Verweis"))
    assert dateien(ablage) == vorher and not list(draussen.iterdir())


def test_sammlung_ist_nie_ziel(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    (ablage.wurzel / VERS / "Sammlung").mkdir()
    (ablage.wurzel / VERS / "Sammlung" / ".fest").write_text("", encoding="utf-8")
    p = pruefung(ablage)
    vorher = dateien(ablage)
    with pytest.raises(ui.Abgelehnt, match="Sammlung"):
        p.uebernehmen(auftrag(karte(p, docs["u"]), themenordner=VERS, absender="Sammlung"))
    assert dateien(ablage) == vorher


def test_unvollstaendige_sicherung_meldet_und_bewegt_nichts(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    (ablage.wurzel / WOHNEN / "neu-dazu.pdf").write_bytes(b"%PDF-1.4 erfunden, nicht gesichert")
    # 03-05j: die Vollpruefung gibt es nur noch auf Wunsch (--sicherung); ohne sie keine Marke, kein Abbruch.
    p = ui.Pruefung(ablage.wurzel, ablage.basis, ablage.umzug, VERS, ablage.sicherung)
    vorher, protokoll = dateien(ablage), journale(ablage)
    with pytest.raises(ui.Abgelehnt, match="Sicherung"):
        p.uebernehmen(auftrag(karte(p, docs["u"]), themenordner=WOHNEN))
    assert dateien(ablage) == vorher and journale(ablage) == protokoll


def test_waehrend_eines_durchlaufs_gesperrt(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    k = karte(p, docs["a"])
    vorher = dateien(ablage)
    with auf._nur_ein_lauf(ablage.bereich / adl.SPERRE):
        for tun, daten in ((p.stimmt, auftrag(k)), (p.uebernehmen, auftrag(k, name="Neu.pdf"))):
            with pytest.raises(ui.Abgelehnt, match="läuft") as fehler:
                tun(daten)
            assert fehler.value.status == 409
    assert dateien(ablage) == vorher and sicht(ablage).bestaetigungen(docs["a"]) == {}


def test_naechster_durchlauf_laesst_die_korrektur(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    p.uebernehmen(auftrag(karte(p, docs["u"]), themenordner=WOHNEN))
    p.uebernehmen(auftrag(karte(p, docs["a"]), name="Von-mir.pdf"))
    vorher = dateien(ablage)
    capsys.readouterr()
    assert durchlauf(ablage, "--referenz", VERS, "--sicherung", str(ablage.sichere())) == 0
    assert dateien(ablage) == vorher
    p = pruefung(ablage)
    assert {karte(p, docs[k])["zustand"] for k in ("a", "u")} == {"korrigiert"}


# --- Befehl und Bildschirm ---------------------------------------------------------------------------------------

def test_befehl_oeffnet_browser_und_zeigt_nur_zahlen(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    adressen: list[str] = []

    def laufe(server):
        """Statt zu warten: wie die Seite einmal «stimmt» und einmal «uebernehmen», dann Ende wie mit Ctrl+C."""
        n_pruefung = server.pruefung
        n_pruefung.stimmt(auftrag(karte(n_pruefung, docs["a"])))
        n_pruefung.uebernehmen(auftrag(karte(n_pruefung, docs["u"])))
        raise KeyboardInterrupt

    monkeypatch.setattr(ui, "_laufe", laufe)
    monkeypatch.setattr(ui.webbrowser, "open", lambda adresse: adressen.append(adresse) or True)
    assert ablage.main("pruefen-ui", str(ablage.wurzel), "--ordner", VERS) == 0
    aus = capsys.readouterr().out
    (adresse,) = adressen
    token = adresse.split("?t=", 1)[1]
    assert adresse.startswith("http://127.0.0.1:") and len(token) >= 24 and token not in aus
    assert "Referenz: gesamt=3 bestaetigt=0 korrigiert=0 offen=3 ausgenommen=0 duplikat=0" in aus
    assert "Referenz: gesamt=3 bestaetigt=1 korrigiert=1 offen=1 ausgenommen=0 duplikat=0" in aus
    for verboten in (GEHEIM, "Seeblick", "Bergsicht", "Merkwort", ".pdf"):
        assert verboten not in aus, verboten


def test_befehl_ohne_durchlauf_bricht_ab(ablage, capsys):
    (ablage.wurzel / VERS / "x.pdf").write_bytes(b"%PDF-1.4")
    assert ablage.main("pruefen-ui", str(ablage.wurzel), "--ordner", VERS, "--ohne-browser") == 2
    assert "durchlauf" in capsys.readouterr().out


def test_journalzeile_traegt_die_herkunft_aus_der_pruefung(ablage, monkeypatch, capsys):
    """Die Korrektur haengt an den Ereignissen: auch ohne den Nachlauf der Oberflaeche leitet `lerne` sie ab."""
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    echt = al.lerne
    rufe = {"n": 0}

    def stuerzt_nach_dem_bewegen(*args, **kwargs):
        if kwargs.get("markiert"):
            rufe["n"] += 1
            raise RuntimeError("erfundener Absturz")
        return echt(*args, **kwargs)

    monkeypatch.setattr(al, "lerne", stuerzt_nach_dem_bewegen)
    with pytest.raises(RuntimeError):
        p.uebernehmen(auftrag(karte(p, docs["u"]), themenordner=WOHNEN))
    assert rufe["n"] == 1
    monkeypatch.setattr(al, "lerne", echt)
    pruefung(ablage)
    bestaetigt = sicht(ablage).bestaetigungen(docs["u"])
    assert (bestaetigt["themenordner"]["wert"], bestaetigt["themenordner"]["korrektur"]) == (WOHNEN, True)
    assert um.nfc(bestaetigt["ort"]["wert"]).startswith(WOHNEN) and bestaetigt["ort"]["wie"] == "nutzer"


# --- 03-05p Task 3: Dokumentjahr getrennt vom Jahresordner -----------------------------------------------------------

def test_dokumentjahr_ohne_jahresordner(ablage, monkeypatch, capsys):
    """Das Dokumentjahr (aus `jahr_von`) steht immer auf der Karte; der Jahresordner nur, wo er gilt."""
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    for k in (karte(p, docs["a"]), karte(p, docs["u"])):
        assert k["dokumentjahr"] == "2024", k["dokument"]
        assert k["ort"]["jahr"] == ""                                     # kein Entscheid: ohne Jahresordner


def test_dokumentjahr_abrechnung():
    """Abrechnung mit Zeitraum: das Jahr des Zeitraumendes (wie `jahr_von`); ohne gueltiges Datum leer."""
    abrechnung = {"was_ist_es": "Rechnung", "titel": "Strom", "gruppe": "korrespondenz", "zeitraum": "2023-12",
                  "datum": "20240105"}
    assert ui.dokumentjahr(abrechnung) == "2023"
    assert ui.dokumentjahr({**abrechnung, "zeitraum": ""}) == "2024"
    assert ui.dokumentjahr({"gruppe": "korrespondenz", "datum": "unknown"}) == ""


def test_jahresordner_nur_mit_entscheid(ablage, monkeypatch, capsys):
    """03-05v: auch mit einem alten Entscheid `jahresordner` der Firma ist der Ort nie mit Jahr vorbelegt."""
    docs = vorbereitet(ablage, monkeypatch, capsys)
    with ae.Schreiber(ablage.bereich, ablage.bereich.name, "test") as s:
        s.schreibe("jahresordner", {"themenordner": VERS, "absenderordner": f"Bergsicht-{GEHEIM}-AG",
                                    "absender_id": "", "wie": "nutzer", "anzahl": 1, "quelle": "test"})
    u = karte(pruefung(ablage), docs["u"])
    assert u["ort"]["jahr"] == "" and u["ort"]["absender"] == f"Bergsicht-{GEHEIM}-AG" and u["dokumentjahr"] == "2024"


def test_seite_beschriftet_dokumentjahr_und_jahresordner():
    """03-05v: die Seite zeigt das Dokumentjahr (nur Anzeige), aber kein Feld «Jahresordner» mehr."""
    html = (Path(ui.__file__).parent / "ablage_pruefen_ui.html").read_text(encoding="utf-8")
    assert "Dokumentjahr" in html and "Jahresordner" not in html


# --- 03-05v Task 3: Pruefoberflaeche allgemein (Felder erklaert, kein Jahr, «fehlt» nur Pflicht) ----------------------

SEITE = Path(ui.__file__).parent / "ablage_pruefen_ui.html"
KENNZEICHEN = {"nötig", "darf leer bleiben", "nur Anzeige", "nötig (ausser Steuer- und Sonderordner)"}


def _verschiebe(o: Ort, alt: str, neu: str) -> None:
    """Wie der Nutzer im Finder: die Datei an einen anderen Ort (Ordner werden angelegt)."""
    (o.wurzel / neu).parent.mkdir(parents=True, exist_ok=True)
    (o.wurzel / alt).rename(o.wurzel / neu)


def test_erklaerung_alle_modi(ablage, monkeypatch, capsys):
    vorbereitet(ablage, monkeypatch, capsys)
    stand = pruefung(ablage).stand()
    assert stand["erklaerung"] == ui.ERKLAERUNG_FELD and not stand.get("testset")
    assert set(ui.ERKLAERUNG_FELD) == {"name", "themenordner", "absender", "dokumentjahr"}
    assert "Es gibt keine Jahresordner mehr" in ui.ERKLAERUNG_FELD["dokumentjahr"]
    html = SEITE.read_text(encoding="utf-8")
    assert "stand.erklaerung" in html and 'stand.testset ? el("p", {className: "erklaerung"' not in html


def test_kennzeichen_je_feld(ablage, monkeypatch, capsys):
    vorbereitet(ablage, monkeypatch, capsys)
    stand = pruefung(ablage).stand()
    assert set(ui.KENNZEICHEN_FELD) == {"name", "themenordner", "absender", "zeitraum", "dokumentjahr"}
    assert set(ui.KENNZEICHEN_FELD.values()) <= KENNZEICHEN
    assert ui.KENNZEICHEN_FELD["zeitraum"] == "darf leer bleiben" and ui.KENNZEICHEN_FELD["dokumentjahr"] == \
        "nur Anzeige"
    assert stand["kennzeichen"] == ui.KENNZEICHEN_FELD
    html = SEITE.read_text(encoding="utf-8")
    assert "stand.kennzeichen" in html and "Zeitraum im Namen" in html


def test_kein_jahresfeld_alle_modi(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    (ablage.wurzel / VERS / SEEBLICK_ORDNER / "2024").mkdir()
    (ablage.wurzel / VERS / "2023").mkdir()
    p = pruefung(ablage)
    unter = p.stand()["unterordner"][VERS]
    assert SEEBLICK_ORDNER in unter and "2023" not in unter and "2024" not in unter
    assert all(isinstance(n, str) for n in unter)                              # keine Jahreslisten
    assert not hasattr(ui.Pruefung, "_mit_jahresordner")
    html = SEITE.read_text(encoding="utf-8")
    assert "jahre-" not in html and "datalist" not in html
    assert karte(p, docs["a"])["ort"]["jahr"] == ""


def test_ort_bleibt_ohne_jahresbewegung(ablage, monkeypatch, capsys):
    """Liegt ein Dokument in `<T>/<A>/<JJJJ>/` und der Nutzer aendert nur den Namen, bleibt es dort (das Jahr loest erst der
    Rueckbau auf); waehlt er einen anderen Absender-Ordner, kommt es ohne Jahr dorthin."""
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    a, b = karte(p, docs["a"]), karte(p, docs["b"])
    _verschiebe(ablage, a["pfad"], f"{VERS}/{SEEBLICK_ORDNER}/2024/{a['name']}")
    _verschiebe(ablage, b["pfad"], f"{VERS}/{SEEBLICK_ORDNER}/2024/{b['name']}")
    p = pruefung(ablage)
    a = karte(p, docs["a"])
    assert a["ort"] == {"themenordner": VERS, "absender": SEEBLICK_ORDNER, "jahr": "2024"}
    p.uebernehmen(auftrag(a, name="Nur-der-Name.pdf"))
    assert (ablage.wurzel / VERS / SEEBLICK_ORDNER / "2024" / "Nur-der-Name.pdf").is_file()
    b = karte(p, docs["b"])
    neu = p.uebernehmen(auftrag(b, absender=f"Anders-{GEHEIM}"))
    assert neu["karte"]["pfad"] == f"{VERS}/Anders-{GEHEIM}/{b['name']}"


def test_altes_formular_mit_jahr(ablage, monkeypatch, capsys):
    """Ein Formular mit `jahr` (alter Client) legt keinen Jahresordner an."""
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    b = karte(p, docs["b"])
    antwort = p.uebernehmen(auftrag(b, jahr="2024"))
    assert antwort["meldung"].startswith("Nichts geändert") and antwort["karte"]["pfad"] == b["pfad"]
    a = karte(p, docs["a"])
    p.uebernehmen(auftrag(a, name="Mit-Jahr-im-Formular.pdf", jahr="2023"))
    assert (ablage.wurzel / posixpath.dirname(a["pfad"]) / "Mit-Jahr-im-Formular.pdf").is_file()
    assert not [d for d in ablage.wurzel.rglob("*") if d.is_dir() and re.fullmatch(r"(19|20)\d\d", d.name)]


def test_steuer_nicht_waehlbar(ablage, monkeypatch, capsys):
    from tests.test_ablage_durchlauf import REGELN, WOHNEN, zuordnung
    docs = vorbereitet(ablage, monkeypatch, capsys)
    zuordnung(ablage, f"struktur: [{VERS}, {WOHNEN}, 01_Steuern]\n" + REGELN)
    p = pruefung(ablage)
    a, b = karte(p, docs["a"]), karte(p, docs["b"])
    assert "01_Steuern" not in p.themenordner() and "01_Steuern" not in p.stand()["unterordner"]
    with pytest.raises(ui.Abgelehnt) as fehler:
        p.uebernehmen(auftrag(b, themenordner="01_Steuern", absender=""))
    assert fehler.value.status == 400
    steuer = f"01_Steuern/2024/{a['name']}"
    _verschiebe(ablage, a["pfad"], steuer)
    p = pruefung(ablage)
    a = karte(p, docs["a"])
    assert a["ort"] == {"themenordner": "01_Steuern", "absender": "", "jahr": "2024"} and a["fehlt"] == []
    assert p.stimmt(auftrag(a))["karte"]["pfad"] == steuer
    p.uebernehmen(auftrag(karte(p, docs["a"]), name="Steuer-Beleg.pdf"))
    assert (ablage.wurzel / "01_Steuern" / "2024" / "Steuer-Beleg.pdf").is_file()


def test_fehlt_nur_pflicht_ordner(ablage, monkeypatch, capsys):
    docs = vorbereitet(ablage, monkeypatch, capsys)
    p = pruefung(ablage)
    assert p._fehlt({"themenordner": "", "absender": "", "jahr": ""}) == ["Zielordner"]
    assert p._fehlt({"themenordner": VERS, "absender": "", "jahr": ""}) == ["Absender-Ordner"]
    assert p._fehlt({"themenordner": VERS, "absender": "A", "jahr": ""}) == []
    assert p._fehlt({"themenordner": "01_Steuern", "absender": "", "jahr": ""}) == []
    for k in p.stand()["karten"]:
        assert k["fehlt"] == [], k["fehlt"]                                    # Zeitraum, Jahr, Name: nie «fehlt»
    a = karte(p, docs["a"])
    _verschiebe(ablage, a["pfad"], f"{VERS}/{a['name']}")
    assert karte(pruefung(ablage), docs["a"])["fehlt"] == ["Absender-Ordner"]


def test_grund_ohne_angabe_fehlt(ablage, monkeypatch, capsys):
    text = ui.grund_text("unsicher", ["feld_fehlt_was_ist_es"], {})
    assert "hat die Art nicht erkannt" in text and "Angabe fehlt" not in text and text.endswith("Name und Ort prüfen.")
    text = ui.grund_text("nicht_erkannt", ["feld_fehlt_absender_oder_titel"], {})
    assert "hat Absender oder Titel nicht erkannt" in text and text.endswith("selbst setzen.")
    assert "eine Angabe wurde nicht erkannt" in ui.grund_text("unsicher", ["feld_fehlt_erfunden"], {})
    docs = vorbereitet(ablage, monkeypatch, capsys)
    for k in pruefung(ablage).stand()["karten"]:
        assert "Angabe fehlt" not in json.dumps(k, ensure_ascii=False)
    assert docs


def test_grund_dauerhaft_und_name_angehaengt_in_klartext():
    """03-05h N-5: nur Anzeige, wie die uebrigen Gruende."""
    text = ui.grund_text("ohne_modell", [], {}, dauerhaft=True)
    assert "dreimal mit geänderten Regeln versucht" in text and "ohne_modell" not in text
    assert text.startswith(ui.grund_text("ohne_modell", [], {}))
    text = ui.grund_text("unsicher", ["name_angehaengt"], {})
    assert "nach dem Bereinigen blieb vom Namen kein Inhalt" in text and "name_angehaengt" not in text
