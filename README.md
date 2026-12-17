# Desk - Python Remote Desktop (AnyDesk Alternative)

A self-contained remote desktop and screen-sharing system written in Python, modelled on the architecture of AnyDesk (separation between Host/Server controlled side and Client/Controller side) over a high-throughput binary frame protocol on top of WebSockets.

---

## 🚀 Key Features

- **Real-Time Multi-Monitor Screen Streaming**: Accelerated native capture using `mss` (multi-monitor & Windows virtual display support, per-monitor DPI awareness) with automatic fallback to `PIL.ImageGrab`. Streams multiple Windows displays in parallel to multi-monitor clients like Android XR.
- **Native Input Injection**: Absolute virtual-desktop mouse coordinates (`MOUSEEVENTF_VIRTUALDESK`, $0$ to $65535$) and keyboard simulation via Win32 `SendInput` across all monitors, with complete fallback to `pynput` on non-Windows platforms.
- **Local Network Auto-Discovery (Nearby Desks)**: Automatic host detection via lightweight UDP broadcast beacons (no IP typing or network scanning required).
- **Strong Password Protection & IP Lockout**: Supports passwords with letters, numbers, symbols, and Unicode characters, includes a 12-character strong password generator, and **automatically blocks any IP after 10 consecutive failed attempts** (with live **Blocked IPs** view and one-click **Unblock** in the GUI).
- **Modern Graphical Launcher (CustomTkinter)**: Sleek dark AnyDesk-inspired interface with network interface/IP selector, live uptime & active sessions (with per-client disconnect), recent connections history, and interactive Nearby Desks cards.
- **Android XR / XREAL Aura Client (`android-xr/`)**: Native Kotlin + Jetpack Compose for XR spatial client that connects to your Windows PC over Wi-Fi and opens each Windows monitor in an independent, movable, resizable `SpatialPanel`.
- **Remote Display Window (Pygame)**: Interactive, letterboxed/pillarboxed resizable display client with smooth rendering and thread-safe event forwarding.
- **Batch Script Launchers**: Quick one-click execution via `start.bat` / `start.sh` using the local virtual environment.
- **Headless Mode**: Scriptable and automated testing without opening any GUI window.

---

## 📦 Requirements & Installation

- **Python Version**: Python `>=3.9`

### On Windows

In PowerShell:
```powershell
# 1. Create virtual environment:
python -m venv .venv

# 2. Activate virtual environment:
.\.venv\Scripts\Activate.ps1

# 3. Install package with GUI and development dependencies:
pip install --upgrade pip
pip install -e .[gui,dev]
```

### On macOS / Linux

In Terminal (bash / zsh):
```bash
# 1. Create virtual environment:
python3 -m venv .venv

# 2. Activate virtual environment:
source .venv/bin/activate

# 3. Install package (quotes around ".[gui,dev]" are required in zsh):
pip install --upgrade pip
pip install -e ".[gui,dev]"
```

> **macOS note (blank GUI window fix):** Apple's pre-installed `/usr/bin/python3` (Xcode CLT Python 3.9) links against deprecated **Tcl/Tk 8.5.9**, which renders blank/empty Tkinter & CustomTkinter windows on modern macOS (Sonoma, Sequoia, Tahoe). Make sure `.venv` uses a Python build with **Tcl/Tk 8.6+ or 9.0** — for example:
> - **Using `uv` (recommended, no sudo required):**
>   ```bash
>   uv python install 3.12 --managed-python
>   uv venv --managed-python --python 3.12 --clear --seed .venv
>   uv pip install --python .venv/bin/python -e ".[gui,dev]"
>   ```
> - **Or** install Python 3.12+ from [python.org](https://www.python.org/downloads/macos/) or via Homebrew (`brew install python@3.12 python-tk@3.12`).

*(Note: On Python 3.14+, `pygame-ce` is automatically chosen for modern SDL2 support).*

---

## 🖥️ How to Run

### Method 1: Using Script Launchers (Recommended)

- **On Windows:** Double-click or run from command prompt:
  ```cmd
  start.bat
  ```

- **On macOS / Linux:** Make executable and run:
  ```bash
  chmod +x start.sh
  ./start.sh
  ```

This automatically locates your virtual environment (`.venv`) and opens the **Desk Graphical Launcher** in English, where you can select whether you want to **Share This Computer (Host)** or **Control a Remote PC (Client)**.

---

## 🍏 macOS Setup & Required Permissions

If your **Mac is the Host (the machine being controlled and sharing its screen)**, macOS privacy protections require granting two permissions:

1. **Screen Recording Permission** (Allows streaming your desktop):
   - Open **System Settings** (or System Preferences) $\to$ **Privacy & Security** $\to$ **Screen Recording**.
   - Enable the toggle for **Terminal** (or **iTerm2** / Python / your IDE).
   - If prompted, restart Terminal.

2. **Accessibility Permission** (Allows simulating mouse clicks and keystrokes):
   - Open **System Settings** $\to$ **Privacy & Security** $\to$ **Accessibility**.
   - Enable the toggle for **Terminal** (or your terminal application).

*(If your Mac is only connecting as a **Client** to control another PC, no special system permissions are required).*

---

### Method 2: Command Line (CLI)

#### A. Graphical Interface
```powershell
python -m desk
# or
python -m desk gui
```

#### B. Start as Server / Host (Machine to be controlled)
```powershell
# Default settings (Port 8765, 30 FPS, Quality 80%, No password):
python -m desk server

# With Password Protection (recommended for port forwarding / public access):
python -m desk server --password "YourSecretPINOrPass"

# Custom settings:
python -m desk server --port 8765 --password "secret123" --fps 60 --quality 85
```
The console will display your active local IP addresses for easy remote connection within your LAN or VPN (e.g. Tailscale, ZeroTier).

#### C. Start as Client / Controller (Machine controlling the remote PC)
```powershell
# Connect to host without password:
python -m desk client 192.168.1.50:8765

# Connect to a password-protected host:
python -m desk client 192.168.1.50:8765 -p "YourSecretPINOrPass"

# Or with full WebSocket URI:
python -m desk client ws://192.168.1.50:8765 -p "secret123"

# Headless mode (no GUI window):
python -m desk client 192.168.1.50:8765 -p "secret123" --headless
```

---

## 🎮 Controller Session Controls

While connected to a remote desktop:
- **Mouse**: Move, click, drag, right-click, and scroll on the remote machine.
- **Keyboard**: Sends keystrokes and text directly to the remote active window.
- **Exit Session**: Press **Shift + ESC** or close the Pygame window.

---

## 🥽 Android XR / XREAL Aura Client (Dual Spatial Desktops)

The [`android-xr/`](android-xr/) directory contains a native **Android XR** client built with **Kotlin + Jetpack Compose for XR (`Subspace`, `SpatialPanel`, `Orbiter`)** so you can connect your **XREAL Aura** glasses to your Windows PC and place each Windows monitor in its own floating, movable, resizable spatial window.

### 1. Prepare 2 Live Monitors on Windows
Windows does not render inactive `Win + Tab` Virtual Desktops in parallel. To view **two live desktops simultaneously** in XREAL Aura:
- Use 2 physical monitors, **or** install an open-source **Virtual Display Driver (IddCx)** on Windows and set **Settings → System → Display** to **Extend these displays**.
- Run `start.bat` on your PC — **Stream Settings** will confirm `2 displays ready for Multi-Monitor / XR`. Click **Start Sharing This Screen**.

### 2. Build the APK (Optional)
```powershell
cd android-xr
.\gradlew.bat :app:assembleDebug
```
The debug APK is generated at `android-xr\app\build\outputs\apk\debug\app-debug.apk`.

### 3. Install on XREAL Aura
Connect your **XREAL Aura** compute puck via USB (with USB Debugging enabled) and install using the **Android CLI**:
```powershell
android install --apks c:\Repositorios\desk-reverse\android-xr\app\build\outputs\apk\debug\app-debug.apk
```
*(Alternatively, with `adb`: `adb install -r c:\Repositorios\desk-reverse\android-xr\app\build\outputs\apk\debug\app-debug.apk`.)*

### 4. Connect from XREAL Aura
1. Ensure your Windows PC and XREAL Aura compute puck are on the **same Wi-Fi network** (5 GHz / Wi-Fi 6 recommended).
2. Open **Desk XR** on XREAL Aura, tap your PC under **Nearby Windows PCs** (or enter its `IP:8765` and password), and press **Connect & Open Spatial Monitors**.
3. Each Windows monitor opens in its own independent `SpatialPanel`, with a bottom `Orbiter` bar to toggle displays, type text, or disconnect.

See [`android-xr/README.md`](android-xr/README.md) for additional details.

---

## 🔒 Remote Access Outside Your Network with Tailscale (Recommended for Privacy)

By default, **Nearby Desks** auto-discovery works on your local Wi-Fi/LAN, while the screen-sharing protocol runs over WebSockets (`ws://`). To connect securely from **outside your home or office network** (e.g., over 5G, travel Wi-Fi, or remotely from **XREAL Aura** / another PC) **without exposing any ports to the public internet**, use **[Tailscale](https://tailscale.com/)**:

- **End-to-End Encryption (WireGuard)**: All video frames, mouse/keyboard events, and credentials are encrypted end-to-end inside your private Tailscale mesh network.
- **No Port Forwarding Required**: Your PC is never exposed to the public internet, and connections work seamlessly even behind carrier-grade NAT (CGNAT) or restrictive firewalls.
- **Zero Third-Party Relay of Unencrypted Traffic**: Direct peer-to-peer WireGuard tunnels keep latency low and your desktop completely private.

### Setup Steps

1. **Install Tailscale on both devices**:
   - **Host (Windows/macOS/Linux PC)**: Download and sign in to [Tailscale](https://tailscale.com/download).
   - **Client (another PC or Android XR / XREAL Aura)**: Install the Tailscale app and sign in with the **same Tailscale account**.
2. **Start Desk on the Host PC**:
   - Launch `Desk.exe` (or `start.bat`).
   - In **This Desk Address → Network Interface**, select your Tailscale IP (it starts with `100.x.y.z`, e.g. `100.84.12.5`).
   - Under **Security & Access**, click **Generate Password** (or set a strong custom password). Failed attempts from any IP are automatically blocked after **10 consecutive failures**.
   - Click **Start Sharing This Screen**.
3. **Connect from Anywhere**:
   - On your remote PC or **Desk XR (XREAL Aura)**, ensure Tailscale is connected.
   - Enter your Host's Tailscale address (`100.x.y.z:8765`) and password, then click **Connect**.
   - *(Note: Auto-discovery UDP beacons do not cross Tailscale subnets, so enter the `100.x.y.z:8765` address manually — Desk saves it under **Recent Connections** for one-click reuse.)*

> **Privacy Note:** Avoid exposing unencrypted `ws://` directly to the public internet via router port forwarding. Always use Tailscale (or another WireGuard VPN / TLS `wss://` tunnel) for remote connections outside your trusted LAN.

---

## 🧪 Running Unit & Integration Tests

To run the complete test suite:
```powershell
pytest
```

The tests verify:
- Binary protocol frame encoding, decoding, partial frames, stream fragmentation, and multi-monitor frames (`MONITORS`, `FRAME_MON`, `MOVE_MON`).
- Bidirectional client $\leftrightarrow$ server WebSocket communication over loopback.
- Mouse movement (including multi-monitor virtual desktop mapping), button clicks, keyboard presses, and text injection into fake injectors.
- Strong character/Unicode password authentication, automatic IP blocking after 10 consecutive failed attempts, and IP unblocking.
- Video frame and screen dimension negotiation (`SCREEN`, `FRAME`, `MONITORS`, and `FRAME_MON`).
- Command-line parsing and local IP discovery.
