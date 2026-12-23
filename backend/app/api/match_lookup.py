"""清包战绩查询接口（代理同机 lol-helper 内部接口）。门店登录态即可调用，严格按商家隔离。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.deps import Actor, get_current_user, get_read_db
from app.schemas import MatchLookupDetailIn, MatchLookupListIn
from app.services import match_lookup

router = APIRouter(prefix="/match-lookup", tags=["战绩查询清包"])


@router.get("/status")
def lookup_status(_: Actor = Depends(get_current_user)) -> dict:
    return match_lookup.status_payload()


@router.post("/matches")
def lookup_matches(
    payload: MatchLookupListIn,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    return match_lookup.query_matches(
        session,
        actor,
        nickname=payload.nickname,
        area_id=payload.area_id,
        all_count=payload.all_count,
        force_refresh=payload.force_refresh,
    )


@router.post("/detail")
def lookup_detail(
    payload: MatchLookupDetailIn,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    return match_lookup.query_match_detail(
        session,
        actor,
        open_id=payload.open_id,
        game_id=payload.game_id,
        area_id=payload.area_id,
        force_refresh=payload.force_refresh,
    )
