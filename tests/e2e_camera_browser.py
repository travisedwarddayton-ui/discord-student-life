"""A real browser, a real getUserMedia, a real socket, into a real room.

The camera lives outside the Activity iframe because the iframe is not granted
camera by Permissions Policy. That claim is only worth anything if the outside
path actually works, so this runs the shipping capture page in Chromium against
the shipping service and counts the faces that arrive in the classroom.

The video device is Chromium's synthetic one, so the test does not depend on
who is holding /dev/video0. Everything downstream of the device is real:
getUserMedia, the canvas encode, the websocket, the pairing, the relay.

    tests/e2e_camera_browser.py
"""
from __future__ import annotations

import asyncio
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uvicorn  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from app import api, classroom, identity, realtime  # noqa: E402

CHROME = str(Path.home() / ".cache/ms-playwright/chromium-1228/chrome-linux64/chrome")
PORT = 8152
ROOM = "browser-test:room"
STUDENT = classroom.Member(id="2001", name="Camera Tester")


async def _fake_resolve(token: str) -> classroom.Member:
    return STUDENT


identity.resolve = _fake_resolve


def serve() -> uvicorn.Server:
    cfg = uvicorn.Config(api.app, host="127.0.0.1", port=PORT, log_level="warning")
    server = uvicorn.Server(cfg)
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            return server
        time.sleep(0.1)
    raise RuntimeError("server did not start")


def main() -> int:
    server = serve()
    room = classroom.Classroom.get(ROOM)
    room.join(STUDENT)
    sub = room.subscribe("observer")          # stands in for another student
    token = realtime.issue_pair(ROOM, STUDENT)
    url = f"http://127.0.0.1:{PORT}/acc/capture/{token}"
    print(f"\nCapture page: {url}\n")

    frames, errors = [], []
    with sync_playwright() as p:
        # Pin to a build that is already in the cache: this venv's playwright
        # wants a newer revision than the box has downloaded, and the test is
        # about our capture path rather than about a chromium version.
        browser = p.chromium.launch(headless=True, executable_path=CHROME, args=[
            "--use-fake-ui-for-media-stream",      # grant, without a click
            "--use-fake-device-for-media-stream",  # synthetic camera
        ])
        page = browser.new_page()
        # A missing favicon is noise from the browser, not a fault in the
        # capture path, and failing on it would only teach us to ignore this
        # test's output.
        page.on("console", lambda m: m.type == "error"
                and "favicon" not in (m.location or {}).get("url", "")
                and errors.append(m.text))
        page.goto(url, wait_until="domcontentloaded")
        page.click("#start")
        page.wait_for_function("document.getElementById('status').className === 'live'",
                               timeout=15000)
        status = page.inner_text("#status")
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            try:
                frames.append(sub.queue.get_nowait())
            except asyncio.QueueEmpty:
                time.sleep(0.05)
        shot = str(Path(__file__).parent / "_camera_page.png")
        page.screenshot(path=shot)
        browser.close()

    server.should_exit = True
    faces = [f for f in frames if f.get("event") == "frame"]
    sizes = [len(f["data"]) for f in faces]

    print(f"  page status      : {status}")
    print(f"  frames relayed   : {len(faces)} in 4s")
    print(f"  frame size       : {min(sizes) if sizes else 0}..{max(sizes) if sizes else 0} bytes")
    print(f"  is a jpeg        : {all(f['data'].startswith('data:image/jpeg') for f in faces)}")
    print(f"  attributed to    : {sorted({f['member_id'] for f in faces})}")
    print(f"  console errors   : {errors or 'none'}")
    print(f"  screenshot       : {shot}")

    good = (
        status.startswith("Live")
        and len(faces) >= 4
        and all(f["data"].startswith("data:image/jpeg") for f in faces)
        and {f["member_id"] for f in faces} == {STUDENT.id}
        and not errors
    )
    print(f"\n{'PASS' if good else 'FAIL'}: camera reaches the classroom from outside the iframe\n")
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
