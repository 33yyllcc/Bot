"""الإدارة: الصلاحيات، المحتوى، الإعدادات، الإذاعة، النسخ والاسترجاع."""

import re
import shutil
import sqlite3

import pytest
from aiogram import types as t
from conftest import FOUNDER, add_quiz

from bot import app, backup, broadcaster
from bot.config import ROOT, config
from bot.database import db
from bot.handlers.admin import content
from bot.store import store

STEPS = ("xa_", "xn_", "xq_", "xc_", "xz_")  # أزرار داخل الامتحان: إلها اختباراتها بـ test_students
ADMIN_FILES = sorted((ROOT / "bot" / "handlers" / "admin").glob("*.py"))


def admin_buttons() -> set[str]:
    """كل زر معرف بملفات الإدارة، بشكل ينضغط."""
    found = set()
    for file in ADMIN_FILES:
        source = file.read_text(encoding="utf-8")
        for body in re.findall(r"@router\.callback_query\((.*?)\)\nasync def", source, re.S):
            for exact in re.findall(r'F\.data == "([^"]+)"', body):
                found.add(exact)
            for group in re.findall(r"F\.data\.in_\(\{([^}]*)\}\)", body):
                found.update(re.findall(r'"([^"]+)"', group))
            for pattern in re.findall(r'regexp\(r"\^([^"]+)\$"\)', body):
                pattern = pattern.replace(r"\d+", "1")
                options = re.search(r"\(([^()]*)\)", pattern)
                for option in options[1].split("|") if options else [""]:
                    value = pattern.replace(options[0], option) if options else pattern
                    found.add(value.replace("[sct]", "s"))
    return found


async def crawl(phone, avoid=()) -> set[str]:
    """يمشي على كل زر يطلعله، زر زر، ويتأكد كل واحد إله جواب."""
    await phone.say("/menu")
    seen, queue = set(), [b.callback_data for b in phone.buttons() if b.callback_data]
    while queue:
        data = queue.pop(0)
        if data in seen or data.startswith(tuple(avoid)):
            continue
        seen.add(data)
        calls = len(phone.world.tg.calls)
        before = len(phone.alerts)
        await phone.press(data)
        shown = {type(call).__name__ for call in phone.world.tg.calls[calls:]}
        assert shown & {"SendMessage", "EditMessageText", "SendPhoto", "SendVideo", "SendDocument", "SendAudio"} or \
            len(phone.alerts) > before, f"الزر {data} ما يسوي شي"
        assert not [alert for alert in phone.alerts[before:] if "الزر قديم" in alert], f"الزر {data} ميت"
        for message in phone.messages[-4:]:
            queue += [b.callback_data for b in phone.buttons(message) if b.callback_data and b.callback_data not in seen]
    return seen


async def fill(world) -> None:
    """بوت بي من كل شي شوية."""
    await add_quiz(12)
    await db.run("INSERT INTO exams.daily_challenge (q_text, correct, w1) VALUES ('س_1', 'صح', 'غلط')")
    for kind in ("motivation", "insult"):
        await db.run("INSERT INTO admin_dynamic_content (content_type, content_data) VALUES (?, 'نص <1> _x')", kind)
    await db.run("INSERT INTO admin_dynamic_content (content_type, content_data) VALUES ('vibe_audio', 'AUDIO')")
    await db.run("INSERT INTO about_bot_buttons (btn_title, btn_content) VALUES ('أسئلة <شائعة>', '<b>نص</b>')")
    await db.run("INSERT INTO channels (channel_id, url, title) VALUES ('@news', 'https://t.me/news', 'أخبار')")
    world.tg.members["@news"] = {10}
    menu = (await db.run("""INSERT INTO exams.buttons (parent_id, name, color, action_type, row_idx, col_idx)
                            VALUES (0, 'ملازم_1', 'primary', 'submenu', 1, 1)""")).id
    leaf = (await db.run("""INSERT INTO exams.buttons (parent_id, name, color, action_type, row_idx, col_idx)
                            VALUES (?, 'ملف', 'default', 'multiple', 1, 1)""", menu)).id
    await db.run("INSERT INTO exams.contents (button_id, msg_type, text_data, seq_order) VALUES (?, 'text', 'x < y', 1)",
                 leaf)
    await db.run("""INSERT INTO exams.buttons (parent_id, name, color, action_type, row_idx, col_idx, url)
                    VALUES (0, 'رابط خربان', 'danger', 'url', 2, 1, 'not a link')""")
    store.set(about_url_buttons=[{"title": "قناتنا", "url": "https://t.me/x"}], exam_date="2030-06-01")


# ---------------------------------------------------------------- الصلاحيات

async def test_student_cannot_press_any_admin_button(world, ali):
    await fill(world)
    buttons = admin_buttons()
    assert len(buttons) > 80
    before = sqlite_state()
    await ali.press("home")
    for data in sorted(buttons):
        await ali.press(data)
        assert "قديم" in ali.alerts[-1] or data.startswith("dynbtn"), data
    assert sqlite_state() == before


def sqlite_state() -> list:
    rows, mine = [], {"counters", "fsm", "users", "sqlite_sequence", "user_achievements"}
    for name, skip in (("users.db", mine), ("exams.db", set())):
        conn = sqlite3.connect(config.data_dir / name)
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        rows += [(table, conn.execute(f"SELECT * FROM {table}").fetchall()) for table in tables if table not in skip]
        conn.close()
    return rows


async def test_admin_cannot_reach_the_owner_side(world):
    admin = await world.staff(20)
    await fill(world)
    for data in ("owner_panel", "broad_msg", "owner_backup", "owner_restore", "staff_menu", "owner_restart_yes",
                 "settings_main", "del_staff_1", "drop_staff_20", "cast_go_copy_1"):
        await admin.press(data)
        assert "قديم" in admin.alerts[-1], data


async def test_only_the_founder_makes_owners_and_restores(world):
    owner = await world.staff(20, "owner")
    await world.phone(21, username="new_one").register("سيف علي حسن")
    await owner.press("owner_add_admin")
    await owner.say("@new_one")
    assert not [b for b in owner.buttons() if "مالك" in b.text]
    await owner.press("role_owner")
    assert await db.value("SELECT role FROM staff WHERE user_id = 21") is None
    await owner.press("owner_restore")
    assert "المؤسس" in owner.alerts[-1]
    await db.run("INSERT INTO staff (user_id, role) VALUES (21, 'owner')")
    await owner.press("drop_staff_21")
    assert await db.value("SELECT role FROM staff WHERE user_id = 21") == "owner"


@pytest.mark.parametrize("role", ["student", "admin", "founder"])
async def test_every_button_works(world, role):
    """كل زر يوصله الطالب أو الأدمن أو المؤسس يفتح شي، ولا واحد ميت."""
    await fill(world)
    if role == "student":
        phone = await world.phone(10).register()
    elif role == "admin":
        phone = await world.staff(20)
    else:
        phone = await world.phone(FOUNDER).register("المؤسس مال البوت")
        await world.staff(20)
    seen = await crawl(phone, avoid=("forget_me_yes", "owner_restart_yes", *STEPS))
    assert len(seen) > (40 if role == "student" else 90), len(seen)


# ---------------------------------------------------------------- المحتوى

async def test_build_the_exam_tree(world, founder):
    await founder.press("manage_content")
    await founder.tap("➕ مادة")
    await founder.say("كيمياء")
    await founder.tap("افتحه")
    await founder.tap("امتحان شامل")
    await founder.say("شامل الكيمياء")
    await founder.tap("➕ سؤال")
    await founder.say("H2O؟")
    await founder.say("ماء")
    assert "⚠️" in await founder.say("ماء")
    await founder.say("نار\nهواء")
    await founder.tap("خلصت")
    await founder.tap("بالجملة")
    await founder.say("س 1؟\n* نعم\n- لا\n\nس ناقص؟\n- لا\n\nس 2\nسطر ثاني؟\n- أ\n* ب\n- ج")
    assert "انضافت سؤالين" in founder.screen and "س ناقص" in founder.screen
    assert await db.value("SELECT COUNT(*) FROM questions") == 3
    student = await world.phone(10).register()
    await student.press("st_chaps_1")
    assert any("شامل الكيمياء" in b.text for b in student.buttons())
    await founder.press("del_item_sub_1")
    await founder.tap("إي، احذف")
    assert [await db.value(f"SELECT COUNT(*) FROM {table}") for table in ("subjects", "quizzes", "questions")] == [0, 0, 0]


def test_bulk_questions_reader():
    good, bad = content.parse_questions("\r\n* مو سؤال\n\nسؤال؟\n✅ صح\n❌ غلط\n\nمكرر؟\n* أ\n- أ\n\nصحين؟\n* أ\n* ب\n- ج")
    assert good == [("سؤال؟", "صح", ["غلط"])]
    assert len(bad) == 3


async def test_buttons_and_content(world, founder, ali):
    await founder.press("add_btn_to_0")
    await founder.say("ملازم <فيزياء>")
    await founder.tap("يدز محتوى")
    button = await db.one("SELECT * FROM buttons")
    await founder.press(f"add_content_{button['id']}")
    bold = [t.MessageEntity(type="bold", offset=0, length=3)]
    await founder.say("نص عريض < 3", entities=bold)
    await founder.say(None, audio=t.Audio(file_id="AU", file_unique_id="u", duration=5))
    await founder.say(None, animation=t.Animation(file_id="GIF", file_unique_id="u", width=1, height=1, duration=1),
                      document=t.Document(file_id="DOC", file_unique_id="u"))
    await founder.press(f"bt_color_{button['id']}_success")
    rows = await db.all("SELECT msg_type, text_data FROM contents ORDER BY id")
    assert [row["msg_type"] for row in rows] == ["text", "audio", "animation"]
    await ali.say("/menu")
    assert next(b for b in ali.buttons() if "ملازم" in b.text).style == "success"
    calls = len(world.tg.calls)
    await ali.tap("ملازم")
    sent = [type(call).__name__ for call in world.tg.calls[calls:]]
    assert {"SendMessage", "SendAudio", "SendAnimation"} <= set(sent)
    assert "<b>نص </b>" in ali.everything() or "<b>نص</b>" in ali.everything()


async def test_bad_link_is_refused_and_never_kills_the_menu(world, founder, ali):
    await founder.press("add_btn_to_0")
    await founder.say("قناة")
    await founder.tap("رابط")
    for bad in ("مو رابط", "javascript:alert(1)", "http://", "https://a b.com"):
        assert "⚠️" in await founder.say(bad), bad
    await founder.say("@my_channel")
    assert await db.value("SELECT url FROM buttons") == "https://t.me/my_channel"
    await db.run("UPDATE exams.buttons SET url = 'خربان'")
    await ali.say("/menu")
    assert "هلا" in ali.screen and not [b for b in ali.buttons() if b.text == "قناة"]


async def test_deleting_a_menu_takes_its_children(world, founder):
    await fill(world)
    await founder.press("ask_del_1")
    assert "1 زر داخله" in founder.screen
    await founder.tap("إي، احذفه")
    assert await db.value("SELECT COUNT(*) FROM contents") == 0
    assert await db.value("SELECT COUNT(*) FROM buttons") == 1


async def test_daily_question_reaches_who_wants_it(world, founder, ali):
    quiet = await world.phone(11).register("سارة أحمد علي")
    await quiet.press("tog_alert")
    await founder.press("add_daily_q")
    await founder.say("1 < 2؟")
    await founder.say("إي")
    await founder.say("لا")
    await founder.tap("انشره")
    await world.settle()
    assert "تحدي اليوم" in ali.everything() and "1 &lt; 2" not in quiet.everything()
    await ali.tap("جاوب هسه")
    assert len(ali.buttons()) == 3


# ---------------------------------------------------------------- الإعدادات

async def test_texts_keep_their_format_and_can_be_reset(world, founder):
    await founder.press("text_main")
    await founder.say("هلا {name} < 3", entities=[t.MessageEntity(type="bold", offset=0, length=3)])
    assert store.get("main_text") == "<b>هلا</b> {name} &lt; 3"
    phone = await world.phone(10).register()
    assert "<b>هلا</b> علي حسين &lt; 3" in phone.everything()
    await founder.press("text_main")
    assert "طويل" in await founder.say("ا" * 3500)
    store.set(main_text="<blockquote>اقتباس</blockquote>")
    assert "اقتباس" in await founder.press("text_main")
    await founder.press("text_reset_main")
    assert store.get("main_text") is None
    assert "هلا" in await phone.say("/menu")


async def test_add_channel_checks_the_bot_is_admin(world, founder):
    world.tg.members["@news"] = set()
    await founder.press("add_channel")
    assert "⚠️" in await founder.say("@missing_one")
    await founder.say("https://t.me/news")
    row = await db.one("SELECT * FROM channels")
    assert (row["channel_id"], row["url"], row["title"]) == ("-100", "https://t.me/news", "القناة")


async def test_broadcast_goes_once_to_everyone(world, founder, ali):
    gone = await world.phone(11).register("سارة أحمد علي")
    world.tg.blocked.add(gone.id)
    await founder.press("broad_msg")
    await founder.say("خبر مهم")
    assert "طلاب" in founder.screen
    calls = len(world.tg.calls)
    go = next(b.callback_data for b in founder.buttons() if "ذيعها" in b.text)
    await founder.press(go)
    await founder.press(go)
    await world.settle()
    copies = [call.chat_id for call in world.tg.calls[calls:] if type(call).__name__ == "CopyMessage"]
    assert sorted(copies) == [FOUNDER, 10, 11]
    assert (await db.one("SELECT * FROM users WHERE user_id = 11"))["is_blocked"] == 1
    assert "خلصت الإذاعة" in founder.screen
    await broadcaster.resume(world.bot)
    assert await db.value("SELECT COUNT(*) FROM broadcasts WHERE status = 'running'") == 0


# ---------------------------------------------------------------- النسخ والاسترجاع

@pytest.mark.parametrize("password", ["", "سر123"])
async def test_backup_and_restore(world, founder, ali, password):
    object.__setattr__(config, "backup_password", password)
    try:
        await add_quiz(2)
        store.set(main_text="كليشة")
        path = await backup.make()
        kept = config.data_dir / "kept.zip"
        shutil.copy(path, kept)
        await db.run("DELETE FROM users WHERE user_id = 10")
        await db.run("DELETE FROM exams.questions")
        store.set(main_text=None)
        world.tg.files["file"] = kept.read_bytes()
        await founder.press("owner_restore")
        await founder.say(None, document=t.Document(file_id="file", file_unique_id="u", file_size=kept.stat().st_size))
        assert "سؤالين" in founder.screen, founder.screen
        await founder.tap("استرجعها")
        assert "رجعت البيانات" in founder.screen
        assert await db.value("SELECT full_name FROM users WHERE user_id = 10") == "علي حسين كريم"
        assert await db.value("SELECT COUNT(*) FROM questions") == 2
        assert store.get("main_text") == "كليشة"
    finally:
        object.__setattr__(config, "backup_password", "")


@pytest.mark.parametrize("junk", [b"hello", b"SQLite format 3\x00" + b"\x01" * 200, b""])
async def test_restore_refuses_junk(world, founder, junk):
    world.tg.files["file"] = junk
    await founder.press("owner_restore")
    await founder.say(None, document=t.Document(file_id="file", file_unique_id="u", file_size=len(junk)))
    assert "⚠️" in founder.screen
    assert await db.value("SELECT COUNT(*) FROM users") == 1


async def test_backup_file_reaches_the_owner(world, founder):
    calls = len(world.tg.calls)
    await founder.press("owner_backup")
    assert "SendDocument" in [type(call).__name__ for call in world.tg.calls[calls:]]
    assert not list(backup.folder().glob("bait-alsades-*"))


async def test_errors_are_reported_not_swallowed(world, founder, ali, monkeypatch):
    world.errors_expected = True

    async def broken(*_):
        raise ValueError("خربان <x>")
    monkeypatch.setattr("bot.handlers.extras.points.visit", broken)
    await ali.press("about_bot")
    assert "صار خطأ" in ali.screen
    assert "ValueError" in founder.everything() and founder.everything().count("خطأ بالبوت") == 1
    await ali.press("about_bot")
    assert founder.everything().count("خطأ بالبوت") == 1


def test_routers_are_guarded():
    """أي ملف إدارة جديد لازم يدخل تحت الراوتر المحمي."""
    names = {file.stem for file in ADMIN_FILES} - {"__init__"}
    source = (ROOT / "bot" / "handlers" / "admin" / "__init__.py").read_text(encoding="utf-8")
    assert all(f"{name}.router" in source for name in names)
    assert app.COMMANDS
