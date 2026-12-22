"""استلام اللي يدزه الكادر، مهما كان شكله: نص، صورة، اختبار تليگرام، Word، PDF، فيديو…"""

import asyncio
import contextlib
import re
from typing import NamedTuple

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message

from bot import ai
from bot.alerts import tell_founder
from bot.broadcaster import in_background
from bot.reader import MAX_OPTIONS, BadFile, problem, read_poll, read_text, text_of_file
from bot.ui import BLUE, CAPTION_LIMIT, GREEN, btn, clip, esc, kb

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


def needs_ai(item: dict) -> bool:
    return (is_picture(item) and not item["text"].strip()) or (item["name"] or "").lower().endswith(".pdf")


def _messy(drafts: list[dict]) -> bool:
    """أغلب الأسئلة بلا خيارات أو بيها أكثر من اللازم: النص مو مرتب."""
    lost = sum(len(item["options"]) < 2 or problem(item) is not None for item in drafts)
    return (len(drafts) >= 2 and lost > len(drafts) / 2) or any(len(item["options"]) > MAX_OPTIONS + 3 for item in drafts)


class Read(NamedTuple):
    drafts: list[dict]
    by_ai: bool = False
    note: str = ""


async def _from_text(text: str) -> Read:
    drafts = read_text(text)
    if _messy(drafts) and ai.available():
        return Read(await ai.read_questions(text), by_ai=True)
    return Read(drafts)


async def read(bot: Bot, item: dict) -> Read:
    """الأسئلة اللي بالرسالة. يرمي BadFile أو AIError برسالة مفهومة."""
    try:
        return await _read(bot, item)
    except ai.AIError as error:
        if error.alert:
            await tell_founder(bot, "ai", error.alert, every=6 * 3600)
        raise


async def _read(bot: Bot, item: dict) -> Read:
    if item["kind"] == "poll":
        return Read([item["poll"]])
    if item["kind"] == "text":
        return await _from_text(item["text"])
    if is_picture(item) and item["text"].strip():
        found = await _from_text(item["text"])
        if found.drafts and item["kind"] == "photo":
            found.drafts[0]["photo"] = item["file"]
        return found
    if item["kind"] not in ("photo", "document"):
        raise BadFile("هذا مو سؤال. دز نص، صورة، اختبار تليگرام، أو ملف Word / PDF.")
    if item["size"] > READ_ROOM:
        raise BadFile("الملف كبير هواية. قسمه، أو صوّر الصفحات.")
    if needs_ai(item) and not ai.available():
        raise BadFile("قراءة الصور والـ PDF تحتاج المساعد الذكي، وهو مو مفعّل.\n"
                      "اكتب السؤال وخياراته، وإذا بي رسمة اكتبهن تحت الصورة.")
    name = (item["name"] or "").lower()
    if not is_picture(item) and not name.endswith((".docx", ".txt", ".pdf")):
        raise BadFile("أقرا ملفات Word (docx) و PDF و txt والصور بس.")
    data = (await bot.download(item["file"])).read()
    if is_picture(item):
        return Read(await ai.read_questions(pictures=[data]), by_ai=True)
    if name.endswith(".pdf"):
        drafts, note = await ai.read_pdf(data)
        return Read(drafts, by_ai=True, note=note)
    return await _from_text(text_of_file(name, data))


def option_rows(item: dict, to: str) -> tuple[str, list]:
    """(الخيارات كنص إذا طويلة، الأزرار). المأشّر أخضر."""
    long = any(len(option) > 40 for option in item["options"])
    text = "\n".join(f"<b>{LETTERS[n]})</b> {esc(option)}" for n, option in enumerate(item["options"])) if long else ""
    cells = [btn(("✅ " if n == item["right"] else "") + (LETTERS[n] if long else option), f"{to}_{n}",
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
