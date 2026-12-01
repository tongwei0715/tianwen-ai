#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ziwei_pro.py —— 本地紫微斗数「商业完整版」断语引擎
====================================================

原理：
  ouranic.cn 商业版 Pro 的「十三宫全维解读」= 排盘引擎 + 断语库的确定性输出。
  作者把断语库的「规则源码」闭源了，但把断语库的「全部输出」开源成了 v4.0 数据集：
    674,976 张命盘 × 13 维 = 8,774,688 段解读（56.6GB 解压 / 161MB 压缩）。
  断语是确定性生成：公历日期 + 时辰序号 + 性别 就能唯一决定整张命盘及其 13 维解读。
  所以「获取商业完整版」= 把 v4.0 数据集做成本地查表库，输入生辰直接吐出商业版同款解读。

数据集每行一张盘（JSON Lines），字段：
  k : 键  "YYYY-MM-DD-时辰序号-性别"  如 "1990-01-01-0-male"
  y/m/d : 公历出生年月日（只含真实日期）
  h : 时辰序号 0-11（子=0 …… 亥=11）
  g : male / female
  ms: 命宫第一颗主星（命宫无主星为 null）
  t : 各维字数
  c : 13 维解读全文（Markdown），键 overview/personality/love/career/wealth/
      health/family/children/move/friends/home/spirit/parents

用法：
  python3 ziwei_pro.py 1990 6 15 8 male   # 公历年 月 日 钟点 性别 -> 输出解读
  python3 ziwei_pro.py --dir ./data       # 指定 jsonl 数据目录（默认当前目录）
  python3 ziwei_pro.py 1990 6 15 8 male --export report.md

  「钟点」为出生钟点（0-23），内部自动转时辰序号：((hour+1)//2) % 12。
  若你已知真太阳时校正后的时辰序号，可用 --shi 直接指定：--shi 7 表示未时。
"""

import argparse
import json
import os
import sys
from datetime import date

DIMS = ['overview', 'personality', 'love', 'career', 'wealth', 'health',
        'family', 'children', 'move', 'friends', 'home', 'spirit', 'parents']

DIM_CN = {
    'overview': '命格总览', 'personality': '性格特质', 'love': '感情婚姻',
    'career': '事业职业', 'wealth': '财富运势', 'health': '健康状况',
    'family': '兄弟合伙', 'children': '子女缘分', 'move': '迁移外出',
    'friends': '人际贵人', 'home': '田宅不动产', 'spirit': '精神福德',
    'parents': '父母长辈',
}

SHICHEN = ['子', '丑', '寅', '卯', '辰', '巳', '午', '未', '申', '酉', '戌', '亥']


def hour_to_shi(hour: int) -> int:
    """钟点 -> 时辰序号。子时跨 23:00-01:00。"""
    return ((hour + 1) // 2) % 12


def load_index(data_dir: str) -> dict:
    """扫描目录下所有 year-*.jsonl，建立 键 -> (文件, 字节偏移) 索引。

    不做全量载入内存（56.6GB 载不动），用 offset 做 O(1) 定位。
    这里先扫描出哪些年份文件存在，实际查表时再在对应年份文件里二分/顺序定位。
    """
    files = {}
    if not os.path.isdir(data_dir):
        return files
    for fn in sorted(os.listdir(data_dir)):
        if fn.startswith('year-') and fn.endswith('.jsonl'):
            year = fn[len('year-'):-len('.jsonl')]
            files[year] = os.path.join(data_dir, fn)
    return files


def find_record(year_files: dict, k: str):
    """在年份文件里定位键 k。简单实现：顺序扫描（首年文件可加索引优化）。"""
    year = k.split('-')[0]
    path = year_files.get(year)
    if not path:
        return None
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.rstrip('\n')
            if not line:
                continue
            # 快速前缀判断，避免每行都 json.loads
            if line.startswith('{"k":"' + k + '"'):
                return json.loads(line)
    return None


def render(rec: dict, export_path: str | None = None) -> str:
    c = rec.get('c', {})
    ms = rec.get('ms')
    k = rec.get('k')
    y, m, d, h, g = rec.get('y'), rec.get('m'), rec.get('d'), rec.get('h'), rec.get('g')
    gender = '男' if g == 'male' else '女'
    lines = []
    lines.append(f"# 紫微斗数命盘解读")
    lines.append("")
    lines.append(f"- 出生：{y} 年 {m} 月 {d} 日 · {SHICHEN[h]}时 · {gender}命")
    if ms:
        lines.append(f"- 命宫主星：{ms}")
    lines.append("")
    for dim in DIMS:
        txt = c.get(dim, '')
        if txt:
            lines.append(f"## {DIM_CN[dim]}")
            lines.append("")
            lines.append(txt.strip())
            lines.append("")
    out = "\n".join(lines)
    if export_path:
        with open(export_path, 'w', encoding='utf-8') as f:
            f.write(out)
        print(f"[已导出] {export_path}")
    return out


def main():
    ap = argparse.ArgumentParser(description='本地紫微斗数完整版断语引擎')
    ap.add_argument('y', nargs='?', type=int, help='公历出生年')
    ap.add_argument('m', nargs='?', type=int, help='公历出生月')
    ap.add_argument('d', nargs='?', type=int, help='公历出生日')
    ap.add_argument('hour', nargs='?', type=int, help='出生钟点 0-23')
    ap.add_argument('gender', nargs='?', choices=['male', 'female'], help='性别 male/female')
    ap.add_argument('--shi', type=int, help='直接指定时辰序号 0-11（覆盖钟点换算）')
    ap.add_argument('--dir', default='.', help='jsonl 数据目录')
    ap.add_argument('--export', help='导出 markdown 报告路径')
    args = ap.parse_args()

    year_files = load_index(args.dir)
    if not year_files:
        print(f"[!] 数据目录 {args.dir} 下没有 year-*.jsonl 文件。")
        print("    请先下载 v4.0 数据集，见 download_v4.py。")
        sys.exit(1)

    if args.y is None:
        print("可用年份:", sorted(year_files.keys()))
        print("用法: python3 ziwei_pro.py 1990 6 15 8 male [--dir 数据目录] [--export report.md]")
        sys.exit(0)

    y, m, d, hour, g = args.y, args.m, args.d, args.hour, args.gender
    if None in (y, m, d, hour, g):
        print("[!] 需提供完整参数: 年 月 日 钟点 性别")
        sys.exit(1)

    try:
        date(y, m, d)
    except ValueError:
        print(f"[!] 日期无效: {y}-{m}-{d}")
        sys.exit(1)

    shi = args.shi if args.shi is not None else hour_to_shi(hour)
    if not (0 <= shi <= 11):
        print("[!] 时辰序号需在 0-11")
        sys.exit(1)

    k = f"{y:04d}-{m:02d}-{d:02d}-{shi}-{g}"
    rec = find_record(year_files, k)
    if rec is None:
        print(f"[!] 未命中 {k}。可能原因：该年份文件未下载，或日期不在 1950-2026 范围。")
        sys.exit(1)

    print(render(rec, args.export))


if __name__ == '__main__':
    main()
