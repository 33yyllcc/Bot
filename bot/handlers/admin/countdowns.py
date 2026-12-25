"""العد التنازلي عند المالك: يسويه، يعدله، ويوجهه لأي كروب أو قناة البوت بيها."""

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import chats, clock, countdowns
from bot.broadcaster import A_SECOND
from bot.countdowns import DAY
from bot.database import db
from bot.handlers.admin.setup import reach, target_of
from bot.store import store
from bot.texts import BRAND
from bot.ui import LINE, RED, ask, back, btn, choose_chat, clip, count, esc, kb, moment_in, show, toast

router = Router()

FAR = 3 * 365 * DAY
PAGE = 8
HOW = ("اكتب التاريخ: <code>01/06/2027</code>\nوإذا تريد ساعة: <code>01/06/2027 8 ص</code>")


class Count(StatesGroup):
    title = State()
    date = State()
    rename = State()
    redate = State()
    note = State()
    place = State()


@router.callback_query(F.data == "cd_menu")
async def menu(call: CallbackQuery) -> None:
    rows = await countdowns.running()
    lines = ["⏳ <b>العد التنازلي</b>", LINE]
    if rows:
        now = clock.epoch()
        for row in rows:
            places = await countdowns.places(row["id"])
            lines.append(f"• <b>{esc(row['title'])}</b>\n     متبقي {countdowns.left_text(row['target'] - now)} · "
                         + ("بكل الكروبات والحسابات" if row["everywhere"] else
                            f"نازل بـ {len(places)} مكان" if places else "بعد ما نزل بمكان"))
    else:
        lines.append("حدد موعد، والبوت ينزّل صورة حية بكروباتك وقنواتك: طالب يصعد الجبل كل يوم، ويوصل القمة بيوم الموعد.")
    exam = store.get("exam_date")
    known = {row["title"] for row in rows}
    await show(call, "\n".join(lines), kb(
        *[btn(f"⏳ {row['title']}", f"cd_open_{row['id']}") for row in rows], btn("➕ عد جديد", "cd_new"),
        btn("📅 عد ليوم الوزاري", "cd_exam") if exam and exam > clock.day() and EXAM not in known else None,
        back("settings_main")))


EXAM = "الامتحانات الوزارية"


@router.callback_query(F.data == "cd_exam")
async def exam(call: CallbackQuery) -> None:
    raw = store.get("exam_date")
    if not raw or raw <= clock.day():
        await menu(call)
        return
    target = moment_in("/".join(reversed(raw.split("-"))) + " 8 ص")
    await open_one(call, await countdowns.create(EXAM, target, call.from_user.id))


@router.callback_query(F.data == "cd_new")
async def new(call: CallbackQuery, state: FSMContext) -> None:
    if len(await countdowns.running()) >= countdowns.MOST:
        await toast(call, f"عندك {countdowns.MOST} عد شغّال. احذف واحد أول.", alert=True)
        return
    await ask(call, state, Count.title, "⏳ <b>عد تنازلي جديد</b> (1 من 2)\n\nالعد لشنو؟\n"
                                        "مثال: <i>الامتحانات الوزارية</i> أو <i>انطلاق الدورة</i>", "cd_menu")


@router.message(Count.title, F.text)
async def got_title(message: Message, state: FSMContext) -> None:
    title = clip(message.text, 80)
    await state.set_data({"title": title})
    await ask(message, state, Count.date, f"⏳ <b>{esc(title)}</b> (2 من 2)\n\nشوكت الموعد؟\n{HOW}", "cd_menu")


async def _date(message: Message) -> int | None:
    target, now = moment_in(message.text), clock.epoch()
    if target and now + 60 < target < now + FAR:
        return target
    await message.answer(f"⚠️ اكتب موعد جاي، لحد 3 سنين.\n{HOW}")
    return None


@router.message(Count.date, F.text)
async def got_date(message: Message, state: FSMContext, user) -> None:
    if target := await _date(message):
        title = (await state.get_data())["title"]
        await state.clear()
        await open_one(message, await countdowns.create(title, target, user["user_id"]))


# ---------------------------------------------------------------- صفحة العد

async def open_one(event, row_id: int) -> None:
    row = await countdowns.get(row_id)
    if not row:
        await menu(event)
        return
    places, pin = await countdowns.places(row_id), row["pin"]
    picture = await countdowns.photo(event.bot, row)
    lines = [countdowns.text_of(row), LINE]
    if row["everywhere"]:
        lines += ["📌 <b>التثبيت والتجديد بكل الكروبات والحسابات: شغّال</b>",
                  f"👥 الكروبات والقنوات: <b>{len(places):,}</b>",
                  f"👤 الحسابات: <b>{await countdowns.people_count(row_id):,}</b>",
                  "<i>كل صورة جديدة تنزل وتتثبت، والقديمة تنمسح.</i>"]
    elif places:
        lines.append(f"📍 <b>نازل بـ {len(places)} مكان</b>")
        lines += [f"• {esc(place['title'])}" for place in places[:5]]
        if len(places) > 5:
            lines.append(f"• وبعد {len(places) - 5}")
    else:
        lines.append("📍 بعد ما نزل بمكان. وجّهه من الزر 👇")
    lines += ["", "<i>هيج يطلع بالكروب. الدقايق تتجدد وحدها، والطالب يصعد الجبل كل يوم.</i>"]
    live, wide = not row["done"], row["everywhere"]
    await show(event, "\n".join(lines), kb(
        btn("📍 وجّهه لكروب أو قناة", f"cd_where_{row_id}_0") if live else None,
        btn(f"{'✅' if wide else '📌'} تثبيت وتجديد بكل الكروبات والحسابات", f"cd_all_{row_id}") if live else None,
        btn("🎒 زر البوت: وين يطلع", f"cd_btn_{row_id}_0") if live else None,
        choose_chat("↗️ دزه لأي محادثة ثانية", f"cd_{row_id}") if live else None,
        [btn("✏️ الاسم", f"cd_rename_{row_id}"), btn("🗓 الموعد", f"cd_redate_{row_id}")] if live else None,
        [btn("💬 كلام تحته", f"cd_note_{row_id}"),
         btn("📌 التثبيت: شغّال" if pin else "📌 التثبيت: طافي", f"cd_pin_{row_id}") if not wide else None] if live else None,
        btn("🗑 احذف العد", f"cd_del_{row_id}", RED), back("cd_menu")), photo=picture)


@router.callback_query(F.data.regexp(r"^cd_open_\d+$"))
async def opened(call: CallbackQuery) -> None:
    await open_one(call, int(call.data[8:]))


@router.callback_query(F.data.regexp(r"^cd_all_\d+$"))
async def everywhere_check(call: CallbackQuery) -> None:
    row = await countdowns.get(int(call.data[7:]))
    if not row or row["done"]:
        await menu(call)
        return
    row_id = row["id"]
    if row["everywhere"]:
        await show(call, f"📌 <b>نطفي التجديد بكل مكان لـ «{esc(row['title'])}»؟</b>\n\n"
                         "ينشال من كل الحسابات والكروبات، ويبقى بس بالأماكن اللي إنت موجهه إلها. "
                         "وهناك تتجدد الصورة بنفس الرسالة.",
                   kb([back(f"cd_open_{row_id}", "⬅️ لا"), btn("إي، طفّيه", f"cd_alloff_{row_id}", RED)]))
        return
    groups, people = await countdowns.reach()
    minutes = people * countdowns.CALLS // (A_SECOND * 60)
    await show(call, f"📌 <b>ينزل «{esc(row['title'])}» بكل مكان؟</b>\n\n"
                     f"👥 الكروبات: <b>{groups:,}</b>\n👤 الحسابات: <b>{people:,}</b>\n\n"
                     "• كل ما تجي صورة جديدة، تنزل وتتثبت، والقديمة تنمسح.\n"
                     "• بالحسابات مرة باليوم، وبدون صوت.\n"
                     "• اللي طافي التنبيهات من إعداداته ما يوصله.\n\n"
                     f"⏱ التوزيع يحتاج: {count(minutes, 'minute') if minutes else 'أقل من دقيقة'}",
               kb([back(f"cd_open_{row_id}", "⬅️ لا"), btn("✅ إي، شغّله", f"cd_allon_{row_id}")]))


@router.callback_query(F.data.regexp(r"^cd_all(on|off)_\d+$"))
async def everywhere_set(call: CallbackQuery) -> None:
    _, what, row_id = call.data.split("_")
    await countdowns.everywhere(int(row_id), what == "allon")
    await toast(call, "✅ اشتغل، ودا يتوزع هسه" if what == "allon" else "✅ انطفى، ودا ينشال من باقي الأماكن", alert=True)
    await open_one(call, int(row_id))


@router.callback_query(F.data.regexp(r"^cd_pin_\d+$"))
async def pin(call: CallbackQuery) -> None:
    row_id = int(call.data[7:])
    await db.run("UPDATE countdowns SET pin = 1 - pin WHERE id = ?", row_id)
    await toast(call, "يمشي على الأماكن اللي توجهه إلها من هسه")
    await open_one(call, row_id)


ASKS = {"rename": (Count.rename, "✏️ اكتب الاسم الجديد."), "redate": (Count.redate, f"🗓 شوكت الموعد الجديد؟\n{HOW}"),
        "note": (Count.note, "💬 اكتب كلام يطلع تحت العد (تشجيع، تفاصيل، رابط).\n<i>حتى تشيله اكتب: بدون</i>")}


@router.callback_query(F.data.regexp(r"^cd_(rename|redate|note)_\d+$"))
async def ask_change(call: CallbackQuery, state: FSMContext) -> None:
    _, what, row_id = call.data.split("_")
    step, text = ASKS[what]
    await state.set_data({"id": int(row_id)})
    await ask(call, state, step, text, f"cd_open_{row_id}")


async def _changed(message: Message, state: FSMContext, **values) -> None:
    row_id = (await state.get_data())["id"]
    await state.clear()
    await countdowns.edit(row_id, **values)
    await open_one(message, row_id)


@router.message(Count.rename, F.text)
async def got_name(message: Message, state: FSMContext) -> None:
    await _changed(message, state, title=clip(message.text, 80))


@router.message(Count.note, F.text)
async def got_note(message: Message, state: FSMContext) -> None:
    text = message.text.strip()[:500]
    await _changed(message, state, note=None if text == "بدون" else text)


@router.message(Count.redate, F.text)
async def got_new_date(message: Message, state: FSMContext) -> None:
    if target := await _date(message):
        await _changed(message, state, target=target, began=clock.epoch())


# ---------------------------------------------------------------- وين ينزل

@router.callback_query(F.data.regexp(r"^cd_where_\d+_\d+$"))
async def where(call: CallbackQuery) -> None:
    row_id, page = map(int, call.data.split("_")[2:])
    await _where(call, row_id, page)


async def _where(event, row_id: int, page: int = 0) -> None:
    row = await countdowns.get(row_id)
    if not row:
        await menu(event)
        return
    here = {place["chat_id"] for place in await countdowns.places(row_id) if place["chat_id"]}
    spots = await chats.outlets()
    shown = spots[page * PAGE:(page + 1) * PAGE]
    lines = [f"📍 <b>وين ينزل «{esc(row['title'])}»؟</b>", LINE,
             "اضغط على المكان وينزل بيه العد. واللي عليه ✅ نازل بيه، والضغطة تشيله." if spots else
             "البوت بعد ما موجود بأي كروب أو قناة.", "",
             "<i>ما تلگه المكان؟ ضيف البوت بيه (بالقناة لازم أدمن)، وبعدها دز معرفه من «➕ مكان ثاني».</i>"]
    await show(event, "\n".join(lines), kb(
        *[btn(f"{'✅' if spot['id'] in here else '📢' if spot['channel'] else '👥'} {clip(spot['title'], 45)}",
              f"cd_put_{row_id}_{spot['id']}_{page}") for spot in shown],
        [btn("➡️ قبلها", f"cd_where_{row_id}_{page - 1}") if page else None,
         btn("بعدها ⬅️", f"cd_where_{row_id}_{page + 1}") if len(spots) > (page + 1) * PAGE else None],
        btn("➕ مكان ثاني", f"cd_add_{row_id}"),
        btn("🎒 زر البوت: وين يطلع", f"cd_btn_{row_id}_0") if here else None, back(f"cd_open_{row_id}")))


@router.callback_query(F.data.regexp(r"^cd_put_\d+_-?\d+_\d+$"))
async def put(call: CallbackQuery, bot: Bot) -> None:
    row_id, chat_id, page = map(int, call.data.split("_")[2:])
    row = await countdowns.get(row_id)
    spot = next((one for one in await chats.outlets() if one["id"] == chat_id), None)
    if not row or row["done"] or not spot:
        await menu(call)
        return
    if row["everywhere"] and not spot["channel"]:
        await toast(call, "📌 شغّال بكل الكروبات. حتى تختار كروب كروب، طفّي «تثبيت وتجديد بكل الكروبات» أول.", alert=True)
        return
    old = [place for place in await countdowns.places(row_id) if place["chat_id"] == chat_id]
    if old:
        for place in old:
            await countdowns.take_down(bot, place)
        await toast(call, "شلته من هناك")
    else:
        trouble = await countdowns.send(bot, row, chat_id, spot["title"])
        await toast(call, f"⚠️ {trouble}" if trouble else f"✅ نزل بـ {spot['title']}", alert=bool(trouble))
    await _where(call, row_id, page)


@router.callback_query(F.data.regexp(r"^cd_btn_\d+_\d+$"))
async def buttons(call: CallbackQuery) -> None:
    row_id, page = map(int, call.data.split("_")[2:])
    await _buttons(call, row_id, page)


async def _buttons(call: CallbackQuery, row_id: int, page: int = 0) -> None:
    """زر البوت تحت العد: كل قناة أو كروب إله تشغيله وحده."""
    row = await countdowns.get(row_id)
    if not row or row["done"]:
        await menu(call)
        return
    spots = [place for place in await countdowns.places(row_id) if place["chat_id"]]
    channels = {one["chat_id"] for one in await chats.channels()}
    spots.sort(key=lambda place: (place["chat_id"] not in channels, place["auto"], place["id"]))
    page = min(page, max(len(spots) - 1, 0) // PAGE)
    on = sum(place["button"] for place in spots)
    lines = [f"🎒 <b>زر «{BRAND}»</b>", LINE, "يطلع تحت العد، واللي يضغطه يدخل البوت."]
    if spots:
        lines += [f"✅ شغّال بـ <b>{on:,}</b> من {len(spots):,} مكان", "", "اضغط على المكان حتى تشغله أو تطفيه 👇"]
    else:
        lines += ["", "العد بعد ما نزل بمكان. وجّهه أول، وبعدها اختار وين يطلع الزر."]
    lines += ["", f"<i>الأماكن الجديدة: الزر {'شغّال' if row['button'] else 'طافي'} من ينزل بيها. يتغير ويه «بالكل».</i>"]
    await show(call, "\n".join(lines), kb(
        *[btn(f"{'✅' if place['button'] else '⬜️'} {'📢' if place['chat_id'] in channels else '👥'} "
              f"{clip(place['title'], 42)}", f"cd_one_{place['id']}_{page}")
          for place in spots[page * PAGE:(page + 1) * PAGE]],
        [btn("➡️ قبلها", f"cd_btn_{row_id}_{page - 1}") if page else None,
         btn("بعدها ⬅️", f"cd_btn_{row_id}_{page + 1}") if len(spots) > (page + 1) * PAGE else None],
        [btn("✅ شغّله بالكل", f"cd_btnall_{row_id}_1"), btn("⬜️ طفّيه بالكل", f"cd_btnall_{row_id}_0")],
        back(f"cd_open_{row_id}")))


@router.callback_query(F.data.regexp(r"^cd_one_\d+_\d+$"))
async def button_here(call: CallbackQuery, bot: Bot) -> None:
    place_id, page = map(int, call.data.split("_")[2:])
    place = await db.one("SELECT * FROM countdown_places WHERE id = ?", place_id)
    if not place:
        await toast(call, "العد انشال من هالمكان", alert=True)
        return
    await countdowns.set_button(bot, place_id)
    await toast(call, f"{'⬜️ انطفى' if place['button'] else '✅ اشتغل'} بـ {clip(place['title'], 60)}")
    await _buttons(call, place["countdown_id"], page)


@router.callback_query(F.data.regexp(r"^cd_btnall_\d+_[01]$"))
async def button_all(call: CallbackQuery) -> None:
    row_id, on = map(int, call.data.split("_")[2:])
    await countdowns.set_buttons(row_id, bool(on))
    await toast(call, "✅ دا يشتغل بكل الأماكن" if on else "⬜️ دا ينطفي بكل الأماكن")
    await _buttons(call, row_id)


@router.callback_query(F.data.regexp(r"^cd_add_\d+$"))
async def ask_place(call: CallbackQuery, state: FSMContext) -> None:
    row_id = int(call.data[7:])
    await state.set_data({"id": row_id})
    await ask(call, state, Count.place, "➕ <b>مكان ثاني</b>\n\nدز معرف القناة أو الكروب (مثل <code>@mychannel</code>)، "
                                        "أو وجّه منشور من القناة.\n\n<i>لازم البوت أدمن بيه.</i>", f"cd_where_{row_id}_0")


@router.message(Count.place)
async def got_place(message: Message, state: FSMContext, bot: Bot) -> None:
    target = target_of(message)
    if target is None:
        await message.answer("⚠️ دز معرف مثل <code>@mychannel</code>، أو وجّه منشور من القناة.")
        return
    found = await reach(bot, target)
    if isinstance(found, str):
        await message.answer(found)
        return
    chat, row_id = found[0], (await state.get_data())["id"]
    title = clip(chat.title or "قناة", 50)
    if chat.type == "channel":
        await chats.saw_channel(chat.id, title)
    row = await countdowns.get(row_id)
    if not row or row["done"]:
        await state.clear()
        await menu(message)
        return
    if any(place["chat_id"] == chat.id for place in await countdowns.places(row_id)):
        await message.answer("نازل هناك أصلاً.")
        return
    if trouble := await countdowns.send(bot, row, chat.id, title):
        await message.answer(f"⚠️ {trouble}")
        return
    await state.clear()
    await open_one(message, row_id)


# ---------------------------------------------------------------- الحذف

@router.callback_query(F.data.regexp(r"^cd_del_\d+$"))
async def delete_check(call: CallbackQuery) -> None:
    row = await countdowns.get(int(call.data[7:]))
    if not row:
        await menu(call)
        return
    await show(call, f"🗑 <b>تحذف عد «{esc(row['title'])}»؟</b>\n\nيوگف، ورسالته تنشال من كل الأماكن اللي نزل بيها.",
               kb([back(f"cd_open_{row['id']}", "⬅️ لا"), btn("إي، احذفه", f"cd_wipe_{row['id']}", RED)]))


@router.callback_query(F.data.regexp(r"^cd_wipe_\d+$"))
async def delete(call: CallbackQuery, bot: Bot) -> None:
    await countdowns.remove(bot, int(call.data[8:]))
    await toast(call, "🗑 انحذف العد")
    await menu(call)
