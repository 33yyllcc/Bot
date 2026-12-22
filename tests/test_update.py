"""زر التحديث: البوت يطلب ويخبر، والسيرفر ينفذ (تنفيذ السيرفر نفسه ينجرب بـ install.sh)."""

import json
import re
import time

import pytest

from bot import updates
from bot.config import ROOT, config
from bot.store import store


@pytest.fixture
def server(monkeypatch, tmp_path):
    """السيرفر يجاوب بهالحالة أول ما يوصل الطلب."""
    monkeypatch.setenv("BAIT_SERVICE", "1")
    monkeypatch.setattr(updates, "RESULT", tmp_path / "result")

    def says(state, after=0):
        updates.RESULT.write_text(json.dumps({"state": state, "at": int(time.time()) + after}))

    return says


async def test_new_version_is_told_with_the_news(world, founder, server, monkeypatch, tmp_path):
    news = tmp_path / "CHANGES.md"
    news.write_text("# شنو الجديد\nمقدمة\n\n## 1.1 (أمس)\n• قديم\n", encoding="utf-8")
    monkeypatch.setattr(updates, "NEWS", news)
    server("failed", after=-60)  # نتيجة تحديث قديم ما تنحسب
    await founder.press("owner_panel")
    await founder.tap("تحديث البوت")
    assert "دا أحدّث" in founder.screen and (config.data_dir / updates.REQUEST).read_bytes() == b""
    await founder.press("owner_update")
    assert "دا يتحدث" in founder.alerts[-1]
    news.write_text("# شنو الجديد\n\n## 1.3\n• زر < جديد\n\n## 1.2\n• بعد\n\n## 1.1 (أمس)\n• قديم\n", encoding="utf-8")
    server("done")
    await world.settle()
    assert "تحدّث البوت" in founder.screen and "زر &lt; جديد" in founder.screen and "1.2" in founder.screen
    assert "قديم" not in founder.screen and store.get("update") is None


@pytest.mark.parametrize(("state", "word"), [
    ("same", "آخر نسخة"), ("failed", "رجعت للنسخة"), ("login", "خاص"), ("net", "GitHub"), ("nogit", "git clone"),
    ("?", "logs update")])
async def test_every_ending_is_explained(world, founder, server, state, word):
    server(state, after=1)
    await founder.press("owner_update")
    await world.settle()
    assert word in founder.screen


async def test_the_bot_finishes_the_story_after_its_restart(world, founder, server, monkeypatch):
    store.set(update={"at": int(time.time()), "chat": founder.id, "message": 1, "version": updates.version()})
    server("done")
    updates.resume(world.bot)
    await world.settle()
    assert "تصليحات" in founder.screen
    store.set(update={"at": 5, "chat": founder.id, "message": 1, "version": ""})  # من نسخة احتياطية قديمة
    count = len(founder.messages)
    updates.resume(world.bot)
    await world.settle()
    assert len(founder.messages) == count and store.get("update") is None


async def test_only_the_founder(world, founder, server):
    owner = await world.staff(20, "owner")
    await owner.press("owner_panel")
    assert not [b for b in owner.buttons() if "تحديث" in b.text]
    await owner.press("owner_update")
    assert "قديم" in owner.alerts[-1] and not (config.data_dir / updates.REQUEST).exists()


async def test_without_the_installer(world, founder):
    await founder.press("owner_update")
    assert "sudo bait update" in founder.screen


def test_the_news_file_reads_well():
    versions = updates.news()
    assert len(versions) >= 2 and all(title and body for title, body in versions)
    assert re.match(r"\d+\.\d+", updates.version()) and "## " in (ROOT / "CHANGES.md").read_text(encoding="utf-8")
