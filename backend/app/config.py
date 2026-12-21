"""应用配置：集中管理所有可配置项，密钥/模型/数据库参数全部来自环境变量。

设计原理（为什么这样组织）：
1. 密钥只在服务端 —— 用 pydantic-settings 从环境变量 / .env 读取，前端（Next.js）
   永不接触这些值，它只通过后端 API 与模型交互，杜绝密钥进前端包被窃取。
2. 配置外部化 —— 换供应商（DeepSeek→其他、bge-m3→其他 embedding）只改环境变量，
   代码零改动，这是「接口先行 + 依赖注入」的配套手段。
3. @lru_cache 单例 —— Settings 解析一次后缓存，避免每次调用重复读文件/环境。

典型用法：
    from app.config import get_settings
    s = get_settings()
    print(s.deepseek_api_key)
"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
_ENV_FILE = _PROJECT_ENV_FILE if _PROJECT_ENV_FILE.is_file() else ".env"


class Settings(BaseSettings):
    """所有配置字段的容器。

    字段名会自动映射为同名大写环境变量（大小写不敏感），例如
    `database_url` 对应环境变量 `DATABASE_URL`。
    """

    # 让 pydantic-settings 额外读取当前目录的 .env 文件；extra="ignore" 表示
    # 忽略 .env 里存在但这里未声明的多余字段，避免启动时报未知字段错误。
    model_config = SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ---- 数据库 ----
    # Postgres 连接串（含 pgvector）。本地直连用 localhost，容器内用服务名 db。
    # 格式：postgresql://用户:密码@主机:端口/库名
    database_url: str = "postgresql://assistant:assistant@localhost:5432/assistant"

    # ---- 大模型（DeepSeek，OpenAI 兼容）----
    # 密钥只在服务端使用，绝不外泄；留空时配合 llm_mock=true 可无密钥跑通。
    deepseek_api_key: str = ""
    # DeepSeek 官方 OpenAI 兼容基址（.com 与 .com/v1 均可）
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"

    # ---- Embedding（语义向量）----
    # DeepSeek 没有 embedding 接口，需独立供应商（OpenAI 兼容端点即可）。
    # 例：SiliconFlow 的 https://api.siliconflow.cn/v1 + BAAI/bge-m3（1024 维）。
    embedding_base_url: str = ""          # 留空则回退哈希向量（HashingEmbedder 兜底）
    embedding_api_key: str = ""
    embedding_model: str = "BAAI/bge-m3"
    embedding_dim: int = 1024             # 必须与所选模型输出维度一致（db.py 据此建表）

    # ---- 无密钥演示/测试模式 ----
    # true 时 get_llm() 返回假模型（流式占位回复），用于打通/测试/CI 整条链路。
    llm_mock: bool = False

    # ---- 跨域 ----
    # 开发期允许所有来源；生产应收紧为前端具体域名（如 ["http://localhost:3000"]）。
    cors_origins: list[str] = ["*"]


@lru_cache
def get_settings() -> Settings:
    """返回 Settings 单例。lru_cache 保证全进程只解析一次配置，且各模块拿到同一实例。"""
    return Settings()
