"""قراءة المواليد شلون ما انكتبت: أي ترتيب، أي فاصلة، بصفر أو بدونه، أرقام ملزوكة، وأسماء الشهور."""

import re
from datetime import date

from bot import clock
from bot.chat_words import plain
from bot.reports import MONTHS
from bot.ui import age_on

AGES = (10, 70)
USUAL = (14, 30)  # عمر طلابنا: يحسمها إذا السنة برقمين وتنقرا بوجهين (08/08/15)

_NAMES = (
    ("كانون الثاني", "كانون ثاني", "يناير", "january", "jan"), ("شباط", "فبراير", "february", "feb"),
    ("اذار", "مارس", "march", "mar"), ("نيسان", "ابريل", "april", "apr"), ("ايار", "مايس", "مايو", "may"),
    ("حزيران", "يونيو", "june", "jun"), ("تموز", "يوليو", "july", "jul"), ("اب", "اغسطس", "august", "aug"),
    ("ايلول", "سبتمبر", "september", "sept", "sep"), ("تشرين الاول", "تشرين اول", "اكتوبر", "october", "oct"),
    ("تشرين الثاني", "تشرين ثاني", "نوفمبر", "november", "nov"), ("كانون الاول", "كانون اول", "ديسمبر", "december", "dec"))
_MONTH_OF = {name: number for number, names in enumerate(_NAMES, 1) for name in names}
_LETTERS = r"[^\W\d_]"
_BY_NAME = re.compile(rf"(?<!{_LETTERS})(?:{'|'.join(sorted(_MONTH_OF, key=len, reverse=True))})(?!{_LETTERS})")
_BY_NUMBER = re.compile(r"شهر ?([0-9]{1,2})(?![0-9])")


def said(day: date) -> str:
    """«15 آب 2008»: بالحروف حتى يبين اليوم من الشهر."""
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def read(text: str) -> date | None:
    """المواليد من كلام الطالب، أو None إذا ناقصة أو تنقرا بوجهين وما ينعرف أي واحد."""
    text = plain(text).replace("_", " ")
    month = None
    if found := _BY_NAME.search(text):
        month = _MONTH_OF[found[0]]
    elif found := _BY_NUMBER.search(text):
        month = int(found[1])
    if found:
        text = f"{text[:found.start()]} {text[found.end():]}"
    numbers = re.findall(r"[0-9]+", text)
    if month:
        return _best(_with_month(numbers, month)) if len(numbers) == 2 else None
    if len(numbers) == 1:
        return _stuck(numbers[0])
    return _best(_three(numbers)) if len(numbers) == 3 else None


def _year(digits: str) -> int:
    if len(digits) > 2:
        return int(digits)
    now = clock.today().year
    return now // 100 * 100 + int(digits) - (100 if int(digits) > now % 100 else 0)


def _day(year: str, month: str | int, day: str) -> date | None:
    """تاريخ صحيح وعمره معقول، أو None."""
    try:
        born = date(_year(year), int(month), int(day))
    except (ValueError, OverflowError):
        return None
    return born if len(year) in (1, 2, 4) and AGES[0] <= age_on(born, clock.today()) <= AGES[1] else None


def _best(options: list[date | None]) -> date | None:
    """الأول بالترتيب، والأولوية للي عمره عمر طالب."""
    options = [one for one in options if one]
    usual = [one for one in options if USUAL[0] <= age_on(one, clock.today()) <= USUAL[1]]
    return (usual or options or [None])[0]


def _with_month(numbers: list[str], month: int) -> list[date | None]:
    first, last = numbers
    return [_day(last, month, first), _day(first, month, last)]


def _three(numbers: list[str]) -> list[date | None]:
    a, b, c = numbers
    sure = [spot for spot, digits in enumerate(numbers) if len(digits) > 2 or int(digits) > 31]
    if len(sure) > 1:
        return []
    orders = {2: [_day(c, b, a) or _day(c, a, b)],  # يوم شهر سنة، وإذا ما تصير: شهر يوم سنة
              0: [_day(a, b, c) or _day(a, c, b)],
              1: [_day(b, c, a) or _day(b, a, c)]}
    return orders[sure[0]] if sure else orders[2] + orders[0]


def _stuck(digits: str) -> date | None:
    """ملزوكة: 15082008، 1582008، 20080815، 150808. إذا اليوم والشهر ينقسمون بوجهين (1112008) ما نخمن."""
    if not 5 <= len(digits) <= 8:
        return None
    ways = [(digits[-4:], digits[:-4], False), (digits[:4], digits[4:], True),
            (digits[-2:], digits[:-2], False), (digits[:2], digits[2:], True)]
    if len(digits) == 6:  # 200811: يوم 20 شهر 8، أقرب من 2008/1/1
        ways[1], ways[2] = ways[2], ways[1]
    options = []
    for year, rest, year_first in ways:
        halves = [(rest[:cut], rest[cut:]) for cut in (1, 2) if 1 <= len(rest) - cut <= 2]
        month_first = {one for a, b in halves if (one := _day(year, a, b))}
        day_first = {one for a, b in halves if (one := _day(year, b, a))}
        found = (month_first or day_first) if year_first else (day_first or month_first)
        if len(found) > 1:
            return None
        options += found
    return _best(options)
