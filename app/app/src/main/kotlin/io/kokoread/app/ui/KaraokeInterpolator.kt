// SPDX-License-Identifier: AGPL-3.0-or-later
package io.kokoread.app.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import io.kokoread.app.data.InlineStyleSpanDto
import kotlin.math.max

private val WORD_TOKEN_REGEX = Regex("\\S+")

private data class WordSlice(
    val startIndex: Int,
    val endIndex: Int,
    val startFraction: Float,
    val endFraction: Float,
)

private fun AnnotatedString.Builder.applyInlineFormattingSpans(
    textLength: Int,
    spans: List<InlineStyleSpanDto>,
    defaultBold: Boolean,
    defaultItalic: Boolean,
) {
    if (textLength <= 0) return
    if (spans.isEmpty()) {
        if (defaultBold || defaultItalic) {
            addStyle(
                style = SpanStyle(
                    fontWeight = if (defaultBold) FontWeight.Bold else null,
                    fontStyle = if (defaultItalic) FontStyle.Italic else null,
                ),
                start = 0,
                end = textLength,
            )
        }
        return
    }

    for (span in spans) {
        val start = span.start.coerceIn(0, textLength)
        val end = span.end.coerceIn(start, textLength)
        if (end <= start || (!span.bold && !span.italic)) continue
        addStyle(
            style = SpanStyle(
                fontWeight = if (span.bold) FontWeight.Bold else null,
                fontStyle = if (span.italic) FontStyle.Italic else null,
            ),
            start = start,
            end = end,
        )
    }
}

/**
 * Builds an [AnnotatedString] for non-active sentences preserving exact inline Bold and Italic ranges.
 */
fun buildRichFormattedAnnotatedString(
    text: String,
    baseColor: Color,
    spans: List<InlineStyleSpanDto> = emptyList(),
    defaultBold: Boolean = false,
    defaultItalic: Boolean = false,
): AnnotatedString {
    if (text.isEmpty()) return AnnotatedString("")
    return buildAnnotatedString {
        pushStyle(SpanStyle(color = baseColor))
        append(text)
        pop()
        applyInlineFormattingSpans(
            textLength = text.length,
            spans = spans,
            defaultBold = defaultBold,
            defaultItalic = defaultItalic,
        )
    }
}

/**
 * Builds an [AnnotatedString] with real-time word-level karaoke highlighting interpolated from
 * [positionMs] and [durationMs], layered seamlessly over inline Bold/Italic character spans.
 */
fun buildKaraokeAnnotatedString(
    text: String,
    positionMs: Long,
    durationMs: Long,
    spokenColor: Color,
    activeWordColor: Color,
    activeWordBackground: Color,
    upcomingColor: Color,
    spans: List<InlineStyleSpanDto> = emptyList(),
    defaultBold: Boolean = false,
    defaultItalic: Boolean = false,
): AnnotatedString {
    if (text.isEmpty()) return AnnotatedString("")
    if (durationMs <= 0L) {
        return buildRichFormattedAnnotatedString(
            text = text,
            baseColor = upcomingColor,
            spans = spans,
            defaultBold = defaultBold,
            defaultItalic = defaultItalic,
        )
    }

    val matches = WORD_TOKEN_REGEX.findAll(text).toList()
    if (matches.isEmpty()) {
        return buildRichFormattedAnnotatedString(
            text = text,
            baseColor = upcomingColor,
            spans = spans,
            defaultBold = defaultBold,
            defaultItalic = defaultItalic,
        )
    }

    val weights = FloatArray(matches.size)
    var totalWeight = 0f
    for ((idx, m) in matches.withIndex()) {
        val token = m.value
        val alphaNumCount = token.count { it.isLetterOrDigit() }
        val lastChar = token.lastOrNull()
        val pauseBonus = when (lastChar) {
            '.', '!', '?', '…', '—', '。', '！', '？' -> 3.5f
            ',', ';', ':', '，', '；', '、' -> 2.0f
            else -> 0f
        }
        val w = max(1, alphaNumCount).toFloat() + pauseBonus
        weights[idx] = w
        totalWeight += w
    }

    if (totalWeight <= 0f) totalWeight = 1f

    val slices = ArrayList<WordSlice>(matches.size)
    var cumulative = 0f
    for ((idx, m) in matches.withIndex()) {
        val startFrac = cumulative / totalWeight
        cumulative += weights[idx]
        val endFrac = (cumulative / totalWeight).coerceAtMost(1f)
        slices.add(
            WordSlice(
                startIndex = m.range.first,
                endIndex = m.range.last + 1,
                startFraction = startFrac,
                endFraction = endFrac,
            ),
        )
    }

    val progress = (positionMs.toFloat() / durationMs.toFloat()).coerceIn(0f, 1f)
    val activeIdx = slices.indexOfFirst { progress < it.endFraction }
        .let { if (it == -1) slices.lastIndex else it }

    return buildAnnotatedString {
        pushStyle(SpanStyle(color = upcomingColor))
        append(text)
        pop()

        // Apply Bold/Italic inline formatting ranges first so karaoke colors layer cleanly on top.
        applyInlineFormattingSpans(
            textLength = text.length,
            spans = spans,
            defaultBold = defaultBold,
            defaultItalic = defaultItalic,
        )

        for ((idx, slice) in slices.withIndex()) {
            when {
                idx < activeIdx -> {
                    addStyle(
                        style = SpanStyle(color = spokenColor),
                        start = slice.startIndex,
                        end = slice.endIndex,
                    )
                }
                idx == activeIdx -> {
                    addStyle(
                        style = SpanStyle(
                            color = activeWordColor,
                            background = activeWordBackground,
                            fontWeight = FontWeight.Bold,
                        ),
                        start = slice.startIndex,
                        end = slice.endIndex,
                    )
                }
            }
        }
    }
}
