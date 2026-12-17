package com.desk.xr.network

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetSocketAddress
import java.net.SocketTimeoutException

data class DiscoveredHost(
    val id: String,
    val name: String,
    val ip: String,
    val port: Int,
    val protected: Boolean,
    val lastSeenMs: Long,
) {
    val address: String get() = "$ip:$port"
}

/**
 * Listens for Desk UDP discovery beacons (DESK_BEACON_V1 on port 8766) on the local Wi-Fi.
 */
class LanDiscovery(private val discoveryPort: Int = 8766) {
    private val _hosts = MutableStateFlow<List<DiscoveredHost>>(emptyList())
    val hosts: StateFlow<List<DiscoveredHost>> = _hosts.asStateFlow()

    private var job: Job? = null
    private var socket: DatagramSocket? = null

    fun start(scope: CoroutineScope) {
        if (job?.isActive == true) return
        job = scope.launch(Dispatchers.IO) {
            val map = LinkedHashMap<String, DiscoveredHost>()
            try {
                val sock = DatagramSocket(null).apply {
                    reuseAddress = true
                    bind(InetSocketAddress(discoveryPort))
                    soTimeout = 1000
                }
                socket = sock
                val buf = ByteArray(2048)

                while (isActive) {
                    val now = System.currentTimeMillis()
                    try {
                        val pkt = DatagramPacket(buf, buf.size)
                        sock.receive(pkt)
                        val text = String(pkt.data, 0, pkt.length, Charsets.UTF_8)
                        val json = JSONObject(text)
                        if (json.optString("magic") == "DESK_BEACON_V1") {
                            val ip = pkt.address.hostAddress ?: continue
                            val port = json.optInt("port", 8765)
                            val name = json.optString("name", ip)
                            val prot = json.optBoolean("protected", false)
                            val id = "$ip:$port"
                            map[id] = DiscoveredHost(id, name, ip, port, prot, now)
                        }
                    } catch (_: SocketTimeoutException) {
                        // Periodic expiry check
                    } catch (_: Exception) {
                        if (!isActive) break
                    }

                    val expired = map.values.filter { now - it.lastSeenMs > 7_000 }.map { it.id }
                    expired.forEach { map.remove(it) }
                    _hosts.value = map.values.toList()
                }
            } catch (_: Exception) {
                // Socket bind failed (e.g. emulator without UDP broadcast)
            } finally {
                try {
                    socket?.close()
                } catch (_: Exception) {
                }
                socket = null
            }
        }
    }

    fun stop() {
        job?.cancel()
        job = null
        try {
            socket?.close()
        } catch (_: Exception) {
        }
        socket = null
    }
}
