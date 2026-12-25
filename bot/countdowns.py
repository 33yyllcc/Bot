"""العد التنازلي: رسالة تنزل بكروبات وقنوات، وتتعدل بمكانها لحد ما يوصل الموعد.

حتى ما يصير ضغط على السيرفر ولا على تليگرام:
- كل عد محفوظ إله «التحديث الجاي» (next_at) باللحظة اللي الدقيقة تتبدل بيها، فالبوت يسأل سؤال واحد خفيف وبس.
- الرسالة تتعدل كل دقيقة. وإذا الأماكن عبرت 120 (كل العدود سوا)، كل دقيقتين، وهكذا: التعديلات ما تعبر 120 بالدقيقة.
- نص واحد ينحسب لكل الأماكن، والتعديلات تمشي بدور الإرسال العام (20 بالثانية) وبدفعات صغيرة، فالسشنات ما تتأخر.
- المكان اللي انحذفت رسالته أو انطرد البوت منه ينشال وحده.
"""

import asyncio
import contextlib
import logging
from datetime import datetime

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramRetryAfter

from bot import channel, clock
from bot.broadcaster import in_background, turn
from bot.database import db
from bot.ui import DAYS, LINE, bar, count, esc, hour_text, live_tag, rtl

log = logging.getLogger(__name__)

HOUR, DAY = 3600, 86400
MONTH = 30 * DAY
MOST = 20  # عد شغّال بنفس الوقت
PLACES = 300  # مكان لكل عد
BATCH = 10
A_MINUTE = 120  # تعديل بالدقيقة لكل العدود سوا. حد الإرسال العام 1200
_busy: set[int] = set()


def step(places: int) -> int:
    """كل كم ثانية تتعدل الرسايل: كل دقيقة، وإذا الأماكن كثرت هواية تبطأ شوية حتى تليگرام ما يزعل."""
    return 60 * max(-(-places // A_MINUTE), 1)


def next_change(target: int, now: int, size: int = 60) -> int:
    """اللحظة الجاية اللي تتبدل بيها الدقايق. آخر وحدة هي الموعد نفسه."""
    left = target - now
    return target - (left - 1) // size * size if left > 0 else now


def left_text(left: int) -> str:
    """45 يوم و7 ساعات و12 دقيقة."""
    parts = ((left // DAY, "day"), (left % DAY // HOUR, "hour"), (left % HOUR // 60, "minute"))
    return " و".join(count(number, kind) for number, kind in parts if number) or "أقل من دقيقة"


def date_text(target: int) -> str:
    moment = datetime.fromtimestamp(target, clock.BAGHDAD)
    text = f"{DAYS[moment.weekday()]} {moment:%d/%m/%Y}"
    return text if (moment.hour, moment.minute) == (0, 0) else f"{text} · {hour_text(target)}"


def text_of(row, now: int | None = None) -> str:
    now = now or clock.epoch()
    left, whole = row["target"] - now, max(row["target"] - row["began"], 1)
    note = [f"<blockquote>{esc(row['note'])}</blockquote>"] if row["note"] else []
    if left <= 0:
        return rtl("\n".join([f"🎉 <b>{esc(row['title'])}</b>", LINE, "⏰ <b>وصل الموعد!</b>",
                              f"🗓 {date_text(row['target'])}", *note]))
    lines = [f"⏳ <b>{esc(row['title'])}</b>", LINE, "🔥 متبقي", f"<b>{left_text(left)}</b>",
             f"{bar(whole - left, whole, 12)} {max(whole - left, 0) * 100 // whole}%", f"🗓 {date_text(row['target'])}"]
    if left <= DAY:
        lines.append(f"⏱ {live_tag(row['target'])}")
    return rtl("\n".join([*lines, *note]))


# ---------------------------------------------------------------- الحفظ

async def get(row_id: int):
    return await db.one("SELECT * FROM countdowns WHERE id = ?", row_id)


async def running() -> list:
    return await db.all("SELECT * FROM countdowns WHERE done = 0 ORDER BY target")


async def places(row_id: int) -> list:
    return await db.all("SELECT * FROM countdown_places WHERE countdown_id = ? ORDER BY id", row_id)


async def create(title: str, target: int, by: int) -> int:
    now = clock.epoch()
    return (await db.run("INSERT INTO countdowns (title, target, began, by_id, next_at) VALUES (?, ?, ?, ?, ?)",
                         title, target, now, by, next_change(target, now))).id


async def edit(row_id: int, **values) -> None:
    """يعدل العد، ورسايله تتحدث بأول دورة."""
    names = ", ".join(f"{name} = ?" for name in values)
    await db.run(f"UPDATE countdowns SET {names}, next_at = ? WHERE id = ? AND done = 0", *values.values(),
                 clock.epoch(), row_id)


# ---------------------------------------------------------------- الأماكن

async def send(bot: Bot, row, chat_id: int | str, title: str) -> str | None:
    """ينزّل العد بمكان ويثبته. يرجع سبب الرفض، أو None إذا نزل."""
    if len(await places(row["id"])) >= PLACES:
        return f"وصل العد لحده: {PLACES} مكان."
    try:
        await turn()
        sent = await bot.send_message(chat_id, text_of(row), reply_markup=await channel.open_bot(bot))
    except TelegramAPIError as error:
        log.warning("العد %s ما نزل بـ %s: %s", row["id"], chat_id, error)
        return "ما گدرت أكتب هناك. خلي البوت أدمن وجرب مرة ثانية."
    await db.run("INSERT INTO countdown_places (countdown_id, chat_id, message_id, title) VALUES (?, ?, ?, ?)",
                 row["id"], sent.chat.id, sent.message_id, title)
    if row["pin"]:
        with contextlib.suppress(TelegramAPIError):  # التثبيت يحتاج صلاحية، والعد يشتغل بدونه
            await bot.pin_chat_message(sent.chat.id, sent.message_id, disable_notification=True)
    return None


async def keep_inline(row_id: int, inline_id: str) -> None:
    """العد انرسل من زر «دزه لأي محادثة»: يتعدل هناك هم، حتى لو البوت مو بيها."""
    if len(await places(row_id)) < PLACES:
        await db.run("INSERT OR IGNORE INTO countdown_places (countdown_id, inline_id, title) VALUES (?, ?, ?)",
                     row_id, inline_id, "محادثة انرسل إلها")


async def take_down(bot: Bot, place) -> None:
    """يشيل العد من مكان. إذا تليگرام ما قبل يحذف (رسالة قديمة)، ينكتب بيها إنه توگف."""
    await db.run("DELETE FROM countdown_places WHERE id = ?", place["id"])
    try:
        await turn()
        if place["inline_id"]:
            await bot.edit_message_text("⏹ <b>توگف هالعد التنازلي.</b>", inline_message_id=place["inline_id"])
        else:
            await bot.delete_message(place["chat_id"], place["message_id"])
    except TelegramAPIError:
        if not place["inline_id"]:
            with contextlib.suppress(TelegramAPIError):
                await bot.edit_message_text("⏹ <b>توگف هالعد التنازلي.</b>", chat_id=place["chat_id"],
                                            message_id=place["message_id"])


async def remove(bot: Bot, row_id: int) -> None:
    rows = await places(row_id)
    await db.run("DELETE FROM countdowns WHERE id = ?", row_id)
    for place in rows:
        await take_down(bot, place)


# ---------------------------------------------------------------- التحديث

async def tick(bot: Bot) -> None:
    now = clock.epoch()
    due = await db.all("SELECT * FROM countdowns WHERE done = 0 AND next_at <= ?", now)
    size = step(await db.value("""SELECT COUNT(*) FROM countdown_places p JOIN countdowns c ON c.id = p.countdown_id
                                  WHERE c.done = 0""")) if due else 60
    for row in due:
        if row["id"] in _busy:
            continue  # الدورة اللي قبلها بعدها تمشي: ما تتراكم وحدة فوگ الثانية
        _busy.add(row["id"])
        over = row["target"] <= now
        await db.run("UPDATE countdowns SET next_at = ?, done = ? WHERE id = ?", next_change(row["target"], now, size),
                     int(over), row["id"])
        in_background(_refresh(bot, row, over))


async def _refresh(bot: Bot, row, over: bool) -> None:
    try:
        text, markup, rows = text_of(row), await channel.open_bot(bot), await places(row["id"])
        for start in range(0, len(rows), BATCH):
            await asyncio.gather(*(_edit(bot, place, text, markup) for place in rows[start:start + BATCH]))
        if over:
            for place in rows:
                if place["chat_id"]:  # التعديل ما يرن: رسالة جديدة تخبرهم إن وصل الموعد
                    with contextlib.suppress(TelegramAPIError):
                        await turn()
                        await bot.send_message(place["chat_id"], text, reply_markup=markup)
    finally:
        _busy.discard(row["id"])


async def _edit(bot: Bot, place, text: str, markup) -> None:
    where = {"inline_message_id": place["inline_id"]} if place["inline_id"] else {
        "chat_id": place["chat_id"], "message_id": place["message_id"]}
    try:
        await turn()
        await bot.edit_message_text(text, **where, reply_markup=markup)
    except TelegramRetryAfter:
        pass  # المكان مزدحم: التحديث الجاي يلحگ
    except TelegramAPIError as error:
        reason = str(error).lower()
        if isinstance(error, TelegramForbiddenError) or "not found" in reason or "message_id_invalid" in reason:
            await db.run("DELETE FROM countdown_places WHERE id = ?", place["id"])
        elif "not modified" not in reason:
            log.warning("العد %s ما تحدث: %s", place["countdown_id"], error)


async def tidy() -> None:
    """اللي خلص من شهر ينمسح."""
    await db.run("DELETE FROM countdowns WHERE done = 1 AND target < ?", clock.epoch() - MONTH)
    await db.run("DELETE FROM countdown_places WHERE countdown_id NOT IN (SELECT id FROM countdowns)")
