"""حسابي: الهوية، التقرير الأسبوعي، والأوسمة."""

from datetime import date, timedelta

from aiogram import F, Router
from aiogram.types import CallbackQuery

from bot import clock, points
from bot.database import db
from bot.ui import BLUE, GREEN, HOME, age_on, back, bar, btn, count, duration, esc, kb, show

router = Router()

DAYS = ("الإثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد")


@router.callback_query(F.data == "my_account")
async def profile(call: CallbackQuery, user) -> None:
    await points.visit(user["user_id"], "account")
    total = user["total_points"] or 0
    title, following = points.title_of(total)
    badges = await db.value("SELECT COUNT(*) FROM user_achievements WHERE user_id = ?", user["user_id"])
    lines = [f"👤 <b>{esc(user['full_name'] or user['first_name'])}</b>", f"🎖 {title}", ""]
    if following:
        lines.append(f"{bar(total, following)} باقي {count(following - total, 'point')} للّقب الجاي")
    lines += [f"⭐ {count(total, 'point')}   🏅 {badges} من {len(points.BADGES)}",
              f"🔥 ستريك: {count(user['current_streak'] or 0, 'day')} (أطول واحد: {user['longest_streak'] or 0})"]
    if user["shields"]:
        lines.append(f"🛡 دروع: {user['shields']}  <i>كل درع يحمي ستريكك من يوم غياب</i>")
    if user["dob"]:
        lines.append(f"🎂 {age_on(date.fromisoformat(user['dob']), clock.today())} سنة")
    lines.append(f"🎯 الحلم: {esc(user['dream_college'] or 'بعدك ما حددته')}")
    await show(call, "\n".join(lines), kb(
        btn("🎯 حدد كلية أحلامك", "set_edit_dream", GREEN) if not user["dream_college"] else None,
        [btn("📈 أسبوعي", "view_weekly", BLUE), btn("🏅 أوسمتي", "view_achievements", BLUE)],
        btn("🎁 ادعُ ربعك واكسب نقاط", "invite_menu", GREEN),
        [btn("✉️ كبسولة الزمن", "capsule_menu"), btn("⚙️ الإعدادات", "settings_menu")], HOME))


@router.callback_query(F.data == "view_weekly")
async def weekly(call: CallbackQuery, user) -> None:
    user_id, since = user["user_id"], clock.day(-6)
    rows = await db.all(
        """SELECT session_date AS day, SUM(minutes_studied) AS total FROM study_history
           WHERE user_id = ? AND session_date >= ? GROUP BY session_date""", user_id, since)
    minutes = {str(row["day"])[:10]: row["total"] for row in rows}
    top = max(minutes.values(), default=0)
    lines = ["📈 <b>حصادك بآخر 7 أيام</b>", ""]
    for offset in range(6, -1, -1):
        day = clock.today() - timedelta(days=offset)
        value = minutes.get(day.isoformat(), 0)
        lines.append(f"<code>{bar(value, top or 1, 8)}</code> {DAYS[day.weekday()]}: {value} د")
    tasks = await db.value(
        "SELECT COUNT(*) FROM student_tasks WHERE user_id = ? AND is_completed = 1 AND completed_at >= ?", user_id, since)
    exams = await db.one(
        """SELECT COUNT(*) AS n, SUM(score) AS good, SUM(total_questions) AS total FROM scores_history
           WHERE user_id = ? AND finished = 1 AND attempt_date >= ?""", user_id, since)
    earned = await db.value("SELECT SUM(amount) FROM points_log WHERE user_id = ? AND day >= ?",
                            user_id, since, default=0)
    lines += ["", f"⏱ المجموع: <b>{duration(sum(minutes.values()))}</b>", f"✅ كملت: {count(tasks, 'task')}"]
    if exams["n"]:
        lines.append(f"📝 امتحانات: {exams['n']}، والصح {round(100 * exams['good'] / max(exams['total'], 1))}%")
    lines += [f"⭐ كسبت: {count(earned, 'point')}", "", "<i>كل دقيقة تقربك من حلمك.</i>"]
    await show(call, "\n".join(lines), kb(btn("⏱ سشن هسه", "timer_menu", GREEN), back("my_account")))


@router.callback_query(F.data.regexp(r"^view_achievements(_all)?$"))
async def badges(call: CallbackQuery, user) -> None:
    await points.review(user["user_id"])
    mine = {row["achievement_id"] for row in await db.all(
        "SELECT achievement_id FROM user_achievements WHERE user_id = ?", user["user_id"])} & set(points.BADGES)
    everything = call.data.endswith("_all")
    lines = [f"🏅 <b>أوسمتي</b>  {len(mine)} من {len(points.BADGES)}", bar(len(mine), len(points.BADGES)), ""]
    for key, (icon, name, about) in points.BADGES.items():
        if key in mine:
            lines.append(f"{icon} <b>{name}</b>: {about}")
        elif everything:
            lines.append(f"🔒 {name}: <i>{about}</i>")
    if not mine and not everything:
        lines.append("بعدك ما أخذت وسام. شوف شلون تاخذهم 👇")
    await show(call, "\n".join(lines), kb(
        btn("📜 أوسمتي بس", "view_achievements") if everything
        else btn("🔒 شلون آخذ الباقي؟", "view_achievements_all", BLUE),
        back("my_account")))
