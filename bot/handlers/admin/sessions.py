"""السشنات والكروبات عند المالك: شنو شغّال، الجاهزية، جائزة الإكمال، الكروبات، والبلاغات."""

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery

from bot import chats, clock, rooms
from bot.database import db
from bot.room_board import name_of
from bot.store import store
from bot.ui import RED, back, btn, clip, count, esc, kb, notify, show, toast

router = Router()

PRIZES = (0, 1, 2, 3, 5, 8)
PAGE = 8
BY_HAND = {
    "can_join_groups": ("/setjoingroups", "اختار البوت ← Enable"),
    "can_read_all_group_messages": ("/setprivacy", "اختار البوت ← Disable، وبعدها طلّع البوت من الكروبات القديمة ورجّعه"),
    "supports_inline_queries": ("/setinline", "اختار البوت ← اكتب أي كلمة"),
}


@router.callback_query(F.data == "rx_menu")
async def menu(call: CallbackQuery, bot: Bot) -> None:
    await screen(call, await chats.ready(bot))


@router.callback_query(F.data == "rx_fix")
async def fix(call: CallbackQuery, bot: Bot) -> None:
    state = await chats.prepare(bot)
    await toast(call, "✅ كلشي جاهز" if all(state.values()) else "⚠️ تليگرام ما قبل. سوّيها من BotFather مثل المكتوب",
                alert=True)
    await screen(call, state)


async def screen(call: CallbackQuery, state: dict[str, bool]) -> None:
    now = await db.one(
        f"""SELECT COUNT(DISTINCT r.id) AS n, COUNT(p.user_id) AS people FROM rooms r
            LEFT JOIN room_people p ON p.room_id = r.id AND p.state IN ('in', 'idle') WHERE r.phase IN {rooms.LIVE}""")
    week = await db.one("SELECT COUNT(*) AS n, SUM(minutes) AS minutes FROM rooms WHERE phase = 'done' AND ended_at >= ?",
                        clock.epoch() - rooms.WEEK)
    contests = await db.one(
        """SELECT COUNT(DISTINCT c.id) AS n, COUNT(DISTINCT s.user_id) AS people FROM contests c
           JOIN contest_scores s ON s.contest_id = c.id WHERE c.ended_at >= ?""", clock.epoch() - rooms.WEEK)
    groups = await db.value("SELECT COUNT(*) FROM chats WHERE active = 1")
    muted = await db.value("SELECT COUNT(*) FROM users WHERE room_mute = 1")
    prize, talk = store.get("room_points", rooms.BONUS_POINTS), store.get("room_talk", True)
    lines = ["📚 <b>السشنات والكروبات</b>", "",
             f"🟢 شغّالة هسه: {count(now['n'], 'session') if now['n'] else 'ماكو'}"
             + (f"، بيها {count(now['people'], 'student')}" if now["people"] else ""),
             f"📅 آخر 7 أيام: {count(week['n'], 'session') if week['n'] else 'ماكو'}"
             + (f" · {week['minutes']:,} دقيقة دراسة" if week["minutes"] else ""),
             f"🧠 مسابقات آخر 7 أيام: {contests['n']}، لعبوا بيها {count(contests['people'], 'student')}"
             if contests["n"] else None,
             f"💬 كروبات بيها البوت: {groups}", "", "<b>الجاهزية</b>",
             *[f"{'✅' if state[name] else '❌'} {label}" for name, label in chats.DOORS.items()]]
    left = [name for name, on in state.items() if not on]
    if left:
        lines += ["", "افتح @BotFather واكتب:"]
        lines += [f"• <code>{word}</code> ← {steps}" for word, steps in map(BY_HAND.get, left)]
    lines += ["", f"🏁 جائزة الإكمال: {count(prize, 'point') + f' عن كل {rooms.BONUS_EVERY} دقيقة' if prize else 'مطفية'}",
              f"📣 رسايل صاحب السشن للي بيه: {'شغّالة' if talk else 'مطفية'}"]
    await show(call, "\n".join(line for line in lines if line is not None), kb(
        btn("🔧 شغّل الناقص", "rx_fix") if left else None,
        [btn("🏁 جائزة الإكمال", "rx_prize"), btn("📣 طفّي الرسايل" if talk else "📣 شغّل الرسايل", "rx_talk")],
        btn(f"💬 الكروبات ({groups})", "rx_chats_0"),
        [btn("🏆 توب السشنات", "rooms_top"), btn(f"🔇 الممنوعين ({muted})", "rx_muted") if muted else None],
        back("owner_panel")))


@router.callback_query(F.data.regexp(r"^rx_prize(_\d+)?$"))
async def prize(call: CallbackQuery, bot: Bot) -> None:
    chosen = call.data.removeprefix("rx_prize").strip("_")
    if chosen and int(chosen) in PRIZES:
        store.set(room_points=int(chosen))
        await toast(call, "✅ انحفظت")
        await screen(call, await chats.ready(bot))
        return
    now = store.get("room_points", rooms.BONUS_POINTS)
    cells = [btn(("• " if n == now else "") + (count(n, "point") if n else "بدون"), f"rx_prize_{n}") for n in PRIZES]
    await show(call, f"🏁 <b>جائزة إكمال السشن</b>\n\nكم نقطة عن كل {rooms.BONUS_EVERY} دقيقة دراسة، للي يبقى للأخير؟\n"
                     f"<i>أعلى شي {rooms.BONUS_TOP} نقطة بالسشن وفوگها نقاط التير، و{rooms.BONUS_A_DAY} باليوم للطالب.</i>",
               kb(cells[:3], cells[3:], back("rx_menu")))


@router.callback_query(F.data == "rx_talk")
async def talk(call: CallbackQuery, bot: Bot) -> None:
    store.set(room_talk=not store.get("room_talk", True))
    await toast(call, "📣 رسايل السشن شغّالة" if store.get("room_talk", True) else "📣 انطفت رسايل السشن")
    await screen(call, await chats.ready(bot))


# ---------------------------------------------------------------- الكروبات

@router.callback_query(F.data.regexp(r"^rx_chats_\d+$"))
async def groups(call: CallbackQuery) -> None:
    page = int(call.data.rsplit("_", 1)[1])
    rows = await db.all(
        """SELECT c.*, COALESCE((SELECT SUM(minutes) FROM rooms r WHERE r.chat_id = c.chat_id AND r.phase = 'done'
                                 AND r.ended_at >= ?), 0) AS week
           FROM chats c WHERE active = 1 ORDER BY week DESC, added_at DESC LIMIT ? OFFSET ?""",
        clock.epoch() - rooms.WEEK, PAGE + 1, page * PAGE)
    text = "💬 <b>الكروبات اللي بيها البوت</b>\n\n" + (
        "الأقوى هالأسبوع أول. اضغط على الكروب حتى تشوفه." if rows else "بعد محد ضاف البوت لكروب.")
    await show(call, text, kb(
        *[btn(f"{clip(row['title'], 34)} · {row['week']:,} د", f"rx_chat_{row['chat_id']}") for row in rows[:PAGE]],
        [btn("➡️ قبلها", f"rx_chats_{page - 1}") if page else None,
         btn("بعدها ⬅️", f"rx_chats_{page + 1}") if len(rows) > PAGE else None], back("rx_menu")))


@router.callback_query(F.data.regexp(r"^rx_(chat|hide|leave)_-?\d+$"))
async def group(call: CallbackQuery, bot: Bot) -> None:
    _, what, raw = call.data.split("_")
    chat_id = int(raw)
    if what == "hide":
        await db.run("UPDATE chats SET hidden = 1 - hidden WHERE chat_id = ?", chat_id)
    elif what == "leave":
        await bot.leave_chat(chat_id)
        await chats.gone(chat_id)
        await toast(call, "👋 طلع البوت من الكروب")
    chat = await chats.get(chat_id)
    if not chat or not chat["active"]:
        await show(call, "👋 البوت مو بهالكروب.", kb(back("rx_chats_0")))
        return
    minutes, place = await rooms.chat_week(chat_id)
    total = await db.value("SELECT COUNT(*) FROM rooms WHERE chat_id = ? AND phase = 'done'", chat_id)
    running = await rooms.of_chat(chat_id)
    lines = [f"💬 <b>{esc(chat['title'])}</b>", "",
             f"📚 سشناته: {total}" + (" · 🟢 واحد شغّال هسه" if running else ""),
             f"💪 هالأسبوع: {minutes:,} دقيقة" + (f" · المركز {place}" if minutes else "")]
    await show(call, "\n".join(lines), kb(
        [btn("👁 بيّنه بالتوب" if chat["hidden"] else "🙈 اخفيه من التوب", f"rx_hide_{chat_id}"),
         btn("👋 طلّع البوت منه", f"rx_leave_{chat_id}", RED)], back("rx_chats_0")))


# ---------------------------------------------------------------- البلاغات

@router.callback_query(F.data.regexp(r"^rx_mute_\d+$"))
async def mute(call: CallbackQuery, bot: Bot) -> None:
    user_id = int(call.data.rsplit("_", 1)[1])
    await db.run("UPDATE users SET room_mute = 1 WHERE user_id = ?", user_id)
    await show(call, "🔇 انمنع من رسايل السشنات. ترجعه من: 👑 لوحة المالك ← 📚 السشنات ← 🔇 الممنوعين",
               kb(btn("📚 السشنات", "rx_menu")))
    await notify(bot, user_id, "🔇 الإدارة طفت رسايلك للسشنات بسبب بلاغ. باقي البوت شغّال عندك مثل ما هو.")


@router.callback_query(F.data == "rx_ok")
async def fine(call: CallbackQuery) -> None:
    await show(call, "👌 تمام، ما سوّينا شي.", kb(btn("📚 السشنات", "rx_menu")))


@router.callback_query(F.data.regexp(r"^rx_(muted|free_\d+)$"))
async def muted(call: CallbackQuery) -> None:
    if call.data.startswith("rx_free"):
        await db.run("UPDATE users SET room_mute = 0 WHERE user_id = ?", int(call.data.rsplit("_", 1)[1]))
        await toast(call, "🔊 رجعت رسايله")
    rows = await db.all("SELECT user_id, full_name, first_name FROM users WHERE room_mute = 1 LIMIT 40")
    await show(call, "🔇 <b>ممنوعين من رسايل السشنات</b>\n\n" + ("اضغط على الاسم حتى ترجعه." if rows else "ماكو أحد."), kb(
        *[btn(f"🔊 {row['full_name'] or row['first_name']}", f"rx_free_{row['user_id']}") for row in rows], back("rx_menu")))


# ---------------------------------------------------------------- إخفاء من التوب

@router.callback_query(F.data.regexp(r"^rx_room_\d+$"))
async def hide_room(call: CallbackQuery) -> None:
    room = await rooms.by_id(int(call.data.rsplit("_", 1)[1]))
    if room:
        await rooms.edit(room["id"], "hidden", int(not room["hidden"]))
        await toast(call, "👁 رجع للتوب" if room["hidden"] else "🙈 انخفى من التوب")
        await show(call, f"{'👁 يبين' if room['hidden'] else '🙈 انخفى'}: <b>{esc(name_of(room))}</b>",
                   kb(btn("🏆 توب السشنات", "rooms_top"), back("rx_menu")))
