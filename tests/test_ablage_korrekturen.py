"""Zaehlbefehl `korrekturen` (Planung 03-05n): nur erfundene Ereignisse, nur Zahlen am Bildschirm."""

from __future__ import annotations

import datetime
import itertools
from collections import Counter

import ablage_benennen as ab
import ablage_ereignisse as ae
import ablage_korrekturen as ak

HEUTE = datetime.date(2026, 11, 29)
_nr = itertools.count()


def _e(art: str, **daten) -> dict:
    return {"id": f"e{next(_nr)}", "art": art, "ns": next(_nr), "daten": daten}


def _dok(kennung: str, pfad: str, neu: str, felder: dict | None = None, ui: bool = True) -> list[dict]:
    liste = [_e("exemplar_neu", exemplar=kennung, sha256="0" * 64, pfad=pfad, groesse=1)]
    if felder is not None:
        liste.append(_e("felder", dokument=kennung, felder=felder))
    zusatz = {"quelle": ae.PRUEF_UI} if ui else {}
    liste.append(_e("exemplar_ort", exemplar=kennung, alt=pfad, neu=neu, wie="pruefen", eindeutig=True, **zusatz))
    return liste


def _faelle(liste: list[dict]) -> list[ak.Fall]:
    return ak.faelle(liste, "98_Unklar", "99_Archiv", "01_Steuern", HEUTE)


def test_zerlege_mit_hinweis_und_datum():
    assert ak.zerlege("Seeblick-Versicherungen-Praemienrechnung-2024-20240131.pdf", ["Seeblick-Versicherungen"]) \
        == ("Seeblick-Versicherungen", "Praemienrechnung-2024", "20240131")
    assert ak.zerlege("Talblick-Police-20230105-2.pdf", []) == ("Talblick", "Police", "20230105")
    assert ak.zerlege("Talblick-Rechnung-Januar-2024.pdf", ["talblick"]) == ("Talblick", "Rechnung", "Januar-2024")


def test_art_der_aenderung():
    assert ak.aenderung("absender", "Seeblick", "Seeblick") == "gleich"
    assert ak.aenderung("jahr", "", "2024") == "war_leer"
    assert ak.aenderung("art", "Police", "") == "geleert"
    assert ak.aenderung("absender", "SEEBLICK", "Seeblick") == "gross_klein"
    assert ak.aenderung("absender", "Bergsee-Zürich", "Bergsee-Zuerich") == "schreibweise"
    assert ak.aenderung("absender", "Seeblick-Versicherungen-AG", "Seeblick-Versicherungen") == "rechtsform"
    assert ak.aenderung("art", "Rechnung-Praemie", "Praemie-Rechnung") == "umgestellt"
    assert ak.aenderung("absender", "di.gi.tec", "Digitec") == "ocr"
    assert ak.aenderung("absender", "Seeb1ick-AG", "Seeblick") == "ocr"
    assert ak.aenderung("absender", "Tal-Mobi1iar", "Talmobiliar") == "ocr"
    assert ak.aenderung("absender", "Bergsee", "Talsee") == "anders"
    assert ak.aenderung("datum", "20240131", "2024") == "gekuerzt"
    assert ak.aenderung("datum", "2024", "20240131") == "praezisiert"
    assert ak.aenderung("art", "Praemienrechnung-2024-Hausrat", "Praemienrechnung") == "teilweise"
    assert ak.aenderung("art", "Police", "Praemienrechnung") == "anders"


def _bestand() -> list[dict]:
    """Drei Praemienrechnungen derselben erfundenen Versicherung in drei Schreibweisen, jedes Jahr anderer Titel."""
    f = {"absender": "Seeblick Versicherungen AG", "datum": "20230115", "gruppe": "rechnung"}
    return [
        *_dok("a1", "04_Versicherungen/Seeblick-Versicherungen-AG/Seeblick-Versicherungen-AG-Praemie-2023-20230115.pdf",
              "04_Versicherungen/Seeblick/2023/Seeblick-Praemienrechnung-20230115.pdf", f),
        *_dok("a2", "04_Versicherungen/SEEBLICK/SEEBLICK-Jahresrechnung-Hausrat-20240110.pdf",
              "04_Versicherungen/Seeblick/2024/Seeblick-Praemienrechnung-20240110.pdf",
              {**f, "datum": "20240110"}),
        *_dok("a3", "98_Unklar/unsicher/Seeblick-Versicherung-Rechnung-20250112.pdf",
              "04_Versicherungen/Seeblick/2025/Seeblick-Praemienrechnung-20250112.pdf",
              {**f, "datum": "20250112"}),
        # Einzelfall: anderer Absender, ganz anderer Titel, nur einmal
        *_dok("b1", "04_Versicherungen/Talblick/Talblick-Brief-20220301.pdf",
              "04_Versicherungen/Talblick/Talblick-Kuendigung-20220301.pdf", {"absender": "Talblick"}),
        # Bewegung ohne Pruefoberflaeche zaehlt nicht
        *_dok("c1", "04_Versicherungen/Bergsee/Bergsee-Police-20210101.pdf",
              "04_Versicherungen/Bergsee/Bergsee-Vertrag-20210101.pdf", {"absender": "Bergsee"}, ui=False),
    ]


def test_faelle_je_feld_und_regel():
    alle = {f.dokument: f for f in _faelle(_bestand())}
    assert set(alle) == {"a1", "a2", "a3", "b1"}
    a1, a2, a3, b1 = alle["a1"], alle["a2"], alle["a3"], alle["b1"]
    assert a1.aenderung["absender"] == "teilweise" and "jahr" not in a1.aenderung       # 03-05v: kein Feld jahr
    assert a2.aenderung["absender"] == "gross_klein" and a2.erklaert["absender"] == "normierung"
    assert a3.aus_nacharbeit and a3.aenderung["themenordner"] == "war_leer"
    assert a1.erklaert["art"] == "je_firma" and a2.erklaert["art"] == "je_firma"     # ein Titel je Firma und Art
    assert "jahr" not in a1.erklaert and not hasattr(a3, "jahr_von")
    assert a1.erklaert["absenderordner"] == "folgt_absender"
    assert a3.erklaert["themenordner"] == "einzeln"          # Unveraendertes der anderen bestaetigt nichts
    assert b1.erklaert == {"art": "einzeln", "name": "einzeln"}


def test_zeilen_nur_zahlen_und_feste_woerter():
    text = "\n".join(ak.zeilen(_faelle(_bestand())))
    for wort in ("Seeblick", "seeblick", "Talblick", "Praemie", "Kuendigung", "Hausrat", "2023", "04_Vers", "Unklar"):
        assert wort not in text
    assert "Korrekturen: dokumente=4 aus_nacharbeit=1" in text
    assert "Feld jahr" not in text and "jahr_aus_datum" not in text                    # 03-05v
    assert "Vereinheitlichung Absender: schreibweisen_vorher=4 ziele_nachher=2" in text
    assert "Vereinheitlichung Art je Firma: gruppen=2 mit_mehreren_titeln=1 titel_darin=3" in text
    assert "Jahr:" not in text
    assert "Regel gesamt:" in text and "dokumente_ganz_erklaerbar=2" in text


def test_ohne_korrekturen():
    assert ak.zeilen([]) == ["Korrekturen: keine aus pruefen-ui"]
    assert _faelle(_dok("x", "a/b/c.pdf", "a/b/d.pdf", {}, ui=False)) == []


def test_befehl_ueber_main(monkeypatch, capsys):
    gesehen = {}

    def falsch(wurzel, basis, umzug):
        gesehen["ja"] = True
        print("Korrekturen: keine aus pruefen-ui")
        return []

    monkeypatch.setattr(ak, "korrekturen", falsch)
    assert ab.main(["korrekturen", "/nirgends"]) == 0
    assert gesehen and "Korrekturen:" in capsys.readouterr().out


def test_datum_getrennt_und_selbst_machbar():
    liste = [
        # Datum gelesen (Feld gueltig), aber nicht im Namen: das Werkzeug haette es selbst einsetzen koennen
        *_dok("d1", "04_Versicherungen/Talblick/Talblick-Police.pdf",
              "04_Versicherungen/Talblick/Talblick-Police-20240131.pdf", {"absender": "Talblick", "datum": "20240131"}),
        # Datum gar nicht gelesen
        *_dok("d2", "04_Versicherungen/Talblick/Talblick-Brief.pdf",
              "04_Versicherungen/Talblick/Talblick-Brief-20230301.pdf", {"absender": "Talblick", "datum": "unknown"}),
        # Datum falsch gelesen
        *_dok("d3", "04_Versicherungen/Bergsee/Bergsee-Police-20200101.pdf",
              "04_Versicherungen/Bergsee/Bergsee-Police-20210101.pdf", {"absender": "Bergsee", "datum": "20200101"}),
    ]
    text = "\n".join(ak.zeilen(_faelle(liste)))
    assert "Datum: fehlte=2 davon_nicht_gelesen=1 davon_gelesen_nicht_im_namen=1 falsch=1" in text
    assert "datum_aus_feld=1" in text


# --- 03-05n Task 5: Selbstmessung `korrekturen --probe` ------------------------------------------------------------

V = "04_Versicherungen"
ORTE = ("99_Archiv", "01_Steuern", "98_Unklar")           # wie ab.sonderorte: (Archiv, Steuer, Unklar)
REGELN = [("seeblick", "*", V), ("talblick", "*", V)]


def _f(absender: str, art: str, datum: str) -> dict:
    return {"absender": absender, "was_ist_es": art, "titel": "", "gruppe": "korrespondenz", "datum": datum,
            "person": "", "zeitraum": ""}


def _probe_bestand() -> list[dict]:
    lang = "Seeblick Versicherungen AG"
    return [
        # a1: Absender, Art und Absenderordner aktiv geaendert (3 Felder), Jahresordner gesetzt (nur Bericht)
        *_dok("a1", f"{V}/Seeblick-Versicherungen-AG/Seeblick-Versicherungen-AG-Praemienrechnung-2023-20230115.pdf",
              f"{V}/Seeblick/2023/Seeblick-Praemienrechnung-20230115.pdf",
              _f(lang, "Prämienrechnung 2023", "20230115")),
        # a2: Absender (Gross/Klein), Art und Absenderordner geaendert (3 Felder)
        *_dok("a2", f"{V}/SEEBLICK/SEEBLICK-Jahresrechnung-20240110.pdf",
              f"{V}/Seeblick/Seeblick-Praemienrechnung-20240110.pdf", _f("SEEBLICK", "Jahresrechnung", "20240110")),
        # b1: nur die Art geaendert (1 Feld), einziges Dokument der Firma: lernt nur aus sich selbst
        # (wiederkehrende Art: beim Einzelstueck lernt die Tabelle keinen Titel)
        *_dok("b1", f"{V}/Talblick/Talblick-Abrechnung-20220301.pdf",
              f"{V}/Talblick/Talblick-Schlussabrechnung-20220301.pdf", _f("Talblick", "Abrechnung", "20220301")),
    ]


def _probe(liste: list[dict]) -> str:
    gelernt, _ = __import__("ablage_lernen").tabellen_aus_korrekturen(liste, ORTE)
    liste = liste + [_e(art, **daten) for art, daten in gelernt]
    return "\n".join(ak.probe_zeilen(liste, ORTE, [V], REGELN, HEUTE))


def test_probe_nur_geaenderte_felder():
    text = _probe(_probe_bestand())
    assert "Probe: felder_wie_nutzer=7 von=7 anteil=100 kreuzpruefung=6" in text
    assert "Probe absender: gleich=2 anders=0 kreuz_gleich=2" in text
    assert "Probe art: gleich=3 anders=0 kreuz_gleich=2" in text
    assert "Probe absenderordner: gleich=2 anders=0 kreuz_gleich=2" in text
    assert "Probe datum: gleich=0 anders=0 kreuz_gleich=0" in text           # unveraendert zaehlt nicht
    assert "Probe themenordner: gleich=0 anders=0 kreuz_gleich=0" in text


def test_probe_kreuzpruefung():
    """b1 lernt seinen Titel nur aus der eigenen Korrektur: in der Kreuzpruefung «nicht gleich»."""
    text = _probe(_probe_bestand())
    assert "kreuzpruefung=6" in text and "Probe art: gleich=3 anders=0 kreuz_gleich=2" in text


def test_einheitlich_zeile():
    text = _probe(_probe_bestand())
    assert "Einheitlich: firmen=2 mit_mehreren_schreibweisen=0 davon_nur_bestaetigt=0 davon_ordner_verschieden=0 " \
           "firma_art=2 mit_mehreren_titeln=0" in text
    # absichtlich getrennt: ein vom Nutzer bestaetigter Name in anderer Schreibweise, ohne gelernten Alias
    liste = _probe_bestand() + [
        *_dok("a3", f"{V}/scan.pdf", f"{V}/SEEBLICK-X/SEEBLICK-X-Praemienrechnung-20250110.pdf",
              _f("Seeblick", "Prämienrechnung", "20250110"))]
    liste.append(_e("bestaetigung", dokument="a3", feld="name", wert="SEEBLICK-X-Praemienrechnung-20250110.pdf",
                    wie="nutzer", korrektur=True, ereignis="x"))
    text = _probe(liste)
    assert "mit_mehreren_schreibweisen=1" in text


def test_textschicht_vorher_nachher():
    liste = _probe_bestand()
    for i, e in enumerate(x for x in liste if x["art"] == "exemplar_neu"):
        e["daten"]["sha256"] = f"{i + 1:064d}"
    sha = {e["daten"]["exemplar"]: e["daten"]["sha256"] for e in liste if e["art"] == "exemplar_neu"}
    liste += [_e("messung", sha256=sha["a1"], urteil="schlecht", seiten=1),
              _e("messung", sha256=sha["a1"], urteil="sauber", seiten=1),
              _e("messung", sha256=sha["a2"], urteil="brauchbar", seiten=1)]
    text = _probe(liste)
    assert "Textschicht: sauber=1 mittel=1 schlecht=0 ohne=1 | erste_messung sauber=0 mittel=1 schlecht=1" in text


def test_probe_zeilen_nur_zahlen():
    text = _probe(_probe_bestand())
    for wort in ("Seeblick", "seeblick", "Talblick", "Praemie", "Kuendigung", "Brief", "2023", V):
        assert wort not in text


def test_probe_ohne_modell_und_ohne_schreiben(tmp_path, monkeypatch, capsys):
    """Ueber den Befehl: kein Modellaufruf, kein Ereignis, keine Datei unter der Wurzel beruehrt; nur Zahlen."""
    import lokal_probe as lp
    from tests.test_ablage_durchlauf import Modell, ablage_mit, nur_zahlen
    from tests.test_ablage_pruefen_ui import auftrag, dateien, karte, pruefung, vorbereitet

    o = ablage_mit(tmp_path, monkeypatch)
    docs = vorbereitet(o, monkeypatch, capsys)
    p = pruefung(o)
    p.uebernehmen(auftrag(karte(p, docs["a"]), name="Seeblick-Police-20240102.pdf", absender="Seeblick"))
    vorher, ereignisse = dateien(o), len(ae.lies(o.bereich)[0])

    def nie(*_a, **_k):
        raise AssertionError("Modell gefragt")

    monkeypatch.setattr(lp, "frage", nie)
    capsys.readouterr()
    assert o.main("korrekturen", str(o.wurzel), "--probe") == 0
    aus = capsys.readouterr().out
    assert dateien(o) == vorher and len(ae.lies(o.bereich)[0]) == ereignisse
    assert "Probe: felder_wie_nutzer=" in aus and "Einheitlich: " in aus and "Textschicht: " in aus
    nur_zahlen(aus)
    assert Modell                                                             # Attrappe bleibt unbenutzt


# --- 03-05s: falsche Daten nach Ursache ------------------------------------------------------------------------------

URSACHE_TEXT = "\n".join(["Talhausen, 31. Januar 2024", "Rechnungsdatum 05.02.2024", "zahlbar bis 06.03.2024",
                          "Ihr Schreiben vom 10.01.2024"])


def _kandidaten(text: str, gestuetzt: dict | None = None) -> list[dict]:
    import lokal_datum as ld

    aus = []
    for k in ld.datum_kandidaten([text]):
        d = k.als_daten()
        d.update(leser="vision", gestuetzt_von=(gestuetzt or {}).get(k.wert, ["vision"]))
        aus.append(d)
    return aus


def _ursache_fall(kennung: str, alt_datum: str, neu_datum: str, text: str | None, mit_ereignis: bool = True,
                  weg: str = "regel", gestuetzt: dict | None = None) -> tuple[list[dict], dict]:
    sha = (kennung * 64)[:64]
    alt = f"04_Versicherungen/Talblick/Talblick-Police{'-' + alt_datum if alt_datum else ''}.pdf"
    neu = f"04_Versicherungen/Talblick/Talblick-Police-{neu_datum}.pdf"
    liste = [_e("exemplar_neu", exemplar=kennung, sha256=sha, pfad=alt, groesse=1),
             _e("felder", dokument=kennung, felder={"absender": "Talblick", "datum": alt_datum or "unknown"})]
    if mit_ereignis and text is not None:
        kandidaten = _kandidaten(text, gestuetzt)
        liste.append(_e("datumskandidaten", dokument=kennung, sha256=sha, kandidaten=kandidaten,
                        regel=next((k["wert"] for k in kandidaten if k["gewaehlt"]), ""), modell="",
                        zweiter_blick="", gewaehlt=alt_datum, weg=weg))
    liste.append(_e("exemplar_ort", exemplar=kennung, alt=alt, neu=neu, wie="pruefen", eindeutig=True,
                    quelle=ae.PRUEF_UI))
    return liste, ({sha: [(text, "")]} if text is not None else {})


def _ursachen(*faelle) -> tuple[str, Counter]:
    liste, texte = [], {}
    for f in faelle:
        liste += f[0]
        texte.update(f[1])
    alle = _faelle(liste)
    zahlen = ak.datum_ursachen(alle, liste, lambda sha, _dok: texte.get(sha))
    return ak.ursache_zeile(zahlen), zahlen


def test_ursache_falscher_kandidat():
    _z, zahlen = _ursachen(_ursache_fall("a", "20240205", "20240306", URSACHE_TEXT))     # «zahlbar bis»
    assert (zahlen["falscher_kandidat"], zahlen["davon_ausgeschlossen"]) == (1, 1)
    _z, zahlen = _ursachen(_ursache_fall("a", "20240205", "20240131", URSACHE_TEXT))     # Rang 4 statt 1
    assert (zahlen["falscher_kandidat"], zahlen["davon_tieferer_rang"]) == (1, 1)


def test_ursache_parsing():
    _z, zahlen = _ursachen(_ursache_fall("b", "20240131", "20240205", "Talhausen, 31. Januar 2024\nam 05.02.24"))
    assert zahlen["parsing"] == 1 and zahlen["falscher_kandidat"] == 0


def test_ursache_lesefehler():
    for text in ("Talhausen, 31. Januar 2024\nBrief vom 05.02.2O24", "Talhausen, 31. Januar 2024\nam 06.02.2024"):
        _z, zahlen = _ursachen(_ursache_fall("c", "20240131", "20240205", text))
        assert zahlen["lesefehler"] == 1, text


def test_ursache_fehlend():
    _z, zahlen = _ursachen(_ursache_fall("d", "20240131", "20240715", URSACHE_TEXT))
    assert zahlen["fehlend"] == 1


def test_ursache_unbekannt():
    _z, zahlen = _ursachen(_ursache_fall("e", "20240131", "20240715", None))
    assert zahlen["unbekannt"] == 1


def test_ursache_nachgerechnet():
    _z, zahlen = _ursachen(_ursache_fall("f", "20240205", "20240131", URSACHE_TEXT, mit_ereignis=False))
    assert (zahlen["nachgerechnet"], zahlen["weg_unbekannt"], zahlen["falscher_kandidat"]) == (1, 1, 1)


def test_einig_aber_falsch():
    _z, zahlen = _ursachen(_ursache_fall("g", "20240205", "20240131", URSACHE_TEXT,
                                         gestuetzt={"20240205": ["tesseract", "vision"]}))
    assert (zahlen["einig_aber_falsch"], zahlen["einigkeit_unbekannt"], zahlen["weg_regel"]) == (1, 0, 1)
    _z, zahlen = _ursachen(_ursache_fall("g", "20240205", "20240131", URSACHE_TEXT))
    assert (zahlen["einig_aber_falsch"], zahlen["einigkeit_unbekannt"]) == (0, 1)


def test_ursache_summe():
    faelle = [_ursache_fall("a", "20240205", "20240306", URSACHE_TEXT),
              _ursache_fall("b", "20240131", "20240205", "Talhausen, 31. Januar 2024\nam 05.02.24"),
              _ursache_fall("c", "20240131", "20240205", "Talhausen, 31. Januar 2024\nam 06.02.2024"),
              _ursache_fall("d", "", "20240715", URSACHE_TEXT),                      # fehlte
              _ursache_fall("e", "20240131", "20240715", None)]
    _z, zahlen = _ursachen(*faelle)
    liste = [e for f in faelle for e in f[0]]
    alle = _faelle(liste)
    geaendert = sum(f.aenderung["datum"] != "gleich" for f in alle)
    assert geaendert == 5
    assert sum(zahlen[u] for u in ak.URSACHEN) == geaendert
    assert sum(zahlen[w] for w in ("weg_regel", "weg_modell", "weg_zweiter_blick", "weg_unbekannt")) == 4  # falsch


def test_ursache_nur_zahlen():
    zeile, _zahlen = _ursachen(_ursache_fall("a", "20240205", "20240306", URSACHE_TEXT),
                               _ursache_fall("b", "20240131", "20240205", "Talhausen, 31. Januar 2024\nam 05.02.24"))
    assert zeile.startswith("Datum Ursache: falscher_kandidat=1 (davon_ausgeschlossen=1 davon_tieferer_rang=0 "
                            "davon_frei=0 davon_widerspruch=0) parsing=1 lesefehler=0 fehlend=0 unbekannt=0 ")
    import re
    assert re.fullmatch(r"Datum Ursache: [a-z_]+=\d+ \((?:[a-z_]+=\d+ ?)+\)(?: [a-z_]+=\d+)+", zeile), zeile
    for verboten in ("2024", "Talhausen", "Rechnungsdatum", "Talblick", "05.02"):
        assert verboten not in zeile


def test_ursache_zeile_im_befehl_bestehende_unveraendert():
    """Die bestehenden Zeilen bleiben; `Datum Ursache:` folgt direkt auf `Datum:`."""
    liste, texte = _ursache_fall("a", "20240205", "20240306", URSACHE_TEXT)
    alle = _faelle(liste)
    vorher = ak.zeilen(alle)
    mit = ak.zeilen_mit_ursache(alle, liste, lambda sha, _dok: texte.get(sha))
    i = next(n for n, z in enumerate(vorher) if z.startswith("Datum: "))
    assert mit[:i + 1] == vorher[:i + 1] and mit[i + 2:] == vorher[i + 1:]
    assert mit[i + 1].startswith("Datum Ursache: ")


# --- 03-05p: Ausschluesse nach Grund -------------------------------------------------------------------------------

def test_ausschluss_nach_grund():
    """`davon_ausgeschlossen` aufgeschluesselt nach dem Grund des Ausschlusses (nur Zahlen, eigene Zeile)."""
    _z, zahlen = _ursachen(_ursache_fall("a", "20240205", "20240306", URSACHE_TEXT),          # «zahlbar bis»
                           _ursache_fall("b", "20240205", "20240110", URSACHE_TEXT))          # «Ihr Schreiben»
    assert zahlen["davon_ausgeschlossen"] == 2
    assert (zahlen["ausschluss_faellig"], zahlen["ausschluss_ihr_schreiben"]) == (1, 1)
    zeile = ak.ausschluss_zeile(zahlen)
    assert zeile.startswith("Datum Ausschluss: faellig=1 ihr_schreiben=1 geburt=0 tod=0 gueltig=0 periode=0 "
                            "spanne=0 kopf=0 ")
    import re
    assert re.fullmatch(r"Datum Ausschluss: (?:[a-z_]+=\d+ ?)+", zeile), zeile
    assert sum(zahlen[f"ausschluss_{g}"] for g in ak.AUSSCHLUSS) == zahlen["davon_ausgeschlossen"]


def test_ausschluss_regel_jetzt_wie_nutzer():
    """Nachgerechnet mit der heutigen Regel: wie viele von Nutzer-Daten die Regel jetzt selbst waehlt."""
    _z, zahlen = _ursachen(_ursache_fall("f", "20240131", "20240205", URSACHE_TEXT, mit_ereignis=False),  # Regel
                           _ursache_fall("a", "20240205", "20240306", URSACHE_TEXT, mit_ereignis=False))  # faellig
    assert (zahlen["regel_jetzt_wie_nutzer"], zahlen["regel_jetzt_anders"]) == (1, 1)
    assert "regel_jetzt_wie_nutzer=1 regel_jetzt_anders=1" in ak.ausschluss_zeile(zahlen)


def test_ausschluss_zeile_im_befehl_nach_ursache():
    """Die neue Zeile folgt auf `Datum Ursache:`; alle anderen Zeilen bleiben wie `zeilen_mit_ursache`."""
    liste, texte = _ursache_fall("a", "20240205", "20240306", URSACHE_TEXT)
    alle = _faelle(liste)
    mit = ak.zeilen_mit_ursache(alle, liste, lambda sha, _dok: texte.get(sha))
    neu = ak.zeilen_datum(alle, liste, lambda sha, _dok: texte.get(sha))
    i = next(n for n, z in enumerate(mit) if z.startswith("Datum Ursache: "))
    assert neu[:i + 1] == mit[:i + 1] and neu[i + 2:] == mit[i + 1:]
    assert neu[i + 1].startswith("Datum Ausschluss: faellig=1 ")


# --- 03-05p Task 4: Selbstmessung mit Jahr und Datum ---------------------------------------------------------------

def test_probe_datum_nach_regel():
    """Ein Datum, das im Namen fehlte, aber im gespeicherten Text steht, faellt in der Probe auf «wie der Nutzer»."""
    liste = _dok("d1", f"{V}/Talblick/Talblick-Brief.pdf", f"{V}/Talblick/Talblick-Brief-20240131.pdf",
                 _f("Talblick", "Brief", "unknown"))
    texte = {"0" * 64: [("Talblick AG\nWeg 1, 9999 Talhausen\nTalhausen, 31. Januar 2024", "")]}
    mit = "\n".join(ak.probe_zeilen(liste, ORTE, [V], REGELN, HEUTE, texte=lambda sha, _d: texte.get(sha)))
    assert "Probe datum: gleich=1 anders=0" in mit
    ohne = "\n".join(ak.probe_zeilen(liste, ORTE, [V], REGELN, HEUTE))
    assert "Probe datum: gleich=0 anders=1" in ohne


# --- 03-05v Task 4: Selbstmessung ohne `jahr` -------------------------------------------------------------------------
#
# Entfernt: `test_jahresordner_je_firmengroesse`, `test_probe_jahr_nur_bericht`, `test_probe_mit_jahr` (die Zeilen
# `Jahresordner …`, `Probe jahr_bericht:`, `Probe jahr:`, `Probe mit_jahr:` entfallen, V-8); ersetzt durch
# `test_keine_jahrzeilen`.

def test_jahresordner_keine_korrektur():
    """Der Nutzer legt ein Dokument nur in einen Jahresordner: keine Feldaenderung, kein Fall (keine Korrektur)."""
    liste = _dok("j1", f"{V}/Seeblick/Seeblick-Police-20240131.pdf", f"{V}/Seeblick/2024/Seeblick-Police-20240131.pdf",
                 _f("Seeblick", "Police", "20240131"))
    assert _faelle(liste) == []
    assert "jahr" not in ak.FELDER and ak.JE_ART_FELDER == ("art", "datum")
    assert "jahr_aus_datum" not in ak.ERKLAERT


def test_jahr_direkt_kein_absenderordner():
    """Ein Jahresordner direkt im Themenordner ist nie ein Absenderordner (03-05v V-8)."""
    teile = ak.ort_teile(f"{V}/2024/x.pdf", "98_Unklar", "99_Archiv", "01_Steuern")
    assert teile["themenordner"] == V and teile["absenderordner"] == ""
    assert ak.ort_teile(f"{V}/Seeblick/2024/x.pdf", "98_Unklar", "99_Archiv", "01_Steuern")["jahr"] == "2024"
    liste = _dok("j2", f"{V}/Seeblick-Police-20240131.pdf", f"{V}/2024/Seeblick-Police-20240131.pdf",
                 _f("Seeblick", "Police", "20240131"))
    assert _faelle(liste) == []                                   # `absenderordner` bleibt leer: nichts geaendert


def test_keine_jahrzeilen():
    liste = _bestand()
    text = "\n".join(ak.zeilen(_faelle(liste)) + ak.probe_zeilen(liste, ORTE, [V], REGELN, HEUTE))
    for verboten in ("Jahr:", "Jahresordner", "Probe jahr", "Probe mit_jahr", "jahr_fehlte_trotz_datum",
                     "Feld jahr", "Regel jahr", "jahr_aus_datum"):
        assert verboten not in text, verboten
    for name in ("jahresordner_zaehlung", "jahresordner_zeilen", "jahr_ab_aus_korrekturen", "GROESSEN",
                 "_jahr_aus_datum"):
        assert not hasattr(ak, name), name
    assert "Regel gesamt: feldaenderungen=10 erklaerbar=8 dokumente_ganz_erklaerbar=2" in text


def test_probe_unveraendert():
    """`Probe:` rechnet auf dem bestehenden erfundenen Satz genau wie vor 03-05v (das Jahr zaehlte dort nie)."""
    zeilen = _probe(_probe_bestand()).splitlines()
    assert zeilen[:6] == [
        "Probe: felder_wie_nutzer=7 von=7 anteil=100 kreuzpruefung=6",
        "Probe absender: gleich=2 anders=0 kreuz_gleich=2",
        "Probe art: gleich=3 anders=0 kreuz_gleich=2",
        "Probe datum: gleich=0 anders=0 kreuz_gleich=0",
        "Probe themenordner: gleich=0 anders=0 kreuz_gleich=0",
        "Probe absenderordner: gleich=2 anders=0 kreuz_gleich=2"]
    assert zeilen[6].startswith("Einheitlich: ")


# --- 03-05m Diagnose Referenzlauf 3: Messung `Einheitlich:` ohne Ort, Klasse aus Nutzer-Titel ------------------------

def _nutzer(kennung: str, name: str) -> dict:
    return _e("bestaetigung", dokument=kennung, feld="name", wert=name, wie="nutzer", korrektur=True, ereignis="x")


def _einheitlich(liste: list[dict]) -> str:
    (zeile,) = [z for z in _probe(liste).splitlines() if z.startswith("Einheitlich:")]
    return zeile


def test_einheitlich_zeile_mit_davon():
    zeile = _einheitlich(_probe_bestand())
    assert zeile == ("Einheitlich: firmen=2 mit_mehreren_schreibweisen=0 davon_nur_bestaetigt=0 "
                     "davon_ordner_verschieden=0 firma_art=2 mit_mehreren_titeln=0 davon_titel_nur_bestaetigt=0")


def test_einheitlich_gleicher_name_anderer_ordner():
    """Derselbe Nutzer-Name in zwei Absenderordnern ist eine Schreibweise und ein Titel (vorher: der Ordner war
    Zerlege-Hinweis und ergab zwei Formen und zwei Titel)."""
    lang = "Seeblick Versicherungen AG"
    n1, n2 = ("Seeblick-Versicherungen-Praemienrechnung-20230115.pdf",
              "Seeblick-Versicherungen-Praemienrechnung-20240110.pdf")
    liste = [*_dok("a1", f"{V}/x/scan1.pdf", f"{V}/Seeblick/{n1}", _f(lang, "Prämienrechnung", "20230115")),
             *_dok("a2", f"{V}/x/scan2.pdf", f"{V}/Seeblick-Versicherungen/{n2}",
                   _f(lang, "Prämienrechnung", "20240110")),
             _nutzer("a1", n1), _nutzer("a2", n2)]
    zeile = _einheitlich(liste)
    assert " mit_mehreren_schreibweisen=0 " in zeile and " mit_mehreren_titeln=0 " in zeile, zeile


def test_einheitlich_nutzer_varianten_nur_bestaetigt():
    """Zwei bestaetigte Namen derselben Firma in zwei Formen und zwei Titeln: des Nutzers eigene Varianten."""
    lang = "Seeblick Versicherungen AG"
    n1, n2 = "Seeblick-Praemienrechnung-20230115.pdf", "SEEBLICK-X-Rechnung-20240110.pdf"
    liste = [*_dok("a1", f"{V}/x/scan1.pdf", f"{V}/Seeblick/{n1}", _f(lang, "Prämienrechnung", "20230115")),
             *_dok("a2", f"{V}/x/scan2.pdf", f"{V}/SEEBLICK-X/{n2}", _f("SEEBLICK", "Rechnung", "20240110")),
             _nutzer("a1", n1), _nutzer("a2", n2)]
    zeile = _einheitlich(liste)
    assert ("mit_mehreren_schreibweisen=1 davon_nur_bestaetigt=1 davon_ordner_verschieden=1 " in zeile
            and "mit_mehreren_titeln=1 davon_titel_nur_bestaetigt=1" in zeile), zeile


def test_einheitlich_werkzeug_und_nutzer_nicht_nur_bestaetigt():
    """Ein Werkzeug-Name in kanonischer Form und ein bestaetigter in anderer: nicht `nur_bestaetigt`."""
    liste = _probe_bestand() + [
        *_dok("a3", f"{V}/scan.pdf", f"{V}/SEEBLICK-X/SEEBLICK-X-Praemienrechnung-20250110.pdf",
              _f("Seeblick", "Prämienrechnung", "20250110")),
        _nutzer("a3", "SEEBLICK-X-Praemienrechnung-20250110.pdf")]
    zeile = _einheitlich(liste)
    assert "mit_mehreren_schreibweisen=1 davon_nur_bestaetigt=0 davon_ordner_verschieden=1 " in zeile, zeile


def test_einheitlich_klasse_aus_nutzer_titel():
    """Liest das Modell eine Police als Rechnung, zaehlt des Nutzers «Police» nicht als zweiter Rechnungstitel."""
    lang = "Seeblick Versicherungen AG"
    n1, n2 = "Seeblick-Praemienrechnung-20230115.pdf", "Seeblick-Police-20240110.pdf"
    liste = [*_dok("a1", f"{V}/x/scan1.pdf", f"{V}/Seeblick/{n1}", _f(lang, "Rechnung", "20230115")),
             *_dok("a2", f"{V}/x/scan2.pdf", f"{V}/Seeblick/{n2}", _f(lang, "Rechnung", "20240110")),
             _nutzer("a1", n1), _nutzer("a2", n2)]
    zeile = _einheitlich(liste)
    assert " mit_mehreren_titeln=0 " in zeile, zeile


def test_einheitlich_misst_echten_werkzeug_namen():
    """Ein Werkzeug-Name, der von der kanonischen Form abweicht (z. B. nie neu zusammengesetzt), zaehlt mit."""
    liste = _probe_bestand() + [
        *_dok("a3", f"{V}/scan.pdf", f"{V}/Seeblick/SEEBLICK-Praemienrechnung-20250110.pdf",
              _f("Seeblick", "Prämienrechnung", "20250110"), ui=False)]
    zeile = _einheitlich(liste)
    assert "mit_mehreren_schreibweisen=1 davon_nur_bestaetigt=0 davon_ordner_verschieden=0 " in zeile, zeile
