"""أخبار تليگرام عن العضوية: طالب دخل قناة الاشتراك أو طلع منها، واحد حظر البوت، أو البوت تغيرت صلاحيته بقناة.

هذني ما تجي من محادثة الطالب، فما تمر بطبقات التسجيل والاشتراك.
"""

import contextlib

from aiogram import Bot, Router
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError
from aiogram.types import ChatMemberUpdated

from bot import chats, membership, people, room_board, rooms, screens
from bot.config import config
from bot.database import db
from bot.handlers import telegram_groups
from bot.handlers.start import after_entry, goes_direct
from bot.ui import Inbox, btn, esc, kb, notify

router = Router()

ADMIN = (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)


@router.chat_member()
async def member_moved(update: ChatMemberUpdated, bot: Bot) -> None:
    channel = await membership.channel_of(update.chat)
    if not channel:
        return
    user_id = update.new_chat_member.user.id
    if not membership.inside(update.new_chat_member):
        membership.left_channel(user_id)
        await out_of_room(bot, user_id)
        return
    if membership.inside(update.old_chat_member):
        return  # تغيرت صلاحيته بس
    screen = membership.screen_of(user_id)
    await membership.joined(bot, channel, user_id)
    if not screen:
        return  # ما چان واگف على شاشة الاشتراك
    left = await membership.missing(bot, user_id, fresh=True)
    if left:  # باقي قنوات: تنشال اللي اشترك بيها من الأزرار
        membership.shown(user_id, screen)
        with contextlib.suppress(TelegramAPIError):
            await bot.edit_message_reply_markup(chat_id=user_id, message_id=screen,
                                                reply_markup=screens.join_keyboard(left))
        return
    user = await people.get(user_id)
    if not user or not user["is_registered"]:
        return
    with contextlib.suppress(TelegramAPIError):
        await bot.delete_message(user_id, screen)
    if goes_direct(user):
        await after_entry(Inbox(bot, user), bot, user)
        return
    text, markup = await screens.home_parts(user, await people.role_of(user_id))
    if await notify(bot, user_id, f"✅ <b>وصل اشتراكك، نورت!</b>\n\n{text}", markup, effect="heart"):
        await after_entry(Inbox(bot, user), bot, user)


async def out_of_room(bot: Bot, user_id: int) -> None:
    """طلع من قناة الاشتراك وهو بالسشن: يطلع منه، ودقايقه محفوظة، ويرجعله أول ما يشترك."""
    room = await rooms.of_user(user_id)
    if not room or await people.role_of(user_id):
        return
    left = await membership.missing(bot, user_id, fresh=True)
    if not left:
        return
    await rooms.leave(room["id"], user_id)
    room_board.refresh(room["id"])
    await people.remember_link(user_id, f"s_{room['code']}")
    if await notify(bot, user_id, f"🚪 <b>طلعت من {esc(room_board.name_of(room))}</b>\n\n"
                                  "السشن للمشتركين بالقنوات بس، وإنت طلعت من قناتنا. دقايقك محفوظة، "
                                  "واشترك من جديد وترجع للسشن مباشرة 👇"):
        await screens.join(Inbox(bot, await people.get(user_id)), left)


@router.my_chat_member()
async def bot_moved(update: ChatMemberUpdated, bot: Bot) -> None:
    status = update.new_chat_member.status
    if update.chat.type == "private":  # حظر البوت أو رجّعه: عدد الطلاب بالإذاعة يبقى مضبوط
        await db.run("UPDATE users SET is_blocked = ? WHERE user_id = ? AND banned = 0",
                     int(status == ChatMemberStatus.KICKED), update.chat.id)
        return
    if update.chat.type in chats.GROUPS:
        await telegram_groups.bot_moved(update, bot)
    admin, was = status in ADMIN, update.old_chat_member.status in ADMIN
    if update.chat.type == "channel":
        if admin:
            await chats.saw_channel(update.chat.id, update.chat.title)
        else:
            await db.run("DELETE FROM bot_channels WHERE chat_id = ?", update.chat.id)
    if admin == was:
        return
    title = esc(update.chat.title or "القناة")
    if await membership.channel_of(update.chat):
        membership.reset()
        await notify(bot, config.founder_id,
                     f"✅ رجع البوت أدمن بـ <b>{title}</b>، وفحص الاشتراك بيها يشتغل." if admin else
                     f"⚠️ <b>البوت ما بقى أدمن بـ {title}</b>\n\nفحص الاشتراك بيها واگف، والطلاب يدخلون بدونها. "
                     "رجّعه أدمن حتى يرجع الفحص.")
    elif admin and update.chat.type == "channel" and update.from_user and await people.role_of(
            update.from_user.id) in (people.FOUNDER, people.OWNER):
        await notify(bot, update.from_user.id,
                     f"📢 صرت أدمن بـ <b>{title}</b>.\n\nتريدها اشتراك إجباري؟ الطلاب ما يدخلون البوت إلا يشتركون بيها.\n"
                     "<i>التمويل: تحدد عدد، ولما يشتركون بيها هالعدد من البوت تنشال وحدها.</i>",
                     kb(btn("➕ إي، ضيفها اشتراك دائم", f"ch_add_{update.chat.id}"),
                        btn("📣 خليها قناة البوت الرسمية", f"hc_set_{update.chat.id}"),
                        btn("💰 موّلها بعدد محدد", f"promo_pick_{update.chat.id}"), btn("لا", "ch_add_no")))
