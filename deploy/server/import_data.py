#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
import_data.py —— 把 v4.0 断语数据集灌入 SQLite

作用：把 year-*.jsonl（每行一张盘，字段 k/y/m/d/h/g/ms/c）导入 SQLite，
     k 做主键，13 维解读分列存储。之后 API 按 k 查表即可毫秒级返回，
     不再需要顺序扫描几百 MB 的 jsonl。

用法：
  python3 import_data.py ./data --db ziwei.db              # 导入 data/ 下全部年份
  python3 import_data.py ./data --db ziwei.db --years 1990 2000 2010  # 只导指定年份
  python3 import_data.py ./data --db ziwei.db --years 1990 --drop     # 重建表再导

前置：先下载数据集（见 download_v4.py），解压成 year-*.jsonl 后放进 data/。
"""

import argparse
import glob
import json
import os
import sqlite3
import sys
import time

DIMS = ['overview', 'personality', 'love', 'career', 'wealth', 'health',
        'family', 'children', 'move', 'friends', 'home', 'spirit', 'parents']

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS charts (
    k TEXT PRIMARY KEY,
    y INTEGER, m INTEGER, d INTEGER, shi INTEGER, gender TEXT, ms TEXT,
    overview TEXT, personality TEXT, love TEXT, career TEXT, wealth TEXT, health TEXT,
    family TEXT, children TEXT, move TEXT, friends TEXT, home TEXT, spirit TEXT, parents TEXT
);
"""

INSERT_SQL = "INSERT OR REPLACE INTO charts VALUES (?,?,?,?,?,?,?," + ",".join(["?"] * 13) + ")"


def import_file(conn, jsonl_path, batch=5000):
    """导入单个 jsonl 文件，返回导入行数。"""
    n = 0
    buf = []
    with open(jsonl_path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            d = json.loads(line)
            c = d.get('c') or {}
            row = [
                d['k'], d['y'], d['m'], d['d'], d['h'], d['g'], d.get('ms'),
            ] + [c.get(x, '') for x in DIMS]
            buf.append(row)
            if len(buf) >= batch:
                conn.executemany(INSERT_SQL, buf)
                conn.commit()
                n += len(buf)
                buf = []
        if buf:
            conn.executemany(INSERT_SQL, buf)
            conn.commit()
            n += len(buf)
    return n


def main():
    ap = argparse.ArgumentParser(description='v4.0 断语数据集导入 SQLite')
    ap.add_argument('data_dir', help='含 year-*.jsonl 的目录')
    ap.add_argument('--db', default='ziwei.db', help='SQLite 输出路径')
    ap.add_argument('--years', nargs='*', type=int, help='只导指定年份')
    ap.add_argument('--drop', action='store_true', help='先删旧表重建')
    ap.add_argument('--batch', type=int, default=5000)
    args = ap.parse_args()

    if not os.path.isdir(args.data_dir):
        print(f"[!] 数据目录不存在: {args.data_dir}")
        sys.exit(1)

    files = sorted(glob.glob(os.path.join(args.data_dir, 'year-*.jsonl')))
    if args.years:
        wanted = {f"year-{y}.jsonl" for y in args.years}
        files = [p for p in files if os.path.basename(p) in wanted]
        missing = [y for y in args.years if f"year-{y}.jsonl" not in {os.path.basename(p) for p in glob.glob(os.path.join(args.data_dir, 'year-*.jsonl'))}]
        if missing:
            print(f"[!] 缺少年份文件: {missing}")
            sys.exit(1)

    if not files:
        print("[!] 未找到 year-*.jsonl 文件，请先下载数据集并解压。")
        sys.exit(1)

    conn = sqlite3.connect(args.db)
    if args.drop:
        conn.execute("DROP TABLE IF EXISTS charts")
    conn.execute(CREATE_TABLE)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")

    total = 0
    t0 = time.time()
    for path in files:
        n = import_file(conn, path, args.batch)
        total += n
        print(f"  {os.path.basename(path):20s} -> {n:,} 行  ({time.time()-t0:.1f}s 累计)")

    conn.close()
    size_mb = os.path.getsize(args.db) / 1024 / 1024
    print(f"\n完成：共导入 {total:,} 张命盘，SQLite 文件 {size_mb:.0f} MB -> {args.db}")


if __name__ == '__main__':
    main()
