#!/usr/bin/env bash
# Desk - Remote Desktop Launcher for macOS and Linux

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Detect virtual environment first; on macOS avoid Apple's system Python (Tk 8.5)
# if a modern Python with Tk >= 8.6 is available.
PYTHON_BIN=""
if [ -f "$SCRIPT_DIR/.venv/bin/python" ]; then
    PYTHON_BIN="$SCRIPT_DIR/.venv/bin/python"
elif [ -f "$SCRIPT_DIR/.venv/bin/python3" ]; then
    PYTHON_BIN="$SCRIPT_DIR/.venv/bin/python3"
else
    for candidate in \
        /opt/homebrew/bin/python3 \
        /opt/homebrew/bin/python3.13 \
        /opt/homebrew/bin/python3.12 \
        /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
        "$(command -v python3 2>/dev/null || true)" \
        "$(command -v python 2>/dev/null || true)"; do
        if [ -n "$candidate" ] && [ -x "$candidate" ]; then
            if "$candidate" -c "import tkinter; assert tkinter.TkVersion >= 8.6" >/dev/null 2>&1; then
                PYTHON_BIN="$candidate"
                break
            elif [ -z "$PYTHON_BIN" ]; then
                PYTHON_BIN="$candidate"
            fi
        fi
    done
fi

if [ -z "$PYTHON_BIN" ]; then
    echo "[ERROR] Python 3 was not found!"
    echo "Please install Python 3 or create a virtual environment (.venv)."
    exit 1
fi

# Ensure local repository code is loaded first
export PYTHONPATH="$SCRIPT_DIR:${PYTHONPATH:-}"

echo "Starting Desk Remote Desktop Interface..."
exec "$PYTHON_BIN" -m desk gui "$@"
