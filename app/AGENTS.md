# KokoRead Android App (`app/`) — Agent Instructions

## 1. Documentation & MCP Rules
- **Context7 MCP Mandatory:** Before writing or modifying code involving Jetpack Compose, AndroidX Media3 (`ExoPlayer`, `MediaSessionService`, `SimpleCache`, `CacheDataSource`), Jetpack DataStore (`Preferences`), Kotlin Coroutines/Flow, Networking (`OkHttp`), or Image Loading (`Coil`), ALWAYS query Context7 MCP (`resolve-library-id` -> `query-docs`).
- **Local Miuix Source of Truth:** Inspect `../../miuix/docs` (or `../miuix/docs` from `koko-read/`) and `../../miuix/example` before using any UI component, theme token, or modifier.

## 2. UI Framework & Typography
- **Strict Ban on Material 3:** Do **NOT** add `androidx.compose.material3` to Gradle dependencies and do **NOT** import `androidx.compose.material3.*` anywhere in Kotlin source files.
- **Miuix Compose ONLY:** Build every screen exclusively with `top.yukonga.miuix.kmp.*` (`miuix-ui-android`, `miuix-preference-android`, `miuix-icons-android`):
  - Layout & Theme: `MiuixTheme`, `ThemeController`, `Scaffold`, `TopAppBar`, `SmallTopAppBar`, `Surface`, `Card`, `NavigationBar`
  - Controls & Sheets: `Button`, `TextButton`, `IconButton`, `TextField`, `Slider`, `LinearProgressIndicator`, `CircularProgressIndicator`, `OverlayBottomSheet` (`SuperBottomSheet`), `OverlayDropdownPreference`.
- **Dual Typography System:**
  - Keep `FontFamily.Default` for all Miuix UI controls (Library, Player controls, Bottom sheets, Settings).
  - Bundle open-source **Literata** (`res/font/literata_regular.ttf`, `res/font/literata_bold.ttf`) and define a dedicated `ReaderFontFamily` exclusively for Reader chapter headings (`is_heading == true`, bold & larger) and body paragraphs (vertical spacing inserted whenever `paragraph_id` changes).

## 3. Networking, Multi-Model Picker & Portable Server URL
- **Default Tailscale Server (Port `8881`):** Define `DEFAULT_SERVER_URL=http://100.77.26.23:8881` in `app/gradle.properties` exposed as `BuildConfig.DEFAULT_SERVER_URL`.
- **Runtime Override:** Persist server URL overrides, selected `model_id` (global & per-book), selected `voice` (global & per-book), playback speed, and ambient sound settings in **Jetpack DataStore (Preferences)**, with a Settings screen supporting live `GET /health` + `GET /models` connection testing.
- **Dynamic Multi-Model + Voice Picker:** Fetch `GET /models` to list all discovered ONNX models in the Miuix bottom sheet and Settings screen, dynamically scoping selectable voices to the chosen model and passing `?model=<model_id>&voice=<voice>&speed=<speed>` on audio stream URLs.
- **Cleartext HTTP:** Set `android:usesCleartextTraffic="true"` in `AndroidManifest.xml` for Tailscale HTTP traffic.

## 4. Media3 Playback, Caching, Karaoke & Ambient Audio
1. **Media3 `SimpleCache` & Background Session:**
   - Configure a singleton `SimpleCache` (`StandaloneDatabaseProvider` + `LeastRecentlyUsedCacheEvictor`) wrapped in `CacheDataSource.Factory` so streamed `.opus` sentence audio is cached automatically on disk.
   - Host narration playback inside a `MediaSessionService` (`PlaybackService`) queueing chapter sentences and syncing `{book_id, chapter_idx, sentence_idx, model, voice, speed}` via `POST /progress`.
2. **Karaoke Word-Level Interpolation:**
   - Tap any sentence to jump playback immediately to that sentence.
   - Highlight the active sentence with smooth auto-scroll (`LazyListState.animateScrollToItem`) and compute real-time word-level progress inside the active sentence using `ExoPlayer.currentPosition` and `duration_ms`.
3. **Ambient Background Sound Mixer:**
   - Secondary looping `ExoPlayer` playing bundled `.opus` loops from `res/raw/` (`ambient_rain.opus`, `ambient_brown_noise.opus`, `ambient_fireplace.opus`) with an independent volume slider (`0%–50%`), synchronized with main playback play/pause.

## 5. Build, CI & Debugging Rules
- **No Heavy Local Gradle Builds:** Do **NOT** run `./gradlew assembleDebug` locally on Fedora unless explicitly requested.
- **GitHub Actions APK Pipeline:** `.github/workflows/android-build.yml` runs `./gradlew assembleDebug` inside `app/` and uploads `app/app/build/outputs/apk/debug/app-debug.apk`.
- **Build Toolchain (pinned to Miuix `v0.9.4`):** Gradle `9.7.1`, AGP `9.4.1`, Kotlin `2.4.20`, JDK `21`, `compileSdk = 37` / `targetSdk = 37`. Miuix `0.9.4` and Compose `1.12.0` AAR metadata require `compileSdk >= 37` and AGP `>= 9.1.0`; do not downgrade.
- **AGP 9 Built-in Kotlin:** Do **NOT** apply `org.jetbrains.kotlin.android` in `:app` (AGP 9.x compiles Kotlin itself). The root `app/build.gradle.kts` declares `org.jetbrains.kotlin.jvm` with `apply false` only to put KGP on the classpath for the Compose/Serialization compiler plugins.
- **Device Log Inspection:** Inspect connected Android device errors via `adb logcat -d *:E`.
