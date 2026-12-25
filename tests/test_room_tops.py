"""توب السشنات، التيرات، صفحة السشن، والسشن اليومي وحصاد الأسبوع بالكروبات."""

from bot import clock, kept, reports, rooms
from bot.database import db
from bot.handlers import telegram_groups
from tests.conftest import seen


async def finished(title: str, minutes: dict[int, int], kind: str = "bot", days_ago: int = 0,
                   chat_id: int | None = None) -> int:
    """سشن خلص، وكل طالب ودقايقه."""
    room = await rooms.create(next(iter(minutes)), title, (50, 10, 2), kind, chat_id=chat_id)
    at = clock.epoch() - days_ago * 86400
    for user_id, studied in minutes.items():
        await db.run("""INSERT INTO room_people (room_id, user_id, name, state, joined_at, seconds, finished)
                        VALUES (?, ?, ?, 'in', ?, ?, 1)""", room["id"], user_id, f"طالب{user_id}", at, studied * 60)
    await db.run("""UPDATE rooms SET phase = 'done', began_at = ?, ended_at = ?, minutes = ?, people = ?, studied_s = 6000
                    WHERE id = ?""", at, at, sum(minutes.values()), len(minutes), room["id"])
    return room["id"]


async def test_tops_tiers_and_the_page_of_a_session(world, ali):
    await world.phone(11, "Hasan").register("حسن كريم علي")
    await world.phone(12, "Sara").register("سارة أحمد علي")
    await db.run("UPDATE users SET show_in_leaderboard = 0 WHERE user_id = 12")
    big = await finished("أبطال <الفيزياء>", {10: 1700, 11: 1500, 12: 100, 77: 50})
    await finished("سشن صغير", {10: 30})  # أقل من تير D: ما يدخل التوب
    await finished("القديم", {11: 900}, days_ago=30)
    await ali.press("rooms_top")
    assert "🚀B · <b>أبطال &lt;الفيزياء&gt;</b>" in ali.screen and "3,350 دقيقة · 4 طلاب" in ali.screen
    assert "سشن صغير" not in ali.screen and "القديم" not in ali.screen
    await ali.tap("كل الوقت")
    assert "🥈 ⚡C · <b>القديم</b>" in ali.screen
    await ali.tap("شنو التير")
    assert "من 15,000 دقيقة" in ali.screen and "تير الكروب" in ali.screen
    await ali.press("rooms_top_people")
    assert "🥇 طالب10" in ali.screen and "(إنت)" in ali.screen and "طالب12" not in ali.screen and "طالب77" not in ali.screen
    await ali.press(f"rooms_page_{big}")
    assert "🥇 <b>طالب10</b> (إنت) · 1700 د" in ali.screen
    assert "🥈 <b>طالب11</b>" in ali.screen and "طالب12" not in ali.screen
    assert "وياهم طالبين ما يحبون يبين اسمهم" in ali.screen and "تير B" in ali.screen
    assert not any("اخفيه" in b.text for b in ali.buttons())
    # المالك يخفي سشن اسمه مو مناسب
    boss = await world.phone(1, "Boss").register("مصطفى علي حسن")
    await boss.press(f"rooms_page_{big}")
    await boss.tap("اخفيه من التوب")
    kept.forget()
    await ali.press("rooms_top")
    assert "أبطال" not in ali.screen
    await ali.press(f"rooms_page_{big}")
    assert "مو موجود" in ali.alerts[-1]
    await ali.press(f"rx_room_{big}")  # الطالب ما يگدر يرجعه
    assert await db.value("SELECT hidden FROM rooms WHERE id = ?", big) == 1


async def test_top_groups_and_a_running_session(world, ali, hands):
    for chat_id, title, minutes in ((-1, "كروب الأوائل", 6000), (-2, "كروب <ثاني>", 700)):
        await db.run("INSERT INTO chats (chat_id, title, added_at) VALUES (?, ?, 0)", chat_id, title)
        await finished(title, {10: minutes}, "group", chat_id=chat_id)
    await ali.press("rooms_top_chats")
    assert "🥇 🚀B · <b>كروب الأوائل</b>" in ali.screen and "🥈 🌱D · <b>كروب &lt;ثاني&gt;</b>" in ali.screen
    await db.run("UPDATE chats SET hidden = 1 WHERE chat_id = -1")
    kept.forget()
    await ali.press("rooms_top_chats")
    assert "كروب الأوائل" not in ali.screen
    # سشن شغّال هسه يبين بالتوب، ويندخل من صفحته
    await ali.press("rm_go_90_20_2")
    room = await db.one("SELECT * FROM rooms ORDER BY id DESC LIMIT 1")
    await rooms.begin(room["id"])
    await db.run("UPDATE room_people SET seconds = 6000 WHERE room_id = ?", room["id"])  # 100 دقيقة قبل
    hands(70)
    await ali.press("rooms_top")
    assert "سشن Ali</b> 🟢" in ali.screen
    hasan = await world.phone(11, "Hasan").register("حسن كريم علي")
    await hasan.press(f"rooms_page_{room['id']}")
    assert "شغّال هسه" in hasan.screen
    await hasan.tap("أدخل السشن")
    assert "دخلت السشن" in hasan.screen
    await hasan.press("home")
    assert "سشن Ali: 📖 دراسة، باقي 20 دقيقة" in hasan.screen
    await hasan.tap("ارجع: سشن Ali")
    await hasan.press("timer_menu")
    assert "إنت هسه داخل سشن Ali" in hasan.screen
    await hasan.press("timer_go_25_5")
    assert not await db.value("SELECT COUNT(*) FROM study_timers WHERE user_id = 11 AND phase = 'study'")


async def test_badges_for_sessions(world, ali):
    await finished("سشن", {10: 100, 11: 100, 12: 100, 13: 100, 14: 100})
    await ali.press("view_achievements")
    assert "المكمّل" in ali.screen and "المضيف" in ali.screen and "جيش الـ S" not in ali.screen


async def test_the_daily_session_of_a_group(world, ali, hands):
    hands.at("2026-12-22 18:00")
    group = world.group(admins={10})
    await group.joined(ali)
    await ali.say(f"/start k_{group.id}")
    await ali.tap("السشن اليومي")
    await ali.say("8:30 م")
    assert "كل يوم الساعة <b>8:30 م</b>" in ali.screen
    await telegram_groups.daily(world.bot)
    await world.settle()
    assert not await db.value("SELECT COUNT(*) FROM rooms")
    for day in (22, 23, 24):  # ثلاث أيام ومحد يدخل
        hands.at(f"2026-12-{day} 20:30")
        await telegram_groups.daily(world.bot)
        await telegram_groups.daily(world.bot)
        await world.settle()
        assert "سشن كروب السادس" in group.screen
        hands(45)
        await world.tick()
        assert "انسد" in group.screen
    assert await db.value("SELECT COUNT(*) FROM rooms") == 3
    hands.at("2026-12-25 20:31")
    await telegram_groups.daily(world.bot)
    await world.settle()
    assert "فطفيته" in group.screen and not (await db.one("SELECT * FROM chats"))["daily_at"]


async def test_a_late_start_waits_for_tomorrow(world, ali, hands):
    hands.at("2026-12-22 22:00")
    group = world.group(admins={10})
    await group.joined(ali)
    await db.run("UPDATE chats SET daily_at = '20:30'")
    await telegram_groups.daily(world.bot)
    assert not await db.value("SELECT COUNT(*) FROM rooms")
    hands.at("2026-12-23 20:35")
    await telegram_groups.daily(world.bot)
    await world.settle()
    assert await db.value("SELECT COUNT(*) FROM rooms") == 1


async def test_friday_brings_the_week_to_everyone(world, ali, hands):
    hands.at("2026-12-25 19:10")
    group = world.group(admins={10})
    await group.joined(ali)
    quiet = world.group(-700, "كروب ساكت", {10})
    await quiet.joined(ali)
    before = len(quiet.messages)
    await finished("كروب السادس", {10: 700}, "group", chat_id=group.id)
    await db.run("INSERT INTO points_log (user_id, amount, reason, day) VALUES (10, 50, 'exam', ?)", clock.day())
    await reports.week(world.bot)
    text = seen(ali.found("حصاد الأسبوع").text)
    assert "أعلى تير: <b>سشن كروب السادس</b> · ⚡ تير C" in text and "أقوى كروب" in text
    await telegram_groups.harvest(world.bot)
    assert "حصاد الأسبوع" in group.screen and "11 ساعة و40 دقيقة" in group.screen and len(quiet.messages) == before
