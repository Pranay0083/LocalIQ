"""Record the README demo GIF: pick a persona and a locality, watch the agents run, read the report.

    FFMPEG=/path/to/ffmpeg python project/scripts/record_demo.py [locality-slug] [persona-key]

Needs the stack running (docker compose up --build), Playwright with Chromium
(pip install playwright && playwright install chromium) and an ffmpeg binary.
Writes docs/media/demo.gif. The wait while the agents work is sped up in the GIF
and labelled as such; everything else plays at real speed.
"""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
API = os.environ.get("BACKEND_URL", "http://localhost:8001")
BASE = os.environ.get("FRONTEND_URL", "http://localhost:3000")
FFMPEG = os.environ.get("FFMPEG", "ffmpeg")
OUT = ROOT / "docs" / "media" / "demo.gif"
EMAIL, PASSWORD = "pro@localiq.in", "pro12345"
VIEWPORT = {"width": 1280, "height": 800}
WAIT_SECONDS_IN_GIF = 3.0  # however long generation takes, it fills this much of the GIF


def login() -> str:
    req = urllib.request.Request(f"{API}/api/auth/login", method="POST",
                                 data=json.dumps({"email": EMAIL, "password": PASSWORD}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.loads(res.read())["access_token"]


async def record(slug: str, persona: str, video_dir: str) -> tuple[Path, float, float]:
    token = login()
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        ctx = await browser.new_context(viewport=VIEWPORT, record_video_dir=video_dir,
                                        record_video_size=VIEWPORT)
        await ctx.add_init_script(f"localStorage.setItem('lq_token', {json.dumps(token)});"
                                  "localStorage.setItem('lq-theme', 'light');")
        page = await ctx.new_page()
        t0 = time.monotonic()
        await page.goto(f"{BASE}/app", wait_until="networkidle")
        await page.wait_for_selector(f"[data-testid='generate-{slug}']")
        await page.wait_for_timeout(1200)

        await page.select_option("[data-testid='home-persona-select']", persona)
        await page.wait_for_timeout(1000)
        search = page.locator("[data-testid='locality-search']")
        await search.click()
        name = slug.replace("-", " ")
        await search.press_sequentially(name, delay=90)
        await page.wait_for_timeout(900)
        await page.click(f"[data-testid='generate-{slug}']")

        wait_start = time.monotonic() - t0
        await page.wait_for_selector("[data-testid='report-title']", timeout=300_000)
        wait_end = time.monotonic() - t0
        await page.wait_for_timeout(2500)

        # Score ledger, then one module card with its citations open.
        await page.mouse.wheel(0, 520)
        await page.wait_for_timeout(2200)
        card = page.locator("[data-testid^='citations-']").first
        await card.scroll_into_view_if_needed()
        await page.mouse.wheel(0, -180)
        await page.wait_for_timeout(1000)
        await card.click()
        await page.wait_for_timeout(3000)

        video = page.video
        await ctx.close()
        await browser.close()
        return Path(await video.path()), wait_start, wait_end


def to_gif(video: Path, wait_start: float, wait_end: float):
    speed = max(1.0, (wait_end - wait_start) / WAIT_SECONDS_IN_GIF)
    label = (f"drawtext=text='agents working - {speed:.0f}x speed':fontcolor=white:fontsize=22:"
             "box=1:boxcolor=black@0.7:boxborderw=10:x=(w-tw)/2:y=h-60")
    graph = (
        f"[0:v]trim=0:{wait_start},setpts=PTS-STARTPTS[a];"
        f"[0:v]trim={wait_start}:{wait_end},setpts=(PTS-STARTPTS)/{speed}"
        f"{',' + label if speed > 1.2 else ''}[b];"
        f"[0:v]trim={wait_end},setpts=PTS-STARTPTS[c];"
        "[a][b][c]concat=n=3:v=1[v];"
        "[v]fps=10,scale=960:-1:flags=lanczos,split[s0][s1];"
        "[s0]palettegen=max_colors=128:stats_mode=diff[p];"
        "[s1][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle[out]"
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(video),
                        "-filter_complex", graph, "-map", "[out]", str(OUT)], check=True)
    except subprocess.CalledProcessError:
        # Some ffmpeg builds lack drawtext (no freetype); fall back to an unlabelled speed-up.
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(video), "-filter_complex",
                        graph.replace("," + label, ""), "-map", "[out]", str(OUT)], check=True)
    print(f"{OUT} ({OUT.stat().st_size / 1e6:.1f} MB, generation took {wait_end - wait_start:.0f}s, "
          f"shown at {speed:.0f}x)")


def main():
    slug = sys.argv[1] if len(sys.argv) > 1 else "jayanagar"
    persona = sys.argv[2] if len(sys.argv) > 2 else "family_kids"
    with tempfile.TemporaryDirectory() as tmp:
        video, wait_start, wait_end = asyncio.run(record(slug, persona, tmp))
        to_gif(video, wait_start, wait_end)


if __name__ == "__main__":
    main()
