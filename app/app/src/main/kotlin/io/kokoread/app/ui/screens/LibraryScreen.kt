// SPDX-License-Identifier: AGPL-3.0-or-later
package io.kokoread.app.ui.screens

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.input.nestedscroll.nestedScroll
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import coil3.compose.AsyncImage
import io.kokoread.app.data.BookItemDto
import io.kokoread.app.ui.KokoUiState
import top.yukonga.miuix.kmp.basic.Button
import top.yukonga.miuix.kmp.basic.ButtonDefaults
import top.yukonga.miuix.kmp.basic.Card
import top.yukonga.miuix.kmp.basic.CardDefaults
import top.yukonga.miuix.kmp.basic.Icon
import top.yukonga.miuix.kmp.basic.IconButton
import top.yukonga.miuix.kmp.basic.LinearProgressIndicator
import top.yukonga.miuix.kmp.basic.MiuixScrollBehavior
import top.yukonga.miuix.kmp.basic.Text
import top.yukonga.miuix.kmp.basic.TopAppBar
import top.yukonga.miuix.kmp.icon.MiuixIcons
import top.yukonga.miuix.kmp.icon.extended.Add
import top.yukonga.miuix.kmp.icon.extended.ContactsBook
import top.yukonga.miuix.kmp.icon.extended.Delete
import top.yukonga.miuix.kmp.icon.extended.Pause
import top.yukonga.miuix.kmp.icon.extended.Play
import top.yukonga.miuix.kmp.icon.extended.Refresh
import top.yukonga.miuix.kmp.icon.extended.Undo
import top.yukonga.miuix.kmp.icon.extended.UploadCloud
import top.yukonga.miuix.kmp.theme.MiuixTheme
import top.yukonga.miuix.kmp.utils.PressFeedbackType
import java.util.Locale
import kotlin.math.roundToInt

private val SUPPORTED_DOCUMENT_MIMES = arrayOf(
    "application/epub+zip",
    "application/pdf",
    "application/octet-stream",
    "*/*",
)

@Composable
fun LibraryContent(
    uiState: KokoUiState,
    bottomPadding: Dp,
    resolveCoverUrl: (String?) -> String?,
    onUploadUri: (android.net.Uri) -> Unit,
    onRefresh: () -> Unit,
    onOpenBook: (BookItemDto) -> Unit,
    onDeleteBook: (BookItemDto) -> Unit,
    onUndoDelete: () -> Unit,
    onResumeMiniPlayer: () -> Unit,
    onTogglePlayPause: () -> Unit,
) {
    val scrollBehavior = MiuixScrollBehavior()
    val documentPicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocument(),
    ) { uri ->
        if (uri != null) {
            onUploadUri(uri)
        }
    }

    val extraBottomSpace = when {
        uiState.activeBook != null && uiState.pendingDeleteBook != null -> 168.dp
        uiState.activeBook != null || uiState.pendingDeleteBook != null -> 96.dp
        else -> 24.dp
    }

    Column(modifier = Modifier.fillMaxSize()) {
        TopAppBar(
            title = "KokoRead",
            largeTitle = "Library",
            scrollBehavior = scrollBehavior,
            actions = {
                IconButton(
                    onClick = { documentPicker.launch(SUPPORTED_DOCUMENT_MIMES) },
                    enabled = !uiState.isUploadingBook,
                ) {
                    Icon(
                        imageVector = MiuixIcons.Add,
                        contentDescription = "Import EPUB or PDF",
                    )
                }
                Spacer(modifier = Modifier.width(4.dp))
                IconButton(
                    onClick = onRefresh,
                    enabled = !uiState.isLoadingLibrary,
                ) {
                    Icon(
                        imageVector = MiuixIcons.Refresh,
                        contentDescription = "Refresh Library",
                    )
                }
            },
        )

        Box(modifier = Modifier.weight(1f)) {
            LazyColumn(
                modifier = Modifier
                    .fillMaxSize()
                    .nestedScroll(scrollBehavior.nestedScrollConnection),
                contentPadding = PaddingValues(
                    start = 16.dp,
                    end = 16.dp,
                    top = 8.dp,
                    bottom = bottomPadding + extraBottomSpace,
                ),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                if (uiState.isUploadingBook || uiState.isLoadingLibrary) {
                    item(key = "loading_bar") {
                        Column(modifier = Modifier.fillMaxWidth()) {
                            LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
                            uiState.statusMessage?.let { msg ->
                                Spacer(modifier = Modifier.height(6.dp))
                                Text(
                                    text = msg,
                                    style = MiuixTheme.textStyles.footnote1,
                                    color = MiuixTheme.colorScheme.onSurfaceVariantSummary,
                                )
                            }
                        }
                    }
                }

                uiState.errorMessage?.let { errorMsg ->
                    item(key = "error_card") {
                        Card(
                            insideMargin = PaddingValues(14.dp),
                            colors = CardDefaults.defaultColors(
                                color = MiuixTheme.colorScheme.secondaryContainer,
                            ),
                        ) {
                            Text(
                                text = "Connection Notice",
                                style = MiuixTheme.textStyles.subtitle,
                                fontWeight = FontWeight.SemiBold,
                            )
                            Spacer(modifier = Modifier.height(4.dp))
                            Text(
                                text = errorMsg,
                                style = MiuixTheme.textStyles.body2,
                                color = MiuixTheme.colorScheme.onSurfaceVariantSummary,
                            )
                        }
                    }
                }

                if (uiState.books.isEmpty() && !uiState.isLoadingLibrary) {
                    item(key = "empty_library") {
                        Card(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(top = 20.dp),
                            insideMargin = PaddingValues(24.dp),
                        ) {
                            Column(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalAlignment = Alignment.CenterHorizontally,
                            ) {
                                Icon(
                                    imageVector = MiuixIcons.UploadCloud,
                                    contentDescription = null,
                                    modifier = Modifier.size(44.dp),
                                    tint = MiuixTheme.colorScheme.primary,
                                )
                                Spacer(modifier = Modifier.height(12.dp))
                                Text(
                                    text = "Your Library is Empty",
                                    style = MiuixTheme.textStyles.title3,
                                    fontWeight = FontWeight.SemiBold,
                                )
                                Spacer(modifier = Modifier.height(6.dp))
                                Text(
                                    text = "Upload any .epub or .pdf document to extract chapters, headings, cover thumbnails, and stream Kokoro v1.1 Opus narration over Tailscale.",
                                    style = MiuixTheme.textStyles.body2,
                                    color = MiuixTheme.colorScheme.onSurfaceVariantSummary,
                                )
                                Spacer(modifier = Modifier.height(18.dp))
                                Button(
                                    onClick = { documentPicker.launch(SUPPORTED_DOCUMENT_MIMES) },
                                    colors = ButtonDefaults.buttonColorsPrimary(),
                                ) {
                                    Icon(
                                        imageVector = MiuixIcons.Add,
                                        contentDescription = null,
                                        modifier = Modifier.size(18.dp),
                                        tint = MiuixTheme.colorScheme.onPrimary,
                                    )
                                    Spacer(modifier = Modifier.width(8.dp))
                                    Text(
                                        text = "Import Book (.epub / .pdf)",
                                        color = MiuixTheme.colorScheme.onPrimary,
                                        fontWeight = FontWeight.Medium,
                                    )
                                }
                            }
                        }
                    }
                } else {
                    items(
                        items = uiState.books,
                        key = { it.bookId },
                    ) { book ->
                        BookLibraryCard(
                            book = book,
                            coverUrl = resolveCoverUrl(book.coverUrl),
                            onClick = { onOpenBook(book) },
                            onDeleteClick = { onDeleteBook(book) },
                        )
                    }
                }
            }

            // Bottom floating stack: 5-second Miuix Undo bar + active Mini-Player dock
            Column(
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .fillMaxWidth()
                    .padding(
                        start = 16.dp,
                        end = 16.dp,
                        bottom = bottomPadding + 10.dp,
                    ),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                uiState.pendingDeleteBook?.let { deletedBook ->
                    MiuixUndoDeleteBar(
                        bookTitle = deletedBook.title,
                        onUndo = onUndoDelete,
                    )
                }

                uiState.activeBook?.let { activeBook ->
                    Card(
                        modifier = Modifier.fillMaxWidth(),
                        cornerRadius = 18.dp,
                        insideMargin = PaddingValues(horizontal = 14.dp, vertical = 10.dp),
                        colors = CardDefaults.defaultColors(
                            color = MiuixTheme.colorScheme.primaryContainer,
                        ),
                        pressFeedbackType = PressFeedbackType.Sink,
                        showIndication = true,
                        onClick = onResumeMiniPlayer,
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    text = activeBook.title,
                                    style = MiuixTheme.textStyles.subtitle,
                                    fontWeight = FontWeight.SemiBold,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                                val pct = (
                                    activeBook.overallProgressFraction(
                                        chapterIdx = uiState.activeChapterIdx,
                                        sentenceIdx = uiState.activeSentenceIdx,
                                        countCurrentSentence = true,
                                    ) * 100f
                                ).roundToInt()
                                Text(
                                    text = "Ch ${uiState.activeChapterIdx + 1} · Sent ${uiState.activeSentenceIdx + 1} · $pct% · ${uiState.activeModel} / ${uiState.activeVoice}",
                                    style = MiuixTheme.textStyles.footnote1,
                                    color = MiuixTheme.colorScheme.onSurfaceVariantSummary,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                            Spacer(modifier = Modifier.width(8.dp))
                            IconButton(onClick = onTogglePlayPause) {
                                Icon(
                                    imageVector = if (uiState.isPlaying) MiuixIcons.Pause else MiuixIcons.Play,
                                    contentDescription = if (uiState.isPlaying) "Pause" else "Play",
                                    tint = MiuixTheme.colorScheme.primary,
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun MiuixUndoDeleteBar(
    bookTitle: String,
    onUndo: () -> Unit,
) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        cornerRadius = 16.dp,
        insideMargin = PaddingValues(horizontal = 14.dp, vertical = 10.dp),
        colors = CardDefaults.defaultColors(
            color = MiuixTheme.colorScheme.surfaceContainerHighest,
        ),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = "Deleted \"$bookTitle\"",
                    style = MiuixTheme.textStyles.body2,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(
                    text = "Removing from server & cache in 5s…",
                    style = MiuixTheme.textStyles.footnote1,
                    color = MiuixTheme.colorScheme.onSurfaceVariantSummary,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Spacer(modifier = Modifier.width(10.dp))
            Button(
                onClick = onUndo,
                colors = ButtonDefaults.buttonColorsPrimary(),
                minHeight = 36.dp,
                insideMargin = PaddingValues(horizontal = 14.dp, vertical = 6.dp),
            ) {
                Icon(
                    imageVector = MiuixIcons.Undo,
                    contentDescription = null,
                    modifier = Modifier.size(16.dp),
                    tint = MiuixTheme.colorScheme.onPrimary,
                )
                Spacer(modifier = Modifier.width(6.dp))
                Text(
                    text = "Undo",
                    color = MiuixTheme.colorScheme.onPrimary,
                    fontWeight = FontWeight.SemiBold,
                )
            }
        }
    }
}

@Composable
private fun BookLibraryCard(
    book: BookItemDto,
    coverUrl: String?,
    onClick: () -> Unit,
    onDeleteClick: () -> Unit,
) {
    val started = book.progress.chapterIdx > 0 || book.progress.sentenceIdx > 0
    val bookFraction = book.overallProgressFraction(
        chapterIdx = book.progress.chapterIdx,
        sentenceIdx = book.progress.sentenceIdx,
        countCurrentSentence = started,
    )
    val percentLabel = "${(bookFraction * 100f).roundToInt()}%"
    val formatBadge = book.format.uppercase(Locale.ROOT)

    Card(
        modifier = Modifier.fillMaxWidth(),
        insideMargin = PaddingValues(14.dp),
        pressFeedbackType = PressFeedbackType.Sink,
        showIndication = true,
        onClick = onClick,
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                modifier = Modifier
                    .size(width = 64.dp, height = 92.dp)
                    .clip(RoundedCornerShape(10.dp))
                    .background(MiuixTheme.colorScheme.secondaryContainer),
                contentAlignment = Alignment.Center,
            ) {
                if (coverUrl != null) {
                    AsyncImage(
                        model = coverUrl,
                        contentDescription = "${book.title} cover",
                        contentScale = ContentScale.Crop,
                        modifier = Modifier.fillMaxSize(),
                    )
                } else {
                    Icon(
                        imageVector = MiuixIcons.ContactsBook,
                        contentDescription = null,
                        modifier = Modifier.size(28.dp),
                        tint = MiuixTheme.colorScheme.primary,
                    )
                }
            }

            Spacer(modifier = Modifier.width(14.dp))

            Column(modifier = Modifier.weight(1f)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Box(
                        modifier = Modifier
                            .clip(RoundedCornerShape(6.dp))
                            .background(MiuixTheme.colorScheme.tertiaryContainer)
                            .padding(horizontal = 6.dp, vertical = 2.dp),
                    ) {
                        Text(
                            text = formatBadge,
                            style = MiuixTheme.textStyles.footnote1,
                            fontWeight = FontWeight.Bold,
                            color = MiuixTheme.colorScheme.onTertiaryContainer,
                        )
                    }
                    Spacer(modifier = Modifier.width(8.dp))
                    Text(
                        text = book.title,
                        style = MiuixTheme.textStyles.title4,
                        fontWeight = FontWeight.SemiBold,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f),
                    )
                }
                Spacer(modifier = Modifier.height(2.dp))
                Text(
                    text = book.author,
                    style = MiuixTheme.textStyles.body2,
                    color = MiuixTheme.colorScheme.onSurfaceVariantSummary,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Spacer(modifier = Modifier.height(8.dp))
                val modelLabel = book.progress.model?.let { "$it · " }.orEmpty()
                Text(
                    text = "Ch ${book.progress.chapterIdx + 1}/${book.chapterCount} · $percentLabel · $modelLabel${book.progress.voice}",
                    style = MiuixTheme.textStyles.footnote1,
                    color = MiuixTheme.colorScheme.onSurfaceVariantSummary,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Spacer(modifier = Modifier.height(6.dp))
                LinearProgressIndicator(
                    progress = bookFraction.coerceIn(if (started) 0.02f else 0f, 1.0f),
                    modifier = Modifier.fillMaxWidth(),
                )
            }

            Spacer(modifier = Modifier.width(6.dp))
            IconButton(onClick = onDeleteClick) {
                Icon(
                    imageVector = MiuixIcons.Delete,
                    contentDescription = "Delete ${book.title}",
                    tint = MiuixTheme.colorScheme.onSurfaceVariantActions,
                )
            }
        }
    }
}
