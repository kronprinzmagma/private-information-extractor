# private-information-extractor

![Status](https://img.shields.io/badge/status-in%20personal%20use-2ea44f?style=flat)
![Privacy](https://img.shields.io/badge/privacy-local--first-informational?style=flat)
![License](https://img.shields.io/badge/license-AGPL--3.0-lightgrey?style=flat)

A household archive of tax, bank, insurance and health mail is a pile of crooked scans, phone photos and PDFs with broken text layers, full of personal data. This tool reads such documents on your own Mac, recognises sender, document type and date, names each file and files it into a folder structure, so that other tools (a tax return, for example) can work with the contents afterwards.

It follows four principles:

- **Local.** Reading, recognising and filing run on the machine. A language model is optional and reachable only on `127.0.0.1`.
- **No guessing.** Every part of a name must appear in the document's own text, otherwise the old name stays. Uncertain cases go to a review queue.
- **Reversible.** Every move is journaled and can be undone; nothing is overwritten.
- **Every value with its source and status.** This is the goal of the document model and only partly built (see [Status](#status)).

> **About this repository:** a public, anonymised copy of a private working repo (internal name dok-namer) that the author uses on a real household archive. Every module and test that runs on synthetic data is published; personal references in comments and identifiers are replaced during the sync. The repo ships only synthetic test documents. Code comments, CLI output and most identifiers are in German, because the tool was built for Swiss mail.

## How it works

| No. | Stage | What happens | Status |
|---|---|---|---|
| 0 | Check origin | per page: real digital text, a foreign OCR layer, or image only; digital text is read back | in progress |
| 1 | Capture | document ID, checksum, original backed up; photos (JPG, PNG, TIFF, HEIC) become PDFs | built |
| 2 | Read codes | Swiss QR bills and other codes, compared with the printed value | in progress |
| 3 | Read | Apple Vision and Tesseract, every reading stored as a raw reading; a third reader (PP-OCRv6) and per-word voting in progress | built, extension in progress |
| 4 | Structure and values | lines, regions, tables; amounts, dates and IBANs as checked values | in progress |
| 5 | Duplicates | byte-identical copies and second scans of the same letter are moved aside (restorable for 30 days) | built; proposing pairs instead of moving in progress |
| 6 | Fields | sender (spellings merged), document type, letter date, period | built |
| 7 | Name and place | `[Sender]-[Content]-[YYYYMMDD].pdf` under `<topic>/<sender>/`, tax mark per year | built |
| 8 | Improve | rotate, deskew, the better of two readings as invisible text layer, PDF/A-2b; an existing layer is replaced only if no page becomes harder to read | built |
| 9 | File | one move per document, with journal and undo | built |

The built stages form the chain `ablage_benennen.py durchlauf` today.

## Status

**Built**

| Part | Entry point | Status |
|---|---|---|
| Name new scans | `lokal_aufbereiten.py`, `lokal_benennen_kopien.py` | in use; writes named copies, the original stays |
| Clean up an existing archive | `ablage_benennen.py` | runs on the author's real archive, started by hand; acceptance still open |
| Review page | `ablage_benennen.py pruefen-ui` | local in the browser; corrections become rules |

**In progress:** Already built on the development branch, not yet in this snapshot: origin per page, codes before OCR (Swiss QR bill), a third reader (PP-OCRv6) and per-word voting across readings; the text layer is built from the voted words, a number without a majority is never guessed, and every rebuilt page has to pass against the readers that did not supply its words; typed values with roles for the document model, stored as a sidecar file next to the document; a small gold set of real documents and an overall measurement whose main figure is «wrong and unmarked» (target 0), run on real data through a local measuring service that returns only numbers; a second scan of the same letter is proposed as a pair on the review page; Ollama only through a loopback adapter. A value counts as «certain» only once a second source confirms it. Next: measuring on real data, structure and tables.

**Planned:** an inbox that processes every new scan automatically; the document model as a file next to each PDF; an interface to a separate tax tool; Office files.

## Target picture

Every document becomes a document model: the text with its position on the page, the structure (lines, regions, tables) and typed values such as amount, date or IBAN, each with a role, the place it was found and a status (certain, uncertain, conflict). Naming, filing, the text layer and the tax tool all read the same model. Whatever the document does not back up stays open.

## Quick start

macOS, Python 3.11 or newer, Tesseract. The trial runs on 20 invented letters, without a model and without Apple Vision.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
brew install tesseract tesseract-lang

python generate_test_pdfs.py                       # 20 invented letters in test-scans/
python lokal_aufbereiten.py lauf test-scans --ohne-modell --nur-tesseract   # about 4 minutes
open aufbereitet/uebersicht.html                   # reading quality and classification per document
```

## Setup for real runs

```bash
brew install ghostscript ocrmypdf qpdf jbig2enc verapdf   # for improving PDFs
```

A local model is optional: `ollama pull <model>`, chosen in `modelle.toml` (`gewaehlt`) or with `LOKALES_MODELL`. Empty means rules only. The Apple Vision reader (`werkzeuge/vision_ocr.m`) is built by hand; `python ablage_benennen.py vision-anleitung ROOT` prints the build command. The archive commands work only below folders listed in a local allowlist.

## Main commands

```bash
# New scans: prepare, then write named copies
python lokal_aufbereiten.py lauf FOLDER
python lokal_benennen_kopien.py benennen FOLDER

# Archive: whole chain over one topic folder, counts, review page, undo
python ablage_benennen.py durchlauf ROOT --ordner 04_Versicherungen --sicherung BACKUP
python ablage_benennen.py status ROOT
python ablage_benennen.py pruefen-ui ROOT --ordner 04_Versicherungen
python ablage_benennen.py zurueck ROOT --lauf <id from «Durchlauf: id=…»>

# Tests and lint (offline, no model)
python -m pytest tests/ -q
ruff check .
```

All commands: `python ablage_benennen.py --help`.

## Privacy principles

- Documents never leave the machine. The tool reaches a local model only on `127.0.0.1` (`lokales_modell.py`); cloud and remote models are refused before every call.
- The archive commands work only below folders listed in a local allowlist. Working folders inside cloud-sync folders are refused.
- Terminal output of archive runs contains counts, never file names or document text.
- Real documents never enter the repo. The tests run offline on invented documents and cannot reach a real model.

## Legacy path: cloud and hybrid

The first version, `dok_namer.py`, sent redacted text to Claude Haiku (`--engine claude`, or `--engine hybrid` with a prior local anonymisation by llama3.2), or asked a local llava model (`--engine ollama`). It is no longer used. Its redaction and the exit lock (`ausgangssperre.py`) stay in the code with their tests, so the path can be switched back on if needed. In the code `--engine claude` is still the default; on the development branch a lock is already built that removes the default and allows cloud calls only with explicit approval; it reaches this snapshot after acceptance.

![dok-namer CLI demo: redactions, illustrative cost, confidence, filename confirmation and destination folder](docs/demo-run.png)

*Demo of this legacy CLI on a synthetic PDF with a mocked model response. [Visual provenance](docs/hero-visual.md).*

## License

Licensed under the [GNU Affero General Public License v3.0](LICENSE) (AGPL-3.0). Versions up to commit `c9b10a2` remain under the MIT License. A commercial license is available on request.

Contributions welcome: open an issue or a pull request.
