"""🃏 بطاقات الحفظ: سؤال على وجه وجوابه على الثاني. اللي يعرفها تبتعد مواعيدها، واللي ينساها ترجعله.

البطاقات بمجموعات (كيمياء الفصل الأول، كلمات إنكليزي…)، وكل مجموعة إلها رابط: صديقه يفتحه وتنسخ عنده.
"""

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import clock, invites, people, points
from bot.database import db
from bot.decks import BOXES, KNOWN, MAX_CARDS, MAX_DECKS, card_of, cards_in, deck_of, due_total, next_card, put
from bot.ui import HOME, OK, RED, ask, back, btn, clip, count, esc, kb, link, react, short_name, show, toast

router = Router()

PAGE = 10
HOW = ("اكتب كل بطاقة بسطر، وبين السؤال وجوابه علامة <b>=</b>\n\n"
       "<code>عاصمة العراق = بغداد\napple = تفاحة</code>\n\n"
       "<i>الجواب طويل؟ دز بطاقة وحدة: السؤال بأول سطر، والجواب جواه.</i>")


class Cards(StatesGroup):
    name = State()
    add = State()
    rename = State()


# ---------------------------------------------------------------- المجموعات

@router.callback_query(F.data == "cards_menu")
async def menu(call: CallbackQuery, state: FSMContext, user) -> None:
    await state.clear()
    user_id = user["user_id"]
    await points.visit(user_id, "cards")
    decks = await db.all(
        """SELECT d.*, COUNT(c.id) AS n, SUM(c.due <= ?) AS due FROM decks d LEFT JOIN cards c ON c.deck_id = d.id
           WHERE d.user_id = ? GROUP BY d.id ORDER BY due DESC, d.id""", clock.day(), user_id)
    due = sum(deck["due"] or 0 for deck in decks)
    lines = ["🃏 <b>بطاقات الحفظ</b>", "",
             "للتعاريف، القوانين، وكلمات الإنكليزي: تشوف السؤال، تتذكر الجواب، وتقلب البطاقة.",
             "اللي تعرفها ترجعلك بعد أيام، واللي تنساها ترجعلك بسرعة، لحد ما تثبت كلها."]
    if decks:
        lines += ["", f"📌 للمراجعة اليوم: <b>{count(due, 'card') if due else 'خلصتهن 🎉'}</b>"]
    cells = [btn(f"🗂 {clip(deck['name'], 18)}" + (f" ({deck['due']})" if deck["due"] else ""), f"cards_deck_{deck['id']}")
             for deck in decks]
    await show(call, "\n".join(lines), kb(
        btn(f"🚀 راجع كلهن ({due})", "cards_go_0") if due and len(decks) > 1 else None,
        *[cells[i:i + 2] for i in range(0, len(cells), 2)],
        btn("➕ مجموعة جديدة", "cards_new") if len(decks) < MAX_DECKS else None, HOME))


@router.callback_query(F.data == "cards_new")
async def ask_name(call: CallbackQuery, state: FSMContext) -> None:
    await ask(call, state, Cards.name, "🗂 شنو اسم المجموعة؟ مثال: <i>كيمياء الفصل الأول</i>", "cards_menu")


@router.message(Cards.name, F.text)
async def got_name(message: Message, state: FSMContext, user) -> None:
    if await db.value("SELECT COUNT(*) FROM decks WHERE user_id = ?", user["user_id"]) >= MAX_DECKS:
        await state.clear()
        await message.answer(f"⚠️ لحد {MAX_DECKS} مجموعة. احذف وحدة أول.", reply_markup=kb(back("cards_menu")))
        return
    deck = await db.run("INSERT INTO decks (user_id, name, code) VALUES (?, ?, ?)",
                        user["user_id"], clip(message.text, 40), people.new_code(8))
    await state.set_data({"deck": deck.id})
    await react(message, OK)
    await ask(message, state, Cards.add, f"✍️ <b>هسه بطاقاتها</b>\n\n{HOW}", f"cards_deck_{deck.id}")


async def deck_screen(event, user_id: int, deck_id: int, note: str | None = None) -> None:
    deck = await deck_of(user_id, deck_id)
    if not deck:
        await show(event, "هالمجموعة انحذفت.", kb(back("cards_menu")))
        return
    row = await db.one("SELECT COUNT(*) AS n, SUM(due <= ?) AS due, SUM(box >= ?) AS known FROM cards WHERE deck_id = ?",
                       clock.day(), KNOWN, deck_id)
    due, total = row["due"] or 0, row["n"]
    lines = [f"🗂 <b>{esc(deck['name'])}</b>", ""]
    if total:
        lines += [f"🃏 {count(total, 'card')} · ثابتة بذاكرتك: {row['known'] or 0}",
                  f"📌 للمراجعة اليوم: <b>{count(due, 'card') if due else 'خلصتهن 🎉'}</b>"]
    else:
        lines.append("بعدها فارغة. ضيف أول بطاقة 👇")
    if note:
        lines += ["", note]
    url = f"https://t.me/{(await event.bot.me()).username}?start=f_{deck['code']}"
    share = link("📤 انطيها لربعك", invites.share(url, f"بطاقات حفظ: {deck['name']} ({count(total, 'card')}) 🃏"))
    await show(event, "\n".join(lines), kb(
        btn(f"🚀 راجع ({due})", f"cards_go_{deck_id}") if due else btn("🔁 راجعهن كلهن", f"cards_all_{deck_id}") if total
        else None,
        [btn("➕ ضيف بطاقات", f"cards_add_{deck_id}"), btn("📋 البطاقات", f"cards_list_{deck_id}_0") if total else None],
        share if total else None,
        [btn("✏️ الاسم", f"cards_name_{deck_id}"), btn("🗑 احذفها", f"cards_drop_{deck_id}", RED)],
        [back("cards_menu"), HOME]))


@router.callback_query(F.data.regexp(r"^cards_deck_\d+$"))
async def open_deck(call: CallbackQuery, state: FSMContext, user) -> None:
    await state.clear()
    await deck_screen(call, user["user_id"], int(call.data.rsplit("_", 1)[1]))


@router.callback_query(F.data.regexp(r"^cards_(add|name)_\d+$"))
async def ask_more(call: CallbackQuery, state: FSMContext, user) -> None:
    _, what, raw = call.data.split("_")
    if deck := await deck_of(user["user_id"], int(raw)):
        await state.set_data({"deck": deck["id"]})
        await ask(call, state, Cards.add if what == "add" else Cards.rename,
                  f"✍️ <b>{esc(deck['name'])}</b>\n\n{HOW}" if what == "add" else "✏️ شنو الاسم الجديد؟",
                  f"cards_deck_{deck['id']}")


@router.message(Cards.rename, F.text)
async def got_rename(message: Message, state: FSMContext, user) -> None:
    deck_id = (await state.get_data())["deck"]
    await state.clear()
    await db.run("UPDATE decks SET name = ? WHERE id = ? AND user_id = ?", clip(message.text, 40), deck_id, user["user_id"])
    await react(message, OK)
    await deck_screen(message, user["user_id"], deck_id)


@router.message(Cards.add, F.text)
async def got_cards(message: Message, state: FSMContext, user) -> None:
    deck_id, found = (await state.get_data())["deck"], cards_in(message.text)
    if not found:
        await message.answer(f"⚠️ ما فهمتها. {HOW}")
        return
    if not await deck_of(user["user_id"], deck_id):
        await state.clear()
        await message.answer("هالمجموعة انحذفت.", reply_markup=kb(back("cards_menu")))
        return
    added = await put(deck_id, found)
    await state.clear()
    await react(message, OK)
    await deck_screen(message, user["user_id"], deck_id, f"✅ انضاف {count(added, 'card')}. وعندك بعد؟ اضغط «ضيف بطاقات»."
                      if added else f"⚠️ المجموعة ممتلية ({MAX_CARDS} بطاقة) أو هالبطاقات موجودة.")


@router.callback_query(F.data.regexp(r"^cards_(list|rm)_\d+_\d+$"))
async def listing(call: CallbackQuery, user) -> None:
    """البطاقات برقم، والضغط على الرقم يحذفها."""
    _, what, first, second = call.data.split("_")
    if what == "rm":
        card = await card_of(user["user_id"], int(first))
        if not card:
            await toast(call, "انحذفت قبل")
            return
        await db.run("DELETE FROM cards WHERE id = ?", card["id"])
        await toast(call, "🗑 انحذفت")
        deck_id = card["deck_id"]
    else:
        deck_id = int(first)
    page, deck = int(second), await deck_of(user["user_id"], deck_id)
    rows = await db.all("SELECT * FROM cards WHERE deck_id = ? ORDER BY id DESC LIMIT ? OFFSET ?",
                        deck_id, PAGE + 1, page * PAGE) if deck else []
    if not rows:
        await deck_screen(call, user["user_id"], deck_id)
        return
    lines = [f"📋 <b>{esc(deck['name'])}</b>", ""]
    lines += [f"<b>{n}.</b> {esc(clip(row['front'], 80))}\n     {esc(clip(row['back'], 80))}"
              for n, row in enumerate(rows[:PAGE], 1)]
    lines += ["", "🗑 اضغط رقم البطاقة حتى تنحذف."]
    cells = [btn(str(n), f"cards_rm_{row['id']}_{page}") for n, row in enumerate(rows[:PAGE], 1)]
    await show(call, "\n".join(lines), kb(
        *[cells[i:i + 5] for i in range(0, len(cells), 5)],
        [btn("➡️ قبلها", f"cards_list_{deck_id}_{page - 1}") if page else None,
         btn("بعدها ⬅️", f"cards_list_{deck_id}_{page + 1}") if len(rows) > PAGE else None],
        back(f"cards_deck_{deck_id}")))


@router.callback_query(F.data.regexp(r"^cards_drop_\d+(_yes)?$"))
async def drop(call: CallbackQuery, user) -> None:
    deck_id = int(call.data.split("_")[2])
    deck = await deck_of(user["user_id"], deck_id)
    if deck and call.data.endswith("yes"):
        async with db.tx():
            await db.run("DELETE FROM cards WHERE deck_id = ?", deck_id)
            await db.run("DELETE FROM decks WHERE id = ?", deck_id)
        await toast(call, "🗑 انحذفت المجموعة")
        deck = None
    if not deck:
        await show(call, "🗑 انحذفت المجموعة.", kb(back("cards_menu", "🃏 بطاقاتي")))
        return
    await show(call, f"🗑 <b>تحذف «{esc(deck['name'])}» وكل بطاقاتها؟</b>",
               kb([btn("⬅️ لا", f"cards_deck_{deck_id}"), btn("إي، احذفها", f"cards_drop_{deck_id}_yes", RED)]))


# ---------------------------------------------------------------- المراجعة

async def ask_card(call: CallbackQuery, user_id: int, deck_id: int) -> None:
    card = await next_card(user_id, deck_id)
    if not card:
        await show(call, "🎉 <b>خلصت بطاقات اليوم!</b>\n\nترجعلك بمواعيدها، وكل ما تعرفها تبتعد أكثر.",
                   kb([btn("🃏 بطاقاتي", "cards_menu"), HOME]))
        return
    text = f"🃏 <i>باقي {count(await due_total(user_id, deck_id), 'card')}</i>\n\n❓ <b>{esc(card['front'])}</b>"
    await show(call, f"{text}\n\n<i>تذكر الجواب، وبعدها اقلبها.</i>",
               kb(btn("👀 اقلب البطاقة", f"cards_flip_{card['id']}_{deck_id}"),
                  back(f"cards_deck_{deck_id}" if deck_id else "cards_menu", "✖️ كافي هسه")))


@router.callback_query(F.data.regexp(r"^cards_(go|all)_\d+$"))
async def begin(call: CallbackQuery, user) -> None:
    _, what, raw = call.data.split("_")
    if what == "all" and await deck_of(user["user_id"], int(raw)):  # مراجعة زيادة قبل الموعد
        await db.run("UPDATE cards SET due = ? WHERE deck_id = ?", clock.day(), int(raw))
    await ask_card(call, user["user_id"], int(raw))


@router.callback_query(F.data.regexp(r"^cards_(flip|yes|no)_\d+_\d+$"))
async def turn(call: CallbackQuery, bot: Bot, user) -> None:
    _, what, card_id, deck_id = call.data.split("_")
    card = await card_of(user["user_id"], int(card_id))
    if not card or (what != "flip" and card["due"] > clock.day()):  # انحذفت، أو ضغطتين سريعات
        await ask_card(call, user["user_id"], int(deck_id))
        return
    if what == "flip":
        await show(call, f"❓ <b>{esc(card['front'])}</b>\n\n✅ {esc(card['back'])}\n\nعرفتها؟", kb(
            [btn("😵 نسيتها", f"cards_no_{card_id}_{deck_id}"), btn("😎 عرفتها", f"cards_yes_{card_id}_{deck_id}")],
            back(f"cards_deck_{deck_id}" if int(deck_id) else "cards_menu", "✖️ كافي هسه")))
        return
    box = min(card["box"] + 1, len(BOXES) - 1) if what == "yes" else 0
    await db.run("UPDATE cards SET box = ?, due = ?, seen = ? WHERE id = ?",
                 box, clock.day(BOXES[box]), clock.epoch(), card["id"])
    if what == "yes":
        await toast(call, f"😎 ترجعلك بعد {count(BOXES[box], 'day')}")
        if card["box"] < KNOWN <= box:  # ثبتت بذاكرته
            await points.bump(user["user_id"], "cards", "")
    else:
        await toast(call, "🔁 ترجعلك بعد شوية")
    await ask_card(call, user["user_id"], int(deck_id))
    if not await next_card(user["user_id"], int(deck_id)):
        await points.celebrate(bot, user["user_id"])


# ---------------------------------------------------------------- مشاركة مجموعة

async def open_link(event, user_id: int, code: str) -> None:
    """رابط f_CODE: صديقه انطاه مجموعة بطاقات."""
    deck = await db.one("""SELECT d.*, u.full_name, u.first_name, (SELECT COUNT(*) FROM cards WHERE deck_id = d.id) AS n
                           FROM decks d JOIN users u ON u.user_id = d.user_id WHERE d.code = ?""", code.upper())
    if not deck or not deck["n"]:
        await show(event, "🃏 هالمجموعة انحذفت أو بعدها فارغة.", kb([btn("🃏 بطاقاتي", "cards_menu"), HOME]))
        return
    if deck["user_id"] == user_id:
        await deck_screen(event, user_id, deck["id"])
        return
    name = esc(short_name(deck["full_name"] or deck["first_name"]))
    await show(event, f"🃏 <b>{name}</b> ينطيك مجموعة «<b>{esc(deck['name'])}</b>»: {count(deck['n'], 'card')}.\n\n"
                      "تنضاف لبطاقاتك وتراجعها بمواعيدك إنت.",
               kb(btn("✅ ضيفها عندي", f"cards_take_{deck['code']}"), [btn("🃏 بطاقاتي", "cards_menu"), HOME]))


@router.callback_query(F.data.regexp(r"^cards_take_\w+$"))
async def take(call: CallbackQuery, user) -> None:
    user_id = user["user_id"]
    source = await db.one("SELECT * FROM decks WHERE code = ?", call.data.rsplit("_", 1)[1])
    if not source or source["user_id"] == user_id:
        await toast(call, "هالمجموعة انحذفت", alert=True)
        return
    mine = await db.one("SELECT * FROM decks WHERE user_id = ? AND name = ?", user_id, source["name"])
    if not mine:
        if await db.value("SELECT COUNT(*) FROM decks WHERE user_id = ?", user_id) >= MAX_DECKS:
            await toast(call, f"عندك {MAX_DECKS} مجموعة. احذف وحدة أول", alert=True)
            return
        await db.run("INSERT INTO decks (user_id, name, code) VALUES (?, ?, ?)",
                     user_id, source["name"], people.new_code(8))
        mine = await db.one("SELECT * FROM decks WHERE user_id = ? AND name = ?", user_id, source["name"])
    cards = await db.all("SELECT front, back FROM cards WHERE deck_id = ? ORDER BY id", source["id"])
    added = await put(mine["id"], [(card["front"], card["back"]) for card in cards])
    await deck_screen(call, user_id, mine["id"],
                      f"✅ انضاف {count(added, 'card')} لبطاقاتك." if added else "عندك إياها كلها أصلاً.")
