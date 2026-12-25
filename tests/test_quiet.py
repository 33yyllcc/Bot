"""البوت ما يسوي هوسة بالكروبات: المسابقة تنظف وراها، الدردشة المسدودة للأدمنية، وبطاقة السشن تبقى آخر رسالة."""

import pytest
from aiogram import types as t
from aiogram.exceptions import TelegramBadRequest
from conftest import add_quiz, seen

from bot import chat_words, contests, quiet, room_board, rooms
from bot.database import db


@pytest.fixture
async def group(world, ali, hands):
    await add_quiz(20)
    group = world.group(admins={20})
    group.ali, group.boss = ali, await world.phone(20, "Boss").register("المشرف كريم علي")
    return group


def cards(group) -> list[t.Message]:
    return [one for one in group.messages if "سشن كروب السادس" in (one.text or "")]


async def step(world, hands, **time) -> None:
    hands(**time)
    await world.tick()


@pytest.mark.parametrize("word", ["مسابقة", "مسابقه", "مسابقہ", "مسابقە", "مسابقھ", "مسابقۃ", "المسابقة", "مسابقات",
                                  "مـسابقه", "مُسابقة", "مسابقه!!", "اريد مسابقه", "بوت مسابقة", "ابدي مسابقه",
                                  "افتح المسابقه", "مسابقه اسئلة", "\u2067مسابقة\u2069"])
def test_any_way_to_write_it(word):
    assert chat_words.read(word) == chat_words.Order("quiz")
    assert chat_words.read(f"{word} کیمیاء") == chat_words.Order("quiz", topic="الكيمياء")


@pytest.mark.parametrize("word", ["وقف المسابقه", "وقف المسابقہ", "انهي المسابقة"])
def test_stops_it_either_way(word):
    assert chat_words.read(word).what == "quiz_end"


async def test_only_the_result_stays(world, group, hands):
    await group.say(group.ali, "مسابقة")
    for _ in range(10):
        await step(world, hands, seconds=34)
        assert group.messages[-1].poll
        await world.vote(group.ali, group.messages[-1].poll, 0)
    assert len(group.messages) == 11  # البداية وعشر أسئلة
    await step(world, hands, seconds=40)
    assert len(group.messages) == 1 and "خلصت" in group.screen and "Ali" in group.screen


async def test_a_stopped_contest_cleans_up_too(world, group, hands):
    await group.say(group.ali, "مسابقة")
    await step(world, hands, seconds=10)
    await group.say(group.boss, "وقف المسابقه")
    assert len(group.messages) == 1 and "محد جاوب" in group.screen


async def test_no_polls_leaves_one_message(world, group, hands):
    def refuse(method):
        raise TelegramBadRequest(method=method, message="Bad Request: not enough rights to send polls to the chat")
    world.tg.hooks["SendPoll"] = refuse
    await group.say(group.ali, "مسابقة")
    await step(world, hands, seconds=10)
    assert len(group.messages) == 1 and "مانع الاستطلاعات" in group.screen


async def test_small_replies_and_old_tops_go_away(world, group, hands):
    await group.say(group.ali, "مسابقة كيمياء")  # ماكو: يسأل أي مادة
    await group.say(group.ali, "مسابقة")
    assert "شغّالة هسه" in await group.say(group.ali, "مسابقة")
    await group.say(group.boss, "وقف المسابقة")
    await step(world, hands, seconds=60)
    assert "شغّالة هسه" not in "".join(m.text for m in group.messages)
    await step(world, hands, minutes=5)
    assert len(group.messages) == 1  # النتيجة
    await group.say(group.ali, "توب السشنات")
    await group.say(group.ali, "توب السشنات")
    assert len(group.messages) == 2


async def test_a_closed_chat_listens_to_admins_only(world, group, hands):
    await group.say(group.ali, "توب السشنات")
    top = group.messages[-1]
    group.close()
    for text in ("مسابقة", "سشن دراسي", "توب السشنات", "/quiz", "/session", "/top"):
        await group.say(group.ali, text)
    assert group.messages == [top]
    for data in ("rq_new", "rq_go_all", "rc_new", "rc_top"):
        assert "الدردشة مسدودة" in await world.pressed(group.ali, data, message=top)
    assert group.messages == [top] and not await contests.running(-500) and not await rooms.of_chat(-500)
    # الأدمن يفتح، والكل يدخل ويجاوب
    await group.say(group.boss, "سشن دراسي")
    assert "دخلت السشن" in await group.press(group.ali, "أدخل السشن")
    await group.say(group.boss, "مسابقة")
    await step(world, hands, seconds=10)
    await world.vote(group.ali, group.messages[-1].poll, 0)
    await group.say(group.ali, "وقف المسابقة")
    assert await contests.running(-500)
    await group.say(group.boss, "وقف المسابقة")
    assert "Ali" in group.screen
    group.close(False)
    hands(minutes=5)
    await group.say(group.ali, "مسابقة")
    assert await contests.running(-500)


async def test_directing_a_session_to_a_closed_chat(world, group):
    for phone in (group.ali, group.boss):
        await phone.say("/session")
        await phone.tap("افتح سشن جديد")
        await phone.tap("25/5")
    group.close()
    mine, theirs = [await db.value("SELECT code FROM rooms WHERE host_id = ?", one) for one in (10, 20)]
    await group.say(group.ali, f"/start@bait_test_bot s_{mine}")
    assert not group.messages and "بس الأدمن يگدر يوجّه" in group.ali.screen
    await group.say(group.boss, f"/start@bait_test_bot s_{theirs}")
    assert len(group.messages) == 1 and "سشن Boss" in group.screen


async def test_the_card_comes_back_every_20_minutes(world, group, hands):
    await group.say(group.ali, "سشن دراسي 90 10 1")
    await group.say(group.boss, "ابدي السشن")
    first = cards(group)[0]
    await step(world, hands, minutes=20)
    assert cards(group)[0].message_id == first.message_id  # محد كتب: بعدها آخر رسالة
    await group.say(group.ali, "شلونكم")
    await step(world, hands, minutes=19)
    assert cards(group)[0].message_id == first.message_id  # بعد ما صارت 20
    await step(world, hands, minutes=1)
    (second,) = cards(group)
    assert second.message_id > first.message_id and second.message_id in world.tg.silent
    assert "الباقي: <b>50 دقيقة</b>" in seen(second.text)
    await step(world, hands, minutes=20)
    assert cards(group)[0].message_id == second.message_id
    await group.press(group.ali, "وضعي")  # الأزرار تشتغل على الجديدة
    # المسابقة شغّالة: ما ننزل بنصها. أول ما تخلص تنرفع
    await group.say(group.boss, "مسابقة")
    await step(world, hands, minutes=0.5)
    await db.run("UPDATE room_cards SET checked_at = 0")
    await world.tick()
    assert cards(group)[0].message_id == second.message_id
    await group.say(group.boss, "وقف المسابقة")
    await world.tick()
    assert cards(group)[0].message_id > second.message_id and len(cards(group)) == 1
    # بنفس اللحظة خلص السشن: بطاقة وحدة، النتيجة
    await group.say(group.ali, "يلا")
    await step(world, hands, minutes=40)
    assert len(cards(group)) == 1 and "خلص سشن" in group.screen


async def test_after_a_restart_and_in_topics(world, group, hands):
    await group.say(group.boss, "سشن دراسي 90 10 1", message_thread_id=7, is_topic_message=True)
    row = await db.one("SELECT * FROM room_cards")
    assert row["thread_id"] == 7
    quiet.forget()  # البوت انعاد تشغيله: ما يعرف شنو انكتب، فينزلها من جديد
    await group.say(group.ali, "سوالف بمحادثة ثانية")
    await rooms.begin(row["room_id"])
    await step(world, hands, minutes=20)
    sent = [call for call in world.tg.calls if type(call).__name__ == "SendMessage" and call.chat_id == group.id][-1]
    assert sent.message_thread_id == 7 and len(cards(group)) == 1
    assert room_board.CHECK_EVERY == 20 * 60
