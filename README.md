# 业务助手（Business Assistant）

一个「外壳可切换」（咨询 / 销售）的 RAG 业务助手，用于 LLM 应用 / Agent / 应用开发三类岗位的实操训练。

核心主线：**引擎与领域解耦、写操作必须确认、每节课用数字说话（而非聊天截图）。**

## 目录

- [功能特性](#功能特性)
- [技术栈](#技术栈)
- [架构总览](#架构总览)
- [快速开始](#快速开始)
- [API 说明](#api-说明)
- [目录结构详解](#目录结构详解)
- [第1课交付与数字](#第1课交付与数字)
- [代码设计框架与注释原则](#代码设计框架与注释原则)
- [课程路线](#课程路线)

## 功能特性

| 能力 | 说明 | 状态 |
|---|---|---|
| 语义检索（RAG） | 分块 → 向量化 → pgvector 余弦检索 → 拼进 prompt 生成 | ✅ 第1课 |
| 流式输出 | SSE 四类事件（context/token/done/error），token 级流式 | ✅ 第1课 |
| 运行追踪 | 每次运行落库（run_id / 命中分块 / TTFB / 总耗时） | ✅ 第1课 |
| 无密钥跑通 | `LLM_MOCK` 假模型 + 哈希向量兜底，零 key 验证全链路 | ✅ 第1课 |
| 写操作确认 | LangGraph interrupt 人机回环（下单/改数据前确认） | ⏳ 第3课 |
| 评测 | 检索 hit@k/MRR + 生成 LLM-as-judge + 工具调用正确率 | ⏳ 第5课 |
| 权限/审计/多租户 | RBAC、配额、审计（自研） | ⏳ 第7课 |
| 外壳切换 + MCP | domains 配置化切换咨询/销售，跨应用复用 | ⏳ 第8课 |

## 技术栈

| 层 | 选型 | 为什么 |
|---|---|---|
| 后端 API | FastAPI | 异步、自动文档（/docs）、类型校验 |
| 编排 / 运行时 | LangGraph | 状态机 + interrupt 做写操作确认 |
| 数据库 | Postgres + pgvector | 检索 + 状态 + 追踪，一个库全包 |
| 大模型 | DeepSeek（OpenAI 兼容） | 密钥只在服务端，可换 |
| 语义向量 | OpenAI 兼容 embedding（默认 BAAI/bge-m3） | 接口先行，可换供应商 |
| 前端 | Next.js | 对话产品，SSE 流式渲染 |

## 架构总览

```
浏览器 (Next.js :3000)
   │  POST /chat (SSE 流式)
   ▼
FastAPI (backend :8000)
   ├─ api/chat.py ──► core/graph.py (LangGraph: retrieve → generate)
   │                        │                    │
   │                        ▼                    ▼
   │              retrieval/vector_store   core/llm (DeepSeek/mock)
   │                        │
   ▼                        ▼
Postgres + pgvector (db :5432)
   ├─ chunks 表（知识分块 + 向量）
   └─ runs 表（运行追踪）
```

数据流：用户问题 → 向量化检索 top-k 分块 → 拼进系统提示词 → LLM 逐 token 生成 → SSE 推给前端；结束时把命中分块、TTFB、耗时写入 `runs` 表。

## 快速开始

```bash
cd business-assistant
cp .env.example .env        # 填入 DEEPSEEK_API_KEY 与 EMBEDDING_API_KEY
docker compose up --build
```

- 前端对话页：http://localhost:3000
- 后端 API 文档：http://localhost:8000/docs

> 没有 key 也想先跑通全链路：`.env` 里 `LLM_MOCK=true` 且 `EMBEDDING_API_KEY` 留空，
> 用假模型 + 哈希向量验证整条链路，无需任何密钥。

**切换真实语义向量**：填 `EMBEDDING_BASE_URL` + `EMBEDDING_API_KEY`（默认 SiliconFlow 的
`BAAI/bge-m3`，换供应商只改这三个 `EMBEDDING_*` 值）。详见 `docs/供应商分析.md`。

## API 说明

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 健康检查（含 DB 探活），返回 `{"status":"ok","db":true}` |
| POST | `/chat` | SSE 流式对话，事件见下表 |
| GET | `/runs?limit=20` | 最近的运行追踪记录 |

**`POST /chat` 请求体**：

```json
{ "question": "你们的咨询流程是怎样的？", "session_id": "可选" }
```

**SSE 事件流**（`text/event-stream`）：

| 事件 | data 字段 | 含义 |
|---|---|---|
| `context` | `count`, `chunks[]` | 检索到的上下文（命中条数 + 分块摘要） |
| `token` | `text` | 逐 token 的生成内容 |
| `done` | `run_id`, `ttfb_ms`, `total_ms`, `retrieved_count` | 结束统计 |
| `error` | `message` | 流内错误 |

## 目录结构详解

```
business-assistant/
├── docker-compose.yml            # 一键编排：db + backend + frontend
├── .env.example                  # 环境变量模板（密钥只在服务端，绝不进前端）
├── README.md
├── docs/                         # 课程配套资料
│   ├── 供应商分析.md             # embedding 供应商对比与选型
│   ├── 项目难点.md               # 9 个技术难点
│   ├── 项目痛点.md               # 8 个驱动设计的痛点
│   └── 面试题带答案.md           # 20 道面试题
│
├── backend/                      # 后端（FastAPI + LangGraph + pgvector）
│   ├── Dockerfile                # 锁 Python 3.11
│   ├── requirements.txt          # 依赖清单
│   ├── scripts/
│   │   └── bench_health.py       # 压测 /health 得 p50/p95
│   └── app/
│       ├── main.py               # 入口：装配路由/CORS/lifespan
│       ├── config.py             # pydantic-settings：密钥/模型/DB 全来自环境变量
│       ├── db.py                 # asyncpg 连接池 + 幂等建表
│       ├── seed.py               # 首启自动灌入知识库
│       ├── seed_data/
│       │   └── consulting.md     # 咨询知识库（换数据即换外壳）
│       ├── api/                  # 薄路由层（只做参数校验与响应）
│       │   ├── health.py         # GET /health
│       │   ├── chat.py           # POST /chat（SSE 流式核心）
│       │   └── runs.py           # GET /runs
│       ├── core/                 # 运行时（编排，不碰业务）
│       │   ├── state.py          # GraphState 定义
│       │   ├── graph.py          # LangGraph 状态机（retrieve→generate）
│       │   ├── llm.py            # LLM 客户端（DeepSeek/mock）
│       │   └── prompts.py        # 系统提示词模板
│       ├── retrieval/            # RAG
│       │   ├── chunker.py        # 分块
│       │   ├── embedder.py       # 向量化（语义 + 哈希兜底）
│       │   └── vector_store.py   # pgvector 入库/检索
│       └── tracing/
│           └── tracer.py         # 运行追踪落库
│
└── frontend/                     # 前端（Next.js 对话产品）
    ├── Dockerfile                # 多阶段构建（standalone 产物）
    ├── package.json
    ├── next.config.js            # output: standalone
    ├── app/
    │   ├── layout.tsx            # 根布局
    │   ├── page.tsx              # 首页（渲染 Chat）
    │   └── globals.css           # 全局样式
    └── components/
        └── Chat.tsx              # 对话组件（SSE 读取 + 流式渲染）
```

## 第1课交付与数字

第1课主题：**岗位拆解 · 唯一仓库 · 平台 vs 自研**。可运行交付：

1. monorepo 脚手架 + `docker compose up` 一键起（pgvector + 后端 + 前端）
2. `GET /health` 健康检查（含 DB 探活）
3. `POST /chat` SSE 流式对话（真实 RAG：语义检索 + 生成，token 级流式）
4. `GET /runs` 每次运行追踪（run_id / 检索 chunk / TTFB / 总耗时）
5. 真实语义向量（OpenAI 兼容端点）+ 哈希兜底 + `LLM_MOCK` 无密钥模式

**数字（本节量化结果，非聊天截图）：**

| 指标 | 如何获得 | 参考目标 |
|---|---|---|
| `/health` p50 / p95 延迟 | `docker compose exec backend python scripts/bench_health.py` | p95 < 50ms |
| 流式 TTFB / 总耗时 | 前端消息下方元信息行，或 `GET /runs` | TTFB < 800ms |
| 检索上下文条数 | 前端「检索到 N 条上下文」，或 `/runs` | ≥ 1 |
| 追踪覆盖率 | 每次 `/chat` 都落一条 `/runs` | 100% |

## 代码设计框架与注释原则

- **分层**：`api（薄）→ core（编排）→ retrieval/tracing（服务）→ db（存储）`，职责单一，接口先行，依赖注入。
- **抽象接口**：`Embedder`、`LLM` 皆为协议，换供应商不改上层代码（哈希→语义向量、DeepSeek→其他模型，接口不变）。
- **配置外部化**：密钥/模型/DB 全部走环境变量（pydantic-settings），密钥永不进代码与前端。
- **注释原则**：模块头部 docstring 讲清「为什么这样设计、有何权衡」，函数注释写清「做什么 + 关键参数」，关键逻辑处加行内注释；不写「显而易见的过程」，只写「背后的原理」。

## 课程路线

| 课 | 主题 | 交付数字 |
|---|---|---|
| 1 | 岗位拆解 · 唯一仓库 · 平台 vs 自研 | 启动耗时、/health p95、TTFB |
| 2 | 检索评测（金标数据集 + 命中率） | hit@k / MRR |
| 3 | 写操作确认（LangGraph interrupt） | 确认往返延迟、误写率 = 0 |
| 4 | 流式（SSE 双通道细化） | TTFB / 首 token / 吞吐 |
| 5 | 评测（三件套闭环） | 检索命中率、faithfulness、工具调用正确率 |
| 6 | 追踪（trace 视图 + 聚合） | trace 覆盖率、可查询性 |
| 7 | 权限 / 审计 / 多租户（自研） | 越权拦截率 |
| 8 | 外壳切换 + MCP 跨应用复用 | 切换成本、复用组件数 |
