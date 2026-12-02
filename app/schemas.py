"""API 的請求／回應格式（Pydantic）。與 DB model 分開：API 對外長相可以和資料表不同。"""

from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.db.models import EventStatus, OrderStatus, TicketStatus, UserRole

PositiveInt = Annotated[int, Field(gt=0)]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)  # 允許直接從 SQLAlchemy 物件轉換


# ---------------- Auth ----------------


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(ORMModel):
    id: int
    email: str
    role: UserRole
    created_at: datetime


# ---------------- Events ----------------


class EventCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    policy_text: str | None = None
    starts_at: AwareDatetime  # 強制帶時區，避免「台灣時間 vs UTC」混淆
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def _check_range(self) -> "EventCreate":
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        return self


class EventUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    policy_text: str | None = None


class EventOut(ORMModel):
    id: int
    organizer_id: int
    title: str
    description: str | None
    policy_text: str | None
    status: EventStatus
    starts_at: datetime
    ends_at: datetime


class TicketTypeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    total_quantity: PositiveInt
    max_per_user: PositiveInt = 4
    sale_starts_at: AwareDatetime
    sale_ends_at: AwareDatetime

    @model_validator(mode="after")
    def _check_range(self) -> "TicketTypeCreate":
        if self.sale_ends_at <= self.sale_starts_at:
            raise ValueError("sale_ends_at must be after sale_starts_at")
        return self


class TicketTypeOut(ORMModel):
    id: int
    event_id: int
    name: str
    price: Decimal
    total_quantity: int
    available_quantity: int
    max_per_user: int
    sale_starts_at: datetime
    sale_ends_at: datetime


# ---------------- Orders ----------------


class OrderItemIn(BaseModel):
    ticket_type_id: int
    quantity: PositiveInt


class OrderCreate(BaseModel):
    event_id: int
    items: list[OrderItemIn] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def _no_duplicate_ticket_types(self) -> "OrderCreate":
        ids = [i.ticket_type_id for i in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate ticket_type_id in items")
        return self


class OrderItemOut(ORMModel):
    ticket_type_id: int
    quantity: int
    unit_price: Decimal


class OrderOut(ORMModel):
    id: int
    event_id: int
    status: OrderStatus
    total_amount: Decimal
    expires_at: datetime
    created_at: datetime
    items: list[OrderItemOut]


# ---------------- Tickets ----------------


class TicketOut(ORMModel):
    ticket_code: str
    ticket_type_id: int
    status: TicketStatus
    used_at: datetime | None


class VerifyOut(BaseModel):
    ticket_code: str
    status: TicketStatus
    used_at: datetime


# ---------------- Webhook ----------------


class PaymentWebhookIn(BaseModel):
    event_id: str = Field(min_length=1, max_length=128)  # 金流商的事件 ID，用來去重
    order_id: int
    status: str  # 例如 "succeeded"
    amount: Decimal | None = None


class DemoPaymentOut(BaseModel):
    result: str  # PROCESSED / IGNORED / NEEDS_REFUND / duplicate（與 webhook 回應相同）
    order: OrderOut
