"""MCP Server 測試：直接在程式內呼叫 server 的 tool / resource（不經過 stdio）。"""

import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from app.db.models import UserRole
from app.mcp.server import build_server
from tests.fakes import FakeEmbedder
from tests.helpers import place_order, send_webhook


def _server():
    return build_server(embedder_factory=lambda: FakeEmbedder())


def _text(contents) -> str:
    return "".join(getattr(c, "text", None) or getattr(c, "content", "") for c in contents)


async def _read(server, uri: str):
    return json.loads(_text(await server.read_resource(uri)))


async def _call(server, name: str, args: dict):
    return await server.call_tool(name, args)


async def test_lists_read_only_tools_and_resources():
    server = _server()
    tools = {t.name: t for t in await server.list_tools()}
    assert set(tools) == {"search_event_faq", "draft_daily_ops_report"}
    assert all(t.annotations.read_only_hint for t in tools.values())
    uris = {str(r.uri) for r in await server.list_resources()}
    assert uris == {"flashtix://metrics/events", "flashtix://orders/anomalies"}


async def test_event_metrics_resource(client, make_user, make_event_on_sale):
    sale = await make_event_on_sale((10, "500", 4))
    buyer = await make_user()
    tt = sale.ticket_types[0].id
    paid = (await place_order(client, buyer.headers, sale.event.id, [(tt, 3)])).json()
    await place_order(client, (await make_user()).headers, sale.event.id, [(tt, 1)])  # 未付款
    await send_webhook(client, {"event_id": "e1", "order_id": paid["id"], "status": "succeeded"})

    [metrics] = await _read(_server(), "flashtix://metrics/events")

    assert metrics["capacity"] == 10
    assert metrics["tickets_issued"] == 3
    assert metrics["sell_through"] == 0.3
    assert (metrics["paid_orders"], metrics["pending_orders"]) == (1, 1)
    assert metrics["revenue"] == "1500.00"


async def test_anomalies_flag_high_velocity_users_without_emails(
    client, make_user, make_event_on_sale
):
    sale = await make_event_on_sale(
        (100, "100", 1), (100, "100", 1), (100, "100", 1), (100, "100", 1), (100, "100", 1)
    )
    scalper = await make_user()
    for tt in sale.ticket_types:  # 5 個票種各下 1 張 → 一小時內 5 筆
        await place_order(client, scalper.headers, sale.event.id, [(tt.id, 1)])

    anomalies = await _read(_server(), "flashtix://orders/anomalies")

    assert anomalies["high_velocity_users"] == [{"user_id": scalper.id, "orders_last_hour": 5}]
    assert "@" not in json.dumps(anomalies)  # 沒有任何 email


async def test_search_event_faq_tool(client, make_user):
    org = await make_user(UserRole.ORGANIZER)
    event_id = (
        await client.post(
            "/api/v1/events",
            json={
                "title": "Live",
                "policy_text": "退票政策：活動 7 天前可退票。入場規定：請出示 QR Code。",
                "starts_at": "2030-04-01T19:00:00+08:00",
                "ends_at": "2030-04-01T22:00:00+08:00",
            },
            headers=org.headers,
        )
    ).json()["id"]
    from app.db.models import Event, EventStatus
    from app.db.session import SessionLocal

    async with SessionLocal() as db:
        (await db.get(Event, event_id)).status = EventStatus.PUBLISHED
        await db.commit()

    result = await _call(_server(), "search_event_faq", {"event_id": event_id, "question": "退票"})

    assert not result.is_error
    assert "退票政策" in _text(result.content)


async def test_search_event_faq_rejects_unknown_event():
    with pytest.raises(ToolError, match="event 999 not found"):
        await _call(_server(), "search_event_faq", {"event_id": 999, "question": "退票"})


async def test_daily_report_tool(client, make_user, make_event_on_sale):
    sale = await make_event_on_sale((10, "800", 4))
    buyer = await make_user()
    order = (
        await place_order(client, buyer.headers, sale.event.id, [(sale.ticket_types[0].id, 2)])
    ).json()
    await send_webhook(client, {"event_id": "e2", "order_id": order["id"], "status": "succeeded"})

    result = await _call(_server(), "draft_daily_ops_report", {})

    report = _text(result.content)
    assert report.startswith("# FlashTix 營運日報")
    assert "新訂單：1，其中已付款 1" in report
    assert "NT$ 1600.00" in report
