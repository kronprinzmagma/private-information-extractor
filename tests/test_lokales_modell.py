"""Lokales Modell (Phase 02, Plan 02-04): Wahl, Auftrag, Antwort, Speicher. Offline: ein ersetzter Ollama-Client."""

import json
import stat

import pytest

import lokales_modell as lm

SCHLUESSEL = ("01_Steuern", "02_Bank")
GUT = {"absender": "Talblick Energie", "art": "Rechnung", "datum": "2024-03-15", "ordner": "01_Steuern"}


class FalscherOllama:
    """Ersetzt den Client: merkt sich die Aufrufe, antwortet mit einer festen Antwort oder wirft."""

    def __init__(self, antwort=None, wirft=None):
        self.antwort = antwort if antwort is not None else {
            "message": {"content": json.dumps(GUT)}, "done_reason": "stop", "prompt_eval_count": 321}
        self.wirft = wirft
        self.aufrufe = []

    def chat(self, **kw):
        self.aufrufe.append(kw)
        if self.wirft:
            raise self.wirft
        return self.antwort


def _frage(client, tag="gemma4:12b-it-qat", **kw):
    daten = kw.pop("profil_daten", None)
    if daten is None:
        daten = lm.profil(tag)
    return lm.frage("Ein Text", None, tag, ordner_schluessel=SCHLUESSEL, client=client, profil_daten=daten, **kw)


# --- Wahl ---------------------------------------------------------------------------------------------

@pytest.fixture
def sauber(monkeypatch, tmp_path):
    monkeypatch.delenv(lm.WAHL_ENV, raising=False)
    monkeypatch.setenv(lm.WAHLDATEI_ENV, str(tmp_path / "gibt-es-nicht.toml"))
    return tmp_path


def test_ohne_datei_gilt_die_vorgabe(sauber):
    assert lm.waehle("dok-namer", "gemma4:12b-it-qat") == ("gemma4:12b-it-qat", "modelle.toml")
    assert lm.waehle("dok-namer", "") == ("", "modelle.toml")


def test_reihenfolge_befehl_umgebung_repo_standard_vorgabe(sauber, monkeypatch):
    datei = sauber / "modell.toml"
    datei.write_text('[standard]\nmodell = "std:1b"\n[dok-namer]\nmodell = "repo:2b"\n', encoding="utf-8")
    monkeypatch.setenv(lm.WAHLDATEI_ENV, str(datei))
    assert lm.waehle("dok-namer", "vorgabe:3b") == ("repo:2b", "Wahldatei [dok-namer]")
    assert lm.waehle("anderes-repo", "vorgabe:3b") == ("std:1b", "Wahldatei [standard]")
    monkeypatch.setenv(lm.WAHL_ENV, "env:4b")
    assert lm.waehle("dok-namer", "vorgabe:3b") == ("env:4b", "LOKALES_MODELL")
    assert lm.waehle("dok-namer", "vorgabe:3b", "befehl:5b") == ("befehl:5b", "Befehl")


def test_kaputte_wahldatei_oder_ungueltiger_tag_bricht_ab(sauber, monkeypatch):
    datei = sauber / "modell.toml"
    monkeypatch.setenv(lm.WAHLDATEI_ENV, str(datei))
    datei.write_text("das ist [kein toml", encoding="utf-8")
    with pytest.raises(lm.ModellFehler):
        lm.waehle("dok-namer", "")
    datei.write_text('[dok-namer]\nandere = "x"\n', encoding="utf-8")
    with pytest.raises(lm.ModellFehler):
        lm.waehle("dok-namer", "")
    datei.write_text('[dok-namer]\nmodell = 7\n', encoding="utf-8")
    with pytest.raises(lm.ModellFehler):
        lm.waehle("dok-namer", "")
    datei.write_text('[dok-namer]\nmodell = "x y; rm"\n', encoding="utf-8")
    with pytest.raises(lm.ModellFehler):
        lm.waehle("dok-namer", "")


@pytest.mark.parametrize("tag", [
    "gpt-oss:120b-cloud", "kimi-k2:cloud", "http://host:11434/modell", "registry.example.com/modell:1",
    "modell mit leerzeichen", "../etc/passwd"])
def test_cloud_und_fremde_hosts_werden_abgewiesen(tag):
    with pytest.raises(lm.ModellFehler):
        lm.pruefe_tag(tag)
    client = FalscherOllama()
    antwort = _frage(client, tag, profil_daten={})
    assert antwort.fehler == "abgewiesen" and client.aufrufe == []


@pytest.mark.parametrize("tag", ["gemma4:12b-it-qat", "numind/nuextract3:Q6_K", "qwen2.5:7b", "llama3.2"])
def test_lokale_tags_gelten(tag):
    assert lm.pruefe_tag(tag) == tag
    assert lm.pruefe_tag("regeln") == "" and lm.pruefe_tag("") == ""


def test_modelle_toml_ist_gueltig_mit_den_drei_profilen():
    daten = lm.lade_profile()
    assert lm.gewaehlt_in_datei() == ""            # Regeln allein, bis 05 gewaehlt hat
    assert set(daten["profil"]) == {"gemma4:12b-it-qat", "numind/nuextract3:Q6_K", "qwen3-vl:8b-instruct"}
    assert lm.profil("numind/nuextract3:Q6_K")["rollen"] == "nuextract"
    assert lm.profil("gemma4:12b-it-qat")["temperatur"] == 0
    assert lm.profil("unbekannt:1b")["zeitlimit_s"] == 180


def test_kaputte_profildatei_bricht_ab(tmp_path):
    kaputt = tmp_path / "m.toml"
    kaputt.write_text("[standard", encoding="utf-8")
    with pytest.raises(lm.ModellFehler):
        lm.lade_profile(kaputt)
    kaputt.write_text('gewaehlt = ""\n', encoding="utf-8")
    with pytest.raises(lm.ModellFehler):
        lm.lade_profile(kaputt)
    with pytest.raises(lm.ModellFehler):
        lm.lade_profile(tmp_path / "fehlt.toml")


# --- Auftrag --------------------------------------------------------------------------------------------

def test_gleicher_inhalt_fuer_jedes_profil_nuextract_mit_eigenen_rollen(tmp_path):
    png = tmp_path / "s.png"
    png.write_bytes(b"png")
    gemma, nu = FalscherOllama(), FalscherOllama()
    lm.frage("Text", png, "gemma4:12b-it-qat", ordner_schluessel=SCHLUESSEL, client=gemma)
    lm.frage("Text", png, "numind/nuextract3:Q6_K", ordner_schluessel=SCHLUESSEL, client=nu)
    a, b = gemma.aufrufe[0], nu.aufrufe[0]
    assert [m["role"] for m in a["messages"]] == ["system", "user"]
    assert [m["role"] for m in b["messages"]] == ["template", "instructions", "user"]
    assert a["messages"][0]["content"] == b["messages"][1]["content"]       # derselbe Auftrag
    assert a["messages"][-1] == b["messages"][-1]                           # derselbe Inhalt samt Bild
    assert a["messages"][-1]["images"] == [str(png)]                        # Bild als Pfad
    assert a["options"]["temperature"] == 0 and a["think"] is False and a["stream"] is False
    assert a["format"]["properties"]["ordner"]["enum"] == [*SCHLUESSEL, "unsicher"]


def test_format_nur_wenn_das_profil_es_will():
    client = FalscherOllama()
    _frage(client, profil_daten={**lm.profil("gemma4:12b-it-qat"), "format": False})
    assert "format" not in client.aufrufe[0]


def test_text_wird_auf_6000_zeichen_gekuerzt():
    client = FalscherOllama()
    lm.frage("x" * 9000, None, "gemma4:12b-it-qat", ordner_schluessel=SCHLUESSEL, client=client,
             profil_daten=lm.profil("gemma4:12b-it-qat"))
    assert len(client.aufrufe[0]["messages"][-1]["content"]) == 6000


def test_auftrag_enthaelt_arten_und_ordner_aber_kein_beispiel():
    text = lm.auftrag(SCHLUESSEL)
    assert "Rechnung" in text and "01_Steuern" in text and "unsicher" in text
    assert "Aussteller" in text and "Frist" in text
    # kein Beispieldatum und keine Beispielfirma
    import re
    assert not re.search(r"\d{4}-\d{2}-\d{2}\b(?<!JJJJ-MM-TT)", text.replace("JJJJ-MM-TT", ""))
    assert not re.search(r"\b(?:AG|GmbH)\b", text)


# --- Antworten ------------------------------------------------------------------------------------------

def test_gueltige_antwort_liefert_die_felder_und_tokens():
    antwort = _frage(FalscherOllama())
    assert antwort.felder == {**GUT} and antwort.fehler == "" and antwort.done_reason == "stop"
    assert antwort.prompt_eval_count == 321 and not antwort.aus_speicher


def _antwort(inhalt):
    return _frage(FalscherOllama({"message": {"content": inhalt}, "done_reason": "stop"}))


@pytest.mark.parametrize("inhalt", ["kein json", "[1, 2]", "", "{kaputt", "Entschuldigung, das kann ich nicht."])
def test_ungueltig_nur_ohne_lesbares_json_objekt(inhalt):
    antwort = _antwort(inhalt)
    assert antwort.felder is None and antwort.fehler == "ungueltig" and antwort.geleert == {}


@pytest.mark.parametrize(("aenderung", "feld", "grund"), [
    ({"art": "Erfundene Art"}, "art", "nicht_in_liste"),
    ({"ordner": "99_Erfunden"}, "ordner", "nicht_in_liste"),
    ({"datum": "kein Datum"}, "datum", "unlesbar"),
    ({"datum": "31.02.2024"}, "datum", "unlesbar"),
    ({"absender": 5}, "absender", "unlesbar"),
    ({"absender": "a" * 200}, "absender", "zu_lang"),
    ({"absender": "zwei\nZeilen"}, "absender", "zu_lang"),
])
def test_ein_unpassendes_feld_leert_nur_dieses_feld(aenderung, feld, grund):
    antwort = _antwort(json.dumps({**GUT, **aenderung}))
    assert antwort.fehler == "" and antwort.felder is not None
    assert antwort.felder[feld] == ""
    assert {k: v for k, v in antwort.felder.items() if k != feld} == {k: v for k, v in GUT.items() if k != feld}
    assert antwort.geleert == {grund: 1}


def test_fehlende_felder_zaehlen_ueberzaehlige_schluessel_nicht():
    antwort = _antwort(json.dumps({"absender": "Talblick Energie", "extra": "x", "noch": 1}))
    assert antwort.felder == {"absender": "Talblick Energie", "art": "", "datum": "", "ordner": ""}
    assert antwort.geleert == {"fehlend": 3}
    assert _antwort(json.dumps({**GUT, "extra": "x"})).geleert == {}


@pytest.mark.parametrize("inhalt", [
    json.dumps(GUT),
    "```json\n" + json.dumps(GUT) + "\n```",
    "Hier ist das Ergebnis:\n" + json.dumps(GUT) + "\nGern geschehen.",
    "Zuerst {nicht json} und dann " + json.dumps(GUT),
])
def test_json_in_codeblock_oder_mit_text_wird_angenommen(inhalt):
    assert _antwort(inhalt).felder == GUT


def test_art_und_ordner_ohne_gross_kleinschreibung_schluessel_auch():
    antwort = _antwort(json.dumps({"Absender": "X", "ART": "rechnung", "Datum": "2024-03-15", "Ordner": "01_STEUERN"}))
    assert antwort.felder == {"absender": "X", "art": "Rechnung", "datum": "2024-03-15", "ordner": "01_Steuern"}
    assert antwort.geleert == {}
    assert _antwort(json.dumps({**GUT, "ordner": "UNSICHER"})).felder["ordner"] == "unsicher"


@pytest.mark.parametrize(("roh", "iso"), [
    ("15.03.2024", "2024-03-15"), ("5.3.2024", "2024-03-05"), ("03.2024", "2024-03"), ("20240315", "2024-03-15"),
    ("2024-03-15", "2024-03-15"), ("2024-03-15T10:20:30", "2024-03-15"), ("2024-03-15 10:20", "2024-03-15"),
    ("2024-03", "2024-03"), ("2024-13", None), ("2024-02-30", None), ("12.13.2024", None), ("gestern", None),
    ("15. März 2024", None),
])
def test_daten_werden_nach_iso_umgeschrieben(roh, iso):
    assert lm.normiere_datum(roh) == iso


def test_unbekannt_und_leer_sind_leer_ohne_zaehlung():
    antwort = _antwort(json.dumps({"absender": "", "art": "Unbekannt", "datum": "UNBEKANNT", "ordner": ""}))
    assert antwort.felder == dict.fromkeys(lm.FELDER, "") and antwort.geleert == {}


def test_unbekannt_wird_leer():
    inhalt = json.dumps({**GUT, "art": "unbekannt", "datum": "unbekannt"})
    antwort = _frage(FalscherOllama({"message": {"content": inhalt}, "done_reason": "stop"}))
    assert antwort.felder["art"] == "" and antwort.felder["datum"] == ""


def test_abgeschnittene_antwort_zeitlimit_und_ollama_aus_werden_gezaehlt():
    abgeschnitten = FalscherOllama({"message": {"content": json.dumps(GUT)}, "done_reason": "length"})
    assert _frage(abgeschnitten).fehler == "abgeschnitten"
    assert _frage(FalscherOllama(wirft=TimeoutError("Geheim-Dokument.pdf"))).fehler == "zeitlimit"
    assert _frage(FalscherOllama(wirft=ConnectionError("Geheim-Dokument.pdf"))).fehler == "ollama_aus"
    assert _frage(FalscherOllama({"unerwartet": 1})).fehler == "ungueltig"


def test_fehlerantworten_enthalten_keinen_text_der_ausnahme():
    antwort = _frage(FalscherOllama(wirft=RuntimeError("Geheim-Name")))
    assert "Geheim" not in repr(antwort)


# --- Antwortspeicher --------------------------------------------------------------------------------------

def test_zweiter_lauf_ohne_aufruf_anderes_ergibt_neuen_aufruf(tmp_path):
    speicher = tmp_path / lm.ANTWORTEN_DATEI
    kw = {"speicher": speicher, "pdf_sha256": "abc"}
    c1 = FalscherOllama()
    assert not _frage(c1, **kw).aus_speicher and len(c1.aufrufe) == 1
    c2 = FalscherOllama()
    zweite = _frage(c2, **kw)
    assert zweite.aus_speicher and c2.aufrufe == [] and zweite.felder == GUT
    # anderes PDF, anderer Tag, andere Optionen, anderer Text: neuer Aufruf
    for aendere in ({"pdf_sha256": "def"}, {"tag": "numind/nuextract3:Q6_K"},
                    {"profil_daten": {**lm.profil("gemma4:12b-it-qat"), "num_ctx": 4096}}):
        c = FalscherOllama()
        _frage(c, **{**kw, **aendere})
        assert len(c.aufrufe) == 1, aendere
    c = FalscherOllama()
    lm.frage("Anderer Text", None, "gemma4:12b-it-qat", ordner_schluessel=SCHLUESSEL, client=c,
             profil_daten=lm.profil("gemma4:12b-it-qat"), **kw)
    assert len(c.aufrufe) == 1


def test_anderer_prompt_oder_anderes_bild_ergibt_neuen_aufruf(tmp_path, monkeypatch):
    speicher = tmp_path / lm.ANTWORTEN_DATEI
    png = tmp_path / "s.png"
    png.write_bytes(b"eins")
    kw = {"speicher": speicher, "pdf_sha256": "abc"}
    lm.frage("T", png, "gemma4:12b-it-qat", ordner_schluessel=SCHLUESSEL, client=FalscherOllama(),
             profil_daten=lm.profil("gemma4:12b-it-qat"), **kw)
    png.write_bytes(b"zwei")
    c = FalscherOllama()
    lm.frage("T", png, "gemma4:12b-it-qat", ordner_schluessel=SCHLUESSEL, client=c,
             profil_daten=lm.profil("gemma4:12b-it-qat"), **kw)
    assert len(c.aufrufe) == 1
    monkeypatch.setattr(lm, "auftrag", lambda s: "anderer Auftrag")
    c = FalscherOllama()
    lm.frage("T", png, "gemma4:12b-it-qat", ordner_schluessel=SCHLUESSEL, client=c,
             profil_daten=lm.profil("gemma4:12b-it-qat"), **kw)
    assert len(c.aufrufe) == 1


def test_speicher_ist_privat_haelt_nur_felder_und_fehler_werden_nicht_gespeichert(tmp_path):
    speicher = tmp_path / lm.ANTWORTEN_DATEI
    _frage(FalscherOllama(wirft=ConnectionError("x")), speicher=speicher, pdf_sha256="abc")
    assert not speicher.exists()
    lm.frage("Streng vertraulicher Dokumenttext", None, "gemma4:12b-it-qat", ordner_schluessel=SCHLUESSEL,
             client=FalscherOllama(), profil_daten=lm.profil("gemma4:12b-it-qat"), speicher=speicher,
             pdf_sha256="abc")
    assert stat.S_IMODE(speicher.stat().st_mode) == 0o600
    zeilen = speicher.read_text(encoding="utf-8").splitlines()
    assert len(zeilen) == 1 and "vertraulich" not in zeilen[0]
    assert set(json.loads(zeilen[0])["roh"]) == {"absender", "art", "datum", "ordner"}


def test_bildpfad_wird_danach_geloescht():
    with lm.bildpfad(b"png") as pfad:
        assert pfad.is_file() and stat.S_IMODE(pfad.stat().st_mode) == 0o600
    assert not pfad.exists()
    with lm.bildpfad(None) as nichts:
        assert nichts is None


# --- Vorlage, Varianten, Speicher mit rohen Feldern ------------------------------------------------------------

def test_nuextract_vorlage_hat_typen_und_wertelisten_aus_derselben_quelle_wie_das_schema():
    vorlage = json.loads(lm.nuextract_vorlage(SCHLUESSEL))
    schema = lm.schema(SCHLUESSEL)["properties"]
    assert vorlage["absender"] == "verbatim-string" and vorlage["datum"] == "date"
    assert vorlage["art"] == schema["art"]["enum"] and vorlage["ordner"] == schema["ordner"]["enum"]
    assert all(isinstance(w, str) and w for w in vorlage["art"] + vorlage["ordner"])     # keine leeren Zeichenketten
    client = FalscherOllama()
    lm.frage("T", None, "numind/nuextract3:Q6_K", ordner_schluessel=SCHLUESSEL, client=client,
             profil_daten=lm.profil("numind/nuextract3:Q6_K"))
    assert json.loads(client.aufrufe[0]["messages"][0]["content"]) == vorlage


def test_jedes_profil_hat_die_varianten_mit_und_ohne_format():
    for tag in ("gemma4:12b-it-qat", "numind/nuextract3:Q6_K", "qwen3-vl:8b-instruct"):
        assert set(lm.varianten(tag)) == {"mit_format", "ohne_format"}
        assert lm.profil(tag, variante="mit_format")["format"] is True
        assert lm.profil(tag, variante="ohne_format")["format"] is False
    assert lm.profil("numind/nuextract3:Q6_K", variante="ohne_format")["rollen"] == "nuextract"
    with pytest.raises(lm.ModellFehler):
        lm.profil("gemma4:12b-it-qat", variante="gibt-es-nicht")
    mit, ohne = FalscherOllama(), FalscherOllama()
    _frage(mit, profil_daten=lm.profil("gemma4:12b-it-qat", variante="mit_format"))
    _frage(ohne, profil_daten=lm.profil("gemma4:12b-it-qat", variante="ohne_format"))
    assert "format" in mit.aufrufe[0] and "format" not in ohne.aufrufe[0]


def test_modell_ohne_format_antwortet_in_prosa_mit_codeblock_und_wird_gleich_gelesen(tmp_path):
    inhalt = "Gern:\n```json\n" + json.dumps({**GUT, "datum": "15.03.2024", "art": "rechnung"}) + "\n```"
    antwort = _frage(FalscherOllama({"message": {"content": inhalt}, "done_reason": "stop"}),
                     profil_daten=lm.profil("gemma4:12b-it-qat", variante="ohne_format"))
    assert antwort.felder == GUT


def test_speicher_haelt_rohe_felder_die_heutige_auswertung_gilt(tmp_path, monkeypatch):
    speicher = tmp_path / lm.ANTWORTEN_DATEI
    roh = {**GUT, "datum": "15.03.2024", "art": "rechnung", "ordner": "99_Erfunden"}
    kw = {"speicher": speicher, "pdf_sha256": "abc"}
    erste = _frage(FalscherOllama({"message": {"content": json.dumps(roh)}, "done_reason": "stop"}), **kw)
    assert erste.felder["datum"] == "2024-03-15" and erste.geleert == {"nicht_in_liste": 1}
    gespeichert = json.loads(speicher.read_text(encoding="utf-8").splitlines()[0])
    assert gespeichert["roh"]["datum"] == "15.03.2024" and gespeichert["roh"]["art"] == "rechnung"
    assert set(gespeichert) == {"pdf", "hash", "tag", "roh", "done_reason", "prompt_eval_count"}
    # Die Auswertung aendert sich: der Speicher liefert die neue Lesung ohne neuen Aufruf.
    echt = lm.lese_antwort

    def streng(roh_, ordner):
        felder, geleert = echt(roh_, ordner)
        return ({**felder, "absender": felder["absender"].upper()}, geleert)
    monkeypatch.setattr(lm, "lese_antwort", streng)
    client = FalscherOllama()
    zweite = _frage(client, **kw)
    assert zweite.aus_speicher and client.aufrufe == [] and zweite.felder["absender"] == "TALBLICK ENERGIE"


def test_schluessel_folgt_der_vorlage_und_dem_auftrag_nicht_der_auswertung(tmp_path, monkeypatch):
    speicher = tmp_path / lm.ANTWORTEN_DATEI
    kw = {"speicher": speicher, "pdf_sha256": "abc"}
    nu = "numind/nuextract3:Q6_K"
    _frage(FalscherOllama(), nu, **kw)
    c = FalscherOllama()
    assert _frage(c, nu, **kw).aus_speicher
    monkeypatch.setattr(lm, "nuextract_vorlage", lambda s: '{"absender": "string"}')
    c = FalscherOllama()
    assert not _frage(c, nu, **kw).aus_speicher and len(c.aufrufe) == 1


def test_die_testsperre_weist_jeden_echten_ollama_client_ab():
    ollama = pytest.importorskip("ollama")
    # `pytest.fail` ist keine Exception: auch das «except Exception» in `lm.frage` laesst sie durch.
    assert not issubclass(pytest.fail.Exception, Exception)
    for aufruf in (ollama.Client(host=lm.HOST).ps, ollama.list,
                   lambda: ollama.chat(model="erfunden", messages=[{"role": "user", "content": "x"}])):
        with pytest.raises(pytest.fail.Exception, match="echtes Ollama-Modell"):
            aufruf()
