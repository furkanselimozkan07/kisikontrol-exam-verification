"""Full system in a real browser: real models, real WebSockets, a fake webcam video.

    uv run pytest tests/e2e -m e2e

Chromium plays tests/e2e/fake_camera.py's video as its webcam. The test registers a
student with an official photo, walks the student through check -> consent ->
verification -> exam, and watches the proctor dashboard receive the violations.
Screenshots are written to test-results/e2e/.
"""

from __future__ import annotations

import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import Browser, Page, expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fake_camera

pytestmark = [pytest.mark.e2e, pytest.mark.models, pytest.mark.assets, pytest.mark.timeout(300)]

ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / "test-results" / "e2e"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def wait_http(url: str, timeout: float = 120) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.5)
    raise TimeoutError(url)


@pytest.fixture(scope="module")
def servers(tmp_path_factory) -> Iterator[dict[str, str]]:
    kk_port, demo_port = free_port(), free_port()
    key = secrets.token_urlsafe(24)
    demo = f"http://localhost:{demo_port}"
    env = {
        **os.environ,
        "KISIKONTROL__SERVER__CONTROL_API_KEY": key,
        "KISIKONTROL__SERVER__PORT": str(kk_port),
        "KISIKONTROL__SERVER__STREAM_ALLOWED_ORIGINS": f'["{demo}"]',
        "KISIKONTROL__WORKERS__COUNT": "2",
        "KISIKONTROL__PRIVACY__ALLOW_PROCTOR_SNAPSHOT": "true",
        "KISIKONTROL__WORKERS__MODEL_DIR": str(ROOT / "models"),
        "ESINAV_KK_BASE": f"http://localhost:{kk_port}",
        "ESINAV_KK_API_KEY": key,
    }
    logs = tmp_path_factory.mktemp("logs")
    kk = subprocess.Popen(
        [sys.executable, "-m", "kisikontrol"],
        env=env,
        cwd=ROOT,
        stdout=(logs / "kk.log").open("wb"),
        stderr=subprocess.STDOUT,
    )
    web = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "--factory",
            "esinav_demo.app:app_from_env",
            "--port",
            str(demo_port),
            "--log-level",
            "warning",
        ],
        env=env,
        cwd=ROOT,
        stdout=(logs / "demo.log").open("wb"),
        stderr=subprocess.STDOUT,
    )
    try:
        wait_http(f"http://127.0.0.1:{kk_port}/health")
        wait_http(f"{demo}/api/health")
        yield {"demo": demo, "logs": str(logs)}
    finally:
        for p in (web, kk):
            p.terminate()
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
        print("\n--- KisiKontrol log tail ---\n", (logs / "kk.log").read_text()[-3000:])


@pytest.fixture(scope="module")
def browser(tmp_path_factory) -> Iterator[Browser]:
    video = fake_camera.write_y4m(tmp_path_factory.mktemp("cam") / "camera.y4m")
    with sync_playwright() as pw:
        b = pw.chromium.launch(
            executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE") or None,
            args=[
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-video-capture={video}",
            ],
        )
        yield b
        b.close()


def shot(page: Page, name: str) -> None:
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(SHOTS / f"{name}.png"), full_page=True)


def test_full_exam_flow(servers, browser, tmp_path):
    demo = servers["demo"]
    ctx = browser.new_context(viewport={"width": 1280, "height": 860}, permissions=["camera"])
    errors: list[str] = []

    # 1) ÖBS: register the student with an official photo
    reg = ctx.new_page()
    reg.on("pageerror", lambda e: errors.append(str(e)))
    reg.goto(f"{demo}/kayit")
    reg.fill("#no", "2026001")
    reg.fill("#name", "Ayşe Demir")
    reg.set_input_files("#file", str(fake_camera.official_photo(tmp_path / "official.jpg")))
    reg.click("button[type=submit]")
    expect(reg.locator("#rows tr")).to_have_count(1)
    shot(reg, "01-registry")

    # 2) proctor opens the dashboard
    proctor = ctx.new_page()
    proctor.on("pageerror", lambda e: errors.append(str(e)))
    proctor.goto(f"{demo}/gozetmen")
    expect(proctor.locator("#live-text")).to_have_text("Canlı")

    # 3) student: login -> system check -> consent -> verification
    student = ctx.new_page()
    student.on("pageerror", lambda e: errors.append(str(e)))
    student.goto(f"{demo}/ogrenci")
    student.fill("#no", "2026001")
    student.click("#login-btn")
    expect(student.locator("#check-next")).to_be_enabled(timeout=15_000)
    shot(student, "02-system-check")
    student.click("#check-next")
    student.check("#consent-box")
    student.click("#consent-next")
    expect(student.locator("#start-exam")).to_be_visible(timeout=30_000)
    expect(student.locator("#hint")).to_contain_text("doğrulandı")
    shot(student, "03-verified")

    tile = proctor.locator(".tile").first
    expect(tile).to_contain_text("Ayşe Demir")
    expect(tile).to_contain_text("Doğrulandı")

    # 4) exam starts; the video loop then shows an empty room and a second person
    student.click("#start-exam")
    expect(student.locator("#exam-form .question")).to_have_count(5)
    expect(tile).to_contain_text("Sınavda", timeout=10_000)
    student.locator("#exam-form .answer").nth(3).click()
    shot(student, "04-exam")

    feed = proctor.locator("#feed")
    expect(feed).to_contain_text("kamerada görünmüyor", timeout=40_000)
    expect(feed).to_contain_text("birden fazla kişi", timeout=40_000)
    shot(proctor, "05-proctor-alerts")

    # 5) proctor opens the student, sends a message, looks at the live view
    tile.click()
    expect(proctor.locator("#drawer")).to_be_visible()
    proctor.fill("#d-msg", "Lütfen yalnız olduğunuzdan emin olun.")
    proctor.click("#d-msg-form button[type=submit]")
    expect(student.locator("#messages")).to_contain_text("yalnız olduğunuzdan")
    proctor.click("#d-live-btn")
    expect(proctor.locator("#d-live")).to_be_visible(timeout=10_000)
    shot(proctor, "06-proctor-detail")
    proctor.click("#d-close")

    # 6) student submits; the report lists the violations
    student.click("#finish")
    student.locator("dialog.confirm button[value=yes]").click()
    expect(student.locator("#done-title")).to_have_text("Sınavınız teslim edildi")
    expect(tile).to_contain_text("Oturum kapandı", timeout=10_000)

    sid = proctor.locator(".tile").first.get_attribute("data-id")
    report = ctx.new_page()
    report.goto(f"{demo}/rapor?id={sid}")
    expect(report.locator("h1")).to_have_text("Ayşe Demir")
    expect(report.locator("main")).to_contain_text("Öğrenci kamerada görünmüyor")
    expect(report.locator("main")).to_contain_text("Kamerada birden fazla kişi var")
    shot(report, "07-report")

    assert errors == [], errors
