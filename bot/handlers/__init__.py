"""كل قسم بملف. الترتيب: الإدارة أولاً، بعدها أقسام الطالب، وبالأخير اللي يلگف الباقي."""

from aiogram import Router

from bot.handlers import (
    account,
    board,
    buddy,
    capsule,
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
    start,
    subjects,
    tasks,
    timer,
)
from bot.handlers.admin import build_admin


def build_router() -> Router:
    root = Router()
    root.include_routers(
        errors.router, start.router, build_admin(), menu.router, subjects.router, exams.router, daily.router, timer.router,
        tasks.router, buddy.router, groups.router, invite.router, account.router, capsule.router,
        preferences.router, board.router, extras.router, doors.router, fallback.router,
    )
    return root
