# KokoRead Android App (`app/`) — Agent Instructions

## 1. License, Documentation & MCP Rules
- **License:** **GNU AGPL-3.0-or-later** (`// SPDX-License-Identifier: AGPL-3.0-or-later` on every `.kt` and `.kts` file).
- **Context7 MCP Mandatory:** Before writing or modifying code involving Jetpack Compose, AndroidX Media3 (`ExoPlayer`, `MediaSessionService`, `SimpleCache`, `CacheDataSource`), Jetpack DataStore (`Preferences`), Kotlin Coroutines/Flow, Networking (`OkHttp`), or Image Loading (`Coil`), ALWAYS query Context7 MCP (`resolve-library-id` -> `query-docs`).
- **Local Miuix Source of Truth:** Inspect `../../miuix/docs` (or `../miuix/docs` from `koko-read/`) and `../../miuix/example` (pinned to `v0.9.4`) before using any UI component, theme token, or modifier.

## 2. UI Framework, Themes & Typography
- **Strict Ban on Material 3:** Do **NOT** add `androidx.compose.material3` to Gradle dependencies and do **NOT** import `androidx.compose.material3.*` anywhere in Kotlin source files.
- **Miuix Compose ONLY:** Build every screen exclusively with `top.yukonga.miuix.kmp.*` (`miuix-ui-android`, `miuix-preference-android`, `miuix-icons-android`):
  - Layout & Theme: `MiuixTheme`, `ThemeController`, `Scaffold`, `TopAppBar`, `SmallTopAppBar`, `Surface`, `Card`, `NavigationBar`, `TabRow`.
  - Controls & Sheets: `Button`, `TextButton`, `IconButton`, `TextField`, `Slider`, `LinearProgressIndicator`, `CircularProgressIndicator`, `OverlayBottomSheet` (`SuperBottomSheet`), `OverlayDropdownPreference`.
- **Reader Ergonomics & Dual Typography System:**
  - Keep `FontFamily.Default` for all Miuix UI controls (Library, Undo bar, Player controls, Bottom sheets, Settings).
  - Bundle open-source **Literata** (`res/font/literata_regular.ttf`, `res/font/literata_bold.ttf`) exclusively for Reader headings (`heading_level` `1..6` scaled in **Literata Bold**) and body paragraphs (`Literata Regular`, with character-aligned `Bold` and `Italic` `AnnotatedString` spans and indented `Blockquote` callouts).
  - Render inline EPUB chapter illustrations seamlessly between paragraphs via **Coil 3** (`AsyncImage` hitting `/books/{book_id}/assets/{asset_path}`).
  - For `.pdf` books, provide a **Hybrid PDF Mode** toggle (`Text Mode` vs `Original Page` pinch-to-zoom viewer hitting `/books/{book_id}/pages/{page_num}/render`, synced automatically to the active sentence's `page_num`).
  - Provide the **Reader Appearance (`MiuixIcons.Theme`)** bottom sheet with contrast themes (`Auto`, `Light`, `Sepia`, `Tokyo Night`), **Font Size** (`14–30 sp`), **Line Height** (`1.25x–2.10x`), and **Paragraph Spacing** (`4–32 dp`) persisted in DataStore, plus hierarchical **TOC Quick-Jump** (`toc_level`) and whole-book percentage progress.

## 3. Book Import (`.epub` & `.pdf`), Optimistic Delete & 5-Second Miuix Undo
- **Unified Import:** Support picking and uploading both `.epub` (`application/epub+zip`) and `.pdf` (`application/pdf`) documents via `POST /books/upload`, displaying `EPUB` / `PDF` format badges in the Library.
- **Optimistic Delete + 5s Undo Flow:**
  - Deleting a book from `ReaderScreen` or `LibraryScreen` immediately stops narration playback (if active), navigates back to `LibraryScreen`, removes the book from visible state, and shows a floating **5-second Miuix Undo bar** (`Card` + `Text` + `Button("Undo")`, zero Material 3 `Snackbar`).
  - Tapping **Undo** within 5 seconds cancels the job and restores the book without calling the server.
  - When the 5-second countdown completes, call `DELETE /books/{book_id}` and evict cached `.opus` audio for `book_id` via `MediaCacheSingleton.evictBookAudio()`.

## 4. Networking, Media3 Playback, Caching & Ambient Audio
- **Default Tailscale Server (Port `8881`):** `DEFAULT_SERVER_URL=http://100.77.26.23:8881` in `app/gradle.properties` (`BuildConfig.DEFAULT_SERVER_URL`), overridable at runtime in DataStore.
- **Media3 `SimpleCache` & Karaoke Sync:** Singleton 512 MB `SimpleCache` (`PlaybackService`), word-level karaoke highlighting via `ExoPlayer.currentPosition` + `duration_ms`, and synchronized secondary ambient `.opus` loop player (`0%–50%` volume).

## 5. Build, CI & Debugging Rules
- **No Heavy Local Gradle Builds:** Do **NOT** run `./gradlew assembleDebug` locally on Fedora unless explicitly requested.
- **GitHub Actions APK Pipeline:** `.github/workflows/android-build.yml` runs `./gradlew assembleDebug` inside `app/` and uploads `app/app/build/outputs/apk/debug/app-debug.apk`.
- **Build Toolchain (pinned to Miuix `v0.9.4`):** Gradle `9.7.1`, AGP `9.4.1`, Kotlin `2.4.20`, JDK `21`, `compileSdk = 37` / `targetSdk = 37`. Do **NOT** apply `org.jetbrains.kotlin.android` in `:app`.
