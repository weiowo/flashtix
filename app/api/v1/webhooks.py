from typing import Annotated

from fastapi import APIRouter, Header, Request
from pydantic import ValidationError

from app.api.deps import DB
from app.core.errors import UnprocessableError
from app.schemas import PaymentWebhookIn
from app.services.payments import handle_payment_webhook, verify_signature

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post("/payment")
async def payment_webhook(
    request: Request,
    db: DB,
    signature: Annotated[str | None, Header(alias="X-Signature")] = None,
) -> dict[str, str]:
    # 必須用「原始 bytes」驗簽：先 parse 成 JSON 再序列化，空白／順序一變簽章就對不上
    raw_body = await request.body()
    verify_signature(raw_body, signature)  # 驗簽在 parse 之前：未授權的請求不做任何處理

    try:
        payload = PaymentWebhookIn.model_validate_json(raw_body)
    except ValidationError as exc:
        raise UnprocessableError("invalid webhook payload") from exc

    outcome = await handle_payment_webhook(db, payload=payload, raw_body=raw_body)
    # 重複事件也回 2xx：告訴金流商「收到了，別再重送」
    return {"result": "duplicate" if outcome is None else outcome.value}
