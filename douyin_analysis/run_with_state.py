#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
一键运行入口（需要已登录的浏览器状态文件）
"""

from fetcher_with_state import crawl_accounts
from analyzer import build_excel_report, build_visualizations

ACCOUNTS = [
    {"name": "姜乘澜", "unique_id": "JCL.jiangchenglan"},
    {"name": "骆王宇", "unique_id": "luowangyu123"},
    {"name": "勇仔leo", "unique_id": "liong6666"},
    {"name": "崔佳楠", "unique_id": "sayi_"},
]

if __name__ == "__main__":
    print("=" * 50)
    print("抖音对标账号分析工具（需登录状态）")
    print("=" * 50)

    # Step 1: 抓取
    print("\n[Step 1/2] 正在抓取视频数据...")
    data = crawl_accounts(ACCOUNTS, state_path="douyin_auth.json", max_videos=30)

    # Step 2: 分析与输出
    print("\n[Step 2/2] 正在生成 Excel 报告与可视化图表...")
    build_excel_report(data, "report.xlsx")
    build_visualizations(data, "charts")

    print("\n全部完成！输出文件：")
    print("  - report.xlsx")
    print("  - charts/01_post_frequency.png")
    print("  - charts/02_tag_distribution.png")
    print("  - charts/03_high_ratio.png")
    print("  - charts/04_like_boxplot.png")
