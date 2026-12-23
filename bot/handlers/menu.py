"""القائمة الرئيسية، والأزرار اللي يسويها المالك (قوائم، محتوى، عشوائي، روابط)."""

import asyncio
import random

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery

from bot import screens
from bot.database import db
from bot.store import store
from bot.ui import HOME, back, deliver, esc, kb, show, toast

router = Router()


@router.callback_query(F.data.in_({"home", "back_to_main", "open_menu_0", "more"}))  # more: زر برسائل قديمة
async def home(call: CallbackQuery, user, role) -> None:
    await screens.home(call, user, role)


@router.callback_query(F.data.regexp(r"^open_menu_\d+$"))
async def submenu(call: CallbackQuery, user, role) -> None:
    await open_submenu(call, int(call.data.rsplit("_", 1)[1]), user, role)


async def open_submenu(call: CallbackQuery, button_id: int, user, role) -> None:
    item = await db.one("SELECT * FROM buttons WHERE id = ?", button_id)
    if not item:
        await screens.home(call, user, role)
        return
    rows = await screens.dynamic_rows(button_id)
    text = f"📂 <b>{esc(item['name'])}</b>\n\n" + ("اختار اللي تريده 👇" if rows else "هالقائمة بعدها فارغة.")
    await show(call, text, kb(
        *rows,
        [back(f"open_menu_{item['parent_id']}" if item["parent_id"] else "home"), HOME if item["parent_id"] else None]))


@router.callback_query(F.data.regexp(r"^(dynbtn|simulate_btn)_\d+$"))
async def press(call: CallbackQuery, bot: Bot, user, role) -> None:
    item = await db.one("SELECT * FROM buttons WHERE id = ?", int(call.data.rsplit("_", 1)[1]))
    if not item:
        await toast(call, "هالزر انحذف", alert=True)
        return
    if item["action_type"] == "submenu":
        await open_submenu(call, item["id"], user, role)
        return
    contents = await db.all("SELECT * FROM contents WHERE button_id = ? ORDER BY seq_order, id", item["id"])
    if not contents:
        await toast(call, "بعده ما بي محتوى", alert=True)
        return
    await toast(call)
    if item["action_type"] == "random":
        contents = [random.choice(contents)]
    for content in contents:
        await deliver(lambda content=content: send_content(bot, call.from_user.id, content))
        await asyncio.sleep(0.1)
    parent = f"open_menu_{item['parent_id']}" if item["parent_id"] else "home"
    await bot.send_message(call.from_user.id, "👆 هذا كلشي. تريد شي ثاني؟",
                           reply_markup=kb([back(parent), HOME if item["parent_id"] else None]))


def protected() -> bool | None:
    """المالك شغّل حماية الملفات: ما تتحول ولا تنحفظ من عند الطالب."""
    return True if store.get("protect_files") else None


def send_content(bot: Bot, chat_id: int, content):
    """يدز قطعة محتوى مثل ما خزنها المالك."""
    text, file_id, locked = content["text_data"], content["file_id"], protected()
    if text and not content["is_html"]:
        text = esc(text)
    kind = content["msg_type"]
    if kind == "text":
        return bot.send_message(chat_id, text or "…", protect_content=locked)
    if kind == "sticker":
        return bot.send_sticker(chat_id, file_id, protect_content=locked)
    if kind == "video_note":
        return bot.send_video_note(chat_id, file_id, protect_content=locked)
    send = {
        "photo": bot.send_photo, "video": bot.send_video, "document": bot.send_document, "voice": bot.send_voice,
        "audio": bot.send_audio, "animation": bot.send_animation,
    }[kind]
    return send(chat_id, file_id, caption=text, protect_content=locked)
