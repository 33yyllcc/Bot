"""المواعيد: المؤقتات كل كم ثانية، والشغلات اليومية بتوقيت بغداد، كل وحدة مرة باليوم."""

import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import FSInputFile

from bot import backup, broadcaster, clock, contests, people, plans, room_board, rooms, study, syllabus
from bot.broadcaster import in_background, send_paced
from bot.config import config
from bot.database import db
from bot.handlers import telegram_groups
from bot.store import store
from bot.ui import HOME, btn, count, esc, kb, nick, notify, rtl, send_long, short_name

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
        user_id, f"🌅 <b>صباح الخير</b>\n\n{esc(text)}", reply_markup=kb(btn("⏱ نبدي سشن", "timer_menu"))))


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


async def backup_home(bot: Bot) -> None:
    """النسخة اللي توصل المؤسس وحدها (كل يوم أو كل جمعة)، حتى تبقى عنده حتى لو راح السيرفر."""
    when = store.get("auto_backup")
    if not when or (when == "week" and clock.today().weekday() != 4):
        return
    for old in sorted(backup.folder().glob("auto-*.zip"))[:-1]:  # اللي ما انرسلت قبل ما تتراكم وتترس القرص
        old.unlink()
    path = await backup.make("auto")
    try:
        if path.stat().st_size > backup.SEND_LIMIT:
            await notify(bot, config.founder_id,
                         f"💾 النسخة التلقائية أكبر من حد تليگرام. مكانها بالسيرفر:\n<code>{esc(path)}</code>")
            return
        await bot.send_document(config.founder_id, FSInputFile(path), disable_notification=True,
                                caption=f"💾 <b>النسخة التلقائية</b> · {clock.day()}\nخليها عندك. ترجعها من 📤 استرجاع.")
        path.unlink()
    except TelegramAPIError as error:
        log.error("النسخة التلقائية ما انرسلت: %s", error)
        await notify(bot, config.founder_id, f"⚠️ النسخة التلقائية ما انرسلت. تلگاها بالسيرفر:\n<code>{esc(path)}</code>")


async def tidy(_: Bot) -> None:
    """نسخة الليل، وتنظيف العدادات القديمة."""
    await backup.make_daily()
    await broadcaster.tidy()
    await contests.tidy()
    await syllabus.tidy()
    await db.run("DELETE FROM counters WHERE day != '' AND day < ?", clock.day(-7))
    await db.run("DELETE FROM points_log WHERE day < ?", clock.day(-400))
    await db.run("DELETE FROM lessons WHERE date < ?", clock.day(-1))
    await db.run("DELETE FROM mistakes WHERE question_id NOT IN (SELECT id FROM questions)")
    await db.run("PRAGMA optimize")  # يعرف أي فهرس أسرع بعد ما كبرت البيانات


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


async def streaks(bot: Bot) -> None:
    """آخر اليوم: اللي عنده ستريك وما دخل اليوم يوصله تنبيه قبل ما ينطفي."""
    rows = await db.all(
        """SELECT user_id, current_streak, shields FROM users WHERE daily_alerts = 1 AND is_registered = 1
           AND is_blocked = 0 AND current_streak >= 2 AND last_active_date = ?""", clock.day(-1))
    texts = {row["user_id"]: (
        f"🔥 <b>ستريكك {count(row['current_streak'], 'day')}، لا تخليه ينطفي!</b>\n\n"
        "باقي على نهاية اليوم ساعات. ادخل دقيقة وحدة وخليه شغّال."
        + ("\n🛡 <i>عندك درع يحميك، بس خليه ليوم تحتاجه.</i>" if row["shields"] else "")) for row in rows}
    await send_paced(bot, list(texts), lambda user_id: bot.send_message(
        user_id, texts[user_id], reply_markup=kb([btn("⭐ تحدي اليوم", "daily_open"), HOME])))


async def champions(bot: Bot) -> None:
    """كل جمعة: أبطال الأسبوع يوصلون للكل، حتى الأسبوع الجديد يبدي بحماس."""
    if clock.today().weekday() != 4:
        return
    top = await db.slow.all(
        """SELECT u.full_name AS name, SUM(p.amount) AS total FROM points_log p JOIN users u ON u.user_id = p.user_id
           WHERE p.day >= ? AND u.is_registered = 1 AND u.show_in_leaderboard = 1
           GROUP BY u.user_id ORDER BY total DESC, u.user_id LIMIT 3""", clock.day(-6))
    if not top:
        return
    lines = ["🏆 <b>أبطال هالأسبوع</b> 🇮🇶", ""]
    lines += [f"{medal} {nick(short_name(row['name']), 30)} · <b>{count(row['total'], 'point')}</b>"
              for medal, row in zip("🥇🥈🥉", top, strict=False)]
    if best := await rooms.top(7, 1):
        tier = rooms.tier_of(best[0]["minutes"])[0]
        lines += ["", f"👥 أقوى سشن: <b>{esc(room_board.name_of(best[0]))}</b> · {tier.icon} تير {tier.letter}"]
    if strong := await rooms.top_chats(7, 1):
        lines.append(f"💬 أقوى كروب: <b>{esc(strong[0]['title'])}</b> · {strong[0]['minutes']:,} دقيقة")
    lines += ["", "عاشت إيدهم 👏 الأسبوع الجديد يبدي هسه، ومكانك بيناتهم ينتظرك."]
    users = [row["user_id"] for row in await db.all(
        "SELECT user_id FROM users WHERE daily_alerts = 1 AND is_registered = 1 AND is_blocked = 0")]
    await send_paced(bot, users, lambda user_id: bot.send_message(
        user_id, rtl("\n".join(lines)), reply_markup=kb(
            btn("👥 سشن جماعي", "rooms_menu"),
            [btn("🏆 شوف مركزك", "leaderboard_week"), btn("🎁 ادعُ ربعك", "invite_menu")])))


JOBS = [(4, "tidy", tidy), (5, "backup_home", backup_home), (8, "morning", morning), (9, "birthdays", birthdays),
        (15, "syllabus", syllabus.remind), (17, "exams_coming", plans.exams_coming), (18, "capsules", capsules),
        (19, "champions", champions), (20, "harvest", telegram_groups.harvest), (20, "scold", scold),
        (21, "streaks", streaks)]


async def due_jobs() -> list:
    hour, day = clock.now().hour, clock.day()
    due = []
    for at, name, job in JOBS:
        if at <= hour < at + WINDOW and (await db.run(
            """INSERT INTO done_today (job, day) VALUES (?, ?)
               ON CONFLICT(job) DO UPDATE SET day = excluded.day WHERE day != excluded.day""", name, day)).rows:
            due.append(job)
    return due


async def start_jobs(bot: Bot) -> None:
    for job in await due_jobs():
        in_background(job(bot))


EACH_ROUND = (study.tick, room_board.tick, telegram_groups.daily, contests.tick, plans.tick, start_jobs)


async def run(bot: Bot) -> None:
    while True:
        for step in EACH_ROUND:
            try:  # خطأ بوحدة ما يوگف الباقيات
                await step(bot)
            except Exception:
                log.exception("خطأ بالمواعيد: %s.%s", step.__module__, step.__name__)
        await asyncio.sleep(EVERY)
