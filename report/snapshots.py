"""Screenshots key sections of both reports for the READMEs:
report/report.html → docs/images/ (English, default) and
report/report.zh-TW.html → docs/images/zh-TW/.

    python -m report.snapshots

Uses Playwright's bundled Chromium; set CHROMIUM_PATH to use another Chromium binary.
"""
import asyncio
import os
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
TARGETS = [(ROOT / "report" / "report.html", ROOT / "docs" / "images"),
           (ROOT / "report" / "report.zh-TW.html", ROOT / "docs" / "images" / "zh-TW")]

# (file name, CSS selector, index among matches)
SHOTS = [
    ("motivation.png", "#intro figure", 0),
    ("method.png", "#intro figure", 1),
    ("architecture.png", "#methods figure", 0),
    ("before-after.png", "#results figure", 0),
    ("results-summary.png", "#results table.hyp", 1),   # Table 8 (H1–H4 and P1–P8); index 0 is Table 7 (P only)
    ("rbac-enforcement.png", "#methods table.enf", 0),
    ("api-permissions.png", "#app-b .scroll", 0),
    ("field-visibility-sales.png", "#app-c .scroll", 1),
    ("field-visibility-cost.png", "#app-c .scroll", 2),
    ("agent-forbidden.png", "#app-e .scn", 1),
    ("agent-pii-masked.png", "#app-e .scn", 4),
]


async def main():
    async with async_playwright() as p:
        exe = os.environ.get("CHROMIUM_PATH")
        browser = await p.chromium.launch(**({"executable_path": exe} if exe else {}))
        page = await browser.new_page(viewport={"width": 1320, "height": 900}, device_scale_factor=1.5)
        for report, out in TARGETS:
            out.mkdir(parents=True, exist_ok=True)
            await page.goto(report.as_uri())
            await page.add_style_tag(content="nav{display:none!important}")
            for name, selector, idx in SHOTS:
                loc = page.locator(selector)
                if await loc.count() <= idx:
                    print(f"skip {name}: {selector}[{idx}] not found in {report.name}")
                    continue
                await loc.nth(idx).screenshot(path=str(out / name))
                print(f"wrote {(out / name).relative_to(ROOT)}")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
