"""向量化：把文本映射为定长向量，供 pgvector 做相似度检索。

设计原理（接口先行）：
`Embedder` 是抽象协议，上层（VectorStore 等）只依赖它，不关心具体实现。这样换供应商
只需新增一个实现类，上层代码零改动——这正是「依赖注入」的落地。

两种实现：
- OpenAICompatEmbedder：真实语义向量，走任意 OpenAI 兼容 embedding 端点
  （SiliconFlow 的 BAAI/bge-m3、阿里 Qwen、OpenAI 等），配置 EMBEDDING_* 环境变量启用。
- HashingEmbedder：确定性字符 n-gram 哈希，零依赖零密钥，作为无 embedding key 时的兜底。

两者输出维度一致（都等于配置的 embedding_dim），故 pgvector 列维度固定，切换实现无需改表。
"""
import hashlib
import math
from abc import ABC, abstractmethod
from functools import lru_cache

import httpx

from app.config import get_settings


class Embedder(ABC):
    """向量化抽象接口。所有实现必须提供 embed / embed_batch 并声明输出维度 dim。"""

    dim: int  # 输出向量维度，必须与 pgvector 列维度一致

    @abstractmethod
    def embed(self, text: str) -> list[float]:
        """把单条文本转为向量。"""
        ...

    @abstractmethod
    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """把一批文本转为向量（用于批量入库，可内部做请求合并/分批）。"""
        ...


class OpenAICompatEmbedder(Embedder):
    """真实语义向量：调用 OpenAI 兼容的 /embeddings 接口。

    原理：语义向量让「意思相近」的文本在向量空间里也相近，检索按语义而非字面匹配，
    这是 RAG 质量的关键。请求体遵循 OpenAI 标准 {model, input} + Bearer 头。
    """

    def __init__(self, base_url: str, api_key: str, model: str, dim: int):
        self.base_url = base_url.rstrip("/")  # 去掉尾部斜杠，避免拼成 //embeddings
        self.api_key = api_key
        self.model = model
        self.dim = dim

    def _post(self, texts: list[str]) -> list[list[float]]:
        """发一次 /embeddings 请求，返回按 index 排序的向量列表。"""
        resp = httpx.post(
            f"{self.base_url}/embeddings",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={"model": self.model, "input": texts},
            timeout=30.0,
        )
        resp.raise_for_status()  # 非 2xx 抛异常，由上层统一捕获
        data = resp.json()["data"]
        data.sort(key=lambda d: d["index"])  # 按输入顺序还原（API 可能乱序返回）
        return [d["embedding"] for d in data]

    def embed(self, text: str) -> list[float]:
        return self._post([text])[0]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        # 分批（每批 16 条），避免单次请求过大触发供应商上限。
        out: list[list[float]] = []
        for i in range(0, len(texts), 16):
            out.extend(self._post(texts[i : i + 16]))
        return out


class HashingEmbedder(Embedder):
    """确定性哈希向量：字符 n-gram 哈希后按符号累加到固定维度，再 L2 归一化。

    原理：同一段文本永远得到同一向量（确定性），且相近文本（重叠 n-gram 多）向量
    内积更大，故余弦距离能反映一定程度的文本重叠度。

    定位：仅作无 embedding key 时的兜底，保证全链路可跑通；语义检索请用
    OpenAICompatEmbedder。
    """

    def __init__(self, dim: int = 1024, n: int = 3):
        self.dim = dim
        self.n = n  # n-gram 的 n 值（字符级）

    def _ngrams(self, text: str) -> list[str]:
        """提取字符 n-gram（如「你好世界」的 3-gram 是「你好世」「好世界」）。"""
        text = text.lower()
        if len(text) < self.n:  # 短于 n 的文本整体当作一个 gram
            return [text]
        return [text[i : i + self.n] for i in range(len(text) - self.n + 1)]

    def _embed_one(self, text: str) -> list[float]:
        """把文本哈希到 dim 维向量：每个 n-gram 用 MD5 决定一个桶和符号，累加后归一化。"""
        vec = [0.0] * self.dim
        for gram in self._ngrams(text):
            h = int(hashlib.md5(gram.encode("utf-8")).hexdigest(), 16)
            idx = h % self.dim                      # 哈希值映射到某个维度
            sign = 1.0 if (h >> 8) & 1 else -1.0     # 用另一 bit 决定 +/- 号（避免符号抵消）
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0  # L2 范数（防除零）
        return [v / norm for v in vec]                    # 归一化，使余弦距离可用

    def embed(self, text: str) -> list[float]:
        return self._embed_one(text)

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]


@lru_cache
def get_embedder() -> Embedder:
    """工厂：配了 embedding 端点 + 密钥就上真实语义向量，否则哈希兜底。

    lru_cache 返回单例，进程内多处调用拿到同一实例，也避免重复构造。
    """
    s = get_settings()
    if s.embedding_api_key and s.embedding_base_url:
        return OpenAICompatEmbedder(
            base_url=s.embedding_base_url,
            api_key=s.embedding_api_key,
            model=s.embedding_model,
            dim=s.embedding_dim,
        )
    return HashingEmbedder(dim=s.embedding_dim)
