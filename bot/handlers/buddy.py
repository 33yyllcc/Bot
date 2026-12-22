"""الشريك الدراسي: طلب، موافقة، وملف مشترك."""

from datetime import date
from urllib.parse import quote

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import clock, groups, people, points
from bot.database import db
from bot.ui import (
    BLUE,
    GREEN,
    HOME,
    RED,
    age_on,
    ask,
    back,
    btn,
    count,
    duration,
    esc,
    kb,
    link,
    notify,
    short_name,
    show,
    toast,
)

router = Router()

REPLIES = {
    "self": "ما تگدر تصير شريك نفسك 🙂",
    "already": "هو أصلاً شريكك.",
    "waiting": "طلبك عنده، وبعده ما جاوب.",
    "refused": "رفض طلبك قبل. تگدر تجرب بعد أسبوع.",
    "limit": "خلصت طلبات اليوم. جرب باچر.",
}


class Buddy(StatesGroup):
    target = State()


async def share_button(bot: Bot, user_id: int):
    me = await bot.me()
    url = f"https://t.me/{me.username}?start=b_{await people.invite_code(user_id)}"
    return link("📤 دز دعوة لصديقك", f"https://t.me/share/url?url={quote(url)}&text={quote('تعال ندرس سوا ببيت السادس 📚')}",
                GREEN)


@router.callback_query(F.data == "partner_menu")
async def partners(call: CallbackQuery, user) -> None:
    await points.visit(user["user_id"], "partner")
    buddy = user["study_buddy_id"] and await people.get(user["study_buddy_id"])
    group = await groups.group_of(user["user_id"])
    text = ("🤝 <b>الدراسة ويه الربع أحلى</b>\n\n"
            f"🧑‍🤝‍🧑 شريكك: <b>{esc(short_name(buddy['full_name'])) if buddy else 'ماكو بعد'}</b>\n"
            f"👥 مجموعتك: <b>{esc(group['name']) if group else 'ماكو بعد'}</b>")
    await show(call, text, kb([btn("🧑‍🤝‍🧑 الشريك", "buddy_menu", BLUE), btn("👥 المجموعة", "group_menu", BLUE)],
                              btn("🎁 ادعُ ربعك واكسب نقاط", "invite_menu", GREEN), HOME))


@router.callback_query(F.data == "buddy_menu")
async def menu(call: CallbackQuery, bot: Bot, user) -> None:
    await screen(call, bot, user["user_id"])


async def study_total(user_id: int) -> int:
    return await db.value("SELECT SUM(minutes_studied) FROM study_history WHERE user_id = ?", user_id, default=0)


async def card(user, title: str) -> str:
    """بطاقة طالب مثل ما يشوفها شريكه أو ربعه بالمجموعة."""
    badges = await db.value("SELECT COUNT(*) FROM user_achievements WHERE user_id = ?", user["user_id"])
    lines = [f"{title}: <b>{esc(user['full_name'])}</b>", ""]
    if user["dob"]:
        lines.append(f"🎂 {age_on(date.fromisoformat(user['dob']), clock.today())} سنة")
    lines += [f"🛡 الحلم: {esc(user['dream_college'] or 'بعده ما حدده')}",
              f"🔥 الستريك: {count(user['current_streak'] or 0, 'day')}",
              f"⏱ درس: {duration(await study_total(user['user_id']))}",
              f"⭐ {count(user['total_points'] or 0, 'point')}   🏅 {count(badges, 'badge')}"]
    return "\n".join(lines)


async def screen(event, bot: Bot, user_id: int) -> None:
    user = await people.get(user_id)
    buddy = user["study_buddy_id"] and await people.get(user["study_buddy_id"])
    if not buddy:
        await show(event, "🧑‍🤝‍🧑 <b>الشريك الدراسي</b>\n\nشريك واحد تتابعون بعض: ستريكه، دراسته، ونقاطه.\n"
                          "دز الدعوة لصديقك، أو ابحث عنه إذا هو مسجل بالبوت.",
                   kb(await share_button(bot, user_id), btn("🔎 أبحث باليوزر أو الآيدي", "buddy_add", BLUE),
                      back("partner_menu")))
        return
    await show(event, await card(buddy, "🤝 شريكك"), kb(
        btn("📣 شجّعه", "buddy_cheer", GREEN),
        [btn("🔄 غيّر الشريك", "buddy_add"), btn("💔 فك الشراكة", "buddy_remove", RED)], back("partner_menu")))


@router.callback_query(F.data == "buddy_add")
async def ask_target(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Buddy.target,
              "🔎 دز يوزر صديقك (مثل <code>@ali</code>) أو الآيدي مالته.\n<i>لازم يكون مسجل بالبوت.</i>", "buddy_menu")


@router.message(Buddy.target, F.text)
async def got_target(message: Message, state: FSMContext, bot: Bot, user) -> None:
    target = await people.find(message.text)
    if not target:
        await message.answer("ما لگيته مسجل بالبوت. تأكد من اليوزر، أو دزله رابط الدعوة.",
                             reply_markup=kb(await share_button(bot, user["user_id"]), back("buddy_menu", "✖️ إلغاء")))
        return
    await state.clear()
    result, request_id = await groups.ask_buddy(user["user_id"], target["user_id"])
    if result != "sent":
        await message.answer(f"⚠️ {REPLIES[result]}", reply_markup=kb(back("buddy_menu")))
        return
    delivered = await notify(bot, target["user_id"],
                             f"🤝 <b>طلب شراكة</b>\n\n<b>{esc(short_name(user['full_name']))}</b> يريد يصير شريكك "
                             "الدراسي، وتشوفون تقدم بعض.\n" + await _warning(target["user_id"]),
                             kb([btn("✅ موافق", f"br_y_{request_id}", GREEN), btn("✖️ لا", f"br_n_{request_id}", RED)]))
    await message.answer("✅ انرسل الطلب. أخبرك أول ما يجاوب." if delivered else "⚠️ ما وصله الطلب، يمكن حاظر البوت.",
                         reply_markup=kb(back("buddy_menu")))


async def _warning(user_id: int) -> str:
    buddy = await db.value(
        "SELECT b.full_name FROM users u JOIN users b ON b.user_id = u.study_buddy_id WHERE u.user_id = ?", user_id)
    return f"\n⚠️ إذا وافقت تنفك شراكتك ويه <b>{esc(short_name(buddy))}</b>." if buddy else ""


async def _tell_old(bot: Bot, old: list[int]) -> None:
    for user_id in old:
        await notify(bot, user_id, "💔 شريكك الدراسي صار ويه شخص ثاني. دورلك شريك جديد؟",
                     kb(btn("🤝 شريك جديد", "buddy_menu", BLUE)))


@router.callback_query(F.data.regexp(r"^br_[yn]_\d+$"))
async def respond(call: CallbackQuery, bot: Bot, user) -> None:
    _, choice, request_id = call.data.split("_")
    result, sender, old = await groups.answer_buddy(user["user_id"], int(request_id), choice == "y")
    if result == "old":
        await show(call, "هالطلب منتهي.", kb(HOME))
        return
    if result == "no":
        await show(call, "تمام، رفضت الطلب.", kb(HOME))
        await notify(bot, sender, f"صديقك {esc(short_name(user['full_name']))} ما گدر يقبل طلب الشراكة هسه.")
        return
    await _paired(call, bot, user, sender, old)


async def _paired(event, bot: Bot, user, other_id: int, old: list[int]) -> None:
    await show(event, "🎉 <b>صرتوا شركاء!</b> يلا نشوف منو يسبق.", kb(btn("🤝 شوف شريكك", "buddy_menu", BLUE), HOME))
    await notify(bot, other_id, f"🎉 <b>{esc(short_name(user['full_name']))}</b> صار شريكك الدراسي!",
                 kb(btn("🤝 شوف شريكك", "buddy_menu", BLUE)), effect="party")
    await _tell_old(bot, old)
    await points.celebrate(bot, user["user_id"])
    await points.celebrate(bot, other_id)


@router.callback_query(F.data == "buddy_cheer")
async def cheer(call: CallbackQuery, bot: Bot, user) -> None:
    if not user["study_buddy_id"]:
        await screen(call, bot, user["user_id"])
        return
    if await points.bump(user["user_id"], "cheer") > 3:
        await toast(call, "شجعته 3 مرات اليوم، يكفيه 🙂")
        return
    await notify(bot, user["study_buddy_id"],
                 f"📣 <b>{esc(short_name(user['full_name']))}</b> يگولك: يلا، ما بقى شي! 💪",
                 kb(btn("⏱ أبدي سشن", "timer_menu", GREEN)))
    await toast(call, "📣 وصله تشجيعك!")


@router.callback_query(F.data == "buddy_remove")
async def remove_check(call: CallbackQuery) -> None:
    await show(call, "💔 <b>تفك الشراكة؟</b>",
               kb([btn("⬅️ لا", "buddy_menu", BLUE), btn("إي، فكها", "buddy_remove_yes", RED)]))


@router.callback_query(F.data == "buddy_remove_yes")
async def remove(call: CallbackQuery, bot: Bot, user) -> None:
    buddy = await groups.unpair(user["user_id"])
    if buddy:
        await notify(bot, buddy, "💔 شريكك الدراسي فك الشراكة.", kb(btn("🤝 شريك جديد", "buddy_menu", BLUE)))
    await screen(call, bot, user["user_id"])


async def open_invite(bot: Bot, user_id: int, code: str) -> None:
    """رابط دعوة: صاحب الرابط هو اللي دعا، فموافقة الثاني تكفي."""
    host = code and await db.one("SELECT * FROM users WHERE invite_code = ? AND is_registered = 1", code)
    if not host or host["user_id"] == user_id:
        return
    me = await people.get(user_id)
    if me["study_buddy_id"] == host["user_id"]:
        return
    await notify(bot, user_id, f"🤝 <b>{esc(short_name(host['full_name']))}</b> داعيك تصيرون شركاء دراسة."
                 + await _warning(user_id),
                 kb([btn("✅ موافق", f"bi_{code}", GREEN), btn("✖️ لا", "home", RED)]))


@router.callback_query(F.data.regexp(r"^bi_[A-Z0-9]{8}$"))
async def accept_invite(call: CallbackQuery, bot: Bot, user) -> None:
    host = await db.one("SELECT * FROM users WHERE invite_code = ? AND is_registered = 1", call.data[3:])
    if not host or host["user_id"] == user["user_id"]:
        await toast(call, "هالدعوة منتهية", alert=True)
        return
    old = await groups.pair(host["user_id"], user["user_id"])
    # الرابط لشخص واحد: بعد ما ينقبل يتبدل الكود
    await db.run("UPDATE users SET invite_code = NULL WHERE user_id = ?", host["user_id"])
    await _paired(call, bot, user, host["user_id"], old)
