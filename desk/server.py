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
        self._multi_monitor_conns: set[str] = set()
        self._client_monitor_filters: dict[str, list[int]] = {}
        self._monitors_cache: list[dict] = []
        self._last_frame_sizes: dict[int, tuple[int, int]] = {}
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

    def _get_monitors(self) -> list[dict]:
        if hasattr(self.capture, "list_monitors"):
            try:
                self._monitors_cache = self.capture.list_monitors()
                return self._monitors_cache
            except Exception:
                pass
        w = self.screen_w or 1920
        h = self.screen_h or 1080
        self._monitors_cache = [{
            "id": 0, "name": "Display 1", "left": 0, "top": 0,
            "width": w, "height": h, "primary": True,
        }]
        return self._monitors_cache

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
            active_names = set(self.ws.clients.keys())
            self._initialized_conns &= active_names
            self._authenticated_conns &= active_names
            self._multi_monitor_conns &= active_names

            legacy_clients = [c for c in active_clients if c.name not in self._multi_monitor_conns]
            mm_clients = [c for c in active_clients if c.name in self._multi_monitor_conns]

            # 1. Multi-monitor streaming (for Android XR & multi-panel clients)
            if mm_clients and hasattr(self.capture, "grab_all"):
                needed_ids: set[int] = set()
                all_mons = self._get_monitors()
                all_ids = [m["id"] for m in all_mons]
                for c in mm_clients:
                    filt = self._client_monitor_filters.get(c.name)
                    if filt:
                        needed_ids.update(mid for mid in filt if mid in all_ids)
                    else:
                        needed_ids.update(all_ids)
                if not needed_ids:
                    needed_ids.add(0)

                try:
                    mon_frames = await asyncio.to_thread(
                        self.capture.grab_all, sorted(needed_ids)
                    )
                except Exception as ex:
                    log.warning("Multi-monitor capture failed: %s", ex)
                    await asyncio.sleep(2.0)
                    continue

                frame_map = {mid: (w, h, img) for mid, w, h, img in mon_frames}
                for mid, (w, h, _img) in frame_map.items():
                    self._last_frame_sizes[mid] = (w, h)
                if 0 in frame_map:
                    self.screen_w, self.screen_h = frame_map[0][0], frame_map[0][1]

                for conn in mm_clients:
                    flags = 0
                    if conn.name not in self._initialized_conns:
                        self._initialized_conns.add(conn.name)
                        flags |= protocol.FLAG_FIRST
                        await conn.push_frame(protocol.enc_monitors(all_mons))
                    filt = self._client_monitor_filters.get(conn.name)
                    send_ids = filt if filt else sorted(frame_map.keys())
                    for mid in send_ids:
                        if mid in frame_map:
                            w, h, img = frame_map[mid]
                            await conn.push_frame(
                                protocol.enc_frame_mon(mid, w, h, protocol.CODEC_JPEG, img, flags)
                            )

                # If there are also legacy clients, reuse monitor 0 frame without re-capturing
                if legacy_clients and 0 in frame_map:
                    w, h, img = frame_map[0]
                    for conn in legacy_clients:
                        flags = 0
                        if conn.name not in self._initialized_conns:
                            self._initialized_conns.add(conn.name)
                            flags |= protocol.FLAG_FIRST
                            await conn.push_frame(protocol.enc_screen(w, h))
                        await conn.push_frame(protocol.enc_frame(w, h, protocol.CODEC_JPEG, img, flags))
            else:
                # 2. Legacy single-monitor capture path
                try:
                    w, h, img = await asyncio.to_thread(self.capture.grab)
                except Exception as ex:
                    log.warning("Capture failed (check screen recording permissions): %s", ex)
                    await asyncio.sleep(2.0)
                    continue

                self.screen_w, self.screen_h = w, h
                self._last_frame_sizes[0] = (w, h)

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
                if data.get("multi_monitor"):
                    self._multi_monitor_conns.add(conn.name)
                    req_mons = data.get("monitors")
                    if isinstance(req_mons, list) and all(isinstance(x, int) for x in req_mons):
                        self._client_monitor_filters[conn.name] = req_mons
                    else:
                        self._client_monitor_filters.pop(conn.name, None)

            mons = self._get_monitors()
            target = [conn] if conn else list(self.ws.clients.values())
            for c in target:
                await c.push_frame(protocol.enc_hello(
                    role="server", auth="ok", name=self.cfg.name,
                    screen_w=self.screen_w, screen_h=self.screen_h,
                    fps=self.cfg.fps, quality=self.cfg.quality,
                    multi_monitor=True, monitors=mons))
                if c.name in self._multi_monitor_conns:
                    await c.push_frame(protocol.enc_monitors(mons))
                elif self.screen_w > 0 and self.screen_h > 0:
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
        elif kind == "move_mon":
            mon_id, x, y = data
            vx, vy = self._map_monitor_coords(mon_id, x, y)
            await asyncio.to_thread(self.injector.move, vx, vy)
        elif kind == "down":
            await asyncio.to_thread(self.injector.down, data)
        elif kind == "up":
            await asyncio.to_thread(self.injector.up, data)
        elif kind == "scroll":
            dx, dy = data
            await asyncio.to_thread(self.injector.scroll, dx, dy)
        elif kind == "key":
            vk, state = data
            await asyncio.to_thread(self.injector.key, vk, state)
        elif kind == "text":
            await asyncio.to_thread(self.injector.text, data)
        else:
            pass

    def _map_monitor_coords(self, mon_id: int, x: int, y: int) -> tuple[int, int]:
        """Translate monitor-local coordinates (from captured frame) into virtual desktop coords."""
        mons = self._monitors_cache or self._get_monitors()
        mon = next((m for m in mons if m["id"] == mon_id), None)
        if not mon:
            return x, y
        fw, fh = self._last_frame_sizes.get(mon_id, (mon["width"], mon["height"]))
        if fw > 0 and fh > 0 and (fw != mon["width"] or fh != mon["height"]):
            sx = int(x * mon["width"] / fw)
            sy = int(y * mon["height"] / fh)
        else:
            sx, sy = x, y
        return int(mon["left"]) + sx, int(mon["top"]) + sy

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
