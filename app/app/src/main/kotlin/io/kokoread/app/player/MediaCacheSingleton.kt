// SPDX-License-Identifier: AGPL-3.0-or-later
package io.kokoread.app.player

import android.content.Context
import android.net.Uri
import androidx.annotation.OptIn
import androidx.media3.common.util.UnstableApi
import androidx.media3.database.StandaloneDatabaseProvider
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.datasource.cache.CacheDataSource
import androidx.media3.datasource.cache.LeastRecentlyUsedCacheEvictor
import androidx.media3.datasource.cache.SimpleCache
import androidx.media3.datasource.okhttp.OkHttpDataSource
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import java.io.File

@OptIn(UnstableApi::class)
object MediaCacheSingleton {

    private const val MAX_CACHE_BYTES: Long = 512L * 1024L * 1024L // 512 MB

    @Volatile
    private var simpleCache: SimpleCache? = null

    fun getCache(context: Context): SimpleCache {
        return simpleCache ?: synchronized(this) {
            simpleCache ?: run {
                val appCtx = context.applicationContext
                val cacheDir = File(appCtx.cacheDir, "kokoread_media3_cache")
                val dbProvider = StandaloneDatabaseProvider(appCtx)
                val evictor = LeastRecentlyUsedCacheEvictor(MAX_CACHE_BYTES)
                SimpleCache(cacheDir, evictor, dbProvider).also { simpleCache = it }
            }
        }
    }

    fun buildDataSourceFactory(context: Context, okHttpClient: OkHttpClient): DataSource.Factory {
        val appCtx = context.applicationContext
        val upstreamHttp = OkHttpDataSource.Factory(okHttpClient)
        val upstreamDefault = DefaultDataSource.Factory(appCtx, upstreamHttp)
        return CacheDataSource.Factory()
            .setCache(getCache(appCtx))
            .setUpstreamDataSourceFactory(upstreamDefault)
            .setFlags(CacheDataSource.FLAG_IGNORE_CACHE_ON_ERROR)
    }

    /**
     * Evicts all cached `.opus` audio resources belonging to [bookId] from Media3 [SimpleCache].
     */
    suspend fun evictBookAudio(context: Context, bookId: String): Int = withContext(Dispatchers.IO) {
        if (bookId.isBlank()) return@withContext 0
        val cache = getCache(context.applicationContext)
        val rawMarker = "/audio/$bookId/"
        val encodedMarker = "/audio/${Uri.encode(bookId)}/"
        val matchingKeys = cache.keys.toList().filter { key ->
            key.contains(rawMarker) || key.contains(encodedMarker)
        }
        var removed = 0
        for (key in matchingKeys) {
            runCatching {
                cache.removeResource(key)
                removed += 1
            }
        }
        removed
    }
}
