#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
数据分析与报告生成模块
- 统计发布频率（每周几条）
- 内容侧重点分布
- 高赞视频（点赞过万）标题特征
- 输出 Excel + 可视化图表
"""

import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime

import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns

# 设置中文字体
plt.rcParams["font.sans-serif"] = ["WenQuanYi Zen Hei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def load_raw_data(path: str = "raw_data.json"):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def parse_publish_time(pt: str):
    return datetime.strptime(pt, "%Y-%m-%d %H:%M:%S")


def calc_post_frequency(videos: list):
    """
    根据视频发布时间计算平均每周发布条数
    """
    if not videos:
        return 0.0
    dts = [parse_publish_time(v["publish_time"]) for v in videos]
    min_dt, max_dt = min(dts), max(dts)
    days = max((max_dt - min_dt).days, 1)
    weeks = days / 7
    return round(len(videos) / weeks, 2)


def calc_tag_distribution(videos: list):
    """
    统计内容标签分布，返回 {tag: count, ...}
    """
    tag_counter = Counter()
    for v in videos:
        tags = v.get("tag_list", "")
        if tags:
            for t in tags.split(","):
                tag_counter[t.strip()] += 1
    return dict(tag_counter)


def extract_highlights(videos: list, threshold: int = 10000):
    """
    提取高赞视频（点赞 >= threshold）
    返回列表
    """
    return [v for v in videos if v.get("digg_count", 0) >= threshold]


def analyze_title_features(high_videos: list):
    """
    分析高赞视频标题特征：
    1. 高频关键词（去除停用词）
    2. 标题长度分布
    3. 是否包含数字 / 问号 / 感叹号
    """
    stopwords = set(["的", "了", "是", "在", "我", "有", "和", "就", "不", "人", "都", "一", "一个", "上", "也", "很", "到", "说", "要", "去", "你", "会", "着", "没有", "看", "好", "自己", "这", "那", "还", "把", "让", "给", "又", "能", "可以", "吗", "吧", "呢", "啊", "哦", "哈", "～", "|", "【", "】", "《", "》", "·", " "])

    words = Counter()
    lengths = []
    has_number = 0
    has_question = 0
    has_exclaim = 0

    for v in high_videos:
        title = v.get("title", "")
        lengths.append(len(title))

        # 分词（简单按非中文/非英文/非数字切割）
        tokens = re.findall(r"[a-zA-Z0-9]+|[\u4e00-\u9fff]", title)
        for t in tokens:
            if len(t) == 1 and t in stopwords:
                continue
            words[t.lower()] += 1

        if re.search(r"\d", title):
            has_number += 1
        if "?" in title or "？" in title:
            has_question += 1
        if "!" in title or "！" in title:
            has_exclaim += 1

    total = len(high_videos) or 1
    features = {
        "top_keywords": words.most_common(15),
        "avg_length": round(sum(lengths) / total, 1) if lengths else 0,
        "has_number_pct": round(has_number / total * 100, 1),
        "has_question_pct": round(has_question / total * 100, 1),
        "has_exclaim_pct": round(has_exclaim / total * 100, 1),
    }
    return features


def build_excel_report(data: dict, out_path: str = "report.xlsx"):
    """
    构建 Excel 报告，包含多个 sheet：
    1. 原始数据
    2. 发布频率统计
    3. 内容标签分布
    4. 高赞视频列表
    5. 高赞标题特征
    """
    writer = pd.ExcelWriter(out_path, engine="openpyxl")

    # Sheet1: 原始数据汇总
    rows = []
    for name, videos in data.items():
        for v in videos:
            rows.append({
                "账号": name,
                "标题": v.get("title", ""),
                "发布时间": v.get("publish_time", ""),
                "点赞数": v.get("digg_count", 0),
                "内容标签": v.get("tag_list", ""),
                "分享链接": v.get("share_url", ""),
            })
    df_raw = pd.DataFrame(rows)
    df_raw.to_excel(writer, sheet_name="原始数据", index=False)

    # Sheet2: 发布频率
    freq_rows = []
    for name, videos in data.items():
        freq = calc_post_frequency(videos)
        freq_rows.append({"账号": name, "视频总数": len(videos), "平均每周发布": freq})
    df_freq = pd.DataFrame(freq_rows)
    df_freq.to_excel(writer, sheet_name="发布频率", index=False)

    # Sheet3: 内容标签分布
    tag_rows = []
    for name, videos in data.items():
        dist = calc_tag_distribution(videos)
        total_tags = sum(dist.values()) or 1
        for tag, cnt in dist.items():
            tag_rows.append({
                "账号": name,
                "标签": tag,
                "数量": cnt,
                "占比": f"{round(cnt/total_tags*100, 1)}%",
            })
    df_tag = pd.DataFrame(tag_rows)
    df_tag.to_excel(writer, sheet_name="内容标签分布", index=False)

    # Sheet4: 高赞视频（点赞过万）
    high_rows = []
    for name, videos in data.items():
        highs = extract_highlights(videos, threshold=10000)
        for v in highs:
            high_rows.append({
                "账号": name,
                "标题": v.get("title", ""),
                "发布时间": v.get("publish_time", ""),
                "点赞数": v.get("digg_count", 0),
                "内容标签": v.get("tag_list", ""),
            })
    df_high = pd.DataFrame(high_rows)
    df_high.to_excel(writer, sheet_name="高赞视频", index=False)

    # Sheet5: 高赞标题特征
    feature_rows = []
    for name, videos in data.items():
        highs = extract_highlights(videos, threshold=10000)
        feats = analyze_title_features(highs)
        feature_rows.append({
            "账号": name,
            "高赞视频数": len(highs),
            "标题平均字数": feats["avg_length"],
            "含数字比例(%)": feats["has_number_pct"],
            "含问号比例(%)": feats["has_question_pct"],
            "含感叹号比例(%)": feats["has_exclaim_pct"],
            "高频关键词": ", ".join([f"{w}({c})" for w, c in feats["top_keywords"][:10]]),
        })
    df_feat = pd.DataFrame(feature_rows)
    df_feat.to_excel(writer, sheet_name="高赞标题特征", index=False)

    writer.close()
    print(f"[INFO] Excel 报告已生成: {out_path}")


def build_visualizations(data: dict, out_dir: str = "charts"):
    """
    生成可视化图表并保存为 PNG
    """
    os.makedirs(out_dir, exist_ok=True)
    sns.set_style("whitegrid")

    # 1. 发布频率柱状图
    names = []
    freqs = []
    for name, videos in data.items():
        names.append(name)
        freqs.append(calc_post_frequency(videos))

    plt.figure(figsize=(8, 5))
    bars = plt.bar(names, freqs, color=sns.color_palette("muted"))
    plt.title("各账号平均每周发布频率")
    plt.ylabel("条/周")
    for bar, val in zip(bars, freqs):
        plt.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.05, str(val), ha="center", va="bottom")
    plt.tight_layout()
    plt.savefig(os.path.join(out_dir, "01_post_frequency.png"), dpi=150)
    plt.close()

    # 2. 内容标签分布堆叠柱状图
    all_tags = set()
    tag_dist = {}
    for name, videos in data.items():
        dist = calc_tag_distribution(videos)
        tag_dist[name] = dist
        all_tags.update(dist.keys())
    all_tags = sorted(all_tags)

    if all_tags:
        df_tag = pd.DataFrame({name: [tag_dist[name].get(t, 0) for t in all_tags] for name in tag_dist}, index=all_tags)
        df_tag.plot(kind="bar", stacked=True, figsize=(10, 6), colormap="Set2")
        plt.title("各账号内容标签分布")
        plt.ylabel("视频数量")
        plt.xticks(rotation=0)
        plt.legend(title="账号")
        plt.tight_layout()
        plt.savefig(os.path.join(out_dir, "02_tag_distribution.png"), dpi=150)
        plt.close()
    else:
        plt.figure(figsize=(8, 5))
        plt.text(0.5, 0.5, "暂无标签数据", ha="center", va="center", fontsize=16)
        plt.axis("off")
        plt.savefig(os.path.join(out_dir, "02_tag_distribution.png"), dpi=150)
        plt.close()

    # 3. 各账号高赞视频占比
    high_ratios = []
    for name, videos in data.items():
        total = len(videos) or 1
        high = len(extract_highlights(videos, threshold=10000))
        high_ratios.append(high / total * 100)

    plt.figure(figsize=(8, 5))
    bars = plt.bar(names, high_ratios, color=sns.color_palette("pastel"))
    plt.title("各账号高赞视频占比（点赞≥1万）")
    plt.ylabel("占比(%)")
    for bar, val in zip(bars, high_ratios):
        plt.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.5, f"{val:.1f}%", ha="center", va="bottom")
    plt.tight_layout()
    plt.savefig(os.path.join(out_dir, "03_high_ratio.png"), dpi=150)
    plt.close()

    # 4. 各账号点赞分布箱线图
    like_data = []
    like_labels = []
    for name, videos in data.items():
        likes = [v.get("digg_count", 0) for v in videos]
        if likes:
            like_data.append(likes)
            like_labels.append(name)

    if like_data:
        plt.figure(figsize=(8, 5))
        plt.boxplot(like_data, labels=like_labels)
        plt.title("各账号点赞数分布")
        plt.ylabel("点赞数")
        plt.tight_layout()
        plt.savefig(os.path.join(out_dir, "04_like_boxplot.png"), dpi=150)
        plt.close()
    else:
        plt.figure(figsize=(8, 5))
        plt.text(0.5, 0.5, "暂无点赞数据", ha="center", va="center", fontsize=16)
        plt.axis("off")
        plt.savefig(os.path.join(out_dir, "04_like_boxplot.png"), dpi=150)
        plt.close()

    print(f"[INFO] 可视化图表已保存至 {out_dir}/")


if __name__ == "__main__":
    data = load_raw_data("raw_data.json")
    build_excel_report(data, "report.xlsx")
    build_visualizations(data, "charts")
