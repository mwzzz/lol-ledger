"""玩家库接口。"""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.deps import Actor, client_ip, get_current_user, get_read_db, get_write_db, require_admin
from app.schemas import PlayerCreateIn, PlayerUpdateIn
from app.serializers import player_row
from app.services import exports as export_service
from app.services import imports as import_service
from app.services import options
from app.services import player_groups as group_service
from app.services import players as player_service
from app.services.imports import ImportValidationError
from app.services.records import player_ledger

router = APIRouter(prefix="/players", tags=["玩家"])


def _parse_ids(raw: str) -> list[int]:
    result: list[int] = []
    for part in (raw or "").split(","):
        part = part.strip()
        if part.isdigit():
            result.append(int(part))
    return result


@router.get("")
def list_players(
    keyword: str = "",
    level: str | None = None,
    sort: str = "deposit_asc",
    blacklisted: bool | None = None,
    checkin_enrolled: bool | None = None,
    missing_account: bool | None = None,
    group_id: int | None = None,
    page: int = 1,
    page_size: int = 20,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    include_ids: list[int] | None = None
    if group_id is not None:
        include_ids = group_service.group_player_ids(session, actor, group_id)
    return player_service.list_players(
        session,
        actor.merchant_id,
        keyword=keyword,
        level=level,
        sort=sort,
        blacklisted=blacklisted,
        checkin_enrolled=checkin_enrolled,
        missing_account=missing_account,
        include_ids=include_ids,
        page=page,
        page_size=page_size,
    )


@router.get("/options")
def player_options(
    keyword: str = "",
    exclude_ids: str = "",
    limit: int = 20,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> list[dict]:
    return player_service.list_options(
        session,
        actor.merchant_id,
        keyword=keyword,
        exclude_ids=_parse_ids(exclude_ids),
        limit=limit,
    )


@router.post("/import")
def import_players(
    request: Request,
    file: UploadFile = File(...),
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
):
    content = file.file.read(import_service.MAX_FILE_BYTES + 1)
    try:
        return import_service.import_players(
            session,
            actor,
            filename=file.filename or "",
            content=content,
            ip=client_ip(request),
        )
    except ImportValidationError as exc:
        return JSONResponse(
            status_code=400,
            content={"detail": str(exc), "errors": exc.errors},
        )


@router.get("/export")
def export_players(
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> Response:
    content, filename = export_service.build_players_xlsx(
        session, actor.merchant_id, actor.merchant_name
    )
    disposition = (
        'attachment; filename="players.xlsx"; '
        f"filename*=UTF-8''{quote(filename)}"
    )
    return Response(
        content=content,
        media_type=export_service.XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": disposition},
    )


@router.get("/deleted")
def list_deleted_players(
    keyword: str = "",
    page: int = 1,
    page_size: int = 20,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_read_db),
) -> dict:
    return player_service.list_deleted_players(
        session,
        actor.merchant_id,
        keyword=keyword,
        page=page,
        page_size=page_size,
    )


@router.get("/deleted/{player_id}")
def get_deleted_player_detail(
    player_id: int,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_read_db),
) -> dict:
    return player_service.player_detail(
        session, actor.merchant_id, player_id, include_deleted=True
    )


@router.get("/deleted/{player_id}/ledger")
def get_deleted_player_ledger(
    player_id: int,
    page: int = 1,
    page_size: int = 20,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_read_db),
) -> dict:
    return player_ledger(
        session,
        player_id,
        actor.merchant_id,
        page=page,
        page_size=page_size,
        include_deleted=True,
    )


@router.post("/deleted/{player_id}/restore")
def restore_deleted_player(
    player_id: int,
    request: Request,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    player = player_service.restore_player(
        session, actor, player_id, ip=client_ip(request)
    )
    low, high = options.thresholds(session, actor.merchant_id)
    return player_row(player, low_cents=low, high_cents=high)


@router.delete("/deleted/{player_id}")
def purge_deleted_player(
    player_id: int,
    request: Request,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    return player_service.purge_deleted_player(
        session, actor, player_id, ip=client_ip(request)
    )


@router.get("/{player_id}")
def get_player(
    player_id: int,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    return player_service.player_detail(session, actor.merchant_id, player_id)


@router.get("/{player_id}/ledger")
def get_player_ledger(
    player_id: int,
    page: int = 1,
    page_size: int = 20,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_read_db),
) -> dict:
    return player_ledger(
        session,
        player_id,
        actor.merchant_id,
        page=page,
        page_size=page_size,
        summary_operator_viewer_id=actor.id if actor.can_edit_ledger_operator else None,
    )


@router.post("", status_code=201)
def create_player(
    payload: PlayerCreateIn,
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    player = player_service.create_player(
        session,
        actor,
        game_id=payload.game_id,
        nickname=payload.nickname,
        account=payload.account,
        remark=payload.remark,
        is_blacklisted=payload.is_blacklisted,
        custom_tea_cents=payload.custom_tea_cents,
        ip=client_ip(request),
    )
    low, high = options.thresholds(session, actor.merchant_id)
    return player_row(player, low_cents=low, high_cents=high)


@router.patch("/{player_id}")
def update_player(
    player_id: int,
    payload: PlayerUpdateIn,
    request: Request,
    actor: Actor = Depends(get_current_user),
    session: Session = Depends(get_write_db),
) -> dict:
    player = player_service.update_player(
        session,
        actor,
        player_id,
        game_id=payload.game_id,
        nickname=payload.nickname,
        account=payload.account,
        remark=payload.remark,
        is_blacklisted=payload.is_blacklisted,
        custom_tea_cents=payload.custom_tea_cents,
        update_custom_tea="custom_tea_cents" in payload.model_fields_set,
        checkin_enrolled=payload.checkin_enrolled,
        ip=client_ip(request),
    )
    low, high = options.thresholds(session, actor.merchant_id)
    return player_row(player, low_cents=low, high_cents=high)


@router.delete("/{player_id}", status_code=204)
def delete_player(
    player_id: int,
    request: Request,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> Response:
    player_service.soft_delete_player(session, actor, player_id, ip=client_ip(request))
    return Response(status_code=204)
