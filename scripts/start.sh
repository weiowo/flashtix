#!/bin/sh
# 容器啟動指令：先跑 migration，再啟動 API。
#
# 為什麼不用 Render 的 pre-deploy command？免費方案不提供（只開放給付費服務），
# 所以在啟動時跑。免費方案只有單一實例，不會有兩個容器同時跑 migration 互搶。
# alembic upgrade head 是冪等的：已經是最新版本時什麼都不做，冷啟動只多花約 1 秒。
#
# PORT：Render 會注入 PORT 環境變數，服務必須聽這個 port；本機沒有時用 8000。
set -e

if [ "${RUN_MIGRATIONS_ON_START:-true}" = "true" ]; then
    alembic upgrade head
fi

# exec：讓 uvicorn 取代 shell 成為 PID 1，才收得到 SIGTERM、能優雅關閉（收掉排程與連線池）
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
