"""«تثبيت وتجديد بكل الكروبات والحسابات»: شغّال = رسالة جديدة مثبتة بكل مكان. طافي = نفس الرسالة بالأماكن الموجّه إلها."""

import pytest
from aiogram import types as t
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from conftest import seen

from bot import clock, countdowns, ui
from bot.countdowns import DAY
from bot.database import db


async def turn_over(world) -> None:
    await countdowns.tick(world.bot)
    await world.settle()


def used(world, name: str, chat_id: int | None = None) -> list:
    return [call for call in world.tg.calls if type(call).__name__ == name and chat_id in (None, call.chat_id)]


def pictures(place) -> list[t.Message]:
    return [one for one in place.messages if one.photo]


@pytest.fixture
async def spots(world, founder, ali, hands):
    """كروب موجّه إله، وكروب ما انوجّه إله، وطالبين: واحد طافي التنبيهات."""
    founder.mine, founder.other = world.group(-500, "الموجّه"), world.group(-600, "ثاني")
    for group in (founder.mine, founder.other):
        await group.joined(ali)
        world.tg.chats[group.id].clear()
    founder.ali, founder.quiet = ali, await world.phone(11, "Sara").register("سارة أحمد علي")
    await db.run("UPDATE users SET daily_alerts = 0 WHERE user_id = 11")
    for phone in (founder, ali, founder.quiet):
        world.tg.chats[phone.id].clear()
    founder.row = await countdowns.create("الوزاري", clock.epoch() + 5 * DAY, 1)
    assert await countdowns.send(world.bot, await countdowns.get(founder.row), -500, "الموجّه") is None
    world.tg.calls.clear()
    return founder


async def switch_on(world, spots) -> None:
    await spots.press(f"cd_open_{spots.row}")
    await spots.tap("تثبيت وتجديد بكل الكروبات والحسابات")
    assert "الكروبات: <b>2</b>" in spots.screen and "الحسابات: <b>2</b>" in spots.screen
    assert not pictures(spots.other)  # بس سؤال
    await spots.tap("إي، شغّله")
    await turn_over(world)


async def test_off_the_same_message_changes_only_where_it_was_sent(world, spots, hands):
    before = spots.mine.messages[0].message_id
    for _ in range(6):
        hands(24 * 60)
        await turn_over(world)
        assert [one.message_id for one in spots.mine.messages] == [before]
    assert "وصل الموعد" in seen(spots.mine.messages[0].caption)
    assert not spots.other.messages and not spots.ali.messages and not used(world, "SendPhoto", -500)
    assert not used(world, "PinChatMessage")


async def test_on_a_new_picture_comes_pinned_and_the_old_one_goes(world, spots, hands):
    await switch_on(world, spots)
    places = (spots.mine, spots.other, spots.ali)
    assert all(len(pictures(one)) == 1 for one in places) and not spots.quiet.messages
    assert {call.chat_id for call in used(world, "PinChatMessage")} == {-600, 1, 10}
    assert "<tg-time" in spots.ali.messages[-1].caption and "4 أيام" not in spots.ali.screen
    first = [one.messages[-1].message_id for one in places]
    # دقايق: الكروب يتعدل بمكانه، والحساب ما ينلمس
    world.tg.calls.clear()
    hands(0.02)
    hands(0.98)
    hands(1)
    await turn_over(world)
    assert len([c for c in used(world, "SendPhoto") if not isinstance(c.photo, str)]) == 1  # رسمة وحدة للكل
    second = [one.messages[-1].message_id for one in places]
    assert all(b > a for a, b in zip(first, second, strict=True))  # 5 أيام ← 4: صورة جديدة
    assert all(len(pictures(one)) == 1 for one in places)
    assert {call.chat_id for call in used(world, "PinChatMessage")} == {-500, -600, 1, 10}
    assert set(second) <= world.tg.silent
    world.tg.calls.clear()
    hands(1)
    await turn_over(world)
    assert not used(world, "SendPhoto") and {c.chat_id for c in used(world, "EditMessageCaption")} == {-500, -600}
    # آخر يوم: الكروب كل ساعة، والحساب مرة وحدة
    hands(4 * 24 * 60)
    await turn_over(world)
    calm, hour = spots.ali.messages[-1].message_id, spots.other.messages[-1].message_id
    for _ in range(3):
        hands(60)
        await turn_over(world)
        assert spots.other.messages[-1].message_id > hour
        hour = spots.other.messages[-1].message_id
    assert spots.ali.messages[-1].message_id == calm and len(pictures(spots.other)) == 1
    # الموعد: رسالة وحدة ترن وما تتثبت
    world.tg.calls.clear()
    hands(24 * 60)
    await turn_over(world)
    await turn_over(world)
    for one in places:
        assert len(pictures(one)) == 1 and "وصل الموعد" in seen(one.messages[-1].caption)
        assert one.messages[-1].message_id not in world.tg.silent
    assert not used(world, "PinChatMessage")
    world.tg.calls.clear()
    await turn_over(world)
    assert not world.tg.calls


async def test_a_new_group_and_a_new_student_join_with_the_next_picture(world, spots, hands):
    await switch_on(world, spots)
    late = world.group(-700, "جديد")
    await late.joined(spots.ali)
    hasan = await world.phone(12, "Hasan").register("حسن كريم علي")
    hands(24 * 60)
    await turn_over(world)
    assert len(pictures(late)) == len(pictures(hasan)) == 1
    await db.run("UPDATE users SET daily_alerts = 0 WHERE user_id = 12")  # ما يريده بعد
    hands(24 * 60)
    await turn_over(world)
    assert not pictures(hasan) and len(pictures(spots.ali)) == 1


async def test_switching_off_takes_it_from_everywhere_else(world, spots, hands):
    await switch_on(world, spots)
    await spots.press(f"cd_open_{spots.row}")
    assert "الحسابات: <b>2</b>" in spots.screen and "✅ تثبيت وتجديد" in " ".join(b.text for b in spots.buttons())
    await spots.press(f"cd_put_{spots.row}_-600_0")
    assert "شغّال بكل الكروبات" in spots.alerts[-1] and pictures(spots.other)
    await spots.press(f"cd_open_{spots.row}")
    await spots.tap("تثبيت وتجديد")
    await spots.tap("إي، طفّيه")
    await turn_over(world)
    assert not spots.other.messages and not pictures(spots.ali) and len(pictures(spots.mine)) == 1
    keeps = spots.mine.messages[0].message_id
    hands(24 * 60)
    await turn_over(world)
    assert spots.mine.messages[0].message_id == keeps and not pictures(spots.ali)


async def test_deleting_the_countdown_cleans_every_place(world, spots):
    await switch_on(world, spots)
    await spots.press(f"cd_wipe_{spots.row}")
    await turn_over(world)
    assert not any(pictures(one) for one in (spots.mine, spots.other, spots.ali))
    assert not await db.value("SELECT COUNT(*) FROM countdown_people")


async def test_a_cut_or_a_restart_in_the_middle_continues(world, spots, hands, monkeypatch):
    async def no_wait(_):
        return None
    down = {10}

    def cut(method):
        if method.chat_id in down:
            raise TelegramNetworkError(method=method, message="timeout")
    monkeypatch.setattr(ui.asyncio, "sleep", no_wait)
    monkeypatch.setattr(countdowns, "A_SECOND", 1)
    world.tg.hooks["SendPhoto"] = cut
    await countdowns.everywhere(spots.row, True)
    await turn_over(world)
    assert not spots.ali.messages and len(pictures(spots)) == 1
    assert not (await countdowns.get(spots.row))["people_done"]
    down.clear()
    await turn_over(world)
    assert len(pictures(spots.ali)) == 1 and len(pictures(spots)) == 1  # اللي وصلته ما تنعاد عليه
    assert (await countdowns.get(spots.row))["people_done"]


async def test_no_right_to_pin_and_too_old_to_delete(world, spots, hands):
    def refuse(method):
        raise TelegramBadRequest(method=method, message="Bad Request: not enough rights")
    world.tg.hooks["PinChatMessage"] = world.tg.hooks["DeleteMessage"] = refuse
    await switch_on(world, spots)
    hands(24 * 60)
    await turn_over(world)
    assert used(world, "UnpinChatMessage", -600) and pictures(spots.other)


async def test_the_bots_own_pin_notice_is_removed(world, spots):
    note = await world.bot.send_message(-600, "x")
    await world.feed(message=t.Message(message_id=note.message_id, date=note.date, chat=spots.other.chat,
                                       from_user=t.User(id=world.bot.id, is_bot=True, first_name="b"), pinned_message=note))
    assert not spots.other.messages


def has_button(place) -> bool:
    markup = place.messages[-1].reply_markup
    return bool(markup and markup.inline_keyboard)


async def test_the_button_is_chosen_for_each_place(world, spots, hands):
    await countdowns.send(world.bot, await countdowns.get(spots.row), -600, "ثاني")
    assert has_button(spots.mine) and has_button(spots.other)
    await spots.press(f"cd_open_{spots.row}")
    await spots.tap("زر البوت")
    assert "شغّال بـ <b>2</b> من 2" in spots.screen
    await spots.tap("ثاني")
    assert has_button(spots.mine) and not has_button(spots.other)  # فوراً، وبهالمكان بس
    assert "شغّال بـ <b>1</b> من 2" in spots.screen and "⬜️ 👥 ثاني" in [b.text for b in spots.buttons()]
    for minutes in (1, 24 * 60):  # الدقيقة وصورة اليوم الجديد ما يرجعنه
        hands(minutes)
        await turn_over(world)
        assert has_button(spots.mine) and not has_button(spots.other)
    # بكل مكان: الرسالة الجديدة تحافظ على اختياره، والحسابات بدون زر
    await countdowns.everywhere(spots.row, True)
    await turn_over(world)
    hands(24 * 60)
    await turn_over(world)
    assert has_button(spots.mine) and not has_button(spots.other) and not has_button(spots.ali)
    # بالكل، وحتى باللي ينزل بيه بعدين
    await spots.press(f"cd_btnall_{spots.row}_0")
    await turn_over(world)
    late = world.group(-700, "جديد")
    await late.joined(spots.ali)
    hands(24 * 60)
    await turn_over(world)
    assert not any(has_button(one) for one in (spots.mine, spots.other, late))
    await spots.press(f"cd_btnall_{spots.row}_1")
    await turn_over(world)
    assert all(has_button(one) for one in (spots.mine, spots.other, late))
