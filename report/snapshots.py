"""Screenshots key sections of report/report.html into docs/images/ for the README.

    python -m report.snapshots

Uses Playwright's bundled Chromium; set CHROMIUM_PATH to use another Chromium binary.
"""
import asyncio
import os
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "report" / "report.html"
OUT = ROOT / "docs" / "images"

# (file name, CSS selector, index among matches)
SHOTS = [
    ("architecture.png", "svg.arch", 0),
    ("results-summary.png", "#summary", 0),
    ("rbac-enforcement.png", "#arch table", 0),
    ("api-permissions.png", "#api .scroll", 0),
    ("field-visibility-sales.png", "#data .scroll", 1),
    ("field-visibility-cost.png", "#data .scroll", 2),
    ("agent-forbidden.png", "#agent .scn", 1),
    ("agent-pii-masked.png", "#agent .scn", 4),
]


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        exe = os.environ.get("CHROMIUM_PATH")
        browser = await p.chromium.launch(**({"executable_path": exe} if exe else {}))
        page = await browser.new_page(viewport={"width": 1320, "height": 900}, device_scale_factor=1.5)
        await page.goto(REPORT.as_uri())
        await page.add_style_tag(content="nav{display:none!important}")
        for name, selector, idx in SHOTS:
            loc = page.locator(selector)
            if await loc.count() <= idx:
                print(f"skip {name}: {selector}[{idx}] not found")
                continue
            await loc.nth(idx).screenshot(path=str(OUT / name))
            print(f"wrote docs/images/{name}")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
