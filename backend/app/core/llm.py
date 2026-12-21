"""大模型客户端：DeepSeek（OpenAI 兼容）与无密钥假模型的统一入口。

设计原理：
密钥只在服务端。get_llm() 返回 LangChain 的 BaseChatModel，上层（graph）只依赖这个
抽象，不关心底层是真实 API 还是 mock。这样：
- 生产/真实运行用 ChatOpenAI 指向 DeepSeek（streaming=True 保证能 token 级流式）。
- 无密钥（LLM_MOCK=true）时用 _MockChatModel 打通/测试整条链路。
"""
from typing import AsyncIterator, Iterator

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_openai import ChatOpenAI

from app.config import get_settings


class _MockChatModel(BaseChatModel):
    """无密钥假模型：流式吐出固定答案，验证分块/检索/流式/追踪链路。

    继承 BaseChatModel 只需实现 _llm_type 与 _generate；再实现 _stream/_astream 即可
    支持 token 级流式（供 graph.astream_events 捕获 on_chat_model_stream 事件）。
    """

    @property
    def _llm_type(self) -> str:
        return "mock"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        # 非流式路径（ainvoke 最终聚合）也返回同样文本。
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=self._text()))])

    def _stream(self, messages, stop=None, run_manager=None, **kwargs) -> Iterator[ChatGenerationChunk]:
        # 同步流式：逐字符产出，模拟真实 token 流。
        for ch in self._text():
            yield ChatGenerationChunk(message=AIMessageChunk(content=ch))

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs) -> AsyncIterator[ChatGenerationChunk]:
        # 异步流式（graph 节点用 llm.astream 走这条）。
        for ch in self._text():
            yield ChatGenerationChunk(message=AIMessageChunk(content=ch))

    @staticmethod
    def _text() -> str:
        """假模型的固定回复内容。"""
        return (
            "（mock 回复）你好！我已收到问题并检索到相关上下文。"
            "这段占位回复用于验证整条链路：分块 → 向量化 → pgvector 检索 → token 流式 → 追踪落库。"
            "把 .env 里的 LLM_MOCK 改为 false 并填入 DEEPSEEK_API_KEY，即可获得真实回答。"
        )


def get_llm() -> BaseChatModel:
    """返回当前生效的大模型实例（真实 DeepSeek 或 mock，由配置决定）。"""
    settings = get_settings()
    if settings.llm_mock:
        return _MockChatModel()
    # streaming=True：让 ChatOpenAI 在 invoke 时也发出 on_chat_model_stream 回调，
    # 从而 graph.astream_events 能拿到 token 级流。
    return ChatOpenAI(
        model=settings.deepseek_model,
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_base_url,
        temperature=0,  # 生成确定性更强，评测/演示更可控
        streaming=True,
        stream_usage=True,  # 让 ChatOpenAI 在 invoke 时也发出 on_chat_model_stream 回调
    )
