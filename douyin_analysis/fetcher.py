#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
抖音 UP 主视频信息抓取脚本
采用 iesdouyin.com 开放接口 + 主页兜底解析
"""

import requests
import json
import time
import re
from datetime import datetime, timedelta
from urllib.parse import urlencode


HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Referer": "https://www.douyin.com/",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9",
}


def get_sec_uid_by_unique_id(unique_id: str):
    """
    通过抖音号获取 sec_uid
    策略：先访问主页 HTML，提取 RENDER_DATA 或 SSR_HYDRATED_DATA
    """
    url = f"https://www.douyin.com/user/{unique_id}"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=20, allow_redirects=True)
        html = resp.text
    except Exception as e:
        print(f"[ERROR] 请求主页失败 {unique_id}: {e}")
        return None, unique_id

    # 1. RENDER_DATA
    m = re.search(r'<script id="RENDER_DATA" type="application/json">(.*?)</script>', html)
    if m:
        raw = m.group(1)
        try:
            render_data = json.loads(requests.utils.unquote(raw))
        except Exception:
            render_data = None
        if render_data and isinstance(render_data, dict):
            app = render_data.get("app", {})
            user = app.get("user", {}).get("user") or app.get("userInfo", {}).get("user")
            if user:
                return user.get("sec_uid"), user.get("nickname", unique_id)

    # 2. SSR_HYDRATED_DATA
    m2 = re.search(r'window\._SSR_HYDRATED_DATA\s*=\s*(.*?)</script>', html)
    if m2:
        try:
            ssr = json.loads(m2.group(1))
            user = ssr.get("user", {}).get("user") or ssr.get("userInfo", {}).get("user")
            if user:
                return user.get("sec_uid"), user.get("nickname", unique_id)
        except Exception:
            pass

    # 3. 备用：从页面中直接正则匹配 sec_uid
    sec_uids = re.findall(r'"sec_uid"\s*:\s*"([a-zA-Z0-9_-]+)"', html)
    if sec_uids:
        return sec_uids[0], unique_id

    print(f"[WARN] 未能从主页解析出 sec_uid {unique_id}")
    return None, unique_id


def fetch_user_videos_ies(sec_uid: str, max_count: int = 30):
    """
    使用 iesdouyin.com 接口获取视频列表（对未登录相对友好）
    """
    videos = []
    cursor = 0
    half_year_ago = datetime.now() - timedelta(days=180)

    while len(videos) < max_count:
        params = {
            "sec_uid": sec_uid,
            "count": 21,
            "max_cursor": cursor,
            "aid": 1128,
            "_signature": "",
        }
        url = "https://www.iesdouyin.com/web/api/v2/aweme/post/?" + urlencode(params)
        try:
            resp = requests.get(url, headers=HEADERS, timeout=20)
            data = resp.json()
        except Exception as e:
            print(f"[ERROR] iesdouyin 接口请求失败: {e}")
            break

        aweme_list = data.get("aweme_list", [])
        if not aweme_list:
            break

        for item in aweme_list:
            create_time = item.get("create_time", 0)
            if isinstance(create_time, str):
                try:
                    create_time = int(create_time)
                except ValueError:
                    create_time = 0
            pub_dt = datetime.fromtimestamp(create_time)
            if pub_dt < half_year_ago:
                continue

            desc = item.get("desc", "").strip()
            stats = item.get("statistics", {})
            digg_count = stats.get("digg_count", 0)
            share_url = item.get("share_url", "")

            videos.append({
                "title": desc,
                "publish_time": pub_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "digg_count": digg_count,
                "share_url": share_url,
                "tag_list": ",".join(extract_tags(desc)),
                "create_time": create_time,
            })

            if len(videos) >= max_count:
                break

        if not data.get("has_more", False):
            break
        cursor = data.get("max_cursor", cursor)
        time.sleep(0.5)

    return videos


def extract_tags(text: str):
    """
    根据标题/文案关键词匹配内容标签
    标签体系：护肤 / 彩妆 / 测评 / 教程 / 日常
    """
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


def crawl_accounts(account_list: list, max_videos: int = 30):
    """
    account_list: [{"name": "昵称", "unique_id": "抖音号"}, ...]
    返回 dict: {name: [{video...}, ...]}
    """
    results = {}
    for acc in account_list:
        name = acc["name"]
        uid = acc["unique_id"]
        print(f"\n[INFO] 开始抓取: {name} ({uid})")
        sec_uid, nickname = get_sec_uid_by_unique_id(uid)
        if not sec_uid:
            print(f"[WARN] 未获取到 sec_uid，跳过 {name}")
            continue
        videos = fetch_user_videos_ies(sec_uid, max_videos)
        print(f"[INFO] {name} 抓取到 {len(videos)} 条视频")
        results[name] = videos
        time.sleep(1)
    return results


if __name__ == "__main__":
    accounts = [
        {"name": "姜乘澜", "unique_id": "JCL.jiangchenglan"},
        {"name": "骆王宇", "unique_id": "luowangyu123"},
        {"name": "勇仔leo", "unique_id": "liong6666"},
        {"name": "崔佳楠", "unique_id": "sayi_"},
    ]
    data = crawl_accounts(accounts, max_videos=30)
    with open("raw_data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("\n[INFO] 原始数据已保存至 raw_data.json")
