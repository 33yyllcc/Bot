"""ملف الأسئلة الجاهز: مادة كاملة تنضاف بضغطة، وما تتكرر، والملف الغلط ما ينضاف منه شي."""

import json
import os
import subprocess
import sys

import pytest

from bot import packs, vault
from bot.config import ROOT
from bot.database import db


def exam(name: str, size: int = 2) -> dict:
    return {"name": name, "questions": [
        {"q": f"{name}: سؤال {n} < 5؟", "options": ["صح <b>", "غلط 1", "غلط 2"], "answer": 0, "why": "لأن & هيج"}
        for n in range(size)]}


def book() -> dict:
    return {"format": "bait-pack-1", "subject": "الفيزياء", "chapters": [
        {"name": "الفصل الأول", "exams": [exam("فصل 1 (1)"), exam("فصل 1 (2)")], "topics": [
            {"name": "المتسعات", "exams": [exam("متسعات (1)"), exam("متسعات (2)")]},
            {"name": "العوازل", "exams": [exam("عوازل (1)"), exam("عوازل (2)")]}]},
        {"name": "الفصل الثاني", "exams": [exam("فصل 2 (1)"), exam("فصل 2 (2)")], "topics": []}]}


@pytest.fixture
async def admin(world):
    return await world.staff(20)


async def send(world, phone, data, name: str = "فيزياء.json", file_id: str = "PACK") -> None:
    world.tg.files[file_id] = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
    await phone.send("document", file_id, name=name)
    await world.settle()


async def total(table: str) -> int:
    return await db.value(f"SELECT COUNT(*) FROM {table}")


async def test_a_whole_subject_in_one_tap(world, admin, ali):
    await send(world, admin, book())
    assert "الفصول: 2" in admin.screen and "الامتحانات: 8" in admin.screen and "16 سؤال" in admin.screen
    assert await total("subjects") == 0  # بعده ما ضغط
    panel = admin.messages[-1]
    await admin.tap("أضفها للبوت")
    await admin.press("pack_go", panel)  # ضغطة ثانية ما تضيف مرتين
    assert "8 امتحانات" in admin.screen and "16 سؤال" in admin.screen
    assert [await total(table) for table in ("subjects", "chapters", "topics", "quizzes", "questions")] == [1, 2, 2, 8, 16]
    row = await db.one("SELECT * FROM questions ORDER BY id LIMIT 1")
    assert (row["correct_answer"], row["wrong2"], row["why"]) == ("صح <b>", "غلط 2", "لأن & هيج")
    await ali.press("exams_menu")
    await ali.tap("الفيزياء")
    await ali.tap("الفصل الأول")
    assert [b.text for b in ali.buttons()][:4] == ["📌 المتسعات", "📌 العوازل", "✍️ فصل 1 (1)", "✍️ فصل 1 (2)"]
    await ali.tap("المتسعات")
    await ali.tap("متسعات (2)")
    await ali.tap("يلا نبدي")
    assert "متسعات (2): سؤال" in ali.screen and "&lt; 5" in ali.screen


async def test_exams_and_lectures_are_two_sections(world, admin, ali):
    await send(world, admin, book())
    await admin.tap("أضفها للبوت")
    await db.run("INSERT INTO exams.lectures (id, title, chapter_id) VALUES (1, 'شرح الفصل الثاني', 2)")
    await db.run("INSERT INTO exams.lecture_files (lecture_id, msg_type, file_id) VALUES (1, 'document', 'PDF')")
    await ali.say("/menu")
    assert [b.text for b in ali.buttons() if "المحاضرات" in b.text or "الامتحانات" in b.text] == [
        "📚 المحاضرات", "✍️ الامتحانات"]
    await ali.tap("الامتحانات")
    assert "<b>الامتحانات</b>" in ali.screen
    await ali.tap("الفيزياء")
    await ali.tap("الفصل الثاني")
    assert [b.text for b in ali.buttons()][:2] == ["✍️ فصل 2 (1)", "✍️ فصل 2 (2)"] and "شرح" not in str(ali.buttons())
    await ali.say("/menu")
    await ali.tap("المحاضرات")
    assert "<b>المحاضرات</b>" in ali.screen
    await ali.tap("الفيزياء")
    assert [b.text for b in ali.buttons() if "📑" in b.text] == ["📑 الفصل الثاني"]  # الفصل الأول ما بي محاضرات
    await ali.tap("الفصل الثاني")
    assert [b.text for b in ali.buttons()][0].endswith("شرح الفصل الثاني") and "فصل 2 (1)" not in str(ali.buttons())
    await ali.tap("رجوع")
    assert "<b>المحاضرات</b>" in ali.screen and "📑 الفصل الثاني" in str(ali.buttons())


async def test_every_button_has_its_own_row_and_long_names_are_written_in_full(world, admin, ali):
    long = "تفاعلات الألديهايدات والكيتونات والتمييز بينهما"
    pack = book()
    pack["chapters"][0]["topics"][0]["name"] = long
    await send(world, admin, pack)
    await admin.tap("أضفها للبوت")
    await ali.press("exams_menu")
    await ali.tap("الفيزياء")
    assert all(len(row) == 1 for row in ali.messages[-1].reply_markup.inline_keyboard[:-1])
    await ali.tap("الفصل الأول")
    rows = ali.messages[-1].reply_markup.inline_keyboard
    assert all(len(row) == 1 for row in rows[:-1]) and len(rows) == 5  # زر فوق زر، وآخر صف رجوع والرئيسية
    assert f"<b>1.</b> 📌 {long}" in ali.screen and "<b>3.</b> ✍️ فصل 1 (1)" in ali.screen
    assert rows[0][0].text.startswith("1. تفاعلات") and rows[1][0].text == "2. العوازل"
    await ali.tap("1. تفاعلات")
    assert long in ali.screen and [b.text for b in ali.buttons()][:2] == ["✍️ متسعات (1)", "✍️ متسعات (2)"]


async def test_sending_it_again_adds_only_what_is_new(world, admin):
    await send(world, admin, book())
    await admin.tap("أضفها للبوت")
    more = book()
    more["chapters"][0]["topics"][0]["exams"].append(exam("متسعات (3)", 5))
    more["chapters"].append({"name": "الفصل الثالث", "exams": [exam("فصل 3 (1)")]})
    await send(world, admin, more)
    await admin.tap("أضفها للبوت")
    assert "امتحانين" in admin.screen and "7 أسئلة" in admin.screen and "8 امتحانات موجودة من قبل" in admin.screen
    assert [await total(table) for table in ("subjects", "chapters", "topics", "quizzes")] == [1, 3, 2, 10]


BROKEN = {
    "answer": lambda b: b["chapters"][0]["exams"][0]["questions"][1].update(answer=7),
    "خيارين": lambda b: b["chapters"][0]["topics"][1]["exams"][1]["questions"][0].update(options=["وحيد"]),
    "متشابهين": lambda b: b["chapters"][1]["exams"][0]["questions"][0].update(options=["أ", "أ"]),
    "ماكو نص": lambda b: b["chapters"][0]["exams"][0]["questions"][0].update(q="  "),
    "مكرر": lambda b: b["chapters"].append(b["chapters"][0]),
    "ما بي أسئلة": lambda b: b["chapters"][0]["exams"][0].update(questions=[]),
    "بدون اسم": lambda b: b["chapters"][0]["topics"][0].update(name=""),
    "ولا امتحان": lambda b: b.update(chapters=[{"name": "فارغ"}]),
    "مو ملف أسئلة": lambda b: b.update(format="x"),
    "اسم المادة": lambda b: b.update(subject=None),
}


@pytest.mark.parametrize("word", BROKEN)
async def test_a_broken_file_adds_nothing(world, admin, word):
    bad = book()
    BROKEN[word](bad)
    await send(world, admin, bad)
    assert word in admin.screen and "⚠️" in admin.screen and not admin.buttons()
    assert await total("subjects") == 0 and await total("quizzes") == 0


async def test_the_error_says_where(world, admin):
    bad = book()
    bad["chapters"][0]["topics"][1]["exams"][1]["questions"][0]["answer"] = "أ"
    await send(world, admin, bad)
    assert "الفصل 1 ← الموضوع 2 ← الامتحان 2 ← السؤال 1" in admin.screen


@pytest.mark.parametrize("data", [b"\xff\xfe not json", b"[1, 2]", b"{", b"x" * 10])
async def test_any_other_json_is_refused_politely(world, admin, data):
    await send(world, admin, data)
    assert "⚠️" in admin.screen and await total("subjects") == 0


async def test_only_staff(world, ali):
    await send(world, ali, book())
    assert "ما فهمت" in ali.screen
    await ali.press("pack_go")
    assert "قديم" in ali.alerts[-1] and await total("subjects") == 0


def test_the_file_can_be_checked_without_the_bot(tmp_path):
    env = {key: value for key, value in os.environ.items() if key not in vault.NAMES} | {"BAIT_SECRETS": "/nonexistent"}
    good, bad = tmp_path / "good.json", tmp_path / "bad.json"
    good.write_text(json.dumps(book(), ensure_ascii=False), encoding="utf-8")
    bad.write_text(json.dumps(book() | {"chapters": []}), encoding="utf-8")
    run = [sys.executable, "-m", "bot.packs"]
    fine = subprocess.run([*run, good], cwd=ROOT, env=env, capture_output=True, text=True, timeout=30)
    assert fine.returncode == 0 and "الملف سليم" in fine.stdout and "16 سؤال" in fine.stdout
    broken = subprocess.run([*run, bad], cwd=ROOT, env=env, capture_output=True, text=True, timeout=30)
    assert broken.returncode == 1 and "ولا امتحان" in broken.stderr
    assert packs.summary(packs.check(book())) == {
        "chapters": 2, "topics": 2, "lectures": 0, "exams": 8, "questions": 16}


def test_the_example_in_the_docs_has_the_right_shape():
    text = (ROOT / "docs" / "PACK.md").read_text(encoding="utf-8")
    example = json.loads(text.split("```json")[1].split("```")[0])
    with pytest.raises(packs.BadPack, match="ما بي أسئلة"):  # المثال مختصر: امتحاناته الباقية فارغة
        packs.check(example)
    example["chapters"][0]["exams"].pop()
    example["chapters"][0]["topics"] = []
    assert packs.summary(packs.check(example))["questions"] == 1


def shelf(**more) -> dict:
    return {"format": "bait-pack-1", "subject": "الكيمياء", "chapters": [
        {"name": "الفصل الأول", "lectures": [f"المحاضرة {n}" for n in range(1, 4)]} | more]}


async def test_empty_lectures_are_buttons_to_fill_later(world, admin, ali):
    await send(world, admin, shelf())
    assert "المحاضرات: 3" in admin.screen and "الامتحانات" not in admin.screen
    await admin.tap("أضفها للبوت")
    assert "3 محاضرات، بعدها فارغة" in admin.screen
    await ali.press("exams_menu")
    assert "ما نزلت امتحانات" in ali.screen
    await ali.press("lectures_menu")
    await ali.tap("الكيمياء")
    await ali.tap("الفصل الأول")
    assert [b.text for b in ali.buttons()][:3] == ["🕓 المحاضرة 1", "🕓 المحاضرة 2", "🕓 المحاضرة 3"]
    await ali.tap("المحاضرة 1")
    assert "بعدها ما نزلت" in ali.alerts[-1]
    assert not await db.value("SELECT COUNT(*) FROM counters WHERE key LIKE 'lecture:%'")
    # الكادر يعبيها وحدة ورا وحدة
    await admin.tap("شوفها وعدّل")
    await admin.tap("الفصل الأول")
    await admin.tap("المحاضرة 1")
    assert "بعدها فارغة" in admin.screen
    await admin.tap("حط المحتوى")
    await admin.send("document", "PDF1", name="a.pdf")
    await admin.send("video", "VID1")
    await world.settle()
    assert "المحاضرة 1" in admin.screen and "📄 🎬" in admin.screen
    await admin.tap("شيل آخر ملف")
    assert "🎬" not in admin.screen
    await admin.tap("التالية: المحاضرة 2")
    await admin.send("document", "PDF2", name="b.pdf")
    await world.settle()
    await admin.tap("خلصت")
    assert [tuple(row) for row in await db.all("SELECT lecture_id, file_id FROM lecture_files ORDER BY id")] == [
        (1, "PDF1"), (2, "PDF2")]
    await ali.press("lp_c1")
    assert [b.text for b in ali.buttons()][:3] == ["📄 المحاضرة 1", "📄 المحاضرة 2", "🕓 المحاضرة 3"]
    await ali.tap("المحاضرة 2")
    assert "👆 <b>المحاضرة 2</b>" in ali.screen
    # إعادة الملف ما تكرر ولا تمسح المحتوى، والتفريغ يخلي الزر
    await send(world, admin, shelf())
    await admin.tap("أضفها للبوت")
    assert "موجود من قبل" in admin.screen and await total("lectures") == 3 and await total("lecture_files") == 2
    await admin.press("lm_1")
    await admin.tap("فرّغها")
    await admin.tap("إي، فرّغها")
    assert "بعدها فارغة" in admin.screen and await total("lectures") == 3 and await total("lecture_files") == 1


@pytest.mark.parametrize("bad", [5, ["أ", "أ"], ["أ", " "], [f"م {n}" for n in range(61)]])
async def test_a_broken_lecture_list_adds_nothing(world, admin, bad):
    await send(world, admin, shelf(lectures=bad))
    assert "⚠️" in admin.screen and "الفصل 1" in admin.screen and await total("subjects") == 0
