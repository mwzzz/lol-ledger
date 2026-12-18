"""截图识别玩家：调用视觉模型，只返回候选，不写业务数据。"""

from __future__ import annotations

import base64
import json
import logging
import time
from collections import deque
from threading import Lock

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.deps import Actor
from app.errors import AppError, RateLimitError
from app.services.ai_matching import (
    clean_name,
    filter_recognized,
    match_players,
)

logger = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_PLAYERS = 10
MAX_MODEL_PLAYERS = 20
RATE_LIMIT = 10
RATE_WINDOW_SECONDS = 60

SYSTEM_PROMPT = (
    "你是英雄联盟客户端截图信息提取助手。"
    "只提取截图中真实存在的玩家名，不猜测、不补全、不翻译。"
    "只输出 JSON，不要输出任何解释。"
)

USER_PROMPT = """请读取这张英雄联盟对局截图，提取所有真实玩家名。

规则：
1. 双方队伍都算，只提取玩家名，不提取房间名、段位、胜场、等级、数字、头像文字或按钮文字。
2. 忽略「空」「加入」「邀请」「邀请玩家」「观战者」「队伍1」「队伍2」等界面文字。
3. 保留名字里的中文、英文、数字、符号和尾部标点；不要改写、不要翻译、不要补全。
4. 看不清或不确定的名字不要编造，把 confidence 填低一些。
5. tag 是名字后面的 #1234 部分；截图里没有就填 null。

只返回如下 json 结构：
{"players":[{"name":"玩家名","tag":null,"team":1,"confidence":0.95}]}
"""

MATCH_TEAM_LIMIT = 5

MATCH_SYSTEM_PROMPT = (
    "你是英雄联盟对局结算战绩图识别助手。"
    "精准提取胜方与败方的玩家名，严格区分胜负阵营，不猜测、不补全被省略号截断的文字。"
    "只输出 JSON，不要输出任何解释。"
)

MATCH_USER_PROMPT = """请读取这张英雄联盟 / WeGame 战绩结算截图，分别提取「胜方」和「败方」的所有玩家名。

关键规则：
1. 注意看分组标题文字「胜方 / Victory」与「败方 / Defeat」来区分胜负！很多截图里「败方」在上面、「胜方」在下面，千万不要按上下顺序猜测！
2. 忽略 MVP、SVP、KDA、金钱、英雄伤害、评价分数、时间、段位、头像文字等界面干扰信息。
3. 保留名字里的中文、英文、数字、符号、#数字后缀以及尾部截断省略号（如 #45...），不要自行脑补改写。
4. 看不清或不确定时把 confidence 填低一些；tag 为 # 后的编号，没有或被截断时填 null 均可。

只返回如下 json 结构：
{"winners":[{"name":"玩家名","tag":null,"confidence":0.95}],"losers":[{"name":"玩家名","tag":null,"confidence":0.95}]}
"""

_rate_lock = Lock()
_rate_calls: dict[int, deque[float]] = {}


class AiUnavailableError(AppError):
    status_code = 503


class AiTimeoutError(AppError):
    status_code = 504


class AiResponseError(AppError):
    status_code = 502


def reset_rate_limit() -> None:
    with _rate_lock:
        _rate_calls.clear()


def status_payload() -> dict:
    return {
        "enabled": settings.ai_ready,
        "model": settings.ai_model if settings.ai_ready else "",
    }


def _check_rate(user_id: int) -> None:
    now = time.monotonic()
    with _rate_lock:
        calls = _rate_calls.setdefault(user_id, deque())
        while calls and now - calls[0] > RATE_WINDOW_SECONDS:
            calls.popleft()
        if len(calls) >= RATE_LIMIT:
            raise RateLimitError("识别太频繁，请稍后再试")
        calls.append(now)


def _image_mime(content: bytes) -> str:
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    raise AppError("请上传 jpg、png、webp 或 gif 图片")


def _validate_image(content: bytes) -> str:
    if not content:
        raise AppError("图片是空的")
    if len(content) > MAX_IMAGE_BYTES:
        raise AppError("图片不能超过 5MB")
    return _image_mime(content)


def _extract_json_object(content: str) -> dict:
    text = content.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise AiResponseError("AI 返回格式不正确，请手动选人")
    try:
        payload = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise AiResponseError("AI 返回格式不正确，请手动选人") from exc
    if not isinstance(payload, dict):
        raise AiResponseError("AI 返回格式不正确，请手动选人")
    return payload


def _normalize_raw_list(rows: object, *, fixed_team: int | None = None) -> list[dict]:
    if not isinstance(rows, list):
        raise AiResponseError("AI 返回格式不正确，请手动选人")
    raw: list[dict] = []
    for row in rows[:MAX_MODEL_PLAYERS]:
        if not isinstance(row, dict):
            continue
        name = clean_name(row.get("name"))
        if not name:
            continue
        raw.append(
            {
                "name": name,
                "tag": row.get("tag"),
                "team": fixed_team if fixed_team is not None else row.get("team"),
                "confidence": row.get("confidence"),
            }
        )
    return filter_recognized(raw)


def _parse_model_content(content: str) -> list[dict]:
    payload = _extract_json_object(content)
    return _normalize_raw_list(payload.get("players"))


def _parse_match_content(content: str) -> tuple[list[dict], list[dict]]:
    payload = _extract_json_object(content)
    winners = _normalize_raw_list(payload.get("winners"), fixed_team=1)
    losers = _normalize_raw_list(payload.get("losers"), fixed_team=2)
    return winners, losers


def _call_vision_model(
    image_bytes: bytes,
    mime: str,
    *,
    system_prompt: str,
    user_prompt: str,
    parser,
):
    if not settings.ai_ready:
        raise AiUnavailableError("AI 识别未启用，请手动选人")

    url = settings.ai_base_url.rstrip("/") + "/chat/completions"
    encoded = base64.b64encode(image_bytes).decode("ascii")
    payload = {
        "model": settings.ai_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_prompt},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{mime};base64,{encoded}",
                            "detail": "high",
                        },
                    },
                ],
            },
        ],
        "temperature": 0,
        "max_tokens": 2500,
        "stream": False,
        "response_format": {"type": "json_object"},
    }
    if settings.ai_enable_thinking is not None:
        # 千问等混合思考模型关闭后能显著降低延迟；None 表示不传该参数。
        payload["enable_thinking"] = settings.ai_enable_thinking
    headers = {
        "Authorization": f"Bearer {settings.ai_api_key.strip()}",
        "Content-Type": "application/json",
    }

    for attempt in range(2):
        try:
            # trust_env=False：部分环境 NO_PROXY 带 "[::1]"，httpx 0.28 解析时会直接抛 InvalidURL。
            with httpx.Client(
                timeout=settings.ai_timeout_seconds, trust_env=False
            ) as client:
                response = client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise AiTimeoutError("识别超时，请换一张图或手动选人") from exc
        except httpx.HTTPError as exc:
            logger.warning("AI 请求失败：%s", type(exc).__name__)
            raise AiUnavailableError("AI 服务连接失败，请手动选人") from exc

        if response.status_code in (401, 403):
            logger.error("AI 鉴权失败，请检查 AI_API_KEY")
            raise AiUnavailableError("AI 服务配置有误，请手动选人")
        if response.status_code >= 400:
            logger.warning("AI 服务返回 %s", response.status_code)
            raise AiUnavailableError("AI 服务暂时不可用，请手动选人")

        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise AiResponseError("AI 返回格式不正确，请手动选人") from exc
        if not isinstance(content, str):
            raise AiResponseError("AI 返回格式不正确，请手动选人")

        try:
            return parser(content)
        except AiResponseError:
            # 视觉模型偶发把 token 花在推理上导致 JSON 截断，重试一次通常就正常。
            if attempt == 0:
                logger.warning(
                    "AI 返回内容无法解析，重试一次（长度 %s）", len(content)
                )
                continue
            raise

    raise AiResponseError("AI 返回格式不正确，请手动选人")


def _call_model(image_bytes: bytes, mime: str) -> list[dict]:
    return _call_vision_model(
        image_bytes,
        mime,
        system_prompt=SYSTEM_PROMPT,
        user_prompt=USER_PROMPT,
        parser=_parse_model_content,
    )


def recognize_players(
    session: Session,
    actor: Actor,
    *,
    content: bytes,
) -> dict:
    started = time.monotonic()
    _check_rate(actor.id)
    mime = _validate_image(content)
    recognized = filter_recognized(_call_model(content, mime))

    if not recognized:
        raise AiResponseError("没有识别到玩家，请换一张截图或手动选人")

    warnings: list[str] = []
    if len(recognized) > MAX_PLAYERS:
        warnings.append(
            f"识别到 {len(recognized)} 个名字，超过 {MAX_PLAYERS} 人，只保留前 {MAX_PLAYERS} 个"
        )
        recognized = recognized[:MAX_PLAYERS]
    elif len(recognized) != MAX_PLAYERS:
        warnings.append(f"识别到 {len(recognized)} 个玩家，请确认是否完整")

    items = match_players(session, actor, recognized)
    elapsed_ms = int((time.monotonic() - started) * 1000)
    logger.info(
        "AI 识别完成 merchant=%s user=%s count=%s elapsed=%sms",
        actor.merchant_id,
        actor.id,
        len(items),
        elapsed_ms,
    )
    return {
        "items": items,
        "count": len(items),
        "warnings": warnings,
        "elapsed_ms": elapsed_ms,
    }


def recognize_match_result(
    session: Session,
    actor: Actor,
    *,
    content: bytes,
) -> dict:
    """识别战绩结算截图中的胜方 5 人与败方 5 人，分别匹配玩家库（含免茶水玩家）。"""
    started = time.monotonic()
    _check_rate(actor.id)
    mime = _validate_image(content)
    winners_raw, losers_raw = _call_vision_model(
        content,
        mime,
        system_prompt=MATCH_SYSTEM_PROMPT,
        user_prompt=MATCH_USER_PROMPT,
        parser=_parse_match_content,
    )
    if not winners_raw and not losers_raw:
        raise AiResponseError("没有识别到对局战绩，请确认截图包含胜方和败方玩家列表")

    warnings: list[str] = []
    if len(winners_raw) > MATCH_TEAM_LIMIT:
        warnings.append(f"胜方识别到 {len(winners_raw)} 人，仅保留前 {MATCH_TEAM_LIMIT} 名")
        winners_raw = winners_raw[:MATCH_TEAM_LIMIT]
    elif len(winners_raw) != MATCH_TEAM_LIMIT:
        warnings.append(f"胜方仅识别到 {len(winners_raw)} 名玩家，请手动补齐至 5 人")

    if len(losers_raw) > MATCH_TEAM_LIMIT:
        warnings.append(f"败方识别到 {len(losers_raw)} 人，仅保留前 {MATCH_TEAM_LIMIT} 名")
        losers_raw = losers_raw[:MATCH_TEAM_LIMIT]
    elif len(losers_raw) != MATCH_TEAM_LIMIT:
        warnings.append(f"败方仅识别到 {len(losers_raw)} 名玩家，请手动补齐至 5 人")

    winner_items = match_players(session, actor, winners_raw)
    loser_items = match_players(session, actor, losers_raw)
    elapsed_ms = int((time.monotonic() - started) * 1000)
    logger.info(
        "AI 战绩识别完成 merchant=%s user=%s win=%s loss=%s elapsed=%sms",
        actor.merchant_id,
        actor.id,
        len(winner_items),
        len(loser_items),
        elapsed_ms,
    )
    return {
        "model": settings.ai_model,
        "winners": winner_items,
        "losers": loser_items,
        "warnings": warnings,
        "elapsed_ms": elapsed_ms,
    }
