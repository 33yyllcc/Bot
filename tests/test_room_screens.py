"""السشن الجماعي مثل ما يشوفه الطلاب: فتح، مشاركة، دخول من كروب، تحكم الأدمنية، والرسايل للكل."""

import pytest
from aiogram import types as t
from aiogram.exceptions import TelegramBadRequest
from conftest import seen

from bot import people, room_board, rooms
from bot.database import db


async def student(world, user_id: int, first: str, name: str = "حسن كريم علي"):
    return await world.phone(user_id, first).register(name)


async def code_of(kind: str = "bot") -> str:
    return await db.value("SELECT code FROM rooms WHERE kind = ? ORDER BY id DESC LIMIT 1", kind)


async def test_open_share_and_run_a_session(world, ali, hands):
    await ali.say("/session")
    await ali.tap("افتح سشن جديد")
    await ali.tap("25/5 × 4")
    assert "جاهز: سشن Ali" in ali.screen and "4 جولات × 25 دقيقة" in ali.screen and "4 نقاط" in ali.screen
    share = ali.buttons()[0]
    code = await code_of()
    assert share.switch_inline_query_chosen_chat.query == code and share.switch_inline_query_chosen_chat.allow_group_chats
    assert f"start=s_{code}" in ali.buttons()[1].url.replace("%3D", "=").replace("%3F", "?")
    assert ali.buttons()[2].url.endswith(f"?startgroup=s_{code}")
    # صديق يدخل من الرابط: يدخل السشن مباشرة، والمضيف يوصله خبر
    hasan = await student(world, 11, "Hasan")
    await hasan.say(f"/start s_{code}")
    assert "دخلت السشن" in hasan.screen and "ينتظر البداية" in hasan.screen
    assert "Hasan</b> دخل «سشن Ali»" in ali.screen
    await ali.tap("ابدي السشن")
    await world.settle()
    assert "بدا السشن" in hasan.screen and "الجولة: <b>1 من 4</b>" in hasan.screen
    assert "بدا السشن" not in hasan.messages[-2].text  # القديمة انمسحت، وبقت شاشة وحدة
    hands(25)
    await world.tick()
    assert "استراحة" in hasan.screen and "استراحة" in ali.screen
    await hasan.tap("موجود")
    assert hasan.alerts[-1].startswith("✋ وصلت")
    for _ in range(3):
        hands(5)
        await world.tick()
        await ali.tap("شگد باقي")
        hands(25)
        await world.tick()
    result = ali.found("عاشت إيدك")
    assert "درست <b>100 دقيقة</b>" in result.text and "جائزة الإكمال" in result.text
    assert "الأكثر تفاعل" in result.text and "تير D" in result.text
    assert world.tg.effects[result.message_id]  # قصاصات
    points = (await people.get(10))["total_points"]
    assert points == 3 + 4 + 1  # 100 دقيقة = 3، والإكمال 4، وتير D يزيد 1


async def signs_up(phone, name: str) -> None:
    await phone.tap("نبدي")
    await phone.say(name)
    await phone.say("15/08/2008")
    await phone.tap("إي، بيّنه")


async def test_nobody_enters_before_registering_and_subscribing(world, ali):
    await ali.say("/session")
    await ali.tap("افتح سشن جديد")
    await ali.tap("50/10")
    code = await code_of()
    await db.run("INSERT INTO channels (channel_id, url, title) VALUES ('-100', 'https://t.me/x', 'قناتنا')")
    stranger = world.phone(77, "مريم")
    world.tg.inline["CARD"] = ("x", None)

    async def inside() -> bool:
        return bool(await db.value("SELECT 1 FROM room_people WHERE user_id = 77 AND state = 'in'"))

    link = f"https://t.me/bait_test_bot?start=s_{code}"
    assert await world.pressed(stranger, f"rc_in_{code}", inline_message_id="CARD") == link
    await stranger.say(f"/start s_{code}")
    assert "السشن ينتظرك" in stranger.screen and not await inside()
    for data in (f"rp_in_{code}", f"rp_see_{code}", f"rp_goal_{code}", "verify_final"):
        await stranger.press(data)
        assert "السشن ينتظرك" in stranger.screen and not await inside()
    # يعرفه البوت بس بعده ما سجل: زر الكروب يرجعه للبوت
    assert await world.pressed(stranger, f"rc_in_{code}", inline_message_id="CARD") == link and not await inside()
    await signs_up(stranger, "مريم علي حسين")
    assert "تم الاشتراك" in str([b.text for b in stranger.buttons()]) and not await inside()
    assert await world.pressed(stranger, f"rc_in_{code}", inline_message_id="CARD") == link and not await inside()
    await stranger.tap("تم الاشتراك")
    assert not await inside()
    world.tg.members["-100"] = {77}
    await stranger.tap("تم الاشتراك")
    assert "دخلت السشن" in stranger.found("دخلت السشن").text and await inside()
    assert "سجل من رابطك" in ali.everything()  # اللي جاب ناس من سشنه تنحسبله دعوة


async def test_joins_alone_after_subscribing(world, ali):
    await ali.say("/session")
    await ali.tap("افتح سشن جديد")
    await ali.tap("25/5")
    await db.run("INSERT INTO channels (channel_id, url, title) VALUES ('-100', 'https://t.me/x', 'قناتنا')")
    stranger = world.phone(77, "مريم")
    await stranger.say(f"/start s_{await code_of()}")
    await signs_up(stranger, "مريم علي حسين")
    await world.moved("-100", 77)
    assert "دخلت السشن" in stranger.everything()


async def test_leaving_the_channel_leaves_the_session(world, ali, hands):
    await db.run("INSERT INTO channels (channel_id, url, title) VALUES ('-100', 'https://t.me/x', 'قناتنا')")
    world.tg.members["-100"] = {10, 11}
    hasan = await student(world, 11, "Hasan")
    await ali.say("/session")
    await ali.tap("افتح سشن جديد")
    await ali.tap("50/10")
    code = await code_of()
    await hasan.press(f"rp_in_{code}")
    await ali.press(f"rm_do_{code}_go")
    await world.settle()
    hands(20)
    await world.moved("-100", 11, joined=False)
    row = await db.one("SELECT state, seconds FROM room_people WHERE user_id = 11")
    assert row["state"] == "out" and row["seconds"] == 20 * 60  # دقايقه محفوظة
    assert "للمشتركين بالقنوات بس" in hasan.everything() and "تم الاشتراك" in str([b.text for b in hasan.buttons()])
    assert await db.value("SELECT state FROM room_people WHERE user_id = 10") == "in"
    await hasan.press(f"rp_in_{code}")
    assert await db.value("SELECT state FROM room_people WHERE user_id = 11") == "out"
    await world.moved("-100", 11)  # اشترك من جديد: يرجع وحده
    assert await db.value("SELECT state FROM room_people WHERE user_id = 11") == "in"


async def test_names_line_up_from_the_right(world, ali):
    """اسم عربي وإنكليزي ومزخرف: كل سطر يبدي من اليمين، والاسم معزول ما يخربط الدقايق."""
    await ali.say("/session")
    await ali.tap("افتح سشن جديد")
    await ali.tap("50/10")
    code = await code_of()
    for user_id, name in ((11, "Hasan <b>"), (12, "\u202e𝓢𝓪𝓻𝓪\u0336"), (13, "\u2800\u3164"), (14, "زينب")):
        await (await student(world, user_id, name)).press(f"rp_in_{code}")
    await ali.press(f"rp_see_{code}")
    text = ali.messages[-1].text
    assert all(line.removeprefix("<blockquote>").startswith("\u200f") for line in text.split("\n") if line)
    top, _, people_part = text.partition("<blockquote>")
    assert "الدراسة: <b>50 دقيقة</b>" in top and "الاستراحة: <b>10 دقايق</b>" in top and "المشاركين هسه: 5" in top
    assert people_part.endswith("</blockquote>") and "\u202e" not in text
    for name in ("Hasan &lt;b&gt;", "Sara", "طالب", "زينب"):
        assert f"<b>\u2068{name}\u2069</b>" in people_part
    await ali.press(f"rp_who_{code}")
    assert "<blockquote>\u200f1. " in ali.messages[-1].text


async def test_group_session_from_the_words(world, ali, hands):
    group = world.group(admins={1000})
    boss = await student(world, 1000, "المشرف")
    await group.joined(ali)
    assert "سشن دراسي" in group.screen and "افتحوا أول سشن" in group.buttons()[0]
    await group.say(ali, "شلونكم شباب")
    assert len(group.messages) == 1
    await group.say(ali, "سشن دراسي كيمياء 50 10 2")
    assert "سشن كروب السادس" in group.screen and "الكيمياء" in group.screen and "يبدي بعد دقيقتين" in group.screen
    assert "المشاركين هسه: 1</b>" in group.screen and "Ali" in group.screen  # اللي كتبها دخل وحده
    assert "دخلت السشن" in ali.screen
    hasan = await student(world, 11, "Hasan")
    assert "دخلت السشن" in await group.press(hasan, "أدخل السشن")
    assert "بخاص البوت" in hasan.alerts[-1] and "سشن كروب السادس" in hasan.screen
    assert "إنت داخل" in await group.press(hasan, "أدخل السشن")
    # التحكم لأدمنية الكروب بس، حتى لو هو اللي فتحه
    assert "لأدمنية الكروب" in await group.press(ali, "نبدي هسه")
    assert "بدا السشن" in await group.press(boss, "نبدي هسه")
    assert "دراسة" in group.screen and len([m for m in group.messages if "كروب السادس" in m.text]) == 1
    assert "بدا السشن" in hasan.screen
    assert "بس أدمنية الكروب" in await group.say(ali, "وقف السشن")
    assert "واگف شوية" in await group.say(boss, "وقف السشن")
    assert "واگف أصلاً" in await group.say(boss, "وگف السشن")
    await group.say(boss, "كمل السشن")
    assert "الجولة: <b>1 من 2</b>" in group.screen
    assert "زاد 10 دقايق" in await group.say(boss, "زيد السشن 10")
    assert (await group.press(boss, "التحكم")).startswith("https://t.me/bait_test_bot?start=c_")
    await boss.say(f"/start c_{await code_of('group')}")
    assert "التحكم: سشن كروب السادس" in boss.screen
    await ali.say(f"/start c_{await code_of('group')}")
    assert "لأدمنية الكروب بس" in ali.screen
    hands(60)
    await world.tick()
    assert "استراحة" in group.screen and "موجود" in group.buttons()[2]
    assert "وصلت" in await group.press(hasan, "موجود")
    hands(10)
    await world.tick()
    hands(50)
    await world.tick()
    assert "خلص سشن كروب السادس" in group.screen and "تير D" in group.screen and "سشن ثاني" in group.buttons()[0]
    await group.press(hasan, "سشن ثاني")
    assert "الكيمياء" in group.screen and "يبدي بعد" in group.screen
    await group.say(boss, "الغي السشن")
    assert "انسد" in group.screen
    top = await group.say(ali, "توب السشنات")
    assert "3 ساعات و40 دقيقة" in top and "Hasan" in top and "المركز" not in top


async def test_anonymous_admin_and_channel_posts(world, ali, hands):
    group = world.group(admins=set())
    await group.say(ali, "سشن دراسي")
    ghost = t.User(id=1087968824, is_bot=True, first_name="Group", username="GroupAnonymousBot")
    await group.say(ali, "ابدي السشن", from_user=ghost, sender_chat=group.chat)
    assert "دراسة" in group.screen
    await group.say(ali, "انهي السشن", from_user=ghost, sender_chat=t.Chat(id=-900, type="channel", title="قناة"))
    assert "أدمنية الكروب" in group.screen and (await rooms.of_chat(group.id))["phase"] == "study"


async def test_group_settings_and_daily(world, ali, hands):
    group = world.group(admins={10})
    await group.joined(ali)
    await ali.say(f"/start k_{group.id}")
    assert "إعدادات كروب السادس" in ali.screen
    await ali.tap("الانتظار")
    await ali.tap("مباشرة")
    await ali.tap("الخطة")
    await ali.say("40 10 3")
    assert "3 جولات × 40 دقيقة" in ali.screen
    await ali.tap("الفتح للأدمنية")
    hasan = await student(world, 11, "Hasan")
    assert "الأدمنية بس" in await group.say(hasan, "سشن دراسي")
    await hasan.say(f"/start k_{group.id}")
    assert "لأدمنية الكروب بس" in hasan.screen
    await group.say(ali, "سشن دراسي")
    assert "الجولة: <b>1 من 3</b>" in group.screen and "الباقي: <b>40 دقيقة</b>" in group.screen


async def test_inline_card_stays_alive(world, ali, hands):
    await ali.say("/session")
    await ali.tap("افتح سشن جديد")
    await ali.tap("25/5")
    code = await code_of()
    await world.feed(inline_query=t.InlineQuery(id="q", from_user=ali.user, query="", offset=""))
    results = world.tg.inline_answers[-1].results
    assert [result.id for result in results] == [f"room:{code}", "invite"]
    world.tg.inline["CARD"] = (results[0].input_message_content.message_text, results[0].reply_markup)
    await world.feed(chosen_inline_result=t.ChosenInlineResult(
        result_id=f"room:{code}", from_user=ali.user, query="", inline_message_id="CARD"))
    hasan = await student(world, 11, "Hasan")
    assert "دخلت السشن" in await world.pressed(hasan, f"rc_in_{code}", inline_message_id="CARD")
    await world.tick()
    assert "Hasan" in world.tg.inline["CARD"][0]
    await ali.tap("ابدي السشن")
    await world.settle()
    assert "دراسة" in world.tg.inline["CARD"][0]
    assert "وصل تشجيعك" in await world.pressed(hasan, f"rc_fire_{code}", inline_message_id="CARD")
    assert "دقايقك: 0" in await world.pressed(hasan, f"rc_me_{code}", inline_message_id="CARD")
    await ali.press(f"rm_stop_{code}_kill")
    await world.settle()
    assert "انلغى" in world.tg.inline["CARD"][0]
    assert "خلص" in await world.pressed(hasan, f"rc_in_{code}", inline_message_id="CARD")


async def test_bot_added_to_a_group_from_the_share_button(world, ali):
    await ali.say("/session")
    await ali.tap("افتح سشن جديد")
    await ali.tap("25/5")
    group = world.group(admins={10})
    await group.say(ali, f"/start@bait_test_bot s_{await code_of()}")
    assert "سشن Ali" in group.screen and "أدخل السشن" in group.buttons()[0] and len(group.buttons()) == 1
    await group.joined(ali)
    assert len(group.messages) == 1  # البطاقة تكفي عن الترحيب


async def test_the_host_controls_everything(world, ali, hands):
    await ali.say("/session")
    await ali.tap("افتح سشن جديد")
    await ali.tap("على كيفي")
    await ali.say("كلام")
    assert "3 أرقام" in ali.screen
    await ali.say("40 10 3")
    code = await code_of()
    hasan, sara = await student(world, 11, "Hasan"), await student(world, 12, "Sara")
    for phone in (hasan, sara):
        await phone.say(f"/start s_{code}")
    await ali.press(f"rm_ctl_{code}")
    await ali.tap("عدّل السشن")
    await ali.tap("الاسم")
    await ali.say("أبطال الفيزياء")
    await ali.tap("الموضوع")
    await ali.say("الفصل الثاني")
    await ali.tap("الدراسة")
    await ali.say("900")
    assert "من 5 إلى 180" in ali.screen
    await ali.say("30")
    assert "أبطال الفيزياء" in ali.screen and "الفصل الثاني" in ali.screen and "3 جولات × 30" in ali.screen
    await ali.tap("التحكم")
    await ali.tap("المشرفين")
    await ali.tap("Hasan")
    await ali.tap("خليه مشرف")
    assert "صرت مشرف بـ «أبطال الفيزياء»" in hasan.screen
    await hasan.tap("التحكم بالسشن")
    await hasan.tap("ابدي هسه")
    await world.settle()
    assert "بدا السشن" in sara.screen
    await sara.press(f"rm_do_{code}_p5")
    assert "لصاحب السشن" in sara.alerts[-1]
    await hasan.press(f"rm_ctl_{code}")
    await hasan.tap("➕ 5 دقايق")
    assert "35 دقيقة" in await rooms_left(code)
    await hasan.tap("انطيهم استراحة")
    await hasan.tap("10 دقايق")
    await world.settle()
    assert "استراحة" in sara.screen and "نكملها بعد الاستراحة" in sara.screen
    await hasan.press(f"rm_ctl_{code}")
    await hasan.tap("خلصت الاستراحة")
    await world.settle()
    assert "بدت الجولة" in sara.screen
    await hasan.press(f"rm_who_{code}_0")
    await hasan.tap("Sara")
    await hasan.tap("طلعه")
    assert "طلعك من السشن" in sara.screen
    await sara.say(f"/start s_{code}")
    assert "ما تگدر ترجعله" in sara.screen
    await hasan.press(f"rm_man_{code}_10")
    assert not any("طلعه" in b.text for b in hasan.buttons())  # صاحب السشن ما ينطرد
    await ali.press(f"rm_ctl_{code}")
    await ali.tap("اقفل الدخول")
    zed = await student(world, 13, "Zed")
    await zed.say(f"/start s_{code}")
    assert "الدخول مقفول" in zed.screen
    await ali.press(f"rm_ctl_{code}")
    await ali.tap("ألغيه")
    await ali.tap("إي، ألغيه")
    await world.settle()
    assert "انلغى" in hasan.screen


async def rooms_left(code: str) -> str:
    return f"{-(-rooms.left_of(await rooms.get(code)) // 60)} دقيقة"


async def test_messages_to_everyone_and_reports(world, ali, hands):
    founder = await world.phone(1, "Boss").register("مصطفى علي حسن")
    await ali.say("/session")
    await ali.tap("افتح سشن جديد")
    await ali.tap("25/5")
    code = await code_of()
    await ali.press(f"rm_say_{code}")
    assert "محد داخل" in ali.alerts[-1]
    hasan, sara = await student(world, 11, "Hasan"), await student(world, 12, "Sara")
    for phone in (hasan, sara):
        await phone.say(f"/start s_{code}")
    await ali.press(f"rm_say_{code}")
    await ali.say("نبدي <بعد> 5 دقايق")
    assert "📣 <b>Ali</b> · سشن Ali" in hasan.screen and "&lt;بعد&gt;" in hasan.screen
    assert "وصلت رسالتك لـ طالبين" in ali.screen
    await hasan.tap("اكتم")
    await ali.press(f"rm_say_{code}")
    await ali.send("voice", "VOICE")
    assert "ثواني" in ali.screen  # مو أسرع من رسالة كل نص دقيقة
    hands(1)
    await ali.send("voice", "VOICE", caption="اسمعوا")
    assert "اسمعوا" in sara.screen and "اسمعوا" not in hasan.everything()
    await sara.tap("بلّغ")
    assert "بلاغ على رسالة" in founder.screen and "<code>10</code>" in founder.screen
    await founder.tap("امنعه")
    await ali.press(f"rm_say_{code}")
    assert "مطفية" in ali.alerts[-1]


async def test_scheduled_start_with_a_reminder(world, ali, hands):
    await ali.say("/session")
    await ali.tap("افتح سشن جديد")
    await ali.tap("25/5")
    code = await code_of()
    await ali.press(f"rm_at_{code}")
    await ali.say("بعد شوية")
    assert "8:30" in ali.screen
    await ali.say("8:30")
    assert "8:30 م" in ali.screen
    hasan = await student(world, 11, "Hasan")
    await hasan.say(f"/start s_{code}")
    assert "يبدي الساعة" in hasan.screen
    hands.at("2026-12-23 20:25")
    await world.tick()
    assert "يبدي بعد دقايق" in hasan.screen
    hands(5)
    await world.tick()
    assert "بدا السشن" in hasan.screen


async def test_library_open_for_everyone(world, ali, hands):
    await ali.say("/session")
    await ali.tap("المكتبة")
    assert "مفتوحة 24 ساعة" in ali.screen
    await ali.tap("أدخل السشن")
    assert "دخلت السشن" in ali.screen and "دراسة" in ali.screen
    hasan = await student(world, 11, "Hasan")
    await hasan.say("/session")
    assert any("المكتبة (1)" in b.text for b in hasan.buttons())
    await ali.tap("أطلع")
    await ali.tap("إي، أطلع")
    assert "طلعت من المكتبة" in ali.screen


@pytest.mark.parametrize("data", [
    "rp_see_XXXX", "rp_in_XXXX", "rm_ctl_XXXX", "rm_do_XXXX_go", "rp_who_XXXX", "rm_man_XXXX_5", "rm_fix_XXXX",
    "rm_say_XXXX", "rp_flag_XXXX_5", "rp_mute_XXXX", "rm_again_XXXX", "gc_set_-99", "gc_plan_-99_1_2_3", "rp_out_XXXX",
    "rp_done_XXXX", "rp_goal_XXXX"])
async def test_old_or_invented_buttons_do_nothing_bad(world, ali, data):
    await ali.press(data)
    assert not await db.value("SELECT COUNT(*) FROM room_people")


async def test_removed_from_the_group(world, ali, hands):
    group = world.group(admins={10})
    await group.joined(ali)
    await group.say(ali, "سشن دراسي")
    await group.say(ali, "ابدي السشن")
    hands(30)
    await world.bot_status(group.chat, 10, now="left", was="member")
    await world.settle()
    assert ali.found("خلص سشن كروب السادس") and not (await db.one("SELECT * FROM chats"))["active"]


async def test_group_that_became_a_supergroup(world, ali):
    group = world.group(admins={10})
    await group.say(ali, "سشن دراسي")
    bigger = world.group(-1009, "كروب السادس", {10})
    await world.feed(message=t.Message(message_id=5, date=ali.messages[-1].date, chat=group.chat, from_user=ali.user,
                                       migrate_to_chat_id=-1009))
    assert (await rooms.of_chat(-1009)) and not await rooms.of_chat(group.id)
    await bigger.say(ali, "السشن")
    assert "سشن كروب السادس" in bigger.screen


async def test_the_card_changes_for_whoever_is_inside(world, ali, hands):
    group = world.group(admins={1000})
    boss, hasan = await student(world, 1000, "المشرف"), await student(world, 11, "Hasan")
    await group.say(ali, "سشن دراسي 50 10 2")
    assert group.buttons() == ["🙋 أدخل السشن", "▶️ نبدي هسه", "⚙️ التحكم"]
    await group.press(hasan, "أدخل السشن")
    assert group.copy_of(hasan) == ["✅ إنت داخل بالسشن"]  # بدون أزرار الإدارة
    assert not group.copy_of(ali) and "أدخل السشن" in group.buttons()[0]  # الباقين ما تغير عندهم شي
    await group.press(boss, "أدخل السشن")
    assert group.copy_of(boss) == ["✅ إنت داخل بالسشن", "▶️ نبدي هسه", "⚙️ التحكم"]
    # بدا السشن: بطاقة جديدة، والنسخ القديمة تنشال
    await group.press_copy(boss, "نبدي هسه")
    assert not world.tg.copies
    assert group.buttons() == ["🙋 أدخل السشن", "🔥 شجّعهم", "👤 وضعي", "⚙️ التحكم"]
    assert "لأدمنية الكروب" in await group.press(hasan, "التحكم")
    assert "دقايقك" in await group.press(hasan, "وضعي")
    assert group.copy_of(hasan) == ["✅ إنت داخل بالسشن", "🔥 شجّعهم", "👤 وضعي"]
    copy = world.tg.copies[group.id, 11]
    assert "Hasan</b> (إنت)" in seen(copy.text) and "<tg-time" in copy.text
    # من نسخته: نفس الأزرار تشتغل، وتتعدل بمكانها
    hands(3)
    assert "إنت داخل" in await group.press_copy(hasan, "إنت داخل")
    assert world.tg.copies[group.id, 11].ephemeral_message_id == copy.ephemeral_message_id
    assert "3 د" in seen(world.tg.copies[group.id, 11].text)
    # تتجدد وحدها كل دقيقة
    hands(4)
    room_board._copied.clear()
    await world.tick()
    assert "7 د" in seen(world.tg.copies[group.id, 11].text)
    # بالاستراحة: المسابقة تنزل للكل مو إله وحده
    hands(43)
    await world.tick()
    assert not world.tg.copies
    await group.press(hasan, "موجود")
    assert "🧠 مسابقة سريعة" in group.copy_of(hasan)
    await group.press_copy(hasan, "مسابقة سريعة")
    # طلع من الخاص: ترجعله الأصلية
    await hasan.press(f"rp_bye_{await code_of('group')}")
    room_board._copied.clear()
    await world.tick()
    assert not world.tg.copies
    await group.press(boss, "موجود")
    await group.say(boss, "الغي السشن")
    assert not world.tg.copies


async def test_an_old_telegram_that_refuses_the_personal_card(world, ali):
    def refuse(method):
        if method.ephemeral_message_parameters:
            raise TelegramBadRequest(method=method, message="Bad Request: can't send ephemeral message")
    world.tg.hooks["SendMessage"] = refuse
    group, hasan = world.group(), await student(world, 11, "Hasan")
    await group.say(ali, "سشن دراسي")
    assert "دخلت السشن" in await group.press(hasan, "أدخل السشن")
    assert "إنت داخل" in await group.press(hasan, "أدخل السشن") and not world.tg.copies
