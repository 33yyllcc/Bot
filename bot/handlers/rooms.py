"""السشن الجماعي بالخاص: فتحه، مشاركته، الدخول إله، والتحكم الكامل بيه.

أزرار rp_ للي داخل السشن (حتى اللي جاي من كروب وبعده ما سجل)، وأزرار rm_ للي يفتح ويتحكم.
"""

import re

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import clock, invites, people, points, room_board, rooms
from bot.broadcaster import in_background, send_paced
from bot.config import config
from bot.database import db
from bot.room_board import name_of, plan_text
from bot.store import store
from bot.ui import (
    CAPTION_LIMIT,
    HOME,
    OK,
    RED,
    ask,
    back,
    btn,
    choose_chat,
    clip,
    count,
    esc,
    hour_text,
    kb,
    link,
    nick,
    notify,
    number_in,
    react,
    rtl,
    show,
    time_in,
    toast,
)

router = Router()

PAGE = 10
SAY_EVERY = 30  # ثانية بين رسالة ورسالة لكل السشن
SAY_KINDS = {"text", "photo", "voice", "video", "document", "audio"}
FIELDS = {
    "title": ("✏️ شنو اسم السشن الجديد؟ (لحد 40 حرف)", "✏️ الاسم"),
    "topic": ("📘 شنو راح تدرسون؟ مثال: <i>كيمياء، الفصل الثاني</i>\nاكتب <b>لا</b> حتى ينشال الموضوع.", "📘 الموضوع"),
    "study": ("📖 كم دقيقة كل جولة دراسة؟ (من 5 إلى 180)\n<i>تمشي من الجولة الجاية.</i>", "📖 الدراسة"),
    "rest": ("☕ كم دقيقة الاستراحة؟ (من 0 إلى 60)\n<i>تمشي من الاستراحة الجاية.</i>", "☕ الاستراحة"),
    "rounds": ("🔁 كم جولة بالكل؟ (من 1 إلى 12)", "🔁 الجولات"),
}
RANGES = {"study": rooms.STUDY, "rest": rooms.REST, "rounds": rooms.ROUNDS}
JOIN_REPLIES = {
    "over": "😕 <b>هالسشن خلص.</b>\nافتح واحد جديد لربعك، أو ادخل المكتبة وادرس ويه غيرك.",
    "kicked": "🚫 مشرف السشن طلعك منه، فما تگدر ترجعله.",
    "locked": "🔒 <b>الدخول مقفول.</b>\nصاحب السشن سد الباب. خليه يفتحه وارجع اضغط.",
    "full": "👥 <b>السشن ممتلي!</b>",
}


class Room(StatesGroup):
    plan = State()
    goal = State()
    field = State()
    say = State()
    start_at = State()


# ---------------------------------------------------------------- القائمة

@router.callback_query(F.data == "rooms_menu")
async def menu(call: CallbackQuery, user) -> None:
    await menu_screen(call, call.bot, user["user_id"])


@router.message(Command("session"))
async def menu_command(message: Message, state: FSMContext, user) -> None:
    await state.clear()
    await menu_screen(message, message.bot, user["user_id"])


async def library_size() -> int:
    return await db.value(
        f"""SELECT COUNT(*) FROM room_people p JOIN rooms r ON r.id = p.room_id
            WHERE r.kind = 'library' AND r.phase IN {rooms.LIVE} AND p.state IN ('in', 'idle')""")


async def menu_screen(event, bot: Bot, user_id: int) -> None:
    await points.visit(user_id, "rooms")
    mine = await rooms.of_user(user_id)
    hosted = [room for room in await rooms.hosted(user_id) if not mine or room["id"] != mine["id"]]
    studying = await library_size()
    me = await bot.me()
    lines = ["👥 <b>السشن الجماعي</b>", "",
             "تدرسون سوا بمؤقت واحد: افتح سشن، شاركه بكروبكم، واللي يضغط «أدخل السشن» يصير وياكم مباشرة.", "",
             room_board.bonus_text(),
             "💬 ضيف البوت لكروبكم: «<b>سشن دراسي</b>» تفتح سشن للكروب، و«<b>مسابقة كيمياء</b>» تنزل أسئلة تتنافسون بيها."]
    await show(event, "\n".join(line for line in lines if line is not None), kb(
        btn(f"▶️ ارجع: {name_of(mine)}", f"rp_see_{mine['code']}") if mine else None,
        *[btn(f"🎛 {name_of(room)}", f"rm_ctl_{room['code']}") for room in hosted],
        btn("➕ افتح سشن جديد", "rm_new"),
        [btn("📖 المكتبة" + (f" ({studying})" if studying else ""), "rooms_lib"), btn("🏆 توب السشنات", "rooms_top")],
        link("💬 ضيف البوت لكروبك", f"https://t.me/{me.username}?startgroup=hi"),
        [btn("🤝 مجموعة ربعي", "group_menu"), btn("⏱ سشن لوحدي", "timer_menu")], HOME))


@router.callback_query(F.data == "rm_new")
async def choose_plan(call: CallbackQuery) -> None:
    cells = [btn(f"{icon} {work}/{rest} × {rounds}", f"rm_go_{work}_{rest}_{rounds}")
             for icon, (work, rest, rounds) in zip("🍅📚🔥🧘", rooms.PLANS, strict=True)]
    await show(call, "➕ <b>سشن جديد</b>\n\nاختار الخطة: دقايق الدراسة / الاستراحة × عدد الجولات.\n"
                     "<i>كلشي يتغير بعدين، حتى والسشن شغّال.</i>",
               kb(cells[:2], cells[2:], btn("✏️ على كيفي", "rm_own"), back("rooms_menu")))


@router.callback_query(F.data == "rm_own")
async def ask_plan(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Room.plan, "✏️ اكتبها هيج: الدراسة، الاستراحة، عدد الجولات.\nمثال: <code>40 10 3</code>", "rm_new")


def plan_in(text: str) -> tuple[int, int, int] | None:
    """خطة من كلام: «50 10 4» أو «50/10» أو «50». الناقص: استراحة خُمس الدراسة، وجولة وحدة."""
    numbers = [number_in(part, 0, 999) for part in re.findall(r"[0-9٠-٩]+", text)]
    if not 1 <= len(numbers) <= 3 or None in numbers:
        return None
    work = numbers[0]
    rest = numbers[1] if len(numbers) > 1 else max(5, work // 5)
    rounds = numbers[2] if len(numbers) > 2 else 1
    fits = all(low <= value <= high for value, (low, high) in zip(
        (work, rest, rounds), (rooms.STUDY, rooms.REST, rooms.ROUNDS), strict=True))
    return (work, rest, rounds) if fits else None


@router.message(Room.plan, F.text)
async def got_plan(message: Message, state: FSMContext, user) -> None:
    plan = plan_in(message.text)
    if not plan:
        await message.answer("⚠️ اكتب 3 أرقام: دراسة (5 – 180)، استراحة (0 – 60)، جولات (1 – 12). مثال: <code>40 10 3</code>")
        return
    await state.clear()
    await open_room(message, message.bot, user, plan)


@router.callback_query(F.data.regexp(r"^rm_go_\d+_\d+_\d+$"))
async def preset(call: CallbackQuery, user) -> None:
    plan = tuple(int(part) for part in call.data.split("_")[2:])
    if plan in rooms.PLANS:
        await open_room(call, call.bot, user, plan)


async def open_room(event, bot: Bot, user, plan: tuple[int, int, int]) -> None:
    user_id = user["user_id"]
    if len(await rooms.hosted(user_id)) >= 3:
        await show(event, "⚠️ عندك 3 سشنات مفتوحة. سد وحدة منهن أول.", kb(back("rooms_menu", "👥 السشنات")))
        return
    name = clip(event.from_user.first_name or "طالب", 20)
    room = await rooms.create(user_id, f"سشن {name}", plan)
    await rooms.join(room["id"], user_id, name)
    await share_screen(event, bot, await rooms.by_id(room["id"]), user_id, fresh=True)


# ---------------------------------------------------------------- المشاركة

async def share_rows(bot: Bot, room) -> list:
    me = await bot.me()
    url = f"https://t.me/{me.username}?start=s_{room['code']}"
    send = link("🔗 دز الرابط", invites.share(url, f"تعال ندرس سوا 📚 {name_of(room)} ({plan_text(*plan_of(room))})"))
    add = link("💬 ضيف البوت للكروب", f"https://t.me/{me.username}?startgroup=s_{room['code']}")
    if me.supports_inline_queries:
        return [choose_chat("📤 شاركه بكروب", room["code"]), [send, add]]
    return [add, send]


def plan_of(room) -> tuple[int, int, int]:
    return room["study"], room["rest"], room["rounds"]


async def share_screen(event, bot: Bot, room, user_id: int, fresh: bool = False) -> None:
    code, boss = room["code"], await room_board.is_boss(bot, room, user_id)
    waiting = room["phase"] == "wait"
    lines = [f"✅ <b>جاهز: {esc(name_of(room))}</b>" if fresh else f"📤 <b>شارك {esc(name_of(room))}</b>",
             f"📖 {plan_text(*plan_of(room))}", "",
             "دز بطاقته لكروبكم: بيها زر، واللي يضغطه يدخل السشن مباشرة."]
    if prize := rooms.plan_bonus(room):
        lines.append(f"🏁 اللي يكمل للأخير ياخذ {count(prize, 'point')}، وكل ما تصيرون أكثر يصعد التير وتزيد.")
    if waiting and boss:
        lines += ["", "ولما يتجمعون اضغط «ابدي السشن»."]
    await show(event, "\n".join(lines), kb(
        *await share_rows(bot, room), btn("▶️ ابدي السشن", f"rm_do_{code}_go") if waiting and boss else None,
        [btn("🎛 التحكم والتعديل", f"rm_ctl_{code}") if boss else None, btn("⬅️ السشن", f"rp_see_{code}")]))


@router.callback_query(F.data.regexp(r"^rp_share_\w+$"))
async def share(call: CallbackQuery) -> None:
    if room := await opened(call):
        await share_screen(call, call.bot, room, call.from_user.id)


# ---------------------------------------------------------------- الدخول والطلوع

async def opened(call: CallbackQuery):
    """السشن اللي بالزر، إذا بعده شغّال."""
    room = await rooms.get(call.data.split("_")[2])
    if not room or room["phase"] in rooms.OVER:
        await toast(call, "هالسشن خلص", alert=True)
        if room:
            await see(call, call.bot, room, call.from_user.id)
        return None
    return room


async def see(event, bot: Bot, room, user_id: int, head: str | None = None) -> None:
    """شاشة السشن بمكان الزر، وتنحفظ حتى تنمسح لما تجي اللي بعدها."""
    text, markup = await room_board.screen(bot, room, user_id, head)
    message_id = await show(event, text, markup)
    await db.run("UPDATE room_people SET screen = ? WHERE room_id = ? AND user_id = ?", message_id, room["id"], user_id)


async def enter(event, bot: Bot, room, user, name: str) -> None:
    """دخول من زر بالخاص أو من رابط."""
    user_id = user["user_id"]
    result = await rooms.join(room["id"], user_id, name) if room else "over"
    if result not in ("in", "inside"):
        await show(event, JOIN_REPLIES[result], kb(
            btn("➕ افتح سشن جديد", "rm_new"), [btn("📖 المكتبة", "rooms_lib"), HOME]))
        return
    if user["is_registered"]:
        await people.check_in(user)
    room = await rooms.by_id(room["id"])
    await see(event, bot, room, user_id, "🎉 <b>دخلت السشن!</b>" if result == "in" else None)
    if result == "in":
        await arrived(bot, room, user_id, name)


async def arrived(bot: Bot, room, user_id: int, name: str) -> None:
    """واحد دخل: البطاقات تتحدث، وصاحب السشن يوصله خبر أول الداخلين."""
    room_board.refresh(room["id"])
    host = room["host_id"]
    if room["kind"] != "bot" or host in (None, user_id) or room["phase"] != "wait":
        return
    others = await db.value(
        "SELECT COUNT(*) FROM room_people WHERE room_id = ? AND user_id != ? AND state = 'in'", room["id"], host)
    if others in (1, 2, 3, 5, 10, 20, 50, 100):
        await notify(bot, host, f"🙋 <b>{nick(name)}</b> دخل «{esc(name_of(room))}». صاروا {count(others, 'student')} وياك.",
                     kb(btn("▶️ ابدي السشن", f"rm_do_{room['code']}_go"), btn("📤 جيب بعد", f"rp_share_{room['code']}")))


async def open_link(bot: Bot, user_id: int, code: str, event: Message | CallbackQuery) -> None:
    """رابط s_CODE: يدخل السشن مباشرة."""
    room, user = await rooms.get(code), await people.get(user_id)
    await enter(event, bot, room, user, clip(user["first_name"] or "طالب", 20))


@router.callback_query(F.data.regexp(r"^rp_in_\w+$"))
async def join(call: CallbackQuery, user) -> None:
    await enter(call, call.bot, await rooms.get(call.data[6:]), user, clip(call.from_user.first_name, 20))


@router.callback_query(F.data == "rooms_lib")
async def library(call: CallbackQuery) -> None:
    room = await rooms.library()
    head = ("📖 <b>المكتبة، مفتوحة 24 ساعة</b>\n"
            "ادخل أي وقت وادرس ويه طلاب من كل العراق: 50 دقيقة دراسة و10 استراحة، بدون كلام ولا إزعاج.")
    await see(call, call.bot, room, call.from_user.id, head)


@router.callback_query(F.data.regexp(r"^rp_see_\w+$"))
async def refresh(call: CallbackQuery) -> None:
    room = await rooms.get(call.data[7:])
    if not room:
        await toast(call, "هالسشن خلص", alert=True)
        return
    await rooms.seen(room["id"], call.from_user.id)
    if room["phase"] in ("study", "rest"):
        await toast(call, f"⏳ باقي {count(-(-rooms.left_of(room) // 60), 'minute')}")
    await see(call, call.bot, room, call.from_user.id)


@router.callback_query(F.data.regexp(r"^rp_here_\w+$"))
async def present(call: CallbackQuery) -> None:
    if not (room := await opened(call)):
        return
    fresh = await rooms.check(room["id"], call.from_user.id)
    await toast(call, "✋ وصلت! كمّل هيج" if fresh else "✋ مسجلك موجود")
    room_board.refresh(room["id"])
    await see(call, call.bot, await rooms.by_id(room["id"]), call.from_user.id)


@router.callback_query(F.data.regexp(r"^rp_fire_\w+$"))
async def cheer(call: CallbackQuery) -> None:
    if not (room := await opened(call)):
        return
    if await rooms.cheer(room["id"], call.from_user.id):
        await toast(call, "🔥 وصل تشجيعك للكل")
        room_board.refresh(room["id"])
        await see(call, call.bot, await rooms.by_id(room["id"]), call.from_user.id)
    else:
        await toast(call, "🔥 تشجيعك واصل. دقيقة وشجعهم بعد")


@router.callback_query(F.data.regexp(r"^rp_goal_\w+$"))
async def ask_goal(call: CallbackQuery, state: FSMContext) -> None:
    if room := await opened(call):
        await state.set_data({"room": room["code"]})
        await ask(call, state, Room.goal, "🎯 شنو تريد تخلص بهالسشن؟\nمثال: <i>أحل 20 سؤال كيمياء</i>",
                  f"rp_see_{room['code']}")


@router.message(Room.goal, F.text)
async def got_goal(message: Message, state: FSMContext, user) -> None:
    room = await rooms.get((await state.get_data())["room"])
    await state.clear()
    if not room:
        await show(message, JOIN_REPLIES["over"], kb(HOME))
        return
    await rooms.set_goal(room["id"], user["user_id"], clip(message.text, 80))
    await react(message, OK)
    await see(message, message.bot, room, user["user_id"], "🎯 <b>انحفظ هدفك.</b> بنهاية السشن أسألك عنه.")


@router.callback_query(F.data.regexp(r"^rp_done_\w+$"))
async def goal_done(call: CallbackQuery) -> None:
    room = await rooms.get(call.data[8:])
    if not room:
        return
    await db.run("UPDATE room_people SET goal_done = 1 WHERE room_id = ? AND user_id = ? AND goal IS NOT NULL",
                 room["id"], call.from_user.id)
    await toast(call, "🎯 بطل! هدفك مكتمل")
    text, markup = await room_board.screen(call.bot, room, call.from_user.id)
    await show(call, text, markup)


@router.callback_query(F.data.regexp(r"^rp_out_\w+$"))
async def ask_leave(call: CallbackQuery) -> None:
    if room := await opened(call):
        prize = rooms.plan_bonus(room)
        await show(call, f"🚪 <b>تطلع من {esc(name_of(room))}؟</b>\n\nدقايقك تنحسب إلك"
                         + (f"، بس جائزة الإكمال ({count(prize, 'point')}) للي يبقى للأخير." if prize else "."),
                   kb([btn("⬅️ لا، أبقى", f"rp_see_{room['code']}"), btn("إي، أطلع", f"rp_bye_{room['code']}", RED)]))


@router.callback_query(F.data.regexp(r"^rp_bye_\w+$"))
async def leave(call: CallbackQuery) -> None:
    room = await rooms.get(call.data[7:])
    if not room:
        return
    minutes, gained = await rooms.leave(room["id"], call.from_user.id)
    room_board.refresh(room["id"])
    await points.celebrate(call.bot, call.from_user.id)
    text = f"🚪 <b>طلعت من {esc(name_of(room))}</b>"
    if minutes:
        text += f"\n\n⏱ درست {count(minutes, 'minute')}." + (f"\n⭐ +{count(gained, 'point')}" if gained else "")
    live = room["phase"] not in rooms.OVER
    await show(call, text, kb(btn("↩️ أرجع للسشن", f"rp_in_{room['code']}") if live else None,
                              [btn("👥 السشنات", "rooms_menu"), HOME]))


@router.callback_query(F.data.regexp(r"^rp_who_\w+$"))
async def who(call: CallbackQuery) -> None:
    room = await opened(call)
    if not room:
        return
    rows = await rooms.crowd(room)
    here = [row for row in rows if row["here"]]
    boss = await room_board.is_boss(call.bot, room, call.from_user.id)
    lines = [f"👥 <b>{esc(name_of(room))}</b>", f"داخل هسه: {count(len(here), 'student')}" if here else "محد داخل هسه.", "",
             *(room_board.people_block(rows, 25, call.from_user.id) or ["بعد محد دخل."]), "",
             "<i>👮 مشرف · 🔥 يشجع · 🎯 كمل هدفه · 😴 ما بين منه شي</i>"]
    await show(call, rtl("\n".join(lines)), kb(
        btn("🎛 اختار واحد", f"rm_who_{room['code']}_0") if boss and here else None,
        back(f"rp_see_{room['code']}", "⬅️ السشن")))


# ---------------------------------------------------------------- التحكم

async def bossed(call: CallbackQuery, live: bool = True):
    """السشن اللي بالزر إذا اللي ضغط يتحكم بيه."""
    room = await rooms.get(call.data.split("_")[2])
    if not room or (live and room["phase"] in rooms.OVER):
        await toast(call, "هالسشن خلص", alert=True)
        return None
    if not await room_board.is_boss(call.bot, room, call.from_user.id):
        await toast(call, "🔒 هذا لأدمنية الكروب بس" if room["kind"] == "group" else "🔒 هذا لصاحب السشن ومشرفيه بس",
                    alert=True)
        return None
    return room


async def panel(event, bot: Bot, room, note: str | None = None) -> None:
    room = await rooms.by_id(room["id"])
    code, phase = room["code"], room["phase"]
    if phase in rooms.OVER:
        text, markup = await room_board.screen(bot, room, event.from_user.id)
        await show(event, text, markup)
        return
    inside = await db.value("SELECT COUNT(*) FROM room_people WHERE room_id = ? AND state IN ('in', 'idle')", room["id"])
    lines = [f"🎛 <b>التحكم: {esc(name_of(room))}</b>", "", *room_board.phase_lines(room, private=True), "",
             f"👥 داخل: {count(inside, 'student') if inside else 'محد بعد'}"
             + (" · 🔒 الدخول مقفول" if room["locked"] else "")]
    if note:
        lines += ["", note]
    helpers = (btn("⚙️ إعدادات الكروب", f"gc_set_{room['chat_id']}") if room["kind"] == "group"
               else btn("👮 المشرفين", f"rm_adm_{code}"))
    share, lock = btn("📤 شاركه", f"rp_share_{code}"), btn(
        "🔓 افتح الدخول" if room["locked"] else "🔒 اقفل الدخول", f"rm_do_{code}_lock")
    if phase == "wait":
        clocks = [btn("▶️ ابدي هسه", f"rm_do_{code}_go"), [btn("⏰ موعد البداية", f"rm_at_{code}"), share],
                  btn("✏️ عدّل السشن", f"rm_fix_{code}"),
                  [btn("📣 رسالة للكل", f"rm_say_{code}"), btn("👥 الموجودين", f"rm_who_{code}_0")], [helpers, lock]]
    else:
        clocks = [btn("▶️ كمّل", f"rm_do_{code}_hold") if phase == "paused" else btn("⏸ وقفة", f"rm_do_{code}_hold"),
                  [btn("➕ 5 دقايق", f"rm_do_{code}_p5"), btn("➖ 5 دقايق", f"rm_do_{code}_m5")],
                  btn("⏭ خلصت الاستراحة، نكمل", f"rm_do_{code}_skip") if phase == "rest"
                  else btn("☕ انطيهم استراحة", f"rm_rest_{code}"),
                  [btn("📣 رسالة للكل", f"rm_say_{code}"), btn("👥 الموجودين", f"rm_who_{code}_0")],
                  btn("✏️ عدّل السشن", f"rm_fix_{code}"), [helpers, share],
                  [btn("⏭ المرحلة الجاية", f"rm_do_{code}_skip") if phase == "study" else None, lock]]
    await show(event, rtl("\n".join(lines)), kb(
        *clocks,
        [btn("🏁 أنهيه", f"rm_end_{code}", RED) if room["began_at"] else None, btn("🗑 ألغيه", f"rm_kill_{code}", RED)],
        back(f"rp_see_{code}", "⬅️ السشن")))


@router.callback_query(F.data.regexp(r"^rm_ctl_\w+$"))
async def control(call: CallbackQuery) -> None:
    if room := await bossed(call):
        await panel(call, call.bot, room)


async def open_control(bot: Bot, user_id: int, code: str, event: Message | CallbackQuery) -> None:
    """رابط c_CODE: الأدمن ضغط «التحكم» من الكروب."""
    room = await rooms.get(code)
    if not room or room["phase"] in rooms.OVER:
        await show(event, "هالسشن خلص.", kb(btn("👥 السشنات", "rooms_menu"), HOME))
    elif not await room_board.is_boss(bot, room, user_id):
        await show(event, "🔒 هالسشن لأدمنية الكروب بس.", kb(HOME))
    else:
        await panel(event, bot, room)


async def act(bot: Bot, room, what: str) -> tuple[bool, str]:
    """أمر تحكم واحد، من الخاص أو من الكروب: يسويه ويخبر الكل. يرجع (صار؟، جواب قصير)."""
    room_id = room["id"]
    if what == "go":
        if not await rooms.begin(room_id):
            return False, "السشن بادي أصلاً"
        in_background(room_board.announce(bot, "begin", room_id))
        return True, "🚀 بدا السشن"
    if what == "hold":
        if room["phase"] == "paused":
            held = await rooms.resume(room_id)
            if held:
                in_background(room_board.announce(bot, "resumed", room_id))
            return bool(held), "▶️ كملنا"
        if not await rooms.pause(room_id):
            return False, "السشن بعده ما بدا"
        in_background(room_board.announce(bot, "paused", room_id))
        return True, "⏸ وگف السشن"
    if what == "skip":
        event = await rooms.advance(room_id, by_hand=True)
        if not event:
            return False, "السشن واگف. كمّله أول"
        in_background(room_board.announce(bot, event, room_id))
        return True, {"study": "📖 نرجع ندرس", "rest": "☕ استراحة", "done": "🏁 خلص السشن"}[event]
    if what[0] == "r" and what[1:].isdigit():
        if not await rooms.rest_now(room_id, int(what[1:])):
            return False, "هسه مو وقت دراسة"
        in_background(room_board.announce(bot, "rest", room_id))
        return True, f"☕ استراحة {count(int(what[1:]), 'minute')}"
    if what[0] in "pm" and what[1:].isdigit():
        minutes = int(what[1:]) * (1 if what[0] == "p" else -1)
        if not await rooms.add(room_id, minutes):
            return False, "ما يصير أكثر من هيج" if room["began_at"] else "السشن بعده ما بدا"
        room_board.tell_later(room_id)
        return True, f"{'➕ زاد' if minutes > 0 else '➖ نقص'} {count(abs(minutes), 'minute')}"
    if what == "lock":
        await rooms.edit(room_id, "locked", int(not room["locked"]))
        return True, "🔓 الدخول مفتوح" if room["locked"] else "🔒 انقفل الدخول"
    if what in ("end", "kill"):
        if not await rooms.close(room_id, "done" if what == "end" else "cancelled"):
            return False, "السشن خلصان"
        in_background(room_board.announce(bot, "done" if what == "end" else "cancelled", room_id))
        return True, "🏁 خلص السشن" if what == "end" else "🗑 انلغى السشن"
    return False, "ما عرفت هالأمر"


@router.callback_query(F.data.regexp(r"^rm_do_\w+_(go|hold|skip|lock|r\d{1,2}|[pm]\d{1,2})$"))
async def do(call: CallbackQuery) -> None:
    if not (room := await bossed(call)):
        return
    done, answer = await act(call.bot, room, call.data.rsplit("_", 1)[1])
    await toast(call, answer, alert=not done)
    await panel(call, call.bot, room)


@router.callback_query(F.data.regexp(r"^rm_rest_\w+$"))
async def choose_rest(call: CallbackQuery) -> None:
    if room := await bossed(call):
        code = room["code"]
        await show(call, "☕ <b>كم دقيقة استراحة؟</b>\n\nالمؤقت يوگف، وبعد الاستراحة يكمل الباقي من الجولة وحده.",
                   kb([btn(f"{minutes} دقايق" if minutes <= 10 else f"{minutes} دقيقة", f"rm_do_{code}_r{minutes}")
                       for minutes in (5, 10, 15)], back(f"rm_ctl_{code}")))


@router.callback_query(F.data.regexp(r"^rm_(end|kill)_\w+$"))
async def ask_close(call: CallbackQuery) -> None:
    if not (room := await bossed(call)):
        return
    code, end = room["code"], call.data.startswith("rm_end")
    text = ("🏁 <b>تنهي السشن هسه؟</b>\n\nتنحسب النتيجة والجوائز على اللي درستوه لحد هسه." if end else
            "🗑 <b>تلغي السشن؟</b>\n\nدقايق الكل تبقى محفوظة، بس بدون جائزة إكمال ولا تير.")
    await show(call, text, kb([btn("⬅️ لا", f"rm_ctl_{code}"),
                               btn("إي، أنهيه" if end else "إي، ألغيه", f"rm_stop_{code}_{'end' if end else 'kill'}", RED)]))


@router.callback_query(F.data.regexp(r"^rm_stop_\w+_(end|kill)$"))
async def stop(call: CallbackQuery) -> None:
    if room := await bossed(call):
        done, answer = await act(call.bot, room, call.data.rsplit("_", 1)[1])
        await toast(call, answer, alert=not done)
        await show(call, f"<b>{answer}</b>\n\nالنتيجة توصل للكل.", kb([btn("👥 السشنات", "rooms_menu"), HOME]))


# ---------------------------------------------------------------- التعديل والموعد

@router.callback_query(F.data.regexp(r"^rm_fix_\w+$"))
async def fix(call: CallbackQuery) -> None:
    if room := await bossed(call):
        await fix_screen(call, room)


async def fix_screen(event, room) -> None:
    room = await rooms.by_id(room["id"])
    code = room["code"]
    value = {"title": "", "topic": "", "study": f": {room['study']} د", "rest": f": {room['rest']} د",
             "rounds": f": {room['rounds']}"}
    cells = {field: btn(f"{label}{value[field]}", f"rm_set_{code}_{field}") for field, (_, label) in FIELDS.items()}
    lines = [f"✏️ <b>تعديل {esc(name_of(room))}</b>", ""]
    if room["topic"]:
        lines.append(f"📘 {esc(room['topic'])}")
    await show(event, "\n".join([*lines, f"📖 {plan_text(*plan_of(room))}"]), kb(
        [cells["title"] if room["kind"] == "bot" else None, cells["topic"]], [cells["study"], cells["rest"]],
        cells["rounds"], back(f"rm_ctl_{code}", "⬅️ التحكم")))


@router.callback_query(F.data.regexp(r"^rm_set_\w+_(title|topic|study|rest|rounds)$"))
async def ask_field(call: CallbackQuery, state: FSMContext) -> None:
    if room := await bossed(call):
        field = call.data.rsplit("_", 1)[1]
        await state.set_data({"room": room["code"], "field": field})
        await ask(call, state, Room.field, FIELDS[field][0], f"rm_fix_{room['code']}")


@router.message(Room.field, F.text)
async def got_field(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    field, value = data["field"], clip(message.text, 60)
    if field in RANGES:
        value = number_in(message.text, *RANGES[field])
        if value is None:
            await message.answer("⚠️ اكتب رقم من {} إلى {}.".format(*RANGES[field]))
            return
    elif field == "title":
        value = clip(value, 40)
    elif value in ("لا", "بدون", "-"):
        value = None
    await state.clear()
    room = await rooms.get(data["room"])
    if not room or not await room_board.is_boss(message.bot, room, message.from_user.id):
        await message.answer("هالسشن خلص.", reply_markup=kb(HOME))
        return
    await rooms.edit(room["id"], field, value)
    room_board.refresh(room["id"])
    await react(message, OK)
    await fix_screen(message, room)


@router.callback_query(F.data.regexp(r"^rm_at_\w+$"))
async def ask_start(call: CallbackQuery, state: FSMContext) -> None:
    if room := await bossed(call):
        await state.set_data({"room": room["code"]})
        await ask(call, state, Room.start_at,
                  "⏰ الساعة كم يبدي؟ مثال: <code>8:30</code>\n<i>أذكّر اللي داخلين قبلها بـ 5 دقايق، ويبدي وحده.</i>",
                  f"rm_ctl_{room['code']}")


@router.message(Room.start_at, F.text)
async def got_start(message: Message, state: FSMContext) -> None:
    moment = time_in(message.text)
    if not moment:
        await message.answer("⚠️ اكتب الوقت هيج: <code>8:30</code> أو <code>8 م</code>")
        return
    code = (await state.get_data())["room"]
    await state.clear()
    room = await rooms.get(code)
    if not room or room["phase"] != "wait" or not await room_board.is_boss(message.bot, room, message.from_user.id):
        await message.answer("هالسشن بدا أو خلص.", reply_markup=kb(HOME))
        return
    await rooms.edit(room["id"], "ends_at", moment)
    await db.run("UPDATE rooms SET reminded = 0 WHERE id = ?", room["id"])
    room_board.refresh(room["id"])
    await panel(message, message.bot, room, f"⏰ يبدي وحده الساعة <b>{hour_text(moment)}</b>. شاركه حتى يلحگون.")


# ---------------------------------------------------------------- الموجودين والمشرفين

@router.callback_query(F.data.regexp(r"^rm_(who|adm)_\w+?(_\d+)?$"))
async def members(call: CallbackQuery) -> None:
    room = await bossed(call)
    if not room:
        return
    parts = call.data.split("_")
    kind, page = parts[1], int(parts[3]) if len(parts) > 3 else 0
    here = [row for row in await rooms.crowd(room) if row["here"]]
    page = min(page, max(len(here) - 1, 0) // PAGE)
    shown, code = here[page * PAGE:(page + 1) * PAGE], room["code"]
    cells = [btn(f"{'👮' if row['admin'] else '👤'} {clip(row['name'], 20)}", f"rm_man_{code}_{row['user_id']}")
             for row in shown]
    text = (f"👮 <b>مشرفين {esc(name_of(room))}</b>\n\nالمشرف يتحكم بالسشن مثلك: يوگفه، يزيد الوقت، ويدز رسايل للكل.\n"
            "اضغط على الاسم حتى تخليه مشرف أو تشيله." if kind == "adm" else
            f"👥 <b>{esc(name_of(room))}</b>\n\nاضغط على الاسم حتى تشوفه أو تطلعه.")
    if not here:
        text += "\n\n<i>بعد محد داخل.</i>"
    await show(call, text, kb(
        *[cells[i:i + 2] for i in range(0, len(cells), 2)],
        [btn("➡️ قبلهم", f"rm_{kind}_{code}_{page - 1}") if page else None,
         btn("بعدهم ⬅️", f"rm_{kind}_{code}_{page + 1}") if (page + 1) * PAGE < len(here) else None],
        back(f"rm_ctl_{code}", "⬅️ التحكم")))


@router.callback_query(F.data.regexp(r"^rm_man_\w+_\d+$"))
async def member(call: CallbackQuery) -> None:
    room = await bossed(call)
    if not room:
        return
    user_id, code = int(call.data.rsplit("_", 1)[1]), room["code"]
    row = next((one for one in await rooms.crowd(room) if one["user_id"] == user_id), None)
    if not row or not row["here"]:
        await toast(call, "هالشخص طلع من السشن", alert=True)
        return
    host = user_id == room["host_id"] and room["kind"] != "group"
    lines = [f"👤 <b>{nick(row['name'], 30)}</b>" + (" 👑 صاحب السشن" if host else " 👮 مشرف" if row["admin"] else ""), "",
             f"⏱ درس {count(row['minutes'], 'minute') if row['minutes'] else 'بعد ما بدا'}",
             f"✋ حضور: {row['checks']} · 🔥 تشجيع: {row['cheers']}"]
    if row["goal"]:
        lines.append(f"🎯 هدفه: {esc(row['goal'])}{' ✅' if row['goal_done'] else ''}")
    mine = user_id == call.from_user.id
    helper = None if host or mine or room["kind"] in ("group", "library") else btn(
        "➖ شيله من المشرفين" if row["admin"] else "👮 خليه مشرف", f"rm_sub_{code}_{user_id}")
    await show(call, "\n".join(lines), kb(
        helper, None if host or mine else btn("🚫 طلعه من السشن", f"rm_kick_{code}_{user_id}", RED),
        back(f"rm_who_{code}_0")))


@router.callback_query(F.data.regexp(r"^rm_sub_\w+_\d+$"))
async def toggle_admin(call: CallbackQuery) -> None:
    room = await bossed(call)
    if not room or room["kind"] in ("group", "library"):
        return
    user_id = int(call.data.rsplit("_", 1)[1])
    row = await rooms.person(room["id"], user_id)
    if row and user_id != room["host_id"] and await rooms.set_admin(room["id"], user_id, not row["admin"]):
        await toast(call, "انشال من المشرفين" if row["admin"] else "👮 صار مشرف")
        if not row["admin"]:
            await notify(call.bot, user_id, f"👮 <b>صرت مشرف بـ «{esc(name_of(room))}»!</b>\n\nتگدر توگفه، تزيد الوقت، "
                                            "تنطيهم استراحة، وتدز رسايل للكل.",
                         kb(btn("🎛 التحكم بالسشن", f"rm_ctl_{room['code']}")))
    await member(call)


@router.callback_query(F.data.regexp(r"^rm_kick_\w+_\d+$"))
async def kick(call: CallbackQuery) -> None:
    room = await bossed(call)
    if not room:
        return
    user_id = int(call.data.rsplit("_", 1)[1])
    if user_id == room["host_id"] and room["kind"] != "group":
        return
    minutes, _ = await rooms.leave(room["id"], user_id, "kicked")
    room_board.refresh(room["id"])
    await toast(call, "🚫 طلع من السشن")
    await notify(call.bot, user_id, f"🚫 مشرف «{esc(name_of(room))}» طلعك من السشن."
                 + (f"\nدقايقك ({count(minutes, 'minute')}) محفوظة إلك." if minutes else ""),
                 kb([btn("👥 السشنات", "rooms_menu"), HOME]))
    await panel(call, call.bot, room)


# ---------------------------------------------------------------- رسالة للكل

@router.callback_query(F.data.regexp(r"^rm_say_\w+$"))
async def ask_say(call: CallbackQuery, state: FSMContext, user) -> None:
    room = await bossed(call)
    if not room:
        return
    if user["room_mute"] or not store.get("room_talk", True):
        await toast(call, "📣 الرسايل مطفية. راسل إدارة البوت.", alert=True)
        return
    others = await listeners(room, call.from_user.id)
    if not others:
        await toast(call, "بعد محد داخل حتى تدزلهم.", alert=True)
        return
    await state.set_data({"room": room["code"]})
    await ask(call, state, Room.say, f"📣 <b>رسالة لـ {count(len(others), 'student')} بالسشن</b>\n\n"
                                     "دز كلام، صورة، صوت، فيديو، أو ملف. توصلهم باسمك.", f"rm_ctl_{room['code']}")


async def listeners(room, sender: int) -> list[int]:
    return [row["user_id"] for row in await db.all(
        """SELECT p.user_id FROM room_people p JOIN users u ON u.user_id = p.user_id
           WHERE p.room_id = ? AND p.state IN ('in', 'idle') AND p.quiet = 0 AND p.user_id != ? AND u.is_blocked = 0""",
        room["id"], sender)]


@router.message(Room.say)
async def got_say(message: Message, state: FSMContext, user) -> None:
    room = await rooms.get((await state.get_data())["room"])
    if str(message.content_type).split(".")[-1].lower() not in SAY_KINDS:
        await message.answer("⚠️ هذا النوع ما يندز. دز كلام، صورة، صوت، فيديو، أو ملف.")
        return
    bot, sender = message.bot, message.from_user.id
    if not room or room["phase"] in rooms.OVER or user["room_mute"] or not await room_board.is_boss(bot, room, sender):
        await state.clear()
        await message.answer("ما تگدر تدز لهالسشن هسه.", reply_markup=kb(HOME))
        return
    last = await db.value("SELECT n FROM counters WHERE user_id = ? AND key = 'room_say' AND day = ''", sender, default=0)
    if clock.epoch() - last < SAY_EVERY:
        await message.answer("⏳ هدّي شوية، ودزها بعد ثواني.")
        return
    await db.run("""INSERT INTO counters (user_id, key, day, n) VALUES (?, 'room_say', '', ?)
                    ON CONFLICT(user_id, key, day) DO UPDATE SET n = excluded.n""", sender, clock.epoch())
    await state.clear()
    head = rtl(f"📣 <b>{nick(message.from_user.first_name, 30)}</b> · {esc(name_of(room))}")
    markup = kb([btn("🔕 اكتم الرسايل", f"rp_mute_{room['code']}"), btn("🚩 بلّغ", f"rp_flag_{room['code']}_{sender}")])
    others = await listeners(room, sender)
    body = message.html_text if message.text or message.caption else ""
    if message.text:
        text = f"{head}\n\n{body}" if len(head) + len(body) < 4000 else f"{head}\n\n{esc(clip(message.text, 3500))}"
        totals = await send_paced(bot, others, lambda uid: bot.send_message(uid, text, reply_markup=markup))
    else:
        caption = f"{head}\n\n{body}".strip()
        if len(caption) > CAPTION_LIMIT:
            caption = f"{head}\n\n{esc(clip(message.caption, 700))}"
        totals = await send_paced(bot, others, lambda uid: bot.copy_message(
            uid, message.chat.id, message.message_id, caption=caption, reply_markup=markup))
    await panel(message, bot, room, f"📣 وصلت رسالتك لـ {count(totals['sent'], 'student')}." if totals["sent"]
                else "📣 ما وصلت لأحد.")


@router.callback_query(F.data.regexp(r"^rp_mute_\w+$"))
async def mute(call: CallbackQuery) -> None:
    room = await rooms.get(call.data[8:])
    if not room:
        return
    row = await rooms.person(room["id"], call.from_user.id)
    if not row:
        return
    await db.run("UPDATE room_people SET quiet = ? WHERE room_id = ? AND user_id = ?",
                 int(not row["quiet"]), room["id"], call.from_user.id)
    await toast(call, "🔔 رجعت توصلك رسايل السشن" if row["quiet"] else
                "🔕 كتمت رسايل هالسشن. اضغط مرة ثانية إذا تريد ترجعها", alert=True)


@router.callback_query(F.data.regexp(r"^rp_flag_\w+_\d+$"))
async def flag(call: CallbackQuery) -> None:
    """بلاغ على رسالة: توصل للمؤسس مثل ما هي، وهو يقرر."""
    sender = int(call.data.rsplit("_", 1)[1])
    room = await rooms.get(call.data.split("_")[2])
    if not room or not call.message:
        return
    counted = await db.run("""INSERT OR IGNORE INTO counters (user_id, key, day, n) VALUES (?, ?, ?, 1)""",
                           call.from_user.id, f"flag:{room['code']}:{sender}", clock.day())
    await toast(call, "🚩 وصل بلاغك للإدارة. شكراً إلك", alert=True)
    if not counted.rows:
        return
    who_said, who_told = await people.get(sender), await people.get(call.from_user.id)

    def label(user) -> str:
        return f"{esc(user['full_name'] or user['first_name'])} (<code>{user['user_id']}</code>)" if user else "؟"

    await call.bot.copy_message(config.founder_id, call.message.chat.id, call.message.message_id)
    await notify(call.bot, config.founder_id,
                 f"🚩 <b>بلاغ على رسالة بسشن «{esc(name_of(room))}»</b> (الرسالة فوگ)\n\n"
                 f"✍️ دزها: {label(who_said)}\n🙋 بلّغ: {label(who_told)}",
                 kb([btn("🔇 امنعه من الرسايل", f"rx_mute_{sender}", RED), btn("👌 ما بيها شي", "rx_ok")]))


# ---------------------------------------------------------------- مرة ثانية

@router.callback_query(F.data.regexp(r"^rm_again_\w+$"))
async def again(call: CallbackQuery, user) -> None:
    """نفس الخطة من جديد، واللي چانوا بيه توصلهم دعوة."""
    old, user_id = await rooms.get(call.data[9:]), user["user_id"]
    if not old or old["host_id"] != user_id or old["kind"] not in ("bot", "team"):
        return
    if len(await rooms.hosted(user_id)) >= 3:
        await toast(call, "عندك 3 سشنات مفتوحة. سد وحدة منهن أول.", alert=True)
        return
    room = await rooms.create(user_id, old["title"], plan_of(old), old["kind"], team_id=old["team_id"], topic=old["topic"])
    await rooms.join(room["id"], user_id, clip(call.from_user.first_name, 20))
    others = [row["user_id"] for row in await rooms.crowd(old) if row["user_id"] != user_id and row["state"] == "in"]
    text = f"🔁 <b>{nick(call.from_user.first_name)}</b> فتح «{esc(name_of(room))}» مرة ثانية. تدخل وياه؟"
    markup = kb(btn("🙋 أدخل السشن", f"rp_in_{room['code']}"))
    in_background(send_paced(call.bot, others, lambda uid: call.bot.send_message(uid, text, reply_markup=markup)))
    await share_screen(call, call.bot, await rooms.by_id(room["id"]), user_id, fresh=True)

