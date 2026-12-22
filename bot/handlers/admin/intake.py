"""استلام اللي يدزه الكادر، مهما كان شكله: نص، صورة، اختبار تليگرام، Word، فيديو…"""

import asyncio
import contextlib
import re

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message

from bot.broadcaster import in_background
from bot.reader import BadFile, read_poll, read_text, text_of_file
from bot.ui import BLUE, CAPTION_LIMIT, GREEN, btn, clip, esc, fixed, kb

FILE_KINDS = ("animation", "video", "audio", "voice", "document", "video_note", "sticker")  # الـ GIF قبل الملف
READ_ROOM = 15 * 1024 * 1024
LETTERS = ("أ", "ب", "ج", "د")


def pack(message: Message) -> dict | None:
    """الرسالة بشكل ينحفظ بين الخطوات. None إذا نوع ما ندعمه (موقع، جهة اتصال…)."""
    item = {"kind": None, "file": None, "name": None, "size": 0, "text": message.text or message.caption or "",
            "html": message.html_text if (message.text or message.caption) else None, "poll": None,
            "album": message.media_group_id}
    if message.poll:
        return item | {"kind": "poll", "poll": read_poll(message.poll)}
    if message.photo:
        return item | {"kind": "photo", "file": message.photo[-1].file_id, "size": message.photo[-1].file_size or 0}
    for kind in FILE_KINDS:
        if file := getattr(message, kind):
            return item | {"kind": kind, "file": file.file_id, "size": file.file_size or 0,
                           "name": getattr(file, "file_name", None) or getattr(file, "title", None)}
    return item | {"kind": "text"} if message.text else None


def title_of(item: dict) -> str | None:
    """اسم المحاضرة من كلامها، أو من اسم ملفها."""
    line = next((line for line in item["text"].split("\n") if line.strip()), "")
    if line and not re.match(r"^\s*https?://\S+\s*$", line):
        return clip(line, 60)
    if item["name"]:
        return clip(re.sub(r"[_]+", " ", re.sub(r"\.[A-Za-z0-9]{2,5}$", "", item["name"])), 60) or None
    return None


# ---------------------------------------------------------------- الأسئلة

def is_picture(item: dict) -> bool:
    return item["kind"] == "photo" or (
        item["kind"] == "document" and (item["name"] or "").lower().endswith((".jpg", ".jpeg", ".png", ".webp")))


def can_read(item: dict) -> bool:
    """تنقرا كأسئلة؟ نص، اختبار، صورة تحتها كلام، أو ملف Word / txt."""
    if item["kind"] in ("poll", "text"):
        return True
    if is_picture(item):
        return bool(item["text"].strip())
    return item["kind"] == "document" and (item["name"] or "").lower().endswith((".docx", ".txt"))


async def read(bot: Bot, item: dict) -> list[dict]:
    """الأسئلة اللي بالرسالة. يرمي BadFile برسالة مفهومة."""
    if item["kind"] == "poll":
        return [item["poll"]]
    if item["kind"] == "text":
        return read_text(item["text"])
    if is_picture(item):
        if not item["text"].strip():
            raise BadFile("الصورة لحالها ما أگدر أقراها.\nاكتب السؤال وخياراته تحتها (تصير رسمة السؤال)، أو اكتبه نص.")
        drafts = read_text(item["text"])
        if drafts and item["kind"] == "photo":
            drafts[0]["photo"] = item["file"]
        return drafts
    if item["kind"] != "document":
        raise BadFile("هذا مو سؤال. دز نص، اختبار تليگرام، صورة تحتها السؤال، أو ملف Word.")
    name = (item["name"] or "").lower()
    if name.endswith(".pdf"):
        raise BadFile("ملفات PDF ما أقراها. انسخ الأسئلة ودزها نص، أو دز ملف Word.")
    if not name.endswith((".docx", ".txt")):
        raise BadFile("أقرا ملفات Word (docx) و txt بس.")
    if item["size"] > READ_ROOM:
        raise BadFile("الملف كبير هواية. قسمه على ملفين.")
    return read_text(text_of_file(name, (await bot.download(item["file"])).read()))


def option_rows(item: dict, to: str) -> tuple[str, list]:
    """(الخيارات كنص إذا طويلة، الأزرار). المأشّر أخضر."""
    long = any(len(option) > 40 for option in item["options"])
    text = "\n".join(f"<b>{LETTERS[n]})</b> {esc(option)}" for n, option in enumerate(item["options"])) if long else ""
    cells = [fixed(btn(("✅ " if n == item["right"] else "") + (LETTERS[n] if long else option), f"{to}_{n}"),
                   GREEN if n == item["right"] else BLUE) for n, option in enumerate(item["options"])]
    return text, ([cells] if long else [[cell] for cell in cells])


# ---------------------------------------------------------------- رسالة الحالة

class Board:
    """رسالة وحدة تبقى تحت آخر شي اندز، بدل رسالة لكل ملف.

    إذا وصلت 10 ملفات سوا، تنتظر لحد ما تخلص وتطلع مرة وحدة.
    """

    WAIT = 0.8

    def __init__(self) -> None:
        self._shown: dict[int, int] = {}
        self._tasks: dict[int, asyncio.Task] = {}

    async def put(self, bot: Bot, user_id: int, text: str, markup=None, photo: str | None = None) -> None:
        await self.clear(bot, user_id)
        if photo and len(text) <= CAPTION_LIMIT:
            message = await bot.send_photo(user_id, photo, caption=text, reply_markup=markup or kb())
        else:
            message = await bot.send_message(user_id, text, reply_markup=markup or kb())
        self._shown[user_id] = message.message_id

    async def clear(self, bot: Bot, user_id: int) -> None:
        if old := self._shown.pop(user_id, None):
            with contextlib.suppress(TelegramAPIError):
                await bot.delete_message(user_id, old)

    def later(self, user_id: int, make) -> None:
        """make() تنادى بعد ما يهدأ الاستلام."""
        if task := self._tasks.pop(user_id, None):
            task.cancel()

        async def wait() -> None:
            await asyncio.sleep(self.WAIT)
            self._tasks.pop(user_id, None)
            await make()

        self._tasks[user_id] = in_background(wait())


board = Board()
