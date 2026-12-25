"""أدوات العرض: نص آمن، أزرار، صيغ العدد بالعربي، وعرض الشاشة بدون ما تموت."""

import asyncio
import contextlib
import html
import logging
import re
import unicodedata
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import urlsplit

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReactionTypeEmoji,
    SwitchInlineQueryChosenChat,
)

from bot import clock
from bot.database import db

log = logging.getLogger(__name__)

# الألوان بكل البوت من شكل الصف: زرين أو أكثر بصف واحد أزرق، والزر اللي وحده أخضر. والأحمر بس للحذف والإنهاء والطلوع.
# kb() هي اللي تلون، فالزر ما يحدد لونه إلا إذا أحمر، أو لونه إله معنى (fixed).
BLUE, GREEN, RED = "primary", "success", "danger"

LINE = "━━━━━━━━━━━━━━"
TEXT_LIMIT = 4096
CAPTION_LIMIT = 1024


# ---------------------------------------------------------------- النص

def esc(value) -> str:
    """أي نص كتبه إنسان يمر من هنا قبل ما ينعرض."""
    return html.escape(str(value if value is not None else ""), quote=False)


_FORMS = {
    "day": ("يوم واحد", "يومين", "أيام", "يوم"),
    "hour": ("ساعة وحدة", "ساعتين", "ساعات", "ساعة"),
    "minute": ("دقيقة وحدة", "دقيقتين", "دقايق", "دقيقة"),
    "point": ("نقطة وحدة", "نقطتين", "نقاط", "نقطة"),
    "question": ("سؤال واحد", "سؤالين", "أسئلة", "سؤال"),
    "task": ("مهمة وحدة", "مهمتين", "مهام", "مهمة"),
    "badge": ("وسام واحد", "وسامين", "أوسمة", "وسام"),
    "capsule": ("كبسولة وحدة", "كبسولتين", "كبسولات", "كبسولة"),
    "member": ("عضو واحد", "عضوين", "أعضاء", "عضو"),
    "student": ("طالب واحد", "طالبين", "طلاب", "طالب"),
    "lecture": ("محاضرة وحدة", "محاضرتين", "محاضرات", "محاضرة"),
    "exam": ("امتحان واحد", "امتحانين", "امتحانات", "امتحان"),
    "topic": ("موضوع واحد", "موضوعين", "مواضيع", "موضوع"),
    "message": ("رسالة وحدة", "رسالتين", "رسائل", "رسالة"),
    "item": ("شي واحد", "شيئين", "أشياء", "شي"),
    "invite": ("دعوة وحدة", "دعوتين", "دعوات", "دعوة"),
    "round": ("جولة وحدة", "جولتين", "جولات", "جولة"),
    "session": ("سشن واحد", "سشنين", "سشنات", "سشن"),
    "card": ("بطاقة وحدة", "بطاقتين", "بطاقات", "بطاقة"),
    "mistake": ("غلطة وحدة", "غلطتين", "غلطات", "غلطة"),
    "lesson": ("درس واحد", "درسين", "دروس", "درس"),
    "subject": ("مادة وحدة", "مادتين", "مواد", "مادة"),
    "contest": ("مسابقة وحدة", "مسابقتين", "مسابقات", "مسابقة"),
    "answer": ("جواب واحد", "جوابين", "أجوبة", "جواب"),
}


def count(number: int, kind: str) -> str:
    one, two, few, many = _FORMS[kind]
    if number == 1:
        return one
    if number == 2:
        return two
    return f"{number:,} {few if 3 <= number % 100 <= 10 else many}"


def duration(minutes: int) -> str:
    """75 تصير «ساعة و15 دقيقة»."""
    hours, rest = divmod(int(minutes), 60)
    if not hours:
        return count(rest, "minute")
    if not rest:
        return count(hours, "hour")
    return f"{'ساعة' if hours == 1 else count(hours, 'hour')} و{count(rest, 'minute')}"


def bar(part: float, whole: float, width: int = 10) -> str:
    share = 0 if whole <= 0 else max(0.0, min(1.0, part / whole))
    full = round(share * width)
    return "▰" * full + "▱" * (width - full)


DAYS = ("الإثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد")  # نفس ترتيب بايثون


def hour_text(epoch: int) -> str:
    """8:45 م"""
    moment = datetime.fromtimestamp(epoch, clock.BAGHDAD)
    return f"{moment.hour % 12 or 12}:{moment.minute:02d} {'ص' if moment.hour < 12 else 'م'}"


def hour_tag(epoch: int) -> str:
    """الوقت مثل ما يبين بتلفون اللي يقرا (حتى لو برا العراق). التطبيقات القديمة تعرض وقت بغداد."""
    return f'<tg-time unix="{epoch}" format="t">{hour_text(epoch)}</tg-time>'


def live_tag(epoch: int) -> str:
    """«بعد 12 دقيقة»: تليگرام يحسبها وحده وقت القراءة، فالرسالة ما تعتگ. التطبيقات القديمة تعرض الساعة."""
    return f'<tg-time unix="{epoch}" format="r">الساعة {hour_text(epoch)}</tg-time>'


def short_name(full_name: str | None, fallback: str = "طالب") -> str:
    """أول اسمين بس: هذا اللي يشوفه باقي الطلاب."""
    return " ".join((full_name or fallback).split()[:2])


def clip(text: str, size: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= size else text[: size - 1].rstrip() + "…"


RIGHT, NAME_IN, NAME_OUT = "\u200f", "\u2068", "\u2069"  # علامات اتجاه ما تبين
BLANKS = dict.fromkeys((0x2800, 0x115F, 0x1160, 0x3164, 0xFFA0), " ")  # حروف تبين فراغ: ناس يسوون بيها اسم فارغ


def nick(name: str | None, size: int = 20) -> str:
    """اسم واحد داخل قائمة: بدون رموز مخفية ولا زخرفة، ومعزول، فالإنكليزي ما يخربط ترتيب السطر."""
    plain = "".join(char for char in unicodedata.normalize("NFKC", str(name or ""))
                    if unicodedata.category(char) not in ("Cf", "Cc", "Cs", "Co", "Cn", "Mn", "Me") or char == "\u200d")
    plain = clip(plain.translate(BLANKS), size).strip("\u200d ")
    return f"{NAME_IN}{esc(plain or 'طالب')}{NAME_OUT}"


def rtl(text: str) -> str:
    """كل سطر يبدي من اليمين، حتى لو أوله اسم إنكليزي أو رقم أو رمز."""
    return re.sub(r"^((?:<blockquote[^>]*>)?)(?=[^\n])", rf"\1{RIGHT}", text, flags=re.MULTILINE)


_ARABIC, _LATIN = re.compile(r"[\u0621-\u064a]"), re.compile(r"[A-Za-z]")
_TAG = re.compile(r"<[^>]+>|&\w+;")
_HEADING = re.compile(r"\n\n(?=[^\n<]{0,6}<b>[^\n]{1,60}</b>:?[^\n<]{0,25}\n)")


def dress(text: str) -> str:
    """شكل واحد لكل القوائم: خط فاصل تحت العنوان وقبل كل قسم، والأسطر تبدي من اليمين.

    العنوان: أول سطر بيه خط عريض. أسئلة التأكيد («تحذف؟») واللي مرتبة بفواصلها ما تنلمس.
    """
    head, gap, body = text.partition("\n\n")
    first = head.split("\n")
    if gap and LINE not in text and "<b>" in first[0] and "؟" not in first[0] and len(first) <= 3:
        text = f"{head}\n{LINE}\n" + _HEADING.sub(f"\n{LINE}\n", body)
    if LINE not in text or RIGHT in text:
        return text
    return "\n".join(rtl(line) if _ARABIC.search(line) or not _LATIN.search(_TAG.sub("", line)) else line
                     for line in text.split("\n"))


def chunks(text: str, limit: int = 3900) -> list[str]:
    """يقسم النص الطويل على حدود الأسطر."""
    parts, current = [], ""
    for line in text.split("\n"):
        while len(line) > limit:
            if current:
                parts.append(current)
                current = ""
            cut = limit
            if "&" in line[limit - 8:limit] and ";" in line[limit:limit + 8]:
                cut = line.rindex("&", 0, limit)  # ما نگص رمز مثل &lt; بالنص
            parts.append(line[:cut])
            line = line[cut:]
        if len(current) + len(line) + 1 > limit:
            parts.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current.strip():
        parts.append(current)
    return parts or [""]


ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def number_in(text: str, low: int, high: int) -> int | None:
    """رقم صحيح بين حدّين، أو None. يفهم الأرقام العربية."""
    text = text.strip().translate(ARABIC_DIGITS)
    if not re.fullmatch(r"[0-9]{1,12}", text):
        return None
    value = int(text)
    return value if low <= value <= high else None


_MORNING = ("ص", "الصبح", "الفجر", "الضحى", "am")
_EVENING = ("م", "الظهر", "العصر", "المغرب", "العشا", "الليل", "بالليل", "pm")
_HOUR = r"(?:الساعة |الساعه )?(\d{1,2})(?:\s*[:.]\s*(\d{2}))?"


def _hours(hour: str, minute: str | None, word: str | None) -> tuple[list[int], int] | None:
    """(الساعات الممكنة من 24، الدقايق). بدون ص/م: ثنينهن ممكنات، والصبح أول."""
    hour, minute, word = int(hour), int(minute or 0), (word or "").lower()
    morning = word in _MORNING or word.startswith("صباح")
    evening = word in _EVENING or word.startswith("مساء")
    if hour > 23 or minute > 59 or (word and not morning and not evening):
        return None
    if hour > 12 or hour == 0:
        return [hour], minute
    if word in ("الليل", "بالليل") and hour % 12 < 5:  # 1 بالليل: بعد نص الليل
        return [hour % 12], minute
    if morning or evening:
        return [hour % 12 + (12 if evening else 0)], minute
    return [hour % 12, hour % 12 + 12], minute


def time_in(text: str) -> int | None:
    """وقت من كلام: 8 أو 8:30 أو 20:15 أو «8 م» أو «7:30 الصبح». يرجع أقرب مرة جاية (بدون ص/م: أقرب وحدة منهن)."""
    match = re.fullmatch(_HOUR + r"\s*(\S+)?", text.strip().translate(ARABIC_DIGITS))
    found = match and _hours(*match.groups())
    if not found:
        return None
    hours, minute = found
    now = clock.now()
    moments = [now.replace(hour=one, minute=minute, second=0, microsecond=0) for one in hours]
    return int(min(one if one > now else one + timedelta(days=1) for one in moments).timestamp())


def moment_in(text: str) -> int | None:
    """تاريخ وياه وقت: «01/06/2027» أو «01/06/2027 8:30 ص». بدون وقت = أول اليوم. بدون ص/م: الصبح."""
    day, _, hour = text.strip().partition(" ")
    when = date_in(day)
    if not when:
        return None
    clean = hour.strip().translate(ARABIC_DIGITS)
    match = re.fullmatch(_HOUR + r"\s*(\S+)?", clean) if clean else None
    found = _hours(*match.groups()) if match else None
    if clean and not found:
        return None
    hours, minute = found or ([0], 0)
    return int(datetime(when.year, when.month, when.day, hours[0], minute, tzinfo=clock.BAGHDAD).timestamp())


def lesson_in(line: str) -> tuple[str, str] | None:
    """«4 م كيمياء» أو «8:30 فيزياء» ← (16:00، كيمياء). بدون ص/م نحسبها بعد الظهر، لأن الدراسة بعد الدوام."""
    match = re.fullmatch(_HOUR + r"\s*(\S+)?\s+(.+)", line.strip().translate(ARABIC_DIGITS))
    if not match:
        return None
    hour, minute, word, title = match.groups()
    found = _hours(hour, minute, word)
    if not found:  # الكلمة بعد الوقت من اسم المادة، مو ص/م
        found, title = _hours(hour, minute, None), f"{word} {title}"
    return (f"{found[0][-1]:02d}:{found[1]:02d}", " ".join(title.split())) if found else None


def date_in(text: str) -> date | None:
    match = re.fullmatch(r"\s*(\d{1,2})\s*[/\-.\\]\s*(\d{1,2})\s*[/\-.\\]\s*(\d{4})\s*", text.translate(ARABIC_DIGITS))
    if not match:
        return None
    try:
        return date(int(match[3]), int(match[2]), int(match[1]))
    except ValueError:
        return None


def age_on(born: date, today: date) -> int:
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def person_name(text: str) -> str | None:
    """اسم من كلمتين إلى خمس، حروف بس."""
    words = text.split()
    clean = " ".join(words)
    if not 2 <= len(words) <= 5 or not 5 <= len(clean) <= 50:
        return None
    return clean if re.fullmatch(r"[^\W\d_]+(?:[ '\-ـ\u064b-\u0652]*[^\W\d_]*)*", clean) else None


def web_link(text: str) -> str | None:
    """يرتب الرابط ويتأكد منه. رابط غلط واحد يموّت القائمة كلها بتليگرام، فما ينحفظ."""
    text = text.strip()
    if re.fullmatch(r"@[A-Za-z][A-Za-z0-9_]{3,31}", text):
        return f"https://t.me/{text[1:]}"
    if not re.match(r"^[a-z]+://", text, re.I):
        text = f"https://{text}"
    if len(text) > 500 or re.search(r"\s", text):
        return None
    try:
        parts = urlsplit(text)
        host = (parts.hostname or "").encode("idna").decode()
    except (ValueError, UnicodeError):
        return None
    if parts.scheme.lower() not in ("http", "https"):
        return None
    return text if re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]+", host, re.I) else None


# ---------------------------------------------------------------- Markdown → HTML

def md_to_html(text: str) -> str:
    """يحول كليشة Markdown محفوظة من النسخة القديمة إلى HTML سليم."""
    kept: list[str] = []

    def keep(piece: str) -> str:
        kept.append(piece)
        return f"\x00{len(kept) - 1}\x00"

    text = text.replace("\x00", "")
    text = re.sub(r"```[^\n`]*\n?(.*?)```", lambda m: keep(f"<pre>{esc(m[1].strip())}</pre>"), text, flags=re.S)
    text = re.sub(r"`([^`\n]+)`", lambda m: keep(f"<code>{esc(m[1])}</code>"), text)
    text = esc(text)
    text = re.sub(
        r"\[([^\]\n]+)\]\((https?://[^)\s\"]+)\)", lambda m: keep(f'<a href="{m[2]}">{m[1]}</a>'), text
    )
    text = re.sub(r"^#{1,6}\s*(.+?)\s*#*$", r"<b>\1</b>", text, flags=re.M)
    text = re.sub(r"^(\s*)[*\-]\s+", r"\1• ", text, flags=re.M)
    text = re.sub(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$", LINE, text, flags=re.M)
    text = re.sub(r"\*\*(?=\S)([^\n]+?)(?<=\S)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])", r"<b>\1</b>", text)
    text = re.sub(r"(?<![\w_@/])_(?=\S)([^_\n]+?)(?<=\S)_(?![\w_])", r"<i>\1</i>", text)
    text = re.sub(r"<b>((?:(?!</?b>).)*)<b>(.*?)</b>((?:(?!</?b>).)*)</b>", r"<b>\1\2\3</b>", text)
    return re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m[1])], text)


# ---------------------------------------------------------------- الأزرار

class Painted(InlineKeyboardButton):
    """زر لونه إله معنى: لون اختاره المالك، أو خيارات سؤال لازم تتشابه. ترتيب الصف ما يغيره."""


def btn(text: str, to: str, style: str | None = None) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=clip(text, 60), callback_data=to, style=style)


def link(text: str, url: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=clip(text, 60), url=url)


def choose_chat(text: str, query: str) -> InlineKeyboardButton:
    """يفتح قائمة المحادثات والكروبات، وبالمختارة تنكتب بطاقة البوت جاهزة للإرسال (يحتاج الوضع المضمّن)."""
    return InlineKeyboardButton(text=clip(text, 60), switch_inline_query_chosen_chat=SwitchInlineQueryChosenChat(
        query=query, allow_user_chats=True, allow_group_chats=True, allow_channel_chats=True))


def fixed(button: InlineKeyboardButton, style: str | None) -> Painted:
    return Painted(**button.model_dump(exclude_none=True) | {"style": style})


def _paint(cell: InlineKeyboardButton, style: str) -> InlineKeyboardButton:
    return cell if isinstance(cell, Painted) or cell.style == RED else cell.model_copy(update={"style": style})


def kb(*rows) -> InlineKeyboardMarkup:
    """كل صف: زر، أو قائمة أزرار، أو None (ينشال). وهنا تتلون: الزرين أزرق، والوحيد أخضر."""
    keyboard = []
    for row in rows:
        cells = [row] if isinstance(row, InlineKeyboardButton) else [cell for cell in row or () if cell]
        if cells:
            keyboard.append([_paint(cell, BLUE if len(cells) > 1 else GREEN) for cell in cells])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def back(to: str = "home", text: str = "🔙 رجوع") -> InlineKeyboardButton:
    return btn(text, to)


HOME = btn("🏠 الرئيسية", "home")


# ---------------------------------------------------------------- عرض الشاشات

_answered: ContextVar[list | None] = ContextVar("answered", default=None)


async def toast(call: CallbackQuery, text: str | None = None, alert: bool = False) -> None:
    """تنبيه صغير فوق الشاشة. مرة وحدة لكل ضغطة."""
    seen = _answered.get()
    if seen is not None:
        if seen:
            return
        seen.append(True)
    with contextlib.suppress(TelegramBadRequest):  # الضغطة قديمة، تليگرام ما يقبل جوابها
        await call.answer(clip(text, 190) if text else None, show_alert=alert)


async def send_to(call: CallbackQuery, url: str) -> None:
    """الضغطة تفتح رابط (مثل البوت بالخاص) بدل التنبيه."""
    seen = _answered.get()
    if seen is not None:
        if seen:
            return
        seen.append(True)
    try:
        await call.answer(url=url)
    except TelegramBadRequest as error:
        log.warning("الرابط ما انفتح من الضغطة: %s", error)
        with contextlib.suppress(TelegramBadRequest):
            await call.answer(f"افتح البوت من هنا: {url}"[:190], show_alert=True)


# حركات تليگرام اللي تطلع ويه الرسالة الجديدة (قصاصات، نار، گلب…). كل حركة إلها رقم، وإذا أكثر من رقم نجربهم بالترتيب.
EFFECTS = {
    "party": ["5046509860389126442"],
    "fire": ["5104841245755180586"],
    "like": ["5107584321108051014"],
    "heart": ["5159385139981059251", "5044134455711629726"],
}


async def with_effect(effect: str | None, send):
    """send(رقم الحركة أو None). الحركة زينة بس: إذا تليگرام ما قبلها، الرسالة توصل بدونها وما نرجع نجربها."""
    ids = EFFECTS.get(effect or "") or []
    if not ids:
        return await send(None)
    tried = ids[0]
    try:
        return await send(tried)
    except TelegramBadRequest as error:
        result = await send(None)
        if tried in ids:  # وصلت بدونها: العلة بالحركة نفسها
            ids.remove(tried)
            log.warning("تليگرام ما قبل الحركة %s: %s", effect, error)
        return result


# تفاعلات يقبلها تليگرام من البوت، بالحرف نفسه (بدون علامة الشكل اللي تضيفها بعض الكيبوردات)
OK, WRITE, HEART, FIRE = "\U0001F44C", "\u270D", "\u2764", "\U0001F525"
SHAKE, THINK, SALUTE = "\U0001F91D", "\U0001F914", "\U0001FAE1"


async def react(message: Message, emoji: str) -> None:
    """تفاعل صغير على رسالة المستخدم (👌 ✍ ❤ 🔥…). زينة: إذا ما زبط ما يأثر على شي."""
    with contextlib.suppress(TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError, TelegramServerError,
                             TelegramRetryAfter):
        await message.react([ReactionTypeEmoji(emoji=emoji)])


async def show(event: Message | CallbackQuery, text: str, markup=None, *, photo=None, video=None,
               stay: bool = False, effect: str | None = None) -> int | None:
    """يعرض شاشة: يعدل رسالة الزر إذا يگدر، وإلا يدز رسالة جديدة. يرجع رقم الرسالة.

    stay: إذا الرسالة صورة تبقى ويتبدل كلامها. effect: حركة تليگرام، وتحتاج رسالة جديدة فالقديمة تنحذف.
    """
    bot, text = event.bot, dress(text)
    media = photo or video
    if isinstance(event, CallbackQuery):
        chat_id, message = event.from_user.id, event.message
        if isinstance(message, Message):
            fresh = bool(effect and EFFECTS.get(effect))
            if not fresh and stay and message.caption is not None and len(text) <= CAPTION_LIMIT:
                try:
                    await message.edit_caption(caption=text, reply_markup=markup)
                    return message.message_id
                except TelegramBadRequest as error:
                    if "not modified" in str(error).lower():
                        return message.message_id
            if not fresh and message.text is not None and not media and len(text) <= TEXT_LIMIT:
                try:
                    await message.edit_text(text, reply_markup=markup)
                    return message.message_id
                except TelegramBadRequest as error:
                    reason = str(error).lower()
                    if "not modified" in reason:
                        return message.message_id
                    if "parse entities" in reason or "button" in reason:
                        raise
            else:
                with contextlib.suppress(TelegramBadRequest):
                    await message.delete()
    else:
        chat_id = event.chat.id

    if media:
        caption = text if len(text) <= CAPTION_LIMIT else None
        send = bot.send_photo if photo else bot.send_video
        sent = await with_effect(effect, lambda fx: send(
            chat_id, media, caption=caption, reply_markup=markup if caption else None, message_effect_id=fx))
        if caption:
            return sent.message_id
        effect = None
    return await send_long(bot, chat_id, text, markup, effect)


async def send_long(bot: Bot, chat_id: int, text: str, markup=None, effect: str | None = None) -> int:
    """رسالة جديدة، والطويلة تتقسم. الأزرار والحركة ويه آخر جزء."""
    parts = chunks(text) if len(text) > TEXT_LIMIT else [text]
    for part in parts[:-1]:
        await bot.send_message(chat_id, part)
    sent = await with_effect(effect, lambda fx: bot.send_message(
        chat_id, parts[-1], reply_markup=markup, message_effect_id=fx))
    return sent.message_id


async def ask(event, state: FSMContext, step: State, text: str, cancel: str = "home", *rows) -> None:
    """يطلب كتابة من المستخدم، ودايماً وياها زر إلغاء. أول ما يجاوب، أزرار السؤال تنشال (Tidy)."""
    await state.set_state(step)
    await state.update_data(prompt=await show(event, text, kb(*rows, back(cancel, "✖️ إلغاء"))))


# ---------------------------------------------------------------- الإرسال لناس ثانين

async def deliver(send) -> str:
    """يدز بدون ما يضيّع: ينتظر إذا تليگرام گال انتظر.

    يرجع sent، أو blocked (حاظر البوت)، أو refused (تليگرام رافض الرسالة نفسها)، أو failed (الشبكة واگعة).
    """
    for attempt in range(4):
        try:
            await send()
            return "sent"
        except TelegramRetryAfter as wait:
            await asyncio.sleep(wait.retry_after + 0.5)
        except TelegramForbiddenError:
            return "blocked"
        except TelegramBadRequest as error:
            if "chat not found" in str(error).lower() or "user is deactivated" in str(error).lower():
                return "blocked"
            log.warning("رسالة انرفضت: %s", error)
            return "refused"
        except (TelegramNetworkError, TelegramServerError):
            await asyncio.sleep(1 + attempt)
    return "failed"


class Inbox:
    """خاص الطالب لما ماكو ضغطة ولا رسالة نجاوبها (مثلاً: اشترك بالقناة فندخله وحدنا)."""

    def __init__(self, bot: Bot, user) -> None:
        self.bot = bot
        self.chat = self.from_user = SimpleNamespace(id=user["user_id"], first_name=user["first_name"])


async def notify(bot: Bot, user_id: int, text: str, markup=None, effect: str | None = None) -> bool:
    result = await deliver(lambda: send_long(bot, user_id, text, markup, effect))
    if result == "blocked":
        await db.run("UPDATE users SET is_blocked = 1 WHERE user_id = ?", user_id)
    return result == "sent"
