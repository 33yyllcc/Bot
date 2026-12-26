"""قبل الإطلاق: الغش، إيقاف الحسابات، حماية المحاضرات، النسخة التلقائية، والزحمة."""

import asyncio
import re
from pathlib import Path

import pytest
from aiogram.exceptions import TelegramRetryAfter
from aiogram.methods import SendMessage

from bot import backup, calm, clock, invites, kept, mistakes, people, points, ranking, rooms, scheduler
from bot.database import db
from bot.handlers import exams
from bot.handlers.admin import promo, students
from bot.store import store
from tests.conftest import add_quiz
from tests.test_invite import newcomer

BUTTONS = sorted({
    re.sub(r"\{[^}]*\}", "10", found) for path in (Path(__file__).parent.parent / "bot/handlers/admin").glob("*.py")
    for found in re.findall(r'(?:btn|back)\(.*?f?"([a-z][\w{}\[\]\'. -]*)"\s*[,)]', path.read_text(encoding="utf-8"))
    if "_" in found})


async def everything() -> dict:
    tables = await db.all("SELECT name FROM sqlite_master WHERE type = 'table'")
    tables += await db.all("SELECT 'exams.' || name AS name FROM exams.sqlite_master WHERE type = 'table'")
    skip = {"counters", "fsm", "sqlite_sequence", "exams.sqlite_sequence", "exams.sqlite_stat1", "sqlite_stat1"}
    return {row["name"]: [tuple(line) for line in await db.all(f"SELECT * FROM {row['name']}")]
            for row in tables if row["name"] not in skip}


async def test_a_student_cannot_use_any_admin_button(world, ali, founder):
    await add_quiz()
    await db.run("INSERT INTO staff (user_id, role) VALUES (77, 'admin')")
    before, settings = await everything(), dict(store._data)
    assert len(BUTTONS) > 80, BUTTONS
    for data in BUTTONS:
        await ali.press(data)
        assert "لوحة المالك" not in ali.screen and "لوحة الإدارة" not in ali.screen, data
    assert await everything() == before and store._data == settings


async def test_owner_stops_a_student_and_brings_them_back(world, ali, founder):
    await db.run("UPDATE users SET total_points = 90 WHERE user_id = 10")
    await points.award(10, 10, "invite")
    await founder.press("owner_panel")
    await founder.tap("الطلاب")
    assert "ماكو نشاط غريب" in founder.screen
    await founder.tap("دور على طالب")
    await founder.say("علي حسين")
    await founder.tap("علي حسين كريم")
    assert "100 نقطة" in founder.screen and "دعوات: 10 / 10" in founder.screen
    room = await rooms.create(10, "سشن", (25, 5, 2))
    await rooms.join(room["id"], 10, "علي")
    await founder.tap("أوگف الحساب")
    await founder.tap("إي، أوگفه")
    assert "موقوف" in founder.screen and await rooms.of_user(10) is None
    seen = len(ali.messages)
    await ali.press("exams_menu")
    assert len(ali.messages) == seen and "موقوف" in ali.alerts[-1]
    await ali.say("/start")
    assert "حسابك موقوف" in ali.screen
    assert await rooms.join(room["id"], 10, "علي") == "kicked"
    assert not await ranking.ranking("all") and await db.value("SELECT is_blocked FROM users WHERE user_id = 10") == 1
    await founder.press("stu_menu")
    await founder.tap("الموقوفين (1)")
    await founder.tap("علي حسين كريم")
    await founder.tap("رجّع الحساب")
    assert "رجع حسابك" in ali.screen
    await ali.press("my_account")
    assert "النقاط: <b>100</b>" in ali.screen
    await founder.press("stu_10")
    await founder.tap("صفّر نقاطه")
    await founder.tap("إي، صفّرها")
    assert await db.value("SELECT total_points FROM users WHERE user_id = 10") == 0
    assert await db.value("SELECT COUNT(*) FROM points_log WHERE user_id = 10") == 0


async def test_staff_are_not_stopped_from_the_student_page(world, founder):
    await world.staff(20)
    await founder.press("stu_20")
    assert "أوگف" not in str([b.text for b in founder.buttons()])
    for data in ("stu_offyes_20", "stu_zeroyes_20", "stu_off_1"):
        await founder.press(data)
    assert await db.value("SELECT SUM(banned) FROM users") == 0


async def test_strange_activity_is_listed(world, ali, founder):
    for user_id in range(200, 206):
        await db.run("""INSERT INTO users (user_id, first_name, full_name, is_registered, invited_by, invite_paid)
                        VALUES (?, 'x', 'وهمي وهمي', 1, 10, 1)""", user_id)
    for quiz in range(1, 4):
        await db.run("""INSERT INTO exams.scores_history (user_id, target_id, score, total_questions, counted, finished,
                        seconds) VALUES (205, ?, 20, 20, 1, 1, 30)""", quiz)
    kept.forget()
    await founder.press("stu_menu")
    assert "5 من 6" in founder.screen and "1.5 ثانية للسؤال، بـ3 امتحانات" in founder.screen
    assert [row["id"] for row in await students.hasty_solvers()] == [205]


async def test_answers_faster_than_reading_give_no_points(world, ali, monkeypatch):
    quiz = await add_quiz()
    monkeypatch.setattr(exams, "TOO_FAST", 60_000)
    await ali.press(f"exam_go_{quiz}")
    data = await world.dp.storage.get_data(_key(world, 10))
    await ali.press(f"xa_{data['sid']}_0_{data['options'].index(data['right'])}")
    assert "ما ينحسب بالنقاط" in ali.screen and "صح" in ali.screen
    assert await db.value("SELECT total_points FROM users WHERE user_id = 10") == 0
    assert await db.value("SELECT score FROM scores_history WHERE user_id = 10") == 1  # الدرجة تنحسب
    monkeypatch.setattr(exams, "TOO_FAST", 0)
    await ali.tap("التالي" if len(data["ids"]) > 1 else "نتيجتك")


def _key(world, user_id: int):
    from aiogram.fsm.storage.base import StorageKey
    return StorageKey(bot_id=999, chat_id=user_id, user_id=user_id)


async def test_deleting_and_registering_again_is_not_a_new_invite(world, ali):
    ref = await invites.ref_of(10)
    await newcomer(world, 11, f"r_{ref}")
    assert await db.value("SELECT total_points FROM users WHERE user_id = 10") == invites.INVITER_POINTS
    await people.forget(11)
    assert await db.value("SELECT COUNT(*) FROM users WHERE user_id = 11") == 0
    assert (await db.value("SELECT mark FROM left_marks")) != "11" and await people.was_here(11)
    await newcomer(world, 11, f"r_{ref}")
    assert await db.value("SELECT total_points FROM users WHERE user_id = 10") == invites.INVITER_POINTS
    assert await db.value("SELECT invited_by FROM users WHERE user_id = 11") is None


async def test_fixing_mistakes_has_a_daily_limit(world, ali):
    gained = []
    for question in range(1, mistakes.A_DAY + 3):
        await db.run("INSERT INTO mistakes (user_id, question_id, stage, due) VALUES (10, ?, 2, ?)", question, clock.day())
        gained.append(await mistakes.right(10, question))
    assert sum(gained) == mistakes.A_DAY and gained[-1] == 0 and await mistakes.right(10, 999) is None


@pytest.mark.parametrize(("text", "goal"), [
    ("50000", 50_000), ("50,000", 50_000), ("٥٠٠٠٠", 50_000), ("50k", 50_000), ("٥٠ ألف", 50_000), ("50 الف", 50_000),
    ("7500", 7500), ("0", None), ("كلام", None), ("-5", None), ("9000k", None)])
def test_funding_number_as_people_write_it(text, goal):
    assert promo.goal_in(text) == goal


async def test_funding_reaches_fifty_thousand(world, founder):
    world.tg.members["@promo"] = world.tg.members["-100"] = set()
    await founder.press("promo_new")
    await founder.say("@promo")
    assert [b.text for b in founder.buttons()][:9][-1] == "50,000" and "طلاب البوت هسه" in founder.screen
    await founder.tap("50,000")
    await founder.tap("ابدي التمويل")
    assert "من 50,000 (0%)" in founder.screen and await db.value("SELECT goal FROM channels") == 50_000


async def test_lectures_can_be_protected(world, ali, founder):
    subject = (await db.run("INSERT INTO exams.shelves (name) VALUES ('الكيمياء')")).id
    lecture = (await db.run("INSERT INTO exams.lectures (shelf_id, title) VALUES (?, 'محاضرة')", subject)).id
    for kind in ("photo", "photo", "document"):
        await db.run("INSERT INTO exams.lecture_files (lecture_id, msg_type, file_id) VALUES (?, ?, 'F')", lecture, kind)

    async def flags() -> set:
        start = len(world.tg.calls)
        await ali.press(f"lec_{lecture}")
        return {call.protect_content for call in world.tg.calls[start:]
                if type(call).__name__ in ("SendMediaGroup", "SendDocument")}

    assert True not in await flags()
    await founder.press("settings_main")
    await founder.tap("حماية المحاضرات: طافية")
    await founder.tap("شغّلها")
    assert await flags() == {True}
    await founder.tap("طفّيها")
    assert True not in await flags()


async def test_automatic_backup_reaches_the_founder(world, founder):
    await founder.press("owner_backup")
    await founder.tap("التلقائية: طافية")
    assert store.get("auto_backup") == "week"
    await founder.tap("التلقائية: كل جمعة")
    start = len(world.tg.calls)
    await scheduler.backup_home(world.bot)
    sent = [call for call in world.tg.calls[start:] if type(call).__name__ == "SendDocument"]
    assert len(sent) == 1 and sent[0].chat_id == 1 and not list(backup.folder().glob("auto-*"))
    await founder.tap("التلقائية: كل يوم")
    start = len(world.tg.calls)
    await scheduler.backup_home(world.bot)
    assert store.get("auto_backup") is None and len(world.tg.calls) == start


async def test_telegram_asking_to_wait_is_not_an_error_for_the_student(world, ali, monkeypatch):
    naps, busy = [], [3]
    real = asyncio.sleep

    async def nap(seconds):
        naps.append(seconds)
        await real(0)

    def flood(method):
        if busy:
            raise TelegramRetryAfter(method=SendMessage(chat_id=1, text="x"), message="flood", retry_after=busy.pop())

    monkeypatch.setattr(calm.asyncio, "sleep", nap)
    world.tg.hooks["EditMessageText"] = flood
    await ali.press("my_account")
    assert "ستريك" in ali.screen and "صار خطأ" not in ali.everything() and any(3 <= nap_ < 4 for nap_ in naps)
    busy.append(calm.PATIENCE + 100)  # انتظار طويل: ما نوگف الطالب ولا نزعجه برسالة خطأ
    await ali.press("settings_menu")
    assert "صار خطأ" not in ali.everything()


async def test_a_heavy_result_is_made_once_for_everyone():
    kept.forget()
    made = []

    async def heavy():
        made.append(1)
        await asyncio.sleep(0.01)
        return "x"

    assert set(await asyncio.gather(*(kept.kept("k", heavy) for _ in range(50)))) == {"x"} and len(made) == 1

    async def broken():
        raise ValueError
    with pytest.raises(ValueError):
        await kept.kept("bad", broken)
    assert await kept.kept("bad", heavy) == "x"  # الخطأ ما ينحفظ


async def test_places_count_ties_and_hidden_students_right(world, ali):
    for user_id, total, show in ((101, 50, 1), (102, 30, 1), (103, 99, 0), (104, 10, 1)):
        await db.run("""INSERT INTO users (user_id, first_name, full_name, is_registered, total_points, show_in_leaderboard)
                        VALUES (?, 'x', 'طالب طالب', 1, ?, ?)""", user_id, total, show)
    kept.forget()
    assert [await ranking.above("all", total) for total in (60, 50, 30, 5)] == [0, 0, 1, 3]
