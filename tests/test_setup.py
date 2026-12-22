"""التنصيب: الأسئلة اللي تطلع بشاشة السيرفر، ومكان حفظ الأسرار."""

import os
import stat
import subprocess
import sys
from types import SimpleNamespace

import pytest
from aiogram.exceptions import TelegramConflictError, TelegramUnauthorizedError
from aiogram.methods import GetMe

from bot import vault, wizard
from bot.config import ROOT

TOKEN = "123456789:" + "A" * 35  # شكله صحيح ومو حقيقي


class FakeBot:
    """بوت يقبل توكن واحد، ويوصله الرقم من المالك."""

    texts: list = []
    busy = False

    def __init__(self, token):
        self.token = token
        self.session = SimpleNamespace(close=self.close)
        self.sent = []

    async def close(self):
        pass

    async def me(self):
        if self.token != TOKEN:
            raise TelegramUnauthorizedError(GetMe(), "Unauthorized")
        return SimpleNamespace(username="bait_bot", first_name="بيت السادس")

    async def get_updates(self, offset=None, timeout=0, allowed_updates=None):
        if self.busy:
            raise TelegramConflictError(GetMe(), "Conflict")
        waiting, FakeBot.texts = FakeBot.texts, []
        return [SimpleNamespace(update_id=number, message=SimpleNamespace(
            text=text() if callable(text) else text, chat=SimpleNamespace(id=who),
            from_user=SimpleNamespace(id=who, full_name="علي"))) for number, (who, text) in enumerate(waiting, 1)]

    async def send_message(self, chat_id, text):
        self.sent.append(chat_id)


@pytest.fixture
def screen(monkeypatch, tmp_path):
    """شاشة السيرفر: hidden للأجوبة السرية، typed للعادية."""
    for name in vault.NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BAIT_SECRETS", str(tmp_path / "locked" / "secrets"))
    monkeypatch.setattr(vault, "OLD_FILE", tmp_path / ".env")
    monkeypatch.setattr(wizard, "make_bot", FakeBot)
    answers = SimpleNamespace(hidden=[], typed=[], ai=[], file=tmp_path / "locked" / "secrets", old=tmp_path / ".env")
    monkeypatch.setattr("getpass.getpass", lambda prompt="": print(prompt) or answers.hidden.pop(0))
    monkeypatch.setattr("builtins.input", lambda prompt="": print(prompt) or answers.typed.pop(0))

    async def check(code, key):
        return answers.ai.pop(0)

    monkeypatch.setattr(wizard, "check_ai", check)
    monkeypatch.setattr(FakeBot, "texts", [])
    monkeypatch.setattr(FakeBot, "busy", False)
    return answers


def test_it_asks_checks_and_locks(screen, capsys):
    screen.hidden = ["مو توكن", TOKEN[:-1] + "x", TOKEN, "gsk_wrong", "gsk_good", "sk-or-two", "", "سر النسخ", "backup-pass"]
    screen.typed = ["علي", "777000111"]
    screen.ai = [401, 200, 0]
    wizard.setup()
    assert screen.file.read_text().splitlines() == [
        f'BOT_TOKEN="{TOKEN}"', 'FOUNDER_ID="777000111"', 'GROQ_API_KEY="gsk_good"',
        'OPENROUTER_API_KEY="sk-or-two"', 'BACKUP_PASSWORD="backup-pass"']
    assert stat.S_IMODE(screen.file.stat().st_mode) == 0o600
    assert stat.S_IMODE(screen.file.parent.stat().st_mode) == 0o700
    shown = capsys.readouterr().out
    assert "@bait_bot" in shown and "مو شكل توكن" in shown and "ما قبل هالتوكن" in shown
    assert TOKEN not in shown and "gsk_good" not in shown and "Groq يشتغل" in shown and "backup-pass" not in shown


def test_owner_is_found_by_the_code(screen, monkeypatch, capsys):
    monkeypatch.setattr(wizard.secrets, "randbelow", lambda top: 23456)
    screen.hidden, screen.typed = [TOKEN, "", ""], [""]
    FakeBot.texts = [(5, "هلو"), (6, "123450"), (42, "123456")]
    wizard.setup()
    assert 'FOUNDER_ID="42"' in screen.file.read_text() and "عرفتك: علي (42)" in capsys.readouterr().out
    assert "API_KEY" not in screen.file.read_text()


def test_old_bot_still_running(screen, monkeypatch, capsys):
    monkeypatch.setattr(FakeBot, "busy", True)
    screen.hidden, screen.typed = [TOKEN, "", ""], ["", "55555"]
    wizard.setup()
    assert "القديم بعده شغّال" in capsys.readouterr().out and 'FOUNDER_ID="55555"' in screen.file.read_text()


def test_change_one_thing_keep_the_rest(screen):
    vault.write({"BOT_TOKEN": TOKEN, "FOUNDER_ID": "9999999", "MISTRAL_API_KEY": "old-key", "BACKUP_PASSWORD": "old-pass"})
    vault.read()
    screen.hidden, screen.typed, screen.ai = ["", "-", "gsk_new", "", ""], ["ok"], [200]
    wizard.setup()
    text = screen.file.read_text()
    assert TOKEN in text and "9999999" in text and "old-key" not in text and "gsk_new" in text and "old-pass" in text


def test_settings_from_the_old_file_are_used(screen):
    screen.old.write_text(f"# قديم\nBOT_TOKEN='{TOKEN}'\nFOUNDER_ID=12345678\n", encoding="utf-8")
    wizard.ready()  # ما يسأل شي
    assert os.environ["FOUNDER_ID"] == "12345678"


def test_cancel_changes_nothing(screen, monkeypatch):
    def stop(prompt=""):
        raise KeyboardInterrupt

    monkeypatch.setattr("getpass.getpass", stop)
    with pytest.raises(SystemExit, match="ما تغير شي"):
        wizard.setup()
    assert not screen.file.exists()


@pytest.mark.parametrize(("extra", "command"), [({}, "python main.py setup"), ({"BAIT_SERVICE": "1"}, "sudo bait settings")])
def test_without_settings_it_says_what_to_do(tmp_path, extra, command):
    env = {key: value for key, value in os.environ.items() if key not in vault.NAMES} | {
        "BAIT_SECRETS": str(tmp_path / "none"), "DATA_DIR": str(tmp_path)} | extra
    result = subprocess.run([sys.executable, "main.py"], cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 1 and command in result.stderr


def test_the_wizard_needs_no_settings_to_start():
    """يسأل عن التوكن قبل ما يكون موجود، فما لازم يستورد أي ملف يحتاجه."""
    env = {key: value for key, value in os.environ.items() if key not in vault.NAMES} | {"BAIT_SECRETS": "/nonexistent"}
    subprocess.run([sys.executable, "-c", "import bot.wizard"], cwd=ROOT, env=env, check=True, timeout=30)


@pytest.mark.parametrize("script", ["install.sh", "deploy/bait"])
def test_scripts_are_readable_by_bash(script):
    subprocess.run(["bash", "-n", ROOT / script], check=True)
