#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
app.py —— 紫微斗数「完整版」后端 API

端点：
  GET  /api/health                      健康检查（含数据库是否就绪）
  GET  /api/chart?y=&m=&d=&hour=&g=     按生辰查 13 维断语（hour 为钟点，自动转时辰）
  GET  /api/chart?y=&m=&d=&shi=&g=      直接用时辰序号 0-11
  POST /api/interpret                   对命盘做 AI 深度解读/问答（可选，需配 AI Key）

环境变量：
  DB_PATH      SQLite 路径（默认 ./ziwei.db）
  AI_API_KEY   外部 LLM Key（OpenAI 兼容，如 DeepSeek；不配则 /api/interpret 提示未配置）
  AI_BASE_URL  LLM 接口基址（默认 https://api.deepseek.com/v1）
  AI_MODEL     模型名（默认 deepseek-chat）

启动：
  pip install -r requirements.txt
  uvicorn app:app --host 0.0.0.0 --port 8000
"""

import json
import os
import sqlite3
import urllib.request
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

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

DB_PATH = os.environ.get('DB_PATH', './ziwei.db')
AI_API_KEY = os.environ.get('AI_API_KEY', '')
AI_BASE_URL = os.environ.get('AI_BASE_URL', 'https://api.deepseek.com/v1').rstrip('/')
AI_MODEL = os.environ.get('AI_MODEL', 'deepseek-chat')

app = FastAPI(title='ziwei-pro', version='1.0.0')
app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'],
    allow_methods=['*'],
    allow_headers=['*'],
)


def hour_to_shi(hour: int) -> int:
    """钟点 -> 时辰序号。子时跨 23:00-01:00。"""
    return ((hour + 1) // 2) % 12


def make_key(y: int, m: int, d: int, shi: int, g: str) -> str:
    return f"{y:04d}-{m:02d}-{d:02d}-{shi}-{g}"


def query_chart(k: str):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT * FROM charts WHERE k = ?", (k,)).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    rec = dict(row)
    c = {dim: rec.get(dim, '') for dim in DIMS}
    return {
        'k': rec['k'],
        'y': rec['y'], 'm': rec['m'], 'd': rec['d'],
        'shi': rec['shi'], 'shichen': SHICHEN[rec['shi']],
        'gender': rec['gender'],
        'mingStar': rec.get('ms'),
        'dims': c,
    }


def llm_completion(messages, max_tokens=2048):
    """OpenAI 兼容 chat completions（非流式）。"""
    body = json.dumps({'model': AI_MODEL, 'messages': messages,
                       'max_tokens': max_tokens, 'stream': False}).encode()
    req = urllib.request.Request(
        f"{AI_BASE_URL}/chat/completions",
        data=body,
        headers={
            'Content-Type': 'application/json',
            'Authorization': f"Bearer {AI_API_KEY}",
        },
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode())
    return data['choices'][0]['message']['content']


@app.get('/api/health')
def health():
    return {
        'ok': True,
        'db': os.path.exists(DB_PATH),
        'ai_configured': bool(AI_API_KEY),
    }


@app.get('/api/chart')
def chart(
    y: int = Query(..., description='公历年'),
    m: int = Query(..., ge=1, le=12),
    d: int = Query(..., ge=1, le=31),
    hour: Optional[int] = Query(None, ge=0, le=23, description='出生钟点'),
    shi: Optional[int] = Query(None, ge=0, le=11, description='时辰序号 0-11'),
    g: str = Query('male', pattern='^(male|female)$'),
):
    if hour is not None:
        shi = hour_to_shi(hour)
    if shi is None:
        raise HTTPException(400, '需提供 hour（钟点）或 shi（时辰序号）之一')
    try:
        import datetime
        datetime.date(y, m, d)
    except ValueError:
        raise HTTPException(400, f'日期无效: {y}-{m}-{d}')

    k = make_key(y, m, d, shi, g)
    rec = query_chart(k)
    if rec is None:
        raise HTTPException(404, f'未命中 {k}：年份未导入或日期不在 1950-2026 范围')
    return rec


class InterpretReq(BaseModel):
    y: int
    m: int
    d: int
    hour: Optional[int] = None
    shi: Optional[int] = None
    g: str = 'male'
    question: str = ''


@app.post('/api/interpret')
def interpret(req: InterpretReq):
    if not AI_API_KEY:
        raise HTTPException(400, '后端未配置 AI_API_KEY，AI 解读不可用')

    shi = req.shi if req.shi is not None else (hour_to_shi(req.hour) if req.hour is not None else None)
    if shi is None:
        raise HTTPException(400, '需提供 hour 或 shi')
    k = make_key(req.y, req.m, req.d, shi, req.g)
    rec = query_chart(k)
    if rec is None:
        raise HTTPException(404, f'未命中 {k}')

    # 拼上下文：命盘信息 + 13 维断语
    ctx_parts = [f"命宫主星：{rec['mingStar'] or '无主星'}"]
    for dim in DIMS:
        txt = rec['dims'].get(dim, '')
        if txt:
            ctx_parts.append(f"【{DIM_CN[dim]}】\n{txt.strip()}")
    context = "\n\n".join(ctx_parts)

    sys_prompt = (
        "你是资深紫微斗数命理师，基于倪海厦《天纪》体系。"
        "请依据用户提供的命盘断语上下文，用口语化、直接、有温度的中文回答用户问题。"
        "忠实于断语内容，不编造断语里没有的结论；涉及医疗、投资、法律时提醒仅供参考。"
    )
    user_prompt = (
        f"以下是一张紫微斗数命盘的 13 维解读：\n\n{context}\n\n"
        f"用户的问题：{req.question or '请综合解读这张命盘，给出命格总评和人生建议'}"
    )
    try:
        answer = llm_completion([
            {'role': 'system', 'content': sys_prompt},
            {'role': 'user', 'content': user_prompt},
        ])
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f'LLM 调用失败: {e}')

    return {'k': k, 'answer': answer}
