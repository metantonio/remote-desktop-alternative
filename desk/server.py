"""Remote/controlled side of desk (server).

Starts a WebSocket server, captures the local screen at a target fps and
streams JPEG frames to every controller, and injects their mouse/keyboard.
"""
from __future__ import annotations
import asyncio
import hmac
import logging
import time

from . import protocol
from .transport import DeskWS
from .capture import Capture
from .injector import Injector

from .discovery import BeaconBroadcaster

log = logging.getLogger("desk.server")


class DeskServer:
    def __init__(self, cfg, capture: Capture, injector: Injector):
        self.cfg = cfg
        self.capture = capture
        self.injector = injector
        self.ws = DeskWS(cfg.host, cfg.port)
        self.ws.on_frame = self._on_client_frame
        self._running = False
        self.screen_w, self.screen_h = 0, 0
        self.password = getattr(cfg, "password", "")
        self.max_failed_attempts = max(1, int(getattr(cfg, "max_failed_attempts", 10)))
        self._initialized_conns = set()
        self._authenticated_conns = set()
        self._client_names: dict[str, str] = {}
        self._failed_attempts: dict[str, int] = {}
        self._blocked_ips: dict[str, dict] = {}
        disc_port = getattr(cfg, "discovery_port", 8766)
        self._beacon = BeaconBroadcaster(
            port=self.cfg.port,
            discovery_port=disc_port,
            name=self.cfg.name,
            protected=bool(self.password),
        )

    async def run(self):
        self._running = True
        await self.ws.start()
        self._beacon.start()
        cap = asyncio.create_task(self._capture_loop())
        try:
            while self._running:
                await asyncio.sleep(0.2)
        except asyncio.CancelledError:
            pass
        finally:
            self._beacon.stop()
            cap.cancel()
            try:
                await cap
            except asyncio.CancelledError:
                pass
            await self.ws.stop()

    async def _capture_loop(self):
        interval = 1.0 / max(1.0, float(self.cfg.fps))
        while self._running:
            # Only grab screen when at least one client is connected and authenticated
            active_clients = [
                conn for conn in self.ws.clients.values()
                if not self.password or conn.name in self._authenticated_conns
            ]
            if not active_clients:
                await asyncio.sleep(0.25)
                continue

            t0 = asyncio.get_running_loop().time()
            try:
                w, h, img = await asyncio.to_thread(self.capture.grab)
            except Exception as ex:
                log.warning("Capture failed (check screen recording permissions): %s", ex)
                await asyncio.sleep(2.0)
                continue

            self.screen_w, self.screen_h = w, h
            active_names = set(self.ws.clients.keys())
            self._initialized_conns &= active_names
            self._authenticated_conns &= active_names

            for conn in active_clients:
                flags = 0
                if conn.name not in self._initialized_conns:
                    self._initialized_conns.add(conn.name)
                    flags |= protocol.FLAG_FIRST
                    await conn.push_frame(protocol.enc_screen(w, h))
                await conn.push_frame(protocol.enc_frame(w, h, protocol.CODEC_JPEG, img, flags))
            elapsed = asyncio.get_running_loop().time() - t0
            await asyncio.sleep(max(0.001, interval - elapsed))

    async def _on_client_frame(self, conn, ftype, payload):
        try:
            obj = protocol.decode_frame(ftype, payload)
        except Exception as ex:
            log.warning("bad frame from %r: %s", conn.name, ex)
            return
        await self.dispatch(obj, conn=conn)

    @staticmethod
    def _extract_client_ip(conn) -> str | None:
        if conn is None:
            return None
        ws = getattr(conn, "ws", None)
        addr = getattr(ws, "remote_address", None)
        if isinstance(addr, (tuple, list)) and len(addr) >= 1 and addr[0]:
            return str(addr[0])
        name = str(getattr(conn, "name", "") or "").strip()
        if not name:
            return None
        # Handle stringified tuple like "('192.168.1.5', 54321)"
        if name.startswith("(") and "'" in name:
            parts = name.split("'")
            if len(parts) >= 2 and parts[1]:
                return parts[1]
        if ":" in name and not name.startswith("["):
            return name.rsplit(":", 1)[0]
        return name

    def is_ip_blocked(self, ip: str) -> bool:
        return ip in self._blocked_ips

    def get_blocked_ips(self) -> list[dict]:
        """Return a snapshot of currently blocked IPs for UI display."""
        return [dict(v) for v in self._blocked_ips.values()]

    def unblock_ip(self, ip: str) -> bool:
        """Unblock an IP and reset its consecutive failed attempt counter."""
        removed = self._blocked_ips.pop(ip, None) is not None
        self._failed_attempts.pop(ip, None)
        if removed:
            log.info("Unblocked IP %s", ip)
        return removed

    def unblock_all_ips(self) -> int:
        count = len(self._blocked_ips)
        self._blocked_ips.clear()
        self._failed_attempts.clear()
        if count:
            log.info("Unblocked all %d blocked IP(s)", count)
        return count

    async def dispatch(self, obj, conn=None):
        kind, data = obj
        client_ip = self._extract_client_ip(conn)

        if kind == "hello":
            # Reject blocked IPs immediately
            if client_ip and client_ip in self._blocked_ips:
                log.warning("Rejected connection from blocked IP %s", client_ip)
                if conn:
                    await conn.push_frame(protocol.enc_hello(
                        role="server",
                        auth="unauthorized",
                        error="IP blocked due to too many failed attempts",
                    ))
                    await conn.push_frame(protocol.enc_log("Connection rejected: Your IP is blocked."))
                    await conn.close()
                return

            # Check password authentication
            if self.password:
                client_pass = str(data.get("password", "")) if isinstance(data, dict) else ""
                if not hmac.compare_digest(client_pass.encode("utf-8"), self.password.encode("utf-8")):
                    err_msg = "Invalid password"
                    if client_ip:
                        count = self._failed_attempts.get(client_ip, 0) + 1
                        self._failed_attempts[client_ip] = count
                        if count >= self.max_failed_attempts:
                            self._blocked_ips[client_ip] = {
                                "ip": client_ip,
                                "attempts": count,
                                "blocked_at": time.time(),
                            }
                            err_msg = f"Too many failed attempts ({count}). IP blocked."
                            log.warning(
                                "Blocked IP %s after %d consecutive failed password attempts",
                                client_ip, count,
                            )
                        else:
                            remaining = self.max_failed_attempts - count
                            err_msg = f"Invalid password ({remaining} attempts remaining)"
                            log.warning(
                                "Authentication failed for IP %s (%d/%d)",
                                client_ip, count, self.max_failed_attempts,
                            )
                    else:
                        log.warning("Authentication failed for client %r", getattr(conn, "name", "unknown"))

                    if conn:
                        await conn.push_frame(protocol.enc_hello(
                            role="server", auth="unauthorized", error=err_msg
                        ))
                        await conn.push_frame(protocol.enc_log(f"Authentication failed: {err_msg}"))
                        await conn.close()
                    return

                # Successful login resets consecutive failure streak for this IP
                if client_ip:
                    self._failed_attempts.pop(client_ip, None)
                if conn:
                    self._authenticated_conns.add(conn.name)
            else:
                if conn:
                    self._authenticated_conns.add(conn.name)

            if conn and isinstance(data, dict):
                label = str(data.get("name", "")).strip()
                if label:
                    self._client_names[conn.name] = label
            target = [conn] if conn else list(self.ws.clients.values())
            for c in target:
                await c.push_frame(protocol.enc_hello(
                    role="server", auth="ok", name=self.cfg.name,
                    screen_w=self.screen_w, screen_h=self.screen_h,
                    fps=self.cfg.fps, quality=self.cfg.quality))
                if self.screen_w > 0 and self.screen_h > 0:
                    await c.push_frame(protocol.enc_screen(self.screen_w, self.screen_h))
            return

        # Restrict remote control and ping to authenticated clients
        if self.password and conn and conn.name not in self._authenticated_conns:
            return

        if kind == "ping":
            target = [conn] if conn else list(self.ws.clients.values())
            for c in target:
                await c.push_frame(protocol.enc_pong())
        elif kind == "stop":
            self._running = False
        elif kind == "move":
            x, y = data
            await asyncio.to_thread(self.injector.move, x, y)
        elif kind == "down":
            await asyncio.to_thread(self.injector.down, data)
        elif kind == "up":
            await asyncio.to_thread(self.injector.up, data)
        elif kind == "key":
            vk, state = data
            await asyncio.to_thread(self.injector.key, vk, state)
        elif kind == "text":
            await asyncio.to_thread(self.injector.text, data)
        else:
            pass

    def get_connected_clients(self) -> list[dict]:
        """Return a snapshot of currently connected clients for UI display."""
        result = []
        for conn_id, conn in list(self.ws.clients.items()):
            addr = getattr(conn.ws, "remote_address", None)
            if isinstance(addr, (tuple, list)) and len(addr) >= 2:
                addr_str = f"{addr[0]}:{addr[1]}"
            else:
                addr_str = str(conn_id)
            result.append({
                "id": conn_id,
                "name": self._client_names.get(conn_id, "Remote Client"),
                "address": addr_str,
                "authenticated": (not self.password) or (conn_id in self._authenticated_conns),
            })
        return result

    async def disconnect_client(self, conn_id: str) -> None:
        conn = self.ws.clients.get(conn_id)
        if conn:
            await conn.close()
            self._authenticated_conns.discard(conn_id)
            self._initialized_conns.discard(conn_id)
            self._client_names.pop(conn_id, None)

    async def stop(self):
        self._running = False
        self._beacon.stop()
        await self.ws.stop()
