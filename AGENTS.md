# KokoRead (v1.1) — Root Architecture & Agent Rules

KokoRead is a self-hosted **EPUB & PDF** audiobook & synchronized karaoke reader built as a two-part monorepo (`server/` + `app/`) communicating over a private Tailscale network, licensed under **GNU AGPL-3.0-or-later** (`LICENSE`, `THIRD_PARTY_NOTICES.md`).

## 1. Monorepo Layout

```text
koko-read/
├── AGENTS.md                        # Root monorepo rules, network defaults & strict API contract
├── README.md                        # End-to-end setup, cloud APK build & daily usage guide
├── LICENSE                          # GNU Affero General Public License v3.0 (AGPL-3.0-or-later)
├── THIRD_PARTY_NOTICES.md           # Upstream copyright & license attributions (Readest, PyMuPDF, EbookLib, etc.)
├── .github/workflows/
│   └── android-build.yml            # Cloud APK build pipeline (JDK 21 + Gradle 9.7.1 + AGP 9.4.1, compileSdk 37)
├── server/                          # Python FastAPI + SQLite (WAL) + Multi-Model Kokoro ONNX
│   ├── AGENTS.md                    # Backend-specific implementation & verification rules
│   ├── config.py                    # Port 8881, multi-model pairing & speed calibration
│   ├── database.py                  # SQLite (WAL) schema & persistence helpers
│   ├── main.py                      # FastAPI application & HTTP endpoints
│   ├── requirements.txt             # Python dependencies (FastAPI, PyMuPDF, EbookLib, Kokoro ONNX)
│   ├── models/                      # *.onnx & voices-*.bin archives (gitignored)
│   ├── parsers/                     # common.py, epub_parser.py, pdf_parser.py (unified parser)
│   ├── storage/                     # books/, covers/, cache/{book_id}/{model_id}/{voice}/ (gitignored)
│   ├── tts/                         # kokoro_engine.py (multi-model ONNX, ffmpeg Opus, pre-gen)
│   └── tests/                       # pytest test suite
└── app/                             # Native Android client (Kotlin + Miuix Compose + Media3)
    └── AGENTS.md                    # Android-specific UI, typography, caching & playback rules
```

> **Local Miuix Reference:** The upstream Miuix repository is available locally at `../miuix` (relative to `koko-read/`), with documentation in `../miuix/docs` and sample code in `../miuix/example`.

## 2. Networking & Transport Rules

- **Transport:** Plain HTTP over Tailscale (no TLS termination required inside the tailnet).
- **Default Endpoint:** `DEFAULT_SERVER_URL = http://100.77.26.23:8881`
- **Server Bind:** `0.0.0.0:8881` (configurable via `KOKOREAD_HOST` and `KOKOREAD_PORT`, defaulting to **`8881`** so KokoRead coexists cleanly alongside TuiTTS on `8880`).
- **Client Override:** The Android app compiles `DEFAULT_SERVER_URL` into `BuildConfig.DEFAULT_SERVER_URL` and allows runtime override persisted in Jetpack DataStore, with `android:usesCleartextTraffic="true"` enabled.

## 3. Strict JSON & Audio API Contract

Both `server/` and `app/` MUST adhere strictly to these endpoint paths, query parameters, and JSON field names. Do not rename or remove fields without updating both sides simultaneously.

### `GET /health`
Liveness and ONNX model readiness probe.
- **Response `200 OK`:**
  ```json
  {
    "status": "ok",
    "models_loaded": true
  }
  ```

### `GET /models`
Discovers and lists all Kokoro `*.onnx` models in `server/models/` paired with their `voices-*.bin` archives.
- **Response `200 OK`:**
  ```json
  {
    "models": [
      {
        "id": "kokoro-v1.1",
        "filename": "kokoro-v1.1.onnx",
        "voices_file": "voices-v1.1.bin",
        "voice_count": 157,
        "voices": ["af_alloy", "af_bella", "af_heart", "af_maple", "..."]
      }
    ],
    "default_model": "kokoro-v1.1"
  }
  ```

### `GET /voices`
Returns available voice IDs and default voice for a specific ONNX model (or all models).
- **Optional Query Parameter:** `model` (`string` — `<model_id>` to filter to that model's voices, `"all"` for the union across all models, or omitted for `default_model`).
- **Response `200 OK`:**
  ```json
  {
    "model": "kokoro-v1.1",
    "voices": ["af_alloy", "af_bella", "af_heart", "af_maple"],
    "default_voice": "af_maple"
  }
  ```

### `POST /books/upload`
Uploads and parses an `.epub` or `.pdf` file into metadata, cover image/first-page thumbnail, hierarchical TOC chapters (`toc_level`), and structured sentence chunks (`paragraph_id`, `is_heading`, `heading_level`).
- **Request:** `multipart/form-data` with file field `file` (`*.epub` or `*.pdf`).
- **Response `200 OK`:**
  ```json
  {
    "book_id": "dcb4782e-5f3a-4c18-9d1a-8e7b1c2a3f4d",
    "title": "The Time Machine",
    "author": "H. G. Wells",
    "language": "en",
    "format": "epub",
    "page_count": null,
    "cover_url": "/books/dcb4782e-5f3a-4c18-9d1a-8e7b1c2a3f4d/cover",
    "chapter_count": 16,
    "total_sentences": 1842,
    "created_at": "2026-11-30T08:25:00Z"
  }
  ```

### `GET /books`
Lists all uploaded books with `format` (`"epub"` | `"pdf"`), hierarchical chapter summaries (`toc_level`), and last synced reading progress (`model` and `voice`).
- **Response `200 OK`:**
  ```json
  {
    "books": [
      {
        "book_id": "dcb4782e-5f3a-4c18-9d1a-8e7b1c2a3f4d",
        "title": "The Time Machine",
        "author": "H. G. Wells",
        "language": "en",
        "format": "epub",
        "cover_url": "/books/dcb4782e-5f3a-4c18-9d1a-8e7b1c2a3f4d/cover",
        "chapter_count": 16,
        "total_sentences": 1842,
        "chapters": [
          {
            "chapter_idx": 0,
            "title": "I. Introduction",
            "toc_level": 0,
            "sentence_count": 112
          }
        ],
        "progress": {
          "chapter_idx": 0,
          "sentence_idx": 0,
          "model": "kokoro-v1.1",
          "voice": "af_maple",
          "speed": 1.0,
          "updated_at": "2026-11-30T08:25:00Z"
        },
        "created_at": "2026-11-30T08:25:00Z"
      }
    ]
  }
  ```

### `DELETE /books/{book_id}`
Permanently deletes a book, cascading through SQLite (`books`, `chapters`, `sentences`, `progress`, `audio_cache`) and removing its uploaded source file (`storage/books/{book_id}.{epub|pdf}`), cover thumbnail (`storage/covers/{book_id}.*`), and synthesized Opus directory (`storage/cache/{book_id}/`).
- **Response `200 OK`:**
  ```json
  {
    "status": "ok",
    "book_id": "dcb4782e-5f3a-4c18-9d1a-8e7b1c2a3f4d"
  }
  ```
- **Error `404 Not Found`:** If `book_id` does not exist.

### `GET /books/{book_id}/cover`
Serves the extracted cover image or rendered page-1 PDF thumbnail (`image/jpeg`, `image/png`, `image/gif`, or `image/webp`), or `404 Not Found` if unavailable.

### `GET /books/{book_id}/assets/{asset_path:path}`
Serves extracted inline EPUB chapter illustrations from `storage/books/{book_id}_assets/{asset_path}` (`image/png`, `image/jpeg`, `image/webp`, `image/gif`, `image/svg+xml`) with strict path-traversal containment.

### `GET /books/{book_id}/pages/{page_num}/render`
Renders (and caches on disk at `storage/cache/{book_id}/pages/`) a crisp PNG image of 1-based `page_num` from a `.pdf` book using `PyMuPDF` (for viewing diagrams, tables, charts, and equations in Hybrid PDF Original Page Mode).
- **Optional Query Parameter:** `dpi` (`int`, `72..300`, default `160`).
- **Response `200 OK`:** `Content-Type: image/png`, headers `X-PDF-Page-Count`, `X-Page-Cache` (`HIT` | `MISS`).

### `GET /books/{book_id}/chapters/{chapter_idx}`
Returns ordered sentences for a chapter with `toc_level`, `trailing_images`, `paragraph_id`, `is_heading`, `heading_level` (`1..6` or `null`), inline formatting (`is_blockquote`, `bold`, `italic`, character-offset `spans`), inline `image_asset` / `image_assets`, 1-based PDF `page_num`, and exact `duration_ms` (while `text` remains 100% pure speakable prose).
- **Optional Query Parameters:** `model` (`string`), `voice` (`string`).
- **Response `200 OK`:**
  ```json
  {
    "book_id": "dcb4782e-5f3a-4c18-9d1a-8e7b1c2a3f4d",
    "chapter_idx": 0,
    "title": "I. Introduction",
    "toc_level": 0,
    "trailing_images": [],
    "sentence_count": 3,
    "sentences": [
      {
        "sentence_idx": 0,
        "paragraph_id": 0,
        "is_heading": true,
        "heading_level": 1,
        "is_blockquote": false,
        "bold": true,
        "italic": false,
        "spans": [],
        "image_asset": null,
        "image_assets": [],
        "page_num": null,
        "text": "I. Introduction",
        "duration_ms": 1420
      },
      {
        "sentence_idx": 1,
        "paragraph_id": 1,
        "is_heading": false,
        "heading_level": null,
        "is_blockquote": false,
        "bold": false,
        "italic": true,
        "spans": [{"start": 27, "end": 37, "bold": false, "italic": true}],
        "image_asset": "images/fig_01.png",
        "image_assets": ["images/fig_01.png"],
        "page_num": null,
        "text": "The Time Traveller was expounding a recondite matter to us.",
        "duration_ms": 3420
      }
    ]
  }
  ```

### `GET /audio/{book_id}/{chapter_idx}/{sentence_idx}`
Synthesizes (or serves from model-scoped disk cache) `.opus` audio for the specified sentence and asynchronously pre-generates the next 3–5 sentences in the chapter.
- **Query Parameters:** `model` (`string`, optional), `voice` (`string`, optional), `speed` (`float`, default `1.0`; calibrated server-side via `TUITTS_SPEED_SCALE=0.88`).
- **Response `200 OK`:** `Content-Type: audio/ogg`, headers `X-Audio-Model`, `X-Audio-Duration-Ms`, `X-Effective-Speed`, `X-Audio-Cache`, and binary `.opus` stream.

### `POST /progress`
Upserts reading/listening progress for a book (`{book_id, chapter_idx, sentence_idx, model?, voice?, speed?}`).

## 4. Licensing & Workflow Discipline
- **License:** All first-party code is licensed under **`AGPL-3.0-or-later`** (`SPDX-License-Identifier: AGPL-3.0-or-later`). Preserve upstream attributions in `THIRD_PARTY_NOTICES.md`.
- Read subfolder `server/AGENTS.md` before modifying backend files, and `app/AGENTS.md` before modifying Android client files.
- Always fetch up-to-date library docs via **Context7 MCP** (`resolve-library-id` -> `query-docs`) when working with third-party frameworks or SDKs.
