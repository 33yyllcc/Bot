"""تدريب الطالب: 🧠 أخطائي (مراجعة بمواعيد)، و⚡ امتحان سريع من بنك الأسئلة."""

import random

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from bot import library, mistakes, paused, points
from bot.handlers.exams import QUICK_A_DAY, launch
from bot.ui import HOME, back, btn, clip, count, esc, kb, show, toast

router = Router()

QUICK = 10  # أسئلة بالامتحان السريع
READ_LIMIT = 3700


# ---------------------------------------------------------------- أخطائي

@router.callback_query(F.data == "mist_menu")
async def menu(call: CallbackQuery, user) -> None:
    user_id = user["user_id"]
    await points.visit(user_id, "mistakes")
    rows = await mistakes.by_subject(user_id)
    total, due = sum(row["n"] for row in rows), sum(row["due"] for row in rows)
    fixed = await points.counted(user_id, "fixed", "")
    lines = ["🧠 <b>أخطائي</b>", "",
             "كل سؤال تغلط بيه ينحفظ هنا ويرجعلك: هسه، وبعد يومين، وبعد أسبوع. جاوبه صح 3 مرات وينشال، وتاخذ نقطة.", ""]
    if not total:
        lines.append("🎉 ماكو ولا غلط للمراجعة. حل امتحان، واللي تغلط بيه تلگاه هنا.")
    else:
        lines += [f"📌 للمراجعة هسه: <b>{count(due, 'question') if due else 'ماكو'}</b>",
                  f"⏳ مواعيدها جاية: {total - due}"]
    if fixed:
        lines.append(f"✅ صححت لحد هسه: {count(fixed, 'mistake')}")
    cells = [btn(f"📘 {clip(row['name'], 18)} ({row['due'] or row['n']})", f"mist_go_{row['code']}") for row in rows]
    start = None
    if total:
        start = btn(f"🚀 راجع هسه ({min(due, mistakes.A_TIME)})" if due else "💪 تدرب عليهن قبل الموعد", "mist_go_all")
    await show(call, "\n".join(lines), kb(
        start, *([cells[i:i + 2] for i in range(0, len(cells), 2)] if len(cells) > 1 else []),
        btn("👀 اقراهن ويه أجوبتهن", "mist_read") if total else None,
        [btn("⚡ امتحان سريع", "quick_menu"), HOME]))


@router.callback_query(F.data.regexp(r"^mist_go_(all|s\d+)$"))
async def revise(call: CallbackQuery, state: FSMContext, user) -> None:
    code = call.data.removeprefix("mist_go_")
    ids = await mistakes.pick(user["user_id"], "" if code == "all" else code)
    if not ids:
        await toast(call, "🎉 ماكو أخطاء للمراجعة", alert=True)
        await menu(call, user)
        return
    await paused.drop(user["user_id"])
    await launch(call, state, "مراجعة أخطائي", ids, kind="mistakes", again=call.data)


@router.callback_query(F.data == "mist_read")
async def read(call: CallbackQuery, user) -> None:
    rows, parts, size = await mistakes.written(user["user_id"]), [], 0
    for row in rows:
        part = f"❓ {esc(row['question_text'])}\n✅ <b>{esc(row['correct_answer'])}</b>" + (
            f"\n💡 {esc(row['why'])}" if row["why"] else "")
        if size + len(part) > READ_LIMIT:
            break
        parts.append(part)
        size += len(part) + 2
    text = "👀 <b>أخطائي وأجوبتها الصحيحة</b>\n\n" + ("\n\n".join(parts) if parts else "ماكو أخطاء هسه 🎉")
    if len(parts) < len(rows):
        text += "\n\n<i>وباقي غيرهن. راجع هذني أول.</i>"
    await show(call, text, kb(btn("🚀 راجعهن بامتحان", "mist_go_all") if parts else None, [back("mist_menu"), HOME]))


# ---------------------------------------------------------------- امتحان سريع

@router.callback_query(F.data == "quick_menu")
async def quick(call: CallbackQuery) -> None:
    await quick_screen(call)


async def quick_screen(event) -> None:
    filled = await library.filled("quizzes")
    rows = [row for row in await library.children("") if row["code"] in filled]
    if not rows:
        await show(event, "⚡ <b>امتحان سريع</b>\n\nبعدها ما نزلت أسئلة. ارجعلنا قريب.", kb(HOME))
        return
    cells = [btn(f"📘 {clip(row['name'], 20)}", f"quick_{row['code']}") for row in rows]
    await show(event, f"⚡ <b>امتحان سريع</b>\n\n{QUICK} أسئلة عشوائية من المادة اللي تختارها، تخلصهن بدقايق.\n"
                     f"⭐ نقطة لكل جواب صح (لحد {QUICK_A_DAY} باليوم)، واللي تغلط بيه ينحفظ بـ «أخطائي».\n\nأي مادة؟",
               kb(btn("🎲 من كل المواد", "quick_go_all") if len(rows) > 1 else None,
                  *[cells[i:i + 2] for i in range(0, len(cells), 2)], [btn("🧠 أخطائي", "mist_menu"), HOME]))


@router.callback_query(F.data.regexp(r"^quick_s\d+$"))
async def chapters(call: CallbackQuery, state: FSMContext, user) -> None:
    code = call.data.removeprefix("quick_")
    spot, filled = await library.place(code), await library.filled("quizzes")
    rows = [row for row in await library.children(code) if row["code"] in filled]
    if not spot or len(rows) < 2:
        await start(call, state, user, code)
        return
    cells = [btn(f"📑 {clip(row['name'], 22)}", f"quick_go_{row['code']}") for row in rows]
    await show(call, f"⚡ <b>امتحان سريع: {esc(spot.name)}</b>\n\nمن المادة كلها، أو من فصل واحد؟",
               kb(btn("🎲 المادة كلها", f"quick_go_{code}"), *[cells[i:i + 2] for i in range(0, len(cells), 2)],
                  [back("quick_menu"), HOME]))


@router.callback_query(F.data.regexp(r"^quick_go_(all|[sc]\d+)$"))
async def quick_go(call: CallbackQuery, state: FSMContext, user) -> None:
    await start(call, state, user, call.data.removeprefix("quick_go_"))


async def start(call: CallbackQuery, state: FSMContext, user, code: str) -> None:
    spot = None if code == "all" else await library.place(code)
    ids = await library.questions(code if spot else "") if spot or code == "all" else []
    if not ids:
        await toast(call, "ماكو أسئلة هنا هسه", alert=True)
        return
    await paused.drop(user["user_id"])
    name = f"امتحان سريع: {spot.name if spot else 'كل المواد'}"
    await launch(call, state, name, random.sample(ids, min(QUICK, len(ids))), kind="quick", again=f"quick_go_{code}")
