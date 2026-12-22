"""إعدادات المالك (bot_settings.json): تنقرا مرة وحدة وتنكتب بأمان."""

import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)


class Store:
    """ملف JSON صغير. الكتابة على ملف مؤقت وبعدها تبديل، فطفية وسط الحفظ ما تخربه."""

    def __init__(self) -> None:
        self.path: Path | None = None
        self._data: dict = {}

    def open(self, path: Path) -> None:
        self.path = path
        self._data = {}
        for candidate in (path, path.with_suffix(".json.bak")):
            if not candidate.exists():
                continue
            try:
                self._data = json.loads(candidate.read_text(encoding="utf-8"))
                return
            except ValueError:
                log.error("ملف الإعدادات %s خربان", candidate.name)
                candidate.replace(candidate.with_name(candidate.name + ".broken"))

    def get(self, key: str, default=None):
        """القيمة الفارغة تعني: ارجع للافتراضي."""
        value = self._data.get(key)
        return default if value is None or value == "" else value

    def set(self, **values) -> None:
        for key, value in values.items():
            if value is None:
                self._data.pop(key, None)
            else:
                self._data[key] = value
        self._save()

    def _save(self) -> None:
        text = json.dumps(self._data, ensure_ascii=False, indent=2)
        temp = self.path.with_suffix(".json.tmp")
        with open(temp, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        if self.path.exists():
            self.path.replace(self.path.with_suffix(".json.bak"))
        temp.replace(self.path)


store = Store()
