"""الوصول للبيانات: اتصال واحد يفتح users.db و exams.db سوا.

الكتابة تمشي وحدة ورا الثانية بقفل، و tx() تجمع أكثر من أمر: لو كلهم يصيرون، لو ولا واحد.

السرعة: السؤال الصغير جزء من ملي ثانية، فينسأل مباشرة. إرساله لخيط ثاني وانتظاره أغلى منه بهواية، ووقت الزحمة
الخيوط تتزاحم والطالب ينتظر ثانية. والحساب الثقيل (الأوائل، أرقام المالك) مكانه db.slow: اتصال قراءة بخيط وحده.
"""

import asyncio
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import NamedTuple

_inside: ContextVar[bool] = ContextVar("inside_tx", default=False)


class Done(NamedTuple):
    rows: int
    id: int


class Reader:
    """القراءة، على اتصال واحد. لوحده يشتغل بخيط ثاني، فالسؤال الطويل ما يوگف أحد."""

    def __init__(self) -> None:
        self._conn: sqlite3.Connection | None = None
        self._thread: ThreadPoolExecutor | None = None

    async def _connect(self, folder: Path) -> None:
        def connect() -> sqlite3.Connection:
            conn = sqlite3.connect(folder / "users.db", isolation_level=None, check_same_thread=False, cached_statements=512)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA busy_timeout = 5000")
            conn.execute("ATTACH DATABASE ? AS exams", (str(folder / "exams.db"),))
            for name in ("main", "exams"):
                conn.execute(f"PRAGMA {name}.journal_mode = WAL")
                conn.execute(f"PRAGMA {name}.synchronous = NORMAL")
                conn.execute(f"PRAGMA {name}.cache_size = -32768")  # 32 MB لكل ملف: اللي ينقرا هواية يبقى بالذاكرة
                conn.execute(f"PRAGMA {name}.mmap_size = 268435456")
            conn.execute("PRAGMA temp_store = MEMORY")
            return conn

        self._conn = connect()

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("الداتابيس مو مفتوحة")
        return self._conn

    async def _ask(self, work):
        if self._thread is None:
            self._thread = ThreadPoolExecutor(1, thread_name_prefix="db-slow")
        return await asyncio.get_running_loop().run_in_executor(self._thread, work)

    async def close(self) -> None:
        if self._thread:
            self._thread.shutdown()  # ينتظر السؤال الشغّال يخلص
            self._thread = None
        if self._conn:
            self._conn.close()
            self._conn = None

    async def all(self, sql: str, *args) -> list[sqlite3.Row]:
        return await self._ask(lambda: self.conn.execute(sql, args).fetchall())

    async def one(self, sql: str, *args) -> sqlite3.Row | None:
        def first() -> sqlite3.Row | None:
            cursor = self.conn.execute(sql, args)
            row = cursor.fetchone()
            cursor.close()  # الباقي من النتيجة ما نحتاجه، والقراءة المفتوحة توگف تنظيف الملف
            return row

        return await self._ask(first)

    async def value(self, sql: str, *args, default=None):
        row = await self.one(sql, *args)
        return default if row is None or row[0] is None else row[0]


class Database(Reader):
    TURN = 0.01  # ثواني: شغلة كلها أسئلة ورا بعض (مثل تذكير 50 ألف) تفسح مجال للطلاب كل هالقد

    def __init__(self) -> None:
        super().__init__()
        self.folder: Path | None = None
        self.slow = Reader()
        self._lock = asyncio.Lock()
        self._gave_way = 0.0

    async def _ask(self, work):
        result = work()
        if (now := time.monotonic()) - self._gave_way > self.TURN:
            self._gave_way = now
            await asyncio.sleep(0)
        return result

    async def open(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)  # noqa: ASYNC240
        self.folder = folder
        self._lock = asyncio.Lock()
        await self._connect(folder)
        await self.slow._connect(folder)
        await self.slow.all("PRAGMA query_only = 1")

    async def close(self) -> None:
        await self.slow.close()
        await super().close()

    async def run(self, sql: str, *args) -> Done:
        if _inside.get():
            return await self._write(sql, args)
        async with self._lock:
            return await self._write(sql, args)

    async def _write(self, sql: str, args: tuple) -> Done:
        def write() -> Done:
            cursor = self.conn.execute(sql, args)
            done = Done(cursor.rowcount, cursor.lastrowid or 0)
            cursor.close()
            return done

        return await self._ask(write)

    @asynccontextmanager
    async def tx(self):
        if _inside.get():
            yield
            return
        async with self._lock:
            token = _inside.set(True)
            try:
                self.conn.execute("BEGIN IMMEDIATE")  # مباشرة: ماكو لحظة تنلغي بيها المهمة والباب مفتوح
                try:
                    yield
                except BaseException:
                    self.conn.rollback()
                    raise
                else:
                    self.conn.commit()
            finally:
                _inside.reset(token)


db = Database()
