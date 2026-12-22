"""الوصول للبيانات: اتصال واحد يفتح users.db و exams.db سوا.

الكتابة تمشي وحدة ورا الثانية بقفل، و tx() تجمع أكثر من أمر: لو كلهم يصيرون، لو ولا واحد.
"""

import asyncio
from contextlib import asynccontextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import NamedTuple

import aiosqlite

_inside: ContextVar[bool] = ContextVar("inside_tx", default=False)


class Done(NamedTuple):
    rows: int
    id: int


class Database:
    def __init__(self) -> None:
        self.folder: Path | None = None
        self._conn: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()

    async def open(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)  # noqa: ASYNC240
        self.folder = folder
        self._lock = asyncio.Lock()
        conn = await aiosqlite.connect(folder / "users.db", isolation_level=None)
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA busy_timeout = 5000")
        await conn.execute("ATTACH DATABASE ? AS exams", (str(folder / "exams.db"),))
        for name in ("main", "exams"):
            await conn.execute(f"PRAGMA {name}.journal_mode = WAL")
            await conn.execute(f"PRAGMA {name}.synchronous = NORMAL")
        self._conn = conn

    async def close(self) -> None:
        if self._conn:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("الداتابيس مو مفتوحة")
        return self._conn

    async def all(self, sql: str, *args) -> list[aiosqlite.Row]:
        async with self.conn.execute(sql, args) as cursor:
            return list(await cursor.fetchall())

    async def one(self, sql: str, *args) -> aiosqlite.Row | None:
        async with self.conn.execute(sql, args) as cursor:
            return await cursor.fetchone()

    async def value(self, sql: str, *args, default=None):
        row = await self.one(sql, *args)
        return default if row is None or row[0] is None else row[0]

    async def run(self, sql: str, *args) -> Done:
        if _inside.get():
            return await self._write(sql, args)
        async with self._lock:
            return await self._write(sql, args)

    async def _write(self, sql: str, args: tuple) -> Done:
        async with self.conn.execute(sql, args) as cursor:
            return Done(cursor.rowcount, cursor.lastrowid or 0)

    @asynccontextmanager
    async def tx(self):
        if _inside.get():
            yield
            return
        async with self._lock:
            token = _inside.set(True)
            await self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                await self.conn.rollback()
                raise
            else:
                await self.conn.commit()
            finally:
                _inside.reset(token)


db = Database()
