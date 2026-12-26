# PrivacyPreview 0.2.0
[Русский README](README.ru.md)

Native Rust local redaction editor: choose a screenshot, drag pixel masks, undo/remove, fit/zoom/scroll, review protected preview and explicitly export fresh opaque black replacement pixels in a new PNG. No source modification, upload or persistent history. Pending amber OCR boxes are *suggestions only*, not yet hidden; explicitly apply/dismiss each or all. GUI requires explicit override for export with pending suggestions or without masks. Inspect actual exported image before sharing. Not anonymization, secure erasure or comprehensive sensitive-data detection.

```sh
cargo run --release -- --gui
cargo run --release -- examples/synthetic-screenshot.png --mask 30,105,850,170 --output protected.png
cargo run --release -- examples/synthetic-screenshot.png --suggest --ocr-lang eng
cargo test --no-default-features --locked
```

CLI only `--no-default-features`. Half-open coordinates clipped to image. `--accept-suggestions` explicitly applies OCR suggestions; `--allow-unmasked` explicitly permits metadata-only PNG. OCR optional, trusted installed Tesseract discovered in absolute PATH directories, no shell or file persistence; flattened PNG via stdin, TSV via bounded stdout (8MiB), stderr suppressed, 45-second timeout and cooperative cancellation terminate/reap child. Only categories/boxes printed, no raw OCR text. Heuristics: email, phone, IP, credential-label rest-of-line, account/code, secret URL; misses possible, manual redaction necessary (faces, names, addresses, QR etc). No medical/security guarantee.

Static JPEG/PNG/GIF/WebP/BMP/TIFF, 400MiB/40MP/12,000 pixels per side, 10,000 masks, 400 million aggregate mask pixel-work cap. EXIF orientation applied, transparent pixels flattened white, no ICC calibration. GUI uses bounded preview resolution; export uses full oriented image, metadata stripped, solid black RGB. Output encodes first and creates new file exclusively; incomplete new file possible on write error. Input/transformed raster remains local memory; no secure memory erasure, malicious-image or OCR binary sandbox. Use trusted stable files/local engine. MIT. Linux tests, real Tesseract English fixture and GUI compile; interactive desktop/Windows/macOS not verified.

**Native 0.2.0 migration**: the prior Python 0.1.0 implementation remains available for rollback. The new build does not use Python at runtime. Windows runtime and visual GUI testing remain unverified.

[Native 0.2.0 source archive](PrivacyPreview-0.2.0-native-source.zip)
