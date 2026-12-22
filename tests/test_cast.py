"""الإذاعة: توصل مرة وحدة، بكل اختياراتها، وتنحذف من عند الكل إذا طلعت غلط."""

import asyncio
import json

import pytest
from conftest import FOUNDER

from bot import broadcaster, clock
from bot.database import db

real_sleep = asyncio.sleep


def sent(world, since: int, kind: str = "CopyMessage") -> list:
    return [call for call in world.tg.calls[since:] if type(call).__name__ == kind]


async def compose(founder, text: str = "خبر مهم"):
    await founder.press("broad_msg")
    await founder.say(text)
    await founder.world.settle()


async def test_goes_once_to_everyone(world, founder, ali):
    gone = await world.phone(11).register("سارة أحمد علي")
    world.tg.blocked.add(gone.id)
    await compose(founder)
    assert "3 طلاب" in founder.screen and "كأنها من البوت" in founder.screen
    calls = len(world.tg.calls)
    panel = founder.messages[-1]
    await founder.tap("ذيعها")
    await founder.press("cast_go", panel)  # ضغطة ثانية ما تذيع مرة ثانية
    await world.settle()
    assert sorted(call.chat_id for call in sent(world, calls)) == [FOUNDER, 10, 11]
    assert (await db.one("SELECT * FROM users WHERE user_id = 11"))["is_blocked"] == 1
    assert "خلصت الإذاعة" in founder.screen and "حاظرين البوت: 1" in founder.screen and "أقل من دقيقة" in founder.screen
    await broadcaster.resume(world.bot)
    assert await db.value("SELECT COUNT(*) FROM broadcasts WHERE status = 'running'") == 0


async def test_button_silence_effect_and_a_try(world, founder, ali):
    await compose(founder)
    await founder.tap("أضف زر رابط")
    assert "⚠️" in await founder.say("بدون رابط")
    await founder.say("اشترك <هنا>\n@my_channel")
    assert "🔘 الزر: اشترك &lt;هنا&gt;" in founder.screen
    await founder.tap("بدون صوت")
    await founder.tap("غيّر الحركة")
    assert "بدون صوت" in founder.screen and "🎉" in founder.screen
    calls = len(world.tg.calls)
    await founder.tap("جربها عليّ")
    assert [call.chat_id for call in sent(world, calls)] == [FOUNDER] and "هيج توصل للطالب" in founder.screen
    calls = len(world.tg.calls)
    await founder.tap("ذيعها")
    await world.settle()
    copies = sent(world, calls)
    assert len(copies) == 2 and all(call.disable_notification and call.message_effect_id for call in copies)
    assert copies[0].reply_markup.inline_keyboard[0][0].url == "https://t.me/my_channel"


async def test_forward_and_changing_your_mind(world, founder, ali):
    await compose(founder, "أول")
    await founder.say("ثاني")  # رسالة جديدة تبدل الأولى
    await world.settle()
    await founder.tap("خليها توجيه")
    assert "توجيه" in founder.screen and not [b for b in founder.buttons() if "زر رابط" in b.text]
    calls = len(world.tg.calls)
    await founder.tap("ذيعها")
    await world.settle()
    forwards, kept = sent(world, calls, "ForwardMessage"), json.loads(await db.value("SELECT options FROM broadcasts"))
    assert len(forwards) == 2 and [forwards[0].message_id] == kept["ids"] and not sent(world, calls)


async def test_album_goes_together(world, founder, ali):
    await founder.press("broad_msg")
    for number in range(3):
        await founder.send("photo", f"P{number}", media_group_id="album1")
    await world.settle()
    assert "ألبوم 3" in founder.screen and not [b for b in founder.buttons() if "الحركة" in b.text or "زر" in b.text]
    calls = len(world.tg.calls)
    await founder.tap("ذيعها")
    await world.settle()
    albums = sent(world, calls, "CopyMessages")
    assert len(albums) == 2 and len(albums[0].message_ids) == 3
    assert await db.value("SELECT COUNT(*) FROM broadcast_messages") == 6


async def test_a_wrong_broadcast_can_be_taken_back(world, founder, ali, monkeypatch):
    await compose(founder, "غلطة")
    await founder.tap("ذيعها")
    await world.settle()
    assert await db.value("SELECT COUNT(*) FROM broadcast_messages") == 2
    before = len(ali.messages)
    await founder.tap("احذفها من عند الكل")
    assert "2 رسالة" in founder.screen
    await founder.tap("إي، احذفها")
    await world.settle()
    assert len(ali.messages) == before - 1 and "راحت من عند طالبين" in founder.screen
    assert await db.value("SELECT COUNT(*) FROM broadcast_messages") == 0
    await founder.press("cast_del_1")
    assert "ما بقى شي ينحذف" in founder.alerts[-1]


async def test_after_two_days_it_cannot_be_deleted(world, founder, ali, monkeypatch):
    await compose(founder)
    await founder.tap("ذيعها")
    await world.settle()
    await founder.press("broad_msg")
    assert any("احذف آخر إذاعة" in b.text for b in founder.buttons())
    now = clock.epoch()
    monkeypatch.setattr(clock, "epoch", lambda: now + 3 * 86400)
    await founder.press("broad_msg")
    assert not any("احذف آخر إذاعة" in b.text for b in founder.buttons())
    await broadcaster.tidy()
    assert await db.value("SELECT COUNT(*) FROM broadcast_messages") == 0


async def test_an_effect_telegram_refuses_never_stops_the_message(world, founder, ali):
    world.tg.bad_effects = {"5046509860389126442"}
    await compose(founder)
    await founder.tap("غيّر الحركة")
    calls = len(world.tg.calls)
    await founder.tap("ذيعها")
    await world.settle()
    assert "وصلت: طالبين" in founder.screen
    assert sum(call.message_effect_id is None for call in sent(world, calls)) == 2


async def test_stop_and_resume(world, founder, ali, monkeypatch):
    monkeypatch.setattr(broadcaster, "A_SECOND", 1)
    for number in range(4):
        await db.run("INSERT INTO users (user_id, first_name) VALUES (?, 'x')", 500 + number)
    await compose(founder)
    row = await db.run(
        "INSERT INTO broadcasts (kind, by_id, message_id, options, at, last_id) VALUES ('copy', ?, 5, '{}', ?, 501)",
        FOUNDER, clock.epoch())
    calls = len(world.tg.calls)
    await broadcaster.resume(world.bot)  # البوت انطفى بنص الإذاعة: تكمل من بعد 501
    await world.settle()
    assert sorted(call.chat_id for call in sent(world, calls)) == [502, 503]
    assert await db.value("SELECT status FROM broadcasts WHERE id = ?", row.id) == "done"
    assert not await broadcaster.cancel(row.id)


async def test_two_broadcasts_take_turns(world, founder, ali):
    for text in ("أول", "ثاني"):
        await compose(founder, text)
        await founder.tap("ذيعها")
    await world.settle()
    order = [(call.message_id, call.chat_id) for call in sent(world, 0)]
    assert len(order) == 4 and order[0][0] == order[1][0] != order[2][0] == order[3][0]
    assert founder.everything().count("خلصت الإذاعة") == 2


@pytest.mark.parametrize("data", ["cast_go", "cast_try", "cast_kind", "cast_del_1", "cast_wipe_1", "broad_msg"])
async def test_students_cannot_broadcast(world, ali, data):
    await ali.press(data)
    assert "قديم" in ali.alerts[-1]
    assert not sent(world, 0) and not await db.value("SELECT COUNT(*) FROM broadcasts")


async def test_a_network_outage_loses_nobody(world, founder, ali, monkeypatch):
    from aiogram.exceptions import TelegramNetworkError
    from aiogram.methods import CopyMessage

    monkeypatch.setattr(broadcaster, "OUTAGE_WAIT", 0)
    monkeypatch.setattr("bot.ui.asyncio.sleep", lambda seconds: real_sleep(0))
    real_copy, tries = type(world.bot).copy_message, []

    async def flaky(self, chat_id, *args, **kwargs):
        tries.append(chat_id)
        if len(tries) <= 8:  # دفعة كاملة تفشل (كل طالب 4 محاولات)
            raise TelegramNetworkError(method=CopyMessage(chat_id=chat_id, from_chat_id=1, message_id=1), message="down")
        return await real_copy(self, chat_id, *args, **kwargs)

    monkeypatch.setattr(type(world.bot), "copy_message", flaky)
    await compose(founder)
    await founder.tap("ذيعها")
    await world.settle()
    job = await db.one("SELECT * FROM broadcasts")
    assert (job["status"], job["sent"], job["failed"]) == ("done", 2, 0)
