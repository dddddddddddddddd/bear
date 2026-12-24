from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """所有配置字段的容器。"""

    DATABASE_URL: str
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
    )


Config = Settings()