# ==========================================
# 🏛️ الملف الرئيسي - بوابة بيت السادس (v14.1)
# نظام: ترحيب -> تسجيل -> فحص اشتراك -> دخول
# التحديث الجديد: ربط الترحيب الأول (/start) بلوحة تحكم المالك ديناميكياً.
# ==========================================
import asyncio
import logging
import json
import os
import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, ReactionTypeEmoji
from aiogram.filters import CommandStart
from aiogram.enums import ChatAction, ChatMemberStatus
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder

# استدعاء الإعدادات والقواعد
from config import BOT_TOKEN
import database as db
from admin import admin_router

# استيراد الأشياء اللازمة من student
from student import student_router, send_welcome_interface, start_reg_process

# تجهيز البوت والديسباتشر
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# ربط الرواترز (الأدمن أولاً لضمان السيادة، ثم الطالب)
dp.include_router(admin_router)
dp.include_router(student_router)

def load_settings():
    if os.path.exists('bot_settings.json'):
        with open('bot_settings.json', 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}

# --- كيبوردات البوابة ---
def next_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="التالي ➡️", callback_data="start_journey")]
    ])

def force_sub_kb(not_joined):
    """كيبورد الاشتراك الإجباري الديناميكي"""
    builder = InlineKeyboardBuilder()
    settings = load_settings()
    ch_texts = settings.get('channel_texts', {})
    
    for i, ch in enumerate(not_joined, 1):
        btn_text = ch_texts.get(ch['channel_id'], f"📢 انضم للقناة رقم {i}")
        builder.row(InlineKeyboardButton(text=btn_text, url=ch['url']))
        
    builder.row(InlineKeyboardButton(text="🔄 تم الاشتراك، استمرار", callback_data="verify_final"))
    return builder.as_markup()

# ==========================================
# 🛡️ دالة فحص الاشتراك العالمية (تعتمد على الداتا بيس)
# ==========================================
async def check_user_sub(bot_obj: Bot, user_id: int):
    not_joined = []
    channels = await db.get_channels()
    for ch in channels:
        try:
            member = await bot_obj.get_chat_member(chat_id=ch['channel_id'], user_id=user_id)
            if member.status not in [ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR]:
                not_joined.append(ch)
        except Exception:
            not_joined.append(ch) # إذا البوت مو أدمن، أو العضو ما موجود
    return not_joined

# ==========================================
# 🚀 1. المرحلة الأولى: رسالة الترحيب (/start)
# ==========================================
@dp.message(CommandStart())
async def start_handler(message: Message, state: FSMContext):
    await state.clear() # تنظيف الحالات لضمان بداية جديدة
    user_id = message.from_user.id
    full_name = message.from_user.full_name
    
    # رياكشن العيون 👀
    try: await message.react([ReactionTypeEmoji(emoji="👀")])
    except: pass
    await bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING)
    await asyncio.sleep(1.5)

    # حفظ المستخدم بشكل أولي
    async with aiosqlite.connect('users.db') as conn:
        await conn.execute('INSERT OR IGNORE INTO users (user_id, first_name) VALUES (?, ?)', (user_id, message.from_user.first_name))
        await conn.commit()

    # جلب إعدادات الترحيب من لوحة الأدمن
    settings = load_settings()
    custom_welcome = settings.get('welcome_text')
    welcome_photo = settings.get('welcome_photo')

    # الكليشة الأسطورية الافتراضية 🔥
    default_welcome = (
        f"✨ **أهلاً بيك يا بطل ({full_name}) في بيت السادس!** 🏛️\n"
        f"━━━━━━━━━━━━━━\n"
        f"نعرف طريق السادس طويل ومتعب، ونعرف كمية الضغط والمحاولات اللي كاعد تمر بيها... "
        f"بس تذكر دائماً: **\"أحلامك تستحق تتعب علمودها\"**.\n\n"
        f"هذا البوت مو مجرد أداة عادية، هذا صممناه حتى يكون **صديقك، ومدرسك، ومساعدك الشخصي** طول فترة دراستك.\n\n"
        f"💡 **شنو راح تلكى ويانا؟**\n"
        f"🔥 **اختبارات وزارية ذكية** تقيس بيها مستواك الحقيقي.\n"
        f"🤖 **ذكاء اصطناعي** يحللك أي سؤال يوكف بيدك.\n"
        f"⏱️ **سشنات دراسية ومجاميع** تتنافس بيهم ويه أصدقائك.\n"
        f"📚 **أرقى الملازم والمرشحات**، وحتى \"رزايل\" إذا شفناك متكاسل!\n\n"
        f"مستعد نبني قصة نجاحك سوا؟\n"
        f"اضغط على **(التالي ➡️)** وانطلق نحو القمة 👇"
    )

    # اختيار الكليشة المناسبة (الجديدة أو الافتراضية)
    final_text = custom_welcome if custom_welcome else default_welcome
    
    # استبدال {name} باسم الطالب في حال الأدمن استخدمها بالكليشة الجديدة
    final_text = final_text.replace("{name}", full_name)

    # إرسال الترحيب (مع صورة أو بدون)
    if welcome_photo:
        await message.answer_photo(photo=welcome_photo, caption=final_text, reply_markup=next_kb(), parse_mode="Markdown")
    else:
        await message.answer(final_text, reply_markup=next_kb(), parse_mode="Markdown")

# ==========================================
# 📝 2. المرحلة الثانية: فحص التسجيل أو البدء به
# ==========================================
@dp.callback_query(F.data == "start_journey")
async def start_journey_check(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    
    # 1. رياكشن التفكير 🤔
    try: await callback.message.react([ReactionTypeEmoji(emoji="🤔")])
    except: pass
    await asyncio.sleep(1)
    
    # 2. فحص التسجيل
    async with aiosqlite.connect('users.db') as conn:
        async with conn.execute('SELECT is_registered FROM users WHERE user_id = ?', (user_id,)) as cursor:
            row = await cursor.fetchone()

    if row and row[0] == 1:
        await check_subscription_flow(callback, state)
    else:
        await callback.message.delete()
        await start_reg_process(callback.message, state)

# ==========================================
# 🛡️ 3. المرحلة الثالثة: فحص الاشتراك (بعد التسجيل)
# ==========================================
async def check_subscription_flow(event, state: FSMContext):
    user_id = event.from_user.id
    not_joined = await check_user_sub(bot, user_id)
    
    if not_joined:
        try:
            target = event.message if isinstance(event, CallbackQuery) else event
            await target.react([ReactionTypeEmoji(emoji="🔒")])
        except: pass
        
        settings = load_settings()
        sub_text = settings.get('sub_text', "عزيزي الطالب، نتمنى منك الانضمام لقنواتنا الرسمية للمتابعة والاستمرار 👇")
        
        if isinstance(event, CallbackQuery):
            await event.message.edit_text(sub_text, reply_markup=force_sub_kb(not_joined), parse_mode="Markdown")
        else:
            await event.answer(sub_text, reply_markup=force_sub_kb(not_joined), parse_mode="Markdown")
    else:
        if isinstance(event, CallbackQuery): await event.message.delete()
        await finalize_entry(event, user_id)

@dp.callback_query(F.data == "verify_final")
async def verify_final_step(callback: CallbackQuery, state: FSMContext):
    not_joined = await check_user_sub(bot, callback.from_user.id)
    if not_joined:
        await callback.answer("⚠️ يرجى الاشتراك في جميع القنوات أولاً يا بطل!", show_alert=True)
    else:
        await callback.answer("تم التحقق بنجاح! ✅")
        await callback.message.delete()
        await finalize_entry(callback.message, callback.from_user.id)

# ==========================================
# 🏁 4. المرحلة الأخيرة: الدخول لبيت السادس
# ==========================================
async def finalize_entry(event, user_id):
    try:
        target = event.message if isinstance(event, CallbackQuery) else event
        await target.react([ReactionTypeEmoji(emoji="🔥")])
    except: pass
    
    await bot.send_chat_action(chat_id=user_id, action=ChatAction.TYPING)
    await asyncio.sleep(0.5)
    
    # فتح واجهة الطالب الرئيسية
    await send_welcome_interface(event, user_id)

# ==========================================
# تشغيل المحرك الرئيسي
# ==========================================
async def main():
    logging.basicConfig(level=logging.INFO)
    print("⏳ جاري تحضير بنك المعلومات وقواعد البيانات (الإصدار المدمج والملون V14)...")
    await db.init_databases()
    print("🚀 المنصة التعليمية الأولى في العراق انطلقت الآن بنجاح...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())