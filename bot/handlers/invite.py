"""ادعُ ربعك: رابط الطالب، شكد دعا، هديته الجاية، توب الدعوات، وتحدي صديق بامتحان أو بسؤال اليوم."""

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery

from bot import invites, people
from bot.database import db
from bot.ranking import my_place, places, ranking
from bot.ui import HOME, LINE, bar, btn, count, esc, kb, link, notify, rtl, short_name, show

router = Router()


@router.callback_query(F.data == "invite_menu")
async def menu(call: CallbackQuery, bot: Bot, user) -> None:
    user_id = user["user_id"]
    done = await invites.total(user_id)
    earned = await db.value("SELECT SUM(amount) FROM points_log WHERE user_id = ? AND reason = 'invite'",
                            user_id, default=0)
    url = await invites.link(bot, user_id)
    lines = ["🎁 <b>ادعُ ربعك واكسب</b>", "",
             f"كل صديق يسجل من رابطك: إلك <b>+{count(invites.INVITER_POINTS, 'point')}</b>، "
             f"وإله <b>+{count(invites.NEWCOMER_POINTS, 'point')}</b> هدية بداية.",
             f"<i>النقاط لأول {invites.PAID_A_DAY} باليوم، والباقي ينحسبون بالعدد والهدايا.</i>", "",
             f"👥 إنت داعي: <b>{count(done, 'student') if done else 'ولا واحد بعد'}</b>"
             + (f"   ⭐ كسبت: <b>{count(earned, 'point')}</b>" if earned else "")]
    if coming := invites.next_gift(done):
        lines += [f"🎯 الهدية الجاية عند {coming[0]}: {coming[1]}", bar(done, coming[0])]
    else:
        lines.append("👑 أخذت كل هدايا الدعوات. إنت صانع جيل!")
    top = places("invites", await ranking("invites"), user_id)
    lines += ["", "🔗 رابطك (اضغط عليه ينسخ):", f"<code>{url}</code>",
              LINE, "🏆 <b>توب الدعوات</b>", *(top or ["المراكز كلها فارغة. تكون أول واحد؟"])]
    if done:
        lines += ["", await my_place("invites", user)]
    await show(call, rtl("\n".join(lines)), kb(
        link("📤 دز الدعوة لربعك", invites.share(url, invites.INVITE_TEXT)),
        [btn("🔄 حدّث التوب", "invite_menu"), btn("🤝 ربعي", "partner_menu")], HOME))


def dare_key(quiz_id: int) -> str:
    return f"dare:{quiz_id}"


async def best(user_id: int, quiz_id: int):
    return await db.one(
        """SELECT score, total_questions AS total FROM scores_history WHERE user_id = ? AND target_id = ?
           AND finished = 1 AND total_questions > 0 ORDER BY score * 1.0 / total_questions DESC LIMIT 1""",
        user_id, quiz_id)


async def open_dare(bot: Bot, user_id: int, code: str) -> None:
    """فتح رابط «تحدَّ صديقك»: يشوف درجة صاحبه، وإذا قبل نتذكر التحدي لحد ما يخلص الامتحان."""
    quiz_text, _, ref = code.partition("_")
    host_id = await invites.user_of(ref)
    quiz = quiz_text.isdigit() and await db.one("SELECT * FROM quizzes WHERE id = ?", int(quiz_text))
    host = host_id and await people.get(host_id)
    if not quiz or not host or not host["is_registered"] or host_id == user_id:
        return
    score = await best(host_id, quiz["id"])
    await db.run("""INSERT INTO counters (user_id, key, day, n) VALUES (?, ?, '', ?)
                    ON CONFLICT(user_id, key, day) DO UPDATE SET n = excluded.n""", user_id, dare_key(quiz["id"]), host_id)
    name = esc(short_name(host["full_name"]))
    result = f"هو جاب <b>{score['score']} من {score['total']}</b>. تگدر تغلبه؟" if score else "منو يجيب أعلى؟"
    await notify(bot, user_id, f"⚔️ <b>{name} يتحداك!</b>\n\n✍️ {esc(quiz['name'])}\n{result}",
                 kb(btn("🚀 أقبل التحدي", f"st_start_{quiz['id']}"), HOME))


async def close_dare(bot: Bot, user, quiz, score: int, total: int) -> str | None:
    """خلص الامتحان اللي انتحدى بي: سطر النتيجة إله، وخبر لصاحب التحدي."""
    key = dare_key(quiz["id"])
    host_id = await db.value("SELECT n FROM counters WHERE user_id = ? AND key = ? AND day = ''", user["user_id"], key)
    if not host_id:
        return None
    await db.run("DELETE FROM counters WHERE user_id = ? AND key = ? AND day = ''", user["user_id"], key)
    host, theirs = await people.get(host_id), await best(host_id, quiz["id"])
    if not host or not theirs:
        return None
    mine, other = score / total, theirs["score"] / theirs["total"]
    me, them = esc(short_name(user["full_name"])), esc(short_name(host["full_name"]))
    verdict = "تعادل 🤝" if mine == other else "غلبته 🏆" if mine > other else "هالمرة غلبك 😅"
    back = "تعادلتوا 🤝" if mine == other else "وغلبك 😅 ردها عليه!" if mine > other else "وإنت الفايز 🏆"
    await notify(bot, host_id, f"⚔️ <b>{me}</b> قبل تحديك بـ «{esc(quiz['name'])}»\n\n"
                               f"هو: <b>{score} من {total}</b>   إنت: <b>{theirs['score']} من {theirs['total']}</b>\n{back}",
                 kb(btn("🔄 أعيد الامتحان", f"st_start_{quiz['id']}"), HOME))
    return f"⚔️ تحدي {them}: هو {theirs['score']} من {theirs['total']}، {verdict}"


async def open_daily(bot: Bot, user_id: int, ref: str) -> None:
    host = (host_id := await invites.user_of(ref)) and await people.get(host_id)
    if host and host["is_registered"] and host_id != user_id:
        await notify(bot, user_id, f"⭐ <b>{esc(short_name(host['full_name']))}</b> يتحداك بسؤال اليوم. تعرف جوابه؟",
                     kb(btn("⭐ افتح التحدي", "daily_open")))
