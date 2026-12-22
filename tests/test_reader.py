"""قراءة الأسئلة: كل طريقة يكتب بيها إنسان لازم تنفهم، وإلا يسأل."""

import io
import zipfile

import pytest
from aiogram import types as t

from bot.reader import BadFile, as_text, problem, read_options, read_poll, read_text, text_of_file

FORCE = ["نيوتن", "جول", "واط", "أمبير"]


@pytest.mark.parametrize(("text", "right"), [
    ("ما وحدة قياس القوة؟\nنيوتن\nجول\nواط\nأمبير", None),
    ("ما وحدة قياس القوة؟\n\nنيوتن\nجول\nواط\nأمبير", None),
    ("ما وحدة قياس القوة؟\n* نيوتن\n- جول\n- واط\n- أمبير", 0),
    ("1- ما وحدة قياس القوة؟\nأ) نيوتن\nب) جول ✅\nج) واط\nد) أمبير", 1),
    ("س١/ ما وحدة قياس القوة؟\nأ- نيوتن\nب- جول\nج- واط\nد- أمبير\nالجواب: ج", 2),
    ("ما وحدة قياس القوة؟ أ) نيوتن ب) جول ج) واط د) أمبير", None),
    ("ما وحدة قياس القوة؟\n(أ) نيوتن (ب) جول\n(ج) واط (د) أمبير\nالإجابة الصحيحة: أمبير", 3),
    ("ما وحدة قياس القوة؟\n1. نيوتن\n2. جول\n3. واط\n4. أمبير", None),
    ("ما وحدة قياس القوة؟\nA) نيوتن\nB) جول\nC) واط\nD) أمبير\n\nAnswer: B", 1),
    ("✅ ما وحدة قياس القوة؟\nنيوتن ✅\nجول\nواط\nأمبير"[2:], 0),
])
def test_one_question_every_way(text, right):
    items = read_text(text)
    assert len(items) == 1, items
    assert (items[0]["q"], items[0]["options"], items[0]["right"]) == ("ما وحدة قياس القوة؟", FORCE, right)


def test_many_questions_without_blank_lines():
    items = read_text("1- س أول؟\nأ) نعم\nب) لا\n2- س ثاني؟\nأ) واحد\nب) اثنين\n٣- س ثالث؟\n- أ أ\n- ب ب")
    assert [item["q"] for item in items] == ["س أول؟", "س ثاني؟", "س ثالث؟"]
    assert items[1]["options"] == ["واحد", "اثنين"]


def test_many_questions_with_blank_lines():
    items = read_text("س أول؟\nنعم\nلا\n\nس ثاني؟\n\nواحد\nاثنين\n\nأكمل: الماء يغلي بـ\n100\n* 50")
    assert [(item["q"], item["options"], item["right"]) for item in items] == [
        ("س أول؟", ["نعم", "لا"], None), ("س ثاني؟", ["واحد", "اثنين"], None),
        ("أكمل: الماء يغلي بـ", ["100", "50"], 1)]


@pytest.mark.parametrize(("text", "right"), [
    ("بغداد عاصمة العراق (صح)", 0), ("بغداد عاصمة العراق ✅", 0), ("بغداد عاصمة العراق ❌", 1),
    ("4) بغداد عاصمة العراق (خطأ)", 1), ("بغداد عاصمة العراق\nالجواب: صح", 0)])
def test_true_or_false(text, right):
    item = read_text(text)[0]
    assert (item["q"], item["options"], item["right"]) == ("بغداد عاصمة العراق", ["صح", "خطأ"], right)


def test_a_line_alone_waits_for_its_options():
    assert read_text("بغداد عاصمة العراق")[0]["options"] == []
    assert read_options("أ) نعم ب) لا") == ["نعم", "لا"]
    assert read_options("-5\n- 3\n+2") == ["-5", "3", "+2"]


def test_numbers_and_signs_stay():
    item = read_text("2.5 + 3 = ؟\n-5\n5.5\n+4\n3*2")[0]
    assert (item["q"], item["options"]) == ("2.5 + 3 = ؟", ["-5", "5.5", "+4", "3*2"])


def test_long_question_on_many_lines():
    item = read_text("سيارة كتلتها 1000 كغم\nتحركت بتعجيل 2\nما القوة؟\n2000\n500")[0]
    assert item["q"].count("\n") == 2 and item["options"] == ["2000", "500"]


def test_problems_are_named():
    assert "4 خيارات" in problem(read_text("س؟\n1\n2\n3\n4\n5")[0])
    assert "متشابهين" in problem(read_text("س؟\nأ أ\nأ أ")[0])
    assert read_text("س؟\n* 1\n* 2\n3")[0]["right"] is None
    assert read_text("") == []


def test_edit_text_reads_back_the_same():
    item = read_text("سؤال < 5؟\n- أول\n* ثاني\n- -3")[0]
    again = read_text(as_text(item))[0]
    assert again == item


def option(text):
    return t.PollOption(persistent_id="x", text=text, voter_count=0)


def test_telegram_quiz():
    base = {"id": "1", "total_voter_count": 0, "is_closed": False, "is_anonymous": True, "type": "quiz",
            "allows_multiple_answers": False, "allows_revoting": False, "members_only": False}
    poll = t.Poll(question="[1/9] القوة؟", options=[option("نيوتن"), option("جول")], correct_option_ids=[1],
                  explanation="لأن", **base)
    assert read_poll(poll) == {"q": "القوة؟", "options": ["نيوتن", "جول"], "right": 1, "why": "لأن", "photo": None}
    assert read_poll(t.Poll(question="س؟", options=[option("أ"), option("ب")], **base))["right"] is None


def docx(*paragraphs):
    body = "".join(f'<w:p w:x="1"><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">{p}</w:t></w:r></w:p>'
                   for p in paragraphs)
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("word/document.xml", f"<w:document><w:body>{body}</w:body></w:document>")
    return file.getvalue()


def test_word_and_text_files():
    text = text_of_file("أسئلة.docx", docx("س 1 &lt; 2؟", "نعم", "لا", "", "س ثاني؟", "أول", "ثاني"))
    assert [item["options"] for item in read_text(text)] == [["نعم", "لا"], ["أول", "ثاني"]]
    assert text_of_file("a.txt", "سؤال".encode("cp1256")) == "سؤال"
    with pytest.raises(BadFile):
        text_of_file("a.docx", b"nope")
