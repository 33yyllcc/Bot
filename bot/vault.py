"""وين تنحفظ الأسرار (التوكن والمفاتيح): بملف واحد خارج مجلد البوت، ما يقراه غير صاحب السيرفر.

بالتنصيب العادي (install.sh) مكانه /etc/bait-alsades/secrets، و systemd يقراه ويسلمه للبوت وقت التشغيل.
"""

import os
from pathlib import Path

AI = {"groq": "GROQ_API_KEY", "openrouter": "OPENROUTER_API_KEY", "mistral": "MISTRAL_API_KEY"}
NAMES = ("BOT_TOKEN", "FOUNDER_ID", *AI.values(), "BACKUP_PASSWORD")
OLD_FILE = Path(__file__).resolve().parent.parent / ".env"  # النسخة اللي قبلها


def path() -> Path:
    chosen = os.environ.get("BAIT_SECRETS", "").strip()
    return Path(chosen) if chosen else Path.home() / ".config" / "bait-alsades" / "secrets"


def how() -> str:
    """الأمر اللي يغيرها: على السيرفر المنصّب «bait settings»."""
    return "sudo bait settings" if os.environ.get("BAIT_SERVICE") else "python main.py setup"


def read() -> None:
    """يحمل المحفوظ لبيئة البرنامج. اللي معطى من السيرفر نفسه أقوى."""
    for file in (path(), OLD_FILE):
        try:
            lines = file.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            name, sign, value = line.strip().partition("=")
            if sign and not name.startswith("#"):
                os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


def write(values: dict[str, str]) -> Path:
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = target.with_name(target.name + ".new")
    temp.unlink(missing_ok=True)
    handle = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as file:
        file.writelines(f'{name}="{values[name]}"\n' for name in NAMES if values.get(name))
    temp.replace(target)
    return target
