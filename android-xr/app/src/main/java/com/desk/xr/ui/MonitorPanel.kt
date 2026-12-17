package com.desk.xr.ui

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.input.pointer.PointerEventType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.desk.xr.network.DeskClient
import com.desk.xr.network.MonitorFrameState
import com.desk.xr.protocol.DeskProtocol
import com.desk.xr.protocol.DeskProtocol.MonitorInfo

/**
 * Interactive remote monitor surface intended to live inside an Android XR SpatialPanel.
 * Each Windows monitor gets its own independent SpatialPanel on XREAL Aura.
 */
@Composable
fun MonitorPanelContent(
    monitor: MonitorInfo,
    frameState: MonitorFrameState?,
    client: DeskClient,
    onOpenKeyboard: () -> Unit,
) {
    var rightClickMode by remember { mutableStateOf(false) }
    var canvasSize by remember { mutableStateOf(IntSize.Zero) }

    fun mapOffsetToFrame(pos: Offset): Pair<Int, Int>? {
        val fs = frameState ?: return null
        if (canvasSize.width <= 0 || canvasSize.height <= 0 || fs.width <= 0 || fs.height <= 0) {
            return null
        }
        val scale = minOf(
            canvasSize.width.toFloat() / fs.width.toFloat(),
            canvasSize.height.toFloat() / fs.height.toFloat(),
        )
        val drawW = fs.width * scale
        val drawH = fs.height * scale
        val ox = (canvasSize.width - drawW) / 2f
        val oy = (canvasSize.height - drawH) / 2f
        val dx = pos.x - ox
        val dy = pos.y - oy
        if (dx < 0f || dx > drawW || dy < 0f || dy > drawH) return null
        val rx = ((dx / drawW) * fs.width).toInt().coerceIn(0, fs.width - 1)
        val ry = ((dy / drawH) * fs.height).toInt().coerceIn(0, fs.height - 1)
        return rx to ry
    }

    Surface(
        modifier = Modifier.fillMaxSize(),
        shape = RoundedCornerShape(18.dp),
        color = Color(0xFF0D1017),
    ) {
        Column(modifier = Modifier.fillMaxSize()) {
            // Compact spatial window title bar
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(Color(0xFF141925))
                    .padding(horizontal = 14.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Text(
                        text = "●",
                        color = if (frameState != null) Color(0xFF10B981) else Color(0xFFF59E0B),
                        fontSize = 12.sp,
                    )
                    Text(
                        text = monitor.name,
                        color = Color(0xFFF8FAFC),
                        fontWeight = FontWeight.Bold,
                        fontSize = 14.sp,
                    )
                    Text(
                        text = "${monitor.width}×${monitor.height}",
                        color = Color(0xFF94A3B8),
                        fontFamily = FontFamily.Monospace,
                        fontSize = 12.sp,
                    )
                }

                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(
                        onClick = { client.sendScroll(0, 360) },
                        colors = ButtonDefaults.buttonColors(
                            containerColor = Color(0xFF22293A),
                            contentColor = Color.White,
                        ),
                        shape = RoundedCornerShape(8.dp),
                    ) {
                        Text(text = "▲", fontSize = 11.sp)
                    }
                    Button(
                        onClick = { client.sendScroll(0, -360) },
                        colors = ButtonDefaults.buttonColors(
                            containerColor = Color(0xFF22293A),
                            contentColor = Color.White,
                        ),
                        shape = RoundedCornerShape(8.dp),
                    ) {
                        Text(text = "▼", fontSize = 11.sp)
                    }
                    Button(
                        onClick = { rightClickMode = !rightClickMode },
                        colors = ButtonDefaults.buttonColors(
                            containerColor = if (rightClickMode) Color(0xFFF59E0B) else Color(0xFF22293A),
                            contentColor = Color.White,
                        ),
                        shape = RoundedCornerShape(8.dp),
                    ) {
                        Text(
                            text = if (rightClickMode) "Right-Click ON" else "Left-Click",
                            fontSize = 11.sp,
                        )
                    }
                    Button(
                        onClick = onOpenKeyboard,
                        colors = ButtonDefaults.buttonColors(
                            containerColor = Color(0xFF22293A),
                            contentColor = Color.White,
                        ),
                        shape = RoundedCornerShape(8.dp),
                    ) {
                        Text(text = "Keyboard", fontSize = 11.sp)
                    }
                }
            }

            // Live video canvas with hover, scroll, and pointer/pinch/trackpad forwarding
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(Color(0xFF090B10))
                    .onSizeChanged { canvasSize = it }
                    .pointerInput(monitor.id, frameState?.width, frameState?.height) {
                        var lastHoverMs = 0L
                        awaitPointerEventScope {
                            while (true) {
                                val event = awaitPointerEvent()
                                val change = event.changes.firstOrNull() ?: continue
                                when (event.type) {
                                    PointerEventType.Move, PointerEventType.Enter -> {
                                        // Track hand-ray / trackpad hover without clicking
                                        if (!change.pressed) {
                                            val now = System.currentTimeMillis()
                                            if (now - lastHoverMs >= 25L) {
                                                lastHoverMs = now
                                                mapOffsetToFrame(change.position)?.let { (rx, ry) ->
                                                    client.sendMoveMonitor(monitor.id, rx, ry)
                                                }
                                            }
                                        }
                                    }
                                    PointerEventType.Scroll -> {
                                        val delta = change.scrollDelta
                                        val dx = (-delta.x * 120f).toInt()
                                        val dy = (-delta.y * 120f).toInt()
                                        if (dx != 0 || dy != 0) {
                                            mapOffsetToFrame(change.position)?.let { (rx, ry) ->
                                                client.sendMoveMonitor(monitor.id, rx, ry)
                                            }
                                            client.sendScroll(dx, dy)
                                        }
                                    }
                                }
                            }
                        }
                    }
                    .pointerInput(monitor.id, frameState?.width, frameState?.height, rightClickMode) {
                        detectTapGestures(
                            onTap = { pos ->
                                mapOffsetToFrame(pos)?.let { (rx, ry) ->
                                    val btn = if (rightClickMode) DeskProtocol.MB_RIGHT else DeskProtocol.MB_LEFT
                                    client.sendClickMonitor(monitor.id, rx, ry, btn)
                                }
                            },
                            onDoubleTap = { pos ->
                                mapOffsetToFrame(pos)?.let { (rx, ry) ->
                                    client.sendClickMonitor(monitor.id, rx, ry, DeskProtocol.MB_LEFT)
                                    client.sendClickMonitor(monitor.id, rx, ry, DeskProtocol.MB_LEFT)
                                }
                            },
                            onLongPress = { pos ->
                                mapOffsetToFrame(pos)?.let { (rx, ry) ->
                                    client.sendClickMonitor(monitor.id, rx, ry, DeskProtocol.MB_RIGHT)
                                }
                            },
                        )
                    }
                    .pointerInput(monitor.id, frameState?.width, frameState?.height) {
                        detectDragGestures(
                            onDragStart = { pos ->
                                mapOffsetToFrame(pos)?.let { (rx, ry) ->
                                    client.sendMoveMonitor(monitor.id, rx, ry)
                                    client.sendMouseDown(DeskProtocol.MB_LEFT)
                                }
                            },
                            onDrag = { change, _ ->
                                change.consume()
                                mapOffsetToFrame(change.position)?.let { (rx, ry) ->
                                    client.sendMoveMonitor(monitor.id, rx, ry)
                                }
                            },
                            onDragEnd = {
                                client.sendMouseUp(DeskProtocol.MB_LEFT)
                            },
                            onDragCancel = {
                                client.sendMouseUp(DeskProtocol.MB_LEFT)
                            },
                        )
                    },
                contentAlignment = Alignment.Center,
            ) {
                if (frameState != null) {
                    Image(
                        bitmap = frameState.bitmap.asImageBitmap(),
                        contentDescription = monitor.name,
                        modifier = Modifier.fillMaxSize(),
                        contentScale = ContentScale.Fit,
                    )
                } else {
                    Column(
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        CircularProgressIndicator(color = Color(0xFF3B82F6))
                        Text(
                            text = "Waiting for ${monitor.name} stream...",
                            color = Color(0xFF94A3B8),
                            fontSize = 13.sp,
                        )
                    }
                }
            }
        }
    }
}
