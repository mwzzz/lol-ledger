"""总览：押金、玩家数、今日经营汇总、最近流水。全部限定在当前商家。"""

from __future__ import annotations

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models import Player
from app.services import options
from app.services.options import thresholds
from app.services.records import list_deposit_records
from app.services.summary import operator_summary


def overview(session: Session, merchant_id: int, *, is_admin: bool = True) -> dict:
    low, high = thresholds(session, merchant_id)
    (
        total_deposit,
        positive_deposit,
        negative_deposit,
        negative_count,
        total_bonus,
    ) = session.execute(
        select(
            func.coalesce(func.sum(Player.deposit_cents), 0),
            func.coalesce(
                func.sum(
                    case((Player.deposit_cents > 0, Player.deposit_cents), else_=0)
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case((Player.deposit_cents < 0, Player.deposit_cents), else_=0)
                ),
                0,
            ),
            func.coalesce(
                func.sum(case((Player.deposit_cents < 0, 1), else_=0)),
                0,
            ),
            func.coalesce(func.sum(Player.bonus_cents), 0),
        ).where(
            Player.merchant_id == merchant_id,
            Player.deleted_at.is_(None),
        )
    ).one()
    total_deposit = int(total_deposit or 0)
    positive_deposit = int(positive_deposit or 0)
    negative_deposit = int(negative_deposit or 0)
    negative_count = int(negative_count or 0)
    total_bonus = int(total_bonus or 0)
    player_count = int(
        session.scalar(
            select(func.count())
            .select_from(Player)
            .where(
                Player.merchant_id == merchant_id,
                Player.deleted_at.is_(None),
            )
        )
        or 0
    )
    low_count = int(
        session.scalar(
            select(func.count())
            .select_from(Player)
            .where(
                Player.merchant_id == merchant_id,
                Player.deleted_at.is_(None),
                (Player.deposit_cents + Player.bonus_cents) < low,
            )
        )
        or 0
    )

    today = operator_summary(session, merchant_id)
    recent = list_deposit_records(session, merchant_id=merchant_id, page=1, page_size=10)

    today_totals = dict(today["totals"])
    if not is_admin:
        today_totals.pop("dividend_cents", None)

    data: dict = {
        "date": today["date_from"],
        "total_deposit_cents": total_deposit,
        "positive_deposit_cents": positive_deposit,
        "negative_deposit_cents": negative_deposit,
        "negative_player_count": negative_count,
        "total_bonus_cents": total_bonus,
        "player_count": player_count,
        "low_deposit_count": low_count,
        "deposit_low_cents": low,
        "deposit_high_cents": high,
        "website_url": options.website_url(session, merchant_id),
        "settle_mode_enabled": options.settle_mode_enabled(session, merchant_id),
        "today": today_totals,
        "today_operators": today["rows"] if is_admin else [],
        "recent_records": recent["items"],
    }
    if is_admin:
        data["dividend_mode"] = options.dividend_mode(session, merchant_id)
        data["dividend_rate_percent"] = options.dividend_rate(session, merchant_id)
        data["dividend_fixed_cents"] = options.dividend_fixed_cents(session, merchant_id)
    return data
