"""لوحة الأوائل: الكل، هالأسبوع، والمجموعات. بس اللي موافق يبين، وبأول اسمين."""

from aiogram import F, Router
from aiogram.types import CallbackQuery

from bot import contests, invites, mistakes, points, rooms
from bot.handlers.exams import QUICK_A_DAY
from bot.ranking import my_place, places, ranking
from bot.store import store
from bot.ui import HOME, LINE, back, btn, count, kb, rtl, show

router = Router()

@router.callback_query(F.data.regexp(r"^leaderboard(_week|_month|_groups|_invites)?$"))
async def board(call: CallbackQuery, user) -> None:
    await points.visit(user["user_id"], "board")
    kind = call.data.partition("_")[2] or "all"
    titles = {"all": "أوائل العراق", "week": "أوائل هالأسبوع", "month": "أوائل هالشهر",
              "groups": "أقوى المجموعات", "invites": "أكثر الداعين"}
    rows = await ranking(kind)
    lines = [f"🏆 <b>{titles[kind]}</b> 🇮🇶", "", *places(kind, rows, user["user_id"])]
    if not rows:
        lines.append("المراكز كلها فارغة. تكون أول واحد؟")
    lines += ["", await my_place(kind, user)]
    tabs = [("all", "الكل"), ("week", "الأسبوع"), ("month", "الشهر"), ("groups", "المجموعات"), ("invites", "الداعين")]
    cells = [btn(f"• {name} •" if key == kind else name, "leaderboard" + ("" if key == "all" else f"_{key}"))
             for key, name in tabs]
    action = (btn("🎁 ادعُ ربعك", "invite_menu") if kind == "invites"
              else btn("🤝 مجموعتي", "group_menu") if kind == "groups" else btn("📝 أجمع نقاط", "exams_menu"))
    await show(call, rtl("\n".join(lines)), kb(cells[:2], action, cells[2:4], [cells[4], btn("👥 توب السشنات", "rooms_top")],
                                               btn("ℹ️ شلون أجمع نقاط؟", "points_how"), HOME))


@router.callback_query(F.data == "points_how")
async def how(call: CallbackQuery, user) -> None:
    """كل مصدر نقاط وحده باليوم، والألقاب كلها: الطالب يعرف وين واصل وشنو يحتاج."""
    total, each = user["total_points"] or 0, store.get("room_points", rooms.BONUS_POINTS)
    ways = [
        f"⏱ الدراسة: نقطة كل {points.STUDY_MINUTES_PER_POINT} دقيقة · حدها {points.STUDY_POINTS_A_DAY}",
        f"👥 تكمل سشن جماعي: {count(each, 'point')} كل {rooms.BONUS_EVERY} دقيقة + نقاط التير · "
        f"حدها {rooms.BONUS_A_DAY}" if each else None,
        f"✍️ امتحان لأول مرة: نقطة لكل جوابين صح · حدها {points.EXAM_POINTS_A_DAY}",
        f"⚡ امتحان سريع: نقطة لكل جوابين صح · حدها {QUICK_A_DAY}",
        f"🧠 مسابقة الكروب: نقطة لكل جوابين صح، والفائز +{contests.PRIZE} · حدها {contests.A_DAY}",
        f"⭐ تحدي اليوم: +{points.DAILY_POINTS}",
        f"🎯 هدف اليوم: +{points.GOAL_POINTS}",
        f"🩹 تصحيح غلطة: +1 · حدها {mistakes.A_DAY}",
        f"🎁 صديق يسجل من رابطك: +{invites.INVITER_POINTS} · لأول {invites.PAID_A_DAY} باليوم"]
    titles = [f"{'✅' if total >= need else '🔒'} {name} · {need:,}" for need, name in points.TITLES]
    title, following = points.title_of(total)
    left = f"باقيلك <b>{count(following - total, 'point')}</b> للّقب الجاي." if following else "وصلت لأعلى لقب بالبوت 🔱"
    await show(call, "\n".join(["ℹ️ <b>شلون تجمع نقاط؟</b>", "<i>الحد = أعلى شي باليوم</i>", LINE,
                                *[way for way in ways if way], LINE, "🎖 <b>الألقاب</b>", *titles, LINE,
                                f"إنت هسه: <b>{title}</b> · {count(total, 'point')}", left]),
               kb(btn("👥 السشنات الجماعية", "rooms_menu"), back("leaderboard", "🏆 الأوائل"), HOME))
