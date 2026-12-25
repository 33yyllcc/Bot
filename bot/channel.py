"""قناة البوت: مكان واحد ينشر بيه التحديثات، حصاد الأسبوع والشهر، ومنشورات المالك.

- القناة محفوظة بالإعدادات (home_channel)، وتنضاف وياها للاشتراك الإجباري.
- كل منشور ينحفظ بجدول channel_posts: المالك يشوفه ويحذفه، واللي إله وقت ينتظر هناك.
- إذا تليگرام رفض المنشور (البوت مو أدمن)، المؤسس يوصله خبر، والبوت يكمل شغله.
"""

import json
import logging
import random

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InputPollOption

from bot import broadcaster, clock, contests, library, updates
from bot.alerts import tell_founder
from bot.broadcaster import turn
from bot.database import db
from bot.screens import countdown
from bot.store import store
from bot.texts import BRAND
from bot.ui import LINE, clip, count, dress, esc, kb, link, rtl

log = logging.getLogger(__name__)

# كل نوع نشر تلقائي: (اسمه، وقته، يشتغل وحده من البداية)
AUTO = {
    "updates": ("🆕 تحديثات البوت", "أول ما يتحدث البوت", True),
    "week": ("🏆 حصاد الأسبوع", "الجمعة 7 م", True),
    "month": ("🗓 حصاد الشهر", "آخر يوم بالشهر 8 م", True),
    "hello": ("🌅 صباح الخير", "كل يوم 8 ص", False),
    "quiz": ("🧠 سؤال اليوم", "كل يوم 5 م", False),
}
NAMES = {key: name for key, (name, _, _) in AUTO.items()} | {"own": "✍️ منشورك"}
AT_ONCE = 3  # تحديثات تنزل سوا إذا البوت فاتته نسخ
KEEP_DAYS = 90
QUOTE = "كل دقيقة تدرسها اليوم، ترتاح بيها يوم النتيجة."


def home() -> dict | None:
    return store.get("home_channel")


def wants(kind: str) -> bool:
    return bool(home()) and store.get(f"channel_{kind}", AUTO[kind][2])


def flip(kind: str) -> None:
    store.set(**{f"channel_{kind}": not store.get(f"channel_{kind}", AUTO[kind][2])})


async def open_bot(bot: Bot):
    return kb(link(f"🤖 ادخل {BRAND}", f"https://t.me/{(await bot.me()).username}"))


async def keep(kind: str, chat_id: int, ids: list[int], note: str, by: int | None = None) -> int:
    return (await db.run(
        "INSERT INTO channel_posts (kind, chat_id, ids, note, by_id, at, status) VALUES (?, ?, ?, ?, ?, ?, 'sent')",
        kind, chat_id, json.dumps(ids), clip(note, 60), by, clock.epoch())).id


async def _refused(bot: Bot, error: TelegramAPIError) -> None:
    log.warning("المنشور ما نزل بالقناة: %s", error)
    await tell_founder(bot, "home_channel", "⚠️ <b>ما گدرت أنشر بقناة البوت</b>\n\nتأكد إن البوت أدمن بيها وعنده "
                                            "صلاحية «نشر الرسائل». حالتها من: ⚙️ الإعدادات ← 📣 إدارة القناة")


async def post(bot: Bot, kind: str, text: str, markup=None) -> int | None:
    """منشور يكتبه البوت. يرجع رقم الرسالة، أو None إذا ما نزل."""
    if not (where := home()):
        return None
    try:
        await turn()
        sent = await bot.send_message(where["id"], dress(text), reply_markup=markup)
    except TelegramAPIError as error:
        await _refused(bot, error)
        return None
    await keep(kind, where["id"], [sent.message_id], NAMES[kind])
    return sent.message_id


# ---------------------------------------------------------------- منشورات المالك

async def publish(bot: Bot, by: int, options: dict) -> bool:
    """ينسخ رسالة المالك (أو ألبومه) للقناة، بالزر والتثبيت اللي اختارهم."""
    where = home()
    if not where:
        return False
    try:
        await turn()
        result = await broadcaster.sender(bot, "copy", by, options)(where["id"])
        ids = [item.message_id for item in (result if isinstance(result, list) else [result])]
    except TelegramAPIError as error:
        await _refused(bot, error)
        return False
    if options.get("pin"):
        try:
            await bot.pin_chat_message(where["id"], ids[0], disable_notification=True)
        except TelegramAPIError as error:
            log.info("المنشور ما تثبت: %s", error)
    await keep("own", where["id"], ids, options.get("note") or NAMES["own"], by)
    return True


async def later(by: int, options: dict, at: int) -> None:
    await db.run(
        "INSERT INTO channel_posts (kind, ids, note, by_id, at, options, status) VALUES ('own', '[]', ?, ?, ?, ?, 'wait')",
        clip(options.get("note") or NAMES["own"], 60), by, at, json.dumps(options, ensure_ascii=False))


async def tick(bot: Bot) -> None:
    """المنشورات اللي وصل وقتها. تنحجز قبل الإرسال، فما تنزل مرتين."""
    for row in await db.all("SELECT * FROM channel_posts WHERE status = 'wait' AND at <= ?", clock.epoch()):
        if (await db.run("DELETE FROM channel_posts WHERE id = ? AND status = 'wait'", row["id"])).rows:
            broadcaster.in_background(publish(bot, row["by_id"], json.loads(row["options"])))


async def erase(bot: Bot, row) -> bool:
    """يحذف المنشور من القناة (أو يلغي اللي ينتظر وقته)."""
    if row["status"] != "wait":
        try:
            await bot.delete_messages(row["chat_id"], json.loads(row["ids"]))
        except TelegramAPIError as error:
            log.info("المنشور ما انحذف: %s", error)
            return False
    await db.run("DELETE FROM channel_posts WHERE id = ?", row["id"])
    return True


# ---------------------------------------------------------------- اللي ينشره البوت وحده

async def tell_updates(bot: Bot) -> None:
    """البوت اشتغل بنسخة جديدة: ينشر شنو صار، مرة وحدة لكل نسخة."""
    now, last = updates.version(), store.get("channel_version")
    if not home() or not now or now == last:
        return
    store.set(channel_version=now)
    if not last or not wants("updates"):
        return
    fresh = []
    for title, body in updates.news():
        if title == last or len(fresh) == AT_ONCE:
            break
        fresh.append((title, body))
    for title, body in reversed(fresh):
        if text := updates.poster(title, body):
            await post(bot, "updates", text, await open_bot(bot))


async def hello(bot: Bot) -> None:
    if not wants("hello"):
        return
    quote = await db.value(
        "SELECT content_data FROM admin_dynamic_content WHERE content_type = 'motivation' ORDER BY RANDOM() LIMIT 1")
    lines = ["🌅 <b>صباح الخير يا أبطال السادس!</b>", LINE, f"<blockquote>{esc(clip(quote or QUOTE, 600))}</blockquote>"]
    if left := countdown():
        lines.append(left)
    studied = await db.value("SELECT COUNT(DISTINCT user_id) FROM study_history WHERE session_date = ?", clock.day(-1))
    if studied:
        lines.append(f"📖 البارحة درسوا ويانا: <b>{count(studied, 'student')}</b>")
    lines += [LINE, "⏱ ابدي بسشن واحد هسه، والباقي يجي وحده."]
    await post(bot, "hello", rtl("\n".join(lines)), await open_bot(bot))


async def quiz(bot: Bot) -> None:
    """سؤال من البنك كاستطلاع. بالقنوات الاستطلاع لازم يكون بدون أسماء."""
    if not wants("quiz") or not (chosen := await contests.draw("", 1)):
        return
    row = await db.one("SELECT * FROM questions WHERE id = ?", chosen[0])
    options = library.options_of(row)
    random.shuffle(options)
    subject = await contests.subject_of(row)
    title = f"🧠 سؤال اليوم · {clip(subject or '', 30)}\n\n"
    text = title + row["question_text"] if len(title) + len(row["question_text"]) <= contests.POLL_LIMIT \
        else row["question_text"]
    where = home()
    try:
        await turn()
        sent = await bot.send_poll(
            where["id"], text, [InputPollOption(text=option, text_parse_mode=None) for option in options], type="quiz",
            is_anonymous=True, correct_option_ids=[options.index(row["correct_answer"])], question_parse_mode=None,
            explanation=row["why"] if row["why"] and len(row["why"]) <= library.POLL_WHY else None,
            explanation_parse_mode=None, reply_markup=await open_bot(bot))
    except TelegramAPIError as error:
        await _refused(bot, error)
        return
    await keep("quiz", where["id"], [sent.message_id], row["question_text"])


async def tidy() -> None:
    await db.run("DELETE FROM channel_posts WHERE status = 'sent' AND at < ?", clock.epoch() - KEEP_DAYS * 86400)
