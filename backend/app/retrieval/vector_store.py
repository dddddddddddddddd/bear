"""pgvector 向量存储：入库与检索。

原理：
用 pgvector 的 `<=>`（余弦距离）运算符做 top-k 近邻检索，相似度 = 1 - 余弦距离。
向量以字符串字面量（如 "[0.1,0.2,...]"）+ `::vector` 显式类型转换传入 SQL，
这样做有两个好处：
1. 避免驱动层对数组类型的推断问题（asyncpg 对未知数组类型的编码不可靠）；
2. 让学生看清 pgvector 实际存储的数据形态（定长浮点数组）。

检索返回的是带 chunk_id / 来源 doc_id / 分数 / 原文的结构，既喂给 LLM 作上下文，
又供追踪与评测复用（第 2 课评测、第 6 课追踪都会用到 chunk_id）。
"""
import json

from app.db import get_pool
from app.retrieval.embedder import Embedder


def _to_vec_str(v: list[float]) -> str:
    """把浮点列表转成 pgvector 字符串字面量 "[x1,x2,...]"（用 repr 保证精度）。"""
    return "[" + ",".join(repr(x) for x in v) + "]"


class VectorStore:
    """封装 pgvector 的写入与检索。依赖注入 Embedder，与具体向量化实现解耦。"""

    def __init__(self, embedder: Embedder):
        self.embedder = embedder

    async def add_document(self, doc_id: str, chunks: list[str]) -> int:
        """把一份文档的分块 + 向量写入 pgvector，返回写入行数。

        Args:
            doc_id: 文档标识（如 "consulting-intro"），用于区分不同来源。
            chunks: 已分块的文本列表。
        """
        embeddings = self.embedder.embed_batch(chunks)  # 先批量向量化
        pool = await get_pool()
        async with pool.acquire() as conn:
            # executemany 一次性插入多条；$4::vector 显式把字符串转成 vector 类型。
            await conn.executemany(
                """
                INSERT INTO chunks (doc_id, chunk_index, content, embedding, metadata)
                VALUES ($1, $2, $3, $4::vector, $5::jsonb)
                """,
                [
                    (doc_id, i, content, _to_vec_str(embeddings[i]), json.dumps({}))
                    for i, content in enumerate(chunks)
                ],
            )
        return len(chunks)

    async def search(self, query: str, top_k: int = 4) -> list[dict]:
        """按余弦相似度检索 top-k 个最相关分块。

        Args:
            query: 用户问题（会被向量化后检索）。
            top_k: 返回条数，默认 4（太多会稀释上下文，太少可能信息不足）。

        Returns:
            [{chunk_id, doc_id, content, score}] 列表，score 为余弦相似度（越大越相关）。
        """
        vec_str = _to_vec_str(self.embedder.embed(query))
        pool = await get_pool()
        async with pool.acquire() as conn:
            # 1 - (embedding <=> query) 把「余弦距离」转成「余弦相似度」；
            # ORDER BY 距离升序 + LIMIT 即取最相近的 top_k 条。
            rows = await conn.fetch(
                """
                SELECT id, doc_id, content, 1 - (embedding <=> $1::vector) AS score
                FROM chunks
                ORDER BY embedding <=> $1::vector
                LIMIT $2
                """,
                vec_str,
                top_k,
            )
        return [
            {
                "chunk_id": r["id"],
                "doc_id": r["doc_id"],
                "content": r["content"],
                "score": float(r["score"]),
            }
            for r in rows
        ]
