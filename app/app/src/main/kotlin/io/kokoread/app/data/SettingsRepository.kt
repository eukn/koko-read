package io.kokoread.app.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.floatPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import io.kokoread.app.BuildConfig
import io.kokoread.app.player.AmbientTrack
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

const val FALLBACK_TAILSCALE_URL = "http://100.77.26.23:8881"

private val Context.kokoDataStore: DataStore<Preferences> by preferencesDataStore(
    name = "kokoread_preferences",
)

data class AppSettings(
    val serverUrl: String = normalizeServerUrl(BuildConfig.DEFAULT_SERVER_URL),
    val defaultModel: String = "kokoro-v1.1",
    val defaultVoice: String = "af_maple",
    val playbackSpeed: Float = 1.0f,
    val ambientTrack: AmbientTrack = AmbientTrack.OFF,
    val ambientVolume: Float = 0.20f,
    val readerFontSizeSp: Float = 19.0f,
    val bookModels: Map<String, String> = emptyMap(),
    val bookVoices: Map<String, String> = emptyMap(),
) {
    fun modelForBook(bookId: String, fallbackModel: String? = null): String =
        bookModels[bookId] ?: fallbackModel?.takeIf { it.isNotBlank() } ?: defaultModel

    fun voiceForBook(bookId: String, fallbackVoice: String? = null): String =
        bookVoices[bookId] ?: fallbackVoice?.takeIf { it.isNotBlank() } ?: defaultVoice
}

fun normalizeServerUrl(raw: String): String {
    val trimmed = raw.trim().trimEnd('/')
    if (trimmed.isEmpty()) {
        return BuildConfig.DEFAULT_SERVER_URL.ifBlank { FALLBACK_TAILSCALE_URL }.trimEnd('/')
    }
    return if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) {
        trimmed
    } else {
        "http://$trimmed"
    }
}

class SettingsRepository(private val appContext: Context) {

    private val json = Json { ignoreUnknownKeys = true }

    private object Keys {
        val SERVER_URL = stringPreferencesKey("server_url")
        val DEFAULT_MODEL = stringPreferencesKey("default_model")
        val DEFAULT_VOICE = stringPreferencesKey("default_voice")
        val PLAYBACK_SPEED = floatPreferencesKey("playback_speed")
        val AMBIENT_TRACK = stringPreferencesKey("ambient_track")
        val AMBIENT_VOLUME = floatPreferencesKey("ambient_volume")
        val READER_FONT_SIZE_SP = floatPreferencesKey("reader_font_size_sp")
        val BOOK_MODELS_JSON = stringPreferencesKey("book_models_json")
        val BOOK_VOICES_JSON = stringPreferencesKey("book_voices_json")
    }

    val settingsFlow: Flow<AppSettings> = appContext.kokoDataStore.data.map { prefs ->
        val parsedModels: Map<String, String> = prefs[Keys.BOOK_MODELS_JSON]
            ?.takeIf { it.isNotBlank() }
            ?.let { runCatching { json.decodeFromString<Map<String, String>>(it) }.getOrNull() }
            .orEmpty()

        val parsedVoices: Map<String, String> = prefs[Keys.BOOK_VOICES_JSON]
            ?.takeIf { it.isNotBlank() }
            ?.let { runCatching { json.decodeFromString<Map<String, String>>(it) }.getOrNull() }
            .orEmpty()

        AppSettings(
            serverUrl = normalizeServerUrl(
                prefs[Keys.SERVER_URL] ?: BuildConfig.DEFAULT_SERVER_URL,
            ),
            defaultModel = prefs[Keys.DEFAULT_MODEL] ?: "kokoro-v1.1",
            defaultVoice = prefs[Keys.DEFAULT_VOICE] ?: "af_maple",
            playbackSpeed = (prefs[Keys.PLAYBACK_SPEED] ?: 1.0f).coerceIn(0.6f, 1.8f),
            ambientTrack = AmbientTrack.fromId(prefs[Keys.AMBIENT_TRACK]),
            ambientVolume = (prefs[Keys.AMBIENT_VOLUME] ?: 0.20f).coerceIn(0.0f, 0.50f),
            readerFontSizeSp = (prefs[Keys.READER_FONT_SIZE_SP] ?: 19.0f).coerceIn(15.0f, 28.0f),
            bookModels = parsedModels,
            bookVoices = parsedVoices,
        )
    }

    suspend fun saveServerUrl(url: String) {
        val normalized = normalizeServerUrl(url)
        appContext.kokoDataStore.edit { prefs ->
            prefs[Keys.SERVER_URL] = normalized
        }
    }

    suspend fun resetServerUrlToDefault() {
        appContext.kokoDataStore.edit { prefs ->
            prefs.remove(Keys.SERVER_URL)
        }
    }

    suspend fun setDefaultModelAndVoice(modelId: String, voice: String? = null) {
        appContext.kokoDataStore.edit { prefs ->
            prefs[Keys.DEFAULT_MODEL] = modelId
            if (!voice.isNullOrBlank()) {
                prefs[Keys.DEFAULT_VOICE] = voice
            }
        }
    }

    suspend fun setDefaultVoice(voice: String) {
        appContext.kokoDataStore.edit { prefs ->
            prefs[Keys.DEFAULT_VOICE] = voice
        }
    }

    suspend fun setBookModelAndVoice(bookId: String, modelId: String, voice: String) {
        appContext.kokoDataStore.edit { prefs ->
            val currentModels = prefs[Keys.BOOK_MODELS_JSON]
                ?.let { runCatching { json.decodeFromString<Map<String, String>>(it) }.getOrNull() }
                .orEmpty()
                .toMutableMap()
            val currentVoices = prefs[Keys.BOOK_VOICES_JSON]
                ?.let { runCatching { json.decodeFromString<Map<String, String>>(it) }.getOrNull() }
                .orEmpty()
                .toMutableMap()

            currentModels[bookId] = modelId
            currentVoices[bookId] = voice
            prefs[Keys.BOOK_MODELS_JSON] = json.encodeToString(currentModels)
            prefs[Keys.BOOK_VOICES_JSON] = json.encodeToString(currentVoices)
        }
    }

    suspend fun setBookVoice(bookId: String, voice: String) {
        appContext.kokoDataStore.edit { prefs ->
            val current = prefs[Keys.BOOK_VOICES_JSON]
                ?.let { runCatching { json.decodeFromString<Map<String, String>>(it) }.getOrNull() }
                .orEmpty()
                .toMutableMap()
            current[bookId] = voice
            prefs[Keys.BOOK_VOICES_JSON] = json.encodeToString(current)
        }
    }

    suspend fun setPlaybackSpeed(speed: Float) {
        appContext.kokoDataStore.edit { prefs ->
            prefs[Keys.PLAYBACK_SPEED] = speed.coerceIn(0.6f, 1.8f)
        }
    }

    suspend fun setAmbientTrack(track: AmbientTrack) {
        appContext.kokoDataStore.edit { prefs ->
            prefs[Keys.AMBIENT_TRACK] = track.id
        }
    }

    suspend fun setAmbientVolume(volume: Float) {
        appContext.kokoDataStore.edit { prefs ->
            prefs[Keys.AMBIENT_VOLUME] = volume.coerceIn(0.0f, 0.50f)
        }
    }

    suspend fun setReaderFontSizeSp(sizeSp: Float) {
        appContext.kokoDataStore.edit { prefs ->
            prefs[Keys.READER_FONT_SIZE_SP] = sizeSp.coerceIn(15.0f, 28.0f)
        }
    }
}
