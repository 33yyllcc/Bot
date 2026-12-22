"""الإذاعة: بالخلفية، بسرعة تليگرام يقبلها، وحدة بالوقت.

إذا انطفى البوت تكمل من وين وصلت، وإذا طلعت غلط تنحذف من عند الكل (خلال يومين: هذا حد تليگرام).
"""

import asyncio
import contextlib
import json
import logging
import time

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter

from bot import clock
from bot.database import db
from bot.ui import RED, back, bar, btn, count, deliver, duration, esc, kb, link, notify, with_effect

log = logging.getLogger(__name__)

A_SECOND = 20  # تليگرام يسمح تقريباً 30 بالثانية، ونخلي مجال لباقي البوت
OUTAGE_WAIT = 30  # الشبكة واگعة: ننتظر ونرجع لنفس الدفعة، فمحد يفوته شي
FORGET_AFTER = 47 * 3600  # تليگرام ما يحذف رسالة عدّى عليها يومين
_tasks: set[asyncio.Task] = set()
_active: set[int] = set()
_next_turn = 0.0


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


async def turn() -> None:
    """دور بالإرسال: الإذاعة والتذكيرات والسشنات تتقاسم نفس السرعة، حتى لو اشتغلت كلها سوا."""
    global _next_turn
    now = time.monotonic()
    _next_turn = max(_next_turn + 1 / A_SECOND, now)
    await asyncio.sleep(_next_turn - now)


async def send_paced(bot: Bot, user_ids: list[int], make, kept: list | None = None) -> dict[str, int]:
    """يدز لقائمة ناس بدفعات. make(user_id) ترجع طلب الإرسال، و kept يجمع (الطالب، اللي رجع من تليگرام).

    failed بيها كل اللي ما وصلتهم، و refused منها اللي تليگرام رفض رسالتهم (مو عطل شبكة).
    """
    totals = {"sent": 0, "blocked": 0, "failed": 0, "refused": 0}

    async def one(user_id: int) -> str:
        async def send() -> None:
            result = await make(user_id)
            if kept is not None:
                kept.append((user_id, result))
        await turn()
        return await deliver(send)

    for start in range(0, len(user_ids), A_SECOND):
        batch, began = user_ids[start:start + A_SECOND], time.monotonic()
        results = await asyncio.gather(*(one(user_id) for user_id in batch))
        for user_id, result in zip(batch, results, strict=True):
            totals[result] += 1
            totals["failed"] += result == "refused"
            if result == "blocked":
                await db.run("UPDATE users SET is_blocked = 1 WHERE user_id = ?", user_id)
        if start + A_SECOND < len(user_ids):
            await asyncio.sleep(max(0.0, 1 - (time.monotonic() - began)))
    return totals


def daily_message(question) -> tuple[str, object]:
    return (f"⭐ <b>تحدي اليوم</b>\n\n{esc(question['q_text'])}",
            kb(btn("🚀 جاوب هسه", f"solve_daily_{question['id']}")))


async def audience(kind: str) -> int:
    alerts = "AND daily_alerts = 1 AND is_registered = 1" if kind == "daily" else ""
    return await db.value(f"SELECT COUNT(*) FROM users WHERE is_blocked = 0 {alerts}")


def sender(bot: Bot, kind: str, by_id: int, options: dict):
    """دالة تدز الإذاعة لطالب واحد، بكل اختياراتها: توجيه أو نسخ، ألبوم، زر رابط، بدون صوت، حركة."""
    ids, quiet, effect = sorted(options["ids"]), bool(options.get("silent")), options.get("effect")
    if len(ids) > 1:
        many = bot.forward_messages if kind == "forward" else bot.copy_messages
        return lambda user_id: many(user_id, by_id, ids, disable_notification=quiet)
    if kind == "forward":
        return lambda user_id: with_effect(effect, lambda fx: bot.forward_message(
            user_id, by_id, ids[0], disable_notification=quiet, message_effect_id=fx))
    button = options.get("button")
    markup = kb(link(button["text"], button["url"])) if button else None
    return lambda user_id: with_effect(effect, lambda fx: bot.copy_message(
        user_id, by_id, ids[0], reply_markup=markup, disable_notification=quiet, message_effect_id=fx))


async def start(bot: Bot, kind: str, by_id: int, message_id: int | None = None, ref: int | None = None,
                options: dict | None = None) -> int:
    row = await db.run("INSERT INTO broadcasts (kind, by_id, message_id, ref, options, at) VALUES (?, ?, ?, ?, ?, ?)",
                       kind, by_id, message_id, ref, json.dumps(options or {}, ensure_ascii=False), clock.epoch())
    in_background(_run(bot, row.id))
    return row.id


async def resume(bot: Bot) -> None:
    """بعد إعادة التشغيل: الإذاعة والحذف يكملون من وين وصلوا."""
    for row in await db.all("SELECT id, status FROM broadcasts WHERE status IN ('running', 'deleting') ORDER BY id"):
        in_background(_run(bot, row["id"]) if row["status"] == "running" else _forget(bot, row["id"]))


async def cancel(broadcast_id: int) -> bool:
    return bool((await db.run(
        "UPDATE broadcasts SET status = 'cancelled' WHERE id = ? AND status = 'running'", broadcast_id)).rows)


async def kept_messages(broadcast_id: int) -> int:
    """كم رسالة من هالإذاعة بعدها تنحذف (0 إذا عدّى عليها يومين)."""
    fresh = await db.value("SELECT 1 FROM broadcasts WHERE id = ? AND at > ? AND status IN ('done', 'cancelled')",
                           broadcast_id, clock.epoch() - FORGET_AFTER)
    return await db.value("SELECT COUNT(*) FROM broadcast_messages WHERE broadcast_id = ?", broadcast_id) if fresh else 0


async def forget(bot: Bot, broadcast_id: int) -> bool:
    """يحذف الإذاعة من عند كل اللي وصلتهم. False إذا ما بقى شي ينحذف."""
    if not await kept_messages(broadcast_id) or not (await db.run(
            "UPDATE broadcasts SET status = 'deleting' WHERE id = ? AND status IN ('done', 'cancelled')",
            broadcast_id)).rows:
        return False
    in_background(_forget(bot, broadcast_id))
    return True


def _report(job, total: int, done: bool) -> str:
    reached = job["sent"] + job["blocked"] + job["failed"]
    head = {"done": "✅ <b>خلصت الإذاعة</b>", "cancelled": "⏹ <b>وگفت الإذاعة</b>"}.get(
        job["status"], "📢 <b>الإذاعة تمشي…</b>") if done else "📢 <b>الإذاعة تمشي…</b>"
    lines = [head, ""]
    if not done:
        lines += [f"{bar(reached, total)} {reached * 100 // max(total, 1)}%", ""]
    lines.append(f"📨 وصلت: {count(job['sent'], 'student')}")
    if job["blocked"]:
        lines.append(f"🚫 حاظرين البوت: {job['blocked']:,}")
    if job["failed"]:
        lines.append(f"⚠️ ما وصلت: {job['failed']:,}")
    if done:
        took = max(clock.epoch() - (job["at"] or clock.epoch()), 0)
        lines.append(f"⏱ أخذت: {duration(took // 60) if took >= 60 else 'أقل من دقيقة'}")
    elif total > reached:
        left = (total - reached) // (A_SECOND * 60)
        lines.append(f"⏳ باقي تقريباً: {duration(left) if left else 'أقل من دقيقة'}")
    return "\n".join(lines)


def _message_ids(result) -> list[int]:
    items = result if isinstance(result, list) else [result]
    return [item.message_id for item in items if hasattr(item, "message_id")]


async def _wait_turn(broadcast_id: int) -> None:
    """إذاعتين سوا يعبرن حد تليگرام: الثانية تنتظر الأولى."""
    while any(other < broadcast_id for other in _active):  # noqa: ASYNC110 - تنتظر إذاعة ممكن تاخذ دقايق
        await asyncio.sleep(0.5)


async def _run(bot: Bot, broadcast_id: int) -> None:
    _active.add(broadcast_id)
    try:
        await _wait_turn(broadcast_id)
        await _send_all(bot, broadcast_id)
    finally:
        _active.discard(broadcast_id)


async def _send_all(bot: Bot, broadcast_id: int) -> None:
    job = await db.one("SELECT * FROM broadcasts WHERE id = ?", broadcast_id)
    if job["kind"] == "daily":
        question = await db.one("SELECT * FROM daily_challenge WHERE id = ?", job["ref"])
        if not question:
            await db.run("UPDATE broadcasts SET status = 'cancelled' WHERE id = ?", broadcast_id)
            return
        text, markup = daily_message(question)
        size = A_SECOND

        def make(user_id: int):
            return bot.send_message(user_id, text, reply_markup=markup)
    else:
        options = json.loads(job["options"] or "{}")
        options["ids"] = options.get("ids") or [job["message_id"]]
        make = sender(bot, job["kind"], job["by_id"], options)
        size = max(A_SECOND // len(options["ids"]), 2)  # الألبوم كل صورة بيه رسالة: دفعته أصغر

    total = await audience(job["kind"])
    alerts = "AND daily_alerts = 1 AND is_registered = 1" if job["kind"] == "daily" else ""
    stop = kb(btn("⏹ وگفها", f"cast_stop_{broadcast_id}", RED))
    board, shown, refused = None, 0.0, False
    with contextlib.suppress(TelegramAPIError):
        board = await bot.send_message(job["by_id"], _report(job, total, False), reply_markup=stop)
    while job["status"] == "running":
        batch = [row["user_id"] for row in await db.all(
            f"SELECT user_id FROM users WHERE is_blocked = 0 AND user_id > ? {alerts} ORDER BY user_id LIMIT ?",
            job["last_id"], size)]
        if not batch:
            await db.run("UPDATE broadcasts SET status = 'done' WHERE id = ? AND status = 'running'", broadcast_id)
            break
        began, kept = time.monotonic(), []
        totals = await send_paced(bot, batch, make, kept)
        if not totals["sent"] and totals["failed"]:
            if totals["refused"] == totals["failed"]:
                # ولا وحدة وصلت وتليگرام رافض الرسالة نفسها (ما تنّسخ، أو انحذفت): ما نكمل على الباقين
                await db.run("UPDATE broadcasts SET status = 'cancelled', failed = failed + ? WHERE id = ?",
                             totals["failed"], broadcast_id)
                refused = True
                break
            log.warning("الإذاعة %s: ما وصلت لتليگرام، أرجع أحاول بعد %s ثانية", broadcast_id, OUTAGE_WAIT)
            await asyncio.sleep(OUTAGE_WAIT)
            job = await db.one("SELECT * FROM broadcasts WHERE id = ?", broadcast_id)
            continue
        rows = [(broadcast_id, user_id, message_id) for user_id, result in kept for message_id in _message_ids(result)]
        async with db.tx():
            if rows:
                await db.run(f"INSERT INTO broadcast_messages VALUES {', '.join(['(?, ?, ?)'] * len(rows))}",
                             *(value for row in rows for value in row))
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
    undo = btn("🗑 احذفها من عند الكل", f"cast_del_{broadcast_id}", RED) if job["sent"] else None
    note = ("\n\n⚠️ تليگرام ما قبل هالرسالة (ما تنّسخ، أو انحذفت من محادثتك)، فوگفت. "
            "جربها بزر «جربها عليّ» قبل ما تذيع.") if refused else ""
    await notify(bot, job["by_id"], _report(job, total, True) + note, kb(undo, back("owner_panel", "🔙 لوحة المالك")))


async def _remove(bot: Bot, user_id: int, message_id: int) -> bool:
    for _ in range(3):
        try:
            await bot.delete_message(user_id, message_id)
            return True
        except TelegramRetryAfter as wait:
            await asyncio.sleep(wait.retry_after + 0.5)
        except TelegramAPIError:
            return False  # الطالب حذفها، أو حظر البوت
    return False


async def _forget(bot: Bot, broadcast_id: int) -> None:
    job = await db.one("SELECT * FROM broadcasts WHERE id = ?", broadcast_id)
    removed = 0
    while True:
        rows = await db.all("SELECT rowid, user_id, message_id FROM broadcast_messages WHERE broadcast_id = ? LIMIT ?",
                            broadcast_id, A_SECOND)
        if not rows:
            break
        began = time.monotonic()
        removed += sum(await asyncio.gather(*(_remove(bot, row["user_id"], row["message_id"]) for row in rows)))
        await db.run(f"DELETE FROM broadcast_messages WHERE rowid IN ({', '.join('?' * len(rows))})",
                     *(row["rowid"] for row in rows))
        await asyncio.sleep(max(0.0, 1 - (time.monotonic() - began)) if len(rows) == A_SECOND else 0)
    await db.run("UPDATE broadcasts SET status = 'deleted' WHERE id = ?", broadcast_id)
    await notify(bot, job["by_id"], f"🗑 <b>انحذفت الإذاعة</b>\n\nراحت من عند {count(removed, 'student')}.",
                 kb(back("owner_panel", "🔙 لوحة المالك")))


async def tidy() -> None:
    """أرقام الرسائل تنحفظ يومين بس: بعدها تليگرام ما يحذف."""
    await db.run("DELETE FROM broadcast_messages WHERE broadcast_id IN (SELECT id FROM broadcasts WHERE at < ?)",
                 clock.epoch() - FORGET_AFTER)
