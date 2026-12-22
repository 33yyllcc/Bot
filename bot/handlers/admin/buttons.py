"""الأزرار اللي يبنيها الكادر بالقائمة: قوائم، محتوى، عشوائي، روابط."""

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot.database import db
from bot.ui import BLUE, GREEN, RED, ask, back, btn, clip, count, esc, kb, show, toast, web_link

router = Router()

KINDS = {"submenu": "📂 قائمة أزرار", "multiple": "📄 يدز محتوى", "random": "🎲 محتوى عشوائي", "url": "🔗 رابط"}
COLORS = (("🔵", "primary", BLUE), ("🟢", "success", GREEN), ("🔴", "danger", RED), ("⚪️", "default", None))
ROW_LIMIT, MENU_LIMIT = 4, 60


class Add(StatesGroup):
    name = State()
    kind = State()
    url = State()
    place = State()


class Edit(StatesGroup):
    name = State()
    url = State()
    content = State()


def home_of(parent_id: int) -> str:
    return f"open_menu_{parent_id}" if parent_id else "home"


async def get(button_id: int):
    return await db.one("SELECT * FROM buttons WHERE id = ?", button_id)


# ---------------------------------------------------------------- إضافة

@router.callback_query(F.data.regexp(r"^add_btn_to_\d+$"))
async def start(call: CallbackQuery, state: FSMContext) -> None:
    parent_id = int(call.data.rsplit("_", 1)[1])
    if await db.value("SELECT COUNT(*) FROM buttons WHERE parent_id = ?", parent_id) >= MENU_LIMIT:
        await toast(call, f"هالقائمة بيها {MENU_LIMIT} زر، وهذا الحد.", alert=True)
        return
    await state.set_data({"parent": parent_id})
    await ask(call, state, Add.name, "➕ <b>زر جديد</b>\n\nشنو ينكتب عليه؟", home_of(parent_id))


@router.message(Add.name, F.text)
async def got_name(message: Message, state: FSMContext) -> None:
    await state.update_data(name=clip(message.text, 50))
    await state.set_state(Add.kind)
    parent_id = (await state.get_data())["parent"]
    await message.answer("⚙️ شنو يسوي هالزر؟", reply_markup=kb(
        *[btn(name, f"act_{kind}", BLUE) for kind, name in KINDS.items()], back(home_of(parent_id), "✖️ إلغاء")))


@router.callback_query(Add.kind, F.data.regexp(r"^act_(submenu|multiple|random|url)$"), flags={"keep": True})
async def got_kind(call: CallbackQuery, state: FSMContext) -> None:
    kind = call.data[4:]
    data = await state.update_data(kind=kind)
    if kind == "url":
        await ask(call, state, Add.url, "🔗 دز الرابط (أو يوزر مثل <code>@mychannel</code>).", home_of(data["parent"]))
        return
    await place(call, state)


@router.message(Add.url, F.text)
async def got_url(message: Message, state: FSMContext) -> None:
    url = web_link(message.text)
    if not url:
        await message.answer("⚠️ الرابط مو صحيح. مثال: <code>https://t.me/mychannel</code>")
        return
    await state.update_data(url=url)
    await place(message, state)


async def last_row(parent_id: int) -> tuple[int, int]:
    """(رقم آخر صف، كم زر بي)."""
    row = await db.one("SELECT row_idx, COUNT(*) AS n FROM buttons WHERE parent_id = ? "
                       "GROUP BY row_idx ORDER BY row_idx DESC LIMIT 1", parent_id)
    return (row["row_idx"] or 0, row["n"]) if row else (0, 0)


async def place(event, state: FSMContext) -> None:
    parent_id = (await state.get_data())["parent"]
    _, size = await last_row(parent_id)
    if not 0 < size < ROW_LIMIT:
        await create(event, state, new_row=True)
        return
    await state.set_state(Add.place)
    await show(event, "📍 وين نحطه؟", kb(btn("⬇️ بسطر جديد", "pos_new", BLUE), btn("↔️ يم آخر زر", "pos_same", BLUE),
                                        back(home_of(parent_id), "✖️ إلغاء")))


@router.callback_query(Add.place, F.data.in_({"pos_new", "pos_same"}), flags={"keep": True})
async def got_place(call: CallbackQuery, state: FSMContext) -> None:
    await create(call, state, new_row=call.data == "pos_new")


async def create(event, state: FSMContext, new_row: bool) -> None:
    data = await state.get_data()
    await state.clear()
    async with db.tx():
        row, size = await last_row(data["parent"])
        saved = await db.run(
            """INSERT INTO exams.buttons (parent_id, name, color, action_type, row_idx, col_idx, url)
               VALUES (?, ?, 'default', ?, ?, ?, ?)""", data["parent"], data["name"], data["kind"],
            row + 1 if new_row or not size else row, 1 if new_row else size + 1, data.get("url"))
    await manage(event, saved.id, "✅ انضاف الزر. لونه، أو حط محتواه 👇")


# ---------------------------------------------------------------- إدارة زر

async def manage(event, button_id: int, note: str = "") -> None:
    item = await get(button_id)
    if not item:
        await show(event, "هالزر انحذف.", kb(back("home")))
        return
    kind, fills = item["action_type"], item["action_type"] in ("multiple", "random")
    lines = [f"⚙️ <b>{esc(item['name'])}</b>", KINDS.get(kind, kind)]
    if fills:
        saved = await db.value("SELECT COUNT(*) FROM contents WHERE button_id = ?", button_id)
        lines.append(f"📥 المحتوى: {count(saved, 'item')}")
    if kind == "url":
        lines.append(f"🔗 {esc(item['url'])}" if web_link(item["url"] or "")
                     else "⚠️ <b>الرابط ناقص أو غلط، فالزر مخفي عن الطلاب.</b>")
    if note:
        lines += ["", note]
    colour = item["color"] or "default"
    await show(event, "\n".join(lines), kb(
        btn("📂 افتح القائمة", f"open_menu_{button_id}", BLUE) if kind == "submenu" else None,
        [btn("📥 أضف محتوى", f"add_content_{button_id}", GREEN), btn("👀 جربه", f"simulate_btn_{button_id}", BLUE)]
        if fills else None,
        btn("🧹 امسح المحتوى", f"clear_content_{button_id}", RED) if fills else None,
        [btn("✏️ الاسم", f"bt_name_{button_id}", BLUE),
         btn("🔗 الرابط", f"bt_url_{button_id}", BLUE) if kind == "url" else None],
        [btn(f"• {icon} •" if colour == value else icon, f"bt_color_{button_id}_{value}", style)
         for icon, value, style in COLORS],
        [btn("⬆️ صعّد", f"bt_up_{button_id}"), btn("⬇️ نزّل", f"bt_down_{button_id}")],
        btn("🗑 احذف الزر", f"ask_del_{button_id}", RED), back(home_of(item["parent_id"]))))


@router.callback_query(F.data.regexp(r"^dynbtn_\d+$"))
async def open_button(call: CallbackQuery) -> None:
    await manage(call, int(call.data.rsplit("_", 1)[1]))


@router.callback_query(F.data.regexp(r"^bt_color_\d+_(primary|success|danger|default)$"))
async def colour(call: CallbackQuery) -> None:
    _, _, button_id, value = call.data.split("_")
    await db.run("UPDATE exams.buttons SET color = ? WHERE id = ?", value, int(button_id))
    await manage(call, int(button_id))


@router.callback_query(F.data.regexp(r"^bt_(up|down)_\d+$"))
async def move(call: CallbackQuery) -> None:
    """يبدل صف الزر ويه الصف اللي فوقه أو جواه."""
    _, way, button_id = call.data.split("_")
    item = await get(int(button_id))
    if item:
        rows = [row["row_idx"] for row in await db.all(
            "SELECT DISTINCT row_idx FROM buttons WHERE parent_id = ? ORDER BY row_idx", item["parent_id"])]
        place, step = rows.index(item["row_idx"]), -1 if way == "up" else 1
        if 0 <= place + step < len(rows):
            here, there = rows[place], rows[place + step]
            await db.run(
                """UPDATE exams.buttons SET row_idx = CASE row_idx WHEN ? THEN ? ELSE ? END
                   WHERE parent_id = ? AND row_idx IN (?, ?)""", here, there, here, item["parent_id"], here, there)
            await toast(call, "✅ تحرك")
        else:
            await toast(call, "هو أصلاً بالطرف")
    await manage(call, int(button_id))


@router.callback_query(F.data.regexp(r"^bt_name_\d+$"))
async def ask_rename(call: CallbackQuery, state: FSMContext) -> None:
    button_id = int(call.data.rsplit("_", 1)[1])
    await state.set_data({"button": button_id})
    await ask(call, state, Edit.name, "✏️ شنو الاسم الجديد؟", f"dynbtn_{button_id}")


@router.message(Edit.name, F.text)
async def rename(message: Message, state: FSMContext) -> None:
    button_id = (await state.get_data())["button"]
    await state.clear()
    await db.run("UPDATE exams.buttons SET name = ? WHERE id = ?", clip(message.text, 50), button_id)
    await manage(message, button_id, "✅ تغير الاسم.")


@router.callback_query(F.data.regexp(r"^bt_url_\d+$"))
async def ask_url(call: CallbackQuery, state: FSMContext) -> None:
    button_id = int(call.data.rsplit("_", 1)[1])
    await state.set_data({"button": button_id})
    await ask(call, state, Edit.url, "🔗 دز الرابط الجديد.", f"dynbtn_{button_id}")


@router.message(Edit.url, F.text)
async def change_url(message: Message, state: FSMContext) -> None:
    url, button_id = web_link(message.text), (await state.get_data())["button"]
    if not url:
        await message.answer("⚠️ الرابط مو صحيح. مثال: <code>https://t.me/mychannel</code>")
        return
    await state.clear()
    await db.run("UPDATE exams.buttons SET url = ? WHERE id = ?", url, button_id)
    await manage(message, button_id, "✅ تغير الرابط.")


# ---------------------------------------------------------------- المحتوى

@router.callback_query(F.data.regexp(r"^add_content_\d+$"))
async def ask_content(call: CallbackQuery, state: FSMContext) -> None:
    button_id = int(call.data.rsplit("_", 1)[1])
    await state.set_state(Edit.content)
    await state.set_data({"button": button_id})
    await show(call, "📥 دز المحتوى واحد ورا الثاني: نص، صورة، فيديو، ملف، صوت، ستيكر.\nمن تخلص اضغط «خلصت».",
               kb(btn("✅ خلصت", f"dynbtn_{button_id}", GREEN)))


def read_content(message: Message) -> tuple[str, str | None, str | None] | None:
    """(النوع، الملف، النص) أو None إذا نوع ما ندعمه."""
    if message.text:
        return "text", None, message.html_text
    caption = message.html_text if message.caption else None
    if message.photo:
        return "photo", message.photo[-1].file_id, caption
    for kind in ("animation", "video", "audio", "voice", "document", "video_note", "sticker"):  # الـ GIF قبل الملف
        if file := getattr(message, kind):
            return kind, file.file_id, caption
    return None


@router.message(Edit.content)
async def got_content(message: Message, state: FSMContext) -> None:
    button_id, content = (await state.get_data())["button"], read_content(message)
    if not content:
        await message.reply("⚠️ هالنوع ما ندعمه.")
        return
    async with db.tx():
        place = await db.value("SELECT MAX(seq_order) FROM contents WHERE button_id = ?", button_id, default=0) + 1
        await db.run(
            """INSERT INTO exams.contents (button_id, msg_type, file_id, text_data, seq_order, is_html)
               VALUES (?, ?, ?, ?, ?, 1)""", button_id, *content, place)
    await message.reply(f"✅ انحفظ ({place})", reply_markup=kb(btn("✅ خلصت", f"dynbtn_{button_id}", GREEN)))


@router.callback_query(F.data.regexp(r"^clear_content_\d+$"))
async def clear_check(call: CallbackQuery) -> None:
    button_id = int(call.data.rsplit("_", 1)[1])
    await show(call, "🧹 <b>تمسح كل محتوى الزر؟</b>",
               kb([back(f"dynbtn_{button_id}", "⬅️ لا"), btn("إي، امسحه", f"wipe_content_{button_id}", RED)]))


@router.callback_query(F.data.regexp(r"^wipe_content_\d+$"))
async def clear(call: CallbackQuery) -> None:
    button_id = int(call.data.rsplit("_", 1)[1])
    await db.run("DELETE FROM exams.contents WHERE button_id = ?", button_id)
    await manage(call, button_id, "🧹 انمسح المحتوى.")


# ---------------------------------------------------------------- الحذف

INSIDE = """WITH RECURSIVE inside(id) AS (
    SELECT ? UNION SELECT b.id FROM buttons b JOIN inside i ON b.parent_id = i.id)"""


@router.callback_query(F.data.regexp(r"^ask_del_\d+$"))
async def delete_check(call: CallbackQuery) -> None:
    button_id = int(call.data.rsplit("_", 1)[1])
    inside = await db.value(f"{INSIDE} SELECT COUNT(*) - 1 FROM inside", button_id)
    more = f"\n\n⚠️ ووياه {inside} زر داخله." if inside else ""
    await show(call, f"🗑 <b>تحذف الزر نهائياً؟</b>{more}",
               kb([back(f"dynbtn_{button_id}", "⬅️ لا"), btn("إي، احذفه", f"confirm_del_{button_id}", RED)]))


@router.callback_query(F.data.regexp(r"^confirm_del_\d+$"))
async def delete(call: CallbackQuery) -> None:
    button_id = int(call.data.rsplit("_", 1)[1])
    item = await get(button_id)
    async with db.tx():
        ids = [row["id"] for row in await db.all(f"{INSIDE} SELECT id FROM inside", button_id)]
        for each in ids:
            await db.run("DELETE FROM exams.contents WHERE button_id = ?", each)
            await db.run("DELETE FROM exams.buttons WHERE id = ?", each)
    await show(call, "✅ انحذف الزر.", kb(back(home_of(item["parent_id"] if item else 0))))
