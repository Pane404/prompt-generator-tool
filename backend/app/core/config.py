from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = BACKEND_DIR / ".env"


class Settings(BaseSettings):
    """应用配置。"""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    APP_NAME: str = "Prompt Generator API"
    APP_VERSION: str = "2.1.0"
    APP_DESCRIPTION: str = "辅助业务经理基于数据样例迭代优化提示词的 API 服务"

    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    OPENAI_MODEL: str = "MiniMax-M2.1"

    MAX_ITERATIONS: int = 10
    SCORE_THRESHOLD: float = 9.0
    MAX_TEST_SET_SIZE: int = 10
    PROMPT_VALIDATION_RETRIES: int = 1

    MAX_INPUT_LENGTH: int = 10000
    MAX_BUSINESS_KNOWLEDGE_LENGTH: int = 50000

    PROMPT_TEMPLATE_DIR: str = "app/features/prompt_generator/templates"

    LOG_LEVEL: str = "INFO"
    LOG_FILE: str = "logs/app.log"
    LOG_MAX_BYTES: int = 5 * 1024 * 1024
    LOG_BACKUP_COUNT: int = 3

    SESSION_TTL: int = 3600
    SESSION_CLEANUP_INTERVAL: int = 300


@lru_cache()
def get_settings() -> Settings:
    """返回配置单例。"""

    return Settings()


settings = get_settings()
