"""ملف الأسئلة الجاهز: الكادر يدز ملف json، يشوف شنو بي، ويضيفه كله بضغطة."""

from aiogram import Bot, F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import packs
from bot.ui import OK, back, btn, count, esc, kb, react, show

router = Router()


class Pack(StatesGroup):
    confirm = State()


async def fetch(bot: Bot, file_id: str, size: int) -> dict:
    if size > packs.FILE_ROOM:
        raise packs.BadPack("الملف كبير هواية.")
    return packs.read((await bot.download(file_id)).read())


@router.message(StateFilter(None), F.document.file_name.lower().endswith(".json"))
async def got_file(message: Message, state: FSMContext, bot: Bot) -> None:
    try:
        pack = await fetch(bot, message.document.file_id, message.document.file_size or 0)
    except packs.BadPack as error:
        await message.reply(f"⚠️ {esc(error)}")
        return
    await react(message, OK)
    await state.set_state(Pack.confirm)
    await state.set_data({"file": message.document.file_id, "size": message.document.file_size or 0})
    await message.reply(f"📦 <b>ملف جاهز</b>\n\n{esc(packs.describe(pack))}\n\n"
                        "<i>الموجود بنفس الاسم يتكمل عليه، وما يتكرر شي.</i>",
                        reply_markup=kb([back("admin_panel", "✖️ لا"), btn("✅ أضفها للبوت", "pack_go")]))


@router.callback_query(Pack.confirm, F.data == "pack_go", flags={"keep": True})
async def add(call: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    data = await state.get_data()
    await state.clear()  # ضغطة ثانية ما تضيف مرتين
    try:
        report = await packs.load(await fetch(bot, data["file"], data["size"]))
    except packs.BadPack as error:
        await show(call, f"⚠️ {esc(error)}", kb(back("admin_panel")))
        return
    lines = ["🎉 <b>انضاف الملف!</b>", ""]
    if report["exams"]:
        lines.append(f"✍️ {count(report['exams'], 'exam')}   ❓ {count(report['questions'], 'question')}")
    if report["lectures"]:
        lines.append(f"📚 {count(report['lectures'], 'lecture')}، بعدها فارغة")
    if not report["exams"] and not report["lectures"]:
        lines.append("كلشي بي موجود من قبل.")
    if report["skipped"]:
        lines.append(f"⏭ {count(report['skipped'], 'exam')} موجودة من قبل، ما تكررت.")
    if report["exams"]:
        lines += ["", "الطلاب يشوفونها من هسه بـ ✍️ الامتحانات."]
    if report["lectures"]:
        lines += ["", "حتى تعبيها: 📚 المحاضرات ← الفصل ← المحاضرة ← 📥 حط المحتوى.",
                  "وبعد كل ملف، زر «⏭ التالية» ياخذك للي وراها."]
    await show(call, "\n".join(lines), kb(
        btn("✍️ شوف الامتحانات وعدّل", f"mg_{report['code']}") if report["code"] else None,
        btn("📚 شوف المحاضرات وعبّيها", f"sh_{report['shelf']}") if report["shelf"] else None,
        back("admin_panel", "🛠 لوحة الإدارة")))
