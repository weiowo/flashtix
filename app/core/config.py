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


@lru_cache
def get_settings() -> Settings:
    return Settings()
