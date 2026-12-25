"""شنو يفهم البوت من كلام الكروب: «سشن دراسي كيمياء 50 10 4»، «وقف السشن»، «مسابقة فيزياء»…

الكلام الطويل والعادي ينترك: لازم الجملة كلها تكون الأمر، حتى البوت ما يتدخل بسوالفهم.
"""

import re
from typing import NamedTuple

from bot.rooms import REST, ROUNDS, STUDY

SUBJECTS = {
    "كيمياء": "الكيمياء", "فيزياء": "الفيزياء", "احياء": "الأحياء", "رياضيات": "الرياضيات", "عربي": "العربي",
    "ادب": "الأدب", "قواعد": "القواعد", "انكليزي": "الإنكليزي", "انجليزي": "الإنكليزي", "اسلاميه": "الإسلامية",
    "حاسوب": "الحاسوب", "فرنسي": "الفرنسي", "اقتصاد": "الاقتصاد", "تاريخ": "التاريخ", "جغرافيه": "الجغرافية",
    "وزاري": "أسئلة وزارية", "وزاريات": "أسئلة وزارية",
}
_FILLER = {"دقيقه", "دقايق", "دقاييق", "جولات", "جوله", "ل", "عن", "ماده", "لماده", "على", "مال", "و",
           "ساعه", "ساعات", "ساعتين", "ساعتان"}
_SAME = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "گ": "ك", "چ": "ج", "پ": "ب", "ئ": "ي", "ؤ": "و",
                       # نفس الحرف من كيبورد كردي أو فارسي أو أوردو: شكله واحد، ورقمه غير
                       "ە": "ه", "ہ": "ه", "ھ": "ه", "ۃ": "ه", "ۀ": "ه", "ک": "ك", "ی": "ي", "ے": "ي"})
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

_SESSION = r"(?:سشن|سيشن|سشين|جلسه|session)"
_ASK = (r"(?:(?:يلا|يله|هسه|بوت|اريد|نريد|خل|خلي|افتح|افتحو|افتحوا|سوي|سوو|سووا|نسوي|نفتح|نبدي|ابدي|ابدا"
        r"|شغل) )*")
_OPEN = re.compile(
    rf"{_ASK}{_SESSION}(?P<kind>(?: (?:دراسي|دراسيه|دراسه|جماعي|جديد))*)(?P<rest>(?: .+)?)")
_ORDERS = {
    "show": re.compile(r"(?:وين |طلع |بين |شوف )?السشن(?: الحالي| هسه)?"),
    "top": re.compile(r"توب (?:ال)?(?:سشنات|سشن|كروب|كروبات|دراسه)"),
    "go": re.compile(r"(?:يلا |يله )?(?:ابدي|ابدا|ابدو|ابدوا|بدي|نبدي) السشن"),
    "pause": re.compile(r"(?:وقف|وكف|اوقف|اوكف|وقفو|وقفوا|وقفه) (?:السشن|للسشن)"),
    "resume": re.compile(r"(?:كمل|كملو|كملوا|رجع|شغل) السشن"),
    "rest": re.compile(r"(?:انطي |انطيهم |انطينا )?(?:استراحه|ريست|بريك)(?: السشن| للسشن)(?: (?P<n>\d{1,2}))?"
                       r"(?: دقيقه| دقايق)?"),
    "plus": re.compile(r"(?:زيد|زيدو|زيدوا|مدد|زود)(?: وقت)? (?:السشن|للسشن) (?P<n>\d{1,2})(?: دقيقه| دقايق)?"),
    "minus": re.compile(r"(?:نقص|قلل)(?: وقت)? (?:السشن|للسشن) (?P<n>\d{1,2})(?: دقيقه| دقايق)?"),
    "skip": re.compile(r"(?:طفر|تخطي)(?: مرحله)? السشن"),
    "end": re.compile(r"(?:انهي|انهاء|نهي|سد) السشن"),
    "kill": re.compile(r"(?:الغي|الغاء) السشن"),
    "quiz_end": re.compile(r"(?:وقف|وكف|اوقف|اوكف|وقفو|وقفوا|انهي|سد|الغي|الغاء) (?:ال)?مسابق(?:ه|ات)"),
    "quiz": re.compile(rf"{_ASK}(?:ال)?مسابق(?:ه|ات)(?P<rest>(?: .+)?)"),
}


class Order(NamedTuple):
    what: str
    plan: tuple[int, int, int] | None = None
    topic: str | None = None
    minutes: int | None = None


def plain(text: str) -> str:
    """نفس الكلمة بشكل واحد: بدون تشكيل ولا تطويل، والحروف المتشابهة سوا."""
    text = re.sub(r"[\u064b-\u0655\u0640\u200b-\u200f\u2060-\u2069\ufeff]", "", text.lower())
    text = text.translate(_SAME).translate(_DIGITS)
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def details(rest: str) -> tuple[tuple[int, int, int] | None, str | None, int]:
    """(الخطة، المادة، كم كلمة ما انفهمت) من تكملة الجملة."""
    words = rest.split()
    numbers = [int(word) for word in words if word.isdigit() and len(word) <= 3]
    plan = None
    if hours := re.search(r"(\d{1,2}) ساعات|(ساعتين|ساعتان)|(ساعه)", rest):
        plan = (50, 10, int(hours[1]) if hours[1] else 2 if hours[2] else 1)
    elif numbers:
        work = numbers[0]
        plan = (work, numbers[1] if len(numbers) > 1 else max(5, work // 5), numbers[2] if len(numbers) > 2 else 1)
    if plan and not all(low <= value <= high for value, (low, high) in zip(plan, (STUDY, REST, ROUNDS), strict=True)):
        plan = None
    topic, unknown = None, 0
    for word in words:
        bare = re.sub(r"^(?:بال|لل|ال|ب|ل)(?=\w{3})", "", word)
        if name := SUBJECTS.get(word) or SUBJECTS.get(bare):
            topic = topic or name
        elif not word.isdigit() and word not in _FILLER:
            unknown += 1
    return plan, topic, unknown


EVERY = "*"  # مسابقة من كل المواد


def quiz_topic(rest: str) -> tuple[str | None, int]:
    """(المادة أو EVERY، كم كلمة ما انفهمت) من تكملة «مسابقة …»."""
    if re.fullmatch(r" ?(?:(?:من |ب)?كل المواد|منوعه|مشكله|عامه)", rest):
        return EVERY, 0
    return details(re.sub(r" (?:اسيله|سوال|يلا|هسه|جديده)(?= |$)", "", rest))[1:]


def read(text: str) -> Order | None:
    """أمر البوت من رسالة بالكروب، أو None إذا الكلام مو إله."""
    if len(text) > 80 or "\n" in text:
        return None
    said = plain(text)
    if "سشن" not in said and "سيشن" not in said and "سشين" not in said and "session" not in said \
            and "مسابق" not in said and not said.startswith(("توب ", "جلسه")):
        return None
    for what, pattern in _ORDERS.items():
        if match := pattern.fullmatch(said):
            found = match.groupdict()
            if what == "quiz":
                topic, unknown = quiz_topic(found["rest"])
                return Order("quiz", topic=topic) if not unknown else None
            return Order(what, minutes=int(found["n"]) if found.get("n") else None)
    match = _OPEN.fullmatch(said)
    if not match:
        return None
    plan, topic, unknown = details(match["rest"])
    known = bool(match["kind"])  # «سشن دراسي»: واضحة. «سشن» وحدها لازم كل اللي وراها مفهوم
    if unknown > (1 if known else 0) or (said.startswith("جلسه") and not known):
        return None
    return Order("open", plan, topic)
