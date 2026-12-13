"""Testset aus echten Dokumenten (Plan 03-05u): nur erfundene Ereignisse und Dateien in tmp, kein Modell, kein Netz."""

from __future__ import annotations

import datetime
import hashlib
import itertools
import json
import stat
from collections import Counter

import ablage_ereignisse as ae
import ablage_sicherung as asi
import ablage_testset as ts

HEUTE = datetime.date(2026, 11, 29)
ORTE = ("99_Archiv", "01_Steuern", "98_Unklar")      # (Archiv, Steuer, Unklar)
GEHEIM = "Seeblick"                                  # erfundener Absender, darf nie in Ausgabe oder Ereignis stehen
VERS = "04_Versicherungen"
_nr = itertools.count()


def _e(ereignisart: str, /, **daten) -> dict:
    return {"id": f"e{next(_nr)}", "art": ereignisart, "ns": next(_nr), "daten": daten}


class Bau:
    """Erfundene Ereignisse eines Bestands, wie sie die echten Befehle schreiben."""

    def __init__(self) -> None:
        self.liste: list[dict] = []
        self.pfad: dict[str, str] = {}
        self.sha: dict[str, str] = {}

    def neu(self, d: str, pfad: str, felder: dict | None = None, name: str = "") -> str:
        self.pfad[d] = pfad
        self.sha[d] = hashlib.sha256(d.encode()).hexdigest()
        self.liste.append(_e("exemplar_neu", exemplar=d, sha256=self.sha[d], pfad=pfad, groesse=1))
        if felder is not None:
            self.liste.append(_e("felder", dokument=d, exemplar=d, sha256=self.sha[d], felder=felder,
                                 quelle="modell", name=name or pfad.rsplit("/", 1)[-1]))
        return d

    def _bestaetigung(self, d: str, feld: str, wert: str, wie: str, korrektur: bool, **mehr) -> None:
        self.liste.append(_e("bestaetigung", dokument=d, exemplar=d, feld=feld, wert=wert, wie=wie,
                             korrektur=korrektur, ereignis=None, **mehr))

    @staticmethod
    def _werte(pfad: str) -> dict[str, str]:
        return {"name": pfad.rsplit("/", 1)[-1], "themenordner": pfad.split("/", 1)[0] if "/" in pfad else "",
                "ort": pfad.rsplit("/", 1)[0] if "/" in pfad else ""}

    def uebernehmen(self, d: str, neu: str) -> None:
        """«übernehmen» in `pruefen-ui`: Bewegung mit Quelle pruefen-ui, Korrekturen, der Rest wie «✓ stimmt»."""
        alt, self.pfad[d] = self.pfad[d], neu
        self.liste.append(_e("exemplar_ort", exemplar=d, alt=alt, neu=neu, wie="pruefen", eindeutig=True,
                             quelle=ae.PRUEF_UI))
        a, n = self._werte(alt), self._werte(neu)
        for feld in n:
            self._bestaetigung(d, feld, n[feld], *(("nutzer", True) if a[feld] != n[feld] else ("etikett", False)))

    def stimmt(self, d: str) -> None:
        for feld, wert in self._werte(self.pfad[d]).items():
            self._bestaetigung(d, feld, wert, "etikett", False)

    def nachfrage_stimmt(self, d: str) -> None:
        """«✓ stimmt» auf einer Nachfrage-Karte: ausdrueckliche Bestaetigung der erfragten Ordner."""
        werte = self._werte(self.pfad[d])
        for feld in ("themenordner", "ort"):
            self._bestaetigung(d, feld, werte[feld], "nutzer", False, nachfrage=True)

    def bewege(self, d: str, neu: str) -> None:
        """Bewegung durch das Werkzeug (nicht der Nutzer)."""
        alt, self.pfad[d] = self.pfad[d], neu
        self.liste.append(_e("exemplar_ort", exemplar=d, alt=alt, neu=neu, wie="werkzeug", eindeutig=True))


def _felder(**mehr) -> dict:
    return {"absender": "Seeblick", "was_ist_es": "Police", "datum": "20240131", "gruppe": "korrespondenz",
            "titel": "", "person": "", "zeitraum": "", **mehr}


def _zeilen(b: Bau) -> dict[str, dict]:
    zeilen, _zahlen = ts.wahrheit_aus(b.liste, ORTE, HEUTE)
    return {z["dokument"]: z for z in zeilen}


# --- Task 1: Wahrheit ------------------------------------------------------------------------------------------------

def test_wahrheit_nur_mit_bestaetigung():
    b = Bau()
    b.neu("stimmt", f"{VERS}/Seeblick/Seeblick-Police-20240131.pdf", _felder())
    b.stimmt("stimmt")
    b.neu("korrigiert", f"{VERS}/Seeblick/Seeblick-Brief-20240131.pdf", _felder())
    b.uebernehmen("korrigiert", f"{VERS}/Seeblick/Seeblick-Police-20240131.pdf")
    b.neu("nie", f"{VERS}/Seeblick/Seeblick-Police-20240201.pdf", _felder())
    b.neu("nur_regel", f"{VERS}/Seeblick/Seeblick-Police-20240202.pdf", _felder())
    b._bestaetigung("nur_regel", "name", "Seeblick-Police-20240202.pdf", "regel", False)
    b.neu("nacharbeit", "98_Unklar/unsicher/Seeblick-Police-20240203.pdf", _felder())
    b.stimmt("nacharbeit")
    b.neu("archiv", "99_Archiv/x/Seeblick-Police-20240204.pdf", _felder())
    b.stimmt("archiv")
    b.neu("ueberholt", f"{VERS}/Seeblick/Seeblick-Police-20240205.pdf", _felder())
    b.stimmt("ueberholt")
    b.bewege("ueberholt", "05_Wohnen/Bergsee/Bergsee-Vertrag-20240205.pdf")     # Bestaetigung gilt nicht mehr
    zeilen = _zeilen(b)
    assert set(zeilen) == {"stimmt", "korrigiert"}
    assert zeilen["stimmt"]["quelle"] == "bestaetigt" and zeilen["korrigiert"]["quelle"] == "korrigiert"
    assert zeilen["stimmt"]["wahrheit"] == {"absender": "Seeblick", "art": "Police", "datum": "20240131",
                                            "themenordner": VERS, "absenderordner": "Seeblick"}
    assert zeilen["stimmt"]["version_sha256"] == b.sha["stimmt"]


def test_status_je_feld():
    b = Bau()
    b.neu("a", f"{VERS}/Seeblick/Seeblick-Brief-20240131.pdf", _felder())
    b.uebernehmen("a", f"{VERS}/Seeblick/Seeblick-Police-20240131.pdf")
    b.neu("s", f"{VERS}/Seeblick/Seeblick-Police-20240131-2.pdf", _felder())
    b.stimmt("s")
    zeilen = _zeilen(b)
    assert zeilen["a"]["status"] == {"absender": "bestaetigt", "art": "geaendert", "datum": "bestaetigt",
                                     "themenordner": "bestaetigt", "absenderordner": "bestaetigt"}
    assert set(zeilen["s"]["status"].values()) == {"bestaetigt"}


def test_ergaenzt_kein_entscheid():
    b = Bau()
    # Aus der Nacharbeit geholt: Themen- und Absenderordner waren leer und wurden nur gefuellt
    b.neu("e", "98_Unklar/unsicher/Seeblick-Police.pdf", _felder(datum=""))
    b.uebernehmen("e", f"{VERS}/Seeblick/Seeblick-Police-20240131.pdf")
    z = _zeilen(b)["e"]
    assert z["status"]["themenordner"] == z["status"]["absenderordner"] == z["status"]["datum"] == "ergaenzt"
    assert z["status"]["absender"] == "bestaetigt"
    b.nachfrage_stimmt("e")
    z = _zeilen(b)["e"]
    assert z["status"]["themenordner"] == z["status"]["absenderordner"] == "bestaetigt"
    assert z["status"]["datum"] == "ergaenzt"                 # danach fragt die Nachfrage-Karte nicht
    # Ein spaeter aktiv geaenderter, zuvor ergaenzter Wert ist ein Entscheid
    b.uebernehmen("e", "05_Wohnen/Seeblick/Seeblick-Police-20240131.pdf")
    assert _zeilen(b)["e"]["status"]["themenordner"] == "geaendert"


def test_nur_ergaenzt_ist_keine_wahrheit():
    b = Bau()
    b.neu("e", "98_Unklar/unsicher/scan.pdf", {})
    alt, b.pfad["e"] = b.pfad["e"], f"{VERS}/Seeblick/scan.pdf"
    b.liste.append(_e("exemplar_ort", exemplar="e", alt=alt, neu=b.pfad["e"], wie="pruefen", eindeutig=True,
                      quelle=ae.PRUEF_UI))
    for feld in ("themenordner", "ort"):
        b._bestaetigung("e", feld, Bau._werte(b.pfad["e"])[feld], "nutzer", True)
    zeilen, zahlen = ts.wahrheit_aus(b.liste, ORTE, HEUTE)
    assert zeilen == []
    assert ts.ergaenzte_ordner(b.liste, ORTE, HEUTE) == ["e"]


def test_jahresordner_ignoriert():
    b = Bau()
    b.neu("a", "98_Unklar/unsicher/Seeblick-Police-20240131.pdf", _felder())
    b.uebernehmen("a", f"{VERS}/Seeblick/2024/Seeblick-Police-20240131.pdf")
    z = _zeilen(b)["a"]
    assert "jahr" not in z["wahrheit"] and "jahr" not in z["status"]
    assert z["wahrheit"]["absenderordner"] == "Seeblick"
    assert "2024" not in json.dumps({k: v for k, v in z["wahrheit"].items() if k != "datum"})
    # Der spaetere Rueckbau der Jahresordner (ohne den Nutzer) nimmt Nutzer-Absenderordner nicht weg
    b.bewege("a", f"{VERS}/Seeblick/Seeblick-Police-20240131.pdf")
    z2 = _zeilen(b)["a"]
    assert z2["wahrheit"] == z["wahrheit"] and z2["status"] == z["status"]


def test_steuer_ganz_aus():
    b = Bau()
    b.neu("jetzt", "01_Steuern/2024/Seeblick-Police-20240131.pdf", _felder())
    b.stimmt("jetzt")
    b.neu("frueher", "01_Steuern/2024/Seeblick-Police-20240132.pdf", _felder())
    b.uebernehmen("frueher", f"{VERS}/Seeblick/Seeblick-Police-20240101.pdf")
    b.neu("markiert", f"{VERS}/Seeblick/Seeblick-Police-20240102.pdf", _felder())
    b.stimmt("markiert")
    b.liste.append(_e("markierung", dokument="markiert", art="steuerrelevant", aktiv=True, jahre=["2024"]))
    b.neu("bestaetigt_steuer", f"{VERS}/Seeblick/Seeblick-Police-20240103.pdf", _felder())
    b._bestaetigung("bestaetigt_steuer", "ort", "01_Steuern/2024", "nutzer", True)
    b.stimmt("bestaetigt_steuer")
    b.neu("frei", f"{VERS}/Seeblick/Seeblick-Police-20240104.pdf", _felder())
    b.stimmt("frei")
    zeilen, zahlen = ts.wahrheit_aus(b.liste, ORTE, HEUTE)
    # 03-05g N-2: die Markierung steuerrelevant nimmt nichts aus dem Testset, nur der Steuerordner.
    assert [z["dokument"] for z in zeilen] == ["markiert", "frei"]
    assert zahlen["ausgeschlossen_steuer"] == 3
    assert ts.steuer_dokumente(b.liste, "01_Steuern") == {"jetzt", "frueher", "bestaetigt_steuer"}


def test_markierung_bleibt_im_testset():
    """03-05g N-2: ein markiertes Dokument bleibt im Testset (Nutzer-Entscheid betrifft den Ordner `01_Steuern`)."""
    b = Bau()
    b.neu("lohn", f"{VERS}/Seeblick/Seeblick-Lohnausweis-2024-20250210.pdf", _felder())
    b.stimmt("lohn")
    b.liste.append(_e("markierung", dokument="lohn", art="steuerrelevant", aktiv=True, jahre=[2024],
                      grund="dokumentart"))
    assert ts.steuer_dokumente(b.liste, "01_Steuern") == set()
    zeilen, zahlen = ts.wahrheit_aus(b.liste, ORTE, HEUTE)
    assert [z["dokument"] for z in zeilen] == ["lohn"] and zahlen["ausgeschlossen_steuer"] == 0


# --- Task 1: Merkmale -----------------------------------------------------------------------------------------------

def test_sprache():
    de = "Sehr geehrte Damen und Herren, wir senden Ihnen die Police und danken fuer das Vertrauen mit der Bitte"
    fr = "Madame, Monsieur, nous vous envoyons la police et nous vous remercions pour la confiance dans les mois"
    it = "Gentili signori, vi inviamo la polizza e vi ringraziamo per la fiducia nella nostra societa che sono"
    en = "Dear Sir or Madam, we are sending you the policy and thank you for your trust in our company with the"
    assert [ts.sprache(t) for t in (de, fr, it, en)] == ["de", "fr", "it", "en"]
    assert ts.sprache("") == "unklar" and ts.sprache("Police 2024 CHF 120.00") == "unklar"
    assert ts.sprache(de + " " + fr) == "unklar"                        # Mischtext: kein Abstand 2:1


def _analyse(klasse: str, foto: bool = False, seiten: int = 1) -> dict:
    seite = {"bild": 1.0 if klasse in ("scan",) else 0.0, "sichtbar": klasse == "digital", "fremd": False,
             "bilder": 1 if klasse == "scan" else 0, "jpeg_bilder": 1 if foto else 0, "ein_bit": False}
    return {"verschluesselt": False, "signiert": False, "formular": False, "struktur": {},
            "seiten": [dict(seite) for _ in range(seiten)]}


def test_merkmale_unklar_statt_raten():
    b = Bau()
    b.neu("leer", "x.pdf")
    m = ts.merkmale_je_dokument(b.liste, ORTE, ["leer"], texte=lambda sha, d: None, analyse=lambda d: None)
    assert m["leer"] == {"erfassung": "unklar", "sprache": "unklar", "seiten": "unklar", "textschicht": "ohne",
                         "themenordner": "unklar", "absender": "unklar", "datumsart": "unklar"}


def test_merkmale_aus_ereignissen_und_text():
    b = Bau()
    b.neu("s", f"{VERS}/Seeblick/Seeblick-Police-20240131.pdf", _felder())
    b.liste.append(_e("messung", sha256=b.sha["s"], urteil="brauchbar"))
    b.neu("f", f"{VERS}/Seeblick/foto.jpg")
    b.neu("d", "05_Wohnen/Bergsee/Bergsee-Rechnung-20240131.pdf",
          _felder(absender="Bergsee", was_ist_es="Rechnung"))
    text = "Sehr geehrte Damen und Herren, wir senden Ihnen die Police und danken fuer das Vertrauen und die Treue\n" \
           "Musterdorf, den 31. Januar 2024"
    texte = {b.sha["s"]: [(text, ""), ("Seite zwei", "")]}
    analysen = {"s": _analyse("scan", seiten=2), "d": _analyse("digital", seiten=5)}
    m = ts.merkmale_je_dokument(b.liste, ORTE, ["s", "f", "d"], texte=lambda sha, d: texte.get(sha),
                                analyse=lambda d: analysen.get(d))
    assert m["s"] == {"erfassung": "scan", "sprache": "de", "seiten": "2-3", "textschicht": "mittel",
                      "themenordner": VERS, "absender": "Seeblick", "datumsart": "rang_3"}
    assert m["f"]["erfassung"] == "foto"
    assert m["d"]["erfassung"] == "digital" and m["d"]["seiten"] == "4+"
    assert m["d"]["datumsart"] == "abrechnung"


def test_datumsart_aus_ereignis():
    kandidat = {"wert": "20240131", "rang": 1, "ausgeschlossen": "", "gewaehlt": True}
    assert ts.datumsart([kandidat], "20240131") == "rang_1"
    assert ts.datumsart([{**kandidat, "rang": "frei", "gewaehlt": False}], "20240131") == "frei"
    assert ts.datumsart([{**kandidat, "rang": None, "ausgeschlossen": "faellig", "gewaehlt": False}], "") \
        == "nur_ausgeschlossen"
    assert ts.datumsart([], "") == "ohne"
    assert ts.datumsart(None, "") == "unklar"


# --- Task 1: Einfrieren ---------------------------------------------------------------------------------------------

def _bestand(n: int, themen: tuple[str, ...] = (VERS,), praefix: str = "d") -> Bau:
    b = Bau()
    for i in range(n):
        d = f"{praefix}{i:02d}"
        thema = themen[i % len(themen)]
        b.neu(d, f"{thema}/Seeblick/{praefix}/Seeblick-Police-202401{i % 28 + 1:02d}-{i}.pdf", _felder())
        b.stimmt(d)
    return b


def _merkmale(dokumente):
    return {d: {"erfassung": "scan", "sprache": "de", "seiten": "1", "textschicht": "sauber", "themenordner": VERS,
                "absender": "Seeblick", "datumsart": "rang_1"} for d in dokumente}


def _einfrieren(bereich, liste):
    f = ts.einfrieren(bereich, liste, ORTE, _merkmale, HEUTE)
    return f, liste + [e for e in ae.lies(bereich)[0] if e["art"] == "testset" and e not in liste]


def _zeilen_von(bereich, version: int) -> tuple[dict, dict[str, dict]]:
    roh = (bereich / "testset" / f"testset-v{version}.jsonl").read_text("ascii").splitlines()
    kopf = json.loads(roh[0])
    return kopf, {z["dokument"]: z for z in map(json.loads, roh[1:])}


def _bereich(tmp_path):
    bereich = tmp_path / "bereich" / ("a" * 16)
    bereich.mkdir(parents=True)
    return bereich


def test_einfrieren_teil_stabil(tmp_path, monkeypatch):
    bereich = _bereich(tmp_path)
    monkeypatch.setattr(ts.secrets, "token_hex", lambda n: "ab" * n)
    b = _bestand(40)
    f = ts.einfrieren(bereich, b.liste, ORTE, _merkmale, HEUTE)
    assert f.version == 1 and f.neu and f.zahlen["anzahl"] == 40
    assert f.zahlen["zurueck"] == 12 and f.zahlen["lern"] == 28
    datei = bereich / "testset" / "testset-v1.jsonl"
    assert stat.S_IMODE(datei.stat().st_mode) == 0o400
    kopf, v1 = _zeilen_von(bereich, 1)
    assert kopf["salz"] == "ab" * 16
    assert {z["teil"] for z in v1.values()} == {"lern", "zurueck"}
    assert all(z["schicht"] == f"{VERS} x scan" for z in v1.values())
    # Neue Dokumente: Salz und Teil der bekannten bleiben; der Teil der neuen haengt nicht von der Reihenfolge ab
    teile = []
    for ordnung in (1, -1):
        zweiter = _bereich(tmp_path / f"o{ordnung}")
        ts.einfrieren(zweiter, b.liste, ORTE, _merkmale, HEUTE)
        mehr = _bestand(6, praefix="neu")
        zusatz = mehr.liste[::1] if ordnung == 1 else [e for d in reversed(list(mehr.pfad)) for e in mehr.liste
                                                       if e["daten"].get("exemplar") == d
                                                       or e["daten"].get("dokument") == d]
        liste = b.liste + zusatz + [e for e in ae.lies(zweiter)[0] if e["art"] == "testset"]
        g = ts.einfrieren(zweiter, liste, ORTE, _merkmale, HEUTE)
        assert g.version == 2 and g.zahlen["neu"] == 6
        kopf2, v2 = _zeilen_von(zweiter, 2)
        _k1, erste = _zeilen_von(zweiter, 1)
        assert kopf2["salz"] == kopf["salz"]
        assert all(v2[d]["teil"] == erste[d]["teil"] for d in erste)
        teile.append({d: z["teil"] for d, z in v2.items()})
    assert teile[0] == teile[1]


def test_schicht_ab_drei_mindestens_eines_zurueck():
    for n in (3, 4, 5):
        teile = ts.teile_zuordnen("salz", {f"d{i}": "s" for i in range(n)}, {})
        assert "zurueck" in teile.values() and "lern" in teile.values()
    assert ts.teile_zuordnen("salz", {"a": "s", "b": "s"}, {}) == {"a": "lern", "b": "lern"}
    # bekannte Teile bleiben, auch wenn die Schicht dann keines zurueckhaelt: dann nimmt ein neues den Platz
    bekannt = {"a": "lern", "b": "lern"}
    teile = ts.teile_zuordnen("salz", {"a": "s", "b": "s", "c": "s"}, bekannt)
    assert teile == {"a": "lern", "b": "lern", "c": "zurueck"}


def test_neue_fassung_nur_bei_aenderung(tmp_path):
    bereich = _bereich(tmp_path)
    b = _bestand(5)
    ts.einfrieren(bereich, b.liste, ORTE, _merkmale, HEUTE)
    liste = b.liste + [e for e in ae.lies(bereich)[0] if e["art"] == "testset"]
    g = ts.einfrieren(bereich, liste, ORTE, _merkmale, HEUTE)
    assert not g.neu and g.version == 1
    assert sorted(p.name for p in (bereich / "testset").iterdir()) == ["testset-v1.jsonl"]
    # geaenderte Wahrheit und verlorene Bestaetigung
    b.liste = liste
    b.uebernehmen("d00", f"{VERS}/Seeblick/Seeblick-Vertrag-20240101-0.pdf")
    b.bewege("d01", "05_Wohnen/Bergsee/Bergsee-Brief-20240102.pdf")
    h = ts.einfrieren(bereich, b.liste, ORTE, _merkmale, HEUTE)
    assert h.neu and h.version == 2
    assert (h.zahlen["wahrheit_geaendert"], h.zahlen["entfallen"], h.zahlen["neu"]) == (1, 1, 0)
    assert (bereich / "testset" / "testset-v1.jsonl").is_file()


def test_ereignis_nur_zahlen(tmp_path):
    bereich = _bereich(tmp_path)
    b = _bestand(8)
    b.neu("tax", "01_Steuern/2024/Seeblick-Police-20240101.pdf", _felder())
    b.stimmt("tax")
    meldungen: list[str] = []
    f = ts.einfrieren(bereich, b.liste, ORTE, _merkmale, HEUTE)
    meldungen += ts.einfrier_zeilen(f)
    (e,) = [e for e in ae.lies(bereich)[0] if e["art"] == "testset"]
    assert set(e["daten"]) == {"version", "datei", "sha256", "anzahl", "lern", "zurueck", "neu", "wahrheit_geaendert",
                              "entfallen", "ausgeschlossen_steuer"}
    assert e["daten"]["datei"] == "testset-v1.jsonl" and e["daten"]["ausgeschlossen_steuer"] == 1
    # Die Pruefsumme ist Hex und kann zufaellig «2024» enthalten (CI #47): sie zaehlt nicht als Inhalt.
    text = json.dumps({k: v for k, v in e["daten"].items() if k != "sha256"}) + "\n".join(meldungen)
    for verboten in (GEHEIM, "Police", "2024", VERS, "Steuern", ".pdf/"):
        assert verboten not in text.replace("testset-v1.jsonl", ""), verboten
    assert all(__import__("re").fullmatch(r"Testset[ a-z]*: [a-z0-9_= ]+", z) for z in meldungen), meldungen


def test_lade_fassung_prueft_sha(tmp_path):
    bereich = _bereich(tmp_path)
    b = _bestand(4)
    ts.einfrieren(bereich, b.liste, ORTE, _merkmale, HEUTE)
    liste = ae.lies(bereich)[0]
    kopf, zeilen = ts.lade_fassung(bereich, liste)
    assert kopf["version"] == 1 and len(zeilen) == 4
    datei = bereich / "testset" / "testset-v1.jsonl"
    datei.chmod(0o600)
    datei.write_text(datei.read_text("ascii") + "\n", encoding="ascii")
    try:
        ts.lade_fassung(bereich, liste)
    except ts.Abbruch as exc:
        assert GEHEIM not in str(exc)
    else:
        raise AssertionError("veraenderte Fassung muss abbrechen")


def test_art_und_sicherung():
    assert "testset" in ae.ARTEN and "testset" in asi.BEREICH_TEILE
    assert "ablage_testset.py" not in ae.CODESTAND_DATEIEN


# --- Task 2: Auswahl ------------------------------------------------------------------------------------------------

def _m(**mehr) -> dict:
    return {"erfassung": "scan", "sprache": "de", "seiten": "1", "textschicht": "sauber", "themenordner": VERS,
            "absender": "Seeblick", "datumsart": "rang_1", **mehr}


SELTEN = {"erfassung": "foto", "sprache": "fr", "seiten": "4+", "textschicht": "ohne", "datumsart": "frei"}


def _kandidaten() -> dict[str, dict]:
    """60 Kandidaten in fuenf weiteren Themenordnern, je 8 Absender, mit je einer seltenen Auspraegung."""
    aus = {}
    for i in range(60):
        thema = f"0{5 + i % 5}_Thema{i % 5}"
        aus[f"k{i:02d}"] = _m(themenordner=thema, absender=f"Absender{i % 20}",
                              textschicht="mittel" if i % 3 else "schlecht")
    for i, (merkmal, wert) in enumerate(SELTEN.items()):
        aus[f"selten{i}"] = _m(themenordner="09_Thema4", absender=f"Selten{i}", **{merkmal: wert})
    return aus


def test_auswahl_deckt_seltene():
    wahrheit = [_m(absender=f"Firma{i % 4}") for i in range(38)]
    kandidaten = _kandidaten()
    v = ts.auswahl(kandidaten, wahrheit, "salz")
    assert ts.AUSWAHL_MIN <= len(v.vorschlag) <= ts.AUSWAHL_MAX and len(set(v.vorschlag)) == len(v.vorschlag)
    gewaehlt = [kandidaten[d] for d in v.vorschlag]
    for merkmal, wert in SELTEN.items():
        assert any(m[merkmal] == wert for m in gewaehlt), merkmal
    for thema in {m["themenordner"] for m in kandidaten.values()}:
        assert any(m["themenordner"] == thema for m in gewaehlt), thema
    assert max(Counter(m["absender"] for m in gewaehlt).values()) <= ts.AUSWAHL_JE_ABSENDER
    assert v.zahlen["luecken_nachher"] < v.zahlen["luecken_vorher"] and v.zahlen["zu_wenig"] == 0


def test_auswahl_reproduzierbar():
    wahrheit = [_m() for _ in range(38)]
    a = ts.auswahl(_kandidaten(), wahrheit, "salz").vorschlag
    umgekehrt = dict(reversed(list(_kandidaten().items())))
    assert ts.auswahl(umgekehrt, wahrheit, "salz").vorschlag == a
    assert ts.auswahl(_kandidaten(), wahrheit, "anderes").vorschlag != a


def test_auswahl_zu_wenig_kein_abbruch():
    kandidaten = {f"k{i}": _m(absender=f"A{i}") for i in range(7)}
    v = ts.auswahl(kandidaten, [_m()], "salz")
    assert sorted(v.vorschlag) == sorted(kandidaten) and v.zahlen["zu_wenig"] == 1


def test_auswahl_unklarer_absender_nicht_gedeckelt():
    kandidaten = {f"k{i}": _m(absender="unklar") for i in range(10)}
    assert len(ts.auswahl(kandidaten, [], "salz").vorschlag) == 10


def test_auswahl_zeilen_ohne_namen():
    v = ts.auswahl(_kandidaten(), [_m()], "salz")
    text = "\n".join(ts.auswahl_zeilen(v))
    for verboten in ("Absender1", "Seeblick", "Thema", "Selten", "k0"):
        assert verboten not in text, verboten
    assert "Auswahl erfassung: scan=" in text and "vorgeschlagen=" in text
    assert all(__import__("re").fullmatch(r"Auswahl[ A-Za-z]*: ([a-z0-9_+-]+=\d+ ?)+", z)
               for z in ts.auswahl_zeilen(v)), text
