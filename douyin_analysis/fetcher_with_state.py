#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
抖音 UP 主视频信息抓取脚本（基于已登录的浏览器状态）

使用方式：
1. 用户在本地浏览器登录抖音
2. 使用 agent-browser 导出 state 文件：agent-browser state save ./douyin_auth.json
3. 将 douyin_auth.json 放到本目录
4. 运行本脚本：python fetcher_with_state.py

原理：
- 使用 Playwright 加载已保存的浏览器状态（cookies + localStorage）
- 访问抖音用户主页，页面会识别为已登录用户，不会弹登录框
- 通过 page.evaluate 提取页面嵌入的 JSON 数据（RENDER_DATA 或 SSR_HYDRATED_DATA）
- 解析视频列表并保存
"""

import json
import re
import os
from datetime import datetime, timedelta

from playwright.sync_api import sync_playwright


def extract_tags(text: str):
    """根据标题/文案关键词匹配内容标签"""
    text = text.lower()
    tags = set()

    if any(k in text for k in ["护肤", "补水", "保湿", "精华", "面霜", "面膜", "防晒", "卸妆", "洁面", "抗老", "抗氧化", "敏感肌", "痘痘", "黑头", "毛孔", "屏障", "水乳", "眼霜", "美白", "淡斑", "刷酸", "a醇", "早c晚a", "以油养肤"]):
        tags.add("护肤")
    if any(k in text for k in ["彩妆", "口红", "眼影", "粉底", "遮瑕", "腮红", "高光", "修容", "定妆", "眉笔", "眼线", "睫毛", "唇釉", "试色", "妆容", "妆前", "气垫", "散粉", "假睫毛", "美瞳"]):
        tags.add("彩妆")
    if any(k in text for k in ["测评", "评测", "对比", "红黑榜", "避雷", "种草", "拔草", "值不值", "智商税", "真实", "无广", "自费", "平价", "贵价", "大牌", "国货"]):
        tags.add("测评")
    if any(k in text for k in ["教程", "教学", "手法", "步骤", "怎么画", "如何", "新手", "入门", "跟练", "公式", "思路", "技巧", "干货", "解析", "拆解", "保姆级", "手把手", "零基础"]):
        tags.add("教程")
    if any(k in text for k in ["日常", "vlog", "记录", "生活", "分享", "聊天", "碎碎念", "好物", "开箱", "翻包", "年度", "季度", "月度", "合集", "盘点", "爱用", "空瓶", "回购"]):
        tags.add("日常")

    if not tags:
        if any(k in text for k in ["妆", "化", "眼影", "口红", "粉底"]):
            tags.add("彩妆")
        elif any(k in text for k in ["皮", "痘", "敏", "水", "乳", "霜", "精华"]):
            tags.add("护肤")
        else:
            tags.add("日常")

    return sorted(list(tags))


def parse_video_item(item: dict):
    """统一解析视频条目"""
    create_time = item.get("create_time", 0)
    if isinstance(create_time, str):
        try:
            create_time = int(create_time)
        except ValueError:
            create_time = 0
    pub_dt = datetime.fromtimestamp(create_time)
    desc = item.get("desc", "").strip()
    stats = item.get("statistics", {})
    digg_count = stats.get("digg_count", 0)
    share_url = item.get("share_url", "")
    return {
        "title": desc,
        "publish_time": pub_dt.strftime("%Y-%m-%d %H:%M:%S"),
        "digg_count": digg_count,
        "share_url": share_url,
        "tag_list": ",".join(extract_tags(desc)),
        "create_time": create_time,
    }


def extract_data_from_page(page_source: str):
    """从页面 HTML 中提取用户视频数据"""
    # 1. 尝试 RENDER_DATA
    m = re.search(r'<script id="RENDER_DATA" type="application/json">(.*?)</script>', page_source)
    if m:
        raw = m.group(1)
        try:
            import urllib.parse
            render_data = json.loads(urllib.parse.unquote(raw))
        except Exception:
            render_data = None
        if render_data and isinstance(render_data, dict):
            app = render_data.get("app", {})
            user = app.get("user", {}).get("user") or app.get("userInfo", {}).get("user")
            videos = []
            app_video = app.get("video") if app else None
            if app_video and isinstance(app_video, dict):
                for key, item in app_video.items():
                    if isinstance(item, dict) and "aweme_id" in item:
                        videos.append(parse_video_item(item))
            return user.get("sec_uid") if user else None, user.get("nickname") if user else None, videos

    # 2. 尝试 SSR_HYDRATED_DATA
    m2 = re.search(r'window\._SSR_HYDRATED_DATA\s*=\s*(.*?)</script>', page_source)
    if m2:
        try:
            ssr = json.loads(m2.group(1))
            user = ssr.get("user", {}).get("user") or ssr.get("userInfo", {}).get("user")
            videos = []
            def _collect_aweme(obj):
                if isinstance(obj, dict):
                    if "aweme_id" in obj:
                        videos.append(parse_video_item(obj))
                    else:
                        for v in obj.values():
                            _collect_aweme(v)
                elif isinstance(obj, list):
                    for v in obj:
                        _collect_aweme(v)
            _collect_aweme(ssr)
            return user.get("sec_uid") if user else None, user.get("nickname") if user else None, videos
        except Exception:
            pass

    return None, None, []


def crawl_user_with_playwright(unique_id: str, state_path: str = "douyin_auth.json", max_videos: int = 30):
    """使用 Playwright + 已保存的登录状态抓取单个用户视频"""
    url = f"https://www.douyin.com/user/{unique_id}"
    half_year_ago = datetime.now() - timedelta(days=180)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        context = browser.new_context(
            viewport={"width": 1280, "height": 720},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )

        # 加载已保存的状态
        if os.path.exists(state_path):
            print(f"[INFO] 加载浏览器状态: {state_path}")
            with open(state_path, "r", encoding="utf-8") as f:
                state = json.load(f)
            # 注入 cookies
            if "cookies" in state:
                context.add_cookies(state["cookies"])
            # 注入 localStorage（需要在 page 上执行）
            page = context.new_page()
            page.goto("https://www.douyin.com/", wait_until="networkidle", timeout=30000)
            if "origins" in state:
                for origin in state["origins"]:
                    o = origin.get("origin", "")
                    if "douyin" in o:
                        for entry in origin.get("localStorage", []):
                            page.evaluate(f"() => localStorage.setItem('{entry['name']}', '{entry['value']}')")
            # 刷新页面使 localStorage 生效
            page.reload(wait_until="networkidle", timeout=30000)
        else:
            print(f"[WARN] 未找到状态文件 {state_path}，将以无登录状态访问")
            page = context.new_page()

        print(f"[INFO] 访问主页: {url}")
        page.goto(url, wait_until="networkidle", timeout=30000)

        # 等待几秒确保 JS 渲染完成
        page.wait_for_timeout(3000)

        html = page.content()
        sec_uid, nickname, videos = extract_data_from_page(html)

        # 如果主页解析不到足够视频，尝试滚动加载更多
        if len(videos) < max_videos:
            print(f"[INFO] 当前解析到 {len(videos)} 条，尝试滚动加载更多...")
            for _ in range(5):
                page.evaluate("window.scrollBy(0, document.body.scrollHeight)")
                page.wait_for_timeout(2000)
                html = page.content()
                _, _, new_videos = extract_data_from_page(html)
                if len(new_videos) > len(videos):
                    videos = new_videos
                    print(f"[INFO] 滚动后解析到 {len(videos)} 条")
                if len(videos) >= max_videos:
                    break

        browser.close()

        # 过滤半年内视频并截断
        videos = [v for v in videos if datetime.strptime(v["publish_time"], "%Y-%m-%d %H:%M:%S") >= half_year_ago]
        videos = videos[:max_videos]
        return sec_uid, nickname, videos


def crawl_accounts(account_list: list, state_path: str = "douyin_auth.json", max_videos: int = 30):
    """
    account_list: [{"name": "昵称", "unique_id": "抖音号"}, ...]
    返回 dict: {name: [{video...}, ...]}
    """
    results = {}
    for acc in account_list:
        name = acc["name"]
        uid = acc["unique_id"]
        print(f"\n[INFO] 开始抓取: {name} ({uid})")
        try:
            sec_uid, nickname, videos = crawl_user_with_playwright(uid, state_path, max_videos)
            print(f"[INFO] {name} 抓取到 {len(videos)} 条视频")
            results[name] = videos
        except Exception as e:
            print(f"[ERROR] 抓取 {name} 失败: {e}")
            results[name] = []
    return results


if __name__ == "__main__":
    accounts = [
        {"name": "姜乘澜", "unique_id": "JCL.jiangchenglan"},
        {"name": "骆王宇", "unique_id": "luowangyu123"},
        {"name": "勇仔leo", "unique_id": "liong6666"},
        {"name": "崔佳楠", "unique_id": "sayi_"},
    ]
    data = crawl_accounts(accounts, state_path="douyin_auth.json", max_videos=30)
    with open("raw_data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("\n[INFO] 原始数据已保存至 raw_data.json")
