"""المحاضرات: يختار المكان مرة وحدة، وبعدها بس يدز الملفات."""

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import library
from bot.handlers.admin.intake import board, pack, title_of
from bot.ui import BLUE, GREEN, RED, ask, back, btn, count, esc, kb, show, toast

router = Router()


class AddLecture(StatesGroup):
    open = State()
    name = State()
    rename = State()


async def collect(event, state: FSMContext, bot: Bot, user_id: int, code: str, items: list[dict] | None = None) -> None:
    await state.set_state(AddLecture.open)
    await state.set_data({"place": code, "ids": [], "photos": False})
    for item in items or []:
        await save(state, item)
    if items:
        if isinstance(event, CallbackQuery) and event.message:
            await event.message.delete()
        await report(bot, user_id, state)
        return
    spot = await library.place(code)
    await show(event, f"📚 <b>دز المحاضرات</b>\n📍 {esc(spot.path)}\n\n"
                      "أي شي: ملف PDF، فيديو، صوت، صور، أو رابط. واحد أو هواية سوا.\n"
                      "الاسم آخذه من الكلام اللي تكتبه وياها، أو من اسم الملف.",
               kb([btn("📍 غيّر المكان", "go_lec"), back("admin_panel", "✖️ إلغاء")]))


async def save(state: FSMContext, item: dict) -> None:
    """كل ملف محاضرة، إلا الصور ورا بعض: هاي صفحات محاضرة وحدة."""
    data = await state.get_data()
    spot = await library.place(data["place"])
    text = item["html"]
    plain_photo = item["kind"] == "photo" and not item["text"].strip()
    if plain_photo and data["photos"] and data["ids"]:
        await library.add_file(data["ids"][-1], "photo", item["file"], None)
        return
    title = title_of(item) or f"محاضرة {len(await library.lectures(spot.code)) + 1}"
    lecture_id = await library.add_lecture(spot.code, title)
    await library.add_file(lecture_id, item["kind"], item["file"], text)
    await state.update_data(ids=[*data["ids"], lecture_id], photos=item["kind"] == "photo")


@router.message(AddLecture.open)
async def got_file(message: Message, state: FSMContext, bot: Bot, user) -> None:
    item = pack(message)
    if not item or item["kind"] == "poll":
        await message.reply("⚠️ هذا مو محاضرة. دز ملف، فيديو، صوت، صورة، أو رابط.")
        return
    await save(state, item)
    board.later(user["user_id"], lambda: report(bot, user["user_id"], state))


async def report(bot: Bot, user_id: int, state: FSMContext) -> None:
    data = await state.get_data()
    if await state.get_state() != AddLecture.open.state:
        return
    spot, rows = await library.place(data["place"]), {row["id"]: row for row in await library.lectures(data["place"])}
    mine = [rows[one] for one in data["ids"] if one in rows]
    if not mine:
        await board.put(bot, user_id, f"📚 <b>دز المحاضرات</b>\n📍 {esc(spot.path)}", kb(btn("✅ خلصت", "lc_done", GREEN)))
        return
    lines = [f"{row['icon']} {esc(row['title'])}" + (f" ({row['n']} ملفات)" if row["n"] > 1 else "") for row in mine[-15:]]
    await board.put(bot, user_id, f"✅ <b>انحفظت</b>\n📍 {esc(spot.path)}\n\n" + "\n".join(lines)
                    + "\n\nدز غيرها، أو اضغط «خلصت».", kb(
        btn("✅ خلصت", "lc_done", GREEN), btn("🧩 خليهن محاضرة وحدة", "lc_merge", BLUE) if len(mine) > 1 else None,
        [btn("✏️ غيّر الاسم" if len(mine) == 1 else "✏️ اسم الأخيرة", f"lc_name_{mine[-1]['id']}"),
         btn("🗑 احذف الأخيرة", "lc_undo", RED)]))


@router.callback_query(AddLecture.open, F.data == "lc_merge", flags={"keep": True})
async def merge(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    ids = (await state.get_data())["ids"]
    if len(ids) > 1:
        await library.merge_lectures(ids)
        await state.update_data(ids=ids[:1], photos=False)
    await report(bot, user["user_id"], state)


@router.callback_query(AddLecture.open, F.data == "lc_undo", flags={"keep": True})
async def undo(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    ids = (await state.get_data())["ids"]
    if ids:
        await library.drop_lecture(ids[-1])
        await state.update_data(ids=ids[:-1], photos=False)
        await toast(call, "🗑 انحذفت")
    await report(bot, user["user_id"], state)


@router.callback_query(AddLecture.open, F.data.regexp(r"^lc_name_\d+$"), flags={"keep": True})
async def ask_name(call: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(naming=int(call.data[8:]))
    await state.set_state(AddLecture.name)
    await show(call, "✏️ شنو اسم المحاضرة؟", kb(btn("⬅️ خليه مثل ما هو", "lc_back")))


@router.callback_query(AddLecture.name, F.data == "lc_back", flags={"keep": True})
async def keep_name(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    await state.set_state(AddLecture.open)
    await report(bot, user["user_id"], state)


@router.message(AddLecture.name, F.text)
async def got_name(message: Message, state: FSMContext, bot: Bot, user) -> None:
    await library.db.run("UPDATE exams.lectures SET title = ? WHERE id = ?",
                         library.clip(message.text, library.NAME_ROOM), (await state.get_data())["naming"])
    await state.set_state(AddLecture.open)
    await report(bot, user["user_id"], state)


@router.callback_query(AddLecture.open, F.data == "lc_done", flags={"keep": True})
async def done(call: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    spot = await library.place(data["place"])
    note = f"✅ <b>تمام!</b> انضافت {count(len(data['ids']), 'lecture')}" if data["ids"] else "ما انضاف شي"
    await show(call, f"{note}\n📍 {esc(spot.path)}", kb(
        btn("❓ أضف أسئلة لنفس المكان", f"mg_q_{spot.code}", GREEN),
        [btn("📚 محاضرات لمكان ثاني", "go_lec", BLUE), btn("👀 شوف المكان", f"mg_{spot.code}", BLUE)],
        back("admin_panel", "🛠 لوحة الإدارة")))


# ---------------------------------------------------------------- إدارة محاضرة موجودة

@router.callback_query(F.data.regexp(r"^lm_\d+$"))
async def manage(call: CallbackQuery) -> None:
    await screen(call, int(call.data[3:]))


async def screen(event, lecture_id: int) -> None:
    row = await library.lecture(lecture_id)
    if not row:
        await show(event, "هالمحاضرة انحذفت.", kb(back("manage_content")))
        return
    files = await library.lecture_files(lecture_id)
    kinds = " ".join(library.ICONS.get(file["msg_type"], "📎") for file in files[:20])
    await show(event, f"📚 <b>{esc(row['title'])}</b>\n\n{kinds}", kb(
        btn("👀 شوفها مثل الطالب", f"lec_{lecture_id}", BLUE),
        [btn("✏️ الاسم", f"lm_name_{lecture_id}"), btn("🗑 احذفها", f"lm_del_{lecture_id}", RED)],
        back(f"mg_{library.home_of(row)}")))


@router.callback_query(F.data.regexp(r"^lm_name_\d+$"))
async def ask_rename(call: CallbackQuery, state: FSMContext) -> None:
    lecture_id = int(call.data[8:])
    await state.set_data({"lecture": lecture_id})
    await ask(call, state, AddLecture.rename, "✏️ شنو الاسم الجديد؟", f"lm_{lecture_id}")


@router.message(AddLecture.rename, F.text)
async def rename(message: Message, state: FSMContext) -> None:
    lecture_id = (await state.get_data())["lecture"]
    await state.clear()
    await library.db.run("UPDATE exams.lectures SET title = ? WHERE id = ?",
                         library.clip(message.text, library.NAME_ROOM), lecture_id)
    await screen(message, lecture_id)


@router.callback_query(F.data.regexp(r"^lm_del_\d+$"))
async def delete_check(call: CallbackQuery) -> None:
    lecture_id = int(call.data[7:])
    row = await library.lecture(lecture_id)
    if not row:
        await screen(call, lecture_id)
        return
    await show(call, f"🗑 <b>تحذف «{esc(row['title'])}»؟</b>",
               kb([back(f"lm_{lecture_id}", "⬅️ لا"), btn("إي، احذفها", f"lm_wipe_{lecture_id}", RED)]))


@router.callback_query(F.data.regexp(r"^lm_wipe_\d+$"))
async def delete(call: CallbackQuery) -> None:
    row = await library.lecture(int(call.data[8:]))
    if row:
        await library.drop_lecture(row["id"])
    await toast(call, "🗑 انحذفت")
    await show(call, "✅ انحذفت المحاضرة.", kb(back(f"mg_{library.home_of(row)}" if row else "manage_content")))
