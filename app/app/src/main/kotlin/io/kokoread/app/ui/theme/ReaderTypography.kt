// SPDX-License-Identifier: AGPL-3.0-or-later
package io.kokoread.app.ui.theme

import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontSynthesis
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import io.kokoread.app.R

/**
 * Dedicated open-source Literata serif font family strictly for book content in the Reader screen.
 * All Miuix UI chrome (Library, Player controls, Sheets, Settings) retains FontFamily.Default.
 */
val ReaderFontFamily = FontFamily(
    Font(resId = R.font.literata_regular, weight = FontWeight.Normal),
    Font(resId = R.font.literata_bold, weight = FontWeight.Bold),
)

fun readerHeadingTextStyle(
    baseSizeSp: Float,
    lineHeightMultiplier: Float = 1.62f,
    headingLevel: Int? = 1,
): TextStyle {
    val scale = when (headingLevel ?: 1) {
        1 -> 1.40f
        2 -> 1.25f
        3 -> 1.15f
        else -> 1.08f
    }
    val headingSize = baseSizeSp * scale
    val effectiveLineHeight = (lineHeightMultiplier * 0.86f).coerceIn(1.22f, 1.85f)
    return TextStyle(
        fontFamily = ReaderFontFamily,
        fontWeight = FontWeight.Bold,
        fontSynthesis = FontSynthesis.All,
        fontSize = headingSize.sp,
        lineHeight = (headingSize * effectiveLineHeight).sp,
    )
}

fun readerBodyTextStyle(
    baseSizeSp: Float,
    lineHeightMultiplier: Float = 1.62f,
): TextStyle = TextStyle(
    fontFamily = ReaderFontFamily,
    fontWeight = FontWeight.Normal,
    fontSynthesis = FontSynthesis.All,
    fontSize = baseSizeSp.sp,
    lineHeight = (baseSizeSp * lineHeightMultiplier.coerceIn(1.25f, 2.10f)).sp,
)
