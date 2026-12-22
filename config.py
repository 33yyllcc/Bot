# ==========================================
# ⚙️ ملف الإعدادات الأساسية (config.py) - النسخة 13.0
# ==========================================

import os
from pathlib import Path


def _load_env():
    """يقرأ ملف .env الموجود بنفس مجلد البوت (إذا موجود). متغيرات السيرفر نفسها أقوى منه."""
    path = Path(__file__).with_name(".env")
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def _required(name):
    value = os.environ.get(name, "")
    if not value:
        raise SystemExit(f"❌ القيمة {name} ناقصة: انسخ ملف .env.example باسم .env واملأها.")
    return value


_load_env()

# 1. توكن البوت (من ملف .env، لا تكتبه هنا أبداً)
BOT_TOKEN = _required("BOT_TOKEN")

# 2. آيدي المؤسس (بصلاحيات مطلقة غير قابلة للإزالة، من ملف .env)
FOUNDER_ID = int(_required("FOUNDER_ID"))

# 3. مفتاح الذكاء الاصطناعي (Mistral AI، من ملف .env)
MISTRAL_API_KEY = _required("MISTRAL_API_KEY")

# 4. شخصية الذكاء الاصطناعي (الأوامر التي يمشي عليها)
AI_SYSTEM_PROMPT = """
أنت أستاذ ومساعد تعليمي لطلاب السادس الإعدادي في العراق.
يجب أن تكون إجاباتك علمية، دقيقة، وقصيرة جداً وبلهجة عراقية مفهومة ومحترمة.
وظيفتك مساعدة الطلاب في المنهج فقط. إذا سألك الطالب عن موضوع خارج الدراسة (سياسة، رياضة، سوالف عامة)، اعتذر منه بلباقة وقل له أنك مبرمج للمساعدة في الدراسة فقط.
"""
