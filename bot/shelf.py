"""رف المحاضرات: مادة ← فصل ← (قسم داخله)، وبكل مكان أزرار محاضرات. مفصول كلياً عن مواد الامتحانات.

كل مكان «قسم» بجدول shelves، وفوقه قسم ثاني أو 0 (الرف نفسه). الكادر يتحكم بيه كله من البوت.
"""

import re

from bot.database import db
from bot.library import NAME_ROOM
from bot.ui import ARABIC_DIGITS, clip

ROOM = 80  # أكثر أزرار بمكان واحد (تليگرام: 100 زر بالرسالة، وياها أزرار التحكم)
WORD = "المحاضرة"
ICONS = {"document": "📄", "video": "🎬", "audio": "🎧", "voice": "🎙", "photo": "🖼", "animation": "🎞",
         "video_note": "🎬", "text": "🔗"}
WAITING = "🕓"  # زرها موجود ومحتواها بعده ما نزل
TABLES = {"f": ("shelves", "parent_id"), "l": ("lectures", "shelf_id")}
ORDER = "ORDER BY COALESCE(sort, id), id"
UNDER = """WITH RECURSIVE under(id) AS (SELECT ?1 UNION SELECT s.id FROM exams.shelves s JOIN under u ON s.parent_id = u.id)
           SELECT id FROM under"""  # القسم وكل اللي جواه


# ---------------------------------------------------------------- الأقسام

async def folder(folder_id: int):
    return await db.one("SELECT * FROM shelves WHERE id = ?", folder_id)


async def folders(parent: int) -> list:
    return await db.all(f"SELECT * FROM shelves WHERE parent_id = ? {ORDER}", parent)


async def path(folder_id: int) -> list:
    """من المادة لحد القسم."""
    return await db.all(
        """WITH RECURSIVE up(id, parent_id, name, teacher, step) AS (
               SELECT id, parent_id, name, teacher, 0 FROM shelves WHERE id = ?
               UNION SELECT s.id, s.parent_id, s.name, s.teacher, up.step + 1 FROM shelves s JOIN up ON s.id = up.parent_id)
           SELECT id, name, teacher FROM up ORDER BY step DESC""", folder_id)


async def path_text(folder_id: int) -> str:
    return " ← ".join(row["name"] for row in await path(folder_id))


async def add_folder(parent: int, name: str) -> int:
    return (await db.run("INSERT INTO exams.shelves (parent_id, name) VALUES (?, ?)", parent, clip(name, NAME_ROOM))).id


async def folder_named(parent: int, name: str) -> int:
    """القسم بهالاسم، وإذا ماكو يسويه."""
    name = clip(name, NAME_ROOM)
    found = next((row["id"] for row in await folders(parent) if row["name"] == name), None)
    return found or await add_folder(parent, name)


async def set_teacher(folder_id: int, name: str | None) -> None:
    """أستاذ المادة. None يمسح اسمه."""
    await db.run("UPDATE exams.shelves SET teacher = ? WHERE id = ?", clip(name, NAME_ROOM) if name else None, folder_id)


async def stocked() -> set[int]:
    """الأقسام اللي بيها محاضرات، هي أو اللي جواها. الفارغ ما ينعرض للطالب."""
    return {row["id"] for row in await db.all(
        """WITH RECURSIVE up(id) AS (SELECT DISTINCT shelf_id FROM lectures WHERE shelf_id IS NOT NULL
               UNION SELECT s.parent_id FROM shelves s JOIN up ON s.id = up.id)
           SELECT id FROM up""")}


async def totals(folder_id: int) -> dict:
    """شكد بالمكان وكل اللي جواه: محاضرات، واللي بيها محتوى منهن."""
    return dict(await db.one(
        f"""SELECT COUNT(*) AS lectures,
                   COALESCE(SUM(EXISTS (SELECT 1 FROM lecture_files WHERE lecture_id = l.id)), 0) AS full
            FROM lectures l WHERE shelf_id IN ({UNDER})""", folder_id))


async def drop_folder(folder_id: int) -> None:
    """القسم وكل اللي جواه. 0 يمسح الرف كله."""
    async with db.tx():
        inside = [row["id"] for row in await db.all(UNDER, folder_id)]
        for one in inside:
            await db.run("""DELETE FROM exams.lecture_files WHERE lecture_id IN
                            (SELECT id FROM exams.lectures WHERE shelf_id = ?)""", one)
            await db.run("DELETE FROM exams.lectures WHERE shelf_id = ?", one)
            await db.run("DELETE FROM exams.shelves WHERE id = ?", one)


# ---------------------------------------------------------------- المحاضرات

async def lectures(folder_id: int) -> list[dict]:
    rows = await db.all(
        """SELECT l.id, l.title, COUNT(f.id) AS n, MIN(f.msg_type) AS kind FROM lectures l
           LEFT JOIN lecture_files f ON f.lecture_id = l.id WHERE l.shelf_id = ?
           GROUP BY l.id ORDER BY COALESCE(l.sort, l.id), l.id""", folder_id)
    return [{"id": row["id"], "title": row["title"], "n": row["n"],
             "icon": ICONS.get(row["kind"], "📚") if row["n"] else WAITING} for row in rows]


async def lecture(lecture_id: int):
    return await db.one("SELECT * FROM lectures WHERE id = ? AND shelf_id IS NOT NULL", lecture_id)


async def files(lecture_id: int) -> list:
    return await db.all("SELECT * FROM lecture_files WHERE lecture_id = ? ORDER BY id", lecture_id)


async def room_left(folder_id: int) -> int:
    return ROOM - len(await lectures(folder_id)) - len(await folders(folder_id))


async def add_lecture(folder_id: int, title: str) -> int:
    return (await db.run("INSERT INTO exams.lectures (shelf_id, title) VALUES (?, ?)",
                         folder_id, clip(title, NAME_ROOM))).id


def wanted(text: str) -> tuple[int, str] | list[str] | None:
    """شنو كتب الأدمن: «31» أو «31 درس» ← (العدد، الكلمة)، أو أسماء كل اسم بسطر."""
    names = [clip(line, NAME_ROOM) for line in text.split("\n") if line.strip()]
    if len(names) == 1 and (match := re.fullmatch(r"(\d{1,4})(?:\s+(\D+))?", names[0].translate(ARABIC_DIGITS))):
        return int(match[1]), (match[2] or WORD).strip()
    return names or None


async def add_numbered(folder_id: int, total: int, word: str = WORD) -> None:
    """المحاضرة 1، المحاضرة 2… وإذا أكو من قبل يكمل على آخر رقم."""
    taken = [int(match[1]) for row in await lectures(folder_id)
             if (match := re.fullmatch(rf"{re.escape(word)} (\d+)", row["title"]))]
    first = max(taken, default=0) + 1
    async with db.tx():
        for number in range(first, first + total):
            await add_lecture(folder_id, f"{word} {number}")


async def renumber(folder_id: int) -> int:
    """يرقّمها من جديد 1، 2، 3 حسب ترتيبها. بس اللي اسمها كلمة ورقم، والأسماء الخاصة ما تنلمس."""
    counts: dict[str, int] = {}
    changed = 0
    async with db.tx():
        for row in await lectures(folder_id):
            if match := re.fullmatch(r"(\S+) \d+", row["title"]):
                counts[match[1]] = counts.get(match[1], 0) + 1
                title = f"{match[1]} {counts[match[1]]}"
                if title != row["title"]:
                    changed += 1
                    await rename("l", row["id"], title)
    return changed


async def next_waiting(row) -> dict | None:
    """المحاضرة الفارغة اللي بعد هاي بنفس المكان، وإذا ماكو بعدها فأول فارغة."""
    every = await lectures(row["shelf_id"])
    place = next((n for n, one in enumerate(every) if one["id"] == row["id"]), 0)
    return next((one for one in every[place + 1:] + every[:place] if not one["n"]), None)


async def add_file(lecture_id: int, kind: str, file_id: str | None, text: str | None) -> None:
    await db.run("INSERT INTO exams.lecture_files (lecture_id, msg_type, file_id, text_data) VALUES (?, ?, ?, ?)",
                 lecture_id, kind, file_id, text)


async def drop_last_file(lecture_id: int) -> None:
    await db.run("""DELETE FROM exams.lecture_files WHERE id =
                    (SELECT MAX(id) FROM exams.lecture_files WHERE lecture_id = ?)""", lecture_id)


async def drop_files(ids: list[int]) -> None:
    """يفرّغ المحاضرات. أزرارها تبقى."""
    async with db.tx():
        for one in ids:
            await db.run("DELETE FROM exams.lecture_files WHERE lecture_id = ?", one)


async def drop_lectures(ids: list[int]) -> None:
    async with db.tx():
        for one in ids:
            await db.run("DELETE FROM exams.lecture_files WHERE lecture_id = ?", one)
            await db.run("DELETE FROM exams.lectures WHERE id = ?", one)


async def merge_lectures(ids: list[int]) -> None:
    """كل الملفات تصير محاضرة وحدة باسم الأولى."""
    async with db.tx():
        for other in ids[1:]:
            await db.run("UPDATE exams.lecture_files SET lecture_id = ? WHERE lecture_id = ?", ids[0], other)
            await db.run("DELETE FROM exams.lectures WHERE id = ?", other)


# ---------------------------------------------------------------- للاثنين: f قسم، l محاضرة

async def rename(kind: str, one: int, name: str) -> None:
    column = "name" if kind == "f" else "title"
    await db.run(f"UPDATE exams.{TABLES[kind][0]} SET {column} = ? WHERE id = ?", clip(name, NAME_ROOM), one)


async def move(kind: str, one: int, before: int | None) -> None:
    """ينقله قبل واحد من نفس المكان، أو للأخير."""
    table, up = TABLES[kind]
    row = await db.one(f"SELECT {up} AS up FROM {table} WHERE id = ?", one)
    if not row:
        return
    ids = [each["id"] for each in await db.all(f"SELECT id FROM {table} WHERE {up} = ? {ORDER}", row["up"])
           if each["id"] != one]
    ids.insert(ids.index(before) if before in ids else len(ids), one)
    async with db.tx():
        for place, each in enumerate(ids, 1):
            await db.run(f"UPDATE exams.{table} SET sort = ? WHERE id = ?", place, each)


# ---------------------------------------------------------------- من مواد الامتحانات

async def adopt() -> None:
    """محاضرات قبل 3.0 جانت داخل مواد الامتحانات: تنتقل للرف بنفس مكانها وأسمائها، وما يضيع منها شي."""
    rows = await db.all(
        """SELECT l.id, s.name AS subject, c.name AS chapter, t.name AS topic FROM lectures l
           LEFT JOIN topics t ON t.id = l.topic_id LEFT JOIN chapters c ON c.id = COALESCE(l.chapter_id, t.chapter_id)
           JOIN subjects s ON s.id = COALESCE(l.subject_id, c.subject_id)
           WHERE l.shelf_id IS NULL ORDER BY l.id""")
    for row in rows:
        place = 0
        for name in (row["subject"], row["chapter"], row["topic"]):
            if name:
                place = await folder_named(place, name)
        await db.run("UPDATE exams.lectures SET shelf_id = ?, subject_id = NULL, chapter_id = NULL, topic_id = NULL "
                     "WHERE id = ?", place, row["id"])
