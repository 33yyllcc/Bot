"""إعدادات التشغيل. الأسرار تجي من vault أو من بيئة السيرفر، وولا سر مكتوب بالكود."""

import os
from dataclasses import dataclass
from pathlib import Path

from bot import vault

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Config:
    bot_token: str
    founder_id: int
    data_dir: Path
    mistral_key: str
    mistral_model: str
    backup_password: str


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"❌ القيمة {name} ناقصة. شغّل: {vault.how()}")
    return value


def _data_dir() -> Path:
    """مجلد البيانات ثابت مهما كان مكان التشغيل. إذا users.db القديم موجود يم main.py يبقى مكانه."""
    chosen = os.environ.get("DATA_DIR", "").strip()
    if chosen:
        path = Path(chosen)
        return path if path.is_absolute() else ROOT / path
    return ROOT if (ROOT / "users.db").exists() else ROOT / "data"


def load() -> Config:
    vault.read()
    founder = _required("FOUNDER_ID")
    if not founder.isdigit():
        raise SystemExit(f"❌ آيدي المالك لازم يكون رقم. شغّل: {vault.how()}")
    return Config(
        bot_token=_required("BOT_TOKEN"),
        founder_id=int(founder),
        data_dir=_data_dir(),
        mistral_key=os.environ.get("MISTRAL_API_KEY", "").strip(),
        mistral_model=os.environ.get("MISTRAL_MODEL", "").strip() or "mistral-small-latest",
        backup_password=os.environ.get("BACKUP_PASSWORD", "").strip(),
    )


config = load()
