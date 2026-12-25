# QA — v0.1.0

Verified on Linux with Python 3.12.16, Pillow 13.0.0 and optional installed Tesseract 5.5.0 (eng):

- 12/12 unittest checks passed, including half-open exact opaque replacement, coordinate clipping, alpha hidden-pixel removal, metadata-free new PNG, source checksum unchanged, no overwrite, no mask explicit confirmation, invalid format/animated input handling, real CLI export, multiword OCR parsing, false patterns, optional **real OCR integration** against the synthetic fixture.
- Real Tesseract output found five synthetic regions: Email, Phone, IPv4, Credential label and Verification code; printed bounding boxes only, not parsed values. No upload or actual personal data used.
- Verified exported RGB PNG has empty Pillow `info`, and pixels inside selected mask are solid black. Source file remained unchanged.
- Pure-Python wheel built without downloading additional dependencies, installed to an isolated temporary target; real OCR and protected PNG export succeeded from installed entry point.
- GUI source compiles. Native Tk desktop with drag masks, zoom and scroll, OCR suggestions, explicit apply/dismiss, undo, protected/original preview and exclusive export. Desktop display unavailable on this cloud host; GUI interaction and actual Windows runtime **not tested**. No standalone EXE is claimed; `.pyw` opens via an installed Python.

Manual UI acceptance on a desktop:

1. Open `examples/synthetic-screenshot.png`. At Fit and 100% zoom, draw masks; inspect exact exported coverage.
2. Run OCR, inspect amber suggestions and apply one at a time/all. Undo and dismiss selected regions. Verify original preview switch never changes export policy.
3. Export to a new `.png`, verify opaque pixels and missing source metadata with an independent image reader. Try reusing original or output paths and verify they remain unchanged.
4. Try export with pending suggestions and no accepted masks; verify warning dialogs. Independently inspect the new PNG before sharing.
