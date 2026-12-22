"""الامتحان المعلّق: إذا الطالب طلع بنص الامتحان (إشعار، قائمة، أي زر) يرجعله من نفس السؤال."""

import json

from bot import clock
from bot.database import db

EXAM_STATE = "Exam:active"


async def save(user_id: int, data: dict) -> None:
    await db.run("INSERT OR REPLACE INTO paused_exams (user_id, quiz_id, name, at, data) VALUES (?, ?, ?, ?, ?)",
                 user_id, data["quiz"], data["name"], clock.epoch(), json.dumps(data, ensure_ascii=False))


async def waiting(user_id: int):
    return await db.one("SELECT quiz_id, name FROM paused_exams WHERE user_id = ?", user_id)


async def take(user_id: int) -> dict | None:
    """يرجع الامتحان ويشيله من المعلّق. وقت الغياب ما ينحسب عليه."""
    row = await db.one("SELECT * FROM paused_exams WHERE user_id = ?", user_id)
    if not row:
        return None
    await drop(user_id)
    data = json.loads(row["data"])
    data["began"] += clock.epoch() - row["at"]
    return data


async def drop(user_id: int) -> None:
    await db.run("DELETE FROM paused_exams WHERE user_id = ?", user_id)
