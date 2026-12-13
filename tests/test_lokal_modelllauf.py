"""Modelllauf (Phase 02, Plan 02-05): Vorabpruefung, Probe, Fortsetzen, Ausfall, Wahl. Offline, Ollama ersetzt."""

import json
import shutil
import stat
from pathlib import Path

import pytest

import dok_namer
import lokal_eval as le
import lokales_modell as lm
from tests.test_lokal_eval import ERFUNDEN, ORTE, _erfundene_kopie

TAGS = ["gemma4:12b-it-qat", "numind/nuextract3:Q6_K", "qwen3-vl:8b-instruct"]
braucht_werkzeuge = pytest.mark.skipif(
    not (shutil.which("gs") and shutil.which("tesseract")), reason="Ghostscript und Tesseract fehlen (Pflicht lokal)")
pytestmark = braucht_werkzeuge


class Absturz(BaseException):
    pass


class FalscherOllama:
    """Ersetzt Ollama: liest «Absender» aus der ersten Zeile des Textes, die Probewerte nur, wenn erlaubt."""

    def __init__(self, tags=TAGS, **verhalten):
        self.tags = tags
        self.v = verhalten
        self.aufrufe = []
        self.gesehen = set()
        self.doppelt = []

    def list(self):
        if self.v.get("ollama_aus"):
            raise ConnectionError("Ollama aus")
        return {"models": [{"model": t} for t in self.tags if t not in self.v.get("fehlt", ())]}

    def chat(self, **kw):
        tag = kw["model"]
        self.aufrufe.append((tag, "format" in kw))
        nutzer = kw["messages"][-1]
        text = nutzer["content"]
        schluessel = (tag, text, bool(nutzer.get("images")), "format" in kw)
        probe = text.startswith(("Rechnung\nBitte", "Marmorbach")) or "Eibenstein" in text
        if schluessel in self.gesehen and not probe:
            self.doppelt.append(schluessel)
        self.gesehen.add(schluessel)
        wirft_ab = self.v.get("wirft_ab", {}).get(tag)
        if wirft_ab is not None and len([a for a in self.aufrufe if a[0] == tag]) > wirft_ab:
            raise ConnectionError("weg")
        if self.v.get("absturz_nach") and len(self.aufrufe) > self.v["absturz_nach"]:
            raise Absturz
        if self.v.get("ohne_format_gueltig") and tag in self.v["ohne_format_gueltig"] and "format" in kw:
            return {"message": {"content": "kein json"}, "done_reason": "stop"}
        grund = "length" if self.v.get("length") == tag else "stop"
        tokens = 9000 if self.v.get("tokens") == tag else 300
        if self.v.get("leer") == tag:
            felder = {"absender": "", "art": "unbekannt", "datum": "unbekannt", "ordner": ""}
        else:
            absender = ""
            if "Eibenstein" in text and not self.v.get("ende_nicht"):
                absender = "Eibenstein Mondgarn"
            elif "Marmorbach" in text:
                absender = "Marmorbach Flussgarn"
            elif text.startswith("Rechnung\nBitte"):
                absender = "" if self.v.get("bild_nicht") else "Quarzfeld Zyklopenwerk"
            elif "Eibenstein" not in text:
                absender = text.splitlines()[0].replace(" AG", "") if text.strip() else ""
            felder = {"absender": absender, "art": "Rechnung", "datum": "", "ordner": "unsicher"}
        return {"message": {"content": json.dumps(felder)}, "done_reason": grund, "prompt_eval_count": tokens}


ECHT_PROBE, ECHT_BILD = le.probe_dokumente, le.lokal_text.bild_seite_1
_PROBE_CACHE: list = []


@pytest.fixture(autouse=True)
def schnell(monkeypatch, tmp_path_factory):
    """Die Probedokumente werden einmal wirklich erzeugt (gs), danach wiederverwendet; Dokumentbilder: Platzhalter."""
    def gemerkt(ordner):
        if not _PROBE_CACHE:
            _PROBE_CACHE.extend(ECHT_PROBE(ordner))
        return [dict(d) for d in _PROBE_CACHE]
    monkeypatch.setattr(le, "probe_dokumente", gemerkt)
    monkeypatch.setattr(le.lokal_text, "bild_seite_1", lambda pdf, ende=None: (b"\x89PNG-platzhalter", None))


@pytest.fixture
def lauf(tmp_path):
    kopie = _erfundene_kopie(tmp_path)
    projekt = tmp_path / "projekt"
    (projekt / "evals").mkdir(parents=True)
    for name in ("lokal_benennen.py", "lokal_text.py", "lokales_modell.py"):
        (projekt / name).write_text(f"# {name}\n", encoding="utf-8")
    shutil.copy(lm.PROJEKT / "modelle.toml", projekt / "modelle.toml")
    ausgabe = tmp_path / "ausgabe"
    ausgabe.mkdir()
    meldungen: list[str] = []

    def starte(client, **kw):
        return le.modelllauf(kopie, client=client, ausgabe=ausgabe, projekt=projekt, orte=ORTE, ocr=False,
                             melde=meldungen.append, **kw)
    starte.kopie, starte.ausgabe, starte.meldungen, starte.projekt = kopie, ausgabe, meldungen, projekt
    return starte


# --- Vorabpruefung -------------------------------------------------------------------------------------------

def test_vorab_meldet_alle_maengel_auf_einmal_und_laedt_nichts(lauf, monkeypatch):
    client = FalscherOllama(fehlt=(TAGS[1],))
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(le.EvalAbbruch) as info:
        lauf(client)
    meldung = str(info.value)
    assert "gs fehlt" in meldung and "tesseract fehlt" in meldung and f"Modell fehlt: {TAGS[1]}" in meldung
    assert client.aufrufe == []                                     # nichts gefragt, nichts geladen


def test_vorab_ollama_aus_ist_ein_klarer_abbruch(lauf):
    with pytest.raises(le.EvalAbbruch) as info:
        lauf(FalscherOllama(ollama_aus=True))
    assert "Ollama antwortet nicht" in str(info.value)


def test_vorab_kopie_ohne_done(lauf, tmp_path):
    with pytest.raises(le.EvalAbbruch):
        le.modelllauf(tmp_path / "leer", client=FalscherOllama(), ausgabe=lauf.ausgabe, projekt=lauf.projekt)


# --- Probe ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("verhalten", "grund"), [
    ({"length": TAGS[0]}, "done_reason length"),
    ({"tokens": TAGS[0]}, "15 % Reserve"),
    ({"bild_nicht": True}, "nicht gelesen"),
    ({"ende_nicht": True}, "nicht gelesen"),
    ({"leer": TAGS[0]}, "alle Antworten leer"),
])
def test_jeder_probeverstoss_haelt_den_lauf_mit_grund_an(lauf, verhalten, grund):
    with pytest.raises(le.ProbeVerstoss) as info:
        lauf(FalscherOllama(**verhalten))
    assert grund in str(info.value)
    assert not [n for absender, _ in ERFUNDEN for n in absender.split("-") if n in str(info.value)]


def test_probe_zeitgrenze(lauf):
    uhr = iter(range(0, 10_000, 400))
    with pytest.raises(le.ProbeVerstoss) as info:
        lauf(FalscherOllama(), jetzt=lambda: next(uhr), probe_sekunden=600)
    assert "Zeitgrenze" in str(info.value)


def test_nuextract_format_wird_nach_gueltigkeit_gewaehlt_und_danach_fest(lauf):
    client = FalscherOllama(ohne_format_gueltig=[TAGS[1]])
    zahlen = lauf(client)
    assert zahlen["modelle"][TAGS[1]]["variante"] == "ohne_format"
    assert zahlen["modelle"][TAGS[0]]["variante"] == "mit_format"
    nach_probe = [a for a in client.aufrufe if a[0] == TAGS[1]][-10:]
    assert nach_probe and not any(mit for _, mit in nach_probe)         # danach fest ohne format


# --- Lauf -----------------------------------------------------------------------------------------------------

def test_lauf_antworten_der_pruefhaelfte_versiegelt_nur_zahlen_im_bericht(lauf, capsys):
    client = FalscherOllama()
    zahlen = lauf(client)
    teilung = le.teile(lauf.kopie, orte=ORTE, lesbar=lambda p: None)
    dev, pruef = teilung.haelfte("entwicklung"), teilung.haelfte("pruefung")
    assert dev and pruef
    for tag in TAGS:
        assert zahlen["modelle"][tag]["antworten"] == len(dev)
        assert zahlen["modelle"][tag]["pruef_aufrufe"] == len(pruef)
    gespeichert = [json.loads(z) for z in (lauf.kopie / lm.ANTWORTEN_DATEI).read_text(encoding="utf-8").splitlines()]
    shas = {e["sha256"] for e in pruef}
    assert {g["pdf"] for g in gespeichert if g["tag"] == TAGS[0]} >= shas        # versiegelt gespeichert
    assert not (lauf.kopie / le.AUSGEWERTET_DATEI).exists()
    # keine Pruefdatei in Namensliste und Bewertung
    import csv
    pruef_pfade = {Path(e["pfad"]).name for e in pruef}
    liste = (lauf.ausgabe / le.NAMENSLISTE).read_text(encoding="utf-8")
    assert not [n for n in pruef_pfade if n in liste]
    assert len(list(csv.DictReader(liste.splitlines()))) == len(dev) * (1 + 3 * 3)
    for name in (le.NAMENSLISTE, le.BEWERTUNG):
        assert stat.S_IMODE((lauf.ausgabe / name).stat().st_mode) == 0o600
    assert stat.S_IMODE((lauf.kopie / le.FORTSCHRITT_DATEI).stat().st_mode) == 0o600


def test_ausgabe_und_bericht_ohne_namen(lauf, capsys):
    zahlen = lauf(FalscherOllama())
    bericht = (lauf.ausgabe / le.MODELL_BERICHT).read_text(encoding="utf-8")
    kanaele = "\n".join(lauf.meldungen) + bericht + json.dumps(zahlen, default=str) + "".join(capsys.readouterr())
    gefunden = [n for absender, _ in ERFUNDEN for n in absender.split("-") if n.lower() in kanaele.lower()]
    assert not gefunden and ".pdf" not in kanaele
    assert "Hochrechnung" in "\n".join(lauf.meldungen) and "Vorabpruefung" in "\n".join(lauf.meldungen)


def test_abbruch_und_fortsetzen_ohne_doppelten_aufruf(lauf):
    client = FalscherOllama()
    with pytest.raises(Absturz):
        lauf(FalscherOllama(absturz_nach=30))       # mitten im Lauf
    zwei = FalscherOllama()
    lauf(zwei)
    assert zwei.doppelt == []
    # ein dritter Lauf fragt nichts mehr
    drei = FalscherOllama()
    lauf(drei)
    assert drei.aufrufe == []
    assert client.aufrufe == []


def test_ausfall_nach_zehn_fehlern_in_folge_die_anderen_laufen(lauf):
    client = FalscherOllama(wirft_ab={TAGS[0]: 6})
    zahlen = lauf(client)
    assert zahlen["modelle"][TAGS[0]]["ausgefallen"] is True
    assert not zahlen["modelle"][TAGS[1]]["ausgefallen"] and zahlen["modelle"][TAGS[1]]["antworten"] > 0
    fehlerhafte = len([a for a in client.aufrufe if a[0] == TAGS[0]]) - 6
    assert fehlerhafte == le.AUSFALL_SERIE
    # beim Fortsetzen bleibt es ausgefallen
    zwei = FalscherOllama()
    lauf(zwei)
    assert not [a for a in zwei.aufrufe if a[0] == TAGS[0]]


def test_modelle_laufen_hintereinander_nicht_wechselnd(lauf):
    client = FalscherOllama()
    lauf(client)
    reihenfolge = [a[0] for a in client.aufrufe]
    wechsel = sum(1 for a, b in zip(reihenfolge, reihenfolge[1:], strict=False) if a != b)
    assert wechsel <= len(TAGS) * 2           # Probe je Modell, dann je Modell ein Block


def test_cli_modelllauf_bricht_ohne_namen_ab(tmp_path, monkeypatch):
    monkeypatch.setattr("sys.argv", ["dok_namer.py", "--modelllauf", str(tmp_path / "gibt-es-nicht")])
    with pytest.raises(SystemExit) as info:
        dok_namer.main()
    assert str(info.value.code).startswith("Abbruch")
    assert dok_namer.__name__ and le.PROBE_SEKUNDEN == 600


# --- Wahl nach E4 ---------------------------------------------------------------------------------------------

def _modell(punkte, irre=0, zeit=10.0, ungueltig=0.0, ausgefallen=False, modus="einig-sonst-einzeln"):
    return {"kombinationen": {modus: {"punkte": punkte, "irrefuehrend": irre},
                              "modell-vor-regel": {"punkte": punkte - 5, "irrefuehrend": irre}},
            "zeit": zeit, "ungueltig": ungueltig, "ausgefallen": ausgefallen}


def test_wahl_beste_kombination_je_modell_und_mehr_punkte_gewinnt():
    wahl = le.entscheide({"a": _modell(150), "b": _modell(130)}, regeln_punkte=100)
    assert wahl["weg"] == "a" and wahl["kombination"] == "einig-sonst-einzeln"


def test_gleichstand_bis_6_punkte_weniger_irrefuehrend_dann_zeit():
    assert le.entscheide({"a": _modell(150, irre=3), "b": _modell(145, irre=1)}, 100)["weg"] == "b"
    assert le.entscheide({"a": _modell(150, irre=1, zeit=40), "b": _modell(146, irre=1, zeit=20)}, 100)["weg"] == "b"
    assert le.entscheide({"a": _modell(150, irre=3), "b": _modell(143, irre=0)}, 100)["weg"] == "a"     # 7 Punkte


def test_regeln_allein_nur_mit_mehr_punkten_als_jedes_modell():
    modelle = {"a": _modell(150), "b": _modell(120)}
    assert le.entscheide(modelle, regeln_punkte=150)["weg"] == "a"          # gleich: kein Bonus fuer die Regeln
    assert le.entscheide(modelle, regeln_punkte=151)["weg"] == "regeln"


def test_unzulaessige_modelle_ausgefallen_ungueltig_zu_langsam():
    modelle = {"a": _modell(200, ungueltig=0.06), "b": _modell(190, zeit=61), "c": _modell(180, ausgefallen=True),
               "d": _modell(100)}
    assert le.entscheide(modelle, 50)["weg"] == "d"
    assert le.entscheide({k: v for k, v in modelle.items() if k != "d"}, 50)["weg"] == "regeln"
    grenzfall = {"a": _modell(100, ungueltig=0.05, zeit=60)}
    assert le.entscheide(grenzfall, 10)["weg"] == "a"


def test_probedokumente_sind_erfunden_mit_echten_bildern_und_im_textlimit(tmp_path, monkeypatch):
    monkeypatch.setattr(le.lokal_text, "bild_seite_1", ECHT_BILD)
    docs = ECHT_PROBE(tmp_path)
    assert [d["art"] for d in docs] == ["normal", "bild", "ende"]
    assert all(d["bild"] and d["bild"].startswith(b"\x89PNG") for d in docs)
    assert len(docs[2]["text"]) <= lm.MAX_ZEICHEN and le.PROBE_ENDE_WERT in docs[2]["text"][-100:]
    assert le.PROBE_BILD_WERT not in docs[1]["text"] and le.PROBE_ENDE_WERT not in docs[0]["text"]


# --- Echte Eval mit eingefrorenem Modell -----------------------------------------------------------------------

def _pruefung(lauf, tag, **kw):
    return le.echt_eval(lauf.kopie, "pruefung", modell=tag, ausgabe=lauf.ausgabe, projekt=lauf.projekt, orte=ORTE,
                        ocr=False, **kw)


def test_pruefhaelfte_mit_modell_nur_aus_gespeicherten_antworten_und_einmal(lauf, monkeypatch):
    tag = "gemma4:12b-it-qat"
    le.friere_ein(tag, projekt=lauf.projekt, kombination="modell-vor-regel", variante="mit_format",
                  ordner_modell=True)
    with pytest.raises(le.EvalAbbruch, match="Antwort fehlt"):
        _pruefung(lauf, tag)
    assert not (lauf.kopie / le.AUSGEWERTET_DATEI).exists()
    (lauf.kopie / le.TEILUNG_DATEI).unlink(missing_ok=True)
    lauf(FalscherOllama(), modelle=[tag])
    aufrufe = []
    echt = le.lb.kombiniere

    def merke(*a, **k):
        aufrufe.append((a[4], k["modell_ordner"]))
        return echt(*a, **k)
    monkeypatch.setattr(le.lb, "kombiniere", merke)
    zahlen = _pruefung(lauf, tag)
    assert zahlen["auswertung"]["dokumente"] > 0 and zahlen["fehler"] == {}
    assert set(aufrufe) == {("modell-vor-regel", True)}
    with pytest.raises(le.SchonAusgewertet):
        _pruefung(lauf, tag)
    urteile = lauf.kopie / "urteile.csv"
    urteile.write_text("id,urteil\n", encoding="utf-8")
    zweit = _pruefung(lauf, tag, bewertung=urteile)        # nur Urteile nachtragen, gleiche Fassung
    assert zweit["auswertung"] == zahlen["auswertung"]
    le.friere_ein(tag, projekt=lauf.projekt, kombination="regel-vor-modell", variante="mit_format")
    with pytest.raises(le.SchonAusgewertet):               # andere Fassung: nie ein zweites Mal
        _pruefung(lauf, tag, bewertung=urteile)


# --- Plan 02-09: Antworten holen, Entwicklung ohne Stempel, Reserve mit Modell -----------------------------------

TAG = "gemma4:12b-it-qat"
ANGABEN = {"kombination": "modell-vor-regel", "variante": "mit_format", "ordner_modell": True}


def _entwicklung(lauf, **kw):
    """Entwicklung mit Modell ohne Stempel: die Angaben stehen im Aufruf."""
    return le.echt_eval(lauf.kopie, "entwicklung", modell=TAG, ausgabe=lauf.ausgabe, projekt=lauf.projekt, orte=ORTE,
                        ocr=False, **ANGABEN, **kw)


def _holen(lauf, client, haelfte="entwicklung", **kw):
    meldungen: list[str] = []
    zahlen = le.antworten_holen(lauf.kopie, haelfte, modell=TAG, variante="mit_format", projekt=lauf.projekt,
                                client=client, ocr=False, orte=ORTE, melde=meldungen.append, **kw)
    return zahlen, meldungen


def test_entwicklung_mit_modell_braucht_keinen_stempel_und_fragt_nie(lauf):
    assert le.lies_stempel(lauf.projekt) is None
    with pytest.raises(le.EvalAbbruch) as info:
        _entwicklung(lauf)
    meldung = str(info.value)
    assert "Antwort fehlt bei" in meldung and "--antworten-holen" in meldung
    anzahl = int(meldung.split("bei ")[1].split(" von ")[0])
    assert anzahl > 0 and not (lauf.ausgabe / le.BERICHT).exists()      # nichts ausgewertet, nichts geschrieben
    ollama = FalscherOllama()
    zahlen, _ = _holen(lauf, ollama)
    assert zahlen["gefragt"] == anzahl and zahlen["gespeichert"] == anzahl and zahlen["fehler"] == {}
    auswertung = _entwicklung(lauf)
    assert auswertung["auswertung"]["dokumente"] == anzahl
    assert len(ollama.aufrufe) == anzahl                                # geholt, bei der Auswertung nie gefragt


def test_ohne_kombination_verlangt_die_entwicklung_mit_modell_weiter_den_stempel(lauf):
    with pytest.raises(le.StempelFehlt):
        le.echt_eval(lauf.kopie, "entwicklung", modell=TAG, ausgabe=lauf.ausgabe, projekt=lauf.projekt, orte=ORTE,
                     ocr=False)
    with pytest.raises(le.EvalAbbruch, match="kombination"):
        le.echt_eval(lauf.kopie, "entwicklung", modell=TAG, kombination="frei-erfunden", ausgabe=lauf.ausgabe,
                     projekt=lauf.projekt, orte=ORTE, ocr=False)


def test_antworten_holen_nennt_zuerst_wie_viele_fehlen_und_fragt_nur_diese(lauf):
    ollama = FalscherOllama()
    zahlen, meldungen = _holen(lauf, ollama)
    assert meldungen[0].startswith(f"{zahlen['gefragt']} von {zahlen['dokumente']} Antworten fehlen")
    assert zahlen["vorhanden"] == 0 and len(ollama.aufrufe) == zahlen["gefragt"] > 0
    zweit, meldungen2 = _holen(lauf, FalscherOllama())
    assert zweit["gefragt"] == 0 and zweit["vorhanden"] == zahlen["gefragt"] and meldungen2[0].startswith("0 von")
    # nur Zahlen und Fehlerarten in den Meldungen
    namen = [w for absender, _ in ERFUNDEN for w in absender.split("-")]
    text = " ".join(meldungen + meldungen2) + json.dumps(zahlen)
    assert not [n for n in namen if n.lower() in text.lower()]
    assert not (lauf.ausgabe / le.BERICHT).exists()                    # wertet nichts aus


def test_antworten_holen_ist_fortsetzbar_ohne_doppelten_aufruf(lauf):
    erste = FalscherOllama(absturz_nach=4)
    with pytest.raises(Absturz):
        _holen(lauf, erste)
    zweite = FalscherOllama()
    zahlen, _ = _holen(lauf, zweite)
    gesamt = zahlen["dokumente"]
    assert zahlen["vorhanden"] == 4 and zahlen["gefragt"] == gesamt - 4 - zahlen["unlesbar"]
    # Nur der Aufruf, der abstürzte (der fünfte, nie beantwortet und nie gespeichert), wird wiederholt.
    assert len(erste.aufrufe) == 5 and len(set(erste.gesehen) & set(zweite.gesehen)) == 1
    assert not erste.doppelt and not zweite.doppelt and len(zweite.aufrufe) == zahlen["gefragt"]


def test_antworten_holen_zaehlt_fehlerarten_und_bricht_bei_ausfall_ab(lauf):
    class JedeDritte(FalscherOllama):
        def chat(self, **kw):
            if (len(self.aufrufe) + 1) % 3 == 0:
                self.aufrufe.append((kw["model"], "format" in kw))
                raise ConnectionError("weg")
            return super().chat(**kw)

    zahlen, _ = _holen(lauf, JedeDritte())
    erwartet_fehler = zahlen["gefragt"] // 3
    assert zahlen["fehler"] == {"ollama_aus": erwartet_fehler} and erwartet_fehler > 0
    assert zahlen["gespeichert"] == zahlen["gefragt"] - erwartet_fehler
    nach, _ = _holen(lauf, FalscherOllama())                             # nur die fehlgeschlagenen
    assert nach["gefragt"] == erwartet_fehler and nach["fehler"] == {}
    (lauf.kopie / "dok-namer-antworten.jsonl").unlink(missing_ok=True)
    with pytest.raises(le.EvalAbbruch, match="zehn Fehler in Folge"):
        _holen(lauf, FalscherOllama(wirft_ab={TAG: 0}))


def test_antworten_holen_prueft_ollama_modell_und_angaben(lauf):
    with pytest.raises(le.EvalAbbruch, match="antwortet nicht"):
        _holen(lauf, FalscherOllama(ollama_aus=True))
    with pytest.raises(le.EvalAbbruch, match="Modell fehlt"):
        _holen(lauf, FalscherOllama(fehlt=(TAG,)))
    for kw in ({"modell": "regeln"}, {"modell": ""}):
        with pytest.raises(le.EvalAbbruch, match="Modell"):
            le.antworten_holen(lauf.kopie, "entwicklung", projekt=lauf.projekt, ocr=False, orte=ORTE, **kw)
    with pytest.raises(le.EvalAbbruch, match="Entwicklungshaelfte|Haelfte"):
        le.antworten_holen(lauf.kopie, "pruefung", modell=TAG, projekt=lauf.projekt)
    with pytest.raises(le.EvalAbbruch, match="nur fuer die Reserve"):
        le.antworten_holen(lauf.kopie, "entwicklung", modell=TAG, erwartet=3, projekt=lauf.projekt)


def test_antworten_holen_mit_regel_ohne_schalter_bricht_ab_ohne_zu_fragen(lauf):
    ollama = FalscherOllama()
    if not hasattr(le.lb, "Regelwahl"):
        with pytest.raises(le.EvalAbbruch, match="keinen Schalter"):
            _holen(lauf, ollama, regeln={"datum_neu": True})
        assert ollama.aufrufe == []


def test_reserve_mit_modell_stempel_antworten_marke_einmal(lauf, monkeypatch):
    monkeypatch.setattr(le, "STICHPROBE", 3)
    # Teilung mit kleiner Stichprobe erzeugen (nur die Entwicklung, keine Antworten nötig: Regeln allein)
    le.echt_eval(lauf.kopie, "entwicklung", ausgabe=lauf.ausgabe, projekt=lauf.projekt, orte=ORTE, ocr=False)
    with pytest.raises(le.StempelFehlt):                              # ohne Stempel: weder holen noch auswerten
        _holen(lauf, FalscherOllama(), haelfte="reserve")
    le.friere_ein(TAG, projekt=lauf.projekt, **ANGABEN)
    teilung = le.teile(lauf.kopie)
    anzahl = len(le.reserve_eintraege(teilung))
    with pytest.raises(le.EvalAbbruch, match="nur an der Entwicklungshaelfte"):
        _holen(lauf, FalscherOllama(), haelfte="reserve", regeln={"datum_neu": True})
    with pytest.raises(le.EvalAbbruch, match="weicht von --erwartet ab"):
        _holen(lauf, FalscherOllama(), haelfte="reserve", erwartet=anzahl + 1)
    with pytest.raises(le.EvalAbbruch, match="Stempel"):
        le.antworten_holen(lauf.kopie, "reserve", modell=TAG, variante="ohne_format", projekt=lauf.projekt,
                           client=FalscherOllama(), ocr=False, orte=ORTE)
    ollama = FalscherOllama()
    zahlen, _ = _holen(lauf, ollama, haelfte="reserve", erwartet=anzahl)
    assert zahlen["dokumente"] == anzahl and zahlen["gespeichert"] == anzahl
    reserve_texte = len(ollama.aufrufe)
    assert reserve_texte == anzahl
    le.schreibe_reserve_marke(lauf.kopie, modell=TAG, projekt=lauf.projekt, erwartet=anzahl)
    with pytest.raises(le.EvalAbbruch, match="nicht committet"):
        le.echt_eval(lauf.kopie, "reserve", modell=TAG, ausgabe=lauf.ausgabe, projekt=lauf.projekt, orte=ORTE,
                     ocr=False, committet=lambda p, pr: False)
    ergebnis = le.echt_eval(lauf.kopie, "reserve", modell=TAG, ausgabe=lauf.ausgabe, projekt=lauf.projekt, orte=ORTE,
                            ocr=False, erwartet=anzahl, committet=lambda p, pr: True)
    assert ergebnis["reserve"] == {"anzahl": anzahl, "laeufe": 1} and ergebnis["auswertung"]["dokumente"] == anzahl
    assert len(ollama.aufrufe) == reserve_texte                       # die Auswertung hat nie gefragt
    # Wiederlauf: gleiche Zahlen, Läufe gezählt
    nochmal = le.echt_eval(lauf.kopie, "reserve", modell=TAG, ausgabe=lauf.ausgabe, projekt=lauf.projekt, orte=ORTE,
                           ocr=False, committet=lambda p, pr: True)
    assert nochmal["reserve"]["laeufe"] == 2 and nochmal["auswertung"] == ergebnis["auswertung"]


def test_reserve_mit_fehlenden_antworten_bricht_ab_ohne_marke_zu_schreiben(lauf, monkeypatch):
    monkeypatch.setattr(le, "STICHPROBE", 3)
    le.echt_eval(lauf.kopie, "entwicklung", ausgabe=lauf.ausgabe, projekt=lauf.projekt, orte=ORTE, ocr=False)
    le.friere_ein(TAG, projekt=lauf.projekt, **ANGABEN)
    le.schreibe_reserve_marke(lauf.kopie, modell=TAG, projekt=lauf.projekt)
    with pytest.raises(le.EvalAbbruch, match="zuerst --antworten-holen"):
        le.echt_eval(lauf.kopie, "reserve", modell=TAG, ausgabe=lauf.ausgabe, projekt=lauf.projekt, orte=ORTE,
                     ocr=False, committet=lambda p, pr: True)
    assert not (lauf.kopie / le.RESERVE_AUSGEWERTET).exists()           # kein Fehlstart verbraucht die Reserve


def test_cli_neue_schalter_brechen_ohne_namen_ab(tmp_path, monkeypatch):
    import dok_namer

    for argv in (["--antworten-holen", str(tmp_path)], ["--antworten-holen", str(tmp_path), "--haelfte", "pruefung"]):
        monkeypatch.setattr("sys.argv", ["dok_namer.py", *argv])
        with pytest.raises(SystemExit) as info:
            dok_namer.main()
        assert "Abbruch" in str(info.value.code)
    monkeypatch.setattr("sys.argv", ["dok_namer.py", "--echt-eval", str(tmp_path), "--haelfte", "entwicklung",
                                     "--regel", "kaputt"])
    with pytest.raises(SystemExit) as info:
        dok_namer.main()
    assert "Abbruch" in str(info.value.code)
