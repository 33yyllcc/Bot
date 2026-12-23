"""النسخة الاحتياطية والاسترجاع."""

import logging
import shutil
import tempfile
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, FSInputFile, Message

from bot import backup, chats, kept, room_board
from bot.config import config
from bot.filters import FOUNDER_ONLY
from bot.store import store
from bot.ui import RED, ask, back, btn, count, esc, kb, show, toast

router = Router()
log = logging.getLogger(__name__)

RECEIVE_LIMIT = 20 * 1024 * 1024  # حد تليگرام: ملف أكبر ما ينزله البوت


class Restore(StatesGroup):
    file = State()
    confirm = State()


def waiting_room() -> Path:
    return backup.folder() / "incoming"


AUTO = {"": "طافية", "week": "كل جمعة", "day": "كل يوم"}


@router.callback_query(F.data == "owner_backup")
async def menu(call: CallbackQuery) -> None:
    await show(call, "💾 <b>النسخة الاحتياطية</b>\n\nملف واحد بي كلشي: الطلاب، النقاط، الامتحانات، والإعدادات. "
                     "إذا السيرفر خرب أو انمسح، ترجع البوت منه.\n\n"
                     f"🔁 توصل المؤسس وحدها: <b>{AUTO[store.get('auto_backup', '')]}</b>\n"
                     "<i>شغّلها وارتاح: النسخ الليلية تبقى بنفس السيرفر، فإذا راح السيرفر تروح وياه.</i>\n\n"
                     + ("🔐 تنقفل بكلمة سر النسخ مالتك." if config.backup_password else
                        "⚠️ بدون كلمة سر، وبيها أسماء الطلاب. حتى تنقفل، بالسيرفر: <code>sudo bait settings</code>"),
               kb(btn("💾 دزلي نسخة هسه", "backup_now"),
                  btn(f"🔁 التلقائية: {AUTO[store.get('auto_backup', '')]}", "backup_auto"), back("owner_panel")))


@router.callback_query(F.data == "backup_auto", FOUNDER_ONLY)
async def auto(call: CallbackQuery) -> None:
    order = list(AUTO)
    now = order[(order.index(store.get("auto_backup", "")) + 1) % len(order)]
    store.set(auto_backup=now or None)
    await toast(call, f"🔁 النسخة التلقائية: {AUTO[now]}")
    await menu(call)


@router.callback_query(F.data == "backup_auto")
async def auto_founder_only(call: CallbackQuery) -> None:
    await toast(call, "النسخة التلقائية بيد المؤسس بس", alert=True)


@router.callback_query(F.data == "backup_now")
async def make(call: CallbackQuery, bot: Bot) -> None:
    await toast(call, "💾 نجهز النسخة…")
    path = await backup.make()
    size = path.stat().st_size
    try:
        if size > backup.SEND_LIMIT:
            await show(call, f"💾 النسخة جاهزة بس أكبر من حد تليگرام ({size // 1_048_576} MB).\n"
                             f"مكانها بالسيرفر: <code>{esc(path)}</code>", kb(back("owner_panel")))
            return
        lock = "🔐 مقفولة بكلمة سر النسخ مالتك." if config.backup_password else \
            "⚠️ بدون كلمة سر، وبيها أسماء الطلاب. حتى تنقفل، بالسيرفر: bait settings"
        await bot.send_document(call.from_user.id, FSInputFile(path), caption=(
            f"💾 <b>نسخة كاملة</b>\nالطلاب، الامتحانات، والإعدادات.\n\n{lock}"), reply_markup=kb(back("owner_panel")))
        path.unlink()
    except TelegramAPIError as error:
        log.error("إرسال النسخة ما نجح: %s", error)
        await show(call, f"⚠️ ما گدرت أدز الملف. تلگاه بالسيرفر: <code>{esc(path)}</code>", kb(back("owner_panel")))


@router.callback_query(F.data == "owner_restore", FOUNDER_ONLY)
async def ask_file(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Restore.file,
              "📤 <b>استرجاع نسخة</b>\n\nدز ملف النسخة (zip)، أو <code>users.db</code> / <code>exams.db</code> من النسخة "
              "القديمة.\n<i>أفحصه أول، وما يتبدل شي قبل ما تأكد. الحد 20 MB.</i>", "owner_panel")


@router.callback_query(F.data == "owner_restore")
async def founder_only(call: CallbackQuery) -> None:
    await toast(call, "الاسترجاع بيد المؤسس بس", alert=True)


@router.message(Restore.file, F.document, FOUNDER_ONLY)
async def got_file(message: Message, state: FSMContext, bot: Bot) -> None:
    if (message.document.file_size or 0) > RECEIVE_LIMIT:
        await message.answer("⚠️ أكبر من 20 MB، وتليگرام ما يسمح للبوت ينزله. طريقة الاسترجاع من السيرفر مكتوبة بـ README.")
        return
    room = waiting_room()
    shutil.rmtree(room, ignore_errors=True)
    with tempfile.TemporaryDirectory() as temp:
        source = Path(temp) / "upload"
        await bot.download(message.document, source)
        try:
            summary = backup.unpack(source, room)
        except backup.BadBackup as error:
            shutil.rmtree(room, ignore_errors=True)
            await message.answer(f"⚠️ {error}")
            return
    lines = ["📦 <b>الملف سليم</b>", ""]
    if "students" in summary:
        lines.append(f"👥 {count(summary['students'], 'student')}")
    if "questions" in summary:
        lines.append(f"❓ {count(summary['questions'], 'question')}")
    lines.append("⚙️ وياه الإعدادات" if backup.SETTINGS in summary["files"] else "⚙️ بدون إعدادات (تبقى الحالية)")
    lines += ["", "⚠️ <b>البيانات الموجودة هسه تتبدل بهاي النسخة.</b> آخذ نسخة من الحالية قبلها."]
    await state.set_state(Restore.confirm)
    await message.answer("\n".join(lines), reply_markup=kb(
        [back("owner_panel", "✖️ إلغاء"), btn("📤 إي، استرجعها", "restore_yes", RED)]))


@router.callback_query(Restore.confirm, F.data == "restore_yes", FOUNDER_ONLY, flags={"keep": True})
async def go(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await show(call, "⏳ نسترجع البيانات…")
    try:
        safety = await backup.restore(waiting_room())
    except Exception:
        log.exception("الاسترجاع")
        await show(call, "⚠️ ما نجح الاسترجاع، ورجعت البيانات مثل ما چانت.", kb(back("owner_panel")))
        return
    finally:
        shutil.rmtree(waiting_room(), ignore_errors=True)
    for part in (kept, chats, room_board):  # المحفوظ بالذاكرة يخص البيانات القديمة
        part.forget()
    await show(call, "✅ <b>رجعت البيانات.</b>\n\nنسخة اللي چان قبلها محفوظة بالسيرفر:\n"
                     f"<code>{esc(safety.name)}</code>", kb(btn("👑 لوحة المالك", "owner_panel")))
