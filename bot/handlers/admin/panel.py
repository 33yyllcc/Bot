"""لوحة المالك: الأرقام، السيرفر، وإعادة التشغيل."""

import platform
import time

import psutil
from aiogram import Bot, Dispatcher, F, Router
from aiogram.types import CallbackQuery

from bot import clock, updates
from bot.config import config
from bot.database import db
from bot.filters import FOUNDER_ONLY
from bot.people import FOUNDER
from bot.store import store
from bot.ui import HOME, RED, back, bar, btn, count, duration, esc, kb, show, toast

router = Router()
STARTED = time.monotonic()


@router.callback_query(F.data == "owner_panel")
async def panel(call: CallbackQuery, role) -> None:
    active = await db.value("SELECT COUNT(*) FROM users WHERE last_active_date = ?", clock.day())
    funded = await db.value("SELECT COUNT(*) FROM channels WHERE goal > 0")
    await show(call, f"👑 <b>لوحة المالك</b>\n\n🟢 نشطين اليوم: <b>{count(active, 'student')}</b>", kb(
        btn("📊 الأرقام", "owner_stats"),
        [btn("📢 إذاعة", "broad_msg"), btn(f"💰 تمويل ({funded})" if funded else "💰 تمويل", "promo_menu")],
        btn("➕ إضافة محتوى", "admin_panel"),
        [btn("🕵️ الطلاب", "stu_menu"), btn("👥 الكادر", "staff_menu")],
        btn("📚 السشنات", "rx_menu"),
        [btn("⚙️ الإعدادات", "settings_main"), btn("🖥 السيرفر", "server_stats")],
        btn("💾 نسخة احتياطية", "owner_backup"),
        btn("📤 استرجاع", "owner_restore", RED),
        [btn("⬇️ تحديث البوت", "owner_update") if role == FOUNDER else None,
         btn("🔄 إعادة تشغيل", "owner_restart", RED)], HOME))


@router.callback_query(F.data == "owner_update", FOUNDER_ONLY)
async def update(call: CallbackQuery, bot: Bot) -> None:
    """ضغطة وحدة: ينزل الملفات والمكتبات من GitHub، يبدلها، ويخبر شنو صار."""
    if updates.running():
        await toast(call, "دا يتحدث هسه، ثواني ⏳", alert=True)
        return
    if not updates.possible():
        await show(call, "⬇️ <b>تحديث البوت</b>\n\nهالزر يحتاج مرة وحدة بالسيرفر:\n<code>sudo bait update</code>\n\n"
                         "وبعدها كل تحديث من هنا.", kb(back("owner_panel")))
        return
    await show(call, "⬇️ <b>دا أحدّث البوت…</b>\n\nأنزل الملفات والمكتبات الجديدة من GitHub. دقيقة أو أقل، "
                     "والبوت يوگف ثواني بس من يبدّل.\nأخبرك هنا من يخلص.")
    updates.ask(bot, call.from_user.id, call.message.message_id)


@router.callback_query(F.data == "owner_stats")
async def stats(call: CallbackQuery) -> None:
    week = clock.day(-6)
    people = await db.slow.one(
        """SELECT COUNT(*) AS everyone, SUM(is_registered = 1) AS registered, SUM(is_blocked = 1) AS blocked,
               SUM(last_active_date = ?) AS today, SUM(last_active_date >= ?) AS week,
               SUM(join_date >= ?) AS fresh FROM users""", clock.day(), week, week)
    exams = await db.slow.one(
        """SELECT COUNT(*) AS n, AVG(score * 100.0 / total_questions) AS average FROM scores_history
           WHERE finished = 1 AND total_questions > 0 AND attempt_date >= ?""", week)
    top = await db.slow.one(
        """SELECT q.name, COUNT(*) AS n FROM scores_history h JOIN quizzes q ON q.id = h.target_id
           WHERE h.attempt_date >= ? GROUP BY q.id ORDER BY n DESC LIMIT 1""", week)
    minutes = await db.slow.value("SELECT SUM(minutes_studied) FROM study_history WHERE session_date >= ?", week, default=0)
    questions = await db.slow.value("SELECT COUNT(*) FROM questions")
    quizzes = await db.slow.value("SELECT COUNT(*) FROM quizzes")
    groups = await db.slow.value("SELECT COUNT(*) FROM study_groups")
    invited = await db.slow.one(
        """SELECT COUNT(*) AS everyone, SUM(join_date >= ?) AS week FROM users
           WHERE invited_by IS NOT NULL AND invite_paid = 1""", week)
    lines = [
        "📊 <b>الأرقام</b>", "",
        f"👥 مسجلين: <b>{people['registered'] or 0:,}</b> من {people['everyone']:,} فتحوا البوت",
        f"🟢 نشطين اليوم: <b>{people['today'] or 0:,}</b>   هالأسبوع: <b>{people['week'] or 0:,}</b>",
        f"🆕 جدد هالأسبوع: {people['fresh'] or 0:,}   🚫 حاظرين: {people['blocked'] or 0:,}",
        f"🎁 جوا من دعوة: <b>{invited['everyone']:,}</b>   هالأسبوع: {invited['week'] or 0:,}", "",
        f"📝 امتحانات هالأسبوع: <b>{exams['n']:,}</b>" + (f" (المعدل {exams['average']:.0f}%)" if exams["n"] else ""),
        f"🔝 أكثر امتحان: {esc(top['name'])} ({top['n']:,})" if top else None,
        f"⏱ دراسة هالأسبوع: {duration(minutes)}",
        f"📚 {quizzes:,} امتحان، {questions:,} سؤال   👥 {groups:,} مجموعة",
    ]
    await show(call, "\n".join(line for line in lines if line is not None), kb(
        btn("🔄 حدّث", "owner_stats"), back("owner_panel")))


@router.callback_query(F.data == "server_stats")
async def server(call: CallbackQuery) -> None:
    cpu, ram, disk = psutil.cpu_percent(interval=None), psutil.virtual_memory(), psutil.disk_usage(str(config.data_dir))
    size = sum(path.stat().st_size for path in config.data_dir.glob("*.db*")) / 1_048_576
    up = int(time.monotonic() - STARTED) // 60
    days = f"{count(up // 1440, 'day')} و" if up >= 1440 else ""
    lines = [
        "🖥 <b>السيرفر</b>", "",
        f"المعالج  {bar(cpu, 100)} {cpu:.0f}%", f"الذاكرة  {bar(ram.percent, 100)} {ram.percent:.0f}%",
        f"القرص   {bar(disk.percent, 100)} {disk.percent:.0f}%", "",
        f"🤖 البوت يشتغل من: {days}{duration(up % 1440)}", f"🗄 حجم البيانات: {size:.1f} MB",
        f"🐍 Python {platform.python_version()}",
    ]
    if disk.percent > 90:
        lines += ["", "⚠️ القرص شبه ممتلئ."]
    await show(call, "\n".join(lines), kb(btn("🔄 حدّث", "server_stats"), back("owner_panel")))


@router.callback_query(F.data == "owner_restart")
async def restart_check(call: CallbackQuery) -> None:
    await show(call, "🔄 <b>تعيد تشغيل البوت؟</b>\n\nيوگف كم ثانية. الامتحانات والسشنات الشغّالة ما تتأثر.",
               kb([back("owner_panel", "⬅️ لا"), btn("إي، أعد التشغيل", "owner_restart_yes", RED)]))


@router.callback_query(F.data == "owner_restart_yes")
async def restart(call: CallbackQuery, dispatcher: Dispatcher) -> None:
    if time.monotonic() - STARTED < 10:
        await toast(call, "توه اشتغل 🙂")
        return
    store.set(restart_by=call.from_user.id)
    await show(call, "🔄 يعيد التشغيل… أخبرك أول ما يرجع.")
    await toast(call)
    await dispatcher.stop_polling()
