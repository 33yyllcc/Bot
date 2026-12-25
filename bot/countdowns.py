"""العد التنازلي: صورة حية تنزل بكروبات وقنوات، وتتعدل بمكانها لحد ما يوصل الموعد. رسمها بـ climb.py.

حتى ما يصير ضغط على السيرفر ولا على تليگرام:
- كل عد محفوظ إله «التحديث الجاي» (next_at) باللحظة اللي الدقيقة تتبدل بيها، فالبوت يسأل سؤال واحد خفيف وبس.
- الكلام يتعدل كل دقيقة، والصورة تتبدل من يتغير رقمها الكبير بس (مرة باليوم، وبآخر يوم كل ساعة).
- الصورة تنرسم وتنرفع مرة وحدة، وكل الأماكن تاخذ نفس رقمها من تليگرام.
- إذا الأماكن عبرت 120 (كل العدود سوا)، كل دقيقتين، وهكذا: التعديلات ما تعبر 120 بالدقيقة.
- نص واحد ينحسب لكل الأماكن، والتعديلات تمشي بدور الإرسال العام (20 بالثانية) وبدفعات صغيرة، فالسشنات ما تتأخر.
- «بكل الكروبات والحسابات» (everywhere): من تجي صورة جديدة تنزل رسالة جديدة وتتثبت، والقديمة تنمسح. الحسابات صورة وحدة
  باليوم، وكلامها ما يحتاج تعديل (تليگرام يحسب الباقي وحده). وبدونها: نفس الرسالة تتعدل، وبالأماكن الموجّه إلها بس.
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

from bot import climb, clock
from bot.broadcaster import A_SECOND, in_background, turn
from bot.database import db
from bot.texts import BRAND
from bot.ui import DAYS, count, deliver, esc, hour_text, kb, link, live_tag, rtl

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
_spreading: set[int] = set()
_drawing = asyncio.Lock()
_uploading = asyncio.Lock()
_leftovers = True  # أكو رسايل لازم تنمسح (انطفى «بكل مكان» أو انحذف العد). True: أول تشغيل يتأكد



def forget() -> None:
    global _drawing, _uploading, _leftovers
    _drawing, _uploading, _leftovers = asyncio.Lock(), asyncio.Lock(), True
    _busy.clear()
    _spreading.clear()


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


def people_text(row) -> str:
    """الكلام بخاص الطلاب: ما ينعدل كل دقيقة، فالباقي يحسبه تليگرام وقت ما ينقرا."""
    left = row["target"] - clock.epoch()
    if left <= 0:
        return text_of(row)
    return rtl("\n".join([f"⛰ <b>{esc(row['title'])}</b>", "", f"⏳ {live_tag(row['target'])}",
                          f"💬 {esc(row['note']) if row['note'] else word_of(left)}", f"🗓 {date_text(row['target'])}"]))


# ---------------------------------------------------------------- الصورة

def scene(row, now: int | None = None, daily: bool = False) -> tuple[str, str, str, float]:
    """(مفتاحها، الرقم، كلمته، شگد مشينا). نفس المفتاح = نفس الصورة، فما تنرسم ولا تنرفع مرتين.

    daily: صورة الحسابات. مرة باليوم بس، وآخر يوم كله صورة وحدة.
    """
    now = now or clock.epoch()
    left, whole = row["target"] - now, max(row["target"] - row["began"], 1)
    if left <= 0:
        number, unit, rest = "وصل اليوم!", "تعبك وصلك لهنا", 0
    elif left >= DAY:
        days = left // DAY
        number, unit, rest = str(days), _word(days, "أيام", "يوم"), days * DAY
    elif daily:
        number, unit, rest = "آخر يوم", "خذ نفس، إنت جاهز", DAY // 2
    elif left >= HOUR:
        hours = left // HOUR
        number, unit, rest = str(hours), _word(hours, "ساعات", "ساعة"), hours * HOUR
    else:
        number, unit, rest = "آخر ساعة", "خذ نفس، إنت جاهز", HOUR // 2
    part = 1.0 if left <= 0 else min(max(1 - rest / whole, 0), 0.995)
    print_of = f"{climb.LOOK}|{row['title']}|{row['target']}|{row['began']}|{number}{unit}"
    return hashlib.sha256(print_of.encode()).hexdigest()[:16], number, unit, part


async def _keep(row_id: int, key: str, message: Message, daily: bool = False) -> str | None:
    file_id = message.photo[-1].file_id if message.photo else None
    if file_id:
        slot = "day_key = ?, day_pic = ?" if daily else "pic_key = ?, pic_id = ?"
        await db.run(f"UPDATE countdowns SET {slot} WHERE id = ?", key, file_id, row_id)
    return file_id


async def _known(row_id: int, key: str) -> str | None:
    """رقم الصورة عند تليگرام، إذا انرفعت قبل."""
    return await db.value("SELECT CASE WHEN pic_key = ? THEN pic_id WHEN day_key = ? THEN day_pic END FROM countdowns"
                          " WHERE id = ?", key, key, row_id)


async def _draw(row, daily: bool = False) -> BufferedInputFile:
    """وحدة بالوقت وبخيط ثاني: البوت يبقى يجاوب والصورة تنرسم."""
    _, number, unit, part = scene(row, daily=daily)
    async with _drawing:
        data = await asyncio.to_thread(climb.draw, row["title"], number, unit, part)
    return BufferedInputFile(data, "countdown.jpg")


async def photo(bot: Bot, row, daily: bool = False) -> str | None:
    """رقم صورة هاللحظة. إذا جديدة: ترتفع بخاص صاحب العد بدون صوت وتنمسح، ورقمها يبقى يشتغل بكل مكان."""
    key = scene(row, daily=daily)[0]
    async with _uploading:  # الكروبات والحسابات يطلبونها بنفس اللحظة: ترتفع مرة وحدة
        if known := await _known(row["id"], key):
            return known
        try:
            await turn()
            sent = await bot.send_photo(row["by_id"], await _draw(row, daily), disable_notification=True)
            with contextlib.suppress(TelegramAPIError):
                await bot.delete_message(row["by_id"], sent.message_id)
        except TelegramAPIError as error:
            log.warning("صورة العد %s ما انرفعت: %s", row["id"], error)
            return None
        return await _keep(row["id"], key, sent, daily)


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

async def button(bot: Bot):
    """الزر اللي تحت العد: يفتح البوت. كل مكان إله تشغيله وحده."""
    return kb(link(f"🎒 {BRAND}", f"https://t.me/{(await bot.me()).username}"))


async def _markup(bot: Bot, place):
    """المشاركة (inline) لازم يبقى بيها زر: بدونه تليگرام ما يخلينا نجددها."""
    return await button(bot) if place["button"] or place["inline_id"] else None


async def set_button(bot: Bot, place_id: int) -> None:
    """يشغل أو يطفي الزر بمكان واحد، ويبين فوراً."""
    await db.run("UPDATE countdown_places SET button = 1 - button WHERE id = ?", place_id)
    place = await db.one("SELECT * FROM countdown_places WHERE id = ?", place_id)
    try:
        await turn()
        await bot.edit_message_reply_markup(**_where(place), reply_markup=await _markup(bot, place))
    except TelegramAPIError as error:
        await _trouble(place, error)


async def set_buttons(row_id: int, on: bool) -> None:
    """بكل الأماكن، وباللي ينزل بيه بعدين. يتغير بأول دورة."""
    await db.run("UPDATE countdown_places SET button = ? WHERE countdown_id = ?", int(on), row_id)
    await edit(row_id, button=int(on))


async def _directed(row_id: int) -> int:
    return await db.value("SELECT COUNT(*) FROM countdown_places WHERE countdown_id = ? AND auto = 0", row_id)


async def send(bot: Bot, row, chat_id: int | str, title: str) -> str | None:
    """ينزّل العد بمكان ويثبته. يرجع سبب الرفض، أو None إذا نزل."""
    if await _directed(row["id"]) >= PLACES:
        return f"وصل العد لحده: {PLACES} مكان."
    key = scene(row)[0]
    try:
        media = await _known(row["id"], key) or await _draw(row)
        sent = await _land(bot, row, chat_id, title, key, media)
    except TelegramAPIError as error:
        log.warning("العد %s ما نزل بـ %s: %s", row["id"], chat_id, error)
        return "ما گدرت أنزل الصورة هناك. خلي البوت أدمن وجرب مرة ثانية."
    await _keep(row["id"], key, sent)
    return None


async def _land(bot: Bot, row, chat_id: int | str, title: str, key: str, media, auto: bool = False) -> Message:
    await turn()
    sent = await bot.send_photo(chat_id, media, caption=text_of(row), disable_notification=auto or None,
                                reply_markup=await button(bot) if row["button"] else None)
    await db.run("""INSERT INTO countdown_places (countdown_id, chat_id, message_id, title, pic, auto, button)
                    VALUES (?, ?, ?, ?, ?, ?, ?)""",
                 row["id"], sent.chat.id, sent.message_id, title, key, int(auto), row["button"])
    if row["pin"] or auto:
        await _pin(bot, sent)
    return sent


async def _pin(bot: Bot, message: Message) -> None:
    with contextlib.suppress(TelegramAPIError):  # التثبيت يحتاج صلاحية بالكروب، والعد يشتغل بدونه
        await turn()
        await bot.pin_chat_message(message.chat.id, message.message_id, disable_notification=True)


async def keep_inline(row_id: int, inline_id: str) -> None:
    """العد انرسل من زر «دزه لأي محادثة»: يتعدل هناك هم، حتى لو البوت مو بيها."""
    if await _directed(row_id) < PLACES:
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
    """ينحذف العد، ورسايله تنشال: الأماكن الموجّه إلها هسه، وباقي الكروبات والحسابات بالخلفية."""
    global _leftovers
    rows = await places(row_id)
    await db.run("DELETE FROM countdowns WHERE id = ?", row_id)
    _leftovers = True
    for place in rows:
        if not place["auto"]:
            await take_down(bot, place)


# ---------------------------------------------------------------- بكل الكروبات والحسابات

PEOPLE = "is_blocked = 0 AND banned = 0 AND is_registered = 1 AND daily_alerts = 1"
CALLS = 3  # لكل حساب: رسالة جديدة، تثبيت، ومسح القديمة


async def reach() -> tuple[int, int]:
    """(كم كروب، كم حساب) يوصلهم إذا اشتغل بكل مكان."""
    return (await db.value("SELECT COUNT(*) FROM chats WHERE active = 1"),
            await db.value(f"SELECT COUNT(*) FROM users WHERE {PEOPLE}"))


async def everywhere(row_id: int, on: bool) -> None:
    """يشتغل: ينزل بكل الكروبات والحسابات بأول دورة. ينطفي: ينشال منها، ويبقى بالأماكن الموجّه إلها بس."""
    global _leftovers
    _leftovers = True
    await db.run("""UPDATE countdowns SET everywhere = ?, groups_done = NULL, people_done = NULL, next_at = ?
                    WHERE id = ? AND done = 0""", int(on), clock.epoch(), row_id)


async def people_count(row_id: int) -> int:
    return await db.value("SELECT COUNT(*) FROM countdown_people WHERE countdown_id = ?", row_id)


async def _still(row_id: int) -> bool:
    return bool(await db.value("SELECT everywhere FROM countdowns WHERE id = ?", row_id))


async def _all_groups(bot: Bot, row, key: str, media: str) -> None:
    """الكروبات اللي بعد ما نزل بيها (حتى اللي انضاف إلها البوت اليوم)."""
    for chat in await db.all(
            """SELECT chat_id, title FROM chats WHERE active = 1 AND chat_id NOT IN
               (SELECT chat_id FROM countdown_places WHERE countdown_id = ? AND chat_id IS NOT NULL)""", row["id"]):
        if not await _still(row["id"]):
            return
        try:
            await _land(bot, row, chat["chat_id"], chat["title"], key, media, auto=True)
        except TelegramAPIError as error:  # ممنوع من الصور هناك، أو طلع منه: نجرب بالصورة الجاية
            log.info("العد %s ما نزل بالكروب %s: %s", row["id"], chat["chat_id"], error)
    await db.run("UPDATE countdowns SET groups_done = ? WHERE id = ?", key, row["id"])


async def _all_people(bot: Bot, row_id: int) -> None:
    """كل حساب توصله صورة اليوم مثبتة، والبارحة تنمسح. إذا البوت انطفى بالنص، يكمل على الباقين."""
    global _leftovers
    last = 0
    try:
        if not (row := await get(row_id)):
            return
        key, media = scene(row, daily=True)[0], await photo(bot, row, daily=True)
        if not media:
            await asyncio.sleep(60)  # ما گدرنا نرفع الصورة: نجرب بعد دقيقة
            return
        while True:
            row = await get(row_id)
            if not row or not row["everywhere"]:
                _leftovers = True  # انطفى وإحنا نوزّع: اللي وصلهم ينمسح
                return
            if scene(row, daily=True)[0] != key:
                return
            batch = await db.all(
                f"""SELECT u.user_id, p.message_id FROM users u
                    LEFT JOIN countdown_people p ON p.user_id = u.user_id AND p.countdown_id = ?
                    WHERE u.user_id > ? AND {PEOPLE} AND COALESCE(p.pic, '') != ? ORDER BY u.user_id LIMIT ?""",
                row_id, last, key, A_SECOND)
            if not batch:
                break
            last, text = batch[-1]["user_id"], people_text(row)
            results = await asyncio.gather(*(_one_person(bot, row, one, key, media, text) for one in batch))
            if set(results) == {"failed"}:  # الشبكة واگعة: الدورة الجاية تكمل من هنا
                return
        for one in await db.all(
                f"""SELECT p.* FROM countdown_people p JOIN users u ON u.user_id = p.user_id
                    WHERE p.countdown_id = ? AND p.pic != ? AND u.is_blocked = 0 AND NOT ({PEOPLE})""", row_id, key):
            await _forget_person(bot, one)  # طفّى تنبيهاته: القديمة ما تبقى مثبتة عنده
        await db.run("UPDATE countdowns SET people_done = ? WHERE id = ?", key, row_id)
    finally:
        _spreading.discard(row_id)


async def _one_person(bot: Bot, row, person, key: str, media: str, text: str) -> str:
    user_id, over, sent = person["user_id"], row["target"] <= clock.epoch(), []

    async def send() -> None:
        sent.append(await bot.send_photo(user_id, media, caption=text, disable_notification=not over or None))

    await turn()
    result = await deliver(send)
    if result == "blocked":
        await db.run("UPDATE users SET is_blocked = 1 WHERE user_id = ?", user_id)
    if result != "sent":
        return result
    await db.run("INSERT OR REPLACE INTO countdown_people (countdown_id, user_id, message_id, pic) VALUES (?, ?, ?, ?)",
                 row["id"], user_id, sent[0].message_id, key)
    if not over:  # يوم الموعد ما يبقى شي مثبت
        await _pin(bot, sent[0])
    if person["message_id"]:
        await _erase(bot, user_id, person["message_id"])
    return result


async def _forget_person(bot: Bot, one) -> None:
    await db.run("DELETE FROM countdown_people WHERE countdown_id = ? AND user_id = ?", one["countdown_id"], one["user_id"])
    await _erase(bot, one["user_id"], one["message_id"])


async def _erase(bot: Bot, chat_id: int, message_id: int) -> None:
    """يمسح رسالة قديمة. إذا تليگرام ما قبل (عدّى عليها يومين)، على الأقل ما تبقى مثبتة."""
    try:
        await turn()
        await bot.delete_message(chat_id, message_id)
    except TelegramAPIError:
        with contextlib.suppress(TelegramAPIError):
            await bot.unpin_chat_message(chat_id, message_id=message_id)


async def _clean(bot: Bot) -> None:
    """يشيل رسايل العد اللي انطفى «بكل مكان» مالته أو انحذف."""
    global _leftovers
    gone = "LEFT JOIN countdowns c ON c.id = p.countdown_id WHERE (c.id IS NULL OR c.everywhere = 0)"
    try:
        while True:
            groups = await db.all(f"SELECT p.* FROM countdown_places p {gone} AND p.auto = 1 LIMIT ?", BATCH)
            persons = await db.all(f"SELECT p.* FROM countdown_people p {gone} LIMIT ?", BATCH)
            if not groups and not persons:
                _leftovers = False
                return
            for place in groups:
                await take_down(bot, place)
            for one in persons:
                await _forget_person(bot, one)
    finally:
        _spreading.discard(0)


async def _spread(bot: Bot) -> None:
    for row in await db.all("SELECT * FROM countdowns WHERE everywhere = 1"):
        if row["id"] not in _spreading and row["people_done"] != scene(row, daily=True)[0]:
            _spreading.add(row["id"])
            in_background(_all_people(bot, row["id"]))
    if _leftovers and 0 not in _spreading:  # 0: دور التنظيف
        _spreading.add(0)
        in_background(_clean(bot))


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
    await _spread(bot)


async def _refresh(bot: Bot, row, over: bool) -> None:
    """كل دقيقة يتعدل الكلام بس (طلب صغير). ومن يتغير الرقم الكبير: ترتفع صورة وحدة، وباقي الأماكن تاخذ رقمها."""
    global _leftovers
    try:
        rows, wide = await places(row["id"]), row["everywhere"]
        if not rows and not wide:
            return
        key, text = scene(row)[0], text_of(row)
        media, first = await _known(row["id"], key), None
        if not media and wide:
            media = await photo(bot, row)
        elif not media and any(place["pic"] != key for place in rows):
            fresh = await _draw(row)
            for place in [one for one in rows if one["chat_id"]][:TRIES]:
                sent = await _edit(bot, place, text, key, fresh)
                if isinstance(sent, Message) and (media := await _keep(row["id"], key, sent)):
                    first = place["id"]
                    break
            media = media or await photo(bot, row)
            rows = [place for place in await places(row["id"]) if place["id"] != first]  # هذا خلص
        for start in range(0, len(rows), BATCH):
            await asyncio.gather(*(
                _renew(bot, place, text, key, media, over) if wide and media and place["chat_id"] and place["pic"] != key
                else _edit(bot, place, text, key, media) for place in rows[start:start + BATCH]))
        if wide and media and not over and row["groups_done"] != key:
            await _all_groups(bot, row, key, media)
        if wide and not await _still(row["id"]):
            _leftovers = True  # انطفى وإحنا ننزّل
    finally:
        _busy.discard(row["id"])


async def _renew(bot: Bot, place, text: str, key: str, media: str, over: bool) -> None:
    """صورة جديدة: رسالة جديدة مثبتة، والقديمة تنمسح. بدون صوت، إلا يوم الموعد."""
    try:
        await turn()
        sent = await bot.send_photo(place["chat_id"], media, caption=text, disable_notification=not over or None,
                                    reply_markup=await _markup(bot, place))
    except TelegramRetryAfter:
        return
    except TelegramAPIError as error:
        await _trouble(place, error)
        return
    await db.run("UPDATE countdown_places SET message_id = ?, pic = ? WHERE id = ?", sent.message_id, key, place["id"])
    if not over:
        await _pin(bot, sent)
    await _erase(bot, place["chat_id"], place["message_id"])


async def _edit(bot: Bot, place, text: str, key: str, media):
    """يعدل مكان واحد. الرسايل النصية القديمة تتحول لصورة بنفس مكانها."""
    markup = await _markup(bot, place)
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
        await _trouble(place, error)
        return None


async def _trouble(place, error: TelegramAPIError) -> None:
    reason = str(error).lower()
    if isinstance(error, TelegramForbiddenError) or "not found" in reason or "message_id_invalid" in reason:
        await db.run("DELETE FROM countdown_places WHERE id = ?", place["id"])
    elif "identifier" in reason:  # رقم الصورة ما يشتغل (توكن جديد مثلاً): تنرسم من جديد
        await db.run("UPDATE countdowns SET pic_id = NULL, day_pic = NULL WHERE id = ?", place["countdown_id"])
    elif "not modified" not in reason:
        log.warning("العد %s ما تحدث: %s", place["countdown_id"], error)


async def tidy() -> None:
    """اللي خلص من شهر ينمسح."""
    old = "(SELECT id FROM countdowns WHERE done = 1 AND target < ?)"
    for table, column in (("countdown_places", "countdown_id"), ("countdown_people", "countdown_id"), ("countdowns", "id")):
        await db.run(f"DELETE FROM {table} WHERE {column} IN {old}", clock.epoch() - MONTH)
