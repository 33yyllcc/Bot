"""أي خطأ غير متوقع: ينكتب بالسجل، المستخدم يوصله جواب، والمؤسس يوصله خبر."""

import logging
import traceback

from aiogram import Router
from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter, TelegramServerError
from aiogram.types import ErrorEvent

from bot.alerts import tell_founder
from bot.ui import HOME, esc, kb, notify

router = Router()
log = logging.getLogger(__name__)


@router.errors()
async def failed(event: ErrorEvent) -> bool:
    error, update = event.exception, event.update
    source = update.callback_query or update.message
    if isinstance(error, TelegramForbiddenError):
        return True  # المستخدم حظر البوت
    if isinstance(error, (TelegramRetryAfter, TelegramNetworkError, TelegramServerError)):
        log.warning("تليگرام ما لحگ على التحديث %s: %s", update.update_id, error)  # زحمة أو نت، مو خطأ بالبوت
        return True  # ورسالة زيادة وقت الزحمة تزيدها
    log.error("خطأ بالتحديث %s", update.update_id, exc_info=error)
    if not source:
        return True
    message = update.message or update.callback_query.message
    if message and message.chat.type == "private":  # بالكروب ما نزعج أحد برسالة خطأ
        await notify(source.bot, source.from_user.id, "😕 صار خطأ عندنا. جرب مرة ثانية، وإذا بقى خبر الإدارة.", kb(HOME))
    last = traceback.extract_tb(error.__traceback__)[-1]
    where = f"{last.filename.rsplit('/', 1)[-1]}:{last.lineno}"
    await tell_founder(source.bot, f"error:{type(error).__name__}:{where}",
                       f"🐞 <b>خطأ بالبوت</b>\n<code>{esc(type(error).__name__)}</code> بـ <code>{esc(where)}</code>\n"
                       f"{esc(str(error)[:300])}\n\n<i>التفاصيل بملف logs/bot.log</i>")
    return True
