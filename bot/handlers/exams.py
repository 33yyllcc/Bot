"""الامتحانات: المواد، الفصول، المواضيع، وحل الامتحان سؤال سؤال."""

import random

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery

from bot import clock, paused, people, points
from bot.database import db
from bot.ui import BLUE, GREEN, HOME, LINE, RED, back, bar, btn, chunks, count, esc, kb, show, toast

router = Router()

LETTERS = ("أ", "ب", "ج", "د")
SHORT = 24  # خيار أطول من هذا ينكتب بالرسالة، والزر يصير حرف


class Exam(StatesGroup):
    active = State()


# ---------------------------------------------------------------- اختيار الامتحان

async def quizzes_of(column: str, owner_id: int, user_id: int) -> list:
    """أزرار الامتحانات اللي بيها أسئلة، وياها أحسن نتيجة للطالب."""
    assert column in ("subject_id", "chapter_id", "topic_id")
    rows = await db.all(
        f"""SELECT q.id, q.name, (SELECT MAX(score * 100 / total_questions) FROM scores_history
                WHERE user_id = ? AND target_id = q.id AND finished = 1 AND total_questions > 0) AS best
            FROM quizzes q WHERE q.{column} = ? AND EXISTS (SELECT 1 FROM questions WHERE quiz_id = q.id)
            ORDER BY q.id""", user_id, owner_id)
    whole = " (شامل)" if column != "topic_id" else ""
    return [btn(f"{'✍️' if row['best'] is None else '✅'} {row['name']}{whole}"
                + ("" if row["best"] is None else f" · {row['best']}%"), f"st_start_{row['id']}", GREEN)
            for row in rows]


async def subjects(event, user) -> None:
    await points.visit(user["user_id"], "exams")
    rows = await db.all("SELECT id, name FROM subjects ORDER BY id")
    if not rows:
        await show(event, "📝 <b>الامتحانات</b>\n\nبعدها ما نزلت امتحانات. ارجعلنا قريب.", kb(HOME))
        return
    await show(event, "📝 <b>الامتحانات</b>\n\nأي مادة نبدي بيها؟",
               kb(*[btn(f"📘 {row['name']}", f"st_chaps_{row['id']}", BLUE) for row in rows], HOME))


@router.message(Command("exams"))
async def subjects_command(message, state: FSMContext, user) -> None:
    await state.clear()
    await subjects(message, user)


@router.callback_query(F.data == "exams_menu")
async def subjects_button(call: CallbackQuery, user) -> None:
    await subjects(call, user)


@router.callback_query(F.data.regexp(r"^st_chaps_\d+$"))
async def chapters(call: CallbackQuery, user) -> None:
    subject = await db.one("SELECT * FROM subjects WHERE id = ?", int(call.data.rsplit("_", 1)[1]))
    if not subject:
        await subjects(call, user)
        return
    rows = await db.all("SELECT id, name FROM chapters WHERE subject_id = ? ORDER BY id", subject["id"])
    buttons = [btn(f"📑 {row['name']}", f"st_tops_{row['id']}", BLUE) for row in rows]
    buttons += await quizzes_of("subject_id", subject["id"], user["user_id"])
    await show(call, f"📘 <b>{esc(subject['name'])}</b>\n\n" + ("اختار الفصل 👇" if buttons else "بعدها فارغة."),
               kb(*buttons, back("exams_menu")))


@router.callback_query(F.data.regexp(r"^st_tops_\d+$"))
async def topics(call: CallbackQuery, user) -> None:
    chapter = await db.one("SELECT * FROM chapters WHERE id = ?", int(call.data.rsplit("_", 1)[1]))
    if not chapter:
        await subjects(call, user)
        return
    rows = await db.all("SELECT id, name FROM topics WHERE chapter_id = ? ORDER BY id", chapter["id"])
    buttons = [btn(f"📌 {row['name']}", f"st_quiz_{row['id']}", BLUE) for row in rows]
    buttons += await quizzes_of("chapter_id", chapter["id"], user["user_id"])
    await show(call, f"📑 <b>{esc(chapter['name'])}</b>\n\n" + ("اختار الموضوع 👇" if buttons else "بعده فارغ."),
               kb(*buttons, back(f"st_chaps_{chapter['subject_id']}")))


@router.callback_query(F.data.regexp(r"^st_quiz_\d+$"))
async def topic_quizzes(call: CallbackQuery, user) -> None:
    topic = await db.one("SELECT * FROM topics WHERE id = ?", int(call.data.rsplit("_", 1)[1]))
    if not topic:
        await subjects(call, user)
        return
    buttons = await quizzes_of("topic_id", topic["id"], user["user_id"])
    await show(call, f"📌 <b>{esc(topic['name'])}</b>\n\n" + ("اختار الامتحان 👇" if buttons else "ماكو امتحانات بعد."),
               kb(*buttons, back(f"st_tops_{topic['chapter_id']}")))


def parent_of(quiz) -> str:
    if quiz["topic_id"]:
        return f"st_quiz_{quiz['topic_id']}"
    if quiz["chapter_id"]:
        return f"st_tops_{quiz['chapter_id']}"
    return f"st_chaps_{quiz['subject_id']}"


@router.callback_query(F.data.regexp(r"^st_start_\d+$"))
async def intro(call: CallbackQuery, user) -> None:
    quiz = await db.one("SELECT * FROM quizzes WHERE id = ?", int(call.data.rsplit("_", 1)[1]))
    total = quiz and await db.value("SELECT COUNT(*) FROM questions WHERE quiz_id = ?", quiz["id"])
    if not total:
        await toast(call, "هالامتحان ما بي أسئلة هسه", alert=True)
        return
    exam = await paused.waiting(user["user_id"])
    if exam and exam["quiz_id"] == quiz["id"]:
        await show(call, f"✍️ <b>{esc(quiz['name'])}</b>\n\nعندك هالامتحان بعده ما خلص. تكمل من وين وصلت؟",
                   kb(btn("▶️ أكمّل", "exam_resume", GREEN), btn("🔄 من البداية (تدريب)", f"exam_go_{quiz['id']}"),
                      back(parent_of(quiz))))
        return
    best = await db.one(
        """SELECT score, total_questions FROM scores_history WHERE user_id = ? AND target_id = ? AND total_questions > 0
           ORDER BY score * 1.0 / total_questions DESC LIMIT 1""", user["user_id"], quiz["id"])
    lines = [f"✍️ <b>{esc(quiz['name'])}</b>", "", f"❓ {count(total, 'question')}"]
    if best:
        lines += [f"🏅 أحسن نتيجة إلك: {best['score']} من {best['total_questions']}",
                  "", "<i>هاي إعادة: للتدريب، بدون نقاط.</i>"]
    else:
        lines += ["", "<i>المحاولة الأولى هي اللي تنحسب بالنقاط، فركّز.</i>"]
    await show(call, "\n".join(lines), kb(btn("🚀 يلا نبدي", f"exam_go_{quiz['id']}", GREEN), back(parent_of(quiz))))


# ---------------------------------------------------------------- حل الامتحان

@router.callback_query(F.data.regexp(r"^exam_go_\d+$"), flags={"keep": True})
async def begin(call: CallbackQuery, state: FSMContext, user, raw_state: str | None = None) -> None:
    now = await state.get_data()
    if raw_state == Exam.active.state and now["quiz"] == int(call.data.rsplit("_", 1)[1]) and not now["n"] and now["open"]:
        return  # ضغطتين سريعات: الامتحان بدا من الأولى، والمحاولة المحسوبة ما تضيع
    quiz = await db.one("SELECT * FROM quizzes WHERE id = ?", int(call.data.rsplit("_", 1)[1]))
    ids = quiz and [row["id"] for row in await db.all("SELECT id FROM questions WHERE quiz_id = ?", quiz["id"])]
    if not ids:
        await toast(call, "هالامتحان ما بي أسئلة هسه", alert=True)
        return
    random.shuffle(ids)
    async with db.tx():
        first = not await db.value("SELECT 1 FROM scores_history WHERE user_id = ? AND target_id = ?",
                                   user["user_id"], quiz["id"])
        row = await db.run(
            """INSERT INTO exams.scores_history (user_id, exam_type, target_id, score, total_questions, counted, finished)
               VALUES (?, ?, ?, 0, ?, ?, 0)""", user["user_id"], quiz["name"], quiz["id"], len(ids), int(first))
    await paused.drop(user["user_id"])
    await state.set_state(Exam.active)
    await state.set_data({
        "sid": people.new_code(4), "row": row.id, "quiz": quiz["id"], "name": quiz["name"], "ids": ids, "n": 0,
        "score": 0, "run": 0, "best_run": 0, "first": first, "began": clock.epoch(), "wrong": [], "open": False,
    })
    await ask_question(call, state)


@router.callback_query(F.data == "exam_resume")
async def resume(call: CallbackQuery, state: FSMContext, user) -> None:
    data = await paused.take(user["user_id"])
    if not data:
        await toast(call, "ماكو امتحان معلّق", alert=True)
        return
    if not data["open"]:  # طلع بعد ما جاوب: نروح للي بعده
        data["n"] += 1
    await state.set_state(Exam.active)
    await state.set_data(data)
    await ask_question(call, state)


async def ask_question(call: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    question = None
    while data["n"] < len(data["ids"]) and question is None:
        question = await db.one("SELECT * FROM questions WHERE id = ?", data["ids"][data["n"]])
        if question is None:  # انحذف والطالب يحل
            data["ids"].pop(data["n"])
    if question is None:
        await state.set_data(data)
        await finish(call, state)
        return
    options = [option for option in dict.fromkeys(
        (question["correct_answer"], question["wrong1"], question["wrong2"], question["wrong3"])) if option]
    random.shuffle(options)
    data.update(options=options, right=question["correct_answer"], text=question["question_text"], open=True)
    await state.set_data(data)
    sid, n = data["sid"], data["n"]
    text, short = head(data) + f"\n\n{esc(data['text'])}", all(len(option) <= SHORT for option in options)
    if short:
        cells = [btn(option, f"xa_{sid}_{n}_{i}", BLUE) for i, option in enumerate(options)]
        rows = [cells[i:i + 2] for i in range(0, len(cells), 2)]
    else:
        text += "\n\n" + "\n".join(f"<b>{LETTERS[i]})</b> {esc(option)}" for i, option in enumerate(options))
        rows = [[btn(LETTERS[i], f"xa_{sid}_{n}_{i}", BLUE) for i in range(len(options))]]
    await show(call, text, kb(*rows, btn("✖️ إنهاء الامتحان", f"xq_{sid}")))


def head(data: dict) -> str:
    total = len(data["ids"])
    return f"❓ <b>سؤال {data['n'] + 1} من {total}</b>\n{bar(data['n'], total)}"


async def current(call: CallbackQuery, state: FSMContext, sid: str) -> dict | None:
    """بيانات الامتحان إذا الزر يخص الامتحان الشغّال هسه."""
    data = await state.get_data()
    if data.get("sid") != sid:
        await toast(call, "هذا امتحان قديم. ابدي من جديد من القائمة.", alert=True)
        return None
    return data


@router.callback_query(Exam.active, F.data.regexp(r"^xa_\w{4}_\d+_\d$"), flags={"keep": True})
async def answer(call: CallbackQuery, state: FSMContext, user) -> None:
    _, sid, n, choice = call.data.split("_")
    data = await current(call, state, sid)
    if not data or not data["open"] or data["n"] != int(n) or int(choice) >= len(data["options"]):
        return  # جاوب هالسؤال قبل: جواب واحد لكل سؤال
    chosen, right = data["options"][int(choice)], data["right"]
    good = chosen == right
    data["open"] = False
    data["run"] = data["run"] + 1 if good else 0
    data["best_run"] = max(data["best_run"], data["run"])
    if good:
        data["score"] += 1
        await db.run("UPDATE exams.scores_history SET score = ? WHERE id = ?", data["score"], data["row"])
        if data["first"]:
            await points.award(user["user_id"], points.EXAM_POINT, "exam")
        result = "✅ <b>صح!</b>" + (f"  🔥 {data['run']} ورا بعض" if data["run"] >= 3 else "")
    else:
        data["wrong"].append([data["text"], chosen, right])
        result = f"❌ <b>مو هاي.</b> اخترت: {esc(chosen)}\n✅ الصح: <b>{esc(right)}</b>"
        if user["tough_mode"]:
            scold = await db.value(
                "SELECT content_data FROM admin_dynamic_content WHERE content_type = 'insult' ORDER BY RANDOM() LIMIT 1")
            if scold:
                result += f"\n\n😠 {esc(scold)}\n<i>تذكر هدفك: {esc(user['dream_college'] or 'حلمك')}</i>"
    await state.set_data(data)
    last = data["n"] + 1 >= len(data["ids"])
    await show(call, f"{head(data)}\n\n{esc(data['text'])}\n\n{LINE}\n{result}",
               kb(btn("🏁 شوف نتيجتك" if last else "التالي ⬅️", f"xn_{sid}_{n}", BLUE)))


@router.callback_query(Exam.active, F.data.regexp(r"^xn_\w{4}_\d+$"), flags={"keep": True})
async def following(call: CallbackQuery, state: FSMContext) -> None:
    _, sid, n = call.data.split("_")
    data = await current(call, state, sid)
    if not data or data["open"] or data["n"] != int(n):
        return
    await state.update_data(n=data["n"] + 1)
    await ask_question(call, state)


@router.callback_query(Exam.active, F.data.regexp(r"^xq_\w{4}$"), flags={"keep": True})
async def leave_check(call: CallbackQuery, state: FSMContext) -> None:
    data = await current(call, state, call.data[3:])
    if data:
        note = "درجتك تنحسب من اللي جاوبته لحد هسه، وما ترجع تكون «أول محاولة»." if data["first"] else ""
        await show(call, f"✖️ <b>تنهي الامتحان؟</b>\n\n{note}",
                   kb([btn("⬅️ لا، أكمل", f"xc_{data['sid']}", BLUE), btn("إي، أنهي", f"xz_{data['sid']}", RED)]))


@router.callback_query(Exam.active, F.data.regexp(r"^xc_\w{4}$"), flags={"keep": True})
async def carry_on(call: CallbackQuery, state: FSMContext) -> None:
    if await current(call, state, call.data[3:]):
        await ask_question(call, state)


@router.callback_query(Exam.active, F.data.regexp(r"^xz_\w{4}$"), flags={"keep": True})
async def leave(call: CallbackQuery, state: FSMContext) -> None:
    if await current(call, state, call.data[3:]):
        await finish(call, state)


def verdict(share: float) -> str:
    if share == 1:
        return "🏆 <b>كلها صح! إنت بطل.</b>"
    if share >= 0.8:
        return "💪 <b>عاشت إيدك، شغل مرتب.</b>"
    if share >= 0.5:
        return "👍 <b>زين. راجع أخطائك وعيدها.</b>"
    return "📖 <b>ولا يهمك، راجع الموضوع وجرب مرة ثانية.</b>"


async def finish(call: CallbackQuery, state: FSMContext) -> None:
    bot: Bot = call.bot
    data = await state.get_data()
    await state.clear()
    seconds, total, score = clock.epoch() - data["began"], len(data["ids"]), data["score"]
    done = data["n"] >= total
    await db.run("UPDATE exams.scores_history SET finished = ?, seconds = ?, total_questions = ? WHERE id = ?",
                 int(done), seconds, max(total, 1), data["row"])
    share = score / total if total else 0
    lines = [f"🏁 <b>{esc(data['name'])}</b>", "", f"{bar(score, total)}  <b>{score} من {total}</b> ({share:.0%})",
             f"⏱ {seconds // 60}:{seconds % 60:02d}"]
    if data["first"] and score:
        lines.append(f"⭐ +{count(score, 'point')}")
    lines += ["", verdict(share) if done else "✖️ <b>أنهيت الامتحان قبل ما يخلص.</b>"]
    markup = kb(btn("🔄 أعيده", f"st_start_{data['quiz']}", BLUE), [btn("📝 امتحان ثاني", "exams_menu"), HOME])
    review = [f"❓ {esc(text)}\n❌ {esc(chosen)}\n✅ <b>{esc(right)}</b>" for text, chosen, right in data["wrong"]]
    body = "\n".join(lines)
    if review:
        full = body + "\n\n🔍 <b>أخطائك:</b>\n<blockquote expandable>" + "\n\n".join(review) + "</blockquote>"
        if len(full) <= 4000:
            await show(call, full, markup)
        else:
            await show(call, body)
            parts = chunks("🔍 <b>أخطائك:</b>\n\n" + "\n\n".join(review))
            for place, part in enumerate(parts, 1):
                await bot.send_message(call.from_user.id, part, reply_markup=markup if place == len(parts) else None)
    else:
        await show(call, body, markup)
    extra = ["a7"] if data["best_run"] >= 5 else []
    if done and seconds < 60 and total >= 3 and share >= 0.5:
        extra.append("a8")
    await points.celebrate(bot, call.from_user.id, *extra)
