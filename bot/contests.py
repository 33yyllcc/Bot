"""مسابقة الأسئلة بالكروب: أسئلة من بنك البوت تنزل وحدة ورا وحدة، والأكثر صح يفوز، وإذا تعادلوا الأسرع.

كل سؤال استطلاع (كويز) من تليگرام نفسه، فالناس تجاوب من الكروب بدون ما تفتح البوت.
المسابقة كلها محفوظة: إذا البوت انعاد تشغيله وسطها، تكمل من مكانها.
"""

import contextlib
import logging
import random

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InputPollOption, User

from bot import chat_words, chats, clock, library, mistakes, people, points
from bot.broadcaster import in_background, turn
from bot.database import db
from bot.ui import RED, btn, clip, count, esc, kb, link, nick, rtl

log = logging.getLogger(__name__)

QUESTIONS, FEWEST = 10, 3
OPEN = 30  # ثواني لكل سؤال
GAP = 4  # بين سؤالين: الكل يقرا الجواب
START_IN = 8
SILENT = 3  # أسئلة ورا بعض محد جاوبها: كافي
LATE = 10 * 60  # البوت چان طافي كل هالوقت: المسابقة القديمة ما ترجع
AGAIN = 2 * 60  # بين مسابقتين، إذا اللي طلبها مو أدمن
A_DAY = 15  # نقاط المسابقات باليوم
PRIZE, CROWD = 3, 3  # هدية الأول إذا لعبوا 3 أو أكثر
SHOWN = 10
MEDALS = ("🥇", "🥈", "🥉")
NO_POLLS = ("⚠️ ما گدرت أنزل الأسئلة: هالكروب مانع الاستطلاعات.\n"
            "سوّوا البوت أدمن، أو فعّلوا «الاستطلاعات» من صلاحيات الأعضاء.")
_busy: set[int] = set()


async def running(chat_id: int):
    return await db.one("SELECT * FROM contests WHERE chat_id = ? AND ended_at IS NULL", chat_id)


async def last(chat_id: int):
    return await db.one("SELECT * FROM contests WHERE chat_id = ? ORDER BY id DESC LIMIT 1", chat_id)


async def subject(topic: str) -> library.Place | None:
    """المادة من اسمها بالكروب: «كيمياء» تلگي «🧪 الكيمياء»."""
    wanted = chat_words.plain(topic).removeprefix("ال")
    for row in await library.children(""):
        if wanted in chat_words.plain(row["name"]):
            return await library.place(row["code"])
    return None


async def open_one(chat_id: int, thread_id: int | None, by: int | None, code: str, limit: int = QUESTIONS) -> int | None:
    """مسابقة جديدة. None: ماكو أسئلة تكفي، أو أكو وحدة شغّالة (اثنين كتبوها بنفس اللحظة)."""
    ids = await library.questions(code, for_poll=True)
    if len(ids) < FEWEST:
        return None
    chosen = random.sample(ids, min(limit, len(ids)))
    async with db.tx():
        if await running(chat_id):
            return None
        return (await db.run(
            "INSERT INTO contests (chat_id, thread_id, code, by_id, questions, next_at) VALUES (?, ?, ?, ?, ?, ?)",
            chat_id, thread_id, code, by, ",".join(map(str, chosen)), clock.epoch() + START_IN)).id


async def name_of(contest) -> str:
    spot = await library.place(contest["code"])
    return f"مسابقة {spot.name}" if spot else "مسابقة كل المواد"


async def announce(bot: Bot, contest_id: int) -> bool:
    """رسالة البداية. False: البوت ممنوع من الكتابة هنا."""
    contest = await db.one("SELECT * FROM contests WHERE id = ?", contest_id)
    total = len(contest["questions"].split(","))
    text = (f"🧠 <b>{esc(await name_of(contest))}!</b>\n\n"
            f"{count(total, 'question')}، و{OPEN} ثانية لكل سؤال. الأكثر صح يفوز، وإذا تعادلتوا الأسرع.\n\n"
            "🔥 أول سؤال بعد ثواني… جهزوا نفسكم!")
    try:
        await bot.send_message(contest["chat_id"], text, message_thread_id=contest["thread_id"],
                               reply_markup=kb(btn("✋ وقف المسابقة", "rq_stop", RED)))
    except TelegramAPIError as error:
        log.warning("المسابقة ما بدت بالكروب %s: %s", contest["chat_id"], error)
        await _close(contest_id)
        return False
    return True


async def _close(contest_id: int) -> bool:
    return bool((await db.run("UPDATE contests SET ended_at = ? WHERE id = ? AND ended_at IS NULL",
                              clock.epoch(), contest_id)).rows)


# ---------------------------------------------------------------- الأسئلة

async def tick(bot: Bot) -> None:
    for row in await db.all("SELECT id FROM contests WHERE ended_at IS NULL AND next_at <= ?", clock.epoch()):
        if row["id"] not in _busy:
            _busy.add(row["id"])
            in_background(_step(bot, row["id"]))


async def _step(bot: Bot, contest_id: int) -> None:
    try:
        contest = await db.one("SELECT * FROM contests WHERE id = ? AND ended_at IS NULL", contest_id)
        if not contest:
            return
        silent = contest["silent"] + 1 if contest["n"] and not contest["answers"] else 0
        late = clock.epoch() - contest["next_at"] > LATE
        if late or silent >= SILENT or contest["n"] >= len(contest["questions"].split(",")):
            await finish(bot, contest_id)
        else:
            await _ask(bot, contest, silent)
    finally:
        _busy.discard(contest_id)


async def _ask(bot: Bot, contest, silent: int) -> None:
    ids, number = contest["questions"].split(","), contest["n"]

    async def skip() -> None:
        ids.pop(number)
        await db.run("UPDATE contests SET questions = ? WHERE id = ?", ",".join(ids), contest["id"])

    row = await db.one("SELECT * FROM questions WHERE id = ?", int(ids[number]))
    if not row:  # انحذف والمسابقة شغّالة: ننتقل للي بعده
        await skip()
        return
    options = library.options_of(row)
    random.shuffle(options)
    right, now = options.index(row["correct_answer"]), clock.epoch()
    why = row["why"] if row["why"] and len(row["why"]) <= library.POLL_WHY else None
    try:
        await turn()
        sent = await bot.send_poll(
            contest["chat_id"], f"[{number + 1}/{len(ids)}] {row['question_text']}",
            [InputPollOption(text=option, text_parse_mode=None) for option in options],
            type="quiz", is_anonymous=False, correct_option_ids=[right], open_period=OPEN, explanation=why,
            question_parse_mode=None, explanation_parse_mode=None, message_thread_id=contest["thread_id"])
    except TelegramRetryAfter as wait:
        await db.run("UPDATE contests SET next_at = ? WHERE id = ?", now + wait.retry_after + 1, contest["id"])
        return
    except TelegramForbiddenError:
        await _close(contest["id"])
        await chats.gone(contest["chat_id"])
        return
    except TelegramBadRequest as error:
        log.warning("سؤال المسابقة %s ما نزل بالكروب %s: %s", row["id"], contest["chat_id"], error)
        if not any(word in str(error).lower() for word in ("right", "forbidden")):  # العلة بهالسؤال وحده
            await skip()
            return
        await _close(contest["id"])
        with contextlib.suppress(TelegramAPIError):
            await bot.send_message(contest["chat_id"], NO_POLLS, message_thread_id=contest["thread_id"])
        return
    except TelegramAPIError as error:  # النت: نعيد بعد شوية
        log.warning("سؤال المسابقة تأخر: %s", error)
        return
    await db.run(
        """UPDATE contests SET n = n + 1, poll_id = ?, message_id = ?, right_option = ?, sent_ms = ?, next_at = ?,
           silent = ?, answers = 0 WHERE id = ?""",
        sent.poll.id, sent.message_id, right, clock.millis(), clock.epoch() + OPEN + GAP, silent, contest["id"])


async def answered(poll_id: str, person: User, choice: int) -> None:
    """واحد جاوب بالكروب. ينحسب مرة وحدة لكل سؤال."""
    contest = await db.one("SELECT * FROM contests WHERE poll_id = ? AND ended_at IS NULL", poll_id)
    if not contest:
        return
    good, spent = choice == contest["right_option"], max(clock.millis() - contest["sent_ms"], 0)
    async with db.tx():
        fresh = not await db.value("SELECT 1 FROM contest_scores WHERE contest_id = ? AND user_id = ?",
                                   contest["id"], person.id)
        counted = (await db.run(
            """INSERT INTO contest_scores (contest_id, user_id, name, good, bad, ms, last_n) VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(contest_id, user_id) DO UPDATE SET good = good + excluded.good, bad = bad + excluded.bad,
                   ms = ms + excluded.ms, last_n = excluded.last_n WHERE last_n < excluded.last_n""",
            contest["id"], person.id, clip(person.first_name, 20), int(good), int(not good),
            spent if good else 0, contest["n"])).rows
        await db.run("UPDATE contests SET answers = answers + 1 WHERE id = ?", contest["id"])
    user = await people.get(person.id)
    if not counted or not user or not user["is_registered"] or user["banned"]:
        return
    question = int(contest["questions"].split(",")[contest["n"] - 1])
    await (mistakes.right if good else mistakes.wrong)(person.id, question)
    if fresh:
        await people.check_in(user)  # لعب اليوم: ستريكه يمشي


# ---------------------------------------------------------------- النتيجة

async def scores(contest_id: int) -> list:
    return await db.all("SELECT * FROM contest_scores WHERE contest_id = ? ORDER BY good DESC, ms, user_id", contest_id)


async def finish(bot: Bot, contest_id: int) -> None:
    """النتيجة بالكروب، والنقاط للي مسجلين بالبوت."""
    if not await _close(contest_id):
        return
    contest = await db.one("SELECT * FROM contests WHERE id = ?", contest_id)
    if clock.millis() - (contest["sent_ms"] or 0) < OPEN * 1000:  # انوگفت والسؤال مفتوح
        with contextlib.suppress(TelegramAPIError):
            await bot.stop_poll(contest["chat_id"], contest["message_id"])
    rows, asked = await scores(contest_id), contest["n"]
    title = esc(await name_of(contest))
    if not rows:
        lines = [f"😴 <b>خلصت {title}</b>", "", "محد جاوب. ارجعوا إلها أي وقت: اكتبوا «<b>مسابقة</b>»."]
    else:
        lines = [f"🏁 <b>خلصت {title}!</b>", ""]
        for n, row in enumerate(rows[:SHOWN]):
            medal = MEDALS[n] if n < 3 and row["good"] else f"{n + 1}."
            lines.append(f"{medal} {nick(row['name'])} · <b>{row['good']}</b> من {asked}")
        if len(rows) > SHOWN:
            lines.append(f"<i>ولعب وياهم {count(len(rows) - SHOWN, 'student')}</i>")
        if len(rows) > 1 and rows[0]["good"]:
            lines += ["", f"👑 الفائز: <b>{nick(rows[0]['name'])}</b>. ألف مبروك!"]
        lines += ["", "⭐ المسجل بالبوت ياخذ نقطة لكل جواب صح، وأسئلته الغلط تنتظره بـ «🧠 أخطائي»."]
    alone = link("⚡ تدرب وحدك", f"https://t.me/{(await bot.me()).username}?start=m_quick")
    try:
        await turn()
        await bot.send_message(contest["chat_id"], rtl("\n".join(lines)), message_thread_id=contest["thread_id"],
                               reply_markup=kb(btn("🚀 سشن دراسي", "rc_new"), [btn("🔄 مسابقة ثانية", "rq_new"), alone]))
    except TelegramAPIError as error:
        log.warning("نتيجة المسابقة ما نزلت بالكروب %s: %s", contest["chat_id"], error)
    for place, row in enumerate(rows):
        user = await people.get(row["user_id"])
        if not user or not user["is_registered"] or user["banned"]:
            continue
        won = place == 0 and row["good"] and len(rows) >= CROWD
        await points.award_capped(row["user_id"], row["good"] + (PRIZE if won else 0), "contest", A_DAY)
        if won:
            await points.bump(row["user_id"], "contests_won", "")
        await points.celebrate(bot, row["user_id"])


async def stars(chat_id: int, days: int = 7, limit: int = 3) -> list:
    """أبطال مسابقات الكروب."""
    return await db.all(
        """SELECT s.user_id, MAX(s.name) AS name, SUM(s.good) AS good, COUNT(*) AS n FROM contest_scores s
           JOIN contests c ON c.id = s.contest_id WHERE c.chat_id = ? AND c.ended_at >= ?
           GROUP BY s.user_id HAVING good > 0 ORDER BY good DESC, SUM(s.ms) LIMIT ?""",
        chat_id, clock.epoch() - days * 86400, limit)


async def tidy() -> None:
    """المسابقات القديمة (أكثر من شهرين) تنمسح."""
    await db.run("DELETE FROM contests WHERE ended_at < ?", clock.epoch() - 60 * 86400)
    await db.run("DELETE FROM contest_scores WHERE contest_id NOT IN (SELECT id FROM contests)")
