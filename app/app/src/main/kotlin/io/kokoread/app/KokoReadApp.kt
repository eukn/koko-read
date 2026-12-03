// SPDX-License-Identifier: AGPL-3.0-or-later
package io.kokoread.app

import android.app.Application
import io.kokoread.app.data.KokoReadApi
import io.kokoread.app.data.SettingsRepository
import okhttp3.OkHttpClient
import java.util.concurrent.TimeUnit

class KokoReadApp : Application() {

    lateinit var okHttpClient: OkHttpClient
        private set

    lateinit var settingsRepository: SettingsRepository
        private set

    lateinit var api: KokoReadApi
        private set

    override fun onCreate() {
        super.onCreate()
        okHttpClient = OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(90, TimeUnit.SECONDS)
            .writeTimeout(90, TimeUnit.SECONDS)
            .retryOnConnectionFailure(true)
            .build()

        settingsRepository = SettingsRepository(this)
        api = KokoReadApi(okHttpClient)
    }
}
