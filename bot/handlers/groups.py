"""المجموعة الدراسية: إنشاء، انضمام بموافقة صاحبها، سشن جماعي، وترتيب الربع."""

from urllib.parse import quote

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import clock, groups, people, study
from bot.broadcaster import in_background, send_paced
from bot.database import db
from bot.handlers.buddy import card
from bot.ui import BLUE, GREEN, HOME, RED, ask, back, btn, count, duration, esc, kb, link, notify, short_name, show, toast

router = Router()

NAME_LENGTH = 40
JOIN_REPLIES = {
    "missing": "الكود غلط. تأكد منه ويه صديقك.",
    "inside": "إنت أصلاً بهالمجموعة.",
    "busy": "إنت بمجموعة ثانية. اطلع منها أول وبعدها انضم.",
    "full": f"المجموعة ممتلئة ({groups.MAX_MEMBERS} عضو).",
    "waiting": "طلبك واصل لصاحب المجموعة، وبعده ما جاوب.",
    "limit": "خلصت طلبات اليوم. جرب باچر.",
}


class Group(StatesGroup):
    name = State()
    code = State()
    rename = State()


@router.callback_query(F.data == "group_menu")
async def menu(call: CallbackQuery, bot: Bot, user) -> None:
    await screen(call, bot, user["user_id"])


async def screen(event, bot: Bot, user_id: int) -> None:
    group = await groups.group_of(user_id)
    if not group:
        await show(event, "👥 <b>المجموعة الدراسية</b>\n\nسوّي مجموعة لربعك، تبدون سشن سوا وتتنافسون بالنقاط.",
                   kb([btn("➕ مجموعة جديدة", "group_create", GREEN), btn("🔑 عندي كود", "group_join", BLUE)],
                      back("partner_menu")))
        return
    members = await db.all(
        """SELECT u.user_id, u.full_name, u.first_name, u.total_points, (t.phase = 'study') AS busy,
               COALESCE((SELECT SUM(minutes_studied) FROM study_history h
                         WHERE h.user_id = u.user_id AND h.session_date >= ?), 0) AS week
           FROM group_members m JOIN users u ON u.user_id = m.user_id
           LEFT JOIN study_timers t ON t.user_id = u.user_id
           WHERE m.group_id = ? ORDER BY u.total_points DESC, week DESC""", clock.day(-6), group["id"])
    owner = group["creator_id"] == user_id
    medals = ("🥇", "🥈", "🥉")
    lines = [f"👥 <b>{esc(group['name'])}</b>", f"🔑 الكود: <code>{esc(group['group_code'])}</code>", "",
             f"⭐ {count(sum(m['total_points'] or 0 for m in members), 'point')}   "
             f"⏱ {duration(sum(m['week'] for m in members))} هالأسبوع", ""]
    for place, member in enumerate(members[:10]):
        mark = medals[place] if place < 3 else f"{place + 1}."
        name = esc(short_name(member["full_name"] or member["first_name"]))
        lines.append(f"{mark} {name}{' 📖' if member['busy'] else ''} · {count(member['total_points'] or 0, 'point')}")
    if len(members) > 10:
        lines.append(f"<i>وياهم {count(len(members) - 10, 'member')}</i>")
    running = await study.running_group(group["id"])
    me = await bot.me()
    url = f"https://t.me/{me.username}?start=g_{group['group_code']}"
    await show(event, "\n".join(lines), kb(
        btn("✅ أنضم للسشن الشغّالة", f"gs_join_{running['id']}", GREEN) if running
        else btn("🚀 سشن جماعي", "gs_new", GREEN),
        link("📤 ادعي ربعك", f"https://t.me/share/url?url={quote(url)}&text={quote('انضم لمجموعتنا ببيت السادس 📚')}", BLUE),
        [btn("👤 الأعضاء", "group_people"), btn("✏️ الاسم", "group_rename") if owner else None],
        btn("🚪 أطلع من المجموعة", "group_leave", RED), back("partner_menu")))


def group_name(text: str) -> str | None:
    name = " ".join(text.split())
    return name if 2 <= len(name) <= NAME_LENGTH else None


@router.callback_query(F.data == "group_create")
async def ask_name(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Group.name, "✍️ شنو اسم المجموعة؟ (لحد 40 حرف)", "group_menu")


@router.message(Group.name, F.text)
async def create(message: Message, state: FSMContext, bot: Bot, user) -> None:
    name = group_name(message.text)
    if not name:
        await message.answer("⚠️ الاسم لازم بين حرفين و40 حرف.")
        return
    await state.clear()
    if not await groups.create(user["user_id"], name):
        await message.answer("⚠️ إنت بمجموعة أصلاً. اطلع منها أول.", reply_markup=kb(back("group_menu")))
        return
    await screen(message, bot, user["user_id"])


@router.callback_query(F.data == "group_rename")
async def ask_rename(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Group.rename, "✏️ شنو الاسم الجديد؟", "group_menu")


@router.message(Group.rename, F.text)
async def rename(message: Message, state: FSMContext, bot: Bot, user) -> None:
    name = group_name(message.text)
    if not name:
        await message.answer("⚠️ الاسم لازم بين حرفين و40 حرف.")
        return
    await state.clear()
    group = await groups.group_of(user["user_id"])
    if group:
        await db.run("UPDATE study_groups SET name = ? WHERE id = ? AND creator_id = ?",
                     name, group["id"], user["user_id"])
    await screen(message, bot, user["user_id"])


@router.callback_query(F.data == "group_join")
async def ask_code(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Group.code, "🔑 اكتب كود المجموعة (6 حروف وأرقام).", "group_menu")


@router.message(Group.code, F.text)
async def got_code(message: Message, state: FSMContext, bot: Bot, user) -> None:
    if await request_join(bot, user["user_id"], message.text):
        await state.clear()


async def request_join(bot: Bot, user_id: int, code: str) -> bool:
    result, request_id, group = await groups.ask_to_join(user_id, code)
    if result != "sent":
        await notify(bot, user_id, f"⚠️ {JOIN_REPLIES[result]}", kb(back("group_menu")))
        return result != "missing"
    user = await people.get(user_id)
    await notify(bot, group["creator_id"],
                 f"🔔 <b>طلب انضمام</b>\n\n<b>{esc(user['full_name'])}</b> يريد ينضم لـ «{esc(group['name'])}».",
                 kb([btn("✅ أقبله", f"gr_y_{request_id}", GREEN), btn("✖️ لا", f"gr_n_{request_id}", RED)]))
    await notify(bot, user_id, f"✅ انرسل طلبك لصاحب «{esc(group['name'])}». أخبرك أول ما يوافق.", kb(HOME))
    return True


@router.callback_query(F.data.regexp(r"^gr_[yn]_\d+$"))
async def respond(call: CallbackQuery, bot: Bot, user) -> None:
    _, choice, request_id = call.data.split("_")
    result, request = await groups.answer_join(user["user_id"], int(request_id), choice == "y")
    text = {
        "denied": "هالطلب مو إلك.", "old": "هالطلب متجاوب قبل.", "busy": "صار بمجموعة ثانية.",
        "full": "مجموعتك ممتلئة. شيل عضو وارجع اضغط.", "yes": "✅ انضم لمجموعتك.", "no": "تمام، رفضت الطلب.",
    }[result]
    if result == "full":
        await toast(call, text, alert=True)
        return
    await show(call, text, kb(btn("👥 المجموعة", "group_menu", BLUE), HOME))
    if result == "yes":
        await notify(bot, request["user_id"], f"🎉 صرت عضو بمجموعة «{esc(request['name'])}»!",
                     kb(btn("👥 شوف المجموعة", "group_menu", BLUE)), effect="party")
    elif result == "no":
        await notify(bot, request["user_id"], f"صاحب مجموعة «{esc(request['name'])}» ما قبل الطلب هالمرة.")


@router.callback_query(F.data == "group_leave")
async def leave_check(call: CallbackQuery) -> None:
    await show(call, "🚪 <b>تطلع من المجموعة؟</b>\n\nحتى ترجع تحتاج موافقة صاحبها من جديد.",
               kb([btn("⬅️ لا، أبقى", "group_menu", BLUE), btn("إي، أطلع", "group_leave_yes", RED)]))


@router.callback_query(F.data == "group_leave_yes")
async def leave(call: CallbackQuery, bot: Bot, user) -> None:
    await groups.leave(user["user_id"])
    await toast(call, "طلعت من المجموعة")
    await screen(call, bot, user["user_id"])


# ---------------------------------------------------------------- الأعضاء

@router.callback_query(F.data == "group_people")
async def members(call: CallbackQuery, bot: Bot, user) -> None:
    group = await groups.group_of(user["user_id"])
    if not group:
        await screen(call, bot, user["user_id"])
        return
    rows = await db.all(
        """SELECT u.user_id, u.full_name, u.first_name FROM group_members m JOIN users u ON u.user_id = m.user_id
           WHERE m.group_id = ? ORDER BY u.total_points DESC""", group["id"])
    cells = [btn(f"👤 {short_name(row['full_name'] or row['first_name'])}", f"g_view_mem_{row['user_id']}") for row in rows]
    await show(call, f"👤 <b>أعضاء {esc(group['name'])}</b>",
               kb(*[cells[i:i + 2] for i in range(0, len(cells), 2)], back("group_menu")))


@router.callback_query(F.data.regexp(r"^g_view_mem_\d+$"))
async def member(call: CallbackQuery, bot: Bot, user) -> None:
    """بطاقة العضو لربعه بنفس المجموعة بس."""
    member_id = int(call.data.rsplit("_", 1)[1])
    group = await groups.group_of(user["user_id"])
    person = await people.get(member_id)
    if not group or not person or not await groups.is_member(group["id"], member_id):
        await toast(call, "هالشخص مو بمجموعتك", alert=True)
        return
    can_remove = group["creator_id"] == user["user_id"] and member_id != user["user_id"]
    await show(call, await card(person, "👤"), kb(
        btn("🚫 أشيله من المجموعة", f"g_out_{member_id}", RED) if can_remove else None, back("group_people")))


@router.callback_query(F.data.regexp(r"^g_out_\d+$"))
async def remove(call: CallbackQuery, bot: Bot, user) -> None:
    member_id = int(call.data.rsplit("_", 1)[1])
    if await groups.remove_member(user["user_id"], member_id):
        await toast(call, "انشال من المجموعة")
        await notify(bot, member_id, "طلعت من المجموعة الدراسية. تگدر تنضم لغيرها أو تسوي وحدة.",
                     kb(btn("👥 المجموعات", "group_menu", BLUE)))
    await screen(call, bot, user["user_id"])


# ---------------------------------------------------------------- السشن الجماعي

@router.callback_query(F.data == "gs_new")
async def choose_plan(call: CallbackQuery) -> None:
    await show(call, "🚀 <b>سشن جماعي</b>\n\nاختار الوقت، وربعك يوصلهم إشعار ينضمون.",
               kb([btn(f"{work}/{rest}", f"gs_go_{work}_{rest}", GREEN) for work, rest in study.PRESETS],
                  back("group_menu")))


@router.callback_query(F.data.regexp(r"^gs_go_\d+_\d+$"))
async def launch(call: CallbackQuery, bot: Bot, user) -> None:
    work, rest = (int(part) for part in call.data.split("_")[2:])
    group = await groups.group_of(user["user_id"])
    if not group or (work, rest) not in study.PRESETS:
        await screen(call, bot, user["user_id"])
        return
    session_id = await study.start_group(group["id"], user["user_id"], work, rest)
    if not session_id:
        await toast(call, "أكو سشن قريبة. انضم إلها أو انتظر شوية.", alert=True)
        await screen(call, bot, user["user_id"])
        return
    await show(call, f"🚀 <b>بدت السشن الجماعية!</b>\n\n📖 {count(work, 'minute')} دراسة، وبعدها "
                     f"{count(rest, 'minute')} ريست.\nوصل خبر لربعك.",
               kb(btn("⏳ شگد باقي؟", "timer_menu", BLUE), HOME))
    others = [row["user_id"] for row in await db.all(
        """SELECT u.user_id FROM group_members m JOIN users u ON u.user_id = m.user_id
           WHERE m.group_id = ? AND u.user_id != ? AND u.is_blocked = 0 AND u.daily_alerts = 1""",
        group["id"], user["user_id"])]
    text = (f"🔥 <b>سشن جماعي!</b>\n\n<b>{esc(short_name(user['full_name']))}</b> بدا يدرس "
            f"{count(work, 'minute')}. تنضم؟")
    markup = kb(btn("✅ أنضم", f"gs_join_{session_id}", GREEN))
    in_background(send_paced(bot, others, lambda user_id: bot.send_message(user_id, text, reply_markup=markup)))


@router.callback_query(F.data.regexp(r"^gs_join_\d+$"))
async def join_session(call: CallbackQuery, user) -> None:
    session = await study.join_group(int(call.data.rsplit("_", 1)[1]), user["user_id"])
    if not session:
        await toast(call, "خلصت هالسشن. ابدي وحدة جديدة.", alert=True)
        return
    left = (session["ends_at"] - clock.epoch()) // 60 + 1
    await show(call, f"🚀 <b>انضميت!</b>\n\nتخلصون سوا بعد {count(left, 'minute')}. ركّز ولا تخذل ربعك.",
               kb(btn("⏳ شگد باقي؟", "timer_menu", BLUE), HOME))
