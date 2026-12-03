// SPDX-License-Identifier: AGPL-3.0-or-later
package io.kokoread.app.ui.components

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.DpSize
import top.yukonga.miuix.kmp.layout.BottomSheetDefaults
import top.yukonga.miuix.kmp.overlay.OverlayBottomSheet

/**
 * Miuix bottom sheet wrapper hosted inside [top.yukonga.miuix.kmp.basic.Scaffold].
 * Bridges `SuperBottomSheet` naming to Miuix v0.9+'s [OverlayBottomSheet].
 */
@Composable
fun SuperBottomSheet(
    show: Boolean,
    onDismissRequest: () -> Unit,
    modifier: Modifier = Modifier,
    title: String? = null,
    backgroundColor: Color = BottomSheetDefaults.backgroundColor(),
    cornerRadius: Dp = BottomSheetDefaults.cornerRadius,
    outsideMargin: DpSize = BottomSheetDefaults.outsideMargin,
    insideMargin: DpSize = BottomSheetDefaults.insideMargin,
    content: @Composable () -> Unit,
) {
    OverlayBottomSheet(
        show = show,
        title = title,
        modifier = modifier,
        backgroundColor = backgroundColor,
        cornerRadius = cornerRadius,
        outsideMargin = outsideMargin,
        insideMargin = insideMargin,
        onDismissRequest = onDismissRequest,
        content = content,
    )
}
