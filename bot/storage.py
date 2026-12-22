"""وين واصل كل واحد (نص امتحان، نص تسجيل…) محفوظ بالداتابيس، فإعادة التشغيل ما تگطعه."""

import json
from collections.abc import Mapping
from typing import Any

from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StateType, StorageKey

from bot.database import db


class SQLiteStorage(BaseStorage):
    @staticmethod
    def _key(key: StorageKey) -> str:
        return f"{key.chat_id}:{key.user_id}"

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        name = state.state if isinstance(state, State) else state
        await db.run(
            "INSERT INTO fsm (key, state) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET state = excluded.state",
            self._key(key), name,
        )
        await self._tidy(key)

    async def get_state(self, key: StorageKey) -> str | None:
        return await db.value("SELECT state FROM fsm WHERE key = ?", self._key(key))

    async def set_data(self, key: StorageKey, data: Mapping[str, Any]) -> None:
        text = json.dumps(dict(data), ensure_ascii=False) if data else None
        await db.run(
            "INSERT INTO fsm (key, data) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET data = excluded.data",
            self._key(key), text,
        )
        await self._tidy(key)

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        text = await db.value("SELECT data FROM fsm WHERE key = ?", self._key(key))
        return json.loads(text) if text else {}

    async def _tidy(self, key: StorageKey) -> None:
        await db.run("DELETE FROM fsm WHERE key = ? AND state IS NULL AND data IS NULL", self._key(key))

    async def close(self) -> None:
        pass
