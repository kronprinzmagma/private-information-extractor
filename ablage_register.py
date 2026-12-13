"""Register der Ablage (Plan 03-02b): eine Sicht auf das Ereignisprotokoll, jederzeit vollstaendig neu aufbaubar.

Das Register (`<Arbeitsbereich>/register.db`, SQLite, 0600) wird nur aus `ablage_ereignisse.lies()` gefuellt; es gibt
keinen anderen Schreibweg. Jede Tabelle verbietet UPDATE und DELETE per Trigger. `neu_aufbauen` baut aus den
Ereignissen allein ein neues Register, legt das alte unter `verlauf/` ab und ersetzt es; `historie()` liefert alle
Zeilen aller Tabellen in Ereignisreihenfolge, damit sich laufend nachgefuehrtes und neu aufgebautes Register
vergleichen lassen.
"""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import time
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import ablage_ereignisse as ae
import ablage_freigabe as af

REGISTER = "register.db"
VERLAUF = "verlauf"

# Datenfelder je Ereignisart (Spalten); `daten` haelt zusaetzlich das ganze Objekt.
FELDER: dict[str, tuple[str, ...]] = {
    "lauf": ("befehl",),
    "lauf_ende": ("vollstaendig",),
    "inventarstand": ("sha256", "erstellt_ns", "dateien"),
    "exemplar_neu": ("exemplar", "sha256", "pfad", "groesse", "ino", "mehrdeutig"),
    "exemplar_ort": ("exemplar", "alt", "neu", "wie", "eindeutig"),
    "exemplar_inhalt": ("exemplar", "pfad", "alt_sha", "neu_sha"),
    "exemplar_fehlt": ("exemplar", "pfad"),
    "name": ("exemplar", "name", "herkunft"),
    "stufe": ("sha256", "stufe", "ergebnis", "eingaben"),
    "messung": ("sha256", "urteil", "seiten"),
    "merkmal": ("sha256", "fassung", "eingaben"),
    "beziehung": ("art", "alt", "neu"),
    "absicht": ("journal", "zeile", "ergebnis", "exemplar"),
    "vorschlag": ("datei", "sha256", "art"),
    "gruppe": ("vorschlag", "gruppe", "art", "ergebnis", "grund"),
    "kennzahl": ("art", "codestand", "modell", "vollstaendig"),
    "gelernt": ("exemplar", "name", "lernereignis"),
    "felder": ("dokument", "exemplar", "sha256", "felder", "quelle", "vorschlag", "gruppe"),
    "bestaetigung": ("dokument", "feld", "wert", "wie", "korrektur", "ereignis"),
    "durchlauf": ("umfang", "dokumente", "referenz", "stufen", "codestand", "modell"),
    "durchlauf_ende": ("durchlauf", "zahlen", "gesamt", "summe_ok"),
    "kette": ("durchlauf", "dokument", "stufe", "ergebnis", "grund", "revision", "eingaben"),
    "referenzmenge": ("name", "dokumente", "durchlauf"),
    "korpus": ("name", "datei", "sha256", "anzahl"),
    "ruecknahme": ("auswahl", "ziele", "modus", "ergebnis", "grund", "journal"),
    "stufe_zurueck": ("dokument", "ab", "kopie"),
    "markierung": ("dokument", "art", "seiten", "jahre", "grund", "aktiv"),       # 03-05k (leerseite), 05g (steuer)
    "umgewandelt": ("dokument", "exemplar", "sha_bild", "sha_pdf", "endung"),     # 03-05r (Bild → PDF)
    "alias": ("schreibweise", "kanonisch", "absender_id", "wie", "aktiv", "quelle"),            # 03-05n
    "art_alias": ("absender_id", "schreibweise", "art_schluessel", "klasse", "titel", "wie", "aktiv", "quelle"),
    "ausgelagert": ("dokument", "exemplar", "alt", "kopie", "sha256", "bis_ns"),                  # 03-05o
    "zurueckgeholt": ("dokument", "exemplar", "sha256", "pfad"),
    "entfernt": ("dokument", "exemplar", "sha256", "kopie", "grund"),
    "rohlesung": ("sha256", "seite", "leser", "zweck", "datei", "gewaehlt"),                   # 03-05s
    "datumskandidaten": ("dokument", "sha256", "regel", "modell", "gewaehlt", "weg"),
    "jahresordner": ("themenordner", "absenderordner", "absender_id", "wie", "anzahl", "quelle"),             # 03-05p
    "testset": ("version", "datei", "sha256", "anzahl", "lern", "zurueck"),                   # 03-05u
    "altordner_entfernt": ("pfad", "ds_store", "durchlauf", "journal"),                    # 03-05m
    "zahlen_unsicher": ("sha256", "betraege", "nummern", "seiten", "datei"),     # Plan B 2026-12-01, nur Zaehler
}
EREIGNIS_SPALTEN = ("id", "ns", "zeit", "wurzel_id", "lauf", "art", "codestand", "modell", "import_quelle",
                    "import_schluessel", "segment", "zeile")
TABELLEN = ("ereignis", *(f"e_{art}" for art in ae.ARTEN))


def register_fuer(bereich: Path) -> Path:
    return Path(bereich) / REGISTER


def _schema() -> str:
    teile = [f"CREATE TABLE IF NOT EXISTS ereignis (id TEXT PRIMARY KEY, {', '.join(EREIGNIS_SPALTEN[1:])});"]
    for art in ae.ARTEN:
        teile.append(f"CREATE TABLE IF NOT EXISTS e_{art} (id TEXT PRIMARY KEY, {', '.join(FELDER[art])}, daten);")
    for tabelle in TABELLEN:
        for wann in ("UPDATE", "DELETE"):
            teile.append(f"CREATE TRIGGER IF NOT EXISTS {tabelle}_kein_{wann.lower()} BEFORE {wann} ON {tabelle} "
                         "BEGIN SELECT RAISE(ABORT, 'das Register ist unveraenderlich'); END;")
    return "\n".join(teile)


@contextlib.contextmanager
def _umask(maske: int) -> Iterator[None]:
    alt = os.umask(maske)
    try:
        yield
    finally:
        os.umask(alt)


def oeffne(pfad: Path) -> sqlite3.Connection:
    """Oeffnet (und legt an) ein Register: Datei 0600, Begleitdateien ebenso."""
    pfad = Path(pfad)
    if not pfad.parent.is_dir():
        af.lege_arbeitsordner_an(pfad.parent)
    with _umask(0o077):
        os.close(os.open(pfad, os.O_RDWR | os.O_CREAT, 0o600))
        os.chmod(pfad, 0o600)
        conn = sqlite3.connect(pfad)
        conn.executescript(_schema())
    return conn


def _wert(wert: Any) -> Any:
    if isinstance(wert, bool):
        return int(wert)
    if isinstance(wert, (dict, list)):
        return json.dumps(wert, ensure_ascii=True, sort_keys=True)
    return wert


def aktualisiere(conn: sqlite3.Connection, bereich: Path) -> Counter:
    """Traegt nur die noch nicht angewendeten Ereignisse nach (nach Ereignis-ID)."""
    liste = ae.lies(bereich)[0]
    bekannt = {z[0] for z in conn.execute("SELECT id FROM ereignis")}
    neu = [e for e in liste if e["id"] not in bekannt]
    with conn:
        for e in neu:
            imp = e.get("import") or {}
            conn.execute(f"INSERT INTO ereignis VALUES ({', '.join('?' * len(EREIGNIS_SPALTEN))})",
                         (e["id"], e["ns"], e["zeit"], e["wurzel_id"], e["lauf"], e["art"], e["codestand"],
                          e["modell"], imp.get("quelle"), imp.get("schluessel"), e["segment"], e["zeile"]))
            felder = FELDER[e["art"]]
            conn.execute(f"INSERT INTO e_{e['art']} VALUES ({', '.join('?' * (len(felder) + 2))})",
                         (e["id"], *(_wert(e["daten"].get(f)) for f in felder),
                          json.dumps(e["daten"], ensure_ascii=True, sort_keys=True)))
    return Counter({"neu": len(neu)})


def neu_aufbauen(bereich: Path) -> Path:
    """Baut das Register aus den Ereignissen allein; das alte kommt nach `verlauf/`, nichts wird geloescht."""
    bereich = Path(bereich)
    ziel = register_fuer(bereich)
    neu = bereich / "register.neu.db"
    with contextlib.suppress(FileNotFoundError):
        neu.unlink()
    conn = oeffne(neu)
    try:
        aktualisiere(conn, bereich)
    finally:
        conn.close()
    if ziel.exists():
        verlauf = bereich / VERLAUF
        if not verlauf.is_dir():
            af.lege_arbeitsordner_an(verlauf)
        os.link(ziel, verlauf / f"register-{time.time_ns()}.db")
    os.replace(neu, ziel)
    return ziel


def historie(conn: sqlite3.Connection) -> dict[str, list[tuple]]:
    """Alle Zeilen aller Tabellen in Ereignisreihenfolge."""
    return {tabelle: _zeilen(conn, tabelle) for tabelle in TABELLEN}


def _zeilen(conn: sqlite3.Connection, tabelle: str) -> list[tuple]:
    if tabelle == "ereignis":
        return conn.execute("SELECT * FROM ereignis ORDER BY ns, segment, zeile, id").fetchall()
    return conn.execute(
        f"SELECT t.* FROM {tabelle} t JOIN ereignis e ON e.id = t.id ORDER BY e.ns, e.segment, e.zeile, t.id"
    ).fetchall()


def pruefe(bereich: Path) -> tuple[str, int]:
    """Integritaet des Registers, nur lesend (03-05m F-3): (`ok` | `abweichend` | `fehlt`, noch nicht nachgetragen).

    Verglichen wird mit einem Neuaufbau aus den Ereignissen im Speicher (keine Datei); das Register wird nur lesend
    geoeffnet und nie nachgefuehrt oder repariert. `ok`, wenn jede seiner Zeilen so im Neuaufbau steht und je Ereignis
    vollstaendig ist; ein Rueckstand (Ereignisse, die es noch nicht kennt) ist keine Abweichung. Gezaehlt wird jede
    Tabelle auch ohne den Verbund von `historie()`, damit eine Zeile ohne Ereignis auffaellt.
    """
    ziel = register_fuer(bereich)
    ist: dict[str, list[tuple]] = {}
    anzahl: dict[str, int] = {}
    da = ziel.is_file()
    if da:
        try:                      # zuerst das Register, danach die Ereignisse: sie koennen nur weiter sein
            with contextlib.closing(sqlite3.connect(ziel.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
                vorhanden = {z[0] for z in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
                for tabelle in TABELLEN:        # eine spaeter dazugekommene Ereignisart fehlt als Tabelle: leer
                    if tabelle not in vorhanden:
                        ist[tabelle], anzahl[tabelle] = [], 0
                        continue
                    ist[tabelle] = _zeilen(conn, tabelle)
                    anzahl[tabelle] = conn.execute(f"SELECT count(*) FROM {tabelle}").fetchone()[0]
        except sqlite3.Error:
            return "abweichend", 0
    with contextlib.closing(sqlite3.connect(":memory:")) as neu:
        neu.executescript(_schema())
        aktualisiere(neu, bereich)
        soll = historie(neu)
    if not da:
        return ("fehlt", len(soll["ereignis"])) if soll["ereignis"] else ("ok", 0)
    bekannt = {z[0] for z in ist["ereignis"]}
    for tabelle in TABELLEN:
        if anzahl[tabelle] != len(ist[tabelle]) or ist[tabelle] != [z for z in soll[tabelle] if z[0] in bekannt]:
            return "abweichend", 0
    return "ok", len(soll["ereignis"]) - len(bekannt)


def ereignisse(conn: sqlite3.Connection, arten: tuple[str, ...]) -> list[dict[str, Any]]:
    """Ereignisse der genannten Arten in Reihenfolge, als {id, art, ns, codestand, daten}."""
    liste = []
    for art in arten:
        for kennung, ns, segment, zeile, codestand, daten in conn.execute(
                f"SELECT e.id, e.ns, e.segment, e.zeile, e.codestand, t.daten FROM e_{art} t "
                "JOIN ereignis e ON e.id = t.id"):
            liste.append({"id": kennung, "art": art, "ns": ns, "segment": segment, "zeile": zeile,
                          "codestand": codestand, "daten": json.loads(daten)})
    liste.sort(key=lambda e: (e["ns"], e["segment"], e["zeile"]))
    return liste


def aktuelle_exemplare(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Je vorhandenes Exemplar sha256, Pfad, Name und Herkunft (Abspielen der Exemplar-Ereignisse)."""
    return ae.aktuelle(ereignisse(conn, ae.EXEMPLAR_ARTEN))


# --- Stufen, Merkmale, stand ---------------------------------------------------------------------------------------

def stufen_je_inhalt(conn: sqlite3.Connection) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """sha256 -> Stufe -> Ereignisse in Reihenfolge."""
    ergebnis: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for e in ereignisse(conn, ("stufe",)):
        ergebnis.setdefault(e["daten"]["sha256"], {}).setdefault(e["daten"]["stufe"], []).append(e)
    return ergebnis


def stufen_je_dokument(conn: sqlite3.Connection) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """Dokument -> Stufe -> Ereignisse der aktuellen Bytes aller Versionen, neueste zuerst (wie `ae.Sicht.stufen`)."""
    sicht = ae.Sicht(ereignisse(conn, (*ae.EXEMPLAR_ARTEN, "beziehung", "stufe")))
    return {d: sicht.stufen(d) for d in sicht.dokumente()}


def merkmal_aktuell(conn: sqlite3.Connection, sha: str, fassung: str) -> dict[str, Any] | None:
    """Das neueste Merkmal dieser Fassung, solange seine Eingaben die neuesten Ereignisse ihrer Stufen sind.

    Gibt es eine neuere Eingabe (z. B. ein neues lesen-Ereignis), gilt das Merkmal als veraltet: None. Das alte
    Merkmal bleibt im Protokoll (Befund 5).
    """
    merkmale = [e for e in ereignisse(conn, ("merkmal",))
                if e["daten"].get("sha256") == sha and e["daten"].get("fassung") == fassung]
    if not merkmale:
        return None
    merkmal = merkmale[-1]
    stufen = stufen_je_inhalt(conn).get(sha, {})
    for stufe, kennung in (merkmal["daten"].get("eingaben") or {}).items():
        if not stufen.get(stufe) or stufen[stufe][-1]["id"] != kennung:
            return None
    return merkmal


def durchlaufen(conn: sqlite3.Connection, exemplare: list[dict[str, Any]], stufen: tuple[str, ...]) -> Counter:
    """Je Stufe: wie viele der Exemplare haben ein Ereignis dieser Stufe (ihres Inhalts)?"""
    je_inhalt = stufen_je_inhalt(conn)
    return Counter({s: sum(1 for x in exemplare if je_inhalt.get(x["sha256"] or "", {}).get(s)) for s in stufen})


def fehlende_stufen(conn: sqlite3.Connection, themenordner: str, stufen: tuple[str, ...]) -> Counter:
    """Je Stufe: wie viele Exemplare im Themenordner (erster Pfadteil) haben noch kein Ereignis dieser Stufe?"""
    import unicodedata

    def oben(pfad: str) -> str:
        return unicodedata.normalize("NFC", pfad.split("/", 1)[0]) if "/" in pfad else ""

    drin = [x for x in aktuelle_exemplare(conn) if oben(x["pfad"]) == unicodedata.normalize("NFC", themenordner)]
    da = durchlaufen(conn, drin, stufen)
    return Counter({s: len(drin) - da[s] for s in stufen})


_STIL = ("body{font:14px -apple-system,system-ui,sans-serif;margin:24px;color:#222}h2{margin-top:28px}"
         "details{margin:4px 0;padding:4px 8px;background:#f6f6f6;border-radius:6px}summary{cursor:pointer}"
         "table{border-collapse:collapse;margin:6px 0}td,th{border-bottom:1px solid #ddd;padding:2px 8px;"
         "text-align:left;vertical-align:top}small{color:#666}")


def seite_stand(conn: sqlite3.Connection, nummer: dict[str, int], zahlen: dict[int, Counter],
                stufen: tuple[str, ...]) -> str:
    """stand.html: je Themenordner Fortschritt; je Exemplar Stufen, Namen, Orte, Beziehungen. Ohne Netz, ohne Skript."""
    import html
    import unicodedata

    def e_(text: Any) -> str:
        return html.escape(str(text))

    je_inhalt = stufen_je_inhalt(conn)
    verlauf = ereignisse(conn, ("exemplar_neu", "exemplar_ort", "name", "exemplar_inhalt"))
    beziehungen = ereignisse(conn, ("beziehung",))
    abschnitte = []
    aktuell = sorted(aktuelle_exemplare(conn), key=lambda x: x["pfad"])
    for ordner, nr in sorted(nummer.items(), key=lambda t: t[1]):
        drin = [x for x in aktuell if (unicodedata.normalize("NFC", x["pfad"].split("/", 1)[0])
                                       if "/" in x["pfad"] else "") == ordner]
        if not drin:
            continue
        z = zahlen.get(nr, Counter())
        kopf = " · ".join(f"{s} {z[s]}/{len(drin)}" for s in stufen)
        teile = [f"<h2>{nr}: {e_(ordner or '(direkt in der Wurzel)')}</h2><p><small>{e_(kopf)}</small></p>"]
        for x in drin:
            zeilen = []
            for stufe in stufen:
                for s in je_inhalt.get(x["sha256"] or "", {}).get(stufe, []):
                    zeilen.append(f"<tr><td>{e_(stufe)}</td><td>{e_(json.dumps(s['daten']['ergebnis']))}</td>"
                                  f"<td>{e_(s['codestand'])}</td></tr>")
            namen = [f"<li>{e_(v['daten']['name'])} <small>({e_(v['daten']['herkunft'])})</small></li>"
                     for v in verlauf if v["art"] == "name" and v["daten"]["exemplar"] == x["exemplar"]]
            orte = [f"<li>{e_(v['daten'].get('neu') or v['daten'].get('pfad'))} <small>"
                    f"({e_(v['daten'].get('wie', v['art']))})</small></li>"
                    for v in verlauf if v["art"] in ("exemplar_neu", "exemplar_ort")
                    and v["daten"]["exemplar"] == x["exemplar"]]
            bez = [f"<li>{e_(b['daten']['art'])}: {e_(b['daten']['alt']['sha256'][:12])} → "
                   f"{e_(b['daten']['neu']['sha256'][:12])}</li>"
                   for b in beziehungen if x["sha256"] in (b["daten"]["alt"].get("sha256"),
                                                           b["daten"]["neu"].get("sha256"))]
            teile.append(
                f"<details><summary>{e_(x['name'])} <small>{e_(x['herkunft'] or '')}</small></summary>"
                f"<table><tr><th>Stufe</th><th>Ergebnis</th><th>Codestand</th></tr>{''.join(zeilen)}</table>"
                f"<b>Namen</b><ul>{''.join(namen)}</ul><b>Orte</b><ul>{''.join(orte)}</ul>"
                + (f"<b>Beziehungen</b><ul>{''.join(bez)}</ul>" if bez else "") + "</details>")
        abschnitte.append("".join(teile))
    return ('<!doctype html><html lang="de-CH"><head><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">'
            '<meta name="referrer" content="no-referrer">'
            f"<title>Stand der Ablage</title><style>{_STIL}</style></head><body><h1>Stand der Ablage</h1>"
            f"{''.join(abschnitte)}</body></html>")
