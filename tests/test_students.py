"""طريق الطالب: تسجيل، امتحان، تحدي، سشن، مهام، شريك، مجموعة، حساب."""

import random

import pytest
from aiogram import types as t
from conftest import FOUNDER, add_quiz

from bot import ai, clock, points, scheduler, study
from bot.config import config
from bot.database import db
from bot.store import store


async def user(user_id: int):
    return await db.one("SELECT * FROM users WHERE user_id = ?", user_id)


# ---------------------------------------------------------------- الدخول

@pytest.mark.parametrize("first", ["_x_", "*Ali*", "<b>Ali", "A&B [1](x)", "علي_حسين"])
async def test_any_telegram_name_can_start(world, first):
    phone = world.phone(20, first=first)
    await phone.say("/start")
    assert "يلا نبدي" in phone.buttons()[0].text


async def test_registration_refuses_nonsense(world):
    phone = world.phone(20)
    await phone.say("/start")
    await phone.tap("نبدي")
    for bad in ("علي", "123 456", "علي <b>حسين</b>", "ا ب ت ث ج ح خ"):
        assert "⚠️" in await phone.say(bad), bad
    await phone.say("علي حسين كريم")
    for bad in ("15-8", "32/01/2008", "15/08/2090", "15/08/1900", "بعدين"):
        assert "⚠️" in await phone.say(bad), bad
    await phone.say("١٥/٨/٢٠٠٨")
    await phone.tap("اخفيه")
    row = await user(20)
    assert (row["is_registered"], row["dob"], row["show_in_leaderboard"]) == (1, "2008-08-15", 0)


async def test_unregistered_person_reaches_nothing(world):
    phone = world.phone(20)
    for data in ("exams_menu", "ai_chat", "my_account", "owner_panel"):
        assert "يلا نبدي" in str([b.text for b in (await phone.press(data), phone.buttons())[1]])
    assert not (await user(20))["is_registered"]


async def test_channel_gate(world):
    await db.run("INSERT INTO channels (channel_id, url, title) VALUES ('@news', 'https://t.me/news', 'أخبار_نا')")
    world.tg.members["@news"] = set()
    phone = await world.phone(20).register()
    assert any(button.url == "https://t.me/news" for message in phone.messages for button in phone.buttons(message))
    await phone.tap("تم الاشتراك")
    assert "بعدك" in phone.alerts[-1]
    world.tg.members["@news"].add(20)
    await phone.tap("تم الاشتراك")
    assert "ستريك: <b>" in phone.everything()


async def test_broken_channel_locks_nobody_out(world):
    await db.run("INSERT INTO channels (channel_id, url) VALUES ('@gone', 'https://t.me/gone')")
    phone = await world.phone(20).register()
    assert "ستريك: <b>" in phone.everything()
    assert "ما گدرت أفحص" in world.phone(FOUNDER).everything()


async def test_streak_and_shield(world, at):
    at("2027-01-01 10:00")
    phone = await world.phone(20).register()
    for day in range(2, 8):
        at(f"2027-01-0{day} 10:00")
        await phone.say("/menu")
    row = await user(20)
    assert (row["current_streak"], row["shields"]) == (7, 1)
    at("2027-01-09 10:00")  # غاب يوم واحد، والدرع يحميه
    await phone.say("/menu")
    row = await user(20)
    assert (row["current_streak"], row["shields"]) == (8, 0)
    at("2027-01-12 10:00")
    await phone.say("/menu")
    assert (await user(20))["current_streak"] == 1


# ---------------------------------------------------------------- الامتحانات

async def solve(phone, right: int, total: int) -> str:
    """يحل امتحان: أول right أسئلة صح والباقي غلط."""
    for number in range(total):
        good = [b for b in phone.buttons() if b.text.startswith("صح")]
        bad = [b for b in phone.buttons() if b.text.startswith("غلط")]
        await phone.press((good if number < right else bad)[0].callback_data)
        await phone.press(phone.buttons()[0].callback_data)
    return next(text for m in reversed(phone.messages) if "🏁" in (text := m.text or ""))


async def test_exam_counts_the_first_try_only(world, ali):
    quiz = await add_quiz(4)
    await ali.press(f"exam_go_{quiz}")
    result = await solve(ali, 3, 4)
    assert "3 من 4" in result and "أخطائك" in result
    assert (await user(10))["total_points"] == 3
    await ali.press(f"exam_go_{quiz}")
    assert "4 من 4" in await solve(ali, 4, 4)
    assert (await user(10))["total_points"] == 3


async def test_exam_fast_taps_score_once(world, ali):
    quiz = await add_quiz(3)
    await ali.press(f"exam_go_{quiz}")
    message = ali.messages[-1]
    right = next(b for b in ali.buttons() if b.text.startswith("صح")).callback_data
    for _ in range(5):
        await ali.press(right, message)
    following = ali.buttons()[0].callback_data
    for _ in range(4):
        await ali.press(following)
    assert "سؤال 2 من 3" in ali.screen
    assert (await user(10))["total_points"] == 1


async def test_leaving_an_exam_uses_up_the_first_try(world, ali):
    quiz = await add_quiz(3)
    await ali.press(f"exam_go_{quiz}")
    await ali.press(next(b for b in ali.buttons() if b.text.startswith("صح")).callback_data)
    sid = ali.buttons()[0].callback_data.split("_")[1]
    await ali.press(f"xq_{sid}")
    await ali.tap("إي، أنهي")
    assert (await user(10))["total_points"] == 1
    await ali.press(f"exam_go_{quiz}")
    await solve(ali, 3, 3)
    assert (await user(10))["total_points"] == 1


async def test_double_start_keeps_the_first_try(world, ali):
    quiz = await add_quiz(2)
    await ali.press(f"exam_go_{quiz}")
    await ali.press(f"exam_go_{quiz}")
    assert "2 من 2" in await solve(ali, 2, 2)
    assert (await user(10))["total_points"] == 2


async def test_interrupted_exam_can_be_finished(world, ali):
    quiz = await add_quiz(3)
    await ali.press(f"exam_go_{quiz}")
    await ali.press(next(b for b in ali.buttons() if b.text.startswith("صح")).callback_data)
    await ali.press("timer_menu")  # وصله إشعار وضغط عليه
    await ali.say("/menu")
    await ali.tap("كمّل: امتحان")
    assert "سؤال 2 من 3" in ali.screen
    await ali.say("/menu")
    await ali.press(f"st_start_{quiz}")
    await ali.tap("أكمّل")
    assert "سؤال 2 من 3" in ali.screen
    assert "3 من 3" in await solve(ali, 3, 2)
    assert (await user(10))["total_points"] == 3
    await ali.say("/menu")
    assert not [b for b in ali.buttons() if "كمّل" in b.text]


async def test_exam_survives_a_restart_and_a_deleted_question(world, ali):
    quiz = await add_quiz(3)
    await ali.press(f"exam_go_{quiz}")
    await db.close()
    await db.open(config.data_dir)
    await ali.press(next(b for b in ali.buttons() if b.text.startswith("صح")).callback_data)
    await db.run("DELETE FROM exams.questions WHERE quiz_id = ?", quiz)
    await ali.press(ali.buttons()[0].callback_data)
    assert "1 من 1" in ali.everything()


async def test_text_in_the_middle_of_an_exam(world, ali):
    quiz = await add_quiz(2)
    await ali.press(f"exam_go_{quiz}")
    assert "بنص امتحان" in await ali.say("هلو")


async def test_long_options_become_letters(world, ali):
    quiz = await add_quiz(1)
    await db.run("UPDATE exams.questions SET wrong1 = ?", "خيار طويل " * 15)
    await ali.press(f"exam_go_{quiz}")
    assert {b.text for b in ali.buttons()} >= {"أ", "ب", "ج", "د"}
    assert "خيار طويل" in ali.screen


async def test_daily_challenge(world, ali):
    saved = await db.run("INSERT INTO exams.daily_challenge (q_text, correct, w1) VALUES ('2 < 3؟', 'إي', 'لا')")
    assert any("ينتظرك" in b.text for b in (await ali.say("/menu"), ali.buttons())[1])
    await ali.press(f"solve_daily_{saved.id}")
    message = ali.messages[-1]
    choices = [b.callback_data for b in ali.buttons()][:2]
    for choice in choices * 2:
        await ali.press(choice, message)
    assert (await user(10))["total_points"] in (0, 5)
    assert await db.value("SELECT COUNT(*) FROM daily_answers_log") == 1


# ---------------------------------------------------------------- السشنات

async def test_timer_runs_and_pays(world, ali):
    await ali.press("timer_menu")
    await ali.tap("25/5")
    assert "بدت السشن" in ali.screen
    await db.run("UPDATE study_timers SET started_at = started_at - 1500, ends_at = ends_at - 1500")
    await study.tick(world.bot)
    assert (await db.value("SELECT SUM(minutes_studied) FROM study_history")) == 25
    assert (await user(10))["total_points"] == 1
    await db.run("UPDATE study_timers SET ends_at = ends_at - 400")
    await study.tick(world.bot)
    await study.tick(world.bot)
    assert "ريست" in ali.everything()
    assert await db.value("SELECT COUNT(*) FROM study_history") == 1


async def test_new_session_keeps_the_minutes_of_the_old_one(world, ali):
    await study.start(10, 50, 10)
    await db.run("UPDATE study_timers SET started_at = started_at - 1200")
    await study.start(10, 25, 5)
    assert await db.value("SELECT SUM(minutes_studied) FROM study_history") == 20


@pytest.mark.parametrize("bad", ["0", "-5", "999999", "abc", "²"])
async def test_timer_refuses_bad_numbers(world, ali, bad):
    await ali.press("timer_start_custom")
    assert "⚠️" in await ali.say(bad)


async def test_study_points_have_a_daily_cap(world, ali):
    for _ in range(12):
        await points.award_study(10, 240)
    assert (await user(10))["total_points"] == 16


# ---------------------------------------------------------------- المهام

async def test_tasks(world, ali):
    await ali.press("add_todo_task")
    await ali.say("أقرا الفصل <الأول>\nأحل 10 أسئلة")
    assert "2" in ali.screen or "من 2" in ali.screen
    await ali.tap("أحل 10")
    assert "1 من 2" in ali.screen
    await ali.tap("شيل المكتملة")
    assert await db.value("SELECT COUNT(*) FROM student_tasks") == 1


async def test_tasks_belong_to_their_owner(world, ali):
    task = (await db.run("INSERT INTO student_tasks (user_id, task_text) VALUES (99, 'سر')")).id
    assert "سر" not in await ali.press(f"todo_done_{task}")
    assert not await db.value("SELECT is_completed FROM student_tasks WHERE id = ?", task)


# ---------------------------------------------------------------- الشريك والمجموعة

async def test_buddy_needs_consent(world, ali):
    sara = await world.phone(11, username="sara").register("سارة أحمد علي")
    await ali.press("buddy_add")
    await ali.say("@sara")
    assert (await user(10))["study_buddy_id"] is None
    await sara.tap("موافق")
    assert (await user(10))["study_buddy_id"] == 11 and (await user(11))["study_buddy_id"] == 10
    assert "سارة" in await ali.press("buddy_menu")
    omar = await world.phone(12).register("عمر خالد حسن")
    await omar.press("br_y_1")
    assert (await user(12))["study_buddy_id"] is None


async def test_buddy_link_works_for_a_newcomer(world, ali):
    await ali.press("buddy_menu")
    link = next(b.url for b in ali.buttons() if b.url)
    code = link.split("start%3Db_")[1].split("&")[0]
    new = world.phone(30)
    await new.say(f"/start b_{code}")
    await new.tap("نبدي")
    await new.say("نور أحمد علي")
    await new.say("01/01/2009")
    await new.tap("إي، بيّنه")
    await new.tap("موافق")
    assert (await user(30))["study_buddy_id"] == 10
    late = await world.phone(31).register("زيد أحمد علي")
    await late.press(f"bi_{code}")
    assert (await user(31))["study_buddy_id"] is None


async def make_group(world, ali):
    await ali.press("group_create")
    await ali.say("أبطال <السادس>")
    group = await db.one("SELECT * FROM study_groups")
    sara = await world.phone(11, username="sara").register("سارة أحمد علي")
    await sara.press("group_join")
    await sara.say(group["group_code"].lower())
    return group, sara


async def test_group_join_needs_the_owner(world, ali):
    group, sara = await make_group(world, ali)
    await sara.press("gr_y_1")
    assert await db.value("SELECT COUNT(*) FROM group_members") == 1
    await ali.tap("أقبله")
    assert await db.value("SELECT COUNT(*) FROM group_members") == 2
    assert "أبطال" in await sara.press("group_menu")
    await ali.press("gs_new")
    await ali.tap("50/10")
    await world.settle()
    await sara.tap("أنضم")
    assert "انضميت" in sara.screen
    assert await db.value("SELECT COUNT(*) FROM study_timers WHERE phase = 'study'") == 2


async def test_strangers_see_no_member_card(world, ali):
    await make_group(world, ali)
    stranger = await world.phone(12).register("عمر خالد حسن")
    for data in ("g_view_mem_10", "g_view_mem_11", "g_out_10", "group_people"):
        assert "مواليد" not in await stranger.press(data) and "علي حسين كريم" not in stranger.screen


async def test_group_ownership_passes_on(world, ali):
    group, sara = await make_group(world, ali)
    await ali.tap("أقبله")
    await ali.press("group_leave_yes")
    assert await db.value("SELECT creator_id FROM study_groups") == 11
    await sara.press("group_leave_yes")
    assert await db.value("SELECT COUNT(*) FROM study_groups") == 0


# ---------------------------------------------------------------- الحساب

async def test_capsule_opens_on_its_day(world, ali, at):
    at("2027-01-01 10:00")
    await ali.press("cap_write_new")
    await ali.say("لا تنسى <هدفك> & تعبك")
    assert "⚠️" in await ali.say("01/01/2020")
    await ali.say("05/01/2027")
    at("2027-01-04 18:10")
    await scheduler.capsules(world.bot)
    assert "وصلت كبسولة" not in ali.everything()
    at("2027-01-05 18:10")
    await scheduler.capsules(world.bot)
    await scheduler.capsules(world.bot)
    assert ali.everything().count("وصلت كبسولة") == 1


async def test_settings_and_forget_me(world, ali):
    await ali.press("set_edit_dream")
    await ali.say("طب *بغداد* <1>")
    assert (await user(10))["dream_college"] == "طب *بغداد* <1>"
    await ali.press("tog_tough")
    assert (await user(10))["tough_mode"] == 1
    await db.run("INSERT INTO student_tasks (user_id, task_text) VALUES (10, 'x')")
    await ali.press("forget_me")
    assert await user(10)
    await ali.tap("احذف كلشي")
    assert not await db.value("SELECT COUNT(*) FROM student_tasks")
    row = await user(10)
    assert row is None or (row["full_name"], row["dob"], row["is_registered"]) == (None, None, 0)


async def test_board_shows_only_who_agreed(world, ali):
    hidden = await world.phone(11).register("سارة أحمد علي", show=False)
    await db.run("UPDATE users SET total_points = 5 WHERE user_id = 10")
    await db.run("UPDATE users SET total_points = 9 WHERE user_id = 11")
    screen = await hidden.press("leaderboard")
    assert "علي حسين" in screen and "علي حسين كريم" not in screen and "سارة" not in screen
    for tab in ("leaderboard_week", "leaderboard_groups"):
        assert "🏆" in await ali.press(tab)


async def test_every_badge_has_a_rule(world, ali):
    await points.review(10)
    assert len(points.BADGES) == 48
    assert "من 48" in await ali.press("view_achievements_all")
    assert "حصادك" in await ali.press("view_weekly")


# ---------------------------------------------------------------- المساعد الذكي

@pytest.fixture
def smart(monkeypatch):
    asked = []

    async def answer(text, picture=None, history=None):
        asked.append((text, picture, list(history or [])))
        return smart_answers.pop(0) if smart_answers else "الجواب: **v = d / t** و x_1 < 5"

    smart_answers: list[str] = []
    object.__setattr__(config, "mistral_key", "k")
    monkeypatch.setattr(ai, "answer", answer)
    yield asked, smart_answers
    object.__setattr__(config, "mistral_key", "")


async def test_ai_keeps_the_thread_and_the_limit(world, ali, smart):
    asked, _ = smart
    store.set(ai_daily_limit=3)
    await ali.press("ai_chat")
    await ali.say("شنو السرعة؟")
    assert "<b>v = d / t</b>" in ali.screen
    await ali.say("اشرحها أبسط")
    assert asked[1][2][0]["content"] == "شنو السرعة؟"
    await ali.say(None, photo=[t.PhotoSize(file_id="pic", file_unique_id="u", width=9, height=9)], caption="حلها")
    assert asked[2][1] == b"JPEG"
    assert "باچر" in await ali.say("بعد سؤال")
    assert len(asked) == 3


@pytest.mark.parametrize("reply", ["**خط *غريب** _x", "```\ncode <b> & ```", "[a](http://x", "ا" * 9000, "<script>&nbsp;"])
async def test_ai_answer_always_arrives(world, ali, smart, reply):
    smart[1].append(reply)
    await ali.press("ai_chat")
    before = len(ali.messages)
    await ali.say("سؤال")
    assert len(ali.messages) > before


async def test_ai_failure_costs_nothing(world, ali, smart, monkeypatch):
    async def fail(*_):
        raise ai.AIError("المساعد واگع حالياً. وصل خبر للإدارة.", down=True)
    monkeypatch.setattr(ai, "answer", fail)
    await ali.press("ai_chat")
    assert "واگع" in await ali.say("سؤال")
    assert await ai.left(10) == ai.daily_limit()
    assert "المساعد" in world.phone(FOUNDER).everything()


# ---------------------------------------------------------------- الباقي

async def test_unexpected_messages_get_an_answer(world, ali):
    assert "ما فهمت" in await ali.say("هلو")
    await ali.press("set_edit_name")
    assert "كتابة" in await ali.say(None, sticker=t.Sticker(
        file_id="s", file_unique_id="s", type="regular", width=1, height=1, is_animated=False, is_video=False))
    await ali.press("some_old_button")
    assert "قديم" in ali.alerts[-1]


async def test_morning_and_scold_reach_the_right_people(world, ali, at):
    await db.run("INSERT INTO admin_dynamic_content (content_type, content_data) VALUES ('motivation', 'يلا <بطل>')")
    await db.run("INSERT INTO admin_dynamic_content (content_type, content_data) VALUES ('insult', 'وينك')")
    quiet = await world.phone(11).register("سارة أحمد علي")
    await quiet.press("tog_alert")
    await scheduler.morning(world.bot)
    assert "صباح الخير" in ali.everything() and "صباح الخير" not in quiet.everything()
    await ali.press("tog_tough")
    await db.run("UPDATE users SET last_active_date = ? WHERE user_id = 10", clock.day(-3))
    await scheduler.scold(world.bot)
    assert "وينك؟" in ali.everything() and "وينك؟" not in quiet.everything()


async def test_random_student_never_breaks_the_bot(world, ali):
    """300 ضغطة وكتابة عشوائية."""
    await add_quiz(3)
    rng = random.Random(6)
    words = ["هلو", "15", "علي حسين كريم", "<b>", "_*_", "01/01/2030", "/menu", "@ali_h", "ا" * 4000]
    for _ in range(300):
        choices = [b for m in ali.messages[-3:] for b in ali.buttons(m)
                   if b.callback_data and b.callback_data != "forget_me_yes"]
        if choices and rng.random() < 0.8:
            await ali.press(rng.choice(choices).callback_data)
        else:
            await ali.say(rng.choice(words))
    assert ali.messages
