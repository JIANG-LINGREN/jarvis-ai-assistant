from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JARVIS_", env_file=".env", extra="ignore")

    app_name: str = "JARVIS API"
    environment: str = "development"
    database_url: str = "postgresql+asyncpg://jarvis:jarvis@localhost:5432/jarvis"
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret: str = "change-me-in-production-please"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost"]
    rate_limit_login: int = 5
    rate_limit_chat: int = 30
    rate_limit_window_seconds: int = 60
    # demo 种子账号开关（scripts/seed.py 的 admin@acme.com 等公开已知凭据）：
    # 默认开启供开发/演示使用；生产部署（docker-compose.prod.yml / k8s configmap）
    # 必须显式设置 JARVIS_SEED_DEMO=false，不向库中落任何公开凭据。
    # 注意：字段名不带 jarvis_ 前缀——env_prefix 会叠加为 JARVIS_SEED_DEMO。
    seed_demo: bool = True

    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = "deepseek-chat"
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_model: str = "BAAI/bge-m3"

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_base_url and self.llm_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
