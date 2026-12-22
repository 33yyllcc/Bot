"""المساعد الذكي (Mistral): نص وصور، بحد يومي لكل طالب."""

import base64
import logging

import aiohttp

from bot import points
from bot.config import config
from bot.store import store
from bot.texts import AI_SYSTEM

log = logging.getLogger(__name__)

URL = "https://api.mistral.ai/v1/chat/completions"
DAILY_LIMIT = 20
QUESTION_LIMIT = 3000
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
    global _session
    if not available():
        raise AIError("المساعد الذكي مو مفعّل حالياً.")
    if _session is None:
        _session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60))
    messages = [{"role": "system", "content": AI_SYSTEM}, *(history or [])[-MEMORY:], user_turn(text, picture)]
    body = {"model": config.mistral_model, "messages": messages, "max_tokens": 1200, "temperature": 0.3}
    try:
        async with _session.post(URL, json=body, headers={"Authorization": f"Bearer {config.mistral_key}"}) as reply:
            if reply.status == 200:
                data = await reply.json()
                content = data["choices"][0]["message"]["content"]
                if isinstance(content, list):
                    content = "".join(part.get("text", "") for part in content)
                if content and content.strip():
                    return content.strip()
                raise AIError("ما طلع جواب. جرب تكتب السؤال بطريقة ثانية.")
            detail = (await reply.text())[:300]
            log.error("Mistral رد %s: %s", reply.status, detail)
            if reply.status == 429:
                raise AIError("ضغط هواية على المساعد هسه. جرب بعد دقيقة.")
            raise AIError("المساعد واگع حالياً. وصل خبر للإدارة.", down=True)
    except (aiohttp.ClientError, TimeoutError) as error:
        log.error("ما وصلت لـ Mistral: %s", type(error).__name__)
        raise AIError("المساعد تأخر وما رد. جرب مرة ثانية.") from error
    except (KeyError, IndexError, ValueError) as error:
        log.exception("جواب Mistral مو مفهوم")
        raise AIError("ما طلع جواب. جرب مرة ثانية.") from error
