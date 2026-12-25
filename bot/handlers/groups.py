"""المجموعة الدراسية بالبوت: إنشاء، انضمام بموافقة صاحبها، سشن إلها، وترتيب الربع."""

from urllib.parse import quote

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import clock, groups, people, rooms
from bot.broadcaster import in_background, send_paced
from bot.database import db
from bot.handlers.buddy import card
from bot.handlers.rooms import enter, share_screen
from bot.room_board import plan_text
from bot.ui import (
    HOME,
    RED,
    ask,
    back,
    btn,
    clip,
    count,
    duration,
    esc,
    kb,
    link,
    nick,
    notify,
    rtl,
    short_name,
    show,
    toast,
)

router = Router()

NAME_LENGTH = 40
TEAM_WAIT = 120  # ثانية: يلحگون الربع يدخلون
TELL_EVERY = 30 * 60  # خبر السشن للربع، مو أكثر من مرة كل نص ساعة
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
                   kb([btn("➕ مجموعة جديدة", "group_create"), btn("🔑 عندي كود", "group_join")],
                      back("partner_menu")))
        return
    members = await db.all(
        """SELECT u.user_id, u.full_name, u.first_name, u.total_points,
               (t.phase = 'study' OR EXISTS (SELECT 1 FROM room_people p JOIN rooms r ON r.id = p.room_id
                   WHERE p.user_id = u.user_id AND p.state = 'in' AND r.phase = 'study')) AS busy,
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
        name = nick(short_name(member["full_name"] or member["first_name"]))
        lines.append(f"{mark} {name}{' 📖' if member['busy'] else ''} · {count(member['total_points'] or 0, 'point')}")
    if len(members) > 10:
        lines.append(f"<i>وياهم {count(len(members) - 10, 'member')}</i>")
    running = await rooms.of_team(group["id"])
    me = await bot.me()
    url = f"https://t.me/{me.username}?start=g_{group['group_code']}"
    await show(event, rtl("\n".join(lines)), kb(
        btn("✅ أدخل السشن الشغّال", f"rp_in_{running['code']}") if running
        else btn("🚀 سشن للمجموعة", "gs_new"),
        link("📤 ادعي ربعك", f"https://t.me/share/url?url={quote(url)}&text={quote('انضم لمجموعتنا ببيت السادس 📚')}"),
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
                 kb([btn("✅ أقبله", f"gr_y_{request_id}"), btn("✖️ لا", f"gr_n_{request_id}", RED)]))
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
    await show(call, text, kb(btn("👥 المجموعة", "group_menu"), HOME))
    if result == "yes":
        await notify(bot, request["user_id"], f"🎉 صرت عضو بمجموعة «{esc(request['name'])}»!",
                     kb(btn("👥 شوف المجموعة", "group_menu")), effect="party")
    elif result == "no":
        await notify(bot, request["user_id"], f"صاحب مجموعة «{esc(request['name'])}» ما قبل الطلب هالمرة.")


@router.callback_query(F.data == "group_leave")
async def leave_check(call: CallbackQuery) -> None:
    await show(call, "🚪 <b>تطلع من المجموعة؟</b>\n\nحتى ترجع تحتاج موافقة صاحبها من جديد.",
               kb([btn("⬅️ لا، أبقى", "group_menu"), btn("إي، أطلع", "group_leave_yes", RED)]))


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
                     kb(btn("👥 المجموعات", "group_menu")))
    await screen(call, bot, user["user_id"])


# ---------------------------------------------------------------- سشن المجموعة

@router.callback_query(F.data == "gs_new")
async def choose_plan(call: CallbackQuery, bot: Bot, user) -> None:
    group = await groups.group_of(user["user_id"])
    if not group:
        await screen(call, bot, user["user_id"])
    elif running := await rooms.of_team(group["id"]):
        await enter(call, bot, running, user, clip(call.from_user.first_name, 20))
    else:
        cells = [btn(f"{icon} {work}/{rest} × {rounds}", f"gs_go_{work}_{rest}_{rounds}")
                 for icon, (work, rest, rounds) in zip("🍅📚🔥🧘", rooms.PLANS, strict=True)]
        await show(call, "🚀 <b>سشن للمجموعة</b>\n\nاختار الخطة: دقايق الدراسة / الاستراحة × عدد الجولات.\n"
                         "ربعك يوصلهم خبر، ويبدي وحده بعد دقيقتين.", kb(cells[:2], cells[2:], back("group_menu")))


@router.callback_query(F.data.regexp(r"^gs_go_\d+_\d+_\d+$"))
async def launch(call: CallbackQuery, bot: Bot, user) -> None:
    plan, user_id = tuple(int(part) for part in call.data.split("_")[2:]), user["user_id"]
    group = await groups.group_of(user_id)
    if not group or plan not in rooms.PLANS or await rooms.of_team(group["id"]):
        await choose_plan(call, bot, user)
        return
    told = await db.value("SELECT MAX(created_at) FROM rooms WHERE team_id = ?", group["id"], default=0)
    room = await rooms.create(user_id, group["name"], plan, "team", team_id=group["id"], wait_s=TEAM_WAIT)
    await rooms.join(room["id"], user_id, clip(call.from_user.first_name, 20))
    await share_screen(call, bot, await rooms.by_id(room["id"]), user_id, fresh=True)
    if clock.epoch() - told < TELL_EVERY:  # توهم وصلهم خبر عن سشن قبله: ما نزعجهم
        return
    others = [row["user_id"] for row in await db.all(
        """SELECT u.user_id FROM group_members m JOIN users u ON u.user_id = m.user_id
           WHERE m.group_id = ? AND u.user_id != ? AND u.is_blocked = 0 AND u.daily_alerts = 1""", group["id"], user_id)]
    text = (f"🔥 <b>سشن جماعي!</b>\n\n<b>{esc(short_name(user['full_name']))}</b> فتح سشن لـ «{esc(group['name'])}»: "
            f"{plan_text(*plan)}.\nيبدي بعد دقيقتين. تدخل؟")
    markup = kb(btn("🙋 أدخل السشن", f"rp_in_{room['code']}"))
    in_background(send_paced(bot, others, lambda uid: bot.send_message(uid, text, reply_markup=markup)))


@router.callback_query(F.data.regexp(r"^gs_(join_\d+|go_\d+_\d+)$"))
async def old_button(call: CallbackQuery, bot: Bot, user) -> None:
    """أزرار برسائل قبل التحديث."""
    await toast(call, "هالسشن خلص. ابدوا واحد جديد 👇", alert=True)
    await screen(call, bot, user["user_id"])
