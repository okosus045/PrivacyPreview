# PrivacyPreview

**Preview 0.1.0** — [Download the complete source tree (ZIP)](PrivacyPreview-0.1.0-source.zip). Extract the archive before running the instructions below. The package includes tests and all nested files.


[Русский README](README.ru.md)

A local desktop editor for redacting screenshots before sharing them. Draw opaque black boxes, optionally find suspicious text with installed Tesseract OCR, inspect the protected preview and export a new flattened PNG. The original is never edited. No uploads, telemetry, account or cloud service.

## Run

Python 3.10+ and Pillow are required. The graphical interface uses Tkinter (typically included with Windows Python; Linux may need the Tk package).

```powershell
python -m pip install -r requirements.txt
python privacypreview_gui.py
```

Windows users with working Python file associations can double-click `PrivacyPreview.pyw` after installing the requirements. Or `python -m pip install .` exposes `privacypreview` and `privacypreview-gui`. On Linux/macOS, substitute `python3` if needed. No bundled Tesseract binary: install a trusted copy on PATH if you want OCR; manual redaction works without it or Internet. Install appropriate Tesseract language data before selecting a language such as `eng+rus`.

## Protect a screenshot

1. Open a single-frame screenshot or photo. Drag boxes around details that must not be shared. The editor supports scrolling, fit/zoom, undo and removing selected masks.
2. Optionally select **Find sensitive text**. OCR runs locally using the installed Tesseract executable. Amber dashed boxes are *suggestions only*, not yet hidden. Review and apply selected/all, or dismiss false matches.
3. Switch to the protected preview and inspect the whole image. Mask names, addresses, QR codes, faces, account details and any missed data by hand. Zoom in to cover entire characters (including margins). OCR is a heuristic and cannot guarantee that every sensitive item is detected.
4. **Export protected PNG** creates a *new* RGB PNG with baked-in black pixels. Pending OCR suggestions are not exported unless applied; the app asks before exporting with pending or no masks. Existing files are never overwritten, even if the filename is the original.
5. Open and inspect the actual exported PNG before sharing it.

## Command-line interface

Mask coordinates are half-open image-pixel rectangles: `x1,y1,x2,y2`. For example:

```powershell
python privacypreview.py screenshot.png --mask 30,105,850,170 --output protected.png
python privacypreview.py screenshot.png --suggest --ocr-lang eng
python privacypreview.py screenshot.png --gui
```

`--suggest` prints categories and pixel coordinates only. The optional `--accept-suggestions` switch explicitly applies OCR suggestions; **manual inspection is still necessary**, including any extra masks. Without any mask, export requires `--allow-unmasked`. Use a new destination name; `.png` is the only supported output format.

## Privacy and limits

- Fresh RGB pixels are constructed without copying metadata, EXIF, GPS, timestamps, PNG text fields, alpha hidden colors or ICC profiles. Alpha is composited on white; colors may differ from the source. Redaction uses solid black replacement; it is not transparent highlighting or reversible blur.
- The full-size export is independent of preview zoom. Source files are only read; output consists of flattened visible pixels. Original and any external copies are **not** erased. Revealed text in untouched areas can still be searched manually or with OCR.
- OCR candidates include probable email addresses, phone-like strings, IPv4 addresses, credentials or account/verification codes following known labels, and certain token-bearing URLs. The OCR subprocess receives a flattened image via stdin and returns TSV via stdout; no OCR-text or intermediate screenshot file is written by PrivacyPreview. Tesseract may have its own behavior/configuration; install trusted binaries locally.
- Human names, free-form addresses, faces, QR/barcodes, long wrapped text, other languages, low-resolution screenshots and unusual formats are not reliably recognized. No automated QR decoder is included. Manual masks support all visible pixels.
- Input is limited to 40 megapixels and 400 MiB, and must be a single-frame image accepted by Pillow. This is not a malicious-file sandbox; keep Pillow and Tesseract up to date. No secure erasure or side-channel protection is promised.
- Export encodes in memory then creates a file exclusively. A write failure may leave an incomplete **already redacted** PNG; do not share files after an export error. No full-strength data-loss prevention or anonymization guarantee is implied.

## Synthetic demo and tests

`examples/synthetic-screenshot.png` contains entirely fictional demonstration contacts (reserved example domain and IP) and test metadata. No real personal data. Regenerate with `python examples/generate_demo.py` in a disposable copy.

```sh
python -m unittest discover -s tests -v
python privacypreview.py examples/synthetic-screenshot.png --suggest
```

The OCR integration test is skipped if optional English Tesseract data is not installed. Tkinter code is compile-checked; desktop GUI and Windows runtime must still be independently tested on a display. MIT license; Pillow and optional Tesseract are separately licensed.

Credential-label suggestions conservatively mask the rest of that OCR line, including additional passphrase words or an authorization-token value. This may obscure adjacent text and cannot identify every secret; review manually.
