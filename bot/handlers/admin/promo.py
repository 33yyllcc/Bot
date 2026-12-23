"""التمويل: قناة تصير اشتراك إجباري لحد ما يشتركون بيها عدد محدد من البوت، وبعدها تنشال وحدها."""

import re
import time

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import clock, membership
from bot.database import db
from bot.handlers.admin.setup import reach, target_of
from bot.ui import RED, ask, back, btn, clip, esc, kb, number_in, show, toast, web_link

router = Router()

GOALS = (500, 1000, 2500, 5000, 10_000, 15_000, 20_000, 30_000, 50_000)
RANGE = (1, 1_000_000)
HOW = ("1️⃣ خلي البوت <b>أدمن</b> بالقناة اللي تريد تمولها.\n"
       "2️⃣ دز معرفها (مثل <code>@mychannel</code>)، أو وجّه أي منشور منها لهنا.")


class Promo(StatesGroup):
    channel = State()
    url = State()
    goal = State()
    change = State()


def goal_in(text: str) -> int | None:
    """عدد التمويل مثل ما ينكتب: 50000، ٥٠٬٠٠٠، 50k، 50 ألف."""
    text = re.sub(r"[\s,،٬.]", "", text.lower())
    short = re.fullmatch(r"(\d+)(k|ك|ألف|الف|آلاف|الاف)", text)
    if short:
        thousands = number_in(short[1], 1, RANGE[1] // 1000)
        return thousands * 1000 if thousands else None
    return number_in(text, *RANGE)


def since(epoch: int) -> str:
    return membership.took(max(clock.epoch() - (epoch or clock.epoch()), 0))


@router.callback_query(F.data == "promo_menu")
async def menu(call: CallbackQuery) -> None:
    rows = await membership.promos()
    past = await db.value("SELECT COUNT(*) FROM promos")
    lines = ["💰 <b>التمويل</b>", "",
             "تختار قناة وعدد. القناة تصير اشتراك إجباري للطلاب، وأول ما يشتركون بيها هالعدد <b>من البوت</b> "
             "توگف وحدها ويوصلك خبر.", ""]
    for row in rows:
        lines += [f"📢 <b>{esc(row['title'] or row['channel_id'])}</b>", membership.promo_line(row),
                  f"<i>بدت قبل {since(row['started_at'])}</i>", ""]
    if not rows:
        lines.append("ماكو تمويل شغّال هسه.")
    await show(call, "\n".join(lines).strip(), kb(
        *[btn(f"📢 {row['title'] or row['channel_id']}", f"promo_open_{row['n']}") for row in rows],
        btn("➕ تمويل جديد", "promo_new"),
        [btn("🔄 حدّث", "promo_menu") if rows else None, btn(f"📜 السابقة ({past})", "promo_past") if past else None],
        back("owner_panel")))


@router.callback_query(F.data == "promo_new")
async def new(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Promo.channel, f"💰 <b>تمويل جديد</b> (1 من 2)\n\n{HOW}", "promo_menu")


def _taken(row) -> str | None:
    if not row:
        return None
    return ("⚠️ هالقناة عليها تمويل شغّال. وگفه أول أو غيّر عدده." if row["goal"] else
            "⚠️ هالقناة اشتراك إجباري دائم أصلاً. احذفها من ⚙️ الإعدادات ← 📢 القنوات إذا تريد تمولها بعدد.")


async def _ask_goal(event, state: FSMContext, channel_id: str, url: str, title: str | None) -> None:
    await state.set_data({"channel": channel_id, "url": url, "title": clip(title or "القناة", 50)})
    cells = [btn(f"{goal:,}", f"promo_goal_{goal}") for goal in GOALS]
    students = await db.value("SELECT COUNT(*) FROM users WHERE is_registered = 1 AND is_blocked = 0")
    await ask(event, state, Promo.goal,
              f"💰 <b>{esc(title or 'القناة')}</b> (2 من 2)\n\nكم مشترك تريد توصللها من البوت؟\n"
              "اختار عدد، أو اكتب الرقم اللي تريده (مثل 50000 أو 50k).\n\n"
              f"<i>طلاب البوت هسه: {students:,}. العدد الأكبر منهم يكمل ويه الطلاب الجدد.</i>",
              "promo_menu", *[cells[i:i + 3] for i in range(0, len(cells), 3)])


async def _found(event, state: FSMContext, bot: Bot, target) -> None:
    answer = event.message.answer if isinstance(event, CallbackQuery) else event.answer
    found = await reach(bot, target)
    if isinstance(found, str):
        await answer(found)
        return
    chat, link = found
    if problem := _taken(await membership.channel_of(chat)):
        await state.clear()
        await answer(problem, reply_markup=kb(back("promo_menu", "💰 التمويل")))
        return
    if not link:
        await state.set_data({"channel": str(chat.id), "title": chat.title})
        await ask(event, state, Promo.url, "🔗 القناة خاصة. دز رابط الدعوة مالتها.", "promo_menu")
        return
    await _ask_goal(event, state, str(chat.id), link, chat.title)


@router.message(Promo.channel)
async def got_channel(message: Message, state: FSMContext, bot: Bot) -> None:
    target = target_of(message)
    if target is None:
        await message.answer("⚠️ دز معرف القناة مثل <code>@mychannel</code>، أو وجّه منشور منها.")
        return
    await _found(message, state, bot, target)


@router.callback_query(F.data.regexp(r"^promo_pick_-?\d+$"))
async def picked(call: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    """من رسالة «صرت أدمن بقناة»: يموّلها مباشرة."""
    await _found(call, state, bot, int(call.data[11:]))


@router.message(Promo.url, F.text)
async def got_url(message: Message, state: FSMContext) -> None:
    url, data = web_link(message.text), await state.get_data()
    if not url or "t.me/" not in url:
        await message.answer("⚠️ دز رابط دعوة تليگرام، مثال: <code>https://t.me/+AbCdEf</code>")
        return
    await _ask_goal(message, state, data["channel"], url, data["title"])


async def _confirm(event, state: FSMContext, goal: int) -> None:
    data = await state.get_data()
    await state.update_data(goal=goal)
    await show(event, f"💰 <b>تبدي التمويل؟</b>\n\n📢 القناة: <b>{esc(data['title'])}</b>\n"
                      f"🎯 العدد: <b>{goal:,}</b> مشترك\n\n"
                      "من تبدي، كل طالب لازم يشترك بيها حتى يكمل بالبوت. ينحسب اللي البوت طلب منه واشترك، "
                      "ومرة وحدة حتى لو طلع ورجع.\nأول ما يوصل العدد توگف وحدها.",
               kb(btn("🚀 ابدي التمويل", "promo_start"), back("promo_menu", "✖️ إلغاء")))


@router.callback_query(Promo.goal, F.data.regexp(r"^promo_goal_\d+$"), flags={"keep": True})
async def goal_button(call: CallbackQuery, state: FSMContext) -> None:
    goal = int(call.data[11:])
    if goal in GOALS:
        await _confirm(call, state, goal)


@router.message(Promo.goal, F.text)
async def goal_typed(message: Message, state: FSMContext) -> None:
    goal = goal_in(message.text)
    if goal is None:
        await message.answer(f"⚠️ اكتب رقم من {RANGE[0]} إلى {RANGE[1]:,}.")
        return
    await _confirm(message, state, goal)


@router.callback_query(Promo.goal, F.data == "promo_start", flags={"keep": True})
async def start(call: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    if not data.get("goal") or await db.value("SELECT 1 FROM channels WHERE channel_id = ?", data["channel"]):
        await menu(call)
        return
    await membership.start_promo(data["channel"], data["url"], data["title"], data["goal"], call.from_user.id)
    await toast(call, "🚀 بدا التمويل!")
    await menu(call)


async def _row(call: CallbackQuery):
    return await db.one("SELECT rowid AS n, * FROM channels WHERE rowid = ? AND goal > 0", int(call.data.rsplit("_", 1)[1]))


@router.callback_query(F.data.regexp(r"^promo_open_\d+$"))
async def one(call: CallbackQuery, bot: Bot) -> None:
    row = await _row(call)
    if not row:
        await menu(call)
        return
    state = (await membership.health(bot, [row]))[0]
    waiting = await db.value("SELECT COUNT(*) FROM channel_joins WHERE channel_id = ? AND joined = 0", row["channel_id"])
    lines = [f"💰 <b>{esc(row['title'] or row['channel_id'])}</b>", esc(row["url"]), "", membership.promo_line(row),
             f"⏳ انطلبت منهم وبعدهم ما اشتركوا: {waiting:,}",
             f"👥 مشتركين القناة هسه: {state['members']:,}" if state["members"] else None,
             f"⏱ بدت قبل {since(row['started_at'])}"]
    if not state["ok"]:
        lines += ["", "⚠️ <b>البوت مو أدمن بالقناة</b>، فما يگدر يفحص ولا يحسب. رجّعه أدمن."]
    await show(call, "\n".join(line for line in lines if line is not None), kb(
        btn("🔄 حدّث", f"promo_open_{row['n']}"),
        [btn("✏️ غيّر العدد", f"promo_edit_{row['n']}"), btn("⏹ وگف التمويل", f"promo_stop_{row['n']}", RED)],
        back("promo_menu")))


@router.callback_query(F.data.regexp(r"^promo_edit_\d+$"))
async def ask_change(call: CallbackQuery, state: FSMContext) -> None:
    row = await _row(call)
    if not row:
        await menu(call)
        return
    await state.set_data({"channel": row["channel_id"]})
    await ask(call, state, Promo.change,
              f"✏️ العدد هسه <b>{row['goal']:,}</b>، واشتركوا {row['joined'] or 0:,}.\nاكتب العدد الجديد.", "promo_menu")


@router.message(Promo.change, F.text)
async def got_change(message: Message, state: FSMContext) -> None:
    row = await db.one("SELECT * FROM channels WHERE channel_id = ? AND goal > 0", (await state.get_data())["channel"])
    goal = goal_in(message.text)
    if row and (goal is None or goal <= (row["joined"] or 0)):
        await message.answer(f"⚠️ اكتب رقم أكبر من اللي اشتركوا ({row['joined'] or 0:,})، ولحد {RANGE[1]:,}.")
        return
    await state.clear()
    if row:
        await db.run("UPDATE channels SET goal = ? WHERE channel_id = ?", goal, row["channel_id"])
    await message.answer("✅ تغير العدد." if row else "هالتمويل خلص.", reply_markup=kb(back("promo_menu", "💰 التمويل")))


@router.callback_query(F.data.regexp(r"^promo_stop_\d+$"))
async def stop_check(call: CallbackQuery) -> None:
    row = await _row(call)
    if not row:
        await menu(call)
        return
    await show(call, f"⏹ <b>توگف تمويل {esc(row['title'] or row['channel_id'])}؟</b>\n\n{membership.promo_line(row)}\n\n"
                     "القناة تنشال من الاشتراك الإجباري، والعدد ينحفظ بالسابقة.",
               kb([back(f"promo_open_{row['n']}", "⬅️ لا"), btn("إي، وگفه", f"promo_end_{row['n']}", RED)]))


@router.callback_query(F.data.regexp(r"^promo_end_\d+$"))
async def stop(call: CallbackQuery, bot: Bot) -> None:
    row = await _row(call)
    if row:
        await membership.finish_promo(bot, row, "stopped")
        await toast(call, "⏹ توگف التمويل")
    await menu(call)


@router.callback_query(F.data == "promo_past")
async def past(call: CallbackQuery) -> None:
    rows = await db.all("SELECT * FROM promos ORDER BY id DESC LIMIT 15")
    lines = ["📜 <b>التمويلات السابقة</b>", ""]
    for row in rows:
        mark = "✅" if row["reason"] == "done" else "⏹"
        day = time.strftime("%Y-%m-%d", time.gmtime((row["ended_at"] or 0) + 3 * 3600))
        lines.append(f"{mark} <b>{esc(row['title'] or row['channel_id'])}</b>\n     {row['joined']:,} من {row['goal']:,} · "
                     f"{membership.took((row['ended_at'] or 0) - (row['started_at'] or 0))} · {day}")
    if not rows:
        lines.append("ماكو بعد.")
    await show(call, "\n".join(lines), kb(back("promo_menu")))
