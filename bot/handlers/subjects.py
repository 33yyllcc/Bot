"""المواد: الطالب يختار مادته وفصله، ويلگه محاضراته وامتحاناته سوا."""

import asyncio

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InputMediaPhoto, Message
from aiogram.utils.chat_action import ChatActionSender

from bot import library, points
from bot.database import db
from bot.handlers.menu import send_content
from bot.ui import BLUE, GREEN, HOME, back, btn, deliver, esc, kb, show, toast

router = Router()

OLD_BUTTONS = {"st_chaps": "s", "st_tops": "c", "st_quiz": "t"}  # أزرار برسائل قبل التحديث


async def subjects(event, user) -> None:
    await points.visit(user["user_id"], "exams")
    filled = await library.filled()
    rows = [row for row in await library.children("") if row["code"] in filled]
    if not rows:
        await show(event, "📚 <b>المواد</b>\n\nبعدها ما نزلت محاضرات ولا امتحانات. ارجعلنا قريب.", kb(HOME))
        return
    cells = [btn(f"📘 {row['name']}", f"pl_{row['code']}", BLUE) for row in rows]
    await show(event, "📚 <b>المواد</b>\n\nمحاضرات وامتحانات كل مادة. شنو ندرس اليوم؟",
               kb(*[cells[i:i + 2] for i in range(0, len(cells), 2)], HOME))


@router.message(Command("exams", "study"))
async def subjects_command(message: Message, state: FSMContext, user) -> None:
    await state.clear()
    await subjects(message, user)


@router.callback_query(F.data == "exams_menu")
async def subjects_button(call: CallbackQuery, user) -> None:
    await subjects(call, user)


async def quiz_buttons(code: str, user_id: int) -> list:
    """الامتحانات اللي بيها أسئلة، وياها أحسن نتيجة للطالب."""
    best = {row["target_id"]: row["best"] for row in await db.all(
        """SELECT target_id, MAX(score * 100 / total_questions) AS best FROM scores_history
           WHERE user_id = ? AND finished = 1 AND total_questions > 0 GROUP BY target_id""", user_id)}
    return [btn(f"✅ {row['name']} · {best[row['id']]}%" if row["id"] in best else f"✍️ {row['name']}",
                f"st_start_{row['id']}", GREEN) for row in await library.quizzes(code) if row["n"]]


@router.callback_query(F.data.regexp(r"^(pl_[sct]\d+|st_(chaps|tops|quiz)_\d+)$"))
async def open_place(call: CallbackQuery, user) -> None:
    name, _, number = call.data.rpartition("_")
    code = OLD_BUTTONS[name] + number if name in OLD_BUTTONS else number
    spot = await library.place(code)
    if not spot:
        await subjects(call, user)
        return
    filled = await library.filled()
    inside = [btn(f"{'📑' if code[0] == 's' else '📌'} {row['name']}", f"pl_{row['code']}", BLUE)
              for row in await library.children(code) if row["code"] in filled]
    opened = {row["key"] for row in await db.all(
        "SELECT key FROM counters WHERE user_id = ? AND key LIKE 'lecture:%'", user["user_id"])}
    lectures = [btn(f"{'☑️' if 'lecture:' + str(row['id']) in opened else row['icon']} {row['title']}",
                    f"lec_{row['id']}") for row in await library.lectures(code)]
    exams = await quiz_buttons(code, user["user_id"])
    guide = [line for line, there in (("📚 المحاضرات: اضغط وتوصلك.", lectures),
                                      ("✍️ الامتحانات: بعد ما تدرس.", exams)) if there]
    await show(call, f"📘 <b>{esc(spot.path)}</b>\n\n" + ("\n".join(guide) or ("اختار 👇" if inside else "بعده فارغ.")),
               kb(*inside, *lectures, *exams, [back(f"pl_{spot.parent}" if spot.parent else "exams_menu"), HOME]))


@router.callback_query(F.data.regexp(r"^lec_\d+$"))
async def open_lecture(call: CallbackQuery, bot: Bot, user) -> None:
    row = await library.lecture(int(call.data[4:]))
    if not row:
        await toast(call, "هالمحاضرة انحذفت", alert=True)
        return
    await toast(call, "📚 توصلك هسه")
    code, user_id = library.home_of(row), user["user_id"]
    async with ChatActionSender.upload_document(bot=bot, chat_id=user_id):
        await send_files(bot, user_id, await library.lecture_files(row["id"]))
    await points.bump(user_id, f"lecture:{row['id']}", "")
    exams = [btn("✍️ اختبر نفسك", f"pl_{code}", GREEN)] if any(quiz["n"] for quiz in await library.quizzes(code)) else []
    await bot.send_message(user_id, f"👆 <b>{esc(row['title'])}</b>", reply_markup=kb(
        exams, btn("⏱ أبدي سشن وأدرسها", "timer_menu"), [back(f"pl_{code}"), HOME]))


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
                    InputMediaPhoto(media=file["file_id"], caption=file["text_data"]) for file in part]))
        album.clear()

    for file in files:
        if file["msg_type"] == "photo":
            album.append(file)
            continue
        await flush()
        await deliver(lambda file=file: send_content(bot, user_id, file))
        await asyncio.sleep(0.05)
    await flush()
