"""التمويل: قناة تصير اشتراك إجباري لحد ما يشتركون بيها العدد من البوت، وبعدها توگف وحدها."""

from bot import membership
from bot.database import db
from tests.conftest import FOUNDER


async def fund(world, founder, goal: str = "2", channel: str = "@promo"):
    world.tg.members[channel] = world.tg.members["-100"] = set()  # القناة تنحفظ برقمها، وتليگرام الوهمي يعرفها بالاسمين
    await founder.press("owner_panel")
    await founder.tap("تمويل")
    await founder.tap("تمويل جديد")
    await founder.say(channel)
    await founder.say(goal)
    assert "تبدي التمويل" in founder.screen
    await founder.tap("ابدي التمويل")


async def test_funding_a_channel_until_the_number_is_reached(world, founder):
    await fund(world, founder)
    assert "0</b> من 2" in founder.screen and "📢 القناة" in str([b.text for b in founder.buttons()])
    old = await world.phone(30).register("سارة علي حسن")  # مو مشتركة: تنطلب منها القناة
    assert "اشترك" in old.screen and "القناة" in old.buttons()[0].text
    await world.moved("@promo", 99)  # واحد دخل القناة من برا البوت: ما ينحسب
    assert await db.value("SELECT joined FROM channels") == 0
    await world.moved("@promo", 30)
    assert await db.value("SELECT joined FROM channels") == 1 and "وصل اشتراكك" in old.everything()
    await world.moved("@promo", 30, joined=False)  # طلعت ورجعت: مرة وحدة تنحسب
    await old.press("todo_menu")
    assert "اشترك" in old.screen
    await world.moved("@promo", 30)
    assert await db.value("SELECT joined FROM channels") == 1
    await founder.press("promo_menu")
    assert "1</b> من 2 (50%)" in founder.screen

    second = await world.phone(31).register("حسن كريم علي")
    world.tg.members["@promo"].add(31)  # اشترك وما وصل خبر من تليگرام: زر «تم الاشتراك» يحسبه
    await second.tap("تم الاشتراك")
    assert "ستريك" in second.screen
    assert await db.value("SELECT COUNT(*) FROM channels") == 0  # وصل العدد: القناة انشالت
    done = await db.one("SELECT * FROM promos")
    assert (done["goal"], done["joined"], done["reason"], done["by_id"]) == (2, 2, "done", FOUNDER)
    assert "خلص تمويل" in founder.everything() and "2</b> من 2" in founder.everything()
    third = await world.phone(32).register("زينب محمد جاسم")  # بعد ما خلص: يدخلون بدونها
    assert "ستريك" in third.screen
    await founder.press("promo_menu")
    assert "ماكو تمويل شغّال" in founder.screen
    await founder.tap("السابقة")
    assert "✅" in founder.screen and "2 من 2" in founder.screen


async def test_funding_can_be_stopped_and_changed(world, founder):
    await fund(world, founder, goal="٥٠٠")
    row = await db.one("SELECT * FROM channels")
    assert (row["goal"], row["url"], row["channel_id"]) == (500, "https://t.me/promo", "-100")
    await founder.tap("القناة")
    assert "0</b> من 500" in founder.screen
    await founder.tap("غيّر العدد")
    assert "⚠️" in await founder.say("0")
    await founder.say("300")
    assert "تغير العدد" in founder.screen
    assert await db.value("SELECT goal FROM channels") == 300
    await founder.press("promo_menu")
    await founder.tap("القناة")
    await founder.tap("وگف التمويل")
    await founder.tap("إي، وگفه")
    assert await db.value("SELECT COUNT(*) FROM channels") == 0
    assert (await db.one("SELECT * FROM promos"))["reason"] == "stopped" and "توگف تمويل" in founder.everything()


async def test_a_funded_channel_is_kept_apart_from_the_permanent_ones(world, founder):
    world.tg.members["@news"] = set()
    await db.run("INSERT INTO channels (channel_id, url, title) VALUES ('@news', 'https://t.me/news', 'الأخبار')")
    membership.reset()
    await founder.press("promo_new")
    assert "اشتراك إجباري دائم" in await founder.say("@news")  # الدائمة ما تتمول
    await fund(world, founder, goal="100")
    await founder.press("promo_new")
    assert "تمويل شغّال" in await founder.say("@promo")
    await founder.press("set_channels")
    assert "الأخبار" in founder.screen and "وياها 1 قناة ممولة" in founder.screen
    assert [b.text for b in founder.buttons() if "📢" in b.text] == ["📢 الأخبار"]
    phone = await world.phone(40).register("علي حسن جواد")  # الطالب يشوف القناتين
    assert len([b for b in phone.buttons() if b.url]) == 2
    await founder.press("owner_panel")
    assert "💰 تمويل (1)" in str([b.text for b in founder.buttons()])


async def test_goal_buttons_and_the_offer_when_the_bot_becomes_admin(world, founder):
    from aiogram import types as t
    world.tg.members["-100777"] = set()
    await world.bot_status(t.Chat(id=-100777, type="channel", title="قناة الشرح"), by=FOUNDER, now="administrator")
    await founder.tap("موّلها")
    assert "رابط الدعوة" in founder.screen or "كم مشترك" in founder.screen
    if "رابط الدعوة" in founder.screen:
        await founder.say("https://t.me/+AbCdEf")
    await founder.tap("1,000")
    await founder.tap("ابدي التمويل")
    assert await db.value("SELECT goal FROM channels WHERE channel_id = '-100777'") == 1000
