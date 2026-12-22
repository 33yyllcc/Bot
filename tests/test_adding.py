"""إضافة المحتوى مثل ما يسويها أدمن مستعجل: ملفات، أسئلة بكل الأشكال، وبدون قوائم."""

import base64
import io
import json

import pypdfium2
import pytest
from aiogram import types as t
from conftest import FOUNDER, add_quiz
from PIL import Image

from bot import ai, library
from bot.config import config
from bot.database import db
from bot.middlewares import Pace


@pytest.fixture
async def admin(world):
    return await world.staff(20)


@pytest.fixture
def reader(monkeypatch):
    """المساعد الذكي مفعّل، وأجوبته من هنا."""
    said: list = []
    asked: list = []

    async def post(code, model, path, body, seconds):
        asked.append(body)
        answer = said.pop(0)
        return {"choices": [{"message": {"content": answer if isinstance(answer, str) else json.dumps(answer)}}]}

    monkeypatch.setitem(config.ai_keys, "openrouter", "k")
    monkeypatch.setattr(ai, "_post", post)
    return said, asked


def picture(side: int = 40) -> bytes:
    out = io.BytesIO()
    Image.new("RGBA", (side, side)).save(out, "PNG")
    return out.getvalue()


def paper(pages: int) -> bytes:
    document = pypdfium2.PdfDocument.new()
    for _ in range(pages):
        document.new_page(200, 300)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


async def rows(table: str) -> list[dict]:
    return [dict(row) for row in await db.all(f"SELECT * FROM {table} ORDER BY id")]


async def chapter(admin) -> str:
    """مادة وفصول بثلاث ضغطات."""
    await admin.press("admin_panel")
    await admin.tap("أضف محاضرات")
    await admin.tap("العلمي")
    await admin.tap("الفيزياء")
    await admin.tap("⚡ 4")
    await admin.tap("الفصل الثاني")
    return (await db.value("SELECT last_place FROM users WHERE user_id = ?", admin.id))


# ---------------------------------------------------------------- المحاضرات

async def test_from_nothing_to_a_lecture(world, admin, ali):
    code = await chapter(admin)
    assert (await library.place(code)).path == "الفيزياء ← الفصل الثاني"
    assert len(await rows("subjects")) == 7 and len(await rows("chapters")) == 4
    await admin.send("document", "PDF1", name="الحركة_الخطية.pdf")
    await admin.send("video", "VID", caption="شرح القوة\nالجزء الأول")
    await admin.send("voice", "VOI")
    await world.settle()
    assert [row["title"] for row in await rows("lectures")] == ["الحركة الخطية", "شرح القوة", "محاضرة 3"]
    assert sum("انحفظت" in (m.text or "") for m in admin.messages) == 1  # رسالة حالة وحدة مو ثلاثة
    await admin.tap("خلصت")
    assert "3 محاضرات" in admin.screen

    await ali.press("exams_menu")
    assert [b.text for b in ali.buttons() if "📘" in b.text] == ["📘 الفيزياء"]  # المواد الفارغة ما تبين للطالب
    await ali.tap("الفيزياء")
    assert [b.text for b in ali.buttons() if "📑" in b.text] == ["📑 الفصل الثاني"]
    await ali.tap("الفصل الثاني")
    calls = len(world.tg.calls)
    await ali.tap("الحركة الخطية")
    assert "SendDocument" in [type(call).__name__ for call in world.tg.calls[calls:]]
    await ali.tap("رجوع")
    assert any(b.text.startswith("☑️ الحركة") for b in ali.buttons())


async def test_photos_in_a_row_are_one_lecture(world, admin, ali):
    await chapter(admin)
    for number in range(12):
        await admin.send("photo", f"P{number}")
    await world.settle()
    assert len(await rows("lectures")) == 1 and len(await rows("lecture_files")) == 12
    await admin.tap("غيّر الاسم")
    await admin.say("ملزمة الحركة")
    await admin.tap("خلصت")
    calls = len(world.tg.calls)
    await ali.press("lec_1")
    albums = [len(call.media) for call in world.tg.calls[calls:] if type(call).__name__ == "SendMediaGroup"]
    assert albums == [10, 2] and "ملزمة الحركة" in ali.screen


async def test_merge_and_undo(world, admin):
    await chapter(admin)
    await admin.send("document", "A", name="أول.pdf")
    await admin.send("video", "B")
    await world.settle()
    await admin.tap("محاضرة وحدة")
    assert [row["title"] for row in await rows("lectures")] == ["أول"] and len(await rows("lecture_files")) == 2
    await admin.tap("احذف الأخيرة")
    assert await rows("lectures") == [] and await rows("lecture_files") == []


# ---------------------------------------------------------------- الأسئلة

async def open_questions(admin) -> None:
    await chapter(admin)
    await admin.tap("إلغاء")
    await admin.tap("أضف أسئلة")
    await admin.tap("نفس المكان")


async def test_plain_question_asks_only_for_the_right_answer(world, admin, ali):
    await open_questions(admin)
    await admin.say("ما وحدة قياس القوة؟\nجول\nنيوتن\nواط")
    await world.settle()
    assert "شنو الجواب الصح" in admin.screen
    await admin.tap("نيوتن")
    question = (await rows("questions"))[0]
    assert (question["correct_answer"], question["wrong1"], question["wrong3"]) == ("نيوتن", "جول", None)
    assert (await rows("quizzes"))[0]["name"] == "امتحان الفصل الثاني"
    await admin.tap("خلصت")
    assert "سؤال واحد" in admin.screen
    await ali.press("exam_go_1")
    assert "وحدة قياس القوة" in ali.screen


async def test_many_ready_questions_are_saved_at_once(world, admin):
    await open_questions(admin)
    await admin.say("1- أول؟\nأ) نعم ✅\nب) لا\n2- ثاني؟\nأ) نعم\nب) لا\nالجواب: ب\n"
                    "3- خمس خيارات؟\n- 1 1\n- 2\n- 3\n- 4\n- 5")
    await admin.quiz("ثالث؟", ["أ", "ب"], 1, "لأن ب")
    await world.settle()
    saved = await rows("questions")
    assert [(q["question_text"], q["correct_answer"], q["why"]) for q in saved] == [
        ("أول؟", "نعم", None), ("ثاني؟", "لا", None), ("ثالث؟", "ب", "لأن ب")]
    assert "4 خيارات" in admin.everything()
    await admin.tap("احذفه")
    assert len(await rows("questions")) == 2


async def test_forwarded_quizzes_wait_in_a_line(world, admin):
    await open_questions(admin)
    for number in range(3):
        await admin.quiz(f"س {number}؟", ["أول", "ثاني"], None)
    await world.settle()
    first = admin.messages[-1]
    assert "باقي 3" in admin.screen and "س 0" in admin.screen
    await admin.tap("ثاني")
    await admin.press(next(b for b in admin.buttons(first) if b.text == "أول").callback_data, first)  # زر سؤال راح
    assert len(await rows("questions")) == 1
    await admin.tap("اتركه")
    await admin.tap("أول")
    assert [q["question_text"] for q in await rows("questions")] == ["س 0؟", "س 2؟"]


async def test_true_or_false_and_late_options(world, admin):
    await open_questions(admin)
    await admin.say("بغداد عاصمة العراق")
    await world.settle()
    await admin.tap("✅ صح")
    await admin.say("كم ضلع للمثلث؟")
    await world.settle()
    await admin.say("3\n4\n5")
    await world.settle()
    await admin.tap("3")
    assert [(q["correct_answer"], q["wrong1"]) for q in await rows("questions")] == [("صح", "خطأ"), ("3", "4")]


async def test_fix_a_misread_question(world, admin):
    await open_questions(admin)
    await admin.say("سيارة كتلتها 10\nما قوتها؟\n5\n5")
    await world.settle()
    assert "متشابهين" in admin.everything()
    await admin.say("سؤال غلط؟\nأول\nثاني")
    await world.settle()
    await admin.tap("عدّله")
    assert "<code>سؤال غلط؟" in admin.screen
    await admin.say("سؤال مضبوط؟\n- أول\n* ثاني")
    await world.settle()
    assert (await rows("questions"))[0]["correct_answer"] == "ثاني"


async def test_picture_with_words_is_a_question_with_a_drawing(world, admin, ali):
    await open_questions(admin)
    await admin.send("photo", "DRAW", caption="شنو قيمة س؟\n5 *\n6")
    await world.settle()
    question = (await rows("questions"))[0]
    assert (question["photo"], question["correct_answer"]) == ("DRAW", "5")
    await db.run("UPDATE exams.questions SET why = 'لأن < 6'")
    await ali.press("exam_go_1")
    assert ali.messages[-1].caption and "شنو قيمة س" in ali.screen
    await ali.tap("5")
    assert ali.messages[-1].caption and "💡 لأن &lt; 6" in ali.screen  # الرسمة تبقى ويه الجواب
    await ali.tap("شوف نتيجتك")
    assert "1 من 1" in ali.everything()


# ---------------------------------------------------------------- الذكاء

FOUND = {"questions": [{"q": "س 1؟", "options": ["أ أ", "ب ب"], "answer": 0},
                       {"q": "س 2؟", "options": ["ج", "د"], "answer": 1},
                       {"q": "س 3؟", "options": ["1", "2"], "answer": 0}]}


async def test_photo_of_a_paper_is_reviewed_first(world, admin, reader):
    said, asked = reader
    said.append(FOUND)
    world.tg.files["pic"] = picture(4000)
    await open_questions(admin)
    await admin.send("photo", "pic")
    await world.settle()
    assert asked[0]["response_format"] == {"type": "json_object"}
    shot = base64.b64decode(asked[0]["messages"][1]["content"][1]["image_url"]["url"].split(",")[1])
    assert Image.open(io.BytesIO(shot)).size == (1600, 1600)  # تصغر قبل ما تروح
    assert await rows("questions") == [] and "راجع قبل الحفظ" in admin.screen
    await admin.tap("ب ب")  # الذكاء غلط بالأول
    await admin.tap("احفظ الكل")
    assert [q["correct_answer"] for q in await rows("questions")] == ["ب ب", "د", "1"]


async def test_pdf_and_messy_text_go_to_the_ai(world, admin, reader):
    said, asked = reader
    world.tg.files["PDF"] = paper(6)
    said += [FOUND, FOUND, FOUND]
    await open_questions(admin)
    await admin.send("document", "PDF", name="اسئلة.PDF")
    await world.settle()
    assert [len(body["messages"][1]["content"]) - 1 for body in asked] == [4, 2]  # 6 صفحات بطلبين
    assert "باقي 6" in admin.screen and "صفحة" not in admin.everything()
    await admin.tap("اترك الباقي")
    await admin.say("كلام مو مرتب عن الدرس\n\nوبعده كلام ثاني\n\nوثالث")
    await world.settle()
    assert len(asked) == 3 and "راجع" in admin.screen


async def test_long_or_broken_pdf(world, admin, reader):
    said, _ = reader
    world.tg.files |= {"LONG": paper(20), "BAD": b"%PDF nothing"}
    said += [FOUND] * 3
    await open_questions(admin)
    await admin.send("document", "LONG", name="a.pdf")
    await admin.send("document", "BAD", name="b.pdf")
    await world.settle()
    assert "أول 12 من 20 صفحة" in admin.everything() and "ما ينفتح" in admin.everything()


@pytest.mark.parametrize("answer", ["مو JSON", {"questions": []}, {"questions": [{"q": ""}]}])
async def test_ai_that_finds_nothing_says_so(world, admin, reader, answer):
    reader[0].append(answer)
    world.tg.files["pic"] = picture()
    await open_questions(admin)
    await admin.send("photo", "pic")
    await world.settle()
    assert "ما لگيت أسئلة" in admin.everything()


async def test_without_a_key_it_explains(world, admin):
    await open_questions(admin)
    await admin.send("photo", "pic")
    await admin.send("video", "v")
    await admin.send("document", "x", name="a.zip")
    await world.settle()
    assert "مو مفعّل" in admin.everything() and "هذا مو سؤال" in admin.everything() and "Word" in admin.everything()


# ---------------------------------------------------------------- بدون قوائم

async def test_just_send_the_files(world, admin):
    await chapter(admin)
    await admin.say("/menu")
    for number in range(3):
        await admin.send("document", f"D{number}", name=f"ملزمة {number}.pdf")
    await world.settle()
    assert "3 رسائل" in admin.screen
    await admin.tap("محاضرة")
    await admin.tap("نفس المكان")
    assert [row["title"] for row in await rows("lectures")] == ["ملزمة 0", "ملزمة 1", "ملزمة 2"]
    assert "انحفظت" in admin.screen


async def test_just_send_a_question(world, admin):
    await add_quiz(2)
    await admin.say("/menu")
    await admin.say("سؤال سريع؟\n* نعم\n- لا")
    await world.settle()
    await admin.tap("أسئلة")
    await admin.tap("فيزياء")
    await admin.tap("الفصل *الأول*")
    await admin.tap("السرعة")
    await admin.tap("امتحان الحركة")
    assert await db.value("SELECT COUNT(*) FROM questions WHERE quiz_id = 1") == 3
    await admin.say("هلو")
    await admin.tap("خلصت")
    assert "ما فهمت" in await admin.say("هلو")


async def test_students_files_open_no_doors(world, ali):
    await ali.send("document", "D", name="x.pdf")
    await world.settle()
    assert "ما فهمت" in ali.screen
    for data in ("go_lec", "go_q", "qk_lec", "mg_new_0", "bm_0", "be_1", "aq_open_1"):
        await ali.press(data)
        assert "قديم" in ali.alerts[-1]
    await ali.say("/add")
    assert "لوحة الإدارة" not in ali.screen


async def test_forty_files_at_once_all_arrive(world, admin, monkeypatch):
    monkeypatch.setattr(Pace, "LIMIT", 20)
    await admin.say("/menu")
    for number in range(40):
        await admin.send("document", f"D{number}", name=f"{number} محاضرة.pdf")
    await world.settle()
    assert "40 رسالة" in admin.screen


# ---------------------------------------------------------------- التعديل

async def test_everything_in_a_question_can_change(world, admin):
    await add_quiz(1)
    await admin.press("qz_list_1_0")
    await admin.tap("سؤال رقم 0")
    await admin.tap("غلط & 2")
    assert (await rows("questions"))[0]["correct_answer"] == "غلط & 2"
    await admin.tap("عدّل النص")
    assert "⚠️" in await admin.say("سؤال لوحده")
    await admin.say("نص جديد < 5؟\nأول\nغلط & 2\nثالث")
    question = (await rows("questions"))[0]
    assert (question["question_text"], question["correct_answer"], question["wrong2"]) == ("نص جديد < 5؟", "غلط & 2", "ثالث")
    await admin.tap("الشرح")
    await admin.say("هيج <b>")
    await admin.tap("أضف صورة")
    await admin.send("photo", "NEW")
    question = (await rows("questions"))[0]
    assert (question["why"], question["photo"]) == ("هيج <b>", "NEW")
    await admin.tap("احذفه")
    assert await rows("questions") == []


async def test_tree_names_and_delete(world, admin):
    await admin.press("manage_content")
    await admin.tap("➕ مادة")
    await admin.say("كيمياء")
    await admin.tap("➕ فصل")
    await admin.say("العضوية\nالحرارية")
    assert [row["name"] for row in await rows("chapters")] == ["العضوية", "الحرارية"]
    await admin.tap("الحرارية")
    await admin.tap("الاسم")
    await admin.say("الكيمياء الحرارية")
    await admin.tap("➕ محاضرات")
    await admin.say("https://youtu.be/abc")
    await world.settle()
    await admin.tap("خلصت")
    assert (await rows("lectures"))[0]["title"] == "محاضرة 1"
    await admin.press("mg_s1")
    await admin.tap("احذف")
    assert "محاضرة وحدة" in admin.screen
    await admin.tap("إي، احذف")
    assert [await rows(table) for table in ("subjects", "chapters", "lectures", "lecture_files")] == [[]] * 4


async def test_menu_buttons_editor(world, admin, ali):
    await admin.press("bm_0")
    await admin.tap("زر جديد")
    await admin.say("ملازم <فيزياء>")
    await admin.tap("يدز محتوى")
    bold = [t.MessageEntity(type="bold", offset=0, length=2)]
    await admin.say("نص عريض < 3", entities=bold)
    await admin.send("audio", "AU")
    await admin.say(None, animation=t.Animation(file_id="GIF", file_unique_id="u", width=1, height=1, duration=1),
                    document=t.Document(file_id="DOC", file_unique_id="u"))
    await world.settle()
    assert "3 أشياء" in admin.screen
    await admin.tap("خلصت")
    await admin.tap("🟢")
    assert [row["msg_type"] for row in await rows("contents")] == ["text", "audio", "animation"]
    await admin.press("add_btn_to_0")
    await admin.say("قناة")
    await admin.tap("رابط")
    await admin.say("@my_channel")
    await admin.tap("يم اللي فوگه")
    assert {row["row_idx"] for row in await rows("buttons")} == {1}
    await admin.tap("بسطر وحده")
    assert [row["row_idx"] for row in await rows("buttons")] == [1, 2]
    await ali.say("/menu")
    assert next(b for b in ali.buttons() if "ملازم" in b.text).style == "success"
    calls = len(world.tg.calls)
    await ali.tap("ملازم")
    assert {"SendMessage", "SendAudio", "SendAnimation"} <= {type(call).__name__ for call in world.tg.calls[calls:]}
    assert "<b>نص</b>" in ali.everything()


# ---------------------------------------------------------------- تحدي اليوم

async def test_daily_in_one_message(world, admin, ali):
    quiet = await world.phone(11).register("سارة أحمد علي")
    await quiet.press("tog_alert")
    await admin.press("add_daily_q")
    await admin.say("1 < 2؟\nلا\nإي")
    await admin.tap("إي")
    await admin.tap("انشره")
    await world.settle()
    assert "تحدي اليوم" in ali.everything() and "1 &lt; 2" not in quiet.everything()
    await ali.tap("جاوب هسه")
    assert len(ali.buttons()) == 3
    assert (await rows("daily_challenge"))[0]["correct"] == "إي"


async def test_daily_by_sending_a_quiz(world, admin):
    await admin.quiz("س؟", ["أ", "ب"], None)
    await world.settle()
    assert not [b for b in admin.buttons() if "محاضرة" in b.text]
    await admin.tap("تحدي اليوم")
    await admin.tap("ب")
    await admin.tap("انشره")
    await world.settle()
    assert (await rows("daily_challenge"))[0]["correct"] == "ب"


async def test_staff_get_the_add_command(world, founder):
    await world.phone(21, username="new_one").register("سيف علي حسن")
    calls = len(world.tg.calls)
    await founder.press("owner_add_admin")
    await founder.say("@new_one")
    await founder.tap("🛠 أدمن")
    given = [call for call in world.tg.calls[calls:] if type(call).__name__ == "SetMyCommands"]
    assert given[0].commands[0].command == "add" and given[0].scope.chat_id == 21
    assert FOUNDER != 21


async def test_dead_key_reaches_the_founder(world, admin, reader, monkeypatch):
    async def dead(code, model, *_):
        ai._pause(code, model, 3600, "key")
        raise ai._Next("401")

    world.tg.files["pic"] = picture()
    monkeypatch.setattr(ai, "_post", dead)
    await open_questions(admin)
    await admin.send("photo", "pic")
    await world.settle()
    assert "واگع" in admin.everything() and "bait settings" in world.phone(FOUNDER).everything()
