"""الطلاب بيد المالك: يدور على طالب، يشوف نقاطه منين جت، يوگف حسابه أو يصفّره. والمراقبة: منو نشاطه غريب."""

import re

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import clock, kept, people, rooms, study
from bot.database import db
from bot.ui import RED, ask, back, btn, count, esc, kb, notify, short_name, show, toast

router = Router()

REASONS = {"exam": "✍️ امتحانات", "quick": "⚡ امتحان سريع", "daily": "⭐ تحدي اليوم", "study": "⏱ دراسة",
           "room": "👥 سشنات جماعية", "invite": "🎁 دعوات", "welcome": "🎁 هدية البداية", "goal": "🎯 هدف اليوم",
           "fixed": "🧠 تصحيح أخطاء", "contest": "🏆 مسابقات"}
HASTY = 4  # ثواني للسؤال: أقل منها ودرجته عالية، أكيد يعرف الأجوبة من قبل


class Students(StatesGroup):
    find = State()


async def silent_invites() -> list:
    """اللي أكثر دعواتهم هالأسبوع حسابات سجلت وما سوت ولا شي."""
    return await db.slow.all(
        """SELECT h.user_id AS id, h.full_name AS name, COUNT(*) AS n, SUM(
               NOT EXISTS (SELECT 1 FROM scores_history s WHERE s.user_id = i.user_id)
               AND NOT EXISTS (SELECT 1 FROM daily_answers_log d WHERE d.user_id = i.user_id)
               AND NOT EXISTS (SELECT 1 FROM study_history t WHERE t.user_id = i.user_id)) AS quiet
           FROM users i JOIN users h ON h.user_id = i.invited_by
           WHERE i.invite_paid = 1 AND i.join_date >= ? AND h.banned = 0
           GROUP BY h.user_id HAVING n >= 5 AND quiet * 2 > n ORDER BY quiet DESC LIMIT 5""", clock.day(-6))


async def hasty_solvers() -> list:
    """اللي يحلون امتحاناتهم المحسوبة بثواني وبدرجات عالية."""
    return await db.slow.all(
        """SELECT u.user_id AS id, u.full_name AS name, COUNT(*) AS n,
               SUM(s.seconds) * 1.0 / SUM(s.total_questions) AS pace FROM scores_history s
           JOIN users u ON u.user_id = s.user_id
           WHERE s.counted = 1 AND s.finished = 1 AND s.total_questions >= 5 AND s.seconds > 0 AND s.attempt_date >= ?
               AND s.score * 10 >= s.total_questions * 8 AND u.banned = 0
           GROUP BY u.user_id HAVING n >= 3 AND pace < ? ORDER BY pace LIMIT 5""", clock.day(-6), HASTY)


@router.callback_query(F.data == "stu_menu")
async def menu(call: CallbackQuery) -> None:
    banned = await db.value("SELECT COUNT(*) FROM users WHERE banned = 1")
    quiet, hasty = await kept.kept("watch:quiet", silent_invites), await kept.kept("watch:hasty", hasty_solvers)
    lines = ["🕵️ <b>الطلاب والمراقبة</b>", "", "دور على أي طالب، وشوف نقاطه منين جت.", ""]
    if quiet:
        lines += ["🎁 <b>دعوات أكثرها ساكتة</b> (سجلوا وما سووا شي)"]
        lines += [f"• {esc(short_name(row['name']))}: {row['quiet']} من {row['n']}" for row in quiet] + [""]
    if hasty:
        lines += ["⚡ <b>امتحانات بسرعة غريبة وبدرجات عالية</b>"]
        lines += [f"• {esc(short_name(row['name']))}: {row['pace']:.1f} ثانية للسؤال، بـ{row['n']} امتحانات"
                  for row in hasty]
        lines.append("")
    lines.append("<i>هذا تنبيه مو حكم: افتح صفحته وقرر إنت.</i>" if quiet or hasty else "✅ ماكو نشاط غريب هالأسبوع.")
    seen = {row["id"]: row for row in (*quiet, *hasty)}
    cells = [btn(short_name(row["name"]), f"stu_{row['id']}") for row in seen.values()]
    await show(call, "\n".join(lines), kb(
        btn("🔎 دور على طالب", "stu_find"), *[cells[i:i + 2] for i in range(0, len(cells), 2)],
        btn(f"🚫 الموقوفين ({banned})", "stu_banned") if banned else None, back("owner_panel")))


@router.callback_query(F.data == "stu_find")
async def ask_who(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Students.find, "🔎 دز يوزر الطالب (مثل <code>@ali</code>)، أو الآيدي، أو اسمه.", "stu_menu")


@router.message(Students.find, F.text)
async def found(message: Message, state: FSMContext) -> None:
    person = await people.find(message.text)
    if person:
        await state.clear()
        await card(message, person["user_id"])
        return
    words = re.sub(r"([%_\\])", r"\\\1", message.text.strip()[:40])
    rows = await db.slow.all(
        r"""SELECT user_id, full_name, total_points FROM users WHERE is_registered = 1 AND full_name LIKE ? ESCAPE '\'
            ORDER BY total_points DESC LIMIT 10""", f"%{words}%")
    if not rows:
        await message.answer("⚠️ ما لگيته. تأكد من اليوزر أو الاسم، ولازم يكون مسجل بالبوت.")
        return
    await state.clear()
    await message.answer(f"🔎 لگيت {count(len(rows), 'student')} بهالاسم:", reply_markup=kb(
        *[btn(f"{row['full_name']} · {row['total_points'] or 0:,}", f"stu_{row['user_id']}") for row in rows],
        back("stu_menu")))


@router.callback_query(F.data == "stu_banned")
async def banned_list(call: CallbackQuery) -> None:
    rows = await db.all("SELECT user_id, full_name, first_name FROM users WHERE banned = 1 ORDER BY user_id LIMIT 50")
    await show(call, "🚫 <b>الحسابات الموقوفة</b>\n\nاضغط على الاسم حتى ترجعه." if rows else "ماكو حساب موقوف.", kb(
        *[btn(row["full_name"] or row["first_name"] or str(row["user_id"]), f"stu_{row['user_id']}") for row in rows],
        back("stu_menu")))


async def card(event, user_id: int) -> None:
    user = await people.get(user_id)
    if not user:
        await show(event, "هالحساب انحذف.", kb(back("stu_menu")))
        return
    week = clock.day(-6)
    gains = await db.all("""SELECT reason, SUM(amount) AS total, SUM(CASE WHEN day >= ? THEN amount ELSE 0 END) AS week
                            FROM points_log WHERE user_id = ? GROUP BY reason ORDER BY total DESC""", week, user_id)
    exams = await db.one(
        """SELECT COUNT(*) AS n, AVG(score * 100.0 / total_questions) AS average,
               SUM(seconds) * 1.0 / SUM(total_questions) AS pace FROM scores_history
           WHERE user_id = ? AND counted = 1 AND finished = 1 AND total_questions > 0""", user_id)
    invited = await db.value("SELECT COUNT(*) FROM users WHERE invited_by = ? AND invite_paid = 1", user_id)
    lines = [f"👤 <b>{esc(user['full_name'] or user['first_name'])}</b>" + ("   🚫 <b>موقوف</b>" if user["banned"] else ""),
             f"{esc(user['username'] or 'بدون يوزر')} · <code>{user_id}</code>",
             f"📅 من {str(user['join_date'])[:10]} · آخر دخول {str(user['last_active_date'] or 'ماكو')[:10]}", "",
             f"⭐ <b>{count(user['total_points'] or 0, 'point')}</b>   🔥 {count(user['current_streak'] or 0, 'day')}   "
             f"🎁 {count(invited, 'invite')}"]
    if exams["n"]:
        lines.append(f"✍️ {exams['n']} امتحان، المعدل {exams['average']:.0f}%، {exams['pace']:.0f} ثانية للسؤال")
    if gains:
        lines += ["", "<b>نقاطه منين جت</b> (بالكل / هالأسبوع)"]
        lines += [f"{REASONS.get(row['reason'], esc(row['reason']))}: {row['total']:,} / {row['week']:,}" for row in gains]
    staff = await people.role_of(user_id)
    stop = (btn("✅ رجّع الحساب", f"stu_on_{user_id}") if user["banned"]
            else btn("🚫 أوگف الحساب", f"stu_off_{user_id}", RED))
    await show(event, "\n".join(lines), kb(
        None if staff else [stop, btn("🧹 صفّر نقاطه", f"stu_zero_{user_id}", RED)],
        btn("🙈 اخفيه من الأوائل", f"stu_hide_{user_id}") if user["show_in_leaderboard"] else None, back("stu_menu")))


@router.callback_query(F.data.regexp(r"^stu_\d+$"))
async def one(call: CallbackQuery) -> None:
    await card(call, int(call.data[4:]))


SURE = {"off": ("🚫 <b>توگف حساب {name}؟</b>\n\nما يگدر يستعمل البوت، ويختفي من الأوائل. نقاطه تبقى، وتگدر ترجعه أي وقت.",
                "إي، أوگفه"),
        "zero": ("🧹 <b>تصفّر نقاط {name}؟</b>\n\nنقاطه كلها تصير صفر وما ترجع. امتحاناته ودراسته تبقى.", "إي، صفّرها")}


@router.callback_query(F.data.regexp(r"^stu_(off|zero)_\d+$"))
async def sure(call: CallbackQuery) -> None:
    _, what, user_id = call.data.split("_")
    user = await people.get(int(user_id))
    if not user or await people.role_of(int(user_id)):
        await toast(call, "هذا من الكادر. شيله من الكادر أول." if user else "هالحساب انحذف", alert=True)
        return
    text, yes = SURE[what]
    await show(call, text.format(name=esc(user["full_name"] or user["first_name"])),
               kb([back(f"stu_{user_id}", "⬅️ لا"), btn(yes, f"stu_{what}yes_{user_id}", RED)]))


@router.callback_query(F.data.regexp(r"^stu_(offyes|zeroyes|on|hide)_\d+$"))
async def change(call: CallbackQuery, bot: Bot) -> None:
    _, what, number = call.data.split("_")
    user_id = int(number)
    if what in ("offyes", "zeroyes") and await people.role_of(user_id):
        await toast(call, "هذا من الكادر. شيله من الكادر أول.", alert=True)
        return
    if what == "offyes":
        await study.stop(user_id)
        if room := await rooms.of_user(user_id):
            await rooms.leave(room["id"], user_id)
        await db.run("UPDATE users SET banned = 1, is_blocked = 1, show_in_leaderboard = 0 WHERE user_id = ?",
                     user_id)  # is_blocked: ما توصله إذاعة ولا تذكير
        await toast(call, "🚫 توگف الحساب")
    elif what == "zeroyes":
        async with db.tx():
            await db.run("UPDATE users SET total_points = 0 WHERE user_id = ?", user_id)
            await db.run("DELETE FROM points_log WHERE user_id = ?", user_id)
        await toast(call, "🧹 صارت نقاطه صفر")
    elif what == "on":
        await db.run("UPDATE users SET banned = 0, is_blocked = 0 WHERE user_id = ?", user_id)
        await toast(call, "✅ رجع الحساب")
        await notify(bot, user_id, "✅ <b>رجع حسابك يشتغل.</b> نورت من جديد.", kb(btn("🏠 القائمة", "home")))
    else:
        await db.run("UPDATE users SET show_in_leaderboard = 0 WHERE user_id = ?", user_id)
        await toast(call, "🙈 انخفى من الأوائل")
    kept.forget()
    await card(call, user_id)
