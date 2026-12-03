# -*- coding: utf-8 -*-
"""用 Playwright 截取 Demo 页面（本地服务需先启动）。

需要 playwright（开发依赖）：
    pip install playwright && playwright install chromium
"""
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"
URL = os.getenv("DEMO_URL", "http://127.0.0.1:8000")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception:
            # 没装 Playwright 自带 Chromium 时，退回系统 Edge（Windows）
            browser = p.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1440, "height": 1000},
                                device_scale_factor=2)
        page.goto(URL, wait_until="networkidle")
        page.wait_for_function("document.querySelector('#statChunks').textContent !== '—'")
        page.wait_for_timeout(400)
        page.screenshot(path=str(OUT / "01-home.png"), full_page=False)

        page.fill("#q", "幻觉治理的五道闸门是什么？")
        page.click("#askBtn")
        page.wait_for_selector("#result:not(.hidden)", timeout=30000)
        page.wait_for_timeout(500)
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(200)
        page.screenshot(path=str(OUT / "02-answer.png"), full_page=True)

        page.fill("#q", "RAG 和微调怎么选？")
        page.click("#askBtn")
        page.wait_for_timeout(1200)
        page.wait_for_selector("#result:not(.hidden)", timeout=30000)
        page.wait_for_timeout(400)
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(200)
        page.screenshot(path=str(OUT / "03-answer-rag.png"), full_page=True)

        page.fill("#q", "明天上海会下雨吗？")
        page.click("#askBtn")
        page.wait_for_selector("#result:not(.hidden)", timeout=30000)
        page.wait_for_timeout(500)
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(200)
        page.screenshot(path=str(OUT / "05-abstain.png"), full_page=True)

        # 移动端
        mobile = browser.new_page(viewport={"width": 390, "height": 844},
                                  device_scale_factor=2, is_mobile=True)
        mobile.goto(URL, wait_until="networkidle")
        mobile.wait_for_function("document.querySelector('#statChunks').textContent !== '—'")
        mobile.fill("#q", "pgvector 在百万级数据以内够用吗？")
        mobile.click("#askBtn")
        mobile.wait_for_selector("#result:not(.hidden)", timeout=30000)
        mobile.wait_for_timeout(600)
        mobile.evaluate("window.scrollTo(0, 0)")
        mobile.wait_for_timeout(200)
        mobile.screenshot(path=str(OUT / "04-mobile.png"), full_page=False)
        browser.close()
    print("screenshots ->", OUT)


if __name__ == "__main__":
    main()
