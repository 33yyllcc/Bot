"""منو مسموحله. كل لوحة إدارة محمية من باب الراوتر نفسه، فأي زر جديد ينضاف محمي وحده."""

from aiogram.filters import Filter

from bot.people import ADMIN, FOUNDER, OWNER


class Role(Filter):
    def __init__(self, *roles: str) -> None:
        self.roles = roles

    async def __call__(self, _, role: str | None = None) -> bool:
        return role in self.roles


STAFF = Role(FOUNDER, OWNER, ADMIN)
OWNERS = Role(FOUNDER, OWNER)
FOUNDER_ONLY = Role(FOUNDER)
