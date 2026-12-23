"""الكادر: أدمن يدير المحتوى، ومالك يدير كلشي. رتبة المالك ينطيها المؤسس بس."""

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import commands, people
from bot.config import config
from bot.database import db
from bot.ui import RED, ask, back, btn, esc, kb, notify, short_name, show, toast

router = Router()


class Staff(StatesGroup):
    target = State()
    role = State()


@router.callback_query(F.data == "staff_menu")
async def menu(call: CallbackQuery) -> None:
    rows = await db.all(
        """SELECT s.user_id, s.role, u.full_name, u.first_name FROM staff s LEFT JOIN users u ON u.user_id = s.user_id
           WHERE s.user_id != ? ORDER BY s.role DESC, s.add_date""", config.founder_id)
    lines = ["👥 <b>الكادر</b>", "", "🛠 <b>أدمن</b>: المحاضرات، الأسئلة، تحدي اليوم، والأزرار.",
             "👑 <b>مالك</b>: كلشي، ومنها الإذاعة والنسخ الاحتياطي."]
    if rows:
        lines += ["", "اضغط على الشخص حتى تشيله 👇"]
    await show(call, "\n".join(lines), kb(
        *[btn(f"{people.ROLE_NAMES[row['role']]} {short_name(row['full_name'] or row['first_name'], str(row['user_id']))}",
              f"del_staff_{row['user_id']}") for row in rows if row["role"] in people.ROLE_NAMES],
        btn("➕ أضف شخص", "owner_add_admin"), back("owner_panel")))


@router.callback_query(F.data == "owner_add_admin")
async def ask_target(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Staff.target, "👤 دز يوزر الشخص (مثل <code>@ali</code>) أو الآيدي مالته.\n"
                                         "<i>لازم يكون مسجل بالبوت.</i>", "staff_menu")


@router.message(Staff.target, F.text)
async def got_target(message: Message, state: FSMContext, role) -> None:
    person = await people.find(message.text)
    if not person:
        await message.answer("⚠️ ما لگيته مسجل بالبوت. خليه يدز /start ويسجل، وبعدها ضيفه.")
        return
    if person["user_id"] in (config.founder_id, message.from_user.id):
        await message.answer("⚠️ هذا الحساب ما تتغير رتبته.")
        return
    await state.set_state(Staff.role)
    await state.set_data({"target": person["user_id"], "name": person["full_name"]})
    await message.answer(f"شنو رتبة <b>{esc(person['full_name'])}</b>؟", reply_markup=kb(
        btn("🛠 أدمن", "role_admin"), btn("👑 مالك", "role_owner", RED) if role == people.FOUNDER else None,
        back("staff_menu", "✖️ إلغاء")))


@router.callback_query(Staff.role, F.data.in_({"role_admin", "role_owner"}), flags={"keep": True})
async def give(call: CallbackQuery, state: FSMContext, bot: Bot, role) -> None:
    data, chosen = await state.get_data(), call.data[5:]
    await state.clear()
    current = await people.role_of(data["target"])
    if role != people.FOUNDER and people.OWNER in (chosen, current):
        await toast(call, "رتبة المالك بيد المؤسس بس", alert=True)
        return
    await db.run("INSERT OR REPLACE INTO staff (user_id, role, added_by) VALUES (?, ?, ?)",
                 data["target"], chosen, call.from_user.id)
    await db.run("UPDATE users SET banned = 0, is_blocked = 0 WHERE user_id = ? AND banned = 1", data["target"])
    await toast(call, "✅ تم")
    await menu(call)
    await commands.for_person(bot, data["target"], staff=True)
    await notify(bot, data["target"], f"🎉 صارت رتبتك بالبوت: <b>{people.ROLE_NAMES[chosen]}</b>\n"
                 "دز /add حتى تضيف محاضرات وأسئلة، أو دز الملف مباشرة وأنا أسألك وين أحطه.")


@router.callback_query(F.data.regexp(r"^del_staff_\d+$"))
async def remove_check(call: CallbackQuery) -> None:
    user_id = int(call.data.rsplit("_", 1)[1])
    person = await people.get(user_id)
    name = esc(person["full_name"] or person["first_name"]) if person else user_id
    await show(call, f"تشيل <b>{name}</b> من الكادر؟",
               kb([back("staff_menu", "⬅️ لا"), btn("إي، شيله", f"drop_staff_{user_id}", RED)]))


@router.callback_query(F.data.regexp(r"^drop_staff_\d+$"))
async def remove(call: CallbackQuery, bot: Bot, role) -> None:
    user_id = int(call.data.rsplit("_", 1)[1])
    if await people.role_of(user_id) == people.OWNER and role != people.FOUNDER:
        await toast(call, "المالك يشيله المؤسس بس", alert=True)
        return
    await db.run("DELETE FROM staff WHERE user_id = ?", user_id)
    await toast(call, "✅ انشال")
    await menu(call)
    await commands.for_person(bot, user_id, staff=False)
