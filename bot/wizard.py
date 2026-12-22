"""أسئلة أول تشغيل: التوكن، المالك، المساعد الذكي. تنكتب بشاشة السيرفر، وكل جواب ينفحص قبل ما ينحفظ."""

import asyncio
import contextlib
import getpass
import os
import re
import secrets
import sys

import aiohttp
from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramConflictError, TelegramNetworkError, TelegramUnauthorizedError

from bot import vault
from bot.providers import PROVIDERS

LINE = "─" * 46
WAIT_FOR_OWNER = 180


def ready() -> None:
    """يتأكد إن كلشي لازم موجود. الناقص يسأل عنه، بدون ما تفتح أي ملف."""
    vault.read()
    if sys.argv[1:] == ["setup"]:
        setup()
        raise SystemExit(0)
    if os.environ.get("BOT_TOKEN") and os.environ.get("FOUNDER_ID", "").isdigit():
        return
    if not sys.stdin.isatty():
        raise SystemExit(f"❌ البوت بعده ما يعرف التوكن والمالك. شغّل بشاشة السيرفر: {vault.how()}")
    setup()


def setup() -> None:
    print(f"\n{LINE}\n🏛  بيت السادس: التجهيز\n{LINE}")
    try:
        values = asyncio.run(_ask_all())
    except (KeyboardInterrupt, EOFError):
        raise SystemExit("\nانلغى، وما تغير شي.") from None
    place = vault.write(values)
    os.environ.update(values)
    print(f"\n{LINE}\n✅ انحفظت. مقفولة بـ {place} وما يقراها غيرك.\n   تغيرها أي وقت بنفس هالأسئلة.\n{LINE}\n")


def make_bot(token: str) -> Bot:
    return Bot(token)


def _hidden(question: str, old: str | None, optional: bool = False, hint: str | None = None) -> str:
    """جواب سري: ما يبين على الشاشة، ونگول شگد وصل حتى تعرف إنه انلصق."""
    if hint is None:
        hint = " (Enter: بدونه)" if optional else ""
        if old:
            hint = " (Enter: خلي القديم، و - حتى تشيله)" if optional else " (Enter: خلي القديم)"
    text = getpass.getpass(f"{question}{hint}\n   ما يبين وإنت تلصق، عادي ▸ ").strip()
    if text == "-":
        return "" if optional else text
    if text:
        print(f"   وصل {len(text)} حرف")
    return text or old or ""


async def _ask_all() -> dict[str, str]:
    old = {name: os.environ.get(name, "").strip() for name in vault.NAMES}
    token, bot = await _ask_token(old["BOT_TOKEN"])
    try:
        owner = await _ask_owner(bot, old["FOUNDER_ID"])
    finally:
        await bot.session.close()
    keys = await _ask_ai({code: old[name] for code, name in vault.AI.items() if old[name]})
    return {"BOT_TOKEN": token, "FOUNDER_ID": owner, **{name: keys.get(code, "") for code, name in vault.AI.items()},
            "BACKUP_PASSWORD": _ask_password(old["BACKUP_PASSWORD"])}


async def _ask_token(old: str) -> tuple[str, Bot]:
    print("\n1️⃣  توكن البوت\n   من @BotFather: دز /mybots، اختار بوتك، واضغط API Token.")
    while True:
        token = _hidden("   الصق التوكن", old)
        if not re.fullmatch(r"\d{5,}:[\w-]{30,}", token):
            print("   ⚠️ هذا مو شكل توكن. يبدي بأرقام وبعدها نقطتين.")
            continue
        bot = make_bot(token)
        try:
            me = await bot.me()
        except TelegramUnauthorizedError:
            print("   ⚠️ تليگرام ما قبل هالتوكن. تأكد منه، أو سوّي واحد جديد من @BotFather.")
        except TelegramNetworkError:
            print("   ⚠️ السيرفر ما وصل لتليگرام. تأكد من النت وجرب.")
        else:
            print(f"   ✅ @{me.username} ({me.first_name})")
            return token, bot
        await bot.session.close()


async def _ask_owner(bot: Bot, old: str) -> str:
    me = await bot.me()
    print("\n2️⃣  المالك\n   اكتب آيدي حسابك إذا تعرفه، أو اضغط Enter وأنا أعرفه وحدي.")
    while True:
        text = (await asyncio.to_thread(input, f"   الآيدي{f' (الحالي {old}، اكتب ok حتى يبقى)' if old else ''} ▸ ")).strip()
        if old and text.lower() == "ok":
            return old
        if re.fullmatch(r"[1-9][0-9]{4,14}", text):
            return text
        if text:
            print("   ⚠️ الآيدي أرقام بس.")
            continue
        code = f"{secrets.randbelow(900_000) + 100_000}"
        print(f"\n   📱 من حسابك إنت، افتح  https://t.me/{me.username}\n      اضغط Start، ودزله هالرقم:  {code}\n   … أنتظر")
        found = await _owner_by_code(bot, code)
        if found:
            print(f"   ✅ عرفتك: {found.full_name} ({found.id})")
            return str(found.id)


async def _owner_by_code(bot: Bot, code: str):
    """ينتظر الرقم يوصل للبوت. اللي دزه هو المالك."""
    offset, until = None, asyncio.get_running_loop().time() + WAIT_FOR_OWNER
    try:
        while asyncio.get_running_loop().time() < until:
            for update in await bot.get_updates(offset=offset, timeout=5, allowed_updates=["message"]):
                offset = update.update_id + 1
                message = update.message
                if message and message.from_user and (message.text or "").strip() == code:
                    await bot.get_updates(offset=offset, timeout=0)
                    with contextlib.suppress(TelegramAPIError):
                        await bot.send_message(message.chat.id, "✅ عرفتك. ارجع كمّل بشاشة السيرفر.")
                    return message.from_user
        print("   ⚠️ ما وصل الرقم. جرب مرة ثانية، أو اكتب الآيدي.")
    except TelegramConflictError:
        print("   ⚠️ البوت القديم بعده شغّال بنفس التوكن. وگفه، أو اكتب الآيدي بإيدك (من @userinfobot).")
    except TelegramAPIError as error:
        print(f"   ⚠️ ما زبطت ({type(error).__name__}). اكتب الآيدي بإيدك (من @userinfobot).")
    return None


async def _ask_ai(old: dict[str, str]) -> dict[str, str]:
    """مفتاح أو أكثر. البوت يعرف وحده المفتاح لمن."""
    keys = dict(old)
    print("\n3️⃣  المساعد الذكي (اختياري، ومجاني)\n   يجاوب الطلاب، ويقرا الأسئلة من الصور. سوّي حساب وانسخ المفتاح:")
    for code, about in (("groq", "حوالي 200 سؤال باليوم"), ("openrouter", "50 باليوم، ويكمّل بعده")):
        print(f"     {PROVIDERS[code].page}  ({about})")
    print("   الأحسن الاثنين سوا: إذا واحد خلصت حصته الثاني يكمّل.")
    while True:
        have = "، ".join(PROVIDERS[code].name for code in keys)
        key = _hidden(f"   الصق مفتاح{f'. الموجود: {have}' if have else ''}", None,
                      hint=" (Enter: كافي، و - حتى تشيلهم)" if have else " (Enter: بدونه)")
        if not key:
            return keys
        if key == "-":
            keys = {}
            continue
        if re.search(r"[\s\"'\\]", key):
            print("   ⚠️ المفتاح بي مسافة أو علامة غريبة.")
            continue
        code = next(code for code, provider in PROVIDERS.items() if key.startswith(provider.prefix))
        status = await check_ai(code, key)
        if status in (401, 403):
            print(f"   ⚠️ {PROVIDERS[code].name} ما قبل هالمفتاح.")
            continue
        print(f"   ✅ {PROVIDERS[code].name} يشتغل" if status == 200 else "   ⚠️ ما گدرت أفحصه هسه، انحفظ مثل ما هو.")
        keys[code] = key


async def check_ai(code: str, key: str) -> int:
    provider = PROVIDERS[code]
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session, session.get(
                provider.url + provider.check, headers={"Authorization": f"Bearer {key}"}) as reply:
            return reply.status
    except (aiohttp.ClientError, TimeoutError):
        return 0


def _ask_password(old: str) -> str:
    print("\n4️⃣  كلمة سر النسخ الاحتياطية (اختياري)\n   تقفل ملف النسخة اللي يوصلك بتليگرام.\n"
          "   اكتبها بمكان ثاني: بدونها ما ينفتح.")
    while True:
        password = _hidden("   كلمة السر", old, optional=True)
        if not re.search(r"[\s\"'\\]", password):
            return password
        print("   ⚠️ بدون مسافات ولا علامات اقتباس.")
