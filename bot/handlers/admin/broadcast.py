"""الإذاعة: يدز الرسالة، يضبطها (زر، صوت، حركة)، يجربها على نفسه، وتمشي بالخلفية."""

import contextlib

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import broadcaster
from bot.database import db
from bot.handlers.admin.intake import board
from bot.ui import BLUE, GREEN, RED, ask, back, btn, clip, count, deliver, esc, kb, show, toast, web_link

router = Router()

EFFECTS = (None, "party", "fire", "heart", "like")
EFFECT_NAMES = {None: "بدون", "party": "🎉 قصاصات", "fire": "🔥 نار", "heart": "❤️ گلب", "like": "👍 إعجاب"}
ALBUM_ROOM = 10


class Cast(StatesGroup):
    message = State()
    confirm = State()
    button = State()


@router.callback_query(F.data.in_({"broad_msg", "broad_fwd"}))
async def ask_message(call: CallbackQuery, state: FSMContext) -> None:
    last = await db.one("SELECT * FROM broadcasts WHERE kind != 'daily' ORDER BY id DESC LIMIT 1")
    lines = ["📢 <b>إذاعة جديدة</b>", "", "دز الرسالة اللي تريدها توصل للكل: نص، صورة، فيديو، ملف، أو ألبوم صور.",
             "", "<i>بعدها تضبطها (زر رابط، بدون صوت، حركة) وتجربها على نفسك قبل ما تنذاع.</i>"]
    undo = None
    if last and await broadcaster.kept_messages(last["id"]):
        lines += ["", f"آخر إذاعة وصلت لـ {count(last['sent'], 'student')}."]
        undo = btn("🗑 احذف آخر إذاعة من عند الكل", f"cast_del_{last['id']}", RED)
    await state.set_data({"kind": "forward" if call.data == "broad_fwd" else "copy", "ids": []})
    await ask(call, state, Cast.message, "\n".join(lines), "owner_panel", undo)


@router.message(StateFilter(Cast.message, Cast.confirm))
async def got_message(message: Message, state: FSMContext, bot: Bot, user) -> None:
    """رسالة وحدة، أو ألبوم (صوره توصل وحدة وحدة). رسالة جديدة بعدها تبدل اللي قبلها."""
    data = await state.get_data()
    album = message.media_group_id
    same = bool(album) and album == data.get("album")
    await state.update_data(ids=[*data["ids"], message.message_id][:ALBUM_ROOM] if same else [message.message_id],
                            album=album)
    await state.set_state(Cast.confirm)

    async def present() -> None:
        if await state.get_state() != Cast.confirm.state:
            return
        now = await state.get_data()
        if now.get("panel"):  # صورة من الألبوم وصلت متأخرة: اللوحة القديمة تنشال
            with contextlib.suppress(TelegramAPIError):
                await bot.delete_message(user["user_id"], now["panel"])
        text, markup = panel(now, await broadcaster.audience(now["kind"]))
        await state.update_data(panel=(await bot.send_message(user["user_id"], text, reply_markup=markup)).message_id)

    board.later(user["user_id"], present)


def panel(data: dict, people: int | None = None) -> tuple[str, object]:
    forward, many = data["kind"] == "forward", len(data["ids"]) > 1
    silent, effect, button = data.get("silent"), data.get("effect"), data.get("button")
    lines = ["📢 <b>جاهزة للإذاعة</b>" + (f" (ألبوم {len(data['ids'])})" if many else ""), ""]
    if people is not None:
        lines = [lines[0], f"توصل لـ <b>{count(people, 'student')}</b>", ""]
    lines.append("📨 الشكل: " + ("توجيه، يبين اسم المصدر" if forward else "كأنها من البوت"))
    lines.append("🔔 الصوت: " + ("بدون صوت" if silent else "ويه إشعار"))
    if not many:
        lines.append(f"✨ الحركة: {EFFECT_NAMES[effect]}")
    if button and not forward and not many:
        lines.append(f"🔘 الزر: {esc(button['text'])}")
    can_button = not forward and not many
    return "\n".join(lines), kb(
        btn("👀 جربها عليّ أول", "cast_try", BLUE),
        [btn("↪️ خليها توجيه" if not forward else "📨 خليها من البوت", "cast_kind"),
         btn("🔔 رجّع الصوت" if silent else "🔕 بدون صوت", "cast_silent")],
        [btn("✨ غيّر الحركة", "cast_effect") if not many else None,
         (btn("🗑 شيل الزر", "cast_nobutton") if button else btn("🔘 أضف زر رابط", "cast_button")) if can_button else None],
        [back("owner_panel", "✖️ إلغاء"), btn("📢 ذيعها", "cast_go", GREEN)])


async def show_panel(event, state: FSMContext) -> None:
    data = await state.get_data()
    await show(event, *panel(data, await broadcaster.audience(data["kind"])))


@router.callback_query(Cast.confirm, F.data.in_({"cast_kind", "cast_silent", "cast_effect", "cast_nobutton"}),
                       flags={"keep": True})
async def change(call: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    if call.data == "cast_kind":
        await state.update_data(kind="copy" if data["kind"] == "forward" else "forward")
    elif call.data == "cast_silent":
        await state.update_data(silent=not data.get("silent"))
    elif call.data == "cast_effect":
        await state.update_data(effect=EFFECTS[(EFFECTS.index(data.get("effect")) + 1) % len(EFFECTS)])
    else:
        await state.update_data(button=None)
    await show_panel(call, state)


@router.callback_query(Cast.confirm, F.data == "cast_button", flags={"keep": True})
async def ask_button(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Cast.button, "🔘 <b>زر رابط جوه الإذاعة</b>\n\nدز اسم الزر والرابط، كل واحد بسطر:\n\n"
              "<code>اشترك بالقناة\nhttps://t.me/mychannel</code>", "cast_back")


@router.callback_query(Cast.button, F.data == "cast_back", flags={"keep": True})
async def back_to_panel(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(Cast.confirm)
    await show_panel(call, state)


@router.message(Cast.button, F.text)
async def got_button(message: Message, state: FSMContext) -> None:
    lines = [line.strip() for line in message.text.split("\n") if line.strip()]
    url = web_link(lines[-1]) if len(lines) >= 2 else None
    if not url:
        await message.answer("⚠️ سطرين: الاسم، وتحته الرابط. مثال:\n<code>اشترك بالقناة\nhttps://t.me/mychannel</code>")
        return
    await state.update_data(button={"text": clip(" ".join(lines[:-1]), 40), "url": url})
    await state.set_state(Cast.confirm)
    await show_panel(message, state)


def options_of(data: dict) -> dict:
    plain = data["kind"] == "copy" and len(data["ids"]) == 1
    return {"ids": data["ids"], "silent": bool(data.get("silent")),
            "effect": data.get("effect") if len(data["ids"]) == 1 else None,
            "button": data.get("button") if plain else None}


@router.callback_query(Cast.confirm, F.data == "cast_try", flags={"keep": True})
async def try_it(call: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    """نفس اللي يوصل للطالب بالضبط، بس لصاحب الإذاعة."""
    data = await state.get_data()
    with contextlib.suppress(TelegramAPIError):
        await call.message.delete()
    make = broadcaster.sender(bot, data["kind"], call.from_user.id, options_of(data))
    if await deliver(lambda: make(call.from_user.id)) != "sent":
        await bot.send_message(call.from_user.id, "⚠️ تليگرام ما قبل هالرسالة. دز غيرها.")
    text, markup = panel(data, await broadcaster.audience(data["kind"]))
    sent = await bot.send_message(call.from_user.id, f"👆 هيج توصل للطالب.\n\n{text}", reply_markup=markup)
    await state.update_data(panel=sent.message_id)


@router.callback_query(Cast.confirm, F.data == "cast_go", flags={"keep": True})
async def go(call: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    data = await state.get_data()
    await state.clear()  # ضغطة ثانية ما تلگه شي تذيعه
    await show(call, "📢 بدت الإذاعة. تگدر تكمل شغلك، وأخبرك من تخلص.")
    await broadcaster.start(bot, data["kind"], call.from_user.id, message_id=data["ids"][0], options=options_of(data))


@router.callback_query(F.data.regexp(r"^cast_stop_\d+$"))
async def stop(call: CallbackQuery) -> None:
    done = await broadcaster.cancel(int(call.data.rsplit("_", 1)[1]))
    await toast(call, "⏹ توگف بعد هالدفعة" if done else "خلصت أصلاً")


@router.callback_query(F.data.regexp(r"^cast_del_\d+$"))
async def delete_check(call: CallbackQuery) -> None:
    broadcast_id = int(call.data.rsplit("_", 1)[1])
    messages = await broadcaster.kept_messages(broadcast_id)
    if not messages:
        await toast(call, "ما بقى شي ينحذف: انحذفت، أو عدّى عليها يومين وتليگرام ما يحذف بعدها.", alert=True)
        return
    await show(call, f"🗑 <b>تحذف الإذاعة من عند الكل؟</b>\n\nتروح من محادثة كل طالب وصلته ({messages:,} رسالة). ما ترجع.",
               kb([back("owner_panel", "⬅️ لا"), btn("إي، احذفها", f"cast_wipe_{broadcast_id}", RED)]))


@router.callback_query(F.data.regexp(r"^cast_wipe_\d+$"))
async def delete(call: CallbackQuery, bot: Bot) -> None:
    if await broadcaster.forget(bot, int(call.data.rsplit("_", 1)[1])):
        await show(call, "🗑 دا أحذفها من عند الكل… أخبرك من تخلص.")
    else:
        await toast(call, "ما بقى شي ينحذف", alert=True)
