// SPDX-License-Identifier: AGPL-3.0-or-later
package io.kokoread.app.ui

import android.app.Application
import android.content.ComponentName
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.provider.OpenableColumns
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.Player
import androidx.media3.session.MediaController
import androidx.media3.session.SessionToken
import com.google.common.util.concurrent.ListenableFuture
import io.kokoread.app.KokoReadApp
import io.kokoread.app.data.AppSettings
import io.kokoread.app.data.BookItemDto
import io.kokoread.app.data.ChapterDetailDto
import io.kokoread.app.data.ModelInfoDto
import io.kokoread.app.data.ProgressSyncRequest
import io.kokoread.app.data.normalizeServerUrl
import io.kokoread.app.player.AmbientTrack
import io.kokoread.app.player.MediaCacheSingleton
import io.kokoread.app.player.PlaybackService
import io.kokoread.app.ui.theme.ReaderThemeMode
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.Locale

enum class MainTab {
    LIBRARY,
    SETTINGS,
}

const val UNDO_DELETE_TIMEOUT_MS = 5_000L

private val DEFAULT_FALLBACK_VOICES = listOf(
    "af_maple",
    "af_heart",
    "af_bella",
    "af_sarah",
    "af_sol",
    "am_adam",
    "am_michael",
    "bf_emma",
    "bf_vale",
    "bm_george",
)

data class KokoUiState(
    val selectedTab: MainTab = MainTab.LIBRARY,
    val isReaderVisible: Boolean = false,
    val books: List<BookItemDto> = emptyList(),
    val isLoadingLibrary: Boolean = false,
    val isUploadingBook: Boolean = false,
    val availableModels: List<ModelInfoDto> = emptyList(),
    val serverDefaultModel: String = "kokoro-v1.1",
    val availableVoices: List<String> = DEFAULT_FALLBACK_VOICES,
    val serverDefaultVoice: String = "af_maple",
    val modelsLoaded: Boolean? = null,
    val isTestingConnection: Boolean = false,
    val connectionTestMessage: String? = null,
    val connectionTestSuccess: Boolean? = null,
    val errorMessage: String? = null,
    val statusMessage: String? = null,
    val activeBook: BookItemDto? = null,
    val activeChapter: ChapterDetailDto? = null,
    val isLoadingChapter: Boolean = false,
    val activeChapterIdx: Int = 0,
    val activeSentenceIdx: Int = 0,
    val activeModel: String = "kokoro-v1.1",
    val activeVoice: String = "af_maple",
    val isPlaying: Boolean = false,
    val isBuffering: Boolean = false,
    val currentPositionMs: Long = 0L,
    val currentDurationMs: Long = 0L,
    val pendingDeleteBook: BookItemDto? = null,
) {
    fun voicesForModel(modelId: String?): List<String> {
        if (!modelId.isNullOrBlank()) {
            val found = availableModels.firstOrNull { it.id == modelId }
            if (found != null && found.voices.isNotEmpty()) {
                return found.voices
            }
        }
        return availableVoices
    }

    fun pickCompatibleVoice(modelId: String?, preferredVoice: String?): String {
        val pool = voicesForModel(modelId)
        if (pool.isEmpty()) return preferredVoice ?: "af_maple"
        if (!preferredVoice.isNullOrBlank() && preferredVoice in pool) {
            return preferredVoice
        }
        for (candidate in listOf("af_maple", "af_heart", "af_sol", "bf_vale", "af_bella", "af_sarah")) {
            if (candidate in pool) return candidate
        }
        return pool.firstOrNull {
            it.startsWith("af_") || it.startsWith("am_") || it.startsWith("bf_") || it.startsWith("bm_")
        } ?: pool.first()
    }
}

private data class PendingDeleteSession(
    val book: BookItemDto,
    val originalIndex: Int,
    val wasActiveBook: Boolean,
    val previousChapter: ChapterDetailDto?,
    val previousChapterIdx: Int,
    val previousSentenceIdx: Int,
    val previousModel: String,
    val previousVoice: String,
)

class MainViewModel(application: Application) : AndroidViewModel(application) {

    private val kokoApp: KokoReadApp = application as KokoReadApp
    private val api = kokoApp.api
    private val settingsRepo = kokoApp.settingsRepository
    private val cleanupScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    val settingsState: StateFlow<AppSettings> = settingsRepo.settingsFlow.stateIn(
        scope = viewModelScope,
        started = SharingStarted.Eagerly,
        initialValue = AppSettings(),
    )

    private val _uiState = MutableStateFlow(KokoUiState())
    val uiState: StateFlow<KokoUiState> = _uiState.asStateFlow()

    private var controllerFuture: ListenableFuture<MediaController>? = null
    private var mediaController: MediaController? = null
    private var karaokeTickerJob: Job? = null
    private var chapterLoadJob: Job? = null
    private var pendingDeleteSession: PendingDeleteSession? = null
    private var pendingDeleteJob: Job? = null

    private var loadedPlaylistSignature: String? = null

    private val playerListener = object : Player.Listener {
        override fun onIsPlayingChanged(isPlaying: Boolean) {
            _uiState.update { it.copy(isPlaying = isPlaying) }
            if (isPlaying) {
                startKaraokePositionTicker()
            } else {
                stopKaraokePositionTicker()
                updatePositionOnce()
                persistCurrentProgressAsync()
            }
        }

        override fun onPlaybackStateChanged(playbackState: Int) {
            val buffering = playbackState == Player.STATE_BUFFERING
            _uiState.update { it.copy(isBuffering = buffering) }
            updatePositionOnce()

            if (playbackState == Player.STATE_ENDED) {
                val book = _uiState.value.activeBook
                val nextChapter = _uiState.value.activeChapterIdx + 1
                if (book != null && nextChapter < book.chapterCount) {
                    loadChapter(
                        book = book,
                        chapterIdx = nextChapter,
                        startSentenceIdx = 0,
                        autoPlay = true,
                    )
                }
            }
        }

        override fun onMediaItemTransition(mediaItem: MediaItem?, reason: Int) {
            val controller = mediaController ?: return
            val idx = controller.currentMediaItemIndex
            if (idx >= 0 && _uiState.value.activeBook != null) {
                _uiState.update {
                    it.copy(
                        activeSentenceIdx = idx,
                        currentPositionMs = 0L,
                        currentDurationMs = it.activeChapter?.sentences?.getOrNull(idx)?.durationMs ?: 0L,
                    )
                }
                persistCurrentProgressAsync()
                refreshActiveChapterDurationsSilently()
            }
        }
    }

    init {
        connectMediaSessionController()
        viewModelScope.launch {
            val initial = settingsRepo.settingsFlow.first()
            refreshServerModelsVoicesAndLibrary(initial.serverUrl)
        }
    }

    private fun connectMediaSessionController() {
        val token = SessionToken(kokoApp, ComponentName(kokoApp, PlaybackService::class.java))
        val future = MediaController.Builder(kokoApp, token).buildAsync()
        controllerFuture = future
        future.addListener(
            {
                runCatching { future.get() }.onSuccess { controller ->
                    mediaController = controller
                    controller.addListener(playerListener)
                    _uiState.update {
                        it.copy(
                            isPlaying = controller.isPlaying,
                            isBuffering = controller.playbackState == Player.STATE_BUFFERING,
                        )
                    }
                    if (controller.isPlaying) {
                        startKaraokePositionTicker()
                    }
                }
            },
            { runnable -> Handler(Looper.getMainLooper()).post(runnable) },
        )
    }

    private fun startKaraokePositionTicker() {
        if (karaokeTickerJob?.isActive == true) return
        karaokeTickerJob = viewModelScope.launch {
            while (isActive) {
                updatePositionOnce()
                delay(28L)
            }
        }
    }

    private fun stopKaraokePositionTicker() {
        karaokeTickerJob?.cancel()
        karaokeTickerJob = null
    }

    private fun updatePositionOnce() {
        val controller = mediaController ?: return
        val pos = controller.currentPosition.coerceAtLeast(0L)
        val rawDur = controller.duration
        val activeSentence = _uiState.value.activeChapter
            ?.sentences
            ?.getOrNull(_uiState.value.activeSentenceIdx)
        val serverDur = activeSentence?.durationMs ?: 0L
        val resolvedDur = when {
            serverDur > 0L -> serverDur
            rawDur != C.TIME_UNSET && rawDur > 0L -> rawDur
            else -> 0L
        }
        _uiState.update {
            it.copy(
                currentPositionMs = pos,
                currentDurationMs = resolvedDur,
            )
        }
    }

    fun selectTab(tab: MainTab) {
        _uiState.update { it.copy(selectedTab = tab, isReaderVisible = false) }
    }

    fun openReaderScreen() {
        if (_uiState.value.activeBook != null) {
            _uiState.update { it.copy(isReaderVisible = true) }
        }
    }

    fun closeReaderScreen() {
        persistCurrentProgressAsync()
        _uiState.update { it.copy(isReaderVisible = false) }
        refreshLibrary()
    }

    fun refreshLibrary() {
        viewModelScope.launch {
            refreshServerModelsVoicesAndLibrary(settingsState.value.serverUrl)
        }
    }

    private suspend fun refreshServerModelsVoicesAndLibrary(serverUrl: String) {
        _uiState.update { it.copy(isLoadingLibrary = true, errorMessage = null) }

        api.checkHealth(serverUrl).onSuccess { health ->
            _uiState.update { it.copy(modelsLoaded = health.modelsLoaded) }
        }

        api.fetchModels(serverUrl).onSuccess { modelsResp ->
            if (modelsResp.models.isNotEmpty()) {
                val defModel = modelsResp.defaultModel ?: modelsResp.models.first().id
                val defModelVoices = modelsResp.models
                    .firstOrNull { it.id == defModel }
                    ?.voices
                    ?.takeIf { it.isNotEmpty() }
                _uiState.update { state ->
                    val nextModel = if (modelsResp.models.any { it.id == state.activeModel }) {
                        state.activeModel
                    } else {
                        defModel
                    }
                    state.copy(
                        availableModels = modelsResp.models,
                        serverDefaultModel = defModel,
                        activeModel = nextModel,
                        availableVoices = defModelVoices ?: state.availableVoices,
                    )
                }
            }
        }

        api.fetchVoices(serverUrl, _uiState.value.serverDefaultModel).onSuccess { voicesResp ->
            if (voicesResp.voices.isNotEmpty()) {
                _uiState.update {
                    it.copy(
                        availableVoices = voicesResp.voices,
                        serverDefaultVoice = voicesResp.defaultVoice,
                    )
                }
            }
        }

        api.fetchBooks(serverUrl)
            .onSuccess { fetchedBooks ->
                _uiState.update { state ->
                    val hiddenId = pendingDeleteSession?.book?.bookId
                    val visibleBooks = if (hiddenId != null) {
                        fetchedBooks.filterNot { it.bookId == hiddenId }
                    } else {
                        fetchedBooks
                    }
                    val updatedActive = state.activeBook?.let { current ->
                        visibleBooks.firstOrNull { it.bookId == current.bookId }
                    }
                    state.copy(
                        books = visibleBooks,
                        activeBook = updatedActive,
                        isLoadingLibrary = false,
                    )
                }
            }
            .onFailure { err ->
                _uiState.update {
                    it.copy(
                        isLoadingLibrary = false,
                        errorMessage = "Could not reach server ($serverUrl): ${err.message}",
                    )
                }
            }
    }

    fun uploadBookUri(uri: Uri) {
        viewModelScope.launch {
            _uiState.update {
                it.copy(
                    isUploadingBook = true,
                    errorMessage = null,
                    statusMessage = "Reading & uploading book (.epub / .pdf)…",
                )
            }

            val fileReadResult = withContext(Dispatchers.IO) {
                runCatching {
                    val resolver = kokoApp.contentResolver
                    var displayName = ""
                    resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
                        ?.use { cursor ->
                            if (cursor.moveToFirst()) {
                                val idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                                if (idx >= 0) {
                                    val candidate = cursor.getString(idx)
                                    if (!candidate.isNullOrBlank()) {
                                        displayName = candidate
                                    }
                                }
                            }
                        }
                    if (displayName.isBlank()) {
                        val mime = resolver.getType(uri)?.lowercase(Locale.ROOT).orEmpty()
                        displayName = if ("pdf" in mime) "document.pdf" else "book.epub"
                    }
                    val bytes = resolver.openInputStream(uri)?.use { it.readBytes() }
                        ?: error("Unable to open selected file stream.")
                    displayName to bytes
                }
            }

            fileReadResult.onFailure { err ->
                _uiState.update {
                    it.copy(
                        isUploadingBook = false,
                        statusMessage = null,
                        errorMessage = "Failed to read selected file: ${err.message}",
                    )
                }
                return@launch
            }

            val (fileName, bytes) = fileReadResult.getOrThrow()
            val baseUrl = settingsState.value.serverUrl
            api.uploadBook(baseUrl, fileName, bytes)
                .onSuccess { uploaded ->
                    val fmtBadge = uploaded.format.uppercase(Locale.ROOT)
                    _uiState.update {
                        it.copy(
                            isUploadingBook = false,
                            statusMessage = "Imported $fmtBadge \"${uploaded.title}\" (${uploaded.chapterCount} chapters)",
                        )
                    }
                    refreshServerModelsVoicesAndLibrary(baseUrl)
                }
                .onFailure { err ->
                    _uiState.update {
                        it.copy(
                            isUploadingBook = false,
                            statusMessage = null,
                            errorMessage = err.message ?: "Book upload failed.",
                        )
                    }
                }
        }
    }

    fun uploadEpubUri(uri: Uri) = uploadBookUri(uri)

    /**
     * Optimistic delete with 5-second Miuix Undo bar:
     * 1. Stops narration immediately if [book] is currently loaded.
     * 2. Navigates out of ReaderScreen back to LibraryScreen and hides [book] from the list.
     * 3. Starts a 5-second coroutine countdown before calling `DELETE /books/{book_id}` & evicting Media3 cache.
     */
    fun requestDeleteBook(book: BookItemDto) {
        // If another book was already awaiting deletion, finalize that deletion immediately.
        pendingDeleteSession?.let { previous ->
            if (previous.book.bookId != book.bookId) {
                pendingDeleteJob?.cancel()
                pendingDeleteJob = null
                pendingDeleteSession = null
                val previousBook = previous.book
                viewModelScope.launch {
                    commitServerAndCacheDelete(previousBook, restoreOnError = false)
                }
            } else {
                return
            }
        }

        val snapshot = _uiState.value
        val wasActive = snapshot.activeBook?.bookId == book.bookId
        val originalIdx = snapshot.books.indexOfFirst { it.bookId == book.bookId }.coerceAtLeast(0)

        if (wasActive) {
            stopKaraokePositionTicker()
            chapterLoadJob?.cancel()
            chapterLoadJob = null
            loadedPlaylistSignature = null
            mediaController?.let { controller ->
                controller.pause()
                controller.stop()
                controller.clearMediaItems()
            }
        }

        val session = PendingDeleteSession(
            book = book,
            originalIndex = originalIdx,
            wasActiveBook = wasActive,
            previousChapter = if (wasActive) snapshot.activeChapter else null,
            previousChapterIdx = snapshot.activeChapterIdx,
            previousSentenceIdx = snapshot.activeSentenceIdx,
            previousModel = snapshot.activeModel,
            previousVoice = snapshot.activeVoice,
        )
        pendingDeleteSession = session

        _uiState.update { state ->
            state.copy(
                books = state.books.filterNot { it.bookId == book.bookId },
                isReaderVisible = if (wasActive) false else state.isReaderVisible,
                selectedTab = if (wasActive) MainTab.LIBRARY else state.selectedTab,
                activeBook = if (wasActive) null else state.activeBook,
                activeChapter = if (wasActive) null else state.activeChapter,
                isLoadingChapter = if (wasActive) false else state.isLoadingChapter,
                isPlaying = if (wasActive) false else state.isPlaying,
                isBuffering = if (wasActive) false else state.isBuffering,
                currentPositionMs = if (wasActive) 0L else state.currentPositionMs,
                currentDurationMs = if (wasActive) 0L else state.currentDurationMs,
                pendingDeleteBook = book,
                errorMessage = null,
            )
        }

        pendingDeleteJob?.cancel()
        pendingDeleteJob = viewModelScope.launch {
            delay(UNDO_DELETE_TIMEOUT_MS)
            val confirmed = pendingDeleteSession
            if (confirmed != null && confirmed.book.bookId == book.bookId) {
                pendingDeleteSession = null
                pendingDeleteJob = null
                _uiState.update { current ->
                    if (current.pendingDeleteBook?.bookId == book.bookId) {
                        current.copy(pendingDeleteBook = null)
                    } else {
                        current
                    }
                }
                commitServerAndCacheDelete(confirmed.book, restoreOnError = true, fallbackIndex = confirmed.originalIndex)
            }
        }
    }

    fun undoPendingDelete() {
        val session = pendingDeleteSession ?: return
        pendingDeleteJob?.cancel()
        pendingDeleteJob = null
        pendingDeleteSession = null

        _uiState.update { state ->
            val currentList = state.books.filterNot { it.bookId == session.book.bookId }.toMutableList()
            val insertAt = session.originalIndex.coerceIn(0, currentList.size)
            currentList.add(insertAt, session.book)

            val shouldRestoreActive = session.wasActiveBook && state.activeBook == null
            state.copy(
                books = currentList,
                pendingDeleteBook = null,
                activeBook = if (shouldRestoreActive) session.book else state.activeBook,
                activeChapter = if (shouldRestoreActive) session.previousChapter else state.activeChapter,
                activeChapterIdx = if (shouldRestoreActive) session.previousChapterIdx else state.activeChapterIdx,
                activeSentenceIdx = if (shouldRestoreActive) session.previousSentenceIdx else state.activeSentenceIdx,
                activeModel = if (shouldRestoreActive) session.previousModel else state.activeModel,
                activeVoice = if (shouldRestoreActive) session.previousVoice else state.activeVoice,
            )
        }
    }

    private suspend fun commitServerAndCacheDelete(
        book: BookItemDto,
        restoreOnError: Boolean,
        fallbackIndex: Int = 0,
    ) {
        val baseUrl = settingsState.value.serverUrl
        api.deleteBook(baseUrl, book.bookId)
            .onSuccess {
                MediaCacheSingleton.evictBookAudio(kokoApp, book.bookId)
                settingsRepo.clearBookPreferences(book.bookId)
            }
            .onFailure { err ->
                if (restoreOnError) {
                    _uiState.update { state ->
                        val restored = state.books.filterNot { it.bookId == book.bookId }.toMutableList()
                        restored.add(fallbackIndex.coerceIn(0, restored.size), book)
                        state.copy(
                            books = restored,
                            errorMessage = "Could not delete \"${book.title}\": ${err.message}",
                        )
                    }
                }
            }
    }

    fun openBook(book: BookItemDto, autoPlay: Boolean = false) {
        val settings = settingsState.value
        val stateSnapshot = _uiState.value
        val candidateModel = settings.modelForBook(
            bookId = book.bookId,
            fallbackModel = book.progress.model ?: stateSnapshot.serverDefaultModel,
        )
        val resolvedModel = if (
            stateSnapshot.availableModels.isEmpty() ||
            stateSnapshot.availableModels.any { it.id == candidateModel }
        ) {
            candidateModel
        } else {
            stateSnapshot.serverDefaultModel
        }
        val rawVoice = settings.voiceForBook(book.bookId, book.progress.voice.ifBlank { null })
        val resolvedVoice = stateSnapshot.pickCompatibleVoice(resolvedModel, rawVoice)

        val startCh = book.progress.chapterIdx.coerceIn(0, (book.chapterCount - 1).coerceAtLeast(0))
        val startSent = book.progress.sentenceIdx.coerceAtLeast(0)

        _uiState.update {
            it.copy(
                activeBook = book,
                activeModel = resolvedModel,
                activeVoice = resolvedVoice,
                isReaderVisible = true,
                errorMessage = null,
            )
        }
        loadChapter(
            book = book,
            chapterIdx = startCh,
            startSentenceIdx = startSent,
            autoPlay = autoPlay,
        )
    }

    fun loadChapter(
        book: BookItemDto,
        chapterIdx: Int,
        startSentenceIdx: Int = 0,
        autoPlay: Boolean = false,
    ) {
        chapterLoadJob?.cancel()
        chapterLoadJob = viewModelScope.launch {
            val settings = settingsState.value
            val stateSnap = _uiState.value
            val modelId = settings.modelForBook(book.bookId, stateSnap.activeModel)
            val voice = stateSnap.pickCompatibleVoice(
                modelId,
                settings.voiceForBook(book.bookId, stateSnap.activeVoice),
            )
            _uiState.update {
                it.copy(
                    activeBook = book,
                    activeChapterIdx = chapterIdx,
                    activeSentenceIdx = startSentenceIdx,
                    activeModel = modelId,
                    activeVoice = voice,
                    isLoadingChapter = true,
                    errorMessage = null,
                )
            }

            api.fetchChapter(
                baseUrl = settings.serverUrl,
                bookId = book.bookId,
                chapterIdx = chapterIdx,
                modelId = modelId,
                voice = voice,
            ).onSuccess { chapter ->
                val clampedSentence = startSentenceIdx.coerceIn(
                    0,
                    (chapter.sentences.size - 1).coerceAtLeast(0),
                )
                _uiState.update {
                    it.copy(
                        activeChapter = chapter,
                        activeChapterIdx = chapter.chapterIdx,
                        activeSentenceIdx = clampedSentence,
                        isLoadingChapter = false,
                        currentPositionMs = 0L,
                        currentDurationMs = chapter.sentences.getOrNull(clampedSentence)?.durationMs ?: 0L,
                    )
                }
                prepareChapterPlaylistInPlayer(
                    book = book,
                    chapter = chapter,
                    modelId = modelId,
                    voice = voice,
                    speed = settings.playbackSpeed,
                    startSentenceIdx = clampedSentence,
                    playImmediately = autoPlay,
                )
                persistCurrentProgressAsync()
            }.onFailure { err ->
                _uiState.update {
                    it.copy(
                        isLoadingChapter = false,
                        errorMessage = "Failed to load chapter: ${err.message}",
                    )
                }
            }
        }
    }

    private fun playlistSignature(
        baseUrl: String,
        bookId: String,
        chapterIdx: Int,
        modelId: String,
        voice: String,
        speed: Float,
    ): String {
        val formattedSpeed = String.format(Locale.US, "%.2f", speed)
        return "$baseUrl|$bookId|$chapterIdx|$modelId|$voice|$formattedSpeed"
    }

    private fun prepareChapterPlaylistInPlayer(
        book: BookItemDto,
        chapter: ChapterDetailDto,
        modelId: String,
        voice: String,
        speed: Float,
        startSentenceIdx: Int,
        playImmediately: Boolean,
    ) {
        val controller = mediaController ?: return
        if (chapter.sentences.isEmpty()) return

        val baseUrl = settingsState.value.serverUrl
        val signature = playlistSignature(
            baseUrl = baseUrl,
            bookId = book.bookId,
            chapterIdx = chapter.chapterIdx,
            modelId = modelId,
            voice = voice,
            speed = speed,
        )
        val artworkUri = api.buildCoverUrl(baseUrl, book.coverUrl)?.let(Uri::parse)

        val items = chapter.sentences.map { sentence ->
            val audioUrl = api.buildSentenceAudioUrl(
                baseUrl = baseUrl,
                bookId = book.bookId,
                chapterIdx = chapter.chapterIdx,
                sentenceIdx = sentence.sentenceIdx,
                modelId = modelId,
                voice = voice,
                speed = speed,
            )
            val metadata = MediaMetadata.Builder()
                .setTitle("${book.title} · ${chapter.title}")
                .setArtist("${book.author} ($modelId · $voice)")
                .setSubtitle(sentence.text)
                .setArtworkUri(artworkUri)
                .build()

            MediaItem.Builder()
                .setMediaId("${book.bookId}:${chapter.chapterIdx}:${sentence.sentenceIdx}:$modelId:$voice")
                .setUri(audioUrl)
                .setMediaMetadata(metadata)
                .build()
        }

        loadedPlaylistSignature = signature
        controller.setMediaItems(items, startSentenceIdx.coerceIn(0, items.lastIndex), 0L)
        controller.prepare()
        if (playImmediately) {
            controller.play()
        } else {
            controller.pause()
        }
    }

    private fun refreshActiveChapterDurationsSilently() {
        val state = _uiState.value
        val book = state.activeBook ?: return
        val chapterIdx = state.activeChapterIdx
        val modelId = state.activeModel
        val voice = state.activeVoice
        val baseUrl = settingsState.value.serverUrl

        viewModelScope.launch {
            api.fetchChapter(baseUrl, book.bookId, chapterIdx, modelId, voice).onSuccess { refreshed ->
                _uiState.update { current ->
                    if (
                        current.activeBook?.bookId == book.bookId &&
                        current.activeChapterIdx == chapterIdx
                    ) {
                        current.copy(activeChapter = refreshed)
                    } else {
                        current
                    }
                }
            }
        }
    }

    fun jumpToSentence(sentenceIdx: Int, autoPlay: Boolean = true) {
        val state = _uiState.value
        val book = state.activeBook ?: return
        val chapter = state.activeChapter ?: return
        if (sentenceIdx !in chapter.sentences.indices) return

        _uiState.update {
            it.copy(
                activeSentenceIdx = sentenceIdx,
                currentPositionMs = 0L,
                currentDurationMs = chapter.sentences[sentenceIdx].durationMs ?: 0L,
            )
        }

        val controller = mediaController
        val settings = settingsState.value
        val expectedSig = playlistSignature(
            baseUrl = settings.serverUrl,
            bookId = book.bookId,
            chapterIdx = chapter.chapterIdx,
            modelId = state.activeModel,
            voice = state.activeVoice,
            speed = settings.playbackSpeed,
        )

        if (controller != null && loadedPlaylistSignature == expectedSig && controller.mediaItemCount == chapter.sentences.size) {
            controller.seekToDefaultPosition(sentenceIdx)
            if (autoPlay) {
                controller.play()
            }
        } else {
            prepareChapterPlaylistInPlayer(
                book = book,
                chapter = chapter,
                modelId = state.activeModel,
                voice = state.activeVoice,
                speed = settings.playbackSpeed,
                startSentenceIdx = sentenceIdx,
                playImmediately = autoPlay,
            )
        }
        persistCurrentProgressAsync()
    }

    fun togglePlayPause() {
        val controller = mediaController ?: return
        val state = _uiState.value
        val book = state.activeBook ?: return
        val chapter = state.activeChapter ?: return

        if (controller.isPlaying) {
            controller.pause()
        } else {
            if (controller.mediaItemCount == 0) {
                prepareChapterPlaylistInPlayer(
                    book = book,
                    chapter = chapter,
                    modelId = state.activeModel,
                    voice = state.activeVoice,
                    speed = settingsState.value.playbackSpeed,
                    startSentenceIdx = state.activeSentenceIdx,
                    playImmediately = true,
                )
            } else {
                if (controller.playbackState == Player.STATE_ENDED) {
                    controller.seekToDefaultPosition(state.activeSentenceIdx)
                }
                controller.play()
            }
        }
    }

    fun stepSentence(delta: Int) {
        val chapter = _uiState.value.activeChapter ?: return
        val nextIdx = (_uiState.value.activeSentenceIdx + delta)
            .coerceIn(0, (chapter.sentences.size - 1).coerceAtLeast(0))
        jumpToSentence(nextIdx, autoPlay = _uiState.value.isPlaying)
    }

    fun stepChapter(delta: Int) {
        val book = _uiState.value.activeBook ?: return
        val target = (_uiState.value.activeChapterIdx + delta)
        if (target in 0 until book.chapterCount) {
            loadChapter(
                book = book,
                chapterIdx = target,
                startSentenceIdx = 0,
                autoPlay = _uiState.value.isPlaying,
            )
        }
    }

    fun selectModelForActiveBook(modelId: String) {
        val stateSnap = _uiState.value
        val book = stateSnap.activeBook
        val wasPlaying = stateSnap.isPlaying
        val compatibleVoice = stateSnap.pickCompatibleVoice(modelId, stateSnap.activeVoice)

        viewModelScope.launch {
            if (book != null) {
                settingsRepo.setBookModelAndVoice(book.bookId, modelId, compatibleVoice)
                _uiState.update {
                    it.copy(activeModel = modelId, activeVoice = compatibleVoice)
                }
                val chapter = _uiState.value.activeChapter
                if (chapter != null) {
                    prepareChapterPlaylistInPlayer(
                        book = book,
                        chapter = chapter,
                        modelId = modelId,
                        voice = compatibleVoice,
                        speed = settingsState.value.playbackSpeed,
                        startSentenceIdx = _uiState.value.activeSentenceIdx,
                        playImmediately = wasPlaying,
                    )
                    persistCurrentProgressAsync()
                    refreshActiveChapterDurationsSilently()
                }
            } else {
                settingsRepo.setDefaultModelAndVoice(modelId, compatibleVoice)
            }
        }
    }

    fun selectVoiceForActiveBook(voice: String) {
        val stateSnap = _uiState.value
        val book = stateSnap.activeBook
        val wasPlaying = stateSnap.isPlaying
        val modelId = stateSnap.activeModel

        viewModelScope.launch {
            if (book != null) {
                settingsRepo.setBookModelAndVoice(book.bookId, modelId, voice)
                _uiState.update { it.copy(activeVoice = voice) }
                val chapter = _uiState.value.activeChapter
                if (chapter != null) {
                    prepareChapterPlaylistInPlayer(
                        book = book,
                        chapter = chapter,
                        modelId = modelId,
                        voice = voice,
                        speed = settingsState.value.playbackSpeed,
                        startSentenceIdx = _uiState.value.activeSentenceIdx,
                        playImmediately = wasPlaying,
                    )
                    persistCurrentProgressAsync()
                    refreshActiveChapterDurationsSilently()
                }
            } else {
                settingsRepo.setDefaultVoice(voice)
            }
        }
    }

    fun setGlobalDefaultModel(modelId: String) {
        val compatibleVoice = _uiState.value.pickCompatibleVoice(
            modelId,
            settingsState.value.defaultVoice,
        )
        viewModelScope.launch {
            settingsRepo.setDefaultModelAndVoice(modelId, compatibleVoice)
        }
    }

    fun setGlobalDefaultVoice(voice: String) {
        viewModelScope.launch {
            settingsRepo.setDefaultVoice(voice)
        }
    }

    fun updatePlaybackSpeed(speed: Float) {
        val rounded = (kotlin.math.round(speed * 20f) / 20f).coerceIn(0.6f, 1.8f)
        val wasPlaying = _uiState.value.isPlaying
        viewModelScope.launch {
            settingsRepo.setPlaybackSpeed(rounded)
            val book = _uiState.value.activeBook
            val chapter = _uiState.value.activeChapter
            if (book != null && chapter != null) {
                prepareChapterPlaylistInPlayer(
                    book = book,
                    chapter = chapter,
                    modelId = _uiState.value.activeModel,
                    voice = _uiState.value.activeVoice,
                    speed = rounded,
                    startSentenceIdx = _uiState.value.activeSentenceIdx,
                    playImmediately = wasPlaying,
                )
                persistCurrentProgressAsync()
            }
        }
    }

    fun updateReaderFontSize(sizeSp: Float) {
        viewModelScope.launch {
            settingsRepo.setReaderFontSizeSp(sizeSp)
        }
    }

    fun updateReaderLineHeight(multiplier: Float) {
        val rounded = (kotlin.math.round(multiplier * 20f) / 20f).coerceIn(1.25f, 2.10f)
        viewModelScope.launch {
            settingsRepo.setReaderLineHeightMultiplier(rounded)
        }
    }

    fun updateReaderParagraphSpacing(spacingDp: Float) {
        val rounded = kotlin.math.round(spacingDp).coerceIn(4f, 32f)
        viewModelScope.launch {
            settingsRepo.setReaderParagraphSpacingDp(rounded)
        }
    }

    fun updateReaderThemeMode(mode: ReaderThemeMode) {
        viewModelScope.launch {
            settingsRepo.setReaderThemeMode(mode)
        }
    }

    fun resetReaderAppearanceDefaults() {
        viewModelScope.launch {
            settingsRepo.resetReaderAppearanceDefaults()
        }
    }

    fun updateAmbientTrack(track: AmbientTrack) {
        viewModelScope.launch {
            settingsRepo.setAmbientTrack(track)
        }
    }

    fun updateAmbientVolume(volume: Float) {
        viewModelScope.launch {
            settingsRepo.setAmbientVolume(volume.coerceIn(0f, 0.50f))
        }
    }

    fun testServerUrl(candidateUrl: String) {
        val normalized = normalizeServerUrl(candidateUrl)
        viewModelScope.launch {
            _uiState.update {
                it.copy(
                    isTestingConnection = true,
                    connectionTestMessage = null,
                    connectionTestSuccess = null,
                )
            }
            api.checkHealth(normalized)
                .onSuccess { health ->
                    val modelsList = api.fetchModels(normalized).getOrNull()?.models.orEmpty()
                    val summary = if (modelsList.isNotEmpty()) {
                        "${modelsList.size} ONNX models (${modelsList.joinToString { it.id }})"
                    } else if (health.modelsLoaded) {
                        "models loaded"
                    } else {
                        "no models found in server/models/"
                    }
                    _uiState.update {
                        it.copy(
                            isTestingConnection = false,
                            connectionTestSuccess = true,
                            modelsLoaded = health.modelsLoaded,
                            connectionTestMessage = "Connected ($normalized) · $summary",
                        )
                    }
                }
                .onFailure { err ->
                    _uiState.update {
                        it.copy(
                            isTestingConnection = false,
                            connectionTestSuccess = false,
                            connectionTestMessage = "Unreachable ($normalized): ${err.message}",
                        )
                    }
                }
        }
    }

    fun saveServerUrl(newUrl: String) {
        val normalized = normalizeServerUrl(newUrl)
        viewModelScope.launch {
            settingsRepo.saveServerUrl(normalized)
            _uiState.update {
                it.copy(
                    connectionTestSuccess = true,
                    connectionTestMessage = "Saved Tailscale server URL: $normalized",
                )
            }
            refreshServerModelsVoicesAndLibrary(normalized)
        }
    }

    fun resetServerUrl() {
        viewModelScope.launch {
            settingsRepo.resetServerUrlToDefault()
            val defUrl = settingsRepo.settingsFlow.first().serverUrl
            _uiState.update {
                it.copy(
                    connectionTestSuccess = true,
                    connectionTestMessage = "Reset to BuildConfig default: $defUrl",
                )
            }
            refreshServerModelsVoicesAndLibrary(defUrl)
        }
    }

    private fun persistCurrentProgressAsync() {
        val state = _uiState.value
        val book = state.activeBook ?: return
        val baseUrl = settingsState.value.serverUrl
        val speed = settingsState.value.playbackSpeed
        val payload = ProgressSyncRequest(
            bookId = book.bookId,
            chapterIdx = state.activeChapterIdx,
            sentenceIdx = state.activeSentenceIdx,
            model = state.activeModel,
            voice = state.activeVoice,
            speed = speed,
        )
        viewModelScope.launch {
            api.syncProgress(baseUrl, payload)
        }
    }

    fun resolveCoverUrl(coverUrl: String?): String? =
        api.buildCoverUrl(settingsState.value.serverUrl, coverUrl)

    fun resolveBookAssetUrl(bookId: String, assetPath: String): String =
        api.buildBookAssetUrl(settingsState.value.serverUrl, bookId, assetPath)

    fun resolvePdfPageRenderUrl(bookId: String, pageNum: Int, dpi: Int = 160): String =
        api.buildPdfPageRenderUrl(settingsState.value.serverUrl, bookId, pageNum, dpi)

    override fun onCleared() {
        // If the ViewModel is torn down while a deletion countdown is active, commit it cleanly.
        pendingDeleteSession?.let { pending ->
            pendingDeleteJob?.cancel()
            pendingDeleteSession = null
            cleanupScope.launch {
                commitServerAndCacheDelete(pending.book, restoreOnError = false)
            }
        }
        stopKaraokePositionTicker()
        mediaController?.removeListener(playerListener)
        controllerFuture?.let { MediaController.releaseFuture(it) }
        controllerFuture = null
        mediaController = null
        super.onCleared()
    }
}
