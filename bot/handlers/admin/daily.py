"""نشر تحدي اليوم."""

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import broadcaster, clock, people
from bot.database import db
from bot.handlers.admin.content import LIMITS, wrong_options
from bot.ui import GREEN, ask, back, btn, clip, count, esc, kb, show

router = Router()

POINTS = 5


class Daily(StatesGroup):
    question = State()
    right = State()
    wrong = State()
    confirm = State()


@router.callback_query(F.data == "add_daily_q")
async def start(call: CallbackQuery, state: FSMContext) -> None:
    last = await db.one(
        """SELECT d.*, (SELECT COUNT(*) FROM daily_answers_log WHERE q_id = d.id) AS n,
               (SELECT SUM(is_correct) FROM daily_answers_log WHERE q_id = d.id) AS good
           FROM daily_challenge d ORDER BY d.id DESC LIMIT 1""")
    text = "⭐ <b>تحدي اليوم</b>\n\n"
    if last:
        text += (f"آخر تحدي ({str(last['created_at'])[:10]}): {esc(clip(last['q_text'], 80))}\n"
                 f"جاوبه {count(last['n'], 'student')}، والصح {last['good'] or 0}.\n\n")
    await ask(call, state, Daily.question, text + "❓ اكتب السؤال الجديد.", "admin_panel")


@router.message(Daily.question, F.text)
async def got_question(message: Message, state: FSMContext) -> None:
    if len(message.text) > LIMITS["question"]:
        await message.answer("⚠️ السؤال طويل هواية.")
        return
    await state.update_data(question=message.text.strip())
    await ask(message, state, Daily.right, "✅ اكتب الجواب <b>الصح</b>.", "admin_panel")


@router.message(Daily.right, F.text)
async def got_right(message: Message, state: FSMContext) -> None:
    await state.update_data(right=clip(message.text, LIMITS["option"]))
    await ask(message, state, Daily.wrong, "❌ اكتب الخيارات <b>الغلط</b>، كل واحد بسطر (من 1 إلى 3).", "admin_panel")


@router.message(Daily.wrong, F.text)
async def got_wrong(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    wrong = wrong_options(message.text, data["right"])
    if not wrong:
        await message.answer("⚠️ من 1 إلى 3 خيارات، كل واحد بسطر، ومو نفس الجواب الصح.")
        return
    await state.update_data(wrong=wrong)
    await state.set_state(Daily.confirm)
    people_count = await broadcaster.audience("daily")
    options = "\n".join([f"✅ {esc(data['right'])}", *[f"❌ {esc(option)}" for option in wrong]])
    await message.answer(f"⭐ <b>معاينة</b>\n\n{esc(data['question'])}\n\n{options}\n\n"
                         f"يوصل لـ <b>{count(people_count, 'student')}</b>، والصح عليه {count(POINTS, 'point')}.",
                         reply_markup=kb([back("admin_panel", "✖️ إلغاء"), btn("⭐ انشره", "daily_publish", GREEN)]))


@router.callback_query(Daily.confirm, F.data == "daily_publish", flags={"keep": True})
async def publish(call: CallbackQuery, state: FSMContext, bot: Bot, role) -> None:
    data = await state.get_data()
    await state.clear()
    wrong = (data["wrong"] + [None, None])[:3]
    saved = await db.run(
        """INSERT INTO exams.daily_challenge (q_text, correct, w1, w2, w3, points) VALUES (?, ?, ?, ?, ?, ?)""",
        data["question"], data["right"], *wrong, POINTS)
    await show(call, f"✅ انتشر تحدي {clock.day()}. أخبرك من يوصل للكل.",
               kb(back("admin_panel" if role == people.ADMIN else "owner_panel")))
    await broadcaster.start(bot, "daily", call.from_user.id, ref=saved.id)
