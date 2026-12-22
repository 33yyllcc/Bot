"""الامتحانات: مواد ← فصول ← مواضيع ← امتحانات ← أسئلة. وإضافة أسئلة بالجملة."""

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import people
from bot.database import db
from bot.ui import BLUE, GREEN, RED, ask, back, btn, clip, count, esc, kb, show, toast

router = Router()

OWNER_COLUMN = {"s": "subject_id", "c": "chapter_id", "t": "topic_id"}
TABLES = {"sub": "subjects", "chap": "chapters", "top": "topics", "quiz": "quizzes"}
PAGE = 10
LIMITS = {"question": 1500, "option": 200}

BULK_HELP = (
    "📋 <b>أسئلة بالجملة</b>\n\nدزها برسالة، أو ملف <code>.txt</code>. بين سؤال وسؤال سطر فارغ، والصح قدامه نجمة:\n\n"
    "<pre>ما وحدة قياس القوة؟\n* نيوتن\n- جول\n- واط\n- أمبير\n\nعاصمة العراق بغداد\n* صح\n- خطأ</pre>\n"
    "لكل سؤال من خيارين إلى أربعة."
)


class Tree(StatesGroup):
    name = State()
    question = State()
    right = State()
    wrong = State()
    bulk = State()


def tail(call: CallbackQuery) -> int:
    return int(call.data.rsplit("_", 1)[1])


@router.callback_query(F.data == "admin_panel")
async def panel(call: CallbackQuery, role) -> None:
    await show(call, "🗂 <b>إدارة المحتوى</b>\n\nأزرار القائمة نفسها تضيفها من القائمة الرئيسية: «➕ أضف زر هنا».", kb(
        btn("📝 المواد والامتحانات", "manage_content", BLUE), btn("⭐ تحدي اليوم", "add_daily_q", BLUE),
        btn("🧠 التحفيز والرزايل والأجواء", "manage_psychology", BLUE),
        back("home" if role == people.ADMIN else "owner_panel")))


# ---------------------------------------------------------------- الشجرة

@router.callback_query(F.data == "manage_content")
async def subjects(call: CallbackQuery) -> None:
    rows = await db.all("SELECT id, name FROM subjects ORDER BY id")
    await show(call, "📝 <b>المواد</b>", kb(*[btn(f"📘 {row['name']}", f"tr_chaps_{row['id']}", BLUE) for row in rows],
                                            btn("➕ مادة", "tr_add_sub_0", GREEN), back("admin_panel")))


async def quiz_buttons(kind: str, owner_id: int) -> list:
    rows = await db.all(
        f"""SELECT q.id, q.name, (SELECT COUNT(*) FROM questions WHERE quiz_id = q.id) AS n FROM quizzes q
            WHERE q.{OWNER_COLUMN[kind]} = ? ORDER BY q.id""", owner_id)
    return [btn(f"✍️ {row['name']} ({row['n']})", f"view_quiz_{row['id']}", BLUE) for row in rows]


@router.callback_query(F.data.regexp(r"^tr_chaps_\d+$"))
async def chapters(call: CallbackQuery) -> None:
    subject = await db.one("SELECT * FROM subjects WHERE id = ?", tail(call))
    if not subject:
        await subjects(call)
        return
    rows = await db.all("SELECT id, name FROM chapters WHERE subject_id = ? ORDER BY id", subject["id"])
    await show(call, f"📘 <b>{esc(subject['name'])}</b>\n\nالفصول، والامتحانات الشاملة للمادة كلها.", kb(
        *[btn(f"📑 {row['name']}", f"tr_tops_{row['id']}", BLUE) for row in rows], *await quiz_buttons("s", subject["id"]),
        [btn("➕ فصل", f"tr_add_chap_{subject['id']}", GREEN),
         btn("➕ امتحان شامل", f"tr_add_quiz_s_{subject['id']}", GREEN)],
        [btn("✏️ الاسم", f"tr_ren_sub_{subject['id']}"), btn("🗑 احذف", f"del_item_sub_{subject['id']}", RED)],
        back("manage_content")))


@router.callback_query(F.data.regexp(r"^tr_tops_\d+$"))
async def topics(call: CallbackQuery) -> None:
    chapter = await db.one("SELECT * FROM chapters WHERE id = ?", tail(call))
    if not chapter:
        await subjects(call)
        return
    rows = await db.all("SELECT id, name FROM topics WHERE chapter_id = ? ORDER BY id", chapter["id"])
    await show(call, f"📑 <b>{esc(chapter['name'])}</b>\n\nالمواضيع، والامتحانات الشاملة للفصل.", kb(
        *[btn(f"📌 {row['name']}", f"tr_quiz_t_{row['id']}", BLUE) for row in rows], *await quiz_buttons("c", chapter["id"]),
        [btn("➕ موضوع", f"tr_add_top_{chapter['id']}", GREEN),
         btn("➕ امتحان شامل", f"tr_add_quiz_c_{chapter['id']}", GREEN)],
        [btn("✏️ الاسم", f"tr_ren_chap_{chapter['id']}"), btn("🗑 احذف", f"del_item_chap_{chapter['id']}", RED)],
        back(f"tr_chaps_{chapter['subject_id']}")))


@router.callback_query(F.data.regexp(r"^tr_quiz_t_\d+$"))
async def topic(call: CallbackQuery) -> None:
    row = await db.one("SELECT * FROM topics WHERE id = ?", tail(call))
    if not row:
        await subjects(call)
        return
    await show(call, f"📌 <b>{esc(row['name'])}</b>", kb(
        *await quiz_buttons("t", row["id"]), btn("➕ امتحان", f"tr_add_quiz_t_{row['id']}", GREEN),
        [btn("✏️ الاسم", f"tr_ren_top_{row['id']}"), btn("🗑 احذف", f"del_item_top_{row['id']}", RED)],
        back(f"tr_tops_{row['chapter_id']}")))


def quiz_home(quiz) -> str:
    if quiz["topic_id"]:
        return f"tr_quiz_t_{quiz['topic_id']}"
    return f"tr_tops_{quiz['chapter_id']}" if quiz["chapter_id"] else f"tr_chaps_{quiz['subject_id']}"


# ---------------------------------------------------------------- إضافة وتسمية

NEW = {  # الزر: (السؤال، جملة الحفظ، وين نرجع)
    "sub": ("📘 شنو اسم المادة؟", "INSERT INTO exams.subjects (name) VALUES (?)", "manage_content"),
    "chap": ("📑 شنو اسم الفصل؟", "INSERT INTO exams.chapters (name, subject_id) VALUES (?, ?)", "tr_chaps_{0}"),
    "top": ("📌 شنو اسم الموضوع؟", "INSERT INTO exams.topics (name, chapter_id) VALUES (?, ?)", "tr_tops_{0}"),
    "quiz_s": ("✍️ شنو اسم الامتحان الشامل للمادة؟",
               "INSERT INTO exams.quizzes (name, subject_id) VALUES (?, ?)", "tr_chaps_{0}"),
    "quiz_c": ("✍️ شنو اسم الامتحان الشامل للفصل؟",
               "INSERT INTO exams.quizzes (name, chapter_id) VALUES (?, ?)", "tr_tops_{0}"),
    "quiz_t": ("✍️ شنو اسم الامتحان؟", "INSERT INTO exams.quizzes (name, topic_id) VALUES (?, ?)", "tr_quiz_t_{0}"),
}


@router.callback_query(F.data.regexp(r"^tr_add_(sub|chap|top|quiz_[sct])_\d+$"))
async def ask_new(call: CallbackQuery, state: FSMContext) -> None:
    kind, _, owner_id = call.data.removeprefix("tr_add_").rpartition("_")
    question, _, home = NEW[kind]
    await state.set_data({"kind": kind, "owner": int(owner_id)})
    await ask(call, state, Tree.name, question, home.format(owner_id))


@router.callback_query(F.data.regexp(r"^tr_ren_(sub|chap|top|quiz)_\d+$"))
async def ask_rename(call: CallbackQuery, state: FSMContext) -> None:
    kind, _, item_id = call.data.removeprefix("tr_ren_").rpartition("_")
    homes = {"sub": "tr_chaps_", "chap": "tr_tops_", "top": "tr_quiz_t_", "quiz": "view_quiz_"}
    await state.set_data({"rename": kind, "owner": int(item_id), "home": homes[kind] + item_id})
    await ask(call, state, Tree.name, "✏️ شنو الاسم الجديد؟", homes[kind] + item_id)


@router.message(Tree.name, F.text)
async def save_name(message: Message, state: FSMContext) -> None:
    data, name = await state.get_data(), clip(message.text, 60)
    await state.clear()
    if kind := data.get("rename"):
        await db.run(f"UPDATE exams.{TABLES[kind]} SET name = ? WHERE id = ?", name, data["owner"])
        await message.answer("✅ تغير الاسم.", reply_markup=kb(back(data["home"])))
        return
    _, sql, home = NEW[data["kind"]]
    saved = await db.run(sql, name, *([] if data["kind"] == "sub" else [data["owner"]]))
    if data["kind"].startswith("quiz"):
        await quiz_screen(message, saved.id, "✅ انسوى الامتحان. ضيف أسئلته 👇")
        return
    opens = {"sub": "tr_chaps_", "chap": "tr_tops_", "top": "tr_quiz_t_"}[data["kind"]]
    await message.answer(f"✅ انضاف «{esc(name)}».", reply_markup=kb(
        btn("📂 افتحه", f"{opens}{saved.id}", BLUE), btn("➕ ضيف بعد", f"tr_add_{data['kind']}_{data['owner']}", GREEN),
        back(home.format(data["owner"]))))


# ---------------------------------------------------------------- الامتحان وأسئلته

@router.callback_query(F.data.regexp(r"^view_quiz_\d+$"))
async def quiz(call: CallbackQuery) -> None:
    await quiz_screen(call, tail(call))


async def quiz_screen(event, quiz_id: int, note: str = "") -> None:
    row = await db.one("SELECT * FROM quizzes WHERE id = ?", quiz_id)
    if not row:
        await show(event, "هالامتحان انحذف.", kb(back("manage_content")))
        return
    total = await db.value("SELECT COUNT(*) FROM questions WHERE quiz_id = ?", quiz_id)
    result = await db.one(
        """SELECT COUNT(*) AS n, AVG(score * 100.0 / total_questions) AS average FROM scores_history
           WHERE target_id = ? AND finished = 1 AND total_questions > 0""", quiz_id)
    lines = [f"✍️ <b>{esc(row['name'])}</b>", "", f"❓ {count(total, 'question')}"]
    if result["n"]:
        lines.append(f"📊 انحل {result['n']:,} مرة، والمعدل {result['average']:.0f}%")
    if not total:
        lines.append("<i>ما يطلع للطلاب لحد ما ينضاف سؤال.</i>")
    if note:
        lines += ["", note]
    await show(event, "\n".join(lines), kb(
        [btn("➕ سؤال", f"add_q_{quiz_id}", GREEN), btn("📋 بالجملة", f"bulk_q_{quiz_id}", GREEN)],
        btn("⚙️ الأسئلة", f"manage_q_{quiz_id}_0", BLUE) if total else None,
        btn("👀 جربه", f"st_start_{quiz_id}", BLUE) if total else None,
        [btn("✏️ الاسم", f"tr_ren_quiz_{quiz_id}"), btn("🗑 احذف", f"del_item_quiz_{quiz_id}", RED)], back(quiz_home(row))))


async def save_question(quiz_id: int, question: str, right: str, wrong: list[str]) -> None:
    await db.run(
        """INSERT INTO exams.questions (quiz_id, question_text, correct_answer, wrong1, wrong2, wrong3)
           VALUES (?, ?, ?, ?, ?, ?)""", quiz_id, question, right, *(wrong + [None, None])[:3])


@router.callback_query(F.data.regexp(r"^add_q_\d+$"))
async def ask_question(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_data({"quiz": tail(call)})
    await ask(call, state, Tree.question, "❓ اكتب السؤال.", f"view_quiz_{tail(call)}")


@router.message(Tree.question, F.text)
async def got_question(message: Message, state: FSMContext) -> None:
    if len(message.text) > LIMITS["question"]:
        await message.answer("⚠️ السؤال طويل هواية.")
        return
    data = await state.update_data(question=message.text.strip())
    await ask(message, state, Tree.right, "✅ اكتب الجواب <b>الصح</b>.", f"view_quiz_{data['quiz']}")


@router.message(Tree.right, F.text)
async def got_right(message: Message, state: FSMContext) -> None:
    data = await state.update_data(right=clip(message.text, LIMITS["option"]))
    await ask(message, state, Tree.wrong, "❌ اكتب الخيارات <b>الغلط</b>، كل واحد بسطر (من 1 إلى 3).",
              f"view_quiz_{data['quiz']}")


def wrong_options(text: str, right: str) -> list[str] | None:
    options = [clip(line, LIMITS["option"]) for line in text.split("\n") if line.strip()]
    options = list(dict.fromkeys(options))
    return options if 1 <= len(options) <= 3 and right not in options else None


@router.message(Tree.wrong, F.text)
async def got_wrong(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    wrong = wrong_options(message.text, data["right"])
    if not wrong:
        await message.answer("⚠️ من 1 إلى 3 خيارات، كل واحد بسطر، ومو نفس الجواب الصح.")
        return
    await save_question(data["quiz"], data["question"], data["right"], wrong)
    await state.set_state(Tree.question)
    await state.set_data({"quiz": data["quiz"]})
    await message.answer("✅ انحفظ. اكتب السؤال اللي بعده، أو اضغط «خلصت».",
                         reply_markup=kb(btn("✅ خلصت", f"view_quiz_{data['quiz']}", GREEN)))


def parse_questions(text: str) -> tuple[list[tuple[str, str, list[str]]], list[str]]:
    """نص الأسئلة بالجملة → (الأسئلة السليمة، بداية كل سؤال بي مشكلة)."""
    good, bad = [], []
    blocks, block = [], []
    for line in [*text.replace("\r", "").split("\n"), ""]:
        if line.strip():
            block.append(line.strip())
        elif block:
            blocks.append(block)
            block = []
    for lines in blocks:
        question, right, wrong = [], [], []
        for line in lines:
            if line[0] in "*✅+" and (question or right or wrong):
                right.append(clip(line.lstrip("*✅+ "), LIMITS["option"]))
            elif line[0] in "-–•❌" and question:
                wrong.append(clip(line.lstrip("-–•❌ "), LIMITS["option"]))
            elif right or wrong:
                question = []  # سطر غريب بعد الخيارات
                break
            else:
                question.append(line)
        asked = "\n".join(question)
        if asked and len(asked) <= LIMITS["question"] and len(right) == 1 and right[0] and \
                wrong_options("\n".join(wrong), right[0]) == wrong:
            good.append((asked, right[0], wrong))
        else:
            bad.append(clip(lines[0], 40))
    return good, bad


@router.callback_query(F.data.regexp(r"^bulk_q_\d+$"))
async def ask_bulk(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_data({"quiz": tail(call)})
    await ask(call, state, Tree.bulk, BULK_HELP, f"view_quiz_{tail(call)}")


@router.message(Tree.bulk, F.text | F.document)
async def got_bulk(message: Message, state: FSMContext, bot: Bot) -> None:
    text = message.text
    if message.document:
        if (message.document.file_size or 0) > 1_000_000:
            await message.answer("⚠️ الملف كبير. خليه أقل من 1 MB.")
            return
        try:
            text = (await bot.download(message.document)).read().decode("utf-8-sig")
        except UnicodeDecodeError:
            await message.answer("⚠️ لازم ملف نص <code>.txt</code> بترميز UTF-8.")
            return
    good, bad = parse_questions(text)
    quiz_id = (await state.get_data())["quiz"]
    async with db.tx():
        for question in good:
            await save_question(quiz_id, *question)
    if not good:
        await message.answer("⚠️ ما لگيت ولا سؤال مرتب. شوف المثال اللي فوق وجرب مرة ثانية.")
        return
    await state.clear()
    note = f"✅ انضافت {count(len(good), 'question')}."
    if bad:
        note += f"\n⚠️ ما انضافت {count(len(bad), 'question')}:\n" + "\n".join(f"• {esc(line)}" for line in bad[:10])
    await quiz_screen(message, quiz_id, note)


@router.callback_query(F.data.regexp(r"^manage_q_\d+_\d+$"))
async def questions(call: CallbackQuery) -> None:
    quiz_id, page = (int(part) for part in call.data.split("_")[2:])
    total = await db.value("SELECT COUNT(*) FROM questions WHERE quiz_id = ?", quiz_id)
    page = min(page, max((total - 1) // PAGE, 0))
    rows = await db.all("SELECT id, question_text FROM questions WHERE quiz_id = ? ORDER BY id LIMIT ? OFFSET ?",
                        quiz_id, PAGE, page * PAGE)
    if not rows:
        await quiz_screen(call, quiz_id)
        return
    await show(call, f"⚙️ <b>الأسئلة</b> ({page * PAGE + 1}-{page * PAGE + len(rows)} من {total})", kb(
        *[btn(f"{page * PAGE + place}. {clip(row['question_text'], 45)}", f"see_q_{row['id']}_{page}")
          for place, row in enumerate(rows, 1)],
        [btn("➡️ قبلها", f"manage_q_{quiz_id}_{page - 1}", BLUE) if page else None,
         btn("بعدها ⬅️", f"manage_q_{quiz_id}_{page + 1}", BLUE) if (page + 1) * PAGE < total else None],
        back(f"view_quiz_{quiz_id}")))


@router.callback_query(F.data.regexp(r"^see_q_\d+_\d+$"))
async def see_question(call: CallbackQuery) -> None:
    question_id, page = (int(part) for part in call.data.split("_")[2:])
    row = await db.one("SELECT * FROM questions WHERE id = ?", question_id)
    if not row:
        await toast(call, "انحذف")
        return
    wrong = "\n".join(f"❌ {esc(row[key])}" for key in ("wrong1", "wrong2", "wrong3") if row[key])
    await show(call, f"❓ {esc(row['question_text'])}\n\n✅ <b>{esc(row['correct_answer'])}</b>\n{wrong}", kb(
        btn("🗑 احذف السؤال", f"del_q_{question_id}_{page}", RED), back(f"manage_q_{row['quiz_id']}_{page}")))


@router.callback_query(F.data.regexp(r"^del_q_\d+_\d+$"))
async def delete_question(call: CallbackQuery) -> None:
    question_id, page = (int(part) for part in call.data.split("_")[2:])
    quiz_id = await db.value("SELECT quiz_id FROM questions WHERE id = ?", question_id)
    await db.run("DELETE FROM exams.questions WHERE id = ?", question_id)
    await toast(call, "🗑 انحذف السؤال")
    if quiz_id:
        await quiz_screen(call, quiz_id, f"🗑 انحذف السؤال. (صفحة {page + 1})")


# ---------------------------------------------------------------- الحذف: وياه كل اللي داخله

QUIZZES_IN = {
    "sub": """SELECT id FROM quizzes WHERE subject_id = :id
              OR chapter_id IN (SELECT id FROM chapters WHERE subject_id = :id)
              OR topic_id IN (SELECT t.id FROM topics t JOIN chapters c ON c.id = t.chapter_id WHERE c.subject_id = :id)""",
    "chap": """SELECT id FROM quizzes WHERE chapter_id = :id
               OR topic_id IN (SELECT id FROM topics WHERE chapter_id = :id)""",
    "top": "SELECT id FROM quizzes WHERE topic_id = :id",
    "quiz": "SELECT id FROM quizzes WHERE id = :id",
}


async def quizzes_in(kind: str, item_id: int) -> list[int]:
    return [row["id"] for row in await db.all(QUIZZES_IN[kind].replace(":id", str(int(item_id))))]


@router.callback_query(F.data.regexp(r"^del_item_(sub|chap|top|quiz)_\d+$"))
async def delete_check(call: CallbackQuery) -> None:
    kind = call.data.split("_")[2]
    row = await db.one(f"SELECT * FROM {TABLES[kind]} WHERE id = ?", tail(call))
    if not row:
        await subjects(call)
        return
    ids = await quizzes_in(kind, row["id"])
    asked = sum([await db.value("SELECT COUNT(*) FROM questions WHERE quiz_id = ?", each) for each in ids])
    homes = {"sub": "tr_chaps_", "chap": "tr_tops_", "top": "tr_quiz_t_", "quiz": "view_quiz_"}
    await show(call, f"🗑 <b>تحذف «{esc(row['name'])}»؟</b>\n\nينحذف وياه {len(ids)} امتحان و{count(asked, 'question')}. "
                     "نقاط الطلاب تبقى.",
               kb([back(homes[kind] + str(row["id"]), "⬅️ لا"), btn("إي، احذف", f"wipe_item_{kind}_{row['id']}", RED)]))


@router.callback_query(F.data.regexp(r"^wipe_item_(sub|chap|top|quiz)_\d+$"))
async def delete(call: CallbackQuery) -> None:
    kind, item_id = call.data.split("_")[2], tail(call)
    async with db.tx():
        for quiz_id in await quizzes_in(kind, item_id):
            await db.run("DELETE FROM exams.questions WHERE quiz_id = ?", quiz_id)
            await db.run("DELETE FROM exams.quizzes WHERE id = ?", quiz_id)
        if kind == "sub":
            await db.run(
                "DELETE FROM exams.topics WHERE chapter_id IN (SELECT id FROM chapters WHERE subject_id = ?)", item_id)
            await db.run("DELETE FROM exams.chapters WHERE subject_id = ?", item_id)
        elif kind == "chap":
            await db.run("DELETE FROM exams.topics WHERE chapter_id = ?", item_id)
        await db.run(f"DELETE FROM exams.{TABLES[kind]} WHERE id = ?", item_id)
    await toast(call, "🗑 انحذف")
    await subjects(call)
