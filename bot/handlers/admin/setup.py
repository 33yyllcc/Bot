"""إعدادات المالك: الكليشات، القنوات، «عن البوت»، والمواعيد."""

import contextlib

from aiogram import Bot, F, Router
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import clock, membership, screens
from bot.database import db
from bot.store import store
from bot.texts import ABOUT, HOME, JOIN, WELCOME
from bot.ui import (
    BLUE,
    CAPTION_LIMIT,
    GREEN,
    RED,
    ask,
    back,
    btn,
    clip,
    date_in,
    esc,
    fixed,
    kb,
    show,
    toast,
    web_link,
)

router = Router()

TEXT_ROOM = 3400  # مجال لباقي كلام الشاشة ضمن حد تليگرام (4096)

# الكليشات: (اسمها، الافتراضي، مفتاح الصورة، تقبل {name})
TEXTS = {
    "welcome": ("الترحيب الأول", WELCOME, "welcome_photo", True),
    "main": ("كليشة القائمة الرئيسية", HOME, None, True),
    "sub": ("كليشة الاشتراك الإجباري", JOIN, "sub_photo", False),
    "about": ("نبذة «عن البوت»", ABOUT, "about_media", False),
}
DATES = {"exam": ("exam_date", "أول يوم وزاري", "يطلع للطلاب بالقائمة: كم يوم باقي."),
         "results": ("results_date", "يوم النتائج", "يطلع خيار جاهز بكبسولة الزمن.")}


class Setup(StatesGroup):
    text = State()
    channel = State()
    channel_url = State()
    channel_title = State()
    date = State()
    link_title = State()
    link_url = State()
    page_title = State()
    page_text = State()


@router.callback_query(F.data == "settings_main")
async def menu(call: CallbackQuery) -> None:
    channels = await db.value("SELECT COUNT(*) FROM channels WHERE COALESCE(goal, 0) = 0")
    await show(call, "⚙️ <b>إعدادات البوت</b>", kb(
        [btn("👋 الترحيب", "text_welcome"), btn("🏠 القائمة", "text_main")],
        [btn(f"📢 القنوات ({channels})", "set_channels"), btn("🔒 كليشة الاشتراك", "text_sub")],
        btn("📣 إدارة القناة", "hc_menu"),
        [btn("⏳ العد التنازلي", "cd_menu"), btn("ℹ️ عن البوت", "set_about_us")],
        [btn("📅 يوم الوزاري", "date_exam"), btn("🎓 يوم النتائج", "date_results")],
        btn("🛡 حماية المحاضرات: شغّالة" if store.get("protect_files") else "🛡 حماية المحاضرات: طافية", "protect_menu"),
        back("owner_panel")))


@router.callback_query(F.data.in_({"protect_menu", "protect_flip"}))
async def protect(call: CallbackQuery) -> None:
    if call.data == "protect_flip":
        store.set(protect_files=None if store.get("protect_files") else True)
    on = bool(store.get("protect_files"))
    await show(call, "🛡 <b>حماية المحاضرات</b>\n\nمن تشتغل، الطالب يفتح المحاضرة ويقراها بالبوت، بس ما يگدر يوجهها "
                     "لأحد ولا يحفظها بتلفونه، وتليگرام يمنع تصويرها بأكثر التلفونات. فاللي يريدها يدخل البوت.\n\n"
                     "<i>تمشي على اللي ينرسل من هسه. واللي توصله قبل يبقى مثل ما هو.</i>\n\n"
                     f"هسه: <b>{'✅ شغّالة' if on else '⚪ طافية'}</b>",
               kb(btn("⏹ طفّيها" if on else "✅ شغّلها", "protect_flip"), back("settings_main")))


# ---------------------------------------------------------------- الكليشات

@router.callback_query(F.data.regexp(r"^text_(welcome|main|sub|about)$"))
async def text_screen(call: CallbackQuery, state: FSMContext) -> None:
    key = call.data[5:]
    name, default, photo, named = TEXTS[key]
    await state.set_state(Setup.text)
    await state.set_data({"key": key})
    media = {None: "", "about_media": " أو صورة أو فيديو وياها كلام"}.get(photo, " أو صورة وياها كلام")
    now = store.get(f"{key}_text", default)
    if "<blockquote" not in now:  # تليگرام ما يقبل اقتباس داخل اقتباس
        now = f"<blockquote expandable>{now}</blockquote>"
    hint = ""
    if named:
        hint = ("\n\n<b>كلمات تتبدل وحدها:</b>\n<code>{name}</code> اسم الطالب\n<code>{hello}</code> تحية حسب الوقت "
                "(صباح الخير، مساء الخير)")
        hint += "\n<code>{quote}</code> حكمة اليوم من قائمة التحفيز" if key == "main" else ""
    await show(call, f"✏️ <b>{name}</b>\n\n<b>الحالي:</b>\n{now}\n\n"
                     f"دز نص جديد{media}. التنسيق (عريض، رابط…) يبقى مثل ما تكتبه.{hint}",
               kb(btn("↩️ رجّع الافتراضي", f"text_reset_{key}", RED) if store.get(f"{key}_text") else None,
                  back("settings_main", "✖️ إلغاء")))


@router.message(Setup.text, F.text | F.photo | F.video)
async def got_text(message: Message, state: FSMContext, user) -> None:
    key = (await state.get_data()).get("key")
    name, _, photo_key, _ = TEXTS[key]
    if (message.photo and not photo_key) or (message.video and key != "about"):
        await message.answer("⚠️ هالكليشة نص بس.")
        return
    text = message.html_text or ""
    if len(text) > TEXT_ROOM:
        await message.answer("⚠️ النص طويل هواية. خليه أقصر.")
        return
    if photo_key and (message.photo or message.video) and len(text) > CAPTION_LIMIT:
        await message.answer("⚠️ الكلام ويه الصورة طويل. خليه أقصر شوية.")
        return
    if key == "about":
        media = message.photo[-1].file_id if message.photo else message.video.file_id if message.video else None
        store.set(about_text=text, about_media=media,
                  about_media_type="photo" if message.photo else "video" if message.video else None)
    else:
        store.set(**{f"{key}_text": text})
        if photo_key:
            store.set(**{photo_key: message.photo[-1].file_id if message.photo else None})
    await state.clear()
    await message.answer(f"✅ انحفظت «{name}». هيج تطلع للطالب 👇")
    if key == "welcome":
        await screens.welcome(message, user)
    elif key == "sub":
        await screens.join(message, await membership.channels())
    else:
        await message.answer(screens.fill(text, user) if text else "(بدون نص)")
    await message.answer("تريد تعدل شي ثاني؟", reply_markup=kb(back("settings_main", "⚙️ الإعدادات")))


@router.callback_query(F.data.regexp(r"^text_reset_(welcome|main|sub|about)$"))
async def reset_text(call: CallbackQuery) -> None:
    key = call.data.rsplit("_", 1)[1]
    store.set(**{f"{key}_text": None})
    if key == "about":
        store.set(about_media=None, about_media_type=None)
    elif TEXTS[key][2]:
        store.set(**{TEXTS[key][2]: None})
    await toast(call, "↩️ رجعت الكليشة الافتراضية")
    await menu(call)


# ---------------------------------------------------------------- المواعيد

@router.callback_query(F.data.regexp(r"^date_(exam|results)$"))
async def ask_date(call: CallbackQuery, state: FSMContext) -> None:
    key, name, about = DATES[call.data[5:]]
    now = store.get(key)
    await state.set_data({"which": call.data[5:]})
    await ask(call, state, Setup.date, f"📅 <b>{name}</b>\n{about}\n\nالحالي: <b>{now or 'ما محدد'}</b>\n"
              "اكتب التاريخ يوم/شهر/سنة.", "settings_main",
              btn("🗑 شيله", f"date_clear_{call.data[5:]}", RED) if now else None)


@router.message(Setup.date, F.text)
async def got_date(message: Message, state: FSMContext) -> None:
    day = date_in(message.text)
    if not day or day < clock.today():
        await message.answer("⚠️ اكتب تاريخ جاي، مثال: <code>01/06/2027</code>")
        return
    key, name, _ = DATES[(await state.get_data())["which"]]
    store.set(**{key: day.isoformat()})
    await state.clear()
    await message.answer(f"✅ {name}: <b>{day.isoformat()}</b>", reply_markup=kb(back("settings_main", "⚙️ الإعدادات")))


@router.callback_query(F.data.regexp(r"^date_clear_(exam|results)$"))
async def clear_date(call: CallbackQuery) -> None:
    store.set(**{DATES[call.data.rsplit("_", 1)[1]][0]: None})
    await menu(call)


# ---------------------------------------------------------------- قنوات الاشتراك

@router.callback_query(F.data == "set_channels")
async def channels(call: CallbackQuery, bot: Bot) -> None:
    """القنوات ويه حالتها هسه: البوت أدمن بيها؟ كم مشترك؟ وكم واحد اشترك عن طريق البوت."""
    states = await membership.health(bot, await membership.permanent())
    lines = ["📢 <b>قنوات الاشتراك الإجباري</b>", ""]
    for state in states:
        row = state["row"]
        facts = [f"{state['members']:,} مشترك"] if state["members"] else []
        if row["joined"]:
            facts.append(f"اشتركوا من البوت: {row['joined']:,}")
        lines.append(f"{'✅' if state['ok'] else '⚠️'} <b>{esc(row['title'] or row['channel_id'])}</b>"
                     + (f"\n     {' · '.join(facts)}" if facts else ""))
        if not state["ok"]:
            lines.append("     <i>البوت مو أدمن بيها، فالطلاب يدخلون بدونها. رجّعه أدمن.</i>")
    if not states:
        lines.append("ماكو قنوات. الطلاب يدخلون مباشرة.")
    if funded := len(await membership.promos()):
        lines += ["", f"💰 وياها {funded} قناة ممولة (من 👑 لوحة المالك ← 💰 تمويل)."]
    lines += ["", "<i>أسهل طريقة تضيف قناة: خلي البوت أدمن بيها، ويوصلك زر الإضافة هنا.</i>"]
    await show(call, "\n".join(lines), kb(
        *[btn(f"{'📢' if state['ok'] else '⚠️'} {state['row']['title'] or state['row']['channel_id']}", f"ch_open_{index}")
          for index, state in enumerate(states)],
        [btn("➕ أضف قناة", "add_channel"), btn("🔄 افحص من جديد", "set_channels") if states else None],
        back("settings_main")))


async def _channel(call: CallbackQuery):
    rows, index = await membership.permanent(), int(call.data.rsplit("_", 1)[1])
    return rows[index] if index < len(rows) else None


@router.callback_query(F.data.regexp(r"^ch_open_\d+$"))
async def channel_screen(call: CallbackQuery, bot: Bot) -> None:
    row = await _channel(call)
    if not row:
        await channels(call, bot)
        return
    index = call.data.rsplit("_", 1)[1]
    await show(call, f"📢 <b>{esc(row['title'] or row['channel_id'])}</b>\n<code>{esc(row['channel_id'])}</code>\n"
                     f"{esc(row['url'])}", kb([btn("✏️ اسم الزر", f"ch_title_{index}"),
                                              btn("🗑 احذفها", f"ch_del_{index}", RED)], back("set_channels")))


@router.callback_query(F.data.regexp(r"^ch_del_\d+$"))
async def delete_channel(call: CallbackQuery, bot: Bot) -> None:
    row = await _channel(call)
    if row:
        await db.run("DELETE FROM channels WHERE channel_id = ?", row["channel_id"])
        membership.reset()
        await toast(call, "🗑 انحذفت القناة")
    await channels(call, bot)


@router.callback_query(F.data.regexp(r"^ch_title_\d+$"))
async def ask_channel_title(call: CallbackQuery, state: FSMContext) -> None:
    row = await _channel(call)
    if row:
        await state.set_data({"channel": row["channel_id"]})
        await ask(call, state, Setup.channel_title, "✏️ شنو ينكتب على زر القناة؟", "set_channels")


@router.message(Setup.channel_title, F.text)
async def got_channel_title(message: Message, state: FSMContext) -> None:
    channel = (await state.get_data())["channel"]
    await db.run("UPDATE channels SET title = ? WHERE channel_id = ?", clip(message.text, 50), channel)
    await state.clear()
    await message.answer("✅ انحفظ.", reply_markup=kb(back("set_channels", "📢 القنوات")))


@router.callback_query(F.data == "add_channel")
async def ask_channel(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Setup.channel,
              "➕ <b>إضافة قناة</b>\n\n1️⃣ خلي البوت أدمن بالقناة.\n"
              "2️⃣ دز معرفها (مثل <code>@mychannel</code>)، أو وجّه أي منشور منها لهنا.", "set_channels")


async def reach(bot: Bot, target) -> tuple[object, str | None] | str:
    """(القناة، رابطها) إذا البوت أدمن بيها، وإلا جملة تگول شنو الناقص."""
    try:
        chat = await bot.get_chat(target)
        me = await bot.get_chat_member(chat.id, bot.id)
    except TelegramAPIError:
        return "⚠️ ما گدرت أوصل للقناة. تأكد من المعرف، وإن البوت أدمن بيها، وجرب مرة ثانية."
    if me.status not in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR):
        return "⚠️ البوت مو أدمن بالقناة. ضيفه أدمن وارجع دزها."
    link = f"https://t.me/{chat.username}" if chat.username else chat.invite_link
    if not link:
        with contextlib.suppress(TelegramAPIError):
            link = (await bot.create_chat_invite_link(chat.id)).invite_link
    return chat, link


def target_of(message: Message):
    """القناة اللي يقصدها: من منشور موجّه منها، أو رقمها، أو معرفها، أو رابطها العام."""
    origin = getattr(message.forward_origin, "chat", None)
    raw = (message.text or "").strip()
    url = web_link(raw) if raw and not raw.lstrip("-").isdigit() else None
    target = origin.id if origin else raw if raw.lstrip("-").isdigit() else None
    if target is None and url and "t.me/" in url and "+" not in url:
        target = "@" + url.split("t.me/", 1)[1].split("/")[0].split("?")[0]
    return target


@router.message(Setup.channel)
async def got_channel(message: Message, state: FSMContext, bot: Bot) -> None:
    target = target_of(message)
    if target is None:
        await message.answer("⚠️ دز معرف القناة مثل <code>@mychannel</code>، أو وجّه منشور منها.")
        return
    found = await reach(bot, target)
    if isinstance(found, str):
        await message.answer(found)
        return
    chat, link = found
    if not link:
        await state.set_data({"channel": str(chat.id), "title": chat.title})
        await ask(message, state, Setup.channel_url, "🔗 القناة خاصة. دز رابط الدعوة مالتها.", "set_channels")
        return
    await _save_channel(message, state, str(chat.id), link, chat.title)


@router.callback_query(F.data.regexp(r"^ch_add_(-?\d+|no)$"))
async def add_offered(call: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    """الزر اللي يوصل للمالك أول ما يخلي البوت أدمن بقناة."""
    target = call.data[7:]
    if target == "no":
        await show(call, "تمام، ما ضفتها. تگدر تضيفها بعدين من ⚙️ الإعدادات ← 📢 القنوات.")
        return
    found = await reach(bot, int(target))
    if isinstance(found, str):
        await toast(call, found, alert=True)
        return
    chat, link = found
    if not link:
        await state.set_data({"channel": str(chat.id), "title": chat.title})
        await ask(call, state, Setup.channel_url, "🔗 القناة خاصة. دز رابط الدعوة مالتها.", "set_channels")
        return
    await keep_channel(str(chat.id), link, chat.title)
    await show(call, f"✅ انضافت <b>{esc(chat.title or 'القناة')}</b>. من هسه لازم الطلاب يشتركون بيها.",
               kb(back("set_channels", "📢 القنوات")))


@router.message(Setup.channel_url, F.text)
async def got_channel_url(message: Message, state: FSMContext) -> None:
    url, data = web_link(message.text), await state.get_data()
    if not url or "t.me/" not in url:
        await message.answer("⚠️ دز رابط دعوة تليگرام، مثال: <code>https://t.me/+AbCdEf</code>")
        return
    await _save_channel(message, state, data["channel"], url, data["title"])


async def keep_channel(channel_id: str, url: str, title: str | None) -> None:
    """القناة تصير اشتراك إجباري دائم."""
    await db.run("""INSERT INTO channels (channel_id, url, title) VALUES (?, ?, ?)
                    ON CONFLICT(channel_id) DO UPDATE SET url = excluded.url, title = excluded.title, goal = 0""",
                 channel_id, url, clip(title or "القناة", 50))
    membership.reset()


async def _save_channel(message: Message, state: FSMContext, channel_id: str, url: str, title: str | None) -> None:
    await keep_channel(channel_id, url, title)
    await state.clear()
    await message.answer(f"✅ انضافت <b>{esc(title or 'القناة')}</b>. من هسه لازم الطلاب يشتركون بيها.",
                         reply_markup=kb(back("set_channels", "📢 القنوات")))


# ---------------------------------------------------------------- عن البوت

@router.callback_query(F.data == "set_about_us")
async def about(call: CallbackQuery) -> None:
    pages = await db.all("SELECT id, btn_title FROM about_bot_buttons ORDER BY id")
    links = store.get("about_url_buttons", [])
    color = store.get("about_color")
    await show(call, "ℹ️ <b>قسم «عن البوت»</b>\n\nصفحات تنفتح داخل البوت، وأزرار روابط. اضغط على أي واحد حتى تحذفه.", kb(
        btn("✏️ النبذة", "text_about"),
        *[btn(f"🗑 صفحة: {page['btn_title']}", f"abt_del_{page['id']}", RED) for page in pages],
        *[btn(f"🗑 رابط: {item['title']}", f"abt_unlink_{index}", RED) for index, item in enumerate(links)],
        [btn("➕ صفحة", "abt_add_page"), btn("➕ رابط", "add_about_url")],
        [fixed(btn(("● " if color == value else "") + name, f"ab_color_{value or 'default'}"), value)
         for name, value in (("أزرق", BLUE), ("أخضر", GREEN), ("أحمر", RED), ("حسب الترتيب", None))],
        back("settings_main")))


@router.callback_query(F.data.regexp(r"^ab_color_(primary|success|danger|default)$"))
async def about_color(call: CallbackQuery) -> None:
    color = call.data.rsplit("_", 1)[1]
    store.set(about_color=None if color == "default" else color)
    await toast(call, "🎨 تغير لون زر «عن البوت»")
    await about(call)


@router.callback_query(F.data == "add_about_url")
async def ask_link_title(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Setup.link_title, "✍️ شنو اسم الزر؟ مثال: <i>قناة الأستاذ</i>", "set_about_us")


@router.message(Setup.link_title, F.text)
async def got_link_title(message: Message, state: FSMContext) -> None:
    await state.set_data({"title": clip(message.text, 50)})
    await ask(message, state, Setup.link_url, "🔗 دز الرابط.", "set_about_us")


@router.message(Setup.link_url, F.text)
async def got_link_url(message: Message, state: FSMContext) -> None:
    url = web_link(message.text)
    if not url:
        await message.answer("⚠️ الرابط مو صحيح. مثال: <code>https://t.me/mychannel</code>")
        return
    title = (await state.get_data())["title"]
    store.set(about_url_buttons=[*store.get("about_url_buttons", []), {"title": title, "url": url}])
    await state.clear()
    await message.answer("✅ انضاف الرابط.", reply_markup=kb(back("set_about_us", "ℹ️ عن البوت")))


@router.callback_query(F.data.regexp(r"^abt_unlink_\d+$"))
async def remove_link(call: CallbackQuery) -> None:
    links, index = list(store.get("about_url_buttons", [])), int(call.data.rsplit("_", 1)[1])
    if index < len(links):
        links.pop(index)
        store.set(about_url_buttons=links)
        await toast(call, "🗑 انحذف الرابط")
    await about(call)


@router.callback_query(F.data == "abt_add_page")
async def ask_page_title(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Setup.page_title, "✍️ شنو عنوان الصفحة؟ مثال: <i>أسئلة شائعة</i>", "set_about_us")


@router.message(Setup.page_title, F.text)
async def got_page_title(message: Message, state: FSMContext) -> None:
    await state.set_data({"title": clip(message.text, 50)})
    await ask(message, state, Setup.page_text, "📄 دز نص الصفحة. التنسيق يبقى مثل ما تكتبه.", "set_about_us")


@router.message(Setup.page_text, F.text)
async def got_page_text(message: Message, state: FSMContext) -> None:
    if len(message.html_text) > TEXT_ROOM:
        await message.answer("⚠️ النص طويل هواية. خليه أقصر، أو سويه صفحتين.")
        return
    title = (await state.get_data())["title"]
    await db.run("INSERT INTO about_bot_buttons (btn_title, btn_content) VALUES (?, ?)", title, message.html_text)
    await state.clear()
    await message.answer("✅ انضافت الصفحة.", reply_markup=kb(back("set_about_us", "ℹ️ عن البوت")))


@router.callback_query(F.data.regexp(r"^abt_del_\d+$"))
async def remove_page(call: CallbackQuery) -> None:
    await db.run("DELETE FROM about_bot_buttons WHERE id = ?", int(call.data.rsplit("_", 1)[1]))
    await toast(call, "🗑 انحذفت الصفحة")
    await about(call)
