"""CLI entrypoint for launching the PoE2 Market Hub Starlette/Uvicorn server."""

from __future__ import annotations

import argparse
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn

HUB_ROOT = Path(__file__).resolve().parent
if str(HUB_ROOT) not in sys.path:
    sys.path.insert(0, str(HUB_ROOT))

from backend.app import app  # noqa: E402


def main(argv: list[str] | None = None) -> None:
    """Parse CLI flags, optionally open browser, and start Uvicorn."""
    parser = argparse.ArgumentParser(description="PoE2 Market Hub Local Server")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument("--no-browser", action="store_true", help="Do not open browser automatically")
    args = parser.parse_args(argv)

    url = f"http://{args.host}:{args.port}"
    print(f"[PoE2 Market Hub] Starting server at {url}")
    print("[PoE2 Market Hub] Press Ctrl+C to stop.")

    if not args.no_browser:
        timer = threading.Timer(1.0, lambda: webbrowser.open(url))
        timer.daemon = True
        timer.start()

    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
