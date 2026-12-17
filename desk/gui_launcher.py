"""Modern graphical launcher for Desk (AnyDesk alternative) built with CustomTkinter.

Provides an AnyDesk-inspired dark UI to share this computer (Host) or
connect to and control a remote computer (Client), with live server status,
connected client management, multi-IP selection, LAN auto-discovery, and
recent connection history.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
import socket
import string
import subprocess
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk

from .capture import Capture
from .cli import get_local_ips
from .config import Config
from .discovery import BeaconListener
from .injector import Injector
from .server import DeskServer

log = logging.getLogger("desk.launcher")

# Cross-platform typography
FONT_FAMILY = "SF Pro Display" if sys.platform == "darwin" else "Segoe UI"
FONT_MONO = "SF Mono" if sys.platform == "darwin" else "Consolas"

# Refined dark slate palette (AnyDesk-inspired, high contrast, cohesive)
BG_WINDOW = "#0d1017"
BG_HEADER = "#131722"
BG_CARD = "#181d2a"
BG_SURFACE = "#111520"
BG_ELEVATED = "#22293a"
BORDER_SUBTLE = "#262e42"
BORDER_STRONG = "#35405a"

TEXT_PRIMARY = "#f8fafc"
TEXT_SECONDARY = "#94a3b8"
TEXT_MUTED = "#64748b"

ACCENT_BLUE = "#3b82f6"
ACCENT_BLUE_HOVER = "#2563eb"
ACCENT_GREEN = "#10b981"
ACCENT_GREEN_HOVER = "#059669"
ACCENT_RED = "#ef4444"
ACCENT_RED_HOVER = "#dc2626"
ACCENT_AMBER = "#f59e0b"

BADGE_IDLE_BG = "#1e2536"
BADGE_LIVE_BG = "#0d3326"
BADGE_WARN_BG = "#33260d"

RECENT_FILE = Path.home() / ".desk_recent.json"
MAX_RECENT = 5


def _load_recent() -> list[str]:
    try:
        if RECENT_FILE.exists():
            data = json.loads(RECENT_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [str(x) for x in data if isinstance(x, str) and x.strip()][:MAX_RECENT]
    except Exception:
        pass
    return []


def _save_recent(items: list[str]) -> None:
    try:
        RECENT_FILE.write_text(json.dumps(items[:MAX_RECENT], indent=2), encoding="utf-8")
    except Exception:
        pass


def _generate_strong_password(length: int = 12) -> str:
    """Generate a random password with uppercase, lowercase, digits, and symbols."""
    upper = string.ascii_uppercase
    lower = string.ascii_lowercase
    digits = string.digits
    symbols = "!@#$%&*-_"
    all_chars = upper + lower + digits + symbols
    chars = [
        secrets.choice(upper),
        secrets.choice(lower),
        secrets.choice(digits),
        secrets.choice(symbols),
    ] + [secrets.choice(all_chars) for _ in range(max(0, length - 4))]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def _format_uptime(seconds: float) -> str:
    total = max(0, int(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


class DeskLauncherApp:
    """Main CustomTkinter application window for Desk."""

    def __init__(self, root: ctk.CTk):
        self.root = root
        self.root.title("Desk — Remote Desktop")
        self.root.geometry("720x780")
        self.root.minsize(640, 700)
        self.root.configure(fg_color=BG_WINDOW)
        self._center_window(720, 780)

        # Runtime state
        self.server: DeskServer | None = None
        self.server_thread: threading.Thread | None = None
        self.server_loop: asyncio.AbstractEventLoop | None = None
        self.server_running = False
        self.server_started_at: float = 0.0
        self._poll_job: str | None = None
        self._last_clients_sig: list[tuple] = []
        self._last_blocked_sig: list[tuple] = []
        self._last_discovered_sig: list[tuple] = []
        self._host_panel_mode: str = "Active Sessions"

        self.local_ips: list[str] = get_local_ips() or ["127.0.0.1"]
        self.selected_ip: str = self.local_ips[0]
        self.recent_hosts: list[str] = _load_recent()
        self.hostname: str = socket.gethostname()

        # Fonts
        self.f_brand = ctk.CTkFont(family=FONT_FAMILY, size=18, weight="bold")
        self.f_h2 = ctk.CTkFont(family=FONT_FAMILY, size=13, weight="bold")
        self.f_body = ctk.CTkFont(family=FONT_FAMILY, size=12)
        self.f_small = ctk.CTkFont(family=FONT_FAMILY, size=11)
        self.f_caption = ctk.CTkFont(family=FONT_FAMILY, size=10)
        self.f_cta = ctk.CTkFont(family=FONT_FAMILY, size=14, weight="bold")
        self.f_mono_hero = ctk.CTkFont(family=FONT_MONO, size=20, weight="bold")
        self.f_mono = ctk.CTkFont(family=FONT_MONO, size=12)
        self.f_mono_sm = ctk.CTkFont(family=FONT_MONO, size=11)

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        # Start LAN auto-discovery listener
        self.listener = BeaconListener(on_update=self._on_discovered_devices)
        self.listener.start()

        # Start periodic UI refresh for server uptime & connected clients
        self._schedule_poll()

    def _center_window(self, w: int, h: int) -> None:
        try:
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            x = max(0, (sw - w) // 2)
            y = max(0, (sh - h) // 2 - 20)
            self.root.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            pass

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        # 1. Top Header Bar
        header = ctk.CTkFrame(self.root, fg_color=BG_HEADER, corner_radius=0, height=68)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)

        header_inner = ctk.CTkFrame(header, fg_color="transparent")
        header_inner.pack(fill="both", expand=True, padx=20, pady=12)

        # Left: Brand mark + title + hostname
        brand_row = ctk.CTkFrame(header_inner, fg_color="transparent")
        brand_row.pack(side="left", fill="y")

        logo_pill = ctk.CTkFrame(
            brand_row, width=36, height=36, corner_radius=10, fg_color=ACCENT_BLUE
        )
        logo_pill.pack(side="left", padx=(0, 12))
        logo_pill.pack_propagate(False)
        ctk.CTkLabel(
            logo_pill,
            text="D",
            font=ctk.CTkFont(family=FONT_FAMILY, size=18, weight="bold"),
            text_color="#ffffff",
        ).place(relx=0.5, rely=0.5, anchor="center")

        title_col = ctk.CTkFrame(brand_row, fg_color="transparent")
        title_col.pack(side="left")

        title_line = ctk.CTkFrame(title_col, fg_color="transparent")
        title_line.pack(anchor="w")
        ctk.CTkLabel(
            title_line, text="DESK", font=self.f_brand, text_color=TEXT_PRIMARY
        ).pack(side="left")
        ctk.CTkLabel(
            title_line,
            text=f"  •  {self.hostname}",
            font=self.f_small,
            text_color=TEXT_MUTED,
        ).pack(side="left", pady=(2, 0))

        ctk.CTkLabel(
            title_col,
            text="Cross-Platform Remote Desktop",
            font=self.f_caption,
            text_color=TEXT_SECONDARY,
        ).pack(anchor="w")

        # Right: Live Host Status Pill
        self.status_pill = ctk.CTkFrame(
            header_inner,
            fg_color=BADGE_IDLE_BG,
            corner_radius=20,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        self.status_pill.pack(side="right", pady=4)

        self.status_dot = ctk.CTkLabel(
            self.status_pill,
            text="●",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        )
        self.status_dot.pack(side="left", padx=(12, 6), pady=5)

        self.status_pill_label = ctk.CTkLabel(
            self.status_pill,
            text="Host Offline",
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            text_color=TEXT_SECONDARY,
        )
        self.status_pill_label.pack(side="left", padx=(0, 12), pady=5)

        # Divider under header
        ctk.CTkFrame(self.root, height=1, fg_color=BORDER_SUBTLE, corner_radius=0).pack(
            fill="x"
        )

        # 2. Navigation Bar (Segmented Control)
        nav_wrap = ctk.CTkFrame(self.root, fg_color=BG_WINDOW)
        nav_wrap.pack(fill="x", padx=20, pady=(14, 6))

        self.mode_switch = ctk.CTkSegmentedButton(
            nav_wrap,
            values=["Share This PC (Host)", "Control Remote PC (Client)"],
            command=self._on_mode_change,
            height=38,
            corner_radius=10,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            fg_color=BG_CARD,
            selected_color=ACCENT_BLUE,
            selected_hover_color=ACCENT_BLUE_HOVER,
            unselected_color=BG_CARD,
            unselected_hover_color=BG_ELEVATED,
            text_color=TEXT_PRIMARY,
            text_color_disabled=TEXT_MUTED,
        )
        self.mode_switch.pack(fill="x")
        self.mode_switch.set("Share This PC (Host)")

        # 3. Footer Status Bar (packed side="bottom" BEFORE main content so it is never clipped)
        footer = ctk.CTkFrame(self.root, fg_color=BG_HEADER, corner_radius=0, height=32)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)

        ctk.CTkFrame(self.root, height=1, fg_color=BORDER_SUBTLE, corner_radius=0).pack(
            fill="x", side="bottom"
        )

        self.footer_status = ctk.CTkLabel(
            footer,
            text="Ready",
            font=self.f_small,
            text_color=TEXT_SECONDARY,
            anchor="w",
        )
        self.footer_status.pack(side="left", padx=18)

        platform_name = {"win32": "Windows", "darwin": "macOS"}.get(
            sys.platform, "Linux"
        )
        ctk.CTkLabel(
            footer,
            text=f"Desk v1.2  •  {platform_name}",
            font=self.f_caption,
            text_color=TEXT_MUTED,
        ).pack(side="right", padx=18)

        # 4. Main Content Stack
        self.content = ctk.CTkFrame(self.root, fg_color="transparent")
        self.content.pack(fill="both", expand=True, padx=20, pady=(6, 10))
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)

        self.host_view = ctk.CTkFrame(self.content, fg_color="transparent")
        self.host_view.grid(row=0, column=0, sticky="nsew")
        self._build_host_view(self.host_view)

        self.client_view = ctk.CTkFrame(self.content, fg_color="transparent")
        self.client_view.grid(row=0, column=0, sticky="nsew")
        self._build_client_view(self.client_view)

        self.host_view.tkraise()

    def _make_card(self, parent, title: str, subtitle: str | None = None) -> ctk.CTkFrame:
        card = ctk.CTkFrame(
            parent,
            fg_color=BG_CARD,
            corner_radius=14,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        hdr = ctk.CTkFrame(card, fg_color="transparent")
        hdr.pack(fill="x", padx=16, pady=(12, 6))

        ctk.CTkLabel(
            hdr, text=title, font=self.f_h2, text_color=TEXT_PRIMARY
        ).pack(side="left")

        if subtitle:
            ctk.CTkLabel(
                hdr, text=subtitle, font=self.f_caption, text_color=TEXT_MUTED
            ).pack(side="right")

        return card

    # ------------------------------------------------------------------
    # Host View (Share This PC)
    # ------------------------------------------------------------------
    def _build_host_view(self, parent: ctk.CTkFrame) -> None:
        # Card 1: This Desk Address (Hero)
        addr_card = self._make_card(
            parent, "This Desk Address", "Share this address with the remote controller"
        )
        addr_card.pack(fill="x", pady=(0, 10))

        hero_row = ctk.CTkFrame(addr_card, fg_color="transparent")
        hero_row.pack(fill="x", padx=16, pady=(2, 8))

        addr_pill = ctk.CTkFrame(
            hero_row,
            fg_color=BG_SURFACE,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_STRONG,
            height=48,
        )
        addr_pill.pack(side="left", fill="x", expand=True, padx=(0, 10))
        addr_pill.pack_propagate(False)

        self.lbl_address = ctk.CTkLabel(
            addr_pill,
            text=f"{self.selected_ip}:8765",
            font=self.f_mono_hero,
            text_color=TEXT_PRIMARY,
            anchor="w",
        )
        self.lbl_address.pack(side="left", padx=14, fill="both", expand=True)

        self.btn_copy_addr = ctk.CTkButton(
            hero_row,
            text="Copy Address",
            width=126,
            height=48,
            corner_radius=10,
            font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
            fg_color=BG_ELEVATED,
            hover_color=BORDER_STRONG,
            text_color=TEXT_PRIMARY,
            command=self._copy_address,
        )
        self.btn_copy_addr.pack(side="right")

        # Network interface / IP selector row
        net_row = ctk.CTkFrame(addr_card, fg_color="transparent")
        net_row.pack(fill="x", padx=16, pady=(0, 12))

        ctk.CTkLabel(
            net_row,
            text="Network Interface:",
            font=self.f_small,
            text_color=TEXT_SECONDARY,
        ).pack(side="left", padx=(0, 8))

        self.ip_menu = ctk.CTkOptionMenu(
            net_row,
            values=self.local_ips,
            command=self._on_ip_selected,
            height=30,
            width=190,
            corner_radius=8,
            font=self.f_mono_sm,
            fg_color=BG_SURFACE,
            button_color=BG_ELEVATED,
            button_hover_color=BORDER_STRONG,
            dropdown_fg_color=BG_CARD,
            dropdown_hover_color=BG_ELEVATED,
            text_color=TEXT_PRIMARY,
        )
        self.ip_menu.set(self.selected_ip)
        self.ip_menu.pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            net_row,
            text="Refresh IPs",
            width=88,
            height=30,
            corner_radius=8,
            font=self.f_small,
            fg_color=BG_SURFACE,
            hover_color=BG_ELEVATED,
            border_width=1,
            border_color=BORDER_SUBTLE,
            text_color=TEXT_SECONDARY,
            command=self._refresh_ips,
        ).pack(side="left")

        # Card 2: Security & Access
        sec_card = self._make_card(parent, "Security & Access")
        sec_card.pack(fill="x", pady=(0, 10))

        # Security status badge inside card header (re-attached via row)
        sec_row = ctk.CTkFrame(sec_card, fg_color="transparent")
        sec_row.pack(fill="x", padx=16, pady=(2, 8))

        self.host_pass_entry = ctk.CTkEntry(
            sec_row,
            placeholder_text="Optional password (letters, numbers & symbols; blank = open)",
            height=38,
            corner_radius=9,
            font=self.f_mono,
            fg_color=BG_SURFACE,
            border_color=BORDER_STRONG,
            text_color=TEXT_PRIMARY,
            placeholder_text_color=TEXT_MUTED,
        )
        self.host_pass_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.host_pass_entry.bind("<KeyRelease>", lambda _e: self._update_security_badge())

        self.host_show_pass = True
        self.btn_host_eye = ctk.CTkButton(
            sec_row,
            text="Hide",
            width=58,
            height=38,
            corner_radius=9,
            font=self.f_small,
            fg_color=BG_ELEVATED,
            hover_color=BORDER_STRONG,
            text_color=TEXT_PRIMARY,
            command=self._toggle_host_pass,
        )
        self.btn_host_eye.pack(side="left", padx=(0, 8))

        self.btn_gen_pin = ctk.CTkButton(
            sec_row,
            text="Generate Password",
            width=136,
            height=38,
            corner_radius=9,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=BG_ELEVATED,
            hover_color=BORDER_STRONG,
            text_color=TEXT_PRIMARY,
            command=self._generate_password,
        )
        self.btn_gen_pin.pack(side="left")

        sec_foot = ctk.CTkFrame(sec_card, fg_color="transparent")
        sec_foot.pack(fill="x", padx=16, pady=(0, 12))

        self.lbl_sec_badge = ctk.CTkLabel(
            sec_foot,
            text="● Open access — anyone on your network can connect",
            font=self.f_small,
            text_color=ACCENT_AMBER,
        )
        self.lbl_sec_badge.pack(side="left")

        self.btn_copy_pin = ctk.CTkButton(
            sec_foot,
            text="Copy Password",
            width=106,
            height=26,
            corner_radius=7,
            font=self.f_caption,
            fg_color=BG_SURFACE,
            hover_color=BG_ELEVATED,
            border_width=1,
            border_color=BORDER_SUBTLE,
            text_color=TEXT_PRIMARY,
            command=self._copy_password,
        )

        # Card 3: Stream Settings
        try:
            detected_mons = len(Capture().list_monitors())
        except Exception:
            detected_mons = 1
        mon_label = (
            f"{detected_mons} displays ready for Multi-Monitor / XR"
            if detected_mons > 1
            else "1 display detected (add a 2nd/virtual monitor for dual XR)"
        )
        opts_card = self._make_card(parent, "Stream Settings", mon_label)
        opts_card.pack(fill="x", pady=(0, 10))

        opts_grid = ctk.CTkFrame(opts_card, fg_color="transparent")
        opts_grid.pack(fill="x", padx=16, pady=(2, 14))
        opts_grid.grid_columnconfigure(0, weight=1)
        opts_grid.grid_columnconfigure(1, weight=2)
        opts_grid.grid_columnconfigure(2, weight=2)

        # Col 0: Port
        port_col = ctk.CTkFrame(opts_grid, fg_color="transparent")
        port_col.grid(row=0, column=0, sticky="ew", padx=(0, 14))
        ctk.CTkLabel(
            port_col, text="Port", font=self.f_small, text_color=TEXT_SECONDARY
        ).pack(anchor="w", pady=(0, 4))
        self.port_entry = ctk.CTkEntry(
            port_col,
            height=34,
            width=88,
            corner_radius=8,
            font=self.f_mono,
            fg_color=BG_SURFACE,
            border_color=BORDER_STRONG,
            text_color=TEXT_PRIMARY,
        )
        self.port_entry.insert(0, "8765")
        self.port_entry.pack(anchor="w")
        self.port_entry.bind("<KeyRelease>", lambda _e: self._update_address_preview())

        # Col 1: FPS
        fps_col = ctk.CTkFrame(opts_grid, fg_color="transparent")
        fps_col.grid(row=0, column=1, sticky="ew", padx=(0, 14))
        ctk.CTkLabel(
            fps_col, text="Frame Rate (FPS)", font=self.f_small, text_color=TEXT_SECONDARY
        ).pack(anchor="w", pady=(0, 4))
        self.fps_seg = ctk.CTkSegmentedButton(
            fps_col,
            values=["15", "30", "60"],
            height=34,
            corner_radius=8,
            font=self.f_small,
            fg_color=BG_SURFACE,
            selected_color=ACCENT_BLUE,
            selected_hover_color=ACCENT_BLUE_HOVER,
            unselected_color=BG_SURFACE,
            unselected_hover_color=BG_ELEVATED,
        )
        self.fps_seg.set("30")
        self.fps_seg.pack(fill="x")

        # Col 2: Quality slider
        qual_col = ctk.CTkFrame(opts_grid, fg_color="transparent")
        qual_col.grid(row=0, column=2, sticky="ew")
        qual_hdr = ctk.CTkFrame(qual_col, fg_color="transparent")
        qual_hdr.pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(
            qual_hdr, text="JPEG Quality", font=self.f_small, text_color=TEXT_SECONDARY
        ).pack(side="left")
        self.lbl_qual_val = ctk.CTkLabel(
            qual_hdr,
            text="80%",
            font=ctk.CTkFont(family=FONT_MONO, size=11, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        self.lbl_qual_val.pack(side="right")

        self.qual_slider = ctk.CTkSlider(
            qual_col,
            from_=40,
            to=95,
            number_of_steps=11,
            height=18,
            progress_color=ACCENT_BLUE,
            button_color=TEXT_PRIMARY,
            button_hover_color="#cbd5e1",
            fg_color=BG_SURFACE,
            command=self._on_quality_change,
        )
        self.qual_slider.set(80)
        self.qual_slider.pack(fill="x", pady=(6, 0))

        # Primary Host Action Button (packed side="bottom" BEFORE sessions_card so it never gets clipped)
        self.btn_server_toggle = ctk.CTkButton(
            parent,
            text="Start Sharing This Screen",
            height=48,
            corner_radius=12,
            font=self.f_cta,
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_BLUE_HOVER,
            text_color="#ffffff",
            command=self._toggle_server,
        )
        self.btn_server_toggle.pack(fill="x", side="bottom")

        # Card 4: Active Sessions & Blocked IPs
        sessions_card = ctk.CTkFrame(
            parent,
            fg_color=BG_CARD,
            corner_radius=14,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        sessions_card.pack(fill="both", expand=True, pady=(0, 12))

        sess_hdr = ctk.CTkFrame(sessions_card, fg_color="transparent")
        sess_hdr.pack(fill="x", padx=14, pady=(10, 8))

        self.host_panel_switch = ctk.CTkSegmentedButton(
            sess_hdr,
            values=["Active Sessions", "Blocked IPs"],
            command=self._on_host_panel_change,
            height=30,
            corner_radius=8,
            font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
            fg_color=BG_SURFACE,
            selected_color=ACCENT_BLUE,
            selected_hover_color=ACCENT_BLUE_HOVER,
            unselected_color=BG_SURFACE,
            unselected_hover_color=BG_ELEVATED,
            text_color=TEXT_PRIMARY,
        )
        self.host_panel_switch.set("Active Sessions")
        self.host_panel_switch.pack(side="left")

        self.blocked_badge_lbl = ctk.CTkLabel(
            sess_hdr,
            text="",
            font=ctk.CTkFont(family=FONT_FAMILY, size=10, weight="bold"),
            text_color=ACCENT_RED,
        )
        self.blocked_badge_lbl.pack(side="right", padx=(8, 0))

        self.clients_count_lbl = ctk.CTkLabel(
            sess_hdr,
            text="0 connected",
            font=self.f_caption,
            text_color=TEXT_MUTED,
        )
        self.clients_count_lbl.pack(side="right")

        self.panel_stack = ctk.CTkFrame(sessions_card, fg_color="transparent")
        self.panel_stack.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        self.panel_stack.grid_rowconfigure(0, weight=1)
        self.panel_stack.grid_columnconfigure(0, weight=1)

        self.clients_list = ctk.CTkScrollableFrame(
            self.panel_stack,
            fg_color=BG_SURFACE,
            corner_radius=10,
            height=96,
            scrollbar_button_color=BG_ELEVATED,
            scrollbar_button_hover_color=BORDER_STRONG,
        )
        self.clients_list.grid(row=0, column=0, sticky="nsew")

        self.blocked_list = ctk.CTkScrollableFrame(
            self.panel_stack,
            fg_color=BG_SURFACE,
            corner_radius=10,
            height=96,
            scrollbar_button_color=BG_ELEVATED,
            scrollbar_button_hover_color=BORDER_STRONG,
        )
        self.blocked_list.grid(row=0, column=0, sticky="nsew")

        self.clients_list.tkraise()
        self._render_connected_clients([])
        self._render_blocked_ips([])

    # ------------------------------------------------------------------
    # Client View (Control Remote PC)
    # ------------------------------------------------------------------
    def _build_client_view(self, parent: ctk.CTkFrame) -> None:
        # Card 1: Quick Connect
        conn_card = self._make_card(
            parent, "Connect to Remote Desk", "Press Enter to connect"
        )
        conn_card.pack(fill="x", pady=(0, 10))

        form = ctk.CTkFrame(conn_card, fg_color="transparent")
        form.pack(fill="x", padx=16, pady=(2, 14))

        ctk.CTkLabel(
            form, text="Remote Address", font=self.f_small, text_color=TEXT_SECONDARY
        ).pack(anchor="w", pady=(0, 4))

        self.remote_entry = ctk.CTkEntry(
            form,
            placeholder_text="192.168.1.50:8765  or  ws://10.0.0.12:8765",
            height=40,
            corner_radius=9,
            font=self.f_mono,
            fg_color=BG_SURFACE,
            border_color=BORDER_STRONG,
            text_color=TEXT_PRIMARY,
            placeholder_text_color=TEXT_MUTED,
        )
        self.remote_entry.pack(fill="x", pady=(0, 10))
        self.remote_entry.bind("<Return>", lambda _e: self._connect_client())

        ctk.CTkLabel(
            form,
            text="Password (if protected)",
            font=self.f_small,
            text_color=TEXT_SECONDARY,
        ).pack(anchor="w", pady=(0, 4))

        pass_row = ctk.CTkFrame(form, fg_color="transparent")
        pass_row.pack(fill="x", pady=(0, 12))

        self.client_pass_entry = ctk.CTkEntry(
            pass_row,
            placeholder_text="Leave blank if host is open",
            show="•",
            height=38,
            corner_radius=9,
            font=self.f_mono,
            fg_color=BG_SURFACE,
            border_color=BORDER_STRONG,
            text_color=TEXT_PRIMARY,
            placeholder_text_color=TEXT_MUTED,
        )
        self.client_pass_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.client_pass_entry.bind("<Return>", lambda _e: self._connect_client())

        self.client_show_pass = False
        self.btn_client_eye = ctk.CTkButton(
            pass_row,
            text="Show",
            width=64,
            height=38,
            corner_radius=9,
            font=self.f_small,
            fg_color=BG_ELEVATED,
            hover_color=BORDER_STRONG,
            text_color=TEXT_PRIMARY,
            command=self._toggle_client_pass,
        )
        self.btn_client_eye.pack(side="right")

        self.btn_connect = ctk.CTkButton(
            form,
            text="Connect to Remote Computer",
            height=44,
            corner_radius=11,
            font=self.f_cta,
            fg_color=ACCENT_GREEN,
            hover_color=ACCENT_GREEN_HOVER,
            text_color="#ffffff",
            command=self._connect_client,
        )
        self.btn_connect.pack(fill="x")

        # Card 2: Recent Connections
        self.recent_card = self._make_card(parent, "Recent Connections")
        self.recent_card.pack(fill="x", pady=(0, 10))

        self.recent_row = ctk.CTkFrame(self.recent_card, fg_color="transparent")
        self.recent_row.pack(fill="x", padx=16, pady=(0, 12))
        self._render_recent_chips()

        # Card 3: Nearby Desks (LAN Discovery)
        disc_card = self._make_card(parent, "Nearby Desks on Local Network")
        disc_card.pack(fill="both", expand=True)

        self.disc_badge = ctk.CTkLabel(
            disc_card.winfo_children()[0],
            text="● Scanning LAN • 0 found",
            font=self.f_caption,
            text_color=ACCENT_GREEN,
        )
        self.disc_badge.pack(side="right")

        self.disc_scroll = ctk.CTkScrollableFrame(
            disc_card,
            fg_color=BG_SURFACE,
            corner_radius=10,
            scrollbar_button_color=BG_ELEVATED,
            scrollbar_button_hover_color=BORDER_STRONG,
        )
        self.disc_scroll.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self._render_discovered_devices([])

    # ------------------------------------------------------------------
    # UI Interactions & Helpers
    # ------------------------------------------------------------------
    def _on_mode_change(self, value: str) -> None:
        if "Host" in value:
            self.host_view.tkraise()
        else:
            self.client_view.tkraise()
            self.remote_entry.focus_set()

    def _on_ip_selected(self, ip: str) -> None:
        self.selected_ip = ip
        self._update_address_preview()

    def _refresh_ips(self) -> None:
        ips = get_local_ips() or ["127.0.0.1"]
        self.local_ips = ips
        if self.selected_ip not in ips:
            self.selected_ip = ips[0]
        self.ip_menu.configure(values=ips)
        self.ip_menu.set(self.selected_ip)
        self._update_address_preview()
        self._set_status(f"Detected {len(ips)} local IP address(es).")

    def _update_address_preview(self) -> None:
        port = self.port_entry.get().strip() or "8765"
        self.lbl_address.configure(text=f"{self.selected_ip}:{port}")

    def _on_quality_change(self, val: float) -> None:
        self.lbl_qual_val.configure(text=f"{int(round(val))}%")

    def _toggle_host_pass(self) -> None:
        self.host_show_pass = not self.host_show_pass
        self.host_pass_entry.configure(show="" if self.host_show_pass else "•")
        self.btn_host_eye.configure(text="Hide" if self.host_show_pass else "Show")

    def _toggle_client_pass(self) -> None:
        self.client_show_pass = not self.client_show_pass
        self.client_pass_entry.configure(show="" if self.client_show_pass else "•")
        self.btn_client_eye.configure(text="Hide" if self.client_show_pass else "Show")

    def _generate_password(self) -> None:
        if self.server_running:
            return
        pwd = _generate_strong_password(12)
        self.host_pass_entry.delete(0, "end")
        self.host_pass_entry.insert(0, pwd)
        self.host_show_pass = True
        self.host_pass_entry.configure(show="")
        self.btn_host_eye.configure(text="Hide")
        self._update_security_badge()
        self._set_status("Generated strong 12-character password.")

    def _update_security_badge(self) -> None:
        pw = self.host_pass_entry.get().strip()
        if pw:
            self.lbl_sec_badge.configure(
                text=f"● Protected — blocks IPs after 10 failed attempts ({len(pw)} chars)",
                text_color=ACCENT_GREEN,
            )
            self.btn_copy_pin.pack(side="right")
        else:
            self.lbl_sec_badge.configure(
                text="● Open access — anyone on your network can connect",
                text_color=ACCENT_AMBER,
            )
            self.btn_copy_pin.pack_forget()

    def _copy_address(self) -> None:
        val = self.lbl_address.cget("text")
        self.root.clipboard_clear()
        self.root.clipboard_append(val)
        self._set_status(f"Copied '{val}' to clipboard.")
        self._flash_button(self.btn_copy_addr, "✓ Copied!", "Copy Address")

    def _copy_password(self) -> None:
        val = self.host_pass_entry.get().strip()
        if not val:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(val)
        self._set_status("Copied password to clipboard.")
        self._flash_button(
            self.btn_copy_pin, "✓ Copied", "Copy Password", base_bg=BG_SURFACE
        )

    def _on_host_panel_change(self, value: str) -> None:
        self._host_panel_mode = value
        if value == "Blocked IPs":
            self.blocked_list.tkraise()
        else:
            self.clients_list.tkraise()

    def _flash_button(
        self,
        btn: ctk.CTkButton,
        temp_text: str,
        orig_text: str,
        base_bg: str = BG_ELEVATED,
    ) -> None:
        btn.configure(text=temp_text, fg_color=ACCENT_GREEN, hover_color=ACCENT_GREEN)

        def reset():
            try:
                btn.configure(
                    text=orig_text, fg_color=base_bg, hover_color=BORDER_STRONG
                )
            except Exception:
                pass

        self.root.after(1500, reset)

    def _set_status(self, msg: str) -> None:
        try:
            self.footer_status.configure(text=msg)
        except Exception:
            pass

    def _set_host_inputs_state(self, state: str) -> None:
        self.port_entry.configure(state=state)
        self.host_pass_entry.configure(state=state)
        self.btn_gen_pin.configure(state=state)
        self.fps_seg.configure(state=state)
        self.qual_slider.configure(state=state)

    # ------------------------------------------------------------------
    # Server Lifecycle & Live Polling
    # ------------------------------------------------------------------
    def _toggle_server(self) -> None:
        if not self.server_running:
            self._start_server()
        else:
            self._stop_server()

    def _start_server(self) -> None:
        try:
            port = int(self.port_entry.get().strip())
            if not (1 <= port <= 65535):
                raise ValueError
            fps = int(self.fps_seg.get())
            quality = int(round(self.qual_slider.get()))
        except ValueError:
            messagebox.showerror(
                "Invalid Settings",
                "Please enter a valid port number (1-65535).",
            )
            return

        password = self.host_pass_entry.get().strip()
        cfg = Config(
            host="0.0.0.0",
            port=port,
            fps=fps,
            quality=quality,
            password=password,
            name=self.hostname,
        )
        capture = Capture(fps=fps, quality=quality)
        injector = Injector()
        self.server = DeskServer(cfg, capture, injector)

        self._update_address_preview()
        self.server_running = True
        self.server_started_at = time.time()
        self._last_clients_sig = []
        self._last_blocked_sig = []

        self._set_host_inputs_state("disabled")
        self.btn_server_toggle.configure(
            text="Stop Sharing",
            fg_color=ACCENT_RED,
            hover_color=ACCENT_RED_HOVER,
        )
        self._update_header_pill()
        self._render_connected_clients([])
        self._render_blocked_ips([])

        sec_msg = "Password Protected" if password else "Open Access"
        self._set_status(
            f"Sharing on {self.selected_ip}:{port} ({fps} FPS, {quality}% quality, {sec_msg})"
        )

        def run():
            self.server_loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.server_loop)
            try:
                self.server_loop.run_until_complete(self.server.run())
            except Exception as ex:
                log.warning("Server error: %s", ex)
                self.root.after(0, lambda err=str(ex): self._on_server_error(err))
            finally:
                self.server_loop.close()

        self.server_thread = threading.Thread(target=run, daemon=True)
        self.server_thread.start()

    def _on_server_error(self, err: str) -> None:
        if self.server_running:
            self.server_running = False
            self._set_host_inputs_state("normal")
            self.btn_server_toggle.configure(
                text="Start Sharing This Screen",
                fg_color=ACCENT_BLUE,
                hover_color=ACCENT_BLUE_HOVER,
            )
            self._update_header_pill()
            self._render_connected_clients([])
            self._set_status(f"Server stopped: {err}")
            messagebox.showerror("Host Error", f"Could not start server:\n{err}")

    def _stop_server(self) -> None:
        self._set_status("Stopping server...")
        if self.server and self.server_loop and self.server_loop.is_running():
            try:
                asyncio.run_coroutine_threadsafe(self.server.stop(), self.server_loop)
            except Exception:
                pass
        self.server_running = False
        self.server = None
        self._last_clients_sig = []
        self._last_blocked_sig = []

        self._set_host_inputs_state("normal")
        self.btn_server_toggle.configure(
            text="Start Sharing This Screen",
            fg_color=ACCENT_BLUE,
            hover_color=ACCENT_BLUE_HOVER,
        )
        self._update_header_pill()
        self._render_connected_clients([])
        self._render_blocked_ips([])
        self._set_status("Sharing stopped. Ready.")

    def _kick_client(self, conn_id: str) -> None:
        if self.server and self.server_loop and self.server_loop.is_running():
            asyncio.run_coroutine_threadsafe(
                self.server.disconnect_client(conn_id), self.server_loop
            )
            self._set_status(f"Disconnected client {conn_id}.")

    def _schedule_poll(self) -> None:
        self._poll_server_state()
        self._poll_job = self.root.after(1000, self._schedule_poll)

    def _poll_server_state(self) -> None:
        if not self.server_running or not self.server:
            return
        clients = self.server.get_connected_clients()
        self._update_header_pill(len(clients))
        sig = [(c["id"], c["name"], c["address"], c["authenticated"]) for c in clients]
        if sig != self._last_clients_sig:
            self._last_clients_sig = sig
            self._render_connected_clients(clients)

        blocked = self.server.get_blocked_ips()
        b_sig = [(b["ip"], b["attempts"]) for b in blocked]
        if b_sig != self._last_blocked_sig:
            prev_ips = {x[0] for x in self._last_blocked_sig}
            new_ips = [b["ip"] for b in blocked if b["ip"] not in prev_ips]
            self._last_blocked_sig = b_sig
            self._render_blocked_ips(blocked)
            if new_ips:
                self._set_status(
                    f"Blocked IP {', '.join(new_ips)} after 10 consecutive failed password attempts."
                )

    def _unblock_ip(self, ip: str) -> None:
        if not self.server:
            return
        if self.server.unblock_ip(ip):
            self._set_status(f"Unblocked IP {ip}.")
        blocked = self.server.get_blocked_ips()
        self._last_blocked_sig = [(b["ip"], b["attempts"]) for b in blocked]
        self._render_blocked_ips(blocked)

    def _unblock_all_ips(self) -> None:
        if not self.server:
            return
        n = self.server.unblock_all_ips()
        if n:
            self._set_status(f"Unblocked {n} IP address(es).")
        self._last_blocked_sig = []
        self._render_blocked_ips([])

    def _render_blocked_ips(self, blocked: list[dict]) -> None:
        for child in self.blocked_list.winfo_children():
            child.destroy()

        count = len(blocked)
        if count:
            self.blocked_badge_lbl.configure(text=f"•  {count} blocked")
        else:
            self.blocked_badge_lbl.configure(text="")

        if not blocked:
            ctk.CTkLabel(
                self.blocked_list,
                text="No blocked IPs.\nIPs are automatically blocked after 10 consecutive failed password attempts.",
                font=self.f_small,
                text_color=TEXT_MUTED,
                justify="center",
            ).pack(pady=18)
            return

        if count > 1:
            top_bar = ctk.CTkFrame(self.blocked_list, fg_color="transparent")
            top_bar.pack(fill="x", padx=2, pady=(0, 4))
            ctk.CTkButton(
                top_bar,
                text=f"Unblock All ({count})",
                width=110,
                height=24,
                corner_radius=7,
                font=self.f_caption,
                fg_color=BG_ELEVATED,
                hover_color=ACCENT_GREEN,
                text_color=TEXT_PRIMARY,
                command=self._unblock_all_ips,
            ).pack(side="right")

        for item in blocked:
            ip = item["ip"]
            attempts = item.get("attempts", 10)
            ts = item.get("blocked_at")
            time_str = datetime.fromtimestamp(ts).strftime("%H:%M:%S") if ts else ""

            row = ctk.CTkFrame(
                self.blocked_list,
                fg_color=BG_CARD,
                corner_radius=9,
                border_width=1,
                border_color="#4c1d24",
            )
            row.pack(fill="x", pady=3, padx=2)

            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", padx=12, pady=8)

            ctk.CTkLabel(
                info,
                text=ip,
                font=ctk.CTkFont(family=FONT_MONO, size=12, weight="bold"),
                text_color="#fca5a5",
            ).pack(side="left", padx=(0, 10))

            detail = f"{attempts} failed attempts" + (f"  •  {time_str}" if time_str else "")
            ctk.CTkLabel(
                info,
                text=detail,
                font=self.f_caption,
                text_color=TEXT_SECONDARY,
            ).pack(side="left")

            ctk.CTkButton(
                row,
                text="Unblock",
                width=78,
                height=26,
                corner_radius=7,
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
                fg_color=ACCENT_GREEN,
                hover_color=ACCENT_GREEN_HOVER,
                text_color="#ffffff",
                command=lambda target_ip=ip: self._unblock_ip(target_ip),
            ).pack(side="right", padx=10, pady=6)

    def _update_header_pill(self, client_count: int = 0) -> None:
        if self.server_running:
            up = _format_uptime(time.time() - self.server_started_at)
            suffix = "client" if client_count == 1 else "clients"
            self.status_pill.configure(fg_color=BADGE_LIVE_BG, border_color="#155e43")
            self.status_dot.configure(text_color=ACCENT_GREEN)
            self.status_pill_label.configure(
                text=f"Sharing  •  {client_count} {suffix}  •  {up}",
                text_color="#a7f3d0",
            )
        else:
            self.status_pill.configure(
                fg_color=BADGE_IDLE_BG, border_color=BORDER_SUBTLE
            )
            self.status_dot.configure(text_color=TEXT_MUTED)
            self.status_pill_label.configure(
                text="Host Offline", text_color=TEXT_SECONDARY
            )

    def _render_connected_clients(self, clients: list[dict]) -> None:
        for child in self.clients_list.winfo_children():
            child.destroy()

        count = len(clients)
        self.clients_count_lbl.configure(
            text=f"{count} connected",
            text_color=ACCENT_GREEN if count else TEXT_MUTED,
        )

        if not clients:
            msg = (
                f"Listening on port {self.port_entry.get().strip() or '8765'} — waiting for incoming connections..."
                if self.server_running
                else "Start sharing to accept remote connections on this computer."
            )
            ctk.CTkLabel(
                self.clients_list,
                text=msg,
                font=self.f_small,
                text_color=TEXT_MUTED,
            ).pack(pady=24)
            return

        for cli in clients:
            row = ctk.CTkFrame(
                self.clients_list,
                fg_color=BG_CARD,
                corner_radius=9,
                border_width=1,
                border_color=BORDER_SUBTLE,
            )
            row.pack(fill="x", pady=3, padx=2)

            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", padx=12, pady=8)

            ctk.CTkLabel(
                info,
                text=cli["name"],
                font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
                text_color=TEXT_PRIMARY,
            ).pack(side="left", padx=(0, 8))

            ctk.CTkLabel(
                info,
                text=cli["address"],
                font=self.f_mono_sm,
                text_color=TEXT_SECONDARY,
            ).pack(side="left")

            ctk.CTkButton(
                row,
                text="Disconnect",
                width=86,
                height=26,
                corner_radius=7,
                font=self.f_caption,
                fg_color=BG_ELEVATED,
                hover_color=ACCENT_RED,
                text_color=TEXT_PRIMARY,
                command=lambda cid=cli["id"]: self._kick_client(cid),
            ).pack(side="right", padx=10, pady=6)

    # ------------------------------------------------------------------
    # Client Actions, Recent History & LAN Discovery
    # ------------------------------------------------------------------
    def _render_recent_chips(self) -> None:
        for child in self.recent_row.winfo_children():
            child.destroy()

        if not self.recent_hosts:
            ctk.CTkLabel(
                self.recent_row,
                text="No recent connections yet.",
                font=self.f_small,
                text_color=TEXT_MUTED,
            ).pack(anchor="w")
            return

        for addr in self.recent_hosts:
            ctk.CTkButton(
                self.recent_row,
                text=addr,
                height=28,
                width=10,
                corner_radius=8,
                font=self.f_mono_sm,
                fg_color=BG_SURFACE,
                hover_color=BG_ELEVATED,
                border_width=1,
                border_color=BORDER_SUBTLE,
                text_color=TEXT_PRIMARY,
                command=lambda a=addr: self._select_address(a),
            ).pack(side="left", padx=(0, 6))

    def _remember_host(self, raw_addr: str) -> None:
        clean = raw_addr.strip()
        if not clean:
            return
        self.recent_hosts = [clean] + [x for x in self.recent_hosts if x != clean]
        self.recent_hosts = self.recent_hosts[:MAX_RECENT]
        _save_recent(self.recent_hosts)
        self._render_recent_chips()

    def _select_address(self, addr: str, protected: bool = False) -> None:
        self.remote_entry.delete(0, "end")
        self.remote_entry.insert(0, addr)
        if protected:
            self.client_pass_entry.focus_set()
        self._set_status(f"Selected {addr}")

    def _on_discovered_devices(self, devices: list[dict]) -> None:
        sig = sorted(
            (d.get("name", ""), d.get("ip", ""), d.get("port", 8765), bool(d.get("protected")))
            for d in devices
        )
        if sig == self._last_discovered_sig:
            return
        self._last_discovered_sig = sig
        try:
            self.root.after(0, lambda devs=list(devices): self._render_discovered_devices(devs))
        except Exception:
            pass

    def _render_discovered_devices(self, devices: list[dict]) -> None:
        for child in self.disc_scroll.winfo_children():
            child.destroy()

        n = len(devices)
        self.disc_badge.configure(text=f"● Scanning LAN  •  {n} found")

        if not devices:
            ctk.CTkLabel(
                self.disc_scroll,
                text="Searching for Desk hosts on your local network...\nHosts running on the same LAN will appear here automatically.",
                font=self.f_small,
                text_color=TEXT_MUTED,
                justify="center",
            ).pack(pady=36)
            return

        for dev in devices:
            addr = f"{dev['ip']}:{dev['port']}"
            protected = bool(dev.get("protected"))
            name = str(dev.get("name") or dev["ip"])

            row = ctk.CTkFrame(
                self.disc_scroll,
                fg_color=BG_CARD,
                corner_radius=10,
                border_width=1,
                border_color=BORDER_SUBTLE,
            )
            row.pack(fill="x", pady=4, padx=2)

            left = ctk.CTkFrame(row, fg_color="transparent")
            left.pack(side="left", padx=12, pady=10, fill="x", expand=True)

            top_line = ctk.CTkFrame(left, fg_color="transparent")
            top_line.pack(anchor="w")

            ctk.CTkLabel(
                top_line,
                text=name,
                font=ctk.CTkFont(family=FONT_FAMILY, size=12, weight="bold"),
                text_color=TEXT_PRIMARY,
            ).pack(side="left", padx=(0, 8))

            sec_color = ACCENT_AMBER if protected else ACCENT_GREEN
            sec_text = "Protected" if protected else "Open"
            ctk.CTkLabel(
                top_line,
                text=f"● {sec_text}",
                font=self.f_caption,
                text_color=sec_color,
            ).pack(side="left")

            ctk.CTkLabel(
                left,
                text=addr,
                font=self.f_mono_sm,
                text_color=TEXT_SECONDARY,
            ).pack(anchor="w")

            btns = ctk.CTkFrame(row, fg_color="transparent")
            btns.pack(side="right", padx=10, pady=8)

            ctk.CTkButton(
                btns,
                text="Select",
                width=64,
                height=30,
                corner_radius=8,
                font=self.f_small,
                fg_color=BG_ELEVATED,
                hover_color=BORDER_STRONG,
                text_color=TEXT_PRIMARY,
                command=lambda a=addr, p=protected: self._select_address(a, p),
            ).pack(side="left", padx=(0, 6))

            ctk.CTkButton(
                btns,
                text="Connect",
                width=78,
                height=30,
                corner_radius=8,
                font=ctk.CTkFont(family=FONT_FAMILY, size=11, weight="bold"),
                fg_color=ACCENT_GREEN,
                hover_color=ACCENT_GREEN_HOVER,
                text_color="#ffffff",
                command=lambda a=addr: self._connect_to(a),
            ).pack(side="left")

    def _connect_to(self, addr: str) -> None:
        self.remote_entry.delete(0, "end")
        self.remote_entry.insert(0, addr)
        self._connect_client()

    def _connect_client(self) -> None:
        raw_target = self.remote_entry.get().strip()
        if not raw_target:
            messagebox.showwarning(
                "Missing Address",
                "Please enter a remote address or select a discovered computer.",
            )
            self.remote_entry.focus_set()
            return

        self._remember_host(raw_target)

        target = raw_target
        if not target.startswith("ws://") and not target.startswith("wss://"):
            target = f"ws://{target}" if ":" in target else f"ws://{target}:8765"

        password = self.client_pass_entry.get().strip()
        self._set_status(f"Connecting to {target}...")

        def launch_gui():
            # Launch the Pygame client in a dedicated process so SDL2/Cocoa runs
            # on its own main thread (required on macOS and avoids Tk/SDL conflicts).
            if getattr(sys, "frozen", False):
                cmd = [sys.executable, "client", target]
            else:
                cmd = [sys.executable, "-m", "desk", "client", target]
            env = os.environ.copy()
            if password:
                env["DESK_PASSWORD"] = password
            else:
                env.pop("DESK_PASSWORD", None)
            try:
                proc = subprocess.Popen(cmd, env=env)
                proc.wait()
                msg = "Remote session ended." if proc.returncode == 0 else f"Remote client exited (code {proc.returncode})."
            except Exception as ex:
                log.warning("Failed to launch remote client: %s", ex)
                msg = f"Failed to start client: {ex}"
            try:
                self.root.after(0, lambda m=msg: self._set_status(m))
            except Exception:
                pass

        threading.Thread(target=launch_gui, daemon=True).start()

    def _on_close(self) -> None:
        if self._poll_job:
            try:
                self.root.after_cancel(self._poll_job)
            except Exception:
                pass
        if hasattr(self, "listener"):
            self.listener.stop()
        if self.server_running:
            self._stop_server()
        self.root.destroy()


def _check_macos_tk() -> None:
    """Warn/fail fast on macOS when Python links against Apple's broken Tk 8.5."""
    if sys.platform != "darwin" or os.environ.get("DESK_IGNORE_TK_CHECK") == "1":
        return
    if tk.TkVersion < 8.6:
        msg = (
            f"\n[Desk] ERROR: Python is using Apple's deprecated Tcl/Tk {tk.TkVersion}.\n"
            "On modern macOS, Tk 8.5 renders completely blank/empty GUI windows.\n"
            "Fix: recreate .venv with a Python build that bundles Tcl/Tk 8.6+ or 9.0:\n"
            "  • Using uv (no sudo needed):\n"
            "      uv python install 3.12 --managed-python\n"
            "      uv venv --managed-python --python 3.12 --clear --seed .venv\n"
            "      uv pip install --python .venv/bin/python -e '.[gui,dev]'\n"
            "  • Or install Python 3.12+ from https://www.python.org/downloads/macos/\n"
            "  • Or via Homebrew: brew install python@3.12 python-tk@3.12\n"
            "(Set DESK_IGNORE_TK_CHECK=1 to bypass this check.)\n"
        )
        print(msg, file=sys.stderr)
        sys.exit(1)


def start_gui() -> None:
    _check_macos_tk()
    print(f"[Desk] Launching Desk GUI on {sys.platform} (Tk {tk.TkVersion})...")
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    root = ctk.CTk()
    DeskLauncherApp(root)
    if sys.platform == "darwin":
        # Ensure window appears in front of Terminal and flushes initial layout on macOS.
        root.update_idletasks()
        root.lift()
        root.attributes("-topmost", True)
        root.after(200, lambda: root.attributes("-topmost", False))
        root.focus_force()
    root.mainloop()


if __name__ == "__main__":
    start_gui()
