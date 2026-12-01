from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.ai.embeddings import EMBEDDING_DIM
from app.db.base import Base

# ---------------------------------------------------------------------------
# 狀態列舉：Python 端用 StrEnum 保證型別安全；資料庫端存成字串 + CHECK 約束（不用原生 ENUM）
# ---------------------------------------------------------------------------


class UserRole(StrEnum):
    USER = "USER"
    ORGANIZER = "ORGANIZER"
    STAFF = "STAFF"
    ADMIN = "ADMIN"


class EventStatus(StrEnum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    ENDED = "ENDED"


class OrderStatus(StrEnum):
    PENDING = "PENDING"
    PAID = "PAID"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"
    REFUNDED = "REFUNDED"


class TicketStatus(StrEnum):
    UNUSED = "UNUSED"
    USED = "USED"
    VOID = "VOID"


class PaymentEventStatus(StrEnum):
    PROCESSED = "PROCESSED"  # 正常處理：訂單轉 PAID
    IGNORED = "IGNORED"  # 訂單已是終態（例如重複付款通知）
    NEEDS_REFUND = "NEEDS_REFUND"  # 訂單已逾時卻收到付款 → 需人工退款


def str_enum(enum_cls: type[StrEnum], name: str) -> Enum:
    """存成 VARCHAR + CHECK 約束，而非 PostgreSQL 原生 ENUM（方便日後新增狀態）。"""
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda e: [m.value for m in e],
    )


Money = Numeric(12, 2)  # 金額一律用精確的十進位數，絕不用 Float


def created_at_column() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# ---------------------------------------------------------------------------
# 資料表
# ---------------------------------------------------------------------------


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[UserRole] = mapped_column(
        str_enum(UserRole, "user_role"), server_default=UserRole.USER.value
    )
    created_at: Mapped[datetime] = created_at_column()


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (CheckConstraint("ends_at > starts_at", name="ends_after_starts"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    organizer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    policy_text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[EventStatus] = mapped_column(
        str_enum(EventStatus, "event_status"), server_default=EventStatus.DRAFT.value
    )
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),  # 建立時：填入現在時間
        onupdate=func.now(),  # 透過 ORM 修改時自動更新（Python 端；直接下 SQL 不會觸發）
        nullable=False,
    )


class TicketType(Base):
    __tablename__ = "ticket_types"
    __table_args__ = (
        # 防超賣的最後一道防線：任何寫入路徑都不能讓庫存變成負數
        CheckConstraint("available_quantity >= 0", name="available_non_negative"),
        CheckConstraint("available_quantity <= total_quantity", name="available_le_total"),
        CheckConstraint("price >= 0", name="price_non_negative"),
        CheckConstraint("max_per_user > 0", name="max_per_user_positive"),
        CheckConstraint("sale_ends_at > sale_starts_at", name="sale_ends_after_starts"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    price: Mapped[Decimal] = mapped_column(Money)
    total_quantity: Mapped[int] = mapped_column(Integer)
    available_quantity: Mapped[int] = mapped_column(Integer)
    max_per_user: Mapped[int] = mapped_column(Integer, server_default=text("4"))
    sale_starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sale_ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        # 冪等鍵只在「同一個使用者」範圍內唯一，避免不同使用者互相干擾或探測
        UniqueConstraint("user_id", "idempotency_key"),
        CheckConstraint("total_amount >= 0", name="total_non_negative"),
        # Partial index：只收錄 PENDING 訂單，給逾時釋放排程使用
        Index(
            "ix_orders_pending_expires_at",
            "expires_at",
            postgresql_where=text("status = 'PENDING'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(64))
    total_amount: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[OrderStatus] = mapped_column(
        str_enum(OrderStatus, "order_status"), server_default=OrderStatus.PENDING.value
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()

    # lazy="raise"：禁止「不小心」觸發隱藏查詢（async 下會直接出錯），要用時必須明確 selectinload
    items: Mapped[list["OrderItem"]] = relationship(lazy="raise", order_by="OrderItem.id")


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_non_negative"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    ticket_type_id: Mapped[int] = mapped_column(ForeignKey("ticket_types.id"), index=True)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Money)  # 下單當下的價格快照


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ticket_code: Mapped[str] = mapped_column(String(32), unique=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    ticket_type_id: Mapped[int] = mapped_column(ForeignKey("ticket_types.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[TicketStatus] = mapped_column(
        str_enum(TicketStatus, "ticket_status"), server_default=TicketStatus.UNUSED.value
    )
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class PaymentEvent(Base):
    __tablename__ = "payment_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # Unique：同一個金流事件重送時，INSERT 會撞約束 → 資料庫層級去重
    external_event_id: Mapped[str] = mapped_column(String(128), unique=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"), index=True)
    payload_hash: Mapped[str] = mapped_column(String(64))  # SHA-256 hex
    status: Mapped[PaymentEventStatus] = mapped_column(
        str_enum(PaymentEventStatus, "payment_event_status")
    )
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))  # None = 系統排程
    action: Mapped[str] = mapped_column(String(64))
    target_type: Mapped[str] = mapped_column(String(32))
    target_id: Mapped[str] = mapped_column(String(64))
    diff_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    request_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = created_at_column()

    __table_args__ = (Index("ix_audit_logs_target", "target_type", "target_id"),)


class LLMCall(Base):
    """LLMOps：每一次 LLM 呼叫（含被護欄擋下、失敗、降級）一筆。只存指標，絕不存 prompt 原文。"""

    __tablename__ = "llm_calls"
    __table_args__ = (
        Index("ix_llm_calls_user_created", "user_id", "created_at"),  # 每人每分鐘限流
        Index("ix_llm_calls_created_at", "created_at"),  # 每日預算加總、儀表板
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    request_id: Mapped[str | None] = mapped_column(String(64))
    task: Mapped[str] = mapped_column(String(32))  # 例如 classify / rag_answer / agent
    route: Mapped[str] = mapped_column(String(16))  # local / cloud / none（被擋下）
    model_name: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(16))  # ok / error / blocked / refused
    prompt_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    completion_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    ttft_ms: Mapped[float | None] = mapped_column(Numeric(10, 1))
    total_latency_ms: Mapped[float | None] = mapped_column(Numeric(10, 1))
    estimated_cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default=text("0"))
    guardrail_triggered: Mapped[str | None] = mapped_column(String(64))
    fallback_used: Mapped[bool] = mapped_column(server_default=text("false"))
    error: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = created_at_column()


class DocumentChunk(Base):
    """RAG：活動政策文字切成小段，每段存一個向量。"""

    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("event_id", "chunk_index"),
        # HNSW：近似最近鄰索引，向量多時不用跟每一筆算距離；cosine 距離配 BGE 的 normalized 向量
        Index(
            "ix_document_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    chunk_index: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
    created_at: Mapped[datetime] = created_at_column()
