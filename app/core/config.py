from functools import lru_cache
from typing import Literal

from pydantic import PostgresDsn, RedisDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["local", "test", "production"] = "local"
    database_url: PostgresDsn
    redis_url: RedisDsn = RedisDsn("redis://localhost:6379/0")
    db_echo: bool = False

    # --- 認證 ---
    # SecretStr：印出 settings 或寫進 log 時會顯示 '**********'，避免金鑰外洩
    jwt_secret: SecretStr = SecretStr("dev-only-change-me-please-32bytes!")
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    # --- 金流 Webhook ---
    payment_webhook_secret: SecretStr = SecretStr("dev-webhook-secret")

    # --- 訂單 ---
    order_ttl_minutes: int = 10  # 未付款訂單保留多久
    expiry_scan_interval_seconds: int = 30  # 逾時釋放排程多久掃一次
    run_scheduler: bool = True  # 測試時關掉，改成手動呼叫

    # --- AI / LLM ---
    anthropic_api_key: SecretStr | None = None  # 沒設定時雲端模型不可用，API 會回友善錯誤
    llm_cloud_model: str = "claude-haiku-5-5"  # 想換 Opus：.env 設 LLM_CLOUD_MODEL=claude-opus-5-5
    # 地端模型（vLLM / Ollama 的 OpenAI 相容端點），例如 http://localhost:11434/v1；不設定就全走雲端
    llm_local_base_url: str | None = None
    llm_local_model: str = "qwen2.5:3b"
    llm_local_timeout_seconds: float = 8.0
    llm_cloud_timeout_seconds: float = 30.0
    llm_daily_budget_usd: float = 1.0  # 全站每日花費上限，超過就停用 AI 功能
    llm_user_requests_per_minute: int = 5  # 每個使用者每分鐘最多呼叫幾次 AI

    # --- RAG ---
    embedding_model: str = "BAAI/bge-small-zh-v1.5"  # 中文 BGE，512 維，約 90 MB
    embedding_cache_dir: str | None = None  # 模型下載位置；Docker 內預先下載到 /app/models


@lru_cache
def get_settings() -> Settings:
    return Settings()
