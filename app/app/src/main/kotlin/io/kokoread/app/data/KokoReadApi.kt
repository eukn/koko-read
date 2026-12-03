// SPDX-License-Identifier: AGPL-3.0-or-later
package io.kokoread.app.data

import android.net.Uri
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.Locale

class KokoReadApi(private val client: OkHttpClient) {

    private val json = Json {
        ignoreUnknownKeys = true
        explicitNulls = false
        encodeDefaults = true
    }

    suspend fun checkHealth(baseUrl: String): Result<HealthResponse> = withContext(Dispatchers.IO) {
        runCatching {
            val url = "${normalizeServerUrl(baseUrl)}/health"
            val req = Request.Builder().url(url).get().build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) {
                    throw IOException("HTTP ${resp.code}: ${resp.message}")
                }
                val body = resp.body?.string().orEmpty()
                json.decodeFromString<HealthResponse>(body)
            }
        }
    }

    suspend fun fetchModels(baseUrl: String): Result<ModelsResponse> = withContext(Dispatchers.IO) {
        runCatching {
            val url = "${normalizeServerUrl(baseUrl)}/models"
            val req = Request.Builder().url(url).get().build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) {
                    throw IOException("HTTP ${resp.code}: ${resp.message}")
                }
                val body = resp.body?.string().orEmpty()
                json.decodeFromString<ModelsResponse>(body)
            }
        }
    }

    suspend fun fetchVoices(
        baseUrl: String,
        modelId: String? = null,
    ): Result<VoicesResponse> = withContext(Dispatchers.IO) {
        runCatching {
            val base = "${normalizeServerUrl(baseUrl)}/voices"
            val url = if (!modelId.isNullOrBlank()) {
                "$base?model=${Uri.encode(modelId)}"
            } else {
                base
            }
            val req = Request.Builder().url(url).get().build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) {
                    throw IOException("HTTP ${resp.code}: ${resp.message}")
                }
                val body = resp.body?.string().orEmpty()
                json.decodeFromString<VoicesResponse>(body)
            }
        }
    }

    suspend fun fetchBooks(baseUrl: String): Result<List<BookItemDto>> = withContext(Dispatchers.IO) {
        runCatching {
            val url = "${normalizeServerUrl(baseUrl)}/books"
            val req = Request.Builder().url(url).get().build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) {
                    throw IOException("HTTP ${resp.code}: ${resp.message}")
                }
                val body = resp.body?.string().orEmpty()
                json.decodeFromString<BooksListResponse>(body).books
            }
        }
    }

    suspend fun uploadBook(
        baseUrl: String,
        fileName: String,
        fileBytes: ByteArray,
    ): Result<BookUploadResponse> = withContext(Dispatchers.IO) {
        runCatching {
            val lower = fileName.lowercase(Locale.ROOT)
            val looksLikePdfMagic = fileBytes.size >= 5 &&
                fileBytes[0] == '%'.code.toByte() &&
                fileBytes[1] == 'P'.code.toByte() &&
                fileBytes[2] == 'D'.code.toByte() &&
                fileBytes[3] == 'F'.code.toByte() &&
                fileBytes[4] == '-'.code.toByte()

            val isPdf = lower.endsWith(".pdf") || (!lower.endsWith(".epub") && looksLikePdfMagic)
            val safeName = when {
                lower.endsWith(".epub") || lower.endsWith(".pdf") -> fileName
                isPdf -> "$fileName.pdf"
                else -> "$fileName.epub"
            }
            val mediaType = if (isPdf) {
                "application/pdf".toMediaType()
            } else {
                "application/epub+zip".toMediaType()
            }

            val url = "${normalizeServerUrl(baseUrl)}/books/upload"
            val fileBody = fileBytes.toRequestBody(mediaType)
            val multipart = MultipartBody.Builder()
                .setType(MultipartBody.FORM)
                .addFormDataPart("file", safeName, fileBody)
                .build()

            val req = Request.Builder().url(url).post(multipart).build()
            client.newCall(req).execute().use { resp ->
                val body = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    throw IOException("Upload failed (HTTP ${resp.code}): $body")
                }
                json.decodeFromString<BookUploadResponse>(body)
            }
        }
    }

    suspend fun uploadEpub(
        baseUrl: String,
        fileName: String,
        epubBytes: ByteArray,
    ): Result<BookUploadResponse> = uploadBook(baseUrl, fileName, epubBytes)

    suspend fun deleteBook(
        baseUrl: String,
        bookId: String,
    ): Result<BookDeleteResponse> = withContext(Dispatchers.IO) {
        runCatching {
            val url = "${normalizeServerUrl(baseUrl)}/books/${Uri.encode(bookId)}"
            val req = Request.Builder().url(url).delete().build()
            client.newCall(req).execute().use { resp ->
                val body = resp.body?.string().orEmpty()
                if (resp.code == 404) {
                    return@use BookDeleteResponse(status = "ok", bookId = bookId)
                }
                if (!resp.isSuccessful) {
                    throw IOException("Delete failed (HTTP ${resp.code}): $body")
                }
                if (body.isBlank()) {
                    BookDeleteResponse(status = "ok", bookId = bookId)
                } else {
                    json.decodeFromString<BookDeleteResponse>(body)
                }
            }
        }
    }

    suspend fun fetchChapter(
        baseUrl: String,
        bookId: String,
        chapterIdx: Int,
        modelId: String? = null,
        voice: String? = null,
    ): Result<ChapterDetailDto> = withContext(Dispatchers.IO) {
        runCatching {
            val base = "${normalizeServerUrl(baseUrl)}/books/${Uri.encode(bookId)}/chapters/$chapterIdx"
            val params = buildList {
                if (!modelId.isNullOrBlank()) add("model=${Uri.encode(modelId)}")
                if (!voice.isNullOrBlank()) add("voice=${Uri.encode(voice)}")
            }
            val url = if (params.isNotEmpty()) "$base?${params.joinToString("&")}" else base
            val req = Request.Builder().url(url).get().build()
            client.newCall(req).execute().use { resp ->
                val body = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    throw IOException("HTTP ${resp.code}: $body")
                }
                json.decodeFromString<ChapterDetailDto>(body)
            }
        }
    }

    suspend fun syncProgress(
        baseUrl: String,
        payload: ProgressSyncRequest,
    ): Result<ProgressSyncResponse> = withContext(Dispatchers.IO) {
        runCatching {
            val url = "${normalizeServerUrl(baseUrl)}/progress"
            val reqBody = json.encodeToString(payload)
                .toRequestBody("application/json; charset=utf-8".toMediaType())
            val req = Request.Builder().url(url).post(reqBody).build()
            client.newCall(req).execute().use { resp ->
                val body = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    throw IOException("HTTP ${resp.code}: $body")
                }
                json.decodeFromString<ProgressSyncResponse>(body)
            }
        }
    }

    fun buildCoverUrl(baseUrl: String, coverUrl: String?): String? {
        if (coverUrl.isNullOrBlank()) return null
        if (coverUrl.startsWith("http://") || coverUrl.startsWith("https://")) {
            return coverUrl
        }
        val prefix = normalizeServerUrl(baseUrl)
        val path = if (coverUrl.startsWith("/")) coverUrl else "/$coverUrl"
        return "$prefix$path"
    }

    fun buildBookAssetUrl(
        baseUrl: String,
        bookId: String,
        assetPath: String,
    ): String {
        val encodedSegments = assetPath
            .trim()
            .trimStart('/')
            .split('/')
            .filter { it.isNotEmpty() }
            .joinToString("/") { Uri.encode(it) }
        return "${normalizeServerUrl(baseUrl)}/books/${Uri.encode(bookId)}/assets/$encodedSegments"
    }

    fun buildPdfPageRenderUrl(
        baseUrl: String,
        bookId: String,
        pageNum: Int,
        dpi: Int = 160,
    ): String {
        val clampedPage = pageNum.coerceAtLeast(1)
        return "${normalizeServerUrl(baseUrl)}/books/${Uri.encode(bookId)}/pages/$clampedPage/render?dpi=$dpi"
    }

    fun buildSentenceAudioUrl(
        baseUrl: String,
        bookId: String,
        chapterIdx: Int,
        sentenceIdx: Int,
        modelId: String?,
        voice: String,
        speed: Float,
    ): String {
        val formattedSpeed = String.format(Locale.US, "%.2f", speed)
        val params = buildList {
            if (!modelId.isNullOrBlank()) add("model=${Uri.encode(modelId)}")
            add("voice=${Uri.encode(voice)}")
            add("speed=$formattedSpeed")
        }
        return "${normalizeServerUrl(baseUrl)}/audio/${Uri.encode(bookId)}/$chapterIdx/$sentenceIdx" +
            "?${params.joinToString("&")}"
    }
}
