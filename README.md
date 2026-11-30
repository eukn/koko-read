# KokoRead (v1.1)

**KokoRead** is a self-hosted EPUB audiobook & synchronized karaoke e-reader designed for private Tailscale networks. It pairs a **Fedora Linux Python FastAPI + SQLite (WAL) + Multi-Model Kokoro ONNX + FFmpeg Opus** backend (`port 8881`) with a native **Miuix Compose + AndroidX Media3** Android app featuring **Literata** book typography, real-time word-level karaoke highlighting, automatic offline audio caching, and a synchronized ambient sound mixer.

---

## 1. Overview & Architecture

- **Backend (`server/`):**
  - **FastAPI + Uvicorn** bound to `0.0.0.0:8881` (chosen so KokoRead runs side-by-side with TuiTTS on `8880` without port conflicts).
  - **SQLite (`WAL` mode)** storing parsed books, spine chapters, paragraph/heading structure (`paragraph_id`, `is_heading`), reading progress, and per-model audio durations (`duration_ms`).
  - **Dynamic Multi-Model Kokoro ONNX Engine:** Automatically discovers every `*.onnx` model placed in `server/models/`, pairs each with its matching `voices-*.bin` archive, caches loaded ONNX sessions in memory by `model_id`, calibrates narration pacing (`TUITTS_SPEED_SCALE=0.88`), transcodes `24 kHz` speech into compact Ogg `.opus` files via `ffmpeg`, measures exact `duration_ms` via `ffprobe`, and pre-generates the next 3–5 sentences asynchronously in the background.
- **Android Client (`app/`):**
  - **100% Miuix Compose UI** (`top.yukonga.miuix.kmp.*`, zero Material 3 dependencies) with `FontFamily.Default` for UI controls and bundled **Literata** (`Regular` & `Bold`) exclusively for book text.
  - **AndroidX Media3 (`ExoPlayer` + `MediaSessionService` + 512 MB `SimpleCache`):** Gapless sentence-by-sentence chapter streaming with lock-screen/Bluetooth transport controls and automatic offline replay caching.
  - **Secondary Ambient `ExoPlayer`:** Loops bundled `.opus` tracks (`Gentle Rain`, `Warm Brown Noise`, `Cozy Fireplace`) capped at `0%–50%` volume and paused/resumed automatically in lockstep with main narration.
  - **Portable Tailscale Endpoint:** Defaults to `http://100.77.26.23:8881` (`BuildConfig.DEFAULT_SERVER_URL`) with instant runtime override persisted in **Jetpack DataStore**.

### Monorepo Directory Tree

```text
koko-read/
├── AGENTS.md                        # Root architecture & strict JSON/audio API contract
├── README.md                        # End-to-end setup, cloud APK build & usage guide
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
│   │   └── epub_parser.py           # EPUB metadata, cover, paragraph_id & is_heading parser
│   ├── storage/                     # books/, covers/, cache/{book_id}/{model_id}/{voice}/ (gitignored)
│   ├── tts/
│   │   └── kokoro_engine.py         # Multi-model ONNX inference, ffmpeg Opus & async pre-gen
│   └── tests/
│       └── test_server.py           # End-to-end pytest suite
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

Ensure Python 3.12+ and FFmpeg (`ffmpeg` + `ffprobe`) are installed:

```bash
sudo dnf install -y python3.12 ffmpeg
```

### Virtual Environment & Dependencies

```bash
cd ~/kokoread_workflow/koko-read/server
/usr/bin/python3.12 -m venv .venv
./.venv/bin/pip install -r requirements.txt
```

### Adding & Managing Multiple Kokoro ONNX Models (`server/models/`)

KokoRead automatically discovers **every** `*.onnx` file placed in `server/models/` and pairs it with its matching `voices-*.bin` archive—no code changes required:

- `kokoro-v1.1.onnx` -> `voices-v1.1.bin`
- `kokoro-v1.1-zh.onnx` -> `voices-v1.1-zh.bin`
- `kokoro-v1.0.onnx` -> `voices-v1.0.bin`
- Quantized variants (e.g., `kokoro-v1.0.int8.onnx` or `kokoro-v1.1-zh.fp16.onnx`) automatically pair with their base version's `voices-*.bin` file (falling back to any available `voices-*.bin` if an exact match is absent).

Download official Kokoro v1.1 and v1.0 models into `server/models/`:

```bash
mkdir -p ~/kokoread_workflow/koko-read/server/models
cd ~/kokoread_workflow/koko-read/server/models

# Kokoro v1.1 (Multilingual / English + Mandarin)
curl -fLO https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/kokoro-v1.1-zh.onnx
curl -fLO https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/voices-v1.1-zh.bin

# Kokoro v1.0 (54 English & international voices)
curl -fLO https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx
curl -fLO https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin
```

### Environment Variables

| Variable | Default | Description |
| :--- | :--- | :--- |
| `KOKOREAD_HOST` | `0.0.0.0` | Network interface bind address |
| `KOKOREAD_PORT` | `8881` | HTTP listen port (`8881` avoids TuiTTS on `8880`) |
| `TUITTS_SPEED_SCALE` | `0.88` | Natural audiobook speed multiplier (`clamp(speed * scale, 0.5, 2.0)`) |
| `KOKOREAD_PREGEN_COUNT` | `4` | Upcoming sentences (`3..5`) pre-generated asynchronously per request |
| `KOKOREAD_MODELS_DIR` | `server/models` | Directory scanned for `*.onnx` and `voices-*.bin` files |
| `KOKOREAD_DEFAULT_MODEL` | *(auto)* | Preferred default `model_id` (defaults to `kokoro-v1.1` / first model) |
| `KOKOREAD_DEFAULT_VOICE` | `af_maple` | Preferred default voice ID (falls back automatically per model) |
| `KOKORO_MODEL_PATH` | `models/kokoro-v1.1.onnx` | Explicit primary ONNX model path override |
| `KOKORO_VOICES_PATH` | `models/voices-v1.1.bin` | Explicit primary voices `.bin` path override |
| `KOKOREAD_STORAGE_DIR` | `server/storage` | Root directory for `books/`, `covers/`, `cache/`, and SQLite DB |

### Running, Testing & Verifying the Server

```bash
cd ~/kokoread_workflow/koko-read/server

# 1. Run automated test suite
./.venv/bin/pytest -v

# 2. Start Uvicorn on port 8881
./.venv/bin/uvicorn main:app --host 0.0.0.0 --port 8881
```

In a second terminal, verify live endpoints with `curl`:

```bash
curl -s http://127.0.0.1:8881/health
curl -s http://127.0.0.1:8881/models
curl -s "http://127.0.0.1:8881/voices?model=kokoro-v1.0"
```

### Optional: Fedora `systemd` User Service

To keep KokoRead running automatically in the background on Fedora:

```bash
mkdir -p ~/.config/systemd/user
cat << 'EOF' > ~/.config/systemd/user/kokoread.service
[Unit]
Description=KokoRead Multi-Model Audiobook & Karaoke Server (Port 8881)
After=network-online.target

[Service]
Type=simple
WorkingDirectory=%h/kokoread_workflow/koko-read/server
Environment="KOKOREAD_PORT=8881"
Environment="TUITTS_SPEED_SCALE=0.88"
Environment="KOKOREAD_PREGEN_COUNT=4"
ExecStart=%h/kokoread_workflow/koko-read/server/.venv/bin/uvicorn main:app --host 0.0.0.0 --port 8881
Restart=on-failure
RestartSec=3

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now kokoread.service
loginctl enable-linger "$USER"

# View live server logs anytime:
journalctl --user -u kokoread.service -f
```

---

## 3. Cloud APK Build Workflow (GitHub Actions — Trigger to Install)

Heavy Android Gradle builds run in the cloud via `.github/workflows/android-build.yml` rather than locally on Fedora.

1. **Push to GitHub (Automatic Trigger):**
   ```bash
   cd ~/kokoread_workflow/koko-read
   git remote add origin <your-github-repo-url>   # if not yet added
   git push -u origin main
   ```
   Every `push` automatically starts the **Android Debug APK** workflow.
2. **Manual Trigger (`workflow_dispatch`):**
   - Open your repository on GitHub -> click the **Actions** tab.
   - Select **Android Debug APK** in the left sidebar -> click **Run workflow** -> **Run workflow**.
3. **Download & Install the APK:**
   - Once the workflow run turns green, scroll to the **Artifacts** section at the bottom of the run summary page.
   - Download **`kokoread-app-debug-apk`** and unzip it to get `app-debug.apk`.
   - Copy `app-debug.apk` to your Android phone and tap to install, or install over USB/wireless ADB:
     ```bash
     adb install -r app-debug.apk
     ```

---

## 4. Tailscale Networking & Android App Usage Guide

### Connecting Over Tailscale

1. Ensure both your Fedora machine and Android phone are signed into the same **Tailscale** tailnet:
   ```bash
   # On Fedora: check your Tailscale 100.x.y.z IPv4 address
   tailscale ip -4
   ```
   If `firewalld` is active on Fedora, trust the `tailscale0` interface so your phone can reach port `8881`:
   ```bash
   sudo firewall-cmd --zone=trusted --add-interface=tailscale0 --permanent
   sudo firewall-cmd --reload
   ```
2. Open **KokoRead** on Android and go to the **Settings** tab:
   - The compiled default URL is `http://100.77.26.23:8881`.
   - If your Fedora host uses a different Tailscale IP or port, edit the **Server URL** field, tap **Test /health** to confirm connectivity and view discovered ONNX models, then tap **Save**. The URL is persisted in Jetpack DataStore immediately—no APK rebuild needed.

### Daily Reading & Listening Workflow

- **Import EPUB Books:** In the **Library** tab, tap the **`+`** button in the top bar (or **Import EPUB Book**) and pick any `.epub` file from Android storage. The server extracts cover art, chapters, headings, and clean sentences automatically.
- **Literata Typography & Karaoke Sync:** Tap a book to open the **Reader**:
  - Chapter headings (`is_heading == true`) render larger in **Literata Bold**, and clean vertical spacing separates paragraphs whenever `paragraph_id` increments.
  - Tap **Play** to stream narration; the active sentence highlights with smooth auto-scroll while individual words highlight in real time using `ExoPlayer.currentPosition` and exact server `duration_ms`.
  - Tap **any sentence** on the page to jump narration directly to that line.
- **Switch ONNX Models & Voices:** Tap the music/mixer button in the top-right (or the `<model> · <voice>` pill in the player bar) to open the Miuix **Model, Voice & Ambient Mixer** sheet:
  - Choose any discovered **Kokoro ONNX Model** (`GET /models`) and any **Voice** belonging to that model. Selections are saved per book and synced to the server.
  - Adjust **Narration Speed** (`0.60x–1.80x`) and **Literata Font Size** (`15–28 sp`).
- **Offline Auto-Caching:** Streamed `.opus` sentences are cached automatically on disk by Media3 `SimpleCache` (up to 512 MB LRU) for instant offline replay.
- **Ambient Sound Mixer:** Select `Gentle Rain`, `Warm Brown Noise`, or `Cozy Fireplace` and adjust the independent **Ambient Volume (`0%–50%`)** slider—ambient audio loops seamlessly and pauses/resumes automatically whenever narration pauses or resumes.

---

## 5. API Endpoints Reference

| Method & Path | Query / Body Parameters | Description |
| :--- | :--- | :--- |
| `GET /health` | — | Returns `{"status": "ok", "models_loaded": bool}`. |
| `GET /models` | — | Lists all discovered `*.onnx` models (`id`, `filename`, `voices_file`, `voice_count`, `voices`) and `default_model`. |
| `GET /voices` | `?model=<model_id\|all>` *(optional)* | Lists voice IDs and `default_voice` for the specified model (or default model). |
| `POST /books/upload` | `multipart/form-data` (`file`: `*.epub`) | Uploads & parses `.epub` metadata, cover image, chapters, `paragraph_id`, and `is_heading`. |
| `GET /books` | — | Lists all uploaded books with chapter summaries and last synced `{chapter_idx, sentence_idx, model, voice, speed}` progress. |
| `GET /books/{book_id}/cover` | — | Streams the extracted book cover image (`image/png`, `image/jpeg`, `image/webp`, `image/gif`). |
| `GET /books/{book_id}/chapters/{chapter_idx}` | `?model=...&voice=...` *(optional)* | Returns chapter sentences with `sentence_idx`, `paragraph_id`, `is_heading`, `text`, and `duration_ms`. |
| `GET /audio/{book_id}/{chapter_idx}/{sentence_idx}` | `?model=...&voice=...&speed=1.0` | Streams model-cached `.opus` audio (`audio/ogg`, `X-Audio-Duration-Ms`, `X-Audio-Model`) & pre-generates next 3–5 sentences. |
| `POST /progress` | JSON `{book_id, chapter_idx, sentence_idx, model?, voice?, speed?}` | Upserts reading/listening progress for a book. |

---

## 6. License

Licensed under the **Apache License, Version 2.0**. See [LICENSE](LICENSE) for full terms and conditions.

