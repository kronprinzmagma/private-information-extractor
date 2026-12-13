"""Festschreibung (Phase 02, Plan 02-01): der Cloudweg und die Ablage bleiben, wie sie vor der Phase waren.

Die Pruefsummen gelten dem Quelltext der Funktionen (bzw. der Darstellung der
Konstanten) am Stand vor der Phase «Scans lokal benennen». Kein Plan dieser
Phase aendert davon etwas. Wer eine dieser Stellen bewusst aendert, muss die
Summe hier mit Begruendung und Freigabe nachziehen: die Pruefsumme ist die
Erinnerung daran, dass die Aenderung den Cloudweg oder die Ablage beruehrt.
"""

import hashlib
import inspect
from pathlib import Path

import pytest

import dok_namer

PROJEKT = Path(__file__).resolve().parent.parent


def hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# Cloudweg: Schwaerzung, Aufruf, Pruefungen vor dem Versand.
CLOUDWEG_FUNKTIONEN = {
    "redact": "1f204731a38aa696176ea32c09876041e8d6913040f09b9517f9c7055b8cf064",
    "prepare_document": "a8abb25629ded463332a8170b8f80a6891df705fef743cad54609edb4eddde6f",
    "create_anthropic_client": "44500cb17d4caffeab92f22da28863a7cbb7df42b7070fa7c4442da6e84362f2",
    "analyze_claude": "761340904cc077809da7346c9ed8bf3338e9450edb1d92bcc24e03e6d2475ad1",
    "anonymize_with_llama": "0f336fb33e7f3844aa87ffcef2e6678332dff9593c6ea9e38b19d965856cc1ad",
    "analyze_hybrid": "6bcc76d85d9e8392c959366509741a453151b63336f6fb9c2d19e3f1580197de",
    "verify_with_regex": "4853aa672b65ebfe6c4fa8c834d3607e8396f75511e389b88ed5113c060f0e77",
    "process_file": "dee41182e230a5cbcf391b1bb1ab47f30e3fdd0f730a44dc206d2226c24cfcf1",
}

# Pruefung und Ablage.
ABLAGE_FUNKTIONEN = {
    "pre_extract_date": "180f976817d70b6d5bf0c4f2761a3a386c87dec9b4388440c4dce6cecb361838",
    "check_date": "b374baabcd56e3260aa712e1851b20fa174e25d6b4cacaafbe74e69778026481",
    "check_sender": "eb90baafc66bb8abcbe0c6c8004caaefc74ba859f796130776c368746da0f334",
    "check_content": "fe4f4aa5866011050dccd18e20894d10d3f22bad5d2858657509377e1618ea5b",
    "check_plausibility": "5324ee88b983aea0e09310484e818f34ff7e08c3246c29d931a9cf0adf7532e7",
    "analyze_ollama": "858253400f606099d28d5064669aeb4f38a9be8ce79613cbbc84fc2b2cd3f312",
    "sender_key": "c331c428069210ddbd79c71c658b5bb38269a11c14d70ff03d7d9c64c633a691",  # gitleaks:allow
    "match_sender": "7cffc2a237fca149a58a3691734df60be4aedcfc68d12e39fdf802e979cc9d38",
    "collect_known_senders": "9dab54fedd5a6feb5485671318c824ade8b18f39074b1ea47681307f59f70809",
    "load_sender_aliases": "360cd7e47ec257c93589d65118be7624993783f47273d9d3dfff163d8b6acc7b",
    "load_categories": "915a17a8f1c14d298badcde78551435aff0e6eb76e8b63974054efbc693b223a",
    "done_category_for_filename": "8b40d218d007c295f1fccb99c1e2bf978d4696ccf6ee9271dd200ca0322f9e10",
    "sanitize_filename": "a60a09113124ea100c31ff800b8debef51ab7c084b493d5631194c31ca588731",
    "_ascii_filename_part": "41f0bb9082ff65235115477e25e839cbd4f589110f8217ac23bc00cd205fa793",
    "unique_destination": "59cb4b7f5dc9a03b9d6648fc75675d8106c86435762d16428ba88eeb6a0a5fb2",
    "unique_original_destination": "43ef14017816331cad0aac7f4d802176d72415be202381ecebd8817eab61d866",
    "move_renamed": "f133dda6987ebe8e39fd8e93862acf183f8023d38b22ef74fc3a71be191f2aea",
    "move_unchanged": "f2b138f4fa8be1290abdd3d59ebdd75861c7d8cc3d75124e4b6392efcbad9b3f",
}

# Textweg des Evals (02-03): speist Cloud und Ollama und bleibt. `lies` (lokal_text.py) gilt im Eval
# nur fuer die Engine «regeln» und in der Vorschau; Stand beim Start von 02-03, seither unveraendert.
EVAL_FUNKTIONEN = {
    "_read_eval_case_text": "283de49431414463c11de3f1ae6c0677e808a350ecf27f5671b94257c0d8031e",
}

# Konstanten und Schema (Darstellung; Mengen sortiert).
KONSTANTEN = {
    "EXTRACTION_PROMPT": "bb2f6a92bd10592fa1cbd0cc9247510c58f3294169ee621071bfb0eb4921dfa6",
    "CLAUDE_MODEL": "17f2d197d178edfa6bd356c97dc75046de40370a662cc66cdb65d4d38d8d4658",
    "REDACTION_PATTERNS": "89ed12da9da78384a4dbb7537de32645e24aac5df2c0154d333e837ef3196e47",
    "REGEX_SENSITIVE_PATTERNS": "452dec09d63256948356e219a46f96f3a88facebe674771db8c30d0b9b3419f1",
    "DONE_CATEGORIES_DEFAULT": "6d0bd4bca519ab06c4b46d53bf227ebafaaf1dddb9e45b601b455d545ddb38c2",
    "ALLOWED_PLACEHOLDERS": "b97124c381844b86c1f099b9dc0c5a8b40c33277bd4d04c17cfe9d74cea14a7c",
    "DocumentInfo": "7c623cab448f9f550109502e13164ae86dda197b2fe66736a748536cf32c3055",
}

# Nachgezogen 2026-11-27, Freigabe («Ja, freigeben»): Striche (Pd, Minuszeichen) gelten als Trenner,
# sonst kamen AHV/IBAN/Karte mit «–» an der Sperre vorbei. Die Sperre wird nur strenger.
AUSGANGSSPERRE_BYTES = "333909ed851f6c81f2b3377ec285baf4e35f59d8c7c827a244e9625850022e1f"


def _quelle(name: str) -> str:
    return inspect.getsource(getattr(dok_namer, name))


def _darstellung(name: str) -> str:
    wert = getattr(dok_namer, name)
    if name == "DocumentInfo":
        return inspect.getsource(wert)
    if isinstance(wert, frozenset):
        return repr(sorted(wert))
    return repr(wert)


@pytest.mark.parametrize("name", sorted(CLOUDWEG_FUNKTIONEN))
def test_cloudweg_funktion_unveraendert(name):
    assert hash_text(_quelle(name)) == CLOUDWEG_FUNKTIONEN[name], name


@pytest.mark.parametrize("name", sorted(ABLAGE_FUNKTIONEN))
def test_ablage_funktion_unveraendert(name):
    assert hash_text(_quelle(name)) == ABLAGE_FUNKTIONEN[name], name


@pytest.mark.parametrize("name", sorted(EVAL_FUNKTIONEN))
def test_eval_textweg_unveraendert(name):
    assert hash_text(_quelle(name)) == EVAL_FUNKTIONEN[name], name


@pytest.mark.parametrize("name", sorted(KONSTANTEN))
def test_konstante_unveraendert(name):
    assert hash_text(_darstellung(name)) == KONSTANTEN[name], name


def test_ausgangssperre_bytes_unveraendert():
    inhalt = (PROJEKT / "ausgangssperre.py").read_bytes()
    assert hashlib.sha256(inhalt).hexdigest() == AUSGANGSSPERRE_BYTES


def test_veraenderte_kopie_wird_rot():
    """Gegentest: schon ein geaendertes Zeichen im Quelltext verfehlt die Summe."""
    quelle = _quelle("redact")
    assert hash_text(quelle) == CLOUDWEG_FUNKTIONEN["redact"]
    assert hash_text(quelle + " ") != CLOUDWEG_FUNKTIONEN["redact"]
    assert hash_text(quelle.replace("return", "retur", 1)) != CLOUDWEG_FUNKTIONEN["redact"]
    konstante = _darstellung("EXTRACTION_PROMPT")
    assert hash_text(konstante + "x") != KONSTANTEN["EXTRACTION_PROMPT"]
    sperre = (PROJEKT / "ausgangssperre.py").read_bytes() + b"\n"
    assert hashlib.sha256(sperre).hexdigest() != AUSGANGSSPERRE_BYTES
