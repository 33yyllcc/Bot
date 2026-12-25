"""العد التنازلي: صورة حية تنزل بكروبات وقنوات، وتتعدل بمكانها لحد ما يوصل الموعد. رسمها بـ climb.py.

حتى ما يصير ضغط على السيرفر ولا على تليگرام:
- كل عد محفوظ إله «التحديث الجاي» (next_at) باللحظة اللي الدقيقة تتبدل بيها، فالبوت يسأل سؤال واحد خفيف وبس.
- الكلام يتعدل كل دقيقة، والصورة تتبدل من يتغير رقمها الكبير بس (مرة باليوم، وبآخر يوم كل ساعة).
- الصورة تنرسم وتنرفع مرة وحدة، وكل الأماكن تاخذ نفس رقمها من تليگرام.
- إذا الأماكن عبرت 120 (كل العدود سوا)، كل دقيقتين، وهكذا: التعديلات ما تعبر 120 بالدقيقة.
- نص واحد ينحسب لكل الأماكن، والتعديلات تمشي بدور الإرسال العام (20 بالثانية) وبدفعات صغيرة، فالسشنات ما تتأخر.
- المكان اللي انحذفت رسالته أو انطرد البوت منه ينشال وحده.
"""

import asyncio
import contextlib
import hashlib
import logging
from datetime import datetime

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import BufferedInputFile, InputMediaPhoto, Message

from bot import channel, climb, clock
from bot.broadcaster import in_background, turn
from bot.database import db
from bot.ui import DAYS, count, esc, hour_text, rtl

log = logging.getLogger(__name__)

HOUR, DAY = 3600, 86400
MONTH = 30 * DAY
MOST = 20  # عد شغّال بنفس الوقت
PLACES = 300  # مكان لكل عد
BATCH = 10
A_MINUTE = 120  # تعديل بالدقيقة لكل العدود سوا. حد الإرسال العام 1200
TRIES = 5
WORD = {"day": "يوم", "hour": "ساعة", "minute": "دقيقة"}
_busy: set[int] = set()
_drawing = asyncio.Lock()


def step(places: int) -> int:
    """كل كم ثانية تتعدل الرسايل: كل دقيقة، وإذا الأماكن كثرت هواية تبطأ شوية حتى تليگرام ما يزعل."""
    return 60 * max(-(-places // A_MINUTE), 1)


def next_change(target: int, now: int, size: int = 60) -> int:
    """اللحظة الجاية اللي تتبدل بيها الدقايق. آخر وحدة هي الموعد نفسه."""
    left = target - now
    return target - (left - 1) // size * size if left > 0 else now


def left_text(left: int) -> str:
    """45 يوم و7 ساعات و12 دقيقة."""
    return " و".join(count(number, kind) for number, kind in _parts(left) if number) or "أقل من دقيقة"


def _parts(left: int) -> tuple[tuple[int, str], ...]:
    return (left // DAY, "day"), (left % DAY // HOUR, "hour"), (left % HOUR // 60, "minute")


def _word(number: int, few: str, many: str) -> str:
    return few if 3 <= number % 100 <= 10 else many


def date_text(target: int) -> str:
    moment = datetime.fromtimestamp(target, clock.BAGHDAD)
    text = f"{DAYS[moment.weekday()]} {moment:%d/%m/%Y}"
    return text if (moment.hour, moment.minute) == (0, 0) else f"{text} · {hour_text(target)}"


# كلمة تحت العد، تتبدل كل يوم. (من كم يوم باقي، الكلمات)
WORDS = (
    (60, ("كل صفحة اليوم، راحة باچر.", "الطريق طويل، بس إنت ماشي بيه.", "خطوة صغيرة كل يوم توصلك للقمة.",
          "اللي يبدي من هسه، ما يركض بالأخير.", "درسك اليوم يشكرك عليه إنت مال باچر.")),
    (20, ("هنا يبين الفرق: كمّل.", "نص التعب صار وراك.", "راجع اللي غلطت بيه، هناك الدرجات.",
          "لا تقارن نفسك بأحد، قارنها بالبارحة.", "ركّز على الباقي، مو على الفات.")),
    (3, ("القمة بينت، شد حيلك!", "هاي أيام المراجعة: رتبها زين.", "نام زين، العقل المرتاح يتذكر أكثر.",
         "كل يوم من هذني بعشرة.")),
    (0, ("خذ نفس، إنت جاهز.", "تعبك ما يضيع.", "ثق بنفسك، كلنا وياك 🤍")))


def word_of(left: int) -> str:
    days = left // DAY
    words = next(words for need, words in WORDS if days >= need)
    return words[days % len(words)]


def text_of(row, now: int | None = None) -> str:
    """الكلام تحت الصورة: هنا الدقايق تتغير، والصورة تتبدل كل يوم."""
    left = row["target"] - (now or clock.epoch())
    if left <= 0:
        note = esc(row["note"]) if row["note"] else "تعبك وصلك لهنا، والباقي سهل 🤍"
        return rtl("\n".join([f"🎉 <b>{esc(row['title'])}</b>", "", f"<blockquote>⛰ <b>وصل الموعد!</b>\n{note}</blockquote>",
                              f"🗓 {date_text(row['target'])}"]))
    clock_line = "   ".join(f"<b>{number}</b> {count(number, kind).split(' ', 1)[1] if number > 2 else WORD[kind]}"
                            for number, kind in _parts(left))
    return rtl("\n".join([f"⛰ <b>{esc(row['title'])}</b>", "", "⏳ متبقي", f"<blockquote>{clock_line}</blockquote>", "",
                          f"💬 {esc(row['note']) if row['note'] else word_of(left)}", f"🗓 {date_text(row['target'])}"]))


# ---------------------------------------------------------------- الصورة

def scene(row, now: int | None = None) -> tuple[str, str, str, float]:
    """(مفتاحها، الرقم، كلمته، شگد مشينا). نفس المفتاح = نفس الصورة، فما تنرسم ولا تنرفع مرتين."""
    now = now or clock.epoch()
    left, whole = row["target"] - now, max(row["target"] - row["began"], 1)
    if left <= 0:
        number, unit, rest = "وصل اليوم!", "تعبك وصلك لهنا", 0
    elif left >= DAY:
        days = left // DAY
        number, unit, rest = str(days), _word(days, "أيام", "يوم"), days * DAY
    elif left >= HOUR:
        hours = left // HOUR
        number, unit, rest = str(hours), _word(hours, "ساعات", "ساعة"), hours * HOUR
    else:
        number, unit, rest = "آخر ساعة", "خذ نفس، إنت جاهز", HOUR // 2
    part = 1.0 if left <= 0 else min(max(1 - rest / whole, 0), 0.995)
    print_of = f"{climb.LOOK}|{row['title']}|{row['target']}|{row['began']}|{number}{unit}"
    return hashlib.sha256(print_of.encode()).hexdigest()[:16], number, unit, part


async def _keep(row_id: int, key: str, message: Message) -> str | None:
    file_id = message.photo[-1].file_id if message.photo else None
    if file_id:
        await db.run("UPDATE countdowns SET pic_key = ?, pic_id = ? WHERE id = ?", key, file_id, row_id)
    return file_id


async def _known(row_id: int, key: str) -> str | None:
    """رقم الصورة عند تليگرام، إذا انرفعت قبل."""
    return await db.value("SELECT pic_id FROM countdowns WHERE id = ? AND pic_key = ?", row_id, key)


async def _draw(row, now: int | None = None) -> BufferedInputFile:
    """وحدة بالوقت وبخيط ثاني: البوت يبقى يجاوب والصورة تنرسم."""
    _, number, unit, part = scene(row, now)
    async with _drawing:
        data = await asyncio.to_thread(climb.draw, row["title"], number, unit, part)
    return BufferedInputFile(data, "countdown.jpg")


async def photo(bot: Bot, row) -> str | None:
    """رقم صورة هاللحظة. إذا جديدة: ترتفع بخاص صاحب العد بدون صوت وتنمسح، ورقمها يبقى يشتغل بكل مكان."""
    key = scene(row)[0]
    if known := await _known(row["id"], key):
        return known
    try:
        await turn()
        sent = await bot.send_photo(row["by_id"], await _draw(row), disable_notification=True)
        with contextlib.suppress(TelegramAPIError):
            await bot.delete_message(row["by_id"], sent.message_id)
    except TelegramAPIError as error:
        log.warning("صورة العد %s ما انرفعت: %s", row["id"], error)
        return None
    return await _keep(row["id"], key, sent)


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
    key = scene(row)[0]
    try:
        media = await _known(row["id"], key) or await _draw(row)
        await turn()
        sent = await bot.send_photo(chat_id, media, caption=text_of(row))
    except TelegramAPIError as error:
        log.warning("العد %s ما نزل بـ %s: %s", row["id"], chat_id, error)
        return "ما گدرت أنزل الصورة هناك. خلي البوت أدمن وجرب مرة ثانية."
    await _keep(row["id"], key, sent)
    await db.run("INSERT INTO countdown_places (countdown_id, chat_id, message_id, title, pic) VALUES (?, ?, ?, ?, ?)",
                 row["id"], sent.chat.id, sent.message_id, title, key)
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
    stopped = "⏹ <b>توگف هالعد التنازلي.</b>"
    with contextlib.suppress(TelegramAPIError):
        await turn()
        if not place["inline_id"]:
            try:
                await bot.delete_message(place["chat_id"], place["message_id"])
                return
            except TelegramAPIError as error:
                log.info("رسالة العد ما انحذفت: %s", error)
        if place["pic"]:
            await bot.edit_message_caption(caption=stopped, **_where(place))
        else:
            await bot.edit_message_text(stopped, **_where(place))


def _where(place) -> dict:
    return {"inline_message_id": place["inline_id"]} if place["inline_id"] else {
        "chat_id": place["chat_id"], "message_id": place["message_id"]}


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
    """كل دقيقة يتعدل الكلام بس (طلب صغير). ومن يتغير الرقم الكبير: ترتفع صورة وحدة، وباقي الأماكن تاخذ رقمها."""
    try:
        rows = await places(row["id"])
        if not rows:
            return
        key, text = scene(row)[0], text_of(row)
        media, first = await _known(row["id"], key), None
        if not media and any(place["pic"] != key for place in rows):
            fresh = await _draw(row)
            for place in [one for one in rows if one["chat_id"]][:TRIES]:
                sent = await _edit(bot, place, text, key, fresh)
                if isinstance(sent, Message) and (media := await _keep(row["id"], key, sent)):
                    first = place["id"]
                    break
            media = media or await photo(bot, row)
            rows = [place for place in await places(row["id"]) if place["id"] != first]  # هذا خلص
        for start in range(0, len(rows), BATCH):
            await asyncio.gather(*(_edit(bot, place, text, key, media) for place in rows[start:start + BATCH]))
        if over and media:
            for place in await places(row["id"]):
                if place["chat_id"]:  # التعديل ما يرن: رسالة جديدة تخبرهم إن وصل الموعد
                    with contextlib.suppress(TelegramAPIError):
                        await turn()
                        await bot.send_photo(place["chat_id"], media, caption=text)
    finally:
        _busy.discard(row["id"])


async def _edit(bot: Bot, place, text: str, key: str, media):
    """يعدل مكان واحد. الرسايل النصية القديمة تتحول لصورة بنفس مكانها."""
    markup = await channel.open_bot(bot) if place["inline_id"] else None  # تليگرام ما يخلي نعدل المشاركة إذا بدون زر
    try:
        await turn()
        if place["pic"] == key:
            return await bot.edit_message_caption(caption=text, **_where(place), reply_markup=markup)
        if not media:
            return None
        sent = await bot.edit_message_media(InputMediaPhoto(media=media, caption=text), **_where(place), reply_markup=markup)
        await db.run("UPDATE countdown_places SET pic = ? WHERE id = ?", key, place["id"])
        return sent
    except TelegramRetryAfter:
        return None  # المكان مزدحم: التحديث الجاي يلحگ
    except TelegramAPIError as error:
        reason = str(error).lower()
        if isinstance(error, TelegramForbiddenError) or "not found" in reason or "message_id_invalid" in reason:
            await db.run("DELETE FROM countdown_places WHERE id = ?", place["id"])
        elif "identifier" in reason:  # رقم الصورة ما يشتغل (توكن جديد مثلاً): تنرسم من جديد
            await db.run("UPDATE countdowns SET pic_id = NULL WHERE id = ?", place["countdown_id"])
        elif "not modified" not in reason:
            log.warning("العد %s ما تحدث: %s", place["countdown_id"], error)
        return None


async def tidy() -> None:
    """اللي خلص من شهر ينمسح."""
    await db.run("DELETE FROM countdowns WHERE done = 1 AND target < ?", clock.epoch() - MONTH)
    await db.run("DELETE FROM countdown_places WHERE countdown_id NOT IN (SELECT id FROM countdowns)")
