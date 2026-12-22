"""🧮 حاسبة المعدل: معدلك من درجاتك، وشگد تحتاج بالمواد الباقية حتى توصل المعدل اللي تريده."""

import re

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import points
from bot.ui import HOME, ask, btn, count, kb, show

router = Router()

SUBJECTS = (6, 7, 8)
GOALS = (99, 95, 90, 85, 80, 75, 70, 65, 60, 55, 50)
SHOWN = 6
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫،", "0123456789. ")


class Average(StatesGroup):
    marks = State()


def number(value: float) -> str:
    """85.5 ← 85.5، و90.0 ← 90"""
    return f"{value:.2f}".rstrip("0").rstrip(".")


def marks_in(text: str) -> list[float] | None:
    """كل الأرقام من 0 إلى 100. أي رقم بره هالحدود: الكلام مو درجات."""
    found = [float(part) for part in re.findall(r"\d+(?:\.\d+)?", text.translate(_DIGITS))]
    return found if 1 <= len(found) <= 12 and all(mark <= 100 for mark in found) else None


def needed(marks: list[float], subjects: int) -> list[tuple[int, float]]:
    """لكل معدل ممكن: شنو لازم يكون معدل المواد الباقية."""
    left = subjects - len(marks)
    rows = [(goal, (goal * subjects - sum(marks)) / left) for goal in GOALS]
    return [(goal, need) for goal, need in rows if 0 < need <= 100][:SHOWN]


@router.callback_query(F.data.regexp(r"^avg_(menu|n_[678])$"))
async def menu(call: CallbackQuery, state: FSMContext, user) -> None:
    await points.visit(user["user_id"], "average")
    subjects = int(call.data[-1]) if call.data != "avg_menu" else 7
    await ask(call, state, Average.marks,
              "🧮 <b>حاسبة المعدل</b>\n\nاكتب درجاتك وبينهن مسافة. مثال:\n<code>90 85 77 100 66 92 88</code>\n\n"
              "ما عندك كلهن بعد؟ اكتب اللي عندك، وأگولك شگد تحتاج بالباقي حتى توصل أي معدل.\n\n"
              f"عدد موادك: <b>{subjects}</b>",
              "home", [btn(f"{'• ' if n == subjects else ''}{n} مواد", f"avg_n_{n}") for n in SUBJECTS])
    await state.update_data(subjects=subjects)


@router.message(Average.marks, F.text)
async def got_marks(message: Message, state: FSMContext) -> None:
    marks = marks_in(message.text)
    if not marks:
        await message.answer("⚠️ اكتب الدرجات أرقام من 0 إلى 100، وبينهن مسافة. مثال: <code>90 85 77</code>")
        return
    subjects = max((await state.get_data()).get("subjects", 7), len(marks))
    await state.clear()
    left, average = subjects - len(marks), sum(marks) / len(marks)
    lines = [f"🧮 <b>{'معدلك' if not left else 'معدلك لحد هسه'}: {number(average)}</b>", "",
             f"➕ المجموع: {number(sum(marks))} من {len(marks) * 100} ({count(len(marks), 'subject')})",
             f"🔝 أعلى درجة: {number(max(marks))}   🔻 أقل درجة: {number(min(marks))}"]
    if weak := sum(mark < 50 for mark in marks):
        lines.append(f"⚠️ {count(weak, 'subject')} تحت الـ 50")
    if left:
        rows = needed(marks, subjects)
        best = (sum(marks) + left * 100) / subjects
        lines += ["", f"<b>باقيلك {count(left, 'subject')} من {subjects}. حتى يصير معدلك:</b>"]
        lines += [f"• <b>{goal}</b> ← لازم معدلهن {number(need)}" for goal, need in rows]
        lines += [f"<i>أعلى معدل تگدر توصله: {number(best)}</i>"]
    else:
        gain = 10 / subjects
        lines += ["", f"<i>كل 10 درجات زيادة بأي مادة ترفع معدلك {number(gain)}.</i>"]
    await show(message, "\n".join(lines), kb(btn("🔄 احسب من جديد", f"avg_n_{min(max(subjects, 6), 8)}"),
                                             [btn("📅 جدولي", "plan_menu"), HOME]))
