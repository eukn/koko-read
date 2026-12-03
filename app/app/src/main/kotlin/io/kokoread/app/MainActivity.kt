// SPDX-License-Identifier: AGPL-3.0-or-later
package io.kokoread.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import io.kokoread.app.ui.MainTab
import io.kokoread.app.ui.MainViewModel
import io.kokoread.app.ui.screens.LibraryContent
import io.kokoread.app.ui.screens.ReaderScreen
import io.kokoread.app.ui.screens.SettingsContent
import top.yukonga.miuix.kmp.basic.NavigationBar
import top.yukonga.miuix.kmp.basic.NavigationBarItem
import top.yukonga.miuix.kmp.basic.Scaffold
import top.yukonga.miuix.kmp.icon.MiuixIcons
import top.yukonga.miuix.kmp.icon.extended.ContactsBook
import top.yukonga.miuix.kmp.icon.extended.Settings
import top.yukonga.miuix.kmp.theme.ColorSchemeMode
import top.yukonga.miuix.kmp.theme.MiuixTheme
import top.yukonga.miuix.kmp.theme.ThemeController

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val themeController = remember { ThemeController(ColorSchemeMode.System) }
            MiuixTheme(controller = themeController) {
                KokoReadRoot()
            }
        }
    }
}

@Composable
private fun KokoReadRoot(vm: MainViewModel = viewModel()) {
    val uiState by vm.uiState.collectAsStateWithLifecycle()
    val settings by vm.settingsState.collectAsStateWithLifecycle()

    if (uiState.isReaderVisible && uiState.activeBook != null) {
        ReaderScreen(
            uiState = uiState,
            settings = settings,
            resolveBookAssetUrl = vm::resolveBookAssetUrl,
            resolvePdfPageRenderUrl = vm::resolvePdfPageRenderUrl,
            onBack = vm::closeReaderScreen,
            onDeleteBook = vm::requestDeleteBook,
            onSentenceTap = { idx -> vm.jumpToSentence(idx, autoPlay = true) },
            onTogglePlayPause = vm::togglePlayPause,
            onStepSentence = vm::stepSentence,
            onStepChapter = vm::stepChapter,
            onSelectChapter = { chIdx ->
                uiState.activeBook?.let { book ->
                    vm.loadChapter(book, chIdx, startSentenceIdx = 0, autoPlay = uiState.isPlaying)
                }
            },
            onSelectModel = vm::selectModelForActiveBook,
            onSelectVoice = vm::selectVoiceForActiveBook,
            onSpeedChange = vm::updatePlaybackSpeed,
            onFontSizeChange = vm::updateReaderFontSize,
            onLineHeightChange = vm::updateReaderLineHeight,
            onParagraphSpacingChange = vm::updateReaderParagraphSpacing,
            onThemeModeChange = vm::updateReaderThemeMode,
            onResetAppearanceDefaults = vm::resetReaderAppearanceDefaults,
            onAmbientTrackChange = vm::updateAmbientTrack,
            onAmbientVolumeChange = vm::updateAmbientVolume,
        )
    } else {
        Scaffold(
            bottomBar = {
                NavigationBar {
                    NavigationBarItem(
                        selected = uiState.selectedTab == MainTab.LIBRARY,
                        onClick = { vm.selectTab(MainTab.LIBRARY) },
                        icon = MiuixIcons.ContactsBook,
                        label = "Library",
                    )
                    NavigationBarItem(
                        selected = uiState.selectedTab == MainTab.SETTINGS,
                        onClick = { vm.selectTab(MainTab.SETTINGS) },
                        icon = MiuixIcons.Settings,
                        label = "Settings",
                    )
                }
            },
        ) { paddingValues ->
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(top = paddingValues.calculateTopPadding()),
            ) {
                when (uiState.selectedTab) {
                    MainTab.LIBRARY -> {
                        LibraryContent(
                            uiState = uiState,
                            bottomPadding = paddingValues.calculateBottomPadding(),
                            resolveCoverUrl = vm::resolveCoverUrl,
                            onUploadUri = vm::uploadBookUri,
                            onRefresh = vm::refreshLibrary,
                            onOpenBook = { book -> vm.openBook(book, autoPlay = false) },
                            onDeleteBook = vm::requestDeleteBook,
                            onUndoDelete = vm::undoPendingDelete,
                            onResumeMiniPlayer = vm::openReaderScreen,
                            onTogglePlayPause = vm::togglePlayPause,
                        )
                    }

                    MainTab.SETTINGS -> {
                        SettingsContent(
                            uiState = uiState,
                            settings = settings,
                            bottomPadding = paddingValues.calculateBottomPadding(),
                            onTestServerUrl = vm::testServerUrl,
                            onSaveServerUrl = vm::saveServerUrl,
                            onResetServerUrl = vm::resetServerUrl,
                            onSelectDefaultModel = vm::setGlobalDefaultModel,
                            onSelectDefaultVoice = vm::setGlobalDefaultVoice,
                            onSpeedChange = vm::updatePlaybackSpeed,
                            onAmbientTrackChange = vm::updateAmbientTrack,
                            onAmbientVolumeChange = vm::updateAmbientVolume,
                        )
                    }
                }
            }
        }
    }
}
