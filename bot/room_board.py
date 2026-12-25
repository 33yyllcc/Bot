"""شكل السشن الجماعي ورسايله: بطاقة الكروب الحية، شاشة كل طالب بالخاص، وخبر كل مرحلة.

- الكروب اللي بيه البوت: بطاقة وحدة بس. بكل مرحلة تنزل من جديد حتى ترن (والقديمة تنمسح)، وبين المراحل تتعدل كل دقيقة.
  وكل 20 دقيقة: إذا انغطت بالسوالف، تنرفع لآخر الدردشة بدون صوت.
- اللي داخل السشن: البطاقة تتبدل يمه هو بس (رسالة ephemeral بمكان الأصلية)، وبيها «إنت داخل بالسشن»، والتحكم إذا أدمن.
  تليگرام ممكن يشيلها بأي وقت وترجع الأصلية، وتنشال من تنزل بطاقة جديدة. أي ضغطة ترجعها.
- البطاقة المشاركة (inline) تتعدل بمكانها، حتى لو البوت مو بالكروب.
- الخاص: كل واحد داخل توصله شاشة السشن بكل مرحلة، والقديمة تنمسح، فما تتراكم الرسايل.
"""

import asyncio
import contextlib
import logging
import time

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import CallbackQuery, EphemeralMessageParameters, Message

from bot import chats, clock, people, points, quiet, rooms
from bot.broadcaster import in_background, send_paced, turn
from bot.database import db
from bot.store import store
from bot.ui import HOME, LINE, RED, bar, btn, count, duration, esc, hour_tag, kb, link, live_tag, nick, rtl, with_effect

log = logging.getLogger(__name__)

MEDALS = ("🥇", "🥈", "🥉")
SHOWN = 8  # أسماء بالبطاقة
EDIT_EVERY = 55  # ثانية: تعديل الوقت الباقي
EDIT_SOON = 8  # بعد دخول أو تشجيع
LIVE_CARDS = 25  # أكثر من هالعدد: القديمة تتعدل بتغيير المرحلة بس
CHECK_EVERY = 20 * 60  # البطاقة تبقى آخر رسالة بالكروب
COPIES = 20  # نسخ تتعدل بالدورة الوحدة، بكل الكروبات سوا
TIDY_UP_TO = 100  # سشن أكبر من هذا ما نمسح شاشاته القديمة (كل مسحة طلب من تليگرام)
_shown: dict[int, tuple[str, float]] = {}  # البطاقة ← (آخر نص، وقته)
_dirty: set[int] = set()
_later: dict[int, tuple[str, float]] = {}  # تغيير وقت: خبر واحد بعد ما المشرف يخلص ضغط
_editing: set[int] = set()
_copied: dict[tuple[int, int], tuple[str, float]] = {}  # (السشن، الشخص) ← آخر نسخة شافها ووقتها
_posting: dict[int, asyncio.Lock] = {}  # بطاقة وحدة بالمرة لكل كروب

LAZY = "👀 <b>يا كسول!</b>\nربعك صارلهم فترة يدرسون وإنت بعدك تتصفح. گوم افتح كتابك 😠📚"
HEADS = {
    "begin": "🚀 <b>بدا السشن!</b> خلي التلفون بعيد وركّز.",
    "study": "📖 <b>بدت الجولة!</b> خلي التلفون بعيد وركّز.",
    "rest": "☕ <b>استراحة!</b> اشرب ماي وتحرك، واضغط «موجود» حتى نعرف إنك ويانا.",
    "paused": "⏸ <b>السشن واگف شوية.</b> أخبرك أول ما يكمل.",
    "resumed": "▶️ <b>كملنا السشن!</b>",
    "time": "⏱ <b>تغير وقت السشن.</b>",
    "soon": "⏰ <b>السشن يبدي بعد دقايق.</b> جهز كتابك.",
}


def forget() -> None:
    for kept in (_shown, _dirty, _later, _editing, _posting, _copied):
        kept.clear()


# ---------------------------------------------------------------- الكلام

def name_of(room) -> str:
    if room["kind"] == "library":
        return "المكتبة"
    return f"سشن {room['title']}" if room["kind"] in ("group", "team") else room["title"]


def plan_text(work: int, rest: int, rounds: int) -> str:
    if rounds == 1:
        return f"{count(work, 'minute')} دراسة"
    return (f"{count(rounds, 'round')} × {count(work, 'minute')}"
            + (f"، وبينهن {count(rest, 'minute')} استراحة" if rest else "، بدون استراحة"))


def head_of(room) -> list[str]:
    lines = [f"📚 <b>{esc(name_of(room))}</b>"]
    if room["topic"]:
        lines.append(f"📘 {esc(room['topic'])}")
    return lines


def plan_lines(room) -> list[str]:
    """وقت الدراسة والاستراحة، كل واحد بسطره."""
    many = room["rounds"] > 1
    lines = [f"📖 الدراسة: <b>{count(room['study'], 'minute')}</b>" + (" بكل جولة" if many else "")]
    if many:
        lines.append(f"☕ الاستراحة: <b>{count(room['rest'], 'minute')}</b>" if room["rest"] else "☕ بدون استراحة")
    return lines


def studied_of(room) -> int:
    """كم ثانية درسوا بالسشن لحد هسه."""
    running = min(clock.epoch(), room["ends_at"]) - room["phase_at"] if room["phase"] == "study" else 0
    return (room["studied_s"] or 0) + max(running, 0)


def phase_lines(room, private: bool = False, mine: dict | None = None) -> list[str]:
    """فوگ البطاقة: شنو دا يصير هسه، شگد باقي، شگد صار، والخطة.

    بالخاص الوقت الباقي يحسبه تليگرام وحده، لأن الرسالة ما تتعدل كل دقيقة. mine: دقايق الطالب نفسه.
    """
    left, phase = rooms.left_of(room), room["phase"]
    minutes = count(-(-left // 60), "minute")
    if phase == "wait":
        if not room["ends_at"]:
            when = "⏳ <b>يبدي أول ما يدخل واحد</b>" if room["kind"] == "group" else "⏳ <b>ينتظر البداية</b>"
        else:
            when = (f"⏰ <b>يبدي الساعة {hour_tag(room['ends_at'])}</b>" if left > 15 * 60
                    else f"⏳ <b>يبدي بعد {minutes}</b>")
        return [when, "", *plan_lines(room), *([f"🔁 الجولات: <b>{room['rounds']}</b>"] if room["rounds"] > 1 else [])]
    lines = [{"study": "📖 <b>دراسة</b>", "rest": "☕ <b>استراحة</b>", "paused": "⏸ <b>واگف شوية</b>"}[phase]]
    if phase == "paused":
        lines += ["", f"⏳ باقي من المرحلة: <b>{minutes}</b>"]
    else:
        lines += [bar(room["span"] - left, room["span"], 12), "",
                  f"⏳ يخلص: <b>{live_tag(room['ends_at'])}</b>" if private
                  else f"⏳ الباقي: <b>{minutes}</b> ({hour_tag(room['ends_at'])})"]
    if mine:
        lines.append(f"⏱ صارلك: <b>{duration(mine['minutes'])}</b>" if mine["minutes"] else "⏱ صارلك: <b>توك بديت</b>")
    elif (done := studied_of(room) // 60) and room["kind"] != "library":
        lines.append(f"⏱ صارلهم يدرسون: <b>{duration(done)}</b>")
    if room["rounds"] > 1:
        then = ""
        if phase == "rest":
            then = " · نكملها بعد الاستراحة" if room["after_s"] else f" · الجاية {room['round'] + 1}"
        lines.append(f"🔁 الجولة: <b>{room['round']} من {room['rounds']}</b>{then}")
    return lines + plan_lines(room)


def power_line(room, total: int) -> str | None:
    if room["kind"] == "library":
        return None
    tier, coming = rooms.tier_of(total)
    line = f"💪 {tier.icon} <b>تير {tier.letter}</b> · {total:,} دقيقة" if tier else f"💪 القوة: {total:,} دقيقة"
    return line + (f" (باقي {coming.need - total:,} لتير {coming.letter} {coming.icon})" if coming else " 🔥")


def prize_line(room, total: int) -> str | None:
    base = rooms.plan_bonus(room)
    if room["kind"] == "library" or not base:
        return None
    tier = rooms.tier_of(total)[0]
    more = f" + {tier.bonus} لتير {tier.letter}" if tier else "، وتزيد كل ما يصعد التير"
    return f"🏁 اللي يكمل للأخير: <b>{count(base, 'point')}</b>{more}"


def people_lines(rows: list[dict], limit: int = SHOWN, me: int | None = None) -> list[str]:
    """كل عضو بسطر: مركزه، اسمه، دقايقه، وعلاماته. كلهم من اليمين، عربي لو إنكليزي."""
    lines = []
    for place, row in enumerate(rows):
        if place >= limit and row["user_id"] != me:
            continue
        marks = "".join(mark for mark, on in (
            ("👮", row["admin"]), ("🔥", row["cheers"]), ("🎯", row["goal_done"]), ("😴", row["state"] == "idle")) if on)
        medal = MEDALS[place] if place < 3 and row["minutes"] else f"{place + 1}."
        name = f"<b>{nick(row['name'])}</b>" + (" (إنت)" if row["user_id"] == me else "")
        lines.append(" · ".join([f"{medal} {name}", *([f"{row['minutes']} د"] if row["minutes"] else []),
                                 *([marks] if marks else []), *([] if row["here"] else ["<i>طلع</i>"])]))
    hidden = len(rows) - len(lines)
    return lines + ([f"<i>وياهم {count(hidden, 'student')}</i>"] if hidden > 0 else [])


def people_block(rows: list[dict], limit: int = SHOWN, me: int | None = None) -> list[str]:
    """الأسماء داخل إطار وحدها، تحت تفاصيل السشن."""
    lines = people_lines(rows, limit, me)
    return [f"<blockquote>{chr(10).join(lines)}</blockquote>"] if lines else []


def result_lines(room, rows: list[dict], me: int | None = None, limit: int = 5) -> list[str]:
    if room["phase"] == "cancelled":
        return [f"🚫 <b>انلغى {esc(name_of(room))}</b>", "دقايق اللي درس محفوظة إله."] if room["began_at"] else [
            f"🚫 <b>انسد {esc(name_of(room))}</b>", "ما بدا. نفتح غيره بأي وقت."]
    lines = [f"🏁 <b>خلص {esc(name_of(room))}!</b>", LINE,
             f"⏱ {duration(room['studied_s'] // 60)} دراسة · 👥 {count(room['people'], 'student')}"]
    if (power := power_line(room, room["minutes"])) and room["minutes"]:
        lines.append(power)
    if rows and room["minutes"]:
        lines += [LINE, "🏅 <b>الأكثر تفاعل</b>", *people_block([dict(row) | {"here": True} for row in rows], limit, me)]
    finished = [row for row in rows if row["finished"]]
    if finished and me is None:
        prize = max(row["bonus"] for row in finished)
        lines += ["", f"🎁 {count(len(finished), 'student')} {'كمل' if len(finished) == 1 else 'كملوا'} للأخير"
                  + (f" وربحوا لحد {count(prize, 'point')}" if prize else "")]
    return lines


def more_lines(room, total: int) -> list[str]:
    """قوة السشن وجائزته: آخر التفاصيل اللي فوگ."""
    lines = [line for line in (power_line(room, total) if room["began_at"] else None, prize_line(room, total)) if line]
    return [LINE, *lines] if lines else []


def crowd_lines(room, here: list[dict], limit: int = SHOWN, me: int | None = None) -> list[str]:
    cheers = f" · 🔥 {room['cheers']}" if room["cheers"] else ""
    return [f"👥 <b>المشاركين هسه: {len(here)}</b>{cheers}", *people_block(here, limit, me)]


# ---------------------------------------------------------------- البطاقة

async def card(bot: Bot, room, rows: list[dict], mine: int | None = None) -> tuple[str, object]:
    """بطاقة الكروب: (الكلام، الأزرار). mine: نسخة هالشخص (داخل السشن) اللي يشوفها هو بس."""
    code, me = room["code"], await bot.me()
    if room["phase"] in rooms.OVER:
        text = rtl("\n".join(result_lines(room, rows)))
        if room["kind"] == "group":
            return text, kb([btn("🔁 سشن ثاني", "rc_new"), btn("🏆 توب الكروب", "rc_top")])
        return text, kb(link("➕ افتح سشن إلك ولربعك", f"https://t.me/{me.username}?start=m_rooms"))
    here, total = [row for row in rows if row["here"]], rooms.strength(rows)
    lines = [*head_of(room), LINE, *phase_lines(room, private=mine is not None), *more_lines(room, total), LINE,
             *(crowd_lines(room, here, me=mine) if here else ["👥 بعد محد دخل. تكون أول واحد؟"])]
    group = room["kind"] == "group"
    # الأصلية يشوفها الكل، فالتحكم يبين بيها (ويشتغل للأدمنية بس). بنسخة الشخص يبين إذا هو أدمن
    boss = group and (mine is None or await is_boss(bot, room, mine))
    return rtl("\n".join(lines)), kb(
        btn("🙋 أدخل السشن" if mine is None else "✅ إنت داخل بالسشن", f"rc_in_{code}"),
        [btn("🔥 شجّعهم", f"rc_fire_{code}"),
         btn("✋ موجود" if room["phase"] == "rest" else "👤 وضعي", f"rc_me_{code}")] if room["began_at"] else None,
        btn("🧠 مسابقة سريعة", "rq_new") if group and room["phase"] == "rest" else None,
        [btn("▶️ نبدي هسه", f"rc_go_{code}") if room["phase"] == "wait" else None,
         btn("⚙️ التحكم", f"rc_ctl_{code}")] if boss else None)


# ---------------------------------------------------------------- نسخة الشخص اللي داخل

async def personal(bot: Bot, call: CallbackQuery, room) -> None:
    """ضغط وهو داخل السشن: البطاقة تتبدل يمه هو بس."""
    message, user_id = call.message, call.from_user.id
    if not isinstance(message, Message) or room["phase"] in rooms.OVER:
        return  # مشاركة (inline): البوت مو بهالمحادثة، فما يگدر يشيل النسخة بعدين
    if message.ephemeral_message_id:
        await _keep_copy(room["id"], user_id, message.chat.id, message.ephemeral_message_id)
        await _edit_copy(bot, room["id"], user_id)
        return
    text, markup = await card(bot, room, await rooms.crowd(room), user_id)
    try:
        sent = await bot.send_message(
            message.chat.id, text, reply_markup=markup, ephemeral_message_parameters=EphemeralMessageParameters(
                callback_query_id=call.id, replace_callback_query_message=True))
    except TelegramAPIError as error:  # النافذة اللي طلعتله تكفي
        log.info("نسخة البطاقة ما تبدلت: %s", error)
        return
    old = await rooms.person(room["id"], user_id)
    if not sent.ephemeral_message_id or not old:
        return
    if old["copy"] and old["copy"] != sent.ephemeral_message_id:
        in_background(_erase_copy(bot, old["copy_chat"], user_id, old["copy"]))
    await _keep_copy(room["id"], user_id, message.chat.id, sent.ephemeral_message_id)
    _copied[room["id"], user_id] = (text, time.monotonic())


async def _keep_copy(room_id: int, user_id: int, chat_id: int | None, copy_id: int | None) -> None:
    await db.run("UPDATE room_people SET copy = ?, copy_chat = ? WHERE room_id = ? AND user_id = ?",
                 copy_id, chat_id, room_id, user_id)


async def _edit_copy(bot: Bot, room_id: int, user_id: int) -> None:
    row, room = await rooms.person(room_id, user_id), await rooms.by_id(room_id)
    if not row or not row["copy"]:
        return
    if room["phase"] in rooms.OVER or row["state"] not in ("in", "idle"):  # طلع: ترجعله الأصلية
        await _drop_copies(bot, room_id, user_id=user_id)
        return
    text, markup = await card(bot, room, await rooms.crowd(room), user_id)
    same = _copied.get((room_id, user_id), ("", 0))[0] == text
    _copied[room_id, user_id] = (text, time.monotonic())
    if same:
        return
    try:
        await turn()
        await bot.edit_ephemeral_message_text(chat_id=row["copy_chat"], receiver_user_id=user_id,
                                              ephemeral_message_id=row["copy"], text=text, reply_markup=markup)
    except TelegramRetryAfter:
        _copied[room_id, user_id] = ("", time.monotonic())
    except TelegramAPIError as error:
        if "not modified" not in str(error).lower():  # راحت من عنده
            await _keep_copy(room_id, user_id, None, None)


async def _erase_copy(bot: Bot, chat_id: int, user_id: int, copy_id: int) -> None:
    with contextlib.suppress(TelegramAPIError):
        await turn()
        await bot.delete_ephemeral_message(chat_id=chat_id, receiver_user_id=user_id, ephemeral_message_id=copy_id)


async def _drop_copies(bot: Bot, room_id: int, chat_id: int | None = None, user_id: int | None = None) -> None:
    """البطاقة الأصلية تبدلت أو خلص السشن: النسخ القديمة تنشال بالخلفية."""
    rows = [row for row in await db.all("SELECT * FROM room_people WHERE room_id = ? AND copy IS NOT NULL", room_id)
            if chat_id in (None, row["copy_chat"]) and user_id in (None, row["user_id"])]
    for row in rows:
        _copied.pop((room_id, row["user_id"]), None)
        await _keep_copy(room_id, row["user_id"], None, None)

    async def erase() -> None:
        for row in rows:
            await _erase_copy(bot, row["copy_chat"], row["user_id"], row["copy"])

    if rows:
        in_background(erase())


async def fresh_copies(bot: Bot) -> None:
    """نسخة وحدة بالدورة لكل كروب (الأقدم): التعديلات تبقى قليلة، والوقت الباقي أصلاً يحسبه تليگرام وحده."""
    now, oldest = time.monotonic(), {}
    for row in await db.all(f"""SELECT p.room_id, p.user_id, p.copy_chat FROM rooms r
                                JOIN room_people p ON p.room_id = r.id
                                WHERE r.phase IN {rooms.LIVE} AND p.copy IS NOT NULL"""):
        at = _copied.get((row["room_id"], row["user_id"]), ("", float("-inf")))[1]
        if now - at >= EDIT_EVERY and at < oldest.get(row["copy_chat"], (float("inf"),))[0]:
            oldest[row["copy_chat"]] = (at, row)
    for _, row in sorted(oldest.values(), key=lambda one: one[0])[:COPIES]:
        in_background(_edit_copy(bot, row["room_id"], row["user_id"]))


async def _send_card(bot: Bot, room, chat_id: int, thread_id: int | None, text: str, markup, silent: bool) -> int | None:
    try:
        await turn()
        sent = await bot.send_message(chat_id, text, reply_markup=markup, message_thread_id=thread_id,
                                      disable_notification=silent or None)
    except TelegramForbiddenError:
        await chats.gone(chat_id)
        return None
    except TelegramAPIError as error:
        log.warning("بطاقة السشن %s ما نزلت بالكروب %s: %s", room["code"], chat_id, error)
        return None
    return sent.message_id


async def post(bot: Bot, room, chat_id: int, thread_id: int | None = None, lift: int | None = None) -> bool:
    """بطاقة جديدة بالكروب، والقديمة تنمسح: دايماً وحدة بس.

    lift: رقم البطاقة اللي نريد نرفعها لآخر الدردشة (بدون صوت). إذا تبدلت قبل ما نوصل، ما نسوي شي.
    """
    async with _posting.setdefault(chat_id, asyncio.Lock()):
        old = await db.all("SELECT * FROM room_cards WHERE room_id = ? AND chat_id = ?", room["id"], chat_id)
        if lift and all(row["id"] != lift for row in old):
            return False
        text, markup = await card(bot, room, await rooms.crowd(room))
        message_id = await _send_card(bot, room, chat_id, thread_id, text, markup, bool(lift))
        if not message_id:
            return False
        await db.run("DELETE FROM room_cards WHERE room_id = ? AND chat_id = ?", room["id"], chat_id)
        fresh = await db.run(
            "INSERT INTO room_cards (room_id, chat_id, message_id, thread_id, checked_at) VALUES (?, ?, ?, ?, ?)",
            room["id"], chat_id, message_id, thread_id, clock.epoch())
        _shown[fresh.id] = (text, time.monotonic())
        for row in old:
            _shown.pop(row["id"], None)
            with contextlib.suppress(TelegramAPIError):
                await bot.delete_message(chat_id, row["message_id"])
        await _drop_copies(bot, room["id"], chat_id)
    return True


async def stay_last(bot: Bot) -> None:
    """كل 20 دقيقة: البطاقة بعدها آخر رسالة بالكروب؟ إذا لا، تنمسح وتنزل من جديد. والمسابقة الشغّالة ما ننزل بنصها."""
    now = clock.epoch()
    for row in await db.all(
            f"""SELECT c.* FROM room_cards c JOIN rooms r ON r.id = c.room_id
                WHERE c.chat_id IS NOT NULL AND r.phase IN {rooms.LIVE} AND COALESCE(c.checked_at, 0) <= ?
                AND NOT EXISTS (SELECT 1 FROM contests q WHERE q.chat_id = c.chat_id AND q.ended_at IS NULL)""",
            now - CHECK_EVERY):
        await db.run("UPDATE room_cards SET checked_at = ? WHERE id = ?", now, row["id"])
        room = await rooms.by_id(row["room_id"])
        thread_id = thread_of(room, row)
        if not quiet.is_last(row["chat_id"], thread_id, row["message_id"]):
            in_background(post(bot, room, row["chat_id"], thread_id, lift=row["id"]))


def thread_of(room, row) -> int | None:
    return row["thread_id"] or (room["thread_id"] if row["chat_id"] == room["chat_id"] else None)


async def keep_inline(room_id: int, inline_id: str) -> None:
    """بطاقة انشاركت بكروب ثاني: نتذكرها حتى تبقى حية."""
    await db.run("INSERT OR IGNORE INTO room_cards (room_id, inline_id) VALUES (?, ?)", room_id, inline_id)
    _dirty.add(room_id)


async def _edit(bot: Bot, row, text: str, markup) -> None:
    if row["id"] in _editing:
        return
    _editing.add(row["id"])
    where = {"inline_message_id": row["inline_id"]} if row["inline_id"] else {
        "chat_id": row["chat_id"], "message_id": row["message_id"]}
    try:
        await turn()
        await bot.edit_message_text(text, **where, reply_markup=markup)
        _shown[row["id"]] = (text, time.monotonic())
    except TelegramRetryAfter as wait:
        _shown[row["id"]] = (_shown.get(row["id"], ("", 0))[0], time.monotonic() + wait.retry_after)
    except TelegramAPIError as error:
        _shown[row["id"]] = (text, time.monotonic())
        reason = str(error).lower()
        if isinstance(error, TelegramForbiddenError) or "not found" in reason or "message_id_invalid" in reason:
            await db.run("DELETE FROM room_cards WHERE id = ?", row["id"])
            _shown.pop(row["id"], None)
    finally:
        _editing.discard(row["id"])


def refresh(room_id: int) -> None:
    """شي تغير (دخول، تشجيع): البطاقات تتعدل بعد ثواني."""
    _dirty.add(room_id)


async def flush(bot: Bot) -> None:
    """كل كم ثانية: البطاقات اللي وقتها تغير أو صار بيها شي."""
    now = time.monotonic()
    rows = await db.all(
        f"""SELECT c.* FROM room_cards c JOIN rooms r ON r.id = c.room_id WHERE r.phase IN {rooms.LIVE} ORDER BY c.id""")
    by_room: dict[int, list] = {}
    for row in rows:
        by_room.setdefault(row["room_id"], []).append(row)
    for room_id, cards in by_room.items():
        wait = EDIT_SOON if room_id in _dirty else EDIT_EVERY
        due = [row for row in cards[-LIVE_CARDS:] if now - _shown.get(row["id"], ("", float("-inf")))[1] >= wait]
        if not due:
            continue
        room = await rooms.by_id(room_id)
        text, markup = await card(bot, room, await rooms.crowd(room))
        if len(due) == len(cards[-LIVE_CARDS:]):
            _dirty.discard(room_id)
        for row in due:
            if text != _shown.get(row["id"], ("", 0))[0]:
                in_background(_edit(bot, row, text, markup))
    _dirty.intersection_update(by_room)


# ---------------------------------------------------------------- الخاص

async def is_boss(bot: Bot, room, user_id: int) -> bool:
    """منو يتحكم: سشن الكروب لأدمنية الكروب بس، وسشن البوت لصاحبه والمشرفين اللي اختارهم."""
    if room["kind"] == "group":
        return await chats.is_admin(bot, room["chat_id"], user_id)
    if room["kind"] == "library":
        return bool(await people.role_of(user_id))
    if room["host_id"] == user_id or (room["kind"] == "team" and await db.value(
            "SELECT 1 FROM study_groups WHERE id = ? AND creator_id = ?", room["team_id"], user_id)):
        return True
    mine = await rooms.person(room["id"], user_id)
    return bool(mine and mine["admin"] and mine["state"] in ("in", "idle"))


async def screen(bot: Bot, room, user_id: int, head: str | None = None, rows: list[dict] | None = None):
    """شاشة السشن للطالب بالخاص: (الكلام، الأزرار)."""
    rows, code = await rooms.crowd(room) if rows is None else rows, room["code"]
    mine = next((row for row in rows if row["user_id"] == user_id), None)
    if room["phase"] in rooms.OVER:
        return await result(room, rows, mine)
    here, inside = [row for row in rows if row["here"]], bool(mine and mine["here"])
    total = rooms.strength(rows)
    lines = [head, ""] if head else []
    lines += [*head_of(room), LINE, *phase_lines(room, True, mine if inside else None)]
    if inside and mine["state"] == "idle":
        lines.append("😴 <i>عدّادك واگف، اضغط «موجود»</i>")
    if inside and mine["goal"]:
        lines.append(f"🎯 هدفك: {esc(mine['goal'])}{' ✅' if mine['goal_done'] else ''}")
    lines += [*more_lines(room, total), LINE, *crowd_lines(room, here, 10, user_id)]
    boss = await is_boss(bot, room, user_id)
    if not inside:
        return rtl("\n".join(lines)), kb(btn("🙋 أدخل السشن", f"rp_in_{code}"),
                                         btn("🎛 التحكم بالسشن", f"rm_ctl_{code}") if boss else None, HOME)
    here_button = btn("✋ موجود، أكمل وياكم", f"rp_here_{code}")
    return rtl("\n".join(lines)), kb(
        here_button if room["phase"] == "rest" or mine["state"] == "idle" else btn("🔄 شگد باقي؟", f"rp_see_{code}"),
        [btn("🔥 شجّعهم", f"rp_fire_{code}"), btn("🎯 هدفي", f"rp_goal_{code}")],
        btn("📤 جيب ربعك للسشن", f"rp_share_{code}"),
        [btn("👥 الموجودين", f"rp_who_{code}"), btn("🎛 التحكم", f"rm_ctl_{code}") if boss else HOME],
        btn("🚪 أطلع من السشن", f"rp_out_{code}", RED))


async def result(room, rows: list[dict], mine: dict | None) -> tuple[str, object]:
    """النتيجة للطالب: شنو سوّى هو، وشلون چان السشن."""
    me, code = mine["user_id"] if mine else None, room["code"]
    if not mine or room["phase"] == "cancelled":
        return rtl("\n".join(result_lines(room, rows, me))), kb(btn("👥 السشنات", "rooms_menu"), HOME)
    lines = ["🎉 <b>عاشت إيدك!</b>" if mine["finished"] else "👏 <b>خلص السشن</b>", ""]
    gains = [f"⏱ درست <b>{count(mine['minutes'], 'minute')}</b>"]
    if mine["points"]:
        gains.append(f"⭐ +{count(mine['points'], 'point')} دراسة")
    if mine["bonus"]:
        gains.append(f"🏁 +{count(mine['bonus'], 'point')} جائزة الإكمال")
    lines += [*gains, "", *result_lines(room, rows, me)]
    asks = mine["goal"] and not mine["goal_done"]
    if mine["goal"]:
        lines += ["", f"🎯 هدفك: {esc(mine['goal'])}{'' if asks else ' ✅'}"]
    again = room["kind"] in ("bot", "team") and room["host_id"] == me
    return rtl("\n".join(lines)), kb(
        btn("✅ كملت هدفي", f"rp_done_{code}") if asks else None,
        btn("🔁 سشن ثاني بنفس الخطة", f"rm_again_{code}") if again else None,
        [btn("🏆 توب السشنات", "rooms_top"), HOME])


async def _tell(bot: Bot, room, rows: list[dict], event: str) -> None:
    """شاشة السشن لكل واحد داخل: جديدة حتى ترن، والقديمة تنمسح."""
    over = room["phase"] in rooms.OVER
    here = {row["user_id"]: row for row in rows
            if row["here"] and (row["state"] == "in" or over or row["left_at"] == room["phase_at"])}
    kept: list = []

    async def one(user_id: int):
        head = HEADS.get(event)
        if here[user_id]["state"] == "idle" and not over:
            head = ("👀 <b>وينك؟</b> صارت استراحتين وما بين منك شي، فوگفنا عدّاد دقايقك.\n"
                    "اضغط «موجود» ويرجع يحسب من هسه.")
        text, markup = await screen(bot, room, user_id, head, rows)
        effect = "party" if event == "done" and here[user_id]["finished"] else None
        return await with_effect(effect, lambda fx: bot.send_message(
            user_id, text, reply_markup=markup, message_effect_id=fx, disable_notification=event == "time" or None))

    await send_paced(bot, list(here), one, kept)
    for user_id, sent in kept:
        await db.run("UPDATE room_people SET screen = ? WHERE room_id = ? AND user_id = ?",
                     None if over else sent.message_id, room["id"], user_id)
        if (old := here[user_id]["screen"]) and len(here) <= TIDY_UP_TO:
            await turn()
            with contextlib.suppress(TelegramAPIError):
                await bot.delete_message(user_id, old)
    if over:
        giant = room["phase"] == "done" and room["minutes"] >= rooms.GIANT
        for user_id in here:
            await points.celebrate(bot, user_id, *(["a54"] if giant and here[user_id]["finished"] else []))


# ---------------------------------------------------------------- خبر كل مرحلة

async def announce(bot: Bot, event: str, room_id: int) -> None:
    """صار شي بالسشن: الكروبات تتحدث، وكل واحد داخل يوصله بالخاص."""
    room = await rooms.by_id(room_id)
    if not room:
        return
    rows = await rooms.crowd(room)
    _later.pop(room_id, None)
    _dirty.discard(room_id)
    text, markup = await card(bot, room, rows)
    over = room["phase"] in rooms.OVER
    quiet = event == "time" or (over and not room["began_at"])  # ما تستاهل رسالة جديدة بالكروب: تتعدل بمكانها
    for row in await db.all("SELECT * FROM room_cards WHERE room_id = ?", room_id):
        if row["inline_id"] or quiet:
            await _edit(bot, row, text, markup)
        else:
            await post(bot, room, row["chat_id"], thread_of(room, row))
    if over:
        for row in await db.all("SELECT id FROM room_cards WHERE room_id = ?", room_id):
            _shown.pop(row["id"], None)
        await db.run("DELETE FROM room_cards WHERE room_id = ?", room_id)
        await _drop_copies(bot, room_id)
    await _tell(bot, room, rows, event)


def tell_later(room_id: int, event: str = "time", seconds: int = 8) -> None:
    """المشرف دا يزيد وينقص: خبر واحد للكل بعد ما يستقر."""
    _later[room_id] = (event, time.monotonic() + seconds)
    _dirty.add(room_id)


async def nudge(bot: Bot) -> None:
    """سشن الربع بنص أول جولة: تنبيه للي بعده ما دخل ولا دا يدرس (إلا اللي طافي التنبيهات)."""
    for room in await db.all(
            """SELECT * FROM rooms WHERE kind = 'team' AND phase = 'study' AND round = 1 AND nudged = 0
               AND (phase_at + ends_at) / 2 <= ?""", clock.epoch()):
        await db.run("UPDATE rooms SET nudged = 1 WHERE id = ?", room["id"])
        lazy = [row["user_id"] for row in await db.all(
            f"""SELECT u.user_id FROM group_members m JOIN users u ON u.user_id = m.user_id
                WHERE m.group_id = ? AND u.daily_alerts = 1 AND u.is_blocked = 0
                AND NOT EXISTS (SELECT 1 FROM study_timers t WHERE t.user_id = u.user_id AND t.phase != 'idle')
                AND NOT EXISTS (SELECT 1 FROM room_people p JOIN rooms r ON r.id = p.room_id WHERE p.user_id = u.user_id
                                AND (r.id = ? OR (p.state = 'in' AND r.phase IN {rooms.LIVE})))""",
            room["team_id"], room["id"])]
        markup = kb(btn("✅ أدخل وياهم", f"rp_in_{room['code']}"))
        in_background(send_paced(bot, lazy, lambda user_id, markup=markup: bot.send_message(
            user_id, LAZY, reply_markup=markup)))


async def tick(bot: Bot) -> None:
    """كل كم ثانية ويه باقي المواعيد."""
    for event, room_id in await rooms.tick():
        in_background(announce(bot, event, room_id))
    await nudge(bot)
    now = time.monotonic()
    for room_id, (event, at) in list(_later.items()):
        if at <= now:
            _later.pop(room_id, None)
            in_background(announce(bot, event, room_id))
    await stay_last(bot)
    await flush(bot)
    await fresh_copies(bot)


def bonus_text() -> str:
    each = store.get("room_points", rooms.BONUS_POINTS)
    return (f"🏁 اللي يكمل السشن للأخير ياخذ {count(each, 'point')} عن كل {rooms.BONUS_EVERY} دقيقة، "
            f"وفوگها نقاط التير (لحد {rooms.TIERS[0].bonus})." if each else "")

