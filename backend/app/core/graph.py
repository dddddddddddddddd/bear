"""运行时编排：LangGraph 状态机（检索 → 生成）。

设计原理（为什么用 LangGraph 而非手写 if/else）：
1. 用「图」显式表达多节点流程（retrieve → generate → ...），结构一目了然。
2. 第 3 课要加「写操作确认」（human-in-the-loop），那是 LangGraph 的 interrupt +
   checkpoint 机制最擅长的地方——现在就把图骨架搭成可加节点的形式，后续只加节点、
   改边的连接，不改整体结构。
3. 状态（GraphState）自动在节点间流转，节点只返回自己负责的字段。

流式实现要点：
generate 节点用 `llm.astream()` 逐 token 消费——既能把 token 拼成完整 answer 存进状态，
又因为模型 streaming=True 而发出 on_chat_model_stream 回调，让 api/chat.py 的
graph.astream_events 捕获到 token 级流。
"""
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph

from app.core.llm import get_llm
from app.core.prompts import SYSTEM_PROMPT
from app.core.state import GraphState
from app.retrieval.vector_store import VectorStore


def _build_context(docs: list[dict]) -> str:
    """把检索到的分块拼成带编号的上下文文本，便于模型引用（如「根据[1]」）。"""
    return "\n\n".join(f"[{i + 1}] {d['content']}" for i, d in enumerate(docs))


def build_graph(vector_store: VectorStore):
    """构建并编译 LangGraph 状态机。vector_store 通过参数注入，便于测试时替换。

    返回 compiled graph，调用方用 astream_events 跑它并消费事件。
    """
    llm = get_llm()  # 图构建时取一次 LLM（真实或 mock）

    # ---- 节点 1：检索 ----
    async def retrieve(state: GraphState) -> dict:
        """读入用户问题，检索 top-k 分块，写入 retrieved_docs。"""
        docs = await vector_store.search(state["question"], top_k=4)
        return {"retrieved_docs": docs}

    # ---- 节点 2：生成 ----
    async def generate(state: GraphState) -> dict:
        """把检索上下文拼进系统提示词，流式生成最终 answer。"""
        context = _build_context(state.get("retrieved_docs", []))
        messages = [
            SystemMessage(content=SYSTEM_PROMPT.format(context=context)),
            HumanMessage(content=state["question"]),
        ]
        parts: list[str] = []
        # astream 逐 token 产出：拼 answer 的同时触发流式回调。
        async for chunk in llm.astream(messages):
            parts.append(chunk.content)
        return {"answer": "".join(parts)}

    # ---- 组装图 ----
    builder = StateGraph(GraphState)
    builder.add_node("retrieve", retrieve)
    builder.add_node("generate", generate)
    # 边：START -> retrieve -> generate -> END
    builder.add_edge(START, "retrieve")
    builder.add_edge("retrieve", "generate")
    builder.add_edge("generate", END)
    return builder.compile()
