// SPDX-License-Identifier: AGPL-3.0-or-later
package io.kokoread.app.ui.theme

import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.graphics.Color
import top.yukonga.miuix.kmp.theme.ColorSchemeMode
import top.yukonga.miuix.kmp.theme.Colors
import top.yukonga.miuix.kmp.theme.ThemeController
import top.yukonga.miuix.kmp.theme.darkColorScheme
import top.yukonga.miuix.kmp.theme.lightColorScheme

/**
 * Contrast modes for the KokoRead Reader screen, built strictly on Miuix [Colors] & [ThemeController].
 */
enum class ReaderThemeMode(
    val id: String,
    val label: String,
    val swatchBg: Color,
    val swatchFg: Color,
) {
    SYSTEM(
        id = "system",
        label = "Auto",
        swatchBg = Color(0xFFE8EEF7),
        swatchFg = Color(0xFF1F2937),
    ),
    LIGHT(
        id = "light",
        label = "Light",
        swatchBg = Color(0xFFFAF9F5),
        swatchFg = Color(0xFF1C1C1E),
    ),
    SEPIA(
        id = "sepia",
        label = "Sepia",
        swatchBg = Color(0xFFF4ECD8),
        swatchFg = Color(0xFF3B2F2F),
    ),
    TOKYO_NIGHT(
        id = "tokyo_night",
        label = "Tokyo Night",
        swatchBg = Color(0xFF1A1B26),
        swatchFg = Color(0xFFC0CAF5),
    ),
    ;

    companion object {
        fun fromId(raw: String?): ReaderThemeMode {
            if (raw.isNullOrBlank()) return SYSTEM
            return entries.firstOrNull { it.id.equals(raw.trim(), ignoreCase = true) } ?: SYSTEM
        }
    }
}

val ReaderLightColorScheme: Colors = lightColorScheme(
    primary = Color(0xFF2B6CB0),
    onPrimary = Color(0xFFFFFFFF),
    primaryVariant = Color(0xFF255E9B),
    primaryContainer = Color(0xFFD6E6FA),
    onPrimaryContainer = Color(0xFF102A43),
    secondary = Color(0xFFE6E4DC),
    secondaryVariant = Color(0xFFEFEDE6),
    secondaryContainer = Color(0xFFEFEDE6),
    onSecondaryContainer = Color(0xFF5A5852),
    background = Color(0xFFFAF9F5),
    onBackground = Color(0xFF1C1C1E),
    onBackgroundVariant = Color(0xFF6B7280),
    surface = Color(0xFFF2F0EA),
    onSurface = Color(0xFF1C1C1E),
    surfaceVariant = Color(0xFFFFFFFF),
    onSurfaceSecondary = Color(0xCC1C1C1E),
    onSurfaceVariantSummary = Color(0x991C1C1E),
    surfaceContainer = Color(0xFFFFFFFF),
    onSurfaceContainer = Color(0xFF1C1C1E),
    surfaceContainerHigh = Color(0xFFE8E5DD),
    surfaceContainerHighest = Color(0xFFE2DFD7),
    outline = Color(0xFFD5D1C8),
    dividerLine = Color(0xFFE2DFD7),
)

val ReaderSepiaColorScheme: Colors = lightColorScheme(
    primary = Color(0xFF9C4A1A),
    onPrimary = Color(0xFFFFFAF2),
    primaryVariant = Color(0xFF843C12),
    primaryContainer = Color(0xFFE3C9A4),
    onPrimaryContainer = Color(0xFF2F1E14),
    disabledPrimary = Color(0xFFDCC6AE),
    disabledPrimaryButton = Color(0xFFDCC6AE),
    disabledPrimarySlider = Color(0xFFD4BC9E),
    secondary = Color(0xFFE2D4BA),
    secondaryVariant = Color(0xFFEBE0CA),
    secondaryContainer = Color(0xFFE6D8BE),
    onSecondaryContainer = Color(0xFF6A5746),
    tertiaryContainer = Color(0xFFEADCC3),
    onTertiaryContainer = Color(0xFF9C4A1A),
    background = Color(0xFFF4ECD8),
    onBackground = Color(0xFF3B2F2F),
    onBackgroundVariant = Color(0xFF756254),
    surface = Color(0xFFEAE0C8),
    onSurface = Color(0xFF3B2F2F),
    surfaceVariant = Color(0xFFFBF5E6),
    onSurfaceSecondary = Color(0xD93B2F2F),
    onSurfaceVariantSummary = Color(0x993B2F2F),
    onSurfaceVariantActions = Color(0x733B2F2F),
    surfaceContainer = Color(0xFFFBF5E6),
    onSurfaceContainer = Color(0xFF3B2F2F),
    surfaceContainerHigh = Color(0xFFE2D5B7),
    surfaceContainerHighest = Color(0xFFD9CAA8),
    onSurfaceContainerHighest = Color(0xFF3B2F2F),
    outline = Color(0xFFCBBBA0),
    dividerLine = Color(0xFFD6C7A9),
    sliderKeyPointForeground = Color(0xFFB96835),
)

val ReaderTokyoNightColorScheme: Colors = darkColorScheme(
    primary = Color(0xFF7AA2F7),
    onPrimary = Color(0xFF15161E),
    primaryVariant = Color(0xFF6183BB),
    primaryContainer = Color(0xFF292E42),
    onPrimaryContainer = Color(0xFFC0CAF5),
    disabledPrimary = Color(0xFF283457),
    disabledPrimaryButton = Color(0xFF283457),
    disabledPrimarySlider = Color(0xFF33467C),
    secondary = Color(0xFF292E42),
    secondaryVariant = Color(0xFF24283B),
    secondaryContainer = Color(0xFF24283B),
    onSecondaryContainer = Color(0xFF9AA5CE),
    tertiaryContainer = Color(0xFF283457),
    onTertiaryContainer = Color(0xFF7AA2F7),
    background = Color(0xFF1A1B26),
    onBackground = Color(0xFFC0CAF5),
    onBackgroundVariant = Color(0xFF787C99),
    surface = Color(0xFF16161E),
    onSurface = Color(0xFFC0CAF5),
    surfaceVariant = Color(0xFF24283B),
    onSurfaceSecondary = Color(0xCCA9B1D6),
    onSurfaceVariantSummary = Color(0xFF9AA5CE),
    onSurfaceVariantActions = Color(0xFF787C99),
    surfaceContainer = Color(0xFF24283B),
    onSurfaceContainer = Color(0xFFC0CAF5),
    surfaceContainerHigh = Color(0xFF292E42),
    surfaceContainerHighest = Color(0xFF343B58),
    onSurfaceContainerHighest = Color(0xFFC0CAF5),
    outline = Color(0xFF3B4261),
    dividerLine = Color(0xFF292E42),
    sliderKeyPointForeground = Color(0xFF7AA2F7),
)

@Composable
fun rememberReaderThemeController(mode: ReaderThemeMode): ThemeController {
    return remember(mode) {
        when (mode) {
            ReaderThemeMode.SYSTEM -> ThemeController(
                colorSchemeMode = ColorSchemeMode.System,
                lightColors = ReaderLightColorScheme,
                darkColors = ReaderTokyoNightColorScheme,
            )
            ReaderThemeMode.LIGHT -> ThemeController(
                colorSchemeMode = ColorSchemeMode.Light,
                lightColors = ReaderLightColorScheme,
                darkColors = ReaderTokyoNightColorScheme,
            )
            ReaderThemeMode.SEPIA -> ThemeController(
                colorSchemeMode = ColorSchemeMode.Light,
                lightColors = ReaderSepiaColorScheme,
                darkColors = ReaderSepiaColorScheme,
            )
            ReaderThemeMode.TOKYO_NIGHT -> ThemeController(
                colorSchemeMode = ColorSchemeMode.Dark,
                lightColors = ReaderTokyoNightColorScheme,
                darkColors = ReaderTokyoNightColorScheme,
            )
        }
    }
}
