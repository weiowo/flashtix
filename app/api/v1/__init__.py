from fastapi import APIRouter

from app.api.v1 import ai, auth, events, orders, tickets, webhooks

api_router = APIRouter(prefix="/api/v1")
for module in (auth, events, orders, tickets, webhooks, ai):
    api_router.include_router(module.router)
