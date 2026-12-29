"""Campaign repository isolating parameterized MySQL queries (bridged until Phase 5 PostgreSQL ORM)."""

from typing import Any

from db import query_db

from ..core.errors import DatabaseUnavailableError

_BASE_CAMPAIGN_SELECT = """
    SELECT
        c.id,
        c.creator_id,
        u.username AS creator_username,
        c.title,
        c.description,
        c.goal_amount,
        c.current_amount,
        COALESCE(c.currency, 'INR') AS currency,
        c.status,
        c.is_active,
        COALESCE(c.risk_flagged, 0) AS risk_flagged,
        c.updated_at,
        (
            SELECT COUNT(*)
            FROM donations d
            WHERE d.campaign_id = c.id
              AND COALESCE(d.payment_status, 'paid') != 'refunded'
        ) AS donation_count
    FROM campaigns c
    JOIN users u ON u.id = c.creator_id
"""

_SORT_COLUMNS = {
    "newest": "c.id DESC",
    "funded": "c.current_amount DESC, c.id DESC",
    "goal": "c.goal_amount DESC, c.id DESC",
}


class CampaignRepository:
    """Data-access layer for campaigns. Routers and services never write raw SQL."""

    def list_public_campaigns(
        self,
        search: str = "",
        filter_by: str = "all",
        sort_by: str = "newest",
    ) -> list[dict[str, Any]]:
        """Fetch approved, active campaigns matching optional search, filter, and sort order."""
        clauses = ["c.status = 'approved'", "c.is_active = 1"]
        params: list[Any] = []

        cleaned_search = (search or "").strip()
        if cleaned_search:
            like_pattern = f"%{cleaned_search}%"
            clauses.append("(c.title LIKE %s OR c.description LIKE %s)")
            params.extend([like_pattern, like_pattern])

        if filter_by == "active":
            clauses.append("c.current_amount < c.goal_amount")
        elif filter_by == "funded":
            clauses.append("c.current_amount >= c.goal_amount")

        order_sql = _SORT_COLUMNS.get(sort_by, _SORT_COLUMNS["newest"])
        sql = f"{_BASE_CAMPAIGN_SELECT} WHERE {' AND '.join(clauses)} ORDER BY {order_sql}"

        try:
            rows = query_db(sql, tuple(params)) or []
            return [dict(row) for row in rows]
        except Exception as exc:
            raise DatabaseUnavailableError() from exc

    def get_campaign_by_id(self, campaign_id: int) -> dict[str, Any] | None:
        """Fetch one campaign row joined with its creator username, or None if missing."""
        sql = f"{_BASE_CAMPAIGN_SELECT} WHERE c.id = %s"
        try:
            row = query_db(sql, (campaign_id,), one=True)
            return dict(row) if row else None
        except Exception as exc:
            raise DatabaseUnavailableError() from exc

    def create_campaign(
        self,
        creator_id: int,
        title: str,
        description: str,
        goal_amount: float,
        currency: str = "INR",
    ) -> int:
        """Insert a new campaign in 'pending' status and return the inserted campaign ID."""
        sql = (
            "INSERT INTO campaigns (creator_id, title, description, goal_amount, currency, status) "
            "VALUES (%s, %s, %s, %s, %s, 'pending')"
        )
        try:
            new_id = query_db(
                sql,
                (creator_id, title, description, round(float(goal_amount), 2), currency),
                commit=True,
            )
            return int(new_id)
        except Exception as exc:
            raise DatabaseUnavailableError() from exc
