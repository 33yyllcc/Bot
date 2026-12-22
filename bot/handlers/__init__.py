"""كل قسم بملف. الترتيب: الإدارة أولاً، بعدها أقسام الطالب، وبالأخير اللي يلگف الباقي."""

from aiogram import Router

from bot.handlers import (
    account,
    average,
    board,
    buddy,
    capsule,
    cards,
    chat_panel,
    contest,
    daily,
    doors,
    errors,
    exams,
    extras,
    fallback,
    groups,
    invite,
    menu,
    practice,
    preferences,
    room_tops,
    rooms,
    start,
    subjects,
    syllabus,
    tasks,
    telegram_groups,
    timer,
    timetable,
)
from bot.handlers.admin import build_admin


def build_router() -> Router:
    root = Router()
    root.include_routers(
        errors.router, start.router, build_admin(), menu.router, subjects.router, exams.router, practice.router,
        daily.router, timetable.router, syllabus.router, cards.router, average.router,
        timer.router, rooms.router, room_tops.router, chat_panel.router, telegram_groups.inline, contest.answers,
        tasks.router,
        buddy.router, groups.router, invite.router, account.router, capsule.router, preferences.router, board.router,
        extras.router, doors.router, fallback.router,
    )
    return root
