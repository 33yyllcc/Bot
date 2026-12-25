"""مسابقة الأسئلة بالكروب: تبدي بكلمة، تنزل الأسئلة وحدها، والنتيجة والنقاط بالأخير."""

import asyncio
import random
from datetime import UTC, datetime

import pytest
from aiogram import types as t
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from conftest import add_quiz

from bot import chat_words, contests, kept, library, mistakes, rooms
from bot.database import db


@pytest.fixture(autouse=True)
def steady():
    random.seed(5)


@pytest.fixture
async def group(world, ali):
    """كروب بيه علي وسارة مسجلين، وضيف ما يعرفه البوت. 20 سؤال فيزياء."""
    await add_quiz(20)
    group = world.group(title="كروب السادس", admins={20})
    group.ali, group.sara = ali, await world.phone(11, "Sara").register("سارة أحمد علي")
    group.guest, group.boss = world.phone(12, "Omar <x>"), world.phone(20, "Boss")
    return group


async def ask(world, hands, seconds: int = contests.OPEN + contests.GAP):
    """يمشي الوقت، وينزل السؤال الجاي. يرجع الاستطلاع."""
    hands(seconds=seconds)
    await world.tick()
    return world.tg.chats[-500][max(world.tg.chats[-500])].poll


async def score(user_id: int) -> int:
    return await db.value("SELECT total_points FROM users WHERE user_id = ?", user_id)


@pytest.mark.parametrize(("said", "what", "topic"), [
    ("مسابقة", "quiz", None), ("مسابقة كيمياء", "quiz", "الكيمياء"), ("يلا مسابقة بالفيزياء", "quiz", "الفيزياء"),
    ("وقف المسابقة", "quiz_end", None), ("انهي المسابقة", "quiz_end", None)])
def test_understands(said, what, topic):
    order = chat_words.read(said)
    assert (order.what, order.topic) == (what, topic)


@pytest.mark.parametrize(("said", "topic"), [
    ("مسابقة كل المواد", "*"), ("مسابقة من كل المواد", "*"), ("مسابقة منوعة", "*"), ("مسابقة قواعد", "القواعد"),
    ("مسابقة إنكليزي", "الإنكليزي"), ("مسابقة إسلامية", "الإسلامية"), ("مسابقة رياضيات", "الرياضيات")])
def test_every_subject_has_a_word(said, topic):
    assert chat_words.read(said) == chat_words.Order("quiz", topic=topic)


async def fill(place: str, total: int, word: str) -> None:
    quiz = await library.add_quiz(place, f"امتحان {word}")
    for n in range(total):
        await db.run("""INSERT INTO exams.questions (quiz_id, question_text, correct_answer, wrong1)
                        VALUES (?, ?, 'صح', 'غلط')""", quiz, f"{word} {n}؟")


async def test_all_the_subjects(world, group, hands):
    """«مسابقة» تسأل أي مادة، وكل مادة إلها زر، ومن كل المواد تجي بالتساوي."""
    await db.run("DELETE FROM exams.questions")
    await db.run("DELETE FROM exams.subjects")
    for name, total in (("الكيمياء", 30), ("الفيزياء", 9), ("اللغة الإنكليزية", 5), ("فارغة", 2)):
        await fill(await library.add_child("", name), total, name)
    arabic = await library.add_child("", "العربي")
    await fill(await library.add_child(arabic, "القواعد: النفي"), 4, "نفي")
    await fill(await library.add_child(arabic, "القواعد: النداء"), 4, "نداء")
    await fill(await library.add_child(arabic, "الأدب 1: الحديث"), 4, "أدب")
    kept.forget()
    await group.say(group.ali, "مسابقة")
    assert group.buttons() == ["🎲 من كل المواد", "📘 الكيمياء", "📘 الفيزياء", "📘 اللغة الإنكليزية", "📘 العربي"]
    assert "الفيزياء: 9 أسئلة" in group.screen and not await contests.running(-500)
    await group.press(group.ali, "اللغة الإنكليزية")
    assert "مسابقة اللغة الإنكليزية" in group.screen and "الأسئلة: <b>5</b>" in group.screen
    assert not any("اختاروا المادة" in (m.text or "") for m in group.messages)  # السؤال انشال
    assert "شغّالة هسه" in await group.say(group.sara, "مسابقة")
    await group.say(group.boss, "وقف المسابقة")
    # مادة ثانية: ما تعلگ على المادة اللي قبلها
    await group.press(group.boss, "مادة ثانية")
    assert "📘 الكيمياء" in group.buttons()
    await group.press(group.boss, "من كل المواد")
    assert "مسابقة كل المواد" in group.screen
    ids = (await contests.running(-500))["questions"].split(",")
    rows = [await db.one("SELECT * FROM questions WHERE id = ?", int(one)) for one in ids]
    names = [await contests.subject_of(row) for row in rows]
    assert len(ids) == 10 and set(names) == {"الكيمياء", "الفيزياء", "اللغة الإنكليزية", "العربي"}
    assert max(map(names.count, names)) == 3
    poll = await ask(world, hands)
    assert poll.question.startswith("[1/10] 📘 ")
    await group.say(group.boss, "وقف المسابقة")
    await group.press(group.boss, "نفس المادة")
    assert "مسابقة كل المواد" in group.screen
    await group.say(group.boss, "وقف المسابقة")
    # «قواعد» كل فصول القواعد وحدها
    await group.say(group.boss, "مسابقة قواعد")
    assert "مسابقة القواعد!" in group.screen and "الأسئلة: <b>8</b>" in group.screen
    await group.say(group.boss, "وقف المسابقة")
    await group.say(group.boss, "مسابقة أحياء")
    assert "ماكو أسئلة كافية بـ «الأحياء»" in group.screen and "📘 الكيمياء" in group.buttons()
    await group.say(group.boss, "/quiz شي <غريب>")
    assert "شي &lt;غريب&gt;" in group.screen and not await contests.running(-500)


@pytest.mark.parametrize("said", ["مسابقة حلوة چانت", "شوكت المسابقة", "هاي مسابقة لو شنو؟"])
def test_leaves_their_talk_alone(said):
    assert chat_words.read(said) is None


async def test_a_whole_contest(world, group, hands):
    points = await score(10), await score(11)
    await group.say(group.ali, "مسابقة فيزياء")
    assert "مسابقة فيزياء &lt;1&gt; &amp; _x_!" in group.screen
    assert "الأسئلة: <b>10</b>" in group.screen and "30 ثانية" in group.screen
    assert group.buttons() == ["✋ وقف المسابقة"]
    await world.tick()
    assert "أول سؤال بعد ثواني" in group.screen  # بعد ما وصل وقته
    for number in range(1, 11):
        poll = await ask(world, hands)
        assert poll.question.startswith(f"[{number}/10] سؤال رقم") and "3 < 5" in poll.question and not poll.is_anonymous
        assert poll.type == "quiz" and len(poll.options) == 4
        right = poll.correct_option_ids[0]
        assert poll.options[right].text.startswith("صح")
        hands(seconds=2)
        await world.vote(group.sara, poll, right)
        await world.vote(group.sara, poll, right)  # تليگرام عاد نفس الخبر: ينحسب مرة
        hands(seconds=3)
        await world.vote(group.ali, poll, right if number < 9 else (right + 1) % 4)
        await world.vote(group.guest, poll, (right + 1) % 4)
        hands(seconds=-5)
    hands(seconds=20)
    await world.tick()
    assert group.messages[-1].poll  # آخر سؤال بعده مفتوح
    hands(seconds=20)
    await world.tick()
    text = group.screen
    assert ("🥇 <b>Sara</b> · ✅ 10 · ❌ 0 · ⚡ 2.0 ثا\n🥈 <b>Ali</b> · ✅ 8 · ❌ 2 · ⚡ 5.0 ثا\n"
            "3. <b>Omar &lt;x&gt;</b> · ✅ 0 · ❌ 10") in text
    assert "اللاعبين: <b>3</b>" in text and "نسبة الصح: <b>60%</b>" in text
    assert "👑 الفائز: <b>Sara</b>" in text and group.buttons() == [
        "🔁 نفس المادة", "🧠 مادة ثانية", "🚀 سشن دراسي", "⚡ تدرب وحدك"]
    assert (await score(10), await score(11)) == (points[0] + 4, points[1] + 8)  # نقطة لكل جوابين، و3 للفائز
    assert "بطل المسابقة" in group.sara.everything() and "بطل المسابقة" not in group.ali.everything()
    assert await mistakes.due_count(10) == 2 and not await mistakes.due_count(12)
    top = await group.say(group.ali, "توب السشنات")
    assert "🥇 <b>Sara</b> · ✅ 10 من 10 · مسابقة وحدة\n🥈 <b>Ali</b> · ✅ 8 من 10" in top and "أبطال المسابقات" in top
    assert "لعبتوا: <b>مسابقة وحدة</b> · 3 طلاب" in top and "نسبة الصح: <b>60%</b>" in top
    await world.tick()
    assert await db.value("SELECT COUNT(*) FROM contests WHERE ended_at IS NULL") == 0


async def test_a_dead_group_is_left_alone(world, group, hands):
    await group.say(group.ali, "مسابقة")
    for _ in range(3):
        assert await ask(world, hands)
    hands(seconds=40)
    await world.tick()
    assert "محد جاوب" in group.screen and not group.messages[-1].poll
    count = len(group.messages)
    hands(minutes=10)
    await world.tick()
    assert len(group.messages) == count


async def test_who_opens_and_who_stops(world, group, hands):
    await group.say(group.ali, "مسابقة كيمياء")
    assert "ماكو أسئلة كافية" in group.screen
    await group.say(group.ali, "/quiz فيزياء")
    assert "مسابقة فيزياء" in group.screen
    assert "شغّالة هسه" in await group.say(group.sara, "مسابقة")
    message = next(m for m in group.messages if m.reply_markup)
    assert "🔒" in await world.pressed(group.sara, "rq_stop", message=message)
    assert "🔒" in await group.say(group.sara, "وقف المسابقة")
    poll = await ask(world, hands)
    await world.vote(group.sara, poll, poll.correct_option_ids[0])
    await world.pressed(group.ali, "rq_stop", message=message)  # هو اللي فتحها
    assert "🥇 <b>Sara</b> · ✅ 1 · ❌ 0" in group.screen
    await world.vote(group.sara, poll, 0)  # وصل متأخر
    assert await db.value("SELECT good + bad FROM contest_scores") == 1
    assert "دقيقتين" in await group.press(group.ali, "مادة ثانية")
    assert "يلا" in await group.press(group.boss, "نفس المادة")  # الأدمن ما ينتظر
    assert "محد جاوب" in await group.say(group.boss, "انهي المسابقة")
    hands(minutes=5)
    await db.run("UPDATE chats SET who = 'admins'")
    assert "الأدمنية بس" in await group.say(group.ali, "مسابقة")


async def test_study_time_is_for_study_and_the_break_for_a_short_contest(world, group, hands):
    await group.say(group.ali, "سشن دراسي 50 10 2")
    room = await rooms.of_chat(-500)
    await rooms.begin(room["id"])
    assert "بالاستراحة" in await group.say(group.ali, "مسابقة")
    hands(minutes=50)
    await world.tick()
    assert "☕ <b>استراحة</b>" in group.screen and "🧠 مسابقة سريعة" in group.buttons()
    hands(minutes=8)
    assert "ما بقى وقت" not in await group.press(group.ali, "مسابقة سريعة")
    assert "الأسئلة: <b>3</b>" in group.screen  # تخلص قبل ما تبدي الجولة
    await group.say(group.boss, "وقف المسابقة")
    hands(minutes=1)
    assert "ما بقى وقت" in await group.press(group.boss, "نفس المادة")


async def test_polls_are_not_allowed_here(world, group, hands):
    def refuse(method):
        raise TelegramBadRequest(method=method, message="Bad Request: not enough rights to send polls to the chat")
    world.tg.hooks["SendPoll"] = refuse
    await group.say(group.ali, "مسابقة")
    hands(seconds=10)
    await world.tick()
    assert "مانع الاستطلاعات" in group.screen and not await contests.running(-500)


async def test_a_question_telegram_refuses_is_skipped(world, group, hands):
    def refuse(method):
        if method.question.startswith("[1/10]"):
            raise TelegramBadRequest(method=method, message="Bad Request: POLL_QUESTION_INVALID")
    world.tg.hooks["SendPoll"] = refuse
    await group.say(group.ali, "مسابقة")
    assert (await ask(world, hands, 10)) is None
    assert (await ask(world, hands, 5)).question.startswith("[1/9]")


async def test_two_people_start_at_the_same_moment(world, group):
    async def write(phone):
        await world.feed(message=t.Message(message_id=next(world.tg.ids), date=datetime.now(UTC), chat=group.chat,
                                           from_user=phone.user, text="مسابقة"))
    await asyncio.gather(write(group.ali), write(group.sara))
    await world.settle()
    assert await db.value("SELECT COUNT(*) FROM contests") == 1
    assert sorted("الأسئلة: <b>10</b>" in m.text for m in group.messages) == [False, True]


async def test_a_network_cut_only_delays_it(world, group, hands):
    def cut(method):
        raise TelegramNetworkError(method=method, message="timeout")
    world.tg.hooks["SendPoll"] = cut
    await group.say(group.ali, "مسابقة")
    hands(seconds=10)
    await world.tick()
    assert (await contests.running(-500))["n"] == 0
    del world.tg.hooks["SendPoll"]
    assert (await ask(world, hands, 5)).question.startswith("[1/10]")
    # السؤال الثاني انحذف من البنك: ننتقل للي بعده
    ids = (await contests.running(-500))["questions"].split(",")
    await db.run("DELETE FROM exams.questions WHERE id = ?", int(ids[1]))
    hands(seconds=34)
    await world.tick()
    await world.tick()
    assert group.messages[-1].poll.question.startswith("[2/9]")
    # البوت انطفى ساعة: المسابقة تنسد وما ترجع بنص الليل
    hands(minutes=60)
    await world.tick()
    assert not group.messages[-1].poll and not await contests.running(-500)


async def test_only_questions_that_fit_a_poll(world, group, hands):
    await db.run("DELETE FROM exams.questions WHERE id > 5")
    await db.run("UPDATE exams.questions SET photo = 'F' WHERE id = 1")
    await db.run("UPDATE exams.questions SET question_text = ? WHERE id = 2", "س" * 290)
    await db.run("UPDATE exams.questions SET wrong2 = ? WHERE id = 3", "غ" * 101)
    assert "ماكو أسئلة كافية" in await group.say(group.ali, "مسابقة")
    await db.run("UPDATE exams.questions SET wrong2 = NULL, wrong3 = NULL WHERE id = 3")
    kept.forget()  # أسئلة المواد تنحفظ دقيقة
    assert "الأسئلة: <b>3</b>" in await group.say(group.ali, "مسابقة")


async def test_forget_me_and_tidy(world, group, hands):
    await group.say(group.ali, "مسابقة")
    poll = await ask(world, hands)
    await world.vote(group.ali, poll, 0)
    await world.vote(group.sara, poll, 0)
    await group.ali.press("forget_me_yes")
    assert await db.value("SELECT COUNT(*) FROM contest_scores") == 1
    await group.say(group.boss, "وقف المسابقة")
    hands(minutes=61 * 24 * 60)
    await contests.tidy()
    assert not await db.value("SELECT COUNT(*) FROM contests") and not await db.value("SELECT COUNT(*) FROM contest_scores")


async def test_practice_alone_from_the_group(world, group):
    await group.ali.say("/start m_quick")
    assert "امتحان سريع" in group.ali.screen
