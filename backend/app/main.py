"""应用入口：装配路由、CORS 与 lifespan（启动建表 + 灌种子，关闭释放连接池）。

启动流程（uvicorn 拉起时）：
1. lifespan 进入：init_db() 建表 → seed_if_empty() 首启灌入知识库。
2. 接受请求：路由分发到 /health /chat /runs。
3. lifespan 退出：close_db() 释放连接池。

分层说明：main.py 只做「装配」，不含业务逻辑——业务在 api/（接口）、core/（编排）、
retrieval/（检索）各层，职责单一，便于测试与替换。
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import chat, fast_api, health, runs
from app.config import get_settings
from app.db import close_db, init_db
from app.seed import seed_if_empty
from app.pg_db import config,db_connnect
from app import request_pydantic


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期钩子：启动时初始化资源，关闭时清理。

    用 lifespan 而非传统的 startup/shutdown 事件，是 FastAPI 推荐的资源管理方式——
    yield 前的代码在启动时执行、yield 后的代码在关闭时执行，且保证清理一定执行。
    """
    await init_db()        # 建表（幂等）
    await seed_if_empty()  # 知识库为空则自动灌入（幂等）
    yield
    await close_db()       # 释放连接池


settings = get_settings()
app = FastAPI(title="Business Assistant", lifespan=lifespan)

# CORS：允许前端（Next.js，本地 3000 端口）跨域访问后端（8000 端口）。
# 注意：allow_origins=["*"] 必须配合 allow_credentials=False 才合法；生产应收紧为具体域名。
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/items/{item_id}")
async def get_item(item_id: int):
    return {"item_id": item_id}

# 挂载路由。每个 router 自带前缀，见各自文件内的 @router.get/post。
app.include_router(health.router)   # GET /health    健康检查（含 DB 探活）
app.include_router(chat.router)     # POST /chat     SSE 流式对话
app.include_router(runs.router)     # GET /runs      运行追踪查询
app.include_router(fast_api.router)  # GET /hello     示例接口
app.include_router(request_pydantic.router)  # GET /hello     示例接口
app.include_router(db_connnect.router)      # GET /pg_db_connect 示例接口 