"""اللمسات: الاشتراك اللي يدخّل وحده، الحركات، التفاعلات، وأزرار الأسئلة اللي تنشال."""

from aiogram import types as t
from conftest import FOUNDER, add_quiz

from bot import membership, points, scheduler
from bot.database import db
from bot.store import store
from bot.ui import EFFECTS

PARTY, FIRE, HEART = (EFFECTS[name][0] for name in ("party", "fire", "heart"))


def effect_of(phone, message=None) -> str | None:
    return phone.world.tg.effects.get((message or phone.messages[-1]).message_id)


def find(phone, words: str):
    """آخر رسالة بيها هالكلام (ممكن بعدها رسالة وسام)."""
    return next(m for m in reversed(phone.messages) if words in (m.text or m.caption or ""))


def reactions(world) -> list[str]:
    return [call.reaction[0].emoji for call in world.tg.calls if type(call).__name__ == "SetMessageReaction"]


async def channel(world, name: str = "@news", title: str = "أخبارنا") -> None:
    world.tg.members[name] = set()
    await db.run("INSERT INTO channels (channel_id, url, title) VALUES (?, ?, ?)", name, f"https://t.me/{name[1:]}", title)
    membership.reset()


# ---------------------------------------------------------------- الاشتراك الإجباري

async def test_joining_the_channel_opens_the_bot_by_itself(world):
    await channel(world)
    phone = await world.phone(20).register()
    assert "اشترك" in phone.screen and "وسام" not in phone.everything()  # الأوسمة تنتظر لحد ما يدخل
    wall = phone.messages[-1]
    await world.moved("@news", 99)  # واحد ما واگف على شاشة الاشتراك: ما يوصله شي
    assert not world.phone(99).messages
    await world.moved("@news", 20)
    home = find(phone, "وصل اشتراكك")
    assert "🎖" in home.text and effect_of(phone, home) == HEART and "وسام جديد" in phone.screen
    assert wall.message_id not in [m.message_id for m in phone.messages]
    assert await db.value("SELECT joined FROM channels") == 1
    await phone.tap("مهامي")
    assert find(phone, "ماكو مهام")


async def test_two_channels_disappear_one_by_one(world):
    await channel(world)
    await channel(world, "@books", "الملازم")
    phone = await world.phone(20).register()
    assert [b.text for b in phone.buttons()] == ["📢 أخبارنا", "📢 الملازم", "✅ تم الاشتراك"]
    await world.moved("@news", 20)
    assert [b.text for b in phone.buttons()] == ["📢 الملازم", "✅ تم الاشتراك"]
    await phone.tap("تم الاشتراك")
    assert "الملازم" in phone.alerts[-1] and "أخبارنا" not in phone.alerts[-1]
    world.tg.members["@books"].add(20)  # اشترك وما وصل خبر من تليگرام: الزر يكفي
    await phone.tap("تم الاشتراك")
    assert effect_of(phone, find(phone, "🎖")) == HEART


async def test_leaving_the_channel_brings_the_wall_back(world):
    await channel(world)
    world.tg.members["@news"].add(20)
    phone = await world.phone(20).register()
    assert find(phone, "🎖")
    await world.moved("@news", 20, joined=False)
    await phone.tap("مهامي")
    assert find(phone, "اشترك بقنواتنا")


async def test_owner_sees_the_health_of_every_channel(world, founder):
    await channel(world)
    await channel(world, "@lost", "الضايعة")
    world.tg.broken_channels.add("@lost")
    await db.run("UPDATE channels SET joined = 7 WHERE channel_id = '@news'")
    await founder.press("set_channels")
    assert "✅ <b>أخبارنا</b>" in founder.screen and "1,000 مشترك · اشتركوا من البوت: 7" in founder.screen
    assert "⚠️ <b>الضايعة</b>" in founder.screen and "مو أدمن" in founder.screen


async def test_making_the_bot_admin_offers_to_add_the_channel(world, founder, ali):
    place = t.Chat(id=-100777, type="channel", title="قناة <جديدة>")
    world.tg.members["-100777"] = set()
    await world.bot_status(place, by=10, now="administrator")  # طالب سواها: ما يوصله شي
    assert "أدمن" not in ali.everything()
    await world.bot_status(place, by=FOUNDER, now="administrator")
    assert "قناة &lt;جديدة&gt;" in founder.screen
    await founder.tap("ضيفها")
    row = await db.one("SELECT * FROM channels")
    assert (row["channel_id"], row["url"]) == ("-100777", "https://t.me/+PrivateLink")
    await ali.tap("مهامي")
    assert find(ali, "اشترك بقنواتنا")
    await world.bot_status(place, by=FOUNDER, now="left", was="administrator")
    assert "ما بقى أدمن" in founder.screen


async def test_blocking_the_bot_is_known_at_once(world, founder, ali):
    private = t.Chat(id=10, type="private")
    await world.bot_status(private, by=10, now="kicked", was="member")
    assert await db.value("SELECT is_blocked FROM users WHERE user_id = 10") == 1
    await founder.press("broad_msg")
    await founder.say("خبر")
    await world.settle()
    assert "طالب واحد" in founder.screen
    await world.bot_status(private, by=10, now="member", was="kicked")
    assert await db.value("SELECT is_blocked FROM users WHERE user_id = 10") == 0


async def test_a_network_hiccup_is_not_blamed_on_the_owner(world, founder, monkeypatch):
    from aiogram.exceptions import TelegramNetworkError
    from aiogram.methods import GetChatMember

    await channel(world)

    async def down(self, *args, **kwargs):
        raise TelegramNetworkError(method=GetChatMember(chat_id=1, user_id=1), message="timeout")

    monkeypatch.setattr(type(world.bot), "get_chat_member", down)
    phone = await world.phone(20).register()
    assert find(phone, "🎖") and "أفحص" not in founder.everything()


# ---------------------------------------------------------------- الحركات

async def test_confetti_at_the_right_moments(world):
    phone = await world.phone(20).register()
    assert effect_of(phone, phone.messages[-2]) == PARTY  # القائمة بعد التسجيل، وبعدها رسالة الوسام
    assert "وسام جديد" in phone.screen and effect_of(phone) == PARTY
    await phone.say("/menu")
    assert effect_of(phone) is None
    quiz = await add_quiz(2)
    await phone.press(f"exam_go_{quiz}")
    for number in range(2):
        await phone.tap(f"صح{[q for q in '01' if 'رقم ' + q in phone.screen][0]}")
        await phone.tap("نتيجتك" if number else "التالي")
    result = next(m for m in phone.messages if "كلها صح" in (m.text or ""))
    assert effect_of(phone, result) == PARTY


async def test_a_refused_effect_is_tried_once(world, monkeypatch):
    monkeypatch.setitem(EFFECTS, "party", ["5046509860389126442"])
    world.tg.bad_effects = {PARTY}
    phone = await world.phone(20).register()
    assert "وسام جديد" in phone.screen and not world.tg.effects
    refused = [call for call in world.tg.calls if getattr(call, "message_effect_id", None)]
    assert len(refused) == 1 and EFFECTS["party"] == []  # ما نرجع نجربها


async def test_the_heart_has_a_second_chance(world, monkeypatch):
    monkeypatch.setitem(EFFECTS, "heart", list(EFFECTS["heart"]))
    world.tg.bad_effects = {HEART}
    await channel(world)
    phone = await world.phone(20).register()
    await world.moved("@news", 20)
    assert effect_of(phone, find(phone, "وصل اشتراكك")) is None
    await world.moved("@news", 20, joined=False)
    await phone.tap("مهامي")
    await world.moved("@news", 20)
    assert effect_of(phone, find(phone, "وصل اشتراكك")) == EFFECTS["heart"][0] != HEART


async def test_new_title_is_announced_once(world, ali):
    await points.award(10, 150, "exam")
    await points.celebrate(world.bot, 10)
    assert "لقب جديد: مشروع بطل" in ali.screen and effect_of(ali) == PARTY
    count = len(ali.messages)
    await points.celebrate(world.bot, 10)
    assert len(ali.messages) == count
    await db.run("DELETE FROM counters WHERE key = 'title'")  # طالب من قبل التحديث: لقبه ينسجل بدون تبشير
    await points.celebrate(world.bot, 10)
    assert len(ali.messages) == count


async def test_exam_says_how_you_did_against_the_rest(world, ali):
    quiz = await add_quiz(2)
    for other in range(6):
        await db.run(
            """INSERT INTO exams.scores_history (user_id, exam_type, target_id, score, total_questions, counted, finished)
               VALUES (?, 'x', ?, ?, 2, 1, 1)""", 300 + other, quiz, other % 2)
    await ali.press(f"exam_go_{quiz}")
    for number in range(2):
        await ali.tap(f"صح{[q for q in '01' if 'رقم ' + q in ali.screen][0]}")
        await ali.tap("نتيجتك" if number else "التالي")
    assert "أحسن من 100% من اللي حلّوه" in ali.everything()


async def test_birthday(world, ali, at):
    at("2027-08-15 09:10")
    await db.run("UPDATE users SET shields = 0")
    for job in await scheduler.due_jobs():
        await job(world.bot)
    assert "كل عام وإنت بخير علي حسين" in ali.screen and "صار عمرك 19" in ali.screen and effect_of(ali) == PARTY
    assert await db.value("SELECT shields FROM users WHERE user_id = 10") == 1
    assert not await scheduler.due_jobs()  # مرة وحدة باليوم


async def test_greeting_follows_the_clock_and_the_quote_changes(world, ali, at):
    at("2027-01-05 08:30")
    await ali.say("/menu")
    assert "☀️ صباح الخير <b>علي حسين</b>" in find(ali, "🎖").text and "طالب سادس" in find(ali, "🎖").text
    at("2027-01-05 21:00")
    assert "🌙 مساء الخير" in await ali.say("/menu")
    for text in ("حكمة <أولى>", "حكمة ثانية"):
        await db.run("INSERT INTO admin_dynamic_content (content_type, content_data) VALUES ('motivation', ?)", text)
    first = await ali.say("/menu")
    at("2027-01-06 21:00")
    second = await ali.say("/menu")
    assert {"حكمة &lt;أولى&gt;" in first, "حكمة &lt;أولى&gt;" in second} == {True, False}
    store.set(main_text="نص المالك {name}")
    assert "نص المالك علي حسين" in await ali.say("/menu")


# ---------------------------------------------------------------- التفاعلات وترتيب المحادثة

async def test_the_bot_reacts_to_what_you_write(world, ali):
    await ali.press("add_todo_task")
    await ali.say("أراجع الفصل الأول")
    await ali.say("كلام بدون مناسبة")
    assert reactions(world)[-2:] == ["\u270D", "\U0001F914"]


async def test_an_answered_question_loses_its_buttons(world, ali):
    await ali.press("add_todo_task")
    prompt = find(ali, "شنو المهمة")
    assert any("إلغاء" in b.text for b in ali.buttons(prompt))
    await ali.say("مهمة جديدة")
    after = next(m for m in ali.messages if m.message_id == prompt.message_id)
    assert not ali.buttons(after) and after.text == prompt.text


async def test_a_wrong_answer_keeps_the_cancel_button(world, ali):
    await ali.press("timer_start_custom")
    prompt = ali.messages[-1]
    await ali.say("مو رقم")
    after = next(m for m in ali.messages if m.message_id == prompt.message_id)
    assert any("إلغاء" in b.text for b in ali.buttons(after))


async def test_exam_track_and_finished_tasks(world, ali):
    quiz = await add_quiz(2)
    await ali.press(f"exam_go_{quiz}")
    assert "⚪⚪" in ali.screen
    await ali.press(next(b.callback_data for b in ali.buttons() if b.text.startswith("غلط")))
    assert "🔴⚪" in ali.screen
    await ali.tap("التالي")
    await ali.press(next(b.callback_data for b in ali.buttons() if b.text.startswith("صح")))
    assert "🔴🟢" in ali.screen
    await ali.say("/menu")
    await ali.press("add_todo_task")
    await ali.say("أولى\nثانية")
    for number, done in ((0, False), (1, True)):
        await ali.press(next(b.callback_data for b in ali.buttons(find(ali, "مهامي")) if "⬜" in b.text))
        tasks = find(ali, "مهامي")
        assert ("كملتها كلها" in tasks.text) is done and (effect_of(ali, tasks) == PARTY) is done, number


async def test_a_message_telegram_refuses_stops_at_the_first_batch(world, founder, ali, monkeypatch):
    from aiogram.exceptions import TelegramBadRequest
    from aiogram.methods import CopyMessage

    from bot import broadcaster
    monkeypatch.setattr(broadcaster, "A_SECOND", 1)

    async def refuse(self, chat_id, *args, **kwargs):
        method = CopyMessage(chat_id=chat_id, from_chat_id=1, message_id=1)
        raise TelegramBadRequest(method=method, message="Bad Request: message can't be copied")

    monkeypatch.setattr(type(world.bot), "copy_message", refuse)
    await founder.press("broad_msg")
    await founder.say("خبر")
    await world.settle()
    await founder.tap("ذيعها")
    await world.settle()
    assert "تليگرام ما قبل هالرسالة" in founder.screen
    job = await db.one("SELECT * FROM broadcasts")
    assert (job["status"], job["sent"]) == ("cancelled", 0) and job["failed"]
