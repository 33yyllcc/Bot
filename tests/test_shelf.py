"""رف المحاضرات: الأدمن يبنيه بيده، يزيد ويقلل ويرتب ويمسح، وبدون ما يلمس الامتحانات."""

import pytest
from conftest import add_quiz

from bot import library, migrate, shelf
from bot.database import db
from bot.handlers.admin.lectures import chapters_in, numbers_in


@pytest.fixture
async def admin(world):
    return await world.staff(20)


async def titles(folder: int) -> list[str]:
    return [row["title"] for row in await shelf.lectures(folder)]


async def names(parent: int) -> list[str]:
    return [row["name"] for row in await shelf.folders(parent)]


async def chemistry(admin) -> None:
    """الكيمياء (1) بيها فصلين (2، 3)، والأول بي 31 محاضرة."""
    await admin.press("admin_panel")
    await admin.tap("📚 المحاضرات")
    await admin.tap("أضف مادة")
    await admin.say("الكيمياء")
    await admin.tap("أضف فصل")
    await admin.say("٢")
    await admin.tap("الفصل الأول")
    await admin.tap("أضف أزرار محاضرات")
    await admin.say("٣١")


def test_reads_what_the_admin_types():
    assert shelf.wanted("٣١") == (31, "المحاضرة") and shelf.wanted("5 درس") == (5, "درس")
    assert shelf.wanted("مقدمة\n\n 31 ") == ["مقدمة", "31"] and shelf.wanted(" ") is None
    assert shelf.wanted("شرح 5") == ["شرح 5"]
    assert numbers_in("٣٢-٣٤ و 3، 7") == {32, 33, 34, 3, 7} and numbers_in("9 - 7") == {7, 8, 9} and not numbers_in("كلام")
    assert chapters_in("3") == ["الفصل الأول", "الفصل الثاني", "الفصل الثالث"] and chapters_in("أ\nب") == ["أ", "ب"]
    assert chapters_in("13")[-1] == "الفصل 13"


async def test_build_it_by_hand(world, admin, ali):
    await ali.press("lectures_menu")
    assert "ما نزلت محاضرات" in ali.screen
    await chemistry(admin)
    assert "انضافت 31 محاضرة" in admin.screen and "31 فارغة" in admin.screen
    assert await titles(2) == [f"المحاضرة {n}" for n in range(1, 32)] and await names(1) == ["الفصل الأول", "الفصل الثاني"]
    # الطالب يشوف اللي بي أزرار بس
    await ali.press("lectures_menu")
    await ali.tap("الكيمياء")
    assert [b.text for b in ali.buttons() if "📑" in b.text] == ["📑 الفصل الأول"]
    await ali.tap("الفصل الأول")
    assert [b.text for b in ali.buttons()][:31] == [f"🕓 المحاضرة {n}" for n in range(1, 32)]
    await ali.tap("المحاضرة 31")
    assert "بعدها ما نزلت" in ali.alerts[-1]
    # يزيد: يكمل على آخر رقم، أو كلمة ثانية، أو أسماء
    await admin.tap("أضف أزرار محاضرات")
    await admin.say("2")
    await admin.tap("أضف أزرار محاضرات")
    await admin.say("2 ملخص")
    await admin.tap("أضف أزرار محاضرات")
    await admin.say("مراجعة <مركزة>\nأسئلة وزارية")
    assert (await titles(2))[31:] == ["المحاضرة 32", "المحاضرة 33", "ملخص 1", "ملخص 2", "مراجعة <مركزة>", "أسئلة وزارية"]
    assert "انضافت محاضرتين" in admin.screen


@pytest.mark.parametrize("text", ["0", "200", "9999"])
async def test_too_many_buttons_are_refused(world, admin, text):
    await chemistry(admin)
    await admin.tap("أضف أزرار محاضرات")
    await admin.say(text)
    assert "من 1 إلى 49" in admin.screen and len(await titles(2)) == 31
    await admin.say("49")  # بعده ينتظر الرقم
    assert len(await titles(2)) == 80 and len(admin.buttons()) <= 100
    await admin.tap("أضف أزرار محاضرات")
    await admin.say("1")
    assert "لحد 80" in admin.screen and len(await titles(2)) == 80


async def test_less_buttons(world, admin):
    await chemistry(admin)
    await admin.tap("امسح محاضرات")
    await admin.say("29-31 و 2")
    assert "المحددة: <b>4</b> من 31" in admin.screen
    await admin.tap("✅ المحاضرة 2")  # رجع عنها
    await admin.tap("المحاضرة 5")
    await admin.tap("🗑 امسح (4)")
    assert "كلها فارغة" in admin.screen
    await admin.tap("إي")
    assert "انمسحت 4 محاضرات" in admin.screen
    left = await titles(2)
    assert len(left) == 27 and "المحاضرة 5" not in left and "المحاضرة 2" in left and "المحاضرة 31" not in left
    # يرقمها من جديد بعد ما صار نقص بالنص
    await admin.tap("الترتيب")
    await admin.tap("رقّم المحاضرات من جديد")
    assert await titles(2) == [f"المحاضرة {n}" for n in range(1, 28)]
    # الكل بضغطة
    await admin.press("sh_sel_2")
    await admin.tap("الكل")
    await admin.tap("امسح (27)")
    await admin.tap("إي")
    assert await titles(2) == [] and "فارغ" in admin.screen


async def test_order_and_names(world, admin, ali):
    await chemistry(admin)
    await admin.press("sh_ord_1")
    await admin.tap("الفصل الثاني")
    await admin.tap("قبل الفصل الأول")
    assert await names(1) == ["الفصل الثاني", "الفصل الأول"]
    await admin.press("so_l2")
    await admin.tap("خليه الأخير")
    assert (await titles(2))[:2] == ["المحاضرة 1", "المحاضرة 3"] and (await titles(2))[-1] == "المحاضرة 2"
    await admin.press("so_l2_3")
    assert (await titles(2))[:3] == ["المحاضرة 1", "المحاضرة 2", "المحاضرة 3"]
    await admin.press("sh_num_2")
    await admin.say("1")
    assert (await titles(2))[-1] == "المحاضرة 32"  # الجديد بالأخير حتى بعد الترتيب
    await admin.press("lm_1")
    await admin.tap("الاسم")
    await admin.say("مقدمة <1>")
    assert "مقدمة &lt;1&gt;" in admin.screen
    await admin.press("sh_2")
    await admin.tap("الاسم")
    await admin.say("الثرموداينمك")
    await ali.press("lp_2")
    assert "الكيمياء ← الثرموداينمك" in ali.screen and "🕓 مقدمة <1>" in [b.text for b in ali.buttons()]


async def test_teacher_of_a_subject(world, admin, ali):
    await chemistry(admin)
    assert not any("الأستاذ" in b.text for b in admin.buttons())  # للمادة بس، مو للفصل
    await admin.press("sh_1")
    await admin.tap("أضف اسم الأستاذ")
    await admin.say("الأستاذ علي <حسين>")
    assert "انحفظ" in admin.screen and "👨‍🏫 الأستاذ علي &lt;حسين&gt;" in admin.screen
    await ali.press("lp_1")
    assert "📘 الكيمياء\n👨‍🏫 <b>الأستاذ علي &lt;حسين&gt;</b>" in ali.screen
    await ali.tap("الفصل الأول")
    assert "الأستاذ علي" in ali.screen
    await admin.tap("غيّر اسم الأستاذ")
    assert "الحالي" in admin.screen
    await admin.say("ست زينب")
    await ali.press("lp_1")
    assert "ست زينب" in ali.screen and "علي" not in ali.screen
    await admin.tap("غيّر اسم الأستاذ")
    await admin.tap("امسح الاسم")
    await ali.press("lp_1")
    assert "👨‍🏫" not in admin.screen and "👨‍🏫" not in ali.screen
    await admin.press("sh_teacher_99")
    await ali.press("sh_teacher_1")
    assert "منو أستاذ" not in ali.everything()


async def test_fill_one_after_another(world, admin, ali):
    await chemistry(admin)
    await admin.tap("المحاضرة 1")
    await admin.tap("حط المحتوى")
    await admin.send("document", "PDF1", name="a.pdf")
    await admin.send("video", "VID1")
    await world.settle()
    assert "📄 🎬" in admin.screen
    await admin.tap("شيل آخر ملف")
    assert "🎬" not in admin.screen
    await admin.tap("التالية: المحاضرة 2")
    await admin.send("document", "PDF2", name="b.pdf")
    await world.settle()
    await admin.tap("خلصت")
    assert "2 بيها محتوى، و29 فارغة" in admin.screen
    assert [tuple(row) for row in await db.all("SELECT lecture_id, file_id FROM lecture_files ORDER BY id")] == [
        (1, "PDF1"), (2, "PDF2")]
    await ali.press("lp_2")
    assert [b.text for b in ali.buttons()][:3] == ["📄 المحاضرة 1", "📄 المحاضرة 2", "🕓 المحاضرة 3"]
    await ali.tap("المحاضرة 2")
    assert "👆 <b>المحاضرة 2</b>" in ali.screen
    await admin.press("lm_1")
    await admin.tap("فرّغها")
    await admin.tap("إي، فرّغها")
    assert "بعدها فارغة" in admin.screen and len(await titles(2)) == 31
    # ملف يندز مباشرة: يختار الزر اللي يدخل بيه
    await admin.send("document", "PDF3", name="c.pdf")
    await world.settle()
    await admin.tap("أحفظها محاضرة")
    await admin.tap("الكيمياء")
    await admin.tap("الفصل الأول")
    assert not any(b.text[2:] == "المحاضرة 2" for b in admin.buttons())  # المعبية ما تطلع
    await admin.tap("المحاضرة 3")
    await world.settle()
    assert await db.value("SELECT file_id FROM lecture_files WHERE lecture_id = 3") == "PDF3"
    await admin.tap("خلصت")
    await admin.send("document", "PDF4", name="ملزمة.pdf")
    await world.settle()
    await admin.tap("أحفظها محاضرة")
    await admin.tap("نفس المكان")
    await admin.tap("محاضرة جديدة هنا")
    await world.settle()
    assert (await titles(2))[-1] == "ملزمة"


async def test_wiping_lectures_keeps_the_exams(world, admin, ali):
    await db.run("INSERT INTO exams.subjects (name) VALUES ('الكيمياء')")
    await db.run("INSERT INTO exams.chapters (subject_id, name) VALUES (1, 'الفصل الأول: الثرموداينمك')")
    quiz = await add_quiz(3)
    await db.run("UPDATE exams.quizzes SET subject_id = NULL, chapter_id = 1, topic_id = NULL WHERE id = ?", quiz)
    await chemistry(admin)
    await admin.press("lm_fill_1")
    await admin.send("document", "PDF1", name="a.pdf")
    await world.settle()
    await ali.press("lec_1")
    await ali.tap("اختبر نفسك")  # الفصل المقابل بالامتحانات، حتى لو اسمه أطول
    assert "<b>الامتحانات</b>" in ali.screen and "الثرموداينمك" in ali.screen
    await admin.press("sh_del_2")
    assert "31 محاضرة" in admin.screen and "منها 1 بيها محتوى" in admin.screen
    await admin.tap("لا")
    await admin.press("sh_0")
    await admin.tap("امسح كل المحاضرات")
    await admin.tap("إي، امسح")
    assert "بعدها فارغة" in admin.screen
    for table in ("shelves", "lectures", "lecture_files"):
        assert not await db.value(f"SELECT COUNT(*) FROM {table}"), table
    assert await db.value("SELECT COUNT(*) FROM questions") == 3 and await names(0) == []
    await ali.press("lp_2")  # زر قديم بعد المسح
    assert "ما نزلت محاضرات" in ali.screen
    for data in ("sh_2", "lm_1", "sh_num_2", "sh_del_2", "so_l1", "so_f2_1", "sh_wipe_2", "lm_fill_1", "sh_up_2",
                 "sh_sel_2"):
        await admin.press(data)


async def test_old_lectures_move_to_the_shelf(world, admin, ali):
    """محاضرات النسخ السابقة جانت داخل مواد الامتحانات: تنتقل بأسمائها وملفاتها، ومرة وحدة."""
    subject = await library.add_child("", "الفيزياء")
    chapter = await library.add_child(subject, "المتسعات")
    topic = await library.add_child(chapter, "الربط")
    for column, code, title in (("chapter_id", chapter, "أ"), ("topic_id", topic, "ب"), ("subject_id", subject, "ج")):
        one = (await db.run(f"INSERT INTO exams.lectures ({column}, title) VALUES (?, ?)", int(code[1:]), title)).id
        await db.run("INSERT INTO exams.lecture_files (lecture_id, msg_type, file_id) VALUES (?, 'document', 'F')", one)
    for _ in range(2):
        await migrate.migrate()
    moved = await db.all("SELECT shelf_id FROM lectures ORDER BY id")
    assert [await shelf.path_text(row["shelf_id"]) for row in moved] == [
        "الفيزياء ← المتسعات", "الفيزياء ← المتسعات ← الربط", "الفيزياء"]
    assert await db.value("SELECT COUNT(*) FROM shelves") == 3 and await db.value("SELECT COUNT(*) FROM lecture_files") == 3
    await ali.press("lp_c1")  # زر برسالة قبل التحديث
    await ali.tap("الفيزياء")
    await ali.tap("المتسعات")
    await ali.tap("الربط")
    await ali.tap("ب")
    assert "👆 <b>ب</b>" in ali.screen


async def test_only_staff(world, ali):
    await db.run("INSERT INTO exams.shelves (parent_id, name) VALUES (0, 'x')")
    for data in ("sh_0", "sh_wipe_0", "sh_del_1", "sh_add_0"):
        await ali.press(data)
    assert await names(0) == ["x"] and "امسح" not in ali.everything()
