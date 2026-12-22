"""يفهم الأسئلة مثل ما يكتبها الناس: بدون رموز، بحروف، بأرقام، بنجمة، أو كلها بسطر واحد.

كل سؤال يطلع كـ «مسودة»: {q, options, right, why, photo}. إذا right = None البوت يسأل عن الجواب الصح بزر.
"""

import io
import re
import zipfile

from bot.ui import _ARABIC_DIGITS, clip

QUESTION_ROOM, OPTION_ROOM, WHY_ROOM, MAX_OPTIONS = 900, 200, 600, 4
TRUE, FALSE = "صح", "خطأ"

_LETTERS = {letter: place for place, group in enumerate(("أاإAa", "بBb", "جCc", "دDd")) for letter in group}
_LETTER = r"[أاإبجدA-Da-d]"
_GOOD = "✅✔☑✓*"
_BAD = "❌✖✗✘"
_NUMBERED = re.compile(r"^\s*(?:س\s*)?[0-9]{1,3}\s*[-–.)/:\]]\s*(?![0-9])|^\s*س\s*[0-9]{1,3}\s+")
_LETTERED = re.compile(rf"^\s*[(\[]?\s*({_LETTER})\s*[)\]\-–./:]\s*(?=\S)")
_DASHED = re.compile(r"^\s*[-–•▪●○]\s*(?=[^\s0-9])|^\s*[-–•▪●○]\s+")
_ANSWER = re.compile(r"^\s*(?:ال)?(?:جواب|إجابة|اجابة|حل|answer|ans|correct)(?:\s+(?:الصحيح|الصحيحة|الصح|answer))?"
                     r"\s*(?:هو|هي)?\s*[:：\-–=]\s*(.+)$", re.I)
_VERDICT = re.compile(r"\s*[(\[]?\s*(صح|صحيح|خطأ|خطا|خاطئ|غلط)\s*[)\]]\s*$")


def draft(question: str, options: list[str] | None = None, right: int | None = None, why: str | None = None,
          photo: str | None = None) -> dict:
    return {"q": question.strip(), "options": options or [], "right": right, "why": why or None, "photo": photo}


def problem(item: dict) -> str | None:
    """ليش هالسؤال ما ينحفظ؟ None يعني سليم (ممكن ينقصه بس اختيار الصح)."""
    if not item["q"]:
        return "ماكو نص سؤال"
    if len(item["q"]) > QUESTION_ROOM:
        return "السؤال طويل هواية"
    if len(item["options"]) > MAX_OPTIONS:
        return "أكثر من 4 خيارات"
    if len(set(item["options"])) != len(item["options"]):
        return "أكو خيارين متشابهين"
    return None


# ---------------------------------------------------------------- نص مكتوب

def _strip_good(line: str) -> tuple[str, bool]:
    """يشيل علامة الصح من أول السطر أو آخره."""
    bare = line.strip().replace("\ufe0f", "")
    good = bare[:1] in _GOOD or bare[-1:] in _GOOD
    return (bare.strip(_GOOD + " ") if good else bare), good


def _inline(line: str) -> list[str]:
    """«ما وحدة القوة؟ أ) نيوتن ب) جول ج) واط» تصير أربعة أسطر."""
    marks, expected = [], 0
    for match in re.finditer(rf"(?:^|(?<=\s))[(\[]?({_LETTER})\s*[)\]\-–.]\s*(?=\S)", line):
        if not marks and match.start() == 0:
            expected = _LETTERS[match[1]]  # سطر ثاني يبدي من ج
        if _LETTERS[match[1]] == expected:
            marks.append(match.start())
            expected += 1
    if len(marks) < 2:
        return [line]
    edges = [0, *marks, len(line)]
    return [part for a, b in zip(edges, edges[1:], strict=False) if (part := line[a:b].strip())]


def _blocks(text: str) -> list[list[str]]:
    blocks, block = [], []
    for raw in [*text.replace("\r", "").replace("\u200f", "").replace("\u200e", "").split("\n"), ""]:
        if raw.strip():
            block += _inline(raw.strip())
        elif block:
            blocks.append(block)
            block = []
    joined: list[list[str]] = []
    for block in blocks:
        before = joined[-1] if joined else None
        # سطر فارغ بين السؤال وخياراته
        if before and len(before) == 1 and _asks(before[0]) and not _asks(block[0]) and (
                len(block) > 1 or _marked(block[0])) or before and _ANSWER.match(block[0]) and len(block) == 1:
            before += block
        else:
            joined.append(list(block))
    return [part for block in joined for part in _split_numbered(block)]


def _marked(line: str) -> bool:
    return bool(_LETTERED.match(line) or _DASHED.match(line) or _strip_good(line)[1])


def _asks(line: str) -> bool:
    return line.rstrip(" .").endswith(("؟", "?", ":", "：")) and not _marked(line)


def _split_numbered(block: list[str]) -> list[list[str]]:
    """أسئلة مرقمة ورا بعض بدون سطر فارغ، وخياراتها بحروف أو شخطات."""
    starts = [place for place, line in enumerate(block) if _NUMBERED.match(line.translate(_ARABIC_DIGITS))]
    marked = any(_marked(line) for line in block)
    if len(starts) < 2 or starts[0] != 0 or not (marked or all(_asks(block[place]) for place in starts)):
        return [block]
    edges = [*starts, len(block)]
    return [block[a:b] for a, b in zip(edges, edges[1:], strict=False)]


def _without_number(line: str) -> str:
    match = _NUMBERED.match(line.translate(_ARABIC_DIGITS))
    return line[match.end():].strip() if match else line.strip()


def _read_block(lines: list[str]) -> dict:
    answer = None
    if len(lines) > 1 and (match := _ANSWER.match(lines[-1])):
        answer, lines = match[1].strip(), lines[:-1]

    if len(lines) == 1:
        return _true_or_false(_without_number(lines[0]), answer)

    marks = [place for place, line in enumerate(lines) if place and (_LETTERED.match(line) or _DASHED.match(line))]
    numbered = [place for place, line in enumerate(lines) if place and _NUMBERED.match(line.translate(_ARABIC_DIGITS))]
    asks = [place for place, line in enumerate(lines) if _asks(line)]
    first = marks[0] if marks else numbered[0] if numbered else len(lines)
    asked = [place for place in asks if place < first and place + 1 < len(lines)]
    if asked:
        first = asked[-1] + 1
    elif not marks and not numbered:
        first = 1
    question = "\n".join([_without_number(lines[0]), *lines[1:first]])
    options, right = [], None
    for line in lines[first:]:
        text, good = _strip_good(line)
        text = _LETTERED.sub("", _DASHED.sub("", text), count=1)
        text, late = _strip_good(text)
        if not marks and numbered:
            text = _without_number(text)
        if good or late:
            right = len(options) if right is None else -1
        options.append(clip(text, OPTION_ROOM))
    if right is None and answer:
        right = _which(answer, options)
    return draft(question, options, None if right == -1 else right)


def _true_or_false(line: str, answer: str | None) -> dict:
    text, good = _strip_good(line)
    if good or text[-1:] in _BAD or text[:1] in _BAD:
        return draft(text.strip(_BAD + " "), [TRUE, FALSE], 0 if good else 1)
    if match := _VERDICT.search(text):
        return draft(text[:match.start()], [TRUE, FALSE], 0 if match[1] in ("صح", "صحيح") else 1)
    if answer:
        bare = answer.strip(" .()")
        if bare in ("صح", "صحيح", "خطأ", "خطا", "خاطئ", "غلط"):
            return draft(text, [TRUE, FALSE], 0 if bare in ("صح", "صحيح") else 1)
    return draft(text)


def _which(answer: str, options: list[str]) -> int | None:
    bare = answer.strip(" .()[]")
    if bare in options:
        return options.index(bare)
    letter = re.match(rf"^({_LETTER})(?:\s*[)\]\-–.:]|$)", answer.strip(" ([")) if answer else None
    if letter and _LETTERS[letter[1]] < len(options):
        return _LETTERS[letter[1]]
    return None


def read_text(text: str) -> list[dict]:
    """نص بي سؤال أو أكثر → مسودات."""
    return [_read_block(block) for block in _blocks(text)]


def read_options(text: str) -> list[str]:
    """خيارات بس، كل واحد بسطر (أو كلها بسطر بحروف)."""
    item = _read_block(["؟", *[part for line in text.split("\n") if line.strip() for part in _inline(line.strip())]])
    return item["options"]


def as_text(item: dict) -> str:
    """السؤال بصيغة تنسخ، تتعدل، وترجع تندز."""
    options = [f"{'*' if place == item['right'] else '-'} {option}" for place, option in enumerate(item["options"])]
    return "\n".join([item["q"], *options])


# ---------------------------------------------------------------- اختبار تليگرام، والملفات

def read_poll(poll) -> dict:
    """اختبار (Quiz) من تليگرام. إذا موجّه من مكان ثاني تليگرام ما يگول الصح، فنسأل عنه."""
    right = poll.correct_option_id
    if right is None and poll.correct_option_ids:
        right = poll.correct_option_ids[0]
    question = _without_number(re.sub(r"^\[\d+/\d+\]\s*", "", poll.question))
    return draft(question, [clip(option.text, OPTION_ROOM) for option in poll.options], right,
                 (poll.explanation or "")[:WHY_ROOM])


class BadFile(Exception):
    """الرسالة نفسها تنعرض للأدمن."""


def text_of_file(name: str, data: bytes) -> str:
    if name.lower().endswith(".docx"):
        return _docx(data)
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return data.decode("cp1256")  # ملفات ويندوز العربية القديمة
        except UnicodeDecodeError as error:
            raise BadFile("ما گدرت أقرا الملف. احفظه Word (docx) أو txt.") from error


def _docx(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if archive.getinfo("word/document.xml").file_size > 20_000_000:
                raise BadFile("الملف كبير هواية. قسمه.")
            xml = archive.read("word/document.xml").decode("utf-8")
    except (zipfile.BadZipFile, KeyError, UnicodeDecodeError) as error:
        raise BadFile("ملف الـ Word ما ينفتح. احفظه من جديد وجربه.") from error
    lines = []
    for paragraph in re.findall(r"<w:p[ >].*?</w:p>|<w:p/>", xml, re.S):
        paragraph = re.sub(r"<w:(?:br|cr)[^>]*/>", "\n", paragraph).replace("<w:tab/>", " ")
        text = re.sub(r"<(?!/?w:t[ >/])[^>]+>", "", paragraph)
        text = re.sub(r"</?w:t[^>]*>", "", text)
        for code, sign in (("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'"), ("&amp;", "&")):
            text = text.replace(code, sign)
        lines.append(text)
    return "\n".join(lines)
