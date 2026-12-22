"""الإذاعة: بالخلفية، بسرعة تليگرام يقبلها، وإذا انطفى البوت تكمل من وين وصلت."""

import asyncio
import contextlib
import logging
import time

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from bot.database import db
from bot.ui import BLUE, RED, back, btn, count, deliver, esc, kb, notify

log = logging.getLogger(__name__)

A_SECOND = 20  # تليگرام يسمح تقريباً 30 بالثانية، ونخلي مجال لباقي البوت
_tasks: set[asyncio.Task] = set()


def in_background(work) -> asyncio.Task:
    """مهمة بالخلفية محفوظ مرجعها، حتى بايثون ما ينظفها وهي تشتغل."""
    task = asyncio.create_task(work)
    _tasks.add(task)
    task.add_done_callback(_finished)
    return task


def _finished(task: asyncio.Task) -> None:
    _tasks.discard(task)
    if not task.cancelled() and task.exception():
        log.error("مهمة بالخلفية وگفت", exc_info=task.exception())


async def send_paced(bot: Bot, user_ids: list[int], make) -> dict[str, int]:
    """يدز لقائمة ناس بدفعات. make(user_id) ترجع طلب الإرسال."""
    totals = {"sent": 0, "blocked": 0, "failed": 0}
    for start in range(0, len(user_ids), A_SECOND):
        batch, began = user_ids[start:start + A_SECOND], time.monotonic()
        results = await asyncio.gather(*(deliver(lambda user_id=user_id: make(user_id)) for user_id in batch))
        for user_id, result in zip(batch, results, strict=True):
            totals[result] += 1
            if result == "blocked":
                await db.run("UPDATE users SET is_blocked = 1 WHERE user_id = ?", user_id)
        if start + A_SECOND < len(user_ids):
            await asyncio.sleep(max(0.0, 1 - (time.monotonic() - began)))
    return totals


def daily_message(question) -> tuple[str, object]:
    return (f"⭐ <b>تحدي اليوم</b>\n\n{esc(question['q_text'])}",
            kb(btn("🚀 جاوب هسه", f"solve_daily_{question['id']}", BLUE)))


async def audience(kind: str) -> int:
    alerts = "AND daily_alerts = 1 AND is_registered = 1" if kind == "daily" else ""
    return await db.value(f"SELECT COUNT(*) FROM users WHERE is_blocked = 0 {alerts}")


async def start(bot: Bot, kind: str, by_id: int, message_id: int | None = None, ref: int | None = None) -> int:
    row = await db.run("INSERT INTO broadcasts (kind, by_id, message_id, ref) VALUES (?, ?, ?, ?)",
                       kind, by_id, message_id, ref)
    in_background(_run(bot, row.id))
    return row.id


async def resume(bot: Bot) -> None:
    for row in await db.all("SELECT id FROM broadcasts WHERE status = 'running'"):
        in_background(_run(bot, row["id"]))


async def cancel(broadcast_id: int) -> bool:
    return bool((await db.run(
        "UPDATE broadcasts SET status = 'cancelled' WHERE id = ? AND status = 'running'", broadcast_id)).rows)


def _report(job, total: int, done: bool) -> str:
    reached = job["sent"] + job["blocked"] + job["failed"]
    head = {"done": "✅ <b>خلصت الإذاعة</b>", "cancelled": "⏹ <b>وگفت الإذاعة</b>"}.get(
        job["status"], "📢 <b>الإذاعة تمشي…</b>") if done else "📢 <b>الإذاعة تمشي…</b>"
    lines = [head, "", f"📨 وصلت: {count(job['sent'], 'student')}"]
    if job["blocked"]:
        lines.append(f"🚫 حاظرين البوت: {job['blocked']:,}")
    if job["failed"]:
        lines.append(f"⚠️ ما وصلت: {job['failed']:,}")
    if not done:
        lines.append(f"⏳ {reached:,} من {total:,}")
    return "\n".join(lines)


async def _run(bot: Bot, broadcast_id: int) -> None:
    job = await db.one("SELECT * FROM broadcasts WHERE id = ?", broadcast_id)
    question = None
    if job["kind"] == "daily":
        question = await db.one("SELECT * FROM daily_challenge WHERE id = ?", job["ref"])
        if not question:
            await db.run("UPDATE broadcasts SET status = 'cancelled' WHERE id = ?", broadcast_id)
            return

    def make(user_id: int):
        if job["kind"] == "daily":
            text, markup = daily_message(question)
            return bot.send_message(user_id, text, reply_markup=markup)
        if job["kind"] == "forward":
            return bot.forward_message(user_id, job["by_id"], job["message_id"])
        return bot.copy_message(user_id, job["by_id"], job["message_id"])

    total = await audience(job["kind"])
    alerts = "AND daily_alerts = 1 AND is_registered = 1" if job["kind"] == "daily" else ""
    stop = kb(btn("⏹ وگفها", f"cast_stop_{broadcast_id}", RED))
    board, shown = None, 0.0
    with contextlib.suppress(TelegramAPIError):
        board = await bot.send_message(job["by_id"], _report(job, total, False), reply_markup=stop)
    while job["status"] == "running":
        batch = [row["user_id"] for row in await db.all(
            f"SELECT user_id FROM users WHERE is_blocked = 0 AND user_id > ? {alerts} ORDER BY user_id LIMIT ?",
            job["last_id"], A_SECOND)]
        if not batch:
            await db.run("UPDATE broadcasts SET status = 'done' WHERE id = ? AND status = 'running'", broadcast_id)
            break
        began = time.monotonic()
        totals = await send_paced(bot, batch, make)
        await db.run(
            """UPDATE broadcasts SET last_id = ?, sent = sent + ?, blocked = blocked + ?, failed = failed + ?
               WHERE id = ?""", batch[-1], totals["sent"], totals["blocked"], totals["failed"], broadcast_id)
        job = await db.one("SELECT * FROM broadcasts WHERE id = ?", broadcast_id)
        if board and time.monotonic() - shown > 4:
            shown = time.monotonic()
            with contextlib.suppress(TelegramAPIError):
                await board.edit_text(_report(job, total, False), reply_markup=stop)
        await asyncio.sleep(max(0.0, 1 - (time.monotonic() - began)))
    job = await db.one("SELECT * FROM broadcasts WHERE id = ?", broadcast_id)
    if board:
        with contextlib.suppress(TelegramAPIError):
            await board.delete()
    await notify(bot, job["by_id"], _report(job, total, True), kb(back("owner_panel", "🔙 لوحة المالك")))
