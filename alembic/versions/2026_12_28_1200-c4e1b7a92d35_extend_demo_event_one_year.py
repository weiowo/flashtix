"""extend demo event sales and dates by one year

資料 migration：線上示範活動 2026-12-31 停售，延長一年。
只比對線上那一筆活動的確切時間，其他資料庫（本機、CI、測試）不會有任何改動；不動價格、庫存、訂單。

Revision ID: c4e1b7a92d35
Revises: a346cfc4aafe
Create Date: 2026-12-28 12:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c4e1b7a92d35"
down_revision: str | Sequence[str] | None = "a346cfc4aafe"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TITLE = "FlashTix Demo Concert"
OLD_SALE_END, NEW_SALE_END = "2026-12-31 08:52:32.231459+00", "2027-12-31 08:52:32.231459+00"
OLD_START, NEW_START = "2027-01-01 08:52:32.231459+00", "2028-01-01 08:52:32.231459+00"
OLD_END, NEW_END = "2027-01-01 11:52:32.231459+00", "2028-01-01 11:52:32.231459+00"


def _move(sale_end: tuple[str, str], start: tuple[str, str], end: tuple[str, str]) -> None:
    """每個參數都是（原值, 新值）。先改票種再改活動，因為票種靠活動的原始時間來比對。"""
    op.execute(f"""
        UPDATE ticket_types AS t SET sale_ends_at = '{sale_end[1]}'
        FROM events AS e
        WHERE t.event_id = e.id AND e.title = '{TITLE}'
          AND e.starts_at = '{start[0]}' AND e.ends_at = '{end[0]}'
          AND t.sale_ends_at = '{sale_end[0]}'
    """)
    op.execute(f"""
        UPDATE events SET starts_at = '{start[1]}', ends_at = '{end[1]}', updated_at = now()
        WHERE title = '{TITLE}' AND starts_at = '{start[0]}' AND ends_at = '{end[0]}'
    """)


def upgrade() -> None:
    _move((OLD_SALE_END, NEW_SALE_END), (OLD_START, NEW_START), (OLD_END, NEW_END))


def downgrade() -> None:
    _move((NEW_SALE_END, OLD_SALE_END), (NEW_START, OLD_START), (NEW_END, OLD_END))
