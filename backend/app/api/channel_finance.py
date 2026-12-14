"""频道收支接口：期初结余设置、收支列表、手动记收支、作废与凭证图片上传/读取。全部仅门店管理员可用。"""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.deps import Actor, client_ip, get_read_db, get_write_db, require_admin
from app.errors import AppError
from app.schemas import (
    ChannelFinanceConfigIn,
    ChannelFinanceEntryCreateIn,
    ChannelFinanceEntryUpdateIn,
    ChannelFinanceVoidIn,
)
from app.services import channel_finance as cf_service

router = APIRouter(prefix="/channel-finance", tags=["频道收支"])


@router.get("")
def list_channel_finance(
    date_from: str | None = Query(default=None, max_length=16),
    date_to: str | None = Query(default=None, max_length=16),
    kind: str = Query(default="all", pattern="^(all|income|expense)$"),
    status: str = Query(default="all", pattern="^(all|live|voided)$"),
    q: str = Query(default="", max_length=80),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_read_db),
) -> dict:
    return cf_service.list_entries(
        session,
        actor.merchant_id,
        date_from=date_from,
        date_to=date_to,
        kind=kind,
        status=status,
        q=q,
        page=page,
        page_size=page_size,
        can_pay_salary=actor.can_pay_salary,
    )


@router.put("/config")
def update_config(
    payload: ChannelFinanceConfigIn,
    request: Request,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    fields = payload.model_fields_set
    return cf_service.update_config(
        session,
        actor,
        opening_balance_cents=(
            payload.opening_balance_cents if "opening_balance_cents" in fields else None
        ),
        opening_note=payload.opening_note if "opening_note" in fields else None,
        expense_presets=(
            [item.model_dump() for item in payload.expense_presets]
            if "expense_presets" in fields and payload.expense_presets is not None
            else None
        ),
        default_expense_preset=(
            payload.default_expense_preset if "default_expense_preset" in fields else None
        ),
        update_presets="expense_presets" in fields,
        update_default_preset="default_expense_preset" in fields,
        ip=client_ip(request),
    )


@router.post("/entries", status_code=201)
def create_entry(
    payload: ChannelFinanceEntryCreateIn,
    request: Request,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    return cf_service.create_entry(
        session,
        actor,
        kind=payload.kind,
        amount_cents=payload.amount_cents,
        occurred_on=payload.occurred_on,
        reason=payload.reason,
        handler_name=payload.handler_name,
        ip=client_ip(request),
    )


@router.patch("/entries/{entry_id}")
def update_entry(
    entry_id: int,
    payload: ChannelFinanceEntryUpdateIn,
    request: Request,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    return cf_service.update_entry(
        session,
        actor,
        entry_id,
        occurred_on=payload.occurred_on,
        reason=payload.reason,
        handler_name=payload.handler_name,
        ip=client_ip(request),
    )


@router.post("/entries/{entry_id}/void")
def void_entry(
    entry_id: int,
    payload: ChannelFinanceVoidIn,
    request: Request,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    return cf_service.void_entry(
        session,
        actor,
        entry_id,
        note=payload.note,
        ip=client_ip(request),
    )


@router.post("/entries/{entry_id}/restore")
def restore_entry(
    entry_id: int,
    request: Request,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    return cf_service.restore_entry(
        session,
        actor,
        entry_id,
        ip=client_ip(request),
    )


@router.post("/entries/{entry_id}/vouchers", status_code=201)
async def upload_voucher(
    entry_id: int,
    file: UploadFile = File(...),
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    data = await file.read(cf_service.MAX_VOUCHER_BYTES + 1)
    if len(data) > cf_service.MAX_VOUCHER_BYTES:
        raise AppError("单张图片不能超过 5 MB")
    return cf_service.add_voucher(
        session,
        actor,
        entry_id,
        file_name=file.filename or "voucher.png",
        data=data,
    )


@router.delete("/vouchers/{voucher_id}")
def delete_voucher(
    voucher_id: int,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_write_db),
) -> dict:
    cf_service.delete_voucher(session, actor, voucher_id)
    return {"ok": True}


@router.get("/vouchers/{voucher_id}")
def get_voucher(
    voucher_id: int,
    actor: Actor = Depends(require_admin),
    session: Session = Depends(get_read_db),
) -> FileResponse:
    path, mime_type, file_name = cf_service.get_voucher_file(
        session, actor.merchant_id, voucher_id
    )
    quoted = quote(file_name)
    return FileResponse(
        path=path,
        media_type=mime_type,
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quoted}",
            "Cache-Control": "private, max-age=86400",
        },
    )
