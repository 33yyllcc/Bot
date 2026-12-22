"""لوحة المالك: الأرقام، السيرفر، وإعادة التشغيل."""

import platform
import time

import psutil
from aiogram import Dispatcher, F, Router
from aiogram.types import CallbackQuery

from bot import clock
from bot.config import config
from bot.database import db
from bot.store import store
from bot.ui import BLUE, GREEN, HOME, RED, back, bar, btn, count, duration, esc, kb, show, toast

router = Router()
STARTED = time.monotonic()


@router.callback_query(F.data == "owner_panel")
async def panel(call: CallbackQuery) -> None:
    active = await db.value("SELECT COUNT(*) FROM users WHERE last_active_date = ?", clock.day())
    await show(call, f"👑 <b>لوحة المالك</b>\n\n🟢 نشطين اليوم: <b>{count(active, 'student')}</b>", kb(
        [btn("📊 الأرقام", "owner_stats", BLUE), btn("🖥 السيرفر", "server_stats", BLUE)],
        [btn("📢 إذاعة", "broad_msg", BLUE), btn("↪️ إذاعة توجيه", "broad_fwd", BLUE)],
        [btn("🗂 المحتوى والامتحانات", "admin_panel", BLUE), btn("⭐ تحدي اليوم", "add_daily_q", BLUE)],
        [btn("👥 الكادر", "staff_menu", BLUE), btn("⚙️ الإعدادات", "settings_main", BLUE)],
        [btn("💾 نسخة احتياطية", "owner_backup", GREEN), btn("📤 استرجاع", "owner_restore", RED)],
        btn("🔄 إعادة تشغيل", "owner_restart", RED), HOME))


@router.callback_query(F.data == "owner_stats")
async def stats(call: CallbackQuery) -> None:
    week = clock.day(-6)
    people = await db.one(
        """SELECT COUNT(*) AS everyone, SUM(is_registered = 1) AS registered, SUM(is_blocked = 1) AS blocked,
               SUM(last_active_date = ?) AS today, SUM(last_active_date >= ?) AS week,
               SUM(join_date >= ?) AS fresh FROM users""", clock.day(), week, week)
    exams = await db.one(
        """SELECT COUNT(*) AS n, AVG(score * 100.0 / total_questions) AS average FROM scores_history
           WHERE finished = 1 AND total_questions > 0 AND attempt_date >= ?""", week)
    top = await db.one(
        """SELECT q.name, COUNT(*) AS n FROM scores_history h JOIN quizzes q ON q.id = h.target_id
           WHERE h.attempt_date >= ? GROUP BY q.id ORDER BY n DESC LIMIT 1""", week)
    minutes = await db.value("SELECT SUM(minutes_studied) FROM study_history WHERE session_date >= ?", week, default=0)
    asked = await db.one("SELECT COUNT(*) AS people, SUM(n) AS n FROM counters WHERE key = 'ai' AND day = ?", clock.day())
    questions = await db.value("SELECT COUNT(*) FROM questions")
    quizzes = await db.value("SELECT COUNT(*) FROM quizzes")
    groups = await db.value("SELECT COUNT(*) FROM study_groups")
    lines = [
        "📊 <b>الأرقام</b>", "",
        f"👥 مسجلين: <b>{people['registered'] or 0:,}</b> من {people['everyone']:,} فتحوا البوت",
        f"🟢 نشطين اليوم: <b>{people['today'] or 0:,}</b>   هالأسبوع: <b>{people['week'] or 0:,}</b>",
        f"🆕 جدد هالأسبوع: {people['fresh'] or 0:,}   🚫 حاظرين: {people['blocked'] or 0:,}", "",
        f"📝 امتحانات هالأسبوع: <b>{exams['n']:,}</b>" + (f" (المعدل {exams['average']:.0f}%)" if exams["n"] else ""),
        f"🔝 أكثر امتحان: {esc(top['name'])} ({top['n']:,})" if top else None,
        f"⏱ دراسة هالأسبوع: {duration(minutes)}",
        f"🤖 أسئلة المساعد اليوم: {asked['n'] or 0:,} من {count(asked['people'], 'student')}", "",
        f"📚 {quizzes:,} امتحان، {questions:,} سؤال   👥 {groups:,} مجموعة",
    ]
    await show(call, "\n".join(line for line in lines if line is not None), kb(
        btn("🔄 حدّث", "owner_stats", BLUE), back("owner_panel")))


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
    await show(call, "\n".join(lines), kb(btn("🔄 حدّث", "server_stats", BLUE), back("owner_panel")))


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
