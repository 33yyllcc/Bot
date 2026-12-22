"""الإذاعة: رسالة، معاينة، تأكيد، وتمشي بالخلفية."""

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import broadcaster
from bot.database import db
from bot.ui import GREEN, ask, back, btn, count, kb, show, toast

router = Router()


class Cast(StatesGroup):
    message = State()


@router.callback_query(F.data.in_({"broad_msg", "broad_fwd"}))
async def ask_message(call: CallbackQuery, state: FSMContext) -> None:
    kind = "forward" if call.data == "broad_fwd" else "copy"
    await state.set_data({"kind": kind})
    note = "توصل للطلاب مع اسم المصدر." if kind == "forward" else "توصل كأنها من البوت."
    await ask(call, state, Cast.message, f"📢 دز الرسالة اللي تريد تذيعها (نص، صورة، أي شي).\n<i>{note}</i>", "owner_panel")


@router.message(Cast.message)
async def preview(message: Message, state: FSMContext) -> None:
    kind = (await state.get_data())["kind"]
    await state.clear()
    people = await broadcaster.audience(kind)
    await message.reply(f"👆 هاي الرسالة. توصل لـ <b>{count(people, 'student')}</b>. أذيعها؟", reply_markup=kb(
        [back("owner_panel", "✖️ لا"), btn("📢 إي، ذيعها", f"cast_go_{kind}_{message.message_id}", GREEN)]))


@router.callback_query(F.data.regexp(r"^cast_go_(copy|forward)_\d+$"))
async def go(call: CallbackQuery, bot: Bot) -> None:
    _, _, kind, message_id = call.data.split("_")
    if await db.value("SELECT 1 FROM broadcasts WHERE by_id = ? AND message_id = ?", call.from_user.id, int(message_id)):
        await toast(call, "هاي الرسالة انذاعت")  # ضغطتين سريعات ما يدزونها مرتين
        return
    await show(call, "📢 بدت الإذاعة. تگدر تكمل شغلك، وأخبرك من تخلص.")
    await broadcaster.start(bot, kind, call.from_user.id, message_id=int(message_id))


@router.callback_query(F.data.regexp(r"^cast_stop_\d+$"))
async def stop(call: CallbackQuery) -> None:
    done = await broadcaster.cancel(int(call.data.rsplit("_", 1)[1]))
    await toast(call, "⏹ توگف بعد هالدفعة" if done else "خلصت أصلاً")
