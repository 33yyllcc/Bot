"""المستخدمين: الحساب، الستريك، الرتب، وحذف الحساب بالكامل."""

import hashlib
import hmac
import secrets
from datetime import date

from aiogram.types import User

from bot import clock
from bot.config import config
from bot.database import db
from bot.store import store

FOUNDER, OWNER, ADMIN = "founder", "owner", "admin"
ROLE_NAMES = {FOUNDER: "المؤسس 👑", OWNER: "مالك 👑", ADMIN: "أدمن 🛠"}
MAX_SHIELDS = 2

_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # بدون الحروف اللي تتشابه


def new_code(length: int = 8) -> str:
    return "".join(secrets.choice(_LETTERS) for _ in range(length))


async def get(user_id: int):
    return await db.one("SELECT * FROM users WHERE user_id = ?", user_id)


async def role_of(user_id: int) -> str | None:
    if user_id == config.founder_id:
        return FOUNDER
    role = await db.value("SELECT role FROM staff WHERE user_id = ?", user_id)
    return role if role in (OWNER, ADMIN) else None


async def touch(person: User):
    """يسجل المستخدم إذا جديد، ويحدّث اسمه ويوزره إذا تغيروا. يرجع سطره."""
    username = f"@{person.username}" if person.username else None
    user = await get(person.id)
    if user is None:
        await db.run(
            "INSERT OR IGNORE INTO users (user_id, first_name, username, show_in_leaderboard) VALUES (?, ?, ?, 0)",
            person.id, person.first_name, username,
        )
    elif user["banned"]:
        return user
    elif (user["first_name"], user["username"], user["is_blocked"]) != (person.first_name, username, 0):
        await db.run(
            "UPDATE users SET first_name = ?, username = ?, is_blocked = 0 WHERE user_id = ?",
            person.first_name, username, person.id,
        )
    else:
        return user
    return await get(person.id)


def next_streak(last: str | None, streak: int, shields: int, today: date) -> tuple[int, int, int]:
    """(الستريك الجديد، الدروع الباقية، أيام الغياب). الدرع يغطي يوم غياب واحد."""
    if not last:
        return 1, shields, 0
    away = (today - date.fromisoformat(str(last)[:10])).days
    if away == 1:
        streak += 1
    elif away == 2 and shields > 0:
        streak, shields = streak + 1, shields - 1
    else:
        streak = 1
    if streak % 7 == 0:
        shields = min(shields + 1, MAX_SHIELDS)
    return streak, shields, away


async def check_in(user) -> tuple[object, list[str]]:
    """أول دخول باليوم: يحسب الستريك. يرجع السطر الجديد والأوسمة اللي صارت."""
    today = clock.today()
    last = str(user["last_active_date"] or "")[:10]
    if last >= today.isoformat():
        return user, []
    streak, shields, away = next_streak(last or None, user["current_streak"] or 0, user["shields"] or 0, today)
    await db.run(
        """UPDATE users SET current_streak = ?, longest_streak = MAX(COALESCE(longest_streak, 0), ?), shields = ?,
           last_active_date = ? WHERE user_id = ?""",
        streak, streak, shields, today.isoformat(), user["user_id"],
    )
    badges = []
    if away == 2 and streak > 1:
        badges.append("a42")
    if away >= 7:
        badges.append("a37")
    return await get(user["user_id"]), badges


async def remember_link(user_id: int, payload: str) -> None:
    """رابط ينفتح أول ما يكمل التسجيل أو الاشتراك."""
    await db.run("UPDATE users SET pending_link = ? WHERE user_id = ?", payload, user_id)


async def invite_code(user_id: int) -> str:
    code = await db.value("SELECT invite_code FROM users WHERE user_id = ?", user_id)
    if not code:
        code = new_code()
        await db.run("UPDATE users SET invite_code = ? WHERE user_id = ?", code, user_id)
    return code


async def find(text: str):
    """طالب مسجل بالآيدي أو باليوزر."""
    text = text.strip().lstrip("@")
    if text.isascii() and text.isdigit() and len(text) < 16:
        return await db.one("SELECT * FROM users WHERE user_id = ? AND is_registered = 1", int(text))
    return await db.one(
        "SELECT * FROM users WHERE username = ? COLLATE NOCASE AND is_registered = 1", f"@{text}"
    )


def left_mark(user_id: int) -> str:
    """بصمة ما ينعرف منها صاحبها: بس نعرف إن هالحساب انحذف قبل، حتى ما تنحسب دعوته مرتين."""
    if not (salt := store.get("salt")):
        salt = secrets.token_hex(16)
        store.set(salt=salt)
    return hmac.new(salt.encode(), str(user_id).encode(), hashlib.sha256).hexdigest()


async def was_here(user_id: int) -> bool:
    return bool(await db.value("SELECT 1 FROM left_marks WHERE mark = ?", left_mark(user_id)))


async def forget(user_id: int) -> None:
    """حذف الحساب: ولا سطر يبقى باسم الطالب."""
    from bot.groups import leave  # هنا حتى ما يصير استيراد دائري

    await leave(user_id)
    async with db.tx():
        await db.run("INSERT OR IGNORE INTO left_marks VALUES (?, ?)", left_mark(user_id), clock.day())
        await db.run("UPDATE users SET study_buddy_id = NULL WHERE study_buddy_id = ?", user_id)
        await db.run("DELETE FROM buddy_requests WHERE from_id = ? OR to_id = ?", user_id, user_id)
        await db.run("UPDATE users SET invited_by = NULL WHERE invited_by = ?", user_id)
        await db.run("UPDATE rooms SET host_id = NULL WHERE host_id = ?", user_id)
        await db.run("DELETE FROM cards WHERE deck_id IN (SELECT id FROM decks WHERE user_id = ?)", user_id)
        await db.run("DELETE FROM decks WHERE user_id = ?", user_id)
        await db.run("DELETE FROM syllabus_units WHERE plan_id IN (SELECT id FROM syllabuses WHERE user_id = ?)", user_id)
        await db.run("DELETE FROM syllabuses WHERE user_id = ?", user_id)
        await db.run("DELETE FROM fsm WHERE key LIKE ?", f"%:{user_id}")
        for table in ("users", "daily_answers_log", "student_tasks", "study_timers", "study_history", "time_capsules",
                      "user_achievements", "points_log", "counters", "group_requests", "exams.scores_history",
                      "paused_exams", "staff", "channel_joins", "room_people",
                      "mistakes", "lessons", "contest_scores", "countdown_people"):
            await db.run(f"DELETE FROM {table} WHERE user_id = ?", user_id)  # أسماء ثابتة من السطر اللي فوق
