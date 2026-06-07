#!/usr/bin/env python3
from playwright.sync_api import sync_playwright
import time

CHROME_PATH = "/usr/bin/google-chrome"

with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=False,
        executable_path=CHROME_PATH,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-dev-shm-usage",
            "--disable-gpu",
        ],
    )
    context = browser.new_context(
        viewport={"width": 1366, "height": 768},
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        locale="zh-CN",
    )
    context.add_init_script("""
        Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
        window.chrome = { runtime: {} };
    """)
    page = context.new_page()

    url = "https://www.douyin.com/user/JCLjiangchenglan"
    page.goto(url, wait_until="networkidle", timeout=40000)
    time.sleep(8)

    print("URL:", page.url)
    print("Title:", page.title())

    # 保存截图
    page.screenshot(path="/workspace/debug_full.png", full_page=True)
    print("Screenshot saved")

    # 保存 HTML
    html = page.content()
    with open("/workspace/debug_html.html", "w", encoding="utf-8") as f:
        f.write(html)
    print("HTML saved, length:", len(html))

    # 检查是否有视频链接
    links = page.query_selector_all('a[href*="/video/"]')
    print(f"Video links found: {len(links)}")

    # 检查全局变量
    state = page.evaluate("""() => {
        return {
            has_initial_state: !!window.__INITIAL_STATE__,
            has_ssr: !!window._SSR_HYDRATED_DATA,
            has_render_data: !!window._SSR_RENDER_DATA,
            body_text_length: document.body.innerText.length,
            body_text_preview: document.body.innerText.substring(0, 500),
        };
    }""")
    print("State:", state)

    browser.close()
