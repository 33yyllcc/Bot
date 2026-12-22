"""كبسولة الزمن: رسالة لنفسك، تنرسل إلك بيوم تختاره."""

from datetime import date

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import clock, points
from bot.database import db
from bot.store import store
from bot.ui import BLUE, GREEN, HEART, ask, back, btn, count, date_in, kb, react, show, toast

router = Router()

WAITING_LIMIT, LENGTH = 10, 3000


class Capsule(StatesGroup):
    text = State()
    day = State()


@router.callback_query(F.data == "capsule_menu")
async def menu(call: CallbackQuery, user) -> None:
    rows = await db.all("SELECT open_date FROM time_capsules WHERE user_id = ? AND is_opened = 0 ORDER BY open_date",
                        user["user_id"])
    text = "✉️ <b>كبسولة الزمن</b>\n\nاكتب رسالة لنفسك: شلون شعورك اليوم، وشنو تتمنى. توصلك باليوم اللي تختاره."
    if rows:
        text += f"\n\n🔒 عندك {count(len(rows), 'capsule')} مسدودة، أقربها تنفتح يوم <b>{rows[0]['open_date']}</b>."
    await show(call, text, kb(btn("✍️ أكتب كبسولة", "cap_write_new", GREEN), back("my_account")))


@router.callback_query(F.data == "cap_write_new")
async def write(call: CallbackQuery, state: FSMContext, user) -> None:
    waiting = await db.value("SELECT COUNT(*) FROM time_capsules WHERE user_id = ? AND is_opened = 0", user["user_id"])
    if waiting >= WAITING_LIMIT:
        await toast(call, f"عندك {count(waiting, 'capsule')} مسدودة، تكفي هسه 🙂", alert=True)
        return
    await ask(call, state, Capsule.text, "✍️ اكتب رسالتك للمستقبل. محد يقراها غيرك.", "capsule_menu")


@router.message(Capsule.text, F.text)
async def got_text(message: Message, state: FSMContext) -> None:
    if len(message.text) > LENGTH:
        await message.answer(f"⚠️ طويلة هواية. خليها أقل من {LENGTH} حرف.")
        return
    await react(message, HEART)
    await state.update_data(text=message.text)
    await state.set_state(Capsule.day)
    results = store.get("results_date")
    await message.answer("📅 شوكت توصلك؟ اختار، أو اكتب تاريخ (يوم/شهر/سنة).", reply_markup=kb(
        btn(f"🎓 يوم النتائج ({results})", f"cap_on_{results}", GREEN) if results and results > clock.day() else None,
        [btn("بعد شهر", f"cap_on_{clock.day(30)}", BLUE), btn("بعد 3 أشهر", f"cap_on_{clock.day(91)}", BLUE),
         btn("بعد سنة", f"cap_on_{clock.day(365)}", BLUE)],
        back("capsule_menu", "✖️ إلغاء")))


@router.callback_query(Capsule.day, F.data.regexp(r"^cap_on_\d{4}-\d\d-\d\d$"), flags={"keep": True})
async def day_button(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    await save(call, state, bot, user["user_id"], date.fromisoformat(call.data[7:]))


@router.message(Capsule.day, F.text)
async def day_text(message: Message, state: FSMContext, bot: Bot, user) -> None:
    await save(message, state, bot, user["user_id"], date_in(message.text))


async def save(event, state: FSMContext, bot: Bot, user_id: int, day: date | None) -> None:
    if not day or not 1 <= (day - clock.today()).days <= 365 * 5:
        await bot.send_message(user_id, "⚠️ اكتب تاريخ جاي، من باچر لحد 5 سنين. مثال: <code>15/08/2027</code>")
        return
    text = (await state.get_data())["text"]
    await state.clear()
    await db.run("INSERT INTO time_capsules (user_id, message_text, open_date) VALUES (?, ?, ?)",
                 user_id, text, day.isoformat())
    await show(event, f"🔒 <b>انسدت الكبسولة بالشمع الأحمر!</b>\n\nتوصلك يوم <b>{day.isoformat()}</b>.",
               kb(back("capsule_menu")), effect="heart")
    await points.celebrate(bot, user_id)
