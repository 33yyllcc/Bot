"""لوحات الإدارة. الحماية على الراوتر الأب: ولا زر جوه يوصله غير صاحب الصلاحية."""

from aiogram import Router

from bot.filters import OWNERS, STAFF
from bot.handlers.admin import broadcast, buttons, content, daily, data, mood, panel, setup, staff


def build_admin() -> Router:
    owners, team, root = Router(), Router(), Router()
    for router, who in ((owners, OWNERS), (team, STAFF)):
        router.message.filter(who)
        router.callback_query.filter(who)
    owners.include_routers(panel.router, setup.router, broadcast.router, staff.router, data.router)
    team.include_routers(buttons.router, content.router, mood.router, daily.router)
    root.include_routers(owners, team)
    return root
