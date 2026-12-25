"""السشن داخل كروبات تليگرام، والبطاقات اللي تنشارك (inline).

هالراوتر وحده: رسايل الكروبات ما تمر بالتسجيل والاشتراك، والبوت ما يسجل أي واحد يكتب بالكروب.
- «سشن دراسي»: تنزل بطاقة السشن مباشرة، باسم الكروب، وبيها زر الدخول.
- التحكم (أزرار البطاقة أو كلام مثل «وقف السشن») لأدمنية الكروب بس.
- الدردشة مسدودة على الأعضاء؟ كل الأوامر للأدمنية بس. الدخول للسشن وجواب المسابقة يبقن للكل.
- اللي يضغط «أدخل السشن» وهو مسجل ومشترك بالقنوات يدخل فوراً. غيره ينفتحله البوت: يسجل ويشترك، وبعدها يدخل وحده.
"""

import asyncio
import contextlib
import logging
import re

from aiogram import Bot, F, Router
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (
    CallbackQuery,
    ChatMemberUpdated,
    ChosenInlineResult,
    InlineQuery,
    InlineQueryResultArticle,
    InlineQueryResultCachedPhoto,
    InlineQueryResultsButton,
    InputTextMessageContent,
    Message,
    User,
)

from bot import (
    chat_words,
    chats,
    clock,
    contests,
    countdowns,
    invites,
    membership,
    people,
    quiet,
    room_board,
    rooms,
)
from bot.broadcaster import in_background, turn
from bot.database import db
from bot.handlers import contest
from bot.handlers.rooms import act, arrived
from bot.room_board import name_of, plan_text
from bot.texts import BRAND
from bot.ui import LINE, btn, clip, count, duration, esc, hour_text, kb, link, nick, notify, rtl, send_to, toast

log = logging.getLogger(__name__)
router = Router()  # رسايل الكروبات وأزرار البطاقات (app.py يوصلهن هنا)
router.include_router(contest.router)
inline = Router()

DAILY_LATE = 30 * 60  # البوت چان طافي أو الموعد انحط بعد وقته: السشن اليومي يبدي من باچر
DAILY_EMPTY = 3
GREET_AFTER = 3  # ثواني: إذا انضاف من زر مشاركة، بطاقة السشن تكفي عن الترحيب
_opening: dict[int, asyncio.Lock] = {}
ORDERS = {"go": "go", "pause": "hold", "resume": "hold", "skip": "skip", "end": "end", "kill": "kill"}
JOIN_SHORT = {
    "over": "هالسشن خلص 😕", "kicked": "🚫 المشرف طلعك من هالسشن", "locked": "🔒 الدخول مقفول هسه",
    "full": "👥 السشن ممتلي",
}

CLOSED = "🔒 الدردشة مسدودة هسه، والبوت يسمع من الأدمنية بس"


def private(me, payload: str) -> str:
    return f"https://t.me/{me.username}?start={payload}"


async def is_admin(event: Message | CallbackQuery, chat_id: int) -> bool:
    """أدمن بالكروب، حتى لو دا يكتب «مجهول» باسم الكروب."""
    if isinstance(event, Message) and event.sender_chat:
        return event.sender_chat.id == chat_id
    return bool(event.from_user) and await chats.is_admin(event.bot, chat_id, event.from_user.id)


async def unheard(event: Message | CallbackQuery, chat_id: int) -> bool:
    """الدردشة مسدودة وهو مو أدمن: البوت ما ينفذ شي إله."""
    return await chats.closed(event.bot, chat_id) and not await is_admin(event, chat_id)


# ---------------------------------------------------------------- كلام الكروب

@router.message(F.migrate_to_chat_id)
async def migrated(message: Message) -> None:
    await chats.moved(message.chat.id, message.migrate_to_chat_id)


@router.message(CommandStart())
async def added(message: Message, command: CommandObject, bot: Bot) -> None:
    """رابط ?startgroup=s_CODE: البوت انضاف للكروب حتى تنزل بطاقة سشن."""
    kind, _, code = (command.args or "").partition("_")
    room = await rooms.get(code) if kind == "s" and code else None
    await chats.remember(message.chat)
    if room and await unheard(message, message.chat.id):
        if message.from_user:
            await notify(bot, message.from_user.id, f"🔒 الدردشة مسدودة بـ <b>{esc(message.chat.title or 'هالكروب')}</b>، "
                                                    "فبس الأدمن يگدر يوجّه إله.")
        return
    if room and room["phase"] not in rooms.OVER:
        await room_board.post(bot, room, message.chat.id, thread_of(message))


@router.message(Command("session"))
async def session_command(message: Message, command: CommandObject, bot: Bot) -> None:
    plan, topic, _ = chat_words.details(chat_words.plain(command.args or ""))
    await asked_session(message, bot, plan, topic)


@router.message(Command("top"))
async def top_command(message: Message, bot: Bot) -> None:
    if not await unheard(message, message.chat.id):
        await show_top(bot, message.chat.id, thread_of(message))


@router.message(F.text, ~F.text.startswith("/"))
async def heard(message: Message, bot: Bot) -> None:
    if message.forward_origin or message.via_bot or (message.from_user and message.from_user.is_bot
                                                     and not message.sender_chat):
        return
    order = chat_words.read(message.text)
    if not order or await unheard(message, message.chat.id):
        return
    await chats.remember(message.chat)
    if order.what == "open":
        await asked_session(message, bot, order.plan, order.topic)
    elif order.what == "quiz":
        await contest.asked(message, bot, order.topic)
    elif order.what == "quiz_end":
        await contest.stop(message, bot)
    elif order.what == "top":
        await show_top(bot, message.chat.id, thread_of(message))
    elif room := await rooms.of_chat(message.chat.id):
        await obey(message, bot, room, order)
    elif order.what == "show":
        await asked_session(message, bot)


def thread_of(message: Message) -> int | None:
    return message.message_thread_id if message.is_topic_message else None


async def asked_session(message: Message, bot: Bot, plan=None, topic: str | None = None) -> None:
    if await unheard(message, message.chat.id):
        return
    await chats.remember(message.chat)
    if not await may_open(message, message.chat.id):
        await quiet.note(message, "🔒 بهالكروب الأدمنية بس يفتحون سشن.")
        return
    await open_session(bot, message.chat.id, message.from_user, thread_of(message), plan, topic)


async def may_open(event: Message | CallbackQuery, chat_id: int) -> bool:
    settings = await chats.get(chat_id)
    return settings["who"] != "admins" or bool(await rooms.of_chat(chat_id)) or await is_admin(event, chat_id)


async def open_session(bot: Bot, chat_id: int, person: User | None, thread_id: int | None = None,
                       plan: tuple[int, int, int] | None = None, topic: str | None = None) -> None:
    """ينفتح سشن باسم الكروب، أو تنزل بطاقة الموجود إذا أكو. اللي طلبه يدخل وحده إذا يعرفه البوت."""
    async with _opening.setdefault(chat_id, asyncio.Lock()):
        if room := await rooms.of_chat(chat_id):
            await room_board.post(bot, room, chat_id, thread_id)
            return
        chat = await chats.get(chat_id)
        known = person if person and not person.is_bot else None
        room = await rooms.create(
            known and known.id, clip(chat["title"], 60), plan or (chat["study"], chat["rest"], chat["rounds"]), "group",
            chat_id=chat_id, thread_id=thread_id, topic=topic, wait_s=chat["lobby"] * 60)
        if known and await ready(bot, known.id):
            await rooms.join(room["id"], known.id, clip(known.first_name, 20))
            if not chat["lobby"]:  # الأدمنية اختاروا «مباشرة»: يبدي بدون انتظار
                await rooms.begin(room["id"])
            in_background(greet_inside(bot, room["id"], known.id))
        if not await room_board.post(bot, await rooms.by_id(room["id"]), chat_id, thread_id):
            await rooms.close(room["id"], "cancelled")  # البوت ممنوع من الكتابة بهالكروب


async def obey(message: Message, bot: Bot, room, order: chat_words.Order) -> None:
    """أمر على السشن الشغّال بهالكروب."""
    if order.what == "show":
        await room_board.post(bot, room, message.chat.id, thread_of(message))
        return
    if not await is_admin(message, message.chat.id):
        await quiet.note(message, "🔒 بس أدمنية الكروب يتحكمون بالسشن.")
        return
    if order.what in ("pause", "resume") and (room["phase"] == "paused") != (order.what == "resume"):
        await quiet.note(message, "⏸ السشن واگف أصلاً." if order.what == "pause" else "▶️ السشن شغّال أصلاً.")
        return
    what = ORDERS.get(order.what) or {"rest": f"r{order.minutes or 10}", "plus": f"p{order.minutes}",
                                      "minus": f"m{order.minutes}"}[order.what]
    done, answer = await act(bot, room, what)
    if not done:
        await quiet.note(message, f"⚠️ {answer}")
    elif what[0] in "pm":  # باقي الأوامر تنزل بطاقة جديدة وحدها
        room = await rooms.by_id(room["id"])
        ends = f". تخلص المرحلة {hour_text(room['ends_at'])}" if room["phase"] in ("study", "rest") else ""
        await quiet.note(message, f"{answer}{ends}")


# ---------------------------------------------------------------- الدخول

async def ready(bot: Bot, user_id: int, fresh: bool = True) -> bool:
    """مسجل بالبوت، وما حاظره، ومشترك بكل قنوات الاشتراك: يگدر يدخل. fresh: يسأل تليگرام هسه، مو من المحفوظ."""
    user = await people.get(user_id)
    if not user or user["is_blocked"]:
        return False
    if await people.role_of(user_id):
        return True
    return bool(user["is_registered"]) and not await membership.missing(bot, user_id, fresh)


async def greet_inside(bot: Bot, room_id: int, user_id: int) -> None:
    """شاشة السشن بالخاص للي دخل من الكروب."""
    room = await rooms.by_id(room_id)
    text, markup = await room_board.screen(bot, room, user_id, "🎉 <b>دخلت السشن!</b>")
    try:
        sent = await bot.send_message(user_id, text, reply_markup=markup)
    except TelegramAPIError:
        return
    await db.run("UPDATE room_people SET screen = ? WHERE room_id = ? AND user_id = ?", sent.message_id, room_id, user_id)


async def of_card(call: CallbackQuery):
    room = await rooms.get(call.data.split("_")[2])
    if room and call.inline_message_id and room["phase"] not in rooms.OVER:
        await room_board.keep_inline(room["id"], call.inline_message_id)
    if not room or room["phase"] in rooms.OVER:
        await toast(call, JOIN_SHORT["over"], alert=True)
        return None
    return room


@router.callback_query(F.data.regexp(r"^rc_in_\w+$"))
async def join(call: CallbackQuery, bot: Bot) -> None:
    room = await of_card(call)
    if not room:
        return
    person = call.from_user
    if not await ready(bot, person.id):
        await send_to(call, private(await bot.me(), f"s_{room['code']}"))
        return
    result = await rooms.join(room["id"], person.id, clip(person.first_name, 20))
    if result == "inside":
        await toast(call, "✅ إنت داخل بالسشن. كمّل!")
        await room_board.personal(bot, call, room)
        return
    if result != "in":
        await toast(call, JOIN_SHORT[result], alert=True)
        return
    prize = rooms.plan_bonus(room)
    await toast(call, "✅ دخلت السشن! شاشته وصلتك بخاص البوت."
                + (f"\n🏁 كمّل للأخير وتاخذ {count(prize, 'point')}" if prize else ""), alert=True)
    await room_board.personal(bot, call, await rooms.by_id(room["id"]))
    user = await people.get(person.id)
    if user["is_registered"]:
        await people.check_in(user)
    await greet_inside(bot, room["id"], person.id)
    await arrived(bot, await rooms.by_id(room["id"]), person.id, clip(person.first_name, 20))


@router.callback_query(F.data.regexp(r"^rc_(fire|me)_\w+$"))
async def inside_only(call: CallbackQuery, bot: Bot) -> None:
    room = await of_card(call)
    if not room:
        return
    user_id = call.from_user.id
    rows = await rooms.crowd(room)
    mine = next((row for row in rows if row["user_id"] == user_id and row["here"]), None)
    if not mine:
        await toast(call, "🙋 ادخل السشن أول، وبعدها شجّع وتابع دقايقك", alert=True)
        return
    if not await ready(bot, user_id, fresh=False):
        await send_to(call, private(await bot.me(), f"s_{room['code']}"))
        return
    room_board.refresh(room["id"])
    if call.data.startswith("rc_fire"):
        await toast(call, "🔥 وصل تشجيعك للكل" if await rooms.cheer(room["id"], user_id)
                    else "🔥 تشجيعك واصل. دقيقة وشجعهم بعد")
        await room_board.personal(bot, call, await rooms.by_id(room["id"]))
        return
    if (room["phase"] == "rest" and await rooms.check(room["id"], user_id)) or await rooms.seen(room["id"], user_id):
        await toast(call, "✋ وصلت! كمّل هيج")
        await room_board.personal(bot, call, room)
        return
    place = 1 + rows.index(mine)
    left = count(-(-rooms.left_of(room) // 60), "minute")
    now = {"study": f"📖 دراسة، باقي {left}", "rest": f"☕ استراحة، باقي {left}",
           "paused": "⏸ السشن واگف شوية", "wait": "⏳ بعد ما بدا"}[room["phase"]]
    await toast(call, f"{now}\n⏱ دقايقك: {mine['minutes']}\n🏅 مركزك: {place} من {len(rows)}\n"
                      f"✋ حضورك: {mine['checks']}   🔥 تشجيعك: {mine['cheers']}", alert=True)
    await room_board.personal(bot, call, room)


# ---------------------------------------------------------------- أزرار الأدمنية

@router.callback_query(F.data.regexp(r"^rc_(go|ctl)_\w+$"))
async def control(call: CallbackQuery, bot: Bot) -> None:
    room = await of_card(call)
    if not room:
        return
    if not await room_board.is_boss(bot, room, call.from_user.id):
        await toast(call, "🔒 التحكم لأدمنية الكروب بس" if room["kind"] == "group" else "🔒 التحكم لصاحب السشن ومشرفيه",
                    alert=True)
        return
    if call.data.startswith("rc_ctl"):
        await send_to(call, private(await bot.me(), f"c_{room['code']}"))
        return
    done, answer = await act(bot, room, "go")
    await toast(call, answer, alert=not done)


@router.callback_query(F.data.in_({"rc_new", "rc_top"}))
async def after_end(call: CallbackQuery, bot: Bot) -> None:
    if not isinstance(call.message, Message):
        await toast(call, "اكتبوا «سشن دراسي» بالكروب 👇", alert=True)
        return
    chat, thread_id = call.message.chat, thread_of(call.message)
    if await unheard(call, chat.id):
        await toast(call, CLOSED, alert=True)
        return
    await chats.remember(chat)
    if call.data == "rc_top":
        await show_top(bot, chat.id, thread_id)
        return
    if not await may_open(call, chat.id):
        await toast(call, "🔒 بهالكروب الأدمنية بس يفتحون سشن", alert=True)
        return
    old = await db.one("SELECT * FROM rooms WHERE chat_id = ? ORDER BY id DESC LIMIT 1", chat.id)
    await open_session(bot, chat.id, call.from_user, thread_id,
                       (old["study"], old["rest"], old["rounds"]) if old else None, old["topic"] if old else None)


async def top_text(chat_id: int) -> str:
    chat = await chats.get(chat_id)
    minutes, place = await rooms.chat_week(chat_id)
    tier, coming = rooms.tier_of(minutes, rooms.CHAT_TIERS)
    stars, clever, since = await rooms.chat_stars(chat_id), await contests.stars(chat_id), clock.epoch() - rooms.WEEK
    done = await db.one(
        """SELECT COUNT(DISTINCT r.id) AS n, COUNT(DISTINCT p.user_id) AS people FROM rooms r
           JOIN room_people p ON p.room_id = r.id AND p.seconds >= ?
           WHERE r.chat_id = ? AND r.phase = 'done' AND r.ended_at >= ?""", rooms.PAY_FROM, chat_id, since)
    played = await db.one(
        """SELECT COUNT(DISTINCT c.id) AS n, COUNT(DISTINCT s.user_id) AS people, SUM(s.good) AS good, SUM(s.bad) AS bad
           FROM contests c JOIN contest_scores s ON s.contest_id = c.id WHERE c.chat_id = ? AND c.ended_at >= ?""",
        chat_id, since)
    medal = [*room_board.MEDALS, "4.", "5."]
    lines = [f"🏆 <b>توب {esc(chat['title'])}</b>", "<i>آخر 7 أيام</i>", LINE, "👥 <b>الدراسة</b>"]
    if minutes:
        lines += [f"⏱ درستوا: <b>{duration(minutes)}</b>", f"📚 السشنات: <b>{done['n']}</b>",
                  f"🙋 درسوا بيها: <b>{count(done['people'], 'student')}</b>",
                  f"📌 مركزكم بين الكروبات: <b>{place}</b>"]
        if tier:
            lines.append(f"{tier.icon} <b>تير {tier.letter}</b>")
        if coming:
            lines.append(f"⏫ باقي {coming.need - minutes:,} دقيقة لتير {coming.letter} {coming.icon}")
    elif await rooms.of_chat(chat_id):
        lines.append("💪 سشنكم شغّال هسه، وينحسب أول ما يخلص.")
    else:
        lines += ["بعد ما درستوا سوا هالأسبوع.", "اكتبوا «<b>سشن دراسي</b>» وابدوا أول سشن 👇"]
    if stars:
        rows = [f"{medal[n]} <b>{nick(row['name'])}</b> · {duration(row['minutes'])} · {count(row['n'], 'session')}"
                for n, row in enumerate(stars)]
        lines += [LINE, "🏅 <b>أكثر ناس درسوا</b>", f"<blockquote>{chr(10).join(rows)}</blockquote>"]
    if played["n"]:
        tried = (played["good"] or 0) + (played["bad"] or 0)
        lines += [LINE, "🧠 <b>المسابقات</b>",
                  f"🎮 لعبتوا: <b>{count(played['n'], 'contest')}</b> · {count(played['people'], 'student')}",
                  f"🎯 نسبة الصح: <b>{round(100 * (played['good'] or 0) / max(tried, 1))}%</b>"]
    if clever:
        rows = [f"{medal[n]} <b>{nick(row['name'])}</b> · ✅ {row['good']} من {row['good'] + row['bad']}"
                f" · {count(row['n'], 'contest')}" for n, row in enumerate(clever)]
        lines += ["", "👑 <b>أبطال المسابقات</b>", f"<blockquote>{chr(10).join(rows)}</blockquote>"]
    return rtl("\n".join(lines))


async def show_top(bot: Bot, chat_id: int, thread_id: int | None, head: str = "") -> None:
    try:
        sent = await bot.send_message(chat_id, head + await top_text(chat_id), message_thread_id=thread_id,
                                      reply_markup=kb([btn("🚀 سشن دراسي", "rc_new"), btn("🧠 مسابقة", "rq_new")]))
        if not head:
            await quiet.only(bot, "top", sent)
    except TelegramForbiddenError:
        await chats.gone(chat_id)
    except TelegramAPIError as error:
        log.warning("توب الكروب %s ما نزل: %s", chat_id, error)


# ---------------------------------------------------------------- مواعيد الكروب

async def daily(bot: Bot) -> None:
    """السشن اليومي: ينفتح وحده بوقته. إذا 3 أيام ورا بعض محد دخله، ينطفي حتى ما يصير إزعاج."""
    now, day = clock.now(), clock.day()
    for chat in await db.all(
            "SELECT * FROM chats WHERE active = 1 AND daily_at <= ? AND COALESCE(daily_day, '') != ?",
            now.strftime("%H:%M"), day):
        chat_id = chat["chat_id"]
        await db.run("UPDATE chats SET daily_day = ? WHERE chat_id = ?", day, chat_id)
        hour, minute = map(int, chat["daily_at"].split(":"))
        late = (now - now.replace(hour=hour, minute=minute, second=0)).total_seconds() > DAILY_LATE
        if late or await rooms.of_chat(chat_id):
            continue
        last = await db.one(
            "SELECT began_at FROM rooms WHERE chat_id = ? AND host_id IS NULL ORDER BY id DESC LIMIT 1", chat_id)
        empty = chat["daily_empty"] + 1 if last and not last["began_at"] else 0
        await db.run("UPDATE chats SET daily_empty = ? WHERE chat_id = ?", empty, chat_id)
        if empty >= DAILY_EMPTY:
            await db.run("UPDATE chats SET daily_at = NULL, daily_empty = 0 WHERE chat_id = ?", chat_id)
            with contextlib.suppress(TelegramAPIError):
                await bot.send_message(
                    chat_id, f"😴 صار {DAILY_EMPTY} أيام محد دخل السشن اليومي، فطفيته حتى ما أزعجكم.\n"
                             "أدمنية الكروب يرجعوه من الإعدادات، وتگدرون تكتبون «<b>سشن دراسي</b>» أي وقت.",
                    reply_markup=kb(link("⚙️ الإعدادات", private(await bot.me(), f"k_{chat_id}"))))
            continue
        in_background(open_session(bot, chat_id, None))


async def harvest(bot: Bot) -> None:
    """كل جمعة: كل كروب درس هالأسبوع ينزل بيه حصاده."""
    if clock.today().weekday() != 4:
        return
    for chat in await db.all(
            """SELECT c.chat_id FROM chats c WHERE c.active = 1 AND EXISTS (
                   SELECT 1 FROM rooms r WHERE r.chat_id = c.chat_id AND r.phase = 'done' AND r.minutes > 0
                   AND r.ended_at >= ?)""", clock.epoch() - rooms.WEEK):
        await turn()
        await show_top(bot, chat["chat_id"], None, "📅 <b>حصاد الأسبوع</b>\n\n")


# ---------------------------------------------------------------- البوت دخل كروب أو طلع

HELLO = (f"👋 <b>هلا بيكم! آني بوت {BRAND}.</b>\n\n"
         "📚 اكتبوا «<b>سشن دراسي</b>» بأي وقت، وأفتحلكم سشن تدرسون بيه سوا بمؤقت واحد.\n"
         "🙋 أي واحد يدخل بضغطة، والدقايق تنحسبله نقاط.\n"
         "👮 أدمنية الكروب يتحكمون: «وقف السشن»، «كمل السشن»، «زيد السشن 10»، «انهي السشن».\n"
         "🧠 «<b>مسابقة</b>»: تختارون أي مادة، والأسئلة تنزل بالكروب، والأشطر يفوز.\n"
         "🏆 «توب السشنات»: ترتيب كروبكم وأكثر ناس درسوا.")


async def bot_moved(update: ChatMemberUpdated, bot: Bot) -> None:
    """تنادى من doors: البوت انضاف لكروب، أو طلع منه."""
    inside = {ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR, ChatMemberStatus.RESTRICTED}
    now, was = update.new_chat_member.status in inside, update.old_chat_member.status in inside
    if not now:
        room = await rooms.of_chat(update.chat.id)
        await chats.gone(update.chat.id)
        if room and await rooms.close(room["id"]):  # محد يگدر يتحكم بيه بعد: تنحسب النتيجة للي بيه
            await db.run("DELETE FROM room_cards WHERE room_id = ? AND chat_id = ?", room["id"], update.chat.id)
            in_background(room_board.announce(bot, "done", room["id"]))
        return
    await chats.remember(update.chat, update.from_user.id if update.from_user else None)
    if not was:
        in_background(greet(bot, update.chat.id))


async def greet(bot: Bot, chat_id: int) -> None:
    await asyncio.sleep(GREET_AFTER)
    if await db.value("SELECT 1 FROM room_cards WHERE chat_id = ?", chat_id):
        return
    me = await bot.me()
    text = HELLO
    if not me.can_read_all_group_messages:
        with contextlib.suppress(TelegramAPIError):
            if (await bot.get_chat_member(chat_id, bot.id)).status != ChatMemberStatus.ADMINISTRATOR:
                text += "\n\n<i>إذا كتبتوا وما جاوبت: سوّوني أدمن، أو اكتبوا /session.</i>"
    with contextlib.suppress(TelegramAPIError):
        await bot.send_message(chat_id, text, reply_markup=kb(
            btn("🚀 افتحوا أول سشن", "rc_new"), [btn("🧠 مسابقة", "rq_new"), btn("🏆 توب الكروب", "rc_top")],
            link("⚙️ الإعدادات", private(me, f"k_{chat_id}"))))


# ---------------------------------------------------------------- المشاركة بأي كروب (inline)

@inline.inline_query()
async def found(query: InlineQuery, bot: Bot) -> None:
    """يكتب @البوت بأي محادثة: تطلعله بطاقة سشنه جاهزة للإرسال، ودعوة البوت."""
    user_id, asked = query.from_user.id, query.query.strip()
    wanted = [await rooms.get(asked)] if asked else [await rooms.of_user(user_id), *await rooms.hosted(user_id)]
    results, seen = [], set()
    if (match := re.fullmatch(r"cd_(\d{1,9})", asked)) and await people.role_of(user_id) in (people.FOUNDER, people.OWNER):
        wanted, row = [], await countdowns.get(int(match[1]))
        if row and not row["done"] and (picture := await countdowns.photo(bot, row)):
            results.append(InlineQueryResultCachedPhoto(
                id=f"cd:{row['id']}", photo_file_id=picture, title=f"⏳ {row['title']}",
                description="اضغط حتى ينزل العد هنا ويتجدد وحده", caption=countdowns.text_of(row),
                reply_markup=await countdowns.button(bot)))
    for room in wanted:
        if not room or room["id"] in seen or room["phase"] in rooms.OVER or room["kind"] == "library":
            continue
        seen.add(room["id"])
        text, markup = await room_board.card(bot, room, await rooms.crowd(room))
        results.append(InlineQueryResultArticle(
            id=f"room:{room['code']}", title=f"📤 {name_of(room)}",
            description=f"اضغط حتى تنزل البطاقة: {plan_text(room['study'], room['rest'], room['rounds'])}",
            input_message_content=InputTextMessageContent(message_text=text), reply_markup=markup))
    user = await people.get(user_id)
    url = await invites.link(bot, user_id) if user and user["is_registered"] else f"https://t.me/{(await bot.me()).username}"
    results.append(InlineQueryResultArticle(
        id="invite", title=f"🎁 دعوة لـ{BRAND}", description="محاضرات وامتحانات وسشنات دراسة للسادس",
        input_message_content=InputTextMessageContent(
            message_text=f"📚 <b>{BRAND}</b>\n\nمحاضرات وامتحانات السادس، سشنات دراسة جماعية، وتحدي كل يوم. وكلها ببلاش."),
        reply_markup=kb(link("🚀 افتح البوت", url))))
    await query.answer(results, cache_time=1, is_personal=True,
                       button=InlineQueryResultsButton(text="➕ افتح سشن جديد", start_parameter="m_rooms"))


@inline.chosen_inline_result()
async def sent_card(chosen: ChosenInlineResult) -> None:
    """البطاقة نزلت بكروب: من هسه تبقى حية وتتعدل وحدها."""
    kind, _, code = chosen.result_id.partition(":")
    if kind == "room" and chosen.inline_message_id and (room := await rooms.get(code)):
        await room_board.keep_inline(room["id"], chosen.inline_message_id)
    elif kind == "cd" and chosen.inline_message_id and await countdowns.get(int(code)):
        await countdowns.keep_inline(int(code), chosen.inline_message_id)
