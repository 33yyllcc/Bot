"""أدوات الدراسة: أخطائي، امتحان سريع، جدولي، هدف اليوم، حاسبة المعدل، بطاقات الحفظ، ومستواي."""

import json
import random

import pytest
from conftest import add_quiz

from bot import clock, decks, mistakes, plans, points, study
from bot.database import db
from bot.handlers.average import marks_in, needed
from bot.ui import lesson_in


@pytest.fixture(autouse=True)
def steady():
    random.seed(3)


async def solve(phone, right: bool, times: int = 1) -> None:
    """يجاوب أسئلة الامتحان الشغّال: صح أو غلط."""
    for _ in range(times):
        data = await db.value("SELECT data FROM fsm WHERE key LIKE ?", f"%{phone.id}%")
        answer = json.loads(data)
        place = answer["options"].index(answer["right"])
        choice = place if right else next(i for i in range(len(answer["options"])) if i != place)
        await phone.press(f"xa_{answer['sid']}_{answer['n']}_{choice}")
        await phone.press(f"xn_{answer['sid']}_{answer['n']}")


# ---------------------------------------------------------------- أخطائي وامتحان سريع

async def test_a_wrong_answer_comes_back_until_it_is_learned(world, ali, hands):
    hands.at("2026-12-22 18:00")
    await add_quiz(5)
    await ali.press("st_start_1")
    await ali.tap("يلا نبدي")
    await solve(ali, right=False, times=2)
    await solve(ali, right=True, times=3)
    result = ali.found("3 من 5")
    assert "انحفظت بـ 🧠 أخطائي" in result.text and "🧠 أخطائي (2)" in [b.text for b in ali.buttons(result)]
    await ali.press("mist_menu")
    assert "للمراجعة هسه: <b>سؤالين</b>" in ali.screen
    await ali.tap("راجع هسه")
    await solve(ali, right=True, times=2)
    assert "مراجعة أخطائي" in ali.found("2 من 2").text
    assert not await mistakes.due_count(10)  # ترجع بعد يومين
    await ali.press("mist_menu")
    assert "ماكو" in ali.screen and "مواعيدها جاية: 2" in ali.screen
    hands.at("2026-12-24 18:00")
    await ali.press("mist_go_all")
    await solve(ali, right=True)
    await solve(ali, right=False)  # غلط: يرجع من الأول
    hands.at("2026-12-31 18:00")
    before = (await db.one("SELECT * FROM users WHERE user_id = 10"))["total_points"]
    await ali.press("mist_go_all")
    await solve(ali, right=True, times=2)
    assert ali.found("صححت غلطة وحدة نهائياً")
    assert await db.value("SELECT COUNT(*) FROM mistakes") == 1
    assert (await db.one("SELECT * FROM users WHERE user_id = 10"))["total_points"] == before + 1
    await ali.press("mist_read")
    assert "أجوبتها الصحيحة" in ali.screen and "✅" in ali.screen


async def test_quick_exam_mixes_the_subject_and_has_a_daily_cap(world, ali):
    await add_quiz(8)
    await add_quiz(8, name="ثاني")
    await db.run("UPDATE exams.questions SET question_text = question_text || id")
    await ali.press("quick_menu")
    assert "10 أسئلة عشوائية" in ali.screen
    await ali.press("quick_go_all")
    assert "سؤال 1 من 10" in ali.screen
    start = (await db.one("SELECT * FROM users WHERE user_id = 10"))["total_points"]
    await solve(ali, right=True, times=10)
    result = ali.found("10 من 10")
    assert "+5 نقاط" in result.text and not any("تحدَّ" in b.text for b in ali.buttons(result))
    await ali.press("quick_go_all")
    await solve(ali, right=True, times=10)
    assert (await db.one("SELECT * FROM users WHERE user_id = 10"))["total_points"] == start + 5  # حد اليوم
    assert not await db.value("SELECT COUNT(*) FROM scores_history")  # ما ياخذ مكان «أول محاولة»
    await ali.press("quick_go_s99")
    assert "ماكو أسئلة" in ali.alerts[-1]
    # طلع بنص الامتحان ورجع
    await ali.press("quick_go_all")
    await ali.press("home")
    assert any("كمّل: امتحان سريع" in b.text for b in ali.buttons())
    await ali.tap("كمّل: امتحان سريع")
    assert "سؤال 1 من 10" in ali.screen


async def test_my_level_points_at_the_weak_topics(world, ali):
    await ali.press("view_level")
    assert "حل كم امتحان" in ali.screen
    for quiz, right in ((await add_quiz(4), 4), (await add_quiz(4, name="صعب <جداً>"), 1)):
        await ali.press(f"exam_go_{quiz}")
        await solve(ali, True, right)
        await solve(ali, False, 4 - right)
    await ali.press("view_level")
    assert "ركّز على هذني" in ali.screen and "1. صعب &lt;جداً&gt; · <b>25%</b>" in ali.screen
    assert "المعدل العام: <b>62%</b>" in ali.screen and "حليت <b>1</b> من امتحان واحد" in ali.screen
    assert "أسئلة تنتظر مراجعتك: <b>3</b>" in ali.screen and "أحسن نتيجة: <b>100%</b>" in ali.screen


# ---------------------------------------------------------------- جدولي

@pytest.mark.parametrize(("line", "expected"), [
    ("4 م كيمياء", ("16:00", "كيمياء")), ("8:30 فيزياء", ("20:30", "فيزياء")), ("٧:١٥ ص عربي", ("07:15", "عربي")),
    ("الساعة 5 كيمياء عضوية", ("17:00", "كيمياء عضوية")), ("21 رياضيات", ("21:00", "رياضيات")),
    ("4 محاضرة إسلامية", ("16:00", "محاضرة إسلامية")), ("1 بالليل مراجعة", ("01:00", "مراجعة")),
    ("12 أحياء", ("12:00", "أحياء")), ("كيمياء", None), ("25 كيمياء", None), ("8:75 كيمياء", None), ("8", None)])
def test_reads_a_lesson_line(line, expected):
    assert lesson_in(line) == expected


async def test_timetable_and_reminders(world, ali, hands):
    hands.at("2026-12-22 15:00")  # ثلاثاء
    await ali.press("plan_menu")
    assert "رتب أسبوعك" in ali.screen
    await ali.tap("ضيف دروس")
    await ali.tap("الثلاثاء")
    await ali.say("كلام")
    assert "اكتب الوقت" in ali.screen
    await ali.say("4 م كيمياء <عضوية>\n8:30 فيزياء\nشي ما مفهوم")
    assert "4:00 م  كيمياء &lt;عضوية&gt;" in ali.screen
    assert "انضاف درسين" in ali.screen and "ما فهمت: شي ما مفهوم" in ali.screen
    await ali.press("plan_day_all")
    await ali.say("2 م عربي")  # فات وقته اليوم
    await ali.press("plan_exam")
    await ali.say("كيمياء 25/12\nرياضيات 5-1")
    assert "الجمعة 25/12 (باقي 3 أيام)" in ali.screen and "الثلاثاء 5/1" in ali.screen
    await ali.press("home")
    assert "الجاي بجدولك: <b>كيمياء &lt;عضوية&gt;</b> 4:00 م" in ali.screen
    assert "امتحان كيمياء: <b>باقي 3 أيام</b>" in ali.screen
    await plans.tick(world.bot)
    await world.settle()
    assert "هسه وقت" not in ali.everything()
    hands.at("2026-12-22 16:00")
    for _ in range(2):
        await plans.tick(world.bot)
        await world.settle()
    assert ali.everything().count("هسه وقت: كيمياء") == 1
    hands.at("2026-12-23 14:03")  # البوت تأخر 3 دقايق
    await plans.tick(world.bot)
    await world.settle()
    assert "هسه وقت: عربي" in ali.screen
    hands.at("2026-12-22 17:00")
    await plans.exams_coming(world.bot)
    assert "باقي 3 أيام على امتحان <b>كيمياء</b>" in ali.screen
    hands.at("2026-12-24 17:00")
    await plans.exams_coming(world.bot)
    assert "باچر امتحانك: <b>كيمياء</b>" in ali.screen
    await ali.press("plan_del")
    rows = len(ali.buttons())
    await ali.tap("فيزياء")
    assert len(ali.buttons()) == rows - 1
    await ali.tap("امسح الجدول")
    await ali.tap("إي، امسح")
    assert "رتب أسبوعك" in ali.screen and not await db.value("SELECT COUNT(*) FROM lessons")


async def test_nobody_can_delete_the_timetable_of_another(world, ali):
    await db.run("INSERT INTO lessons (user_id, day, at, title) VALUES (11, 0, '10:00', 'x')")
    await ali.press("plan_rm_1")
    assert await db.value("SELECT COUNT(*) FROM lessons") == 1


# ---------------------------------------------------------------- هدف اليوم

async def test_day_goal(world, ali):
    await ali.press("goal_menu")
    await ali.tap("ساعة")
    await ali.press("home")
    assert "هدف اليوم: ▱▱▱▱▱▱▱▱▱▱ 0 من 60 دقيقة" in ali.screen
    await study.credit(10, 40)
    await points.celebrate(world.bot, 10)
    assert "كملت هدف اليوم" not in ali.everything()
    await study.credit(10, 25)
    before = (await db.one("SELECT * FROM users WHERE user_id = 10"))["total_points"]
    for _ in range(2):
        await points.celebrate(world.bot, 10)
    assert ali.everything().count("كملت هدف اليوم: ساعة وحدة دراسة") == 1
    assert (await db.one("SELECT * FROM users WHERE user_id = 10"))["total_points"] == before + points.GOAL_POINTS
    await ali.press("timer_menu")
    assert "✅ كملته" in ali.screen
    await ali.press("goal_set_7")  # رقم مو من الخيارات
    assert (await db.one("SELECT * FROM users WHERE user_id = 10"))["day_goal"] == 60
    await ali.press("goal_set_0")
    await ali.press("home")
    assert "هدف اليوم" not in ali.screen


# ---------------------------------------------------------------- حاسبة المعدل

@pytest.mark.parametrize(("text", "expected"), [
    ("90 85 77", [90, 85, 77]), ("٩٠ ، ٨٥.٥", [90, 85.5]), ("كيمياء 90\nفيزياء 80", [90, 80]), ("101", None), ("هلو", None),
    ("1 " * 13, None)])
def test_reads_marks(text, expected):
    assert marks_in(text) == expected


async def test_average(world, ali):
    assert needed([90, 90], 3)[0] == (90, 90) and needed([100, 100], 3)[0] == (99, 97)
    await ali.press("avg_menu")
    await ali.say("90 80 100 70 60 95 45")
    assert "معدلك: 77.14" in ali.screen and "540 من 700" in ali.screen and "مادة وحدة تحت الـ 50" in ali.screen
    await ali.tap("احسب من جديد")
    await ali.tap("8 مواد")
    await ali.say("90 90 90 90")
    assert "معدلك لحد هسه: 90" in ali.screen and "باقيلك 4 مواد من 8" in ali.screen
    assert "<b>95</b> ← لازم معدلهن 100" in ali.screen and "أعلى معدل تگدر توصله: 95" in ali.screen
    await ali.press("avg_menu")
    await ali.say("مية")
    assert "من 0 إلى 100" in ali.screen


# ---------------------------------------------------------------- بطاقات الحفظ

def test_reads_cards():
    assert decks.cards_in("apple = تفاحة\nسطر بدون علامة\n x=1=2 ") == [("apple", "تفاحة"), ("x", "1=2")]
    assert decks.cards_in("عرف المول\nكمية من المادة\nتحتوي عدد أفوگادرو") == [
        ("عرف المول", "كمية من المادة\nتحتوي عدد أفوگادرو")]
    assert decks.cards_in("كلمة وحدة") == [] and decks.cards_in("= جواب") == []


async def test_cards_from_making_to_knowing(world, ali, hands):
    hands.at("2026-12-22 18:00")
    await ali.press("cards_menu")
    await ali.tap("مجموعة جديدة")
    await ali.say("إنكليزي <1>")
    await ali.say("ما مفهوم")
    assert "ما فهمتها" in ali.screen
    await ali.say("apple = تفاحة\nbook = كتاب <ضخم>")
    assert "انضاف بطاقتين" in ali.screen and "للمراجعة اليوم: <b>بطاقتين</b>" in ali.screen
    await ali.press("home")
    assert any("بطاقات الحفظ (2)" in b.text for b in ali.buttons())
    await ali.press("cards_go_1")
    assert "❓ <b>apple</b>" in ali.screen and "تفاحة" not in ali.screen
    await ali.tap("اقلب")
    assert "تفاحة" in ali.screen
    await ali.tap("نسيتها")
    assert "book" in ali.screen  # المنسية ترجع بعد الباقي
    await ali.tap("اقلب")
    await ali.tap("عرفتها")
    assert "بعد يوم واحد" in ali.alerts[-1] and "apple" in ali.screen
    await ali.tap("اقلب")
    await ali.tap("عرفتها")
    assert "خلصت بطاقات اليوم" in ali.screen
    for _ in range(2):  # تصعد لحد ما تثبت
        await ali.press("cards_all_1")
        for _ in range(2):
            await ali.tap("اقلب")
            await ali.tap("عرفتها")
    await ali.press("cards_deck_1")
    assert "ثابتة بذاكرتك: 2" in ali.screen
    # صديقه ياخذها من الرابط
    url = next(b.url for b in ali.buttons() if b.url)
    code = url.split("f_")[1][:8]
    sara = await world.phone(11, "Sara").register("سارة أحمد علي")
    await sara.say(f"/start f_{code}")
    assert "علي حسين</b> ينطيك مجموعة «<b>إنكليزي &lt;1&gt;</b>»: بطاقتين" in sara.screen
    await sara.tap("ضيفها عندي")
    assert "انضاف بطاقتين لبطاقاتك" in sara.screen
    await sara.press(f"cards_take_{code}")
    assert "عندك إياها" in sara.screen and await db.value("SELECT COUNT(*) FROM decks WHERE user_id = 11") == 1
    # محد يلمس بطاقات غيره
    await sara.press("cards_rm_1_0")
    await sara.press("cards_drop_1_yes")
    await sara.press("cards_yes_1_1")
    assert await db.value("SELECT COUNT(*) FROM cards WHERE deck_id = 1") == 2
    await ali.press("cards_list_1_0")
    await ali.tap("1")
    assert await db.value("SELECT COUNT(*) FROM cards WHERE deck_id = 1") == 1
    await ali.press("cards_drop_1")
    await ali.tap("إي، احذفها")
    assert not await db.value("SELECT COUNT(*) FROM decks WHERE user_id = 10")


async def test_a_new_friend_comes_from_the_cards_link(world, ali):
    await db.run("INSERT INTO decks (user_id, name, code) VALUES (10, 'كيمياء', 'ABCDEFGH')")
    await db.run("INSERT INTO cards (deck_id, front, back, due) VALUES (1, 'س', 'ج', ?)", clock.day())
    omar = world.phone(12, "Omar")
    await omar.say("/start f_ABCDEFGH")
    await omar.register("عمر خالد حسن")
    assert "ينطيك مجموعة" in omar.everything()
    assert (await db.one("SELECT * FROM users WHERE user_id = 12"))["invited_by"] == 10


async def test_forget_me_takes_the_tools_too(world, ali):
    await db.run("INSERT INTO decks (user_id, name, code) VALUES (10, 'كيمياء', 'ABCDEFGH')")
    await db.run("INSERT INTO cards (deck_id, front, back, due) VALUES (1, 'س', 'ج', '2026-01-01')")
    await db.run("INSERT INTO lessons (user_id, day, at, title) VALUES (10, 0, '10:00', 'x')")
    await db.run("INSERT INTO mistakes (user_id, question_id, due) VALUES (10, 1, '2026-01-01')")
    await ali.press("forget_me_yes")
    for table in ("decks", "cards", "lessons", "mistakes"):
        assert not await db.value(f"SELECT COUNT(*) FROM {table}"), table
