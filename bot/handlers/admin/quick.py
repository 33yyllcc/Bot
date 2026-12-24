"""أسرع إضافة: الكادر يدز الملف أو السؤال مباشرة، بدون أي قائمة، والبوت يسأل وين يحطه."""

from aiogram import Bot, F, Router
from aiogram.filters import BaseFilter, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot.handlers.admin import daily, lectures, where
from bot.handlers.admin.intake import board, can_read, pack
from bot.ui import btn, clip, count, esc, kb, show

router = Router()

ROOM = 50


class Quick(StatesGroup):
    choose = State()


class Worth(BaseFilter):
    """ملف، صورة، اختبار، رابط، أو نص بأكثر من سطر. «هلو» لحالها لا."""

    async def __call__(self, message: Message) -> bool:
        text = message.text
        if text is None:
            return pack(message) is not None and not message.sticker
        return not text.startswith("/") and ("\n" in text.strip() or text.startswith(("http://", "https://")))


@router.message(StateFilter(None), Worth())
async def first(message: Message, state: FSMContext, bot: Bot, user) -> None:
    await state.set_state(Quick.choose)
    await state.set_data({"items": [pack(message)]})
    board.later(user["user_id"], lambda: ask_what(bot, user["user_id"], state))


@router.message(Quick.choose)
async def more(message: Message, state: FSMContext, bot: Bot, user) -> None:
    items = (await state.get_data())["items"]
    if (item := pack(message)) and len(items) < ROOM:
        await state.update_data(items=[*items, item])
    board.later(user["user_id"], lambda: ask_what(bot, user["user_id"], state))


async def ask_what(bot: Bot, user_id: int, state: FSMContext) -> None:
    if await state.get_state() != Quick.choose.state:
        return
    items = (await state.get_data())["items"]
    only_quiz = all(item["kind"] == "poll" for item in items)
    can_ask = all(can_read(item) for item in items)
    short = len(items) == 1 and items[0]["kind"] != "document"
    name = items[0]["name"] or clip(items[0]["text"], 40)
    text = f"📥 <b>وصلت</b>{': ' + esc(name) if len(items) == 1 and name else ''}"
    if len(items) > 1:
        text = f"📥 <b>وصلت {count(len(items), 'message')}</b>"
    await board.put(bot, user_id, f"{text}\n\nشنو أسوي بيها؟", kb(
        btn("📚 أحفظها محاضرة", "qk_lec") if not only_quiz else None,
        btn("❓ أحفظها أسئلة", "qk_q") if can_ask else None,
        btn("⭐ أخليها تحدي اليوم", "qk_day") if can_ask and short else None,
        btn("✖️ ولا شي", "qk_no")))


@router.callback_query(Quick.choose, F.data.in_({"qk_lec", "qk_q", "qk_day", "qk_no"}), flags={"keep": True})
async def chosen(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    items = (await state.get_data())["items"]
    if call.data == "qk_no":
        await state.clear()
        await show(call, "تمام، تركتها.")
    elif call.data == "qk_day":
        await call.message.delete()
        await state.set_state(daily.Daily.question)
        await state.set_data({"item": None})
        await daily.take(bot, user["user_id"], state, items[0])
    elif call.data == "qk_lec":
        await lectures.put(call, state, user["user_id"], items)
    else:
        await where.start(call, state, user["user_id"], items)
