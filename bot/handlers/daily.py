"""تحدي اليوم: سؤال من الإدارة، جواب واحد لكل طالب، ونقطتين للصح."""

import random
from datetime import UTC, datetime

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery

from bot import clock, invites, points
from bot.database import db
from bot.kept import kept
from bot.ui import BLUE, HOME, LINE, btn, count, esc, fixed, kb, link, show, toast

router = Router()
LETTERS = ("أ", "ب", "ج", "د")


def options_for(question, user_id: int) -> list[str]:
    """ترتيب مختلف لكل طالب، بس ثابت إله حتى لو فتح السؤال مرتين."""
    options = [option for option in dict.fromkeys(
        (question["correct"], question["w1"], question["w2"], question["w3"])) if option]
    random.Random(f"{user_id}:{question['id']}").shuffle(options)
    return options


async def results(question_id: int):
    """(كم جاوب، كم صح). من يصيرون هواية تنحسب كل 20 ثانية: وقت الإذاعة آلاف يجاوبون سوا."""
    def count_all(where=db):
        return where.one("SELECT COUNT(*) AS everyone, SUM(is_correct) AS good FROM daily_answers_log WHERE q_id = ?",
                         question_id)

    stats = await kept(f"daily:{question_id}", lambda: count_all(db.slow), 20)
    return stats if stats["everyone"] >= 500 else await count_all()


@router.callback_query(F.data == "daily_open")
async def latest(call: CallbackQuery, user) -> None:
    await points.visit(user["user_id"], "daily")
    question = await db.one("SELECT * FROM daily_challenge ORDER BY id DESC LIMIT 1")
    if not question:
        await show(call, "⭐ <b>تحدي اليوم</b>\n\nماكو تحدي هسه. شغّل التنبيهات حتى يوصلك أول ما ينزل.", kb(HOME))
        return
    await display(call, question, user)


@router.callback_query(F.data.regexp(r"^solve_daily_\d+$"))
async def chosen(call: CallbackQuery, user) -> None:
    question = await db.one("SELECT * FROM daily_challenge WHERE id = ?", int(call.data.rsplit("_", 1)[1]))
    if not question:
        await toast(call, "هالتحدي انحذف", alert=True)
        return
    await display(call, question, user)


async def display(call: CallbackQuery, question, user, effect: str | None = None) -> None:
    options = options_for(question, user["user_id"])
    text = f"⭐ <b>تحدي اليوم</b>\n\n{esc(question['q_text'])}\n\n"
    given = await db.one("SELECT * FROM daily_answers_log WHERE user_id = ? AND q_id = ?",
                         user["user_id"], question["id"])
    if given is None:
        text += "\n".join(f"<b>{LETTERS[i]})</b> {esc(option)}" for i, option in enumerate(options))
        await show(call, text, kb(
            [fixed(btn(LETTERS[i], f"day_{question['id']}_{i}"), BLUE) for i in range(len(options))], HOME),
            photo=question["photo"])
        return
    stats = await results(question["id"])
    text += f"✅ الجواب: <b>{esc(question['correct'])}</b>\n{LINE}\n"
    text += "🎉 <b>جاوبت صح!</b>" if given["is_correct"] else "💡 <b>هالمرة ما زبطت، والجاية إلك.</b>"
    if question["why"]:
        text += f"\n💡 {esc(question['why'])}\n"
    text += f"\n👥 جاوبه {count(stats['everyone'], 'student')}، والصح {round(100 * stats['good'] / stats['everyone'])}%"
    url = await invites.link(call.bot, user["user_id"], "d")
    dare = link("📤 تحدَّ ربعك بسؤال اليوم", invites.share(url, "سؤال اليوم بجنطة السادس الاعدادي ⭐ تعرف جوابه؟"))
    await show(call, text, kb(dare, [btn("🏆 الأوائل", "leaderboard"), HOME]), stay=True, effect=effect,
               photo=question["photo"] if effect else None)


@router.callback_query(F.data.regexp(r"^day_\d+_\d$"))
async def answer(call: CallbackQuery, bot: Bot, user) -> None:
    _, question_id, choice = call.data.split("_")
    question = await db.one("SELECT * FROM daily_challenge WHERE id = ?", int(question_id))
    options = options_for(question, user["user_id"]) if question else []
    if int(choice) >= len(options):
        return
    good = options[int(choice)] == question["correct"]
    async with db.tx():
        saved = await db.run("INSERT OR IGNORE INTO daily_answers_log (user_id, q_id, is_correct) VALUES (?, ?, ?)",
                             user["user_id"], question["id"], int(good))
        if saved.rows and good:
            await points.award(user["user_id"], points.DAILY_POINTS, "daily")
    if not saved.rows:
        await toast(call, "جاوبت هالتحدي قبل")
    elif good:
        await toast(call, f"✅ صح! +{count(points.DAILY_POINTS, 'point')}")
    await display(call, question, user, "party" if saved.rows and good else None)
    if saved.rows:
        published = datetime.fromisoformat(str(question["created_at"])).replace(tzinfo=UTC)
        quick = good and (clock.now() - published).total_seconds() <= 60
        await points.celebrate(bot, user["user_id"], *(["a22"] if quick else []))
