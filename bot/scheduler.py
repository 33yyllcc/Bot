"""المواعيد: المؤقتات كل كم ثانية، والشغلات اليومية بتوقيت بغداد، كل وحدة مرة باليوم."""

import asyncio
import logging

from aiogram import Bot

from bot import backup, broadcaster, clock, people, study
from bot.broadcaster import in_background, send_paced
from bot.database import db
from bot.ui import BLUE, HOME, btn, esc, kb, notify, send_long, short_name

log = logging.getLogger(__name__)

EVERY = 5
WINDOW = 3  # إذا البوت چان طافي وقت الموعد، يلحگ عليه خلال 3 ساعات


async def morning(bot: Bot) -> None:
    text = await db.value(
        "SELECT content_data FROM admin_dynamic_content WHERE content_type = 'motivation' ORDER BY RANDOM() LIMIT 1")
    if not text:
        return
    users = [row["user_id"] for row in await db.all(
        "SELECT user_id FROM users WHERE daily_alerts = 1 AND is_registered = 1 AND is_blocked = 0")]
    await send_paced(bot, users, lambda user_id: bot.send_message(
        user_id, f"🌅 <b>صباح الخير</b>\n\n{esc(text)}", reply_markup=kb(btn("⏱ نبدي سشن", "timer_menu", BLUE))))


async def scold(bot: Bot) -> None:
    """اللي طلب الرزالة وغاب بين يومين وأسبوعين. بعدها ما نلح عليه."""
    rows = await db.all(
        """SELECT user_id, dream_college FROM users WHERE tough_mode = 1 AND is_registered = 1 AND is_blocked = 0
           AND last_active_date <= ? AND last_active_date >= ?""", clock.day(-2), clock.day(-14))
    text = await db.value(
        "SELECT content_data FROM admin_dynamic_content WHERE content_type = 'insult' ORDER BY RANDOM() LIMIT 1")
    if not text or not rows:
        return
    dreams = {row["user_id"]: row["dream_college"] or "حلمك" for row in rows}
    await send_paced(bot, list(dreams), lambda user_id: bot.send_message(
        user_id, f"😠 <b>وينك؟ صارلك فترة غايب!</b>\n\n{esc(text)}\n\nتذكر هدفك: <b>{esc(dreams[user_id])}</b>",
        reply_markup=kb(HOME)))


async def capsules(bot: Bot) -> None:
    """الكبسولات اللي وصل يومها."""
    due = await db.all(
        """SELECT c.* FROM time_capsules c JOIN users u ON u.user_id = c.user_id
           WHERE c.is_opened = 0 AND c.open_date <= ? AND u.is_blocked = 0 ORDER BY c.id""", clock.day())
    for capsule in due:
        head = f"✉️ <b>وصلت كبسولة الزمن!</b>\nهذي كتبتها لنفسك يوم {str(capsule['created_at'])[:10]}:\n\n"
        text = head + esc(capsule["message_text"])

        async def send(_, user_id=capsule["user_id"], text=text):
            await send_long(bot, user_id, text, effect="heart")

        result = await send_paced(bot, [capsule["user_id"]], send)
        if result["sent"]:
            await db.run("UPDATE time_capsules SET is_opened = 1 WHERE id = ?", capsule["id"])
        await asyncio.sleep(0.05)


async def tidy(_: Bot) -> None:
    """نسخة الليل، وتنظيف العدادات القديمة."""
    await backup.make_daily()
    await broadcaster.tidy()
    await db.run("DELETE FROM counters WHERE day != '' AND day < ?", clock.day(-7))
    await db.run("DELETE FROM points_log WHERE day < ?", clock.day(-400))
    await db.run("DELETE FROM group_sessions WHERE ends_at < ?", clock.epoch() - 7 * 86400)


async def birthdays(bot: Bot) -> None:
    """كل عام وإنت بخير، ودرع ستريك هدية."""
    today = clock.today()
    rows = await db.all(
        """SELECT user_id, full_name, first_name, dob FROM users
           WHERE is_registered = 1 AND is_blocked = 0 AND substr(dob, 5, 6) = ?""", today.strftime("-%m-%d"))
    for row in rows:
        age = today.year - int(row["dob"][:4]) if row["dob"][:4].isdigit() else 0
        await db.run("UPDATE users SET shields = MIN(COALESCE(shields, 0) + 1, ?) WHERE user_id = ?",
                     people.MAX_SHIELDS, row["user_id"])
        name = esc(short_name(row["full_name"] or row["first_name"]))
        await notify(bot, row["user_id"],
                     f"🎂 <b>كل عام وإنت بخير {name}!</b>\n\n"
                     + (f"صار عمرك {age}، و" if 10 <= age <= 70 else "")
                     + "هالسنة سنة النجاح إن شاء الله 🤍\n\n🎁 هديتك منا: <b>درع ستريك</b> يحميك من يوم غياب.",
                     kb(HOME), effect="party")
        await asyncio.sleep(0.05)


JOBS = [(4, "tidy", tidy), (8, "morning", morning), (9, "birthdays", birthdays), (18, "capsules", capsules),
        (20, "scold", scold)]


async def due_jobs() -> list:
    hour, day = clock.now().hour, clock.day()
    due = []
    for at, name, job in JOBS:
        if at <= hour < at + WINDOW and (await db.run(
            """INSERT INTO done_today (job, day) VALUES (?, ?)
               ON CONFLICT(job) DO UPDATE SET day = excluded.day WHERE day != excluded.day""", name, day)).rows:
            due.append(job)
    return due


async def run(bot: Bot) -> None:
    while True:
        try:
            await study.tick(bot)
            for job in await due_jobs():
                in_background(job(bot))
        except Exception:
            log.exception("خطأ بالمواعيد")
        await asyncio.sleep(EVERY)
