package io.kokoread.app.ui.theme

import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import io.kokoread.app.R

/**
 * Dedicated open-source Literata serif font family strictly for book content in the Reader screen.
 * All Miuix UI chrome (Library, Player controls, Settings) retains FontFamily.Default.
 */
val ReaderFontFamily = FontFamily(
    Font(resId = R.font.literata_regular, weight = FontWeight.Normal),
    Font(resId = R.font.literata_bold, weight = FontWeight.Bold),
)

fun readerHeadingTextStyle(baseSizeSp: Float): TextStyle = TextStyle(
    fontFamily = ReaderFontFamily,
    fontWeight = FontWeight.Bold,
    fontSize = (baseSizeSp * 1.36f).sp,
    lineHeight = (baseSizeSp * 1.76f).sp,
)

fun readerBodyTextStyle(baseSizeSp: Float): TextStyle = TextStyle(
    fontFamily = ReaderFontFamily,
    fontWeight = FontWeight.Normal,
    fontSize = baseSizeSp.sp,
    lineHeight = (baseSizeSp * 1.62f).sp,
)
