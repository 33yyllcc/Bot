"""محرك السشن الجماعي: الوقت، المراحل، الدقايق، الجوائز، والتوب. بدون رسائل."""

import pytest

from bot import points, rooms, study
from bot.database import db
from bot.store import store


async def person(user_id: int, name: str = "علي") -> int:
    await db.run("""INSERT INTO users (user_id, first_name, full_name, is_registered, show_in_leaderboard)
                    VALUES (?, ?, ?, 1, 1)""", user_id, name, name)
    return user_id


async def opened(plan=(25, 5, 2), *users, kind="bot", **extra):
    room = await rooms.create(users[0] if users else None, "سشن", plan, kind, **extra)
    for user in users:
        assert await rooms.join(room["id"], user, f"طالب {user}") == "in"
    return room["id"]


async def minutes(room_id: int) -> dict:
    return {row["user_id"]: row["minutes"] for row in await rooms.crowd(await rooms.by_id(room_id))}


async def total_points(user_id: int) -> int:
    return await db.value("SELECT total_points FROM users WHERE user_id = ?", user_id)


async def phase(room_id: int) -> tuple:
    room = await rooms.by_id(room_id)
    return room["phase"], room["round"]


async def test_a_whole_session_from_start_to_prizes(world, hands):
    a, b = await person(1), await person(2)
    room = await opened((25, 5, 2), a, b)
    assert await phase(room) == ("wait", 0)
    hands(10)
    assert await rooms.tick() == [] and await rooms.begin(room) and not await rooms.begin(room)
    hands(24)
    assert await rooms.tick() == [] and await minutes(room) == {1: 24, 2: 24}
    hands(1)
    assert await rooms.tick() == [("rest", room)] and await phase(room) == ("rest", 1)
    hands(5)
    assert await rooms.tick() == [("study", room)] and await phase(room) == ("study", 2)
    hands(25)
    assert await rooms.tick() == [("done", room)] and await rooms.tick() == []
    done = await rooms.by_id(room)
    assert (done["phase"], done["minutes"], done["people"], done["studied_s"]) == ("done", 100, 2, 3000)
    # 50 دقيقة = نقطة دراسة، وجائزة الإكمال 2. 100 دقيقة سوا بعدها ما توصل تير
    assert rooms.tier_of(100)[0] is None and await total_points(1) == 1 + 2
    assert await db.value("SELECT SUM(minutes_studied) FROM study_history WHERE user_id = 1") == 50
    assert await rooms.of_user(1) is None


async def test_minutes_follow_the_person_not_the_clock(world, hands):
    a, b, c = await person(1), await person(2), await person(3)
    room = await opened((50, 10, 1), a, b)
    await rooms.begin(room)
    hands(20)
    assert await rooms.join(room, c, "متأخر") == "in"
    hands(10)
    assert await rooms.leave(room, b) == (30, 1)
    assert await rooms.leave(room, b) == (0, 0)  # طلع خلاص
    hands(20)
    await rooms.tick()
    rows = {row["user_id"]: row for row in await rooms.crowd(await rooms.by_id(room))}
    assert {user: row["minutes"] for user, row in rows.items()} == {1: 50, 2: 30, 3: 30}
    assert rows[1]["finished"] and not rows[2]["finished"] and not rows[3]["finished"]  # الجائزة للي حضر 80% وأكثر
    assert await total_points(2) == 1 and await total_points(1) == 1 + 2


async def test_pause_rest_and_added_time_do_not_count_as_study(world, hands):
    a = await person(1)
    room = await opened((50, 10, 1), a)
    await rooms.begin(room)
    hands(20)
    assert await rooms.pause(room) and not await rooms.pause(room)
    hands(15)
    assert rooms.left_of(await rooms.by_id(room)) == 30 * 60 and await minutes(room) == {1: 20}
    assert await rooms.resume(room) == "study" and await rooms.resume(room) is None
    hands(10)
    assert await rooms.rest_now(room, 5) and await phase(room) == ("rest", 1)
    hands(5)
    assert await rooms.tick() == [("study", room)]
    assert rooms.left_of(await rooms.by_id(room)) == 20 * 60  # كمل الباقي من نفس الجولة
    assert await rooms.add(room, 10) and rooms.left_of(await rooms.by_id(room)) == 30 * 60
    assert await rooms.add(room, -5) and rooms.left_of(await rooms.by_id(room)) == 25 * 60
    hands(25)
    assert await rooms.tick() == [("done", room)]
    assert (await rooms.by_id(room))["studied_s"] == 55 * 60 and await db.value(
        "SELECT seconds FROM room_people WHERE room_id = ?", room) == 55 * 60


async def test_time_never_drops_under_a_minute_or_over_the_limit(world, hands):
    room = await opened((25, 5, 1), await person(1))
    assert not await rooms.add(room, 5)  # بعده ما بدا
    await rooms.begin(room)
    assert await rooms.add(room, -500) and rooms.left_of(await rooms.by_id(room)) == 60
    assert not await rooms.add(room, -5)
    assert await rooms.add(room, 5000) and rooms.left_of(await rooms.by_id(room)) == rooms.LONGEST
    assert not await rooms.add(room, 5)


async def test_a_restart_loses_nothing(world, hands):
    room = await opened((25, 5, 3), await person(1))
    await rooms.begin(room)
    hands(25, 40)  # البوت چان طافي 40 ثانية: الاستراحة تبدي من وقتها الأصلي
    await rooms.tick()
    assert rooms.left_of(await rooms.by_id(room)) == 5 * 60 - 40
    hands(180)  # طفى 3 ساعات: ما نحسبله دراسة ما صارت، وتبدي الجولة من هسه
    assert await rooms.tick() == [("study", room)]
    assert rooms.left_of(await rooms.by_id(room)) == 25 * 60 and await minutes(room) == {1: 25}
    hands(200)  # طفى بنص الدراسة: تنحسب الجولة نفسها بس
    await rooms.tick()
    assert await minutes(room) == {1: 50}


async def test_skip_moves_on_and_only_real_minutes_count(world, hands):
    room = await opened((25, 5, 2), await person(1))
    await rooms.begin(room)
    hands(7)
    assert await rooms.advance(room) is None  # مو وقتها
    assert await rooms.advance(room, by_hand=True) == "rest" and await minutes(room) == {1: 7}
    assert await rooms.advance(room, by_hand=True) == "study" and await phase(room) == ("study", 2)
    hands(3)
    assert await rooms.advance(room, by_hand=True) == "done"
    assert await total_points(1) == 0 and (await rooms.by_id(room))["minutes"] == 10  # 10 دقايق: لا نقاط ولا جائزة


async def test_one_study_thing_at_a_time(world, hands):
    a = await person(1)
    await study.start(a, 50, 10)
    hands(20)
    first = await opened((25, 5, 1), a)
    assert await study.timer_of(a) is None and await db.value("SELECT minutes_studied FROM study_history") == 20
    await rooms.begin(first)
    hands(10)
    second = await opened((25, 5, 1), a)
    assert (await rooms.of_user(a))["id"] == second and await minutes(first) == {1: 10}
    assert await rooms.join(second, a, "x") == "inside"


async def test_kicked_locked_full_and_over(world, hands, monkeypatch):
    a, b, c = await person(1), await person(2), await person(3)
    room = await opened((25, 5, 1), a, b)
    await rooms.leave(room, b, "kicked")
    assert await rooms.join(room, b, "x") == "kicked"
    await rooms.edit(room, "locked", 1)
    assert await rooms.join(room, c, "x") == "locked"
    await rooms.leave(room, a)
    assert await rooms.join(room, a, "x") == "in"  # اللي چان بيه يرجع
    await rooms.edit(room, "locked", 0)
    monkeypatch.setattr(rooms, "MAX_PEOPLE", 1)
    assert await rooms.join(room, c, "x") == "full"
    await rooms.close(room, "cancelled")
    assert await rooms.join(room, c, "x") == "over" and not await rooms.close(room)


async def test_absent_people_stop_counting_until_they_answer(world, hands):
    a, b = await person(1), await person(2)
    room = await opened((25, 5, 4), a, b)
    await rooms.begin(room)
    for _ in range(3):
        hands(25)
        await rooms.tick()
        assert await rooms.check(room, a) and not await rooms.check(room, a)  # مرة لكل استراحة
        hands(5)
        await rooms.tick()
    states = {row["user_id"]: (row["state"], row["checks"]) for row in await rooms.crowd(await rooms.by_id(room))}
    assert states == {1: ("in", 3), 2: ("idle", 0)}
    hands(5)
    assert await rooms.seen(room, b)  # رجع: عداده يشتغل من هسه
    hands(20)
    await rooms.tick()
    assert await minutes(room) == {1: 100, 2: 95}


async def test_group_session_starts_by_itself_or_waits_for_someone(world, hands):
    a = await person(1)
    room = await opened((25, 5, 1), kind="group", chat_id=-5, wait_s=120)
    hands(3)
    assert await rooms.tick() == [] and (await rooms.by_id(room))["ends_at"] == 0
    await rooms.join(room, a, "x")
    hands(1)
    assert await rooms.tick() == [("begin", room)]
    empty = await opened((25, 5, 1), kind="group", chat_id=-6, wait_s=120)
    hands(33)
    assert ("cancelled", empty) in await rooms.tick()


async def test_empty_or_forgotten_sessions_close_themselves(world, hands):
    a = await person(1)
    room = await opened((50, 10, 2), a)
    await rooms.begin(room)
    hands(30)
    await rooms.leave(room, a)
    await rooms.tick()
    hands(11)
    assert await rooms.tick() == [("done", room)]
    paused = await opened((50, 10, 2), a)
    await rooms.begin(paused)
    hands(10)
    await rooms.pause(paused)
    hands(61)
    assert await rooms.tick() == [("done", paused)]


async def test_library_is_always_there(world, hands):
    a, b = await person(1), await person(2)
    room = await rooms.library()
    assert (await rooms.library())["id"] == room["id"] and await phase(room["id"]) == ("wait", 0)
    await rooms.join(room["id"], a, "x")
    assert await phase(room["id"]) == ("study", 1)
    hands(30)
    await rooms.join(room["id"], b, "y")
    hands(20)
    await rooms.leave(room["id"], a)
    assert await total_points(a) == 1
    await rooms.leave(room["id"], b)
    await rooms.tick()
    hands(1)
    await rooms.tick()
    assert (await rooms.by_id(room["id"]))["phase"] == "done" and (await rooms.library())["id"] != room["id"]
    assert await rooms.top() == []  # المكتبة ما تدخل بالتوب


async def test_prizes_have_a_daily_limit_and_the_owner_sets_them(world, hands):
    a = await person(1)
    store.set(room_points=10)
    for _ in range(3):
        room = await opened((50, 0, 2), a)
        await rooms.begin(room)
        for _ in range(2):
            hands(50)
            await rooms.tick()
    prizes = await db.value("SELECT SUM(amount) FROM points_log WHERE user_id = 1 AND reason = 'room'")
    assert prizes == rooms.BONUS_A_DAY and rooms.bonus_of(100 * 60) == rooms.BONUS_TOP


async def test_edit_changes_the_coming_rounds(world, hands):
    room = await opened((25, 5, 4), await person(1))
    await rooms.begin(room)
    hands(25)
    await rooms.tick()
    await rooms.edit(room, "study", 40)
    await rooms.edit(room, "rounds", 1)  # ما تنزل عن الجولة الحالية
    assert (await rooms.by_id(room))["rounds"] == 1
    await rooms.edit(room, "rounds", 2)
    hands(5)
    await rooms.tick()
    assert rooms.left_of(await rooms.by_id(room)) == 40 * 60
    await rooms.edit(room, "rounds", 1)
    assert (await rooms.by_id(room))["rounds"] == 2
    with pytest.raises(ValueError):
        await rooms.edit(room, "phase", "done")


async def test_tops_and_tiers(world, hands):
    assert [rooms.tier_of(n)[0] and rooms.tier_of(n)[0].letter for n in (149, 150, 500, 1500, 5000, 15000, 40000)] == [
        None, "D", "C", "B", "A", "S", "SS"]
    assert rooms.tier_of(0)[1].letter == "D" and rooms.tier_of(90000)[1] is None
    users = [await person(n) for n in range(1, 7)]
    await db.run("INSERT INTO chats (chat_id, title) VALUES (-5, 'كروب السادس'), (-6, 'الثاني')")
    big = await opened((50, 0, 1), *users[:5], kind="group", chat_id=-5)
    await rooms.begin(big)
    hands(50)
    await rooms.tick()
    small = await opened((160, 0, 1), users[5], kind="group", chat_id=-6)
    await rooms.begin(small)
    hands(160)
    await rooms.tick()
    running = await opened((180, 0, 1), users[0])
    await rooms.begin(running)
    hands(175)
    assert [room["id"] for room in await rooms.top()] == [big, running, small]
    assert [(row["chat_id"], row["minutes"]) for row in await rooms.top_chats()] == [(-5, 250), (-6, 160)]
    assert await rooms.chat_week(-6) == (160, 2) and await rooms.chat_week(-7) == (0, 3)
    await rooms.edit(big, "hidden", 1)
    assert [room["id"] for room in await rooms.top()] == [running, small]
    hands(8 * 1440)
    await rooms.tick()
    assert small not in [room["id"] for room in await rooms.top()] and small in [
        room["id"] for room in await rooms.top(days=None)]


async def test_study_points_do_not_lose_the_remainder(world):
    await person(1)
    given = [await points.award_study(1, 25, before=25 * n) for n in range(4)]
    assert given == [0, 1, 1, 1] and sum(given) == 100 // 30
