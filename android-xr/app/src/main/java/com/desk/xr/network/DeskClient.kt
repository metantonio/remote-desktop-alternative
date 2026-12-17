package com.desk.xr.network

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import com.desk.xr.protocol.DeskProtocol
import com.desk.xr.protocol.DeskProtocol.DecodedFrame
import com.desk.xr.protocol.DeskProtocol.MonitorInfo
import com.desk.xr.protocol.FrameStreamBuffer
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import okio.ByteString.Companion.toByteString
import java.util.concurrent.TimeUnit

sealed class ConnectionState {
    data object Disconnected : ConnectionState()
    data class Connecting(val uri: String) : ConnectionState()
    data class Connected(val hostName: String, val uri: String) : ConnectionState()
    data class Error(val message: String) : ConnectionState()
}

data class MonitorFrameState(
    val bitmap: Bitmap,
    val width: Int,
    val height: Int,
)

/**
 * Multi-monitor Desk WebSocket client for Android XR / XREAL Aura.
 */
class DeskClient {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val httpClient = OkHttpClient.Builder()
        .connectTimeout(6, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .build()

    private val streamBuffer = FrameStreamBuffer()
    private var webSocket: WebSocket? = null
    private var heartbeatJob: Job? = null

    private val _connectionState = MutableStateFlow<ConnectionState>(ConnectionState.Disconnected)
    val connectionState: StateFlow<ConnectionState> = _connectionState.asStateFlow()

    private val _monitors = MutableStateFlow<List<MonitorInfo>>(emptyList())
    val monitors: StateFlow<List<MonitorInfo>> = _monitors.asStateFlow()

    private val _frames = MutableStateFlow<Map<Int, MonitorFrameState>>(emptyMap())
    val frames: StateFlow<Map<Int, MonitorFrameState>> = _frames.asStateFlow()

    fun connect(rawAddress: String, password: String) {
        disconnect()

        val uri = normalizeUri(rawAddress)
        _connectionState.value = ConnectionState.Connecting(uri)
        _monitors.value = emptyList()
        _frames.value = emptyMap()
        streamBuffer.clear()

        val request = Request.Builder().url(uri).build()
        webSocket = httpClient.newWebSocket(request, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                webSocket.send(DeskProtocol.encHello(password = password, multiMonitor = true).toByteString())
                startHeartbeat(webSocket)
            }

            override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
                val rawFrames = streamBuffer.feed(bytes.toByteArray())
                for ((ftype, payload) in rawFrames) {
                    handleDecoded(DeskProtocol.decodeFrame(ftype, payload), uri)
                }
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                stopHeartbeat()
                if (_connectionState.value !is ConnectionState.Error) {
                    _connectionState.value = ConnectionState.Error(
                        t.message ?: "Connection failed"
                    )
                }
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                stopHeartbeat()
                if (_connectionState.value !is ConnectionState.Error) {
                    _connectionState.value = ConnectionState.Disconnected
                }
            }
        })
    }

    private fun handleDecoded(frame: DecodedFrame, uri: String) {
        when (frame) {
            is DecodedFrame.Hello -> {
                val auth = frame.json.optString("auth", "ok")
                if (auth == "unauthorized") {
                    val err = frame.json.optString("error", "Invalid password")
                    _connectionState.value = ConnectionState.Error("Access denied: $err")
                    webSocket?.close(1000, "unauthorized")
                    return
                }
                val hostName = frame.json.optString("name", "Windows PC")
                _connectionState.value = ConnectionState.Connected(hostName, uri)
            }

            is DecodedFrame.Monitors -> {
                _monitors.value = frame.monitors
            }

            is DecodedFrame.Screen -> {
                if (_monitors.value.isEmpty()) {
                    _monitors.value = listOf(
                        MonitorInfo(0, "Display 1", 0, 0, frame.width, frame.height, true)
                    )
                }
            }

            is DecodedFrame.Frame -> {
                scope.launch(Dispatchers.Default) {
                    val bmp = BitmapFactory.decodeByteArray(
                        frame.imageBytes, 0, frame.imageBytes.size
                    ) ?: return@launch
                    _frames.update { current ->
                        current + (frame.monitorId to MonitorFrameState(bmp, frame.width, frame.height))
                    }
                    if (_monitors.value.none { it.id == frame.monitorId }) {
                        _monitors.update { list ->
                            list + MonitorInfo(
                                id = frame.monitorId,
                                name = "Display ${frame.monitorId + 1}",
                                left = 0,
                                top = 0,
                                width = frame.width,
                                height = frame.height,
                                primary = frame.monitorId == 0,
                            )
                        }
                    }
                }
            }

            is DecodedFrame.Stop -> disconnect()
            else -> Unit
        }
    }

    private fun startHeartbeat(ws: WebSocket) {
        stopHeartbeat()
        heartbeatJob = scope.launch {
            while (isActive) {
                delay(3_000)
                ws.send(DeskProtocol.encPing().toByteString())
            }
        }
    }

    private fun stopHeartbeat() {
        heartbeatJob?.cancel()
        heartbeatJob = null
    }

    fun sendMoveMonitor(monitorId: Int, x: Int, y: Int) {
        webSocket?.send(DeskProtocol.encMoveMonitor(monitorId, x, y).toByteString())
    }

    fun sendMouseDown(button: Int = DeskProtocol.MB_LEFT) {
        webSocket?.send(DeskProtocol.encDown(button).toByteString())
    }

    fun sendMouseUp(button: Int = DeskProtocol.MB_LEFT) {
        webSocket?.send(DeskProtocol.encUp(button).toByteString())
    }

    fun sendClickMonitor(monitorId: Int, x: Int, y: Int, button: Int = DeskProtocol.MB_LEFT) {
        sendMoveMonitor(monitorId, x, y)
        sendMouseDown(button)
        sendMouseUp(button)
    }

    fun sendScroll(dx: Int, dy: Int) {
        webSocket?.send(DeskProtocol.encScroll(dx, dy).toByteString())
    }

    fun sendText(text: String) {
        if (text.isNotEmpty()) {
            webSocket?.send(DeskProtocol.encText(text).toByteString())
        }
    }

    fun sendKey(vk: Int, pressed: Boolean) {
        webSocket?.send(DeskProtocol.encKey(vk, if (pressed) 1 else 0).toByteString())
    }

    fun sendKeyCombo(vararg vks: Int) {
        for (vk in vks) sendKey(vk, true)
        for (vk in vks.reversed()) sendKey(vk, false)
    }

    fun disconnect() {
        stopHeartbeat()
        webSocket?.close(1000, "client disconnect")
        webSocket = null
        streamBuffer.clear()
        _connectionState.value = ConnectionState.Disconnected
        _monitors.value = emptyList()
        _frames.value = emptyMap()
    }

    fun close() {
        disconnect()
        scope.cancel()
        httpClient.dispatcher.executorService.shutdown()
    }

    companion object {
        fun normalizeUri(raw: String): String {
            val trimmed = raw.trim()
            if (trimmed.startsWith("ws://") || trimmed.startsWith("wss://")) return trimmed
            return if (":" in trimmed) "ws://$trimmed" else "ws://$trimmed:8765"
        }
    }
}
