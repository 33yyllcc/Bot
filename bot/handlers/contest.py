"""المسابقة من جهة الكروب: «مسابقة كيمياء» أو /quiz، وزر الإيقاف، وأجوبة الناس."""

import contextlib

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message, PollAnswer

from bot import chat_words, chats, clock, contests, quiet, rooms
from bot.ui import LINE, btn, clip, count, esc, kb, rtl, toast

router = Router()  # داخل راوتر الكروبات
answers = Router()

RUNNING = "🧠 المسابقة شغّالة هسه، جاوبوا 👆"
NO_QUESTIONS = "ماكو أسئلة كافية بعد. أول ما تنضاف أسئلة للبوت نتنافس بيها."


async def barred(chat_id: int, boss: bool) -> str | None:
    """ليش ما تنفتح مسابقة هسه، أو None إذا تنفتح."""
    if await contests.running(chat_id):
        return RUNNING
    room = await rooms.of_chat(chat_id)
    if not boss:
        if (await chats.get(chat_id))["who"] == "admins":
            return "🔒 بهالكروب الأدمنية بس يفتحون المسابقات."
        if room and room["phase"] == "study":
            return "📖 هسه وقت دراسة. المسابقة بالاستراحة 😉"
        old = await contests.last(chat_id)
        if old and clock.epoch() - old["ended_at"] < contests.AGAIN:
            return "⏳ توها خلصت مسابقة. دقيقتين ونسوي غيرها."
    if fits(room) < contests.FEWEST:
        return "☕ ما بقى وقت بهالاستراحة. بالجاية!"
    return None


def fits(room) -> int:
    """كم سؤال. بالاستراحة: على گد الوقت الباقي، حتى تخلص وياها."""
    if not room or room["phase"] != "rest":
        return contests.QUESTIONS
    return min(contests.QUESTIONS, (rooms.left_of(room) - contests.START_IN) // (contests.OPEN + contests.GAP + 3))


async def begin(bot: Bot, chat_id: int, thread_id: int | None, person_id: int | None, boss: bool, code: str) -> str | None:
    """يفتح مسابقة. يرجع سبب الرفض، أو None إذا بدت."""
    if refusal := await barred(chat_id, boss):
        return refusal
    contest_id = await contests.open_one(chat_id, thread_id, person_id, code, fits(await rooms.of_chat(chat_id)))
    if not contest_id:
        return RUNNING if await contests.running(chat_id) else NO_QUESTIONS
    await contests.announce(bot, contest_id)
    return None


def picker(rows: list[dict], note: str = "") -> tuple[str, object]:
    """«أي مادة؟»: كل المواد اللي بيها أسئلة."""
    cells = [btn(f"📘 {clip(row['name'], 20)}", f"rq_go_{row['code']}") for row in rows]
    lines = [*([note, ""] if note else []), "🧠 <b>مسابقة الكروب</b>", LINE, "اختاروا المادة، وتبدي مباشرة 👇", "",
             *[f"📘 {esc(row['name'])}: {count(len(row['ids']), 'question')}" for row in rows]]
    return rtl("\n".join(lines)), kb(
        btn("🎲 من كل المواد", "rq_go_all"), *[cells[i:i + 2] for i in range(0, len(cells), 2)])


async def asked(message: Message, bot: Bot, topic: str | None = None) -> None:
    """«مسابقة كيمياء» تبدي مباشرة. «مسابقة» وحدها تسأل: أي مادة؟"""
    from bot.handlers.telegram_groups import is_admin, thread_of, unheard

    if await unheard(message, message.chat.id):
        return
    await chats.remember(message.chat)
    rows, boss = await contests.subjects(), await is_admin(message, message.chat.id)
    code = "" if topic == chat_words.EVERY or len(rows) < 2 else None
    if topic and topic != chat_words.EVERY:
        code = await contests.find(topic)
        if code and len(await contests.draw(code, contests.FEWEST)) < contests.FEWEST:
            code = None
    if refusal := await barred(message.chat.id, boss):
        await quiet.note(message, refusal)
    elif code is not None:
        refusal = await begin(bot, message.chat.id, thread_of(message), message.from_user and message.from_user.id, boss,
                              code)
        if refusal:
            await quiet.note(message, refusal)
    elif rows:
        text, markup = picker(rows, f"⚠️ ماكو أسئلة كافية بـ «{esc(topic)}» بعد." if topic else "")
        await quiet.note(message, text, markup, quiet.QUESTION)
    else:
        await quiet.note(message, NO_QUESTIONS)


async def stop(message: Message, bot: Bot) -> None:
    """«وقف المسابقة»: لأدمنية الكروب واللي فتحها."""
    from bot.handlers.telegram_groups import is_admin, unheard

    contest = await contests.running(message.chat.id)
    if not contest or await unheard(message, message.chat.id):
        return
    mine = message.from_user and message.from_user.id == contest["by_id"]
    if not mine and not await is_admin(message, message.chat.id):
        await quiet.note(message, "🔒 يوقفها اللي فتحها، أو أدمنية الكروب.")
        return
    await contests.finish(bot, contest["id"])


@router.message(Command("quiz"))
async def quiz_command(message: Message, command: CommandObject, bot: Bot) -> None:
    topic, unknown = chat_words.quiz_topic(chat_words.plain(command.args or ""))
    await asked(message, bot, clip(command.args, 40) if unknown else topic)


@router.callback_query(F.data.regexp(r"^rq_(new|same|stop|go_(all|s\d+))$"))
async def pressed(call: CallbackQuery, bot: Bot) -> None:
    from bot.handlers.telegram_groups import CLOSED, is_admin, thread_of, unheard

    if not isinstance(call.message, Message):
        await toast(call, "اكتبوا «مسابقة» بالكروب 👇", alert=True)
        return
    chat_id, person = call.message.chat.id, call.from_user.id
    if await unheard(call, chat_id):
        await toast(call, CLOSED, alert=True)
        return
    await chats.remember(call.message.chat)
    boss = await is_admin(call, chat_id)
    if call.data != "rq_stop":
        refusal, rows = await barred(chat_id, boss), await contests.subjects()
        if not refusal and call.data == "rq_new" and len(rows) > 1:
            text, markup = picker(rows)
            quiet.fades(await bot.send_message(  # مو answer: ممكن انضغط من نسخة يشوفها شخص واحد
                chat_id, text, reply_markup=markup, message_thread_id=thread_of(call.message)), quiet.QUESTION)
            return
        if call.data == "rq_same" and (old := await contests.last(chat_id)):
            code = old["code"]
        else:
            code = call.data.removeprefix("rq_go_") if call.data.startswith("rq_go_s") else ""
        refusal = refusal or await begin(bot, chat_id, thread_of(call.message), person, boss, code)
        await toast(call, refusal or "🧠 يلا!", alert=bool(refusal))
        if not refusal and call.data.startswith("rq_go_"):  # انختارت المادة: السؤال خلص شغله
            with contextlib.suppress(TelegramAPIError):
                await call.message.delete()
        return
    contest = await contests.running(chat_id)
    if not contest:
        await toast(call, "خلصت هالمسابقة", alert=True)
    elif boss or person == contest["by_id"]:
        await toast(call, "✋ وقفت المسابقة")
        await contests.finish(bot, contest["id"])
    else:
        await toast(call, "🔒 يوقفها اللي فتحها، أو أدمنية الكروب", alert=True)


@answers.poll_answer()
async def answered(answer: PollAnswer) -> None:
    if answer.user and answer.option_ids:
        await contests.answered(answer.poll_id, answer.user, answer.option_ids[0])
