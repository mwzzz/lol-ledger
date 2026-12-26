"""荣誉榜业务：动态回放有效清包局胜负，计算自定义排位分（如极光分）与 5 档马匹徽章。

口径约定：
- 仅统计未撤回清包局（mode='settle' AND voided_at IS NULL）中 side IN ('win', 'loss') 的记录；
  包含 skip_tea=1 仅清包局与免茶水玩家，自动排除发包玩家（side=''）与普通开局（mode='normal'）。
- 排除已删除（deleted_at IS NOT NULL）与黑名单（is_blacklisted=1）玩家。
- 积分由有效对局按 (played_at ASC, session_id ASC) 实时回放重算，撤回或恢复场次自动同步。
- 绝不向玩家端或公开接口返回押金余额、备注、专属茶水、免茶水等敏感信息。
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.defaults import JIGUANG_MERCHANT_NAME
from app.deps import Actor, PlayerActor
from app.errors import AppError, NotFoundError
from app.models import (
    GameSession,
    HonorConfig,
    HonorReaction,
    Merchant,
    Player,
    PlayerComment,
    SessionPlayer,
    User,
)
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
REACTION_TYPES: tuple[str, ...] = ("worship", "challenge", "cheer")
TIER_RANK: dict[str, int] = {key: idx for idx, key in enumerate(TIER_ORDER)}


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


def _compute_titles(ranked_all: list[dict], cfg: dict) -> tuple[dict[int, list[dict]], list[dict]]:
    """从全部正式上榜玩家中评选频道唯一趣味称号（不受搜索/档位筛选影响）。"""
    titles_by_pid: dict[int, list[dict]] = defaultdict(list)
    leaders: list[dict] = []
    if not ranked_all:
        return titles_by_pid, leaders

    min_games = int(cfg["min_games"])

    def _award(key: str, label: str, icon: str, color: str, winner: dict | None, desc_text: str) -> None:
        if winner is None:
            return
        badge = {
            "key": key,
            "label": label,
            "icon": icon,
            "color": color,
            "desc": desc_text,
        }
        titles_by_pid[int(winner["player_id"])].append(badge)
        leaders.append(
            {
                **badge,
                "player_id": int(winner["player_id"]),
                "game_id": winner["game_id"],
                "tier_icon": winner["tier_icon"],
                "score": int(winner["score"]),
            }
        )

    # 1. 独角马王（按积分第一名）
    king = min(ranked_all, key=_sort_key("score"))
    _award(
        "king",
        "独角马王",
        "👑",
        "#9333ea",
        king,
        f"{king['score']} 分 · 积分榜第 1",
    )

    # 2. 连胜狂魔（最高连胜 ≥ 3）
    streak_pool = [r for r in ranked_all if r["max_win_streak"] >= 3]
    if streak_pool:
        streak_king = min(
            streak_pool,
            key=lambda r: (-r["max_win_streak"], -r["score"], -r["win_rate"], r["game_id"]),
        )
        _award(
            "streak_king",
            "连胜狂魔",
            "🔥",
            "#ea580c",
            streak_king,
            f"最高 {streak_king['max_win_streak']} 连胜",
        )

    # 3. 频道肝帝（出勤局数最多，≥ 5）
    iron_pool = [r for r in ranked_all if r["games"] >= 5]
    if iron_pool:
        ironman = min(
            iron_pool,
            key=lambda r: (-r["games"], -r["wins"], -r["score"], r["game_id"]),
        )
        _award(
            "ironman",
            "频道肝帝",
            "🛠",
            "#0284c7",
            ironman,
            f"出勤 {ironman['games']} 局",
        )

    # 4. 高胜率刺客（场次 ≥ max(定级场次, 8)）
    assassin_min = max(min_games, 8)
    assassin_pool = [r for r in ranked_all if r["games"] >= assassin_min]
    if assassin_pool:
        assassin = min(
            assassin_pool,
            key=lambda r: (-r["win_rate"], -r["wins"], -r["games"], r["game_id"]),
        )
        _award(
            "assassin",
            "高胜率刺客",
            "🎯",
            "#059669",
            assassin,
            f"{assassin['win_rate']:.1f}%（{assassin['wins']}胜{assassin['losses']}负）",
        )

    # 5. 本周黑马（近 7 天净涨分最多，> 0）
    horse_pool = [r for r in ranked_all if r.get("recent_7d_delta", 0) > 0]
    if horse_pool:
        dark_horse = min(
            horse_pool,
            key=lambda r: (-r["recent_7d_delta"], -r["score"], -r["win_rate"], r["game_id"]),
        )
        _award(
            "dark_horse",
            "本周黑马",
            "🚀",
            "#d97706",
            dark_horse,
            f"近 7 天 +{dark_horse['recent_7d_delta']} 分",
        )

    return titles_by_pid, leaders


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
            GameSession.name,
            GameSession.played_at,
            SessionPlayer.player_id,
            SessionPlayer.side,
            Player.game_id,
            Player.honor_motto,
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
    recent_7d_bound = bound_start_text((now_cn().date() - timedelta(days=6)).isoformat())

    stats: dict[int, dict] = {}
    session_ids: set[int] = set()
    highlights: list[dict] = []

    # 按场次聚合同场胜方，方便生成「终结连胜」快讯
    grouped_sessions: list[tuple[int, str, str, list[tuple[int, str, str, str]]]] = []
    cur_sess_id: int | None = None
    cur_sess_name = ""
    cur_played_at = ""
    cur_rows: list[tuple[int, str, str, str]] = []
    for sess_id, sess_name, played_at, pid, side, game_id, honor_motto in raw_rows:
        sid = int(sess_id)
        if cur_sess_id != sid:
            if cur_sess_id is not None:
                grouped_sessions.append((cur_sess_id, cur_sess_name, cur_played_at, cur_rows))
            cur_sess_id = sid
            cur_sess_name = str(sess_name or f"场次 #{sid}")
            cur_played_at = str(played_at or "")
            cur_rows = []
        cur_rows.append((int(pid), str(side), str(game_id), str(honor_motto or "")))
    if cur_sess_id is not None:
        grouped_sessions.append((cur_sess_id, cur_sess_name, cur_played_at, cur_rows))

    for sid, sess_name, played_at, participants in grouped_sessions:
        session_ids.add(sid)
        is_recent_7d = bool(played_at and played_at >= recent_7d_bound)
        winner_names = [gid for _pid, side, gid, _m in participants if side == "win"]
        killer_label = (
            f"{winner_names[0]} 所在队" if len(winner_names) > 1 else (winner_names[0] if winner_names else "对手")
        )

        sess_events: list[dict] = []

        for pid, side, game_id, honor_motto in participants:
            rec = stats.get(pid)
            if rec is None:
                rec = {
                    "player_id": pid,
                    "game_id": game_id,
                    "honor_motto": honor_motto,
                    "score": base_score,
                    "recent_7d_delta": 0,
                    "wins": 0,
                    "losses": 0,
                    "current_streak": 0,
                    "max_win_streak": 0,
                    "last_played_at": "",
                }
                stats[pid] = rec
            else:
                rec["honor_motto"] = honor_motto

            prev_games = rec["wins"] + rec["losses"]
            prev_score = rec["score"]
            prev_streak = rec["current_streak"]
            prev_tier = _classify_score(prev_score, cfg) if prev_games >= min_games else None

            if side == "win":
                delta = win_delta
                rec["score"] += win_delta
                rec["wins"] += 1
                rec["current_streak"] = prev_streak + 1 if prev_streak >= 0 else 1
                if rec["current_streak"] > rec["max_win_streak"]:
                    rec["max_win_streak"] = rec["current_streak"]
                if rec["current_streak"] in (5, 7, 9, 10, 12, 15, 20) or (
                    rec["current_streak"] > 20 and rec["current_streak"] % 5 == 0
                ):
                    sess_events.append(
                        {
                            "kind": "win_streak",
                            "icon": "🔥",
                            "value": rec["current_streak"],
                            "player_id": pid,
                            "game_id": game_id,
                        }
                    )
            else:
                next_score = prev_score - loss_delta
                if floor_enabled and next_score < min_score:
                    next_score = min_score
                delta = next_score - prev_score
                rec["score"] = next_score
                rec["losses"] += 1
                rec["current_streak"] = prev_streak - 1 if prev_streak <= 0 else -1
                if prev_streak >= 4:
                    sess_events.append(
                        {
                            "kind": "streak_break",
                            "icon": "⚔️",
                            "value": prev_streak,
                            "player_id": pid,
                            "game_id": game_id,
                        }
                    )
                elif rec["current_streak"] in (-5, -7, -10):
                    sess_events.append(
                        {
                            "kind": "loss_streak",
                            "icon": "🌧",
                            "value": abs(rec["current_streak"]),
                            "player_id": pid,
                            "game_id": game_id,
                        }
                    )

            if is_recent_7d:
                rec["recent_7d_delta"] += delta

            new_games = prev_games + 1
            new_tier = _classify_score(rec["score"], cfg) if new_games >= min_games else None
            if new_tier in ("unicorn", "top", "middle"):
                if prev_tier is None and new_tier in ("unicorn", "top"):
                    sess_events.append(
                        {
                            "kind": "tier_up",
                            "icon": "🚀",
                            "tier_label": TIER_META[new_tier]["label"],
                            "is_debut": True,
                            "player_id": pid,
                            "game_id": game_id,
                        }
                    )
                elif prev_tier is not None and TIER_RANK[new_tier] < TIER_RANK[prev_tier]:
                    sess_events.append(
                        {
                            "kind": "tier_up",
                            "icon": "🚀",
                            "tier_label": TIER_META[new_tier]["label"],
                            "is_debut": False,
                            "player_id": pid,
                            "game_id": game_id,
                        }
                    )

            rec["last_played_at"] = played_at

        # 同场同类型快讯自动合并，避免 5v5 一局刷出 5 条重复播报
        by_kind: dict[str, list[dict]] = defaultdict(list)
        for ev in sess_events:
            by_kind[ev["kind"]].append(ev)

        for kind, evs in by_kind.items():
            if kind == "win_streak":
                evs.sort(key=lambda e: -e["value"])
                top = evs[0]
                who = (
                    top["game_id"]
                    if len(evs) == 1
                    else f"{top['game_id']} 等 {len(evs)} 人"
                )
                highlights.append(
                    {
                        "kind": "win_streak",
                        "icon": "🔥",
                        "text": f"{who}豪取 {top['value']} 连胜，状态拉满！",
                        "session_name": sess_name,
                        "played_at": played_at,
                        "player_id": top["player_id"],
                        "game_id": top["game_id"],
                    }
                )
            elif kind == "streak_break":
                evs.sort(key=lambda e: -e["value"])
                top = evs[0]
                who = (
                    top["game_id"]
                    if len(evs) == 1
                    else f"{top['game_id']} 等 {len(evs)} 人"
                )
                highlights.append(
                    {
                        "kind": "streak_break",
                        "icon": "⚔️",
                        "text": f"{killer_label}终结了 {who}的 {top['value']} 连胜！",
                        "session_name": sess_name,
                        "played_at": played_at,
                        "player_id": top["player_id"],
                        "game_id": top["game_id"],
                    }
                )
            elif kind == "loss_streak":
                evs.sort(key=lambda e: -e["value"])
                top = evs[0]
                who = (
                    top["game_id"]
                    if len(evs) == 1
                    else f"{top['game_id']} 等 {len(evs)} 人"
                )
                highlights.append(
                    {
                        "kind": "loss_streak",
                        "icon": "🌧",
                        "text": f"{who}遭遇 {top['value']} 连败，快去点个加油~",
                        "session_name": sess_name,
                        "played_at": played_at,
                        "player_id": top["player_id"],
                        "game_id": top["game_id"],
                    }
                )
            elif kind == "tier_up":
                by_tier: dict[tuple[str, bool], list[dict]] = defaultdict(list)
                for e in evs:
                    by_tier[(e["tier_label"], e["is_debut"])].append(e)
                for (t_label, is_debut), tevs in by_tier.items():
                    top = tevs[0]
                    who = (
                        top["game_id"]
                        if len(tevs) == 1
                        else f"{top['game_id']} 等 {len(tevs)} 人"
                    )
                    verb = "刚刚定级冲进" if is_debut else "晋升"
                    highlights.append(
                        {
                            "kind": "tier_up",
                            "icon": "🚀",
                            "text": f"{who}{verb}【{t_label}】！",
                            "session_name": sess_name,
                            "played_at": played_at,
                            "player_id": top["player_id"],
                            "game_id": top["game_id"],
                        }
                    )

    # 倒序取最近 10 条合并后的精简快讯
    highlights = list(reversed(highlights[-10:]))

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
            "honor_motto": rec["honor_motto"],
            "score": int(rec["score"]),
            "recent_7d_delta": int(rec["recent_7d_delta"]),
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
            "titles": [],
        }
        tier_counts[tier_key] += 1
        if is_ranked:
            ranked_all.append(item)
        else:
            unranked_all.append(item)

    titles_by_pid, title_leaders = _compute_titles(ranked_all, cfg)
    for item in ranked_all:
        item["titles"] = titles_by_pid.get(int(item["player_id"]), [])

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
        "title_leaders": title_leaders,
        "highlights": highlights,
        "items": filtered_ranked,
        "unranked_items": filtered_unranked,
        "_ranked_by_pid": {int(item["player_id"]): item for item in ranked_all},
        "_unranked_by_pid": {int(item["player_id"]): item for item in unranked_all},
    }


def _strip_internal(board: dict) -> dict:
    return {k: v for k, v in board.items() if not k.startswith("_")}


def _strip_player_ids_if_public(board: dict) -> dict:
    """公开榜单不暴露内部 player_id 与玩家自定义宣言，只保留对外展示字段。"""
    def _clean_item(item: dict) -> dict:
        return {k: v for k, v in item.items() if k not in ("player_id", "honor_motto")}

    out = _strip_internal(board)
    out["items"] = [_clean_item(i) for i in out["items"]]
    out["unranked_items"] = [_clean_item(i) for i in out["unranked_items"]]
    out["title_leaders"] = [_clean_item(i) for i in out.get("title_leaders", [])]
    out["highlights"] = [_clean_item(i) for i in out.get("highlights", [])]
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


def _get_active_player_or_404(
    session: Session, merchant_id: int, target_player_id: int
) -> Player:
    player = session.get(Player, int(target_player_id))
    if (
        player is None
        or int(player.merchant_id) != int(merchant_id)
        or player.deleted_at is not None
        or player.is_blacklisted
    ):
        raise NotFoundError("找不到该玩家")
    return player


def _load_comment_summaries(
    session: Session, merchant_id: int, player_ids: set[int]
) -> tuple[dict[int, int], dict[int, dict]]:
    """批量统计玩家墙评论数与每名玩家获赞最高的一条主评论（严格隐藏匿名真实作者）。"""
    if not player_ids:
        return {}, {}

    count_rows = session.execute(
        select(PlayerComment.target_player_id, func.count())
        .where(
            PlayerComment.merchant_id == merchant_id,
            PlayerComment.target_player_id.in_(player_ids),
            PlayerComment.deleted_at.is_(None),
        )
        .group_by(PlayerComment.target_player_id)
    ).all()
    counts = {int(pid): int(cnt) for pid, cnt in count_rows}

    root_rows = list(
        session.scalars(
            select(PlayerComment)
            .where(
                PlayerComment.merchant_id == merchant_id,
                PlayerComment.target_player_id.in_(player_ids),
                PlayerComment.parent_id.is_(None),
                PlayerComment.deleted_at.is_(None),
            )
            .order_by(desc(PlayerComment.like_count), desc(PlayerComment.id))
        )
    )
    top_raw: dict[int, PlayerComment] = {}
    author_ids: set[int] = set()
    for row in root_rows:
        tpid = int(row.target_player_id)
        if tpid not in top_raw:
            top_raw[tpid] = row
            if not row.is_anonymous:
                author_ids.add(int(row.author_player_id))

    authors = (
        {
            int(p.id): str(p.game_id)
            for p in session.scalars(select(Player).where(Player.id.in_(author_ids)))
        }
        if author_ids
        else {}
    )
    top_map: dict[int, dict] = {}
    for tpid, row in top_raw.items():
        author_name = (
            "匿名玩家"
            if row.is_anonymous
            else authors.get(int(row.author_player_id), "玩家")
        )
        top_map[tpid] = {
            "content": str(row.content),
            "author_name": author_name,
            "is_anonymous": bool(row.is_anonymous),
            "like_count": int(row.like_count),
        }
    return counts, top_map


def _load_reaction_summaries(
    session: Session,
    merchant_id: int,
    player_ids: set[int],
    viewer_player_id: int | None,
) -> tuple[dict[int, dict[str, int]], dict[int, list[str]]]:
    """批量读取表态累计计数与当前玩家今日已表态类型。"""
    if not player_ids:
        return {}, {}

    counts_map: dict[int, dict[str, int]] = defaultdict(
        lambda: {"worship": 0, "challenge": 0, "cheer": 0}
    )
    rows = session.execute(
        select(
            HonorReaction.target_player_id,
            HonorReaction.reaction_type,
            func.count(),
        )
        .where(
            HonorReaction.merchant_id == merchant_id,
            HonorReaction.target_player_id.in_(player_ids),
        )
        .group_by(HonorReaction.target_player_id, HonorReaction.reaction_type)
    ).all()
    for tpid, rtype, cnt in rows:
        if rtype in REACTION_TYPES:
            counts_map[int(tpid)][str(rtype)] = int(cnt)

    my_map: dict[int, list[str]] = defaultdict(list)
    if viewer_player_id is not None:
        today = now_cn().date().isoformat()
        mine_rows = session.execute(
            select(HonorReaction.target_player_id, HonorReaction.reaction_type).where(
                HonorReaction.merchant_id == merchant_id,
                HonorReaction.actor_player_id == int(viewer_player_id),
                HonorReaction.reacted_on == today,
                HonorReaction.target_player_id.in_(player_ids),
            )
        ).all()
        for tpid, rtype in mine_rows:
            if rtype in REACTION_TYPES:
                my_map[int(tpid)].append(str(rtype))

    return counts_map, my_map


def _empty_reactions() -> dict[str, int]:
    return {"worship": 0, "challenge": 0, "cheer": 0}


def get_portal_board(
    session: Session,
    merchant_id: int,
    *,
    viewer_player_id: int | None = None,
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
            "title_leaders": [],
            "highlights": [],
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
    all_pids = {
        int(i["player_id"]) for i in (*board["items"], *board["unranked_items"])
    }
    comment_counts, top_comments = _load_comment_summaries(session, merchant_id, all_pids)
    reaction_counts, my_reactions = _load_reaction_summaries(
        session, merchant_id, all_pids, viewer_player_id
    )

    for item in (*board["items"], *board["unranked_items"]):
        pid = int(item["player_id"])
        item["comment_count"] = comment_counts.get(pid, 0)
        item["top_comment"] = top_comments.get(pid)
        item["reactions"] = dict(reaction_counts.get(pid, _empty_reactions()))
        item["my_reactions"] = list(my_reactions.get(pid, []))

    return {
        "enabled": True,
        "merchant_name": merchant.name,
        "score_name": cfg["score_name"],
        "config": _public_config_summary(cfg),
        **_strip_internal(board),
    }


def toggle_reaction(
    session: Session,
    player_actor: PlayerActor,
    target_player_id: int,
    reaction_type: str,
) -> dict:
    """玩家对他人实名趣味表态（膜拜 / 约战 / 加油），每人每天对同人同类型仅一次，再点取消。"""
    rtype = (reaction_type or "").strip().lower()
    if rtype not in REACTION_TYPES:
        raise AppError("不支持的表态类型")
    target = _get_active_player_or_404(session, player_actor.merchant_id, target_player_id)
    if int(target.id) == int(player_actor.id):
        raise AppError("不能给自己表态哦，去给其他玩家点一个吧")

    today = now_cn().date().isoformat()
    existing = session.scalar(
        select(HonorReaction).where(
            HonorReaction.merchant_id == player_actor.merchant_id,
            HonorReaction.target_player_id == int(target.id),
            HonorReaction.actor_player_id == int(player_actor.id),
            HonorReaction.reaction_type == rtype,
            HonorReaction.reacted_on == today,
        )
    )
    if existing is not None:
        session.delete(existing)
        reacted = False
    else:
        session.add(
            HonorReaction(
                merchant_id=player_actor.merchant_id,
                target_player_id=int(target.id),
                actor_player_id=int(player_actor.id),
                reaction_type=rtype,
                reacted_on=today,
                created_at=now_text(),
            )
        )
        reacted = True
    session.flush()

    counts_map, my_map = _load_reaction_summaries(
        session,
        player_actor.merchant_id,
        {int(target.id)},
        player_actor.id,
    )
    return {
        "target_player_id": int(target.id),
        "reaction_type": rtype,
        "reacted": reacted,
        "reactions": dict(counts_map.get(int(target.id), _empty_reactions())),
        "my_reactions": list(my_map.get(int(target.id), [])),
    }


def update_honor_motto(
    session: Session,
    player_actor: PlayerActor,
    motto: str,
) -> dict:
    """玩家更新本人的荣誉宣言（短签名，最多 20 字，传空清空）。"""
    clean = " ".join((motto or "").replace("\r", " ").replace("\n", " ").split())
    if len(clean) > 20:
        raise AppError("荣誉宣言最多 20 个字")
    player = _get_active_player_or_404(session, player_actor.merchant_id, player_actor.id)
    player.honor_motto = clean
    player.honor_motto_updated_at = now_text()
    session.flush()
    return {
        "player_id": int(player.id),
        "honor_motto": player.honor_motto,
        "honor_motto_updated_at": player.honor_motto_updated_at,
    }


def clear_honor_motto_by_admin(
    session: Session,
    actor: Actor,
    target_player_id: int,
    *,
    ip: str = "",
) -> dict:
    """管理员清空玩家违规荣誉宣言，写入审计日志。"""
    player = session.get(Player, int(target_player_id))
    if player is None or int(player.merchant_id) != int(actor.merchant_id):
        raise NotFoundError("找不到该玩家")
    old_motto = player.honor_motto or ""
    player.honor_motto = ""
    player.honor_motto_updated_at = now_text()
    session.flush()
    write_audit(
        session,
        merchant_id=actor.merchant_id,
        user_id=actor.id,
        action="clear_honor_motto",
        target_type="player",
        target_id=int(player.id),
        detail=f"清空玩家 {player.game_id} 的荣誉宣言（原：{old_motto or '空'}）",
        ip=ip,
    )
    return {"ok": True, "player_id": int(player.id), "old_motto": old_motto}


def _pick_relation(
    rows: list[dict],
    *,
    mode: str,
    exclude_id: int | None = None,
) -> dict | None:
    """从关系统计中挑选黄金搭档/卧龙凤雏/宿敌/提款机（优先 ≥3 局样本，不足退 ≥2 局）。"""
    pool_all = [r for r in rows if exclude_id is None or r["player_id"] != exclude_id]
    pool_3 = [r for r in pool_all if r["games"] >= 3]
    pool = pool_3 if pool_3 else [r for r in pool_all if r["games"] >= 2]
    if not pool:
        return None
    if mode == "high":
        best = min(pool, key=lambda r: (-r["win_rate"], -r["wins"], -r["games"], r["game_id"]))
    else:
        best = min(pool, key=lambda r: (r["win_rate"], r["wins"], -r["losses"], -r["games"], r["game_id"]))
    return best


def get_player_profile(
    session: Session,
    merchant_id: int,
    viewer_player_id: int,
    target_player_id: int,
    *,
    period: str = "season",
) -> dict:
    """玩家荣誉档案：基础战绩、称号、黄金搭档/卧龙凤雏、宿敌/提款机、表态实名名单、热评。"""
    target = _get_active_player_or_404(session, merchant_id, target_player_id)
    _merchant, _row, cfg = _effective_config(session, merchant_id)
    board = _compute_board(session, merchant_id, cfg, period=period, sort_by="score")
    entry = board["_ranked_by_pid"].get(int(target.id)) or board["_unranked_by_pid"].get(int(target.id))

    # 统计搭档与对手（仅计同周期内有效清包局）
    _rp, period_label, start_bound, end_bound = _resolve_period_bounds(period, cfg)
    sess_stmt = (
        select(SessionPlayer.session_id, SessionPlayer.side)
        .join(GameSession, GameSession.id == SessionPlayer.session_id)
        .where(
            GameSession.merchant_id == merchant_id,
            GameSession.mode == "settle",
            GameSession.voided_at.is_(None),
            SessionPlayer.player_id == int(target.id),
            SessionPlayer.side.in_(("win", "loss")),
        )
    )
    if start_bound is not None:
        sess_stmt = sess_stmt.where(GameSession.played_at >= start_bound)
    if end_bound is not None:
        sess_stmt = sess_stmt.where(GameSession.played_at <= end_bound)
    target_sessions = {int(sid): str(side) for sid, side in session.execute(sess_stmt).all()}

    teammates: dict[int, dict] = {}
    opponents: dict[int, dict] = {}
    if target_sessions:
        other_rows = session.execute(
            select(
                SessionPlayer.session_id,
                SessionPlayer.player_id,
                SessionPlayer.side,
                Player.game_id,
            )
            .join(Player, Player.id == SessionPlayer.player_id)
            .where(
                SessionPlayer.session_id.in_(set(target_sessions.keys())),
                SessionPlayer.player_id != int(target.id),
                SessionPlayer.side.in_(("win", "loss")),
                Player.merchant_id == merchant_id,
                Player.deleted_at.is_(None),
                Player.is_blacklisted.is_(False),
            )
        ).all()
        for sid, opid, oside, ogid in other_rows:
            tside = target_sessions[int(sid)]
            won = tside == "win"
            bucket = teammates if str(oside) == tside else opponents
            rec = bucket.get(int(opid))
            if rec is None:
                rec = {"player_id": int(opid), "game_id": str(ogid), "games": 0, "wins": 0, "losses": 0}
                bucket[int(opid)] = rec
            rec["games"] += 1
            if won:
                rec["wins"] += 1
            else:
                rec["losses"] += 1

    def _finalize(bucket: dict[int, dict]) -> list[dict]:
        out = []
        for rec in bucket.values():
            games = rec["games"]
            wr = round(rec["wins"] * 100.0 / games, 1) if games > 0 else 0.0
            out.append({**rec, "win_rate": wr})
        return out

    tm_list = _finalize(teammates)
    op_list = _finalize(opponents)
    best_partner = _pick_relation(tm_list, mode="high")
    worst_partner = _pick_relation(
        tm_list,
        mode="low",
        exclude_id=best_partner["player_id"] if best_partner else None,
    )
    nemesis = _pick_relation(op_list, mode="low")
    prey = _pick_relation(
        op_list,
        mode="high",
        exclude_id=nemesis["player_id"] if nemesis else None,
    )

    comment_counts, top_comments = _load_comment_summaries(session, merchant_id, {int(target.id)})
    reaction_counts, my_reactions = _load_reaction_summaries(
        session, merchant_id, {int(target.id)}, viewer_player_id
    )

    # 最近实名表态名单（每类最多 8 位去重玩家）
    react_rows = session.execute(
        select(HonorReaction.reaction_type, Player.game_id, HonorReaction.created_at)
        .join(Player, Player.id == HonorReaction.actor_player_id)
        .where(
            HonorReaction.merchant_id == merchant_id,
            HonorReaction.target_player_id == int(target.id),
            Player.deleted_at.is_(None),
        )
        .order_by(desc(HonorReaction.id))
        .limit(120)
    ).all()
    recent_reactors: dict[str, list[str]] = {k: [] for k in REACTION_TYPES}
    seen_reactors: dict[str, set[str]] = {k: set() for k in REACTION_TYPES}
    for rtype, gid, _ts in react_rows:
        rt = str(rtype)
        name = str(gid)
        if rt in recent_reactors and name not in seen_reactors[rt] and len(recent_reactors[rt]) < 8:
            seen_reactors[rt].add(name)
            recent_reactors[rt].append(name)

    return {
        "player_id": int(target.id),
        "game_id": target.game_id,
        "honor_motto": target.honor_motto or "",
        "score_name": cfg["score_name"],
        "period": board["period"],
        "period_label": period_label,
        "entry": entry,
        "comment_count": comment_counts.get(int(target.id), 0),
        "top_comment": top_comments.get(int(target.id)),
        "reactions": dict(reaction_counts.get(int(target.id), _empty_reactions())),
        "my_reactions": list(my_reactions.get(int(target.id), [])),
        "recent_reactors": recent_reactors,
        "relations": {
            "best_partner": best_partner,
            "worst_partner": worst_partner,
            "nemesis": nemesis,
            "prey": prey,
        },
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
