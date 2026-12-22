"""منطق المجموعات والشراكة: منو يگدر يسوي شنو. الشاشات بـ handlers."""

from bot import clock, people
from bot.database import db

MAX_MEMBERS = 30
REQUESTS_A_DAY = 5
RETRY_DAYS = 7


async def group_of(user_id: int):
    return await db.one(
        """SELECT g.* FROM study_groups g JOIN group_members m ON m.group_id = g.id
           WHERE m.user_id = ? ORDER BY m.joined_at, g.id LIMIT 1""", user_id)


async def is_member(group_id: int, user_id: int) -> bool:
    return bool(await db.value(
        "SELECT 1 FROM group_members WHERE group_id = ? AND user_id = ?", group_id, user_id))


async def size(group_id: int) -> int:
    return await db.value("SELECT COUNT(*) FROM group_members WHERE group_id = ?", group_id)


async def create(user_id: int, name: str) -> str | None:
    """يرجع كود المجموعة، أو None إذا هو أصلاً بمجموعة."""
    async with db.tx():
        if await group_of(user_id):
            return None
        code = people.new_code(6)
        while await db.value("SELECT 1 FROM study_groups WHERE group_code = ?", code):
            code = people.new_code(6)
        group = await db.run(
            "INSERT INTO study_groups (group_code, name, creator_id) VALUES (?, ?, ?)", code, name, user_id)
        await db.run("INSERT INTO group_members (group_id, user_id) VALUES (?, ?)", group.id, user_id)
    return code


async def ask_to_join(user_id: int, code: str) -> tuple[str, int, object]:
    """يرجع (النتيجة، رقم الطلب، المجموعة)."""
    group = await db.one("SELECT * FROM study_groups WHERE group_code = ?", code.strip().upper())
    if not group:
        return "missing", 0, None
    async with db.tx():
        mine = await group_of(user_id)
        if mine:
            return ("inside" if mine["id"] == group["id"] else "busy"), 0, group
        if await size(group["id"]) >= MAX_MEMBERS:
            return "full", 0, group
        if await db.value("SELECT 1 FROM group_requests WHERE group_id = ? AND user_id = ? AND status = 'waiting'",
                          group["id"], user_id):
            return "waiting", 0, group
        today = await db.value(
            "SELECT COUNT(*) FROM group_requests WHERE user_id = ? AND day = ?", user_id, clock.day())
        if today >= REQUESTS_A_DAY:
            return "limit", 0, group
        request = await db.run(
            "INSERT INTO group_requests (group_id, user_id, day) VALUES (?, ?, ?)", group["id"], user_id, clock.day())
    return "sent", request.id, group


async def answer_join(owner_id: int, request_id: int, accept: bool) -> tuple[str, object]:
    """بس صاحب المجموعة يجاوب، ومرة وحدة."""
    async with db.tx():
        request = await db.one(
            """SELECT r.*, g.creator_id, g.name FROM group_requests r JOIN study_groups g ON g.id = r.group_id
               WHERE r.id = ?""", request_id)
        if not request or request["creator_id"] != owner_id:
            return "denied", None
        if request["status"] != "waiting":
            return "old", request
        result = "yes" if accept else "no"
        if accept and await group_of(request["user_id"]):
            result = "busy"
        elif accept and await size(request["group_id"]) >= MAX_MEMBERS:
            return "full", request
        await db.run("UPDATE group_requests SET status = ? WHERE id = ?", result, request_id)
        if result == "yes":
            await db.run("INSERT OR IGNORE INTO group_members (group_id, user_id) VALUES (?, ?)",
                         request["group_id"], request["user_id"])
    return result, request


async def leave(user_id: int) -> None:
    """إذا صاحب المجموعة طلع، تنتقل لأقدم عضو. وإذا چان آخر واحد، تنحذف."""
    async with db.tx():
        rows = await db.all("SELECT group_id FROM group_members WHERE user_id = ?", user_id)
        await db.run("DELETE FROM group_members WHERE user_id = ?", user_id)
        for row in rows:
            group_id = row["group_id"]
            heir = await db.value(
                "SELECT user_id FROM group_members WHERE group_id = ? ORDER BY joined_at, rowid LIMIT 1", group_id)
            if heir is None:
                await db.run("DELETE FROM study_groups WHERE id = ?", group_id)
                await db.run("DELETE FROM group_requests WHERE group_id = ?", group_id)
            else:
                await db.run("UPDATE study_groups SET creator_id = ? WHERE id = ? AND creator_id = ?",
                             heir, group_id, user_id)


async def remove_member(owner_id: int, member_id: int) -> bool:
    group = await group_of(owner_id)
    if not group or group["creator_id"] != owner_id or member_id == owner_id:
        return False
    return bool((await db.run(
        "DELETE FROM group_members WHERE group_id = ? AND user_id = ?", group["id"], member_id)).rows)


# ---------------------------------------------------------------- الشراكة

async def ask_buddy(user_id: int, target_id: int) -> tuple[str, int]:
    if target_id == user_id:
        return "self", 0
    async with db.tx():
        me = await people.get(user_id)
        if me["study_buddy_id"] == target_id:
            return "already", 0
        last = await db.one(
            "SELECT status, day FROM buddy_requests WHERE from_id = ? AND to_id = ? ORDER BY id DESC LIMIT 1",
            user_id, target_id)
        if last and last["status"] == "waiting":
            return "waiting", 0
        if last and last["status"] == "no" and last["day"] > clock.day(-RETRY_DAYS):
            return "refused", 0
        today = await db.value(
            "SELECT COUNT(*) FROM buddy_requests WHERE from_id = ? AND day = ?", user_id, clock.day())
        if today >= REQUESTS_A_DAY:
            return "limit", 0
        request = await db.run(
            "INSERT INTO buddy_requests (from_id, to_id, day) VALUES (?, ?, ?)", user_id, target_id, clock.day())
    return "sent", request.id


async def pair(first: int, second: int) -> list[int]:
    """يربط اثنين، ويرجع الشركاء القدامى حتى ينعلمون."""
    async with db.tx():
        old = [row["study_buddy_id"] for row in await db.all(
            "SELECT study_buddy_id FROM users WHERE user_id IN (?, ?) AND study_buddy_id IS NOT NULL", first, second)
            if row["study_buddy_id"] not in (first, second)]
        await db.run(
            "UPDATE users SET study_buddy_id = NULL WHERE study_buddy_id IN (?, ?) OR user_id IN (?, ?)",
            first, second, first, second)
        await db.run("UPDATE users SET study_buddy_id = ? WHERE user_id = ?", second, first)
        await db.run("UPDATE users SET study_buddy_id = ? WHERE user_id = ?", first, second)
    return old


async def answer_buddy(user_id: int, request_id: int, accept: bool) -> tuple[str, int, list[int]]:
    """بس اللي انطلب منه يجاوب، ومرة وحدة."""
    async with db.tx():
        request = await db.one("SELECT * FROM buddy_requests WHERE id = ?", request_id)
        if not request or request["to_id"] != user_id or request["status"] != "waiting":
            return "old", 0, []
        await db.run("UPDATE buddy_requests SET status = ? WHERE id = ?", "yes" if accept else "no", request_id)
        old = await pair(request["from_id"], user_id) if accept else []
    return ("yes" if accept else "no"), request["from_id"], old


async def unpair(user_id: int) -> int | None:
    async with db.tx():
        buddy = await db.value("SELECT study_buddy_id FROM users WHERE user_id = ?", user_id)
        if buddy:
            await db.run("UPDATE users SET study_buddy_id = NULL WHERE user_id IN (?, ?)", user_id, buddy)
    return buddy
