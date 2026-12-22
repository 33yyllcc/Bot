"""«وين نحطها؟»: اختيار المادة والفصل بضغطة، وآخر مكان استعملته دايماً أول الخيارات."""

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import library
from bot.handlers.admin import lectures, questions
from bot.ui import BLUE, GREEN, ask, back, btn, esc, kb, show

router = Router()

JOBS = {"lec": "📚 <b>محاضرة جديدة</b>", "q": "❓ <b>أسئلة جديدة</b>"}


class Where(StatesGroup):
    pick = State()
    name = State()


async def start(event, state: FSMContext, user_id: int, job: str, items: list[dict] | None = None) -> None:
    await state.set_state(Where.pick)
    await state.set_data({"job": job, "items": items or []})
    await level(event, state, user_id, "")


@router.callback_query(F.data.in_({"go_lec", "go_q"}))
async def begin(call: CallbackQuery, state: FSMContext, user) -> None:
    await start(call, state, user["user_id"], call.data[3:])


def pairs(cells: list) -> list:
    return [cells[i:i + 2] for i in range(0, len(cells), 2)]


def stream_rows(prefix: str) -> list:
    return [btn(f"⚡ سوّي مواد السادس {name}", f"{prefix}_{key}", GREEN) for key, (name, _) in library.STREAMS.items()]


def chapter_rows(prefix: str) -> list:
    return [btn(f"⚡ {total}", f"{prefix}_{total}", GREEN) for total in (4, 6, 8, 10)]


async def level(event, state: FSMContext, user_id: int, code: str) -> None:
    job = (await state.get_data())["job"]
    rows = await library.children(code)
    cells = [btn(f"{'📘' if not code else '📑' if code[0] == 's' else '📌'} {row['name']}", f"w_go_{row['code']}", BLUE)
             for row in rows]
    if not code:
        last = await library.last_place(user_id)
        text = f"{JOBS[job]}\n\n" + ("وين نحطها؟" if rows else "أول شي نسوي المواد. بضغطة وحدة 👇")
        await show(event, text, kb(
            btn(f"📍 نفس المكان: {last.path}", f"w_here_{last.code}", GREEN) if last else None,
            *pairs(cells), *([] if rows else stream_rows("w_stream")),
            btn("➕ مادة ثانية" if rows else "➕ أكتب اسم المادة", "w_new_0"), back("admin_panel", "✖️ إلغاء")))
        return
    spot = await library.place(code)
    if not spot:
        await level(event, state, user_id, "")
        return
    whole = "📘 للمادة كلها" if code[0] == "s" else "📑 للفصل كله"
    text = f"{JOBS[job]}\n📍 {esc(spot.path)}\n\n"
    text += "بأي فصل؟" if rows else "كم فصل بالمادة؟ أسويها كلها بضغطة 👇" if code[0] == "s" else "وين بالضبط؟"
    await show(event, text, kb(
        *pairs(cells), chapter_rows(f"w_chapters_{code}") if code[0] == "s" and not rows else None,
        btn(whole, f"w_here_{code}", BLUE), btn("➕ فصل جديد" if code[0] == "s" else "➕ موضوع جديد", f"w_new_{code}"),
        [back(f"w_go_{spot.parent}" if spot.parent else "w_root"), back("admin_panel", "✖️ إلغاء")]))


@router.callback_query(Where.pick, F.data == "w_root", flags={"keep": True})
async def to_root(call: CallbackQuery, state: FSMContext, user) -> None:
    await level(call, state, user["user_id"], "")


@router.callback_query(Where.pick, F.data.regexp(r"^w_go_[sct]\d+$"), flags={"keep": True})
async def go(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    code = call.data[5:]
    # فصل بدون مواضيع: هو المكان، بدون خطوة زايدة
    if code[0] == "t" or (code[0] == "c" and not await library.children(code)):
        await chosen(call, state, bot, user["user_id"], code)
    else:
        await level(call, state, user["user_id"], code)


@router.callback_query(Where.pick, F.data.regexp(r"^w_here_[sct]\d+$"), flags={"keep": True})
async def here(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    await chosen(call, state, bot, user["user_id"], call.data[7:])


async def chosen(event, state: FSMContext, bot: Bot, user_id: int, code: str) -> None:
    data = await state.get_data()
    if not await library.place(code):
        await level(event, state, user_id, "")
        return
    await library.remember(user_id, code)
    if data["job"] == "lec":
        await lectures.collect(event, state, bot, user_id, code, data["items"])
    else:
        await questions.choose_quiz(event, state, bot, user_id, code, data["items"])


@router.callback_query(Where.pick, F.data.regexp(r"^w_stream_(sci|lit)$"), flags={"keep": True})
async def add_stream(call: CallbackQuery, state: FSMContext, user) -> None:
    await library.add_stream(call.data.rsplit("_", 1)[1])
    await level(call, state, user["user_id"], "")


@router.callback_query(Where.pick, F.data.regexp(r"^w_chapters_s\d+_\d+$"), flags={"keep": True})
async def add_chapters(call: CallbackQuery, state: FSMContext, user) -> None:
    code, total = call.data.split("_")[2:]
    await library.add_chapters(code, int(total))
    await level(call, state, user["user_id"], code)


ASK_NAME = {"": "📘 شنو اسم المادة؟", "s": "📑 شنو اسم الفصل؟", "c": "📌 شنو اسم الموضوع؟"}


@router.callback_query(Where.pick, F.data.regexp(r"^w_new_(0|[sc]\d+)$"), flags={"keep": True})
async def ask_name(call: CallbackQuery, state: FSMContext) -> None:
    under = call.data[6:].removeprefix("0")
    await state.update_data(under=under)
    await ask(call, state, Where.name, ASK_NAME[under[:1]], "admin_panel")


@router.message(Where.name, F.text)
async def got_name(message: Message, state: FSMContext, bot: Bot, user) -> None:
    code = await library.add_child((await state.get_data())["under"], message.text)
    await state.set_state(Where.pick)
    if code[0] == "s":
        await level(message, state, user["user_id"], code)
    else:
        await chosen(message, state, bot, user["user_id"], code)
