"""المؤقت الدراسي: محفوظ بالداتابيس بوقت النهاية، فإعادة التشغيل ما تضيّع ولا دقيقة."""

import logging

from aiogram import Bot

from bot import clock, points
from bot.database import db
from bot.ui import GREEN, HOME, btn, count, kb, notify

log = logging.getLogger(__name__)

STUDY_RANGE = (5, 240)
REST_RANGE = (0, 60)
PRESETS = [(25, 5), (50, 10), (90, 20)]
KEEP_FROM = 5  # إيقاف مبكر: كل ما فوق 5 دقايق ينحسب
GROUP_PAUSE = 30 * 60  # بين سشن جماعي والثاني، حتى الربع ما ينزعجون


async def timer_of(user_id: int):
    return await db.one("SELECT * FROM study_timers WHERE user_id = ? AND phase != 'idle'", user_id)


async def start(user_id: int, study: int, rest: int, group_session: int | None = None, ends_at: int = 0) -> None:
    """سشن جديدة. إذا چانت وحدة شغّالة، دقايقها تنحسب أول."""
    await stop(user_id)
    now = clock.epoch()
    await db.run(
        """INSERT INTO study_timers (user_id, study_minutes, rest_minutes, phase, started_at, ends_at, group_session_id)
           VALUES (?, ?, ?, 'study', ?, ?, ?)
           ON CONFLICT(user_id) DO UPDATE SET study_minutes = excluded.study_minutes,
               rest_minutes = excluded.rest_minutes, phase = 'study', started_at = excluded.started_at,
               ends_at = excluded.ends_at, group_session_id = excluded.group_session_id""",
        user_id, study, rest, now, ends_at or now + study * 60, group_session,
    )


async def last_plan(user_id: int) -> tuple[int, int] | None:
    row = await db.one("SELECT study_minutes, rest_minutes FROM study_timers WHERE user_id = ?", user_id)
    if not row or not row["study_minutes"]:
        return None
    return (min(max(row["study_minutes"], STUDY_RANGE[0]), STUDY_RANGE[1]),
            min(max(row["rest_minutes"] or 0, REST_RANGE[0]), REST_RANGE[1]))


async def _credit(user_id: int, minutes: int) -> int:
    if minutes <= 0:
        return 0
    await db.run("INSERT INTO study_history (user_id, minutes_studied, session_date) VALUES (?, ?, ?)",
                 user_id, minutes, clock.day())
    return await points.award_study(user_id, minutes)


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
        return minutes, await _credit(user_id, minutes)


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
    await _nudge_groups(bot, now)


async def _finish_study(bot: Bot, timer, now: int) -> None:
    user_id, rest = timer["user_id"], timer["rest_minutes"] or 0
    minutes = max((timer["ends_at"] - timer["started_at"]) // 60, 0)
    async with db.tx():
        moved = await db.run(
            "UPDATE study_timers SET phase = ?, ends_at = ? WHERE user_id = ? AND phase = 'study' AND ends_at = ?",
            "rest" if rest else "idle", now + rest * 60, user_id, timer["ends_at"])
        if not moved.rows:
            return
        gained = await _credit(user_id, minutes)
    text = f"🎉 <b>عاشت إيدك!</b>\nخلصت {count(minutes, 'minute')} دراسة بتركيز."
    if gained:
        text += f"\n⭐ +{count(gained, 'point')}"
    if rest:
        text += f"\n\n☕ بدأ الريست: {count(rest, 'minute')}. اشرب ماي وتحرك شوية."
        markup = kb(btn("⏭ اطفر الريست وكمّل", "timer_restart", GREEN), btn("⏹ كافي لليوم", "timer_cancel"))
    else:
        markup = kb(btn("🔄 سشن ثانية", "timer_restart", GREEN), HOME)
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
                 kb(btn("🔄 يلا نكمل", "timer_restart", GREEN), btn("⏹ كافي لليوم", "timer_cancel")))


# ---------------------------------------------------------------- السشن الجماعي

async def start_group(group_id: int, user_id: int, study: int, rest: int) -> int | None:
    """يرجع رقم السشن، أو None إذا أكو سشن قريبة."""
    now = clock.epoch()
    async with db.tx():
        last = await db.one("SELECT * FROM group_sessions WHERE group_id = ? ORDER BY id DESC LIMIT 1", group_id)
        if last and (last["ends_at"] > now or last["started_at"] + GROUP_PAUSE > now):
            return None
        session = await db.run(
            """INSERT INTO group_sessions (group_id, starter_id, study, rest, started_at, ends_at)
               VALUES (?, ?, ?, ?, ?, ?)""", group_id, user_id, study, rest, now, now + study * 60)
        await start(user_id, study, rest, session.id)
    return session.id


async def running_group(group_id: int):
    return await db.one("SELECT * FROM group_sessions WHERE group_id = ? AND ends_at > ? ORDER BY id DESC LIMIT 1",
                        group_id, clock.epoch())


async def join_group(session_id: int, user_id: int):
    """اللي ينضم متأخر يخلص ويه ربعه بنفس الوقت."""
    session = await db.one(
        """SELECT s.* FROM group_sessions s JOIN group_members m ON m.group_id = s.group_id AND m.user_id = ?
           WHERE s.id = ? AND s.ends_at > ?""", user_id, session_id, clock.epoch() + 60)
    if session:
        await start(user_id, session["study"], session["rest"], session_id, session["ends_at"])
    return session


async def _nudge_groups(bot: Bot, now: int) -> None:
    """بنص السشن: تنبيه للي ما دخل من الربع (إلا اللي طافي التنبيهات)."""
    due = await db.all(
        """SELECT * FROM group_sessions WHERE nudged = 0 AND ends_at > ? AND (started_at + ends_at) / 2 <= ?""",
        now, now)
    for session in due:
        await db.run("UPDATE group_sessions SET nudged = 1 WHERE id = ?", session["id"])
        lazy = await db.all(
            """SELECT u.user_id FROM group_members m JOIN users u ON u.user_id = m.user_id
               LEFT JOIN study_timers t ON t.user_id = u.user_id AND t.phase != 'idle'
               WHERE m.group_id = ? AND u.daily_alerts = 1 AND u.is_blocked = 0 AND t.user_id IS NULL""",
            session["group_id"])
        for row in lazy:
            await notify(bot, row["user_id"],
                         "👀 <b>يا كسول!</b>\nربعك صارلهم فترة يدرسون وإنت بعدك تتصفح. گوم افتح كتابك 😠📚",
                         kb(btn("✅ أنضم وياهم", f"gs_join_{session['id']}", GREEN)))
