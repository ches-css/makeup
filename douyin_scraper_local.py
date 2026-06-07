#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
抖音 UP 主信息抓取脚本（本地运行版）
========================================
使用说明：
1. 确保你已安装依赖：pip install DrissionPage pandas openpyxl matplotlib
2. 确保你的电脑已安装 Chrome 浏览器
3. 建议先手动登录抖音网页版（https://www.douyin.com），让脚本复用登录态
4. 运行脚本：python douyin_scraper_local.py

脚本会自动：
- 启动 Chrome 并访问每位 UP 主主页
- 监听抖音视频列表 API，自动收集视频数据
- 分析内容标签、发布频率、高赞视频特征
- 输出 Excel 报告和可视化图表
"""

import json
import re
import time
import random
import datetime
from pathlib import Path

from DrissionPage import ChromiumPage

# ========== 配置 ==========
UP_USERS = [
    {"name": "姜乘澜", "id": "JCLjiangchenglan"},
    {"name": "骆王宇", "id": "luowangyu123"},
    {"name": "勇仔leo", "id": "lionq6666"},
    {"name": "崔佳楠", "id": "sayi_"},
]

OUTPUT_DIR = Path(__file__).parent / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

# 内容标签关键词映射
TAG_KEYWORDS = {
    "护肤": ["护肤", "面霜", "精华", "水乳", "面膜", "洁面", "卸妆", "防晒", "保湿", "修护", "屏障", "敏感肌", "痘痘", "闭口", "黑头", "毛孔", "抗氧化", "抗老", "抗衰", "美白", "淡斑", "眼霜", "颈霜", "身体乳", "以油养肤", "刷酸", "早C晚A", "A醇", "维C", "烟酰胺", "玻尿酸", "神经酰胺", "角鲨烷"],
    "彩妆": ["彩妆", "口红", "唇釉", "眼影", "眼线", "睫毛", "眉毛", "粉底", "气垫", "遮瑕", "散粉", "定妆", "腮红", "高光", "修容", "眉笔", "睫毛膏", "假睫毛", "美瞳", "隐形眼镜", "化妆", "妆容", "妆前", "隔离", "妆前乳", "定妆喷雾", "双眼皮贴"],
    "测评": ["测评", "评测", "对比", "横测", "竖测", "红黑榜", "踩雷", "避雷", "值不值", "性价比", "大牌平替", "平替", "国货", "贵妇", "平价", "学生党", "真实测评", "无广", "自费", "说真话"],
    "教程": ["教程", "教学", "手法", "步骤", "跟练", "新手", "零基础", "入门", "进阶", "技巧", "干货", "保姆级", "手把手", "一学就会", "公式", "万能", "画法", "怎么画", "怎么涂", "怎么选", "怎么卸", "怎么修", "怎么遮"],
    "日常": ["日常", "vlog", "生活", "分享", "好物", "爱用", "空瓶", "铁皮", "回购", "年度", "季度", "月度", "合集", "盘点", "总结", "开箱", "购物", "囤货", "旅行", "出差", "通勤", "早八", "快速", "懒人", "素颜", "伪素颜"],
}


def classify_tag(title: str) -> str:
    title = title.lower()
    scores = {}
    for tag, keywords in TAG_KEYWORDS.items():
        scores[tag] = sum(1 for kw in keywords if kw in title)
    if not any(scores.values()):
        return "其他"
    return max(scores, key=scores.get)


def parse_douyin_number(text) -> int:
    if text is None:
        return 0
    text = str(text).strip().replace(",", "").replace(" ", "")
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


def scrape_user_drission(page, user_info, max_videos=30):
    """
    使用 DrissionPage 抓取单个 UP 主数据
    策略：监听 aweme/post 接口，自动收集视频数据
    """
    name = user_info["name"]
    uid = user_info["id"]
    url = f"https://www.douyin.com/user/{uid}"

    print(f"\n[+] 正在抓取 {name} ({uid}) ...")
    print(f"    请确保已登录抖音，否则可能无法获取数据。")

    # 启动监听
    page.listen.start("aweme/post")

    # 访问用户主页
    page.get(url)
    time.sleep(5)

    all_videos = []
    video_ids = set()
    stagnant = 0
    last_count = 0

    # 自动滚动并监听数据
    for scroll in range(60):
        # 检查监听数据
        try:
            res = page.listen.wait(timeout=2)
            if res and res.response and res.response.body:
                data = res.response.body
                if isinstance(data, dict) and "aweme_list" in data and data["aweme_list"]:
                    new_count = 0
                    for aweme in data["aweme_list"]:
                        vid = aweme.get("aweme_id")
                        if not vid or vid in video_ids:
                            continue
                        video_ids.add(vid)
                        title = aweme.get("desc", "")
                        stats = aweme.get("statistics", {})
                        like_count = stats.get("digg_count", 0)
                        create_time = aweme.get("create_time", "")
                        all_videos.append({
                            "video_id": str(vid),
                            "title": title,
                            "like_text": str(like_count),
                            "like_count": int(like_count) if like_count else 0,
                            "time_text": str(create_time),
                            "tag": classify_tag(title),
                            "url": f"https://www.douyin.com/video/{vid}",
                        })
                        new_count += 1
                    print(f"    滚动 {scroll+1}: 总数={len(all_videos)}, 新增={new_count}")
        except Exception:
            pass

        if len(all_videos) >= max_videos:
            all_videos = all_videos[:max_videos]
            break

        if len(all_videos) == last_count:
            stagnant += 1
            if stagnant >= 10:
                print("    连续10次无新数据，停止滚动。")
                break
        else:
            stagnant = 0
        last_count = len(all_videos)

        # 滚动页面
        page.run_js("window.scrollBy(0, window.innerHeight * 0.8)")
        time.sleep(random.uniform(1.5, 3.0))

    print(f"  => 共收集 {len(all_videos)} 条视频")
    return {
        "user_name": name,
        "user_id": uid,
        "videos": all_videos,
    }


def analyze_and_report(results):
    import pandas as pd
    import matplotlib.pyplot as plt
    import matplotlib
    # 尝试设置中文字体
    try:
        matplotlib.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "Arial Unicode MS", "DejaVu Sans"]
        matplotlib.rcParams["axes.unicode_minus"] = False
    except Exception:
        pass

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

    print(f"\n[+] Excel 报告已保存: {excel_path}")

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
    print(f"[+] 可视化图表已保存: {chart_path}")

    return df, df_stats


def main():
    print("=" * 60)
    print("抖音 UP 主信息抓取脚本")
    print("=" * 60)
    print("提示：建议先手动登录抖音网页版，脚本会尝试复用登录态。\n")

    page = ChromiumPage()
    results = []

    for user in UP_USERS:
        data = scrape_user_drission(page, user, max_videos=30)
        if data:
            results.append(data)
        time.sleep(random.uniform(3.0, 6.0))

    page.quit()

    if results and any(r["videos"] for r in results):
        analyze_and_report(results)
        print("\n✅ 全部完成！请查看 output 文件夹中的报告。")
    else:
        print("\n❌ 未获取到任何数据。请检查：")
        print("   1. 是否已登录抖音网页版")
        print("   2. 网络连接是否正常")
        print("   3. UP 主 ID 是否正确")


if __name__ == "__main__":
    main()
