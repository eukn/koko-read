# KokoRead Server (`server/`) — Agent Instructions

## 1. Tech Stack, License & Runtime
- **License:** **GNU AGPL-3.0-or-later** (`# SPDX-License-Identifier: AGPL-3.0-or-later` on every `.py` source file; attributions in `../THIRD_PARTY_NOTICES.md`).
- **Framework:** Python 3.12+ with **FastAPI** and **Uvicorn** (`uvicorn main:app --host 0.0.0.0 --port 8881`).
- **Port:** Default **`8881`** (`KOKOREAD_PORT=8881`) to avoid port conflicts with TuiTTS (`8880`).
- **Database:** **SQLite 3** (`server/storage/kokoread.db`) initialized with `PRAGMA journal_mode=WAL;`, `PRAGMA foreign_keys=ON;`, and `PRAGMA busy_timeout=5000;`.
- **Unified Document Parsing (`server/parsers/`):**
  - **EPUB (`epub_parser.py`):** `EbookLib` (`options={"ignore_ncx": True}`) + `BeautifulSoup4`, extracting metadata, cover art, inline chapter illustrations (`<img>` / SVG `<image>`) into `storage/books/{book_id}_assets/`, hierarchical TOC (`toc_level` `0..3`), `paragraph_id`, `is_heading`, `heading_level` (`1..6`), character-aligned `bold`/`italic` `spans` + `is_blockquote`, and pure tag-free speakable sentences.
  - **PDF (`pdf_parser.py`):** `PyMuPDF` (`pymupdf`) extracting metadata, `page_count`, rendered page-1 JPEG cover thumbnail, 1-based `page_num` per sentence, on-demand cached full-page PNG renders (`GET /books/{book_id}/pages/{page_num}/render`), embedded bookmark outlines (`toc_level` `0..3`) or heading/section splits, running header/footer & page-number removal, font-size/bold `heading_level` (`1..3`), and geometric line-break paragraph reassembly.
- **Multi-Model TTS Inference:** Dynamic discovery of all `*.onnx` models in `server/models/` via `kokoro-onnx` (`Kokoro`) backed by `onnxruntime` and `numpy`.
- **Audio Transcoding & Probing:** System `ffmpeg` (PCM -> Ogg Opus `.opus`) and exact `duration_ms` measurement via `ffprobe`.

## 2. Dynamic Multi-Model Discovery, Storage & Deletion Conventions
- **Storage Layout:**
  - `server/storage/books/{book_id}.{epub|pdf}`
  - `server/storage/books/{book_id}_assets/{asset_path}` *(EPUB inline chapter illustrations)*
  - `server/storage/covers/{book_id}.{ext}`
  - `server/storage/cache/{book_id}/pages/page_{page_num}_dpi{dpi}.png` *(cached PDF page renders)*
  - `server/storage/cache/{book_id}/{model_id}/{voice}/{chapter_idx}_{sentence_idx}.opus`
- **Full Deletion (`DELETE /books/{book_id}`):**
  - Removes all rows for `book_id` across `audio_cache`, `progress`, `sentences`, `chapters`, and `books`, and deletes the uploaded `.epub`/`.pdf`, `{book_id}_assets/`, cover thumbnail, and `storage/cache/{book_id}/` directory tree.

## 3. Audio, Speed Calibration & Pre-Generation Rules
1. **Speed Calibration (`TUITTS_SPEED_SCALE`):** `effective_speed = max(0.5, min(2.0, requested_speed * TUITTS_SPEED_SCALE))` (default `0.88`).
2. **Opus Encoding & Atomic Model-Scoped Disk Caching:** Write to a temp file and `os.replace()` into `storage/cache/{book_id}/{model_id}/{voice}/{chapter_idx}_{sentence_idx}.opus`.
3. **Exact `duration_ms` Measurement:** Probe encoded `.opus` via `ffprobe` and persist into `audio_cache` + `sentences.duration_ms` + `X-Audio-Duration-Ms`.
4. **Async Background Pre-Generation:** Schedule async pre-generation of the next 3–5 sentences (`KOKOREAD_PREGEN_COUNT`, default `4`), aborting cleanly if the book is deleted mid-flight.

## 4. Verification Checklist
- Run automated tests:
  ```bash
  ./.venv/bin/pytest -v
  ```
- Verify live Uvicorn HTTP responses on port `8881` with `curl`:
  ```bash
  curl -sf http://127.0.0.1:8881/health
  curl -sf http://127.0.0.1:8881/models
  curl -sf http://127.0.0.1:8881/voices
  ```
