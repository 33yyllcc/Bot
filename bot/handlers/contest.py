"""المسابقة من جهة الكروب: «مسابقة كيمياء» أو /quiz، وزر الإيقاف، وأجوبة الناس."""

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message, PollAnswer

from bot import chat_words, chats, clock, contests, rooms
from bot.ui import toast

router = Router()  # داخل راوتر الكروبات
answers = Router()

RUNNING = "🧠 المسابقة شغّالة هسه، جاوبوا 👆"
NO_QUESTIONS = "ماكو أسئلة كافية بهالمادة بعد. اكتبوا «مسابقة» وحدها، وتجي من كل المواد."


async def begin(bot: Bot, chat_id: int, thread_id: int | None, person_id: int | None, boss: bool, code: str) -> str | None:
    """يفتح مسابقة. يرجع سبب الرفض، أو None إذا بدت."""
    settings, room, now = await chats.get(chat_id), await rooms.of_chat(chat_id), clock.epoch()
    if await contests.running(chat_id):
        return RUNNING
    if not boss:
        if settings["who"] == "admins":
            return "🔒 بهالكروب الأدمنية بس يفتحون المسابقات."
        if room and room["phase"] == "study":
            return "📖 هسه وقت دراسة. المسابقة بالاستراحة 😉"
        old = await contests.last(chat_id)
        if old and now - old["ended_at"] < contests.AGAIN:
            return "⏳ توها خلصت مسابقة. دقيقتين ونسوي غيرها."
    limit = contests.QUESTIONS
    if room and room["phase"] == "rest":  # تخلص ويه الاستراحة
        limit = min(limit, (rooms.left_of(room) - contests.START_IN) // (contests.OPEN + contests.GAP + 3))
        if limit < contests.FEWEST:
            return "☕ ما بقى وقت بهالاستراحة. بالجاية!"
    contest_id = await contests.open_one(chat_id, thread_id, person_id, code, limit)
    if not contest_id:
        return RUNNING if await contests.running(chat_id) else NO_QUESTIONS
    await contests.announce(bot, contest_id)
    return None


async def asked(message: Message, bot: Bot, topic: str | None = None) -> None:
    from bot.handlers.telegram_groups import is_admin, thread_of

    await chats.remember(message.chat)
    spot = await contests.subject(topic) if topic else None
    if topic and not spot:
        await message.reply(NO_QUESTIONS)
        return
    refusal = await begin(bot, message.chat.id, thread_of(message), message.from_user and message.from_user.id,
                          await is_admin(message, message.chat.id), spot.code if spot else "")
    if refusal:
        await message.reply(refusal)


async def stop(message: Message, bot: Bot) -> None:
    """«وقف المسابقة»: لأدمنية الكروب واللي فتحها."""
    from bot.handlers.telegram_groups import is_admin

    contest = await contests.running(message.chat.id)
    if not contest:
        return
    mine = message.from_user and message.from_user.id == contest["by_id"]
    if not mine and not await is_admin(message, message.chat.id):
        await message.reply("🔒 يوقفها اللي فتحها، أو أدمنية الكروب.")
        return
    await contests.finish(bot, contest["id"])


@router.message(Command("quiz"))
async def quiz_command(message: Message, command: CommandObject, bot: Bot) -> None:
    _, topic, unknown = chat_words.details(chat_words.plain(command.args or ""))
    if unknown:
        await message.reply(NO_QUESTIONS)
        return
    await asked(message, bot, topic)


@router.callback_query(F.data.in_({"rq_new", "rq_stop"}))
async def pressed(call: CallbackQuery, bot: Bot) -> None:
    from bot.handlers.telegram_groups import is_admin, thread_of

    if not isinstance(call.message, Message):
        await toast(call, "اكتبوا «مسابقة» بالكروب 👇", alert=True)
        return
    chat_id, person = call.message.chat.id, call.from_user.id
    await chats.remember(call.message.chat)
    boss = await is_admin(call, chat_id)
    if call.data == "rq_new":
        old = await contests.last(chat_id)
        refusal = await begin(bot, chat_id, thread_of(call.message), person, boss, old["code"] if old else "")
        await toast(call, refusal or "🧠 يلا!", alert=bool(refusal))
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
