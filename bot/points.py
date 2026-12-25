"""النقاط، الألقاب، والأوسمة. كل وسام إله شرط حقيقي ينقاس."""

from aiogram import Bot

from bot import clock
from bot.database import db
from bot.kept import kept
from bot.ui import HOME, btn, count, duration, kb, notify

# النقاط صعبة بالقصد: السنة طويلة والسشنات هواية، فالألقاب تنراد لها شهور مو أيام. كل مصدر إله حد باليوم.
PAIR = 2  # نقطة لكل جوابين صح (بالامتحان، السريع، والمسابقة)
EXAM_POINTS_A_DAY = 20
STUDY_MINUTES_PER_POINT = 30
STUDY_POINTS_A_DAY = 10
DAILY_POINTS = 2  # تحدي اليوم
HARDEST_FOR = 600  # ثواني: أصعب امتحان ينحسب من كل محاولات الطلاب، فمو بكل مرة
GOAL_POINTS = 2  # كمل هدف دراسة اليوم

TITLES = [(0, "طالب سادس 🎒"), (150, "المجتهد ✏️"), (500, "مشروع بطل 🦾"), (1200, "صياد الدرجات 🎯"),
          (2500, "قاهر الوزاري ⚔️"), (4500, "نخبة العراق 💎"), (7500, "أسطورة العراق 👑"), (12000, "ملك السادس 🔱")]

BADGES = {
    "a1": ("🔥", "مشعل النار", "بديت أول ستريك"),
    "a2": ("🧱", "إرادة حديدية", "ستريك 7 أيام"),
    "a3": ("💎", "الماسي", "ستريك 30 يوم"),
    "a4": ("👑", "أسطورة الالتزام", "ستريك 100 يوم"),
    "a5": ("🦉", "بومة الليل", "بديت سشن بعد الـ 2 بالليل"),
    "a6": ("☀️", "الطير الباكر", "بديت سشن قبل الـ 6 الصبح"),
    "a7": ("🎯", "القناص", "5 أجوبة صح ورا بعض"),
    "a8": ("🚀", "الصاروخ", "خلصت امتحان بأقل من دقيقة، ونصه صح أو أكثر"),
    "a9": ("✨", "المثالي", "100% بامتحان شامل للمادة"),
    "a10": ("🛡", "الحالم", "حددت كلية أحلامك"),
    "a11": ("🤝", "الوفي", "صار عندك شريك دراسة"),
    "a12": ("✉️", "مسافر الزمن", "كتبت كبسولة زمنية"),
    "a13": ("📖", "القارئ", "فتحت 10 محاضرات"),
    "a14": ("🧘", "ملك التركيز", "سشن وحدة 90 دقيقة"),
    "a15": ("📝", "المنظم", "كملت 20 مهمة"),
    "a16": ("🐘", "الوزن الثقيل", "10 ساعات دراسة بيوم واحد"),
    "a17": ("🌟", "النخبة", "دخلت العشرة الأوائل"),
    "a18": ("🥇", "الأول", "تصدرت لوحة الأوائل"),
    "a19": ("📣", "المحفز", "شغّلت التحفيز اليومي بإيدك"),
    "a20": ("😠", "الصامد", "كملت سشن ووضع الرزالة شغّال"),
    "a21": ("🎧", "الذواق", "سمعت 3 مقاطع أجواء"),
    "a22": ("🍀", "المحظوظ", "جاوبت تحدي اليوم صح بأول دقيقة"),
    "a23": ("📐", "المهندس", "100% بالرياضيات"),
    "a24": ("🧪", "الكيميائي", "100% بالكيمياء"),
    "a25": ("⚡", "الفيزيائي", "100% بالفيزياء"),
    "a26": ("🧬", "الطبيب", "100% بالأحياء"),
    "a27": ("🦁", "الأسد", "100% بالعربي"),
    "a28": ("🎩", "البروفيسور", "100% بالإنكليزي"),
    "a29": ("🕌", "المؤمن", "100% بالإسلامية"),
    "a30": ("🏁", "المنهي", "حليت كل الامتحانات الموجودة"),
    "a31": ("🎖", "المخضرم", "شهر ويانا"),
    "a32": ("🎖", "الجنرال", "3 أشهر ويانا"),
    "a33": ("🎖", "الإمبراطور", "سنة ويانا"),
    "a34": ("💡", "المكتشف", "فتحت كل أقسام البوت"),
    "a35": ("📈", "المتصاعد", "50 نقطة بيوم واحد"),
    "a36": ("🦾", "المثابر", "3 مهام قبل الظهر"),
    "a37": ("🩹", "المنعش", "رجعت بعد غياب أسبوع"),
    "a38": ("☕", "ملك الريست", "رجعت للدراسة بأول دقيقة بعد الريست"),
    "a39": ("👻", "الشبح", "درست واسمك مخفي من الأوائل"),
    "a40": ("⚡", "النشط", "رجعت للقائمة 5 مرات بيوم واحد"),
    "a41": ("💬", "المتفاعل", "جاوبت 10 تحديات يومية"),
    "a42": ("🛡", "الدرع", "درعك حمى الستريك من يوم غياب"),
    "a43": ("🐲", "قاتل الوحوش", "80% أو أكثر بأصعب امتحان"),
    "a49": ("📨", "السفير", "صديق سجل من رابط دعوتك"),
    "a50": ("🧲", "القائد", "5 طلاب سجلوا من رابطك"),
    "a51": ("🌍", "صانع الجيل", "20 طالب سجلوا من رابطك"),
    "a52": ("🏁", "المكمّل", "بقيت بسشن جماعي للأخير"),
    "a53": ("🎤", "المضيف", "5 طلاب درسوا بسشن إنت فتحته"),
    "a54": ("🏰", "جيش الـ S", "كملت سشن وصل تير S"),
    "a55": ("🧠", "المصحّح", "صححت 20 غلط من أخطائك"),
    "a56": ("🎯", "صاحب الهدف", "كملت هدف اليوم 7 مرات"),
    "a57": ("🃏", "الحافظ", "حفظت 50 بطاقة"),
    "a58": ("🏆", "بطل المسابقة", "فزت بمسابقة كروب لعبوا بيها 3 أو أكثر"),
    "a59": ("📆", "المخطِّط", "كملت خطة مادة كاملة"),
    "a60": ("🏆", "بطل الأسبوع", "طلعت من أول 3 بنهاية أسبوع"),
    "a61": ("🗓", "بطل الشهر", "طلعت من أول 3 بنهاية شهر"),
    "a44": ("💎", "الثمين", "10 أوسمة"),
    "a45": ("🏅", "المتوج", "20 وسام"),
    "a46": ("🌌", "العالمي", "30 وسام"),
    "a47": ("🌀", "الخارق", "40 وسام"),
    "a48": ("🔱", "الأسطوري", "كل الأوسمة"),
}

# كلمات تكفي حتى نعرف المادة من اسمها
SUBJECT_BADGES = {
    "a23": ("رياضيات",), "a24": ("كيمياء",), "a25": ("فيزياء",), "a26": ("احياء", "أحياء"),
    "a27": ("عربي", "عربية"), "a28": ("انكليزي", "إنكليزي", "انجليزي", "إنجليزي", "english"),
    "a29": ("اسلامية", "إسلامية", "الاسلام", "الإسلام"),
}

# الأقسام اللي لازم تنفتح لوسام المكتشف
SECTIONS = {"exams", "daily", "timer", "tasks", "partner", "vibes", "account", "board", "settings", "about",
            "rooms", "plan", "mistakes", "cards", "average"}


# منين تجي النقاط (points_log.reason)
REASONS = {"exam": "✍️ امتحانات", "quick": "⚡ امتحان سريع", "daily": "⭐ تحدي اليوم", "study": "⏱ دراسة",
           "room": "👥 سشنات جماعية", "invite": "🎁 دعوات", "welcome": "🎁 هدية البداية", "goal": "🎯 هدف اليوم",
           "fixed": "🧠 تصحيح أخطاء", "contest": "🏆 مسابقات"}


def title_of(points: int) -> tuple[str, int | None]:
    """اللقب الحالي، وكم نقطة يحتاج اللقب الجاي (None إذا وصل للأخير)."""
    current, following = TITLES[0][1], None
    for need, name in TITLES:
        if points >= need:
            current = name
        else:
            following = need
            break
    return current, following


async def award(user_id: int, amount: int, reason: str) -> None:
    if amount <= 0:
        return
    async with db.tx():
        await db.run("UPDATE users SET total_points = total_points + ? WHERE user_id = ?", amount, user_id)
        await db.run(
            "INSERT INTO points_log (user_id, amount, reason, day) VALUES (?, ?, ?, ?)",
            user_id, amount, reason, clock.day(),
        )


async def award_capped(user_id: int, amount: int, reason: str, a_day: int) -> int:
    """نقاط إلها حد باليوم. يرجع اللي انحسب منها."""
    async with db.tx():
        had = await db.value("SELECT SUM(amount) FROM points_log WHERE user_id = ? AND day = ? AND reason = ?",
                             user_id, clock.day(), reason, default=0)
        amount = max(min(amount, a_day - had), 0)
        await award(user_id, amount, reason)
    return amount


async def award_study(user_id: int, minutes: int, before: int = 0) -> int:
    """نقاط الدراسة بحد يومي، حتى المؤقت المتروك ما يصير طريق للغش.

    before: دقايق انحسبت اليوم قبل هذني، حتى الباقي من القسمة (25 دقيقة من كل 30) ما يضيع بين الجولات.
    """
    earned = (before + minutes) // STUDY_MINUTES_PER_POINT - before // STUDY_MINUTES_PER_POINT
    return await award_capped(user_id, earned, "study", STUDY_POINTS_A_DAY)


async def award_pair(user_id: int, good: int, reason: str, a_day: int) -> int:
    """نقطة على كل ثاني جواب صح. good: كم جواب صح انحسب لحد هسه، وياه هذا."""
    return await award_capped(user_id, 1, reason, a_day) if good and good % PAIR == 0 else 0


async def studied_today(user_id: int) -> int:
    return await db.value("SELECT SUM(minutes_studied) FROM study_history WHERE user_id = ? AND session_date = ?",
                          user_id, clock.day(), default=0)


async def goal_reached(user_id: int) -> int | None:
    """كمل هدف دراسته هاليوم توه؟ يرجع الهدف بالدقايق، مرة وحدة باليوم، ونقاطه تنزل."""
    goal = await db.value("SELECT day_goal FROM users WHERE user_id = ? AND is_registered = 1", user_id, default=0)
    if not goal or await studied_today(user_id) < goal:
        return None
    async with db.tx():
        if await bump(user_id, "goal") > 1:
            return None
        await bump(user_id, "goals", "")
        await award(user_id, GOAL_POINTS, "goal")
    return goal


async def bump(user_id: int, key: str, day: str | None = None) -> int:
    """عدّاد: يزيد واحد ويرجع المجموع. day="" يعني عداد طول العمر."""
    day = clock.day() if day is None else day
    async with db.tx():
        await db.run(
            """INSERT INTO counters (user_id, key, day, n) VALUES (?, ?, ?, 1)
               ON CONFLICT(user_id, key, day) DO UPDATE SET n = n + 1""",
            user_id, key, day,
        )
        return await db.value("SELECT n FROM counters WHERE user_id = ? AND key = ? AND day = ?", user_id, key, day)


async def counted(user_id: int, key: str, day: str | None = None) -> int:
    day = clock.day() if day is None else day
    return await db.value(
        "SELECT n FROM counters WHERE user_id = ? AND key = ? AND day = ?", user_id, key, day, default=0
    )


async def visit(user_id: int, section: str) -> None:
    await db.run(
        "INSERT OR IGNORE INTO counters (user_id, key, day, n) VALUES (?, ?, '', 1)", user_id, f"seen:{section}"
    )


async def unlock(user_id: int, *badges: str) -> list[str]:
    fresh = []
    for badge in badges:
        if badge in BADGES and (await db.run(
            "INSERT OR IGNORE INTO user_achievements (user_id, achievement_id) VALUES (?, ?)", user_id, badge
        )).rows:
            fresh.append(badge)
    return fresh


async def _earned(user_id: int) -> set[str] | None:
    """الأوسمة اللي تستحق من الأرقام المحفوظة. None: بعده ما سجل."""
    user = await db.one("SELECT * FROM users WHERE user_id = ?", user_id)
    if not user or not user["is_registered"]:
        return None
    earned = set()

    def give(badge: str, condition) -> None:
        if condition:
            earned.add(badge)

    longest = user["longest_streak"] or 0
    for badge, need in (("a1", 1), ("a2", 7), ("a3", 30), ("a4", 100)):
        give(badge, longest >= need)
    give("a10", user["dream_college"])
    give("a11", user["study_buddy_id"])
    give("a12", await db.value("SELECT 1 FROM time_capsules WHERE user_id = ? LIMIT 1", user_id))
    give("a13", await db.value("SELECT COUNT(*) FROM counters WHERE user_id = ? AND key LIKE 'lecture:%'",
                               user_id) >= 10)
    give("a14", await db.value("SELECT MAX(minutes_studied) FROM study_history WHERE user_id = ?",
                               user_id, default=0) >= 90)
    give("a15", await counted(user_id, "tasks_done", "") >= 20)
    give("a16", await db.value(
        """SELECT MAX(total) FROM (SELECT SUM(minutes_studied) AS total FROM study_history
           WHERE user_id = ? GROUP BY session_date)""", user_id, default=0) >= 600)
    give("a21", await db.value("SELECT COUNT(*) FROM counters WHERE user_id = ? AND key LIKE 'vibe:%'", user_id) >= 3)
    give("a34", await db.value("SELECT COUNT(*) FROM counters WHERE user_id = ? AND key LIKE 'seen:%'",
                               user_id) >= len(SECTIONS))
    give("a35", await db.value(
        """SELECT MAX(total) FROM (SELECT SUM(amount) AS total FROM points_log
           WHERE user_id = ? GROUP BY day)""", user_id, default=0) >= 50)
    give("a41", await db.value("SELECT COUNT(*) FROM daily_answers_log WHERE user_id = ?", user_id) >= 10)
    invited = await db.value("SELECT COUNT(*) FROM users WHERE invited_by = ? AND invite_paid = 1", user_id)
    for badge, need in (("a49", 1), ("a50", 5), ("a51", 20)):
        give(badge, invited >= need)
    for badge, key, need in (("a55", "fixed", 20), ("a56", "goals", 7), ("a57", "cards", 50), ("a58", "contests_won", 1),
                             ("a59", "plans_done", 1)):
        give(badge, await counted(user_id, key, "") >= need)
    give("a52", await db.value("SELECT 1 FROM room_people WHERE user_id = ? AND finished = 1 LIMIT 1", user_id))
    give("a53", await db.value(
        """SELECT 1 FROM rooms WHERE host_id = ? AND kind IN ('bot', 'team') AND phase = 'done' AND people >= 5
           LIMIT 1""", user_id))
    days = await db.value("SELECT julianday('now') - julianday(join_date) FROM users WHERE user_id = ?",
                          user_id, default=0)
    for badge, need in (("a31", 30), ("a32", 90), ("a33", 365)):
        give(badge, days >= need)
    if user["show_in_leaderboard"] and user["total_points"] > 0:
        above = await db.value(  # يكفينا نعرف أكو 10 فوگه لو لا، مو كلهم
            """SELECT COUNT(*) FROM (SELECT 1 FROM users WHERE is_registered = 1 AND show_in_leaderboard = 1
               AND total_points > ? LIMIT 10)""", user["total_points"])
        give("a17", above < 10)
        give("a18", above == 0)
    await _earned_in_exams(user_id, give)
    return earned


async def _earned_in_exams(user_id: int, give) -> None:
    perfect = await db.all(
        """SELECT DISTINCT q.subject_id, COALESCE(s1.name, s2.name, s3.name, '') AS subject
           FROM scores_history h JOIN quizzes q ON q.id = h.target_id
           LEFT JOIN subjects s1 ON s1.id = q.subject_id
           LEFT JOIN chapters c2 ON c2.id = q.chapter_id LEFT JOIN subjects s2 ON s2.id = c2.subject_id
           LEFT JOIN topics t ON t.id = q.topic_id LEFT JOIN chapters c3 ON c3.id = t.chapter_id
           LEFT JOIN subjects s3 ON s3.id = c3.subject_id
           WHERE h.user_id = ? AND h.finished = 1 AND h.score = h.total_questions AND h.total_questions >= 5""",
        user_id)
    give("a9", any(row["subject_id"] for row in perfect))
    for badge, words in SUBJECT_BADGES.items():
        give(badge, any(word in row["subject"].lower() for row in perfect for word in words))
    left = await db.value(
        """SELECT COUNT(*) FROM quizzes q WHERE EXISTS (SELECT 1 FROM questions WHERE quiz_id = q.id)
           AND NOT EXISTS (SELECT 1 FROM scores_history h
                           WHERE h.user_id = ? AND h.target_id = q.id AND h.finished = 1)""", user_id)
    done = await db.value("SELECT COUNT(DISTINCT target_id) FROM scores_history WHERE user_id = ? AND finished = 1",
                          user_id)
    give("a30", left == 0 and done >= 3)
    hardest = await kept("hardest", lambda: db.slow.value(
        """SELECT target_id FROM scores_history WHERE counted = 1 AND finished = 1 AND total_questions > 0
           GROUP BY target_id HAVING COUNT(*) >= 5
           ORDER BY AVG(score * 1.0 / total_questions) LIMIT 1"""), HARDEST_FOR)
    if hardest:
        give("a43", await db.value(
            """SELECT 1 FROM scores_history WHERE user_id = ? AND target_id = ? AND counted = 1 AND finished = 1
               AND score * 100 >= total_questions * 80""", user_id, hardest))


async def review(user_id: int, *extra: str) -> list[str]:
    """يفتح كل وسام مستحق (وأي وسام صار بهاللحظة) ويرجع الجديد بس."""
    earned = await _earned(user_id)
    if earned is None:
        return []
    fresh = await unlock(user_id, *sorted(earned | set(extra), key=lambda b: int(b[1:])))
    total = await db.value("SELECT COUNT(*) FROM user_achievements WHERE user_id = ?", user_id)
    for badge, need in (("a44", 10), ("a45", 20), ("a46", 30), ("a47", 40), ("a48", len(BADGES) - 1)):
        if total >= need:
            fresh += await unlock(user_id, badge)
    return fresh


async def promoted(user_id: int) -> str | None:
    """اللقب الجديد إذا نقاط الطالب عبرت عتبته من آخر مرة. أول مرة نسجل لقبه بس، بدون تبشير."""
    total = await db.value("SELECT total_points FROM users WHERE user_id = ?", user_id, default=0)
    level = sum(total >= need for need, _ in TITLES) - 1
    known = await db.value("SELECT n FROM counters WHERE user_id = ? AND key = 'rank' AND day = ''", user_id)
    if known != level:
        await db.run(
            """INSERT INTO counters (user_id, key, day, n) VALUES (?, 'rank', '', ?)
               ON CONFLICT(user_id, key, day) DO UPDATE SET n = excluded.n""", user_id, level)
    return TITLES[level][1] if known is not None and level > known else None


async def celebrate(bot: Bot, user_id: int, *extra: str) -> None:
    """يراجع هدف اليوم والأوسمة واللقب، ويبشّر الطالب بالجديد برسالة وحدة وياها قصاصات."""
    goal = await goal_reached(user_id)
    fresh, title = await review(user_id, *extra), await promoted(user_id)
    if not goal and not fresh and not title:
        return
    parts = [f"🎯 <b>كملت هدف اليوم: {duration(goal)} دراسة!</b>\n⭐ +{count(GOAL_POINTS, 'point')}"] if goal else []
    if title:
        parts.append(f"🎖 <b>لقب جديد: {title}</b>\nنقاطك رفعتك مرتبة. كمّل!")
    if fresh:
        lines = [f"{BADGES[b][0]} <b>{BADGES[b][1]}</b>: {BADGES[b][2]}" for b in fresh[:10]]
        parts.append(("🏅 <b>وسام جديد!</b>" if len(fresh) == 1 else "🏅 <b>أوسمة جديدة!</b>") + "\n\n" + "\n".join(lines))
    await notify(bot, user_id, "\n\n".join(parts), kb([btn("🏅 كل أوسمتي", "view_achievements"), HOME]), effect="party")
