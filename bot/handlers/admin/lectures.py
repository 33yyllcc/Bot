"""إدارة المحاضرات: مواد وفصول وأزرار، تضيف وتقلل وترتب وتمسح، وتعبي كل زر بمحتواه."""

import re

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import shelf
from bot.database import db
from bot.handlers.admin.intake import board, pack, title_of
from bot.handlers.admin.where import pairs
from bot.library import ORDINALS
from bot.ui import ARABIC_DIGITS, RED, ask, back, btn, count, esc, kb, show, toast

router = Router()
KINDS = (("📘", "مادة", "المادة"), ("📑", "فصل", "الفصل"), ("📌", "قسم", "القسم"))  # حسب العمق
FULL = f"⚠️ المكان ياخذ لحد {shelf.ROOM} زر. اقسمه على أكثر من قسم."


class Shelf(StatesGroup):
    add = State()      # أسماء أقسام
    numbered = State()  # كم زر
    name = State()     # اسم جديد لقسم أو محاضرة
    teacher = State()  # اسم أستاذ المادة
    select = State()   # تحديد أكثر من محاضرة
    fill = State()     # محتوى محاضرة موجودة
    put = State()      # ملفات اندزت قبل اختيار المكان
    put_add = State()


class AddLecture(StatesGroup):
    open = State()
    name = State()


def cells(rows: list, make) -> list:
    """زرين بالصف، وإذا أكو اسم طويل فكل زر بصفه."""
    buttons = [make(row) for row in rows]
    return pairs(buttons) if all(len(button.text) <= 20 for button in buttons) else buttons


def folder_cells(rows: list, depth: int, prefix: str = "sh_") -> list:
    return cells(rows, lambda row: btn(f"{KINDS[min(depth, 2)][0]} {row['name']}", f"{prefix}{row['id']}"))


# ---------------------------------------------------------------- الشاشات

@router.callback_query(F.data.regexp(r"^(sh_\d+|go_lec)$"))
async def open_folder(call: CallbackQuery) -> None:
    await screen(call, 0 if call.data == "go_lec" else int(call.data[3:]))


async def screen(event, folder_id: int, note: str = "") -> None:
    trail = await shelf.path(folder_id)
    if not trail:
        await root(event, note)
        return
    depth, rows, books = len(trail), await shelf.folders(folder_id), await shelf.lectures(folder_id)
    _, child, _ = KINDS[min(depth, 2)]
    _, _, this = KINDS[min(depth - 1, 2)]
    lines = [note, ""] if note else []
    lines.append(f"📚 <b>{esc(' ← '.join(row['name'] for row in trail))}</b>")
    teacher = trail[0]["teacher"]
    if teacher:
        lines.append(f"👨‍🏫 {esc(teacher)}")
    if books:
        full = sum(1 for one in books if one["n"])
        lines += ["", f"{count(len(books), 'lecture')}: {full} بيها محتوى، و{len(books) - full} فارغة"]
    elif not rows:
        lines += ["", f"{this} فارغ، والطالب ما يشوفه لحد ما تضيف بيه محاضرات 👇"]
    more = btn(f"➕ أضف {child}", f"sh_add_{folder_id}")
    numbered = btn("🔢 أضف أزرار محاضرات", f"sh_num_{folder_id}")
    await show(event, "\n".join(lines), kb(
        *folder_cells(rows, depth),
        *cells(books, lambda one: btn(f"{one['icon']} {one['title']}", f"lm_{one['id']}")),
        *([more, numbered] if depth == 1 else [numbered, more]),
        [btn("📤 دز ملفات وتصير محاضرات", f"sh_up_{folder_id}")],
        [btn("➖ امسح محاضرات", f"sh_sel_{folder_id}") if books else None,
         btn("↕️ الترتيب", f"sh_ord_{folder_id}") if len(books) + len(rows) > 1 else None],
        btn(f"👨‍🏫 {'غيّر' if teacher else 'أضف'} اسم الأستاذ", f"sh_teacher_{folder_id}") if depth == 1 else None,
        [btn("✏️ الاسم", f"sh_name_{folder_id}"), btn(f"🗑 احذف {this}", f"sh_del_{folder_id}", RED)],
        back(f"sh_{trail[-2]['id'] if depth > 1 else 0}")))


async def root(event, note: str = "") -> None:
    rows, sums = await shelf.folders(0), await shelf.totals(0)
    lines = [note, ""] if note else []
    lines += ["📚 <b>المحاضرات</b>", ""]
    lines.append(f"{count(sums['lectures'], 'lecture')}: {sums['full']} بيها محتوى" if sums["lectures"]
                 else "أضف فصولها ومحاضراتها 👇" if rows else "بعدها فارغة. أضف أول مادة 👇")
    lines += ["", "<i>هاي مفصولة عن الامتحانات: أي شي تسويه هنا ما يأثر عليها.</i>"]
    await show(event, "\n".join(lines), kb(
        *folder_cells(rows, 0), btn("➕ أضف مادة", "sh_add_0"),
        btn("↕️ الترتيب", "sh_ord_0") if len(rows) > 1 else None,
        btn("🗑 امسح كل المحاضرات", "sh_del_0", RED) if rows else None, back("admin_panel")))


# ---------------------------------------------------------------- إضافة مواد وفصول

@router.callback_query(F.data.regexp(r"^sh_add_\d+$"))
async def ask_folders(call: CallbackQuery, state: FSMContext) -> None:
    under = int(call.data[7:])
    depth = len(await shelf.path(under))
    icon, word, _ = KINDS[min(depth, 2)]
    text = f"{icon} <b>شنو اسم ال{word}؟</b>\n\nتگدر تكتب أكثر من واحد، كل اسم بسطر."
    if depth == 1:
        text += "\nأو اكتب رقم بس، مثل <b>8</b>، وأسوي «الفصل الأول» لحد «الفصل الثامن»."
    await state.set_data({"under": under})
    await ask(call, state, Shelf.add, text, f"sh_{under}")


def chapters_in(text: str) -> list[str]:
    """«8» ← الفصل الأول… الفصل الثامن. أي شي ثاني: كل سطر اسم."""
    if (total := text.strip().translate(ARABIC_DIGITS)).isdigit() and 1 <= int(total) <= 40:
        return [f"الفصل {ORDINALS[n] if n < len(ORDINALS) else n + 1}" for n in range(int(total))]
    return [line for line in text.split("\n") if line.strip()]


@router.message(Shelf.add, F.text)
async def got_folders(message: Message, state: FSMContext) -> None:
    under = (await state.get_data())["under"]
    depth = len(await shelf.path(under))
    names = chapters_in(message.text) if depth == 1 else [line for line in message.text.split("\n") if line.strip()]
    if len(names) > await shelf.room_left(under):
        await message.reply(FULL)
        return
    await state.clear()
    if under and not depth:  # انحذف المكان وهو يكتب
        await root(message)
        return
    async with db.tx():
        made = [await shelf.folder_named(under, name) for name in names]
    if len(made) == 1:
        await screen(message, made[0], "✅ انضاف")
    else:
        await screen(message, under, f"✅ انضافت {len(made)}")


# ---------------------------------------------------------------- أزرار مرقمة

@router.callback_query(F.data.regexp(r"^sh_num_\d+$"))
async def ask_numbered(call: CallbackQuery, state: FSMContext) -> None:
    folder_id = int(call.data[7:])
    if not await shelf.folder(folder_id):
        await root(call)
        return
    await state.set_data({"folder": folder_id})
    await ask(call, state, Shelf.numbered,
              f"🔢 <b>كم محاضرة؟</b>\n📍 {esc(await shelf.path_text(folder_id))}\n\n"
              "اكتب الرقم، مثل <b>31</b>، وأسوي «المحاضرة 1» لحد «المحاضرة 31».\n"
              "إذا أكو محاضرات من قبل، أكمل على آخر رقم.\n\n"
              "<i>تريد كلمة ثانية؟ اكتب: 31 درس\nتريد أسماء من عندك؟ اكتبها، كل اسم بسطر.</i>", f"sh_{folder_id}")


@router.message(Shelf.numbered, F.text)
async def got_numbered(message: Message, state: FSMContext) -> None:
    folder_id = (await state.get_data())["folder"]
    if not await shelf.folder(folder_id):
        await state.clear()
        await root(message)
        return
    want, room = shelf.wanted(message.text), await shelf.room_left(folder_id)
    total = want[0] if isinstance(want, tuple) else len(want or [])
    if not 1 <= total <= room:
        await message.reply(FULL if room < 1 else f"⚠️ اكتب رقم من 1 إلى {room}.")
        return
    await state.clear()
    if isinstance(want, tuple):
        await shelf.add_numbered(folder_id, *want)
    else:
        async with db.tx():
            for title in want:
                await shelf.add_lecture(folder_id, title)
    await screen(message, folder_id, f"✅ انضافت {count(total, 'lecture')}")


# ---------------------------------------------------------------- الاسم والحذف

@router.callback_query(F.data.regexp(r"^(sh|lm)_name_\d+$"))
async def ask_name(call: CallbackQuery, state: FSMContext) -> None:
    prefix, _, number = call.data.split("_")
    await state.set_data({"kind": "f" if prefix == "sh" else "l", "id": int(number)})
    await ask(call, state, Shelf.name, "✏️ شنو الاسم الجديد؟", f"{prefix}_{number}")


@router.message(Shelf.name, F.text)
async def got_name(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    await shelf.rename(data["kind"], data["id"], message.text)
    await (screen if data["kind"] == "f" else lecture_screen)(message, data["id"])


@router.callback_query(F.data.regexp(r"^sh_teacher_\d+$"))
async def ask_teacher(call: CallbackQuery, state: FSMContext) -> None:
    folder_id = int(call.data[11:])
    row = await shelf.folder(folder_id)
    if not row:
        await root(call)
        return
    now = f"الحالي: <b>{esc(row['teacher'])}</b>\n\n" if row["teacher"] else ""
    await state.set_data({"folder": folder_id})
    await ask(call, state, Shelf.teacher,
              f"👨‍🏫 <b>منو أستاذ {esc(row['name'])}؟</b>\n\n{now}"
              "اكتب الاسم مثل ما تريده يطلع للطالب فوگ الفصول، مثل: الأستاذ علي حسين.", f"sh_{folder_id}",
              btn("🗑 امسح الاسم", f"sh_noteacher_{folder_id}", RED) if row["teacher"] else None)


@router.message(Shelf.teacher, F.text)
async def got_teacher(message: Message, state: FSMContext) -> None:
    folder_id = (await state.get_data())["folder"]
    if not message.text.strip():
        return
    await state.clear()
    await shelf.set_teacher(folder_id, message.text)
    await screen(message, folder_id, "✅ انحفظ اسم الأستاذ")


@router.callback_query(F.data.regexp(r"^sh_noteacher_\d+$"))
async def drop_teacher(call: CallbackQuery) -> None:
    folder_id = int(call.data[13:])
    await shelf.set_teacher(folder_id, None)
    await screen(call, folder_id, "🗑 انمسح اسم الأستاذ")


@router.callback_query(F.data.regexp(r"^sh_del_\d+$"))
async def delete_check(call: CallbackQuery) -> None:
    folder_id = int(call.data[7:])
    row, sums = await shelf.folder(folder_id), await shelf.totals(folder_id)
    if folder_id and not row:
        await root(call)
        return
    what = f"«{esc(row['name'])}»" if row else "كل المحاضرات بكل المواد"
    await show(call, f"🗑 <b>تمسح {what}؟</b>\n\nينمسح وياه: {count(sums['lectures'], 'lecture')}، "
                     f"منها {sums['full']} بيها محتوى.\n<b>ما يرجع بعد المسح.</b>\n\n"
                     "الامتحانات والأسئلة ونقاط الطلاب ما تتأثر.",
               kb([back(f"sh_{folder_id}", "⬅️ لا"), btn("إي، امسح", f"sh_wipe_{folder_id}", RED)]))


@router.callback_query(F.data.regexp(r"^sh_wipe_\d+$"))
async def delete(call: CallbackQuery) -> None:
    folder_id = int(call.data[8:])
    row = await shelf.folder(folder_id)
    if row or not folder_id:
        await shelf.drop_folder(folder_id)
        await toast(call, "🗑 انمسح")
    await screen(call, row["parent_id"] if row else 0)


# ---------------------------------------------------------------- تحديد ومسح أكثر من محاضرة

@router.callback_query(F.data.regexp(r"^sh_sel_\d+$"))
async def select(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(Shelf.select)
    await state.set_data({"folder": int(call.data[7:]), "picked": []})
    await selecting(call, state)


async def selecting(event, state: FSMContext) -> None:
    data = await state.get_data()
    books = await shelf.lectures(data["folder"])
    if not books:
        await state.clear()
        await screen(event, data["folder"])
        return
    picked = set(data["picked"])
    await show(event, f"➖ <b>حدد اللي تريدها</b>\n📍 {esc(await shelf.path_text(data['folder']))}\n\n"
                      "اضغط عليها، أو اكتب أرقامها مثل <b>32-36</b> أو <b>3 7 12</b>.\n\n"
                      f"المحددة: <b>{len(picked)}</b> من {len(books)}", kb(
        *cells(books, lambda one: btn(f"{'✅' if one['id'] in picked else one['icon']} {one['title']}", f"ss_{one['id']}")),
        [btn("☑️ الكل", "ss_all"), btn("◻️ ولا وحدة", "ss_none")],
        [btn(f"🗑 امسح ({len(picked)})", "ss_del", RED), btn(f"🧹 فرّغ ({len(picked)})", "ss_empty", RED)] if picked else None,
        back(f"sh_{data['folder']}")))


@router.callback_query(Shelf.select, F.data.regexp(r"^ss_(\d+|all|none|back)$"), flags={"keep": True})
async def toggle(call: CallbackQuery, state: FSMContext) -> None:
    data, what = await state.get_data(), call.data[3:]
    picked = data["picked"]
    if what == "all":
        picked = [one["id"] for one in await shelf.lectures(data["folder"])]
    elif what == "none":
        picked = []
    elif what != "back":
        one = int(what)
        picked = [each for each in picked if each != one] if one in picked else [*picked, one]
    await state.update_data(picked=picked)
    await selecting(call, state)


def numbers_in(text: str) -> set[int]:
    """«32-36 و 3، 7» ← الأرقام كلها."""
    found = set()
    for first, last in re.findall(r"(\d{1,4})(?:\s*(?:-|–|لحد|إلى|الى)\s*(\d{1,4}))?", text.translate(ARABIC_DIGITS)):
        low, high = sorted((int(first), int(last or first)))
        found.update(range(low, high + 1))
    return found


@router.message(Shelf.select, F.text)
async def typed_numbers(message: Message, state: FSMContext) -> None:
    data, wanted = await state.get_data(), numbers_in(message.text)
    fresh = []
    for place, one in enumerate(await shelf.lectures(data["folder"]), 1):
        number = re.search(r"(\d+)$", one["title"])
        if (int(number[1]) if number else place) in wanted:
            fresh.append(one["id"])
    if not fresh:
        await message.reply("⚠️ ما لگيت محاضرات بهالأرقام. اكتب مثل: 32-36")
        return
    await state.update_data(picked=list(dict.fromkeys([*data["picked"], *fresh])))
    await selecting(message, state)


@router.callback_query(Shelf.select, F.data.in_({"ss_del", "ss_empty"}), flags={"keep": True})
async def picked_check(call: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    mine = [one for one in await shelf.lectures(data["folder"]) if one["id"] in data["picked"]]
    full, wipe = sum(1 for one in mine if one["n"]), call.data == "ss_del"
    await show(call, f"{'🗑' if wipe else '🧹'} <b>{'تمسح' if wipe else 'تفرّغ'} {count(len(mine), 'lecture')}؟</b>\n\n"
                     f"{f'{full} منها بيها محتوى، ويروح.' if full else 'كلها فارغة.'}"
                     + ("" if wipe else "\nالأزرار تبقى بمكانها."),
               kb([btn("⬅️ لا", "ss_back"), btn("إي", f"{call.data}_yes", RED)]))


@router.callback_query(Shelf.select, F.data.in_({"ss_del_yes", "ss_empty_yes"}), flags={"keep": True})
async def picked_go(call: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    mine = [one["id"] for one in await shelf.lectures(data["folder"]) if one["id"] in data["picked"]]
    wipe = call.data == "ss_del_yes"
    await (shelf.drop_lectures if wipe else shelf.drop_files)(mine)
    await screen(call, data["folder"], f"{'🗑 انمسحت' if wipe else '🧹 تفرّغت'} {count(len(mine), 'lecture')}" if mine else "")


# ---------------------------------------------------------------- الترتيب

@router.callback_query(F.data.regexp(r"^sh_ord_\d+$"))
async def order(call: CallbackQuery) -> None:
    await order_screen(call, int(call.data[7:]))


async def order_screen(event, folder_id: int, note: str = "") -> None:
    trail, rows, books = await shelf.path(folder_id), await shelf.folders(folder_id), await shelf.lectures(folder_id)
    where = f"\n📍 {esc(' ← '.join(row['name'] for row in trail))}" if trail else ""
    await show(event, (f"{note}\n\n" if note else "") + f"↕️ <b>الترتيب</b>{where}\n\nاضغط اللي تريد تنقله 👇", kb(
        *folder_cells(rows, len(trail), "so_f"),
        *cells(books, lambda one: btn(f"{one['icon']} {one['title']}", f"so_l{one['id']}")),
        btn("🔢 رقّم المحاضرات من جديد", f"sh_renum_{folder_id}") if books else None, back(f"sh_{folder_id}")))


@router.callback_query(F.data.regexp(r"^so_[fl]\d+$"))
async def pick_place(call: CallbackQuery) -> None:
    kind, one = call.data[3], int(call.data[4:])
    row = await (shelf.folder if kind == "f" else shelf.lecture)(one)
    if not row:
        await root(call)
        return
    home = row["parent_id"] if kind == "f" else row["shelf_id"]
    others = [each for each in await (shelf.folders if kind == "f" else shelf.lectures)(home) if each["id"] != one]
    label = "name" if kind == "f" else "title"
    await show(call, f"↕️ وين أحط <b>«{esc(row[label])}»</b>؟\n\nاضغط اللي يصير <b>وراه مباشرة</b> 👇", kb(
        *cells(others, lambda each: btn(f"⤴️ قبل {each[label]}", f"so_{kind}{one}_{each['id']}")),
        btn("⬇️ خليه الأخير", f"so_{kind}{one}_0"), back(f"sh_ord_{home}")))


@router.callback_query(F.data.regexp(r"^so_[fl]\d+_\d+$"))
async def place_it(call: CallbackQuery) -> None:
    kind, (one, before) = call.data[3], map(int, call.data[4:].split("_"))
    row = await (shelf.folder if kind == "f" else shelf.lecture)(one)
    if row:
        await shelf.move(kind, one, before or None)
        await toast(call, "✅ انتقل")
    await order_screen(call, (row["parent_id"] if kind == "f" else row["shelf_id"]) if row else 0)


@router.callback_query(F.data.regexp(r"^sh_renum_\d+$"))
async def renumber(call: CallbackQuery) -> None:
    folder_id = int(call.data[9:])
    changed = await shelf.renumber(folder_id)
    await order_screen(call, folder_id, f"✅ ترقمت من جديد ({changed} تغيّر اسمها)" if changed else "✅ أرقامها مرتبة أصلاً")


# ---------------------------------------------------------------- محاضرة وحدة

@router.callback_query(F.data.regexp(r"^lm_\d+$"))
async def manage(call: CallbackQuery) -> None:
    await lecture_screen(call, int(call.data[3:]))


async def lecture_screen(event, lecture_id: int) -> None:
    row = await shelf.lecture(lecture_id)
    if not row:
        await show(event, "هالمحاضرة انحذفت.", kb(back("sh_0")))
        return
    files = await shelf.files(lecture_id)
    kinds = " ".join(shelf.ICONS.get(file["msg_type"], "📎") for file in files[:20])
    await show(event, f"📚 <b>{esc(row['title'])}</b>\n📍 {esc(await shelf.path_text(row['shelf_id']))}\n\n"
                      f"{kinds or '🕓 بعدها فارغة. اضغط «حط المحتوى» ودز ملفها.'}", kb(
        btn("➕ ضيف ملف" if files else "📥 حط المحتوى", f"lm_fill_{lecture_id}"),
        [btn("👀 شوفها مثل الطالب", f"lec_{lecture_id}"), btn("🧹 فرّغها", f"lm_empty_{lecture_id}", RED)] if files else None,
        [btn("✏️ الاسم", f"lm_name_{lecture_id}"), btn("↕️ مكانها", f"so_l{lecture_id}")],
        btn("🗑 احذفها", f"lm_del_{lecture_id}", RED), back(f"sh_{row['shelf_id']}")))


@router.callback_query(F.data.regexp(r"^lm_(del|empty)_\d+$"))
async def lecture_check(call: CallbackQuery) -> None:
    _, what, number = call.data.split("_")
    row = await shelf.lecture(int(number))
    if not row:
        await lecture_screen(call, int(number))
        return
    text = (f"🗑 <b>تحذف «{esc(row['title'])}»؟</b>" if what == "del"
            else f"🧹 <b>تفرّغ «{esc(row['title'])}»؟</b>\n\nتنحذف ملفاتها، وزرها يبقى بمكانه.")
    await show(call, text, kb([back(f"lm_{number}", "⬅️ لا"),
                               btn("إي، احذفها" if what == "del" else "إي، فرّغها", f"lm_{what}yes_{number}", RED)]))


@router.callback_query(F.data.regexp(r"^lm_(del|empty)yes_\d+$"))
async def lecture_go(call: CallbackQuery) -> None:
    _, what, number = call.data.split("_")
    row = await shelf.lecture(int(number))
    if row and what == "delyes":
        await shelf.drop_lectures([row["id"]])
        await screen(call, row["shelf_id"], "🗑 انحذفت")
        return
    await shelf.drop_files([int(number)])
    await lecture_screen(call, int(number))


# ---------------------------------------------------------------- تعبئة محاضرة

@router.callback_query(F.data.regexp(r"^lm_fill_\d+$"))
async def fill(call: CallbackQuery, state: FSMContext) -> None:
    row = await shelf.lecture(int(call.data[8:]))
    if not row:
        await lecture_screen(call, 0)
        return
    await state.set_state(Shelf.fill)
    await state.set_data({"lecture": row["id"]})
    await show(call, f"📥 <b>دز محتوى «{esc(row['title'])}»</b>\n📍 {esc(await shelf.path_text(row['shelf_id']))}\n\n"
                     "ملف PDF، فيديو، صوت، صور، أو رابط. كل اللي تدزه يدخل بهالمحاضرة.",
               kb(back(f"lm_{row['id']}", "✖️ إلغاء")))


@router.message(Shelf.fill)
async def got_content(message: Message, state: FSMContext, bot: Bot, user) -> None:
    item = pack(message)
    if not item or item["kind"] == "poll":
        await message.reply("⚠️ هذا مو محاضرة. دز ملف، فيديو، صوت، صورة، أو رابط.")
        return
    lecture_id = (await state.get_data())["lecture"]
    if not await shelf.lecture(lecture_id):
        await state.clear()
        await lecture_screen(message, lecture_id)
        return
    await shelf.add_file(lecture_id, item["kind"], item["file"], item["html"])
    board.later(user["user_id"], lambda: filled(bot, user["user_id"], state))


async def filled(bot: Bot, user_id: int, state: FSMContext) -> None:
    """شنو صار بالمحاضرة، والزر اللي ياخذه للفارغة اللي بعدها."""
    if await state.get_state() != Shelf.fill.state:
        return
    row = await shelf.lecture((await state.get_data())["lecture"])
    if not row:
        return
    files, after = await shelf.files(row["id"]), await shelf.next_waiting(row)
    kinds = " ".join(shelf.ICONS.get(file["msg_type"], "📎") for file in files[:20])
    await board.put(bot, user_id, f"✅ <b>{esc(row['title'])}</b>\n{kinds or shelf.WAITING + ' فارغة'}\n\n"
                                  "دز ملف ثاني لنفس المحاضرة، أو كمّل 👇", kb(
        btn(f"⏭ التالية: {after['title']}", f"lm_fill_{after['id']}") if after else None,
        [btn("🗑 شيل آخر ملف", "lc_unfile", RED) if files else None, btn("✅ خلصت", f"sh_{row['shelf_id']}")]))


@router.callback_query(Shelf.fill, F.data == "lc_unfile", flags={"keep": True})
async def unfile(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    await shelf.drop_last_file((await state.get_data())["lecture"])
    await toast(call, "🗑 انشال")
    await filled(bot, user["user_id"], state)


# ---------------------------------------------------------------- ملفات تصير محاضرات جديدة

@router.callback_query(F.data.regexp(r"^sh_up_\d+$"))
async def upload(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    await collect(call, state, bot, user["user_id"], int(call.data[6:]))


async def collect(event, state: FSMContext, bot: Bot, user_id: int, folder_id: int, items: list[dict] | None = None) -> None:
    if not await shelf.folder(folder_id):
        await state.clear()
        await root(event)
        return
    await db.run("UPDATE users SET last_shelf = ? WHERE user_id = ?", folder_id, user_id)
    await state.set_state(AddLecture.open)
    await state.set_data({"place": folder_id, "ids": [], "photos": False})
    for item in items or []:
        await save(state, item)
    if items:
        if isinstance(event, CallbackQuery) and event.message:
            await event.message.delete()
        await report(bot, user_id, state)
        return
    await show(event, f"📤 <b>دز المحاضرات</b>\n📍 {esc(await shelf.path_text(folder_id))}\n\n"
                      "أي شي: ملف PDF، فيديو، صوت، صور، أو رابط. واحد أو هواية سوا، وكل ملف يصير محاضرة جديدة.\n"
                      "الاسم آخذه من الكلام اللي تكتبه وياها، أو من اسم الملف.",
               kb(back(f"sh_{folder_id}", "✖️ إلغاء")))


async def save(state: FSMContext, item: dict) -> bool:
    """كل ملف محاضرة، إلا الصور ورا بعض: هاي صفحات محاضرة وحدة. False إذا المكان انترس."""
    data = await state.get_data()
    plain_photo = item["kind"] == "photo" and not item["text"].strip()
    if plain_photo and data["photos"] and data["ids"]:
        await shelf.add_file(data["ids"][-1], "photo", item["file"], None)
        return True
    if await shelf.room_left(data["place"]) < 1:
        return False
    title = title_of(item) or f"{shelf.WORD} {len(await shelf.lectures(data['place'])) + 1}"
    lecture_id = await shelf.add_lecture(data["place"], title)
    await shelf.add_file(lecture_id, item["kind"], item["file"], item["html"])
    await state.update_data(ids=[*data["ids"], lecture_id], photos=item["kind"] == "photo")
    return True


@router.message(AddLecture.open)
async def got_file(message: Message, state: FSMContext, bot: Bot, user) -> None:
    item = pack(message)
    if not item or item["kind"] == "poll":
        await message.reply("⚠️ هذا مو محاضرة. دز ملف، فيديو، صوت، صورة، أو رابط.")
        return
    if not await save(state, item):
        await message.reply(FULL)
    board.later(user["user_id"], lambda: report(bot, user["user_id"], state))


async def report(bot: Bot, user_id: int, state: FSMContext) -> None:
    data = await state.get_data()
    if await state.get_state() != AddLecture.open.state:
        return
    where, rows = await shelf.path_text(data["place"]), {row["id"]: row for row in await shelf.lectures(data["place"])}
    mine = [rows[one] for one in data["ids"] if one in rows]
    if not mine:
        await board.put(bot, user_id, f"📤 <b>دز المحاضرات</b>\n📍 {esc(where)}", kb(btn("✅ خلصت", "lc_done")))
        return
    lines = [f"{row['icon']} {esc(row['title'])}" + (f" ({row['n']} ملفات)" if row["n"] > 1 else "") for row in mine[-15:]]
    await board.put(bot, user_id, f"✅ <b>انحفظت</b>\n📍 {esc(where)}\n\n" + "\n".join(lines)
                    + "\n\nدز غيرها، أو اضغط «خلصت».", kb(
        btn("✅ خلصت", "lc_done"), btn("🧩 خليهن محاضرة وحدة", "lc_merge") if len(mine) > 1 else None,
        [btn("✏️ غيّر الاسم" if len(mine) == 1 else "✏️ اسم الأخيرة", f"lc_name_{mine[-1]['id']}"),
         btn("🗑 احذف الأخيرة", "lc_undo", RED)]))


@router.callback_query(AddLecture.open, F.data == "lc_merge", flags={"keep": True})
async def merge(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    ids = (await state.get_data())["ids"]
    if len(ids) > 1:
        await shelf.merge_lectures(ids)
        await state.update_data(ids=ids[:1], photos=False)
    await report(bot, user["user_id"], state)


@router.callback_query(AddLecture.open, F.data == "lc_undo", flags={"keep": True})
async def undo(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    ids = (await state.get_data())["ids"]
    if ids:
        await shelf.drop_lectures(ids[-1:])
        await state.update_data(ids=ids[:-1], photos=False)
        await toast(call, "🗑 انحذفت")
    await report(bot, user["user_id"], state)


@router.callback_query(AddLecture.open, F.data.regexp(r"^lc_name_\d+$"), flags={"keep": True})
async def ask_last_name(call: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(naming=int(call.data[8:]))
    await state.set_state(AddLecture.name)
    await show(call, "✏️ شنو اسم المحاضرة؟", kb(btn("⬅️ خليه مثل ما هو", "lc_back")))


@router.callback_query(AddLecture.name, F.data == "lc_back", flags={"keep": True})
async def keep_name(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    await state.set_state(AddLecture.open)
    await report(bot, user["user_id"], state)


@router.message(AddLecture.name, F.text)
async def got_last_name(message: Message, state: FSMContext, bot: Bot, user) -> None:
    await shelf.rename("l", (await state.get_data())["naming"], message.text)
    await state.set_state(AddLecture.open)
    await report(bot, user["user_id"], state)


@router.callback_query(AddLecture.open, F.data == "lc_done", flags={"keep": True})
async def done(call: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    total = len(data["ids"])
    await screen(call, data["place"], f"✅ انضافت {count(total, 'lecture')}" if total else "ما انضاف شي")


# ---------------------------------------------------------------- ملف اندز قبل ما يختار مكانه

async def put(call: CallbackQuery, state: FSMContext, user_id: int, items: list[dict]) -> None:
    await state.set_state(Shelf.put)
    await state.set_data({"items": items})
    await put_screen(call, user_id, 0)


async def put_screen(event, user_id: int, folder_id: int) -> None:
    trail, rows = await shelf.path(folder_id), await shelf.folders(folder_id)
    _, word, _ = KINDS[min(len(trail), 2)]
    more = btn(f"➕ {word} جديد" + ("ة" if word == "مادة" else ""), f"sp_add_{folder_id}")
    if not trail:
        last = await db.value("SELECT last_shelf FROM users WHERE user_id = ?", user_id)
        last = last if last and await shelf.folder(last) else None
        await show(event, "📚 <b>محاضرة</b>\n\n" + ("وين أحطها؟" if rows else "أول شي سوّي المادة 👇"), kb(
            btn(f"📍 نفس المكان: {await shelf.path_text(last)}", f"sp_{last}") if last else None,
            *folder_cells(rows, 0, "sp_"), more, back("admin_panel", "✖️ إلغاء")))
        return
    empty = [one for one in await shelf.lectures(folder_id) if not one["n"]]
    await show(event, f"📚 <b>محاضرة</b>\n📍 {esc(' ← '.join(row['name'] for row in trail))}\n\n"
                      + ("اضغط الزر الفارغ اللي أحط بيه المحتوى، أو سوّيلها زر جديد 👇" if empty else "وين بالضبط؟"), kb(
        *folder_cells(rows, len(trail), "sp_"),
        *cells(empty, lambda one: btn(f"{one['icon']} {one['title']}", f"sp_l{one['id']}")),
        btn("➕ محاضرة جديدة هنا", f"sp_new_{folder_id}"), more,
        [back(f"sp_{trail[-2]['id'] if len(trail) > 1 else 0}"), back("admin_panel", "✖️ إلغاء")]))


@router.callback_query(Shelf.put, F.data.regexp(r"^sp_\d+$"), flags={"keep": True})
async def put_open(call: CallbackQuery, user) -> None:
    await put_screen(call, user["user_id"], int(call.data[3:]))


@router.callback_query(Shelf.put, F.data.regexp(r"^sp_new_\d+$"), flags={"keep": True})
async def put_new(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    await collect(call, state, bot, user["user_id"], int(call.data[7:]), (await state.get_data())["items"])


@router.callback_query(Shelf.put, F.data.regexp(r"^sp_l\d+$"), flags={"keep": True})
async def put_in(call: CallbackQuery, state: FSMContext, bot: Bot, user) -> None:
    row, items = await shelf.lecture(int(call.data[4:])), (await state.get_data())["items"]
    if not row:
        await put_screen(call, user["user_id"], 0)
        return
    for item in items:
        await shelf.add_file(row["id"], item["kind"], item["file"], item["html"])
    await db.run("UPDATE users SET last_shelf = ? WHERE user_id = ?", row["shelf_id"], user["user_id"])
    await state.set_state(Shelf.fill)
    await state.set_data({"lecture": row["id"]})
    await call.message.delete()
    await filled(bot, user["user_id"], state)


@router.callback_query(Shelf.put, F.data.regexp(r"^sp_add_\d+$"), flags={"keep": True})
async def put_ask(call: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(under=int(call.data[7:]))
    await ask(call, state, Shelf.put_add, "✏️ شنو اسمه؟", "admin_panel")


@router.message(Shelf.put_add, F.text)
async def put_added(message: Message, state: FSMContext, user) -> None:
    made = await shelf.folder_named((await state.get_data())["under"], message.text)
    await state.set_state(Shelf.put)
    await put_screen(message, user["user_id"], made)
