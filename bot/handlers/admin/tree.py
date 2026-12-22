"""لوحة الإدارة، وترتيب المواد: كل مكان بشاشة وحدة، تضيف بي وتعدل وتحذف."""

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import library, people
from bot.database import db
from bot.handlers.admin import lectures, questions
from bot.handlers.admin.where import ASK_NAME, chapter_rows, pairs, stream_rows
from bot.ui import BLUE, GREEN, RED, ask, back, btn, count, esc, kb, show, toast

router = Router()


class Tree(StatesGroup):
    name = State()
    rename = State()


async def panel(event, role: str) -> None:
    await show(event, "🛠 <b>لوحة الإدارة</b>\n\nشنو تريد تضيف؟\n\n"
                      "<i>أسرع طريقة: دز الملف أو السؤال هنا مباشرة، وأنا أسألك وين أحطه.\n"
                      "📦 عندك ملف أسئلة جاهز (json)؟ دزه هنا وينضاف كله بضغطة.</i>", kb(
        [btn("📚 أضف محاضرات", "go_lec", GREEN), btn("❓ أضف أسئلة", "go_q", GREEN)],
        btn("🗂 المواد: شوف وعدّل", "manage_content", BLUE),
        [btn("⭐ تحدي اليوم", "add_daily_q", BLUE), btn("🧠 التحفيز والأجواء", "manage_psychology", BLUE)],
        btn("🔘 أزرار القائمة", "bm_0"),
        back("home" if role == people.ADMIN else "owner_panel")))


@router.callback_query(F.data == "admin_panel")
async def panel_button(call: CallbackQuery, role) -> None:
    await panel(call, role)


@router.message(Command("add"))
async def panel_command(message: Message, state: FSMContext, role) -> None:
    await state.clear()
    await panel(message, role)


@router.callback_query(F.data == "manage_content")
async def root(call: CallbackQuery) -> None:
    rows = await library.children("")
    await show(call, "🗂 <b>المواد</b>" + ("" if rows else "\n\nبعدها فارغة. سوّيها بضغطة وحدة 👇"), kb(
        *pairs([btn(f"📘 {row['name']}", f"mg_{row['code']}", BLUE) for row in rows]),
        *([] if rows else stream_rows("mg_stream")), btn("➕ مادة", "mg_new_0", GREEN), back("admin_panel")))


@router.callback_query(F.data.regexp(r"^mg_[sct]\d+$"))
async def open_place(call: CallbackQuery) -> None:
    await screen(call, call.data[3:])


async def screen(event, code: str) -> None:
    spot = await library.place(code)
    if not spot:
        await show(event, "هالمكان انحذف.", kb(back("manage_content")))
        return
    rows, books, exams = await library.children(code), await library.lectures(code), await library.quizzes(code)
    child = {"s": "فصل", "c": "موضوع"}.get(code[0])
    inside = [f"📚 {count(len(books), 'lecture')}"] * bool(books) + [f"✍️ {count(len(exams), 'exam')}"] * bool(exams)
    empty = "اختار، أو أضف هنا 👇" if rows else "بعده فارغ. أضف 👇"
    await show(event, f"🗂 <b>{esc(spot.path)}</b>\n\n{'   '.join(inside) or empty}", kb(
        *pairs([btn(f"{'📑' if code[0] == 's' else '📌'} {row['name']}", f"mg_{row['code']}", BLUE) for row in rows]),
        chapter_rows(f"mg_chapters_{code}") if code[0] == "s" and not rows else None,
        *[btn(f"{row['icon']} {row['title']}", f"lm_{row['id']}") for row in books],
        *[btn(f"✍️ {row['name']} ({row['n']})", f"qz_{row['id']}") for row in exams],
        [btn("➕ محاضرات", f"mg_lec_{code}", GREEN), btn("➕ أسئلة", f"mg_q_{code}", GREEN)],
        [btn(f"➕ {child}", f"mg_new_{code}") if child else None, btn("✏️ الاسم", f"mg_name_{code}"),
         btn("🗑 احذف", f"mg_del_{code}", RED)],
        back(f"mg_{spot.parent}" if spot.parent else "manage_content")))


@router.callback_query(F.data.regexp(r"^mg_(lec|q)_[sct]\d+$"))
async def add_here(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    _, job, code = call.data.split("_")
    if not await library.place(code):
        await screen(call, code)
        return
    await library.remember(user["user_id"], code)
    if job == "lec":
        await lectures.collect(call, state, bot, user["user_id"], code)
    else:
        await questions.choose_quiz(call, state, bot, user["user_id"], code, [])


@router.callback_query(F.data.regexp(r"^mg_stream_(sci|lit)$"))
async def add_stream(call: CallbackQuery) -> None:
    await library.add_stream(call.data.rsplit("_", 1)[1])
    await root(call)


@router.callback_query(F.data.regexp(r"^mg_chapters_s\d+_\d+$"))
async def add_chapters(call: CallbackQuery) -> None:
    code, total = call.data.split("_")[2:]
    if await library.place(code):
        await library.add_chapters(code, int(total))
    await screen(call, code)


@router.callback_query(F.data.regexp(r"^mg_new_(0|[sc]\d+)$"))
async def ask_new(call: CallbackQuery, state: FSMContext) -> None:
    under = call.data[7:].removeprefix("0")
    await state.set_data({"under": under})
    await ask(call, state, Tree.name, ASK_NAME[under[:1]] + "\n<i>تگدر تكتب أكثر من واحد، كل اسم بسطر.</i>",
              f"mg_{under}" if under else "manage_content")


@router.message(Tree.name, F.text)
async def got_new(message: Message, state: FSMContext) -> None:
    under = (await state.get_data())["under"]
    await state.clear()
    names = [line for line in message.text.split("\n") if line.strip()][:20]
    async with db.tx():
        codes = [await library.add_child(under, name) for name in names]
    await screen(message, codes[0] if len(codes) == 1 or not under else under)


@router.callback_query(F.data.regexp(r"^mg_name_[sct]\d+$"))
async def ask_rename(call: CallbackQuery, state: FSMContext) -> None:
    code = call.data[8:]
    await state.set_data({"code": code})
    await ask(call, state, Tree.rename, "✏️ شنو الاسم الجديد؟", f"mg_{code}")


@router.message(Tree.rename, F.text)
async def got_rename(message: Message, state: FSMContext) -> None:
    code = (await state.get_data())["code"]
    await state.clear()
    await library.rename(code, message.text)
    await screen(message, code)


@router.callback_query(F.data.regexp(r"^mg_del_[sct]\d+$"))
async def delete_check(call: CallbackQuery) -> None:
    code = call.data[7:]
    spot = await library.place(code)
    if not spot:
        await screen(call, code)
        return
    exams, books = await library.inside("quizzes", code), await library.inside("lectures", code)
    asked = sum([await db.value("SELECT COUNT(*) FROM questions WHERE quiz_id = ?", each) for each in exams])
    await show(call, f"🗑 <b>تحذف «{esc(spot.name)}»؟</b>\n\nوينحذف وياه: {count(len(books), 'lecture')}، "
                     f"{count(len(exams), 'exam')}، {count(asked, 'question')}.\nنقاط الطلاب تبقى.",
               kb([back(f"mg_{code}", "⬅️ لا"), btn("إي، احذف الكل", f"mg_wipe_{code}", RED)]))


@router.callback_query(F.data.regexp(r"^mg_wipe_[sct]\d+$"))
async def delete(call: CallbackQuery) -> None:
    code = call.data[8:]
    spot = await library.place(code)
    if spot:
        await library.drop_place(code)
        await toast(call, "🗑 انحذف")
    if spot and spot.parent:
        await screen(call, spot.parent)
    else:
        await root(call)
