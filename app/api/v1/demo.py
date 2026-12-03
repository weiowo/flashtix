from functools import lru_cache
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, model_validator

from app.core.rate_limit import SlidingWindowLimiter, client_ip
from app.services.simulation import MAX_BUYERS, MAX_TICKETS, run_flash_sale

router = APIRouter(prefix="/demo", tags=["demo"])


@lru_cache
def get_simulation_limiter() -> SlidingWindowLimiter:
    # 每個 IP 每分鐘最多 4 次：夠展示，又不會被拿來當壓力測試打資料庫
    return SlidingWindowLimiter(limit=4, window_seconds=60, message="模擬次數太多，請一分鐘後再試")


class FlashSaleIn(BaseModel):
    buyers: int = Field(default=200, ge=10, le=MAX_BUYERS)
    tickets: int = Field(default=20, ge=1, le=MAX_TICKETS)
    double_click: bool = False

    @model_validator(mode="after")
    def _more_buyers_than_tickets(self) -> "FlashSaleIn":
        if self.tickets >= self.buyers:
            raise ValueError("buyers must be greater than tickets")
        return self


class AttemptOut(BaseModel):
    buyer: int
    outcome: Literal["success", "sold_out", "replayed", "error"]
    start_ms: float
    end_ms: float


class FlashSaleOut(BaseModel):
    buyers: int
    tickets: int
    double_click: bool
    requests: int
    duration_ms: float
    counts: dict[str, int]
    # 以下三個數字來自模擬結束後「重新查資料庫」，不是程式自己的計數
    orders_created: int
    stock_left: int
    max_orders_per_buyer: int
    oversold: int
    attempts: list[AttemptOut]


@router.post(
    "/flash-sale",
    summary="搶票模擬：N 個買家同時搶 M 張票（真實交易、沙盒資料，跑完即刪除）",
)
async def flash_sale(
    data: FlashSaleIn,
    request: Request,
    limiter: Annotated[SlidingWindowLimiter, Depends(get_simulation_limiter)],
) -> FlashSaleOut:
    limiter.hit(client_ip(request))
    r = await run_flash_sale(
        buyers=data.buyers, tickets=data.tickets, double_click=data.double_click
    )
    return FlashSaleOut(
        buyers=r.buyers,
        tickets=r.tickets,
        double_click=r.double_click,
        requests=len(r.attempts),
        duration_ms=r.duration_ms,
        counts=r.counts,
        orders_created=r.orders_created,
        stock_left=r.stock_left,
        max_orders_per_buyer=r.max_orders_per_buyer,
        oversold=r.oversold,
        attempts=[AttemptOut(**a.__dict__) for a in r.attempts],
    )
