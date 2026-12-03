// SPDX-License-Identifier: AGPL-3.0-or-later
package io.kokoread.app.player

import android.app.PendingIntent
import android.content.ContentResolver
import android.content.Intent
import android.net.Uri
import androidx.annotation.OptIn
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.session.MediaSession
import androidx.media3.session.MediaSessionService
import io.kokoread.app.KokoReadApp
import io.kokoread.app.MainActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.launch

@OptIn(UnstableApi::class)
class PlaybackService : MediaSessionService() {

    private val serviceScope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

    private var narrationPlayer: ExoPlayer? = null
    private var ambientPlayer: ExoPlayer? = null
    private var mediaSession: MediaSession? = null

    private var currentAmbientTrack: AmbientTrack = AmbientTrack.OFF
    private var currentAmbientVolume: Float = 0.20f

    override fun onCreate() {
        super.onCreate()
        val app = application as KokoReadApp
        val cacheDataSourceFactory = MediaCacheSingleton.buildDataSourceFactory(
            context = this,
            okHttpClient = app.okHttpClient,
        )

        val speechAttrs = AudioAttributes.Builder()
            .setUsage(C.USAGE_MEDIA)
            .setContentType(C.AUDIO_CONTENT_TYPE_SPEECH)
            .build()

        val mainPlayer = ExoPlayer.Builder(this)
            .setMediaSourceFactory(
                DefaultMediaSourceFactory(this).setDataSourceFactory(cacheDataSourceFactory),
            )
            .setAudioAttributes(speechAttrs, true)
            .setHandleAudioBecomingNoisy(true)
            .build()

        val ambientAttrs = AudioAttributes.Builder()
            .setUsage(C.USAGE_MEDIA)
            .setContentType(C.AUDIO_CONTENT_TYPE_MUSIC)
            .build()

        // Secondary looping ExoPlayer for ambient res/raw/*.opus tracks (never steals audio focus).
        val loopPlayer = ExoPlayer.Builder(this)
            .setAudioAttributes(ambientAttrs, false)
            .build()
            .apply {
                repeatMode = Player.REPEAT_MODE_ONE
                volume = currentAmbientVolume
            }

        mainPlayer.addListener(
            object : Player.Listener {
                override fun onIsPlayingChanged(isPlaying: Boolean) {
                    syncAmbientPlaybackState(isPlaying)
                }
            },
        )

        val launchIntent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val sessionActivityPi = PendingIntent.getActivity(
            this,
            0,
            launchIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        narrationPlayer = mainPlayer
        ambientPlayer = loopPlayer
        mediaSession = MediaSession.Builder(this, mainPlayer)
            .setSessionActivity(sessionActivityPi)
            .build()

        serviceScope.launch {
            app.settingsRepository.settingsFlow.collectLatest { settings ->
                applyAmbientSettings(
                    track = settings.ambientTrack,
                    volume = settings.ambientVolume,
                )
            }
        }
    }

    private fun applyAmbientSettings(track: AmbientTrack, volume: Float) {
        val clampedVolume = volume.coerceIn(0.0f, 0.50f)
        currentAmbientVolume = clampedVolume
        val player = ambientPlayer ?: return
        player.volume = clampedVolume

        if (track != currentAmbientTrack) {
            currentAmbientTrack = track
            val resId = track.rawResId
            if (resId == null) {
                player.stop()
                player.clearMediaItems()
            } else {
                val rawUri = Uri.Builder()
                    .scheme(ContentResolver.SCHEME_ANDROID_RESOURCE)
                    .authority(packageName)
                    .appendPath(resId.toString())
                    .build()
                player.setMediaItem(MediaItem.fromUri(rawUri))
                player.prepare()
            }
        }

        syncAmbientPlaybackState(narrationPlayer?.isPlaying == true)
    }

    private fun syncAmbientPlaybackState(mainIsPlaying: Boolean) {
        val player = ambientPlayer ?: return
        if (mainIsPlaying && currentAmbientTrack != AmbientTrack.OFF && currentAmbientVolume > 0.001f) {
            if (player.playbackState == Player.STATE_IDLE && player.mediaItemCount > 0) {
                player.prepare()
            }
            if (!player.isPlaying) {
                player.play()
            }
        } else {
            if (player.isPlaying) {
                player.pause()
            }
        }
    }

    override fun onGetSession(controllerInfo: MediaSession.ControllerInfo): MediaSession? =
        mediaSession

    override fun onTaskRemoved(rootIntent: Intent?) {
        val player = narrationPlayer
        if (player == null || !player.playWhenReady || player.mediaItemCount == 0) {
            stopSelf()
        }
    }

    override fun onDestroy() {
        serviceScope.cancel()
        mediaSession?.run {
            release()
        }
        mediaSession = null
        ambientPlayer?.release()
        ambientPlayer = null
        narrationPlayer?.release()
        narrationPlayer = null
        super.onDestroy()
    }
}
