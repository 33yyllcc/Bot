"""📆 خطة المواد: يختار المادة وتاريخ امتحانها، والبوت يوزع مواضيعها على الأيام. كل يوم يأشر اللي خلصه."""

import re
from datetime import date, timedelta

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import clock, library, points, syllabus
from bot.database import db
from bot.plans import day_in, day_name, exams_of, left_text, short_day
from bot.store import store
from bot.ui import ARABIC_DIGITS, HOME, OK, RED, ask, back, bar, btn, clip, count, esc, kb, react, show, toast

router = Router()

TODAY_SHOWN, PAGE = 5, 15
ORDINALS = library.ORDINALS


class Making(StatesGroup):
    own = State()
    day = State()


@router.callback_query(F.data == "syl_menu")
async def menu(call: CallbackQuery, state: FSMContext, user) -> None:
    await state.clear()
    plans = await syllabus.of(user["user_id"])
    if not plans:
        await subjects(call)
        return
    lines = ["📆 <b>خطة المواد</b>", ""]
    for plan in plans:
        lines += [f"📘 <b>{esc(plan['name'])}</b> · {left_text(date.fromisoformat(plan['exam']))}",
                  f"     {bar(plan['done'], plan['n'])} {plan['done']} من {plan['n']}"
                  + (f" · عليك اليوم: <b>{plan['due']}</b>" if plan["due"] else " · ✅")]
    cells = [btn(f"📘 {clip(plan['name'], 18)}" + (f" ({plan['due']})" if plan["due"] else ""), f"syl_see_{plan['id']}")
             for plan in plans]
    await show(call, "\n".join(lines), kb(
        *[cells[i:i + 2] for i in range(0, len(cells), 2)],
        btn("➕ مادة ثانية", "syl_new") if len(plans) < syllabus.MAX_PLANS else None, [back("plan_menu"), HOME]))


# ---------------------------------------------------------------- خطة جديدة

@router.callback_query(F.data == "syl_new")
async def new(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await subjects(call)


async def subjects(call: CallbackQuery) -> None:
    rows = [row for row in await library.children("") if len(await library.children(row["code"])) > 1]
    cells = [btn(f"📘 {clip(row['name'], 20)}", f"syl_pick_{row['code']}") for row in rows]
    await show(call, "📆 <b>خطة المادة</b>\n\nاختار المادة وتاريخ امتحانها، وأوزعلك مواضيعها على الأيام، "
                     "وآخر أيام أخليها للمراجعة.\n"
                     "كل يوم أگولك شنو عليك، وإذا تأخرت أوزعلك الباقي من جديد.\n\nأي مادة؟",
               kb(*[cells[i:i + 2] for i in range(0, len(cells), 2)], btn("✏️ مادة ثانية", "syl_own"), back("plan_menu")))


@router.callback_query(F.data.regexp(r"^syl_pick_s\d+$"))
async def picked(call: CallbackQuery, state: FSMContext, user) -> None:
    spot = await library.place(call.data.removeprefix("syl_pick_"))
    if spot:
        await state.set_data({"name": spot.name, "code": spot.code})
        await ask_day(call, state, user["user_id"], spot.name, len(await syllabus.units_of(spot.code)))


@router.callback_query(F.data == "syl_own")
async def ask_own(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Making.own, "✏️ اكتب اسم المادة وعدد فصولها. مثال: <code>التاريخ 9</code>", "syl_new")


@router.message(Making.own, F.text)
async def got_own(message: Message, state: FSMContext, user) -> None:
    match = re.fullmatch(r"(.+?)\s+(\d{1,2})(?:\s+\S+)?", message.text.strip().translate(ARABIC_DIGITS))
    if not match or not 1 <= int(match[2]) <= 40:
        await message.answer("⚠️ اكتب الاسم وعدد الفصول: <code>التاريخ 9</code>")
        return
    await react(message, OK)
    await state.set_data({"name": clip(match[1], 40), "chapters": int(match[2])})
    await ask_day(message, state, user["user_id"], match[1], int(match[2]))


async def ask_day(event, state: FSMContext, user_id: int, name: str, units: int) -> None:
    """تاريخ الامتحان: من امتحاناته، أو يوم الوزاري، أو يكتبه."""
    known = [(f"📝 {clip(row['title'], 14)} {short_day(row['date'])}", row["date"]) for row in await exams_of(user_id)][:4]
    if (ministry := store.get("exam_date") or "") > clock.day():
        known.append((f"🎓 الوزاري {short_day(ministry)}", ministry))
    known += [(f"بعد {count(days, 'day')}", clock.day(days)) for days in (14, 30, 60, 90)][:4 if len(known) < 3 else 2]
    cells = [btn(label, f"syl_day_{day}") for day, label in {day: label for label, day in reversed(known)}.items()][::-1]
    await ask(event, state, Making.day,
              f"📆 <b>{esc(name)}</b>: {count(units, 'topic')}\n\nشوكت الامتحان؟ اختار، أو اكتب التاريخ: <code>3/1</code>",
              "syl_new", *[cells[i:i + 2] for i in range(0, len(cells), 2)])


@router.message(Making.day, F.text)
async def got_day(message: Message, state: FSMContext, user) -> None:
    day = day_in(message.text)
    if not day or day <= clock.today():
        await message.answer("⚠️ اكتب تاريخ جاي، يوم/شهر: <code>3/1</code>")
        return
    await react(message, OK)
    await make(message, state, user["user_id"], day)


@router.callback_query(Making.day, F.data.regexp(r"^syl_day_\d{4}-\d\d-\d\d$"), flags={"keep": True})
async def chose_day(call: CallbackQuery, state: FSMContext, user) -> None:
    day = date.fromisoformat(call.data.removeprefix("syl_day_"))
    if day > clock.today():
        await make(call, state, user["user_id"], day)
    else:
        await toast(call, "⚠️ اختار يوم جاي", alert=True)


async def make(event, state: FSMContext, user_id: int, exam: date) -> None:
    data = await state.get_data()
    await state.clear()
    units = await syllabus.units_of(data["code"]) if data.get("code") else [
        (f"الفصل {ORDINALS[n] if n < len(ORDINALS) else n + 1}", "") for n in range(data.get("chapters", 0))]
    if not units or exam > clock.today() + timedelta(days=400) or len(await syllabus.of(user_id)) >= syllabus.MAX_PLANS:
        await show(event, "⚠️ ما گدرت أسوي هالخطة. جرب من جديد.", kb(back("syl_menu")))
        return
    plan_id = await syllabus.create(user_id, data["name"], units, exam)
    await screen(event, user_id, plan_id, "✅ جاهزة! كل يوم العصر أذكّرك باللي عليك.")


# ---------------------------------------------------------------- الخطة

async def exam_at(code: str) -> int | None:
    """أول امتحان بمكان الموضوع، إذا أكو."""
    return next((quiz["id"] for quiz in await library.quizzes(code) if quiz["n"]), None) if code else None


async def screen(event, user_id: int, plan_id: int, note: str | None = None, effect: str | None = None) -> None:
    plan = await syllabus.one(user_id, plan_id)
    if not plan:
        await show(event, "هالخطة انحذفت.", kb([back("syl_menu"), HOME]))
        return
    exam, rows = date.fromisoformat(plan["exam"]), []
    lines = [f"📆 <b>خطة {esc(plan['name'])}</b>", "", f"📝 الامتحان: {day_name(exam)} ({left_text(exam)})",
             f"{bar(plan['done'], plan['n'])} {plan['done']} من {count(plan['n'], 'topic')}", ""]
    if plan["done"] >= plan["n"]:
        lines.append("🎉 <b>خلصت المادة كلها!</b> هسه وقت المراجعة: أخطائك وامتحان سريع.")
        rows.append([btn("🧠 أخطائي", "mist_menu"), btn("⚡ امتحان سريع", "quick_menu")])
    else:
        units = await syllabus.waiting(plan_id, TODAY_SHOWN)
        until = day_name(date.fromisoformat(units[0]["day"]))
        if plan["due"]:
            lines.append("📌 <b>عليك اليوم:</b>")
        elif await syllabus.its_turn(plan, units[0]):
            lines.append(f"📌 <b>ادرس هسه</b> (لحد {until}):")
        else:
            lines.append(f"✅ <b>خلصت شغل اليوم!</b> الجاي (لحد {until}):")
        many, alone = len(units) > 1, []
        for n, unit in enumerate(units, 1):
            lines.append(f"{n}. {esc(unit['name'])}")
            done = btn(f"✅ خلصت {n}" if many else "✅ خلصته", f"syl_ok_{plan_id}_{unit['id']}")
            if quiz := await exam_at(unit["code"]):
                rows.append([done, btn(f"✍️ امتحان {n}" if many else "✍️ امتحانه", f"st_start_{quiz}")])
            else:
                alone.append(done)
        rows += [alone[i:i + 2] for i in range(0, len(alone), 2)]
        if plan["due"] > len(units):
            lines.append(f"<i>وبعدهن {count(plan['due'] - len(units), 'topic')}</i>")
        if plan["late"]:
            lines += ["", f"⚠️ متأخر {count(plan['late'], 'topic')}. تريد أوزع الباقي من جديد؟"]
            rows.append(btn("🔄 وزّعها من جديد", f"syl_again_{plan_id}"))
        if review := syllabus.review_days(max((exam - clock.today()).days, 0)):
            lines += ["", f"<i>وآخر {count(review, 'day') if review > 1 else 'يوم'} قبل الامتحان للمراجعة.</i>"]
    if note:
        lines += ["", note]
    await show(event, "\n".join(lines), kb(
        *rows, btn("📋 الخطة كاملة", f"syl_all_{plan_id}_0"),
        [btn("🗑 احذفها", f"syl_drop_{plan_id}", RED), back("syl_menu")], HOME), effect=effect)


@router.callback_query(F.data.regexp(r"^syl_see_\d+$"))
async def see(call: CallbackQuery, user) -> None:
    await screen(call, user["user_id"], int(call.data.rsplit("_", 1)[1]))


@router.callback_query(F.data.regexp(r"^syl_ok_\d+_\d+$"))
async def finished(call: CallbackQuery, bot: Bot, user) -> None:
    plan_id, unit_id = map(int, call.data.split("_")[2:])
    plan = await syllabus.one(user["user_id"], plan_id)
    if not plan:
        await toast(call, "هالخطة انحذفت", alert=True)
        return
    fresh = (await db.run("UPDATE syllabus_units SET done = 1 WHERE id = ? AND plan_id = ? AND done = 0",
                          unit_id, plan_id)).rows
    if fresh and plan["done"] + 1 == plan["n"]:
        await screen(call, user["user_id"], plan_id, effect="party")
        if plan["n"] >= 5 and plan["made"] < clock.day():
            await points.bump(user["user_id"], "plans_done", "")
            await points.celebrate(bot, user["user_id"])
        return
    if fresh:
        await toast(call, "✅ عاشت إيدك!" if plan["due"] != 1 else "🎉 خلصت شغل اليوم!")
    await screen(call, user["user_id"], plan_id)


@router.callback_query(F.data.regexp(r"^syl_again_\d+$"))
async def respread(call: CallbackQuery, user) -> None:
    plan = await syllabus.one(user["user_id"], int(call.data.rsplit("_", 1)[1]))
    if not plan:
        await toast(call, "هالخطة انحذفت", alert=True)
    elif plan["exam"] <= clock.day():
        await toast(call, "الامتحان وصل. ركّز على أخطائك 🤍", alert=True)
    else:
        await syllabus.again(plan)
        await screen(call, user["user_id"], plan["id"], "🔄 توزعت من اليوم لحد الامتحان. كمّل عليها!")


@router.callback_query(F.data.regexp(r"^syl_all_\d+_\d+(_\d+)?$"))
async def everything(call: CallbackQuery, user) -> None:
    """الخطة كلها بأيامها. الضغط على رقم يأشره أو يرجعه."""
    plan_id, page, *unit = map(int, call.data.split("_")[2:])
    plan = await syllabus.one(user["user_id"], plan_id)
    if not plan:
        await toast(call, "هالخطة انحذفت", alert=True)
        return
    if unit:
        await db.run("UPDATE syllabus_units SET done = 1 - done WHERE id = ? AND plan_id = ?", unit[0], plan_id)
    rows = await db.all("SELECT * FROM syllabus_units WHERE plan_id = ? ORDER BY id LIMIT ? OFFSET ?",
                        plan_id, PAGE + 1, page * PAGE)
    lines = [f"📋 <b>خطة {esc(plan['name'])}</b>", ""]
    for n, row in enumerate(rows[:PAGE], page * PAGE + 1):
        mark = "✅" if row["done"] else "⚠️" if row["day"] < clock.day() else "▫️"
        lines.append(f"{mark} <b>{n}.</b> {esc(clip(row['name'], 70))} · {short_day(row['day'])}")
    lines += ["", "<i>اضغط رقم الموضوع حتى تأشره، أو ترجعه.</i>"]
    cells = [btn(f"{'✅ ' if row['done'] else ''}{n}", f"syl_all_{plan_id}_{page}_{row['id']}")
             for n, row in enumerate(rows[:PAGE], page * PAGE + 1)]
    await show(call, "\n".join(lines), kb(
        *[cells[i:i + 5] for i in range(0, len(cells), 5)],
        [btn("➡️ قبلها", f"syl_all_{plan_id}_{page - 1}") if page else None,
         btn("بعدها ⬅️", f"syl_all_{plan_id}_{page + 1}") if len(rows) > PAGE else None],
        [back(f"syl_see_{plan_id}"), HOME]))


@router.callback_query(F.data.regexp(r"^syl_drop_\d+(_yes)?$"))
async def drop(call: CallbackQuery, state: FSMContext, user) -> None:
    plan_id = int(call.data.split("_")[2])
    plan = await syllabus.one(user["user_id"], plan_id)
    if plan and not call.data.endswith("yes"):
        await show(call, f"🗑 <b>تحذف خطة {esc(plan['name'])}؟</b>",
                   kb([btn("⬅️ لا", f"syl_see_{plan_id}"), btn("إي، احذفها", f"syl_drop_{plan_id}_yes", RED)]))
        return
    if plan:
        await syllabus.drop(user["user_id"], plan_id)
        await toast(call, "🗑 انحذفت الخطة")
    await menu(call, state, user)
