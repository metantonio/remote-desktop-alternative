"""Standalone Windows executable entry point for Desk."""
from __future__ import annotations

import multiprocessing
import sys


def main() -> None:
    multiprocessing.freeze_support()
    # If CLI subcommands are passed (e.g. `Desk.exe server` or `Desk.exe client ...`),
    # delegate to desk.cli; otherwise open the graphical CustomTkinter launcher.
    if len(sys.argv) > 1 and sys.argv[1] in ("server", "client", "gui", "-h", "--help"):
        from desk.cli import main as cli_main
        cli_main()
    else:
        from desk.gui_launcher import start_gui
        start_gui()


if __name__ == "__main__":
    main()
