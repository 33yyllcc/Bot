"""تليگرام وهمي: يستلم كل اللي يدزه البوت ويرفض اللي يرفضه تليگرام الحقيقي (تنسيق، روابط، أطوال)."""

import asyncio
import itertools
import logging
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

os.environ.update(BOT_TOKEN="1:TEST", FOUNDER_ID="1", BACKUP_PASSWORD="", BAIT_SECRETS="/nonexistent")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from aiogram import Dispatcher
from aiogram import types as t
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

from bot import alerts, app, broadcaster, clock, membership, ui
from bot.config import config
from bot.database import db
from bot.handlers import board
from bot.handlers.admin.intake import Board
from bot.middlewares import Pace
from bot.ui import Painted

FOUNDER = 1
TAGS = {"b", "i", "u", "s", "code", "pre", "a", "blockquote", "tg-spoiler"}
BOT_USER = t.User(id=999, is_bot=True, first_name="بيت السادس", username="bait_test_bot")


def html_problem(text: str) -> str | None:
    opened = []
    for part in re.finditer(r"<(/?)([a-z-]*)([^<>]*)>?", text):
        closing, tag, rest = part.groups()
        if tag not in TAGS or not part[0].endswith(">"):
            return f"can't parse entities: unsupported tag {part[0][:30]!r}"
        if tag == "a" and not closing and not re.fullmatch(r' href="[^"]+"', rest):
            return "can't parse entities: bad link"
        if not closing:
            opened.append(tag)
        elif not opened or opened.pop() != tag:
            return f"can't parse entities: unexpected end tag {tag}"
    return f"can't parse entities: can't find end of {opened[-1]}" if opened else None


EFFECT_IDS = {name: list(ids) for name, ids in ui.EFFECTS.items()}


def colours_of(markup) -> None:
    """قاعدة الألوان على كل كيبورد يطلع من البوت: زرين أو أكثر بصف = أزرق، زر وحده = أخضر، والأحمر للحذف والإنهاء."""
    for row in markup.inline_keyboard if markup else []:
        for button in row:
            if isinstance(button, Painted):  # لون إله معنى: اختاره المالك، أو خيارات سؤال
                continue
            allowed = ("primary", "danger") if len(row) > 1 else ("success", "danger")
            assert button.style in allowed, f"لون غلط ({button.style}) على «{button.text}» بصف بيه {len(row)}"


class FakeTelegram(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.ids = itertools.count(1000)
        self.chats: dict[int, dict[int, t.Message]] = {}
        self.calls: list = []
        self.alerts: dict[int, list[str]] = {}
        self.members: dict[str, set[int]] = {}
        self.blocked: set[int] = set()
        self.files: dict[str, bytes] = {"pic": b"JPEG"}
        self.broken_channels: set[str] = set()
        self.effects: dict[int, str] = {}  # الرسالة ← الحركة اللي وصلت وياها
        self.bad_effects: set[str] = set()
        self.silent: set[int] = set()

    async def close(self) -> None:
        pass

    async def stream_content(self, url, *args, **kwargs):
        yield self.files[url.rsplit("/", 1)[1]]

    async def make_request(self, bot, method, timeout=None):
        name = type(method).__name__
        self.calls.append(method)

        def refuse(reason: str):
            raise TelegramBadRequest(method=method, message=f"Bad Request: {reason}")

        text = getattr(method, "text", None) if name in ("SendMessage", "EditMessageText") else getattr(
            method, "caption", None)
        if name in ("SendMessage", "EditMessageText"):
            if not (text or "").strip():
                refuse("message text is empty")
            if len(re.sub(r"<[^>]+>", "", text)) > 4096:
                refuse("message is too long")
        elif text and len(re.sub(r"<[^>]+>", "", text)) > 1024:
            refuse("message caption is too long")
        mode = getattr(method, "parse_mode", None)
        if text and mode is not None and (problem := html_problem(text)):
            refuse(problem)
        markup = getattr(method, "reply_markup", None)
        colours_of(markup)
        for button in itertools.chain(*(markup.inline_keyboard if markup else [])):
            if button.url is not None and not re.match(r"^https?://[\w.-]+\.[a-z]{2,}", button.url, re.I):
                refuse("BUTTON_URL_INVALID")
            if button.callback_data is not None and not 1 <= len(button.callback_data.encode()) <= 64:
                refuse("BUTTON_DATA_INVALID")
            if button.style not in (None, "primary", "success", "danger"):
                refuse("BUTTON_STYLE_INVALID")

        if name == "GetMe":
            return BOT_USER
        effect = getattr(method, "message_effect_id", None)
        if effect and (effect in self.bad_effects or not effect.isdigit()):
            refuse("EFFECT_ID_INVALID")
        if name == "GetChat":
            if str(method.chat_id) not in self.members:
                refuse("chat not found")
            public = str(method.chat_id).startswith("@")
            return t.ChatFullInfo(id=-100 if public else int(method.chat_id), type="channel", title="القناة",
                                  username=str(method.chat_id).lstrip("@") if public else None,
                                  accent_color_id=0, max_reaction_count=0,
                                  accepted_gift_types=t.AcceptedGiftTypes(
                                      unlimited_gifts=False, limited_gifts=False, unique_gifts=False,
                                      premium_subscription=False, gifts_from_channels=False))
        if name == "GetChatMember":
            return self._member(method, refuse)
        if name == "GetChatMemberCount":
            if str(method.chat_id) in self.broken_channels:
                refuse("member list is inaccessible")
            return 1000 + len(self.members.get(str(method.chat_id), ()))
        if name == "CreateChatInviteLink":
            return t.ChatInviteLink(invite_link="https://t.me/+PrivateLink", creator=BOT_USER, creates_join_request=False,
                                    is_primary=False, is_revoked=False)
        if name == "DeleteMessages":
            for message_id in method.message_ids:
                self.chats.get(int(method.chat_id), {}).pop(message_id, None)
            return True
        if name in ("CopyMessages", "ForwardMessages"):
            return [t.MessageId(message_id=self._store(bot, method, "SendPhoto", "", None, refuse).message_id)
                    for _ in method.message_ids]
        if name == "GetFile":
            return t.File(file_id=method.file_id, file_unique_id="u", file_path=method.file_id)
        if name == "AnswerCallbackQuery":
            if method.text:
                self.alerts.setdefault(int(method.callback_query_id.split(":")[0]), []).append(method.text)
            return True
        if name == "DeleteMessage":
            if self.chats.get(int(method.chat_id), {}).pop(method.message_id, None) is None:
                refuse("message to delete not found")
            return True
        if name == "SendMediaGroup":
            return [self._store(bot, method, "SendPhoto", item.caption, None, refuse) for item in method.media]
        if name.startswith(("Send", "Copy", "Forward", "EditMessage")) and name != "SendChatAction":
            return self._store(bot, method, name, text, markup, refuse)
        return True

    def _member(self, method, refuse):
        channel = str(method.chat_id)
        if channel in self.broken_channels or (channel not in self.members and channel != "-100"):
            refuse("member list is inaccessible")
        user = t.User(id=method.user_id, is_bot=method.user_id == BOT_USER.id, first_name="x")
        if method.user_id == BOT_USER.id and "admin" in self.broken_channels:
            return t.ChatMemberLeft(user=user)
        if method.user_id in (BOT_USER.id, 1):
            return t.ChatMemberOwner(user=user, is_anonymous=False)
        inside = method.user_id in self.members.get(channel, set())
        return t.ChatMemberMember(user=user) if inside else t.ChatMemberLeft(user=user)

    def _store(self, bot, method, name, text, markup, refuse):
        chat_id = int(method.chat_id)
        if chat_id in self.blocked:
            raise TelegramForbiddenError(method=method, message="Forbidden: bot was blocked by the user")
        chat = self.chats.setdefault(chat_id, {})
        if name.startswith("Edit"):
            old = chat.get(method.message_id)
            if old is None:
                refuse("message to edit not found")
            if name == "EditMessageReplyMarkup":
                text = old.text if old.text is not None else old.caption
            elif (old.text is None) == (name == "EditMessageText"):
                refuse("there is no text in the message to edit")
            if (old.text if old.text is not None else old.caption) == text and old.reply_markup == markup:
                refuse("message is not modified")
            message_id, name = method.message_id, "SendMessage" if old.text is not None else "SendPhoto"
        else:
            message_id = next(self.ids)
        media = None if name == "SendMessage" else name
        message = t.Message(message_id=message_id, date=datetime.now(UTC), chat=t.Chat(id=chat_id, type="private"),
                            from_user=BOT_USER, text=None if media else text, caption=(text or "") if media else None,
                            reply_markup=markup).as_(bot)
        chat[message_id] = message
        if getattr(method, "message_effect_id", None):
            self.effects[message_id] = method.message_effect_id
        if getattr(method, "disable_notification", None):
            self.silent.add(message_id)
        return message if name != "CopyMessage" else t.MessageId(message_id=message_id)


class Phone:
    """تلفون طالب: يكتب، ويضغط الزر من اسمه مثل ما يشوفه."""

    def __init__(self, world, user_id: int, first: str = "Ali", username: str | None = None) -> None:
        self.world, self.id = world, user_id
        self.user = t.User(id=user_id, is_bot=False, first_name=first, username=username)

    @property
    def messages(self) -> list[t.Message]:
        return list(self.world.tg.chats.get(self.id, {}).values())

    @property
    def screen(self) -> str:
        last = self.messages[-1]
        return last.text or last.caption or ""

    @property
    def alerts(self) -> list[str]:
        return self.world.tg.alerts.get(self.id, [])

    def everything(self) -> str:
        return "\n".join((m.text or m.caption or "") for m in self.messages)

    def buttons(self, message=None) -> list[t.InlineKeyboardButton]:
        markup = (message or self.messages[-1]).reply_markup
        return list(itertools.chain(*(markup.inline_keyboard if markup else [])))

    async def say(self, text: str | None = None, **extra):
        message = t.Message(message_id=next(self.world.tg.ids), date=datetime.now(UTC),
                            chat=t.Chat(id=self.id, type="private"), from_user=self.user, text=text, **extra)
        await self.world.feed(message=message)
        return self.screen if self.messages else ""

    async def press(self, data: str, message=None):
        message = message or (self.messages[-1] if self.messages else t.Message(
            message_id=1, date=datetime.now(UTC), chat=t.Chat(id=self.id, type="private"), from_user=BOT_USER, text="…"))
        await self.world.feed(callback_query=t.CallbackQuery(
            id=f"{self.id}:{next(self.world.tg.ids)}", from_user=self.user, chat_instance="c", message=message, data=data))
        return self.screen if self.messages else ""

    async def send(self, kind: str, file_id: str = "F", name: str | None = None, caption: str | None = None, **extra):
        """يدز ملف أو صورة أو صوت."""
        base = {"file_id": file_id, "file_unique_id": "u"}
        media = {
            "photo": lambda: [t.PhotoSize(width=9, height=9, **base)],
            "document": lambda: t.Document(file_name=name, file_size=9, **base),
            "video": lambda: t.Video(width=9, height=9, duration=9, file_name=name, **base),
            "audio": lambda: t.Audio(duration=9, title=name, **base),
            "voice": lambda: t.Voice(duration=9, **base),
        }[kind]()
        return await self.say(None, caption=caption, **{kind: media}, **extra)

    async def quiz(self, question: str, options: list[str], right: int | None, why: str | None = None):
        poll = t.Poll(id="1", question=question, options=[
            t.PollOption(persistent_id=str(n), text=text, voter_count=0) for n, text in enumerate(options)],
            total_voter_count=0, is_closed=False, is_anonymous=True, type="quiz", allows_multiple_answers=False,
            allows_revoting=False, members_only=False, explanation=why,
            correct_option_ids=None if right is None else [right])
        return await self.say(None, poll=poll)

    async def tap(self, label: str):
        for message in reversed(self.messages):
            for button in self.buttons(message):
                if label in button.text and button.callback_data:
                    return await self.press(button.callback_data, message)
        raise AssertionError(f"ماكو زر «{label}». الموجود: {[b.text for b in self.buttons()]}")

    async def register(self, name: str = "علي حسين كريم", show: bool = True):
        await self.say("/start")
        await self.tap("نبدي")
        await self.say(name)
        await self.say("15/08/2008")
        await self.tap("إي، بيّنه" if show else "اخفيه")
        return self


class World:
    def __init__(self, dp: Dispatcher) -> None:
        self.tg, self.dp = FakeTelegram(), dp
        self.bot = app.build_bot(session=self.tg)
        self.updates = itertools.count(1)

    async def feed(self, **what) -> None:
        await self.dp.feed_update(self.bot, t.Update(update_id=next(self.updates), **what))
        await asyncio.sleep(0)

    def phone(self, user_id: int, first: str = "Ali", username: str | None = None) -> Phone:
        return Phone(self, user_id, first, username)

    async def moved(self, channel: str, user_id: int, joined: bool = True, chat_id: int = -100) -> None:
        """تليگرام يخبر البوت إن واحد دخل القناة أو طلع منها."""
        (self.tg.members.setdefault(channel, set()).add if joined else self.tg.members[channel].discard)(user_id)
        person = t.User(id=user_id, is_bot=False, first_name="x")
        states = [t.ChatMemberLeft(user=person), t.ChatMemberMember(user=person)]
        await self.feed(chat_member=t.ChatMemberUpdated(
            chat=t.Chat(id=chat_id, type="channel", title="القناة", username=channel.lstrip("@") or None),
            from_user=person, date=datetime.now(UTC), old_chat_member=states[not joined], new_chat_member=states[joined]))

    async def bot_status(self, chat: t.Chat, by: int, now: str, was: str = "left") -> None:
        """تليگرام يخبر البوت إن صلاحيته تغيرت بمكان، أو واحد حظره."""
        def state(name: str):
            if name == "administrator":
                return t.ChatMemberAdministrator(
                    user=BOT_USER, can_be_edited=False, is_anonymous=False, can_manage_chat=True, can_delete_messages=True,
                    can_manage_video_chats=False, can_restrict_members=False, can_promote_members=False,
                    can_change_info=False, can_invite_users=True, can_post_stories=False, can_edit_stories=False,
                    can_delete_stories=False, can_send_welcome_messages=False)
            return {"kicked": t.ChatMemberBanned(user=BOT_USER, until_date=datetime.now(UTC)),
                    "member": t.ChatMemberMember(user=BOT_USER)}.get(name, t.ChatMemberLeft(user=BOT_USER))

        await self.feed(my_chat_member=t.ChatMemberUpdated(
            chat=chat, from_user=t.User(id=by, is_bot=False, first_name="x"), date=datetime.now(UTC),
            old_chat_member=state(was), new_chat_member=state(now)))

    async def settle(self) -> None:
        """ينتظر شغل الخلفية (إذاعة، إشعارات) يخلص."""
        while broadcaster._tasks:
            await asyncio.gather(*list(broadcaster._tasks), return_exceptions=True)
            await asyncio.sleep(0)

    async def staff(self, user_id: int, role: str = "admin") -> Phone:
        await db.run("INSERT OR REPLACE INTO staff (user_id, role, added_by) VALUES (?, ?, 1)", user_id, role)
        return await self.phone(user_id).register("أحمد كريم علي")


@pytest.fixture(scope="session")
def dispatcher() -> Dispatcher:
    return app.build_dispatcher()


@pytest.fixture
def data_dir(tmp_path):
    object.__setattr__(config, "data_dir", tmp_path)
    membership.reset()
    board.forget_kept()
    alerts._last.clear()
    for name, ids in EFFECT_IDS.items():  # اختبار يرفض حركة ما يأثر على اللي بعده
        ui.EFFECTS[name][:] = ids
    return tmp_path


@pytest.fixture
async def world(data_dir, dispatcher, monkeypatch, caplog):
    monkeypatch.setattr(Pace, "LIMIT", 10_000)
    monkeypatch.setattr(Board, "WAIT", 0)
    caplog.set_level(logging.ERROR)
    await app.open_data()
    place = World(dispatcher)
    yield place
    await db.close()
    broken = [record for record in caplog.records if record.levelno >= logging.ERROR]
    assert not broken or getattr(place, "errors_expected", False), broken[0].getMessage() + str(broken[0].exc_text)


@pytest.fixture
async def ali(world) -> Phone:
    return await world.phone(10, username="ali_h").register()


@pytest.fixture
async def founder(world) -> Phone:
    return await world.phone(FOUNDER).register("المؤسس مال البوت")


@pytest.fixture
def at(monkeypatch):
    """يغير وقت البوت: at("2027-01-05 08:30")."""
    def move(text: str) -> None:
        moment = datetime.fromisoformat(text).replace(tzinfo=clock.BAGHDAD)
        monkeypatch.setattr(clock, "now", lambda: moment)
    return move


async def add_quiz(questions: int = 3, name: str = "امتحان الحركة") -> int:
    subject = (await db.run("INSERT INTO exams.subjects (name) VALUES ('فيزياء <1> & _x_')")).id
    chapter = (await db.run("INSERT INTO exams.chapters (subject_id, name) VALUES (?, 'الفصل *الأول*')", subject)).id
    topic = (await db.run("INSERT INTO exams.topics (chapter_id, name) VALUES (?, 'السرعة [م/ث]')", chapter)).id
    quiz = (await db.run("INSERT INTO exams.quizzes (topic_id, name) VALUES (?, ?)", topic, name)).id
    for number in range(questions):
        await db.run(
            """INSERT INTO exams.questions (quiz_id, question_text, correct_answer, wrong1, wrong2, wrong3)
               VALUES (?, ?, ?, 'غلط < 1', 'غلط & 2', 'غلط _3_')""", quiz, f"سؤال رقم {number}: 3 < 5 & x_1?", f"صح{number}")
    return quiz
