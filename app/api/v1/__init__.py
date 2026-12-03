from fastapi import APIRouter

from app.api.v1 import ai, auth, demo, events, orders, rag, tickets, webhooks

api_router = APIRouter(prefix="/api/v1")
for module in (auth, events, orders, tickets, webhooks, ai, rag, demo):
    api_router.include_router(module.router)
