"""الشاشات اللي يحتاجها أكثر من قسم: الترحيب، الاشتراك، القائمة الرئيسية."""

from datetime import date

from aiogram.types import InlineKeyboardMarkup

from bot import clock, decks, invites, membership, mistakes, paused, people, plans, points, rooms, study, syllabus
from bot.database import db
from bot.room_board import name_of
from bot.store import store
from bot.texts import HOME as HOME_TEXT
from bot.texts import JOIN, QUOTE, WELCOME
from bot.ui import BLUE, GREEN, LINE, RED, bar, btn, clip, count, esc, fixed, kb, link, short_name, show, web_link


def hello() -> str:
    """تحية حسب ساعة بغداد."""
    hour = clock.now().hour
    if 5 <= hour < 12:
        return "☀️ صباح الخير"
    if 12 <= hour < 18:
        return "🌤 مساء الخير"
    return "🌙 مساء الخير" if hour >= 18 else "🦉 هلا بسهران الليل"


async def quote() -> str:
    """حكمة اليوم: من جمل التحفيز اللي ضافها المالك، وحدة لكل يوم بالدور."""
    rows = await db.all("SELECT content_data FROM admin_dynamic_content WHERE content_type = 'motivation' ORDER BY id")
    return esc(clip(rows[clock.today().toordinal() % len(rows)]["content_data"], 200)) if rows else QUOTE


def fill(template: str, user, quote: str = QUOTE) -> str:
    """كليشات المالك: {name} اسم الطالب، {hello} تحية حسب الوقت، {quote} حكمة اليوم."""
    name = short_name(user["full_name"] or user["first_name"])
    return template.replace("{name}", esc(name)).replace("{hello}", hello()).replace("{quote}", quote)


async def welcome(event, user) -> None:
    text = fill(store.get("welcome_text", WELCOME), user)
    if (user["pending_link"] or "").startswith("s_"):
        text += "\n\n👥 <b>السشن ينتظرك:</b> سجّل (3 أسئلة) واشترك بالقنوات، وتدخله مباشرة."
    await show(event, text, kb(btn("يلا نبدي 🚀", "start_journey")),
               photo=store.get("welcome_photo"))


def join_keyboard(missing: list) -> InlineKeyboardMarkup:
    rows = [link(f"📢 {channel['title'] or f'القناة {place}'}", channel["url"])
            for place, channel in enumerate(missing, 1) if web_link(channel["url"] or "")]
    return kb(*rows, btn("✅ تم الاشتراك", "verify_final"))


async def join(event, missing: list) -> None:
    """شاشة الاشتراك. نتذكر رسالتها: أول ما الطالب يشترك تتبدل وحدها."""
    shown = await show(event, store.get("sub_text", JOIN), join_keyboard(missing), photo=store.get("sub_photo"),
                       stay=True)
    membership.shown(event.from_user.id, shown)
    await membership.asked(event.from_user.id, missing)


def countdown() -> str | None:
    """كم يوم باقي على الوزاري، إذا المالك حدد التاريخ."""
    raw = store.get("exam_date")
    if not raw:
        return None
    left = (date.fromisoformat(raw) - clock.today()).days
    if left < 0:
        return None
    return "📅 <b>اليوم الوزاري!</b> الله يوفقك 🤍" if left == 0 else f"📅 باقي على الوزاري: <b>{count(left, 'day')}</b>"


async def status_lines(user) -> str:
    user_id, lines = user["user_id"], []
    if line := countdown():
        lines.append(line)
    streak = user["current_streak"] or 0
    flames = "🔥" * (1 + (streak >= 7) + (streak >= 30))  # النار تكبر ويه الستريك
    lines.append(f"{flames} ستريك: <b>{count(streak, 'day')}</b>")
    lines.append(f"⭐ النقاط: <b>{user['total_points'] or 0:,}</b>")
    lines.append(f"🎖 اللقب: {points.title_of(user['total_points'] or 0)[0]}")
    timer = await db.one("SELECT * FROM study_timers WHERE user_id = ? AND phase != 'idle'", user_id)
    if room := await rooms.of_user(user_id):
        phase = {"wait": "ينتظر البداية", "paused": "واگف شوية", "study": "📖 دراسة", "rest": "☕ استراحة"}[room["phase"]]
        left = f"، باقي {count(-(-rooms.left_of(room) // 60), 'minute')}" if room["phase"] in ("study", "rest") else ""
        lines.append(f"👥 {esc(name_of(room))}: {phase}{left}")
    if timer:
        left = max(timer["ends_at"] - clock.epoch(), 0) // 60 + 1
        name = "📖 تدرس هسه" if timer["phase"] == "study" else "☕ بالريست"
        total = timer["study_minutes"] if timer["phase"] == "study" else timer["rest_minutes"]
        lines.append(f"{name}: {bar(total - left, total)} باقي {count(left, 'minute')}")
    if goal := await study.goal_line(user_id):
        lines.append(goal)
    lines += await plans.summary(user_id)
    if mine := await syllabus.summary(user_id):
        lines.append(mine)
    tasks = await db.value("SELECT COUNT(*) FROM student_tasks WHERE user_id = ? AND is_completed = 0", user_id)
    if tasks:
        lines.append(f"📝 باقيلك {count(tasks, 'task')}")
    return "\n".join(lines)


async def dynamic_rows(parent_id: int) -> list:
    """أزرار المالك. زر رابطه مو سليم ما ينعرض، حتى ما يوگف القائمة (يبين بـ «أزرار القائمة» بالإدارة)."""
    rows: dict[int, list] = {}
    for item in await db.all("SELECT * FROM buttons WHERE parent_id = ? ORDER BY row_idx, col_idx, id", parent_id):
        if item["action_type"] == "url":
            url = web_link(item["url"] or "")
            if not url:
                continue
            cell = link(item["name"], url)
        else:
            cell = btn(item["name"] or "زر", f"dynbtn_{item['id']}")
        if item["color"] in (BLUE, GREEN, RED):  # لون اختاره المالك
            cell = fixed(cell, item["color"])
        row = rows.setdefault(item["row_idx"] or 0, [])
        if len(row) == 8:  # حد تليگرام بالصف الواحد
            row = rows[max(rows) + 1] = []
        row.append(cell)
    return [rows[key] for key in sorted(rows)]


async def unanswered_daily(user_id: int):
    """آخر تحدي إذا الطالب بعده ما جاوبه."""
    question = await db.one("SELECT * FROM daily_challenge ORDER BY id DESC LIMIT 1")
    if question and not await db.value(
            "SELECT 1 FROM daily_answers_log WHERE user_id = ? AND q_id = ?", user_id, question["id"]):
        return question
    return None


async def home_keyboard(user, role: str | None) -> InlineKeyboardMarkup:
    waiting = await unanswered_daily(user["user_id"])
    exam, room = await paused.waiting(user["user_id"]), await rooms.of_user(user["user_id"])
    wrong, cards = await mistakes.due_count(user["user_id"]), await decks.due_total(user["user_id"])
    daily = btn("⭐ تحدي اليوم ينتظرك" if waiting else "⭐ تحدي اليوم", "daily_open")
    about = btn("ℹ️ عن البوت", "about_bot")
    return kb(
        btn(f"▶️ ارجع: {name_of(room)}", f"rp_see_{room['code']}") if room else None,
        btn(f"▶️ كمّل: {exam['name']}", "exam_resume") if exam else None,
        *await dynamic_rows(0),
        [btn("📚 المحاضرات", "lectures_menu"), btn("✍️ الامتحانات", "exams_menu")],
        daily,
        [btn("👥 سشن جماعي", "rooms_menu"), btn("⏱ سشن لوحدي", "timer_menu")],
        btn("📅 جدولي", "plan_menu"),
        [btn(f"🧠 أخطائي ({wrong})" if wrong else "🧠 أخطائي", "mist_menu"), btn("⚡ امتحان سريع", "quick_menu")],
        btn("🎁 ادعُ ربعك واكسب نقاط", "invite_menu"),
        [btn(f"🃏 بطاقات الحفظ ({cards})" if cards else "🃏 بطاقات الحفظ", "cards_menu"), btn("✅ مهامي", "todo_menu")],
        btn("🏆 الأوائل", "leaderboard"),
        [btn("🤝 ربعي", "partner_menu"), btn("👤 حسابي", "my_account")],
        btn("🧮 حاسبة المعدل", "avg_menu"),
        [btn("🎧 أجواء دراسية", "study_vibes"), btn("✉️ كبسولة الزمن", "capsule_menu")],
        [btn("⚙️ الإعدادات", "settings_menu"),
         fixed(about, colour) if (colour := store.get("about_color")) else about],
        [btn("🛠 لوحة الإدارة", "admin_panel") if role else None,
         btn("👑 لوحة المالك", "owner_panel") if role in (people.FOUNDER, people.OWNER) else None],
    )


async def home_parts(user, role: str | None) -> tuple[str, InlineKeyboardMarkup]:
    user = await people.get(user["user_id"])
    template = store.get("main_text", HOME_TEXT)
    text = fill(template, user, await quote() if "{quote}" in template else "")
    return f"{text}\n{LINE}\n{await status_lines(user)}", await home_keyboard(user, role)


async def home(event, user, role: str | None, effect: str | None = None) -> None:
    text, markup = await home_parts(user, role)
    await show(event, text, markup, effect=effect)
    await invites.settle(event.bot, user)  # مدعو دخل القائمة لأول مرة: تنحسب دعوته
    if user["is_registered"] and await points.bump(user["user_id"], "home") == 5:
        await points.celebrate(event.bot, user["user_id"], "a40")
