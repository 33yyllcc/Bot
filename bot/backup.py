"""النسخ الاحتياطي: ملف zip واحد بي كلشي (الطلاب، الامتحانات، الإعدادات)، والاسترجاع منه."""

import asyncio
import json
import logging
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path

import pyzipper

from bot import clock, membership
from bot.config import config
from bot.database import db
from bot.migrate import migrate
from bot.store import store

log = logging.getLogger(__name__)

FILES = ("users.db", "exams.db")
SETTINGS = "bot_settings.json"
NEEDS = {"users.db": {"users", "staff"}, "exams.db": {"questions", "buttons"}}
KEEP = 7
SEND_LIMIT = 49 * 1024 * 1024  # حد تليگرام لملف يدزه البوت
SIZE_LIMIT = 200 * 1024 * 1024


class BadBackup(Exception):
    """الرسالة نفسها تنعرض للمالك."""


def folder() -> Path:
    path = config.data_dir / "backups"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _copy_db(source: Path, target: Path) -> None:
    """نسخة سليمة حتى لو البوت يكتب بنفس اللحظة."""
    origin, copy = sqlite3.connect(source), sqlite3.connect(target)
    try:
        origin.backup(copy)
    finally:
        copy.close()
        origin.close()


def _make(target: Path, password: str) -> None:
    with tempfile.TemporaryDirectory() as temp:
        for name in FILES:
            if (config.data_dir / name).exists():
                _copy_db(config.data_dir / name, Path(temp) / name)
        if (config.data_dir / SETTINGS).exists():
            shutil.copy(config.data_dir / SETTINGS, Path(temp) / SETTINGS)
        kind = {"encryption": pyzipper.WZ_AES} if password else {}
        with pyzipper.AESZipFile(target, "w", compression=pyzipper.ZIP_DEFLATED, **kind) as archive:
            if password:
                archive.setpassword(password.encode())
            for file in sorted(Path(temp).iterdir()):
                archive.write(file, file.name)
    target.chmod(0o600)


async def make(label: str = "bait-alsades", password: str | None = None) -> Path:
    target = folder() / f"{label}-{clock.now():%Y-%m-%d-%H%M%S}.zip"
    await asyncio.to_thread(_make, target, config.backup_password if password is None else password)
    return target


async def make_daily() -> None:
    """نسخة كل ليلة على السيرفر نفسه، وتبقى آخر 7."""
    await make("daily", password="")
    for old in sorted(folder().glob("daily-*.zip"))[:-KEEP]:
        old.unlink()


def _tables(path: Path) -> set[str]:
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise BadBackup("الملف خربان.")
            return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        finally:
            conn.close()
    except sqlite3.DatabaseError as error:
        raise BadBackup("الملف مو داتابيس سليمة.") from error


def unpack(source: Path, target: Path) -> dict:
    """يفتح الملف ويفحصه، ويرجع ملخصه. يقبل zip مالنا، أو users.db / exams.db من النسخة القديمة."""
    target.mkdir(parents=True, exist_ok=True)
    if zipfile.is_zipfile(source):
        with pyzipper.AESZipFile(source) as archive:
            archive.setpassword((config.backup_password or "-").encode())
            for info in archive.infolist():
                if info.filename not in (*FILES, SETTINGS):
                    raise BadBackup("هذا مو ملف نسخة احتياطية مال البوت.")
                if info.file_size > SIZE_LIMIT:
                    raise BadBackup("الملف كبير هواية.")
                try:
                    data = archive.read(info.filename)
                except RuntimeError as error:
                    raise BadBackup("الملف مقفول بكلمة سر غير كلمة سر النسخ مالتك.") from error
                (target / info.filename).write_bytes(data)
    else:
        probe = target / "probe.db"
        shutil.copy(source, probe)
        tables = _tables(probe)
        name = next((name for name, needs in NEEDS.items() if needs <= tables), None)
        if not name:
            raise BadBackup("هذا مو ملف بيانات مال البوت.")
        probe.rename(target / name)

    summary = {"files": []}
    for name in FILES:
        if (target / name).exists():
            if not NEEDS[name] <= _tables(target / name):
                raise BadBackup(f"الملف {name} ناقص جداول.")
            summary["files"].append(name)
    if not summary["files"]:
        raise BadBackup("الملف ما بي بيانات.")
    if (target / SETTINGS).exists():
        try:
            json.loads((target / SETTINGS).read_text(encoding="utf-8"))
        except ValueError as error:
            raise BadBackup("ملف الإعدادات داخل النسخة خربان.") from error
        summary["files"].append(SETTINGS)
    for name, table, key in (("users.db", "users", "students"), ("exams.db", "questions", "questions")):
        if (target / name).exists():
            conn = sqlite3.connect(f"file:{target / name}?mode=ro", uri=True)
            summary[key] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # اسم ثابت من السطر فوق
            conn.close()
    return summary


async def restore(unpacked: Path) -> Path:
    """يبدل البيانات. قبلها ياخذ نسخة من الموجود، ويرجع مكانها."""
    safety = await make("before-restore", password="")
    await db.close()
    try:
        _swap(unpacked)
        await db.open(config.data_dir)
        store.open(config.data_dir / SETTINGS)
        await migrate()
    except Exception:
        log.exception("الاسترجاع ما نجح، نرجع للنسخة اللي قبله")
        await db.close()
        with tempfile.TemporaryDirectory() as temp:
            unpack(safety, Path(temp))
            _swap(Path(temp))
        await db.open(config.data_dir)
        store.open(config.data_dir / SETTINGS)
        await migrate()
        raise
    await db.run("DELETE FROM fsm")
    await db.run("UPDATE broadcasts SET status = 'cancelled' WHERE status = 'running'")
    membership.reset()
    return safety


def _swap(source: Path) -> None:
    for name in (*FILES, SETTINGS):
        if not (source / name).exists():
            continue
        target = config.data_dir / name
        for tail in ("-wal", "-shm"):
            Path(f"{target}{tail}").unlink(missing_ok=True)
        fresh = target.with_name(name + ".new")
        shutil.copy(source / name, fresh)
        fresh.replace(target)
