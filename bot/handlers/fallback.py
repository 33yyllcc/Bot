"""آخر محطة: زر قديم، أو رسالة ما ننتظرها. دايماً أكو جواب."""

from aiogram import Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.handlers.assistant import Chat
from bot.handlers.exams import Exam
from bot.ui import BLUE, HOME, btn, kb, toast

router = Router()


@router.callback_query(flags={"keep": True})
async def stale(call: CallbackQuery) -> None:
    await toast(call, "هالزر قديم. دز /menu وتطلعلك القائمة الجديدة.", alert=True)


@router.message()
async def unexpected(message: Message, state: FSMContext, raw_state: str | None = None) -> None:
    if raw_state == Exam.active.state:
        await message.answer("📝 إنت بنص امتحان. جاوب من الأزرار، أو دز /menu وترجعله بعدين.")
    elif raw_state == Chat.open.state:
        await message.answer("🤖 أفهم النص والصور بس. اكتب سؤالك أو صوّره.")
    elif raw_state:
        await message.answer("⚠️ هالخطوة تحتاج كتابة. اكتب الجواب، أو دز /cancel حتى تلغي.")
    else:
        await message.answer("🙂 ما فهمت عليك. تريد تسأل المساعد الذكي، لو ترجع للقائمة؟",
                             reply_markup=kb(btn("🤖 أسأل المساعد", "ai_chat", BLUE), HOME))
