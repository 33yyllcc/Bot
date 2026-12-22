"""📅 جدولي: دروس الأسبوع بأوقاتها، ومواعيد امتحاناته. البوت يذكره بكل درس بوقته، وبالامتحان قبله."""

from datetime import date

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import clock, points, syllabus
from bot.database import db
from bot.plans import day_name, exam_in, exams_of, hour, left_text, lessons_of, short_day
from bot.ui import DAYS, HOME, OK, RED, ask, back, btn, clip, count, esc, kb, lesson_in, react, show, toast

router = Router()

WEEK = (5, 6, 0, 1, 2, 3, 4)  # السبت أول
MAX_LESSONS, MAX_EXAMS, TITLE = 60, 15, 30  # حتى الجدول كله يكفي برسالة وحدة
EXAMPLE = "<code>4 م كيمياء\n8:30 م فيزياء</code>"


class Plan(StatesGroup):
    lessons = State()
    exam = State()


# ---------------------------------------------------------------- الشاشة

@router.callback_query(F.data == "plan_menu")
async def menu(call: CallbackQuery, state: FSMContext, user) -> None:
    await state.clear()
    await points.visit(user["user_id"], "plan")
    await screen(call, user["user_id"])


async def screen(event, user_id: int, note: str | None = None) -> None:
    lessons, exams, today = await lessons_of(user_id), await exams_of(user_id), clock.today().weekday()
    lines = ["📅 <b>جدولي</b>", ""]
    if not lessons and not exams:
        lines += ["رتب أسبوعك مرة وحدة: كل يوم شنو تدرس وبأي ساعة. وبوقت كل درس أذكّرك هنا.",
                  "وضيف مواعيد امتحاناتك، وأنبهك قبلها."]
    if lessons:
        mine = [row for row in lessons if row["day"] == today]
        lines.append(f"<b>اليوم، {DAYS[today]}</b>")
        lines += [f"• {hour(row['at'])}  {esc(row['title'])}" for row in mine] or ["<i>فارغ. يوم راحة أو مراجعة.</i>"]
        rest = []
        for day in WEEK:
            if day != today and (own := [row for row in lessons if row["day"] == day]):
                rest.append(f"<b>{DAYS[day]}:</b> " + "، ".join(f"{hour(row['at'])} {esc(row['title'])}" for row in own))
        if rest:
            lines += ["", *rest]
    if exams:
        lines += ["", "📝 <b>امتحاناتي</b>"]
        for row in exams:
            day = date.fromisoformat(row["date"])
            lines.append(f"• <b>{esc(row['title'])}</b>: {day_name(day)} ({left_text(day)})")
    if note:
        lines += ["", note]
    subjects = await syllabus.of(user_id)
    due = sum(plan["due"] for plan in subjects)
    add, exam = btn("➕ ضيف دروس", "plan_add"), btn("📝 موعد امتحان", "plan_exam")
    await show(event, "\n".join(lines), kb(
        btn("📆 خطة المواد" + (f" ({due})" if due else "") if subjects else "📆 قسّملي مادة على الأيام", "syl_menu"),
        [add, exam],
        [btn("🗑 احذف منه", "plan_del") if lessons or exams else None, HOME]))


# ---------------------------------------------------------------- إضافة

@router.callback_query(F.data == "plan_add")
async def choose_day(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    cells = [btn(DAYS[day], f"plan_day_{day}") for day in WEEK] + [btn("كل يوم", "plan_day_all")]
    await show(call, "📅 <b>أي يوم؟</b>\n\nتختار اليوم، وتكتب دروسه كلها سوا.",
               kb(*[cells[i:i + 2] for i in range(0, 8, 2)], back("plan_menu")))


@router.callback_query(F.data.regexp(r"^plan_day_([0-6]|all)$"))
async def ask_lessons(call: CallbackQuery, state: FSMContext) -> None:
    day = call.data.removeprefix("plan_day_")
    await state.set_data({"day": day})
    name = "كل يوم" if day == "all" else DAYS[int(day)]
    await ask(call, state, Plan.lessons,
              f"📅 <b>{name}</b>\n\nاكتب دروسك، كل درس بسطر: الوقت وبعده المادة. مثال:\n{EXAMPLE}", "plan_add")


@router.message(Plan.lessons, F.text)
async def got_lessons(message: Message, state: FSMContext, user) -> None:
    user_id, chosen = user["user_id"], (await state.get_data())["day"]
    found, odd = [], []
    for line in message.text.splitlines():
        if line.strip():
            lesson = lesson_in(line)
            found.append((lesson[0], clip(lesson[1], TITLE))) if lesson else odd.append(line)
    if not found:
        await message.answer(f"⚠️ اكتب الوقت وبعده المادة، كل درس بسطر:\n{EXAMPLE}")
        return
    days = range(7) if chosen == "all" else [int(chosen)]
    have = await db.value("SELECT COUNT(*) FROM lessons WHERE user_id = ? AND day IS NOT NULL", user_id)
    if have + len(found) * len(days) > MAX_LESSONS:
        await message.answer(f"⚠️ الجدول ياخذ لحد {MAX_LESSONS} درس. احذف شي أول.", reply_markup=kb(back("plan_menu")))
        return
    await state.clear()
    now, today = clock.now().strftime("%H:%M"), clock.today().weekday()
    async with db.tx():
        for day in days:
            for at, title in found:
                told = clock.day() if day == today and at <= now else None  # فات وقته اليوم: يبدي من الأسبوع الجاي
                await db.run("INSERT INTO lessons (user_id, day, at, title, told) VALUES (?, ?, ?, ?, ?)",
                             user_id, day, at, title, told)
    await react(message, OK)
    note = f"✅ انضاف {count(len(found), 'lesson')}{' لكل يوم' if chosen == 'all' else ''}، وأذكّرك بوقته."
    if odd:
        note += f"\n⚠️ ما فهمت: {esc(clip('، '.join(odd), 100))}"
    await screen(message, user_id, note)


@router.callback_query(F.data == "plan_exam")
async def ask_exam(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Plan.exam, "📝 اكتب المادة وتاريخ الامتحان، كل امتحان بسطر. مثال:\n"
                                      "<code>كيمياء 3/1\nفيزياء 10/1</code>", "plan_menu")


@router.message(Plan.exam, F.text)
async def got_exam(message: Message, state: FSMContext, user) -> None:
    user_id = user["user_id"]
    found = [exam for line in message.text.splitlines() if (exam := exam_in(line))]
    if not found:
        await message.answer("⚠️ اكتبها هيج: <code>كيمياء 3/1</code> (اليوم/الشهر، وتاريخ جاي).")
        return
    if len(await exams_of(user_id)) + len(found) > MAX_EXAMS:
        await message.answer(f"⚠️ لحد {MAX_EXAMS} امتحان. احذف شي أول.", reply_markup=kb(back("plan_menu")))
        return
    await state.clear()
    for title, when in found:
        await db.run("INSERT INTO lessons (user_id, date, title) VALUES (?, ?, ?)",
                     user_id, when.isoformat(), clip(title, TITLE))
    await react(message, OK)
    await screen(message, user_id, f"✅ انضاف {count(len(found), 'exam')}. أذكّرك قبله بأسبوع، و3 أيام، ويوم.")


# ---------------------------------------------------------------- حذف

@router.callback_query(F.data.regexp(r"^plan_(del|rm_\d+)$"))
async def remove(call: CallbackQuery, user) -> None:
    user_id = user["user_id"]
    if call.data != "plan_del":
        await db.run("DELETE FROM lessons WHERE id = ? AND user_id = ?", int(call.data.rsplit("_", 1)[1]), user_id)
        await toast(call, "🗑 انحذف")
    lessons, exams = await lessons_of(user_id), await exams_of(user_id)
    if not lessons and not exams:
        await screen(call, user_id)
        return
    lessons.sort(key=lambda row: (WEEK.index(row["day"]), row["at"]))
    cells = [btn(f"📝 {clip(row['title'], 14)} {short_day(row['date'])}", f"plan_rm_{row['id']}")
             for row in exams]
    cells += [btn(f"{DAYS[row['day']]} {hour(row['at'])} {clip(row['title'], 10)}", f"plan_rm_{row['id']}")
              for row in lessons]
    await show(call, "🗑 <b>اضغط على اللي تريد تحذفه</b>", kb(
        *[cells[i:i + 2] for i in range(0, len(cells), 2)],
        btn("🧹 امسح الجدول كله", "plan_wipe", RED), back("plan_menu")))


@router.callback_query(F.data.regexp(r"^plan_wipe(_yes)?$"))
async def wipe(call: CallbackQuery, user) -> None:
    if call.data.endswith("yes"):
        await db.run("DELETE FROM lessons WHERE user_id = ?", user["user_id"])
        await toast(call, "🧹 انمسح الجدول")
        await screen(call, user["user_id"])
        return
    await show(call, "🧹 <b>تمسح كل الدروس ومواعيد الامتحانات؟</b>",
               kb([btn("⬅️ لا", "plan_del"), btn("إي، امسح", "plan_wipe_yes", RED)]))
