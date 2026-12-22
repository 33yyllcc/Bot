"""إعدادات كروب تليگرام، بالخاص مع أدمنيته: الخطة، الانتظار، السشن اليومي، ومنو يفتح."""

from datetime import datetime

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import chats, clock, rooms
from bot.database import db
from bot.handlers.rooms import plan_in
from bot.room_board import plan_text
from bot.ui import HOME, OK, ask, back, btn, count, esc, hour_text, kb, react, show, time_in, toast

router = Router()

LOBBIES = (0, 1, 2, 3, 5, 10)
NOT_ADMIN = "🔒 هالإعدادات لأدمنية الكروب بس."


class Panel(StatesGroup):
    plan = State()
    daily = State()


def hour_of(text: str) -> str:
    """20:30 ← 8:30 م"""
    hour, minute = map(int, text.split(":"))
    return hour_text(int(clock.now().replace(hour=hour, minute=minute, second=0, microsecond=0).timestamp()))


async def allowed(event, chat_id: int):
    chat = await chats.get(chat_id)
    return chat if chat and await chats.is_admin(event.bot, chat_id, event.from_user.id) else None


async def open_panel(bot: Bot, user_id: int, code: str, event: Message | CallbackQuery) -> None:
    """رابط k_CHATID من رسالة الترحيب بالكروب."""
    chat_id = int(code) if code.lstrip("-").isdigit() and len(code) < 20 else 0
    if chat := await allowed(event, chat_id):
        await panel(event, chat)
    else:
        await show(event, NOT_ADMIN, kb(HOME))


async def panel(event, chat, note: str | None = None) -> None:
    chat_id = chat["chat_id"]
    minutes, place = await rooms.chat_week(chat_id)
    lobby = count(chat["lobby"], "minute") if chat["lobby"] else "مباشرة"
    daily = hour_of(chat["daily_at"]) if chat["daily_at"] else "مطفي"
    lines = [f"⚙️ <b>إعدادات {esc(chat['title'])}</b>", "",
             f"📖 الخطة: {plan_text(chat['study'], chat['rest'], chat['rounds'])}",
             f"⏳ الانتظار قبل البداية: {lobby}", f"⏰ السشن اليومي: {daily}",
             f"🙋 يفتح السشن: {'الأدمنية بس' if chat['who'] == 'admins' else 'أي واحد بالكروب'}"]
    if minutes:
        lines += ["", f"🏆 هالأسبوع: {minutes:,} دقيقة، ومركزكم {place} بين الكروبات"]
    if note:
        lines += ["", note]
    running = await rooms.of_chat(chat_id)
    await show(event, "\n".join(lines), kb(
        btn("🎛 السشن الشغّال", f"rm_ctl_{running['code']}") if running else None,
        [btn("📖 الخطة", f"gc_plan_{chat_id}"), btn("⏳ الانتظار", f"gc_wait_{chat_id}")],
        btn("⏰ السشن اليومي", f"gc_day_{chat_id}"),
        [btn("🙋 الفتح للكل" if chat["who"] == "admins" else "👮 الفتح للأدمنية", f"gc_who_{chat_id}"),
         btn("👁 بيّنه بالتوب" if chat["hidden"] else "🙈 اخفيه من التوب", f"gc_hide_{chat_id}")], HOME))


async def pressed(call: CallbackQuery):
    chat = await allowed(call, int(call.data.split("_")[2]))
    if not chat:
        await toast(call, NOT_ADMIN, alert=True)
    return chat


@router.callback_query(F.data.regexp(r"^gc_set_-?\d+$"))
async def open_button(call: CallbackQuery) -> None:
    if chat := await pressed(call):
        await panel(call, chat)


@router.callback_query(F.data.regexp(r"^gc_(who|hide)_-?\d+$"))
async def flip(call: CallbackQuery) -> None:
    if chat := await pressed(call):
        if call.data.startswith("gc_who"):
            await db.run("UPDATE chats SET who = ? WHERE chat_id = ?", "all" if chat["who"] == "admins" else "admins",
                         chat["chat_id"])
        else:
            await db.run("UPDATE chats SET hidden = 1 - hidden WHERE chat_id = ?", chat["chat_id"])
        await toast(call, "✅ تغير")
        await panel(call, await chats.get(chat["chat_id"]))


@router.callback_query(F.data.regexp(r"^gc_wait_-?\d+(_\d+)?$"))
async def lobby(call: CallbackQuery) -> None:
    chat = await pressed(call)
    if not chat:
        return
    parts = call.data.split("_")
    if len(parts) == 4 and int(parts[3]) in LOBBIES:
        await db.run("UPDATE chats SET lobby = ? WHERE chat_id = ?", int(parts[3]), chat["chat_id"])
        await toast(call, "✅ انحفظ")
        await panel(call, await chats.get(chat["chat_id"]))
        return
    cells = [btn(f"{'• ' if n == chat['lobby'] else ''}{count(n, 'minute') if n else 'مباشرة'}",
                 f"gc_wait_{chat['chat_id']}_{n}") for n in LOBBIES]
    await show(call, "⏳ <b>كم ينتظر السشن قبل ما يبدي وحده؟</b>\n\nحتى يلحگون ربعكم يدخلون.",
               kb(cells[:3], cells[3:], back(f"gc_set_{chat['chat_id']}")))


@router.callback_query(F.data.regexp(r"^gc_plan_-?\d+(_\d+_\d+_\d+)?$"))
async def plan(call: CallbackQuery, state: FSMContext) -> None:
    chat = await pressed(call)
    if not chat:
        return
    parts, chat_id = call.data.split("_"), chat["chat_id"]
    if len(parts) == 6:
        await save_plan(chat_id, tuple(int(part) for part in parts[3:]))
        await toast(call, "✅ انحفظت")
        await panel(call, await chats.get(chat_id))
        return
    cells = [btn(f"{icon} {work}/{rest} × {rounds}", f"gc_plan_{chat_id}_{work}_{rest}_{rounds}")
             for icon, (work, rest, rounds) in zip("🍅📚🔥🧘", rooms.PLANS, strict=True)]
    await state.set_data({"chat": chat_id})
    await ask(call, state, Panel.plan, "📖 <b>خطة سشنات الكروب</b> (دراسة / استراحة × جولات)\n\n"
                                       "اختار وحدة، أو اكتبها هيج: <code>40 10 3</code>\n"
                                       "<i>واللي يكتب بالكروب «سشن دراسي 50 10 2» تمشي خطته هو.</i>",
              f"gc_set_{chat_id}", cells[:2], cells[2:])


async def save_plan(chat_id: int, value: tuple[int, int, int]) -> None:
    if value in rooms.PLANS or plan_in(" ".join(map(str, value))) == value:
        await db.run("UPDATE chats SET study = ?, rest = ?, rounds = ? WHERE chat_id = ?", *value, chat_id)


@router.message(Panel.plan, F.text)
async def got_plan(message: Message, state: FSMContext) -> None:
    value, chat_id = plan_in(message.text), (await state.get_data())["chat"]
    if not value:
        await message.answer("⚠️ اكتب 3 أرقام: دراسة، استراحة، جولات. مثال: <code>40 10 3</code>")
        return
    await state.clear()
    if chat := await allowed(message, chat_id):
        await save_plan(chat["chat_id"], value)
        await react(message, OK)
        await panel(message, await chats.get(chat_id))


@router.callback_query(F.data.regexp(r"^gc_day_-?\d+(_off)?$"))
async def daily(call: CallbackQuery, state: FSMContext) -> None:
    chat = await pressed(call)
    if not chat:
        return
    chat_id = chat["chat_id"]
    if call.data.endswith("_off"):
        await db.run("UPDATE chats SET daily_at = NULL, daily_empty = 0 WHERE chat_id = ?", chat_id)
        await toast(call, "انطفى السشن اليومي")
        await panel(call, await chats.get(chat_id))
        return
    await state.set_data({"chat": chat_id})
    await ask(call, state, Panel.daily, "⏰ <b>السشن اليومي</b>\n\nكل يوم بهالوقت أفتح سشن بالكروب وحدي.\n"
                                        "اكتب الساعة، مثال: <code>8:30 م</code>", f"gc_set_{chat_id}",
              btn("🔕 طفّيه", f"gc_day_{chat_id}_off") if chat["daily_at"] else None)


@router.message(Panel.daily, F.text)
async def got_daily(message: Message, state: FSMContext) -> None:
    moment, chat_id = time_in(message.text), (await state.get_data())["chat"]
    if not moment:
        await message.answer("⚠️ اكتب الوقت هيج: <code>8:30 م</code>")
        return
    await state.clear()
    if await allowed(message, chat_id):
        at = datetime.fromtimestamp(moment, clock.BAGHDAD).strftime("%H:%M")
        await db.run("UPDATE chats SET daily_at = ?, daily_day = NULL, daily_empty = 0 WHERE chat_id = ?", at, chat_id)
        await react(message, OK)
        await panel(message, await chats.get(chat_id), f"✅ كل يوم الساعة <b>{hour_text(moment)}</b> ينفتح سشن بالكروب.")
