# -*- coding: utf-8 -*-
"""语音 UI 冒烟：确认麦克风/朗读控件存在，页面无 JS 报错。

需要 playwright（开发依赖）：
    pip install playwright && playwright install chromium
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"


def main() -> None:
    errors = []
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception:
            browser = p.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=2)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.goto(URL, wait_until="networkidle")
        page.wait_for_function("document.querySelector('#statChunks').textContent !== '—'")

        assert page.locator("#micBtn").count() == 1
        assert page.locator("#autoRead").is_checked()
        assert page.locator("#speakBtn").is_hidden()

        page.fill("#q", "幻觉治理的五道闸门是什么？")
        page.click("#askBtn")
        page.wait_for_selector("#result:not(.hidden)", timeout=30000)
        page.wait_for_timeout(600)
        assert page.locator("#speakBtn").is_visible()
        assert "朗读" in page.locator("#speakBtn").inner_text() or "停止" in page.locator("#speakBtn").inner_text()

        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(200)
        page.screenshot(path=str(OUT / "06-voice.png"), full_page=False)

        page.click("#speakBtn")
        page.wait_for_timeout(300)
        page.click("#speakBtn")
        browser.close()
    if errors:
        print("JS errors:", errors)
        raise SystemExit(1)
    print("voice UI ok")


if __name__ == "__main__":
    main()
