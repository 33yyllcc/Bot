"""حسابي: الهوية، التقرير الأسبوعي، والأوسمة."""

from datetime import date, timedelta

from aiogram import F, Router
from aiogram.types import CallbackQuery

from bot import clock, points
from bot.database import db
from bot.ui import DAYS, HOME, age_on, back, bar, btn, clip, count, duration, esc, kb, show

router = Router()
WEAK = 70  # أقل من هالنسبة: موضوع يحتاج مراجعة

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
        btn("🎯 حدد كلية أحلامك", "set_edit_dream") if not user["dream_college"] else None,
        [btn("📈 أسبوعي", "view_weekly"), btn("🏅 أوسمتي", "view_achievements")],
        btn("📊 مستواي بكل مادة", "view_level"),
        [btn("🎁 ادعُ ربعك", "invite_menu"), btn("⚙️ الإعدادات", "settings_menu")], HOME))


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
    await show(call, "\n".join(lines), kb(btn("⏱ سشن هسه", "timer_menu"), back("my_account")))


@router.callback_query(F.data == "view_level")
async def level(call: CallbackQuery, user) -> None:
    """مستواه من آخر محاولة بكل امتحان: كل مادة بنسبتها، وأضعف المواضيع اللي يحتاج يرجعلها."""
    rows = await db.all(
        """SELECT z.id, z.name, s.name AS subject, h.score, h.total_questions AS total FROM scores_history h
           JOIN quizzes z ON z.id = h.target_id LEFT JOIN topics t ON t.id = z.topic_id
           LEFT JOIN chapters c ON c.id = COALESCE(z.chapter_id, t.chapter_id)
           JOIN subjects s ON s.id = COALESCE(z.subject_id, c.subject_id)
           WHERE h.id IN (SELECT MAX(id) FROM scores_history WHERE user_id = ? AND finished = 1 AND total_questions > 0
                          GROUP BY target_id)""", user["user_id"])
    if not rows:
        await show(call, "📊 <b>مستواي بكل مادة</b>\n\nحل كم امتحان، ويطلعلك هنا مستواك بكل مادة وشنو تحتاج تراجع.",
                   kb([btn("⚡ امتحان سريع", "quick_menu"), btn("✍️ الامتحانات", "exams_menu")], back("my_account")))
        return
    subjects: dict[str, list[int]] = {}
    for row in rows:
        have = subjects.setdefault(row["subject"], [0, 0, 0])
        have[0], have[1], have[2] = have[0] + row["score"], have[1] + row["total"], have[2] + 1
    lines = ["📊 <b>مستواي بكل مادة</b>", "<i>من آخر محاولة بكل امتحان</i>", ""]
    for name, (good, total, exams) in sorted(subjects.items(), key=lambda item: -item[1][0] / item[1][1]):
        lines += [f"📘 <b>{esc(name)}</b> · {round(100 * good / total)}%",
                  f"<code>{bar(good, total)}</code> {count(exams, 'exam')}"]
    weak = sorted((row for row in rows if row["score"] * 100 < row["total"] * WEAK),
                  key=lambda row: row["score"] / row["total"])[:4]
    if weak:
        lines += ["", "📌 <b>ركّز على هذني:</b>"]
        lines += [f"{n}. {esc(row['name'])} · {round(100 * row['score'] / row['total'])}%"
                  for n, row in enumerate(weak, 1)]
    else:
        lines += ["", "💪 ماكو نقطة ضعف باللي حليته. كمّل باقي المواضيع."]
    cells = [btn(f"{n}. {clip(row['name'], 20)}", f"st_start_{row['id']}") for n, row in enumerate(weak, 1)]
    await show(call, "\n".join(lines), kb(
        *[cells[i:i + 2] for i in range(0, len(cells), 2)], btn("🧠 أخطائي", "mist_menu"),
        [btn("⚡ امتحان سريع", "quick_menu"), back("my_account")]))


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
        else btn("🔒 شلون آخذ الباقي؟", "view_achievements_all"),
        back("my_account")))
