"""سشن دراسي: أوقات جاهزة أو على كيفك، ومؤقت يبين شگد باقي."""

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import clock, points, rooms, study
from bot.database import db
from bot.room_board import name_of
from bot.ui import HOME, RED, ask, back, bar, btn, count, duration, esc, kb, number_in, show, toast

router = Router()


GOALS = (30, 60, 90, 120, 180, 240)


class Custom(StatesGroup):
    study = State()
    rest = State()


async def screen(event, user_id: int) -> None:
    await points.visit(user_id, "timer")
    if room := await rooms.of_user(user_id):  # الواحد يدرس بشي واحد
        text = f"👥 <b>إنت هسه داخل {esc(name_of(room))}</b>\n\nدقايقك دا تنحسب هناك. تريد تدرس لوحدك؟ اطلع منه أول."
        await show(event, text, kb(btn("▶️ أرجع للسشن", f"rp_see_{room['code']}"),
                                   btn("🚪 أطلع منه", f"rp_out_{room['code']}", RED), HOME))
        return
    timer = await study.timer_of(user_id)
    if not timer:
        today = await points.studied_today(user_id)
        text = "⏱ <b>سشن دراسي</b>\n\nاختار وقتك (دراسة + ريست)، وأنبهك أول ما يخلص."
        if goal := await study.goal_line(user_id):
            text += f"\n\n{goal}"
        elif today:
            text += f"\n\n📚 درست اليوم: <b>{duration(today)}</b>"
        await show(event, text, kb(
            [btn(f"{icon} {work}+{rest}", f"timer_go_{work}_{rest}")
             for icon, (work, rest) in zip("🍅📚🧘", study.PRESETS, strict=True)],
            btn("✏️ وقت على كيفي", "timer_start_custom"),
            [btn("🎯 هدف اليوم", "goal_menu"), btn("👥 سشن جماعي", "rooms_menu")], HOME))
        return
    left = max(timer["ends_at"] - clock.epoch(), 0)
    total = timer["ends_at"] - timer["started_at"] if timer["phase"] == "study" else timer["rest_minutes"] * 60
    name = "📖 <b>وقت الدراسة</b>" if timer["phase"] == "study" else "☕ <b>وقت الريست</b>"
    await show(event, f"{name}\n\n{bar(total - left, total, 14)}\n⏳ باقي {count(left // 60 + 1, 'minute')}", kb(
        btn("🔄 حدّث", "timer_menu"), btn("⏹ أوگف السشن", "timer_cancel", RED), HOME))


@router.callback_query(F.data.regexp(r"^goal_(menu|set_\d+)$"))
async def goal(call: CallbackQuery, user) -> None:
    chosen = call.data.removeprefix("goal_set_")
    if chosen.isdigit() and int(chosen) in (0, *GOALS):
        await db.run("UPDATE users SET day_goal = ? WHERE user_id = ?", int(chosen), user["user_id"])
        await toast(call, "🎯 انحفظ هدفك" if int(chosen) else "انشال الهدف")
        await screen(call, user["user_id"])
        await points.celebrate(call.bot, user["user_id"])  # يمكن درس هالقد أصلاً اليوم
        return
    cells = [btn(("• " if minutes == user["day_goal"] else "") + duration(minutes), f"goal_set_{minutes}")
             for minutes in GOALS]
    await show(call, "🎯 <b>كم تريد تدرس باليوم؟</b>\n\nكل السشنات تنحسب، لوحدك أو ويه ربعك. تقدمك يبين بالقائمة، "
                     f"وأول ما تكمله تاخذ {count(points.GOAL_POINTS, 'point')} باليوم.",
               kb(cells[:3], cells[3:], btn("بدون هدف", "goal_set_0") if user["day_goal"] else None,
                  back("timer_menu")))


@router.callback_query(F.data == "timer_menu")
async def screen_button(call: CallbackQuery, user) -> None:
    await screen(call, user["user_id"])


@router.message(Command("timer"))
async def screen_command(message: Message, state: FSMContext, user) -> None:
    await state.clear()
    await screen(message, user["user_id"])


async def launch(event, bot: Bot, user_id: int, work: int, rest: int) -> None:
    if await rooms.of_user(user_id):
        await screen(event, user_id)
        return
    ended = await db.value("SELECT rest_ended_at FROM users WHERE user_id = ?", user_id, default=0)
    await study.start(user_id, work, rest)
    plan = f"📖 دراسة: {count(work, 'minute')}" + (f"\n☕ ريست: {count(rest, 'minute')}" if rest else "")
    await show(event, f"🚀 <b>بدت السشن!</b>\n\n{plan}\n\nخلي التلفون بعيد وركّز. أنبهك أول ما يخلص الوقت.", kb(
        btn("⏳ شگد باقي؟", "timer_menu"), HOME))
    if clock.epoch() - ended <= 60:
        await points.celebrate(bot, user_id, "a38")


@router.callback_query(F.data.regexp(r"^timer_go_\d+_\d+$"))
async def preset(call: CallbackQuery, bot: Bot, user) -> None:
    work, rest = (int(part) for part in call.data.split("_")[2:])
    if (work, rest) in study.PRESETS:
        await launch(call, bot, user["user_id"], work, rest)


@router.callback_query(F.data == "timer_restart")
async def again(call: CallbackQuery, bot: Bot, user) -> None:
    timer = await study.timer_of(user["user_id"])
    plan = await study.last_plan(user["user_id"])
    if not plan or (timer and timer["phase"] == "study"):
        await screen(call, user["user_id"])
        return
    await launch(call, bot, user["user_id"], *plan)


@router.callback_query(F.data == "timer_cancel")
async def cancel(call: CallbackQuery, bot: Bot, user) -> None:
    minutes, gained = await study.stop(user["user_id"])
    if not minutes:
        await toast(call, "وگفت السشن")
        await screen(call, user["user_id"])
        return
    text = f"⏹ <b>وگفت السشن</b>\n\nانحسبتلك {count(minutes, 'minute')} دراسة."
    await show(call, text + (f"\n⭐ +{count(gained, 'point')}" if gained else ""),
               kb(btn("⏱ سشن جديدة", "timer_menu"), HOME))
    await points.celebrate(bot, user["user_id"])


@router.callback_query(F.data == "timer_start_custom")
async def ask_study(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Custom.study, "📖 كم دقيقة تريد تدرس؟ (من 5 إلى 240)", "timer_menu")


@router.message(Custom.study, F.text)
async def got_study(message: Message, state: FSMContext) -> None:
    work = number_in(message.text, *study.STUDY_RANGE)
    if work is None:
        await message.answer("⚠️ اكتب رقم من 5 إلى 240.")
        return
    await state.update_data(work=work)
    await ask(message, state, Custom.rest, "☕ وكم دقيقة ريست؟ (من 0 إلى 60)", "timer_menu")


@router.message(Custom.rest, F.text)
async def got_rest(message: Message, state: FSMContext, bot: Bot, user) -> None:
    rest = number_in(message.text, *study.REST_RANGE)
    if rest is None:
        await message.answer("⚠️ اكتب رقم من 0 إلى 60.")
        return
    work = (await state.get_data())["work"]
    await state.clear()
    await launch(message, bot, user["user_id"], work, rest)

