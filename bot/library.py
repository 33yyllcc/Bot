"""مكتبة المواد: مادة ← فصل ← (موضوع)، وبكل مكان محاضرات وامتحانات.

المكان ينكتب برمز قصير: s3 = المادة 3، c12 = الفصل 12، t5 = الموضوع 5.
"""

from typing import NamedTuple

from bot.database import db
from bot.reader import draft
from bot.ui import clip

LEVELS = {"s": ("subjects", "subject_id"), "c": ("chapters", "chapter_id"), "t": ("topics", "topic_id")}
NAME_ROOM = 60

STREAMS = {
    "sci": ("العلمي", ("الإسلامية", "العربي", "الإنكليزي", "الرياضيات", "الفيزياء", "الكيمياء", "الأحياء")),
    "lit": ("الأدبي", ("الإسلامية", "العربي", "الإنكليزي", "الرياضيات", "التاريخ", "الجغرافية", "الاقتصاد")),
}
ORDINALS = ("الأول", "الثاني", "الثالث", "الرابع", "الخامس", "السادس", "السابع", "الثامن", "التاسع", "العاشر")


class Place(NamedTuple):
    code: str
    name: str
    path: str      # فيزياء ← الفصل الأول
    parent: str    # رمز اللي فوقه، أو "" للمادة


async def place(code: str | None) -> Place | None:
    kind, number = (code or "")[:1], (code or "")[1:]
    if kind not in LEVELS or not number.isdigit():
        return None
    row = await db.one({
        "s": "SELECT name, name AS path, NULL AS up FROM subjects WHERE id = ?",
        "c": """SELECT c.name, s.name || ' ← ' || c.name AS path, 's' || s.id AS up
                FROM chapters c JOIN subjects s ON s.id = c.subject_id WHERE c.id = ?""",
        "t": """SELECT t.name, s.name || ' ← ' || c.name || ' ← ' || t.name AS path, 'c' || c.id AS up
                FROM topics t JOIN chapters c ON c.id = t.chapter_id JOIN subjects s ON s.id = c.subject_id
                WHERE t.id = ?""",
    }[kind], int(number))
    return Place(code, row["name"], row["path"], row["up"] or "") if row else None


def home_of(row) -> str:
    """مكان امتحان أو محاضرة."""
    if row["topic_id"]:
        return f"t{row['topic_id']}"
    return f"c{row['chapter_id']}" if row["chapter_id"] else f"s{row['subject_id']}"


async def children(code: str) -> list:
    """اللي داخل المكان: مواد (code فارغ)، أو فصول، أو مواضيع. كل واحد وياه رمزه."""
    kind, number = code[:1], int(code[1:] or 0)
    if not kind:
        return await db.all("SELECT 's' || id AS code, name FROM subjects ORDER BY id")
    if kind == "s":
        return await db.all("SELECT 'c' || id AS code, name FROM chapters WHERE subject_id = ? ORDER BY id", number)
    if kind == "c":
        return await db.all("SELECT 't' || id AS code, name FROM topics WHERE chapter_id = ? ORDER BY id", number)
    return []


async def filled(kind: str | None = None) -> set[str]:
    """الأماكن اللي بيها شي للطالب: امتحانات (quizzes)، محاضرات (lectures)، أو أي واحد منهن. الفارغ ما ينعرض.

    المحاضرة تنحسب حتى لو بعدها بدون ملفات: زرها يبين والمحتوى يجي بعدين.
    """
    assert kind in (None, "quizzes", "lectures")
    parts = {
        "quizzes": """SELECT subject_id, chapter_id, topic_id FROM quizzes q
                      WHERE EXISTS (SELECT 1 FROM questions WHERE quiz_id = q.id)""",
        "lectures": "SELECT subject_id, chapter_id, topic_id FROM lectures",
    }
    items = " UNION ALL ".join(parts[key] for key in ([kind] if kind else parts))
    rows = await db.all(
        f"""WITH items AS ({items}),
           in_topics AS (SELECT topic_id AS id FROM items WHERE topic_id IS NOT NULL),
           in_chapters AS (SELECT chapter_id AS id FROM items WHERE chapter_id IS NOT NULL
                           UNION SELECT chapter_id FROM topics WHERE id IN in_topics),
           in_subjects AS (SELECT subject_id AS id FROM items WHERE subject_id IS NOT NULL
                           UNION SELECT subject_id FROM chapters WHERE id IN in_chapters)
           SELECT 't' || id AS code FROM in_topics UNION SELECT 'c' || id FROM in_chapters
           UNION SELECT 's' || id FROM in_subjects""")
    return {row["code"] for row in rows}


async def add_child(code: str, name: str) -> str:
    """مادة أو فصل أو موضوع جديد. يرجع رمزه."""
    kind, number, name = code[:1], int(code[1:] or 0), clip(name, NAME_ROOM)
    if not kind:
        return f"s{(await db.run('INSERT INTO exams.subjects (name) VALUES (?)', name)).id}"
    if kind == "s":
        return f"c{(await db.run('INSERT INTO exams.chapters (name, subject_id) VALUES (?, ?)', name, number)).id}"
    return f"t{(await db.run('INSERT INTO exams.topics (name, chapter_id) VALUES (?, ?)', name, number)).id}"


async def rename(code: str, name: str) -> None:
    await db.run(f"UPDATE exams.{LEVELS[code[0]][0]} SET name = ? WHERE id = ?", clip(name, NAME_ROOM), int(code[1:]))


async def add_stream(key: str) -> int:
    """مواد العلمي أو الأدبي بضغطة. الموجود ما يتكرر."""
    async with db.tx():
        have = {row["name"].removeprefix("ال") for row in await children("")}
        fresh = [name for name in STREAMS[key][1] if name.removeprefix("ال") not in have]
        for name in fresh:
            await add_child("", name)
    return len(fresh)


async def add_chapters(code: str, total: int) -> None:
    """الفصل الأول، الثاني… لحد العدد المطلوب."""
    async with db.tx():
        have = {row["name"] for row in await children(code)}
        for ordinal in ORDINALS[:total]:
            if f"الفصل {ordinal}" not in have:
                await add_child(code, f"الفصل {ordinal}")


async def remember(user_id: int, code: str) -> None:
    await db.run("UPDATE users SET last_place = ? WHERE user_id = ?", code, user_id)


async def last_place(user_id: int) -> Place | None:
    return await place(await db.value("SELECT last_place FROM users WHERE user_id = ?", user_id))


# ---------------------------------------------------------------- الامتحانات والأسئلة

async def quizzes(code: str) -> list:
    return await db.all(
        f"""SELECT q.id, q.name, (SELECT COUNT(*) FROM questions WHERE quiz_id = q.id) AS n FROM quizzes q
            WHERE q.{LEVELS[code[0]][1]} = ? ORDER BY q.id""", int(code[1:]))


# حدود تليگرام للاستطلاع (300 للسؤال ومنها رقمه، 100 للخيار، 200 للشرح)
POLL_QUESTION, POLL_OPTION, POLL_WHY = 285, 100, 200


async def questions(code: str = "", for_poll: bool = False) -> list[int]:
    """أرقام أسئلة المكان وكل اللي جواه (code فارغ: كل المواد)، بدون تكرار نفس السؤال.

    for_poll: بس اللي ينزل كاستطلاع بالكروب: بدون صورة، وكلامه وخياراته ضمن حدود تليگرام.
    """
    where = ["1"]
    if code:
        where.append(f"quiz_id IN ({','.join(map(str, await inside('quizzes', code))) or 0})")
    if for_poll:
        where.append(f"""photo IS NULL AND length(question_text) <= {POLL_QUESTION} AND COALESCE(wrong1, '') != ''
                         AND length(correct_answer) <= {POLL_OPTION} AND length(wrong1) <= {POLL_OPTION}
                         AND length(COALESCE(wrong2, '')) <= {POLL_OPTION}
                         AND length(COALESCE(wrong3, '')) <= {POLL_OPTION}""")
    rows = await db.all(f"SELECT MIN(id) AS id FROM questions WHERE {' AND '.join(where)} GROUP BY question_text")
    return [row["id"] for row in rows]


def options_of(question) -> list[str]:
    """خيارات السؤال بدون الفارغ والمكرر، والصحيح أول واحد."""
    return [option for option in dict.fromkeys(
        (question["correct_answer"], question["wrong1"], question["wrong2"], question["wrong3"])) if option]


async def new_quiz_name(code: str) -> str:
    """امتحان الفصل الأول، وإذا موجود: امتحان الفصل الأول 2."""
    spot, taken = await place(code), {row["name"] for row in await quizzes(code)}
    base, number = clip(f"امتحان {spot.name}", NAME_ROOM - 4), 1
    while (name := base if number == 1 else f"{base} {number}") in taken:
        number += 1
    return name


async def add_quiz(code: str, name: str) -> int:
    return (await db.run(f"INSERT INTO exams.quizzes (name, {LEVELS[code[0]][1]}) VALUES (?, ?)",
                         clip(name, NAME_ROOM), int(code[1:]))).id


def _columns(item: dict) -> tuple:
    wrong = [option for place, option in enumerate(item["options"]) if place != item["right"]]
    return (item["q"], item["options"][item["right"]], *(wrong + [None, None])[:3], item["why"], item["photo"])


async def add_question(quiz_id: int, item: dict) -> int:
    return (await db.run(
        """INSERT INTO exams.questions (quiz_id, question_text, correct_answer, wrong1, wrong2, wrong3, why, photo)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", quiz_id, *_columns(item))).id


async def change_question(question_id: int, item: dict) -> None:
    await db.run(
        """UPDATE exams.questions SET question_text = ?, correct_answer = ?, wrong1 = ?, wrong2 = ?, wrong3 = ?,
               why = ?, photo = ? WHERE id = ?""", *_columns(item), question_id)


def question_item(row) -> dict:
    options = [row["correct_answer"], *(row[key] for key in ("wrong1", "wrong2", "wrong3") if row[key])]
    return draft(row["question_text"], options, 0, row["why"], row["photo"])


async def add_daily(item: dict, points: int) -> int:
    return (await db.run(
        """INSERT INTO exams.daily_challenge (q_text, correct, w1, w2, w3, why, photo, points)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", *_columns(item), points)).id


# ---------------------------------------------------------------- المحاضرات

ICONS = {"document": "📄", "video": "🎬", "audio": "🎧", "voice": "🎙", "photo": "🖼", "animation": "🎞",
         "video_note": "🎬", "text": "🔗"}
WAITING = "🕓"  # محاضرة زرها موجود ومحتواها بعده ما نزل


async def lectures(code: str) -> list:
    rows = await db.all(
        f"""SELECT l.id, l.title, COUNT(f.id) AS n, MIN(f.msg_type) AS kind FROM lectures l
            LEFT JOIN lecture_files f ON f.lecture_id = l.id WHERE l.{LEVELS[code[0]][1]} = ? GROUP BY l.id ORDER BY l.id""",
        int(code[1:]))
    return [{"id": row["id"], "title": row["title"], "n": row["n"],
             "icon": ICONS.get(row["kind"], "📚") if row["n"] else WAITING} for row in rows]


async def next_waiting(row) -> dict | None:
    """المحاضرة الفارغة اللي بعد هاي بنفس المكان، وإذا ماكو بعدها فأول فارغة."""
    empty = [one for one in await lectures(home_of(row)) if not one["n"] and one["id"] != row["id"]]
    return next((one for one in empty if one["id"] > row["id"]), empty[0] if empty else None)


async def lecture(lecture_id: int):
    return await db.one("SELECT * FROM lectures WHERE id = ?", lecture_id)


async def lecture_files(lecture_id: int) -> list:
    return await db.all("SELECT * FROM lecture_files WHERE lecture_id = ? ORDER BY id", lecture_id)


async def add_lecture(code: str, title: str) -> int:
    return (await db.run(f"INSERT INTO exams.lectures (title, {LEVELS[code[0]][1]}) VALUES (?, ?)",
                         clip(title, NAME_ROOM), int(code[1:]))).id


async def add_file(lecture_id: int, kind: str, file_id: str | None, text: str | None) -> None:
    await db.run("INSERT INTO exams.lecture_files (lecture_id, msg_type, file_id, text_data) VALUES (?, ?, ?, ?)",
                 lecture_id, kind, file_id, text)


async def drop_files(lecture_id: int, last_only: bool = False) -> None:
    """يفرّغ المحاضرة، أو يشيل آخر ملف بس. المحاضرة نفسها تبقى."""
    where = "id = (SELECT MAX(id) FROM exams.lecture_files WHERE lecture_id = ?)" if last_only else "lecture_id = ?"
    await db.run(f"DELETE FROM exams.lecture_files WHERE {where}", lecture_id)


async def merge_lectures(ids: list[int]) -> None:
    """كل الملفات تصير محاضرة وحدة باسم الأولى."""
    async with db.tx():
        for other in ids[1:]:
            await db.run("UPDATE exams.lecture_files SET lecture_id = ? WHERE lecture_id = ?", ids[0], other)
            await db.run("DELETE FROM exams.lectures WHERE id = ?", other)


async def drop_lecture(lecture_id: int) -> None:
    async with db.tx():
        await db.run("DELETE FROM exams.lecture_files WHERE lecture_id = ?", lecture_id)
        await db.run("DELETE FROM exams.lectures WHERE id = ?", lecture_id)


# ---------------------------------------------------------------- الحذف: وياه كل اللي داخله

async def inside(table: str, code: str) -> list[int]:
    """أرقام الامتحانات أو المحاضرات بالمكان وكل اللي جواه."""
    assert table in ("quizzes", "lectures")
    number = int(code[1:])
    rows = await db.all({
        "s": f"""SELECT id FROM {table} WHERE subject_id = ?1
                 OR chapter_id IN (SELECT id FROM chapters WHERE subject_id = ?1)
                 OR topic_id IN (SELECT t.id FROM topics t JOIN chapters c ON c.id = t.chapter_id
                                 WHERE c.subject_id = ?1)""",
        "c": f"""SELECT id FROM {table} WHERE chapter_id = ?1
                 OR topic_id IN (SELECT id FROM topics WHERE chapter_id = ?1)""",
        "t": f"SELECT id FROM {table} WHERE topic_id = ?1",
    }[code[0]], number)
    return [row["id"] for row in rows]


async def drop_quiz(quiz_id: int) -> None:
    async with db.tx():
        await db.run("DELETE FROM exams.questions WHERE quiz_id = ?", quiz_id)
        await db.run("DELETE FROM exams.quizzes WHERE id = ?", quiz_id)


async def drop_place(code: str) -> None:
    number = int(code[1:])
    async with db.tx():
        for quiz_id in await inside("quizzes", code):
            await drop_quiz(quiz_id)
        for lecture_id in await inside("lectures", code):
            await drop_lecture(lecture_id)
        if code[0] == "s":
            await db.run(
                "DELETE FROM exams.topics WHERE chapter_id IN (SELECT id FROM chapters WHERE subject_id = ?)", number)
            await db.run("DELETE FROM exams.chapters WHERE subject_id = ?", number)
        elif code[0] == "c":
            await db.run("DELETE FROM exams.topics WHERE chapter_id = ?", number)
        await db.run(f"DELETE FROM exams.{LEVELS[code[0]][0]} WHERE id = ?", number)
