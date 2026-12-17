"""Unit tests for multi-monitor protocol frames, server streaming, and virtual-desktop coordinate mapping."""
from __future__ import annotations

import pytest

from desk import protocol
from desk.config import Config
from desk.server import DeskServer


class FakeWS:
    def __init__(self, ip: str = "192.168.1.88", port: int = 55000):
        self.remote_address = (ip, port)


class FakeConn:
    def __init__(self, ip: str = "192.168.1.88", port: int = 55000):
        self.ws = FakeWS(ip, port)
        self.name = f"('{ip}', {port})"
        self.frames: list[tuple[str, object]] = []
        self.closed = False

    async def push_frame(self, ftype_or_frame, payload=None):
        if payload is None:
            parsed, _ = protocol.parse_frames(ftype_or_frame)
            for ftype, pl in parsed:
                self.frames.append(protocol.decode_frame(ftype, pl))
        else:
            self.frames.append(protocol.decode_frame(ftype_or_frame, payload))

    async def close(self):
        self.closed = True


class DualMonitorCapture:
    def list_monitors(self):
        return [
            {"id": 0, "name": "Display 1", "left": 0, "top": 0, "width": 1920, "height": 1080, "primary": True},
            {"id": 1, "name": "Display 2", "left": 1920, "top": 0, "width": 2560, "height": 1440, "primary": False},
        ]

    def grab(self):
        return 1920, 1080, b"\xff\xd8mon0\xff\xd9"

    def grab_all(self, monitor_ids=None):
        ids = monitor_ids if monitor_ids is not None else [0, 1]
        out = []
        for mid in ids:
            if mid == 0:
                out.append((0, 1920, 1080, b"\xff\xd8mon0\xff\xd9"))
            elif mid == 1:
                # Simulated downscaled frame (1920x1080 from 2560x1440)
                out.append((1, 1920, 1080, b"\xff\xd8mon1\xff\xd9"))
        return out


class RecordingInjector:
    def __init__(self):
        self.moves: list[tuple[int, int]] = []
        self.scrolls: list[tuple[int, int]] = []

    def move(self, x, y):
        self.moves.append((x, y))

    def scroll(self, dx, dy):
        self.scrolls.append((dx, dy))

    def down(self, b): pass
    def up(self, b): pass
    def key(self, vk, s): pass
    def text(self, t): pass


def test_multimonitor_protocol_roundtrip():
    mons = [
        {"id": 0, "name": "Display 1", "left": 0, "top": 0, "width": 1920, "height": 1080, "primary": True},
        {"id": 1, "name": "Display 2", "left": 1920, "top": 0, "width": 1920, "height": 1080, "primary": False},
    ]
    raw = (
        protocol.enc_monitors(mons)
        + protocol.enc_frame_mon(1, 1920, 1080, protocol.CODEC_JPEG, b"JPEGDATA", protocol.FLAG_FIRST)
        + protocol.enc_move_mon(1, 500, 300)
    )
    frames, leftover = protocol.parse_frames(bytearray(raw))
    assert leftover == b""
    decoded = [protocol.decode_frame(ft, pl) for ft, pl in frames]

    assert decoded[0] == ("monitors", mons)
    assert decoded[1] == ("frame_mon", (1, 1920, 1080, protocol.CODEC_JPEG, protocol.FLAG_FIRST, b"JPEGDATA"))
    assert decoded[2] == ("move_mon", (1, 500, 300))


@pytest.mark.asyncio
async def test_server_multimonitor_handshake_and_move_mapping():
    cfg = Config(password="")
    cap = DualMonitorCapture()
    inj = RecordingInjector()
    server = DeskServer(cfg, cap, inj)

    conn = FakeConn()
    await server.dispatch(
        ("hello", {"role": "client", "name": "XREAL-Aura-XR", "multi_monitor": True}),
        conn=conn,
    )

    assert conn.name in server._multi_monitor_conns
    kinds = [k for k, _ in conn.frames]
    assert "hello" in kinds
    assert "monitors" in kinds

    monitors_payload = next(d for k, d in conn.frames if k == "monitors")
    assert len(monitors_payload) == 2
    assert monitors_payload[1]["left"] == 1920

    # Simulate downscaled frame size (1920x1080 for 2560x1440 monitor 1)
    server._last_frame_sizes[1] = (1920, 1080)

    # Clicking center of monitor 1 (960, 540 in frame coords) -> 1920 + 1280 = 3200, 720
    await server.dispatch(("move_mon", (1, 960, 540)), conn=conn)
    assert inj.moves == [(3200, 720)]

    # Scroll roundtrip + server dispatch
    raw_scroll = protocol.enc_scroll(-120, 360)
    frames, leftover = protocol.parse_frames(bytearray(raw_scroll))
    assert leftover == b""
    decoded_scroll = protocol.decode_frame(*frames[0])
    assert decoded_scroll == ("scroll", (-120, 360))
    await server.dispatch(decoded_scroll, conn=conn)
    assert inj.scrolls == [(-120, 360)]
