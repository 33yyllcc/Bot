"""قناة البوت: الربط، التحديثات، حصاد الأسبوع والشهر، منشورات المالك، والعد التنازلي."""

import asyncio
import re

import pytest
from aiogram import types as t

from bot import channel, climb, clock, countdowns, points, reports, rooms, scheduler, updates
from bot.database import db
from bot.store import store
from tests.conftest import Group, seen

HOME = -1001


@pytest.fixture
async def place(world):
    """قناة البوت أدمن بيها."""
    world.tg.members[str(HOME)] = {1, 10}
    return Group(world, HOME, "قناة جنطة السادس الاعدادي", {999})


@pytest.fixture
async def linked(world, founder, place):
    await founder.press("hc_menu")
    await founder.tap("اربط القناة")
    await founder.say(str(HOME))
    assert "انربطت" in founder.screen
    return place


async def test_linking_makes_it_required(world, founder, place):
    await founder.press("settings_main")
    await founder.tap("إدارة القناة")
    assert "حصاد كل أسبوع" in founder.screen
    await founder.tap("اربط القناة")
    await founder.say("كلام")
    assert "معرف القناة" in founder.screen
    await founder.say(str(HOME))
    assert channel.home()["id"] == HOME
    assert await db.value("SELECT goal FROM channels WHERE channel_id = ?", str(HOME)) == 0
    guest = world.phone(77)
    await guest.say("/start")
    await guest.tap("نبدي")
    for text in ("علي حسين كريم", "15/08/2008"):
        await guest.say(text)
    await guest.tap("إي، بيّنه")
    assert "تم الاشتراك" in [b.text.removeprefix("✅ ") for b in guest.buttons()]
    await founder.press("hc_menu")
    assert "الاشتراك الإجباري: <b>شغّال" in founder.screen and "يگدر ينشر" in founder.screen
    await founder.tap("طفّي الإجباري")
    assert "الاشتراك الإجباري: <b>طافي" in founder.screen
    await founder.tap("افصل القناة")
    await founder.tap("إي، افصلها")
    assert channel.home() is None and "اربط قناة البوت" in founder.screen


async def test_new_admin_channel_is_offered(world, founder, place):
    await world.bot_status(place.chat.model_copy(update={"type": "channel"}), 1, now="administrator")
    await founder.tap("قناة البوت الرسمية")
    assert channel.home()["title"] == "القناة" and [r["chat_id"] for r in await channel.db.all(
        "SELECT chat_id FROM bot_channels")] == [HOME]


async def test_updates_reach_the_channel_once(world, linked, monkeypatch, tmp_path):
    news = tmp_path / "CHANGES.md"
    monkeypatch.setattr(updates, "NEWS", news)
    store.set(channel_version="1.1 (أمس)")
    news.write_text("# جديد\n\n## 1.2 (اليوم)\n• 🎨 شكل < جديد: كلشي مرتب\n• 🧹 تصليحات\n"
                    "للإدارة:\n• 👑 سر المالك: ما يطلع\n\n"
                    "## 1.1 (أمس)\n• قديم\n", encoding="utf-8")
    await channel.tell_updates(world.bot)
    await channel.tell_updates(world.bot)
    assert len(linked.messages) == 1
    assert "🎨 <b>شكل &lt; جديد</b>\n<blockquote>كلشي مرتب</blockquote>" in linked.screen
    assert "النسخة 1.2 · اليوم" in linked.screen and "سر المالك" not in linked.screen and "قديم" not in linked.screen
    assert "سر المالك" in updates.done_text("1.1 (أمس)")
    store.set(channel_updates=False, channel_version="1.1 (أمس)")
    await channel.tell_updates(world.bot)
    assert len(linked.messages) == 1


def test_every_version_makes_a_post():
    for title, body in updates.news():
        text = updates.poster(title, body)
        assert len(re.sub(r"<[^>]+>", "", text)) < 4096 and "للإدارة" not in text


async def test_the_week_and_the_month(world, founder, linked, at):
    at("2026-12-25 19:05")  # جمعة
    ali = await world.phone(10).register()
    sara = await world.phone(11, "Sara").register("Sara Ahmed Ali")
    hidden = await world.phone(12).register("سري جداً هنا", show=False)
    await points.award(10, 50, "exam")
    await points.award(11, 20, "study")
    await points.award(12, 90, "study")
    await db.run("INSERT INTO study_history (user_id, minutes_studied, session_date) VALUES (10, 75, '2026-12-24')")
    room = (await db.run("INSERT INTO rooms (code, title, kind, phase, minutes, people, ended_at) "
                         "VALUES ('AAAA', 'سشن الأبطال', 'bot', 'done', 5200, 40, ?)", clock.epoch())).id
    await db.run("INSERT INTO room_people (room_id, user_id, name, seconds) VALUES (?, 11, 'Sara', 6000)", room)
    linked.world.tg.chats[HOME] = {}
    await reports.week(world.bot)
    post = linked.screen
    assert "حصاد الأسبوع" in post and "🥇 علي حسين · <b>50</b>" in post and "🥈 Sara Ahmed" in post and "سري" not in post
    assert "💎 تير A · <b>سشن الأبطال</b>" in post and "كلنا سوا" in post
    mine = seen(sara.found("حصاد الأسبوع").text)
    assert "مركزك: <b>2</b> من 2" in mine and "إنت 🥈" in mine
    assert "اسمك مو بالقائمة" in seen(hidden.found("حصاد الأسبوع").text)
    assert await db.value("SELECT COUNT(*) FROM user_achievements WHERE achievement_id = 'a60'") == 2
    before = len(linked.messages)
    await reports.month(world.bot)
    assert len(linked.messages) == before
    at("2026-12-31 20:10")
    await reports.month(world.bot)
    assert "حصاد شهر كانون الأول" in linked.screen and "حصاد شهر" in ali.everything()
    at("2026-12-24 19:05")
    await reports.week(world.bot)
    assert len(linked.messages) == before + 1


async def test_the_owner_publishes_the_ranking_by_hand(world, founder, linked):
    await founder.press("hc_menu")
    await founder.tap("انشر توب الأسبوع")
    assert "محد جمع نقاط" in founder.alerts[-1]
    await points.award(1, 9, "exam")
    await founder.tap("انشر توب الأسبوع")
    assert "توب الأسبوع" in founder.screen and "لحد هسه" in founder.screen and not linked.messages
    await founder.tap("انشره بالقناة")
    assert "نزل بالقناة" in founder.screen and "المؤسس مال" in linked.screen


async def test_a_post_by_hand_now_and_later(world, founder, linked, hands):
    await founder.press("hc_menu")
    await founder.tap("انشر منشور جديد")
    await founder.say("هلا بالشباب")
    await world.settle()
    await asyncio.sleep(0.05)
    assert "جاهز للنشر" in founder.screen
    await founder.tap("ثبّته")
    assert "التثبيت: شغّال" in founder.screen
    await founder.tap("شوفه قبل")
    assert "هيج يطلع" in founder.screen and not linked.messages
    await founder.tap("انشره هسه")
    assert "نزل المنشور" in founder.screen and len(linked.messages) == 1
    assert "ادخل جنطة السادس الاعدادي" in linked.buttons()[0]
    assert "PinChatMessage" in [type(call).__name__ for call in world.tg.calls]
    await founder.tap("منشور ثاني")
    await founder.say("ينزل بعدين")
    await asyncio.sleep(0.05)
    await founder.tap("انشره بوقت")
    await founder.say("قبل شوية")
    assert "ما فهمت الوقت" in founder.screen
    await founder.say((clock.now().replace(microsecond=0)).strftime("%d/%m/2030"))
    assert "أبعد من شهرين" in founder.screen
    due = clock.epoch() + 7200
    await founder.say(channel.clock.datetime.fromtimestamp(due, clock.BAGHDAD).strftime("%H:%M"))
    assert "انحفظ" in founder.screen
    await channel.tick(world.bot)
    await world.settle()
    assert len(linked.messages) == 1
    hands(121)
    await channel.tick(world.bot)
    await world.settle()
    assert len(linked.messages) == 2
    await founder.press("hc_posts")
    assert "هلا بالشباب" in founder.screen
    await founder.tap("🗑 هلا بالشباب")
    await founder.tap("إي")
    assert len(linked.messages) == 1


async def test_quiz_and_morning_are_off_until_asked(world, founder, linked, quiz_bank):
    await channel.hello(world.bot)
    await channel.quiz(world.bot)
    assert not linked.messages
    await founder.press("hc_auto")
    await founder.tap("صباح الخير")
    await founder.tap("سؤال اليوم")
    await channel.hello(world.bot)
    assert "صباح الخير يا أبطال" in linked.screen
    await channel.quiz(world.bot)
    assert linked.messages[-1].poll.is_anonymous and "سؤال اليوم" in linked.messages[-1].poll.question


@pytest.fixture
async def quiz_bank(world):
    subject = (await db.run("INSERT INTO subjects (name) VALUES ('الفيزياء')")).id
    exam = (await db.run("INSERT INTO quizzes (name, subject_id) VALUES ('امتحان', ?)", subject)).id
    for n in range(4):
        await db.run("""INSERT INTO questions (quiz_id, question_text, correct_answer, wrong1, wrong2, wrong3)
                        VALUES (?, ?, 'صح', 'غ1', 'غ2', 'غ3')""", exam, f"سؤال {n}")


async def test_a_refusing_channel_tells_the_founder(world, founder, linked):
    del world.tg.groups[HOME]
    await points.award(1, 9, "exam")
    await reports.finish(world.bot, "week")
    assert "ما گدرت أنشر" in founder.everything()


# ---------------------------------------------------------------- العد التنازلي

def test_days_hours_and_minutes():
    target = 100 * countdowns.DAY
    for left, wait in ((40 * countdowns.DAY + 5, 5), (3600, 60), (59, 59), (61, 1)):
        assert countdowns.next_change(target, target - left) == target - left + wait, left
    assert countdowns.left_text(45 * countdowns.DAY + 7 * 3600 + 12 * 60 + 9) == "45 يوم و7 ساعات و12 دقيقة"
    assert countdowns.left_text(3660) == "ساعة وحدة ودقيقة وحدة" and countdowns.left_text(30) == "أقل من دقيقة"
    assert [countdowns.step(n) for n in (0, 1, 120, 121, 300)] == [60, 60, 60, 120, 180]


def shown(place) -> str:
    """الكلام تحت آخر صورة."""
    return seen(place.messages[-1].caption or "")


def used(world, name: str) -> list:
    return [call for call in world.tg.calls if type(call).__name__ == name]


async def test_a_countdown_lives_until_its_day(world, founder, linked, hands):
    group = world.group()
    await group.joined(founder)
    day = channel.clock.datetime.fromtimestamp(clock.epoch() + 5 * countdowns.DAY, clock.BAGHDAD)
    await founder.press("settings_main")
    await founder.tap("العد التنازلي")
    await founder.tap("عد جديد")
    await founder.say("الدورة <الجديدة>")
    await founder.say("01/01/2020")
    assert "موعد جاي" in founder.screen
    await founder.say(day.strftime("%d/%m/%Y %H:%M"))
    assert "⛰ <b>الدورة &lt;الجديدة&gt;" in founder.screen and "<b>5</b> أيام   <b>0</b> ساعة" in founder.screen
    assert founder.messages[-1].photo and len(used(world, "SendPhoto")) == 2  # انرفعت مرة، وانعرضت برقمها
    await founder.tap("وجّهه لكروب أو قناة")
    await founder.tap("كروب السادس")
    await founder.tap("📢 القناة")
    assert [b.text for b in founder.buttons()][:2] == ["✅ القناة", "✅ كروب السادس"]
    assert "الدورة" in shown(group) and "الدورة" in shown(linked)
    for place in (group, linked):
        (only,), = place.messages[-1].reply_markup.inline_keyboard
        assert only.text == "🎒 جنطة السادس الاعدادي" and only.url == "https://t.me/bait_test_bot"
    drawn = [call for call in used(world, "SendPhoto") if not isinstance(call.photo, str)]
    assert len(drawn) == 1  # رسمة وحدة لكل الأماكن
    await countdowns.tick(world.bot)
    await world.settle()
    assert not used(world, "EditMessageCaption") and not used(world, "EditMessageMedia")  # ما تغير شي: ولا طلب
    hands(1)
    await countdowns.tick(world.bot)
    await world.settle()
    assert "<b>4</b> أيام   <b>23</b> ساعة   <b>59</b> دقيقة" in shown(group) and shown(group) == shown(linked)
    media = [call.media.media for call in used(world, "EditMessageMedia")]
    assert len(media) == 2 and sum(not isinstance(one, str) for one in media) == 1  # صورة اليوم الجديد انرفعت مرة
    hands(1)
    await countdowns.tick(world.bot)
    await world.settle()
    assert len(used(world, "EditMessageMedia")) == 2 and len(used(world, "EditMessageCaption")) == 2  # الدقيقة: كلام بس
    row = (await countdowns.running())[0]
    await founder.press(f"cd_put_{row['id']}_{HOME}_0")
    assert not linked.messages and "شلته" in founder.alerts[-1]
    hands(5 * 24 * 60)
    before = [one.message_id for one in group.messages]
    await countdowns.tick(world.bot)
    await world.settle()
    assert "وصل الموعد" in shown(group) and [one.message_id for one in group.messages] == before  # نفس الرسالة
    assert await countdowns.running() == []


async def test_changes_and_delete_reach_every_place(world, founder, linked):
    row_id = await countdowns.create("الوزاري", clock.epoch() + 100 * countdowns.DAY, 1)
    assert await countdowns.send(world.bot, await countdowns.get(row_id), HOME, "القناة") is None
    await founder.press(f"cd_note_{row_id}")
    await founder.say("شدوا حيلكم")
    await countdowns.tick(world.bot)
    await world.settle()
    assert "شدوا حيلكم" in shown(linked)
    await founder.press(f"cd_open_{row_id}")
    await founder.tap("احذف العد")
    await founder.tap("إي، احذفه")
    assert not linked.messages and not await countdowns.places(row_id)


async def test_a_deleted_message_drops_its_place(world, founder, linked):
    row_id = await countdowns.create("الوزاري", clock.epoch() + 100 * countdowns.DAY, 1)
    await countdowns.send(world.bot, await countdowns.get(row_id), HOME, "القناة")
    world.tg.chats[HOME].clear()
    await countdowns.edit(row_id, title="ثاني")
    await countdowns.tick(world.bot)
    await world.settle()
    assert not await countdowns.places(row_id)


async def test_an_old_text_countdown_becomes_a_picture(world, founder, linked):
    row_id = await countdowns.create("الوزاري", clock.epoch() + 100 * countdowns.DAY, 1)
    old = await world.bot.send_message(HOME, "⏳ عد قديم")
    await db.run("INSERT INTO countdown_places (countdown_id, chat_id, message_id, title) VALUES (?, ?, ?, 'القناة')",
                 row_id, HOME, old.message_id)
    await db.run("UPDATE countdowns SET next_at = 0")
    await countdowns.tick(world.bot)
    await world.settle()
    assert len(linked.messages) == 1 and linked.messages[0].photo and "الوزاري" in shown(linked)


def test_the_student_climbs_and_the_picture_changes_with_the_number():
    row = {"title": "الوزاري", "target": 1_800_000_000, "began": 1_800_000_000 - 100 * countdowns.DAY}
    at = [countdowns.scene(row, row["target"] - left) for left in (
        99 * countdowns.DAY, 50 * countdowns.DAY + 7200, 50 * countdowns.DAY + 60, 7200, 90, 0)]
    assert [one[1] for one in at] == ["99", "50", "50", "2", "آخر ساعة", "وصل اليوم!"]
    assert at[1][0] == at[2][0] and len({one[0] for one in at}) == 5
    assert [one[3] for one in at] == sorted(one[3] for one in at) and at[-1][3] == 1 and at[-2][3] < 1


@pytest.mark.parametrize("title", ["الوزاري", "English 2027", "🎓", "اسم طويل " * 9])
def test_any_title_can_be_drawn(title):
    assert climb.draw(title, "45", "يوم", 0.4)[:2] == b"\xff\xd8"


async def test_exam_day_button(world, founder):
    store.set(exam_date=clock.day(90))
    await founder.press("cd_menu")
    await founder.tap("يوم الوزاري")
    assert "الامتحانات الوزارية" in founder.screen and "8:00 ص" in founder.screen and founder.messages[-1].photo


async def test_students_do_not_reach_these_pages(world, ali):
    for data in ("hc_menu", "cd_menu", "hc_go", "cd_new"):
        before = ali.screen
        await ali.press(data)
        assert ali.screen == before or "قناة" not in ali.screen


def test_jobs_have_one_name_each():
    names = [name for _, name, _ in scheduler.JOBS]
    assert len(names) == len(set(names)) and rooms.TIERS[0].letter == "SS"


async def test_share_to_any_chat_is_for_owners_and_stays_alive(world, founder, ali, hands):
    row_id = await countdowns.create("الوزاري", clock.epoch() + 5 * countdowns.DAY, 1)
    for phone in (ali, founder):
        await world.feed(inline_query=t.InlineQuery(id="1", from_user=phone.user, query=f"cd_{row_id}", offset=""))
    ids = [[result.id for result in answer.results] for answer in world.tg.inline_answers[-2:]]
    assert world.tg.inline_answers[-1].results[0].photo_file_id
    assert f"cd:{row_id}" not in ids[0] and ids[1][0] == f"cd:{row_id}"
    world.tg.inline["I1"] = ("", None)
    await world.feed(chosen_inline_result=t.ChosenInlineResult(
        result_id=f"cd:{row_id}", from_user=founder.user, query="", inline_message_id="I1"))
    hands(61)
    await countdowns.tick(world.bot)
    await world.settle()
    assert "<b>4</b> أيام   <b>22</b> ساعة   <b>59</b> دقيقة" in world.tg.inline["I1"][0]
