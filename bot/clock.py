"""الوقت بتوقيت بغداد، مهما كان توقيت السيرفر (العراق +3 طول السنة)."""

import time
from datetime import date, datetime, timedelta, timezone

BAGHDAD = timezone(timedelta(hours=3), "Asia/Baghdad")


def now() -> datetime:
    return datetime.now(BAGHDAD)


def today() -> date:
    return now().date()


def day(offset: int = 0) -> str:
    """تاريخ اليوم (أو قبله وبعده) بصيغة 2026-12-22."""
    return (today() + timedelta(days=offset)).isoformat()


def epoch() -> int:
    return int(time.time())


def millis() -> int:
    return int(time.time() * 1000)
