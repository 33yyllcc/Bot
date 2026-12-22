"""شكل السشن الجماعي ورسايله: بطاقة الكروب الحية، شاشة كل طالب بالخاص، وخبر كل مرحلة.

- الكروب اللي بيه البوت: بطاقة وحدة بس. بكل مرحلة تنزل من جديد حتى ترن (والقديمة تنمسح)، وبين المراحل تتعدل كل دقيقة.
- البطاقة المشاركة (inline) تتعدل بمكانها، حتى لو البوت مو بالكروب.
- الخاص: كل واحد داخل توصله شاشة السشن بكل مرحلة، والقديمة تنمسح، فما تتراكم الرسايل.
"""

import contextlib
import logging
import time

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramRetryAfter

from bot import chats, clock, people, points, rooms
from bot.broadcaster import in_background, send_paced, turn
from bot.database import db
from bot.store import store
from bot.ui import HOME, RED, bar, btn, count, duration, esc, hour_tag, kb, link, live_tag, with_effect

log = logging.getLogger(__name__)

MEDALS = ("🥇", "🥈", "🥉")
SHOWN = 8  # أسماء بالبطاقة
EDIT_EVERY = 55  # ثانية: تعديل الوقت الباقي
EDIT_SOON = 8  # بعد دخول أو تشجيع
LIVE_CARDS = 25  # أكثر من هالعدد: القديمة تتعدل بتغيير المرحلة بس
TIDY_UP_TO = 100  # سشن أكبر من هذا ما نمسح شاشاته القديمة (كل مسحة طلب من تليگرام)
_shown: dict[int, tuple[str, float]] = {}  # البطاقة ← (آخر نص، وقته)
_dirty: set[int] = set()
_later: dict[int, tuple[str, float]] = {}  # تغيير وقت: خبر واحد بعد ما المشرف يخلص ضغط
_editing: set[int] = set()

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
    for kept in (_shown, _dirty, _later, _editing):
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


def phase_lines(room, private: bool = False) -> list[str]:
    """شنو دا يصير هسه. بالخاص الوقت الباقي يحسبه تليگرام وحده، لأن الرسالة ما تتعدل كل دقيقة."""
    left = rooms.left_of(room)
    minutes, phase = count(-(-left // 60), "minute"), room["phase"]
    turn_of = f"الجولة {room['round']} من {room['rounds']}" if room["rounds"] > 1 else ""
    plan = f"📖 {plan_text(room['study'], room['rest'], room['rounds'])}"
    if phase == "wait":
        if not room["ends_at"]:
            return ["⏳ <b>يبدي أول ما يدخل واحد</b>" if room["kind"] == "group" else "⏳ <b>ينتظر البداية</b>", plan]
        when = f"⏰ <b>يبدي الساعة {hour_tag(room['ends_at'])}</b>" if left > 15 * 60 else f"⏳ <b>يبدي بعد {minutes}</b>"
        return [when, plan]
    if phase == "paused":
        return ["⏸ <b>واگف شوية</b>" + (f" · {turn_of}" if turn_of else ""), f"⏳ باقي من المرحلة {minutes}"]
    ends = f"⏳ يخلص {live_tag(room['ends_at'])}" if private else f"⏳ باقي {minutes} ({hour_tag(room['ends_at'])})"
    done = bar(room["span"] - left, room["span"], 14)
    if phase == "study":
        return ["📖 <b>دراسة</b>" + (f" · {turn_of}" if turn_of else ""), done, ends]
    after = "وبعدها نكمل نفس الجولة" if room["after_s"] else f"وبعدها الجولة {room['round'] + 1} من {room['rounds']}"
    return ["☕ <b>استراحة</b>", done, ends, f"<i>{after}</i>"]


def power_line(room, total: int) -> str | None:
    if room["kind"] == "library":
        return None
    tier, coming = rooms.tier_of(total)
    line = f"💪 {tier.icon} <b>تير {tier.letter}</b> · {total:,} دقيقة" if tier else f"💪 القوة: {total:,} دقيقة"
    return line + (f"\n     باقي {coming.need - total:,} لتير {coming.letter} {coming.icon}" if coming else " 🔥")


def prize_line(room, total: int) -> str | None:
    base = rooms.plan_bonus(room)
    if room["kind"] == "library" or not base:
        return None
    tier = rooms.tier_of(total)[0]
    more = f" + {tier.bonus} لتير {tier.letter}" if tier else "، وتزيد كل ما يصعد التير"
    return f"🏁 اللي يكمل للأخير: <b>{count(base, 'point')}</b>{more}"


def people_lines(rows: list[dict], limit: int = SHOWN, me: int | None = None) -> list[str]:
    lines = []
    for place, row in enumerate(rows):
        if place >= limit and row["user_id"] != me:
            continue
        marks = "".join(mark for mark, on in (
            ("👮", row["admin"]), ("🔥", row["cheers"]), ("🎯", row["goal_done"]), ("😴", row["state"] == "idle")) if on)
        medal = MEDALS[place] if place < 3 and row["minutes"] else f"{place + 1}."
        away = "" if row["here"] else " <i>(طلع)</i>"
        lines.append(f"{medal} {esc(row['name'])}{' ' + marks if marks else ''} · {row['minutes']} د{away}"
                     + (" ← إنت" if row["user_id"] == me else ""))
    hidden = len(rows) - len(lines)
    return lines + ([f"<i>وياهم {count(hidden, 'student')}</i>"] if hidden > 0 else [])


def result_lines(room, rows: list[dict], me: int | None = None, limit: int = 5) -> list[str]:
    if room["phase"] == "cancelled":
        return [f"🚫 <b>انلغى {esc(name_of(room))}</b>", "دقايق اللي درس محفوظة إله."] if room["began_at"] else [
            f"🚫 <b>انسد {esc(name_of(room))}</b>", "ما بدا. نفتح غيره بأي وقت."]
    lines = [f"🏁 <b>خلص {esc(name_of(room))}!</b>", "",
             f"⏱ {duration(room['studied_s'] // 60)} دراسة · 👥 {count(room['people'], 'student')}"]
    if (power := power_line(room, room["minutes"])) and room["minutes"]:
        lines.append(power)
    if rows and room["minutes"]:
        lines += ["", "🏅 <b>الأكثر تفاعل</b>", *people_lines([dict(row) | {"here": True} for row in rows], limit, me)]
    finished = [row for row in rows if row["finished"]]
    if finished and me is None:
        prize = max(row["bonus"] for row in finished)
        lines += ["", f"🎁 {count(len(finished), 'student')} {'كمل' if len(finished) == 1 else 'كملوا'} للأخير"
                  + (f" وربحوا لحد {count(prize, 'point')}" if prize else "")]
    return lines


# ---------------------------------------------------------------- البطاقة

async def card(bot: Bot, room, rows: list[dict]) -> tuple[str, object]:
    """بطاقة الكروب: (الكلام، الأزرار)."""
    code, me = room["code"], await bot.me()
    if room["phase"] in rooms.OVER:
        text = "\n".join(result_lines(room, rows))
        if room["kind"] == "group":
            return text, kb([btn("🔁 سشن ثاني", "rc_new"), btn("🏆 توب الكروب", "rc_top")])
        return text, kb(link("➕ افتح سشن إلك ولربعك", f"https://t.me/{me.username}?start=m_rooms"))
    here, total = [row for row in rows if row["here"]], rooms.strength(rows)
    cheers = f" · 🔥 {room['cheers']}" if room["cheers"] else ""
    lines = [*head_of(room), "", *phase_lines(room), "",
             f"👥 بالسشن هسه: <b>{len(here)}</b>{cheers}" if here else "👥 بعد محد دخل. تكون أول واحد؟"]
    if room["began_at"] and (power := power_line(room, total)):
        lines.append(power)
    if here:
        lines += ["", *people_lines(here)]
    if prize := prize_line(room, total):
        lines += ["", prize]
    boss = None
    if room["kind"] == "group":  # الأدمنية يتحكمون من البطاقة نفسها
        boss = [btn("▶️ نبدي هسه", f"rc_go_{code}") if room["phase"] == "wait"
                else btn("▶️ كمّل" if room["phase"] == "paused" else "⏸ وقفة", f"rc_hold_{code}"),
                btn("➕ 5 دقايق", f"rc_add_{code}") if room["phase"] != "wait" else None,
                btn("⚙️ التحكم", f"rc_ctl_{code}")]
    return "\n".join(lines), kb(
        btn("🙋 أدخل السشن", f"rc_in_{code}"),
        [btn("🔥 شجّعهم", f"rc_fire_{code}"),
         btn("✋ موجود" if room["phase"] == "rest" else "👤 وضعي", f"rc_me_{code}")] if room["began_at"] else None,
        btn("🧠 مسابقة سريعة", "rq_new") if boss and room["phase"] == "rest" else None,
        boss)


async def _send_card(bot: Bot, room, chat_id: int, thread_id: int | None, text: str, markup) -> int | None:
    try:
        await turn()
        sent = await bot.send_message(chat_id, text, reply_markup=markup, message_thread_id=thread_id)
    except TelegramForbiddenError:
        await chats.gone(chat_id)
        return None
    except TelegramAPIError as error:
        log.warning("بطاقة السشن %s ما نزلت بالكروب %s: %s", room["code"], chat_id, error)
        return None
    return sent.message_id


async def post(bot: Bot, room, chat_id: int, thread_id: int | None = None) -> bool:
    """بطاقة جديدة بالكروب، والقديمة تنمسح: دايماً وحدة بس وقريبة من آخر الرسايل."""
    text, markup = await card(bot, room, await rooms.crowd(room))
    message_id = await _send_card(bot, room, chat_id, thread_id, text, markup)
    if not message_id:
        return False
    old = await db.all("SELECT * FROM room_cards WHERE room_id = ? AND chat_id = ?", room["id"], chat_id)
    await db.run("DELETE FROM room_cards WHERE room_id = ? AND chat_id = ?", room["id"], chat_id)
    fresh = await db.run("INSERT INTO room_cards (room_id, chat_id, message_id) VALUES (?, ?, ?)",
                         room["id"], chat_id, message_id)
    _shown[fresh.id] = (text, time.monotonic())
    for row in old:
        _shown.pop(row["id"], None)
        with contextlib.suppress(TelegramAPIError):
            await bot.delete_message(chat_id, row["message_id"])
    return True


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
    lines += [*head_of(room), "", *phase_lines(room, private=True), ""]
    lines.append(f"👥 بالسشن هسه: <b>{len(here)}</b>" + (f" · 🔥 {room['cheers']}" if room["cheers"] else ""))
    if room["began_at"] and (power := power_line(room, total)):
        lines.append(power)
    if here:
        lines += ["", *people_lines(here, 5, user_id)]
    if inside:
        lines += ["", f"⏱ دقايقك: <b>{mine['minutes']}</b>" + ("  😴 <i>عدّادك واگف، اضغط «موجود»</i>"
                                                             if mine["state"] == "idle" else "")]
        if mine["goal"]:
            lines.append(f"🎯 هدفك: {esc(mine['goal'])}{' ✅' if mine['goal_done'] else ''}")
    if prize := prize_line(room, total):
        lines.append(prize)
    boss = await is_boss(bot, room, user_id)
    if not inside:
        return "\n".join(lines), kb(btn("🙋 أدخل السشن", f"rp_in_{code}"),
                                    btn("🎛 التحكم بالسشن", f"rm_ctl_{code}") if boss else None, HOME)
    here_button = btn("✋ موجود، أكمل وياكم", f"rp_here_{code}")
    return "\n".join(lines), kb(
        here_button if room["phase"] == "rest" or mine["state"] == "idle" else btn("🔄 شگد باقي؟", f"rp_see_{code}"),
        [btn("🔥 شجّعهم", f"rp_fire_{code}"), btn("🎯 هدفي", f"rp_goal_{code}")],
        btn("📤 جيب ربعك للسشن", f"rp_share_{code}"),
        [btn("👥 الموجودين", f"rp_who_{code}"), btn("🎛 التحكم", f"rm_ctl_{code}") if boss else HOME],
        btn("🚪 أطلع من السشن", f"rp_out_{code}", RED))


async def result(room, rows: list[dict], mine: dict | None) -> tuple[str, object]:
    """النتيجة للطالب: شنو سوّى هو، وشلون چان السشن."""
    me, code = mine["user_id"] if mine else None, room["code"]
    if not mine or room["phase"] == "cancelled":
        return "\n".join(result_lines(room, rows, me)), kb(btn("👥 السشنات", "rooms_menu"), HOME)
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
    user = await people.get(me)
    again = room["kind"] in ("bot", "team") and room["host_id"] == me
    return "\n".join(lines), kb(
        btn("✅ كملت هدفي", f"rp_done_{code}") if asks else None,
        btn("🔁 سشن ثاني بنفس الخطة", f"rm_again_{code}") if again else None,
        btn("📝 كمّل تسجيلك واحفظ نقاطك", "start_journey") if user and not user["is_registered"] else None,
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
        giant = room["phase"] == "done" and rooms.tier_of(room["minutes"])[0] is rooms.TIERS[0]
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
            await post(bot, room, row["chat_id"], room["thread_id"] if row["chat_id"] == room["chat_id"] else None)
    if over:
        for row in await db.all("SELECT id FROM room_cards WHERE room_id = ?", room_id):
            _shown.pop(row["id"], None)
        await db.run("DELETE FROM room_cards WHERE room_id = ?", room_id)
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
    await flush(bot)


def bonus_text() -> str:
    each = store.get("room_points", rooms.BONUS_POINTS)
    return (f"🏁 اللي يكمل السشن للأخير ياخذ {count(each, 'point')} عن كل {rooms.BONUS_EVERY} دقيقة، "
            f"وفوگها نقاط التير (لحد {rooms.TIERS[0].bonus})." if each else "")

