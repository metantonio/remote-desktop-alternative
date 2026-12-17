"""Unit tests for character passwords, consecutive failed-attempt IP lockout, and unblock."""
from __future__ import annotations

import string
import pytest

from desk import protocol
from desk.config import Config
from desk.gui_launcher import _generate_strong_password
from desk.server import DeskServer


class FakeWS:
    def __init__(self, ip: str, port: int = 50000):
        self.remote_address = (ip, port)


class FakeConn:
    def __init__(self, ip: str, port: int = 50000):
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


class DummyCapture:
    def grab(self):
        return 100, 100, b""


class DummyInjector:
    def move(self, x, y): pass
    def down(self, b): pass
    def up(self, b): pass
    def key(self, vk, s): pass
    def text(self, t): pass


def test_generate_strong_password_has_characters():
    for _ in range(20):
        pwd = _generate_strong_password(12)
        assert len(pwd) == 12
        assert any(c in string.ascii_uppercase for c in pwd)
        assert any(c in string.ascii_lowercase for c in pwd)
        assert any(c in string.digits for c in pwd)
        assert any(c in "!@#$%&*-_" for c in pwd)


@pytest.mark.asyncio
async def test_password_with_special_characters_authenticates():
    secret = "P@ssw0rd!#ñ$-_2026"
    cfg = Config(password=secret)
    server = DeskServer(cfg, DummyCapture(), DummyInjector())

    conn = FakeConn("192.168.1.10")
    await server.dispatch(("hello", {"role": "client", "password": secret, "name": "Alice"}), conn=conn)

    assert not conn.closed
    assert conn.name in server._authenticated_conns
    assert any(k == "hello" and d.get("auth") == "ok" for k, d in conn.frames)


@pytest.mark.asyncio
async def test_ip_blocked_after_10_consecutive_failures_and_can_unblock():
    secret = "MyS3cret!Pass"
    cfg = Config(password=secret, max_failed_attempts=10)
    server = DeskServer(cfg, DummyCapture(), DummyInjector())
    attacker_ip = "10.0.0.99"

    # 9 failed attempts -> not blocked yet
    for i in range(9):
        c = FakeConn(attacker_ip, 51000 + i)
        await server.dispatch(("hello", {"role": "client", "password": "wrong"}), conn=c)
        assert c.closed
        assert not server.is_ip_blocked(attacker_ip)

    # 10th consecutive failed attempt -> IP gets blocked
    c10 = FakeConn(attacker_ip, 51010)
    await server.dispatch(("hello", {"role": "client", "password": "wrong"}), conn=c10)
    assert c10.closed
    assert server.is_ip_blocked(attacker_ip)
    blocked = server.get_blocked_ips()
    assert len(blocked) == 1
    assert blocked[0]["ip"] == attacker_ip
    assert blocked[0]["attempts"] == 10

    # Even with the CORRECT password, blocked IP is rejected
    c_correct = FakeConn(attacker_ip, 51011)
    await server.dispatch(("hello", {"role": "client", "password": secret}), conn=c_correct)
    assert c_correct.closed
    assert c_correct.name not in server._authenticated_conns
    assert any(
        k == "hello" and d.get("auth") == "unauthorized" and "blocked" in d.get("error", "").lower()
        for k, d in c_correct.frames
    )

    # Another IP is unaffected
    other = FakeConn("10.0.0.50", 52000)
    await server.dispatch(("hello", {"role": "client", "password": secret}), conn=other)
    assert not other.closed
    assert other.name in server._authenticated_conns

    # Unblock IP -> now correct password succeeds again
    assert server.unblock_ip(attacker_ip) is True
    assert not server.is_ip_blocked(attacker_ip)
    assert server.get_blocked_ips() == []

    c_after = FakeConn(attacker_ip, 51012)
    await server.dispatch(("hello", {"role": "client", "password": secret}), conn=c_after)
    assert not c_after.closed
    assert c_after.name in server._authenticated_conns


@pytest.mark.asyncio
async def test_successful_login_resets_failed_attempt_streak():
    secret = "Reset#Me99"
    cfg = Config(password=secret, max_failed_attempts=10)
    server = DeskServer(cfg, DummyCapture(), DummyInjector())
    ip = "192.168.1.77"

    # 8 failures
    for i in range(8):
        c = FakeConn(ip, 53000 + i)
        await server.dispatch(("hello", {"role": "client", "password": "nope"}), conn=c)
    assert not server.is_ip_blocked(ip)

    # 1 success resets streak
    c_ok = FakeConn(ip, 53010)
    await server.dispatch(("hello", {"role": "client", "password": secret}), conn=c_ok)
    assert not c_ok.closed

    # 5 more failures should NOT block because streak was reset
    for i in range(5):
        c = FakeConn(ip, 53020 + i)
        await server.dispatch(("hello", {"role": "client", "password": "nope"}), conn=c)
    assert not server.is_ip_blocked(ip)
