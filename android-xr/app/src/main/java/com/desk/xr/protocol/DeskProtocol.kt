package com.desk.xr.protocol

import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder

/**
 * Binary wire protocol compatible with Python `desk/protocol.py` (desk/1.0 + multi-monitor).
 *
 * Frame layout:
 *   [MAGIC "DESK" (4B)] [TYPE (u8)] [LEN (u32 LE)] [PAYLOAD (LEN bytes)]
 */
object DeskProtocol {
    val MAGIC: ByteArray = "DESK".toByteArray(Charsets.US_ASCII)

    const val HELO: Byte = 0x01
    const val SCREEN: Byte = 0x02
    const val FRAME: Byte = 0x03
    const val CURSOR: Byte = 0x04
    const val MOVE: Byte = 0x05
    const val DOWN: Byte = 0x06
    const val UP: Byte = 0x07
    const val KEY: Byte = 0x08
    const val TEXT: Byte = 0x09
    const val PING: Byte = 0x0A
    const val PONG: Byte = 0x0B
    const val STOP: Byte = 0x0C
    const val LOG: Byte = 0x0D
    const val MONITORS: Byte = 0x0E
    const val FRAME_MON: Byte = 0x0F
    const val MOVE_MON: Byte = 0x10
    const val SCROLL: Byte = 0x11

    const val MB_LEFT: Int = 0
    const val MB_RIGHT: Int = 1
    const val MB_MIDDLE: Int = 2

    // Common Windows Virtual-Key codes for shortcuts & hardware keyboard mapping
    const val VK_BACK: Int = 0x08
    const val VK_TAB: Int = 0x09
    const val VK_RETURN: Int = 0x0D
    const val VK_ESCAPE: Int = 0x1B
    const val VK_SPACE: Int = 0x20
    const val VK_LWIN: Int = 0x5B
    const val VK_LSHIFT: Int = 0xA0
    const val VK_LCONTROL: Int = 0xA2
    const val VK_LMENU: Int = 0xA4 // Left Alt

    data class MonitorInfo(
        val id: Int,
        val name: String,
        val left: Int,
        val top: Int,
        val width: Int,
        val height: Int,
        val primary: Boolean,
    )

    sealed class DecodedFrame {
        data class Hello(val json: JSONObject) : DecodedFrame()
        data class Screen(val width: Int, val height: Int) : DecodedFrame()
        data class Frame(
            val monitorId: Int,
            val width: Int,
            val height: Int,
            val codec: Int,
            val flags: Int,
            val imageBytes: ByteArray,
        ) : DecodedFrame()
        data class Monitors(val monitors: List<MonitorInfo>) : DecodedFrame()
        data class Log(val message: String) : DecodedFrame()
        data object Pong : DecodedFrame()
        data object Stop : DecodedFrame()
        data class Unknown(val type: Byte) : DecodedFrame()
    }

    fun makeFrame(type: Byte, payload: ByteArray): ByteArray {
        val buf = ByteBuffer.allocate(9 + payload.size).order(ByteOrder.LITTLE_ENDIAN)
        buf.put(MAGIC)
        buf.put(type)
        buf.putInt(payload.size)
        buf.put(payload)
        return buf.array()
    }

    fun encHello(
        name: String = "XREAL-Aura-XR",
        password: String = "",
        multiMonitor: Boolean = true,
    ): ByteArray {
        val obj = JSONObject().apply {
            put("role", "client")
            put("name", name)
            put("screen_w", 0)
            put("screen_h", 0)
            put("protocol", "desk/1.0")
            put("multi_monitor", multiMonitor)
            if (password.isNotEmpty()) {
                put("password", password)
            }
        }
        return makeFrame(HELO, obj.toString().toByteArray(Charsets.UTF_8))
    }

    fun encMove(x: Int, y: Int): ByteArray {
        val buf = ByteBuffer.allocate(8).order(ByteOrder.LITTLE_ENDIAN)
        buf.putInt(x)
        buf.putInt(y)
        return makeFrame(MOVE, buf.array())
    }

    fun encMoveMonitor(monitorId: Int, x: Int, y: Int): ByteArray {
        val buf = ByteBuffer.allocate(10).order(ByteOrder.LITTLE_ENDIAN)
        buf.putShort(monitorId.toShort())
        buf.putInt(x)
        buf.putInt(y)
        return makeFrame(MOVE_MON, buf.array())
    }

    fun encScroll(dx: Int, dy: Int): ByteArray {
        val buf = ByteBuffer.allocate(8).order(ByteOrder.LITTLE_ENDIAN)
        buf.putInt(dx)
        buf.putInt(dy)
        return makeFrame(SCROLL, buf.array())
    }

    fun encDown(button: Int): ByteArray {
        val buf = ByteBuffer.allocate(2).order(ByteOrder.LITTLE_ENDIAN)
        buf.putShort(button.toShort())
        return makeFrame(DOWN, buf.array())
    }

    fun encUp(button: Int): ByteArray {
        val buf = ByteBuffer.allocate(2).order(ByteOrder.LITTLE_ENDIAN)
        buf.putShort(button.toShort())
        return makeFrame(UP, buf.array())
    }

    fun encKey(vk: Int, state: Int): ByteArray {
        val buf = ByteBuffer.allocate(3).order(ByteOrder.LITTLE_ENDIAN)
        buf.putShort(vk.toShort())
        buf.put(state.toByte())
        return makeFrame(KEY, buf.array())
    }

    fun encText(text: String): ByteArray {
        return makeFrame(TEXT, text.toByteArray(Charsets.UTF_8))
    }

    fun encPing(): ByteArray = makeFrame(PING, ByteArray(0))

    fun decodeFrame(type: Byte, payload: ByteArray): DecodedFrame {
        return when (type) {
            HELO -> DecodedFrame.Hello(JSONObject(String(payload, Charsets.UTF_8)))
            SCREEN -> {
                val bb = ByteBuffer.wrap(payload).order(ByteOrder.LITTLE_ENDIAN)
                DecodedFrame.Screen(bb.int, bb.int)
            }
            FRAME -> {
                val bb = ByteBuffer.wrap(payload).order(ByteOrder.LITTLE_ENDIAN)
                val w = bb.int
                val h = bb.int
                val codec = bb.get().toInt() and 0xFF
                val flags = bb.get().toInt() and 0xFF
                val img = payload.copyOfRange(10, payload.size)
                DecodedFrame.Frame(0, w, h, codec, flags, img)
            }
            FRAME_MON -> {
                val bb = ByteBuffer.wrap(payload).order(ByteOrder.LITTLE_ENDIAN)
                val monId = bb.short.toInt() and 0xFFFF
                val w = bb.int
                val h = bb.int
                val codec = bb.get().toInt() and 0xFF
                val flags = bb.get().toInt() and 0xFF
                val img = payload.copyOfRange(12, payload.size)
                DecodedFrame.Frame(monId, w, h, codec, flags, img)
            }
            MONITORS -> {
                val arr = JSONArray(String(payload, Charsets.UTF_8))
                val list = buildList {
                    for (i in 0 until arr.length()) {
                        val m = arr.getJSONObject(i)
                        add(
                            MonitorInfo(
                                id = m.optInt("id", i),
                                name = m.optString("name", "Display ${i + 1}"),
                                left = m.optInt("left", 0),
                                top = m.optInt("top", 0),
                                width = m.optInt("width", 1920),
                                height = m.optInt("height", 1080),
                                primary = m.optBoolean("primary", i == 0),
                            )
                        )
                    }
                }
                DecodedFrame.Monitors(list)
            }
            LOG -> DecodedFrame.Log(String(payload, Charsets.UTF_8))
            PONG -> DecodedFrame.Pong
            STOP -> DecodedFrame.Stop
            else -> DecodedFrame.Unknown(type)
        }
    }
}

/**
 * Accumulates incoming WebSocket bytes and yields complete Desk frames.
 */
class FrameStreamBuffer {
    private val buf = ByteArrayOutputStream()

    fun feed(chunk: ByteArray): List<Pair<Byte, ByteArray>> {
        buf.write(chunk)
        val data = buf.toByteArray()
        val results = mutableListOf<Pair<Byte, ByteArray>>()
        var i = 0
        var leftoverStart = data.size

        while (i < data.size) {
            if (data.size - i < 4) {
                leftoverStart = i
                break
            }
            if (data[i] != DeskProtocol.MAGIC[0] ||
                data[i + 1] != DeskProtocol.MAGIC[1] ||
                data[i + 2] != DeskProtocol.MAGIC[2] ||
                data[i + 3] != DeskProtocol.MAGIC[3]
            ) {
                // Resync to next byte on corrupt stream
                i++
                continue
            }
            val frameStart = i
            if (data.size - frameStart < 9) {
                leftoverStart = frameStart
                break
            }
            val ftype = data[frameStart + 4]
            val plen = ByteBuffer.wrap(data, frameStart + 5, 4)
                .order(ByteOrder.LITTLE_ENDIAN)
                .int
            if (plen < 0 || data.size - (frameStart + 9) < plen) {
                leftoverStart = frameStart
                break
            }
            val payload = data.copyOfRange(frameStart + 9, frameStart + 9 + plen)
            results.add(ftype to payload)
            i = frameStart + 9 + plen
        }

        buf.reset()
        if (leftoverStart < data.size) {
            buf.write(data, leftoverStart, data.size - leftoverStart)
        }
        return results
    }

    fun clear() = buf.reset()
}
