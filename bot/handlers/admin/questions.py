"""الأسئلة: يدزها بأي شكل، والبوت يفهمها ويسأل بس عن الجواب الصح إذا ما يعرفه."""

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.chat_action import ChatActionSender

from bot import ai, library
from bot.ai import AIError
from bot.database import db
from bot.handlers.admin.intake import board, needs_ai, option_rows, pack, read
from bot.reader import FALSE, TRUE, WHY_ROOM, BadFile, as_text, problem, read_options, read_text
from bot.ui import BLUE, CAPTION_LIMIT, GREEN, RED, ask, back, btn, clip, count, esc, kb, show, toast

router = Router()

PAGE = 10
EXAMPLE = "ما وحدة قياس القوة؟\nنيوتن\nجول\nواط\nأمبير"


def how() -> str:
    """طرق الإضافة. الصور والـ PDF ما نذكرها إذا الذكاء مطفي."""
    smart = ai.available()
    return ("دز السؤال، واحد أو هواية سوا:\n\n"
            "✍️ <b>اكتبه</b> وخياراته جواه، كل واحد بسطر\n"
            + ("📸 <b>صوّر</b> الورقة وأنا أكتبها عنك\n" if smart else "")
            + "📊 <b>اختبار تليگرام</b>: 📎 ← تصويت ← وضع الاختبار\n"
            f"📄 <b>ملف</b> Word{' أو PDF' if smart else ''}\n\n"
            "الجواب الصح أسألك عنه بزر.\n<i>السؤال بي رسمة؟ دزها واكتب السؤال تحتها.</i>")


class AddQuestions(StatesGroup):
    quiz = State()
    open = State()
    edit = State()
    why = State()
    photo = State()
    name = State()


# ---------------------------------------------------------------- لأي امتحان؟

async def choose_quiz(event, state: FSMContext, bot: Bot, user_id: int, code: str, items: list[dict]) -> None:
    quizzes = await library.quizzes(code)
    if not quizzes:
        await collect(event, state, bot, user_id, code, 0, items)
        return
    await state.set_state(AddQuestions.quiz)
    await state.set_data({"place": code, "items": items})
    spot = await library.place(code)
    await show(event, f"❓ <b>أسئلة جديدة</b>\n📍 {esc(spot.path)}\n\nلأي امتحان؟", kb(
        *[btn(f"✍️ {row['name']} ({row['n']})", f"aq_quiz_{row['id']}", BLUE) for row in quizzes],
        btn("➕ امتحان جديد", "aq_quiz_0", GREEN), back("admin_panel", "✖️ إلغاء")))


@router.callback_query(AddQuestions.quiz, F.data.regexp(r"^aq_quiz_\d+$"), flags={"keep": True})
async def picked_quiz(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    data = await state.get_data()
    await collect(call, state, bot, user["user_id"], data["place"], int(call.data[8:]), data["items"])


@router.callback_query(F.data.regexp(r"^aq_open_\d+$"))
async def open_from_quiz(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    quiz = await db.one("SELECT * FROM quizzes WHERE id = ?", int(call.data[8:]))
    if quiz:
        await collect(call, state, bot, user["user_id"], library.home_of(quiz), quiz["id"])


# ---------------------------------------------------------------- الاستلام

async def collect(event, state: FSMContext, bot: Bot, user_id: int, code: str, quiz_id: int,
                  items: list[dict] | None = None) -> None:
    """quiz_id = 0: الامتحان ينسوي وحده ويه أول سؤال، فما يبقى امتحان فارغ."""
    await state.set_state(AddQuestions.open)
    await state.set_data({"place": code, "quiz": quiz_id, "queue": [], "serial": 0, "added": [], "fix": False})
    if items:
        if isinstance(event, CallbackQuery) and event.message:
            await event.message.delete()
        for item in items:
            await take(bot, user_id, state, item)
        await present(bot, user_id, state)
        return
    await show(event, f"❓ <b>أسئلة جديدة</b>\n📍 {esc(await where(state))}\n\n{how()}\n\n"
                      f"<b>مثال:</b>\n<pre>{EXAMPLE}</pre>", kb([
        btn("📍 غيّر المكان", "go_q"), back("admin_panel", "✖️ إلغاء")]))


async def where(state: FSMContext) -> str:
    data = await state.get_data()
    spot = await library.place(data["place"])
    name = data["quiz"] and await db.value("SELECT name FROM quizzes WHERE id = ?", data["quiz"])
    return spot.path + (f" ← {name}" if name else "")


@router.message(AddQuestions.open)
async def got_message(message: Message, state: FSMContext, bot: Bot, user) -> None:
    item = pack(message)
    if not item:
        await message.reply("⚠️ دز نص، صورة، اختبار، أو ملف.")
        return
    await take(bot, user["user_id"], state, item)
    board.later(user["user_id"], lambda: present(bot, user["user_id"], state))


async def take(bot: Bot, user_id: int, state: FSMContext, item: dict) -> None:
    """يقرا اللي اندز: الواضح ينحفظ مباشرة، والباقي يصطف وينسأل عنه واحد واحد."""
    data = await state.get_data()
    queue = data["queue"]
    if queue and item["kind"] == "text" and (data["fix"] or len(queue[0]["options"]) < 2):
        if data["fix"]:
            again = read_text(item["text"])[0]
            queue[0] |= {"q": again["q"], "options": again["options"], "right": again["right"]}
        else:
            queue[0] |= {"options": read_options(item["text"]), "right": None}
        await state.update_data(queue=queue, fix=False)
        if queue[0]["right"] is not None and len(queue[0]["options"]) > 1 and not problem(queue[0]):
            await store_first(state)
        return
    try:
        if needs_ai(item):
            await board.put(bot, user_id, "⏳ دا أقراها… ثواني.")
        async with ChatActionSender.typing(bot=bot, chat_id=user_id):
            drafts, by_ai, note = await read(bot, item)
    except (BadFile, AIError) as error:
        await bot.send_message(user_id, f"⚠️ {error}")
        return
    if note:
        await bot.send_message(user_id, f"📄 {note}")
    notes = []
    for one in drafts:
        if trouble := problem(one):
            notes.append(f"• {esc(clip(one['q'] or '؟', 40))}: {trouble}")
        elif one["right"] is not None and not by_ai:
            await keep(state, one)
        else:
            queue.append(one | {"ai": by_ai})
    await state.update_data(queue=queue)
    if notes:
        await bot.send_message(user_id, "⚠️ <b>هاي ما انحفظت:</b>\n" + "\n".join(notes[:15]))


async def keep(state: FSMContext, item: dict) -> None:
    data = await state.get_data()
    if not data["quiz"]:
        data["quiz"] = await library.add_quiz(data["place"], await library.new_quiz_name(data["place"]))
    data["added"].append(await library.add_question(data["quiz"], item))
    await state.update_data(quiz=data["quiz"], added=data["added"])


async def store_first(state: FSMContext) -> None:
    data = await state.get_data()
    await keep(state, data["queue"][0])
    await state.update_data(queue=data["queue"][1:], serial=data["serial"] + 1, fix=False)


async def present(bot: Bot, user_id: int, state: FSMContext) -> None:
    """الشاشة تحت آخر رسالة: السؤال اللي ينتظر جواب، أو «انحفظ»."""
    if await state.get_state() != AddQuestions.open.state:
        return
    data = await state.get_data()
    if not data["queue"]:
        total = await db.value("SELECT COUNT(*) FROM questions WHERE quiz_id = ?", data["quiz"])
        if not data["added"]:
            text, tools = f"❓ <b>دز السؤال</b>\n📍 {esc(await where(state))}", None
        else:
            last = await db.one("SELECT * FROM questions WHERE id = ?", data["added"][-1])
            text = f"✅ <b>انحفظ</b>  (بالامتحان {count(total, 'question')})\n📍 {esc(await where(state))}\n"
            if last:
                text += f"\n❓ {esc(clip(last['question_text'], 150))}\n✅ {esc(last['correct_answer'])}\n"
            text += "\nدز اللي بعده، أو اضغط «خلصت»."
            tools = [btn("✏️ عدّل آخر سؤال", f"qs_{last['id']}"), btn("🗑 احذفه", "aq_undo", RED)] if last else None
        await board.put(bot, user_id, text, kb(btn("✅ خلصت", "aq_done", GREEN), tools))
        return
    text, markup = card(data)
    await board.put(bot, user_id, text, markup, data["queue"][0]["photo"])


def card(data: dict) -> tuple[str, object]:
    item, serial, left = data["queue"][0], data["serial"], len(data["queue"])
    head = f"🤖 <b>راجع قبل الحفظ</b>  (باقي {left})\n\n" if item.get("ai") else f"(باقي {left})\n\n" if left > 1 else ""
    tools = [btn("✏️ عدّله", f"aq_fix_{serial}"), btn("⏭ اتركه", f"aq_skip_{serial}")]
    rest = btn("🗑 اترك الباقي كله", f"aq_drop_{serial}", RED) if left > 1 else None
    if trouble := problem(item):
        return f"{head}❓ {esc(item['q'])}\n\n⚠️ {trouble}. اضغط «عدّله».", kb(tools, rest)
    if len(item["options"]) < 2:
        return (f"{head}❓ {esc(item['q'])}\n\n✍️ اكتب خياراته، كل واحد بسطر.\nأو إذا سؤال صح وخطأ، شنو الجواب؟",
                kb([btn("✅ صح", f"aq_tf_{serial}_0", GREEN), btn("❌ خطأ", f"aq_tf_{serial}_1", RED)], tools, rest))
    text, rows = option_rows(item, f"aq_{serial}")
    ask_for = "👇 المأشّر حسب الذكاء. إذا غلط اضغط الصح." if item["right"] is not None else "👇 <b>شنو الجواب الصح؟</b>"
    ready = left > 1 and all(one["right"] is not None and not problem(one) for one in data["queue"])
    return (f"{head}❓ {esc(item['q'])}\n" + (f"\n{text}\n" if text else "") + f"\n{ask_for}",
            kb(*rows, btn(f"✅ احفظ الكل مثل ما مأشّر ({left})", f"aq_all_{serial}", GREEN) if ready else None, tools, rest))


async def fresh(call: CallbackQuery, state: FSMContext, serial: str) -> dict | None:
    """بيانات الاستلام إذا الزر يخص السؤال المعروض هسه."""
    data = await state.get_data()
    return data if data["queue"] and data["serial"] == int(serial) else None


@router.callback_query(AddQuestions.open, F.data.regexp(r"^aq(_tf)?_\d+_\d$"), flags={"keep": True})
async def set_right(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    *kind, serial, choice = call.data.split("_")
    if not (data := await fresh(call, state, serial)):
        return
    if kind[-1] == "tf":
        data["queue"][0]["options"] = [TRUE, FALSE]
    if int(choice) < len(data["queue"][0]["options"]):
        data["queue"][0]["right"] = int(choice)
        await state.update_data(queue=data["queue"])
        await store_first(state)
        await toast(call, "✅ انحفظ")
    await present(bot, user["user_id"], state)


@router.callback_query(AddQuestions.open, F.data.regexp(r"^aq_(skip|drop|all|fix)_\d+$"), flags={"keep": True})
async def queue_tool(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    _, tool, serial = call.data.split("_")
    if not (data := await fresh(call, state, serial)):
        return
    if tool == "fix":
        await state.update_data(fix=True)
        await board.put(bot, user["user_id"], "✏️ اضغط على النص حتى تنسخه، عدّله، ودزه.\n<i>النجمة قدام الجواب الصح.</i>\n\n"
                        f"<code>{esc(as_text(data['queue'][0]))}</code>", kb(btn("⬅️ خليه مثل ما هو", "aq_show")))
        return
    if tool == "all":
        for _ in data["queue"]:
            await store_first(state)
        await toast(call, f"✅ انحفظت {count(len(data['queue']), 'question')}")
    else:
        await state.update_data(queue=[] if tool == "drop" else data["queue"][1:], serial=data["serial"] + 1, fix=False)
    await present(bot, user["user_id"], state)


@router.callback_query(AddQuestions.open, F.data == "aq_show", flags={"keep": True})
async def show_again(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    await state.update_data(fix=False)
    await present(bot, user["user_id"], state)


@router.callback_query(AddQuestions.open, F.data == "aq_undo", flags={"keep": True})
async def undo(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    data = await state.get_data()
    if data["added"]:
        await db.run("DELETE FROM exams.questions WHERE id = ?", data["added"].pop())
        await state.update_data(added=data["added"])
        await toast(call, "🗑 انحذف")
    await present(bot, user["user_id"], state)


@router.callback_query(AddQuestions.open, F.data == "aq_done", flags={"keep": True})
async def done(call: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    spot = await library.place(data["place"])
    if not data["added"]:
        await show(call, "ما انضاف شي.", kb(back("admin_panel", "🛠 لوحة الإدارة")))
        return
    name = await db.value("SELECT name FROM quizzes WHERE id = ?", data["quiz"], default="")
    total = await db.value("SELECT COUNT(*) FROM questions WHERE quiz_id = ?", data["quiz"])
    await show(call, f"🎉 <b>تمام!</b> انضافت {count(len(data['added']), 'question')}\n📍 {esc(spot.path)}\n"
                     f"✍️ {esc(name)}: {count(total, 'question')}، والطلاب يشوفونه من هسه.", kb(
        btn("👀 جربه مثل الطالب", f"st_start_{data['quiz']}", GREEN),
        [btn("✏️ غيّر اسم الامتحان", f"qz_name_{data['quiz']}"), btn("⚙️ الأسئلة", f"qz_list_{data['quiz']}_0", BLUE)],
        btn("❓ أسئلة لمكان ثاني", "go_q", BLUE), back("admin_panel", "🛠 لوحة الإدارة")))


# ---------------------------------------------------------------- الامتحان الموجود

@router.callback_query(F.data.regexp(r"^(qz|view_quiz)_\d+$"))
async def open_quiz(call: CallbackQuery) -> None:
    await quiz_screen(call, int(call.data.rsplit("_", 1)[1]))


async def quiz_screen(event, quiz_id: int) -> None:
    row = await db.one("SELECT * FROM quizzes WHERE id = ?", quiz_id)
    if not row:
        await show(event, "هالامتحان انحذف.", kb(back("manage_content")))
        return
    total = await db.value("SELECT COUNT(*) FROM questions WHERE quiz_id = ?", quiz_id)
    result = await db.one(
        """SELECT COUNT(*) AS n, AVG(score * 100.0 / total_questions) AS average FROM scores_history
           WHERE target_id = ? AND finished = 1 AND total_questions > 0""", quiz_id)
    spot = await library.place(library.home_of(row))
    lines = [f"✍️ <b>{esc(row['name'])}</b>", f"📍 {esc(spot.path)}" if spot else "", "", f"❓ {count(total, 'question')}"]
    if result["n"]:
        lines.append(f"📊 انحل {result['n']:,} مرة، والمعدل {result['average']:.0f}%")
    if not total:
        lines.append("<i>ما يطلع للطلاب لحد ما ينضاف سؤال.</i>")
    await show(event, "\n".join(lines), kb(
        btn("➕ أضف أسئلة", f"aq_open_{quiz_id}", GREEN),
        [btn("⚙️ الأسئلة", f"qz_list_{quiz_id}_0", BLUE), btn("👀 جربه", f"st_start_{quiz_id}", BLUE)] if total else None,
        [btn("✏️ الاسم", f"qz_name_{quiz_id}"), btn("🗑 احذفه", f"qz_del_{quiz_id}", RED)],
        back(f"mg_{library.home_of(row)}")))


@router.callback_query(F.data.regexp(r"^qz_name_\d+$"))
async def ask_quiz_name(call: CallbackQuery, state: FSMContext) -> None:
    quiz_id = int(call.data[8:])
    await state.set_data({"quiz": quiz_id})
    await ask(call, state, AddQuestions.name, "✏️ شنو اسم الامتحان؟", f"qz_{quiz_id}")


@router.message(AddQuestions.name, F.text)
async def rename_quiz(message: Message, state: FSMContext) -> None:
    quiz_id = (await state.get_data())["quiz"]
    await state.clear()
    await db.run("UPDATE exams.quizzes SET name = ? WHERE id = ?", clip(message.text, library.NAME_ROOM), quiz_id)
    await quiz_screen(message, quiz_id)


@router.callback_query(F.data.regexp(r"^qz_del_\d+$"))
async def delete_quiz_check(call: CallbackQuery) -> None:
    quiz_id = int(call.data[7:])
    total = await db.value("SELECT COUNT(*) FROM questions WHERE quiz_id = ?", quiz_id)
    await show(call, f"🗑 <b>تحذف الامتحان؟</b>\n\nوينحذف وياه {count(total, 'question')}. نقاط الطلاب تبقى.",
               kb([back(f"qz_{quiz_id}", "⬅️ لا"), btn("إي، احذفه", f"qz_wipe_{quiz_id}", RED)]))


@router.callback_query(F.data.regexp(r"^qz_wipe_\d+$"))
async def delete_quiz(call: CallbackQuery) -> None:
    row = await db.one("SELECT * FROM quizzes WHERE id = ?", int(call.data[8:]))
    if row:
        await library.drop_quiz(row["id"])
    await show(call, "✅ انحذف الامتحان.", kb(back(f"mg_{library.home_of(row)}" if row else "manage_content")))


@router.callback_query(F.data.regexp(r"^qz_list_\d+_\d+$"))
async def listing(call: CallbackQuery) -> None:
    quiz_id, page = (int(part) for part in call.data.split("_")[2:])
    total = await db.value("SELECT COUNT(*) FROM questions WHERE quiz_id = ?", quiz_id)
    page = min(page, max((total - 1) // PAGE, 0))
    rows = await db.all("SELECT id, question_text, photo FROM questions WHERE quiz_id = ? ORDER BY id LIMIT ? OFFSET ?",
                        quiz_id, PAGE, page * PAGE)
    if not rows:
        await quiz_screen(call, quiz_id)
        return
    await show(call, f"⚙️ <b>الأسئلة</b> ({page * PAGE + 1}-{page * PAGE + len(rows)} من {total})\n\n"
                     "اضغط على السؤال حتى تعدله.", kb(
        *[btn(f"{page * PAGE + n}. {'🖼 ' if row['photo'] else ''}{clip(row['question_text'], 45)}", f"qs_{row['id']}")
          for n, row in enumerate(rows, 1)],
        [btn("➡️ قبلها", f"qz_list_{quiz_id}_{page - 1}", BLUE) if page else None,
         btn("بعدها ⬅️", f"qz_list_{quiz_id}_{page + 1}", BLUE) if (page + 1) * PAGE < total else None],
        btn("➕ أضف أسئلة", f"aq_open_{quiz_id}", GREEN), back(f"qz_{quiz_id}")))


# ---------------------------------------------------------------- سؤال واحد: كلشي بي يتعدل

@router.callback_query(F.data.regexp(r"^qs_\d+$"))
async def open_question(call: CallbackQuery) -> None:
    await question_screen(call, int(call.data[3:]))


async def question_screen(event, question_id: int, note: str = "") -> None:
    row = await db.one("SELECT * FROM questions WHERE id = ?", question_id)
    if not row:
        await show(event, "هالسؤال انحذف.", kb(back("manage_content")))
        return
    place = await db.value("SELECT COUNT(*) FROM questions WHERE quiz_id = ? AND id < ?", row["quiz_id"], question_id)
    text, rows = option_rows(library.question_item(row), f"qs_right_{question_id}")
    lines = [f"❓ {esc(row['question_text'])}", *(["", text] if text else []),
             *(["", f"💡 {esc(row['why'])}"] if row["why"] else []), "",
             note or "<i>اضغط على خيار حتى يصير هو الصح.</i>"]
    full = "\n".join(lines)
    await show(event, full, kb(
        *rows, [btn("✏️ عدّل النص", f"qs_edit_{question_id}", BLUE), btn("💡 الشرح", f"qs_why_{question_id}", BLUE)],
        [btn("🖼 غيّر الصورة" if row["photo"] else "🖼 أضف صورة", f"qs_photo_{question_id}", BLUE),
         btn("🗑 احذفه", f"qs_del_{question_id}", RED)],
        back(f"qz_list_{row['quiz_id']}_{place // PAGE}", "🔙 كل الأسئلة")),
        photo=row["photo"] if len(full) <= CAPTION_LIMIT else None)


@router.callback_query(F.data.regexp(r"^qs_right_\d+_\d$"))
async def change_right(call: CallbackQuery) -> None:
    question_id, choice = (int(part) for part in call.data.split("_")[2:])
    row = await db.one("SELECT * FROM questions WHERE id = ?", question_id)
    if row and 0 < choice < len((item := library.question_item(row))["options"]):
        await library.change_question(question_id, item | {"right": choice})
        await toast(call, "✅ تغير الجواب الصح")
        await question_screen(call, question_id)


@router.callback_query(F.data.regexp(r"^qs_edit_\d+$"))
async def ask_edit(call: CallbackQuery, state: FSMContext) -> None:
    question_id = int(call.data[8:])
    row = await db.one("SELECT * FROM questions WHERE id = ?", question_id)
    if row:
        await state.set_data({"question": question_id})
        await ask(call, state, AddQuestions.edit, "✏️ اضغط على النص حتى تنسخه، عدّله، ودزه.\n<i>النجمة قدام الجواب الصح.</i>"
                  f"\n\n<code>{esc(as_text(library.question_item(row)))}</code>", f"qs_{question_id}")


@router.message(AddQuestions.edit, F.text)
async def got_edit(message: Message, state: FSMContext) -> None:
    question_id = (await state.get_data())["question"]
    row = await db.one("SELECT * FROM questions WHERE id = ?", question_id)
    drafts = read_text(message.text)
    trouble = "دز سؤال واحد وياه خياراته" if len(drafts) != 1 or len(drafts[0]["options"]) < 2 else problem(drafts[0])
    if trouble or not row:
        await message.answer(f"⚠️ {trouble or 'السؤال انحذف'}.")
        return
    old, new = library.question_item(row), drafts[0]
    known = new["right"] is not None
    if not known:  # بدون نجمة: يبقى نفس الجواب إذا بعده موجود
        right = new["options"].index(old["options"][0]) if old["options"][0] in new["options"] else 0
        known, new["right"] = old["options"][0] in new["options"], right
    await state.clear()
    await library.change_question(question_id, new | {"why": old["why"], "photo": old["photo"]})
    await question_screen(message, question_id, "✅ تعدل." if known
                          else "⚠️ <b>تأكد من الجواب الصح</b>، اضغط عليه إذا غير هذا.")


@router.callback_query(F.data.regexp(r"^qs_why_\d+$"))
async def ask_why(call: CallbackQuery, state: FSMContext) -> None:
    question_id = int(call.data[7:])
    now = await db.value("SELECT why FROM questions WHERE id = ?", question_id)
    await state.set_data({"question": question_id})
    await ask(call, state, AddQuestions.why, "💡 اكتب شرح الجواب. يطلع للطالب بعد ما يجاوب."
              + (f"\n\nالحالي: {esc(now)}" if now else ""), f"qs_{question_id}",
              btn("🗑 شيل الشرح", f"qs_nowhy_{question_id}", RED) if now else None)


@router.message(AddQuestions.why, F.text)
async def got_why(message: Message, state: FSMContext) -> None:
    question_id = (await state.get_data())["question"]
    await state.clear()
    await db.run("UPDATE exams.questions SET why = ? WHERE id = ?", message.text[:WHY_ROOM], question_id)
    await question_screen(message, question_id, "✅ انحفظ الشرح.")


@router.callback_query(F.data.regexp(r"^qs_photo_\d+$"))
async def ask_photo(call: CallbackQuery, state: FSMContext) -> None:
    question_id = int(call.data[9:])
    now = await db.value("SELECT photo FROM questions WHERE id = ?", question_id)
    await state.set_data({"question": question_id})
    await ask(call, state, AddQuestions.photo, "🖼 دز صورة السؤال (رسمة، مخطط، شكل).", f"qs_{question_id}",
              btn("🗑 شيل الصورة", f"qs_nophoto_{question_id}", RED) if now else None)


@router.message(AddQuestions.photo, F.photo)
async def got_photo(message: Message, state: FSMContext) -> None:
    question_id = (await state.get_data())["question"]
    await state.clear()
    await db.run("UPDATE exams.questions SET photo = ? WHERE id = ?", message.photo[-1].file_id, question_id)
    await question_screen(message, question_id, "✅ انحفظت الصورة.")


@router.callback_query(F.data.regexp(r"^qs_(nowhy|nophoto)_\d+$"))
async def remove_extra(call: CallbackQuery) -> None:
    _, what, question_id = call.data.split("_")
    await db.run(f"UPDATE exams.questions SET {'why' if what == 'nowhy' else 'photo'} = NULL WHERE id = ?", int(question_id))
    await question_screen(call, int(question_id))


@router.callback_query(F.data.regexp(r"^qs_del_\d+$"))
async def delete_question(call: CallbackQuery) -> None:
    question_id = int(call.data[7:])
    quiz_id = await db.value("SELECT quiz_id FROM questions WHERE id = ?", question_id)
    await db.run("DELETE FROM exams.questions WHERE id = ?", question_id)
    await toast(call, "🗑 انحذف السؤال")
    await quiz_screen(call, quiz_id or 0)
