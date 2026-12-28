"""发工资：把某位店员某「工资日」的分红，加押金到其绑定的工资账户。

口径完全复用操作人汇总：工资额 = 该区间本人分红（dividend_cents），与「生成工资汇总」
文字里的数字一致。金额一律由服务端按区间重算，前端只决定「给谁发 / 发到哪个账户」。

安全约束：
- 只有门店管理员可操作（接口层 require_admin）。
- 加押金 apply_campaign=False，发工资不触发充值活动赠金。
- 每人每「工资日」只能有一条未冲销发放记录（DB 唯一索引兜底 + 这里先判重）。
- 撤销 = 对每个账户退押金，受退押金规则限制（余额不足或有赠金则拒绝），整批同事务。
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import String, case, cast, desc, func, select
from sqlalchemy.orm import Session

from app.deps import Actor
from app.errors import AppError, AuthError, NotFoundError
from app.models import LedgerEntry, Merchant, Player, SalaryPayment, User
from app.services import channel_finance
from app.services import deposits
from app.services import summary as summary_service
from app.services.players import clean_text, get_player, list_options as list_player_options
from app.timeutil import CN_TZ, now_cn, now_text, parse_text


def _dividend_by_user(session: Session, merchant_id: int, start_text: str, end_text: str) -> dict[int, int]:
    data = summary_service.operator_summary(
        session, merchant_id, start_text, end_text, exclude_hidden=True
    )
    out: dict[int, int] = {}
    for row in data["rows"]:
        user = row["user"]
        if user and int(row["dividend_cents"]) > 0:
            out[int(user["id"])] = int(row["dividend_cents"])
    return out


def preview(session: Session, merchant_id: int, date_from: str | None, date_to: str | None) -> dict:
    """列出该区间工资>0 的店员，附绑定账户与「本工资日是否已发」。"""
    start_text, end_text = summary_service.parse_bounds(date_from, date_to)
    wage_date = start_text[:10]
    dividends = _dividend_by_user(session, merchant_id, start_text, end_text)

    users = {
        user.id: user
        for user in session.scalars(select(User).where(User.merchant_id == merchant_id))
    }
    players = {
        player.id: player
        for player in session.scalars(select(Player).where(Player.merchant_id == merchant_id))
    }
    paid: dict[int, dict] = {
        int(row[0]): {
            "amount_cents": int(row[1]),
            "batch_id": row[2],
            "pay_method": row[3] or "deposit",
        }
        for row in session.execute(
            select(
                SalaryPayment.user_id,
                SalaryPayment.amount_cents,
                SalaryPayment.batch_id,
                SalaryPayment.pay_method,
            ).where(
                SalaryPayment.merchant_id == merchant_id,
                SalaryPayment.wage_date == wage_date,
                SalaryPayment.voided_at.is_(None),
            )
        )
    }

    items: list[dict] = []
    for user_id, amount_cents in dividends.items():
        user = users.get(user_id)
        if user is None:
            continue
        pay_method = "wechat" if user.salary_pay_method == "wechat" else "deposit"
        bound_player = (
            players.get(int(user.salary_player_id))
            if (pay_method == "deposit" and user.salary_player_id)
            else None
        )
        paid_row = paid.get(user_id)
        items.append(
            {
                "user_id": user_id,
                "display_name": user.display_name or user.username,
                "amount_cents": amount_cents,
                "salary_pay_method": pay_method,
                "salary_player_id": int(user.salary_player_id) if (pay_method == "deposit" and user.salary_player_id) else None,
                "salary_player_game_id": bound_player.game_id if bound_player else None,
                "paid": paid_row is not None,
                "paid_amount_cents": paid_row["amount_cents"] if paid_row else 0,
                "paid_batch_id": paid_row["batch_id"] if paid_row else None,
                "paid_method": paid_row["pay_method"] if paid_row else None,
            }
        )
    items.sort(key=lambda item: -item["amount_cents"])
    return {
        "wage_date": wage_date,
        "start_text": start_text,
        "end_text": end_text,
        "items": items,
        "total_cents": sum(item["amount_cents"] for item in items),
    }


_HANDOVER_REASON_LABELS: dict[str, str] = {
    "normal_deduct": "开局扣茶",
    "add_deposit": "收押金",
    "refund": "退押金",
    "transfer_out": "划押",
    "add_bonus": "加赠金",
    "bonus_void": "撤赠金",
    "session_void": "撤回场次",
    "settle_win": "清包胜方",
    "settle_loss": "清包败方",
    "settle_void_in": "撤回清包",
    "settle_void_out": "撤回清包",
}


def _ceil_minute(dt: datetime) -> datetime:
    """向上取整到下一个整分钟（07:52:50 → 07:53:00，07:53:00 → 07:54:00）。"""
    return dt.replace(second=0, microsecond=0) + timedelta(minutes=1)


def _detect_morning_handover(
    session: Session, merchant_id: int, now_cn_dt: datetime
) -> tuple[datetime, dict]:
    """根据当天早间的真实经营流水自动识别「夜班收尾 → 早班接班」交接点。

    规则：
    1) 自动排除发工资产生的押金流水（SalaryPayment.ledger_entry_id），避免财务发薪干扰；
    2) 00:00~06:00 活跃权重 >= 2 的操作人为夜班主力（开局权重 3，其他操作权重 1）；
    3) 非夜班且在 07:15~10:30 有真实开局的操作人为早班接班人（其早班起点最多往前追溯 30 分钟内的准备动作，
       过滤掉远离首次开局的单笔偶发加/退押）；
    4) 夜班收尾点允许延伸到「夜班 09:30 前最后一次开局 + 20 分钟」内的收尾动作，以覆盖夜班压哨加班场景；
    5) 若 08:00:00 恰好在干净交接空窗内则保持 08:00:00；否则优先选夜班结束后首个整分钟，空窗不足 1 分钟时精确到秒。
    """
    today = now_cn_dt.date()
    day_str = today.isoformat()
    base_8 = datetime(today.year, today.month, today.day, 8, 0, tzinfo=CN_TZ)
    window_end = min(
        datetime(today.year, today.month, today.day, 11, 0, tzinfo=CN_TZ),
        now_cn_dt,
    )

    salary_ledger_ids = {
        int(lid)
        for lid in session.scalars(
            select(SalaryPayment.ledger_entry_id).where(
                SalaryPayment.merchant_id == merchant_id,
                SalaryPayment.ledger_entry_id.is_not(None),
            )
        )
        if lid is not None
    }

    rows = list(
        session.execute(
            select(
                LedgerEntry.id,
                LedgerEntry.created_at,
                LedgerEntry.operator_id,
                LedgerEntry.reason,
                LedgerEntry.session_id,
            )
            .where(
                LedgerEntry.merchant_id == merchant_id,
                LedgerEntry.created_at >= f"{day_str}T00:00:00",
                LedgerEntry.created_at <= window_end.isoformat(timespec="seconds"),
            )
            .order_by(LedgerEntry.created_at.asc(), LedgerEntry.id.asc())
        )
    )

    # 每个事件: (dt, operator_id, reason, is_session)
    events: list[tuple[datetime, int, str, bool]] = []
    seen_keys: set[tuple] = set()
    for lid, created_at, op_id, reason, sid in rows:
        if int(lid) in salary_ledger_ids or op_id is None:
            continue
        if reason == "transfer_in":
            continue
        if reason == "normal_deduct" and sid is not None:
            key = ("sess", int(sid))
            if key in seen_keys:
                continue
            seen_keys.add(key)
        elif reason == "session_void" and sid is not None:
            key = ("void", int(sid), created_at[:19])
            if key in seen_keys:
                continue
            seen_keys.add(key)
        try:
            dt = parse_text(created_at).astimezone(CN_TZ).replace(microsecond=0)
        except ValueError:
            continue
        events.append((dt, int(op_id), reason, reason == "normal_deduct" and sid is not None))

    if not events:
        return base_8, {
            "detected": False,
            "mode": "fallback",
            "summary": "今日早间暂无经营流水，暂用默认结束时间 08:00:00",
            "night_operator": None,
            "night_end": None,
            "morning_operator": None,
            "morning_start": None,
            "overlap": False,
            "alt_end": None,
            "alt_label": None,
            "events": [],
        }

    op_ids = {op for _, op, _, _ in events}
    user_names = {
        int(u.id): (u.display_name or u.username)
        for u in session.scalars(
            select(User).where(User.merchant_id == merchant_id, User.id.in_(op_ids))
        )
    }

    # 1) 夜班主力（00:00~06:00）
    night_score: dict[int, int] = {}
    for dt, op, _reason, is_sess in events:
        if dt.hour < 6:
            night_score[op] = night_score.get(op, 0) + (3 if is_sess else 1)
    night_ops = {op for op, sc in night_score.items() if sc >= 2}

    # 2) 早班主力与各早班成员真实接班起点
    morning_ev_by_op: dict[int, list[tuple[datetime, int, str, bool]]] = {}
    for ev in events:
        dt, op, _reason, _is_sess = ev
        if op not in night_ops and (6, 30) <= (dt.hour, dt.minute) <= (10, 30):
            morning_ev_by_op.setdefault(op, []).append(ev)

    morning_starts: list[tuple[datetime, int]] = []
    morning_ops: set[int] = set()
    for op, evs in morning_ev_by_op.items():
        sess_evs = [
            e
            for e in evs
            if e[3] and (e[0].hour > 7 or (e[0].hour == 7 and e[0].minute >= 15))
        ]
        if not sess_evs:
            continue
        morning_ops.add(op)
        first_sess_dt = sess_evs[0][0]
        real_start = first_sess_dt
        for dt, _, _, _ in evs:
            if dt <= first_sess_dt and (first_sess_dt - dt).total_seconds() <= 30 * 60:
                real_start = dt
                break
        morning_starts.append((real_start, op))

    morning_starts.sort(key=lambda item: item[0])
    morning_start: datetime | None = morning_starts[0][0] if morning_starts else None
    morning_op: int | None = morning_starts[0][1] if morning_starts else None

    # 3) 夜班主力收尾时间
    night_last_sess: datetime | None = None
    for dt, op, _reason, is_sess in events:
        if op in night_ops and is_sess and (dt.hour < 9 or (dt.hour == 9 and dt.minute <= 30)):
            night_last_sess = dt

    night_end: datetime | None = None
    night_end_op: int | None = None
    for dt, op, _reason, _is_sess in events:
        if op not in night_ops:
            continue
        if dt.hour > 9 or (dt.hour == 9 and dt.minute > 30):
            break
        if morning_start is None or dt < morning_start:
            night_end = dt
            night_end_op = op
        elif night_last_sess is not None and dt <= night_last_sess + timedelta(minutes=20):
            night_end = dt
            night_end_op = op

    overlap = bool(night_end is not None and morning_start is not None and night_end >= morning_start)
    gap_right: datetime | None = morning_start
    if overlap and night_end is not None:
        gap_right = next(
            (dt for dt, op, _, _ in events if op in morning_ops and dt > night_end),
            None,
        )

    alt_end: str | None = None
    alt_label: str | None = None
    if night_end is None:
        chosen = base_8
        mode = "fallback"
        detected = False
    elif gap_right is None:
        if base_8 >= night_end:
            chosen = base_8
            detected = False
        else:
            chosen = min(now_cn_dt, _ceil_minute(night_end))
            detected = True
        mode = "no_morning"
    elif night_end < base_8 < gap_right:
        chosen = base_8
        mode = "default_in_gap"
        detected = True
    else:
        ceil_min = _ceil_minute(night_end)
        chosen = ceil_min if ceil_min < gap_right else night_end
        mode = "overlap_night_end" if overlap else "handover_gap"
        detected = True

    if overlap and morning_start is not None:
        alt_dt = morning_start - timedelta(seconds=1)
        alt_end = alt_dt.strftime("%Y-%m-%dT%H:%M:%S")
        alt_label = f"改用早班开始前 ({alt_dt.strftime('%H:%M:%S')})"

    night_name = user_names.get(night_end_op) if night_end_op is not None else None
    morning_name = user_names.get(morning_op) if morning_op is not None else None
    night_end_str = night_end.strftime("%H:%M:%S") if night_end is not None else None
    morning_start_str = morning_start.strftime("%H:%M:%S") if morning_start is not None else None
    chosen_str = chosen.strftime("%H:%M:%S")

    if mode == "handover_gap":
        summary = (
            f"已识别早晚班交接：夜班 {night_name} {night_end_str} 结束 → "
            f"早班 {morning_name} {morning_start_str} 接班，已自动设为 {chosen_str}"
        )
    elif mode == "overlap_night_end":
        summary = (
            f"检测到早晚班重叠：早班 {morning_name} {morning_start_str} 提前上线，"
            f"夜班 {night_name} {night_end_str} 收尾，已优先切至夜班收尾后 {chosen_str}"
        )
    elif mode == "default_in_gap":
        summary = (
            f"默认 08:00:00 正好落在交接空窗内"
            f"（夜班 {night_name} {night_end_str} 结束 → 早班 {morning_name} {morning_start_str} 接班）"
        )
    elif mode == "no_morning":
        summary = (
            f"暂未检测到早班接班（夜班 {night_name} 最后操作 {night_end_str}），"
            f"已设为 {chosen_str}"
        )
    else:
        summary = "未检测到明显夜班交接，暂用默认结束时间 08:00:00"

    # 取切点前后各最多 6 条核心事件用于看板一键核对
    before_events = [ev for ev in events if ev[0] <= chosen][-6:]
    after_events = [ev for ev in events if ev[0] > chosen][:6]
    preview_events: list[dict] = []
    for dt, op, reason, _is_sess in before_events + after_events:
        shift_tag = "夜班" if op in night_ops else ("早班" if op in morning_ops else "")
        preview_events.append(
            {
                "time": dt.strftime("%H:%M:%S"),
                "operator_name": user_names.get(op, f"#{op}"),
                "reason_label": _HANDOVER_REASON_LABELS.get(reason, reason),
                "is_after": dt > chosen,
                "shift_tag": shift_tag,
            }
        )

    return chosen, {
        "detected": detected,
        "mode": mode,
        "summary": summary,
        "night_operator": night_name,
        "night_end": night_end_str,
        "morning_operator": morning_name,
        "morning_start": morning_start_str,
        "overlap": overlap,
        "alt_end": alt_end,
        "alt_label": alt_label,
        "events": preview_events,
    }


def next_window(
    session: Session, merchant_id: int, now_dt: datetime | None = None
) -> dict:
    """「续接上次发薪」建议区间：起点接上次发薪结束后的下一秒，终点自动识别早晚班交接点（回落今天 08:00）。

    若上次结束已晚于建议终点，则终点顺延到当前时间（避免夹成 0 秒空区间）。
    没有未冲销发放记录时，回落到汇总默认「昨天 08:00 ～ 建议终点」。
    """
    now_cn_dt = (now_dt or now_cn()).astimezone(CN_TZ).replace(microsecond=0)
    today = now_cn_dt.date()
    base_8 = datetime(today.year, today.month, today.day, 8, 0, tzinfo=CN_TZ)
    end_dt, handover = _detect_morning_handover(session, merchant_id, now_cn_dt)

    anchor_end = session.scalar(
        select(func.max(SalaryPayment.period_end)).where(
            SalaryPayment.merchant_id == merchant_id,
            SalaryPayment.voided_at.is_(None),
        )
    )

    start_dt: datetime | None = None
    source = "default"
    if anchor_end:
        try:
            start_dt = parse_text(anchor_end) + timedelta(seconds=1)
        except ValueError:
            start_dt = None
        else:
            source = "last_paid"
            if start_dt > end_dt:
                end_dt = max(start_dt, now_cn_dt)
                handover = {
                    **handover,
                    "detected": False,
                    "mode": "already_past",
                    "summary": "上次发薪已覆盖今日早班交接点，结束时间已顺延至当前时间",
                    "overlap": False,
                    "alt_end": None,
                    "alt_label": None,
                }
    if start_dt is None:
        start_dt = base_8 - timedelta(days=1)
        source = "default"

    return {
        "start": start_dt.strftime("%Y-%m-%dT%H:%M:%S"),
        "end": end_dt.strftime("%Y-%m-%dT%H:%M:%S"),
        "source": source,
        "anchor_end": anchor_end,
        "handover": handover,
    }


def bind(
    session: Session,
    actor: Actor,
    user_id: int,
    player_id: int | None,
    *,
    pay_method: str = "deposit",
) -> dict:
    """设置店员发薪方式：押金账户（绑定玩家，player_id 为空表示解绑）或微信转账（不入押金）。"""
    merchant_id = actor.merchant_id
    user = session.get(User, int(user_id))
    if user is None or int(user.merchant_id) != merchant_id:
        raise NotFoundError("找不到该店员")
    method = "wechat" if pay_method == "wechat" else "deposit"
    if method == "wechat":
        user.salary_pay_method = "wechat"
        user.salary_player_id = None
    else:
        user.salary_pay_method = "deposit"
        if player_id is not None:
            get_player(session, int(player_id), merchant_id)
            user.salary_player_id = int(player_id)
        else:
            user.salary_player_id = None
    session.flush()
    return {
        "user_id": user_id,
        "salary_pay_method": user.salary_pay_method,
        "salary_player_id": user.salary_player_id,
    }


def pay(
    session: Session,
    actor: Actor,
    date_from: str | None,
    date_to: str | None,
    user_ids: list[int],
    note: str = "",
) -> dict:
    """给选定店员按区间分红加押金发工资；整批同事务，任一校验不过则全部回滚。"""
    merchant_id = actor.merchant_id
    start_text, end_text = summary_service.parse_bounds(date_from, date_to)
    wage_date = start_text[:10]
    summary_data = summary_service.operator_summary(
        session, merchant_id, start_text, end_text, exclude_hidden=True
    )
    dividends: dict[int, int] = {}
    for row in summary_data["rows"]:
        user = row["user"]
        if user and int(row["dividend_cents"]) > 0:
            dividends[int(user["id"])] = int(row["dividend_cents"])

    clean_note = clean_text(note, "备注", 200) or f"工资 {wage_date}"
    batch_id = uuid4().hex
    paid_lines: list[dict] = []
    seen: set[int] = set()

    for raw_id in user_ids:
        user_id = int(raw_id)
        if user_id in seen:
            continue
        seen.add(user_id)

        amount_cents = dividends.get(user_id, 0)
        if amount_cents <= 0:
            raise AppError("选中的人里有该区间工资为 0 的，请刷新后重试")

        user = session.get(User, user_id)
        if user is None or int(user.merchant_id) != merchant_id:
            raise NotFoundError("找不到该店员")
        name = user.display_name or user.username
        method = "wechat" if user.salary_pay_method == "wechat" else "deposit"

        already = session.scalar(
            select(SalaryPayment.id).where(
                SalaryPayment.merchant_id == merchant_id,
                SalaryPayment.user_id == user_id,
                SalaryPayment.wage_date == wage_date,
                SalaryPayment.voided_at.is_(None),
            )
        )
        if already is not None:
            raise AppError(f"{name} 在 {wage_date} 已发过工资，如需重发请先撤销那笔")

        if method == "deposit":
            if not user.salary_player_id:
                raise AppError(f"{name} 还没有绑定工资账户，请先绑定")
            player_id = int(user.salary_player_id)
            get_player(session, player_id, merchant_id)
            result = deposits.add_deposit(
                session, actor, player_id, amount_cents, clean_note, apply_campaign=False
            )
            entry_id: int | None = int(result["entry"]["id"])
            sp_player_id: int | None = player_id
        else:
            sp_player_id = None
            entry_id = None

        session.add(
            SalaryPayment(
                merchant_id=merchant_id,
                user_id=user_id,
                player_id=sp_player_id,
                pay_method=method,
                amount_cents=amount_cents,
                wage_date=wage_date,
                period_start=start_text,
                period_end=end_text,
                batch_id=batch_id,
                ledger_entry_id=entry_id,
                paid_by=actor.id,
                note=clean_note,
                created_at=now_text(),
            )
        )
        paid_lines.append(
            {
                "user_id": user_id,
                "display_name": name,
                "pay_method": method,
                "player_id": sp_player_id,
                "amount_cents": amount_cents,
                "ledger_entry_id": entry_id,
            }
        )

    if not paid_lines:
        raise AppError("没有需要发放的工资")

    session.flush()
    totals = summary_data["totals"]
    cf_entry = channel_finance.sync_from_salary_pay(
        session,
        actor,
        wage_date=wage_date,
        period_start=start_text,
        period_end=end_text,
        tea_cents=int(totals["tea_cents"]),
        dividend_cents=int(totals["dividend_cents"]),
    )
    deposit_total_cents = sum(
        line["amount_cents"] for line in paid_lines if line["pay_method"] == "deposit"
    )
    wechat_total_cents = sum(
        line["amount_cents"] for line in paid_lines if line["pay_method"] == "wechat"
    )
    return {
        "batch_id": batch_id,
        "wage_date": wage_date,
        "lines": paid_lines,
        "total_cents": sum(line["amount_cents"] for line in paid_lines),
        "deposit_total_cents": deposit_total_cents,
        "wechat_total_cents": wechat_total_cents,
        "channel_income_cents": int(cf_entry.amount_cents),
    }


def void_batch(session: Session, actor: Actor, batch_id: str, note: str = "") -> dict:
    """整批撤销：押金行退押金，微信转账行仅作废记录；整批同事务。"""
    merchant_id = actor.merchant_id
    payments = list(
        session.scalars(
            select(SalaryPayment).where(
                SalaryPayment.merchant_id == merchant_id,
                SalaryPayment.batch_id == batch_id,
                SalaryPayment.voided_at.is_(None),
            )
        )
    )
    if not payments:
        raise AppError("这批工资没有可撤销的记录（可能已撤销或不存在）")

    clean_note = clean_text(note, "备注", 200)
    voided: list[dict] = []
    refund_total_cents = 0
    wechat_voided_total_cents = 0
    for sp in payments:
        amount_cents = int(sp.amount_cents)
        method = sp.pay_method or "deposit"
        if method != "wechat" and sp.player_id is not None:
            label = f"撤销工资 {sp.wage_date}"
            if clean_note:
                label = f"{label}：{clean_note}"
            deposits.refund(session, actor, int(sp.player_id), amount_cents, label)
            refund_total_cents += amount_cents
        else:
            wechat_voided_total_cents += amount_cents
        sp.voided_at = now_text()
        sp.voided_by = actor.id
        voided.append(
            {
                "user_id": int(sp.user_id),
                "pay_method": method,
                "player_id": int(sp.player_id) if sp.player_id is not None else None,
                "amount_cents": amount_cents,
            }
        )

    session.flush()
    for wage_date in {sp.wage_date for sp in payments}:
        still_live = session.scalar(
            select(SalaryPayment.id).where(
                SalaryPayment.merchant_id == merchant_id,
                SalaryPayment.wage_date == wage_date,
                SalaryPayment.voided_at.is_(None),
            )
        )
        if still_live is None:
            channel_finance.void_from_salary(
                session, actor, wage_date=wage_date, note=clean_note
            )

    return {
        "batch_id": batch_id,
        "voided": voided,
        "total_cents": sum(item["amount_cents"] for item in voided),
        "refund_total_cents": refund_total_cents,
        "wechat_voided_total_cents": wechat_voided_total_cents,
    }


def _user_brief(user: User | None) -> dict | None:
    if user is None:
        return None
    return {
        "id": int(user.id),
        "username": user.username,
        "display_name": user.display_name or user.username,
    }


def list_records(
    session: Session,
    merchant_id: int,
    *,
    page: int = 1,
    page_size: int = 20,
    status: str = "all",
    user_id: int | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict:
    """按发薪批次分页查询历史发工资记录，附带当前筛选条件下的汇总。"""
    clean_status = status if status in ("all", "live", "voided") else "all"
    from_day = (date_from or "").strip()[:10]
    to_day = (date_to or "").strip()[:10]

    conds = [SalaryPayment.merchant_id == merchant_id]
    if clean_status == "live":
        conds.append(SalaryPayment.voided_at.is_(None))
    elif clean_status == "voided":
        conds.append(SalaryPayment.voided_at.is_not(None))
    if user_id is not None:
        conds.append(SalaryPayment.user_id == int(user_id))
    if from_day:
        conds.append(SalaryPayment.wage_date >= from_day)
    if to_day:
        conds.append(SalaryPayment.wage_date <= to_day)

    batch_key = case(
        (SalaryPayment.batch_id != "", SalaryPayment.batch_id),
        else_=cast(SalaryPayment.id, String),
    )

    summary_row = session.execute(
        select(
            func.coalesce(
                func.sum(
                    case(
                        (SalaryPayment.voided_at.is_(None), SalaryPayment.amount_cents),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (SalaryPayment.voided_at.is_not(None), SalaryPayment.amount_cents),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(case((SalaryPayment.voided_at.is_(None), 1), else_=0)),
                0,
            ),
            func.coalesce(
                func.sum(case((SalaryPayment.voided_at.is_not(None), 1), else_=0)),
                0,
            ),
            func.count(
                func.distinct(
                    case((SalaryPayment.voided_at.is_(None), batch_key), else_=None)
                )
            ),
            func.count(func.distinct(batch_key)),
        ).where(*conds)
    ).one()

    total_batches = int(summary_row[5] or 0)
    summary = {
        "live_total_cents": int(summary_row[0] or 0),
        "voided_total_cents": int(summary_row[1] or 0),
        "live_payment_count": int(summary_row[2] or 0),
        "voided_payment_count": int(summary_row[3] or 0),
        "live_batch_count": int(summary_row[4] or 0),
    }

    if total_batches == 0:
        return {
            "items": [],
            "total": 0,
            "page": page,
            "page_size": page_size,
            "summary": summary,
        }

    offset = (page - 1) * page_size
    page_keys = list(
        session.scalars(
            select(batch_key)
            .where(*conds)
            .group_by(batch_key)
            .order_by(
                desc(func.max(SalaryPayment.created_at)),
                desc(func.max(SalaryPayment.id)),
            )
            .offset(offset)
            .limit(page_size)
        )
    )
    if not page_keys:
        return {
            "items": [],
            "total": total_batches,
            "page": page,
            "page_size": page_size,
            "summary": summary,
        }

    rows = list(
        session.scalars(
            select(SalaryPayment)
            .where(
                SalaryPayment.merchant_id == merchant_id,
                batch_key.in_(page_keys),
            )
            .order_by(desc(SalaryPayment.amount_cents), SalaryPayment.id)
        )
    )

    user_ids: set[int] = set()
    player_ids: set[int] = set()
    ledger_ids: set[int] = set()
    for sp in rows:
        user_ids.add(int(sp.user_id))
        if sp.player_id is not None:
            player_ids.add(int(sp.player_id))
        if sp.paid_by:
            user_ids.add(int(sp.paid_by))
        if sp.voided_by:
            user_ids.add(int(sp.voided_by))
        if sp.ledger_entry_id:
            ledger_ids.add(int(sp.ledger_entry_id))

    ledger_operators: dict[int, int] = {}
    if ledger_ids:
        for entry_id, op_id in session.execute(
            select(LedgerEntry.id, LedgerEntry.operator_id).where(
                LedgerEntry.merchant_id == merchant_id,
                LedgerEntry.id.in_(ledger_ids),
            )
        ):
            if op_id is not None:
                ledger_operators[int(entry_id)] = int(op_id)
                user_ids.add(int(op_id))

    users = (
        {
            int(u.id): u
            for u in session.scalars(
                select(User).where(User.merchant_id == merchant_id, User.id.in_(user_ids))
            )
        }
        if user_ids
        else {}
    )
    players = (
        {
            int(p.id): p
            for p in session.scalars(
                select(Player).where(
                    Player.merchant_id == merchant_id, Player.id.in_(player_ids)
                )
            )
        }
        if player_ids
        else {}
    )

    grouped: dict[str, list[SalaryPayment]] = {key: [] for key in page_keys}
    for sp in rows:
        key = sp.batch_id if sp.batch_id else str(sp.id)
        if key in grouped:
            grouped[key].append(sp)

    items: list[dict] = []
    for key in page_keys:
        group = grouped.get(key) or []
        if not group:
            continue
        first = group[0]
        is_voided = all(sp.voided_at is not None for sp in group)
        paid_by_id = next((int(sp.paid_by) for sp in group if sp.paid_by), None)
        if paid_by_id is None:
            paid_by_id = next(
                (
                    ledger_operators[int(sp.ledger_entry_id)]
                    for sp in group
                    if sp.ledger_entry_id and int(sp.ledger_entry_id) in ledger_operators
                ),
                None,
            )
        voided_at = next((sp.voided_at for sp in group if sp.voided_at), None)
        voided_by_id = next((int(sp.voided_by) for sp in group if sp.voided_by), None)

        lines: list[dict] = []
        for sp in group:
            method = sp.pay_method or "deposit"
            player = players.get(int(sp.player_id)) if sp.player_id is not None else None
            lines.append(
                {
                    "id": int(sp.id),
                    "user": _user_brief(users.get(int(sp.user_id))),
                    "pay_method": method,
                    "player": (
                        {
                            "id": int(sp.player_id),
                            "game_id": player.game_id if player else f"#{sp.player_id}",
                        }
                        if sp.player_id is not None
                        else None
                    ),
                    "amount_cents": int(sp.amount_cents),
                    "ledger_entry_id": int(sp.ledger_entry_id) if sp.ledger_entry_id else None,
                }
            )

        items.append(
            {
                "batch_id": first.batch_id or str(first.id),
                "wage_date": first.wage_date,
                "period_start": first.period_start,
                "period_end": first.period_end,
                "created_at": first.created_at,
                "note": first.note,
                "status": "voided" if is_voided else "live",
                "total_cents": sum(int(sp.amount_cents) for sp in group),
                "people_count": len(group),
                "paid_by": _user_brief(users.get(paid_by_id)) if paid_by_id else None,
                "voided_at": voided_at,
                "voided_by": _user_brief(users.get(voided_by_id)) if voided_by_id else None,
                "lines": lines,
            }
        )

    return {
        "items": items,
        "total": total_batches,
        "page": page,
        "page_size": page_size,
        "summary": summary,
    }


def get_quick_link(session: Session, actor: Actor) -> dict:
    """获取当前管理员的微信快捷发薪密钥（未生成时返回 None）。"""
    user = session.get(User, int(actor.id))
    if user is None or int(user.merchant_id) != actor.merchant_id:
        raise NotFoundError("找不到该账号")
    return {"token": user.salary_quick_token}


def ensure_quick_link(session: Session, actor: Actor, *, reset: bool = False) -> dict:
    """生成或重置当前管理员的微信快捷发薪密钥（重置后旧链接立即失效）。"""
    user = session.get(User, int(actor.id))
    if user is None or int(user.merchant_id) != actor.merchant_id:
        raise NotFoundError("找不到该账号")
    if reset or not user.salary_quick_token:
        user.salary_quick_token = secrets.token_urlsafe(24)
        session.flush()
    return {"token": user.salary_quick_token}


def _resolve_quick_actor(session: Session, token: str | None) -> tuple[Actor, str]:
    clean_token = (token or "").strip()
    if not clean_token:
        raise AuthError("快捷发薪链接无效或已失效，请前往看板重新获取")
    user = session.scalar(
        select(User).where(User.salary_quick_token == clean_token)
    )
    if (
        user is None
        or not bool(user.is_active)
        or user.deleted_at is not None
        or user.role != "admin"
        or not bool(user.can_pay_salary)
        or bool(user.is_superadmin)
    ):
        raise AuthError("快捷发薪链接无效或已失效，请前往看板重新获取")
    merchant = session.get(Merchant, int(user.merchant_id))
    if merchant is None or merchant.status != "active":
        raise AuthError("快捷发薪链接无效或已失效，请前往看板重新获取")
    actor = Actor(
        id=int(user.id),
        username=user.username,
        display_name=user.display_name or user.username,
        role=user.role,
        merchant_id=int(user.merchant_id),
        merchant_name=merchant.name,
        is_superadmin=False,
        can_edit_ledger_operator=bool(user.can_edit_ledger_operator),
        can_pay_salary=True,
    )
    return actor, merchant.name


def quick_bootstrap(
    session: Session,
    token: str | None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict:
    """微信快捷发薪页免登加载：自动续接上次发薪窗口（或按传入时段刷新），返回汇总与发薪预览。"""
    actor, shop_name = _resolve_quick_actor(session, token)
    if date_from and date_to:
        start_text, end_text = summary_service.parse_bounds(date_from, date_to)
        window = {
            "start": start_text,
            "end": end_text,
            "source": "manual",
            "anchor_end": None,
            "handover": None,
        }
    else:
        window = next_window(session, actor.merchant_id)
        start_text = window["start"]
        end_text = window["end"]

    summary_data = summary_service.operator_summary(
        session, actor.merchant_id, start_text, end_text, exclude_hidden=True
    )
    preview_data = preview(session, actor.merchant_id, start_text, end_text)
    return {
        "shop_name": shop_name,
        "operator_name": actor.display_name,
        "window": window,
        "summary": summary_data,
        "preview": preview_data,
    }


def quick_pay(
    session: Session,
    token: str | None,
    date_from: str | None,
    date_to: str | None,
    user_ids: list[int],
    note: str = "",
) -> dict:
    """微信快捷发薪页免登发薪：严格校验专属密钥权限后复用 pay() 逻辑。"""
    actor, _ = _resolve_quick_actor(session, token)
    return pay(session, actor, date_from, date_to, user_ids, note)


def quick_player_options(
    session: Session,
    token: str | None,
    *,
    keyword: str = "",
    limit: int = 20,
) -> list[dict]:
    """微信快捷发薪页搜索本门店玩家账户（用于切换/绑定到账账户）。"""
    actor, _ = _resolve_quick_actor(session, token)
    return list_player_options(
        session,
        actor.merchant_id,
        keyword=keyword,
        limit=limit,
    )


def quick_bind(
    session: Session,
    token: str | None,
    user_id: int,
    player_id: int | None,
    *,
    pay_method: str = "deposit",
) -> dict:
    """微信快捷发薪页修改店员发薪方式/绑定到账账户。"""
    actor, _ = _resolve_quick_actor(session, token)
    return bind(session, actor, user_id, player_id, pay_method=pay_method)
