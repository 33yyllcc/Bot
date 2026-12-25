"""حسابي: الهوية، التقرير الأسبوعي، والأوسمة."""

from datetime import date, timedelta

from aiogram import F, Router
from aiogram.types import CallbackQuery

from bot import clock, points, rooms
from bot.database import db
from bot.kept import kept
from bot.ui import DAYS, HOME, LINE, age_on, back, bar, btn, clip, count, duration, esc, kb, show

router = Router()
WEAK = 70  # أقل من هالنسبة: موضوع يحتاج مراجعة


def percent(part: int | None, whole: int | None) -> int:
    return round(100 * (part or 0) / whole) if whole else 0


@router.callback_query(F.data == "my_account")
async def profile(call: CallbackQuery, user) -> None:
    user_id, total = user["user_id"], user["total_points"] or 0
    await points.visit(user_id, "account")
    title, following = points.title_of(total)
    badges = await db.value("SELECT COUNT(*) FROM user_achievements WHERE user_id = ?", user_id)
    studied = await db.value("SELECT SUM(minutes_studied) FROM study_history WHERE user_id = ?", user_id, default=0)
    exams = await db.one("""SELECT COUNT(*) AS n, SUM(score) AS good, SUM(total_questions) AS total FROM scores_history
                            WHERE user_id = ? AND finished = 1""", user_id)
    lines = [f"👤 <b>{esc(user['full_name'] or user['first_name'])}</b>"]
    if user["dob"]:
        lines.append(f"🎂 {age_on(date.fromisoformat(user['dob']), clock.today())} سنة")
    lines += [f"🎯 الحلم: {esc(user['dream_college'] or 'بعدك ما حددته')}", LINE,
              f"🎖 اللقب: <b>{title}</b>", f"⭐ النقاط: <b>{total:,}</b>"]
    if following:
        lines += [bar(total, following, 12), f"⏫ باقي {count(following - total, 'point')} للّقب الجاي"]
    lines += [f"🏅 الأوسمة: <b>{badges}</b> من {len(points.BADGES)}", LINE,
              f"🔥 الستريك: <b>{count(user['current_streak'] or 0, 'day')}</b>",
              f"📈 أطول ستريك: <b>{count(user['longest_streak'] or 0, 'day')}</b>"]
    if user["shields"]:
        lines.append(f"🛡 الدروع: <b>{user['shields']}</b>  <i>كل درع يحمي ستريكك من يوم غياب</i>")
    lines += [LINE, f"⏱ كل دراستك: <b>{duration(studied)}</b>" if studied else "⏱ كل دراستك: <b>بعدك ما بديت</b>",
              f"✍️ امتحاناتك: <b>{exams['n']}</b>"
              + (f" · نسبة الصح <b>{percent(exams['good'], exams['total'])}%</b>" if exams["n"] else "")]
    await show(call, "\n".join(lines), kb(
        btn("🎯 حدد كلية أحلامك", "set_edit_dream") if not user["dream_college"] else None,
        [btn("📈 أسبوعي", "view_weekly"), btn("🏅 أوسمتي", "view_achievements")],
        btn("📊 مستواي بكل مادة", "view_level"),
        [btn("🎁 ادعُ ربعك", "invite_menu"), btn("⚙️ الإعدادات", "settings_menu")], HOME))


@router.callback_query(F.data == "view_weekly")
async def weekly(call: CallbackQuery, user) -> None:
    """آخر 7 أيام بالأرقام: دراسة، امتحانات، نقاط، وباقي اللي سواه."""
    user_id, since, before = user["user_id"], clock.day(-6), clock.day(-13)
    minutes = {str(row["day"])[:10]: row["total"] for row in await db.all(
        """SELECT session_date AS day, SUM(minutes_studied) AS total FROM study_history
           WHERE user_id = ? AND session_date >= ? GROUP BY session_date""", user_id, since)}
    last_week = await db.value("""SELECT SUM(minutes_studied) FROM study_history
                                  WHERE user_id = ? AND session_date >= ? AND session_date < ?""",
                               user_id, before, since, default=0)
    days = [clock.today() - timedelta(days=offset) for offset in range(6, -1, -1)]
    values = [minutes.get(day.isoformat(), 0) for day in days]
    total, top = sum(values), max(values)
    lines = ["📈 <b>أسبوعك بالأرقام</b>",
             f"<i>من {days[0].day}/{days[0].month} إلى {days[-1].day}/{days[-1].month}</i>", LINE, "⏱ <b>الدراسة</b>"]
    lines += [f"<code>{bar(value, top or 1, 8)}</code> {DAYS[day.weekday()]}: {value} د"
              for day, value in zip(days, values, strict=True)]
    lines += ["", f"• المجموع: <b>{duration(total)}</b>"]
    if total:
        best = days[values.index(top)]
        lines += [f"• معدل اليوم: <b>{duration(round(total / 7))}</b>",
                  f"• أحسن يوم: <b>{DAYS[best.weekday()]}</b> ({duration(top)})",
                  f"• أيام درست بيها: <b>{sum(1 for value in values if value)}</b> من 7"]
    if last_week:
        change = percent(total - last_week, last_week)
        lines.append("• مثل الأسبوع اللي قبله" if not change else
                     f"• {'🔼 أكثر' if change > 0 else '🔽 أقل'} من الأسبوع اللي قبله بـ <b>{abs(change)}%</b>")

    exams = await db.one(
        """SELECT COUNT(*) AS n, SUM(score) AS good, SUM(total_questions) AS total,
                  MAX(score * 100 / total_questions) AS best, SUM(seconds) AS seconds FROM scores_history
           WHERE user_id = ? AND finished = 1 AND total_questions > 0 AND attempt_date >= ?""", user_id, since)
    lines += [LINE, "✍️ <b>الامتحانات</b>"]
    if exams["n"]:
        lines += [f"• حليت: <b>{count(exams['n'], 'exam')}</b> بيها {count(exams['total'], 'question')}",
                  f"• الصح: <b>{exams['good']}</b> من {exams['total']} (<b>{percent(exams['good'], exams['total'])}%</b>)",
                  f"• أحسن نتيجة: <b>{exams['best']}%</b>"]
        if (exams["seconds"] or 0) >= 60:
            lines.append(f"• وقت الحل: <b>{duration(exams['seconds'] // 60)}</b>")
    else:
        lines.append("• ما حليت امتحان هالأسبوع")

    earned = await db.all("""SELECT reason, SUM(amount) AS total FROM points_log WHERE user_id = ? AND day >= ?
                             GROUP BY reason ORDER BY total DESC""", user_id, since)
    lines += [LINE, f"⭐ <b>النقاط: {sum(row['total'] for row in earned):,}</b>"]
    lines += [f"• {points.REASONS.get(row['reason'], '⭐ غيرها')}: <b>{row['total']:,}</b>" for row in earned]

    tasks = await db.value("""SELECT COUNT(*) FROM student_tasks
                              WHERE user_id = ? AND is_completed = 1 AND completed_at >= ?""", user_id, since)
    week = clock.epoch() - 7 * 86400
    sessions = await db.value(
        """SELECT COUNT(*) FROM room_people p JOIN rooms r ON r.id = p.room_id
           WHERE p.user_id = ? AND p.seconds >= ? AND r.phase = 'done' AND r.ended_at >= ?""",
        user_id, rooms.PAY_FROM, week)
    played = await db.value("""SELECT COUNT(*) FROM contest_scores s JOIN contests c ON c.id = s.contest_id
                               WHERE s.user_id = ? AND c.ended_at >= ?""", user_id, week)
    lines += [LINE, "📌 <b>وغيرها</b>", f"• ✅ مهام كملتها: <b>{tasks}</b>", f"• 👥 سشنات جماعية: <b>{sessions}</b>",
              f"• 🧠 مسابقات: <b>{played}</b>"]
    await show(call, "\n".join(lines), kb(
        btn("📊 مستواي بكل مادة", "view_level"), [btn("⏱ سشن هسه", "timer_menu"), back("my_account")]))


@router.callback_query(F.data == "view_level")
async def level(call: CallbackQuery, user) -> None:
    """مستواه من آخر محاولة بكل امتحان: المجموع، كل مادة بتفاصيلها، وأضعف المواضيع اللي يحتاج يرجعلها."""
    where = """LEFT JOIN topics t ON t.id = z.topic_id LEFT JOIN chapters c ON c.id = COALESCE(z.chapter_id, t.chapter_id)
               JOIN subjects s ON s.id = COALESCE(z.subject_id, c.subject_id)"""
    rows = await db.all(
        f"""SELECT z.id, z.name, s.id AS subject_id, s.name AS subject, h.score, h.total_questions AS total
            FROM scores_history h JOIN quizzes z ON z.id = h.target_id {where}
            WHERE h.id IN (SELECT MAX(id) FROM scores_history WHERE user_id = ? AND finished = 1 AND total_questions > 0
                           GROUP BY target_id)""", user["user_id"])
    if not rows:
        await show(call, "📊 <b>مستواي بكل مادة</b>\n\nحل كم امتحان، ويطلعلك هنا مستواك بكل مادة وشنو تحتاج تراجع.",
                   kb([btn("⚡ امتحان سريع", "quick_menu"), btn("✍️ الامتحانات", "exams_menu")], back("my_account")))
        return
    every = {row["id"]: row["n"] for row in await kept("exams:by_subject", lambda: db.all(
        f"""SELECT s.id, COUNT(*) AS n FROM quizzes z {where}
            WHERE EXISTS (SELECT 1 FROM questions WHERE quiz_id = z.id) GROUP BY s.id"""))}
    wrong = {row["id"]: row["n"] for row in await db.all(
        f"""SELECT s.id, COUNT(*) AS n FROM mistakes m JOIN questions q ON q.id = m.question_id
            JOIN quizzes z ON z.id = q.quiz_id {where} WHERE m.user_id = ? GROUP BY s.id""", user["user_id"])}
    subjects: dict[int, list] = {}
    for row in rows:
        subjects.setdefault(row["subject_id"], []).append(row)
    shares = {key: percent(sum(one["score"] for one in mine), sum(one["total"] for one in mine))
              for key, mine in subjects.items()}
    ranked = sorted(subjects, key=lambda key: -shares[key])
    good, total = sum(row["score"] for row in rows), sum(row["total"] for row in rows)
    lines = ["📊 <b>مستواي بكل مادة</b>", "<i>من آخر محاولة بكل امتحان</i>", LINE,
             f"🎯 المعدل العام: <b>{percent(good, total)}%</b>", bar(good, total, 12),
             f"✍️ الامتحانات: <b>{len(rows)}</b>", f"❓ الأسئلة: <b>{total:,}</b> · ✅ {good:,} · ❌ {total - good:,}"]
    if len(ranked) > 1:
        lines.append(f"💪 أقوى مادة: <b>{esc(subjects[ranked[0]][0]['subject'])}</b>")
        if shares[ranked[-1]] < 85:
            lines.append(f"📌 تحتاج شغل: <b>{esc(subjects[ranked[-1]][0]['subject'])}</b>")
    for key in ranked:
        mine, share = subjects[key], shares[key]
        mark = "🟢" if share >= 85 else "🟡" if share >= WEAK else "🔴"
        best = max(percent(one["score"], one["total"]) for one in mine)
        lines += [LINE, f"📘 <b>{esc(mine[0]['subject'])}</b> · {mark} <b>{share}%</b>", bar(share, 100, 12),
                  f"• حليت <b>{len(mine)}</b> من {count(max(every.get(key, 0), len(mine)), 'exam')}",
                  f"• أحسن نتيجة: <b>{best}%</b>"]
        if wrong.get(key):
            lines.append(f"• 🧠 أسئلة تنتظر مراجعتك: <b>{wrong[key]}</b>")
    weak = sorted((row for row in rows if row["score"] * 100 < row["total"] * WEAK),
                  key=lambda row: row["score"] / row["total"])[:4]
    if weak:
        lines += [LINE, "📌 <b>ركّز على هذني:</b>"]
        lines += [f"{n}. {esc(row['name'])} · <b>{percent(row['score'], row['total'])}%</b>"
                  for n, row in enumerate(weak, 1)]
    else:
        lines += [LINE, "💪 ماكو نقطة ضعف باللي حليته. كمّل باقي المواضيع."]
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
