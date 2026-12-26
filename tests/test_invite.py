"""الدعوات: رابط لكل طالب، نقاط للثنين، هدايا عند أعداد، وتحدي الصديق بامتحان."""

from urllib.parse import unquote

from bot import clock, invites, kept, membership, points, reports, scheduler
from bot.database import db
from tests.conftest import add_quiz, seen


async def newcomer(world, user_id: int, payload: str, name: str = "سارة أحمد علي"):
    phone = world.phone(user_id)
    await phone.say(f"/start {payload}")
    await phone.tap("نبدي")
    await phone.say(name)
    await phone.say("15/08/2008")
    await phone.tap("إي، بيّنه")
    return phone


async def test_invite_link_rewards_both_once(world, ali):
    await ali.press("invite_menu")
    await ali.press("invite_menu")
    ref = await invites.ref_of(10)
    assert f"start=r_{ref}</code>" in ali.screen and "ولا واحد بعد" in ali.screen and "الهدية الجاية عند 1" in ali.screen
    share = [b.url for b in ali.buttons() if b.url][0]
    assert f"start=r_{ref}" in unquote(share) and share.startswith("https://t.me/share/url?")
    sara = await newcomer(world, 11, f"r_{ref}")
    assert await db.value("SELECT total_points FROM users WHERE user_id = 10") == invites.INVITER_POINTS
    assert await db.value("SELECT total_points FROM users WHERE user_id = 11") == invites.NEWCOMER_POINTS
    assert "سارة أحمد</b> سجل من رابطك" in ali.everything() and "دعواتك: <b>1</b>" in ali.everything()
    assert "السفير" in ali.everything() and "هدية البداية" in sara.everything()
    await sara.say(f"/start r_{ref}")  # مرة ثانية: ما تنحسب
    await ali.say(f"/start r_{await invites.ref_of(11)}")  # مسجل من قبل: ما ينحسب لأحد
    assert await db.value("SELECT total_points FROM users WHERE user_id = 10") == invites.INVITER_POINTS
    assert await db.value("SELECT invited_by FROM users WHERE user_id = 10") is None
    kept.forget()
    await ali.press("invite_menu")
    assert "إنت داعي: <b>طالب واحد</b>" in ali.screen and "كسبت: <b>5 نقاط</b>" in ali.screen
    assert "توب الدعوات" in ali.screen and "🥇 علي حسين · <b>دعوة وحدة</b> (إنت)" in seen(ali.screen)
    assert "أكثر الداعين" in await ali.press("leaderboard_invites") and "دعوة وحدة</b> (إنت)" in ali.screen


async def test_bad_links_count_nothing_and_the_code_hides_the_account(world, ali):
    code = await invites.ref_of(10)
    assert code == await invites.ref_of(10) and len(code) == 7 and code != "10" and await invites.user_of(code.lower()) == 10
    for place, payload in enumerate(("r_", "r_!!!", "r_" + "z" * 30, "q_1_", "xx", "r_ABCDEFG")):
        await newcomer(world, 70 + place, payload)
    assert await db.value("SELECT COUNT(*) FROM users WHERE invited_by IS NOT NULL") == 0
    assert await db.value("SELECT total_points FROM users WHERE user_id = 70") == 0
    assert "سجل من رابطك" not in ali.everything()


async def test_invite_counts_only_after_the_subscription(world, ali):
    world.tg.members["@news"] = set()
    await db.run("INSERT INTO channels (channel_id, url, title) VALUES ('@news', 'https://t.me/news', 'الأخبار')")
    membership.reset()
    world.tg.members["@news"].add(10)
    sara = await newcomer(world, 11, f"r_{await invites.ref_of(10)}")
    assert "اشترك" in sara.screen and await invites.total(10) == 0  # واگفة على الاشتراك: بعدها ما انحسبت
    await world.moved("@news", 11)
    assert await invites.total(10) == 1 and "سجل من رابطك" in ali.everything()


async def test_shield_gift_and_the_daily_points_cap(world, ali, monkeypatch):
    monkeypatch.setattr(invites, "PAID_A_DAY", 2)
    await db.run("UPDATE users SET shields = 0 WHERE user_id = 10")
    for number in range(3):
        await newcomer(world, 50 + number, f"r_{await invites.ref_of(10)}", "حسن كريم علي")
    assert await invites.total(10) == 3
    assert await db.value("SELECT total_points FROM users WHERE user_id = 10") == 2 * invites.INVITER_POINTS
    assert await db.value("SELECT shields FROM users WHERE user_id = 10") == 1 and "درع ستريك" in ali.everything()
    assert invites.next_gift(3) == (5, "🧲 وسام «القائد»") and invites.next_gift(20) is None
    assert await invites.user_of("") is None


async def test_buddy_link_counts_as_an_invite(world, ali):
    await ali.press("buddy_menu")
    code = await db.value("SELECT invite_code FROM users WHERE user_id = 10")
    sara = await newcomer(world, 11, f"b_{code}")
    assert await invites.total(10) == 1 and "داعيك تصيرون شركاء" in sara.everything()


async def solve(phone, quiz: int, right: int, total: int = 3) -> None:
    await phone.press(f"exam_go_{quiz}")
    for number in range(total):
        current = next(q for q in map(str, range(total)) if f"رقم {q}" in phone.screen)
        await phone.tap(f"صح{current}" if number < right else "غلط < 1")
        await phone.tap("نتيجتك" if number == total - 1 else "التالي")


async def test_challenge_a_friend_with_an_exam(world, ali):
    quiz = await add_quiz(3)
    await solve(ali, quiz, right=2)
    result = next(m for m in reversed(ali.messages) if "امتحان الحركة" in (m.text or "") and "🏁" in m.text)
    share = unquote(next(b.url for b in ali.buttons(result) if b.url))
    assert f"start=q_{quiz}_{await invites.ref_of(10)}" in share and "جبت 2 من 3" in share
    sara = await newcomer(world, 11, f"q_{quiz}_{await invites.ref_of(10)}")
    assert "علي حسين يتحداك" in sara.everything() and "2 من 3" in sara.everything()
    assert await invites.total(10) == 1  # والتحدي هم دعوة
    await sara.tap("أقبل التحدي")
    assert "يلا نبدي" in str([b.text for b in sara.buttons()])
    await solve(sara, quiz, right=3)
    assert "تحدي علي حسين: هو 2 من 3، غلبته 🏆" in sara.everything()
    assert "سارة أحمد</b> قبل تحديك" in ali.everything() and "وغلبك 😅" in ali.everything()
    await solve(sara, quiz, right=1)  # الإعادة ما ترجع تدز خبر
    assert ali.everything().count("قبل تحديك") == 1


async def test_daily_challenge_can_be_shared(world, ali):
    await db.run("INSERT INTO exams.daily_challenge (q_text, correct, w1) VALUES ('2 + 2؟', '4', '5')")
    await ali.press("daily_open")
    await ali.tap("أ")
    share = unquote(next(b.url for b in ali.buttons() if b.url))
    assert f"start=d_{await invites.ref_of(10)}" in share
    sara = await newcomer(world, 11, f"d_{await invites.ref_of(10)}")
    assert "يتحداك بسؤال اليوم" in sara.everything()
    await sara.tap("افتح التحدي")
    assert "2 + 2؟" in sara.screen


async def test_streak_reminder_and_weekly_champions(world, ali, at):
    quiet = await world.phone(11).register("سارة أحمد علي")
    await quiet.press("tog_alert")
    await db.run("UPDATE users SET current_streak = 6, last_active_date = ? WHERE user_id IN (10, 11)", clock.day(-1))
    fresh = await world.phone(12).register("حسن كريم علي")  # دخل اليوم: ما يوصله
    await scheduler.streaks(world.bot)
    assert "ستريكك 6 أيام" in ali.screen and "ستريكك" not in quiet.everything() + fresh.everything()
    await points.award(10, 30, "exam")
    await points.award(12, 7, "exam")
    at("2026-12-24 19:10")  # خميس: ماكو
    await reports.week(world.bot)
    assert "حصاد" not in ali.everything()
    at("2026-12-25 19:10")  # جمعة
    await reports.week(world.bot)
    assert "🥇 علي حسين · <b>30 نقطة</b>\n🥈 حسن كريم" in ali.everything() and "حصاد" not in quiet.everything()


async def test_home_menu_has_every_section_in_a_tidy_order(world, ali):
    await ali.say("/menu")
    rows = [[b.text for b in row] for row in ali.messages[-1].reply_markup.inline_keyboard]
    assert rows == [["📚 المحاضرات", "✍️ الامتحانات"], ["⭐ تحدي اليوم"], ["👥 سشن جماعي", "⏱ سشن لوحدي"], ["📅 جدولي"],
                    ["🧠 أخطائي", "⚡ امتحان سريع"], ["🎁 ادعُ ربعك واكسب نقاط"], ["🃏 بطاقات الحفظ", "✅ مهامي"],
                    ["🏆 الأوائل"], ["🤝 ربعي", "👤 حسابي"], ["🧮 حاسبة المعدل"], ["🎧 أجواء دراسية", "✉️ كبسولة الزمن"],
                    ["⚙️ الإعدادات", "ℹ️ عن البوت"]]
    styles = [[b.style for b in row] for row in ali.messages[-1].reply_markup.inline_keyboard]
    assert styles == [["primary"] * 2 if len(row) == 2 else ["success"] for row in rows]


async def test_the_top_inside_the_invite_screen_has_no_limit(world, ali):
    sara, omar = await newcomer(world, 11, "xx"), await newcomer(world, 12, "xx", "عمر خالد حسن")
    assert "تكون أول واحد؟" in await sara.press("invite_menu")
    rows = [(100_000 + number, 11 if number < 1000 else 12) for number in range(1040)]
    for user_id, host in rows:
        await db.run("""INSERT INTO users (user_id, full_name, is_registered, invited_by, invite_paid)
                        VALUES (?, 'x', 1, ?, 1)""", user_id, host)
    kept.forget()
    screen = seen(await sara.press("invite_menu"))
    assert "🥇 سارة أحمد · <b>1,000 دعوة</b> (إنت)" in screen and "🥈 عمر خالد · <b>40 دعوة</b>" in screen
    assert "إنت داعي: <b>1,000 طالب</b>" in screen and "مركزك: <b>1</b>" in screen
    assert "مركزك: <b>2</b>" in await omar.press("invite_menu")
    await omar.press("tog_lead")  # خفى اسمه: ما يبين لأحد، وعدده يبقى إله
    kept.forget()
    assert "عمر خالد" not in await sara.press("invite_menu")
    assert "إنت داعي: <b>40 طالب</b>" in await omar.press("invite_menu") and "إنت مخفي" in omar.screen
