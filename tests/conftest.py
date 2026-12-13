"""Pytest configuration: add project root to sys.path so tests can import dok_namer."""
import http.client
import sys
from pathlib import Path

import pytest

# Insert project root so `import dok_namer` works from any working directory.
sys.path.insert(0, str(Path(__file__).parent.parent))

OLLAMA_SPERRE = "Test wollte ein echtes Ollama-Modell fragen: Client ersetzen oder den Einfrierstempel isolieren."
OLLAMA_PORT = 11434


@pytest.fixture(autouse=True)
def _kein_echtes_ollama(monkeypatch):
    """Kein Test erreicht ein echtes Ollama. Ersetzte Clients und ein ersetztes Modul bleiben erlaubt.

    Gesperrt ist die eine Stelle, ueber die jeder echte Client sendet, damit auch der Standard-Client der
    Bibliothek (`ollama.chat`), und fuer den Weg ohne Bibliothek (`urllib`, `http.client`) jede Verbindung
    zum Ollama-Port. `pytest.fail` ist keine `Exception`: kein `except Exception` im Code verschluckt die
    Sperre. Unterprozesse eines Tests erfasst sie nicht.
    """
    def abgewiesen(*args, **kwargs):
        pytest.fail(OLLAMA_SPERRE, pytrace=True)

    verbinden = http.client.HTTPConnection.connect

    def verbinde(verbindung):
        if verbindung.port == OLLAMA_PORT:
            abgewiesen()
        return verbinden(verbindung)

    monkeypatch.setattr(http.client.HTTPConnection, "connect", verbinde)

    try:
        import ollama
    except ImportError:
        return

    async def abgewiesen_async(*args, **kwargs):
        pytest.fail(OLLAMA_SPERRE, pytrace=True)

    monkeypatch.setattr(ollama.Client, "_request_raw", abgewiesen)
    monkeypatch.setattr(ollama.AsyncClient, "_request_raw", abgewiesen_async)


# Jede Pfadkonstante eines Moduls, die auf `lokal/` zeigt: (Modul, Konstante, Umgebungsvariable). Eine neue
# Konstante unter `lokal/` (z. B. die Sicherung der Arbeitsdaten in 05j) gehoert hierher, sonst wird
# tests/test_arbeitsort.py::test_jede_lokal_konstante_umgeleitet rot.
UMGELEITET = (
    ("ablage_freigabe", "FREIGABE", "DOK_NAMER_FREIGABE"),
    ("ablage_umzug", "ARBEIT", "DOK_NAMER_UMZUG"),
    ("lokal_aufbereiten", "ARBEIT_ABLAGE", "DOK_NAMER_ABLAGE"),
    ("ablage_sicherung", "SICHERUNG_ARBEITSDATEN", "DOK_NAMER_SICHERUNG_ARBEITSDATEN"),     # 03-05j
)
TESTSPERRE = "DOK_NAMER_TEST"
TESTZIEL = {"FREIGABE": "keine-freigabe.yaml", "ARBEIT": "kein-lokal/umzug", "ARBEIT_ABLAGE": "kein-lokal/ablage"}


@pytest.fixture(autouse=True)
def _keine_echte_freigabeliste(monkeypatch, tmp_path):
    """Kein Test und kein Unterprozess eines Tests liest die echte Freigabeliste oder Arbeitsdaten unter `lokal/`.

    Plan 03-02a (T-03-07): die Liste zeigt auf eine fehlende Datei in tmp (nichts ist freigegeben); Tests, die eine
    Freigabe brauchen, legen ihre eigene Liste an. Ebenso zeigen Umzugs- und Ablagebereich auf tmp.

    Plan 03-05a (Befund Orchestrator 2026-11-27, B35): `setattr` allein erreicht keinen Unterprozess; die zwei
    Zwei-Schreiber-Tests lasen darum die echte Freigabeliste. Jetzt setzt die Fixture je Eintrag von `UMGELEITET`
    auch die Umgebungsvariable (Unterprozesse erben sie, die Module lesen sie beim Import) und `DOK_NAMER_TEST`:
    zeigt ein Pfad trotzdem auf `lokal/`, bricht `ablage_freigabe` mit fester Meldung ab, bevor etwas geoeffnet wird.
    """
    import importlib

    try:
        import ablage_freigabe  # noqa: F401 - nur pruefen, ob die Ablage-Module da sind
    except ImportError:
        return
    monkeypatch.setenv(TESTSPERRE, "1")
    for modul, konstante, variable in UMGELEITET:
        ziel = tmp_path / TESTZIEL.get(konstante, f"kein-lokal/{modul}.{konstante}")
        monkeypatch.setattr(importlib.import_module(modul), konstante, ziel)
        monkeypatch.setenv(variable, str(ziel))
