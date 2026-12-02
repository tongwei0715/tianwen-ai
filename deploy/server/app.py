#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
app.py —— 紫微斗数「完整版」后端 API

端点：
  GET  /api/health                       健康检查（db 是否就绪、ai 是否配置）
  GET  /api/chart?y=&m=&d=&hour=&g=      按生辰查 13 维断语（hour 为钟点，自动转时辰）
  GET  /api/chart?y=&m=&d=&shi=&g=       直接用时辰序号 0-11
  POST /api/interpret                    命理解读（AI 对话，SSE 流式）
  POST /api/heming                       合盘分析（AI，SSE 流式）

前端契约（与 out/ 静态站对齐）：
  - POST /api/interpret  body = { chart: ZiweiChart, messages: [{role,content}] }
    chart.birthInfo = { year, month, day, hour, gender }，其中 hour 是「时辰序号 0-11」。
    响应 = text/event-stream，逐行 `data: {"delta":{"text":"..."}}`，结尾 `data: [DONE]`。
  - POST /api/heming      body = { chartA, chartB, question }，响应同 SSE 格式。

环境变量：
  DB_PATH      SQLite 路径（默认 ./ziwei.db）
  AI_API_KEY   外部 LLM Key（OpenAI 兼容，如 DeepSeek）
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
from fastapi.responses import StreamingResponse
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
SI_HUA_CN = {'lu': '禄', 'quan': '权', 'ke': '科', 'ji': '忌'}

DB_PATH = os.environ.get('DB_PATH', './ziwei.db')
AI_API_KEY = os.environ.get('AI_API_KEY', '')
AI_BASE_URL = os.environ.get('AI_BASE_URL', 'https://api.deepseek.com/v1').rstrip('/')
AI_MODEL = os.environ.get('AI_MODEL', 'deepseek-chat')

app = FastAPI(title='ziwei-pro', version='2.0.0')
app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'],
    allow_methods=['*'],
    allow_headers=['*'],
)


# ───────────────────────── 工具函数 ─────────────────────────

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


def summarize_chart(chart: dict) -> str:
    """把命盘对象转成文字摘要（查表未命中时的 fallback 上下文）。"""
    bi = chart.get('birthInfo') or {}
    y, m, d = bi.get('year'), bi.get('month'), bi.get('day')
    h = bi.get('hour', 0)
    g = '男' if bi.get('gender') == 'male' else '女'
    lines = [f"出生：{y}年{m}月{d}日 {SHICHEN[h]}时 {g}命"]
    if chart.get('wuxingJuName'):
        lines.append(f"五行局：{chart.get('wuxingJuName')}")
    if chart.get('mingZhu') or chart.get('shenZhu'):
        lines.append(f"命主：{chart.get('mingZhu') or '-'}  身主：{chart.get('shenZhu') or '-'}")
    lines.append("十二宫：")
    for p in chart.get('palaces') or []:
        branch = p.get('branch', 0)
        stars = p.get('stars') or []
        major = [s.get('name', '') for s in stars if s.get('type') == 'major']
        sihua = [f"{s.get('name')}{SI_HUA_CN.get(s.get('siHua'), s.get('siHua') or '')}"
                 for s in stars if s.get('siHua')]
        if p.get('isEmpty'):
            major = p.get('borrowedStars') or ['空宫(借对宫)']
        flags = []
        if p.get('isMingGong'):
            flags.append('命宫')
        if p.get('isShenGong'):
            flags.append('身宫')
        label = f"[{'/'.join(flags)}]" if flags else ''
        star_str = '、'.join(major) or '无主星'
        hua_str = f" · 化{'、'.join(sihua)}" if sihua else ''
        lines.append(f"  {p.get('name','')}({SHICHEN[branch]}){label}: {star_str}{hua_str}")
    return '\n'.join(lines)


def build_context(rec, chart: dict) -> str:
    if rec:
        parts = [f"命宫主星：{rec['mingStar'] or '无主星'}"]
        for dim in DIMS:
            txt = rec['dims'].get(dim, '')
            if txt:
                parts.append(f"【{DIM_CN[dim]}】\n{txt.strip()}")
        return '\n\n'.join(parts)
    return summarize_chart(chart)


def llm_stream(messages, max_tokens=2048):
    """调 OpenAI 兼容接口 stream=true，逐段 yield 增量文本。"""
    body = json.dumps({
        'model': AI_MODEL,
        'messages': messages,
        'stream': True,
        'max_tokens': max_tokens,
    }).encode()
    req = urllib.request.Request(
        f"{AI_BASE_URL}/chat/completions",
        data=body,
        headers={
            'Content-Type': 'application/json',
            'Authorization': f"Bearer {AI_API_KEY}",
        },
    )
    resp = urllib.request.urlopen(req, timeout=300)
    for raw in resp:
        line = raw.decode('utf-8', errors='ignore').strip()
        if not line.startswith('data:'):
            continue
        data = line[5:].strip()
        if data == '[DONE]':
            break
        try:
            obj = json.loads(data)
            delta = obj['choices'][0]['delta'].get('content') or ''
        except Exception:
            continue
        if delta:
            yield delta


def sse_event(text: str) -> str:
    return f"data: {json.dumps({'delta': {'text': text}}, ensure_ascii=False)}\n\n"


SSE_HEADERS = {
    'Cache-Control': 'no-cache',
    'X-Accel-Buffering': 'no',
    'Connection': 'keep-alive',
}

SYS_PROMPT = (
    "你是资深紫微斗数命理师，基于倪海厦《天纪》体系。"
    "请依据提供的命盘信息与断语，用口语化、直接、有温度的中文回答用户。"
    "忠实于断语内容，不编造断语里没有的结论；涉及医疗、投资、法律时提醒仅供参考。"
)


# ───────────────────────── 端点 ─────────────────────────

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
    chart: dict = {}
    messages: list = []


@app.post('/api/interpret')
def interpret(req: InterpretReq):
    # 未配 Key：也返回 200 + SSE，让前端显示具体原因而非笼统"解读失败"
    if not AI_API_KEY:
        def no_key_gen():
            yield sse_event(
                '未配置 AI_API_KEY。请在部署目录的 .env 里填入 DeepSeek/OpenAI 兼容的 Key，'
                '然后 `docker compose up -d --build` 重启。\n'
                '（排盘与十三宫断语不受影响，仅 AI 对话需要 Key。）'
            )
            yield 'data: [DONE]\n\n'
        return StreamingResponse(no_key_gen(), media_type='text/event-stream', headers=SSE_HEADERS)

    bi = req.chart.get('birthInfo') or {}
    y, m, d = bi.get('year'), bi.get('month'), bi.get('day')
    shi = bi.get('hour')          # 注意：birthInfo.hour 就是时辰序号 0-11
    g = bi.get('gender', 'male')

    rec = None
    if None not in (y, m, d, shi):
        try:
            rec = query_chart(make_key(int(y), int(m), int(d), int(shi), g))
        except Exception:
            rec = None

    context = build_context(rec, req.chart)
    msgs = [
        {'role': 'system', 'content': SYS_PROMPT},
        {'role': 'system', 'content': f"当前命盘信息如下：\n\n{context}"},
    ] + list(req.messages)

    def gen():
        try:
            for delta in llm_stream(msgs):
                yield sse_event(delta)
        except Exception as e:  # noqa: BLE001
            yield sse_event(f"\n\n[解读出错] {e}")
        yield 'data: [DONE]\n\n'

    return StreamingResponse(gen(), media_type='text/event-stream', headers=SSE_HEADERS)


class HemingReq(BaseModel):
    chartA: dict = {}
    chartB: dict = {}
    question: Optional[str] = None


@app.post('/api/heming')
def heming(req: HemingReq):
    if not AI_API_KEY:
        def no_key_gen():
            yield sse_event('未配置 AI_API_KEY，合盘 AI 分析不可用。请在 .env 配置后重启。')
            yield 'data: [DONE]\n\n'
        return StreamingResponse(no_key_gen(), media_type='text/event-stream', headers=SSE_HEADERS)

    ctx_a = summarize_chart(req.chartA)
    ctx_b = summarize_chart(req.chartB)
    sys_p = (
        "你是资深紫微斗数命理师，基于倪海厦《天纪》体系，擅长合盘分析。"
        "请对比两张命盘，用口语化、直接、有温度的中文分析两人的关系格局与相处课题。"
        "涉及婚姻、医疗、投资、法律时提醒仅供参考。"
    )
    user_p = (
        f"命盘 A：\n{ctx_a}\n\n命盘 B：\n{ctx_b}\n\n"
        f"请分析两人合盘：{req.question or '对比两人关系格局、相处课题与需要注意的地方'}"
    )
    msgs = [{'role': 'system', 'content': sys_p}, {'role': 'user', 'content': user_p}]

    def gen():
        try:
            for delta in llm_stream(msgs):
                yield sse_event(delta)
        except Exception as e:  # noqa: BLE001
            yield sse_event(f"\n\n[解读出错] {e}")
        yield 'data: [DONE]\n\n'

    return StreamingResponse(gen(), media_type='text/event-stream', headers=SSE_HEADERS)
