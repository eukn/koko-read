// SPDX-License-Identifier: AGPL-3.0-or-later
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
    val format: String = "epub",
    @SerialName("page_count") val pageCount: Int? = null,
    @SerialName("cover_url") val coverUrl: String? = null,
    @SerialName("chapter_count") val chapterCount: Int = 0,
    @SerialName("total_sentences") val totalSentences: Int = 0,
    @SerialName("created_at") val createdAt: String = "",
)

@Serializable
data class BookDeleteResponse(
    val status: String = "ok",
    @SerialName("book_id") val bookId: String = "",
)

@Serializable
data class ChapterSummaryDto(
    @SerialName("chapter_idx") val chapterIdx: Int,
    val title: String,
    @SerialName("toc_level") val tocLevel: Int = 0,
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
    val format: String = "epub",
    @SerialName("page_count") val pageCount: Int? = null,
    @SerialName("cover_url") val coverUrl: String? = null,
    @SerialName("chapter_count") val chapterCount: Int = 0,
    @SerialName("total_sentences") val totalSentences: Int = 0,
    val chapters: List<ChapterSummaryDto> = emptyList(),
    val progress: BookProgressDto = BookProgressDto(),
    @SerialName("created_at") val createdAt: String = "",
) {
    /**
     * Computes continuous whole-book progress in [0f, 1f] weighted by sentence counts across chapters.
     */
    fun overallProgressFraction(
        chapterIdx: Int = progress.chapterIdx,
        sentenceIdx: Int = progress.sentenceIdx,
        countCurrentSentence: Boolean = false,
    ): Float {
        if (totalSentences > 0 && chapters.isNotEmpty()) {
            val completedBefore = chapters
                .asSequence()
                .filter { it.chapterIdx < chapterIdx }
                .sumOf { it.sentenceCount.coerceAtLeast(0) }
            val currentOffset = if (countCurrentSentence) {
                sentenceIdx.coerceAtLeast(0) + 1
            } else {
                sentenceIdx.coerceAtLeast(0)
            }
            return ((completedBefore + currentOffset).toFloat() / totalSentences.toFloat())
                .coerceIn(0f, 1f)
        }
        if (chapterCount > 0) {
            val num = if (countCurrentSentence) chapterIdx + 1 else chapterIdx
            return (num.toFloat() / chapterCount.toFloat()).coerceIn(0f, 1f)
        }
        return 0f
    }
}

@Serializable
data class BooksListResponse(
    val books: List<BookItemDto> = emptyList(),
)

@Serializable
data class InlineStyleSpanDto(
    val start: Int = 0,
    val end: Int = 0,
    val bold: Boolean = false,
    val italic: Boolean = false,
)

@Serializable
data class SentenceDto(
    @SerialName("sentence_idx") val sentenceIdx: Int,
    @SerialName("paragraph_id") val paragraphId: Int = 0,
    @SerialName("is_heading") val isHeading: Boolean = false,
    @SerialName("heading_level") val headingLevel: Int? = null,
    @SerialName("is_blockquote") val isBlockquote: Boolean = false,
    val bold: Boolean = false,
    val italic: Boolean = false,
    val spans: List<InlineStyleSpanDto> = emptyList(),
    @SerialName("image_asset") val imageAsset: String? = null,
    @SerialName("image_assets") val imageAssets: List<String> = emptyList(),
    @SerialName("page_num") val pageNum: Int? = null,
    val text: String,
    @SerialName("duration_ms") val durationMs: Long? = null,
) {
    fun effectiveImageAssets(): List<String> = when {
        imageAssets.isNotEmpty() -> imageAssets
        !imageAsset.isNullOrBlank() -> listOf(imageAsset)
        else -> emptyList()
    }
}

@Serializable
data class ChapterDetailDto(
    @SerialName("book_id") val bookId: String,
    @SerialName("chapter_idx") val chapterIdx: Int,
    val title: String,
    @SerialName("toc_level") val tocLevel: Int = 0,
    @SerialName("trailing_images") val trailingImages: List<String> = emptyList(),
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
