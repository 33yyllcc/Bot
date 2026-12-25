"""نهاية الأسبوع ونهاية الشهر: منو أكثر المتفاعلين، ومنو جمع نقاط، وأقوى السشنات والكروبات.

كل تقرير ينحسب مرة وحدة، ومنه تطلع رسالتين: منشور كامل للقناة، ورسالة أقصر لكل طالب بيها مركزه هو.
"""

from datetime import datetime, timedelta
from typing import NamedTuple

from aiogram import Bot

from bot import channel, clock, points, rooms
from bot.broadcaster import send_paced
from bot.database import db
from bot.room_board import MEDALS, name_of
from bot.ui import LINE, btn, clip, count, duration, esc, kb, link, nick, rtl, short_name

MONTHS = ("كانون الثاني", "شباط", "آذار", "نيسان", "أيار", "حزيران", "تموز", "آب", "أيلول", "تشرين الأول",
          "تشرين الثاني", "كانون الأول")
VISIBLE = "u.is_registered = 1 AND u.show_in_leaderboard = 1"


class Report(NamedTuple):
    kind: str  # week أو month
    since: str
    scores: list  # كل اللي جمعوا نقاط: (user_id, name, total) مرتبين
    studied: list
    joined: list
    clever: list
    sessions: list
    chats: list
    totals: dict


def since(kind: str) -> str:
    return clock.day(-6) if kind == "week" else clock.today().replace(day=1).isoformat()


async def make(kind: str) -> Report:
    first = since(kind)
    start = int(datetime.fromisoformat(first).replace(tzinfo=clock.BAGHDAD).timestamp())
    days = (clock.today() - datetime.fromisoformat(first).date()).days + 1
    scores = await db.slow.all(
        f"""SELECT u.user_id, u.full_name AS name, SUM(p.amount) AS total FROM points_log p
            JOIN users u ON u.user_id = p.user_id WHERE p.day >= ? AND {VISIBLE}
            GROUP BY u.user_id ORDER BY total DESC, u.user_id""", first)
    studied = await db.slow.all(
        f"""SELECT u.user_id, u.full_name AS name, SUM(s.minutes_studied) AS minutes FROM study_history s
            JOIN users u ON u.user_id = s.user_id WHERE s.session_date >= ? AND {VISIBLE}
            GROUP BY u.user_id ORDER BY minutes DESC, u.user_id LIMIT 5""", first)
    joined = await db.slow.all(
        f"""SELECT u.user_id, u.full_name AS name, SUM(p.seconds) / 60 AS minutes, COUNT(*) AS n FROM room_people p
            JOIN rooms r ON r.id = p.room_id JOIN users u ON u.user_id = p.user_id
            WHERE r.phase = 'done' AND r.ended_at >= ? AND p.seconds >= ? AND {VISIBLE}
            GROUP BY u.user_id ORDER BY n DESC, minutes DESC, u.user_id LIMIT 5""", start, rooms.PAY_FROM)
    clever = await db.slow.all(
        f"""SELECT u.user_id, u.full_name AS name, SUM(s.good) AS good FROM contest_scores s
            JOIN contests c ON c.id = s.contest_id JOIN users u ON u.user_id = s.user_id
            WHERE c.ended_at >= ? AND {VISIBLE} GROUP BY u.user_id HAVING good > 0
            ORDER BY good DESC, SUM(s.ms) LIMIT 3""", start)
    totals = {
        "students": await db.slow.value("SELECT COUNT(DISTINCT user_id) FROM points_log WHERE day >= ?", first),
        "minutes": await db.slow.value("SELECT SUM(minutes_studied) FROM study_history WHERE session_date >= ?", first,
                                       default=0),
        "sessions": await db.slow.value(
            "SELECT COUNT(*) FROM rooms WHERE phase = 'done' AND kind != 'library' AND people > 0 AND ended_at >= ?",
            start),
        "answers": await db.slow.value("""SELECT SUM(total_questions) FROM scores_history
                                          WHERE finished = 1 AND attempt_date >= ?""", first, default=0)}
    return Report(kind, first, scores, studied, joined, clever, await rooms.top(days, 3), await rooms.top_chats(days, 3),
                  totals)


def _name(row) -> str:
    return nick(short_name(row["name"]), 30)


def _mark(place: int) -> str:
    return MEDALS[place] if place < 3 else f"{place + 1}."


def head(report: Report, over: bool = True) -> str:
    today = clock.today()
    if not over:
        return f"🏆 <b>توب {'الأسبوع' if report.kind == 'week' else 'شهر ' + MONTHS[today.month - 1]}</b> 🇮🇶\n<i>لحد هسه</i>"
    if report.kind == "month":
        return f"🗓 <b>حصاد شهر {MONTHS[today.month - 1]}</b> 🇮🇶"
    first = today - timedelta(days=6)
    return f"🏆 <b>حصاد الأسبوع</b> 🇮🇶\n<i>{first.day}/{first.month} لحد {today.day}/{today.month}</i>"


def _session(room) -> str:
    tier = rooms.tier_of(room["minutes"])[0]
    return (f"{tier.icon} تير {tier.letter} · <b>{esc(clip(name_of(room), 40))}</b>\n"
            f"     {room['minutes']:,} دقيقة · {count(room['people'], 'student')}")


def for_channel(report: Report, over: bool = True) -> str:
    """المنشور الكامل. كل قسم داخل إطار، والقسم الفارغ ما يطلع. over: خلصت المدة، لو المالك دا ينشره بنصها."""
    parts = [
        ("⭐ <b>أكثر المتفاعلين</b> (نقاط)", [f"{_mark(n)} {_name(row)} · <b>{row['total']:,}</b>"
                                            for n, row in enumerate(report.scores[:10])]),
        ("👥 <b>أكثر المشاركين بالسشنات</b>", [
            f"{_mark(n)} {_name(row)} · {count(row['n'], 'session')} · {duration(row['minutes'])}"
            for n, row in enumerate(report.joined)]),
        ("⏱ <b>أكثر ناس درسوا</b>", [f"{_mark(n)} {_name(row)} · {duration(row['minutes'])}"
                                    for n, row in enumerate(report.studied)]),
        ("🧠 <b>أشطر ناس بالمسابقات</b>", [f"{_mark(n)} {_name(row)} · {count(row['good'], 'answer')} صح"
                                         for n, row in enumerate(report.clever)]),
        ("🔥 <b>أعلى التيرات</b>", [_session(room) for room in report.sessions]),
        ("💬 <b>أقوى الكروبات</b>", [f"{_mark(n)} <b>{esc(clip(row['title'], 40))}</b> · {row['minutes']:,} دقيقة"
                                   for n, row in enumerate(report.chats)])]
    lines = [head(report, over), LINE]
    for title, rows in parts:
        if rows:
            lines += [title, f"<blockquote>{chr(10).join(rows)}</blockquote>"]
    totals, week = report.totals, report.kind == "week"
    facts = [f"🙋 {count(totals['students'], 'student')} تفاعلوا" if totals["students"] else None,
             f"📖 {duration(totals['minutes'])} دراسة" if totals["minutes"] else None,
             f"👥 {count(totals['sessions'], 'session')} جماعي" if totals["sessions"] else None,
             f"✍️ {count(totals['answers'], 'question')} انحل" if totals["answers"] else None]
    if any(facts):
        lines += [LINE, "📊 <b>كلنا سوا</b>", *[fact for fact in facts if fact]]
    end = ("بعد أكو وقت، والمراكز تتغير بأي لحظة." if not over else
           f"{'الأسبوع الجديد يبدي هسه' if week else 'الشهر الجديد يبدي من باچر'}، والمراكز فارغة تنتظركم.")
    lines += [LINE, f"👏 عاشت إيدكم! {end}"]
    return rtl("\n".join(lines))


def for_student(report: Report, user_id: int, places: dict[int, int]) -> str:
    """رسالة الطالب: الأوائل باختصار، ومركزه هو."""
    lines = [head(report), LINE, "⭐ <b>أكثر المتفاعلين</b>"]
    lines += [f"{_mark(n)} {_name(row)} · <b>{count(row['total'], 'point')}</b>"
              for n, row in enumerate(report.scores[:3])]
    if report.joined:
        best = report.joined[0]
        lines += ["", f"👥 أكثر مشاركة بالسشنات: {_name(best)} · <b>{count(best['n'], 'session')}</b>"]
    if report.studied:
        lines.append(f"⏱ أكثر دراسة: {_name(report.studied[0])} · <b>{duration(report.studied[0]['minutes'])}</b>")
    if report.sessions:
        room = report.sessions[0]
        tier = rooms.tier_of(room["minutes"])[0]
        lines.append(f"🔥 أعلى تير: <b>{esc(name_of(room))}</b> · {tier.icon} تير {tier.letter}")
    if report.chats:
        lines.append(f"💬 أقوى كروب: <b>{esc(report.chats[0]['title'])}</b> · {report.chats[0]['minutes']:,} دقيقة")
    lines.append(LINE)
    place = places.get(user_id)
    span = "هالأسبوع" if report.kind == "week" else "هالشهر"
    if place is None:
        lines.append(f"📌 اسمك مو بالقائمة {span}. الجديد يبدي هسه، ومكانك بيناتهم ينتظرك.")
    else:
        total = report.scores[place]["total"]
        if place < 3:
            lines.append(f"🎉 <b>إنت {_mark(place)} على العراق {span}!</b> عاشت إيدك 👏")
        lines.append(f"📌 مركزك: <b>{place + 1:,}</b> من {len(report.scores):,} · {count(total, 'point')}")
    return rtl("\n".join(lines))


async def finish(bot: Bot, kind: str) -> None:
    """خلص الأسبوع (أو الشهر): منشور القناة، رسالة لكل طالب، ووسام لأول ثلاثة."""
    report = await make(kind)
    if not report.scores:
        return
    if channel.wants(kind):
        await channel.post(bot, kind, for_channel(report), await channel.open_bot(bot))
    places = {row["user_id"]: place for place, row in enumerate(report.scores)}
    home = channel.home()
    markup = kb(btn("👥 سشن جماعي", "rooms_menu"),
                [btn("🏆 شوف مركزك", f"leaderboard_{kind}"), btn("🎁 ادعُ ربعك", "invite_menu")],
                link("📣 الحصاد كامل بالقناة", home["url"]) if home and channel.wants(kind) else None)
    users = [row["user_id"] for row in await db.all(
        "SELECT user_id FROM users WHERE daily_alerts = 1 AND is_registered = 1 AND is_blocked = 0")]
    await send_paced(bot, users, lambda user_id: bot.send_message(
        user_id, for_student(report, user_id, places), reply_markup=markup))
    for row in report.scores[:3]:
        await points.celebrate(bot, row["user_id"], "a60" if kind == "week" else "a61")


async def week(bot: Bot) -> None:
    if clock.today().weekday() == 4:  # الجمعة
        await finish(bot, "week")


async def month(bot: Bot) -> None:
    if (clock.today() + timedelta(days=1)).day == 1:
        await finish(bot, "month")
