package com.desk.xr

import android.os.Bundle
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
import com.desk.xr.ui.ConnectionPanel
import com.desk.xr.ui.MonitorPanelContent

class MainActivity : ComponentActivity() {
    private val deskClient = DeskClient()
    private val lanDiscovery = LanDiscovery()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        lanDiscovery.start(lifecycleScope)

        setContent {
            MaterialTheme(colorScheme = darkColorScheme()) {
                DeskXrRoot(
                    client = deskClient,
                    discovery = lanDiscovery,
                )
            }
        }
    }

    override fun onDestroy() {
        super.onDestroy()
        lanDiscovery.stop()
        deskClient.close()
    }
}

@Composable
private fun DeskXrRoot(
    client: DeskClient,
    discovery: LanDiscovery,
) {
    val connectionState by client.connectionState.collectAsState()
    val monitors by client.monitors.collectAsState()
    val frames by client.frames.collectAsState()
    val discoveredHosts by discovery.hosts.collectAsState()

    val hiddenMonitors = remember { mutableStateMapOf<Int, Boolean>() }
    var showKeyboardBar by remember { mutableStateOf(false) }
    var textInput by remember { mutableStateOf("") }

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
                                    onOpenKeyboard = { showKeyboardBar = !showKeyboardBar },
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
                                        onClick = { showKeyboardBar = !showKeyboardBar },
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
                            onOpenKeyboard = { showKeyboardBar = !showKeyboardBar },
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
