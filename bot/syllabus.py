"""خطة المادة: مواضيعها مقسمة على الأيام لحد الامتحان، وآخر أيام للمراجعة. الشاشات بـ handlers/syllabus.py."""

from datetime import date, timedelta

from aiogram import Bot

from bot import clock, library
from bot.broadcaster import send_paced
from bot.database import db
from bot.ui import btn, clip, count, esc, kb

MAX_PLANS, MAX_UNITS = 10, 200
QUIET_AFTER = 7  # أيام بدون ما يفتح البوت: ما نلح عليه


async def units_of(code: str) -> list[tuple[str, str]]:
    """مواضيع المادة بترتيبها (الاسم، المكان). الفصل اللي ما بيه مواضيع يصير هو موضوع."""
    units = []
    for chapter in await library.children(code):
        topics = await library.children(chapter["code"])
        head = chapter["name"].split(":")[0].strip()  # «الفصل الأول: الثرموداينمك» ← «الفصل الأول»
        units += [(f"{head}: {topic['name']}", topic["code"]) for topic in topics] or [(chapter["name"], chapter["code"])]
    return units[:MAX_UNITS]


def review_days(days: int) -> int:
    """آخر أيام قبل الامتحان تبقى للمراجعة: سُبع المدة."""
    return max(1, days // 7) if days >= 4 else 0


def spread(units: int, start: date, exam: date) -> list[str]:
    """يوم كل موضوع. المواضيع أكثر من الأيام: كم واحد باليوم. أقل: كل واحد ياخذ كم يوم، ويومه آخرهن."""
    days = max((exam - start).days, 1)
    study = days - review_days(days)
    return [(start + timedelta(days=-(-(n + 1) * study // units) - 1)).isoformat() for n in range(units)]


async def create(user_id: int, name: str, units: list[tuple[str, str]], exam: date) -> int:
    async with db.tx():
        plan = await db.run("INSERT INTO syllabuses (user_id, name, exam, made) VALUES (?, ?, ?, ?)",
                            user_id, clip(name, 40), exam.isoformat(), clock.day())
        for (unit, code), day in zip(units, spread(len(units), clock.today(), exam), strict=True):
            await db.run("INSERT INTO syllabus_units (plan_id, name, code, day) VALUES (?, ?, ?, ?)",
                         plan.id, unit, code, day)
        if not await db.value("SELECT 1 FROM lessons WHERE user_id = ? AND date = ? AND title = ?",
                              user_id, exam.isoformat(), clip(name, 30)):
            await db.run("INSERT INTO lessons (user_id, date, title) VALUES (?, ?, ?)",
                         user_id, exam.isoformat(), clip(name, 30))  # يبين بامتحاناته، ويتذكر قبله
    return plan.id


async def of(user_id: int) -> list:
    """خطط الطالب: كم موضوع بكل وحدة، كم خلص، كم عليه لحد اليوم، وكم متأخر."""
    return await db.all(
        """SELECT p.*, COUNT(u.id) AS n, SUM(u.done) AS done, SUM(u.done = 0 AND u.day <= ?1) AS due,
                  SUM(u.done = 0 AND u.day < ?1) AS late FROM syllabuses p JOIN syllabus_units u ON u.plan_id = p.id
           WHERE p.user_id = ?2 GROUP BY p.id ORDER BY p.exam, p.id""", clock.day(), user_id)


async def one(user_id: int, plan_id: int):
    return next((plan for plan in await of(user_id) if plan["id"] == plan_id), None)


async def waiting(plan_id: int, limit: int) -> list:
    """اللي عليه هسه: كل اللي وصل يومه وما خلص، وإذا ماكو فاللي بعده بالدور."""
    rows = await db.all("SELECT * FROM syllabus_units WHERE plan_id = ? AND done = 0 AND day <= ? ORDER BY id LIMIT ?",
                        plan_id, clock.day(), limit)
    return rows or await db.all("SELECT * FROM syllabus_units WHERE plan_id = ? AND done = 0 ORDER BY id LIMIT 1", plan_id)


async def its_turn(plan, unit) -> bool:
    """موضوع إله كم يوم وبدت أيامه (اللي قبله عبر يومه)، لو بعده للأيام الجاية؟"""
    before = await db.value("SELECT MAX(day) FROM syllabus_units WHERE plan_id = ? AND id < ?", plan["id"], unit["id"])
    return not before or before < clock.day()


async def again(plan) -> None:
    """توزيع الباقي من جديد من اليوم لحد الامتحان."""
    async with db.tx():
        rows = await db.all("SELECT id FROM syllabus_units WHERE plan_id = ? AND done = 0 ORDER BY id", plan["id"])
        for row, day in zip(rows, spread(len(rows), clock.today(), date.fromisoformat(plan["exam"])), strict=True):
            await db.run("UPDATE syllabus_units SET day = ? WHERE id = ?", day, row["id"])


async def drop(user_id: int, plan_id: int) -> None:
    async with db.tx():
        if (await db.run("DELETE FROM syllabuses WHERE id = ? AND user_id = ?", plan_id, user_id)).rows:
            await db.run("DELETE FROM syllabus_units WHERE plan_id = ?", plan_id)


async def summary(user_id: int) -> str | None:
    """سطر القائمة: شنو عليه اليوم من خططه."""
    plans = [plan for plan in await of(user_id) if plan["exam"] >= clock.day() and plan["done"] < plan["n"]]
    if not plans:
        return None
    due = sum(plan["due"] for plan in plans)
    names = "، ".join(esc(plan["name"]) for plan in plans if plan["due"] or not due)
    return f"📆 خطتك اليوم: <b>{count(due, 'topic')}</b> ({names})" if due else f"📆 خطتك: ✅ ماشي عليها ({names})"


async def remind(bot: Bot) -> None:
    """بالعصر: مواضيع اليوم من خطته."""
    texts: dict[int, list[str]] = {}
    for row in await db.all(
            """SELECT p.user_id, p.name, SUM(u.day <= ?1) AS due, SUM(u.day < ?1) AS late,
                      (SELECT name FROM syllabus_units WHERE plan_id = p.id AND done = 0 ORDER BY id LIMIT 1) AS first
               FROM syllabuses p JOIN syllabus_units u ON u.plan_id = p.id AND u.done = 0
               JOIN users s ON s.user_id = p.user_id
               WHERE p.exam > ?1 AND s.is_blocked = 0 AND s.last_active_date >= ?2
               GROUP BY p.id HAVING due > 0 ORDER BY p.exam""", clock.day(), clock.day(-QUIET_AFTER)):
        texts.setdefault(row["user_id"], []).append(
            f"📘 <b>{esc(row['name'])}</b>: {count(row['due'], 'topic')}\n     ▫️ {esc(row['first'])}"
            + (f"\n     ⚠️ منهن متأخر: {row['late']}. تگدر توزعهن من جديد" if row["late"] >= 3 else ""))
    markup = kb(btn("📆 افتح خطتي", "syl_menu"), [btn("⏱ ابدي سشن", "timer_menu"), btn("👥 سشن جماعي", "rooms_menu")])
    await send_paced(bot, list(texts), lambda user_id: bot.send_message(
        user_id, "📆 <b>خطتك لليوم</b>\n\n" + "\n".join(texts[user_id]), reply_markup=markup))


async def tidy() -> None:
    """الخطط اللي عبر امتحانها بأسبوعين."""
    await db.run("DELETE FROM syllabuses WHERE exam < ?", clock.day(-14))
    await db.run("DELETE FROM syllabus_units WHERE plan_id NOT IN (SELECT id FROM syllabuses)")
