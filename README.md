# 紫微斗数完整版 · 自部署包（tianwen-ai）

> 一套「紫微斗数排盘 + 十三宫断语解读 + AI 深度解读」的完整自部署服务。
> 目标：在任意 Linux 服务器上，`git clone` 之后照着本文件几步命令即可跑起来。

---

## 一、这是什么

- **排盘引擎**：紫微斗数安星、四化、格局、古籍，来自开源项目 [Renhuai123/ziwei-doushu](https://github.com/Renhuai123/ziwei-doushu)（MIT 许可）。
- **断语内容**：v4.0 开源解读数据集（674,976 张命盘 × 13 维 = 877 万段解读），由 `scripts/download_v4.py` 从上游 Release 自动下载（CC BY 4.0 许可）。
- **本仓库新增**：把静态排盘站（已构建产物 `out/`）+ 断语查表后端（FastAPI + SQLite）+ 部署编排（Docker Compose / nginx）打包成「clone 即部署」形态。

**核心思路**：断语库的「规则源码」在上游闭源，但断语库的「全部输出」已开源为 v4.0 数据集；由于断语是确定性生成（公历生辰 + 时辰 + 性别唯一决定整盘解读），故用「本地查表」即可 1:1 还原商业版十三宫断语，无需攻击任何线上服务。

## 二、架构

```
浏览器 ──> nginx :80
             ├── /          -> out/ 静态排盘站（排盘/古籍/知识库）
             └── /api/*     -> FastAPI :8000
                                 ├── /api/chart       断语查表（SQLite，毫秒级）
                                 └── /api/interpret   AI 深度解读（可选，需 Key）
```

## 三、环境要求（先检查）

| 项 | 要求 |
|---|---|
| 操作系统 | Linux（Ubuntu / Debian / CentOS 均可） |
| 运行时 | 推荐 **Docker + Docker Compose**；无 Docker 也可用 python3.9+ + nginx |
| 依赖工具 | `curl`、`zstd`、`python3`（下载与解压数据用） |
| 磁盘 | 最小演示约 2GB；全量 77 年约 110GB+（见下） |
| 网络 | 能访问 github.com（clone 代码、下载数据集、docker pull） |

> **磁盘预算**：每个年份文件约 2MB 压缩 / 740MB 解压 / 700MB SQLite。个人用只下自己和家人出生年份即可，几个 GB 就够；全量 77 年解压 56.6GB、SQLite 约 40–50GB，需预留 110GB+。

---

## 四、快速安装（Docker Compose，推荐）

### 步骤 0：安装系统依赖

```bash
# Ubuntu / Debian
sudo apt-get update && sudo apt-get install -y curl zstd python3 git
# 确认 docker 与 compose 已装
docker --version && docker compose version
```

### 步骤 1：clone 本仓库

```bash
git clone https://github.com/tongwei0715/tianwen-ai.git
cd tianwen-ai
```

### 步骤 2：下载断语数据

```bash
# 最小演示：只下 1990 年（约 2MB 压缩 / 740MB 解压）
python3 scripts/download_v4.py 1990 --decompress --dest data

# 只下自己需要的几个年份，例如：
# python3 scripts/download_v4.py 1990 2000 2010 --decompress --dest data

# 全量 77 年（解压 56.6GB，磁盘够再跑）：
# python3 scripts/download_v4.py --all
```

### 步骤 3：导入 SQLite

```bash
python3 deploy/server/import_data.py data --db data/ziwei.db
# 预期输出：year-1990.jsonl -> 8,760 行 ... 完成：共导入 8,760 张命盘
```

### 步骤 4：（可选）配置 AI 解读 Key

```bash
cp .env.example .env
# 编辑 .env，填入 AI_API_KEY（DeepSeek/OpenAI 兼容均可）
```

> 不配 Key 也能用：排盘 + 十三宫断语查表完全正常，只有 `/api/interpret` 提示未配置。

### 步骤 5：起服务

```bash
docker compose up -d --build
```

### 步骤 6：验证

```bash
curl http://127.0.0.1/api/health
# 期望：{"ok":true,"db":true,"ai_configured":false}

curl "http://127.0.0.1/api/chart?y=1990&m=6&d=15&hour=8&g=female"
# 期望：返回 13 维断语 JSON（含 overview/personality/love/career/... 13 个字段）

curl http://127.0.0.1/
# 期望：返回排盘站首页 HTML
```

验证通过即部署完成，浏览器访问服务器 80 端口即可使用。

---

## 五、裸机安装（无 Docker）

```bash
cd tianwen-ai

# 1) 数据下载 + 导入（同上）
python3 scripts/download_v4.py 1990 --decompress --dest data
python3 deploy/server/import_data.py data --db data/ziwei.db

# 2) 起 API
cd deploy/server
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
nohup uvicorn app:app --host 127.0.0.1 --port 8000 > /tmp/ziwei-api.log 2>&1 &

# 3) 配 nginx：复制根目录 nginx.conf，改两处后 reload
#    - root 指向本仓库 out/ 的绝对路径
#    - proxy_pass 的 http://api:8000 改成 http://127.0.0.1:8000
sudo cp ../../nginx.conf /etc/nginx/conf.d/ziwei.conf
# 编辑后再：
sudo nginx -t && sudo systemctl reload nginx
```

---

## 六、API 文档

| 端点 | 说明 |
|---|---|
| `GET /api/health` | 健康检查（db 是否就绪、ai 是否配置） |
| `GET /api/chart?y=&m=&d=&hour=&g=` | `hour` 为出生钟点 0-23，自动转时辰序号 |
| `GET /api/chart?y=&m=&d=&shi=&g=` | `shi` 为时辰序号 0-11（子=0 … 亥=11） |
| `POST /api/interpret` | body `{chart, messages}`，命理解读（AI 对话，SSE 流式，需 AI_API_KEY） |
| `POST /api/heming` | body `{chartA, chartB, question}`，合盘分析（SSE 流式，需 AI_API_KEY） |

> `interpret` / `heming` 是 **SSE 流式接口**（`text/event-stream`），响应逐行
> `data: {"delta":{"text":"..."}}`，结尾 `data: [DONE]`。前端排盘站已按此契约对接，
> 后端 `app.py` 从 `chart.birthInfo` 提取生辰（`hour` 即时辰序号）查断语库后送 LLM。

**查表键规则**：`k = 公历日期-时辰序号-性别`，如 `1990-06-15-3-female`。
**钟点转时辰**：`((hour+1)//2) % 12`，子时跨 23:00–01:00。

`/api/chart` 返回示例（`dims` 内为 13 维 Markdown 断语全文）：

```json
{
  "k": "1990-06-15-4-female",
  "mingStar": "七杀",
  "shichen": "辰",
  "gender": "female",
  "dims": {
    "overview": "**【命格总览】**…",
    "personality": "…", "love": "…", "career": "…",
    "wealth": "…", "health": "…", "family": "…",
    "children": "…", "move": "…", "friends": "…",
    "home": "…", "spirit": "…", "parents": "…"
  }
}
```

---

## 七、数据口径注意（与线上对齐）

- v4.0 数据集**按时辰序号直接排盘，未按出生地做真太阳时校正**。出生在时辰交界（如 00:50、22:50）附近的盘，需先用上游开源引擎的 `true-solar-time.ts` + `clock-adjust.ts` 校正后再定时辰序号，才与线上商业版一致；绝大多数盘直接查表即可。
- 线上商业版相对数据集多出的「按当前年龄改写句子 / 倪师法则段 / AI 流式解读」，AI 部分由 `/api/interpret` 补齐，倪师法则段在上游仓库 `lib/ziwei/patterns.ts` + `docs/tianji-ziwei/`（开源）可自取。

## 八、目录结构

```
tianwen-ai/
├── out/                     # 静态排盘站（Next.js 导出产物，已构建）
├── data/                    # 运行时生成：下载的数据 + ziwei.db（.gitignore 忽略）
├── deploy/
│   └── server/
│       ├── app.py           # FastAPI：查表 + AI 解读
│       ├── import_data.py   # jsonl -> SQLite 导入
│       └── requirements.txt
├── Dockerfile               # API 镜像
├── docker-compose.yml       # nginx + API 编排
├── nginx.conf               # 静态站 + 反代
├── .env.example             # AI Key 模板
├── scripts/
│   ├── download_v4.py       # 断语数据集下载（按年份/全量）
│   └── ziwei_pro.py         # 纯本地查表 CLI（无需服务）
├── README.md
└── LICENSE                  # MIT
```

## 九、常见问题

- **`/api/health` 的 `db:false`**：SQLite 未导入或路径不对，确认 `data/ziwei.db` 存在且 `docker compose` 挂载了 `./data`。
- **`/api/chart` 返回 404**：该年份未导入，或日期不在 1950–2026 范围。用 `import_data.py --years` 补导。
- **`zstd: command not found`**：`sudo apt-get install -y zstd`。
- **端口被占**：改 `docker-compose.yml` 里 `"80:80"` 为 `"8080:80"`，访问 `http://服务器IP:8080`。
- **想改前端/加功能**：前端源码在上游仓库，clone 后按上游 README 开发，重新 `npm run build` 替换 `out/` 即可。

## 十、许可与来源

- 本仓库代码：MIT。
- 排盘引擎 / 古籍 / 数据集：来自 [Renhuai123/ziwei-doushu](https://github.com/Renhuai123/ziwei-doushu)，引擎与代码 MIT、数据集 CC BY 4.0（保留来源标注）、其中引用的倪师原话按上游 CC BY-NC-SA 4.0 处理。
- 商业站 ouranic.cn 的断语规则源码、AI prompt、后端 API 不在本仓库，本仓库通过开源数据集本地查表实现等价功能。
