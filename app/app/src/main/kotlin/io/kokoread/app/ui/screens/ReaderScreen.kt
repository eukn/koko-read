// SPDX-License-Identifier: AGPL-3.0-or-later
package io.kokoread.app.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.rememberTransformableState
import androidx.compose.foundation.gestures.transformable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil3.compose.AsyncImage
import coil3.request.ImageRequest
import coil3.request.crossfade
import io.kokoread.app.data.AppSettings
import io.kokoread.app.data.BookItemDto
import io.kokoread.app.data.ModelInfoDto
import io.kokoread.app.data.SentenceDto
import io.kokoread.app.player.AmbientTrack
import io.kokoread.app.ui.KokoUiState
import io.kokoread.app.ui.buildKaraokeAnnotatedString
import io.kokoread.app.ui.buildRichFormattedAnnotatedString
import io.kokoread.app.ui.components.SuperBottomSheet
import io.kokoread.app.ui.theme.ReaderThemeMode
import io.kokoread.app.ui.theme.readerBodyTextStyle
import io.kokoread.app.ui.theme.readerHeadingTextStyle
import io.kokoread.app.ui.theme.rememberReaderThemeController
import top.yukonga.miuix.kmp.basic.Button
import top.yukonga.miuix.kmp.basic.ButtonDefaults
import top.yukonga.miuix.kmp.basic.Card
import top.yukonga.miuix.kmp.basic.CardDefaults
import top.yukonga.miuix.kmp.basic.CircularProgressIndicator
import top.yukonga.miuix.kmp.basic.HorizontalDivider
import top.yukonga.miuix.kmp.basic.Icon
import top.yukonga.miuix.kmp.basic.IconButton
import top.yukonga.miuix.kmp.basic.LinearProgressIndicator
import top.yukonga.miuix.kmp.basic.Scaffold
import top.yukonga.miuix.kmp.basic.Slider
import top.yukonga.miuix.kmp.basic.SmallTopAppBar
import top.yukonga.miuix.kmp.basic.TabRow
import top.yukonga.miuix.kmp.basic.Text
import top.yukonga.miuix.kmp.basic.TextButton
import top.yukonga.miuix.kmp.basic.TextField
import top.yukonga.miuix.kmp.icon.MiuixIcons
import top.yukonga.miuix.kmp.icon.extended.Back
import top.yukonga.miuix.kmp.icon.extended.ChevronBackward
import top.yukonga.miuix.kmp.icon.extended.ChevronForward
import top.yukonga.miuix.kmp.icon.extended.ContactsBook
import top.yukonga.miuix.kmp.icon.extended.Delete
import top.yukonga.miuix.kmp.icon.extended.Image
import top.yukonga.miuix.kmp.icon.extended.ListView
import top.yukonga.miuix.kmp.icon.extended.Music
import top.yukonga.miuix.kmp.icon.extended.Pause
import top.yukonga.miuix.kmp.icon.extended.Play
import top.yukonga.miuix.kmp.icon.extended.Theme
import top.yukonga.miuix.kmp.preference.OverlayDropdownPreference
import top.yukonga.miuix.kmp.theme.MiuixTheme
import top.yukonga.miuix.kmp.utils.PressFeedbackType
import java.util.Locale
import kotlin.math.roundToInt

private enum class PdfReaderMode {
    TEXT_MODE,
    ORIGINAL_PAGE,
}

@Composable
fun ReaderScreen(
    uiState: KokoUiState,
    settings: AppSettings,
    resolveBookAssetUrl: (String, String) -> String,
    resolvePdfPageRenderUrl: (String, Int) -> String,
    onBack: () -> Unit,
    onDeleteBook: (BookItemDto) -> Unit,
    onSentenceTap: (Int) -> Unit,
    onTogglePlayPause: () -> Unit,
    onStepSentence: (Int) -> Unit,
    onStepChapter: (Int) -> Unit,
    onSelectChapter: (Int) -> Unit,
    onSelectModel: (String) -> Unit,
    onSelectVoice: (String) -> Unit,
    onSpeedChange: (Float) -> Unit,
    onFontSizeChange: (Float) -> Unit,
    onLineHeightChange: (Float) -> Unit,
    onParagraphSpacingChange: (Float) -> Unit,
    onThemeModeChange: (ReaderThemeMode) -> Unit,
    onResetAppearanceDefaults: () -> Unit,
    onAmbientTrackChange: (AmbientTrack) -> Unit,
    onAmbientVolumeChange: (Float) -> Unit,
) {
    BackHandler(onBack = onBack)

    val book = uiState.activeBook ?: return
    val chapter = uiState.activeChapter
    val isPdfBook = book.format.equals("pdf", ignoreCase = true)
    val listState = rememberLazyListState()
    val tocListState = rememberLazyListState()

    var showChaptersSheet by remember { mutableStateOf(false) }
    var showAppearanceSheet by remember { mutableStateOf(false) }
    var showAudioMixerSheet by remember { mutableStateOf(false) }
    var tocQuery by remember { mutableStateOf("") }

    var pdfMode by rememberSaveable(book.bookId) { mutableStateOf(PdfReaderMode.TEXT_MODE) }
    var viewingPdfPage by rememberSaveable(book.bookId) { mutableIntStateOf(1) }
    var manualPageOverride by remember(book.bookId) { mutableStateOf(false) }

    val totalPdfPages = remember(book.pageCount, chapter) {
        val maxInChapter = chapter?.sentences?.mapNotNull { it.pageNum }?.maxOrNull() ?: 1
        (book.pageCount ?: maxInChapter).coerceAtLeast(1)
    }
    val activeSentencePage = remember(chapter, uiState.activeSentenceIdx, totalPdfPages) {
        val rawPage = chapter?.sentences?.getOrNull(uiState.activeSentenceIdx)?.pageNum ?: 1
        rawPage.coerceIn(1, totalPdfPages)
    }

    val readerThemeController = rememberReaderThemeController(settings.readerThemeMode)

    LaunchedEffect(chapter?.chapterIdx, uiState.activeSentenceIdx, pdfMode) {
        if (pdfMode == PdfReaderMode.TEXT_MODE) {
            val sentences = chapter?.sentences ?: return@LaunchedEffect
            val idx = uiState.activeSentenceIdx
            if (idx in sentences.indices && !listState.isScrollInProgress) {
                listState.animateScrollToItem(index = idx, scrollOffset = -180)
            }
        } else if (!manualPageOverride) {
            viewingPdfPage = activeSentencePage
        }
    }

    LaunchedEffect(showChaptersSheet) {
        if (showChaptersSheet) {
            tocQuery = ""
            val targetIdx = book.chapters.indexOfFirst { it.chapterIdx == uiState.activeChapterIdx }
            if (targetIdx >= 0) {
                tocListState.scrollToItem((targetIdx - 2).coerceAtLeast(0))
            }
        }
    }

    fun switchToOriginalPdfPage(targetPage: Int = activeSentencePage) {
        viewingPdfPage = targetPage.coerceIn(1, totalPdfPages)
        manualPageOverride = targetPage != activeSentencePage
        pdfMode = PdfReaderMode.ORIGINAL_PAGE
    }

    MiuixTheme(controller = readerThemeController) {
        Scaffold(
            topBar = {
                SmallTopAppBar(
                    title = chapter?.title ?: book.title,
                    navigationIcon = {
                        IconButton(onClick = onBack) {
                            Icon(
                                imageVector = MiuixIcons.Back,
                                contentDescription = "Back to Library",
                            )
                        }
                    },
                    actions = {
                        if (isPdfBook) {
                            IconButton(
                                onClick = {
                                    if (pdfMode == PdfReaderMode.TEXT_MODE) {
                                        switchToOriginalPdfPage(activeSentencePage)
                                    } else {
                                        pdfMode = PdfReaderMode.TEXT_MODE
                                    }
                                },
                            ) {
                                Icon(
                                    imageVector = if (pdfMode == PdfReaderMode.TEXT_MODE) {
                                        MiuixIcons.Image
                                    } else {
                                        MiuixIcons.ContactsBook
                                    },
                                    contentDescription = if (pdfMode == PdfReaderMode.TEXT_MODE) {
                                        "Original PDF Page View"
                                    } else {
                                        "Reflowable Text & Karaoke Mode"
                                    },
                                    tint = if (pdfMode == PdfReaderMode.ORIGINAL_PAGE) {
                                        MiuixTheme.colorScheme.primary
                                    } else {
                                        MiuixTheme.colorScheme.onSurface
                                    },
                                )
                            }
                            Spacer(modifier = Modifier.width(2.dp))
                        }
                        IconButton(onClick = { showChaptersSheet = true }) {
                            Icon(
                                imageVector = MiuixIcons.ListView,
                                contentDescription = "Table of Contents",
                            )
                        }
                        Spacer(modifier = Modifier.width(2.dp))
                        IconButton(onClick = { showAppearanceSheet = true }) {
                            Icon(
                                imageVector = MiuixIcons.Theme,
                                contentDescription = "Reader Appearance & Typography",
                            )
                        }
                        Spacer(modifier = Modifier.width(2.dp))
                        IconButton(onClick = { showAudioMixerSheet = true }) {
                            Icon(
                                imageVector = MiuixIcons.Music,
                                contentDescription = "Model, Voice & Ambient Mixer",
                            )
                        }
                        Spacer(modifier = Modifier.width(2.dp))
                        IconButton(onClick = { onDeleteBook(book) }) {
                            Icon(
                                imageVector = MiuixIcons.Delete,
                                contentDescription = "Delete Book",
                                tint = MiuixTheme.colorScheme.error,
                            )
                        }
                    },
                )
            },
            bottomBar = {
                ReaderTransportBar(
                    uiState = uiState,
                    onTogglePlayPause = onTogglePlayPause,
                    onStepSentence = onStepSentence,
                    onStepChapter = onStepChapter,
                    onOpenToc = { showChaptersSheet = true },
                    onOpenAudioMixer = { showAudioMixerSheet = true },
                )
            },
        ) { paddingValues ->
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .background(MiuixTheme.colorScheme.background)
                    .padding(
                        top = paddingValues.calculateTopPadding(),
                        bottom = paddingValues.calculateBottomPadding(),
                    ),
            ) {
                if (isPdfBook) {
                    val modeTabs = remember(activeSentencePage) {
                        listOf("Text Mode", "Original Page (p.$activeSentencePage)")
                    }
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 16.dp, vertical = 6.dp),
                    ) {
                        TabRow(
                            tabs = modeTabs,
                            selectedTabIndex = if (pdfMode == PdfReaderMode.TEXT_MODE) 0 else 1,
                            onTabSelected = { idx ->
                                if (idx == 0) {
                                    pdfMode = PdfReaderMode.TEXT_MODE
                                } else {
                                    switchToOriginalPdfPage(activeSentencePage)
                                }
                            },
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                }

                Box(modifier = Modifier.weight(1f).fillMaxWidth()) {
                    if (isPdfBook && pdfMode == PdfReaderMode.ORIGINAL_PAGE) {
                        PdfOriginalPageViewer(
                            pageImageUrl = resolvePdfPageRenderUrl(book.bookId, viewingPdfPage),
                            currentPage = viewingPdfPage,
                            totalPages = totalPdfPages,
                            activeAudioPage = activeSentencePage,
                            onPrevPage = {
                                if (viewingPdfPage > 1) {
                                    viewingPdfPage -= 1
                                    manualPageOverride = viewingPdfPage != activeSentencePage
                                }
                            },
                            onNextPage = {
                                if (viewingPdfPage < totalPdfPages) {
                                    viewingPdfPage += 1
                                    manualPageOverride = viewingPdfPage != activeSentencePage
                                }
                            },
                            onSyncToAudioPage = {
                                viewingPdfPage = activeSentencePage
                                manualPageOverride = false
                            },
                        )
                    } else if (uiState.isLoadingChapter && chapter == null) {
                        Box(
                            modifier = Modifier.fillMaxSize(),
                            contentAlignment = Alignment.Center,
                        ) {
                            CircularProgressIndicator()
                        }
                    } else if (chapter != null) {
                        val sentences = chapter.sentences
                        val paragraphGapDp = settings.readerParagraphSpacingDp.dp
                        val headingGapDp = (settings.readerParagraphSpacingDp * 1.38f).dp

                        LazyColumn(
                            state = listState,
                            modifier = Modifier.fillMaxSize(),
                            contentPadding = PaddingValues(
                                start = 20.dp,
                                end = 20.dp,
                                top = 12.dp,
                                bottom = 36.dp,
                            ),
                        ) {
                            itemsIndexed(
                                items = sentences,
                                key = { _, item -> "${chapter.chapterIdx}_${item.sentenceIdx}" },
                            ) { index, sentence ->
                                val prevSentence = sentences.getOrNull(index - 1)
                                val prevParagraphId = prevSentence?.paragraphId
                                val isNewParagraph = index > 0 && sentence.paragraphId != prevParagraphId

                                if (isNewParagraph) {
                                    Spacer(
                                        modifier = Modifier.height(
                                            if (sentence.isHeading) headingGapDp else paragraphGapDp,
                                        ),
                                    )
                                } else if (index > 0) {
                                    Spacer(modifier = Modifier.height(4.dp))
                                }

                                // Subtle page-transition marker for PDFs in Text Mode
                                val sPage = sentence.pageNum
                                if (isPdfBook && sPage != null && (index == 0 || sPage != prevSentence?.pageNum)) {
                                    Row(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .padding(bottom = 6.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Text(
                                            text = "PDF Page $sPage · View diagram/layout",
                                            style = MiuixTheme.textStyles.footnote1,
                                            color = MiuixTheme.colorScheme.primary,
                                            modifier = Modifier
                                                .clip(RoundedCornerShape(6.dp))
                                                .clickable { switchToOriginalPdfPage(sPage) }
                                                .padding(horizontal = 6.dp, vertical = 2.dp),
                                        )
                                    }
                                }

                                // Inline EPUB illustrations preceding this paragraph
                                val inlineAssets = sentence.effectiveImageAssets()
                                if (inlineAssets.isNotEmpty()) {
                                    inlineAssets.forEach { assetRelPath ->
                                        ReaderInlineIllustrationCard(
                                            imageUrl = resolveBookAssetUrl(book.bookId, assetRelPath),
                                        )
                                        Spacer(modifier = Modifier.height(12.dp))
                                    }
                                }

                                ReaderSentenceRow(
                                    sentence = sentence,
                                    isActive = sentence.sentenceIdx == uiState.activeSentenceIdx,
                                    positionMs = uiState.currentPositionMs,
                                    fallbackDurationMs = uiState.currentDurationMs,
                                    baseFontSizeSp = settings.readerFontSizeSp,
                                    lineHeightMultiplier = settings.readerLineHeightMultiplier,
                                    onClick = { onSentenceTap(sentence.sentenceIdx) },
                                )

                                if (sentence.isHeading) {
                                    val afterHeadingSpace = when (sentence.headingLevel ?: 1) {
                                        1 -> 12.dp
                                        2 -> 8.dp
                                        else -> 6.dp
                                    }
                                    Spacer(modifier = Modifier.height(afterHeadingSpace))
                                }
                            }

                            if (chapter.trailingImages.isNotEmpty()) {
                                items(
                                    items = chapter.trailingImages,
                                    key = { "trailing_img_${chapter.chapterIdx}_$it" },
                                ) { assetRelPath ->
                                    Spacer(modifier = Modifier.height(14.dp))
                                    ReaderInlineIllustrationCard(
                                        imageUrl = resolveBookAssetUrl(book.bookId, assetRelPath),
                                    )
                                }
                            }
                        }
                    }
                }
            }

            // 1. Hierarchical Table of Contents (TOC) Quick-Jump Sheet
            val bookPercent = (
                book.overallProgressFraction(
                    chapterIdx = uiState.activeChapterIdx,
                    sentenceIdx = uiState.activeSentenceIdx,
                    countCurrentSentence = true,
                ) * 100f
            ).roundToInt()

            SuperBottomSheet(
                show = showChaptersSheet,
                title = "Contents · ${book.chapterCount} Sections ($bookPercent%)",
                onDismissRequest = { showChaptersSheet = false },
            ) {
                val filteredChapters = remember(book.chapters, tocQuery) {
                    val trimmed = tocQuery.trim()
                    if (trimmed.isEmpty()) {
                        book.chapters
                    } else {
                        book.chapters.filter { it.title.contains(trimmed, ignoreCase = true) }
                    }
                }

                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 14.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    if (book.chapters.size > 6) {
                        TextField(
                            value = tocQuery,
                            onValueChange = { tocQuery = it },
                            label = "Jump to chapter or section…",
                            singleLine = true,
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }

                    LazyColumn(
                        state = tocListState,
                        modifier = Modifier
                            .fillMaxWidth()
                            .heightIn(max = 420.dp),
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        items(
                            items = filteredChapters,
                            key = { "toc_${it.chapterIdx}" },
                        ) { chSummary ->
                            val selected = chSummary.chapterIdx == uiState.activeChapterIdx
                            val indentDp = (chSummary.tocLevel.coerceIn(0, 3) * 14).dp
                            Card(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(start = indentDp),
                                insideMargin = PaddingValues(horizontal = 14.dp, vertical = 11.dp),
                                colors = CardDefaults.defaultColors(
                                    color = if (selected) {
                                        MiuixTheme.colorScheme.primaryContainer
                                    } else {
                                        MiuixTheme.colorScheme.surfaceVariant
                                    },
                                ),
                                pressFeedbackType = PressFeedbackType.Sink,
                                showIndication = true,
                                onClick = {
                                    showChaptersSheet = false
                                    manualPageOverride = false
                                    onSelectChapter(chSummary.chapterIdx)
                                },
                            ) {
                                Column(modifier = Modifier.fillMaxWidth()) {
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Text(
                                            text = chSummary.title,
                                            style = MiuixTheme.textStyles.body1,
                                            fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal,
                                            color = if (selected) {
                                                MiuixTheme.colorScheme.onPrimaryContainer
                                            } else {
                                                MiuixTheme.colorScheme.onSurface
                                            },
                                            modifier = Modifier.weight(1f),
                                            maxLines = 2,
                                            overflow = TextOverflow.Ellipsis,
                                        )
                                        Spacer(modifier = Modifier.width(8.dp))
                                        Text(
                                            text = "${chSummary.sentenceCount} sent.",
                                            style = MiuixTheme.textStyles.footnote1,
                                            color = MiuixTheme.colorScheme.onSurfaceVariantSummary,
                                        )
                                    }
                                    if (selected) {
                                        Spacer(modifier = Modifier.height(4.dp))
                                        Text(
                                            text = "Reading now · Sentence ${uiState.activeSentenceIdx + 1} of ${chSummary.sentenceCount.coerceAtLeast(1)}",
                                            style = MiuixTheme.textStyles.footnote1,
                                            fontWeight = FontWeight.Medium,
                                            color = MiuixTheme.colorScheme.primary,
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // 2. Reader Appearance & Literata Typography Sheet (Miuix ONLY)
            SuperBottomSheet(
                show = showAppearanceSheet,
                title = "Reader Appearance",
                onDismissRequest = { showAppearanceSheet = false },
            ) {
                val themeModes = ReaderThemeMode.entries
                val selectedThemeIdx = themeModes.indexOf(settings.readerThemeMode).coerceAtLeast(0)

                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .verticalScroll(rememberScrollState())
                        .padding(bottom = 20.dp),
                    verticalArrangement = Arrangement.spacedBy(14.dp),
                ) {
                    Card(insideMargin = PaddingValues(14.dp)) {
                        Text(
                            text = "Contrast Theme",
                            style = MiuixTheme.textStyles.body1,
                            fontWeight = FontWeight.Medium,
                        )
                        Spacer(modifier = Modifier.height(10.dp))
                        TabRow(
                            tabs = themeModes.map { it.label },
                            selectedTabIndex = selectedThemeIdx,
                            onTabSelected = { idx ->
                                themeModes.getOrNull(idx)?.let(onThemeModeChange)
                            },
                            modifier = Modifier.fillMaxWidth(),
                        )
                        Spacer(modifier = Modifier.height(12.dp))
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceEvenly,
                        ) {
                            themeModes.forEach { mode ->
                                val isChosen = mode == settings.readerThemeMode
                                Column(
                                    horizontalAlignment = Alignment.CenterHorizontally,
                                    modifier = Modifier
                                        .clip(RoundedCornerShape(10.dp))
                                        .clickable { onThemeModeChange(mode) }
                                        .padding(horizontal = 8.dp, vertical = 4.dp),
                                ) {
                                    Box(
                                        modifier = Modifier
                                            .size(34.dp)
                                            .clip(CircleShape)
                                            .background(mode.swatchBg)
                                            .border(
                                                width = if (isChosen) 2.5.dp else 1.dp,
                                                color = if (isChosen) {
                                                    MiuixTheme.colorScheme.primary
                                                } else {
                                                    MiuixTheme.colorScheme.outline
                                                },
                                                shape = CircleShape,
                                            ),
                                        contentAlignment = Alignment.Center,
                                    ) {
                                        Text(
                                            text = "Aa",
                                            style = MiuixTheme.textStyles.footnote1,
                                            fontWeight = FontWeight.Bold,
                                            color = mode.swatchFg,
                                        )
                                    }
                                }
                            }
                        }
                    }

                    Card(insideMargin = PaddingValues(16.dp)) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text(
                                text = "Literata Font Size",
                                style = MiuixTheme.textStyles.body1,
                                fontWeight = FontWeight.Medium,
                            )
                            Text(
                                text = "${settings.readerFontSizeSp.roundToInt()} sp",
                                style = MiuixTheme.textStyles.body2,
                                color = MiuixTheme.colorScheme.primary,
                                fontWeight = FontWeight.SemiBold,
                            )
                        }
                        Spacer(modifier = Modifier.height(8.dp))
                        Slider(
                            value = settings.readerFontSizeSp,
                            valueRange = 14f..30f,
                            onValueChange = onFontSizeChange,
                        )

                        Spacer(modifier = Modifier.height(14.dp))
                        HorizontalDivider()
                        Spacer(modifier = Modifier.height(14.dp))

                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text(
                                text = "Line Height",
                                style = MiuixTheme.textStyles.body1,
                                fontWeight = FontWeight.Medium,
                            )
                            Text(
                                text = String.format(
                                    Locale.US,
                                    "%.2fx",
                                    settings.readerLineHeightMultiplier,
                                ),
                                style = MiuixTheme.textStyles.body2,
                                color = MiuixTheme.colorScheme.primary,
                                fontWeight = FontWeight.SemiBold,
                            )
                        }
                        Spacer(modifier = Modifier.height(8.dp))
                        Slider(
                            value = settings.readerLineHeightMultiplier,
                            valueRange = 1.25f..2.10f,
                            onValueChange = onLineHeightChange,
                        )

                        Spacer(modifier = Modifier.height(14.dp))
                        HorizontalDivider()
                        Spacer(modifier = Modifier.height(14.dp))

                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text(
                                text = "Paragraph Spacing",
                                style = MiuixTheme.textStyles.body1,
                                fontWeight = FontWeight.Medium,
                            )
                            Text(
                                text = "${settings.readerParagraphSpacingDp.roundToInt()} dp",
                                style = MiuixTheme.textStyles.body2,
                                color = MiuixTheme.colorScheme.primary,
                                fontWeight = FontWeight.SemiBold,
                            )
                        }
                        Spacer(modifier = Modifier.height(8.dp))
                        Slider(
                            value = settings.readerParagraphSpacingDp,
                            valueRange = 4f..32f,
                            onValueChange = onParagraphSpacingChange,
                        )
                    }

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.End,
                    ) {
                        TextButton(
                            text = "Reset Appearance Defaults",
                            onClick = onResetAppearanceDefaults,
                        )
                    }
                }
            }

            // 3. Model, Voice, Speed & Ambient Audio Mixer Sheet
            SuperBottomSheet(
                show = showAudioMixerSheet,
                title = "Model, Voice & Ambient Mixer",
                onDismissRequest = { showAudioMixerSheet = false },
            ) {
                val models: List<ModelInfoDto> = remember(uiState.availableModels, uiState.activeModel) {
                    uiState.availableModels.ifEmpty {
                        listOf(
                            ModelInfoDto(
                                id = uiState.activeModel,
                                filename = "${uiState.activeModel}.onnx",
                                voicesFile = "voices.bin",
                                voiceCount = uiState.availableVoices.size,
                                voices = uiState.availableVoices,
                            ),
                        )
                    }
                }
                val currentModelIdx = remember(models, uiState.activeModel) {
                    models.indexOfFirst { it.id == uiState.activeModel }.coerceAtLeast(0)
                }
                val currentModelEntry = models.getOrNull(currentModelIdx)
                val modelLabels = remember(models) {
                    models.map { "${it.id} (${it.voiceCount} voices)" }
                }

                val voices = remember(uiState.availableModels, uiState.activeModel, uiState.availableVoices) {
                    uiState.voicesForModel(uiState.activeModel)
                }
                val currentVoiceIndex = remember(voices, uiState.activeVoice) {
                    voices.indexOf(uiState.activeVoice).coerceAtLeast(0)
                }

                val ambientOptions = AmbientTrack.entries
                val ambientSelectedIdx = ambientOptions.indexOf(settings.ambientTrack).coerceAtLeast(0)

                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .verticalScroll(rememberScrollState())
                        .padding(bottom = 20.dp),
                    verticalArrangement = Arrangement.spacedBy(14.dp),
                ) {
                    Card(insideMargin = PaddingValues(vertical = 4.dp)) {
                        OverlayDropdownPreference(
                            title = "Kokoro ONNX Model",
                            summary = currentModelEntry?.let { "${it.filename} · ${it.voicesFile}" }
                                ?: "Select server ONNX model",
                            items = modelLabels,
                            selectedIndex = currentModelIdx,
                            renderInRootScaffold = true,
                            onSelectedIndexChange = { idx ->
                                models.getOrNull(idx)?.id?.let(onSelectModel)
                            },
                        )
                        HorizontalDivider(modifier = Modifier.padding(horizontal = 16.dp))
                        OverlayDropdownPreference(
                            title = "Voice (${voices.size} available)",
                            summary = "Scoped to ${uiState.activeModel} · cached offline via Media3",
                            items = voices,
                            selectedIndex = currentVoiceIndex,
                            renderInRootScaffold = true,
                            onSelectedIndexChange = { idx ->
                                voices.getOrNull(idx)?.let(onSelectVoice)
                            },
                        )
                    }

                    Card(insideMargin = PaddingValues(16.dp)) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text(
                                text = "Narration Speed",
                                style = MiuixTheme.textStyles.body1,
                                fontWeight = FontWeight.Medium,
                            )
                            Text(
                                text = String.format(Locale.US, "%.2fx", settings.playbackSpeed),
                                style = MiuixTheme.textStyles.body2,
                                color = MiuixTheme.colorScheme.primary,
                                fontWeight = FontWeight.SemiBold,
                            )
                        }
                        Spacer(modifier = Modifier.height(8.dp))
                        Slider(
                            value = settings.playbackSpeed,
                            valueRange = 0.60f..1.80f,
                            onValueChange = onSpeedChange,
                        )
                    }

                    Card(insideMargin = PaddingValues(vertical = 4.dp)) {
                        OverlayDropdownPreference(
                            title = "Ambient Background Sound",
                            summary = "Loops seamlessly & pauses automatically with narration",
                            items = ambientOptions.map { it.label },
                            selectedIndex = ambientSelectedIdx,
                            renderInRootScaffold = true,
                            onSelectedIndexChange = { idx ->
                                ambientOptions.getOrNull(idx)?.let(onAmbientTrackChange)
                            },
                        )
                        Column(modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp)) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Text(
                                    text = "Ambient Volume (0%–50%)",
                                    style = MiuixTheme.textStyles.body2,
                                )
                                Text(
                                    text = "${(settings.ambientVolume * 100f).roundToInt()}%",
                                    style = MiuixTheme.textStyles.body2,
                                    color = MiuixTheme.colorScheme.primary,
                                    fontWeight = FontWeight.SemiBold,
                                )
                            }
                            Spacer(modifier = Modifier.height(8.dp))
                            Slider(
                                value = settings.ambientVolume,
                                valueRange = 0.0f..0.50f,
                                enabled = settings.ambientTrack != AmbientTrack.OFF,
                                onValueChange = onAmbientVolumeChange,
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ReaderInlineIllustrationCard(imageUrl: String) {
    val context = LocalContext.current
    val imageRequest = remember(imageUrl, context) {
        ImageRequest.Builder(context)
            .data(imageUrl)
            .crossfade(true)
            .build()
    }
    Card(
        modifier = Modifier.fillMaxWidth(),
        cornerRadius = 14.dp,
        insideMargin = PaddingValues(8.dp),
        colors = CardDefaults.defaultColors(
            color = MiuixTheme.colorScheme.surfaceVariant,
        ),
    ) {
        AsyncImage(
            model = imageRequest,
            contentDescription = "Book illustration",
            contentScale = ContentScale.FillWidth,
            modifier = Modifier
                .fillMaxWidth()
                .heightIn(min = 80.dp, max = 460.dp)
                .clip(RoundedCornerShape(10.dp)),
        )
    }
}

@Composable
private fun PdfOriginalPageViewer(
    pageImageUrl: String,
    currentPage: Int,
    totalPages: Int,
    activeAudioPage: Int,
    onPrevPage: () -> Unit,
    onNextPage: () -> Unit,
    onSyncToAudioPage: () -> Unit,
) {
    val context = LocalContext.current
    var zoomScale by remember(currentPage) { mutableFloatStateOf(1f) }
    var panOffset by remember(currentPage) { mutableStateOf(Offset.Zero) }

    val transformState = rememberTransformableState { zoomChange, offsetChange, _ ->
        val nextScale = (zoomScale * zoomChange).coerceIn(1f, 4.0f)
        zoomScale = nextScale
        panOffset = if (nextScale <= 1.01f) {
            Offset.Zero
        } else {
            panOffset + offsetChange
        }
    }

    val imageRequest = remember(pageImageUrl, context) {
        ImageRequest.Builder(context)
            .data(pageImageUrl)
            .crossfade(true)
            .build()
    }

    Column(modifier = Modifier.fillMaxSize()) {
        Box(
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth()
                .clipToBounds()
                .pointerInput(currentPage) {
                    detectTapGestures(
                        onDoubleTap = {
                            if (zoomScale > 1.05f) {
                                zoomScale = 1f
                                panOffset = Offset.Zero
                            } else {
                                zoomScale = 2.25f
                            }
                        },
                    )
                }
                .transformable(
                    state = transformState,
                    lockRotationOnZoomPan = true,
                ),
            contentAlignment = Alignment.Center,
        ) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(horizontal = 12.dp, vertical = 8.dp)
                    .graphicsLayer(
                        scaleX = zoomScale,
                        scaleY = zoomScale,
                        translationX = panOffset.x,
                        translationY = panOffset.y,
                    ),
                contentAlignment = Alignment.Center,
            ) {
                AsyncImage(
                    model = imageRequest,
                    contentDescription = "Original PDF Page $currentPage",
                    contentScale = ContentScale.Fit,
                    modifier = Modifier
                        .fillMaxSize()
                        .clip(RoundedCornerShape(8.dp))
                        .background(Color.White)
                        .border(
                            width = 1.dp,
                            color = MiuixTheme.colorScheme.outline,
                            shape = RoundedCornerShape(8.dp),
                        ),
                )
            }
        }

        // Miuix Original Page Navigation Strip
        Card(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 8.dp),
            cornerRadius = 14.dp,
            insideMargin = PaddingValues(horizontal = 10.dp, vertical = 6.dp),
            colors = CardDefaults.defaultColors(
                color = MiuixTheme.colorScheme.surfaceVariant,
            ),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconButton(
                    onClick = onPrevPage,
                    enabled = currentPage > 1,
                ) {
                    Icon(
                        imageVector = MiuixIcons.ChevronBackward,
                        contentDescription = "Previous PDF Page",
                    )
                }

                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Text(
                        text = "Page $currentPage of $totalPages",
                        style = MiuixTheme.textStyles.body2,
                        fontWeight = FontWeight.SemiBold,
                    )
                    if (zoomScale > 1.05f) {
                        TextButton(
                            text = "${(zoomScale * 100f).roundToInt()}% · Reset",
                            onClick = {
                                zoomScale = 1f
                                panOffset = Offset.Zero
                            },
                            minHeight = 28.dp,
                            insideMargin = PaddingValues(horizontal = 8.dp, vertical = 4.dp),
                        )
                    } else if (currentPage != activeAudioPage) {
                        TextButton(
                            text = "Sync Audio (p.$activeAudioPage)",
                            onClick = onSyncToAudioPage,
                            minHeight = 28.dp,
                            insideMargin = PaddingValues(horizontal = 8.dp, vertical = 4.dp),
                        )
                    }
                }

                IconButton(
                    onClick = onNextPage,
                    enabled = currentPage < totalPages,
                ) {
                    Icon(
                        imageVector = MiuixIcons.ChevronForward,
                        contentDescription = "Next PDF Page",
                    )
                }
            }
        }
    }
}

@Composable
private fun ReaderSentenceRow(
    sentence: SentenceDto,
    isActive: Boolean,
    positionMs: Long,
    fallbackDurationMs: Long,
    baseFontSizeSp: Float,
    lineHeightMultiplier: Float,
    onClick: () -> Unit,
) {
    val textStyle = if (sentence.isHeading) {
        readerHeadingTextStyle(
            baseSizeSp = baseFontSizeSp,
            lineHeightMultiplier = lineHeightMultiplier,
            headingLevel = sentence.headingLevel,
        )
    } else {
        readerBodyTextStyle(
            baseSizeSp = baseFontSizeSp,
            lineHeightMultiplier = lineHeightMultiplier,
        )
    }

    val isQuote = sentence.isBlockquote && !sentence.isHeading
    val accentColor = MiuixTheme.colorScheme.primary
    val containerBg = when {
        isActive -> MiuixTheme.colorScheme.primaryContainer.copy(alpha = 0.52f)
        isQuote -> MiuixTheme.colorScheme.surfaceVariant.copy(alpha = 0.55f)
        else -> Color.Transparent
    }

    val rowModifier = Modifier
        .fillMaxWidth()
        .padding(start = if (isQuote) 10.dp else 0.dp)
        .clip(RoundedCornerShape(10.dp))
        .background(containerBg)
        .then(
            if (isQuote) {
                Modifier.drawBehind {
                    val barWidthPx = 3.5.dp.toPx()
                    drawRoundRect(
                        color = accentColor.copy(alpha = 0.72f),
                        topLeft = Offset(0f, 4.dp.toPx()),
                        size = Size(barWidthPx, (size.height - 8.dp.toPx()).coerceAtLeast(0f)),
                        cornerRadius = CornerRadius(barWidthPx, barWidthPx),
                    )
                }
            } else {
                Modifier
            },
        )
        .clickable(onClick = onClick)
        .padding(
            start = if (isQuote) 14.dp else 10.dp,
            end = 10.dp,
            top = if (sentence.isHeading) 8.dp else 5.dp,
            bottom = if (sentence.isHeading) 8.dp else 5.dp,
        )

    val defaultBold = sentence.bold && !sentence.isHeading
    val defaultItalic = sentence.italic || (isQuote && sentence.spans.isEmpty())

    Box(modifier = rowModifier) {
        if (isActive) {
            val effectiveDuration = sentence.durationMs ?: fallbackDurationMs
            val annotated = buildKaraokeAnnotatedString(
                text = sentence.text,
                positionMs = positionMs,
                durationMs = effectiveDuration,
                spokenColor = MiuixTheme.colorScheme.primary,
                activeWordColor = MiuixTheme.colorScheme.onPrimary,
                activeWordBackground = MiuixTheme.colorScheme.primary,
                upcomingColor = MiuixTheme.colorScheme.onBackground,
                spans = sentence.spans,
                defaultBold = defaultBold,
                defaultItalic = defaultItalic,
            )
            Text(
                text = annotated,
                style = textStyle,
            )
        } else {
            val baseTextColor = if (sentence.isHeading) {
                MiuixTheme.colorScheme.onBackground
            } else {
                MiuixTheme.colorScheme.onBackground.copy(alpha = 0.90f)
            }
            val annotated = buildRichFormattedAnnotatedString(
                text = sentence.text,
                baseColor = baseTextColor,
                spans = sentence.spans,
                defaultBold = defaultBold,
                defaultItalic = defaultItalic,
            )
            Text(
                text = annotated,
                style = textStyle,
            )
        }
    }
}

@Composable
private fun ReaderTransportBar(
    uiState: KokoUiState,
    onTogglePlayPause: () -> Unit,
    onStepSentence: (Int) -> Unit,
    onStepChapter: (Int) -> Unit,
    onOpenToc: () -> Unit,
    onOpenAudioMixer: () -> Unit,
) {
    val book = uiState.activeBook
    val chapter = uiState.activeChapter
    val totalSentences = chapter?.sentences?.size ?: 0
    val bookProgressFraction = book?.overallProgressFraction(
        chapterIdx = uiState.activeChapterIdx,
        sentenceIdx = uiState.activeSentenceIdx,
        countCurrentSentence = true,
    ) ?: if (totalSentences > 0) {
        ((uiState.activeSentenceIdx + 1).toFloat() / totalSentences.toFloat()).coerceIn(0f, 1f)
    } else {
        0f
    }
    val bookPercent = (bookProgressFraction * 100f).roundToInt()

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .background(MiuixTheme.colorScheme.surface)
            .navigationBarsPadding(),
    ) {
        HorizontalDivider()
        LinearProgressIndicator(
            progress = bookProgressFraction,
            modifier = Modifier.fillMaxWidth(),
        )
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 10.dp),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    text = if (totalSentences > 0 && book != null) {
                        "Ch ${uiState.activeChapterIdx + 1}/${book.chapterCount} · Sent ${uiState.activeSentenceIdx + 1}/$totalSentences · $bookPercent%"
                    } else if (totalSentences > 0) {
                        "Sentence ${uiState.activeSentenceIdx + 1} of $totalSentences"
                    } else {
                        "Loading chapter…"
                    },
                    style = MiuixTheme.textStyles.footnote1,
                    color = MiuixTheme.colorScheme.onSurfaceVariantSummary,
                    modifier = Modifier
                        .weight(1f, fill = false)
                        .clip(RoundedCornerShape(6.dp))
                        .clickable(onClick = onOpenToc)
                        .padding(vertical = 2.dp),
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Spacer(modifier = Modifier.width(8.dp))
                TextButton(
                    text = "${uiState.activeModel} · ${uiState.activeVoice}",
                    onClick = onOpenAudioMixer,
                    minHeight = 28.dp,
                    insideMargin = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                )
            }

            Spacer(modifier = Modifier.height(6.dp))

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceEvenly,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                TextButton(
                    text = "Prev Ch",
                    enabled = uiState.activeChapterIdx > 0,
                    onClick = { onStepChapter(-1) },
                    minHeight = 36.dp,
                )

                IconButton(
                    onClick = { onStepSentence(-1) },
                    enabled = uiState.activeSentenceIdx > 0,
                ) {
                    Icon(
                        imageVector = MiuixIcons.ChevronBackward,
                        contentDescription = "Previous Sentence",
                    )
                }

                Button(
                    onClick = onTogglePlayPause,
                    colors = ButtonDefaults.buttonColorsPrimary(),
                    minWidth = 68.dp,
                    minHeight = 46.dp,
                    cornerRadius = 23.dp,
                ) {
                    if (uiState.isBuffering) {
                        CircularProgressIndicator(
                            size = 20.dp,
                            strokeWidth = 2.dp,
                        )
                    } else {
                        Icon(
                            imageVector = if (uiState.isPlaying) MiuixIcons.Pause else MiuixIcons.Play,
                            contentDescription = if (uiState.isPlaying) "Pause" else "Play",
                            tint = MiuixTheme.colorScheme.onPrimary,
                        )
                    }
                }

                IconButton(
                    onClick = { onStepSentence(1) },
                    enabled = totalSentences > 0 && uiState.activeSentenceIdx < totalSentences - 1,
                ) {
                    Icon(
                        imageVector = MiuixIcons.ChevronForward,
                        contentDescription = "Next Sentence",
                    )
                }

                val maxCh = (uiState.activeBook?.chapterCount ?: 1) - 1
                TextButton(
                    text = "Next Ch",
                    enabled = uiState.activeChapterIdx < maxCh,
                    onClick = { onStepChapter(1) },
                    minHeight = 36.dp,
                )
            }
        }
    }
}
