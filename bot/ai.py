"""المساعد الذكي (Mistral): نص وصور، بحد يومي لكل طالب."""

import base64
import json
import logging
import re

import aiohttp

from bot import points
from bot.config import config
from bot.reader import OPTION_ROOM, draft
from bot.store import store
from bot.texts import AI_READER, AI_SYSTEM
from bot.ui import clip, plain_math

log = logging.getLogger(__name__)

API = "https://api.mistral.ai/v1/"
DAILY_LIMIT = 20
QUESTION_LIMIT = 3000
READ_LIMIT = 20_000
PDF_PAGES = 10
MEMORY = 6  # آخر 3 أسئلة وأجوبتها، حتى يفهم «اشرحها أكثر»

_session: aiohttp.ClientSession | None = None


class AIError(Exception):
    """الرسالة نفسها تنعرض للطالب. down يعني العطل من عندنا (مفتاح، رصيد) والمؤسس لازم يدري."""

    def __init__(self, text: str, down: bool = False) -> None:
        super().__init__(text)
        self.down = down


def available() -> bool:
    return bool(config.mistral_key)


def daily_limit() -> int:
    return int(store.get("ai_daily_limit", DAILY_LIMIT))


async def left(user_id: int) -> int:
    return max(daily_limit() - await points.counted(user_id, "ai"), 0)


async def close() -> None:
    global _session
    if _session:
        await _session.close()
        _session = None


def user_turn(text: str, picture: bytes | None) -> dict:
    if not picture:
        return {"role": "user", "content": text}
    data = base64.b64encode(picture).decode()
    return {"role": "user", "content": [
        {"type": "text", "text": text or "اشرحلي وحل اللي بالصورة."},
        {"type": "image_url", "image_url": f"data:image/jpeg;base64,{data}"},
    ]}


async def answer(text: str, picture: bytes | None = None, history: list[dict] | None = None) -> str:
    messages = [{"role": "system", "content": AI_SYSTEM}, *(history or [])[-MEMORY:], user_turn(text, picture)]
    return await _chat({"messages": messages, "max_tokens": 1200, "temperature": 0.3})


async def _post(path: str, body: dict, seconds: int = 60) -> dict:
    """طلب لـ Mistral. أي عطل يرجع كرسالة مفهومة، والتفاصيل بالسجل."""
    global _session
    if not available():
        raise AIError("المساعد الذكي مو مفعّل حالياً.")
    if _session is None:
        _session = aiohttp.ClientSession()
    try:
        async with _session.post(API + path, json=body, headers={"Authorization": f"Bearer {config.mistral_key}"},
                                 timeout=aiohttp.ClientTimeout(total=seconds)) as reply:
            if reply.status == 200:
                return await reply.json()
            log.error("Mistral رد %s: %s", reply.status, (await reply.text())[:300])
            if reply.status == 429:
                raise AIError("ضغط هواية على المساعد هسه. جرب بعد دقيقة.")
            raise AIError("المساعد واگع حالياً. وصل خبر للإدارة.", down=True)
    except (aiohttp.ClientError, TimeoutError) as error:
        log.error("ما وصلت لـ Mistral: %s", type(error).__name__)
        raise AIError("المساعد تأخر وما رد. جرب مرة ثانية.") from error
    except ValueError as error:
        log.exception("جواب Mistral مو مفهوم")
        raise AIError("ما طلع جواب. جرب مرة ثانية.") from error


async def _chat(body: dict, seconds: int = 60) -> str:
    data = await _post("chat/completions", {"model": config.mistral_model, **body}, seconds)
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        log.error("جواب Mistral مو مفهوم: %s", str(data)[:300])
        raise AIError("ما طلع جواب. جرب مرة ثانية.") from error
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content)
    if not content or not content.strip():
        raise AIError("ما طلع جواب. جرب تكتب السؤال بطريقة ثانية.")
    return content.strip()


# ---------------------------------------------------------------- قراءة الأسئلة للكادر

async def read_questions(text: str = "", picture: bytes | None = None) -> list[dict]:
    """يطلع الأسئلة من صورة ورقة أو نص مو مرتب. الأدمن يراجعها قبل ما تنحفظ."""
    turn = user_turn(text[:READ_LIMIT] or "طلع الأسئلة من هالصورة.", picture)
    found = await _chat({
        "messages": [{"role": "system", "content": AI_READER}, turn],
        "max_tokens": 8000, "temperature": 0, "response_format": {"type": "json_object"},
    }, seconds=150)
    items = drafts_in(found)
    if not items:
        raise AIError("ما لگيت أسئلة واضحة. صوّر أقرب وبضوء زين، أو اكتبها.")
    return items


def drafts_in(answer: str) -> list[dict]:
    """JSON الذكاء → مسودات سليمة. أي شي مو مضبوط ينترك."""
    match = re.search(r"\{.*\}", answer, re.S)
    try:
        rows = json.loads(match[0])["questions"] if match else []
    except (ValueError, KeyError, TypeError):
        return []
    items = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not str(row.get("q") or "").strip():
            continue
        given = row.get("options") if isinstance(row.get("options"), list) else []
        options = [clip(plain_math(str(option)), OPTION_ROOM) for option in given if str(option).strip()]
        right = row.get("answer")
        items.append(draft(plain_math(str(row["q"])), options,
                           right if type(right) is int and 0 <= right < len(options) == len(given) else None))
    return items[:60]


async def read_pdf(data: bytes) -> str:
    """نص ملف PDF، أول 10 صفحات."""
    result = await _post("ocr", {
        "model": "mistral-ocr-latest", "pages": list(range(PDF_PAGES)),
        "document": {"type": "document_url",
                     "document_url": f"data:application/pdf;base64,{base64.b64encode(data).decode()}"},
    }, seconds=150)
    text = "\n\n".join(str(page.get("markdown") or "") for page in result.get("pages") or [])
    if not text.strip():
        raise AIError("ما گدرت أقرا نص من الملف. صوّر الصفحات ودزها.")
    return text
