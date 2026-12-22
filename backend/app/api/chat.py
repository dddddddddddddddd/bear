"""对话接口：SSE 流式返回（token / context / done / error 四类事件）。

流式原理：
用 graph.astream_events(version="v2") 遍历图运行全过程的事件，从中挑两类：
- on_chat_model_stream：LLM 逐 token 产出 → 下发 token 事件（流式的核心）。
- on_chain_end（节点名 retrieve）：检索节点结束 → 拿到命中分块 → 下发 context 事件。
据此，客户端能「先看到检索结果、再逐字看到回答、最后拿到耗时统计」。

量化指标：
- TTFB（首 token 延迟）：首个 token 到达的时刻 - 请求开始时刻。
- 总耗时：请求开始到流结束。
两者与 run_id 一起写入追踪（Tracer），作为「数字说话」的依据。

SSE 格式：每条消息 "event: <名>\\ndata: <JSON>\\n\\n"，客户端按空行切分解析。
"""
import json
import time
import uuid

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.core.graph import build_graph
from app.retrieval.embedder import get_embedder
from app.retrieval.vector_store import VectorStore
from app.tracing.tracer import Tracer

router = APIRouter()

# 模块级单例：图/向量库/追踪器只构造一次，进程内复用。
_vector_store = VectorStore(get_embedder())
_graph = build_graph(_vector_store)
_tracer = Tracer()

global token_usage  # 全局变量：记录最后一次对话的 token 用量（供 /usage 查询）

class ChatRequest(BaseModel):
    """POST /chat 的请求体。pydantic 自动做参数校验。"""
    question: str                # 用户问题（必填）
    session_id: str | None = None  # 会话 id（可选，多轮对话归组用）


def _sse(event: str, data: dict) -> str:
    """把 (事件名, 数据) 拼成一条 SSE 消息。ensure_ascii=False 保证中文原样输出。"""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/chat")
async def chat(req: ChatRequest):
    """发起一次流式对话。返回 text/event-stream 响应。"""

    # 生成器函数：StreamingResponse 会异步迭代它，逐段把内容推给客户端。
    async def event_stream():
        run_id = uuid.uuid4().hex                 # 本次运行的唯一 id
        session_id = req.session_id or run_id      # 未传 session 时用 run_id 兜底
        start = time.perf_counter()                # 计时起点（perf_counter 单调、精度高）
        ttfb_ms: int | None = None                 # 首 token 延迟，收到第一个 token 时赋值
        retrieved_ids: list[int] = []              # 命中的分块 id（供追踪）
        answer_parts: list[str] = []   
        token_usage = None              # token 累积，最终拼成完整 answer

        try:
            # 遍历图运行事件（v2 是当前事件协议版本）。
            async for event in _graph.astream_events({"question": req.question}, version="v2"):
                kind = event["event"]
                # 检索节点结束：把命中分块作为 context 事件下发（含前 80 字摘要）。
                if kind == "on_chain_end" and event.get("name") == "retrieve":
                    docs = event["data"]["output"].get("retrieved_docs", [])
                    retrieved_ids = [d["chunk_id"] for d in docs]
                    yield _sse(
                        "context",
                        {
                            "count": len(docs),
                            "chunks": [
                                {"id": d["chunk_id"], "content": d["content"][:80]}
                                for d in docs
                            ],
                        },
                    )

                # LLM 流式 token：逐段下发，同时记录首 token 延迟。
                elif kind == "on_chat_model_stream":
                    chunk = event["data"]["chunk"]
                    text = chunk.content if isinstance(chunk.content, str) else ""
                    if text:
                        if ttfb_ms is None:  # 第一个 token 到达，算 TTFB
                            ttfb_ms = int((time.perf_counter() - start) * 1000)
                        answer_parts.append(text)
                        yield _sse("token", {"text": text})
                elif kind == "on_chat_model_end":
                    output = event["data"]["output"]
                    usage = getattr(output, "usage_metadata", None)
                    if usage:
                        token_usage = {
                            "input_tokens": usage.get("input_tokens"),
                            "output_tokens": usage.get("output_tokens"),
                            "total_tokens": usage.get("total_tokens"),
                        }

            # 流结束：统计耗时、聚合答案、写追踪、下发 done 收尾。
            total_ms = int((time.perf_counter() - start) * 1000)
            if ttfb_ms is None:  # 极端情况：无 token 输出（如模型返回空）
                ttfb_ms = total_ms
            answer = "".join(answer_parts)
            input_tokens = token_usage.get("input_tokens") if token_usage else None
            output_tokens = token_usage.get("output_tokens") if token_usage else None       
            total_tokens = token_usage.get("total_tokens") if token_usage else None


            await _tracer.finish(
                run_id=run_id,
                session_id=session_id,
                question=req.question,
                answer=answer,
                retrieved_chunk_ids=retrieved_ids,
                ttfb_ms=ttfb_ms,
                total_ms=total_ms,
            )
            yield _sse(
                "done",
                {
                    "run_id": run_id,
                    "ttfb_ms": ttfb_ms,
                    "total_ms": total_ms,
                    "retrieved_count": len(retrieved_ids),
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": total_tokens,
                },
            )
        except Exception as exc:  # noqa: BLE001 —— 流内错误也走 SSE，前端可展示
            yield _sse("error", {"message": str(exc)})

    # media_type 必须为 text/event-stream，浏览器 fetch 才会按 SSE 流读取。
    return StreamingResponse(event_stream(), media_type="text/event-stream")
