"""الدعوات: كل طالب إله رابط. اللي يسجل منه ويدخل البوت ينحسب لصاحب الرابط، وثنينهم ياخذون نقاط.

الرابط بي كود صاحبه (عشوائي، مو رقم حسابه): r_ دعوة، q_ تحدي بامتحان، d_ تحدي اليوم. ورابط الشريك b_ وبطاقة السشن s_
وبطاقات الحفظ f_ هم ينحسبون دعوة لصاحبهم.
الدعوة تنحسب مرة وحدة، لطالب جديد بس، وبعد ما يكمل التسجيل ويعبر الاشتراك.
"""

from urllib.parse import quote

from aiogram import Bot

from bot import clock, people, points
from bot.database import db
from bot.texts import BRAND
from bot.ui import HOME, btn, count, esc, kb, notify, short_name

INVITER_POINTS = 10  # لصاحب الرابط عن كل طالب جديد
NEWCOMER_POINTS = 5  # هدية البداية للي جاي من دعوة
PAID_A_DAY = 10  # دعوات تنطي نقاط باليوم. اللي فوگها تنحسب بالعدد بس، حتى الحسابات الوهمية ما تصير طريق للنقاط
SHIELD_AT = (3, 10)  # درع ستريك هدية عند هالأعداد
BADGES_AT = {1: "a49", 5: "a50", 20: "a51"}

async def ref_of(user_id: int) -> str:
    """كود الطالب بروابطه: عشوائي وثابت، وما ينعرف منه رقم حسابه."""
    code = await db.value("SELECT ref_code FROM users WHERE user_id = ?", user_id)
    if not code:
        await db.run("UPDATE users SET ref_code = ? WHERE user_id = ? AND ref_code IS NULL", people.new_code(7), user_id)
        code = await db.value("SELECT ref_code FROM users WHERE user_id = ?", user_id)
    return code


async def user_of(ref: str) -> int | None:
    if not ref or len(ref) > 12 or not ref.isascii() or not ref.isalnum():
        return None
    return await db.value("SELECT user_id FROM users WHERE ref_code = ? AND is_registered = 1", ref.upper())


async def link(bot: Bot, user_id: int, kind: str = "r", arg: int | None = None) -> str:
    me = await bot.me()
    middle = f"{arg}_" if arg is not None else ""
    return f"https://t.me/{me.username}?start={kind}_{middle}{await ref_of(user_id)}"


def share(url: str, text: str) -> str:
    """رابط تليگرام اللي يفتح قائمة المحادثات حتى يدز الدعوة لأي واحد."""
    return f"https://t.me/share/url?url={quote(url)}&text={quote(text)}"


async def _host(payload: str) -> int | None:
    kind, _, rest = payload.partition("_")
    if kind == "b":
        return await db.value("SELECT user_id FROM users WHERE invite_code = ? AND is_registered = 1", rest)
    if kind == "f":  # بطاقات حفظ من صديق
        return await db.value("""SELECT u.user_id FROM decks d JOIN users u ON u.user_id = d.user_id
                                 WHERE d.code = ? AND u.is_registered = 1""", rest.upper())
    if kind == "s":  # رابط سشن: الدعوة لصاحبه
        return await db.value("""SELECT u.user_id FROM rooms r JOIN users u ON u.user_id = r.host_id
                                 WHERE r.code = ? AND u.is_registered = 1""", rest.upper())
    if kind in ("r", "d", "q"):
        return await user_of(rest.rsplit("_", 1)[-1])
    return None


async def remember(user, payload: str) -> None:
    """طالب جديد فتح البوت من رابط: نتذكر منو دعاه (أول رابط بس)."""
    if user["is_registered"] or user["invited_by"] or not payload:
        return
    host = await _host(payload)
    if host and host != user["user_id"] and not await people.was_here(user["user_id"]):  # حذف حسابه ورجع: مو جديد
        await db.run("UPDATE users SET invited_by = ? WHERE user_id = ? AND invited_by IS NULL", host, user["user_id"])


async def total(user_id: int) -> int:
    return await db.value("SELECT COUNT(*) FROM users WHERE invited_by = ? AND invite_paid = 1", user_id)


def next_gift(done: int) -> tuple[int, str] | None:
    """الهدية الجاية: (عند كم دعوة، شنو هي)."""
    gifts = dict.fromkeys(SHIELD_AT, "🛡 درع ستريك") | {
        need: f"{points.BADGES[badge][0]} وسام «{points.BADGES[badge][1]}»" for need, badge in BADGES_AT.items()}
    for need in sorted(gifts):
        if need > done:
            return need, gifts[need]
    return None


async def settle(bot: Bot, user) -> None:
    """الطالب المدعو دخل البوت: تنحسب الدعوة مرة وحدة، وتنزل النقاط والهدايا."""
    if not user["invited_by"] or user["invite_paid"] or not user["is_registered"]:
        return
    user_id, host_id = user["user_id"], user["invited_by"]
    paid = await db.run("UPDATE users SET invite_paid = 1 WHERE user_id = ? AND invite_paid = 0", user_id)
    host = await people.get(host_id)
    if not paid.rows or not host or not host["is_registered"]:
        return
    await points.award(user_id, NEWCOMER_POINTS, "welcome")
    today = await db.value("SELECT COUNT(*) FROM points_log WHERE user_id = ? AND day = ? AND reason = 'invite'",
                           host_id, clock.day())
    gained = INVITER_POINTS if today < PAID_A_DAY else 0
    await points.award(host_id, gained, "invite")
    done = await total(host_id)
    lines = [f"🎁 <b>{esc(short_name(user['full_name']))}</b> سجل من رابطك!", ""]
    lines.append(f"⭐ +{count(gained, 'point')}   👥 دعواتك: <b>{done}</b>" if gained else f"👥 دعواتك: <b>{done}</b>")
    if done in SHIELD_AT:
        await db.run("UPDATE users SET shields = MIN(COALESCE(shields, 0) + 1, ?) WHERE user_id = ?",
                     people.MAX_SHIELDS, host_id)
        lines.append("🛡 هديتك: <b>درع ستريك</b> يحميك من يوم غياب.")
    if coming := next_gift(done):
        lines.append(f"🎯 باقيلك {coming[0] - done} على: {coming[1]}")
    await notify(bot, host_id, "\n".join(lines), kb(btn("🎁 ادعُ بعد", "invite_menu"), HOME), effect="party")
    await points.celebrate(bot, host_id)
    await notify(bot, user_id, f"🎁 <b>هدية البداية: +{count(NEWCOMER_POINTS, 'point')}</b>\n"
                               f"لأنك جيت من دعوة <b>{esc(short_name(host['full_name']))}</b>. "
                               "وإنت هم ادعُ ربعك واكسب مثله 👇",
                 kb(btn("🎁 ادعُ ربعك", "invite_menu")))


INVITE_TEXT = f"تعال ادرس وياي بـ{BRAND} 📚 محاضرات وامتحانات السادس، وتحدي كل يوم، ونتنافس بالنقاط. سجل من هنا 👇"
