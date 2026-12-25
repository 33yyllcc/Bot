"""حل الامتحان سؤال سؤال. اختياره بـ subjects.py."""

import random

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery

from bot import clock, invites, library, mistakes, paused, people, points
from bot.database import db
from bot.handlers.invite import close_dare
from bot.ui import BLUE, HOME, LINE, RED, back, bar, btn, chunks, count, esc, fixed, kb, link, show, toast

router = Router()

LETTERS = ("أ", "ب", "ج", "د")
QUICK_A_DAY = 5  # نقاط الامتحان السريع باليوم
TOO_FAST = 1500  # ملي ثانية: محد يقرا السؤال وخياراته بأقل منها، فالضغط العشوائي ما يجمع نقاط
SHORT = 24  # خيار أطول من هذا ينكتب بالرسالة، والزر يصير حرف
TRACK = 12  # لحد هالعدد كل سؤال إله نقطة ملونة


class Exam(StatesGroup):
    active = State()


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
                   kb(btn("▶️ أكمّل", "exam_resume"), btn("🔄 من البداية (تدريب)", f"exam_go_{quiz['id']}"),
                      back(f"pl_{library.home_of(quiz)}")))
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
    await show(call, "\n".join(lines), kb(btn("🚀 يلا نبدي", f"exam_go_{quiz['id']}"),
                                          back(f"pl_{library.home_of(quiz)}")))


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
    await launch(call, state, quiz["name"], ids, row=row.id, quiz=quiz["id"], first=first)


async def launch(call: CallbackQuery, state: FSMContext, name: str, ids: list[int], **extra) -> None:
    """يبدي امتحان: محفوظ بدرجته (row)، أو تدريب مجمّع من كم مكان (kind: quick أو mistakes، و again زر إعادته)."""
    await state.set_state(Exam.active)
    await state.set_data({
        "sid": people.new_code(4), "row": 0, "quiz": 0, "name": name, "ids": ids, "n": 0, "score": 0, "run": 0,
        "best_run": 0, "first": False, "began": clock.epoch(), "wrong": [], "open": False, "marks": "", "earned": 0,
        "fixed": 0, "kind": "", "again": "", **extra})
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
    options = library.options_of(question)
    random.shuffle(options)
    data.update(options=options, right=question["correct_answer"], text=question["question_text"], why=question["why"],
                photo=question["photo"], open=True, asked=clock.millis())
    await state.set_data(data)
    sid, n = data["sid"], data["n"]
    text, short = head(data) + f"\n\n{esc(data['text'])}", all(len(option) <= SHORT for option in options)
    if short:
        cells = [fixed(btn(option, f"xa_{sid}_{n}_{i}"), BLUE) for i, option in enumerate(options)]
        rows = [cells[i:i + 2] for i in range(0, len(cells), 2)]
    else:
        text += "\n\n" + "\n".join(f"<b>{LETTERS[i]})</b> {esc(option)}" for i, option in enumerate(options))
        rows = [[fixed(btn(LETTERS[i], f"xa_{sid}_{n}_{i}"), BLUE) for i in range(len(options))]]
    await show(call, text, kb(*rows, btn("✖️ إنهاء الامتحان", f"xq_{sid}", RED)), photo=data["photo"])


def head(data: dict) -> str:
    """رقم السؤال، وتحته مسار الأجوبة: أخضر للصح وأحمر للغلط. الامتحان الطويل ياخذ شريط."""
    total, marks = len(data["ids"]), data.get("marks")
    if marks is None or total > TRACK:
        track = bar(data["n"], total)
    else:
        track = "".join("🟢" if mark == "1" else "🔴" for mark in marks) + "⚪" * max(total - len(marks), 0)
    return f"❓ <b>سؤال {data['n'] + 1} من {total}</b>\n{track}"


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
    if "marks" in data:
        data["marks"] += "1" if good else "0"
    data["run"] = data["run"] + 1 if good else 0
    data["best_run"] = max(data["best_run"], data["run"])
    question_id = data["ids"][data["n"]]
    if good:
        data["score"] += 1
        if data["row"]:
            await db.run("UPDATE exams.scores_history SET score = ? WHERE id = ?", data["score"], data["row"])
        hasty = clock.millis() - data.get("asked", 0) < TOO_FAST
        if data["first"] and not hasty:
            data["fair"] = data.get("fair", 0) + 1
            data["earned"] = data.get("earned", 0) + await points.award_pair(
                user["user_id"], data["fair"], "exam", points.EXAM_POINTS_A_DAY)
        elif data.get("kind") == "quick" and not hasty:
            data["fair"] = data.get("fair", 0) + 1
            data["earned"] += await points.award_pair(user["user_id"], data["fair"], "quick", QUICK_A_DAY)
        result = "✅ <b>صح!</b>" + (f"  🔥 {data['run']} ورا بعض" if data["run"] >= 3 else "")
        if hasty and (data["first"] or data.get("kind") == "quick"):
            result += "\n⚡ <i>جاوبت قبل ما تقرا، فهذا ما ينحسب بالنقاط. على كيفك.</i>"
        if (gained := await mistakes.right(user["user_id"], question_id)) is not None:
            data["fixed"] = data.get("fixed", 0) + 1
            result += "\n🧠 جاوبته صح 3 مرات، وانشال من أخطائك." + (" ⭐ +1" if gained else "")
    else:
        await mistakes.wrong(user["user_id"], question_id)
        data["wrong"].append([data["text"], chosen, right])
        result = f"❌ <b>مو هاي.</b> اخترت: {esc(chosen)}\n✅ الصح: <b>{esc(right)}</b>"
        if user["tough_mode"]:
            scold = await db.value(
                "SELECT content_data FROM admin_dynamic_content WHERE content_type = 'insult' ORDER BY RANDOM() LIMIT 1")
            if scold:
                result += f"\n\n😠 {esc(scold)}\n<i>تذكر هدفك: {esc(user['dream_college'] or 'حلمك')}</i>"
    if data.get("why"):
        result += f"\n\n💡 {esc(data['why'])}"
    await state.set_data(data)
    last = data["n"] + 1 >= len(data["ids"])
    await show(call, f"{head(data)}\n\n{esc(data['text'])}\n\n{LINE}\n{result}",
               kb(btn("🏁 شوف نتيجتك" if last else "التالي ⬅️", f"xn_{sid}_{n}")), stay=True)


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
        note = ("درجتك تنحسب من اللي جاوبته لحد هسه، وما ترجع تكون «أول محاولة»." if data["first"] else
                "اللي غلطت بيه يبقى محفوظ بـ «أخطائي».")
        await show(call, f"✖️ <b>تنهي الامتحان؟</b>\n\n{note}",
                   kb([btn("⬅️ لا، أكمل", f"xc_{data['sid']}"), btn("إي، أنهي", f"xz_{data['sid']}", RED)]))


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


async def ahead_of(quiz_id: int, user_id: int, share: float) -> int | None:
    """نسبة اللي حلّوه بأول محاولة ودرجتهم أقل. تنگال بس إذا تفرّح: نص الطلاب أو أكثر، ومن 5 محاولات وفوق."""
    others = await db.one(
        """SELECT COUNT(*) AS n, SUM(score * 1.0 / total_questions < ?) AS below FROM scores_history
           WHERE target_id = ? AND counted = 1 AND finished = 1 AND total_questions > 0 AND user_id != ?""",
        share, quiz_id, user_id)
    beaten = round(100 * (others["below"] or 0) / others["n"]) if others["n"] >= 5 else 0
    return beaten if beaten >= 50 else None


async def finish(call: CallbackQuery, state: FSMContext) -> None:
    bot: Bot = call.bot
    data = await state.get_data()
    await state.clear()
    seconds, total, score = clock.epoch() - data["began"], len(data["ids"]), data["score"]
    done, official = data["n"] >= total, bool(data["row"])
    if official:
        await db.run("UPDATE exams.scores_history SET finished = ?, seconds = ?, total_questions = ? WHERE id = ?",
                     int(done), seconds, max(total, 1), data["row"])
    share = score / total if total else 0
    lines = [f"🏁 <b>{esc(data['name'])}</b>", "", f"{bar(score, total)}  <b>{score} من {total}</b> ({share:.0%})",
             f"⏱ {seconds // 60}:{seconds % 60:02d}"]
    if gained := data.get("earned", 0):
        lines.append(f"⭐ +{count(gained, 'point')}")
    if data.get("fixed"):
        lines.append(f"🧠 صححت {count(data['fixed'], 'mistake')} نهائياً")
    effect = None
    if done and total:
        effect = "party" if share == 1 else "fire" if share >= 0.8 else None
        if data["first"] and (beaten := await ahead_of(data["quiz"], call.from_user.id, share)):
            lines.append(f"📊 أحسن من {beaten}% من اللي حلّوه")
    dare = None
    if done and total and official:
        user = await people.get(call.from_user.id)
        if line := await close_dare(bot, user, {"id": data["quiz"], "name": data["name"]}, score, total):
            lines.append(line)
        url = await invites.link(bot, call.from_user.id, "q", data["quiz"])
        dare = link("⚔️ تحدَّ صديقك بهالامتحان", invites.share(
            url, f"جبت {score} من {total} بـ«{data['name']}» بجنطة السادس الاعدادي. تگدر تغلبني؟ 😏"))
    lines += ["", verdict(share) if done else "✖️ <b>أنهيت الامتحان قبل ما يخلص.</b>"]
    if data["wrong"] and data.get("kind") != "mistakes":
        lines.append("<i>أخطائك انحفظت بـ 🧠 أخطائي، ونراجعها سوا لحد ما تحفظها.</i>")
    due = await mistakes.due_count(call.from_user.id)
    revise = btn(f"🧠 أخطائي ({due})" if due else "🧠 أخطائي", "mist_menu")
    markup = kb(dare, [btn("🔄 أعيده", f"st_start_{data['quiz']}"), btn("✍️ الامتحانات", "exams_menu")],
                [revise, HOME]) if official else kb(btn("🔄 كمّل بعد", data["again"]), [revise, HOME])
    review = [f"❓ {esc(text)}\n❌ {esc(chosen)}\n✅ <b>{esc(right)}</b>" for text, chosen, right in data["wrong"]]
    body = "\n".join(lines)
    if review:
        full = body + "\n\n🔍 <b>أخطائك:</b>\n<blockquote expandable>" + "\n\n".join(review) + "</blockquote>"
        if len(full) <= 4000:
            await show(call, full, markup, effect=effect)
        else:
            await show(call, body, effect=effect)
            parts = chunks("🔍 <b>أخطائك:</b>\n\n" + "\n\n".join(review))
            for place, part in enumerate(parts, 1):
                await bot.send_message(call.from_user.id, part, reply_markup=markup if place == len(parts) else None)
    else:
        await show(call, body, markup, effect=effect)
    extra = ["a7"] if data["best_run"] >= 5 else []
    if done and official and seconds < 60 and total >= 3 and share >= 0.5:
        extra.append("a8")
    await points.celebrate(bot, call.from_user.id, *extra)
