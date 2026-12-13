r"""Referenzordner pruefen (Plan 03-05f): `referenz`. Vorgabe ist 03-SOLL 12 Punkt 3 («Der Nutzer prueft und korrigiert, bis
der Ordner fertig ist. Seine Bestaetigungen sind der erste Teil des Evaluationskorpus») und SOLL 10 (B31).

Seit Quick 261127-r3w prueft der Nutzer in der Oberflaeche `pruefen-ui` (`ablage_pruefen_ui`); `referenz` bleibt als
Weg ueber den Finder.

So pruefst du (im eigenen Terminal, nie in einer Claude-Sitzung auf echten Daten):

    python ablage_benennen.py durchlauf "$ABLAGE" --referenz 04_Versicherungen --sicherung PFAD
    python ablage_benennen.py referenz "$ABLAGE" --ordner 04_Versicherungen
    open lokal/ablage/*/referenz.html

Im Finder je Dokument: stimmen Name und Ort, gruenes Etikett setzen. Stimmt etwas nicht, zuerst umbenennen bzw.
verschieben, dann gruen markieren (das Etikett bestaetigt, was du nicht korrigiert hast). Danach `referenz` erneut;
fertig ist der Ordner bei `offen=0`. Die Seite zeigt nur, was entschieden wurde und warum; sie veraendert nichts.

Entscheide (R-1 bis R-4):

- R-1 Bestaetigen und Korrigieren nur im Finder (Etikett, Umbenennen, Verschieben); `ablage_lernen.lerne` schreibt
  daraus `bestaetigung` je Feld am Dokument. Die Seite ist reine Anzeige: kein Skript, keine Netzadresse, kein Knopf.
- R-2 Zustand je Dokument: bestaetigt = Name und Ort bestaetigt (der jetzige Wert), ohne Korrektur; korrigiert =
  beide bestaetigt, mindestens eines als Korrektur; offen = sonst und immer bei einem Konflikt. Ausgenommene und
  archivierte Duplikate (Status aus dem Durchlauf) werden gezaehlt, aber nicht geprueft. Eine Bestaetigung ist ein
  Ereignis am Dokument: ein mit einer neuen Version verlorenes Etikett aendert den Zustand nicht («neue Version»).
- R-3 Korpus: je bestaetigtem oder korrigiertem Dokument eine Zeile {schema, referenz, dokument, version_sha256, name,
  themenordner, ort, felder{…, herkunft}, wie{Feld}, korrektur{Feld}, ereignisse[IDs], codestand, modell, durchlauf}
  in `korpus/referenz-<ns>.jsonl` (0400, O_EXCL, fsync), Ereignis `korpus` {name, datei, sha256, anzahl}. Eine neue
  Fassung nur, wenn sich der Inhalt geaendert hat. Der Korpus ist eine Sicht aus Ereignissen, kein zweiter Speicher.
- R-4 Vorschau aus der Aufbereitung (`vorschau/<sha256>.jpg`, Seite 1), als `data:`-Bild in der Seite, kein neues
  Rendern; fehlt sie, «keine Vorschau». Die Seite enthaelt Dokumentinhalt: nur im Arbeitsbereich unter `lokal/`, 0600,
  die vorige Fassung nach `verlauf/`.

Die Menge kommt aus dem Ereignis `referenzmenge` (05e) fuer diesen Ordner, sonst aus dem neuesten Durchlauf mit
`--ordner` ueber ihn; der Ort jedes Dokuments immer aus der Sicht. Am Bildschirm nur Zahlen:
`Referenz: gesamt=… bestaetigt=… korrigiert=… offen=… ausgenommen=… duplikat=…` (Summe = gesamt),
`Offen: konflikt=… teilweise=… ungeprueft=…` (Summe = offen) und `Korpus: zeilen=… neue_fassung=…`.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import posixpath
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import ablage_benennen as ab
import ablage_durchlauf as adl
import ablage_entscheidung as en
import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_lernen as al
import ablage_umzug as um
import lokal_aufbereiten as auf
import lokal_benennen_kopien as lbk

Abbruch = af.Abbruch
ZAHLEN = ("gesamt", "bestaetigt", "korrigiert", "offen", "ausgenommen", "duplikat")
ZUSTAENDE = ZAHLEN[1:]
OFFEN = ("konflikt", "teilweise", "ungeprueft")
GEPRUEFT = ("name", "ort")                     # R-2: beide bestaetigt
KORPUS = "korpus"
KORPUS_SCHEMA = "referenz-korpus-v1"
SEITE = "referenz.html"
VERLAUF = "verlauf"
VORSCHAU_GROESSE = 4 * 1024 * 1024             # groessere Dateien sind keine Vorschau der Aufbereitung
TEXT_ZUSTAND = {"bestaetigt": "bestätigt", "korrigiert": "korrigiert", "offen": "offen",
                "ausgenommen": "ausgenommen", "duplikat": "Duplikat (archiviert)"}
REIHENFOLGE = {"offen": 0, "korrigiert": 1, "bestaetigt": 2, "ausgenommen": 3, "duplikat": 4}


# --- Zustand (rein) ------------------------------------------------------------------------------------------------

def aktuell(sicht: ae.Sicht, dokument: str) -> dict[str, Any] | None:
    """Das Exemplar der neuesten vorhandenen Version (B04: Ort aus der Sicht)."""
    for kennung in reversed(sicht.versionen(dokument)):
        x = sicht.x.get(kennung)
        if x is not None and not x["fehlt"]:
            return x
    return None


def gueltige_bestaetigungen(dokument: str, sicht: ae.Sicht, steuer: str = "") -> dict[str, dict[str, Any]]:
    """Feld -> neueste Bestaetigung, sofern ihr Wert dem jetzigen Name bzw. Ort entspricht. Seit 03-05v (keine
    Jahresordner) vergleicht `ort` ohne Jahresordner (`en.ohne_jahresordner`, ausser im Steuerordner `steuer`): eine
    Bestaetigung `<T>/<A>/<JJJJ>` gilt auch nach dem Rueckbau in `<T>/<A>/`."""
    x = aktuell(sicht, dokument)
    if x is None:
        return {}
    jetzt = al.feldwerte(x["pfad"])

    def gleich(feld: str, wert: Any) -> bool:
        a, b = ae._nfc(str(wert)), ae._nfc(jetzt[feld])
        if feld == "ort":
            a, b = en.ohne_jahresordner(a, steuer), en.ohne_jahresordner(b, steuer)
        return a == b

    return {feld: b for feld, b in sicht.bestaetigungen(dokument).items()
            if feld in jetzt and gleich(feld, b.get("wert"))}


def zustand(dokument: str, sicht: ae.Sicht) -> str:
    """R-2: bestaetigt, korrigiert, offen, ausgenommen oder duplikat."""
    status, _grund = sicht.status(dokument)
    if status in ("ausgenommen", "duplikat"):
        return status
    x = aktuell(sicht, dokument)
    if x is None or x["konflikt"]:
        return "offen"
    gilt = gueltige_bestaetigungen(dokument, sicht)
    if not all(feld in gilt for feld in GEPRUEFT):
        return "offen"
    return "korrigiert" if any(gilt[feld].get("korrektur") for feld in GEPRUEFT) else "bestaetigt"


def offen_grund(dokument: str, sicht: ae.Sicht) -> str:
    """Fuer offene Dokumente: konflikt, teilweise (Name oder Ort bestaetigt) oder ungeprueft."""
    x = aktuell(sicht, dokument)
    if x is not None and x["konflikt"]:
        return "konflikt"
    gilt = gueltige_bestaetigungen(dokument, sicht)
    return "teilweise" if any(feld in gilt for feld in GEPRUEFT) else "ungeprueft"


def zaehle(menge: list[str], sicht: ae.Sicht) -> tuple[Counter, Counter, dict[str, str]]:
    zahlen: Counter = Counter({k: 0 for k in ZAHLEN})
    offen: Counter = Counter({k: 0 for k in OFFEN})
    je: dict[str, str] = {}
    for dokument in menge:
        z = je[dokument] = zustand(dokument, sicht)
        zahlen[z] += 1
        if z == "offen":
            offen[offen_grund(dokument, sicht)] += 1
    zahlen["gesamt"] = len(menge)
    return zahlen, offen, je


def zahlenzeilen(zahlen: Counter, offen: Counter) -> list[str]:
    return ["Referenz: " + " ".join(f"{k}={zahlen[k]}" for k in ZAHLEN),
            "Offen: " + " ".join(f"{k}={offen[k]}" for k in OFFEN)]


def luecke(zahlen: Counter, offen: Counter) -> int:
    return abs(zahlen["gesamt"] - sum(zahlen[k] for k in ZUSTAENDE)) + abs(zahlen["offen"] - sum(offen.values()))


# --- Menge -------------------------------------------------------------------------------------------------------

def menge_fuer(liste: list[dict[str, Any]], rel: str) -> tuple[list[str], int]:
    """(Dokumente, Index des Ereignisses, das sie eingefroren hat): `referenzmenge`, sonst neuester `--ordner`-Lauf."""
    dokumente = adl.referenzmenge(liste, rel)
    if dokumente is not None:
        index = next(i for i, e in enumerate(liste)
                     if e["art"] == "referenzmenge" and um.nfc(str(e["daten"].get("name"))) == um.nfc(rel))
        return dokumente, index
    for i in range(len(liste) - 1, -1, -1):
        d = liste[i]["daten"]
        if liste[i]["art"] == "durchlauf" and d.get("referenz") is None \
                and [um.nfc(str(u)) for u in d.get("umfang") or []] == [um.nfc(rel)]:
            return list(d["dokumente"]), i
    raise Abbruch("zuerst durchlauf ueber diesen Ordner (--referenz).")


# --- Korpus ------------------------------------------------------------------------------------------------------

def korpus_zeile(dokument: str, sicht: ae.Sicht, rel: str, nach_id: dict[str, dict[str, Any]],
                 durchlauf_von: dict[str, str]) -> dict[str, Any]:
    """R-3: eine Zeile aus den Ereignissen (Bestaetigungen, Felder, Durchlauf)."""
    x = aktuell(sicht, dokument) or {}
    gilt = gueltige_bestaetigungen(dokument, sicht)
    jetzt = al.feldwerte(str(x.get("pfad") or ""))
    ereignis = sicht.felder_ereignis(dokument)
    felder = dict(ereignis["felder"]) if ereignis else {}
    if ereignis:
        felder["herkunft"] = ereignis.get("quelle")
    huelle = nach_id.get(ereignis["id"]) if ereignis else None
    return {"schema": KORPUS_SCHEMA, "referenz": rel, "dokument": dokument, "version_sha256": x.get("sha256"),
            "name": jetzt["name"], "themenordner": jetzt["themenordner"], "ort": jetzt["ort"],
            "felder": felder, "wie": {f: b.get("wie") for f, b in sorted(gilt.items())},
            "korrektur": {f: bool(b.get("korrektur")) for f, b in sorted(gilt.items())},
            "ereignisse": [b["id"] for b in sicht.bestaetigungen(dokument, alle=True)],
            "codestand": huelle.get("codestand") if huelle else None,
            "modell": huelle.get("modell") if huelle else None,
            "durchlauf": durchlauf_von.get(dokument)}


def _fsync_ordner(ordner: Path) -> None:
    fd = os.open(ordner, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def korpus_schreiben(bereich: Path, rel: str, zeilen: list[dict[str, Any]],
                     liste: list[dict[str, Any]]) -> Path | None:
    """Neue unveraenderliche Fassung (0400) und Ereignis `korpus`, nur wenn sich der Inhalt geaendert hat."""
    roh = "".join(json.dumps(z, ensure_ascii=True, sort_keys=True) + "\n"
                  for z in sorted(zeilen, key=lambda z: z["dokument"])).encode("ascii")
    sha = hashlib.sha256(roh).hexdigest()
    vorige = [e["daten"] for e in liste
              if e["art"] == "korpus" and um.nfc(str(e["daten"].get("name"))) == um.nfc(rel)]
    if (not vorige and not zeilen) or (vorige and vorige[-1].get("sha256") == sha):
        return None
    ordner = Path(bereich) / KORPUS
    if not ordner.is_dir():
        af.lege_arbeitsordner_an(ordner)
    datei = ordner / f"referenz-{time.time_ns()}.jsonl"
    fd = os.open(datei, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        rest = roh
        while rest:
            rest = rest[os.write(fd, rest):]
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(datei, 0o400)
    _fsync_ordner(ordner)
    with ae.Schreiber(bereich, Path(bereich).name, "referenz") as s:
        s.schreibe("korpus", {"name": rel, "datei": datei.name, "sha256": sha, "anzahl": len(zeilen)})
    return datei


# --- Seite -------------------------------------------------------------------------------------------------------

STIL = ("body{font:14px -apple-system,system-ui,sans-serif;margin:24px;color:#222;max-width:1100px}"
        ".karte{border:1px solid #ccc;border-left-width:6px;border-radius:4px;padding:8px 12px;margin:14px 0;"
        "display:flex;gap:16px}.karte img{max-width:220px;max-height:300px;border:1px solid #ddd}"
        ".offen{border-left-color:#c80}.korrigiert{border-left-color:#06c}.bestaetigt{border-left-color:#080}"
        ".ausgenommen,.duplikat{border-left-color:#999;color:#555}table{border-collapse:collapse}"
        "td,th{border:1px solid #ddd;padding:2px 6px;text-align:left;vertical-align:top}"
        ".hinweis{color:#a40}.leer{width:220px;color:#888}")


def _vorschau(bereich: Path, sicht: ae.Sicht, dokument: str) -> str | None:
    """Seite 1 aus der Aufbereitung (neueste Version zuerst) als `data:`-Bild; kein neues Rendern."""
    for kennung in reversed(sicht.versionen(dokument)):
        sha = (sicht.x.get(kennung) or {}).get("sha256")
        if not sha:
            continue
        datei = Path(bereich) / "vorschau" / f"{sha}.jpg"
        try:
            st = os.lstat(datei)
        except OSError:
            continue
        if not os.path.isfile(datei) or os.path.islink(datei) or st.st_size > VORSCHAU_GROESSE:
            continue
        return "data:image/jpeg;base64," + base64.b64encode(datei.read_bytes()).decode("ascii")
    return None


def karte(dokument: str, sicht: ae.Sicht, damals: ae.Sicht, bereich: Path, zustand_: str,
          mit_vorschau: bool = True) -> dict[str, Any]:
    """Was eine Karte zeigt: Ort vorher → jetzt, Felder mit Herkunft, Status, Bestaetigungen, Hinweise."""
    x = aktuell(sicht, dokument)
    vorher = aktuell(damals, dokument)
    status, grund = sicht.status(dokument)
    ereignis = sicht.felder_ereignis(dokument)
    hinweise = []
    if len(sicht.versionen(dokument)) > 1:
        hinweise.append("neue Version")
    if x is not None and x["konflikt"]:
        hinweise.append("Konflikt: nicht bestätigt")
    if x is None:
        hinweise.append("fehlt")
    versionen = set(sicht.versionen(dokument))
    return {"zustand": zustand_, "status": status, "grund": grund, "hinweise": hinweise,
            "vorher": (vorher or {}).get("pfad") or "", "jetzt": (x or {}).get("pfad") or "",
            "felder": dict(ereignis["felder"]) if ereignis else {},
            "herkunft": ereignis.get("quelle") if ereignis else None,
            "bestaetigt": {f: (b.get("wie"), bool(b.get("korrektur")))
                           for f, b in gueltige_bestaetigungen(dokument, sicht).items()},
            "versionen": versionen,
            "vorschau": _vorschau(bereich, sicht, dokument) if mit_vorschau else None}


def seite_referenz(rel: str, zahlen: Counter, offen: Counter, karten: list[dict[str, Any]]) -> str:
    e = html.escape
    teile = ["<!doctype html><html lang=\"de\"><head><meta charset=\"utf-8\">",
             "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; img-src data:; "
             "style-src 'unsafe-inline'\">", f"<title>Referenzordner prüfen</title><style>{STIL}</style></head><body>",
             f"<h1>Referenzordner prüfen: {e(rel)}</h1>",
             f"<p><code>{e(zahlenzeilen(zahlen, offen)[0])}</code><br><code>{e(zahlenzeilen(zahlen, offen)[1])}"
             "</code></p>",
             "<p>Im Finder: stimmen Name und Ort, <b>grünes Etikett</b> setzen (= bestätigt). Stimmt etwas nicht, "
             "zuerst <b>umbenennen bzw. verschieben</b> (= korrigiert), dann grün markieren. Danach "
             "<code>referenz</code> erneut ausführen. Fertig bei <code>offen=0</code>. Diese Seite verändert "
             "nichts.</p>"]
    for k in sorted(karten, key=lambda k: (REIHENFOLGE.get(k["zustand"], 9), k["jetzt"])):
        bild = (f"<img alt=\"Seite 1\" src=\"{e(k['vorschau'])}\">" if k["vorschau"]
                else "<div class=\"leer\">keine Vorschau</div>")
        name_vorher, name_jetzt = posixpath.basename(k["vorher"]), posixpath.basename(k["jetzt"])
        zeilen = [("Name", f"{e(name_vorher)} → {e(name_jetzt)}"),
                  ("Ort", f"{e(posixpath.dirname(k['vorher']))} → {e(posixpath.dirname(k['jetzt']))}"),
                  ("Durchlauf", e(k["status"] + (f" ({k['grund']})" if k["grund"] else "")))]
        if k["felder"]:
            felder = ", ".join(f"{e(str(f))}: {e(str(w))}" for f, w in sorted(k["felder"].items()) if w)
            zeilen.append(("Felder", f"{felder} <i>(Herkunft: {e(str(k['herkunft']))})</i>"))
        if k["bestaetigt"]:
            zeilen.append(("Geprüft", ", ".join(
                f"{e(f)}: {'korrigiert' if korr else 'bestätigt'} ({e(str(wie))})"
                for f, (wie, korr) in sorted(k["bestaetigt"].items()))))
        hinweise = list(k["hinweise"])
        if k.get("aus_nacharbeit"):
            hinweise.append("aus der Nacharbeit geholt")
        if hinweise:
            zeilen.append(("Hinweis", f"<span class=\"hinweis\">{e(', '.join(hinweise))}</span>"))
        tabelle = "".join(f"<tr><th>{t}</th><td>{w}</td></tr>" for t, w in zeilen)
        teile.append(f"<section class=\"karte {e(k['zustand'])}\">{bild}<div><h2>"
                     f"{e(TEXT_ZUSTAND.get(k['zustand'], k['zustand']))}</h2><table>{tabelle}</table></div></section>")
    teile.append("</body></html>")
    return "".join(teile)


def seite_schreiben(bereich: Path, text: str) -> Path:
    """0600 im Arbeitsbereich; die vorige Fassung nach `verlauf/` (gleicher Schutz wie die OCR-Texte, B35)."""
    ziel = Path(bereich) / SEITE
    if ziel.exists():
        verlauf = Path(bereich) / VERLAUF
        if not verlauf.is_dir():
            af.lege_arbeitsordner_an(verlauf)
        um.verschiebe_ohne_ueberschreiben(ziel, verlauf / f"referenz-{time.time_ns()}.html")
    auf._schreibe(ziel, text.encode("utf-8"))
    os.chmod(ziel, 0o600)
    return ziel


def korpus_aus(bereich: Path, rel: str, liste: list[dict[str, Any]], menge: list[str], sicht: ae.Sicht,
               je: dict[str, str]) -> tuple[int, bool]:
    """Den Korpus aus den Ereignissen nachfuehren (R-3); (Zeilen, neue Fassung?)."""
    nach_id = {e["id"]: e for e in liste}
    durchlauf_von: dict[str, str] = {}
    for e in liste:
        if e["art"] == "durchlauf":
            for dokument in e["daten"].get("dokumente") or []:
                durchlauf_von[dokument] = e["id"]
    zeilen = [korpus_zeile(d, sicht, rel, nach_id, durchlauf_von) for d in menge
              if je[d] in ("bestaetigt", "korrigiert")]
    return len(zeilen), korpus_schreiben(bereich, rel, zeilen, liste) is not None


def _aus_nacharbeit(liste: list[dict[str, Any]], versionen: set[str], unklar: str) -> bool:
    """Hat der Nutzer eine Version im Finder aus der Nacharbeit (`98_Unklar/…`) in einen anderen Ordner geholt?"""
    for e in liste:
        d = e["daten"]
        if e["art"] == "exemplar_ort" and d.get("wie") == "extern" and d.get("exemplar") in versionen:
            alt, neu = str(d.get("alt") or ""), str(d.get("neu") or "")
            if um.nfc(alt.split("/", 1)[0]) == unklar and um.nfc(neu.split("/", 1)[0]) != unklar:
                return True
    return False


# --- Befehl ------------------------------------------------------------------------------------------------------

def referenz(wurzel: Path | str, basis: Path, umzug: Path, ordner: str,
             melde: Callable[[str], None] = print) -> Counter:
    """Bestaetigungen einlesen (`lerne`), Zustand je Dokument der Menge, Seite, Korpus, Zahlen."""
    wurzel = af.pruefe_wurzel(wurzel)
    bereich = af.arbeitsbereich(wurzel, basis)
    rel = um.nfc(str(ordner).strip("/"))
    if not rel or any(teil in ("", ".", "..") for teil in rel.split("/")):
        raise Abbruch("der Referenzordner ist ungueltig.")
    _archiv, _steuer, unklar = (um.nfc(o) for o in ab.sonderorte(umzug))
    umzug_ = um._arbeit(umzug)
    um.binde_umzug(umzug_, wurzel)
    sperre = bereich / adl.SPERRE
    if not sperre.is_dir():
        af.lege_arbeitsordner_an(sperre)
    with auf._nur_ein_lauf(sperre):                       # nie neben einem Durchlauf
        ae.nachtragen(bereich, umzug_, wurzel)
        menge_fuer(ae.lies(bereich)[0], rel)                         # ohne Durchlauf: Abbruch vor dem Inventar
        um.inventar(wurzel, umzug_)
        ae.nachtragen(bereich, umzug_, wurzel)
        al.lerne(wurzel, bereich, Path(basis).parent / lbk.BENANNT,   # Finder → `bestaetigung` (R-1)
                 sonderorte=ab.sonderorte(umzug))
        liste = ae.lies(bereich)[0]
        menge, index = menge_fuer(liste, rel)
        sicht = ae.Sicht(liste)
        damals = ae.Sicht(liste[:index + 1])
        zahlen, offen, je = zaehle(menge, sicht)
        karten = []
        for dokument in menge:
            k = karte(dokument, sicht, damals, bereich, je[dokument])
            k["aus_nacharbeit"] = _aus_nacharbeit(liste, k.pop("versionen"), unklar)
            karten.append(k)
        seite_schreiben(bereich, seite_referenz(rel, zahlen, offen, karten))
        anzahl, neu = korpus_aus(bereich, rel, liste, menge, sicht, je)
        fehlt = luecke(zahlen, offen)
        for zeile in zahlenzeilen(zahlen, offen):
            melde(zeile)
        melde(f"Korpus: zeilen={anzahl} neue_fassung={int(neu)}")
        if fehlt:
            melde(f"Referenz: Zähler-Lücke={fehlt}")
        ae.nachtragen(bereich, umzug_, wurzel)
    return Counter({**zahlen, **{f"offen:{k}": v for k, v in offen.items()}, "korpus": anzahl,
                    "luecke": fehlt})


def exitcode(zahlen: Counter) -> int:
    return 1 if zahlen["luecke"] else 0
