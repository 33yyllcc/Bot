"""زر التحديث: البوت يطلب، والسيرفر ينفذ.

البوت ما يملك صلاحية يغير ملفاته (حتى لو انكسر ما ينكسر السيرفر). فيترك طلب فارغ بمجلده، و systemd يشوفه ويشغّل
«bait from-bot» بصلاحية السيرفر: ينزل الملفات والمكتبات من GitHub، ويكتب النتيجة هنا. الطلب ما بي أي معلومة تنقرا.
"""

import asyncio
import json
import os
import re
import time
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from bot.broadcaster import in_background
from bot.config import ROOT, config
from bot.store import store
from bot.ui import HOME, back, clip, esc, kb

RESULT = Path("/var/lib/bait-update/result")  # يكتبه السيرفر، والبوت يقراه بس
REQUEST = "update-request"
WAIT = 15 * 60
NEWS = ROOT / "CHANGES.md"

SAID = {
    "same": "✅ عندك آخر نسخة، ماكو شي جديد.",
    "failed": "⚠️ <b>التحديث ما زبط</b>، ورجعت للنسخة اللي چانت. البوت يشتغل عادي.\n\n"
              "السبب بالسيرفر: <code>sudo bait logs update</code>",
    "login": "🔒 GitHub يريد تسجيل دخول لأن الريبوزيتوري خاص.\n\nمرة وحدة بالسيرفر: <code>sudo bait update</code>\n"
             "اكتب اسم حسابك، وبمكان كلمة السر توكن GitHub. وبعدها الزر يشتغل وحده.",
    "net": "⚠️ السيرفر ما وصل لـ GitHub. جرب بعد شوية.",
    "nogit": "⚠️ البوت منصّب من ملف مضغوط مو من GitHub. نصّبه من جديد بـ git clone (بالشرح)، وبياناتك تبقى.",
    "late": "⚠️ ما وصل جواب من السيرفر.\n\nشوف السبب: <code>sudo bait logs update</code>",
}


def possible() -> bool:
    """البوت منصّب بـ install.sh، والسيرفر ينتظر الطلبات."""
    return bool(os.environ.get("BAIT_SERVICE")) and RESULT.parent.is_dir()


def running() -> bool:
    waiting = store.get("update")
    return bool(waiting) and time.time() - waiting["at"] < WAIT


def news() -> list[tuple[str, str]]:
    """[(النسخة، شنو بيها)] من CHANGES.md، والأحدث أول."""
    try:
        text = NEWS.read_text(encoding="utf-8")
    except OSError:
        return []
    return [(title.strip(), body.strip()) for title, body in re.findall(r"^## (.+)\n((?:(?!## ).*\n?)*)", text, re.M)]


def version() -> str:
    return next((title for title, _ in news()), "")


def ask(bot: Bot, chat_id: int, message_id: int) -> None:
    store.set(update={"at": int(time.time()), "chat": chat_id, "message": message_id, "version": version()})
    (config.data_dir / REQUEST).touch()
    in_background(watch(bot))


def resume(bot: Bot) -> None:
    """البوت رجع يشتغل بعد ما تبدلت ملفاته: يكمّل الانتظار ويخبر المؤسس."""
    if running():
        in_background(watch(bot))
    else:
        store.set(update=None)


async def watch(bot: Bot) -> None:
    waiting = store.get("update")
    state = "late"
    while time.time() - waiting["at"] < WAIT:
        try:
            result = json.loads(await asyncio.to_thread(RESULT.read_text, "utf-8"))
            if result["at"] >= waiting["at"]:
                state = result["state"]
                break
        except (OSError, ValueError, KeyError, TypeError):
            pass  # بعده ما خلص
        await asyncio.sleep(1)
    store.set(update=None)
    text = done_text(waiting["version"]) if state == "done" else SAID.get(state, SAID["late"])
    markup = kb([back("owner_panel", "👑 لوحة المالك"), HOME])
    try:
        await bot.edit_message_text(text, chat_id=waiting["chat"], message_id=waiting["message"], reply_markup=markup)
    except TelegramAPIError:
        await bot.send_message(waiting["chat"], text, reply_markup=markup)


def done_text(before: str) -> str:
    fresh = []
    for title, body in news():
        if title == before:
            break
        fresh.append(f"<b>{esc(title)}</b>\n{esc(clip(body, 700))}")
    return "🎉 <b>تحدّث البوت!</b>\n\n" + ("\n\n".join(fresh[:4]) if fresh else "تصليحات وتحسينات صغيرة.")
