"""荣誉榜业务：动态回放有效清包局胜负，计算自定义排位分（如极光分）与 5 档马匹徽章。

口径约定：
- 仅统计未撤回清包局（mode='settle' AND voided_at IS NULL）中 side IN ('win', 'loss') 的记录；
  包含 skip_tea=1 仅清包局与免茶水玩家，自动排除发包玩家（side=''）与普通开局（mode='normal'）。
- 排除已删除（deleted_at IS NOT NULL）与黑名单（is_blacklisted=1）玩家。
- 积分由有效对局按 (played_at ASC, session_id ASC) 实时回放重算，撤回或恢复场次自动同步。
- 绝不向玩家端或公开接口返回押金余额、备注、专属茶水、免茶水等敏感信息。
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.defaults import JIGUANG_MERCHANT_NAME
from app.deps import Actor
from app.errors import AppError
from app.models import GameSession, HonorConfig, Merchant, Player, SessionPlayer, User
from app.serializers import user_brief
from app.services.audit import write_audit
from app.timeutil import bound_end_text, bound_start_text, now_cn, now_text

TIER_ORDER: tuple[str, ...] = ("unicorn", "top", "middle", "low", "niuma")

TIER_META: dict[str, dict[str, str]] = {
    "unicorn": {
        "key": "unicorn",
        "label": "独角马",
        "icon": "/horse-icons/unicorn.png",
        "color": "#a855f7",
    },
    "top": {
        "key": "top",
        "label": "上等马",
        "icon": "/horse-icons/top-horse.png",
        "color": "#f59e0b",
    },
    "middle": {
        "key": "middle",
        "label": "中等马",
        "icon": "/horse-icons/middle-horse.png",
        "color": "#3b82f6",
    },
    "low": {
        "key": "low",
        "label": "下等马",
        "icon": "/horse-icons/low-horse.png",
        "color": "#64748b",
    },
    "niuma": {
        "key": "niuma",
        "label": "牛马",
        "icon": "/horse-icons/niu-ma.png",
        "color": "#b45309",
    },
    "unranked": {
        "key": "unranked",
        "label": "定级中",
        "icon": "",
        "color": "#94a3b8",
    },
}

DEFAULT_CONFIG: dict = {
    "enabled": False,
    "public_enabled": False,
    "score_name": "",
    "base_score": 1000,
    "win_delta": 25,
    "loss_delta": 20,
    "floor_enabled": True,
    "min_score": 0,
    "min_games": 5,
    "unicorn_min": 1250,
    "top_min": 1100,
    "middle_min": 950,
    "low_min": 850,
    "season_start_date": "",
}

VALID_PERIODS = {"season", "all", "month", "week", "30d", "custom"}
VALID_SORTS = {"score", "net_wins", "win_rate"}


def _default_score_name(merchant_name: str) -> str:
    if (merchant_name or "").strip() == JIGUANG_MERCHANT_NAME:
        return "极光分"
    return "荣耀分"


def _parse_optional_day(raw: str | None) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    if len(text) != 10:
        raise AppError("日期格式不正确，应为 YYYY-MM-DD")
    try:
        date.fromisoformat(text)
    except ValueError as exc:
        raise AppError("日期格式不正确，应为 YYYY-MM-DD") from exc
    return text


def _effective_config(session: Session, merchant_id: int) -> tuple[Merchant, HonorConfig | None, dict]:
    merchant = session.get(Merchant, merchant_id)
    if merchant is None:
        raise AppError("商家不存在")
    row = session.get(HonorConfig, merchant_id)
    if row is None:
        cfg = dict(DEFAULT_CONFIG)
        cfg["score_name_custom"] = ""
        cfg["score_name"] = _default_score_name(merchant.name)
        cfg["updated_by"] = None
        cfg["updated_at"] = None
    else:
        custom_name = (row.score_name or "").strip()
        updater = session.get(User, int(row.updated_by)) if row.updated_by else None
        cfg = {
            "enabled": bool(row.enabled),
            "public_enabled": bool(row.public_enabled),
            "score_name_custom": custom_name,
            "score_name": custom_name or _default_score_name(merchant.name),
            "base_score": int(row.base_score),
            "win_delta": int(row.win_delta),
            "loss_delta": int(row.loss_delta),
            "floor_enabled": bool(row.floor_enabled),
            "min_score": int(row.min_score),
            "min_games": int(row.min_games),
            "unicorn_min": int(row.unicorn_min),
            "top_min": int(row.top_min),
            "middle_min": int(row.middle_min),
            "low_min": int(row.low_min),
            "season_start_date": (row.season_start_date or "").strip(),
            "updated_by": user_brief(updater),
            "updated_at": row.updated_at or None,
        }
    return merchant, row, cfg


def _build_tiers(cfg: dict) -> list[dict]:
    u = int(cfg["unicorn_min"])
    t = int(cfg["top_min"])
    m = int(cfg["middle_min"])
    l = int(cfg["low_min"])
    return [
        {**TIER_META["unicorn"], "min_score": u, "max_score": None, "range_text": f"≥ {u}"},
        {**TIER_META["top"], "min_score": t, "max_score": u - 1, "range_text": f"{t} ~ {u - 1}"},
        {**TIER_META["middle"], "min_score": m, "max_score": t - 1, "range_text": f"{m} ~ {t - 1}"},
        {**TIER_META["low"], "min_score": l, "max_score": m - 1, "range_text": f"{l} ~ {m - 1}"},
        {**TIER_META["niuma"], "min_score": None, "max_score": l - 1, "range_text": f"< {l}"},
    ]


def _classify_score(score: int, cfg: dict) -> str:
    if score >= int(cfg["unicorn_min"]):
        return "unicorn"
    if score >= int(cfg["top_min"]):
        return "top"
    if score >= int(cfg["middle_min"]):
        return "middle"
    if score >= int(cfg["low_min"]):
        return "low"
    return "niuma"


def _resolve_period_bounds(
    period: str,
    cfg: dict,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
) -> tuple[str, str, str | None, str | None]:
    p = (period or "season").strip().lower()
    if p not in VALID_PERIODS:
        p = "season"

    today = now_cn().date()
    season_start = (cfg.get("season_start_date") or "").strip()

    if p == "custom":
        start_day = _parse_optional_day(date_from)
        end_day = _parse_optional_day(date_to)
        if start_day and end_day and start_day > end_day:
            raise AppError("开始日期不能晚于结束日期")
        start_bound = bound_start_text(start_day) if start_day else None
        end_bound = bound_end_text(end_day) if end_day else None
        label = (
            f"{start_day or '不限'} ~ {end_day or '至今'}"
            if (start_day or end_day)
            else "全部历史"
        )
        return "custom", label, start_bound, end_bound

    if p == "season":
        if season_start:
            return (
                "season",
                f"当前赛季（{season_start} 起）",
                bound_start_text(season_start),
                None,
            )
        return "all", "全部历史", None, None

    if p == "all":
        return "all", "全部历史", None, None

    if p == "month":
        start_day = today.replace(day=1).isoformat()
        return "month", f"本月（{start_day} 起）", bound_start_text(start_day), None

    if p == "week":
        start_day = (today - timedelta(days=today.weekday())).isoformat()
        return "week", f"本周（{start_day} 起）", bound_start_text(start_day), None

    # 30d
    start_day = (today - timedelta(days=29)).isoformat()
    return "30d", f"近 30 天（{start_day} 起）", bound_start_text(start_day), None


def _sort_key(sort_by: str):
    if sort_by == "net_wins":
        return lambda r: (-r["net_wins"], -r["score"], -r["win_rate"], -r["wins"], -r["games"], r["game_id"])
    if sort_by == "win_rate":
        return lambda r: (-r["win_rate"], -r["wins"], -r["net_wins"], -r["score"], -r["games"], r["game_id"])
    return lambda r: (-r["score"], -r["win_rate"], -r["wins"], -r["games"], r["game_id"])


def _compute_board(
    session: Session,
    merchant_id: int,
    cfg: dict,
    *,
    period: str = "season",
    date_from: str | None = None,
    date_to: str | None = None,
    sort_by: str = "score",
    tier_filter: str = "",
    q: str = "",
) -> dict:
    resolved_period, period_label, start_bound, end_bound = _resolve_period_bounds(
        period, cfg, date_from=date_from, date_to=date_to
    )
    sort_key_name = (sort_by or "score").strip().lower()
    if sort_key_name not in VALID_SORTS:
        sort_key_name = "score"

    stmt = (
        select(
            GameSession.id,
            GameSession.played_at,
            SessionPlayer.player_id,
            SessionPlayer.side,
            Player.game_id,
        )
        .join(SessionPlayer, SessionPlayer.session_id == GameSession.id)
        .join(Player, Player.id == SessionPlayer.player_id)
        .where(
            GameSession.merchant_id == merchant_id,
            GameSession.mode == "settle",
            GameSession.voided_at.is_(None),
            SessionPlayer.side.in_(("win", "loss")),
            Player.merchant_id == merchant_id,
            Player.deleted_at.is_(None),
            Player.is_blacklisted.is_(False),
        )
        .order_by(GameSession.played_at.asc(), GameSession.id.asc(), SessionPlayer.id.asc())
    )
    if start_bound is not None:
        stmt = stmt.where(GameSession.played_at >= start_bound)
    if end_bound is not None:
        stmt = stmt.where(GameSession.played_at <= end_bound)

    raw_rows = session.execute(stmt).all()

    base_score = int(cfg["base_score"])
    win_delta = int(cfg["win_delta"])
    loss_delta = int(cfg["loss_delta"])
    floor_enabled = bool(cfg["floor_enabled"])
    min_score = int(cfg["min_score"])
    min_games = int(cfg["min_games"])

    stats: dict[int, dict] = {}
    session_ids: set[int] = set()

    for sess_id, played_at, pid, side, game_id in raw_rows:
        session_ids.add(int(sess_id))
        rec = stats.get(int(pid))
        if rec is None:
            rec = {
                "player_id": int(pid),
                "game_id": str(game_id),
                "score": base_score,
                "wins": 0,
                "losses": 0,
                "current_streak": 0,
                "max_win_streak": 0,
                "last_played_at": "",
            }
            stats[int(pid)] = rec
        if side == "win":
            rec["score"] += win_delta
            rec["wins"] += 1
            rec["current_streak"] = rec["current_streak"] + 1 if rec["current_streak"] >= 0 else 1
            if rec["current_streak"] > rec["max_win_streak"]:
                rec["max_win_streak"] = rec["current_streak"]
        else:
            next_score = rec["score"] - loss_delta
            if floor_enabled and next_score < min_score:
                next_score = min_score
            rec["score"] = next_score
            rec["losses"] += 1
            rec["current_streak"] = rec["current_streak"] - 1 if rec["current_streak"] <= 0 else -1
        rec["last_played_at"] = str(played_at or "")

    ranked_all: list[dict] = []
    unranked_all: list[dict] = []
    tier_counts: dict[str, int] = {k: 0 for k in TIER_ORDER}
    tier_counts["unranked"] = 0

    for rec in stats.values():
        games = rec["wins"] + rec["losses"]
        net_wins = rec["wins"] - rec["losses"]
        win_rate = round(rec["wins"] * 100.0 / games, 1) if games > 0 else 0.0
        provisional_tier = _classify_score(rec["score"], cfg)
        is_ranked = games >= min_games
        tier_key = provisional_tier if is_ranked else "unranked"
        tier_meta = TIER_META[tier_key]
        prov_meta = TIER_META[provisional_tier]

        item = {
            "rank": None,
            "player_id": rec["player_id"],
            "game_id": rec["game_id"],
            "score": int(rec["score"]),
            "wins": int(rec["wins"]),
            "losses": int(rec["losses"]),
            "games": int(games),
            "net_wins": int(net_wins),
            "win_rate": win_rate,
            "is_ranked": is_ranked,
            "min_games": min_games,
            "tier": tier_key,
            "tier_label": tier_meta["label"],
            "tier_icon": tier_meta["icon"],
            "tier_color": tier_meta["color"],
            "provisional_tier": provisional_tier,
            "provisional_tier_label": prov_meta["label"],
            "provisional_tier_icon": prov_meta["icon"],
            "current_streak": int(rec["current_streak"]),
            "max_win_streak": int(rec["max_win_streak"]),
            "last_played_at": rec["last_played_at"],
        }
        tier_counts[tier_key] += 1
        if is_ranked:
            ranked_all.append(item)
        else:
            unranked_all.append(item)

    sorter = _sort_key(sort_key_name)
    ranked_all.sort(key=sorter)
    for idx, item in enumerate(ranked_all, start=1):
        item["rank"] = idx

    unranked_all.sort(key=sorter)

    # 先按全量赋予 rank，再做搜索与档位过滤，确保搜索后名次仍是真实榜单名次
    kw = (q or "").strip().lower()
    tier_f = (tier_filter or "").strip().lower()

    filtered_ranked = ranked_all
    filtered_unranked = unranked_all
    if tier_f in TIER_ORDER:
        filtered_ranked = [item for item in ranked_all if item["tier"] == tier_f]
        filtered_unranked = []
    elif tier_f == "unranked":
        filtered_ranked = []
        filtered_unranked = unranked_all

    if kw:
        filtered_ranked = [item for item in filtered_ranked if kw in item["game_id"].lower()]
        filtered_unranked = [item for item in filtered_unranked if kw in item["game_id"].lower()]

    return {
        "period": resolved_period,
        "period_label": period_label,
        "date_from": start_bound[:10] if start_bound else None,
        "date_to": end_bound[:10] if end_bound else None,
        "sort": sort_key_name,
        "total_sessions": len(session_ids),
        "total_ranked": len(ranked_all),
        "total_unranked": len(unranked_all),
        "total_players": len(ranked_all) + len(unranked_all),
        "tier_counts": tier_counts,
        "tiers": _build_tiers(cfg),
        "items": filtered_ranked,
        "unranked_items": filtered_unranked,
        "_ranked_by_pid": {int(item["player_id"]): item for item in ranked_all},
        "_unranked_by_pid": {int(item["player_id"]): item for item in unranked_all},
    }


def _strip_internal(board: dict) -> dict:
    return {k: v for k, v in board.items() if not k.startswith("_")}


def _strip_player_ids_if_public(board: dict) -> dict:
    """公开榜单不需要暴露内部 player_id，只保留对外展示字段。"""
    def _clean_item(item: dict) -> dict:
        return {k: v for k, v in item.items() if k != "player_id"}

    out = _strip_internal(board)
    out["items"] = [_clean_item(i) for i in out["items"]]
    out["unranked_items"] = [_clean_item(i) for i in out["unranked_items"]]
    return out


def get_overview(
    session: Session,
    merchant_id: int,
    *,
    period: str = "season",
    date_from: str | None = None,
    date_to: str | None = None,
    sort_by: str = "score",
    tier: str = "",
    q: str = "",
) -> dict:
    merchant, _row, cfg = _effective_config(session, merchant_id)
    board = _compute_board(
        session,
        merchant_id,
        cfg,
        period=period,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        tier_filter=tier,
        q=q,
    )
    return {
        "merchant_name": merchant.name,
        "config": cfg,
        **_strip_internal(board),
    }


def get_config(session: Session, merchant_id: int) -> dict:
    _merchant, _row, cfg = _effective_config(session, merchant_id)
    return cfg


def update_config(
    session: Session,
    actor: Actor,
    *,
    fields_set: set[str],
    payload: dict,
    ip: str = "",
) -> dict:
    merchant, row, cur = _effective_config(session, actor.merchant_id)
    now = now_text()
    if row is None:
        row = HonorConfig(
            merchant_id=actor.merchant_id,
            enabled=bool(cur["enabled"]),
            public_enabled=bool(cur["public_enabled"]),
            score_name=cur["score_name_custom"],
            base_score=int(cur["base_score"]),
            win_delta=int(cur["win_delta"]),
            loss_delta=int(cur["loss_delta"]),
            floor_enabled=bool(cur["floor_enabled"]),
            min_score=int(cur["min_score"]),
            min_games=int(cur["min_games"]),
            unicorn_min=int(cur["unicorn_min"]),
            top_min=int(cur["top_min"]),
            middle_min=int(cur["middle_min"]),
            low_min=int(cur["low_min"]),
            season_start_date=cur["season_start_date"],
            updated_by=actor.id,
            updated_at=now,
        )
        session.add(row)

    if "enabled" in fields_set and payload.get("enabled") is not None:
        row.enabled = bool(payload["enabled"])
    if "public_enabled" in fields_set and payload.get("public_enabled") is not None:
        row.public_enabled = bool(payload["public_enabled"])
    if "score_name" in fields_set:
        name = (payload.get("score_name") or "").strip()
        if len(name) > 16:
            raise AppError("积分名称不能超过 16 个字")
        row.score_name = name
    if "base_score" in fields_set and payload.get("base_score") is not None:
        row.base_score = int(payload["base_score"])
    if "win_delta" in fields_set and payload.get("win_delta") is not None:
        row.win_delta = int(payload["win_delta"])
    if "loss_delta" in fields_set and payload.get("loss_delta") is not None:
        row.loss_delta = int(payload["loss_delta"])
    if "floor_enabled" in fields_set and payload.get("floor_enabled") is not None:
        row.floor_enabled = bool(payload["floor_enabled"])
    if "min_score" in fields_set and payload.get("min_score") is not None:
        row.min_score = int(payload["min_score"])
    if "min_games" in fields_set and payload.get("min_games") is not None:
        row.min_games = int(payload["min_games"])
    if "unicorn_min" in fields_set and payload.get("unicorn_min") is not None:
        row.unicorn_min = int(payload["unicorn_min"])
    if "top_min" in fields_set and payload.get("top_min") is not None:
        row.top_min = int(payload["top_min"])
    if "middle_min" in fields_set and payload.get("middle_min") is not None:
        row.middle_min = int(payload["middle_min"])
    if "low_min" in fields_set and payload.get("low_min") is not None:
        row.low_min = int(payload["low_min"])
    if "season_start_date" in fields_set:
        row.season_start_date = _parse_optional_day(payload.get("season_start_date"))

    # 一致性校验
    if int(row.win_delta) <= 0:
        raise AppError("胜场加分必须大于 0")
    if int(row.loss_delta) < 0:
        raise AppError("负场扣分不能为负数")
    if int(row.min_games) < 1 or int(row.min_games) > 100:
        raise AppError("定级场次需在 1 ~ 100 之间")
    if bool(row.floor_enabled) and int(row.min_score) > int(row.base_score):
        raise AppError("保底分数不能高于起始分数")
    if not (int(row.unicorn_min) > int(row.top_min) > int(row.middle_min) > int(row.low_min)):
        raise AppError("五档分数门槛必须严格递减：独角马 > 上等马 > 中等马 > 下等马")

    row.updated_by = actor.id
    row.updated_at = now
    session.flush()

    display_name = (row.score_name or "").strip() or _default_score_name(merchant.name)
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="update_honor_config",
        target_type="honor_config",
        target_id=actor.merchant_id,
        detail=(
            f"荣誉榜={'开' if row.enabled else '关'}，"
            f"官网公开={'开' if row.public_enabled else '关'}，"
            f"分数名={display_name}，"
            f"初始={row.base_score}/胜+{row.win_delta}/负-{row.loss_delta}/定级{row.min_games}局，"
            f"阈值={row.unicorn_min}/{row.top_min}/{row.middle_min}/{row.low_min}"
            + (f"，赛季起算={row.season_start_date}" if row.season_start_date else "")
        ),
        ip=ip,
    )
    return get_config(session, actor.merchant_id)


def _public_config_summary(cfg: dict) -> dict:
    return {
        "enabled": bool(cfg["enabled"]),
        "public_enabled": bool(cfg["public_enabled"]),
        "score_name": cfg["score_name"],
        "base_score": int(cfg["base_score"]),
        "win_delta": int(cfg["win_delta"]),
        "loss_delta": int(cfg["loss_delta"]),
        "floor_enabled": bool(cfg["floor_enabled"]),
        "min_score": int(cfg["min_score"]),
        "min_games": int(cfg["min_games"]),
        "season_start_date": cfg["season_start_date"],
    }


def get_portal_board(
    session: Session,
    merchant_id: int,
    *,
    period: str = "season",
    sort_by: str = "score",
    tier: str = "",
    q: str = "",
) -> dict:
    merchant, _row, cfg = _effective_config(session, merchant_id)
    if not cfg["enabled"]:
        return {
            "enabled": False,
            "merchant_name": merchant.name,
            "score_name": cfg["score_name"],
            "config": _public_config_summary(cfg),
            "tiers": _build_tiers(cfg),
            "tier_counts": {k: 0 for k in (*TIER_ORDER, "unranked")},
            "items": [],
            "unranked_items": [],
            "total_sessions": 0,
            "total_ranked": 0,
            "total_unranked": 0,
            "total_players": 0,
        }
    board = _compute_board(
        session,
        merchant_id,
        cfg,
        period=period,
        sort_by=sort_by,
        tier_filter=tier,
        q=q,
    )
    return {
        "enabled": True,
        "merchant_name": merchant.name,
        "score_name": cfg["score_name"],
        "config": _public_config_summary(cfg),
        **_strip_player_ids_if_public(board),
    }


def get_player_status(
    session: Session,
    merchant_id: int,
    player_id: int,
    *,
    period: str = "season",
) -> dict:
    merchant, _row, cfg = _effective_config(session, merchant_id)
    if not cfg["enabled"]:
        return {
            "enabled": False,
            "merchant_name": merchant.name,
            "score_name": cfg["score_name"],
            "has_record": False,
            "entry": None,
            "total_ranked": 0,
            "min_games": int(cfg["min_games"]),
            "season_start_date": cfg["season_start_date"],
        }

    board = _compute_board(session, merchant_id, cfg, period=period, sort_by="score")
    entry = board["_ranked_by_pid"].get(int(player_id)) or board["_unranked_by_pid"].get(int(player_id))
    clean_entry = (
        {k: v for k, v in entry.items() if k != "player_id"} if entry is not None else None
    )
    return {
        "enabled": True,
        "merchant_name": merchant.name,
        "score_name": cfg["score_name"],
        "period": board["period"],
        "period_label": board["period_label"],
        "has_record": clean_entry is not None,
        "entry": clean_entry,
        "total_ranked": board["total_ranked"],
        "min_games": int(cfg["min_games"]),
        "base_score": int(cfg["base_score"]),
        "win_delta": int(cfg["win_delta"]),
        "loss_delta": int(cfg["loss_delta"]),
        "season_start_date": cfg["season_start_date"],
    }


def get_public_board(
    session: Session,
    merchant_name: str,
    *,
    period: str = "season",
    sort_by: str = "score",
    tier: str = "",
    q: str = "",
) -> dict:
    from app.services.roster import _resolve_public_merchant

    merchant = _resolve_public_merchant(session, merchant_name)
    _m, _row, cfg = _effective_config(session, int(merchant.id))
    if not cfg["enabled"] or not cfg["public_enabled"]:
        return {
            "enabled": False,
            "public_enabled": False,
            "merchant_name": merchant.name,
            "score_name": cfg["score_name"],
            "config": _public_config_summary(cfg),
            "tiers": _build_tiers(cfg),
            "tier_counts": {k: 0 for k in (*TIER_ORDER, "unranked")},
            "items": [],
            "unranked_items": [],
            "total_sessions": 0,
            "total_ranked": 0,
            "total_unranked": 0,
            "total_players": 0,
        }
    board = _compute_board(
        session,
        int(merchant.id),
        cfg,
        period=period,
        sort_by=sort_by,
        tier_filter=tier,
        q=q,
    )
    return {
        "enabled": True,
        "public_enabled": True,
        "merchant_name": merchant.name,
        "score_name": cfg["score_name"],
        "config": _public_config_summary(cfg),
        **_strip_player_ids_if_public(board),
    }
