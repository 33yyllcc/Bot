"""لوحة الأوائل: الكل، هالأسبوع، والمجموعات. بس اللي موافق يبين، وبأول اسمين."""

from bisect import bisect_right

from aiogram import F, Router
from aiogram.types import CallbackQuery

from bot import clock, contests, groups, invites, mistakes, points, rooms
from bot.database import db
from bot.handlers.exams import QUICK_A_DAY
from bot.kept import kept
from bot.store import store
from bot.ui import HOME, LINE, back, btn, count, kb, nick, rtl, short_name, show

router = Router()

TOP = 10
MEDALS = ("🥇", "🥈", "🥉")

QUERIES = {
    "all": """SELECT user_id AS id, full_name AS name, total_points AS total FROM users
              WHERE is_registered = 1 AND show_in_leaderboard = 1 AND total_points > 0
              ORDER BY total_points DESC, user_id LIMIT ?""",
    "week": """SELECT u.user_id AS id, u.full_name AS name, SUM(p.amount) AS total
               FROM points_log p JOIN users u ON u.user_id = p.user_id
               WHERE p.day >= :since AND u.is_registered = 1 AND u.show_in_leaderboard = 1
               GROUP BY u.user_id ORDER BY total DESC, u.user_id LIMIT ?""",
    "month": """SELECT u.user_id AS id, u.full_name AS name, SUM(p.amount) AS total
                FROM points_log p JOIN users u ON u.user_id = p.user_id
                WHERE p.day >= :month AND u.is_registered = 1 AND u.show_in_leaderboard = 1
                GROUP BY u.user_id ORDER BY total DESC, u.user_id LIMIT ?""",
    "groups": """SELECT g.id, g.name, SUM(u.total_points) AS total FROM study_groups g
                 JOIN group_members m ON m.group_id = g.id JOIN users u ON u.user_id = m.user_id
                 GROUP BY g.id HAVING total > 0 ORDER BY total DESC, g.id LIMIT ?""",
    "invites": """SELECT u.user_id AS id, u.full_name AS name, COUNT(*) AS total FROM users i
                  JOIN users u ON u.user_id = i.invited_by
                  WHERE i.invite_paid = 1 AND u.is_registered = 1 AND u.show_in_leaderboard = 1
                  GROUP BY u.user_id ORDER BY total DESC, u.user_id LIMIT ?""",
}
UNITS = {"invites": "invite"}


async def ranking(kind: str) -> list:
    return await kept(f"board:{kind}", lambda: db.slow.all(_query(kind), TOP))


def first_of_month() -> str:
    return clock.today().replace(day=1).isoformat()


def _query(kind: str) -> str:
    return QUERIES[kind].replace(":since", f"'{clock.day(-6)}'").replace(":month", f"'{first_of_month()}'")


async def above(kind: str, total: int) -> int:
    """كم واحد فوگ هالمجموع. أرقام الكل تنحسب مرة بالدقيقة، والمركز ينلگي منها مباشرة."""
    async def totals() -> list[int]:
        return sorted(row["total"] for row in await db.slow.all(f"SELECT total FROM ({_query(kind)})", -1))

    everyone = await kept(f"places:{kind}", totals)
    return len(everyone) - bisect_right(everyone, total)


async def my_place(kind: str, user) -> str:
    if kind == "groups":
        group = await groups.group_of(user["user_id"])
        if not group:
            return "إنت بعدك مو بمجموعة."
        total = await db.value(
            "SELECT SUM(u.total_points) FROM group_members m JOIN users u ON u.user_id = m.user_id WHERE m.group_id = ?",
            group["id"], default=0)
        return f"📌 مجموعتك: المركز <b>{await above(kind, total) + 1}</b> ({count(total, 'point')})"
    if not user["show_in_leaderboard"]:
        return "🙈 إنت مخفي من اللوحة. تگدر تبين نفسك من الإعدادات."
    if kind == "invites":
        total = await invites.total(user["user_id"])
        if not total:
            return "🎁 بعدك ما دعيت أحد. رابطك ينتظرك 👇"
        return f"📌 مركزك: <b>{await above(kind, total) + 1}</b> ({count(total, 'invite')})"
    if kind in ("week", "month"):
        total = await db.value("SELECT SUM(amount) FROM points_log WHERE user_id = ? AND day >= ?",
                               user["user_id"], clock.day(-6) if kind == "week" else first_of_month(), default=0)
    else:
        total = user["total_points"] or 0
    return f"📌 مركزك: <b>{await above(kind, total) + 1}</b> ({count(total, 'point')})"


@router.callback_query(F.data.regexp(r"^leaderboard(_week|_month|_groups|_invites)?$"))
async def board(call: CallbackQuery, user) -> None:
    await points.visit(user["user_id"], "board")
    kind = call.data.partition("_")[2] or "all"
    titles = {"all": "أوائل العراق", "week": "أوائل هالأسبوع", "month": "أوائل هالشهر",
              "groups": "أقوى المجموعات", "invites": "أكثر الداعين"}
    rows = await ranking(kind)
    lines = [f"🏆 <b>{titles[kind]}</b> 🇮🇶", ""]
    for place, row in enumerate(rows):
        name = nick(row["name"], 40) if kind == "groups" else nick(short_name(row["name"]), 30)
        mark = MEDALS[place] if place < 3 else f"{place + 1}."
        mine = " (إنت)" if kind != "groups" and row["id"] == user["user_id"] else ""
        lines.append(f"{mark} {name} · <b>{count(row['total'], UNITS.get(kind, 'point'))}</b>{mine}")
    if not rows:
        lines.append("المراكز كلها فارغة. تكون أول واحد؟")
    lines += ["", await my_place(kind, user)]
    tabs = [("all", "الكل"), ("week", "الأسبوع"), ("month", "الشهر"), ("groups", "المجموعات"), ("invites", "الداعين")]
    cells = [btn(f"• {name} •" if key == kind else name, "leaderboard" + ("" if key == "all" else f"_{key}"))
             for key, name in tabs]
    action = (btn("🎁 ادعُ ربعك", "invite_menu") if kind == "invites"
              else btn("🤝 مجموعتي", "group_menu") if kind == "groups" else btn("📝 أجمع نقاط", "exams_menu"))
    await show(call, rtl("\n".join(lines)), kb(cells[:2], action, cells[2:4], [cells[4], btn("👥 توب السشنات", "rooms_top")],
                                               btn("ℹ️ شلون أجمع نقاط؟", "points_how"), HOME))


@router.callback_query(F.data == "points_how")
async def how(call: CallbackQuery, user) -> None:
    """كل مصدر نقاط وحده باليوم، والألقاب كلها: الطالب يعرف وين واصل وشنو يحتاج."""
    total, each = user["total_points"] or 0, store.get("room_points", rooms.BONUS_POINTS)
    ways = [
        f"⏱ الدراسة: نقطة كل {points.STUDY_MINUTES_PER_POINT} دقيقة · حدها {points.STUDY_POINTS_A_DAY}",
        f"👥 تكمل سشن جماعي: {count(each, 'point')} كل {rooms.BONUS_EVERY} دقيقة + نقاط التير · "
        f"حدها {rooms.BONUS_A_DAY}" if each else None,
        f"✍️ امتحان لأول مرة: نقطة لكل جوابين صح · حدها {points.EXAM_POINTS_A_DAY}",
        f"⚡ امتحان سريع: نقطة لكل جوابين صح · حدها {QUICK_A_DAY}",
        f"🧠 مسابقة الكروب: نقطة لكل جوابين صح، والفائز +{contests.PRIZE} · حدها {contests.A_DAY}",
        f"⭐ تحدي اليوم: +{points.DAILY_POINTS}",
        f"🎯 هدف اليوم: +{points.GOAL_POINTS}",
        f"🩹 تصحيح غلطة: +1 · حدها {mistakes.A_DAY}",
        f"🎁 صديق يسجل من رابطك: +{invites.INVITER_POINTS} · لأول {invites.PAID_A_DAY} باليوم"]
    titles = [f"{'✅' if total >= need else '🔒'} {name} · {need:,}" for need, name in points.TITLES]
    title, following = points.title_of(total)
    left = f"باقيلك <b>{count(following - total, 'point')}</b> للّقب الجاي." if following else "وصلت لأعلى لقب بالبوت 🔱"
    await show(call, "\n".join(["ℹ️ <b>شلون تجمع نقاط؟</b>", "<i>الحد = أعلى شي باليوم</i>", LINE,
                                *[way for way in ways if way], LINE, "🎖 <b>الألقاب</b>", *titles, LINE,
                                f"إنت هسه: <b>{title}</b> · {count(total, 'point')}", left]),
               kb(btn("👥 السشنات الجماعية", "rooms_menu"), back("leaderboard", "🏆 الأوائل"), HOME))
