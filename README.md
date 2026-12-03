# KokoRead (v1.1)

**KokoRead** is a self-hosted **EPUB & PDF** audiobook & synchronized karaoke e-reader designed for private Tailscale networks, licensed under **GNU AGPL-3.0-or-later**. It pairs a **Fedora Linux Python FastAPI + SQLite (WAL) + PyMuPDF / EbookLib + Multi-Model Kokoro ONNX + FFmpeg Opus** backend (`port 8881`) with a native **Miuix Compose + AndroidX Media3** Android app featuring **Literata** book typography, contrast themes (`Auto`, `Light`, `Sepia`, `Tokyo Night`), hierarchical Table of Contents quick-jump, real-time word-level karaoke highlighting, automatic offline audio caching, optimistic deletion with 5-second Undo, and a synchronized ambient sound mixer.

---

## 1. Overview & Architecture

- **Backend (`server/`):**
  - **FastAPI + Uvicorn** bound to `0.0.0.0:8881` (chosen so KokoRead runs side-by-side with TuiTTS on `8880` without port conflicts).
  - **Unified EPUB + PDF Parser (`server/parsers/`):**
    - **EPUB (`EbookLib` + `BeautifulSoup4`):** Extracts metadata, cover art, hierarchical TOC (`toc_level`), paragraph blocks (`paragraph_id`), multi-level headings (`is_heading`, `heading_level` `1..6`), and clean speakable sentences.
    - **PDF (`PyMuPDF` + Geometric Line-Break Classifier):** Extracts metadata, rendered page-1 cover thumbnails, embedded PDF outline bookmarks (`toc_level`) or heading/section chapters, strips running headers/footers & margin page numbers, infers `heading_level` (`1..3`) from font-size ratios, and reassembles wrapped/hyphenated PDF lines into coherent paragraphs and sentences.
  - **SQLite (`WAL` mode) & Full Deletion (`DELETE /books/{book_id}`):** Stores books, chapters, sentences, reading progress, and per-model audio durations, with cascading database and disk/cache cleanup on book deletion.
  - **Dynamic Multi-Model Kokoro ONNX Engine:** Automatically discovers every `*.onnx` model placed in `server/models/`, pairs each with its matching `voices-*.bin` archive, calibrates narration pacing (`TUITTS_SPEED_SCALE=0.88`), transcodes `24 kHz` speech into compact Ogg `.opus` files via `ffmpeg`, measures exact `duration_ms` via `ffprobe`, and pre-generates the next 3–5 sentences asynchronously.
- **Android Client (`app/`):**
  - **100% Miuix Compose UI** (`top.yukonga.miuix.kmp.*`, zero Material 3 dependencies) with `FontFamily.Default` for UI controls and bundled **Literata** (`Regular` & `Bold`) exclusively for book text.
  - **Reader Appearance & TOC Quick-Jump:** Adjustable **Contrast Theme** (`Auto`, `Light`, `Sepia`, `Tokyo Night`), **Literata Font Size** (`14–30 sp`), **Line Height** (`1.25x–2.10x`), and **Paragraph Spacing** (`4–32 dp`), plus indented **Table of Contents** search/jump sheet and continuous whole-book percentage progress.
  - **Optimistic Delete + 5-Second Miuix Undo Bar:** Delete any `.epub` or `.pdf` from inside the Reader or Library; playback stops immediately and a floating Miuix **Undo** bar gives 5 seconds to restore before committing `DELETE /books/{book_id}` and evicting cached `.opus` clips from Media3 `SimpleCache`.
  - **AndroidX Media3 (`ExoPlayer` + `MediaSessionService` + 512 MB `SimpleCache`) & Ambient Mixer:** Gapless sentence-by-sentence chapter streaming with offline caching and looped ambient tracks (`Gentle Rain`, `Warm Brown Noise`, `Cozy Fireplace`).

### Monorepo Directory Tree

```text
koko-read/
├── AGENTS.md                        # Root architecture & strict JSON/audio API contract
├── README.md                        # End-to-end setup, cloud APK build & usage guide
├── LICENSE                          # GNU Affero General Public License v3.0 (AGPL-3.0-or-later)
├── THIRD_PARTY_NOTICES.md           # Upstream copyright & license attributions
├── pytest.ini                       # Root pytest configuration
├── .github/
│   └── workflows/
│       └── android-build.yml        # GitHub Actions cloud Debug APK build pipeline
├── server/                          # Python FastAPI + Multi-Model Kokoro ONNX backend
│   ├── AGENTS.md                    # Server engineering & verification rules
│   ├── config.py                    # Port 8881, env vars, model pairing & speed calibration
│   ├── database.py                  # SQLite (WAL) schema (books, chapters, sentences, progress)
│   ├── main.py                      # FastAPI lifespan & REST/audio endpoints
│   ├── requirements.txt             # Python dependencies
│   ├── models/                      # *.onnx & voices-*.bin files (gitignored)
│   ├── parsers/
│   │   ├── common.py                # Shared models & CJK/Western sentence splitter
│   │   ├── epub_parser.py           # EPUB metadata, cover, toc_level & heading_level parser
│   │   └── pdf_parser.py            # PyMuPDF cover thumbnail, TOC & geometric paragraph parser
│   ├── storage/                     # books/, covers/, cache/{book_id}/{model_id}/{voice}/ (gitignored)
│   ├── tts/
│   │   └── kokoro_engine.py         # Multi-model ONNX inference, ffmpeg Opus & async pre-gen
│   └── tests/
│       └── test_server.py           # End-to-end pytest suite (EPUB, PDF, Delete, Multi-Model TTS)
└── app/                             # Native Android client (Kotlin + Miuix Compose + Media3)
    ├── AGENTS.md                    # Android UI, typography, Media3 & CI rules
    ├── gradle.properties            # DEFAULT_SERVER_URL=http://100.77.26.23:8881
    ├── settings.gradle.kts          # Gradle repositories & Foojay toolchain resolver
    └── app/
        ├── build.gradle.kts         # Android app module configuration
        └── src/main/
            ├── AndroidManifest.xml  # Cleartext Tailscale HTTP & PlaybackService declarations
            ├── kotlin/io/kokoread/app/
            │   ├── KokoReadApp.kt
            │   ├── MainActivity.kt
            │   ├── data/            # Models.kt, KokoReadApi.kt, SettingsRepository.kt
            │   ├── player/          # PlaybackService.kt, MediaCacheSingleton.kt, AmbientTrack.kt
            │   └── ui/              # MainViewModel.kt, KaraokeInterpolator.kt, screens/, theme/
            └── res/
                ├── font/            # literata_regular.ttf, literata_bold.ttf
                └── raw/             # ambient_rain.opus, ambient_brown_noise.opus, ambient_fireplace.opus
```

---

## 2. Backend Setup & Multi-Model Management (`server/`)

### Prerequisites (Fedora Linux)

```bash
sudo dnf install -y python3.12 ffmpeg
```

### Virtual Environment & Dependencies

```bash
cd ~/kokoread_workflow/koko-read/server
/usr/bin/python3.12 -m venv .venv
./.venv/bin/pip install -r requirements.txt
```

### Running, Testing & Verifying the Server

```bash
cd ~/kokoread_workflow/koko-read/server

# 1. Run automated test suite
./.venv/bin/pytest -v

# 2. Start Uvicorn on port 8881
./.venv/bin/uvicorn main:app --host 0.0.0.0 --port 8881
```

---

## 3. Cloud APK Build Workflow (GitHub Actions — Trigger to Install)

Heavy Android Gradle builds run in the cloud via `.github/workflows/android-build.yml` rather than locally on Fedora:

1. Push to GitHub (`git push -u origin main`) or trigger **Android Debug APK** via `workflow_dispatch`.
2. Download the **`kokoread-app-debug-apk`** artifact (`app-debug.apk`) and install via `adb install -r app-debug.apk`.

---

## 4. Daily Reading & Listening Workflow

- **Import EPUB & PDF Books:** In the **Library** tab, tap **`+`** (or **Import Book (.epub / .pdf)**) and pick any `.epub` or `.pdf` document. Format badges (`EPUB` / `PDF`), cover thumbnails, and whole-book reading percentages appear automatically on each library card.
- **Reader Appearance & Contrast Themes:** Tap the **Theme (`Aa`)** icon in the Reader top bar to switch between **Auto**, **Light**, **Sepia**, and **Tokyo Night**, and adjust **Literata Font Size** (`14–30 sp`), **Line Height** (`1.25x–2.10x`), and **Paragraph Spacing** (`4–32 dp`).
- **Hierarchical TOC & Progress:** Tap the **Contents** icon (or the `Ch X/Y · Sent A/B · Z%` footer readout) to search and jump across nested chapters and subsections.
- **Delete with 5-Second Undo:** Tap the **Delete** icon in the Reader top bar (or on any Library card) to immediately stop playback and return to the Library with a 5-second Miuix **Undo** bar before server and cache deletion commits.

---

## 5. API Endpoints Reference

| Method & Path | Query / Body Parameters | Description |
| :--- | :--- | :--- |
| `GET /health` | — | Returns `{"status": "ok", "models_loaded": bool}`. |
| `GET /models` | — | Lists all discovered `*.onnx` models and `default_model`. |
| `GET /voices` | `?model=<model_id\|all>` *(optional)* | Lists voice IDs and `default_voice` for the specified model. |
| `POST /books/upload` | `multipart/form-data` (`file`: `*.epub` or `*.pdf`) | Uploads & parses `.epub` or `.pdf` metadata, cover/thumbnail, `toc_level`, `paragraph_id`, `is_heading`, and `heading_level`. |
| `GET /books` | — | Lists all uploaded books with `format`, `chapters` (`toc_level`), and synced `progress`. |
| `DELETE /books/{book_id}` | — | Deletes book from SQLite (`books`, `chapters`, `sentences`, `progress`, `audio_cache`) and removes source, cover, and `.opus` cache files. |
| `GET /books/{book_id}/cover` | — | Streams the extracted cover image or rendered page-1 PDF thumbnail. |
| `GET /books/{book_id}/assets/{asset_path}` | — | Streams extracted inline EPUB chapter illustrations safely. |
| `GET /books/{book_id}/pages/{page_num}/render` | `?dpi=160` *(optional)* | Renders & caches original 1-based PDF page PNGs for diagrams, tables & equations. |
| `GET /books/{book_id}/chapters/{chapter_idx}` | `?model=...&voice=...` *(optional)* | Returns chapter sentences with `paragraph_id`, `is_heading`, `heading_level`, `is_blockquote`, `spans` (`bold`/`italic`), `image_asset`, `page_num`, `text`, and `duration_ms`. |
| `GET /audio/{book_id}/{chapter_idx}/{sentence_idx}` | `?model=...&voice=...&speed=1.0` | Streams model-cached `.opus` audio (`audio/ogg`, `X-Audio-Duration-Ms`) & pre-generates next 3–5 sentences. |
| `POST /progress` | JSON `{book_id, chapter_idx, sentence_idx, model?, voice?, speed?}` | Upserts reading/listening progress for a book. |

---

## 6. License & Attributions

Licensed under the **GNU Affero General Public License v3.0 or later (`AGPL-3.0-or-later`)**. See [LICENSE](LICENSE) for full license text and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for upstream copyright and license attributions.
