"""توب السشنات: أقوى السشنات بتيراتها، أقوى الكروبات، أكثر الطلاب، وصفحة كل سشن بأكثر ناس تفاعلوا بيه."""

from datetime import datetime

from aiogram import F, Router
from aiogram.types import CallbackQuery

from bot import clock, people, room_board, rooms
from bot.database import db
from bot.kept import kept
from bot.room_board import MEDALS, name_of
from bot.ui import HOME, LINE, back, btn, clip, count, duration, esc, kb, nick, rtl, show, toast

router = Router()

TOP = 10
TABS = {"": "🔥 هالأسبوع", "_all": "👑 كل الوقت", "_chats": "💬 الكروبات", "_people": "🙋 الطلاب"}


def rank(place: int) -> str:
    return MEDALS[place] if place < 3 else f"{place + 1}."


def badge(minutes: int, tiers=rooms.TIERS) -> str:
    tier = rooms.tier_of(minutes, tiers)[0]
    return f"{tier.icon}{tier.letter} · " if tier else ""


async def stars(limit: int = TOP) -> list:
    """أكثر ناس درسوا بالسشنات هالأسبوع: المسجلين اللي موافقين يبين اسمهم بس."""
    return await db.all(
        """SELECT u.user_id, MAX(p.name) AS name, SUM(p.seconds) / 60 AS minutes, COUNT(*) AS n FROM room_people p
           JOIN rooms r ON r.id = p.room_id JOIN users u ON u.user_id = p.user_id
           WHERE r.phase = 'done' AND r.ended_at >= ? AND p.seconds >= ? AND u.is_registered = 1
             AND u.show_in_leaderboard = 1
           GROUP BY u.user_id ORDER BY minutes DESC, u.user_id LIMIT ?""",
        clock.epoch() - rooms.WEEK, rooms.PAY_FROM, limit)


async def session_lines(days: int | None) -> tuple[list[str], list]:
    rows = await kept(f"rooms:{days}", lambda: rooms.top(days, TOP))
    lines, cells = [], []
    for place, room in enumerate(rows):
        live = " 🟢" if room["phase"] not in rooms.OVER else ""
        lines.append(f"{rank(place)} {badge(room['minutes'])}<b>{esc(name_of(room))}</b>{live}\n"
                     f"     {room['minutes']:,} دقيقة · {count(room['people'], 'student')}")
        cells.append(btn(f"{place + 1}. {clip(name_of(room), 20)}", f"rooms_page_{room['id']}"))
    if lines:
        lines += ["", "اضغط على السشن وشوف أكثر ناس تفاعلوا بيه 👇"]
    return lines, [cells[i:i + 2] for i in range(0, len(cells), 2)]


async def chat_lines() -> list[str]:
    rows = await kept("rooms:chats", lambda: rooms.top_chats(7, TOP))
    return [f"{rank(place)} {badge(row['minutes'], rooms.CHAT_TIERS)}<b>{esc(clip(row['title'], 40))}</b>\n"
            f"     {row['minutes']:,} دقيقة · {count(row['n'], 'session')}" for place, row in enumerate(rows)]


async def people_lines(user_id: int) -> list[str]:
    rows = await kept("rooms:people", stars)
    return [f"{rank(place)} {nick(row['name'])} · <b>{duration(row['minutes'])}</b> ({count(row['n'], 'session')})"
            + (" (إنت)" if row["user_id"] == user_id else "") for place, row in enumerate(rows)]


@router.callback_query(F.data.regexp(r"^rooms_top(_all|_chats|_people)?$"))
async def top(call: CallbackQuery, user) -> None:
    kind = call.data.removeprefix("rooms_top")
    titles = {"": "🏆 <b>توب السشنات</b> · آخر 7 أيام", "_all": "👑 <b>أقوى السشنات</b> · كل الوقت",
              "_chats": "💬 <b>أقوى الكروبات</b> · آخر 7 أيام", "_people": "🙋 <b>أكثر ناس درسوا بالسشنات</b> · آخر 7 أيام"}
    pages: list = []
    if kind == "_chats":
        lines = await chat_lines()
    elif kind == "_people":
        lines = await people_lines(user["user_id"])
    else:
        lines, pages = await session_lines(None if kind else 7)
    if not lines:
        lines = [f"المراكز كلها فارغة. السشن يدخل التوب من {rooms.TIERS[-1].need} دقيقة، سوا كلكم. تكونون أول ناس؟"]
    cells = [btn(f"• {name} •" if key == kind else name, f"rooms_top{key}") for key, name in TABS.items()]
    await show(call, rtl("\n".join([titles[kind], "", *lines])), kb(
        *pages, btn("➕ افتح سشن وادخل التوب", "rm_new"), cells[:2], btn("ℹ️ شنو التير؟", "rooms_tiers"), cells[2:],
        [btn("👥 السشنات", "rooms_menu"), HOME]))


@router.callback_query(F.data == "rooms_tiers")
async def tiers(call: CallbackQuery) -> None:
    lines = ["ℹ️ <b>شنو التير؟</b>", LINE,
             "قوة السشن = مجموع دقايق دراسة كل اللي بيه. يعني كل ما تدخلون أكثر وتدرسون أطول، يصعد التير، "
             "وكل واحد يكمل للأخير ياخذ نقاط زيادة.", LINE, "👥 <b>تير السشن</b>"]
    lines += [f"{tier.icon} <b>{tier.letter}</b>: من {tier.need:,} دقيقة · +{count(tier.bonus, 'point')} لكل واحد كمل"
              for tier in rooms.TIERS]
    lines += [LINE, "💬 <b>تير الكروب</b> (بأسبوع كامل)"]
    lines += [f"{tier.icon} <b>{tier.letter}</b>: من {tier.need:,} دقيقة" for tier in rooms.CHAT_TIERS]
    lines += [LINE, "<i>مثال: 50 طالب درسوا 100 دقيقة = 5,000 دقيقة، تير A.</i>"]
    await show(call, "\n".join(lines), kb(back("rooms_top")))


@router.callback_query(F.data.regexp(r"^rooms_page_\d+$"))
async def page(call: CallbackQuery, user, role) -> None:
    """صفحة السشن: تيره، وأكثر ناس تفاعلوا بيه. الأسماء للي موافقين يبينون بالأوائل بس."""
    room = await rooms.by_id(int(call.data.rsplit("_", 1)[1]))
    owner = role in (people.FOUNDER, people.OWNER)
    if not room or (room["hidden"] and not owner):
        await toast(call, "هالسشن مو موجود", alert=True)
        return
    rows = await rooms.crowd(room)
    live = room["phase"] not in rooms.OVER
    minutes = rooms.strength(rows) if live else room["minutes"]
    studied = [row for row in rows if row["now_s"] >= rooms.PAY_FROM]
    shy = {row["user_id"] for row in await db.all(
        """SELECT p.user_id FROM room_people p LEFT JOIN users u ON u.user_id = p.user_id
           WHERE p.room_id = ? AND COALESCE(u.show_in_leaderboard * u.is_registered, 0) = 0""", room["id"])}
    shown = [row | {"here": True} for row in studied if row["user_id"] not in shy or row["user_id"] == user["user_id"]]
    lines = [*room_board.head_of(room), ""]
    if live:
        turn = f" · الجولة {room['round']} من {room['rounds']}"
        lines.append(f"🟢 <b>شغّال هسه</b>{turn}" if room["began_at"] else "⏳ بعده ما بدا")
    else:
        ended = datetime.fromtimestamp(room["ended_at"], clock.BAGHDAD)
        lines += [f"📅 {ended.day}/{ended.month}/{ended.year} · ⏱ {duration(room['studied_s'] // 60)} دراسة"]
    lines += [f"👥 {count(len(studied), 'student')}" if studied else "👥 بعد محد كمل 5 دقايق",
              room_board.power_line(room, minutes) or ""]
    if shown:
        lines += ["", "🏅 <b>الأكثر تفاعل</b>", *room_board.people_block(shown, TOP, user["user_id"])]
    if hidden := len(studied) - len(shown):
        lines.append(f"<i>وياهم {count(hidden, 'student')} ما يحبون يبين اسمهم</i>")
    lines += ["", "<i>🔥 يشجع · 🎯 كمل هدفه · 👮 مشرف</i>"] if shown else []
    await show(call, rtl("\n".join(lines)), kb(
        btn("🙋 أدخل السشن", f"rp_in_{room['code']}") if live and room["kind"] == "bot" and not room["locked"] else None,
        btn("👁 رجعه للتوب" if room["hidden"] else "🙈 اخفيه من التوب", f"rx_room_{room['id']}") if owner else None,
        [back("rooms_top"), HOME]))
