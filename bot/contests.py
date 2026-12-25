"""مسابقة الأسئلة بالكروب: أسئلة من بنك البوت تنزل وحدة ورا وحدة، والأكثر صح يفوز، وإذا تعادلوا الأسرع.

كل سؤال استطلاع (كويز) من تليگرام نفسه، فالناس تجاوب من الكروب بدون ما تفتح البوت.
من تخلص: تنمسح كل رسايلها (البداية والأسئلة)، وتبقى النتيجة بس.
المسابقة كلها محفوظة: إذا البوت انعاد تشغيله وسطها، تكمل من مكانها.
"""

import contextlib
import logging
import random
import re

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InputPollOption, User

from bot import chat_words, chats, clock, library, mistakes, people, points
from bot.broadcaster import in_background, turn
from bot.database import db
from bot.kept import kept
from bot.ui import LINE, RED, btn, clip, count, esc, kb, link, nick, rtl

log = logging.getLogger(__name__)

QUESTIONS, FEWEST = 10, 3
OPEN = 30  # ثواني لكل سؤال
GAP = 4  # بين سؤالين: الكل يقرا الجواب
START_IN = 8
SILENT = 3  # أسئلة ورا بعض محد جاوبها: كافي
LATE = 10 * 60  # البوت چان طافي كل هالوقت: المسابقة القديمة ما ترجع
AGAIN = 2 * 60  # بين مسابقتين، إذا اللي طلبها مو أدمن
A_DAY = 10  # نقاط المسابقات باليوم
PRIZE, CROWD = 3, 3  # هدية الأول إذا لعبوا 3 أو أكثر
SHOWN = 10
POLL_LIMIT = 300  # حروف سؤال الاستطلاع عند تليگرام
MEDALS = ("🥇", "🥈", "🥉")
NO_POLLS = ("⚠️ ما گدرت أنزل الأسئلة: هالكروب مانع الاستطلاعات.\n"
            "سوّوا البوت أدمن، أو فعّلوا «الاستطلاعات» من صلاحيات الأعضاء.")
_busy: set[int] = set()


async def running(chat_id: int):
    return await db.one("SELECT * FROM contests WHERE chat_id = ? AND ended_at IS NULL", chat_id)


async def last(chat_id: int):
    return await db.one("SELECT * FROM contests WHERE chat_id = ? ORDER BY id DESC LIMIT 1", chat_id)


async def subjects() -> list[dict]:
    """المواد اللي بيها أسئلة تنزل بالكروب، وياها كم سؤال."""
    async def make() -> list[dict]:
        rows = [{"code": row["code"], "name": row["name"], "ids": await library.questions(row["code"], for_poll=True)}
                for row in await library.children("")]
        return [row for row in rows if len(row["ids"]) >= FEWEST]

    return await kept("contest:subjects", make)


async def find(topic: str) -> str | None:
    """المكان من اسمه بالكروب: «كيمياء» تلگي «🧪 الكيمياء»، و«قواعد» تلگي كل فصول القواعد («c1,c2»)."""
    wanted = chat_words.plain(topic).removeprefix("ال")
    places = await library.children("")
    for row in places:
        if wanted in chat_words.plain(row["name"]):
            return row["code"]
    for row in places:
        inside = [one["code"] for one in await library.children(row["code"])
                  if chat_words.plain(one["name"]).removeprefix("ال").startswith(wanted)]
        if inside:
            return ",".join(inside)
    return None


async def draw(code: str, limit: int) -> list[int]:
    """الأسئلة بالقرعة. من كل المواد: بالتساوي، حتى المادة اللي أسئلتها أكثر ما تاكل الباقي."""
    if code:
        ids = [one for part in code.split(",") for one in await library.questions(part, for_poll=True)]
        return random.sample(ids, min(limit, len(ids)))
    piles = [random.sample(row["ids"], min(limit, len(row["ids"]))) for row in await subjects()]
    random.shuffle(piles)
    chosen = [pile[turn] for turn in range(limit) for pile in piles if turn < len(pile)][:limit]
    random.shuffle(chosen)
    return chosen


async def open_one(chat_id: int, thread_id: int | None, by: int | None, code: str, limit: int = QUESTIONS) -> int | None:
    """مسابقة جديدة. None: ماكو أسئلة تكفي، أو أكو وحدة شغّالة (اثنين كتبوها بنفس اللحظة)."""
    chosen = await draw(code, limit)
    if len(chosen) < FEWEST:
        return None
    async with db.tx():
        if await running(chat_id):
            return None
        return (await db.run(
            "INSERT INTO contests (chat_id, thread_id, code, by_id, questions, next_at) VALUES (?, ?, ?, ?, ?, ?)",
            chat_id, thread_id, code, by, ",".join(map(str, chosen)), clock.epoch() + START_IN)).id


async def name_of(contest) -> str:
    first, *more = contest["code"].split(",")
    spot = await library.place(first) if first else None
    if not spot:
        return "مسابقة كل المواد"
    return f"مسابقة {re.split(r'[:0-9]', spot.name)[0].strip() if more else spot.name}"


async def subject_of(question) -> str | None:
    return await db.value(
        """SELECT s.name FROM quizzes z LEFT JOIN topics t ON t.id = z.topic_id
           LEFT JOIN chapters c ON c.id = COALESCE(z.chapter_id, t.chapter_id)
           JOIN subjects s ON s.id = COALESCE(z.subject_id, c.subject_id) WHERE z.id = ?""", question["quiz_id"])


async def announce(bot: Bot, contest_id: int) -> bool:
    """رسالة البداية. False: البوت ممنوع من الكتابة هنا."""
    contest = await db.one("SELECT * FROM contests WHERE id = ?", contest_id)
    total = len(contest["questions"].split(","))
    text = rtl("\n".join([
        f"🧠 <b>{esc(await name_of(contest))}!</b>", LINE,
        f"❓ الأسئلة: <b>{total}</b>", f"⏱ لكل سؤال: <b>{OPEN} ثانية</b>",
        "🏆 الأكثر صح يفوز، وإذا تعادلتوا الأسرع", LINE,
        "🔥 أول سؤال بعد ثواني… جهزوا نفسكم!"]))
    try:
        sent = await bot.send_message(contest["chat_id"], text, message_thread_id=contest["thread_id"],
                                      reply_markup=kb(btn("✋ وقف المسابقة", "rq_stop", RED)))
    except TelegramAPIError as error:
        log.warning("المسابقة ما بدت بالكروب %s: %s", contest["chat_id"], error)
        await _close(contest_id)
        return False
    await _litter(contest_id, sent.message_id)
    return True


async def _litter(contest_id: int, message_id: int) -> None:
    """رسالة تنمسح من تخلص المسابقة."""
    await db.run("UPDATE contests SET litter = COALESCE(litter, '') || ? || ',' WHERE id = ?", str(message_id), contest_id)


async def _sweep(bot: Bot, contest_id: int) -> None:
    contest = await db.one("SELECT chat_id, litter FROM contests WHERE id = ?", contest_id)
    ids = [int(one) for one in (contest["litter"] or "").split(",") if one]
    for start in range(0, len(ids), 100):
        try:
            await turn()
            await bot.delete_messages(contest["chat_id"], ids[start:start + 100])
        except TelegramAPIError as error:
            log.warning("رسايل المسابقة ما انمسحت من الكروب %s: %s", contest["chat_id"], error)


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
    head = f"[{number + 1}/{len(ids)}] "
    if not contest["code"] and (subject := await subject_of(row)):  # من كل المواد: يبين السؤال من يا مادة
        named = f"{head}📘 {clip(subject, 30)}\n"
        head = named if len(named) + len(row["question_text"]) <= POLL_LIMIT else head
    why = row["why"] if row["why"] and len(row["why"]) <= library.POLL_WHY else None
    try:
        await turn()
        sent = await bot.send_poll(
            contest["chat_id"], head + row["question_text"],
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
        await _sweep(bot, contest["id"])
        return
    except TelegramAPIError as error:  # النت: نعيد بعد شوية
        log.warning("سؤال المسابقة تأخر: %s", error)
        return
    await db.run(
        """UPDATE contests SET n = n + 1, poll_id = ?, message_id = ?, right_option = ?, sent_ms = ?, next_at = ?,
           silent = ?, answers = 0 WHERE id = ?""",
        sent.poll.id, sent.message_id, right, clock.millis(), clock.epoch() + OPEN + GAP, silent, contest["id"])
    await _litter(contest["id"], sent.message_id)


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
        lines = [f"😴 <b>خلصت {title}</b>", LINE, "محد جاوب. ارجعوا إلها أي وقت: اكتبوا «<b>مسابقة</b>»."]
    else:
        good, tried = sum(row["good"] for row in rows), sum(row["good"] + row["bad"] for row in rows)
        lines = [f"🏁 <b>خلصت {title}!</b>", LINE,
                 f"❓ الأسئلة: <b>{asked}</b>", f"👥 اللاعبين: <b>{len(rows)}</b>",
                 f"🎯 نسبة الصح: <b>{round(100 * good / max(tried, 1))}%</b>", LINE]
        if len(rows) > 1 and rows[0]["good"]:
            lines.append(f"👑 الفائز: <b>{nick(rows[0]['name'])}</b>. ألف مبروك!")
        places = []
        for n, row in enumerate(rows[:SHOWN]):
            medal = MEDALS[n] if n < 3 and row["good"] else f"{n + 1}."
            speed = f" · ⚡ {row['ms'] / row['good'] / 1000:.1f} ثا" if row["good"] else ""
            places.append(f"{medal} <b>{nick(row['name'])}</b> · ✅ {row['good']} · ❌ {row['bad']}{speed}")
        if len(rows) > SHOWN:
            places.append(f"<i>ولعب وياهم {count(len(rows) - SHOWN, 'student')}</i>")
        lines += [f"<blockquote>{chr(10).join(places)}</blockquote>", "<i>✅ صح · ❌ غلط · ⚡ معدل سرعة الجواب</i>", LINE,
                  "⭐ المسجل بالبوت ياخذ نقطة لكل جوابين صح، وأسئلته الغلط تنتظره بـ «🧠 أخطائي»."]
    alone = link("⚡ تدرب وحدك", f"https://t.me/{(await bot.me()).username}?start=m_quick")
    try:
        await turn()
        await bot.send_message(contest["chat_id"], rtl("\n".join(lines)), message_thread_id=contest["thread_id"],
                               reply_markup=kb([btn("🔁 نفس المادة", "rq_same"), btn("🧠 مادة ثانية", "rq_new")],
                                               btn("🚀 سشن دراسي", "rc_new"), alone))
    except TelegramAPIError as error:
        log.warning("نتيجة المسابقة ما نزلت بالكروب %s: %s", contest["chat_id"], error)
    await _sweep(bot, contest_id)
    for place, row in enumerate(rows):
        user = await people.get(row["user_id"])
        if not user or not user["is_registered"] or user["banned"]:
            continue
        won = place == 0 and row["good"] and len(rows) >= CROWD
        await points.award_capped(row["user_id"], row["good"] // points.PAIR + (PRIZE if won else 0), "contest", A_DAY)
        if won:
            await points.bump(row["user_id"], "contests_won", "")
        await points.celebrate(bot, row["user_id"])


async def stars(chat_id: int, days: int = 7, limit: int = 5) -> list:
    """أبطال مسابقات الكروب."""
    return await db.all(
        """SELECT s.user_id, MAX(s.name) AS name, SUM(s.good) AS good, SUM(s.bad) AS bad, COUNT(*) AS n
           FROM contest_scores s
           JOIN contests c ON c.id = s.contest_id WHERE c.chat_id = ? AND c.ended_at >= ?
           GROUP BY s.user_id HAVING good > 0 ORDER BY good DESC, SUM(s.ms) LIMIT ?""",
        chat_id, clock.epoch() - days * 86400, limit)


async def tidy() -> None:
    """المسابقات القديمة (أكثر من شهرين) تنمسح."""
    await db.run("DELETE FROM contests WHERE ended_at < ?", clock.epoch() - 60 * 86400)
    await db.run("DELETE FROM contest_scores WHERE contest_id NOT IN (SELECT id FROM contests)")
