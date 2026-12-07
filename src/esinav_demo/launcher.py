"""One command to run the whole demo locally.

    uv run kisikontrol-demo

Starts KisiKontrol on :8080 (subprocess, with a fresh random API key) and the demo
e-Sınav on :8000, waits until the models are loaded and opens the browser.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

from kisikontrol.infra.logging import configure_logging
from kisikontrol.vision.registry import missing_models


def wait_until_ready(url: str, timeout: float, proc: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise SystemExit("KisiKontrol stopped during start-up (see the log above).")
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:  # noqa: S310 - localhost
                if json.load(resp).get("ready"):
                    return
        except Exception:  # noqa: S110 - still starting
            pass
        time.sleep(0.5)
    raise SystemExit(f"KisiKontrol did not become ready within {timeout:.0f} s")


def run(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="KisiKontrol + demo e-Sınav")
    parser.add_argument("--kk-port", type=int, default=8080)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--workers", type=int, default=2, help="inference worker processes")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)

    configure_logging("INFO")
    model_dir = os.environ.get("KISIKONTROL__WORKERS__MODEL_DIR", "models")
    missing = missing_models(model_dir)
    if missing:
        print("Model files are missing. Run first:\n\n    uv run python tools/download_models.py\n")
        raise SystemExit(2)

    api_key = secrets.token_urlsafe(32)
    origins = [f"http://localhost:{args.port}", f"http://127.0.0.1:{args.port}"]
    env = {
        **os.environ,
        "KISIKONTROL__SERVER__CONTROL_API_KEY": api_key,
        "KISIKONTROL__SERVER__HOST": "127.0.0.1",
        "KISIKONTROL__SERVER__PORT": str(args.kk_port),
        "KISIKONTROL__SERVER__STREAM_ALLOWED_ORIGINS": json.dumps(origins),
        "KISIKONTROL__WORKERS__COUNT": str(args.workers),
        "KISIKONTROL__PRIVACY__ALLOW_PROCTOR_SNAPSHOT": "true",
    }
    config = Path("config/demo.toml")
    cmd = [sys.executable, "-m", "kisikontrol"]
    if config.is_file():
        cmd += ["--config", str(config)]
    print(f"Starting KisiKontrol on http://localhost:{args.kk_port} ...")
    kk = subprocess.Popen(cmd, env=env)  # noqa: S603 - our own interpreter and module
    try:
        wait_until_ready(f"http://127.0.0.1:{args.kk_port}/health", 120, kk)
        demo_url = f"http://localhost:{args.port}"
        print(
            f"\n  e-Sınav demo:   {demo_url}\n  Öğrenci:        {demo_url}/ogrenci\n"
            f"  Gözetmen:       {demo_url}/gozetmen\n  ÖBS kayıt:      {demo_url}/kayit\n"
        )
        if not args.no_browser:
            webbrowser.open(demo_url)
        from esinav_demo.app import create_demo_app

        app = create_demo_app(f"http://localhost:{args.kk_port}", api_key)
        uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    finally:
        kk.terminate()
        try:
            kk.wait(timeout=10)
        except subprocess.TimeoutExpired:
            kk.kill()


if __name__ == "__main__":
    run()
