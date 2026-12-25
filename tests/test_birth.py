"""المواليد تنقرا شلون ما انكتبت، وما ينخمن الناقص."""

import pytest

from bot import birth
from bot.database import db


@pytest.fixture(autouse=True)
def _today(at):
    at("2026-12-25 12:00")


@pytest.mark.parametrize("text", [
    "15/8/2008", "15/08/2008", "15-8-2008", "15.8.2008", "15 8 2008", "15\\8\\2008", "15،8،2008", "15_8_2008", "15\n8\n2008",
    "١٥/٨/٢٠٠٨", "۱۵/۸/۲۰۰۸", "\u200f15/8/2008\u200f", "15 / 08 / 2008م", "مواليدي 15/8/2008",
    "2008/8/15", "2008-08-15", "2008/15/8", "8/15/2008", "8/2008/15", "15/2008/8",
    "15082008", "1582008", "20080815", "2008815", "150808", "15808", "080815", "15/8/08", "15/8/8", "08/8/15",
    "15 آب 2008", "15آب2008", "آب 15 2008", "2008 آب 15", "15 اغسطس 2008", "Aug 15, 2008", "15 شهر آب 2008",
    "يوم 15 شهر 8 سنة 2008", "شهر 8 يوم 15 سنة 2008"])
def test_every_way_of_writing_one_date(text):
    assert str(birth.read(text)) == "2008-08-15"


@pytest.mark.parametrize(("text", "born"), [
    ("5/8/2008", "2008-08-05"), ("2008/5/8", "2008-05-08"), ("582008", "2008-08-05"), ("112008", "2008-01-01"),
    ("1 كانون الثاني 2009", "2009-01-01"), ("3 كانون الأول 2008", "2008-12-03"), ("7 تشرين ثاني 2008", "2008-11-07"),
    ("29/2/2008", "2008-02-29"), ("1/1/99", "1999-01-01")])
def test_day_comes_before_month(text, born):
    assert str(birth.read(text)) == born


@pytest.mark.parametrize("text", [
    "", "بعدين", "2008", "8/2008", "15-8", "15 آب", "32/1/2008", "31/02/2008", "0/8/2008", "15/13/2008",
    "15/8/2090", "15/8/1900", "1112008", "07701234567", "9" * 40, "15/8/2008 8:30", "²/8/2008", "15/8/20088", "2008/2009/5"])
def test_never_guesses(text):
    assert birth.read(text) is None


async def test_changing_it_from_the_settings(world, ali):
    await ali.press("set_edit_dob")
    assert "ما عرفتها" in await ali.say("2007")
    await ali.say("2007-9-20")
    assert "20 أيلول 2007" in ali.everything()
    assert await db.value("SELECT dob FROM users WHERE user_id = 10") == "2007-09-20"
