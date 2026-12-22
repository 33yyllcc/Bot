"""خطة المادة: مواضيعها تتوزع على الأيام، وكل يوم يأشر اللي خلصه."""

from datetime import date, timedelta

import pytest
from conftest import add_quiz

from bot import plans, syllabus
from bot.database import db


@pytest.mark.parametrize(("units", "days"), [(1, 1), (46, 12), (5, 30), (10, 10), (200, 3), (7, 100)])
def test_every_topic_gets_a_day_before_the_exam(units, days):
    start = date(2026, 12, 23)
    exam = start + timedelta(days=days)
    spread = [date.fromisoformat(day) for day in syllabus.spread(units, start, exam)]
    assert len(spread) == units and spread == sorted(spread) and spread[0] >= start
    last = exam - timedelta(days=syllabus.review_days(days) + 1)
    assert spread[-1] == max(last, start)  # آخر موضوع يخلص وتبقى أيام المراجعة
    a_day = [spread.count(day) for day in set(spread)]
    assert max(a_day) - min(a_day) <= 1  # بالتساوي


@pytest.mark.parametrize(("text", "expected"), [
    ("3/1", date(2027, 1, 3)), ("٣-١", date(2027, 1, 3)), ("25/12", date(2026, 12, 25)), ("3/1/2027", date(2027, 1, 3)),
    ("3/1/2020", None), ("40/1", None), ("هلو", None), ("30/2", None)])
def test_reads_a_day(hands, text, expected):
    hands.at("2026-12-22 18:00")
    assert plans.day_in(text) == expected


@pytest.fixture
async def book(world, ali, hands):
    """الكيمياء: الفصل 1 بيه موضوعين (الأول إله امتحان)، والفصل 2 بدون مواضيع، والفصل 3 بيه 3."""
    hands.at("2026-12-22 15:00")
    await add_quiz(3)
    await db.run("UPDATE exams.subjects SET name = 'الكيمياء'")
    await db.run("UPDATE exams.chapters SET name = 'الفصل الأول: الثرموداينمك'")
    await db.run("UPDATE exams.topics SET name = 'الإنثالبي <1>'")
    await db.run("INSERT INTO exams.topics (chapter_id, name) VALUES (1, 'قانون هس')")
    for number, topics in ((2, 0), (3, 3)):
        await db.run("INSERT INTO exams.chapters (subject_id, name) VALUES (1, ?)", f"الفصل {number}")
        for topic in range(topics):
            await db.run("INSERT INTO exams.topics (chapter_id, name) VALUES (?, ?)", number, f"موضوع {topic}")
    return ali


async def test_a_plan_from_the_library(world, book, hands):
    await book.press("plan_menu")
    await book.tap("قسّملي مادة")
    assert "أوزعلك مواضيعها" in book.screen
    await book.tap("الكيمياء")
    assert "6 مواضيع" in book.screen and "شوكت الامتحان" in book.screen
    await book.say("22/12")
    assert "تاريخ جاي" in book.screen
    await book.say("29/12")  # بعد 7 أيام: 6 دراسة ويوم مراجعة
    assert "خطة الكيمياء" in book.screen and "0 من 6 مواضيع" in book.screen and "باقي 7 أيام" in book.screen
    assert "عليك اليوم" in book.screen and "1. الفصل الأول: الإنثالبي &lt;1&gt;" in book.screen
    assert "✍️ امتحانه" in [b.text for b in book.buttons()]
    await book.press("home")
    assert "خطتك اليوم: <b>موضوع واحد</b> (الكيمياء)" in book.screen
    assert "امتحان الكيمياء: <b>باقي 7 أيام</b>" in book.screen  # انضاف لامتحاناته
    await book.press("syl_see_1")
    await book.tap("خلصته")
    assert "خلصت شغل اليوم" in book.screen and "1. الفصل الأول: قانون هس" in book.screen
    # يومين غياب: يتأخر، والباقي يتوزع من جديد
    hands.at("2026-12-25 15:00")
    await syllabus.remind(world.bot)
    assert "خطتك لليوم" in book.screen and "3 مواضيع" in book.screen
    await book.tap("افتح خطتي")
    await book.press("syl_see_1")
    assert "متأخر موضوعين" in book.screen and [b.text for b in book.buttons()][:3] == ["✅ خلصت 1", "✅ خلصت 2", "✅ خلصت 3"]
    await book.tap("وزّعها من جديد")
    assert "متأخر" not in book.screen and "توزعت من اليوم" in book.screen
    days = [row["day"] for row in await db.all("SELECT day FROM syllabus_units WHERE done = 0 ORDER BY id")]
    assert days[0] == "2026-12-25" and days[-1] == "2026-12-27"
    # القائمة الكاملة: يأشر ويرجّع
    await book.tap("الخطة كاملة")
    assert "✅ <b>1.</b> الفصل الأول: الإنثالبي" in book.screen
    for number in range(2, 7):
        await book.press(f"syl_all_1_0_{number}")
    await book.press("syl_all_1_0_6")
    assert await db.value("SELECT SUM(done) FROM syllabus_units") == 5
    await book.press("syl_ok_1_6")
    assert "خلصت المادة كلها" in book.found("المادة كلها").text and "المخطِّط" in book.everything()
    await book.press("home")
    assert "خطتك" not in book.screen
    await syllabus.remind(world.bot)
    assert "خطتك لليوم" not in book.screen


async def test_a_plan_of_his_own(world, book, hands):
    await book.press("syl_own")
    await book.say("التاريخ")
    assert "عدد الفصول" in book.screen
    await book.say("التاريخ 12 فصل")
    assert "12 موضوع" in book.screen
    await book.press("syl_day_2026-01-01")
    assert "يوم جاي" in book.alerts[-1]
    await book.tap("بعد 30 يوم")
    assert "ادرس هسه</b> (لحد الخميس 24/12):\n1. الفصل الأول" in book.screen  # 12 فصل بـ 26 يوم: يومين لكل واحد
    await book.tap("خلصته")
    assert "خلصت شغل اليوم!</b> الجاي (لحد السبت 26/12):\n1. الفصل الثاني" in book.screen
    assert "وآخر 4 أيام قبل الامتحان للمراجعة" in book.screen
    assert await db.value("SELECT name FROM syllabus_units ORDER BY id DESC LIMIT 1") == "الفصل 12"
    await book.press("syl_menu")
    assert "خطة المواد" in book.screen and "التاريخ" in book.screen
    await book.press("syl_drop_1")
    await book.tap("إي، احذفها")
    assert not await db.value("SELECT COUNT(*) FROM syllabus_units")


async def test_plans_are_private_and_go_with_him(world, book):
    await book.press("syl_pick_s1")
    await book.tap("بعد 14 يوم")
    sara = await world.phone(11, "Sara").register("سارة أحمد علي")
    for data in ("syl_ok_1_1", "syl_all_1_0_1", "syl_drop_1_yes", "syl_again_1", "syl_see_1"):
        await sara.press(data)
    assert await db.value("SELECT COUNT(*) FROM syllabus_units WHERE done = 0") == 6
    await book.press("forget_me_yes")
    for table in ("syllabuses", "syllabus_units"):
        assert not await db.value(f"SELECT COUNT(*) FROM {table}"), table


async def test_old_plans_are_tidied(world, book, hands):
    await book.press("syl_pick_s1")
    await book.tap("بعد 14 يوم")
    hands.at("2027-02-10 04:00")
    await syllabus.tidy()
    assert not await db.value("SELECT COUNT(*) FROM syllabus_units")
