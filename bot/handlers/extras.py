"""عن البوت، والأجواء الدراسية."""

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery

from bot import points
from bot.database import db
from bot.store import store
from bot.texts import ABOUT
from bot.ui import BLUE, HOME, back, btn, deliver, esc, kb, link, show, toast, web_link

router = Router()


@router.callback_query(F.data == "about_bot")
async def about(call: CallbackQuery, user) -> None:
    await points.visit(user["user_id"], "about")
    links = [link(item["title"], url) for item in store.get("about_url_buttons", [])
             if (url := web_link(item.get("url") or ""))]
    pages = await db.all("SELECT id, btn_title FROM about_bot_buttons ORDER BY id")
    media, kind = store.get("about_media"), store.get("about_media_type")
    await show(call, store.get("about_text", ABOUT),
               kb(*[btn(page["btn_title"], f"abt_view_{page['id']}", BLUE) for page in pages], *links, HOME),
               photo=media if kind == "photo" else None, video=media if kind == "video" else None)


@router.callback_query(F.data.regexp(r"^abt_view_\d+$"))
async def about_page(call: CallbackQuery) -> None:
    page = await db.one("SELECT * FROM about_bot_buttons WHERE id = ?", int(call.data.rsplit("_", 1)[1]))
    if not page:
        await toast(call, "هالصفحة انحذفت", alert=True)
        return
    await show(call, f"<b>{esc(page['btn_title'])}</b>\n\n{page['btn_content']}", kb(back("about_bot")))


@router.callback_query(F.data == "study_vibes")
async def vibes(call: CallbackQuery, user) -> None:
    await points.visit(user["user_id"], "vibes")
    rows = await db.all("SELECT id, title FROM admin_dynamic_content WHERE content_type = 'vibe_audio' ORDER BY id")
    if not rows:
        await show(call, "🎧 <b>أجواء دراسية</b>\n\nبعدها ما نزلت مقاطع. ارجعلنا قريب.", kb(HOME))
        return
    await show(call, "🎧 <b>أجواء دراسية</b>\n\nاختار مقطع يساعدك تركز 👇",
               kb(*[btn(f"🎵 {row['title'] or f'مقطع {place}'}", f"play_vibe_{row['id']}", BLUE)
                    for place, row in enumerate(rows, 1)], HOME))


@router.callback_query(F.data.regexp(r"^play_vibe_\d+$"))
async def play(call: CallbackQuery, bot: Bot, user) -> None:
    row = await db.one("SELECT * FROM admin_dynamic_content WHERE id = ? AND content_type = 'vibe_audio'",
                       int(call.data.rsplit("_", 1)[1]))
    if not row:
        await toast(call, "هالمقطع انحذف", alert=True)
        return
    user_id, file_id = user["user_id"], row["content_data"]
    if await deliver(lambda: bot.send_audio(user_id, file_id)) == "failed":
        await deliver(lambda: bot.send_voice(user_id, file_id))  # المقطع مسجل كبصمة صوتية
    await points.bump(user_id, f"vibe:{row['id']}", "")
    await points.celebrate(bot, user_id)
