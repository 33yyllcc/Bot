"""السشن الجماعي: مؤقت واحد للكل، بيه جولات دراسة واستراحات.

- منو فتحه (kind): bot طالب من البوت، group كروب تليگرام، team مجموعة الربع بالبوت، library المكتبة المفتوحة.
- المراحل (phase): wait ينتظر البداية، study، rest، paused، وبالأخير done أو cancelled.
- كل مرحلة محفوظ وقت نهايتها، فإعادة التشغيل ما تضيّع شي.
- دقايق كل واحد تنحسب من وجوده هو، ووقت الدراسة بس: الوقفة والاستراحة ما تنحسب.
- قوة السشن = مجموع دقايق الكل، وعليها التير: كل ما يدخلون ناس أكثر يصعد، وتزيد نقاط اللي يكملون.

هذا الملف حساب وحفظ بس. الرسائل والبطاقات بـ room_board.py.
"""

from typing import NamedTuple

from bot import clock, people, points, study
from bot.database import db
from bot.store import store

STUDY, REST, ROUNDS = (5, 180), (0, 60), (1, 12)
PLANS = [(25, 5, 4), (50, 10, 2), (45, 15, 3), (90, 20, 2)]
LIBRARY_PLAN = (50, 10, 12)
MAX_PEOPLE = 500
LONGEST = 4 * 3600  # أطول مرحلة بعد الزيادة

FIRST_WAIT = 60  # خلص الانتظار ومحد داخل: أول واحد يدخل يبدي بعده بدقيقة
NOBODY_LIMIT = 30 * 60  # سشن كروب محد دخله
WAIT_LIMIT = 24 * 3600  # سشن من البوت وصاحبه ما بداه
PAUSE_LIMIT = 3600
EMPTY_LIMIT = 10 * 60
LATE = 60  # البوت تأخر أقل من دقيقة: المرحلة الجاية تبدي من وقتها الأصلي
PAY_FROM = study.KEEP_FROM * 60
MISSES = 2  # استراحتين ورا بعض بدون ولا ضغطة: عداده يوگف لحد ما يگول «موجود»
CHEER_EVERY = 60
REMIND = 5 * 60  # سشن إله موعد: تذكير قبله

BONUS_EVERY = 25  # دقيقة
BONUS_POINTS = 3
BONUS_TOP = 30
BONUS_A_DAY = 60
BONUS_SHARE = 0.8

LIVE = "('wait', 'study', 'rest', 'paused')"
OVER = ("done", "cancelled")


class Tier(NamedTuple):
    letter: str
    need: int  # مجموع دقايق الكل
    icon: str
    bonus: int = 0  # نقاط فوگ جائزة الإكمال، لكل واحد كمل


TIERS = (Tier("S", 3000, "👑", 15), Tier("A", 1200, "💎", 10), Tier("B", 500, "🚀", 7), Tier("C", 200, "⚡", 4),
         Tier("D", 60, "🌱", 2))
CHAT_TIERS = (Tier("S", 12000, "👑"), Tier("A", 5000, "💎"), Tier("B", 1800, "🚀"), Tier("C", 600, "⚡"),
              Tier("D", 150, "🌱"))  # الكروب بأسبوع كامل


def tier_of(minutes: int, tiers: tuple[Tier, ...] = TIERS) -> tuple[Tier | None, Tier | None]:
    """(التير الحالي، التير الجاي)."""
    return (next((tier for tier in tiers if minutes >= tier.need), None),
            next((tier for tier in reversed(tiers) if minutes < tier.need), None))


def bonus_of(studied_s: int) -> int:
    """جائزة الإكمال بدون التير: كم نقطة عن كل 25 دقيقة دراسة."""
    return min(((studied_s + LATE) // 60) // BONUS_EVERY * store.get("room_points", BONUS_POINTS), BONUS_TOP)


def plan_bonus(room) -> int:
    return bonus_of(room["study"] * room["rounds"] * 60)


# ---------------------------------------------------------------- القراءة

async def by_id(room_id: int):
    return await db.one("SELECT * FROM rooms WHERE id = ?", room_id)


async def get(code: str):
    return await db.one("SELECT * FROM rooms WHERE code = ?", code.upper())


async def live() -> list:
    return await db.all(f"SELECT * FROM rooms WHERE phase IN {LIVE} ORDER BY id")


async def of_user(user_id: int):
    """السشن اللي هو بيه هسه."""
    return await db.one(
        f"""SELECT r.* FROM rooms r JOIN room_people p ON p.room_id = r.id
            WHERE p.user_id = ? AND p.state IN ('in', 'idle') AND r.phase IN {LIVE} ORDER BY r.id DESC LIMIT 1""", user_id)


async def hosted(user_id: int) -> list:
    """سشناته الشغّالة: اللي فتحها أو مشرف بيها (من البوت، لأن سشن الكروب لأدمنيته)."""
    return await db.all(
        f"""SELECT r.* FROM rooms r LEFT JOIN room_people p ON p.room_id = r.id AND p.user_id = ?
            WHERE r.phase IN {LIVE} AND r.kind IN ('bot', 'team') AND (r.host_id = ? OR p.admin = 1)
            ORDER BY r.id DESC LIMIT 5""", user_id, user_id)


async def of_chat(chat_id: int):
    return await db.one(f"SELECT * FROM rooms WHERE chat_id = ? AND phase IN {LIVE} ORDER BY id DESC LIMIT 1", chat_id)


async def of_team(team_id: int):
    return await db.one(f"SELECT * FROM rooms WHERE team_id = ? AND phase IN {LIVE} ORDER BY id DESC LIMIT 1", team_id)


async def person(room_id: int, user_id: int):
    return await db.one("SELECT * FROM room_people WHERE room_id = ? AND user_id = ?", room_id, user_id)


def left_of(room) -> int:
    """الثواني الباقية من المرحلة."""
    if room["phase"] == "paused":
        return room["left_s"]
    return max(room["ends_at"] - clock.epoch(), 0) if room["ends_at"] else 0


async def crowd(room) -> list[dict]:
    """كل اللي دخلوا، الأكثر تفاعل أول. الدقايق محسوبة لهاللحظة."""
    now = clock.epoch()
    until = min(now, room["ends_at"]) if room["phase"] == "study" else now
    rows = []
    for row in await db.all("SELECT * FROM room_people WHERE room_id = ? AND state != 'kicked'", room["id"]):
        seconds = row["seconds"] + (max(until - row["since"], 0) if row["since"] else 0)
        rows.append(dict(row) | {
            "now_s": seconds, "minutes": seconds // 60, "here": row["state"] in ("in", "idle"),
            "score": seconds // 60 + 3 * row["checks"] + min(row["cheers"], 5) + 5 * row["goal_done"]})
    rows.sort(key=lambda one: (-one["score"], one["joined_at"], one["user_id"]))
    return rows


def strength(rows: list[dict]) -> int:
    return sum(row["now_s"] for row in rows) // 60


# ---------------------------------------------------------------- فتح السشن والدخول

async def create(host_id: int | None, title: str, plan: tuple[int, int, int], kind: str = "bot", *,
                 chat_id: int | None = None, thread_id: int | None = None, team_id: int | None = None,
                 topic: str | None = None, wait_s: int = 0):
    """سشن جديد بمرحلة الانتظار. wait_s: يبدي وحده بعد هالثواني (0 = ينتظر صاحبه)."""
    now = clock.epoch()
    async with db.tx():
        code = people.new_code(8)
        while await db.value("SELECT 1 FROM rooms WHERE code = ?", code):
            code = people.new_code(8)
        work, rest, rounds = plan
        await db.run(
            """INSERT INTO rooms (code, kind, chat_id, thread_id, team_id, host_id, title, topic, study, rest, rounds,
                                  phase, phase_at, ends_at, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'wait', ?, ?, ?)""",
            code, kind, chat_id, thread_id, team_id, host_id, title, topic, work, rest, rounds, now,
            now + wait_s if wait_s else 0, now)
    return await get(code)


async def join(room_id: int, user_id: int, name: str) -> str:
    """يدخل الطالب. يرجع: in دخل، inside أصلاً بيه، over خلص، kicked، locked، full.

    الواحد يدرس بشي واحد: مؤقته الفردي أو سشنه الثاني تنحسب دقايقه ويوگف.
    """
    now = clock.epoch()
    async with db.tx():
        room = await by_id(room_id)
        if not room or room["phase"] in OVER:
            return "over"
        mine = await person(room_id, user_id)
        if mine and mine["state"] == "kicked":
            return "kicked"
        if mine and mine["state"] in ("in", "idle"):
            await seen(room_id, user_id)
            return "inside"
        if room["locked"] and not mine:
            return "locked"
        inside = await db.value("SELECT COUNT(*) FROM room_people WHERE room_id = ? AND state IN ('in', 'idle')", room_id)
        if inside >= MAX_PEOPLE:
            return "full"
        await study.stop(user_id)
        if other := await of_user(user_id):
            await leave(other["id"], user_id)
        await db.run(
            """INSERT INTO room_people (room_id, user_id, name, state, joined_at, seen, since)
               VALUES (?, ?, ?, 'in', ?, ?, ?)
               ON CONFLICT(room_id, user_id) DO UPDATE SET state = 'in', name = excluded.name, seen = excluded.seen,
                   since = excluded.since, misses = 0, left_at = NULL""",
            room_id, user_id, name[:30] or "طالب", now, now, now if room["phase"] == "study" else None)
        await db.run("UPDATE rooms SET empty_at = NULL WHERE id = ?", room_id)
        if room["phase"] == "wait" and room["kind"] == "group" and not room["ends_at"]:
            await db.run("UPDATE rooms SET ends_at = ? WHERE id = ?", now + FIRST_WAIT, room_id)
        if room["kind"] == "library":
            await begin(room_id)
    return "in"


async def leave(room_id: int, user_id: int, state: str = "out") -> tuple[int, int]:
    """يطلع (أو ينطرد: state = kicked). دقايقه تنحسب. يرجع (دقايقه بالسشن، نقاط الدراسة)."""
    now = clock.epoch()
    async with db.tx():
        room, mine = await by_id(room_id), await person(room_id, user_id)
        if not room or not mine or mine["state"] not in ("in", "idle"):
            return 0, 0
        ran = max(min(now, room["ends_at"]) - mine["since"], 0) if mine["since"] else 0
        await db.run(
            """UPDATE room_people SET state = ?, left_at = ?, since = NULL, seconds = seconds + ?
               WHERE room_id = ? AND user_id = ?""", state, now, ran, room_id, user_id)
        await _pay(room_id, user_id)
        mine = await person(room_id, user_id)
    return mine["seconds"] // 60, mine["points"]


async def library():
    """المكتبة المفتوحة: سشن طويل بدون صاحب، يدخله أي واحد بأي وقت. إذا خلص تنفتح دورة جديدة."""
    room = await db.one(f"SELECT * FROM rooms WHERE kind = 'library' AND phase IN {LIVE} ORDER BY id DESC LIMIT 1")
    return room or await create(None, "المكتبة", LIBRARY_PLAN, "library")


# ---------------------------------------------------------------- المراحل

async def _start_study(room_id: int, start: int, round_no: int, seconds: int) -> None:
    await db.run(
        """UPDATE rooms SET phase = 'study', round = ?, phase_at = ?, ends_at = ?, span = ?, held = NULL, left_s = 0,
           after_s = 0, began_at = COALESCE(began_at, ?) WHERE id = ?""",
        round_no, start, start + seconds, seconds, start, room_id)
    await db.run("UPDATE room_people SET since = ? WHERE room_id = ? AND state = 'in'", start, room_id)


async def _start_rest(room_id: int, start: int, seconds: int, after_s: int = 0) -> None:
    await db.run(
        """UPDATE rooms SET phase = 'rest', phase_at = ?, ends_at = ?, span = ?, held = NULL, left_s = 0, after_s = ?
           WHERE id = ?""", start, start + seconds, seconds, after_s, room_id)


async def _stop_study(room, until: int) -> None:
    await db.run("UPDATE rooms SET studied_s = studied_s + ? WHERE id = ?", max(until - room["phase_at"], 0), room["id"])
    await db.run(
        """UPDATE room_people SET seconds = seconds + MAX(? - since, 0), since = NULL
           WHERE room_id = ? AND since IS NOT NULL""", until, room["id"])


async def _pay(room_id: int, user_id: int | None = None) -> None:
    """الدقايق الجديدة تنكتب بتاريخ الطالب ونقاطها تنزل. اللي ما كمل 5 دقايق ينتظر."""
    only = "AND user_id = ?" if user_id else ""
    for row in await db.all(
            f"SELECT * FROM room_people WHERE room_id = ? AND seconds >= ? AND seconds / 60 > paid {only}",
            room_id, PAY_FROM, *([user_id] if user_id else [])):
        minutes = row["seconds"] // 60 - row["paid"]
        gained = await study.credit(row["user_id"], minutes, before=row["paid"])
        await db.run("UPDATE room_people SET paid = paid + ?, points = points + ? WHERE room_id = ? AND user_id = ?",
                     minutes, gained, room_id, row["user_id"])


async def _drop_absent(room_id: int, start: int) -> None:
    """اللي ما بين منه شي باستراحتين ورا بعض: عداده يوگف لحد ما يگول «موجود»."""
    await db.run("UPDATE room_people SET state = 'idle', left_at = ? WHERE room_id = ? AND state = 'in' AND misses >= ?",
                 start, room_id, MISSES)


async def begin(room_id: int) -> bool:
    now = clock.epoch()
    async with db.tx():
        room = await by_id(room_id)
        if not room or room["phase"] != "wait":
            return False
        await db.run("UPDATE room_people SET seen = ?, misses = 0 WHERE room_id = ? AND state = 'in'", now, room_id)
        await _start_study(room_id, now, 1, room["study"] * 60)
    return True


async def advance(room_id: int, by_hand: bool = False) -> str | None:
    """المرحلة الجاية: لأن وقت هذي خلص، أو المشرف طفرها. يرجع شنو صار: study أو rest أو done."""
    now = clock.epoch()
    async with db.tx():
        room = await by_id(room_id)
        if not room or room["phase"] not in ("study", "rest") or (room["ends_at"] > now and not by_hand):
            return None
        until = min(now, room["ends_at"])
        start = until if now - until < LATE else now
        if room["phase"] == "rest":
            await _drop_absent(room_id, start)
            if room["after_s"]:  # استراحة بنص الجولة: نكمل الباقي منها
                await _start_study(room_id, start, room["round"], room["after_s"])
            else:
                await _start_study(room_id, start, room["round"] + 1, room["study"] * 60)
            return "study"
        await _stop_study(room, until)
        await _pay(room_id)
        await db.run(
            """UPDATE room_people SET misses = CASE WHEN seen >= ? THEN 0 ELSE misses + 1 END
               WHERE room_id = ? AND state = 'in'""", room["phase_at"] - 15 * 60, room_id)
        if room["round"] >= room["rounds"]:
            await _close(room_id, "done", now)
            return "done"
        if room["rest"]:
            await _start_rest(room_id, start, room["rest"] * 60)
            return "rest"
        await _drop_absent(room_id, start)
        await _start_study(room_id, start, room["round"] + 1, room["study"] * 60)
        return "study"


async def pause(room_id: int) -> bool:
    now = clock.epoch()
    async with db.tx():
        room = await by_id(room_id)
        if not room or room["phase"] not in ("study", "rest"):
            return False
        if room["phase"] == "study":
            await _stop_study(room, min(now, room["ends_at"]))
        await db.run("UPDATE rooms SET phase = 'paused', held = ?, left_s = ?, phase_at = ?, ends_at = ? WHERE id = ?",
                     room["phase"], max(room["ends_at"] - now, 1), now, now + PAUSE_LIMIT, room_id)
    return True


async def resume(room_id: int) -> str | None:
    """يكمل من وين وگف. يرجع المرحلة اللي رجعلها."""
    now = clock.epoch()
    async with db.tx():
        room = await by_id(room_id)
        if not room or room["phase"] != "paused":
            return None
        await db.run("UPDATE rooms SET phase = ?, phase_at = ?, ends_at = ?, held = NULL, left_s = 0 WHERE id = ?",
                     room["held"], now, now + room["left_s"], room_id)
        if room["held"] == "study":
            await db.run("UPDATE room_people SET since = ? WHERE room_id = ? AND state = 'in'", now, room_id)
    return room["held"]


async def rest_now(room_id: int, minutes: int) -> bool:
    """استراحة بنص الجولة، وبعدها ترجع تكمل الباقي منها وحدها."""
    now = clock.epoch()
    async with db.tx():
        room = await by_id(room_id)
        if not room or room["phase"] not in ("study", "paused"):
            return False
        if room["phase"] == "study":
            after = max(room["ends_at"] - now, 60)
            await _stop_study(room, min(now, room["ends_at"]))
            await _pay(room_id)
        else:
            after = room["left_s"] if room["held"] == "study" else room["after_s"]
        await _start_rest(room_id, now, minutes * 60, after)
    return True


async def add(room_id: int, minutes: int) -> bool:
    """يزيد (أو ينقص) دقايق المرحلة الحالية. تبقى دقيقة على الأقل، وأطول مرحلة 4 ساعات."""
    now = clock.epoch()
    async with db.tx():
        room = await by_id(room_id)
        if not room or room["phase"] not in ("study", "rest", "paused"):
            return False
        left = room["left_s"] if room["phase"] == "paused" else room["ends_at"] - now
        moved = min(max(left + minutes * 60, 60), LONGEST) - left
        if not moved or (minutes > 0) != (moved > 0):
            return False
        column = "left_s" if room["phase"] == "paused" else "ends_at"
        await db.run(f"UPDATE rooms SET {column} = {column} + ?, span = MAX(span + ?, 60) WHERE id = ?",
                     moved, moved, room_id)
    return True


async def close(room_id: int, how: str = "done") -> bool:
    """إنهاء بإيد المشرف (done: تنحسب النتيجة والجوائز) أو إلغاء (cancelled: الدقايق بس)."""
    now = clock.epoch()
    async with db.tx():
        room = await by_id(room_id)
        if not room or room["phase"] in OVER:
            return False
        if room["phase"] == "study":
            await _stop_study(room, min(now, room["ends_at"]))
        await _pay(room_id)
        await _close(room_id, how if room["began_at"] else "cancelled", now)
    return True


async def _close(room_id: int, how: str, now: int) -> None:
    room = await by_id(room_id)
    rows = await crowd(dict(room) | {"phase": "rest"})
    total = strength(rows)
    if how == "done" and room["kind"] != "library" and (base := bonus_of(room["studied_s"])):
        tier = tier_of(total)[0]
        prize = base + (tier.bonus if tier else 0)
        for row in rows:
            if row["state"] == "in" and row["now_s"] + LATE >= room["studied_s"] * BONUS_SHARE:
                had = await db.value("SELECT SUM(amount) FROM points_log WHERE user_id = ? AND day = ? AND reason = 'room'",
                                     row["user_id"], clock.day(), default=0)
                amount = max(min(prize, BONUS_A_DAY - had), 0)
                await points.award(row["user_id"], amount, "room")
                await db.run("UPDATE room_people SET finished = 1, bonus = ? WHERE room_id = ? AND user_id = ?",
                             amount, room_id, row["user_id"])
    await db.run("UPDATE rooms SET phase = ?, ended_at = ?, minutes = ?, people = ?, ends_at = 0 WHERE id = ?",
                 how, now, total, sum(row["now_s"] >= PAY_FROM for row in rows), room_id)


# ---------------------------------------------------------------- اللي داخل السشن

async def seen(room_id: int, user_id: int) -> bool:
    """بين منه شي (ضغطة أو رسالة). إذا عداده چان واگف يرجع يشتغل. يرجع True إذا رجع هسه."""
    now = clock.epoch()
    async with db.tx():
        await db.run("UPDATE room_people SET seen = ?, misses = 0 WHERE room_id = ? AND user_id = ? AND state = 'in'",
                     now, room_id, user_id)
        back = await db.run(
            """UPDATE room_people SET state = 'in', seen = ?, misses = 0, left_at = NULL,
               since = (SELECT CASE WHEN phase = 'study' THEN ? END FROM rooms WHERE id = room_id)
               WHERE room_id = ? AND user_id = ? AND state = 'idle'""", now, now, room_id, user_id)
    return bool(back.rows)


async def check(room_id: int, user_id: int) -> bool:
    """«موجود» بالاستراحة: مرة وحدة لكل جولة تنحسب تفاعل."""
    await seen(room_id, user_id)
    return bool((await db.run(
        """UPDATE room_people SET checks = checks + 1, checked = (SELECT round FROM rooms WHERE id = room_id)
           WHERE room_id = ? AND user_id = ? AND state = 'in'
             AND checked < (SELECT round FROM rooms WHERE id = room_id AND phase = 'rest')""", room_id, user_id)).rows)


async def cheer(room_id: int, user_id: int) -> bool:
    """تشجيع 🔥، مرة بالدقيقة."""
    now = clock.epoch()
    async with db.tx():
        done = await db.run(
            """UPDATE room_people SET cheers = cheers + 1, cheer_at = ? WHERE room_id = ? AND user_id = ?
               AND state IN ('in', 'idle') AND cheer_at <= ?""", now, room_id, user_id, now - CHEER_EVERY)
        if done.rows:
            await db.run("UPDATE rooms SET cheers = cheers + 1 WHERE id = ?", room_id)
            await seen(room_id, user_id)
    return bool(done.rows)


async def set_goal(room_id: int, user_id: int, goal: str) -> None:
    await db.run("UPDATE room_people SET goal = ?, goal_done = 0 WHERE room_id = ? AND user_id = ?", goal, room_id, user_id)
    await seen(room_id, user_id)


async def set_admin(room_id: int, user_id: int, on: bool) -> bool:
    return bool((await db.run(
        "UPDATE room_people SET admin = ? WHERE room_id = ? AND user_id = ? AND state IN ('in', 'idle')",
        int(on), room_id, user_id)).rows)


async def edit(room_id: int, field: str, value) -> bool:
    """تعديل السشن وهو شغّال. الأوقات تمشي من الجولة الجاية، والجولات ما تنزل عن الحالية."""
    if field not in ("title", "topic", "study", "rest", "rounds", "locked", "hidden", "ends_at"):
        raise ValueError(field)
    if field == "rounds":
        value = max(value, await db.value("SELECT round FROM rooms WHERE id = ?", room_id, default=0))
    return bool((await db.run(f"UPDATE rooms SET {field} = ? WHERE id = ? AND phase IN {LIVE}", value, room_id)).rows
                if field != "hidden" else
                (await db.run("UPDATE rooms SET hidden = ? WHERE id = ?", value, room_id)).rows)


# ---------------------------------------------------------------- كل كم ثانية

async def tick() -> list[tuple[str, int]]:
    """كل سشن وصل موعده ينتقل. يرجع اللي صار: (الحدث، رقم السشن)."""
    now, moved = clock.epoch(), []
    inside = {row["room_id"]: row["n"] for row in await db.all(
        f"""SELECT p.room_id, COUNT(*) AS n FROM room_people p JOIN rooms r ON r.id = p.room_id
            WHERE r.phase IN {LIVE} AND p.state IN ('in', 'idle') GROUP BY p.room_id""")}
    for room in await live():
        room_id, phase, empty = room["id"], room["phase"], not inside.get(room["id"])
        if phase == "wait":
            soon = room["ends_at"] and not room["reminded"] and 60 < room["ends_at"] - now <= REMIND
            if soon and room["ends_at"] - room["created_at"] > 3 * REMIND:
                await db.run("UPDATE rooms SET reminded = 1 WHERE id = ?", room_id)
                moved.append(("soon", room_id))
            if room["ends_at"] and room["ends_at"] <= now:
                if not empty:
                    if await begin(room_id):
                        moved.append(("begin", room_id))
                    continue
                await edit(room_id, "ends_at", 0)  # خلص الانتظار ومحد داخل: ننتظر أول واحد
            limit = NOBODY_LIMIT if room["kind"] == "group" else WAIT_LIMIT
            old = now - max(room["created_at"], room["ends_at"] or 0) > limit
            if old and room["kind"] != "library" and await close(room_id, "cancelled"):
                moved.append(("cancelled", room_id))
            continue
        if empty:
            if not room["empty_at"]:
                await db.run("UPDATE rooms SET empty_at = ? WHERE id = ?", now, room_id)
            elif now - room["empty_at"] > EMPTY_LIMIT or room["kind"] == "library":
                if await close(room_id):
                    moved.append(("done", room_id))
                continue
        if phase == "paused":
            if room["ends_at"] <= now and await close(room_id):
                moved.append(("done", room_id))
        elif room["ends_at"] <= now and (event := await advance(room_id)):
            moved.append((event, room_id))
    return moved


# ---------------------------------------------------------------- التوب

WEEK = 7 * 86400


async def top(days: int | None = 7, limit: int = 10) -> list[dict]:
    """أقوى السشنات: الخالصة، والشغّالة هسه بدقايقها لهاللحظة."""
    now = clock.epoch()
    since = now - days * 86400 if days else 0
    done = [dict(row) for row in await db.all(
        """SELECT * FROM rooms WHERE phase = 'done' AND ended_at >= ? AND hidden = 0 AND kind != 'library'
           AND minutes >= ? ORDER BY minutes DESC, ended_at DESC LIMIT ?""", since, TIERS[-1].need, limit)]
    for room in await live():
        if room["hidden"] or room["kind"] == "library" or not room["began_at"]:
            continue
        rows = await crowd(room)
        if (total := strength(rows)) >= TIERS[-1].need:
            done.append(dict(room) | {"minutes": total, "people": sum(row["now_s"] >= PAY_FROM for row in rows)})
    return sorted(done, key=lambda room: -room["minutes"])[:limit]


async def top_chats(days: int = 7, limit: int = 10) -> list:
    """أقوى الكروبات: مجموع دقايق سشناتهم."""
    return await db.all(
        """SELECT c.chat_id, c.title, SUM(r.minutes) AS minutes, COUNT(*) AS n FROM rooms r
           JOIN chats c ON c.chat_id = r.chat_id
           WHERE r.kind = 'group' AND r.phase = 'done' AND r.ended_at >= ? AND r.hidden = 0 AND c.hidden = 0
           GROUP BY c.chat_id HAVING SUM(r.minutes) > 0 ORDER BY minutes DESC, c.chat_id LIMIT ?""",
        clock.epoch() - days * 86400, limit)


async def chat_week(chat_id: int, days: int = 7) -> tuple[int, int]:
    """(دقايق الكروب هالأسبوع، مركزه بين الكروبات)."""
    ranking = [(row["chat_id"], row["minutes"]) for row in await top_chats(days, 100_000)]
    for place, (other, minutes) in enumerate(ranking, 1):
        if other == chat_id:
            return minutes, place
    return 0, len(ranking) + 1


async def chat_stars(chat_id: int, days: int = 7, limit: int = 5) -> list:
    """أكثر ناس درسوا بسشنات الكروب."""
    return await db.all(
        """SELECT p.user_id, MAX(p.name) AS name, SUM(p.seconds) / 60 AS minutes, COUNT(*) AS n FROM room_people p
           JOIN rooms r ON r.id = p.room_id
           WHERE r.chat_id = ? AND r.phase = 'done' AND r.ended_at >= ? AND p.seconds >= ?
           GROUP BY p.user_id ORDER BY minutes DESC LIMIT ?""",
        chat_id, clock.epoch() - days * 86400, PAY_FROM, limit)
