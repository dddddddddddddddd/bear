"""图状态：LangGraph 运行时在各节点间流转的数据结构。

原理：
LangGraph 用一个「状态」（State）在各节点间传递数据，每个节点读状态、返回对状态的
增量更新（部分字段）。用 TypedDict 声明（而非 pydantic），LangGraph 会按 key 维护
状态通道，并对同名 key 做归并（默认后写覆盖）。

为什么放 core 而非 graph 内：
state 是「节点之间的契约」，独立成文件让新增节点（第 3 课写操作确认）时能清楚看到
要在哪里加字段——例如届时会新增 pending_action 承载「拟执行的写操作」。
"""
from typing import TypedDict


class GraphState(TypedDict, total=False):
    """图状态。total=False 表示字段均可选，节点只返回自己负责的字段即可。

    字段：
    - question: 用户原始问题（入口输入）。
    - retrieved_docs: 检索到的分块列表（retrieve 节点产出，generate 节点消费）。
    - answer: 最终回答（generate 节点产出）。
    """
    question: str
    retrieved_docs: list[dict]
    answer: str
