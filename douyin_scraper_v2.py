#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
抖音 UP 主信息抓取脚本 v2
通过浏览器执行 JS 提取页面全局数据
"""

import json
import re
import time
import random
import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

UP_USERS = [
    {"name": "姜乘澜", "id": "JCLjiangchenglan"},
    {"name": "骆王宇", "id": "luowangyu123"},
    {"name": "勇仔leo", "id": "lionq6666"},
    {"name": "崔佳楠", "id": "sayi_"},
]

OUTPUT_DIR = Path("/workspace/output")
OUTPUT_DIR.mkdir(exist_ok=True)

CHROME_PATH = "/usr/bin/google-chrome"

TAG_KEYWORDS = {
    "护肤": ["护肤", "面霜", "精华", "水乳", "面膜", "洁面", "卸妆", "防晒", "保湿", "修护", "屏障", "敏感肌", "痘痘", "闭口", "黑头", "毛孔", "抗氧化", "抗老", "抗衰", "美白", "淡斑", "眼霜", "颈霜", "身体乳", "以油养肤", "刷酸", "早C晚A", "A醇", "维C", "烟酰胺", "玻尿酸", "神经酰胺", "角鲨烷"],
    "彩妆": ["彩妆", "口红", "唇釉", "眼影", "眼线", "睫毛", "眉毛", "粉底", "气垫", "遮瑕", "散粉", "定妆", "腮红", "高光", "修容", "眉笔", "睫毛膏", "假睫毛", "美瞳", "隐形眼镜", "化妆", "妆容", "妆前", "隔离", "妆前乳", "定妆喷雾", "双眼皮贴"],
    "测评": ["测评", "评测", "对比", "横测", "竖测", "红黑榜", "踩雷", "避雷", "值不值", "性价比", "大牌平替", "平替", "国货", "贵妇", "平价", "学生党", "真实测评", "无广", "自费", "说真话"],
    "教程": ["教程", "教学", "手法", "步骤", "跟练", "新手", "零基础", "入门", "进阶", "技巧", "干货", "保姆级", "手把手", "一学就会", "公式", "万能", "画法", "怎么画", "怎么涂", "怎么选", "怎么卸", "怎么修", "怎么遮"],
    "日常": ["日常", "vlog", "生活", "分享", "好物", "爱用", "空瓶", "铁皮", "回购", "年度", "季度", "月度", "合集", "盘点", "总结", "开箱", "购物", "囤货", "旅行", "出差", "通勤", "早八", "快速", "懒人", "素颜", "伪素颜"],
}


def random_delay(min_sec=1.5, max_sec=4.0):
    time.sleep(random.uniform(min_sec, max_sec))


def classify_tag(title: str) -> str:
    title = title.lower()
    scores = {}
    for tag, keywords in TAG_KEYWORDS.items():
        scores[tag] = sum(1 for kw in keywords if kw in title)
    if not any(scores.values()):
        return "其他"
    return max(scores, key=scores.get)


def parse_douyin_number(text: str) -> int:
    text = text.strip().replace(",", "").replace(" ", "")
    if not text:
        return 0
    m = re.match(r"^(\d+\.?\d*)([wW万kK千mM百万亿]*)$", text)
    if not m:
        try:
            return int(float(text))
        except ValueError:
            return 0
    num, unit = m.groups()
    num = float(num)
    unit = unit.lower()
    if unit in ("w", "万"):
        return int(num * 10000)
    elif unit in ("k", "千"):
        return int(num * 1000)
    elif unit in ("m", "百万"):
        return int(num * 1000000)
    elif unit == "亿":
        return int(num * 100000000)
    else:
        return int(num)


def extract_videos_from_state(page):
    """尝试从页面全局变量中提取视频数据"""
    # 抖音通常会把数据放在 window.__INITIAL_STATE__ 或 window._SSR_HYDRATED_DATA 中
    scripts = [
        # 尝试提取 __INITIAL_STATE__
        """
        () => {
            if (window.__INITIAL_STATE__) {
                return {source: '__INITIAL_STATE__', data: window.__INITIAL_STATE__};
            }
            if (window._SSR_HYDRATED_DATA) {
                return {source: '_SSR_HYDRATED_DATA', data: window._SSR_HYDRATED_DATA};
            }
            // 尝试从所有 script 标签中找包含 video 或 aweme 的 JSON
            const scripts = document.querySelectorAll('script');
            for (const s of scripts) {
                const text = s.innerText || s.textContent;
                if (text && text.includes('"aweme_list"') || text.includes('"video"') && text.includes('"desc"')) {
                    return {source: 'script_tag', data: text.substring(0, 5000)};
                }
            }
            return null;
        }
        """,
        # 尝试通过 DOM 提取视频卡片
        r"""
        () => {
            const items = [];
            // 抖音用户主页视频卡片选择器（根据实际 DOM 调整）
            const cards = document.querySelectorAll('a[href*="/video/"]');
            cards.forEach(link => {
                const href = link.href;
                const vidMatch = href.match(/\/video\/(\d+)/);
                const vid = vidMatch ? vidMatch[1] : '';
                // 尝试找父元素中的标题和点赞数
                let parent = link;
                for (let i = 0; i < 5; i++) {
                    parent = parent.parentElement;
                    if (!parent) break;
                }
                let title = '';
                let likeText = '';
                // 从 img alt 或子元素中提取
                const img = link.querySelector('img');
                if (img) title = img.alt || '';
                // 尝试找点赞数
                const stats = link.querySelectorAll('span, div');
                stats.forEach(el => {
                    const text = el.innerText.trim();
                    if (/^\d/.test(text) && (text.includes('赞') || text.includes('w') || text.includes('万'))) {
                        likeText = text;
                    }
                });
                items.push({vid, href, title, likeText, timeText: ''});
            });
            return {source: 'dom_cards', data: items};
        }
        """
    ]

    for script in scripts:
        result = page.evaluate(script)
        if result and result.get("data"):
            return result
    return None


def scrape_user(page, user_info, max_videos=30):
    name = user_info["name"]
    uid = user_info["id"]
    url = f"https://www.douyin.com/user/{uid}"

    print(f"\n[+] Scraping {name} ({uid}) ...")
    try:
        page.goto(url, wait_until="networkidle", timeout=40000)
    except PlaywrightTimeout:
        page.goto(url, wait_until="domcontentloaded", timeout=40000)

    random_delay(5.0, 8.0)

    current_url = page.url
    if "verify" in current_url or "captcha" in current_url:
        print("  CAPTCHA/Verify detected!")
        page.screenshot(path=str(OUTPUT_DIR / f"verify_{uid}.png"))
        return None

    # 等待 JS 渲染
    page.wait_for_timeout(5000)

    # 尝试提取全局数据
    state = extract_videos_from_state(page)
    videos = []

    if state:
        print(f"  Found data source: {state['source']}")
        if state["source"] == "dom_cards":
            for item in state["data"]:
                vid = item.get("vid")
                if not vid:
                    continue
                title = item.get("title", "")
                like_text = item.get("likeText", "")
                like_count = parse_douyin_number(like_text)
                videos.append({
                    "video_id": vid,
                    "title": title,
                    "like_text": like_text,
                    "like_count": like_count,
                    "time_text": item.get("timeText", ""),
                    "tag": classify_tag(title),
                    "url": item.get("href", ""),
                })
        elif state["source"] in ("__INITIAL_STATE__", "_SSR_HYDRATED_DATA"):
            # 尝试从 state 中解析视频列表
            data = state["data"]
            # 递归查找 aweme_list 或 video_list
            def find_videos(obj, depth=0):
                found = []
                if depth > 10:
                    return found
                if isinstance(obj, list):
                    for item in obj:
                        found.extend(find_videos(item, depth+1))
                elif isinstance(obj, dict):
                    if "aweme_list" in obj and isinstance(obj["aweme_list"], list):
                        for aweme in obj["aweme_list"]:
                            if isinstance(aweme, dict):
                                vid = aweme.get("aweme_id", "")
                                title = aweme.get("desc", "")
                                stats = aweme.get("statistics", {})
                                like_count = stats.get("digg_count", 0)
                                create_time = aweme.get("create_time", "")
                                found.append({
                                    "video_id": str(vid),
                                    "title": title,
                                    "like_text": str(like_count),
                                    "like_count": int(like_count) if like_count else 0,
                                    "time_text": str(create_time),
                                    "tag": classify_tag(title),
                                    "url": f"https://www.douyin.com/video/{vid}" if vid else "",
                                })
                    else:
                        for v in obj.values():
                            found.extend(find_videos(v, depth+1))
                return found

            videos = find_videos(data)

    # 如果全局数据没有获取到足够视频，尝试滚动加载
    if len(videos) < max_videos:
        print(f"  Global data found {len(videos)} videos, scrolling for more...")
        seen_ids = {v["video_id"] for v in videos}
        last_count = len(videos)
        stagnant = 0

        for scroll in range(50):
            result = page.evaluate(r"""
                () => {
                    const items = [];
                    const links = document.querySelectorAll('a[href*="/video/"]');
                    links.forEach(link => {
                        const href = link.href;
                        const vidMatch = href.match(/\/video\/(\d+)/);
                        const vid = vidMatch ? vidMatch[1] : '';
                        let title = '';
                        const img = link.querySelector('img');
                        if (img) title = img.alt || '';
                        let likeText = '';
                        const parent = link.closest('div, li, article');
                        if (parent) {
                            const spans = parent.querySelectorAll('span, div, p');
                            spans.forEach(el => {
                                const text = el.innerText.trim();
                                if (/^[\d\.]+[w万k千]*$/.test(text) && text.length < 10) {
                                    likeText = text;
                                }
                            });
                        }
                        items.push({vid, href, title, likeText, timeText: ''});
                    });
                    return items;
                }
            """)

            new_found = 0
            for item in result:
                vid = item.get("vid")
                if not vid or vid in seen_ids:
                    continue
                seen_ids.add(vid)
                title = item.get("title", "")
                like_text = item.get("likeText", "")
                like_count = parse_douyin_number(like_text)
                videos.append({
                    "video_id": vid,
                    "title": title,
                    "like_text": like_text,
                    "like_count": like_count,
                    "time_text": item.get("timeText", ""),
                    "tag": classify_tag(title),
                    "url": item.get("href", ""),
                })
                new_found += 1

            print(f"  Scroll {scroll+1}: total={len(videos)}, new={new_found}")

            if len(videos) >= max_videos:
                videos = videos[:max_videos]
                break

            if len(videos) == last_count:
                stagnant += 1
                if stagnant >= 8:
                    break
            else:
                stagnant = 0
            last_count = len(videos)

            scroll_amount = random.randint(600, 1200)
            page.evaluate(f"window.scrollBy(0, {scroll_amount})")
            random_delay(1.5, 3.0)

    print(f"  => Collected {len(videos)} videos")
    return {
        "user_name": name,
        "user_id": uid,
        "videos": videos,
    }


def analyze_and_report(results):
    import pandas as pd
    import matplotlib.pyplot as plt
    import matplotlib
    matplotlib.rcParams["font.sans-serif"] = ["DejaVu Sans", "SimHei", "Arial Unicode MS"]
    matplotlib.rcParams["axes.unicode_minus"] = False

    rows = []
    for r in results:
        user = r["user_name"]
        for v in r["videos"]:
            rows.append({
                "账号": user,
                "视频标题": v["title"],
                "发布时间": v["time_text"],
                "点赞数": v["like_count"],
                "点赞文本": v["like_text"],
                "内容标签": v["tag"],
                "视频链接": v["url"],
            })

    df = pd.DataFrame(rows)
    excel_path = OUTPUT_DIR / "douyin_up_report.xlsx"
    with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="原始数据", index=False)

        stats = []
        for r in results:
            user = r["user_name"]
            vids = r["videos"]
            n = len(vids)
            if n == 0:
                continue
            freq_per_week = round(n / (180 / 7), 2)
            tag_counts = {}
            for v in vids:
                tag_counts[v["tag"]] = tag_counts.get(v["tag"], 0) + 1
            top_tag = max(tag_counts, key=tag_counts.get) if tag_counts else "未知"
            top_tag_pct = round(tag_counts[top_tag] / n * 100, 1) if n else 0
            high_like = [v for v in vids if v["like_count"] >= 10000]
            high_like_titles = [v["title"] for v in high_like]

            stats.append({
                "账号": user,
                "采集视频数": n,
                "发布频率(条/周)": freq_per_week,
                "内容侧重点": top_tag,
                "侧重点占比(%)": top_tag_pct,
                "高赞视频数(>=1万)": len(high_like),
                "高赞视频标题": "; ".join(high_like_titles[:5]),
            })

        df_stats = pd.DataFrame(stats)
        df_stats.to_excel(writer, sheet_name="账号统计", index=False)

        if not df.empty:
            tag_dist = df.groupby(["账号", "内容标签"]).size().reset_index(name="数量")
            tag_dist.to_excel(writer, sheet_name="标签分布", index=False)
        else:
            pd.DataFrame({"账号": [], "内容标签": [], "数量": []}).to_excel(writer, sheet_name="标签分布", index=False)

    print(f"\n[+] Excel saved: {excel_path}")

    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    fig.suptitle("抖音对标账号分析", fontsize=16)

    ax = axes[0, 0]
    if not df_stats.empty:
        ax.bar(df_stats["账号"], df_stats["发布频率(条/周)"], color="steelblue")
        ax.set_title("发布频率 (条/周)")
        ax.set_ylabel("条/周")
    else:
        ax.set_title("暂无数据")

    ax = axes[0, 1]
    if not df.empty:
        tag_dist = df.groupby(["账号", "内容标签"]).size().reset_index(name="数量")
        pivot = tag_dist.pivot(index="账号", columns="内容标签", values="数量").fillna(0)
        if not pivot.empty:
            pivot.plot(kind="bar", stacked=True, ax=ax, colormap="tab10")
            ax.set_title("内容标签分布")
            ax.set_ylabel("视频数")
            ax.legend(title="标签", bbox_to_anchor=(1.05, 1), loc="upper left")
    else:
        ax.set_title("暂无数据")

    ax = axes[1, 0]
    if not df_stats.empty:
        ax.bar(df_stats["账号"], df_stats["高赞视频数(>=1万)"], color="coral")
        ax.set_title("高赞视频数 (>=1万赞)")
        ax.set_ylabel("数量")
    else:
        ax.set_title("暂无数据")

    ax = axes[1, 1]
    if not df.empty:
        users = df["账号"].unique()
        data_to_plot = [df[df["账号"] == u]["点赞数"].values for u in users]
        ax.boxplot(data_to_plot, labels=users)
        ax.set_title("点赞数分布")
        ax.set_ylabel("点赞数")
    else:
        ax.set_title("暂无数据")

    plt.tight_layout(rect=[0, 0, 1, 0.96])
    chart_path = OUTPUT_DIR / "analysis_charts.png"
    plt.savefig(chart_path, dpi=150)
    print(f"[+] Chart saved: {chart_path}")

    return df, df_stats


def main():
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False,
            executable_path=CHROME_PATH,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--disable-web-security",
                "--disable-features=IsolateOrigins,site-per-process",
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--disable-accelerated-2d-canvas",
                "--disable-gpu",
            ],
        )
        context = browser.new_context(
            viewport={"width": 1366, "height": 768},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
        )
        context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            window.chrome = { runtime: {} };
            Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
            Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh', 'en']});
        """)
        page = context.new_page()

        for user in UP_USERS:
            data = scrape_user(page, user, max_videos=30)
            if data:
                results.append(data)
            random_delay(5.0, 10.0)

        browser.close()

    if results and any(r["videos"] for r in results):
        analyze_and_report(results)
    else:
        print("[-] No data collected.")


if __name__ == "__main__":
    main()
