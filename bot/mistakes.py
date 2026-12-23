"""أخطائي: كل سؤال يغلط بيه الطالب ينحفظ، ويرجعله بمواعيد تتباعد لحد ما يجاوبه صح 3 مرات.

أول مراجعة مباشرة، والثانية بعد يومين، والثالثة بعد أسبوع. وإذا غلط بيه مرة ثانية يرجع من الأول.
"""

from bot import clock, library, points
from bot.database import db

STEPS = (0, 2, 7)  # أيام قبل كل مراجعة
A_TIME = 10
A_DAY = 10  # نقاط تصحيح الأخطاء باليوم: الغلط بالقصد وتصحيحه ما يصير طريق للنقاط

_WHERE = """FROM mistakes m JOIN questions q ON q.id = m.question_id JOIN quizzes z ON z.id = q.quiz_id
            LEFT JOIN topics t ON t.id = z.topic_id LEFT JOIN chapters c ON c.id = COALESCE(z.chapter_id, t.chapter_id)
            JOIN subjects s ON s.id = COALESCE(z.subject_id, c.subject_id)"""


async def wrong(user_id: int, question_id: int) -> None:
    await db.run(
        """INSERT INTO mistakes (user_id, question_id, stage, due, at) VALUES (?, ?, 0, ?, ?)
           ON CONFLICT(user_id, question_id) DO UPDATE SET stage = 0, due = excluded.due, at = excluded.at""",
        user_id, question_id, clock.day(STEPS[0]), clock.epoch())


async def right(user_id: int, question_id: int) -> int | None:
    """جاوبه صح بوقته: يصعد درجة. إذا صارن 3 ينشال من أخطائه ويرجع نقاطه، وإلا None."""
    async with db.tx():
        row = await db.one("SELECT stage, due FROM mistakes WHERE user_id = ? AND question_id = ?", user_id, question_id)
        if not row or row["due"] > clock.day():
            return None
        stage = row["stage"] + 1
        if stage < len(STEPS):
            await db.run("UPDATE mistakes SET stage = ?, due = ? WHERE user_id = ? AND question_id = ?",
                         stage, clock.day(STEPS[stage]), user_id, question_id)
            return None
        await db.run("DELETE FROM mistakes WHERE user_id = ? AND question_id = ?", user_id, question_id)
        await points.bump(user_id, "fixed", "")
        return await points.award_capped(user_id, 1, "fixed", A_DAY)


async def due_count(user_id: int) -> int:
    return await db.value(
        "SELECT COUNT(*) FROM mistakes m JOIN questions q ON q.id = m.question_id WHERE m.user_id = ? AND m.due <= ?",
        user_id, clock.day())


async def by_subject(user_id: int) -> list:
    """كل مادة: كم غلط للمراجعة هسه (due)، وكم بالكل (n)."""
    return await db.all(
        f"""SELECT 's' || s.id AS code, s.name, SUM(m.due <= ?) AS due, COUNT(*) AS n {_WHERE}
            WHERE m.user_id = ? GROUP BY s.id ORDER BY due DESC, n DESC""", clock.day(), user_id)


async def pick(user_id: int, code: str = "", limit: int = A_TIME) -> list[int]:
    """أسئلة المراجعة: اللي وصل موعدها أول، وإذا ماكو نجيب من الباقي (تدريب زيادة)."""
    where, args = "", ()
    if await library.place(code):
        where, args = "AND s.id = ?", (int(code[1:]),)
    return [row["id"] for row in await db.all(
        f"SELECT q.id {_WHERE} WHERE m.user_id = ? {where} ORDER BY m.due > ?, m.due, m.at LIMIT ?",
        user_id, *args, clock.day(), limit)]


async def written(user_id: int, limit: int = 25) -> list:
    """الأخطاء ويه أجوبتها الصحيحة، للقراءة."""
    return await db.all(
        f"""SELECT q.question_text, q.correct_answer, q.why, s.name {_WHERE} WHERE m.user_id = ?
            ORDER BY m.due, m.at DESC LIMIT ?""", user_id, limit)
