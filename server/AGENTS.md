# KokoRead Server (`server/`) — Agent Instructions

## 1. Tech Stack & Runtime
- **Framework:** Python 3.12+ with **FastAPI** and **Uvicorn** (`uvicorn main:app --host 0.0.0.0 --port 8881`).
- **Port:** Default **`8881`** (`KOKOREAD_PORT=8881`) to avoid port conflicts with TuiTTS (`8880`).
- **Database:** **SQLite 3** (`server/storage/kokoread.db`) initialized with:
  - `PRAGMA journal_mode=WAL;`
  - `PRAGMA foreign_keys=ON;`
  - `PRAGMA busy_timeout=5000;`
- **EPUB Parsing:** `ebooklib` (`options={"ignore_ncx": True}`) + `BeautifulSoup4`, tracking `paragraph_id` (incrementing per block element `<p>`, `<div>`, `<blockquote>`, `<li>`) and `is_heading` (`true` for `<h1>`–`<h6>` and chapter title blocks).
- **Multi-Model TTS Inference:** Dynamic discovery of all `*.onnx` models in `server/models/` via `kokoro-onnx` (`Kokoro`) backed by `onnxruntime` and `numpy`, caching loaded ONNX sessions in memory by `model_id`.
- **Audio Transcoding & Probing:** System `ffmpeg` (PCM -> Ogg Opus `.opus`) and exact `duration_ms` measurement via `ffprobe`.

## 2. Dynamic Multi-Model Discovery & Storage Conventions
- **Automatic Model & Voices Pairing (`server/models/`):**
  - Every `*.onnx` file placed in `server/models/` (e.g., `kokoro-v1.1.onnx`, `kokoro-v1.1-zh.onnx`, `kokoro-v1.0.onnx`) is discovered automatically without hardcoding a single model.
  - Each `*.onnx` file is paired automatically with its matching `voices-*.bin` archive (`kokoro-v1.1.onnx` -> `voices-v1.1.bin`, `kokoro-v1.1-zh.onnx` -> `voices-v1.1-zh.bin`, `kokoro-v1.0.onnx` -> `voices-v1.0.bin`), falling back to version-family or any available `voices-*.bin` if an exact name match is absent.
  - Exposed via `GET /models` (`id`, `filename`, `voices_file`, `voice_count`, `voices`, `default_model`) and `GET /voices?model=<model_id>`.
- **Storage Layout:**
  - `server/storage/books/{book_id}.epub`
  - `server/storage/covers/{book_id}.{ext}`
  - `server/storage/cache/{book_id}/{model_id}/{voice}/{chapter_idx}_{sentence_idx}.opus`

## 3. Audio, Speed Calibration & Pre-Generation Rules
1. **Speed Calibration (`TUITTS_SPEED_SCALE`):**
   - Controlled via environment variable `TUITTS_SPEED_SCALE` (default `0.88`):
     ```python
     effective_speed = max(0.5, min(2.0, requested_speed * TUITTS_SPEED_SCALE))
     ```
2. **Opus Encoding & Atomic Model-Scoped Disk Caching:**
   - Encode synthesized PCM (`24000 Hz` mono float32) to Ogg Opus (`.opus`) via `ffmpeg` (`-c:a libopus -b:a 48k -vbr on -application voip`).
   - Write to a temporary file first and `os.replace()` into `storage/cache/{book_id}/{model_id}/{voice}/{chapter_idx}_{sentence_idx}.opus`.
3. **Exact `duration_ms` Measurement:**
   - Measure exact audio duration in milliseconds via `ffprobe` on the encoded `.opus` file and persist `duration_ms` into SQLite `audio_cache` + `sentences.duration_ms` + `X-Audio-Duration-Ms` header.
4. **Async Background Pre-Generation:**
   - Whenever `GET /audio/{book_id}/{chapter_idx}/{sentence_idx}` is requested, schedule an asynchronous background task to pre-generate the next **3–5 sentences** (`KOKOREAD_PREGEN_COUNT`, default `4`) in the same chapter using the same `model`, `voice`, and `speed`.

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
