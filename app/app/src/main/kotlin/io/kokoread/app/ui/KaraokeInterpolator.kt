package io.kokoread.app.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import kotlin.math.max

private val WORD_TOKEN_REGEX = Regex("\\S+")

private data class WordSlice(
    val startIndex: Int,
    val endIndex: Int,
    val startFraction: Float,
    val endFraction: Float,
)

/**
 * Builds an [AnnotatedString] with real-time word-level karaoke highlighting interpolated from
 * [positionMs] and [durationMs], weighting each word by character length and punctuation pauses.
 */
fun buildKaraokeAnnotatedString(
    text: String,
    positionMs: Long,
    durationMs: Long,
    spokenColor: Color,
    activeWordColor: Color,
    activeWordBackground: Color,
    upcomingColor: Color,
): AnnotatedString {
    if (text.isEmpty()) return AnnotatedString("")
    if (durationMs <= 0L) {
        return buildAnnotatedString {
            pushStyle(SpanStyle(color = upcomingColor))
            append(text)
            pop()
        }
    }

    val matches = WORD_TOKEN_REGEX.findAll(text).toList()
    if (matches.isEmpty()) {
        return AnnotatedString(text)
    }

    val weights = FloatArray(matches.size)
    var totalWeight = 0f
    for ((idx, m) in matches.withIndex()) {
        val token = m.value
        val alphaNumCount = token.count { it.isLetterOrDigit() }
        val lastChar = token.lastOrNull()
        val pauseBonus = when (lastChar) {
            '.', '!', '?', '…', '—' -> 3.5f
            ',', ';', ':' -> 2.0f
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
