"""FlashTix MCP Server：讓外部 AI client（Claude Desktop、Claude Code、IDE）直接查營運資料。

MCP（Model Context Protocol）是讓 AI 應用連接外部資料與工具的標準協定。
寫一次 server，任何支援 MCP 的 client 都能用，不必為每個 AI 產品各寫一套整合。

暴露的內容（全部唯讀、只有彙總數字與 id，不含 email 等個資）：
  Resources（資料，client 可以讀）
    flashtix://metrics/events     各活動銷售指標
    flashtix://orders/anomalies   近 24 小時異常訂單摘要
  Tools（動作，AI 可以呼叫）
    search_event_faq              用 RAG 搜尋某活動的政策
    draft_daily_ops_report        產生營運日報草稿

啟動：
  uv run python -m app.mcp.server                       # stdio（給 Claude Desktop / Claude Code）
  uv run python -m app.mcp.server --transport sse       # SSE，只綁 127.0.0.1

安全：MCP 直接讀資料庫，是給「內部營運人員」在自己電腦上用的工具。
SSE 預設只聽 127.0.0.1；若要對外開放，必須先加上驗證（本專案沒有做）。
"""

import argparse
import json
import logging
import sys
from collections.abc import Callable
from datetime import date, datetime

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from app.ai.embeddings import Embedder, get_embedder
from app.ai.rag import retrieve
from app.db.models import Event, EventStatus
from app.db.session import SessionLocal
from app.services.analytics import (
    TAIPEI,
    daily_report,
    event_metrics,
    order_anomalies,
    render_daily_report,
)

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True)


def build_server(embedder_factory: Callable[[], Embedder] = get_embedder) -> MCPServer:
    server = MCPServer(
        name="flashtix",
        title="FlashTix 營運資料",
        instructions=(
            "FlashTix 票務平台的營運資料（唯讀）。"
            "要看銷售狀況讀 flashtix://metrics/events；要看異常讀 flashtix://orders/anomalies；"
            "回答活動規定問題用 search_event_faq；寫日報用 draft_daily_ops_report。"
        ),
    )

    @server.resource(
        "flashtix://metrics/events",
        name="event_metrics",
        description="每個活動的容量、已出票、售出率、付款／待付款訂單數、營收、已核銷人數",
        mime_type="application/json",
    )
    async def metrics_resource() -> str:
        async with SessionLocal() as db:
            return json.dumps(await event_metrics(db), ensure_ascii=False, indent=2)

    @server.resource(
        "flashtix://orders/anomalies",
        name="order_anomalies",
        description="近 24 小時：待人工退款的付款、逾時訂單數、被忽略的付款事件、高頻下單帳號",
        mime_type="application/json",
    )
    async def anomalies_resource() -> str:
        async with SessionLocal() as db:
            return json.dumps(await order_anomalies(db), ensure_ascii=False, indent=2)

    @server.tool(
        description="搜尋某個活動的政策（退票、入場、場館規定），回傳最相關的段落與分數。",
        annotations=READ_ONLY,
    )
    async def search_event_faq(event_id: int, question: str) -> list[dict]:
        if not question.strip() or len(question) > 200:
            raise ToolError("question must be 1-200 characters")
        async with SessionLocal() as db:
            event = await db.get(Event, event_id)
            if event is None or event.status == EventStatus.DRAFT:
                # ToolError：預期中的錯誤，client 會收到 isError 的結果（而不是伺服器崩潰）
                raise ToolError(f"event {event_id} not found")
            chunks = await retrieve(
                db, event_id=event_id, query=question, embedder=embedder_factory()
            )
        return [
            {"source": i, "score": c.score, "content": c.content} for i, c in enumerate(chunks, 1)
        ]

    @server.tool(
        description="產生某一天（台北時間，格式 YYYY-MM-DD，預設今天）的營運日報 Markdown 草稿。",
        annotations=READ_ONLY,
    )
    async def draft_daily_ops_report(day: str | None = None) -> str:
        target = date.fromisoformat(day) if day else datetime.now(TAIPEI).date()
        async with SessionLocal() as db:
            report = await daily_report(db, target)
            anomalies = await order_anomalies(db)
        return render_daily_report(report, anomalies)

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="FlashTix MCP server")
    parser.add_argument("--transport", choices=["stdio", "sse", "streamable-http"], default="stdio")
    parser.add_argument("--port", type=int, default=8100)
    args = parser.parse_args()

    # stdio 模式下 stdout 是 MCP 協定的通道：任何 print 都會弄壞協定，所以 log 一律寫 stderr
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    server = build_server()
    if args.transport == "stdio":
        server.run("stdio")
    else:
        server.run(args.transport, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
