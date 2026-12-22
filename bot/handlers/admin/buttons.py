"""الأزرار اللي يبنيها الكادر بالقائمة: قوائم، محتوى، عشوائي، روابط."""

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot.database import db
from bot.handlers.admin.intake import board, pack
from bot.ui import BLUE, GREEN, RED, ask, back, btn, clip, count, esc, kb, show, toast, web_link

router = Router()

KINDS = {"submenu": "📂 يفتح قائمة أزرار", "multiple": "📄 يدز محتوى", "random": "🎲 يدز واحد عشوائي", "url": "🔗 يفتح رابط"}
COLORS = (("🔵", "primary", BLUE), ("🟢", "success", GREEN), ("🔴", "danger", RED), ("⚪️", "default", None))
ROW_LIMIT, MENU_LIMIT = 4, 60


class Add(StatesGroup):
    name = State()
    kind = State()
    url = State()


class Edit(StatesGroup):
    name = State()
    url = State()
    content = State()


async def get(button_id: int):
    return await db.one("SELECT * FROM buttons WHERE id = ?", button_id)


# ---------------------------------------------------------------- القائمة للتعديل

@router.callback_query(F.data.regexp(r"^bm_\d+$"))
async def open_editor(call: CallbackQuery) -> None:
    await editor(call, int(call.data[3:]))


async def editor(event, parent_id: int) -> None:
    """نفس شكل القائمة عند الطالب، بس الضغطة على الزر تعدله."""
    parent = await get(parent_id) if parent_id else None
    rows: dict[int, list] = {}
    for item in await db.all("SELECT * FROM buttons WHERE parent_id = ? ORDER BY row_idx, col_idx, id", parent_id):
        broken = item["action_type"] == "url" and not web_link(item["url"] or "")
        rows.setdefault(item["row_idx"] or 0, []).append(
            btn(("⚠️ " if broken else "") + (item["name"] or "زر"), f"be_{item['id']}",
                item["color"] if item["color"] in (BLUE, GREEN, RED) else None))
    where = f"جوه «{esc(parent['name'])}»" if parent else "بأول القائمة الرئيسية"
    await show(event, f"🔘 <b>أزرار القائمة</b>\nالأزرار اللي تطلع {where}.\n\n"
                      + ("اضغط على الزر حتى تعدله." if rows else "بعد ماكو أزرار."), kb(
        *[rows[key] for key in sorted(rows)], btn("➕ زر جديد", f"add_btn_to_{parent_id}", GREEN),
        back(f"be_{parent_id}" if parent else "admin_panel")))


# ---------------------------------------------------------------- إضافة

@router.callback_query(F.data.regexp(r"^add_btn_to_\d+$"))
async def start(call: CallbackQuery, state: FSMContext) -> None:
    parent_id = int(call.data.rsplit("_", 1)[1])
    if await db.value("SELECT COUNT(*) FROM buttons WHERE parent_id = ?", parent_id) >= MENU_LIMIT:
        await toast(call, f"هالقائمة بيها {MENU_LIMIT} زر، وهذا الحد.", alert=True)
        return
    await state.set_data({"parent": parent_id})
    await ask(call, state, Add.name, "➕ <b>زر جديد</b>\n\nشنو ينكتب عليه؟", f"bm_{parent_id}")


@router.message(Add.name, F.text)
async def got_name(message: Message, state: FSMContext) -> None:
    await state.update_data(name=clip(message.text, 50))
    await state.set_state(Add.kind)
    parent_id = (await state.get_data())["parent"]
    await message.answer("⚙️ من ينضغط، شنو يصير؟", reply_markup=kb(
        *[btn(name, f"act_{kind}", BLUE) for kind, name in KINDS.items()], back(f"bm_{parent_id}", "✖️ إلغاء")))


@router.callback_query(Add.kind, F.data.regexp(r"^act_(submenu|multiple|random|url)$"), flags={"keep": True})
async def got_kind(call: CallbackQuery, state: FSMContext) -> None:
    kind = call.data[4:]
    data = await state.update_data(kind=kind)
    if kind == "url":
        await ask(call, state, Add.url, "🔗 دز الرابط (أو يوزر مثل <code>@mychannel</code>).", f"bm_{data['parent']}")
        return
    button_id = await create(state)
    if kind == "submenu":
        await editor(call, button_id)
    else:
        await collect(call, state, button_id)


@router.message(Add.url, F.text)
async def got_url(message: Message, state: FSMContext) -> None:
    url = web_link(message.text)
    if not url:
        await message.answer("⚠️ الرابط مو صحيح. مثال: <code>https://t.me/mychannel</code>")
        return
    await state.update_data(url=url)
    await manage(message, await create(state), "✅ انضاف الزر.")


async def create(state: FSMContext) -> int:
    """الزر الجديد يصير بسطر وحده بالأخير."""
    data = await state.get_data()
    await state.clear()
    async with db.tx():
        row = await db.value("SELECT MAX(row_idx) FROM buttons WHERE parent_id = ?", data["parent"], default=0) + 1
        return (await db.run(
            """INSERT INTO exams.buttons (parent_id, name, color, action_type, row_idx, col_idx, url)
               VALUES (?, ?, 'default', ?, ?, 1, ?)""",
            data["parent"], data["name"], data["kind"], row, data.get("url"))).id


# ---------------------------------------------------------------- إدارة زر

async def manage(event, button_id: int, note: str = "") -> None:
    item = await get(button_id)
    if not item:
        await show(event, "هالزر انحذف.", kb(back("bm_0")))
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
        btn("📂 الأزرار اللي داخله", f"bm_{button_id}", BLUE) if kind == "submenu" else None,
        [btn("📥 أضف محتوى", f"add_content_{button_id}", GREEN), btn("👀 جربه", f"simulate_btn_{button_id}", BLUE)]
        if fills else None,
        btn("🧹 امسح المحتوى", f"clear_content_{button_id}", RED) if fills else None,
        [btn("✏️ الاسم", f"bt_name_{button_id}", BLUE),
         btn("🔗 الرابط", f"bt_url_{button_id}", BLUE) if kind == "url" else None],
        [btn(f"• {icon} •" if colour == value else icon, f"bt_color_{button_id}_{value}", style)
         for icon, value, style in COLORS],
        [btn("⬆️ صعّد", f"bt_up_{button_id}"), btn("⬇️ نزّل", f"bt_down_{button_id}"),
         btn("↵ بسطر وحده", f"bt_split_{button_id}") if await neighbours(item) > 1
         else btn("↔️ يم اللي فوگه", f"bt_join_{button_id}")],
        btn("🗑 احذف الزر", f"ask_del_{button_id}", RED), back(f"bm_{item['parent_id']}")))


async def neighbours(item) -> int:
    return await db.value("SELECT COUNT(*) FROM buttons WHERE parent_id = ? AND row_idx = ?",
                          item["parent_id"], item["row_idx"])


@router.callback_query(F.data.regexp(r"^be_\d+$"))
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


@router.callback_query(F.data.regexp(r"^bt_(join|split)_\d+$"))
async def share_row(call: CallbackQuery) -> None:
    """يحط الزر يم الصف اللي فوقه، أو يطلعه بسطر وحده."""
    _, way, button_id = call.data.split("_")
    item = await get(int(button_id))
    if not item:
        await manage(call, int(button_id))
        return
    parent_id, row = item["parent_id"], item["row_idx"]
    async with db.tx():
        if way == "split":
            await db.run("UPDATE exams.buttons SET row_idx = row_idx + 1 WHERE parent_id = ? AND row_idx > ?",
                         parent_id, row)
            await db.run("UPDATE exams.buttons SET row_idx = ?, col_idx = 1 WHERE id = ?", row + 1, item["id"])
        else:
            above = await db.one(
                """SELECT row_idx, COUNT(*) AS n, MAX(col_idx) AS last FROM buttons WHERE parent_id = ? AND row_idx < ?
                   GROUP BY row_idx ORDER BY row_idx DESC LIMIT 1""", parent_id, row)
            if not above or above["n"] >= ROW_LIMIT:
                await toast(call, "فوگه ماكو مكان")
                return
            await db.run("UPDATE exams.buttons SET row_idx = ?, col_idx = ? WHERE id = ?",
                         above["row_idx"], (above["last"] or 0) + 1, item["id"])
    await manage(call, item["id"])


@router.callback_query(F.data.regexp(r"^bt_name_\d+$"))
async def ask_rename(call: CallbackQuery, state: FSMContext) -> None:
    button_id = int(call.data.rsplit("_", 1)[1])
    await state.set_data({"button": button_id})
    await ask(call, state, Edit.name, "✏️ شنو الاسم الجديد؟", f"be_{button_id}")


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
    await ask(call, state, Edit.url, "🔗 دز الرابط الجديد.", f"be_{button_id}")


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
    await collect(call, state, int(call.data.rsplit("_", 1)[1]))


async def collect(event, state: FSMContext, button_id: int) -> None:
    await state.set_state(Edit.content)
    await state.set_data({"button": button_id})
    await show(event, "📥 دز المحتوى: نص، صورة، فيديو، ملف، صوت، ستيكر. واحد أو هواية سوا.\nمن تخلص اضغط «خلصت».",
               kb(btn("✅ خلصت", f"be_{button_id}", GREEN)))


@router.message(Edit.content)
async def got_content(message: Message, state: FSMContext, bot: Bot, user) -> None:
    button_id, content = (await state.get_data())["button"], pack(message)
    if not content or content["kind"] == "poll":
        await message.reply("⚠️ هالنوع ما ندعمه.")
        return
    async with db.tx():
        place = await db.value("SELECT MAX(seq_order) FROM contents WHERE button_id = ?", button_id, default=0) + 1
        await db.run(
            """INSERT INTO exams.contents (button_id, msg_type, file_id, text_data, seq_order, is_html)
               VALUES (?, ?, ?, ?, ?, 1)""", button_id, content["kind"], content["file"], content["html"], place)
    board.later(user["user_id"], lambda: board.put(
        bot, user["user_id"], f"✅ <b>انحفظ</b>، صار بالزر {count(place, 'item')}.\nدز غيرها، أو اضغط «خلصت».",
        kb(btn("✅ خلصت", f"be_{button_id}", GREEN))))


@router.callback_query(F.data.regexp(r"^clear_content_\d+$"))
async def clear_check(call: CallbackQuery) -> None:
    button_id = int(call.data.rsplit("_", 1)[1])
    await show(call, "🧹 <b>تمسح كل محتوى الزر؟</b>",
               kb([back(f"be_{button_id}", "⬅️ لا"), btn("إي، امسحه", f"wipe_content_{button_id}", RED)]))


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
               kb([back(f"be_{button_id}", "⬅️ لا"), btn("إي، احذفه", f"confirm_del_{button_id}", RED)]))


@router.callback_query(F.data.regexp(r"^confirm_del_\d+$"))
async def delete(call: CallbackQuery) -> None:
    button_id = int(call.data.rsplit("_", 1)[1])
    item = await get(button_id)
    async with db.tx():
        ids = [row["id"] for row in await db.all(f"{INSIDE} SELECT id FROM inside", button_id)]
        for each in ids:
            await db.run("DELETE FROM exams.contents WHERE button_id = ?", each)
            await db.run("DELETE FROM exams.buttons WHERE id = ?", each)
    await show(call, "✅ انحذف الزر.", kb(back(f"bm_{item['parent_id'] if item else 0}")))
