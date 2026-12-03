# Third-Party Notices & Upstream Attributions

KokoRead is licensed under the **GNU Affero General Public License v3.0 or later (`AGPL-3.0-or-later`)** (see [LICENSE](LICENSE)).

This project incorporates, links to, or adapts algorithms from the following open-source projects:

---

## 1. Readest (`AGPL-3.0-or-later`)
- **Upstream Repository:** <https://github.com/readest/readest>
- **Copyright:** Copyright (c) Readest Contributors
- **License:** GNU Affero General Public License v3.0 (`AGPL-3.0-or-later`)
- **Attribution in KokoRead:**
  - `server/parsers/pdf_parser.py` adapts geometric PDF line-break and paragraph reassembly heuristics (`medianPitch`, `columnEdges`, CJK no-space joining, and soft/lowercase line-end de-hyphenation) from `apps/readest-app/src/utils/pdfText.ts`, alongside high-level reader appearance, contrast theme, and table-of-contents UX patterns.

---

## 2. PyMuPDF / MuPDF (`AGPL-3.0-or-later`)
- **Upstream Repository:** <https://github.com/pymupdf/PyMuPDF>
- **Copyright:** Copyright (c) Artifex Software, Inc.
- **License:** GNU Affero General Public License v3.0 (`AGPL-3.0-or-later`)
- **Usage in KokoRead:** Server-side PDF metadata, hierarchical outline (`TOC`), first-page thumbnail rendering, and structured span/line/bounding-box text extraction (`server/parsers/pdf_parser.py`).

---

## 3. EbookLib (`AGPL-3.0-or-later`)
- **Upstream Repository:** <https://github.com/aerkalov/ebooklib>
- **Copyright:** Copyright (c) 2013 Aleksandar Erkalović
- **License:** GNU Affero General Public License v3.0 or later (`AGPL-3.0-or-later`)
- **Usage in KokoRead:** Server-side EPUB2/EPUB3 archive, metadata, cover image, spine, and TOC parsing (`server/parsers/epub_parser.py`).

---

## 4. Phonemizer (`GPL-3.0-or-later`) & Kokoro ONNX (`MIT` / `Apache-2.0`)
- **Phonemizer:** <https://github.com/bootphon/phonemizer> — Copyright (c) Hadrien Titeux & Contributors (`GPL-3.0-or-later`)
- **kokoro-onnx:** <https://github.com/thewh1teagle/kokoro-onnx> — Copyright (c) thewh1teagle (`MIT`)
- **ONNX Runtime:** <https://github.com/microsoft/onnxruntime> — Copyright (c) Microsoft Corporation (`MIT`)
- **Usage in KokoRead:** Multi-model Kokoro ONNX text-to-speech synthesis (`server/tts/kokoro_engine.py`).

---

## 5. Additional Server Dependencies (`server/`)
- **FastAPI** (<https://github.com/fastapi/fastapi>) — `MIT`
- **Uvicorn** (<https://github.com/encode/uvicorn>) — `BSD-3-Clause`
- **BeautifulSoup4** (<https://www.crummy.com/software/BeautifulSoup/>) — `MIT`
- **lxml** (<https://lxml.de/>) — `BSD-3-Clause`
- **NumPy** (<https://numpy.org/>) — `BSD-3-Clause`
- **SoundFile** (<https://github.com/bastibe/python-soundfile>) — `BSD-3-Clause`
- **HTTPX** (<https://www.python-httpx.org/>) — `BSD-3-Clause`

---

## 6. Android Client Dependencies & Bundled Fonts (`app/`)
- **Miuix Compose (`top.yukonga.miuix.kmp`)** (<https://github.com/compose-miuix-ui/miuix>) — Copyright (c) compose-miuix-ui contributors (`Apache-2.0`)
- **Jetpack Compose Multiplatform, AndroidX Activity, Lifecycle, DataStore & Media3 (`ExoPlayer`)** — Copyright (c) The Android Open Source Project & JetBrains s.r.o. (`Apache-2.0`)
- **OkHttp** (<https://github.com/square/okhttp>) — Copyright (c) Square, Inc. (`Apache-2.0`)
- **Coil 3** (<https://github.com/coil-kt/coil>) — Copyright (c) Coil Contributors (`Apache-2.0`)
- **Literata Book Font (`literata_regular.ttf`, `literata_bold.ttf`)** (<https://github.com/googlefonts/literata>) — Copyright (c) Google LLC / TypeTogether (`SIL Open Font License 1.1`)
