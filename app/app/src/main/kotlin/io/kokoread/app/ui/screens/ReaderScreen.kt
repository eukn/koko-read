package io.kokoread.app.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import io.kokoread.app.data.AppSettings
import io.kokoread.app.data.ModelInfoDto
import io.kokoread.app.data.SentenceDto
import io.kokoread.app.player.AmbientTrack
import io.kokoread.app.ui.KokoUiState
import io.kokoread.app.ui.buildKaraokeAnnotatedString
import io.kokoread.app.ui.components.SuperBottomSheet
import io.kokoread.app.ui.theme.readerBodyTextStyle
import io.kokoread.app.ui.theme.readerHeadingTextStyle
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
import top.yukonga.miuix.kmp.basic.Text
import top.yukonga.miuix.kmp.basic.TextButton
import top.yukonga.miuix.kmp.icon.MiuixIcons
import top.yukonga.miuix.kmp.icon.extended.Back
import top.yukonga.miuix.kmp.icon.extended.ChevronBackward
import top.yukonga.miuix.kmp.icon.extended.ChevronForward
import top.yukonga.miuix.kmp.icon.extended.ListView
import top.yukonga.miuix.kmp.icon.extended.Music
import top.yukonga.miuix.kmp.icon.extended.Pause
import top.yukonga.miuix.kmp.icon.extended.Play
import top.yukonga.miuix.kmp.preference.OverlayDropdownPreference
import top.yukonga.miuix.kmp.theme.MiuixTheme
import top.yukonga.miuix.kmp.utils.PressFeedbackType
import java.util.Locale
import kotlin.math.roundToInt

@Composable
fun ReaderScreen(
    uiState: KokoUiState,
    settings: AppSettings,
    onBack: () -> Unit,
    onSentenceTap: (Int) -> Unit,
    onTogglePlayPause: () -> Unit,
    onStepSentence: (Int) -> Unit,
    onStepChapter: (Int) -> Unit,
    onSelectChapter: (Int) -> Unit,
    onSelectModel: (String) -> Unit,
    onSelectVoice: (String) -> Unit,
    onSpeedChange: (Float) -> Unit,
    onFontSizeChange: (Float) -> Unit,
    onAmbientTrackChange: (AmbientTrack) -> Unit,
    onAmbientVolumeChange: (Float) -> Unit,
) {
    BackHandler(onBack = onBack)

    val book = uiState.activeBook ?: return
    val chapter = uiState.activeChapter
    val listState = rememberLazyListState()

    var showChaptersSheet by remember { mutableStateOf(false) }
    var showAudioMixerSheet by remember { mutableStateOf(false) }

    LaunchedEffect(chapter?.chapterIdx, uiState.activeSentenceIdx) {
        val sentences = chapter?.sentences ?: return@LaunchedEffect
        val idx = uiState.activeSentenceIdx
        if (idx in sentences.indices && !listState.isScrollInProgress) {
            listState.animateScrollToItem(index = idx, scrollOffset = -180)
        }
    }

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
                    IconButton(onClick = { showChaptersSheet = true }) {
                        Icon(
                            imageVector = MiuixIcons.ListView,
                            contentDescription = "Chapters",
                        )
                    }
                    Spacer(modifier = Modifier.width(4.dp))
                    IconButton(onClick = { showAudioMixerSheet = true }) {
                        Icon(
                            imageVector = MiuixIcons.Music,
                            contentDescription = "Model, Voice & Ambient Mixer",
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
                onOpenAudioMixer = { showAudioMixerSheet = true },
            )
        },
    ) { paddingValues ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(
                    top = paddingValues.calculateTopPadding(),
                    bottom = paddingValues.calculateBottomPadding(),
                ),
        ) {
            if (uiState.isLoadingChapter && chapter == null) {
                Box(
                    modifier = Modifier.fillMaxSize(),
                    contentAlignment = Alignment.Center,
                ) {
                    CircularProgressIndicator()
                }
            } else if (chapter != null) {
                val sentences = chapter.sentences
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
                        val prevParagraphId = sentences.getOrNull(index - 1)?.paragraphId
                        val isNewParagraph = index > 0 && sentence.paragraphId != prevParagraphId

                        if (isNewParagraph) {
                            Spacer(
                                modifier = Modifier.height(
                                    if (sentence.isHeading) 26.dp else 18.dp,
                                ),
                            )
                        } else if (index > 0) {
                            Spacer(modifier = Modifier.height(4.dp))
                        }

                        ReaderSentenceRow(
                            sentence = sentence,
                            isActive = sentence.sentenceIdx == uiState.activeSentenceIdx,
                            positionMs = uiState.currentPositionMs,
                            fallbackDurationMs = uiState.currentDurationMs,
                            baseFontSizeSp = settings.readerFontSizeSp,
                            onClick = { onSentenceTap(sentence.sentenceIdx) },
                        )

                        if (sentence.isHeading) {
                            Spacer(modifier = Modifier.height(10.dp))
                        }
                    }
                }
            }
        }

        // Chapters Picker Sheet
        SuperBottomSheet(
            show = showChaptersSheet,
            title = "Chapters (${book.chapterCount})",
            onDismissRequest = { showChaptersSheet = false },
        ) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState())
                    .padding(bottom = 16.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                book.chapters.forEach { chSummary ->
                    val selected = chSummary.chapterIdx == uiState.activeChapterIdx
                    Card(
                        modifier = Modifier.fillMaxWidth(),
                        insideMargin = PaddingValues(horizontal = 14.dp, vertical = 12.dp),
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
                            onSelectChapter(chSummary.chapterIdx)
                        },
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                text = chSummary.title,
                                style = MiuixTheme.textStyles.body1,
                                fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal,
                                modifier = Modifier.weight(1f),
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Spacer(modifier = Modifier.width(8.dp))
                            Text(
                                text = "${chSummary.sentenceCount} sent.",
                                style = MiuixTheme.textStyles.footnote1,
                                color = MiuixTheme.colorScheme.onSurfaceVariantSummary,
                            )
                        }
                    }
                }
            }
        }

        // Model, Voice, Speed, Typography & Ambient Audio Mixer Sheet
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
                    Spacer(modifier = Modifier.height(14.dp))
                    HorizontalDivider()
                    Spacer(modifier = Modifier.height(14.dp))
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
                        valueRange = 15f..28f,
                        onValueChange = onFontSizeChange,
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

@Composable
private fun ReaderSentenceRow(
    sentence: SentenceDto,
    isActive: Boolean,
    positionMs: Long,
    fallbackDurationMs: Long,
    baseFontSizeSp: Float,
    onClick: () -> Unit,
) {
    val textStyle = if (sentence.isHeading) {
        readerHeadingTextStyle(baseFontSizeSp)
    } else {
        readerBodyTextStyle(baseFontSizeSp)
    }

    val containerBg = if (isActive) {
        MiuixTheme.colorScheme.primaryContainer.copy(alpha = 0.45f)
    } else {
        Color.Transparent
    }

    Box(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(10.dp))
            .background(containerBg)
            .clickable(onClick = onClick)
            .padding(horizontal = 10.dp, vertical = if (sentence.isHeading) 8.dp else 5.dp),
    ) {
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
            )
            Text(
                text = annotated,
                style = textStyle,
            )
        } else {
            Text(
                text = sentence.text,
                style = textStyle,
                color = if (sentence.isHeading) {
                    MiuixTheme.colorScheme.onBackground
                } else {
                    MiuixTheme.colorScheme.onBackground.copy(alpha = 0.88f)
                },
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
    onOpenAudioMixer: () -> Unit,
) {
    val chapter = uiState.activeChapter
    val totalSentences = chapter?.sentences?.size ?: 0
    val sentenceFraction = if (totalSentences > 0) {
        ((uiState.activeSentenceIdx + 1).toFloat() / totalSentences.toFloat()).coerceIn(0f, 1f)
    } else {
        0f
    }

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .background(MiuixTheme.colorScheme.surface)
            .navigationBarsPadding(),
    ) {
        HorizontalDivider()
        LinearProgressIndicator(
            progress = sentenceFraction,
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
                    text = if (totalSentences > 0) {
                        "Sentence ${uiState.activeSentenceIdx + 1} of $totalSentences"
                    } else {
                        "Loading chapter…"
                    },
                    style = MiuixTheme.textStyles.footnote1,
                    color = MiuixTheme.colorScheme.onSurfaceVariantSummary,
                )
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
