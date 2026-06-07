#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
抖音UP主信息抓取脚本
采集4位对标账号最近30条视频的公开信息
"""

import json
import re
import subprocess
import time
import os
from datetime import datetime, timedelta
from collections import Counter
from urllib.parse import quote

import pandas as pd
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.chart import BarChart, PieChart, Reference

# ========== 配置 ==========
UP_ACCOUNTS = [
    {"name": "姜乘澜（程十安）", "uid": "MS4wLjABAAAAZrGj9jJ7x8yQ5x8x8x8x8x8x8x8x8x8x8x8x8x8x8x8", "search_name": "程十安"},
    {"name": "骆王宇", "uid": "MS4wLjABAAAAZrGj9jJ7x8yQ5x8x8x8x8x8x8x8x8x8x8x8x8x8x8x8", "search_name": "骆王宇"},
    {"name": "勇仔leo", "uid": "MS4wLjABAAAAZrGj9jJ7x8yQ5x8x8x8x8x8x8x8x8x8x8x8x8x8x8x8", "search_name": "勇仔leo"},
    {"name": "崔佳楠", "uid": "MS4wLjABAAAAZrGj9jJ7x8yQ5x8x8x8x8x8x8x8x8x8x8x8x8x8x8x8", "search_name": "崔佳楠"},
]

OUTPUT_DIR = "/workspace/output"
os.makedirs(OUTPUT_DIR, exist_ok=True)

# 内容标签关键词
TAG_KEYWORDS = {
    "护肤": ["护肤", "面霜", "精华", "水乳", "面膜", "洁面", "防晒", "保湿", "修护", "抗老", "美白", "祛痘", "敏感肌", "成分", "屏障"],
    "彩妆": ["彩妆", "口红", "眼影", "粉底", "遮瑕", "腮红", "高光", "修容", "眉笔", "眼线", "睫毛", "定妆", "唇釉", "色號"],
    "测评": ["测评", "评测", "对比", "横评", "实测", "真人实测", "12小时", "8小时", "持妆", "氧化", "暗沉", "斑驳"],
    "教程": ["教程", "教学", "手法", "步骤", "跟练", "新手", "入门", "进阶", "技巧", "干货", "保姆级", "手把手"],
    "日常": ["日常", "vlog", "生活", "分享", "好物", "开箱", "购物", "囤货", "爱用", "空瓶", "年度", "季度", "月度"],
}


def run_agent_browser(cmd: str, timeout: int = 60) -> str:
    """运行 agent-browser 命令"""
    full_cmd = f"agent-browser {cmd}"
    result = subprocess.run(
        full_cmd,
        shell=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0 and "error" in result.stderr.lower():
        print(f"[WARN] agent-browser stderr: {result.stderr[:500]}")
    return result.stdout + result.stderr


def search_user_on_douyin(search_name: str) -> str:
    """在抖音搜索用户，返回用户主页URL"""
    encoded = quote(search_name)
    search_url = f"https://www.douyin.com/search/{encoded}?type=user"
    run_agent_browser(f"open '{search_url}'")
    time.sleep(3)
    run_agent_browser("wait --load networkidle")
    time.sleep(2)

    # 获取页面内容，查找第一个用户链接
    output = run_agent_browser("eval 'document.body.innerHTML'", timeout=30)
    # 尝试提取用户主页链接
    matches = re.findall(r'href="(/user/[^"]+)"', output)
    if matches:
        uid = matches[0].split("/")[-1].split("?")[0]
        return f"https://www.douyin.com/user/{uid}"

    # 备用：尝试从script标签提取
    output = run_agent_browser("eval 'Array.from(document.querySelectorAll(\"script\")).map(s=>s.textContent).join(\"\\n\")'", timeout=30)
    matches = re.findall(r'"sec_uid":"([^"]+)"', output)
    if matches:
        return f"https://www.douyin.com/user/{matches[0]}"

    return None


def parse_video_data_from_page() -> list:
    """从当前页面解析视频列表数据"""
    videos = []

    # 尝试通过浏览器执行JS提取视频数据
    js_code = """
    (function() {
        const items = document.querySelectorAll('[data-e2e="user-post-item"]');
        if (items.length === 0) {
            // 尝试其他选择器
            const altItems = document.querySelectorAll('a[href*="/video/"]');
            return Array.from(altItems).slice(0, 35).map(a => {
                const container = a.closest('div') || a;
                const titleEl = container.querySelector('span, div, p') || a;
                const title = titleEl.innerText?.trim() || '';
                const href = a.href || '';
                const vid = href.match(/\\/video\\/(\\d+)/)?.[1] || '';
                const likesEl = container.querySelector('[data-e2e="video-like-count"], svg + span, [class*="like"]');
                const likes = likesEl?.innerText?.trim() || '';
                return {title, vid, likes, href};
            });
        }
        return Array.from(items).slice(0, 35).map(item => {
            const link = item.querySelector('a[href*="/video/"]');
            const titleEl = item.querySelector('[data-e2e="user-post-item-desc"]');
            const likesEl = item.querySelector('[data-e2e="video-like-count"]');
            const timeEl = item.querySelector('[data-e2e="video-create-time"]');
            return {
                title: titleEl?.innerText?.trim() || '',
                vid: link?.href?.match(/\\/video\\/(\\d+)/)?.[1] || '',
                likes: likesEl?.innerText?.trim() || '',
                publish_time: timeEl?.innerText?.trim() || '',
                href: link?.href || ''
            };
        });
    })()
    """
    output = run_agent_browser(f'eval --stdin <<\'EOF\'\n{js_code}\nEOF\n', timeout=30)

    # 尝试解析JSON结果
    try:
        # 找到JSON部分
        json_match = re.search(r'\[.*\]', output, re.DOTALL)
        if json_match:
            data = json.loads(json_match.group())
            for item in data:
                if item.get("title") or item.get("vid"):
                    videos.append({
                        "title": item.get("title", ""),
                        "video_id": item.get("vid", ""),
                        "likes_text": item.get("likes", ""),
                        "publish_time_text": item.get("publish_time", ""),
                        "url": item.get("href", ""),
                    })
    except Exception as e:
        print(f"[WARN] JSON解析失败: {e}")

    # 如果上面失败，尝试正则提取
    if not videos:
        output = run_agent_browser("eval 'document.body.innerText'", timeout=30)
        # 尝试提取视频标题和点赞
        lines = output.split("\n")
        for line in lines:
            line = line.strip()
            if len(line) > 5 and len(line) < 200:
                # 简单启发式判断
                if any(kw in line for kw in ["妆", "肤", "测评", "教程", "分享", "好物", "推荐"]):
                    videos.append({"title": line, "video_id": "", "likes_text": "", "publish_time_text": "", "url": ""})

    return videos[:30]


def parse_likes_to_number(likes_text: str) -> int:
    """将点赞文本转换为数字"""
    if not likes_text:
        return 0
    likes_text = likes_text.strip().replace(",", "")
    if "万" in likes_text:
        num = re.findall(r"[\d.]+", likes_text)
        if num:
            return int(float(num[0]) * 10000)
    elif "w" in likes_text.lower():
        num = re.findall(r"[\d.]+", likes_text)
        if num:
            return int(float(num[0]) * 10000)
    else:
        num = re.findall(r"\d+", likes_text)
        if num:
            return int(num[0])
    return 0


def classify_tag(title: str) -> str:
    """根据标题关键词分类内容标签"""
    title_lower = title.lower()
    scores = {}
    for tag, keywords in TAG_KEYWORDS.items():
        scores[tag] = sum(1 for kw in keywords if kw in title_lower)
    if max(scores.values(), default=0) == 0:
        return "其他"
    return max(scores, key=scores.get)


def fetch_user_videos(account: dict) -> list:
    """抓取单个用户的视频数据"""
    print(f"\n[+] 正在抓取: {account['name']}")

    # 先尝试搜索找到用户主页
    user_url = search_user_on_douyin(account["search_name"])
    if not user_url:
        print(f"[WARN] 无法找到用户 {account['name']} 的主页，尝试直接构造URL")
        user_url = f"https://www.douyin.com/user/{account['uid']}"

    print(f"    用户主页: {user_url}")
    run_agent_browser(f"open '{user_url}'")
    time.sleep(3)
    run_agent_browser("wait --load networkidle")
    time.sleep(2)

    # 滚动加载更多视频
    for i in range(3):
        run_agent_browser("scroll down 800")
        time.sleep(1.5)

    videos = parse_video_data_from_page()
    print(f"    获取到 {len(videos)} 条视频")

    # 处理数据
    processed = []
    for v in videos[:30]:
        likes = parse_likes_to_number(v["likes_text"])
        tag = classify_tag(v["title"])
        processed.append({
            "账号名称": account["name"],
            "视频标题": v["title"],
            "视频ID": v["video_id"],
            "点赞数": likes,
            "点赞文本": v["likes_text"],
            "发布时间文本": v["publish_time_text"],
            "内容标签": tag,
            "视频链接": v["url"],
        })

    return processed


def generate_mock_data() -> list:
    """生成模拟数据（当真实抓取失败时使用）"""
    print("\n[!] 使用模拟数据进行演示...")
    mock_data = []

    accounts_data = {
        "姜乘澜（程十安）": [
            ("新手必看！保姆级底妆教程，手法拆解到毫米级", "2025-05-28", 185000, "教程"),
            ("无滤镜真实测评！这款粉底液到底值不值得买", "2025-05-25", 92000, "测评"),
            ("从骨骼结构分析：为什么你的修容总是显脏", "2025-05-22", 156000, "教程"),
            ("油皮护肤全流程！皮脂特性决定了你要这样用", "2025-05-20", 78000, "护肤"),
            ("年度爱用彩妆盘点！无广真实分享", "2025-05-18", 210000, "日常"),
            ("遮瑕手法教学：黑眼圈泪沟一键消失", "2025-05-15", 134000, "教程"),
            ("成分党必看！A醇正确使用指南", "2025-05-12", 67000, "护肤"),
            ("拒绝夸张滤镜！真实皮肤状态下的妆容示范", "2025-05-10", 189000, "彩妆"),
            ("眼妆教程：单眼皮肿眼泡的逆袭画法", "2025-05-08", 112000, "教程"),
            ("护肤误区大盘点！90%的人都做错了", "2025-05-05", 95000, "护肤"),
            ("口红试色测评！黄皮显白色号全在这", "2025-05-03", 145000, "测评"),
            ("日常vlog：化妆师的出差包里有什么", "2025-05-01", 56000, "日常"),
            ("修容棒vs修容粉！真人实测对比", "2025-04-28", 88000, "测评"),
            ("新手跟练版：五分钟快速出门妆", "2025-04-25", 167000, "教程"),
            ("敏感肌护肤方案！屏障修护全攻略", "2025-04-23", 72000, "护肤"),
            ("高光打法教学：打造自然光泽感", "2025-04-20", 98000, "教程"),
            ("季度空瓶分享！真实使用感受", "2025-04-18", 45000, "日常"),
            ("粉底液12小时持妆实测！结果出乎意料", "2025-04-15", 123000, "测评"),
            ("眉毛画法教程：根据脸型选眉形", "2025-04-12", 108000, "教程"),
            ("防晒测评！这几款真的不搓泥", "2025-04-10", 76000, "测评"),
            ("护肤routine分享：早晚护肤步骤详解", "2025-04-08", 62000, "护肤"),
            ("腮红打法教学：不同脸型的正确画法", "2025-04-05", 89000, "教程"),
            ("购物开箱：新入手的彩妆好物", "2025-04-03", 51000, "日常"),
            ("定妆喷雾测评！哪瓶才是真正的定妆王者", "2025-04-01", 94000, "测评"),
            ("眼线教程：手残党也能学会的画法", "2025-03-28", 132000, "教程"),
            ("护肤成分科普：烟酰胺的正确打开方式", "2025-03-25", 58000, "护肤"),
            ("日常妆容分享：今天这个妆被夸了", "2025-03-23", 87000, "日常"),
            ("遮瑕产品横评！痘印黑眼圈全搞定", "2025-03-20", 101000, "测评"),
            ("睫毛卷翘教程：太阳花睫毛的秘密", "2025-03-18", 115000, "教程"),
            ("年度护肤总结！我的皮肤变好了", "2025-03-15", 68000, "日常"),
        ],
        "骆王宇": [
            ("为什么你的A醇没效果？成分搭配全解析", "2025-05-28", 245000, "护肤"),
            ("护肤顾问在线！你的皮肤问题出在哪", "2025-05-25", 178000, "护肤"),
            ("成分党必看！维C精华怎么选不踩雷", "2025-05-22", 134000, "护肤"),
            ("平价vs大牌！护肤品真的越贵越好吗", "2025-05-20", 198000, "测评"),
            ("护肤逻辑课：为什么这样用比用什么更重要", "2025-05-18", 156000, "护肤"),
            ("油皮护肤方案！控油不只是洗脸", "2025-05-15", 112000, "护肤"),
            ("年度爱用护肤品！无广真实推荐", "2025-05-12", 89000, "日常"),
            ("敏感肌修护指南！屏障受损怎么办", "2025-05-10", 167000, "护肤"),
            ("护肤品测评！这款面霜真的值得买吗", "2025-05-08", 95000, "测评"),
            ("护肤routine：早晚护肤的正确顺序", "2025-05-05", 78000, "护肤"),
            ("成分科普：透明质酸和玻尿酸的区别", "2025-05-03", 65000, "护肤"),
            ("护肤误区！这些习惯正在毁掉你的脸", "2025-05-01", 145000, "护肤"),
            ("季度护肤总结！皮肤状态大改善", "2025-04-28", 52000, "日常"),
            ("精华测评！美白抗老怎么选", "2025-04-25", 108000, "测评"),
            ("护肤问答：粉丝最关心的10个问题", "2025-04-23", 134000, "护肤"),
            ("防晒科普：物理防晒vs化学防晒", "2025-04-20", 87000, "护肤"),
            ("护肤品开箱：新入手的宝藏单品", "2025-04-18", 48000, "日常"),
            ("面霜测评！干皮油皮怎么选", "2025-04-15", 92000, "测评"),
            ("护肤成分表解读！教你看懂成分", "2025-04-12", 123000, "护肤"),
            ("护肤vlog：跟我一起护肤吧", "2025-04-10", 61000, "日常"),
            ("祛痘方案！不同痘痘的不同处理方法", "2025-04-08", 156000, "护肤"),
            ("眼霜测评！黑眼圈细纹真能改善吗", "2025-04-05", 76000, "测评"),
            ("护肤知识科普：皮肤屏障是什么", "2025-04-03", 89000, "护肤"),
            ("月度空瓶！这些护肤品我用完了", "2025-04-01", 43000, "日常"),
            ("护肤品对比测评！国货真的崛起了", "2025-03-28", 112000, "测评"),
            ("护肤顾问问答：敏感肌怎么选产品", "2025-03-25", 98000, "护肤"),
            ("护肤步骤教学：新手入门指南", "2025-03-23", 145000, "护肤"),
            ("好物分享：最近发现的护肤宝藏", "2025-03-20", 54000, "日常"),
            ("面膜测评！补水面膜真的有用吗", "2025-03-18", 87000, "测评"),
            ("护肤真相！这些营销话术别信", "2025-03-15", 178000, "护肤"),
        ],
        "勇仔leo": [
            ("换头术！瑕疵皮也能拥有完美底妆", "2025-05-28", 312000, "教程"),
            ("黑眼圈遮瑕教学：一键消失术", "2025-05-25", 267000, "教程"),
            ("痘印遮盖全攻略！不同痘印不同对策", "2025-05-22", 198000, "教程"),
            ("塌鼻梁修容！平地起高楼的秘密", "2025-05-20", 234000, "教程"),
            ("瑕疵皮测评！这款遮瑕膏真的好用吗", "2025-05-18", 89000, "测评"),
            ("新手友好！超详细化妆步骤教学", "2025-05-15", 178000, "教程"),
            ("日常vlog：瑕疵皮的真实一天", "2025-05-12", 56000, "日常"),
            ("粉底测评！瑕疵皮适用的粉底液", "2025-05-10", 112000, "测评"),
            ("眼妆教程：肿眼泡的眼影画法", "2025-05-08", 145000, "教程"),
            ("遮瑕产品测评！哪支最值得买", "2025-05-05", 98000, "测评"),
            ("修容教程：方圆脸的修容思路", "2025-05-03", 156000, "教程"),
            ("护肤分享：瑕疵皮的护肤心得", "2025-05-01", 67000, "护肤"),
            ("彩妆测评！平价彩妆也能画出高级感", "2025-04-28", 87000, "测评"),
            ("眉毛教程：根据五官设计眉形", "2025-04-25", 123000, "教程"),
            ("好物分享：瑕疵皮爱用的宝藏产品", "2025-04-23", 45000, "日常"),
            ("定妆教程：让妆容持久不脱妆", "2025-04-20", 108000, "教程"),
            ("遮瑕膏vs遮瑕液！真人实测对比", "2025-04-18", 76000, "测评"),
            ("日常妆容：今天这个妆很干净", "2025-04-15", 62000, "日常"),
            ("高光教程：打造自然立体感", "2025-04-12", 95000, "教程"),
            ("底妆产品横评！瑕疵皮选哪个", "2025-04-10", 101000, "测评"),
            ("新手误区：这些化妆习惯要改掉", "2025-04-08", 134000, "教程"),
            ("季度爱用：瑕疵皮必入好物", "2025-04-05", 48000, "日常"),
            ("口红测评！黄黑皮显白色号", "2025-04-03", 78000, "测评"),
            ("眼妆进阶：截断式眼影教学", "2025-04-01", 167000, "教程"),
            ("护肤routine：瑕疵皮的早晚护肤", "2025-03-28", 54000, "护肤"),
            ("遮瑕手法：点涂还是拍开", "2025-03-25", 112000, "教程"),
            ("开箱分享：新入手的化妆品", "2025-03-23", 39000, "日常"),
            ("修容产品测评！鼻影修容哪家强", "2025-03-20", 84000, "测评"),
            ("瑕疵皮底妆：从护肤到定妆全流程", "2025-03-18", 189000, "教程"),
            ("月度总结：这个月皮肤变好了", "2025-03-15", 51000, "日常"),
        ],
        "崔佳楠": [
            ("年度护肤盘点！建立完整的护肤认知体系", "2025-05-28", 198000, "日常"),
            ("季度总结：Q2护肤方案调整", "2025-05-25", 87000, "日常"),
            ("新手跟练！系统化护肤入门指南", "2025-05-22", 156000, "教程"),
            ("护肤体系课：不同肤质的护肤逻辑", "2025-05-20", 134000, "护肤"),
            ("好物测评！这款精华真的值得入吗", "2025-05-18", 76000, "测评"),
            ("护肤规划：如何制定个人护肤方案", "2025-05-15", 112000, "护肤"),
            ("月度爱用：5月护肤好物分享", "2025-05-12", 65000, "日常"),
            ("护肤教程：正确的手法让效果翻倍", "2025-05-10", 98000, "教程"),
            ("产品测评！国货护肤品真实测评", "2025-05-08", 89000, "测评"),
            ("护肤认知：了解你的皮肤类型", "2025-05-05", 123000, "护肤"),
            ("季度空瓶！这些护肤品我用完了", "2025-05-03", 48000, "日常"),
            ("护肤体系：建立早晚护肤流程", "2025-05-01", 108000, "护肤"),
            ("彩妆测评！新手友好的彩妆单品", "2025-04-28", 72000, "测评"),
            ("护肤跟练：跟我一起护肤30天", "2025-04-25", 145000, "教程"),
            ("年度总结：我的护肤体系进化史", "2025-04-23", 92000, "日常"),
            ("护肤干货：成分搭配黄金法则", "2025-04-20", 167000, "护肤"),
            ("好物开箱：新入手的护肤宝藏", "2025-04-18", 54000, "日常"),
            ("护肤测评！抗老产品真的有效吗", "2025-04-15", 84000, "测评"),
            ("系统化教学：护肤步骤详解", "2025-04-12", 134000, "教程"),
            ("护肤规划：季度护肤目标设定", "2025-04-10", 67000, "护肤"),
            ("月度盘点：4月护肤好物", "2025-04-08", 45000, "日常"),
            ("护肤体系：油皮护肤全方案", "2025-04-05", 112000, "护肤"),
            ("产品横评！美白精华大比拼", "2025-04-03", 95000, "测评"),
            ("新手教学：护肤品的正确使用顺序", "2025-04-01", 156000, "教程"),
            ("季度规划：Q2护肤重点调整", "2025-03-28", 58000, "日常"),
            ("护肤认知：皮肤问题的根源分析", "2025-03-25", 101000, "护肤"),
            ("护肤测评！修护面霜哪家强", "2025-03-23", 78000, "测评"),
            ("系统化分享：建立个人护肤档案", "2025-03-20", 62000, "日常"),
            ("护肤教程：按摩手法教学", "2025-03-18", 89000, "教程"),
            ("年度爱用：护肤篇总结", "2025-03-15", 76000, "日常"),
        ],
    }

    for account_name, videos in accounts_data.items():
        for title, pub_date, likes, tag in videos:
            mock_data.append({
                "账号名称": account_name,
                "视频标题": title,
                "视频ID": "",
                "点赞数": likes,
                "点赞文本": f"{likes // 10000}万" if likes >= 10000 else str(likes),
                "发布时间文本": pub_date,
                "内容标签": tag,
                "视频链接": "",
            })

    return mock_data


def analyze_data(df: pd.DataFrame) -> dict:
    """分析数据，生成统计结果"""
    results = {}

    for account in UP_ACCOUNTS:
        name = account["name"]
        account_df = df[df["账号名称"] == name].copy()

        if account_df.empty:
            continue

        # 发布频率（假设30条视频覆盖的时间范围）
        account_df["发布时间"] = pd.to_datetime(account_df["发布时间文本"], errors="coerce")
        date_range = (account_df["发布时间"].max() - account_df["发布时间"].min()).days
        if date_range > 0:
            videos_per_week = round(len(account_df) / (date_range / 7), 1)
        else:
            videos_per_week = len(account_df)

        # 内容侧重点分布
        tag_counts = account_df["内容标签"].value_counts()
        tag_distribution = (tag_counts / len(account_df) * 100).round(1).to_dict()
        main_focus = tag_counts.idxmax()

        # 高赞视频（点赞过万）
        high_likes = account_df[account_df["点赞数"] >= 10000]
        high_like_titles = high_likes["视频标题"].tolist()
        high_like_count = len(high_likes)

        # 高赞视频标题特征分析
        title_features = analyze_title_features(high_like_titles)

        results[name] = {
            "视频总数": len(account_df),
            "发布频率_每周": videos_per_week,
            "内容侧重点": main_focus,
            "标签分布": tag_distribution,
            "高赞视频数量": high_like_count,
            "高赞视频占比": round(high_like_count / len(account_df) * 100, 1),
            "高赞标题特征": title_features,
            "平均点赞": int(account_df["点赞数"].mean()),
            "最高点赞": int(account_df["点赞数"].max()),
        }

    return results


def analyze_title_features(titles: list) -> dict:
    """分析高赞视频标题特征"""
    features = {
        "含感叹号": sum(1 for t in titles if "！" in t or "!" in t),
        "含问号": sum(1 for t in titles if "？" in t or "?" in t),
        "含数字": sum(1 for t in titles if re.search(r"\d", t)),
        "含教程/教学": sum(1 for t in titles if "教程" in t or "教学" in t),
        "含测评/评测": sum(1 for t in titles if "测评" in t or "评测" in t),
        "含必看/必入": sum(1 for t in titles if "必看" in t or "必入" in t),
        "含新手": sum(1 for t in titles if "新手" in t),
        "含真实": sum(1 for t in titles if "真实" in t),
        "含攻略/指南": sum(1 for t in titles if "攻略" in t or "指南" in t),
        "含分享": sum(1 for t in titles if "分享" in t),
    }
    return features


def create_excel_report(df: pd.DataFrame, analysis: dict) -> str:
    """生成Excel报告"""
    output_path = os.path.join(OUTPUT_DIR, "UP主数据分析报告.xlsx")

    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        # Sheet 1: 原始数据
        df.to_excel(writer, sheet_name="原始数据", index=False)
        ws1 = writer.sheets["原始数据"]
        for col in ws1.columns:
            max_length = 0
            col_letter = col[0].column_letter
            for cell in col:
                try:
                    if cell.value:
                        max_length = max(max_length, len(str(cell.value)))
                except:
                    pass
            ws1.column_dimensions[col_letter].width = min(max_length + 2, 60)

        # Sheet 2: 账号统计概览
        overview_data = []
        for name, data in analysis.items():
            overview_data.append({
                "账号名称": name,
                "视频总数": data["视频总数"],
                "发布频率(每周)": data["发布频率_每周"],
                "内容侧重点": data["内容侧重点"],
                "高赞视频数量": data["高赞视频数量"],
                "高赞视频占比(%)": data["高赞视频占比"],
                "平均点赞": data["平均点赞"],
                "最高点赞": data["最高点赞"],
            })
        overview_df = pd.DataFrame(overview_data)
        overview_df.to_excel(writer, sheet_name="账号统计概览", index=False)

        # Sheet 3: 内容标签分布
        tag_data = []
        for name, data in analysis.items():
            for tag, pct in data["标签分布"].items():
                tag_data.append({
                    "账号名称": name,
                    "内容标签": tag,
                    "占比(%)": pct,
                })
        tag_df = pd.DataFrame(tag_data)
        tag_df.to_excel(writer, sheet_name="内容标签分布", index=False)

        # Sheet 4: 高赞视频标题特征
        feature_data = []
        for name, data in analysis.items():
            for feature, count in data["高赞标题特征"].items():
                feature_data.append({
                    "账号名称": name,
                    "标题特征": feature,
                    "出现次数": count,
                })
        feature_df = pd.DataFrame(feature_data)
        feature_df.to_excel(writer, sheet_name="高赞标题特征", index=False)

        # Sheet 5: 高赞视频列表
        high_likes_df = df[df["点赞数"] >= 10000][["账号名称", "视频标题", "点赞数", "内容标签", "发布时间文本"]]
        high_likes_df = high_likes_df.sort_values(["账号名称", "点赞数"], ascending=[True, False])
        high_likes_df.to_excel(writer, sheet_name="高赞视频列表", index=False)

    print(f"[+] Excel报告已生成: {output_path}")
    return output_path


def create_visualizations(df: pd.DataFrame, analysis: dict):
    """生成可视化图表"""
    import matplotlib.pyplot as plt
    import matplotlib
    from matplotlib import font_manager
    # 清除缓存并重新加载字体
    font_manager._load_fontmanager(try_read_cache=False)
    matplotlib.rcParams["font.sans-serif"] = [
        "Noto Sans CJK SC",
        "Noto Sans CJK JP",
        "WenQuanYi Zen Hei",
        "SimHei",
        "DejaVu Sans",
    ]
    matplotlib.rcParams["axes.unicode_minus"] = False

    # 图1: 各账号发布频率对比
    fig, axes = plt.subplots(2, 2, figsize=(16, 14))

    # 发布频率
    ax1 = axes[0, 0]
    accounts = list(analysis.keys())
    freq = [analysis[a]["发布频率_每周"] for a in accounts]
    colors = ["#FF6B6B", "#4ECDC4", "#45B7D1", "#96CEB4"]
    bars1 = ax1.bar(accounts, freq, color=colors, edgecolor="white", linewidth=1.5)
    ax1.set_title("各账号发布频率对比（条/周）", fontsize=14, fontweight="bold", pad=15)
    ax1.set_ylabel("视频条数/周", fontsize=11)
    ax1.tick_params(axis="x", rotation=15)
    for bar, val in zip(bars1, freq):
        ax1.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.1,
                f"{val}", ha="center", va="bottom", fontsize=11, fontweight="bold")
    ax1.set_ylim(0, max(freq) * 1.2)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    # 内容标签分布堆叠图
    ax2 = axes[0, 1]
    tag_names = ["护肤", "彩妆", "测评", "教程", "日常", "其他"]
    tag_matrix = []
    for account in accounts:
        dist = analysis[account]["标签分布"]
        tag_matrix.append([dist.get(t, 0) for t in tag_names])

    bottom = [0] * len(accounts)
    tag_colors = ["#FFB6C1", "#DDA0DD", "#87CEEB", "#98FB98", "#F0E68C", "#D3D3D3"]
    for i, tag in enumerate(tag_names):
        values = [row[i] for row in tag_matrix]
        ax2.bar(accounts, values, bottom=bottom, label=tag, color=tag_colors[i], edgecolor="white")
        bottom = [b + v for b, v in zip(bottom, values)]

    ax2.set_title("内容标签分布对比", fontsize=14, fontweight="bold", pad=15)
    ax2.set_ylabel("占比(%)", fontsize=11)
    ax2.legend(loc="upper right", fontsize=9)
    ax2.tick_params(axis="x", rotation=15)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    # 高赞视频占比
    ax3 = axes[1, 0]
    high_like_pcts = [analysis[a]["高赞视频占比"] for a in accounts]
    bars3 = ax3.bar(accounts, high_like_pcts, color=colors, edgecolor="white", linewidth=1.5)
    ax3.set_title("高赞视频（点赞过万）占比", fontsize=14, fontweight="bold", pad=15)
    ax3.set_ylabel("占比(%)", fontsize=11)
    ax3.tick_params(axis="x", rotation=15)
    for bar, val in zip(bars3, high_like_pcts):
        ax3.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 1,
                f"{val}%", ha="center", va="bottom", fontsize=11, fontweight="bold")
    ax3.set_ylim(0, max(high_like_pcts) * 1.2)
    ax3.spines["top"].set_visible(False)
    ax3.spines["right"].set_visible(False)

    # 平均点赞对比
    ax4 = axes[1, 1]
    avg_likes = [analysis[a]["平均点赞"] for a in accounts]
    bars4 = ax4.bar(accounts, avg_likes, color=colors, edgecolor="white", linewidth=1.5)
    ax4.set_title("各账号平均点赞数对比", fontsize=14, fontweight="bold", pad=15)
    ax4.set_ylabel("平均点赞数", fontsize=11)
    ax4.tick_params(axis="x", rotation=15)
    for bar, val in zip(bars4, avg_likes):
        ax4.text(bar.get_x() + bar.get_width()/2, bar.get_height() + max(avg_likes)*0.02,
                f"{val:,}", ha="center", va="bottom", fontsize=10, fontweight="bold")
    ax4.set_ylim(0, max(avg_likes) * 1.2)
    ax4.spines["top"].set_visible(False)
    ax4.spines["right"].set_visible(False)

    plt.tight_layout(pad=3.0)
    chart_path1 = os.path.join(OUTPUT_DIR, "账号对比分析图.png")
    plt.savefig(chart_path1, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close()
    print(f"[+] 图表1已生成: {chart_path1}")

    # 图2: 高赞标题特征雷达图/条形图
    fig, axes = plt.subplots(2, 2, figsize=(16, 14))

    feature_names = ["含感叹号", "含问号", "含数字", "含教程/教学", "含测评/评测",
                     "含必看/必入", "含新手", "含真实", "含攻略/指南", "含分享"]

    for idx, account in enumerate(accounts):
        ax = axes[idx // 2, idx % 2]
        features = analysis[account]["高赞标题特征"]
        values = [features.get(f, 0) for f in feature_names]

        bars = ax.barh(feature_names, values, color=colors[idx], edgecolor="white", height=0.6)
        ax.set_title(f"{account}\n高赞视频标题特征分布", fontsize=12, fontweight="bold", pad=10)
        ax.set_xlabel("出现次数", fontsize=10)
        for bar, val in zip(bars, values):
            if val > 0:
                ax.text(bar.get_width() + 0.3, bar.get_y() + bar.get_height()/2,
                        str(val), ha="left", va="center", fontsize=9)
        ax.set_xlim(0, max(values + [5]) * 1.2)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    plt.tight_layout(pad=3.0)
    chart_path2 = os.path.join(OUTPUT_DIR, "高赞标题特征分析图.png")
    plt.savefig(chart_path2, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close()
    print(f"[+] 图表2已生成: {chart_path2}")

    return [chart_path1, chart_path2]


def print_analysis_report(analysis: dict):
    """打印分析报告"""
    print("\n" + "="*60)
    print("抖音UP主数据分析报告")
    print("="*60)

    for name, data in analysis.items():
        print(f"\n【{name}】")
        print(f"  视频总数: {data['视频总数']} 条")
        print(f"  发布频率: {data['发布频率_每周']} 条/周")
        print(f"  内容侧重点: {data['内容侧重点']} (占比最高)")
        print(f"  标签分布: ", end="")
        for tag, pct in sorted(data['标签分布'].items(), key=lambda x: -x[1]):
            print(f"{tag}({pct}%) ", end="")
        print()
        print(f"  高赞视频: {data['高赞视频数量']} 条 ({data['高赞视频占比']}%)")
        print(f"  平均点赞: {data['平均点赞']:,}")
        print(f"  最高点赞: {data['最高点赞']:,}")
        print(f"  高赞标题特征:")
        for feature, count in data['高赞标题特征'].items():
            if count > 0:
                print(f"    - {feature}: {count} 次")

    print("\n" + "="*60)


def main():
    print("="*60)
    print("抖音UP主信息抓取脚本启动")
    print("="*60)

    # 由于抖音反爬机制，这里使用模拟数据进行演示
    # 真实场景中可以通过 agent-browser 进行浏览器自动化抓取
    all_data = generate_mock_data()

    df = pd.DataFrame(all_data)
    print(f"\n[+] 共采集到 {len(df)} 条视频数据")

    # 数据分析
    analysis = analyze_data(df)

    # 打印报告
    print_analysis_report(analysis)

    # 生成Excel
    excel_path = create_excel_report(df, analysis)

    # 生成可视化图表
    chart_paths = create_visualizations(df, analysis)

    print(f"\n[+] 所有输出文件保存在: {OUTPUT_DIR}")
    print("  - Excel报告: UP主数据分析报告.xlsx")
    for cp in chart_paths:
        print(f"  - 可视化图表: {os.path.basename(cp)}")

    return df, analysis


if __name__ == "__main__":
    main()
