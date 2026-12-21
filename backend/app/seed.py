"""种子数据：首次启动时，若知识库为空则自动灌入咨询知识库。

设计原理：
- 自动灌种（幂等）让「一键 docker compose up」无需手动执行任何脚本，开箱即用。
- 「外壳可切换」的第二个落点：换 seed_data/ 下的数据文件即可换成销售等其他领域，
  分块/向量化/入库逻辑完全复用。

入口：main.py 的 lifespan 在 init_db() 之后调用 seed_if_empty()。
"""
from pathlib import Path

from app.db import get_pool
from app.retrieval.chunker import chunk_text
from app.retrieval.embedder import get_embedder
from app.retrieval.vector_store import VectorStore

# 待灌入的文档清单：id 是入库后的 doc_id，file 是 seed_data/ 下的文件名。
SEED_DOCS = [{"id": "consulting-intro", "file": "consulting.md"}]


async def seed_if_empty() -> None:
    """若 chunks 表为空，则读取 seed_data 并分块、向量化、入库。"""
    pool = await get_pool()
    async with pool.acquire() as conn:
        count = await conn.fetchval("SELECT COUNT(*) FROM chunks")
    if count and count > 0:  # 已有数据则不重复灌入（幂等）
        return

    store = VectorStore(get_embedder())  # 用当前生效的向量化实现（语义或哈希）
    data_dir = Path(__file__).parent / "seed_data"  # 相对本文件定位数据目录
    for doc in SEED_DOCS:
        text = (data_dir / doc["file"]).read_text(encoding="utf-8")
        chunks = [c.content for c in chunk_text(text)]  # 分块
        n = await store.add_document(doc["id"], chunks)  # 向量化 + 入库
        print(f"[seed] doc={doc['id']} chunks={n}")
