"""جدول الطالب: دروس الأسبوع (day: يوم الأسبوع) ومواعيد الامتحانات (date: تاريخ)، وتذكيرها. الشاشات بـ timetable.py."""

import re
from datetime import date, timedelta

from aiogram import Bot

from bot import clock
from bot.broadcaster import in_background, send_paced
from bot.database import db
from bot.ui import ARABIC_DIGITS, DAYS, btn, count, esc, kb

CATCH_UP = 10  # دقايق: البوت چان طافي وقت الدرس
REMIND = {7: "أسبوع", 3: "3 أيام", 1: "يوم واحد"}


def hour(at: str) -> str:
    """16:00 ← 4:00 م"""
    hours, minutes = map(int, at.split(":"))
    return f"{hours % 12 or 12}:{minutes:02d} {'ص' if hours < 12 else 'م'}"


def short_day(day: str) -> str:
    """2027-01-03 ← 3/1"""
    return f"{int(day[8:])}/{int(day[5:7])}"


def day_name(day: date) -> str:
    return f"{DAYS[day.weekday()]} {day.day}/{day.month}"


def left_text(day: date) -> str:
    left = (day - clock.today()).days
    return "اليوم" if left == 0 else "باچر" if left == 1 else f"باقي {count(left, 'day')}"


async def lessons_of(user_id: int) -> list:
    return await db.all("SELECT * FROM lessons WHERE user_id = ? AND day IS NOT NULL ORDER BY at, id", user_id)


async def exams_of(user_id: int) -> list:
    return await db.all("SELECT * FROM lessons WHERE user_id = ? AND date >= ? ORDER BY date, id", user_id, clock.day())


async def summary(user_id: int) -> list[str]:
    """سطور القائمة الرئيسية: الدرس الجاي اليوم، وأقرب امتحان خلال أسبوعين."""
    lines = []
    if lesson := await db.one("SELECT * FROM lessons WHERE user_id = ? AND day = ? AND at >= ? ORDER BY at LIMIT 1",
                              user_id, clock.today().weekday(), clock.now().strftime("%H:%M")):
        lines.append(f"📅 الجاي بجدولك: <b>{esc(lesson['title'])}</b> {hour(lesson['at'])}")
    if exam := await db.one("SELECT * FROM lessons WHERE user_id = ? AND date BETWEEN ? AND ? ORDER BY date LIMIT 1",
                            user_id, clock.day(), clock.day(14)):
        lines.append(f"📝 امتحان {esc(exam['title'])}: <b>{left_text(date.fromisoformat(exam['date']))}</b>")
    return lines


def day_in(text: str) -> date | None:
    """«3/1» ← أقرب 3/1 جاي. و«3/1/2027» مثل ما هو. الماضي والبعيد كلش: None."""
    match = re.fullmatch(r"(\d{1,2})\s*[/\-.]\s*(\d{1,2})(?:\s*[/\-.]\s*(20\d{2}))?", text.strip().translate(ARABIC_DIGITS))
    if not match:
        return None
    day, month, year = match.groups()
    today = clock.today()
    try:
        when = date(int(year or today.year), int(month), int(day))
        if not year and when < today:
            when = date(today.year + 1, int(month), int(day))
    except ValueError:
        return None
    return when if today <= when <= today + timedelta(days=400) else None


def exam_in(line: str) -> tuple[str, date] | None:
    """«كيمياء 3/1» ← (كيمياء، أقرب 3/1 جاي)."""
    match = re.fullmatch(r"(.+?)\s+([\d٠-٩۰-۹]{1,2}\s*[/\-.].+)", line.strip())
    when = day_in(match[2]) if match else None
    return (match[1], when) if when else None


# ---------------------------------------------------------------- التذكير

_minute = ""  # آخر دقيقة انفحصت


async def tick(bot: Bot) -> None:
    """مرة بالدقيقة: الدروس اللي وصل وقتها."""
    global _minute
    now = clock.now()
    if _minute == (minute := now.strftime("%F %H:%M")):
        return
    _minute = minute
    since = max(now - timedelta(minutes=CATCH_UP), now.replace(hour=0, minute=0)).strftime("%H:%M")
    due = await db.all(
        """SELECT l.* FROM lessons l JOIN users u ON u.user_id = l.user_id WHERE l.day = ? AND l.at BETWEEN ? AND ?
           AND COALESCE(l.told, '') != ? AND u.is_blocked = 0""",
        now.weekday(), since, now.strftime("%H:%M"), clock.day())
    texts: dict[int, list[str]] = {}
    for row in due:
        texts.setdefault(row["user_id"], []).append(esc(row["title"]))
    if texts:
        await db.run(f"UPDATE lessons SET told = ? WHERE id IN ({','.join(str(row['id']) for row in due)})", clock.day())
        markup = kb(btn("⏱ ابدي سشن", "timer_menu"), [btn("👥 سشن جماعي", "rooms_menu"), btn("📅 جدولي", "plan_menu")])
        in_background(send_paced(bot, list(texts), lambda user_id: bot.send_message(
            user_id, f"⏰ <b>هسه وقت: {' و'.join(texts[user_id])}</b>\n\nحسب جدولك. نبدي؟", reply_markup=markup)))


async def exams_coming(bot: Bot) -> None:
    """بالعصر: امتحانك بعد أسبوع، 3 أيام، أو باچر."""
    texts: dict[int, list[str]] = {}
    for left, words in REMIND.items():
        for row in await db.all(
                """SELECT l.* FROM lessons l JOIN users u ON u.user_id = l.user_id
                   WHERE l.date = ? AND u.is_blocked = 0 ORDER BY l.id""", clock.day(left)):
            texts.setdefault(row["user_id"], []).append(
                f"📝 باچر امتحانك: <b>{esc(row['title'])}</b>. راجع أخطاءك ونام بكير 🤍" if left == 1
                else f"📝 باقي {words} على امتحان <b>{esc(row['title'])}</b>.")
    markup = kb([btn("🧠 أخطائي", "mist_menu"), btn("⚡ امتحان سريع", "quick_menu")], btn("📅 جدولي", "plan_menu"))
    await send_paced(bot, list(texts), lambda user_id: bot.send_message(
        user_id, "\n".join(texts[user_id]), reply_markup=markup))
