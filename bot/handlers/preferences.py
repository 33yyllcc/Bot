"""الإعدادات: الاسم، المواليد، الحلم، التنبيهات، الخصوصية، وحذف الحساب."""

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import birth, people, points
from bot.database import db
from bot.handlers.start import BAD_DATE, BAD_NAME
from bot.ui import FIRE, HOME, RED, ask, back, btn, clip, kb, person_name, react, show, toast

router = Router()

SWITCHES = {"tough": "tough_mode", "lead": "show_in_leaderboard", "alert": "daily_alerts"}


class Edit(StatesGroup):
    name = State()
    born = State()
    dream = State()


async def screen(event, user_id: int) -> None:
    await points.visit(user_id, "settings")
    user = await people.get(user_id)

    def state(column: str) -> str:
        return "شغّال ✅" if user[column] else "طافي ⬜️"

    await show(event, "⚙️ <b>الإعدادات</b>\n\n"
                      "🔔 <b>التنبيهات</b>: رسالة الصبح، تحدي اليوم، وسشنات مجموعتك.\n"
                      "😠 <b>وضع الرزالة</b>: البوت يرزلك إذا غلطت أو غبت.\n"
                      "🏆 <b>لوحة الأوائل</b>: يبين أول اسمين بس، بدون حسابك.", kb(
        btn(f"🔔 التنبيهات: {state('daily_alerts')}", "tog_alert"),
        btn(f"😠 وضع الرزالة: {state('tough_mode')}", "tog_tough"),
        btn(f"🏆 ظهوري بالأوائل: {state('show_in_leaderboard')}", "tog_lead"),
        [btn("✏️ الاسم", "set_edit_name"), btn("🎂 المواليد", "set_edit_dob")],
        btn("🎯 كلية أحلامي", "set_edit_dream"), btn("🗑 احذف حسابي", "forget_me", RED), HOME))


@router.callback_query(F.data == "settings_menu")
async def menu(call: CallbackQuery, user) -> None:
    await screen(call, user["user_id"])


@router.callback_query(F.data.in_({f"tog_{key}" for key in SWITCHES}))
async def switch(call: CallbackQuery, bot: Bot, user) -> None:
    column = SWITCHES[call.data[4:]]
    await db.run(f"UPDATE users SET {column} = 1 - COALESCE({column}, 0) WHERE user_id = ?", user["user_id"])
    await screen(call, user["user_id"])
    if column == "daily_alerts" and not user["daily_alerts"]:
        await points.celebrate(bot, user["user_id"], "a19")


@router.callback_query(F.data == "set_edit_name")
async def ask_name(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Edit.name, "✏️ اكتب اسمك الثلاثي.", "settings_menu")


@router.message(Edit.name, F.text)
async def got_name(message: Message, state: FSMContext, user) -> None:
    name = person_name(message.text)
    if not name:
        await message.answer(BAD_NAME)
        return
    await save(message, state, user["user_id"], "full_name", name)


@router.callback_query(F.data == "set_edit_dob")
async def ask_birth(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Edit.born, "🎂 اكتب مواليدك شلون ما تريد: اليوم والشهر والسنة.\n"
              "مثال: <code>15/8/2008</code>", "settings_menu")


@router.message(Edit.born, F.text)
async def got_birth(message: Message, state: FSMContext, user) -> None:
    born = birth.read(message.text)
    if not born:
        await message.answer(BAD_DATE)
        return
    await save(message, state, user["user_id"], "dob", born.isoformat(), f"✅ مواليدك: <b>{birth.said(born)}</b>")


@router.callback_query(F.data == "set_edit_dream")
async def ask_dream(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Edit.dream, "🎯 شنو كلية أحلامك؟\nمثال: <i>طب جامعة بغداد</i>", "settings_menu")


@router.message(Edit.dream, F.text)
async def got_dream(message: Message, state: FSMContext, bot: Bot, user) -> None:
    await react(message, FIRE)
    await save(message, state, user["user_id"], "dream_college", clip(message.text, 60))
    await points.celebrate(bot, user["user_id"])


async def save(message: Message, state: FSMContext, user_id: int, column: str, value: str,
               done: str = "✅ انحفظ.") -> None:
    assert column in ("full_name", "dob", "dream_college")
    await db.run(f"UPDATE users SET {column} = ? WHERE user_id = ?", value, user_id)
    await state.clear()
    await message.answer(done)
    await screen(message, user_id)


@router.callback_query(F.data == "forget_me")
async def forget_check(call: CallbackQuery) -> None:
    await show(call, "🗑 <b>تحذف حسابك؟</b>\n\nينمسح كلشي نهائياً: اسمك، مواليدك، درجاتك، نقاطك، أوسمتك، "
                     "مهامك وكبسولاتك. ما نگدر نرجعها بعدين.",
               kb(back("settings_menu", "⬅️ لا، خليه"), btn("إي، احذف كلشي", "forget_me_yes", RED)))


@router.callback_query(F.data == "forget_me_yes")
async def forget(call: CallbackQuery, user, role) -> None:
    if role == people.FOUNDER:
        await toast(call, "حساب المؤسس ما ينحذف من هنا", alert=True)
        return
    await people.forget(user["user_id"])
    await show(call, "✅ انحذف حسابك وكل بياناتك.\n\nإذا غيرت رأيك دز /start. الله يوفقك 🤍")
