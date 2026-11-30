package io.kokoread.app.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class HealthResponse(
    val status: String = "ok",
    @SerialName("models_loaded") val modelsLoaded: Boolean = false,
)

@Serializable
data class ModelInfoDto(
    val id: String,
    val filename: String = "",
    @SerialName("voices_file") val voicesFile: String = "",
    @SerialName("voice_count") val voiceCount: Int = 0,
    val voices: List<String> = emptyList(),
)

@Serializable
data class ModelsResponse(
    val models: List<ModelInfoDto> = emptyList(),
    @SerialName("default_model") val defaultModel: String? = null,
)

@Serializable
data class VoicesResponse(
    val model: String? = null,
    val voices: List<String> = emptyList(),
    @SerialName("default_voice") val defaultVoice: String = "af_maple",
)

@Serializable
data class BookUploadResponse(
    @SerialName("book_id") val bookId: String,
    val title: String,
    val author: String,
    val language: String = "en",
    @SerialName("cover_url") val coverUrl: String? = null,
    @SerialName("chapter_count") val chapterCount: Int = 0,
    @SerialName("total_sentences") val totalSentences: Int = 0,
    @SerialName("created_at") val createdAt: String = "",
)

@Serializable
data class ChapterSummaryDto(
    @SerialName("chapter_idx") val chapterIdx: Int,
    val title: String,
    @SerialName("sentence_count") val sentenceCount: Int = 0,
)

@Serializable
data class BookProgressDto(
    @SerialName("chapter_idx") val chapterIdx: Int = 0,
    @SerialName("sentence_idx") val sentenceIdx: Int = 0,
    val model: String? = null,
    val voice: String = "af_maple",
    val speed: Float = 1.0f,
    @SerialName("updated_at") val updatedAt: String = "",
)

@Serializable
data class BookItemDto(
    @SerialName("book_id") val bookId: String,
    val title: String,
    val author: String,
    val language: String = "en",
    @SerialName("cover_url") val coverUrl: String? = null,
    @SerialName("chapter_count") val chapterCount: Int = 0,
    @SerialName("total_sentences") val totalSentences: Int = 0,
    val chapters: List<ChapterSummaryDto> = emptyList(),
    val progress: BookProgressDto = BookProgressDto(),
    @SerialName("created_at") val createdAt: String = "",
)

@Serializable
data class BooksListResponse(
    val books: List<BookItemDto> = emptyList(),
)

@Serializable
data class SentenceDto(
    @SerialName("sentence_idx") val sentenceIdx: Int,
    @SerialName("paragraph_id") val paragraphId: Int = 0,
    @SerialName("is_heading") val isHeading: Boolean = false,
    val text: String,
    @SerialName("duration_ms") val durationMs: Long? = null,
)

@Serializable
data class ChapterDetailDto(
    @SerialName("book_id") val bookId: String,
    @SerialName("chapter_idx") val chapterIdx: Int,
    val title: String,
    @SerialName("sentence_count") val sentenceCount: Int = 0,
    val sentences: List<SentenceDto> = emptyList(),
)

@Serializable
data class ProgressSyncRequest(
    @SerialName("book_id") val bookId: String,
    @SerialName("chapter_idx") val chapterIdx: Int,
    @SerialName("sentence_idx") val sentenceIdx: Int,
    val model: String? = null,
    val voice: String? = null,
    val speed: Float? = null,
)

@Serializable
data class ProgressSyncResponse(
    val status: String = "ok",
    @SerialName("book_id") val bookId: String,
    @SerialName("chapter_idx") val chapterIdx: Int,
    @SerialName("sentence_idx") val sentenceIdx: Int,
    val model: String? = null,
    val voice: String = "af_maple",
    val speed: Float = 1.0f,
    @SerialName("updated_at") val updatedAt: String = "",
)
