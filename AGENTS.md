# KokoRead (v1.1) — Root Architecture & Agent Rules

KokoRead is a self-hosted EPUB audiobook & synchronized karaoke reader built as a two-part monorepo (`server/` + `app/`) communicating over a private Tailscale network.

## 1. Monorepo Layout

```text
koko-read/
├── AGENTS.md                        # Root monorepo rules, network defaults & strict API contract
├── README.md                        # End-to-end setup, cloud APK build & daily usage guide
├── .github/workflows/
│   └── android-build.yml            # Cloud APK build pipeline (JDK 21 + Gradle 9.7.1 + AGP 9.4.1, compileSdk 37)
├── server/                          # Python FastAPI + SQLite (WAL) + Multi-Model Kokoro ONNX
│   ├── AGENTS.md                    # Backend-specific implementation & verification rules
│   ├── config.py                    # Port 8881, multi-model pairing & speed calibration
│   ├── database.py                  # SQLite (WAL) schema & persistence helpers
│   ├── main.py                      # FastAPI application & HTTP endpoints
│   ├── requirements.txt             # Python dependencies
│   ├── models/                      # *.onnx & voices-*.bin archives (gitignored)
│   ├── parsers/                     # epub_parser.py (metadata, cover, paragraph_id, is_heading)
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
      },
      {
        "id": "kokoro-v1.1-zh",
        "filename": "kokoro-v1.1-zh.onnx",
        "voices_file": "voices-v1.1-zh.bin",
        "voice_count": 103,
        "voices": ["af_maple", "af_sol", "bf_vale", "zf_001", "..."]
      },
      {
        "id": "kokoro-v1.0",
        "filename": "kokoro-v1.0.onnx",
        "voices_file": "voices-v1.0.bin",
        "voice_count": 54,
        "voices": ["af_alloy", "af_bella", "af_heart", "..."]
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
    "voices": [
      "af_alloy",
      "af_bella",
      "af_heart",
      "af_maple",
      "af_sarah",
      "af_sol",
      "am_adam",
      "am_michael",
      "bf_emma",
      "bf_vale",
      "bm_george"
    ],
    "default_voice": "af_maple"
  }
  ```

### `POST /books/upload`
Uploads and parses an `.epub` file into metadata, cover image, chapters, and structured sentence chunks (`paragraph_id`, `is_heading`).
- **Request:** `multipart/form-data` with file field `file` (`*.epub`).
- **Response `200 OK`:**
  ```json
  {
    "book_id": "dcb4782e-5f3a-4c18-9d1a-8e7b1c2a3f4d",
    "title": "The Time Machine",
    "author": "H. G. Wells",
    "language": "en",
    "cover_url": "/books/dcb4782e-5f3a-4c18-9d1a-8e7b1c2a3f4d/cover",
    "chapter_count": 16,
    "total_sentences": 1842,
    "created_at": "2026-11-30T08:25:00Z"
  }
  ```

### `GET /books`
Lists all uploaded books with chapter summaries and last synced reading progress (including `model` and `voice`).
- **Response `200 OK`:**
  ```json
  {
    "books": [
      {
        "book_id": "dcb4782e-5f3a-4c18-9d1a-8e7b1c2a3f4d",
        "title": "The Time Machine",
        "author": "H. G. Wells",
        "language": "en",
        "cover_url": "/books/dcb4782e-5f3a-4c18-9d1a-8e7b1c2a3f4d/cover",
        "chapter_count": 16,
        "total_sentences": 1842,
        "chapters": [
          {
            "chapter_idx": 0,
            "title": "I. Introduction",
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

### `GET /books/{book_id}/cover`
Serves the extracted cover image binary (`image/jpeg`, `image/png`, `image/gif`, or `image/webp`), or `404 Not Found` if unavailable.

### `GET /books/{book_id}/chapters/{chapter_idx}`
Returns ordered sentences for a chapter with `paragraph_id`, `is_heading`, and exact `duration_ms`.
- **Optional Query Parameters:** `model` (`string`), `voice` (`string`).
- **Response `200 OK`:**
  ```json
  {
    "book_id": "dcb4782e-5f3a-4c18-9d1a-8e7b1c2a3f4d",
    "chapter_idx": 0,
    "title": "I. Introduction",
    "sentence_count": 3,
    "sentences": [
      {
        "sentence_idx": 0,
        "paragraph_id": 0,
        "is_heading": true,
        "text": "I. Introduction",
        "duration_ms": 1420
      },
      {
        "sentence_idx": 1,
        "paragraph_id": 1,
        "is_heading": false,
        "text": "The Time Traveller was expounding a recondite matter to us.",
        "duration_ms": 3420
      },
      {
        "sentence_idx": 2,
        "paragraph_id": 1,
        "is_heading": false,
        "text": "His grey eyes shone and twinkled, and his usually pale face was flushed and animated.",
        "duration_ms": null
      }
    ]
  }
  ```

### `GET /audio/{book_id}/{chapter_idx}/{sentence_idx}`
Synthesizes (or serves from model-scoped disk cache) `.opus` audio for the specified sentence and asynchronously pre-generates the next 3–5 sentences in the chapter.
- **Query Parameters:**
  - `model` (`string`, optional; defaults to server `default_model`)
  - `voice` (`string`, optional; defaults to the selected model's default voice)
  - `speed` (`float`, default `1.0`; calibrated server-side via `TUITTS_SPEED_SCALE=0.88`)
- **Response `200 OK`:**
  - `Content-Type: audio/ogg` (Opus audio in Ogg container, `.opus`)
  - `X-Audio-Model: <model_id>`
  - `X-Audio-Duration-Ms: <int>` (exact measured duration in milliseconds)
  - Body: binary `.opus` file stream

### `POST /progress`
Upserts reading/listening progress for a book.
- **Request `application/json`:**
  ```json
  {
    "book_id": "dcb4782e-5f3a-4c18-9d1a-8e7b1c2a3f4d",
    "chapter_idx": 2,
    "sentence_idx": 14,
    "model": "kokoro-v1.1",
    "voice": "af_maple",
    "speed": 1.0
  }
  ```
  *(`model`, `voice`, and `speed` are optional; if omitted, existing saved values or server defaults are preserved.)*
- **Response `200 OK`:**
  ```json
  {
    "status": "ok",
    "book_id": "dcb4782e-5f3a-4c18-9d1a-8e7b1c2a3f4d",
    "chapter_idx": 2,
    "sentence_idx": 14,
    "model": "kokoro-v1.1",
    "voice": "af_maple",
    "speed": 1.0,
    "updated_at": "2026-11-30T08:30:00Z"
  }
  ```

## 4. Workflow Discipline
- Read subfolder `server/AGENTS.md` before modifying backend files, and `app/AGENTS.md` before modifying Android client files.
- Always fetch up-to-date library docs via **Context7 MCP** (`resolve-library-id` -> `query-docs`) when working with third-party frameworks or SDKs.
