"""Lernen aus Nutzer-Korrekturen in der Ablage (Plan 03-02c4, Review D Befunde 2, 4, 17, 18).

Der Nutzer korrigiert im Finder, was ihm auffaellt: er benennt eine Datei um, die das Werkzeug benannt hat, oder bestaetigt
den Namen mit dem gruenen Finder-Etikett («Grün»/«Green», gleiche Bedeutung wie in Phase 02). `lerne` uebernimmt das
als Beispiel fuer jedes weitere Benennen, in der Ablage wie in Phase 02.

Lernereignisse (Befund 18): je Korrektur eine eigene, unveraenderliche Datei `<benannt>/.lernen/<ns>-<id>.json`
(O_CREAT|O_EXCL, fsync, Ordner-fsync, danach 0400). Die Ablage schreibt nie in `.gedaechtnis.json`; einziger
Schreiber dieser Datei bleibt Phase 02. Wer benennt, liest `gedaechtnis_sicht(<benannt>)`: die Eintraege aus
`.gedaechtnis.json` plus je (Wurzel-ID, Exemplar-ID) das neueste Lernereignis, im Format, das `lbk.benenne` kennt
(Schluessel `ablage:<Wurzel-ID>:<Exemplar-ID>`). Kein Lesen-Aendern-Schreiben einer gemeinsamen Datei, darum geht bei
gleichzeitigen Schreibern kein Eintrag verloren.

Was gelernt wird (Befund 17): je Exemplar die neueste noch nicht gelernte Korrektur, also der neueste Name mit
Herkunft `nutzer`, sofern er der neueste Name des Exemplars ueberhaupt ist. Er muss aus einer eindeutigen
Finder-Aenderung stammen (`exemplar_ort` wie `extern`, eindeutig) oder aus dem gruenen Etikett. Der Werkzeugvorschlag
(neuester Name mit Herkunft werkzeug, benannt-uebernommen oder neu-eingelesen davor) wird separat referenziert; ohne
ihn wird nichts gelernt. Nie gelernt wird aus abgeglichenen Absichten (Befund 2, sie ergeben nie `nutzer`), aus
mehrdeutigen Finder-Aenderungen (Befund 4, sie ergeben nie `nutzer`) und aus Namen, die aus Phase 02 uebernommen sind
(Zusatz `quelle: phase02`).

Bestaetigungen je Feld (03-05c, I-2): `bestaetige` legt Nutzer-Handlungen als Ereignis `bestaetigung` ans Dokument
(Name, Themenordner, Ort; `sammlung` folgt in 05d): gruenes Etikett = Bestaetigung, Finder-Verschiebung und
-Umbenennung = Korrektur. Sie haengen am Dokument, nicht an den Bytes, und ueberleben darum eine Verbesserung, auch
wenn das Etikett mit der alten Datei ins Archiv geht. Die Felder des Gedaechtniseintrags kommen aus dem Ereignis
`felder` am Dokument (`Sicht.felder`), nie aus Vorschlagsdateien.

Bildschirm nur Zahlen.
"""

from __future__ import annotations

import contextlib
import ctypes
import datetime
import json
import os
import plistlib
import posixpath
import sys
import time
import unicodedata
import uuid
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import ablage_ereignisse as ae
import ablage_freigabe as af
import ablage_umzug as um
import lokal_aufbereiten as auf
import lokal_benennen_kopien as lbk

LERNEN = ".lernen"
SCHEMA_LERNEREIGNIS = "ablage-lernereignis-v1"
WERKZEUG_HERKUNFT = ("werkzeug", "benannt-uebernommen", "neu-eingelesen")
ETIKETT_ATTRIBUT = "com.apple.metadata:_kMDItemUserTags"
BESTAETIGT = ("grün", "green")
ZAHLEN = ("gelernt", "bestaetigt", "schon_gelernt", "abgleich", "mehrdeutig", "phase02", "ohne_werkzeugvorschlag",
          "nicht_eindeutig", "verschoben_von_nutzer", "ohne_text", "bestaetigt_feld", "konflikt",
          "alias", "alias_widerspruch", "titel", "titel_widerspruch", "titel_mehrdeutig", "titel_unklar")   # 03-05n
TABELLEN_ZAHLEN = ("alias", "alias_widerspruch", "titel", "titel_widerspruch", "titel_mehrdeutig", "titel_unklar")
# Sonderorte (Archiv, Steuer, Unklar), wenn der Aufrufer keine nennt (Vorgaben aus ablage_umzug/ablage_benennen).
ORTE_VORGABE = (um.ARCHIV, "01_Steuern", "98_Unklar")
BENANNT_HERKUNFT = (*WERKZEUG_HERKUNFT, "nutzer")          # ein gruenes Etikett bestaetigt nur benannte Exemplare


# --- Lernereignisse und Sicht ------------------------------------------------------------------------------------

def _fsync_ordner(ordner: Path) -> None:
    fd = os.open(ordner, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def schreibe_lernereignis(benannt: Path, daten: dict[str, Any]) -> Path:
    """Ein Lernereignis als eigene Datei; nie ueberschrieben, nie veraendert."""
    ordner = Path(benannt) / LERNEN
    af.lege_arbeitsordner_an(ordner)                    # zentrale Pruefung; verträgt zwei Schreiber zugleich
    jetzt, kennung = time.time_ns(), uuid.uuid4().hex
    ereignis = {**daten, "schema": SCHEMA_LERNEREIGNIS, "id": kennung, "ns": jetzt,
                "zeit": datetime.datetime.fromtimestamp(jetzt / 1e9).isoformat(timespec="microseconds")}
    datei = ordner / f"{jetzt}-{kennung}.json"
    roh = json.dumps(ereignis, ensure_ascii=True, indent=1).encode("ascii")
    fd = os.open(datei, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        while roh:
            roh = roh[os.write(fd, roh):]
        os.fsync(fd)
    finally:
        os.close(fd)
    _fsync_ordner(ordner)
    os.chmod(datei, 0o400)
    return datei


def lade_lernereignisse(benannt: Path) -> tuple[list[dict[str, Any]], Counter]:
    """Alle lesbaren Lernereignisse nach (ns, id); unlesbare werden gezaehlt und uebergangen."""
    ordner = Path(benannt) / LERNEN
    liste: list[dict[str, Any]] = []
    zahlen: Counter = Counter()
    if not ordner.is_dir():
        return liste, zahlen
    for datei in sorted(ordner.glob("*.json")):
        try:
            e = json.loads(datei.read_text(encoding="ascii"))
            if not isinstance(e, dict) or e.get("schema") != SCHEMA_LERNEREIGNIS \
                    or not isinstance(e.get("eintrag"), dict) or not e.get("exemplar") or not e.get("wurzel_id"):
                raise ValueError
            e["datei"] = datei.name
        except (OSError, ValueError):
            zahlen["unlesbar"] += 1
            continue
        liste.append(e)
    liste.sort(key=lambda e: (int(e.get("ns") or 0), str(e.get("id"))))
    return liste, zahlen


def schluessel(wurzel_id: str, exemplar: str) -> str:
    return f"ablage:{wurzel_id}:{exemplar}"


def gedaechtnis_sicht(benannt: Path) -> dict[str, Any]:
    """`.gedaechtnis.json` (Phase 02) plus je (Wurzel-ID, Exemplar-ID) das neueste Lernereignis; schreibt nichts."""
    sicht = lbk.lade_gedaechtnis(Path(benannt))
    neueste: dict[tuple[str, str], dict[str, Any]] = {}
    for e in lade_lernereignisse(benannt)[0]:
        neueste[(e["wurzel_id"], e["exemplar"])] = e            # sortiert: das letzte ist das neueste
    for (wurzel_id, exemplar), e in neueste.items():
        sicht["eintraege"][schluessel(wurzel_id, exemplar)] = e["eintrag"]
    return sicht


# --- Finder-Etikett ----------------------------------------------------------------------------------------------

def _attribut(pfad: Path, name: str) -> bytes | None:
    """Erweitertes Dateiattribut oder None (macOS ueber die libc, Linux ueber os)."""
    if hasattr(os, "getxattr"):
        try:
            return os.getxattr(pfad, name, follow_symlinks=False)
        except OSError:
            return None
    if sys.platform != "darwin":
        return None
    lies = ctypes.CDLL(None, use_errno=True).getxattr
    lies.restype = ctypes.c_ssize_t
    lies.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32,
                     ctypes.c_int]
    ziel, kennwort, nicht_folgen = os.fsencode(pfad), name.encode("ascii"), 0x0001       # XATTR_NOFOLLOW
    laenge = lies(ziel, kennwort, None, 0, 0, nicht_folgen)
    if laenge <= 0:
        return None
    puffer = ctypes.create_string_buffer(laenge)
    gelesen = lies(ziel, kennwort, puffer, laenge, 0, nicht_folgen)
    return puffer.raw[:gelesen] if gelesen >= 0 else None


def hat_gruenes_etikett(pfad: Path) -> bool:
    """Finder-Etiketten: binaere plist mit Eintraegen der Form `Name\\nNummer`; gruen bestaetigt."""
    roh = _attribut(pfad, ETIKETT_ATTRIBUT)
    if not roh:
        return False
    try:
        etiketten = plistlib.loads(roh)
    except Exception:  # noqa: BLE001 - ein kaputtes Attribut bestaetigt nichts
        return False
    return isinstance(etiketten, list) and any(
        isinstance(e, str) and unicodedata.normalize("NFC", e.split("\n")[0]).casefold() in BESTAETIGT
        for e in etiketten)


# --- Kandidaten aus den Ereignissen ------------------------------------------------------------------------------

def namen_je_exemplar(liste: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Exemplar -> Namen in Reihenfolge, je mit `wie` und `eindeutig` (aeltere Ereignisse: aus dem `exemplar_ort`
    desselben Laufs davor).
    """
    ort: dict[str, dict[str, Any]] = {}
    namen: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in liste:
        d = e["daten"]
        if e["art"] == "exemplar_ort":
            ort[d["exemplar"]] = e
        elif e["art"] == "exemplar_neu":
            ort.pop(d["exemplar"], None)
        elif e["art"] == "name":
            davor = ort.get(d["exemplar"])
            aus_lauf = davor if davor is not None and davor["lauf"] == e["lauf"] else None
            namen[d["exemplar"]].append({
                **d, "id": e["id"], "ns": e["ns"],
                "wie": d.get("wie") or (aus_lauf["daten"].get("wie") if aus_lauf else None),
                "eindeutig": d.get("eindeutig", aus_lauf["daten"].get("eindeutig") if aus_lauf else None)})
    return namen


def _letzter_ort(liste: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    ort: dict[str, dict[str, Any]] = {}
    for e in liste:
        if e["art"] == "exemplar_ort":
            ort[e["daten"]["exemplar"]] = e["daten"]
    return ort


# --- Bestaetigungen je Feld (03-05c) -------------------------------------------------------------------------------

def feldwerte(pfad: str) -> dict[str, str]:
    """Name (Dateiname), Themenordner (erster Pfadteil) und Ort (Ordnerpfad ohne Namen) eines Pfads."""
    return {"name": posixpath.basename(pfad), "themenordner": pfad.split("/", 1)[0] if "/" in pfad else "",
            "ort": posixpath.dirname(pfad)}


def _neueste_version(sicht: ae.Sicht, exemplar: str) -> bool:
    return sicht.versionen(sicht.dokument(exemplar))[-1] == exemplar


def bestaetige(wurzel: Path, liste: list[dict[str, Any]], sicht: ae.Sicht, s: ae.Schreiber,
               markiert: frozenset[str] = frozenset()) -> Counter:
    """Bestaetigungen je Feld am Dokument: Finder-Aenderungen (Korrektur) und gruenes Etikett (Bestaetigung).

    Finder: je eindeutige Aenderung von aussen (`exemplar_ort` wie extern: Themenordner und Ort; `name` wie extern:
    Name) einmal, `ereignis` ist die ID der Aenderung. Etikett: Name, Themenordner und Ort des benannten Exemplars
    (Herkunft Werkzeug oder der Nutzer), sofern die neueste Bestaetigung des Felds einen anderen Wert hat. Nur die neueste
    Version eines Dokuments zaehlt (das archivierte Original einer Verbesserung bestaetigt nichts); Exemplare im
    Konflikt werden nicht bestaetigt. `sicht` folgt dem Schreiber (Beobachter).

    Pruefoberflaeche (`pruefen-ui`): eine Bewegung mit `quelle` PRUEF_UI ist eine Korrektur (`wie` nutzer); ein Exemplar
    in `markiert` («✓ stimmt») gilt wie ein gruen etikettiertes, gleich welcher Herkunft sein Name ist.
    """
    zahlen: Counter = Counter({"bestaetigt_feld": 0, "konflikt": 0})
    schon = {(e["daten"].get("dokument"), e["daten"].get("feld"), e["daten"].get("wert"), e["daten"].get("ereignis"))
             for e in liste if e["art"] == "bestaetigung"}
    im_konflikt: set[str] = set()

    def konflikt(exemplar: str) -> bool:
        x = sicht.x.get(exemplar)
        if x is not None and x["konflikt"]:
            if exemplar not in im_konflikt:
                im_konflikt.add(exemplar)
                zahlen["konflikt"] += 1
            return True
        return False

    def schreibe(exemplar: str, feld: str, wert: str, wie: str, korrektur: bool, ereignis: str | None) -> None:
        dokument = sicht.dokument(exemplar)
        if (dokument, feld, wert, ereignis) in schon:
            return
        s.schreibe("bestaetigung", {"dokument": dokument, "exemplar": exemplar, "feld": feld, "wert": wert,
                                    "wie": wie, "korrektur": korrektur, "ereignis": ereignis})
        schon.add((dokument, feld, wert, ereignis))
        zahlen["bestaetigt_feld"] += 1

    damals = ae.Sicht()                                    # Stand zum Zeitpunkt jeder Aenderung
    for e in liste:
        d = e["daten"]
        aussen = d.get("wie") == "extern" and d.get("eindeutig")
        aus_ui = d.get("quelle") == ae.PRUEF_UI and not str(d.get("name") or "").startswith(um.ZWISCHEN)
        wie = "nutzer" if aus_ui else "finder"
        if (aussen or aus_ui) and e["art"] in ("exemplar_ort", "name") and d.get("exemplar") in damals.x \
                and _neueste_version(damals, d["exemplar"]) and not konflikt(d["exemplar"]):
            if e["art"] == "exemplar_ort":
                alt, neu = feldwerte(d["alt"]), feldwerte(d["neu"])
                for feld in ("themenordner", "ort"):
                    if ae._nfc(alt[feld]) != ae._nfc(neu[feld]):
                        schreibe(d["exemplar"], feld, neu[feld], wie, True, e["id"])
            elif d.get("herkunft") == "nutzer":
                schreibe(d["exemplar"], "name", d["name"], wie, True, e["id"])
        damals.wende_an(e)

    for x in sorted(sicht.aktuelle(), key=lambda x: x["pfad"]):
        if not _neueste_version(sicht, x["exemplar"]):
            continue
        gruen = x["exemplar"] in markiert
        with contextlib.suppress(Exception):
            gruen = gruen or hat_gruenes_etikett(wurzel / x["pfad"])
        if not gruen or konflikt(x["exemplar"]) \
                or (x["herkunft"] not in BENANNT_HERKUNFT and x["exemplar"] not in markiert):
            continue
        neueste = sicht.bestaetigungen(sicht.dokument(x["exemplar"]))
        for feld, wert in feldwerte(x["pfad"]).items():
            if (neueste.get(feld) or {}).get("wert") != wert:
                schreibe(x["exemplar"], feld, wert, "etikett", False, None)
    return zahlen


def _seiten(wurzel: Path, bereich: Path, sha: str) -> list[str]:
    """Seitentexte aus dem Stand der Aufbereitung (ein Stand je Arbeitsbereich)."""
    try:
        with auf.arbeitsort(wurzel, bereich):
            eintrag = auf.lade_stand(wurzel)["dokumente"].get(sha)
            if not eintrag:
                return []
            return auf.lade_texte(Path(bereich), sha, len(eintrag.get("seiten", [])))
    except Exception:  # noqa: BLE001 - ohne Text lernt der Name trotzdem (Muster, Absender)
        return []


def _neueste(sicht: ae.Sicht, art: str) -> dict[tuple, dict[str, Any]]:
    """Nutzer-Eintraege einer Art je (Schluessel, Quelle), auch aufgehobene."""
    return {(d.get("schreibweise"), d.get("art_schluessel"), d.get("klasse"), d.get("quelle")): d
            for d in sicht.alias_eintraege(art, wie="nutzer", nur_aktive=False)}


def tabellen_aus_korrekturen(liste: list[dict[str, Any]],
                             orte: tuple[str, str, str]) -> tuple[list[tuple[str, dict[str, Any]]], Counter]:
    """des Nutzers aktive Korrekturen aus der Pruefoberflaeche → Ereignisse `alias` und `art_alias` mit `wie: nutzer`
    (03-05n N-2, N-3), rueckwirkend aus den vorhandenen Ereignissen und idempotent.

    Gelernt wird nur, was der Nutzer geaendert hat (`ablage_korrekturen.aenderung` ≠ gleich): Absender → Ziel ist sein
    Absenderordner, sonst der Absender-Teil seines Namens; Art → der Inhaltsteil seines Namens ohne Person, Ziffern und
    Monate. Zerlegt wird nur mit `ablage_korrekturen.zerlege` (ueber `faelle`). Zwei verschiedene Ziele fuer dieselbe
    Schreibweise (bzw. Art) sind ein Widerspruch: dann gilt keines, schon geschriebene werden aufgehoben. `orte` =
    (Archiv, Steuer, Unklar). Rueckgabe: (zu schreibende Ereignisse, Zaehler), schreibt selbst nichts.
    """
    import ablage_entscheidung as en
    import ablage_korrekturen as ak            # hier: ablage_korrekturen importiert ablage_benennen (und dieses Modul)

    archiv, steuer, unklar = orte
    sicht = ae.Sicht(liste)
    zahlen: Counter = Counter({k: 0 for k in TABELLEN_ZAHLEN})
    ids = sicht.alias_ids()
    alias_ziel: dict[str, dict[str, tuple[str, str]]] = defaultdict(dict)
    titel_ziel: dict[tuple[str, str, str], dict[str, str]] = defaultdict(dict)
    for f in ak.faelle(liste, unklar, archiv, steuer):
        felder = sicht.felder(f.dokument) or {}
        roh = str(felder.get("absender") or "")
        if not (s := lbk.sender_key(roh)):
            continue
        ziel = (f.neu["absenderordner"] or f.neu["absender"]).replace("-", " ").strip()
        if ziel and (f.aenderung["absender"] != "gleich" or f.aenderung["absenderordner"] != "gleich"):
            alias_ziel[s][f.dokument] = (ziel, roh)
        if f.aenderung["art"] != "gleich" and (titel := en.titel_anzeige(f.neu["art"], felder.get("person"))):
            # Nur wenn der Absender-Teil seines Namens sicher erkannt ist (einer der Hinweise), sonst ist die Grenze
            # zwischen Absender und Inhalt geraten («Von-mir.pdf»): Zaehler `titel_unklar`.
            hinweise = {lbk.sender_key(h.replace("-", " ")) for h in (f.neu["absenderordner"], f.alt["absenderordner"],
                                                                      en.absenderordner(roh), ziel) if h}
            if lbk.sender_key(f.neu["absender"].replace("-", " ")) not in hinweise:
                zahlen["titel_unklar"] += 1
                continue
            art = str(felder.get("was_ist_es") or "")
            titel_ziel[(s, en.art_schluessel(art, felder.get("person")), lbk.dokumentklasse(art))][f.dokument] = titel
    neu: list[tuple[str, dict[str, Any]]] = []
    vorhanden = _neueste(sicht, "alias")
    gewollt: set[tuple] = set()
    id_fuer: dict[str, str] = {d.get("kanonisch"): d.get("absender_id") for d in vorhanden.values()
                               if d.get("aktiv", True)}
    for s, je_dok in sorted(alias_ziel.items()):
        if len({k for k, _r in je_dok.values()}) > 1:
            zahlen["alias_widerspruch"] += 1
            continue
        for dok, (kanonisch, roh) in sorted(je_dok.items()):
            schluessel = (s, None, None, dok)
            gewollt.add(schluessel)
            alt = vorhanden.get(schluessel)
            if alt and alt.get("aktiv", True) and alt.get("kanonisch") == kanonisch:
                continue
            gid = ids.get(s) or id_fuer.get(kanonisch) or uuid.uuid4().hex
            id_fuer.setdefault(kanonisch, gid)
            ids.setdefault(s, gid)
            neu.append(("alias", {"schreibweise": s, "anzeige": roh, "kanonisch": kanonisch, "absender_id": gid,
                                  "wie": "nutzer", "aktiv": True, "quelle": dok}))
            zahlen["alias"] += 1
    for schluessel, alt in sorted(vorhanden.items(), key=lambda kv: str(kv[0])):
        if schluessel not in gewollt and alt.get("aktiv", True):
            neu.append(("alias", {**{k: v for k, v in alt.items() if k != "id"}, "aktiv": False}))
    vorhanden_t = _neueste(sicht, "art_alias")
    gewollt_t: set[tuple] = set()
    je_klasse: dict[tuple[str, str], set[str]] = defaultdict(set)
    for (s, art_schluessel, klasse), je_dok in sorted(titel_ziel.items()):
        if len(set(je_dok.values())) > 1:
            zahlen["titel_widerspruch"] += 1
            continue
        for dok, titel in sorted(je_dok.items()):
            je_klasse[(s, klasse)].add(titel)
            schluessel = (s, art_schluessel, klasse, dok)
            gewollt_t.add(schluessel)
            alt = vorhanden_t.get(schluessel)
            if alt and alt.get("aktiv", True) and alt.get("titel") == titel:
                continue
            gid = ids.get(s) or uuid.uuid4().hex
            ids.setdefault(s, gid)
            neu.append(("art_alias", {"absender_id": gid, "schreibweise": s, "art_schluessel": art_schluessel,
                                      "klasse": klasse, "titel": titel, "wie": "nutzer", "aktiv": True, "quelle": dok}))
            zahlen["titel"] += 1
    zahlen["titel_mehrdeutig"] = sum(len(v) > 1 for k, v in je_klasse.items() if k[1] in en.WIEDERKEHREND)
    for schluessel, alt in sorted(vorhanden_t.items(), key=lambda kv: str(kv[0])):
        if schluessel not in gewollt_t and alt.get("aktiv", True):
            neu.append(("art_alias", {**{k: v for k, v in alt.items() if k != "id"}, "aktiv": False}))
    return neu, zahlen


def lerne(wurzel: Path, bereich: Path, benannt: Path, markiert: frozenset[str] = frozenset(),
          sonderorte: tuple[str, str, str] = ORTE_VORGABE) -> Counter:
    """Der Lernschritt; die Ereignisse muessen nachgetragen sein (Abgleich zuerst). Schreibt nur Lernereignisse und
    Ereignisse im Arbeitsbereich, nie unter der Wurzel. `markiert`: Exemplare, die in der Pruefoberflaeche mit
    «✓ stimmt» bestaetigt wurden (zaehlen wie gruen etikettiert).
    """
    wurzel, bereich = Path(wurzel), Path(bereich)
    zahlen: Counter = Counter({k: 0 for k in ZAHLEN})
    liste = ae.lies(bereich)[0]
    sicht = ae.Sicht(liste)
    orte = _letzter_ort(liste)
    gelernt_namen = {e["daten"].get("name_ereignis") for e in liste if e["art"] == "gelernt"}
    vorige = {(e["wurzel_id"], e["exemplar"]): e["id"] for e in lade_lernereignisse(benannt)[0]}
    with ae.Schreiber(bereich, bereich.name, "lernen") as s:
        s.beobachter = sicht.wende_an
        # Gruenes Etikett auf einem Werkzeugnamen: zaehlt wie eine Umbenennung (einmal).
        namen = namen_je_exemplar(liste)
        for x in sicht.aktuelle():
            letzter = (namen.get(x["exemplar"]) or [None])[-1]
            if letzter is None or letzter["herkunft"] not in WERKZEUG_HERKUNFT or x["konflikt"]:
                continue
            with contextlib.suppress(Exception):
                if x["exemplar"] in markiert or hat_gruenes_etikett(wurzel / x["pfad"]):
                    s.schreibe("name", {"exemplar": x["exemplar"], "name": x["name"], "herkunft": "nutzer",
                                        "wie": "etikett", "eindeutig": True})
        namen = namen_je_exemplar(liste + s.mitschrift)
        for x in sorted(sicht.aktuelle(), key=lambda x: x["pfad"]):
            ort = orte.get(x["exemplar"])
            if ort and ort.get("wie") == "extern" and _oben(ort["alt"]) != _oben(ort["neu"]) \
                    and posixpath.basename(ort["alt"]) == posixpath.basename(ort["neu"]):
                zahlen["verschoben_von_nutzer"] += 1
            if x["mehrdeutig"] and x["herkunft"] == "alt":
                zahlen["mehrdeutig"] += 1
            liste_x = namen.get(x["exemplar"]) or []
            if not liste_x:
                continue
            letzter = liste_x[-1]
            if letzter["herkunft"] != "nutzer":
                zahlen["abgleich"] += letzter.get("wie") == "abgleich"
                continue
            if letzter["id"] in gelernt_namen:
                zahlen["schon_gelernt"] += 1
                continue
            if letzter.get("quelle") == "phase02":
                zahlen["phase02"] += 1
                continue
            if not (letzter.get("quelle") == ae.PRUEF_UI
                    or (letzter.get("wie") in ("extern", "etikett") and letzter.get("eindeutig"))):
                zahlen["nicht_eindeutig"] += 1
                continue
            werkzeug = next((n for n in reversed(liste_x[:-1]) if n["herkunft"] in WERKZEUG_HERKUNFT), None)
            if werkzeug is None:
                zahlen["ohne_werkzeugvorschlag"] += 1
                continue
            sha = x["sha256"] or ""
            felder = sicht.felder(sicht.dokument(x["exemplar"])) or {}         # Ereignis am Dokument (03-05c)
            seiten = _seiten(wurzel, bereich, sha)
            zahlen["ohne_text"] += not seiten
            eintrag = lbk.gedaechtnis_eintrag(sha, {"felder": felder, "vorschlag": werkzeug["name"],
                                                    "kopie": x["pfad"]}, letzter["name"], seiten)
            bestaetigt = letzter.get("wie") == "etikett"
            daten = {"wurzel_id": bereich.name, "exemplar": x["exemplar"], "sha256": sha, "name": letzter["name"],
                     "bestaetigt": bestaetigt, "ersetzt": vorige.get((bereich.name, x["exemplar"])),
                     "nutzer_ereignis": letzter["id"],
                     "werkzeug": {"name": werkzeug["name"], "ereignis": werkzeug["id"],
                                  "herkunft": werkzeug["herkunft"], "vorschlag": werkzeug.get("vorschlag"),
                                  "gruppe": werkzeug.get("gruppe"), "codestand": werkzeug.get("codestand")},
                     "eintrag": eintrag}
            datei = schreibe_lernereignis(benannt, daten)
            le = json.loads(datei.read_text(encoding="ascii"))
            vorige[(bereich.name, x["exemplar"])] = le["id"]
            s.schreibe("gelernt", {"exemplar": x["exemplar"], "sha256": sha, "name": letzter["name"],
                                   "lernereignis": le["id"], "datei": datei.name, "name_ereignis": letzter["id"],
                                   "werkzeug_ereignis": werkzeug["id"], "ersetzt": daten["ersetzt"],
                                   "bestaetigt": bestaetigt})
            zahlen["gelernt"] += 1
            zahlen["bestaetigt"] += bestaetigt
        zahlen.update(bestaetige(wurzel, liste + s.mitschrift, sicht, s, markiert))
        neu, tabellen = tabellen_aus_korrekturen(liste + s.mitschrift, sonderorte)      # 03-05n: Alias, Titel
        for art, daten in neu:
            s.schreibe(art, daten)
        zahlen.update(tabellen)
        # 03-05v: keine Jahresordner-Entscheide mehr aus Nutzer-Korrekturen (Entscheid 2026-11-30)
    return zahlen


def _oben(pfad: str) -> str:
    return ae._nfc(pfad.split("/", 1)[0])
