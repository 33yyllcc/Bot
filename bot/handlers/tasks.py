"""مهامي: قائمة بسيطة، ضغطة تكمّل المهمة وضغطة ترجعها."""

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import clock, points
from bot.database import db
from bot.ui import GREEN, HOME, WRITE, ask, bar, btn, clip, count, kb, react, show, toast

router = Router()

OPEN_LIMIT, LENGTH = 30, 200


class Task(StatesGroup):
    text = State()


async def screen(event, user_id: int, effect: str | None = None) -> None:
    await points.visit(user_id, "tasks")
    rows = await db.all(
        """SELECT * FROM student_tasks WHERE user_id = ? ORDER BY is_completed, id DESC LIMIT 40""", user_id)
    done = sum(row["is_completed"] for row in rows)
    if rows:
        text = f"✅ <b>مهامي</b>\n\n{bar(done, len(rows))}  {done} من {len(rows)}\n\n"
        text += "🎉 <b>كملتها كلها! عاشت إيدك.</b>" if done == len(rows) else "اضغط على المهمة أول ما تكملها 👇"
    else:
        text = "✅ <b>مهامي</b>\n\nماكو مهام بعد. اكتب أول شغلة تريد تكملها اليوم."
    await show(event, text, kb(
        *[btn(f"{'✅' if row['is_completed'] else '⬜️'} {clip(row['task_text'], 45)}", f"todo_done_{row['id']}")
          for row in rows],
        btn("➕ مهمة جديدة", "add_todo_task", GREEN),
        btn("🧹 شيل المكتملة", "todo_clear_done") if done else None, HOME), effect=effect)


@router.callback_query(F.data == "todo_menu")
async def screen_button(call: CallbackQuery, user) -> None:
    await screen(call, user["user_id"])


@router.message(Command("tasks"))
async def screen_command(message: Message, state: FSMContext, user) -> None:
    await state.clear()
    await screen(message, user["user_id"])


@router.callback_query(F.data == "add_todo_task")
async def ask_task(call: CallbackQuery, state: FSMContext, user) -> None:
    waiting = await db.value("SELECT COUNT(*) FROM student_tasks WHERE user_id = ? AND is_completed = 0",
                             user["user_id"])
    if waiting >= OPEN_LIMIT:
        await toast(call, f"عندك {count(waiting, 'task')} ما كملت. خلص منها أول.", alert=True)
        return
    await ask(call, state, Task.text, "📝 شنو المهمة؟\n<i>تگدر تدز أكثر من وحدة، كل وحدة بسطر.</i>", "todo_menu")


@router.message(Task.text, F.text)
async def save(message: Message, state: FSMContext, user) -> None:
    lines = [clip(line, LENGTH) for line in message.text.split("\n") if line.strip()]
    waiting = await db.value("SELECT COUNT(*) FROM student_tasks WHERE user_id = ? AND is_completed = 0",
                             user["user_id"])
    async with db.tx():
        for line in lines[:OPEN_LIMIT - waiting]:
            await db.run("INSERT INTO student_tasks (user_id, task_text) VALUES (?, ?)", user["user_id"], line)
    await state.clear()
    await react(message, WRITE)
    await screen(message, user["user_id"])


@router.callback_query(F.data.regexp(r"^todo_done_\d+$"))
async def toggle(call: CallbackQuery, bot: Bot, user) -> None:
    task_id, user_id = int(call.data.rsplit("_", 1)[1]), user["user_id"]
    task = await db.one("SELECT * FROM student_tasks WHERE id = ? AND user_id = ?", task_id, user_id)
    if not task:
        await screen(call, user_id)
        return
    finished = not task["is_completed"]
    await db.run("UPDATE student_tasks SET is_completed = ?, completed_at = ? WHERE id = ? AND user_id = ?",
                 int(finished), clock.now().isoformat(timespec="seconds") if finished else None, task_id, user_id)
    left = await db.value("SELECT COUNT(*) FROM student_tasks WHERE user_id = ? AND is_completed = 0", user_id)
    await screen(call, user_id, "party" if finished and not left else None)  # آخر مهمة: قصاصات
    if not finished or task["completed_at"]:
        return
    await toast(call, "✅ عفية!")
    await points.bump(user_id, "tasks_done", "")
    before_noon = clock.now().hour < 12 and await points.bump(user_id, "tasks_morning") == 3
    await points.celebrate(bot, user_id, *(["a36"] if before_noon else []))


@router.callback_query(F.data == "todo_clear_done")
async def clear_done(call: CallbackQuery, user) -> None:
    await db.run("DELETE FROM student_tasks WHERE user_id = ? AND is_completed = 1", user["user_id"])
    await toast(call, "🧹 نظفنا القائمة")
    await screen(call, user["user_id"])

