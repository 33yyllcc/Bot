"""إدارة قناة البوت: ربطها، النشر التلقائي، منشور بإيد المالك (هسه أو بوقت)، والمنشورات اللي نزلت."""

import contextlib
from datetime import datetime

from aiogram import Bot, F, Router
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import broadcaster, channel, chats, clock, membership, reports, updates
from bot.database import db
from bot.handlers.admin.intake import board
from bot.handlers.admin.setup import keep_channel, reach, target_of
from bot.store import store
from bot.ui import (
    LINE,
    RED,
    ask,
    back,
    btn,
    clip,
    deliver,
    esc,
    hour_text,
    kb,
    link,
    moment_in,
    show,
    time_in,
    toast,
    web_link,
)

router = Router()

ALBUM_ROOM = 10
SHOWN = 8
FAR = 60 * 86400  # أبعد موعد لمنشور
WHEN = ("اكتب الوقت: <code>8 م</code> أو <code>20:30</code>\n"
        "أو تاريخ ووقت: <code>01/06/2027 8 ص</code>")


class Post(StatesGroup):
    channel = State()
    message = State()
    confirm = State()
    button = State()
    when = State()


def stamp(at: int) -> str:
    day = datetime.fromtimestamp(at, clock.BAGHDAD)
    return f"{day.day}/{day.month} · {hour_text(at)}"


# ---------------------------------------------------------------- الصفحة

@router.callback_query(F.data == "hc_menu")
async def menu(call: CallbackQuery, bot: Bot) -> None:
    where = channel.home()
    if not where:
        await show(call, "📣 <b>إدارة القناة</b>\n\n"
                         "اربط قناة البوت، وهو يصير ينشر بيها:\n\n"
                         "🆕 التحديثات: شنو صار وشنو سوينا\n🏆 حصاد كل أسبوع: أكثر المتفاعلين، النقاط، والتيرات\n"
                         "🗓 حصاد كل شهر\n✍️ وأي منشور تريده، هسه أو بوقت تحدده\n\n"
                         "<i>القناة تنضاف وحدها للاشتراك الإجباري.</i>",
                   kb(btn("🔗 اربط القناة", "hc_link"), back("settings_main")))
        return
    try:
        me = await bot.get_chat_member(where["id"], bot.id)
        good = me.status == ChatMemberStatus.CREATOR or (
            me.status == ChatMemberStatus.ADMINISTRATOR and getattr(me, "can_post_messages", None) is not False)
        members = await bot.get_chat_member_count(where["id"])
    except TelegramAPIError:
        good, members = False, None
    forced = await _forced(where)
    waiting = await db.value("SELECT COUNT(*) FROM channel_posts WHERE status = 'wait'")
    sent = await db.value("SELECT COUNT(*) FROM channel_posts WHERE status = 'sent'")
    lines = ["📣 <b>إدارة القناة</b>", LINE, f"📢 <b>{esc(where['title'])}</b>"]
    if members:
        lines.append(f"👥 المشتركين: <b>{members:,}</b>")
    lines += ["✅ البوت أدمن ويگدر ينشر" if good else "⚠️ <b>البوت ما يگدر ينشر.</b> خليه أدمن وانطيه «نشر الرسائل»",
              f"🔒 الاشتراك الإجباري: <b>{'شغّال' if forced else 'طافي'}</b>", LINE, "🤖 <b>ينشر وحده</b>"]
    lines += [f"{'✅' if channel.wants(kind) else '⚪'} {name} · <i>{when}</i>"
              for kind, (name, when, _) in channel.AUTO.items()]
    lines += [LINE, f"📮 منشورات نزلت: <b>{sent}</b>" + (f" · تنتظر وقتها: <b>{waiting}</b>" if waiting else "")]
    await show(call, "\n".join(lines), kb(
        btn("✍️ انشر منشور جديد", "hc_post"),
        [btn("🆕 انشر آخر تحديث", "hc_see_updates"), btn("🤖 النشر التلقائي", "hc_auto")],
        [btn("🏆 انشر توب الأسبوع", "hc_see_week"), btn("🗓 انشر توب الشهر", "hc_see_month")],
        btn("📮 المنشورات والمواعيد", "hc_posts"),
        [btn("🔓 طفّي الإجباري" if forced else "🔒 خليها إجبارية", "hc_force"), btn("🔁 غيّر القناة", "hc_link")],
        btn("✂️ افصل القناة", "hc_cut", RED), back("settings_main")))


async def _forced(where: dict):
    return await db.one("SELECT * FROM channels WHERE channel_id = ?", str(where["id"]))


# ---------------------------------------------------------------- الربط

@router.callback_query(F.data == "hc_link")
async def choose(call: CallbackQuery, state: FSMContext) -> None:
    known = await chats.channels()
    await ask(call, state, Post.channel,
              "🔗 <b>اربط قناة البوت</b>\n\n1️⃣ خلي البوت أدمن بالقناة، وانطيه «نشر الرسائل».\n"
              "2️⃣ " + ("اختارها من الأزرار، أو " if known else "") +
              "دز معرفها (مثل <code>@mychannel</code>)، أو وجّه أي منشور منها.", "hc_menu",
              *[btn(f"📢 {row['title']}", f"hc_set_{row['chat_id']}") for row in known[:20]])


async def _connect(event, state: FSMContext, bot: Bot, target) -> None:
    answer = event.message.answer if isinstance(event, CallbackQuery) else event.answer
    found = await reach(bot, target)
    if isinstance(found, str):
        await answer(found)
        return
    chat, url = found
    if not url:
        await answer("⚠️ القناة خاصة، والبوت ما يگدر يسوي رابط دعوة إلها. انطيه صلاحية «إضافة مشتركين» وجرب من جديد.")
        return
    await state.clear()
    title = clip(chat.title or "القناة", 50)
    store.set(home_channel={"id": chat.id, "title": title, "url": url}, channel_version=updates.version())
    await keep_channel(str(chat.id), url, title)
    await chats.saw_channel(chat.id, title)
    await show(event, f"✅ <b>انربطت {esc(title)}</b>\n\nمن هسه البوت ينشر بيها التحديثات وحصاد كل أسبوع وشهر، "
                      "وصارت اشتراك إجباري لكل الطلاب.\n\nتبدي بأول منشور؟",
               kb(btn("🆕 انشر آخر تحديث", "hc_see_updates"), btn("✍️ منشور من عندي", "hc_post"),
                  back("hc_menu", "📣 إدارة القناة")))


@router.message(Post.channel)
async def got_channel(message: Message, state: FSMContext, bot: Bot) -> None:
    target = target_of(message)
    if target is None:
        await message.answer("⚠️ دز معرف القناة مثل <code>@mychannel</code>، أو وجّه منشور منها.")
        return
    await _connect(message, state, bot, target)


@router.callback_query(F.data.regexp(r"^hc_set_-?\d+$"))
async def picked(call: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    await _connect(call, state, bot, int(call.data[7:]))


@router.callback_query(F.data == "hc_force")
async def force(call: CallbackQuery, bot: Bot) -> None:
    if where := channel.home():
        if await _forced(where):
            await db.run("DELETE FROM channels WHERE channel_id = ?", str(where["id"]))
            membership.reset()
        else:
            await keep_channel(str(where["id"]), where["url"], where["title"])
    await menu(call, bot)


@router.callback_query(F.data == "hc_cut")
async def cut_check(call: CallbackQuery) -> None:
    await show(call, "✂️ <b>تفصل القناة؟</b>\n\nالبوت يوگف ينشر بيها. منشوراتها تبقى، واللي تنتظر وقتها تنلغي.\n"
                     "<i>الاشتراك الإجباري ما يتغير، تطفيه من زره.</i>",
               kb([back("hc_menu", "⬅️ لا"), btn("إي، افصلها", "hc_cut_yes", RED)]))


@router.callback_query(F.data == "hc_cut_yes")
async def cut(call: CallbackQuery, bot: Bot) -> None:
    store.set(home_channel=None, channel_version=None)
    await db.run("DELETE FROM channel_posts WHERE status = 'wait'")
    await toast(call, "✂️ انفصلت القناة")
    await menu(call, bot)


# ---------------------------------------------------------------- النشر التلقائي

@router.callback_query(F.data.regexp(r"^hc_auto(_\w+)?$"))
async def auto(call: CallbackQuery) -> None:
    kind = call.data.removeprefix("hc_auto").strip("_")
    if kind in channel.AUTO:
        channel.flip(kind)
    lines = ["🤖 <b>النشر التلقائي</b>", "<i>اضغط على أي واحد حتى تشغله أو تطفيه</i>", ""]
    lines += [f"{'✅' if channel.wants(key) else '⚪'} <b>{name}</b>\n     {when}"
              for key, (name, when, _) in channel.AUTO.items()]
    await show(call, "\n".join(lines), kb(
        *[btn(f"{'✅' if channel.wants(key) else '⚪'} {name}", f"hc_auto_{key}")
          for key, (name, _, _) in channel.AUTO.items()], back("hc_menu")))


async def _ready(kind: str) -> str:
    """نص المنشور مثل ما ينزل. فارغ: ماكو شي ينشر."""
    if kind == "updates":
        return next((text for title, body in updates.news()[:5] if (text := updates.poster(title, body))), "")
    report = await reports.make(kind)
    return reports.for_channel(report, over=False) if report.scores else ""


@router.callback_query(F.data.regexp(r"^hc_see_(updates|week|month)$"))
async def preview(call: CallbackQuery) -> None:
    text = await _ready(call.data[7:])
    if not text:
        await toast(call, "بعد ماكو شي ينشر: محد جمع نقاط بهالمدة.", alert=True)
        return
    await show(call, text, kb([back("hc_menu", "✖️ إلغاء"), btn("📣 انشره بالقناة", f"hc_put_{call.data[7:]}")]))


@router.callback_query(F.data.regexp(r"^hc_put_(updates|week|month)$"))
async def put(call: CallbackQuery, bot: Bot) -> None:
    kind = call.data[7:]
    text = await _ready(kind)
    good = bool(text) and await channel.post(bot, kind, text, await channel.open_bot(bot))
    await show(call, "✅ <b>نزل بالقناة.</b>" if good else
               "⚠️ <b>ما نزل.</b> تأكد إن القناة مربوطة والبوت أدمن بيها وعنده «نشر الرسائل».",
               kb(_open_channel(), back("hc_menu", "📣 إدارة القناة")))


def _open_channel():
    where = channel.home()
    return link("👀 شوف القناة", where["url"]) if where else None


# ---------------------------------------------------------------- منشور من المالك

@router.callback_query(F.data == "hc_post")
async def ask_post(call: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    if not channel.home():
        await menu(call, bot)
        return
    await state.set_data({"ids": [], "bot_button": True})
    await ask(call, state, Post.message, "✍️ <b>منشور جديد للقناة</b>\n\nدز المنشور مثل ما تريده يطلع: كلام، صورة، فيديو، "
                                         "ملف، أو ألبوم. التنسيق يبقى مثل ما هو.\n\n<i>بعدها تختار الزر والتثبيت والوقت، "
                                         "وتشوفه قبل ما ينزل.</i>", "hc_menu")


@router.message(StateFilter(Post.message, Post.confirm))
async def got_post(message: Message, state: FSMContext, bot: Bot, user) -> None:
    """رسالة وحدة أو ألبوم. رسالة جديدة بعدها تبدل اللي قبلها."""
    data = await state.get_data()
    album = message.media_group_id
    same = bool(album) and album == data.get("album")
    note = message.text or message.caption or ("ألبوم" if album else "منشور")
    await state.update_data(ids=[*data["ids"], message.message_id][:ALBUM_ROOM] if same else [message.message_id],
                            album=album, note=data.get("note") if same else clip(note, 60))
    await state.set_state(Post.confirm)

    async def present() -> None:
        if await state.get_state() != Post.confirm.state:
            return
        now = await state.get_data()
        if now.get("panel"):
            with contextlib.suppress(TelegramAPIError):
                await bot.delete_message(user["user_id"], now["panel"])
        text, markup = panel(now)
        await state.update_data(panel=(await bot.send_message(user["user_id"], text, reply_markup=markup)).message_id)

    board.later(user["user_id"], present)


def panel(data: dict) -> tuple[str, object]:
    many, button = len(data["ids"]) > 1, data.get("button")
    shown = "ماكو (الألبوم ما يقبل أزرار)" if many else (
        esc(button["text"]) if button else "«ادخل البوت»" if data.get("bot_button") else "بدون")
    where = channel.home() or {"title": "؟"}
    return "\n".join([
        "📣 <b>جاهز للنشر</b>" + (f" (ألبوم {len(data['ids'])})" if many else ""), LINE,
        f"📢 القناة: <b>{esc(where['title'])}</b>", f"🔘 الزر: {shown}",
        f"📌 التثبيت: {'شغّال' if data.get('pin') else 'طافي'}",
        f"🔔 الإشعار: {'بدون صوت' if data.get('silent') else 'ويه صوت'}"]), kb(
        btn("👀 شوفه قبل", "hc_try"),
        [btn("📌 شيل التثبيت" if data.get("pin") else "📌 ثبّته", "hc_flip_pin"),
         btn("🔔 رجّع الصوت" if data.get("silent") else "🔕 بدون صوت", "hc_flip_silent")],
        None if many else [btn("🔘 زر رابط من عندي", "hc_button"),
                           btn("🚫 بدون زر" if button or data.get("bot_button") else "🤖 زر البوت", "hc_flip_button")],
        btn("⏰ انشره بوقت", "hc_when"), [back("hc_menu", "✖️ إلغاء"), btn("📣 انشره هسه", "hc_go")])


@router.callback_query(Post.confirm, F.data.regexp(r"^hc_flip_(pin|silent|button)$"), flags={"keep": True})
async def change(call: CallbackQuery, state: FSMContext) -> None:
    data, what = await state.get_data(), call.data[8:]
    if what == "button":
        await state.update_data(bot_button=not (data.get("button") or data.get("bot_button")), button=None)
    else:
        await state.update_data(**{what: not data.get(what)})
    await show(call, *panel(await state.get_data()))


@router.callback_query(Post.confirm, F.data == "hc_button", flags={"keep": True})
async def ask_button(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Post.button, "🔘 <b>زر رابط تحت المنشور</b>\n\nدز اسم الزر والرابط، كل واحد بسطر:\n\n"
                                        "<code>سجل هنا\nhttps://t.me/mychannel</code>", "hc_back")


@router.callback_query(Post.confirm, F.data == "hc_when", flags={"keep": True})
async def ask_when(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Post.when, f"⏰ <b>شوكت ينزل؟</b>\n\n{WHEN}", "hc_back")


@router.callback_query(StateFilter(Post.button, Post.when), F.data == "hc_back", flags={"keep": True})
async def back_to_panel(call: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(Post.confirm)
    await show(call, *panel(await state.get_data()))


@router.message(Post.button, F.text)
async def got_button(message: Message, state: FSMContext) -> None:
    lines = [line.strip() for line in message.text.split("\n") if line.strip()]
    url = web_link(lines[-1]) if len(lines) >= 2 else None
    if not url:
        await message.answer("⚠️ سطرين: الاسم، وتحته الرابط. مثال:\n<code>سجل هنا\nhttps://t.me/mychannel</code>")
        return
    await state.update_data(button={"text": clip(" ".join(lines[:-1]), 40), "url": url}, bot_button=False)
    await state.set_state(Post.confirm)
    await show(message, *panel(await state.get_data()))


async def options_of(bot: Bot, data: dict) -> dict:
    button = data.get("button")
    if not button and data.get("bot_button"):
        plain = (await channel.open_bot(bot)).inline_keyboard[0][0]
        button = {"text": plain.text, "url": plain.url}
    return {"ids": data["ids"], "silent": bool(data.get("silent")), "pin": bool(data.get("pin")),
            "note": data.get("note"), "button": button if len(data["ids"]) == 1 else None}


@router.callback_query(Post.confirm, F.data == "hc_try", flags={"keep": True})
async def try_it(call: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    data = await state.get_data()
    with contextlib.suppress(TelegramAPIError):
        await call.message.delete()
    make = broadcaster.sender(bot, "copy", call.from_user.id, await options_of(bot, data))
    if await deliver(lambda: make(call.from_user.id)) != "sent":
        await bot.send_message(call.from_user.id, "⚠️ تليگرام ما قبل هالرسالة. دز غيرها.")
    text, markup = panel(data)
    sent = await bot.send_message(call.from_user.id, f"👆 هيج يطلع بالقناة.\n\n{text}", reply_markup=markup)
    await state.update_data(panel=sent.message_id)


@router.callback_query(Post.confirm, F.data == "hc_go", flags={"keep": True})
async def go(call: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    data = await state.get_data()
    await state.clear()  # ضغطة ثانية ما تنشره مرتين
    good = await channel.publish(bot, call.from_user.id, await options_of(bot, data))
    await show(call, "✅ <b>نزل المنشور بالقناة.</b>" if good else
               "⚠️ <b>ما نزل المنشور.</b> تأكد إن البوت أدمن بالقناة وعنده «نشر الرسائل».",
               kb(_open_channel(), btn("✍️ منشور ثاني", "hc_post"), back("hc_menu", "📣 إدارة القناة")))


@router.message(Post.when, F.text)
async def got_when(message: Message, state: FSMContext, bot: Bot, user) -> None:
    at = moment_in(message.text) or time_in(message.text)
    if not at or not clock.epoch() < at < clock.epoch() + FAR:
        await message.answer(f"⚠️ ما فهمت الوقت، أو فات، أو أبعد من شهرين.\n{WHEN}")
        return
    data = await state.get_data()
    await state.clear()
    await channel.later(user["user_id"], await options_of(bot, data), at)
    await message.answer(f"⏰ <b>انحفظ. ينزل وحده {stamp(at)}</b>\n\n"
                         "<i>خلي رسالة المنشور بهالمحادثة لا تمسحها: البوت ينسخها من هنا.</i>",
                         reply_markup=kb(btn("📮 المنشورات والمواعيد", "hc_posts"), back("hc_menu", "📣 إدارة القناة")))


# ---------------------------------------------------------------- اللي نزل واللي ينتظر

@router.callback_query(F.data == "hc_posts")
async def posts(call: CallbackQuery) -> None:
    waiting = await db.all("SELECT * FROM channel_posts WHERE status = 'wait' ORDER BY at LIMIT ?", SHOWN)
    sent = await db.all("SELECT * FROM channel_posts WHERE status = 'sent' ORDER BY id DESC LIMIT ?", SHOWN)
    lines = ["📮 <b>المنشورات والمواعيد</b>", LINE]
    if waiting:
        lines += ["⏰ <b>تنتظر وقتها</b>", *[f"• {stamp(row['at'])} · {esc(row['note'])}" for row in waiting], LINE]
    lines += ["✅ <b>آخر اللي نزل</b>", *[f"• {stamp(row['at'])} · {esc(row['note'])}" for row in sent]] if sent else [
        "بعد ما نزل شي."]
    if waiting or sent:
        lines += [LINE, "<i>اضغط على أي منشور حتى تحذفه.</i>"]
    await show(call, "\n".join(lines), kb(
        *[btn(f"⏰ {clip(row['note'], 40)}", f"hc_del_{row['id']}") for row in waiting],
        *[btn(f"🗑 {clip(row['note'], 40)}", f"hc_del_{row['id']}", RED) for row in sent],
        btn("✍️ منشور جديد", "hc_post"), back("hc_menu")))


@router.callback_query(F.data.regexp(r"^hc_del_\d+$"))
async def delete_check(call: CallbackQuery) -> None:
    row = await db.one("SELECT * FROM channel_posts WHERE id = ?", int(call.data[7:]))
    if not row:
        await posts(call)
        return
    ask_it = "تلغي هالمنشور؟" if row["status"] == "wait" else "تحذف هالمنشور من القناة؟"
    await show(call, f"🗑 <b>{ask_it}</b>\n\n{stamp(row['at'])} · {esc(row['note'])}",
               kb([back("hc_posts", "⬅️ لا"), btn("إي", f"hc_wipe_{row['id']}", RED)]))


@router.callback_query(F.data.regexp(r"^hc_wipe_\d+$"))
async def delete(call: CallbackQuery, bot: Bot) -> None:
    row = await db.one("SELECT * FROM channel_posts WHERE id = ?", int(call.data[8:]))
    if row:
        good = await channel.erase(bot, row)
        await toast(call, "🗑 راح" if good else "تليگرام ما قبل يحذفه. احذفه من القناة بإيدك.", alert=not good)
    await posts(call)


