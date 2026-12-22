"""بيانات النسخة القديمة (v14، معمولة بكودها نفسه) لازم تنتقل بدون ما يضيع شي."""

import asyncio
import shutil
import sqlite3
from pathlib import Path

from aiogram import types as t
from conftest import FOUNDER, World

from bot import app, scheduler
from bot.database import db
from bot.store import store

OLD = Path(__file__).parent / "old_version"


def old_files(folder: Path) -> None:
    for name in ("users", "exams"):
        conn = sqlite3.connect(folder / f"{name}.db")
        conn.executescript((OLD / f"{name}.sql").read_text(encoding="utf-8"))
        conn.close()
    shutil.copy(OLD / "bot_settings.json", folder)


async def test_old_data_moves_over(data_dir, dispatcher):
    old_files(data_dir)
    await app.open_data()
    try:
        assert list((data_dir / "backups").glob("before-upgrade-*.zip"))
        world = World(dispatcher)
        world.tg.members["@news"] = {200}
        victim = world.phone(200)
        await victim.say("/menu")
        assert "<i>Victim Name</i>" in victim.screen and "أهلا" in victim.screen
        assert next(b for b in victim.buttons() if b.text == "Channel").url == "https://t.me/chan"
        await victim.tap("Files")
        assert "a &lt; b *x*" in victim.everything()
        # 7 نقاط محفوظة + أحسن محاولة بالامتحان (2 من 3)
        assert await db.value("SELECT total_points FROM users WHERE user_id = 200") == 9
        assert "task one" in str([b.text for b in (await victim.press("todo_menu"), victim.buttons())[1]])
        assert "G1" in await victim.press("group_menu")
        assert "50" in await victim.press("view_weekly")
        await victim.press("st_chaps_1")
        assert any("66%" in b.text for b in victim.buttons())
        sara = world.phone(201)
        await sara.say("/menu")
        assert any("لوحة الإدارة" in b.text for b in sara.buttons())
        await sara.press("admin_panel")
        assert (await db.one("SELECT title FROM channels"))["title"] == "أخبارنا"
        assert await db.value("SELECT username FROM users WHERE user_id = 201") is None
        assert store.get("welcome_text") == "<b>هلا</b> {name} &lt; 3"
        await db.run("UPDATE time_capsules SET open_date = '2020-01-01'")
        await scheduler.capsules(world.bot)
        assert "dear me" in victim.everything()

        points = await db.value("SELECT SUM(total_points) FROM users")
        await db.close()
        await app.open_data()  # تشغيل ثاني: التحويل ما ينعاد
        assert await db.value("SELECT SUM(total_points) FROM users") == points
        assert len(list((data_dir / "backups").glob("before-upgrade-*.zip"))) == 1
    finally:
        await db.close()


async def test_old_backup_file_can_be_restored(world, founder, tmp_path_factory):
    folder = tmp_path_factory.mktemp("old")
    old_files(folder)
    world.tg.files["file"] = (folder / "users.db").read_bytes()
    await founder.press("owner_restore")
    await founder.say(None, document=t.Document(file_id="file", file_unique_id="u", file_size=10))
    assert "سليم" in founder.screen
    await founder.tap("استرجعها")
    assert await db.value("SELECT full_name FROM users WHERE user_id = 200") == "Victim Name"
    assert await db.value("PRAGMA main.user_version") == 1
    await world.phone(FOUNDER).say("/menu")


async def test_two_writers_never_mix(world):
    """معاملتين سوا: كل وحدة كاملة، والفاشلة ما تترك أثر."""
    async def good(n: int) -> None:
        async with db.tx():
            await db.run("INSERT INTO counters (user_id, key, day, n) VALUES (?, 'x', '', 1)", n)
            await asyncio.sleep(0)
            await db.run("UPDATE counters SET n = n + 1 WHERE user_id = ?", n)

    async def bad(n: int) -> None:
        async with db.tx():
            await db.run("INSERT INTO counters (user_id, key, day, n) VALUES (?, 'x', '', 1)", n)
            await asyncio.sleep(0)
            raise ValueError

    await asyncio.gather(*(good(n) if n % 2 else bad(n) for n in range(20)), return_exceptions=True)
    assert await db.value("SELECT COUNT(*) FROM counters") == 10
    assert await db.value("SELECT SUM(n) FROM counters") == 20
