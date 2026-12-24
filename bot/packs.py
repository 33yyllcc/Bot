"""ملف الأسئلة الجاهز: مادة كاملة بفصولها ومواضيعها وامتحاناتها بملف json واحد، ينضاف للبوت بضغطة.

الشكل (docs/PACK.md بي الشرح الكامل):
{"format": "bait-pack-1", "subject": "الفيزياء", "exams": [...],
 "chapters": [{"name": "الفصل الأول", "exams": [...], "topics": [{"name": "المتسعات", "exams": [...]}]}]}
وأي مكان يگدر يكون بي "lectures": ["المحاضرة 1", …]: أزرار محاضرات فارغة، والكادر يعبيها من البوت.
والامتحان: {"name": "امتحان الفصل الأول (1)", "questions": [{"q": "…", "options": ["…", "…"], "answer": 0, "why": "…"}]}

للفحص قبل الإرسال:  python -m bot.packs الملف.json
"""

import json
import sys
from pathlib import Path

from bot.reader import MAX_OPTIONS, OPTION_ROOM, WHY_ROOM, draft, problem
from bot.ui import clip, count

FORMAT = "bait-pack-1"
FILE_ROOM = 5 * 1024 * 1024
NAME_ROOM = 60
LECTURES = 60  # أكثر عدد محاضرات بمكان واحد (تليگرام: 100 زر بالرسالة)
SHOWN = 12  # أكثر عدد أخطاء ينعرض


class BadPack(Exception):
    """الملف ما ينضاف. الرسالة تگول وين العلة بالضبط."""


def _text(value) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _question(raw, where: str, errors: list[str]) -> dict | None:
    if not isinstance(raw, dict):
        errors.append(f"{where}: مو سؤال")
        return None
    options = [_text(option) for option in raw.get("options") or [] if _text(option)] if isinstance(
        raw.get("options"), list) else []
    right, why = raw.get("answer"), _text(raw.get("why"))
    item = draft(_text(raw.get("q")), options, right if type(right) is int else None, why)
    trouble = problem(item)
    if not trouble and not 2 <= len(options) <= MAX_OPTIONS:
        trouble = "لازم من خيارين إلى 4"
    if not trouble and any(len(option) > OPTION_ROOM for option in options):
        trouble = "خيار طويل هواية"
    if not trouble and (item["right"] is None or not 0 <= item["right"] < len(options)):
        trouble = "answer لازم رقم الخيار الصح (يبدي من 0)"
    if not trouble and len(why) > WHY_ROOM:
        trouble = "الشرح طويل هواية"
    if trouble:
        errors.append(f"{where}: {trouble}")
        return None
    return item


def _exams(raw, where: str, errors: list[str]) -> list[dict]:
    exams, seen = [], set()
    for number, exam in enumerate(raw if isinstance(raw, list) else [], 1):
        name = clip(_text(exam.get("name")) if isinstance(exam, dict) else "", NAME_ROOM)
        spot = f"{where} ← الامتحان {number}"
        if not name or name in seen:
            errors.append(f"{spot}: {'الاسم مكرر' if name else 'بدون اسم'}")
            continue
        seen.add(name)
        given = exam.get("questions") if isinstance(exam.get("questions"), list) else []
        questions = [_question(one, f"{spot} ← السؤال {place}", errors) for place, one in enumerate(given, 1)]
        if not given:
            errors.append(f"{spot}: ما بي أسئلة")
        exams.append({"name": name, "questions": [one for one in questions if one]})
    return exams


def _lectures(raw, where: str, errors: list[str]) -> list[str]:
    names = [clip(_text(name), NAME_ROOM) for name in raw] if isinstance(raw, list) else []
    if raw is not None and (not isinstance(raw, list) or not all(names) or len(set(names)) != len(names)):
        errors.append(f"{where}: lectures لازم قائمة أسماء، بدون فارغ ولا مكرر")
    if len(names) > LECTURES:
        errors.append(f"{where}: أكثر من {LECTURES} محاضرة")
    return names


def _places(raw, where: str, word: str, errors: list[str], inner: bool) -> list[dict]:
    places, seen = [], set()
    for number, place in enumerate(raw if isinstance(raw, list) else [], 1):
        name = clip(_text(place.get("name")) if isinstance(place, dict) else "", NAME_ROOM)
        spot = f"{where}{word} {number}"
        if not name or name in seen:
            errors.append(f"{spot}: {'الاسم مكرر' if name else 'بدون اسم'}")
            continue
        seen.add(name)
        item = {"name": name, "exams": _exams(place.get("exams"), spot, errors),
                "lectures": _lectures(place.get("lectures"), spot, errors)}
        if inner:
            item["topics"] = _places(place.get("topics"), f"{spot} ← ", "الموضوع", errors, inner=False)
        places.append(item)
    return places


def check(data) -> dict:
    """ينظف الملف ويتأكد من كل سؤال بيه. يرجع المادة جاهزة، أو يرمي BadPack بكل الأخطاء."""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise BadPack(f"هذا مو ملف أسئلة جاهز. لازم بي \"format\": \"{FORMAT}\".")
    subject, errors = clip(_text(data.get("subject")), NAME_ROOM), []
    if not subject:
        raise BadPack("الملف ما بي اسم المادة (subject).")
    pack = {"subject": subject, "exams": _exams(data.get("exams"), "المادة", errors),
            "lectures": _lectures(data.get("lectures"), "المادة", errors),
            "chapters": _places(data.get("chapters"), "", "الفصل", errors, inner=True)}
    if not errors and not summary(pack)["exams"] and not summary(pack)["lectures"]:
        errors.append("الملف ما بي ولا امتحان ولا محاضرة")
    if errors:
        more = f"\n… و{len(errors) - SHOWN} غيرها" if len(errors) > SHOWN else ""
        raise BadPack("الملف بي أخطاء، وما انضاف منه شي:\n• " + "\n• ".join(errors[:SHOWN]) + more)
    return pack


def read(raw: bytes) -> dict:
    if len(raw) > FILE_ROOM:
        raise BadPack("الملف كبير هواية.")
    try:
        return check(json.loads(raw.decode("utf-8-sig")))
    except (UnicodeDecodeError, ValueError) as error:
        raise BadPack("الملف مو json سليم.") from error


def _all(pack: dict, kind: str):
    yield from pack[kind]
    for chapter in pack["chapters"]:
        yield from chapter[kind]
        for topic in chapter["topics"]:
            yield from topic[kind]


def summary(pack: dict) -> dict:
    exams = list(_all(pack, "exams"))
    return {"chapters": len(pack["chapters"]), "topics": sum(len(chapter["topics"]) for chapter in pack["chapters"]),
            "lectures": sum(1 for _ in _all(pack, "lectures")), "exams": len(exams),
            "questions": sum(len(exam["questions"]) for exam in exams)}


def describe(pack: dict) -> str:
    """وصف قصير للملف، بدون تنسيق: للمعاينة بالبوت ولشاشة الفحص."""
    total = summary(pack)
    lines = [f"📘 المادة: {pack['subject']}",
             f"📑 الفصول: {total['chapters']}   📌 المواضيع: {total['topics']}"]
    if total["exams"]:
        lines.append(f"✍️ الامتحانات: {total['exams']}   ❓ {count(total['questions'], 'question')}")
    if total["lectures"]:
        lines.append(f"📚 المحاضرات: {total['lectures']} (أزرار فارغة، تعبيها من البوت)")
    for chapter in pack["chapters"][:15]:
        inside = {kind: sum(len(topic[kind]) for topic in chapter["topics"]) + len(chapter[kind])
                  for kind in ("exams", "lectures")}
        parts = [count(number, word) for number, word in (
            (len(chapter["topics"]), "topic"), (inside["exams"], "exam"), (inside["lectures"], "lecture")) if number]
        lines.append(f"• {chapter['name']}: {'، '.join(parts) or 'فارغ'}")
    return "\n".join(lines)


async def load(pack: dict) -> dict:
    """يضيف المادة للبوت. الموجود بنفس الاسم يتكمل عليه، والامتحان اللي اسمه موجود بمكانه ما يتكرر."""
    from bot import library, shelf  # هنا حتى الفحص من السيرفر (python -m bot.packs) ما يحتاج إعدادات البوت
    from bot.database import db

    report = {"code": "", "shelf": 0, "exams": 0, "questions": 0, "lectures": 0, "skipped": 0}

    async def spot(parent: str, name: str) -> str:
        found = next((row["code"] for row in await library.children(parent) if row["name"] == name), None)
        return found or await library.add_child(parent, name)

    async def add(code: str, item: dict) -> None:
        taken = {row["name"] for row in await library.quizzes(code)}
        for exam in item["exams"]:
            if exam["name"] in taken:
                report["skipped"] += 1
                continue
            quiz = await library.add_quiz(code, exam["name"])
            for question in exam["questions"]:
                await library.add_question(quiz, question)
            report["exams"] += 1
            report["questions"] += len(exam["questions"])

    async def shelve(names: list[str], titles: list[str]) -> None:
        """أزرار المحاضرات تروح لرفها، بنفس أسماء المادة والفصل."""
        folder = 0
        for name in names if titles else []:
            folder = await shelf.folder_named(folder, name)
            report["shelf"] = report["shelf"] or folder
        have = {row["title"] for row in await shelf.lectures(folder)} if titles else set()
        for title in titles:
            if title not in have:
                await shelf.add_lecture(folder, title)
                report["lectures"] += 1

    async with db.tx():
        if summary(pack)["exams"]:
            report["code"] = subject = await spot("", pack["subject"])
            await add(subject, pack)
            for chapter in pack["chapters"]:
                if chapter["exams"] or chapter["topics"]:
                    code = await spot(subject, chapter["name"])
                    await add(code, chapter)
                    for topic in chapter["topics"]:
                        await add(await spot(code, topic["name"]), topic)
        await shelve([pack["subject"]], pack["lectures"])
        for chapter in pack["chapters"]:
            await shelve([pack["subject"], chapter["name"]], chapter["lectures"])
            for topic in chapter["topics"]:
                await shelve([pack["subject"], chapter["name"], topic["name"]], topic["lectures"])
    return report


if __name__ == "__main__":
    try:
        print("✅ الملف سليم\n" + describe(read(Path(sys.argv[1]).read_bytes())))
    except (BadPack, OSError, IndexError) as problem_found:
        raise SystemExit(f"❌ {problem_found}") from None
