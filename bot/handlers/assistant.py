"""المساعد الذكي: الطالب يبقى داخل المحادثة ويسأل ورا بعض، لحد ما يطلع أو يخلص حده اليومي."""

import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.chat_action import ChatActionSender

from bot import ai, points
from bot.alerts import tell_founder
from bot.ui import BLUE, HOME, btn, chunks, count, kb, md_to_html, show

router = Router()
log = logging.getLogger(__name__)

LEAVE = kb([btn("🧹 موضوع جديد", "ai_chat", BLUE), HOME])


class Chat(StatesGroup):
    open = State()


async def screen(event, state: FSMContext, user_id: int) -> None:
    await points.visit(user_id, "ai")
    if not ai.available():
        await show(event, "🤖 <b>المساعد الذكي</b>\n\nمو مفعّل حالياً. ارجعله قريب.", kb(HOME))
        return
    left = await ai.left(user_id)
    if not left:
        await show(event, f"🤖 <b>المساعد الذكي</b>\n\nخلصت أسئلتك لليوم ({ai.daily_limit()}). باچر ترجع كلها 🌙", kb(HOME))
        return
    await state.set_state(Chat.open)
    await state.set_data({"history": []})
    await show(event, "🤖 <b>المساعد الذكي</b>\n\n✍️ اكتب سؤالك، أو 📸 صوّره ودزه.\n"
                      "وإذا ما فهمت شي گله: <i>اشرحها أبسط</i>.\n\n"
                      f"باقيلك اليوم: <b>{count(left, 'question')}</b>\n"
                      "<i>الذكاء ممكن يغلط، قارن ويه الكتاب.</i>", kb(HOME))


@router.callback_query(F.data == "ai_chat")
async def screen_button(call: CallbackQuery, state: FSMContext, user) -> None:
    await screen(call, state, user["user_id"])


@router.message(Command("ai"))
async def screen_command(message: Message, state: FSMContext, user) -> None:
    await state.clear()
    await screen(message, state, user["user_id"])


@router.message(Chat.open, F.text | F.photo)
async def question(message: Message, state: FSMContext, bot: Bot, user) -> None:
    user_id = user["user_id"]
    if not await ai.left(user_id):
        await screen(message, state, user_id)
        return
    text = (message.text or message.caption or "")[:ai.QUESTION_LIMIT]
    history = (await state.get_data()).get("history", [])
    try:
        async with ChatActionSender.typing(bot=bot, chat_id=user_id):
            picture = (await bot.download(message.photo[-1])).read() if message.photo else None
            answer = await ai.answer(text, picture, history)
    except ai.AIError as error:
        await message.answer(f"⚠️ {error}", reply_markup=LEAVE)
        if error.down:
            await tell_founder(bot, "ai", "⚠️ المساعد الذكي ما يجاوب. شوف السجل، وتأكد من المفتاح والرصيد بحساب Mistral.")
        return
    await points.bump(user_id, "ai")
    await points.bump(user_id, "ai_total", "")
    history = [*history, {"role": "user", "content": text or "(صورة سؤال)"},
               {"role": "assistant", "content": answer[:2000]}][-ai.MEMORY:]
    await state.update_data(history=history)
    left = await ai.left(user_id)
    await send_answer(message, answer, f"<i>باقيلك {count(left, 'question')} اليوم</i>" if left <= 5 else "")
    await points.celebrate(bot, user_id)


async def send_answer(message: Message, answer: str, note: str) -> None:
    """الجواب يوصل دايماً: منسق، وإذا تليگرام ما قبل التنسيق يوصل نص عادي."""
    parts = chunks(answer, 3500)
    for place, part in enumerate(parts, 1):
        last = place == len(parts)
        markup = LEAVE if last else None
        try:
            await message.answer(md_to_html(part) + (f"\n\n{note}" if note and last else ""), reply_markup=markup)
        except TelegramBadRequest as error:
            log.warning("تنسيق جواب الذكاء ما انقبل: %s", error)
            await message.answer(part, parse_mode=None, reply_markup=markup)
