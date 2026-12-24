"""قسم الامتحانات وقسم المحاضرات: كل واحد بقائمته. الطالب يختار المادة، الفصل، الموضوع."""

import asyncio
from dataclasses import dataclass

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InputMediaPhoto, Message
from aiogram.utils.chat_action import ChatActionSender

from bot import library, points
from bot.database import db
from bot.handlers.menu import protected, send_content
from bot.ui import HOME, back, btn, deliver, esc, kb, show, toast

router = Router()

OLD_BUTTONS = {"st_chaps": "s", "st_tops": "c", "st_quiz": "t"}  # أزرار برسائل قبل التحديث
LONG = 26  # اسم أطول من هذا ينقص بالزر، فتنكتب الأسماء كاملة ومرقمة بالرسالة


@dataclass(frozen=True)
class Section:
    kind: str  # الجدول اللي يملي القسم
    menu: str  # زر فتح القسم
    place: str  # بادئة زر المكان
    title: str
    ask: str
    empty: str


EXAMS = Section("quizzes", "exams_menu", "pl_", "✍️ <b>الامتحانات</b>", "أي مادة نمتحن بيها؟",
                "بعدها ما نزلت امتحانات. ارجعلنا قريب.")
LECTURES = Section("lectures", "lectures_menu", "lp_", "📚 <b>المحاضرات</b>", "أي مادة ندرس؟",
                   "بعدها ما نزلت محاضرات. ارجعلنا قريب.")


def listing(items: list[tuple[str, str, str]]) -> tuple[list[str], list]:
    """كل عنصر (رمز، اسم، وجهة). زر فوق زر، وإذا اسم طويل تنكتب الأسماء كاملة ومرقمة بالرسالة."""
    if not any(len(name) > LONG for _, name, _ in items):
        return [], [btn(f"{icon} {name}", to) for icon, name, to in items]
    lines = [f"<b>{n}.</b> {icon} {esc(name)}" for n, (icon, name, _) in enumerate(items, 1)]
    return lines, [btn(f"{n}. {name}", to) for n, (_, name, to) in enumerate(items, 1)]


async def subjects(event, user, section: Section = EXAMS) -> None:
    await points.visit(user["user_id"], "exams")
    filled = await library.filled(section.kind)
    rows = [row for row in await library.children("") if row["code"] in filled]
    if not rows:
        await show(event, f"{section.title}\n\n{section.empty}", kb(HOME))
        return
    lines, cells = listing([("📘", row["name"], section.place + row["code"]) for row in rows])
    await show(event, "\n".join([section.title, "", *lines, *([""] if lines else []), section.ask]), kb(*cells, HOME))


@router.message(Command("exams"))
async def exams_command(message: Message, state: FSMContext, user) -> None:
    await state.clear()
    await subjects(message, user, EXAMS)


@router.message(Command("lectures", "study"))
async def lectures_command(message: Message, state: FSMContext, user) -> None:
    await state.clear()
    await subjects(message, user, LECTURES)


@router.callback_query(F.data == "exams_menu")
async def exams_button(call: CallbackQuery, user) -> None:
    await subjects(call, user, EXAMS)


@router.callback_query(F.data == "lectures_menu")
async def lectures_button(call: CallbackQuery, user) -> None:
    await subjects(call, user, LECTURES)


async def quiz_items(code: str, user_id: int) -> list:
    """الامتحانات اللي بيها أسئلة، وياها أحسن نتيجة للطالب."""
    best = {row["target_id"]: row["best"] for row in await db.all(
        """SELECT target_id, MAX(score * 100 / total_questions) AS best FROM scores_history
           WHERE user_id = ? AND finished = 1 AND total_questions > 0 GROUP BY target_id""", user_id)}
    return [("✅", f"{row['name']} · {best[row['id']]}%", f"st_start_{row['id']}") if row["id"] in best
            else ("✍️", row["name"], f"st_start_{row['id']}")
            for row in await library.quizzes(code) if row["n"]]


async def lecture_items(code: str, user_id: int) -> list:
    opened = {row["key"] for row in await db.all(
        "SELECT key FROM counters WHERE user_id = ? AND key LIKE 'lecture:%'", user_id)}
    return [("☑️" if f"lecture:{row['id']}" in opened else row["icon"], row["title"], f"lec_{row['id']}")
            for row in await library.lectures(code)]


@router.callback_query(F.data.regexp(r"^((pl|lp)_[sct]\d+|st_(chaps|tops|quiz)_\d+)$"))
async def open_place(call: CallbackQuery, user) -> None:
    name, _, number = call.data.rpartition("_")
    section = LECTURES if name == "lp" else EXAMS
    code = OLD_BUTTONS[name] + number if name in OLD_BUTTONS else number
    spot = await library.place(code)
    if not spot:
        await subjects(call, user, section)
        return
    filled = await library.filled(section.kind)
    items = [("📑" if code[0] == "s" else "📌", row["name"], section.place + row["code"])
             for row in await library.children(code) if row["code"] in filled]
    own = await (quiz_items if section is EXAMS else lecture_items)(code, user["user_id"])
    lines, cells = listing(items + own)
    if not lines:
        lines = [("اختار الامتحان 👇" if section is EXAMS else "اضغط على المحاضرة وتوصلك 👇") if own
                 else "اختار 👇" if items else "بعده فارغ."]
    elif own or items:
        lines += ["", "اضغط رقم اللي تريده 👇"]
    await show(call, "\n".join([section.title, f"📘 {esc(spot.path)}", "", *lines]),
               kb(*cells, [back(section.place + spot.parent if spot.parent else section.menu), HOME]))


@router.callback_query(F.data.regexp(r"^lec_\d+$"))
async def open_lecture(call: CallbackQuery, bot: Bot, user) -> None:
    row = await library.lecture(int(call.data[4:]))
    if not row:
        await toast(call, "هالمحاضرة انحذفت", alert=True)
        return
    files = await library.lecture_files(row["id"])
    if not files:
        await toast(call, "🕓 هالمحاضرة بعدها ما نزلت. ارجعلها قريب.", alert=True)
        return
    await toast(call, "📚 توصلك هسه")
    code, user_id = library.home_of(row), user["user_id"]
    async with ChatActionSender.upload_document(bot=bot, chat_id=user_id):
        await send_files(bot, user_id, files)
    await points.bump(user_id, f"lecture:{row['id']}", "")
    exams = [btn("✍️ اختبر نفسك", f"pl_{code}")] if any(quiz["n"] for quiz in await library.quizzes(code)) else []
    await bot.send_message(user_id, f"👆 <b>{esc(row['title'])}</b>", reply_markup=kb(
        exams, btn("⏱ أبدي سشن وأدرسها", "timer_menu"), [back(f"lp_{code}"), HOME]))


async def send_files(bot: Bot, user_id: int, files: list) -> None:
    """الصور المتتالية تنرسل ألبوم، والباقي واحد ورا الثاني."""
    album: list = []

    async def flush() -> None:
        for start in range(0, len(album), 10):
            part = album[start:start + 10]
            if len(part) == 1:
                await deliver(lambda one=part[0]: send_content(bot, user_id, one))
            else:
                await deliver(lambda part=part: bot.send_media_group(user_id, [
                    InputMediaPhoto(media=file["file_id"], caption=file["text_data"]) for file in part],
                    protect_content=protected()))
        album.clear()

    for file in files:
        if file["msg_type"] == "photo":
            album.append(file)
            continue
        await flush()
        await deliver(lambda file=file: send_content(bot, user_id, file))
        await asyncio.sleep(0.05)
    await flush()
