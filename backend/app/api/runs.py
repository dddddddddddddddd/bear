"""运行追踪查询：列出最近的运行记录，作为「数字说话」的查询入口。

作用：
- 前端/评测方可通过本接口拿到每次运行的输入、命中分块、TTFB、总耗时、终答。
- 第 6 课会在此基础上做 trace 视图与聚合统计（如平均 TTFB、命中率趋势）。
"""
from fastapi import APIRouter

from app.db import get_pool

router = APIRouter()


@router.get("/runs")
async def list_runs(limit: int = 20):
    """返回最近 limit 条运行记录，按时间倒序（最新在前）。

    Args:
        limit: 返回条数，默认 20。
    """
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT run_id, session_id, question, answer,
                   retrieved_chunk_ids, ttfb_ms, total_ms, created_at
            FROM runs
            ORDER BY id DESC
            LIMIT $1
            """,
            limit,
        )
    # 逐行转成 dict：数组字段 retrieved_chunk_ids 直接可用，时间转 ISO 字符串便于 JSON。
    return [
        {
            "run_id": r["run_id"],
            "session_id": r["session_id"],
            "question": r["question"],
            "answer": r["answer"],
            "retrieved_chunk_ids": r["retrieved_chunk_ids"],
            "ttfb_ms": r["ttfb_ms"],
            "total_ms": r["total_ms"],
            "created_at": r["created_at"].isoformat(),
        }
        for r in rows
    ]
