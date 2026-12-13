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
| 3 | Read | Apple Vision and Tesseract, every reading stored as a raw reading; a third reader (PP-OCRv6, separate environment) serves as a reference only. Per-word voting feeds the document model, not the text layer. An extra Tesseract stream for lines on a grey screen is built but not connected (private modules) | built, extension open |
| 4 | Structure and values | lines, regions, tables; amounts, dates and IBANs as checked values | in progress |
| 5 | Duplicates | byte-identical copies are moved aside (restorable for 30 days); a second scan of the same letter is proposed as a pair | built |
| 6 | Fields | sender (spellings merged), document type, letter date, period | built |
| 7 | Name and place | `[Sender]-[Content]-[YYYYMMDD].pdf` under `<topic>/<sender>/`, tax mark per year | built |
| 8 | Improve | rotate, crop, deskew, PDF/A-2b. Every image page of a scan gets the invisible text layer of `ocrmypdf --redo-ocr` (Tesseract, one engine). The old layer never wins; the gate that measures the new layer only counts. Vision and voting no longer build a layer. Digital text, signed, encrypted and form PDFs and PDFs with attachments get no new layer; if the build or a technical check fails, the original stays. Since 2026-12-08: pages without text in otherwise digital PDFs get a layer for those pages only, 1-bit scans are read after de-screening (the image in the PDF is untouched), and the gate rejects any version that loses a visible number of the old layer | built, accepted on 2026-12-08 (see note below); the newest steps are not yet measured in a folder run |
| 9 | File | one move per document, with journal and undo | built |

The built stages form the chain `ablage_benennen.py durchlauf` today.

> **This public copy differs in stage 8:** the one-engine rule is switched on by a module that is not part of this release (it belongs to the unpublished document model). Without it the code here runs the previous rule: it also builds an Apple Vision candidate, and its quality checks can keep the old layer.

## Status

**Built**

| Part | Entry point | Status |
|---|---|---|
| Name new scans | `lokal_aufbereiten.py`, `lokal_benennen_kopien.py` | in use; writes named copies, the original stays |
| Clean up an existing archive | `ablage_benennen.py` | runs on the author's real archive, started by hand; continues folder by folder |
| Improve per folder | `ablage_verbessern.py verbessern` (also via `ablage_benennen.py verbessern`, without `--vorschau`) | built (since 2026-12-09 including a preview of rebuilds), started by hand per folder: first converts images and office files to PDF (images with img2pdf, office files with LibreOffice in a macro-free profile of its own; without the converter, or for anything it cannot convert, the file stays in place and is counted), then builds the text layer. The original is kept only in the archive, no second copy. While it runs only the phase and numbers appear (`bau 7/34 · 41 s`), never names or paths. `--vorschau` also counts beforehand which files a rebuild would touch and where the originals are kept. LibreOffice is so far tested only with a stand-in program. First real runs on 2026-12-09: one folder of 34 files (31 replaced) and one of 46 files (17 selected, 29 earlier-improved files skipped). The rebuild from the archived original ran on both folders the same day; it exposed findings in the measurement and in the metadata-only path, the findings are fixed in code: the rebuild measures the archive itself and never puts the original with new metadata in place of a version. One yardstick decides every rebuild: the new layer replaces the old one unless the number gate (against the original's layer, on the finished PDF), the lower limit for text per page or the page assignment blocks it; then the previous version stays byte-identical. Character count and word-pile counts never decide; word piles are only counted. A flag re-decides kept rebuilds of the older yardstick, and `analyse --gold --gold-grund zahlen_verloren` copies at most three number-loss cases into a local gold set. Since 2026-12-10 the number gate is a balance over the whole version and pages are read at 300 dpi; this logic has run on five folders. Safeguards for long runs (space limit, reuse, half-finished groups, intermediate images) are merged but not yet measured in a real long run. Photo scans (colour and greyscale) are now read with two thresholds (Otsu and Sauvola) and the better one counts; this has run on four folders with no file coming out worse. In this public copy the rebuild stops without the private layer-building module |
| Review page | `ablage_benennen.py pruefen-ui` | local in the browser; corrections become rules, duplicate pairs are decided here |
| Gold set | `ablage_benennen.py pruefen-ui --gold`, `ablage_gold.py` | built; values are recorded for six trial documents, the larger set (20–30 real documents) is pending. Expected values are marked locally (outside the repository); the page suggests the values found by typing, numbers are typed from the image before the page shows the tool's value; `messen` counts correct, wrong but flagged, wrong and silent, missing, with unmeasurable gold documents counted as missing |
| Quality run | `ablage_benennen.py qualitaet` | built: difficult documents in a local trial folder, gold recorded with `--erfassen`; each PDF goes through improvement and the document model regardless of naming state and is compared with gold; numbers only, two runs compared with `--gegen`. The text layer passed acceptance on 2026-12-08 on six documents: of 31 gold values 22 kept in the text, 2 newly found, **0 lost**, 7 still missing |
| Name and place (phase 7, part A) | `ablage_benennen.py durchlauf ROOT --ordner REL --benennen TARGET [--anwenden]` | built, and applied for the first time on the author's real archive (2026-12-12): one folder of 34 documents, 12 renamed, 22 held back (conflict in date or sender, no sender, target name taken, no content); the check afterwards reports `gruppen=0`. Without `--anwenden` only a preview is written. Only what the cross-check confirms with a comparison (`einig`) is moved. Journal and undo (`zurueck --lauf`), free-space guard (20 GB at start). The letter date is now read with evidence; a new preview of the same folder on 2026-12-13 shows no date conflicts any more (8 before), but 19 documents are still held back (mostly the sender). That preview has not been applied yet. Measured on this one folder so far |
| Duplicates | in `durchlauf` and in the preview | built, not yet measured on real scans: scans with identical content are found through the same reading of the same engine and moved with journal and undo into a duplicates folder inside the archive. Per group and topic folder one copy stays: an anchor (signed, e-tax statement, already in place) or the clearly better copy; otherwise the user chooses in the preview column `behalten`, otherwise everything stays. Across topic folders it only reports |
| Free space | `ablage_benennen.py platz [--aufraeumen]` | built: shows per working area what is irreplaceable, recomputable and unclear; `--aufraeumen` removes only old, finished build folders of `verbessern` |
| Local model run settings | `lokales_modell.py` | built: the model stays loaded (`keep_alive`), one single `num_ctx` for all calls |

**Next** (nothing here counts as built unless listed above). Phase 7, part A is listed above under «Built»; runs on the remaining folders follow:

| Phase | Goal |
|---|---|
| 6 Values and roles | the document model reads the finished text layer; values and roles match the gold set. Starting point on 2026-12-08: 13 of 31 values correct, 2 wrong and silent. The facts for name, folder and tax mark (sender, content, date, tax relevance, each with a verbatim quote) are accepted on six documents in a private module that is not part of this release; measured on two folders (31 of 46 and 23 of 34 named, the rest held back with a reason); still open: fewer conflicts in the sender (the date is now read with evidence), and speed (about 5 minutes per document today) |
| 8 Structured data in the PDF | checked values as an embedded file `dok-namer.jsonld` (schema.org, PDF/A-3b) |
| 9 Tax receipts | deeper checks for tax documents: «certain» only after a passed cross-check |

**Partly built:** origin per page, codes before OCR, structure and tables, value checks (stages 0 to 4). A value counts as «certain» only once a second source confirms it. Typed values and document facts for the document model: format checks, a role from labels in German, French and Italian and the position, no language model. If readings see different numbers at one place, the value becomes a conflict. «Certain» requires the same value with a matching role from a second source (a QR code, for example); an uncertain label makes the role uncertain. An amount in brackets is negative. The document model is stored as a sidecar file `<sha256>.dok-namer.json` in the working area (written atomically, read-only, validated on read); where it is handed over to the separate tax tool is proposed, not yet confirmed.

**Planned later:** an inbox that processes every new scan automatically; an interface to a separate tax tool; rebuilding earlier versions from the archived original when the logic changes (built; after findings from the first run it uses a new yardstick that has not been measured in the author's runs yet).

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
# Whole measurement run over one folder: every measurement, one numbers-only report (headline: «false and silent»)
python ablage_benennen.py messen ROOT --ordner 04_Versicherungen
python ablage_benennen.py pruefen-ui ROOT --ordner 04_Versicherungen
# Small real gold set (stage 9): record expected values locally; the measurement run compares against it («gold»)
python ablage_benennen.py pruefen-ui ROOT --ordner 04_Versicherungen --gold
python ablage_benennen.py zurueck ROOT --lauf <id from «Durchlauf: id=…»>
# Quality run on the gold documents: record gold, measure, compare with an earlier report
python ablage_benennen.py qualitaet TRIAL_FOLDER --erfassen
python ablage_benennen.py qualitaet TRIAL_FOLDER [--gegen REPORT]

# Phase 7: name and file (without --anwenden only a preview; only what the cross-check confirms is moved)
python ablage_benennen.py durchlauf ROOT --ordner 04_Versicherungen --benennen TARGET [--anwenden]
# Free space per working area; --aufraeumen removes only old, finished build folders of verbessern
python ablage_benennen.py platz [--aufraeumen]

# Improve per folder: count first, then replace (original only into the archive); numbers-only evaluation
python ablage_verbessern.py verbessern ROOT --ordner 04_Versicherungen --vorschau
python ablage_verbessern.py verbessern ROOT --ordner 04_Versicherungen --sicherung BACKUP
python ablage_verbessern.py analyse ROOT --ordner 04_Versicherungen --ziel TARGET

# Tests and lint (offline, no model)
python -m pytest tests/ -q
ruff check .
```

All commands: `python ablage_benennen.py --help`.

## Privacy principles

- Documents never leave the machine. The tool reaches a local model only on `127.0.0.1` (`lokaler_ollama.py`); any other host stops the run before anything is sent.
- Runs on real documents can go through a separate local measuring service (not part of this release): it works on a copy, keeps the original folder untouched and returns only filtered numbers (overall measurement, before/after a rebuild, gold set). The rebuild reads pages with a fixed Vision helper that the service builds at install time; without it the before/after run stops with `vision_fehlt`. PP-OCR runs the same way, started by the service with the network closed; without it the run stops with `paddle_fehlt`.
- The archive commands work only below folders listed in a local allowlist. Working folders inside cloud-sync folders are refused.
- Terminal output of archive runs contains counts, never file names or document text.
- Real documents never enter the repo. The tests run offline on invented documents and cannot reach a real model.

## Legacy path: cloud and hybrid

The first version, `dok_namer.py`, sent redacted text to Claude Haiku (`--engine claude`, or `--engine hybrid` with a prior local anonymisation by llama3.2), or asked a local llava model (`--engine ollama`). It is no longer used. Its redaction and the exit lock (`ausgangssperre.py`) stay in the code with their tests, so the path can be switched back on if needed. Since 2026-12-04 `--engine` has no default, and a run without it stops before any PDF is read. `--engine claude`, `--engine hybrid` and `--eval-claude` run only with `DOK_NAMER_CLOUD_FREIGABE=1` in the environment; otherwise the run stops before any PDF is read or the Anthropic client exists.

![dok-namer CLI demo: redactions, illustrative cost, confidence, filename confirmation and destination folder](docs/demo-run.png)

*Demo of this legacy CLI on a synthetic PDF with a mocked model response. [Visual provenance](docs/hero-visual.md).*

## License

Licensed under the [GNU Affero General Public License v3.0](LICENSE) (AGPL-3.0). Versions up to commit `c9b10a2` remain under the MIT License. A commercial license is available on request.

Contributions welcome: open an issue or a pull request.
