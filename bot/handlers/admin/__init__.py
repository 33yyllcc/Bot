"""لوحات الإدارة. الحماية على الراوتر الأب: ولا زر جوه يوصله غير صاحب الصلاحية."""

from aiogram import Router

from bot.filters import OWNERS, STAFF
from bot.handlers.admin import (
    broadcast,
    buttons,
    channel,
    countdowns,
    daily,
    data,
    lectures,
    mood,
    pack,
    panel,
    promo,
    questions,
    quick,
    sessions,
    setup,
    staff,
    students,
    tree,
    where,
)


def build_admin() -> Router:
    owners, team, root = Router(), Router(), Router()
    for router, who in ((owners, OWNERS), (team, STAFF)):
        router.message.filter(who)
        router.callback_query.filter(who)
    owners.include_routers(panel.router, setup.router, channel.router, countdowns.router, promo.router, sessions.router,
                           broadcast.router, staff.router, students.router, data.router)
    team.include_routers(tree.router, where.router, lectures.router, questions.router, daily.router, buttons.router,
                         mood.router, pack.router, quick.router)
    root.include_routers(owners, team)
    return root
