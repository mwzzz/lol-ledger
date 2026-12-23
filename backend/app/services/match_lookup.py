"""清包战绩查询代理：调用同机 lol-helper 内部接口（共用单一 lzyumi 登录态与限速队列）。

只由后端调用，前端永不接触内部密钥或上游地址。
"""

from __future__ import annotations

import logging
import time

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.deps import Actor
from app.errors import AppError
from app.models import GameSession
from app.services import options
from app.services.ai_matching import match_players

logger = logging.getLogger(__name__)

INTERNAL_TIMEOUT_SECONDS = 25.0

AREAS: tuple[dict, ...] = (
    {"id": 1, "name": "艾欧尼亚"},
    {"id": 14, "name": "黑色玫瑰"},
    {"id": 31, "name": "峡谷之巅"},
    {"id": 30, "name": "男爵领域"},
    {"id": 3, "name": "祖安"},
    {"id": 4, "name": "诺克萨斯"},
    {"id": 2, "name": "比尔吉沃特"},
    {"id": 6, "name": "德玛西亚"},
    {"id": 9, "name": "弗雷尔卓德"},
    {"id": 5, "name": "班德尔城"},
    {"id": 7, "name": "皮尔特沃夫"},
    {"id": 8, "name": "战争学院"},
    {"id": 10, "name": "巨神峰"},
    {"id": 11, "name": "雷瑟守备"},
    {"id": 12, "name": "无畏先锋"},
    {"id": 13, "name": "裁决之地"},
    {"id": 15, "name": "暗影岛"},
    {"id": 16, "name": "恕瑞玛"},
    {"id": 17, "name": "钢铁烈阳"},
    {"id": 18, "name": "水晶之痕"},
    {"id": 19, "name": "均衡教派"},
    {"id": 20, "name": "扭曲丛林"},
    {"id": 21, "name": "教育网专区"},
    {"id": 22, "name": "影流"},
    {"id": 23, "name": "守望之海"},
    {"id": 24, "name": "征服之海"},
    {"id": 25, "name": "卡拉曼达"},
    {"id": 27, "name": "皮城警备"},
    {"id": 26, "name": "巨龙之巢"},
)


class MatchLookupUnavailableError(AppError):
    status_code = 503


class MatchLookupTimeoutError(AppError):
    status_code = 504


class MatchLookupUpstreamError(AppError):
    status_code = 502


def status_payload() -> dict:
    return {
        "enabled": settings.lol_helper_ready,
        "default_area_id": 1,
        "areas": list(AREAS),
    }


def _ensure_ready(session: Session, merchant_id: int) -> None:
    if not options.settle_mode_enabled(session, merchant_id):
        raise AppError("当前门店尚未开启「记账清包模式」，请联系管理员在设置中开启")
    if not settings.lol_helper_ready:
        raise MatchLookupUnavailableError(
            "战绩查询服务尚未配置（请联系管理员配置 LOL_HELPER_INTERNAL_URL / KEY）"
        )


def _post_internal(path: str, payload: dict) -> dict:
    url = settings.lol_helper_internal_url.rstrip("/") + path
    headers = {
        "X-Internal-Key": settings.lol_helper_internal_key.strip(),
        "Content-Type": "application/json",
    }
    try:
        # trust_env=False 防止本机环境 NO_PROXY 包含 [::1] 时 httpx 报错
        with httpx.Client(
            timeout=INTERNAL_TIMEOUT_SECONDS, trust_env=False
        ) as client:
            resp = client.post(url, json=payload, headers=headers)
    except httpx.TimeoutException as exc:
        raise MatchLookupTimeoutError("查询战绩超时，请稍后重试") from exc
    except httpx.HTTPError as exc:
        logger.warning("调用 lol-helper 内部接口失败：%s", type(exc).__name__)
        raise MatchLookupUnavailableError("战绩查询服务连接失败，请稍后重试") from exc

    if resp.status_code == 503:
        raise MatchLookupUnavailableError("战绩查询服务内部接口未启用")
    if resp.status_code in (401, 403):
        logger.error("lol-helper 内部接口鉴权失败，请检查 LOL_HELPER_INTERNAL_KEY")
        raise MatchLookupUnavailableError("战绩查询服务鉴权配置有误")
    if resp.status_code >= 400:
        logger.warning("lol-helper 内部接口返回 HTTP %s", resp.status_code)
        raise MatchLookupUpstreamError("战绩查询服务暂时不可用，请稍后重试")

    try:
        data = resp.json()
    except ValueError as exc:
        raise MatchLookupUpstreamError("战绩查询服务返回格式异常") from exc
    if not isinstance(data, dict):
        raise MatchLookupUpstreamError("战绩查询服务返回格式异常")
    return data


def _settled_map(
    session: Session, merchant_id: int, game_ids: list[str]
) -> dict[str, str]:
    clean_ids = sorted({gid.strip() for gid in game_ids if gid and gid.strip()})
    if not clean_ids:
        return {}
    rows = session.execute(
        select(GameSession.external_game_id, GameSession.name, GameSession.id)
        .where(
            GameSession.merchant_id == merchant_id,
            GameSession.external_game_id.in_(clean_ids),
            GameSession.voided_at.is_(None),
        )
        .order_by(GameSession.id.asc())
    ).all()
    return {
        str(gid): (str(name) if name else f"#{sid}")
        for gid, name, sid in rows
        if gid
    }


def query_matches(
    session: Session,
    actor: Actor,
    *,
    nickname: str,
    area_id: int = 1,
    all_count: int = 10,
    force_refresh: bool = False,
) -> dict:
    _ensure_ready(session, actor.merchant_id)
    clean_nick = nickname.strip()
    if not clean_nick:
        raise AppError("请输入玩家游戏 ID")

    data = _post_internal(
        "/api/internal/matches",
        {
            "nickname": clean_nick,
            "areaId": int(area_id),
            "allCount": int(all_count),
            "forceRefresh": bool(force_refresh),
        },
    )

    status = str(data.get("status") or "error")
    if status == "error":
        msg = str(data.get("message") or "战绩查询失败，请稍后重试")
        raise MatchLookupUpstreamError(msg)

    raw_matches = data.get("matches") or []
    if not isinstance(raw_matches, list):
        raw_matches = []
    game_ids = [
        str(item.get("gameId") or "").strip()
        for item in raw_matches
        if isinstance(item, dict)
    ]
    settled = _settled_map(session, actor.merchant_id, game_ids)

    enriched: list[dict] = []
    for item in raw_matches:
        if not isinstance(item, dict):
            continue
        gid = str(item.get("gameId") or "").strip()
        settled_name = settled.get(gid)
        enriched.append(
            {
                "game_id": gid,
                "is_custom": bool(item.get("isCustom")),
                "is_remake": bool(item.get("isRemake")),
                "supports_detail": bool(item.get("supportsDetail")),
                "result": item.get("result"),
                "mode_label": str(item.get("modeLabel") or ""),
                "raw_mode_text": str(item.get("rawModeText") or ""),
                "time_text": str(item.get("timeText") or ""),
                "duration_text": str(item.get("durationText") or ""),
                "role": str(item.get("role") or ""),
                "role_label": str(item.get("roleLabel") or ""),
                "end_type": str(item.get("endType") or ""),
                "champion_id": str(item.get("championId") or ""),
                "champion_icon": str(item.get("championIcon") or ""),
                "score": item.get("score"),
                "kills": item.get("kills"),
                "deaths": item.get("deaths"),
                "assists": item.get("assists"),
                "raw_text": str(item.get("rawText") or ""),
                "settled": settled_name is not None,
                "settled_session_name": settled_name,
            }
        )

    profile = data.get("profile") if isinstance(data.get("profile"), dict) else None
    return {
        "status": status,
        "nickname": str(data.get("nickname") or clean_nick),
        "open_id": str(data.get("openId") or ""),
        "area_id": int(data.get("areaId") or area_id),
        "area_name": str(data.get("areaName") or ""),
        "message": str(data.get("message") or ""),
        "cached": bool(data.get("cached")),
        "profile": profile,
        "matches": enriched,
    }


def query_match_detail(
    session: Session,
    actor: Actor,
    *,
    open_id: str,
    game_id: str,
    area_id: int = 1,
    force_refresh: bool = False,
) -> dict:
    started = time.monotonic()
    _ensure_ready(session, actor.merchant_id)
    clean_oid = open_id.strip()
    clean_gid = game_id.strip()
    if not clean_oid or not clean_gid:
        raise AppError("缺少 openId 或 gameId")

    data = _post_internal(
        "/api/internal/match-detail",
        {
            "openId": clean_oid,
            "gameId": clean_gid,
            "areaId": int(area_id),
            "forceRefresh": bool(force_refresh),
        },
    )

    if str(data.get("status") or "error") != "ok":
        msg = str(data.get("message") or "拉取对局详情失败，请稍后重试")
        raise MatchLookupUpstreamError(msg)

    raw_winners = data.get("winners") or []
    raw_losers = data.get("losers") or []
    if not isinstance(raw_winners, list):
        raw_winners = []
    if not isinstance(raw_losers, list):
        raw_losers = []
    if not raw_winners and not raw_losers:
        raise MatchLookupUpstreamError("该对局未返回 10 人结算名单，请改用战绩图或稍后重试")

    winners_meta: list[dict] = []
    winners_input: list[dict] = []
    for p in raw_winners:
        if not isinstance(p, dict):
            continue
        pname = str(p.get("name") or "").strip()
        if not pname:
            continue
        winners_input.append(
            {"name": pname, "tag": None, "team": 1, "confidence": 1.0}
        )
        winners_meta.append(
            {
                "is_mvp": bool(p.get("isMvp")),
                "is_svp": bool(p.get("isSvp")),
                "score_info": str(p.get("scoreInfo") or "").strip(),
                "score_num": p.get("scoreNum"),
            }
        )

    losers_meta: list[dict] = []
    losers_input: list[dict] = []
    for p in raw_losers:
        if not isinstance(p, dict):
            continue
        pname = str(p.get("name") or "").strip()
        if not pname:
            continue
        losers_input.append(
            {"name": pname, "tag": None, "team": 2, "confidence": 1.0}
        )
        losers_meta.append(
            {
                "is_mvp": bool(p.get("isMvp")),
                "is_svp": bool(p.get("isSvp")),
                "score_info": str(p.get("scoreInfo") or "").strip(),
                "score_num": p.get("scoreNum"),
            }
        )

    winner_items = match_players(session, actor, winners_input)
    for item, meta in zip(winner_items, winners_meta):
        item.update(meta)

    loser_items = match_players(session, actor, losers_input)
    for item, meta in zip(loser_items, losers_meta):
        item.update(meta)

    settled = _settled_map(session, actor.merchant_id, [clean_gid])
    settled_name = settled.get(clean_gid)

    warnings: list[str] = []
    if settled_name is not None:
        warnings.append(
            f"注意：该对局（{clean_gid}）此前已清包过（{settled_name}），请确认是否重复结算！"
        )
    if len(winner_items) != 5 or len(loser_items) != 5:
        warnings.append(
            f"本局拉取到胜方 {len(winner_items)} 人、败方 {len(loser_items)} 人，请核对名单是否完整。"
        )

    elapsed_ms = int((time.monotonic() - started) * 1000)
    logger.info(
        "战绩详情拉取完成 merchant=%s user=%s game_id=%s win=%s loss=%s elapsed=%sms",
        actor.merchant_id,
        actor.id,
        clean_gid,
        len(winner_items),
        len(loser_items),
        elapsed_ms,
    )
    return {
        "game_id": clean_gid,
        "area_id": int(data.get("areaId") or area_id),
        "area_name": str(data.get("areaName") or ""),
        "game_mode": str(data.get("gameMode") or ""),
        "already_settled": settled_name is not None,
        "settled_session_name": settled_name,
        "winners": winner_items,
        "losers": loser_items,
        "warnings": warnings,
        "elapsed_ms": elapsed_ms,
        "team_summary": data.get("teamSummary"),
    }
