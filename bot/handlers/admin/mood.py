"""التحفيز، الرزايل، ومقاطع الأجواء."""

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot.database import db
from bot.ui import BLUE, GREEN, RED, ask, back, btn, clip, esc, kb, show, toast

router = Router()

KINDS = {
    "motivation": ("motivation", "✨ التحفيز", "توصل وحدة منها كل يوم الساعة 8 الصبح للي مشغّل التنبيهات."),
    "insult": ("insult", "😠 الرزايل", "تطلع للي مشغّل وضع الرزالة: إذا غلط بالامتحان، أو غاب يومين."),
    "vibe": ("vibe_audio", "🎧 الأجواء", "مقاطع صوت يسمعها الطالب وهو يدرس."),
}
PAGE = 15


class Mood(StatesGroup):
    text = State()
    audio = State()


@router.callback_query(F.data == "manage_psychology")
async def menu(call: CallbackQuery) -> None:
    totals = {row["content_type"]: row["n"] for row in await db.all(
        "SELECT content_type, COUNT(*) AS n FROM admin_dynamic_content GROUP BY content_type")}
    await show(call, "🧠 <b>التحفيز والرزايل والأجواء</b>", kb(
        *[btn(f"{name} ({totals.get(kind, 0)})", f"mood_{key}_0", BLUE) for key, (kind, name, _) in KINDS.items()],
        back("admin_panel")))


async def listing(call: CallbackQuery, key: str, page: int) -> None:
    kind, name, about = KINDS[key]
    total = await db.value("SELECT COUNT(*) FROM admin_dynamic_content WHERE content_type = ?", kind)
    page = min(page, max((total - 1) // PAGE, 0))
    rows = await db.all("SELECT * FROM admin_dynamic_content WHERE content_type = ? ORDER BY id DESC LIMIT ? OFFSET ?",
                        kind, PAGE, page * PAGE)
    await show(call, f"{name}\n\n{about}" + ("\n\nاضغط على أي واحد حتى تشوفه أو تحذفه." if rows else ""), kb(
        btn("➕ أضف", f"add_dyn_{key}", GREEN),
        *[btn(clip(row["title"] or f"مقطع {row['id']}" if key == "vibe" else row["content_data"], 45),
              f"mood_see_{row['id']}") for row in rows],
        [btn("➡️ قبلها", f"mood_{key}_{page - 1}", BLUE) if page else None,
         btn("بعدها ⬅️", f"mood_{key}_{page + 1}", BLUE) if (page + 1) * PAGE < total else None],
        back("manage_psychology")))


@router.callback_query(F.data.regexp(r"^mood_(motivation|insult|vibe)_\d+$"))
async def open_list(call: CallbackQuery) -> None:
    _, key, page = call.data.split("_")
    await listing(call, key, int(page))


@router.callback_query(F.data.regexp(r"^mood_see_\d+$"))
async def see(call: CallbackQuery) -> None:
    row = await db.one("SELECT * FROM admin_dynamic_content WHERE id = ?", int(call.data.rsplit("_", 1)[1]))
    if not row:
        await menu(call)
        return
    key = next(key for key, (kind, _, _) in KINDS.items() if kind == row["content_type"])
    text = f"🎵 {esc(row['title'] or 'مقطع')}" if key == "vibe" else esc(row["content_data"])
    await show(call, text, kb(btn("▶️ اسمعه", f"play_vibe_{row['id']}", BLUE) if key == "vibe" else None,
                              btn("🗑 احذفه", f"mood_del_{row['id']}", RED), back(f"mood_{key}_0")))


@router.callback_query(F.data.regexp(r"^mood_del_\d+$"))
async def delete(call: CallbackQuery) -> None:
    item_id = int(call.data.rsplit("_", 1)[1])
    kind = await db.value("SELECT content_type FROM admin_dynamic_content WHERE id = ?", item_id)
    await db.run("DELETE FROM admin_dynamic_content WHERE id = ?", item_id)
    await toast(call, "🗑 انحذف")
    await listing(call, next((key for key, item in KINDS.items() if item[0] == kind), "motivation"), 0)


@router.callback_query(F.data.regexp(r"^add_dyn_(motivation|insult|vibe)$"))
async def ask_new(call: CallbackQuery, state: FSMContext) -> None:
    key = call.data.rsplit("_", 1)[1]
    await state.set_data({"key": key})
    if key == "vibe":
        await ask(call, state, Mood.audio, "🎧 دز المقطع (ملف صوت أو بصمة). تگدر تدز أكثر من واحد.", f"mood_{key}_0")
    else:
        await ask(call, state, Mood.text, "✍️ اكتبها. تگدر تدز أكثر من وحدة، كل وحدة برسالة.", f"mood_{key}_0")


@router.message(Mood.text, F.text)
async def got_text(message: Message, state: FSMContext) -> None:
    key = (await state.get_data())["key"]
    await db.run("INSERT INTO admin_dynamic_content (content_type, content_data) VALUES (?, ?)",
                 KINDS[key][0], message.text[:2000])
    await message.answer("✅ انحفظت. دز الثانية، أو اضغط «خلصت».", reply_markup=kb(btn("✅ خلصت", f"mood_{key}_0", GREEN)))


@router.message(Mood.audio, F.audio | F.voice)
async def got_audio(message: Message) -> None:
    file = message.audio or message.voice
    title = (message.audio and (message.audio.title or message.audio.file_name)) or message.caption
    await db.run("INSERT INTO admin_dynamic_content (content_type, content_data, title) VALUES ('vibe_audio', ?, ?)",
                 file.file_id, clip(title, 50) if title else None)
    await message.answer("✅ انحفظ المقطع. دز الثاني، أو اضغط «خلصت».",
                         reply_markup=kb(btn("✅ خلصت", "mood_vibe_0", GREEN)))
