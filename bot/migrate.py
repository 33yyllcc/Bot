"""هيكل الداتابيس، وتحويل بيانات النسخة القديمة (v14) بدون ما يضيع شي.

كل ملف داتابيس يحفظ رقم نسخته بنفسه (PRAGMA user_version)، فالتحويل يصير مرة وحدة، حتى لو رجعت نسخة
احتياطية قديمة بعد سنة.
"""

import logging

from bot import shelf
from bot.database import db
from bot.store import store
from bot.ui import md_to_html, web_link

log = logging.getLogger(__name__)

VERSION = 1

USERS_TABLES = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY, first_name TEXT, full_name TEXT, username TEXT, age INTEGER,
    is_registered INTEGER DEFAULT 0, total_points INTEGER DEFAULT 0, join_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS channels (channel_id TEXT PRIMARY KEY, url TEXT);
CREATE TABLE IF NOT EXISTS study_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT, group_code TEXT UNIQUE, name TEXT, creator_id INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS group_members (
    group_id INTEGER, user_id INTEGER, joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (group_id, user_id));
CREATE TABLE IF NOT EXISTS staff (
    user_id INTEGER PRIMARY KEY, role TEXT, added_by INTEGER, add_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS daily_answers_log (
    user_id INTEGER, q_id INTEGER, is_correct INTEGER, PRIMARY KEY (user_id, q_id));
CREATE TABLE IF NOT EXISTS student_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, task_text TEXT, is_completed INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS study_timers (
    user_id INTEGER PRIMARY KEY, study_minutes INTEGER, rest_minutes INTEGER,
    current_mode TEXT DEFAULT 'stopped', end_time TIMESTAMP);
CREATE TABLE IF NOT EXISTS study_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, minutes_studied INTEGER,
    session_date DATE DEFAULT CURRENT_DATE);
CREATE TABLE IF NOT EXISTS time_capsules (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, message_text TEXT, open_date DATE,
    is_opened INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS user_achievements (
    user_id INTEGER, achievement_id TEXT, unlocked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, achievement_id));
CREATE TABLE IF NOT EXISTS admin_dynamic_content (
    id INTEGER PRIMARY KEY AUTOINCREMENT, content_type TEXT, content_data TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS about_bot_buttons (
    id INTEGER PRIMARY KEY AUTOINCREMENT, btn_title TEXT, btn_content TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE IF NOT EXISTS fsm (key TEXT PRIMARY KEY, state TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS paused_exams (user_id INTEGER PRIMARY KEY, quiz_id INTEGER, name TEXT, at INTEGER, data TEXT);
CREATE TABLE IF NOT EXISTS left_marks (mark TEXT PRIMARY KEY, day TEXT);
CREATE TABLE IF NOT EXISTS done_today (job TEXT PRIMARY KEY, day TEXT);
CREATE TABLE IF NOT EXISTS points_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, amount INTEGER, reason TEXT, day TEXT);
CREATE TABLE IF NOT EXISTS counters (
    user_id INTEGER, key TEXT, day TEXT, n INTEGER DEFAULT 0, PRIMARY KEY (user_id, key, day));
CREATE TABLE IF NOT EXISTS buddy_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT, from_id INTEGER, to_id INTEGER, status TEXT DEFAULT 'waiting', day TEXT);
CREATE TABLE IF NOT EXISTS group_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER, user_id INTEGER, status TEXT DEFAULT 'waiting', day TEXT);
CREATE TABLE IF NOT EXISTS broadcasts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, by_id INTEGER, message_id INTEGER, ref INTEGER,
    status TEXT DEFAULT 'running', last_id INTEGER DEFAULT 0,
    sent INTEGER DEFAULT 0, blocked INTEGER DEFAULT 0, failed INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS broadcast_messages (broadcast_id INTEGER, user_id INTEGER, message_id INTEGER);
CREATE TABLE IF NOT EXISTS channel_joins (
    channel_id TEXT, user_id INTEGER, joined INTEGER DEFAULT 0, PRIMARY KEY (channel_id, user_id));
CREATE TABLE IF NOT EXISTS promos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, channel_id TEXT, title TEXT, url TEXT, goal INTEGER, joined INTEGER,
    started_at INTEGER, ended_at INTEGER, by_id INTEGER, reason TEXT);

CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE, kind TEXT, chat_id INTEGER, thread_id INTEGER,
    team_id INTEGER, host_id INTEGER, title TEXT, topic TEXT, study INTEGER, rest INTEGER, rounds INTEGER,
    round INTEGER DEFAULT 0, phase TEXT DEFAULT 'wait', phase_at INTEGER DEFAULT 0, ends_at INTEGER DEFAULT 0,
    span INTEGER DEFAULT 0, held TEXT, left_s INTEGER DEFAULT 0, after_s INTEGER DEFAULT 0,
    studied_s INTEGER DEFAULT 0, cheers INTEGER DEFAULT 0, locked INTEGER DEFAULT 0, hidden INTEGER DEFAULT 0,
    created_at INTEGER, began_at INTEGER, ended_at INTEGER, empty_at INTEGER,
    reminded INTEGER DEFAULT 0, nudged INTEGER DEFAULT 0, minutes INTEGER DEFAULT 0, people INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS room_people (
    room_id INTEGER, user_id INTEGER, name TEXT, admin INTEGER DEFAULT 0, state TEXT DEFAULT 'in',
    joined_at INTEGER, left_at INTEGER, seen INTEGER DEFAULT 0, misses INTEGER DEFAULT 0, since INTEGER,
    seconds INTEGER DEFAULT 0, paid INTEGER DEFAULT 0, points INTEGER DEFAULT 0, bonus INTEGER DEFAULT 0,
    finished INTEGER DEFAULT 0, checks INTEGER DEFAULT 0, checked INTEGER DEFAULT 0, cheers INTEGER DEFAULT 0,
    cheer_at INTEGER DEFAULT 0, goal TEXT, goal_done INTEGER DEFAULT 0, quiet INTEGER DEFAULT 0, screen INTEGER,
    PRIMARY KEY (room_id, user_id));
CREATE TABLE IF NOT EXISTS room_cards (
    id INTEGER PRIMARY KEY AUTOINCREMENT, room_id INTEGER, chat_id INTEGER, message_id INTEGER, inline_id TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS contests (
    id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, thread_id INTEGER, code TEXT DEFAULT '', by_id INTEGER,
    questions TEXT, n INTEGER DEFAULT 0, poll_id TEXT, message_id INTEGER, right_option INTEGER, sent_ms INTEGER,
    answers INTEGER DEFAULT 0, silent INTEGER DEFAULT 0, next_at INTEGER, ended_at INTEGER);
CREATE TABLE IF NOT EXISTS contest_scores (
    contest_id INTEGER, user_id INTEGER, name TEXT, good INTEGER DEFAULT 0, bad INTEGER DEFAULT 0,
    ms INTEGER DEFAULT 0, last_n INTEGER DEFAULT 0, PRIMARY KEY (contest_id, user_id));
CREATE TABLE IF NOT EXISTS mistakes (
    user_id INTEGER, question_id INTEGER, stage INTEGER DEFAULT 0, due TEXT, at INTEGER,
    PRIMARY KEY (user_id, question_id));
CREATE TABLE IF NOT EXISTS lessons (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, day INTEGER, at TEXT, date TEXT, title TEXT, told TEXT);
CREATE TABLE IF NOT EXISTS syllabuses (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT, exam TEXT, made TEXT);
CREATE TABLE IF NOT EXISTS syllabus_units (
    id INTEGER PRIMARY KEY AUTOINCREMENT, plan_id INTEGER, name TEXT, code TEXT DEFAULT '', day TEXT,
    done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS decks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT, code TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS cards (
    id INTEGER PRIMARY KEY AUTOINCREMENT, deck_id INTEGER, front TEXT, back TEXT, box INTEGER DEFAULT 0, due TEXT,
    seen INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS channel_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, chat_id INTEGER, ids TEXT, note TEXT, by_id INTEGER, at INTEGER,
    options TEXT, status TEXT DEFAULT 'sent');
CREATE TABLE IF NOT EXISTS countdowns (
    id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, target INTEGER, began INTEGER, by_id INTEGER, note TEXT,
    pin INTEGER DEFAULT 1, next_at INTEGER DEFAULT 0, done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS countdown_places (
    id INTEGER PRIMARY KEY AUTOINCREMENT, countdown_id INTEGER, chat_id INTEGER, message_id INTEGER,
    inline_id TEXT UNIQUE, title TEXT);
CREATE TABLE IF NOT EXISTS countdown_people (
    countdown_id INTEGER, user_id INTEGER, message_id INTEGER, pic TEXT, PRIMARY KEY (countdown_id, user_id));
CREATE TABLE IF NOT EXISTS bot_channels (chat_id INTEGER PRIMARY KEY, title TEXT);
CREATE TABLE IF NOT EXISTS chats (
    chat_id INTEGER PRIMARY KEY, title TEXT, active INTEGER DEFAULT 1, hidden INTEGER DEFAULT 0, added_by INTEGER,
    added_at INTEGER, study INTEGER DEFAULT 25, rest INTEGER DEFAULT 5, rounds INTEGER DEFAULT 4,
    lobby INTEGER DEFAULT 2, who TEXT DEFAULT 'all', daily_at TEXT, daily_day TEXT, daily_empty INTEGER DEFAULT 0);
"""

EXAMS_TABLES = """
CREATE TABLE IF NOT EXISTS exams.subjects (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT);
CREATE TABLE IF NOT EXISTS exams.chapters (id INTEGER PRIMARY KEY AUTOINCREMENT, subject_id INTEGER, name TEXT);
CREATE TABLE IF NOT EXISTS exams.topics (id INTEGER PRIMARY KEY AUTOINCREMENT, chapter_id INTEGER, name TEXT);
CREATE TABLE IF NOT EXISTS exams.quizzes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, subject_id INTEGER, chapter_id INTEGER, topic_id INTEGER, name TEXT);
CREATE TABLE IF NOT EXISTS exams.questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, quiz_id INTEGER, question_text TEXT, correct_answer TEXT,
    wrong1 TEXT, wrong2 TEXT, wrong3 TEXT);
CREATE TABLE IF NOT EXISTS exams.scores_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, exam_type TEXT, target_id INTEGER, score INTEGER,
    total_questions INTEGER, attempt_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS exams.daily_challenge (
    id INTEGER PRIMARY KEY AUTOINCREMENT, q_text TEXT, correct TEXT, w1 TEXT, w2 TEXT, w3 TEXT,
    points INTEGER DEFAULT 5, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS exams.buttons (
    id INTEGER PRIMARY KEY AUTOINCREMENT, parent_id INTEGER DEFAULT 0, name TEXT, color TEXT, action_type TEXT,
    row_idx INTEGER, col_idx INTEGER);
CREATE TABLE IF NOT EXISTS exams.lectures (
    id INTEGER PRIMARY KEY AUTOINCREMENT, subject_id INTEGER, chapter_id INTEGER, topic_id INTEGER, title TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS exams.lecture_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT, lecture_id INTEGER, msg_type TEXT, file_id TEXT, text_data TEXT);
CREATE TABLE IF NOT EXISTS exams.shelves (
    id INTEGER PRIMARY KEY AUTOINCREMENT, parent_id INTEGER NOT NULL DEFAULT 0, name TEXT, sort INTEGER);
CREATE TABLE IF NOT EXISTS exams.contents (
    id INTEGER PRIMARY KEY AUTOINCREMENT, button_id INTEGER, msg_type TEXT, file_id TEXT, text_data TEXT,
    seq_order INTEGER);
"""

NEW_COLUMNS = {
    "main.users": {
        "dob": "TEXT", "dream_college": "TEXT", "tough_mode": "INTEGER DEFAULT 0",
        "show_in_leaderboard": "INTEGER DEFAULT 1", "daily_alerts": "INTEGER DEFAULT 1",
        "current_streak": "INTEGER DEFAULT 0", "longest_streak": "INTEGER DEFAULT 0", "last_active_date": "DATE",
        "study_buddy_id": "INTEGER", "is_blocked": "INTEGER DEFAULT 0", "shields": "INTEGER DEFAULT 0",
        "invite_code": "TEXT", "pending_link": "TEXT", "rest_ended_at": "INTEGER DEFAULT 0",
        "last_place": "TEXT", "last_shelf": "INTEGER", "invited_by": "INTEGER", "invite_paid": "INTEGER DEFAULT 0",
        "ref_code": "TEXT", "room_mute": "INTEGER DEFAULT 0", "day_goal": "INTEGER DEFAULT 0",
        "banned": "INTEGER DEFAULT 0",
    },
    "main.channels": {"title": "TEXT", "joined": "INTEGER DEFAULT 0", "goal": "INTEGER DEFAULT 0",
                      "started_at": "INTEGER DEFAULT 0", "by_id": "INTEGER"},
    "main.room_people": {"copy": "INTEGER", "copy_chat": "INTEGER"},
    "main.room_cards": {"thread_id": "INTEGER", "checked_at": "INTEGER DEFAULT 0"},
    "main.contests": {"litter": "TEXT DEFAULT ''"},
    "main.countdowns": {"pic_key": "TEXT", "pic_id": "TEXT", "day_key": "TEXT", "day_pic": "TEXT",
                        "everywhere": "INTEGER DEFAULT 0", "groups_done": "TEXT", "people_done": "TEXT",
                        "button": "INTEGER DEFAULT 1"},
    "main.countdown_places": {"pic": "TEXT", "auto": "INTEGER DEFAULT 0", "button": "INTEGER DEFAULT 1"},
    "main.broadcasts": {"options": "TEXT", "at": "INTEGER DEFAULT 0"},
    "main.student_tasks": {"completed_at": "TIMESTAMP"},
    "main.study_timers": {
        "phase": "TEXT DEFAULT 'idle'", "started_at": "INTEGER DEFAULT 0", "ends_at": "INTEGER DEFAULT 0",
    },
    "main.admin_dynamic_content": {"title": "TEXT"},
    "exams.scores_history": {
        "counted": "INTEGER DEFAULT 0", "finished": "INTEGER DEFAULT 1", "seconds": "INTEGER DEFAULT 0",
    },
    "exams.questions": {"why": "TEXT", "photo": "TEXT"},
    "exams.daily_challenge": {"why": "TEXT", "photo": "TEXT"},
    "exams.buttons": {"url": "TEXT"},
    "exams.lectures": {"shelf_id": "INTEGER", "sort": "INTEGER"},
    "exams.shelves": {"teacher": "TEXT"},
    "exams.contents": {"is_html": "INTEGER DEFAULT 0"},
}

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_users_registered ON users(is_registered);
CREATE INDEX IF NOT EXISTS idx_users_points ON users(total_points);
CREATE INDEX IF NOT EXISTS idx_users_invite ON users(invite_code);
CREATE INDEX IF NOT EXISTS idx_users_invited ON users(invited_by);
CREATE INDEX IF NOT EXISTS idx_users_ref ON users(ref_code);
CREATE INDEX IF NOT EXISTS idx_channel_joins_user ON channel_joins(user_id, joined);
CREATE INDEX IF NOT EXISTS idx_users_username ON users(username COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_daily_answers_user ON daily_answers_log(user_id);
DROP INDEX IF EXISTS idx_daily_answers_q;
CREATE INDEX IF NOT EXISTS idx_daily_results ON daily_answers_log(q_id, is_correct);
CREATE INDEX IF NOT EXISTS idx_student_tasks_user ON student_tasks(user_id);
CREATE INDEX IF NOT EXISTS idx_study_history_user ON study_history(user_id);
CREATE INDEX IF NOT EXISTS idx_admin_content_type ON admin_dynamic_content(content_type);
CREATE INDEX IF NOT EXISTS idx_study_groups_code ON study_groups(group_code);
CREATE INDEX IF NOT EXISTS idx_group_members_group ON group_members(group_id);
CREATE INDEX IF NOT EXISTS idx_group_members_user ON group_members(user_id);
CREATE INDEX IF NOT EXISTS idx_timers_due ON study_timers(phase, ends_at);
CREATE INDEX IF NOT EXISTS idx_points_day ON points_log(day, user_id);
CREATE INDEX IF NOT EXISTS idx_broadcast_messages ON broadcast_messages(broadcast_id);
CREATE INDEX IF NOT EXISTS idx_points_user ON points_log(user_id, day);
CREATE INDEX IF NOT EXISTS idx_buddy_requests ON buddy_requests(to_id, status);
CREATE INDEX IF NOT EXISTS idx_group_requests ON group_requests(group_id, status);
CREATE INDEX IF NOT EXISTS idx_capsules_due ON time_capsules(is_opened, open_date);
CREATE INDEX IF NOT EXISTS idx_study_history_day ON study_history(session_date, user_id);
CREATE INDEX IF NOT EXISTS idx_channel_posts ON channel_posts(status, at);
CREATE INDEX IF NOT EXISTS idx_countdowns_due ON countdowns(done, next_at);
CREATE INDEX IF NOT EXISTS idx_countdown_places ON countdown_places(countdown_id);
CREATE INDEX IF NOT EXISTS idx_rooms_phase ON rooms(phase, ends_at);
CREATE INDEX IF NOT EXISTS idx_rooms_chat ON rooms(chat_id, ended_at);
CREATE INDEX IF NOT EXISTS idx_rooms_ended ON rooms(ended_at);
CREATE INDEX IF NOT EXISTS idx_room_people_user ON room_people(user_id, state);
CREATE INDEX IF NOT EXISTS idx_room_cards ON room_cards(room_id);
CREATE INDEX IF NOT EXISTS idx_contests_chat ON contests(chat_id, ended_at);
CREATE INDEX IF NOT EXISTS idx_contests_poll ON contests(poll_id);
CREATE INDEX IF NOT EXISTS idx_mistakes_due ON mistakes(user_id, due);
CREATE INDEX IF NOT EXISTS idx_lessons_user ON lessons(user_id);
CREATE INDEX IF NOT EXISTS idx_lessons_day ON lessons(day, at);
CREATE INDEX IF NOT EXISTS idx_lessons_date ON lessons(date);
CREATE INDEX IF NOT EXISTS idx_syllabuses_user ON syllabuses(user_id);
CREATE INDEX IF NOT EXISTS idx_syllabus_units ON syllabus_units(plan_id, done, day);
CREATE INDEX IF NOT EXISTS idx_decks_user ON decks(user_id);
CREATE INDEX IF NOT EXISTS idx_cards_deck ON cards(deck_id, due);
CREATE INDEX IF NOT EXISTS exams.idx_scores_user ON scores_history(user_id, target_id);
CREATE INDEX IF NOT EXISTS exams.idx_scores_target ON scores_history(target_id, counted, finished, score, total_questions);
CREATE INDEX IF NOT EXISTS exams.idx_questions_quiz ON questions(quiz_id);
CREATE INDEX IF NOT EXISTS exams.idx_quizzes_subject ON quizzes(subject_id);
CREATE INDEX IF NOT EXISTS exams.idx_quizzes_chapter ON quizzes(chapter_id);
CREATE INDEX IF NOT EXISTS exams.idx_quizzes_topic ON quizzes(topic_id);
CREATE INDEX IF NOT EXISTS exams.idx_lectures_shelf ON lectures(shelf_id);
CREATE INDEX IF NOT EXISTS exams.idx_shelves_parent ON shelves(parent_id);
CREATE INDEX IF NOT EXISTS exams.idx_lecture_files ON lecture_files(lecture_id);
CREATE INDEX IF NOT EXISTS exams.idx_chapters_subject ON chapters(subject_id);
CREATE INDEX IF NOT EXISTS exams.idx_topics_chapter ON topics(chapter_id);
CREATE INDEX IF NOT EXISTS exams.idx_buttons_parent ON buttons(parent_id);
CREATE INDEX IF NOT EXISTS exams.idx_contents_button ON contents(button_id);
"""


async def _script(sql: str) -> None:
    for statement in sql.split(";"):
        if statement.strip():
            await db.run(statement)


async def needs_upgrade() -> bool:
    """بيانات من النسخة القديمة تحتاج تحويل؟"""
    if not await db.value("SELECT 1 FROM main.sqlite_master WHERE name = 'users'"):
        return False
    versions = [await db.value(f"PRAGMA {name}.user_version") for name in ("main", "exams")]
    return min(versions) < VERSION


async def migrate() -> None:
    old_users = await db.value("PRAGMA main.user_version") < VERSION
    old_exams = await db.value("PRAGMA exams.user_version") < VERSION
    async with db.tx():
        await _script(USERS_TABLES)
        await _script(EXAMS_TABLES)
        for table, columns in NEW_COLUMNS.items():
            schema, name = table.split(".")
            present = {row["name"] for row in await db.all(f"PRAGMA {schema}.table_info({name})")}
            for column, kind in columns.items():
                if column not in present:
                    await db.run(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        await db.run("DROP TABLE IF EXISTS main.group_sessions")  # سشن الربع صار بجدول rooms
        await _script(INDEXES)
        if old_exams:
            await _upgrade_exams()
        if old_users:
            await _upgrade_users()
        await shelf.adopt()
        await db.run("UPDATE countdowns SET next_at = 0 WHERE done = 0")  # يتجدد أول ما يشتغل البوت
        await db.run(f"PRAGMA exams.user_version = {VERSION}")
        await db.run(f"PRAGMA main.user_version = {VERSION}")
    if store.get("format") != "html":
        _upgrade_texts()
    if store.get("assistant") != "gone":  # المساعد الذكي انشال من البوت: عداداته ما تبقى تنحسب بالأوسمة
        await db.run("DELETE FROM counters WHERE key IN ('ai', 'ai_total', 'seen:ai')")
        store.set(assistant="gone", ai_daily_limit=None)


async def _upgrade_exams() -> None:
    """أحسن محاولة لكل طالب بكل امتحان تبقى محسوبة إله، والدرجة المستحيلة (10 من 3) ترجع لحدها."""
    await db.run("UPDATE exams.scores_history SET score = total_questions WHERE score > total_questions")
    await db.run(
        """UPDATE exams.scores_history SET target_id = (
               SELECT q.id FROM exams.quizzes q WHERE q.name = exam_type ORDER BY q.id LIMIT 1)
           WHERE target_id IS NULL"""
    )
    await db.run(
        """UPDATE exams.scores_history SET counted = 1 WHERE id IN (
               SELECT id FROM (SELECT id, ROW_NUMBER() OVER (
                   PARTITION BY user_id, exam_type ORDER BY score DESC, id) AS place FROM exams.scores_history)
               WHERE place = 1)"""
    )
    urls = store.get("url_buttons", {})
    for button_id, url in urls.items():
        await db.run("UPDATE exams.buttons SET url = ? WHERE id = ?", web_link(url or ""), int(button_id))


async def _upgrade_users() -> None:
    """نقاط الامتحانات چانت تنحسب وقت عرض اللوحة، وهسه كل النقاط برقم واحد."""
    await db.run(
        """UPDATE users SET total_points = COALESCE(total_points, 0) + COALESCE(
               (SELECT SUM(s.score) FROM exams.scores_history s WHERE s.user_id = users.user_id AND s.counted = 1), 0)"""
    )
    await db.run("UPDATE users SET username = NULL WHERE username NOT LIKE '@%'")
    await db.run("DELETE FROM group_members WHERE group_id NOT IN (SELECT id FROM study_groups)")
    for channel_id, title in store.get("channel_texts", {}).items():
        await db.run("UPDATE channels SET title = ? WHERE channel_id = ?", title, channel_id)
    if students := await db.value("SELECT COUNT(*) FROM users"):
        log.info("انتقلت بيانات النسخة القديمة: %s طالب", students)


def _upgrade_texts() -> None:
    texts = {
        key: md_to_html(store.get(key))
        for key in ("welcome_text", "main_text", "sub_text", "about_text") if store.get(key)
    }
    store.set(**texts, format="html", url_buttons=None, channel_texts=None)
