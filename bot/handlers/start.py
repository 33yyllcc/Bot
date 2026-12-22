"""الدخول: ترحيب، تسجيل، فحص اشتراك، وروابط الدعوة."""

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import clock, invites, membership, people, points, screens
from bot.database import db
from bot.ui import GREEN, SHAKE, age_on, btn, date_in, esc, kb, person_name, react, short_name, show, toast

router = Router()

AGES = (10, 70)
BAD_NAME = "⚠️ اكتب اسمك من كلمتين إلى خمس، حروف بس.\nمثال: <i>علي حسين كريم</i>"
BAD_DATE = "⚠️ التاريخ مو واضح. اكتبه يوم/شهر/سنة، مثال: <code>15/08/2008</code>"


class Register(StatesGroup):
    name = State()
    born = State()
    board = State()


def birth_date(text: str):
    born = date_in(text)
    return born if born and AGES[0] <= age_on(born, clock.today()) <= AGES[1] else None


async def enter(event, bot: Bot, user, role: str | None, effect: str | None = None, checked: bool = False) -> None:
    """بعد التسجيل: الاشتراك، ثم القائمة، ثم الدعوة إذا جاي من رابط."""
    if not role and not checked and (missing := await membership.missing(bot, user["user_id"], fresh=True)):
        await screens.join(event, missing)
        return
    await screens.home(event, user, role, effect)
    await after_entry(bot, user)


async def after_entry(bot: Bot, user) -> None:
    """بعد ما يدخل: أوسمته الجديدة، ودعوته إذا جاي من رابط شريك أو مجموعة. (اللي واگف على شاشة الاشتراك ينتظر.)"""
    await points.celebrate(bot, user["user_id"])
    await invites.settle(bot, user)
    if user["pending_link"]:
        await db.run("UPDATE users SET pending_link = NULL WHERE user_id = ?", user["user_id"])
        await open_link(bot, user["user_id"], user["pending_link"])


async def open_link(bot: Bot, user_id: int, payload: str) -> None:
    from bot.handlers import buddy, groups, invite  # هنا حتى ما يصير استيراد دائري

    kind, _, code = payload.partition("_")
    if kind == "b":
        await buddy.open_invite(bot, user_id, code)
    elif kind == "g":
        await groups.request_join(bot, user_id, code)
    elif kind == "q":
        await invite.open_dare(bot, user_id, code)
    elif kind == "d":
        await invite.open_daily(bot, user_id, code)


@router.message(CommandStart())
async def start(message: Message, command: CommandObject, state: FSMContext, bot: Bot, user, role) -> None:
    await state.clear()
    payload = (command.args or "")[:40]
    await invites.remember(user, payload)
    if payload[:2] in ("b_", "g_", "q_", "d_"):
        await db.run("UPDATE users SET pending_link = ? WHERE user_id = ?", payload, user["user_id"])
    user = await people.get(user["user_id"])
    if user["is_registered"]:
        await enter(message, bot, user, role)
    else:
        await screens.welcome(message, user)


@router.message(Command("menu", "cancel"))
async def menu(message: Message, state: FSMContext, user, role) -> None:
    await state.clear()
    await screens.home(message, user, role)


@router.callback_query(F.data == "start_journey")
async def begin(call: CallbackQuery, state: FSMContext, bot: Bot, user, role) -> None:
    if user["is_registered"]:
        await enter(call, bot, user, role)
        return
    await state.set_state(Register.name)
    await show(call, "✍️ <b>نتعرف؟</b> (1 من 3)\n\nاكتب اسمك الثلاثي.\nمثال: <i>علي حسين كريم</i>")


@router.message(Register.name, F.text)
async def got_name(message: Message, state: FSMContext) -> None:
    name = person_name(message.text)
    if not name:
        await message.answer(BAD_NAME)
        return
    await react(message, SHAKE)
    await state.update_data(name=name)
    await state.set_state(Register.born)
    await message.answer(
        f"هلا <b>{esc(short_name(name))}</b> 👋 (2 من 3)\n\n"
        "شوكت مواليدك؟ اكتبها يوم/شهر/سنة، مثال: <code>15/08/2008</code>")


@router.message(Register.born, F.text)
async def got_birth(message: Message, state: FSMContext) -> None:
    born = birth_date(message.text)
    if not born:
        await message.answer(BAD_DATE)
        return
    await state.update_data(born=born.isoformat())
    await state.set_state(Register.board)
    name = short_name((await state.get_data())["name"])
    await message.answer(
        f"🏆 <b>آخر سؤال</b> (3 من 3)\n\nتريد اسمك يطلع بلوحة الأوائل إذا نافست؟\n"
        f"راح يبين للطلاب: <b>{esc(name)}</b> بس، بدون حسابك ولا مواليدك.\n"
        "<i>تگدر تغيرها أي وقت من الإعدادات.</i>",
        reply_markup=kb([btn("✅ إي، بيّنه", "reg_show_1", GREEN), btn("🙈 لا، اخفيه", "reg_show_0")]))


@router.callback_query(Register.board, F.data.startswith("reg_show_"), flags={"keep": True})
async def finish(call: CallbackQuery, state: FSMContext, bot: Bot, user, role) -> None:
    data = await state.get_data()
    await state.clear()
    await db.run(
        "UPDATE users SET full_name = ?, dob = ?, show_in_leaderboard = ?, is_registered = 1 WHERE user_id = ?",
        data["name"], data["born"], int(call.data.endswith("1")), user["user_id"])
    user, _ = await people.check_in(await people.get(user["user_id"]))
    await toast(call, "🎉 تم التسجيل!")
    await enter(call, bot, user, role, effect="party")


@router.callback_query(F.data == "verify_final")
async def verify(call: CallbackQuery, bot: Bot, user, role) -> None:
    if not user["is_registered"] and not role:
        await screens.welcome(call, user)
        return
    left = [] if role else await membership.missing(bot, user["user_id"], fresh=True)
    if left:
        names = "، ".join(channel["title"] or "القناة" for channel in left)
        await toast(call, f"⚠️ بعدك ما مشترك بـ: {names}", alert=True)
        await screens.join(call, left)  # تبقى بالشاشة القنوات الباقية بس
        return
    await toast(call, "✅ تمام، نورت!")
    await enter(call, bot, user, role, effect="heart", checked=True)

