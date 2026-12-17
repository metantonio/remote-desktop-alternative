package com.desk.xr

import android.os.Bundle
import android.view.KeyEvent
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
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
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.lifecycleScope
import androidx.xr.compose.spatial.Orbiter
import androidx.xr.compose.spatial.OrbiterPosition
import androidx.xr.compose.spatial.Subspace
import androidx.xr.compose.subspace.SpatialPanel
import androidx.xr.compose.subspace.SpatialRow
import androidx.xr.compose.subspace.layout.SubspaceModifier
import androidx.xr.compose.subspace.layout.height
import androidx.xr.compose.subspace.layout.movable
import androidx.xr.compose.subspace.layout.padding
import androidx.xr.compose.subspace.layout.resizable
import androidx.xr.compose.subspace.layout.width
import androidx.xr.compose.unit.DpVolumeOffset
import com.desk.xr.network.ConnectionState
import com.desk.xr.network.DeskClient
import com.desk.xr.network.LanDiscovery
import com.desk.xr.protocol.DeskProtocol
import com.desk.xr.ui.ConnectionPanel
import com.desk.xr.ui.MonitorPanelContent

class MainActivity : ComponentActivity() {
    private val deskClient = DeskClient()
    private val lanDiscovery = LanDiscovery()
    @Volatile
    private var inAppKeyboardOpen = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        lanDiscovery.start(lifecycleScope)

        setContent {
            MaterialTheme(colorScheme = darkColorScheme()) {
                DeskXrRoot(
                    client = deskClient,
                    discovery = lanDiscovery,
                    onKeyboardBarToggle = { open -> inAppKeyboardOpen = open },
                )
            }
        }
    }

    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        // Forward Bluetooth / USB hardware keyboard directly to Windows when connected
        if (!inAppKeyboardOpen && deskClient.connectionState.value is ConnectionState.Connected) {
            val isDown = event.action == KeyEvent.ACTION_DOWN
            val isUp = event.action == KeyEvent.ACTION_UP
            if (isDown || isUp) {
                val vk = androidKeyToWindowsVk(event.keyCode)
                if (vk != null) {
                    deskClient.sendKey(vk, isDown)
                    return true
                }
                if (isDown && !event.isCtrlPressed && !event.isAltPressed && !event.isMetaPressed) {
                    val uni = event.unicodeChar
                    if (uni > 0 && uni != 0x0A) {
                        deskClient.sendText(uni.toChar().toString())
                        return true
                    }
                }
            }
        }
        return super.dispatchKeyEvent(event)
    }

    override fun onDestroy() {
        super.onDestroy()
        lanDiscovery.stop()
        deskClient.close()
    }
}

private fun androidKeyToWindowsVk(keyCode: Int): Int? {
    if (keyCode in KeyEvent.KEYCODE_A..KeyEvent.KEYCODE_Z) {
        return 0x41 + (keyCode - KeyEvent.KEYCODE_A)
    }
    if (keyCode in KeyEvent.KEYCODE_0..KeyEvent.KEYCODE_9) {
        return 0x30 + (keyCode - KeyEvent.KEYCODE_0)
    }
    if (keyCode in KeyEvent.KEYCODE_F1..KeyEvent.KEYCODE_F12) {
        return 0x70 + (keyCode - KeyEvent.KEYCODE_F1)
    }
    return when (keyCode) {
        KeyEvent.KEYCODE_ENTER, KeyEvent.KEYCODE_NUMPAD_ENTER -> DeskProtocol.VK_RETURN
        KeyEvent.KEYCODE_DEL -> DeskProtocol.VK_BACK
        KeyEvent.KEYCODE_FORWARD_DEL -> 0x2E
        KeyEvent.KEYCODE_TAB -> DeskProtocol.VK_TAB
        KeyEvent.KEYCODE_SPACE -> DeskProtocol.VK_SPACE
        KeyEvent.KEYCODE_ESCAPE -> DeskProtocol.VK_ESCAPE
        KeyEvent.KEYCODE_DPAD_LEFT -> 0x25
        KeyEvent.KEYCODE_DPAD_UP -> 0x26
        KeyEvent.KEYCODE_DPAD_RIGHT -> 0x27
        KeyEvent.KEYCODE_DPAD_DOWN -> 0x28
        KeyEvent.KEYCODE_MOVE_HOME -> 0x24
        KeyEvent.KEYCODE_MOVE_END -> 0x23
        KeyEvent.KEYCODE_PAGE_UP -> 0x21
        KeyEvent.KEYCODE_PAGE_DOWN -> 0x22
        KeyEvent.KEYCODE_INSERT -> 0x2D
        KeyEvent.KEYCODE_CAPS_LOCK -> 0x14
        KeyEvent.KEYCODE_SHIFT_LEFT -> DeskProtocol.VK_LSHIFT
        KeyEvent.KEYCODE_SHIFT_RIGHT -> 0xA1
        KeyEvent.KEYCODE_CTRL_LEFT -> DeskProtocol.VK_LCONTROL
        KeyEvent.KEYCODE_CTRL_RIGHT -> 0xA3
        KeyEvent.KEYCODE_ALT_LEFT -> DeskProtocol.VK_LMENU
        KeyEvent.KEYCODE_ALT_RIGHT -> 0xA5
        KeyEvent.KEYCODE_META_LEFT -> DeskProtocol.VK_LWIN
        KeyEvent.KEYCODE_META_RIGHT -> 0x5C
        else -> null
    }
}

@Composable
private fun DeskXrRoot(
    client: DeskClient,
    discovery: LanDiscovery,
    onKeyboardBarToggle: (Boolean) -> Unit,
) {
    val connectionState by client.connectionState.collectAsState()
    val monitors by client.monitors.collectAsState()
    val frames by client.frames.collectAsState()
    val discoveredHosts by discovery.hosts.collectAsState()

    val hiddenMonitors = remember { mutableStateMapOf<Int, Boolean>() }
    var showKeyboardBar by remember { mutableStateOf(false) }
    var textInput by remember { mutableStateOf("") }

    fun toggleKeyboardBar() {
        showKeyboardBar = !showKeyboardBar
        onKeyboardBarToggle(showKeyboardBar)
    }

    // ------------------------------------------------------------------
    // 1. Android XR Full Space Mode (XREAL Aura Spatial Panels)
    // ------------------------------------------------------------------
    Subspace {
        when (val state = connectionState) {
            is ConnectionState.Connected -> {
                val visibleMonitors = monitors.filter { hiddenMonitors[it.id] != true }

                SpatialRow {
                    if (visibleMonitors.isEmpty()) {
                        SpatialPanel(
                            modifier = SubspaceModifier
                                .width(680.dp)
                                .height(420.dp)
                                .movable()
                                .resizable(),
                        ) {
                            Surface(
                                modifier = Modifier.fillMaxSize(),
                                color = Color(0xFF131722),
                                shape = RoundedCornerShape(18.dp),
                            ) {
                                Box(
                                    modifier = Modifier.fillMaxSize(),
                                    contentAlignment = Alignment.Center,
                                ) {
                                    Text(
                                        text = "Connected to ${state.hostName}. Waiting for monitors...",
                                        color = Color(0xFF94A3B8),
                                    )
                                }
                            }
                        }
                    } else {
                        // Spawn ONE independent movable + resizable SpatialPanel per Windows monitor!
                        visibleMonitors.forEach { monitor ->
                            val aspect = (monitor.width.toFloat() / monitor.height.coerceAtLeast(1).toFloat())
                                .coerceIn(1.2f, 2.4f)
                            val panelHeight = 560.dp
                            val panelWidth = (560f * aspect).dp

                            SpatialPanel(
                                modifier = SubspaceModifier
                                    .width(panelWidth)
                                    .height(panelHeight)
                                    .padding(horizontal = 24.dp)
                                    .movable()
                                    .resizable(),
                            ) {
                                MonitorPanelContent(
                                    monitor = monitor,
                                    frameState = frames[monitor.id],
                                    client = client,
                                    onOpenKeyboard = { toggleKeyboardBar() },
                                )
                            }
                        }
                    }

                    // Floating Orbiter Control Bar anchored below the SpatialRow of monitors
                    Orbiter(
                        position = OrbiterPosition.BottomCenter(
                            verticalEdgeAlignment = OrbiterPosition.EdgeAlignment.Outside,
                            offset = DpVolumeOffset(y = 36.dp),
                        ),
                    ) {
                        Surface(
                            color = Color(0xE6141925),
                            shape = RoundedCornerShape(24.dp),
                        ) {
                            Column(
                                modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp),
                                verticalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                Row(
                                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Text(
                                        text = "● ${state.hostName}",
                                        color = Color(0xFF10B981),
                                        fontWeight = FontWeight.Bold,
                                        fontSize = 13.sp,
                                    )

                                    // Toggle each Windows display panel independently
                                    monitors.forEach { mon ->
                                        val isVisible = hiddenMonitors[mon.id] != true
                                        Button(
                                            onClick = { hiddenMonitors[mon.id] = isVisible },
                                            colors = ButtonDefaults.buttonColors(
                                                containerColor = if (isVisible) Color(0xFF3B82F6) else Color(0xFF22293A),
                                            ),
                                            shape = RoundedCornerShape(10.dp),
                                        ) {
                                            Text(mon.name, fontSize = 12.sp, color = Color.White)
                                        }
                                    }

                                    Button(
                                        onClick = { toggleKeyboardBar() },
                                        colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF22293A)),
                                        shape = RoundedCornerShape(10.dp),
                                    ) {
                                        Text("Type Text", fontSize = 12.sp, color = Color.White)
                                    }

                                    Button(
                                        onClick = { client.disconnect() },
                                        colors = ButtonDefaults.buttonColors(containerColor = Color(0xFFEF4444)),
                                        shape = RoundedCornerShape(10.dp),
                                    ) {
                                        Text("Disconnect", fontSize = 12.sp, color = Color.White)
                                    }
                                }

                                // Quick Windows shortcuts row for hands-free XR control
                                Row(
                                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    val shortcutColors = ButtonDefaults.buttonColors(
                                        containerColor = Color(0xFF1E2536),
                                        contentColor = Color(0xFFE2E8F0),
                                    )
                                    Button(
                                        onClick = { client.sendKeyCombo(DeskProtocol.VK_LWIN) },
                                        colors = shortcutColors,
                                        shape = RoundedCornerShape(8.dp),
                                    ) { Text("Win", fontSize = 11.sp) }
                                    Button(
                                        onClick = { client.sendKeyCombo(DeskProtocol.VK_LMENU, DeskProtocol.VK_TAB) },
                                        colors = shortcutColors,
                                        shape = RoundedCornerShape(8.dp),
                                    ) { Text("Alt+Tab", fontSize = 11.sp) }
                                    Button(
                                        onClick = { client.sendKeyCombo(DeskProtocol.VK_LCONTROL, 0x43) },
                                        colors = shortcutColors,
                                        shape = RoundedCornerShape(8.dp),
                                    ) { Text("Ctrl+C", fontSize = 11.sp) }
                                    Button(
                                        onClick = { client.sendKeyCombo(DeskProtocol.VK_LCONTROL, 0x56) },
                                        colors = shortcutColors,
                                        shape = RoundedCornerShape(8.dp),
                                    ) { Text("Ctrl+V", fontSize = 11.sp) }
                                    Button(
                                        onClick = { client.sendKeyCombo(DeskProtocol.VK_ESCAPE) },
                                        colors = shortcutColors,
                                        shape = RoundedCornerShape(8.dp),
                                    ) { Text("Esc", fontSize = 11.sp) }
                                    Button(
                                        onClick = { client.sendKeyCombo(DeskProtocol.VK_BACK) },
                                        colors = shortcutColors,
                                        shape = RoundedCornerShape(8.dp),
                                    ) { Text("Bksp", fontSize = 11.sp) }
                                }

                                if (showKeyboardBar) {
                                    Row(
                                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        OutlinedTextField(
                                            value = textInput,
                                            onValueChange = { textInput = it },
                                            placeholder = { Text("Send text to active Windows app...") },
                                            singleLine = true,
                                        )
                                        Button(
                                            onClick = {
                                                client.sendText(textInput)
                                                textInput = ""
                                            },
                                            colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF10B981)),
                                        ) {
                                            Text("Send", color = Color.White)
                                        }
                                        Button(
                                            onClick = {
                                                client.sendKey(0x0D, true)
                                                client.sendKey(0x0D, false)
                                            },
                                            colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF22293A)),
                                        ) {
                                            Text("Enter", color = Color.White)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            else -> {
                SpatialPanel(
                    modifier = SubspaceModifier
                        .width(620.dp)
                        .height(640.dp)
                        .movable()
                        .resizable(),
                ) {
                    ConnectionPanel(
                        connectionState = state,
                        discoveredHosts = discoveredHosts,
                        onConnect = { addr, pwd -> client.connect(addr, pwd) },
                    )
                }
            }
        }
    }

    // ------------------------------------------------------------------
    // 2. Standard 2D Fallback (Home Space / Phone / Tablet preview)
    // ------------------------------------------------------------------
    var selected2dMonitorId by remember { mutableStateOf(0) }
    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color(0xFF0D1017)),
    ) {
        when (val state = connectionState) {
            is ConnectionState.Connected -> {
                val activeMon = monitors.firstOrNull { it.id == selected2dMonitorId }
                    ?: monitors.firstOrNull()
                Column(modifier = Modifier.fillMaxSize()) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .background(Color(0xFF141925))
                            .padding(8.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            monitors.forEach { mon ->
                                Button(
                                    onClick = { selected2dMonitorId = mon.id },
                                    colors = ButtonDefaults.buttonColors(
                                        containerColor = if (activeMon?.id == mon.id) Color(0xFF3B82F6) else Color(0xFF22293A),
                                    ),
                                ) {
                                    Text(mon.name, color = Color.White)
                                }
                            }
                        }
                        Button(
                            onClick = { client.disconnect() },
                            colors = ButtonDefaults.buttonColors(containerColor = Color(0xFFEF4444)),
                        ) {
                            Text("Disconnect", color = Color.White)
                        }
                    }

                    if (activeMon != null) {
                        MonitorPanelContent(
                            monitor = activeMon,
                            frameState = frames[activeMon.id],
                            client = client,
                            onOpenKeyboard = { toggleKeyboardBar() },
                        )
                    }
                }
            }

            else -> {
                ConnectionPanel(
                    connectionState = state,
                    discoveredHosts = discoveredHosts,
                    onConnect = { addr, pwd -> client.connect(addr, pwd) },
                )
            }
        }
    }
}
