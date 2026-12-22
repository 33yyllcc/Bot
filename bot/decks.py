"""بطاقات الحفظ: المجموعات، قراءة البطاقات من الكلام، ومواعيد رجوعها. الشاشات بـ handlers/cards.py."""

from bot import clock
from bot.database import db
from bot.ui import clip

BOXES = (0, 1, 3, 7, 14, 30)  # أيام قبل ما ترجع البطاقة: كل ما يعرفها تصعد صندوق، وإذا نساها ترجع للأول
KNOWN = 3  # من هالصندوق وفوگ نعتبرها ثابتة بذاكرته
MAX_DECKS, MAX_CARDS = 20, 300
FRONT, BACK = 300, 600


async def deck_of(user_id: int, deck_id: int):
    return await db.one("SELECT * FROM decks WHERE id = ? AND user_id = ?", deck_id, user_id)


async def card_of(user_id: int, card_id: int):
    return await db.one("SELECT c.* FROM cards c JOIN decks d ON d.id = c.deck_id WHERE c.id = ? AND d.user_id = ?",
                        card_id, user_id)


async def due_total(user_id: int, deck_id: int = 0) -> int:
    """كم بطاقة للمراجعة اليوم (0 = بكل المجموعات)."""
    return await db.value(
        """SELECT COUNT(*) FROM cards c JOIN decks d ON d.id = c.deck_id
           WHERE d.user_id = ?1 AND (?2 = 0 OR d.id = ?2) AND c.due <= ?3""", user_id, deck_id, clock.day())


def cards_in(text: str) -> list[tuple[str, str]]:
    """بطاقات من كلام: «سؤال = جواب» بكل سطر، أو بطاقة وحدة سؤالها أول سطر."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    pairs = [line.split("=", 1) for line in lines if "=" in line]
    if pairs:
        return [(clip(front.strip(), FRONT), clip(answer.strip(), BACK))
                for front, answer in pairs if front.strip() and answer.strip()]
    return [(clip(lines[0], FRONT), "\n".join(lines[1:])[:BACK])] if len(lines) > 1 else []


async def put(deck_id: int, found: list[tuple[str, str]]) -> int:
    """يضيف البطاقات الجديدة، بدون تكرار نفس السؤال. يرجع كم وحدة انضافت."""
    async with db.tx():
        have = {row["front"] for row in await db.all("SELECT front FROM cards WHERE deck_id = ?", deck_id)}
        fresh = [(front, answer) for front, answer in dict(found).items() if front not in have][:MAX_CARDS - len(have)]
        for front, answer in fresh:
            await db.run("INSERT INTO cards (deck_id, front, back, due) VALUES (?, ?, ?, ?)",
                         deck_id, front, answer, clock.day())
    return len(fresh)


async def next_card(user_id: int, deck_id: int):
    """البطاقة الجاية: اللي وصل يومها، والأقدم مشافة أول (0 = من كل المجموعات)."""
    return await db.one(
        """SELECT c.* FROM cards c JOIN decks d ON d.id = c.deck_id
           WHERE d.user_id = ?1 AND (?2 = 0 OR d.id = ?2) AND c.due <= ?3 ORDER BY c.seen, c.due, c.id LIMIT 1""",
        user_id, deck_id, clock.day())
