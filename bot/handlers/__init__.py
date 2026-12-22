"""كل قسم بملف. الترتيب: الإدارة أولاً، بعدها أقسام الطالب، وبالأخير اللي يلگف الباقي."""

from aiogram import Router

from bot.handlers import (
    account,
    board,
    buddy,
    capsule,
    chat_panel,
    daily,
    doors,
    errors,
    exams,
    extras,
    fallback,
    groups,
    invite,
    menu,
    preferences,
    room_tops,
    rooms,
    start,
    subjects,
    tasks,
    telegram_groups,
    timer,
)
from bot.handlers.admin import build_admin


def build_router() -> Router:
    root = Router()
    root.include_routers(
        errors.router, start.router, build_admin(), menu.router, subjects.router, exams.router, daily.router,
        timer.router, rooms.router, room_tops.router, chat_panel.router, telegram_groups.inline, tasks.router,
        buddy.router, groups.router, invite.router, account.router, capsule.router, preferences.router, board.router,
        extras.router, doors.router, fallback.router,
    )
    return root
