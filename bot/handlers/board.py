"""لوحة الأوائل: الكل، هالأسبوع، والمجموعات. بس اللي موافق يبين، وبأول اسمين."""

import time

from aiogram import F, Router
from aiogram.types import CallbackQuery

from bot import clock, groups, invites, points
from bot.database import db
from bot.ui import BLUE, GREEN, HOME, btn, count, esc, kb, short_name, show

router = Router()

TOP, KEEP = 10, 60
MEDALS = ("🥇", "🥈", "🥉")
_kept: dict[str, tuple[float, list]] = {}

QUERIES = {
    "all": """SELECT user_id AS id, full_name AS name, total_points AS total FROM users
              WHERE is_registered = 1 AND show_in_leaderboard = 1 AND total_points > 0
              ORDER BY total_points DESC, user_id LIMIT ?""",
    "week": """SELECT u.user_id AS id, u.full_name AS name, SUM(p.amount) AS total
               FROM points_log p JOIN users u ON u.user_id = p.user_id
               WHERE p.day >= :since AND u.is_registered = 1 AND u.show_in_leaderboard = 1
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


def forget_kept() -> None:
    _kept.clear()


async def ranking(kind: str) -> list:
    """النتيجة تنحفظ دقيقة، فألف طالب يفتحون اللوحة سوا ما يتعبون السيرفر."""
    kept = _kept.get(kind)
    if kept and time.monotonic() - kept[0] < KEEP:
        return kept[1]
    sql = QUERIES[kind].replace(":since", f"'{clock.day(-6)}'")
    rows = await db.all(sql, TOP)
    _kept[kind] = (time.monotonic(), rows)
    return rows


async def my_place(kind: str, user) -> str:
    if kind == "groups":
        group = await groups.group_of(user["user_id"])
        if not group:
            return "إنت بعدك مو بمجموعة."
        total = await db.value(
            "SELECT SUM(u.total_points) FROM group_members m JOIN users u ON u.user_id = m.user_id WHERE m.group_id = ?",
            group["id"], default=0)
        above = await db.value(
            """SELECT COUNT(*) FROM (SELECT SUM(u.total_points) AS total FROM group_members m
               JOIN users u ON u.user_id = m.user_id GROUP BY m.group_id) WHERE total > ?""", total)
        return f"📌 مجموعتك: المركز <b>{above + 1}</b> ({count(total, 'point')})"
    if not user["show_in_leaderboard"]:
        return "🙈 إنت مخفي من اللوحة. تگدر تبين نفسك من الإعدادات."
    if kind == "invites":
        total = await invites.total(user["user_id"])
        if not total:
            return "🎁 بعدك ما دعيت أحد. رابطك ينتظرك 👇"
        above = await db.value(
            """SELECT COUNT(*) FROM (SELECT COUNT(*) AS total FROM users i JOIN users u ON u.user_id = i.invited_by
               WHERE i.invite_paid = 1 AND u.show_in_leaderboard = 1 GROUP BY i.invited_by) WHERE total > ?""", total)
        return f"📌 مركزك: <b>{above + 1}</b> ({count(total, 'invite')})"
    if kind == "week":
        total = await db.value("SELECT SUM(amount) FROM points_log WHERE user_id = ? AND day >= ?",
                               user["user_id"], clock.day(-6), default=0)
        above = await db.value(
            """SELECT COUNT(*) FROM (SELECT SUM(p.amount) AS total FROM points_log p JOIN users u ON u.user_id = p.user_id
               WHERE p.day >= ? AND u.show_in_leaderboard = 1 GROUP BY p.user_id) WHERE total > ?""",
            clock.day(-6), total)
    else:
        total = user["total_points"] or 0
        above = await db.value(
            """SELECT COUNT(*) FROM users WHERE is_registered = 1 AND show_in_leaderboard = 1 AND total_points > ?""",
            total)
    return f"📌 مركزك: <b>{above + 1}</b> ({count(total, 'point')})"


@router.callback_query(F.data.regexp(r"^leaderboard(_week|_groups|_invites)?$"))
async def board(call: CallbackQuery, user) -> None:
    await points.visit(user["user_id"], "board")
    kind = call.data.partition("_")[2] or "all"
    titles = {"all": "أوائل العراق", "week": "أوائل هالأسبوع", "groups": "أقوى المجموعات", "invites": "أكثر الداعين"}
    rows = await ranking(kind)
    lines = [f"🏆 <b>{titles[kind]}</b> 🇮🇶", ""]
    for place, row in enumerate(rows):
        name = esc(row["name"] if kind == "groups" else short_name(row["name"]))
        mark = MEDALS[place] if place < 3 else f"{place + 1}."
        mine = " ← إنت" if kind != "groups" and row["id"] == user["user_id"] else ""
        lines.append(f"{mark} {name} · <b>{count(row['total'], UNITS.get(kind, 'point'))}</b>{mine}")
    if not rows:
        lines.append("المراكز كلها فارغة. تكون أول واحد؟")
    lines += ["", await my_place(kind, user)]
    tabs = [("all", "الكل"), ("week", "الأسبوع"), ("groups", "المجموعات"), ("invites", "الداعين")]
    cells = [btn(f"• {name} •" if key == kind else name, "leaderboard" + ("" if key == "all" else f"_{key}"),
                 BLUE if key == kind else None) for key, name in tabs]
    action = (btn("🎁 ادعُ ربعك", "invite_menu", GREEN) if kind == "invites"
              else btn("🤝 مجموعتي", "group_menu", GREEN) if kind == "groups" else btn("📝 أجمع نقاط", "exams_menu", GREEN))
    await show(call, "\n".join(lines), kb(cells[:2], cells[2:], action, HOME))
