from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field, PostgresDsn, RedisDsn, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_JWT_SECRET = "dev-only-change-me-please-32bytes!"
_DEV_WEBHOOK_SECRET = "dev-webhook-secret"


def normalize_database_url(url: str) -> str:
    """把雲端供應商（如 Neon）給的 libpq 格式連線字串轉成 SQLAlchemy + asyncpg 能用的格式。

    Neon 給的是 postgresql://...?sslmode=require&channel_binding=require，直接用會出錯：
    - 沒有 +asyncpg → SQLAlchemy 會去找 psycopg2（我們沒裝）
    - asyncpg.connect() 不認得 sslmode / channel_binding 參數 → TypeError
    asyncpg 的對應參數叫 ssl（值同樣可以是 require / verify-full ...）；channel_binding 直接拿掉，
    連線仍然走 TLS + SCRAM 密碼驗證。
    """
    parts = urlsplit(url)
    scheme = parts.scheme
    if scheme in ("postgres", "postgresql"):
        scheme = "postgresql+asyncpg"
    query = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        if key == "sslmode":
            query.append(("ssl", value))
        elif key != "channel_binding":
            query.append((key, value))
    return urlunsplit((scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["local", "test", "production"] = "local"
    database_url: PostgresDsn
    # 目前程式還沒用到 Redis（限流用資料庫計數），所以不設定也能啟動；部署時不需要 Redis
    redis_url: RedisDsn | None = None
    db_echo: bool = False

    # --- 認證 ---
    # SecretStr：印出 settings 或寫進 log 時會顯示 '**********'，避免金鑰外洩
    jwt_secret: SecretStr = SecretStr(_DEV_JWT_SECRET)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    # --- 金流 Webhook ---
    payment_webhook_secret: SecretStr = SecretStr(_DEV_WEBHOOK_SECRET)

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
    llm_user_requests_per_day: int = 20  # 每個使用者每天最多呼叫幾次 AI（Agent 每一輪各算一次）

    # --- 前端 / Demo ---
    # 允許跨來源呼叫 API 的前端網址，逗號分隔，例如 "https://flashtix.vercel.app,http://localhost:3000"
    # 不設定 = 不開放任何跨來源請求（瀏覽器會擋），不會用 "*"
    cors_origins: str = ""
    # 開啟後，登入的使用者可以把「自己的 PENDING 訂單」模擬付款（走跟金流 webhook 同一條路徑）
    # 只給 Demo 網站用；預設關閉，正式金流環境絕對不要開
    demo_payments_enabled: bool = False
    # 每個 IP 每小時最多註冊幾個帳號（前端「一鍵試玩」會自動註冊訪客帳號，用來防腳本灌帳號）
    # 同一個 IP 可能是一整間教室 / 公司的 NAT，所以不要設太低
    register_per_ip_per_hour: int = 20
    # 每個 IP 每 15 分鐘最多嘗試登入幾次（成功、失敗都算），用來防暴力猜密碼
    login_per_ip_per_15_minutes: int = Field(default=30, ge=1)
    # API 前面有幾層「會附加 X-Forwarded-For」的可信任代理：用戶端 IP = 從右邊數第 N 個。
    # 0 = 沒有代理，完全不看這個 header。部署在代理後面一定要設，否則所有人會共用同一個額度；
    # 但也不能設得比實際多，否則會讀到用戶端自己填的（可偽造的）值
    trusted_proxy_count: int = Field(default=0, ge=0)

    # --- RAG ---
    embedding_model: str = "BAAI/bge-small-zh-v1.5"  # 中文 BGE，512 維，約 90 MB
    embedding_cache_dir: str | None = None  # 模型下載位置；Docker 內預先下載到 /app/models
    # 記憶體不夠時（例如 512 MB 的免費主機）可設 false：不載入模型，RAG 相關端點回 503，
    # 售票核心照常運作。實測模型載入後整個容器約 270 MB，免費方案預設開著即可。
    embeddings_enabled: bool = True

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: object) -> object:
        return normalize_database_url(value) if isinstance(value, str) else value

    @model_validator(mode="after")
    def _no_dev_secrets_in_production(self) -> "Settings":
        """正式環境忘了設金鑰 → 直接啟動失敗，比「用公開的預設值簽 JWT」安全得多。"""
        if self.app_env == "production":
            if self.jwt_secret.get_secret_value() == _DEV_JWT_SECRET:
                raise ValueError("JWT_SECRET must be set in production")
            if self.payment_webhook_secret.get_secret_value() == _DEV_WEBHOOK_SECRET:
                raise ValueError("PAYMENT_WEBHOOK_SECRET must be set in production")
        if "*" in self.cors_origin_list:
            # 我們用 Authorization header 帶 token；萬用字元會讓任何網站都能拿使用者的 token 打 API
            raise ValueError("CORS_ORIGINS must list explicit origins, not '*'")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
