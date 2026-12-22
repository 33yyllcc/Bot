"""أدوات النص: العدد، التاريخ، الروابط، وتحويل Markdown."""

import pytest
from conftest import html_problem

from bot.ui import chunks, count, date_in, duration, esc, md_to_html, number_in, person_name, web_link


@pytest.mark.parametrize(("number", "said"), [
    (0, "0 يوم"), (1, "يوم واحد"), (2, "يومين"), (3, "3 أيام"), (10, "10 أيام"), (11, "11 يوم"), (103, "103 أيام"),
    (1250, "1,250 يوم")])
def test_count(number, said):
    assert count(number, "day") == said


def test_duration():
    assert [duration(m) for m in (0, 45, 60, 75, 120, 605)] == [
        "0 دقيقة", "45 دقيقة", "ساعة وحدة", "ساعة و15 دقيقة", "ساعتين", "10 ساعات و5 دقايق"]


def test_reading_what_people_type():
    assert number_in("٢٥", 5, 240) == 25
    assert number_in("²", 0, 9) is None and number_in("-5", -9, 9) is None
    assert date_in("١٥ / ٨ / ٢٠٠٨").isoformat() == "2008-08-15"
    assert date_in("31/02/2008") is None
    assert person_name("  عليّ   حسين ") == "عليّ حسين"
    assert person_name("علي") is None and person_name("a1 b2") is None


@pytest.mark.parametrize("link", ["t.me/x_y", "https://t.me/+AbC", "@channel", "http://example.com/a?b=1"])
def test_good_links(link):
    assert web_link(link).startswith("http")


@pytest.mark.parametrize("link", ["", "مرحبا", "javascript:alert(1)", "http://", "https://localhost", "tg://x", "a b.com"])
def test_bad_links(link):
    assert web_link(link) is None


@pytest.mark.parametrize("text", [
    "**عريض** و*مايل* و_خط_ و`كود <x>`", "```python\nif a < b & c:\n```", "# عنوان **عريض**", "2 * 3 * 4 = 24",
    "**مو مسدود", "a_b_c و x_1", "[رابط](https://a.com/?a=1&b=2)", "**أ *ب* ج**", "<script>alert(1)</script>",
    r"$\frac{1}{2}mv^2$ و \(x_{12}\)", "**سطر\nثاني**", "***ثلاثة***", "_*مشبك_*", "\x000\x00"])
def test_markdown_always_becomes_valid_html(text):
    assert html_problem(md_to_html(text)) is None


def test_math_is_readable():
    assert "mv²" in md_to_html(r"$E = \frac{1}{2}mv^2$")


def test_chunks_lose_nothing_and_never_cut_a_symbol():
    text = esc("س<" * 5000) + "\n" + "سطر\n" * 900
    parts = chunks(text)
    assert all(len(part) <= 3900 for part in parts)
    assert all(html_problem(part) is None and not part.startswith(("lt;", "t;", ";")) for part in parts)
    assert "".join(parts).replace("\n", "") == text.replace("\n", "")
