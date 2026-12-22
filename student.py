# ==========================================
# 💎 واجهة التميز الدراسي - الإصدار الملكي v14.1 (الأسطورة المدمجة)
# تم إصلاح: عرض تفاصيل الامتحان النهائي (الصح والخطأ)، الرد عند عدم وجود امتحان.
# تم الحفاظ على: المجموعات، السشن، المهام، الذكاء الاصطناعي، الشريك، الستريك.
# تم الإضافة: دمج نظام الأزرار الديناميكية، تلوين الأزرار، والاشتراك الإجباري المدمج بالداتا بيس!
# ==========================================
import asyncio
import random
import requests
import json
import base64
import uuid
import os
import string
from datetime import datetime, date, timedelta
from aiogram import Router, F, Bot, BaseMiddleware
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, ReactionTypeEmoji
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.enums import ChatAction, ChatMemberStatus
from aiogram.utils.keyboard import InlineKeyboardBuilder

from config import MISTRAL_API_KEY, AI_SYSTEM_PROMPT, FOUNDER_ID
import database as db

student_router = Router()

# ==========================================
# ⚙️ إعدادات البوت والاشتراك
# ==========================================
SETTINGS_FILE = 'bot_settings.json'

def load_settings():
    if os.path.exists(SETTINGS_FILE):
        with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}

# ==========================================
# 🛡️ نظام فحص الاشتراك الإجباري الصارم (Middleware)
# ==========================================
async def check_user_sub(bot: Bot, user_id: int):
    not_joined = []
    channels = await db.get_channels()
    for ch in channels:
        try:
            member = await bot.get_chat_member(chat_id=ch['channel_id'], user_id=user_id)
            if member.status not in [ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR]:
                not_joined.append(ch)
        except:
            not_joined.append(ch)
    return not_joined

def force_sub_kb(not_joined):
    builder = InlineKeyboardBuilder()
    settings = load_settings()
    ch_texts = settings.get('channel_texts', {})
    for i, ch in enumerate(not_joined, 1):
        btn_text = ch_texts.get(ch['channel_id'], f"📢 انضم للقناة رقم {i}")
        builder.row(InlineKeyboardButton(text=btn_text, url=ch['url'], style="primary"))
    builder.row(InlineKeyboardButton(text="🔄 تحقق من الاشتراك", callback_data="verify_final", style="success"))
    return builder.as_markup()

class StrictSubMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        if isinstance(event, CallbackQuery):
            if event.data not in ["verify_final", "start_journey"]:
                bot = data['bot']
                user_id = event.from_user.id
                not_joined = await check_user_sub(bot, user_id)
                if not_joined:
                    try: await event.answer("⚠️ يبدو أنك غادرت القنوات! يجب الاشتراك لتستمر.", show_alert=True)
                    except: pass
                    await event.message.answer("⚠️ **عذراً، يجب عليك البقاء في القنوات الرسمية للاستمرار في استخدام البوت:** 👇", reply_markup=force_sub_kb(not_joined), parse_mode="Markdown")
                    return
        return await handler(event, data)

student_router.callback_query.middleware(StrictSubMiddleware())

# ==========================================
# 📂 حالات الإدخال (FSM) الأساسية
# ==========================================
class RegistrationStates(StatesGroup):
    waiting_for_name, waiting_for_dob = State(), State()

class AIState(StatesGroup):
    waiting_for_question = State()

class ExamSession(StatesGroup):
    active = State()

class StudyTimerStates(StatesGroup):
    wait_study_time, wait_rest_time = State(), State()

class ToDoStates(StatesGroup):
    wait_task = State()

class SettingsStates(StatesGroup):
    wait_edit_name, wait_edit_dob, wait_edit_dream = State(), State(), State()

class BuddyStates(StatesGroup):
    wait_target = State()

class GroupStates(StatesGroup):
    wait_create_name, wait_join_code, wait_invite_username = State(), State(), State()

class GroupTimerStates(StatesGroup):
    wait_study, wait_rest, group_id = State(), State(), State()

class CapsuleStates(StatesGroup):
    wait_msg = State()

# ==========================================
# 🏆 قاموس الإنجازات الـ 50 (Easter Eggs)
# ==========================================
ACHIEVEMENTS_DICT = {
    "a1": "🔥 مشعل النار: بدأت أول ستريك لك.",
    "a2": "🧱 إرادة حديدية: وصلت لستريك 7 أيام.",
    "a3": "💎 الماسي: وصلت لستريك 30 يوماً.",
    "a4": "👑 أسطورة الالتزام: وصلت لستريك 100 يوم.",
    "a5": "🦉 بومة الليل: درست بعد الساعة 2 فجراً.",
    "a6": "☀️ الطير الباكر: درست قبل الساعة 6 صباحاً.",
    "a7": "🎯 القناص: حليت 5 أسئلة صحيحة متتالية.",
    "a8": "🚀 الصاروخ: حليت امتحان بأقل من دقيقة.",
    "a9": "✨ المثالي: حصلت على 100% في امتحان شامل.",
    "a10": "🛡️ الحالم: حددت كلية أحلامك.",
    "a11": "🤝 الوفي: ربطت حسابك بشريك دراسة.",
    "a12": "✉️ مسافر الزمن: كتبت كبسولة زمنية.",
    "a13": "🧠 الفيلسوف: سألت الذكاء الاصطناعي 10 أسئلة.",
    "a14": "🧘 ملك التركيز: أكملت جلسة بومودورو 90 دقيقة.",
    "a15": "📝 المنظم: أكملت 20 مهمة في التودو لست.",
    "a16": "🐘 الوزن الثقيل: درست 10 ساعات في يوم واحد.",
    "a17": "🌟 النخبة: دخلت قائمة الـ 10 الأوائل.",
    "a18": "🥇 الأول: تصدرت لوحة أوائل العراق.",
    "a19": "📣 المحفز: فعلت نظام التحفيز اليومي.",
    "a20": "😠 الصامد: درست رغم رزايل البوت.",
    "a21": "🎧 الذواق: استمعت لـ 3 مقاطع أجواء دراسية.",
    "a22": "🍀 المحظوظ: جاوبت سؤال اليوم في أول ثانية.",
    "a23": "📐 المهندس: حصلت على 100 بالرياضيات.",
    "a24": "🧪 الكيميائي: حصلت على 100 بالكيمياء.",
    "a25": "⚡ الفيزيائي: حصلت على 100 بالفيزياء.",
    "a26": "🧬 الطبيب: حصلت على 100 بالأحياء.",
    "a27": "🦁 الأسد: حصلت على 100 بالعربي.",
    "a28": "🏴󠁧󠁢󠁥󠁮󠁧󠁿 البروفيسور: حصلت على 100 بالإنكليزي.",
    "a29": "🕌 المؤمن: حصلت على 100 بالإسلامية.",
    "a30": "🏁 المنهي: كملت كل الامتحانات المتاحة.",
    "a31": "🎖️ المخضرم: صارلك شهر بالبوت.",
    "a32": "🎖️ الجنرال: صارلك 3 أشهر بالبوت.",
    "a33": "🎖️ الإمبراطور: صارلك سنة بالبوت.",
    "a34": "💡 المكتشف: جربت كل أزرار البوت.",
    "a35": "📈 المتصاعد: زدت نقاطك 50 نقطة بيوم واحد.",
    "a36": "🦾 المثابر: كملت مهامك قبل الظهر.",
    "a37": "🩹 المنعش: رجعت للدراسة بعد غياب طويل.",
    "a38": "☕ ملك الريست: كملت وقت الاستراحة بالثانية.",
    "a39": "👻 الشبح: درست بوضع إخفاء الاسم.",
    "a40": "🔥 النشط: استخدمت البوت 5 مرات بيوم واحد.",
    "a41": "💬 المتفاعل: رديت على 10 أسئلة يومية.",
    "a42": "🛡️ الدرع: حميت ستريكك باستخدام ميزة حماية.",
    "a43": "🐲 قاتل الوحوش: حليت أصعب امتحان بالبوت.",
    "a44": "💎 الثمين: حصلت على 10 إنجازات.",
    "a45": "🏅 المتوج: حصلت على 20 إنجاز.",
    "a46": "🌌 العالمي: حصلت على 30 إنجاز.",
    "a47": "🌀 الخارق: حصلت على 40 إنجاز.",
    "a48": "🔱 الإلهي: حصلت على جميع الإنجازات."
}

# ==========================================
# 🔘 1. منشئ القوائم الديناميكية الشامل (مدمج الأزرار)
# ==========================================
async def build_dynamic_menu(user_id: int, parent_id=0, menu_type="main"):
    builder = InlineKeyboardBuilder()
    is_adm = await db.is_admin(user_id, FOUNDER_ID)
    is_own = await db.is_owner(user_id, FOUNDER_ID)
    
    if is_adm:
        builder.row(InlineKeyboardButton(text="➕ إضافة زر هنا", callback_data=f"add_btn_to_{parent_id}", style="danger"))

    buttons = await db.get_buttons(parent_id)
    settings = load_settings()
    url_buttons = settings.get('url_buttons', {})
    
    rows = {}
    for btn in buttons:
        r_idx = btn['row_idx']
        if r_idx not in rows: rows[r_idx] = []
        
        if btn['action_type'] == 'url' and not is_adm:
            btn_kwargs = {"text": btn['name'], "url": url_buttons.get(str(btn['id']), "https://t.me")}
        else:
            btn_kwargs = {"text": btn['name'], "callback_data": f"dynbtn_{btn['id']}"}
            
        if btn['color'] in ['primary', 'danger', 'success']:
            btn_kwargs['style'] = btn['color']
            
        rows[r_idx].append(InlineKeyboardButton(**btn_kwargs))
    
    for r in sorted(rows.keys()):
        builder.row(*rows[r])

    if menu_type == "main":
        builder.row(InlineKeyboardButton(text="الامتحانات 📝", callback_data="exams_menu", style="danger"))
        builder.row(
            InlineKeyboardButton(text="سشن دراسي ⏱️", callback_data="timer_menu", style="primary"),
            InlineKeyboardButton(text="جدول المهام 📝", callback_data="todo_menu", style="primary")
        )
        builder.row(InlineKeyboardButton(text="المساعد الذكي 🤖", callback_data="ai_chat", style="danger"))
        builder.row(
            InlineKeyboardButton(text="شريكي/مجموعتي 🤝", callback_data="partner_menu", style="primary"),
            InlineKeyboardButton(text="أجواء دراسية 🎧", callback_data="study_vibes", style="primary")
        )
        builder.row(InlineKeyboardButton(text="حسابي 👤", callback_data="my_account", style="danger"))
        builder.row(
            InlineKeyboardButton(text="الإعدادات ⚙️", callback_data="settings_menu", style="primary"),
            InlineKeyboardButton(text="عن البوت ℹ️", callback_data="about_bot", style="primary")
        )
        builder.row(InlineKeyboardButton(text="لوحة الأوائل 🏆", callback_data="leaderboard", style="danger"))

        if is_adm:
            builder.row(InlineKeyboardButton(text="👑 لوحة تحكم المالك" if is_own else "🛠️ لوحة الإدارة", callback_data="owner_panel" if is_own else "admin_panel", style="danger"))

    elif menu_type == "submenu":
        current_btn = await db.get_button_by_id(parent_id)
        grandparent_id = current_btn['parent_id'] if current_btn else 0
        builder.row(
            InlineKeyboardButton(text="🔙 رجوع", callback_data=f"open_menu_{grandparent_id}", style="danger"),
            InlineKeyboardButton(text="🏠 الرئيسية", callback_data="open_menu_0", style="primary")
        )
        
    return builder.as_markup()

def back_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔙 العودة للقائمة الرئيسية", callback_data="back_to_main", style="primary")]])

# ==========================================
# 📝 2. نظام تسجيل بيانات الطالب
# ==========================================
async def start_reg_process(message: Message, state: FSMContext):
    await state.set_state(RegistrationStates.waiting_for_name)
    await message.bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING)
    
    reg_text = (
        "✨ **مرحباً بك في بداية رحلة التفوق!**\n"
        "━━━━━━━━━━━━━━\n"
        "أهلاً بك في منصتنا. لكي يتم اعتماد نتائجك في لوحة الأوائل "
        "وإصدار هويتك الدراسية الرقمية، نحتاج لبعض البيانات.\n\n"
        "👉 **أرسل اسمك الثلاثي الآن (باللغة العربية):**"
    )
    await message.answer(reg_text, parse_mode="Markdown")

@student_router.message(RegistrationStates.waiting_for_name)
async def process_reg_name(message: Message, state: FSMContext):
    if len(message.text.split()) < 2:
        return await message.answer("⚠️ يرجى إرسال اسمك الثلاثي أو الثنائي على الأقل لضمان التوثيق الرسمي!")
    
    await state.update_data(full_name=message.text)
    try: await message.react([ReactionTypeEmoji(emoji="✍️")])
    except: pass
    
    await message.bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING)
    await message.answer(f"أهلاً بك يا بطل **{message.text}** ✨\n\nأرسل تاريخ ميلادك الدقيق (يوم/شهر/سنة)\nمثال: `15/08/2006` 👇")
    await state.set_state(RegistrationStates.waiting_for_dob)

@student_router.message(RegistrationStates.waiting_for_dob)
async def process_reg_age(message: Message, state: FSMContext):
    try:
        birth_date = datetime.strptime(message.text, "%d/%m/%Y").date()
    except ValueError:
        return await message.answer("⚠️ عذراً، يرجى إرسال المواليد بالصيغة الصحيحة (مثال: 15/08/2006).")
    
    data = await state.get_data()
    user_id = message.from_user.id
    username = f"@{message.from_user.username}" if message.from_user.username else "لا يوجد"
    
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        await conn.execute('''
            UPDATE users SET full_name = ?, dob = ?, username = ?, is_registered = 1 
            WHERE user_id = ?
        ''', (data['full_name'], birth_date.isoformat(), username, user_id))
        await conn.execute('INSERT OR IGNORE INTO study_timers (user_id, study_minutes, rest_minutes) VALUES (?, 25, 5)', (user_id,))
        await conn.commit()
    
    await state.clear()
    try: await message.react([ReactionTypeEmoji(emoji="🎉")])
    except: pass
    
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="التالي ➡️", callback_data="start_journey", style="primary")]])
    await message.answer("✅ **تم إكمال ملفك الدراسي بنجاح!**\n\nاضغط على (التالي) لفتح أبواب بيت السادس 👇", reply_markup=kb, parse_mode="Markdown")

# ==========================================
# 🚀 3. واجهة الترحيب الرئيسية والتنقل
# ==========================================
async def send_welcome_interface(message_or_call, user_id):
    settings = load_settings()
    default_text = (
        "✨ **مرحباً بك في دليلك للوزاري والامتحانات (بيت السادس)** ✨\n"
        "━━━━━━━━━━━━━━\n"
        "أهلاً بيك يا بطل في مساحتك الخاصة اللي راح تصنع بيها مستقبلك.\n"
        "هذا مو مجرد بوت، هذا صديقك، ومدرسك، ورفيق سهرك بأيام السادس.\n\n"
        "🔥 **الوزاري مو صعب، الصعب هو أنك تبدأ... وأنت هسه بديت!**\n"
        "اختر وجهتك من القائمة أدناه وانطلق نحو الحلم 👇"
    )
    first_name = message_or_call.from_user.first_name if isinstance(message_or_call, Message) else message_or_call.from_user.first_name
    welcome_text = settings.get('main_text', default_text).replace("{name}", f"[{first_name}](tg://user?id={user_id})")
    
    kb = await build_dynamic_menu(user_id, 0, "main")
    await update_streak_logic(user_id)
    
    if isinstance(message_or_call, Message):
        await message_or_call.answer(welcome_text, reply_markup=kb, parse_mode="Markdown")
    else:
        try: await message_or_call.message.edit_text(welcome_text, reply_markup=kb, parse_mode="Markdown")
        except: await message_or_call.message.answer(welcome_text, reply_markup=kb, parse_mode="Markdown")

@student_router.callback_query(F.data == "back_to_main")
@student_router.callback_query(F.data == "open_menu_0")
async def back_main_handler(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    if callback.message.photo or callback.message.video or callback.message.document:
        await callback.message.delete()
        await send_welcome_interface(callback.message, callback.from_user.id)
    else:
        await send_welcome_interface(callback, callback.from_user.id)

@student_router.callback_query(F.data.startswith("open_menu_"))
async def navigate_submenus(callback: CallbackQuery):
    target_id = int(callback.data.split("_")[-1])
    if target_id == 0: return await back_main_handler(callback, FSMContext)
    
    btn = await db.get_button_by_id(target_id)
    text = f"📂 **قائمة:** {btn['name']}\nاختر ما يناسبك أدناه:" if btn else "📂 القائمة:"
    markup = await build_dynamic_menu(callback.from_user.id, target_id, "submenu")
    
    if callback.message.photo or callback.message.video or callback.message.document:
        await callback.message.delete()
        await callback.bot.send_message(callback.from_user.id, text, reply_markup=markup, parse_mode="Markdown")
    else:
        await callback.message.edit_text(text, reply_markup=markup, parse_mode="Markdown")

async def update_streak_logic(user_id: int):
    today = date.today()
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT last_active_date, current_streak, longest_streak FROM users WHERE user_id = ?', (user_id,)) as c:
            row = await c.fetchone()
            if not row: return
            
            last_d_str, curr_s, long_s = row
            if not last_d_str: new_s = 1
            else:
                last_date = datetime.strptime(last_d_str, "%Y-%m-%d").date()
                if last_date == today: return
                if last_date == today - timedelta(days=1): new_s = curr_s + 1
                else: new_s = 1
            
            new_long = max(new_s, long_s)
            await conn.execute('UPDATE users SET current_streak = ?, longest_streak = ?, last_active_date = ? WHERE user_id = ?',
                             (new_s, new_long, today.isoformat(), user_id))
            await conn.commit()

# ==========================================
# 🔘 3.1 التفاعل مع الأزرار الديناميكية وإرسال المحتوى
# ==========================================
@student_router.callback_query(F.data.startswith("dynbtn_"))
async def dynamic_button_click(callback: CallbackQuery):
    btn_id = int(callback.data.split("_")[1])
    btn = await db.get_button_by_id(btn_id)
    if not btn: return await callback.answer("❌ محذوف!", show_alert=True)

    if await db.is_admin(callback.from_user.id, FOUNDER_ID):
        builder = InlineKeyboardBuilder()
        if btn['action_type'] == 'url':
            url = load_settings().get('url_buttons', {}).get(str(btn_id), "")
            builder.row(InlineKeyboardButton(text="🔗 تجربة الزر (رابط)", url=url))
        else:
            builder.row(InlineKeyboardButton(text="👀 تجربة كعضو", callback_data=f"simulate_btn_{btn_id}", style="success"))
            if btn['action_type'] != 'submenu':
                builder.row(
                    InlineKeyboardButton(text="📥 إضافة محتوى", callback_data=f"add_content_{btn_id}", style="primary"),
                    InlineKeyboardButton(text="🗑 مسح محتوى", callback_data=f"clear_content_{btn_id}", style="danger")
                )
        builder.row(InlineKeyboardButton(text="❌ حذف الزر", callback_data=f"ask_del_{btn_id}", style="danger"))
        builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data=f"open_menu_{btn['parent_id']}", style="primary"))
        return await callback.message.edit_text(f"⚙️ **إدارة الزر:** {btn['name']}\nنوعه: `{btn['action_type']}`", reply_markup=builder.as_markup(), parse_mode="Markdown")

    await callback.answer()
    await execute_button_action(callback.message, btn)

@student_router.callback_query(F.data.startswith("simulate_btn_"))
async def simulate_button(callback: CallbackQuery):
    await callback.answer()
    btn = await db.get_button_by_id(int(callback.data.split("_")[-1]))
    await execute_button_action(callback.message, btn)

async def execute_button_action(message: Message, btn: dict):
    if btn['action_type'] == 'submenu':
        markup = await build_dynamic_menu(message.chat.id, btn['id'], "submenu")
        text = f"📂 **قائمة:** {btn['name']}\nاختر من الأزرار أدناه:"
        if message.photo or message.video or message.document:
            await message.delete()
            return await message.bot.send_message(message.chat.id, text, reply_markup=markup, parse_mode="Markdown")
        else:
            return await message.edit_text(text, reply_markup=markup, parse_mode="Markdown")
            
    contents = await db.get_button_contents(btn['id'])
    if not contents: 
        return await message.bot.send_message(message.chat.id, f"⚠️ لا يوجد محتوى في زر ( {btn['name']} ) حالياً.")

    if btn['action_type'] == 'random': 
        contents = [random.choice(contents)]

    for c in contents:
        try:
            if c['msg_type'] == 'text': await message.bot.send_message(message.chat.id, c['text_data'])
            elif c['msg_type'] == 'photo': await message.bot.send_photo(message.chat.id, c['file_id'], caption=c['text_data'])
            elif c['msg_type'] == 'video': await message.bot.send_video(message.chat.id, c['file_id'], caption=c['text_data'])
            elif c['msg_type'] == 'document': await message.bot.send_document(message.chat.id, c['file_id'], caption=c['text_data'])
            elif c['msg_type'] == 'voice': await message.bot.send_voice(message.chat.id, c['file_id'], caption=c['text_data'])
            await asyncio.sleep(0.5)
        except: pass

    parent_id = btn['parent_id']
    menu_type = "main" if parent_id == 0 else "submenu"
    
    if parent_id == 0: text = "✅ **اكتمل الإرسال!**\n👇 يمكنك اختيار شيء آخر من القائمة الرئيسية:"
    else:
        parent_btn = await db.get_button_by_id(parent_id)
        menu_name = parent_btn['name'] if parent_btn else "القائمة"
        text = f"✅ **اكتمل الإرسال!**\n👇 يمكنك اختيار شيء آخر من ( **{menu_name}** ):"
        
    markup = await build_dynamic_menu(message.chat.id, parent_id, menu_type)
    await message.bot.send_message(message.chat.id, text, reply_markup=markup, parse_mode="Markdown")

# ==========================================
# 🤝 4. بوابة الشراكة (الفردي / المجموعات)
# ==========================================
@student_router.callback_query(F.data == "partner_menu")
async def partner_menu_handler(callback: CallbackQuery):
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🧑‍🤝‍🧑 الشريك الدراسي (فردي)", callback_data="buddy_menu", style="primary"))
    builder.row(InlineKeyboardButton(text="👥 المجموعة الدراسية (فريق)", callback_data="group_menu", style="success"))
    builder.row(InlineKeyboardButton(text="🔙 العودة للقائمة", callback_data="back_to_main", style="primary"))
    await callback.message.edit_text(
        "🤝 **نظام الشراكة والمجموعات**\n"
        "━━━━━━━━━━━━━━\n"
        "الدراسة الجماعية تزيد الحماس وتقضي على الملل.\n"
        "اختر ما يناسبك: تنافس مع صديق واحد، أو أنشئ مجموعة دراسية مع أصدقائك!", 
        reply_markup=builder.as_markup()
    )

# ==========================================
# 🧑‍🤝‍🧑 4.1 الشريك الدراسي (الفردي)
# ==========================================
@student_router.callback_query(F.data == "buddy_menu")
async def show_buddy_menu(callback: CallbackQuery):
    user_id = callback.from_user.id
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        conn.row_factory = aiosqlite.Row
        async with conn.execute('SELECT study_buddy_id FROM users WHERE user_id = ?', (user_id,)) as c:
            u = await c.fetchone()
            buddy_id = u['study_buddy_id'] if u else None

    if not buddy_id:
        text = "🤝 **الشريك الدراسي (فردي)**\n━━━━━━━━━━━━━━\nأنت حالياً لا تملك شريك دراسة.\nيمكنك دعوة صديق للالتزام معاً."
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="➕ إضافة شريك دراسي", callback_data="buddy_add", style="success"))
        builder.row(InlineKeyboardButton(text="🔙 العودة للخيارات", callback_data="partner_menu", style="primary"))
        return await callback.message.edit_text(text, reply_markup=builder.as_markup())

    async with aiosqlite.connect('users.db') as conn:
        conn.row_factory = aiosqlite.Row
        async with conn.execute('SELECT * FROM users WHERE user_id = ?', (buddy_id,)) as c:
            buddy = await c.fetchone()
        if not buddy:
            await conn.execute('UPDATE users SET study_buddy_id = NULL WHERE user_id = ?', (user_id,))
            await conn.commit()
            return await show_buddy_menu(callback)
            
        async with conn.execute('SELECT SUM(minutes_studied) FROM study_history WHERE user_id = ?', (buddy_id,)) as c:
            st = await c.fetchone()
            total_study = st[0] if st and st[0] else 0
        async with conn.execute('SELECT COUNT(*) FROM user_achievements WHERE user_id = ?', (buddy_id,)) as c:
            ach_cnt = (await c.fetchone())[0]

    age_str = "غير محدد"
    if buddy['dob']:
        try:
            b_date = datetime.strptime(buddy['dob'], "%Y-%m-%d").date()
            today = date.today()
            age_str = f"{today.year - b_date.year - ((today.month, today.day) < (b_date.month, b_date.day))} سنة"
        except: pass

    link = f"[{buddy['full_name']}](tg://user?id={buddy_id})"
    text = (
        f"🤝 **ملف شريكك الدراسي**\n"
        f"━━━━━━━━━━━━━━\n"
        f"👤 **الاسم:** {link}\n"
        f"🎂 **العمر:** {age_str}\n"
        f"🛡️ **الحلم:** {buddy['dream_college'] or 'لم يحدد'}\n"
        f"━━━━━━━━━━━━━━\n"
        f"⏱️ **وقت الدراسة التراكمي:** {total_study} دقيقة\n"
        f"🔥 **الستريك الحالي:** {buddy['current_streak']} يوم\n"
        f"📊 **مجموع النقاط:** {buddy['total_points']} نقطة\n"
        f"🏅 **الإنجازات:** {ach_cnt} وسام\n"
    )
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🔄 تغيير الشريك", callback_data="buddy_add", style="primary"),
        InlineKeyboardButton(text="🗑️ فك الشراكة", callback_data="buddy_remove", style="danger")
    )
    builder.row(InlineKeyboardButton(text="🔙 العودة للخيارات", callback_data="partner_menu", style="primary"))
    await callback.message.edit_text(text, reply_markup=builder.as_markup(), parse_mode="Markdown")

@student_router.callback_query(F.data == "buddy_add")
async def buddy_ask_target(callback: CallbackQuery, state: FSMContext):
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 إلغاء", callback_data="buddy_menu", style="primary"))
    await callback.message.edit_text(
        "🔍 **إضافة شريك دراسي:**\nأرسل الآيدي (ID) الخاص بصديقك، أو اليوزرنيم (بدون @).\n*(تأكد أنه مسجل في البوت)*",
        reply_markup=builder.as_markup()
    )
    await state.set_state(BuddyStates.wait_target)

@student_router.message(BuddyStates.wait_target)
async def buddy_process_request(message: Message, state: FSMContext):
    target = message.text.strip().replace('@', '')
    user_id = message.from_user.id
    
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT user_id, full_name FROM users WHERE user_id = ? OR username = ?', (target, f"@{target}")) as c:
            buddy_row = await c.fetchone()
        if not buddy_row: return await message.answer("⚠️ لم يتم العثور على هذا المستخدم.")
        target_id = buddy_row[0]
        if target_id == user_id: return await message.answer("⚠️ لا يمكنك إضافة نفسك!")
        async with conn.execute('SELECT full_name FROM users WHERE user_id = ?', (user_id,)) as c:
            sender_name = (await c.fetchone())[0]

    await state.clear()
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ موافقة", callback_data=f"buddy_acc_{user_id}", style="success"),
        InlineKeyboardButton(text="❌ رفض", callback_data=f"buddy_rej_{user_id}", style="danger")
    )
    try:
        await message.bot.send_message(target_id, f"🤝 **طلب شراكة دراسية:**\nالطالب **{sender_name}** يطلب أن يكون شريكك الدراسي.\nهل توافق؟", reply_markup=builder.as_markup())
        builder2 = InlineKeyboardBuilder()
        builder2.row(InlineKeyboardButton(text="🔙 العودة", callback_data="buddy_menu", style="primary"))
        await message.answer("✅ **تم إرسال الطلب بنجاح!**", reply_markup=builder2.as_markup())
    except:
        await message.answer("⚠️ حدث خطأ، يبدو أن صديقك قام بحظر البوت.")

@student_router.callback_query(F.data.startswith("buddy_acc_"))
async def buddy_accept(callback: CallbackQuery):
    sender_id = int(callback.data.split("_")[2])
    receiver_id = callback.from_user.id
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        await conn.execute('UPDATE users SET study_buddy_id = NULL WHERE study_buddy_id = ? OR study_buddy_id = ?', (sender_id, receiver_id))
        await conn.execute('UPDATE users SET study_buddy_id = ? WHERE user_id = ?', (receiver_id, sender_id))
        await conn.execute('UPDATE users SET study_buddy_id = ? WHERE user_id = ?', (sender_id, receiver_id))
        await conn.commit()
    await callback.message.edit_text("✅ **تمت الموافقة!** أنتم الآن شركاء في التفوق. 🚀")
    try: await callback.bot.send_message(sender_id, f"🎉 **أخبار رائعة!** وافق صديقك على طلب الشراكة.")
    except: pass

@student_router.callback_query(F.data.startswith("buddy_rej_"))
async def buddy_reject(callback: CallbackQuery):
    sender_id = int(callback.data.split("_")[2])
    await callback.message.edit_text("❌ **تم رفض طلب الشراكة.**")
    try: await callback.bot.send_message(sender_id, "❌ **للأسف، تم رفض طلب الشراكة الخاص بك.**")
    except: pass

@student_router.callback_query(F.data == "buddy_remove")
async def buddy_remove(callback: CallbackQuery):
    user_id = callback.from_user.id
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT study_buddy_id FROM users WHERE user_id = ?', (user_id,)) as c:
            res = await c.fetchone()
            if res and res[0]:
                await conn.execute('UPDATE users SET study_buddy_id = NULL WHERE user_id = ? OR user_id = ?', (user_id, res[0]))
                await conn.commit()
                try: await callback.bot.send_message(res[0], "💔 **تنبيه:** قام صديقك بفك ميثاق الشراكة الدراسية معك.")
                except: pass
    await callback.answer("🗑️ تم فك الشراكة بنجاح.", show_alert=True)
    await show_buddy_menu(callback)

# ==========================================
# 👥 4.2 المجموعة الدراسية (Study Groups)
# ==========================================
@student_router.callback_query(F.data == "group_menu")
async def group_main_menu(callback: CallbackQuery):
    user_id = callback.from_user.id
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT sg.id, sg.group_code, sg.name, sg.creator_id FROM study_groups sg JOIN group_members gm ON sg.id = gm.group_id WHERE gm.user_id = ?', (user_id,)) as c:
            group = await c.fetchone()

    if not group:
        text = "👥 **المجموعات الدراسية**\n━━━━━━━━━━━━━━\nأنت لست في أي مجموعة حالياً.\nقم بإنشاء مجموعة وادعُ أصدقاءك، أو انضم لمجموعة موجودة عبر الكود."
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="➕ إنشاء مجموعة جديدة", callback_data="group_create", style="success"))
        builder.row(InlineKeyboardButton(text="🔗 الانضمام بكود", callback_data="group_join", style="primary"))
        builder.row(InlineKeyboardButton(text="🔙 العودة للخيارات", callback_data="partner_menu", style="primary"))
        return await callback.message.edit_text(text, reply_markup=builder.as_markup())

    group_id, group_code, group_name, creator_id = group
    
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT SUM(total_points) FROM users u JOIN group_members gm ON u.user_id = gm.user_id WHERE gm.group_id = ?', (group_id,)) as c:
            total_pts = (await c.fetchone())[0] or 0
        async with conn.execute('SELECT SUM(minutes_studied) FROM study_history sh JOIN group_members gm ON sh.user_id = gm.user_id WHERE gm.group_id = ?', (group_id,)) as c:
            total_mins = (await c.fetchone())[0] or 0
        async with conn.execute('SELECT COUNT(*) FROM group_members WHERE group_id = ?', (group_id,)) as c:
            mem_count = (await c.fetchone())[0] or 0
            
        query_top = '''
            SELECT u.user_id, u.full_name, u.total_points, 
                   (SELECT SUM(minutes_studied) FROM study_history WHERE user_id = u.user_id) as mins
            FROM group_members gm JOIN users u ON gm.user_id = u.user_id
            WHERE gm.group_id = ? ORDER BY u.total_points DESC LIMIT 5
        '''
        async with conn.execute(query_top, (group_id,)) as c:
            top_members = await c.fetchall()

    text = (
        f"👥 **مجموعة: {group_name}**\n"
        f"🔑 كود الانضمام: `{group_code}`\n"
        f"━━━━━━━━━━━━━━\n"
        f"👥 عدد الأعضاء: {mem_count}\n"
        f"⏱️ دراسة المجموعة: {total_mins} دقيقة\n"
        f"📊 نقاط المجموعة: {total_pts} نقطة\n"
        f"━━━━━━━━━━━━━━\n"
        f"🏆 **أبطال المجموعة:**\n"
    )
    
    builder = InlineKeyboardBuilder()
    for i, m in enumerate(top_members, 1):
        m_mins = m[3] if m[3] else 0
        text += f"{i}. {m[1]} - {m[2]} نقطة ({m_mins} دقيقة)\n"
        builder.row(InlineKeyboardButton(text=f"🔍 إنجازات: {m[1]}", callback_data=f"g_view_mem_{m[0]}", style="primary"))

    builder.row(InlineKeyboardButton(text="⏱️ بدء سشن دراسي جماعي", callback_data=f"g_sess_start_{group_id}", style="success"))

    if user_id == creator_id:
        builder.row(InlineKeyboardButton(text="➕ دعوة عضو (للمالك فقط)", callback_data=f"group_invite_{group_id}", style="primary"))
        
    builder.row(InlineKeyboardButton(text="🚪 مغادرة المجموعة", callback_data="group_leave", style="danger"))
    builder.row(InlineKeyboardButton(text="🔙 العودة للخيارات", callback_data="partner_menu", style="primary"))
    
    await callback.message.edit_text(text, reply_markup=builder.as_markup())

@student_router.callback_query(F.data == "group_create")
async def group_create_start(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text("📝 أرسل اسم المجموعة الجديدة:")
    await state.set_state(GroupStates.wait_create_name)

@student_router.message(GroupStates.wait_create_name)
async def group_create_save(message: Message, state: FSMContext):
    group_name = message.text
    user_id = message.from_user.id
    code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
    
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        cursor = await conn.execute('INSERT INTO study_groups (group_code, name, creator_id) VALUES (?, ?, ?)', (code, group_name, user_id))
        group_id = cursor.lastrowid
        await conn.execute('INSERT INTO group_members (group_id, user_id) VALUES (?, ?)', (group_id, user_id))
        await conn.commit()
        
    await state.clear()
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 العودة للمجموعة", callback_data="group_menu", style="primary"))
    await message.answer(f"✅ **تم إنشاء المجموعة!**\nكود المجموعة هو: `{code}`\nيمكنك إرساله لأصدقائك للانضمام.", reply_markup=builder.as_markup())

@student_router.callback_query(F.data == "group_join")
async def group_join_start(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text("🔗 أرسل كود المجموعة (ID) المكون من 6 أحرف/أرقام:")
    await state.set_state(GroupStates.wait_join_code)

@student_router.message(GroupStates.wait_join_code)
async def group_join_save(message: Message, state: FSMContext):
    code = message.text.strip().upper()
    user_id = message.from_user.id
    
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT id, creator_id, name FROM study_groups WHERE group_code = ?', (code,)) as c:
            group = await c.fetchone()
        
        if not group:
            return await message.answer("⚠️ كود المجموعة غير صحيح.")
            
        group_id, creator_id, group_name = group
        
        async with conn.execute('SELECT 1 FROM group_members WHERE group_id = ? AND user_id = ?', (group_id, user_id)) as c:
            if await c.fetchone():
                return await message.answer("⚠️ أنت عضو في هذه المجموعة بالفعل.")

    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ قبول", callback_data=f"g_acc_{group_id}_{user_id}", style="success"),
        InlineKeyboardButton(text="❌ رفض", callback_data=f"g_rej_{group_id}_{user_id}", style="danger")
    )
    req_text = f"🔔 **طلب انضمام لمجموعتك ({group_name}):**\n👤 الاسم: {message.from_user.full_name}\n🔖 اليوزر: @{message.from_user.username}\n\nهل تقبل انضمامه؟"
    
    try:
        await message.bot.send_message(creator_id, req_text, reply_markup=builder.as_markup())
        await message.answer("⏳ **تم إرسال طلب الانضمام لمنشئ المجموعة!**\nانتظر موافقته للدخول.")
    except:
        await message.answer("⚠️ حدث خطأ، لا يمكن الوصول لمنشئ المجموعة.")
    await state.clear()

@student_router.callback_query(F.data.startswith("g_acc_"))
async def g_accept_user(callback: CallbackQuery):
    parts = callback.data.split("_")
    g_id, u_id = int(parts[2]), int(parts[3])
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        try:
            await conn.execute('INSERT INTO group_members (group_id, user_id) VALUES (?, ?)', (g_id, u_id))
            await conn.commit()
            await callback.message.edit_text("✅ تم قبول العضو وانضم للمجموعة.")
            await callback.bot.send_message(u_id, "🎉 **أخبار مفرحة!**\nتمت الموافقة على طلب انضمامك للمجموعة الدراسية.")
        except:
            await callback.message.edit_text("⚠️ العضو موجود بالفعل أو حدث خطأ.")

@student_router.callback_query(F.data.startswith("g_rej_"))
async def g_reject_user(callback: CallbackQuery):
    u_id = int(callback.data.split("_")[3])
    await callback.message.edit_text("❌ تم رفض طلب العضو.")
    try: await callback.bot.send_message(u_id, "❌ **تم رفض طلب انضمامك للمجموعة.**")
    except: pass

@student_router.callback_query(F.data.startswith("group_invite_"))
async def group_invite_start(callback: CallbackQuery, state: FSMContext):
    g_id = callback.data.split("_")[2]
    await state.update_data(g_id=g_id)
    await callback.message.edit_text("📩 أرسل اليوزرنيم (بدون @) أو آيدي الشخص الذي تود دعوته:")
    await state.set_state(GroupStates.wait_invite_username)

@student_router.message(GroupStates.wait_invite_username)
async def group_invite_send(message: Message, state: FSMContext):
    target = message.text.strip().replace('@', '')
    d = await state.get_data()
    g_id, user_id = d['g_id'], message.from_user.id
    
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT user_id FROM users WHERE user_id = ? OR username = ?', (target, f"@{target}")) as c:
            target_user = await c.fetchone()
        if not target_user: return await message.answer("⚠️ لم يتم العثور على المستخدم.")
        async with conn.execute('SELECT group_code, name FROM study_groups WHERE id = ?', (g_id,)) as c:
            g_info = await c.fetchone()
        async with conn.execute('SELECT full_name FROM users WHERE user_id = ?', (user_id,)) as c:
            sender_name = (await c.fetchone())[0]

    await state.clear()
    target_id = target_user[0]
    try:
        await message.bot.send_message(target_id, f"📩 **دعوة لمجموعة دراسية!**\nيدعوك ({sender_name}) للانضمام لمجموعة **{g_info[1]}**.\nكود الانضمام السريع هو: `{g_info[0]}`\nاذهب إلى (شريكي/مجموعتي -> الانضمام بكود).")
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="🔙 العودة", callback_data="group_menu", style="primary"))
        await message.answer("✅ تم إرسال الدعوة بنجاح!", reply_markup=builder.as_markup())
    except:
        await message.answer("⚠️ حدث خطأ، قد يكون المستخدم قام بحظر البوت.")

@student_router.callback_query(F.data == "group_leave")
async def group_leave_action(callback: CallbackQuery):
    user_id = callback.from_user.id
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        await conn.execute('DELETE FROM group_members WHERE user_id = ?', (user_id,))
        await conn.commit()
    await callback.answer("🚪 غادرت المجموعة.", show_alert=True)
    await group_main_menu(callback)

@student_router.callback_query(F.data.startswith("g_view_mem_"))
async def view_group_member(callback: CallbackQuery):
    mem_id = int(callback.data.split("_")[3])
    
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        conn.row_factory = aiosqlite.Row
        async with conn.execute('SELECT full_name, total_points, dream_college, current_streak, dob FROM users WHERE user_id = ?', (mem_id,)) as c:
            u = await c.fetchone()
        async with conn.execute('SELECT SUM(minutes_studied) FROM study_history WHERE user_id = ?', (mem_id,)) as c:
            m = await c.fetchone()
            mins = m[0] if m and m[0] else 0
        async with conn.execute('SELECT achievement_id FROM user_achievements WHERE user_id = ?', (mem_id,)) as c:
            achs = await c.fetchall()

    if not u: return await callback.answer("⚠️ تعذر جلب البيانات.")
    
    ach_text = "لا يوجد أوسمة."
    if achs:
        ach_text = "\n".join([f"▪️ {ACHIEVEMENTS_DICT.get(r[0], 'وسام سري')}" for r in achs[:5]])
        if len(achs) > 5: ach_text += f"\n... و {len(achs)-5} أوسمة أخرى."

    age_str = "غير محدد"
    if u['dob']:
        try:
            b_date = datetime.strptime(u['dob'], "%Y-%m-%d").date()
            age_str = f"{date.today().year - b_date.year} سنة"
        except: pass

    text = (
        f"🔍 **بيانات العضو: {u['full_name']}**\n"
        f"━━━━━━━━━━━━━━\n"
        f"🎂 العمر: {age_str}\n"
        f"🛡️ الحلم: {u['dream_college'] or 'غير محدد'}\n"
        f"🔥 الستريك: {u['current_streak']} يوم\n"
        f"⏱️ الدراسة التراكمية: {mins} دقيقة\n"
        f"📊 النقاط: {u['total_points']} نقطة\n\n"
        f"🏆 **أبرز الأوسمة:**\n{ach_text}"
    )
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 رجوع للمجموعة", callback_data="group_menu", style="primary"))
    await callback.message.edit_text(text, reply_markup=builder.as_markup())

# ==========================================
# 🔥 4.3 السشن الدراسي الجماعي (رزالة الكسالى)
# ==========================================
@student_router.callback_query(F.data.startswith("g_sess_start_"))
async def g_sess_start(callback: CallbackQuery, state: FSMContext):
    g_id = int(callback.data.split("_")[3])
    await state.update_data(g_id=g_id)
    await callback.message.edit_text("⏱️ كم دقيقة تريد أن يدرس أعضاء المجموعة؟ (مثال: 50)")
    await state.set_state(GroupTimerStates.wait_study)

@student_router.message(GroupTimerStates.wait_study)
async def g_sess_s2(message: Message, state: FSMContext):
    if not message.text.isdigit(): return await message.answer("⚠️ أرقام فقط!")
    await state.update_data(sm=int(message.text))
    await message.answer("☕ وكم دقيقة وقت الاستراحة للمجموعة؟ (مثال: 10)")
    await state.set_state(GroupTimerStates.wait_rest)

@student_router.message(GroupTimerStates.wait_rest)
async def g_sess_s3(message: Message, state: FSMContext):
    if not message.text.isdigit(): return await message.answer("⚠️ أرقام فقط!")
    d = await state.get_data()
    study_m, rest_m, g_id = d['sm'], int(message.text), d['g_id']
    user_id = message.from_user.id
    await state.clear()
    
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT full_name FROM users WHERE user_id = ?', (user_id,)) as c:
            creator_name = (await c.fetchone())[0]
        async with conn.execute('SELECT user_id FROM group_members WHERE group_id = ?', (g_id,)) as c:
            members = await c.fetchall()

    session_id = uuid.uuid4().hex
    async with aiosqlite.connect('users.db') as conn:
        await conn.execute('INSERT OR REPLACE INTO study_timers (user_id, study_minutes, rest_minutes, current_mode) VALUES (?,?,?,?)',
                         (user_id, study_m, rest_m, session_id))
        await conn.commit()
    asyncio.create_task(run_background_timer(message.bot, user_id, study_m, rest_m, session_id))
    await message.answer(f"🚀 **بدأ السشن الجماعي!**\nتم إشعار أعضاء مجموعتك للانضمام.")

    for m in members:
        mem_id = m[0]
        if mem_id != user_id:
            builder = InlineKeyboardBuilder()
            builder.row(InlineKeyboardButton(text="✅ انضمام للسشن الجماعي", callback_data=f"join_gs_{study_m}_{rest_m}", style="success"))
            try: await message.bot.send_message(mem_id, f"🔥 **سشن جماعي!**\nصديقك ({creator_name}) بدأ سشن دراسي للمجموعة ({study_m} دقيقة).\nتشارك وياهم؟", reply_markup=builder.as_markup())
            except: pass

    asyncio.create_task(lazy_group_check(message.bot, g_id, study_m))

@student_router.callback_query(F.data.startswith("join_gs_"))
async def join_group_session(callback: CallbackQuery):
    parts = callback.data.split("_")
    study_m, rest_m = int(parts[2]), int(parts[3])
    user_id = callback.from_user.id
    session_id = uuid.uuid4().hex
    
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        await conn.execute('INSERT OR REPLACE INTO study_timers (user_id, study_minutes, rest_minutes, current_mode) VALUES (?,?,?,?)',
                         (user_id, study_m, rest_m, session_id))
        await conn.commit()
    
    await callback.message.edit_text(f"🚀 **انضممت للسشن الجماعي!**\nالدراسة: {study_m} دقيقة.\nركز الآن ولا تخذل أصدقاءك!")
    asyncio.create_task(run_background_timer(callback.bot, user_id, study_m, rest_m, session_id))

async def lazy_group_check(bot: Bot, group_id: int, study_m: int):
    await asyncio.sleep((study_m * 60) / 2)
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT user_id FROM group_members WHERE group_id = ?', (group_id,)) as c:
            members = await c.fetchall()
            
        for m in members:
            uid = m[0]
            async with conn.execute('SELECT current_mode FROM study_timers WHERE user_id = ?', (uid,)) as c2:
                mode = await c2.fetchone()
            if not mode or mode[0] == 'stopped':
                try: await bot.send_message(uid, "👀 **يا كسول!**\nربعك بالمجموعة صارلهم فترة يدرسون ومندمجين، وأنت كاعد تتصفح وتضيع وقت! كوم افتح كتابك! 😠📚")
                except: pass

# ==========================================
# 📊 5. نظام "حسابي" (The Profile)
# ==========================================
@student_router.callback_query(F.data == "my_account")
async def show_profile_dashboard(callback: CallbackQuery):
    user_id = callback.from_user.id
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        conn.row_factory = aiosqlite.Row
        async with conn.execute('SELECT * FROM users WHERE user_id = ?', (user_id,)) as cursor:
            u = await cursor.fetchone()
            
    age_str = "غير محدد"
    if u['dob']:
        try:
            b_date = datetime.strptime(u['dob'], "%Y-%m-%d").date()
            today = date.today()
            years = today.year - b_date.year - ((today.month, today.day) < (b_date.month, b_date.day))
            months = (today.month - b_date.month) % 12
            days = abs(today.day - b_date.day)
            age_str = f"{years} سنة، {months} شهر، {days} يوم"
        except: pass

    pts = u['total_points']
    title = "طالب سادس 🎒"
    if pts > 100: title = "مشروع بطل 🦾"
    if pts > 300: title = "قاهر الوزاري ⚔️"
    if pts > 700: title = "أسطورة العراق 👑"

    prof_text = (
        f"👤 **هويتك الدراسية الرقمية**\n"
        f"━━━━━━━━━━━━━━\n"
        f"📛 **الاسم:** {u['full_name']}\n"
        f"🎖️ **اللقب الحالي:** {title}\n"
        f"🎂 **العمر الدقيق:** {age_str}\n"
        f"🛡️ **درع الحلم:** {u['dream_college'] or 'لم يحدد'}\n"
        f"━━━━━━━━━━━━━━\n"
        f"🔥 **الستريك الدراسي:** {u['current_streak']} يوم متواصل\n"
        f"📊 **مجموع النقاط:** {pts} نقطة\n"
        f"━━━━━━━━━━━━━━\n"
    )
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="📈 التقرير الأسبوعي", callback_data="view_weekly", style="primary"))
    builder.row(InlineKeyboardButton(text="🏆 أوسمتي وإنجازاتي", callback_data="view_achievements", style="success"))
    builder.row(InlineKeyboardButton(text="✉️ كبسولة الزمن", callback_data="capsule_menu", style="primary"))
    builder.row(InlineKeyboardButton(text="🔙 العودة", callback_data="back_to_main", style="danger"))
    
    await callback.message.edit_text(prof_text, reply_markup=builder.as_markup(), parse_mode="Markdown")

@student_router.callback_query(F.data == "view_weekly")
async def show_weekly_report(callback: CallbackQuery):
    user_id = callback.from_user.id
    seven_days_ago = (date.today() - timedelta(days=7)).isoformat()
    
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT SUM(minutes_studied) FROM study_history WHERE user_id = ? AND session_date >= ?', (user_id, seven_days_ago)) as c:
            study_res = await c.fetchone()
            total_minutes = study_res[0] if study_res and study_res[0] else 0
            
        async with conn.execute('SELECT COUNT(*) FROM student_tasks WHERE user_id = ? AND is_completed = 1 AND created_at >= ?', (user_id, seven_days_ago)) as c:
            tasks_res = await c.fetchone()
            completed_tasks = tasks_res[0] if tasks_res else 0
            
    report_text = (
        "📊 **حصادك الأسبوعي (آخر 7 أيام)**\n"
        "━━━━━━━━━━━━━━\n"
        f"⏱️ **وقت التركيز:** {total_minutes} دقيقة\n"
        f"✔️ **المهام المنجزة:** {completed_tasks} مهمة\n\n"
        "✨ استمر يا بطل، كل دقيقة تقربك من حلمك!"
    )
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 رجوع لحسابي", callback_data="my_account", style="primary"))
    await callback.message.edit_text(report_text, reply_markup=builder.as_markup())

@student_router.callback_query(F.data == "view_achievements")
async def show_achievements(callback: CallbackQuery):
    user_id = callback.from_user.id
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        await conn.execute('INSERT OR IGNORE INTO user_achievements (user_id, achievement_id) VALUES (?, ?)', (user_id, "a1"))
        await conn.commit()
        async with conn.execute('SELECT achievement_id FROM user_achievements WHERE user_id = ?', (user_id,)) as c:
            user_achs = await c.fetchall()
    
    ach_list = [row[0] for row in user_achs]
    text = "🏆 **أوسمتي وإنجازاتي**\n━━━━━━━━━━━━━━\n"
    
    if not ach_list: text += "لم تحصل على أي وسام بعد. ابدأ بالدراسة لاستكشاف الأوسمة!"
    else:
        for ach_id in ach_list:
            if ach_id in ACHIEVEMENTS_DICT:
                text += f"▪️ {ACHIEVEMENTS_DICT[ach_id]}\n"
                
    text += f"\n📊 الإجمالي: {len(ach_list)} / 50"
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 رجوع لحسابي", callback_data="my_account", style="primary"))
    await callback.message.edit_text(text, reply_markup=builder.as_markup())

# ==========================================
# ⚙️ 6. نظام الإعدادات
# ==========================================
@student_router.callback_query(F.data == "settings_menu")
async def show_settings(callback: CallbackQuery):
    user_id = callback.from_user.id
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        conn.row_factory = aiosqlite.Row
        async with conn.execute('SELECT tough_mode, show_in_leaderboard, daily_alerts FROM users WHERE user_id = ?', (user_id,)) as cursor:
            u = await cursor.fetchone()

    t_stat = "✅ مفعل" if u['tough_mode'] == 1 else "❌ معطل"
    l_stat = "✅ ظاهر" if u['show_in_leaderboard'] == 1 else "❌ مخفي"
    a_stat = "✅ مفعلة" if u['daily_alerts'] == 1 else "❌ معطلة"

    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✍️ تعديل الاسم", callback_data="set_edit_name", style="primary"),
        InlineKeyboardButton(text="🎂 تعديل المواليد", callback_data="set_edit_dob", style="primary")
    )
    builder.row(InlineKeyboardButton(text="🛡️ تحديد كلية الأحلام", callback_data="set_edit_dream", style="success"))
    builder.row(InlineKeyboardButton(text=f"😠 وضع الرزالة: {t_stat}", callback_data="tog_tough", style="danger"))
    builder.row(InlineKeyboardButton(text=f"🏆 ظهورك بالأوائل: {l_stat}", callback_data="tog_lead", style="primary"))
    builder.row(InlineKeyboardButton(text=f"🔔 التحفيز والتنبيهات: {a_stat}", callback_data="tog_alert", style="success"))
    builder.row(InlineKeyboardButton(text="🔙 العودة للقائمة", callback_data="back_to_main", style="primary"))
    
    await callback.message.edit_text("⚙️ **لوحة التحكم الشخصية:**\nاضبط إعداداتك وميزات البوت من هنا 👇", reply_markup=builder.as_markup())

@student_router.callback_query(F.data.startswith("tog_"))
async def toggle_settings_logic(callback: CallbackQuery):
    action = callback.data.split("_")[1]
    col = "tough_mode" if action == "tough" else "show_in_leaderboard" if action == "lead" else "daily_alerts"
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        await conn.execute(f'UPDATE users SET {col} = 1 - {col} WHERE user_id = ?', (callback.from_user.id,))
        await conn.commit()
    await show_settings(callback)

@student_router.callback_query(F.data == "set_edit_name")
async def edit_name_start(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text("✍️ أرسل اسمك الثلاثي الجديد الآن:")
    await state.set_state(SettingsStates.wait_edit_name)

@student_router.message(SettingsStates.wait_edit_name)
async def edit_name_save(message: Message, state: FSMContext):
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        await conn.execute('UPDATE users SET full_name = ? WHERE user_id = ?', (message.text, message.from_user.id))
        await conn.commit()
    await state.clear()
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 العودة للإعدادات", callback_data="settings_menu", style="primary"))
    await message.answer("✅ تم تحديث اسمك بنجاح!", reply_markup=builder.as_markup())

@student_router.callback_query(F.data == "set_edit_dob")
async def edit_dob_start(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text("🎂 أرسل تاريخ ميلادك الجديد (يوم/شهر/سنة)\nمثال: 15/08/2006")
    await state.set_state(SettingsStates.wait_edit_dob)

@student_router.message(SettingsStates.wait_edit_dob)
async def edit_dob_save(message: Message, state: FSMContext):
    try:
        birth_date = datetime.strptime(message.text, "%d/%m/%Y").date()
        import aiosqlite
        async with aiosqlite.connect('users.db') as conn:
            await conn.execute('UPDATE users SET dob = ? WHERE user_id = ?', (birth_date.isoformat(), message.from_user.id))
            await conn.commit()
        await state.clear()
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="🔙 العودة للإعدادات", callback_data="settings_menu", style="primary"))
        await message.answer("✅ تم تحديث المواليد بنجاح!", reply_markup=builder.as_markup())
    except ValueError:
        await message.answer("⚠️ الصيغة خطأ! يرجى إرسالها هكذا: 15/08/2006")

@student_router.callback_query(F.data == "set_edit_dream")
async def ask_dream(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text("🛡️ أرسل اسم الكلية التي تحلم بها (مثال: طب جامعة بغداد):")
    await state.set_state(SettingsStates.wait_edit_dream)

@student_router.message(SettingsStates.wait_edit_dream)
async def save_dream(message: Message, state: FSMContext):
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        await conn.execute('UPDATE users SET dream_college = ? WHERE user_id = ?', (message.text, message.from_user.id))
        await conn.commit()
    await state.clear()
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 العودة للإعدادات", callback_data="settings_menu", style="primary"))
    await message.answer("✅ تم تحديث درع الحلم!", reply_markup=builder.as_markup())

# ==========================================
# ⏱️ 7. نظام سشن دراسي (مؤقت بومودورو الفردي)
# ==========================================
@student_router.callback_query(F.data == "timer_menu")
async def timer_main_menu(callback: CallbackQuery):
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="▶️ بدء سشن دراسي", callback_data="timer_start_custom", style="success"))
    builder.row(InlineKeyboardButton(text="⏹️ إيقاف المؤقت", callback_data="timer_cancel", style="danger"))
    builder.row(InlineKeyboardButton(text="🔙 العودة للقائمة", callback_data="back_to_main", style="primary"))
    await callback.message.edit_text("⏱️ **سشن دراسي (بومودورو)**\n━━━━━━━━━━━━━━\nحدد وقت دراستك واستراحتك وسينبهك البوت.", reply_markup=builder.as_markup())

@student_router.callback_query(F.data == "timer_start_custom")
async def timer_ask_study(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text("⏱️ كم دقيقة تريد أن تدرس؟ (أرسل رقماً فقط)")
    await state.set_state(StudyTimerStates.wait_study_time)

@student_router.message(StudyTimerStates.wait_study_time)
async def timer_ask_rest(message: Message, state: FSMContext):
    if not message.text.isdigit(): return await message.answer("⚠️ أرقام فقط!")
    await state.update_data(study_m=int(message.text))
    await message.answer("☕ وكم دقيقة تريد الاستراحة؟")
    await state.set_state(StudyTimerStates.wait_rest_time)

@student_router.message(StudyTimerStates.wait_rest_time)
async def timer_start_process(message: Message, state: FSMContext):
    if not message.text.isdigit(): return await message.answer("⚠️ أرقام فقط!")
    d = await state.get_data()
    study_m, rest_m = d['study_m'], int(message.text)
    user_id = message.from_user.id
    await state.clear()
    
    session_id = uuid.uuid4().hex
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        await conn.execute('INSERT OR REPLACE INTO study_timers (user_id, study_minutes, rest_minutes, current_mode) VALUES (?,?,?,?)',
                         (user_id, study_m, rest_m, session_id))
        await conn.commit()
    
    await message.answer(f"🚀 **بدأ السشن الدراسي!**\n📚 دراسة: {study_m} دقيقة.\n☕ ريست: {rest_m} دقيقة.\nركز الآن!")
    asyncio.create_task(run_background_timer(message.bot, user_id, study_m, rest_m, session_id))

async def run_background_timer(bot: Bot, user_id: int, study_m: int, rest_m: int, session_id: str):
    await asyncio.sleep(study_m * 60)
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT current_mode FROM study_timers WHERE user_id = ?', (user_id,)) as c:
            row = await c.fetchone()
            if not row or row[0] != session_id: return 
        
        await conn.execute('INSERT INTO study_history (user_id, minutes_studied) VALUES (?, ?)', (user_id, study_m))
        await conn.commit()
            
    try: await bot.send_message(user_id, f"🎉 **عاشت ايدك يا بطل!**\nخلصت {study_m} دقيقة دراسة بتركيز.\n\n☕ **بدأ وقت الريست ({rest_m} دقيقة).**")
    except: return

    await asyncio.sleep(rest_m * 60)
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT current_mode FROM study_timers WHERE user_id = ?', (user_id,)) as c:
            row = await c.fetchone()
            if not row or row[0] != session_id: return
            
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔄 نعيد نكمل؟", callback_data="timer_restart", style="success"))
    builder.row(InlineKeyboardButton(text="⏹️ إلغاء", callback_data="timer_cancel", style="danger"))
    try: await bot.send_message(user_id, "🔔 **انتهى وقت الريست!**\nشنو خطتك هسه يا وحش؟", reply_markup=builder.as_markup())
    except: pass

@student_router.callback_query(F.data == "timer_restart")
async def timer_restart_same(callback: CallbackQuery):
    user_id = callback.from_user.id
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT study_minutes, rest_minutes FROM study_timers WHERE user_id = ?', (user_id,)) as c:
            row = await c.fetchone()
    if row:
        session_id = uuid.uuid4().hex
        async with aiosqlite.connect('users.db') as conn:
            await conn.execute('UPDATE study_timers SET current_mode = ? WHERE user_id = ?', (session_id, user_id))
            await conn.commit()
        asyncio.create_task(run_background_timer(callback.bot, user_id, row[0], row[1], session_id))
        await callback.message.edit_text(f"✅ **تم إعادة السشن!**\n📚 دراسة: {row[0]} دقيقة | ☕ ريست: {row[1]} دقيقة.")
    else:
        await callback.answer("⚠️ لا يوجد سشن سابق.")

@student_router.callback_query(F.data == "timer_cancel")
async def timer_cancel_active(callback: CallbackQuery):
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        await conn.execute("UPDATE study_timers SET current_mode = 'stopped' WHERE user_id = ?", (callback.from_user.id,))
        await conn.commit()
    await callback.answer("⏹️ تم إيقاف السشن الدراسي.", show_alert=True)
    await timer_main_menu(callback)

# ==========================================
# 📝 8. نظام جدول المهام (To-Do List)
# ==========================================
@student_router.callback_query(F.data == "todo_menu")
async def show_todo_list(callback: CallbackQuery):
    user_id = callback.from_user.id
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT id, task_text, is_completed FROM student_tasks WHERE user_id = ? ORDER BY is_completed ASC, id DESC LIMIT 10', (user_id,)) as c:
            tasks = await c.fetchall()
            
    text = "📝 **جدول المهام اليومية**\n━━━━━━━━━━━━━━\n"
    builder = InlineKeyboardBuilder()
    
    if not tasks: text += "✨ لم تقم بإضافة أي مهام بعد."
    else:
        for t in tasks:
            status = "✅" if t[2] == 1 else "⏳"
            text += f"{status} {t[1]}\n"
            if t[2] == 0: 
                builder.row(InlineKeyboardButton(text=f"✔️ إكمال: {t[1][:15]}...", callback_data=f"todo_done_{t[0]}", style="success"))
                
    builder.row(InlineKeyboardButton(text="➕ إضافة مهمة جديدة", callback_data="add_todo_task", style="primary"))
    builder.row(InlineKeyboardButton(text="🗑️ مسح المهام المكتملة", callback_data="todo_clear_done", style="danger"))
    builder.row(InlineKeyboardButton(text="🔙 العودة للقائمة", callback_data="back_to_main", style="primary"))
    
    await callback.message.edit_text(text, reply_markup=builder.as_markup(), parse_mode="Markdown")

@student_router.callback_query(F.data == "add_todo_task")
async def ask_todo_task(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text("📝 **أرسل المهمة التي تود إضافتها:**")
    await state.set_state(ToDoStates.wait_task)

@student_router.message(ToDoStates.wait_task)
async def save_todo_task(message: Message, state: FSMContext):
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        await conn.execute('INSERT INTO student_tasks (user_id, task_text) VALUES (?, ?)', (message.from_user.id, message.text))
        await conn.commit()
    await state.clear()
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data="todo_menu", style="primary"))
    await message.answer("✅ تم الإضافة للجدول!", reply_markup=builder.as_markup())

@student_router.callback_query(F.data.startswith("todo_done_"))
async def mark_todo_done(callback: CallbackQuery):
    task_id = int(callback.data.split("_")[2])
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        await conn.execute('UPDATE student_tasks SET is_completed = 1, completed_at = CURRENT_TIMESTAMP WHERE id = ?', (task_id,))
        await conn.commit()
    await callback.answer("✅ عفية بالبطل!", show_alert=True)
    await show_todo_list(callback)

@student_router.callback_query(F.data == "todo_clear_done")
async def clear_completed_todos(callback: CallbackQuery):
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        await conn.execute('DELETE FROM student_tasks WHERE user_id = ? AND is_completed = 1', (callback.from_user.id,))
        await conn.commit()
    await callback.answer("🗑️ تم تنظيف المهام.")
    await show_todo_list(callback)

# ==========================================
# 🎧 9. أجواء دراسية (Study Vibes)
# ==========================================
@student_router.callback_query(F.data == "study_vibes")
async def show_study_vibes(callback: CallbackQuery):
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT id, content_data FROM admin_dynamic_content WHERE content_type = "vibe_audio"') as c:
            audios = await c.fetchall()
            
    if not audios: return await callback.answer("⚠️ لا توجد مقاطع حالياً.", show_alert=True)
    
    builder = InlineKeyboardBuilder()
    for i, a in enumerate(audios):
        builder.row(InlineKeyboardButton(text=f"🎵 مقطع صوتي رقم {i+1}", callback_data=f"play_vibe_{a[0]}", style="success"))
    builder.row(InlineKeyboardButton(text="🔙 العودة للقائمة", callback_data="back_to_main", style="primary"))
    await callback.message.edit_text("🎧 **أجواء التركيز والدراسة:**\nاختر الصوت الذي يريحك 👇", reply_markup=builder.as_markup())

@student_router.callback_query(F.data.startswith("play_vibe_"))
async def play_vibe_audio(callback: CallbackQuery):
    v_id = int(callback.data.split("_")[2])
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT content_data FROM admin_dynamic_content WHERE id = ?', (v_id,)) as c:
            audio = await c.fetchone()
    if audio: await callback.message.answer_audio(audio[0], caption="🎧 قراءة ممتعة!")

# ==========================================
# ✉️ 10. كبسولة الزمن (Time Capsule)
# ==========================================
@student_router.callback_query(F.data == "capsule_menu")
async def show_capsule_menu(callback: CallbackQuery):
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT COUNT(*) FROM time_capsules WHERE user_id = ?', (callback.from_user.id,)) as c:
            count = (await c.fetchone())[0]
            
    text = (
        "✉️ **كبسولة الزمن السحرية**\n"
        "━━━━━━━━━━━━━━\n"
        "اكتب رسالة لنفسك وتصف تعبك ومخاوفك اليوم.\n"
        "لن تتمكن من رؤيتها إلا في **يوم إعلان النتائج**!\n\n"
        f"🔒 لديك حالياً: **{count}** كبسولة مغلقة."
    )
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="✍️ كتابة كبسولة جديدة", callback_data="cap_write_new", style="success"))
    builder.row(InlineKeyboardButton(text="🔙 العودة لحسابي", callback_data="my_account", style="primary"))
    await callback.message.edit_text(text, reply_markup=builder.as_markup())

@student_router.callback_query(F.data == "cap_write_new")
async def cap_ask_msg(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text("✍️ أرسل الآن رسالتك المستقبلية:")
    await state.set_state(CapsuleStates.wait_msg)

@student_router.message(CapsuleStates.wait_msg)
async def cap_save_msg(message: Message, state: FSMContext):
    open_date = "2026-08-15" 
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        await conn.execute('INSERT INTO time_capsules (user_id, message_text, open_date) VALUES (?, ?, ?)', (message.from_user.id, message.text, open_date))
        await conn.commit()
    await state.clear()
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 العودة", callback_data="my_account", style="primary"))
    await message.answer("🔒 **تم إغلاق الكبسولة بالشمع الأحمر!**", reply_markup=builder.as_markup())

# ==========================================
# 🤖 11. المساعد الدراسي الذكي (Vision AI)
# ==========================================
@student_router.callback_query(F.data == "ai_chat")
async def ai_interface_handler(callback: CallbackQuery, state: FSMContext):
    ai_text = (
        "🤖 **المساعد الدراسي الذكي (Vision AI)**\n"
        "━━━━━━━━━━━━━━\n"
        "أنا معلمك الخصوصي المتاح على مدار الساعة.\n"
        "📸 أرسل صورة لسؤال صعب أو ✍️ اكتب سؤالك نصياً وسأشرحه لك.\n\n"
        "💡 **بانتظار سؤالك..**"
    )
    await callback.message.edit_text(ai_text, reply_markup=back_kb(), parse_mode="Markdown")
    await state.set_state(AIState.waiting_for_question)

@student_router.message(AIState.waiting_for_question, F.text | F.photo)
async def handle_ai_request(message: Message, state: FSMContext):
    await message.bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING)
    url = "https://api.mistral.ai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {MISTRAL_API_KEY}", "Content-Type": "application/json"}
    prompt = f"أجب كخبير تعليمي عراقي فصيح ومحفز. {AI_SYSTEM_PROMPT}\nسؤال الطالب: {message.text or message.caption or ''}"
    
    try:
        if message.photo:
            file_obj = await message.bot.get_file(message.photo[-1].file_id)
            img_data = await message.bot.download_file(file_obj.file_path)
            img_b64 = base64.b64encode(img_data.read()).decode('utf-8')
            payload = {"model": "pixtral-12b-2409", "messages": [{"role": "user", "content": [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": f"data:image/jpeg;base64,{img_b64}"}]}]}
        else:
            payload = {"model": "mistral-small-latest", "messages": [{"role": "user", "content": prompt}]}
        
        response = await asyncio.to_thread(requests.post, url, headers=headers, json=payload, timeout=45)
        if response.status_code == 200:
            answer = response.json()['choices'][0]['message']['content']
            await message.answer(f"💎 **الجواب:**\n\n{answer}", reply_markup=back_kb(), parse_mode="Markdown")
        else:
            await message.answer("⚠️ السيرفر مشغول حالياً.", reply_markup=back_kb())
    except:
        await message.answer("⚠️ حدث خطأ تقني.", reply_markup=back_kb())
    await state.clear()

# ==========================================
# 📝 12. نظام الاختبارات والشجرة (محدث)
# ==========================================
@student_router.callback_query(F.data == "exams_menu")
async def show_subjects_list(callback: CallbackQuery):
    import aiosqlite
    async with aiosqlite.connect('exams.db') as conn:
        async with conn.execute('SELECT id, name FROM subjects') as cursor:
            subs = await cursor.fetchall()
            
    if not subs: return await callback.message.edit_text("⚠️ لا توجد امتحانات متاحة حالياً.", reply_markup=back_kb())
    
    builder = InlineKeyboardBuilder()
    for s in subs:
        builder.row(InlineKeyboardButton(text=f"📘 {s[1]}", callback_data=f"st_chaps_{s[0]}", style="primary"))
    builder.row(InlineKeyboardButton(text="🔙 العودة", callback_data="back_to_main", style="primary"))
    await callback.message.edit_text("📝 **مركز الاختبارات:**\nاختر المادة الدراسية:", reply_markup=builder.as_markup())

@student_router.callback_query(F.data.startswith("st_chaps_"))
async def show_chapters_list(callback: CallbackQuery):
    s_id = int(callback.data.split("_")[2])
    import aiosqlite
    async with aiosqlite.connect('exams.db') as conn:
        async with conn.execute('SELECT id, name FROM chapters WHERE subject_id = ?', (s_id,)) as cursor:
            chs = await cursor.fetchall()
        async with conn.execute('SELECT id, name FROM quizzes WHERE subject_id = ?', (s_id,)) as cursor:
            qzs = await cursor.fetchall()
            
    builder = InlineKeyboardBuilder()
    for ch in chs: builder.row(InlineKeyboardButton(text=f"📑 {ch[1]}", callback_data=f"st_tops_{ch[0]}", style="primary"))
    for q in qzs: builder.row(InlineKeyboardButton(text=f"✍️ {q[1]} (شامل)", callback_data=f"st_start_{q[0]}", style="success"))
    builder.row(InlineKeyboardButton(text="🔙 العودة", callback_data="exams_menu", style="primary"))
    await callback.message.edit_text("📂 **الفصول:**", reply_markup=builder.as_markup())

@student_router.callback_query(F.data.startswith("st_tops_"))
async def show_topics_list(callback: CallbackQuery):
    c_id = int(callback.data.split("_")[2])
    import aiosqlite
    async with aiosqlite.connect('exams.db') as conn:
        async with conn.execute('SELECT id, name FROM topics WHERE chapter_id = ?', (c_id,)) as cursor:
            tops = await cursor.fetchall()
        async with conn.execute('SELECT id, name FROM quizzes WHERE chapter_id = ?', (c_id,)) as cursor:
            qzs = await cursor.fetchall()
            
    builder = InlineKeyboardBuilder()
    for t in tops: builder.row(InlineKeyboardButton(text=f"📌 {t[1]}", callback_data=f"st_quiz_{t[0]}", style="primary"))
    for q in qzs: builder.row(InlineKeyboardButton(text=f"✍️ {q[1]} (شامل)", callback_data=f"st_start_{q[0]}", style="success"))
    builder.row(InlineKeyboardButton(text="🔙 العودة", callback_data="exams_menu", style="primary"))
    await callback.message.edit_text("📌 **اختر الموضوع:**", reply_markup=builder.as_markup())

@student_router.callback_query(F.data.startswith("st_quiz_"))
async def show_topic_quizzes(callback: CallbackQuery):
    t_id = int(callback.data.split("_")[2])
    import aiosqlite
    async with aiosqlite.connect('exams.db') as conn:
        async with conn.execute('SELECT id, name FROM quizzes WHERE topic_id = ?', (t_id,)) as cursor:
            qzs = await cursor.fetchall()
            
    if not qzs: return await callback.answer("⚠️ لا توجد امتحانات في هذا الموضوع حالياً.", show_alert=True)
            
    builder = InlineKeyboardBuilder()
    for q in qzs: builder.row(InlineKeyboardButton(text=f"✍️ {q[1]}", callback_data=f"st_start_{q[0]}", style="success"))
    builder.row(InlineKeyboardButton(text="🔙 العودة", callback_data="exams_menu", style="primary"))
    await callback.message.edit_text("✍️ **الاختبارات:**", reply_markup=builder.as_markup())

@student_router.callback_query(F.data.startswith("st_start_"))
async def start_exam_engine(callback: CallbackQuery, state: FSMContext):
    q_id = int(callback.data.split("_")[2])
    import aiosqlite
    async with aiosqlite.connect('exams.db') as conn:
        async with conn.execute('SELECT name FROM quizzes WHERE id = ?', (q_id,)) as cursor:
            q_res = await cursor.fetchone()
        async with conn.execute('SELECT id, question_text, correct_answer, wrong1, wrong2, wrong3 FROM questions WHERE quiz_id = ?', (q_id,)) as cursor:
            qs = await cursor.fetchall()
            
    if not qs or not q_res: return await callback.answer("⚠️ لا توجد أسئلة مضافة في هذا الامتحان حالياً.", show_alert=True)
    
    # حفظ تقرير الامتحان
    exam_report = []
    
    await state.update_data(questions=qs, current_index=0, score=0, quiz_name=q_res[0], step_id="", exam_report=exam_report)
    await state.set_state(ExamSession.active)
    await trigger_next_question(callback.message, state)

async def trigger_next_question(message: Message, state: FSMContext):
    d = await state.get_data()
    qs, idx = d['questions'], d['current_index']
    
    if idx >= len(qs):
        score, total, qn = d['score'], len(qs), d['quiz_name']
        report = d['exam_report']
        
        import aiosqlite
        async with aiosqlite.connect('exams.db') as conn:
            await conn.execute('INSERT INTO scores_history (user_id, exam_type, score, total_questions) VALUES (?,?,?,?)', 
                             (message.chat.id, qn, score, total))
            await conn.commit()
        await state.clear()
        
        # تجهيز تقرير الأخطاء
        report_text = f"🏁 **انتهى الاختبار: {qn}**\n\n📊 درجتك النهائية: **{score} من {total}**\n━━━━━━━━━━━━━━\n"
        if score == total:
            report_text += "🏆 **عاش! جاوبت كل الأسئلة صح! أنت بطل.**\n"
        else:
            report_text += "🔍 **مراجعة أخطائك:**\n"
            for r in report:
                report_text += f"❌ {r['q_text']}\n✅ الصح: {r['correct']}\n\n"
                
        return await message.edit_text(report_text, reply_markup=back_kb(), parse_mode="Markdown")
    
    q = qs[idx]
    opts = [q[2], q[3], q[4], q[5]]
    random.shuffle(opts)
    await state.update_data(current_question_text=q[1], current_correct=q[2], current_options=opts)
    
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=str(opts[0]), callback_data=f"ans_0", style="primary"), InlineKeyboardButton(text=str(opts[1]), callback_data="ans_1", style="primary"))
    builder.row(InlineKeyboardButton(text=str(opts[2]), callback_data="ans_2", style="primary"), InlineKeyboardButton(text=str(opts[3]), callback_data="ans_3", style="primary"))
    builder.row(InlineKeyboardButton(text="❌ إنهاء الاختبار", callback_data="back_to_main", style="danger"))
    await message.edit_text(f"❓ **سؤال {idx + 1} من {len(qs)}:**\n\n{q[1]}", reply_markup=builder.as_markup())

@student_router.callback_query(ExamSession.active, F.data.startswith("ans_"))
async def process_exam_answer(callback: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    sel = int(callback.data.split("_")[1])
    is_correct = (d['current_options'][sel] == d['current_correct'])
    
    if is_correct: 
        await state.update_data(score=d['score'] + 1)
    else:
        # إضافة للتقرير لو جاوب خطأ
        report = d['exam_report']
        report.append({"q_text": d['current_question_text'], "correct": d['current_correct']})
        await state.update_data(exam_report=report)
    
    step_id = str(uuid.uuid4())
    await state.update_data(step_id=step_id)
    
    res_msg = "✅ **إجابة صحيحة!**" if is_correct else f"❌ **إجابة خاطئة!**\nالصح: **{d['current_correct']}**"
    
    if not is_correct:
        import aiosqlite
        async with aiosqlite.connect('users.db') as conn:
            async with conn.execute('SELECT tough_mode, dream_college FROM users WHERE user_id = ?', (callback.from_user.id,)) as c:
                u_mode = await c.fetchone()
                if u_mode and u_mode[0] == 1:
                    dream = u_mode[1] or "حلمك"
                    async with conn.execute('SELECT content_data FROM admin_dynamic_content WHERE content_type="insult" ORDER BY RANDOM() LIMIT 1') as c_ins:
                        insult = await c_ins.fetchone()
                        if insult: res_msg += f"\n\n😠 **البوت:** {insult[0]}\n(تذكر هدفك: {dream}!)"

    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="السؤال التالي ➡️", callback_data="go_next_q", style="primary"))
    
    for i in range(3, 0, -1):
        curr_d = await state.get_data()
        if curr_d.get('step_id') != step_id: return 
        try: await callback.message.edit_text(f"{res_msg}\n\n⏳ التالي تلقائياً خلال: **{i}**", reply_markup=builder.as_markup(), parse_mode="Markdown")
        except: pass
        await asyncio.sleep(1)

    curr_d = await state.get_data()
    if curr_d.get('step_id') == step_id:
        await state.update_data(current_index=curr_d['current_index'] + 1)
        await trigger_next_question(callback.message, state)

@student_router.callback_query(ExamSession.active, F.data == "go_next_q")
async def manual_next_handler(callback: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    await state.update_data(step_id="manual_skip")
    await state.update_data(current_index=d['current_index'] + 1)
    await trigger_next_question(callback.message, state)

# ==========================================
# 🏆 13. لوحة الأوائل الشاملة (أفراد + مجموعات)
# ==========================================
@student_router.callback_query(F.data == "leaderboard")
async def show_top_students(callback: CallbackQuery):
    await callback.bot.send_chat_action(chat_id=callback.message.chat.id, action=ChatAction.TYPING)
    user_id = callback.from_user.id
    
    user_points = {}
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn_u:
        async with conn_u.execute('SELECT user_id, full_name, total_points FROM users WHERE is_registered = 1 AND show_in_leaderboard = 1') as cursor:
            users_data = await cursor.fetchall()
            for uid, name, points in users_data:
                user_points[uid] = {"name": name, "points": points, "exam_score": 0}

    async with aiosqlite.connect('exams.db') as conn_e:
        async with conn_e.execute('SELECT user_id, SUM(max_s) FROM (SELECT user_id, MAX(score) as max_s FROM scores_history GROUP BY user_id, exam_type) GROUP BY user_id') as cursor:
            exam_data = await cursor.fetchall()
            for uid, e_score in exam_data:
                if uid in user_points: user_points[uid]["exam_score"] = e_score

    ind_board = []
    for uid, data in user_points.items():
        total = data["points"] + data["exam_score"]
        ind_board.append({"uid": uid, "name": data["name"], "score": total})
            
    ind_board = sorted(ind_board, key=lambda x: x['score'], reverse=True)
    top_5_ind = ind_board[:5]
    
    my_rank = "مخفي أو غير مصنف"
    for i, u in enumerate(ind_board, 1):
        if u['uid'] == user_id:
            my_rank = str(i)
            break

    top_5_groups = []
    my_group_rank = "لا يوجد"
    
    async with aiosqlite.connect('users.db') as conn:
        try:
            query_g = '''
                SELECT sg.id, sg.name, SUM(u.total_points) 
                FROM study_groups sg
                JOIN group_members gm ON sg.id = gm.group_id
                JOIN users u ON gm.user_id = u.user_id
                GROUP BY sg.id
            '''
            async with conn.execute(query_g) as c:
                groups_data = await c.fetchall()
                
            groups_scores = []
            for g in groups_data:
                g_id, g_name, g_pts = g
                g_ex = 0
                async with conn.execute('SELECT user_id FROM group_members WHERE group_id = ?', (g_id,)) as c2:
                    members = await c2.fetchall()
                for m in members:
                    if m[0] in user_points: g_ex += user_points[m[0]]['exam_score']
                
                total_g = (g_pts or 0) + g_ex
                groups_scores.append({"id": g_id, "name": g_name, "score": total_g})
                
            groups_scores = sorted(groups_scores, key=lambda x: x['score'], reverse=True)
            top_5_groups = groups_scores[:5]
            
            async with conn.execute('SELECT group_id FROM group_members WHERE user_id = ?', (user_id,)) as c:
                my_g = await c.fetchone()
            if my_g:
                for i, g in enumerate(groups_scores, 1):
                    if g['id'] == my_g[0]:
                        my_group_rank = str(i)
                        break
        except: pass

    text = "🏆 **لوحة أوائل العراق في بيت السادس** 🇮🇶\n━━━━━━━━━━━━━━\n"
    text += "👤 **أفضل 5 طـلاب (فردي):**\n"
    if not top_5_ind: text += "لا يوجد متصدرين بعد.\n"
    for i, s in enumerate(top_5_ind, 1):
        medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else "🔹"
        link = f"[{s['name']}](tg://user?id={s['uid']})"
        text += f"{medal} {i}. {link} - `{s['score']}` نقطة\n"

    text += "\n👥 **أفضل 5 مجموعات دراسية:**\n"
    if not top_5_groups: text += "لا توجد مجموعات متصدرة بعد.\n"
    for i, g in enumerate(top_5_groups, 1):
        medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else "🔹"
        text += f"{medal} {i}. مجموعة **{g['name']}** - `{g['score']}` نقطة\n"

    text += f"━━━━━━━━━━━━━━\n"
    text += f"📌 **تسلسلك الفردي:** {my_rank}\n"
    text += f"📌 **تسلسل مجموعتك:** {my_group_rank}\n"
            
    await callback.message.edit_text(text, reply_markup=back_kb(), parse_mode="Markdown")

# ==========================================
# ℹ️ 15. عن البوت (الديناميكي)
# ==========================================
@student_router.callback_query(F.data == "about_bot")
async def show_about_bot_dynamic(callback: CallbackQuery):
    import aiosqlite
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT id, btn_title FROM about_bot_buttons') as cursor:
            btns_data = await cursor.fetchall()
            
    builder = InlineKeyboardBuilder()
    settings = load_settings()
    
    # 1. إضافة أزرار الروابط (URL) اللي ضافها الأدمن
    url_btns = settings.get('about_url_buttons', [])
    for u_btn in url_btns:
        builder.row(InlineKeyboardButton(text=u_btn['title'], url=u_btn['url']))
        
    # 2. إضافة الأزرار الديناميكية (اللي تفتح كليشة من البوت)
    for b in btns_data:
        builder.row(InlineKeyboardButton(text=b[1], callback_data=f"abt_view_{b[0]}", style="primary"))
        
    builder.row(InlineKeyboardButton(text="🔙 العودة", callback_data="back_to_main", style="danger"))
    
    # 3. جلب محتوى (عن البوت) النصي والصوري
    about_text = settings.get('about_text', "ℹ️ **عن منصة بيت السادس التعليمية:**")
    about_media = settings.get('about_media')
    about_media_type = settings.get('about_media_type')

    # 4. عرض المحتوى (إذا اكو صورة/فيديو راح يمسح الرسالة القديمة ويدز الميديا)
    if about_media:
        await callback.message.delete()
        if about_media_type == 'photo':
            await callback.message.answer_photo(photo=about_media, caption=about_text, reply_markup=builder.as_markup(), parse_mode="Markdown")
        elif about_media_type == 'video':
            await callback.message.answer_video(video=about_media, caption=about_text, reply_markup=builder.as_markup(), parse_mode="Markdown")
    else:
        await callback.message.edit_text(about_text, reply_markup=builder.as_markup(), parse_mode="Markdown")

# ==========================================
# ⏰ 16. الجدولة التلقائية للتحفيز والرزالة
# ==========================================
@student_router.startup()
async def start_background_jobs(bot: Bot):
    asyncio.create_task(daily_scheduler(bot))

async def daily_scheduler(bot: Bot):
    while True:
        now = datetime.now()
        
        # التحفيز الصباحي
        if now.hour == 8 and now.minute < 30:
            import aiosqlite
            async with aiosqlite.connect('users.db') as conn:
                async with conn.execute("SELECT content_data FROM admin_dynamic_content WHERE content_type='motivation' ORDER BY RANDOM() LIMIT 1") as c:
                    mot = await c.fetchone()
                if mot:
                    async with conn.execute("SELECT user_id FROM users WHERE daily_alerts=1") as c:
                        users = await c.fetchall()
                    for u in users:
                        try: await bot.send_message(u[0], f"🌅 **إشراقة الصباح:**\n\n{mot[0]}")
                        except: pass
            await asyncio.sleep(3600)

        # رزالة الغائبين
        elif now.hour == 20 and now.minute < 30:
            two_days_ago = (date.today() - timedelta(days=2)).isoformat()
            import aiosqlite
            async with aiosqlite.connect('users.db') as conn:
                async with conn.execute("SELECT content_data FROM admin_dynamic_content WHERE content_type='insult' ORDER BY RANDOM() LIMIT 1") as c:
                    ins = await c.fetchone()
                if ins:
                    async with conn.execute("SELECT user_id, dream_college FROM users WHERE tough_mode=1 AND (last_active_date <= ? OR last_active_date IS NULL)", (two_days_ago,)) as c:
                        lazy_users = await c.fetchall()
                    for u in lazy_users:
                        dream = u[1] or "حلمك"
                        try: await bot.send_message(u[0], f"😠 **وينك غايب صارلك فترة؟!**\n\n{ins[0]}\n(تذكر هدفك: {dream})")
                        except: pass
            await asyncio.sleep(3600)
            
        else:
            await asyncio.sleep(1800)