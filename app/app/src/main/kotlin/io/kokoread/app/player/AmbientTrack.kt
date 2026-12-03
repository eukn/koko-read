// SPDX-License-Identifier: AGPL-3.0-or-later
package io.kokoread.app.player

import androidx.annotation.RawRes
import io.kokoread.app.R

enum class AmbientTrack(
    val id: String,
    val label: String,
    @RawRes val rawResId: Int?,
) {
    OFF("off", "Off", null),
    RAIN("rain", "Gentle Rain", R.raw.ambient_rain),
    BROWN_NOISE("brown_noise", "Warm Brown Noise", R.raw.ambient_brown_noise),
    FIREPLACE("fireplace", "Cozy Fireplace", R.raw.ambient_fireplace);

    companion object {
        fun fromId(id: String?): AmbientTrack =
            entries.firstOrNull { it.id == id } ?: OFF
    }
}
