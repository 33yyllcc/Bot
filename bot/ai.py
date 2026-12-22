"""المساعد الذكي: نص وصور، بحد يومي لكل طالب.

يشتغل بحسابات مجانية، وكل حساب إله حصة باليوم. إذا واحد خلصت حصته أو وگع، السؤال يروح للي بعده وحده.
"""

import asyncio
import base64
import json
import logging
import re
import time

import aiohttp

from bot import pages, points
from bot.config import config
from bot.providers import PROVIDERS, Model
from bot.reader import OPTION_ROOM, BadFile, draft
from bot.store import store
from bot.texts import AI_READER, AI_SYSTEM
from bot.ui import clip, plain_math

log = logging.getLogger(__name__)

DAILY_LIMIT = 10
QUESTION_LIMIT = 3000
READ_LIMIT = 20_000
MEMORY = 6  # آخر 3 أسئلة وأجوبتها، حتى يفهم «اشرحها أكثر»
MEMORY_ROOM = 900  # من كل جواب قديم، فالحصة تكفي أسئلة أكثر
PATIENCE = 100  # ثانية: أكثر من هيچ الطالب ما ينتظر

CHATTING = ("groq", "openrouter", "mistral")
READING = ("openrouter", "mistral", "groq")  # الورقة الطويلة ما تكفيها حصة Groq بالدقيقة

_session: aiohttp.ClientSession | None = None
_rest: dict[str, tuple[float, str]] = {}  # الموديل → (لحد شوكت يرتاح، ليش)


class AIError(Exception):
    """الرسالة نفسها تنعرض للطالب. alert: شي المؤسس لازم يدري بي."""

    def __init__(self, text: str, alert: str = "") -> None:
        super().__init__(text)
        self.alert = alert


class _Next(Exception):
    """هالحساب ما نفع هالمرة: جرب اللي بعده."""


def available() -> bool:
    return bool(config.ai_keys)


def daily_limit() -> int:
    return int(store.get("ai_daily_limit", DAILY_LIMIT))


async def left(user_id: int) -> int:
    return max(daily_limit() - await points.counted(user_id, "ai"), 0)


async def close() -> None:
    global _session
    if _session:
        await _session.close()
        _session = None


def user_turn(text: str, pictures: list[bytes]) -> dict:
    if not pictures:
        return {"role": "user", "content": text}
    return {"role": "user", "content": [{"type": "text", "text": text}, *(
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64.b64encode(one).decode()}"}}
        for one in pictures)]}


async def answer(text: str, picture: bytes | None = None, history: list[dict] | None = None) -> str:
    try:
        pictures = [await asyncio.to_thread(pages.shrink, picture)] if picture else []
    except BadFile as error:
        raise AIError(str(error)) from error
    past = [turn | {"content": turn["content"][:MEMORY_ROOM]} for turn in (history or [])[-MEMORY:]]
    turn = user_turn(text or "اشرحلي وحل اللي بالصورة.", pictures)
    return await _chat([{"role": "system", "content": AI_SYSTEM}, *past, turn],
                       CHATTING, len(pictures), 1200, temperature=0.3)


# ---------------------------------------------------------------- الحسابات

async def _chat(messages: list[dict], order: tuple[str, ...], pictures: int, longest: int,
                seconds: int = 45, **extra) -> str:
    """يسأل الحسابات بالترتيب لحد ما واحد يجاوب."""
    if not available():
        raise AIError("المساعد الذكي مو مفعّل حالياً.")
    until = time.monotonic() + max(PATIENCE, seconds)
    for code in order:
        provider = PROVIDERS[code]
        if code not in config.ai_keys or pictures > provider.pictures:
            continue
        for model in provider.models:
            left = until - time.monotonic()
            if (pictures and not model.sees) or resting(code, model) or left < 5:
                continue
            body = {**model.body, "messages": messages, "max_tokens": min(longest + model.think, provider.room), **extra}
            try:
                return _text_of(await _post(code, model, "chat/completions", body, min(seconds, left)))
            except _Next as why:
                log.warning("%s ما جاوب: %s", provider.name, why)
    raise _nobody()


def _nobody() -> AIError:
    """ولا حساب جاوب: شنو نگول للطالب، وشنو نگول للمؤسس."""
    now = time.monotonic()
    states = [(until - now, why) for until, why in _rest.values() if until > now]
    if states and all(why == "key" for _, why in states):
        return AIError("المساعد واگع حالياً. وصل خبر للإدارة.",
                       "⚠️ المساعد الذكي ما يجاوب: المفتاح ما يشتغل أو يريد رصيد.\n"
                       "التفاصيل بـ 🖥 السيرفر، وتبدله بـ sudo bait settings")
    if states and min(left for left, _ in states) > 900:
        return AIError("المساعد خلصت حصته لليوم 😴 يرجع باچر.",
                       "🤖 المساعد خلصت حصته المجانية لليوم.\n"
                       "زيدها: ضيف حساب ثاني بـ sudo bait settings، أو قلل حد الطالب من الإعدادات.")
    return AIError("ضغط هواية على المساعد هسه. جرب بعد دقيقة.")


def _key(code: str, model: Model) -> str:
    return f"{code}:{model.body.get('model', '')}"


def resting(code: str, model: Model) -> bool:
    return _rest.get(_key(code, model), (0, ""))[0] > time.monotonic()


def status() -> list[str]:
    """حالة كل حساب، لشاشة السيرفر."""
    now, lines = time.monotonic(), []
    for code, provider in PROVIDERS.items():
        if code not in config.ai_keys:
            continue
        states = [_rest[key] for model in provider.models if (key := _key(code, model)) in _rest and _rest[key][0] > now]
        said = "✅ يشتغل"
        if len(states) == len(provider.models):
            until, why = min(states)
            said = {"key": "❌ المفتاح ما يشتغل أو يريد رصيد", "quota": "😴 خلصت حصته"}.get(why, "⏳ مضغوط")
            if why == "quota":
                said += f"، يرجع بعد {max(int((until - now) // 3600), 1)} ساعة" if until - now > 3600 else "، يرجع بعد شوية"
        lines.append(f"🤖 {provider.name}: {said}")
    return lines


async def _post(code: str, model: Model, path: str, body: dict, seconds: float) -> dict:
    """طلب واحد لحساب واحد. أي عطل يصير _Next، والموديل يرتاح على گد العطل."""
    global _session
    if _session is None:
        _session = aiohttp.ClientSession()
    try:
        async with _session.post(PROVIDERS[code].url + path, json=body, timeout=aiohttp.ClientTimeout(total=seconds),
                                 headers={"Authorization": f"Bearer {config.ai_keys[code]}"}) as reply:
            text = await reply.text()
            number, wait = reply.status, reply.headers.get("retry-after", "")
    except (aiohttp.ClientError, TimeoutError) as error:
        _pause(code, model, 20, "busy")
        raise _Next(type(error).__name__) from error
    try:
        data = json.loads(text)
    except ValueError:
        data = {}
    problem = data.get("error") if isinstance(data, dict) else None
    if number == 200 and problem:  # OpenRouter يرجع بعض الأعطال بداخل جواب ناجح
        number = problem.get("code") if isinstance(problem, dict) and isinstance(problem.get("code"), int) else 502
    if number == 200 and isinstance(data, dict):
        return data
    if number in (401, 402, 403):
        _pause(code, model, 3600, "key")
    elif number == 429:
        _pause(code, model, _wait(wait, text), "quota")
    elif number == 404:  # الموديل انسحب
        _pause(code, model, 3600, "model")
    elif number not in (400, 413, 422):  # هذني من الطلب نفسه، مو من الحساب
        _pause(code, model, 20, "busy")
    raise _Next(f"{number} {text[:300]}")


def _wait(header: str, text: str) -> float:
    """كم ثانية لحد ما ترجع الحصة."""
    if re.fullmatch(r"\d+(\.\d+)?", header.strip()):
        return min(float(header) + 1, 86_400)
    if re.search(r"per[- ]day|daily", text, re.I):
        return 86_400 - time.time() % 86_400 + 60  # حصة OpenRouter ترجع نص الليل بتوقيت لندن
    return 60


def _pause(code: str, model: Model, seconds: float, why: str) -> None:
    _rest[_key(code, model)] = (time.monotonic() + seconds, why)


def _text_of(data: dict) -> str:
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        raise _Next(f"جواب مو مفهوم {str(data)[:200]}") from error
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    content = re.sub(r"<(think|thought)>.*?</\1>", "", content or "", flags=re.S).strip()
    if not content:
        raise _Next("جواب فارغ")
    return content


# ---------------------------------------------------------------- قراءة الأسئلة للكادر

async def read_questions(text: str = "", pictures: list[bytes] | None = None) -> list[dict]:
    """يطلع الأسئلة من صورة ورقة أو نص مو مرتب. الأدمن يراجعها قبل ما تنحفظ."""
    shots = [await asyncio.to_thread(pages.shrink, one) for one in pictures or []]
    items = await _read(text, shots)
    if not items:
        raise AIError("ما لگيت أسئلة واضحة. صوّر أقرب وبضوء زين، أو اكتبها.")
    return items


async def _read(text: str, shots: list[bytes]) -> list[dict]:
    return drafts_in(await _chat(
        [{"role": "system", "content": AI_READER}, user_turn(text[:READ_LIMIT] or "طلع الأسئلة من هالصورة.", shots)],
        READING, len(shots), 8000, seconds=150, temperature=0, response_format={"type": "json_object"}))


async def read_pdf(data: bytes) -> tuple[list[dict], str]:
    """(الأسئلة، ملاحظة). يصوّر الصفحات ويقراها، فحتى الملف الممسوح بالسكانر ينقرا."""
    ready = [code for code in READING if code in config.ai_keys and not all(
        resting(code, model) for model in PROVIDERS[code].models if model.sees)]
    batch = max((PROVIDERS[code].pictures for code in ready), default=1)
    shots, total = await asyncio.to_thread(pages.of_pdf, data, 12 if batch > 1 else 3)
    items, done = [], 0
    for start in range(0, len(shots), batch):
        try:
            items += await _read("", shots[start:start + batch])
        except AIError:
            if not items:
                raise
            break  # اللي انقرا ما يضيع
        done = min(start + batch, len(shots))
    if not items:
        raise AIError("ما لگيت أسئلة واضحة بالملف. صوّر الصفحات ودزها.")
    return items, "" if done == total else f"قريت أول {done} من {total} صفحة. دز الباقي بملف ثاني."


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
