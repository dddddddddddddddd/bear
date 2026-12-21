"""文本分块：把长文档切成可检索的语义单元。

原理（为什么需要分块）：
RAG 的检索粒度是「分块」而非「整篇文档」——整篇文档太长会稀释相关性，且超出模型
上下文窗口；分块后按块检索，命中的块作为精准上下文喂给 LLM。

权衡：
- 块太小 → 丢上下文，一句话可能被拆散，检索召不全。
- 块太大 → 检索不精准，无关内容被一起塞进 prompt。
- 采用固定窗口 + 重叠的滑动分块：重叠让跨块边界的句子在每个相邻块里都完整，
  避免语义被切断。

说明：这里用最简单的固定窗口分块作为第 1 课实现；第 2 课可引入按标题/语义分段、
父子分块（parent-child）等更高级策略。
"""
from dataclasses import dataclass


@dataclass
class Chunk:
    """一个分块。content 为原文，index 为块在文档内的序号（从 0 起）。"""
    content: str
    index: int


def chunk_text(text: str, chunk_size: int = 400, overlap: int = 50) -> list[Chunk]:
    """按字符滑动窗口把 text 切成若干块。

    Args:
        text: 待分块的原文（会先 strip 掉首尾空白）。
        chunk_size: 每块最大字符数。
        overlap: 相邻两块重叠的字符数（< chunk_size）。

    Returns:
        Chunk 列表；空文本返回空列表。

    算法：start 从 0 开始，每次取 [start, start+chunk_size)，下一块的 start = 上一块
    结尾 - overlap，形成滑动窗口，直到覆盖全文。
    """
    text = text.strip()
    if not text:
        return []
    chunks: list[Chunk] = []
    start = 0
    idx = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunks.append(Chunk(content=text[start:end], index=idx))
        idx += 1
        if end == len(text):  # 已到文末，停止
            break
        start = end - overlap  # 回退 overlap 形成重叠
    return chunks
