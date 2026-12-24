"""قسم الامتحانات وقسم المحاضرات: كل واحد بقائمته. الطالب يختار المادة، الفصل، الموضوع."""

import asyncio

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InputMediaPhoto, Message
from aiogram.utils.chat_action import ChatActionSender

from bot import library, points, shelf
from bot.database import db
from bot.handlers.menu import protected, send_content
from bot.ui import HOME, back, btn, deliver, esc, kb, show, toast

router = Router()

OLD_BUTTONS = {"st_chaps": "s", "st_tops": "c", "st_quiz": "t"}  # أزرار برسائل قبل التحديث
LONG = 26  # اسم أطول من هذا ينقص بالزر، فتنكتب الأسماء كاملة ومرقمة بالرسالة


EXAMS = "✍️ <b>الامتحانات</b>"
LECTURES = "📚 <b>المحاضرات</b>"


def listing(items: list[tuple[str, str, str]]) -> tuple[list[str], list]:
    """كل عنصر (رمز، اسم، وجهة). زر فوق زر، وإذا اسم طويل تنكتب الأسماء كاملة ومرقمة بالرسالة."""
    if not any(len(name) > LONG for _, name, _ in items):
        return [], [btn(f"{icon} {name}", to) for icon, name, to in items]
    lines = [f"<b>{n}.</b> {icon} {esc(name)}" for n, (icon, name, _) in enumerate(items, 1)]
    return lines, [btn(f"{n}. {name}", to) for n, (_, name, to) in enumerate(items, 1)]


def written(title: str, where: str, lines: list[str], hint: str, teacher: str | None = None) -> str:
    """العنوان والمكان، والأسماء إذا طويلة، وشنو يسوي."""
    body = [*lines, "", "اضغط رقم اللي تريده 👇"] if lines else [hint]
    return "\n".join([title, *([f"📘 {esc(where)}"] if where else []),
                      *([f"👨‍🏫 <b>{esc(teacher)}</b>"] if teacher else []), "", *body])


# ---------------------------------------------------------------- الامتحانات

@router.message(Command("exams"))
async def exams_command(message: Message, state: FSMContext, user) -> None:
    await state.clear()
    await exam_subjects(message, user)


@router.callback_query(F.data == "exams_menu")
async def exams_button(call: CallbackQuery, user) -> None:
    await exam_subjects(call, user)


async def exam_subjects(event, user) -> None:
    await points.visit(user["user_id"], "exams")
    filled = await library.filled()
    rows = [row for row in await library.children("") if row["code"] in filled]
    if not rows:
        await show(event, f"{EXAMS}\n\nبعدها ما نزلت امتحانات. ارجعلنا قريب.", kb(HOME))
        return
    lines, cells = listing([("📘", row["name"], f"pl_{row['code']}") for row in rows])
    await show(event, written(EXAMS, "", lines, "أي مادة نمتحن بيها؟"), kb(*cells, HOME))


async def quiz_items(code: str, user_id: int) -> list:
    """الامتحانات اللي بيها أسئلة، وياها أحسن نتيجة للطالب."""
    best = {row["target_id"]: row["best"] for row in await db.all(
        """SELECT target_id, MAX(score * 100 / total_questions) AS best FROM scores_history
           WHERE user_id = ? AND finished = 1 AND total_questions > 0 GROUP BY target_id""", user_id)}
    return [("✅", f"{row['name']} · {best[row['id']]}%", f"st_start_{row['id']}") if row["id"] in best
            else ("✍️", row["name"], f"st_start_{row['id']}")
            for row in await library.quizzes(code) if row["n"]]


@router.callback_query(F.data.regexp(r"^(pl_[sct]\d+|st_(chaps|tops|quiz)_\d+)$"))
async def open_place(call: CallbackQuery, user) -> None:
    name, _, number = call.data.rpartition("_")
    code = OLD_BUTTONS[name] + number if name in OLD_BUTTONS else number
    spot = await library.place(code)
    if not spot:
        await exam_subjects(call, user)
        return
    filled = await library.filled()
    items = [("📑" if code[0] == "s" else "📌", row["name"], f"pl_{row['code']}")
             for row in await library.children(code) if row["code"] in filled]
    own = await quiz_items(code, user["user_id"])
    lines, cells = listing(items + own)
    hint = "اختار الامتحان 👇" if own else "اختار 👇" if items else "بعده فارغ."
    await show(call, written(EXAMS, spot.path, lines, hint),
               kb(*cells, [back(f"pl_{spot.parent}" if spot.parent else "exams_menu"), HOME]))


# ---------------------------------------------------------------- المحاضرات

@router.message(Command("lectures", "study"))
async def lectures_command(message: Message, state: FSMContext, user) -> None:
    await state.clear()
    await lecture_room(message, user, 0)


@router.callback_query(F.data.regexp(r"^(lectures_menu|lp_[sct]?\d+)$"))
async def lectures_button(call: CallbackQuery, user) -> None:
    number = call.data.removeprefix("lp_")  # lp_c5 برسائل قبل 3.0: مكانها تغيّر، يبدي من المواد
    await lecture_room(call, user, int(number) if number.isdigit() else 0)


async def lecture_room(event, user, folder_id: int) -> None:
    trail = await shelf.path(folder_id)
    if not trail:
        await points.visit(user["user_id"], "exams")
        folder_id = 0
    stocked = await shelf.stocked()
    icon = "📌" if len(trail) > 1 else "📑" if trail else "📘"
    items = [(icon, row["name"], f"lp_{row['id']}") for row in await shelf.folders(folder_id) if row["id"] in stocked]
    if not trail:
        lines, cells = listing(items)
        hint = "أي مادة ندرس؟" if items else "بعدها ما نزلت محاضرات. ارجعلنا قريب."
        await show(event, written(LECTURES, "", lines, hint), kb(*cells, HOME))
        return
    opened = {row["key"] for row in await db.all(
        "SELECT key FROM counters WHERE user_id = ? AND key LIKE 'lecture:%'", user["user_id"])}
    own = [("☑️" if f"lecture:{row['id']}" in opened and row["n"] else row["icon"], row["title"], f"lec_{row['id']}")
           for row in await shelf.lectures(folder_id)]
    lines, cells = listing(items + own)
    hint = "اضغط على المحاضرة وتوصلك 👇" if own else "اختار 👇" if items else "بعده فارغ."
    await show(event, written(LECTURES, " ← ".join(row["name"] for row in trail), lines, hint, trail[0]["teacher"]),
               kb(*cells, [back(f"lp_{trail[-2]['id']}" if len(trail) > 1 else "lectures_menu"), HOME]))


@router.callback_query(F.data.regexp(r"^lec_\d+$"))
async def open_lecture(call: CallbackQuery, bot: Bot, user) -> None:
    row = await shelf.lecture(int(call.data[4:]))
    if not row:
        await toast(call, "هالمحاضرة انحذفت", alert=True)
        return
    files = await shelf.files(row["id"])
    if not files:
        await toast(call, "🕓 هالمحاضرة بعدها ما نزلت. ارجعلها قريب.", alert=True)
        return
    await toast(call, "📚 توصلك هسه")
    user_id, names = user["user_id"], [one["name"] for one in await shelf.path(row["shelf_id"])]
    async with ChatActionSender.upload_document(bot=bot, chat_id=user_id):
        await send_files(bot, user_id, files)
    await points.bump(user_id, f"lecture:{row['id']}", "")
    code = await library.twin(names)
    exams = [btn("✍️ اختبر نفسك", f"pl_{code}")] if code and (code[0] != "s" or len(names) == 1) else []
    await bot.send_message(user_id, f"👆 <b>{esc(row['title'])}</b>", reply_markup=kb(
        exams, btn("⏱ أبدي سشن وأدرسها", "timer_menu"), [back(f"lp_{row['shelf_id']}"), HOME]))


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
