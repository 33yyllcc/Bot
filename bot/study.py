"""المؤقت الدراسي: محفوظ بالداتابيس بوقت النهاية، فإعادة التشغيل ما تضيّع ولا دقيقة."""

import logging

from aiogram import Bot

from bot import clock, points
from bot.database import db
from bot.ui import HOME, bar, btn, count, duration, kb, notify

log = logging.getLogger(__name__)

STUDY_RANGE = (5, 240)
REST_RANGE = (0, 60)
PRESETS = [(25, 5), (50, 10), (90, 20)]
KEEP_FROM = 5  # إيقاف مبكر: كل ما فوق 5 دقايق ينحسب


async def timer_of(user_id: int):
    return await db.one("SELECT * FROM study_timers WHERE user_id = ? AND phase != 'idle'", user_id)


async def start(user_id: int, study: int, rest: int) -> None:
    """سشن جديدة. إذا چانت وحدة شغّالة، دقايقها تنحسب أول."""
    await stop(user_id)
    now = clock.epoch()
    await db.run(
        """INSERT INTO study_timers (user_id, study_minutes, rest_minutes, phase, started_at, ends_at)
           VALUES (?, ?, ?, 'study', ?, ?)
           ON CONFLICT(user_id) DO UPDATE SET study_minutes = excluded.study_minutes,
               rest_minutes = excluded.rest_minutes, phase = 'study', started_at = excluded.started_at,
               ends_at = excluded.ends_at""", user_id, study, rest, now, now + study * 60)


async def last_plan(user_id: int) -> tuple[int, int] | None:
    row = await db.one("SELECT study_minutes, rest_minutes FROM study_timers WHERE user_id = ?", user_id)
    if not row or not row["study_minutes"]:
        return None
    return (min(max(row["study_minutes"], STUDY_RANGE[0]), STUDY_RANGE[1]),
            min(max(row["rest_minutes"] or 0, REST_RANGE[0]), REST_RANGE[1]))


async def credit(user_id: int, minutes: int) -> int:
    """يكتب الدقايق بتاريخ الطالب وينطي نقاطها. الدقايق المتفرقة باليوم تتجمع، فما تضيع. يرجع النقاط."""
    if minutes <= 0:
        return 0
    await db.run("INSERT INTO study_history (user_id, minutes_studied, session_date) VALUES (?, ?, ?)",
                 user_id, minutes, clock.day())
    return await points.award_study(user_id, minutes, await points.studied_today(user_id) - minutes)


async def goal_line(user_id: int) -> str | None:
    """تقدم هدف اليوم، إذا محدد هدف."""
    goal = await db.value("SELECT day_goal FROM users WHERE user_id = ?", user_id, default=0)
    if not goal:
        return None
    today = await points.studied_today(user_id)
    if today >= goal:
        return f"🎯 هدف اليوم: ✅ كملته ({duration(today)})"
    return f"🎯 هدف اليوم: {bar(today, goal)} {today} من {goal} دقيقة"


def _moment_badges(started_at: int, user) -> list[str]:
    """أوسمة وقت السشن نفسها."""
    hour = clock.datetime.fromtimestamp(started_at, clock.BAGHDAD).hour
    badges = []
    if 2 <= hour < 4:
        badges.append("a5")
    elif 4 <= hour < 6:
        badges.append("a6")
    if user and user["tough_mode"]:
        badges.append("a20")
    if user and not user["show_in_leaderboard"]:
        badges.append("a39")
    return badges


async def stop(user_id: int) -> tuple[int, int]:
    """إيقاف بإيد الطالب. يرجع (الدقايق المحسوبة، النقاط)."""
    async with db.tx():
        timer = await timer_of(user_id)
        if not timer:
            return 0, 0
        await db.run("UPDATE study_timers SET phase = 'idle' WHERE user_id = ?", user_id)
        if timer["phase"] != "study":
            return 0, 0
        minutes = (min(clock.epoch(), timer["ends_at"]) - timer["started_at"]) // 60
        if minutes < KEEP_FROM:
            return 0, 0
        return minutes, await credit(user_id, minutes)


async def tick(bot: Bot) -> None:
    """كل كم ثانية: منو خلص دراسته، ومنو خلص ريسته."""
    now = clock.epoch()
    for timer in await db.all("SELECT * FROM study_timers WHERE phase != 'idle' AND ends_at <= ? LIMIT 200", now):
        try:
            if timer["phase"] == "study":
                await _finish_study(bot, timer, now)
            else:
                await _finish_rest(bot, timer, now)
        except Exception:
            log.exception("مؤقت الطالب %s", timer["user_id"])


async def _finish_study(bot: Bot, timer, now: int) -> None:
    user_id, rest = timer["user_id"], timer["rest_minutes"] or 0
    minutes = max((timer["ends_at"] - timer["started_at"]) // 60, 0)
    async with db.tx():
        moved = await db.run(
            "UPDATE study_timers SET phase = ?, ends_at = ? WHERE user_id = ? AND phase = 'study' AND ends_at = ?",
            "rest" if rest else "idle", now + rest * 60, user_id, timer["ends_at"])
        if not moved.rows:
            return
        gained = await credit(user_id, minutes)
    text = f"🎉 <b>عاشت إيدك!</b>\nخلصت {count(minutes, 'minute')} دراسة بتركيز."
    if gained:
        text += f"\n⭐ +{count(gained, 'point')}"
    if rest:
        text += f"\n\n☕ بدأ الريست: {count(rest, 'minute')}. اشرب ماي وتحرك شوية."
        markup = kb(btn("⏭ اطفر الريست وكمّل", "timer_restart"), btn("⏹ كافي لليوم", "timer_cancel"))
    else:
        markup = kb(btn("🔄 سشن ثانية", "timer_restart"), HOME)
    await notify(bot, user_id, text, markup, effect="fire")
    user = await db.one("SELECT * FROM users WHERE user_id = ?", user_id)
    await points.celebrate(bot, user_id, *_moment_badges(timer["started_at"], user))


async def _finish_rest(bot: Bot, timer, now: int) -> None:
    async with db.tx():
        moved = await db.run(
            "UPDATE study_timers SET phase = 'idle' WHERE user_id = ? AND phase = 'rest' AND ends_at = ?",
            timer["user_id"], timer["ends_at"])
        if not moved.rows:
            return
        await db.run("UPDATE users SET rest_ended_at = ? WHERE user_id = ?", now, timer["user_id"])
    await notify(bot, timer["user_id"], "🔔 <b>خلص الريست!</b>\nنرجع نكمل؟",
                 kb(btn("🔄 يلا نكمل", "timer_restart"), btn("⏹ كافي لليوم", "timer_cancel")))
