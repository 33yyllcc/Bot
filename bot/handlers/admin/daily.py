"""نشر تحدي اليوم: يدز السؤال بأي شكل، يأشر الصح، وينشر."""

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.chat_action import ChatActionSender

from bot import broadcaster, clock, library, people
from bot.ai import AIError
from bot.database import db
from bot.handlers.admin.intake import board, option_rows, pack, read
from bot.reader import FALSE, TRUE, BadFile, problem, read_options
from bot.ui import GREEN, RED, ask, back, btn, clip, count, esc, kb, show

router = Router()

POINTS = 5


class Daily(StatesGroup):
    question = State()


@router.callback_query(F.data == "add_daily_q")
async def begin(call: CallbackQuery, state: FSMContext) -> None:
    last = await db.one(
        """SELECT d.*, (SELECT COUNT(*) FROM daily_answers_log WHERE q_id = d.id) AS n,
               (SELECT SUM(is_correct) FROM daily_answers_log WHERE q_id = d.id) AS good
           FROM daily_challenge d ORDER BY d.id DESC LIMIT 1""")
    text = "⭐ <b>تحدي اليوم</b>\n\n"
    if last:
        text += (f"آخر تحدي ({str(last['created_at'])[:10]}): {esc(clip(last['q_text'], 80))}\n"
                 f"جاوبه {count(last['n'], 'student')}، والصح {last['good'] or 0}.\n\n")
    await state.set_data({"item": None})
    await ask(call, state, Daily.question,
              text + "❓ دز السؤال الجديد وخياراته جواه، كل واحد بسطر.\nأو صورة، أو اختبار تليگرام.", "admin_panel")


@router.message(Daily.question)
async def got_question(message: Message, state: FSMContext, bot: Bot, user) -> None:
    item = pack(message)
    if item:
        await take(bot, user["user_id"], state, item)


async def take(bot: Bot, user_id: int, state: FSMContext, packed: dict) -> None:
    item = (await state.get_data())["item"]
    if item and len(item["options"]) < 2 and packed["kind"] == "text":
        item |= {"options": read_options(packed["text"]), "right": None}
    else:
        try:
            async with ChatActionSender.typing(bot=bot, chat_id=user_id):
                drafts = (await read(bot, packed)).drafts
        except (BadFile, AIError) as error:
            await bot.send_message(user_id, f"⚠️ {error}")
            return
        item = drafts[0]
    if trouble := problem(item):
        await bot.send_message(user_id, f"⚠️ {trouble}. دزه من جديد.")
        return
    await state.update_data(item=item)
    await preview(bot, user_id, state)


async def preview(bot: Bot, user_id: int, state: FSMContext) -> None:
    item = (await state.get_data())["item"]
    question = f"⭐ <b>تحدي اليوم</b>\n\n❓ {esc(item['q'])}\n\n"
    if len(item["options"]) < 2:
        await board.put(bot, user_id, question + "✍️ اكتب خياراته، كل واحد بسطر.\nأو إذا سؤال صح وخطأ، شنو الجواب؟", kb(
            [btn("✅ صح", "dq_tf_0", GREEN), btn("❌ خطأ", "dq_tf_1", RED)], back("admin_panel", "✖️ إلغاء")), item["photo"])
        return
    text, rows = option_rows(item, "dq_right")
    question += f"{text}\n\n" if text else ""
    if item["right"] is None:
        await board.put(bot, user_id, question + "👇 <b>شنو الجواب الصح؟</b>",
                        kb(*rows, back("admin_panel", "✖️ إلغاء")), item["photo"])
        return
    total = await broadcaster.audience("daily")
    await board.put(bot, user_id, question
                    + f"يوصل لـ <b>{count(total, 'student')}</b>، والصح عليه {count(POINTS, 'point')}.", kb(
                        *rows, btn("⭐ انشره هسه", "daily_publish", GREEN), back("admin_panel", "✖️ إلغاء")), item["photo"])


@router.callback_query(Daily.question, F.data.regexp(r"^dq_(right|tf)_\d$"), flags={"keep": True})
async def set_right(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    item = (await state.get_data())["item"]
    if not item:
        return
    if "_tf_" in call.data:
        item["options"] = [TRUE, FALSE]
    if int(call.data[-1]) < len(item["options"]):
        item["right"] = int(call.data[-1])
        await state.update_data(item=item)
    await preview(bot, user["user_id"], state)


@router.callback_query(Daily.question, F.data == "daily_publish", flags={"keep": True})
async def publish(call: CallbackQuery, state: FSMContext, bot: Bot, role) -> None:
    item = (await state.get_data())["item"]
    if not item or item["right"] is None or len(item["options"]) < 2:
        return
    await state.clear()
    saved = await library.add_daily(item, POINTS)
    await show(call, f"✅ انتشر تحدي {clock.day()}. أخبرك من يوصل للكل.",
               kb(back("admin_panel" if role == people.ADMIN else "owner_panel")))
    await broadcaster.start(bot, "daily", call.from_user.id, ref=saved)
