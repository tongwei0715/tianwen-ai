#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
download_v4.py —— 下载 ouranic 商业版断语的 v4.0 开源数据集
============================================================

v4.0 数据集 = 商业版 Pro「十三宫全维解读」的完整确定性输出：
  674,976 张命盘 × 13 维 = 8,774,688 段解读。

下载源：https://github.com/Renhuai123/ziwei-doushu/releases/tag/v4.0-13d
  - 77 个年份文件 year-YYYY.jsonl.zst（每个约 2MB 压缩 / ~740MB 解压）
  - 全年份总包 ziwei-interp-v4-all.tar（161MB）

用法：
  python3 download_v4.py                    # 只下当前年份（最常用）
  python3 download_v4.py 1990               # 只下某一年
  python3 download_v4.py 1980 1990 2000     # 下多个年份
  python3 download_v4.py --all              # 下全量 77 年（161MB 压缩包）
  python3 download_v4.py 1990 --decompress  # 下载并 zstd 解压成 .jsonl

依赖：curl（下载）、zstd（解压，可选）。
"""

import argparse
import os
import subprocess
import sys

BASE = "https://github.com/Renhuai123/ziwei-doushu/releases/download/v4.0-13d"
YEARS = list(range(1950, 2027))  # 1950-2026


def run(cmd):
    print("+", " ".join(cmd))
    return subprocess.call(cmd)


def download_year(year, decompress, dest):
    url = f"{BASE}/year-{year}.jsonl.zst"
    out = os.path.join(dest, f"year-{year}.jsonl.zst")
    if os.path.exists(out) and os.path.getsize(out) > 0:
        print(f"[skip] {out} 已存在")
    else:
        if run(["curl", "-sL", "-o", out, url]) != 0:
            print(f"[!] 下载失败 {year}")
            return False
    if decompress:
        jsonl = out[:-len('.zst')]
        if not os.path.exists(jsonl):
            run(["zstd", "-d", "--long=27", "-f", out])
    return True


def main():
    ap = argparse.ArgumentParser(description='下载 ziwei v4.0 断语数据集')
    ap.add_argument('years', nargs='*', type=int, help='要下载的年份（默认当前年份）')
    ap.add_argument('--all', action='store_true', help='下载全量总包')
    ap.add_argument('--decompress', action='store_true', help='下载后 zstd 解压')
    ap.add_argument('--dest', default='.', help='保存目录')
    args = ap.parse_args()

    os.makedirs(args.dest, exist_ok=True)

    if args.all:
        url = f"{BASE}/ziwei-interp-v4-all.tar"
        out = os.path.join(args.dest, "ziwei-interp-v4-all.tar")
        if os.path.exists(out) and os.path.getsize(out) > 0:
            print(f"[skip] {out} 已存在")
        else:
            run(["curl", "-sL", "-o", out, url])
        print("\n解压总包（约 56.6GB，解压后为 77 个 year-*.jsonl）：")
        print(f"  tar -xf {out} -C {args.dest}")
        return

    years = args.years or [2026]
    for y in years:
        if y not in YEARS:
            print(f"[!] 跳过无效年份 {y}")
            continue
        download_year(y, args.decompress, args.dest)

    print("\n下一步：")
    print("  python3 ziwei_pro.py 1990 6 15 8 male --dir " + args.dest)


if __name__ == '__main__':
    main()
