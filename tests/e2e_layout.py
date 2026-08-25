"""Does the stage actually scroll?

This exists because a CSS defect shipped and was invisible to every other kind
of check. A grid item defaults to min-height:auto, so a 1fr row grows to fit
its content rather than constraining it, and the pane silently stops being a
scrolling pane. The server was serving the right file the whole time.

It renders the real page with the real stylesheet, fills the stage the way
renderDoc fills it, and measures. No app logic, because the defect is in the
layout and app logic would only make the failure harder to read.

    tests/e2e_layout.py
"""
import http.server, pathlib, re, threading, time
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path("/mnt/projects/dev/accelerator-rag/app/static")
CHROME = "/home/deathstar/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome"
PORT = 8162

html = ROOT.joinpath("classroom.html").read_text().replace("__V__", "test")
# The real markup, with the boot gate lifted and the stage filled the way
# renderDoc fills it. No app logic, because the bug is in the layout.
pages = "".join(
    f'<section class="pg" data-page="{p}"><span class="pgno">{p}</span>'
    + "".join(f"<p>Page {p} paragraph {i}. " + ("lorem ipsum dolor sit amet " * 12) + "</p>"
              for i in range(6))
    + "</section>" for p in range(1, 13))
html = html.replace('<body class="booting">', "<body>")
html = html.replace('<div id="stage"></div>', f'<div id="stage"><article class="page">{pages}</article></div>')
html = re.sub(r'<script type="module".*?</script>', "", html, flags=re.S)

files = {"/": ("text/html", html.encode()),
         "/acc-static/classroom.css": ("text/css", ROOT.joinpath("classroom.css").read_bytes())}

class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        ct, body = files.get(self.path.split("?")[0], (None, None))
        if body is None: self.send_error(404); return
        self.send_response(200); self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a): pass

threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever,
                 daemon=True).start()
time.sleep(0.3)

ok = bad = 0
def check(label, cond, detail=""):
    global ok, bad
    if cond: ok += 1; print(f"  PASS  {label}")
    else: bad += 1; print(f"  FAIL  {label} {detail}")

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, executable_path=CHROME)
    pg = b.new_page(viewport={"width": 1280, "height": 800})
    pg.goto(f"http://127.0.0.1:{PORT}/", wait_until="load")
    pg.wait_for_timeout(400)

    m = pg.evaluate("""() => {
      const s = document.getElementById('stage');
      return {
        stageScroll: s.scrollHeight, stageClient: s.clientHeight,
        stageOverflowY: getComputedStyle(s).overflowY,
        docScroll: document.documentElement.scrollHeight,
        viewport: window.innerHeight,
        bodyOverflow: getComputedStyle(document.body).overflowY,
      };
    }""")
    print(f"  ...  stage {m['stageClient']}px tall, {m['stageScroll']}px of content")
    check("the stage is a scrolling pane", m["stageScroll"] > m["stageClient"] + 50, m)
    check("and is actually scrollable", m["stageOverflowY"] in ("auto", "scroll"), m["stageOverflowY"])
    check("the page itself does not grow past the viewport",
          m["docScroll"] <= m["viewport"] + 2, f"{m['docScroll']} vs {m['viewport']}")

    moved = pg.evaluate("""() => {
      const s = document.getElementById('stage');
      const before = s.scrollTop;
      s.scrollTop = 600;
      return {before, after: s.scrollTop, docTop: document.documentElement.scrollTop};
    }""")
    check("scrolling the stage moves the stage", moved["after"] > moved["before"], moved)
    check("and does not move the page", moved["docTop"] == 0, moved)

    check("the selection pill is in the page", pg.locator("#selPill").count() == 1)
    check("the page arrows are gone",
          pg.locator("#prev").count() == 0 and pg.locator("#next").count() == 0)
    pg.evaluate("document.getElementById('selPill').hidden = false")
    pg.screenshot(path=str(pathlib.Path(__file__).parent / "_layout.png"))
    b.close()

print(f"\n{ok} passed, {bad} failed\n")
raise SystemExit(1 if bad else 0)
