"""健康检查：返回服务与数据库探活结果。

作用：
- 作为第 1 课的量化指标来源（scripts/bench_health.py 压测本接口得 p50/p95 延迟）。
- 供 docker-compose 的 depends_on 判断后端是否就绪、以及运维探活。

实现：执行 `SELECT 1` 验证 DB 连接可用，返回 {"status": "ok", "db": true}。
"""
from fastapi import APIRouter

from app.db import get_pool

router = APIRouter()

@router.get("/health")
async def health():
    pool = await get_pool()
    async with pool.acquire() as conn:
        db_ok = await conn.fetchval("SELECT 1")  # 能取到 1 说明 DB 连接正常
    return {"status": "ok", "db": db_ok == 1}
