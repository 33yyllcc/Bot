# ==========================================
# 👑 ملف إدارة البوت (admin.py) - النسخة الملونة والمنقحة v14.2
# تم الإصلاح: إرجاع زر الإعدادات، إضافة روابط لقسم (عن البوت).
# التلوين: نظام ألوان احترافي (أزرق للأساسيات، أحمر للرجوع/الحذف، أخضر للإضافة).
# ==========================================
import asyncio
import random
import os
import sys
import psutil
import platform
import time
import json
from datetime import timedelta
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.utils.keyboard import InlineKeyboardBuilder

from config import FOUNDER_ID
import database as db

admin_router = Router()

# ==========================================
# ⚙️ إعدادات البوت الأساسية (bot_settings.json)
# ==========================================
SETTINGS_FILE = 'bot_settings.json'

def load_settings():
    if os.path.exists(SETTINGS_FILE):
        with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}

def save_settings(data):
    with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# ==========================================
# 📂 حالات الإدخال (FSM States)
# ==========================================
class AdminStates(StatesGroup):
    wait_msg_broadcast = State()
    wait_fwd_broadcast = State()

class DailyQStates(StatesGroup):
    text, correct, w1, w2, w3 = State(), State(), State(), State(), State()

class TreeManage(StatesGroup):
    wait_sub, wait_chap, wait_top, wait_quiz = State(), State(), State(), State()

class AddQ(StatesGroup):
    q_text, correct, w1, w2, w3 = State(), State(), State(), State(), State()

class AdminManage(StatesGroup):
    wait_for_admin_id, wait_for_role = State(), State()

class DynamicContentStates(StatesGroup):
    wait_motivation, wait_insult, wait_vibe_audio = State(), State(), State()

class DBBackupStates(StatesGroup):
    wait_for_db_file = State()

# حالات إعدادات البوت والاشتراك الإجباري وعن البوت
class SettingsFSM(StatesGroup):
    waiting_for_welcome = State()
    waiting_for_main_text = State() 
    waiting_for_about_us = State()
    waiting_for_about_url_title = State()
    waiting_for_about_url_link = State()
    waiting_for_channel_id = State()
    waiting_for_channel_url = State()
    waiting_for_channel_btn_text = State()
    waiting_for_forced_sub_text = State()

# حالات إضافة الأزرار الديناميكية
class AddButtonFSM(StatesGroup):
    waiting_for_name = State()
    waiting_for_color = State()
    waiting_for_action = State()
    waiting_for_url = State()
    waiting_for_position = State()

class AddContentFSM(StatesGroup):
    waiting_for_content = State()

# ==========================================
# 👑 1. لوحة تحكم المالك (منظمة ولونين)
# ==========================================
@admin_router.callback_query(F.data == "owner_panel")
async def show_owner_panel(callback: CallbackQuery, state: FSMContext):
    await state.clear() 
    if not await db.is_owner(callback.from_user.id, FOUNDER_ID):
        return await callback.answer("⚠️ هذه اللوحة مخصصة للمالكين فقط!", show_alert=True)

    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="📈 الإحصائيات", callback_data="owner_stats", style="primary"),
        InlineKeyboardButton(text="🖥️ السيرفر", callback_data="server_stats", style="primary")
    )
    builder.row(
        InlineKeyboardButton(text="📢 إذاعة رسالة", callback_data="broad_msg", style="primary"),
        InlineKeyboardButton(text="🔄 إذاعة توجيه", callback_data="broad_fwd", style="primary")
    )
    builder.row(
        InlineKeyboardButton(text="❓ نشر سؤال اليوم", callback_data="add_daily_q", style="primary"),
        InlineKeyboardButton(text="🛠️ إدارة الشجرة", callback_data="admin_panel", style="primary")
    )
    builder.row(
        InlineKeyboardButton(text="⚙️ الكادر والرتب", callback_data="staff_menu", style="primary"),
        InlineKeyboardButton(text="⚙️ الإعدادات والاشتراك", callback_data="settings_main", style="primary")
    )
    builder.row(
        InlineKeyboardButton(text="💾 سحب البيانات", callback_data="owner_backup", style="success"),
        InlineKeyboardButton(text="📤 رفع البيانات", callback_data="owner_restore", style="danger")
    )
    builder.row(InlineKeyboardButton(text="🔄 تحديث وإعادة تشغيل النظام", callback_data="owner_restart", style="danger"))
    builder.row(InlineKeyboardButton(text="🔙 الواجهة الرئيسية", callback_data="open_menu_0", style="danger"))
    
    owner_welcome = (
        "👑 **غرفة القيادة العليا (لوحة المالك)**\n"
        "━━━━━━━━━━━━━━\n"
        "مرحباً بك يا سيادة المالك في مركز التحكم."
    )
    await callback.message.edit_text(owner_welcome, reply_markup=builder.as_markup(), parse_mode="Markdown")

# ==========================================
# ⚙️ 2. لوحة الإعدادات الشاملة (الاشتراك، الترحيب، عن البوت)
# ==========================================
@admin_router.callback_query(F.data == "settings_main")
async def settings_main(call: CallbackQuery, state: FSMContext):
    await state.clear()
    if not await db.is_owner(call.from_user.id, FOUNDER_ID): return
    
    builder = InlineKeyboardBuilder()
    
    builder.row(
        InlineKeyboardButton(text="📝 الترحيب الأول", callback_data="set_welcome", style="primary"),
        InlineKeyboardButton(text="📝 الكليشة الرئيسية", callback_data="set_main_text", style="primary")
    )
    builder.row(InlineKeyboardButton(text="ℹ️ إعدادات قسم (عن البوت)", callback_data="set_about_us", style="primary"))
    builder.row(
        InlineKeyboardButton(text="📢 قنوات الاشتراك", callback_data="set_channels", style="primary"),
        InlineKeyboardButton(text="✍️ كليشة الاشتراك", callback_data="set_sub_text", style="primary")
    )
    builder.row(InlineKeyboardButton(text="🔙 الرجوع للوحة المالك", callback_data="owner_panel", style="danger"))
    
    text = "⚙️ **لوحة الإعدادات الشاملة:**\nاختر القسم الذي تود تعديله:"
    if call.message.photo or call.message.video or call.message.document:
        await call.message.delete()
        await call.message.answer(text, reply_markup=builder.as_markup(), parse_mode="Markdown")
    else:
        await call.message.edit_text(text, reply_markup=builder.as_markup(), parse_mode="Markdown")

# --- الترحيب والكليشة ---
@admin_router.callback_query(F.data == "set_welcome")
async def set_welcome_start(c: CallbackQuery, state: FSMContext):
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 إلغاء", callback_data="settings_main", style="danger"))
    await c.message.edit_text("✨ أرسل الترحيب الأول:", reply_markup=builder.as_markup())
    await state.set_state(SettingsFSM.waiting_for_welcome)

@admin_router.message(SettingsFSM.waiting_for_welcome)
async def save_welcome_msg(m: Message, state: FSMContext):
    s = load_settings()
    s['welcome_photo'] = m.photo[-1].file_id if m.photo else None
    s['welcome_text'] = m.caption if m.photo else m.text
    save_settings(s)
    await state.clear()
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 للإعدادات", callback_data="settings_main", style="primary"))
    await m.answer("✅ تم الحفظ!", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data == "set_main_text")
async def set_main_text_start(call: CallbackQuery, state: FSMContext):
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🗑 مسح (استرجاع الافتراضي)", callback_data="del_main_text", style="danger"))
    builder.row(InlineKeyboardButton(text="🔙 إلغاء", callback_data="settings_main", style="danger"))
    await call.message.edit_text("✨ **أرسل الكليشة الرئيسية الجديدة!**\n\n💡 ملاحظة: يمكنك كتابة `{name}` في أي مكان داخل النص لاستبدالها باسم الطالب.", reply_markup=builder.as_markup(), parse_mode="Markdown")
    await state.set_state(SettingsFSM.waiting_for_main_text)

@admin_router.message(SettingsFSM.waiting_for_main_text)
async def save_main_text(message: Message, state: FSMContext):
    settings = load_settings()
    settings['main_text'] = message.text
    save_settings(settings)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 رجوع للإعدادات", callback_data="settings_main", style="primary"))
    await message.answer("✅ **تم حفظ الكليشة الرئيسية بنجاح!**", reply_markup=builder.as_markup(), parse_mode="Markdown")
    await state.clear()

@admin_router.callback_query(F.data == "del_main_text")
async def delete_main_text(call: CallbackQuery, state: FSMContext):
    settings = load_settings()
    settings['main_text'] = None
    save_settings(settings)
    await call.answer("🗑 تم استرجاع الكليشة الافتراضية!", show_alert=True)
    await settings_main(call, state)

# --- الاشتراك الإجباري ---
@admin_router.callback_query(F.data == "set_sub_text")
async def set_sub_text_start(call: CallbackQuery, state: FSMContext):
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🗑 مسح الكليشة", callback_data="del_sub_text", style="danger"))
    builder.row(InlineKeyboardButton(text="🔙 إلغاء", callback_data="settings_main", style="danger"))
    await call.message.edit_text("✨ **أرسل كليشة الاشتراك الإجباري:**", reply_markup=builder.as_markup(), parse_mode="Markdown")
    await state.set_state(SettingsFSM.waiting_for_forced_sub_text)

@admin_router.message(SettingsFSM.waiting_for_forced_sub_text)
async def save_sub_text(message: Message, state: FSMContext):
    settings = load_settings()
    settings['sub_photo'] = message.photo[-1].file_id if message.photo else None
    settings['sub_text'] = message.caption if message.photo else message.text
    save_settings(settings)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data="settings_main", style="primary"))
    await message.answer("✅ **تم الحفظ!**", reply_markup=builder.as_markup(), parse_mode="Markdown")
    await state.clear()

@admin_router.callback_query(F.data == "del_sub_text")
async def delete_sub_text(call: CallbackQuery, state: FSMContext):
    settings = load_settings()
    settings['sub_photo'], settings['sub_text'] = None, None
    save_settings(settings)
    await call.answer("🗑 تم الاسترجاع!", show_alert=True)
    await settings_main(call, state)

@admin_router.callback_query(F.data == "set_channels")
async def set_channels_list(call: CallbackQuery):
    channels = await db.get_channels()
    builder = InlineKeyboardBuilder()
    text = "📢 **إدارة قنوات الاشتراك الإجباري:**\n\n"
    if channels:
        text += "اضغط على القناة لحذفها 🗑:\n"
        for ch in channels:
            builder.row(InlineKeyboardButton(text=f"❌ حذف: {ch['channel_id']}", callback_data=f"del_ch_{ch['channel_id']}", style="danger"))
    builder.row(InlineKeyboardButton(text="➕ إضافة قناة جديدة", callback_data="add_channel", style="success"))
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data="settings_main", style="danger"))
    await call.message.edit_text(text, reply_markup=builder.as_markup(), parse_mode="Markdown")

@admin_router.callback_query(F.data == "add_channel")
async def add_channel_step1(call: CallbackQuery, state: FSMContext):
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 إلغاء", callback_data="set_channels", style="danger"))
    await call.message.edit_text("✏️ **أرسل معرف القناة (مع @) أو الأيدي:**", reply_markup=builder.as_markup(), parse_mode="Markdown")
    await state.set_state(SettingsFSM.waiting_for_channel_id)

@admin_router.message(SettingsFSM.waiting_for_channel_id)
async def add_channel_step2(message: Message, state: FSMContext):
    await state.update_data(ch_id=message.text)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 إلغاء", callback_data="set_channels", style="danger"))
    await message.answer("🔗 **أرسل الرابط الآن:**", reply_markup=builder.as_markup(), parse_mode="Markdown")
    await state.set_state(SettingsFSM.waiting_for_channel_url)

@admin_router.message(SettingsFSM.waiting_for_channel_url)
async def add_channel_step3(message: Message, state: FSMContext):
    await state.update_data(ch_url=message.text)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 إلغاء", callback_data="set_channels", style="danger"))
    await message.answer("✍️ **أرسل اسم الزر للقناة:**", reply_markup=builder.as_markup(), parse_mode="Markdown")
    await state.set_state(SettingsFSM.waiting_for_channel_btn_text)

@admin_router.message(SettingsFSM.waiting_for_channel_btn_text)
async def add_channel_finish(message: Message, state: FSMContext):
    data = await state.get_data()
    await db.add_channel(data['ch_id'], data['ch_url'])
    settings = load_settings()
    if 'channel_texts' not in settings: settings['channel_texts'] = {}
    settings['channel_texts'][data['ch_id']] = message.text
    save_settings(settings)
    await state.clear()
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data="set_channels", style="primary"))
    await message.answer("✅ **تمت الإضافة!**", reply_markup=builder.as_markup(), parse_mode="Markdown")

@admin_router.callback_query(F.data.startswith("del_ch_"))
async def del_channel(call: CallbackQuery):
    await db.remove_channel(call.data.replace("del_ch_", ""))
    await call.answer("🗑 تم الحذف!", show_alert=True)
    await set_channels_list(call)

# --- إعدادات قسم (عن البوت) والروابط ---
@admin_router.callback_query(F.data == "set_about_us")
async def set_about_us_start(call: CallbackQuery, state: FSMContext):
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="🎨 لون الزر الرئيسي", callback_data="set_about_color", style="primary"),
        InlineKeyboardButton(text="🗑 مسح النبذة", callback_data="del_about_us", style="danger")
    )
    builder.row(
        InlineKeyboardButton(text="🔗 إضافة زر رابط", callback_data="add_about_url", style="success"),
        InlineKeyboardButton(text="🗑 مسح الروابط", callback_data="clear_about_urls", style="danger")
    )
    builder.row(InlineKeyboardButton(text="🔙 رجوع للإعدادات", callback_data="settings_main", style="danger"))
    await call.message.edit_text("✨ **إعدادات قسم من نحن:**\nأرسل النبذة الجديدة (نص أو صورة)، أو استخدم الأزرار للتحكم بالروابط.", reply_markup=builder.as_markup(), parse_mode="Markdown")
    await state.set_state(SettingsFSM.waiting_for_about_us)

@admin_router.message(SettingsFSM.waiting_for_about_us)
async def save_about_us(message: Message, state: FSMContext):
    settings = load_settings()
    if message.photo:
        settings['about_media'] = message.photo[-1].file_id
        settings['about_media_type'] = 'photo'
        settings['about_text'] = message.caption or ""
    elif message.video:
        settings['about_media'] = message.video.file_id
        settings['about_media_type'] = 'video'
        settings['about_text'] = message.caption or ""
    else:
        settings['about_media'] = None
        settings['about_media_type'] = None
        settings['about_text'] = message.text
        
    save_settings(settings)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 رجوع للإعدادات", callback_data="settings_main", style="primary"))
    await message.answer("✅ **تم حفظ النبذة!**", reply_markup=builder.as_markup(), parse_mode="Markdown")
    await state.clear()

@admin_router.callback_query(F.data == "del_about_us")
async def delete_about_us(call: CallbackQuery, state: FSMContext):
    settings = load_settings()
    settings['about_media'] = None
    settings['about_text'] = None
    save_settings(settings)
    await call.answer("🗑 تم مسح النبذة!", show_alert=True)
    await set_about_us_start(call, state)

@admin_router.callback_query(F.data == "add_about_url")
async def add_about_url_start(call: CallbackQuery, state: FSMContext):
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 إلغاء", callback_data="set_about_us", style="danger"))
    await call.message.edit_text("📝 **أرسل اسم الزر (مثال: قناة الأستاذ):**", reply_markup=builder.as_markup(), parse_mode="Markdown")
    await state.set_state(SettingsFSM.waiting_for_about_url_title)

@admin_router.message(SettingsFSM.waiting_for_about_url_title)
async def add_about_url_title(message: Message, state: FSMContext):
    await state.update_data(title=message.text)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 إلغاء", callback_data="set_about_us", style="danger"))
    await message.answer("🔗 **أرسل الرابط الآن (يبدأ بـ http/https):**", reply_markup=builder.as_markup(), parse_mode="Markdown")
    await state.set_state(SettingsFSM.waiting_for_about_url_link)

@admin_router.message(SettingsFSM.waiting_for_about_url_link)
async def add_about_url_link(message: Message, state: FSMContext):
    data = await state.get_data()
    settings = load_settings()
    if 'about_url_buttons' not in settings:
        settings['about_url_buttons'] = []
    
    settings['about_url_buttons'].append({"title": data['title'], "url": message.text})
    save_settings(settings)
    await state.clear()
    
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data="set_about_us", style="primary"))
    await message.answer("✅ **تم إضافة الزر بنجاح للنبذة!**", reply_markup=builder.as_markup(), parse_mode="Markdown")

@admin_router.callback_query(F.data == "clear_about_urls")
async def clear_about_urls(call: CallbackQuery):
    settings = load_settings()
    settings['about_url_buttons'] = []
    save_settings(settings)
    await call.answer("🗑 تم مسح كافة الأزرار والروابط!", show_alert=True)
    await set_about_us_start(call, FSMContext)

@admin_router.callback_query(F.data == "set_about_color")
async def choose_about_color(call: CallbackQuery, state: FSMContext):
    builder = InlineKeyboardBuilder()
    builder.button(text="أخضر 🟢", callback_data="ab_color_success", style="success")
    builder.button(text="أحمر 🔴", callback_data="ab_color_danger", style="danger")
    builder.button(text="أزرق 🔵", callback_data="ab_color_primary", style="primary")
    builder.button(text="طبيعي ⚪", callback_data="ab_color_default")
    builder.adjust(2, 2)
    builder.row(InlineKeyboardButton(text="🔙 إلغاء", callback_data="set_about_us", style="danger"))
    await call.message.edit_text("🎨 **اختر لون الزر الرئيسي:**", reply_markup=builder.as_markup(), parse_mode="Markdown")

@admin_router.callback_query(F.data.startswith("ab_color_"))
async def apply_about_color(call: CallbackQuery, state: FSMContext):
    color = call.data.replace("ab_color_", "")
    settings = load_settings()
    settings['about_color'] = color
    save_settings(settings)
    await call.answer("✅ تم التغيير!", show_alert=True)
    await set_about_us_start(call, state)


# ==========================================
# 🔘 3. نظام الأزرار الديناميكية اللامحدود
# ==========================================
@admin_router.callback_query(F.data.startswith("add_btn_to_"))
async def add_btn_start(call: CallbackQuery, state: FSMContext):
    parent_id = int(call.data.split("_")[-1])
    await state.update_data(parent_id=parent_id)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 إلغاء", callback_data=f"open_menu_{parent_id}", style="danger"))
    await call.message.edit_text("✏️ أرسل لي **اسم الزر الجديد** الآن:", reply_markup=builder.as_markup(), parse_mode="Markdown")
    await state.set_state(AddButtonFSM.waiting_for_name)

@admin_router.message(AddButtonFSM.waiting_for_name)
async def add_btn_name(message: Message, state: FSMContext):
    await state.update_data(name=message.text)
    builder = InlineKeyboardBuilder()
    builder.button(text="أخضر 🟢", callback_data="color_success", style="success")
    builder.button(text="أحمر 🔴", callback_data="color_danger", style="danger")
    builder.button(text="أزرق 🔵", callback_data="color_primary", style="primary")
    builder.button(text="طبيعي ⚪", callback_data="color_default")
    builder.adjust(2, 2)
    await message.answer("🎨 **اختر لون الزر الجديد:**", reply_markup=builder.as_markup(), parse_mode="Markdown")
    await state.set_state(AddButtonFSM.waiting_for_color)

@admin_router.callback_query(AddButtonFSM.waiting_for_color)
async def add_btn_color(call: CallbackQuery, state: FSMContext):
    await state.update_data(color=call.data.split("_")[1])
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="📂 قائمة أزرار جديدة (تفرع)", callback_data="act_submenu", style="primary"))
    builder.row(InlineKeyboardButton(text="📄 يرسل محتوى (صورة/نص)", callback_data="act_multiple", style="primary"))
    builder.row(InlineKeyboardButton(text="🎲 يرسل محتوى عشوائي", callback_data="act_random", style="primary"))
    builder.row(InlineKeyboardButton(text="🔗 زر يحول إلى رابط (URL)", callback_data="act_url", style="primary"))
    await call.message.edit_text("⚙️ **ماذا تريد أن يفعل هذا الزر؟**", reply_markup=builder.as_markup(), parse_mode="Markdown")
    await state.set_state(AddButtonFSM.waiting_for_action)

@admin_router.callback_query(AddButtonFSM.waiting_for_action)
async def add_btn_action(call: CallbackQuery, state: FSMContext):
    action = call.data.split("_")[1]
    await state.update_data(action_type=action)
    if action == "url":
        await call.message.edit_text("🔗 **أرسل لي الرابط الآن:**", parse_mode="Markdown")
        await state.set_state(AddButtonFSM.waiting_for_url)
    else:
        await ask_position(call.message, state)

@admin_router.message(AddButtonFSM.waiting_for_url)
async def add_btn_url(message: Message, state: FSMContext):
    await state.update_data(btn_url=message.text)
    await ask_position(message, state)

async def ask_position(message, state):
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="👇 في سطر جديد (تحته)", callback_data="pos_new", style="success"))
    builder.row(InlineKeyboardButton(text="👉 بجانب آخر زر", callback_data="pos_same", style="primary"))
    text = "📍 **أين تريد وضع هذا الزر؟**"
    if isinstance(message, Message): await message.answer(text, reply_markup=builder.as_markup(), parse_mode="Markdown")
    else: await message.edit_text(text, reply_markup=builder.as_markup(), parse_mode="Markdown")
    await state.set_state(AddButtonFSM.waiting_for_position)

@admin_router.callback_query(AddButtonFSM.waiting_for_position)
async def add_btn_position(call: CallbackQuery, state: FSMContext):
    pos = call.data.replace("pos_", "") 
    data = await state.get_data()
    parent_id = data['parent_id']
    
    existing_btns = await db.get_buttons(parent_id)
    if not existing_btns: row_idx, col_idx = 1, 1
    else:
        last_btn = existing_btns[-1]
        if pos == "new": row_idx, col_idx = last_btn['row_idx'] + 1, 1
        else: row_idx, col_idx = last_btn['row_idx'], last_btn['col_idx'] + 1

    btn_id = await db.add_button(parent_id, data['name'], data['color'], data['action_type'], row_idx, col_idx)
    
    if data['action_type'] == 'url':
        settings = load_settings()
        if 'url_buttons' not in settings: settings['url_buttons'] = {}
        settings['url_buttons'][str(btn_id)] = data['btn_url']
        save_settings(settings)

    await state.clear()
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 العودة", callback_data=f"open_menu_{parent_id}", style="primary"))
    await call.message.edit_text(f"✅ تم إضافة الزر بنجاح!", reply_markup=builder.as_markup())

# --- إضافة المحتوى وحذفه ---
@admin_router.callback_query(F.data.startswith("add_content_"))
async def add_content_start(call: CallbackQuery, state: FSMContext):
    btn_id = int(call.data.split("_")[-1])
    await state.update_data(btn_id=btn_id, seq=1)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="✅ إنهاء", callback_data=f"finish_content_{btn_id}", style="success"))
    await call.message.edit_text("📥 أرسل المحتوى:", reply_markup=builder.as_markup())
    await state.set_state(AddContentFSM.waiting_for_content)

@admin_router.message(AddContentFSM.waiting_for_content)
async def receive_content(message: Message, state: FSMContext):
    data = await state.get_data()
    msg_type, file_id, text_data = 'text', None, message.text
    if message.photo: msg_type, file_id, text_data = 'photo', message.photo[-1].file_id, message.caption
    elif message.video: msg_type, file_id, text_data = 'video', message.video.file_id, message.caption
    elif message.document: msg_type, file_id, text_data = 'document', message.document.file_id, message.caption
    elif message.voice: msg_type, file_id, text_data = 'voice', message.voice.file_id, message.caption
    await db.add_content(data['btn_id'], msg_type, file_id, text_data, data['seq'])
    await state.update_data(seq=data['seq'] + 1)

@admin_router.callback_query(F.data.startswith("finish_content_"))
async def finish_content(call: CallbackQuery, state: FSMContext):
    await state.clear()
    btn_id = int(call.data.split("_")[-1])
    btn = await db.get_button_by_id(btn_id)
    parent_id = btn['parent_id'] if btn else 0
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 العودة", callback_data=f"open_menu_{parent_id}", style="primary"))
    await call.message.edit_text("✅ حفظ!", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data.startswith("clear_content_"))
async def clear_content_btn(call: CallbackQuery):
    await db.clear_button_contents(int(call.data.split("_")[-1]))
    await call.answer("🗑 مسح المحتوى!", show_alert=True)

@admin_router.callback_query(F.data.startswith("ask_del_"))
async def ask_delete_btn(call: CallbackQuery):
    btn_id = call.data.replace("ask_del_", "")
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="⚠️ نعم، احذف نهائياً", callback_data=f"confirm_del_{btn_id}", style="danger"))
    builder.row(InlineKeyboardButton(text="🔙 إلغاء", callback_data=f"dynbtn_{btn_id}", style="primary"))
    await call.message.edit_text("⚠️ **هل أنت متأكد من الحذف؟**", reply_markup=builder.as_markup(), parse_mode="Markdown")

@admin_router.callback_query(F.data.startswith("confirm_del_"))
async def confirm_delete_btn(call: CallbackQuery):
    btn_id = int(call.data.replace("confirm_del_", ""))
    btn = await db.get_button_by_id(btn_id)
    parent_id = btn['parent_id'] if btn else 0
    await db.delete_button(btn_id)
    await call.answer("🗑 تم الحذف!", show_alert=True)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 العودة", callback_data=f"open_menu_{parent_id}", style="primary"))
    await call.message.edit_text("✅ **تم الحذف.**", reply_markup=builder.as_markup(), parse_mode="Markdown")

# ==========================================
# 🛠️ 4. إدارة الشجرة والامتحانات والحالة النفسية
# ==========================================
@admin_router.callback_query(F.data == "admin_panel")
async def show_admin_panel(callback: CallbackQuery):
    if not await db.is_admin(callback.from_user.id, FOUNDER_ID): return
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🌲 إدارة الشجرة (الامتحانات)", callback_data="manage_content", style="primary"))
    builder.row(InlineKeyboardButton(text="🧠 إدارة الحالة النفسية", callback_data="manage_psychology", style="primary"))
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data="owner_panel" if await db.is_owner(callback.from_user.id, FOUNDER_ID) else "open_menu_0", style="danger"))
    await callback.message.edit_text("🛠️ **لوحة إدارة المحتوى:**", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data == "manage_content")
async def tree_subjects(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    async with db.aiosqlite.connect('exams.db') as conn:
        async with conn.execute('SELECT id, name FROM subjects') as cursor: subs = await cursor.fetchall()
    builder = InlineKeyboardBuilder()
    for s in subs: builder.row(InlineKeyboardButton(text=f"📘 {s[1]}", callback_data=f"tr_chaps_{s[0]}", style="primary"))
    builder.row(InlineKeyboardButton(text="➕ إضافة مادة", callback_data="tr_add_sub", style="success"))
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data="admin_panel", style="danger"))
    await callback.message.edit_text("🌲 **إدارة الشجرة:**", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data == "tr_add_sub")
async def tr_add_sub(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text("📝 أرسل اسم المادة:"); await state.set_state(TreeManage.wait_sub)

@admin_router.message(TreeManage.wait_sub)
async def tr_save_sub(message: Message, state: FSMContext):
    async with db.aiosqlite.connect('exams.db') as conn:
        await conn.execute('INSERT INTO subjects (name) VALUES (?)', (message.text,))
        await conn.commit()
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data="manage_content", style="primary"))
    await message.answer("✅ تم الإضافة!", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data.startswith("tr_chaps_"))
async def tree_chapters(callback: CallbackQuery, state: FSMContext):
    s_id = int(callback.data.split("_")[2])
    async with db.aiosqlite.connect('exams.db') as conn:
        async with conn.execute('SELECT id, name FROM chapters WHERE subject_id = ?', (s_id,)) as cursor: chs = await cursor.fetchall()
    builder = InlineKeyboardBuilder()
    for c in chs: builder.row(InlineKeyboardButton(text=f"📑 {c[1]}", callback_data=f"tr_tops_{c[0]}", style="primary"))
    builder.row(InlineKeyboardButton(text="➕ إضافة فصل", callback_data=f"tr_add_chap_{s_id}", style="success"))
    builder.row(InlineKeyboardButton(text="🗑️ حذف المادة", callback_data=f"del_item_sub_{s_id}", style="danger"))
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data="manage_content", style="danger"))
    await callback.message.edit_text("🌲 **الفصول:**", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data.startswith("tr_add_chap_"))
async def tr_add_chap(callback: CallbackQuery, state: FSMContext):
    await state.update_data(s_id=int(callback.data.split("_")[3]))
    await callback.message.edit_text("📝 اسم الفصل:"); await state.set_state(TreeManage.wait_chap)

@admin_router.message(TreeManage.wait_chap)
async def tr_save_chap(message: Message, state: FSMContext):
    d = await state.get_data()
    async with db.aiosqlite.connect('exams.db') as conn:
        await conn.execute('INSERT INTO chapters (subject_id, name) VALUES (?, ?)', (d['s_id'], message.text))
        await conn.commit()
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data=f"tr_chaps_{d['s_id']}", style="primary"))
    await message.answer("✅ تم الحفظ!", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data.startswith("tr_tops_"))
async def tree_topics(callback: CallbackQuery, state: FSMContext):
    c_id = int(callback.data.split("_")[2])
    async with db.aiosqlite.connect('exams.db') as conn:
        async with conn.execute('SELECT id, name FROM topics WHERE chapter_id = ?', (c_id,)) as cursor: tops = await cursor.fetchall()
    builder = InlineKeyboardBuilder()
    for t in tops: builder.row(InlineKeyboardButton(text=f"📌 {t[1]}", callback_data=f"tr_quiz_t_{t[0]}", style="primary"))
    builder.row(InlineKeyboardButton(text="➕ إضافة موضوع", callback_data=f"tr_add_top_{c_id}", style="success"))
    builder.row(InlineKeyboardButton(text="🗑️ حذف الفصل", callback_data=f"del_item_chap_{c_id}", style="danger"))
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data="manage_content", style="danger"))
    await callback.message.edit_text("🌲 **المواضيع:**", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data.startswith("tr_add_top_"))
async def tr_add_top(callback: CallbackQuery, state: FSMContext):
    await state.update_data(c_id=int(callback.data.split("_")[3]))
    await callback.message.edit_text("📝 اسم الموضوع:"); await state.set_state(TreeManage.wait_top)

@admin_router.message(TreeManage.wait_top)
async def tr_save_top(message: Message, state: FSMContext):
    d = await state.get_data()
    async with db.aiosqlite.connect('exams.db') as conn:
        await conn.execute('INSERT INTO topics (chapter_id, name) VALUES (?, ?)', (d['c_id'], message.text))
        await conn.commit()
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data=f"tr_tops_{d['c_id']}", style="primary"))
    await message.answer("✅ تم الحفظ!", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data.startswith("tr_quiz_"))
async def tree_quizzes(callback: CallbackQuery):
    q_params = callback.data.split("_")
    q_type, target_id = q_params[2], int(q_params[3])
    col = "subject_id" if q_type == "s" else "chapter_id" if q_type == "c" else "topic_id"
    async with db.aiosqlite.connect('exams.db') as conn:
        async with conn.execute(f'SELECT id, name FROM quizzes WHERE {col} = ?', (target_id,)) as cursor: qzs = await cursor.fetchall()
    builder = InlineKeyboardBuilder()
    for q in qzs: builder.row(InlineKeyboardButton(text=f"✍️ {q[1]}", callback_data=f"view_quiz_{q[0]}", style="primary"))
    builder.row(InlineKeyboardButton(text="➕ إنشاء امتحان", callback_data=f"add_quiz_{q_type}_{target_id}", style="success"))
    if q_type == "t": builder.row(InlineKeyboardButton(text="🗑️ حذف الموضوع", callback_data=f"del_item_top_{target_id}", style="danger"))
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data="manage_content", style="danger"))
    await callback.message.edit_text("🌲 **الامتحانات:**", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data.startswith("add_quiz_"))
async def tr_add_quiz(callback: CallbackQuery, state: FSMContext):
    p = callback.data.split("_")
    await state.update_data(q_type=p[2], target_id=int(p[3]))
    await callback.message.edit_text("📝 أرسل اسم الامتحان:"); await state.set_state(TreeManage.wait_quiz)

@admin_router.message(TreeManage.wait_quiz)
async def tr_save_quiz(message: Message, state: FSMContext):
    d = await state.get_data()
    col = "subject_id" if d['q_type'] == "s" else "chapter_id" if d['q_type'] == "c" else "topic_id"
    async with db.aiosqlite.connect('exams.db') as conn:
        await conn.execute(f'INSERT INTO quizzes ({col}, name) VALUES (?, ?)', (d['target_id'], message.text))
        await conn.commit()
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data=f"tr_quiz_{d['q_type']}_{d['target_id']}", style="primary"))
    await message.answer("✅ تم الإنشاء!", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data.startswith("view_quiz_"))
async def view_quiz_details(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    q_id = int(callback.data.split("_")[2])
    async with db.aiosqlite.connect('exams.db') as conn:
        async with conn.execute('SELECT COUNT(*) FROM questions WHERE quiz_id = ?', (q_id,)) as cursor: count = (await cursor.fetchone())[0]
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="➕ إضافة أسئلة", callback_data=f"add_q_{q_id}", style="success"))
    builder.row(InlineKeyboardButton(text="⚙️ إدارة الأسئلة", callback_data=f"manage_q_{q_id}", style="primary"))
    builder.row(InlineKeyboardButton(text="🗑️ حذف الامتحان", callback_data=f"del_item_quiz_{q_id}", style="danger"))
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data="manage_content", style="danger"))
    await callback.message.edit_text(f"📝 **لوحة الامتحان:**\nالأسئلة: **{count}**", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data.startswith("add_q_"))
async def start_add_q_flow(callback: CallbackQuery, state: FSMContext):
    await state.update_data(q_id=int(callback.data.split("_")[2]))
    await callback.message.edit_text("📝 أرسل **نص السؤال**:"); await state.set_state(AddQ.q_text)

@admin_router.message(AddQ.q_text)
async def q_step_2(message: Message, state: FSMContext):
    await state.update_data(q_text=message.text); await message.answer("✅ الجواب الصحيح:"); await state.set_state(AddQ.correct)

@admin_router.message(AddQ.correct)
async def q_step_3(message: Message, state: FSMContext):
    await state.update_data(correct=message.text); await message.answer("❌ الخيار الخاطئ 1:"); await state.set_state(AddQ.w1)

@admin_router.message(AddQ.w1)
async def q_step_4(message: Message, state: FSMContext):
    await state.update_data(w1=message.text); await message.answer("❌ الخيار الخاطئ 2:"); await state.set_state(AddQ.w2)

@admin_router.message(AddQ.w2)
async def q_step_5(message: Message, state: FSMContext):
    await state.update_data(w2=message.text); await message.answer("❌ الخيار الخاطئ 3:"); await state.set_state(AddQ.w3)

@admin_router.message(AddQ.w3)
async def q_finalize_save(message: Message, state: FSMContext):
    d = await state.get_data()
    async with db.aiosqlite.connect('exams.db') as conn:
        await conn.execute('INSERT INTO questions (quiz_id, question_text, correct_answer, wrong1, wrong2, wrong3) VALUES (?,?,?,?,?,?)',
            (d['q_id'], d['q_text'], d['correct'], d['w1'], d['w2'], message.text))
        await conn.commit()
    await state.set_state(AddQ.q_text)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="⏹️ إنهاء", callback_data=f"view_quiz_{d['q_id']}", style="danger"))
    await message.answer("✅ أرسل السؤال التالي مباشرة، أو اضغط إنهاء:", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data.startswith("manage_q_"))
async def list_questions_for_del(callback: CallbackQuery):
    q_id = int(callback.data.split("_")[2])
    async with db.aiosqlite.connect('exams.db') as conn:
        async with conn.execute('SELECT id, question_text FROM questions WHERE quiz_id = ?', (q_id,)) as cursor: qs = await cursor.fetchall()
    if not qs: return await callback.answer("⚠️ لا توجد أسئلة!", show_alert=True)
    builder = InlineKeyboardBuilder()
    for q in qs: builder.row(InlineKeyboardButton(text=f"❌ {q[1][:30]}...", callback_data=f"del_q_{q[0]}_{q_id}", style="danger"))
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data=f"view_quiz_{q_id}", style="primary"))
    await callback.message.edit_text("⚙️ **حذف الأسئلة:**", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data.startswith("del_q_"))
async def perform_del_q(callback: CallbackQuery):
    q_id_in_db = int(callback.data.split("_")[2])
    async with db.aiosqlite.connect('exams.db') as conn:
        await conn.execute('DELETE FROM questions WHERE id = ?', (q_id_in_db,))
        await conn.commit()
    await callback.answer("✅ تم الحذف!")
    await list_questions_for_del(callback)

@admin_router.callback_query(F.data.startswith("del_item_"))
async def delete_tree_item(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.split("_")
    item_type, item_id = parts[2], int(parts[3])
    async with db.aiosqlite.connect('exams.db') as conn:
        if item_type == "sub": await conn.execute('DELETE FROM subjects WHERE id = ?', (item_id,))
        elif item_type == "chap": await conn.execute('DELETE FROM chapters WHERE id = ?', (item_id,))
        elif item_type == "top": await conn.execute('DELETE FROM topics WHERE id = ?', (item_id,))
        elif item_type == "quiz":
            await conn.execute('DELETE FROM quizzes WHERE id = ?', (item_id,))
            await conn.execute('DELETE FROM questions WHERE quiz_id = ?', (item_id,))
        await conn.commit()
    await callback.answer("✅ تم الحذف!", show_alert=True)
    await tree_subjects(callback, state)

# --- إدارة الحالة النفسية ---
@admin_router.callback_query(F.data == "manage_psychology")
async def show_psychology_menu(callback: CallbackQuery):
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="✨ إضافة تحفيز", callback_data="add_dyn_motivation", style="primary"))
    builder.row(InlineKeyboardButton(text="😠 إضافة رزالة", callback_data="add_dyn_insult", style="primary"))
    builder.row(InlineKeyboardButton(text="🎧 إضافة أجواء", callback_data="add_dyn_vibe", style="primary"))
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data="admin_panel", style="danger"))
    await callback.message.edit_text("🧠 **إدارة الحالة النفسية:**", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data.startswith("add_dyn_"))
async def add_dynamic_psych(callback: CallbackQuery, state: FSMContext):
    ctype = callback.data.split("_")[2]
    if ctype == "motivation":
        await callback.message.edit_text("✨ أرسل التحفيز:"); await state.set_state(DynamicContentStates.wait_motivation)
    elif ctype == "insult":
        await callback.message.edit_text("😠 أرسل الرزالة:"); await state.set_state(DynamicContentStates.wait_insult)
    elif ctype == "vibe":
        await callback.message.edit_text("🎧 أرسل المقطع الصوتي:"); await state.set_state(DynamicContentStates.wait_vibe_audio)

@admin_router.message(DynamicContentStates.wait_motivation)
@admin_router.message(DynamicContentStates.wait_insult)
@admin_router.message(DynamicContentStates.wait_vibe_audio)
async def save_psych_content(message: Message, state: FSMContext):
    current_state = await state.get_state()
    content_type, content_data = "", ""
    if current_state == DynamicContentStates.wait_motivation.state: content_type, content_data = "motivation", message.text
    elif current_state == DynamicContentStates.wait_insult.state: content_type, content_data = "insult", message.text
    elif current_state == DynamicContentStates.wait_vibe_audio.state:
        if message.audio: content_data = message.audio.file_id
        elif message.voice: content_data = message.voice.file_id
        else: return await message.answer("⚠️ صوتي فقط!")
        content_type = "vibe_audio"

    async with db.aiosqlite.connect('users.db') as conn:
        await conn.execute('INSERT INTO admin_dynamic_content (content_type, content_data) VALUES (?, ?)', (content_type, content_data))
        await conn.commit()
    await state.clear()
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data="admin_panel", style="primary"))
    await message.answer("✅ تم الحفظ!", reply_markup=builder.as_markup())

# ==========================================
# بقية دوال المالك والأدمنية والإحصائيات
# ==========================================
@admin_router.callback_query(F.data == "server_stats")
async def show_server_stats(callback: CallbackQuery):
    if not await db.is_owner(callback.from_user.id, FOUNDER_ID): return
    await callback.answer("⏳ جاري الفحص...")
    try:
        ram = psutil.virtual_memory()
        cpu = psutil.cpu_percent(interval=0.5)
        disk = psutil.disk_usage('/')
        uptime_seconds = time.time() - psutil.boot_time()
        
        stats_msg = (
            "🖥️ **حالة السيرفر وموارد النظام:**\n"
            "━━━━━━━━━━━━━━\n"
            f"⏱️ **التشغيل المتواصل:** `{str(timedelta(seconds=int(uptime_seconds)))}`\n"
            f"🧠 **المعالج (CPU):** `{cpu}%`\n"
            f"📊 **الذاكرة (RAM):** `{ram.percent}%`\n"
            f"💾 **مساحة التخزين:** `{disk.percent}%`\n"
            "━━━━━━━━━━━━━━\n"
            "🟢 البوت يعمل بأداء ممتاز ومستقر."
        )
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="🔙 الرجوع للوحة المالك", callback_data="owner_panel", style="danger"))
        await callback.message.edit_text(stats_msg, reply_markup=builder.as_markup(), parse_mode="Markdown")
    except: pass

@admin_router.callback_query(F.data == "owner_restart")
async def perform_system_restart(callback: CallbackQuery):
    if not await db.is_owner(callback.from_user.id, FOUNDER_ID): return
    await callback.answer("🔄 سيتم التحديث...", show_alert=True)
    sys.exit(0)

@admin_router.callback_query(F.data.in_(["broad_msg", "broad_fwd"]))
async def start_broadcast(callback: CallbackQuery, state: FSMContext):
    if not await db.is_owner(callback.from_user.id, FOUNDER_ID): return
    mode = "عادية" if callback.data == "broad_msg" else "توجيهية"
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 إلغاء", callback_data="owner_panel", style="danger"))
    await callback.message.edit_text(f"📢 **بدء الإذاعة الـ {mode}:**\nأرسل الرسالة الآن:", reply_markup=builder.as_markup())
    if callback.data == "broad_msg": await state.set_state(AdminStates.wait_msg_broadcast)
    else: await state.set_state(AdminStates.wait_fwd_broadcast)

@admin_router.message(AdminStates.wait_msg_broadcast)
@admin_router.message(AdminStates.wait_fwd_broadcast)
async def process_broadcast_final(message: Message, state: FSMContext):
    current_state = await state.get_state()
    await state.clear()
    progress_msg = await message.answer("⏳ جاري الإرسال...")
    async with db.aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT user_id FROM users') as cursor: users = await cursor.fetchall()
    success, failure = 0, 0
    for u in users:
        try:
            if current_state == AdminStates.wait_msg_broadcast.state:
                await message.bot.copy_message(chat_id=u[0], from_chat_id=message.chat.id, message_id=message.message_id)
            else:
                await message.bot.forward_message(chat_id=u[0], from_chat_id=message.chat.id, message_id=message.message_id)
            success += 1
        except: failure += 1
        if success % 50 == 0: await asyncio.sleep(0.05)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 الرجوع للوحة المالك", callback_data="owner_panel", style="primary"))
    await progress_msg.edit_text(f"✅ **اكتملت الإذاعة!**\nنجاح: {success} | فشل: {failure}", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data == "add_daily_q")
async def start_daily_q(callback: CallbackQuery, state: FSMContext):
    if not await db.is_admin(callback.from_user.id, FOUNDER_ID): return
    await callback.message.edit_text("❓ أرسل نص سؤال اليوم:")
    await state.set_state(DailyQStates.text)

@admin_router.message(DailyQStates.text)
async def daily_q_text(message: Message, state: FSMContext):
    await state.update_data(q_text=message.text); await message.answer("✅ الجواب الصحيح:"); await state.set_state(DailyQStates.correct)

@admin_router.message(DailyQStates.correct)
async def daily_q_correct(message: Message, state: FSMContext):
    await state.update_data(correct=message.text); await message.answer("❌ الخيار الخاطئ 1:"); await state.set_state(DailyQStates.w1)

@admin_router.message(DailyQStates.w1)
async def daily_q_w1(message: Message, state: FSMContext):
    await state.update_data(w1=message.text); await message.answer("❌ الخيار الخاطئ 2:"); await state.set_state(DailyQStates.w2)

@admin_router.message(DailyQStates.w2)
async def daily_q_w2(message: Message, state: FSMContext):
    await state.update_data(w2=message.text); await message.answer("❌ الخيار الخاطئ 3:"); await state.set_state(DailyQStates.w3)

@admin_router.message(DailyQStates.w3)
async def finalize_daily_q_publish(message: Message, state: FSMContext):
    w3 = message.text
    data = await state.get_data()
    await state.clear()
    async with db.aiosqlite.connect('exams.db') as conn:
        cursor = await conn.execute('INSERT INTO daily_challenge (q_text, correct, w1, w2, w3, points) VALUES (?,?,?,?,?,?)',
            (data['q_text'], data['correct'], data['w1'], data['w2'], w3, 5))
        q_id = cursor.lastrowid
        await conn.commit()
    async with db.aiosqlite.connect('users.db') as conn_u:
        async with conn_u.execute('SELECT user_id FROM users') as c: users = await c.fetchall()
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🚀 أجب الآن", callback_data=f"solve_daily_{q_id}", style="primary"))
    success = 0
    for u in users:
        try:
            await message.bot.send_message(u[0], f"🌟 **تحدي جديد:**\n{data['q_text']}", reply_markup=builder.as_markup())
            success += 1
        except: pass
        if success % 50 == 0: await asyncio.sleep(0.05)
    builder2 = InlineKeyboardBuilder()
    builder2.row(InlineKeyboardButton(text="🔙 الرجوع", callback_data="owner_panel", style="primary"))
    await message.answer("✅ تم نشر التحدي!", reply_markup=builder2.as_markup())

@admin_router.callback_query(F.data == "staff_menu")
async def staff_main_menu(callback: CallbackQuery):
    if not await db.is_owner(callback.from_user.id, FOUNDER_ID): return
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="➕ إضافة كادر", callback_data="owner_add_admin", style="primary"))
    builder.row(InlineKeyboardButton(text="📋 عرض وإزالة الكادر", callback_data="owner_list_staff", style="primary"))
    builder.row(InlineKeyboardButton(text="🔙 الرجوع", callback_data="owner_panel", style="danger"))
    await callback.message.edit_text("⚙️ **إدارة الكادر:**", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data == "owner_add_admin")
async def start_staff_management(callback: CallbackQuery, state: FSMContext):
    if not await db.is_owner(callback.from_user.id, FOUNDER_ID): return
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 إلغاء", callback_data="staff_menu", style="danger"))
    await callback.message.edit_text("⚙️ **أرسل آيدي (ID) الشخص:**", reply_markup=builder.as_markup())
    await state.set_state(AdminManage.wait_for_admin_id)

@admin_router.message(AdminManage.wait_for_admin_id)
async def ask_for_staff_role(message: Message, state: FSMContext):
    if not message.text.isdigit(): return await message.answer("⚠️ أرقام فقط!")
    await state.update_data(target_id=int(message.text))
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="👤 أدمن", callback_data="role_admin", style="primary"))
    builder.row(InlineKeyboardButton(text="👑 مالك", callback_data="role_owner", style="danger"))
    builder.row(InlineKeyboardButton(text="❌ إلغاء", callback_data="staff_menu", style="danger"))
    await message.answer("✅ اختر الرتبة:", reply_markup=builder.as_markup())
    await state.set_state(AdminManage.wait_for_role)

@admin_router.callback_query(AdminManage.wait_for_role, F.data.startswith("role_"))
async def finalize_staff_promotion(callback: CallbackQuery, state: FSMContext):
    role = callback.data.split("_")[1]
    t_id = (await state.get_data())['target_id']
    async with db.aiosqlite.connect('users.db') as conn:
        await conn.execute('INSERT OR REPLACE INTO staff (user_id, role, added_by) VALUES (?, ?, ?)', (t_id, role, callback.from_user.id))
        await conn.commit()
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data="staff_menu", style="primary"))
    await callback.message.edit_text(f"✅ تم الرفع!", reply_markup=builder.as_markup())
    await state.clear()

@admin_router.callback_query(F.data == "owner_list_staff")
async def list_staff_members(callback: CallbackQuery):
    if not await db.is_owner(callback.from_user.id, FOUNDER_ID): return
    async with db.aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT s.user_id, s.role FROM staff s') as cursor: staff_list = await cursor.fetchall()
    builder = InlineKeyboardBuilder()
    for st in staff_list:
        if st[0] == FOUNDER_ID: continue
        role_ar = "مالك 👑" if st[1] == "owner" else "أدمن 👤"
        builder.row(InlineKeyboardButton(text=f"❌ إزالة: {st[0]} ({role_ar})", callback_data=f"del_staff_{st[0]}", style="danger"))
    builder.row(InlineKeyboardButton(text="🔙 رجوع", callback_data="staff_menu", style="primary"))
    await callback.message.edit_text("📋 **الكادر:**", reply_markup=builder.as_markup())

@admin_router.callback_query(F.data.startswith("del_staff_"))
async def delete_staff_member(callback: CallbackQuery):
    if not await db.is_owner(callback.from_user.id, FOUNDER_ID): return
    t_id = int(callback.data.split("_")[2])
    if t_id == FOUNDER_ID: return await callback.answer("⚠️ لا يمكن إزالة المؤسس!")
    async with db.aiosqlite.connect('users.db') as conn:
        await conn.execute('DELETE FROM staff WHERE user_id = ?', (t_id,))
        await conn.commit()
    await callback.answer("✅ تم الإزالة!"); await list_staff_members(callback)

@admin_router.callback_query(F.data == "owner_stats")
async def show_imperial_stats(callback: CallbackQuery):
    if not await db.is_owner(callback.from_user.id, FOUNDER_ID): return
    await callback.answer("⏳ جاري الفحص...")
    async with db.aiosqlite.connect('users.db') as conn_u:
        async with conn_u.execute('SELECT COUNT(*) FROM users') as c: t_u = (await c.fetchone())[0]
        async with conn_u.execute('SELECT COUNT(*) FROM staff') as c: t_s = (await c.fetchone())[0]
    async with db.aiosqlite.connect('exams.db') as conn_e:
        async with conn_e.execute('SELECT COUNT(*) FROM questions') as c: t_q = (await c.fetchone())[0]
        async with conn_e.execute('SELECT COUNT(*) FROM buttons') as c: t_btn = (await c.fetchone())[0]
    stats_text = (
        "📊 **إحصائيات الإمبراطورية:**\n"
        "━━━━━━━━━━━━━━\n"
        f"👥 الطلاب المسجلين: **{t_u}**\n"
        f"👨‍🏫 الكادر: **{t_s}**\n"
        f"❓ بنك الأسئلة: **{t_q}**\n"
        f"🔘 الأزرار الديناميكية: **{t_btn}**\n\n"
        "✨ المنصة تعمل بكفاءة عالية 🟢"
    )
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔙 الرجوع للوحة المالك", callback_data="owner_panel", style="danger"))
    await callback.message.edit_text(stats_text, reply_markup=builder.as_markup(), parse_mode="Markdown")

@admin_router.callback_query(F.data == "owner_backup")
async def export_databases(callback: CallbackQuery):
    if not await db.is_owner(callback.from_user.id, FOUNDER_ID): return
    await callback.answer("📦 جاري التصدير...")
    try:
        await callback.message.answer_document(FSInputFile('users.db'), caption="📁 بيانات الطلاب")
        await callback.message.answer_document(FSInputFile('exams.db'), caption="📁 بيانات الأزرار والامتحانات")
    except: pass