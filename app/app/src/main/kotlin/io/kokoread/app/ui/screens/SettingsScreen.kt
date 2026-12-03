// SPDX-License-Identifier: AGPL-3.0-or-later
package io.kokoread.app.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.nestedscroll.nestedScroll
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import io.kokoread.app.BuildConfig
import io.kokoread.app.data.AppSettings
import io.kokoread.app.data.ModelInfoDto
import io.kokoread.app.player.AmbientTrack
import io.kokoread.app.ui.KokoUiState
import top.yukonga.miuix.kmp.basic.Button
import top.yukonga.miuix.kmp.basic.ButtonDefaults
import top.yukonga.miuix.kmp.basic.Card
import top.yukonga.miuix.kmp.basic.HorizontalDivider
import top.yukonga.miuix.kmp.basic.MiuixScrollBehavior
import top.yukonga.miuix.kmp.basic.Slider
import top.yukonga.miuix.kmp.basic.SmallTitle
import top.yukonga.miuix.kmp.basic.Text
import top.yukonga.miuix.kmp.basic.TextButton
import top.yukonga.miuix.kmp.basic.TextField
import top.yukonga.miuix.kmp.basic.TopAppBar
import top.yukonga.miuix.kmp.preference.OverlayDropdownPreference
import top.yukonga.miuix.kmp.theme.MiuixTheme
import java.util.Locale
import kotlin.math.roundToInt

@Composable
fun SettingsContent(
    uiState: KokoUiState,
    settings: AppSettings,
    bottomPadding: Dp,
    onTestServerUrl: (String) -> Unit,
    onSaveServerUrl: (String) -> Unit,
    onResetServerUrl: () -> Unit,
    onSelectDefaultModel: (String) -> Unit,
    onSelectDefaultVoice: (String) -> Unit,
    onSpeedChange: (Float) -> Unit,
    onAmbientTrackChange: (AmbientTrack) -> Unit,
    onAmbientVolumeChange: (Float) -> Unit,
) {
    val scrollBehavior = MiuixScrollBehavior()
    var urlDraft by rememberSaveable { mutableStateOf(settings.serverUrl) }

    LaunchedEffect(settings.serverUrl) {
        urlDraft = settings.serverUrl
    }

    val models: List<ModelInfoDto> = remember(uiState.availableModels, settings.defaultModel) {
        uiState.availableModels.ifEmpty {
            listOf(
                ModelInfoDto(
                    id = settings.defaultModel,
                    filename = "${settings.defaultModel}.onnx",
                    voicesFile = "voices.bin",
                    voiceCount = uiState.availableVoices.size,
                    voices = uiState.availableVoices,
                ),
            )
        }
    }
    val selectedModelIdx = remember(models, settings.defaultModel) {
        models.indexOfFirst { it.id == settings.defaultModel }.coerceAtLeast(0)
    }
    val modelLabels = remember(models) {
        models.map { "${it.id} (${it.voiceCount} voices)" }
    }

    val voices = remember(uiState.availableModels, settings.defaultModel, uiState.availableVoices) {
        uiState.voicesForModel(settings.defaultModel)
    }
    val defaultVoiceIndex = remember(voices, settings.defaultVoice) {
        voices.indexOf(settings.defaultVoice).coerceAtLeast(0)
    }

    val ambientOptions = AmbientTrack.entries
    val ambientIndex = ambientOptions.indexOf(settings.ambientTrack).coerceAtLeast(0)

    Column(modifier = Modifier.fillMaxSize()) {
        TopAppBar(
            title = "Settings",
            largeTitle = "Settings",
            scrollBehavior = scrollBehavior,
        )

        LazyColumn(
            modifier = Modifier
                .fillMaxSize()
                .nestedScroll(scrollBehavior.nestedScrollConnection),
            contentPadding = PaddingValues(
                start = 16.dp,
                end = 16.dp,
                top = 8.dp,
                bottom = bottomPadding + 28.dp,
            ),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item(key = "tailscale_header") {
                SmallTitle(text = "Tailscale Server Connection")
            }

            item(key = "tailscale_card") {
                Card(insideMargin = PaddingValues(16.dp)) {
                    Text(
                        text = "Backend Endpoint (Plain HTTP · Port 8881)",
                        style = MiuixTheme.textStyles.subtitle,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Spacer(modifier = Modifier.height(4.dp))
                    Text(
                        text = "Compiled default: ${BuildConfig.DEFAULT_SERVER_URL}",
                        style = MiuixTheme.textStyles.footnote1,
                        color = MiuixTheme.colorScheme.onSurfaceVariantSummary,
                    )
                    Spacer(modifier = Modifier.height(12.dp))
                    TextField(
                        value = urlDraft,
                        onValueChange = { urlDraft = it },
                        label = "Server URL (http://100.x.y.z:8881)",
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )

                    uiState.connectionTestMessage?.let { msg ->
                        Spacer(modifier = Modifier.height(10.dp))
                        Text(
                            text = msg,
                            style = MiuixTheme.textStyles.body2,
                            color = if (uiState.connectionTestSuccess == true) {
                                MiuixTheme.colorScheme.primary
                            } else {
                                MiuixTheme.colorScheme.onSurfaceVariantSummary
                            },
                        )
                    }

                    Spacer(modifier = Modifier.height(14.dp))

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        TextButton(
                            text = "Reset Default",
                            onClick = {
                                urlDraft = BuildConfig.DEFAULT_SERVER_URL
                                onResetServerUrl()
                            },
                        )
                        Row {
                            Button(
                                onClick = { onTestServerUrl(urlDraft) },
                                enabled = !uiState.isTestingConnection,
                            ) {
                                Text(
                                    text = if (uiState.isTestingConnection) "Testing…" else "Test /health",
                                )
                            }
                            Spacer(modifier = Modifier.width(8.dp))
                            Button(
                                onClick = { onSaveServerUrl(urlDraft) },
                                colors = ButtonDefaults.buttonColorsPrimary(),
                            ) {
                                Text(
                                    text = "Save",
                                    color = MiuixTheme.colorScheme.onPrimary,
                                )
                            }
                        }
                    }
                }
            }

            item(key = "tts_header") {
                SmallTitle(text = "Multi-Model TTS & Ambient Defaults")
            }

            item(key = "tts_defaults_card") {
                Card(insideMargin = PaddingValues(vertical = 4.dp)) {
                    OverlayDropdownPreference(
                        title = "Default ONNX Model",
                        summary = models.getOrNull(selectedModelIdx)?.let {
                            "${it.filename} · ${it.voicesFile}"
                        } ?: "Discovered from GET /models",
                        items = modelLabels,
                        selectedIndex = selectedModelIdx,
                        onSelectedIndexChange = { idx ->
                            models.getOrNull(idx)?.id?.let(onSelectDefaultModel)
                        },
                    )
                    HorizontalDivider(modifier = Modifier.padding(horizontal = 16.dp))
                    OverlayDropdownPreference(
                        title = "Default Kokoro Voice",
                        summary = "Voices belonging to ${settings.defaultModel}",
                        items = voices,
                        selectedIndex = defaultVoiceIndex,
                        onSelectedIndexChange = { idx ->
                            voices.getOrNull(idx)?.let(onSelectDefaultVoice)
                        },
                    )
                    HorizontalDivider(modifier = Modifier.padding(horizontal = 16.dp))
                    Column(modifier = Modifier.padding(horizontal = 16.dp, vertical = 14.dp)) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text(
                                text = "Default Playback Speed",
                                style = MiuixTheme.textStyles.body1,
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
                    HorizontalDivider(modifier = Modifier.padding(horizontal = 16.dp))
                    OverlayDropdownPreference(
                        title = "Ambient Loop Track",
                        summary = "Bundled res/raw/*.opus background ambiance",
                        items = ambientOptions.map { it.label },
                        selectedIndex = ambientIndex,
                        onSelectedIndexChange = { idx ->
                            ambientOptions.getOrNull(idx)?.let(onAmbientTrackChange)
                        },
                    )
                    Column(modifier = Modifier.padding(horizontal = 16.dp, vertical = 14.dp)) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text(
                                text = "Ambient Volume Cap (0%–50%)",
                                style = MiuixTheme.textStyles.body1,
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
