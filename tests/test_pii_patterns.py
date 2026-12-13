"""
Grenzfaelle der Datenschutz-Schwaerzung vor dem Cloud-Aufruf.

Ergaenzt test_privacy_gate.py (Ende-zu-Ende mit Standard-Schreibweisen) um die
Schreibvarianten, die in echten PDFs vorkommen: Leerzeichen und Bindestriche in
AHV-Nummern, kompakte oder kleingeschriebene IBANs, 0041-Vorwahlen,
typografische Apostrophe in Betraegen, Blocklist-Namen mit Zeilenumbruch.
Ausserdem: Die lokale Engine (ollama) ruft die Cloud nie auf.

Alle Werte sind synthetisch: offizielle Beispiel-IBANs, AHV-Nummern aus
Nullen bzw. der Beispielnummer 756.1234.5678.97, erfundene Namen.
Keine API-Calls, kein ANTHROPIC_API_KEY, kein Ollama erforderlich.
"""
import pytest

import dok_namer
from tests.test_privacy_gate import RecordingClient, _process, _write_pdf


# --- Schreibvarianten je Kategorie: Platzhalter rein, Rohwert raus ---

VARIANTEN = [
    # AHV
    ("AHV-Nr. 756.0000.0000.00", "[AHV]", "0000"),  # gitleaks:allow
    ("AHV-Nr. 756 0000 0000 00", "[AHV]", "0000"),  # gitleaks:allow
    ("AHV-Nr. 756-0000-0000-00", "[AHV]", "0000"),  # gitleaks:allow
    ("AHV-Nr. 756.1234 5678.97", "[AHV]", "5678"),  # gitleaks:allow
    ("AHV-Nr. 756 . 1234. 5678 . 97", "[AHV]", "5678"),  # OCR-Leerzeichen, gitleaks:allow
    ("AHV-Nr. 7560000000000", "[AHV]", "7560000000000"),  # gitleaks:allow
    # IBAN (offizielle Beispiel-IBANs)
    ("Konto CH93 0076 2011 6238 5295 7", "[IBAN]", "5295"),  # gitleaks:allow
    ("Konto CH9300762011623852957", "[IBAN]", "62011623852957"),  # gitleaks:allow
    ("Konto ch93 0076 2011 6238 5295 7", "[IBAN]", "6238"),  # gitleaks:allow
    ("Konto CH93  0076  2011  6238  5295  7", "[IBAN]", "6238"),  # gitleaks:allow
    ("Konto DE89 3704 0044 0532 0130 00", "[IBAN]", "0532"),  # gitleaks:allow
    ("Konto DE89370400440532013000", "[IBAN]", "0532013000"),  # gitleaks:allow
    # Telefon
    ("Tel. 079 000 00 00", "[TELEFON]", "000 00 00"),
    ("Tel. 079/000 00 00", "[TELEFON]", "000 00 00"),
    ("Tel. +41 79 000 00 00", "[TELEFON]", "000 00 00"),
    ("Tel. 0041 79 000 00 00", "[TELEFON]", "000 00 00"),
    ("Tel. +41 (0)79 000 00 00", "[TELEFON]", "000 00 00"),
    ("Tel. 044 000 00 00", "[TELEFON]", "000 00 00"),
    # E-Mail
    ("Mail: Kasimira.Testfrau@Example.CH", "[EMAIL]", "Testfrau"),
    # Betraege
    ("Total CHF 1'234.50", "[BETRAG]", "234.50"),
    ("Total CHF 1’234.50", "[BETRAG]", "234.50"),
    ("Total Fr. 1'234.50", "[BETRAG]", "234.50"),
    ("Total 1'234.50 Fr.", "[BETRAG]", "234.50"),
    ("Total EUR 99.90", "[BETRAG]", "99.90"),
    # Adressen
    ("Beispielstrasse 12, 8000 Zuerich", "[ADRESSE]", "Beispielstrasse"),
    ("Beispielstr. 12, 8000 Zuerich", "[ADRESSE]", "Beispielstr"),
    ("Beispiel-Strasse 12, 8000 Zuerich", "[ADRESSE]", "Beispiel-Strasse"),
    ("Testweg 3a, CH-8000 Zuerich", "[ADRESSE]", "Testweg"),
    ("Beispielstrasse 12\n8000 Zürich", "[ADRESSE]", "Beispielstrasse"),
    # Namen mit Anrede oder Titel
    ("Sehr geehrte Frau Kasimira Testfrau", "[NAME]", "Testfrau"),
    ("Herrn Bruno Testmann-Muster", "[NAME]", "Testmann"),
    ("Behandelnd: Prof. Dr. Erfunda Testarzt", "[BEHANDLER]", "Testarzt"),
]


@pytest.mark.parametrize("text,label,leak", VARIANTEN)
def test_schreibvariante_wird_geschwaerzt(text, label, leak):
    redacted, counts = dok_namer.redact(text)
    assert label in redacted, f"{label} fehlt in: {redacted!r}"
    assert leak not in redacted, f"Rohwert {leak!r} bleibt stehen: {redacted!r}"
    assert counts.get(label, 0) >= 1


def test_ch_iban_verliert_auch_die_letzte_ziffer():
    # CH-IBANs haben 21 Zeichen; in Vierergruppen steht die letzte Ziffer allein.
    redacted, _ = dok_namer.redact("Konto CH93 0076 2011 6238 5295 7 bitte")  # gitleaks:allow
    assert redacted == "Konto [IBAN] bitte"


def test_iban_frisst_keine_folgezeile():
    redacted, _ = dok_namer.redact("CH93 0076 2011 6238 5295 7\nZuerich, 15. November 2025")  # gitleaks:allow
    assert redacted == "[IBAN]\nZuerich, 15. November 2025"


def test_empfaengerblock_in_grossbuchstaben():
    text = "HERR BRUNO TESTMANN\nBEISPIELSTRASSE 12\n8000 ZUERICH"
    redacted, _ = dok_namer.redact(text)
    assert "TESTMANN" not in redacted
    assert "BEISPIELSTRASSE" not in redacted


# --- Keine Ueberschwaerzung: was die Extraktion braucht, bleibt stehen ---

@pytest.mark.parametrize("text", [
    "Zuerich, 15. November 2025",
    "Rechnung vom 15.11.2025, faellig am 2025-12-15",
    "EKZ Elektrizitaetswerke des Kantons Zuerich",
    "Steueramt Zuerich\nSteuerrechnung 2025",
    "Kundennummer 123456, Seite 1 von 2",
    "MWST-Nr. CHE-123.456.789",
])
def test_absender_datum_und_referenzen_bleiben_erhalten(text):
    redacted, counts = dok_namer.redact(text)
    assert redacted == text
    assert counts == {}


# --- Letzte Sperre der Hybrid-Engine: verify_with_regex ---

@pytest.mark.parametrize("text", [
    "AHV 756.0000.0000.00",  # gitleaks:allow
    "AHV 756 0000 0000 00",  # gitleaks:allow
    "AHV 756-0000-0000-00",  # gitleaks:allow
    "AHV 7560000000000",  # gitleaks:allow
    "Mobile 079 000 00 00",
    "Mobile +41 79 000 00 00",
    "Mobile 0041 79 000 00 00",
])
def test_verify_with_regex_erkennt_varianten(text):
    assert dok_namer.verify_with_regex(text), f"nicht erkannt: {text!r}"


def test_verify_with_regex_ignoriert_datum_und_kundennummer():
    assert dok_namer.verify_with_regex("Rechnung vom 15.11.2025, Kunde 7561, PLZ 8000") == []


# --- Blocklist (redact-names.txt) ---

@pytest.mark.parametrize("text", [
    "Vertragspartnerin: Kasimira Testfrau",
    "Vertragspartnerin: KASIMIRA TESTFRAU",
    "Vertragspartnerin: kasimira testfrau",
    "Vertragspartnerin: Kasimira  Testfrau",   # doppeltes Leerzeichen aus dem PDF-Text
    "Vertragspartnerin: Kasimira\nTestfrau",   # Zeilenumbruch zwischen Vor- und Nachname
])
def test_blocklist_name_in_allen_schreibweisen(text):
    redacted, counts = dok_namer.redact(text, blocklist=("Kasimira Testfrau",))
    assert "kasimira" not in redacted.lower()
    assert "testfrau" not in redacted.lower()
    assert counts.get("[NAME]") == 1


def test_leerer_blocklist_eintrag_zerlegt_den_text_nicht():
    redacted, counts = dok_namer.redact("Swisscom Rechnung", blocklist=("", "   "))
    assert redacted == "Swisscom Rechnung"
    assert counts == {}


def test_load_blocklist_liest_datei_ohne_kommentare(tmp_path, monkeypatch):
    (tmp_path / "redact-names.txt").write_text(
        "# Kommentar\n\nKasimira Testfrau\n  Bruno Testmann  \n# Max Ignoriert\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(dok_namer, "PROJECT_DIR", tmp_path)
    assert dok_namer.load_blocklist() == ("Kasimira Testfrau", "Bruno Testmann")


def test_load_blocklist_ohne_datei_ist_leer(tmp_path, monkeypatch):
    monkeypatch.setattr(dok_namer, "PROJECT_DIR", tmp_path)
    assert dok_namer.load_blocklist() == ()


# --- Ende-zu-Ende: Varianten erreichen die Cloud nie ---

VARIANTEN_BRIEF = [
    "Swisscom (Schweiz) AG",
    "Kasimira  Testfrau",
    "Testweg 3a, CH-8000 Zuerich",
    "Zuerich, 1. Oktober 2025",
    "Rechnung Oktober 2025",
    "AHV: 756 0000 0000 00",  # gitleaks:allow
    "IBAN: CH9300762011623852957",  # gitleaks:allow
    "Rueckruf: 0041 79 000 00 00",
    "Total: Fr. 1'234.50",
]
VARIANTEN_ROHWERTE = ["Testfrau", "Kasimira", "Testweg", "0000 0000", "62011623852957", "79 000", "234.50"]


class SwisscomClient(RecordingClient):
    """Wie RecordingClient, aber mit einer zum Brief passenden Antwort, damit die
    Plausibilitaetspruefung (Absender und Datum im Text) besteht."""

    def parse(self, **kwargs):
        response = super().parse(**kwargs)
        response.parsed_output = dok_namer.DocumentInfo(
            sender="Swisscom", content="Rechnung", date="20251001", confidence="high")
        return response


def test_claude_engine_sendet_keine_schreibvariante(tmp_path):
    src = tmp_path / "quelle"; src.mkdir()
    pdf = _write_pdf(src / "scan.pdf", VARIANTEN_BRIEF)
    client = SwisscomClient()

    status, _ = _process(tmp_path, pdf, "claude", client, blocklist=("Kasimira Testfrau",))

    assert status == "renamed"
    payload = client.payload()
    leaks = [v for v in VARIANTEN_ROHWERTE if v in payload]
    assert not leaks, f"Rohdaten im Cloud-Payload: {leaks}"
    assert "Swisscom" in payload
    assert "1. Oktober 2025" in payload


def test_hybrid_blocklist_greift_schon_vor_llama(tmp_path, monkeypatch):
    # Auch das lokale llama3.2 sieht den Blocklist-Namen nicht; danach muss der
    # Cloud-Payload trotz untaetigem llama sauber sein (Regex nach llama).
    src = tmp_path / "quelle"; src.mkdir()
    pdf = _write_pdf(src / "scan.pdf", VARIANTEN_BRIEF)
    seen: list[str] = []

    def fake_llama(text):
        seen.append(text)
        return text, {"[NAME]": 1}, False

    monkeypatch.setattr(dok_namer, "anonymize_with_llama", fake_llama)
    client = SwisscomClient()

    status, _ = _process(tmp_path, pdf, "hybrid", client, blocklist=("Kasimira Testfrau",))

    assert "Testfrau" not in seen[0]
    assert status == "renamed"
    payload = client.payload()
    leaks = [v for v in VARIANTEN_ROHWERTE if v in payload]
    assert not leaks, f"Rohdaten im Cloud-Payload: {leaks}"


# --- Lokale Engine: kein Cloud-Aufruf, Scans laufen lokal weiter ---

def _fake_ollama(recorded: list[dict]):
    def fake(content_block, model="llava", date_hint=None):
        recorded.append(content_block)
        info = dok_namer.DocumentInfo(sender="Swisscom", content="Rechnung", date="20251001", confidence="high")
        return info, None
    return fake


def test_ollama_engine_ruft_die_cloud_nie_auf(tmp_path, monkeypatch):
    src = tmp_path / "quelle"; src.mkdir()
    pdf = _write_pdf(src / "scan.pdf", VARIANTEN_BRIEF)
    recorded: list[dict] = []
    monkeypatch.setattr(dok_namer, "analyze_ollama", _fake_ollama(recorded))
    client = RecordingClient()

    status, _ = _process(tmp_path, pdf, "ollama", client)

    assert status == "renamed"
    assert client.calls == []
    assert len(recorded) == 1


def test_ollama_engine_verarbeitet_scans_lokal_ohne_cloud(tmp_path, monkeypatch):
    # Die Scan-Sperre (kein Text → review/ ohne Analyse) gilt nur fuer die
    # Cloud-Engine; die lokale Engine darf das PDF an llava geben. Ohne Text
    # laesst sich der Vorschlag aber nicht pruefen: Ablage in review/ statt
    # Umbenennen (Plausibilitaetspruefung, 2026-11-19).
    src = tmp_path / "quelle"; src.mkdir()
    pdf = _write_pdf(src / "scan.pdf", [])
    recorded: list[dict] = []
    monkeypatch.setattr(dok_namer, "analyze_ollama", _fake_ollama(recorded))
    client = RecordingClient()

    status, _ = _process(tmp_path, pdf, "ollama", client)

    assert status == "review"
    assert client.calls == []
    assert recorded[0]["type"] == "scan"


# --- «Fr.» als Freitag: das Datum bleibt, der Betrag wird weiter geschwaerzt ---

@pytest.mark.parametrize("text, datum", [
    ("Bern, Fr. 12.03.2024", "12.03.2024"),
    ("Termin: fr. 7.11.2025 um 10 Uhr", "7.11.2025"),
    ("Datum: Fr. 12. März 2024", "12. März 2024"),
    ("Datum: Fr. 5. Dez. 2025", "5. Dez. 2025"),
])
def test_freitag_vor_datum_ist_kein_betrag(text, datum):
    redacted, counts = dok_namer.redact(text)
    assert datum in redacted
    assert "[BETRAG]" not in redacted
    assert "[BETRAG]" not in counts


@pytest.mark.parametrize("text, rest", [
    ("Gebuehr Fr. 12.50", "12.50"),
    ("Gebuehr Fr. 12. Bitte bis Ende Monat zahlen", "Fr. 12"),
    ("Total Fr. 1.000.000", "000"),
    ("Total Fr. 120.00.", "120"),
])
def test_betrag_nach_fr_bleibt_geschwaerzt(text, rest):
    redacted, _ = dok_namer.redact(text)
    assert "[BETRAG]" in redacted
    assert rest not in redacted


# --- Unicode-Schreibvarianten (Review Ausgangssperre 2026-11-23) ---
# Werte zur Laufzeit zusammengesetzt (offizielle Beispiel-IBAN, Beispiel-AHV).

_IBAN_CH = "CH93 0076 " + "2011 6238 5295 7"
_AHV_BSP = "756." + "1234.5678.97"
_VOLLBREIT = {c: c + 0xFEE0 for c in range(0x21, 0x7F)}


@pytest.mark.parametrize(
    "text,label,leak",
    [
        ("Konto " + _IBAN_CH.replace(" ", "\u00a0"), "[IBAN]", "6238"),
        ("Konto " + _IBAN_CH.replace(" ", "\u202f"), "[IBAN]", "6238"),
        ("Konto " + _IBAN_CH.replace(" ", "\u200b "), "[IBAN]", "6238"),
        ("Konto " + _IBAN_CH.replace(" ", "").translate(_VOLLBREIT), "[IBAN]", "\uff16\uff12\uff13\uff18"),
        ("AHV-Nr. " + _AHV_BSP.replace(".", "\u00a0"), "[AHV]", "5678"),
    ],
)
def test_unicode_leerzeichen_werden_geschwaerzt(text, label, leak):
    redacted, _ = dok_namer.redact(text)
    assert label in redacted, f"{label} fehlt in: {redacted!r}"
    assert leak not in redacted

